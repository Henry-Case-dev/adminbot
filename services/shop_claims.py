"""SHOP-CONFLICT-MODEL-01 — typed server-side conflict model for shop effects.

One closed grammar of *effect resources* (not product names) describes what an
active shop purchase actually occupies:

    personality.core:chat:<chat_id>                  exclusive
    avatar.photo:global                              exclusive
    behavior.rule:chat:<chat>:user:<uid>:<dimension> shared
    moderation.decision:chat:<chat>:target:<uid>     exclusive, protected
    system.stop:global                               exclusive, protected
    owner.authority:global                           exclusive, protected

The module is a *library*: no second executor, scheduler, money path or claim
registry.  Durable rows live in ``shop_service_claims``/``shop_replacements``
(migration v59); claim reads/writes are executed by ``SQLiteShopStore`` on its
existing single connection so the payment transaction stays atomic.

Design decisions implemented here (see
``plans/features/epic-living-personality/design-auction-conflict-calendar.md``):

* Conflict is decided by the actual effect/scope/resource/target, never by the
  product name alone.  Two independent task purchases with no claims do not
  conflict; two opposite language rules for the same participant do.
* A server-only :func:`resolve_conflict` decides money/authority consequences.
  LLM output may suggest semantic contradictions (``claims_from_plan``) but can
  never pick chat/user/price or grant replacement authority.
* Protected claims (running votes, moderation decisions, system/owner stops)
  are never displaceable by money, including admin seizure.
* The frozen quote carries ``terms["claims"]`` and (for a replacement) the
  exact ``terms["replace"]`` agreement.  Invoice/pre-checkout/success compare it
  with live state; a stale agreement is a typed refusal, never a silent
  upcharge.

The DDL below is applied verbatim by migration v59 in ``services.database``.
Old code (2.58.298) never reads these tables, so a code-only rollback is safe.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable, Mapping, Protocol, Sequence

logger = logging.getLogger(__name__)

SHOP_CLAIMS_MIGRATION_STEP_NAME = "shop_claims_v59"
SHOP_SERVICE_CLAIMS_TABLE = "shop_service_claims"
SHOP_REPLACEMENTS_TABLE = "shop_replacements"
SHOP_CLAIMS_SCHEMA_VERSION = 59

# ---------------------------------------------------------------------------
# DDL (migration v59) — copied from the approved design
# ---------------------------------------------------------------------------

SHOP_SERVICE_CLAIMS_DDL = """
CREATE TABLE IF NOT EXISTS shop_service_claims (
    resource_key     TEXT    NOT NULL,
    holder_order_id  TEXT    NOT NULL,
    holder_user_id   INTEGER NOT NULL,
    mode             TEXT    NOT NULL CHECK (mode IN ('exclusive','shared')),
    state            TEXT    NOT NULL CHECK (state IN ('pending','held','released')),
    protected        INTEGER NOT NULL DEFAULT 0,
    holder_ref       TEXT    NOT NULL DEFAULT '',
    value_json       TEXT    NOT NULL DEFAULT '{}',
    bid_xtr          INTEGER NOT NULL DEFAULT 0,
    bid_source       TEXT    NOT NULL DEFAULT 'stars',
    revision         INTEGER NOT NULL DEFAULT 1,
    active_until     INTEGER NOT NULL,
    release_reason   TEXT    NOT NULL DEFAULT '',
    created_at       INTEGER NOT NULL,
    updated_at       INTEGER NOT NULL,
    PRIMARY KEY (resource_key, holder_order_id)
)
"""

#: At most ONE live exclusive holder per resource.  This partial unique index
#: is the physical race arbiter: a second concurrent exclusive claim cannot
#: exist, regardless of application-level reads.
SHOP_CLAIMS_INDEX_DDL: tuple[str, ...] = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_claim_exclusive_holder "
    "ON shop_service_claims(resource_key) "
    "WHERE mode = 'exclusive' AND state IN ('pending','held')",
    "CREATE INDEX IF NOT EXISTS idx_shop_claim_order "
    "ON shop_service_claims(holder_order_id)",
    "CREATE INDEX IF NOT EXISTS idx_shop_claim_state_until "
    "ON shop_service_claims(state, active_until)",
)

SHOP_REPLACEMENTS_DDL = """
CREATE TABLE IF NOT EXISTS shop_replacements (
    replacement_id    TEXT    PRIMARY KEY,
    resource_key      TEXT    NOT NULL,
    kind              TEXT    NOT NULL CHECK (kind IN ('replace','admin')),
    new_order_id      TEXT    NOT NULL,
    new_user_id       INTEGER NOT NULL,
    new_bid_xtr       INTEGER NOT NULL,
    replaced_order_id TEXT    NOT NULL,
    replaced_user_id  INTEGER NOT NULL,
    replaced_bid_xtr  INTEGER NOT NULL,
    replaced_revision INTEGER NOT NULL,
    factor_millis     INTEGER NOT NULL DEFAULT 0,
    refund_required   INTEGER NOT NULL DEFAULT 0,
    refund_queued     INTEGER NOT NULL DEFAULT 0,
    state             TEXT    NOT NULL CHECK (state IN ('swapped','applied','restored','failed')),
    snapshot_json     TEXT    NOT NULL DEFAULT '{}',
    reason            TEXT    NOT NULL DEFAULT '',
    created_at        INTEGER NOT NULL,
    updated_at        INTEGER NOT NULL,
    UNIQUE (new_order_id, resource_key),
    UNIQUE (replaced_order_id, resource_key)
)
"""

SHOP_REPLACEMENTS_INDEX_DDL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_shop_replacements_state "
    "ON shop_replacements(state, created_at)",
)

SHOP_CLAIMS_DDL: tuple[str, ...] = (
    SHOP_SERVICE_CLAIMS_DDL,
    *SHOP_CLAIMS_INDEX_DDL,
    SHOP_REPLACEMENTS_DDL,
    *SHOP_REPLACEMENTS_INDEX_DDL,
)

# ---------------------------------------------------------------------------
# Typed errors
# ---------------------------------------------------------------------------


class ShopClaimError(Exception):
    """Base class for typed claim/conflict refusals."""


class InvalidResourceKey(ShopClaimError):
    def __init__(self, resource_key: Any):
        super().__init__(f"invalid claim resource key: {resource_key!r}")
        self.resource_key = resource_key


class InvalidClaim(ShopClaimError):
    """A frozen/planned claim is outside the closed server grammar."""

    def __init__(self, reason: str):
        super().__init__(f"invalid claim: {reason}")
        self.reason = reason


class ClaimConflict(ShopClaimError):
    def __init__(self, resource_key: str, *, reason: str = "claim_conflict"):
        super().__init__(f"claim conflict on {resource_key}: {reason}")
        self.resource_key = str(resource_key)
        self.reason = str(reason)


class ExclusiveClaimHeld(ClaimConflict):
    def __init__(self, resource_key: str, holder_order_id: str = ""):
        super().__init__(resource_key, reason="exclusive_claim_held")
        self.holder_order_id = str(holder_order_id)


class ClaimAlreadyExists(ClaimConflict):
    def __init__(self, resource_key: str, holder_order_id: str):
        super().__init__(resource_key, reason="claim_already_exists")
        self.holder_order_id = str(holder_order_id)


class ClaimRevisionConflict(ClaimConflict):
    def __init__(self, resource_key: str, expected_revision: int,
                 actual_revision: int | None = None):
        super().__init__(resource_key, reason="claim_revision_stale")
        self.expected_revision = int(expected_revision)
        self.actual_revision = actual_revision


class ClaimStoreUnavailable(ShopClaimError):
    def __init__(self, detail: str = ""):
        super().__init__(f"claim store unavailable: {detail}")
        self.detail = detail


class ReplaceStale(ShopClaimError):
    def __init__(self, reason: str = "replace_stale"):
        super().__init__(f"frozen replacement is stale: {reason}")
        self.reason = str(reason)


class ProtectedClaim(ShopClaimError):
    def __init__(self, resource_key: str = "",
                 reason: str = "protected_claim"):
        super().__init__(f"protected claim on {resource_key}: {reason}")
        self.resource_key = str(resource_key)
        self.reason = str(reason)


# ---------------------------------------------------------------------------
# Enums / typed reason values
# ---------------------------------------------------------------------------


class ClaimMode(str, Enum):
    EXCLUSIVE = "exclusive"
    SHARED = "shared"


class ClaimState(str, Enum):
    PENDING = "pending"
    HELD = "held"
    RELEASED = "released"


class ConflictState(str, Enum):
    """Design §3.4 classification (worst-first aggregation)."""

    INDEPENDENT = "independent"
    COMPATIBLE = "compatible"
    EXCLUSIVE = "exclusive"
    BLOCKED = "blocked"


REASON_PROTECTED_CLAIM = "protected_claim"
REASON_VOTE_IN_PROGRESS = "vote_in_progress"
REASON_BID_PRICE_STALE = "bid_price_stale"
REASON_CLAIM_REVISION_STALE = "claim_revision_stale"
REASON_HOLDER_CHANGED = "holder_changed"
REASON_NOT_BIDDABLE = "not_biddable"
REASON_LIVE_CLAIM_MISSING = "live_claim_missing"
REASON_HOLDER_PRESENT = "holder_present"
REASON_UNCLAIMED = "unclaimed"
REASON_SELF_REPLACEMENT = "self_replacement"
REASON_ADMIN_REPLACEMENT = "admin_replacement"
REASON_REPLACEMENT = "replacement"
REASON_COMPATIBLE = "compatible"
REASON_INDEPENDENT = "independent"

#: Closed server-owned dimension tokens for shared behavior rules.  The
#: planner may only *select* one of these, never invent a dimension.
BEHAVIOR_DIMENSIONS: frozenset[str] = frozenset({
    "answer_language",
    "reply_length",
    "formality",
    "topic_filter",
    "address_style",
})

#: Products whose quote occupies a slot and therefore has a primary claim.
SLOT_CLAIM_PRODUCTS: frozenset[str] = frozenset({
    "personality",
    "personality_vote",
    "avatar",
})

_BEHAVIOR_KEY_RE = re.compile(
    r"^behavior\.rule:chat:(-?\d+):user:(\d+):([a-z_]+)$")
#: A rule that applies to the whole chat has the same typed resource identity
#: minus the participant segment.  The owner's example is participant-scoped,
#: but §13 explicitly allows other conflict scopes; the model may only pick the
#: *scope*, never the chat itself.
_BEHAVIOR_CHAT_KEY_RE = re.compile(
    r"^behavior\.rule:chat:(-?\d+):([a-z_]+)$")
_MODERATION_KEY_RE = re.compile(
    r"^moderation\.decision:chat:(-?\d+):target:(\d+)$")
_PERSONALITY_KEY_RE = re.compile(r"^personality\.core:chat:(-?\d+)$")


def _int_id(value: Any, *, allow_zero: bool = False) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value == 0 and not allow_zero:
        return None
    return int(value)


def personality_key(chat_id: int) -> str:
    value = _int_id(chat_id)
    if value is None:
        raise InvalidResourceKey(f"personality chat_id={chat_id!r}")
    return f"personality.core:chat:{value}"


def avatar_key() -> str:
    return "avatar.photo:global"


def behavior_key(chat_id: int, user_id: int, dimension: str) -> str:
    value = _int_id(chat_id)
    user = _int_id(user_id)
    dim = str(dimension or "").strip()
    if value is None or user is None or dim not in BEHAVIOR_DIMENSIONS:
        raise InvalidResourceKey(
            f"behavior chat={chat_id!r} user={user_id!r} dim={dimension!r}")
    return f"behavior.rule:chat:{value}:user:{user}:{dim}"


def behavior_chat_key(chat_id: int, dimension: str) -> str:
    """Whole-chat behavior rule identity (owner §13 scope, no participant)."""
    value = _int_id(chat_id)
    dim = str(dimension or "").strip()
    if value is None or dim not in BEHAVIOR_DIMENSIONS:
        raise InvalidResourceKey(
            f"behavior chat={chat_id!r} dim={dimension!r}")
    return f"behavior.rule:chat:{value}:{dim}"


def moderation_key(chat_id: int, target_user_id: int) -> str:
    value = _int_id(chat_id)
    target = _int_id(target_user_id)
    if value is None or target is None:
        raise InvalidResourceKey(
            f"moderation chat={chat_id!r} target={target_user_id!r}")
    return f"moderation.decision:chat:{value}:target:{target}"


SYSTEM_STOP_KEY = "system.stop:global"
OWNER_AUTHORITY_KEY = "owner.authority:global"


def is_valid_resource_key(resource_key: Any) -> bool:
    text = str(resource_key or "")
    if not text:
        return False
    if text in (avatar_key(), SYSTEM_STOP_KEY, OWNER_AUTHORITY_KEY):
        return True
    match = _BEHAVIOR_KEY_RE.match(text)
    if match is not None:
        return match.group(3) in BEHAVIOR_DIMENSIONS
    chat_match = _BEHAVIOR_CHAT_KEY_RE.match(text)
    if chat_match is not None:
        return chat_match.group(2) in BEHAVIOR_DIMENSIONS
    return bool(_PERSONALITY_KEY_RE.match(text)
                or _MODERATION_KEY_RE.match(text))


def require_resource_key(resource_key: Any) -> str:
    text = str(resource_key or "")
    if not is_valid_resource_key(text):
        raise InvalidResourceKey(text)
    return text


def _canonical_value(value: Any) -> str:
    if value is None:
        return "{}"
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))
    except (TypeError, ValueError):
        return json.dumps(str(value), ensure_ascii=False)


def canonical_value(value: Any) -> str:
    """Stable comparison form of a claim value (never used as a secret)."""
    return _canonical_value(value)


#: ``active_until`` value meaning "this live claim has no end".  The column is
#: NOT NULL, so a genuinely indefinite obligation is represented explicitly as
#: 0 rather than a fabricated future date.  No product in this branch currently
#: has such an executor; the representation stays generic for a real unbounded
#: obligation.  Live/release readers treat 0 as never-expiring; the claim ends
#: only through the ordinary release/cancel path.
CLAIM_NO_EXPIRY = 0


def claim_is_live(active_until: Any, now_epoch: int | None = None) -> bool:
    """Whether a claim's ``active_until`` is still in force at ``now_epoch``."""
    moment = int(now_epoch if now_epoch is not None else time.time())
    try:
        until = int(active_until)
    except (TypeError, ValueError):
        return False
    return until == CLAIM_NO_EXPIRY or until > moment


