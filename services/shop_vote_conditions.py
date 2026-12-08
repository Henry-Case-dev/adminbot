"""Adaptive vote conditions: assembler, fixation record and verification.

This module is the narrow seam between the semantic planner
(``services.shop_vote_policy``) and the durable vote lifecycle
(``services.shop_votes`` / ``services.shop_vote_lifecycle``).  It contains no
second planner, store or executor:

* ``build_plan_input`` turns the already verified typed action, the
  participation profile and server facts into the ``vote_plan_input/v1``
  document the planner/validator consume;
* ``build_policy_document`` freezes the validated plan together with the
  action/effect/target/electorate it was computed for;
* ``policy_hash`` / ``verify_policy`` make that frozen condition document
  tamper-evident.  Linkage fields (``proposal_id``, ``order_ref``,
  ``grant_id``) are intentionally outside the hash: they are written once by
  the store and are protected by the v60 immutable columns/triggers; the hash
  binds the *conditions* that must never change after publication;
* ``notification_policy`` maps the server-derived consequence class to the
  formal notification severity enum and carries the plan's strategy/pin/
  reminder choices to the notification coordinator.  ``severe_irreversible``
  is POLICY vocabulary, ``severe`` is NOTIFY vocabulary; this is a formal
  enum boundary, not phrase matching;
* ``limits_from_policy`` reads quorum/threshold/poll/validity from the frozen
  record.  The legacy ``shop.votes.poll_seconds`` / ``quorum`` settings are
  only used by explicitly marked legacy rows.

Nothing here interprets user text or chooses a voting outcome.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, is_dataclass
from typing import Any, Mapping, Sequence

from services import shop_vote_policy as policy
from services.shop_moderation_intent import sanitize_target_label

SCHEMA_POLICY = "vote_policy/v1"

#: FORMAL protocol enum boundary: POLICY class key -> NOTIFY severity.
#: Keys are capability/effect classes, never user phrases.
POLICY_CLASS_TO_SEVERITY = {
    policy.CLASS_LIGHT: "light",
    policy.CLASS_MODERATE: "moderate",
    policy.CLASS_SERIOUS: "serious",
    policy.CLASS_SEVERE: "severe",
}

#: Fields that identify the published row rather than the conditions.  They
#: are written once by the store and protected by immutable columns/triggers.
_LINKAGE_FIELDS = frozenset({"policy_id", "proposal_id", "order_ref",
                             "grant_id"})


def lifecycle_decision_mode(value: Any) -> str:
    """Formal enum mapping POLICY decision vocabulary -> durable vote values.

    POLICY uses ``microgroup_owner_confirmation``; the durable v55 lifecycle
    stores ``owner_confirmation``.  This is an enum boundary, not semantics.
    """
    token = str(value or "").strip().lower()
    if token in (policy.DECISION_MICROGROUP, "owner_confirmation"):
        return "owner_confirmation"
    if token == policy.DECISION_OWNER_DIRECT:
        return "owner_direct"
    if token == policy.DECISION_UNPUBLISHABLE:
        return "unpublishable"
    return "poll"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def int_or_none(value: Any) -> int | None:
    """Public typed helper (booleans are not integers here)."""
    return _int_or_none(value)


def _int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _profile_mapping(profile: Any) -> dict[str, Any]:
    if profile is None:
        return {}
    if is_dataclass(profile):
        data = asdict(profile)
    elif isinstance(profile, Mapping):
        data = dict(profile)
    else:
        return {}
    # ActiveVoteRef dataclasses inside the tuple were converted by asdict.
    return data


def profile_snapshot(profile: Any) -> dict[str, Any]:
    """Planner-safe projection of the participation profile (no identifiers).

    ``active_votes[].target_key`` is already the profile service's opaque key;
    there are no ``user_id``/``chat_id`` fields here.
    """
    data = _profile_mapping(profile)
    if not data:
        return {}
    allowed = (
        "computed_at", "window_days", "eligible_voters", "eligible_source",
        "confirmed_people", "known_bots", "unaccounted_people",
        "voter_upper_bound", "identity_coverage", "roster_quality",
        "participant_count", "restricted_members", "active_1h", "active_24h",
        "active_7d", "active_30d", "regular_participants", "hourly_activity",
        "weekday_activity", "votes_observed", "typical_turnout",
        "typical_first_vote_seconds", "last_vote_at", "data_quality",
        "confidence", "unknown_reasons", "sources",
    )
    out = {key: data[key] for key in allowed if key in data}
    active = data.get("active_votes")
    if isinstance(active, (list, tuple)):
        out["active_votes"] = [
            {k: v for k, v in (asdict(item) if is_dataclass(item)
                               else dict(item)).items()
             if k in ("vote_id", "kind", "target_key", "target_scope",
                      "opens_at", "closes_at", "state")}
            for item in active]
    return out


def _target_key(chat_id: int, target_scope: str, target_ref: Any) -> str:
    """Same opaque key as ``shop_participation._opaque_target_key``.

    The planner input and the participation profile must agree on the key or
    V12 cannot see an active vote/action on the same target.
    """
    raw = f"{int(chat_id)}|{target_scope}|{target_ref}".encode("utf-8")
    return "target:" + hashlib.sha256(raw).hexdigest()


def _effect_document(*, duration_seconds: int | None, cadence: int | None,
                     target_scope: str, indefinite: bool,
                     existing_remaining_seconds: int | None = None,
                     projected_total_seconds: int | None = None,
                     match_media: str = "",
                     schedule: Mapping[str, Any] | None = None,
                     effect_duration_seconds: int | None = None,
                     ) -> dict[str, Any]:
    """Typed effect document; a finite payload keeps its historical shape."""
    effect: dict[str, Any] = {
        "duration_seconds": (_int_or_none(duration_seconds)
                             if duration_seconds is not None else None),
        "cadence": int(cadence or 1),
        "target_scope": str(target_scope),
        "completion_condition": ("duration"
                                 if duration_seconds else "manual"),
    }
    if match_media:
        effect["match_media"] = str(match_media)
    if schedule:
        effect["schedule"] = dict(schedule)
        if effect_duration_seconds is not None:
            effect["effect_duration_seconds"] = int(effect_duration_seconds)
    if existing_remaining_seconds is not None:
        effect["existing_remaining_seconds"] = int(existing_remaining_seconds)
    if projected_total_seconds is not None:
        # The accumulated logical end, not just this purchase.  The planner can
        # therefore choose conditions for a short purchase that extends a
        # heavy restriction instead of allowing a split bypass.
        effect["projected_total_seconds"] = int(projected_total_seconds)
    if indefinite:
        # Explicit indefinite term: no duration, no fabricated end.
        effect["indefinite"] = True
        effect["completion_condition"] = "permanent"
    return effect


def build_plan_input(
    *,
    chat_id: int,
    capability: str,
    duration_seconds: int | None,
    cadence: int | None,
    target_scope: str,
    target_user_id: int | None,
    target_present: bool,
    target_message_id: int | None = None,
    initiator_user_id: int | None,
    initiator_is_owner: bool,
    profile: Any,
    bot_rights: Mapping[str, Any] | None,
    now: int | None = None,
    chat_local_time: str = "",
    already_restricted: bool = False,
    active_services: Sequence[Mapping[str, Any]] = (),
    policy_bounds: Mapping[str, Any] | None = None,
    indefinite: bool = False,
    current_restriction: Mapping[str, Any] | None = None,
    projected_total_seconds: int | None = None,
    existing_remaining_seconds: int | None = None,
    contribution_count: int = 0,
    match_media: str = "",
    schedule: Mapping[str, Any] | None = None,
    effect_duration_seconds: int | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Build ``vote_plan_input/v1`` or an honest refusal reason.

    The consequence class and every numeric bound are server-derived here; the
    model receives a typed document and never supplies the class.  ``user_id``
    is present in the server snapshot (the validator compares the resolved
    effect) but ``shop_vote_policy._model_input`` strips it from the prompt.
    """
    bounds = policy.resolve_class_bounds(
        {"policy_bounds": dict(policy_bounds)} if policy_bounds else None)
    effective_total = None
    projected = _int_or_none(projected_total_seconds)
    remaining = _int_or_none(existing_remaining_seconds)
    purchased = _int_or_none(duration_seconds)
    if projected is not None and projected > 0:
        effective_total = int(projected)
    elif remaining is not None and purchased is not None \
            and remaining > 0 and purchased > 0:
        effective_total = int(remaining) + int(purchased)
    consequence = policy.classify_consequence(
        capability, duration_seconds=duration_seconds,
        effective_total_seconds=effective_total, cadence=cadence or 1,
        target_scope=target_scope, bounds=bounds, indefinite=indefinite)
    if consequence is None:
        return None, policy.REASON_CAPABILITY_NOT_EXECUTABLE
    profile_data = profile_snapshot(profile)
    eligible = _int_or_none(profile_data.get("eligible_voters"))
    if eligible is None:
        eligible = _int_or_none(profile_data.get("participant_count"))
        if eligible is not None:
            eligible = max(0, eligible - 1)
    confirmed = _int_or_none(profile_data.get("confirmed_people"))
    known_bots = _int_or_none(profile_data.get("known_bots"))
    upper = _int_or_none(profile_data.get("voter_upper_bound"))
    if upper is None and eligible is not None:
        upper = max(0, eligible - (known_bots or 0))
    participant_count = _int_or_none(profile_data.get("participant_count"))
    moment = int(now if now is not None else time.time())
    if str(target_scope) == "message" and target_message_id is not None:
        target_ref: Any = target_message_id
    elif target_user_id is not None:
        target_ref = target_user_id
    else:
        target_ref = int(chat_id)
    plan_input = {
        "schema": policy.SCHEMA_PLAN_INPUT,
        "action": {
            "capability": str(capability),
            "effect": _effect_document(
                duration_seconds=duration_seconds, cadence=cadence,
                target_scope=target_scope, indefinite=indefinite,
                existing_remaining_seconds=existing_remaining_seconds,
                projected_total_seconds=projected_total_seconds,
                match_media=match_media, schedule=schedule,
                effect_duration_seconds=effect_duration_seconds),
            "target": {
                "confirmed": bool(target_present),
                "user_present": bool(target_present),
                "is_initiator": bool(
                    target_user_id is not None
                    and initiator_user_id is not None
                    and int(target_user_id) == int(initiator_user_id)),
                "user_id": _int_or_none(target_user_id),
                "target_key": _target_key(chat_id, target_scope, target_ref),
                "scope": str(target_scope),
            },
            "target_scope": str(target_scope),
            "target_key": _target_key(chat_id, target_scope, target_ref),
            "start_time": "now",
            "server_consequence": consequence.as_dict(),
            "bot_rights": dict(bot_rights or {}),
            "current_restriction": (dict(current_restriction)
                                    if current_restriction else None),
            "contribution_count": int(contribution_count or 0),
            "already_restricted": bool(already_restricted),
            "initiator_is_owner": bool(initiator_is_owner),
        },
        "participation": profile_data,
        "roster": {
            "confirmed_people": confirmed,
            "eligible_voters": eligible,
            "known_bots": known_bots,
            "voter_upper_bound": upper,
            "identity_coverage": profile_data.get("identity_coverage"),
            "roster_quality": profile_data.get("roster_quality"),
            "participant_count": participant_count,
        },
        "active_votes": list(profile_data.get("active_votes") or ()),
        "active_services": [dict(item) for item in active_services],
        "data_quality": {
            "confidence": profile_data.get("confidence"),
            "quality": profile_data.get("data_quality"),
            "unknown_reasons": list(profile_data.get("unknown_reasons") or ()),
        },
        "policy_bounds": {key: value.as_dict()
                          for key, value in bounds.items()},
        "urgency_context": {
            "situation_age_seconds": 0,
            "is_ongoing_situation": True,
            "chat_local_time": chat_local_time,
        },
        "initiator": {
            "is_owner": bool(initiator_is_owner),
            "initiator_is_owner": bool(initiator_is_owner),
        },
    }
    return plan_input, ""


