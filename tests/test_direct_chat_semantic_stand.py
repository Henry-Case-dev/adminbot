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
import json
import os
from types import SimpleNamespace

import pytest

from services.database import DatabaseService
from services.tool_router import (
    ToolContext,
    ToolDeps,
    ToolRouter,
    capture_history_range,
)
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


# ═══════════════════════════════════════════════════════════════════════════
# P06/P15: a history/recap/statistics request WITHOUT an explicit period is
# still a request over the AVAILABLE history span. The existing
# `_capture_turn_history_sample` + `get_recent_history` must read that span
# (2025–2026) so a known 2025 fact is not declared absent, and the exact window
# count is available for ranking instead of a model guess.
# ═══════════════════════════════════════════════════════════════════════════

def _epoch(year: int, month: int, day: int) -> int:
    return int(datetime.datetime(
        year, month, day, tzinfo=datetime.timezone.utc).timestamp())


async def _stand_service(path: str):
    from tests.test_direct_chat import FakeMemory, _make_service
    db = DatabaseService(path)
    await db.initialize()
    router = ToolRouter(ToolDeps(None, None, db=db))
    svc = _make_service(memory=FakeMemory(), db=db, tool_router=router)
    return svc, db, router


@pytest.mark.asyncio
async def test_history_intent_span_recovers_2025_fact(stand_db):
    """P15: «подробная хронология» has no explicit boundary, but it is a
    history request. The existing capture resolves the available span
    (15.06.2025 → 07.12.2026) and the existing history tool returns the known
    2025 message instead of "no data"."""
    path, _ = stand_db
    svc, db, router = await _stand_service(path)
    try:
        bound = await svc._capture_turn_history_sample(
            CHAT, "подробная хронология", AS_OF)
        assert bound is not None
        assert bound.get("window_kind") == "time_range"
        assert int(bound["window_from"]) <= _epoch(2025, 6, 15)
        assert int(bound["window_to"]) == AS_OF
        assert int(bound["available"]) == TOTAL_ROWS

        ctx = ToolContext(CHAT, "подробная хронология")
        ctx.turn_as_of = AS_OF
        ctx.history_sample = bound
        out = await router.dispatch(
            "get_recent_history", {"query": "отчёт"}, ctx)
        assert "15.06.2025" in out
        assert "скинь отчёт" in out
        assert "window_total=27" in out
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_rank_intent_span_has_exact_window_total(stand_db):
    """P06: a ranking/history-intent request without an explicit period reads
    the available span and exposes the exact `window_total` (existing count
    mechanism); per-topic counts are not invented by the runtime."""
    path, _ = stand_db
    svc, db, router = await _stand_service(path)
    try:
        bound = await svc._capture_turn_history_sample(
            CHAT, "что обсуждали чаще всего", AS_OF)
        assert bound is not None
        assert bound.get("window_kind") == "time_range"
        assert int(bound["available"]) == TOTAL_ROWS

        ctx = ToolContext(CHAT, "что обсуждали чаще всего")
        ctx.turn_as_of = AS_OF
        ctx.history_sample = bound
        out = await router.dispatch(
            "get_recent_history", {"query": "тест"}, ctx)
        head = _head(out)
        assert head["window_total"] == str(TOTAL_ROWS)
        actual = await _count(path, int(head["window_from"]),
                              int(head["window_to"]))
        assert int(head["window_total"]) == actual
    finally:
        await db.close()


def test_resolved_period_block_uses_captured_history_span():
    """P06/P15: the Writer gets the absolute captured span, not a guessed
    year/narrowed window, even when the query has no explicit period."""
    from services.direct_chat_service import _resolved_period_block

    snap = SimpleNamespace(
        as_of_utc=datetime.datetime(
            2026, 12, 7, 12, 0, tzinfo=datetime.timezone.utc),
        timezone="UTC")
    captured = {"window_kind": "time_range",
                "window_from": _epoch(2025, 6, 15),
                "window_to": AS_OF}
    block = _resolved_period_block("подробная хронология", snap, captured)
    assert "15.06.2025" in block
    assert "07.12.2026" in block
    assert "не объявляй, что данных нет" in block


