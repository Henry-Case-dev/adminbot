"""DIRECT-CHAT-SEMANTIC-P0-01 — representative controlled memory stand.

Owner input 2026-12-07 §4: positive memory classes are proven on a controlled
history with known facts, built with the EXISTING importer (no new memory
engine, no separate runtime, no production pollution). The corpus
``tests/fixtures/history/semantic_stand_2026.json`` contains ordinary
conversations, a news/announcement, independent events, a real conflict
between two participants, several participants with different names, jokes and
false claims, a repeated event across periods, a similar event, command/test
material, an irrelevant message, a fact spread across several messages and an
empty period (a gap with no messages).

The deterministic checks below exercise the SAME production importer and
retrieval/count mechanisms the live bot uses. Semantic LLM planning classes
(P05/P08/P09/P10/P12/P13/P14/P15) require the configured model at the live
stand and are not faked here with pre-baked answers.

TEST-LIFECYCLE: CONTRACT owner=DIRECT-CHAT-SEMANTIC-P0-01 (representative stand)
"""
from __future__ import annotations

import asyncio
import datetime
import os

import pytest

from services.database import DatabaseService
from services.tool_router import ToolContext, ToolDeps, ToolRouter
from tools.history_import.loader import import_history_fts

CHAT = -100990001
FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "history",
                       "semantic_stand_2026.json")
AS_OF = int(datetime.datetime(
    2026, 12, 7, 12, 0, tzinfo=datetime.timezone.utc).timestamp())
TOTAL_ROWS = 27


async def _setup(path: str) -> dict:
    svc = DatabaseService(path)
    await svc.initialize()
    await svc.close()
    return await import_history_fts(path, [FIXTURE], CHAT, batch_size=10)


@pytest.fixture(scope="module")
def stand_db(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("stand") / "stand.db")
    summary = asyncio.run(_setup(path))
    return path, summary


async def _history(path: str, query: str, *, time_window: dict) -> str:
    svc = DatabaseService(path)
    await svc.initialize()
    try:
        router = ToolRouter(ToolDeps(None, None, db=svc))
        ctx = ToolContext(CHAT, query)
        ctx.turn_as_of = AS_OF
        return await router.dispatch(
            "get_recent_history", {"time_window": time_window}, ctx)
    finally:
        await svc.close()


async def _count(path: str, lo: int, hi: int) -> int:
    svc = DatabaseService(path)
    await svc.initialize()
    try:
        cur = await svc.db.execute(
            "SELECT COUNT(*) FROM smart_messages WHERE chat_id = ? "
            "AND timestamp >= ? AND timestamp <= ?", (CHAT, int(lo), int(hi)))
        return int((await cur.fetchone())[0])
    finally:
        await svc.close()


def _head(out: str) -> dict:
    head = out.split("@@END_HEADER", 1)[0]
    return dict(line.split("=", 1) for line in head.splitlines()[1:]
                if "=" in line)


def test_stand_is_representative_corpus(stand_db):
    path, summary = stand_db
    assert summary["inserted"] == TOTAL_ROWS
    # Known facts across periods + multiple authors are present.
    async def _authors():
        svc = DatabaseService(path)
        await svc.initialize()
        try:
            cur = await svc.db.execute(
                "SELECT DISTINCT author_name FROM smart_messages "
                "WHERE chat_id = ?", (CHAT,))
            return sorted(r[0] for r in await cur.fetchall())
        finally:
            await svc.close()
    authors = asyncio.run(_authors())
    assert authors == ["Аня", "Борис", "Вика"]


@pytest.mark.asyncio
async def test_period_request_returns_known_events_and_exact_bounds(stand_db):
    """P01/P03: a 7-day request returns the real events within the exact
    absolute window computed from the turn time."""
    path, _ = stand_db
    out = await _history(
        path, "что было за последние 7 дней",
        time_window={"last_seconds": 7 * 86400})
    head = _head(out)
    assert head["status"] == "ok"
    assert head["window_from"] == str(AS_OF - 7 * 86400)
    assert head["window_to"] == str(AS_OF)
    assert int(head["window_total"]) == TOTAL_ROWS - 13   # 13 rows before window
    for marker in ("Станцию метро уже открыли", "расписание на сайте",
                   "старую переписку про отчёты"):
        assert marker in out