def _policy_effect_document(*, capability: str, duration_seconds: Any,
                            cadence: Any, scope: str, indefinite: bool,
                            match_media: str = "",
                            schedule: Mapping[str, Any] | None = None,
                            effect_duration_seconds: int | None = None
                            ) -> dict[str, Any]:
    effect: dict[str, Any] = {
        "capability": capability,
        "duration_seconds": _int_or_none(duration_seconds),
        "cadence": _int_or_none(cadence),
        "starts_at": "on_apply",
        "target_scope": scope,
    }
    if match_media:
        effect["match_media"] = str(match_media)
    if schedule:
        effect["schedule"] = dict(schedule)
        if effect_duration_seconds is not None:
            effect["effect_duration_seconds"] = int(effect_duration_seconds)
    if indefinite:
        effect["indefinite"] = True
        effect["completion_condition"] = "permanent"
    return effect


def build_policy_document(
    *,
    plan: policy.VotePlan,
    class_key: str,
    intent: Mapping[str, Any],
    profile: Any,
    initiator_user_id: int | None,
    revision: int,
    decision_mode: str,
    planner_meta: Mapping[str, Any] | None = None,
    notification: Mapping[str, Any] | None = None,
    policy_bounds: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Freeze one validated plan into the durable ``vote_policy/v1`` record."""
    if plan is None or class_key not in policy.CONSEQUENCE_CLASSES:
        raise ValueError("validated plan required")
    profile_data = profile_snapshot(profile)
    eligible = _int_or_none(profile_data.get("eligible_voters"))
    if eligible is None:
        participant_count = _int_or_none(profile_data.get("participant_count"))
        if participant_count is not None:
            eligible = max(0, participant_count - 1)
    bounds = policy.resolve_class_bounds(
        {"policy_bounds": dict(policy_bounds)} if policy_bounds else None)
    required = (0 if int(plan.quorum) <= 0
                else policy.required_quorum(bounds[class_key], eligible))
    target_user_id = _int_or_none(intent.get("target_user_id"))
    target_message_id = _int_or_none(intent.get("target_message_id"))
    scope = str(intent.get("target_scope") or "")
    capability = str(intent.get("capability") or "")
    if not scope:
        if capability in ("delete_message", "delete_new_messages"):
            scope = "message"
        elif capability == "personality_change":
            scope = "chat"
        else:
            scope = "member"
    if notification is None:
        notification = notification_policy(
            plan, class_key=class_key, eligible_voters=eligible)
    document = {
        "schema": SCHEMA_POLICY,
        "proposal_id": "",
        "revision": int(revision),
        "initiator_user_id": _int_or_none(initiator_user_id),
        "target": {
            "user_id": target_user_id,
            "username": str(intent.get("target_username") or ""),
            "label": sanitize_target_label(intent.get("target_label")),
            "message_id": target_message_id,
            "scope": scope,
        },
        "effect": _policy_effect_document(
            capability=capability or "personality_change",
            duration_seconds=intent.get("duration_seconds"),
            cadence=intent.get("cadence"), scope=scope,
            indefinite=bool(intent.get("indefinite")),
            match_media=str(intent.get("match_media") or ""),
            schedule=(dict(intent.get("schedule") or {})
                      if isinstance(intent.get("schedule"), Mapping) else None),
            effect_duration_seconds=int_or_none(
                intent.get("effect_duration_seconds"))),
        "electorate": {
            "eligible_voters": eligible,
            "source": profile_data.get("eligible_source") or "unknown",
            "captured_at": profile_data.get("computed_at"),
            "data_quality": profile_data.get("data_quality"),
            "confirmed_people": _int_or_none(
                profile_data.get("confirmed_people")),
            "known_bots": _int_or_none(profile_data.get("known_bots")),
            "voter_upper_bound": _int_or_none(
                profile_data.get("voter_upper_bound")),
        },
        "consequence": {
            "class": class_key,
            "reversibility": plan.reversibility,
            "impact": plan.impact,
            "urgency": plan.urgency,
        },
        "required_quorum": required,
        "quorum": int(plan.quorum),
        "approval": plan.approval_threshold.as_dict(),
        "poll": {
            "duration_seconds": int(plan.poll_duration_seconds),
            "minimum_open_seconds": int(plan.minimum_open_seconds),
            "early_completion": bool(plan.early_completion),
        },
        "validity_seconds": int(plan.proposal_validity_seconds),
        "participation": {
            "initiator_can_vote": True,
            "target_can_vote": True,
            "bots_included": False,
        },
        "notification": dict(notification or {}),
        "decision_mode": str(decision_mode),
        "small_chat": {
            "applied": decision_mode in (policy.DECISION_MICROGROUP,
                                         policy.DECISION_OWNER_DIRECT),
            "reason": ("" if decision_mode == policy.DECISION_POLL
                       else decision_mode),
        },
        "rationale": str(plan.rationale or ""),
        "planner": dict(planner_meta or {}),
        "participation_snapshot": profile_data,
    }
    return seal_policy(document)


def build_deterministic_document(
    *,
    capability: str,
    duration_seconds: Any = None,
    cadence: Any = 1,
    target_scope: str,
    target_user_id: int | None,
    target_username: str = "",
    target_label: str = "",
    target_message_id: int | None = None,
    initiator_user_id: int | None,
    revision: int,
    decision_mode: str,
    poll_duration_seconds: int,
    indefinite: bool = False,
    match_media: str = "",
    schedule: Mapping[str, Any] | None = None,
    effect_duration_seconds: int | None = None,
    planner_meta: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Freeze the owner's deterministic new-vote contract.

    A new vote has exactly one decision rule (valid ``for`` > ``against``), a
    server-resolved timer and the fixed pin.  It carries no consequence class,
    adaptive notification strategy, electorate snapshot or quorum-derived
    field: those belonged to the abolished adaptive policy.  The document is
    still the same verified ``vote_policy/v1`` hash envelope the lifecycle
    already consumes, so there is no second runtime or second policy engine.

    Legacy frozen documents are built by :func:`build_policy_document` and keep
    their historical quorum/threshold/electorate fields.
    """
    seconds = _int_or_none(poll_duration_seconds)
    if seconds is None or seconds <= 0:
        raise ValueError("poll_duration_seconds must be a positive int")
    scope = str(target_scope or "")
    if not scope:
        scope = ("message" if capability in ("delete_message",
                                             "delete_new_messages")
                 else ("chat" if capability == "personality_change"
                       else "member"))
    document = {
        "schema": SCHEMA_POLICY,
        "proposal_id": "",
        "revision": int(revision),
        "initiator_user_id": _int_or_none(initiator_user_id),
        "target": {
            "user_id": _int_or_none(target_user_id),
            "username": str(target_username or ""),
            "label": sanitize_target_label(target_label),
            "message_id": _int_or_none(target_message_id),
            "scope": scope,
        },
        "effect": _policy_effect_document(
            capability=capability or "personality_change",
            duration_seconds=duration_seconds,
            cadence=cadence, scope=scope, indefinite=bool(indefinite),
            match_media=str(match_media or ""),
            schedule=(dict(schedule) if isinstance(schedule, Mapping) else None),
            effect_duration_seconds=effect_duration_seconds),
        "required_quorum": 0,
        "quorum": 0,
        "approval": {
            "numerator": 1,
            "denominator": 2,
            "comparison": policy.COMPARISON_STRICTLY_GREATER,
        },
        "poll": {
            "duration_seconds": int(seconds),
            "minimum_open_seconds": 0,
            "early_completion": False,
        },
        "validity_seconds": 0,
        "participation": {
            "initiator_can_vote": True,
            "target_can_vote": True,
            "bots_included": False,
        },
        "decision_mode": str(decision_mode),
        "small_chat": {
            "applied": str(decision_mode) in (
                policy.DECISION_MICROGROUP, policy.DECISION_OWNER_DIRECT),
            "reason": ("" if str(decision_mode) == policy.DECISION_POLL
                       else str(decision_mode)),
        },
        "rationale": "",
        "planner": dict(planner_meta or {}),
    }
    return seal_policy(document)


def policy_conditions(document: Mapping[str, Any]) -> dict[str, Any]:
    """Canonical condition payload: linkage fields are not part of the hash."""
    if not isinstance(document, Mapping):
        raise ValueError("policy document must be a mapping")
    return {key: value for key, value in document.items()
            if key not in _LINKAGE_FIELDS}


def policy_hash(document: Mapping[str, Any]) -> str:
    canonical = _json(policy_conditions(document)).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def seal_policy(document: Mapping[str, Any]) -> dict[str, Any]:
    sealed = dict(document)
    sealed.pop("policy_id", None)
    sealed["policy_id"] = policy_hash(sealed)
    return sealed


def verify_policy(document: Any) -> bool:
    """Recompute the condition hash; a mismatch is fail-closed."""
    if not isinstance(document, Mapping) or not document:
        return False
    if document.get("schema") != SCHEMA_POLICY:
        return False
    declared = str(document.get("policy_id") or "")
    if not declared:
        return False
    try:
        return policy_hash(document) == declared
    except (TypeError, ValueError):
        return False


def notification_policy(
    plan: policy.VotePlan,
    *,
    class_key: str,
    eligible_voters: int | None = None,
) -> dict[str, Any]:
    """FORMAL boundary mapping: POLICY class -> NOTIFY severity + plan choices."""
    severity = POLICY_CLASS_TO_SEVERITY.get(str(class_key))
    if severity is None:
        # Unknown class is not guessed: NOTIFY fails closed for a non-empty
        # policy without a recognised severity.
        return {}
    return {
        "severity": severity,
        "class": severity,
        "strategy": plan.notification_strategy,
        "notification_strategy": plan.notification_strategy,
        "pin_important": bool(plan.pin_important),
        "reminder_strategy": plan.reminder_strategy,
        "eligible_voters": eligible_voters,
    }


def notification_policy_for_document(
        document: Mapping[str, Any] | None) -> dict[str, Any]:
    """Extract the frozen notification policy from a v60 record."""
    if not isinstance(document, Mapping):
        return {}
    value = document.get("notification")
    return dict(value) if isinstance(value, Mapping) else {}


def limits_from_policy(document: Mapping[str, Any]) -> dict[str, Any]:
    """Read-only execution limits from the frozen record (never from text)."""
    if not isinstance(document, Mapping):
        return {}
    poll = document.get("poll") if isinstance(document.get("poll"),
                                               Mapping) else {}
    return {
        "poll_seconds": _int_or_none(poll.get("duration_seconds")),
        "minimum_open_seconds": _int_or_none(
            poll.get("minimum_open_seconds")),
        "early_completion": bool(poll.get("early_completion")),
        "quorum": _int_or_none(document.get("quorum")),
        "required_quorum": _int_or_none(document.get("required_quorum")),
        "threshold": dict(document.get("approval")
                          or {}) if isinstance(document.get("approval"),
                                               Mapping) else {},
        "validity_seconds": _int_or_none(document.get("validity_seconds")),
        "decision_mode": str(document.get("decision_mode") or ""),
        "class_key": str((document.get("consequence") or {}).get("class")
                         or "") if isinstance(document.get("consequence"),
                                             Mapping) else "",
    }


def threshold_text(threshold: Mapping[str, Any]) -> str:
    """Human-readable exact threshold for the public conditions card."""
    try:
        numerator = int(threshold.get("numerator"))
        denominator = int(threshold.get("denominator"))
    except (TypeError, ValueError):
        return "строгое большинство «За»"
    comparison = str(threshold.get("comparison") or "")
    relation = "не менее" if comparison == "at_least" else "строго больше"
    return f"{relation} {numerator}/{denominator} голосов «За»"


def approval_holds(threshold: Mapping[str, Any], yes: int, no: int) -> bool:
    """Integer-only approval test from the frozen policy."""
    try:
        return policy.ApprovalThreshold(
            int(threshold.get("numerator")),
            int(threshold.get("denominator")),
            str(threshold.get("comparison") or ""),
        ).holds(int(yes), int(no))
    except (TypeError, ValueError):
        return False


#: Deterministic outcome vocabulary for a quorum-free (new-contract) poll.
#: ``no_votes`` is a distinct truthful terminal state, not a quorum shortfall.
OUTCOME_APPROVED = "approved"
OUTCOME_REJECTED = "rejected"
OUTCOME_TIE = "tie"
OUTCOME_NO_VOTES = "no_votes"


def decide_outcome(yes: int, no: int) -> str:
    """Deterministic majority decision (owner contract, no quorum/threshold).

    ``yes > no`` approves; ``yes < no`` rejects; equal counts do not pass.
    A 0:0 close is ``no_votes`` (nobody voted), distinct from an ordinary tie.
    Integer vote counts only; ``bool`` is not a count.
    """
    if type(yes) is not int or type(no) is not int or yes < 0 or no < 0:
        raise ValueError("vote counts must be non-negative ints")
    if yes > no:
        return OUTCOME_APPROVED
    if yes < no:
        return OUTCOME_REJECTED
    if yes == 0:
        return OUTCOME_NO_VOTES
    return OUTCOME_TIE


def is_v60(vote: Any) -> bool:
    """True for a policy-fixed row; legacy rows keep their old path."""
    if vote is None:
        return False
    if int(getattr(vote, "policy_schema_version", 0) or 0) >= 60:
        return True
    return bool(getattr(vote, "policy_hash", "")
                or getattr(vote, "policy", None))


__all__ = [
    "POLICY_CLASS_TO_SEVERITY", "SCHEMA_POLICY", "approval_holds",
    "build_deterministic_document", "build_plan_input",
    "build_policy_document", "int_or_none", "is_v60",
    "lifecycle_decision_mode",
    "limits_from_policy", "notification_policy",
    "notification_policy_for_document", "policy_conditions", "policy_hash",
    "profile_snapshot", "seal_policy", "threshold_text", "verify_policy",
]
