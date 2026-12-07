"""Adaptive-voting notification coordinator (LP-VOTING-NOTIFY-01).

Contract: ``plans/reports/adaptive-voting-contracts-2026-12-04.md`` (r5),
section 2.6 / 2.7 / 17.3.  Tests use the real SQLite vote store/outbox and the
real lifecycle; Telegram is a local fake implementing only the external API
(administrators, membership, send/pin and error classes).
"""
from __future__ import annotations

import asyncio
import sqlite3
import threading
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest

from services import shop_votes as votes
from services.shop_catalog import MappingSettings, ProductKey, ShopCatalog
from services.shop_config import ShopConfigResolver
from services.shop_orders import OrderService
from services.shop_store import SQLiteShopStore
from services.shop_vote_lifecycle import ShopVoteLifecycle
from services.shop_vote_notify import (
    NOTIFY_TEXT,
    REMINDER_NONE,
    REMINDER_ONCE,
    REMINDER_TEXT,
    STRATEGY_KNOWN_MEMBERS,
    STRATEGY_NONE,
    STRATEGY_RECENTLY_ACTIVE,
    NotificationPolicy,
    ShopVoteNotifier,
)
from services.shop_votes import ShopVoteStore
from tests.test_shop_vote_lifecycle import (
    CLOCK,
    FakeGrants,
    FakePersona,
    _intent,
    make_order,
)

CHAT = -1005778012842
BOT_ID = 42
TARGET = 5005


def _now() -> int:
    return CLOCK["now"]


class RetryAfter(Exception):
    def __init__(self, seconds: int):
        super().__init__("flood")
        self.retry_after = seconds


class Rejected(Exception):
    def __init__(self, status: int = 403):
        super().__init__("rejected")
        self.status_code = status


class FakeBot:
    id = BOT_ID

    def __init__(self, *, admins=(), members=None, names=None,
                 fail_sequence=None):
        self.admins = [int(item) for item in admins]
        self.members = {int(k): str(v) for k, v in (members or {}).items()}
        self.names = {int(k): dict(v) for k, v in (names or {}).items()}
        self.fail_sequence = list(fail_sequence or [])
        self.messages = []
        self.pins = []
        self.member_calls = []
        self.native_total = 0
        self.polls = []
        self.stopped = []
        self.deleted = []

    async def get_chat_administrators(self, chat_id, return_bots=True):
        return [SimpleNamespace(user=self._user(item)) for item in self.admins]

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        self.member_calls.append(uid)
        if uid == BOT_ID:
            return SimpleNamespace(
                status="administrator", is_member=True,
                can_restrict_members=True, can_delete_messages=True,
                user=self._user(uid))
        status = self.members.get(uid, "member")
        return SimpleNamespace(
            status=status,
            is_member=status in ("member", "restricted", "creator",
                                 "administrator"),
            user=self._user(uid))

    def _user(self, user_id):
        uid = int(user_id)
        info = self.names.get(uid, {})
        username = info.get("username", f"member{uid}")
        first_name = info.get("first_name", f"U{uid}")
        is_bot = bool(info.get("is_bot", False))
        return SimpleNamespace(id=uid, is_bot=is_bot,
                               username=username, first_name=first_name)

    async def send_message(self, **kwargs):
        if self.fail_sequence:
            failure = self.fail_sequence.pop(0)
            if failure is not None:
                raise failure
        self.messages.append(kwargs)
        return SimpleNamespace(message_id=1000 + len(self.messages))

    async def pin_chat_message(self, **kwargs):
        self.pins.append(kwargs)
        return True

    # lifecycle poll transport
    async def send_poll(self, **kwargs):
        poll_id = f"poll{len(self.polls) + 1}"
        self.polls.append({"poll_id": poll_id, **kwargs})
        return SimpleNamespace(
            message_id=100 + len(self.polls),
            poll=SimpleNamespace(id=poll_id))

    async def stop_poll(self, chat_id, message_id):
        self.stopped.append((chat_id, message_id))
        return SimpleNamespace(is_closed=True,
                               total_voter_count=self.native_total)

    async def delete_message(self, chat_id, message_id):
        self.deleted.append((chat_id, message_id))

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=chat_id, type="supergroup")

    async def restrict_chat_member(self, **kwargs):
        return True

    async def ban_chat_member(self, **kwargs):
        return True

    async def unban_chat_member(self, **kwargs):
        return True


class MetaDb:
    def __init__(self, rows):
        self.rows = [dict(item) for item in rows]

    async def get_users_meta(self, chat_id, user_ids=None, limit=None):
        if user_ids is None:
            return list(self.rows)
        wanted = {int(item) for item in user_ids}
        return [item for item in self.rows
                if int(item["user_id"]) in wanted]


def _make_vote(*, vote_id="vote-1", severity="severe",
               minimum="broad_chat", chat_id=CHAT, now=1000,
               closes_at=1600, intent=None, notification=True,
               eligible=10, pin_important=False,
               reminder_strategy="none"):
    mapping = None
    if notification:
        mapping = {"severity": severity, "minimum": minimum,
                   "allow_pin": pin_important,
                   "pin_important": pin_important,
                   "reminder_allowed": True,
                   "reminder_strategy": reminder_strategy,
                   "eligible_voters": eligible}
    base_intent = {"decision_mode": "poll", "target_user_id": TARGET,
                   "eligible_voters": eligible}
    base_intent.update(intent or {})
    return votes.VoteRecord(
        vote_id=vote_id, kind=votes.KIND_MODERATION,
        order_id=f"order-{vote_id}", grant_id=f"grant-{vote_id}",
        chat_id=int(chat_id), scope_key=f"chat:{chat_id}",
        buyer_user_id=7001, revision=1, state=votes.VOTE_OPEN,
        intent=base_intent, question="q", proposal_text="p",
        poll_id=f"poll-{vote_id}", message_id=1,
        closes_at=int(closes_at), created_at=int(now), updated_at=int(now),
        notification=(mapping if mapping is not None else {}))


def _with_notification(vote, mapping):
    return votes.VoteRecord(**{**vote.__dict__, "notification": dict(mapping)})


def _store(path):
    return ShopVoteStore(str(path), now_fn=_now)


