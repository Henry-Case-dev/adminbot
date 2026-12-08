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
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from services import hot_config as hot

logger = logging.getLogger(__name__)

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
SHOP_VOTE_NOTIFICATIONS_TABLE = "shop_vote_notifications"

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
DEFAULT_QUORUM = 3                   # уникальных действительных голоса
DEFAULT_SESSION_TTL_SECONDS = 900    # окно предпросмотра/подтверждения
MIN_POLL_SECONDS = 5                 # нижняя граница native poll timer
MAX_POLL_SECONDS = 2_628_000         # верхняя граница native poll timer
#: Обычное удаление сообщения Telegram ограничено 48 часами; более длинный
#: опрос честно помечается как «очистка недостижима», но не запрещается.
MESSAGE_DELETE_WINDOW_SECONDS = 48 * 3600

#: Адаптивная механика (owner 2026-12-04): включена по умолчанию. Она не
#: отменяет настройку кворума, а ограничивает её фактическим числом
#: избирателей и заменяет невозможный опрос подтверждением владельца.
DEFAULT_ADAPTIVE_QUORUM = True
DEFAULT_MICROGROUP_OWNER_CONFIRMATION = True
MICROGROUP_MAX_PARTICIPANTS = 3

#: Способ принятия решения. Хранится в intent/result durable-строки.
DECISION_POLL = "poll"
DECISION_OWNER_CONFIRMATION = "owner_confirmation"
DECISION_OWNER_DIRECT = "owner_direct"
DECISION_UNPUBLISHABLE = "unpublishable"

#: Owner-selected notification mode (2026-12-08).  It is a product setting,
#: scoped exactly like the voting timer table (global default + chat override,
#: absence inherits).  Only these two explicit values exist; any missing or
#: invalid value means the safe default ``pin_only``.  Legacy adaptive
#: strategies are never interpreted as an explicit mode.
NOTIFICATION_MODE_KEY = "shop.votes.notification_mode"
NOTIFICATION_MODE_PIN_ONLY = "pin_only"
NOTIFICATION_MODE_PIN_AND_MENTIONS = "pin_and_mentions"
NOTIFICATION_MODES = (NOTIFICATION_MODE_PIN_ONLY,
                      NOTIFICATION_MODE_PIN_AND_MENTIONS)
DEFAULT_NOTIFICATION_MODE = NOTIFICATION_MODE_PIN_ONLY

OPTION_YES = 0
OPTION_NO = 1


def normalize_notification_mode(
        raw: Any, *, default: str = DEFAULT_NOTIFICATION_MODE) -> str:
    """Return one of the two explicit modes (invalid/missing → ``default``)."""
    token = str(raw or "").strip().lower()
    if token in NOTIFICATION_MODES:
        return token
    return default


def notification_mode_from_values(
        global_value: Any, chat_value: Any) -> tuple[str, str]:
    """Resolve effective mode and its source.

    ``chat_value`` is the raw per-chat override (``None`` = inherit).
    An invalid explicit chat value does not silently replace a valid global
    choice: it falls through to the global value, then to the safe default.
    Returns ``(mode, source)`` where ``source`` is ``chat``/``global``/
    ``default``.
    """
    if chat_value is not None:
        token = str(chat_value or "").strip().lower()
        if token in NOTIFICATION_MODES:
            return token, "chat"
    if global_value is not None:
        token = str(global_value or "").strip().lower()
        if token in NOTIFICATION_MODES:
            return token, "global"
    return DEFAULT_NOTIFICATION_MODE, "default"


@dataclass(frozen=True)
class VotePolicy:
    poll_seconds: int = DEFAULT_POLL_SECONDS
    quorum: int = DEFAULT_QUORUM
    session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS
    adaptive_quorum: bool = DEFAULT_ADAPTIVE_QUORUM
    microgroup_owner_confirmation: bool = (
        DEFAULT_MICROGROUP_OWNER_CONFIRMATION)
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
        quorum=_int("shop.votes.quorum", DEFAULT_QUORUM, 1, 10_000),
        session_ttl_seconds=_int("shop.votes.session_ttl_seconds",
                                 DEFAULT_SESSION_TTL_SECONDS, 60,
                                 7 * 86400),
        adaptive_quorum=_bool("shop.votes.adaptive_quorum",
                              DEFAULT_ADAPTIVE_QUORUM),
        microgroup_owner_confirmation=_bool(
            "shop.votes.microgroup_owner_confirmation",
            DEFAULT_MICROGROUP_OWNER_CONFIRMATION),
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


def resolve_quorum(configured: int, eligible_voters: int | None, *,
                   adaptive: bool) -> tuple[int, str]:
    """Эффективный кворум: не больше фактических избирателей.

    ``adaptive=False`` или неизвестное число участников → настроенное
    значение (не произвольное понижение). Известное число участников
    ограничивает кворум; при нуле избирателей кворум 0, но решение всё равно
    требует строгого «За > Против», поэтому автоматического одобрения нет.
    """
    try:
        configured_value = max(0, int(configured))
    except (TypeError, ValueError):
        configured_value = DEFAULT_QUORUM
    if not adaptive or eligible_voters is None:
        return configured_value, "configured"
    try:
        eligible = max(0, int(eligible_voters))
    except (TypeError, ValueError):
        return configured_value, "configured"
    return min(configured_value, eligible), "adaptive"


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
}


class TimerConfigError(ValueError):
    """Invalid voting-timer configuration (gap/overlap/order/indefinite)."""


class NotificationPlanFenced(RuntimeError):
    """The caller no longer owns the single notification-plan claim."""


#: Typed result of the dispatch-boundary CAS.  A busy refusal (another
#: in-flight call for the same open vote) is retryable; a not-open refusal is
#: terminal for the notification.
DISPATCH_OK = "ok"
DISPATCH_NOT_OPEN = "not_open"
DISPATCH_BUSY = "busy"
DISPATCH_NO_PLAN = "no_plan"
DISPATCH_MISSING = "missing"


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


def is_microgroup(participant_count: int | None) -> bool:
    """Не более трёх участников, включая бота и владельца группы."""
    if participant_count is None:
        return False
    try:
        value = int(participant_count)
    except (TypeError, ValueError):
        return False
    return 0 < value <= MICROGROUP_MAX_PARTICIPANTS


