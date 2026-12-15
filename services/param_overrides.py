"""SHOP-UNIVERSAL-PARAMS-01 — temporary parameter/module overrides.

Temporary parameter changes are a *scoped override layer* inside the existing
per-chat configuration document (``chat_params.overrides``), never a rewrite
of the administrator's permanent value.  The layer is owned by this module
and read by the canonical ``chat_params`` resolvers:

    canonical value = active temporary holder
                      -> permanent chat override
                      -> global setting / factory default

Each holder carries its own durable provenance: the originating managed
directive id, parameter key/domain, value, start/expiry timestamps and
revision.  Consequences:

* expiry/restore is a read-time fact even if the process was down or no
  maintenance pass ran;
* several overlapping temporary obligations on the same setting have a
  deterministic precedence (newest holder wins); cancelling/expiring one
  reveals the remaining live holder or the base value;
* an administrator's explicit change to the base setting supersedes only the
  affected holder(s), so a later expiry never reverts the administrator's
  value;
* cancel/expiry/failure removes the holder idempotently; a stale holder left
  by a crash is swept by the existing directive scheduler reconciliation.

This module does not create a scheduler, a second setting catalog or a
second database store.  It only composes/reads the existing chat_params JSON
document through the canonical writer.
"""
from __future__ import annotations

import copy
import json
import logging
import math
import time
from datetime import datetime, timezone
from typing import Any, Mapping

logger = logging.getLogger(__name__)

#: Reserved key inside the existing ``chat_params.overrides`` document.
OVERLAY_KEY = "shop.parameter_overrides"
DOCUMENT_VERSION = 1
STATUS_ACTIVE = "active"

DOMAIN_OVERRIDE = "override"
DOMAIN_GATE = "gate"
DOMAINS = frozenset({DOMAIN_OVERRIDE, DOMAIN_GATE})

SOURCE_DIRECTIVE = "managed_directive_parameter"

#: Sentinel returned by the pure resolver when no temporary holder applies.
MISSING = object()


class ParamOverrideError(Exception):
    """Typed validation/store failure (machine code, never user prose)."""

    def __init__(self, reason: str, status: str = "error") -> None:
        super().__init__(str(reason))
        self.reason = str(reason or "parameter_override_error")
        self.status = str(status or "error")


class ParamStoreUnavailable(RuntimeError):
    """The canonical chat_params store cannot be read/written."""


# ── pure document helpers ────────────────────────────────────────────────────


def _now(now: float | int | None = None) -> float:
    if now is not None:
        try:
            value = float(now)
        except (TypeError, ValueError):
            value = time.time()
        return value if math.isfinite(value) else time.time()
    return time.time()


def _as_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_document(raw: Any) -> Mapping | None:
    if isinstance(raw, Mapping):
        return raw
    if isinstance(raw, (str, bytes, bytearray)):
        try:
            parsed = json.loads(raw.decode("utf-8")
                                if isinstance(raw, (bytes, bytearray))
                                else raw)
        except Exception:
            return None
        return parsed if isinstance(parsed, Mapping) else None
    return None


