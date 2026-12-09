# -*- coding: utf-8 -*-
"""DIRECT-CHAT-SEMANTIC-P0-01 — независимость смысла, исследования и формы.

Источник: ``plans/owner_inputs/2026-12-06-semantic-speech-memory-p0.md``
§§5, §8, §9, §10, §14, §15, §19.

Проверяются СВОЙСТВА существующего конвейера, а не отсутствие слов:

* транспорт (rich) и форма результата (report) больше не выбирают режим
  анализа: один и тот же смысл с research и без даёт одинаковую свободу
  формы, а rich сам по себе не делает ответ отчётом;
* legacy-алиас ``deep_research`` не связывает задачу, подробность, форму
  отчёта и rich-доставку в один пресет;
* ``final_goal`` доезжает до Writer плана и не подменяется материалом;
* каталог тем использует уже установленный диапазон хода, а не молча всю
  историю; невыразимый одним годом/месяцем диапазон честно сообщается;
* таблицы Markdown интерпретируются как разметка и доставляются без потери
  содержания и без сырых разделителей (ResponseDocument/transport);
* метаданные покрытия остаются материалом для мышления, а не обязательным
  текстом ответа.

TEST-LIFECYCLE: CONTRACT owner=DIRECT-CHAT-SEMANTIC-P0-01
"""
from __future__ import annotations

import datetime
import json
import os
import sys
from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramBadRequest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from services import direct_l1 as l1  # noqa: E402
from services import chat_prompts  # noqa: E402
from services import prompt_style_blocks as psb  # noqa: E402
from services import response_extent as rext  # noqa: E402
from services import telegram_markup as tm  # noqa: E402
from services.direct_chat_service import DirectChatService  # noqa: E402
from services.tool_router import ToolContext, ToolRouter  # noqa: E402

UTC = datetime.timezone.utc


def _plan(**kwargs) -> l1.L1Plan:
    base = dict(action="reply", extent="compact", structure="answer",
                delivery_hint="plain")
    base.update(kwargs)
    plan = l1.normalize_l1_plan(base)
    assert plan is not None
    return plan


def _flat(text: str) -> str:
    return " ".join(str(text).split())


def _epoch(year, month, day) -> int:
    return int(datetime.datetime(year, month, day, tzinfo=UTC).timestamp())


# ── §5: транспорт и форма не выбирают режим/форму ───────────────────────────

def test_rich_transport_does_not_select_analysis_mode():
    plan = _plan(response_act="answer", structure="answer",
                 delivery_hint="rich")
    # rich — канал доставки; rich-ответ не становится deep-research отчётом.
    assert l1.plan_response_mode(plan) != "deep_research"
    extent = rext.render_extent_block(plan.to_response_plan())
    assert "отчёт" not in extent


def test_research_and_plain_share_the_same_form_freedom():
    research = _plan(response_act="research", structure="answer",
                     extent="compact")
    plain = _plan(response_act="answer", structure="answer",
                  extent="compact")
    # Использование памяти/разбора не навязывает отчётную форму. Режим имени
    # (casual/serious) выбирает тон и заменяется extent-блоком; здесь важно,
    # что ни один из них не становится отчётом.
    assert rext.render_extent_block(research.to_response_plan()) == \
        rext.render_extent_block(plain.to_response_plan())
    assert l1.plan_response_mode(research) != "deep_research"
    assert l1.plan_response_mode(plain) != "deep_research"
    assert "отчёт" not in rext.render_extent_block(
        research.to_response_plan())


def test_explicit_report_keeps_report_form():
    # Обратная сторона свободы: явно запрошенный отчёт сохраняется.
    plan = _plan(response_act="research", structure="report",
                 extent="detailed")
    assert l1.plan_response_mode(plan) == "deep_research"
    extent = rext.render_extent_block(plan.to_response_plan())
    assert "ПОДРОБНО" in extent and "отчёт" in extent


def test_rich_transport_does_not_inject_report_or_rich_form():
    plan = _plan(response_act="answer", structure="answer",
                 delivery_hint="rich")
    system = psb.compose_verbalizer_system(
        "БАЗА", l1.plan_response_mode(plan), "plain")
    # Транспорт rich не добавляет отчётную/статейную форму в системную роль.
    assert psb.FORMAT_RICH_BLOCK not in system
    assert "РЕЖИМ DEEP_RESEARCH" not in system