def decision_mode_of(record: Mapping[str, Any] | None) -> str:
    """Способ решения из durable intent/result; старые строки — опрос."""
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
    notification: Mapping[str, Any] = field(default_factory=dict)
    notified_at: int | None = None
    reminded_at: int | None = None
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
    revision      INTEGER NOT NULL DEFAULT 1
)
"""

#: Crash-safe notification outbox (EPIC-LIVING-PERSONALITY adaptive voting).
#: One row per (vote, step, chunk); the chunk key makes at-most-once apply to
#: every mass-mention message, not only to the whole step.  Additive DDL; the
#: table lives in the same SQLite file and the same ``ShopVoteStore``.
SHOP_VOTE_NOTIFICATIONS_DDL = """
CREATE TABLE IF NOT EXISTS shop_vote_notifications (
    vote_id         TEXT NOT NULL,
    step            TEXT NOT NULL CHECK (step IN ('notify','reminder')),
    chunk_index     INTEGER NOT NULL DEFAULT 0,
    chunk_count     INTEGER NOT NULL DEFAULT 1,
    chat_id         INTEGER NOT NULL,
    delivery_kind   TEXT NOT NULL CHECK (delivery_kind IN ('plain','mention_batch')),
    state           TEXT NOT NULL CHECK (state IN ('pending','sending','sent','failed','cancelled')),
    attempt         INTEGER NOT NULL DEFAULT 0,
    claim_token     TEXT NOT NULL DEFAULT '',
    claimed_at      INTEGER,
    next_attempt_at INTEGER,
    sent_at         INTEGER,
    message_id      INTEGER,
    coverage_json   TEXT NOT NULL DEFAULT '{}',
    last_error      TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (vote_id, step, chunk_index)
)
"""

SHOP_VOTE_NOTIFICATIONS_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_shop_vote_notifications_state "
    "ON shop_vote_notifications(state, next_attempt_at)",
)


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
    SHOP_CHECKOUT_SESSIONS_DDL,
    SHOP_VOTE_NOTIFICATIONS_DDL,
) + SHOP_VOTES_INDEX_DDL + SHOP_VOTE_NOTIFICATIONS_INDEX_DDL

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
#: ``ensure_schema`` calls are safe.  Notification columns are owned by
#: LP-VOTING-NOTIFY-01 and are included here so one idempotent seam owns the
#: complete additive schema.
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
    for statement in _SHOP_VOTE_POLICY_INDEX_DDL:
        conn.execute(statement)
    for statement in SHOP_VOTE_POLICY_TRIGGERS:
        conn.execute(statement)


_VOTE_COLUMNS = (
    "vote_id, kind, order_id, grant_id, chat_id, scope_key, buyer_user_id, "
    "revision, state, intent_json, question, description, proposal_text, "
    "poll_id, message_id, control_message_id, closes_at, created_at, "
    "updated_at, result_json, execution_ref, failure_reason, baseline_json, "
    "role_until, notification_json, notified_at, reminded_at, "
    "pinned_message_id, policy_json, policy_hash, policy_schema_version, "
    "opens_at, valid_until"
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
        notification=_loads(row["notification_json"], {}),
        notified_at=(int(row["notified_at"])
                     if row["notified_at"] is not None else None),
        reminded_at=(int(row["reminded_at"])
                     if row["reminded_at"] is not None else None),
        pinned_message_id=(int(row["pinned_message_id"])
                           if row["pinned_message_id"] is not None else None),
        policy=_loads(row["policy_json"], {}),
        policy_hash=str(row["policy_hash"] or ""),
        policy_schema_version=int(row["policy_schema_version"] or 0),
        opens_at=int(row["opens_at"] or 0),
        valid_until=(int(row["valid_until"])
                     if row["valid_until"] is not None else None),
    )


class ShopVoteStore:
    """Durable store голосований, правил и checkout-сеансов."""

    def __init__(self, db_path: str, *, timeout: float = 5.0,
                 now_fn=None):
        self._lock = threading.RLock()
        self._read_lock = threading.RLock()
        self._tx_depth = 0
        self._now = now_fn or now_ts
        self._path = str(db_path)
        # ``isolation_level=None`` keeps sqlite3 in autocommit mode: every
        # explicit ``BEGIN IMMEDIATE`` below is the only write transaction, so
        # a stray INSERT can never leave an implicit write lock open.
        self._conn = sqlite3.connect(self._path, timeout=timeout,
                                     check_same_thread=False,
                                     isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        ensure_schema(self._conn)
        self._conn.commit()
        # Dedicated WAL read connection: readers never share the write RLock,
        # so a routing/peek read on the event loop does not wait for a blocked
        # ``BEGIN IMMEDIATE`` held by an off-loop write.  An in-memory DB has
        # no cross-connection visibility, so it keeps the old single-connection
        # read path (with the write lock) and stays correct for tests.
        self._read_conn = None
        if not self._is_memory_db(self._path):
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
    def atomic(self):
        with self._lock:
            if self._tx_depth:
                self._tx_depth += 1
                try:
                    yield self
                finally:
                    self._tx_depth -= 1
                return
            attempt = 0
            while True:
                attempt += 1
                try:
                    self._conn.execute("BEGIN IMMEDIATE")
                    break
                except sqlite3.OperationalError as exc:
                    locked = "locked" in str(exc).lower()
                    if not locked or attempt >= BEGIN_LOCK_ATTEMPTS:
                        logger.warning(
                            "[shop-vote-store] begin immediate failed | "
                            "attempt=%d | busy_timeout_ms=%d | error=%s",
                            attempt, BUSY_TIMEOUT_MS, exc)
                        raise
                    # A competing writer (the main DB / web read path) held
                    # the lock past SQLite's busy timeout.  Bounded backoff
                    # only; the final failure above stays visible.
                    time.sleep(BEGIN_LOCK_BACKOFF_SECONDS[
                        min(attempt - 1,
                            len(BEGIN_LOCK_BACKOFF_SECONDS) - 1)])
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
                    f"({_VOTE_COLUMNS}) VALUES (" + ",".join("?" * 33) + ")",
                    (vote.vote_id, vote.kind, vote.order_id, vote.grant_id,
                     int(vote.chat_id), vote.scope_key, int(vote.buyer_user_id),
                     int(vote.revision), vote.state, _json(dict(vote.intent)),
                     vote.question, vote.description, vote.proposal_text,
                     vote.poll_id or None, vote.message_id,
                     vote.control_message_id, int(vote.closes_at),
                     int(vote.created_at), int(vote.updated_at),
                     _json(dict(vote.result)), vote.execution_ref,
                     vote.failure_reason, _json(dict(vote.baseline)),
                     vote.role_until, _json(dict(vote.notification)),
                     vote.notified_at, vote.reminded_at,
                     vote.pinned_message_id,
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

    def record_poll_closed(self, vote_id: str, *, native_total: int) -> bool:
        """Запомнить достоверный closed update нативного опроса.

        ``open_period`` закрывает опрос на стороне Telegram; если к дедлайну
        ``stopPoll`` уже не может вернуть Poll, сохранённый итог остаётся
        единственным достоверным источником ``total_voter_count``.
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
            result["closed"] = True
            result["native_total"] = int(native_total)
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET result_json=?, updated_at=? "
                "WHERE vote_id=?",
                (_json(result), self._now(), str(vote_id)))
            return int(cursor.rowcount or 0) > 0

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
            marker.pop("last_error", None)
            marker.pop("next_at", None)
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
    def record_ballot(self, vote_id: str, user_id: int,
                      option_ids: Iterable[int], *,
                      update_order: int = 0) -> bool:
        """UPSERT голоса; поздний/повторный update не перетирает свежий."""
        options = [int(item) for item in option_ids if int(item) in (0, 1)]
        moment = self._now()
        with self.atomic():
            row = self._conn.execute(
                f"SELECT update_order, first_cast_at "
                f"FROM {SHOP_VOTE_BALLOTS_TABLE} "
                "WHERE vote_id=? AND user_id=?",
                (str(vote_id), int(user_id))).fetchone()
            if row is not None and int(row["update_order"]) > int(update_order):
                return False
            first_cast = (int(row["first_cast_at"] or 0)
                          if row is not None else int(moment))
            if row is not None and first_cast <= 0 and options:
                first_cast = int(moment)
            self._conn.execute(
                f"INSERT INTO {SHOP_VOTE_BALLOTS_TABLE} "
                "(vote_id, user_id, option_ids, update_order, updated_at, "
                "first_cast_at) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(vote_id, user_id) DO UPDATE "
                "SET option_ids=excluded.option_ids, "
                "update_order=excluded.update_order, "
                "updated_at=excluded.updated_at, "
                "first_cast_at=CASE WHEN "
                f"{SHOP_VOTE_BALLOTS_TABLE}.first_cast_at > 0 THEN "
                f"{SHOP_VOTE_BALLOTS_TABLE}.first_cast_at "
                "ELSE excluded.first_cast_at END",
                (str(vote_id), int(user_id), _json(options),
                 int(update_order), moment, first_cast))
            return True

    def record_ballot_open(self, vote_id: str, user_id: int,
                           option_ids: Iterable[int], *,
                           update_order: int = 0) -> bool:
        """Atomic ``state='open'`` check plus UPSERT.

        This closes the race between ``_finalize``'s ``open→finalizing`` CAS
        and an incoming ``poll_answer``: after the CAS a late ballot is
        rejected inside the same transaction that would have written it.
        """
        with self.atomic():
            row = self._conn.execute(
                f"SELECT state FROM {SHOP_VOTES_TABLE} WHERE vote_id=?",
                (str(vote_id),)).fetchone()
            if row is None or str(row["state"]) != VOTE_OPEN:
                return False
            return self.record_ballot(
                vote_id, user_id, option_ids, update_order=update_order)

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

    # ── notification outbox ────────────────────────────────────────────
    def plan_notifications(self, rows: Iterable[Mapping[str, Any]]) -> int:
        """Insert planned chunks; ``(vote_id, step, chunk_index)`` is the key.

        Repeated planning (replay, restart, two concurrent publishers) never
        creates a duplicate row, so a mass mention can be sent at most once.
        """
        inserted = 0
        with self.atomic():
            for row in rows:
                cursor = self._conn.execute(
                    f"INSERT INTO {SHOP_VOTE_NOTIFICATIONS_TABLE} "
                    "(vote_id, step, chunk_index, chunk_count, chat_id, "
                    "delivery_kind, state, attempt, coverage_json) "
                    "VALUES (?,?,?,?,?,?, 'pending', 0, ?) "
                    "ON CONFLICT(vote_id, step, chunk_index) DO NOTHING",
                    (str(row["vote_id"]), str(row["step"]),
                     int(row["chunk_index"]), int(row["chunk_count"]),
                     int(row["chat_id"]), str(row["delivery_kind"]),
                     _json(dict(row.get("coverage") or {}))))
                inserted += int(cursor.rowcount or 0)
        return inserted

    def notification_rows(self, vote_id: str,
                          step: str | None = None) -> list[dict]:
        sql = (f"SELECT * FROM {SHOP_VOTE_NOTIFICATIONS_TABLE} "
               "WHERE vote_id=?")
        params: list[Any] = [str(vote_id)]
        if step is not None:
            sql += " AND step=?"
            params.append(str(step))
        sql += " ORDER BY step, chunk_index"
        with self._read_ctx() as conn:
            return [dict(row) for row in
                    conn.execute(sql, params).fetchall()]

    def notification_summary(self, vote_id: str,
                             step: str = "notify") -> dict[str, int]:
        counts = {"rows": 0, "sent": 0, "pending": 0, "sending": 0,
                  "failed": 0, "cancelled": 0}
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT state, COUNT(*) AS n FROM "
                f"{SHOP_VOTE_NOTIFICATIONS_TABLE} WHERE vote_id=? AND step=? "
                "GROUP BY state", (str(vote_id), str(step))).fetchall()
        for row in rows:
            state = str(row["state"])
            count = int(row["n"])
            counts["rows"] += count
            if state in counts:
                counts[state] = count
        return counts

    def recover_stale_notifications(self, stale_before: int) -> list[dict]:
        """Resolve crashed ``sending`` rows.

        A mass mention whose outcome is unknown is terminally failed (never
        auto-repeated); a plain message is reclaimed as ``pending``.
        """
        failed: list[dict] = []
        with self.atomic():
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_VOTE_NOTIFICATIONS_TABLE} "
                "WHERE state='sending' AND COALESCE(claimed_at, 0) <= ?",
                (int(stale_before),)).fetchall()
            for row in rows:
                if str(row["delivery_kind"]) == "mention_batch":
                    self._conn.execute(
                        f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                        "state='failed', last_error='delivery_unknown', "
                        "claim_token='', claimed_at=NULL "
                        "WHERE vote_id=? AND step=? AND chunk_index=? "
                        "AND state='sending'",
                        (str(row["vote_id"]), str(row["step"]),
                         int(row["chunk_index"])))
                    failed.append(dict(row))
                else:
                    self._conn.execute(
                        f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                        "state='pending', claim_token='', claimed_at=NULL "
                        "WHERE vote_id=? AND step=? AND chunk_index=? "
                        "AND state='sending'",
                        (str(row["vote_id"]), str(row["step"]),
                         int(row["chunk_index"])))
        return failed

    def claim_notification(self, now: int, *,
                           exclude_chat_ids: Iterable[int] = (),
                           delivery_kind: str | None = None,
                           coverage_marker: str | None = None) -> dict | None:
        """CAS-claim one due chunk, at most one per chat per call.

        ``delivery_kind``/``coverage_marker`` narrow the claim to one contract
        (the new rich notification uses ``mention_batch`` + its version marker),
        so legacy adaptive rows that may still exist in the additive table are
        never replayed by the new coordinator.

        The claim is fenced on the owning vote still being ``open``: once
        finalization has begun (``finalizing``) or the vote became terminal, a
        planned chunk is never claimed and therefore never sent stale.
        """
        excluded = {int(item) for item in exclude_chat_ids}
        placeholders = ",".join("?" * len(excluded))
        sql = (f"SELECT * FROM {SHOP_VOTE_NOTIFICATIONS_TABLE} "
               "WHERE state='pending' "
               "AND (next_attempt_at IS NULL OR next_attempt_at <= ?) "
               f"AND vote_id IN (SELECT vote_id FROM {SHOP_VOTES_TABLE} "
               "WHERE state = ?)")
        params: list[Any] = [int(now), VOTE_OPEN]
        if excluded:
            sql += f" AND chat_id NOT IN ({placeholders})"
            params.extend(sorted(excluded))
        if delivery_kind is not None:
            sql += " AND delivery_kind = ?"
            params.append(str(delivery_kind))
        if coverage_marker is not None:
            # ``_json`` uses compact separators; match the exact key:value.
            sql += " AND coverage_json LIKE ?"
            params.append(f'%"{str(coverage_marker)}"%')
        sql += " ORDER BY COALESCE(next_attempt_at, 0), vote_id, step, chunk_index LIMIT 1"
        with self.atomic():
            row = self._conn.execute(sql, params).fetchone()
            if row is None:
                return None
            token = uuid.uuid4().hex
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                "state='sending', claim_token=?, claimed_at=?, "
                "attempt=attempt+1 WHERE vote_id=? AND step=? AND "
                "chunk_index=? AND state='pending'",
                (token, int(now), str(row["vote_id"]), str(row["step"]),
                 int(row["chunk_index"])))
            if int(cursor.rowcount or 0) <= 0:
                return None
            fresh = self._conn.execute(
                f"SELECT * FROM {SHOP_VOTE_NOTIFICATIONS_TABLE} "
                "WHERE vote_id=? AND step=? AND chunk_index=?",
                (str(row["vote_id"]), str(row["step"]),
                 int(row["chunk_index"]))).fetchone()
        return dict(fresh) if fresh is not None else None

    def mark_notification_sent(self, vote_id: str, step: str,
                               chunk_index: int, *, message_id: int,
                               now: int) -> bool:
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                "state='sent', sent_at=?, message_id=?, last_error='', "
                "claim_token='', claimed_at=NULL WHERE vote_id=? AND step=? "
                "AND chunk_index=? AND state='sending'",
                (int(now), int(message_id), str(vote_id), str(step),
                 int(chunk_index)))
            return int(cursor.rowcount or 0) > 0

    def retry_notification(self, vote_id: str, step: str, chunk_index: int,
                           *, next_attempt_at: int, error: str) -> bool:
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                "state='pending', next_attempt_at=?, last_error=?, "
                "claim_token='', claimed_at=NULL WHERE vote_id=? AND step=? "
                "AND chunk_index=? AND state='sending'",
                (int(next_attempt_at), str(error)[:200], str(vote_id),
                 str(step), int(chunk_index)))
            return int(cursor.rowcount or 0) > 0

    def fail_notification(self, vote_id: str, step: str, chunk_index: int,
                          *, error: str) -> bool:
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                "state='failed', last_error=?, claim_token='', claimed_at=NULL "
                "WHERE vote_id=? AND step=? AND chunk_index=? "
                "AND state IN ('pending','sending')",
                (str(error)[:200], str(vote_id), str(step),
                 int(chunk_index)))
            return int(cursor.rowcount or 0) > 0

    def cancel_notifications(self, vote_id: str, *,
                             reason: str = "vote_terminal") -> int:
        """Cancel not-yet-sent chunks; an in-flight send may still finish."""
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                "state='cancelled', last_error=?, claim_token='', "
                "claimed_at=NULL WHERE vote_id=? AND state='pending'",
                (str(reason)[:200], str(vote_id)))
            return int(cursor.rowcount or 0)

    def cancel_notification_row(self, vote_id: str, step: str,
                                chunk_index: int, *,
                                reason: str = "vote_terminal") -> bool:
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                "state='cancelled', last_error=?, claim_token='', "
                "claimed_at=NULL WHERE vote_id=? AND step=? AND "
                "chunk_index=? AND state IN ('pending','sending')",
                (str(reason)[:200], str(vote_id), str(step),
                 int(chunk_index)))
            return int(cursor.rowcount or 0) > 0

    def pace_notifications(self, chat_id: int, *, not_before: int) -> int:
        """Per-chat Telegram pacing: delay the next chunk, do not drop it."""
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                "next_attempt_at = CASE "
                "WHEN next_attempt_at IS NULL OR next_attempt_at < ? "
                "THEN ? ELSE next_attempt_at END "
                "WHERE chat_id=? AND state='pending'",
                (int(not_before), int(not_before), int(chat_id)))
            return int(cursor.rowcount or 0)

    def cancel_terminal_notifications(self, *,
                                      reason: str = "vote_terminal") -> int:
        """Cancel pending chunks for votes that are terminal or finalizing.

        A rich notification is only meaningful while the poll is open.  From
        the notification's point of view finalization is a terminal boundary:
        once ``open -> finalizing`` happens, an unsent plan must never be
        delivered, even if it was planned after the finalizer's own cancel.
        """
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                "state='cancelled', last_error=? "
                "WHERE state='pending' AND vote_id IN (SELECT vote_id FROM "
                f"{SHOP_VOTES_TABLE} WHERE state IN (?,?,?,?,?,?))",
                (str(reason)[:200], VOTE_REJECTED, VOTE_EXECUTED,
                 VOTE_CANCELLED, VOTE_FAILED, VOTE_EXPIRED, VOTE_FINALIZING))
            return int(cursor.rowcount or 0)

    def cancel_legacy_notifications(self, *,
                                    reason: str = "legacy_contract") -> int:
        """Stop undelivered adaptive rows from the retired notifier.

        The additive outbox table still exists, so a pending row written by the
        removed adaptive mechanism (severity/strategy/reminder) is explicitly
        cancelled instead of being replayed by the new rich coordinator.  New
        rows are identified by their ``rich_v1`` coverage marker.
        """
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                "state='cancelled', last_error=? "
                "WHERE state='pending' AND "
                "coverage_json NOT LIKE '%\"contract\":\"rich_v1\"%'",
                (str(reason)[:200],))
            return int(cursor.rowcount or 0)

    def set_notification_marker(self, vote_id: str, *,
                                notified_at: int | None = None,
                                reminded_at: int | None = None,
                                pinned_message_id: int | None = None) -> bool:
        sets: list[str] = []
        params: list[Any] = []
        if notified_at is not None:
            sets.append("notified_at=COALESCE(notified_at, ?)")
            params.append(int(notified_at))
        if reminded_at is not None:
            sets.append("reminded_at=COALESCE(reminded_at, ?)")
            params.append(int(reminded_at))
        if pinned_message_id is not None:
            sets.append("pinned_message_id=COALESCE(pinned_message_id, ?)")
            params.append(int(pinned_message_id))
        if not sets:
            return False
        params.append(str(vote_id))
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET {', '.join(sets)} "
                "WHERE vote_id=?", params)
            return int(cursor.rowcount or 0) > 0

    def merge_notification_json(self, vote_id: str,
                                patch: Mapping[str, Any]) -> bool:
        with self.atomic():
            row = self._conn.execute(
                f"SELECT notification_json FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
            if row is None:
                return False
            current = _loads(row["notification_json"], {})
            if not isinstance(current, dict):
                current = {}
            current.update(dict(patch))
            self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET notification_json=? "
                "WHERE vote_id=?", (_json(current), str(vote_id)))
            return True

    # -- durable notification-plan claim (one planner per vote) --------------
    def claim_notification_plan(self, vote_id: str, *, token: str, now: int,
                                lease_seconds: int = 180,
                                mode: str = "") -> dict | None:
        """Atomically claim the one notification plan for an open vote.

        Rich-recipient planning must happen exactly once: two concurrent
        publishers (or a publisher racing the recovery tick) that each read the
        roster and insert chunks can otherwise merge different recipient
        snapshots into the same outbox.  The claim is a compare-and-set on
        ``notification_json.plan_claim`` inside the same ``BEGIN IMMEDIATE``
        used by the rest of the store, so only one caller may resolve the roster
        and insert chunks.  A crashed claim is re-claimable after its lease; a
        completed claim is never repeated.  Non-open votes are not plannable.
        """
        with self.atomic():
            row = self._conn.execute(
                f"SELECT state, notification_json FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
            if row is None:
                return None
            if str(row["state"]) != VOTE_OPEN:
                return None
            current = _loads(row["notification_json"], {})
            if not isinstance(current, dict):
                current = {}
            claim = current.get("plan_claim")
            if not isinstance(claim, dict):
                claim = {}
            state = str(claim.get("state") or "")
            if state == "done":
                return None
            claimed_at = _as_int(claim.get("claimed_at")) or 0
            previous_lease = _as_int(claim.get("lease_seconds")) or int(
                lease_seconds)
            if state == "claiming" and claimed_at + previous_lease > int(now):
                return None
            retry_at = _as_int(claim.get("retry_at")) or 0
            if state == "failed" and retry_at > int(now):
                return None
            attempts = int(claim.get("attempts") or 0) + 1
            claim.update({"state": "claiming", "token": str(token),
                          "claimed_at": int(now), "attempts": attempts,
                          "lease_seconds": max(1, int(lease_seconds)),
                          "mode": str(mode)})
            claim.pop("retry_at", None)
            claim.pop("last_error", None)
            current["plan_claim"] = claim
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET notification_json=?, "
                "updated_at=? WHERE vote_id=? AND state=?",
                (_json(current), self._now(), str(vote_id), VOTE_OPEN))
            if int(cursor.rowcount or 0) <= 0:
                return None
            return {"attempt": attempts, "notification": current}

    def release_notification_plan(self, vote_id: str, *, token: str, now: int,
                                  reason: str = "plan_error",
                                  retry_after: int = 60) -> bool:
        """Release a claim after a transient failure with a bounded retry.

        The plan stays unsealed: a later claim (after ``retry_after``) may try
        again, so a registry/DB hiccup never becomes a permanent empty plan.
        """
        with self.atomic():
            row = self._conn.execute(
                f"SELECT notification_json FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
            if row is None:
                return False
            current = _loads(row["notification_json"], {})
            if not isinstance(current, dict):
                current = {}
            claim = current.get("plan_claim")
            if not isinstance(claim, dict) or str(
                    claim.get("token") or "") != str(token):
                return False
            claim.update({"state": "failed", "last_error": str(reason)[:200],
                          "retry_at": int(now) + max(1, int(retry_after))})
            current["plan_claim"] = claim
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET notification_json=?, "
                "updated_at=? WHERE vote_id=?",
                (_json(current), self._now(), str(vote_id)))
            return int(cursor.rowcount or 0) > 0

    def finish_notification_plan(self, vote_id: str, *, token: str, now: int,
                                 patch: Mapping[str, Any] | None = None
                                 ) -> bool:
        """Complete a claimed plan; only the claim token holder may finish."""
        with self.atomic():
            row = self._conn.execute(
                f"SELECT notification_json FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
            if row is None:
                return False
            current = _loads(row["notification_json"], {})
            if not isinstance(current, dict):
                current = {}
            claim = current.get("plan_claim")
            if not isinstance(claim, dict) or str(
                    claim.get("token") or "") != str(token):
                return False
            if patch:
                current.update(dict(patch))
            claim.update({"state": "done", "finished_at": int(now)})
            current["plan_claim"] = claim
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET notification_json=?, "
                "updated_at=? WHERE vote_id=?",
                (_json(current), self._now(), str(vote_id)))
            return int(cursor.rowcount or 0) > 0

    def commit_notification_plan(
            self, vote_id: str, *, token: str, now: int,
            rows: Iterable[Mapping[str, Any]],
            patch: Mapping[str, Any] | None = None) -> int:
        """Atomically verify the claim, insert every chunk and seal the plan.

        This is the only path that writes a non-empty rich plan.  The token is
        re-checked inside the same ``BEGIN IMMEDIATE`` that inserts the chunks
        and updates ``notification_json``; a planner whose lease expired and was
        overtaken cannot append rows or mark a partial plan complete.  The
        already-inserted rows are therefore always one complete snapshot.
        Raises :class:`NotificationPlanFenced` when the claim was lost.
        """
        inserted = 0
        with self.atomic():
            row = self._conn.execute(
                f"SELECT state, notification_json FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
            if row is None or str(row["state"]) != VOTE_OPEN:
                raise NotificationPlanFenced("vote_not_open")
            current = _loads(row["notification_json"], {})
            if not isinstance(current, dict):
                current = {}
            claim = current.get("plan_claim")
            if (not isinstance(claim, dict)
                    or str(claim.get("token") or "") != str(token)
                    or str(claim.get("state") or "") != "claiming"):
                raise NotificationPlanFenced("claim_lost")
            for item in rows:
                cursor = self._conn.execute(
                    f"INSERT INTO {SHOP_VOTE_NOTIFICATIONS_TABLE} "
                    "(vote_id, step, chunk_index, chunk_count, chat_id, "
                    "delivery_kind, state, attempt, coverage_json) "
                    "VALUES (?,?,?,?,?,?, 'pending', 0, ?) "
                    "ON CONFLICT(vote_id, step, chunk_index) DO NOTHING",
                    (str(item["vote_id"]), str(item["step"]),
                     int(item["chunk_index"]), int(item["chunk_count"]),
                     int(item["chat_id"]), str(item["delivery_kind"]),
                     _json(dict(item.get("coverage") or {}))))
                inserted += int(cursor.rowcount or 0)
            if patch:
                current.update(dict(patch))
            claim.update({"state": "done", "finished_at": int(now)})
            current["plan_claim"] = claim
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET notification_json=?, "
                "updated_at=? WHERE vote_id=? AND state=?",
                (_json(current), self._now(), str(vote_id), VOTE_OPEN))
            if int(cursor.rowcount or 0) <= 0:
                raise NotificationPlanFenced("vote_state_changed")
        return inserted

    def cancel_notification_rows(self, vote_id: str, *,
                                 step: str | None = None,
                                 reason: str = "plan_incomplete",
                                 include_sending: bool = True) -> int:
        """Cancel a vote's unsent chunks (optionally an in-flight claim).

        Used by the finalization/cancel fence and by incomplete-plan recovery.
        A claimed ``sending`` row is cancelled; the delivery path re-checks the
        vote/plan state before transport, so a stale mention is not dispatched.
        """
        states = ("pending", "sending") if include_sending else ("pending",)
        placeholders = ",".join("?" * len(states))
        sql = (f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
               "state='cancelled', last_error=?, claim_token='', "
               "claimed_at=NULL WHERE vote_id=? "
               f"AND state IN ({placeholders})")
        params: list[Any] = [str(reason)[:200], str(vote_id), *states]
        if step is not None:
            sql += " AND step=?"
            params.append(str(step))
        with self.atomic():
            cursor = self._conn.execute(sql, params)
            return int(cursor.rowcount or 0)

    def discard_unsent_notification_rows(self, vote_id: str, *,
                                         step: str = "notify") -> int:
        """Discard only this vote's unsent rich rows after a fence/reset.

        Never touches ``sent``/``sending`` or any other vote/step; used to
        recover from an incomplete plan without deleting delivered evidence or
        business history.
        """
        with self.atomic():
            cursor = self._conn.execute(
                f"DELETE FROM {SHOP_VOTE_NOTIFICATIONS_TABLE} "
                "WHERE vote_id=? AND step=? AND delivery_kind='mention_batch' "
                "AND state IN ('pending','cancelled','failed') "
                "AND coverage_json LIKE '%rich_v1%'",
                (str(vote_id), str(step)))
            return int(cursor.rowcount or 0)

    def begin_notification_dispatch(
            self, vote_id: str, *, token: str, now: int,
            lease_seconds: int = 120) -> str:
        """Claim the right to make one transport call for an open vote.

        Returns a typed boundary result:

        * ``ok`` — this caller owns the next transport call;
        * ``busy`` — another dispatch for the same still-open vote holds a
          fresh lease; the caller must release its outbox claim back to
          ``pending`` and retry after the lease, never cancel the chunk;
        * ``not_open`` — finalization/cancel won; no transport may start;
        * ``no_plan``/``missing`` — no complete plan or no vote row.

        This CAS is the dispatch boundary: the finalizer transitions
        ``open -> finalizing`` and then waits for this dispatch to resolve.  If
        finalization commits first, this method refuses, so no new transport
        call can begin after the terminal transition.  A crashed dispatch is
        re-claimable only after its lease; the vote state must still be open.
        """
        with self.atomic():
            row = self._conn.execute(
                f"SELECT state, notification_json FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
            if row is None:
                return DISPATCH_MISSING
            if str(row["state"]) != VOTE_OPEN:
                return DISPATCH_NOT_OPEN
            current = _loads(row["notification_json"], {})
            if not isinstance(current, dict):
                current = {}
            claim = current.get("plan_claim")
            if (not isinstance(claim, dict)
                    or str(claim.get("state") or "") != "done"):
                return DISPATCH_NO_PLAN
            dispatch = current.get("dispatch")
            if not isinstance(dispatch, dict):
                dispatch = {}
            state = str(dispatch.get("state") or "")
            started_at = _as_int(dispatch.get("started_at")) or 0
            previous_lease = _as_int(dispatch.get("lease_seconds")) or int(
                lease_seconds)
            if state == "in_flight" and started_at + previous_lease > int(now):
                return DISPATCH_BUSY
            generation = int(dispatch.get("generation") or 0) + 1
            current["dispatch"] = {
                "state": "in_flight", "token": str(token),
                "started_at": int(now), "lease_seconds": max(
                    1, int(lease_seconds)), "generation": generation,
            }
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET notification_json=?, "
                "updated_at=? WHERE vote_id=? AND state=?",
                (_json(current), self._now(), str(vote_id), VOTE_OPEN))
            if int(cursor.rowcount or 0) <= 0:
                return DISPATCH_NOT_OPEN
            return DISPATCH_OK

    def resolve_notification_dispatch(
            self, vote_id: str, *, token: str, step: str, chunk_index: int,
            outcome: str, now: int, message_id: int | None = None,
            error: str = "", retry_at: int | None = None) -> str:
        """Resolve the in-flight transport call and record its row honestly.

        ``sent`` marks the outbox row sent and writes ``rich_sent`` in the same
        transaction that releases dispatch ownership, so finalization either
        sees a complete sent record or a known failure.  If the finalizer
        already abandoned the dispatch after its bounded wait, this returns
        ``late_unknown`` and records the late result as unknown/failed, never as
        a valid delivered notification.
        """
        with self.atomic():
            row = self._conn.execute(
                f"SELECT notification_json FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
            if row is None:
                return "missing"
            current = _loads(row["notification_json"], {})
            if not isinstance(current, dict):
                current = {}
            dispatch = current.get("dispatch")
            if (not isinstance(dispatch, dict)
                    or str(dispatch.get("token") or "") != str(token)):
                return "stale"
            state = str(dispatch.get("state") or "")
            if state == "abandoned":
                dispatch.update({"state": "late_resolved", "outcome": "unknown",
                                 "resolved_at": int(now),
                                 "last_error": "late_after_terminal"})
                current["dispatch"] = dispatch
                current["rich_unknown"] = True
                current["rich_dispatch_late"] = True
                self._conn.execute(
                    f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                    "state='failed', last_error='late_after_terminal', "
                    "claim_token='', claimed_at=NULL WHERE vote_id=? AND "
                    "step=? AND chunk_index=? AND state IN "
                    "('pending','sending','cancelled')",
                    (str(vote_id), str(step), int(chunk_index)))
                self._conn.execute(
                    f"UPDATE {SHOP_VOTES_TABLE} SET notification_json=?, "
                    "updated_at=? WHERE vote_id=?",
                    (_json(current), self._now(), str(vote_id)))
                return "late_unknown"
            if state != "in_flight":
                return "already_resolved"
            dispatch.update({"state": "resolved", "outcome": str(outcome),
                             "resolved_at": int(now)})
            if outcome == "sent":
                current["rich_sent_at"] = int(now)
                current["rich_sent"] = True
                current["rich_message_id"] = (int(message_id)
                                             if message_id is not None else None)
                current.pop("rich_error", None)
                self._conn.execute(
                    f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                    "state='sent', sent_at=?, message_id=?, last_error='', "
                    "claim_token='', claimed_at=NULL WHERE vote_id=? AND "
                    "step=? AND chunk_index=? AND state IN "
                    "('sending','cancelled')",
                    (int(now), (int(message_id)
                                if message_id is not None else None),
                     str(vote_id), str(step), int(chunk_index)))
            elif outcome == "retry":
                next_at = int(retry_at) if retry_at is not None else int(now)
                current["rich_error"] = str(error)[:200]
                self._conn.execute(
                    f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                    "state='pending', next_attempt_at=?, last_error=?, "
                    "claim_token='', claimed_at=NULL WHERE vote_id=? AND "
                    "step=? AND chunk_index=? AND state IN "
                    "('sending','cancelled')",
                    (next_at, str(error)[:200], str(vote_id), str(step),
                     int(chunk_index)))
            else:
                current["rich_failed"] = True
                current["rich_error"] = str(error)[:200]
                self._conn.execute(
                    f"UPDATE {SHOP_VOTE_NOTIFICATIONS_TABLE} SET "
                    "state='failed', last_error=?, claim_token='', "
                    "claimed_at=NULL WHERE vote_id=? AND step=? AND "
                    "chunk_index=? AND state IN ('sending','cancelled')",
                    (str(error)[:200], str(vote_id), str(step),
                     int(chunk_index)))
            current["dispatch"] = dispatch
            self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET notification_json=?, "
                "updated_at=? WHERE vote_id=?",
                (_json(current), self._now(), str(vote_id)))
        return str(outcome)

    def abandon_notification_dispatch(self, vote_id: str, *, now: int,
                                      reason: str = "finalize_timeout") -> bool:
        """Bounded-wait timeout: mark the in-flight dispatch unknown/abandoned.

        The transport call may still finish later; its resolution is recorded
        as late/unknown and can never become ``rich_sent`` or a valid delivery
        after the terminal transition.
        """
        with self.atomic():
            row = self._conn.execute(
                f"SELECT notification_json FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
            if row is None:
                return False
            current = _loads(row["notification_json"], {})
            if not isinstance(current, dict):
                current = {}
            dispatch = current.get("dispatch")
            if (not isinstance(dispatch, dict)
                    or str(dispatch.get("state") or "") != "in_flight"):
                return False
            dispatch.update({"state": "abandoned", "abandoned_at": int(now),
                             "last_error": str(reason)[:200]})
            current["dispatch"] = dispatch
            current["rich_unknown"] = True
            current["rich_dispatch_abandoned"] = True
            cursor = self._conn.execute(
                f"UPDATE {SHOP_VOTES_TABLE} SET notification_json=?, "
                "updated_at=? WHERE vote_id=?",
                (_json(current), self._now(), str(vote_id)))
            return int(cursor.rowcount or 0) > 0

    def notification_dispatch_state(self, vote_id: str) -> dict:
        """Read-only dispatch ownership snapshot for the bounded finalizer wait."""
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT notification_json FROM {SHOP_VOTES_TABLE} "
                "WHERE vote_id=?", (str(vote_id),)).fetchone()
        if row is None:
            return {}
        current = _loads(row["notification_json"], {})
        dispatch = (current.get("dispatch")
                    if isinstance(current, dict) else None)
        return dict(dispatch) if isinstance(dispatch, dict) else {}

    def open_votes_with_notifications(self) -> list[VoteRecord]:
        with self._read_ctx() as conn:
            rows = conn.execute(
                f"SELECT {_VOTE_COLUMNS} FROM {SHOP_VOTES_TABLE} "
                "WHERE state=? AND notification_json <> '{}' "
                "ORDER BY closes_at", (VOTE_OPEN,)).fetchall()
        return [_vote_from_row(row) for row in rows]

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
                "WHERE state=? AND expires_at<=? ORDER BY expires_at LIMIT ?",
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
                "created_at, updated_at, revision) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (session.session_id, int(session.user_id),
                 int(session.chat_id), session.product_key, session.state,
                 session.proposal_text, _json(dict(session.intent)),
                 _json(list(session.missing)), _json(dict(session.preview)),
                 session.question, session.order_id,
                 session.prompt_message_id, int(session.expires_at),
                 int(session.created_at), int(session.updated_at),
                 int(session.revision)))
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
            revision=int(row["revision"] or 1))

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
                       expected_state: str | None = None,
                       expected_revision: int | None = None) -> bool:
        sets = ["updated_at=?"]
        params: list[Any] = [self._now()]
        if state is not None:
            sets.append("state=?")
            params.append(str(state))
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
                       product_key: str) -> CheckoutSession | None:
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT * FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE user_id=? AND chat_id=? AND product_key=? "
                "AND state IN (?,?,?) ORDER BY updated_at DESC LIMIT 1",
                (int(user_id), int(chat_id), str(product_key),
                 SESSION_COLLECTING, SESSION_PREVIEW,
                 SESSION_PURCHASING)).fetchone()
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
                          message_id: int) -> CheckoutSession | None:
        """Сеанс, которому принадлежит заданный уточняющий вопрос бота."""
        with self._read_ctx() as conn:
            row = conn.execute(
                f"SELECT * FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE chat_id=? AND prompt_message_id=? "
                "AND state IN (?,?) ORDER BY updated_at DESC LIMIT 1",
                (int(chat_id), int(message_id), SESSION_COLLECTING,
                 SESSION_PREVIEW)).fetchone()
        return self._session_from_row(row) if row is not None else None

    def latest_open_session(self, *, user_id: int, chat_id: int,
                            product_key: str | None = None
                            ) -> CheckoutSession | None:
        """Most recent collecting/preview session of this buyer in this chat.

        Used to reattach a durable intake after a transient panel-draft write
        failure or a restart.  It is not a second registry: the same
        ``shop_checkout_sessions`` row and the same session id are reused.
        """
        sql = (f"SELECT * FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
               "WHERE user_id=? AND chat_id=? AND state IN (?,?) ")
        params: list[Any] = [int(user_id), int(chat_id), SESSION_COLLECTING,
                             SESSION_PREVIEW]
        if product_key:
            sql += "AND product_key=? "
            params.append(str(product_key))
        sql += "ORDER BY updated_at DESC LIMIT 1"
        with self._read_ctx() as conn:
            row = conn.execute(sql, params).fetchone()
        return self._session_from_row(row) if row is not None else None

    def expire_sessions(self, now: int, *, limit: int = 50) -> int:
        """Закрыть просроченные collecting/preview/purchasing (cleanup)."""
        with self.atomic():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_CHECKOUT_SESSIONS_TABLE} SET state=?, "
                "updated_at=? WHERE session_id IN ("
                f"SELECT session_id FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE state IN (?,?,?) AND expires_at<=? LIMIT ?)",
                (SESSION_EXPIRED, int(now), SESSION_COLLECTING,
                 SESSION_PREVIEW, SESSION_PURCHASING, int(now), int(limit)))
            return int(cursor.rowcount or 0)

    def purge_sessions(self, older_than: int, *, limit: int = 100) -> int:
        """Удалить закрытые/зависшие сеансы старше срока (без истории)."""
        with self.atomic():
            cursor = self._conn.execute(
                f"DELETE FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE session_id IN ("
                f"SELECT session_id FROM {SHOP_CHECKOUT_SESSIONS_TABLE} "
                "WHERE state IN (?,?,?,?,?) AND updated_at<=? LIMIT ?)",
                (SESSION_PURCHASED, SESSION_CANCELLED, SESSION_EXPIRED,
                 SESSION_COLLECTING, SESSION_PURCHASING, int(older_than),
                 int(limit)))
            return int(cursor.rowcount or 0)