# ---------------------------------------------------------------------------
# Claim rows / requested claim specs
# ---------------------------------------------------------------------------


def _row_get(row: Any, key: str, default: Any = None) -> Any:
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


@dataclass(frozen=True)
class Claim:
    """One durable ``shop_service_claims`` row."""

    resource_key: str
    holder_order_id: str
    holder_user_id: int
    mode: ClaimMode
    state: ClaimState
    protected: bool = False
    holder_ref: str = ""
    value: Mapping[str, Any] = field(default_factory=dict)
    bid_xtr: int = 0
    bid_source: str = "stars"
    revision: int = 1
    active_until: int = 0
    release_reason: str = ""
    created_at: int = 0
    updated_at: int = 0

    @property
    def value_json(self) -> str:
        return _canonical_value(dict(self.value or {}))

    def live(self, now_epoch: int | None = None) -> bool:
        if self.state not in (ClaimState.PENDING, ClaimState.HELD):
            return False
        return claim_is_live(self.active_until, now_epoch)

    def as_terms(self) -> dict[str, Any]:
        return {
            "resource_key": self.resource_key,
            "holder_order_id": self.holder_order_id,
            "holder_user_id": int(self.holder_user_id),
            "mode": self.mode.value,
            "state": self.state.value,
            "protected": bool(self.protected),
            "holder_ref": self.holder_ref,
            "value": dict(self.value or {}),
            "bid_xtr": int(self.bid_xtr),
            "bid_source": self.bid_source,
            "revision": int(self.revision),
            "active_until": int(self.active_until),
        }

    def to_row(self) -> tuple[Any, ...]:
        return (
            self.resource_key,
            self.holder_order_id,
            int(self.holder_user_id),
            self.mode.value,
            self.state.value,
            1 if self.protected else 0,
            str(self.holder_ref or ""),
            self.value_json,
            int(self.bid_xtr),
            str(self.bid_source or "stars"),
            int(self.revision),
            int(self.active_until),
            str(self.release_reason or ""),
            int(self.created_at),
            int(self.updated_at),
        )

    @classmethod
    def from_row(cls, row: Any) -> "Claim":
        raw_value = _row_get(row, "value_json", "{}") or "{}"
        try:
            value = json.loads(raw_value)
        except (TypeError, ValueError):
            value = {}
        if not isinstance(value, Mapping):
            value = {}
        return cls(
            resource_key=str(_row_get(row, "resource_key", "")),
            holder_order_id=str(_row_get(row, "holder_order_id", "")),
            holder_user_id=int(_row_get(row, "holder_user_id", 0) or 0),
            mode=ClaimMode(str(_row_get(row, "mode", ClaimMode.EXCLUSIVE.value))),
            state=ClaimState(str(_row_get(row, "state", ClaimState.HELD.value))),
            protected=bool(_row_get(row, "protected", 0)),
            holder_ref=str(_row_get(row, "holder_ref", "") or ""),
            value=dict(value),
            bid_xtr=int(_row_get(row, "bid_xtr", 0) or 0),
            bid_source=str(_row_get(row, "bid_source", "stars") or "stars"),
            revision=int(_row_get(row, "revision", 1) or 1),
            active_until=int(_row_get(row, "active_until", 0) or 0),
            release_reason=str(_row_get(row, "release_reason", "") or ""),
            created_at=int(_row_get(row, "created_at", 0) or 0),
            updated_at=int(_row_get(row, "updated_at", 0) or 0),
        )


