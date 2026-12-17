# -*- coding: utf-8 -*-
"""FIX-CORRECTIVE-R1 (21.10.2026) — зона 1: DIRECT-L1 planner.

Директива владельца plans/features/owner-corrective-2026-10-21.md §1
(+ Addendum #3), диагноз direct-l1-rootcause-2026-10-21.md:

  * P1: правила 2-3 канона L1 получают ПОЗИТИВНЫЕ критерии react/silent
    (silent — полноценный и часто предпочтительный исход), без списков
    конкретных слов; правило 1 и force-контракт не тронуты;
  * лестница миграций признаёт прод-байты 2.58.106 (SHA256[:16]
    99a207313889711d) и ведёт их на новый канон;
  * P2: L1-контекст получает недавние ответы бота (существующая таблица
    bot_replies, то же окно recent_reply) — секция ОТВЕТЫ БОТА;
  * P3: allowed-набор реакций доезжает до планера одной строкой факта в
    существующем блоке УСЛОВИЯ.

Никаких новых подсистем/тумблеров/хардкодов реакций (запреты §1).

TEST-LIFECYCLE: REGRESSION owner=FIX-CORRECTIVE-R1/direct-l1 (43/43 reply)
"""
from __future__ import annotations

import asyncio
import hashlib
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from services import direct_l1 as _l1  # noqa: E402
from services import chat_prompts as cp  # noqa: E402
from services.chat_prompts import (  # noqa: E402
    DIRECT_L1_PLANNER_SYSTEM_PROMPT,
    PREV_DIRECT_L1_PLANNER_1021,
    _DIRECT_L1_PLANNER_BASE,
    _DIRECT_L1_PLANNER_RULES,
    _DIRECT_L1_PLANNER_RULES_PA5W2,
    _DIRECT_L1_PLANNER_RULES_R1028,
)
from services.direct_llm_react import ALLOWED_LLM_REACTIONS  # noqa: E402
from services.prompt_migrations import PROMPT_MIGRATIONS  # noqa: E402

#: Прод-байты 2.58.106 (direct-l1-rootcause §1: 2423 символа).
PROD_SHA16 = "99a207313889711d"


# ═══ P1: канон (правила 2-3) ════════════════════════════════════════════════

def _flatten(text: str) -> str:
    """Канон в одну строку (проверки смысла, не переносов)."""
    return " ".join(text.split())


