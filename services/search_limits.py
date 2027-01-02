"""WEB-SEARCH-QUALITY-01 S6 — search limit modes, validation and provenance.

Mode contract (documented and identical for backend/UI/tests):
  * stored modes are explicit ``auto`` / ``manual`` (cooldown also ``none``);
  * an explicit stored ``auto``/``manual`` always wins;
  * a legacy persisted numeric without any mode is derived read-only as
    ``legacy_manual`` (never mass-rewritten, saved value preserved);
  * nullable manual-only fields use canonical ``None`` = not configured; auto
    ignores the field, manual rejects ``None`` through validation and requires
    a real positive value.  There is no magic ``-1``/``0`` sentinel except the
    documented legacy cooldown ``0`` = disabled in manual semantics.
"""
from __future__ import annotations

import dataclasses
import os
from typing import Any

from config.settings import settings
from services import hot_config as hot
from services.search_hits import Deadline

# ── keys and mode enums ─────────────────────────────────────────────────────

RESPONSE_MODE_KEY = "limits.search_response_mode"
RESPONSE_LEGACY_KEY = "limits.search_max_symbols"
COOLDOWN_MODE_KEY = "limits.search_cooldown_mode"
COOLDOWN_LEGACY_KEY = "limits.search_cooldown_seconds"
CONTEXT_MODE_KEY = "limits.search_context_mode"
CONTEXT_LEGACY_KEY = "limits.search_context_messages"
STRATEGY_MODE_KEY = "limits.search_strategy_mode"
STRATEGY_PROVIDERS_KEY = "limits.search_strategy_provider_ids"
CANDIDATES_MODE_KEY = "limits.search_candidates_mode"
CANDIDATES_LIMIT_KEY = "limits.search_candidates_limit"
CAPACITY_MODE_KEY = "limits.search_capacity_mode"
CAPACITY_CHARS_KEY = "limits.search_capacity_chars"
DEADLINE_MODE_KEY = "limits.search_deadline_mode"
DEADLINE_SECONDS_KEY = "limits.search_deadline_seconds"
PROVIDER_TIMEOUT_KEY = "limits.search_provider_timeout_seconds"
TOOL_TIMEOUT_KEY = "limits.search_tool_timeout_seconds"

MODE_AUTO = "auto"
MODE_MANUAL = "manual"
MODE_NONE = "none"
MODE_LEGACY_MANUAL = "legacy_manual"

RESPONSE_MODES = (MODE_AUTO, MODE_MANUAL)
COOLDOWN_MODES = (MODE_AUTO, MODE_NONE, MODE_MANUAL)
CONTEXT_MODES = (MODE_AUTO, MODE_MANUAL)
STRATEGY_MODES = (MODE_AUTO, MODE_MANUAL)
CANDIDATES_MODES = (MODE_AUTO, MODE_MANUAL)
CAPACITY_MODES = (MODE_AUTO, MODE_MANUAL)
DEADLINE_MODES = (MODE_AUTO, MODE_MANUAL)

MODE_VALUES_BY_KEY: dict[str, tuple[str, ...]] = {
    RESPONSE_MODE_KEY: RESPONSE_MODES,
    COOLDOWN_MODE_KEY: COOLDOWN_MODES,
    CONTEXT_MODE_KEY: CONTEXT_MODES,
    STRATEGY_MODE_KEY: STRATEGY_MODES,
    CANDIDATES_MODE_KEY: CANDIDATES_MODES,
    CAPACITY_MODE_KEY: CAPACITY_MODES,
    DEADLINE_MODE_KEY: DEADLINE_MODES,
}

_MISSING = object()