@dataclass(frozen=True)
class ClaimSpec:
    """A claim a purchase *would* hold (frozen into ``quote.terms``)."""

    resource_key: str
    mode: ClaimMode = ClaimMode.EXCLUSIVE
    value: Mapping[str, Any] = field(default_factory=dict)
    protected: bool = False
    holder_ref: str = ""
    active_until: int = 0
    bid_xtr: int = 0
    bid_source: str = "stars"

    def __post_init__(self) -> None:
        object.__setattr__(self, "resource_key",
                           require_resource_key(self.resource_key))

    def as_terms(self) -> dict[str, Any]:
        return {
            "resource_key": self.resource_key,
            "mode": self.mode.value,
            "value": dict(self.value or {}),
            "protected": bool(self.protected),
            "holder_ref": str(self.holder_ref or ""),
            "active_until": int(self.active_until),
            "bid_xtr": int(self.bid_xtr),
            "bid_source": str(self.bid_source or "stars"),
        }

    @classmethod
    def from_terms(cls, raw: Mapping[str, Any]) -> "ClaimSpec":
        if not isinstance(raw, Mapping):
            raise InvalidClaim("claim must be an object")
        resource = require_resource_key(raw.get("resource_key"))
        try:
            mode = ClaimMode(str(raw.get("mode") or ClaimMode.EXCLUSIVE.value))
        except ValueError as exc:
            raise InvalidClaim(f"unknown mode {raw.get('mode')!r}") from exc
        value = raw.get("value")
        if value is not None and not isinstance(value, Mapping):
            raise InvalidClaim("claim value must be an object")
        return cls(
            resource_key=resource,
            mode=mode,
            value=dict(value or {}),
            protected=bool(raw.get("protected", False)),
            holder_ref=str(raw.get("holder_ref") or ""),
            active_until=int(raw.get("active_until") or 0),
            bid_xtr=int(raw.get("bid_xtr") or 0),
            bid_source=str(raw.get("bid_source") or "stars"),
        )


@dataclass(frozen=True)
class ConflictView:
    """Read model surfaced through ``Offer.conflict``/``OfferContext.conflict``."""

    state: ConflictState
    resource_key: str = ""
    holder_order_id: str = ""
    holder_user_id: int | None = None
    holder_label: str = ""
    active_until: int | None = None
    current_bid_xtr: int = 0
    required_xtr: int | None = None
    factor_millis: int = 0
    #: Tariff price of the *requested* term (SHOP-AUCTION-01).  Frozen into the
    #: replace agreement so the payment path can recompute the auction price
    #: without trusting the client or the offer object.
    tier_price_xtr: int | None = None
    biddable: bool = False
    protected: bool = False
    protected_reason: str = ""
    revision: int = 0
    mode: ClaimMode = ClaimMode.EXCLUSIVE
    value: Mapping[str, Any] = field(default_factory=dict)
    #: Frozen reverse-moderation agreement (owner §5): affected contribution
    #: ids/revisions + server price.  Present only for a reverse quote; the
    #: reader still treats the protected contributions as the real holders.
    agreement: Mapping[str, Any] | None = None

    @property
    def blocks_purchase(self) -> bool:
        return self.state is ConflictState.BLOCKED or (
            self.state is ConflictState.EXCLUSIVE and not self.biddable)

    def as_terms(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "resource_key": self.resource_key,
            "holder_order_id": self.holder_order_id,
            "holder_user_id": self.holder_user_id,
            "holder_label": self.holder_label,
            "active_until": self.active_until,
            "current_bid_xtr": int(self.current_bid_xtr),
            "required_xtr": self.required_xtr,
            "factor_millis": int(self.factor_millis),
            "tier_price_xtr": self.tier_price_xtr,
            "biddable": bool(self.biddable),
            "protected": bool(self.protected),
            "protected_reason": self.protected_reason,
            "revision": int(self.revision),
            "mode": self.mode.value,
            "value": dict(self.value or {}),
            "agreement": (dict(self.agreement)
                          if isinstance(self.agreement, Mapping) else None),
        }


@dataclass(frozen=True)
class ConflictDecision:
    allowed: bool
    state: ConflictState
    reason: str
    replacement: bool = False
    resource_key: str = ""
    required_xtr: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": bool(self.allowed),
            "state": self.state.value,
            "reason": self.reason,
            "replacement": bool(self.replacement),
            "resource_key": self.resource_key,
            "required_xtr": self.required_xtr,
        }


# ---------------------------------------------------------------------------
# Product → claim mapping (effect/scope based, not a per-example handler)
# ---------------------------------------------------------------------------


def _product_value(product_key: Any) -> str:
    return str(getattr(product_key, "value", product_key) or "")


def _target_user_id(target: Mapping[str, Any] | None) -> int | None:
    if not isinstance(target, Mapping):
        return None
    for key in ("target_user_id", "user_id", "addressed_user_id",
                "target_uid"):
        value = target.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, int) and value > 0:
            return int(value)
    return None


def _plan_expiry(plan: Mapping[str, Any], target: Mapping[str, Any] | None,
                 now: int) -> int:
    candidates = [plan.get("expires_at")]
    if isinstance(target, Mapping):
        candidates.append(target.get("expires_at"))
    for raw in candidates:
        if isinstance(raw, bool) or raw is None:
            continue
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        if value > now:
            return value
    return 0


def claims_from_plan(plan: Any, *, chat_id: int | None,
                     target: Mapping[str, Any] | None = None,
                     now: int | None = None) -> tuple[ClaimSpec, ...]:
    """Map a frozen typed plan's ``claims`` to server resource keys.

    The plan may only *select* a resource/dimension/value.  Chat, user, price
    and grants are always taken from trusted server context (the order and the
    typed target), never from the model output.  Unknown resources or
    dimensions raise: they are a server contract violation, not a silent
    "independent purchase".
    """
    if not isinstance(plan, Mapping):
        return ()
    raw_claims = plan.get("claims")
    if raw_claims is None:
        return ()
    if not isinstance(raw_claims, (list, tuple)):
        raise InvalidClaim("plan claims must be a list")
    moment = int(now if now is not None else time.time())
    active_until = _plan_expiry(plan, target, moment)
    addressed_user = _target_user_id(target)
    if addressed_user is None:
        # The compiled plan's own ``targets`` block is server-produced by
        # ``validate_plan`` (roster/known-id resolution), never raw model
        # output.  A behavior rule needs that trusted participant key.
        plan_targets = plan.get("targets")
        if isinstance(plan_targets, Mapping):
            addressed_user = _target_user_id(plan_targets)
    claims: list[ClaimSpec] = []
    for entry in raw_claims:
        if not isinstance(entry, Mapping):
            raise InvalidClaim("plan claim must be an object")
        resource = str(entry.get("resource") or "").strip()
        dimension = str(entry.get("dimension") or "").strip()
        scope = str(entry.get("scope") or "user").strip().lower()
        value = entry.get("value")
        if value is not None and not isinstance(value, Mapping):
            value = {"value": value}
        payload = dict(value or {})
        if resource == "behavior":
            if scope in ("chat", "global", "whole_chat"):
                if chat_id is None:
                    raise InvalidClaim(
                        "chat-wide behavior claim requires a chat")
                try:
                    key = behavior_chat_key(chat_id, dimension)
                except InvalidResourceKey as exc:
                    raise InvalidClaim(
                        f"unknown behavior dimension {dimension!r}") from exc
            elif scope in ("user", "participant", "target"):
                if addressed_user is None:
                    raise InvalidClaim(
                        "behavior claim requires a trusted target")
                try:
                    key = behavior_key(chat_id, addressed_user, dimension)
                except InvalidResourceKey as exc:
                    raise InvalidClaim(
                        f"unknown behavior dimension {dimension!r}") from exc
            else:
                raise InvalidClaim(f"unknown behavior claim scope {scope!r}")
            payload.setdefault("dimension", dimension)
            claims.append(ClaimSpec(
                resource_key=key, mode=ClaimMode.SHARED, value=payload,
                protected=False, active_until=active_until))
        elif resource in ("personality", "personality.core", "core"):
            if dimension and dimension != "core":
                raise InvalidClaim(
                    f"personality claim dimension {dimension!r}")
            if chat_id is None:
                raise InvalidClaim("personality claim requires a chat")
            try:
                key = personality_key(chat_id)
            except InvalidResourceKey as exc:
                raise InvalidClaim("personality claim requires a chat") from exc
            claims.append(ClaimSpec(
                resource_key=key,
                mode=ClaimMode.EXCLUSIVE, value=payload,
                protected=False, active_until=active_until))
        else:
            raise InvalidClaim(f"unknown plan claim resource {resource!r}")
    return tuple({c.resource_key: c for c in claims}.values())


