"""EPIC-LIVING-PERSONALITY §7/§8.1 — durable native-vote store (schema v55).

Один additive-блок v55 для двух связанных вещей:

* нативные голосования магазина (модерация §7 и коллективная личность §8.1):
  ``shop_votes`` (durable lifecycle одного опроса), ``shop_vote_ballots``
  (проверяемые голоса по ``poll_id``/``user_id``), ``shop_vote_events``
  (аудит решений и эффектов), ``shop_moderation_rules`` (длительные правила
  «удалять каждое N-е новое сообщение»);
* семантический checkout-сеанс (§7.2/§7.3): ``shop_checkout_sessions`` —
  свободный текст → уточнения → предпросмотр → подтверждение. Сеанс
  принадлежит одному покупателю и одному чату; id целей клиентом не
  принимаются.

Здесь нет Telegram API, LLM и исполнения эффектов: только durable-состояние,
CAS-переходы и чтение. Соединение — собственное WAL-соединение к тому же
SQLite-файлу, как у ``services.shop_store`` (без второго хранилища).
"""
from __future__ import annotations

import contextlib
import asyncio
import json
import logging
import os
import pathlib
import sqlite3
import threading
import time
import uuid
from datetime import datetime
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from services import hot_config as hot
from services import sqlite_write_gate as _write_gate

logger = logging.getLogger(__name__)


def _normalize_option_counts(value: Any) -> list[int] | None:
    """Validate Telegram poll option voter counts (exactly two choices)."""
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    out: list[int] = []
    for item in items:
        if isinstance(item, bool):
            return None
        try:
            number = int(item)
        except (TypeError, ValueError):
            return None
        if number < 0:
            return None
        out.append(number)
    return out


def _fsync_directory(path: pathlib.Path) -> None:
    """Make a directory entry (rename/create/unlink) durable on disk."""
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    fd = os.open(str(path), flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

#: SQLite write-contention policy.  ``busy_timeout`` is the single wait per
#: BEGIN; a short bounded retry absorbs a transient competing writer without
#: turning a real lock into an unbounded loop.  Final failure is logged with
#: the real wait/attempts, never suppressed.
BUSY_TIMEOUT_MS = 5000
BEGIN_LOCK_ATTEMPTS = 3
BEGIN_LOCK_BACKOFF_SECONDS = (0.05, 0.10, 0.20)

SHOP_VOTES_SCHEMA_VERSION = 55
SHOP_VOTES_MIGRATION_STEP_NAME = "shop_votes_v55"
SHOP_VOTE_POLICY_MIGRATION_STEP_NAME = "shop_vote_policy_v60"

SHOP_VOTES_TABLE = "shop_votes"
SHOP_VOTE_BALLOTS_TABLE = "shop_vote_ballots"
SHOP_VOTE_EVENTS_TABLE = "shop_vote_events"
SHOP_MODERATION_RULES_TABLE = "shop_moderation_rules"
SHOP_CHECKOUT_SESSIONS_TABLE = "shop_checkout_sessions"

# ── kinds / states ─────────────────────────────────────────────────────────
KIND_MODERATION = "moderation"
KIND_PERSONALITY = "personality_vote"
VOTE_KINDS = frozenset({KIND_MODERATION, KIND_PERSONALITY})

VOTE_PUBLISHING = "publishing"
VOTE_OPEN = "open"
VOTE_FINALIZING = "finalizing"
VOTE_APPROVED = "approved"
VOTE_EXECUTING = "executing"
VOTE_REJECTED = "rejected"
VOTE_EXECUTED = "executed"
VOTE_CANCELLED = "cancelled"
VOTE_FAILED = "failed"
VOTE_EXPIRED = "expired"

#: Typed outcomes of the marker-aware terminal-pending periodic repair.
PERIODIC_RESOLVE_BUSY = "busy"
PERIODIC_RESOLVE_SENT_EDIT = "sent_edit"
PERIODIC_RESOLVE_SENT_MISSING_ID = "sent_missing_message_id"
PERIODIC_RESOLVE_PENDING_SEND = "pending_send"
PERIODIC_RESOLVE_ALREADY = "already_resolved"
PERIODIC_RESOLVE_MISSING = "missing"

VOTE_STATES = frozenset({
    VOTE_PUBLISHING, VOTE_OPEN, VOTE_FINALIZING, VOTE_APPROVED,
    VOTE_EXECUTING, VOTE_REJECTED, VOTE_EXECUTED, VOTE_CANCELLED,
    VOTE_FAILED, VOTE_EXPIRED,
})
#: Состояния, в которых публикация уже состоялась (idempotent replay).
PUBLISHED_STATES = frozenset({
    VOTE_OPEN, VOTE_FINALIZING, VOTE_APPROVED, VOTE_EXECUTING,
    VOTE_REJECTED, VOTE_EXECUTED, VOTE_EXPIRED,
})
#: Состояния, из которых финализация ещё возможна.
FINALIZABLE_STATES = frozenset({VOTE_OPEN})
#: Терминальные состояния.
TERMINAL_VOTE_STATES = frozenset({
    VOTE_REJECTED, VOTE_EXECUTED, VOTE_CANCELLED, VOTE_FAILED, VOTE_EXPIRED,
})

RULE_ACTIVE = "active"
RULE_PAUSED = "paused"

SHOP_MODERATION_RULE_EVENTS_TABLE = "shop_moderation_rule_events"
SHOP_MESSAGE_DELETIONS_TABLE = "shop_message_deletions"
SHOP_MESSAGE_DELETION_GROUNDS_TABLE = "shop_message_deletion_grounds"
RULE_COMPLETED = "completed"
RULE_CANCELLED = "cancelled"
RULE_FAILED = "failed"

SESSION_COLLECTING = "collecting"
SESSION_PREVIEW = "preview"
#: Атомарный pre-claim подтверждения: только один конкурентный confirm
#: создаёт заказ/счёт. Пустой ``order_id`` дольше окна — сбой, возврат в preview.
SESSION_PURCHASING = "purchasing"
SESSION_PURCHASED = "purchased"
SESSION_CANCELLED = "cancelled"
SESSION_EXPIRED = "expired"

# ── политика опроса (рабочие стартовые значения §7.4) ──────────────────────
#: Значения редактируемые (hot settings), но с явными заводскими дефолтами:
#: пустая конфигурация не должна отключать готовый продукт.
DEFAULT_POLL_SECONDS = 600           # 10 минут (§7.4)
DEFAULT_QUORUM = 0                   # единое правило: без кворума
DEFAULT_SESSION_TTL_SECONDS = 180    # окно ожидания уточнения/подтверждения (3 минуты)
MIN_POLL_SECONDS = 5                 # нижняя граница native poll timer
MAX_POLL_SECONDS = 2_628_000         # верхняя граница native poll timer
#: Обычное удаление сообщения Telegram ограничено 48 часами; более длинный
#: опрос честно помечается как «очистка недостижима», но не запрещается.
MESSAGE_DELETE_WINDOW_SECONDS = 48 * 3600

#: Способ принятия решения. Хранится в intent/result durable-строки.
DECISION_POLL = "poll"
#: Исторический совместимый словарь: эти строки уже сохранены в durable
#: intent/result старых голосований и читаются при их завершении. Новые
#: голосования всегда используют единое правило `DECISION_POLL`.
DECISION_OWNER_CONFIRMATION = "owner_confirmation"
DECISION_OWNER_DIRECT = "owner_direct"
DECISION_UNPUBLISHABLE = "unpublishable"

OPTION_YES = 0
OPTION_NO = 1


@dataclass(frozen=True)
class VotePolicy:
    poll_seconds: int = DEFAULT_POLL_SECONDS
    quorum: int = DEFAULT_QUORUM
    session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS
    #: Scoped ``shop.votes.timers`` override (JSON/dict). ``None`` = defaults.
    timers: Mapping[str, Any] | None = None

    @property
    def cleanup_guaranteed(self) -> bool:
        return self.poll_seconds <= MESSAGE_DELETE_WINDOW_SECONDS


def _policy_int(key: str, default: int, minimum: int, maximum: int) -> int:
    raw = hot.get(key, default)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    if isinstance(raw, bool) or value < minimum or value > maximum:
        return default
    return value


def _policy_bool(key: str, default: bool) -> bool:
    raw = hot.get(key, default)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return bool(raw)
    if isinstance(raw, str):
        token = raw.strip().lower()
        if token in ("1", "true", "on", "yes", "enabled"):
            return True
        if token in ("0", "false", "off", "no", "disabled"):
            return False
    return default


def _policy_value(source: Any, key: str, default: Any) -> Any:
    if source is None:
        return hot.get(key, default)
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
        except Exception:      # noqa: BLE001
            return default
    return default


def _timer_setting(source: Any) -> Mapping[str, Any] | None:
    """Read the scoped ``shop.votes.timers`` table (dict or JSON string)."""
    raw = _policy_value(source, "shop.votes.timers", None)
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return None
        return dict(parsed) if isinstance(parsed, Mapping) else None
    return None


def vote_policy(source: Any = None) -> VotePolicy:
    """Текущая политика опроса; невалидная конфигурация → заводской дефолт.

    ``source`` — scoped ``ShopCatalog``/settings: chat override читается тем же
    resolver, что и цены. Без источника сохраняется прежнее глобальное чтение
    (legacy rows / unit contracts).
    """
    def _int(key: str, default: int, minimum: int, maximum: int) -> int:
        raw = _policy_value(source, key, default)
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return default
        if isinstance(raw, bool) or value < minimum or value > maximum:
            return default
        return value

    def _bool(key: str, default: bool) -> bool:
        raw = _policy_value(source, key, default)
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, (int, float)):
            return bool(raw)
        if isinstance(raw, str):
            token = raw.strip().lower()
            if token in ("1", "true", "on", "yes", "enabled"):
                return True
            if token in ("0", "false", "off", "no", "disabled"):
                return False
        return default

    return VotePolicy(
        poll_seconds=_int("shop.votes.poll_seconds",
                          DEFAULT_POLL_SECONDS,
                          MIN_POLL_SECONDS, MAX_POLL_SECONDS),
        quorum=_int("shop.votes.quorum", DEFAULT_QUORUM, 0, 10_000),
        session_ttl_seconds=_int("shop.votes.session_ttl_seconds",
                                 DEFAULT_SESSION_TTL_SECONDS, 60,
                                 7 * 86400),
        timers=_timer_setting(source),
    )


#: Authorization margin added after the poll window for a vote-managed order.
#: The poll may consume the whole paid duration before the action is decided;
#: the grant must still be valid at finalization. 1800 s covers the declared
#: 900 s approved-retry window plus finalization/queue slack. The paid term is
#: not capped here: authorization simply covers the whole purchased duration
#: plus the bounded poll window.
VOTE_GRANT_MARGIN_SECONDS = 1800


def vote_grant_term_seconds(duration_seconds: Any,
                            *, poll_seconds: int | None = None) -> int:
    """Bounded grant lifetime for a vote-managed paid order.

    The requested duration is the paid effect term; authorization must
    outlive the poll that decides it. A duration-only expiry makes the grant
    expire exactly when the poll closes (e.g. duration 600 with a 600 s
    poll), so the paid action would be refunded instead of executed.
    Never used for orders that do not need a vote.
    """
    try:
        duration = max(0, int(duration_seconds or 0))
    except (TypeError, ValueError):
        duration = 0
    if poll_seconds is None:
        poll_seconds = vote_policy().poll_seconds
    try:
        poll = max(0, int(poll_seconds or 0))
    except (TypeError, ValueError):
        poll = DEFAULT_POLL_SECONDS
    return duration + poll + VOTE_GRANT_MARGIN_SECONDS


def resolve_quorum(configured: int, eligible_voters: int | None = None
                   ) -> tuple[int, str]:
    """Кворум для чтения/завершения исторических строк.

    Новые голосования не используют кворум: единственное правило — строгое
    большинство действительных голосов («За» > «Против»). Здесь остаётся
    только чтение настроенного значения для уже созданных legacy-строк;
    ``eligible_voters`` принимается для совместимости вызова и не понижает и
    не повышает сохранённое значение.
    """
    try:
        configured_value = max(0, int(configured))
    except (TypeError, ValueError):
        configured_value = DEFAULT_QUORUM
    return configured_value, "configured"


# ── configurable voting timers (owner 2026-12-08, Part III) ─────────────────
#: Canonical moderation action keys (existing capability identifiers, not a
#: parallel catalog).  Long-effect actions use a range table; one-off/reverse
#: actions use a single timer.
TIMER_LONG_ACTIONS = ("mute", "ban", "delete_new", "media_restrict")

#: Canonical action kinds for the admin read/write contract.  Long actions use
#: an effect-duration → voting-timer table; one-off and reverse actions use a
#: single timer.  Keys are the same capability ids, not a second catalog.
TIMER_ONE_OFF_ACTIONS = ("kick", "delete_message")
TIMER_REVERSE_ACTIONS = ("unmute", "unban", "stop_delete", "media_unrestrict",
                         "stop_periodic")
TIMER_KINDS = ("long", "one_off", "reverse")
TIMER_ACTION_KINDS: dict[str, str] = {
    **{action: "long" for action in TIMER_LONG_ACTIONS},
    **{action: "one_off" for action in TIMER_ONE_OFF_ACTIONS},
    **{action: "reverse" for action in TIMER_REVERSE_ACTIONS},
}

#: One-off / reverse action timers (no effect duration). Owner table.
DEFAULT_ONE_OFF_TIMERS: dict[str, int] = {
    "kick": 3600,
    "delete_message": 300,
    "unmute": 900,
    "unban": 1800,
    "stop_delete": 900,
    "media_unrestrict": 600,
    "stop_periodic": 900,
}

#: Owner initial long-effect range tables: ``[max_effect_seconds|None,
#: vote_seconds]``.  ``None`` = open-ended finite tail (covers all larger
#: finite values).  ``indefinite`` is the explicit unlimited-effect timer and
#: must be >= every finite timer of the same action.
DEFAULT_TIMER_RANGES: dict[str, dict] = {
    "mute": {"ranges": [[3600, 600], [21600, 1200], [86400, 1800],
                        [604800, 3600], [None, 10800]],
             "indefinite": 21600},
    "ban": {"ranges": [[3600, 1800], [21600, 3600], [86400, 7200],
                       [604800, 14400], [None, 28800]],
            "indefinite": 43200},
    "delete_new": {"ranges": [[3600, 900], [21600, 1800], [86400, 3600],
                             [604800, 10800], [None, 21600]],
                   "indefinite": 43200},
    "media_restrict": {"ranges": [[3600, 600], [21600, 1200],
                                 [86400, 1800], [604800, 3600],
                                 [None, 7200]],
                      "indefinite": 21600},
}

_CAPABILITY_TO_TIMER = {
    "delete_new_messages": "delete_new",
    "restrict_media": "media_restrict",
    "media_ban": "media_restrict",
    # The reverse media capability uses the existing ``media_unrestrict``
    # one-off timer row.  The admin/UI key stays ``media_unrestrict``; this
    # alias only maps the capability id used by the shop executor.
    "media_allow": "media_unrestrict",
}


class TimerConfigError(ValueError):
    """Invalid voting-timer configuration (gap/overlap/order/indefinite)."""




def timer_action_of(capability: Any) -> str:
    """Map an existing moderation capability to its canonical timer key."""
    value = str(capability or "").strip().lower()
    return _CAPABILITY_TO_TIMER.get(value, value)


def validate_timer_ranges(ranges: Any, indefinite: Any) -> bool:
    """Validate an ordered, gap-free, non-overlapping open-ended range table.

    Bounds must be strictly increasing, exactly one ``None`` tail must be last
    (covers all larger finite values), and ``indefinite`` must be >= every
    finite vote timer.  Raises ``TimerConfigError`` on any violation.
    """
    if not isinstance(ranges, (list, tuple)) or not ranges:
        raise TimerConfigError("timer ranges must be a non-empty list")
    last_bound = 0
    open_tail = False
    finite_votes: list[int] = []
    for entry in ranges:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise TimerConfigError(
                "each range must be [max_effect_seconds, vote_seconds]")
        bound, vote = entry
        if type(vote) is not int or vote <= 0:
            raise TimerConfigError("vote timer must be a positive int")
        finite_votes.append(vote)
        if bound is None:
            if open_tail:
                raise TimerConfigError("only one open-ended tail is allowed")
            open_tail = True
            continue
        if open_tail:
            raise TimerConfigError("open-ended tail must be last")
        if type(bound) is not int or bound <= last_bound:
            raise TimerConfigError("range bounds must be strictly increasing")
        last_bound = bound
    if not open_tail:
        raise TimerConfigError("a final open-ended range is required")
    if type(indefinite) is not int or indefinite <= 0:
        raise TimerConfigError("indefinite timer must be a positive int")
    if indefinite < max(finite_votes):
        raise TimerConfigError("indefinite timer must be >= every finite timer")
    return True


def _timer_entry(raw: Any) -> Any:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            raise TimerConfigError("timer config is not valid JSON")
    return raw


def effective_timer_ranges(policy: "VotePolicy") -> dict[str, dict]:
    """Validated effective range table (global + chat override), else owner."""
    config = {key: {"ranges": [list(row) for row in value["ranges"]],
                    "indefinite": int(value["indefinite"])}
              for key, value in DEFAULT_TIMER_RANGES.items()}
    raw = getattr(policy, "timers", None)
    if isinstance(raw, Mapping):
        for action, value in raw.items():
            if action not in DEFAULT_TIMER_RANGES:
                continue
            parsed = _timer_entry(value)
            if not isinstance(parsed, Mapping):
                raise TimerConfigError(f"invalid timer config for {action}")
            ranges = parsed.get("ranges")
            indefinite = parsed.get("indefinite")
            validate_timer_ranges(ranges, indefinite)
            config[action] = {"ranges": ranges, "indefinite": int(indefinite)}
    return config


def effective_one_off_timers(policy: "VotePolicy") -> dict[str, int]:
    """Validated one-off timers (global + chat override), else owner table."""
    config = dict(DEFAULT_ONE_OFF_TIMERS)
    raw = getattr(policy, "timers", None)
    if isinstance(raw, Mapping) and "one_off" in raw:
        parsed = _timer_entry(raw.get("one_off"))
        if not isinstance(parsed, Mapping):
            raise TimerConfigError("invalid one_off timer config")
        for action, value in parsed.items():
            if action in config:
                if type(value) is not int or value <= 0:
                    raise TimerConfigError(
                        f"invalid one_off timer for {action}")
                config[action] = value
    return config


def resolve_vote_timer_detail(policy: "VotePolicy", capability: Any, *,
                              effect_seconds: int | None,
                              indefinite: bool = False) -> dict[str, Any]:
    """Deterministic timer plus the exact matched rule (admin preview).

    The returned ``vote_seconds`` is produced once, here, and
    ``resolve_vote_timer`` delegates to it, so the admin preview cannot drift
    from real checkout.  ``range_index``/``max_effect_seconds`` describe the
    row the resolver matched; ``indefinite_rule`` marks the explicit unlimited
    row (which is not a range row).
    """
    action = timer_action_of(capability)
    one_off = effective_one_off_timers(policy)
    if action in one_off:
        return {
            "action": action,
            "kind": timer_action_kind(action) or "one_off",
            "vote_seconds": int(one_off[action]),
            "range_index": None,
            "max_effect_seconds": None,
            "indefinite_rule": False,
        }
    if action not in DEFAULT_TIMER_RANGES:
        raise TimerConfigError(f"no voting timer configured for {action!r}")
    entry = effective_timer_ranges(policy)[action]
    if indefinite:
        return {
            "action": action,
            "kind": "long",
            "vote_seconds": int(entry["indefinite"]),
            "range_index": None,
            "max_effect_seconds": None,
            "indefinite_rule": True,
        }
    try:
        effect = max(0, int(effect_seconds or 0))
    except (TypeError, ValueError):
        effect = 0
    for index, (bound, vote) in enumerate(entry["ranges"]):
        if bound is None or effect <= int(bound):
            return {
                "action": action,
                "kind": "long",
                "vote_seconds": int(vote),
                "range_index": index,
                "max_effect_seconds": (None if bound is None else int(bound)),
                "indefinite_rule": False,
            }
    last_bound, last_vote = entry["ranges"][-1]
    return {
        "action": action,
        "kind": "long",
        "vote_seconds": int(last_vote),
        "range_index": len(entry["ranges"]) - 1,
        "max_effect_seconds": (None if last_bound is None else int(last_bound)),
        "indefinite_rule": False,
    }