# ═══════════════════════════════════════════════════════════════════════════
# P06/P08/TZ: Writer contract is built from ACTUAL tool output; no per-topic
# counts -> no count/rank table; premise checked; history dates converted to
# the chat timezone. P10: the captured history page reaches the Writer when
# the model did not call `get_recent_history`.
# ═══════════════════════════════════════════════════════════════════════════

def test_evidence_contract_qualitative_without_per_topic_counts():
    from services.direct_chat_service import _evidence_contract_block

    block = _evidence_contract_block(
        evidence="@@HISTORY_SAMPLE\nwindow_total=27\n@@END_HEADER",
        tool_results=[], history_sample={"window_total": 27},
        chat_timezone="Asia/Yekaterinburg", utc_offset="+06:00")
    assert "window_total=27" in block
    assert "per-topic counts НЕ предоставлены" in block
    assert "Не создавай таблицу с колонкой количества или ранга" in block
    assert "качественный список тем" in block
    assert "предпосылку" in block
    assert "Часовой пояс чата: Asia/Yekaterinburg" in block
    assert "UTC+06:00" in block
    assert "следующей локальной дате" in block


def test_evidence_contract_uses_only_tool_topic_counts():
    from services.direct_chat_service import _evidence_contract_block

    tool_results = [{
        "tool": "query_chat_memory",
        "data": {"topics": [
            {"name": "Игры", "counts": {"messages": 4}},
            {"name": "Метро", "counts": {"messages": 7}},
        ]},
    }]
    block = _evidence_contract_block(
        evidence="", tool_results=tool_results,
        history_sample={"window_total": 11})
    assert "Игры: 4; Метро: 7" in block
    assert "только эти числа" in block
    assert "per-topic counts НЕ предоставлены" not in block


@pytest.mark.asyncio
async def test_history_supplement_brings_real_conflict(stand_db):
    """P10/P08: without a model `get_recent_history` call, the existing history
    page over the captured span is added to the Writer evidence, so the real
    25.11 report conflict is available instead of the latest shop topic."""
    path, _ = stand_db
    svc, db, router = await _stand_service(path)
    try:
        bound = await svc._capture_available_history_span(CHAT, AS_OF)
        assert bound is not None and bound.get("window_kind") == "time_range"
        ctx = ToolContext(CHAT, "напомни, из-за чего они тогда посрались")
        ctx.turn_as_of = AS_OF
        ctx.history_sample = bound
        raw = SimpleNamespace(tool_results=[])
        supp = await svc._history_evidence_supplement(
            tool_ctx=ctx, history_sample=bound, raw=raw, allow=True)
        assert "обещал скинуть отчёт" in supp
        assert "Не обещал" in supp
        assert "15.06.2025" in supp
        # No duplicate when the model already called the history tool.
        raw2 = SimpleNamespace(tool_results=[{"tool": "get_recent_history"}])
        assert await svc._history_evidence_supplement(
            tool_ctx=ctx, history_sample=bound, raw=raw2, allow=True) == ""
        # A generic request without a history plan does not add a tool call.
        assert await svc._history_evidence_supplement(
            tool_ctx=ctx, history_sample=bound, raw=raw, allow=False) == ""
    finally:
        await db.close()


def test_history_supplement_gate_uses_plan_and_explicit_period():
    """P06/P10: the supplement runs only for an explicit period or a semantic
    history/recall plan; a generic statistics request is not turned into a
    history tool call."""
    from services.direct_chat_service import _history_supplement_allowed

    class _Plan:
        def __init__(self, *, memory_scope="auto", response_act="answer"):
            self.memory_scope = memory_scope
            self.response_act = response_act

    assert _history_supplement_allowed("бот, статистика", _Plan()) is False
    assert _history_supplement_allowed(
        "напомни, из-за чего они тогда посрались",
        _Plan(response_act="historical_recall")) is True
    assert _history_supplement_allowed(
        "напомни, из-за чего они тогда посрались",
        _Plan(memory_scope="historical")) is True
    assert _history_supplement_allowed(
        "что было за последние 7 дней", _Plan()) is True