def test_l1_rules_positive_criteria_present():
    """Правила 2-3: позитивные критерии react/silent вместо «только когда»."""
    # POST-ASAP5 W2: активные правила — ред. PA5W2 (правило 4 + поиск);
    # критерии 2-3 прежние.
    rules = _DIRECT_L1_PLANNER_RULES_PA5W2
    flat = _flatten(rules)
    assert "только когда уместнее эмодзи-реакция" not in flat
    assert "только когда лучшее решение" not in flat
    # react: смысловые критерии без списков конкретных слов
    assert ("когда смысл лучше передаёт эмодзи-реакция, чем текст" in flat)
    assert "смех" in flat and "согласие" in flat
    # silent: полноценный и часто предпочтительный исход + критерии владельца
    assert ("полноценное и часто предпочтительное действие, а не отказ "
            "и не ошибка" in flat)
    for criterion in ("бессмысленным повторением",
                      "навязчивым продолжением",
                      "ненужным пояснением",
                      "вмешательством ради вмешательства"):
        assert criterion in flat, criterion
    # типичный случай из диагноза: участник лишь отреагировал на ответ бота
    assert "лишь отреагировал" in flat
    # force-контракт не задет: правило 1 байт-в-байт прежнее, схема целая
    assert "Короткая\n   реплика вроде «а этот?»" in rules
    # ASAP 2 (§4.1 asap2 source): канон = база + контракт уточнений + правила
    # SPEECH-CANON R3b: + узкое усиление продолжения (текст §4.1 цел)
    # POST-ASAP5 W1: + секция «ИЗМЕНЕНИЕ ЗАДАЧИ И ВОЗРАЖЕНИЯ» (§3/§7)
    # POST-ASAP5 W2: правило 4 — семантика своевременного поиска (§5)
    from services.chat_prompts import (_DIRECT_L1_CLARIFICATION_CONTRACT,
                                       _DIRECT_L1_CONTINUATION_R3B,
                                       _DIRECT_L1_INTENT_UPDATE_PA5,
                                       _DIRECT_L1_PLANNER_BASE_R3)
    new_canon = (_DIRECT_L1_PLANNER_BASE_R3
                 + _DIRECT_L1_CLARIFICATION_CONTRACT
                 + _DIRECT_L1_CONTINUATION_R3B
                 + _DIRECT_L1_INTENT_UPDATE_PA5
                 + _DIRECT_L1_PLANNER_RULES_PA5W2)
    # ASAP-EVIDENCE-ROUTING-01 v3 (волна 5): активный канон = эти байты
    # (с optional-полем external_claims в схеме) + секция «ВНЕШНИЕ
    # УТВЕРЖДЕНИЯ»; правила и тексты владельца не переписаны.
    w2_canon = new_canon.replace(
        ' "confidence": 0.0,\n "future_intent": null}',
        ' "confidence": 0.0,\n "future_intent": null,\n'
        ' "external_claims": [],\n'
        ' "recheck": false}', 1)
    from services.chat_prompts import _DIRECT_L1_EXTERNAL_CLAIMS_EVR1
    from services.chat_prompts import _DIRECT_L1_TWO_PHASE_EVR2
    from services.chat_prompts import _DIRECT_L1_DECISION_PROFILE_EVR3
    from services.chat_prompts import _DIRECT_L1_SEARCH_AXIS_EVR4
    from services.chat_prompts import _DIRECT_L1_SOURCE_FACTS_EVR5
    from services.chat_prompts import _DIRECT_L1_MEMORY_SCOPE_EVR6
    # ASAP-FC-VOICE-01 / B: + одно правило статуса секции [ПРОФИЛЬ РЕШЕНИЙ].
    # UNIFIED-REPLY UR-06/UR-03: + ось поиска (суффикс) и две строки схемы.
    # RLR-03.3: + поле preserve_source_facts (суффикс) и строка схемы.
    # VMQ-MEM-TIME (§2): + поле memory_scope (суффикс) и строка схемы.
    evr5_canon = (
        (w2_canon + _DIRECT_L1_EXTERNAL_CLAIMS_EVR1
         + _DIRECT_L1_TWO_PHASE_EVR2
         + _DIRECT_L1_DECISION_PROFILE_EVR3).replace(
            ' "recheck": false}',
            ' "recheck": false,\n'
            ' "knowledge_origin": "",\n'
            ' "search_intent": ""}', 1)
        + _DIRECT_L1_SEARCH_AXIS_EVR4).replace(
            ' "search_intent": ""}',
            ' "search_intent": "",\n'
            ' "preserve_source_facts": false}', 1) \
        + _DIRECT_L1_SOURCE_FACTS_EVR5
    # VMQ-MEM-TIME (§2): + поле memory_scope (суффикс) и строка схемы;
    # P0-GOAL-MEDIA (25.11.2026): + редакция правил P0GM (правило 7:
    # конечный результат vs материал), поле final_goal и абзацы цели/медиа.
    evr6_canon = evr5_canon.replace(
        ' "preserve_source_facts": false}',
        ' "preserve_source_facts": false,\n'
        ' "memory_scope": "auto"}', 1) \
        + _DIRECT_L1_MEMORY_SCOPE_EVR6
    assert cp.PREV_DIRECT_L1_PLANNER_EVR6 == evr6_canon
    # P0-GOAL-MEDIA: активные байты = EVR6 + редакция правил P0GM + final_goal
    # и абзацы цели/медиа (слепок PREV_DIRECT_L1_PLANNER_P0GM).
    # P0T-REPLY-01 (28.11.2026): активный канон = P0GM с РОВНО одной заменой
    # секции участия R3 → R4; реконструкция обязана включать эту замену, иначе
    # пин валидирует байты прода 2.58.273, а не активный канон.
    p0gm_canon = (
        evr6_canon
        .replace(cp._DIRECT_L1_PLANNER_RULES_PA5W2,
                 cp._DIRECT_L1_PLANNER_RULES_P0GM)
        .replace(' "memory_scope": "auto"}',
                 ' "memory_scope": "auto",\n "final_goal": ""}', 1)
        + cp._DIRECT_L1_FINAL_GOAL_P0GM
        + cp._DIRECT_L1_MEDIA_ACTIONS_P0GM)
    assert cp.PREV_DIRECT_L1_PLANNER_P0GM == p0gm_canon
    assert cp.PREV_DIRECT_L1_PLANNER_SC0 == p0gm_canon.replace(
        cp._DIRECT_L1_PARTICIPATION_R3, cp._DIRECT_L1_PARTICIPATION_R4)
    assert cp.PREV_DIRECT_L1_PLANNER_SC13 == \
        cp.PREV_DIRECT_L1_PLANNER_SC0.replace(
            cp._DIRECT_L1_PLANNER_RULES_P0GM,
            cp._DIRECT_L1_PLANNER_RULES_SC12).replace(
            ' "final_goal": ""}',
            ' "final_goal": "",\n'
            ' "delivery_shape": "single|multi",\n'
            ' "reply_to_part": "first|each"}', 1) \
        + cp._DIRECT_L1_DELIVERY_SHAPE
    sc17 = (cp.PREV_DIRECT_L1_PLANNER_SC16.replace(
        cp._DIRECT_L1_SERVICE_PARAMS_SCHEMA_OLD,
        cp._DIRECT_L1_SERVICE_PARAMS_SCHEMA_NEW, 1)
        .replace(cp._DIRECT_L1_SERVICE_ID_SCOPE_OLD,
                 cp._DIRECT_L1_SERVICE_ID_SCOPE_NEW, 1)
        + cp._DIRECT_L1_SERVICE_PARAMS)
    assert cp.PREV_DIRECT_L1_PLANNER_SC17 == sc17
    sc18 = (sc17.replace(cp._DIRECT_L1_REFERENCE_SCHEMA_OLD,
                         cp._DIRECT_L1_REFERENCE_SCHEMA_NEW, 1)
            + cp._DIRECT_L1_REFERENCE_COUNTERS_SC17)
    assert cp.PREV_DIRECT_L1_PLANNER_SC18 == sc18
    sc19 = (sc18.replace(cp._DIRECT_L1_RELATION_SCHEMA_OLD,
                         cp._DIRECT_L1_RELATION_SCHEMA_NEW, 1)
            + cp._DIRECT_L1_SERVICE_RELATION)
    assert cp.PREV_DIRECT_L1_PLANNER_SC19 == sc19
    old_active = sc19 + cp.PREV_DIRECT_L1_SELF_MENTION_RELATION
    assert cp.PREV_DIRECT_L1_PLANNER_JUDGMENT_01 == old_active
    assert DIRECT_L1_PLANNER_SYSTEM_PROMPT == \
        cp._strip_artificial_goal_caps(old_active.replace(
            cp.PREV_DIRECT_L1_SELF_MENTION_RELATION,
            cp._DIRECT_L1_ORDINARY_RELATION, 1).replace(
            cp._DIRECT_L1_INTENT_UPDATE_PA5,
            cp._DIRECT_L1_INTENT_UPDATE_PA5_JUDGMENT_01, 1))
    assert '"action": "reply|react|silent"' in new_canon


