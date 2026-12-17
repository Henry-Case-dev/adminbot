# -*- coding: utf-8 -*-
"""SPEECH-CANON R3b — канон = фактическое поведение (T20 + T10-BOUNDARY).

T20 (matrix §6.3 #20): после ответа человека на собственный уточняющий вопрос
бот продолжает исходную задачу, а не спрашивает о том же снова.
T10-BOUNDARY (matrix §6.1 #10): если в контексте есть пометка о том, что видна
только часть истории, ответ один раз честно называет это ограничение и не
публикует служебную метку.

Доказывается офлайн (0 LLM): байты канонов, отсутствие примеров фраз,
ступени лестницы/откат/идемпотентность/кастом. Живые прогоны — evidence/r3b.

TEST-LIFECYCLE: CONTRACT owner=SPEECH-CANON-R3B/T20+T10
"""
from __future__ import annotations

import hashlib

import pytest

from services import chat_prompts as cp
from services import prompt_migrations as pm
from services import prompt_registry as pr
from services import prompt_release_policy as prp
from services import prompt_registry as pr
from services.prompt_style_blocks import resolve_prompt

L1_KEY = "prompts.direct_l1_planner_system_prompt"
L2_KEY = "prompts.direct_chat_verbalizer_system_prompt"

@pytest.fixture()
def journal(monkeypatch):
    from services import prompt_release_policy as _prp
    from services import prompt_registry as _pr
    store = _prp.MemoryPromptJournal()
    monkeypatch.setattr(_prp, "default_journal", lambda cache=None: store)
    yield store
    _pr.set_release_policy_active(False)
    _pr.reset_cache()



class _Cache:
    """ConfigCache-контракт: pg_available, sync get, async set (как в миграциях)."""

    def __init__(self, values=None, pg_available=True):
        self.pg_available = pg_available
        self.values = dict(values or {})
        self.set_calls = []
        # Провенанс (``character.prompt_history``) — отдельный журнал, не
        # «запись канона»: миграция пишет туда аттестацию ступени (P0-PROMPTS).
        self.provenance_sets = []

    def get(self, key, default=None):
        return self.values.get(key, default)

    async def set(self, key, value, category):
        if key == "character.prompt_history":
            self.provenance_sets.append((key, value, category))
            self.values[key] = value
            return
        self.set_calls.append((key, value, category))

    def apply_writes(self):
        for key, value, _cat in self.set_calls:
            self.values[key] = value


# ── L2: граница истории (T10-BOUNDARY) ──────────────────────────────────────

def test_l2_boundary_instruction_present_once_and_narrow():
    canon = cp.DIRECT_VERBALIZER_SYSTEM_PROMPT
    para = cp._VERBALIZER_HISTORY_BOUNDARY_R3B
    assert canon.count(para) == 1
    # инструкция внутри раздела «КАК ПИСАТЬ», до «ВЫХОД»
    assert canon.index("КАК ПИСАТЬ") < canon.index(para) < canon.index("ВЫХОД")
    # одна узкая смысловая инструкция: назвать ограничение один раз,
    # пометку не цитировать, служебное не публиковать
    for anchor in ("один раз", "назови это ограничение", "обычными словами",
                   "не выдавай невидимое за известное", "не цитируй",
                   "служебные обозначения не публикуй"):
        assert anchor in para, anchor
    # примеров фраз и служебных литералов в инструкции нет
    for banned in ("«", "»", "например", "ГРАНИЦА ИСТОРИИ",
                   cp._VERBALIZER_HISTORY_BOUNDARY_R3B and
                   "более ранняя история не передана",
                   "показана только часть истории"):
        assert banned not in para, banned