def static_claims(product_key: Any, *, chat_id: int | None,
                  target: Mapping[str, Any] | None = None,
                  now: int | None = None) -> tuple[ClaimSpec, ...]:
    """Deterministic product → claims mapping (design §3.2)."""
    product = _product_value(product_key)
    moment = int(now if now is not None else time.time())
    if product in ("personality", "personality_vote"):
        if chat_id is None:
            return ()
        # ``personality_vote`` freezes the same core resource; its live
        # ``pending`` row is created by the vote lifecycle and is protected.
        return (ClaimSpec(resource_key=personality_key(chat_id),
                          mode=ClaimMode.EXCLUSIVE, active_until=moment),)
    if product == "avatar":
        return (ClaimSpec(resource_key=avatar_key(),
                          mode=ClaimMode.EXCLUSIVE, active_until=moment),)
    if product == "moderation":
        if chat_id is None:
            return ()
        uid = _target_user_id(target)
        if uid is None:
            return ()
        return (ClaimSpec(resource_key=moderation_key(chat_id, uid),
                          mode=ClaimMode.EXCLUSIVE, protected=True,
                          active_until=moment),)
    if product == "task":
        plan = None
        if isinstance(target, Mapping):
            plan = target.get("plan")
            if not isinstance(plan, Mapping) and "claims" in target:
                plan = target
        if plan is None:
            return ()
        return claims_from_plan(plan, chat_id=chat_id, target=target,
                                now=moment)
    # image_generation is a per-user pack: generations never compete.
    return ()


def slot_resource_keys(product_key: Any, chat_id: int | None) -> tuple[str, ...]:
    """Resource keys that decide the legacy slot for a slot-bearing product."""
    product = _product_value(product_key)
    if product in ("personality", "personality_vote") and chat_id is not None:
        return (personality_key(chat_id),)
    if product == "avatar":
        return (avatar_key(),)
    return ()


# ---------------------------------------------------------------------------
# Classification / resolution
# ---------------------------------------------------------------------------


def _spec_like_mode(value: Any) -> ClaimMode:
    mode = getattr(value, "mode", ClaimMode.EXCLUSIVE)
    return mode if isinstance(mode, ClaimMode) else ClaimMode(str(mode))


def _spec_like_value(value: Any) -> Mapping[str, Any]:
    raw = getattr(value, "value", None)
    return raw if isinstance(raw, Mapping) else {}


def _spec_like_protected(value: Any) -> bool:
    return bool(getattr(value, "protected", False))


def _spec_like_state(value: Any) -> ClaimState | None:
    state = getattr(value, "state", None)
    if state is None:
        return None
    return state if isinstance(state, ClaimState) else ClaimState(str(state))


def classify(left: ClaimSpec | Claim,
             right: ClaimSpec | Claim) -> ConflictState:
    """Classify two effects by their actual resource/scope/value.

    * no shared resource key → ``INDEPENDENT``
    * shared resource, both ``shared`` and equal value → ``COMPATIBLE``
    * any exclusive side, or shared with a different value → ``EXCLUSIVE``
    * any protected/pending-vote side on a shared resource → ``BLOCKED``
    """
    if str(getattr(left, "resource_key", "")) != str(
            getattr(right, "resource_key", "")):
        return ConflictState.INDEPENDENT
    if _spec_like_protected(left) or _spec_like_protected(right):
        return ConflictState.BLOCKED
    if (_spec_like_state(right) is ClaimState.PENDING
            or _spec_like_state(left) is ClaimState.PENDING):
        return ConflictState.BLOCKED
    if (_spec_like_mode(left) is ClaimMode.SHARED
            and _spec_like_mode(right) is ClaimMode.SHARED):
        if canonical_value(_spec_like_value(left)) == canonical_value(
                _spec_like_value(right)):
            return ConflictState.COMPATIBLE
        return ConflictState.EXCLUSIVE
    return ConflictState.EXCLUSIVE


def classify_claims(specs: Sequence[ClaimSpec],
                    live: Sequence[Claim]) -> ConflictState:
    worst = ConflictState.INDEPENDENT
    rank = {ConflictState.INDEPENDENT: 0, ConflictState.COMPATIBLE: 1,
            ConflictState.EXCLUSIVE: 2, ConflictState.BLOCKED: 3}
    for spec in specs:
        for claim in live:
            state = classify(spec, claim)
            if rank[state] > rank[worst]:
                worst = state
    return worst


def _deny(state: ConflictState, reason: str, resource_key: str = "",
          required_xtr: int | None = None) -> ConflictDecision:
    return ConflictDecision(False, state, reason, False, resource_key,
                            required_xtr)


def _allow(state: ConflictState, reason: str, resource_key: str = "",
           replacement: bool = False,
           required_xtr: int | None = None) -> ConflictDecision:
    return ConflictDecision(True, state, reason, replacement, resource_key,
                            required_xtr)


def _group_live(live: Sequence[Claim]) -> dict[str, list[Claim]]:
    grouped: dict[str, list[Claim]] = {}
    for claim in live:
        grouped.setdefault(claim.resource_key, []).append(claim)
    return grouped


def _shared_equal(spec: ClaimSpec, claim: Claim) -> bool:
    return (spec.mode is ClaimMode.SHARED and claim.mode is ClaimMode.SHARED
            and canonical_value(spec.value) == canonical_value(claim.value))


def resolve_conflict(specs: Sequence[ClaimSpec], live: Sequence[Claim], *,
                     requester_user_id: int,
                     expected_holder_order_id: str | None = None,
                     expected_revision: int | None = None,
                     expected_bid_xtr: int | None = None,
                     admin: bool = False,
                     biddable: bool = True,
                     required_xtr: int | None = None,
                     now: int | None = None) -> ConflictDecision:
    """Single server decision function (design §3.5).

    Order matters: protected/vote over ALL live holders → allow
    independent/compatible → self replacement → admin → paid replacement with
    matching expectations → typed denial.  LLM output is never an input.

    R1-F1/R1-F2 (Wave 2 B): a multi-claim plan must never short-circuit on the
    first self-held resource before another claimed resource is checked, and a
    shared resource may have several live holders — every one of them is
    compared, not just the last row for that key.
    """
    moment = int(now if now is not None else time.time())
    live = tuple(c for c in live if c.live(moment))
    grouped = _group_live(live)

    # 1. Any protected/pending claim on a requested resource blocks the whole
    #    purchase, even when another claim is the requester's own.
    for spec in specs:
        for claim in grouped.get(spec.resource_key, ()):
            if claim.protected:
                return _deny(ConflictState.BLOCKED, REASON_PROTECTED_CLAIM,
                             spec.resource_key, required_xtr)
            if claim.state is ClaimState.PENDING:
                return _deny(ConflictState.BLOCKED, REASON_VOTE_IN_PROGRESS,
                             spec.resource_key, required_xtr)

    # 2. Classify every spec against every live holder of its resource.
    exclusive: list[tuple[ClaimSpec, Claim]] = []
    compatible = False
    for spec in specs:
        for claim in grouped.get(spec.resource_key, ()):
            if _shared_equal(spec, claim):
                compatible = True
                continue
            exclusive.append((spec, claim))
    if not exclusive:
        if compatible:
            return _allow(ConflictState.COMPATIBLE, REASON_COMPATIBLE)
        return _allow(ConflictState.INDEPENDENT, REASON_INDEPENDENT)

    # A single frozen replace agreement covers exactly one resource.  A plan
    # owning two different exclusive resources is not silently sold as one
    # replacement: it must be purchased as independent claims.
    distinct = {spec.resource_key for spec, _ in exclusive}
    if len(distinct) > 1:
        return _deny(ConflictState.EXCLUSIVE, REASON_NOT_BIDDABLE,
                     exclusive[0][0].resource_key, required_xtr)

    # Every exclusive side must be an exclusive-mode claim owned by someone
    # else; shared rules are compatible or non-displaceable, never biddable.
    for spec, claim in exclusive:
        if (spec.mode is not ClaimMode.EXCLUSIVE
                or claim.mode is not ClaimMode.EXCLUSIVE):
            return _deny(ConflictState.EXCLUSIVE, REASON_NOT_BIDDABLE,
                         spec.resource_key, required_xtr)

    if all(int(claim.holder_user_id) == int(requester_user_id)
           for _, claim in exclusive):
        return _allow(ConflictState.EXCLUSIVE, REASON_SELF_REPLACEMENT,
                      exclusive[0][0].resource_key, replacement=True,
                      required_xtr=required_xtr)
    if admin:
        # Admin authority never bypasses a protected claim (handled above);
        # on a normal paid effect it wins with price 0.
        return _allow(ConflictState.EXCLUSIVE, REASON_ADMIN_REPLACEMENT,
                      exclusive[0][0].resource_key, replacement=True,
                      required_xtr=0)
    if not biddable:
        return _deny(ConflictState.EXCLUSIVE, REASON_NOT_BIDDABLE,
                     exclusive[0][0].resource_key, required_xtr)

    spec, claim = exclusive[0]
    if (expected_holder_order_id is not None
            and claim.holder_order_id != str(expected_holder_order_id)):
        return _deny(ConflictState.EXCLUSIVE, REASON_HOLDER_CHANGED,
                     spec.resource_key, required_xtr)
    if (expected_revision is not None
            and int(claim.revision) != int(expected_revision)):
        return _deny(ConflictState.EXCLUSIVE, REASON_CLAIM_REVISION_STALE,
                     spec.resource_key, required_xtr)
    if (expected_bid_xtr is not None
            and int(claim.bid_xtr) != int(expected_bid_xtr)):
        return _deny(ConflictState.EXCLUSIVE, REASON_BID_PRICE_STALE,
                     spec.resource_key, required_xtr)
    return _allow(ConflictState.EXCLUSIVE, REASON_REPLACEMENT,
                  spec.resource_key, replacement=True,
                  required_xtr=required_xtr)



