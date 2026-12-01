"""LP-11-A TOPIC-REGISTRY — миграция v51 + детерминированные агрегаты + API.

Проверяется наблюдаемый контракт (план §3 LP-11-A):

* аддитивная миграция v51 (`mca_topics`/`mca_topic_links`) идемпотентна на
  свежей БД и при повторном применении;
* точные счётчики/серии/first-last по синтетическим месяцам; общий эпизод
  разных тем в итогах считается один раз;
* burst/gap/return по фиксированным правилам кода;
* unknown-период → `None`/`unsupported`, а не 0; разрыв покрытия → `partial`;
* повторная агрегация/линковка идемпотентны;
* merge/split сохраняют стабильные ID и не плодят строки ссылок;
* RBAC (global admin), chat scope, read-only, R17 (без сырого текста).
"""
from __future__ import annotations

import asyncio
import datetime
import json
import time
import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import services.memory_backup as memory_backup_mod
from services import chat_statistics as chat_stats
from services import lore_runtime
from services import memory_topics as mt
from services.config_cache import ConfigCache
from services.database import DatabaseService
from services.permissions import Permissions
from web.api import deps as deps_mod
from web.api.memory_topics import memory_topics_router

CHAT = -100500
CHAT2 = -100501
ADMIN_ID = 111222
USER_ID = 999888
TEST_TOKEN = "123456:TEST_LP11A_TOKEN"
_NOW = 1_790_000_000


def _ts(year: int, month: int, day: int, hour: int = 12) -> int:
    return int(datetime.datetime(
        year, month, day, hour, tzinfo=datetime.timezone.utc).timestamp())


async def _new_db(path=":memory:") -> DatabaseService:
    db = DatabaseService(str(path))
    await db.initialize()
    return db


async def _noop_backup(db, *, target_version=None):
    return None


async def _message(db, chat_id: int, timestamp: int, user_id: int,
                   text: str = "сообщение") -> int:
    cursor = await db.db.execute(
        "INSERT INTO smart_messages (user_id, chat_id, text, timestamp, "
        "author_name) VALUES (?,?,?,?,?)",
        (int(user_id), int(chat_id), text, int(timestamp), f"u{user_id}"))
    await db.db.commit()
    return int(cursor.lastrowid)


async def _episode(db, chat_id: int, episode_id: str, message_ids,
                   participants, start_ts, end_ts, *, tg=False) -> None:
    keys = [f"{chat_id}:{'tg' if tg else 'db'}:{mid}" for mid in message_ids]
    await db.db.execute(
        "INSERT INTO mca_episodes (episode_id, chat_id, title, summary, "
        "participants_json, event_start_ts, event_end_ts, discovered_at, "
        "updated_at, claims_json, outcome, open_questions, message_keys_json, "
        "segment_key, extraction_version) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (episode_id, int(chat_id), "", "", json.dumps(list(participants)),
         int(start_ts), int(end_ts), int(start_ts), int(end_ts), "[]", "",
         "", json.dumps(keys), episode_id, "test"))
    await db.db.commit()


async def _coverage(db, chat_id: int, period: str, total: int,
                    verified: int | None = None) -> None:
    await db.db.execute(
        "INSERT INTO mca_archive_coverage (chat_id, period, msgs_total, "
        "verified_unique, episodes, last_explored_at, extractor_version, "
        "updated_at) VALUES (?,?,?,?,?,?,?,?) "
        "ON CONFLICT(chat_id, period) DO UPDATE SET "
        "msgs_total=excluded.msgs_total, "
        "verified_unique=excluded.verified_unique, "
        "episodes=excluded.episodes, updated_at=excluded.updated_at",
        (int(chat_id), period, int(total),
         int(total if verified is None else verified), 1, _NOW, "test",
         _NOW))
    await db.db.commit()


