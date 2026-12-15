"""P0-CORRECTIVE §1.1: маршрут L1 по материалу просьбы + один payload.

Доказывает по `source-owner-p0-corrective-2026-10-25.md` §1.1 и
`evidence/p0-hotfix/l1-harness-audit.md` §3/§5/§8:

* активный канон L1 различает «разобраться в уже сказанном» (→
  ``response_act=research``, внутренний разбор может быть глубоким) и
  «только мнение/оценка» (→ ``structure=answer`` без эссе); глубина разбора
  не задаёт длину ответа; JSON-дисциплина — правило 9; литеральных фраз
  запроса в каноне нет;
* ``PREV_DIRECT_L1_PLANNER_P0CS`` — ровно прежние активные байты, цель
  отката, R3b не изменён (ADR-1013-3);
* ``response_act=research`` достаточен для точных analysis/Writer-текстов:
  ровно 1×1 в полном payload и 0×0 для обычного короткого ответа; режим
  ``serious`` (не ``deep_research``), дубля нет.

TEST-LIFECYCLE: CONTRACT owner=P0-CORRECTIVE/L1-ROUTING-REPAIR
"""
from __future__ import annotations

import hashlib

from services import chat_prompts as cp
from services import direct_l1 as l1
from services import prompt_migrations as pm
from services import prompt_style_blocks as psb
from services import response_extent as _extent