_SETTINGS_BY_KEY = {
    RESPONSE_MODE_KEY: ("SEARCH_RESPONSE_MODE", "auto"),
    COOLDOWN_MODE_KEY: ("SEARCH_COOLDOWN_MODE", "none"),
    CONTEXT_MODE_KEY: ("SEARCH_CONTEXT_MODE", "auto"),
    STRATEGY_MODE_KEY: ("SEARCH_STRATEGY_MODE", "auto"),
    CANDIDATES_MODE_KEY: ("SEARCH_CANDIDATES_MODE", "auto"),
    CAPACITY_MODE_KEY: ("SEARCH_CAPACITY_MODE", "auto"),
    DEADLINE_MODE_KEY: ("SEARCH_DEADLINE_MODE", "auto"),
    RESPONSE_LEGACY_KEY: ("SEARCH_MAX_SYMBOLS", 4000),
    COOLDOWN_LEGACY_KEY: ("SEARCH_COOLDOWN_SECONDS", 300.0),
    CONTEXT_LEGACY_KEY: ("SEARCH_CONTEXT_MESSAGES", 6),
    CANDIDATES_LIMIT_KEY: ("SEARCH_CANDIDATES_LIMIT", None),
    CAPACITY_CHARS_KEY: ("SEARCH_CAPACITY_CHARS", None),
    DEADLINE_SECONDS_KEY: ("SEARCH_DEADLINE_SECONDS", None),
    PROVIDER_TIMEOUT_KEY: ("SEARCH_PROVIDER_TIMEOUT_SECONDS", None),
    TOOL_TIMEOUT_KEY: ("SEARCH_TOOL_TIMEOUT_SECONDS", None),
    STRATEGY_PROVIDERS_KEY: ("SEARCH_STRATEGY_PROVIDER_IDS", ""),
}


def _settings_default(pg_key: str) -> Any:
    entry = _SETTINGS_BY_KEY.get(pg_key)
    if entry is None:
        return None
    field, default = entry
    return getattr(settings, field, default)


def _env_present(field: str) -> bool:
    return bool(str(os.getenv(field, "") or "").strip())


@dataclasses.dataclass(frozen=True)
class EffectiveMode:
    key: str
    mode: str
    value: Any = None
    source: str = "factory"
    legacy_key: str = ""
    legacy_value: Any = None
    legacy_persisted: bool = False
    requested_mode: str = ""
    notes: tuple[str, ...] = ()

    @property
    def is_auto(self) -> bool:
        return self.mode == MODE_AUTO

    @property
    def is_manual(self) -> bool:
        return self.mode in (MODE_MANUAL, MODE_LEGACY_MANUAL)

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "mode": self.mode,
            "requested_mode": self.requested_mode or self.mode,
            "value": self.value,
            "source": self.source,
            "legacy_key": self.legacy_key,
            "legacy_value": self.legacy_value,
            "legacy_persisted": self.legacy_persisted,
            "notes": list(self.notes),
        }


async def _sourced(chat_id: int | None, key: str, default: Any
                   ) -> tuple[Any, str]:
    """Resolve one value with provenance chat/global/factory."""
    if chat_id is not None:
        try:
            from services import chat_params
            if chat_params.get_chat_params_cache() is not None:
                value, source = await chat_params.get_chat_param_sourced(
                    chat_id, key, default)
                if source == "chat":
                    return value, "chat"
                if source == "global":
                    return value, "global"
        except Exception:
            pass
    try:
        cache = hot.get_config_cache()
    except Exception:
        cache = None
    if cache is not None:
        try:
            stored = cache.get(key, _MISSING)
        except Exception:
            stored = _MISSING
        if stored is not _MISSING and stored is not None:
            return stored, "global"
    try:
        value = hot.get(key, _MISSING)
    except Exception:
        value = _MISSING
    if value is not _MISSING and value is not None:
        return value, "global"
    return default, "factory"


def _factory_source(key: str) -> str:
    entry = _SETTINGS_BY_KEY.get(key)
    if entry and _env_present(entry[0]):
        return "env"
    return "factory"


def _parse_provider_ids(raw: Any) -> tuple[str, ...]:
    if isinstance(raw, (list, tuple)):
        values = [str(v).strip() for v in raw]
    else:
        text = str(raw or "").replace("\n", ",")
        values = [part.strip() for part in text.split(",")]
    out: list[str] = []
    for value in values:
        if value and value not in out:
            out.append(value)
    return tuple(out)


