"""LP-VOTING-POLICY-01 — adaptive voting policy planner and validator.

This module is the semantic→deterministic seam for the v60 vote policy
contract (``plans/reports/adaptive-voting-contracts-2026-12-04.md`` r5,
§2.2–§2.4, §4.1, §4.2):

* **The model chooses conditions.** ``VotePolicyPlanner`` sends the structured
  server input (action/effect, profile, roster, active votes, class bounds) to
  the registered ``shop.vote_policy`` text task and receives one JSON object.
* **Code owns the decision.** ``VotePolicyValidator`` derives the consequence
  class from capability + effect, computes the size-aware quorum with exact
  integer arithmetic, checks the electorate/roster gates, class bounds,
  threshold strength, notification minimum, authority facts, conflicts,
  small-chat mode and the disabled early completion.
* **No lexical rules.** Nothing here looks at user wording. The only inputs
  are typed fields: capability ids, integer durations, structured roster
  facts, capability classes and owner settings. A new phrasing must not need a
  code change.
* **Bounded repair, transport-owned retries.** Invalid model output is fed
  back through the existing ``direct_l1.build_repair_messages`` contour and a
  local deterministic repair bound (``SHOP_VOTE_PLAN_MAX_REPAIRS``: one primary
  call + up to two *different* corrections). A blind identical repeat stops
  immediately as ``no_progress``. Timeout, total budget, backoff and the
  number of transport attempts stay owned by ``LLMClient``; the planner never
  repeats a transport failure and does not import the unrelated
  ``L1_MAX_CALLS_PER_LEG`` ladder. On an unavailable model the configured safe
  fallback is used; after invalid output light/moderate may use class defaults
  while serious/severe are never published from a model mistake.
* **v1 early completion is off.** ``EARLY_COMPLETION_SUPPORTED = False`` and
  ``early_completion=true`` is rejected with ``early_completion_unprovable``;
  only ``closes_at`` decides. This is the explicitly deferred contract, not a
  hidden switch.

Storage, notification delivery, the participation profile, grants and the
lifecycle are separate owners. This module consumes their typed snapshots and
returns a validated plan; it never writes state, sends messages or computes
membership from text.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Mapping, Sequence

from services import hot_config as hot

logger = logging.getLogger(__name__)

# ── schemas / closed enums ─────────────────────────────────────────────────
SCHEMA_PLAN_INPUT = "vote_plan_input/v1"
SCHEMA_PLAN = "vote_plan/v1"
SCHEMA_POLICY = "vote_policy/v1"

CLASS_LIGHT = "light_reversible"
CLASS_MODERATE = "moderate"
CLASS_SERIOUS = "serious"
CLASS_SEVERE = "severe_irreversible"
CONSEQUENCE_CLASSES = frozenset({
    CLASS_LIGHT, CLASS_MODERATE, CLASS_SERIOUS, CLASS_SEVERE})
CLASS_ORDER = (CLASS_LIGHT, CLASS_MODERATE, CLASS_SERIOUS, CLASS_SEVERE)

COMPARISON_STRICTLY_GREATER = "strictly_greater"
COMPARISON_AT_LEAST = "at_least"
COMPARISONS = frozenset({COMPARISON_STRICTLY_GREATER, COMPARISON_AT_LEAST})

DECISION_POLL = "poll"
DECISION_MICROGROUP = "microgroup_owner_confirmation"
DECISION_OWNER_DIRECT = "owner_direct"
DECISION_UNPUBLISHABLE = "unpublishable"
DECISION_MODES = frozenset({
    DECISION_POLL, DECISION_MICROGROUP, DECISION_OWNER_DIRECT,
    DECISION_UNPUBLISHABLE})

NOTIFY_NONE = "none"
NOTIFY_RECENTLY_ACTIVE = "recently_active"
NOTIFY_KNOWN_MEMBERS = "known_members"
NOTIFY_BROAD_CHAT = "broad_chat"
NOTIFICATION_STRATEGIES = (
    NOTIFY_NONE, NOTIFY_RECENTLY_ACTIVE, NOTIFY_KNOWN_MEMBERS,
    NOTIFY_BROAD_CHAT)
_NOTIFY_RANK = {name: rank for rank, name in enumerate(NOTIFICATION_STRATEGIES)}

REMINDER_NONE = "none"
REMINDER_ONCE = "once_before_close"
REMINDER_STRATEGIES = (REMINDER_NONE, REMINDER_ONCE)

URGENCY_VALUES = ("low", "normal", "high")
IMPACT_VALUES = ("low", "moderate", "high")
REVERSIBILITY_LEVELS = ("high", "medium", "low")

DURATION_CLASSES = ("short", "bounded", "long", "permanent")
TARGET_SCOPES = ("member", "message", "chat")

#: v1 contract: only ``closes_at`` decides. Kept as an explicit flag so a
#: future closed-electorate proof can flip it once it is provable.
EARLY_COMPLETION_SUPPORTED = False

#: Deterministic repair loop protection: one primary semantic call plus at
#: most two *different* correction calls. An identical failure stops earlier
#: as ``no_progress``. This is reliability/cycle protection for the repair
#: loop, not a provider or product quota: transport timeout/retries/backoff
#: remain owned by ``LLMClient`` and are never repeated here.
SHOP_VOTE_PLAN_MAX_REPAIRS = 2

# ── rejection / repair codes (protocol values, not user text) ──────────────
REASON_PLANNER_INVALID = "planner_invalid"
REASON_INPUT_INVALID = "input_invalid"
REASON_POLICY_BOUNDS_INVALID = "policy_bounds_invalid"
REASON_QUORUM_BELOW_REQUIRED = "quorum_below_required"
REASON_QUORUM_UNREACHABLE = "quorum_unreachable"
REASON_ELECTORATE_UNVERIFIED = "electorate_unverified"
REASON_THRESHOLD_INVALID = "threshold_invalid"
REASON_APPROVAL_WEAKER = "approval_weaker_than_class"
REASON_THRESHOLD_UNSATISFIABLE = "threshold_unsatisfiable"
REASON_POLL_TOO_SHORT = "poll_too_short_for_class"
REASON_POLL_TOO_LONG = "poll_too_long"
REASON_MIN_OPEN_BELOW_CLASS = "min_open_below_class"
REASON_MIN_OPEN_EXCEEDS_POLL = "min_open_exceeds_poll"
REASON_EARLY_COMPLETION_UNPROVABLE = "early_completion_unprovable"
REASON_VALIDITY_MISSING = "validity_missing_for_urgent"
REASON_VALIDITY_SHORT = "validity_shorter_than_poll"
REASON_NOTIFICATION_BELOW_MIN = "notification_below_minimum"
REASON_NOTIFICATION_UNAVAILABLE = "notification_unavailable"
REASON_PIN_NOT_PERMITTED = "pin_not_permitted"
REASON_REMINDER_NOT_ALLOWED = "reminder_not_allowed"
REASON_TARGET_NOT_IN_CHAT = "target_not_in_chat"
REASON_BOT_RIGHTS_MISSING = "bot_rights_missing"
REASON_CAPABILITY_NOT_EXECUTABLE = "capability_not_executable"
REASON_EFFECT_MISMATCH = "effect_mismatch"
REASON_CONFLICTING_VOTE = "conflicting_vote"
REASON_CONFLICTING_ACTION = "conflicting_action"
REASON_RATIONALE_MISSING = "rationale_missing"
REASON_PARAMETERS_CONTRADICT = "parameters_contradict"
REASON_SMALL_CHAT_MODE_INVALID = "small_chat_mode_invalid"
REASON_UNPUBLISHABLE = "unpublishable"
REASON_ALREADY_RESTRICTED = "already_restricted_unhandled"

#: Model-correctable issues. Authority/electorate/conflict facts are not
#: something a language model may repair by rewording its JSON.
_REPAIRABLE_ISSUES = frozenset({
    REASON_PLANNER_INVALID,
    # Quorum is the model's central numeric choice; a below-minimum value is
    # repairable. Server facts (unreachable electorate/conflict/authority)
    # stay non-repairable below.
    REASON_QUORUM_BELOW_REQUIRED,
    REASON_THRESHOLD_INVALID,
    REASON_APPROVAL_WEAKER,
    REASON_THRESHOLD_UNSATISFIABLE,
    REASON_POLL_TOO_SHORT,
    REASON_POLL_TOO_LONG,
    REASON_MIN_OPEN_BELOW_CLASS,
    REASON_MIN_OPEN_EXCEEDS_POLL,
    REASON_EARLY_COMPLETION_UNPROVABLE,
    REASON_VALIDITY_MISSING,
    REASON_VALIDITY_SHORT,
    REASON_NOTIFICATION_BELOW_MIN,
    REASON_NOTIFICATION_UNAVAILABLE,
    REASON_PIN_NOT_PERMITTED,
    REASON_REMINDER_NOT_ALLOWED,
    REASON_RATIONALE_MISSING,
    REASON_PARAMETERS_CONTRADICT,
})

_ISSUE_DETAILS = {
    REASON_PLANNER_INVALID: "output does not match vote_plan/v1",
    REASON_INPUT_INVALID: "server input is not a vote_plan_input/v1 object",
    REASON_POLICY_BOUNDS_INVALID: "owner class bounds are invalid; fail closed",
    REASON_QUORUM_BELOW_REQUIRED:
        "quorum is below floor/share for the consequence class",
    REASON_QUORUM_UNREACHABLE:
        "required quorum exceeds voter_upper_bound (small-chat path)",
    REASON_ELECTORATE_UNVERIFIED:
        "electorate or confirmed roster is unknown below the class minimum",
    REASON_THRESHOLD_INVALID:
        "approval threshold is not a valid 0 <= num <= den fraction",
    REASON_APPROVAL_WEAKER:
        "approval threshold is weaker than the class minimum",
    REASON_THRESHOLD_UNSATISFIABLE:
        "strict threshold num == den can never hold",
    REASON_POLL_TOO_SHORT:
        "poll duration is below the class/global minimum",
    REASON_POLL_TOO_LONG:
        "poll duration is above the class/global maximum",
    REASON_MIN_OPEN_BELOW_CLASS:
        "minimum_open_seconds is below the class minimum",
    REASON_MIN_OPEN_EXCEEDS_POLL:
        "minimum_open_seconds exceeds the poll duration",
    REASON_EARLY_COMPLETION_UNPROVABLE:
        "early completion is deferred in v1 and cannot be proven",
    REASON_VALIDITY_MISSING:
        "proposal validity is required for this class/urgency",
    REASON_VALIDITY_SHORT:
        "proposal validity is shorter than the poll duration",
    REASON_NOTIFICATION_BELOW_MIN:
        "notification strategy is below the class minimum",
    REASON_NOTIFICATION_UNAVAILABLE:
        "requested notification strategy is not available",
    REASON_PIN_NOT_PERMITTED: "pinning is not permitted",
    REASON_REMINDER_NOT_ALLOWED:
        "reminder is not allowed or the poll is too short for it",
    REASON_TARGET_NOT_IN_CHAT: "target is not a confirmed present member",
    REASON_BOT_RIGHTS_MISSING: "bot lacks a required capability",
    REASON_CAPABILITY_NOT_EXECUTABLE:
        "capability/effect cannot produce a consequence class",
    REASON_EFFECT_MISMATCH:
        "policy effect/class does not match the resolved server intent",
    REASON_CONFLICTING_VOTE:
        "an active vote already targets the same scope",
    REASON_CONFLICTING_ACTION:
        "an active restriction/rule already targets the same scope",
    REASON_RATIONALE_MISSING: "rationale is empty",
    REASON_PARAMETERS_CONTRADICT:
        "start/poll/termination parameters contradict each other",
    REASON_SMALL_CHAT_MODE_INVALID:
        "decision_mode does not match the small-chat rules",
    REASON_UNPUBLISHABLE:
        "ordinary initiator cannot reach quorum; no bypass is granted",
    REASON_ALREADY_RESTRICTED:
        "target is already under an equal or stronger restriction",
}

# ── structural contracts ───────────────────────────────────────────────────
@dataclass(frozen=True)
class ApprovalThreshold:
    numerator: int
    denominator: int
    comparison: str

    def holds(self, yes: int, no: int) -> bool:
        """Integer-only approval test; floats/bools are not vote counts."""
        if type(yes) is not int or type(no) is not int:
            return False
        if yes < 0 or no < 0:
            return False
        valid = yes + no
        if valid <= 0 or self.denominator <= 0:
            return False
        left = yes * self.denominator
        right = self.numerator * valid
        if self.comparison == COMPARISON_STRICTLY_GREATER:
            return left > right
        if self.comparison == COMPARISON_AT_LEAST:
            return left >= right
        return False

    def as_dict(self) -> dict:
        return {"numerator": self.numerator,
                "denominator": self.denominator,
                "comparison": self.comparison}


@dataclass(frozen=True)
class ConsequenceClass:
    key: str
    reversibility: str
    duration_class: str
    target_scope: str
    required_rights: tuple[str, ...]
    grant_required: bool = False

    def as_dict(self) -> dict:
        return {
            "class": self.key,
            "reversibility": self.reversibility,
            "duration_class": self.duration_class,
            "target_scope": self.target_scope,
            "required_rights": list(self.required_rights),
            "grant_required": self.grant_required,
        }


@dataclass(frozen=True)
class ClassBounds:
    key: str
    floor: int
    share_ppm: int
    min_confirmed_people: int
    approval_numerator: int
    approval_denominator: int
    approval_comparison: str
    poll_min: int
    poll_max: int
    poll_default: int
    min_open: int
    validity_required: bool
    notification_minimum: str
    early_completion: bool = False
    light_mute_max_seconds: int = 300
    moderate_mute_max_seconds: int = 3600

    def as_dict(self) -> dict:
        return {
            "floor": self.floor,
            "share_ppm": self.share_ppm,
            "min_confirmed_people": self.min_confirmed_people,
            "approval_numerator": self.approval_numerator,
            "approval_denominator": self.approval_denominator,
            "approval_comparison": self.approval_comparison,
            "poll_min": self.poll_min,
            "poll_max": self.poll_max,
            "poll_default": self.poll_default,
            "min_open": self.min_open,
            "validity_required": self.validity_required,
            "notification_minimum": self.notification_minimum,
            "early_completion": self.early_completion,
            "light_mute_max_seconds": self.light_mute_max_seconds,
            "moderate_mute_max_seconds": self.moderate_mute_max_seconds,
        }


@dataclass(frozen=True)
class VotePlan:
    # Integration note (NOTIFY-01): the assembler must map
    # ``notification_strategy`` + ``pin_important`` + ``reminder_strategy``
    # into the notification policy. This schema is fixed by §2.2; the policy
    # module only validates the choice.
    urgency: str
    impact: str
    reversibility: str
    poll_duration_seconds: int
    quorum: int
    approval_threshold: ApprovalThreshold
    minimum_open_seconds: int
    early_completion: bool
    notification_strategy: str
    pin_important: bool
    reminder_strategy: str
    proposal_validity_seconds: int
    rationale: str
    schema: str = SCHEMA_PLAN

    def as_dict(self) -> dict:
        return {
            "schema": self.schema,
            "urgency": self.urgency,
            "impact": self.impact,
            "reversibility": self.reversibility,
            "poll_duration_seconds": self.poll_duration_seconds,
            "quorum": self.quorum,
            "approval_threshold": self.approval_threshold.as_dict(),
            "minimum_open_seconds": self.minimum_open_seconds,
            "early_completion": self.early_completion,
            "notification_strategy": self.notification_strategy,
            "pin_important": self.pin_important,
            "reminder_strategy": self.reminder_strategy,
            "proposal_validity_seconds": self.proposal_validity_seconds,
            "rationale": self.rationale,
        }


@dataclass(frozen=True)
class PolicyIssue:
    code: str
    constraint: str = ""
    detail: str = ""
    repairable: bool = True

    def as_dict(self) -> dict:
        return {"code": self.code, "constraint": self.constraint,
                "detail": self.detail, "repairable": self.repairable}


@dataclass(frozen=True)
class PolicyValidation:
    plan: VotePlan | None
    issues: tuple[PolicyIssue, ...]
    decision_mode: str = ""
    class_key: str = ""
    required_quorum: int | None = None

    @property
    def ok(self) -> bool:
        return self.plan is not None and not self.issues


@dataclass(frozen=True)
class PlannerOutcome:
    plan: VotePlan | None = None
    reason: str = ""
    detail: str = ""
    attempts: int = 0
    repaired: bool = False
    no_progress: bool = False
    fallback_used: bool = False
    issues: tuple[PolicyIssue, ...] = ()
    class_key: str = ""

    @property
    def ok(self) -> bool:
        return self.plan is not None


@dataclass(frozen=True)
class NotificationSettings:
    allow_mass_mentions: bool = True
    allow_pin: bool = True
    reminder_allowed: bool = True
    reminder_min_poll_seconds: int = 600
    require_minimum: bool = True
    quiet_hours: str = ""
    recently_active_available: bool = True
    known_members_available: bool = True
    broad_chat_available: bool = True


@dataclass(frozen=True)
class SmallChatSettings:
    microgroup_max_participants: int = 3
    microgroup_owner_confirmation: bool = True
    owner_direct_when_unreachable: bool = True


class PolicyBoundsError(ValueError):
    """Owner class bounds are malformed; serious decisions fail closed."""


# ── default owner-editable bounds (§2.3 table) ─────────────────────────────
def default_class_bounds() -> dict[str, ClassBounds]:
    return {
        CLASS_LIGHT: ClassBounds(
            key=CLASS_LIGHT, floor=2, share_ppm=0, min_confirmed_people=0,
            approval_numerator=1, approval_denominator=2,
            approval_comparison=COMPARISON_STRICTLY_GREATER,
            poll_min=120, poll_max=1800, poll_default=300, min_open=30,
            validity_required=True, notification_minimum=NOTIFY_NONE),
        CLASS_MODERATE: ClassBounds(
            key=CLASS_MODERATE, floor=3, share_ppm=10_000,
            min_confirmed_people=0,
            approval_numerator=1, approval_denominator=2,
            approval_comparison=COMPARISON_STRICTLY_GREATER,
            poll_min=300, poll_max=7200, poll_default=1800, min_open=60,
            validity_required=True,
            notification_minimum=NOTIFY_RECENTLY_ACTIVE),
        CLASS_SERIOUS: ClassBounds(
            key=CLASS_SERIOUS, floor=5, share_ppm=50_000,
            min_confirmed_people=5,
            approval_numerator=2, approval_denominator=3,
            approval_comparison=COMPARISON_STRICTLY_GREATER,
            poll_min=900, poll_max=43_200, poll_default=10_800, min_open=300,
            validity_required=False,
            notification_minimum=NOTIFY_KNOWN_MEMBERS),
        CLASS_SEVERE: ClassBounds(
            key=CLASS_SEVERE, floor=7, share_ppm=100_000,
            min_confirmed_people=7,
            approval_numerator=2, approval_denominator=3,
            approval_comparison=COMPARISON_STRICTLY_GREATER,
            poll_min=3600, poll_max=86_400, poll_default=21_600, min_open=600,
            validity_required=False,
            notification_minimum=NOTIFY_BROAD_CHAT),
    }


def default_class_bounds_dict() -> dict[str, dict]:
    return {key: value.as_dict()
            for key, value in default_class_bounds().items()}


def replace_bounds(bounds: ClassBounds, **changes) -> ClassBounds:
    return replace(bounds, **changes)


def _is_int(value: Any) -> bool:
    return type(value) is int


def _int_field(raw: Mapping, key: str, default: int) -> int:
    value = raw.get(key, default)
    if not _is_int(value):
        raise PolicyBoundsError(f"{key} must be an integer")
    return value


def _bool_field(raw: Mapping, key: str, default: bool) -> bool:
    value = raw.get(key, default)
    if not isinstance(value, bool):
        raise PolicyBoundsError(f"{key} must be a boolean")
    return value


def _str_field(raw: Mapping, key: str, default: str) -> str:
    value = raw.get(key, default)
    if not isinstance(value, str):
        raise PolicyBoundsError(f"{key} must be a string")
    return value


def _hot_int(key: str, default: int, minimum: int, maximum: int) -> int:
    raw = hot.get(key, default)
    if isinstance(raw, bool):
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return value if minimum <= value <= maximum else default


def _hot_bool(key: str, default: bool) -> bool:
    raw = hot.get(key, default)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return bool(raw)
    if isinstance(raw, str):
        token = raw.strip().lower()
        if token in ("1", "true", "on", "yes", "enabled"):
            return True
        if token in ("0", "false", "off", "no", "disabled"):
            return False
    return default


def _poll_limits() -> tuple[int, int]:
    """Native Telegram poll limits, owned by ``services.shop_votes``.

    Imported lazily: the v60 store/migration may import this module, and a
    top-level cycle would make the two owners unimportable together.
    """
    from services.shop_votes import MAX_POLL_SECONDS, MIN_POLL_SECONDS
    return MIN_POLL_SECONDS, MAX_POLL_SECONDS


def _validate_bounds(bounds: ClassBounds) -> ClassBounds:
    if bounds.key not in CONSEQUENCE_CLASSES:
        raise PolicyBoundsError("unknown consequence class")
    min_poll, max_poll = _poll_limits()
    if bounds.floor < 2:
        raise PolicyBoundsError("floor must be >= 2")
    if not 0 <= bounds.share_ppm <= 1_000_000:
        raise PolicyBoundsError("share_ppm must be 0..1_000_000")
    if bounds.min_confirmed_people < 0:
        raise PolicyBoundsError("min_confirmed_people must be >= 0")
    if not (0 < bounds.approval_numerator
            <= bounds.approval_denominator):
        raise PolicyBoundsError("approval must satisfy 0 < num <= den")
    if bounds.approval_comparison not in COMPARISONS:
        raise PolicyBoundsError("unknown approval comparison")
    if not (min_poll <= bounds.poll_min <= bounds.poll_max <= max_poll):
        raise PolicyBoundsError("poll bounds are outside the native timer")
    if not bounds.poll_min <= bounds.poll_default <= bounds.poll_max:
        raise PolicyBoundsError("poll default is outside class bounds")
    if not 0 <= bounds.min_open <= bounds.poll_max:
        raise PolicyBoundsError("min_open is outside [0, poll_max]")
    if bounds.notification_minimum not in NOTIFICATION_STRATEGIES:
        raise PolicyBoundsError("unknown notification minimum")
    if bounds.early_completion:
        # v1 rejects early completion; bounds cannot switch it on.
        raise PolicyBoundsError("early_completion_unprovable")
    if bounds.light_mute_max_seconds <= 0:
        raise PolicyBoundsError("light mute bound must be positive")
    if bounds.moderate_mute_max_seconds < bounds.light_mute_max_seconds:
        raise PolicyBoundsError("moderate mute bound is below the light bound")
    return bounds


def _parse_bounds(raw: Any) -> dict[str, ClassBounds]:
    defaults = default_class_bounds()
    if raw is None:
        return defaults
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise PolicyBoundsError("class_bounds is not valid JSON") from exc
    if not isinstance(raw, Mapping):
        raise PolicyBoundsError("class_bounds must be an object")
    parsed: dict[str, ClassBounds] = {}
    for key, default in defaults.items():
        override = raw.get(key)
        if override is None:
            parsed[key] = default
            continue
        if not isinstance(override, Mapping):
            raise PolicyBoundsError(f"{key} bounds must be an object")
        approval = override.get("approval")
        if isinstance(approval, Mapping):
            numerator = approval.get(
                "numerator", default.approval_numerator)
            denominator = approval.get(
                "denominator", default.approval_denominator)
            comparison = approval.get(
                "comparison", default.approval_comparison)
        else:
            numerator = override.get(
                "approval_numerator", default.approval_numerator)
            denominator = override.get(
                "approval_denominator", default.approval_denominator)
            comparison = override.get(
                "approval_comparison", default.approval_comparison)
        if not _is_int(numerator) or not _is_int(denominator):
            raise PolicyBoundsError("approval numerator/denominator "
                                    "must be integers")
        if not isinstance(comparison, str):
            raise PolicyBoundsError("approval comparison must be a string")
        bounds = ClassBounds(
            key=key,
            floor=_int_field(override, "floor", default.floor),
            share_ppm=_int_field(override, "share_ppm", default.share_ppm),
            min_confirmed_people=_int_field(
                override, "min_confirmed_people",
                default.min_confirmed_people),
            approval_numerator=numerator,
            approval_denominator=denominator,
            approval_comparison=comparison,
            poll_min=_int_field(override, "poll_min", default.poll_min),
            poll_max=_int_field(override, "poll_max", default.poll_max),
            poll_default=_int_field(
                override, "poll_default", default.poll_default),
            min_open=_int_field(override, "min_open", default.min_open),
            validity_required=_bool_field(
                override, "validity_required", default.validity_required),
            notification_minimum=_str_field(
                override, "notification_minimum",
                default.notification_minimum),
            early_completion=_bool_field(
                override, "early_completion", default.early_completion),
            light_mute_max_seconds=_int_field(
                override, "light_mute_max_seconds",
                default.light_mute_max_seconds),
            moderate_mute_max_seconds=_int_field(
                override, "moderate_mute_max_seconds",
                default.moderate_mute_max_seconds),
        )
        parsed[key] = _validate_bounds(bounds)
    return parsed


def _owner_mute_thresholds() -> tuple[int, int]:
    """Owner-editable light/moderate mute boundaries (§2.7 settings)."""
    limit = (1 << 63) - 1
    light = _hot_int("shop.votes.short_effect_seconds", 300, 1, limit)
    moderate = _hot_int("shop.votes.moderate_effect_seconds", 3600, 1, limit)
    if moderate < light:
        moderate = light
    return light, moderate


def resolve_class_bounds(
    plan_input: Mapping[str, Any] | None = None, *,
    bounds: Mapping[str, ClassBounds] | None = None,
) -> dict[str, ClassBounds]:
    """Resolve class bounds from an explicit override, input or owner settings.

    The structured input may carry a server-built ``policy_bounds`` snapshot;
    otherwise the owner global ``shop.votes.class_bounds`` JSON is used. The
    two separate mute-boundary settings stay canonical for light/moderate.
    """
    if bounds is not None:
        # Explicit snapshots are trusted as-is: an assembler that freezes
        # bounds must include the owner mute boundaries in the snapshot.
        return _parse_bounds({
            key: value.as_dict() if isinstance(value, ClassBounds) else value
            for key, value in bounds.items()})
    raw = None
    if isinstance(plan_input, Mapping):
        raw = plan_input.get("policy_bounds")
        if raw is None and isinstance(plan_input.get("class_bounds"), Mapping):
            raw = plan_input.get("class_bounds")
    if raw is None:
        raw = hot.get("shop.votes.class_bounds", None)
    parsed = _parse_bounds(raw)
    light, moderate = _owner_mute_thresholds()
    return {
        key: replace(value, light_mute_max_seconds=light,
                     moderate_mute_max_seconds=moderate)
        for key, value in parsed.items()
    }


# ── consequence class ──────────────────────────────────────────────────────
_SPEND_RIGHTS = {
    "mute": ("can_restrict_members",),
    "kick": ("can_restrict_members",),
    "ban": ("can_restrict_members",),
    "delete_message": ("can_delete_messages",),
    "delete_new_messages": ("can_delete_messages",),
    "personality_change": ("managed_action_gate",),
}
_KNOWN_CAPABILITIES = frozenset(_SPEND_RIGHTS)


def classify_consequence(
    capability: Any,
    *,
    duration_seconds: Any = None,
    effective_total_seconds: Any = None,
    effect_duration_seconds: Any = None,
    cadence: Any = 1,
    target_scope: str = "member",
    bounds: Mapping[str, ClassBounds] | None = None,
    indefinite: Any = False,
) -> ConsequenceClass | None:
    """Deterministic capability + effect → class (owner-editable thresholds).

    ``effective_total_seconds`` is the *accumulated* logical impact when a new
    finite purchase is added to an already active compatible restriction
    (``existing remaining + purchased``).  Classifying only the newest slice
    would let a series of short purchases stay below the collective-consent
    threshold while the actual restriction keeps growing (§14).  The server
    computes this value; the model never supplies the class.

    ``None`` means the effect cannot be executed/classified. This is a
    capability table, not a phrase table: the model never supplies the class.
    """
    name = str(capability or "").strip().lower()
    if name not in _KNOWN_CAPABILITIES:
        return None
    effect_bounds = bounds or default_class_bounds()
    light = effect_bounds[CLASS_LIGHT]
    moderate = effect_bounds[CLASS_MODERATE]
    finite = _is_int(duration_seconds) and duration_seconds > 0
    duration = int(duration_seconds) if _is_int(duration_seconds) else None
    projected = (int(effective_total_seconds)
                 if _is_int(effective_total_seconds)
                 and int(effective_total_seconds) > 0 else None)
    # The class is a property of the actual state change, not only of the
    # latest invoice line.  A larger total can only raise the class; it can
    # never be used to weaken an already heavier concrete slice.
    per_occurrence = (int(effect_duration_seconds)
                      if _is_int(effect_duration_seconds)
                      and int(effect_duration_seconds) > 0 else None)
    impact_duration = duration
    if projected is not None or per_occurrence is not None:
        impact_duration = max(int(duration or 0), int(projected or 0),
                              int(per_occurrence or 0))
    scope = target_scope if target_scope in TARGET_SCOPES else "member"
    permanent = bool(indefinite)

    rights = _SPEND_RIGHTS[name]
    if permanent and name not in ("mute", "ban"):
        # Only the capabilities with a real permanent executor are classifiable
        # as indefinite; the rest genuinely remain unsupported.
        return None
    if name == "mute":
        if permanent:
            return ConsequenceClass(CLASS_SERIOUS, "reversible_with_effort",
                                    "permanent", scope, rights)
        if impact_duration is None:
            return None
        if impact_duration <= light.light_mute_max_seconds:
            return ConsequenceClass(CLASS_LIGHT, "reversible", "short", scope,
                                    rights)
        if impact_duration <= moderate.moderate_mute_max_seconds:
            return ConsequenceClass(CLASS_MODERATE, "reversible", "bounded",
                                    scope, rights)
        return ConsequenceClass(CLASS_SERIOUS, "reversible", "long", scope,
                                rights)
    if name == "delete_message":
        return ConsequenceClass(CLASS_LIGHT, "reversible_with_effort", "short",
                                "message", rights)
    if name == "delete_new_messages":
        return ConsequenceClass(CLASS_SERIOUS, "reversible_with_effort",
                                "bounded", scope, rights)
    if name in ("unmute", "unban"):
        # Authorized lift of an existing restriction; cannot itself ban or
        # restrict anyone, so it is the light reversible class.
        return ConsequenceClass(CLASS_LIGHT, "reversible", "short", scope,
                                rights)
    if name == "kick":
        return ConsequenceClass(CLASS_SERIOUS, "reversible_with_effort",
                                "short", scope, rights)
    if name == "ban":
        if finite:
            return ConsequenceClass(CLASS_SERIOUS, "reversible_with_effort",
                                    "bounded", scope, rights)
        return ConsequenceClass(CLASS_SEVERE, "irreversible", "permanent",
                                scope, rights)
    if name == "personality_change":
        if finite:
            return ConsequenceClass(CLASS_SERIOUS, "reversible", "bounded",
                                    "chat", rights, grant_required=True)
        return ConsequenceClass(CLASS_SEVERE, "reversible_with_effort",
                                "permanent", "chat", rights,
                                grant_required=True)
    return None


# ── exact integer quorum ───────────────────────────────────────────────────
def consequence_for_input(
        plan_input: Mapping, *, bounds: Mapping[str, ClassBounds] | None = None
) -> tuple[ConsequenceClass | None, list[PolicyIssue]]:
    """Public wrapper for the server-side consequence of a plan input."""
    resolved = resolve_class_bounds(plan_input, bounds=bounds)
    return _class_for_action(plan_input, resolved)


def required_quorum(class_bounds: ClassBounds,
                    eligible_voters: int | None) -> int | None:
    """``max(floor, ceil(eligible * share_ppm / 1_000_000))``.

    No float arithmetic: the ceiling is integer division. ``None`` means the
    share cannot be verified because the electorate is unknown; only the
    zero-share light class may fall back to its floor.
    """
    if class_bounds.share_ppm <= 0:
        return class_bounds.floor
    if not _is_int(eligible_voters) or eligible_voters < 0:
        return None
    numerator = eligible_voters * class_bounds.share_ppm
    share = (numerator + 999_999) // 1_000_000
    return max(class_bounds.floor, share)


def _fraction_cmp(num: int, den: int, ref_num: int, ref_den: int) -> int:
    left = num * ref_den
    right = ref_num * den
    return (left > right) - (left < right)


def threshold_weaker_than_class(
    threshold: ApprovalThreshold, class_bounds: ClassBounds
) -> bool:
    cmp = _fraction_cmp(threshold.numerator, threshold.denominator,
                        class_bounds.approval_numerator,
                        class_bounds.approval_denominator)
    if cmp < 0:
        return True
    if (cmp == 0
            and class_bounds.approval_comparison
            == COMPARISON_STRICTLY_GREATER
            and threshold.comparison == COMPARISON_AT_LEAST):
        return True
    return False


# ── strict parser for model output ─────────────────────────────────────────
def _issue(code: str, constraint: str = "") -> PolicyIssue:
    return PolicyIssue(code=code, constraint=constraint,
                       detail=_ISSUE_DETAILS.get(code, code),
                       repairable=code in _REPAIRABLE_ISSUES)


def _parse_enum(raw: Mapping, key: str, allowed: Sequence[str],
                issues: list[PolicyIssue]) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or value not in allowed:
        issues.append(_issue(REASON_PLANNER_INVALID, key))
        return ""
    return value


def _parse_int(raw: Mapping, key: str, issues: list[PolicyIssue]) -> int:
    value = raw.get(key)
    if not _is_int(value):
        issues.append(_issue(REASON_PLANNER_INVALID, key))
        return 0
    return value


def parse_vote_plan(raw: Any) -> tuple[VotePlan | None, tuple[PolicyIssue, ...]]:
    """Strict ``vote_plan/v1`` parser: unknown fields ignored, missing/invalid
    required fields reject the whole plan; bool is never accepted as int."""
    if not isinstance(raw, Mapping):
        return None, (_issue(REASON_PLANNER_INVALID, "<root>"),)
    issues: list[PolicyIssue] = []
    if raw.get("schema") != SCHEMA_PLAN:
        issues.append(_issue(REASON_PLANNER_INVALID, "schema"))
    urgency = _parse_enum(raw, "urgency", URGENCY_VALUES, issues)
    impact = _parse_enum(raw, "impact", IMPACT_VALUES, issues)
    reversibility = _parse_enum(raw, "reversibility", REVERSIBILITY_LEVELS,
                                issues)
    poll = _parse_int(raw, "poll_duration_seconds", issues)
    quorum = _parse_int(raw, "quorum", issues)
    min_open = _parse_int(raw, "minimum_open_seconds", issues)
    validity = _parse_int(raw, "proposal_validity_seconds", issues)
    early = raw.get("early_completion")
    if not isinstance(early, bool):
        issues.append(_issue(REASON_PLANNER_INVALID, "early_completion"))
        early = False
    pin = raw.get("pin_important")
    if not isinstance(pin, bool):
        issues.append(_issue(REASON_PLANNER_INVALID, "pin_important"))
        pin = False
    notification = _parse_enum(raw, "notification_strategy",
                               NOTIFICATION_STRATEGIES, issues)
    reminder = _parse_enum(raw, "reminder_strategy", REMINDER_STRATEGIES,
                           issues)
    rationale = raw.get("rationale", "")
    if not isinstance(rationale, str):
        issues.append(_issue(REASON_PLANNER_INVALID, "rationale"))
        rationale = ""
    threshold_raw = raw.get("approval_threshold")
    numerator = denominator = 0
    comparison = ""
    if not isinstance(threshold_raw, Mapping):
        issues.append(_issue(REASON_PLANNER_INVALID, "approval_threshold"))
    else:
        numerator = _parse_int(threshold_raw, "numerator", issues)
        denominator = _parse_int(threshold_raw, "denominator", issues)
        # The closed comparison enum is a validator rule (V3), not a parser
        # type rule: an unknown token is threshold_invalid, not planner_invalid.
        comparison_raw = threshold_raw.get("comparison")
        if not isinstance(comparison_raw, str):
            issues.append(_issue(REASON_PLANNER_INVALID, "comparison"))
        else:
            comparison = comparison_raw
    if issues:
        return None, tuple(issues)
    return VotePlan(
        urgency=urgency,
        impact=impact,
        reversibility=reversibility,
        poll_duration_seconds=poll,
        quorum=quorum,
        approval_threshold=ApprovalThreshold(
            numerator, denominator, comparison),
        minimum_open_seconds=min_open,
        early_completion=early,
        notification_strategy=notification,
        pin_important=pin,
        reminder_strategy=reminder,
        proposal_validity_seconds=validity,
        rationale=rationale,
    ), ()


# ── server facts extraction ────────────────────────────────────────────────
def _mapping(value: Any) -> Mapping:
    return value if isinstance(value, Mapping) else {}


def _opt_int(value: Any) -> int | None:
    return value if _is_int(value) else None


def _opt_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _participant_count(plan_input: Mapping) -> int | None:
    participation = _mapping(plan_input.get("participation"))
    value = _opt_int(participation.get("participant_count"))
    if value is None:
        value = _opt_int(plan_input.get("participant_count"))
    return value


def _eligible(plan_input: Mapping) -> int | None:
    participation = _mapping(plan_input.get("participation"))
    roster = _mapping(plan_input.get("roster"))
    for source, key in ((participation, "eligible_voters"),
                        (roster, "eligible_voters")):
        value = _opt_int(source.get(key))
        if value is not None:
            return value
    return None


def _confirmed_people(plan_input: Mapping) -> int | None:
    roster = _mapping(plan_input.get("roster"))
    value = _opt_int(roster.get("confirmed_people"))
    if value is not None:
        return value
    return _opt_int(_mapping(plan_input.get("participation"))
                    .get("confirmed_people"))


def _known_bots(plan_input: Mapping) -> int | None:
    roster = _mapping(plan_input.get("roster"))
    value = _opt_int(roster.get("known_bots"))
    if value is not None:
        return value
    value = _opt_int(_mapping(plan_input.get("participation")).get("known_bots"))
    return value


def _voter_upper_bound(plan_input: Mapping) -> int | None:
    roster = _mapping(plan_input.get("roster"))
    value = _opt_int(roster.get("voter_upper_bound"))
    if value is not None:
        return value
    eligible = _eligible(plan_input)
    if eligible is None:
        return None
    known = _known_bots(plan_input)
    return max(0, eligible - (known or 0))


def _initiator_is_owner(plan_input: Mapping) -> bool:
    action = _mapping(plan_input.get("action"))
    for source in (action, _mapping(action.get("initiator")),
                   _mapping(plan_input.get("participation")),
                   _mapping(plan_input.get("roster"))):
        value = _opt_bool(source.get("initiator_is_owner"))
        if value is not None:
            return value
    return False


def _plan_settings() -> SmallChatSettings:
    return SmallChatSettings(
        microgroup_max_participants=_hot_int(
            "shop.votes.small_chat.microgroup_max_participants", 3, 0,
            (1 << 63) - 1),
        microgroup_owner_confirmation=_hot_bool(
            "shop.votes.microgroup_owner_confirmation", True),
        owner_direct_when_unreachable=_hot_bool(
            "shop.votes.small_chat.owner_direct_when_unreachable", True),
    )


def _notification_settings() -> NotificationSettings:
    min_poll, max_poll = _poll_limits()
    return NotificationSettings(
        allow_mass_mentions=_hot_bool(
            "shop.votes.notify.allow_mass_mentions", True),
        allow_pin=_hot_bool("shop.votes.notify.allow_pin", True),
        reminder_allowed=_hot_bool(
            "shop.votes.notify.reminder_allowed", True),
        reminder_min_poll_seconds=_hot_int(
            "shop.votes.notify.reminder_min_poll_seconds", 600,
            min_poll, max_poll),
        require_minimum=_hot_bool(
            "shop.votes.notify.require_minimum", True),
        quiet_hours=str(hot.get("shop.votes.notify.quiet_hours", "") or ""),
    )


def _fallback_mode() -> str:
    value = str(hot.get("shop.votes.fallback_mode", "class_defaults") or "")
    return value if value in ("class_defaults", "fixed_legacy", "refuse") \
        else "class_defaults"


def _finite_impact_total(effect: Mapping) -> int | None:
    """Accumulated finite impact from the server effect document.

    ``projected_total_seconds`` is authoritative when present.  If an older
    producer supplied only ``existing_remaining_seconds``, combine it with the
    purchased slice so the class still reflects the actual remaining impact.
    """
    projected = effect.get("projected_total_seconds")
    if _is_int(projected) and int(projected) > 0:
        return int(projected)
    remaining = effect.get("existing_remaining_seconds")
    duration = effect.get("duration_seconds")
    if _is_int(remaining) and _is_int(duration) \
            and int(remaining) > 0 and int(duration) > 0:
        return int(remaining) + int(duration)
    return None


def _class_for_action(
    plan_input: Mapping,
    bounds: Mapping[str, ClassBounds],
) -> tuple[ConsequenceClass | None, list[PolicyIssue]]:
    action = _mapping(plan_input.get("action"))
    effect = _mapping(action.get("effect"))
    consequence = classify_consequence(
        action.get("capability"),
        duration_seconds=effect.get("duration_seconds"),
        effective_total_seconds=_finite_impact_total(effect),
        effect_duration_seconds=effect.get("effect_duration_seconds"),
        cadence=effect.get("cadence", 1),
        target_scope=str(action.get("target_scope")
                         or effect.get("target_scope") or "member"),
        bounds=bounds)
    issues: list[PolicyIssue] = []
    if consequence is None:
        issues.append(_issue(REASON_CAPABILITY_NOT_EXECUTABLE,
                             "capability/effect"))
        return None, issues
    declared = _mapping(action.get("server_consequence")).get("class")
    if declared is not None and declared != consequence.key:
        # Classes are server-derived; a disagreement is an effect mismatch,
        # never permission for the model to move a serious action down.
        issues.append(_issue(REASON_EFFECT_MISMATCH, "server_consequence.class"))
        return None, issues
    return consequence, issues


def _target_facts(plan_input: Mapping) -> tuple[bool, int | None]:
    action = _mapping(plan_input.get("action"))
    target = action.get("target")
    if not isinstance(target, Mapping):
        return False, None
    present = target.get("user_present")
    confirmed = target.get("confirmed")
    if present is False or confirmed is False:
        return False, _opt_int(target.get("user_id"))
    if present is not True and confirmed is not True:
        # No confirmed target fact at all: fail closed, never guess.
        return False, _opt_int(target.get("user_id"))
    return True, _opt_int(target.get("user_id"))


def _effect_mismatch(
    plan_input: Mapping,
    resolved_effect: Mapping | None,
) -> bool:
    if not isinstance(resolved_effect, Mapping):
        return False
    action = _mapping(plan_input.get("action"))
    effect = _mapping(action.get("effect"))
    capability = str(action.get("capability") or "").lower()
    if str(resolved_effect.get("capability") or "").lower() != capability:
        return True
    if "duration_seconds" in resolved_effect:
        expected_duration = _opt_int(effect.get("duration_seconds"))
        resolved_duration = _opt_int(resolved_effect.get("duration_seconds"))
        if expected_duration != resolved_duration:
            return True
    if "indefinite" in resolved_effect:
        if bool(effect.get("indefinite")) != bool(
                resolved_effect.get("indefinite")):
            return True
    if "match_media" in resolved_effect:
        if str(effect.get("match_media") or "") != str(
                resolved_effect.get("match_media") or ""):
            return True
    if "effect_duration_seconds" in resolved_effect:
        if _opt_int(effect.get("effect_duration_seconds")) != _opt_int(
                resolved_effect.get("effect_duration_seconds")):
            return True
    if "schedule" in resolved_effect:
        if dict(effect.get("schedule") or {}) != dict(
                resolved_effect.get("schedule") or {}):
            return True
    _, target_user_id = _target_facts(plan_input)
    resolved_target = _opt_int(resolved_effect.get("target_user_id"))
    if (target_user_id is not None and resolved_target is not None
            and target_user_id != resolved_target):
        return True
    return False


def _rights_missing(plan_input: Mapping,
                    consequence: ConsequenceClass) -> list[str]:
    action = _mapping(plan_input.get("action"))
    rights = _mapping(action.get("bot_rights"))
    missing = []
    for name in consequence.required_rights:
        if name == "managed_action_gate":
            # Grant authority is checked by the existing grant/runtime seam.
            continue
        if rights.get(name) is not True:
            missing.append(name)
    return missing


def _start_time_issue(plan_input: Mapping) -> bool:
    action = _mapping(plan_input.get("action"))
    raw = action.get("start_time", "now")
    if not isinstance(raw, str):
        return True
    token = raw.strip()
    if not token:
        return True
    if token.lower() == "now":
        return False
    try:
        datetime.fromisoformat(token.replace("Z", "+00:00"))
    except ValueError:
        return True
    return False


def _conflict_issues(
    plan_input: Mapping,
    *,
    now: int | None,
) -> list[PolicyIssue]:
    issues: list[PolicyIssue] = []
    action = _mapping(plan_input.get("action"))
    target_key = action.get("target_key") or plan_input.get("target_key")
    target_scope = (action.get("target_scope")
                    or _mapping(action.get("effect")).get("target_scope"))
    active_votes = list(plan_input.get("active_votes") or ())
    # The contract also carries current votes inside the participation profile;
    # accept both snapshots without duplicating the profile service.
    active_votes.extend(
        _mapping(plan_input.get("participation")).get("active_votes") or ())
    seen_votes: set[tuple[str, str]] = set()
    for raw_vote in active_votes:
        vote = _mapping(raw_vote)
        signature = (str(vote.get("target_key") or ""),
                     str(vote.get("target_scope") or ""))
        if signature in seen_votes:
            continue
        seen_votes.add(signature)
        if target_key and vote.get("target_key") == target_key:
            if not target_scope or vote.get("target_scope") in (
                    None, "", target_scope):
                issues.append(_issue(REASON_CONFLICTING_VOTE,
                                     "active_votes.target_key"))
                break
    for service in plan_input.get("active_services") or ():
        service = _mapping(service)
        if not target_key or service.get("target_key") != target_key:
            continue
        ends_at = _opt_int(service.get("ends_at"))
        if ends_at is None or now is None or ends_at > now:
            issues.append(_issue(REASON_CONFLICTING_ACTION,
                                 "active_services.target_key"))
            break
    if _mapping(action).get("already_restricted") is True:
        issues.append(_issue(REASON_ALREADY_RESTRICTED, "target"))
    return issues


# ── decision mode (small-chat rules, §2.3) ─────────────────────────────────
def resolve_decision_mode(
    plan_input: Mapping[str, Any],
    *,
    required: int | None,
    voter_upper_bound: int | None,
    participant_count: int | None,
    settings: SmallChatSettings | None = None,
) -> str:
    settings = settings or _plan_settings()
    if (settings.microgroup_owner_confirmation
            and participant_count is not None
            and participant_count <= settings.microgroup_max_participants):
        return DECISION_MICROGROUP
    if required is not None and voter_upper_bound is not None \
            and voter_upper_bound < required:
        if settings.owner_direct_when_unreachable \
                and _initiator_is_owner(plan_input):
            return DECISION_OWNER_DIRECT
        return DECISION_UNPUBLISHABLE
    return DECISION_POLL


def _notification_issues(
    plan: VotePlan,
    class_bounds: ClassBounds,
    notification: NotificationSettings,
) -> list[PolicyIssue]:
    issues: list[PolicyIssue] = []
    strategy = plan.notification_strategy
    minimum = class_bounds.notification_minimum
    minimum_rank = _NOTIFY_RANK.get(minimum, 0)
    rank = _NOTIFY_RANK.get(strategy, 0)
    if strategy == NOTIFY_BROAD_CHAT and (
            not notification.allow_mass_mentions
            or not notification.broad_chat_available):
        issues.append(_issue(REASON_NOTIFICATION_UNAVAILABLE, "broad_chat"))
    if plan.pin_important and not notification.allow_pin:
        issues.append(_issue(REASON_PIN_NOT_PERMITTED, "pin_important"))
    if plan.reminder_strategy != REMINDER_NONE:
        if not notification.reminder_allowed:
            issues.append(_issue(REASON_REMINDER_NOT_ALLOWED,
                                 "reminder_allowed"))
        elif plan.poll_duration_seconds < \
                notification.reminder_min_poll_seconds:
            issues.append(_issue(REASON_REMINDER_NOT_ALLOWED,
                                 "reminder_min_poll_seconds"))

    if class_bounds.key == CLASS_MODERATE:
        # The moderate minimum is a preference, not a hard gate: a quiet/new
        # chat may fall back to known_members or none with coverage_partial.
        if notification.recently_active_available and rank < minimum_rank:
            issues.append(_issue(REASON_NOTIFICATION_BELOW_MIN,
                                 "recently_active"))
        return issues
    if class_bounds.key not in (CLASS_SERIOUS, CLASS_SEVERE):
        return issues
    effective_min = minimum_rank
    if class_bounds.key == CLASS_SEVERE and (
            not notification.allow_mass_mentions
            or not notification.broad_chat_available):
        # The contract's fallback for severe is known_members + target.
        effective_min = _NOTIFY_RANK[NOTIFY_KNOWN_MEMBERS]
    if effective_min and not notification.require_minimum:
        # The owner explicitly disabled the hard minimum.
        effective_min = 0
    if effective_min and rank < effective_min:
        issues.append(_issue(REASON_NOTIFICATION_BELOW_MIN, minimum))
    if (effective_min >= _NOTIFY_RANK[NOTIFY_KNOWN_MEMBERS]
            and rank >= _NOTIFY_RANK[NOTIFY_KNOWN_MEMBERS]
            and not notification.known_members_available):
        issues.append(_issue(REASON_NOTIFICATION_UNAVAILABLE,
                             "known_members"))
    return issues


# ── validator ──────────────────────────────────────────────────────────────
class VotePolicyValidator:
    """Deterministic policy validation; no model call happens here."""

    def __init__(
        self,
        *,
        bounds: Mapping[str, ClassBounds] | None = None,
        notification: NotificationSettings | None = None,
        small_chat: SmallChatSettings | None = None,
    ):
        self._bounds_override = bounds
        self._notification_override = notification
        self._small_chat_override = small_chat

    def validate(
        self,
        plan: VotePlan | Mapping[str, Any] | Any,
        plan_input: Mapping[str, Any],
        *,
        decision_mode: str | None = None,
        resolved_effect: Mapping[str, Any] | None = None,
        now: int | None = None,
        notification: NotificationSettings | None = None,
        small_chat: SmallChatSettings | None = None,
    ) -> PolicyValidation:
        if not isinstance(plan_input, Mapping):
            return PolicyValidation(
                plan=None,
                issues=(_issue(REASON_INPUT_INVALID, "<root>"),))
        try:
            bounds = resolve_class_bounds(
                plan_input, bounds=self._bounds_override)
        except PolicyBoundsError as exc:
            return PolicyValidation(
                plan=None,
                issues=(_issue(REASON_POLICY_BOUNDS_INVALID, str(exc)),))
        if not isinstance(plan, VotePlan):
            if isinstance(plan, Mapping):
                parsed, issues = parse_vote_plan(plan)
                if parsed is None:
                    return PolicyValidation(plan=None, issues=issues)
                plan = parsed
            else:
                return PolicyValidation(
                    plan=None,
                    issues=(_issue(REASON_PLANNER_INVALID, "<root>"),))

        issues: list[PolicyIssue] = []
        consequence, class_issues = _class_for_action(plan_input, bounds)
        issues.extend(class_issues)
        if consequence is None:
            return PolicyValidation(
                plan=None, issues=tuple(issues),
                decision_mode=decision_mode or "")
        class_bounds = bounds[consequence.key]

        eligible = _eligible(plan_input)
        voter_upper_bound = _voter_upper_bound(plan_input)
        confirmed = _confirmed_people(plan_input)
        participant_count = _participant_count(plan_input)
        required = required_quorum(class_bounds, eligible)
        settings = (small_chat or self._small_chat_override
                    or _plan_settings())
        expected_mode = resolve_decision_mode(
            plan_input, required=required,
            voter_upper_bound=voter_upper_bound,
            participant_count=participant_count, settings=settings)
        mode = decision_mode or expected_mode
        if mode not in DECISION_MODES:
            issues.append(_issue(REASON_SMALL_CHAT_MODE_INVALID,
                                 "decision_mode"))
            mode = expected_mode

        # ── electorate / quorum / roster gate ─────────────────────────────
        if mode == DECISION_POLL:
            if eligible is None:
                if consequence.key == CLASS_LIGHT:
                    if plan.quorum < class_bounds.floor:
                        issues.append(_issue(
                            REASON_QUORUM_BELOW_REQUIRED,
                            f"required={class_bounds.floor} "
                            f"proposed={plan.quorum}"))
                    elif plan.quorum > class_bounds.floor:
                        issues.append(_issue(REASON_ELECTORATE_UNVERIFIED,
                                             "eligible unknown"))
                else:
                    issues.append(_issue(REASON_ELECTORATE_UNVERIFIED,
                                         "eligible unknown"))
            else:
                if required is not None and plan.quorum < required:
                    issues.append(_issue(
                        REASON_QUORUM_BELOW_REQUIRED,
                        f"required={required} proposed={plan.quorum}"))
                if (voter_upper_bound is not None
                        and required is not None
                        and required > voter_upper_bound):
                    issues.append(_issue(REASON_QUORUM_UNREACHABLE,
                                         f"required={required} "
                                         f"upper={voter_upper_bound}"))
                elif (voter_upper_bound is not None
                      and plan.quorum > voter_upper_bound):
                    issues.append(_issue(REASON_QUORUM_UNREACHABLE,
                                         f"upper={voter_upper_bound}"))
                if (consequence.key in (CLASS_SERIOUS, CLASS_SEVERE)
                        and required is not None
                        and voter_upper_bound is not None
                        and required <= voter_upper_bound):
                    gate = min(class_bounds.min_confirmed_people,
                               voter_upper_bound)
                    if confirmed is None or confirmed < gate:
                        issues.append(_issue(REASON_ELECTORATE_UNVERIFIED,
                                             f"confirmed>={gate}"))
        elif mode == DECISION_OWNER_DIRECT:
            if eligible is None or voter_upper_bound is None:
                issues.append(_issue(REASON_ELECTORATE_UNVERIFIED,
                                     "owner_direct electorate"))
            if not _initiator_is_owner(plan_input) \
                    or not settings.owner_direct_when_unreachable:
                issues.append(_issue(REASON_SMALL_CHAT_MODE_INVALID,
                                     "owner_direct"))
        elif mode == DECISION_MICROGROUP:
            if participant_count is None:
                issues.append(_issue(REASON_SMALL_CHAT_MODE_INVALID,
                                     "microgroup participant_count"))
        else:  # unpublishable
            issues.append(_issue(REASON_UNPUBLISHABLE, "ordinary initiator"))

        if decision_mode and decision_mode != expected_mode:
            # A caller (not the model) may only choose the server-derived mode.
            if decision_mode != DECISION_UNPUBLISHABLE:
                issues.append(_issue(REASON_SMALL_CHAT_MODE_INVALID,
                                     "decision_mode"))
        if expected_mode == DECISION_MICROGROUP \
                and mode != DECISION_MICROGROUP:
            issues.append(_issue(REASON_SMALL_CHAT_MODE_INVALID,
                                 "microgroup required"))
        if expected_mode == DECISION_OWNER_DIRECT \
                and mode not in (DECISION_OWNER_DIRECT,
                                 DECISION_UNPUBLISHABLE):
            issues.append(_issue(REASON_QUORUM_UNREACHABLE,
                                 "owner_direct required"))

        # ── class bounds / threshold / duration ───────────────────────────
        min_poll, max_poll = _poll_limits()
        poll = plan.poll_duration_seconds
        if poll < max(min_poll, class_bounds.poll_min):
            issues.append(_issue(REASON_POLL_TOO_SHORT, "poll"))
        elif poll > min(max_poll, class_bounds.poll_max):
            issues.append(_issue(REASON_POLL_TOO_LONG, "poll"))

        if plan.minimum_open_seconds < class_bounds.min_open:
            issues.append(_issue(REASON_MIN_OPEN_BELOW_CLASS, "min_open"))
        if plan.minimum_open_seconds > poll:
            issues.append(_issue(REASON_MIN_OPEN_EXCEEDS_POLL, "min_open"))

        if plan.early_completion and not EARLY_COMPLETION_SUPPORTED:
            issues.append(_issue(REASON_EARLY_COMPLETION_UNPROVABLE,
                                 "early_completion"))

        threshold = plan.approval_threshold
        if (not _is_int(threshold.numerator)
                or not _is_int(threshold.denominator)
                or threshold.denominator <= 0
                or threshold.numerator < 0
                or threshold.numerator > threshold.denominator
                or threshold.comparison not in COMPARISONS):
            issues.append(_issue(REASON_THRESHOLD_INVALID, "approval"))
        else:
            if threshold_weaker_than_class(threshold, class_bounds):
                issues.append(_issue(REASON_APPROVAL_WEAKER, "approval"))
            if (threshold.comparison == COMPARISON_STRICTLY_GREATER
                    and threshold.numerator == threshold.denominator):
                issues.append(_issue(REASON_THRESHOLD_UNSATISFIABLE,
                                     "approval"))

        needs_validity = (class_bounds.validity_required
                          or plan.urgency == "high")
        if plan.proposal_validity_seconds < 0:
            issues.append(_issue(REASON_PARAMETERS_CONTRADICT, "validity"))
        elif needs_validity and plan.proposal_validity_seconds <= 0:
            issues.append(_issue(REASON_VALIDITY_MISSING, "validity"))
        elif (plan.proposal_validity_seconds > 0
              and plan.proposal_validity_seconds < poll):
            issues.append(_issue(REASON_VALIDITY_SHORT, "validity"))

        if not str(plan.rationale or "").strip():
            issues.append(_issue(REASON_RATIONALE_MISSING, "rationale"))
        if _start_time_issue(plan_input):
            issues.append(_issue(REASON_PARAMETERS_CONTRADICT, "start_time"))

        # ── authority / effect / conflicts ────────────────────────────────
        target_ok, _ = _target_facts(plan_input)
        if not target_ok:
            issues.append(_issue(REASON_TARGET_NOT_IN_CHAT, "target"))
        missing_rights = _rights_missing(plan_input, consequence)
        if missing_rights:
            issues.append(_issue(REASON_BOT_RIGHTS_MISSING,
                                 ",".join(missing_rights)))
        bot_rights = _mapping(
            _mapping(plan_input.get("action")).get("bot_rights"))
        if mode == DECISION_POLL and bot_rights.get("can_send_polls") is not True:
            issues.append(_issue(REASON_BOT_RIGHTS_MISSING, "can_send_polls"))
        if plan.pin_important and bot_rights.get("can_pin_messages") is not True:
            issues.append(_issue(REASON_PIN_NOT_PERMITTED,
                                 "can_pin_messages"))
        if _effect_mismatch(plan_input, resolved_effect):
            issues.append(_issue(REASON_EFFECT_MISMATCH, "resolved_effect"))
        issues.extend(_conflict_issues(plan_input, now=now))
        notif = (notification or self._notification_override
                 or _notification_settings())
        issues.extend(_notification_issues(plan, class_bounds, notif))

        deduped: list[PolicyIssue] = []
        seen: set[tuple[str, str]] = set()
        for issue in issues:
            signature = (issue.code, issue.constraint)
            if signature in seen:
                continue
            seen.add(signature)
            deduped.append(issue)
        return PolicyValidation(
            plan=plan if not deduped else None,
            issues=tuple(deduped),
            decision_mode=mode,
            class_key=consequence.key,
            required_quorum=required,
        )


def validate_vote_plan(
    plan: VotePlan | Mapping[str, Any] | Any,
    plan_input: Mapping[str, Any],
    **kwargs,
) -> PolicyValidation:
    return VotePolicyValidator().validate(plan, plan_input, **kwargs)


# ── safe server defaults ───────────────────────────────────────────────────
_CLASS_IMPACT = {
    CLASS_LIGHT: "low",
    CLASS_MODERATE: "moderate",
    CLASS_SERIOUS: "high",
    CLASS_SEVERE: "high",
}
_CLASS_REVERSIBILITY = {
    CLASS_LIGHT: "high",
    CLASS_MODERATE: "high",
    CLASS_SERIOUS: "medium",
    CLASS_SEVERE: "low",
}


def _default_notification_strategy(
    class_key: str,
    class_bounds: ClassBounds,
    notification: NotificationSettings,
) -> str:
    strategy = class_bounds.notification_minimum
    if class_key == CLASS_SEVERE and (
            not notification.allow_mass_mentions
            or not notification.broad_chat_available):
        return NOTIFY_KNOWN_MEMBERS
    if (class_key == CLASS_MODERATE
            and not notification.recently_active_available):
        return (NOTIFY_KNOWN_MEMBERS if notification.known_members_available
                else NOTIFY_NONE)
    return strategy


def class_defaults(
    class_key: str,
    *,
    eligible_voters: int | None,
    urgency: str = "normal",
    bounds: Mapping[str, ClassBounds] | None = None,
    notification: NotificationSettings | None = None,
    rationale: str = "",
) -> VotePlan | None:
    """The safe policy of a class (owner-editable), or ``None`` if unprovable."""
    if class_key not in CONSEQUENCE_CLASSES:
        return None
    resolved = resolve_class_bounds(bounds=bounds)
    class_bounds = resolved[class_key]
    required = required_quorum(class_bounds, eligible_voters)
    if required is None:
        return None
    notif = notification or _notification_settings()
    strategy = _default_notification_strategy(class_key, class_bounds, notif)
    validity = (class_bounds.poll_default
                if class_bounds.validity_required or urgency == "high"
                else 0)
    return VotePlan(
        urgency=urgency if urgency in URGENCY_VALUES else "normal",
        impact=_CLASS_IMPACT[class_key],
        reversibility=_CLASS_REVERSIBILITY[class_key],
        poll_duration_seconds=class_bounds.poll_default,
        quorum=required,
        approval_threshold=ApprovalThreshold(
            class_bounds.approval_numerator,
            class_bounds.approval_denominator,
            class_bounds.approval_comparison),
        minimum_open_seconds=class_bounds.min_open,
        early_completion=False,
        notification_strategy=strategy,
        pin_important=False,
        reminder_strategy=REMINDER_NONE,
        proposal_validity_seconds=validity,
        rationale=rationale or (
            "Безопасные условия класса: кворум по размеру беседы, "
            "порог класса и штатное закрытие по сроку."),
    )


def _fixed_legacy_plan(
    class_key: str,
    *,
    eligible_voters: int | None,
    bounds: Mapping[str, ClassBounds] | None = None,
    notification: NotificationSettings | None = None,
    legacy_policy: Any | None = None,
) -> VotePlan | None:
    """Compatibility fallback: legacy fixed poll/quorum, class safety kept.

    The legacy values are clamped to the class bounds and the resulting plan
    still goes through the validator. For a large serious/severe chat the old
    fixed quorum is insufficient and the fallback honestly refuses instead of
    publishing a weaker decision.
    """
    from services.shop_votes import vote_policy

    if class_key not in CONSEQUENCE_CLASSES:
        return None
    # The intake passes the chat-scoped policy; the global read remains only
    # for legacy callers/tests that do not have a scope.
    legacy = legacy_policy if legacy_policy is not None else vote_policy()
    resolved = resolve_class_bounds(bounds=bounds)
    class_bounds = resolved[class_key]
    required = required_quorum(class_bounds, eligible_voters)
    if required is None:
        return None
    poll = min(max(int(legacy.poll_seconds), class_bounds.poll_min),
               class_bounds.poll_max)
    quorum = max(int(legacy.quorum), required)
    notif = notification or _notification_settings()
    strategy = _default_notification_strategy(class_key, class_bounds, notif)
    validity = (max(class_bounds.poll_default, poll)
                if class_bounds.validity_required else 0)
    return VotePlan(
        urgency="normal",
        impact=_CLASS_IMPACT[class_key],
        reversibility=_CLASS_REVERSIBILITY[class_key],
        poll_duration_seconds=poll,
        quorum=quorum,
        approval_threshold=ApprovalThreshold(
            class_bounds.approval_numerator,
            class_bounds.approval_denominator,
            class_bounds.approval_comparison),
        minimum_open_seconds=class_bounds.min_open,
        early_completion=False,
        notification_strategy=strategy,
        pin_important=False,
        reminder_strategy=REMINDER_NONE,
        proposal_validity_seconds=validity,
        rationale=("Резервные условия: прежний опрос при безопасном пороге "
                   "класса и штатном закрытии по сроку."),
    )


# ── planner prompt / bounded repair ────────────────────────────────────────
SYSTEM_PROMPT = """Ты — планировщик условий коллективного голосования в Adminbot.
Тебе дан структурированный JSON `vote_plan_input/v1`: действие и его эффект,
профиль участия, известный ростер, активные голосования/ограничения, границы
класса последствий и настройки. Верни СТРОГО один JSON-объект `vote_plan/v1`
без пояснений и без markdown. Не выполняй действие и не пересчитывай класс.