async def _seed_main(db) -> dict:
    """Синтетика: 4 месяца, 5 эпизодов, 2 темы с общим эпизодом."""
    m = {}
    m["m1"] = await _message(db, CHAT, _ts(2024, 1, 5), 1)
    m["m2"] = await _message(db, CHAT, _ts(2024, 1, 6), 2)
    m["m3"] = await _message(db, CHAT, _ts(2024, 1, 7), 1)
    m["m4"] = await _message(db, CHAT, _ts(2024, 3, 10), 1)
    m["m5"] = await _message(db, CHAT, _ts(2024, 6, 1), 1)
    m["m6"] = await _message(db, CHAT, _ts(2024, 6, 2), 3)
    m["m7"] = await _message(db, CHAT, _ts(2024, 6, 3), 1)
    m["m8"] = await _message(db, CHAT, _ts(2024, 11, 15), 2)
    m["m9"] = await _message(db, CHAT, _ts(2024, 11, 16), 1)
    await _episode(db, CHAT, "e1", [m["m1"], m["m2"]], ["1", "2"],
                   _ts(2024, 1, 5), _ts(2024, 1, 6))
    await _episode(db, CHAT, "e2", [m["m3"]], ["1"],
                   _ts(2024, 1, 7), _ts(2024, 1, 7))
    await _episode(db, CHAT, "e3", [m["m4"]], ["1"],
                   _ts(2024, 3, 10), _ts(2024, 3, 10))
    await _episode(db, CHAT, "e4", [m["m5"], m["m6"], m["m7"]], ["1", "3"],
                   _ts(2024, 6, 1), _ts(2024, 6, 3))
    await _episode(db, CHAT, "e5", [m["m8"], m["m9"]], ["1", "2"],
                   _ts(2024, 11, 15), _ts(2024, 11, 16))
    for period, total in (("2024-01", 3), ("2024-03", 1),
                          ("2024-06", 3), ("2024-11", 2)):
        await _coverage(db, CHAT, period, total)
    await mt.upsert_topic(db, CHAT, "alpha", name="Альфа")
    await mt.upsert_topic(db, CHAT, "beta", name="Бета")
    await mt.upsert_topic(db, CHAT, "empty", name="Пустая")
    for eid in ("e1", "e2", "e3", "e4"):
        assert await mt.link_episode(db, CHAT, "alpha", episode_id=eid)
    for eid in ("e1", "e5"):
        assert await mt.link_episode(db, CHAT, "beta", episode_id=eid)
    return m


# ═══ миграция ═══════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_migration_v51_additive_and_idempotent(tmp_path):
    path = tmp_path / "v51.db"
    db = await _new_db(path)
    head = max(step.version for step in DatabaseService.migration_steps())
    try:
        cursor = await db.db.execute("PRAGMA user_version")
        assert (await cursor.fetchone())[0] == head
        cursor = await db.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('mca_topics','mca_topic_links') ORDER BY name")
        assert [row["name"] for row in await cursor.fetchall()] == [
            "mca_topic_links", "mca_topics"]
        cursor = await db.db.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE "
            "'idx_mca_topic%' ORDER BY name")
        indexes = {row["name"] for row in await cursor.fetchall()}
        assert indexes == {
            "idx_mca_topics_chat_state",
            "idx_mca_topic_links_chat_topic",
            "idx_mca_topic_links_episode",
            "idx_mca_topic_links_story",
        }
        steps = {step.version: step.name
                 for step in DatabaseService.migration_steps()}
        assert steps[51] == mt.MEMORY_TOPICS_MIGRATION_STEP_NAME
        # Повторный запуск раннера — no-op, голова схемы и книга без дублей.
        # (Прямой повтор шага v51 понизил бы user_version на базе с более
        # поздними аддитивными шагами; идемпотентность шага проверяет
        # повторный initialize после перезапуска ниже.)
        await db._run_migrations()
        cursor = await db.db.execute("PRAGMA user_version")
        assert (await cursor.fetchone())[0] == head
        cursor = await db.db.execute(
            "SELECT COUNT(*) AS c FROM schema_migrations WHERE version=51")
        assert (await cursor.fetchone())["c"] == 1
    finally:
        await db.close()

    # Restart on the same file: re-running initialize is a no-op at the head
    # and does not duplicate the migration book or its tables.
    restarted = DatabaseService(str(path))
    await restarted.initialize()
    try:
        cursor = await restarted.db.execute("PRAGMA user_version")
        assert (await cursor.fetchone())[0] == head
        cursor = await restarted.db.execute(
            "SELECT COUNT(*) AS c FROM schema_migrations WHERE version=51")
        assert (await cursor.fetchone())["c"] == 1
        cursor = await restarted.db.execute(
            "SELECT COUNT(*) AS c FROM sqlite_master WHERE type='table' AND "
            "name IN ('mca_topics','mca_topic_links')")
        assert (await cursor.fetchone())["c"] == 2
    finally:
        await restarted.close()


