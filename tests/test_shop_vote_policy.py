"""LP-VOTING-POLICY-01: adaptive vote policy planner and deterministic validator.

The oracle is the approved contract
``plans/reports/adaptive-voting-contracts-2026-12-04.md`` (r5, §2.2–§2.4,
§4.1, §4.2). The model chooses conditions; code owns integer arithmetic,
class bounds, electorate/roster gates, authority checks and repair bounds.
No phrase tables or lexical rules are exercised here.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services import prompt_registry as pr
from services import shop_vote_policy as policy
from services.llm_client import LLMTimeoutError


# ── contract-shaped fixtures ────────────────────────────────────────────────
def consequence_dict(capability: str, *, duration_seconds=300) -> dict:
    consequence = policy.classify_consequence(
        capability, duration_seconds=duration_seconds)
    assert consequence is not None
    return consequence.as_dict()


def make_input(
    *,
    capability: str = "mute",
    duration_seconds=300,
    eligible: int | None = 50,
    known_bots: int | None = 1,
    confirmed: int | None = 12,
    participant_count: int | None = None,
    initiator_is_owner: bool = False,
    target_key: str = "member:opaque",
    target_scope: str = "member",
    active_votes=(),
    active_services=(),
    bot_rights=None,
    start_time: str = "now",
    consequence_class: str | None = None,
    policy_bounds=None,
    user_present: bool = True,
    target_confirmed: bool = True,
    already_restricted: bool = False,
    urgency: str = "normal",
) -> dict:
    consequence = consequence_dict(
        capability, duration_seconds=duration_seconds)
    if consequence_class is not None:
        consequence["class"] = consequence_class
    voter_upper_bound = (None if eligible is None
                         else max(0, int(eligible) - int(known_bots or 0)))
    rights = {
        "can_restrict_members": True,
        "can_delete_messages": True,
        "can_send_polls": True,
        "can_pin_messages": True,
    }
    rights.update(bot_rights or {})
    return {
        "schema": policy.SCHEMA_PLAN_INPUT,
        "action": {
            "capability": capability,
            "effect": {
                "duration_seconds": duration_seconds,
                "cadence": 1,
                "target_scope": target_scope,
                "completion_condition": "duration",
            },
            "target": {
                "confirmed": bool(target_confirmed),
                "user_present": bool(user_present),
                "is_initiator": False,
                "label": "opaque",
            },
            "start_time": start_time,
            "server_consequence": consequence,
            "bot_rights": rights,
            "target_key": target_key,
            "target_scope": target_scope,
            "initiator_is_owner": bool(initiator_is_owner),
            "already_restricted": bool(already_restricted),
        },
        "participation": {
            "participant_count": participant_count,
            "eligible_voters": eligible,
            "data_quality": "partial",
        },
        "roster": {
            "confirmed_people": confirmed,
            "eligible_voters": eligible,
            "known_bots": known_bots,
            "voter_upper_bound": voter_upper_bound,
            "identity_coverage": (
                None if not eligible else min(1.0, (confirmed or 0) / eligible)),
            "roster_quality": "partial",
            "min_confirmed_people": {"serious": 5, "severe": 7},
            "roster_sufficient_for_class": True,
        },
        "active_votes": list(active_votes),
        "turnout_forecast": {"basis": "profile"},
        "data_quality": {"confidence": 0.7, "quality": "partial",
                         "unknown_reasons": []},
        "policy_bounds": policy_bounds or policy.default_class_bounds_dict(),
        "active_services": list(active_services),
        "urgency_context": {
            "situation_age_seconds": 90,
            "is_ongoing_situation": True,
            "chat_local_time": "2026-12-04T21:14:00+03:00",
            "urgency": urgency,
        },
    }


def plan_dict(class_key: str, *, quorum: int | None = None,
              poll: int | None = None, min_open: int | None = None,
              validity: int | None = None, strategy: str | None = None,
              early: bool = False) -> dict:
    defaults = {
        policy.CLASS_LIGHT: dict(
            quorum=2, poll=300, min_open=30, validity=300,
            threshold=(1, 2, policy.COMPARISON_STRICTLY_GREATER),
            strategy=policy.NOTIFY_NONE),
        policy.CLASS_MODERATE: dict(
            quorum=3, poll=1800, min_open=60, validity=1800,
            threshold=(1, 2, policy.COMPARISON_STRICTLY_GREATER),
            strategy=policy.NOTIFY_RECENTLY_ACTIVE),
        policy.CLASS_SERIOUS: dict(
            quorum=5, poll=10800, min_open=300, validity=0,
            threshold=(2, 3, policy.COMPARISON_STRICTLY_GREATER),
            strategy=policy.NOTIFY_KNOWN_MEMBERS),
        policy.CLASS_SEVERE: dict(
            quorum=7, poll=21600, min_open=600, validity=0,
            threshold=(2, 3, policy.COMPARISON_STRICTLY_GREATER),
            strategy=policy.NOTIFY_BROAD_CHAT),
    }[class_key]
    numerator, denominator, comparison = defaults["threshold"]
    return {
        "schema": policy.SCHEMA_PLAN,
        "urgency": "normal",
        "impact": "moderate",
        "reversibility": "medium",
        "poll_duration_seconds": defaults["poll"] if poll is None else poll,
        "quorum": defaults["quorum"] if quorum is None else quorum,
        "approval_threshold": {
            "numerator": numerator,
            "denominator": denominator,
            "comparison": comparison,
        },
        "minimum_open_seconds": (defaults["min_open"]
                                 if min_open is None else min_open),
        "early_completion": bool(early),
        "notification_strategy": (defaults["strategy"]
                                  if strategy is None else strategy),
        "pin_important": False,
        "reminder_strategy": policy.REMINDER_NONE,
        "proposal_validity_seconds": (defaults["validity"]
                                      if validity is None else validity),
        "rationale": "Условия соответствуют характеру действия.",
    }


def codes(result) -> list[str]:
    return [issue.code for issue in result.issues]


#: Code defaults, not ambient owner settings: tests stay deterministic while a
#: separate test proves that owner settings are read by resolve_class_bounds().
BOUNDS = policy.default_class_bounds()


def validate(plan, plan_input, **kwargs):
    return policy.VotePolicyValidator(bounds=BOUNDS).validate(
        plan, plan_input, **kwargs)


# ── prompt registration ────────────────────────────────────────────────────
def test_policy_prompt_block_is_registered_and_sealed():
    spec = pr.block("shop.vote_policy")
    assert spec is not None
    assert spec.code_source == "services.shop_vote_policy.SYSTEM_PROMPT"
    assert spec.consumers == ("shop_vote_policy.py:plan_vote_policy",)
    label, seal = pr.FACTORY_REVISION_SEALS["shop.vote_policy"]
    assert pr.FACTORY_REVISION_LABELS["shop.vote_policy"] == label
    assert seal == pr.sha12(pr.factory_text("shop.vote_policy"))
    assert pr.factory_text("shop.vote_policy") == policy.SYSTEM_PROMPT
    assert pr.seal_integrity() == {}


# ── consequence classes ─────────────────────────────────────────────────────
def test_consequence_classes_follow_capability_and_effect():
    assert policy.classify_consequence(
        "mute", duration_seconds=300).key == policy.CLASS_LIGHT
    assert policy.classify_consequence(
        "mute", duration_seconds=3600).key == policy.CLASS_MODERATE
    assert policy.classify_consequence(
        "mute", duration_seconds=3601).key == policy.CLASS_SERIOUS
    assert policy.classify_consequence(
        "delete_message", duration_seconds=None).key == policy.CLASS_LIGHT
    assert policy.classify_consequence(
        "delete_new_messages", duration_seconds=3600).key == policy.CLASS_SERIOUS
    assert policy.classify_consequence(
        "kick", duration_seconds=None).key == policy.CLASS_SERIOUS
    assert policy.classify_consequence(
        "ban", duration_seconds=3600).key == policy.CLASS_SERIOUS
    assert policy.classify_consequence(
        "ban", duration_seconds=None).key == policy.CLASS_SEVERE
    assert policy.classify_consequence(
        "personality_change", duration_seconds=3600).key == policy.CLASS_SERIOUS
    assert policy.classify_consequence(
        "personality_change", duration_seconds=None).key == policy.CLASS_SEVERE
    assert policy.classify_consequence("unknown_capability") is None
    assert policy.classify_consequence("mute", duration_seconds=None) is None


def test_consequence_uses_owner_settings_for_mute_bounds(monkeypatch):
    values = {
        "shop.votes.short_effect_seconds": 600,
        "shop.votes.moderate_effect_seconds": 1200,
    }
    monkeypatch.setattr(
        policy.hot, "get",
        lambda key, default=None: values.get(key, default))
    bounds = policy.resolve_class_bounds({})
    assert policy.classify_consequence(
        "mute", duration_seconds=600, bounds=bounds).key == policy.CLASS_LIGHT
    assert policy.classify_consequence(
        "mute", duration_seconds=601, bounds=bounds).key == policy.CLASS_MODERATE
    assert policy.classify_consequence(
        "mute", duration_seconds=1201, bounds=bounds).key == policy.CLASS_SERIOUS


def test_consequence_uses_owner_editable_mute_bounds():
    bounds = policy.default_class_bounds()
    light = bounds[policy.CLASS_LIGHT]
    moderate = bounds[policy.CLASS_MODERATE]
    custom = {
        **bounds,
        policy.CLASS_LIGHT: policy.replace_bounds(
            light, light_mute_max_seconds=60),
        policy.CLASS_MODERATE: policy.replace_bounds(
            moderate, moderate_mute_max_seconds=120),
    }
    assert policy.classify_consequence(
        "mute", duration_seconds=60, bounds=custom).key == policy.CLASS_LIGHT
    assert policy.classify_consequence(
        "mute", duration_seconds=61, bounds=custom).key == policy.CLASS_MODERATE
    assert policy.classify_consequence(
        "mute", duration_seconds=121, bounds=custom).key == policy.CLASS_SERIOUS


# ── exact integer quorum ────────────────────────────────────────────────────
def test_size_aware_quorum_examples_50_and_5000():
    bounds = policy.default_class_bounds()

    def q(class_key, eligible):
        return policy.required_quorum(bounds[class_key], eligible)

    assert [q(c, 50) for c in (
        policy.CLASS_LIGHT, policy.CLASS_MODERATE,
        policy.CLASS_SERIOUS, policy.CLASS_SEVERE)] == [2, 3, 5, 7]
    assert [q(c, 5000) for c in (
        policy.CLASS_LIGHT, policy.CLASS_MODERATE,
        policy.CLASS_SERIOUS, policy.CLASS_SEVERE)] == [2, 50, 250, 500]
    # Exact ceiling, no float drift: 110 * 5% = 5.5 -> 6; 75 * 10% = 7.5 -> 8.
    assert q(policy.CLASS_SERIOUS, 110) == 6
    assert q(policy.CLASS_SEVERE, 75) == 8
    # Share is below the floor: floor still wins.
    assert q(policy.CLASS_SERIOUS, 60) == 5
    assert q(policy.CLASS_SEVERE, 60) == 7
    # Unknown electorate: only the zero-share light class can use the floor.
    assert q(policy.CLASS_LIGHT, None) == 2
    assert q(policy.CLASS_MODERATE, None) is None
    assert q(policy.CLASS_SERIOUS, None) is None
    assert q(policy.CLASS_SEVERE, None) is None


def test_required_quorum_returns_int_not_float():
    bounds = policy.default_class_bounds()
    value = policy.required_quorum(bounds[policy.CLASS_MODERATE], 201)
    assert type(value) is int
    assert value == 3


def test_threshold_holds_integer_only():
    greater = policy.ApprovalThreshold(
        2, 3, policy.COMPARISON_STRICTLY_GREATER)
    at_least = policy.ApprovalThreshold(1, 2, policy.COMPARISON_AT_LEAST)
    assert greater.holds(2, 0) is True
    assert greater.holds(2, 1) is False   # 2/3 is not strictly greater than 2/3
    assert greater.holds(2, 2) is False
    assert at_least.holds(1, 1) is True
    assert greater.holds(2.0, 1) is False   # float is not an integer count
    assert at_least.holds(True, 0) is False  # bool is not an int count


# ── validator: classes, quorum, electorate, roster ─────────────────────────
@pytest.mark.parametrize("class_key,eligible", [
    (policy.CLASS_LIGHT, 50),
    (policy.CLASS_MODERATE, 50),
    (policy.CLASS_SERIOUS, 50),
    (policy.CLASS_SEVERE, 50),
    (policy.CLASS_LIGHT, 5000),
    (policy.CLASS_MODERATE, 5000),
    (policy.CLASS_SERIOUS, 5000),
    (policy.CLASS_SEVERE, 5000),
])
def test_validator_accepts_class_defaults(class_key, eligible):
    capability = {
        policy.CLASS_LIGHT: "delete_message",
        policy.CLASS_MODERATE: "mute",
        policy.CLASS_SERIOUS: "kick",
        policy.CLASS_SEVERE: "ban",
    }[class_key]
    duration = {
        policy.CLASS_MODERATE: 1800,
        policy.CLASS_LIGHT: None,
        policy.CLASS_SERIOUS: None,
        policy.CLASS_SEVERE: None,
    }[class_key]
    quorum = {
        policy.CLASS_LIGHT: 2,
        policy.CLASS_MODERATE: 50 if eligible == 5000 else 3,
        policy.CLASS_SERIOUS: 250 if eligible == 5000 else 5,
        policy.CLASS_SEVERE: 500 if eligible == 5000 else 7,
    }[class_key]
    result = validate(
        plan_dict(class_key, quorum=quorum),
        make_input(capability=capability, duration_seconds=duration,
                   eligible=eligible, known_bots=1, confirmed=100))
    assert result.ok, codes(result)


def test_quorum_below_required_rejected():
    result = validate(
        plan_dict(policy.CLASS_SERIOUS, quorum=4),
        make_input(capability="kick", duration_seconds=None))
    assert policy.REASON_QUORUM_BELOW_REQUIRED in codes(result)


def test_unknown_electorate_follows_class_rule():
    light_ok = validate(
        plan_dict(policy.CLASS_LIGHT, quorum=2),
        make_input(capability="delete_message", duration_seconds=None,
                   eligible=None, known_bots=None, confirmed=None))
    assert light_ok.ok, codes(light_ok)

    light_above_floor = validate(
        plan_dict(policy.CLASS_LIGHT, quorum=3),
        make_input(capability="delete_message", duration_seconds=None,
                   eligible=None, known_bots=None, confirmed=None))
    assert policy.REASON_ELECTORATE_UNVERIFIED in codes(light_above_floor)

    for class_key, capability in (
        (policy.CLASS_MODERATE, "mute"),
        (policy.CLASS_SERIOUS, "kick"),
        (policy.CLASS_SEVERE, "ban"),
    ):
        result = validate(
            plan_dict(class_key),
            make_input(capability=capability, duration_seconds=1800,
                       eligible=None, known_bots=None, confirmed=None))
        assert policy.REASON_ELECTORATE_UNVERIFIED in codes(result)


def test_roster_completeness_gate_for_serious_and_severe():
    serious_low = validate(
        plan_dict(policy.CLASS_SERIOUS),
        make_input(capability="kick", duration_seconds=None, confirmed=4))
    assert policy.REASON_ELECTORATE_UNVERIFIED in codes(serious_low)

    serious_min = validate(
        plan_dict(policy.CLASS_SERIOUS),
        make_input(capability="kick", duration_seconds=None, confirmed=5))
    assert serious_min.ok, codes(serious_min)

    severe_low = validate(
        plan_dict(policy.CLASS_SEVERE),
        make_input(capability="ban", duration_seconds=None, confirmed=6))
    assert policy.REASON_ELECTORATE_UNVERIFIED in codes(severe_low)

    severe_min = validate(
        plan_dict(policy.CLASS_SEVERE),
        make_input(capability="ban", duration_seconds=None, confirmed=7))
    assert severe_min.ok, codes(severe_min)


def test_quorum_unreachable_and_small_chat_paths():
    small = make_input(
        capability="kick", duration_seconds=None, eligible=3, known_bots=0,
        confirmed=3, participant_count=4)
    unreachable = validate(
        plan_dict(policy.CLASS_SERIOUS, quorum=5), small,
        decision_mode=policy.DECISION_POLL)
    assert policy.REASON_QUORUM_UNREACHABLE in codes(unreachable)

    owner_direct = validate(
        plan_dict(policy.CLASS_SERIOUS, quorum=5),
        {**small, "action": {**small["action"],
                             "initiator_is_owner": True}},
        decision_mode=policy.DECISION_OWNER_DIRECT)
    assert owner_direct.ok, codes(owner_direct)

    ordinary = validate(
        plan_dict(policy.CLASS_SERIOUS, quorum=5), small,
        decision_mode=policy.DECISION_UNPUBLISHABLE)
    assert policy.REASON_UNPUBLISHABLE in codes(ordinary)

    fake_owner = validate(
        plan_dict(policy.CLASS_SERIOUS, quorum=5), small,
        decision_mode=policy.DECISION_OWNER_DIRECT)
    assert policy.REASON_SMALL_CHAT_MODE_INVALID in codes(fake_owner)

    micro = make_input(
        capability="kick", duration_seconds=None, eligible=2, known_bots=0,
        confirmed=2, participant_count=3)
    micro_result = validate(
        plan_dict(policy.CLASS_SERIOUS, quorum=5), micro,
        decision_mode=policy.DECISION_MICROGROUP)
    assert micro_result.ok, codes(micro_result)


# ── poll / min_open / early / validity / threshold ─────────────────────────
def test_poll_and_minimum_open_limits():
    short = validate(
        plan_dict(policy.CLASS_SERIOUS, poll=600),
        make_input(capability="kick", duration_seconds=None))
    assert policy.REASON_POLL_TOO_SHORT in codes(short)

    long = validate(
        plan_dict(policy.CLASS_SERIOUS, poll=100_000),
        make_input(capability="kick", duration_seconds=None))
    assert policy.REASON_POLL_TOO_LONG in codes(long)

    low_open = validate(
        plan_dict(policy.CLASS_SERIOUS, min_open=299),
        make_input(capability="kick", duration_seconds=None))
    assert policy.REASON_MIN_OPEN_BELOW_CLASS in codes(low_open)

    over_open = validate(
        plan_dict(policy.CLASS_SERIOUS, min_open=10_801),
        make_input(capability="kick", duration_seconds=None))
    assert policy.REASON_MIN_OPEN_EXCEEDS_POLL in codes(over_open)


def test_early_completion_is_disabled_in_v1():
    result = validate(
        plan_dict(policy.CLASS_SERIOUS, early=True),
        make_input(capability="kick", duration_seconds=None))
    assert policy.REASON_EARLY_COMPLETION_UNPROVABLE in codes(result)
    assert policy.EARLY_COMPLETION_SUPPORTED is False


def test_validity_rules_per_class_and_urgency():
    light_missing = validate(
        plan_dict(policy.CLASS_LIGHT, validity=0),
        make_input(capability="delete_message", duration_seconds=None))
    assert policy.REASON_VALIDITY_MISSING in codes(light_missing)

    light_short = validate(
        plan_dict(policy.CLASS_LIGHT, validity=299),
        make_input(capability="delete_message", duration_seconds=None))
    assert policy.REASON_VALIDITY_SHORT in codes(light_short)

    serious_zero = validate(
        plan_dict(policy.CLASS_SERIOUS, validity=0),
        make_input(capability="kick", duration_seconds=None))
    assert serious_zero.ok, codes(serious_zero)

    urgent_plan = plan_dict(policy.CLASS_SERIOUS, validity=0)
    urgent_plan["urgency"] = "high"
    serious_urgent = validate(
        urgent_plan,
        make_input(capability="kick", duration_seconds=None, urgency="high"))
    assert policy.REASON_VALIDITY_MISSING in codes(serious_urgent)

    urgent_ok_plan = plan_dict(policy.CLASS_SERIOUS, validity=10_800)
    urgent_ok_plan["urgency"] = "high"
    serious_urgent_ok = validate(
        urgent_ok_plan,
        make_input(capability="kick", duration_seconds=None, urgency="high"))
    assert serious_urgent_ok.ok, codes(serious_urgent_ok)


def test_threshold_rules_and_class_strength():
    invalid_zero = plan_dict(policy.CLASS_SERIOUS)
    invalid_zero["approval_threshold"]["denominator"] = 0
    assert policy.REASON_THRESHOLD_INVALID in codes(validate(
        invalid_zero, make_input(capability="kick", duration_seconds=None)))

    invalid_range = plan_dict(policy.CLASS_SERIOUS)
    invalid_range["approval_threshold"].update(numerator=3, denominator=2)
    assert policy.REASON_THRESHOLD_INVALID in codes(validate(
        invalid_range, make_input(capability="kick", duration_seconds=None)))

    invalid_comparison = plan_dict(policy.CLASS_SERIOUS)
    invalid_comparison["approval_threshold"]["comparison"] = "greater"
    assert policy.REASON_THRESHOLD_INVALID in codes(validate(
        invalid_comparison, make_input(capability="kick", duration_seconds=None)))

    weaker = plan_dict(policy.CLASS_SERIOUS)
    weaker["approval_threshold"] = {
        "numerator": 2, "denominator": 3,
        "comparison": policy.COMPARISON_AT_LEAST}
    assert policy.REASON_APPROVAL_WEAKER in codes(validate(
        weaker, make_input(capability="kick", duration_seconds=None)))

    lower_fraction = plan_dict(policy.CLASS_SERIOUS)
    lower_fraction["approval_threshold"] = {
        "numerator": 1, "denominator": 2,
        "comparison": policy.COMPARISON_STRICTLY_GREATER}
    assert policy.REASON_APPROVAL_WEAKER in codes(validate(
        lower_fraction, make_input(capability="kick", duration_seconds=None)))

    stronger = plan_dict(policy.CLASS_SERIOUS)
    stronger["approval_threshold"] = {
        "numerator": 3, "denominator": 4,
        "comparison": policy.COMPARISON_STRICTLY_GREATER}
    assert validate(
        stronger, make_input(capability="kick", duration_seconds=None)).ok

    unsatisfiable = plan_dict(policy.CLASS_LIGHT)
    unsatisfiable["approval_threshold"] = {
        "numerator": 2, "denominator": 2,
        "comparison": policy.COMPARISON_STRICTLY_GREATER}
    assert policy.REASON_THRESHOLD_UNSATISFIABLE in codes(validate(
        unsatisfiable, make_input(capability="delete_message",
                                  duration_seconds=None)))


def test_plan_rejects_floats_and_bools_for_integers():
    for field, value in (("quorum", 5.0), ("quorum", True),
                         ("poll_duration_seconds", 10_800.0),
                         ("minimum_open_seconds", False)):
        bad = plan_dict(policy.CLASS_SERIOUS)
        bad[field] = value
        result = validate(
            bad, make_input(capability="kick", duration_seconds=None))
        assert policy.REASON_PLANNER_INVALID in codes(result), (field, value)

    bad_threshold = plan_dict(policy.CLASS_SERIOUS)
    bad_threshold["approval_threshold"]["numerator"] = 2.0
    result = validate(
        bad_threshold, make_input(capability="kick", duration_seconds=None))
    assert policy.REASON_PLANNER_INVALID in codes(result)


# ── notifications / authority / conflicts / rationale ─────────────────────
def test_notification_rules():
    serious_none = validate(
        plan_dict(policy.CLASS_SERIOUS, strategy=policy.NOTIFY_NONE),
        make_input(capability="kick", duration_seconds=None))
    assert policy.REASON_NOTIFICATION_BELOW_MIN in codes(serious_none)

    serious_unavailable = validate(
        plan_dict(policy.CLASS_SERIOUS),
        make_input(capability="kick", duration_seconds=None),
        notification=policy.NotificationSettings(known_members_available=False))
    assert policy.REASON_NOTIFICATION_UNAVAILABLE in codes(serious_unavailable)

    severe_mass_off = validate(
        plan_dict(policy.CLASS_SEVERE),
        make_input(capability="ban", duration_seconds=None),
        notification=policy.NotificationSettings(allow_mass_mentions=False))
    assert policy.REASON_NOTIFICATION_UNAVAILABLE in codes(severe_mass_off)

    severe_fallback = validate(
        plan_dict(policy.CLASS_SEVERE, strategy=policy.NOTIFY_KNOWN_MEMBERS),
        make_input(capability="ban", duration_seconds=None),
        notification=policy.NotificationSettings(allow_mass_mentions=False))
    assert severe_fallback.ok, codes(severe_fallback)

    severe_default = policy.class_defaults(
        policy.CLASS_SEVERE, eligible_voters=50,
        notification=policy.NotificationSettings(broad_chat_available=False))
    assert severe_default is not None
    assert severe_default.notification_strategy == policy.NOTIFY_KNOWN_MEMBERS

    moderate_quiet = validate(
        plan_dict(policy.CLASS_MODERATE, strategy=policy.NOTIFY_NONE),
        make_input(capability="mute", duration_seconds=1800),
        notification=policy.NotificationSettings(recently_active_available=False))
    assert moderate_quiet.ok, codes(moderate_quiet)

    moderate_pref = validate(
        plan_dict(policy.CLASS_MODERATE, strategy=policy.NOTIFY_NONE),
        make_input(capability="mute", duration_seconds=1800))
    assert policy.REASON_NOTIFICATION_BELOW_MIN in codes(moderate_pref)

    pin = plan_dict(policy.CLASS_SERIOUS)
    pin["pin_important"] = True
    assert policy.REASON_PIN_NOT_PERMITTED in codes(validate(
        pin, make_input(capability="kick", duration_seconds=None),
        notification=policy.NotificationSettings(allow_pin=False)))

    reminder = plan_dict(policy.CLASS_MODERATE)
    reminder["reminder_strategy"] = policy.REMINDER_ONCE
    assert policy.REASON_REMINDER_NOT_ALLOWED in codes(validate(
        reminder, make_input(capability="mute", duration_seconds=1800),
        notification=policy.NotificationSettings(reminder_allowed=False)))

    short_reminder = plan_dict(policy.CLASS_LIGHT)
    short_reminder["reminder_strategy"] = policy.REMINDER_ONCE
    assert policy.REASON_REMINDER_NOT_ALLOWED in codes(validate(
        short_reminder, make_input(capability="delete_message",
                                   duration_seconds=None)))


def test_pin_and_send_poll_rights_are_enforced():
    pin = plan_dict(policy.CLASS_SERIOUS)
    pin["pin_important"] = True
    pin_result = validate(
        pin,
        make_input(capability="kick", duration_seconds=None,
                   bot_rights={"can_pin_messages": False}))
    assert policy.REASON_PIN_NOT_PERMITTED in codes(pin_result)
    assert any(issue.code == policy.REASON_PIN_NOT_PERMITTED
               and issue.constraint == "can_pin_messages"
               for issue in pin_result.issues)

    no_poll = validate(
        plan_dict(policy.CLASS_SERIOUS),
        make_input(capability="kick", duration_seconds=None,
                   bot_rights={"can_send_polls": False}))
    assert policy.REASON_BOT_RIGHTS_MISSING in codes(no_poll)
    assert any(issue.code == policy.REASON_BOT_RIGHTS_MISSING
               and issue.constraint == "can_send_polls"
               for issue in no_poll.issues)


def test_moderate_class_defaults_use_fallback_strategy():
    known = policy.class_defaults(
        policy.CLASS_MODERATE, eligible_voters=50, bounds=BOUNDS,
        notification=policy.NotificationSettings(
            recently_active_available=False, known_members_available=True))
    assert known is not None
    assert known.notification_strategy == policy.NOTIFY_KNOWN_MEMBERS

    quiet = policy.class_defaults(
        policy.CLASS_MODERATE, eligible_voters=50, bounds=BOUNDS,
        notification=policy.NotificationSettings(
            recently_active_available=False, known_members_available=False))
    assert quiet is not None
    assert quiet.notification_strategy == policy.NOTIFY_NONE


def test_target_rights_capability_and_effect():
    no_target = validate(
        plan_dict(policy.CLASS_SERIOUS),
        make_input(capability="kick", duration_seconds=None,
                   user_present=False))
    assert policy.REASON_TARGET_NOT_IN_CHAT in codes(no_target)

    missing_right = validate(
        plan_dict(policy.CLASS_SERIOUS),
        make_input(capability="kick", duration_seconds=None,
                   bot_rights={"can_restrict_members": False}))
    assert policy.REASON_BOT_RIGHTS_MISSING in codes(missing_right)

    unknown = make_input(capability="kick", duration_seconds=None)
    unknown["action"]["capability"] = "not_a_capability"
    unknown_result = validate(plan_dict(policy.CLASS_SERIOUS), unknown)
    assert policy.REASON_CAPABILITY_NOT_EXECUTABLE in codes(unknown_result)

    downgraded = make_input(capability="kick", duration_seconds=None)
    downgraded["action"]["server_consequence"]["class"] = policy.CLASS_LIGHT
    mismatch_class = validate(plan_dict(policy.CLASS_SERIOUS), downgraded)
    assert policy.REASON_EFFECT_MISMATCH in codes(mismatch_class)

    effect_mismatch = validate(
        plan_dict(policy.CLASS_SERIOUS),
        make_input(capability="kick", duration_seconds=None),
        resolved_effect={"capability": "ban", "duration_seconds": None})
    assert policy.REASON_EFFECT_MISMATCH in codes(effect_mismatch)


def test_conflicts_are_structured_not_lexical():
    same_target = validate(
        plan_dict(policy.CLASS_SERIOUS),
        make_input(
            capability="kick", duration_seconds=None,
            target_key="member:5005",
            active_votes=[{"target_key": "member:5005",
                           "target_scope": "member",
                           "opens_at": 1, "closes_at": 2}]))
    assert policy.REASON_CONFLICTING_VOTE in codes(same_target)

    same_service = validate(
        plan_dict(policy.CLASS_SERIOUS),
        make_input(
            capability="kick", duration_seconds=None,
            target_key="member:5005",
            active_services=[{"product": "moderation",
                              "target_key": "member:5005",
                              "ends_at": 9_999_999_999}]))
    assert policy.REASON_CONFLICTING_ACTION in codes(same_service)

    restricted = validate(
        plan_dict(policy.CLASS_SERIOUS),
        make_input(capability="kick", duration_seconds=None,
                   already_restricted=True))
    assert policy.REASON_ALREADY_RESTRICTED in codes(restricted)


def test_start_time_must_be_a_server_known_form():
    bad = make_input(capability="kick", duration_seconds=None)
    bad["action"]["start_time"] = "later please"
    assert policy.REASON_PARAMETERS_CONTRADICT in codes(validate(
        plan_dict(policy.CLASS_SERIOUS), bad))

    iso = make_input(capability="kick", duration_seconds=None)
    iso["action"]["start_time"] = "2026-12-04T21:14:00+03:00"
    assert validate(plan_dict(policy.CLASS_SERIOUS), iso).ok


def test_rationale_and_small_chat_mode():
    no_rationale = plan_dict(policy.CLASS_SERIOUS)
    no_rationale["rationale"] = "   "
    assert policy.REASON_RATIONALE_MISSING in codes(validate(
        no_rationale, make_input(capability="kick", duration_seconds=None)))

    micro_poll = validate(
        plan_dict(policy.CLASS_SERIOUS, quorum=5),
        make_input(capability="kick", duration_seconds=None, eligible=2,
                   known_bots=0, confirmed=2, participant_count=3),
        decision_mode=policy.DECISION_POLL)
    assert policy.REASON_SMALL_CHAT_MODE_INVALID in codes(micro_poll)


def test_invalid_class_bounds_fail_closed():
    bad_bounds = policy.default_class_bounds_dict()
    bad_bounds[policy.CLASS_SERIOUS]["approval_denominator"] = 0
    # No code-default override here: the malformed input snapshot itself must
    # fail closed.
    result = policy.validate_vote_plan(
        plan_dict(policy.CLASS_SERIOUS),
        make_input(capability="kick", duration_seconds=None,
                   policy_bounds=bad_bounds))
    assert policy.REASON_POLICY_BOUNDS_INVALID in codes(result)


# ── planner / repair / fallback ────────────────────────────────────────────
class FakeLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def generate_with_metadata(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return SimpleNamespace(text=response)


def planner_input(class_key=policy.CLASS_LIGHT):
    capability = {
        policy.CLASS_LIGHT: "delete_message",
        policy.CLASS_MODERATE: "mute",
        policy.CLASS_SERIOUS: "kick",
        policy.CLASS_SEVERE: "ban",
    }[class_key]
    duration = {
        policy.CLASS_LIGHT: None,
        policy.CLASS_MODERATE: 1800,
        policy.CLASS_SERIOUS: None,
        policy.CLASS_SEVERE: None,
    }[class_key]
    return make_input(capability=capability, duration_seconds=duration)


@pytest.mark.asyncio
async def test_planner_repairs_invalid_json_then_succeeds():
    llm = FakeLLM(["not json", json.dumps(plan_dict(policy.CLASS_LIGHT))])
    outcome = await policy.VotePolicyPlanner(llm=llm, bounds=BOUNDS).plan(
        planner_input(policy.CLASS_LIGHT))
    assert outcome.ok, outcome.reason
    assert outcome.attempts == 2
    assert outcome.repaired is True
    assert len(llm.calls) == 2
    assert llm.calls[0][1]["module"] == "shop_vote_policy"
    assert "role" in llm.calls[0][1]


@pytest.mark.asyncio
async def test_planner_stops_on_identical_no_progress_failure():
    llm = FakeLLM(["not json", "not json"])
    outcome = await policy.VotePolicyPlanner(
        llm=llm, bounds=BOUNDS, fallback_mode="class_defaults").plan(
            planner_input(policy.CLASS_LIGHT))
    assert outcome.ok
    assert outcome.fallback_used is True
    assert outcome.no_progress is True
    assert outcome.attempts == 2
    assert len(llm.calls) == 2


@pytest.mark.asyncio
async def test_planner_uses_existing_bounded_contour():
    llm = FakeLLM(["{}", '{"quorum": "x"}', '{"quorum": true}',
                   "{}", "{}"])
    outcome = await policy.VotePolicyPlanner(
        llm=llm, bounds=BOUNDS, fallback_mode="class_defaults").plan(
            planner_input(policy.CLASS_LIGHT))
    assert outcome.attempts <= 3
    assert len(llm.calls) <= 3


@pytest.mark.asyncio
async def test_planner_unavailable_uses_class_defaults():
    llm = FakeLLM([LLMTimeoutError("timeout")] * 5)
    outcome = await policy.VotePolicyPlanner(
        llm=llm, bounds=BOUNDS, fallback_mode="class_defaults").plan(
            planner_input(policy.CLASS_LIGHT))
    assert outcome.ok, outcome.reason
    assert outcome.fallback_used is True
    assert outcome.plan.quorum == 2
    assert outcome.plan.poll_duration_seconds == 300


@pytest.mark.asyncio
async def test_fixed_legacy_uses_scoped_policy_not_global(monkeypatch):
    """N3: intake passes the chat-scoped legacy poll/quorum."""
    from services import shop_votes as votes_module

    def forbidden(*_args, **_kwargs):
        raise AssertionError("global shop_votes.vote_policy must not be used")

    monkeypatch.setattr(votes_module, "vote_policy", forbidden)
    scoped = votes_module.VotePolicy(poll_seconds=600, quorum=5)
    outcome = await policy.VotePolicyPlanner(
        llm=None, bounds=BOUNDS, fallback_mode="fixed_legacy",
        legacy_policy=scoped,
    ).plan(planner_input(policy.CLASS_LIGHT))
    assert outcome.ok, outcome.reason
    assert outcome.plan.quorum == 5


@pytest.mark.asyncio
async def test_planner_does_not_repeat_a_transport_failure():
    """Transport owns retries/backoff; the planner makes one semantic call.

    Repeating the identical call after LLMClient already exhausted its own
    policy multiplies paid calls and latency.
    """
    llm = FakeLLM([LLMTimeoutError("timeout")] * 5)
    outcome = await policy.VotePolicyPlanner(
        llm=llm, bounds=BOUNDS, fallback_mode="class_defaults").plan(
            planner_input(policy.CLASS_LIGHT))
    assert outcome.ok, outcome.reason
    assert outcome.attempts == 1
    assert len(llm.calls) == 1


@pytest.mark.asyncio
async def test_planner_repair_bound_does_not_inherit_l1_budget(monkeypatch):
    """The vote planner owns its deterministic repair bound.

    It must not inherit ``direct_l1.L1_MAX_CALLS_PER_LEG`` from an unrelated
    contour: an L1 value of 1 must not shorten the vote planner to a single
    repair, and a large L1 value must not make it loop.
    """
    from services import direct_l1

    monkeypatch.setattr(direct_l1, "L1_MAX_CALLS_PER_LEG", 1)
    responses = [
        json.dumps(plan_dict(policy.CLASS_LIGHT, quorum=1)),
        json.dumps(plan_dict(policy.CLASS_LIGHT, poll=10)),
        json.dumps(plan_dict(policy.CLASS_LIGHT, quorum=1)),
    ]
    llm = FakeLLM(responses)
    outcome = await policy.VotePolicyPlanner(
        llm=llm, bounds=BOUNDS, fallback_mode="class_defaults").plan(
            planner_input(policy.CLASS_LIGHT))
    assert outcome.fallback_used is True
    assert outcome.attempts == 3
    assert len(llm.calls) == 3


@pytest.mark.asyncio
async def test_planner_identical_failure_stops_before_the_repair_bound(
        monkeypatch):
    """Loop protection is separate from the repair cap: identical output stops."""
    from services import direct_l1

    monkeypatch.setattr(direct_l1, "L1_MAX_CALLS_PER_LEG", 99)
    llm = FakeLLM(["not json"] * 10)
    outcome = await policy.VotePolicyPlanner(
        llm=llm, bounds=BOUNDS, fallback_mode="class_defaults").plan(
            planner_input(policy.CLASS_LIGHT))
    assert outcome.no_progress is True
    assert outcome.attempts == 2
    assert len(llm.calls) == 2


@pytest.mark.asyncio
async def test_planner_invalid_light_falls_back_but_serious_refuses():
    light_llm = FakeLLM(["not json"] * 5)
    light = await policy.VotePolicyPlanner(
        llm=light_llm, bounds=BOUNDS,
        fallback_mode="class_defaults").plan(
            planner_input(policy.CLASS_LIGHT))
    assert light.ok and light.fallback_used is True

    serious_llm = FakeLLM(["not json"] * 5)
    serious = await policy.VotePolicyPlanner(
        llm=serious_llm, bounds=BOUNDS,
        fallback_mode="class_defaults").plan(
            planner_input(policy.CLASS_SERIOUS))
    assert not serious.ok
    assert serious.plan is None


@pytest.mark.asyncio
async def test_planner_repairs_under_quorum_and_passes_exact_constraint():
    for class_key, required in (
            (policy.CLASS_LIGHT, 2),
            (policy.CLASS_MODERATE, 3),
            (policy.CLASS_SERIOUS, 5),
            (policy.CLASS_SEVERE, 7)):
        bad = plan_dict(class_key, quorum=1)
        good = plan_dict(class_key)
        llm = FakeLLM([json.dumps(bad), json.dumps(good)])
        outcome = await policy.VotePolicyPlanner(
            llm=llm, bounds=BOUNDS).plan(planner_input(class_key))
        assert outcome.ok, (class_key, outcome.reason)
        assert outcome.attempts == 2, class_key
        assert outcome.repaired is True, class_key
        assert len(llm.calls) == 2, class_key
        assert outcome.plan.quorum == required, class_key
        repair_user = llm.calls[1][0][-1]["content"]
        assert policy.REASON_QUORUM_BELOW_REQUIRED in repair_user, class_key
        assert f"required={required}" in repair_user, class_key
        assert "proposed=1" in repair_user, class_key


@pytest.mark.asyncio
async def test_planner_under_quorum_falls_back_or_refuses_after_identical_stop():
    for class_key in (policy.CLASS_LIGHT, policy.CLASS_MODERATE):
        weak = json.dumps(plan_dict(class_key, quorum=1))
        llm = FakeLLM([weak] * 5)
        outcome = await policy.VotePolicyPlanner(
            llm=llm, bounds=BOUNDS,
            fallback_mode="class_defaults").plan(planner_input(class_key))
        assert outcome.ok, class_key
        assert outcome.fallback_used is True, class_key
        assert outcome.no_progress is True, class_key
        assert outcome.attempts == 2, class_key
        assert outcome.plan.quorum in (2, 3), class_key

    for class_key in (policy.CLASS_SERIOUS, policy.CLASS_SEVERE):
        weak = json.dumps(plan_dict(class_key, quorum=1))
        llm = FakeLLM([weak] * 5)
        outcome = await policy.VotePolicyPlanner(
            llm=llm, bounds=BOUNDS,
            fallback_mode="class_defaults").plan(planner_input(class_key))
        assert not outcome.ok, class_key
        assert outcome.plan is None, class_key
        assert outcome.no_progress is True, class_key
        assert outcome.attempts == 2, class_key


@pytest.mark.asyncio
async def test_planner_uses_two_repairs_before_fallback():
    # Three different repairable failures exercise the full existing bound:
    # initial call + two corrections = 3 model calls, then fallback.
    responses = [
        json.dumps(plan_dict(policy.CLASS_LIGHT, quorum=1)),
        json.dumps(plan_dict(policy.CLASS_LIGHT, poll=10)),
        json.dumps(plan_dict(policy.CLASS_LIGHT, quorum=1)),
    ]
    llm = FakeLLM(responses)
    outcome = await policy.VotePolicyPlanner(
        llm=llm, bounds=BOUNDS,
        fallback_mode="class_defaults").plan(planner_input(policy.CLASS_LIGHT))
    assert outcome.ok
    assert outcome.fallback_used is True
    assert outcome.repaired is True
    assert outcome.attempts == 3
    assert len(llm.calls) == 3
    assert outcome.plan.quorum == 2

    serious_llm = FakeLLM([
        json.dumps(plan_dict(policy.CLASS_SERIOUS, quorum=1)),
        json.dumps(plan_dict(policy.CLASS_SERIOUS, poll=10)),
        json.dumps(plan_dict(policy.CLASS_SERIOUS, quorum=1)),
    ])
    serious = await policy.VotePolicyPlanner(
        llm=serious_llm, bounds=BOUNDS,
        fallback_mode="class_defaults").plan(planner_input(policy.CLASS_SERIOUS))
    assert not serious.ok
    assert serious.plan is None
    assert serious.attempts == 3
    assert len(serious_llm.calls) == 3


@pytest.mark.asyncio
async def test_planner_prompt_strips_user_and_order_fields():
    plan_input = planner_input(policy.CLASS_LIGHT)
    plan_input["action"]["target_key"] = "member:opaque"
    plan_input["action"]["target"]["user_id"] = 5005
    plan_input["chat_id"] = 424242
    plan_input["order_id"] = "order-secret-xyz"
    plan_input["price"] = 987654
    llm = FakeLLM([json.dumps(plan_dict(policy.CLASS_LIGHT))])
    outcome = await policy.VotePolicyPlanner(
        llm=llm, bounds=BOUNDS).plan(plan_input)
    assert outcome.ok, outcome.reason
    prompt = llm.calls[0][0][-1]["content"]
    assert policy.SCHEMA_PLAN_INPUT in prompt
    assert "capability" in prompt
    assert "5005" not in prompt
    assert "424242" not in prompt
    assert "order-secret-xyz" not in prompt
    assert "987654" not in prompt


@pytest.mark.asyncio
async def test_planner_returns_model_output_without_lexical_rules():
    valid = plan_dict(policy.CLASS_SERIOUS, poll=9000)
    llm = FakeLLM([json.dumps(valid)])
    outcome = await policy.VotePolicyPlanner(llm=llm, bounds=BOUNDS).plan(
        planner_input(policy.CLASS_SERIOUS))
    assert outcome.ok, outcome.reason
    assert outcome.plan.poll_duration_seconds == 9000
    # The input text is structured JSON, never a phrase match.
    user_message = llm.calls[0][0][-1]["content"]
    assert policy.SCHEMA_PLAN_INPUT in user_message