def resolve_vote_timer(policy: "VotePolicy", capability: Any, *,
                       effect_seconds: int | None,
                       indefinite: bool = False) -> int:
    """Deterministic server-side voting timer for a new purchase.

    Long-effect action: the range whose upper bound covers the effect duration
    (last open-ended range covers all larger finite values).  An indefinite
    effect uses the action's explicit largest timer.  One-off actions use their
    own timer.  Same inputs + configuration => same timer; no LLM/activity/
    participant count/interpolation.
    """
    return int(resolve_vote_timer_detail(
        policy, capability, effect_seconds=effect_seconds,
        indefinite=indefinite)["vote_seconds"])


def timer_action_kind(action: Any) -> str:
    """Canonical kind (``long``/``one_off``/``reverse``) or ``""``."""
    return TIMER_ACTION_KINDS.get(timer_action_of(action), "")


def canonical_timer_actions() -> tuple[str, ...]:
    """Stable UI order: long effects, one-off, then reverse actions."""
    return tuple(TIMER_LONG_ACTIONS) + tuple(TIMER_ONE_OFF_ACTIONS) \
        + tuple(TIMER_REVERSE_ACTIONS)


def validate_timers_config(raw: Any) -> dict[str, Any]:
    """Validate/normalise the scoped ``shop.votes.timers`` write payload.

    The payload is the same table the existing resolver already reads:
    long actions at top level with ``{"ranges": [...], "indefinite": N}`` and
    an ``one_off`` object for one-off/reverse timers.  Unknown actions are
    rejected rather than silently ignored, so a typo cannot look saved while
    having no effect.
    """
    if raw is None:
        return {}
    parsed = _timer_entry(raw)
    if not isinstance(parsed, Mapping):
        raise TimerConfigError("timer config must be an object")
    out: dict[str, Any] = {}
    for key, value in parsed.items():
        if str(key) == "one_off":
            if not isinstance(value, Mapping):
                raise TimerConfigError("one_off timer config must be an object")
            one_off: dict[str, int] = {}
            for action, seconds in value.items():
                canonical = timer_action_of(action)
                if TIMER_ACTION_KINDS.get(canonical) not in (
                        "one_off", "reverse"):
                    raise TimerConfigError(
                        f"unknown one-off timer action {action!r}")
                if type(seconds) is not int or seconds <= 0:
                    raise TimerConfigError(
                        f"invalid one_off timer for {action!r}")
                one_off[canonical] = int(seconds)
            out["one_off"] = one_off
            continue
        canonical = timer_action_of(key)
        if TIMER_ACTION_KINDS.get(canonical) != "long":
            raise TimerConfigError(f"unknown long timer action {key!r}")
        entry = _timer_entry(value)
        if not isinstance(entry, Mapping):
            raise TimerConfigError(f"invalid timer config for {key!r}")
        ranges = entry.get("ranges")
        indefinite = entry.get("indefinite")
        validate_timer_ranges(ranges, indefinite)
        out[canonical] = {
            "ranges": [list(row) for row in ranges],
            "indefinite": int(indefinite),
        }
    return out


def _effective_timer_config(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    policy = VotePolicy(timers=raw)
    long = effective_timer_ranges(policy)
    one_off = effective_one_off_timers(policy)
    config: dict[str, Any] = {action: dict(long[action])
                              for action in TIMER_LONG_ACTIONS}
    config["one_off"] = {action: int(seconds)
                         for action, seconds in one_off.items()}
    return config


def timer_settings_view(
    global_timers: Any = None,
    chat_timers: Any = None,
) -> dict[str, Any]:
    """Admin read contract for global and per-chat timer configuration.

    ``inherited`` is true when the chat has no value for that action and the
    effective value is the global one.  ``global`` is always the effective
    global value; ``chat`` is the raw chat override (or ``None``).
    """
    global_raw = validate_timers_config(global_timers)
    chat_raw = (validate_timers_config(chat_timers)
                if chat_timers is not None else None)
    effective_raw = chat_raw if chat_raw is not None else global_raw
    global_cfg = _effective_timer_config(global_raw)
    effective_cfg = _effective_timer_config(effective_raw)
    one_off_raw = (chat_raw or {}).get("one_off", {})
    actions: list[dict[str, Any]] = []
    for action in canonical_timer_actions():
        kind = TIMER_ACTION_KINDS[action]
        if kind == "long":
            chat_entry = (chat_raw or {}).get(action)
            actions.append({
                "action": action,
                "kind": kind,
                "ranges": effective_cfg[action]["ranges"],
                "indefinite": effective_cfg[action]["indefinite"],
                "global": dict(global_cfg[action]),
                "chat": dict(chat_entry) if isinstance(chat_entry,
                                                        Mapping) else None,
                "inherited": chat_entry is None,
            })
        else:
            chat_value = one_off_raw.get(action)
            actions.append({
                "action": action,
                "kind": kind,
                "vote_seconds": effective_cfg["one_off"][action],
                "global_vote_seconds": global_cfg["one_off"][action],
                "chat_vote_seconds": (int(chat_value)
                                      if chat_value is not None else None),
                "inherited": chat_value is None,
            })
    return {
        "schema": "vote_timers/v1",
        "scope": ("chat" if chat_timers is not None else "global"),
        "actions": actions,
        "effective": effective_cfg,
    }


def preview_vote_timer(
    action: Any,
    *,
    effect_seconds: int | None,
    indefinite: bool = False,
    global_timers: Any = None,
    chat_timers: Any = None,
) -> int:
    """Preview a timer through the same ``resolve_vote_timer`` used by intake."""
    canonical = timer_action_of(action)
    if canonical not in TIMER_ACTION_KINDS:
        raise TimerConfigError(f"unknown timer action {action!r}")
    raw = validate_timers_config(chat_timers if chat_timers is not None
                                 else global_timers)
    return resolve_vote_timer(
        VotePolicy(timers=raw), canonical,
        effect_seconds=effect_seconds, indefinite=bool(indefinite))


def preview_timers_view(
    global_timers: Any = None,
    chat_timers: Any = None,
    *,
    effect_samples: Sequence[int] = (60, 3600, 86400, 604800, 2592000),
) -> dict[str, Any]:
    """Preview every action's timer using the real resolver (UI contract)."""
    view = timer_settings_view(global_timers, chat_timers)
    out = dict(view)
    previews: list[dict[str, Any]] = []
    for entry in view["actions"]:
        action = entry["action"]
        if entry["kind"] == "long":
            samples = [
                {"effect_seconds": int(sample), "indefinite": False,
                 "vote_seconds": preview_vote_timer(
                     action, effect_seconds=int(sample),
                     global_timers=global_timers, chat_timers=chat_timers)}
                for sample in effect_samples
            ]
            samples.append({
                "effect_seconds": None, "indefinite": True,
                "vote_seconds": preview_vote_timer(
                    action, effect_seconds=None, indefinite=True,
                    global_timers=global_timers, chat_timers=chat_timers),
            })
            previews.append({"action": action, "kind": entry["kind"],
                             "samples": samples})
        else:
            previews.append({
                "action": action, "kind": entry["kind"],
                "vote_seconds": int(entry["vote_seconds"]),
            })
    out["preview"] = previews
    return out


def decision_mode_of(record: Mapping[str, Any] | None) -> str:
    """Способ решения из durable intent/result; старые строки — опрос.

    Новые голосования всегда ``DECISION_POLL``. Исторические значения
    ``owner_confirmation``/``owner_direct``/``unpublishable`` читаются, чтобы
    корректно завершить уже созданные строки.
    """
    if not isinstance(record, Mapping):
        return DECISION_POLL
    value = str(record.get("decision_mode") or "").strip().lower()
    if value in (DECISION_OWNER_CONFIRMATION, DECISION_OWNER_DIRECT,
                 DECISION_UNPUBLISHABLE):
        return value
    return DECISION_POLL


def now_ts() -> int:
    return int(time.time())


def _iso(ts: int | None) -> str | None:
    if ts is None:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(ts)))


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def _loads(raw: Any, default: Any) -> Any:
    if raw in (None, ""):
        return default
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return default
    return value


def _as_int(value: Any) -> int | None:
    """Read-only integer projection; booleans and junk are not timestamps."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ── dataclasses ────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class VoteRecord:
    vote_id: str
    kind: str
    order_id: str
    grant_id: str
    chat_id: int
    scope_key: str
    buyer_user_id: int
    revision: int
    state: str
    intent: Mapping[str, Any] = field(default_factory=dict)
    question: str = ""
    description: str = ""
    proposal_text: str = ""
    poll_id: str = ""
    message_id: int | None = None
    control_message_id: int | None = None
    closes_at: int = 0
    created_at: int = 0
    updated_at: int = 0
    result: Mapping[str, Any] = field(default_factory=dict)
    execution_ref: str = ""
    failure_reason: str = ""
    baseline: Mapping[str, Any] = field(default_factory=dict)
    role_until: int | None = None
    pinned_message_id: int | None = None
    #: v60 adaptive fixation record (empty for explicitly legacy rows).
    policy: Mapping[str, Any] = field(default_factory=dict)
    policy_hash: str = ""
    policy_schema_version: int = 0
    opens_at: int = 0
    valid_until: int | None = None

    @property
    def v60(self) -> bool:
        return (int(self.policy_schema_version or 0) >= 60
                or bool(self.policy_hash) or bool(self.policy))

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL_VOTE_STATES

    @property
    def capability(self) -> str:
        return str(self.intent.get("capability") or "")


@dataclass(frozen=True)
class Ballot:
    vote_id: str
    user_id: int
    option_ids: tuple[int, ...]
    update_order: int
    updated_at: int

    @property
    def retracted(self) -> bool:
        return not self.option_ids

    @property
    def choice(self) -> int | None:
        if self.retracted:
            return None
        return int(self.option_ids[0])


@dataclass(frozen=True)
class BallotOutcome:
    """Typed result of one atomic ballot write decision."""

    accepted: bool
    reason: str = ""
    user_id: int = 0
    update_order: int = 0
    first_cast: bool = False
    retracted: bool = False
    duplicate: bool = False
    choice: int | None = None


@dataclass(frozen=True)
class ModerationRule:
    rule_id: str
    vote_id: str
    order_id: str
    grant_id: str
    chat_id: int
    target_user_id: int
    cadence: int
    state: str
    activated_at: int
    expires_at: int
    #: Formal message-kind filter (empty = all messages by the target).
    match_media: str = ""
    seen_count: int = 0
    matched_count: int = 0
    last_message_id: int | None = None
    failure_reason: str = ""


@dataclass(frozen=True)
class CheckoutSession:
    session_id: str
    user_id: int
    chat_id: int
    product_key: str
    state: str
    proposal_text: str = ""
    intent: Mapping[str, Any] = field(default_factory=dict)
    missing: tuple[str, ...] = ()
    preview: Mapping[str, Any] = field(default_factory=dict)
    question: str = ""
    order_id: str = ""
    prompt_message_id: int | None = None
    expires_at: int = 0
    created_at: int = 0
    updated_at: int = 0
    revision: int = 1
    #: Telegram forum topic the checkout was opened in.  ``None`` is the real
    #: non-forum/General scope, so recovery never crosses topics.  Existing
    #: legacy rows keep NULL; they are not backfilled to a concrete topic.
    thread_id: int | None = None


# ── DDL (v55; additive only) ───────────────────────────────────────────────
SHOP_VOTES_DDL = """
CREATE TABLE IF NOT EXISTS shop_votes (
    vote_id             TEXT PRIMARY KEY,
    kind                TEXT NOT NULL,
    order_id            TEXT NOT NULL,
    grant_id            TEXT NOT NULL,
    chat_id             INTEGER NOT NULL,
    scope_key           TEXT NOT NULL,
    buyer_user_id       INTEGER NOT NULL,
    revision            INTEGER NOT NULL,
    state               TEXT NOT NULL,
    intent_json         TEXT NOT NULL DEFAULT '{}',
    question            TEXT NOT NULL DEFAULT '',
    description         TEXT NOT NULL DEFAULT '',
    proposal_text       TEXT NOT NULL DEFAULT '',
    poll_id             TEXT,
    message_id          INTEGER,
    control_message_id  INTEGER,
    closes_at           INTEGER NOT NULL DEFAULT 0,
    created_at          INTEGER NOT NULL,
    updated_at          INTEGER NOT NULL,
    result_json         TEXT NOT NULL DEFAULT '{}',
    execution_ref       TEXT NOT NULL DEFAULT '',
    failure_reason      TEXT NOT NULL DEFAULT '',
    baseline_json       TEXT NOT NULL DEFAULT '{}',
    role_until          INTEGER,
    notification_json   TEXT NOT NULL DEFAULT '{}',
    notified_at         INTEGER,
    reminded_at         INTEGER,
    pinned_message_id   INTEGER,
    policy_json         TEXT NOT NULL DEFAULT '',
    policy_hash         TEXT NOT NULL DEFAULT '',
    policy_schema_version INTEGER NOT NULL DEFAULT 0,
    opens_at            INTEGER NOT NULL DEFAULT 0,
    valid_until         INTEGER
)
"""

SHOP_VOTE_BALLOTS_DDL = """
CREATE TABLE IF NOT EXISTS shop_vote_ballots (
    vote_id       TEXT NOT NULL,
    user_id       INTEGER NOT NULL,
    option_ids    TEXT NOT NULL DEFAULT '[]',
    update_order  INTEGER NOT NULL DEFAULT 0,
    updated_at    INTEGER NOT NULL,
    first_cast_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (vote_id, user_id)
)
"""

SHOP_VOTE_EVENTS_DDL = """
CREATE TABLE IF NOT EXISTS shop_vote_events (
    event_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    vote_id   TEXT NOT NULL,
    at        INTEGER NOT NULL,
    actor     TEXT NOT NULL DEFAULT '',
    action    TEXT NOT NULL,
    detail    TEXT NOT NULL DEFAULT ''
)
"""

SHOP_MODERATION_RULES_DDL = """
CREATE TABLE IF NOT EXISTS shop_moderation_rules (
    rule_id         TEXT PRIMARY KEY,
    vote_id         TEXT NOT NULL UNIQUE,
    order_id        TEXT NOT NULL,
    grant_id        TEXT NOT NULL,
    chat_id         INTEGER NOT NULL,
    target_user_id  INTEGER NOT NULL,
    cadence         INTEGER NOT NULL,
    state           TEXT NOT NULL,
    activated_at    INTEGER NOT NULL,
    expires_at      INTEGER NOT NULL,
    match_media     TEXT NOT NULL DEFAULT '',
    seen_count      INTEGER NOT NULL DEFAULT 0,
    matched_count   INTEGER NOT NULL DEFAULT 0,
    last_message_id INTEGER,
    failure_reason  TEXT NOT NULL DEFAULT ''
)
"""

SHOP_MODERATION_RULE_EVENTS_DDL = """
CREATE TABLE IF NOT EXISTS shop_moderation_rule_events (
    rule_id          TEXT NOT NULL,
    message_id       INTEGER NOT NULL,
    chat_id          INTEGER NOT NULL,
    target_user_id   INTEGER NOT NULL,
    media_group_id   TEXT NOT NULL DEFAULT '',
    media_kind       TEXT NOT NULL DEFAULT '',
    ordinal          INTEGER NOT NULL DEFAULT 0,
    matched          INTEGER NOT NULL DEFAULT 0,
    counted          INTEGER NOT NULL DEFAULT 0,
    state            TEXT NOT NULL DEFAULT 'seen',
    reason           TEXT NOT NULL DEFAULT '',
    retry_after_at   INTEGER NOT NULL DEFAULT 0,
    attempts         INTEGER NOT NULL DEFAULT 0,
    created_at       INTEGER NOT NULL,
    updated_at       INTEGER NOT NULL,
    PRIMARY KEY (rule_id, message_id)
)
"""

SHOP_MESSAGE_DELETIONS_DDL = """
CREATE TABLE IF NOT EXISTS shop_message_deletions (
    chat_id        INTEGER NOT NULL,
    message_id     INTEGER NOT NULL,
    state          TEXT NOT NULL DEFAULT 'pending',
    attempts       INTEGER NOT NULL DEFAULT 0,
    retry_after_at INTEGER NOT NULL DEFAULT 0,
    reason         TEXT NOT NULL DEFAULT '',
    result_json    TEXT NOT NULL DEFAULT '{}',
    updated_at     INTEGER NOT NULL,
    PRIMARY KEY (chat_id, message_id)
)
"""

SHOP_MESSAGE_DELETION_GROUNDS_DDL = """
CREATE TABLE IF NOT EXISTS shop_message_deletion_grounds (
    chat_id    INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    ground_key TEXT NOT NULL,
    rule_id    TEXT NOT NULL DEFAULT '',
    state      TEXT NOT NULL DEFAULT 'pending',
    reason     TEXT NOT NULL DEFAULT '',
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (chat_id, message_id, ground_key)
)
"""

SHOP_CHECKOUT_SESSIONS_DDL = """
CREATE TABLE IF NOT EXISTS shop_checkout_sessions (
    session_id    TEXT PRIMARY KEY,
    user_id       INTEGER NOT NULL,
    chat_id       INTEGER NOT NULL,
    product_key   TEXT NOT NULL,
    state         TEXT NOT NULL,
    proposal_text TEXT NOT NULL DEFAULT '',
    intent_json   TEXT NOT NULL DEFAULT '{}',
    missing_json  TEXT NOT NULL DEFAULT '[]',
    preview_json  TEXT NOT NULL DEFAULT '{}',
    question      TEXT NOT NULL DEFAULT '',
    order_id      TEXT NOT NULL DEFAULT '',
    prompt_message_id INTEGER,
    expires_at    INTEGER NOT NULL,
    created_at    INTEGER NOT NULL,
    updated_at    INTEGER NOT NULL,
    revision      INTEGER NOT NULL DEFAULT 1,
    thread_id     INTEGER
)
"""

#: Crash-safe notification outbox is intentionally absent: the only vote
#: notification is the native pin.  Legacy databases may still contain the
#: retired ``shop_vote_notifications`` table; nothing reads or writes it.


SHOP_VOTES_INDEX_DDL: tuple[str, ...] = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_votes_order_revision "
    "ON shop_votes(order_id, revision, kind)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_votes_poll "
    "ON shop_votes(poll_id) WHERE poll_id IS NOT NULL AND poll_id <> ''",
    "CREATE INDEX IF NOT EXISTS idx_shop_votes_due "
    "ON shop_votes(state, closes_at)",
    "CREATE INDEX IF NOT EXISTS idx_shop_votes_chat "
    "ON shop_votes(chat_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_shop_votes_role "
    "ON shop_votes(kind, state, role_until)",
    "CREATE INDEX IF NOT EXISTS idx_shop_vote_events_vote "
    "ON shop_vote_events(vote_id, event_id)",
    "CREATE INDEX IF NOT EXISTS idx_shop_moderation_rules_chat "
    "ON shop_moderation_rules(chat_id, state, target_user_id)",
    "CREATE INDEX IF NOT EXISTS idx_shop_moderation_rules_due "
    "ON shop_moderation_rules(state, expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_shop_rule_events_state "
    "ON shop_moderation_rule_events(state, chat_id, updated_at)",
    "CREATE INDEX IF NOT EXISTS idx_shop_rule_events_group "
    "ON shop_moderation_rule_events(rule_id, media_group_id)",
    "CREATE INDEX IF NOT EXISTS idx_shop_message_deletions_state "
    "ON shop_message_deletions(state, retry_after_at, updated_at)",
    "CREATE INDEX IF NOT EXISTS idx_shop_checkout_sessions_user "
    "ON shop_checkout_sessions(user_id, chat_id, state)",
    "CREATE INDEX IF NOT EXISTS idx_shop_checkout_sessions_due "
    "ON shop_checkout_sessions(state, expires_at)",
)

SHOP_VOTES_DDL_ALL: tuple[str, ...] = (
    SHOP_VOTES_DDL,
    SHOP_VOTE_BALLOTS_DDL,
    SHOP_VOTE_EVENTS_DDL,
    SHOP_MODERATION_RULES_DDL,
    SHOP_MODERATION_RULE_EVENTS_DDL,
    SHOP_MESSAGE_DELETIONS_DDL,
    SHOP_MESSAGE_DELETION_GROUNDS_DDL,
    SHOP_CHECKOUT_SESSIONS_DDL,
) + SHOP_VOTES_INDEX_DDL

#: v60 adaptive-policy triggers.  They are created only after the additive
#: columns exist (SQLite validates NEW/OLD column names at trigger creation).
#: The matrix in ``plans/reports/adaptive-voting-contracts-2026-12-04.md``
#: §5.1 is the contract for each guard; both INSERT-REPLACE and UPDATE-REPLACE
#: are stopped *before* SQLite resolves the conflict, so a v60 row is never the
#: victim and its ballots never become orphans.
SHOP_VOTE_POLICY_TRIGGERS: tuple[str, ...] = (
    """