async def _resolve_mode(
    chat_id: int | None,
    mode_key: str,
    allowed_modes: tuple[str, ...],
    legacy_key: str | None = None,
    *,
    legacy_value_parser=None,
) -> EffectiveMode:
    factory_mode = _settings_default(mode_key) or allowed_modes[0]
    mode_raw, mode_source = await _sourced(chat_id, mode_key, factory_mode)
    mode_text = str(mode_raw or "").strip().lower()
    notes: list[str] = []
    if mode_source == "factory" and legacy_key is not None:
        legacy_default = _settings_default(legacy_key)
        legacy_val, legacy_src = await _sourced(
            chat_id, legacy_key, legacy_default)
        if legacy_src in ("global", "chat"):
            parsed_legacy = (legacy_value_parser(legacy_val)
                             if legacy_value_parser else legacy_val)
            notes.append("legacy_numeric_saved_without_mode")
            return EffectiveMode(
                key=mode_key,
                mode=MODE_LEGACY_MANUAL,
                value=parsed_legacy,
                source=legacy_src,
                legacy_key=legacy_key,
                legacy_value=parsed_legacy,
                legacy_persisted=True,
                requested_mode=factory_mode,
                notes=tuple(notes),
            )
    if mode_text not in allowed_modes:
        if mode_text:
            notes.append("invalid_mode_fallback_factory")
        mode_text = str(factory_mode).strip().lower()
        if mode_text not in allowed_modes:
            mode_text = allowed_modes[0]
        mode_source = _factory_source(mode_key)
    elif mode_source == "factory":
        mode_source = _factory_source(mode_key)
    legacy_resolution: Any = None
    if legacy_key is not None:
        legacy_default = _settings_default(legacy_key)
        legacy_val, legacy_src = await _sourced(
            chat_id, legacy_key, legacy_default)
        legacy_resolution = (legacy_value_parser(legacy_val)
                             if legacy_value_parser else legacy_val)
    value = None
    if mode_text == MODE_MANUAL:
        value = legacy_resolution
    return EffectiveMode(
        key=mode_key,
        mode=mode_text,
        value=value,
        source=mode_source,
        legacy_key=legacy_key or "",
        legacy_value=legacy_resolution,
        legacy_persisted=False,
        requested_mode=str(mode_raw or factory_mode),
        notes=tuple(notes),
    )


async def _resolve_manual_value(
    chat_id: int | None,
    mode_key: str,
    value_key: str,
    allowed_modes: tuple[str, ...],
    *,
    cast,
    positive: bool = True,
) -> EffectiveMode:
    factory_mode = _settings_default(mode_key) or MODE_AUTO
    mode_raw, mode_source = await _sourced(chat_id, mode_key, factory_mode)
    mode_text = str(mode_raw or "").strip().lower()
    notes: list[str] = []
    if mode_text not in allowed_modes:
        if mode_text:
            notes.append("invalid_mode_fallback_factory")
        mode_text = str(factory_mode).strip().lower()
        if mode_text not in allowed_modes:
            mode_text = MODE_AUTO
        mode_source = _factory_source(mode_key)
    elif mode_source == "factory":
        mode_source = _factory_source(mode_key)
    default_value = _settings_default(value_key)
    raw_value, value_source = await _sourced(chat_id, value_key, default_value)
    parsed: Any = None
    if mode_text == MODE_MANUAL:
        if raw_value is None or (isinstance(raw_value, str)
                                 and not raw_value.strip()):
            notes.append("manual_value_missing_fallback_auto")
            mode_text = MODE_AUTO
            notes.append("requested_manual_invalid")
        else:
            try:
                parsed = cast(raw_value)
            except (TypeError, ValueError):
                parsed = None
            if parsed is None or (positive and float(parsed) <= 0):
                notes.append("manual_value_invalid_fallback_auto")
                mode_text = MODE_AUTO
                parsed = None
    else:
        parsed = None  # auto ignores the numeric field
    return EffectiveMode(
        key=mode_key,
        mode=mode_text,
        value=parsed if mode_text == MODE_MANUAL else None,
        source=(value_source if mode_text == MODE_MANUAL else mode_source),
        legacy_key=value_key,
        legacy_value=raw_value,
        legacy_persisted=(value_source in ("global", "chat")),
        requested_mode=str(mode_raw or factory_mode),
        notes=tuple(notes),
    )