def test_l1_rules_no_hardcoded_word_lists():
    """Запрет §1: в правилах нет хардкода конкретных слов-триггеров."""
    rules = DIRECT_L1_PLANNER_SYSTEM_PROMPT
    for banned in ("«лол»", "«ахах", "«ок»", "лол,", "ахахаха"):
        assert banned not in rules, banned


def test_l1_rule1_and_schema_byte_preserved():
    """Правило 1 и правила 5-7 не менялись (force/D14 контракты целы).
    ASAP 2 (§4.1 asap2 source): дельта активных правил против замороженных
    W1 — правило 5 (отсылка к контракту уточнений).
    POST-ASAP5 W2 (§5): единственная дельта ред. PA5W2 против активных
    ред.4 — правило 4 (семантика своевременного поиска)."""
    from services.chat_prompts import _DIRECT_L1_PLANNER_RULES_W1
    old_rules = _DIRECT_L1_PLANNER_RULES_R1028
    new_rules = _DIRECT_L1_PLANNER_RULES_PA5W2
    old_r1 = old_rules.split("2. action=react")[0]
    new_r1 = new_rules.split("2. action=react")[0]
    assert old_r1 == new_r1
    # правило 4: W2-редакция — прежний текст + семантика поиска, без
    # изменений прежних байт
    prev_rules = _DIRECT_L1_PLANNER_RULES
    old_r4 = prev_rules.split("4. capabilities_needed")[1].split(
        "5. needs_clarification")[0]
    new_r4 = new_rules.split("4. capabilities_needed")[1].split(
        "5. needs_clarification")[0]
    assert new_r4.startswith(old_r4.strip("\n"))
    assert "Запрашивай поиск (web_search)" in new_r4
    assert "Запрашивай поиск" not in old_r4
    # хвост после правила 5 — правило 6 и дисциплина JSON байт-в-байт
    # (P0-CORRECTIVE заменил правило 7 смысловым критерием маршрутизации,
    # поэтому JSON-строка сдвинулась на номер 9; её текст не менялся)
    old_head = old_rules.split("6. confidence")[1].split("7. В ответе")[0]
    new_head = new_rules.split("6. confidence")[1].split(
        "7. Сначала определи")[0]
    assert old_head == new_head
    assert new_rules.split("9. В ответе")[1] == old_rules.split("7. В ответе")[1]
    # правило 5: единственная дельта против замороженных правил W1 —
    # отсылка к контракту; capability-запрет уточнения сохранён
    w1_r5 = _DIRECT_L1_PLANNER_RULES_W1.split(
        "5. needs_clarification")[1].split("6. confidence")[0]
    new_r5 = new_rules.split("5. needs_clarification")[1].split(
        "6. confidence")[0]
    assert new_r5 != w1_r5
    assert "«УТОЧНЕНИЯ" in new_r5 and "выше" in new_r5
    assert "не выбирай capabilities" in new_r5


