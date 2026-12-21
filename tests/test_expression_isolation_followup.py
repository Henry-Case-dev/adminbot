# -*- coding: utf-8 -*-
"""FIX-CORRECTIVE-FOLLOWUP (21.10.2026, §1-2) — изоляция Expression.

Требование владельца: регулирование нецензурной лексики принадлежит ТОЛЬКО
слою ``<Expression_Settings>``. Personality Core (полная/компактная),
активные каноны Direct/Checkup/Summary/Factcheck/Search/Youtube/Web, канон
L1-планера и каноны ностальгии НЕ содержат инструкций о мате (разрешение/
запрет/частота/уместность/обязательность). Замороженные PREV/LEGACY-слепки
(источники лестницы миграций) сознательно НЕ проверяются — они вне
effective-слоя и нужны для распознавания прод-значений.

Директивы трёх режимов Expression зафиксированы байт-в-байт
(test_samples_fewshot::test_section2_texts_are_byte_exact).

TEST-LIFECYCLE: CONTRACT owner=FIX-CORRECTIVE-FOLLOWUP/Expression-isolation
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from services import mca_expression as ex  # noqa: E402
from services import prompt_registry as pr  # noqa: E402
from services.chat_prompts import (  # noqa: E402
    CHAT_SYSTEM_PROMPT,
    DIRECT_L1_PLANNER_SYSTEM_PROMPT,
    DIRECT_VERBALIZER_SYSTEM_PROMPT,
    PERSONALITY_CORE_COMPACT_TEXT,
    PERSONALITY_CORE_FULL_TEXT,
)
from services.checkup_prompts import CHECKUP_SYSTEM_PROMPT  # noqa: E402
from services.factcheck_prompts import (  # noqa: E402
    FACTCHECK_SYSTEM_PROMPT,)
from services.nostalgia_prompts import (  # noqa: E402
    NOSTALGIA_CORE_CANON,
    NOSTALGIA_PROMPT,
)
from services.search_prompts import SEARCH_SYSTEM_PROMPT  # noqa: E402
from services.summary_prompts import SYSTEM_PROMPT  # noqa: E402
from services.web_prompts import WEBPAGE_SYSTEM_PROMPT  # noqa: E402
from services.youtube_prompts import (  # noqa: E402
    YOUTUBE_SYSTEM_PROMPT,
    YOUTUBE_VIDEO_SYSTEM_PROMPT,
)

#: Словесные формы мата (по границе слова: «форматный»/«материал» — нет).
_MAT_WORD_RE = re.compile(r"\bмат(а|у|е|ом|ов|ами|ах)?\b", re.IGNORECASE)

#: Явные мат-разрешения прежних канонов (не должны вернуться ни в каком виде).
_LEGACY_PERMISSIONS = (
    "Разрешен мат",
    "мат не вставляется насильно",
    "без мата» переопределяет",
)

#: P0-CHECKUP (24.10.2026, addendum §2): фраза-указатель юрисдикции в целевом
#: жанровом каноне Checkup — «частота мата и резкость — из Expression». Это НЕ
#: регулирование частоты, а явная передача права слою Expression; прежние
#: мат-инструкции канона при этом остаются запрещены (см. _LEGACY_PERMISSIONS).
_EXPRESSION_JURISDICTION = "частота мата и резкость — из Expression"


def _without_expression_jurisdiction(text: str) -> str:
    return str(text or "").replace(_EXPRESSION_JURISDICTION, "")


def _active_speech_canons() -> dict[str, str]:
    """Активные пользовательские каноны (effective-слой, код-дефолты)."""
    canons: dict[str, str] = {
        "direct_chat": CHAT_SYSTEM_PROMPT,
        "direct_verbalizer": DIRECT_VERBALIZER_SYSTEM_PROMPT,
        "l1_planner": DIRECT_L1_PLANNER_SYSTEM_PROMPT,
        "checkup": CHECKUP_SYSTEM_PROMPT,
        "summary": SYSTEM_PROMPT,
        "factcheck": FACTCHECK_SYSTEM_PROMPT,
        "search": SEARCH_SYSTEM_PROMPT,
        "youtube": YOUTUBE_SYSTEM_PROMPT,
        "youtube_video": YOUTUBE_VIDEO_SYSTEM_PROMPT,
        "webpage": WEBPAGE_SYSTEM_PROMPT,
        "core_full": PERSONALITY_CORE_FULL_TEXT,
        "core_compact": PERSONALITY_CORE_COMPACT_TEXT,
        "nostalgia_prompt": NOSTALGIA_PROMPT,
        "nostalgia_core": NOSTALGIA_CORE_CANON,
        "expression_header": ex.EXPRESSION_HEADER,
    }
    return canons


def test_no_profanity_regulation_outside_expression():
    """В активных канонах нет ни слова о мате; правила частоты — только
    директивы Expression (тексты режимов проверены отдельно байт-в-байт)."""
    for name, text in _active_speech_canons().items():
        checked = _without_expression_jurisdiction(text)
        hit = _MAT_WORD_RE.search(checked)
        assert hit is None, f"{name}: мат-регулирование вернулось: {hit.group(0)!r}"
        for legacy in _LEGACY_PERMISSIONS:
            assert legacy not in text, (name, legacy)


def test_expression_is_the_only_profanity_owner():
    """Единственный легальный носитель темы — слой Expression."""
    layer = ex.render_expression_text(
        ex.resolve_effective({"profanity": "frequent"}, None))
    assert _MAT_WORD_RE.search(layer) is not None  # директива на месте
    assert "Мат:" in layer
    # заводские значения остальных контролов не упоминают мат
    for control, modes in ex.CONTROL_INSTRUCTIONS.items():
        if control == "profanity":
            continue
        for instruction in modes.values():
            assert _MAT_WORD_RE.search(instruction) is None, control


def test_factory_texts_registered_set_has_no_mat_outside_expression():
    """Весь заводской набор реестра (factory_texts) чист от мат-регулирования.
    Исключения — МАШИННЫЕ стадии (речь не пишут; упоминание мата — граница
    юрисдикции/покрытия данных, не инструкция о речи):
      * ``memory.extract`` — JSON-экстрактор конфликтов («извлекай суть
        конфликтов даже если там мат» — покрытие данных, а не речь бота);
      * ``summary.recheck``-семантика живёт вне реестра, но аналогично:
        валидатору стилей предписано НЕ браковать мат (юрисдикция —
        Expression), это не мат-правило речи.
    Двойная проверка от «тихого» возврата темы в пользовательские каноны."""
    allowed_blocks = frozenset({"memory.extract", "summary.l2.reviewer"})
    for block_id, text in pr.factory_texts().items():
        if block_id in allowed_blocks:
            continue
        hit = _MAT_WORD_RE.search(_without_expression_jurisdiction(text))
        assert hit is None, (block_id, hit.group(0) if hit else "")
        for legacy in _LEGACY_PERMISSIONS:
            assert legacy not in text, (block_id, legacy)


def test_fingerprint_constant_matches_recomputed_registry():
    """FACTORY_SET пересчитан после правки канонов (бампы задокументированы
    в prompt_registry: … -> 3507bd6f92eb -> 553a281fe2fd -> fd4e88754749;
    W1-бамп 22.10.2026: Core full/compact v3 (§3.2/§3.3), Direct tool phase
    (§3.6), Direct L2 writer (§3.1), L1 «ВЫБОР УЧАСТИЯ» (§3.7),
    factcheck-вербализатор без identity — PREV_*_W1-слепки + ступени;
    ASAP 2-бамп 23.10.2026: контракт уточнений L1 (§4.1 asap2 source) +
    абзацы §4.2 в «КАК ПИСАТЬ» — PREV_DIRECT_L1_PLANNER_W1 /
    PREV_CHAT_VERBALIZER_W1_31, changed = 2; R3-бамп — секция участия
    (PREV_DIRECT_L1_PLANNER_CLAR); R3b-бамп 23.10.2026: усиление
    продолжения §4.1 + граница истории L2 — PREV_DIRECT_L1_PLANNER_R3 /
    PREV_CHAT_VERBALIZER_CLAR, changed = 2)."""
    assert pr.factory_set_fingerprint() == pr.FACTORY_SET_SHA256_12
    # SPEECH-P0-B2 (25.10.2026): бамп набора — L2 (без причинной
    # драматургии) + lore.init/merge/story (только факты, без «эпичности»).
    # ASAP5 W1-бамп 27.10.2026 (source-2026-10-26 §4/§6/§8): канон
    # internal.nostalgia.candidate — директива владельца §8 дословно,
    # provenance «Переслано» и форма отказа ровно UNCHANGED (метка
    # nostalgia-asap5-w1-source; прежние байты R1 — PREV_*_1026).
    # POST-ASAP5 W1-бамп 27.10.2026 (§3/§7 source-2026-10-27.md): канон L1 —
    # секция «ИЗМЕНЕНИЕ ЗАДАЧИ И ВОЗРАЖЕНИЯ» (метка
    # l1-planner-intent-update; прежние байты ред.4 —
    # PREV_DIRECT_L1_PLANNER_PA5W1, 422e9d73d316).
    # POST-ASAP5 W2-бамп 27.10.2026 (§4/§5/§6 source-2026-10-27.md):
    # changed = 3 — правило 4 L1 (семантика своевременного поиска, метка
    # l1-planner-tech-reasoning, прежние байты ред.5 —
    # PREV_DIRECT_L1_PLANNER_PA5W2, 902dd00edf52), секция «ПОИСК И
    # НЕПОДТВЕРЖДЁННЫЕ ХАРАКТЕРИСТИКИ» tool phase (метка
    # toolphase-search-decision, прежние байты — PREV_CHAT_W2_SYSTEM_PROMPT),
    # секция «ТЕХНИЧЕСКИЕ РАСЧЁТЫ И ГИПОТЕЗЫ» Writer (метка
    # l2-writer-tech-reasoning, прежние байты — PREV_CHAT_VERBALIZER_PA5W2).
    # NOST-REWORK W1-бамп 27.10.2026 (NOST-01/02/04 source-2026-10-27.md):
    # канон internal.nostalgia.candidate — многолетние эпизоды + типизирован-
    # ный вердикт (метка nostalgia-nost-rework-w1; прежние байты ASAP5 —
    # PREV_*_1027, было 986108f6d63c).
    # NOST-REWORK W2-бамп 28.10.2026 (NOST-05/08/09 source-2026-10-27.md):
    # канон internal.nostalgia.candidate — литературный шаблон снят, скрытая
    # квота {max_words} удалена, «объём ≠ интересность», протокольный номер
    # блока «SAY <№>» (метка nostalgia-nost-rework-w2; прежние байты W1 —
    # PREV_*_1027W1; было 986108f6d63c, стало fbc44eb0f879).
    # EVOL-014 (30.10.2026): зарегистрированы initiative.meme.image/summary.
    # Было c1535d3d4252, стало 03776db327b4.
    # EVOL §5 W5 (31.10.2026, d036707a): +1 заводской промпт «Критический
    # разнос» (factcheck.critique.directive) → 519663a57eb6 (осознанный
    # re-pin L-F11S-1).
    # ASAP-EVIDENCE-ROUTING-01 v3 (волна 5 + review-fix 6, 01.11.2026): 3
    # фабрики Direct (L1 planner external_claims/recheck, Writer, tool phase)
    # → 724a5d420896, затем (recheck в той же невыпущенной EVR1) → de8e77a2a3f4.
    # Пин в этом файле отстал от волны 5 — приведён к фактическому значению.
    # EVOL W17 (02.11.2026): L1-планер → EVR2 (две фазы «саммари/проверка»),
    # канон Аналитика фактчека → правило фаз prefill/decode → f84baaf69559.
    # ASAP-FC-VOICE-01 / A (02.11.2026): голос жанра фактчека (вербализатор),
    # смысловые поля аналитика (factcheck.base.analyst и temporal.analyst) →
    # 033670411c73; затем одиночный канон без «торопливого письма» и без
    # приоритета «своей логики» (factcheck.base.single) → 68c915718b7d.
    # Пин переутверждён осознанно (SOUL-AMD.3.2).
    # ASAP-FC-VOICE-01 / B (02.11.2026): L1-планер → EVR3 (правило статуса
    # секции «ПРОФИЛЬ РЕШЕНИЙ») → b1c1ab5b3b68.
    # Мерж P0+P1 (evol/impl): обе ревизии активны одновременно — набор фабричных текстов пересчитан по объединению.
    # MEME-PIPELINE-REFactor-01 (03.11.2026): состав набора изменился
    # осознанно — выжимка мемов переписана без потолка длины
    # (meme-summary-nolimit-01) и добавлен блок этапа B
    # initiative.meme.joke (meme-joke-evol014); прочие каноны не тронуты.
    # RC v5 «целостность контекста ответа» (2.58.155, ревью 04.11.2026):
    # канон direct.base.l2_writer осознанно переписан на планку самопроверки и
    # пересмотра собственного ответа — l2-writer-self-correction-rca1
    # (sha12 44736968bc76); набор фабричных текстов пересчитан по этой ревизии.
    # Было 630ca46dff76, затем 54ac2b8ac34b, стало e9dc109330a8.
    # UNIFIED-REPLY UR-06/UR-03 (05.11.2026): changed = 1 — в канон L1-планера
    # добавлены функциональные поля оси поиска knowledge_origin/search_intent
    # (метка l1-planner-source-facts, sha12 2354a5cc57c4); набор пересчитан.
    # Было e9dc109330a8, стало a701aea74399 (EVR4), затем a29e68dc1de6 (EVR5, RLR-03.3).
    # Переутверждено осознанно (SOUL-AMD.3.2). FC-04 corrective: mixed/causality rules in temporal analyst+validator (branch fc/backend, 7b897c80).
    # NOST-PROACTIVE (10.11.2026, контракт шва nostalgia-seam-contract.md §2):
    # changed = 1 — internal.initiative_observer получил блок <Related_Memory>
    # и поле вердикта memory_slot (метка initiative-observer-memory-recall,
    # sha12 108f277a466f); прочие каноны байт-в-байт.
    # Было b4e8b3569ab2, стало 011c83dfac95.
    # QND-NONDET (2.58.179, 10.11.2026): 1 блок из 112 вновь изменён -
    # internal.initiative_observer → initiative-observer-qnd-veto
    # (sha12 4bb33535bad5): блок требует veto_reason. Было 011c83dfac95,
    # стало 1532c9480cd5; прежние каноны байт-в-байт.
    # VMQ-MEM-TIME (10.11.2026): changed = 1 — direct.base.l1_planner получил
    # поле memory_scope в схеме и абзац контракта (метка
    # l1-planner-memory-scope, sha12 619290834387); прочие каноны байт-в-байт.
    # Было 1532c9480cd5, стало ae40ca11c77b.
    # SMART-EXECUTION-RELIABILITY-01 release train 01 (14.11.2026): +2 блока
    # заводских канонов — direct.tool_finalize (§G) и factcheck.subject (§S13);
    # печать набора переутверждена осознанно → 330952838067.
    # SMART-CORRECTIVE-01 §8.5 (S6-PROMPT, 14.11.2026): changed = 1 — активный
    # жанр checkup.base.system очищен от устаревшего Betterstack и получил
    # смысловую границу смешанного состояния (печать 3140bb364044); прочие
    # каноны и все PREV_CHECKUP_* байт-в-байт → 2cd38b272139.
    # P0-GOAL-MEDIA (25.11.2026, P0 §2): changed = 1 — только заводской канон
    # direct.base.l1_planner (ревизия P0GM, печать ce6931304b24); печать набора
    # переутверждена осознанно → 10efa51a8dae.
    # P0T-REPLY-01 (28.11.2026, owner §190/192): changed = 1 —
    # direct.base.l1_planner SC12 (метка l1-planner-social-selection,
    # печать 8e6536a6226d) → 25c48d093c8e; прочие каноны байт-в-байт.
    # SHOP-EXEC (2.58.297): +shop.task_plan (SHOP_TASK_PLAN_SYSTEM_PROMPT)
    # → 96668e984f63, затем 627eb2221061 (2.58.297 assembly:
    # +shop.moderation.intent); SHOP-NATURAL-PURCHASE-01 → dd1012fccc71
    # (+shop.natural_purchase.intent); SHOP-AGENTIC merged: expanded
    # shop.task_plan (triggers, behavior/loop, $ref) -> pin recomputed.
    # SHOP-SCHEDULE-CALENDAR-01: calendar/weekdays/misfire, the chat wall
    # clock and the fresh-data rule in shop.task_plan -> pin recomputed.
    # PROD-AGENTIC-DELIVERY-01 (2.58.302 live P1/P3): explicit separate-message
    # delivery + server-clock clock.local/clock.utc refs in shop.task_plan.
    # SHOP-REPLAN-RECOVERY-01 (2026-12-04): shared addressee ref seam, typed
    # `needs` clarification and $ref to any earlier step; ADDRESSEE-
    # RESOLUTION-01 adds the roster refs to shop.moderation.intent; LP-ARCH A/A.5
    # adds the explicit answer-form sentence to direct.base.l1_planner ->
    # set pin recomputed once on the merged 2.58.308 registry: 2ab692443855.
    # LP-VOTING-POLICY-01 registers shop.vote_policy; IMG-ERROR-CLASS-01
    # registers three image-failure templates; LP-PLAN-INTERVAL-FORM-01 states
    # the shop.task_plan repetition contract. LP-REQUEST-KIND-01 (2026-12-05)
    # changes direct.base.l1_planner (request-category schema/rules) and removes
    # the legacy shop.natural_purchase.intent block (P6d); LP-SHOP-REACTION-01
    # adds shop.outcome.reaction -> set pin recomputed once on the assembled
    # 2.58.310 registry.
    # F2 R11: shop.task_plan teaches renewable duration_seconds for an
    # indefinite finite-personality series -> set pin recomputed.
    # DIRECT-CHAT-SPEECH-01 (06.12.2026, §§6/§7/§9): direct.base.l1_planner
    # recap/chronology/time/subject semantics (seal 47a75214b9ad) -> set pin
    # recomputed from the merged registry.
    # DIRECT-CHAT-SEMANTIC-P0-01 (06.12.2026, §15): style.format.plain_html
    # allows a requested table (seal fb84261930e2) -> set pin recomputed.
    # Release 2.58.315 merges production 2.58.314 commercial with the approved
    # speech candidate -> set pin recomputed for the merged registry.
    # SEM-P0 corrective (07.12.2026): set pin recomputed after the L1 SC17 and
    # exact-count Writer revisions.
    # LP-VOTING-ENGINE-01: inactive shop.vote_policy planner block removed.
    # MODERATION-MEDIA-01 (11.12.2026): the moderation capability catalogue
    # gains the media restriction/allow rows, so both factory moderation
    # prompts change (intent-07 / edit-intent-05) -> set pin recomputed.
    # SHOP-CONFLICT-MODEL-01 / SHOP-SCHEDULE-CALENDAR-01 (12.12.2026): the
    # shop.task_plan prompt gains typed claims scope and the indefinite marker
    # (plan-09), so the composed factory set is recomputed once for the final
    # text; this is a deliberate canonical pin, not a weakened guard.
    # SHOP-AGENTIC-EXECUTION-01 R8: the event grammar distinguishes a semantic
    # meaning condition from a literal substring (plan-10); the meaning-check
    # instruction is now a registered factory block too -> pin recomputed.
    assert pr.FACTORY_SET_SHA256_12 == "2902440d653b"
    # Пин — литерал сторожевой функции; вторая проверка сверяет его с
    # фактической печатью набора (неучтённая правка канона не пройдёт молча).
    assert pr.FACTORY_SET_SHA256_12 == pr.factory_set_fingerprint()

