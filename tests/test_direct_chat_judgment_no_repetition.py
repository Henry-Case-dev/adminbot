# -*- coding: utf-8 -*-
"""DIRECT-CHAT-SEMANTIC / UNIFIED-REPLY — самостоятельное суждение и
продолжение собственной мысли (owner 2026-12-09).

Проверяет фактическую доставку новой редакции в существующие носители:
* ``WRITER_FOCUS_DIRECTIVE_TEXT`` — единственный носитель plan-блок L2;
  прежняя редакция не подключена одновременно; тот же блок используют
  обычный Direct и Initiative;
* новый абзац секции «ИЗМЕНЕНИЕ ЗАДАЧИ И ВОЗРАЖЕНИЯ» — в эффективном
  каноне L1, прежний активный снимок сохранён;
* DELTA-DEPTH не изменён;
* собственный предыдущий доставленный ответ доходит и до L1
  («ОТВЕТЫ БОТА»), и до Writer-контекста (bot_statement) из того же
  durable ledger, без второй памяти.

TEST-LIFECYCLE: REGRESSION owner=DIRECT-CHAT-SEMANTIC/UNIFIED-REPLY
"""
from __future__ import annotations

import time

import pytest

from services import chat_prompts as cp
from services import direct_context_composer as comp
from services import direct_l1 as l1
from services import prompt_style_blocks as psb
from services.database import DatabaseService
from services.direct_chat_service import DirectChatService
from services.summary_aliases import AliasResolver
from tests.test_direct_chat import FakeLLM, FakeMemory

CHAT = -100777000111
BOT_UID = 700000009


def _plan(**kwargs) -> l1.L1Plan:
    base = dict(action="reply", response_act="answer", extent="compact",
                structure="chat", delivery_hint="plain")
    base.update(kwargs)
    plan = l1.normalize_l1_plan(base)
    assert plan is not None
    return plan


def _block(plan: l1.L1Plan, **kwargs) -> str:
    return l1.build_l2_plan_block(plan, **kwargs)


# ── носитель фокуса: новая редакция, без старой ──────────────────────────────

def test_new_focus_directive_rides_plan_block_once_old_not_connected():
    plan = _plan()
    block = _block(plan)
    assert block.count(psb.WRITER_FOCUS_DIRECTIVE_TEXT) == 1
    assert psb.PREV_WRITER_FOCUS_DIRECTIVE_TEXT not in block
    assert ("фокус ответа: " + psb.WRITER_FOCUS_DIRECTIVE_TEXT) in block
    # Новая редакция не дублируется в канонах/слоях-соседях.
    focus = psb.WRITER_FOCUS_DIRECTIVE_TEXT
    assert focus not in cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert focus not in cp.DIRECT_VERBALIZER_SYSTEM_PROMPT
    assert focus not in cp.PERSONALITY_CORE_FULL_TEXT
    assert focus not in cp.PERSONALITY_CORE_COMPACT_TEXT
    for mode in (psb.MODE_CASUAL_BLOCK, psb.MODE_SERIOUS_BLOCK,
                 psb.MODE_DEEP_RESEARCH_BLOCK, psb.NO_META_STRUCTURE_TEXT,
                 psb.NO_META_CLOSING_TEXT):
        assert focus not in mode


def test_new_focus_available_to_direct_and_initiative_plan_block():
    """Оба пути используют один build_l2_plan_block; delivery-контекст не
    отменяет фокус."""
    for extra in ({}, {"include_delivery": True},
                  {"include_analysis": True, "include_delta": True}):
        plan = _plan()
        block = _block(plan, **extra)
        assert block.count(psb.WRITER_FOCUS_DIRECTIVE_TEXT) == 1


def test_old_focus_edition_is_frozen_history_only():
    old = psb.PREV_WRITER_FOCUS_DIRECTIVE_TEXT
    assert old.startswith("Спорь и шути свободно")
    assert old != psb.WRITER_FOCUS_DIRECTIVE_TEXT
    assert old not in cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert old not in cp.DIRECT_VERBALIZER_SYSTEM_PROMPT


# ── DELTA-DEPTH не изменён ──────────────────────────────────────────────────