# ═══ лестница миграций ══════════════════════════════════════════════════════

def test_l1_prev_snapshot_is_exact_prod_bytes():
    """Прод-канон 2.58.106 признан байт-в-байт (ADR-1013-3 слепок).
    L1D (22.10.2026): активная база заменена каноном с формой участия —
    слепок 1021 собирается из замороженной базы R1022 (байты те же)."""
    from services.chat_prompts import _DIRECT_L1_PLANNER_BASE_R1022
    assert PREV_DIRECT_L1_PLANNER_1021 == (
        _DIRECT_L1_PLANNER_BASE_R1022 + _DIRECT_L1_PLANNER_RULES_R1028)
    assert len(PREV_DIRECT_L1_PLANNER_1021) == 2423
    assert hashlib.sha256(
        PREV_DIRECT_L1_PLANNER_1021.encode("utf-8")).hexdigest()[:16] == \
        PROD_SHA16
    assert PREV_DIRECT_L1_PLANNER_1021 != DIRECT_L1_PLANNER_SYSTEM_PROMPT


def test_l1_migration_ladder_recognizes_prod_value():
    """Ступени ключа: база (без правил) и полный прод-канон → новый канон."""
    steps = PROMPT_MIGRATIONS["prompts.direct_l1_planner_system_prompt"]
    targets = {src: dst for src, dst in steps}
    assert targets[PREV_DIRECT_L1_PLANNER_1021] == \
        DIRECT_L1_PLANNER_SYSTEM_PROMPT
    from services.chat_prompts import PREV_DIRECT_L1_PLANNER_BASE
    assert targets[PREV_DIRECT_L1_PLANNER_BASE] == \
        DIRECT_L1_PLANNER_SYSTEM_PROMPT
    # идемпотентность: новый канон не совпадает ни с одной ступенью-источником
    assert DIRECT_L1_PLANNER_SYSTEM_PROMPT not in targets


# ═══ P2: контекст планера (ответы бота) ═════════════════════════════════════

def test_autonomous_line_names_bot_replies_and_equal_outcomes():
    assert "ОТВЕТЫ БОТА" in _l1.AUTONOMOUS_LINE
    assert "равноправные исходы" in _l1.AUTONOMOUS_LINE
    # P0 (26.11.2026): строка «текстовый ответ обязателен» удалена — команда
    # «бот» не форсирует формат действия L1.
    assert not hasattr(_l1, "FORCE_LINE")


def test_build_l1_context_includes_bot_replies_section():
    ctx = _l1.build_l1_context(
        query="лол",
        bot_replies=("Типичный ремонт: план на час, разобран весь санузел.",),
        force_line=_l1.AUTONOMOUS_LINE)
    assert _l1.BOT_REPLIES_SECTION in ctx
    assert "Типичный ремонт" in ctx