# ═══════════════════════════════════════════════════════════════════════════
# P10/P06/P13/P15 (owner 2026-12-07 live stand): the plan/canon carries the
# model-controlled decisions, and the evidence contract carries exact counts
# and honest coverage. These are contract tests, not pre-baked answers.
# ═══════════════════════════════════════════════════════════════════════════

def test_l1_canon_has_reference_and_topic_counter_contract():
    from services import chat_prompts as cp

    canon = cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert cp._DIRECT_L1_REFERENCE_COUNTERS_SC17 in canon
    assert '"topic_ranking": false' in canon
    # The field is top-level, not a property of service_params: the closing
    # brace of service_params comes BEFORE the field.
    assert '"effect_duration_seconds": null},\n "topic_ranking": false}' \
        in canon
    # Ambiguous reference is tied to the EXISTING needs_clarification field.
    assert "needs_clarification=true" in cp._DIRECT_L1_REFERENCE_COUNTERS_SC17
    # A quantitative theme ranking selects the existing counter and does not
    # hand the count to the user.
    assert "chat_memory" in cp._DIRECT_L1_REFERENCE_COUNTERS_SC17
    assert "topic_ranking=true" in cp._DIRECT_L1_REFERENCE_COUNTERS_SC17
    assert "не перекладывай подсчёт на человека" in \
        cp._DIRECT_L1_REFERENCE_COUNTERS_SC17


def test_writer_canon_has_exact_counts_and_bounded_absence():
    from services import chat_prompts as cp

    canon = cp.DIRECT_VERBALIZER_SYSTEM_PROMPT
    assert cp._VERBALIZER_COVERAGE_COUNTS_SC17 in canon
    text = cp._VERBALIZER_COVERAGE_COUNTS_SC17
    assert "window_total" in text
    assert "не пересчитывай перечисленные строки вручную" in text
    assert "покрытие неполное" in text
    assert "не превращай пустой результат в отсутствие" in text
    assert "назови принятую интерпретацию явно" in text
    assert "не подставляй молча другого участника" in text


def test_topic_ranking_plan_expands_existing_counter():
    from services import direct_execution as dx
    from services import direct_l1 as l1

    plan = l1.normalize_l1_plan({
        "action": "reply", "response_act": "summarization",
        "structure": "summary", "tool_policy": "auto",
        "capabilities_needed": ["chat_history"],
        "topic_ranking": True, "confidence": 0.8})
    assert plan is not None and plan.topic_ranking is True
    assert "chat_memory" in plan.capabilities_needed
    steps, _limits = dx.derive_simple_steps(
        plan, query="что обсуждали чаще всего",
        announced={"query_chat_memory", "get_recent_history"})
    topics = [s for s in steps if s["tool"] == "query_chat_memory"]
    assert topics and topics[0]["arguments"]["topics"]["mode"] == "catalog"
    # P06 (owner 2026-12-07): rank the FULL registry by measured message count;
    # the tool returns the final selection (default page). No arbitrary page is
    # raised from 20 to 100 and no "shown N of M" disclosure substitutes for
    # ranking the whole candidate set.
    args = topics[0]["arguments"]["topics"]
    assert args.get("order") == "messages"
    assert "limit" not in args
    # Garbage/absent -> false, no invented capability.
    junk = l1.normalize_l1_plan({
        "action": "reply", "topic_ranking": "true"})
    assert junk is not None and junk.topic_ranking is False
    assert "chat_memory" not in junk.capabilities_needed


@pytest.mark.asyncio
async def test_topic_ranking_step_dispatches_existing_counter(stand_db):
    """The derived step reaches the SAME existing topics counter.

    The stand's topic registry is empty, so the honest answer is a typed
    `unsupported`/empty catalogue, not an invented number and not a manual
    counting request. This exercises the real router, not a stub.
    """
    path, _ = stand_db
    svc, db, router = await _stand_service(path)
    try:
        ctx = ToolContext(CHAT, "что обсуждали чаще всего")
        ctx.turn_as_of = AS_OF
        ctx.history_sample = await svc._capture_available_history_span(
            CHAT, AS_OF)
        out = await router.dispatch(
            "query_chat_memory",
            {"topics": {"mode": "catalog", "limit": 10}}, ctx)
        data = json.loads(out)
        assert isinstance(data.get("topics"), list)
        # The existing catalogue answers either with counts or with an
        # honest empty registry; either way it is real counter output.
        assert "metrics" in data
        assert data.get("totals", {}).get("topics") == 0
    finally:
        await db.close()