def test_delta_depth_conditions_unchanged():
    research = _plan(response_act="research", extent="normal",
                     structure="answer")
    assert l1.delta_instruction_needed(research) is True
    assert l1.analysis_directive_needed(research) is True
    block = _block(research, include_delta=True,
                   include_analysis=True)
    assert block.count(psb.DELTA_READY_INSTRUCTION_TEXT) == 1
    assert block.count(psb.DELTA_SUBSTANCE_TEXT) == 1

    casual = _plan(response_act="answer", extent="compact",
                   structure="chat")
    assert l1.delta_instruction_needed(casual) is False
    casual_block = _block(casual)
    assert psb.DELTA_READY_INSTRUCTION_TEXT not in casual_block
    assert psb.DELTA_SUBSTANCE_TEXT not in casual_block


# ── L1: новая редакция в эффективном каноне, история цела ───────────────────

def test_effective_l1_canon_has_new_section_old_edition_only_in_snapshot():
    canon = cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    new = cp._DIRECT_L1_INTENT_UPDATE_PA5_JUDGMENT_01
    old = cp._DIRECT_L1_INTENT_UPDATE_PA5
    assert canon.count(new) == 1
    assert canon.count(old) == 0
    assert "Просьба высказать мнение или оценить ситуацию не является " \
        "просьбой пересказать чужие утверждения" in canon
    assert "Не назначай повтор прежнего ответа" in canon
    assert "disagreement выбирай только тогда, когда сообщение действительно " \
        "оспаривает" in canon
    # Прежний активный снимок — ровно прежние байты.
    assert old in cp.PREV_DIRECT_L1_PLANNER_JUDGMENT_01
    assert new not in cp.PREV_DIRECT_L1_PLANNER_JUDGMENT_01
    # Более старая историческая редакция тоже не переписана.
    assert new not in cp.PREV_DIRECT_L1_PLANNER_SC19


def test_personality_core_is_not_rewritten_by_this_change():
    focus = psb.WRITER_FOCUS_DIRECTIVE_TEXT
    for core in (cp.PERSONALITY_CORE_FULL_TEXT,
                 cp.PERSONALITY_CORE_COMPACT_TEXT):
        assert focus not in core
        assert "Разговаривай, а не пересказывай разговор." not in core


# ── собственный предыдущий ответ: L1 + Writer из одного ledger ──────────────

@pytest.mark.asyncio
async def test_own_previous_reply_reaches_l1_and_writer_context(tmp_path):
    path = str(tmp_path / "own-reply.db")
    db = DatabaseService(path)
    await db.initialize()
    try:
        text = "Я считаю, что это тест функции, а не ссора участников."
        now = int(time.time())
        await db.record_bot_output(
            chat_id=CHAT, bot_user_id=BOT_UID, tg_message_id=701,
            sent_at=now, output_kind="direct_reply",
            content_text=text, content_hash="own-reply-hash",
            delivery_status="delivered")
        memory = FakeMemory(window=[])
        service = DirectChatService(
            memory, db, FakeLLM(), AliasResolver("{}"),
            bot_id=BOT_UID, bot_username="diag_bot")
        replies = await service._recent_bot_replies(
            CHAT, window_seconds=3600)
        assert any(text in line for line in replies)

        # L1 получает фактически отправленный предыдущий ответ.
        l1_ctx = l1.build_l1_context(
            query="что ты говорил про эту ссору?",
            bot_replies=replies)
        assert "ОТВЕТЫ БОТА (недавние)" in l1_ctx
        assert text in l1_ctx

        # Writer получает тот же ответ из того же ledger как bot_statement
        # с корректной атрибуцией (не style-anchor).
        fragments = await comp.collect_self_output_fragments(
            db, chat_id=CHAT, bot_user_id=BOT_UID)
        assert len(fragments) == 1
        frag = fragments[0]
        assert frag.kind == comp.KIND_BOT_STATEMENT
        assert frag.role == comp.ROLE_SELF_OUTPUT
        assert frag.text == text
        assert frag.tg_message_id == 701
        assert frag.time_known is True
        assert frag.authority == comp.AUTHORITY_SUPPORTING
        assert frag.author_label
        assert "подраж" not in frag.note.casefold()

        selection = comp.build_context_selection(
            chat_id=CHAT, current_text="а что ты говорил раньше?",
            timestamp_utc=now + 60, self_outputs=fragments,
            budget_tokens=10 ** 6)
        selected = [f for f in selection.fragments()
                    if f.kind == comp.KIND_BOT_STATEMENT
                    and f.tg_message_id == 701]
        assert selected and selected[0].text == text
    finally:
        await db.close()
