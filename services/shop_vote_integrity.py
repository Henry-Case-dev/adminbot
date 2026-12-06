"""VOTING-ABUSE-INTEGRITY-01 — formal vote integrity (no semantics in code).

The model interprets a natural-language request and the server freezes a
structured vote policy before publication.  This module owns only the formal
part around that frozen record:

* one verified chat member has at most one counted ballot (Telegram updates
  can change or retract it);
* membership is read from Telegram ``getChatMember`` at vote time and again at
  finalization, never supplied by a caller;
* the electorate is frozen at ``opens_at``: a user whose join is durably
  recorded after the vote started is not counted in that poll;
* a ballot outside an open vote is refused with a typed reason;
* coordination *facts* (same-second delivery clusters, membership exclusions,
  repeated update/reject events) are classified for the durable audit result.

There is deliberately no phrase dictionary, intent regex, score threshold or
blanket cap here.  A large legitimate unanimous vote and a coordinated burst
are structurally indistinguishable from ballots alone, so the facts are
audit-only and the frozen quorum/threshold still decides the outcome.  The
actual protection is structural: verified membership, one ballot per account,
an immutable rule, a single atomic transition and a complete audit trail.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

#: The frozen eligibility rule.  Telegram Bot API cannot enumerate every
#: member of a large chat, so the rule is a live fact check, not a stored list:
#: a voter must be a non-bot member when the vote is tallied.  The electorate
#: is frozen at ``opens_at``: a user observed joining after the vote started
#: does not capture the already-running poll and their ballot is not counted.
#: Leaving (or losing membership) before tally invalidates a ballot.  Owners/
#: admins/target/initiator are not excluded; the frozen policy
#: ``participation`` section says so explicitly.
ELIGIBILITY_RULE = "member_at_tally_and_not_joined_after_start"
ELIGIBILITY_SOURCE = "telegram_get_chat_member_and_join_events"

MEMBER_STATUSES = frozenset({"creator", "administrator", "member"})
RESTRICTED_STATUS = "restricted"

#: Formal native poll options; administrative polls never accept arbitrary
#: caller-supplied choices.
VOTE_OPTIONS: tuple[str, ...] = ("За", "Против")

#: Typed ballot outcome reasons (machine codes, never user prose).
BALLOT_ACCEPTED = "accepted"
BALLOT_UNKNOWN_VOTE = "unknown_vote"
BALLOT_VOTE_CLOSED = "vote_closed"
BALLOT_STALE_UPDATE = "stale_update"
BALLOT_REPEAT_UPDATE = "repeat_update"
BALLOT_RETRACTED = "retracted"

#: Coordination result is explicitly audit-only; it never changes a tally.
COORDINATION_ASSESSMENT = "audit_only"
COORDINATION_DECIDED_BY = "frozen_quorum_and_threshold"


@dataclass(frozen=True)
class VoterEligibility:
    """Formal membership verdict for one ballot author."""

    user_id: int
    eligible: bool
    reason: str = ""
    status: str = ""
    is_bot: bool = False
    is_member: bool | None = None


def _status_of(member: Any) -> str:
    return str(getattr(getattr(member, "status", ""), "value",
                       getattr(member, "status", "")) or "")


def voter_eligibility(member: Any, *, bot_id: int | None = None,
                      user_id: int | None = None) -> VoterEligibility:
    """Classify a Telegram ``ChatMember`` object by formal fields only.

    ``creator``/``administrator``/``member`` count; a ``restricted`` member
    with ``is_member=True`` still counts; a bot never counts (including this
    bot); a left/kicked/unrestricted non-member never counts.
    """
    status = _status_of(member)
    voter = getattr(member, "user", None)
    try:
        resolved_id = int(user_id if user_id is not None
                          else getattr(voter, "id", 0) or 0)
    except (TypeError, ValueError):
        resolved_id = 0
    is_bot = bool(getattr(voter, "is_bot", False))
    if is_bot or (bot_id is not None and resolved_id == int(bot_id)):
        return VoterEligibility(resolved_id, False, "bot", status,
                                is_bot=True, is_member=None)
    is_member = getattr(member, "is_member", None)
    if status in MEMBER_STATUSES:
        return VoterEligibility(resolved_id, True, "", status, False, True)
    if status == RESTRICTED_STATUS and bool(is_member):
        return VoterEligibility(resolved_id, True, "", status, False, True)
    reason = "not_member"
    return VoterEligibility(resolved_id, False, reason, status, False,
                            (None if is_member is None else bool(is_member)))


def eligibility_rule() -> dict[str, Any]:
    """Formal, auditable description of the frozen eligibility rule."""
    return {
        "rule": ELIGIBILITY_RULE,
        "source": ELIGIBILITY_SOURCE,
        "bots_allowed": False,
        "owner_allowed": True,
        "administrator_allowed": True,
        "initiator_allowed": True,
        "target_allowed": True,
        "passive_members_keep_vote": True,
        # §8: состав фиксируется при старте, вступившие после него не
        # захватывают текущий опрос.  Telegram не перечисляет всех членов,
        # поэтому положительным доказательством вступления служит событие
        # join, записанное после ``opens_at``; отсутствие записи не лишает
        # голоса легитимного тихого участника.
        "join_during_vote": "excluded_if_joined_after_start",
        "join_cutoff": "opens_at",
        "join_evidence": "durable_join_event",
        "leave_during_vote": "excluded_at_tally",
    }


def _ballot_value(ballot: Any, key: str, default: Any = None) -> Any:
    if isinstance(ballot, Mapping):
        return ballot.get(key, default)
    return getattr(ballot, key, default)


def coordination_facts(
    ballots: Iterable[Any], *,
    events: Iterable[Mapping[str, Any]] = (),
    excluded_nonmember: int = 0,
    excluded_bot: int = 0,
    excluded_unverified: int = 0,
    excluded_new_member: int = 0,
) -> dict[str, Any]:
    """Describe coordination-relevant facts from durable ballots/events.

    The result is stored in ``shop_votes.result_json`` and emitted as an audit
    event when something is worth a human look.  It is **not** a score and it
    never changes the tally.  A same-second cluster uses the transport's own
    one-second timestamp resolution; it is a factual observation, not an
    accusation.
    """
    counted: list[Any] = []
    retracted = 0
    for ballot in ballots:
        options = _ballot_value(ballot, "option_ids", ()) or ()
        if not options:
            retracted += 1
            continue
        counted.append(ballot)

    by_second: dict[tuple[int, int], list[int]] = {}
    for ballot in counted:
        try:
            at = int(_ballot_value(ballot, "first_cast_at", 0) or 0)
            if at <= 0:
                at = int(_ballot_value(ballot, "updated_at", 0) or 0)
            user_id = int(_ballot_value(ballot, "user_id", 0) or 0)
            option = int(_ballot_value(ballot, "choice", 0))
        except (TypeError, ValueError):
            continue
        if at <= 0 or user_id <= 0:
            continue
        by_second.setdefault((at, option), []).append(user_id)

    clusters = [
        {"at": int(at), "option": int(option), "count": len(users)}
        for (at, option), users in by_second.items() if len(users) > 1
    ]
    clusters.sort(key=lambda item: (-item["count"], item["at"],
                                    item["option"]))
    actions = [str(event.get("action") or "") for event in events]
    change_events = sum(1 for action in actions if action == "ballot_change")
    retract_events = sum(1 for action in actions if action == "ballot_retract")
    rejected_events = sum(1 for action in actions
                          if action == "ballot_rejected")
    signals: list[str] = []
    if excluded_nonmember:
        signals.append("nonmember_ballot")
    if excluded_bot:
        signals.append("bot_ballot")
    if excluded_unverified:
        signals.append("unverified_ballot")
    if excluded_new_member:
        signals.append("joined_during_vote")
    if clusters:
        signals.append("same_second_cluster")
    if rejected_events:
        signals.append("rejected_ballot")
    if change_events or retract_events:
        signals.append("ballot_changes")
    return {
        "assessment": COORDINATION_ASSESSMENT,
        "decided_by": COORDINATION_DECIDED_BY,
        "eligible_rule": ELIGIBILITY_RULE,
        "ballots": len(counted) + retracted,
        "counted": len(counted),
        "retracted": retracted,
        "distinct_voters": len({int(_ballot_value(b, "user_id", 0) or 0)
                                for b in counted}),
        "same_second_clusters": clusters,
        "same_second_max": (clusters[0]["count"] if clusters else 1),
        "ballot_change_events": change_events,
        "ballot_retract_events": retract_events,
        "rejected_ballot_events": rejected_events,
        "excluded": {
            "nonmember": int(excluded_nonmember),
            "bot": int(excluded_bot),
            "unverified": int(excluded_unverified),
            "joined_after_start": int(excluded_new_member),
        },
        "signals": sorted(set(signals)),
    }


__all__ = [
    "BALLOT_ACCEPTED", "BALLOT_REPEAT_UPDATE", "BALLOT_RETRACTED",
    "BALLOT_STALE_UPDATE", "BALLOT_UNKNOWN_VOTE", "BALLOT_VOTE_CLOSED",
    "COORDINATION_ASSESSMENT", "COORDINATION_DECIDED_BY", "ELIGIBILITY_RULE",
    "ELIGIBILITY_SOURCE", "VOTE_OPTIONS", "VoterEligibility",
    "coordination_facts", "eligibility_rule", "voter_eligibility",
]