def test_evidence_contract_exact_counts_and_honest_coverage():
    from services.direct_chat_service import _evidence_contract_block

    page = (
        "@@HISTORY_SAMPLE v1\n"
        "window_kind=time_range\n"
        "window_total=5\n"
        "processed=5\n"
        "available=5\n"
        "incomplete=0\n"
        "lines=5\n"
        "@@END_HEADER\n"
        "[25.11.2026 18:30 UTC | Аня | msg:1]: первое\n"
        "[25.11.2026 18:35 UTC | Борис | msg:2]: второе\n"
        "[25.11.2026 18:40 UTC | Аня | msg:3]: третье\n"
        "[25.11.2026 18:45 UTC | Вика | msg:4]: четвёртое\n"
        "[26.11.2026 10:00 UTC | Борис | msg:5]: пятое\n"
        "@@HISTORY_SAMPLE_END")
    block = _evidence_contract_block(
        evidence=page, tool_results=[], history_sample={"window_total": 5},
        chat_timezone="UTC", utc_offset="+00:00")
    assert "window_total=5" in block
    assert "25.11.2026: 4" in block and "26.11.2026: 1" in block
    assert "покрытие полное" in block
    assert "не пересчитывай перечисленные строки вручную" in block

    # Partial page: no per-day totals and no claim of full coverage.
    partial = page.replace("processed=5", "processed=3", 1) \
                 .replace("incomplete=0", "incomplete=1", 1) \
                 .replace("lines=5", "lines=3", 1)
    block2 = _evidence_contract_block(
        evidence=partial, tool_results=[], history_sample={"window_total": 5})
    assert "покрытие неполное" in block2
    assert "25.11.2026: 4" not in block2
    assert "пределами прочитанного" in block2


def test_evidence_contract_renders_all_days_without_silent_cap():
    """P13-DAYCAP-01: a complete 12-day page must expose all 12 day counts.

    The old renderer kept only the first 10 entries while still claiming full
    coverage, so 05.12/06.12 never reached the Writer. The contract must never
    silently drop days from a page it calls complete.
    """
    from services.direct_chat_service import _evidence_contract_block

    days = ["25.11.2026", "26.11.2026", "27.11.2026", "28.11.2026",
            "29.11.2026", "30.11.2026", "01.12.2026", "02.12.2026",
            "03.12.2026", "04.12.2026", "05.12.2026", "06.12.2026"]
    per_day = {day: 2 for day in days}
    per_day[days[0]] = 3
    per_day[days[1]] = 3
    per_day[days[2]] = 3                 # 3*3 + 9*2 = 27 messages
    rows = []
    total = 0
    for day in days:
        for _ in range(per_day[day]):
            rows.append(f"[{day} 12:{total:02d} UTC | Аня | msg:{total}]: т")
            total += 1
    assert total == 27
    page = (
        "@@HISTORY_SAMPLE v1\n"
        "window_kind=time_range\n"
        f"window_total={total}\n"
        f"processed={total}\n"
        f"available={total}\n"
        "incomplete=0\n"
        f"lines={total}\n"
        "@@END_HEADER\n"
        + "\n".join(rows) + "\n@@HISTORY_SAMPLE_END")

    block = _evidence_contract_block(
        evidence=page, tool_results=[], history_sample={"window_total": total})
    assert "покрытие полное" in block
    for day in days:
        assert f"{day}: {per_day[day]}" in block
    assert "05.12.2026: 2" in block and "06.12.2026: 2" in block
    assert "первые 10" not in block