CREATE TRIGGER IF NOT EXISTS shop_votes_policy_immutable
BEFORE UPDATE OF vote_id, policy_json, policy_hash,
                 policy_schema_version, intent_json, order_id, grant_id,
                 scope_key, buyer_user_id, chat_id, kind, revision
ON shop_votes
WHEN OLD.policy_json <> '' OR OLD.policy_hash <> ''
  OR OLD.policy_schema_version >= 60
  OR NEW.policy_json <> '' OR NEW.policy_hash <> ''
  OR NEW.policy_schema_version >= 60
BEGIN SELECT RAISE(ABORT, 'vote_policy_immutable'); END
""",
    """
CREATE TRIGGER IF NOT EXISTS shop_votes_timing_immutable
BEFORE UPDATE OF opens_at, closes_at, valid_until ON shop_votes
WHEN (OLD.policy_json <> '' OR OLD.policy_hash <> ''
      OR OLD.policy_schema_version >= 60) AND (
  OLD.state <> 'publishing'
  OR (NEW.opens_at <> OLD.opens_at AND OLD.opens_at > 0)
  OR (NEW.closes_at <> OLD.closes_at AND OLD.closes_at > 0)
  OR (NEW.valid_until IS NOT OLD.valid_until AND OLD.valid_until IS NOT NULL)
)
BEGIN SELECT RAISE(ABORT, 'vote_timing_immutable'); END
""",
    """
CREATE TRIGGER IF NOT EXISTS shop_votes_no_delete
BEFORE DELETE ON shop_votes
WHEN OLD.policy_json <> '' OR OLD.policy_hash <> ''
  OR OLD.policy_schema_version >= 60
BEGIN SELECT RAISE(ABORT, 'vote_policy_no_delete'); END
""",
    """
CREATE TRIGGER IF NOT EXISTS shop_votes_no_duplicate_insert
BEFORE INSERT ON shop_votes
WHEN EXISTS (
  SELECT 1 FROM shop_votes AS o
  WHERE (
        o.vote_id = NEW.vote_id
     OR (o.order_id = NEW.order_id AND o.revision = NEW.revision
         AND o.kind = NEW.kind)
     OR (NEW.poll_id IS NOT NULL AND NEW.poll_id <> ''
         AND o.poll_id = NEW.poll_id)
  )
  AND (
        NEW.policy_json <> '' OR NEW.policy_hash <> ''
     OR NEW.policy_schema_version >= 60
     OR o.policy_json <> '' OR o.policy_hash <> ''
     OR o.policy_schema_version >= 60
  )
)
BEGIN SELECT RAISE(ABORT, 'vote_duplicate_insert'); END
""",
    """
CREATE TRIGGER IF NOT EXISTS shop_votes_no_key_collision
BEFORE UPDATE OF vote_id, order_id, revision, kind, poll_id ON shop_votes
WHEN EXISTS (
  SELECT 1 FROM shop_votes AS o
  WHERE o.vote_id <> OLD.vote_id
    AND (
          o.vote_id = NEW.vote_id
       OR (o.order_id = NEW.order_id AND o.revision = NEW.revision
           AND o.kind = NEW.kind)
       OR (NEW.poll_id IS NOT NULL AND NEW.poll_id <> ''
           AND o.poll_id = NEW.poll_id)
    )
)
BEGIN SELECT RAISE(ABORT, 'vote_key_collision'); END
""",
    """
CREATE TRIGGER IF NOT EXISTS shop_votes_poll_id_immutable
BEFORE UPDATE OF poll_id ON shop_votes
WHEN NOT (
  NEW.poll_id IS OLD.poll_id
  OR (OLD.state = 'publishing'
      AND (OLD.poll_id IS NULL OR OLD.poll_id = '')
      AND NEW.poll_id IS NOT NULL AND NEW.poll_id <> '')
)
BEGIN SELECT RAISE(ABORT, 'vote_poll_id_immutable'); END
""",
)

SHOP_VOTES_SCHEMA_DDL_ALL: tuple[str, ...] = (
    SHOP_VOTES_DDL_ALL + SHOP_VOTE_POLICY_TRIGGERS)


#: Additive columns on ``shop_votes`` (adaptive voting r5/r60).  SQLite has no
#: ``ADD COLUMN IF NOT EXISTS``; the guard is ``PRAGMA table_info`` so repeated
#: ``ensure_schema`` calls are safe.  ``notification_json`` / ``notified_at`` /
#: ``reminded_at`` are legacy LP-VOTING-NOTIFY-01 columns kept only so existing
#: databases still upgrade; the native-pin runtime does not read or write them.
SHOP_VOTES_ADDITIVE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("notification_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("notified_at", "INTEGER"),
    ("reminded_at", "INTEGER"),
    ("pinned_message_id", "INTEGER"),
    ("policy_json", "TEXT NOT NULL DEFAULT ''"),
    ("policy_hash", "TEXT NOT NULL DEFAULT ''"),
    ("policy_schema_version", "INTEGER NOT NULL DEFAULT 0"),
    ("opens_at", "INTEGER NOT NULL DEFAULT 0"),
    ("valid_until", "INTEGER"),
)

SHOP_VOTE_BALLOT_ADDITIVE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("first_cast_at", "INTEGER NOT NULL DEFAULT 0"),
)

SHOP_MODERATION_RULE_ADDITIVE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("match_media", "TEXT NOT NULL DEFAULT ''"),
)

#: Additive forum-topic scope of a durable checkout session (F2).  Existing
#: rows stay NULL and are never backfilled to a concrete topic; the same
#: idempotent ``PRAGMA table_info`` guard upgrades an older database.
SHOP_CHECKOUT_SESSION_ADDITIVE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("thread_id", "INTEGER"),
)

_SHOP_VOTE_POLICY_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_shop_votes_valid_until "
    "ON shop_votes(state, valid_until)",
)


def _ensure_additive_columns(
        conn: sqlite3.Connection, table: str,
        columns: tuple[tuple[str, str], ...]) -> None:
    existing = {str(row[1]) for row in conn.execute(
        f"PRAGMA table_info({table})").fetchall()}
    for name, ddl in columns:
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Идемпотентно создать v55-таблицы и аддитивную v60-схему."""
    for statement in SHOP_VOTES_DDL_ALL:
        conn.execute(statement)
    _ensure_additive_columns(conn, SHOP_VOTES_TABLE,
                             SHOP_VOTES_ADDITIVE_COLUMNS)
    _ensure_additive_columns(conn, SHOP_VOTE_BALLOTS_TABLE,
                             SHOP_VOTE_BALLOT_ADDITIVE_COLUMNS)
    _ensure_additive_columns(conn, SHOP_MODERATION_RULES_TABLE,
                             SHOP_MODERATION_RULE_ADDITIVE_COLUMNS)
    _ensure_additive_columns(conn, SHOP_CHECKOUT_SESSIONS_TABLE,
                             SHOP_CHECKOUT_SESSION_ADDITIVE_COLUMNS)
    for statement in _SHOP_VOTE_POLICY_INDEX_DDL:
        conn.execute(statement)
    for statement in SHOP_VOTE_POLICY_TRIGGERS:
        conn.execute(statement)


_VOTE_COLUMNS = (
    "vote_id, kind, order_id, grant_id, chat_id, scope_key, buyer_user_id, "
    "revision, state, intent_json, question, description, proposal_text, "
    "poll_id, message_id, control_message_id, closes_at, created_at, "
    "updated_at, result_json, execution_ref, failure_reason, baseline_json, "
    "role_until, pinned_message_id, policy_json, policy_hash, "
    "policy_schema_version, opens_at, valid_until"
)


def _vote_from_row(row: sqlite3.Row) -> VoteRecord:
    return VoteRecord(
        vote_id=str(row["vote_id"]),
        kind=str(row["kind"]),
        order_id=str(row["order_id"]),
        grant_id=str(row["grant_id"]),
        chat_id=int(row["chat_id"]),
        scope_key=str(row["scope_key"]),
        buyer_user_id=int(row["buyer_user_id"]),
        revision=int(row["revision"]),
        state=str(row["state"]),
        intent=_loads(row["intent_json"], {}),
        question=str(row["question"] or ""),
        description=str(row["description"] or ""),
        proposal_text=str(row["proposal_text"] or ""),
        poll_id=str(row["poll_id"] or ""),
        message_id=(int(row["message_id"])
                    if row["message_id"] is not None else None),
        control_message_id=(int(row["control_message_id"])
                            if row["control_message_id"] is not None else None),
        closes_at=int(row["closes_at"] or 0),
        created_at=int(row["created_at"] or 0),
        updated_at=int(row["updated_at"] or 0),
        result=_loads(row["result_json"], {}),
        execution_ref=str(row["execution_ref"] or ""),
        failure_reason=str(row["failure_reason"] or ""),
        baseline=_loads(row["baseline_json"], {}),
        role_until=(int(row["role_until"])
                    if row["role_until"] is not None else None),
        pinned_message_id=(int(row["pinned_message_id"])
                           if row["pinned_message_id"] is not None else None),
        policy=_loads(row["policy_json"], {}),
        policy_hash=str(row["policy_hash"] or ""),
        policy_schema_version=int(row["policy_schema_version"] or 0),
        opens_at=int(row["opens_at"] or 0),
        valid_until=(int(row["valid_until"])
                     if row["valid_until"] is not None else None),
    )


def _epoch_stamp(value) -> int:
    if isinstance(value, datetime):
        return int(value.timestamp())
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