def test_legacy_deep_research_alias_no_longer_bundles_report_and_rich():
    alias = rext.plan_from_response_mode("deep_research")
    assert alias is not None
    assert alias.task_kind == "research"
    # Задача/глубина/форма/транспорт больше не выводятся друг из друга.
    assert alias.structure != "report"
    assert alias.delivery_hint != "rich"


def test_rich_channel_is_independent_of_result_form():
    long_answer = "Содержательный ответ. " * 40
    assert len(long_answer) >= rext.RICH_MIN_ANSWER_CHARS
    rich_answer = rext.ResponsePlan(task_kind="direct_answer",
                                    structure="answer", extent="compact",
                                    delivery_hint="rich")
    assert rext.rich_delivery_wanted(rich_answer, long_answer) is True

    plain_report = rext.ResponsePlan(task_kind="research",
                                     structure="report", extent="detailed",
                                     delivery_hint="plain")
    assert rext.rich_delivery_wanted(plain_report, long_answer) is False

    # Rich не отменяет транспортный минимум содержания.
    assert rext.rich_delivery_wanted(rich_answer, "ок") is False


# ── §8: конечная цель сохраняется через материал ────────────────────────────

def test_final_goal_survives_tool_material_in_writer_plan():
    goal = "подборка самых обсуждаемых новостей за период"
    plan = _plan(response_act="research", structure="answer",
                 capabilities_needed=("query_chat_memory",), final_goal=goal)
    flat = _flat(l1.build_l2_plan_block(plan))
    assert f"цель хода: {goal}" in flat
    # Материал инструмента — вход, а не замена цели.
    assert "найденный материал и результаты шагов служат входом" in flat


def _end_of_day(year, month, day) -> int:
    return _epoch(year, month, day) + 86399


# ── §10: один диапазон доходит до каталога тем ─────────────────────────────

def test_topics_period_maps_only_exact_calendar_periods():
    year = ToolRouter._topics_period_from_window({
        "window_kind": "time_range",
        "window_from": _epoch(2024, 1, 1),
        "window_to": _end_of_day(2024, 12, 31),
    })
    assert year == ("2024", "")

    month = ToolRouter._topics_period_from_window({
        "window_kind": "time_range",
        "window_from": _epoch(2024, 2, 1),
        "window_to": _end_of_day(2024, 2, 29),
    })
    assert month == ("2024-02", "")

    # Эксклюзивная граница следующего периода — тот же полный год/месяц.
    assert ToolRouter._topics_period_from_window({
        "window_kind": "time_range",
        "window_from": _epoch(2024, 1, 1),
        "window_to": _epoch(2025, 1, 1),
    }) == ("2024", "")

    assert ToolRouter._topics_period_from_window(None) == ("", "no_window")


def test_topics_period_accepts_period_to_date_anchored_at_as_of():
    as_of = _epoch(2024, 9, 5) + 3600
    assert ToolRouter._topics_period_from_window({
        "window_kind": "time_range",
        "window_from": _epoch(2024, 1, 1),
        "window_to": as_of,
    }, as_of=as_of) == ("2024", "")

    as_of = _epoch(2024, 2, 10) + 3600
    assert ToolRouter._topics_period_from_window({
        "window_kind": "time_range",
        "window_from": _epoch(2024, 2, 1),
        "window_to": as_of,
    }, as_of=as_of) == ("2024-02", "")


@pytest.mark.parametrize(("start", "end"), [
    # последние 7 дней, переход через месяц
    (_epoch(2025, 11, 30), _end_of_day(2025, 12, 6)),
    # последние 30 дней, переход через месяц
    (_epoch(2025, 11, 10), _end_of_day(2025, 12, 9)),
    # первое полугодие: граница года, но не полный год/месяц
    (_epoch(2024, 1, 1), _end_of_day(2024, 6, 30)),
    # 1 января – 5 сентября без as_of
    (_epoch(2024, 1, 1), _end_of_day(2024, 9, 5)),
    # произвольный диапазон внутри месяца
    (_epoch(2024, 3, 5), _end_of_day(2024, 3, 20)),
    # многолетний диапазон
    (_epoch(2023, 12, 1), _end_of_day(2024, 2, 1)),
])
def test_topics_period_refuses_partial_ranges(start, end):
    period, reason = ToolRouter._topics_period_from_window({
        "window_kind": "time_range",
        "window_from": start,
        "window_to": end,
    })
    assert period == ""
    assert reason == "period_not_representable"