@pytest.mark.asyncio
async def test_v50_db_upgrades_to_v51_without_touching_existing_data(
        tmp_path, monkeypatch):
    """Прод-сценарий: схема 50 → текущая голова, история не меняется."""
    monkeypatch.setattr(memory_backup_mod, "migration_backup", _noop_backup)
    path = tmp_path / "v50_to_v51.db"
    original_steps = DatabaseService.migration_steps
    with monkeypatch.context() as pin:
        pin.setattr(
            DatabaseService, "migration_steps",
            staticmethod(lambda: [step for step in original_steps()
                                  if step.version <= 50]))
        old = DatabaseService(str(path))
        await old.initialize()
        try:
            cursor = await old.db.execute("PRAGMA user_version")
            assert (await cursor.fetchone())[0] == 50
            mid = await _message(old, CHAT, _ts(2024, 1, 5), 1,
                                 text="старая история")
            await _episode(old, CHAT, "old-e1", [mid], ["1"],
                           _ts(2024, 1, 5), _ts(2024, 1, 5))
            await _coverage(old, CHAT, "2024-01", 1)
            cursor = await old.db.execute(
                "SELECT name FROM sqlite_master WHERE name IN "
                "('mca_topics','mca_topic_links')")
            assert await cursor.fetchall() == []
        finally:
            await old.close()

    upgraded = DatabaseService(str(path))
    await upgraded.initialize()
    head = max(step.version for step in DatabaseService.migration_steps())
    try:
        cursor = await upgraded.db.execute("PRAGMA user_version")
        assert (await cursor.fetchone())[0] == head
        cursor = await upgraded.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('mca_topics','mca_topic_links') ORDER BY name")
        assert [row["name"] for row in await cursor.fetchall()] == [
            "mca_topic_links", "mca_topics"]
        cursor = await upgraded.db.execute(
            "SELECT text FROM smart_messages WHERE chat_id=?", (CHAT,))
        assert (await cursor.fetchone())["text"] == "старая история"
        cursor = await upgraded.db.execute(
            "SELECT COUNT(*) AS c FROM mca_episodes WHERE chat_id=?", (CHAT,))
        assert (await cursor.fetchone())["c"] == 1
        cursor = await upgraded.db.execute(
            "SELECT COUNT(*) AS c FROM schema_migrations WHERE version=51")
        assert (await cursor.fetchone())["c"] == 1
        # Новая тема сразу работает на поднятой схеме.
        await mt.upsert_topic(upgraded, CHAT, "after-upgrade", name="После")
        assert await mt.link_episode(
            upgraded, CHAT, "after-upgrade", episode_id="old-e1")
        card = await mt.aggregate_topic(upgraded, CHAT, "after-upgrade")
        assert card["counts"]["messages"] == 1
    finally:
        await upgraded.close()

    reopened = DatabaseService(str(path))
    await reopened.initialize()
    try:
        cursor = await reopened.db.execute("PRAGMA user_version")
        assert (await cursor.fetchone())[0] == head
        cursor = await reopened.db.execute(
            "SELECT COUNT(*) AS c FROM schema_migrations WHERE version=51")
        assert (await cursor.fetchone())["c"] == 1
    finally:
        await reopened.close()


