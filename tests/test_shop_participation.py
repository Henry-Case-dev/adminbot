"""EPIC-LIVING-PERSONALITY §3 — ChatParticipationProfile (LP-VOTING-PROFILE-01).

Проверяется реальный профиль на реальных SQLite-таблицах (`users_meta`,
`smart_messages`, `shop_votes`/`shop_vote_ballots`) и fake Bot API:
население/electorate, roster-gate, активность, прошлая явка/латентность,
неизвестное = None + data_quality, TTL-кэш, отсутствие online/read-receipt.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from services.database import DatabaseService
from services.shop_participation import ParticipationProfileService
from services.shop_votes import (
    VOTE_APPROVED,
    VOTE_OPEN,
    ShopVoteStore,
    VoteRecord,
)

CHAT = -1005778012842
BOT_ID = 42
NOW = 1_800_000_000
DAY = 86400


class _User:
    def __init__(self, user_id: int, *, is_bot: bool = False,
                 username: str = "") -> None:
        self.id = int(user_id)
        self.is_bot = bool(is_bot)
        self.username = username or f"u{int(user_id)}"
        self.first_name = f"U{int(user_id)}"
        self.last_name = ""


class _Member:
    def __init__(self, user: _User, *, status: str = "member",
                 is_member: bool = True) -> None:
        self.user = user
        self.status = status
        self.is_member = bool(is_member)


class _Bot:
    """Fake Bot API: counts calls so cache behaviour is observable."""

    id = BOT_ID

    def __init__(self, *, member_count: int = 10, admins=None,
                 members=None, fail_count: bool = False,
                 fail_admins: bool = False) -> None:
        self.member_count = int(member_count)
        self.admins = list(admins or ())
        self.members = dict(members or {})
        self.fail_count = fail_count
        self.fail_admins = fail_admins
        self.count_calls = 0
        self.admin_calls = 0
        self.last_return_bots = None
        self.member_calls: list[int] = []

    async def get_chat_member_count(self, chat_id):
        self.count_calls += 1
        await asyncio.sleep(0)
        if self.fail_count:
            raise RuntimeError("member count unavailable")
        return self.member_count

    async def get_chat_administrators(self, chat_id, return_bots=False):
        self.admin_calls += 1
        self.last_return_bots = bool(return_bots)
        if self.fail_admins:
            raise RuntimeError("administrators unavailable")
        if return_bots:
            return list(self.admins)
        return [item for item in self.admins
                if not getattr(item.user, "is_bot", False)]

    async def get_chat_member(self, chat_id, user_id):
        user_id = int(user_id)
        self.member_calls.append(user_id)
        if user_id in self.members:
            return self.members[user_id]
        return _Member(_User(user_id), status="member")


async def _make_db(tmp_path) -> DatabaseService:
    db = DatabaseService(str(tmp_path / "app.db"))
    await db.initialize()
    return db


async def _seed_messages(db: DatabaseService, rows) -> None:
    for user_id, ts in rows:
        await db.db.execute(
            "INSERT INTO smart_messages (user_id, chat_id, timestamp, "
            "media_type) VALUES (?, ?, ?, 'text')",
            (int(user_id), CHAT, int(ts)))
    await db.db.commit()


async def _seed_meta(db: DatabaseService, rows) -> None:
    for user_id, stage in rows:
        await db.db.execute(
            "INSERT INTO users_meta (chat_id, user_id, last_seen, "
            "relationship_stage) VALUES (?, ?, ?, ?)",
            (CHAT, int(user_id), NOW - DAY, stage))
    await db.db.commit()


async def _seed_canonical(db: DatabaseService, user_ids, *,
                          status: str = "member") -> None:
    """Seed the canonical current-membership facts (not historical activity)."""
    for user_id in user_ids:
        await db.upsert_tg_identity(
            int(user_id), first_name=f"U{int(user_id)}", is_bot=False,
            source="bot_api", now=NOW)
        await db.upsert_tg_membership(
            CHAT, int(user_id), status=status, is_member=True,
            source="bot_api", now=NOW)


async def _seed_full_sync(db: DatabaseService, *, telegram_count: int,
                          known_count: int) -> None:
    await db.upsert_tg_chat_sync_state(
        CHAT, telegram_count=int(telegram_count),
        known_count=int(known_count), completeness="full",
        last_sync_at=NOW, now=NOW)


def _vote(vote_id: str, *, chat_id: int = CHAT, state: str = VOTE_OPEN,
          created_at: int = 1000, closes_at: int = 5000,
          scope_key: str | None = None, intent=None) -> VoteRecord:
    return VoteRecord(
        vote_id=vote_id,
        kind="moderation",
        order_id=f"order-{vote_id}",
        grant_id=f"grant-{vote_id}",
        chat_id=int(chat_id),
        scope_key=scope_key or f"chat:{int(chat_id)}",
        buyer_user_id=7001,
        revision=1,
        state=state,
        intent=dict(intent or {}),
        created_at=int(created_at),
        updated_at=int(created_at),
        closes_at=int(closes_at),
    )


def _service(db, *, vote_store=None, clock=None, ttl=300):
    clock = clock if clock is not None else {"now": NOW}
    inner = ParticipationProfileService(
        db=db, vote_store=vote_store,
        now_fn=lambda: int(clock["now"]),
        ttl_seconds=ttl, timezone_name="UTC")

    class _WithChat:
        async def profile(self, bot, **kwargs):
            kwargs.setdefault("chat_id", CHAT)
            return await inner.profile(bot, **kwargs)

    return _WithChat()


@pytest.mark.asyncio
async def test_single_bot_chat_has_known_zero_population_and_no_history(tmp_path):
    db = await _make_db(tmp_path)
    try:
        profile = await _service(db).profile(_Bot(member_count=1))
    finally:
        await db.close()
    assert profile.eligible_voters == 0
    assert profile.eligible_source == "chat_member_count"
    assert profile.participant_count == 1
    assert profile.confirmed_people == 0
    assert profile.known_bots == 0
    assert profile.voter_upper_bound == 0
    assert profile.unaccounted_people == 0
    assert profile.identity_coverage == 0.0
    assert profile.roster_quality == "unknown"
    # Пустая история — достоверный ноль, а не None.
    assert profile.active_1h == profile.active_24h == 0
    assert profile.active_7d == profile.active_30d == 0
    assert profile.hourly_activity == (0,) * 24
    assert profile.weekday_activity == (0,) * 7
    assert profile.votes_observed == 0
    assert profile.typical_turnout is None
    assert profile.typical_first_vote_seconds is None
    assert profile.confidence == 0.0
    assert profile.data_quality == "sparse"


@pytest.mark.asyncio
async def test_unknown_electorate_is_none_not_zero(tmp_path):
    db = await _make_db(tmp_path)
    try:
        bot = _Bot(member_count=50, fail_count=True)
        profile = await _service(db).profile(bot)
    finally:
        await db.close()
    assert profile.eligible_voters is None
    assert profile.eligible_source == "unknown"
    assert profile.participant_count is None
    assert profile.voter_upper_bound is None
    assert profile.unaccounted_people is None
    assert profile.identity_coverage == 0.0
    assert profile.roster_quality == "unknown"
    assert "member_count_unavailable" in profile.unknown_reasons


@pytest.mark.asyncio
async def test_only_bots_are_known_bots_and_do_not_become_people(tmp_path):
    db = await _make_db(tmp_path)
    try:
        bot = _Bot(member_count=3, admins=[
            _Member(_User(BOT_ID, is_bot=True), status="administrator"),
            _Member(_User(1001, is_bot=True), status="administrator"),
            _Member(_User(1002, is_bot=True), status="administrator"),
        ])
        profile = await _service(db).profile(bot)
    finally:
        await db.close()
    assert bot.last_return_bots is True
    assert profile.eligible_voters == 2
    assert profile.confirmed_people == 0
    assert profile.known_bots == 2       # текущий бот исключён
    assert profile.voter_upper_bound == 0
    assert profile.identity_coverage == 0.0
    assert profile.roster_quality == "unknown"


@pytest.mark.asyncio
async def test_partial_roster_excludes_bots_and_keeps_eligible_upper_bound(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_meta(db, [(uid, "stranger") for uid in range(1, 11)])
        await _seed_canonical(db, range(1, 11))
        await _seed_meta(db, [(500, "regular")])   # бот-админ попал в meta
        bot = _Bot(member_count=51, admins=[
            _Member(_User(9001), status="creator"),
            _Member(_User(500, is_bot=True), status="administrator"),
        ])
        profile = await _service(db).profile(bot)
    finally:
        await db.close()
    assert profile.eligible_voters == 50
    assert profile.participant_count == 51
    assert profile.confirmed_people == 11       # 10 людей + creator, бот вычтен
    assert profile.known_bots == 1
    assert profile.voter_upper_bound == 49
    assert profile.unaccounted_people == 38
    assert profile.identity_coverage == pytest.approx(0.22)
    assert profile.roster_quality == "partial"
    assert "member_roster_partial" in profile.unknown_reasons


@pytest.mark.asyncio
async def test_complete_roster_when_all_eligible_people_are_known(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_meta(db, [(uid, "regular") for uid in range(1, 11)])
        await _seed_canonical(db, range(1, 11))
        await _seed_full_sync(db, telegram_count=11, known_count=10)
        profile = await _service(db).profile(_Bot(member_count=11))
    finally:
        await db.close()
    assert profile.eligible_voters == 10
    assert profile.confirmed_people == 10
    assert profile.unaccounted_people == 0
    assert profile.identity_coverage == 1.0
    assert profile.roster_quality == "complete"
    assert profile.regular_participants == 10


@pytest.mark.asyncio
async def test_initiator_and_target_membership_confirm_people_and_bots(tmp_path):
    db = await _make_db(tmp_path)
    try:
        bot = _Bot(member_count=11, admins=[], members={
            123: _Member(_User(123), status="member"),
            456: _Member(_User(456, is_bot=True), status="member"),
        })
        profile = await _service(db).profile(
            bot, initiator_user_id=123, target_user_id=456)
    finally:
        await db.close()
    assert profile.confirmed_people == 1
    assert profile.known_bots == 1
    assert profile.voter_upper_bound == 9
    assert "chat_member" in profile.sources
    assert bot.member_calls == [123, 456]


@pytest.mark.asyncio
async def test_administrators_unavailable_keeps_electorate_and_marks_reason(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_meta(db, [(uid, "stranger") for uid in range(1, 6)])
        await _seed_canonical(db, range(1, 6))
        bot = _Bot(member_count=50, fail_admins=True)
        profile = await _service(db).profile(bot)
    finally:
        await db.close()
    assert profile.eligible_voters == 49
    assert profile.known_bots is None
    # Контракт: без источника known_bots верхняя оценка = eligible.
    assert profile.voter_upper_bound == 49
    assert profile.confirmed_people == 5
    assert profile.roster_quality == "partial"
    assert "administrators_unavailable" in profile.unknown_reasons
    assert "chat_administrators" not in profile.sources


@pytest.mark.asyncio
async def test_users_meta_failure_does_not_erase_admin_roster(tmp_path):
    db = await _make_db(tmp_path)

    async def _boom(chat_id):
        raise RuntimeError("users_meta unavailable")

    try:
        db.get_users_meta = _boom
        bot = _Bot(member_count=10, admins=[
            _Member(_User(9001), status="creator"),
            _Member(_User(500, is_bot=True), status="administrator"),
        ])
        profile = await _service(db).profile(bot)
    finally:
        await db.close()
    assert profile.confirmed_people == 1
    assert profile.known_bots == 1
    assert profile.regular_participants is None
    assert "users_meta_unavailable" in profile.unknown_reasons
    assert "users_meta" not in profile.sources


@pytest.mark.asyncio
async def test_activity_db_failure_is_none_with_reason(tmp_path):
    class _BrokenConn:
        async def execute(self, *args, **kwargs):
            raise RuntimeError("db down")

    class _BrokenDb:
        db = _BrokenConn()

        async def get_users_meta(self, chat_id):
            return []

    profile = await _service(_BrokenDb()).profile(_Bot(member_count=10))
    assert profile.active_1h is None
    assert profile.active_24h is None
    assert profile.active_7d is None
    assert profile.active_30d is None
    assert profile.hourly_activity is None
    assert profile.weekday_activity is None
    assert "activity_history_unavailable" in profile.unknown_reasons


@pytest.mark.asyncio
async def test_activity_windows_and_local_time_distribution(tmp_path):
    db = await _make_db(tmp_path)
    clock = {"now": NOW}
    try:
        # 1 час, 2 дня (+1ч), 10 дней (+2ч), 40 дней (40д вне окна профиля);
        # сдвиги по часу дают разные локальные часы для распределения.
        rows = [
            (101, NOW - 60),
            (102, NOW - 2 * DAY + 3600),
            (103, NOW - 10 * DAY + 7200),
            (104, NOW - 40 * DAY),
        ]
        await _seed_messages(db, rows)
        profile = await _service(db, clock=clock).profile(
            _Bot(member_count=20))
    finally:
        await db.close()
    assert profile.active_1h == 1
    assert profile.active_24h == 1
    assert profile.active_7d == 2
    assert profile.active_30d == 3
    in_window = datetime.fromtimestamp(NOW - 60, timezone.utc)
    mid_window = datetime.fromtimestamp(NOW - 2 * DAY + 3600, timezone.utc)
    out_window = datetime.fromtimestamp(NOW - 10 * DAY + 7200, timezone.utc)
    assert profile.hourly_activity[in_window.hour] == 1
    assert profile.hourly_activity[mid_window.hour] == 1
    assert profile.hourly_activity[out_window.hour] == 1
    assert sum(profile.hourly_activity) == 3
    assert profile.weekday_activity[in_window.weekday()] == 1
    assert sum(profile.weekday_activity) == 3


@pytest.mark.asyncio
async def test_previous_turnout_and_first_vote_latency_exclude_legacy_zero(tmp_path):
    clock = {"now": 1000}
    store = ShopVoteStore(str(tmp_path / "votes.db"),
                          now_fn=lambda: int(clock["now"]))
    try:
        store.create(_vote("vote-a", state=VOTE_APPROVED, created_at=1000,
                           intent={"eligible_voters": 10}))
        clock["now"] = 1060
        store.record_ballot("vote-a", 1, [0])
        # Legacy-бюллетень с updated_at=0: время первого голоса неизвестно.
        store.create(_vote("vote-b", state=VOTE_APPROVED, created_at=2000,
                           intent={"eligible_voters": 10}))
        clock["now"] = 0
        store.record_ballot("vote-b", 1, [0])

        db = await _make_db(tmp_path)
        try:
            profile = await _service(db, vote_store=store).profile(
                _Bot(member_count=10))
        finally:
            await db.close()
    finally:
        store.close()
    assert profile.votes_observed == 2
    assert profile.last_vote_at == 2000
    assert profile.typical_turnout == pytest.approx(0.1)
    # vote-b исключён: first_cast_at=0 не является латентностью.
    assert profile.typical_first_vote_seconds == pytest.approx(60.0)


@pytest.mark.asyncio
async def test_turnout_without_known_electorate_is_none_with_reason(tmp_path):
    store = ShopVoteStore(str(tmp_path / "votes.db"), now_fn=lambda: 1000)
    try:
        store.create(_vote("vote-a", state=VOTE_APPROVED, created_at=1000,
                           intent={}))
        store.record_ballot("vote-a", 1, [0])
        db = await _make_db(tmp_path)
        try:
            profile = await _service(db, vote_store=store).profile(
                _Bot(member_count=10))
        finally:
            await db.close()
    finally:
        store.close()
    assert profile.votes_observed == 1
    assert profile.typical_turnout is None
    assert "vote_turnout_basis_unknown" in profile.unknown_reasons


@pytest.mark.asyncio
async def test_active_votes_include_chat_and_global_only_and_hide_ids(tmp_path):
    store = ShopVoteStore(str(tmp_path / "votes.db"), now_fn=lambda: 1000)
    try:
        store.create(_vote(
            "vote-chat", state=VOTE_OPEN, scope_key=f"chat:{CHAT}",
            intent={"target_user_id": 5555}))
        store.create(_vote(
            "vote-global", state=VOTE_OPEN, scope_key="global",
            intent={"message_id": 777}))
        store.create(_vote(
            "vote-other", chat_id=-999, state=VOTE_OPEN,
            scope_key="chat:-999", intent={"target_user_id": 8888}))
        db = await _make_db(tmp_path)
        try:
            profile = await _service(db, vote_store=store).profile(
                _Bot(member_count=10))
        finally:
            await db.close()
    finally:
        store.close()
    refs = {ref.vote_id: ref for ref in profile.active_votes}
    assert set(refs) == {"vote-chat", "vote-global"}
    assert refs["vote-chat"].target_scope == "member"
    assert refs["vote-global"].target_scope == "message"
    assert "5555" not in refs["vote-chat"].target_key
    assert "777" not in refs["vote-global"].target_key
    assert all(ref.target_key.startswith("target:") for ref in refs.values())


@pytest.mark.asyncio
async def test_cache_is_not_rebuilt_before_ttl(tmp_path):
    db = await _make_db(tmp_path)
    clock = {"now": NOW}
    bot = _Bot(member_count=11)
    service = _service(db, clock=clock, ttl=300)
    try:
        await service.profile(bot)
        await service.profile(bot)
        assert bot.count_calls == 1
        assert bot.admin_calls == 1

        clock["now"] += 100
        await service.profile(bot)
        assert bot.count_calls == 1

        clock["now"] += 201          # итого 301 > TTL
        await service.profile(bot)
        assert bot.count_calls == 2
        assert bot.admin_calls == 2
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_confidence_formula_and_quality_label(tmp_path):
    db = await _make_db(tmp_path)
    store = ShopVoteStore(str(tmp_path / "votes.db"),
                          now_fn=lambda: 1000)
    try:
        await _seed_meta(db, [(uid, "stranger") for uid in range(1, 6)])
        await _seed_canonical(db, range(1, 6))
        await _seed_messages(db, [(uid, NOW - 60) for uid in range(1, 6)])
        store.create(_vote("vote-a", state=VOTE_APPROVED, created_at=1000,
                           intent={"eligible_voters": 10}))
        for uid in range(1, 6):
            store.record_ballot("vote-a", uid, [0])
        profile = await _service(db, vote_store=store).profile(
            _Bot(member_count=11))
    finally:
        store.close()
        await db.close()
    # coverage_people=0.5, coverage_activity=0.5, coverage_votes=0.5
    assert profile.confidence == pytest.approx(0.5)
    assert profile.data_quality == "partial"
    assert profile.restricted_members is None
    assert "restrictions_unavailable" in profile.unknown_reasons


@pytest.mark.asyncio
async def test_concurrent_calls_build_once_per_chat(tmp_path):
    db = await _make_db(tmp_path)
    bot = _Bot(member_count=11)
    service = _service(db, ttl=300)
    try:
        first, second = await asyncio.gather(
            service.profile(bot), service.profile(bot))
    finally:
        await db.close()
    assert first == second
    assert bot.count_calls == 1
    assert bot.admin_calls == 1


@pytest.mark.asyncio
async def test_quality_complete_requires_complete_roster_and_coverage(tmp_path):
    db = await _make_db(tmp_path)
    store = ShopVoteStore(str(tmp_path / "votes.db"), now_fn=lambda: 1000)
    try:
        await _seed_meta(db, [(uid, "regular") for uid in range(1, 11)])
        await _seed_canonical(db, range(1, 11))
        await _seed_full_sync(db, telegram_count=11, known_count=10)
        await _seed_messages(db, [(uid, NOW - 60) for uid in range(1, 11)])
        store.create(_vote("vote-a", state=VOTE_APPROVED, created_at=1000,
                           intent={"eligible_voters": 10}))
        for uid in range(1, 11):
            store.record_ballot("vote-a", uid, [0])
        profile = await _service(db, vote_store=store).profile(
            _Bot(member_count=11))
    finally:
        store.close()
        await db.close()
    assert profile.roster_quality == "complete"
    assert profile.confidence == pytest.approx(1.0)
    assert profile.data_quality == "complete"


@pytest.mark.asyncio
async def test_no_online_or_read_receipt_attributes(tmp_path):
    db = await _make_db(tmp_path)
    try:
        profile = await _service(db).profile(_Bot(member_count=10))
    finally:
        await db.close()
    for forbidden in ("online", "is_online", "read_at", "last_read_at"):
        assert not hasattr(profile, forbidden)