def build_conflict_view(specs: Sequence[ClaimSpec],
                        live: Sequence[Claim], *,
                        biddable: bool = False,
                        required_xtr: int | None = None,
                        factor_millis: int = 0,
                        tier_price_xtr: int | None = None,
                        holder_label: str = "",
                        reverse_terms: Mapping[str, Any] | None = None,
                        now: int | None = None) -> ConflictView | None:
    """Read-only view of the strongest live claim for these specs.

    ``reverse_terms`` (owner §5) is the frozen reverse agreement built by
    ``moderation_reverse_terms``; when every live blocker is an affected
    settled contribution it returns the authorized reverse view instead of the
    generic protected block. Any pending vote / foreign protected claim still
    blocks.
    """
    moment = int(now if now is not None else time.time())
    live = tuple(c for c in live if c.live(moment))
    if not specs or not live:
        return None
    if reverse_terms is not None:
        affected = {str(item.get("holder_order_id") or "")
                    for item in (reverse_terms.get("affected") or ())
                    if isinstance(item, Mapping)}
        relevant = [c for c in live
                    if c.resource_key in {spec.resource_key for spec in specs}]
        blockers = [
            c for c in relevant
            if not (c.holder_order_id in affected
                    and c.value.get("kind") == "moderation_contribution")]
        if not blockers and any(c.holder_order_id in affected
                                for c in relevant):
            return reverse_conflict_view(
                specs, live, reverse_terms=reverse_terms,
                required_xtr=required_xtr, holder_label=holder_label,
                now=moment)
    grouped = _group_live(live)
    worst: ConflictView | None = None
    rank = {ConflictState.COMPATIBLE: 1, ConflictState.EXCLUSIVE: 2,
            ConflictState.BLOCKED: 3}
    for spec in specs:
        for claim in grouped.get(spec.resource_key, ()):
            if claim.protected:
                view = ConflictView(
                    state=ConflictState.BLOCKED,
                    resource_key=claim.resource_key,
                    holder_order_id=claim.holder_order_id,
                    holder_user_id=int(claim.holder_user_id),
                    holder_label=holder_label,
                    active_until=int(claim.active_until),
                    current_bid_xtr=int(claim.bid_xtr),
                    required_xtr=required_xtr,
                    factor_millis=int(factor_millis),
                    tier_price_xtr=tier_price_xtr, biddable=False,
                    protected=True,
                    protected_reason=(
                        REASON_VOTE_IN_PROGRESS
                        if claim.state is ClaimState.PENDING
                        else REASON_PROTECTED_CLAIM),
                    revision=int(claim.revision), mode=claim.mode,
                    value=dict(claim.value or {}))
            elif claim.state is ClaimState.PENDING:
                view = ConflictView(
                    state=ConflictState.BLOCKED,
                    resource_key=claim.resource_key,
                    holder_order_id=claim.holder_order_id,
                    holder_user_id=int(claim.holder_user_id),
                    holder_label=holder_label,
                    active_until=int(claim.active_until),
                    current_bid_xtr=int(claim.bid_xtr),
                    required_xtr=required_xtr,
                    factor_millis=int(factor_millis),
                    tier_price_xtr=tier_price_xtr, biddable=False,
                    protected=True, protected_reason=REASON_VOTE_IN_PROGRESS,
                    revision=int(claim.revision), mode=claim.mode,
                    value=dict(claim.value or {}))
            else:
                compatible = _shared_equal(spec, claim)
                state = (ConflictState.COMPATIBLE if compatible
                         else ConflictState.EXCLUSIVE)
                can_bid = bool(
                    biddable and state is ConflictState.EXCLUSIVE
                    and spec.mode is ClaimMode.EXCLUSIVE
                    and claim.mode is ClaimMode.EXCLUSIVE
                    and not claim.protected)
                view = ConflictView(
                    state=state, resource_key=claim.resource_key,
                    holder_order_id=claim.holder_order_id,
                    holder_user_id=int(claim.holder_user_id),
                    holder_label=holder_label,
                    active_until=int(claim.active_until),
                    current_bid_xtr=int(claim.bid_xtr),
                    required_xtr=required_xtr,
                    factor_millis=int(factor_millis),
                    tier_price_xtr=tier_price_xtr, biddable=can_bid,
                    protected=False, protected_reason="",
                    revision=int(claim.revision), mode=claim.mode,
                    value=dict(claim.value or {}))
            if worst is None or rank[view.state] > rank[worst.state]:
                worst = view
            elif (worst is not None and rank[view.state] == rank[worst.state]
                  and view.state is ConflictState.EXCLUSIVE
                  and not view.biddable):
                # A non-biddable exclusive holder is the honest worst case.
                worst = view
    return worst


# ---------------------------------------------------------------------------
# Frozen replace agreement
# ---------------------------------------------------------------------------


def replacement_terms(claim_or_view: Claim | ConflictView) -> dict[str, Any]:
    """Exact expected holder state frozen into ``quote.terms["replace"]``."""
    resource_key = str(getattr(claim_or_view, "resource_key", "") or "")
    holder_order_id = str(
        getattr(claim_or_view, "holder_order_id", "") or "")
    holder_user_id = getattr(claim_or_view, "holder_user_id", None)
    revision = int(getattr(claim_or_view, "revision", 0) or 0)
    if isinstance(claim_or_view, Claim):
        bid_xtr = int(claim_or_view.bid_xtr)
        active_until = int(claim_or_view.active_until)
        mode = claim_or_view.mode.value
    else:
        bid_xtr = int(getattr(claim_or_view, "current_bid_xtr", 0) or 0)
        active_until = int(getattr(claim_or_view, "active_until", 0) or 0)
        mode = getattr(claim_or_view, "mode", ClaimMode.EXCLUSIVE)
        mode = getattr(mode, "value", mode)
    return {
        "resource_key": resource_key,
        "holder_order_id": holder_order_id,
        "holder_user_id": (int(holder_user_id)
                           if holder_user_id is not None else None),
        "revision": revision,
        "bid_xtr": bid_xtr,
        "mode": str(mode),
        "active_until": active_until,
    }


def replace_matches(terms: Mapping[str, Any],
                    live: Claim) -> tuple[bool, str]:
    """Compare a frozen replace agreement with the live claim row."""
    if not isinstance(terms, Mapping):
        return False, REASON_LIVE_CLAIM_MISSING
    if str(terms.get("resource_key") or "") != live.resource_key:
        return False, REASON_HOLDER_CHANGED
    if live.protected:
        return False, REASON_PROTECTED_CLAIM
    if live.state is ClaimState.PENDING:
        return False, REASON_VOTE_IN_PROGRESS
    if str(terms.get("holder_order_id") or "") != live.holder_order_id:
        return False, REASON_HOLDER_CHANGED
    if terms.get("revision") is not None:
        try:
            expected = int(terms.get("revision"))
        except (TypeError, ValueError):
            return False, REASON_CLAIM_REVISION_STALE
        if expected != int(live.revision):
            return False, REASON_CLAIM_REVISION_STALE
    if terms.get("bid_xtr") is not None:
        try:
            expected_bid = int(terms.get("bid_xtr"))
        except (TypeError, ValueError):
            return False, REASON_BID_PRICE_STALE
        if expected_bid != int(live.bid_xtr):
            return False, REASON_BID_PRICE_STALE
    return True, ""