def test_build_l1_context_bot_replies_no_hidden_caps():
    # SXR-C3-02: the old blind 400-char per-line clip lost the middle of the
    # previous bot reply the plan may need to argue with. The caller decides
    # how many replies to hand over (production uses _recent_bot_replies
    # limit), so there is no second hidden count slice in build_l1_context and
    # no head-only truncation. Only the package budget in `_cap_context` bounds
    # the whole pack (and it marks real clipping).
    lines = tuple(f"ответ-{i} " + "x" * 600 + f" <END{i}>" for i in range(5))
    ctx = _l1.build_l1_context(query="?", bot_replies=lines)
    section = ctx.split(f"[{_l1.BOT_REPLIES_SECTION}]")[1]
    section = section.split("\n\n[")[0]
    body_lines = section.splitlines()[1:]          # без заголовка секции
    assert len(body_lines) == 5                    # caller-controlled, no [:3]
    # No silent head-only truncation: the tail of every reply survives.
    assert all(len(ln) > _l1.L1_REPLY_BLOCK_CHARS for ln in body_lines)
    assert all(f"<END{i}>" in line for i, line in enumerate(body_lines))


def test_build_l1_context_without_bot_replies_no_section():
    ctx = _l1.build_l1_context(query="привет", bot_replies=())
    assert _l1.BOT_REPLIES_SECTION not in ctx
    ctx_dirty = _l1.build_l1_context(query="привет",
                                     bot_replies=("", "   "))
    assert _l1.BOT_REPLIES_SECTION not in ctx_dirty


# ═══ P2/P3: факты в УСЛОВИЯХ (композиция вызывающего) ═══════════════════════

def test_conditions_line_composes_recent_and_reactions():
    """УСЛОВИЯ = autonomous/force + recent-факт + allowed-реакции."""
    parts = [_l1.AUTONOMOUS_LINE,
             "бот недавно сам отвечал в этом чате",
             "разрешённые реакции: " + " ".join(ALLOWED_LLM_REACTIONS)]
    ctx = _l1.build_l1_context(query="лол", force_line="; ".join(parts))
    conditions = ctx.split("[УСЛОВИЯ]")[1].split("\n\n[")[0].strip()
    assert _l1.AUTONOMOUS_LINE in conditions
    assert "бот недавно сам отвечал" in conditions
    for emoji in ALLOWED_LLM_REACTIONS:
        assert emoji in conditions


def test_allowed_reactions_set_is_the_existing_constant():
    """Набор = существующий ALLOWED_LLM_REACTIONS (без новых реакций)."""
    assert ALLOWED_LLM_REACTIONS == (
        "😂", "🤣", "👍", "👌", "❤️", "🔥", "🤨", "🤔", "💀", "🤡")


# ═══ сервис: чтение bot_replies (fail-open, то же окно) ═════════════════════

class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    async def fetchall(self):
        return self._rows


class _FakeDb:
    def __init__(self, rows=None, fail=False):
        self.rows = rows or []
        self.fail = fail
        self.seen = None
        self.db = self          # сервис читает self.db.db.execute(...)

    async def execute(self, sql, params):
        self.seen = (sql, params)
        if self.fail:
            raise RuntimeError("db down")
        return _FakeCursor(self.rows)


class _FakeRow:
    def __init__(self, text):
        self._text = text

    def __getitem__(self, key):
        return self._text if key == "text" else None


class _ServiceStub:
    """Только _recent_bot_replies (MRO-проверка логики чтения)."""
    from services.direct_chat_service import DirectChatService as _DCS  # noqa

    _recent_bot_replies = _DCS._recent_bot_replies
    _bot_output_history_window = getattr(
        _DCS, "_bot_output_history_window", None)

    def __init__(self, db):
        self.db = db


def test_recent_bot_replies_reads_window_ordered_fail_open():
    # BOT-REPLIES-CAP-01: no artificial count cap in the REAL read — the query
    # is bounded only by the relevant time window; the package token budget is
    # the delivery bound.
    db = _FakeDb([_FakeRow("старее"), _FakeRow("свежий")])
    svc = _ServiceStub(db)
    out = asyncio.run(svc._recent_bot_replies(777))
    assert out == ("старее", "свежий")
    sql, params = db.seen
    assert "FROM bot_replies" in sql and "last_used_at > ?" in sql
    assert "LIMIT" not in sql.upper()
    assert params[0] == 777
    from services.direct_chat_service import bot_replied_recently_window_seconds
    assert params[1] == pytest.approx(
        time.time() - bot_replied_recently_window_seconds(), abs=60)
    # пусто/мусор отфильтрованы; fail-open → ()
    assert asyncio.run(_ServiceStub(_FakeDb([]))._recent_bot_replies(1)) == ()
    assert asyncio.run(
        _ServiceStub(_FakeDb([_FakeRow("  ")]))._recent_bot_replies(1)) == ()
    assert asyncio.run(
        _ServiceStub(_FakeDb(fail=True))._recent_bot_replies(1)) == ()