def _sha12(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _plan(**kwargs) -> l1.L1Plan:
    base = dict(action="reply", response_act="research", extent="normal",
                structure="answer", delivery_hint="plain")
    base.update(kwargs)
    return l1.L1Plan(**base)


def _payload(plan: l1.L1Plan) -> tuple[str, str, str]:
    """Сборка payload тем же набором решений, что и сервис: mode, extent и
    plan-блок строятся из ОДНОГО плана реального L1 (аудит §7 п.2)."""
    response_mode = l1.plan_response_mode(plan)
    response_plan = plan.to_response_plan()
    extent_block = _extent.render_extent_block(response_plan)
    needed = l1.analysis_directive_needed(plan)
    plan_block = l1.build_l2_plan_block(plan, include_analysis=needed)
    system = psb.compose_verbalizer_system(
        "КАНАЛ: технический контракт.", response_mode, "plain",
        html_safe=True, extent_block=extent_block)
    return system, plan_block, system + "\n\n" + plan_block


# ── 1. Семантика канона ─────────────────────────────────────────────────────

def test_l1_canon_separates_material_from_opinion():
    # DIRECT-CHAT-SPEECH-01: активные правила — редакция SC15 (пересказ vs
    # разбор; подробность не задаётся глубиной). Прежние редакции заморожены.
    rules = cp._DIRECT_L1_PLANNER_RULES_SC15
    assert cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT.count(rules) == 1

    flat = " ".join(rules.split())
    # ветка «разобрать материал» → research
    assert "разбор материала" in flat
    assert "response_act=research" in flat
    # смешанная просьба: разбор материала не отменяется вопросом-оценкой
    assert "вопрос-оценка" in flat
    assert "оценка - его вывод, не замена" in flat
    # тональность не меняет акт: грубость — только tone
    assert "меняют ТОЛЬКО tone" in flat
    assert "response_act - это запрошенный результат" in flat
    # P0-GOAL-MEDIA: конечный результат не подменяется подготовкой
    assert "конечный результат - этот новый текст" in flat
    assert "Такой ход не становится исследованием" in flat
    # DIRECT-CHAT-SPEECH-01: обычный пересказ → summarization/summary
    assert "пересказ: response_act= summarization" in flat
    assert "summarization, structure=summary" in flat
    # ветка «только мнение/оценка» → answer без эссе
    assert "structure=answer" in flat
    assert "без хроники, биографии и" in flat
    # глубина не задаёт длину и форму; detailed/report — только по запросу
    assert "Глубина разбора не задаёт длину и форму ответа" in flat
    assert "Обычная просьба - compact или normal" in flat
    # LEXR-1: явная короткая/однословная форма названа в каноне
    assert "явная просьба короткого ответа - compact или micro" in flat
    assert "одного слова - one_word" in flat
    assert "явная просьба подробного ответа или разбора - detailed" in flat
    assert "полного отчёта - detailed или longform" in flat
    # §6: объём чтения не задаёт объём ответа и не добавляет квоты
    assert "объём извлечённого материала" in flat
    assert "Не ограничивай заранее число событий, абзацев" in flat
    # при нехватке материала — существующие возможности, не догадка
    assert "истории или памяти из списка выше" in flat
    assert "не выдавай догадку за подтверждённое" in flat
    # JSON — правило 9, дисциплина не отменена
    assert "9. В ответе - ровно одна JSON-строка" in flat
    assert rules.index("7. Сначала определи") < \
        rules.index("8. Глубина разбора") < rules.index("9. В ответе")

    # §9: предмет/автор/адресат и различение третьего лица, гипотезы, шутки
    assert "КТО И О ЧЁМ" in cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    subject = " ".join(cp._DIRECT_L1_SUBJECT_SC15.split())
    assert "автора высказывания, адресата" in subject
    assert "не приписывай их боту или собеседнику" in subject
    assert "не автоматически о боте" in subject
    # §7: хронология и время без произвольной границы утра
    recap = " ".join(cp._DIRECT_L1_RECAP_TIME_SC15.split())
    assert "фактическим временным границам запроса" in recap
    assert "не вводи фиксированную границу утра" in recap
    assert "UTC и служебные метки" in recap

    # запрет §1.1: никаких литеральных фраз запроса как триггеров
    low = rules.casefold()
    for phrase in ("проанализируй мои сообщения", "мои сообщения",
                   "я злобный", "злобный", "в чате"):
        assert phrase not in low, phrase

    # правила 1-3 — байт-в-байт из замороженного R3b; правило 4 расширено
    # W2 (семантика поиска); правила 5-6 и 9 не менялись.
    assert cp._DIRECT_L1_PLANNER_RULES_R3B.split(
        "4. capabilities_needed")[0] == rules.split("4. capabilities_needed")[0]
    assert rules.split("7. Сначала определи")[0].split(
        "5. needs_clarification")[1] == \
        cp._DIRECT_L1_PLANNER_RULES_PA5W2.split(
            "7. Сначала определи")[0].split("5. needs_clarification")[1]
    # текст владельца (контракт §4.1) не менялся
    assert cp._DIRECT_L1_CLARIFICATION_CONTRACT in \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT


def test_analysis_texts_do_not_impose_length():
    """Глубина не задаёт длину: в точных текстах нет приказов объёма."""
    for text in (psb.ANALYSIS_DIRECTIVE_TEXT, psb.ANALYSIS_WRITER_TEXT):
        low = text.casefold()
        for banned in ("полностью", "полный отчёт", "полный отчет",
                       "не сжимай", "ничего не выбрасывай",
                       "обязательно", "минимум", "максимум",
                       "не менее", "не более"):
            assert banned not in low, (banned, text[:60])
    # «соразмерно запросу» — прямая формулировка §1.1
    assert "соразмерно запросу" in psb.ANALYSIS_DIRECTIVE_TEXT


# ── 2. Слепок/лестница (ADR-1013-3) ────────────────────────────────────────

def test_l1_prev_snapshot_is_previous_rule_bytes():
    prev = cp.PREV_DIRECT_L1_PLANNER_P0CS
    assert prev == (cp._DIRECT_L1_PLANNER_BASE_R3
                    + cp._DIRECT_L1_CLARIFICATION_CONTRACT
                    + cp._DIRECT_L1_CONTINUATION_R3B
                    + cp._DIRECT_L1_PLANNER_RULES_P0CS)
    # ровно прежние активные байты (пин из прежнего теста миграции)
    assert len(prev) == 8574 and _sha12(prev) == "8ef75b632d12"
    assert prev != cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    # прежнее правило 7 (объектная оценка) осталось только в слепке
    assert "7. Просьба оценить человека" in cp._DIRECT_L1_PLANNER_RULES_P0CS
    assert "7. Просьба оценить человека" not in cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    # R3b не тронут
    assert cp.PREV_DIRECT_L1_PLANNER_R3B == (
        cp._DIRECT_L1_PLANNER_BASE_R3 + cp._DIRECT_L1_CLARIFICATION_CONTRACT
        + cp._DIRECT_L1_CONTINUATION_R3B + cp._DIRECT_L1_PLANNER_RULES_R3B)
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_R3B) == "6c2ddc17c998"


