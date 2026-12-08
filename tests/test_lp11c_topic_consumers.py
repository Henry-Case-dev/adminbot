"""LP-11-C TOPIC-CONSUMERS — `query_chat_memory.topics` + numeric-guard wiring.

Проверяется наблюдаемый контракт (план §3 LP-11-C):

* аддитивный объект `topics` на СУЩЕСТВУЮЩЕМ инструменте: canon не меняется,
  обязательные аргументы прежние, субъективных 0–5/rank-полей нет;
* тот же измеренный код, что read API LP-11-A: payload инструмента равен
  `memory_topics.list_topics`/`aggregate_topic` для той же фикстуры (после
  нормализации `generated_at`) — второго расчёта нет;
* `MetricResult` каждого ответа уходит в `ctx.metric_results`, поэтому
  существующий numeric-гард принимает измеренное число сообщений и ловит
  выдуманное;
* неизвестный период / отсутствующая тема / неверный период / два режима
  сразу — честный `unsupported` с `value=null`, а не выдуманный ноль;
* read-only: ни одна строка реестра тем/связей не меняется;
* прежний `stats`-режим и обычный поиск не затронуты.
"""
from __future__ import annotations

import datetime
import json

import pytest

from services import chat_statistics as cs
from services import memory_topics as mt
from services import negative_constraints as nc
from services.database import DatabaseService
from services.direct_chat_service import DirectChatService
from services.tool_router import ToolContext, ToolDeps, ToolRouter
from services.tool_schemas import (
    TOOL_CALLING_TOOLS,
    TOOL_QUERY_CHAT_MEMORY,
)

from unittest.mock import MagicMock

CHAT = -100500
CHAT2 = -100501


def _ts(y, mo, d, h=12):
    return int(datetime.datetime(
        y, mo, d, h, tzinfo=datetime.timezone.utc).timestamp())


async def _new_db(path=":memory:") -> DatabaseService:
    db = DatabaseService(str(path))
    await db.initialize()
    return db


async def _message(db, chat_id, timestamp, user_id):
    cursor = await db.db.execute(
        "INSERT INTO smart_messages (user_id, chat_id, text, timestamp, "
        "author_name) VALUES (?,?,?,?,?)",
        (int(user_id), int(chat_id), "x", int(timestamp), f"u{user_id}"))
    await db.db.commit()
    return int(cursor.lastrowid)


async def _episode(db, chat_id, episode_id, message_ids, participants, a, b):
    keys = [f"{chat_id}:db:{mid}" for mid in message_ids]
    await db.db.execute(
        "INSERT INTO mca_episodes (episode_id, chat_id, title, summary, "
        "participants_json, event_start_ts, event_end_ts, discovered_at, "
        "updated_at, claims_json, outcome, open_questions, message_keys_json, "
        "segment_key, extraction_version) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (episode_id, int(chat_id), "", "", json.dumps(list(participants)),
         int(a), int(b), int(a), int(b), "[]", "", "", json.dumps(keys),
         episode_id, "test"))
    await db.db.commit()


async def _coverage(db, chat_id, period, total):
    await db.db.execute(
        "INSERT INTO mca_archive_coverage (chat_id, period, msgs_total, "
        "verified_unique, episodes, last_explored_at, extractor_version, "
        "updated_at) VALUES (?,?,?,?,?,?,?,?) "
        "ON CONFLICT(chat_id, period) DO UPDATE SET "
        "msgs_total=excluded.msgs_total, "
        "verified_unique=excluded.verified_unique, episodes=excluded.episodes",
        (int(chat_id), period, int(total), int(total), 1, 1790000000,
         "test", 1790000000))
    await db.db.commit()