# ═══ счётчики/серии/итоги ═══════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_exact_counts_series_first_last_and_no_double_counting():
    db = await _new_db()
    try:
        await _seed_main(db)
        payload = await mt.list_topics(db, CHAT, now=_NOW)
        topics = {topic["topic_key"]: topic for topic in payload["topics"]}

        alpha = topics["alpha"]
        assert alpha["counts"] == {
            "episodes": 4, "messages": 7, "participants": 3,
            "active_days": 7, "active_weeks": 4, "active_months": 3,
        }
        assert alpha["first_ts"] == _ts(2024, 1, 5)
        assert alpha["last_ts"] == _ts(2024, 6, 3)
        assert alpha["series"] == [
            {"period": "2024-01", "episodes": 2, "messages": 3},
            {"period": "2024-03", "episodes": 1, "messages": 1},
            {"period": "2024-06", "episodes": 1, "messages": 3},
        ]
        assert alpha["coverage"]["status"] == "complete"

        beta = topics["beta"]
        assert beta["counts"]["episodes"] == 2
        assert beta["counts"]["messages"] == 4
        assert beta["counts"]["participants"] == 2
        assert beta["series"] == [
            {"period": "2024-01", "episodes": 1, "messages": 2},
            {"period": "2024-11", "episodes": 1, "messages": 2},
        ]

        empty = topics["empty"]
        assert empty["counts"]["episodes"] == 0
        assert empty["counts"]["messages"] == 0
        assert empty["coverage"]["status"] == "unknown"

        # e1 общий для alpha/beta: 4+2=6 «по темам», но в итогах — 5.
        assert payload["totals"] == {
            "topics": 3, "episodes": 5, "messages": 9, "participants": 3,
        }
        assert payload["period_status"] == "not_applicable"

        metrics = mt.flatten_metric_results(payload)
        assert {metric.unit for metric in metrics} == {
            "topics", "episodes", "messages"}
        assert all(isinstance(metric, chat_stats.MetricResult)
                   for metric in metrics)
        # NumericClaim-мэппинг работает на тех же MetricResult.
        alpha_episodes = alpha["metrics"]["episodes"]
        claim = chat_stats.claim_for_result(alpha_episodes)
        assert claim is not None and claim.value == 4
        assert claim.unit == "episodes"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_burst_gap_and_return_markers():
    db = await _new_db()
    try:
        counts = {"2024-01": 1, "2024-02": 1, "2024-03": 1,
                  "2024-04": 1, "2024-05": 1, "2024-08": 100}
        for index, (period, count) in enumerate(counts.items()):
            year, month = (int(part) for part in period.split("-"))
            message_ids = []
            for offset in range(count):
                message_ids.append(await _message(
                    db, CHAT, _ts(year, month, 1, 1) + offset, 1))
            await _episode(db, CHAT, f"b{index}", message_ids, ["1"],
                           _ts(year, month, 1), _ts(year, month, 2))
            await _coverage(db, CHAT, period, count)
        await mt.upsert_topic(db, CHAT, "burst", name="Всплеск")
        for index in range(len(counts)):
            assert await mt.link_episode(
                db, CHAT, "burst", episode_id=f"b{index}")
        payload = await mt.aggregate_topic(db, CHAT, "burst")
        assert payload["burst"]["measured"] is True
        assert payload["burst"]["method"] == mt.BURST_METHOD
        assert [item["period"] for item in payload["burst"]["months"]] == [
            "2024-08"]
        assert payload["burst"]["months"][0]["messages"] == 100
        assert payload["gaps"] == [{
            "from_period": "2024-05", "to_period": "2024-08",
            "missing_months": 2, "gap_days": 92}]
        assert payload["returns"] == [{
            "period": "2024-08", "after_gap_months": 3,
            "gap_days": 92}]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_unknown_period_is_null_and_coverage_gap_is_partial():
    db = await _new_db()
    try:
        await _seed_main(db)
        unknown = await mt.list_topics(db, CHAT, period="2019-01", now=_NOW)
        assert unknown["period_status"] == "unknown"
        assert unknown["topics"] == []
        assert unknown["totals"] == {
            "topics": None, "episodes": None, "messages": None,
            "participants": None,
        }
        for unit in ("topics", "episodes", "messages"):
            metric = unknown["metrics"][unit]
            assert metric.status == chat_stats.STATUS_UNSUPPORTED
            assert metric.value is None
            assert metric.coverage == "unknown"

        detail_unknown = await mt.aggregate_topic(
            db, CHAT, "alpha", period="2019-01")
        assert detail_unknown["period_status"] == "unknown"
        assert detail_unknown["counts"]["messages"] is None
        assert detail_unknown["counts"]["episodes"] is None
        assert detail_unknown["metrics"]["messages"].value is None

        covered = await mt.list_topics(db, CHAT, period="2024-01", now=_NOW)
        assert covered["period_status"] == "covered"
        assert covered["coverage"]["status"] == "complete"
        assert covered["totals"] == {
            "topics": 2, "episodes": 2, "messages": 3, "participants": 2,
        }
        alpha = next(topic for topic in covered["topics"]
                     if topic["topic_key"] == "alpha")
        assert alpha["counts"]["episodes"] == 2
        assert alpha["counts"]["messages"] == 3
        assert alpha["window"]["first_ts"] == _ts(2024, 1, 5)
        assert alpha["window"]["last_ts"] == _ts(2024, 1, 7)

        # Сырые сообщения есть, строки покрытия нет → partial, не unknown.
        mid = await _message(db, CHAT2, _ts(2025, 2, 3), 1)
        await _episode(db, CHAT2, "p1", [mid], ["1"],
                       _ts(2025, 2, 3), _ts(2025, 2, 3))
        await mt.upsert_topic(db, CHAT2, "partial", name="Частичная")
        await mt.link_episode(db, CHAT2, "partial", episode_id="p1")
        partial = await mt.aggregate_topic(
            db, CHAT2, "partial", period="2025-02")
        assert partial["coverage"]["status"] == "partial"
        assert partial["coverage"]["gaps"] == ["2025-02"]
        assert partial["counts"]["messages"] == 1
        assert partial["metrics"]["messages"].status == \
            chat_stats.STATUS_PARTIAL
        assert partial["metrics"]["messages"].value == 1
    finally:
        await db.close()