class _FakeTopicsRouter:
    """Минимальный носитель для topics-хендлера: реальные методы, fake БД."""

    deps = SimpleNamespace(db=object())

    _topics_int = staticmethod(ToolRouter._topics_int)
    _topics_unsupported_payload = staticmethod(
        ToolRouter._topics_unsupported_payload)
    _topics_period_from_window = staticmethod(
        ToolRouter._topics_period_from_window)
    _topics_period_bounds = staticmethod(
        getattr(ToolRouter, "_topics_period_bounds", lambda *a, **k: None))
    _query_chat_memory_topics = ToolRouter._query_chat_memory_topics


@pytest.mark.asyncio
async def test_topics_handler_uses_window_period_not_all_history(monkeypatch):
    from services import memory_topics as mt

    captured: dict = {}

    async def fake_list(db, chat_id, *, period=None, limit=50, offset=0,
                        order="recent"):
        captured["period"] = period
        return {"status": "ok", "topics": []}

    monkeypatch.setattr(mt, "list_topics", fake_list)
    monkeypatch.setattr(mt, "flatten_metric_results", lambda payload: [])
    monkeypatch.setattr(mt, "jsonable", lambda payload: payload)

    ctx = ToolContext(-100, "какие темы обсуждали за год")
    ctx.history_sample = {
        "window_kind": "time_range",
        "window_from": _epoch(2024, 1, 1),
        "window_to": _end_of_day(2024, 12, 31),
    }
    router = _FakeTopicsRouter()
    out = await router._query_chat_memory_topics({"mode": "catalog"}, ctx)
    assert captured["period"] == "2024"
    # Exact same range stays available for the main-history tools.
    payload = json.loads(out)
    assert payload["same_period_window"] == {
        "from_ts": _epoch(2024, 1, 1),
        "to_ts": _end_of_day(2024, 12, 31),
    }


@pytest.mark.asyncio
async def test_topics_handler_keeps_explicit_model_period(monkeypatch):
    from services import memory_topics as mt

    captured: dict = {}

    async def fake_list(db, chat_id, *, period=None, limit=50, offset=0,
                        order="recent"):
        captured["period"] = period
        return {"status": "ok", "topics": []}

    monkeypatch.setattr(mt, "list_topics", fake_list)
    monkeypatch.setattr(mt, "flatten_metric_results", lambda payload: [])
    monkeypatch.setattr(mt, "jsonable", lambda payload: payload)

    ctx = ToolContext(-100, "темы за прошлый год")
    ctx.history_sample = {
        "window_kind": "time_range",
        "window_from": _epoch(2024, 1, 1),
        "window_to": _epoch(2024, 6, 1),
    }
    router = _FakeTopicsRouter()
    await router._query_chat_memory_topics(
        {"mode": "catalog", "period": "2023"}, ctx)
    assert captured["period"] == "2023"