@pytest.mark.asyncio
async def test_empty_period_is_honest_not_invented(stand_db):
    """P02: a fully empty period is empty_window with zero rows, not a story."""
    path, _ = stand_db
    out = await _history(
        path, "что было в июле 2025",
        time_window={"since": "2025-07-01T00:00:00Z",
                     "until": "2025-07-31T23:59:59Z"})
    head = _head(out)
    assert head["status"] == "empty_window"
    assert head["window_total"] == "0"
    assert "reason=range_empty" in out
    assert "метро" not in out


@pytest.mark.asyncio
async def test_partial_coverage_reports_actual_count(stand_db):
    """P03: a wide period reports the ACTUAL covered count (partial coverage is
    visible), not a fabricated full-history number."""
    path, _ = stand_db
    out = await _history(
        path, "что было за 2025-2026",
        time_window={"since": "2025-01-01T00:00:00Z",
                     "until": "2026-12-07T11:59:59Z"})
    head = _head(out)
    assert head["status"] == "ok"
    assert int(head["window_total"]) == TOTAL_ROWS
    actual = await _count(path, int(head["window_from"]),
                          int(head["window_to"]))
    assert actual == TOTAL_ROWS


@pytest.mark.asyncio
async def test_counts_are_computed_not_guessed(stand_db):
    """P06: the head count is the real COUNT over the window (existing
    count mechanism), cross-checked against the DB."""
    path, _ = stand_db
    out = await _history(
        path, "что было в декабре 2026",
        time_window={"since": "2026-12-01T00:00:00Z",
                     "until": "2026-12-06T23:59:59Z"})
    head = _head(out)
    total = int(head["window_total"])
    assert total == 14
    actual = await _count(path, int(head["window_from"]),
                          int(head["window_to"]))
    assert total == actual


@pytest.mark.asyncio
async def test_attribution_uses_actual_authors(stand_db):
    """P11: each line carries its real author; a fact is not reattributed to a
    single person."""
    path, _ = stand_db
    out = await _history(
        path, "что было 1 декабря",
        time_window={"since": "2026-12-01T00:00:00Z",
                     "until": "2026-12-01T23:59:59Z"})
    assert "Вика" in out and "проверила утром" in out
    assert "Борис" in out and "расписание на сайте" in out
    assert "Аня" in out and "поезда каждые 5 минут" in out
    # The bot's/named participant's words are not collapsed into one author.
    assert out.count("Аня [101]") >= 1
    assert out.count("Борис [202]") >= 1


@pytest.mark.asyncio
async def test_multi_message_fact_is_retrievable(stand_db):
    """P07: a fact spread over several messages is fully visible in the window."""
    path, _ = stand_db
    out = await _history(
        path, "что было 25-26 ноября",
        time_window={"since": "2026-11-25T00:00:00Z",
                     "until": "2026-11-26T23:59:59Z"})
    assert "обещал скинуть отчёт" in out
    assert "Не обещал" in out
    assert "вот отчёт" in out


@pytest.mark.asyncio
async def test_news_and_command_material_coexist(stand_db):
    """P05/P06 foundation: the stand contains BOTH an external news item and a
    command/test turn, so the semantic plan can distinguish them; the
    deterministic layer must not drop either."""
    path, _ = stand_db
    out = await _history(
        path, "что обсуждали",
        time_window={"since": "2026-11-20T00:00:00Z",
                     "until": "2026-12-06T23:59:59Z"})
    assert "открыли новую станцию метро" in out
    assert "/shop" in out
    assert "ZAKAZ-313" in out
    # The repeated/similar event across periods is present too.
    assert "в прошлом году мы так же спорили" in out
    assert "15.06.2025" in out