# ═══ идемпотентность ════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_reaggregation_and_linking_are_idempotent():
    db = await _new_db()
    try:
        await _seed_main(db)
        cursor = await db.db.execute(
            "SELECT COUNT(*) AS c, "
            "SUM(CASE WHEN link_key='ep:e1' THEN 1 ELSE 0 END) AS e1 "
            "FROM mca_topic_links WHERE chat_id=?", (CHAT,))
        row = await cursor.fetchone()
        before_links = int(row["c"])
        assert int(row["e1"]) == 2  # одна строка на тему, не дубль
        topic_before = await mt.aggregate_topic(db, CHAT, "alpha")
        revision_before = topic_before["revision"]
        await mt.link_episode(db, CHAT, "alpha", episode_id="e1")
        topic_after = await mt.aggregate_topic(db, CHAT, "alpha")
        assert topic_after["revision"] == revision_before
        cursor = await db.db.execute(
            "SELECT COUNT(*) AS c FROM mca_topic_links WHERE chat_id=?",
            (CHAT,))
        assert int((await cursor.fetchone())["c"]) == before_links

        first = await mt.reaggregate_topic(db, CHAT, "alpha", now=_NOW)
        assert first["updated"] is True
        second = await mt.reaggregate_topic(db, CHAT, "alpha", now=_NOW)
        assert second["updated"] is False
        cursor = await db.db.execute(
            "SELECT first_ts, last_ts FROM mca_topics "
            "WHERE chat_id=? AND topic_key='alpha'", (CHAT,))
        row = await cursor.fetchone()
        assert (row["first_ts"], row["last_ts"]) == (
            _ts(2024, 1, 5), _ts(2024, 6, 3))

        await mt.upsert_topic(db, CHAT, "alpha", name="Альфа")
        assert (await mt.aggregate_topic(db, CHAT, "alpha"))["revision"] == \
            revision_before
        payload_a = await mt.list_topics(db, CHAT, now=_NOW)
        payload_b = await mt.list_topics(db, CHAT, now=_NOW)
        assert payload_a == payload_b
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_merge_and_split_keep_stable_ids_without_duplicate_links():
    db = await _new_db()
    try:
        await _seed_main(db)
        alpha = await mt.aggregate_topic(db, CHAT, "alpha")
        beta = await mt.aggregate_topic(db, CHAT, "beta")
        merged = await mt.merge_topics(db, CHAT, "alpha", "beta", now=_NOW)
        assert merged["topic_id"] == beta["topic_id"]
        source = await mt.aggregate_topic(db, CHAT, alpha["topic_id"])
        # Карточка резолвится в каноническую тему; исходная строка жива.
        assert source["topic_id"] == beta["topic_id"]
        assert source["topic_key"] == "beta"
        assert source["resolved_from"] == [{
            "topic_id": alpha["topic_id"], "topic_key": "alpha",
            "state": "merged", "merged_into": "beta"}]
        cursor = await db.db.execute(
            "SELECT topic_id, topic_key, state, merged_into FROM mca_topics "
            "WHERE chat_id=? AND topic_key='alpha'", (CHAT,))
        source_row = await cursor.fetchone()
        assert source_row["topic_id"] == alpha["topic_id"]
        assert source_row["state"] == "merged"
        assert source_row["merged_into"] == "beta"
        assert source["counts"]["episodes"] == 5
        assert source["counts"]["messages"] == 9
        cursor = await db.db.execute(
            "SELECT topic_id, link_key, COUNT(*) AS c FROM "
            "mca_topic_links WHERE chat_id=? GROUP BY topic_id, link_key "
            "HAVING c > 1", (CHAT,))
        assert await cursor.fetchall() == []
        cursor = await db.db.execute(
            "SELECT COUNT(*) AS c FROM mca_topic_links WHERE topic_id=?",
            (alpha["topic_id"],))
        assert int((await cursor.fetchone())["c"]) == 0
        # Повтор merge — no-op по revision.
        again = await mt.merge_topics(db, CHAT, "alpha", "beta", now=_NOW)
        assert again["revision"] == merged["revision"]

        split = await mt.split_topic(
            db, CHAT, "beta", "gamma", episode_ids=["e5"], now=_NOW)
        assert split["moved"] == 1
        assert split["topic"]["topic_key"] == "gamma"
        assert split["topic"]["state"] == "active"
        beta_after = await mt.aggregate_topic(db, CHAT, "beta")
        gamma_after = await mt.aggregate_topic(db, CHAT, "gamma")
        assert beta_after["topic_id"] == beta["topic_id"]
        assert beta_after["counts"]["episodes"] == 4
        assert gamma_after["counts"]["episodes"] == 1
        assert gamma_after["counts"]["messages"] == 2
        cursor = await db.db.execute(
            "SELECT COUNT(*) AS c FROM mca_topic_links WHERE chat_id=? AND "
            "link_key='ep:e5'", (CHAT,))
        assert int((await cursor.fetchone())["c"]) == 1
        # Повтор split — ссылок уже нет, revision не растёт.
        repeat = await mt.split_topic(
            db, CHAT, "beta", "gamma", episode_ids=["e5"], now=_NOW)
        assert repeat["moved"] == 0
        assert repeat["topic"]["revision"] == split["topic"]["revision"]
    finally:
        await db.close()


