"""OBLIGATIONS-CORE — pure identity/keys for a durable obligation.

The module is deliberately *pure*: it owns no database handle, scheduler,
queue, worker or registry.  It only defines the canonical string identity and
keys shared by the durable stores that already exist:

* ``action_directives`` / ``action_directive_steps`` — long lived intent,
  its plan version and logical run;
* ``shop_orders`` / ``shop_votes`` / ``shop_service_claims`` — order-scoped
  facts that must all point at the same obligation;
* ``obligation_effects`` — one observed external effect per
  ``(logical_run_key, step_index, occurrence_index)``;
* ``task_jobs`` — the existing execution queue, keyed by the same logical run.

Nothing here interprets natural language and nothing here performs I/O.
Execution, authorization, transactions and delivery stay in their existing
owner modules.

Identity lifecycle (contract §2.1.1)
-------------------------------------
``obligation_id`` is a stable string, not a foreign key to a second store:

* new obligations: ``ob1_<32 hex>`` from :func:`new_obligation_id`;
* legacy rows (pre-v62): a deterministic ``ob1_<sha256(...)[:32]>`` derived
  from the real anchor, so a backfill and a later lazy read agree;
* one id lives from creation to a terminal state and never changes on
  pause/resume/replan/replace; only ``revision``/``generation``/
  ``terms_version`` change.  A replacement is a new obligation.

Legacy normalisation
--------------------
Rows written before v62 have ``terms_version = 0 AND plan_hash = ''``.  Their
logical run key is derived deterministically from the durable directive row
(``obligation_id + ':' + revision + ':' + occurrence``) so a restart between
the backfill and the first new run cannot create a second run for the same
occurrence.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Any, Mapping

#: Prefix of every obligation id (legacy backfill and new rows share it).
OBLIGATION_ID_PREFIX = "ob1_"
#: ``ob1_`` + 32 lowercase hex characters.
OBLIGATION_HEX_LENGTH = 32

#: A pre-v62 row (``terms_version = 0 AND plan_hash = ''``).
LEGACY_TERMS_VERSION = 0

#: Effect journal states (DB CHECK constraint in ``obligation_effects``).
EFFECT_PENDING = "pending"
EFFECT_APPLIED = "applied"
EFFECT_UNKNOWN = "unknown"
EFFECT_FAILED = "failed"
EFFECT_SUPERSEDED = "superseded"
EFFECT_REVERTED = "reverted"
EFFECT_STATES = frozenset({
    EFFECT_PENDING, EFFECT_APPLIED, EFFECT_UNKNOWN, EFFECT_FAILED,
    EFFECT_SUPERSEDED, EFFECT_REVERTED,
})

#: Reconciliation marker when nothing has been reconciled yet (honest unknown).
RECONCILE_NONE = "none"
RECONCILE_PENDING = "pending"
RECONCILE_DONE = "done"
RECONCILE_ATTENTION = "attention"


def new_obligation_id() -> str:
    """Return a fresh ``ob1_<32 hex>`` obligation id.

    ``uuid4`` is already a cryptographically strong random source in CPython;
    the explicit hex length keeps the persisted format checkable.
    """
    return OBLIGATION_ID_PREFIX + uuid.uuid4().hex


def is_valid_obligation_id(value: Any) -> bool:
    """True for the canonical ``ob1_<32 lowercase hex>`` shape."""
    text = str(value or "")
    if not text.startswith(OBLIGATION_ID_PREFIX):
        return False
    body = text[len(OBLIGATION_ID_PREFIX):]
    if len(body) != OBLIGATION_HEX_LENGTH:
        return False
    return all(ch in "0123456789abcdef" for ch in body)


def legacy_obligation_id_for_order(order_id: Any) -> str:
    """Deterministic legacy id for an order-anchored row."""
    material = "legacy:" + str(order_id or "")
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()
    return OBLIGATION_ID_PREFIX + digest[:OBLIGATION_HEX_LENGTH]


def legacy_obligation_id_for_directive(directive_id: Any) -> str:
    """Deterministic legacy id for a free/legacy directive without an order."""
    material = "legacy:directive:" + str(directive_id or "")
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()
    return OBLIGATION_ID_PREFIX + digest[:OBLIGATION_HEX_LENGTH]


def legacy_obligation_id(*, order_id: Any = None,
                         directive_id: Any = None) -> str:
    """Legacy id for the real anchor: order first, then directive."""
    if str(order_id or ""):
        return legacy_obligation_id_for_order(order_id)
    return legacy_obligation_id_for_directive(directive_id)


def plan_version(revision: Any) -> int:
    """Immutable plan version for a directive revision (always >= 1)."""
    try:
        return max(1, int(revision))
    except (TypeError, ValueError):
        return 1


def canonical_json(value: Any) -> str:
    """Stable JSON used for ``plan_hash``/``desired_json`` comparisons."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