def _int_positive(value: Any) -> int:
    text = str(value).strip()
    if text == "":
        raise ValueError("empty int")
    number = int(text)
    return number


def _float_positive(value: Any) -> float:
    text = str(value).strip()
    if text == "":
        raise ValueError("empty float")
    number = float(text)
    return number


# ── async resolvers used by runtime paths ──────────────────────────────────

async def resolve_response_mode(chat_id: int | None = None) -> EffectiveMode:
    return await _resolve_mode(
        chat_id, RESPONSE_MODE_KEY, RESPONSE_MODES, RESPONSE_LEGACY_KEY,
        legacy_value_parser=lambda v: int(v))


async def resolve_cooldown_mode(chat_id: int | None = None) -> EffectiveMode:
    return await _resolve_mode(
        chat_id, COOLDOWN_MODE_KEY, COOLDOWN_MODES, COOLDOWN_LEGACY_KEY,
        legacy_value_parser=lambda v: float(v))


async def resolve_context_mode(chat_id: int | None = None) -> EffectiveMode:
    return await _resolve_mode(
        chat_id, CONTEXT_MODE_KEY, CONTEXT_MODES, CONTEXT_LEGACY_KEY,
        legacy_value_parser=lambda v: int(v))


async def resolve_candidates_mode(chat_id: int | None = None) -> EffectiveMode:
    return await _resolve_manual_value(
        chat_id, CANDIDATES_MODE_KEY, CANDIDATES_LIMIT_KEY,
        CANDIDATES_MODES, cast=_int_positive)


async def resolve_capacity_mode(chat_id: int | None = None) -> EffectiveMode:
    return await _resolve_manual_value(
        chat_id, CAPACITY_MODE_KEY, CAPACITY_CHARS_KEY,
        CAPACITY_MODES, cast=_int_positive)


async def resolve_deadline_mode(chat_id: int | None = None) -> EffectiveMode:
    return await _resolve_manual_value(
        chat_id, DEADLINE_MODE_KEY, DEADLINE_SECONDS_KEY,
        DEADLINE_MODES, cast=_float_positive)


async def resolve_strategy_mode(chat_id: int | None = None):
    from services.search_hits import StrategyOverride
    factory_mode = _settings_default(STRATEGY_MODE_KEY) or MODE_AUTO
    mode_raw, mode_source = await _sourced(
        chat_id, STRATEGY_MODE_KEY, factory_mode)
    mode_text = str(mode_raw or "").strip().lower()
    notes: list[str] = []
    if mode_text not in STRATEGY_MODES:
        if mode_text:
            notes.append("invalid_mode_fallback_factory")
        mode_text = str(factory_mode).strip().lower()
        if mode_text not in STRATEGY_MODES:
            mode_text = MODE_AUTO
        mode_source = _factory_source(STRATEGY_MODE_KEY)
    elif mode_source == "factory":
        mode_source = _factory_source(STRATEGY_MODE_KEY)
    raw_ids, ids_source = await _sourced(
        chat_id, STRATEGY_PROVIDERS_KEY,
        _settings_default(STRATEGY_PROVIDERS_KEY))
    ids = _parse_provider_ids(raw_ids)
    validated = True
    valid_ids: list[str] = []
    if mode_text == MODE_MANUAL:
        from services.search_providers.registry import PROVIDER_SPECS
        allowed = {p.provider_id for p in PROVIDER_SPECS
                   if p.implemented and p.free_mode}
        rejected = [pid for pid in ids if pid not in allowed]
        if rejected or not ids:
            validated = False
            notes.append("manual_strategy_invalid_provider_ids")
        valid_ids = [pid for pid in ids if pid in allowed]
    return EffectiveMode(
        key=STRATEGY_MODE_KEY,
        mode=mode_text,
        value=tuple(valid_ids) if mode_text == MODE_MANUAL else (),
        source=mode_source,
        legacy_key=STRATEGY_PROVIDERS_KEY,
        legacy_value=ids,
        legacy_persisted=(ids_source in ("global", "chat")),
        requested_mode=str(mode_raw or factory_mode),
        notes=tuple(notes),
    ), StrategyOverride(
        mode="manual" if mode_text == MODE_MANUAL else "auto",
        provider_ids=tuple(valid_ids) if mode_text == MODE_MANUAL else (),
        source="owner_config",
        validated=bool(validated if mode_text == MODE_MANUAL else True),
    )