async def _seed(db):
    """Синтетика LP-11-A: 5 эпизодов, 2 темы с общим эпизодом."""
    m = {}
    m[1] = await _message(db, CHAT, _ts(2024, 1, 5), 1)
    m[2] = await _message(db, CHAT, _ts(2024, 1, 6), 2)
    m[3] = await _message(db, CHAT, _ts(2024, 1, 7), 1)
    m[4] = await _message(db, CHAT, _ts(2024, 3, 10), 1)
    m[5] = await _message(db, CHAT, _ts(2024, 6, 1), 1)
    m[6] = await _message(db, CHAT, _ts(2024, 6, 2), 3)
    m[7] = await _message(db, CHAT, _ts(2024, 6, 3), 1)
    m[8] = await _message(db, CHAT, _ts(2024, 11, 15), 2)
    m[9] = await _message(db, CHAT, _ts(2024, 11, 16), 1)
    await _episode(db, CHAT, "e1", [m[1], m[2]], ["1", "2"],
                   _ts(2024, 1, 5), _ts(2024, 1, 6))
    await _episode(db, CHAT, "e2", [m[3]], ["1"], _ts(2024, 1, 7),
                   _ts(2024, 1, 7))
    await _episode(db, CHAT, "e3", [m[4]], ["1"], _ts(2024, 3, 10),
                   _ts(2024, 3, 10))
    await _episode(db, CHAT, "e4", [m[5], m[6], m[7]], ["1", "3"],
                   _ts(2024, 6, 1), _ts(2024, 6, 3))
    await _episode(db, CHAT, "e5", [m[8], m[9]], ["1", "2"],
                   _ts(2024, 11, 15), _ts(2024, 11, 16))
    for period, total in (("2024-01", 3), ("2024-03", 1),
                          ("2024-06", 3), ("2024-11", 2)):
        await _coverage(db, CHAT, period, total)
    await mt.upsert_topic(db, CHAT, "alpha", name="Альфа")
    await mt.upsert_topic(db, CHAT, "beta", name="Бета")
    for eid in ("e1", "e2", "e3", "e4"):
        await mt.link_episode(db, CHAT, "alpha", episode_id=eid)
    for eid in ("e1", "e5"):
        await mt.link_episode(db, CHAT, "beta", episode_id=eid)


def _router(db):
    return ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(), db=db))


async def _topics(db, ctx, arg):
    return json.loads(await _router(db).dispatch(
        "query_chat_memory", {"query": "темы", "topics": arg}, ctx))


def _strip(payload):
    out = dict(payload)
    out.pop("generated_at", None)
    return out


# ═══ схема ══════════════════════════════════════════════════════════════════

def test_topics_object_is_additive_and_canon_unchanged():
    params = TOOL_QUERY_CHAT_MEMORY["function"]["parameters"]
    props = params["properties"]
    assert params["required"] == ["query"]
    assert params["additionalProperties"] is False
    assert "stats" in props                       # аддитивность, не замена
    topics = props["topics"]
    assert topics["type"] == "object"
    assert topics["additionalProperties"] is False
    assert topics["properties"]["mode"]["enum"] == ["catalog", "topic"]
    assert topics["properties"]["limit"]["minimum"] == 1
    # Canon не меняется объектом topics, но глобальный канон теперь 20
    # (+search_social_sources, +get_current_state из CURRENT-STATE-AWARENESS-01).
    assert len(TOOL_CALLING_TOOLS) == 20


def test_no_subjective_rating_or_rank_fields_in_contract():
    params = TOOL_QUERY_CHAT_MEMORY["function"]["parameters"]
    blob = json.dumps(params["properties"], ensure_ascii=False).lower()
    for forbidden in ('"rating"', '"rank"', '"score"', '"friendl'):
        assert forbidden not in blob
    topics_props = (params["properties"]["topics"]["properties"])
    assert set(topics_props) == {"mode", "period", "topic", "limit", "offset"}
    assert topics_props["mode"]["enum"] == ["catalog", "topic"]


# ═══ один измеренный код (tool == read API) ════════════════════════════════

@pytest.mark.asyncio
async def test_catalog_payload_equals_read_api(tmp_path):
    db = await _new_db(tmp_path / "lp11c_catalog.db")
    try:
        await _seed(db)
        ctx = ToolContext(CHAT, "темы")
        tool = await _topics(db, ctx, {"mode": "catalog"})
        api = mt.jsonable(await mt.list_topics(db, CHAT, limit=10))
        assert _strip(tool) == _strip(api)
        assert tool["totals"] == {"topics": 2, "episodes": 5, "messages": 9,
                                  "participants": 3}
        assert tool["totals_scope"] == "page"
        assert [t["topic_key"] for t in tool["topics"]] == ["alpha", "beta"]
        assert tool["metrics"]["messages"]["unit"] == "messages"
        assert tool["metrics"]["messages"]["value"] == 9
        assert tool["metrics"]["topics"]["unit"] == "topics"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_topic_card_payload_equals_read_api_with_backlinks(tmp_path):
    db = await _new_db(tmp_path / "lp11c_card.db")
    try:
        await _seed(db)
        ctx = ToolContext(CHAT, "темы")
        tool = await _topics(db, ctx, {"mode": "topic", "topic": "alpha"})
        api = mt.jsonable(await mt.aggregate_topic(
            db, CHAT, "alpha", include_links=True))
        assert _strip(tool) == _strip(api)
        assert tool["links_total"] == 4
        assert tool["episode_ids"] == ["e1", "e2", "e3", "e4"]
        assert tool["message_refs_total"] == 7
        assert tool["counts"]["messages"] == 7
        assert tool["coverage"]["status"] == "complete"
        # Редирект merge резолвится на чтении (стабильные ID).
        assert tool["resolved_from"] == []
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_tool_payload_has_no_raw_message_text(tmp_path):
    db = await _new_db(tmp_path / "lp11c_r17.db")
    try:
        await _seed(db)
        ctx = ToolContext(CHAT, "темы")
        out = await _router(db).dispatch(
            "query_chat_memory",
            {"query": "темы", "topics": {"mode": "topic", "topic": "alpha"}},
            ctx)
        assert "x" != out  # sanity: payload — JSON, не сырой текст
        assert '"x"' not in out
        assert "x\n" not in out
    finally:
        await db.close()