def _finite_ts(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return number


def _holder_list(raw_doc: Any) -> list[dict]:
    doc = _as_document(raw_doc)
    if doc is None:
        return []
    if str(doc.get("status") or STATUS_ACTIVE) != STATUS_ACTIVE:
        return []
    raw_holders = doc.get("holders")
    if not isinstance(raw_holders, (list, tuple)):
        return []
    out: list[dict] = []
    for item in raw_holders:
        if not isinstance(item, Mapping):
            continue
        domain = str(item.get("domain") or DOMAIN_OVERRIDE)
        key = str(item.get("key") or "").strip()
        if domain not in DOMAINS or not key:
            continue
        # Compact read view (no deep copy of the value on the hot read path).
        holder = {
            "holder_id": str(item.get("holder_id") or ""),
            "directive_id": str(item.get("directive_id") or ""),
            "domain": domain,
            "key": key,
            "value": item.get("value"),
            "starts_at": item.get("starts_at"),
            "expires_at": item.get("expires_at"),
            "created_at": item.get("created_at"),
            "revision": item.get("revision"),
            "owner_user_id": item.get("owner_user_id"),
            "module_id": str(item.get("module_id") or ""),
            "source": str(item.get("source") or ""),
            "order_id": str(item.get("order_id") or ""),
        }
        condition = item.get("condition")
        if isinstance(condition, Mapping):
            holder["condition"] = copy.deepcopy(dict(condition))
        if "value" not in item:
            holder.pop("value", None)
        out.append(holder)
    return out


def _holder_valid(holder: Mapping, *, now: float) -> bool:
    expires = _finite_ts(holder.get("expires_at"))
    condition = holder.get("condition")
    if expires is not None:
        if now >= expires:
            return False
    elif not isinstance(condition, Mapping):
        # No finite term and no completion condition: not a valid holder.
        return False
    start = _finite_ts(holder.get("starts_at"))
    if start is not None and now < start:
        return False
    return "value" in holder


def _holder_priority(holder: Mapping) -> tuple:
    # Newest activation wins; deterministic tie-breaks keep concurrent
    # same-second creations reproducible without a hidden global counter.
    return (
        _finite_ts(holder.get("starts_at")) or 0.0,
        _finite_ts(holder.get("created_at")) or 0.0,
        _as_int(holder.get("revision")) or 1,
        str(holder.get("holder_id") or holder.get("directive_id") or ""),
    )


def holders_for(root: Any, key: str, *,
                domain: str = DOMAIN_OVERRIDE) -> list[dict]:
    """Raw stored holders for one ``(domain, key)`` target (all states)."""
    if not isinstance(root, Mapping):
        return []
    overrides = root.get("overrides")
    if not isinstance(overrides, Mapping):
        return []
    raw_doc = overrides.get(OVERLAY_KEY)
    if not raw_doc:
        return []
    target_key = str(key or "").strip()
    target_domain = str(domain or DOMAIN_OVERRIDE)
    return [
        holder for holder in _holder_list(raw_doc)
        if holder.get("domain") == target_domain
        and holder.get("key") == target_key
    ]


def holder_valid_at(holder: Mapping, at: float | int | None) -> bool:
    """Whether ``holder`` is structurally active at instant ``at``."""
    if not isinstance(holder, Mapping):
        return False
    return _holder_valid(holder, now=_now(at))


def active_holder(root: Any, key: str, *, domain: str = DOMAIN_OVERRIDE,
                  now: float | int | None = None) -> dict | None:
    """Return the effective temporary holder for ``(domain, key)`` or None.

    Pure/synchronous by design: every canonical resolver can consult it on
    the hot path without an extra I/O call.  Invalid/expired/unstarted
    holders are ignored, so restore after expiry is true even before cleanup.
    """
    if not isinstance(root, Mapping):
        return None
    overrides = root.get("overrides")
    if not isinstance(overrides, Mapping):
        return None
    raw_doc = overrides.get(OVERLAY_KEY)
    if not raw_doc:
        return None
    moment = _now(now)
    target_key = str(key or "").strip()
    target_domain = str(domain or DOMAIN_OVERRIDE)
    matches: list[dict] = []
    for holder in _holder_list(raw_doc):
        if holder.get("domain") != target_domain \
                or holder.get("key") != target_key:
            continue
        if not _holder_valid(holder, now=moment):
            continue
        matches.append(holder)
    if not matches:
        return None
    return max(matches, key=_holder_priority)


def active_value(root: Any, key: str, *, domain: str = DOMAIN_OVERRIDE,
                 now: float | int | None = None) -> Any:
    holder = active_holder(root, key, domain=domain, now=now)
    return MISSING if holder is None else holder.get("value")


def holder_by_id(root: Any, holder_id: str) -> dict | None:
    """Return a stored holder matching its directive/holder id (any state)."""
    if not isinstance(root, Mapping):
        return None
    overrides = root.get("overrides")
    if not isinstance(overrides, Mapping):
        return None
    target = str(holder_id or "")
    if not target:
        return None
    for holder in _holder_list(overrides.get(OVERLAY_KEY)):
        if str(holder.get("holder_id") or "") == target \
                or str(holder.get("directive_id") or "") == target:
            return holder
    return None


def compose_document(holders: list[dict]) -> dict | None:
    clean = [copy.deepcopy(dict(h)) for h in holders
             if isinstance(h, Mapping) and str(h.get("key") or "").strip()
             and str(h.get("domain") or DOMAIN_OVERRIDE) in DOMAINS
             and "value" in h]
    if not clean:
        return None
    return {
        "v": DOCUMENT_VERSION,
        "status": STATUS_ACTIVE,
        "holders": clean,
    }


def _overlay_from_root(root: Any) -> tuple[dict, list[dict], dict | None]:
    root_map = dict(root) if isinstance(root, Mapping) else {}
    overrides = dict(root_map.get("overrides") or {})
    doc = _as_document(overrides.get(OVERLAY_KEY))
    holders = _holder_list(doc)
    return root_map, holders, doc


def _prune_holders(holders: list[dict], *, now: float) -> list[dict]:
    kept: list[dict] = []
    for holder in holders:
        expires = _finite_ts(holder.get("expires_at"))
        if expires is not None and now >= expires:
            continue
        kept.append(holder)
    return kept


def build_holder(*, holder_id: str, directive_id: str, key: str,
                 value: Any, domain: str = DOMAIN_OVERRIDE,
                 starts_at: Any = None, expires_at: Any = None,
                 created_at: Any = None, revision: Any = 1,
                 owner_user_id: Any = None, module_id: str = "",
                 source: str = SOURCE_DIRECTIVE,
                 order_id: str = "", condition: Mapping | None = None) -> dict:
    expiry = _finite_ts(expires_at)
    clean_condition = None
    if condition is not None:
        if not isinstance(condition, Mapping):
            raise ParamOverrideError("invalid_condition")
        clean_condition = copy.deepcopy(dict(condition))
    if expiry is None and clean_condition is None:
        raise ParamOverrideError("invalid_expiry")
    domain_value = str(domain or DOMAIN_OVERRIDE)
    if domain_value not in DOMAINS:
        raise ParamOverrideError("invalid_domain")
    key_value = str(key or "").strip()
    if not key_value:
        raise ParamOverrideError("missing_key")
    start = _finite_ts(starts_at)
    created = _finite_ts(created_at)
    holder = {
        "holder_id": str(holder_id or directive_id or ""),
        "directive_id": str(directive_id or holder_id or ""),
        "domain": domain_value,
        "key": key_value,
        "value": copy.deepcopy(value),
        "starts_at": start if start is not None else 0,
        "expires_at": expiry,
        "created_at": created if created is not None else time.time(),
        "revision": max(1, _as_int(revision) or 1),
        "owner_user_id": _as_int(owner_user_id),
        "module_id": str(module_id or ""),
        "source": str(source or SOURCE_DIRECTIVE),
        "order_id": str(order_id or ""),
    }
    if clean_condition is not None:
        holder["condition"] = clean_condition
    return holder


# ── admin-change supersession (used by the single chat_params writer) ───────


def strip_superseded_from_overrides(old_overrides: Mapping | None,
                                    new_overrides: Mapping | None,
                                    explicit_keys=None
                                    ) -> dict:
    """Drop temporary holders whose base override was changed by an admin.

    ``old_overrides``/``new_overrides`` are the base ``overrides`` documents
    before/after a canonical patch.  Any changed key (other than the reserved
    overlay key) removes matching override-domain holders so the admin value
    takes effect immediately and is not hidden/reverted by the old task.
    ``explicit_keys`` carries keys an authenticated admin explicitly wrote
    even when the resulting value equals the old base value: re-asserting the
    base value supersedes the active temporary holder as well.
    """
    old_base = dict(old_overrides or {}) if isinstance(old_overrides, Mapping) \
        else {}
    new_base = dict(new_overrides or {}) if isinstance(new_overrides, Mapping) \
        else {}
    changed = {
        str(key) for key in (set(old_base) | set(new_base))
        if str(key) != OVERLAY_KEY and old_base.get(key) != new_base.get(key)
    }
    for key in (explicit_keys or ()):
        text = str(key or "").strip()
        if text and text != OVERLAY_KEY:
            changed.add(text)
    if not changed:
        return new_base
    doc = _as_document(new_base.get(OVERLAY_KEY))
    if doc is None:
        return new_base
    holders = _holder_list(doc)
    if not holders:
        new_base.pop(OVERLAY_KEY, None)
        return new_base
    kept = [
        holder for holder in holders
        if not (holder.get("domain") == DOMAIN_OVERRIDE
                and holder.get("key") in changed)
    ]
    composed = compose_document(kept)
    if composed is None:
        new_base.pop(OVERLAY_KEY, None)
    else:
        new_base[OVERLAY_KEY] = composed
    return new_base


def strip_superseded_gates(old_gates: Mapping | None,
                           new_gates: Mapping | None,
                           overrides: Mapping | None,
                           explicit_keys=None) -> None:
    """Drop gate-domain temporary holders whose chat gate was changed."""
    old = dict(old_gates or {}) if isinstance(old_gates, Mapping) else {}
    new = dict(new_gates or {}) if isinstance(new_gates, Mapping) else {}
    changed = {str(key) for key in (set(old) | set(new))
               if old.get(key) != new.get(key)}
    for key in (explicit_keys or ()):
        text = str(key or "").strip()
        if text:
            changed.add(text)
    if not changed or not isinstance(overrides, Mapping):
        return
    doc = _as_document(overrides.get(OVERLAY_KEY))
    if doc is None:
        return
    holders = _holder_list(doc)
    kept = [
        holder for holder in holders
        if not (holder.get("domain") == DOMAIN_GATE
                and holder.get("key") in changed)
    ]
    composed = compose_document(kept)
    # The caller passes the actual mutable overrides dict; mutate in place.
    if isinstance(overrides, dict):
        if composed is None:
            overrides.pop(OVERLAY_KEY, None)
        else:
            overrides[OVERLAY_KEY] = composed


# ── temporal argument parsing (model gives structured data only) ────────────


def _parse_time_value(value: Any, *, field: str) -> int:
    if isinstance(value, bool):
        raise ParamOverrideError(f"invalid_{field}")
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ParamOverrideError(f"invalid_{field}")
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ParamOverrideError(f"invalid_{field}")
        try:
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return int(dt.timestamp())
        except Exception:
            raise ParamOverrideError(f"invalid_{field}")
    raise ParamOverrideError(f"invalid_{field}")


def temporal_requested(arguments: Mapping | None) -> bool:
    if not isinstance(arguments, Mapping):
        return False
    for key in ("starts_at", "expires_at", "duration_seconds",
                "obligation_id"):
        value = arguments.get(key)
        if value is not None and value != "":
            return True
    return False


def condition_requested(arguments: Mapping | None) -> bool:
    if not isinstance(arguments, Mapping):
        return False
    raw = arguments.get("ends_when")
    return raw is not None and raw != ""


#: Closed structural vocabulary for a completion condition (same formal
#: event-trigger fields the existing semantic event path already validates).
_CONDITION_KEYS = frozenset({
    "event", "participant", "user_id", "semantic", "text_contains",
    "reply_to_bot", "has_media", "media_kind",
})


def normalize_condition(raw: Any) -> dict:
    """Validate/normalize a model-supplied completion condition (no prose)."""
    if not isinstance(raw, Mapping):
        raise ParamOverrideError("invalid_condition")
    if not raw:
        raise ParamOverrideError("invalid_condition")
    unknown = sorted(str(key) for key in raw if key not in _CONDITION_KEYS)
    if unknown:
        raise ParamOverrideError("invalid_condition")
    clean: dict[str, Any] = {}
    event = raw.get("event")
    if event in (None, ""):
        event = "message"
    if not isinstance(event, str) or not event.strip():
        raise ParamOverrideError("invalid_condition")
    clean["event"] = event.strip()[:64]
    for key, limit in (("semantic", 500), ("text_contains", 200)):
        value = raw.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise ParamOverrideError("invalid_condition")
        clean[key] = value.strip()[:limit]
    for key in ("reply_to_bot", "has_media"):
        value = raw.get(key)
        if value is None:
            continue
        if not isinstance(value, bool):
            raise ParamOverrideError("invalid_condition")
        clean[key] = bool(value)
    media_kind = raw.get("media_kind")
    if media_kind is not None:
        if not isinstance(media_kind, str) or not media_kind.strip():
            raise ParamOverrideError("invalid_condition")
        clean["media_kind"] = media_kind.strip()[:32]
    user_id = raw.get("user_id")
    if user_id is not None:
        parsed = _as_int(user_id)
        if parsed is None or parsed <= 0:
            raise ParamOverrideError("invalid_condition")
        clean["user_id"] = parsed
    participant = raw.get("participant")
    if participant is not None:
        if not isinstance(participant, str) or not participant.strip():
            raise ParamOverrideError("invalid_condition")
        clean["participant"] = participant.strip()[:128]
    return clean


_LOCAL_END_KEYS = frozenset({
    "weekday", "day_offset", "date", "hour", "minute", "boundary",
})
_WEEKDAY_NAMES = frozenset({
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
    "sunday",
})


def local_end_requested(arguments: Mapping | None) -> bool:
    if not isinstance(arguments, Mapping):
        return False
    raw = arguments.get("ends_at_local")
    return raw is not None and raw != ""


def normalize_local_end_spec(raw: Any) -> dict:
    """Validate the structured local calendar end (no model date arithmetic).

    One semantic selector (weekday/date/day_offset) identifies the local
    calendar day; either an explicit local time or ``boundary=end_of_day``
    identifies the boundary. Exact UTC conversion is done by chat_clock in
    the chat's timezone.
    """
    if not isinstance(raw, Mapping) or not raw:
        raise ParamOverrideError("invalid_schedule")
    unknown = sorted(str(key) for key in raw if key not in _LOCAL_END_KEYS)
    if unknown:
        raise ParamOverrideError("invalid_schedule")
    selectors = [key for key in ("weekday", "date", "day_offset")
                 if raw.get(key) not in (None, "")]
    if len(selectors) != 1:
        raise ParamOverrideError("invalid_schedule")
    clean: dict[str, Any] = {}
    if raw.get("weekday") not in (None, ""):
        if not isinstance(raw.get("weekday"), str):
            raise ParamOverrideError("invalid_schedule")
        weekday = raw["weekday"].strip().lower()
        if weekday not in _WEEKDAY_NAMES:
            raise ParamOverrideError("invalid_schedule")
        clean["weekday"] = weekday
    if raw.get("date") not in (None, ""):
        if not isinstance(raw.get("date"), str):
            raise ParamOverrideError("invalid_schedule")
        try:
            import datetime as _dt
            parsed = _dt.date.fromisoformat(raw["date"].strip())
            clean["date"] = parsed.isoformat()
        except (ValueError, TypeError):
            raise ParamOverrideError("invalid_schedule")
    if raw.get("day_offset") not in (None, ""):
        value = raw.get("day_offset")
        if isinstance(value, bool):
            raise ParamOverrideError("invalid_schedule")
        parsed = _as_int(value)
        if parsed is None:
            raise ParamOverrideError("invalid_schedule")
        clean["day_offset"] = parsed
    boundary = raw.get("boundary")
    hour = raw.get("hour")
    minute = raw.get("minute")
    if boundary not in (None, ""):
        if not isinstance(boundary, str):
            raise ParamOverrideError("invalid_schedule")
        boundary_text = boundary.strip().lower()
        if boundary_text not in ("start", "end_of_day"):
            raise ParamOverrideError("invalid_schedule")
        if hour not in (None, "") or minute not in (None, ""):
            raise ParamOverrideError("invalid_schedule")
        clean["boundary"] = boundary_text
    for key, lo, hi in (("hour", 0, 23), ("minute", 0, 59)):
        value = raw.get(key)
        if value in (None, ""):
            continue
        if isinstance(value, bool):
            raise ParamOverrideError("invalid_schedule")
        parsed = _as_int(value)
        if parsed is None or not (lo <= parsed <= hi):
            raise ParamOverrideError("invalid_schedule")
        clean[key] = parsed
    if "hour" not in clean and "minute" not in clean and "boundary" not in clean:
        clean["boundary"] = "end_of_day"
    if "boundary" not in clean and "hour" not in clean:
        clean["hour"] = 0
    if "boundary" not in clean and "minute" not in clean:
        clean["minute"] = 0
    return clean


def resolve_temporal(arguments: Mapping, *, now: float | int | None = None,
                     allow_condition: bool = False
                     ) -> tuple[int, int | None] | None:
    """Return ``(start_ts, expires_ts)`` for a temporary request, else None.

    Permanent requests carry none of the temporal fields and return ``None``
    (the caller applies the ordinary permanent write; it is never converted
    into a temporary obligation).  With ``allow_condition`` a completion
    condition is a valid bound by itself, so ``expires_ts`` may be None.
    """
    if not temporal_requested(arguments) and not (
            allow_condition and condition_requested(arguments)):
        return None
    if not temporal_requested(arguments) and allow_condition \
            and condition_requested(arguments):
        moment = int(_now(now))
        start_raw = arguments.get("starts_at")
        start = (moment if start_raw in (None, "")
                 else _parse_time_value(start_raw, field="starts_at"))
        if start < moment:
            start = moment
        return int(start), None
    moment = int(_now(now))
    start_raw = arguments.get("starts_at")
    expires_raw = arguments.get("expires_at")
    duration_raw = arguments.get("duration_seconds")
    start = (moment if start_raw in (None, "")
             else _parse_time_value(start_raw, field="starts_at"))
    if start < moment:
        start = moment
    duration = None
    if duration_raw not in (None, ""):
        if isinstance(duration_raw, bool):
            raise ParamOverrideError("invalid_duration")
        if isinstance(duration_raw, float):
            if not duration_raw.is_integer():
                raise ParamOverrideError("invalid_duration")
            duration = int(duration_raw)
        elif isinstance(duration_raw, int):
            duration = duration_raw
        elif isinstance(duration_raw, str) and duration_raw.strip().isdigit():
            duration = int(duration_raw.strip())
        else:
            raise ParamOverrideError("invalid_duration")
        if duration <= 0:
            raise ParamOverrideError("invalid_duration")
    expires = None
    if expires_raw not in (None, ""):
        expires = _parse_time_value(expires_raw, field="expires_at")
        if expires <= moment:
            raise ParamOverrideError("expiry_in_past")
    if duration is not None:
        derived = int(start + duration)
        if expires is not None and int(expires) != derived:
            raise ParamOverrideError("conflicting_expiry")
        expires = derived
    if expires is None:
        if not allow_condition:
            raise ParamOverrideError("expiry_required")
        return int(start), None
    if int(expires) <= int(start) or int(expires) <= moment:
        raise ParamOverrideError("invalid_schedule")
    return int(start), int(expires)


# ── durable store over existing chat_params writer ─────────────────────────


class OverrideStore:
    """CAS writer for the reserved overlay key in ``chat_params.overrides``."""

    def __init__(self, pg=None):
        self._pg = pg

    def _resolved_pg(self):
        if self._pg is not None:
            return self._pg
        from services import chat_params
        cache = chat_params.get_chat_params_cache()
        return getattr(cache, "_pg", None)

    def _cache(self):
        from services import chat_params
        cache = chat_params.get_chat_params_cache()
        if cache is None:
            raise ParamStoreUnavailable("chat_params cache unavailable")
        return cache

    async def _read_full(self, chat_id: int) -> tuple[dict, str | None]:
        from services import chat_params
        cache = self._cache()
        fresh = getattr(cache, "get_chat_params_fresh", None)
        if callable(fresh):
            root, updated_at, available = await fresh(int(chat_id))
            if not available or not isinstance(root, Mapping):
                raise ParamStoreUnavailable(
                    "chat_params profile unavailable")
            return dict(root), updated_at
        root = await cache.get_chat_params(int(chat_id))
        if not isinstance(root, Mapping):
            raise ParamStoreUnavailable("chat_params root unavailable")
        return dict(root), None

    async def _write_overrides(self, chat_id: int, mutate) -> bool:
        from services import chat_params
        pg = self._resolved_pg()
        cache = self._cache()
        for _ in range(4):
            try:
                root, updated_at = await self._read_full(int(chat_id))
            except Exception:
                logger.warning("[param-overrides] read failed | chat=%s",
                               chat_id, exc_info=True)
                return False
            overrides = dict(root.get("overrides") or {})
            target = mutate(overrides)
            if target is _UNCHANGED:
                return True
            new_overrides = dict(overrides)
            if target is None:
                new_overrides.pop(OVERLAY_KEY, None)
            else:
                new_overrides[OVERLAY_KEY] = target
            try:
                kwargs = {}
                if pg is not None:
                    kwargs["pg"] = pg
                if updated_at is not None:
                    kwargs["expected_updated_at"] = updated_at
                removal = ({OVERLAY_KEY} if target is None else frozenset())
                if removal:
                    kwargs["removed"] = removal
                if pg is not None:
                    kwargs["ensure_profile"] = True
                    kwargs["dm"] = chat_params.is_dm_scope(int(chat_id))
                await chat_params.set_chat_params(
                    int(chat_id), {"overrides": new_overrides}, **kwargs)
                return True
            except chat_params.ChatParamsConflict as exc:
                if getattr(exc, "current_updated_at", "missing") is None \
                        and pg is not None:
                    try:
                        await chat_params.ensure_scope_profile(
                            int(chat_id),
                            dm=chat_params.is_dm_scope(int(chat_id)), pg=pg)
                    except Exception:
                        logger.warning(
                            "[param-overrides] profile ensure failed | "
                            "chat=%s", chat_id, exc_info=True)
                        return False
                # Re-read fresh state and retry the mutation.
                try:
                    invalidate = getattr(cache, "invalidate_chat", None)
                    if callable(invalidate):
                        await invalidate(int(chat_id))
                except Exception:
                    pass
                continue
            except Exception:
                logger.warning("[param-overrides] write failed | chat=%s",
                               chat_id, exc_info=True)
                return False
        return False

    async def apply_holder(self, chat_id: int, holder: Mapping) -> bool:
        now = _now()

        def mutate(overrides: dict):
            doc = _as_document(overrides.get(OVERLAY_KEY))
            existing = _holder_list(doc)
            holder_id = str(holder.get("holder_id")
                            or holder.get("directive_id") or "")
            prior = next((item for item in existing
                          if str(item.get("holder_id")
                                 or item.get("directive_id") or "")
                          == holder_id), None)
            kept = [
                item for item in existing
                if str(item.get("holder_id") or item.get("directive_id")
                       or "") != holder_id
            ]
            kept = _prune_holders(kept, now=now)
            new_holder = dict(holder)
            if prior is not None:
                # Extension/value update keeps the obligation's original
                # precedence instead of silently outbidding newer tasks.
                for field in ("starts_at", "created_at"):
                    if prior.get(field) is not None:
                        new_holder[field] = prior.get(field)
            kept.append(new_holder)
            return compose_document(kept)

        return await self._write_overrides(int(chat_id), mutate)

    async def clear_directive(self, chat_id: int, directive_id: str
                              ) -> bool:
        target = str(directive_id or "")
        if not target:
            return True

        def mutate(overrides: dict):
            doc = _as_document(overrides.get(OVERLAY_KEY))
            if doc is None:
                return _UNCHANGED
            existing = _holder_list(doc)
            kept = [
                item for item in existing
                if str(item.get("holder_id") or "") != target
                and str(item.get("directive_id") or "") != target
            ]
            if len(kept) == len(existing):
                return _UNCHANGED
            return compose_document(kept)

        return await self._write_overrides(int(chat_id), mutate)


_UNCHANGED = object()


async def store_for(pg=None) -> OverrideStore:
    return OverrideStore(pg)


async def apply_holder_for_chat(chat_id: int, holder: Mapping, *,
                                pg=None) -> bool:
    return await OverrideStore(pg).apply_holder(int(chat_id), holder)


async def clear_directive_for_chat(chat_id: int, directive_id: str, *,
                                   pg=None) -> bool:
    return await OverrideStore(pg).clear_directive(int(chat_id), directive_id)


async def _scope_allows_step(chat_id: int, step: Mapping) -> tuple[bool, str]:
    from services import module_registry as mr
    from services import param_catalog as pc
    from services import task_scope
    resolution = await task_scope.resolve(int(chat_id))
    if not resolution.available:
        return False, resolution.error or "scope_unavailable"
    domain = str(step.get("domain") or DOMAIN_OVERRIDE)
    key = str(step.get("key") or "").strip()
    scope = str(step.get("parameter_scope") or "chat").strip().lower()
    if domain == DOMAIN_GATE:
        module_id = str(step.get("module_id") or "").strip()
        spec = mr.MODULE_REGISTRY.get(module_id) if module_id else None
        if spec is None or str(spec.gate_feature or "") != key:
            for candidate in mr.MODULE_REGISTRY.values():
                if str(candidate.gate_feature or "") == key:
                    spec = candidate
                    break
        if spec is None:
            return False, "module_forbidden"
        decision = resolution.module_decision(spec, "write")
        return bool(decision.allowed), decision.reason_code
    if domain == DOMAIN_OVERRIDE:
        module_id = str(step.get("module_id") or "").strip()
        if module_id:
            mspec = mr.MODULE_REGISTRY.get(module_id)
            if mspec is not None:
                mdecision = resolution.module_decision(mspec, "write")
                if not mdecision.allowed:
                    return False, mdecision.reason_code
        spec = pc.get_by_pg_key(key)
        decision = resolution.param_decision(
            spec, "write", target_scope=scope)
        return bool(decision.allowed), decision.reason_code
    return False, "invalid_domain"


async def reconcile(db, *, now: float | int | None = None) -> dict:
    """Enforce fresh task scope and sweep stale holders on the existing tick.

    Called by the existing managed-directive scheduler tick (no new scheduler
    or worker):

    * a live temporary parameter directive whose parameter/module is no
      longer writable under the fresh task scope is cancelled (its holder is
      removed by the normal transition cleanup) — revocation stops continuing
      effects;
    * a terminal parameter directive that still has a future ``expires_at``
      and a leftover holder (e.g. a crash between the state transition and
      the holder cleanup) has its holder removed idempotently.  Expired
      holders are already ignored at read time.
    """
    from services import managed_directives as md

    moment = int(_now(now))
    checked = revoked = cleaned = 0
    try:
        live = await md.list_directives(
            db, states=tuple(md.LIVE_STATES), step_action="parameter",
            limit=None)
    except Exception:
        logger.warning("[param-overrides] live reconcile list failed",
                       exc_info=True)
        live = []
    for directive in live:
        checked += 1
        chat_id = directive.chat_id
        if chat_id is None:
            continue
        step = next((item for item in directive.steps or ()
                     if str(item.get("action") or "") == "parameter"), None)
        if step is None:
            continue
        expires = _as_int(directive.expires_at)
        if expires is not None and moment >= expires:
            continue
        allowed, reason = await _scope_allows_step(int(chat_id), step)
        if not allowed and directive.state in md.LIVE_STATES:
            try:
                result = await md.cancel_directive(
                    db, directive.directive_id,
                    expected_generation=directive.generation,
                    actor_source="scheduler",
                    reason=("task_scope_revoked:" + str(reason or "denied"))[:128],
                    now=moment)
                if result.ok:
                    revoked += 1
            except Exception:
                logger.warning("[param-overrides] scope revocation stop "
                               "failed | directive=%s",
                               directive.directive_id, exc_info=True)
    try:
        terminal = await md.list_directives(
            db, states=tuple(md.TERMINAL_STATES | {md.STATE_STOPPED}),
            step_action="parameter", not_expired_before=moment, limit=None)
    except Exception:
        logger.warning("[param-overrides] terminal reconcile list failed",
                       exc_info=True)
        terminal = []
    by_chat: dict[int, list[str]] = {}
    for directive in terminal:
        if directive.chat_id is None:
            continue
        by_chat.setdefault(int(directive.chat_id), []).append(
            directive.directive_id)
    for chat_id, ids in by_chat.items():
        for directive_id in ids:
            try:
                await clear_directive_for_chat(chat_id, directive_id)
                cleaned += 1
            except Exception:
                logger.warning("[param-overrides] stale holder cleanup failed "
                               "| chat=%s | directive=%s", chat_id,
                               directive_id, exc_info=True)
    return {"checked_live": checked, "revoked": revoked, "cleaned": cleaned}


__all__ = [
    "OVERLAY_KEY", "DOCUMENT_VERSION", "STATUS_ACTIVE",
    "DOMAIN_OVERRIDE", "DOMAIN_GATE", "DOMAINS", "SOURCE_DIRECTIVE",
    "MISSING", "ParamOverrideError", "ParamStoreUnavailable",
    "active_holder", "active_value", "holder_by_id",
    "compose_document", "build_holder",
    "strip_superseded_from_overrides", "strip_superseded_gates",
    "temporal_requested", "condition_requested", "normalize_condition",
    "local_end_requested", "normalize_local_end_spec", "resolve_temporal",
    "OverrideStore", "store_for", "apply_holder_for_chat",
    "clear_directive_for_chat", "reconcile",
]
