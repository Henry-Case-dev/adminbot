# -*- coding: utf-8 -*-
"""POST-ASAP5 CORRECTIVE W1 — L1/writer core (§3, §7, §8).

Источник: plans/features/post-asap5-corrective/source-2026-10-27.md
(строки §3.1=92-159, §7=371-434, §8=437-478; verbatim-якорь §8 — строка 473).

Контрактные проверки (CONTRACT/REGRESSION), payload-level, 0 LLM:
* §3.1: канон L1 получил секцию понимания меняющейся задачи — семантическую,
  без хардкода слов/фраз инцидента и без квот; различаются уточнение условий
  той же задачи / возражение / новый вопрос / продолжение без изменений;
* §3.2: запрет искусственных противоречий в обе стороны (не опровержение —
  если не противоречит; не смена темы — если противоречит) + допущение
  держится допущением, а не требованием человека;
* §7.1: прежний ответ бота — контекст, а не доказательство (канон L1);
  self-echo из фактического RAG исключён ранее (проверяется существующим
  интеграционным тестом test_asap5_integration_w3::test_d12_self_echo_excluded
  и origin-фильтрами database.py — здесь фиксируется диалоговое правило);
* §7.2: характер сохраняется (Core не тронут), но стиль не защищает ошибку:
  директива владельца §8 едет в существующем plan-блоке L2 РОВНО один раз;
* §7.3: запрет ложной симметрии (подтверждённое возражение не обесценивается;
  обе неподтверждённые — так и сказать);
* §8: verbatim-якорь (строка 473) байт-в-байт; один носитель — план; без
  нового слоя Composer, без дублирования в Core/Expression/Humor/Writer-каноне,
  без квот и обязательной композиции; NO_META (анонсы) и DELTA (research)
  не регрессируют и не дублируют директиву;
* лестница ADR-1013-3: слепок PREV_DIRECT_L1_PLANNER_PA5W1 = байты ред.4
  (sha12 422e9d73d316), ступень + откат на месте, кастом владельца не трогается.

TEST-LIFECYCLE: CONTRACT owner=post-asap5-corrective/W1
"""
from __future__ import annotations

import hashlib
import pathlib

import pytest

from services import chat_prompts as cp
from services import direct_l1 as l1
from services import prompt_migrations as pm
from services import prompt_style_blocks as psb

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = ROOT / "plans" / "features" / "post-asap5-corrective" / \
    "source-2026-10-27.md"
# DIRECT-CHAT-SEMANTIC/UNIFIED-REPLY (09.12.2026): active focus directive
# source. Historical SOURCE above stays untouched for the frozen edition.
SOURCE_JUDGMENT = ROOT / "plans" / "owner_inputs" / \
    "2026-12-09-direct-chat-judgment-no-repetition.md"

L1_KEY = "prompts.direct_l1_planner_system_prompt"

#: Слова-инциденты: НЕ должны появиться ни в каноне L1, ни в директиве §8,
#: ни в plan-блоке (запрет хардкода §3.1/§11).
_INCIDENT_WORDS = ("шина", "чип", "забей", "LPDDR", "Crescent", "GDDR",
                   "5060", "фотонн", "интерконнект")