def test_l2_owner_paragraphs_byte_intact():
    """Абзацы владельца §4.2 не пересказаны: канон = §3.1 + §4.2 + R3b.
    POST-ASAP5 W2: + секция «ТЕХНИЧЕСКИЕ РАСЧЁТЫ И ГИПОТЕЗЫ»; прежние
    байты (§3.1 + §4.2 + R3b) заморожены в PREV_CHAT_VERBALIZER_PA5W2."""
    anchor = cp._VERBALIZER_KAK_PISAT_ANCHOR
    prev = cp._ASAP_W1_VERBALIZER_31.replace(
        anchor, anchor + "\n\n" + cp._VERBALIZER_CLAR_PARAGRAPHS, 1)
    assert cp.PREV_CHAT_VERBALIZER_CLAR == prev
    # W2: слепок активных байтов до секции расчётов = §3.1 + §4.2 + R3b
    assert cp.PREV_CHAT_VERBALIZER_PA5W2 == prev.replace(
        cp._VERBALIZER_CLAR_PARAGRAPHS,
        cp._VERBALIZER_CLAR_PARAGRAPHS + "\n\n"
        + cp._VERBALIZER_HISTORY_BOUNDARY_R3B, 1)
    # Волна 5: активный канон = байты ред. PA5W2 + секция «ДОСТАВЛЕННЫЕ
    # ДОКАЗАТЕЛЬСТВА» (прежние байты — PREV_CHAT_VERBALIZER_EVR0).
    assert cp.PREV_CHAT_VERBALIZER_EVR0 == \
        cp.PREV_CHAT_VERBALIZER_PA5W2.replace(
            cp._VERBALIZER_HISTORY_BOUNDARY_R3B,
            cp._VERBALIZER_HISTORY_BOUNDARY_R3B + "\n\n"
            + cp._VERBALIZER_TECH_REASONING_PA5W2, 1)
    # волна 5: прежние байты до секции доказательств = EVR0; активный канон =
    # байты EVR1 + секция «ВОЗРАЖЕНИЕ И СВОЙ ПРЕДЫДУЩИЙ ОТВЕТ» (v5 §12.2).
    assert cp.PREV_CHAT_VERBALIZER_EVR1 == \
        cp.PREV_CHAT_VERBALIZER_EVR0 + "\n\n" \
        + cp._VERBALIZER_EVIDENCE_DISCIPLINE_EVR1
    assert cp.PREV_DIRECT_VERBALIZER_SC17 == \
        cp.PREV_CHAT_VERBALIZER_EVR1 + "\n\n" \
        + cp._VERBALIZER_SELF_CORRECTION_RCA1
    assert cp.PREV_DIRECT_VERBALIZER_REV191 == \
        cp.PREV_DIRECT_VERBALIZER_SC17 + "\n\n" \
        + cp._VERBALIZER_COVERAGE_COUNTS_SC17
    assert cp.DIRECT_VERBALIZER_SYSTEM_PROMPT == \
        cp.PREV_DIRECT_VERBALIZER_REV191 + "\n\n" \
        + cp._VERBALIZER_SERVICE_CONTEXT_BOUNDARY
    assert "не упоминай" in cp._VERBALIZER_SERVICE_CONTEXT_BOUNDARY
    assert cp.DIRECT_VERBALIZER_SYSTEM_PROMPT != prev
    assert hashlib.sha256(
        cp.PREV_CHAT_VERBALIZER_CLAR.encode("utf-8")).hexdigest()[:12] == \
        "d1b210c156c8"


# ── L1: продолжение после уточнения (T20) ──────────────────────────────────

def test_l1_continuation_instruction_present_once_and_semantic():
    canon = cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    para = cp._DIRECT_L1_CONTINUATION_R3B
    assert canon.count(para) == 1
    # внутри секции «УТОЧНЕНИЯ…», до ПРАВИЛ
    assert canon.index("УТОЧНЕНИЯ И ПРОДОЛЖЕНИЕ ДИАЛОГА") < \
        canon.index(para) < canon.index("ПРАВИЛА:")
    for anchor in ("была уточняющим вопросом", "является ответом на него",
                   "считай недостающий предмет названным",
                   "не задавай тот же вопрос снова",
                   "задаётся один раз"):
        assert anchor in para, anchor
    # смысловые критерии, без перечней ключевых слов и примеров фраз
    for banned in ("«", "»", "URL", "url", "например", "http"):
        assert banned not in para, banned