def assert_replace_terms(terms: Mapping[str, Any], live: Claim) -> None:
    ok, reason = replace_matches(terms, live)
    if ok:
        return
    if reason in (REASON_PROTECTED_CLAIM, REASON_VOTE_IN_PROGRESS):
        raise ProtectedClaim(str(live.resource_key), reason)
    raise ReplaceStale(reason)


def replace_view_matches(terms: Mapping[str, Any],
                         view: ConflictView) -> tuple[bool, str]:
    """Compare the frozen agreement with a live ``ConflictView``."""
    if view.protected:
        return False, (view.protected_reason or REASON_PROTECTED_CLAIM)
    if view.state is ConflictState.BLOCKED:
        return False, (view.protected_reason or REASON_PROTECTED_CLAIM)
    if str(terms.get("resource_key") or "") != view.resource_key:
        return False, REASON_HOLDER_CHANGED
    if str(terms.get("holder_order_id") or "") != view.holder_order_id:
        return False, REASON_HOLDER_CHANGED
    if terms.get("revision") is not None:
        try:
            expected = int(terms.get("revision"))
        except (TypeError, ValueError):
            return False, REASON_CLAIM_REVISION_STALE
        if expected != int(view.revision):
            return False, REASON_CLAIM_REVISION_STALE
    if terms.get("bid_xtr") is not None:
        try:
            expected_bid = int(terms.get("bid_xtr"))
        except (TypeError, ValueError):
            return False, REASON_BID_PRICE_STALE
        if expected_bid != int(view.current_bid_xtr):
            return False, REASON_BID_PRICE_STALE
    if terms.get("required_xtr") is not None:
        # SHOP-AUCTION-01: the frozen auction price is part of the agreement.
        # A factor/settings change recomputes a different required price; the
        # quote must be re-confirmed, never silently charged.
        try:
            expected_required = int(terms.get("required_xtr"))
        except (TypeError, ValueError):
            return False, REASON_BID_PRICE_STALE
        if view.required_xtr is None or int(view.required_xtr) != expected_required:
            return False, REASON_BID_PRICE_STALE
    return True, ""


# ---------------------------------------------------------------------------
# Quote/order guards (used by invoice/pre-checkout/success)
# ---------------------------------------------------------------------------


def claim_specs_from_terms(terms: Mapping[str, Any]) -> tuple[ClaimSpec, ...]:
    raw = terms.get("claims") if isinstance(terms, Mapping) else None
    if raw is None:
        return ()
    if not isinstance(raw, (list, tuple)):
        raise InvalidClaim("frozen claims must be a list")
    specs: list[ClaimSpec] = []
    for item in raw:
        if not isinstance(item, Mapping):
            raise InvalidClaim("frozen claim must be an object")
        specs.append(ClaimSpec.from_terms(item))
    return tuple(specs)


def claim_resource_keys(terms: Mapping[str, Any]) -> tuple[str, ...]:
    keys: list[str] = []
    for spec in claim_specs_from_terms(terms):
        keys.append(spec.resource_key)
    replace = terms.get("replace") if isinstance(terms, Mapping) else None
    if isinstance(replace, Mapping):
        resource = str(replace.get("resource_key") or "")
        if resource:
            keys.append(require_resource_key(resource))
    return tuple(dict.fromkeys(keys))


#: Owner §5 reverse moderation capabilities (lift an existing paid effect).
REVERSE_CAPABILITIES: Mapping[str, str] = {
    "unmute": "mute",
    "unban": "ban",
    "media_allow": "media_restrict",
}


def reverse_moderation_capability(capability: Any) -> str | None:
    return REVERSE_CAPABILITIES.get(str(capability or "").strip())


def moderation_reverse_terms(
        live: Sequence[Claim], *, chat_id: int, target_user_id: int,
        capability: Any, requester_user_id: int,
        base_price_xtr: int | None, factor_millis: int,
        admin: bool = False, now: int | None = None) -> dict[str, Any]:
    """Pure server builder for the frozen reverse-moderation agreement.

    Owner §5: a reverse action has its own fixed base price; for different
    buyers the price is ``max(base, ceil(sum(ACTIVE affected contributions) ×
    factor))``. It freezes every affected contribution id/revision so the
    payment/effect path can re-assert exactly the same set (no double refund,
    no late contribution change). Only settled **shop** contributions are
    affected; manual admin restrictions are not invented into the agreement.
    """
    lifted = reverse_moderation_capability(capability)
    if lifted is None:
        raise InvalidClaim(f"not a reverse moderation capability: {capability!r}")
    key = moderation_key(chat_id, target_user_id)
    moment = int(now if now is not None else time.time())
    contributions = tuple(
        c for c in live
        if c.resource_key == key
        and c.state is ClaimState.HELD
        and c.mode is ClaimMode.SHARED
        and c.value.get("kind") == "moderation_contribution"
        and c.value.get("capability") == lifted
        and c.live(moment))
    if not contributions:
        raise InvalidClaim("no settled shop contribution to reverse")
    affected = moderation_contribution_terms(contributions)
    sum_bid = sum(int(c.bid_xtr) for c in contributions)
    same_buyer = all(int(c.holder_user_id) == int(requester_user_id)
                     for c in contributions)
    from services import shop_auction
    quoted = shop_auction.required_price(
        tier_price_xtr=base_price_xtr, active_bid_xtr=sum_bid,
        factor_millis=int(factor_millis), holder_is_buyer=same_buyer,
        admin=bool(admin))
    return {
        "kind": "moderation_reverse",
        "resource_key": key,
        "capability": str(capability),
        "lifted": lifted,
        "requester_user_id": int(requester_user_id),
        "affected": list(affected),
        "moderation_contributions": list(affected),
        "base_price_xtr": max(0, int(base_price_xtr or 0)),
        # One frozen authoritative tariff field for every stage (quote,
        # payment, effect). ``frozen_tier_price`` reads this key.
        "tier_price_xtr": max(0, int(base_price_xtr or 0)),
        "sum_bid_xtr": int(sum_bid),
        "factor_millis": int(factor_millis),
        "quoted_price_xtr": int(quoted),
        "holder_is_buyer": bool(same_buyer),
        "admin": bool(admin),
    }


def reverse_agreement_matches(terms: Mapping[str, Any],
                              frozen: Mapping[str, Any]) -> tuple[bool, str]:
    """Compare a frozen reverse agreement with the current server agreement."""
    def _normal(value: Any) -> list[dict[str, Any]]:
        rows = value if isinstance(value, (list, tuple)) else ()
        out = []
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            out.append({
                "holder_order_id": str(row.get("holder_order_id") or ""),
                "holder_user_id": int(row.get("holder_user_id") or 0),
                "revision": int(row.get("revision") or 0),
                "bid_xtr": int(row.get("bid_xtr") or 0),
                "active_until": int(row.get("active_until") or 0),
            })
        return sorted(out, key=lambda item: item["holder_order_id"])

    expected = _normal(terms.get("moderation_contributions"))
    actual = _normal(frozen.get("moderation_contributions"))
    if not expected or expected != actual:
        return False, REASON_HOLDER_CHANGED
    for field_name, reason in (
            ("quoted_price_xtr", REASON_BID_PRICE_STALE),
            ("base_price_xtr", REASON_BID_PRICE_STALE),
            ("factor_millis", REASON_BID_PRICE_STALE)):
        if int(terms.get(field_name) or 0) != int(frozen.get(field_name) or 0):
            return False, reason
    return True, ""


def reverse_conflict_view(specs: Sequence[ClaimSpec],
                          live: Sequence[Claim],
                          *, reverse_terms: Mapping[str, Any],
                          required_xtr: int | None = None,
                          holder_label: str = "",
                          now: int | None = None) -> ConflictView:
    """Read model for an authorized reverse quote (owner §5).

    The affected contributions stay the real protected holders; the reverse
    offer is biddable at the frozen server price and carries the agreement.
    """
    agreement = dict(reverse_terms)
    affected_ids = {str(item.get("holder_order_id") or "")
                    for item in (agreement.get("affected") or ())
                    if isinstance(item, Mapping)}
    moment = int(now if now is not None else time.time())
    first = next((c for c in live
                  if c.holder_order_id in affected_ids and c.live(moment)), None)
    required = (agreement.get("quoted_price_xtr")
                if required_xtr is None else required_xtr)
    resource_key = str(agreement.get("resource_key") or "")
    if not resource_key and specs:
        resource_key = specs[0].resource_key
    return ConflictView(
        state=ConflictState.EXCLUSIVE,
        resource_key=resource_key,
        holder_order_id=(first.holder_order_id if first else ""),
        holder_user_id=(int(first.holder_user_id) if first else None),
        holder_label=holder_label,
        active_until=(int(first.active_until) if first else None),
        current_bid_xtr=int(agreement.get("sum_bid_xtr") or 0),
        required_xtr=(int(required) if required is not None else None),
        factor_millis=int(agreement.get("factor_millis") or 0),
        tier_price_xtr=agreement.get("base_price_xtr"),
        biddable=True,
        protected=False,
        revision=(int(first.revision) if first else 0),
        mode=ClaimMode.EXCLUSIVE,
        value={},
        agreement=agreement)


