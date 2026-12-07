"""EPIC-LIVING-PERSONALITY §3 — read-only профиль участия беседы.

Единственный источник данных — уже существующие таблицы и серверный код:

* ``users_meta`` (кто писал боту) — персональная часть/ростер;
* ``smart_messages(chat_id, timestamp)`` — наблюдаемая активность и
  распределения (не online/read-receipt);
* ``shop_votes`` + ``shop_vote_ballots`` — прошлая явка и время первого
  голоса;
* Bot API ``getChatMemberCount`` / ``getChatAdministrators(return_bots=True)``
  / ``getChatMember`` — население и подтверждённые идентичности.

Второй таблицы участников, второго store, online-статуса и read receipt нет.
Профиль read-only; собирается по TTL ``shop.votes.profile_cache_seconds``
(заводской default 300 с), чтобы каждый опрос не пересканировал историю.

Неизвестное значение — ``None`` + причина в ``unknown_reasons``; ошибка
Telegram/БД не подменяется нулём и не понижает требования молча. Явка и
латентность первого голоса считаются только по достоверным данным
(``first_cast_at``/``updated_at <= 0`` исключается).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import zoneinfo
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from services import hot_config as hot
from services.action_grants import SCOPE_GLOBAL, scope_key_for
from services.chat_clock import resolve_chat_timezone
from services.shop_moderation_intent import chat_population
from services.shop_votes import (
    VOTE_APPROVED,
    VOTE_EXECUTED,
    VOTE_EXPIRED,
    VOTE_REJECTED,
    VoteRecord,
)

logger = logging.getLogger(__name__)

PROFILE_CACHE_SECONDS_KEY = "shop.votes.profile_cache_seconds"
PROFILE_CACHE_SECONDS_DEFAULT = 300

#: Окно агрегатов активности. Это аналитическое окно (owner §3 разрешает
#: временные окна), а не универсальное определение «активного участника».
PROFILE_WINDOW_DAYS = 30
_HOUR = 3600
_DAY = 86400

#: Нижняя граница ростера из контракта §2.1: min(5, voter_upper_bound).
ROSTER_MIN_CONFIRMED = 5

#: Голосования, по которым считается фактическая явка/латентность.
#: cancelled/failed не являются состоявшимся решением и не входят.
_CLOSED_VOTE_STATES = frozenset({
    VOTE_APPROVED, VOTE_REJECTED, VOTE_EXECUTED, VOTE_EXPIRED,
})

#: Авто-стадии users_meta, означающие регулярное участие в обсуждениях.
_REGULAR_STAGES = frozenset({"regular", "veteran"})

#: Порог качества профиля. В документе example ``confidence=0.71`` —
#: ``partial``, поэтому complete начинается строго выше 0.71 (0.75).
_COMPLETE_CONFIDENCE = 0.75
_PARTIAL_CONFIDENCE = 0.5

_PRESENT_STATUSES = frozenset({"creator", "administrator", "member"})
_ABSENT_STATUSES = frozenset({"left", "kicked"})

#: The canonical directory's sync state uses this completeness token when the
#: full participant list was proven (Telegram count reached page by page).
_REGISTRY_COMPLETENESS_FULL = "full"


@dataclass(frozen=True)
class ActiveVoteRef:
    """Незавершённое голосование в форме, безопасной для planner input."""

    vote_id: str
    kind: str
    target_key: str          # opaque, без user_id
    target_scope: str        # member | message | chat
    opens_at: int
    closes_at: int
    state: str


@dataclass(frozen=True)
class ChatParticipationProfile:
    """Типизированный профиль участия (контракт §2.1, r5)."""

    chat_id: int
    computed_at: int
    window_days: int
    # ── население: один канонический electorate ─────────────────────────
    eligible_voters: int | None
    eligible_source: str             # chat_member_count | unknown
    confirmed_people: int | None
    known_bots: int | None
    unaccounted_people: int | None
    voter_upper_bound: int | None
    identity_coverage: float | None
    roster_quality: str              # complete | partial | sparse | unknown
    participant_count: int | None
    restricted_members: int | None
    # ── наблюдаемая активность (НЕ online) ──────────────────────────────
    active_1h: int | None
    active_24h: int | None
    active_7d: int | None
    active_30d: int | None
    regular_participants: int | None
    hourly_activity: tuple[int, ...] | None
    weekday_activity: tuple[int, ...] | None
    # ── голосования ─────────────────────────────────────────────────────
    votes_observed: int
    typical_turnout: float | None
    typical_first_vote_seconds: float | None
    last_vote_at: int | None
    active_votes: tuple[ActiveVoteRef, ...]
    # ── качество ────────────────────────────────────────────────────────
    data_quality: str                # complete | partial | sparse | unknown
    confidence: float
    unknown_reasons: tuple[str, ...]
    sources: tuple[str, ...]


def _profile_cache_seconds() -> int:
    raw = hot.get(PROFILE_CACHE_SECONDS_KEY, PROFILE_CACHE_SECONDS_DEFAULT)
    if isinstance(raw, bool):
        return PROFILE_CACHE_SECONDS_DEFAULT
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return PROFILE_CACHE_SECONDS_DEFAULT
    return value if value >= 0 else PROFILE_CACHE_SECONDS_DEFAULT


def _int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _row_is_bot(row: Any) -> bool:
    """Bot flag from a canonical identity/membership row (dict or Row)."""
    value = _row_value(row, "is_bot")
    if isinstance(value, bool):
        return value
    try:
        return int(value or 0) != 0
    except (TypeError, ValueError):
        return False


def _row_value(row: Any, key: str) -> Any:
    """Read one column from a sqlite Row or a plain mapping."""
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return getattr(row, key, None)


def _row_status(row: Any) -> str:
    return str(_row_value(row, "membership_status") or "").casefold()


def _row_is_present(row: Any) -> bool:
    """Canonical current-membership fact (positive or negative)."""
    status = _row_status(row)
    value = _row_value(row, "membership_is_member")
    if status in _ABSENT_STATUSES or value in (0, False):
        return False
    return status in _PRESENT_STATUSES or value in (1, True)


def _status_value(member: Any) -> str:
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status) or "")


def _member_is_present(member: Any) -> bool:
    status = _status_value(member)
    if status in _PRESENT_STATUSES:
        return True
    if status == "restricted":
        return bool(getattr(member, "is_member", False))
    return False


async def _bot_user_id(bot) -> int | None:
    value = getattr(bot, "id", None)
    if value is None:
        me = getattr(bot, "me", None)
        value = getattr(me, "id", None)
    if value is None:
        get_me = getattr(bot, "get_me", None)
        if callable(get_me):
            try:
                me = await get_me()
            except Exception:      # noqa: BLE001 — неизвестный бот = None
                me = None
            value = getattr(me, "id", None)
    number = _int_or_none(value)
    return number or None


async def _fetch_administrators(bot, chat_id: int) -> list | None:
    """getChatAdministrators(return_bots=True); None — источник недоступен.

    Без ``return_bots=True`` Bot API опускает других ботов-администраторов,
    поэтому fallback без параметра намеренно не делается: молчаливое
    занижение ``known_bots`` запрещено контрактом.
    """
    getter = getattr(bot, "get_chat_administrators", None)
    if not callable(getter):
        return None
    try:
        return list(await getter(chat_id=int(chat_id),
                                 return_bots=True) or ())
    except Exception:      # noqa: BLE001 — права/транспорт недоступны
        logger.warning(
            "[shop-participation] chat administrators unavailable | chat=%s",
            chat_id, exc_info=True)
        return None


def _opaque_target_key(chat_id: int, target_scope: str, target_ref: str) -> str:
    """Стабильный opaque-ключ чат+цель без user_id в открытом виде."""
    raw = f"{int(chat_id)}|{target_scope}|{target_ref}".encode("utf-8")
    return "target:" + hashlib.sha256(raw).hexdigest()


def _vote_target(chat_id: int, vote: VoteRecord) -> tuple[str, str]:
    intent = vote.intent if isinstance(vote.intent, Mapping) else {}
    message_id = _int_or_none(intent.get("message_id"))
    if message_id is None:
        message_id = _int_or_none(intent.get("target_message_id"))
    if message_id is not None:
        return "message", str(message_id)
    user_id = _int_or_none(intent.get("target_user_id"))
    if user_id is not None:
        return "member", str(user_id)
    return "chat", str(int(chat_id))


def _active_vote_ref(chat_id: int, vote: VoteRecord) -> ActiveVoteRef:
    scope, target_ref = _vote_target(chat_id, vote)
    return ActiveVoteRef(
        vote_id=str(vote.vote_id),
        kind=str(vote.kind),
        target_key=_opaque_target_key(chat_id, scope, target_ref),
        target_scope=scope,
        # v55 не хранит отдельный opens_at: created_at — момент создания
        # durable-строки перед публикацией; это единственное честное время.
        opens_at=int(vote.created_at or 0),
        closes_at=int(vote.closes_at or 0),
        state=str(vote.state),
    )


def _roster_quality(eligible: int | None, confirmed: int | None,
                    unaccounted: int | None,
                    upper: int | None,
                    *, complete_allowed: bool = True) -> str:
    if eligible is None or confirmed is None or confirmed == 0:
        return "unknown"
    threshold = min(ROSTER_MIN_CONFIRMED,
                    upper if upper is not None else eligible)
    if confirmed < threshold:
        return "sparse"
    if unaccounted == 0 and complete_allowed:
        return "complete"
    return "partial"


def _quality_label(confidence: float, *, has_any: bool,
                   roster_complete: bool) -> str:
    if not has_any:
        return "unknown"
    if confidence >= _COMPLETE_CONFIDENCE and roster_complete:
        return "complete"
    if confidence >= _PARTIAL_CONFIDENCE:
        return "partial"
    return "sparse"


class ParticipationProfileService:
    """Строит и TTL-кэширует ``ChatParticipationProfile`` (read-only)."""

    def __init__(self, *, db, vote_store=None, now_fn=None,
                 ttl_seconds: int | None = None,
                 timezone_name: str | None = None) -> None:
        self._db = db
        self._vote_store = vote_store
        self._now = now_fn or (lambda: int(time.time()))
        self._ttl_override = ttl_seconds
        self._timezone_name = timezone_name
        self._cache: dict[tuple[int, int | None, int | None],
                          tuple[int, ChatParticipationProfile]] = {}
        self._locks: dict[tuple[int, int | None, int | None],
                          asyncio.Lock] = {}

    def invalidate(self, chat_id: int | None = None) -> None:
        if chat_id is None:
            self._cache.clear()
            return
        target = int(chat_id)
        self._cache = {key: value for key, value in self._cache.items()
                       if key[0] != target}

    async def profile(self, bot, *, chat_id: int,
                      initiator_user_id: int | None = None,
                      target_user_id: int | None = None
                      ) -> ChatParticipationProfile:
        chat_id = int(chat_id)
        initiator = _int_or_none(initiator_user_id)
        target = _int_or_none(target_user_id)
        key = (chat_id, initiator, target)
        ttl = (self._ttl_override if self._ttl_override is not None
               else _profile_cache_seconds())
        cached = self._cache.get(key)
        now = int(self._now())
        if cached is not None and now < cached[0]:
            return cached[1]
        # Один build на ключ: конкурентные вызовы не дублируют Telegram/БД
        # чтения и не пересканируют историю параллельно.
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            cached = self._cache.get(key)
            now = int(self._now())
            if cached is not None and now < cached[0]:
                return cached[1]
            profile = await self._build(
                bot, chat_id=chat_id, now=now,
                initiator_user_id=initiator, target_user_id=target)
            if ttl > 0:
                self._cache[key] = (now + ttl, profile)
            return profile

    async def _build(self, bot, *, chat_id: int, now: int,
                     initiator_user_id: int | None,
                     target_user_id: int | None
                     ) -> ChatParticipationProfile:
        reasons: list[str] = []
        sources: list[str] = []

        participant_count, eligible = await chat_population(
            bot, chat_id=chat_id)
        if eligible is not None:
            sources.append("chat_member_count")
        else:
            reasons.append("member_count_unavailable")
        eligible_source = ("chat_member_count" if eligible is not None
                           else "unknown")
        bot_id = await _bot_user_id(bot)

        # The canonical identity/membership directory (populated by Bot API
        # events and the supplementary MTProto full/partial sync) is the
        # actual chat composition.  `users_meta` is historical activity, not a
        # current-membership attestation; it is only a legacy fallback when the
        # canonical directory has no rows at all for this chat.
        registry = await self._read_membership_registry(chat_id)
        sync_state = registry.get("sync")
        present_human_ids = set(registry.get("human_ids") or ())
        present_bot_ids = set(registry.get("bot_ids") or ())
        present_ids = set(registry.get("present_ids") or ())
        registry_total = registry.get("total")
        registry_row_count = registry.get("row_count")
        canonical_evidence = bool(registry_row_count)
        sync_completeness = str(
            (sync_state or {}).get("completeness") or "")
        sync_total = _int_or_none((sync_state or {}).get("telegram_count"))
        registry_complete = sync_completeness == _REGISTRY_COMPLETENESS_FULL
        if canonical_evidence:
            sources.append("tg_chat_membership")
        if sync_state is not None:
            sources.append("chat_sync_state")
        if eligible is None:
            # The Bot API member count can be temporarily unavailable while
            # the MTProto sync already holds an authoritative Telegram count.
            sync_count = _int_or_none((sync_state or {}).get("telegram_count"))
            if sync_count is not None and sync_count > 0:
                participant_count = int(sync_count)
                eligible = max(
                    0, participant_count - (1 if bot_id is not None else 0))
                eligible_source = "mtproto_member_count"
                if "member_count_unavailable" in reasons:
                    reasons.remove("member_count_unavailable")

        # Reconcile BOTH count sources AND the actual registry rows.  Agreeing
        # saved/live totals do not prove the stored rows are that same current
        # roster (a full 99-row set with saved/live 10 is still wrong).  A
        # partial set may be smaller than the possible electorate, but it can
        # never be larger.  Any contradiction is an explicit inconsistent
        # state; stale rows are then not current confirmation.
        expected_total: int | None = None
        if participant_count is not None:
            expected_total = int(participant_count)
        elif sync_total is not None:
            expected_total = int(sync_total)
        own_bot_present = bot_id is not None and bot_id in present_ids
        count_inconsistent = False
        if (participant_count is not None and sync_total is not None
                and int(participant_count) != int(sync_total)):
            count_inconsistent = True
        if expected_total is not None and registry_total is not None:
            if registry_complete:
                if bot_id is None:
                    # The own-bot offset cannot be proven: do not invent it.
                    count_inconsistent = True
                else:
                    expected_rows = (int(expected_total) if own_bot_present
                                     else max(0, int(expected_total) - 1))
                    if int(registry_total) != expected_rows:
                        count_inconsistent = True
            else:
                # A partial roster may be smaller than the current chat, but
                # it can never contain more people than the current count.
                max_rows = (int(expected_total) if bot_id is None
                            else (int(expected_total) if own_bot_present
                                  else max(0, int(expected_total) - 1)))
                if int(registry_total) > max_rows:
                    count_inconsistent = True

        meta_rows = None
        try:
            meta_rows = await self._db.get_users_meta(chat_id)
        except Exception:      # noqa: BLE001 — локальная БД недоступна
            logger.warning(
                "[shop-participation] users_meta unavailable | chat=%s",
                chat_id, exc_info=True)
            reasons.append("users_meta_unavailable")
        if meta_rows is not None:
            sources.append("users_meta")

        confirmed_ids: set[int] = set()
        known_bot_ids: set[int] = set()
        live_present_humans: set[int] = set()
        live_absent_ids: set[int] = set()
        live_bot_ids: set[int] = set()
        regular_participants: int | None = None
        if meta_rows is not None:
            regular_participants = 0
            for row in meta_rows:
                user_id = _int_or_none(row.get("user_id"))
                if user_id is None or user_id == bot_id:
                    continue
                stage = str(row.get("relationship_stage") or "")
                if stage in _REGULAR_STAGES:
                    # users_meta is the existing activity aggregate.  It feeds
                    # activity/notification choices only; it is never a
                    # current-membership or current-human attestation.
                    regular_participants += 1

        admins = await _fetch_administrators(bot, chat_id)
        if admins is not None:
            sources.append("chat_administrators")
            for member in admins:
                user = getattr(member, "user", None)
                user_id = _int_or_none(getattr(user, "id", None))
                if user_id is None:
                    continue
                if bool(getattr(user, "is_bot", False)):
                    if user_id != bot_id:
                        known_bot_ids.add(user_id)
                        live_bot_ids.add(user_id)
                else:
                    confirmed_ids.add(user_id)
                    live_present_humans.add(user_id)
        else:
            reasons.append("administrators_unavailable")

        member_checks = 0
        member_check_failed = False
        for user_id in (initiator_user_id, target_user_id):
            if (user_id is None or user_id == bot_id
                    or user_id in known_bot_ids):
                continue
            try:
                member = await bot.get_chat_member(
                    chat_id=chat_id, user_id=int(user_id))
            except Exception:      # noqa: BLE001 — membership недоступен
                member_check_failed = True
                continue
            member_checks += 1
            user = getattr(member, "user", None)
            if bool(getattr(user, "is_bot", False)):
                confirmed_ids.discard(user_id)
                known_bot_ids.add(user_id)
                live_bot_ids.add(user_id)
            elif _member_is_present(member):
                confirmed_ids.add(user_id)
                live_present_humans.add(user_id)
            else:
                confirmed_ids.discard(user_id)
                live_absent_ids.add(user_id)
        if member_checks:
            sources.append("chat_member")
        if member_check_failed:
            reasons.append("member_check_unavailable")
        roster_sources = (
            (1 if meta_rows is not None else 0)
            + (1 if admins is not None else 0)
            + (1 if member_checks else 0))
        if (roster_sources == 0 and not known_bot_ids
                and not canonical_evidence):
            reasons.append("roster_unavailable")

        # Fresh per-identity evidence can disprove a claimed full source even
        # when the cardinalities happen to match: a current human observed
        # outside the supposed full roster (or a live negative inside it)
        # means the snapshot is stale.  Trust must be decided AFTER live facts,
        # never before them.  Bot accounting may survive an identity conflict
        # (a fresh human does not invalidate the bot list), but human
        # confirmations from that full source do not.
        identity_conflict = False
        if registry_complete and canonical_evidence:
            fresh_humans = set(live_present_humans)
            if bot_id is not None:
                fresh_humans.discard(bot_id)
            # The initiator/target are independently verified live facts for
            # this request; a snapshot may legitimately predate their fresh
            # join.  Any OTHER fresh human outside the claimed full roster
            # (including an administrator/creator) proves that "full" source
            # is stale.
            fresh_humans.discard(initiator_user_id)
            fresh_humans.discard(target_user_id)
            if fresh_humans - present_ids:
                identity_conflict = True
            if live_absent_ids & present_ids:
                identity_conflict = True
        inconsistent = count_inconsistent or identity_conflict
        if inconsistent:
            reasons.append("membership_sources_inconsistent")
        registry_humans_usable = canonical_evidence and not inconsistent
        registry_bots_usable = (canonical_evidence
                                and not count_inconsistent)
        trusted_full = (registry_complete and canonical_evidence
                        and not inconsistent)
        complete_allowed = (not canonical_evidence) or trusted_full

        if registry_humans_usable:
            confirmed_ids.update(present_human_ids)
        if registry_bots_usable:
            known_bot_ids.update(present_bot_ids)
        if bot_id is not None:
            known_bot_ids.discard(bot_id)
        # Per-identity current evidence wins: a freshly observed negative
        # removes an older canonical positive; a freshly observed rejoin adds
        # the person even if the stored canonical row still says left.
        confirmed_ids.difference_update(live_absent_ids)
        confirmed_ids.update(live_present_humans - known_bot_ids)
        known_bot_ids.update(live_bot_ids)
        confirmed_ids -= known_bot_ids
        if bot_id is not None:
            confirmed_ids.discard(bot_id)
        has_roster = (roster_sources > 0) or canonical_evidence
        confirmed_people = len(confirmed_ids) if has_roster else None
        known_bots = (len(known_bot_ids)
                      if admins is not None or known_bot_ids else None)

        if eligible is None:
            voter_upper_bound = None
            unaccounted_people = None
        else:
            bots_for_bounds = known_bots if known_bots is not None else 0
            voter_upper_bound = max(0, eligible - bots_for_bounds)
            if confirmed_people is not None:
                # Integrity invariant: currently confirmed people can never
                # exceed the current human upper bound.  This is a safety
                # invariant, not a substitute for the reconciliation above.
                confirmed_people = min(int(confirmed_people),
                                       int(voter_upper_bound))
            unaccounted_people = (
                None if confirmed_people is None
                else max(0, eligible - confirmed_people - bots_for_bounds))
        if eligible is None or confirmed_people is None:
            # Явная формула §2.1: 0 при неизвестном/нулевом основании.
            identity_coverage = 0.0
        elif eligible <= 0:
            identity_coverage = 0.0
        else:
            identity_coverage = min(1.0, confirmed_people / eligible)
        roster_quality = _roster_quality(
            eligible, confirmed_people, unaccounted_people,
            voter_upper_bound, complete_allowed=complete_allowed)
        if roster_quality == "partial":
            reasons.append("member_roster_partial")
        elif roster_quality == "sparse":
            reasons.append("member_roster_sparse")

        # Bot API не перечисляет ограниченных участников, а durable-реестра
        # ограничений в проекте нет: честное None, не выдуманный 0.
        restricted_members = None
        reasons.append("restrictions_unavailable")

        active_1h = active_24h = active_7d = active_30d = None
        hourly_activity: tuple[int, ...] | None = None
        weekday_activity: tuple[int, ...] | None = None
        since = now - PROFILE_WINDOW_DAYS * _DAY
        try:
            rows = await self._read_activity(chat_id, since)
        except Exception:      # noqa: BLE001 — локальная БД недоступна
            logger.warning(
                "[shop-participation] activity history unavailable | chat=%s",
                chat_id, exc_info=True)
            reasons.append("activity_history_unavailable")
        else:
            sources.append("smart_messages")
            last_seen: dict[int, int] = {}
            hours = [0] * 24
            weekdays = [0] * 7
            tz = await self._chat_timezone(chat_id)
            for row in rows:
                user_id = _int_or_none(row["user_id"])
                ts = _int_or_none(row["timestamp"])
                if user_id is None or ts is None or ts <= 0:
                    continue
                if bot_id is not None and user_id == bot_id:
                    continue
                previous = last_seen.get(user_id)
                if previous is None or ts > previous:
                    last_seen[user_id] = ts
                try:
                    local = datetime.fromtimestamp(ts, tz)
                except (OverflowError, OSError, ValueError):
                    continue
                hours[local.hour] += 1
                weekdays[local.weekday()] += 1
            active_1h = sum(1 for ts in last_seen.values()
                            if ts >= now - _HOUR)
            active_24h = sum(1 for ts in last_seen.values()
                             if ts >= now - _DAY)
            active_7d = sum(1 for ts in last_seen.values()
                            if ts >= now - 7 * _DAY)
            active_30d = len(last_seen)
            hourly_activity = tuple(hours)
            weekday_activity = tuple(weekdays)

        votes_observed = 0
        typical_turnout: float | None = None
        typical_first_vote_seconds: float | None = None
        last_vote_at: int | None = None
        active_votes: tuple[ActiveVoteRef, ...] = ()
        if self._vote_store is None:
            reasons.append("vote_history_unavailable")
        else:
            history, active_rows, history_ok, active_ok = self._read_votes(
                chat_id)
            if history_ok:
                sources.append("shop_votes")
            else:
                reasons.append("vote_history_unavailable")
            if not active_ok:
                reasons.append("active_votes_unavailable")
            votes_observed = len(history)
            created = [_int_or_none(row.get("created_at"))
                       for row in history]
            created = [value for value in created
                       if value is not None and value > 0]
            last_vote_at = max(created) if created else None
            turnouts: list[float] = []
            latencies: list[float] = []
            closed_seen = False
            for row in history:
                created_at = _int_or_none(row.get("created_at"))
                state = str(row.get("state") or "")
                if state not in _CLOSED_VOTE_STATES:
                    continue
                closed_seen = True
                if created_at is None or created_at <= 0:
                    continue
                recorded = _int_or_none(row.get("recorded")) or 0
                intent = self._intent_of(row.get("intent_json"))
                eligible_at_vote = _int_or_none(
                    intent.get("eligible_voters"))
                if eligible_at_vote is not None and eligible_at_vote > 0:
                    turnouts.append(min(1.0, max(
                        0.0, recorded / eligible_at_vote)))
                first_cast_at = _int_or_none(row.get("first_cast_at"))
                if first_cast_at is not None and first_cast_at > 0:
                    latency = first_cast_at - created_at
                    if latency > 0:
                        latencies.append(float(latency))
            if turnouts:
                typical_turnout = sum(turnouts) / len(turnouts)
            elif closed_seen:
                reasons.append("vote_turnout_basis_unknown")
            if latencies:
                typical_first_vote_seconds = (
                    sum(latencies) / len(latencies))
            refs: dict[str, ActiveVoteRef] = {}
            for vote in active_rows:
                ref = _active_vote_ref(chat_id, vote)
                refs.setdefault(ref.vote_id, ref)
            active_votes = tuple(sorted(
                refs.values(), key=lambda ref: (ref.opens_at, ref.vote_id)))

        coverage_people = 0.0
        if (eligible is not None and eligible > 0
                and confirmed_people is not None):
            coverage_people = min(1.0, confirmed_people / eligible)
        # coverage_activity = доля электората с наблюдаемой активностью 30д;
        # coverage_votes = прошлая явка. Обе — детерминированные покрытия,
        # не мнение модели.
        coverage_activity = 0.0
        if (eligible is not None and eligible > 0
                and active_30d is not None):
            coverage_activity = min(1.0, active_30d / eligible)
        coverage_votes = 0.0
        if typical_turnout is not None:
            coverage_votes = min(1.0, max(0.0, typical_turnout))
        confidence = round(
            0.5 * coverage_people + 0.3 * coverage_activity
            + 0.2 * coverage_votes, 6)
        confidence = min(1.0, max(0.0, confidence))
        has_any = not (eligible is None and confirmed_people is None
                       and active_30d is None and votes_observed == 0)
        data_quality = _quality_label(
            confidence, has_any=has_any,
            roster_complete=(roster_quality == "complete"))

        return ChatParticipationProfile(
            chat_id=chat_id,
            computed_at=now,
            window_days=PROFILE_WINDOW_DAYS,
            eligible_voters=eligible,
            eligible_source=eligible_source,
            confirmed_people=confirmed_people,
            known_bots=known_bots,
            unaccounted_people=unaccounted_people,
            voter_upper_bound=voter_upper_bound,
            identity_coverage=identity_coverage,
            roster_quality=roster_quality,
            participant_count=participant_count,
            restricted_members=restricted_members,
            active_1h=active_1h,
            active_24h=active_24h,
            active_7d=active_7d,
            active_30d=active_30d,
            regular_participants=regular_participants,
            hourly_activity=hourly_activity,
            weekday_activity=weekday_activity,
            votes_observed=votes_observed,
            typical_turnout=typical_turnout,
            typical_first_vote_seconds=typical_first_vote_seconds,
            last_vote_at=last_vote_at,
            active_votes=active_votes,
            data_quality=data_quality,
            confidence=confidence,
            unknown_reasons=tuple(dict.fromkeys(reasons)),
            sources=tuple(dict.fromkeys(sources)),
        )

    async def _read_membership_registry(self, chat_id: int
                                        ) -> dict[str, Any]:
        """Canonical composition from the existing public read contract.

        Reads the canonical identity/membership directory (present members,
        including people who never wrote, plus explicit left/kicked evidence
        and the ``is_bot`` flag) and the sync state.  ``None`` means a source
        is unavailable; ``0`` is a real, known count.  No artificial page/cap
        is applied: the profile needs the whole present set, and the SQLite
        read is TTL-cached by :meth:`profile`.
        """
        empty: dict[str, Any] = {
            "total": None, "humans": None, "human_ids": None,
            "bot_ids": None, "present_ids": None, "negative_ids": None,
            "is_bot_by_id": {}, "row_count": None, "sync": None,
        }
        db = self._db
        if db is None:
            return empty
        result = dict(empty)
        # The full chat-scoped rows include former members with explicit
        # status=left/kicked; that negative canonical fact must win over
        # historical activity.  The present-only helper remains a fallback
        # for an older store that has no full-row reader.
        lister = getattr(db, "list_tg_identity_chat_rows", None)
        if not callable(lister):
            lister = getattr(db, "list_tg_identity_members", None)
        if callable(lister):
            try:
                rows = await lister(int(chat_id)) or []
            except Exception:      # noqa: BLE001 — registry unavailable
                logger.warning(
                    "[shop-participation] membership registry unavailable | "
                    "chat=%s", chat_id, exc_info=True)
                rows = None
            if rows is not None:
                present_humans: set[int] = set()
                present_bots: set[int] = set()
                present_ids: set[int] = set()
                negative_ids: set[int] = set()
                is_bot_by_id: dict[int, bool] = {}
                for row in rows:
                    uid = _int_or_none(_row_value(row, "user_id"))
                    if uid is None:
                        continue
                    bot = _row_is_bot(row)
                    is_bot_by_id[uid] = bot
                    if _row_is_present(row):
                        present_ids.add(uid)
                        (present_bots if bot else present_humans).add(uid)
                    elif (_row_status(row) in _ABSENT_STATUSES
                          or _row_value(row, "membership_is_member")
                          in (0, False)):
                        negative_ids.add(uid)
                result.update(
                    total=len(present_ids),
                    humans=len(present_humans),
                    human_ids=present_humans,
                    bot_ids=present_bots,
                    present_ids=present_ids,
                    negative_ids=negative_ids,
                    is_bot_by_id=is_bot_by_id,
                    row_count=len(rows))
        sync_state: dict | None = None
        getter = getattr(db, "get_tg_chat_sync_state", None)
        if callable(getter):
            try:
                sync_state = await getter(int(chat_id))
            except Exception:      # noqa: BLE001 — sync metadata unavailable
                logger.info(
                    "[shop-participation] sync state unavailable | chat=%s",
                    chat_id, exc_info=True)
                sync_state = None
        result["sync"] = sync_state
        return result

    async def _read_activity(self, chat_id: int, since: int) -> list:
        conn = getattr(self._db, "db", self._db)
        cursor = await conn.execute(
            "SELECT user_id, timestamp FROM smart_messages "
            "WHERE chat_id=? AND timestamp>=? AND user_id IS NOT NULL",
            (int(chat_id), int(since)))
        return await cursor.fetchall()

    def _read_votes(self, chat_id: int
                    ) -> tuple[list[dict], list[VoteRecord], bool, bool]:
        history: list[dict] = []
        active: list[VoteRecord] = []
        history_ok = True
        active_ok = True
        try:
            history = self._vote_store.history_for_chat(chat_id)
        except Exception:      # noqa: BLE001 — store недоступен
            history_ok = False
            logger.warning(
                "[shop-participation] vote history unavailable | chat=%s",
                chat_id, exc_info=True)
        chat_scope = scope_key_for(chat_id)
        try:
            # Ровно незавершённые этого чата + глобальные. open_for_scope_all()
            # вернул бы и чужие чаты (с engineering limit=10), что не относится
            # к профилю конкретной беседы и могло бы усечь список.
            active.extend(self._vote_store.open_for_scope(chat_scope))
            active.extend(self._vote_store.open_for_scope(SCOPE_GLOBAL))
        except Exception:      # noqa: BLE001 — store недоступен
            active_ok = False
            logger.warning(
                "[shop-participation] active votes unavailable | chat=%s",
                chat_id, exc_info=True)
        return history, active, history_ok, active_ok

    async def _chat_timezone(self, chat_id: int):
        name = self._timezone_name
        if not name:
            try:
                name, _source, _version = await resolve_chat_timezone(chat_id)
            except Exception:      # noqa: BLE001 — честный UTC fallback
                name = "UTC"
        try:
            return zoneinfo.ZoneInfo(str(name))
        except (zoneinfo.ZoneInfoNotFoundError, ValueError,
                FileNotFoundError, KeyError, OSError):
            return timezone.utc

    @staticmethod
    def _intent_of(raw: Any) -> Mapping:
        if isinstance(raw, Mapping):
            return raw
        if isinstance(raw, str) and raw:
            try:
                value = json.loads(raw)
            except (TypeError, ValueError):
                return {}
            return value if isinstance(value, Mapping) else {}
        return {}