# ═══ API: RBAC/chat scope/read-only/R17 ═════════════════════════════════════

def make_init_data(token: str, user_id: int) -> str:
    import hashlib
    import hmac
    import urllib.parse
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHkFg",
        "user": json.dumps({"id": user_id, "first_name": "A",
                            "username": "a"}, separators=(",", ":")),
    }
    data_check = "\n".join("%s=%s" % (key, value)
                           for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + "&hash=" + calc


def _fake_cache(*, admin: bool) -> ConfigCache:
    cache = ConfigCache.__new__(ConfigCache)
    cache._settings = {}
    if admin:
        cache._roles = {
            "admin": {"permissions": {"wildcard": True},
                      "is_custom": False, "role_type": "global_admin"},
        }
        cache._permissions = {
            "admin": Permissions.from_dict({"wildcard": True})}
        cache._admins = {ADMIN_ID: "admin"}
    else:
        cache._roles = {
            "user": {"permissions": {"sections": ["memory"]},
                     "is_custom": False, "role_type": "user"},
        }
        cache._permissions = {
            "user": Permissions.from_dict({"sections": ["memory"]})}
        cache._admins = {}
    cache._pg_available = True
    cache._initialized = True
    cache._pg = None
    return cache


def _client(*, admin: bool = True) -> TestClient:
    app = FastAPI()
    app.state.cache = _fake_cache(admin=admin)
    app.include_router(memory_topics_router, prefix="/api")
    return TestClient(app)


def _hdr(user=ADMIN_ID, chat_id=CHAT) -> dict:
    return {
        "X-Telegram-Init-Data": make_init_data(TEST_TOKEN, user),
        "X-Chat-Id": str(chat_id),
    }


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@pytest.fixture
def api_db(tmp_path):
    db = _run(_new_db(tmp_path / "lp11a_api.db"))
    _run(_seed_main(db))
    yield db
    _run(db.close())


@pytest.fixture(autouse=True)
def _token(monkeypatch):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))