def test_l1_prev_p0cs2_is_previous_active_bytes():
    """Лестница ред.4: P0CINTR2 — ровно активные байты редакции 3
    (9391/``ca1ba3049991`` — канон живого прогона `probes_final5-rerun.md`),
    P0CINT — редакция 2 (9288/``23aae0c9499d``), P0CS2 — редакция 1
    (``f6f5d3b1fc1d``), R3b/P0CS не изменены."""
    prev4 = cp.PREV_DIRECT_L1_PLANNER_P0CINTR2
    assert prev4 == (cp._DIRECT_L1_PLANNER_BASE_R3
                     + cp._DIRECT_L1_CLARIFICATION_CONTRACT
                     + cp._DIRECT_L1_CONTINUATION_R3B
                     + cp._DIRECT_L1_PLANNER_RULES_P0CINTR2)
    assert len(prev4) == 9391 and _sha12(prev4) == "ca1ba3049991"
    prev3 = cp.PREV_DIRECT_L1_PLANNER_P0CINT
    assert prev3 == (cp._DIRECT_L1_PLANNER_BASE_R3
                     + cp._DIRECT_L1_CLARIFICATION_CONTRACT
                     + cp._DIRECT_L1_CONTINUATION_R3B
                     + cp._DIRECT_L1_PLANNER_RULES_P0CINT)
    assert len(prev3) == 9288 and _sha12(prev3) == "23aae0c9499d"
    prev2 = cp.PREV_DIRECT_L1_PLANNER_P0CS2
    assert prev2 == (cp._DIRECT_L1_PLANNER_BASE_R3
                     + cp._DIRECT_L1_CLARIFICATION_CONTRACT
                     + cp._DIRECT_L1_CONTINUATION_R3B
                     + cp._DIRECT_L1_PLANNER_RULES_P0CS2)
    assert len(prev2) == 9145 and _sha12(prev2) == "f6f5d3b1fc1d"
    for prev in (prev2, prev3, prev4):
        assert prev != cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    # POST-ASAP5 W1: активный канон ред.5 = байты ред.4 (PA5W1, прежний
    # пин 422e9d73d316) + секция «ИЗМЕНЕНИЕ ЗАДАЧИ И ВОЗРАЖЕНИЯ»
    prev5 = cp.PREV_DIRECT_L1_PLANNER_PA5W1
    assert prev5 == (cp._DIRECT_L1_PLANNER_BASE_R3
                     + cp._DIRECT_L1_CLARIFICATION_CONTRACT
                     + cp._DIRECT_L1_CONTINUATION_R3B
                     + cp._DIRECT_L1_PLANNER_RULES)
    assert len(prev5) == 9750 and _sha12(prev5) == "422e9d73d316"
    # POST-ASAP5 W2: слепок ред.5 (= байты W1) и активный канон ред.6
    # (правило 4 + поиск)
    prev6 = cp.PREV_DIRECT_L1_PLANNER_PA5W2
    assert prev6 == (cp._DIRECT_L1_PLANNER_BASE_R3
                     + cp._DIRECT_L1_CLARIFICATION_CONTRACT
                     + cp._DIRECT_L1_CONTINUATION_R3B
                     + cp._DIRECT_L1_INTENT_UPDATE_PA5
                     + cp._DIRECT_L1_PLANNER_RULES)
    assert _sha12(prev6) == "902dd00edf52"
    # ASAP-EVIDENCE-ROUTING-01 v3 (волна 5): активные байты = канон W2 +
    # секция «ВНЕШНИЕ УТВЕРЖДЕНИЯ» (стабильный слепок EVR0 = 14743d288ea3).
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_EVR0) == "14743d288ea3"
    # EVOL W17: слепок EVR1 = прод 2.58.147 (eb496e938c49), активные байты —
    # ревизия EVR2 (контракт двух фаз «саммари/проверка»).
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_EVR1) == "eb496e938c49"
    # UNIFIED-REPLY UR-06/UR-03: слепок EVR3 — прежние активные байты
    # ef61a9dd6798; EVR4 — ось поиска (8d172f40241d); RLR-03.3: активные
    # байты — ревизия EVR5 с полем preserve_source_facts.
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_EVR3) == "ef61a9dd6798"
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_EVR4) == "8d172f40241d"
    # P0-GOAL-MEDIA (25.11.2026): слепок EVR6 — прежние активные байты
    # (619290834387), ревизия P0GM — правило 7 (продукт vs материал)
    # + поле final_goal + абзацы цели/медиа (ce6931304b24);
    # P0T-REPLY-01: прежние активные байты R4 (SC0) — 64a80fb8c4ff.
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_EVR6) == "619290834387"
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_P0GM) == "ce6931304b24"
    # LP-ARCH A (04.12.2026): активные байты — SC12 + форма доставки.
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_SC12) == "8e6536a6226d"
    # LP-REQUEST-KIND-01 (05.12.2026): активные байты — SC14 + категория.
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_SC14) == "1d3fac099fb2"
    # DIRECT-CHAT-SPEECH-01 (06.12.2026): активный канон — SC15-редакция
    # пересказа/хронологии/предмета; прежние байты SC14 сохранены слепком.
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_SC15) == "9c0468a30fd4"
    assert _sha12(cp.PREV_DIRECT_L1_PLANNER_SC17) == "cf262e9d6386"
    assert _sha12(cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) == "5c9dee8a084a"
    # усиление не отменило прежние ветки
    assert "response_act=research" in prev2
    # ступень вперёд и цель отката указывают на новый слепок
    steps = dict(pm.PROMPT_MIGRATIONS[
        "prompts.direct_l1_planner_system_prompt"])
    assert steps[prev6] == cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert steps[prev5] == cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert steps[prev4] == cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert steps[prev3] == cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert steps[prev2] == cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert steps[cp.PREV_DIRECT_L1_PLANNER_P0CS] == \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert steps[cp.PREV_DIRECT_L1_PLANNER_R3B] == \
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    # EVOL W17: верхняя ступень отката снимает контракт двух фаз → байты
    # прода 2.58.147 (EVR1); далее Волна 5 — EVR1 → EVR0 (канон ред.6), W2.
    # ASAP-FC-VOICE-01 / B: верхняя ступень снимает ТОЛЬКО правило профиля
    # решений → байты прода 2.58.148 (EVR2); затем EVR2 → EVR1 (2.58.147).
    # UNIFIED-REPLY UR-06/UR-03: верхняя ступень снимала ТОЛЬКО ось поиска →
    # байты EVR3, ниже — прежний стек. RLR-03.3: затем верхняя ступень —
    # снятие поля preserve_source_facts → байты EVR4, ось поиска ниже.
    # VMQ-MEM-TIME (§2): ступень снятия memory_scope — байты EVR5; P0-GOAL-MEDIA
    # (25.11.2026): ступень снимает ревизию P0GM → байты EVR6, ниже —
    # прежний стек (правило 7 и поле memory_scope остаются в EVR6).
    # P0T-REPLY-01 (28.11.2026): верхняя ступень снимает ТОЛЬКО секцию участия
    # R4 → байты прода 2.58.273 (P0GM); далее P0GM → EVR6.
    # LP-12-B: верхняя ступень — SC12 → SC0; далее прежний стек.
    rollback = pm.ROLLBACK_MIGRATIONS[
        "prompts.direct_l1_planner_system_prompt"]
    # LEXR-1 (04.12.2026): верхняя ступень снимает ТОЛЬКО предложение формы
    # из правила 8 -> SC13; LP-ARCH A снимает форму доставки -> SC12;
    # далее прежний стек.
    # LP-REQUEST-KIND-01 (05.12.2026): верхняя ступень снимает категорию
    # запроса -> SC14; далее прежний стек (LEXR-1 -> SC13, LP-ARCH A -> SC12).
    assert rollback[:22] == [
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
        (cp.PREV_DIRECT_L1_PLANNER_EVR0, prev6),
        (prev6, prev5),
        (prev5, prev4),
        (prev4, prev3),
    ]