# ═══ numeric-guard: числа приходят как притязания ═══════════════════════════

@pytest.mark.asyncio
async def test_metric_results_feed_existing_numeric_guard(tmp_path):
    db = await _new_db(tmp_path / "lp11c_guard.db")
    try:
        await _seed(db)
        ctx = ToolContext(CHAT, "темы")
        payload = await _topics(db, ctx, {"mode": "catalog"})
        assert ctx.metric_results, "MetricResult не зарегистрирован"
        units = {result.unit for result in ctx.metric_results}
        assert units <= {"topics", "episodes", "messages"}
        assert all(
            isinstance(result, cs.MetricResult)
            for result in ctx.metric_results)
        claims = []
        for result in ctx.metric_results:
            claims.extend(cs.claims_for_result(result))
        assert any(c.unit == "messages" and c.value == 9 for c in claims)
        svc = DirectChatService.__new__(DirectChatService)
        contract = svc._numeric_contract_from_ctx(ctx)
        assert nc.check_numeric_claims("обсуждали 9 сообщений", contract) is None
        assert nc.check_numeric_claims(
            "обсуждали 12 сообщений", contract) == nc.NUMERIC_CLAIM_MISMATCH
        # Значения из payload — те же, что в claim (нет второго источника).
        assert payload["totals"]["messages"] == 9
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_unknown_period_is_unsupported_and_creates_no_claim(tmp_path):
    db = await _new_db(tmp_path / "lp11c_unknown.db")
    try:
        await _seed(db)
        ctx = ToolContext(CHAT, "темы")
        payload = await _topics(db, ctx, {"mode": "catalog",
                                          "period": "2019-01"})
        assert payload["period_status"] == "unknown"
        assert payload["totals"]["topics"] is None
        assert payload["topics"] == []
        assert payload["metrics"]["messages"]["status"] == "unsupported"
        assert payload["metrics"]["messages"]["value"] is None
        assert all(result.value is None for result in ctx.metric_results)
        assert all(result.status == cs.STATUS_UNSUPPORTED
                   for result in ctx.metric_results)
        svc = DirectChatService.__new__(DirectChatService)
        contract = svc._numeric_contract_from_ctx(ctx)
        assert contract is None or not contract.claims
    finally:
        await db.close()


