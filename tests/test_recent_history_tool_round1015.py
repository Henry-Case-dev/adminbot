"""Раунд 10.15 (F9, T-1623) — инструмент `get_recent_history`
(кратковременная память): сырая хронологическая стенограмма последних
сообщений чата («Имя: текст»), НЕ векторный RAG.

Покрытие spec §8: путь `depth` (ASC, без верхнего предела — P0-HA §3.1),
путь `query` (FTS +
фильтр окна + ASC), приоритет параметров, chat-скоуп, R16 (каскад имён),
R17 (без текста/URL в логах), сбой БД (структурная ошибка, fail-safe),
интеграция в F8 tool-сет. SQLite in-memory, без сети.
"""
import logging
import time
import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from services.database import DatabaseService
from services.summary_aliases import AliasResolver
from services.tool_router import (
    _HISTORY_DEFAULT_DEPTH,
    _HISTORY_QUERY_WINDOW_SECONDS,
    _HISTORY_SEARCH_LIMIT,
    ToolContext,
    ToolDeps,
    ToolRouter,
    parse_history_sample,
)
from services.tool_schemas import TOOL_CALLING_TOOLS, TOOL_GET_RECENT_HISTORY

CHAT_ID = -1001234567890
OTHER_CHAT = -1009999999999
_EMPTY_PHRASE = "За последние сообщения ничего не нашлось"


def _deps(memory=None, db=None, aliases=None) -> ToolDeps:
    return ToolDeps(search=MagicMock(), memory=memory or MagicMock(),
                    aliases=aliases, db=db)


def _ctx(query="что обсуждали 10 минут назад") -> ToolContext:
    return ToolContext(CHAT_ID, query)


def _stamp(ts) -> str:
    """Ожидаемый канонический ts-сегмент (UTC, «ДД.ММ.ГГГГ ЧЧ:ММ UTC») —
    10.20 (БЛОК 0, точка 8): строки get_recent_history несут ts;
    VMQ/MEM-TIME: шкала помечена UTC явно."""
    return datetime.datetime.fromtimestamp(
        int(ts), datetime.timezone.utc).strftime("%d.%m.%Y %H:%M UTC")


def _row(user_id=1, author_name="вася", text="сообщение", ts=None,
         media_type="text", chat_id=CHAT_ID) -> dict:
    return {"user_id": user_id, "author_name": author_name, "text": text,
            "timestamp": ts if ts is not None else int(time.time()),
            "media_type": media_type, "chat_id": chat_id}


def _page_body(out: str) -> list[str]:
    """Строки сообщений страницы @@HISTORY_SAMPLE: между @@END_HEADER и
    хвостовым сентинелом (TRUNC-PAGES)."""
    start = out.find("@@END_HEADER") + len("@@END_HEADER")
    end = out.rfind("@@HISTORY_SAMPLE_END")
    assert start >= len("@@END_HEADER") and end >= start
    chunk = out[start:end].strip("\n")
    return chunk.splitlines() if chunk else []


async def _make_db(rows) -> DatabaseService:
    """Реальная DatabaseService на SQLite in-memory (DDL не вводится —
    переиспользуем уже существующий read-API get_recent_messages)."""
    db = DatabaseService(":memory:")
    await db.initialize()
    for row in rows:
        await db.db.execute(
            "INSERT INTO smart_messages "
            "(user_id, chat_id, text, timestamp, media_type, author_name) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (row.get("user_id"), row.get("chat_id", CHAT_ID), row.get("text"),
             row.get("timestamp"), row.get("media_type", "text"),
             row.get("author_name", "")))
    await db.db.commit()
    return db


# ── 1. Путь depth (хронологический срез) ─────────────────────────────────