# ── 3. Payload: research 1×1, answer 0×0, без дублей ────────────────────────

def test_research_compact_payload_has_exact_texts_once():
    plan = _plan(extent="compact", structure="answer")
    assert l1.analysis_directive_needed(plan) is True
    system, block, payload = _payload(plan)
    assert block.strip()                      # plan-блок несёт тексты
    assert payload.count(psb.ANALYSIS_DIRECTIVE_TEXT) == 1
    assert payload.count(psb.ANALYSIS_WRITER_TEXT) == 1
    assert system.count(psb.ANALYSIS_DIRECTIVE_TEXT) == 0


def test_answer_short_reply_has_no_analysis_texts():
    plan = _plan(response_act="answer", extent="compact", structure="chat")
    assert l1.analysis_directive_needed(plan) is False
    system, block, payload = _payload(plan)
    assert payload.count(psb.ANALYSIS_DIRECTIVE_TEXT) == 0
    assert payload.count(psb.ANALYSIS_WRITER_TEXT) == 0
    assert psb.ANALYSIS_DIRECTIVE_TEXT not in block


def test_research_auto_keeps_single_mode_source():
    """research без extent-блока: режим serious даёт нейтральный mode-блок,
    точные тексты несёт ТОЛЬКО plan-блок (ровно 1×1, без дубля)."""
    plan = _plan(extent="auto", structure="answer")
    assert l1.plan_response_mode(plan) == "serious"
    assert l1.analysis_directive_needed(plan) is True
    system, block, payload = _payload(plan)
    assert psb.ANALYSIS_DIRECTIVE_TEXT in block
    assert system.count(psb.ANALYSIS_DIRECTIVE_TEXT) == 0
    assert payload.count(psb.ANALYSIS_DIRECTIVE_TEXT) == 1
    assert payload.count(psb.ANALYSIS_WRITER_TEXT) == 1


def test_research_mode_is_serious_not_deep_research():
    """Не deep_research: PG-кастом режима может вернуть старый приказ
    «выведи отчёт полностью» (дефект эссе), а exact-тексты уже даёт план."""
    for extent in ("compact", "normal", "auto", "detailed"):
        plan = _plan(extent=extent)
        assert l1.plan_response_mode(plan) == "serious", extent
    # report по-прежнему deep_research (явная форма отчёта — не этот дефект)
    assert l1.plan_response_mode(
        _plan(extent="detailed", structure="report")) == "deep_research"