def test_day_counts_not_attributed_to_a_different_sample():
    """A captured range's day counts must not be presented as another page's
    range. On a sample_id mismatch the contract falls back to the delivered
    page (and only uses its counts when the page is complete)."""
    from services.direct_chat_service import _evidence_contract_block

    captured = {"window_total": 2, "sample_id": "hs_captured",
                "day_counts": [["2026-11-25", 2]]}
    page = (
        "@@HISTORY_SAMPLE v1\n"
        "sample_id=hs_other\n"
        "window_total=1\n"
        "processed=1\n"
        "available=1\n"
        "incomplete=0\n"
        "lines=1\n"
        "@@END_HEADER\n"
        "[01.12.2026 10:00 UTC | Аня | msg:1]: x\n"
        "@@HISTORY_SAMPLE_END")
    block = _evidence_contract_block(
        evidence=page, tool_results=[], history_sample=captured)
    assert "25.11.2026: 2" not in block
    assert "01.12.2026: 1" in block


@pytest.mark.asyncio
async def test_capture_range_day_counts_are_sql_over_full_range(stand_db):
    """P13: per-day counts are a SQL aggregate over the FULL captured range,
    independent of how many rows fit into one delivered page. The fixture has
    12 active days (2025-06-15 + 11 in Nov/Dec 2026), beyond the old 10-day
    render cap, and 27 messages total."""
    from services.direct_chat_service import _evidence_contract_block

    path, _ = stand_db
    svc, db, router = await _stand_service(path)
    try:
        bound = await capture_history_range(
            db, CHAT, _epoch(2025, 1, 1), AS_OF, as_of=AS_OF)
        assert bound is not None
        counts = {day: n for day, n in bound["day_counts"]}
        expected = {
            "2025-06-15": 2,
            "2026-11-20": 3, "2026-11-21": 2, "2026-11-22": 1,
            "2026-11-25": 4, "2026-11-26": 1,
            "2026-12-01": 3, "2026-12-02": 2, "2026-12-03": 2,
            "2026-12-04": 3, "2026-12-05": 3, "2026-12-06": 1,
        }
        assert counts == expected
        assert len(counts) == 12 > 10          # beyond the old render cap
        assert sum(counts.values()) == bound["window_total"] == TOTAL_ROWS
        # The exact counts reach the Writer even with NO delivered page: the
        # aggregate is data processing, not a page slice.
        block = _evidence_contract_block(
            evidence="", tool_results=[], history_sample=bound,
            chat_timezone="UTC", utc_offset="+00:00")
        assert "за весь диапазон" in block
        for day, n in expected.items():
            label = datetime.datetime.strptime(
                day, "%Y-%m-%d").strftime("%d.%m.%Y")
            assert f"{label}: {n}" in block
        # An all-available-history span does not dump per-day counts; its exact
        # total is still carried by window_total.
        span = await capture_history_range(db, CHAT, 0, AS_OF, as_of=AS_OF)
        assert "day_counts" not in span
        assert span["window_total"] == TOTAL_ROWS
    finally:
        await db.close()


def test_evidence_contract_renders_ranked_counts_without_warning():
    """P06: the tool returns exact ranked counts for the final selection; the
    contract renders every returned number and does not substitute a
    "shown N of M" warning for full-set ranking."""
    from services.direct_chat_service import _evidence_contract_block

    topics = [{"name": f"Тема {i}", "counts": {"messages": i}}
              for i in range(1, 26)]
    tool_results = [{
        "tool": "query_chat_memory",
        "data": {"topics": topics, "order": "messages", "limit": 25,
                 "offset": 0, "has_more": False, "total_registered": 25},
    }]
    block = _evidence_contract_block(
        evidence="", tool_results=tool_results, history_sample=None)
    assert "Тема 1: 1" in block and "Тема 25: 25" in block
    assert "порядок — по числу сообщений" in block
    assert "Показаны " not in block
    assert "остальные темы не переданы" not in block


def test_resolved_period_block_carries_exact_window_total():
    from services.direct_chat_service import _resolved_period_block

    snap = SimpleNamespace(
        as_of_utc=datetime.datetime(
            2026, 12, 7, 12, 0, tzinfo=datetime.timezone.utc),
        timezone="UTC")
    captured = {"window_kind": "time_range",
                "window_from": _epoch(2026, 11, 25),
                "window_to": _epoch(2026, 11, 25) + 86399,
                "window_total": 4}
    block = _resolved_period_block("что было 25 ноября", snap, captured)
    assert "4 сообщений" in block
    assert "не пересчёт строк вручную" in block