class ShopVoteStore:
    """Durable store голосований, правил и checkout-сеансов."""

    def __init__(self, db_path: str, *, timeout: float = 5.0,
                 now_fn=None, read_only: bool = False):
        self._lock = threading.RLock()
        self._read_lock = threading.RLock()
        self._tx_depth = 0
        self._now = now_fn or now_ts
        self._path = str(db_path)
        # ``isolation_level=None`` keeps sqlite3 in autocommit mode: every
        # explicit ``BEGIN IMMEDIATE`` below is the only write transaction, so
        # a stray INSERT can never leave an implicit write lock open.
        if read_only:
            uri = pathlib.Path(self._path).resolve().as_uri() + "?mode=ro&immutable=1"
            self._conn = sqlite3.connect(uri, uri=True, timeout=timeout,
                                         check_same_thread=False,
                                         isolation_level=None)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA query_only=ON")
            self._conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        else:
            self._conn = sqlite3.connect(self._path, timeout=timeout,
                                         check_same_thread=False,
                                         isolation_level=None)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        self._sql_statements = 0
        self._busy_retries = 0
        self._busy_wait_seconds = 0.0
        self._profile_sql = False
        self._recent_sql: list[str] = []
        self._spool_lock = threading.RLock()
        self._ballot_lock_retries = 0
        self._ballot_spooled = 0
        self._ballot_spool_drained = 0
        self._poll_closed_lock_retries = 0
        self._poll_closed_spooled = 0
        self._poll_closed_spool_drained = 0
        self._member_join_lock_retries = 0
        self._member_join_spooled = 0
        self._member_join_spool_drained = 0
        self._spool_corrupt = 0
        self._conn.set_trace_callback(self._trace_sql)
        if not read_only:
            with _write_gate.sync_write_guard(self._path):
                ensure_schema(self._conn)
                self._conn.commit()
        # Dedicated WAL read connection: readers never share the write RLock,
        # so a routing/peek read on the event loop does not wait for a blocked
        # ``BEGIN IMMEDIATE`` held by an off-loop write.  An in-memory DB has
        # no cross-connection visibility, so it keeps the old single-connection
        # read path (with the write lock) and stays correct for tests.
        self._read_conn = None
        if not read_only and not self._is_memory_db(self._path):
            try:
                self._read_conn = self._open_read_conn(self._path, timeout)
            except BaseException:
                self._conn.close()
                raise

    @staticmethod
    def _is_memory_db(path: str) -> bool:
        token = str(path or "").strip()
        return (not token or token == ":memory:"
                or token.startswith("file::memory:")
                or "mode=memory" in token)

    def _trace_sql(self, statement: str) -> None:
        self._sql_statements += 1
        if self._profile_sql:
            if len(self._recent_sql) >= 200:
                self._recent_sql.pop(0)
            self._recent_sql.append(str(statement))

    @property
    def sql_statement_count(self) -> int:
        return int(self._sql_statements)

    @property
    def busy_retry_count(self) -> int:
        return int(self._busy_retries)

    @property
    def busy_wait_seconds(self) -> float:
        return float(self._busy_wait_seconds)

    def set_sql_profiling(self, enabled: bool) -> None:
        self._profile_sql = bool(enabled)
        if not self._profile_sql:
            self._recent_sql = []

    def recent_sql(self) -> list[str]:
        return list(self._recent_sql)

    def metrics(self) -> dict[str, Any]:
        return {
            "sql_statements": self.sql_statement_count,
            "busy_retries": self.busy_retry_count,
            "busy_wait_seconds": self.busy_wait_seconds,
            "ballot_lock_retries": int(self._ballot_lock_retries),
            "ballot_spooled": int(self._ballot_spooled),
            "ballot_spool_drained": int(self._ballot_spool_drained),
            "poll_closed_lock_retries": int(
                self._poll_closed_lock_retries),
            "poll_closed_spooled": int(self._poll_closed_spooled),
            "poll_closed_spool_drained": int(
                self._poll_closed_spool_drained),
            "member_join_lock_retries": int(
                self._member_join_lock_retries),
            "member_join_spooled": int(self._member_join_spooled),
            "member_join_spool_drained": int(
                self._member_join_spool_drained),
            "spool_corrupt": int(self._spool_corrupt),
        }

    @staticmethod
    def _open_read_conn(path: str, timeout: float) -> sqlite3.Connection:
        conn = sqlite3.connect(path, timeout=timeout,
                               check_same_thread=False,
                               isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        return conn

    @contextlib.contextmanager
    def _read_ctx(self):
        """Serialized read cursor that never shares the write lock.

        For file-backed stores this is the dedicated WAL connection; readers
        proceed while the write connection is blocked in ``BEGIN IMMEDIATE``.
        For in-memory stores the write connection is the only one that can see
        the data, so the old lock-protected path is preserved.
        """
        if self._read_conn is None:
            with self._lock:
                yield self._conn
        else:
            with self._read_lock:
                yield self._read_conn

    def close(self) -> None:
        with self._lock:
            self._conn.close()
            if self._read_conn is not None:
                # Wait for an in-flight read on the dedicated connection; the
                # read lock is never acquired together with the write lock on
                # the read path, so this cannot deadlock the read worker.
                with self._read_lock:
                    self._read_conn.close()
                    self._read_conn = None

    async def run_async(self, op: str, *args, **kwargs):
        """Run a blocking store operation off the event loop.

        The vote/session store uses its own SQLite connection.  A blocked
        ``BEGIN IMMEDIATE`` must not freeze the Direct turn or prevent the
        lock-holder's coroutine from running.  Reads are safe to offload too:
        they use the dedicated WAL read connection.
        """
        return await asyncio.to_thread(getattr(self, op), *args, **kwargs)

    @contextlib.contextmanager
    def atomic(self, *, lock_attempts: int | None = None,
               lock_wait_ms: int | None = None):
        """One exclusive write transaction.

        Writes are serialized through the shared single-writer gate for this
        SQLite file (same as ``DatabaseService.write_transaction``) and this
        store's re-entrant lock/explicit ``BEGIN IMMEDIATE``.

        ``lock_attempts``/``lock_wait_ms`` let durability-owned callers (ballot
        and closed-update spooling) detect lock contention once, durably
        spool the received update, and retry outside SQLite's busy handler;
        replay uses a non-blocking lock probe so a long external lock never
        freezes a worker tick per spool file.  The connection's configured
        busy_timeout is restored unchanged on exit.
        """
        with _write_gate.sync_write_guard(self._path):
            with self._lock:
                if self._tx_depth:
                    self._tx_depth += 1
                    try:
                        yield self
                    finally:
                        self._tx_depth -= 1
                    return
                max_attempts = max(1, int(
                    BEGIN_LOCK_ATTEMPTS if lock_attempts is None
                    else lock_attempts))
                previous_busy: int | None = None
                if lock_wait_ms is not None:
                    row = self._conn.execute("PRAGMA busy_timeout").fetchone()
                    previous_busy = (int(row[0]) if row is not None
                                     else int(BUSY_TIMEOUT_MS))
                    self._conn.execute(
                        f"PRAGMA busy_timeout={max(0, int(lock_wait_ms))}")
                try:
                    attempt = 0
                    while True:
                        attempt += 1
                        try:
                            self._conn.execute("BEGIN IMMEDIATE")
                            break
                        except sqlite3.OperationalError as exc:
                            if not _write_gate.is_locked_error(exc):
                                raise
                            if attempt >= max_attempts:
                                if max_attempts > 1:
                                    _write_gate.note_lock_exhausted(
                                        "shop_votes", "begin_immediate",
                                        attempt, exc, log=logger)
                                    logger.warning(
                                        "[shop-vote-store] begin immediate "
                                        "failed | attempt=%d | "
                                        "busy_timeout_ms=%d | error=%s",
                                        attempt, BUSY_TIMEOUT_MS, exc)
                                raise
                            # A competing writer held the lock past SQLite's
                            # busy timeout. Bounded backoff only; durability
                            # callers use lock_attempts=1 and own the outer
                            # retry.
                            self._busy_retries += 1
                            delay = BEGIN_LOCK_BACKOFF_SECONDS[
                                min(attempt - 1,
                                    len(BEGIN_LOCK_BACKOFF_SECONDS) - 1)]
                            self._busy_wait_seconds += float(delay)
                            if max_attempts > 1:
                                _write_gate.note_lock_retry()
                            time.sleep(delay)
                    self._tx_depth = 1
                    try:
                        yield self
                    except BaseException:
                        self._conn.rollback()
                        raise
                    else:
                        self._conn.commit()
                    finally:
                        self._tx_depth = 0
                finally:
                    if previous_busy is not None:
                        try:
                            self._conn.execute(
                                f"PRAGMA busy_timeout={previous_busy}")
                        except Exception:      # noqa: BLE001 — best effort
                            pass

    # ── votes ──────────────────────────────────────────────────────────
    def create(self, vote: VoteRecord) -> bool:
        """Insert one fixation row; ``True`` only for the winning insert.

        Legacy duplicates keep ``INSERT OR IGNORE`` semantics.  A v60
        duplicate is stopped by ``shop_votes_no_duplicate_insert`` before
        REPLACE conflict resolution; that abort is the store's "already
        exists" signal, never a crash that could orphan ballots.
        """
        with self.atomic():
            try:
                cursor = self._conn.execute(
                    f"INSERT OR IGNORE INTO {SHOP_VOTES_TABLE} "
                    f"({_VOTE_COLUMNS}) VALUES (" + ",".join("?" * 30) + ")",
                    (vote.vote_id, vote.kind, vote.order_id, vote.grant_id,
                     int(vote.chat_id), vote.scope_key, int(vote.buyer_user_id),
                     int(vote.revision), vote.state, _json(dict(vote.intent)),
                     vote.question, vote.description, vote.proposal_text,
                     vote.poll_id or None, vote.message_id,
                     vote.control_message_id, int(vote.closes_at),
                     int(vote.created_at), int(vote.updated_at),
                     _json(dict(vote.result)), vote.execution_ref,
                     vote.failure_reason, _json(dict(vote.baseline)),
                     vote.role_until, vote.pinned_message_id,
                     (_json(dict(vote.policy)) if vote.policy else ""),
                     str(vote.policy_hash or ""),
                     int(vote.policy_schema_version or 0),
                     int(vote.opens_at or 0), vote.valid_until))
            except sqlite3.IntegrityError as exc:
                if "vote_duplicate_insert" in str(exc):
                    return False
                raise
            return int(cursor.rowcount or 0) > 0

    def get(self, vote_id: str) -> VoteRecord | None:
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
        return _vote_from_row(row) if row is not None else None

    def find_by_order(self, order_id: str, revision: int,
                      kind: str) -> VoteRecord | None:
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE order_id=? AND revision=? AND kind=?",
                (str(order_id), int(revision), str(kind))).fetchone()
        return _vote_from_row(row) if row is not None else None

    def find_by_poll(self, poll_id: str) -> VoteRecord | None:
        if not poll_id:
            return None
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE poll_id=?", (str(poll_id),)).fetchone()
        return _vote_from_row(row) if row is not None else None

    def load_verified_policy(self, vote: VoteRecord) -> dict | None:
        """Return the frozen v60 record only when its condition hash holds.

        ``None`` means legacy (no policy) or tampered/unreadable v60; callers
        fail closed.  Linkage (order/grant/proposal) is checked against the
        durable row/order separately.
        """
        from services import shop_vote_conditions as conditions
        document = vote.policy
        if not isinstance(document, Mapping) or not document:
            return None
        if str(document.get("policy_id") or "") != str(vote.policy_hash or ""):
            return None
        if not conditions.verify_policy(document):
            return None
        return dict(document)

    def due_validity(self, now: int, *, limit: int = 20) -> list[VoteRecord]:
        """Rejected/approved rows whose proposal validity has elapsed."""
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE state IN (?,?) AND valid_until IS NOT NULL "
                "AND valid_until <= ? ORDER BY valid_until LIMIT ?",
                (VOTE_APPROVED, VOTE_FINALIZING, int(now),
                 int(limit))).fetchall()
        return [_vote_from_row(row) for row in rows]

    def mark_published(self, vote_id: str, *, poll_id: str, message_id: int,
                       closes_at: int,
                       control_message_id: int | None = None,
                       opens_at: int | None = None,
                       valid_until: int | None = None) -> bool:
        """publishing → open (CAS): только победитель публикует poll.

        v60 verifies the stored fixation record *before* the CAS; a tampered
        or mismatched hash never publishes.  ``mark_published`` does not write
        policy columns: it only first-sets ``poll_id`` and the timing fields,
        which the v60 triggers make immutable afterwards.
        """
        from services import shop_vote_conditions as conditions
        with self.atomic():
            row = self._conn.execute(
                f"SELECT policy_json, policy_hash, opens_at, closes_at, "
                f"valid_until FROM {SHOP_VOTES_TABLE} WHERE vote_id=?",
                (str(vote_id),)).fetchone()
            if row is None:
                return False
            raw_policy = str(row["policy_json"] or "")
            stored_hash = str(row["policy_hash"] or "")
            if (raw_policy and raw_policy not in ("", "{}")) or stored_hash:
                document = _loads(raw_policy, {})
                if (not conditions.verify_policy(document)
                        or str(document.get("policy_id") or "") != stored_hash):
                    return False
            first_open = (int(opens_at)
                          if opens_at is not None else int(row["opens_at"] or 0))
            first_valid = (valid_until if valid_until is not None
                           else row["valid_until"])
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET state=?, poll_id=?, "
                "message_id=?, control_message_id=COALESCE(?, "
                "control_message_id), opens_at=?, closes_at=?, valid_until=?, "
                "updated_at=? WHERE vote_id=? AND state=?",
                (VOTE_OPEN, str(poll_id), int(message_id),
                 (int(control_message_id)
                  if control_message_id is not None else None),
                 int(first_open), int(closes_at),
                 (int(first_valid) if first_valid is not None else None),
                 self._now(), str(vote_id), VOTE_PUBLISHING))
            return int(cursor.rowcount or 0) > 0

    def set_control_message(self, vote_id: str, message_id: int) -> bool:
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET control_message_id=?, "
                "updated_at=? WHERE vote_id=?",
                (int(message_id), self._now(), str(vote_id)))
            return int(cursor.rowcount or 0) > 0

    def _write_poll_closed_tx(self, vote_id: str, *, native_total: int,
                              native_options: Sequence[int] | None = None
                              ) -> bool:
        row = self._conn.execute(
            f"SELECT state, result_json FROM {SHOP_VOTES_TABLE} "
            "WHERE vote_id=?", (str(vote_id),)).fetchone()
        if row is None:
            return False
        if str(row["state"]) not in (VOTE_OPEN, VOTE_FINALIZING):
            return False
        result = _loads(row["result_json"], {})
        if not isinstance(result, dict):
            result = {}
        result["closed"] = True
        result["native_total"] = int(native_total)
        normalized = _normalize_option_counts(native_options)
        if normalized is not None:
            result["native_options"] = normalized
        cursor = self._conn.execute(
            f"UPDATE {SHOP_VOTES_TABLE} SET result_json=?, updated_at=? "
            "WHERE vote_id=?",
            (_json(result), self._now(), str(vote_id)))
        return int(cursor.rowcount or 0) > 0

    def record_poll_closed(self, vote_id: str, *, native_total: int,
                           native_options: Sequence[int] | None = None
                           ) -> bool:
        """Запомнить достоверный closed update нативного опроса.

        ``open_period`` закрывает опрос на стороне Telegram; если к дедлайну
        ``stopPoll`` уже не может вернуть Poll, сохранённый итог остаётся
        единственным достоверным источником ``total_voter_count`` и
        (для оценки неопределённости по потерянным голосам) распределения
        голосов по вариантам.
        """
        with self.atomic():
            return self._write_poll_closed_tx(
                vote_id, native_total=int(native_total),
                native_options=native_options)

    def _record_poll_closed_update_tx(
            self, poll_id: str, *, native_total: int,
            native_options: Sequence[int] | None = None,
            lock_wait_ms: int | None = None) -> bool:
        with self.atomic(lock_attempts=1, lock_wait_ms=lock_wait_ms):
            row = self._conn.execute(
                f"SELECT vote_id FROM {SHOP_VOTES_TABLE} WHERE poll_id=?",
                (str(poll_id),)).fetchone()
            if row is None:
                return False
            return self._write_poll_closed_tx(
                str(row["vote_id"]), native_total=int(native_total),
                native_options=native_options)

    def record_poll_closed_update(
            self, poll_id: str, *, native_total: int,
            native_options: Sequence[int] | None = None,
            received_at: int | None = None,
            retry_on_lock: bool = True,
            spool_on_lock: bool = True,
            lock_wait_ms: int | None = None) -> bool:
        """Durably persist a Telegram closed-poll snapshot off the loop.

        Mirrors ballot intake: the update is durably spooled before waiting
        for SQLite (write-ahead), the original receipt instant is preserved,
        and replay before tally/finalize applies it exactly once.
        """
        poll = str(poll_id or "")
        if not poll:
            return False
        moment = int(received_at if received_at is not None else self._now())
        normalized = _normalize_option_counts(native_options)
        payload = {
            "kind": "poll_closed", "poll_id": poll,
            "native_total": int(native_total), "received_at": moment,
        }
        if normalized is not None:
            payload["native_options"] = normalized
        return bool(self._spooled_write(
            payload,
            lambda: self._record_poll_closed_update_tx(
                poll, native_total=int(native_total),
                native_options=normalized, lock_wait_ms=lock_wait_ms),
            retry_on_lock=retry_on_lock, spool_on_lock=spool_on_lock,
            lock_wait_ms=lock_wait_ms))

    # ── public result delivery (one durable outbox row inside result_json) ──
    def claim_public_result(self, vote_id: str, *, token: str, now: int,
                            lease_seconds: int = 180) -> dict | None:
        """Atomically claim the single public result message for a vote.

        The vote row already owns the terminal (effect) state; the result
        message is a separate delivery fact.  A claim is a compare-and-set on
        ``result_json.public_result`` so two concurrent workers (or a restart
        replay) never publish the same result twice.  A stale ``sending``
        lease may be retried; a fresh one is refused.
        """
        with self.atomic():
            row = self._conn.execute(
                f"SELECT result_json FROM {SHOP_VOTES_TABLE} WHERE vote_id=?",
                (str(vote_id),)).fetchone()
            if row is None:
                return None
            result = _loads(row["result_json"], {})
            if not isinstance(result, dict):
                result = {}
            marker = result.get("public_result")
            if not isinstance(marker, dict):
                marker = {}
            state = str(marker.get("state") or "")
            if state == "sent":
                return None
            claimed_at = _as_int(marker.get("claimed_at")) or 0
            if state == "sending" and claimed_at + int(lease_seconds) > int(now):
                return None
            next_at = _as_int(marker.get("next_at")) or 0
            if state == "pending" and next_at > int(now):
                return None
            attempts = int(marker.get("attempts") or 0) + 1
            marker.pop("next_at", None)
            marker.update({"state": "sending", "token": str(token),
                           "claimed_at": int(now), "attempts": attempts})
            result["public_result"] = marker
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET result_json=?, updated_at=? "
                "WHERE vote_id=?",
                (_json(result), self._now(), str(vote_id)))
            if int(cursor.rowcount or 0) <= 0:
                return None
            return {"attempt": attempts, "facts": dict(result)}

    def complete_public_result(self, vote_id: str, *, token: str,
                               message_id: int | None, now: int) -> bool:
        """Mark the claimed result as delivered (idempotent CAS by token)."""
        with self.atomic():
            row = self._conn.execute(
                f"SELECT result_json FROM {SHOP_VOTES_TABLE} WHERE vote_id=?",
                (str(vote_id),)).fetchone()
            if row is None:
                return False
            result = _loads(row["result_json"], {})
            if not isinstance(result, dict):
                result = {}
            marker = result.get("public_result")
            if not isinstance(marker, dict):
                return False
            if str(marker.get("token") or "") != str(token):
                return False
            marker.update({"state": "sent", "sent_at": int(now),
                           "message_id": (int(message_id)
                                          if message_id is not None else None)})
            # Track which durable effect state the delivered public message
            # actually describes.  A later deferred->applied transition can
            # then edit exactly this message once instead of leaving stale
            # "waiting execution" text or editing on duplicate events.
            marker["presented_effect_state"] = str(
                result.get("effect_state") or "")
            marker["presented_effect_ref"] = str(
                result.get("effect_ref") or "")[:200]
            marker.pop("last_error", None)
            marker.pop("next_at", None)
            result["public_result"] = marker
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET result_json=?, updated_at=? "
                "WHERE vote_id=?",
                (_json(result), self._now(), str(vote_id)))
            return int(cursor.rowcount or 0) > 0

    def mark_public_result_presented(
            self, vote_id: str, *, effect_state: str,
            effect_ref: str = "", now: int | None = None) -> bool:
        """Record the effect state already shown by the sent result message.

        Used by the durable public-result edit seam after editing the original
        message in place.  Only the public_result marker is touched; other
        result_json facts (including concurrent deferred_applied updates) are
        preserved by the read-modify-write transaction.
        """
        with self.atomic():
            row = self._conn.execute(
                f"SELECT result_json FROM {SHOP_VOTES_TABLE} WHERE vote_id=?",
                (str(vote_id),)).fetchone()
            if row is None:
                return False
            result = _loads(row["result_json"], {})
            if not isinstance(result, dict):
                result = {}
            marker = result.get("public_result")
            if not isinstance(marker, dict):
                return False
            if str(marker.get("state") or "") != "sent":
                return False
            marker["presented_effect_state"] = str(effect_state or "")
            marker["presented_effect_ref"] = str(effect_ref or "")[:200]
            marker["presented_at"] = int(
                now if now is not None else self._now())
            result["public_result"] = marker
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET result_json=?, updated_at=? "
                "WHERE vote_id=?",
                (_json(result), self._now(), str(vote_id)))
            return int(cursor.rowcount or 0) > 0

    def fail_public_result(self, vote_id: str, *, token: str, reason: str,
                           now: int, retry_in: int = 60) -> bool:
        """Release a claim after an honest send failure; retry later."""
        with self.atomic():
            row = self._conn.execute(
                f"SELECT result_json FROM {SHOP_VOTES_TABLE} WHERE vote_id=?",
                (str(vote_id),)).fetchone()
            if row is None:
                return False
            result = _loads(row["result_json"], {})
            if not isinstance(result, dict):
                result = {}
            marker = result.get("public_result")
            if not isinstance(marker, dict):
                return False
            if str(marker.get("token") or "") != str(token):
                return False
            marker.update({"state": "pending",
                           "next_at": int(now) + max(0, int(retry_in)),
                           "last_error": str(reason)[:200]})
            marker.pop("token", None)
            marker.pop("claimed_at", None)
            result["public_result"] = marker
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET result_json=?, updated_at=? "
                "WHERE vote_id=?",
                (_json(result), self._now(), str(vote_id)))
            return int(cursor.rowcount or 0) > 0

    # ── durable poll cleanup (unpin) outbox ────────────────────────────
    def ensure_poll_cleanup_pending(self, vote_id: str) -> bool:
        """Persist the cleanup obligation before calling Telegram unpin."""
        with self.atomic():
            row = self._conn.execute(
                f"SELECT state, result_json FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
            if row is None:
                return False
            if str(row["state"]) not in TERMINAL_VOTE_STATES:
                return False
            result = _loads(row["result_json"], {})
            if not isinstance(result, dict):
                result = {}
            if isinstance(result.get("poll_cleanup"), dict):
                return True
            result["poll_cleanup"] = {
                "state": "pending", "attempts": 0, "next_at": 0}
            self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET result_json=? "
                "WHERE vote_id=?",
                (_json(result), str(vote_id)))
            return True

    def claim_poll_cleanup(self, vote_id: str, *, token: str, now: int,
                           lease_seconds: int = 120) -> dict | None:
        with self.atomic():
            row = self._conn.execute(
                f"SELECT result_json FROM {SHOP_VOTES_TABLE} WHERE vote_id=?",
                (str(vote_id),)).fetchone()
            if row is None:
                return None
            result = _loads(row["result_json"], {})
            if not isinstance(result, dict):
                result = {}
            marker = result.get("poll_cleanup")
            if not isinstance(marker, dict):
                return None
            state = str(marker.get("state") or "pending")
            if state == "failed":
                return None
            if state == "sending":
                claimed = int(marker.get("claimed_at") or 0)
                if claimed + int(lease_seconds) > int(now):
                    return None
            elif state == "pending":
                if int(marker.get("next_at") or 0) > int(now):
                    return None
            else:
                return None
            attempts = int(marker.get("attempts") or 0) + 1
            marker.update({
                "state": "sending", "token": str(token),
                "claimed_at": int(now), "attempts": attempts,
            })
            marker.pop("next_at", None)
            result["poll_cleanup"] = marker
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET result_json=?, updated_at=? "
                "WHERE vote_id=?", (_json(result), self._now(), str(vote_id)))
            if int(cursor.rowcount or 0) <= 0:
                return None
            return {"attempt": attempts, "marker": dict(marker)}

    def complete_poll_cleanup(self, vote_id: str, *, token: str,
                              now: int, outcome: str = "unpinned") -> bool:
        with self.atomic():
            row = self._conn.execute(
                f"SELECT result_json FROM {SHOP_VOTES_TABLE} WHERE vote_id=?",
                (str(vote_id),)).fetchone()
            if row is None:
                return False
            result = _loads(row["result_json"], {})
            if not isinstance(result, dict):
                result = {}
            marker = result.get("poll_cleanup")
            if not isinstance(marker, dict):
                return False
            if str(marker.get("token") or "") != str(token):
                return False
            # Remove the pending marker on completion; the durable audit is
            # the vote event, so periodic scans never re-read completed rows.
            result.pop("poll_cleanup", None)
            result["poll_cleanup_done_at"] = int(now)
            result["poll_cleanup_outcome"] = str(outcome or "unpinned")[:64]
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET result_json=? WHERE vote_id=?",
                (_json(result), str(vote_id)))
            return int(cursor.rowcount or 0) > 0

    def fail_poll_cleanup(self, vote_id: str, *, token: str, reason: str,
                          now: int, retry_in: int = 60,
                          terminal: bool = False) -> bool:
        with self.atomic():
            row = self._conn.execute(
                f"SELECT result_json FROM {SHOP_VOTES_TABLE} WHERE vote_id=?",
                (str(vote_id),)).fetchone()
            if row is None:
                return False
            result = _loads(row["result_json"], {})
            if not isinstance(result, dict):
                result = {}
            marker = result.get("poll_cleanup")
            if not isinstance(marker, dict):
                return False
            if str(marker.get("token") or "") != str(token):
                return False
            marker.update({
                "state": ("failed" if terminal else "pending"),
                "last_error": str(reason or "")[:200],
            })
            marker.pop("token", None)
            marker.pop("claimed_at", None)
            if terminal:
                marker.pop("next_at", None)
            else:
                marker["next_at"] = int(now) + max(0, int(retry_in))
            result["poll_cleanup"] = marker
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET result_json=? WHERE vote_id=?",
                (_json(result), str(vote_id)))
            return int(cursor.rowcount or 0) > 0

    def pending_poll_cleanups(self, now: int, *,
                              limit: int = 20) -> list[VoteRecord]:
        placeholders = ",".join("?" * len(TERMINAL_VOTE_STATES))
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                f"WHERE state IN ({placeholders}) "
                "AND result_json LIKE '%\"poll_cleanup\"%' "
                "ORDER BY updated_at LIMIT ?",
                (*sorted(TERMINAL_VOTE_STATES),
                 int(max(1, limit)))).fetchall()
        out: list[VoteRecord] = []
        for row in rows:
            vote = _vote_from_row(row)
            marker = (vote.result or {}).get("poll_cleanup")
            if not isinstance(marker, dict):
                continue
            state = str(marker.get("state") or "")
            if state == "sending":
                if int(marker.get("claimed_at") or 0) + 120 > int(now):
                    continue
            elif state == "pending":
                if int(marker.get("next_at") or 0) > int(now):
                    continue
            else:
                continue
            out.append(vote)
        return out

    def pending_public_results(self, now: int, *,
                               limit: int = 20) -> list[VoteRecord]:
        """Terminal votes whose public result is not yet confirmed sent.

        Rows marked ``pending`` respect ``next_at``; an expired ``sending``
        lease is returned for recovery.  Legacy rows without a marker are not
        swept, so enabling this never republishes old vote history.
        """
        placeholders = ",".join("?" * len(TERMINAL_VOTE_STATES))
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                f"WHERE state IN ({placeholders}) "
                "AND result_json LIKE '%\"public_result\"%' "
                "ORDER BY updated_at LIMIT ?",
                (*sorted(TERMINAL_VOTE_STATES),
                 int(max(1, limit)))).fetchall()
        out: list[VoteRecord] = []
        for row in rows:
            vote = _vote_from_row(row)
            marker = (vote.result or {}).get("public_result")
            if not isinstance(marker, dict):
                continue
            state = str(marker.get("state") or "")
            if state == "sent":
                continue
            if state == "sending":
                claimed_at = _as_int(marker.get("claimed_at")) or 0
                if claimed_at + 180 > int(now):
                    continue
            elif state == "pending":
                if (_as_int(marker.get("next_at")) or 0) > int(now):
                    continue
            else:
                continue
            out.append(vote)
        return out

    def pending_periodic_results(self, *, limit: int = 20
                                 ) -> list[VoteRecord]:
        """Terminal periodic votes whose directive was not yet confirmed.

        These rows are the crash window between the terminal ``executed``
        marker and directive creation in older data.  The idempotency key on
        the directive makes the repair exactly-once.
        """
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE state=? "
                "AND result_json LIKE '%\"effect_periodic\":true%' "
                "AND result_json LIKE '%\"effect_state\":\"pending\"%' "
                "ORDER BY updated_at LIMIT ?",
                (VOTE_EXECUTED, int(max(1, limit)))).fetchall()
        return [_vote_from_row(row) for row in rows]

    def resolve_pending_periodic(
            self, vote_id: str, *, result: Mapping[str, Any],
            execution_ref: str | None = None,
            lease_seconds: int = 180) -> dict[str, Any]:
        """Resolve one terminal periodic row using the CURRENT marker.

        The public-result marker is read inside the same transaction as the
        effect-state CAS.  A stale caller snapshot must never overwrite a
        marker that a publisher already claimed or completed:

        * ``busy`` — an active ``sending`` lease owns delivery; defer;
        * ``sent_edit`` — already sent with a message_id; preserve it and let
          the caller edit exactly that message;
        * ``sent_missing_message_id`` — sent but no message id; update the
          effect fields, never silently send a second message;
        * ``pending_send`` — unclaimed/pending; write the final marker for one
          normal claim/send.
        """
        with self.atomic():
            row = self._conn.execute(
                f"SELECT result_json FROM {SHOP_VOTES_TABLE} WHERE vote_id=?",
                (str(vote_id),)).fetchone()
            if row is None:
                return {"status": PERIODIC_RESOLVE_MISSING}
            current = _loads(row["result_json"], {})
            if not isinstance(current, dict):
                current = {}
            if str(current.get("effect_state") or "") != "pending":
                return {"status": PERIODIC_RESOLVE_ALREADY,
                        "result": current}
            marker = current.get("public_result")
            marker = dict(marker) if isinstance(marker, Mapping) else {}
            marker_state = str(marker.get("state") or "")
            now = self._now()
            if marker_state == "sending":
                claimed_at = _as_int(marker.get("claimed_at")) or 0
                if claimed_at + int(lease_seconds) > int(now):
                    return {"status": PERIODIC_RESOLVE_BUSY,
                            "result": current}
            final = dict(result)
            # Never trust a stale caller marker over the current row.
            if marker_state == "sent":
                final["public_result"] = marker
                status = (PERIODIC_RESOLVE_SENT_EDIT
                          if _as_int(marker.get("message_id")) is not None
                          else PERIODIC_RESOLVE_SENT_MISSING_ID)
            else:
                marker.update({"state": "pending"})
                marker.pop("token", None)
                marker.pop("claimed_at", None)
                final["public_result"] = marker
                status = PERIODIC_RESOLVE_PENDING_SEND
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET state=?, result_json=?, "
                "execution_ref=?, updated_at=? "
                "WHERE vote_id=? AND state=? "
                "AND result_json LIKE '%\"effect_state\":\"pending\"%'",
                (VOTE_EXECUTED, _json(final),
                 str(execution_ref or "")[:200], now,
                 str(vote_id), VOTE_EXECUTED))
            if int(cursor.rowcount or 0) <= 0:
                latest = self._conn.execute(
                    f"SELECT result_json FROM {SHOP_VOTES_TABLE} "
                    "WHERE vote_id=?", (str(vote_id),)).fetchone()
                latest_result = (_loads(latest["result_json"], {})
                                 if latest is not None else {})
                return {"status": PERIODIC_RESOLVE_ALREADY,
                        "result": latest_result}
            return {"status": status, "result": final, "marker": marker}

    def transition(self, vote_id: str, *, expected: Iterable[str],
                   state: str, result: Mapping[str, Any] | None = None,
                   failure_reason: str | None = None,
                   execution_ref: str | None = None,
                   baseline: Mapping[str, Any] | None = None,
                   role_until: int | None = None) -> bool:
        """CAS-переход; True — этот вызов и есть победитель."""
        expected = tuple(str(item) for item in expected)
        if not expected:
            return False
        placeholders = ",".join("?" * len(expected))
        sets = ["state=?", "updated_at=?"]
        params: list[Any] = [str(state), self._now()]
        if result is not None:
            sets.append("result_json=?")
            params.append(_json(dict(result)))
        if failure_reason is not None:
            sets.append("failure_reason=?")
            params.append(str(failure_reason)[:200])
        if execution_ref is not None:
            sets.append("execution_ref=?")
            params.append(str(execution_ref)[:200])
        if baseline is not None:
            sets.append("baseline_json=?")
            params.append(_json(dict(baseline)))
        if role_until is not None:
            sets.append("role_until=?")
            params.append(int(role_until))
        params.extend([str(vote_id), *expected])
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET {', '.join(sets)} "
                f"WHERE vote_id=? AND state IN ({placeholders})", params)
            return int(cursor.rowcount or 0) > 0

    def due(self, now: int, *, limit: int = 20) -> list[VoteRecord]:
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE state=? AND closes_at>0 AND closes_at<=? "
                "ORDER BY closes_at LIMIT ?",
                (VOTE_OPEN, int(now), int(limit))).fetchall()
        return [_vote_from_row(row) for row in rows]

    def publishing_stale(self, now: int, *, limit: int = 20) -> list[VoteRecord]:
        """Записи, застрявшие в publishing (публикация не подтверждена)."""
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE state=? AND created_at<=? ORDER BY created_at LIMIT ?",
                (VOTE_PUBLISHING, int(now), int(limit))).fetchall()
        return [_vote_from_row(row) for row in rows]

    def _stale_by_state(self, state: str, older_than: int, *,
                        limit: int) -> list[VoteRecord]:
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE state=? AND updated_at<=? ORDER BY updated_at LIMIT ?",
                (str(state), int(older_than), int(limit))).fetchall()
        return [_vote_from_row(row) for row in rows]

    def stale_finalizing(self, older_than: int, *,
                         limit: int = 20) -> list[VoteRecord]:
        return self._stale_by_state(VOTE_FINALIZING, older_than, limit=limit)

    def stale_approved(self, older_than: int, *,
                       limit: int = 20) -> list[VoteRecord]:
        return self._stale_by_state(VOTE_APPROVED, older_than, limit=limit)

    def stale_executing(self, older_than: int, *,
                        limit: int = 20) -> list[VoteRecord]:
        return self._stale_by_state(VOTE_EXECUTING, older_than, limit=limit)

    def roles_due(self, now: int, *, limit: int = 20) -> list[VoteRecord]:
        """Исполненные роли личности с истёкшим сроком."""
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE kind=? AND state=? AND role_until IS NOT NULL "
                "AND role_until<=? ORDER BY role_until LIMIT ?",
                (KIND_PERSONALITY, VOTE_EXECUTED, int(now),
                 int(limit))).fetchall()
        return [_vote_from_row(row) for row in rows]

    def open_for_scope(self, scope_key: str) -> list[VoteRecord]:
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE scope_key=? AND state IN (?,?,?)",
                (str(scope_key), VOTE_PUBLISHING, VOTE_OPEN,
                 VOTE_FINALIZING)).fetchall()
        return [_vote_from_row(row) for row in rows]

    def list_for_order(self, order_id: str) -> list[VoteRecord]:
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE order_id=? ORDER BY revision",
                (str(order_id),)).fetchall()
        return [_vote_from_row(row) for row in rows]

    def latest_for_orders(
            self, order_ids: Sequence[str]) -> dict[str, VoteRecord]:
        """Latest durable vote record per order (any state), one batch read.

        Ordering by revision means the last row seen per ``order_id`` is the
        same ``list_for_order(...)[-1]`` the single-order path selects.
        """
        ids = [str(item) for item in order_ids if str(item)]
        if not ids:
            return {}
        out: dict[str, VoteRecord] = {}
        with self._read_ctx() as conn:
            for start in range(0, len(ids), 400):
                chunk = ids[start:start + 400]
                placeholders = ",".join("?" * len(chunk))
                rows = conn.execute(
                    f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                    f"WHERE order_id IN ({placeholders}) "
                    "ORDER BY order_id, revision",
                    tuple(chunk)).fetchall()
                for row in rows:
                    vote = _vote_from_row(row)
                    out[vote.order_id] = vote
        return out

    def latest_terminal_votes(
            self, order_ids: Sequence[str], *,
            states: Sequence[str] | None = None
    ) -> dict[str, VoteRecord]:
        """Batch latest terminal vote per order (one bounded query/page).

        Replaces per-order ``list_for_order`` calls during reconciliation.
        Ordering by revision means the last row seen per ``order_id`` is the
        same ``terminal[-1]`` the single-order path selects.
        """
        ids = [str(item) for item in order_ids if str(item)]
        if not ids:
            return {}
        state_values = [str(item) for item in (
            states or TERMINAL_VOTE_STATES)]
        if not state_values:
            return {}
        placeholders_states = ",".join("?" * len(state_values))
        out: dict[str, VoteRecord] = {}
        with self._read_ctx() as conn:
            for start in range(0, len(ids), 400):
                chunk = ids[start:start + 400]
                placeholders = ",".join("?" * len(chunk))
                rows = conn.execute(
                    f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                    f"WHERE order_id IN ({placeholders}) "
                    f"AND state IN ({placeholders_states}) "
                    "ORDER BY order_id, revision",
                    (*chunk, *state_values)).fetchall()
                for row in rows:
                    vote = _vote_from_row(row)
                    out[vote.order_id] = vote
        return out

    def history_for_chat(self, chat_id: int) -> list[dict]:
        """Read-only projection истории голосований чата для профиля.

        Не второй store и не новая таблица: тот же ``shop_votes`` с
        ``LEFT JOIN shop_vote_ballots``. ``recorded`` — бюллетени с непустым
        выбором (retracted/пустые не считаются); ``first_cast_at`` —
        ``MIN(updated_at)`` по всем бюллетеням, включая legacy ``0``
        (вызывающий профиль обязан исключить нулевое/неизвестное время).
        """
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT v.vote_id, v.created_at, v.closes_at, v.state, "
                "v.intent_json, "
                "SUM(CASE WHEN b.option_ids IS NOT NULL "
                "AND b.option_ids NOT IN ('[]', '') THEN 1 ELSE 0 END) "
                "AS recorded, "
                "MIN(COALESCE(NULLIF(b.first_cast_at, 0), "
                "b.updated_at)) AS first_cast_at "
                f"FROM {SHOP_VOTES_TABLE} v "
                f"LEFT JOIN {SHOP_VOTE_BALLOTS_TABLE} b "
                "ON b.vote_id = v.vote_id "
                "WHERE v.chat_id=? GROUP BY v.vote_id "
                "ORDER BY v.created_at, v.vote_id",
                (int(chat_id),)).fetchall()
        return [dict(row) for row in rows]

    def target_votes(self, chat_id: int, target_user_id: int, *,
                     capabilities: Sequence[str] | None = None
                     ) -> list[VoteRecord]:
        """All votes for one target in one chat (no whole-chat last row).

        Filtering is by the saved ``intent.target_user_id`` and moderation
        action; ordering uses creation/update sequence plus revision so later
        events for the same target can be compared without scanning message
        history or picking another participant's vote.
        """
        try:
            target = int(target_user_id)
        except (TypeError, ValueError):
            return []
        wanted = {str(item) for item in (
            capabilities or ("mute", "unmute"))}
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE chat_id=? AND kind=? "
                "ORDER BY created_at, updated_at, revision, vote_id",
                (int(chat_id), KIND_MODERATION)).fetchall()
        out: list[VoteRecord] = []
        for row in rows:
            vote = _vote_from_row(row)
            intent = vote.intent if isinstance(vote.intent, Mapping) else {}
            try:
                saved_target = int(intent.get("target_user_id"))
            except (TypeError, ValueError):
                continue
            if saved_target != target:
                continue
            saved_capability = str(
                intent.get("capability") or intent.get("action") or "")
            if saved_capability not in wanted:
                continue
            out.append(vote)
        return out

    def open_for_scope_all(self, *, limit: int = 10) -> list[VoteRecord]:
        """Открытые предложения по всем областям (для проверки stop)."""
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE state IN (?,?,?) ORDER BY created_at LIMIT ?",
                (VOTE_PUBLISHING, VOTE_OPEN, VOTE_FINALIZING,
                 int(limit))).fetchall()
        return [_vote_from_row(row) for row in rows]

    def open_all(self, *, chat_id: int | None = None) -> list[VoteRecord]:
        """Every open/finalizing vote for the admin view (no sample cap).

        Still only the three non-terminal states; closed decisions live in
        ``admin_history_page``.  ``chat_id`` narrows the admin scope; ``None``
        is the explicit global view.
        """
        sql = (f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
               "WHERE state IN (?,?,?)")
        params: list[Any] = [VOTE_PUBLISHING, VOTE_OPEN, VOTE_FINALIZING]
        if chat_id is not None:
            sql += " AND chat_id=?"
            params.append(int(chat_id))
        sql += " ORDER BY created_at, vote_id"
        with self._read_ctx() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [_vote_from_row(row) for row in rows]

    def admin_history_page(
        self, *, chat_id: int | None = None, user_id: int | None = None,
        action: str | None = None, state: str | None = None,
        since: int | None = None, until: int | None = None,
        query: str = "", limit: int = 25, offset: int = 0,
    ) -> tuple[list[VoteRecord], int]:
        """One admin history page plus the total row count.

        Filters are server-side (chat/initiator-or-target/action/state/time).
        Free-text search runs over the stored proposal wording in Python
        because SQLite ``lower()`` is ASCII-only; pagination still uses the
        full filtered set, so old decisions are never hidden by a cap.
        ``limit`` is one presentation page (1..200), ``offset`` reaches every
        older row.
        """
        page = max(1, min(int(limit or 25), 200))
        start = max(0, int(offset or 0))
        where: list[str] = []
        params: list[Any] = []
        if chat_id is not None:
            where.append("chat_id=?")
            params.append(int(chat_id))
        if user_id is not None:
            where.append(
                "(buyer_user_id=? OR CAST(json_extract("
                "intent_json, '$.target_user_id') AS INTEGER)=?)")
            params.extend([int(user_id), int(user_id)])
        if state:
            where.append("state=?")
            params.append(str(state))
        canonical = timer_action_of(action) if action else ""
        if canonical:
            aliases = [canonical] + [
                raw for raw, target in _CAPABILITY_TO_TIMER.items()
                if target == canonical
            ]
            marks = ",".join("?" * len(set(aliases)))
            where.append(
                "json_extract(intent_json, '$.capability') IN ("
                + marks + ")")
            params.extend(sorted(set(aliases)))
        if since is not None:
            where.append("created_at>=?")
            params.append(int(since))
        if until is not None:
            where.append("created_at<=?")
            params.append(int(until))
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        wanted = " ".join(str(query or "").split()).casefold()
        with self._read_ctx() as conn:
            if wanted:
                text_rows = conn.execute(
                    "SELECT vote_id, proposal_text, question, intent_json "
                    f"FROM {SHOP_VOTES_TABLE}{clause} "
                    "ORDER BY created_at DESC, vote_id DESC",
                    tuple(params)).fetchall()
                matched: list[str] = []
                for row in text_rows:
                    intent = _loads(row["intent_json"], {})
                    label = ""
                    if isinstance(intent, Mapping):
                        label = str(intent.get("target_label") or "")
                    haystack = " ".join((
                        str(row["proposal_text"] or ""),
                        str(row["question"] or ""),
                        label,
                    )).casefold()
                    if wanted in haystack:
                        matched.append(str(row["vote_id"]))
                total = len(matched)
                ids = matched[start:start + page]
                if not ids:
                    return [], total
                marks = ",".join("?" * len(ids))
                rows = conn.execute(
                    f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                    f"WHERE vote_id IN ({marks}) "
                    "ORDER BY created_at DESC, vote_id DESC",
                    tuple(ids)).fetchall()
                return [_vote_from_row(row) for row in rows], total
            total_row = conn.execute(
                f"SELECT COUNT(*) AS n FROM {SHOP_VOTES_TABLE}{clause}",
                tuple(params)).fetchone()
            total = int(total_row["n"] if total_row is not None else 0)
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE}{clause} "
                "ORDER BY created_at DESC, vote_id DESC LIMIT ? OFFSET ?",
                tuple(params) + (page, start)).fetchall()
        return [_vote_from_row(row) for row in rows], total

    # ── ballots ────────────────────────────────────────────────────────
    @staticmethod
    def _is_locked_error(exc: BaseException) -> bool:
        text = str(exc or "").lower()
        return "database is locked" in text or "database table is locked" in text \
            or "database is busy" in text

    def _ballot_spool_dir(self) -> pathlib.Path | None:
        if self._is_memory_db(self._path):
            return None
        return pathlib.Path(str(self._path) + ".vote_spool")

    def _write_spool_entry(self, payload: dict[str, Any]
                           ) -> pathlib.Path | None:
        directory = self._ballot_spool_dir()
        if directory is None:
            return None
        if isinstance(payload.get("user_id"), bool):
            return None
        temp: pathlib.Path | None = None
        try:
            with self._spool_lock:
                created_directory = not directory.exists()
                directory.mkdir(parents=True, exist_ok=True)
                if created_directory:
                    _fsync_directory(directory.parent)
                name = f"{time.time_ns()}_{uuid.uuid4().hex}.json"
                target = directory / name
                temp = directory / (name + ".tmp")
                data = json.dumps(payload, ensure_ascii=False,
                                  sort_keys=True, separators=(",", ":"))
                with open(temp, "w", encoding="utf-8") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp, target)
                temp = None
                _fsync_directory(directory)
            return target
        except Exception:      # noqa: BLE001 — fallback is DB write
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except Exception:      # noqa: BLE001
                    pass
            logger.warning("[shop-vote-store] spool write failed — "
                           "will retry DB write", exc_info=True)
            return None

    def _spool_ballot(self, payload: dict[str, Any]
                      ) -> pathlib.Path | None:
        """Durably spool one received PollAnswer on write contention.

        The write is performed only after SQLite reports the lock conflict;
        the original receipt timestamp is already captured in ``payload`` so
        the retry/replay preserves deadline semantics.  A clean write path
        creates no file and increments no spool counter.
        """
        path = self._write_spool_entry(payload)
        if path is not None:
            self._ballot_spooled += 1
        return path

    def _spool_poll_closed(self, payload: dict[str, Any]
                           ) -> pathlib.Path | None:
        path = self._write_spool_entry(payload)
        if path is not None:
            self._poll_closed_spooled += 1
        return path

    def _remove_spooled_ballot(self, path: pathlib.Path | None) -> None:
        if path is None:
            return
        try:
            with self._spool_lock:
                path.unlink(missing_ok=True)
                parent = path.parent
                try:
                    _fsync_directory(parent)
                except OSError:
                    pass
                try:
                    parent.rmdir()
                    _fsync_directory(parent.parent)
                except OSError:
                    pass
        except Exception:      # noqa: BLE001 — replay is idempotent
            logger.warning("[shop-vote-store] spool cleanup failed",
                           exc_info=True)

    def _quarantine_spool_entry(self, path: pathlib.Path) -> None:
        """Move an unreadable spool entry aside without blocking finalize.

        A corrupt file cannot prove any received ballot/closed total; leaving
        it as ``*.json`` would permanently block tallies.  Renaming it keeps
        diagnostic evidence while removing it from the pending count.
        """
        try:
            with self._spool_lock:
                target = path.with_name(path.name + ".corrupt")
                if target.exists():
                    target = path.with_name(
                        f"{path.name}.corrupt.{uuid.uuid4().hex}")
                os.replace(path, target)
            try:
                _fsync_directory(path.parent)
            except OSError:
                pass
            self._spool_corrupt += 1
            logger.warning("[shop-vote-store] spool entry quarantined "
                           "| file=%s | target=%s", path.name, target.name)
        except Exception:      # noqa: BLE001 — last resort keeps finalize alive
            logger.warning("[shop-vote-store] corrupt spool quarantine failed",
                           exc_info=True)
            try:
                path.unlink(missing_ok=True)
                self._spool_corrupt += 1
            except Exception:      # noqa: BLE001
                pass

    def _spooled_write(self, payload: dict[str, Any], tx, *,
                       retry_on_lock: bool = True,
                       spool_on_lock: bool = True,
                       lock_wait_ms: int | None = None):
        """Run one write transaction with write-ahead durable spooling.

        A received vote/closed-poll update is durably spooled (file + parent
        directory fsync) BEFORE the SQLite transaction can wait on a lock or
        block, so a crash/abrupt shutdown anywhere before commit cannot lose
        an already-acknowledged Telegram update.  On success the spool entry
        is removed; on restart the replay applies it exactly once.  Replay
        passes ``retry_on_lock=False, spool_on_lock=False, lock_wait_ms=0``
        so it never creates a duplicate spool file or waits on a held lock.
        """
        kind = str(payload.get("kind") or "ballot")
        spool_path: pathlib.Path | None = None
        lock_contended = False
        if spool_on_lock:
            spool_path = self._write_spool_entry(payload)
            if spool_path is None:
                # Disk spool unavailable: the DB transaction remains the
                # durability boundary; never return success without it.
                logger.warning(
                    "[shop-vote-store] %s write-ahead spool unavailable — "
                    "DB write must succeed for durability", kind)
        attempt = 0
        while True:
            attempt += 1
            try:
                outcome = tx()
            except sqlite3.OperationalError as exc:
                if not self._is_locked_error(exc):
                    self._remove_spooled_ballot(spool_path)
                    raise
                if spool_on_lock:
                    if not lock_contended:
                        lock_contended = True
                        if spool_path is not None:
                            if kind == "poll_closed":
                                self._poll_closed_spooled += 1
                            elif kind == "member_join":
                                self._member_join_spooled += 1
                            else:
                                self._ballot_spooled += 1
                    if spool_path is None:
                        if kind == "poll_closed":
                            spool_path = self._spool_poll_closed(payload)
                        elif kind == "member_join":
                            spool_path = self._write_spool_entry(payload)
                            if spool_path is not None:
                                self._member_join_spooled += 1
                        else:
                            spool_path = self._spool_ballot(payload)
                if not retry_on_lock:
                    raise
                if kind == "poll_closed":
                    self._poll_closed_lock_retries += 1
                elif kind == "member_join":
                    self._member_join_lock_retries += 1
                else:
                    self._ballot_lock_retries += 1
                delay = min(0.05 * (2 ** min(attempt - 1, 4)), 0.5)
                logger.warning(
                    "[shop-vote-store] %s persistence waiting for sqlite "
                    "lock | attempt=%d | busy_timeout_ms=%d | wait_ms=%.1f | "
                    "error=%s", kind, attempt, BUSY_TIMEOUT_MS,
                    delay * 1000.0, exc)
                time.sleep(delay)
                continue
            if spool_path is not None:
                self._remove_spooled_ballot(spool_path)
                if lock_contended:
                    if kind == "poll_closed":
                        self._poll_closed_spool_drained += 1
                    elif kind == "member_join":
                        self._member_join_spool_drained += 1
                    else:
                        self._ballot_spool_drained += 1
            return outcome

    def _record_ballot_open_result_tx(
            self, vote_id: str, user_id: int, options: list[int], *,
            update_order: int, moment: int,
            lock_wait_ms: int | None = None) -> BallotOutcome:
        """One transactional ballot decision (caller wraps lock retry/spool)."""
        uid = int(user_id)
        order_value = int(update_order)
        with self.atomic(lock_attempts=1, lock_wait_ms=lock_wait_ms):
            vote_row = self._conn.execute(
                f"SELECT state, closes_at FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
            if vote_row is None:
                return BallotOutcome(False, "unknown_vote", uid, order_value)
            if str(vote_row["state"]) != VOTE_OPEN:
                return BallotOutcome(
                    False, "vote_closed", uid, order_value,
                    choice=(options[0] if options else None))
            closes_at = int(vote_row["closes_at"] or 0)
            row = self._conn.execute(
                f"SELECT option_ids, update_order, updated_at, first_cast_at "
                f"FROM {SHOP_VOTE_BALLOTS_TABLE} "
                "WHERE vote_id=? AND user_id=?",
                (str(vote_id), uid)).fetchone()
            existing_options: list[int] | None = None
            existing_updated = 0
            first_cast = int(moment)
            first_cast_known = False
            if row is not None:
                loaded = _loads(row["option_ids"], [])
                existing_options = [int(item) for item in loaded
                                    if isinstance(item, int)]
                existing_updated = int(row["updated_at"] or 0)
                first_cast = int(row["first_cast_at"] or 0)
                first_cast_known = first_cast > 0
                if int(row["update_order"] or 0) > order_value:
                    return BallotOutcome(
                        False, "stale_update", uid, order_value,
                        first_cast=first_cast_known,
                        retracted=not existing_options,
                        choice=(existing_options[0]
                                if existing_options else None))
                if existing_options == options:
                    # Exact duplicate delivery: accepted, counted once, and
                    # the durable timestamps stay untouched.
                    return BallotOutcome(
                        True, "repeat_update", uid, order_value,
                        first_cast=first_cast_known,
                        retracted=not options, duplicate=True,
                        choice=(options[0] if options else None))
                if (closes_at > 0 and moment > closes_at
                        and existing_updated > 0
                        and existing_updated <= closes_at):
                    # A valid in-period ballot cannot be overwritten by a
                    # late change after the deadline.
                    return BallotOutcome(
                        False, "late_change", uid, order_value,
                        first_cast=True,
                        retracted=not existing_options,
                        choice=(existing_options[0]
                                if existing_options else None))
            if row is not None and first_cast <= 0 and options:
                first_cast = int(moment)
            first_cast_now = bool(
                options and (not first_cast_known or
                             (row is not None and int(row["first_cast_at"] or 0) <= 0)))
            if row is None:
                self._conn.execute(
                    f"INSERT INTO {SHOP_VOTE_BALLOTS_TABLE} "
                    "(vote_id, user_id, option_ids, update_order, updated_at, "
                    "first_cast_at) VALUES (?,?,?,?,?,?)",
                    (str(vote_id), uid, _json(options), order_value,
                     moment, first_cast))
            else:
                self._conn.execute(
                    f"UPDATE {SHOP_VOTE_BALLOTS_TABLE} SET "
                    "option_ids=?, update_order=?, updated_at=?, "
                    "first_cast_at=? WHERE vote_id=? AND user_id=?",
                    (_json(options), order_value, moment, first_cast,
                     str(vote_id), uid))
            return BallotOutcome(
                True,
                ("retracted" if not options else
                 ("accepted" if row is None else "changed")),
                uid, order_value,
                first_cast=first_cast_now,
                retracted=not options, duplicate=False,
                choice=(options[0] if options else None))

    def record_ballot_open_result(
            self, vote_id: str, user_id: int, option_ids: Iterable[int], *,
            update_order: int = 0, update_id: int = 0,
            received_at: int | None = None,
            retry_on_lock: bool = True,
            spool_on_lock: bool = True,
            lock_wait_ms: int | None = None) -> BallotOutcome:
        """Atomic state check + ballot decision with typo-safe recovery.

        * One transaction checks ``state='open'`` and writes the ballot, so a
          ballot cannot slip in after ``open→finalizing`` and the finalization
          boundary is atomic.
        * A duplicate delivery of the same choice is a no-op (never creates a
          second vote and never moves an in-period ballot past ``closes_at``).
        * Stale ``update_order`` and late changes after the deadline are
          refused without destroying the valid in-period ballot.
        * On SQLite lock contention the received answer is durably spooled
          (same DB directory) before retrying, so a killed worker does not
          drop a confirmed Telegram poll_answer; the original receipt instant
          is preserved for the deadline tally. Busy timeout is not inflated.
        """
        del update_id
        options = [int(item) for item in option_ids if int(item) in (0, 1)]
        uid = int(user_id)
        order_value = int(update_order)
        moment = int(received_at if received_at is not None else self._now())
        payload = {
            "kind": "ballot",
            "vote_id": str(vote_id), "user_id": uid,
            "option_ids": options, "update_order": order_value,
            "received_at": moment,
        }
        return self._spooled_write(
            payload,
            lambda: self._record_ballot_open_result_tx(
                str(vote_id), uid, options,
                update_order=order_value, moment=moment,
                lock_wait_ms=lock_wait_ms),
            retry_on_lock=retry_on_lock, spool_on_lock=spool_on_lock,
            lock_wait_ms=lock_wait_ms)

    def record_ballot(self, vote_id: str, user_id: int,
                      option_ids: Iterable[int], *,
                      update_order: int = 0,
                      received_at: int | None = None,
                      retry_on_lock: bool = True,
                      spool_on_lock: bool = True,
                      lock_wait_ms: int | None = None) -> bool:
        """UPSERT голоса; повтор/поздний update не перетирает свежий.

        Preserved boolean API for existing callers. Unlike the previous
        implementation, an identical duplicate is a no-op (does not move
        ``updated_at`` past the period boundary), stale/late changes keep the
        valid in-period ballot, and a SQLite lock is retried without dropping
        the answer or inflating busy_timeout.
        """
        options = [int(item) for item in option_ids if int(item) in (0, 1)]
        uid = int(user_id)
        order_value = int(update_order)
        moment = int(received_at if received_at is not None else self._now())
        payload = {
            "kind": "ballot",
            "vote_id": str(vote_id), "user_id": uid,
            "option_ids": options, "update_order": order_value,
            "received_at": moment, "legacy_unchecked": True,
        }

        def _tx() -> bool:
            with self.atomic(lock_attempts=1, lock_wait_ms=lock_wait_ms):
                row = self._conn.execute(
                    f"SELECT option_ids, update_order, updated_at, "
                    f"first_cast_at FROM {SHOP_VOTE_BALLOTS_TABLE} "
                    "WHERE vote_id=? AND user_id=?",
                    (str(vote_id), uid)).fetchone()
                if row is not None and int(
                        row["update_order"] or 0) > order_value:
                    return False
                if row is not None:
                    loaded = _loads(row["option_ids"], [])
                    existing = [int(item) for item in loaded
                                if isinstance(item, int)]
                    if existing == options:
                        return True  # duplicate: preserve timestamps
                    existing_updated = int(row["updated_at"] or 0)
                    closes_at_row = self._conn.execute(
                        f"SELECT closes_at FROM {SHOP_VOTES_TABLE} "
                        "WHERE vote_id=?", (str(vote_id),)).fetchone()
                    closes_at = (
                        int(closes_at_row["closes_at"] or 0)
                        if closes_at_row is not None else 0)
                    if (closes_at > 0 and moment > closes_at
                            and existing_updated > 0
                            and existing_updated <= closes_at):
                        return False  # late change keeps in-period row
                first_cast = (int(row["first_cast_at"] or 0)
                              if row is not None else int(moment))
                if row is not None and first_cast <= 0 and options:
                    first_cast = int(moment)
                if row is None:
                    self._conn.execute(
                        f"INSERT INTO {SHOP_VOTE_BALLOTS_TABLE} "
                        "(vote_id, user_id, option_ids, update_order, "
                        "updated_at, first_cast_at) VALUES (?,?,?,?,?,?)",
                        (str(vote_id), uid, _json(options),
                         order_value, moment, first_cast))
                else:
                    self._conn.execute(
                        f"UPDATE {SHOP_VOTE_BALLOTS_TABLE} SET "
                        "option_ids=?, update_order=?, updated_at=?, "
                        "first_cast_at=? WHERE vote_id=? AND user_id=?",
                        (_json(options), order_value, moment, first_cast,
                         str(vote_id), uid))
                return True

        return self._spooled_write(
            payload, _tx, retry_on_lock=retry_on_lock,
            spool_on_lock=spool_on_lock, lock_wait_ms=lock_wait_ms)

    def record_ballot_open(self, vote_id: str, user_id: int,
                           option_ids: Iterable[int], *,
                           update_order: int = 0,
                           received_at: int | None = None,
                           retry_on_lock: bool = True) -> bool:
        """Atomic ``state='open'`` check plus UPSERT (boolean compatibility)."""
        return self.record_ballot_open_result(
            vote_id, user_id, option_ids,
            update_order=update_order, received_at=received_at,
            retry_on_lock=retry_on_lock).accepted

    def flush_ballot_spool(self, *, limit: int = 50) -> dict[str, int]:
        """Replay durable ballots and closed-poll updates spooled on lock loss.

        Called by the existing vote lifecycle worker before finalization so a
        delayed but effectively-received update is applied exactly once before
        tally/deadline rules run.  Replay is idempotent, never creates a
        duplicate spool entry, uses a non-blocking lock probe so an external
        writer cannot freeze the tick, and quarantines corrupt files instead
        of blocking every tally forever.
        """
        directory = self._ballot_spool_dir()
        result = {"drained": 0, "remaining": 0, "retries": 0, "corrupt": 0}
        if directory is None or not directory.is_dir():
            return result
        files: list[pathlib.Path]
        try:
            with self._spool_lock:
                files = sorted(
                    [p for p in directory.iterdir() if p.is_file()
                     and p.name.endswith(".json")])
        except Exception:      # noqa: BLE001
            logger.warning("[shop-vote-store] vote spool scan failed",
                           exc_info=True)
            return result
        processed = 0
        for path in files:
            if processed >= max(1, int(limit)):
                break
            processed += 1
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("spool entry must be an object")
            except Exception:      # noqa: BLE001 — corrupt file quarantined
                self._quarantine_spool_entry(path)
                result["corrupt"] += 1
                continue
            kind = str(data.get("kind") or "ballot")
            if kind == "member_join":
                try:
                    chat_id = int(data.get("chat_id"))
                    user_id = int(data.get("user_id"))
                    joined_at = int(data.get("joined_at"))
                    if chat_id == 0 or user_id <= 0:
                        raise ValueError("invalid member_join")
                except (TypeError, ValueError):
                    self._quarantine_spool_entry(path)
                    result["corrupt"] += 1
                    continue
                try:
                    self.record_member_join(
                        chat_id, user_id, joined_at,
                        retry_on_lock=False, spool_on_lock=False,
                        lock_wait_ms=0)
                    self._remove_spooled_ballot(path)
                    self._member_join_spool_drained += 1
                    result["drained"] += 1
                except sqlite3.OperationalError as exc:
                    if not self._is_locked_error(exc):
                        raise
                    result["retries"] += 1
                    break
                continue
            if kind == "poll_closed":
                try:
                    poll_id = str(data.get("poll_id") or "")
                    native_total = int(data.get("native_total"))
                    native_options = data.get("native_options")
                    received_at = int(data.get("received_at") or time.time())
                    if not poll_id:
                        raise ValueError("missing poll_id")
                except (TypeError, ValueError):
                    self._quarantine_spool_entry(path)
                    result["corrupt"] += 1
                    continue
                try:
                    self.record_poll_closed_update(
                        poll_id, native_total=native_total,
                        native_options=native_options,
                        received_at=received_at, retry_on_lock=False,
                        spool_on_lock=False, lock_wait_ms=0)
                    self._remove_spooled_ballot(path)
                    self._poll_closed_spool_drained += 1
                    result["drained"] += 1
                except sqlite3.OperationalError as exc:
                    if not self._is_locked_error(exc):
                        raise
                    result["retries"] += 1
                    break
                continue
            if kind != "ballot":
                self._quarantine_spool_entry(path)
                result["corrupt"] += 1
                continue
            try:
                vote_id = str(data.get("vote_id") or "")
                user_id = int(data.get("user_id"))
                options = [int(item) for item in (data.get("option_ids") or [])
                           if int(item) in (0, 1)]
                update_order = int(data.get("update_order") or 0)
                received_at = int(data.get("received_at") or time.time())
                if not vote_id:
                    raise ValueError("missing vote_id")
            except (TypeError, ValueError):
                self._quarantine_spool_entry(path)
                result["corrupt"] += 1
                continue
            try:
                if data.get("legacy_unchecked"):
                    self.record_ballot(
                        vote_id, user_id, options,
                        update_order=update_order, received_at=received_at,
                        retry_on_lock=False, spool_on_lock=False,
                        lock_wait_ms=0)
                else:
                    self.record_ballot_open_result(
                        vote_id, user_id, options,
                        update_order=update_order, received_at=received_at,
                        retry_on_lock=False, spool_on_lock=False,
                        lock_wait_ms=0)
                self._remove_spooled_ballot(path)
                self._ballot_spool_drained += 1
                result["drained"] += 1
            except sqlite3.OperationalError as exc:
                if not self._is_locked_error(exc):
                    raise
                result["retries"] += 1
                # The write lock is global: leave all remaining durable
                # entries for the next tick instead of retrying every file.
                break
        try:
            with self._spool_lock:
                result["remaining"] = sum(
                    1 for p in directory.iterdir() if p.is_file()
                    and p.name.endswith(".json"))
        except Exception:      # noqa: BLE001
            pass
        return result

    def ballots(self, vote_id: str) -> list[Ballot]:
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT * FROM {SHOP_VOTE_BALLOTS_TABLE} WHERE vote_id=? "
                "ORDER BY user_id", (str(vote_id),)).fetchall()
        out: list[Ballot] = []
        for row in rows:
            options = _loads(row["option_ids"], [])
            out.append(Ballot(
                vote_id=str(row["vote_id"]), user_id=int(row["user_id"]),
                option_ids=tuple(int(item) for item in options
                                 if isinstance(item, int)),
                update_order=int(row["update_order"] or 0),
                updated_at=int(row["updated_at"] or 0)))
        return out

    # ── events (audit) ─────────────────────────────────────────────────
    def record_event(self, vote_id: str, action: str, *,
                     actor: str = "", detail: str = "") -> None:
        with self.atomic():
            self._conn.execute(
                f"INSERT INTO {SHOP_VOTE_EVENTS_TABLE} "
                "(vote_id, at, actor, action, detail) VALUES (?,?,?,?,?)",
                (str(vote_id), self._now(), str(actor)[:64], str(action)[:64],
                 str(detail)[:500]))

    def events(self, vote_id: str) -> list[dict]:
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT * FROM {SHOP_VOTE_EVENTS_TABLE} WHERE vote_id=? "
                "ORDER BY event_id", (str(vote_id),)).fetchall()
        return [dict(row) for row in rows]

    def _record_member_join_tx(self, chat_id: int, user_id: int,
                               moment: int, *,
                               lock_wait_ms: int | None = None) -> bool:
        detail = f"user={int(user_id)};joined_at={int(moment)}"
        with self.atomic(lock_attempts=1, lock_wait_ms=lock_wait_ms):
            rows = self._conn.execute(
                f"SELECT vote_id FROM {SHOP_VOTES_TABLE} "
                "WHERE chat_id=? AND state IN (?,?)",
                (int(chat_id), VOTE_OPEN, VOTE_FINALIZING)).fetchall()
            recorded = False
            for row in rows:
                vote_id = str(row["vote_id"])
                cursor = self._conn.execute(
                    f"INSERT INTO {SHOP_VOTE_EVENTS_TABLE} "
                    "(vote_id, at, actor, action, detail) "
                    "SELECT ?,?,?,?,? WHERE NOT EXISTS ("
                    f" SELECT 1 FROM {SHOP_VOTE_EVENTS_TABLE} "
                    " WHERE vote_id=? AND action='member_joined' "
                    " AND detail=?)",
                    (vote_id, int(moment), "transport", "member_joined",
                     detail, vote_id, detail))
                if int(cursor.rowcount or 0) > 0:
                    recorded = True
            return recorded

    def record_member_join(self, chat_id: int, user_id: int,
                           at: int | None = None, *,
                           retry_on_lock: bool = True,
                           spool_on_lock: bool = True,
                           lock_wait_ms: int | None = None) -> bool:
        """Persist durable join evidence for active chat votes off-loop.

        The frozen eligibility policy excludes a ballot whose author joined
        the chat after ``opens_at``.  The event is stored in the existing vote
        event stream (no new table/schema).  Write-ahead durable spooling
        means a locked DB never loses the fact: the entry is replayed by the
        existing vote worker before tally/finalize.
        """
        uid = int(user_id)
        moment = int(at if at is not None else self._now())
        if uid <= 0 or int(chat_id or 0) == 0:
            return False
        payload = {
            "kind": "member_join",
            "chat_id": int(chat_id),
            "user_id": uid,
            "joined_at": int(moment),
        }
        return bool(self._spooled_write(
            payload,
            lambda: self._record_member_join_tx(
                int(chat_id), uid, moment, lock_wait_ms=lock_wait_ms),
            retry_on_lock=retry_on_lock,
            spool_on_lock=spool_on_lock,
            lock_wait_ms=lock_wait_ms))

    def mark_pinned(self, vote_id: str, *, pinned_message_id: int) -> bool:
        """Record the confirmed pin of this vote's poll (idempotent)."""
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET "
                "pinned_message_id=COALESCE(pinned_message_id, ?) "
                "WHERE vote_id=?", (int(pinned_message_id), str(vote_id)))
            return int(cursor.rowcount or 0) > 0

    # ── moderation rules ───────────────────────────────────────────────
    def create_rule(self, rule: ModerationRule) -> bool:
        with self.atomic():
            cursor = self._conn.execute(
                f"INSERT OR IGNORE INTO {SHOP_MODERATION_RULES_TABLE} "
                "(rule_id, vote_id, order_id, grant_id, chat_id, "
                "target_user_id, cadence, state, activated_at, expires_at, "
                "match_media, seen_count, matched_count, last_message_id, "
                "failure_reason) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (rule.rule_id, rule.vote_id, rule.order_id, rule.grant_id,
                 int(rule.chat_id), int(rule.target_user_id),
                 int(rule.cadence), rule.state, int(rule.activated_at),
                 int(rule.expires_at), str(rule.match_media or ""),
                 int(rule.seen_count), int(rule.matched_count),
                 rule.last_message_id, rule.failure_reason))
            return int(cursor.rowcount or 0) > 0

    def rule(self, rule_id: str) -> ModerationRule | None:
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT * FROM {SHOP_MODERATION_RULES_TABLE} "
                "WHERE rule_id=?", (str(rule_id),)).fetchone()
        return self._rule_from_row(row) if row is not None else None

    @staticmethod
    def _rule_from_row(row: sqlite3.Row) -> ModerationRule:
        return ModerationRule(
            rule_id=str(row["rule_id"]), vote_id=str(row["vote_id"]),
            order_id=str(row["order_id"]), grant_id=str(row["grant_id"]),
            chat_id=int(row["chat_id"]),
            target_user_id=int(row["target_user_id"]),
            cadence=int(row["cadence"]), state=str(row["state"]),
            activated_at=int(row["activated_at"]),
            expires_at=int(row["expires_at"]),
            match_media=str(row["match_media"] or ""),
            seen_count=int(row["seen_count"] or 0),
            matched_count=int(row["matched_count"] or 0),
            last_message_id=(int(row["last_message_id"])
                             if row["last_message_id"] is not None else None),
            failure_reason=str(row["failure_reason"] or ""))

    def active_rules(self, chat_id: int, target_user_id: int
                     ) -> list[ModerationRule]:
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT * FROM {SHOP_MODERATION_RULES_TABLE} "
                "WHERE chat_id=? AND target_user_id=? AND state=?",
                (int(chat_id), int(target_user_id),
                 RULE_ACTIVE)).fetchall()
        return [self._rule_from_row(row) for row in rows]

    def rule_for_vote(self, vote_id: str) -> ModerationRule | None:
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT * FROM {SHOP_MODERATION_RULES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
        return self._rule_from_row(row) if row is not None else None

    def _ensure_rule_deletion_tx(self, rule: ModerationRule, *,
                                 message_id: int, moment: int) -> None:
        """Create the shared deletion ground/row inside the caller transaction.

        Matching a rule and registering the physical deletion intent are one
        durable fact: a crash immediately after the match cannot lose the
        obligation, and a later retry only needs to claim the already-written
        row (never blind-repeat an unrecorded Telegram call).
        """
        ground_key = f"rule:{rule.rule_id}"
        self._conn.execute(
            f"INSERT INTO {SHOP_MESSAGE_DELETION_GROUNDS_TABLE} "
            "(chat_id, message_id, ground_key, rule_id, state, reason, "
            "updated_at) VALUES (?,?,?,?,'pending','',?) "
            "ON CONFLICT(chat_id, message_id, ground_key) DO UPDATE SET "
            "updated_at=excluded.updated_at",
            (int(rule.chat_id), int(message_id), ground_key,
             str(rule.rule_id), int(moment)))
        self._conn.execute(
            f"INSERT OR IGNORE INTO {SHOP_MESSAGE_DELETIONS_TABLE} "
            "(chat_id, message_id, state, attempts, retry_after_at, "
            "reason, result_json, updated_at) "
            "VALUES (?,?,'pending',0,0,'','{}',?)",
            (int(rule.chat_id), int(message_id), int(moment)))

    def record_rule_message(self, rule_id: str, *, chat_id: int,
                            target_user_id: int, message_id: int,
                            media_kind: str = "", event_time: int = 0,
                            media_group_id: str = "", now: int = 0
                            ) -> dict:
        """Atomically count one unique matching publication for one rule.

        The unique ``(rule_id, message_id)`` row is the durable seen fact;
        the ordinal is obtained after incrementing inside the same write
        transaction, so concurrent messages cannot both observe the same
        old count. Duplicate delivery and cancellation races change nothing.

        ``event_time`` is the original publication instant: a delayed or
        recovered update before activation/after expiry is never counted or
        scheduled, while ``now`` remains the processing/attempt instant.
        A match writes its shared physical-deletion intent in this same
        transaction, so a crash before the network step is recoverable.
        """
        moment = int(event_time or now or self._now())
        processing = int(now or self._now())
        kind = str(media_kind or "").strip().lower()
        group = str(media_group_id or "").strip()
        with self.atomic():
            rule_row = self._conn.execute(
                f"SELECT * FROM {SHOP_MODERATION_RULES_TABLE} "
                "WHERE rule_id=?", (str(rule_id),)).fetchone()
            if rule_row is None:
                return {"inserted": False, "reason": "rule_missing"}
            rule = self._rule_from_row(rule_row)
            if rule.state != RULE_ACTIVE:
                return {"inserted": False, "reason": "rule_inactive"}
            if int(rule.activated_at) > 0 and moment < int(rule.activated_at):
                return {"inserted": False, "reason": "before_activation"}
            if int(rule.expires_at) > 0 and int(rule.expires_at) <= moment:
                self._conn.execute(
                    f"UPDATE {SHOP_MODERATION_RULES_TABLE} SET state=? "
                    "WHERE rule_id=? AND state=?",
                    (RULE_COMPLETED, str(rule_id), RULE_ACTIVE))
                return {"inserted": False, "reason": "rule_expired"}
            if int(rule.expires_at) > 0 \
                    and int(rule.expires_at) <= processing:
                # The publication was inside the term but processing/recovery
                # happens after the rule already ended: never delete late.
                self._conn.execute(
                    f"UPDATE {SHOP_MODERATION_RULES_TABLE} SET state=? "
                    "WHERE rule_id=? AND state=?",
                    (RULE_COMPLETED, str(rule_id), RULE_ACTIVE))
                return {"inserted": False, "reason": "rule_expired"}
            if rule.match_media and kind != str(rule.match_media).lower():
                return {"inserted": False, "reason": "filter_mismatch"}
            if int(message_id) <= 0:
                return {"inserted": False, "reason": "invalid_message"}
            # Album default: one publication per (chat, author, media_group).
            group_row = None
            if group:
                group_row = self._conn.execute(
                    f"SELECT * FROM {SHOP_MODERATION_RULE_EVENTS_TABLE} "
                    "WHERE rule_id=? AND media_group_id=? "
                    "AND media_group_id<>'' ORDER BY message_id ASC LIMIT 1",
                    (str(rule_id), group)).fetchone()
            insert = self._conn.execute(
                f"INSERT OR IGNORE INTO {SHOP_MODERATION_RULE_EVENTS_TABLE} "
                "(rule_id, message_id, chat_id, target_user_id, "
                "media_group_id, media_kind, ordinal, matched, counted, "
                "state, reason, retry_after_at, attempts, created_at, "
                "updated_at) VALUES (?,?,?,?,?,?,0,0,0,'seen','',0,0,?,?)",
                (str(rule_id), int(message_id), int(chat_id),
                 int(target_user_id), group, kind, moment, moment))
            if int(insert.rowcount or 0) == 0:
                existing = self._conn.execute(
                    f"SELECT * FROM {SHOP_MODERATION_RULE_EVENTS_TABLE} "
                    "WHERE rule_id=? AND message_id=?",
                    (str(rule_id), int(message_id))).fetchone()
                return {"inserted": False, "duplicate": True,
                        "ordinal": int(existing["ordinal"] or 0) if existing else 0,
                        "matched": bool(existing["matched"]) if existing else False,
                        "state": str(existing["state"] or "") if existing else "",
                        "reason": "duplicate"}
            if group_row is not None:
                ordinal = int(group_row["ordinal"] or 0)
                matched = bool(group_row["matched"])
                self._conn.execute(
                    f"UPDATE {SHOP_MODERATION_RULE_EVENTS_TABLE} SET "
                    "ordinal=?, matched=?, counted=0, state=?, updated_at=? "
                    "WHERE rule_id=? AND message_id=?",
                    (ordinal, 1 if matched else 0,
                     "matched" if matched else "seen", moment,
                     str(rule_id), int(message_id)))
                self._conn.execute(
                    f"UPDATE {SHOP_MODERATION_RULES_TABLE} "
                    "SET last_message_id=? WHERE rule_id=? AND state=?",
                    (int(message_id), str(rule_id), RULE_ACTIVE))
                if matched:
                    self._ensure_rule_deletion_tx(
                        rule, message_id=int(message_id), moment=processing)
                return {"inserted": True, "ordinal": ordinal,
                        "matched": matched, "album_member": True,
                        "state": "matched" if matched else "seen",
                        "reason": ""}
            cursor = self._conn.execute(
                f"UPDATE {SHOP_MODERATION_RULES_TABLE} SET "
                "seen_count=seen_count+1, last_message_id=? "
                "WHERE rule_id=? AND state=? AND expires_at=?",
                (int(message_id), str(rule_id), RULE_ACTIVE,
                 int(rule.expires_at)))
            if int(cursor.rowcount or 0) != 1:
                raise sqlite3.OperationalError("rule_state_changed")
            row = self._conn.execute(
                f"SELECT seen_count FROM {SHOP_MODERATION_RULES_TABLE} "
                "WHERE rule_id=?", (str(rule_id),)).fetchone()
            ordinal = int(row["seen_count"] or 0) if row is not None else 0
            matched = (ordinal % max(1, int(rule.cadence))) == 0
            self._conn.execute(
                f"UPDATE {SHOP_MODERATION_RULE_EVENTS_TABLE} SET "
                "ordinal=?, matched=?, counted=1, state=?, updated_at=? "
                "WHERE rule_id=? AND message_id=?",
                (ordinal, 1 if matched else 0,
                 "matched" if matched else "seen", moment,
                 str(rule_id), int(message_id)))
            if matched:
                self._conn.execute(
                    f"UPDATE {SHOP_MODERATION_RULES_TABLE} SET "
                    "matched_count=matched_count+1 WHERE rule_id=?",
                    (str(rule_id),))
                self._ensure_rule_deletion_tx(
                    rule, message_id=int(message_id), moment=processing)
            return {"inserted": True, "ordinal": ordinal,
                    "matched": matched, "state": "matched" if matched else "seen",
                    "reason": ""}

    def prepare_rule_deletion(self, rule_id: str, *, message_id: int,
                              now: int = 0) -> dict:
        """Register a deletion ground and ensure one physical deletion row."""
        moment = int(now or self._now())
        with self.atomic():
            rule_row = self._conn.execute(
                f"SELECT * FROM {SHOP_MODERATION_RULES_TABLE} "
                "WHERE rule_id=?", (str(rule_id),)).fetchone()
            if rule_row is None:
                return {"allowed": False, "reason": "rule_missing"}
            rule = self._rule_from_row(rule_row)
            if rule.state != RULE_ACTIVE:
                return {"allowed": False, "reason": "rule_inactive"}
            if int(rule.activated_at) > 0 and moment < int(rule.activated_at):
                return {"allowed": False, "reason": "rule_not_started"}
            if int(rule.expires_at) > 0 and int(rule.expires_at) <= moment:
                self._conn.execute(
                    f"UPDATE {SHOP_MODERATION_RULES_TABLE} SET state=? "
                    "WHERE rule_id=? AND state=?",
                    (RULE_COMPLETED, str(rule_id), RULE_ACTIVE))
                return {"allowed": False, "reason": "rule_expired"}
            ground_key = f"rule:{rule_id}"
            existing_event = self._conn.execute(
                f"SELECT * FROM {SHOP_MODERATION_RULE_EVENTS_TABLE} "
                "WHERE rule_id=? AND message_id=?",
                (str(rule_id), int(message_id))).fetchone()
            if existing_event is None:
                return {"allowed": False, "reason": "event_missing"}
            self._conn.execute(
                f"INSERT INTO {SHOP_MESSAGE_DELETION_GROUNDS_TABLE} "
                "(chat_id, message_id, ground_key, rule_id, state, reason, "
                "updated_at) VALUES (?,?,?,?,'pending','',?) "
                "ON CONFLICT(chat_id, message_id, ground_key) DO UPDATE SET "
                "updated_at=excluded.updated_at",
                (int(rule.chat_id), int(message_id), ground_key,
                 str(rule_id), moment))
            self._conn.execute(
                f"INSERT OR IGNORE INTO {SHOP_MESSAGE_DELETIONS_TABLE} "
                "(chat_id, message_id, state, attempts, retry_after_at, "
                "reason, result_json, updated_at) "
                "VALUES (?,?,'pending',0,0,'','{}',?)",
                (int(rule.chat_id), int(message_id), moment))
            row = self._conn.execute(
                f"SELECT * FROM {SHOP_MESSAGE_DELETIONS_TABLE} "
                "WHERE chat_id=? AND message_id=?",
                (int(rule.chat_id), int(message_id))).fetchone()
            return {
                "allowed": True,
                "chat_id": int(rule.chat_id),
                "state": str(row["state"] or "pending") if row else "pending",
                "attempts": int(row["attempts"] or 0) if row else 0,
                "retry_after_at": int(row["retry_after_at"] or 0) if row else 0,
                "reason": str(row["reason"] or "") if row else "",
                "duration": int(rule.expires_at),
            }

    def claim_message_deletion(self, chat_id: int, message_id: int, *,
                               ground_key: str = "", rule_id: str = "",
                               now: int = 0) -> dict:
        """Atomically take the single physical deletion attempt, if still valid."""
        moment = int(now or self._now())
        with self.atomic():
            if rule_id:
                rule_row = self._conn.execute(
                    f"SELECT * FROM {SHOP_MODERATION_RULES_TABLE} "
                    "WHERE rule_id=?", (str(rule_id),)).fetchone()
                if rule_row is None:
                    return {"claim": False, "reason": "rule_missing"}
                rule = self._rule_from_row(rule_row)
                if rule.state != RULE_ACTIVE:
                    if ground_key:
                        self._conn.execute(
                            f"UPDATE {SHOP_MESSAGE_DELETION_GROUNDS_TABLE} "
                            "SET state='cancelled', reason=?, updated_at=? "
                            "WHERE chat_id=? AND message_id=? AND ground_key=?",
                            ("rule_inactive", moment, int(chat_id),
                             int(message_id), ground_key))
                    return {"claim": False, "reason": "rule_inactive"}
                if int(rule.activated_at) > 0 and moment < int(rule.activated_at):
                    if ground_key:
                        self._conn.execute(
                            f"UPDATE {SHOP_MESSAGE_DELETION_GROUNDS_TABLE} "
                            "SET state='cancelled', reason=?, updated_at=? "
                            "WHERE chat_id=? AND message_id=? AND ground_key=?",
                            ("rule_not_started", moment, int(chat_id),
                             int(message_id), ground_key))
                    return {"claim": False, "reason": "rule_not_started"}
                if int(rule.expires_at) > 0 and int(rule.expires_at) <= moment:
                    self._conn.execute(
                        f"UPDATE {SHOP_MODERATION_RULES_TABLE} SET state=? "
                        "WHERE rule_id=? AND state=?",
                        (RULE_COMPLETED, str(rule_id), RULE_ACTIVE))
                    if ground_key:
                        self._conn.execute(
                            f"UPDATE {SHOP_MESSAGE_DELETION_GROUNDS_TABLE} "
                            "SET state='cancelled', reason=?, updated_at=? "
                            "WHERE chat_id=? AND message_id=? AND ground_key=?",
                            ("rule_expired", moment, int(chat_id),
                             int(message_id), ground_key))
                    return {"claim": False, "reason": "rule_expired"}
            row = self._conn.execute(
                f"SELECT * FROM {SHOP_MESSAGE_DELETIONS_TABLE} "
                "WHERE chat_id=? AND message_id=?",
                (int(chat_id), int(message_id))).fetchone()
            if row is None:
                return {"claim": False, "reason": "deletion_missing"}
            state = str(row["state"] or "")
            retry_at = int(row["retry_after_at"] or 0)
            if state in ("applied", "absent", "invalid", "too_old"):
                return {"claim": False, "state": state,
                        "reason": "already_settled"}
            if state == "unknown":
                return {"claim": False, "state": state,
                        "reason": "outcome_unknown"}
            if state == "in_flight":
                return {"claim": False, "state": "unknown",
                        "reason": "outcome_unknown"}
            if retry_at and retry_at > moment:
                return {"claim": False, "state": state,
                        "reason": "retry_after"}
            cursor = self._conn.execute(
                f"UPDATE {SHOP_MESSAGE_DELETIONS_TABLE} SET "
                "state='in_flight', attempts=attempts+1, updated_at=? "
                "WHERE chat_id=? AND message_id=? AND state=?",
                (moment, int(chat_id), int(message_id), state))
            if int(cursor.rowcount or 0) != 1:
                return {"claim": False, "reason": "busy"}
            attempts = int(row["attempts"] or 0) + 1
            return {"claim": True, "state": "in_flight",
                    "attempts": attempts}

    def settle_message_deletion(self, chat_id: int, message_id: int, *,
                                state: str, reason: str = "",
                                ground_key: str = "", rule_id: str = "",
                                retry_after_at: int = 0, now: int = 0,
                                result: Mapping[str, Any] | None = None
                                ) -> None:
        moment = int(now or self._now())
        with self.atomic():
            self._conn.execute(
                f"UPDATE {SHOP_MESSAGE_DELETIONS_TABLE} SET state=?, "
                "retry_after_at=?, reason=?, result_json=?, updated_at=? "
                "WHERE chat_id=? AND message_id=?",
                (str(state), int(retry_after_at or 0), str(reason)[:200],
                 _json(dict(result or {})), moment, int(chat_id),
                 int(message_id)))
            if ground_key:
                # Applied/absent settles every ground only when Telegram
                # confirmed the object is gone; local errors keep other
                # independent grounds intact.
                if state in ("applied", "absent"):
                    self._conn.execute(
                        f"UPDATE {SHOP_MESSAGE_DELETION_GROUNDS_TABLE} SET "
                        "state=?, reason=?, updated_at=? WHERE chat_id=? "
                        "AND message_id=? AND state IN ('pending','failed')",
                        (str(state), str(reason)[:200], moment,
                         int(chat_id), int(message_id)))
                else:
                    self._conn.execute(
                        f"UPDATE {SHOP_MESSAGE_DELETION_GROUNDS_TABLE} SET "
                        "state=?, reason=?, updated_at=? WHERE chat_id=? "
                        "AND message_id=? AND ground_key=?",
                        (str(state), str(reason)[:200], moment,
                         int(chat_id), int(message_id), str(ground_key)))
            if rule_id:
                if state == "applied":
                    self._conn.execute(
                        f"UPDATE {SHOP_MODERATION_RULE_EVENTS_TABLE} SET "
                        "state='deleted', reason='', updated_at=? "
                        "WHERE rule_id=? AND message_id=?",
                        (moment, str(rule_id), int(message_id)))
                    self._conn.execute(
                        f"UPDATE {SHOP_MODERATION_RULES_TABLE} SET "
                        "failure_reason='' WHERE rule_id=? AND state=?",
                        (str(rule_id), RULE_ACTIVE))
                elif state == "retry_after":
                    self._conn.execute(
                        f"UPDATE {SHOP_MODERATION_RULE_EVENTS_TABLE} SET "
                        "state='pending', reason=?, retry_after_at=?, "
                        "updated_at=? WHERE rule_id=? AND message_id=?",
                        (str(reason)[:200], int(retry_after_at or 0), moment,
                         str(rule_id), int(message_id)))
                elif state in ("unknown", "in_flight"):
                    self._conn.execute(
                        f"UPDATE {SHOP_MODERATION_RULE_EVENTS_TABLE} SET "
                        "state='unknown', reason=?, updated_at=? "
                        "WHERE rule_id=? AND message_id=?",
                        (str(reason)[:200], moment, str(rule_id),
                         int(message_id)))
                elif state in ("absent", "invalid", "too_old", "failed"):
                    self._conn.execute(
                        f"UPDATE {SHOP_MODERATION_RULE_EVENTS_TABLE} SET "
                        "state=?, reason=?, updated_at=? "
                        "WHERE rule_id=? AND message_id=?",
                        (str(state), str(reason)[:200], moment,
                         str(rule_id), int(message_id)))
                elif state == "permission":
                    self._conn.execute(
                        f"UPDATE {SHOP_MODERATION_RULES_TABLE} SET "
                        "state=?, failure_reason=? WHERE rule_id=? AND state=?",
                        (RULE_PAUSED, str(reason)[:200], str(rule_id),
                         RULE_ACTIVE))

    def settle_rule_event(self, rule_id: str, message_id: int, *,
                          state: str, reason: str = "", now: int = 0) -> None:
        """Converge one rule event to an honest outcome without a new call."""
        moment = int(now or self._now())
        with self.atomic():
            self._conn.execute(
                f"UPDATE {SHOP_MODERATION_RULE_EVENTS_TABLE} SET "
                "state=?, reason=?, updated_at=? "
                "WHERE rule_id=? AND message_id=?",
                (str(state), str(reason)[:200], moment, str(rule_id),
                 int(message_id)))

    def message_deletion(self, chat_id: int, message_id: int) -> dict | None:
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT * FROM {SHOP_MESSAGE_DELETIONS_TABLE} "
                "WHERE chat_id=? AND message_id=?",
                (int(chat_id), int(message_id))).fetchone()
        if row is None:
            return None
        return {
            "chat_id": int(row["chat_id"]),
            "message_id": int(row["message_id"]),
            "state": str(row["state"] or ""),
            "attempts": int(row["attempts"] or 0),
            "retry_after_at": int(row["retry_after_at"] or 0),
            "reason": str(row["reason"] or ""),
            "result": _loads(row["result_json"], {}),
        }

    def rule_event(self, rule_id: str, message_id: int) -> dict | None:
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT * FROM {SHOP_MODERATION_RULE_EVENTS_TABLE} "
                "WHERE rule_id=? AND message_id=?",
                (str(rule_id), int(message_id))).fetchone()
        return dict(row) if row is not None else None

    def rule_pending_deletions(self, *, now: int = 0,
                               limit: int | None = None) -> list[dict]:
        moment = int(now or self._now())
        sql = (f"SELECT e.* FROM {SHOP_MODERATION_RULE_EVENTS_TABLE} e "
               "WHERE e.state IN ('matched','pending') AND "
               "(e.retry_after_at=0 OR e.retry_after_at<=?) "
               "ORDER BY e.updated_at ASC, e.message_id ASC")
        params: list[Any] = [moment]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(max(1, int(limit)))
        with self._read_ctx() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [dict(row) for row in rows]

    def active_rules_for_chat(self, chat_id: int) -> list[ModerationRule]:
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT * FROM {SHOP_MODERATION_RULES_TABLE} "
                "WHERE chat_id=? AND state=?", (int(chat_id),
                                               RULE_ACTIVE)).fetchall()
        return [self._rule_from_row(row) for row in rows]

    def active_rules_for_vote(self, vote_id: str) -> list[ModerationRule]:
        """Active standing rules created by one exact vote (stop target)."""
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT * FROM {SHOP_MODERATION_RULES_TABLE} "
                "WHERE vote_id=? AND state=?", (str(vote_id),
                                                RULE_ACTIVE)).fetchall()
        return [self._rule_from_row(row) for row in rows]

    def bump_rule(self, rule_id: str, *, matched: bool,
                  last_message_id: int | None = None) -> bool:
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_MODERATION_RULES_TABLE} SET seen_count="
                "seen_count+1, matched_count=matched_count+?, "
                "last_message_id=COALESCE(?, last_message_id) "
                "WHERE rule_id=? AND state=?",
                (1 if matched else 0,
                 int(last_message_id) if last_message_id is not None else None,
                 str(rule_id), RULE_ACTIVE))
            return int(cursor.rowcount or 0) > 0

    def finish_rule(self, rule_id: str, *, state: str,
                    failure_reason: str = "") -> bool:
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_MODERATION_RULES_TABLE} SET state=?, "
                "failure_reason=? WHERE rule_id=? AND state=?",
                (str(state), str(failure_reason)[:200], str(rule_id),
                 RULE_ACTIVE))
            return int(cursor.rowcount or 0) > 0

    def rules_due(self, now: int, *, limit: int = 20) -> list[ModerationRule]:
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT * FROM {SHOP_MODERATION_RULES_TABLE} "
                "WHERE state=? AND expires_at>0 AND expires_at<=? "
                "ORDER BY expires_at LIMIT ?",
                (RULE_ACTIVE, int(now), int(limit))).fetchall()
        return [self._rule_from_row(row) for row in rows]

    # ── checkout sessions ──────────────────────────────────────────────
    def create_session(self, session: CheckoutSession) -> bool:
        with self.atomic():
            cursor = self._conn.execute(
                f"INSERT OR IGNORE INTO {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "(session_id, user_id, chat_id, product_key, state, "
                "proposal_text, intent_json, missing_json, preview_json, "
                "question, order_id, prompt_message_id, expires_at, "
                "created_at, updated_at, revision, thread_id) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (session.session_id, int(session.user_id),
                 int(session.chat_id), session.product_key, session.state,
                 session.proposal_text, _json(dict(session.intent)),
                 _json(list(session.missing)), _json(dict(session.preview)),
                 session.question, session.order_id,
                 session.prompt_message_id, int(session.expires_at),
                 int(session.created_at), int(session.updated_at),
                 int(session.revision),
                 (int(session.thread_id)
                  if session.thread_id is not None else None)))
            return int(cursor.rowcount or 0) > 0

    def session(self, session_id: str) -> CheckoutSession | None:
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT * FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE session_id=?", (str(session_id),)).fetchone()
        return self._session_from_row(row) if row is not None else None

    @staticmethod
    def _session_from_row(row: sqlite3.Row) -> CheckoutSession:
        missing = _loads(row["missing_json"], [])
        return CheckoutSession(
            session_id=str(row["session_id"]), user_id=int(row["user_id"]),
            chat_id=int(row["chat_id"]), product_key=str(row["product_key"]),
            state=str(row["state"]),
            proposal_text=str(row["proposal_text"] or ""),
            intent=_loads(row["intent_json"], {}),
            missing=tuple(str(item) for item in missing
                          if isinstance(item, str)),
            preview=_loads(row["preview_json"], {}),
            question=str(row["question"] or ""),
            order_id=str(row["order_id"] or ""),
            prompt_message_id=(int(row["prompt_message_id"])
                               if row["prompt_message_id"] is not None
                               else None),
            expires_at=int(row["expires_at"] or 0),
            created_at=int(row["created_at"] or 0),
            updated_at=int(row["updated_at"] or 0),
            revision=int(row["revision"] or 1),
            thread_id=(int(row["thread_id"])
                       if row["thread_id"] is not None else None))

    def update_session(self, session_id: str, *, state: str | None = None,
                       proposal_text: str | None = None,
                       intent: Mapping[str, Any] | None = None,
                       missing: Iterable[str] | None = None,
                       preview: Mapping[str, Any] | None = None,
                       question: str | None = None,
                       order_id: str | None = None,
                       prompt_message_id: int | None = None,
                       expires_at: int | None = None,
                       revision: int | None = None,
                       thread_id: int | None = None,
                       expected_state: str | None = None,
                       expected_revision: int | None = None) -> bool:
        sets = ["updated_at=?"]
        params: list[Any] = [self._now()]
        if state is not None:
            sets.append("state=?")
            params.append(str(state))
            if revision is None:
                # Every terminal/ownership state transition invalidates any
                # stale model/preview result bound to an older revision.
                sets.append("revision=revision+1")
        if proposal_text is not None:
            sets.append("proposal_text=?")
            params.append(str(proposal_text))
        if intent is not None:
            sets.append("intent_json=?")
            params.append(_json(dict(intent)))
        if missing is not None:
            sets.append("missing_json=?")
            params.append(_json(list(missing)))
        if preview is not None:
            sets.append("preview_json=?")
            params.append(_json(dict(preview)))
        if question is not None:
            sets.append("question=?")
            params.append(str(question))
        if order_id is not None:
            sets.append("order_id=?")
            params.append(str(order_id))
        if prompt_message_id is not None:
            sets.append("prompt_message_id=?")
            params.append(int(prompt_message_id))
        if expires_at is not None:
            sets.append("expires_at=?")
            params.append(int(expires_at))
        if revision is not None:
            sets.append("revision=?")
            params.append(int(revision))
        if thread_id is not None:
            # The topic of an existing checkout never changes; omitting the
            # argument keeps the stored value (legacy rows stay NULL).
            sets.append("thread_id=?")
            params.append(int(thread_id))
        where = "session_id=?"
        params.append(str(session_id))
        if expected_state is not None:
            where += " AND state=?"
            params.append(str(expected_state))
        if expected_revision is not None:
            where += " AND revision=?"
            params.append(int(expected_revision))
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_CHECKOUT_SESSIONS_TABLE} SET "
                f"{', '.join(sets)} WHERE {where}", params)
            return int(cursor.rowcount or 0) > 0

    def active_session(self, user_id: int, chat_id: int,
                       product_key: str, *, now: int | None = None
                       ) -> CheckoutSession | None:
        cutoff = int(now) if now is not None else _epoch_stamp(self._now())
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT * FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE user_id=? AND chat_id=? AND product_key=? "
                "AND state IN (?,?,?) AND (state=? OR expires_at>?) "
                "ORDER BY updated_at DESC LIMIT 1",
                (int(user_id), int(chat_id), str(product_key),
                 SESSION_COLLECTING, SESSION_PREVIEW,
                 SESSION_PURCHASING, SESSION_PURCHASING, cutoff)).fetchone()
        return self._session_from_row(row) if row is not None else None

    def expired_sessions(self, now: int, *, limit: int = 20
                         ) -> list[CheckoutSession]:
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT * FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE state IN (?,?) AND expires_at<=? LIMIT ?",
                (SESSION_COLLECTING, SESSION_PREVIEW, int(now),
                 int(limit))).fetchall()
        return [self._session_from_row(row) for row in rows]

    def session_by_prompt(self, chat_id: int,
                          message_id: int, *, now: int | None = None
                          ) -> CheckoutSession | None:
        """Сеанс, которому принадлежит заданный уточняющий вопрос бота."""
        cutoff = int(now) if now is not None else _epoch_stamp(self._now())
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT * FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE chat_id=? AND prompt_message_id=? "
                "AND state IN (?,?) AND expires_at>? "
                "ORDER BY updated_at DESC LIMIT 1",
                (int(chat_id), int(message_id), SESSION_COLLECTING,
                 SESSION_PREVIEW, cutoff)).fetchone()
        return self._session_from_row(row) if row is not None else None

    def latest_open_session(self, *, user_id: int, chat_id: int,
                            product_key: str | None = None,
                            thread_id: int | None = None,
                            now: int | None = None
                            ) -> CheckoutSession | None:
        """Most recent collecting/preview session of this buyer in this chat.

        Used to reattach a durable intake after a transient panel-draft write
        failure or a restart.  It is not a second registry: the same
        ``shop_checkout_sessions`` row and the same session id are reused.
        ``thread_id`` scopes the lookup to one forum topic; ``None`` is the
        non-forum/General scope (legacy NULL rows belong to it), so a checkout
        opened in topic A is never recovered from topic B.
        """
        sql = (f"SELECT * FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
               "WHERE user_id=? AND chat_id=? AND state IN (?,?) "
               "AND expires_at>? ")
        cutoff = int(now) if now is not None else _epoch_stamp(self._now())
        params: list[Any] = [int(user_id), int(chat_id), SESSION_COLLECTING,
                             SESSION_PREVIEW, cutoff]
        if product_key:
            sql += "AND product_key=? "
            params.append(str(product_key))
        if thread_id is None:
            sql += "AND thread_id IS NULL "
        else:
            sql += "AND thread_id=? "
            params.append(int(thread_id))
        sql += "ORDER BY updated_at DESC LIMIT 1"
        with self._read_ctx() as conn:
            row = conn.execute(sql, params).fetchone()
        return self._session_from_row(row) if row is not None else None

    def expire_sessions(self, now: int, *, limit: int = 50) -> int:
        """Закрыть просроченные collecting/preview (только ожидание ответа).

        ``purchasing`` — уже выполняющаяся серверная покупка: её нельзя
        отменять по таймеру ожидания. Зависший claim разбирается отдельно по
        фактическому отсутствию исполнителя/заказа.
        """
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_CHECKOUT_SESSIONS_TABLE} SET state=?, "
                "revision=revision+1, updated_at=? WHERE session_id IN ("
                f"SELECT session_id FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE state IN (?,?) AND expires_at<=? LIMIT ?)",
                (SESSION_EXPIRED, int(now), SESSION_COLLECTING,
                 SESSION_PREVIEW, int(now), int(limit)))
            return int(cursor.rowcount or 0)

    def purge_sessions(self, older_than: int, *, limit: int = 100) -> int:
        """Удалить закрытые/зависшие сеансы старше срока (без истории)."""
        with self.atomic():
            cursor = self._conn.execute(
                f"DELETE FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE session_id IN ("
                f"SELECT session_id FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE state IN (?,?,?,?) AND updated_at<=? LIMIT ?)",
                (SESSION_PURCHASED, SESSION_CANCELLED, SESSION_EXPIRED,
                 SESSION_COLLECTING, int(older_than),
                 int(limit)))
            return int(cursor.rowcount or 0)


