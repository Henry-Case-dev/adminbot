"""SHOP-AUCTION-01 — outbidding an active paid effect.

The module is a *library* over the SHOP-CONFLICT-MODEL-01 claim rows and the
existing payment/refund path.  It owns four things and nothing else:

* the server-side price formula (integer millis math, no float money);
* the declared auction settings (owner/admin editable, default ON);
* the swap plan (release the displaced claim, insert the new holder, record an
  exactly-once ``shop_replacements`` token);
* the replacement lifecycle helpers (queue the displaced refund only after the
  new effect is really applied, restore the old claim from its snapshot when
  the new order fails, reconcile an interrupted swap).

There is no second executor, scheduler, money path or claim registry.  Claim
rows are written by ``SQLiteShopStore`` on its ONE existing connection, so the
swap below joins the same ``BEGIN IMMEDIATE`` transaction as
``verify_successful_payment`` + ``mark_paid``.  See
``plans/features/epic-living-personality/design-auction-conflict-calendar.md``
§4 and ``plans/owner_inputs/2026-12-04-dynamic-shop-lifecycle-auction.md``
§13–§20.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field, replace as dataclass_replace
from typing import Any, Iterable, Mapping, Protocol, Sequence

from services import shop_claims
from services.shop_claims import Claim, ClaimMode, ClaimSpec, ClaimState

logger = logging.getLogger(__name__)

# --- declared settings (no hidden caps, owner-editable) --------------------
AUCTION_ENABLED_KEY = "shop.auction.enabled"
AUCTION_FACTOR_KEY = "shop.auction.factor_millis"
AUCTION_PRODUCTS_KEY = "shop.auction.products"
AUCTION_MODERATION_ACTIONS_KEY = "shop.auction.moderation_actions"

#: 2.0× — the owner-approved starting coefficient.
DEFAULT_FACTOR_MILLIS = 2000
MIN_FACTOR_MILLIS = 1001          # must be > 1.0, see design §4.1
DEFAULT_AUCTION_PRODUCTS: tuple[str, ...] = ("personality", "avatar")
#: Products whose exclusive effects may be outbid.  ``task`` is accepted as a
#: declared option because a task plan may own a genuinely exclusive effect;
#: it is not enabled by factory default (owner §15).
KNOWN_AUCTION_PRODUCTS: frozenset[str] = frozenset(
    {"personality", "avatar", "task"})

#: Replacement state machine (design §4.5).
STATE_SWAPPED = "swapped"
STATE_APPLIED = "applied"
STATE_RESTORED = "restored"
STATE_FAILED = "failed"

KIND_REPLACE = "replace"
KIND_ADMIN = "admin"

BID_SOURCE_STARS = "stars"
BID_SOURCE_ZERO = "zero"
BID_SOURCE_ADMIN = "admin"

#: A displacement older than this without a terminal state is reconciled from
#: the new order's durable status.  One maintenance tick, not a new scheduler.
REPLACEMENT_STALE_SECONDS = 120


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AuctionSettings:
    enabled: bool
    factor_millis: int
    products: tuple[str, ...]
    moderation_actions: tuple[str, ...] = ()

    def applies_to(self, product_key: Any) -> bool:
        return str(getattr(product_key, "value", product_key) or "") \
            in self.products

    def applies_to_action(self, action_key: Any) -> bool:
        return str(action_key or "") in self.moderation_actions

    def as_payload(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "factor_millis": int(self.factor_millis),
            "factor": round(self.factor_millis / 1000.0, 3),
            "products": list(self.products),
            "moderation_actions": list(self.moderation_actions),
            "known_products": sorted(KNOWN_AUCTION_PRODUCTS),
            "keys": {
                "enabled": AUCTION_ENABLED_KEY,
                "factor_millis": AUCTION_FACTOR_KEY,
                "products": AUCTION_PRODUCTS_KEY,
                "moderation_actions": AUCTION_MODERATION_ACTIONS_KEY,
            },
            "defaults": {
                "enabled": True,
                "factor_millis": DEFAULT_FACTOR_MILLIS,
                "products": list(DEFAULT_AUCTION_PRODUCTS),
                "moderation_actions": [],
            },
        }


def _read_bool(raw: Any, default: bool) -> bool:
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, int) and raw in (0, 1):
        return bool(raw)
    if isinstance(raw, str):
        value = raw.strip().lower()
        if value in {"1", "true", "on", "yes", "вкл", "да"}:
            return True
        if value in {"0", "false", "off", "no", "выкл", "нет"}:
            return False
    return default


def _read_factor(raw: Any) -> int:
    """Factor in millis; an invalid value falls back to the approved 2.0×.

    The fallback is a *safe* default (never below the tariff, never a silent
    undercharge); it is not a new cap and the owner value is preserved in the
    settings store.
    """
    value: int | None = None
    if isinstance(raw, bool):
        value = None
    elif isinstance(raw, int):
        value = int(raw)
    elif isinstance(raw, str) and raw.strip().isdigit():
        value = int(raw.strip())
    if value is None or value < MIN_FACTOR_MILLIS:
        if raw not in (None, "") and not isinstance(raw, bool):
            logger.warning("[shop-auction] invalid factor_millis=%r; using "
                           "factory %s", raw, DEFAULT_FACTOR_MILLIS)
        return DEFAULT_FACTOR_MILLIS
    return value


def _read_products(raw: Any) -> tuple[str, ...]:
    parsed: Any = raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return DEFAULT_AUCTION_PRODUCTS
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            parsed = [part for part in text.split(",") if part.strip()]
    if not isinstance(parsed, (list, tuple, set, frozenset)):
        return DEFAULT_AUCTION_PRODUCTS
    values = [str(item).strip() for item in parsed if str(item).strip()]
    known = tuple(dict.fromkeys(item for item in values
                                if item in KNOWN_AUCTION_PRODUCTS))
    return known or DEFAULT_AUCTION_PRODUCTS


def _read_actions(raw: Any) -> tuple[str, ...]:
    if raw is None or raw == "":
        return ()
    parsed: Any = raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return ()
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            parsed = [part for part in text.split(",") if part.strip()]
    if not isinstance(parsed, (list, tuple, set, frozenset)):
        return ()
    return tuple(dict.fromkeys(
        str(item).strip() for item in parsed if str(item).strip()))


def auction_settings(source: Any) -> AuctionSettings:
    """Read the declared keys from a settings source (catalog/cache/mapping)."""

    def _get(key: str, default: Any = None) -> Any:
        getter = getattr(source, "setting", None)
        if callable(getter):
            try:
                return getter(key, default)
            except Exception:      # noqa: BLE001 — unreadable = default
                return default
        getter = getattr(source, "get", None)
        if callable(getter):
            try:
                return getter(key, default)
            except Exception:      # noqa: BLE001 — unreadable = default
                return default
        return default

    return AuctionSettings(
        enabled=_read_bool(_get(AUCTION_ENABLED_KEY, None), True),
        factor_millis=_read_factor(_get(AUCTION_FACTOR_KEY, None)),
        products=_read_products(_get(AUCTION_PRODUCTS_KEY, None)),
        moderation_actions=_read_actions(
            _get(AUCTION_MODERATION_ACTIONS_KEY, None)),
    )


def factor_millis_for(source: Any) -> int:
    return auction_settings(source).factor_millis


# ---------------------------------------------------------------------------
# Price
# ---------------------------------------------------------------------------


def ceil_millis(amount: int, factor_millis: int) -> int:
    """``ceil(amount * factor_millis / 1000)`` in pure integer math."""
    value = int(amount) * int(factor_millis)
    if value <= 0:
        return 0
    return -(-value // 1000)


def required_price(*, tier_price_xtr: int | None, active_bid_xtr: int,
                   factor_millis: int = DEFAULT_FACTOR_MILLIS,
                   holder_is_buyer: bool = False,
                   admin: bool = False) -> int:
    """Server-computed replacement price (design §4.1, owner §17).

    * admin/owner seizure → 0 (explicitly not revenue);
    * same buyer (self replacement) → tariff;
    * active bid 0 → tariff (0 means the whole effect is free);
    * otherwise → ``max(tariff, ceil(bid × factor / 1000))``.

    No cap, no minimum invented in Stars: a zero tariff with a zero bid stays
    free (owner §17).
    """
    if admin:
        return 0
    tier = max(0, int(tier_price_xtr or 0))
    bid = max(0, int(active_bid_xtr or 0))
    if holder_is_buyer or bid == 0:
        return tier
    return max(tier, ceil_millis(bid, max(MIN_FACTOR_MILLIS,
                                          int(factor_millis))))


def required_price_millis(*, tier_price_xtr: int | None, active_bid_xtr: int,
                          factor_millis: int, holder_is_buyer: bool = False,
                          admin: bool = False) -> int:
    """Compatibility wrapper; the formula is millis-based already."""
    return required_price(
        tier_price_xtr=tier_price_xtr, active_bid_xtr=active_bid_xtr,
        factor_millis=factor_millis, holder_is_buyer=holder_is_buyer,
        admin=admin)


# ---------------------------------------------------------------------------
# Replacement rows
# ---------------------------------------------------------------------------


def _row_get(row: Any, key: str, default: Any = None) -> Any:
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool) or value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def replacement_id_for(new_order_id: str, resource_key: str) -> str:
    """Deterministic id: a retried swap targets the same exactly-once row."""
    import hashlib
    raw = f"{new_order_id}\x1f{resource_key}".encode("utf-8")
    return "sr:" + hashlib.sha256(raw).hexdigest()[:24]


@dataclass(frozen=True)
class Replacement:
    replacement_id: str
    resource_key: str
    kind: str
    new_order_id: str
    new_user_id: int
    new_bid_xtr: int
    replaced_order_id: str
    replaced_user_id: int
    replaced_bid_xtr: int
    replaced_revision: int
    factor_millis: int = 0
    refund_required: bool = False
    refund_queued: bool = False
    state: str = STATE_SWAPPED
    snapshot: Mapping[str, Any] = field(default_factory=dict)
    reason: str = ""
    created_at: int = 0
    updated_at: int = 0

    @property
    def snapshot_json(self) -> str:
        return json.dumps(dict(self.snapshot or {}), ensure_ascii=False,
                          sort_keys=True, separators=(",", ":"))

    def to_row(self) -> tuple[Any, ...]:
        return (
            self.replacement_id, self.resource_key, self.kind,
            self.new_order_id, int(self.new_user_id), int(self.new_bid_xtr),
            self.replaced_order_id, int(self.replaced_user_id),
            int(self.replaced_bid_xtr), int(self.replaced_revision),
            int(self.factor_millis), 1 if self.refund_required else 0,
            1 if self.refund_queued else 0, self.state, self.snapshot_json,
            str(self.reason or ""), int(self.created_at), int(self.updated_at),
        )

    @classmethod
    def from_row(cls, row: Any) -> "Replacement":
        raw = _row_get(row, "snapshot_json", "{}") or "{}"
        try:
            snapshot = json.loads(raw)
        except (TypeError, ValueError):
            snapshot = {}
        return cls(
            replacement_id=str(_row_get(row, "replacement_id", "")),
            resource_key=str(_row_get(row, "resource_key", "")),
            kind=str(_row_get(row, "kind", KIND_REPLACE)),
            new_order_id=str(_row_get(row, "new_order_id", "")),
            new_user_id=_as_int(_row_get(row, "new_user_id", 0)),
            new_bid_xtr=_as_int(_row_get(row, "new_bid_xtr", 0)),
            replaced_order_id=str(_row_get(row, "replaced_order_id", "")),
            replaced_user_id=_as_int(_row_get(row, "replaced_user_id", 0)),
            replaced_bid_xtr=_as_int(_row_get(row, "replaced_bid_xtr", 0)),
            replaced_revision=_as_int(_row_get(row, "replaced_revision", 1)),
            factor_millis=_as_int(_row_get(row, "factor_millis", 0)),
            refund_required=bool(_row_get(row, "refund_required", 0)),
            refund_queued=bool(_row_get(row, "refund_queued", 0)),
            state=str(_row_get(row, "state", STATE_SWAPPED)),
            snapshot=snapshot if isinstance(snapshot, Mapping) else {},
            reason=str(_row_get(row, "reason", "") or ""),
            created_at=_as_int(_row_get(row, "created_at", 0)),
            updated_at=_as_int(_row_get(row, "updated_at", 0)),
        )

    def as_payload(self) -> dict[str, Any]:
        return {
            "replacement_id": self.replacement_id,
            "resource_key": self.resource_key,
            "kind": self.kind,
            "new_order_id": self.new_order_id,
            "new_user_id": int(self.new_user_id),
            "new_bid_xtr": int(self.new_bid_xtr),
            "replaced_order_id": self.replaced_order_id,
            "replaced_user_id": int(self.replaced_user_id),
            "replaced_bid_xtr": int(self.replaced_bid_xtr),
            "replaced_revision": int(self.replaced_revision),
            "factor_millis": int(self.factor_millis),
            "refund_required": bool(self.refund_required),
            "refund_queued": bool(self.refund_queued),
            "state": self.state,
            "admin_seizure": self.kind == KIND_ADMIN,
            "reason": self.reason,
            "created_at": int(self.created_at),
            "updated_at": int(self.updated_at),
        }


class ReplacementStore(Protocol):
    def insert_replacement(self, replacement: Replacement) -> Replacement: ...
    def replacement_for_new(self, new_order_id: str, *,
                            resource_key: str | None = None
                            ) -> Replacement | None: ...
    def replacements_for_new(self, new_order_id: str) -> tuple[Replacement, ...]: ...
    def replacements_for_replaced(self, replaced_order_id: str
                                  ) -> tuple[Replacement, ...]: ...
    def replacements_by_state(self, state: str, *, limit: int = 50
                              ) -> tuple[Replacement, ...]: ...
    def transition_replacement(self, replacement_id: str, *,
                               expected_state: str, new_state: str,
                               refund_queued: bool | None = None,
                               reason: str | None = None,
                               now: int | None = None) -> Replacement: ...


# ---------------------------------------------------------------------------
# Claim snapshots / restore
# ---------------------------------------------------------------------------


def claim_snapshot(claim: Claim) -> dict[str, Any]:
    """Exactly what "safely restore the previous service" needs (design §2)."""
    return {
        "resource_key": claim.resource_key,
        "holder_order_id": claim.holder_order_id,
        "holder_user_id": int(claim.holder_user_id),
        "mode": claim.mode.value,
        "protected": bool(claim.protected),
        "holder_ref": str(claim.holder_ref or ""),
        "value": dict(claim.value or {}),
        "bid_xtr": int(claim.bid_xtr),
        "bid_source": str(claim.bid_source or BID_SOURCE_STARS),
        "revision": int(claim.revision),
        "active_until": int(claim.active_until),
    }


def _snapshot_claim(snapshot: Mapping[str, Any], *, now: int) -> Claim:
    mode = str(snapshot.get("mode") or ClaimMode.EXCLUSIVE.value)
    value = snapshot.get("value")
    raw_until = _as_int(snapshot.get("active_until", now), now)
    # 0 is the explicit no-expiry obligation; a missing/expired legacy value
    # still revives as "live from now" as before.
    active_until = (int(shop_claims.CLAIM_NO_EXPIRY) if raw_until <= 0
                    else max(raw_until, int(now)))
    return Claim(
        resource_key=shop_claims.require_resource_key(
            snapshot.get("resource_key")),
        holder_order_id=str(snapshot.get("holder_order_id") or ""),
        holder_user_id=_as_int(snapshot.get("holder_user_id", 0)),
        mode=ClaimMode(mode),
        state=ClaimState.HELD,
        protected=bool(snapshot.get("protected", False)),
        holder_ref=str(snapshot.get("holder_ref") or ""),
        value=dict(value) if isinstance(value, Mapping) else {},
        bid_xtr=_as_int(snapshot.get("bid_xtr", 0)),
        bid_source=str(snapshot.get("bid_source") or BID_SOURCE_STARS),
        revision=1,
        active_until=int(active_until),
        release_reason="",
        created_at=now,
        updated_at=now,
    )


def restore_claim_from_snapshot(store: Any, replacement: Replacement, *,
                                now: int | None = None) -> str:
    """Revive the displaced claim row after the new order failed.

    The claim row is never deleted (append-only history), so restore is a CAS
    transition of the *same* row from ``released`` back to ``held`` with the
    snapshot fields.  Returns ``"restored"`` or raises ``ClaimConflict`` when
    the resource was taken by someone else; the caller then records
    ``failed``/attention and never refunds a service that is still running.
    """
    moment = int(now if now is not None else time.time())
    snapshot = dict(replacement.snapshot or {})
    old_order = replacement.replaced_order_id
    if not snapshot or not old_order:
        raise shop_claims.ClaimConflict(replacement.resource_key,
                                        reason="missing_snapshot")
    # Free the resource from the failed new holder first (CAS, not blind
    # delete) so the partial unique index can accept the revived row.
    try:
        claims_for_new = store.claims_for_order(replacement.new_order_id)
    except Exception:      # noqa: BLE001 — no proof of restore is a refusal
        raise shop_claims.ClaimStoreUnavailable("claim read failed")
    for claim in claims_for_new:
        if claim.resource_key != replacement.resource_key:
            continue
        if claim.state in (ClaimState.HELD, ClaimState.PENDING):
            store.transition_claim(
                claim.resource_key, claim.holder_order_id,
                expected_revision=claim.revision, expected_state=claim.state.value,
                new_state=ClaimState.RELEASED.value,
                release_reason="new_order_failed", now=moment)
    current = None
    for claim in store.claims_for_order(old_order):
        if claim.resource_key == replacement.resource_key:
            current = claim
            break
    desired = _snapshot_claim(snapshot, now=moment)
    if current is None:
        store.insert_claim(dataclass_replace(
            desired, state=ClaimState.HELD, revision=1,
            created_at=moment, updated_at=moment))
        return "restored"
    if current.state is ClaimState.HELD:
        # Already restored by a replay.
        return "restored"
    store.transition_claim(
        replacement.resource_key, old_order,
        expected_revision=current.revision,
        expected_state=current.state.value,
        new_state=ClaimState.HELD.value,
        active_until=int(desired.active_until),
        holder_ref=desired.holder_ref,
        bid_xtr=int(desired.bid_xtr),
        bid_source=desired.bid_source,
        clear_release_reason=True,
        now=moment)
    return "restored"


# ---------------------------------------------------------------------------
# Swap plan
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SwapStep:
    spec: ClaimSpec
    displaced: Claim | None
    new_claim: Claim
    replacement: Replacement | None = None


def _claim_active_until(spec: ClaimSpec, *, now: int,
                        duration_seconds: int | None,
                        indefinite: bool = False) -> int:
    if indefinite:
        # A sold indefinite obligation keeps its exclusive resource with no
        # end. ``0`` is the explicit no-expiry representation (shop_claims);
        # never fabricate a far-future date.
        return int(shop_claims.CLAIM_NO_EXPIRY)
    if int(spec.active_until) > now:
        return int(spec.active_until)
    duration = max(1, int(duration_seconds or 0))
    return now + duration


def live_claims_by_resource(live: Iterable[Claim]) -> dict[str, list[Claim]]:
    grouped: dict[str, list[Claim]] = {}
    for claim in live:
        grouped.setdefault(claim.resource_key, []).append(claim)
    return grouped


def build_swap_plan(specs: Sequence[ClaimSpec], live: Sequence[Claim],
                    *, order_id: str, user_id: int, price_xtr: int,
                    bid_source: str, duration_seconds: int | None,
                    replace_terms: Mapping[str, Any] | None,
                    factor_millis: int = 0,
                    refund_check: Any = None,
                    indefinite: bool = False,
                    now: int | None = None) -> tuple[SwapStep, ...]:
    """Plan the claim writes for one payment (design §4.3 step 2).

    ``replace_terms`` is the single frozen agreement accepted for this quote;
    any other live exclusive claim on a claimed resource means the guards were
    bypassed and the swap must abort (the caller raises before writing).

    A live *equal shared* rule is not displacement: the typed model classifies
    it ``COMPATIBLE`` (§13) and both obligations coexist. Only an exclusive
    claim (or a shared rule with a different value, which the quote already
    refuses) reaches the replacement branch, and only an exclusive spec may
    displace it.
    """
    moment = int(now if now is not None else time.time())
    grouped = live_claims_by_resource(live)
    steps: list[SwapStep] = []
    for spec in specs:
        claims = grouped.get(spec.resource_key) or []
        # Equal shared rules are independent holders of the same value; they
        # stay in place and this purchase adds its own row. Any other live
        # holder is a real conflict that must go through the frozen agreement.
        blocking = [c for c in claims
                    if shop_claims.classify(spec, c)
                    is not shop_claims.ConflictState.COMPATIBLE]
        displaced: Claim | None = None
        if blocking:
            if (spec.mode is not shop_claims.ClaimMode.EXCLUSIVE
                    or any(c.mode is not shop_claims.ClaimMode.EXCLUSIVE
                           for c in blocking)):
                # Shared rules are never displaced by money/authority; the
                # quote should already have refused this as not biddable.
                raise shop_claims.ClaimConflict(
                    spec.resource_key,
                    reason=shop_claims.REASON_NOT_BIDDABLE)
            agreed = (isinstance(replace_terms, Mapping)
                      and str(replace_terms.get("resource_key") or "")
                      == spec.resource_key)
            if not agreed:
                raise shop_claims.ClaimConflict(
                    spec.resource_key, reason=shop_claims.REASON_HOLDER_PRESENT)
            candidates = [c for c in blocking
                          if c.holder_order_id == str(
                              replace_terms.get("holder_order_id") or "")]
            if len(candidates) != 1:
                raise shop_claims.ReplaceStale(
                    shop_claims.REASON_HOLDER_CHANGED)
            displaced = candidates[0]
        active_until = _claim_active_until(
            spec, now=moment, duration_seconds=duration_seconds,
            indefinite=indefinite)
        new_claim = Claim(
            resource_key=spec.resource_key,
            holder_order_id=str(order_id),
            holder_user_id=int(user_id),
            mode=spec.mode,
            state=ClaimState.HELD,
            protected=bool(spec.protected),
            holder_ref="",
            value=dict(spec.value or {}),
            bid_xtr=int(price_xtr),
            bid_source=str(bid_source),
            revision=1,
            active_until=int(active_until),
            created_at=moment,
            updated_at=moment,
        )
        replacement: Replacement | None = None
        if displaced is not None:
            kind = (KIND_ADMIN if bid_source == BID_SOURCE_ADMIN
                    else KIND_REPLACE)
            refund_required = False
            if (displaced.bid_source == BID_SOURCE_STARS
                    and int(displaced.bid_xtr) > 0
                    and callable(refund_check)):
                try:
                    refund_required = bool(
                        refund_check(displaced.holder_order_id))
                except Exception:      # noqa: BLE001 — unknown payment = none
                    refund_required = False
            replacement = Replacement(
                replacement_id=replacement_id_for(order_id,
                                                  spec.resource_key),
                resource_key=spec.resource_key,
                kind=kind,
                new_order_id=str(order_id),
                new_user_id=int(user_id),
                new_bid_xtr=int(price_xtr),
                replaced_order_id=displaced.holder_order_id,
                replaced_user_id=int(displaced.holder_user_id),
                replaced_bid_xtr=int(displaced.bid_xtr),
                replaced_revision=int(displaced.revision),
                factor_millis=(0 if kind == KIND_ADMIN
                               or int(price_xtr) == 0
                               else int(factor_millis)),
                refund_required=bool(refund_required),
                refund_queued=False,
                state=STATE_SWAPPED,
                snapshot=claim_snapshot(displaced),
                reason=("admin_seizure" if kind == KIND_ADMIN
                        else "outbid"),
                created_at=moment,
                updated_at=moment,
            )
        steps.append(SwapStep(spec=spec, displaced=displaced,
                              new_claim=new_claim, replacement=replacement))
    return tuple(steps)


# ---------------------------------------------------------------------------
# Price verification for a frozen quote
# ---------------------------------------------------------------------------


def frozen_factor(terms: Mapping[str, Any] | None) -> int:
    replace = terms.get("replace") if isinstance(terms, Mapping) else None
    if not isinstance(replace, Mapping):
        return 0
    return _as_int(replace.get("factor_millis", 0))


def frozen_tier_price(terms: Mapping[str, Any] | None) -> int | None:
    replace = terms.get("replace") if isinstance(terms, Mapping) else None
    if not isinstance(replace, Mapping):
        return None
    raw = replace.get("tier_price_xtr")
    if raw is None:
        return None
    value = _as_int(raw, -1)
    return value if value >= 0 else None


def price_matches_terms(terms: Mapping[str, Any] | None, live: Claim, *,
                        buyer_user_id: int, admin: bool,
                        charged_xtr: int) -> tuple[bool, str]:
    """Recompute the server price for the *live* claim and compare it.

    Used inside the payment transaction (and by the pre-payment guard): a
    factor/settings change or a bid change between quote and payment is a
    typed refusal, never a silent upcharge or undercharge.
    """
    if not isinstance(terms, Mapping):
        return False, shop_claims.REASON_NOT_BIDDABLE
    replace_terms = terms.get("replace")
    if not isinstance(replace_terms, Mapping):
        return False, shop_claims.REASON_NOT_BIDDABLE
    tier = frozen_tier_price(terms)
    if tier is None:
        # Pre-auction quotes (A) have no tier snapshot; their price equality
        # was already checked against the tariff by the catalog.
        return True, ""
    expected = required_price(
        tier_price_xtr=tier, active_bid_xtr=int(live.bid_xtr),
        factor_millis=frozen_factor(terms), admin=admin,
        holder_is_buyer=int(live.holder_user_id) == int(buyer_user_id))
    if int(expected) != int(charged_xtr):
        return False, shop_claims.REASON_BID_PRICE_STALE
    return True, ""


# ---------------------------------------------------------------------------
# Displaced-effect supersede hook
# ---------------------------------------------------------------------------


async def mark_displaced_terminal(hook, replacement: Replacement) -> None:
    """Call the registered supersede hook; idempotence is the hook's job."""
    if hook is None:
        return
    value = hook(replacement)
    if hasattr(value, "__await__"):
        await value