__all__ = [
    "Ballot", "CheckoutSession", "DECISION_OWNER_CONFIRMATION",
    "DECISION_OWNER_DIRECT", "DECISION_POLL", "DECISION_UNPUBLISHABLE",
    "DEFAULT_ADAPTIVE_QUORUM",
    "DEFAULT_MICROGROUP_OWNER_CONFIRMATION", "FINALIZABLE_STATES",
    "KIND_MODERATION", "KIND_PERSONALITY", "MAX_POLL_SECONDS",
    "MESSAGE_DELETE_WINDOW_SECONDS", "MICROGROUP_MAX_PARTICIPANTS",
    "MIN_POLL_SECONDS", "ModerationRule", "OPTION_NO", "OPTION_YES",
    "NOTIFICATION_MODES", "NOTIFICATION_MODE_KEY",
    "NOTIFICATION_MODE_PIN_AND_MENTIONS", "NOTIFICATION_MODE_PIN_ONLY",
    "DEFAULT_NOTIFICATION_MODE", "normalize_notification_mode",
    "notification_mode_from_values",
    "DISPATCH_OK", "DISPATCH_NOT_OPEN", "DISPATCH_BUSY",
    "DISPATCH_NO_PLAN", "DISPATCH_MISSING", "NotificationPlanFenced",
    "PUBLISHED_STATES", "RULE_ACTIVE", "RULE_CANCELLED", "RULE_COMPLETED",
    "RULE_FAILED", "SESSION_CANCELLED", "SESSION_COLLECTING", "SESSION_EXPIRED",
    "SESSION_PREVIEW", "SESSION_PURCHASED", "SHOP_CHECKOUT_SESSIONS_TABLE",
    "SHOP_MODERATION_RULES_TABLE", "SHOP_VOTES_DDL_ALL",
    "SHOP_VOTES_INDEX_DDL", "SHOP_VOTES_MIGRATION_STEP_NAME",
    "SHOP_VOTES_SCHEMA_VERSION", "SHOP_VOTES_TABLE", "SHOP_VOTE_BALLOTS_TABLE",
    "SHOP_VOTE_EVENTS_TABLE", "SHOP_VOTE_NOTIFICATIONS_DDL",
    "SHOP_VOTE_NOTIFICATIONS_TABLE", "SHOP_VOTE_POLICY_MIGRATION_STEP_NAME",
    "SHOP_VOTE_POLICY_TRIGGERS", "SHOP_VOTES_ADDITIVE_COLUMNS",
    "SHOP_VOTES_SCHEMA_DDL_ALL", "ShopVoteStore", "TERMINAL_VOTE_STATES",
    "VOTE_APPROVED", "VOTE_CANCELLED", "VOTE_EXECUTED", "VOTE_FAILED",
    "VOTE_FINALIZING", "VOTE_KINDS", "VOTE_OPEN", "VOTE_PUBLISHING",
    "VOTE_REJECTED", "VOTE_STATES", "VOTE_EXPIRED", "VotePolicy",
    "VOTE_GRANT_MARGIN_SECONDS", "vote_grant_term_seconds",
    "VoteRecord", "decision_mode_of", "ensure_schema", "is_microgroup",
    "now_ts", "resolve_quorum", "vote_policy",
    "TIMER_ACTION_KINDS", "TIMER_KINDS", "TIMER_LONG_ACTIONS",
    "TIMER_ONE_OFF_ACTIONS", "TIMER_REVERSE_ACTIONS",
    "canonical_timer_actions", "preview_vote_timer", "preview_timers_view",
    "resolve_vote_timer_detail",
    "timer_action_kind", "timer_settings_view", "validate_timers_config",
]