# ═══ честные отказы/границы ═════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_honest_unsupported_paths(tmp_path):
    db = await _new_db(tmp_path / "lp11c_errors.db")
    try:
        await _seed(db)
        ctx = ToolContext(CHAT, "q")
        bad_period = await _topics(db, ctx, {"mode": "catalog",
                                             "period": "2024-13"})
        assert bad_period["status"] == "unsupported"
        assert bad_period["value"] is None
        assert bad_period["reason"] == "invalid_period"
        assert bad_period["unit"] == "topics"
        assert ctx.metric_results == []

        missing = await _topics(db, ctx, {"mode": "topic", "topic": "nope"})
        assert missing["status"] == "unsupported"
        assert missing["reason"] == "topic_not_found"

        foreign = await _topics(db, ctx, {"mode": "topic", "topic": "alpha"})
        assert foreign["topic_key"] == "alpha"   # свой чат — резолвится
        other = ToolContext(CHAT2, "q")
        foreign_chat = await _topics(db, other, {"mode": "topic",
                                                 "topic": "alpha"})
        assert foreign_chat["status"] == "unsupported"
        assert foreign_chat["reason"] == "topic_not_found"

        bad_mode = await _topics(db, ctx, {"mode": "rank"})
        assert bad_mode["reason"] == "invalid_mode"

        both = json.loads(await _router(db).dispatch(
            "query_chat_memory",
            {"query": "q", "topics": {},
             "stats": {"metric": "messages"}}, ctx))
        assert both["status"] == "unsupported"
        assert both["reason"] == "ambiguous_arguments"

        not_object = json.loads(await _router(db).dispatch(
            "query_chat_memory",
            {"query": "q", "topics": "alpha"}, ctx))
        assert not_object["reason"] == "invalid_arguments"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_limit_is_a_page_bound_not_hidden_data(tmp_path):
    db = await _new_db(tmp_path / "lp11c_page.db")
    try:
        await _seed(db)
        first = await _topics(db, ToolContext(CHAT, "q"),
                              {"mode": "catalog", "limit": 1})
        assert len(first["topics"]) == 1
        assert first["has_more"] is True
        assert first["total_registered"] == 2
        second = await _topics(db, ToolContext(CHAT, "q"),
                               {"mode": "catalog", "limit": 1, "offset": 1})
        assert len(second["topics"]) == 1
        assert second["topics"][0]["topic_key"] != first["topics"][0]["topic_key"]
        assert second["has_more"] is False
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_ranked_catalog_researches_full_registry_not_a_page(tmp_path):
    """P06: ranking must measure the FULL registry, then take the final page.

    25 topics have message counts 1..25. The true top-10 by count is t25..t16;
    a recency/arbitrary page of 20 (or 100) would not be the same set. The
    payload's totals describe the full measured set, not just the page.
    """
    db = await _new_db(tmp_path / "lp11c_rank.db")
    try:
        base = _ts(2024, 1, 1)
        for i in range(1, 26):
            ids = []
            for j in range(i):
                ids.append(await _message(
                    db, CHAT, base + i * 1000 + j, i))
            await _episode(db, CHAT, f"er{i}", ids, [str(i)],
                           base + i * 1000, base + i * 1000 + i)
            await mt.upsert_topic(db, CHAT, f"t{i}", name=f"Тема {i}")
            await mt.link_episode(db, CHAT, f"t{i}", episode_id=f"er{i}")

        payload = await mt.list_topics(db, CHAT, order="messages", limit=10)
        assert payload["order"] == "messages"
        assert payload["ranked_total"] == 25
        assert payload["has_more"] is True
        assert payload["totals_scope"] == "ranked_full_set"
        keys = [t["topic_key"] for t in payload["topics"]]
        assert keys == [f"t{i}" for i in range(25, 15, -1)]
        assert [t["counts"]["messages"] for t in payload["topics"]] \
            == list(range(25, 15, -1))
        # Exact aggregates over the whole candidate set, not the returned page.
        assert payload["totals"]["topics"] == 25
        assert payload["totals"]["messages"] == sum(range(1, 26))

        # The SAME existing tool exposes the same full-set ranking; no schema
        # field and no raised page limit are needed.
        ctx = ToolContext(CHAT, "какие темы обсуждали чаще всего")
        tool = await _topics(
            db, ctx, {"mode": "catalog", "order": "messages", "limit": 10})
        assert [t["topic_key"] for t in tool["topics"]] == keys
        assert tool["topics"][0]["counts"]["messages"] == 25
        assert tool["topics"][-1]["counts"]["messages"] == 16
        # The numeric guard has the exact topic claims.
        assert any(r.unit == "messages" for r in ctx.metric_results)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_topics_mode_is_read_only(tmp_path):
    db = await _new_db(tmp_path / "lp11c_ro.db")
    try:
        await _seed(db)
        cursor = await db.db.execute(
            "SELECT topic_id, revision, updated_at FROM mca_topics "
            "ORDER BY topic_id")
        before_topics = [dict(row) for row in await cursor.fetchall()]
        cursor = await db.db.execute(
            "SELECT link_id, topic_id, link_key FROM mca_topic_links "
            "ORDER BY link_id")
        before_links = [dict(row) for row in await cursor.fetchall()]
        await _topics(db, ToolContext(CHAT, "q"), {"mode": "catalog"})
        await _topics(db, ToolContext(CHAT, "q"),
                      {"mode": "topic", "topic": "alpha"})
        cursor = await db.db.execute(
            "SELECT topic_id, revision, updated_at FROM mca_topics "
            "ORDER BY topic_id")
        assert [dict(row) for row in await cursor.fetchall()] == before_topics
        cursor = await db.db.execute(
            "SELECT link_id, topic_id, link_key FROM mca_topic_links "
            "ORDER BY link_id")
        assert [dict(row) for row in await cursor.fetchall()] == before_links
    finally:
        await db.close()