# ---------------------------------------------------------------------------
# Reconciliation helpers (pure status mapping)
# ---------------------------------------------------------------------------


def replacement_outcome_for_new_order(status: Any) -> str:
    """Map a durable new-order status to the replacement branch decision.

    ``"applied"`` — the effect really happened (delivery recorded);
    ``"restore"`` — the new order is terminally failed/refunded/cancelled;
    ``"pending"`` — still owed by the effect/worker or unknown.
    """
    value = str(getattr(status, "value", status) or "")
    if value == "delivered":
        return STATE_APPLIED
    if value in ("failed", "refunded", "cancelled"):
        return STATE_RESTORED
    return "pending"


__all__ = [
    "AUCTION_ENABLED_KEY",
    "AUCTION_FACTOR_KEY",
    "AUCTION_PRODUCTS_KEY",
    "AuctionSettings",
    "BID_SOURCE_ADMIN",
    "BID_SOURCE_STARS",
    "BID_SOURCE_ZERO",
    "DEFAULT_AUCTION_PRODUCTS",
    "DEFAULT_FACTOR_MILLIS",
    "KIND_ADMIN",
    "KIND_REPLACE",
    "KNOWN_AUCTION_PRODUCTS",
    "MIN_FACTOR_MILLIS",
    "REPLACEMENT_STALE_SECONDS",
    "Replacement",
    "ReplacementStore",
    "STATE_APPLIED",
    "STATE_FAILED",
    "STATE_RESTORED",
    "STATE_SWAPPED",
    "SwapStep",
    "auction_settings",
    "build_swap_plan",
    "ceil_millis",
    "claim_snapshot",
    "factor_millis_for",
    "frozen_factor",
    "frozen_tier_price",
    "live_claims_by_resource",
    "mark_displaced_terminal",
    "price_matches_terms",
    "replacement_id_for",
    "replacement_outcome_for_new_order",
    "required_price",
    "required_price_millis",
    "restore_claim_from_snapshot",
]