def test_l1_owner_contract_byte_intact():
    """Текст владельца §4.1 в каноне не изменён ни на байт (R3b — добавка).
    POST-ASAP5 W1: активный канон = прежние байты ред.4 + секция
    «ИЗМЕНЕНИЕ ЗАДАЧИ И ВОЗРАЖЕНИЯ»; прежние байты заморожены в PA5W1."""
    contract = cp._DIRECT_L1_CLARIFICATION_CONTRACT
    assert contract in cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    # SPEECH-P0-CORE-SERIOUS: правила R3b заморожены, активные правила — их
    # байты + правило 7 (личный разбор); слепок R3 собирается из R3b.
    assert cp.PREV_DIRECT_L1_PLANNER_R3 == (
        cp._DIRECT_L1_PLANNER_BASE_R3 + contract
        + cp._DIRECT_L1_PLANNER_RULES_R3B)
    assert cp.PREV_DIRECT_L1_PLANNER_R3B == (
        cp._DIRECT_L1_PLANNER_BASE_R3 + contract
        + cp._DIRECT_L1_CONTINUATION_R3B + cp._DIRECT_L1_PLANNER_RULES_R3B)
    # POST-ASAP5 W1: слепок ред.4 (до секции) и новая композиция с секцией
    assert cp.PREV_DIRECT_L1_PLANNER_PA5W1 == (
        cp._DIRECT_L1_PLANNER_BASE_R3 + contract
        + cp._DIRECT_L1_CONTINUATION_R3B + cp._DIRECT_L1_PLANNER_RULES)
    # POST-ASAP5 W2: слепок ред.5 (= байты W1) и активный канон ред.6 —
    # правило 4 с семантикой своевременного поиска; секция W1 не менялась
    assert cp.PREV_DIRECT_L1_PLANNER_PA5W2 == (
        cp._DIRECT_L1_PLANNER_BASE_R3 + contract
        + cp._DIRECT_L1_CONTINUATION_R3B
        + cp._DIRECT_L1_INTENT_UPDATE_PA5 + cp._DIRECT_L1_PLANNER_RULES)
    # Волна 5: активные байты = ред.6 + секция «ВНЕШНИЕ УТВЕРЖДЕНИЯ»
    # (+ optional-поле external_claims в схеме); слепок EVR0 — байты ред.6.
    w2_canon = (cp._DIRECT_L1_PLANNER_BASE_R3 + contract
                + cp._DIRECT_L1_CONTINUATION_R3B
                + cp._DIRECT_L1_INTENT_UPDATE_PA5
                + cp._DIRECT_L1_PLANNER_RULES_PA5W2).replace(
        ' "confidence": 0.0,\n "future_intent": null}',
        ' "confidence": 0.0,\n "future_intent": null,\n'
        ' "external_claims": [],\n'
        ' "recheck": false}', 1)
    assert cp.PREV_DIRECT_L1_PLANNER_EVR0 == (
        cp._DIRECT_L1_PLANNER_BASE_R3 + contract
        + cp._DIRECT_L1_CONTINUATION_R3B
        + cp._DIRECT_L1_INTENT_UPDATE_PA5
        + cp._DIRECT_L1_PLANNER_RULES_PA5W2)
    evr4_canon = (
        (w2_canon + cp._DIRECT_L1_EXTERNAL_CLAIMS_EVR1
         + cp._DIRECT_L1_TWO_PHASE_EVR2
         + cp._DIRECT_L1_DECISION_PROFILE_EVR3).replace(
            ' "recheck": false}',
            ' "recheck": false,\n'
            ' "knowledge_origin": "",\n'
            ' "search_intent": ""}', 1)
        + cp._DIRECT_L1_SEARCH_AXIS_EVR4)
    # RLR-03.3: активные байты = EVR4 + поле сохранения фактов поданного
    # текста (+ строка схемы); слепок EVR4 — ровно прежние активные байты.
    assert cp.PREV_DIRECT_L1_PLANNER_EVR4 == evr4_canon
    evr5_canon = (
        evr4_canon.replace(
            ' "search_intent": ""}',
            ' "search_intent": "",\n'
            ' "preserve_source_facts": false}', 1)
        + cp._DIRECT_L1_SOURCE_FACTS_EVR5)
    assert cp.PREV_DIRECT_L1_PLANNER_EVR5 == evr5_canon
    # VMQ-MEM-TIME (§2): слепок EVR6 = EVR5 + поле memory_scope (+ строка
    # схемы); P0-GOAL-MEDIA (25.11.2026): активные байты = EVR6 с редакцией
    # правил P0GM (правило 7: конечный результат vs материал) + поле
    # final_goal + абзацы цели/медиа.
    assert cp.PREV_DIRECT_L1_PLANNER_EVR6 == evr5_canon.replace(
        ' "preserve_source_facts": false}',
        ' "preserve_source_facts": false,\n'
        ' "memory_scope": "auto"}', 1) \
        + cp._DIRECT_L1_MEMORY_SCOPE_EVR6
    assert cp.PREV_DIRECT_L1_PLANNER_SC13 == (
        (cp.PREV_DIRECT_L1_PLANNER_EVR6
         .replace(cp._DIRECT_L1_PLANNER_RULES_PA5W2,
                  cp._DIRECT_L1_PLANNER_RULES_P0GM)
         .replace(' "memory_scope": "auto"}',
                  ' "memory_scope": "auto",\n "final_goal": ""}', 1)
         + cp._DIRECT_L1_FINAL_GOAL_P0GM
         + cp._DIRECT_L1_MEDIA_ACTIONS_P0GM).replace(
            cp._DIRECT_L1_PARTICIPATION_R3,
            cp._DIRECT_L1_PARTICIPATION_R4).replace(
            cp._DIRECT_L1_PLANNER_RULES_P0GM,
            cp._DIRECT_L1_PLANNER_RULES_SC12).replace(
            ' "final_goal": ""}',
            ' "final_goal": "",\n'
            ' "delivery_shape": "single|multi",\n'
            ' "reply_to_part": "first|each"}', 1)
        + cp._DIRECT_L1_DELIVERY_SHAPE)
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
    # R1 (2.58.340): the active canon no longer contains the 2.58.339
    # self-mention rule (bot as addressee only / "ask who"), which contradicts
    # the own-bot target contract; the ordinary-turn relation rule stays.
    assert cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT == \
        cp._strip_artificial_goal_caps(old_active.replace(
            cp.PREV_DIRECT_L1_SELF_MENTION_RELATION,
            cp._DIRECT_L1_ORDINARY_RELATION, 1).replace(
            cp._DIRECT_L1_INTENT_UPDATE_PA5,
            cp._DIRECT_L1_INTENT_UPDATE_PA5_JUDGMENT_01, 1))
    assert cp.PREV_DIRECT_L1_SELF_MENTION_RELATION not in \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert "спроси, кого именно" not in cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    # rev168's ordinary-turn rule is really in the active addendum (not only
    # a seal): an unrelated ordinary turn is "new", not a continuation of an
    # open checkout.  The previous self-mention bytes stay in the snapshot.
    assert 'relation="new"' in cp._DIRECT_L1_ORDINARY_RELATION
    assert cp._DIRECT_L1_ORDINARY_RELATION in cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert "адресат" in cp.PREV_DIRECT_L1_SELF_MENTION_RELATION
    # MODERATION-STRUCTURED-PARAMS-01: the additive service params are really
    # in the canon, not only in a side addendum.
    for field in ("target_username", "target_label", "target_ref",
                  "indefinite", "match_media", "effect_duration_seconds"):
        assert field in cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert "явная просьба короткого ответа - compact или micro" in \
        cp._DIRECT_L1_PLANNER_RULES_SC13
    assert "одного слова - one_word" in cp._DIRECT_L1_PLANNER_RULES_SC13
    # EVOL W17: слепок EVR1 — ровно прод-байты 2.58.147 (две фазы добавлены
    # поверх них, ничего не переписано).
    assert cp.PREV_DIRECT_L1_PLANNER_EVR1 == (
        w2_canon + cp._DIRECT_L1_EXTERNAL_CLAIMS_EVR1)
    assert hashlib.sha256(
        cp.PREV_DIRECT_L1_PLANNER_R3.encode("utf-8")).hexdigest()[:12] == \
        "ab6817a18657"
    assert hashlib.sha256(
        cp.PREV_DIRECT_L1_PLANNER_R3B.encode("utf-8")).hexdigest()[:12] == \
        "6c2ddc17c998"
    assert cp.PREV_DIRECT_L1_PLANNER_R3B != cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert cp.PREV_DIRECT_L1_PLANNER_PA5W1 != \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT


# ── лестница, откат, идемпотентность, кастом ────────────────────────────────

def test_ladder_and_rollback_chain():
    steps_l1 = dict(pm.PROMPT_MIGRATIONS[L1_KEY])
    steps_l2 = dict(pm.PROMPT_MIGRATIONS[L2_KEY])
    assert steps_l1[cp.PREV_DIRECT_L1_PLANNER_PA5W1] == \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert steps_l1[cp.PREV_DIRECT_L1_PLANNER_R3B] == \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert steps_l1[cp.PREV_DIRECT_L1_PLANNER_R3] == \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert steps_l2[cp.PREV_CHAT_VERBALIZER_CLAR] == \
        cp.DIRECT_VERBALIZER_SYSTEM_PROMPT
    # прежние ступени стека целы
    assert steps_l1[cp.PREV_DIRECT_L1_PLANNER_CLAR] == \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    # цепочка отката: L1 — P0GM (p0t-reply-01) → EVR6 → две фазы (EVR2) →
    # external-claims (EVR1) →
    # tech-reasoning (EVR0 = PA5W2) → intent-update (PA5W1) →
    # material-priority (P0CINTR2) → P0CINT → P0CS2 → P0CS → R3b → R3 →
    # 2.58.113, L2 — evidence-discipline (EVR1) → tech-reasoning (EVR0) → R3b
    assert pm.ROLLBACK_MIGRATIONS[L1_KEY] == [
        (cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT,
         cp.PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01),
        (cp.PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01,
         cp.PREV_DIRECT_L1_PLANNER_SC19),
        (cp.PREV_DIRECT_L1_PLANNER_SC19,
         cp.PREV_DIRECT_L1_PLANNER_SC18),
        (cp.PREV_DIRECT_L1_PLANNER_SC18,
         cp.PREV_DIRECT_L1_PLANNER_SC17),
        (cp.PREV_DIRECT_L1_PLANNER_SC17,
         cp.PREV_DIRECT_L1_PLANNER_SC16),
        (cp.PREV_DIRECT_L1_PLANNER_SC16,
         cp.PREV_DIRECT_L1_PLANNER_SC15),
        (cp.PREV_DIRECT_L1_PLANNER_SC15,
         cp.PREV_DIRECT_L1_PLANNER_SC14),
        (cp.PREV_DIRECT_L1_PLANNER_SC14,
         cp.PREV_DIRECT_L1_PLANNER_SC13),
        (cp.PREV_DIRECT_L1_PLANNER_SC13,
         cp.PREV_DIRECT_L1_PLANNER_SC12),
        (cp.PREV_DIRECT_L1_PLANNER_SC12,
         cp.PREV_DIRECT_L1_PLANNER_SC0),
        (cp.PREV_DIRECT_L1_PLANNER_SC0,
         cp.PREV_DIRECT_L1_PLANNER_P0GM),
        (cp.PREV_DIRECT_L1_PLANNER_P0GM,
         cp.PREV_DIRECT_L1_PLANNER_EVR6),
        (cp.PREV_DIRECT_L1_PLANNER_EVR6,
         cp.PREV_DIRECT_L1_PLANNER_EVR5),
        (cp.PREV_DIRECT_L1_PLANNER_EVR5,
         cp.PREV_DIRECT_L1_PLANNER_EVR4),
        (cp.PREV_DIRECT_L1_PLANNER_EVR4,
         cp.PREV_DIRECT_L1_PLANNER_EVR3),
        (cp.PREV_DIRECT_L1_PLANNER_EVR3,
         cp.PREV_DIRECT_L1_PLANNER_EVR2),
        (cp.PREV_DIRECT_L1_PLANNER_EVR2,
         cp.PREV_DIRECT_L1_PLANNER_EVR1),
        (cp.PREV_DIRECT_L1_PLANNER_EVR1,
         cp.PREV_DIRECT_L1_PLANNER_EVR0),
        (cp.PREV_DIRECT_L1_PLANNER_EVR0,
         cp.PREV_DIRECT_L1_PLANNER_PA5W2),
        (cp.PREV_DIRECT_L1_PLANNER_PA5W2,
         cp.PREV_DIRECT_L1_PLANNER_PA5W1),
        (cp.PREV_DIRECT_L1_PLANNER_PA5W1,
         cp.PREV_DIRECT_L1_PLANNER_P0CINTR2),
        (cp.PREV_DIRECT_L1_PLANNER_P0CINTR2,
         cp.PREV_DIRECT_L1_PLANNER_P0CINT),
        (cp.PREV_DIRECT_L1_PLANNER_P0CINT,
         cp.PREV_DIRECT_L1_PLANNER_P0CS2),
        (cp.PREV_DIRECT_L1_PLANNER_P0CS2, cp.PREV_DIRECT_L1_PLANNER_P0CS),
        (cp.PREV_DIRECT_L1_PLANNER_P0CS, cp.PREV_DIRECT_L1_PLANNER_R3B),
        (cp.PREV_DIRECT_L1_PLANNER_R3B, cp.PREV_DIRECT_L1_PLANNER_R3),
        (cp.PREV_DIRECT_L1_PLANNER_R3, cp.PREV_DIRECT_L1_PLANNER_CLAR)]
    assert pm.ROLLBACK_MIGRATIONS[L2_KEY] == [
        (cp.DIRECT_VERBALIZER_SYSTEM_PROMPT,
         cp.PREV_DIRECT_VERBALIZER_REV191),
        (cp.PREV_DIRECT_VERBALIZER_REV191,
         cp.PREV_DIRECT_VERBALIZER_SC17),
        (cp.PREV_DIRECT_VERBALIZER_SC17, cp.PREV_CHAT_VERBALIZER_EVR1),
        (cp.PREV_CHAT_VERBALIZER_EVR1, cp.PREV_CHAT_VERBALIZER_EVR0),
        (cp.PREV_CHAT_VERBALIZER_EVR0, cp.PREV_CHAT_VERBALIZER_PA5W2),
        (cp.PREV_CHAT_VERBALIZER_PA5W2, cp.PREV_CHAT_VERBALIZER_CLAR)]
    # новые слепки — известные каноны, не «кастом»; активные байты отличны
    assert pr.is_known_canon(cp.PREV_DIRECT_L1_PLANNER_R3)
    assert pr.is_known_canon(cp.PREV_DIRECT_L1_PLANNER_R3B)
    assert pr.is_known_canon(cp.PREV_DIRECT_L1_PLANNER_PA5W1)
    assert pr.is_known_canon(cp.PREV_DIRECT_L1_PLANNER_PA5W2)
    assert pr.is_known_canon(cp.PREV_CHAT_VERBALIZER_CLAR)
    assert pr.is_known_canon(cp.PREV_CHAT_VERBALIZER_PA5W2)
    assert cp.PREV_DIRECT_L1_PLANNER_R3 != cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert cp.PREV_CHAT_VERBALIZER_CLAR != cp.DIRECT_VERBALIZER_SYSTEM_PROMPT