@pytest.mark.asyncio
async def test_topics_handler_refuses_unrepresentable_range(monkeypatch):
    from services import memory_topics as mt

    called = False

    async def fake_list(db, chat_id, *, period=None, limit=50, offset=0,
                        order="recent"):
        nonlocal called
        called = True
        return {"status": "ok", "topics": []}

    monkeypatch.setattr(mt, "list_topics", fake_list)
    monkeypatch.setattr(mt, "flatten_metric_results", lambda payload: [])
    monkeypatch.setattr(mt, "jsonable", lambda payload: payload)

    ctx = ToolContext(-100, "темы за последние 7 дней")
    _window = {
        "window_kind": "time_range",
        "window_from": _epoch(2025, 11, 30),
        "window_to": _end_of_day(2025, 12, 6),
    }
    ctx.history_sample = dict(_window)
    router = _FakeTopicsRouter()
    out = await router._query_chat_memory_topics({"mode": "catalog"}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "unsupported"
    assert payload["reason"] == "period_not_representable"
    # The exact range is offered for the main-history continuation.
    assert payload["same_period_window"] == {
        "from_ts": _window["window_from"],
        "to_ts": _window["window_to"],
    }
    assert called is False


# ── §15: разметка интерпретируется, содержание не теряется ─────────────────

TABLE = (
    "Сводка по темам:\n\n"
    "| Тема | Обсуждений |\n"
    "|---|---|\n"
    "| Новости | 5 |\n"
    "| Мемы | 2 |\n\n"
    "Короткий вывод."
)


def test_markdown_table_is_rendered_not_leaked():
    mode, _reason = tm.decide_markup(TABLE)
    assert mode == "telegram_html"
    html = tm.render_telegram_html(TABLE)
    assert "<pre>" in html and "</pre>" in html
    for marker in ("Новости", "Мемы", "Обсуждений", "Короткий вывод"):
        assert marker in html
    # Сырой разделитель Markdown не уходит получателю.
    assert "|---|" not in html


def test_markdown_table_plain_fallback_preserves_content():
    html = tm.render_telegram_html(TABLE)
    plain = tm.html_to_plain(html)
    for marker in ("Тема", "Новости", "5", "Мемы", "2", "Короткий вывод"):
        assert marker in plain
    assert "|---|" not in plain


def test_markdown_table_render_plain_preserves_content():
    plain = tm.render_plain(TABLE)
    for marker in ("Тема", "Новости", "5", "Мемы", "2", "Короткий вывод"):
        assert marker in plain
    assert "|---|" not in plain


def test_pipe_text_without_delimiter_row_stays_plain():
    text = "поставь a | b в одну строку, это не таблица"
    assert tm.decide_markup(text)[0] == "plain"


def test_table_without_leading_pipes_is_still_rendered():
    text = "Тема | Раз\n--- | ---\nНовости | 5"
    mode, _reason = tm.decide_markup(text)
    assert mode == "telegram_html"
    html = tm.render_telegram_html(text)
    assert "<pre>" in html
    assert "Новости" in html and "5" in html


def test_heading_bold_and_code_still_structured():
    text = "# Заголовок\n\n**жирный** и `код`"
    assert tm.decide_markup(text)[0] == "telegram_html"
    html = tm.render_telegram_html(text)
    assert "<b>Заголовок</b>" in html
    assert "<b>жирный</b>" in html
    assert "<code>код</code>" in html


def test_adjacent_bold_spans_heading_table_quote_no_raw_markers():
    """Live 2.58.317: a paragraph with two inline bold spans ending the line
    was mistaken for a pseudo-heading, leaving literal ``**`` in delivery.

    Regression covers the whole block-aware path the rich channel uses:
    inline bold + heading + table + quote, no raw Markdown back to the user.
    """
    text = ("**реальной беседы не было** и **Что происходило:**\n\n"
            "## Итог\n\n"
            "| Тема | Сообщений |\n|---|---|\n| Игры | 4 |\n\n"
            "> цитата")
    plain = tm.render_plain(text)
    html = tm.render_tables_for_safe_html(text)
    for rendered in (plain, html):
        assert "**" not in rendered
        assert "##" not in rendered
        assert "|---|" not in rendered
    # Both spans are bold, not one heading swallowing the inner markers.
    assert "<b>реальной беседы не было</b>" in html
    assert "<b>Что происходило:</b>" in html
    assert "<b>Итог</b>" in html
    assert "<pre>" in html and "<blockquote>" in html


def test_table_inside_blockquote_is_rendered_not_leaked():
    text = "> | Тема | N |\n> |---|---|\n> | Новости | 5 |"
    mode, reason = tm.decide_markup(text)
    assert mode == "telegram_html"
    assert reason == "markup_tier2"
    html = tm.render_telegram_html(text)
    assert "<blockquote>" in html and "<pre>" in html
    assert "Новости" in html and "5" in html
    assert "|---|" not in html


def test_report_table_helpers_keep_html_and_drop_raw_delimiters():
    source = ("Сводка\n"
              "| Тема | N |\n|---|---|\n| Новости | 5 |\n"
              "<b>акцент</b>")
    html = tm.render_tables_for_safe_html(source)
    assert "<pre>" in html
    assert "Новости" in html and "5" in html
    assert "<b>акцент</b>" in html          # whitelisted tag preserved
    assert "|---|" not in html
    plain = tm.render_tables_as_plain(source)
    assert "Новости" in plain and "5" in plain
    assert "|---|" not in plain


def test_report_block_aware_helper_handles_quoted_table():
    source = "> | Тема | N |\n> |---|---|\n> | Новости | 5 |"
    html = tm.render_tables_for_safe_html(source)
    assert "<blockquote>" in html and "<pre>" in html
    assert "Новости" in html and "5" in html
    assert "&gt; |" not in html
    assert "|---|" not in html
    plain = tm.render_tables_as_plain(source)
    assert "Новости" in plain and "5" in plain
    assert "|---|" not in plain


def test_report_block_aware_helper_keeps_fenced_code_with_table():
    source = ("Код:\n\n```text\n"
              "| a | b |\n|---|---|\n| 1 | 2 |\n"
              "```\n\nКонец.")
    html = tm.render_tables_for_safe_html(source)
    assert "<pre><code" in html
    assert "|---|---|" in html          # table syntax preserved as code text
    assert html.count("<pre>") == html.count("<pre><code")  # no table block
    assert "```" not in html
    plain = tm.render_tables_as_plain(source)
    assert "| a | b |" in plain and "|---|---|" in plain
    assert "```" not in plain


# ── §15 (SEM-P0-F1): явный отчёт и rich-fallback без сырой разметки ────────

class _ReportFakeBot:
    """Fake Bot API для доставки отчёта: пишет payload и умеет ронять rich/HTML."""

    def __init__(self, *, rich_fail: bool = False, html_fail: bool = False):
        self.calls: list[dict] = []
        self.rich_calls: list[dict] = []
        self._rich_fail = rich_fail
        self._html_fail = html_fail
        self._message_id = 1000

    async def send_message(self, chat_id, text, **kwargs):
        self.calls.append({"chat_id": chat_id, "text": text, **kwargs})
        if self._html_fail and kwargs.get("parse_mode") == "HTML":
            raise TelegramBadRequest(method="sendMessage",
                                     message="can't parse entities")
        self._message_id += 1
        return SimpleNamespace(message_id=self._message_id)

    async def send_rich_message(self, chat_id, rich, **kwargs):
        self.rich_calls.append({"chat_id": chat_id, "rich": rich, **kwargs})
        if self._rich_fail:
            raise RuntimeError("sendRichMessage not supported")
        self._message_id += 1
        return SimpleNamespace(message_id=self._message_id)


REPORT_WITH_TABLE = (
    "Сводка по темам:\n\n"
    "| Тема | Обсуждений |\n"
    "|---|---|\n"
    "| Новости | 5 |\n"
    "| Мемы | 2 |\n\n"
    "Короткий вывод."
)


@pytest.mark.asyncio
async def test_explicit_report_plain_renders_table_without_raw_markup():
    bot = _ReportFakeBot()
    await DirectChatService._send_direct_answer(
        bot, -100, REPORT_WITH_TABLE, 42, deep_research=True)

    assert len(bot.calls) == 1
    payload = bot.calls[0]["text"]
    assert bot.calls[0]["parse_mode"] == "HTML"
    assert "<pre>" in payload and "</pre>" in payload
    for marker in ("Новости", "Мемы", "Обсуждений", "Короткий вывод"):
        assert marker in payload
    assert "|---|" not in payload


@pytest.mark.asyncio
async def test_explicit_report_rich_failure_keeps_same_structured_result():
    bot = _ReportFakeBot(rich_fail=True)
    await DirectChatService._send_direct_answer(
        bot, -100, REPORT_WITH_TABLE, 42,
        deep_research=True, rich=True)

    assert bot.rich_calls            # rich был реально попробован
    assert len(bot.calls) == 1
    payload = bot.calls[0]["text"]
    assert bot.calls[0]["parse_mode"] == "HTML"
    assert "<pre>" in payload
    for marker in ("Новости", "Мемы", "5", "2", "Короткий вывод"):
        assert marker in payload
    assert "|---|" not in payload


REPORT_QUOTED_TABLE = (
    "Цитата из обсуждения:\n\n"
    "> | Тема | Обсуждений |\n"
    "> |---|---|\n"
    "> | Новости | 5 |\n"
    "> | Мемы | 2 |\n\n"
    "Короткий вывод."
)

REPORT_FENCED_CODE_TABLE = (
    "Пример разметки:\n\n"
    "```text\n"
    "| a | b |\n"
    "|---|---|\n"
    "| 1 | 2 |\n"
    "```\n\n"
    "Конец."
)


@pytest.mark.asyncio
async def test_explicit_report_blockquote_table_renders_inside_quote():
    bot = _ReportFakeBot()
    await DirectChatService._send_direct_answer(
        bot, -100, REPORT_QUOTED_TABLE, 42, deep_research=True)

    assert len(bot.calls) == 1
    payload = bot.calls[0]["text"]
    assert bot.calls[0]["parse_mode"] == "HTML"
    assert "<blockquote>" in payload and "<pre>" in payload
    for marker in ("Новости", "Мемы", "5", "Короткий вывод"):
        assert marker in payload
    assert "&gt; |" not in payload
    assert "|---|" not in payload


@pytest.mark.asyncio
async def test_explicit_report_fenced_code_table_stays_code():
    bot = _ReportFakeBot()
    await DirectChatService._send_direct_answer(
        bot, -100, REPORT_FENCED_CODE_TABLE, 42, deep_research=True)

    assert len(bot.calls) == 1
    payload = bot.calls[0]["text"]
    assert bot.calls[0]["parse_mode"] == "HTML"
    assert "<pre><code" in payload
    assert "| a | b |" in payload and "|---|---|" in payload
    assert payload.count("<pre>") == payload.count("<pre><code")  # no table
    assert "```" not in payload
    assert "Конец." in payload


@pytest.mark.asyncio
async def test_explicit_report_blockquote_table_html_error_plain_fallback():
    bot = _ReportFakeBot(html_fail=True)
    await DirectChatService._send_direct_answer(
        bot, -100, REPORT_QUOTED_TABLE, 42, deep_research=True)

    # HTML-ветка упала → тот же результат plain, без второго LLM-вызова.
    assert len(bot.calls) == 2
    assert bot.calls[0]["parse_mode"] == "HTML"
    assert "parse_mode" not in bot.calls[1]
    payload = bot.calls[1]["text"]
    for marker in ("Новости", "Мемы", "5", "Короткий вывод"):
        assert marker in payload
    assert "|---|" not in payload
    assert "&gt; |" not in payload


@pytest.mark.asyncio
async def test_explicit_report_long_blockquote_table_plain_fallback(
        monkeypatch):
    monkeypatch.setattr(
        "services.smartmodule_utils.hot.get",
        lambda key, default=None: (0.0 if key == "limits.summary_chunk_delay"
                                   else default))
    rows = "\n".join(f"> | Тема {i} | {'x' * 160} |" for i in range(30))
    answer = ("> | Тема | Детали |\n> |---|---|\n" + rows
              + "\n\nКороткий вывод.")
    bot = _ReportFakeBot()
    await DirectChatService._send_direct_answer(
        bot, -100, answer, 42, deep_research=True)

    assert bot.calls
    joined = "".join(call["text"] for call in bot.calls)
    assert "Тема 0" in joined and "Короткий вывод" in joined
    assert "|---|" not in joined
    assert all(call.get("parse_mode") is None for call in bot.calls)


# ── D1 (live 2.58.338, SEM-FORMATTING-EDGES): long lore plain fallback ─────

def test_thematic_break_is_not_leaked_in_plain_or_html():
    text = "Итог\n\n---\n\nДальше"
    for rendered in (tm.render_plain(text),
                     tm.render_tables_as_plain(text),
                     tm.render_tables_for_safe_html(text),
                     tm.render_telegram_html(text)):
        assert "---" not in rendered
        assert "Итог" in rendered and "Дальше" in rendered


@pytest.mark.asyncio
async def test_long_lore_answer_renders_without_raw_markdown(monkeypatch):
    """D1: a >4096-char lore answer with headings/bold/hr/code must not leak
    literal Markdown. The long fallback is plain (the same block-aware
    representation as the report branch), so chunking cannot split a tag or
    entity and the user never sees ``**``/``###``/``---``/backticks."""
    monkeypatch.setattr(
        "services.smartmodule_utils.hot.get",
        lambda key, default=None: (0.0 if key == "limits.summary_chunk_delay"
                                   else default))
    head = ("**Итог за неделю**\n\n---\n\n### Раздел\n\n"
            "Строка с `код` и **акцентом**.\n\n")
    filler = "\n\n".join(
        f"Пункт {i}: обычное наблюдение без разметки." for i in range(220))
    answer = head + filler
    assert len(answer) > 4096

    bot = _ReportFakeBot()
    await DirectChatService._send_direct_answer(
        bot, -100, answer, 42, lore=True)

    assert bot.calls
    assert all(call.get("parse_mode") is None for call in bot.calls)
    joined = "".join(call["text"] for call in bot.calls)
    for marker in ("**", "###", "---", "`"):
        assert marker not in joined
    assert "Итог за неделю" in joined and "Раздел" in joined
    # Plain delivery: no HTML tags/entities and no half-broken entity at a
    # chunk boundary.
    for call in bot.calls:
        payload = call["text"]
        assert "<b>" not in payload and "</b>" not in payload
        assert "&lt;" not in payload and "&gt;" not in payload
        assert "&amp;" not in payload


@pytest.mark.asyncio
async def test_non_lore_markdown_still_uses_html_channel():
    """The D1 fix is scoped to the long lore fallback: an ordinary non-lore
    answer keeps the existing structured HTML delivery."""
    bot = _ReportFakeBot()
    await DirectChatService._send_direct_answer(
        bot, -100, "**жирный** и `код`", 42, lore=False)

    assert len(bot.calls) == 1
    assert bot.calls[0]["parse_mode"] == "HTML"
    assert "<b>жирный</b>" in bot.calls[0]["text"]
    assert "<code>код</code>" in bot.calls[0]["text"]


# ── §14: метаданные покрытия — материал, не обязательный текст ─────────────

def test_coverage_metadata_is_reference_not_required_report():
    text = psb.HISTORY_COVERAGE_ASSEMBLY_BLOCK
    assert "не пересказывай их" in text
    assert "если человек не попросил именно такой отчёт" in text


# ── Owner amendment 2026-12-07 §4/§5: typed data, arbitrary bounds ─────────

@pytest.mark.asyncio
async def test_empty_topics_period_is_typed_insufficiency_not_a_stop(
        monkeypatch):
    """Empty registry for a representable year → typed empty data (+ bounds).

    The agentic contour decides how to continue; the tool itself must not
    report a successful empty catalogue as `ok`.
    """
    from services import memory_topics as mt

    async def fake_list(db, chat_id, *, period=None, limit=50, offset=0,
                        order="recent"):
        return {"status": "ok", "topics": []}

    monkeypatch.setattr(mt, "list_topics", fake_list)
    monkeypatch.setattr(mt, "flatten_metric_results", lambda payload: [])
    monkeypatch.setattr(mt, "jsonable", lambda payload: payload)

    ctx = ToolContext(-100, "что обсуждали за 2024")
    ctx.turn_as_of = _end_of_day(2024, 12, 31)
    ctx.history_sample = {
        "window_kind": "time_range",
        "window_from": _epoch(2024, 1, 1),
        "window_to": _end_of_day(2024, 12, 31),
    }
    out = await _FakeTopicsRouter()._query_chat_memory_topics(
        {"mode": "catalog"}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "unsupported"
    assert payload["reason"] == "registry_empty"
    assert payload["registry_status"] == "insufficient"
    assert payload["same_period_window"] == {
        "from_ts": _epoch(2024, 1, 1),
        "to_ts": _end_of_day(2024, 12, 31),
    }


def test_history_window_accepts_arbitrary_explicit_bounds():
    """Explicit since/until are not limited by the 31-day source segment.

    The model understands «полугодие»; code computes the exact bounds. The
    registry's YYYY/YYYY-MM format remains a source limitation, not the
    system-wide period limit.
    """
    from services import tool_router as tr

    now = _end_of_day(2024, 12, 31)
    window, reason = tr._history_parse_time_window(
        {"since": "2024-01-01T00:00:00Z",
         "until": "2024-06-30T23:59:59Z"},
        now=now)
    assert reason == ""
    assert window is not None
    assert window[1] - window[0] > 31 * 24 * 3600     # полугодие принято
    assert window[0] == _epoch(2024, 1, 1)

    # Duration form of the same period is not a product period limit either.
    wide, reason = tr._history_parse_time_window(
        {"last_seconds": 200 * 24 * 3600}, now=now)
    assert reason == "" and wide is not None
    assert wide[1] - wide[0] == 200 * 24 * 3600


def test_simple_period_recap_is_conversational_not_report():
    recap = _plan(response_act="summarization", structure="summary",
                  extent="auto")
    assert l1.plan_response_mode(recap) == "casual"
    hist = _plan(response_act="historical_recall", structure="answer",
                 extent="normal")
    assert l1.plan_response_mode(hist) == "casual"
    # Explicit detailed analysis/report is preserved (P15).
    detailed = _plan(response_act="summarization", structure="summary",
                     extent="detailed")
    assert l1.plan_response_mode(detailed) == "serious"
    report = _plan(response_act="research", structure="report",
                   extent="detailed")
    assert l1.plan_response_mode(report) == "deep_research"


def test_l1_planner_distinguishes_news_from_commands_and_counts():
    """P05/P06: the semantic plan carries the content-type/count contract (no
    word lists). own_claim_relevant gates the correction frame."""
    canon = chat_prompts.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert "own_claim_relevant" in canon
    assert "новость или анонс" in canon
    assert "команду, тест, задачу" in canon
    assert "Числовое ранжирование" in canon
    assert "качественный список тем без выдуманных" in canon


def test_writer_canon_keeps_material_attribution_and_subject():
    """P05/P06/P11/P13: Writer must not present commands as news, must use
    actual authors and resolve references from the conversation."""
    canon = chat_prompts.DIRECT_VERBALIZER_SYSTEM_PROMPT
    assert "МАТЕРИАЛ, АВТОР И ПРЕДМЕТ" in canon
    assert "новостей нет" in canon
    assert "качественный список без чисел" in canon
    assert "не приписывай все реплики одному человеку или боту" in canon
    assert "антецедент неоднозначен" in canon


def test_l1_planner_uses_history_span_for_detailed_history():
    """P06/P15: detailed history/statistics uses the existing history tool
    over the available span; per-topic ranking only with computed counts."""
    canon = chat_prompts.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert "get_recent_history по доступному историческому диапазону" in canon
    assert "не объявляй отсутствие" in canon
    assert "per-topic" in canon


def test_l1_planner_marks_past_recall_as_historical():
    """P10/P08: a request to recall/explain a past event/conflict is a
    historical_recall/summarization plan with memory_scope=historical, not a
    current shop/topic search."""
    canon = chat_prompts.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert "historical_recall или" in canon
    assert "memory_scope=historical" in canon
    assert "а не на текущие темы, услуги или магазин" in canon


def test_writer_forbids_count_table_without_counts():
    """P06: no «how many times» table when per-topic counts are absent."""
    canon = chat_prompts.DIRECT_VERBALIZER_SYSTEM_PROMPT
    assert "не оформляй таблицу с колонкой количества" in canon
    assert "Не пиши таблицу с числом повторений без чисел" in canon
    assert "не объявляй, что данных нет" in canon


def test_resolved_period_block_uses_message_time_and_chat_tz():
    """SEM-P0 live (P03): Writer gets ABSOLUTE bounds from the request and the
    message time/chat timezone, so a guessed year or narrowed window cannot
    substitute them."""
    from services.direct_chat_service import _resolved_period_block

    snap = SimpleNamespace(
        as_of_utc=datetime.datetime(2026, 12, 7, 12, 0, tzinfo=UTC),
        timezone="UTC")
    block = _resolved_period_block("что было за последние 7 дней", snap)
    assert "<Resolved_Period>" in block
    # 7 days back from 07.12.2026 12:00 UTC.
    assert "30.11.2026 12:00" in block
    assert "07.12.2026 12:00" in block
    assert "2025" not in block

    # A plain current-state question is not a period request.
    assert _resolved_period_block("как дела сегодня", snap) == ""


def test_resolved_period_block_uses_chat_timezone_boundaries():
    """Chat timezone changes the printed wall-clock bounds, not the request."""
    from services.direct_chat_service import _resolved_period_block

    snap = SimpleNamespace(
        as_of_utc=datetime.datetime(2026, 12, 7, 0, 0, tzinfo=UTC),
        timezone="Asia/Bishkek")           # UTC+6
    block = _resolved_period_block("что было за 1 день", snap)
    assert "Asia/Bishkek" in block
    assert "06.12.2026 06:00" in block
    assert "07.12.2026 06:00" in block



@pytest.mark.asyncio
async def test_rich_success_renders_markdown_instead_of_raw():
    """Rich success must deliver interpreted markup, not raw Markdown."""
    source = ("## Сводка\n\n"
              "| Тема | N |\n|---|---|\n| Новости | 5 |\n\n"
              "**жирный** и `код`")
    bot = _ReportFakeBot()
    await DirectChatService._send_direct_answer(
        bot, -100, source, 42, rich=True)

    assert bot.rich_calls
    call = bot.rich_calls[0]
    rich = call["rich"]
    # `content_format="html"` selects InputRichMessage(html=...), not markdown.
    assert getattr(rich, "html", None), rich
    payload = str(rich.html)
    for raw in ("|---|", "**", "##", "`"):
        assert raw not in payload, raw
    assert "<pre>" in payload
    assert "<b>" in payload
    assert "<code>" in payload
