"""LP-VOTING-ENGINE-01 - deterministic server decision (owner contract).

The decision is a pure function of for/against counts: no quorum, no attendance
percentage, no qualified majority, no model judgement.  0:0 is a distinct
truthful terminal state (nobody voted), not a quorum shortfall.

TEST-LIFECYCLE: CONTRACT owner=LP-VOTING-ENGINE-01 (decision table).
"""
from __future__ import annotations

import pytest

from services import shop_vote_conditions as conditions
from services import shop_votes as votes


@pytest.mark.parametrize("yes,no,expected", [
    (0, 0, conditions.OUTCOME_NO_VOTES),
    (1, 0, conditions.OUTCOME_APPROVED),
    (0, 1, conditions.OUTCOME_REJECTED),
    (1, 1, conditions.OUTCOME_TIE),
    (2, 1, conditions.OUTCOME_APPROVED),
    (50, 49, conditions.OUTCOME_APPROVED),
    (50, 50, conditions.OUTCOME_TIE),
    (49, 50, conditions.OUTCOME_REJECTED),
    (1500, 1300, conditions.OUTCOME_APPROVED),
])
def test_owner_decision_table(yes, no, expected):
    assert conditions.decide_outcome(yes, no) == expected


def test_single_yes_without_against_approves():
    # One valid yes and no against is enough; there is no minimum voter count.
    assert conditions.decide_outcome(1, 0) == conditions.OUTCOME_APPROVED


@pytest.mark.parametrize("yes,no", [(True, 0), (0, True), (-1, 0), (0, -1)])
def test_non_count_inputs_are_rejected(yes, no):
    with pytest.raises(ValueError):
        conditions.decide_outcome(yes, no)


def test_outcomes_are_distinct_vocabulary():
    assert len({conditions.OUTCOME_APPROVED, conditions.OUTCOME_REJECTED,
                conditions.OUTCOME_TIE, conditions.OUTCOME_NO_VOTES}) == 4


# ── configurable voting timers (owner Part III) ────────────────────────────
def test_owner_long_effect_timer_table():
    policy = votes.vote_policy(None)
    assert votes.resolve_vote_timer(policy, "mute", effect_seconds=3600) == 600
    assert votes.resolve_vote_timer(policy, "mute", effect_seconds=3601) == 1200
    assert votes.resolve_vote_timer(policy, "mute", effect_seconds=604800) == 3600
    assert votes.resolve_vote_timer(policy, "mute", effect_seconds=604801) == 10800
    assert votes.resolve_vote_timer(
        policy, "mute", effect_seconds=None, indefinite=True) == 21600
    assert votes.resolve_vote_timer(policy, "ban", effect_seconds=86400) == 7200
    assert votes.resolve_vote_timer(
        policy, "ban", effect_seconds=None, indefinite=True) == 43200
    assert votes.resolve_vote_timer(
        policy, "delete_new_messages", effect_seconds=3600) == 900
    assert votes.resolve_vote_timer(
        policy, "media_restrict", effect_seconds=604800) == 3600


def test_owner_one_off_timers():
    policy = votes.vote_policy(None)
    assert votes.resolve_vote_timer(policy, "kick", effect_seconds=None) == 3600
    assert votes.resolve_vote_timer(
        policy, "delete_message", effect_seconds=None) == 300
    assert votes.resolve_vote_timer(policy, "unmute", effect_seconds=None) == 900
    assert votes.resolve_vote_timer(policy, "unban", effect_seconds=None) == 1800
    # The reverse media capability uses the canonical ``media_unrestrict``
    # one-off timer row; the admin key does not need a parallel row.
    assert votes.timer_action_of("media_allow") == "media_unrestrict"
    assert votes.resolve_vote_timer(
        policy, "media_allow", effect_seconds=None) == 600
    assert votes.timer_action_kind("media_allow") == "reverse"


def test_timer_is_deterministic_for_same_inputs():
    policy = votes.vote_policy(None)
    samples = (1, 600, 3600, 86399, 604800, 10 ** 9)
    first = [votes.resolve_vote_timer(policy, "mute", effect_seconds=s)
             for s in samples]
    second = [votes.resolve_vote_timer(policy, "mute", effect_seconds=s)
              for s in samples]
    assert first == second


def test_chat_override_is_isolated_from_other_chats():
    custom = {"mute": {"ranges": [[3600, 60], [None, 120]], "indefinite": 180}}
    scoped = votes.vote_policy({"shop.votes.timers": custom})
    assert votes.resolve_vote_timer(scoped, "mute", effect_seconds=3600) == 60
    assert votes.resolve_vote_timer(scoped, "mute", effect_seconds=10 ** 9) == 120
    # unrelated action keeps the owner default
    assert votes.resolve_vote_timer(scoped, "ban", effect_seconds=3600) == 1800
    # another chat without override keeps the owner default
    other = votes.vote_policy(None)
    assert votes.resolve_vote_timer(other, "mute", effect_seconds=3600) == 600


@pytest.mark.parametrize("ranges,indefinite", [
    ([[3600, 60]], 180),                                  # no open tail
    ([[3600, 60], [3600, 120], [None, 180]], 200),        # duplicate bound
    ([[3600, 60], [1800, 120], [None, 180]], 200),        # descending
    ([[3600, 60], [None, 120]], 100),                     # indefinite < max
    ([[3600, 0], [None, 120]], 200),                      # zero vote
    ([[None, 120], [3600, 60]], 200),                     # tail not last
    ([], 200),                                            # empty
])
def test_invalid_range_tables_raise(ranges, indefinite):
    with pytest.raises(votes.TimerConfigError):
        votes.validate_timer_ranges(ranges, indefinite)


def test_valid_range_table_passes():
    assert votes.validate_timer_ranges([[3600, 60], [None, 120]], 120) is True