async def resolve_search_deadline(
    chat_id: int | None = None,
    base_deadline: Deadline | None = None,
) -> EffectiveMode:
    """Resolve total deadline; manual applies explicit positive bound.

    Auto keeps caller/FC/model ``base_deadline`` when present and otherwise
    has no hidden total invocation deadline (only per-call network hygiene).
    """
    mode_res = await resolve_deadline_mode(chat_id)
    import time
    now = time.time()
    if mode_res.mode == MODE_MANUAL and mode_res.value is not None:
        manual_deadline = Deadline(
            deadline_at=now + float(mode_res.value),
            source="manual", hard=True)
        if base_deadline is not None and base_deadline.deadline_at is not None:
            if base_deadline.deadline_at <= manual_deadline.deadline_at:
                return dataclasses.replace(
                    mode_res, value=base_deadline.deadline_at,
                    notes=mode_res.notes + ("earlier_base_deadline_kept",))
        return dataclasses.replace(mode_res, value=manual_deadline.deadline_at)
    return mode_res


def deadline_from_mode_resolution(
    resolution: EffectiveMode,
    base_deadline: Deadline | None = None,
) -> Deadline | None:
    if base_deadline is not None:
        return base_deadline
    if resolution.mode == MODE_MANUAL and resolution.value is not None:
        return Deadline(deadline_at=float(resolution.value),
                        source="manual", hard=True)
    return None


async def resolve_tool_timeout(chat_id: int | None = None) -> float | None:
    """Explicit operator tool timeout override or ``None`` (no hidden cap)."""
    value, source = await _sourced(
        chat_id, TOOL_TIMEOUT_KEY, _settings_default(TOOL_TIMEOUT_KEY))
    if source == "factory":
        return None
    if value is None or str(value).strip() == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def manual_capacity_bound_sync() -> tuple[int | None, str]:
    """Sync hot-global view of manual capacity bound (for auto_budget)."""
    try:
        mode_raw = hot.get(CAPACITY_MODE_KEY,
                           getattr(settings, "SEARCH_CAPACITY_MODE", "auto"))
    except Exception:
        mode_raw = getattr(settings, "SEARCH_CAPACITY_MODE", "auto")
    mode = str(mode_raw or "auto").strip().lower()
    if mode != MODE_MANUAL:
        return None, ""
    try:
        raw = hot.get(CAPACITY_CHARS_KEY,
                      getattr(settings, "SEARCH_CAPACITY_CHARS", None))
    except Exception:
        raw = getattr(settings, "SEARCH_CAPACITY_CHARS", None)
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, "limits.search_capacity_mode:manual_missing_value"
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None, "limits.search_capacity_mode:manual_invalid_value"
    if value <= 0:
        return None, "limits.search_capacity_mode:manual_invalid_value"
    return value, "limits.search_capacity_mode:manual"


def provider_timeout_override(provider_id: str | None = None) -> float | None:
    """Sync global provider timeout override (hot) or ``None``."""
    try:
        raw = hot.get(PROVIDER_TIMEOUT_KEY, None)
    except Exception:
        raw = None
    if raw is None or str(raw).strip() == "":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


async def resolve_context_messages(chat_id: int | None = None) -> EffectiveMode:
    """Context mode resolution; legacy manual value is a message count."""
    return await resolve_context_mode(chat_id)


# ── adaptive response detail helper (SmartSearch only) ─────────────────────