# ═══ прежние режимы не затронуты ═══════════════════════════════════════════

@pytest.mark.asyncio
async def test_stats_mode_still_wins_without_topics(tmp_path):
    db = await _new_db(tmp_path / "lp11c_stats.db")
    try:
        await _seed(db)
        ctx = ToolContext(CHAT, "x")
        out = json.loads(await _router(db).dispatch(
            "query_chat_memory",
            {"query": "x", "stats": {"metric": "messages",
                                     "match_mode": "token",
                                     "phrase": "x"}}, ctx))
        assert out["status"] == "ok"
        assert out["unit"] == "messages"
        assert out["metric_id"].startswith("cs:")
    finally:
        await db.close()


def test_ui_consumes_the_read_api_not_a_second_engine():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "web"
    app_js = (web / "app.js").read_text(encoding="utf-8")
    index = (web / "index.html").read_text(encoding="utf-8")
    assert "'/api/memory/topics?chat_id='" in app_js
    assert "/api/memory/topics/' + encodeURIComponent(topicId)" in app_js
    assert "data-memory-topics" in index
    assert "Темы и память" in index
    # Второго расчётa в UI нет: экран читает ответ API.
    assert "memory_topics" not in app_js


# ═══ tool payload == фактический HTTP-ответ read API ════════════════════════

TEST_TOKEN = "123456:TEST_LP11C_TOKEN"
ADMIN_ID = 111222


def _make_init_data(user_id: int) -> str:
    import hashlib
    import hmac
    import time
    import urllib.parse
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHkFg",
        "user": json.dumps({"id": user_id, "first_name": "A",
                            "username": "a"}, separators=(",", ":")),
    }
    data_check = "\n".join("%s=%s" % (key, value)
                           for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TEST_TOKEN.encode(),
                      hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(),
                    hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + "&hash=" + calc


@pytest.mark.asyncio
async def test_http_api_payload_equals_tool_payload(tmp_path, monkeypatch):
    """Сквозная проверка «одна реализация»: JSON read API (LP-11-A) и JSON
    инструмента совпадают на одной фикстуре (кроме `generated_at`)."""
    import types
    import time as _time

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import services.lore_runtime as lore_runtime
    from services.config_cache import ConfigCache
    from services.permissions import Permissions
    from web.api import deps as deps_mod
    from web.api.memory_topics import memory_topics_router

    db = await _new_db(tmp_path / "lp11c_http.db")
    try:
        await _seed(db)
        monkeypatch.setattr(deps_mod, "settings",
                            types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
        monkeypatch.setattr(lore_runtime, "get_lore_db", lambda: db)

        cache = ConfigCache.__new__(ConfigCache)
        cache._settings = {}
        cache._roles = {"admin": {"permissions": {"wildcard": True},
                                  "is_custom": False,
                                  "role_type": "global_admin"}}
        cache._permissions = {
            "admin": Permissions.from_dict({"wildcard": True})}
        cache._admins = {ADMIN_ID: "admin"}
        cache._pg_available = True
        cache._initialized = True
        cache._pg = None
        app = FastAPI()
        app.state.cache = cache
        app.include_router(memory_topics_router, prefix="/api")
        client = TestClient(app)
        headers = {
            "X-Telegram-Init-Data": _make_init_data(ADMIN_ID),
            "X-Chat-Id": str(CHAT),
        }
        api_catalog = client.get(
            f"/api/memory/topics?chat_id={CHAT}&limit=10",
            headers=headers).json()
        tool_catalog = await _topics(db, ToolContext(CHAT, "q"),
                                     {"mode": "catalog"})
        assert _strip(api_catalog) == _strip(tool_catalog)

        alpha_id = next(topic["topic_id"] for topic in api_catalog["topics"]
                        if topic["topic_key"] == "alpha")
        api_card = client.get(
            f"/api/memory/topics/{alpha_id}?chat_id={CHAT}",
            headers=headers).json()
        tool_card = await _topics(db, ToolContext(CHAT, "q"),
                                  {"mode": "topic", "topic": "alpha"})
        assert _strip(api_card) == _strip(tool_card)
    finally:
        await db.close()