def test_api_rbac_chat_scope_and_read_only(api_db, monkeypatch, caplog):
    monkeypatch.setattr(lore_runtime, "get_lore_db", lambda: api_db)
    client = _client()

    assert client.get(
        f"/api/memory/topics?chat_id={CHAT}").status_code == 401

    user_client = _client(admin=False)
    assert user_client.get(
        f"/api/memory/topics?chat_id={CHAT}",
        headers=_hdr(USER_ID)).status_code == 403

    response = client.get(f"/api/memory/topics?chat_id={CHAT}",
                          headers=_hdr())
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "ok"
    assert body["totals"]["episodes"] == 5
    assert len(body["topics"]) == 3
    assert body["metrics"]["messages"]["unit"] == "messages"

    alpha = next(topic for topic in body["topics"]
                 if topic["topic_key"] == "alpha")
    # RBAC и на карточке: без initData/не-админ — отказ до чтения темы.
    assert client.get(
        f"/api/memory/topics/{alpha['topic_id']}?chat_id={CHAT}").status_code \
        == 401
    assert user_client.get(
        f"/api/memory/topics/{alpha['topic_id']}?chat_id={CHAT}",
        headers=_hdr(USER_ID)).status_code == 403
    detail = client.get(
        f"/api/memory/topics/{alpha['topic_id']}?chat_id={CHAT}",
        headers=_hdr())
    assert detail.status_code == 200
    card = detail.json()
    assert card["links_total"] == 4
    assert card["counts"]["messages"] == 7
    assert card["metrics"]["episodes"]["unit"] == "episodes"
    assert card["series"][0]["period"] == "2024-01"

    # Чужой чат: тема не резолвится, 404 без раскрытия существования.
    foreign = client.get(
        f"/api/memory/topics/{alpha['topic_id']}?chat_id={CHAT2}",
        headers=_hdr())
    assert foreign.status_code == 404

    # Невалидный месяц проходит regex, но отклоняется сервисом → 422.
    assert client.get(
        f"/api/memory/topics?chat_id={CHAT}&period=2024-13",
        headers=_hdr()).status_code == 422

    # Unknown-период: JSON null, не 0.
    unknown = client.get(
        f"/api/memory/topics?chat_id={CHAT}&period=2019-01",
        headers=_hdr()).json()
    assert unknown["totals"]["episodes"] is None
    assert unknown["metrics"]["messages"]["value"] is None
    assert unknown["topics"] == []

    # R17: сырой текст сообщений не отдаётся и не логируется.
    assert "сообщение" not in response.text
    assert "сообщение" not in detail.text
    assert "сообщение" not in caplog.text


def test_api_router_paths_and_registration():
    paths = {route.path for route in memory_topics_router.routes}
    assert paths == {"/memory/topics", "/memory/topics/{topic_id}"}
    from pathlib import Path
    app_py = Path(__file__).resolve().parents[1] / "web" / "app.py"
    text = app_py.read_text(encoding="utf-8")
    assert "include_router(memory_topics_router" in text