@pytest.mark.asyncio
async def test_recent_bot_replies_full_window_reaches_l1_planning_context(
        tmp_path):
    """BOT-REPLIES-CAP-01 real path: the production reader returns every reply
    inside the relevant window (not 3), and the same `build_l1_context` used by
    `_plan_direct_l1` carries an important reference from an EARLY reply when
    the L1 budget is sufficient."""
    from services import direct_l1 as l1
    from services.database import DatabaseService

    db = DatabaseService(str(tmp_path / "bot_replies_full.db"))
    await db.initialize()
    try:
        now = time.time()
        texts = [
            "обещал скинуть отчёт 24-го — не забудь",   # early, important
            "промежуточная реплика один",
            "промежуточная реплика два",
            "промежуточная реплика три",
            "финальная реплика",
        ]
        for i, text in enumerate(texts):
            await db.db.execute(
                "INSERT OR REPLACE INTO bot_replies "
                "(chat_id, tg_message_id, text, last_used_at) "
                "VALUES (?,?,?,?)",
                (-100777, 900 + i, text, now - (len(texts) - i)))
        await db.db.commit()

        out = await _ServiceStub(db)._recent_bot_replies(-100777)
        assert len(out) == 5                    # no limit=3 in the real read
        assert out[0].startswith("обещал скинуть отчёт")
        assert out[-1] == "финальная реплика"

        context = l1.build_l1_context(
            query="напомни, что ты обещал", bot_replies=out,
            budget_tokens=100_000)
        assert l1.BOT_REPLIES_SECTION in context
        # The early important reference survives with a sufficient window.
        assert "обещал скинуть отчёт 24-го" in context
        for text in texts:
            assert text in context
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_bot_output_window_survives_revision_group_at_page_boundary(
        tmp_path):
    """R4-1: exhaustion must follow the RAW page, not the deduplicated page.

    250 distinct delivered rows + revision 2 of the earliest at the same
    sent_at; the first raw 200 contains a duplicate/revision, so the old
    dedup-count termination returned 199/250. The raw keyset reader returns
    the full window and the latest revision wins."""
    from services.database import DatabaseService

    chat = -100777
    db = DatabaseService(str(tmp_path / "revision_boundary.db"))
    await db.initialize()
    try:
        now = int(time.time())
        for i in range(250):
            await db.record_bot_output(
                chat_id=chat, tg_message_id=5000 + i, sent_at=now - 250 + i,
                output_kind="direct_reply", content_text=f"ответ {i}",
                delivery_status="delivered", revision_no=1,
                created_at=now - 250 + i)
        await db.record_bot_output(
            chat_id=chat, tg_message_id=5000, sent_at=now - 250,
            output_kind="direct_reply", content_text="исправленный ранний",
            delivery_status="delivered", revision_no=2,
            created_at=now - 249)
        out = await _ServiceStub(db)._recent_bot_replies(chat)
        assert len(out) == 250
        assert "ответ 249" in out
        assert "исправленный ранний" in out
        assert "ответ 0" not in out          # latest revision wins
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_bot_output_window_same_second_beyond_one_page(tmp_path):
    """R4-1: same-second groups larger than a page must not stop the reader;
    keyset is on (sent_at, output_id), so later rows are still read."""
    from services.database import DatabaseService

    chat = -100777
    db = DatabaseService(str(tmp_path / "same_second.db"))
    await db.initialize()
    try:
        now = int(time.time())
        for i in range(250):
            await db.record_bot_output(
                chat_id=chat, tg_message_id=6000 + i, sent_at=now - 100,
                output_kind="direct_reply", content_text=f"группа {i}",
                delivery_status="delivered", created_at=now - 100)
        for i in range(100):
            await db.record_bot_output(
                chat_id=chat, tg_message_id=7000 + i, sent_at=now - 50,
                output_kind="direct_reply", content_text=f"позже {i}",
                delivery_status="delivered", created_at=now - 50)
        out = await _ServiceStub(db)._recent_bot_replies(chat)
        assert len(out) == 350
        assert "группа 0" in out and "группа 249" in out
        assert "позже 99" in out
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_cache_does_not_resurrect_non_delivered_ledger(
        tmp_path, monkeypatch):
    """R4-2: any authoritative latest ledger row suppresses the cache for the
    same tg key, including failed/retracted; only gate OFF/pre-ledger legacy
    cache remains valid."""
    from services import bot_output_ledger as ledger
    from services.database import DatabaseService

    chat = -100777
    db = DatabaseService(str(tmp_path / "negative_control.db"))
    await db.initialize()
    try:
        now = int(time.time())
        await db.record_bot_output(
            chat_id=chat, tg_message_id=42, sent_at=now - 10,
            output_kind="direct_reply", content_text="failed-output",
            delivery_status="failed", created_at=now - 10)
        await db.upsert_bot_reply(chat, 42, "cache-text", float(now - 10))
        # Latest revision non-delivered also suppresses an older cache row.
        await db.record_bot_output(
            chat_id=chat, tg_message_id=43, sent_at=now - 9,
            output_kind="direct_reply", content_text="старый",
            delivery_status="delivered", revision_no=1,
            created_at=now - 9)
        await db.record_bot_output(
            chat_id=chat, tg_message_id=43, sent_at=now - 9,
            output_kind="direct_reply", content_text="retracted",
            delivery_status="failed", revision_no=2, created_at=now - 8)
        await db.upsert_bot_reply(chat, 43, "старый", float(now - 9))

        out = await _ServiceStub(db)._recent_bot_replies(chat)
        assert "cache-text" not in out and "failed-output" not in out
        assert "старый" not in out and "retracted" not in out

        # Gate OFF / pre-ledger: cache is the valid legacy source.
        monkeypatch.setattr(ledger, "ledger_enabled", lambda: False)
        legacy = await _ServiceStub(db)._recent_bot_replies(chat)
        assert "cache-text" in legacy and "старый" in legacy
    finally:
        await db.close()