def adaptive_response_limit_chars(*, model: str | None = None,
                                  base_url: str | None = None) -> int:
    """Capacity-derived SmartSearch answer guidance for ``auto`` mode.

    Derived from the actual model context window and the existing output
    reserve policy — not from a fixed 4000/8000 number.  The prompt text is
    preserved; only its ``{max_symbols}`` placeholder receives this capacity-
    based ceiling.
    """
    try:
        from services import model_capacity as cap
        window_tokens, _source = cap.resolve_evidence_window_tokens(
            model, base_url=base_url)
        reserve_tokens = cap.output_reserve_tokens(window_tokens)
        return max(100, int(cap.chars_for_tokens(reserve_tokens)))
    except Exception:
        # last-resort physical fallback: output reserve floor (1024 tokens)
        return 4096


# ── validation for config API / catalog consumers ──────────────────────────

def validate_mode_value(pg_key: str, value: Any) -> str:
    if pg_key not in MODE_VALUES_BY_KEY:
        raise ValueError(f"unknown search mode key: {pg_key}")
    text = str(value if value is not None else "").strip().lower()
    if not text or text not in MODE_VALUES_BY_KEY[pg_key]:
        allowed = ",".join(MODE_VALUES_BY_KEY[pg_key])
        raise ValueError(
            f"{pg_key}: expected one of {allowed}; got {value!r}")
    return text