async def _plan_and_send(store, vote, bot, db, *, settings=None,
                         now=1000, limit=10):
    notifier = ShopVoteNotifier(store=store, bot=bot, db=db,
                                now_fn=lambda: now, settings=settings or {},
                                timezone_resolver=lambda _chat: "UTC")
    await notifier.on_published(vote, now=now)
    report = await notifier.tick(limit=limit, now=now)
    return notifier, report


@pytest.mark.asyncio
async def test_notification_tick_does_not_block_event_loop_while_db_locked(
        tmp_path):
    """The lifecycle tick runs on the same loop as user turns.

    Live 2.58.321: ``cancel_terminal_notifications`` issued BEGIN IMMEDIATE
    synchronously and waited its busy timeout on the loop (loop_lag 5-10 s).
    The synchronous store work must run off-loop so heartbeats/messages keep
    flowing while a writer is busy.
    """
    path = str(tmp_path / "notify.db")
    store = ShopVoteStore(path, now_fn=_now)
    store._conn.execute("PRAGMA busy_timeout=250")
    notifier = ShopVoteNotifier(
        store=store, bot=FakeBot(), db=MetaDb([]), now_fn=_now, settings={},
        timezone_resolver=lambda _chat: "UTC")
    locked = threading.Event()
    release = threading.Event()

    def hold_lock():
        conn = sqlite3.connect(path, timeout=0)
        try:
            conn.execute("PRAGMA busy_timeout=0")
            conn.execute("BEGIN IMMEDIATE")
            locked.set()
            release.wait(timeout=5)
            conn.rollback()
        finally:
            conn.close()

    beats = 0
    stop = False

    async def heartbeat():
        nonlocal beats
        while not stop:
            beats += 1
            await asyncio.sleep(0.01)

    lock_task = asyncio.create_task(asyncio.to_thread(hold_lock))
    beat_task = asyncio.create_task(heartbeat())
    try:
        await asyncio.wait_for(asyncio.to_thread(locked.wait, 5), timeout=6)
        await asyncio.sleep(0.05)
        before = beats
        tick_task = asyncio.create_task(notifier.tick(limit=1, now=_now()))
        await asyncio.sleep(0.25)
        after = beats
        release.set()
        try:
            await asyncio.wait_for(tick_task, timeout=5)
        except Exception:      # noqa: BLE001 - locked is a valid outcome
            pass
        assert after - before >= 5, (
            f"event loop was blocked by the notification tick: "
            f"{after - before} heartbeats in 250 ms")
    finally:
        release.set()
        stop = True
        beat_task.cancel()
        try:
            await beat_task
        except asyncio.CancelledError:
            pass
        await asyncio.gather(lock_task, return_exceptions=True)
        store.close()


# ── strategies and neutrality ──────────────────────────────────────────
@pytest.mark.asyncio
async def test_light_uses_one_plain_silent_message_and_no_entities(tmp_path):
    store = _store(tmp_path / "light.db")
    vote = _make_vote(severity="light", minimum="none", vote_id="light")
    store.create(vote)
    bot = FakeBot(members={1: "member"})
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    try:
        notifier, report = await _plan_and_send(store, vote, bot, db)
        assert report["sent"] == ["light:notify:0"]
        assert len(bot.messages) == 1
        message = bot.messages[0]
        assert message["chat_id"] == vote.chat_id
        assert message["text"] == NOTIFY_TEXT
        assert not message.get("entities")
        assert message["disable_notification"] is False
        coverage = notifier.coverage_for(vote.vote_id)
        assert coverage["strategy_used"] == STRATEGY_NONE
        assert coverage["gap"] is False
    finally:
        store.close()