class _FaultConn:
    def __init__(self, real, *, fail_after: int = 1):
        self._real = real
        self._fail_after = int(fail_after)
        self._calls = 0

    async def execute(self, sql, params):
        if "mca_bot_outputs" in str(sql):
            self._calls += 1
            if self._calls > self._fail_after:
                raise RuntimeError("ledger read boom")
        return await self._real.execute(sql, params)


class _FaultDb:
    """Real DatabaseService with a fault injected into the ledger reader."""

    def __init__(self, real, *, fail_after: int = 1):
        self._real = real
        self.db = _FaultConn(real.db, fail_after=fail_after)
        self._page_calls = 0

    async def list_bot_outputs_between(self, *args, **kwargs):
        # Also faults the pre-R4 `list_bot_output_history` path (it swallows
        # this error on the parent, which is exactly the R4-3 defect).
        self._page_calls += 1
        if self._page_calls > 1:
            raise RuntimeError("ledger read boom")
        return await self._real.list_bot_outputs_between(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._real, name)


@pytest.mark.asyncio
async def test_ledger_midpage_fault_is_typed_partial_not_complete(tmp_path):
    """R4-3: first page 200, second ledger read raises. The reader must not
    return 200/250 as a complete history: it returns the read prefix as an
    explicitly partial result, and the L1 context carries the typed marker."""
    from services import direct_l1 as l1
    from services.database import DatabaseService

    chat = -100777
    db = DatabaseService(str(tmp_path / "midpage_fault.db"))
    await db.initialize()
    try:
        now = int(time.time())
        for i in range(250):
            await db.record_bot_output(
                chat_id=chat, tg_message_id=8000 + i, sent_at=now - 250 + i,
                output_kind="direct_reply", content_text=f"ответ {i}",
                delivery_status="delivered", created_at=now - 250 + i)
        status: dict = {}
        out = await _ServiceStub(_FaultDb(db))._recent_bot_replies(
            chat, status_out=status)
        assert status["partial"] is True
        assert status["ledger_status"] == "error"
        assert status["reason"] == "ledger_read_failed"
        assert len(out) == 200               # read prefix, not 250
        assert "ответ 199" in out
        assert "ответ 249" not in out
        ctx = l1.build_l1_context(
            query="напомни, что ты обещал", bot_replies=out,
            bot_replies_partial=True,
            bot_replies_reason=status["reason"],
            budget_tokens=200_000)
        assert l1.BOT_REPLIES_PARTIAL_SECTION in ctx
        assert "ledger read error" in ctx
        assert "неполная" in ctx
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_recent_bot_replies_initiative_scope_uses_durable_window(
        tmp_path):
    """The initiative caller passes its own context window; the durable
    recovery obeys that window and chat scope (no cross-chat leak)."""
    from services.database import DatabaseService

    chat = -100777
    other = -100888
    db = DatabaseService(str(tmp_path / "initiative_scope.db"))
    await db.initialize()
    try:
        now = int(time.time())
        await db.record_bot_output(
            chat_id=chat, tg_message_id=1, sent_at=now - 100,
            output_kind="direct_reply", content_text="ответ в окне",
            delivery_status="delivered", created_at=now - 100)
        await db.record_bot_output(
            chat_id=chat, tg_message_id=2, sent_at=now - 5000,
            output_kind="direct_reply", content_text="ответ вне окна",
            delivery_status="delivered", created_at=now - 5000)
        await db.record_bot_output(
            chat_id=other, tg_message_id=3, sent_at=now - 100,
            output_kind="direct_reply", content_text="чужой чат",
            delivery_status="delivered", created_at=now - 100)
        out = await _ServiceStub(db)._recent_bot_replies(
            chat, window_seconds=3600)
        assert out == ("ответ в окне",)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_recent_bot_replies_recovers_durable_history_and_anchor(
        tmp_path):
    """BOT-REPLIES-CACHE-01: the TTL/LRU cache is only an optimization. A
    delivered promise evicted from `bot_replies` (LRU top-200) is still read
    from the durable ledger; a reply anchored to the bot's message older than
    both the 600 s window and the cache TTL is recovered by address; another
    chat does not leak."""
    from services.database import DatabaseService

    chat = -100777
    other = -100888
    db = DatabaseService(str(tmp_path / "bot_outputs.db"))
    await db.initialize()
    try:
        now = int(time.time())
        window_texts = [f"ответ в окне {i}" for i in range(250)]
        window_texts[0] = "обещал скинуть отчёт 24-го — не забудь"
        anchor_tg = 424242
        anchor_text = "давнее обещание: пришлю доступ к стенду"
        # Durable ledger: 250 delivered outputs in the 600 s window + an
        # anchored reply older than 600 s and older than the cache TTL.
        for i, text in enumerate(window_texts):
            await db.record_bot_output(
                chat_id=chat, tg_message_id=9000 + i,
                sent_at=now - (250 - i), output_kind="direct_reply",
                content_text=text, delivery_status="delivered",
                created_at=now - (250 - i))
        await db.record_bot_output(
            chat_id=chat, tg_message_id=anchor_tg, sent_at=now - 4000,
            output_kind="direct_reply", content_text=anchor_text,
            delivery_status="delivered", created_at=now - 4000)
        await db.record_bot_output(
            chat_id=other, tg_message_id=777, sent_at=now - 10,
            output_kind="direct_reply", content_text="чужой чат",
            delivery_status="delivered", created_at=now - 10)
        # Cache: writing all 250 through the existing LRU cap drops the
        # eldest 50, including the important promise.
        for i, text in enumerate(window_texts):
            await db.upsert_bot_reply(
                chat, 9000 + i, text, float(now - (250 - i)))

        out = await _ServiceStub(db)._recent_bot_replies(
            chat, anchor_tg_message_id=anchor_tg)
        assert any("обещал скинуть отчёт 24-го" in text for text in out)
        assert anchor_text in out
        assert "чужой чат" not in out
        # 250 in-window + 1 anchored outside the window; cache rows dedup.
        assert len(out) == 251
        # Chronological: the anchored 4000 s reply is oldest.
        assert out[0] == anchor_text
        assert out[1].startswith("обещал скинуть отчёт")

        # REAL planning payload: the same reader output reaches
        # `build_l1_context` used by `_plan_direct_l1` (not an injected list).
        from services import direct_l1 as l1
        payload = l1.build_l1_context(
            query="напомни, что ты обещал", bot_replies=out,
            budget_tokens=200_000)
        assert "обещал скинуть отчёт 24-го" in payload
        assert anchor_text in payload
    finally:
        await db.close()
