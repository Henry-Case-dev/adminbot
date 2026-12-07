"""LP-VOTING-ENGINE-01 - deterministic server decision (owner contract).

The decision is a pure function of for/against counts: no quorum, no attendance
percentage, no qualified majority, no model judgement.  0:0 is a distinct
truthful terminal state (nobody voted), not a quorum shortfall.

TEST-LIFECYCLE: CONTRACT owner=LP-VOTING-ENGINE-01 (decision table).
"""
from __future__ import annotations

import pytest

from services import shop_vote_conditions as conditions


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