def plan_hash(plan: Mapping[str, Any] | None) -> str:
    """SHA-256 of the canonical plan document (never user prose)."""
    payload = plan if isinstance(plan, Mapping) else {}
    return hashlib.sha256(
        canonical_json(payload).encode("utf-8")).hexdigest()


def is_legacy_row(*, terms_version: Any, plan_hash_value: Any) -> bool:
    """True for a row that still uses the deterministic v0 normalisation."""
    try:
        version = int(terms_version or 0)
    except (TypeError, ValueError):
        version = 0
    return version <= LEGACY_TERMS_VERSION and not str(plan_hash_value or "")


def logical_run_key(*, obligation_id: str, plan_version: Any,
                    slot_or_event_key: Any) -> str:
    """One logical run: obligation + immutable plan version + slot/event.

    Scheduled/event runs pass the occurrence/slot/event key.  A step-scoped
    multi-step plan may pass a step key (the caller supplies the prefix); the
    key remains a single opaque string and is never re-derived from the clock.
    """
    try:
        version = max(1, int(plan_version))
    except (TypeError, ValueError):
        version = 1
    return "%s:%s:%s" % (
        str(obligation_id), version,
        str(slot_or_event_key if slot_or_event_key is not None else -1))


def step_logical_run_key(*, obligation_id: str, plan_version: Any,
                         step_key: Any) -> str:
    """Multi-step logical run key (``...:step:<step_key>``)."""
    try:
        version = max(1, int(plan_version))
    except (TypeError, ValueError):
        version = 1
    return "%s:%s:step:%s" % (
        str(obligation_id), version, str(step_key))


def operation_key(logical_run_key: str, action_key: Any = None) -> str:
    """Operation key for idempotent effects.

    The durable step row already carries its own ``action_key`` separately;
    v62 backfill defines ``operation_key = logical_run_key``.  An explicit
    ``action_key`` may be appended by new callers that need a finer key.
    """
    run = str(logical_run_key or "")
    action = str(action_key or "")
    return f"{run}:{action}" if action else run


def effect_key(logical_run_key: str, step_index: Any = -1,
               occurrence_index: Any = -1) -> str:
    """One observed external effect per run/step/occurrence.

    Missing parts are ``-1`` (never NULL) so the SQLite unique key actually
    deduplicates instead of treating NULLs as distinct.
    """
    def _index(value: Any) -> int:
        if value is None or isinstance(value, bool):
            return -1
        try:
            return int(value)
        except (TypeError, ValueError):
            return -1

    return "%s:%s:%s" % (str(logical_run_key), _index(step_index),
                         _index(occurrence_index))


def normalize_logical_run_key(*, obligation_id: str, plan_version: Any,
                              slot_or_event_key: Any,
                              terms_version: Any = 0,
                              plan_hash_value: Any = "") -> str:
    """Apply the legacy/new-row boundary without inventing a second run.

    Both branches produce the same deterministic key for a pre-v62 row, so a
    restart before the backfill writes the column and a later read that uses
    the normalisation cannot disagree.
    """
    del terms_version, plan_hash_value  # the key shape is identical by design
    return logical_run_key(obligation_id=obligation_id,
                           plan_version=plan_version,
                           slot_or_event_key=slot_or_event_key)