class TestDepthPath:
    @pytest.mark.asyncio
    async def test_real_db_chronological_transcript_and_scope(self):
        """Реальная БД: последние N — строго ASC, «Имя: текст»; строки
        другого chat_id не попадают (chat-скоуп)."""
        rows = [
            _row(user_id=1, chat_id=OTHER_CHAT, text="чужой чат", ts=50,
                 author_name="чужие"),
            _row(user_id=1, chat_id=CHAT_ID, text="первое", ts=100),
            _row(user_id=2, chat_id=CHAT_ID, text="второе", ts=200,
                 author_name="петя"),
            _row(user_id=1, chat_id=CHAT_ID, text="третье", ts=300),
        ]
        db = await _make_db(rows)
        try:
            out = await ToolRouter(_deps(db=db)).dispatch(
                "get_recent_history", {"depth": 10}, _ctx())
        finally:
            await db.db.close()
        # P0-HA волна 4 (блокер 2): строки выборки несут Telegram user_id.
        assert _page_body(out) == [
            f"[{_stamp(100)} | вася [1] | msg:2]: первое",
            f"[{_stamp(200)} | петя [2] | msg:3]: второе",
            f"[{_stamp(300)} | вася [1] | msg:4]: третье",
        ]
        assert "чужой чат" not in out

    @pytest.mark.asyncio
    async def test_depth_passthrough_no_cap(self):
        """P0-HA (§3.1): depth без потолка — 9999 проходит в выборку как есть
        (150 больше не общий предел, замены константы тоже нет)."""
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[_row(text="одно", ts=5)])
        out = await ToolRouter(_deps(db=db)).dispatch(
            "get_recent_history", {"depth": 9999}, _ctx())
        assert any(c.args == (CHAT_ID, 9999)
                   for c in db.get_recent_messages.await_args_list)
        fields = parse_history_sample(out)
        assert fields["requested"] == 9999
        assert fields["available"] == 1          # честно: доступна 1 строка
        assert any("одно" in line for line in _page_body(out))

    @pytest.mark.asyncio
    async def test_depth_zero_or_negative_clamped_to_one(self):
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[])
        router = ToolRouter(_deps(db=db))
        for raw in (0, -5):
            await router.dispatch("get_recent_history", {"depth": raw}, _ctx())
        assert db.get_recent_messages.await_count == 2
        for call in db.get_recent_messages.await_args_list:
            assert call.args == (CHAT_ID, 1)

    @pytest.mark.asyncio
    async def test_bad_depth_type_falls_back_to_default(self):
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[_row(text="х", ts=1)])
        out = await ToolRouter(_deps(db=db)).dispatch(
            "get_recent_history", {"depth": "много"}, _ctx())
        assert any(c.args == (CHAT_ID, _HISTORY_DEFAULT_DEPTH)
                   for c in db.get_recent_messages.await_args_list)
        assert parse_history_sample(out)["requested"] == _HISTORY_DEFAULT_DEPTH

    @pytest.mark.asyncio
    async def test_no_params_uses_default_depth(self):
        """Ни depth, ни query, ни свободного текста → _HISTORY_DEFAULT_DEPTH."""
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[_row(text="х", ts=1)])
        router = ToolRouter(_deps(db=db))
        out = await router.dispatch("get_recent_history", {}, _ctx(""))
        assert any(c.args == (CHAT_ID, _HISTORY_DEFAULT_DEPTH)
                   for c in db.get_recent_messages.await_args_list)
        assert parse_history_sample(out)["requested"] == _HISTORY_DEFAULT_DEPTH

    @pytest.mark.asyncio
    async def test_no_params_falls_back_to_ctx_query(self):
        """Follow-up R10.15-6 (spec §5): модель не передала query/depth, но
        есть свободный текст сообщения → используется как query."""
        now = int(time.time())
        memory = MagicMock()
        memory.search_long_term = AsyncMock(return_value=[
            _row(text="нашлось по ctx.query", ts=now - 30)])
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[])
        out = await ToolRouter(_deps(memory=memory, db=db)).dispatch(
            "get_recent_history", {}, _ctx("что обсуждали"))
        assert "нашлось по ctx.query" in out
        memory.search_long_term.assert_awaited_once()
        db.get_recent_messages.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_empty_depth_result_is_honest_phrase(self):
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[])
        out = await ToolRouter(_deps(db=db)).dispatch(
            "get_recent_history", {"depth": 50}, _ctx())
        assert out == _EMPTY_PHRASE
        assert not out.startswith("ОШИБКА")


# ── 2. Путь query (поиск по последним часам) ─────────────────────────────