def _assert_reverse_order_claims(order: Any, store: Any,
                                 replace: Mapping[str, Any],
                                 *, now: int) -> None:
    """Re-assert a frozen reverse agreement at payment (same transaction)."""
    key = str(replace.get("resource_key") or "")
    if not key:
        raise ReplaceStale(REASON_LIVE_CLAIM_MISSING)
    reader = getattr(store, "live_claims", None)
    if not callable(reader):
        raise ClaimStoreUnavailable("claim DAO unavailable for reverse")
    try:
        live = tuple(reader((key,), now=now))
    except ClaimStoreUnavailable:
        raise
    except Exception as exc:      # noqa: BLE001 — unknown = fail closed
        raise ClaimStoreUnavailable(str(exc)) from exc
    lifted = str(replace.get("lifted") or "")
    live_contrib = {
        c.holder_order_id: c for c in live
        if c.resource_key == key
        and c.state is ClaimState.HELD
        and c.mode is ClaimMode.SHARED
        and c.value.get("kind") == "moderation_contribution"
        and c.value.get("capability") == lifted}
    frozen = [item for item in (replace.get("moderation_contributions") or ())
              if isinstance(item, Mapping)]
    frozen_ids = {str(item.get("holder_order_id") or "") for item in frozen}
    if not frozen or set(live_contrib) != frozen_ids:
        raise ReplaceStale(REASON_HOLDER_CHANGED)
    # A changed frozen contribution is stale before any foreign-guard class is
    # reported, so the caller gets the precise reason.
    for item in frozen:
        claim = live_contrib.get(str(item.get("holder_order_id") or ""))
        if claim is None:
            raise ReplaceStale(REASON_LIVE_CLAIM_MISSING)
        if int(claim.revision) != int(item.get("revision") or 0):
            raise ReplaceStale(REASON_CLAIM_REVISION_STALE)
        if int(claim.active_until) != int(item.get("active_until") or 0):
            raise ReplaceStale(REASON_HOLDER_CHANGED)
    # A new pending vote / foreign protected claim that appeared after the
    # reverse consent must block payment, not only quote/effect. The frozen
    # affected contributions are the only allowed live blockers.
    for claim in live:
        if (claim.holder_order_id in frozen_ids
                and claim.value.get("kind") == "moderation_contribution"
                and claim.state is ClaimState.HELD):
            continue
        if claim.state is ClaimState.PENDING:
            raise ProtectedClaim(key, REASON_VOTE_IN_PROGRESS)
        if claim.protected:
            raise ProtectedClaim(key, REASON_PROTECTED_CLAIM)
        raise ReplaceStale(REASON_HOLDER_CHANGED)
    from services import shop_auction
    contributions = tuple(live_contrib.values())
    tier = replace.get("tier_price_xtr")
    if tier is None:
        tier = replace.get("base_price_xtr")
    quoted = shop_auction.required_price(
        tier_price_xtr=tier,
        active_bid_xtr=sum(int(c.bid_xtr) for c in contributions),
        factor_millis=int(replace.get("factor_millis") or 0),
        holder_is_buyer=bool(replace.get("holder_is_buyer")),
        admin=bool(replace.get("admin")))
    frozen_quoted = replace.get("quoted_price_xtr")
    if frozen_quoted is None or int(quoted) != int(frozen_quoted):
        raise ReplaceStale(REASON_BID_PRICE_STALE)
    if int(replace.get("sum_bid_xtr") or 0) != sum(
            int(c.bid_xtr) for c in contributions):
        raise ReplaceStale(REASON_BID_PRICE_STALE)


def assert_order_claims(order: Any, store: Any, *,
                        now: int | None = None) -> None:
    """Re-assert the frozen claim/replace agreement against live rows.

    Runs inside the same transaction as ``verify_successful_payment`` +
    ``mark_paid`` in the success path, so a stale bid cannot be honoured and
    no second effect is applied.  A store without the v59 claim DAO (old code
    or a plain test double) is treated as "no claim rows": the legacy order
    slot remains authoritative, exactly as before v59.
    """
    quote = getattr(order, "quote", None)
    terms = getattr(quote, "terms", None)
    if not isinstance(terms, Mapping):
        return
    specs = claim_specs_from_terms(terms)
    replace = terms.get("replace")
    if isinstance(replace, Mapping) \
            and str(replace.get("kind") or "") == "moderation_reverse":
        moment = int(now if now is not None else time.time())
        _assert_reverse_order_claims(order, store, replace, now=moment)
        return
    if not specs and not isinstance(replace, Mapping):
        # Quotes frozen before v59 have no claim terms.  Derive the static
        # effect scope so an in-flight 2.58.298 quote still cannot be paid
        # while a protected/exclusive claim owns the resource.
        product = getattr(order, "product_key", None)
        target = terms.get("target") or terms.get("payload") \
            or terms.get("params")
        chat_id = (getattr(order, "chat_id", None)
                   or getattr(order, "origin_chat_id", None))
        try:
            specs = static_claims(
                product, chat_id=chat_id,
                target=target if isinstance(target, Mapping) else None,
                now=int(now if now is not None else time.time()))
        except ShopClaimError:
            specs = ()
    if not specs and not isinstance(replace, Mapping):
        return
    keys = [spec.resource_key for spec in specs]
    if isinstance(replace, Mapping):
        resource = str(replace.get("resource_key") or "")
        if resource:
            keys.append(resource)
    keys = tuple(dict.fromkeys(keys))
    if not keys:
        return
    reader = getattr(store, "live_claims", None)
    if not callable(reader):
        logger.debug("[shop-claims] store has no claim DAO; legacy slot only")
        return
    moment = int(now if now is not None else time.time())
    live = tuple(reader(keys, now=moment))
    grouped = _group_live(live)
    order_id = str(getattr(order, "order_id", "") or "")
    if isinstance(replace, Mapping):
        resource = str(replace.get("resource_key") or "")
        candidates = [claim for claim in grouped.get(resource, ())
                      if claim.holder_order_id == order_id]
        if candidates:
            return          # already swapped (replayed payment)
        claims = grouped.get(resource) or []
        claim = next((c for c in claims
                      if c.holder_order_id == str(
                          replace.get("holder_order_id") or "")), None)
        if claim is None:
            raise ReplaceStale(REASON_LIVE_CLAIM_MISSING)
        assert_replace_terms(replace, claim)
        try:
            from services import shop_auction
            quote = getattr(order, "quote", None)
            admin = str(getattr(getattr(quote, "authorization_source", None),
                                "value", "")) == "admin_bypass"
            charged = int(getattr(quote, "actual_price_xtr", 0) or 0)
            ok, reason = shop_auction.price_matches_terms(
                terms, claim,
                buyer_user_id=int(getattr(order, "buyer_user_id", 0) or 0),
                admin=admin, charged_xtr=charged)
            if not ok:
                raise ReplaceStale(reason)
        except ReplaceStale:
            raise
        except Exception:      # noqa: BLE001 — price proof unavailable: refuse
            logger.warning("[shop-claims] frozen price check failed | order=%s",
                           order_id, exc_info=True)
            raise ReplaceStale(REASON_BID_PRICE_STALE)
    for spec in specs:
        for claim in grouped.get(spec.resource_key, ()):
            if claim.holder_order_id == order_id:
                continue
            if claim.protected:
                raise ProtectedClaim(spec.resource_key, REASON_PROTECTED_CLAIM)
            if claim.state is ClaimState.PENDING:
                raise ProtectedClaim(spec.resource_key, REASON_VOTE_IN_PROGRESS)
            if _shared_equal(spec, claim):
                continue
            if (isinstance(replace, Mapping) and str(
                    replace.get("resource_key") or "") == spec.resource_key
                    and claim.holder_order_id == str(
                        replace.get("holder_order_id") or "")):
                continue
            raise ClaimConflict(spec.resource_key, reason=REASON_HOLDER_PRESENT)