__all__ = [
    "Ballot", "BallotOutcome", "CheckoutSession", "DECISION_OWNER_CONFIRMATION",
    "DECISION_OWNER_DIRECT", "DECISION_POLL", "DECISION_UNPUBLISHABLE",
    "FINALIZABLE_STATES",
    "KIND_MODERATION", "KIND_PERSONALITY", "MAX_POLL_SECONDS",
    "MESSAGE_DELETE_WINDOW_SECONDS",
    "MIN_POLL_SECONDS", "ModerationRule", "OPTION_NO", "OPTION_YES",
    "PUBLISHED_STATES", "RULE_ACTIVE", "RULE_CANCELLED", "RULE_COMPLETED",
    "RULE_FAILED", "SESSION_CANCELLED", "SESSION_COLLECTING", "SESSION_EXPIRED",
    "SESSION_PREVIEW", "SESSION_PURCHASED", "SHOP_CHECKOUT_SESSIONS_TABLE",
    "SHOP_MODERATION_RULES_TABLE", "SHOP_VOTES_DDL_ALL",
    "SHOP_VOTES_INDEX_DDL", "SHOP_VOTES_MIGRATION_STEP_NAME",
    "SHOP_VOTES_SCHEMA_VERSION", "SHOP_VOTES_TABLE", "SHOP_VOTE_BALLOTS_TABLE",
    "SHOP_VOTE_EVENTS_TABLE", "SHOP_VOTE_POLICY_MIGRATION_STEP_NAME",
    "SHOP_VOTE_POLICY_TRIGGERS", "SHOP_VOTES_ADDITIVE_COLUMNS",
    "SHOP_CHECKOUT_SESSION_ADDITIVE_COLUMNS",
    "SHOP_VOTES_SCHEMA_DDL_ALL", "ShopVoteStore", "TERMINAL_VOTE_STATES",
    "VOTE_APPROVED", "VOTE_CANCELLED", "VOTE_EXECUTED", "VOTE_FAILED",
    "VOTE_FINALIZING", "VOTE_KINDS", "VOTE_OPEN", "VOTE_PUBLISHING",
    "VOTE_REJECTED", "VOTE_STATES", "VOTE_EXPIRED", "VotePolicy",
    "PERIODIC_RESOLVE_BUSY", "PERIODIC_RESOLVE_SENT_EDIT",
    "PERIODIC_RESOLVE_SENT_MISSING_ID", "PERIODIC_RESOLVE_PENDING_SEND",
    "PERIODIC_RESOLVE_ALREADY", "PERIODIC_RESOLVE_MISSING",
    "VOTE_GRANT_MARGIN_SECONDS", "vote_grant_term_seconds",
    "VoteRecord", "decision_mode_of", "ensure_schema",
    "now_ts", "resolve_quorum", "vote_policy",
    "TIMER_ACTION_KINDS", "TIMER_KINDS", "TIMER_LONG_ACTIONS",
    "TIMER_ONE_OFF_ACTIONS", "TIMER_REVERSE_ACTIONS",
    "canonical_timer_actions", "preview_vote_timer", "preview_timers_view",
    "resolve_vote_timer_detail",
    "timer_action_kind", "timer_settings_view", "validate_timers_config",
]