class TestQueryPath:
    @pytest.mark.asyncio
    async def test_query_window_filter_and_asc_sort(self):
        now = int(time.time())
        memory = MagicMock()
        memory.search_long_term = AsyncMock(return_value=[
            _row(user_id=1, text="слишком старое", ts=now - 20 * 3600),
            _row(user_id=2, text="свежее позже", ts=now - 60, author_name="петя"),
            _row(user_id=1, text="свежее раньше", ts=now - 120),
        ])
        out = await ToolRouter(_deps(memory=memory)).dispatch(
            "get_recent_history", {"query": "ссылка"}, _ctx())
        assert "слишком старое" not in out
        assert out.splitlines() == [
            f"[{_stamp(now - 120)} | вася]: свежее раньше",
            f"[{_stamp(now - 60)} | петя]: свежее позже",
        ]
        args, kwargs = memory.search_long_term.await_args
        assert args[0] == CHAT_ID                    # chat-скоуп
        assert args[1] == ["ссылка"]
        assert kwargs.get("limit") == _HISTORY_SEARCH_LIMIT

    @pytest.mark.asyncio
    async def test_window_constant_is_last_hours(self):
        assert _HISTORY_QUERY_WINDOW_SECONDS == 12 * 3600

    @pytest.mark.asyncio
    async def test_query_empty_result_honest_phrase(self):
        memory = MagicMock()
        memory.search_long_term = AsyncMock(return_value=[])
        out = await ToolRouter(_deps(memory=memory)).dispatch(
            "get_recent_history", {"query": "несуществующее"}, _ctx())
        assert out == _EMPTY_PHRASE

    @pytest.mark.asyncio
    async def test_explicit_depth_priority_over_query(self):
        """P0-HA TRUNC-PAGES (архконтракт §1): приоритет «query всегда
        побеждает» заменён — явный depth открывает путь A; query без числа
        остаётся путём B (см. соседний тест)."""
        now = int(time.time())
        memory = MagicMock()
        memory.search_long_term = AsyncMock(return_value=[
            _row(text="нашлось по query", ts=now - 30)])
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[
            _row(text="строка хронологии", ts=now - 10)])
        out = await ToolRouter(_deps(memory=memory, db=db)).dispatch(
            "get_recent_history", {"depth": 2, "query": "тема"}, _ctx())
        memory.search_long_term.assert_not_awaited()
        assert parse_history_sample(out)["requested"] == 2
        assert any("строка хронологии" in line for line in _page_body(out))

    @pytest.mark.asyncio
    async def test_query_without_depth_still_fts(self):
        """Паритет: query без количественной границы — прежний путь B."""
        now = int(time.time())
        memory = MagicMock()
        memory.search_long_term = AsyncMock(return_value=[
            _row(text="нашлось по query", ts=now - 30)])
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[])
        out = await ToolRouter(_deps(memory=memory, db=db)).dispatch(
            "get_recent_history", {"query": "тема"}, _ctx())
        memory.search_long_term.assert_awaited_once()
        assert "нашлось по query" in out
        assert parse_history_sample(out) is None


# ── 3. R16: каскад имён ──────────────────────────────────────────────────


class TestNameCascade:
    @pytest.mark.asyncio
    async def test_alias_then_author_then_user_id(self):
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[
            _row(user_id=555, author_name="", text="без имени", ts=1),
            _row(user_id=777, author_name="Автор", text="с автором", ts=2),
            _row(user_id=42, author_name="", text="только id", ts=3),
        ])
        aliases = AliasResolver('{"555": "Леха"}')
        out = await ToolRouter(_deps(db=db, aliases=aliases)).dispatch(
            "get_recent_history", {"depth": 3}, _ctx())
        assert _page_body(out) == [
            f"[{_stamp(1)} | Леха [555]]: без имени",
            f"[{_stamp(2)} | Автор [777]]: с автором",
            f"[{_stamp(3)} | 42 [42]]: только id",
        ]

    @pytest.mark.asyncio
    async def test_media_marker_and_blank_text_skipped(self):
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[
            _row(text="", media_type="video", ts=1),
            _row(text="   ", media_type="text", ts=2),
            _row(text="обычное", media_type="text", ts=3),
        ])
        out = await ToolRouter(_deps(db=db)).dispatch(
            "get_recent_history", {"depth": 3}, _ctx())
        assert _page_body(out) == [
            f"[{_stamp(1)} | вася [1]]: [медиа: video]",
            f"[{_stamp(3)} | вася [1]]: обычное",
        ]


# ── 4. R17: приватность логов ────────────────────────────────────────────