def assert_context_claims(terms: Mapping[str, Any],
                          conflict: ConflictView | None, *,
                          order_id: str | None = None) -> None:
    """Quote-scope assertion used by invoice/pre-checkout contexts."""
    if not isinstance(terms, Mapping):
        return
    replace = terms.get("replace")
    if isinstance(replace, Mapping) \
            and str(replace.get("kind") or "") == "moderation_reverse":
        if conflict is None or not isinstance(conflict.agreement, Mapping):
            raise ReplaceStale(REASON_LIVE_CLAIM_MISSING)
        ok, reason = reverse_agreement_matches(replace, conflict.agreement)
        if not ok:
            if reason in (REASON_PROTECTED_CLAIM, REASON_VOTE_IN_PROGRESS):
                raise ProtectedClaim(conflict.resource_key, reason)
            raise ReplaceStale(reason)
        return
    if isinstance(replace, Mapping):
        if conflict is None:
            raise ReplaceStale(REASON_LIVE_CLAIM_MISSING)
        if order_id and conflict.holder_order_id == str(order_id):
            return          # already the holder (replayed checkout)
        ok, reason = replace_view_matches(replace, conflict)
        if not ok:
            if reason in (REASON_PROTECTED_CLAIM, REASON_VOTE_IN_PROGRESS):
                raise ProtectedClaim(conflict.resource_key, reason)
            raise ReplaceStale(reason)
        return
    specs = claim_specs_from_terms(terms)
    if not specs or conflict is None:
        # A context without live claim data is the legacy all-available test
        # context; the store-level guard still runs in the money path.
        return
    if order_id and conflict.holder_order_id == str(order_id):
        return
    if conflict.protected:
        raise ProtectedClaim(conflict.resource_key,
                             conflict.protected_reason
                             or REASON_PROTECTED_CLAIM)
    if conflict.state is ConflictState.BLOCKED:
        raise ProtectedClaim(conflict.resource_key,
                             conflict.protected_reason
                             or REASON_PROTECTED_CLAIM)
    if conflict.state is ConflictState.EXCLUSIVE:
        raise ClaimConflict(conflict.resource_key, reason=REASON_HOLDER_PRESENT)


# ---------------------------------------------------------------------------
# Store port (implemented by SQLiteShopStore on its single connection)
# ---------------------------------------------------------------------------


class ClaimStore(Protocol):
    def live_claims(self, resource_keys: Sequence[str], *,
                    now: int | None = None) -> tuple[Claim, ...]: ...

    def claims_for_order(self, order_id: str) -> tuple[Claim, ...]: ...

    def insert_claim(self, claim: Claim) -> Claim: ...


__all__ = [
    "BEHAVIOR_DIMENSIONS",
    "Claim",
    "ClaimAlreadyExists",
    "ClaimConflict",
    "ClaimMode",
    "ClaimRevisionConflict",
    "ClaimSpec",
    "ClaimState",
    "ClaimStore",
    "ClaimStoreUnavailable",
    "ConflictDecision",
    "ConflictState",
    "ConflictView",
    "ExclusiveClaimHeld",
    "InvalidClaim",
    "InvalidResourceKey",
    "OWNER_AUTHORITY_KEY",
    "ProtectedClaim",
    "REASON_ADMIN_REPLACEMENT",
    "REASON_BID_PRICE_STALE",
    "REASON_CLAIM_REVISION_STALE",
    "REASON_COMPATIBLE",
    "REASON_HOLDER_CHANGED",
    "REASON_HOLDER_PRESENT",
    "REASON_INDEPENDENT",
    "REASON_LIVE_CLAIM_MISSING",
    "REASON_NOT_BIDDABLE",
    "REASON_PROTECTED_CLAIM",
    "REASON_REPLACEMENT",
    "REASON_SELF_REPLACEMENT",
    "REASON_UNCLAIMED",
    "REASON_VOTE_IN_PROGRESS",
    "ReplaceStale",
    "SHOP_CLAIMS_DDL",
    "SHOP_CLAIMS_MIGRATION_STEP_NAME",
    "SHOP_CLAIMS_SCHEMA_VERSION",
    "SHOP_REPLACEMENTS_TABLE",
    "SHOP_SERVICE_CLAIMS_TABLE",
    "SLOT_CLAIM_PRODUCTS",
    "SYSTEM_STOP_KEY",
    "assert_context_claims",
    "assert_order_claims",
    "assert_replace_terms",
    "avatar_key",
    "behavior_chat_key",
    "behavior_key",
    "build_conflict_view",
    "canonical_value",
    "claim_resource_keys",
    "claim_specs_from_terms",
    "claims_from_plan",
    "classify",
    "classify_claims",
    "is_valid_resource_key",
    "moderation_key",
    "moderation_reverse_terms",
    "personality_key",
    "REVERSE_CAPABILITIES",
    "replace_matches",
    "replace_view_matches",
    "replacement_terms",
    "reverse_agreement_matches",
    "reverse_conflict_view",
    "reverse_moderation_capability",
    "require_resource_key",
    "resolve_conflict",
    "slot_resource_keys",
    "static_claims",
]

def moderation_contributions(live: Sequence[Claim], capability: str) -> tuple[Claim, ...]:
    """Only settled shop effects are commercially reversible contributions.

    Protected pending votes, owner stops and unrelated claims retain the
    ordinary conflict rules. This marker is produced after confirmed effect,
    never accepted from a user's target or a model's plan.
    """
    return tuple(c for c in live if c.state is ClaimState.HELD
                 and c.mode is ClaimMode.SHARED
                 and c.value.get("kind") == "moderation_contribution"
                 and c.value.get("capability") == capability)


def moderation_contribution_terms(live: Sequence[Claim]) -> list[dict]:
    return [{"holder_order_id": c.holder_order_id,
             "holder_user_id": c.holder_user_id, "revision": c.revision,
             "bid_xtr": c.bid_xtr, "active_until": c.active_until}
            for c in sorted(live, key=lambda c: c.holder_order_id)]


def assert_moderation_agreement(order, store, *, now: int) -> None:
    quote = order.quote
    terms = quote.terms if quote and isinstance(quote.terms, Mapping) else {}
    params = terms.get("params") or {}
    capability = str(params.get("capability") or "")
    lifted = {"unmute": "mute", "unban": "ban",
              "media_allow": "media_restrict"}.get(capability)
    uid = _target_user_id(params)
    if uid is None:
        return
    key = moderation_key(order.chat_id, uid)
    order_id = str(getattr(order, "order_id", "") or "")
    # A running collective vote owns a protected *pending* claim on this same
    # resource (created before poll exposure). It is this order's own claim and
    # must never count as an unauthorized competing holder: the moderation
    # agreement is about previously settled contributions only.
    live = tuple(c for c in store.live_claims((key,), now=now)
                 if c.holder_order_id != order_id)
    candidates = moderation_contributions(live, lifted or capability)
    agreement = terms.get("replace")
    if not lifted:
        # Compatible additions keep all paid contributions. Ban dominance is
        # handled after the native effect and is not an auction replacement.
        if all(c.value.get("kind") == "moderation_contribution" for c in live):
            return
        raise ProtectedClaim(key)
    if any(c not in candidates for c in live):
        raise ProtectedClaim(key)
    if not candidates and not isinstance(agreement, Mapping):
        return  # legacy shop effect: provenance is checked at execution
    if not isinstance(agreement, Mapping) or (
            agreement.get("moderation_contributions")
            != moderation_contribution_terms(candidates)):
        raise ReplaceStale(REASON_HOLDER_CHANGED)
    from services import shop_auction
    if str(agreement.get("kind") or "") == "moderation_reverse":
        # The frozen agreement is authoritative for the effect price as well:
        # use the same tier/base/factor/holder/admin the quote and payment
        # validated, not a separately re-read order field.
        tier = agreement.get("tier_price_xtr")
        if tier is None:
            tier = agreement.get("base_price_xtr")
        expected = shop_auction.required_price(
            tier_price_xtr=tier,
            active_bid_xtr=sum(c.bid_xtr for c in candidates),
            factor_millis=int(agreement.get("factor_millis") or 0),
            admin=bool(agreement.get("admin")),
            holder_is_buyer=bool(agreement.get("holder_is_buyer")))
        frozen_quoted = agreement.get("quoted_price_xtr")
        if frozen_quoted is None or expected != int(frozen_quoted):
            raise ReplaceStale(REASON_BID_PRICE_STALE)
        if int(frozen_quoted) != int(quote.actual_price_xtr):
            raise ReplaceStale(REASON_BID_PRICE_STALE)
        return
    admin = str(getattr(quote.authorization_source, "value", "")) == "admin_bypass"
    expected = shop_auction.required_price(
        tier_price_xtr=shop_auction.frozen_tier_price(terms),
        active_bid_xtr=sum(c.bid_xtr for c in candidates),
        factor_millis=shop_auction.frozen_factor(terms), admin=admin,
        holder_is_buyer=all(c.holder_user_id == order.buyer_user_id for c in candidates))
    if expected != quote.actual_price_xtr:
        raise ReplaceStale(REASON_BID_PRICE_STALE)