@dataclass(frozen=True)
class Term:
    """One obligation term: explicitly finite or explicitly indefinite.

    This is the product-agnostic primitive used by every durable obligation.
    A finite term is a positive number of seconds and renders to
    ``now + duration``.  An indefinite term has no duration and renders to
    ``expires_at = None`` — never a far-future timestamp, never ``max_runs``
    and never a 366-day substitute.  Callers must say which one they mean; a
    missing duration alone is not an indefinite term.
    """

    indefinite: bool
    duration_seconds: int | None = None

    def __post_init__(self) -> None:
        if bool(self.indefinite):
            if self.duration_seconds is not None:
                raise ValueError("indefinite term must not have a duration")
            return
        value = self.duration_seconds
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("finite term requires a positive duration")
        seconds = int(value)
        if seconds <= 0 or seconds != value:
            raise ValueError("finite term requires a positive integer duration")
        object.__setattr__(self, "duration_seconds", seconds)

    @property
    def is_indefinite(self) -> bool:
        return bool(self.indefinite)

    @property
    def is_finite(self) -> bool:
        return not bool(self.indefinite)

    def expires_at(self, now: float | int) -> int | None:
        """Absolute end instant, or ``None`` for an indefinite term."""
        if self.indefinite:
            return None
        return int(now) + int(self.duration_seconds or 0)

    def as_dict(self) -> dict:
        return {"indefinite": bool(self.indefinite),
                "duration_seconds": (None if self.indefinite
                                     else int(self.duration_seconds or 0))}

    @classmethod
    def finite(cls, duration_seconds: Any) -> "Term":
        return cls(indefinite=False, duration_seconds=duration_seconds)

    @classmethod
    def indefinite_term(cls) -> "Term":
        return cls(indefinite=True, duration_seconds=None)


def term_from_payload(*, indefinite: Any = False,
                      duration_seconds: Any = None) -> Term:
    """Build a validated :class:`Term` from a structured payload.

    ``indefinite=True`` wins only when no duration is supplied.  A payload
    that carries both, or neither, is contradictory and raises ``ValueError``
    instead of being silently coerced into a permanent action.
    """
    stated = bool(indefinite)
    if stated:
        if duration_seconds not in (None, 0):
            # A payload that carries both an explicit indefinite flag and a
            # real duration is contradictory; never silently drop either part.
            raise ValueError("indefinite term must not carry duration")
        return Term.indefinite_term()
    return Term.finite(duration_seconds)


def explicit_indefinite(*, indefinite: Any, expires_at: Any) -> bool:
    """True only for the explicit ``indefinite=1`` + ``expires_at NULL`` pair."""
    return bool(indefinite) and expires_at is None


def validate_indefinite(*, indefinite: Any, expires_at: Any) -> bool:
    """Validate the explicit-indefinite invariant, raising ``ValueError``.

    An obligation may be indefinite only when the caller explicitly says so;
    a bare ``expires_at=None`` is ambiguous and never accepted.  A far-future
    date is not an indefinite substitute.
    """
    if bool(indefinite):
        if expires_at is not None:
            raise ValueError("indefinite obligation must not have expires_at")
        return True
    return False


__all__ = [
    "OBLIGATION_ID_PREFIX",
    "OBLIGATION_HEX_LENGTH",
    "LEGACY_TERMS_VERSION",
    "EFFECT_PENDING",
    "EFFECT_APPLIED",
    "EFFECT_UNKNOWN",
    "EFFECT_FAILED",
    "EFFECT_SUPERSEDED",
    "EFFECT_REVERTED",
    "EFFECT_STATES",
    "RECONCILE_NONE",
    "RECONCILE_PENDING",
    "RECONCILE_DONE",
    "RECONCILE_ATTENTION",
    "new_obligation_id",
    "is_valid_obligation_id",
    "legacy_obligation_id_for_order",
    "legacy_obligation_id_for_directive",
    "legacy_obligation_id",
    "plan_version",
    "canonical_json",
    "plan_hash",
    "is_legacy_row",
    "logical_run_key",
    "step_logical_run_key",
    "operation_key",
    "effect_key",
    "normalize_logical_run_key",
    "Term",
    "term_from_payload",
    "explicit_indefinite",
    "validate_indefinite",
]