def validate_manual_value(pg_key: str, mode: str, value: Any) -> Any:
    """Validate manual-only nullable fields.

    Auto ignores the value (including ``None``).  Manual rejects ``None`` and
    requires a real positive value.  Unknown keys raise ``ValueError``.
    """
    mode_text = str(mode or "").strip().lower()
    if pg_key == CANDIDATES_LIMIT_KEY:
        cast = _int_positive
    elif pg_key == CAPACITY_CHARS_KEY:
        cast = _int_positive
    elif pg_key == DEADLINE_SECONDS_KEY:
        cast = _float_positive
    elif pg_key in (PROVIDER_TIMEOUT_KEY, TOOL_TIMEOUT_KEY):
        cast = _float_positive
    else:
        raise ValueError(f"not a manual-only search value key: {pg_key}")
    if mode_text == MODE_AUTO:
        return None
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError(f"{pg_key}: manual mode requires a positive value")
    try:
        parsed = cast(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{pg_key}: invalid positive value {value!r}") from exc
    if parsed <= 0:
        raise ValueError(f"{pg_key}: value must be positive")
    return parsed


def validate_search_update(changes: dict[str, Any],
                           current: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate combined search settings update (used by config API).

    Returns normalized changes; raises ``ValueError`` on invalid mode/value or
    manual mode without a positive manual-only value.
    """
    current = dict(current or {})
    merged = {**current, **{k: v for k, v in changes.items()
                            if k in _SETTINGS_BY_KEY or k in MODE_VALUES_BY_KEY
                            or k in (PROVIDER_TIMEOUT_KEY, TOOL_TIMEOUT_KEY)}}
    normalized: dict[str, Any] = {}
    for key, value in changes.items():
        if key in MODE_VALUES_BY_KEY:
            normalized[key] = validate_mode_value(key, value)
        elif key in (CANDIDATES_LIMIT_KEY, CAPACITY_CHARS_KEY,
                     DEADLINE_SECONDS_KEY, PROVIDER_TIMEOUT_KEY,
                     TOOL_TIMEOUT_KEY):
            # syntax-only here; positive when not None
            if value is not None and not (isinstance(value, str)
                                          and not value.strip()):
                cast = (_int_positive if key in (
                    CANDIDATES_LIMIT_KEY, CAPACITY_CHARS_KEY)
                        else _float_positive)
                parsed = cast(value)
                if parsed <= 0:
                    raise ValueError(f"{key}: value must be positive")
                normalized[key] = parsed
            else:
                normalized[key] = None
        elif key == STRATEGY_PROVIDERS_KEY:
            ids = _parse_provider_ids(value)
            if ids:
                from services.search_providers.registry import PROVIDER_SPECS
                allowed = {p.provider_id for p in PROVIDER_SPECS
                           if p.implemented and p.free_mode}
                bad = [pid for pid in ids if pid not in allowed]
                if bad:
                    raise ValueError(
                        f"{key}: unknown/paid/unavailable provider ids: {bad}")
            normalized[key] = ids
    pairs = (
        (CANDIDATES_MODE_KEY, CANDIDATES_LIMIT_KEY),
        (CAPACITY_MODE_KEY, CAPACITY_CHARS_KEY),
        (DEADLINE_MODE_KEY, DEADLINE_SECONDS_KEY),
    )
    for mode_key, value_key in pairs:
        mode = normalized.get(mode_key, merged.get(mode_key))
        if mode is None:
            # Unchanged mode in `merged`; if factory auto no validation.
            mode = _settings_default(mode_key)
        if str(mode or "").strip().lower() == MODE_MANUAL:
            value = normalized.get(value_key, merged.get(value_key))
            validate_manual_value(value_key, MODE_MANUAL, value)
    return normalized


# ── legacy provenance / migration helpers (read-only snapshot) ─────────────

LEGACY_NUMERIC_KEYS = (
    RESPONSE_LEGACY_KEY, COOLDOWN_LEGACY_KEY, CONTEXT_LEGACY_KEY)

LEGACY_TO_MODE = {
    RESPONSE_LEGACY_KEY: RESPONSE_MODE_KEY,
    COOLDOWN_LEGACY_KEY: COOLDOWN_MODE_KEY,
    CONTEXT_LEGACY_KEY: CONTEXT_MODE_KEY,
}


def classify_legacy_provenance(
    persisted: dict[str, Any],
    *,
    env: dict[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Classify search settings provenance from a read-only snapshot.

    ``persisted`` is a snapshot of stored rows (no secrets needed).  Returns
    per-key classification with mode derivation; never mutates input.
    """
    env = dict(env or {})
    out: dict[str, dict[str, Any]] = {}
    for legacy_key, mode_key in LEGACY_TO_MODE.items():
        field, factory_default = _SETTINGS_BY_KEY[legacy_key]
        env_value = env.get(field)
        row: dict[str, Any] = {
            "legacy_key": legacy_key,
            "mode_key": mode_key,
            "legacy_persisted": legacy_key in persisted,
            "legacy_value": persisted.get(legacy_key),
            "mode_persisted": mode_key in persisted,
            "mode_value": persisted.get(mode_key),
        }
        if mode_key in persisted:
            row["provenance"] = "global_persisted"
            row["effective_mode"] = str(persisted.get(mode_key))
        elif legacy_key in persisted:
            row["provenance"] = "legacy_persisted_numeric"
            row["effective_mode"] = MODE_LEGACY_MANUAL
        elif env_value is not None and str(env_value).strip():
            row["provenance"] = "env"
            row["effective_mode"] = str(env_value).strip().lower()
        else:
            row["provenance"] = "factory"
            row["effective_mode"] = str(_settings_default(mode_key))
        out[legacy_key] = row
    return out


def migration_mode_updates(persisted: dict[str, Any]) -> dict[str, str]:
    """One-time additive mode/provenance updates; never touches numerics.

    Existing persisted numerics without a mode are recorded as
    ``legacy_manual`` so the UI can show «сохранено: …» with a «Вернуться к
    Авто» action; values themselves are never rewritten.  Fresh installs (no
    persisted numeric) receive no update and use factory modes.
    """
    updates: dict[str, str] = {}
    for legacy_key, mode_key in LEGACY_TO_MODE.items():
        if legacy_key in persisted and mode_key not in persisted:
            updates[mode_key] = MODE_LEGACY_MANUAL
    return updates


def _float_optional_positive(value: Any) -> float | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def cooldown_seconds_from_resolution(res: EffectiveMode) -> float | None:
    if res.mode not in (MODE_MANUAL, MODE_LEGACY_MANUAL):
        return None
    try:
        seconds = float(res.value if res.value is not None else 0.0)
    except (TypeError, ValueError):
        seconds = 0.0
    return seconds if seconds > 0 else None


def context_messages_from_resolution(res: EffectiveMode) -> int | None:
    if res.mode not in (MODE_MANUAL, MODE_LEGACY_MANUAL):
        return None
    try:
        value = int(res.value if res.value is not None else 0)
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None