def _sha12(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _source_directive() -> str:
    """Verbatim-якорь действующей редакции из нового owner-источника.

    Четыре абзаца между «Разговаривай…» и служебной строкой «Сохранить…»;
    пробелы внутри абзацев нормализуются, границы абзацев — пустая строка.
    """
    text = SOURCE_JUDGMENT.read_text(encoding="utf-8")
    body = text[text.index("## Изменение Writer"):].split("\n", 1)[1]
    body = body.split("\n## ", 1)[0]
    body = body[body.index("Разговаривай"):
                body.index("Сохранить существующий")].strip()
    paragraphs = [" ".join(p.split()) for p in body.split("\n\n") if p.strip()]
    return "\n\n".join(paragraphs)


def _plan(**kwargs) -> l1.L1Plan:
    base = dict(action="reply", response_act="answer", extent="compact",
                structure="chat", delivery_hint="plain")
    base.update(kwargs)
    return l1.L1Plan(**base)


def _payload(plan, *, include_delta: bool | None = None,
             include_analysis: bool | None = None,
             modes_on: bool = True) -> tuple[str, str, str]:
    """Та же сборка payload, что у Writer: system + plan-блок + closing."""
    delta = (l1.delta_instruction_needed(plan) if include_delta is None
             else include_delta)
    analysis = (l1.analysis_directive_needed(plan, modes_on=modes_on)
                if include_analysis is None else include_analysis)
    block = l1.build_l2_plan_block(plan, include_analysis=analysis,
                                   include_delta=delta, modes_on=modes_on)
    system = psb.compose_verbalizer_system(
        "КАНАЛ: технический контракт.", l1.plan_response_mode(plan),
        "plain", html_safe=True,
        extent_block=__import__("services.response_extent",
                                fromlist=["render_extent_block"])
        .render_extent_block(plan.to_response_plan()))
    closing = psb.NO_META_CLOSING_TEXT.strip()
    payload = system + "\n\n" + block + "\n\n" + closing
    return payload, block, system


# ═══ §8. Директива фокуса: verbatim, один носитель, без дублей ══════════════

def test_focus_directive_verbatim_from_source():
    active = "\n\n".join(
        " ".join(p.split())
        for p in psb.WRITER_FOCUS_DIRECTIVE_TEXT.split("\n\n"))
    assert active == _source_directive()
    assert psb.WRITER_FOCUS_DIRECTIVE_TEXT.startswith("Разговаривай")
    assert psb.WRITER_FOCUS_DIRECTIVE_TEXT.endswith(
        "не заменяй расчёт насмешками.")
    # Предыдущая редакция сохранена только как история/откат.
    assert psb.PREV_WRITER_FOCUS_DIRECTIVE_TEXT.startswith(
        "Спорь и шути свободно")
    assert psb.PREV_WRITER_FOCUS_DIRECTIVE_TEXT != \
        psb.WRITER_FOCUS_DIRECTIVE_TEXT


@pytest.mark.parametrize("plan_kwargs", [
    dict(response_act="answer", extent="compact", structure="chat"),
    dict(response_act="chat", extent="micro", structure="chat"),
    dict(response_act="research", extent="normal", structure="answer"),
    dict(response_act="research", extent="auto", structure="report",
         delivery_hint="rich"),
])
def test_focus_rides_plan_block_exactly_once(plan_kwargs):
    plan = _plan(**plan_kwargs)
    payload, block, system = _payload(plan)
    assert payload.count(psb.WRITER_FOCUS_DIRECTIVE_TEXT) == 1
    assert block.count(psb.WRITER_FOCUS_DIRECTIVE_TEXT) == 1
    # носитель — план: system-канон директиву не содержит
    assert psb.WRITER_FOCUS_DIRECTIVE_TEXT not in system


def test_focus_line_labeled_and_no_composition_mandate():
    plan = _plan()
    block = l1.build_l2_plan_block(plan)
    assert block.count(psb.WRITER_FOCUS_DIRECTIVE_TEXT) == 1
    assert ("фокус ответа: " + psb.WRITER_FOCUS_DIRECTIVE_TEXT) in block
    line = next(ln for ln in block.splitlines()
                if ln.startswith("фокус ответа: "))
    assert line.startswith("фокус ответа: ")
    # без квот и обязательной композиции: ни чисел-лимитов, ни порядка
    for banned in ("символов", "токен", "знаков", "сначала", "первым "
                   "предложением", "обязательно начни"):
        assert banned not in line.lower()


def test_focus_fallback_plan_also_carries_once():
    fb = l1.fallback_plan("посчитай")
    block = l1.build_l2_plan_block(fb)
    assert block.count(psb.WRITER_FOCUS_DIRECTIVE_TEXT) == 1


def test_focus_no_duplicate_carriers_anywhere():
    """Единственный носитель — план: ни режимных блоков, ни канона Writer,
    ни Core/Expression/Humor (§8: не дублировать в Personality Core,
    Expression, Humor и Writer)."""
    focus = psb.WRITER_FOCUS_DIRECTIVE_TEXT
    assert focus not in psb.MODE_DEEP_RESEARCH_BLOCK
    assert focus not in psb.MODE_CASUAL_BLOCK
    assert focus not in psb.MODE_SERIOUS_BLOCK
    assert focus not in psb.NO_META_STRUCTURE_TEXT
    assert focus not in psb.NO_META_CLOSING_TEXT
    assert focus not in cp.DIRECT_VERBALIZER_SYSTEM_PROMPT
    assert focus not in cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert focus not in cp.PERSONALITY_CORE_FULL_TEXT
    assert focus not in cp.PERSONALITY_CORE_COMPACT_TEXT
    from services import mca_expression as expr
    for text in (expr.BASE_SPEECH_TEXT, expr.HUMOR_TEXT,
                 expr.RESPONSE_LENGTH_TEXT, expr.FACTUAL_SPEECH_TEXT):
        assert focus not in text


def test_focus_coexists_with_no_meta_and_delta_without_duplication():
    """research-ответ: директива ×1, DELTA ×1, NO_META ×1 — сосуществование
    без дублирования (каждый текст — один раз на payload)."""
    plan = _plan(response_act="research", extent="normal", structure="answer")
    payload, block, system = _payload(plan)
    assert payload.count(psb.WRITER_FOCUS_DIRECTIVE_TEXT) == 1
    assert payload.count(psb.DELTA_READY_INSTRUCTION_TEXT) == 1
    assert payload.count(psb.NO_META_STRUCTURE_TEXT) == 1
    # deep_research с extent-блоком: режимный блок вытеснен, NO_META несёт
    # план — все три текста по одному разу
    deep = _plan(response_act="research", extent="auto", structure="report",
                 delivery_hint="rich")
    payload2, _b2, _s2 = _payload(deep)
    assert payload2.count(psb.WRITER_FOCUS_DIRECTIVE_TEXT) == 1
    assert payload2.count(psb.DELTA_READY_INSTRUCTION_TEXT) == 1
    assert payload2.count(psb.NO_META_STRUCTURE_TEXT) == 1


# ═══ §3.1/§3.2/§7. Канон L1: секция понимания меняющейся задачи ════════════

def test_l1_intent_update_section_present_once_before_rules():
    canon = cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    section = cp._DIRECT_L1_INTENT_UPDATE_PA5_JUDGMENT_01
    assert canon.count(section) == 1
    # Прежняя редакция секции осталась только в исторических слепках.
    assert canon.count(cp._DIRECT_L1_INTENT_UPDATE_PA5) == 0
    assert "ИЗМЕНЕНИЕ ЗАДАЧИ И ВОЗРАЖЕНИЯ" in section
    # после контракта уточнений/продолжения, до ПРАВИЛ
    assert canon.index("УТОЧНЕНИЯ И ПРОДОЛЖЕНИЕ ДИАЛОГА") < \
        canon.index(section) < canon.index("ПРАВИЛА:")


def test_l1_intent_update_semantic_anchors():
    section = cp._DIRECT_L1_INTENT_UPDATE_PA5_JUDGMENT_01
    # §3.1: перечитывание актуального сообщения, пересмотр постановки
    for anchor in ("Перечитывай актуальное сообщение каждый ход",
                   "действующая постановка задачи задаётся текущей "
                   "формулировкой человека",
                   "рабочая гипотеза"):
        assert anchor in section, anchor
    # различение четырёх случаев — по категориям, без слов-триггеров
    for anchor in ("уточнение условий той же задачи",
                   "возражение против твоего предыдущего ответа",
                   "новый самостоятельный вопрос",
                   "продолжение темы без изменений"):
        assert anchor in section, anchor
    # снятые условия больше не обязательны; история сохраняется
    assert "условия, которые человек снял, перестают быть обязательными" \
        in section
    assert "полезная история сохраняется" in section
    # §3.2: обе стороны искусственного противоречия + допущение
    assert "не трактуй его как опровержение" in section
    assert "не называй это сменой темы" in section
    assert "допущение назови допущением, а не требованием человека" in section
    assert "вместо бесконечных уточняющих вопросов" in section
    # §7.1: прежний ответ — не доказательство
    assert "Твой предыдущий ответ - контекст, а не доказательство" in section
    # §7.3: без ложной симметрии, честная неопределённость
    assert "не объявляй позицию человека неподтверждённой автоматически" \
        in section
    assert "когда обе стороны не подтверждены - так и скажи" in section
    # §7.3/10.3: возражение — по данным, не по настойчивости
    assert "отклоняется аргументами, а не настойчивостью собеседника" \
        in section
    # §3.2 (классификация): disagreement только при реальном споре
    assert "disagreement выбирай только тогда, когда сообщение действительно " \
        "оспаривает" in section
    # 09.12.2026: пересказ/объяснение/мнение/продолжение различимы; мнение —
    # не просьба пересказать чужие утверждения; повтор не назначается.
    assert "Различай пересказ уже сказанного, объяснение ситуации, " \
        "собственное мнение и продолжение разговора" in section
    assert "Просьба высказать мнение или оценить ситуацию не является " \
        "просьбой пересказать чужие утверждения" in section
    assert "Не назначай повтор прежнего ответа" in section


def test_l1_intent_update_no_hardcode_no_quota_no_style_ban():
    section = cp._DIRECT_L1_INTENT_UPDATE_PA5_JUDGMENT_01
    joined = section + psb.WRITER_FOCUS_DIRECTIVE_TEXT
    # запрет хардкода слов/фраз инцидента (§3.1 «Не создавать хардкод»)
    for word in _INCIDENT_WORDS:
        assert word.lower() not in joined.lower(), word
    # языковая дисциплина: без ёлочек; длинное тире — только в дословном
    # тексте владельца (09.12.2026), не как новая стилевая инструкция.
    assert "«" not in section and "»" not in section
    # без квот/лимитов (ADDENDUM #3 §2.10) и без шаблона речи
    for banned in ("символов", "токен", "знаков", "обязательная структура",
                   "шаблон ответа"):
        assert banned not in section.lower()
    # это внутренняя логика корректировки, а не структура сообщения (§7.1)
    assert "ИЗМЕНЕНИЕ ЗАДАЧИ" in section


def test_l1_canon_persona_and_rules_bytes_preserved():
    """§7.2/§8: характер не тронут; правила канона целы; база,
    контракт уточнений, продолжение и W1-секция прежние (единственная
    дельта W2 — правило 4, ред. PA5W2)."""
    canon = cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    prev = cp.PREV_DIRECT_L1_PLANNER_PA5W2
    # канон = прежние байты W1 с правилом 4, переведённым на ред. PA5W2
    head, tail = prev.rsplit(cp._DIRECT_L1_PLANNER_RULES, 1)
    # ASAP-EVIDENCE-ROUTING-01 v3 (волна 5): к этим байтам добавлена секция
    # «ВНЕШНИЕ УТВЕРЖДЕНИЯ» + optional-поле external_claims в схеме; правила,
    # база и контракты владельца целы (suffix-only правка).
    w2_canon = (head + cp._DIRECT_L1_PLANNER_RULES_PA5W2).replace(
        ' "confidence": 0.0,\n "future_intent": null}',
        ' "confidence": 0.0,\n "future_intent": null,\n'
        ' "external_claims": [],\n'
        ' "recheck": false}', 1)
    # ASAP-FC-VOICE-01 / B: + одно правило статуса секции [ПРОФИЛЬ РЕШЕНИЙ].
    # UNIFIED-REPLY UR-06/UR-03: к байтам EVR3 добавлена ось поиска —
    # суффикс-секция + две строки в схеме; прочие байты не тронуты.
    # RLR-03.3: поверх EVR4 — поле preserve_source_facts (секция + строка
    # схемы); прочие байты по-прежнему не тронуты.
    # VMQ-MEM-TIME (§2): поверх EVR5 — поле memory_scope (секция + строка
    # схемы); прочие байты не тронуты.
    evr5 = ((w2_canon + cp._DIRECT_L1_EXTERNAL_CLAIMS_EVR1
             + cp._DIRECT_L1_TWO_PHASE_EVR2
             + cp._DIRECT_L1_DECISION_PROFILE_EVR3).replace(
        ' "recheck": false}',
        ' "recheck": false,\n'
        ' "knowledge_origin": "",\n'
        ' "search_intent": ""}', 1)
        + cp._DIRECT_L1_SEARCH_AXIS_EVR4).replace(
        ' "search_intent": ""}',
        ' "search_intent": "",\n'
        ' "preserve_source_facts": false}', 1) \
        + cp._DIRECT_L1_SOURCE_FACTS_EVR5
    assert cp.PREV_DIRECT_L1_PLANNER_EVR5 == evr5
    # VMQ-MEM-TIME (§2): EVR6 = EVR5 + поле memory_scope (секция + строка
    # схемы); P0-GOAL-MEDIA (25.11.2026): активный канон = EVR6 + редакция
    # правил P0GM (правило 7) + поле final_goal + абзацы цели/медиа.
    evr6 = evr5.replace(
        ' "preserve_source_facts": false}',
        ' "preserve_source_facts": false,\n'
        ' "memory_scope": "auto"}', 1) \
        + cp._DIRECT_L1_MEMORY_SCOPE_EVR6
    assert cp.PREV_DIRECT_L1_PLANNER_EVR6 == evr6
    # P0T-REPLY-01 (28.11.2026): активный канон = P0GM + РОВНО одна замена
    # секции участия R3 → R4 (область Direct + источник цели «окно или
    # сообщение текущего хода»); прочие байты P0GM неизменны.
    p0gm = (
        evr6.replace(cp._DIRECT_L1_PLANNER_RULES_PA5W2,
                     cp._DIRECT_L1_PLANNER_RULES_P0GM)
        .replace(' "memory_scope": "auto"}',
                 ' "memory_scope": "auto",\n "final_goal": ""}', 1)
        + cp._DIRECT_L1_FINAL_GOAL_P0GM
        + cp._DIRECT_L1_MEDIA_ACTIONS_P0GM)
    assert cp.PREV_DIRECT_L1_PLANNER_P0GM == p0gm
    assert cp.PREV_DIRECT_L1_PLANNER_SC0 == p0gm.replace(
        cp._DIRECT_L1_PARTICIPATION_R3, cp._DIRECT_L1_PARTICIPATION_R4)
    assert cp.PREV_DIRECT_L1_PLANNER_SC13 == (
        cp.PREV_DIRECT_L1_PLANNER_SC0.replace(
            cp._DIRECT_L1_PLANNER_RULES_P0GM,
            cp._DIRECT_L1_PLANNER_RULES_SC12)
        .replace(' "final_goal": ""}',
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
    assert canon == cp._strip_artificial_goal_caps(old_active.replace(
        cp.PREV_DIRECT_L1_SELF_MENTION_RELATION,
        cp._DIRECT_L1_ORDINARY_RELATION, 1).replace(
        cp._DIRECT_L1_INTENT_UPDATE_PA5,
        cp._DIRECT_L1_INTENT_UPDATE_PA5_JUDGMENT_01, 1))
    assert cp.PREV_DIRECT_L1_PLANNER_SC13.count(
        cp._DIRECT_L1_PLANNER_RULES_SC12) == 1
    assert canon.count(cp._DIRECT_L1_PLANNER_RULES_SC15) == 1
    assert canon.count(cp._DIRECT_L1_INTENT_UPDATE_PA5_JUDGMENT_01) == 1
    assert canon.count(cp._DIRECT_L1_INTENT_UPDATE_PA5) == 0
    assert canon.count(cp._DIRECT_L1_CLARIFICATION_CONTRACT) == 1
    assert canon.count(cp._DIRECT_L1_CONTINUATION_R3B) == 1
    # Core: характер сохранён, корректность не подчинена стилю (§7.2)
    assert "Резкость не заменяет мысль" in cp.PERSONALITY_CORE_FULL_TEXT
    assert "подменять проверяемое утверждение красивой догадкой" in \
        cp.CORE_FREE_SPEECH_PARAGRAPH


# ═══ §7.1. Диалоговое правило + self-echo (носители существующие) ══════════

def test_previous_answer_authority_rule_in_canon():
    canon = cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert "Новые проверяемые данные и уточнения человека приоритетнее него" \
        in canon
    assert "не защищай прежний вывод вопреки им" in canon


def test_self_echo_protection_still_in_place():
    """Существующая защита self-echo не регрессировала: инструкция эха,
    origin-метка и SQL-фильтр прямого RAG на месте (конец-в-конец проверяется
    интеграционным test_d12_self_echo_excluded)."""
    from services.summary_memory import _SELF_ECHO_INSTRUCTION
    assert "ПРОШЛЫЕ слова" in _SELF_ECHO_INSTRUCTION
    assert "критически" in _SELF_ECHO_INSTRUCTION
    src = (ROOT / "services" / "database.py").read_text(encoding="utf-8")
    # прямой RAG: origin='bot_direct_reply' исключается из выборки фактов
    assert "AND f.origin != 'bot_direct_reply'" in src


# ═══ Лестница ADR-1013-3: слепок ред.4, ступень, откат ═════════════════════

def test_pa5w1_snapshot_is_exact_previous_active_bytes():
    prev = cp.PREV_DIRECT_L1_PLANNER_PA5W1
    assert prev == (cp._DIRECT_L1_PLANNER_BASE_R3
                    + cp._DIRECT_L1_CLARIFICATION_CONTRACT
                    + cp._DIRECT_L1_CONTINUATION_R3B
                    + cp._DIRECT_L1_PLANNER_RULES)
    # прежний активный пин (ред.4) сохранён байт-в-байт
    assert len(prev) == 9750 and _sha12(prev) == "422e9d73d316"
    assert prev != cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    # W2: активный канон (ред.6) и слепок активных байтов W1 (ред.5)
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_PA5W2) == "902dd00edf52"
    # Волна 5: слепок EVR0 = ровно байты ред.6; активные байты — EVR1.
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_EVR0) == "14743d288ea3"
    # EVOL W17: слепок EVR1 = ровно байты прода 2.58.147 (eb496e938c49),
    # активные байты — ревизия EVR2 (две фазы «саммари/проверка»).
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_EVR1) == "eb496e938c49"
    # ASAP-FC-VOICE-01 / B: слепок EVR2 = байты прода 2.58.148
    # (09f3d533d173), активные байты — ревизия EVR3 (правило статуса секции
    # «ПРОФИЛЬ РЕШЕНИЙ»).
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_EVR2) == "09f3d533d173"
    # UNIFIED-REPLY UR-06/UR-03: слепок EVR3 = байты правила профиля решений
    # (ef61a9dd6798), затем EVR4 с осью поиска (8d172f40241d), EVR5 с полем
    # сохранения фактов (2354a5cc57c4) и активные байты EVR6 — VMQ-MEM-TIME
    # (§2): политика памяти (619290834387).
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_EVR3) == "ef61a9dd6798"
    # P0-GOAL-MEDIA (25.11.2026): слепок EVR6 — прежние активные байты
    # (619290834387), ревизия P0GM — ce6931304b24; P0T-REPLY-01: активные
    # байты R4 (SC0) — 64a80fb8c4ff (P0GM + замена секции участия).
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_EVR6) == "619290834387"
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_P0GM) == "ce6931304b24"
    # LP-ARCH A (04.12.2026): активные байты — SC12 + форма доставки.
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_SC12) == "8e6536a6226d"
    # LP-REQUEST-KIND-01 (05.12.2026): активные байты — SC14 + категория.
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_SC14) == "1d3fac099fb2"
    # DIRECT-CHAT-SPEECH-01 (06.12.2026): активный канон — SC15-редакция
    # пересказа/хронологии/предмета (9805eca91e32).
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_SC15) == "9c0468a30fd4"
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_SC17) == "cf262e9d6386"
    # 09.12.2026: прежний активный снимок сохранён байт-в-байт, активный
    # канон получил новую редакцию секции (новый sha12).
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_JUDGMENT_01) == "c94bc771c346"
    assert _sha12(cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) == "5c9dee8a084a"
    assert "ИЗМЕНЕНИЕ ЗАДАЧИ И ВОЗРАЖЕНИЯ" not in prev