class TestR17:
    @pytest.mark.asyncio
    async def test_logs_have_no_text_or_url(self, caplog):
        secret = "СЕКРЕТНЫЙ-ТЕКСТ https://secret.example.com/x"
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[
            _row(text=secret, ts=1)])
        with caplog.at_level(logging.INFO):
            out = await ToolRouter(_deps(db=db)).dispatch(
                "get_recent_history", {"depth": 5}, _ctx())
        body = _page_body(out)
        assert secret in body[0]                   # модели — да (tool_result)
        assert "СЕКРЕТНЫЙ-ТЕКСТ" not in caplog.text
        assert "secret.example.com" not in caplog.text

    @pytest.mark.asyncio
    async def test_failure_logs_only_class_and_structured_error(self, caplog):
        db = MagicMock()
        db.get_recent_messages = AsyncMock(side_effect=RuntimeError("БД упала"))
        with caplog.at_level(logging.WARNING):
            out = await ToolRouter(_deps(db=db)).dispatch(
                "get_recent_history", {"depth": 5}, _ctx())
        assert out == "ОШИБКА get_recent_history: RuntimeError"
        assert any("get_recent_history failed" in r.message
                   for r in caplog.records)
        assert "БД упала" not in caplog.text

    @pytest.mark.asyncio
    async def test_query_stage_failure_structured(self):
        memory = MagicMock()
        memory.search_long_term = AsyncMock(side_effect=RuntimeError("fts down"))
        out = await ToolRouter(_deps(memory=memory)).dispatch(
            "get_recent_history", {"query": "x"}, _ctx())
        assert out == "ОШИБКА get_recent_history: RuntimeError"

    @pytest.mark.asyncio
    async def test_missing_db_structured_error(self):
        out = await ToolRouter(_deps()).dispatch(
            "get_recent_history", {"depth": 5}, _ctx())
        assert out.startswith("ОШИБКА get_recent_history")
        assert "неизвестный инструмент" not in out


# ── 5. Обрезка результата УДАЛЕНА (P0-HA §4) ─────────────────────────────


class TestTruncate:
    @pytest.mark.asyncio
    async def test_long_history_not_truncated(self):
        """P0-HA §4 (H9): _truncate/_HISTORY_MAX_SYMBOLS на результате
        истории удалены — длинное сообщение идёт целиком, без «…».
        Полное постраничное покрытие: tests/test_history_pages.py."""
        import services.tool_router as tr_module
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[
            _row(text="x" * 9000, ts=1)])
        out = await ToolRouter(_deps(db=db)).dispatch(
            "get_recent_history", {"depth": 1}, _ctx())
        assert "x" * 9000 in out
        assert not out.rstrip().endswith("…")
        assert not hasattr(tr_module, "_HISTORY_MAX_SYMBOLS")


# ── 6. Интеграция в F8 tool-сет ──────────────────────────────────────────


class TestToolSetIntegration:
    def test_schema_registered_in_tool_set(self):
        # 10.20 (C/T-1887): tool-сет 7 → 8 (последним добавлен
        # compile_lore_story); 10.23 (F5/ADR-1023-5 D2): +generate_image → 9;
        # 10.24 (F19/ADR-1024-20 §2.1): +transcribe_video → 10;
        # 10.26 (A2/ADR-1026-15 D5): +fetch_article → 11;
        # 10.26 (A6/ADR-1026-18 D1): +get_user_context → 12;
        # get_recent_history сохранён по имени.
        names = [t["function"]["name"] for t in TOOL_CALLING_TOOLS]
        # SELF-DIAG-01 D3/D5-D6: канон → 18 (+inspect_runtime, +prompt_readback);
        # CURRENT-STATE-AWARENESS-01 → 20.
        assert len(TOOL_CALLING_TOOLS) == 20
        assert "get_recent_history" in names
        assert TOOL_GET_RECENT_HISTORY in TOOL_CALLING_TOOLS

    def test_schema_shape(self):
        params = TOOL_GET_RECENT_HISTORY["function"]["parameters"]
        assert params["additionalProperties"] is False
        assert "required" not in params
        depth = params["properties"]["depth"]
        assert depth["minimum"] == 1
        # P0-HA (§3.1): maximum у depth больше нет (150 удалён из схемы).
        assert "maximum" not in depth
        assert "query" in params["properties"]
        # P0-HA TRUNC-PAGES (архконтракт §1): опциональный cursor для
        # продолжения выборки (required нет — обычные вызовы без него).
        cursor = params["properties"]["cursor"]
        assert cursor["type"] == "string"
        assert "cursor" not in (params.get("required") or [])

    @pytest.mark.asyncio
    async def test_dispatch_finds_branch(self):
        db = MagicMock()
        db.get_recent_messages = AsyncMock(return_value=[])
        out = await ToolRouter(_deps(db=db)).dispatch(
            "get_recent_history", {"depth": 1}, _ctx())
        assert "неизвестный инструмент" not in out