Схема ответа:
{
  "schema": "vote_plan/v1",
  "urgency": "low|normal|high",
  "impact": "low|moderate|high",
  "reversibility": "high|medium|low",
  "poll_duration_seconds": <целое>,
  "quorum": <целое>,
  "approval_threshold": {"numerator": <целое>, "denominator": <целое>,
                         "comparison": "strictly_greater|at_least"},
  "minimum_open_seconds": <целое>,
  "early_completion": false,
  "notification_strategy": "none|recently_active|known_members|broad_chat",
  "pin_important": <true|false>,
  "reminder_strategy": "none|once_before_close",
  "proposal_validity_seconds": <целое>,
  "rationale": "<краткое обоснование на русском>"
}

Правила:
- Числа — только целые JSON-числа; не используй строки, bool или float.
- Класс последствий уже определён сервером из capability и эффекта. Не
  меняй его и не добавляй полей действия, цели, цены, заказа или прав.
- Соблюдай границы класса из `policy_bounds`: кворум не ниже floor и
  size-aware доли, порог не слабее класса, длительность опроса и
  minimum_open внутри класса, уведомления не ниже классового минимума.
- `early_completion` в v1 всегда false: закрытие только по сроку.
- Кворум считай по `roster.eligible_voters`; неизвестный электорат не
  выдумывай. Для серьёзных классов учитывай полноту известного ростера.