def test_pa5w1_migration_step_and_rollback_head():
    steps = dict(pm.PROMPT_MIGRATIONS[L1_KEY])
    assert steps[cp.PREV_DIRECT_L1_PLANNER_PA5W1] == \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert steps[cp.PREV_DIRECT_L1_PLANNER_PA5W2] == \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    rollback = pm.ROLLBACK_MIGRATIONS[L1_KEY]
    # LP-REQUEST-KIND-01 (05.12.2026): head = категория → SC14 → SC13 → SC12;
    # глубокая цепочка не изменилась (см. проверку PA5W1 ниже и сьюты
    # test_speech_p0_corrective_l1_route / test_direct_l1_l1d_contract).
    assert rollback[:10] == [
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
    ]
    assert (cp.PREV_DIRECT_L1_PLANNER_PA5W1,
            cp.PREV_DIRECT_L1_PLANNER_P0CINTR2) in rollback
    from services import prompt_registry as pr
    assert pr.is_known_canon(cp.PREV_DIRECT_L1_PLANNER_PA5W1)
    assert pr.is_known_canon(cp.PREV_DIRECT_L1_PLANNER_PA5W2)
    assert "l1-planner-residual-limits-01" in pr.factory_revision(
        "direct.base.l1_planner")
    assert pr.factory_set_fingerprint() == pr.FACTORY_SET_SHA256_12


# ═══ §11-гварды карты: без новых слоёв/вызовов/маршрутизаторов ═════════════

def test_no_new_layers_or_routers_introduced():
    """§5.3/§11: ни нового маршрутизатора, ни дублирующего Fact-check, ни
    новых обязательных LLM-вызовов — правки только в существующих каноне L1
    и plan-блоке (строковая сборка, 0 LLM)."""
    src_l1 = (ROOT / "services" / "direct_l1.py").read_text(encoding="utf-8")
    assert "WRITER_FOCUS_DIRECTIVE_TEXT" in src_l1
    # носитель — строка план-блока, не новый вызов/слой
    assert "фокус ответа: " in src_l1
    src_chats = (ROOT / "services" / "chat_prompts.py").read_text(
        encoding="utf-8")
    assert "_DIRECT_L1_INTENT_UPDATE_PA5" in src_chats
    # directive не создаёт новых composer-слоёв: имя не появляется в
    # prompt_composer
    composer_src = (ROOT / "services" / "prompt_composer.py").read_text(
        encoding="utf-8")
    assert "WRITER_FOCUS_DIRECTIVE_TEXT" not in composer_src