@pytest.mark.asyncio
async def test_recently_active_is_limited_to_window_and_verified_members(
        tmp_path):
    store = _store(tmp_path / "recent.db")
    vote = _make_vote(severity="moderate", minimum="recently_active",
                      vote_id="recent")
    store.create(vote)
    db = MetaDb([
        {"user_id": 1, "last_seen": 950},
        {"user_id": 2, "last_seen": -5000},
        {"user_id": 3, "last_seen": 990},
        {"user_id": 4, "last_seen": 970},
    ])
    bot = FakeBot(members={1: "member", 2: "member", 3: "left",
                           4: "member"},
                  names={4: {"username": "", "first_name": "Без ника"}})
    try:
        notifier, _report = await _plan_and_send(
            store, vote, bot, db,
            settings={"shop.votes.notify.recent_window_seconds": 300})
        message = bot.messages[0]
        assert "@member1" in message["text"]
        assert "@member2" not in message["text"]
        assert "@member3" not in message["text"]
        assert "Без ника" in message["text"]
        entity_types = [getattr(item, "type", "")
                        for item in message["entities"]]
        assert "text_mention" in entity_types
        text_mention = [item for item in message["entities"]
                        if getattr(item, "type", "") == "text_mention"][0]
        assert text_mention.user.id == 4
        coverage = notifier.coverage_for(vote.vote_id)
        assert coverage["strategy_used"] == STRATEGY_RECENTLY_ACTIVE
        assert coverage["gap"] is True
        assert coverage["gap_reason"] == "roster_partial"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_moderate_empty_recent_falls_back_to_known_with_gap(tmp_path):
    store = _store(tmp_path / "fallback.db")
    vote = _make_vote(severity="moderate", minimum="recently_active",
                      vote_id="fallback")
    store.create(vote)
    db = MetaDb([{"user_id": 1, "last_seen": -5000},
                 {"user_id": 2, "last_seen": -4000}])
    bot = FakeBot(members={1: "member", 2: "member"})
    try:
        notifier, _report = await _plan_and_send(
            store, vote, bot, db,
            settings={"shop.votes.notify.recent_window_seconds": 300})
        message = bot.messages[0]
        assert "@member1" in message["text"]
        assert "@member2" in message["text"]
        coverage = notifier.coverage_for(vote.vote_id)
        assert coverage["strategy_requested"] == STRATEGY_RECENTLY_ACTIVE
        assert coverage["strategy_used"] == STRATEGY_KNOWN_MEMBERS
        assert coverage["gap"] is True
        assert coverage["gap_reason"] == "recently_active_empty"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_severe_broad_includes_addressee_and_pins_once(tmp_path):
    store = _store(tmp_path / "broad.db")
    vote = _make_vote(severity="severe", minimum="broad_chat",
                      vote_id="broad", notification=False)
    vote = votes.VoteRecord(**{
        **vote.__dict__,
        "notification": {"severity": "severe", "minimum": "broad_chat",
                         "allow_pin": True, "pin_important": True,
                         "reminder_strategy": "none",
                         "reminder_allowed": False,
                         "eligible_voters": 3}})
    store.create(vote)
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    bot = FakeBot(admins=[9001], members={1: "member", 9001: "creator",
                                          TARGET: "member"})
    try:
        notifier, _report = await _plan_and_send(store, vote, bot, db)
        message = bot.messages[0]
        assert "@member1" in message["text"]
        assert "@member9001" in message["text"]
        assert "@member5005" in message["text"]
        # Owner contract: the vote lifecycle owns the single loud pin of the
        # poll message; the notifier no longer pins or writes the pin marker.
        assert len(bot.pins) == 0
        assert notifier.coverage_for(vote.vote_id)["pin"] is True
        assert store.get(vote.vote_id).pinned_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_quiet_hours_plain_for_moderate_but_severe_notifies(tmp_path):
    moderate = _make_vote(severity="moderate", minimum="recently_active",
                          vote_id="quiet-mod")
    severe = _make_vote(severity="severe", minimum="broad_chat",
                        vote_id="quiet-sev", pin_important=True)
    store = _store(tmp_path / "quiet.db")
    store.create(moderate)
    store.create(severe)
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    bot = FakeBot(members={1: "member", TARGET: "member"})
    settings = {"shop.votes.notify.quiet_hours": "00:00-23:59",
                "shop.votes.notify.allow_pin": False}
    try:
        notifier = ShopVoteNotifier(
            store=store, bot=bot, db=db, now_fn=lambda: 1000,
            settings=settings, timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(moderate, now=1000)
        await notifier.tick(limit=10, now=1000)
        plain = [item for item in bot.messages
                 if item["chat_id"] == moderate.chat_id]
        assert plain and not plain[0].get("entities")
        assert plain[0]["disable_notification"] is True
        assert notifier.coverage_for(moderate.vote_id)["gap_reason"] == \
            "quiet_hours"

        await notifier.on_published(severe, now=1000)
        await notifier.tick(limit=10, now=1003)
        mention = [item for item in bot.messages if item.get("entities")]
        assert mention and mention[0]["disable_notification"] is False
        assert len(bot.pins) == 0
        assert notifier.coverage_for(severe.vote_id)["pin"] is True
    finally:
        store.close()


@pytest.mark.asyncio
async def test_unverified_addressee_is_never_invented(tmp_path):
    store = _store(tmp_path / "invent.db")
    vote = _make_vote(severity="serious", minimum="known_members",
                      vote_id="invent",
                      intent={"target_user_id": 777})
    store.create(vote)
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    bot = FakeBot(members={1: "member", 777: "left"})
    try:
        notifier, _report = await _plan_and_send(store, vote, bot, db)
        message = bot.messages[0]
        assert "777" not in message["text"]
        assert all(getattr(getattr(item, "user", None), "id", None) != 777
                   for item in message["entities"])
        coverage = notifier.coverage_for(vote.vote_id)
        assert coverage["gap"] is True
    finally:
        store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("severity,minimum", [
    ("serious", "known_members"),
    ("severe", "broad_chat"),
])
async def test_hard_minimum_zero_recipients_fails_closed(
        tmp_path, severity, minimum):
    """B1: no verified recipients must not produce a plain `sent` row."""
    store = _store(tmp_path / f"hard-{severity}.db")
    vote = _make_vote(
        vote_id=f"hard-{severity}", severity=severity, minimum=minimum,
        intent={"target_user_id": None})
    vote = _with_notification(vote, {
        "severity": severity, "minimum": minimum,
        "allow_pin": False, "pin_important": False,
        "reminder_allowed": False, "reminder_strategy": REMINDER_NONE,
        "require_minimum": True, "eligible_voters": 5})
    store.create(vote)
    bot = FakeBot()
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=MetaDb([]),
                                    now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        report = await notifier.on_published(vote, now=1000)
        assert report["planned"] == 0
        assert store.notification_rows(vote.vote_id) == []
        coverage = notifier.coverage_for(vote.vote_id)
        assert coverage["strategy_used"] == STRATEGY_NONE
        assert coverage["gap_reason"] == "notification_unavailable"
        await notifier.tick(limit=10, now=1000)
        assert bot.messages == []
        assert notifier.finalize_gate(vote, now=1000) == "wait"
        assert notifier.finalize_gate(vote, now=int(vote.closes_at) + 121) == "undelivered"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_pin_requires_pin_important_policy(tmp_path):
    """B3: allow_pin alone is not enough; pin_important=false suppresses."""
    store = _store(tmp_path / "pin-false.db")
    vote = _make_vote(vote_id="pin-false", severity="serious",
                      minimum="known_members", pin_important=False)
    vote = _with_notification(vote, {
        "severity": "serious", "minimum": "known_members",
        "allow_pin": True, "pin_important": False,
        "reminder_strategy": REMINDER_NONE,
        "eligible_voters": 2})
    store.create(vote)
    bot = FakeBot(members={TARGET: "member"})
    try:
        notifier, _report = await _plan_and_send(store, vote, bot,
                                                 MetaDb([]))
        assert bot.pins == []
        assert notifier.coverage_for(vote.vote_id)["pin"] is False
    finally:
        store.close()


@pytest.mark.asyncio
async def test_pin_important_true_pins_hard_class(tmp_path):
    store = _store(tmp_path / "pin-true.db")
    vote = _make_vote(vote_id="pin-true", severity="serious",
                      minimum="known_members", pin_important=True)
    vote = _with_notification(vote, {
        "severity": "serious", "minimum": "known_members",
        "allow_pin": True, "pin_important": True,
        "reminder_strategy": REMINDER_NONE,
        "eligible_voters": 2})
    store.create(vote)
    bot = FakeBot(members={TARGET: "member"})
    try:
        notifier, _report = await _plan_and_send(store, vote, bot,
                                                 MetaDb([]))
        assert len(bot.pins) == 0
        assert notifier.coverage_for(vote.vote_id)["pin"] is True
    finally:
        store.close()


@pytest.mark.asyncio
async def test_reminder_strategy_none_blocks_reminder(tmp_path):
    """B3: reminder_strategy=none wins over the global reminder flag."""
    store = _store(tmp_path / "no-reminder.db")
    vote = _make_vote(vote_id="no-reminder", closes_at=2200,
                      reminder_strategy="none")
    store.create(vote)
    bot = FakeBot(members={1: "member", TARGET: "member"})
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=MetaDb([]),
                                    now_fn=_now, settings={
                                        "shop.votes.notify.reminder_allowed":
                                        True},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(vote, now=1000)
        assert await notifier.ensure_reminder(
            store.get(vote.vote_id), now=1300) == 0
        assert store.notification_rows(vote.vote_id, "reminder") == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_notification_strategy_alias_is_read_from_policy(tmp_path):
    """B3: POLICY uses notification_strategy, contract uses strategy."""
    store = _store(tmp_path / "alias.db")
    vote = _make_vote(vote_id="alias", notification=False)
    vote = _with_notification(vote, {
        "severity": "moderate", "notification_strategy": "recently_active",
        "pin_important": False, "reminder_strategy": "none",
        "eligible_voters": 1})
    store.create(vote)
    bot = FakeBot(members={1: "member"})
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    try:
        notifier, _report = await _plan_and_send(
            store, vote, bot, db,
            settings={"shop.votes.notify.recent_window_seconds": 300})
        coverage = notifier.coverage_for(vote.vote_id)
        assert coverage["strategy_requested"] == STRATEGY_RECENTLY_ACTIVE
        assert coverage["strategy_used"] == STRATEGY_RECENTLY_ACTIVE
    finally:
        store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("field,value", [
    ("notification_strategy", "urgency_high"),
    ("pin_important", "yes"),
    ("reminder_strategy", "later"),
    ("quiet_hours", "99:99-00:00"),
])
async def test_unknown_policy_values_fail_closed(tmp_path, field, value):
    """B3: unknown structured values are not guessed; hard gate fails."""
    store = _store(tmp_path / f"invalid-{field}.db")
    vote = _make_vote(vote_id=f"invalid-{field}", notification=False)
    mapping = {"severity": "serious", "minimum": "known_members",
               "allow_pin": True, "pin_important": True,
               "reminder_strategy": "none", "eligible_voters": 2}
    mapping[field] = value
    vote = _with_notification(vote, mapping)
    store.create(vote)
    bot = FakeBot(members={TARGET: "member"})
    try:
        policy = NotificationPolicy.from_mapping(
            mapping, vote=vote, settings=lambda _key, default: default)
        assert policy is not None and policy.valid is False
        assert field in policy.invalid_reason
        notifier = ShopVoteNotifier(store=store, bot=bot, db=MetaDb([]),
                                    now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(vote, now=1000)
        assert store.notification_rows(vote.vote_id) == []
        await notifier.tick(limit=10, now=1000)
        assert bot.messages == []
        assert notifier.finalize_gate(vote, now=int(vote.closes_at) + 121) == "undelivered"
    finally:
        store.close()


# ── idempotency, restart, errors, pacing ──────────────────────────────
@pytest.mark.asyncio
async def test_plan_is_idempotent_and_sent_is_not_resent_after_restart(
        tmp_path):
    path = tmp_path / "restart.db"
    store = _store(path)
    vote = _make_vote(vote_id="restart")
    store.create(vote)
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    bot = FakeBot(members={1: "member", TARGET: "member"})
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=db,
                                    now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(vote, now=1000)
        first_rows = store.notification_rows(vote.vote_id)
        await notifier.on_published(vote, now=1000)
        assert len(store.notification_rows(vote.vote_id)) == len(first_rows)
        await notifier.tick(limit=10, now=1000)
        assert len(bot.messages) == 1
        assert store.get(vote.vote_id).notified_at is not None

        store.close()
        reopened = _store(path)
        bot2 = FakeBot(members={1: "member", TARGET: "member"})
        notifier2 = ShopVoteNotifier(store=reopened, bot=bot2, db=db,
                                     now_fn=_now, settings={},
                                     timezone_resolver=lambda _chat: "UTC")
        report = await notifier2.tick(limit=10, now=1000)
        assert report["sent"] == []
        assert bot2.messages == []
        reopened.close()
    finally:
        store.close()


@pytest.mark.asyncio
async def test_floodwait_keeps_pending_without_sleeping_or_duplicate(
        tmp_path):
    store = _store(tmp_path / "flood.db")
    vote = _make_vote(vote_id="flood")
    store.create(vote)
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    bot = FakeBot(members={1: "member", TARGET: "member"},
                  fail_sequence=[RetryAfter(5), None])
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=db,
                                    now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(vote, now=1000)
        report = await notifier.tick(limit=10, now=1000)
        assert report["retried"] == ["flood:notify:0"]
        row = store.notification_rows(vote.vote_id, "notify")[0]
        assert row["state"] == "pending"
        assert row["next_attempt_at"] == 1005
        await notifier.tick(limit=10, now=1004)
        assert bot.messages == []
        await notifier.tick(limit=10, now=1005)
        assert len(bot.messages) == 1
        row = store.notification_rows(vote.vote_id, "notify")[0]
        assert row["state"] == "sent"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_unknown_mass_mention_outcome_is_terminal_at_most_once(
        tmp_path):
    store = _store(tmp_path / "unknown.db")
    vote = _make_vote(vote_id="unknown")
    store.create(vote)
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    bot = FakeBot(members={1: "member", TARGET: "member"},
                  fail_sequence=[asyncio.TimeoutError()])
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=db,
                                    now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(vote, now=1000)
        await notifier.tick(limit=10, now=1000)
        row = store.notification_rows(vote.vote_id, "notify")[0]
        assert row["state"] == "failed"
        assert row["last_error"] == "delivery_unknown"
        await notifier.tick(limit=10, now=2000)
        assert bot.messages == []
        actions = [event["action"] for event in store.events(vote.vote_id)]
        assert "notify_delivery_unknown" in actions
    finally:
        store.close()


@pytest.mark.asyncio
async def test_plain_unknown_outcome_retries_then_fails_at_max_attempts(
        tmp_path):
    store = _store(tmp_path / "plain.db")
    vote = _make_vote(severity="light", minimum="none", vote_id="plain")
    store.create(vote)
    bot = FakeBot(fail_sequence=[asyncio.TimeoutError(),
                                 asyncio.TimeoutError(),
                                 asyncio.TimeoutError()])
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=MetaDb([]),
                                    now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(vote, now=1000)
        for moment in (1000, 1003, 1006):
            await notifier.tick(limit=10, now=moment)
        row = store.notification_rows(vote.vote_id, "notify")[0]
        assert row["state"] == "failed"
        assert row["attempt"] == 3
        assert bot.messages == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_terminal_vote_cancels_pending_without_sending(tmp_path):
    store = _store(tmp_path / "cancel.db")
    vote = _make_vote(vote_id="cancel")
    store.create(vote)
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    bot = FakeBot(members={1: "member", TARGET: "member"})
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=db,
                                    now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(vote, now=1000)
        assert store.transition(vote.vote_id, expected=(votes.VOTE_OPEN,),
                                state=votes.VOTE_CANCELLED)
        await notifier.tick(limit=10, now=1000)
        assert bot.messages == []
        assert store.notification_rows(vote.vote_id)[0]["state"] == \
            "cancelled"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_reminder_is_planned_once_for_long_poll(tmp_path):
    store = _store(tmp_path / "remind.db")
    long_vote = _make_vote(vote_id="long", closes_at=2200,
                           reminder_strategy="once_before_close")
    short_vote = _make_vote(vote_id="short", closes_at=1500)
    store.create(long_vote)
    store.create(short_vote)
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    bot = FakeBot(members={1: "member", TARGET: "member"})
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=db,
                                    now_fn=_now, settings={
                                        "shop.votes.notify.reminder_allowed":
                                        True},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(long_vote, now=1000)
        await notifier.on_published(short_vote, now=1000)
        await notifier.tick(limit=10, now=1299)
        assert store.notification_rows("long", "reminder") == []
        assert store.notification_rows("short", "reminder") == []
        await notifier.ensure_reminder(store.get("long"), now=1300)
        assert len(store.notification_rows("long", "reminder")) == 1
        await notifier.tick(limit=10, now=1300)
        reminders = store.notification_rows("long", "reminder")
        assert reminders[0]["state"] == "sent"
        assert any(REMINDER_TEXT in item["text"] for item in bot.messages)
        await notifier.tick(limit=10, now=1300)
        assert len(store.notification_rows("long", "reminder")) == 1
        assert store.get("long").reminded_at is not None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_two_votes_same_chat_are_paced_not_duplicated(tmp_path):
    store = _store(tmp_path / "pace.db")
    one = _make_vote(vote_id="one")
    two = _make_vote(vote_id="two")
    store.create(one)
    store.create(two)
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    bot = FakeBot(members={1: "member", TARGET: "member"})
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=db,
                                    now_fn=_now, settings={
                                        "shop.votes.notify.send_interval_seconds":
                                        3},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(one, now=1000)
        await notifier.on_published(two, now=1000)
        first = await notifier.tick(limit=10, now=1000)
        assert len(first["sent"]) == 1
        assert len(bot.messages) == 1
        second = await notifier.tick(limit=10, now=1000)
        assert second["sent"] == []
        assert len(bot.messages) == 1
        third = await notifier.tick(limit=10, now=1003)
        assert len(third["sent"]) == 1
        assert len(bot.messages) == 2
        fourth = await notifier.tick(limit=10, now=1003)
        assert fourth["sent"] == []
        assert len(bot.messages) == 2
        for vote_id in ("one", "two"):
            assert store.notification_rows(vote_id)[0]["state"] == "sent"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_chunking_covers_every_recipient_without_truncation(tmp_path):
    store = _store(tmp_path / "chunks.db")
    vote = _make_vote(vote_id="chunks", eligible=1000)
    store.create(vote)
    rows = [{"user_id": 10_000 + index, "last_seen": 900}
            for index in range(700)]
    db = MetaDb(rows)
    members = {int(item["user_id"]): "member" for item in rows}
    members[TARGET] = "member"
    names = {int(item["user_id"]): {"username": "",
                                    "first_name": f"Участник{index:04d}"}
             for index, item in enumerate(rows)}
    bot = FakeBot(members=members, names=names)
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=db,
                                    now_fn=_now, settings={
                                        "shop.votes.notify.allow_pin": False},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(vote, now=1000)
        outbox = store.notification_rows(vote.vote_id, "notify")
        assert len(outbox) > 1
        chunk_count = int(outbox[0]["chunk_count"])
        assert chunk_count == len(outbox)
        for row in outbox:
            assert await notifier._deliver(row, 1000) == "sent"
        mentioned = set()
        for message in bot.messages:
            assert len(message["text"]) <= 4096
            mentioned.update(
                item.user.id for item in message.get("entities") or []
                if getattr(item, "type", "") == "text_mention")
        assert mentioned == {10_000 + index for index in range(700)}
        coverage = notifier.coverage_for(vote.vote_id)
        assert coverage["recipients"] == 701
        assert coverage["gap"] is True
    finally:
        store.close()


@pytest.mark.asyncio
async def test_stale_mass_mention_becomes_failed_not_resent(tmp_path):
    store = _store(tmp_path / "stale-mass.db")
    vote = _make_vote(vote_id="stale-mass")
    store.create(vote)
    db = MetaDb([{"user_id": 1, "last_seen": 900}])
    bot = FakeBot(members={1: "member", TARGET: "member"})
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=db,
                                    now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(vote, now=1000)
        claimed = store.claim_notification(1000)
        assert claimed is not None and claimed["state"] == "sending"
        fresh = ShopVoteNotifier(store=store, bot=bot, db=db, now_fn=_now,
                                 settings={},
                                 timezone_resolver=lambda _chat: "UTC")
        await fresh.tick(limit=10, now=1200)
        row = store.notification_rows(vote.vote_id, "notify")[0]
        assert row["state"] == "failed"
        assert row["last_error"] == "delivery_unknown"
        assert bot.messages == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_stale_plain_message_is_reclaimed_and_sent_once(tmp_path):
    store = _store(tmp_path / "stale-plain.db")
    vote = _make_vote(severity="light", minimum="none", vote_id="stale-plain")
    store.create(vote)
    bot = FakeBot()
    try:
        notifier = ShopVoteNotifier(store=store, bot=bot, db=MetaDb([]),
                                    now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(vote, now=1000)
        claimed = store.claim_notification(1000)
        assert claimed is not None and claimed["state"] == "sending"
        fresh = ShopVoteNotifier(store=store, bot=bot, db=MetaDb([]),
                                 now_fn=_now, settings={},
                                 timezone_resolver=lambda _chat: "UTC")
        report = await fresh.tick(limit=10, now=1200)
        assert report["sent"] == ["stale-plain:notify:0"]
        assert len(bot.messages) == 1
        assert store.notification_rows(vote.vote_id)[0]["state"] == "sent"
    finally:
        store.close()


# ── lifecycle integration ─────────────────────────────────────────────
def _lifecycle_stack(tmp_path, *, bot, db, settings=None):
    path = str(tmp_path / "lifecycle.db")
    conn = sqlite3.connect(path)
    votes.ensure_schema(conn)
    conn.close()
    shop_store = SQLiteShopStore(path)
    catalog = ShopCatalog(settings=MappingSettings(
        {"shop.products.moderation.price_xtr": 75,
         "shop.products.personality_vote.price_xtr": 75}))
    orders = OrderService(shop_store, catalog,
                          reservation_ttl=timedelta(minutes=15))
    store = ShopVoteStore(path, now_fn=_now)
    grants = FakeGrants()
    persona = FakePersona()
    notifier = ShopVoteNotifier(store=store, bot=bot, db=db, now_fn=_now,
                                settings=settings or {},
                                timezone_resolver=lambda _chat: "UTC")
    lifecycle = ShopVoteLifecycle(
        store=store, orders=orders, bot=bot, grants=grants, db=None,
        persona=persona, notifier=notifier, now_fn=_now)
    return SimpleNamespace(
        path=path, shop_store=shop_store, catalog=catalog, orders=orders,
        store=store, bot=bot, grants=grants, persona=persona,
        lifecycle=lifecycle, notifier=notifier)


def _close(stack):
    stack.store.close()
    stack.shop_store.close()


async def _publish(stack, *, notification):
    order = make_order(stack, product=ProductKey.MODERATION, paid=True,
                       duration=86400)
    return order, await stack.lifecycle.publish_moderation(
        order=order, grant_id=f"grant:{order.order_id}",
        intent=_intent(duration=86400), target_facts=SimpleNamespace(ok=True),
        notification_policy=notification)


@pytest.mark.asyncio
async def test_serious_undelivered_fails_closed_and_refunds(tmp_path):
    bot = FakeBot(members={TARGET: "member"},
                  fail_sequence=[None, Rejected(403)])
    stack = _lifecycle_stack(tmp_path, bot=bot, db=MetaDb([]))
    try:
        order, result = await _publish(stack, notification={
            "severity": "serious", "minimum": "known_members",
            "require_minimum": True, "allow_pin": False,
            "reminder_allowed": False, "eligible_voters": 1})
        assert result.ok
        vote = stack.store.get(result.vote_id)
        await stack.notifier.tick(limit=10, now=_now())
        row = stack.store.notification_rows(vote.vote_id, "notify")[0]
        assert row["state"] == "failed"
        CLOCK["now"] = int(vote.closes_at) + 121
        assert await stack.lifecycle.finalize_vote(vote.vote_id) is True
        fresh = stack.store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.failure_reason == "notification_undelivered"
        kinds = [str(getattr(entry.kind, "value", entry.kind))
                 for entry in stack.shop_store.entries_for_order(
                     order.order_id)]
        assert "refund_attention" in kinds
    finally:
        _close(stack)
        CLOCK["now"] = 1_800_000_000


@pytest.mark.asyncio
async def test_partial_delivery_allows_approval_with_coverage_partial(
        tmp_path):
    rows = [{"user_id": 10_000 + index, "last_seen": 900}
            for index in range(700)]
    members = {int(item["user_id"]): "member" for item in rows}
    members[TARGET] = "member"
    names = {int(item["user_id"]): {"username": "",
                                    "first_name": f"Участник{index:04d}"}
             for index, item in enumerate(rows)}
    bot = FakeBot(members=members, names=names,
                  fail_sequence=[None, None, Rejected(403)])
    stack = _lifecycle_stack(tmp_path, bot=bot, db=MetaDb(rows))
    try:
        _order, result = await _publish(stack, notification={
            "severity": "severe", "minimum": "broad_chat",
            "require_minimum": True, "allow_pin": False,
            "reminder_allowed": False, "eligible_voters": 701})
        vote = stack.store.get(result.vote_id)
        await stack.notifier.tick(limit=10, now=_now())
        await stack.notifier.tick(limit=10, now=_now() + 3)
        outbox = stack.store.notification_rows(vote.vote_id, "notify")
        assert any(row["state"] == "sent" for row in outbox)
        assert any(row["state"] == "failed" for row in outbox)
        for user_id, option in ((1, 0), (2, 0), (3, 0)):
            stack.lifecycle.record_ballot(vote.poll_id, user_id=user_id,
                                          option_ids=[option],
                                          update_order=_now())
        bot.native_total = 3
        assert await stack.lifecycle.finalize_vote(vote.vote_id) is True
        fresh = stack.store.get(vote.vote_id)
        assert fresh.state in (votes.VOTE_APPROVED, votes.VOTE_EXECUTING,
                               votes.VOTE_EXECUTED)
        assert fresh.result.get("coverage_partial") is True
    finally:
        _close(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize("severity,minimum", [
    ("light", "none"),
    ("moderate", "recently_active"),
])
async def test_quiet_hours_silence_poll_for_light_moderate(
        tmp_path, severity, minimum):
    """B2: quiet hours must silence the poll itself for light/moderate."""
    bot = FakeBot(members={TARGET: "member"})
    settings = {"shop.votes.notify.quiet_hours": "00:00-23:59",
                "shop.votes.notify.allow_pin": False}
    stack = _lifecycle_stack(tmp_path, bot=bot, db=MetaDb([]),
                             settings=settings)
    try:
        _order, result = await _publish(stack, notification={
            "severity": severity, "minimum": minimum,
            "allow_pin": False, "pin_important": False,
            "reminder_strategy": "none", "eligible_voters": 1})
        assert result.ok
        assert bot.polls[-1]["disable_notification"] is True
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_light_poll_is_silent_outside_quiet(tmp_path):
    """§2.6: light poll is silent by contract, not only in quiet hours."""
    bot = FakeBot(members={TARGET: "member"})
    stack = _lifecycle_stack(tmp_path, bot=bot, db=MetaDb([]))
    try:
        _order, result = await _publish(stack, notification={
            "severity": "light", "minimum": "none",
            "allow_pin": False, "pin_important": False,
            "reminder_strategy": "none", "eligible_voters": 1})
        assert result.ok
        assert bot.polls[-1]["disable_notification"] is True
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_quiet_hours_does_not_silence_serious_or_block_pin(tmp_path):
    """B2: serious/severe keep normal notification and pin during quiet."""
    bot = FakeBot(members={TARGET: "member"})
    settings = {"shop.votes.notify.quiet_hours": "00:00-23:59"}
    stack = _lifecycle_stack(tmp_path, bot=bot, db=MetaDb([]),
                             settings=settings)
    try:
        _order, result = await _publish(stack, notification={
            "severity": "serious", "minimum": "known_members",
            "allow_pin": True, "pin_important": True,
            "reminder_strategy": "none", "require_minimum": True,
            "eligible_voters": 1})
        assert result.ok
        assert bot.polls[-1]["disable_notification"] is False
        await stack.notifier.tick(limit=10, now=_now())
        assert len(bot.pins) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize("severity,minimum", [
    ("serious", "known_members"),
    ("severe", "broad_chat"),
])
async def test_hard_minimum_zero_recipients_is_not_executed(
        tmp_path, severity, minimum):
    """B1 end-to-end: no verified roster -> VOTE_FAILED, never executed."""
    bot = FakeBot()
    stack = _lifecycle_stack(tmp_path, bot=bot, db=MetaDb([]))
    try:
        order = make_order(stack, product=ProductKey.PERSONALITY_VOTE,
                           paid=True, duration=86400)
        result = await stack.lifecycle.publish_personality(
            order=order, grant_id=f"grant:{order.order_id}",
            proposal_text="новая личность",
            notification_policy={
                "severity": severity, "minimum": minimum,
                "allow_pin": False, "pin_important": False,
                "reminder_strategy": "none", "require_minimum": True,
                "eligible_voters": 5})
        assert result.ok
        vote = stack.store.get(result.vote_id)
        assert stack.store.notification_rows(vote.vote_id) == []
        await stack.notifier.tick(limit=10, now=_now())
        assert all(NOTIFY_TEXT not in item["text"] for item in bot.messages)
        CLOCK["now"] = int(vote.closes_at) + 121
        assert await stack.lifecycle.finalize_vote(vote.vote_id) is True
        fresh = stack.store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.failure_reason == "notification_undelivered"
    finally:
        _close(stack)
        CLOCK["now"] = 1_800_000_000


@pytest.mark.asyncio
async def test_cancel_before_tick_sends_no_notification(tmp_path):
    bot = FakeBot(members={TARGET: "member"})
    stack = _lifecycle_stack(tmp_path, bot=bot, db=MetaDb([]))
    try:
        order, result = await _publish(stack, notification={
            "severity": "serious", "minimum": "known_members",
            "require_minimum": True, "allow_pin": False,
            "reminder_allowed": False, "eligible_voters": 1})
        assert result.ok
        vote = stack.store.get(result.vote_id)
        cancelled = await stack.lifecycle.cancel(
            vote.vote_id, actor_user_id=int(order.buyer_user_id),
            reason="buyer_cancelled")
        assert cancelled.ok
        await stack.notifier.tick(limit=10, now=_now())
        assert all(NOTIFY_TEXT not in item["text"] for item in bot.messages)
        assert all(row["state"] == "cancelled"
                   for row in stack.store.notification_rows(vote.vote_id))
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_publish_replay_keeps_one_notification_plan(tmp_path):
    bot = FakeBot(members={TARGET: "member"})
    stack = _lifecycle_stack(tmp_path, bot=bot, db=MetaDb([]))
    try:
        order = make_order(stack, product=ProductKey.MODERATION, paid=True,
                           duration=86400)
        notification = {"severity": "serious",
                        "minimum": "known_members",
                        "require_minimum": True, "allow_pin": False,
                        "reminder_allowed": False, "eligible_voters": 1}
        first = await stack.lifecycle.publish_moderation(
            order=order, grant_id=f"grant:{order.order_id}",
            intent=_intent(), target_facts=SimpleNamespace(ok=True),
            notification_policy=notification)
        assert first.ok
        rows = stack.store.notification_rows(first.vote_id, "notify")
        second = await stack.lifecycle.publish_moderation(
            order=order, grant_id=f"grant:{order.order_id}",
            intent=_intent(), target_facts=SimpleNamespace(ok=True),
            notification_policy=notification)
        assert second.duplicate is True
        assert len(stack.store.notification_rows(first.vote_id, "notify")) \
            == len(rows)
    finally:
        _close(stack)


# ── B4: invalid bool fields cannot open the hard gate ─────────────────
@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["no", 0])
async def test_invalid_require_minimum_keeps_hard_gate_closed(tmp_path, value):
    """A non-bool require_minimum is invalid, not `false`.

    ``from_mapping`` coerces ``"no"``/``0`` to ``False`` while marking the
    policy invalid.  The hard gate must still fail closed: an invalid policy
    cannot prove that the serious notification minimum was waived.
    """
    store = _store(tmp_path / f"invalid-min-{value}.db")
    vote = _make_vote(
        vote_id=f"invalid-min-{value}", severity="serious",
        minimum="known_members", intent={"target_user_id": None})
    mapping = {"severity": "serious", "minimum": "known_members",
               "allow_pin": False, "pin_important": False,
               "reminder_strategy": REMINDER_NONE,
               "require_minimum": value, "eligible_voters": 5}
    vote = _with_notification(vote, mapping)
    store.create(vote)
    try:
        policy = NotificationPolicy.from_mapping(
            mapping, vote=vote, settings=lambda _key, default: default)
        assert policy is not None
        assert policy.valid is False
        assert policy.enabled is False
        assert "require_minimum" in policy.invalid_reason
        assert policy.require_minimum is False      # coerced, yet invalid
        assert policy.block_on_undelivered is True
        notifier = ShopVoteNotifier(store=store, bot=FakeBot(),
                                    db=MetaDb([]), now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        await notifier.on_published(vote, now=1000)
        assert store.notification_rows(vote.vote_id) == []
        assert notifier.finalize_gate(vote, now=1000) == "wait"
        assert notifier.finalize_gate(
            vote, now=int(vote.closes_at) + 121) == "undelivered"
    finally:
        store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["no", 0])
async def test_invalid_require_minimum_cannot_execute_vote(tmp_path, value):
    """B4 end-to-end: an approving poll still fails closed on invalid policy."""
    bot = FakeBot()
    stack = _lifecycle_stack(tmp_path, bot=bot, db=MetaDb([]))
    try:
        order = make_order(stack, product=ProductKey.PERSONALITY_VOTE,
                           paid=True, duration=86400)
        result = await stack.lifecycle.publish_personality(
            order=order, grant_id=f"grant:{order.order_id}",
            proposal_text="новая личность",
            notification_policy={
                "severity": "serious", "minimum": "known_members",
                "allow_pin": False, "pin_important": False,
                "reminder_strategy": "none", "require_minimum": value,
                "eligible_voters": 5})
        assert result.ok
        vote = stack.store.get(result.vote_id)
        assert vote.notification["require_minimum"] == value
        assert stack.store.notification_rows(vote.vote_id) == []
        for user_id in (101, 102, 103):
            assert stack.lifecycle.record_ballot(
                vote.poll_id, user_id=user_id, option_ids=[0],
                update_order=_now())
        bot.native_total = 3
        CLOCK["now"] = int(vote.closes_at) + 121
        assert await stack.lifecycle.finalize_vote(vote.vote_id) is True
        fresh = stack.store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.failure_reason == "notification_undelivered"
    finally:
        _close(stack)
        CLOCK["now"] = 1_800_000_000


@pytest.mark.asyncio
@pytest.mark.parametrize("mapping", [
    {"minimum": "known_members", "require_minimum": True,
     "eligible_voters": 5},
    {"severity": "urgent", "minimum": "known_members",
     "require_minimum": True, "eligible_voters": 5},
])
async def test_poll_without_recognised_severity_fails_closed(
        tmp_path, mapping):
    """Missing/unknown severity is not provably light; fail closed, not open."""
    store = _store(tmp_path / "unresolved-severity.db")
    vote = _with_notification(
        _make_vote(vote_id="unresolved-severity", severity="serious",
                   minimum="known_members", intent={"target_user_id": None}),
        mapping)
    store.create(vote)
    try:
        assert NotificationPolicy.from_mapping(
            mapping, vote=vote, settings=lambda _key, default: default) is None
        notifier = ShopVoteNotifier(store=store, bot=FakeBot(),
                                    db=MetaDb([]), now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        assert notifier.finalize_gate(vote, now=1000) == "wait"
        assert notifier.finalize_gate(
            vote, now=int(vote.closes_at) + 121) == "undelivered"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_no_chat_id_setting_uses_three_arg_resolver(tmp_path):
    """The production ``setting_for(chat_id, key, default)`` seam is 3-arg.

    The no-chat finalize gate passes no chat id; the key must never be sent as
    the first positional argument (it would be parsed as a chat id).  The same
    seam must still resolve a chat-scoped override when a chat id is supplied.
    """
    key = "shop.votes.notify.finalize_grace_seconds"

    async def reader(chat_id):
        return {"overrides": {key: 55}}, "persisted", True

    resolver = ShopConfigResolver(
        settings=MappingSettings({key: 45}), chat_params_reader=reader)
    await resolver.scope(CHAT)
    store = _store(tmp_path / "three-arg-settings.db")
    try:
        notifier = ShopVoteNotifier(
            store=store, bot=FakeBot(), db=MetaDb([]), now_fn=_now,
            settings=resolver.setting_for,
            timezone_resolver=lambda _chat: "UTC")
        assert notifier._setting(key, 120) == 45
        assert notifier._setting(key, 120, chat_id=CHAT) == 55
    finally:
        store.close()


def test_unrecognised_severity_uses_configured_grace_without_exception(
        tmp_path, caplog):
    """The no-chat gate must use the configured grace, not the 120 s fallback."""
    import logging

    key = "shop.votes.notify.finalize_grace_seconds"
    resolver = ShopConfigResolver(settings=MappingSettings({key: 45}))
    store = _store(tmp_path / "unresolved-severity-grace.db")
    vote = _with_notification(
        _make_vote(vote_id="unresolved-severity-grace", severity="serious",
                   minimum="known_members", intent={"target_user_id": None},
                   closes_at=1600),
        {"severity": "mystery", "minimum": "none"})
    store.create(vote)
    try:
        notifier = ShopVoteNotifier(
            store=store, bot=FakeBot(), db=MetaDb([]), now_fn=_now,
            settings=resolver.setting_for,
            timezone_resolver=lambda _chat: "UTC")
        with caplog.at_level(logging.WARNING):
            assert notifier.finalize_gate(vote, now=1644) == "wait"
            assert notifier.finalize_gate(vote, now=1645) == "undelivered"
        assert "ValueError" not in caplog.text
        assert "Traceback" not in caplog.text
    finally:
        store.close()


def test_legacy_two_arg_settings_callable_still_works(tmp_path):
    """A legacy ``settings(key, default)`` callable keeps working."""
    key = "shop.votes.notify.finalize_grace_seconds"

    def settings(arg, default):
        return 33 if arg == key else default

    store = _store(tmp_path / "legacy-settings.db")
    try:
        notifier = ShopVoteNotifier(
            store=store, bot=FakeBot(), db=MetaDb([]), now_fn=_now,
            settings=settings, timezone_resolver=lambda _chat: "UTC")
        assert notifier._setting(key, 120) == 33
        assert notifier._setting(key, 120, chat_id=CHAT) == 33
    finally:
        store.close()


@pytest.mark.parametrize("mapping", [
    {"severity": "light", "minimum": "none", "enabled": False},
    {"severity": "light", "minimum": "none", "pin_important": "yes"},
])
def test_light_poll_stays_silent_when_policy_is_disabled(tmp_path, mapping):
    """§2.6: light is silent by contract even if the policy is invalid/off."""
    store = _store(tmp_path / "light-disabled.db")
    try:
        policy = NotificationPolicy.from_mapping(
            mapping, settings=lambda _key, default: default)
        assert policy is not None
        assert policy.severity == "light"
        assert policy.enabled is False
        notifier = ShopVoteNotifier(store=store, bot=FakeBot(),
                                    db=MetaDb([]), now_fn=_now, settings={},
                                    timezone_resolver=lambda _chat: "UTC")
        assert notifier.poll_disable_notification(
            mapping, chat_id=CHAT, now=1000) is True
    finally:
        store.close()