def test_labels_and_fingerprint_consistent():
    assert pr.factory_text("direct.base.l1_planner") == \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert pr.factory_text("direct.base.l2_writer") == \
        cp.DIRECT_VERBALIZER_SYSTEM_PROMPT
    # Волна 5: метки трёх каналов Direct бампнуты (прежние метки — история).
    # EVOL W17: метка L1 — ревизия EVR2 (две фазы «саммари/проверка»).
    # UNIFIED-REPLY UR-06/UR-03: метка L1 — ревизия EVR4 (ось поиска).
    # VMQ-MEM-TIME (§2): метка L1 — ревизия EVR6 (политика памяти).
    # P0-GOAL-MEDIA (25.11.2026): метка L1 — ревизия P0GM (правило 7
    # «конечный результат vs материал» + поле final_goal).
    # P0T-REPLY-01 (28.11.2026): метка L1 — ревизия R4 (область Direct +
    # источник цели «окно или сообщение текущего хода»).
    # LP-12-B (01.12.2026): метка L1 — ревизия SC12 (правило 4 §12.1).
    # LP-REQUEST-KIND-01 (05.12.2026): метка L1 — ревизия категории запроса.
    # DIRECT-CHAT-SPEECH-01 (06.12.2026): метка L1 — пересказ/время/предмет.
    assert "l1-planner-residual-limits-01" in pr.factory_revision(
        "direct.base.l1_planner")
    # EVOL v5 §12.2 (04.11.2026): метка L2 — ревизия с секцией возражения.
    assert "l2-writer-service-context-boundary" in pr.factory_revision(
        "direct.base.l2_writer")
    assert "toolphase-runtime-evidence" in pr.factory_revision(
        "direct.base.tool_phase")
    assert pr.factory_set_fingerprint() == pr.FACTORY_SET_SHA256_12