- Если доступного минимума уведомлений нет, серьёзное голосование не
  подменяй тихим: сервер откажет.
- `rationale` — короткое серверное объяснение выбранных условий, без
  обещаний и без агитации.
"""


def _repair_messages(messages: list[dict], raw: Any, detail: str
                     ) -> list[dict] | None:
    try:
        from services import direct_l1 as _planner
    except Exception:      # pragma: no cover - core module must import
        logger.warning("[shop-vote-policy] repair contour unavailable",
                       exc_info=True)
        return None
    return _planner.build_repair_messages(
        messages, str(raw or ""), validation_error=str(detail or ""))


async def _call_policy_model(llm, messages: list[dict], *,
                             chat_id: int | None) -> str:
    """The one registered text call for this stage."""
    from services.model_slots import task_call_kwargs

    completion = await llm.generate_with_metadata(
        messages,
        temperature=0,
        chat_id=chat_id,
        module="shop_vote_policy",
        **task_call_kwargs("shop.vote_policy"),
    )
    return str(getattr(completion, "text", completion) or "")


_MODEL_FORBIDDEN_KEYS = frozenset({
    "user_id", "chat_id", "buyer_user_id", "order_id", "grant_id",
    "quote_id", "quote_revision", "price", "amount", "currency",
})


def _model_input(value: Any) -> Any:
    """Copy of the server input without identity/order/payment fields.

    §2.2 forbids ``user_id``/order/price/``chat_id`` in the model input. The
    server still uses the full snapshot for validation (target presence and
    effect comparison); only this prompt copy is sanitized.
    """
    if isinstance(value, Mapping):
        return {
            key: _model_input(value[key])
            for key in value
            if key not in _MODEL_FORBIDDEN_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [_model_input(item) for item in value]
    return value


def _messages(plan_input: Mapping[str, Any]) -> list[dict]:
    payload = json.dumps(_model_input(plan_input), ensure_ascii=False,
                         sort_keys=True)
    user = (
        "<vote_plan_input>\n" + payload + "\n</vote_plan_input>\n"
        "Верни только JSON `vote_plan/v1` по схеме системной роли.")
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user}]


class VotePolicyPlanner:
    """Semantic planner with deterministic validation and bounded repair."""

    def __init__(
        self,
        *,
        llm=None,
        fallback_mode: str | None = None,
        bounds: Mapping[str, ClassBounds] | None = None,
        notification: NotificationSettings | None = None,
        small_chat: SmallChatSettings | None = None,
        now: int | None = None,
        chat_id: int | None = None,
        legacy_policy: Any | None = None,
    ):
        self._llm = llm
        self._fallback_mode = fallback_mode
        self._bounds_override = bounds
        self._notification = notification
        self._small_chat = small_chat
        self._now = now
        self._chat_id = chat_id
        self._legacy_policy = legacy_policy

    async def plan(
        self,
        plan_input: Mapping[str, Any],
        *,
        chat_id: int | None = None,
        decision_mode: str | None = None,
        resolved_effect: Mapping[str, Any] | None = None,
        now: int | None = None,
    ) -> PlannerOutcome:
        if not isinstance(plan_input, Mapping) \
                or plan_input.get("schema") not in (None, SCHEMA_PLAN_INPUT):
            return PlannerOutcome(reason=REASON_INPUT_INVALID)
        try:
            bounds = resolve_class_bounds(
                plan_input, bounds=self._bounds_override)
        except PolicyBoundsError as exc:
            return PlannerOutcome(
                reason=REASON_POLICY_BOUNDS_INVALID, detail=str(exc))
        consequence, class_issues = _class_for_action(plan_input, bounds)
        if consequence is None:
            return PlannerOutcome(
                reason=REASON_CAPABILITY_NOT_EXECUTABLE,
                issues=tuple(class_issues))
        class_key = consequence.key
        if self._llm is None:
            return self._fallback(
                "unavailable", class_key, plan_input, bounds, attempts=0)

        try:
            messages = _messages(plan_input)
        except (TypeError, ValueError):
            return PlannerOutcome(reason=REASON_INPUT_INVALID)
        max_calls = 1 + SHOP_VOTE_PLAN_MAX_REPAIRS
        attempts = 0
        repaired = False
        last_signature: tuple[tuple[str, str], ...] | None = None
        last_validation: PolicyValidation | None = None
        validator = VotePolicyValidator(
            bounds=bounds, notification=self._notification,
            small_chat=self._small_chat)
        while attempts < max_calls:
            attempts += 1
            try:
                raw = await _call_policy_model(
                    self._llm, messages,
                    chat_id=chat_id if chat_id is not None else self._chat_id)
            except Exception as exc:      # noqa: BLE001 — transport already retried
                # The transport owns retries/backoff/timeout/total budget.
                # Repeating the identical call here would multiply its policy
                # (and paid calls); an exhausted policy is an honest provider
                # failure for this plan.
                logger.warning(
                    "[shop-vote-policy] model unavailable | class=%s | "
                    "error=%s", class_key, type(exc).__name__, exc_info=True)
                return self._fallback(
                    "unavailable", class_key, plan_input, bounds,
                    attempts=attempts, issues=(
                        last_validation.issues if last_validation else ()))

            try:
                decoded = json.loads(raw) if isinstance(raw, str) else raw
            except (TypeError, ValueError):
                decoded = None
            parsed, parse_issues = parse_vote_plan(decoded)
            if parsed is None:
                validation = PolicyValidation(
                    plan=None, issues=parse_issues, class_key=class_key)
            else:
                validation = validator.validate(
                    parsed, plan_input, decision_mode=decision_mode,
                    resolved_effect=resolved_effect,
                    now=now if now is not None else self._now)
            last_validation = validation
            if validation.ok:
                return PlannerOutcome(
                    plan=validation.plan, attempts=attempts,
                    repaired=repaired, class_key=class_key,
                    issues=validation.issues)
            signature = tuple(
                (issue.code, issue.constraint) for issue in validation.issues)
            if signature == last_signature:
                logger.info(
                    "[shop-vote-policy] no progress: identical failure | "
                    "class=%s | attempt=%s", class_key, attempts)
                return self._fallback(
                    "invalid", class_key, plan_input, bounds,
                    attempts=attempts, repaired=repaired,
                    no_progress=True, issues=validation.issues)
            last_signature = signature
            if not all(issue.repairable for issue in validation.issues):
                # Authority, electorate and conflict facts are not model text.
                return PlannerOutcome(
                    plan=None, reason=validation.issues[0].code,
                    detail=validation.issues[0].constraint,
                    attempts=attempts, repaired=repaired,
                    class_key=class_key, issues=validation.issues)
            if attempts >= max_calls:
                break
            detail = "; ".join(
                f"{issue.code}:{issue.constraint}"
                for issue in validation.issues)
            repair = _repair_messages(messages, raw, detail)
            if repair is None:
                return self._fallback(
                    "invalid", class_key, plan_input, bounds,
                    attempts=attempts, repaired=repaired,
                    issues=validation.issues)
            logger.info(
                "[shop-vote-policy] repairing plan | class=%s | reason=%s",
                class_key, validation.issues[0].code)
            messages = repair
            repaired = True
        return self._fallback(
            "invalid", class_key, plan_input, bounds,
            attempts=attempts, repaired=repaired,
            issues=(last_validation.issues if last_validation else ()))

    def _fallback(
        self,
        cause: str,
        class_key: str,
        plan_input: Mapping[str, Any],
        bounds: Mapping[str, ClassBounds],
        *,
        attempts: int,
        repaired: bool = False,
        no_progress: bool = False,
        issues: tuple[PolicyIssue, ...] = (),
    ) -> PlannerOutcome:
        mode = self._fallback_mode or _fallback_mode()
        if mode not in ("class_defaults", "fixed_legacy", "refuse"):
            mode = "class_defaults"
        if cause == "invalid" and class_key in (CLASS_SERIOUS, CLASS_SEVERE):
            # A wrong model output is never promoted into a serious decision.
            mode = "refuse"
        if mode == "refuse":
            return PlannerOutcome(
                plan=None,
                reason=(REASON_PLANNER_INVALID if issues else cause),
                attempts=attempts, repaired=repaired,
                no_progress=no_progress, class_key=class_key, issues=issues)
        urgency = str(
            _mapping(plan_input.get("urgency_context")).get("urgency")
            or "normal")
        eligible = _eligible(plan_input)
        if mode == "fixed_legacy":
            fallback = _fixed_legacy_plan(
                class_key, eligible_voters=eligible, bounds=bounds,
                notification=self._notification,
                legacy_policy=self._legacy_policy)
        else:
            fallback = class_defaults(
                class_key, eligible_voters=eligible, urgency=urgency,
                bounds=bounds, notification=self._notification)
        if fallback is None:
            return PlannerOutcome(
                plan=None, reason=REASON_ELECTORATE_UNVERIFIED,
                attempts=attempts, repaired=repaired,
                no_progress=no_progress, class_key=class_key, issues=issues)
        validator = VotePolicyValidator(
            bounds=bounds, notification=self._notification,
            small_chat=self._small_chat)
        validation = validator.validate(
            fallback, plan_input, now=self._now)
        if not validation.ok:
            return PlannerOutcome(
                plan=None,
                reason=(validation.issues[0].code if validation.issues
                        else cause),
                attempts=attempts, repaired=repaired,
                no_progress=no_progress, class_key=class_key,
                issues=validation.issues or issues)
        return PlannerOutcome(
            plan=validation.plan, reason=cause, attempts=attempts,
            repaired=repaired, no_progress=no_progress,
            fallback_used=True, class_key=class_key,
            issues=validation.issues)


async def plan_vote_policy(
    llm,
    plan_input: Mapping[str, Any],
    *,
    chat_id: int | None = None,
    fallback_mode: str | None = None,
    bounds: Mapping[str, ClassBounds] | None = None,
    notification: NotificationSettings | None = None,
    small_chat: SmallChatSettings | None = None,
    now: int | None = None,
    decision_mode: str | None = None,
    resolved_effect: Mapping[str, Any] | None = None,
    legacy_policy: Any | None = None,
) -> PlannerOutcome:
    """Convenience entry point used by the intake/lifecycle seam."""
    return await VotePolicyPlanner(
        llm=llm, fallback_mode=fallback_mode, bounds=bounds,
        notification=notification, small_chat=small_chat, now=now,
        chat_id=chat_id, legacy_policy=legacy_policy,
    ).plan(
        plan_input, chat_id=chat_id, decision_mode=decision_mode,
        resolved_effect=resolved_effect, now=now)


__all__ = [
    "ApprovalThreshold",
    "CLASS_LIGHT", "CLASS_MODERATE", "CLASS_SERIOUS", "CLASS_SEVERE",
    "CLASS_ORDER", "CONSEQUENCE_CLASSES",
    "COMPARISON_AT_LEAST", "COMPARISON_STRICTLY_GREATER", "COMPARISONS",
    "ClassBounds", "ConsequenceClass",
    "DECISION_MICROGROUP", "DECISION_MODES", "DECISION_OWNER_DIRECT",
    "DECISION_POLL", "DECISION_UNPUBLISHABLE",
    "EARLY_COMPLETION_SUPPORTED",
    "NOTIFY_BROAD_CHAT", "NOTIFY_KNOWN_MEMBERS", "NOTIFY_NONE",
    "NOTIFY_RECENTLY_ACTIVE", "NOTIFICATION_STRATEGIES",
    "NotificationSettings",
    "PlannerOutcome", "PolicyBoundsError", "PolicyIssue", "PolicyValidation",
    "REMINDER_NONE", "REMINDER_ONCE", "REMINDER_STRATEGIES",
    "REASON_ALREADY_RESTRICTED", "REASON_APPROVAL_WEAKER",
    "REASON_BOT_RIGHTS_MISSING", "REASON_CAPABILITY_NOT_EXECUTABLE",
    "REASON_CONFLICTING_ACTION", "REASON_CONFLICTING_VOTE",
    "REASON_EARLY_COMPLETION_UNPROVABLE", "REASON_EFFECT_MISMATCH",
    "REASON_ELECTORATE_UNVERIFIED", "REASON_INPUT_INVALID",
    "REASON_MIN_OPEN_BELOW_CLASS", "REASON_MIN_OPEN_EXCEEDS_POLL",
    "REASON_NOTIFICATION_BELOW_MIN", "REASON_NOTIFICATION_UNAVAILABLE",
    "REASON_PARAMETERS_CONTRADICT", "REASON_PIN_NOT_PERMITTED",
    "REASON_PLANNER_INVALID", "REASON_POLL_TOO_LONG",
    "REASON_POLL_TOO_SHORT", "REASON_POLICY_BOUNDS_INVALID",
    "REASON_QUORUM_BELOW_REQUIRED", "REASON_QUORUM_UNREACHABLE",
    "REASON_RATIONALE_MISSING", "REASON_REMINDER_NOT_ALLOWED",
    "REASON_SMALL_CHAT_MODE_INVALID", "REASON_TARGET_NOT_IN_CHAT",
    "REASON_THRESHOLD_INVALID", "REASON_THRESHOLD_UNSATISFIABLE",
    "REASON_UNPUBLISHABLE", "REASON_VALIDITY_MISSING",
    "REASON_VALIDITY_SHORT",
    "SCHEMA_PLAN", "SCHEMA_PLAN_INPUT", "SCHEMA_POLICY",
    "SYSTEM_PROMPT", "SmallChatSettings", "URGENCY_VALUES",
    "VotePlan", "VotePolicyPlanner", "VotePolicyValidator",
    "class_defaults", "classify_consequence", "consequence_for_input",
    "default_class_bounds",
    "default_class_bounds_dict", "plan_vote_policy",
    "replace_bounds", "required_quorum", "resolve_class_bounds",
    "resolve_decision_mode", "threshold_weaker_than_class",
    "validate_vote_plan",
]