@pytest.mark.asyncio
@pytest.mark.asyncio
async def test_migration_idempotent_rollback_custom_kept(journal, caplog):
    """R3b (EVOL-016/012): проводка активирует текущие заводские каноны;
    прежние байты — ревизии legacy; повторный прогон — no-op; откат —
    журнал (лестница снята, отказ без записи)."""
    cache = _Cache({L1_KEY: cp.PREV_DIRECT_L1_PLANNER_R3,
                    L2_KEY: cp.PREV_CHAT_VERBALIZER_CLAR})
    report = await pm.migrate_prompt_canons(cache)
    assert {k: report[k] for k in (L1_KEY, L2_KEY)} == {
        L1_KEY: "updated", L2_KEY: "updated"}
    assert {k: v for k, v, _c in cache.set_calls if k in (L1_KEY, L2_KEY)} == {
        L1_KEY: cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT,
        L2_KEY: cp.DIRECT_VERBALIZER_SYSTEM_PROMPT}
    assert {c for _k, _v, c in cache.set_calls if _k in (L1_KEY, L2_KEY)} == {"prompts"}
    cache.apply_writes()
    # повторный прогон на активных байтах — no-op
    report2 = await pm.migrate_prompt_canons(cache)
    assert all(v == "same" for v in report2.values())
    assert len([c for c in cache.set_calls
                if c[0] in (L1_KEY, L2_KEY)]) == 2
    # effective-значение после проводки — новый канон
    from services import hot_config as hot
    hot.set_config_cache(cache)
    try:
        assert resolve_prompt(L1_KEY, "CODE_DEFAULT") == \
            cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
        assert resolve_prompt(L2_KEY, "CODE_DEFAULT") == \
            cp.DIRECT_VERBALIZER_SYSTEM_PROMPT
    finally:
        hot.set_config_cache(None)
    # откат: лестница снята (ERROR, без записи); прежние байты — журнал
    back = _Cache({L1_KEY: cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT,
                   L2_KEY: cp.DIRECT_VERBALIZER_SYSTEM_PROMPT})
    with caplog.at_level("ERROR", logger="services.prompt_migrations"):
        assert await pm.rollback_prompt_canons(back) == {}
    assert back.set_calls == []
    for block_id, key, prev_bytes in (
            ("direct.base.l1_planner", L1_KEY, cp.PREV_DIRECT_L1_PLANNER_R3),
            ("direct.base.l2_writer", L2_KEY, cp.PREV_CHAT_VERBALIZER_CLAR)):
        await journal.insert_revision(prp.RevisionRow(
            revision_id=pr.revision_id_for(block_id, "global", None,
                                           "manual", pr.sha12(prev_bytes)),
            block_id=block_id, scope="global", origin="manual",
            content_sha12=pr.sha12(prev_bytes), body=prev_bytes, pg_key=key))
        rev = await journal.get_revision(
            pr.revision_id_for(block_id, "global", None, "manual",
                               pr.sha12(prev_bytes)))
        res = await prp.activate_revision(block_id, rev.revision_id,
                                          cache=back, store=journal,
                                          actor="runbook")
        assert res["applied"], key
    back.apply_writes()
    assert back.values[L1_KEY] == cp.PREV_DIRECT_L1_PLANNER_R3
    assert back.values[L2_KEY] == cp.PREV_CHAT_VERBALIZER_CLAR
    pr.set_release_policy_active(False)
    from services import prompt_factory as _pf
    _pf._HISTORY_FROZEN = False
    pr.reset_cache()


