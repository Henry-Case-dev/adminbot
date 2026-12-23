"""SOUL-1 (W2) — единый Prompt Composer: один владелец сборки речи.

Контракт: `plans/features/soul-1/design-composer-contract.md` (§2 API, §3
таксономия уровней, §4 каноническая точка инъекции Core, §5 приоритеты,
§8 регрессионные швы). Источник истины: `design-source-of-truth.md`.

Инварианты этого модуля
-----------------------
1. **Только сборка.** Композер не пишет в PG, не вызывает LLM, не шлёт
   сообщений: он принимает уже готовые значения (refs) и возвращает
   immutable ``PromptManifest`` (system/user + трасса слоёв).
2. **Никогда не бросает.** Ошибка любого источника → блок не рендерится,
   ``skip_reason`` в трассе + notable-событие; сборка продолжается
   (паритет fail-open существующих слоёв).
3. **Один блок — один владелец.** Текст блока рендерит его существующий
   владелец (канон канала, persona/SelfModel, mca_style_scope,
   mca_experience, response_extent). Композер владеет только порядком,
   учётом бюджета, провенансом и (единственной) инъекцией Core.
4. **``skip_reason`` — это и есть причина деградации.** Он заполняется,
   когда слой не отрендерен ИЛИ когда отрендерен деградировавший вариант
   (``source=legacy_persona``, ``verbilizer_modes_disabled``): тихой
   подмены без причины не существует (SOUL-15.7).
5. **Ничего лишнего в модель.** Бюджет аддитивных слоёв (Core/Expression/
   Humor/Few-Shot/Style-Hint) ограничен; вопрос пользователя, инструкция и
   tool-evidence не вытесняются никогда (``user_parts`` возвращаются
   байт-в-байт).
"""
from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import itertools
import json
import logging
import re
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Sequence

from services import mca_gates

logger = logging.getLogger(__name__)

# ═════════════════════════════════════════════════════════════════════════════
# §3 — таксономия слоёв (порядок рендера == порядок приоритета)
# ═════════════════════════════════════════════════════════════════════════════

LAYER_CHANNEL_CONTRACT = "channel_contract"
LAYER_CORE = "core"
LAYER_IDENTITY = "identity"
LAYER_SELF_MODEL_TRAITS = "self_model_traits"
LAYER_CONTEXT_LESSONS = "context_lessons"
LAYER_RESPONSE_PLAN = "response_plan"
LAYER_EXPRESSION = "expression"
LAYER_HUMOR_CRAFT = "humor_craft"
LAYER_FEW_SHOT = "few_shot"
LAYER_STYLE_POLICY_HINT = "style_policy_hint"
LAYER_CHANNEL_OUTPUT = "channel_output"

LAYER_ORDER: tuple[str, ...] = (
    LAYER_CHANNEL_CONTRACT, LAYER_CORE, LAYER_IDENTITY,
    LAYER_SELF_MODEL_TRAITS, LAYER_CONTEXT_LESSONS, LAYER_RESPONSE_PLAN,
    LAYER_EXPRESSION, LAYER_HUMOR_CRAFT, LAYER_FEW_SHOT,
    LAYER_STYLE_POLICY_HINT, LAYER_CHANNEL_OUTPUT,
)
LAYERS = frozenset(LAYER_ORDER)

# Владельцы блоков (закрытый набор, §3: «Один блок — один владелец»).
OWNERS = frozenset({
    "core", "persona", "self_model", "l1", "experience", "library",
    "style_policy", "channel", "legacy_canon",
})

# Провенанс значения (откуда эффективное значение взялось).
SOURCES = frozenset({
    "global", "chat", "participant", "topic", "default", "code", "migrated",
    "legacy_mode", "legacy_persona", "temporary",
})

# Закрытый набор причин деградации/пропуска (§2 LayerTrace.
# skip_reason + W2-расширения для честных OFF-веток).
SKIP_REASONS = frozenset({
    "",
    # channel
    "channel_contract_missing", "channel_output_not_required",
    # core
    "core_absent", "core_disabled", "core_read_error",
    "already_rendered_metadata", "personality_read_error",
    # identity / SelfModel
    "identity_absent", "identity_read_error", "persona_disabled",
    "character_layers_disabled", "self_model_absent",
    "self_model_folded_into_identity",
    # A full temporary personality replaces the permanent character/voice
    # instead of being mixed with incompatible traits, examples or style.
    "replaced_by_temporary_personality",
    # context_lessons
    "lessons_absent", "lessons_unavailable", "style_requests_absent",
    "style_scope_disabled", "speech_absent", "character_speech_disabled",
    # response plan
    "response_plan_absent", "response_plan_disabled",
    "verbilizer_modes_disabled",
    # ASAP-FC-VOICE-01 / A: жанровые причины — публичный Writer жанра не
    # получает L1-план и приёмы юмора Direct, а личность здесь уже задана
    # Core (иначе два описания личности в одном payload).
    "no_l1_plan_in_genre", "duplicate_of_persona", "genre_argued_analysis",
    # expression / humor / few-shot / style policy
    "expression_absent", "expression_disabled",
    "expression_examples_absent", "expression_examples_disabled",
    # ADD-EXP (BLOCK-1): строки режима есть, но владелец их не утверждал —
    # в runtime не идут, причина видна в манифесте/событии.
    "not_owner_approved",
    "humor_no_strategy", "humor_disabled",
    # SPEECH-SIMPLIFY §2.2: короткая HUMOR уже вошла в базовый речевой блок;
    # отдельный слой приёма не дублирует её в payload.
    "humor_folded_into_speech_base",
    "samples_absent", "samples_disabled",
    "style_policy_absent", "style_policy_disabled", "style_policy_unavailable",
    "style_policy_read_error",
    # QUOTA-REMOVAL (ADDENDUM #3 §2.7): `budget_excluded` больше не существует —
    # искусственного бюджета инструкций нет; остаются только смысловые причины.
    "compose_error",
    "profile:machine_stage", "profile:editorial_eligibility",
    "profile:internal_silent",
})

# §2.2 — закрытый набор профилей («что вообще можно подключить»).
PROFILE_MACHINE_JSON = "machine_json"
PROFILE_SPEECH_PLAIN = "speech_plain"
PROFILE_SPEECH_RICH = "speech_rich"
PROFILE_EDITORIAL_REPORT = "editorial_report"
PROFILE_CHANNEL_TEXT_ONLY = "channel_text_only"
PROFILE_INTERNAL_SILENT = "internal_silent"

PROFILES = frozenset({
    PROFILE_MACHINE_JSON, PROFILE_SPEECH_PLAIN, PROFILE_SPEECH_RICH,
    PROFILE_EDITORIAL_REPORT, PROFILE_CHANNEL_TEXT_ONLY,
    PROFILE_INTERNAL_SILENT,
})

# Речевые профили: получают Core/Identity/Humor/Examples/Style.
_SPEECH_PROFILES = frozenset({
    PROFILE_SPEECH_PLAIN, PROFILE_SPEECH_RICH, PROFILE_CHANNEL_TEXT_ONLY,
    PROFILE_EDITORIAL_REPORT,
})
# Профили, которым РАЗРЕШЁН Core. `editorial_report` — только по явной
# редакционной eligibility владельца (owner-decisions d, ещё не выдано →
# `profile:editorial_eligibility`); `internal_silent` — по owner-decisions (b).
_CORE_PROFILES = frozenset({
    PROFILE_SPEECH_PLAIN, PROFILE_SPEECH_RICH, PROFILE_CHANNEL_TEXT_ONLY,
})

# QUOTA-REMOVAL (ADDENDUM #3 §2.7): кортеж `_BUDGET_LAYERS` удалён вместе с
# аддитивным бюджетом — приоритет слоёв задаёт порядок сборки, а не квота.

# Дефолтные причины «слоя нет» (когда ref не передан вовсе).
_ABSENT_REASON = {
    LAYER_CHANNEL_CONTRACT: "channel_contract_missing",
    LAYER_CORE: "core_absent",
    LAYER_IDENTITY: "identity_absent",
    LAYER_SELF_MODEL_TRAITS: "self_model_folded_into_identity",
    LAYER_CONTEXT_LESSONS: "lessons_absent",
    LAYER_RESPONSE_PLAN: "response_plan_absent",
    LAYER_EXPRESSION: "expression_absent",
    LAYER_HUMOR_CRAFT: "humor_no_strategy",
    LAYER_FEW_SHOT: "samples_absent",
    LAYER_STYLE_POLICY_HINT: "style_policy_absent",
    LAYER_CHANNEL_OUTPUT: "channel_output_not_required",
}

_PROFILE_REASON = {
    PROFILE_MACHINE_JSON: "profile:machine_stage",
    PROFILE_EDITORIAL_REPORT: "profile:editorial_eligibility",
    PROFILE_INTERNAL_SILENT: "profile:internal_silent",
}

# Причины-деградации/сбои для notable-событий (outcome/level/reason_code).
_OFF_REASONS = frozenset({
    "core_disabled", "persona_disabled", "character_layers_disabled",
    "style_policy_disabled", "samples_disabled", "humor_disabled",
    "expression_disabled", "expression_examples_disabled",
    "response_plan_disabled",
    "verbilizer_modes_disabled", "style_scope_disabled",
    "character_speech_disabled",
})
_ERROR_REASONS = frozenset({
    "core_read_error", "identity_read_error", "style_policy_read_error",
    "style_policy_unavailable", "lessons_unavailable",
})

#: Устаревшие служебные метки SOUL-* (INS-CONFLICT): в payload модели их быть
#: не должно. Проверка фактическая — по тексту отрендеренных блоков.
_SOUL_LABEL_RE = re.compile(r"SOUL-\d+(?:\.\d+)*")

#: Человеческие подписи слоёв для Inspector (INS-HIERARCHY). Ключ — слой из
#: закрытого набора ``LAYERS``; неизвестный слой показывается как есть.
LAYER_LABELS: Mapping[str, str] = {
    LAYER_CHANNEL_CONTRACT: "Контракт канала (L2)",
    LAYER_CORE: "Характер (Core)",
    LAYER_IDENTITY: "Личность и манера",
    LAYER_SELF_MODEL_TRAITS: "Самоощущение",
    LAYER_CONTEXT_LESSONS: "Контекст: уроки и правила",
    LAYER_RESPONSE_PLAN: "План ответа",
    LAYER_EXPRESSION: "Выражение (настройки речи)",
    LAYER_HUMOR_CRAFT: "Приём юмора",
    LAYER_FEW_SHOT: "Примеры (few shot)",
    LAYER_STYLE_POLICY_HINT: "Стиль письма",
    LAYER_CHANNEL_OUTPUT: "Формат вывода",
}

#: INS-SKIPREASON: доступный русский вместо машинного кода в основном тексте.
#: Код остаётся в диагностике (``title``/``reason_code``), не как основной
#: текст для владельца. Покрывает весь ``SKIP_REASONS``.
SKIP_REASON_LABELS: Mapping[str, str] = {
    "": "",
    "channel_contract_missing":
        "База канала не передана — этот блок не вошёл в запрос.",
    "channel_output_not_required":
        "Отдельный форматный блок этому этапу не нужен.",
    "core_absent":
        "Характер (Core) не передан — слой пуст, модель его не получила.",
    "core_disabled":
        "Характер (Core) выключен настройкой — слой не отправлен.",
    "core_read_error":
        "Характер не удалось прочитать — слой честно пропущен.",
    "identity_absent": "Описание личности не задано — слой пуст.",
    "identity_read_error":
        "Описание личности не удалось прочитать — слой пропущен.",
    "persona_disabled": "Личность (персона) выключена настройкой.",
    "character_layers_disabled":
        "Слои характера выключены — используется прежний режим.",
    "self_model_absent":
        "Самоощущение не задано, отдельного блока нет.",
    "self_model_folded_into_identity":
        "Самоощущение уже вошло в описание личности — отдельный блок не нужен.",
    "replaced_by_temporary_personality":
        "Слой заменён действующей временной личностью.",
    "lessons_absent": "Уроков и правил для этого чата нет — блок пуст.",
    "lessons_unavailable":
        "Уроки опыта недоступны (хранилище) — слой честно пропущен.",
    "style_requests_absent":
        "В сообщении нет просьб о стиле — отдельный блок не нужен.",
    "style_scope_disabled":
        "Правила «в этом чате» выключены — слой не отправлен.",
    "speech_absent":
        "Настройки речи пусты — отдельного блока нет.",
    "character_speech_disabled":
        "Настройки речи выключены — слой не отправлен.",
    "response_plan_absent":
        "План ответа не сформирован — модель получила запрос без плана.",
    "response_plan_disabled":
        "План ответа выключен — модель получила запрос без плана.",
    "verbilizer_modes_disabled":
        "Умные режимы речевого слоя выключены — использована прежняя база.",
    "no_l1_plan_in_genre":
        "План ответа принадлежит Direct: у этого жанра своя схема ответа.",
    "duplicate_of_persona":
        "Описание личности не передаётся: ту же роль уже задаёт Core.",
    "genre_argued_analysis":
        "Приёмы юмора Direct в этом жанре не подключены: жанр спорит по "
        "доказательствам, а юмор остаётся в голосе владельца.",
    "expression_absent": "Параметры манеры речи не заданы — блок пуст.",
    "expression_disabled":
        "Параметры манеры речи выключены — слой не отправлен.",
    "expression_examples_absent":
        "Примеры не выбраны: нет подходящих подтверждённых примеров.",
    "expression_examples_disabled":
        "Библиотека примеров выключена — примеры не отправлены.",
    "not_owner_approved":
        "Владелец не утвердил этот текст — в запрос он не идёт.",
    "humor_no_strategy":
        "Приём юмора на этот ход не выбран — отдельного блока нет.",
    "humor_disabled":
        "Приёмы юмора выключены — слой не отправлен.",
    "samples_absent":
        "Примеры не выбраны: нет подходящих подтверждённых примеров.",
    "samples_disabled":
        "Библиотека примеров выключена — примеры не отправлены.",
    "style_policy_absent":
        "Активных правил стиля письма нет — блок пуст.",
    "style_policy_disabled":
        "Правила стиля письма выключены — слой не отправлен.",
    "style_policy_unavailable":
        "Правила стиля письма недоступны — слой честно пропущен.",
    "style_policy_read_error":
        "Правила стиля письма не удалось прочитать — слой пропущен.",
    "compose_error":
        "Сборка слоя не удалась — отправлена только база канала.",
    "profile:machine_stage":
        "Машинный этап: личность и стиль к этому вызову не относятся.",
    "profile:editorial_eligibility":
        "Редакционный профиль ждёт разрешения владельца — Core не подключён.",
    "profile:internal_silent":
        "Служебный молчаливый профиль: ответ в чат не формируется.",
}


def layer_label(layer: Any) -> str:
    """Человеческое имя слоя (INS-HIERARCHY); неизвестный — как есть."""
    code = str(layer or "")
    return LAYER_LABELS.get(code, code or "—")


def skip_reason_label(code: Any) -> str:
    """Человеческая причина пропуска (INS-SKIPREASON); код — не текст."""
    key = str(code or "")
    if not key:
        return ""
    known = SKIP_REASON_LABELS.get(key)
    if known:
        return known
    # Незнакомый код не выдумываем: честно показываем его как технический.
    return "Слой пропущен (техническая причина: %s)." % key

# ═════════════════════════════════════════════════════════════════════════════
# Оценка и хеши
# ═════════════════════════════════════════════════════════════════════════════


def estimate_tokens(text: str) -> int:
    """Тот же оценщик, что в Experience (``mca_experience._estimate_tokens``).

    4 символа ≈ токен; отдельного счётчика композер не заводит.
    """
    return max(1, (len(str(text or "")) + 3) // 4)


def sha12(text: str) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()[:12]


def _sha16(text: str) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()[:16]


def identity_revision_from_text(text: str) -> str:
    """Ревизия рендера личности (меняется вместе с текстом персоны)."""
    return _sha16(text)


def _norm_for_compare(text: str) -> str:
    """Нормализация для детекта дубля owner-характера (SOUL-03.6)."""
    out: list[str] = []
    for ch in str(text or "").casefold():
        if ch.isalnum() or ch in " ":
            out.append(ch)
        elif ch in "\n\t":
            out.append(" ")
    return " ".join("".join(out).split())


# ═════════════════════════════════════════════════════════════════════════════
# Типизированный вход (§2 API)
# ═════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class Block:
    """Готовый блок от своего владельца.

    Пустой ``text`` + непустой ``skip_reason`` — легальная трасса
    «блок выключен/недоступен»: манифест покажет причину, текст в модель
    не поедет.
    """

    block_id: str
    text: str = ""
    owner: str = ""
    source: str = "code"
    revision: str = ""
    enabled: bool = True
    skip_reason: str = ""


@dataclass(frozen=True)
class CoreRef:
    """Personality Core (§2.1) — отдельный аддитивный слой."""

    text: str = ""
    revision: str = ""
    source: str = "global"
    document_revision: str = ""
    detail_level: str = "compact"
    compact_words: int = 0
    origin: str = "owner_edit"
    enabled: bool = True
    skip_reason: str = ""
    #: Почему действует именно эта редакция (закрытый набор
    #: ``prompt_registry.CORE_DETAIL_REASONS``): выбор владельца, заводской
    #: дефолт или бюджет контекста. Видно в манифесте слоя ``core``.
    detail_reason: str = ""
    #: Провенанс оплаченной временной личности: чат/заказ/директива/срок.
    #: Только для ``source="temporary"``; не участвует в тексте промпта и не
    #: даёт никаких полномочий.
    chat_id: int = 0
    order_id: str = ""
    directive_id: str = ""
    expires_at: float = 0.0
    #: Truthful read-time state/diagnostics of the temporary overlay:
    #: active/absent/expired/cleared/disabled/invalid/unavailable/base.
    resolution_state: str = ""
    degraded: bool = False
    degradation: str = ""


@dataclass(frozen=True)
class IdentityRef:
    """Имя/биография/устойчивые отношения/owner style (слой 3)."""

    text: str = ""
    revision: str = ""
    source: str = "chat"
    skipped: str = ""
    enabled: bool = True


@dataclass(frozen=True)
class SelfModelRef:
    """Проверенные изменяемые черты (слой 4), если рендерятся отдельно."""

    text: str = ""
    revision: str = ""
    source: str = "chat"


@dataclass(frozen=True)
class PlanRef:
    """ResponsePlan/L1Plan: extent/structure/tone/delivery_hint/comic_strategy.

    ``extent`` — значение как есть (например ``one_word``): композер
    переносит его строкой и НЕ подменяет алиасом (W3 доводит до payload).
    """

    text: str = ""
    revision: str = ""
    source: str = "l1"
    extent: str = ""
    structure: str = ""
    tone: str = ""
    comic_strategy: str = ""
    enabled: bool = True
    skip_reason: str = ""


@dataclass(frozen=True)
class StylePolicyRef:
    """Снимок effective_style_policy (W3) — в W2 только hint + версия."""

    hint: str = ""
    revision: str = ""
    source: str = "default"
    rule_count: int = 0
    soft_count: int = 0
    enabled: bool = True
    skip_reason: str = ""
    #: ASAP3 §1.5: фактический состав hint (всего/включено/исключено) и
    #: действующий лимит (0 = без ограничения).
    hint_total: int = 0
    hint_included: int = 0
    hint_excluded: tuple = ()
    hint_limits: tuple = ()
    hint_limited_by: str = ""
    hint_truncated: bool = False


@dataclass(frozen=True)
class ExpressionSettings:
    """Owner-контролы интенсивности/формы собственной речи (soft).

    ADD-EXP: ``mode`` — канонический effective-режим ``profanity``
    (``inherit``/``off``/``occasional``/``frequent``; код, не текст) для
    диагностики/трасс; текст слоя рендерит единственный владелец
    ``services.mca_expression`` (preview == бой).
    """

    text: str = ""
    revision: str = ""
    source: str = "global"
    label: str = ""
    enabled: bool = True
    skip_reason: str = ""
    mode: str = ""


@dataclass(frozen=True)
class HumorStrategy:
    """Приём юмора (SOUL-06/W4): не личность, 0 доп. LLM-вызовов."""

    text: str = ""
    technique: str = ""
    revision: str = ""
    source: str = "library"
    enabled: bool = True
    skip_reason: str = ""


@dataclass(frozen=True)
class LessonRef:
    """Один блок проверенных уроков (owner mca_experience)."""

    block_id: str = "verified_lessons"
    text: str = ""
    revision: str = ""
    source: str = "chat"
    lesson_ids: tuple[int, ...] = ()
    enabled: bool = True
    skip_reason: str = ""


@dataclass(frozen=True)
class SampleRef:
    """Блок few-shot примеров (Sample Library, W4)."""

    block_id: str = "few_shot"
    text: str = ""
    revision: str = ""
    source: str = "global"
    library_version: str = ""
    technique: str = ""
    reason: str = ""
    enabled: bool = True
    skip_reason: str = ""


@dataclass(frozen=True)
class GateState:
    """Резолвнутые оси (env-emergency AND product-toggle; per-chat где можно)."""

    # ── новые оси SOUL-1/W2 (без дублей существующих рубильников) ──────────
    unified_composer_enabled: bool = False
    character_core_enabled: bool = True
    speech_style_policy_enabled: bool = True
    humor_library_enabled: bool = False
    humor_feedback_enabled: bool = False
    #: W4 (SOUL-06.7): ось ремесла юмора. OFF → слой приёмов не рендерится
    #: (`humor_disabled`), Core/Identity/Style/Samples не затронуты.
    humor_craft_enabled: bool = False
    #: ADD-EXP §3.3: своя env-ось few-shot набора регистра речи (kill-switch,
    #: default ON). OFF → блок `expression_examples` не рендерится
    #: (`expression_examples_disabled`); слой инструкции «Выражения» жив.
    expression_examples_enabled: bool = True
    # ── существующие оси (композер их уважает, не переопределяет) ──────────
    persona_enabled: bool = True
    character_layers_enabled: bool = True
    smart_verbalizer_modes_enabled: bool = True
    response_plan_enabled: bool = True

    def as_flags(self) -> dict[str, bool]:
        return dict(dataclasses.asdict(self))


@dataclass(frozen=True)
class PromptPlan:
    """Типизированный вход композера (закрытый набор профилей §2.2)."""

    profile: str = PROFILE_MACHINE_JSON
    writer: str = ""
    chat_id: int = 0
    channel: str = "plain"
    html_safe: bool = False
    run_id: str | None = None
    base_prompt: str = ""
    base_source: str = "default"
    #: M1-C (R4-F02): реестровый блок-владелец базового текста. Нужен, чтобы
    #: fail-open-фолбэк нёс провенанс (`channel_canon` → block_id базового
    #: блока) и `guard_manifest` мог отказать. Пусто — база вне реестра
    #: (код-канон жанра, machine-профиль), отказ неприменим.
    base_block_id: str = ""
    include_mode_block: bool = True
    response_mode: str = ""
    core: CoreRef | None = None
    identity: IdentityRef | None = None
    self_model: SelfModelRef | None = None
    response_plan: PlanRef | None = None
    expression: ExpressionSettings | None = None
    #: ADD-EXP §3.2/§3.3: few-shot набор регистра речи (owner `core`, слой
    #: `few_shot`, ДО humor-примеров). Пусто → честная причина
    #: `expression_examples_absent` в манифесте.
    expression_examples: tuple[SampleRef, ...] = ()
    humor: HumorStrategy | None = None
    #: ASAP-FC-VOICE-01 / A: явная жанровая причина отсутствия приёмов юмора.
    #: Пусто → прежняя логика осей (`humor_disabled`/`humor_no_strategy`).
    humor_skip_reason: str = ""
    #: ``<Speech_Base>`` (короткая манера/юмор/длина/достоверность). ``None``
    #: → прежняя эвристика сборки (речевые профили, кроме функциональных
    #: Writer'ов); ``True``/``False`` → явное решение вызывающего. Нужен
    #: новому единому речевому шву: жанровый публичный Writer получает ту же
    #: базовую манеру, что и раньше через ``speech_owner_block``.
    include_speech_base: bool | None = None
    lessons: tuple[LessonRef, ...] = ()
    samples: tuple[SampleRef, ...] = ()
    style_policy: StylePolicyRef | None = None
    scoped_requests: tuple[Block, ...] = ()
    speech: Block | None = None
    user_parts: tuple[str, ...] = ()
    gates: GateState | None = None
    #: EVOL v5 §4.5: представление контекста, фактически ушедшего в user-часть
    #: (``internal`` | ``writer``), и run-манифест проекции — аддитивно.
    context_representation: str = ""
    speech_projection: Mapping = field(default_factory=dict)
    #: EVOL v5 §12.4 (DIRECT-SELF-CORRECTION-01): КОД-факты рамки возражения
    #: (``link``/``subject``/наличие первоисточника/семантическая привязка/
    #: числа счёта) — защищённый prompt-manifest прогона. Текстов участников
    #: здесь нет: только коды и счётчики (§9.4).
    self_correction: Mapping = field(default_factory=dict)
    #: Metadata of layers already present in a reused/composed request (by
    #: layer name, never by searching prompt text).  A pre-rendered role
    #: layer is not injected a second time.
    pre_rendered_layers: Mapping = field(default_factory=dict)


@dataclass(frozen=True)
class LayerTrace:
    """Трасса одного блока (§2 LayerTrace)."""

    layer: str
    block_id: str
    owner: str = ""
    source: str = "code"
    revision: str = ""
    chars: int = 0
    tokens: int = 0
    rendered: bool = False
    skip_reason: str = ""
    conflict: str = ""
    #: Уточнение провенанса блока (без текста промпта): например выбор
    #: редакции Core (`level=… reason=… origin=… doc=…`).
    detail: str = ""
    #: ТОЧНЫЙ текст включённого блока (только ``rendered=True``). Живёт в
    #: манифесте in-memory (owner-debug, INS-HIERARCHY); в события/телеметрию
    #: НЕ попадает — ``manifest_for_events``/``render_effective_layers``
    #: собирают поля явно.
    text: str = ""


@dataclass(frozen=True)
class ConflictRecord:
    """Исход конфликта (закрытый набор §5) с провенансом."""

    conflict_id: str
    outcome: str
    layer: str
    block_id: str
    detail: str = ""
    provenance: str = ""


CONFLICT_OUTCOMES = frozenset({
    "keep_stronger", "exempted_protected", "repaired", "conflict_reported",
    "denied",
})


@dataclass(frozen=True)
class PromptManifest:
    """Результат сборки: immutable снимок хода."""

    system: str
    user_parts: tuple[str, ...] = ()
    layers: tuple[LayerTrace, ...] = ()
    versions: Mapping[str, str] = field(default_factory=dict)
    flags: Mapping[str, bool] = field(default_factory=dict)
    conflicts: tuple[ConflictRecord, ...] = ()
    manifest_id: str = ""
    profile: str = ""
    writer: str = ""
    chat_id: int = 0
    run_id: str | None = None
    tokens_total: int = 0
    #: EVOL-REPLY-CONTEXT-INTEGRITY-01 v5 (§4.5/§9.4): КАКОЕ представление
    #: контекста реально ушло в user-часть этого хода — ``internal`` (сырой
    #: машинный канон с `tg:/msg:/fact:`) или ``writer`` (речевая проекция с
    #: метками). Пусто — вызывающий не сообщил (речевые слои system его не
    #: определяют). Манифест пишет ФАКТ, а не намерение (§9.3 п.7).
    context_representation: str = ""
    #: Run-манифест речевой проекции (``SpeechProjection.manifest()``): пары
    #: «метка → реальный ID» и счётчики типов, без текстов (§7 «логи — ID, коды»).
    #: In-memory (owner-debug); в события уходят только типы/счётчики —
    #: `manifest_for_events`.
    speech_projection: Mapping = field(default_factory=dict)
    #: EVOL v5 §12.4 (DIRECT-SELF-CORRECTION-01): код-факты рамки возражения
    #: (как установлен предмет, чьи слова, наличие первоисточника, единицы
    #: счёта) — защищённая трасса прогона, без текстов.
    self_correction: Mapping = field(default_factory=dict)
    #: Провенанс фактически включённого Core, когда действует оплаченная
    #: временная личность: chat/order/directive/expiry/revision/source/origin.
    #: Пусто для обычного Core и для машинных стадий (Core там не рендерится).
    core_lineage: Mapping = field(default_factory=dict)


# ═════════════════════════════════════════════════════════════════════════════
# Резолв осей (никогда не бросает)
# ═════════════════════════════════════════════════════════════════════════════


def gates_from_config() -> GateState:
    """Глобальные/дефолтные оси (без per-chat). Никогда не бросает."""
    try:
        from services import hot_config as hot
        from services import response_extent as _extent
        from config.settings import settings

        return GateState(
            unified_composer_enabled=mca_gates.unified_composer_enabled(),
            character_core_enabled=mca_gates.character_core_enabled(),
            speech_style_policy_enabled=mca_gates.speech_style_policy_enabled(),
            humor_library_enabled=mca_gates.humor_library_enabled(),
            humor_feedback_enabled=mca_gates.humor_feedback_enabled(),
            humor_craft_enabled=mca_gates.humor_craft_enabled(),
            expression_examples_enabled=mca_gates.expression_examples_enabled(),
            persona_enabled=bool(hot.get("flags.persona_enabled",
                                        getattr(settings, "PERSONA_ENABLED",
                                                True))),
            character_layers_enabled=mca_gates.character_layers_enabled(),
            smart_verbalizer_modes_enabled=bool(getattr(
                settings, "SMART_VERBALIZER_MODES_ENABLED", True)),
            response_plan_enabled=bool(_extent.response_plan_enabled()),
        )
    except Exception:          # pragma: no cover — защитная ветка
        logger.warning("[composer] gates resolve failed — strict defaults",
                       exc_info=True)
        return GateState(unified_composer_enabled=False)


async def resolve_gates(chat_id: int) -> GateState:
    """Per-chat резолв новых осей (env AND catalog; §6).

    Читает те же источники, что остальной рантайм: ``chat_params``
    (overrides → hot → default) и ``hot_config``. Никогда не бросает;
    при выключенной env-оси работы не делает вообще (паритет/нулевая цена).
    """
    if not mca_gates.unified_composer_env_enabled():
        # Единственное чтение OFF-пути: env-ось. Ни hot, ни chat_params.
        return GateState(unified_composer_enabled=False)
    base = gates_from_config()
    try:
        from services.chat_params import get_chat_param as _cpg
    except Exception:          # pragma: no cover — защитная ветка
        return base
    out = base
    for name, pg_key in (
            ("unified_composer_enabled", "flags.unified_composer_enabled"),
            ("character_core_enabled", "flags.character_core_enabled"),
            ("speech_style_policy_enabled",
             "flags.speech_style_policy_enabled"),
            ("humor_library_enabled", "flags.humor_library_enabled"),
            ("humor_feedback_enabled", "flags.humor_feedback_enabled"),
            ("humor_craft_enabled", "flags.humor_craft_enabled")):
        default = bool(getattr(base, name))
        env_axis = mca_gates.w2_env_axis(
            mca_gates.W2_ENV_KEYS.get(name, ""), default)
        try:
            value = bool(await _cpg(chat_id, pg_key, default))
        except Exception:
            value = default
        out = replace(out, **{name: bool(env_axis and value)})
    return out


def composer_enabled_now(gates: GateState) -> bool:
    """Единая точка вопроса «композер включён?» для вызывающих.

    BLOCKER (review-w2 F1, машинно-проверяемый маркер в
    `plans/features/soul-1/w2-composer-report.md`): владелец НЕ включает
    `UNIFIED_COMPOSER_ENABLED` в проде, пока слайс-amendment не уберёт
    legacy speech-кастомы (`prompts.direct_chat_verbalizer_system_prompt` /
    `prompts.direct_chat_system_prompt`) из effective-слоя с предварительным
    backup (§7.2, SOUL-AMD.1.2/8.4). До этого включение рендерит старый
    кастом слоем `channel_contract` в противоречии с уточнением владельца.
    """
    try:
        return bool(gates.unified_composer_enabled)
    except Exception:          # pragma: no cover
        return False


# ═════════════════════════════════════════════════════════════════════════════
# Доступ к документам сущностей (read-only; W2-аксессоры)
# ═════════════════════════════════════════════════════════════════════════════

CORE_KEY = "character.core"
#: Уровни подробности Core. Действующий уровень выбирает
#: ``prompt_registry.core_selection`` (владелец — реестр: там же закрытый набор
#: причин ``CORE_DETAIL_REASONS``); здесь оставлено как публичное имя контракта.
CORE_DETAIL_LEVELS = frozenset({"compact", "full"})


def _as_document(raw: Any) -> dict | None:
    """JSON-документ из ``bot_settings``/``chat_params`` (dict или jsonb-str)."""
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, (str, bytes, bytearray)):
        try:
            parsed = json.loads(raw.decode("utf-8") if isinstance(
                raw, (bytes, bytearray)) else raw)
        except Exception:
            return None
        return dict(parsed) if isinstance(parsed, Mapping) else None
    return None


#: Bounded wait for the authoritative fresh chat_params read when the normal
#: cache path reports unavailable (never an extension of the paid term).
_PERSONALITY_READ_TIMEOUT = 2.0


def new_response_id(prefix: str = "speech") -> str:
    """Independent key for one authorial response (background/no run_id)."""
    return f"{prefix}:{uuid.uuid4().hex}"


async def _chat_override_state(chat_id: int, key: str) -> tuple[Any, bool, str]:
    """Read one chat override, distinguishing absence from unavailability.

    Returns ``(value, available, reason)``.  The existing cache is used first
    (including its checked accessors, which distinguish an empty layer from a
    failed read); on failure the same cache's authoritative fresh reader is
    attempted once with a bounded wait.  Never raises.
    """
    try:
        from services.chat_params import get_chat_params_cache
        cache = get_chat_params_cache()
    except Exception:
        return None, False, "cache_error"
    if cache is None:
        # No cache configured: preserve the existing ``_chat_override`` seam
        # (used by focused tests/alternate callers); without it this is the
        # same observable empty chat layer as before.
        try:
            value = await _chat_override(int(chat_id), key)
        except Exception:
            return None, False, "read_error"
        return value, True, "cache_absent"
    async def _read_once():
        root = None
        available = False
        reason = ""
        try:
            checked = getattr(cache, "get_chat_params_checked", None)
            if callable(checked):
                root, ok = await checked(int(chat_id))
                available = bool(ok)
            else:
                root = await cache.get_chat_params(int(chat_id))
                available = isinstance(root, Mapping)
        except Exception:
            available = False
            reason = "read_error"
        if available and isinstance(root, Mapping):
            return (root.get("overrides") or {}).get(key), True, ""
        fresh = getattr(cache, "get_chat_params_fresh", None)
        if callable(fresh):
            try:
                fresh_result = await fresh(int(chat_id))
                if isinstance(fresh_result, tuple) and len(fresh_result) >= 3:
                    root2, ok2 = fresh_result[0], fresh_result[2]
                else:
                    root2, ok2 = fresh_result, isinstance(fresh_result, Mapping)
                if ok2 and isinstance(root2, Mapping):
                    return ((root2.get("overrides") or {}).get(key), True,
                            "fresh_fallback")
            except Exception:
                reason = reason or "fresh_error"
        return None, False, reason or "unavailable"

    try:
        return await asyncio.wait_for(
            _read_once(), timeout=_PERSONALITY_READ_TIMEOUT)
    except asyncio.TimeoutError:
        return None, False, "timeout"
    except Exception:
        return None, False, "read_error"


async def _chat_override(chat_id: int, key: str) -> Any:
    """Значение ТОЛЬКО chat-слоя (`chat_params.overrides`), без глобального.

    Резолвер рантайма (`chat_params.get_chat_param`) сливает chat→global, а
    для видимого источника нужен именно chat-слой — поэтому читаем
    `overrides` из того же кэша per-chat параметров (одна точка правды).
    """
    try:
        from services.chat_params import get_chat_params_cache
        cache = get_chat_params_cache()
        if cache is None:
            return None
        root = await cache.get_chat_params(chat_id)
        if not isinstance(root, Mapping):
            return None
        return (root.get("overrides") or {}).get(key)
    except Exception:
        return None


def _document_layers(raw_global: Any, raw_chat: Any) -> tuple[dict | None,
                                                             str]:
    """``(document, source)``: chat-переопределение → global → отсутствие."""
    chat_doc = _as_document(raw_chat)
    if chat_doc is not None:
        return chat_doc, "chat"
    glob_doc = _as_document(raw_global)
    if glob_doc is not None:
        return glob_doc, "global"
    return None, "default"


async def resolve_core_ref(chat_id: int, *,
                           speaker_user_id: int | None = None) -> CoreRef:
    """Снимок Personality Core на ход (§2.1). Никогда не бросает.

    Документ владельца — ``character.core`` (chat → global). Если документа
    нет, действует ЗАВОДСКАЯ редакция зарегистрированного Core
    (``core.personality`` = полный авторский текст SOUL-02 /
    ``core.personality.compact`` = ручное сжатие, SOUL-AMD.1.1): Core больше
    не «отсутствует» — он виден как ``source="default"``, ``origin="factory"``
    с заводской ревизией ``fac:<sha12>``.

    Если конфигурационный слой недоступен (PG down), поведение прежнее:
    ``core_absent`` без выдуманной конфигурации — тот же инвариант, что у W1
    (кодовый fallback не подменяется на сборке) и OFF-паритет W2 не
    затрагивается.

    Выбор редакции (полная/компактная) и его причина детерминированы
    (``prompt_registry.core_selection``: документ владельца + заводские
    редакции + бюджет слоёв, без единого LLM-вызова) и видны в манифесте:
    слой ``core`` (``detail``) и ``versions["core_detail"]``.
    """
    # Текст документа `character.core` — ресурс MAC-S10-13: в чатовом скоупе
    # решает стража; рантайм-сборка вызывает эту функцию под `system` scope.
    from services import prompt_text as _pt

    _pt.guard_view(CORE_KEY)
    # EPIC-LIVING-PERSONALITY §5.2/§6.1: a purchased temporary Core is
    # separate session state, not a permanent prompt revision.  It is stored
    # under a non-prompt key in the same chat_params layer and is authoritative
    # for the paid window; an expired/cancelled overlay is ignored here, so
    # restore is a read-time fact (no second timer).
    #
    # R06 rev2: the chat-wide paid personality is shared by the chat, not by
    # an addressee/author.  While it is active, a participant-scoped overlay
    # can neither replace nor append a second personality; participant scopes
    # keep their existing semantics outside the paid window.
    overlay_degraded = False
    overlay_degradation = ""
    overlay_state = "absent"
    try:
        from services.shop_personality_session import (
            PERSONALITY_OVERRIDE_KEY,
            ORIGIN_SHOP_PURCHASE,
            SOURCE_TEMPORARY,
            active_personality,
            core_text_of,
            personality_user_key,
            personality_state,
            lineage_of,
        )
        raw_chat, chat_ok, chat_reason = await _chat_override_state(
            int(chat_id), PERSONALITY_OVERRIDE_KEY)
        if not chat_ok:
            overlay_degraded = True
            overlay_degradation = chat_reason or "unavailable"
            overlay_state = "unavailable"
        else:
            chat_doc = active_personality(raw_chat)
            chat_state = personality_state(raw_chat)
            overlay_state = chat_state
            chat_lineage = (lineage_of(chat_doc, chat_id=int(chat_id))
                            if chat_doc is not None else {})
            chat_is_temporary = bool(
                chat_doc is not None
                and str(chat_lineage.get("source") or "")
                == SOURCE_TEMPORARY)
            chosen = None
            lineage: dict = {}
            text = ""
            if chat_is_temporary:
                # The shared paid chat personality is authoritative as a whole;
                # no participant overlay is consulted/added/replaces it.
                chosen, lineage = chat_doc, chat_lineage
                text = core_text_of(chat_doc)
                overlay_state = chat_state
            else:
                user_doc = None
                user_lineage: dict = {}
                user_is_temporary = False
                user_state = "absent"
                if speaker_user_id is not None:
                    raw_user, user_ok, user_reason = await _chat_override_state(
                        int(chat_id), personality_user_key(speaker_user_id))
                    if user_ok:
                        user_doc = active_personality(raw_user)
                        user_state = personality_state(raw_user)
                        if user_doc is not None:
                            user_lineage = lineage_of(
                                user_doc, chat_id=int(chat_id))
                        user_is_temporary = bool(
                            user_doc is not None
                            and str(user_lineage.get("source") or "")
                            == SOURCE_TEMPORARY)
                    else:
                        overlay_degraded = True
                        overlay_degradation = user_reason or "unavailable"
                        overlay_state = "unavailable"
                if user_is_temporary:
                    chosen, lineage = user_doc, user_lineage
                    text = core_text_of(user_doc)
                    overlay_state = "active"
                elif user_doc is not None:
                    chosen, lineage = user_doc, user_lineage
                    text = core_text_of(user_doc)
                    overlay_state = "active"
                elif chat_doc is not None:
                    chosen, lineage = chat_doc, chat_lineage
                    text = core_text_of(chat_doc)
                    overlay_state = "active"
                elif overlay_state == "absent" and user_state != "absent":
                    overlay_state = user_state
            if chosen is not None and text.strip():
                from services import prompt_registry as _pr
                return CoreRef(
                    text=text,
                    revision=("shop:" + _pr.sha12(text)),
                    source=str(lineage.get("source") or SOURCE_TEMPORARY),
                    document_revision=str(lineage.get("revision") or ""),
                    detail_level="full",
                    compact_words=len(text.split()),
                    origin=str(lineage.get("origin") or ORIGIN_SHOP_PURCHASE),
                    enabled=True,
                    detail_reason="shop_temporary",
                    chat_id=int(lineage.get("chat_id") or int(chat_id)),
                    order_id=str(lineage.get("order_id") or ""),
                    directive_id=str(lineage.get("directive_id") or ""),
                    expires_at=float(lineage.get("expires_at") or 0.0),
                    resolution_state="active",
                )
    except Exception:      # pragma: no cover — overlay must not break replies
        overlay_degraded = True
        overlay_degradation = "overlay_error"
        logger.warning("[composer] temporary personality unreadable",
                       exc_info=True)
    base_degraded = bool(overlay_degraded)
    base_state = ("unavailable" if base_degraded
                  else (overlay_state or "absent"))
    base_degradation = overlay_degradation if base_degraded else ""
    if base_degraded:
        logger.warning(
            "[composer] personality unavailable — safe base resolved | "
            "chat=%s | reason=%s", chat_id, base_degradation)
    elif base_state not in ("absent", "active"):
        logger.info(
            "[composer] personality overlay state | chat=%s | state=%s",
            chat_id, base_state)
    try:
        from services import hot_config as hot
        raw_global = hot.get(CORE_KEY, None)
        layer_available = hot.get_config_cache() is not None
    except Exception:          # pragma: no cover — защитная ветка
        raw_global, layer_available = None, False
    raw_chat = None
    try:
        raw_chat = await _chat_override(chat_id, CORE_KEY)
    except Exception:          # pragma: no cover — защитная ветка
        raw_chat = None
    try:
        doc, source = _document_layers(raw_global, raw_chat)
    except Exception:
        logger.warning("[composer] core doc unreadable", exc_info=True)
        return CoreRef(skip_reason="core_read_error",
                       resolution_state=base_state,
                       degraded=base_degraded,
                       degradation=base_degradation)
    if doc is None and not layer_available:
        # PG down: конфигурацию не выдумываем (прежнее честное состояние).
        return CoreRef(source="default", skip_reason="core_absent",
                       resolution_state=base_state,
                       degraded=base_degraded,
                       degradation=base_degradation)
    try:
        from services import prompt_registry as _pr
        enabled = True if doc is None else bool(doc.get("enabled", True))
        selection = _pr.core_selection(doc, source=source)
        text = str(selection["text"] or "")
        present = bool(text.strip())
        skip_reason = ("core_disabled" if not enabled
                       else "" if present else "core_absent")
        return CoreRef(
            text=text,
            revision=str(selection["revision"]),
            source=source,
            document_revision=str(selection["document_revision"]),
            detail_level=str(selection["level"]),
            detail_reason=str(selection["reason"]),
            compact_words=int(selection["compact_words"]),
            origin=str(selection["origin"]),
            enabled=enabled,
            skip_reason=skip_reason,
            resolution_state=base_state,
            degraded=base_degraded,
            degradation=base_degradation)
    except Exception:
        logger.warning("[composer] core doc malformed", exc_info=True)
        return CoreRef(source=source, skip_reason="core_read_error",
                       resolution_state=base_state,
                       degraded=base_degraded,
                       degradation=base_degradation)


def core_is_temporary(core: "CoreRef | None") -> bool:
    """True for a live paid temporary personality (full character replacement).

    Formal provenance check only: no character names, words or content-based
    classification.  A disabled/empty/ordinary Core is never temporary.
    """
    return bool(
        core is not None
        and core.enabled
        and not core.skip_reason
        and core.source == "temporary"
        and str(core.text or "").strip()
    )


def temporary_core_text(core: "CoreRef | None") -> str:
    """Verbatim temporary personality text, or ``""`` when not active."""
    return str(core.text or "") if core_is_temporary(core) else ""


async def temporary_personality_active(
        chat_id: int | None, *, speaker_user_id: int | None = None,
        run_id: str | None = None) -> bool:
    """Whether the effective personality for this chat/addressee is temporary.

    Uses the already pinned turn snapshot when present, otherwise the same
    single resolver as the Writer.  Never raises.
    """
    if chat_id is None:
        return False
    try:
        cid = int(chat_id)
    except (TypeError, ValueError):
        return False
    try:
        if run_id:
            refs = recall_turn_refs(cid, run_id)
            if refs is None or refs.core is None:
                refs = await turn_snapshot(
                    cid, run_id, speaker_user_id=speaker_user_id)
            if refs is not None and refs.core is not None:
                # A pinned turn snapshot is authoritative for both outcomes:
                # a paid role bought/cancelled after this turn starts applies
                # on the next turn, never in the middle of the current one.
                return core_is_temporary(refs.core)
        # A chat-wide temporary personality is independent of the addressee:
        # check it without speaker segmentation before participant fallback.
        chat_core = await resolve_core_ref(cid)
        if core_is_temporary(chat_core):
            return True
        if speaker_user_id is not None:
            core = await resolve_core_ref(
                cid, speaker_user_id=speaker_user_id)
            return core_is_temporary(core)
        return False
    except Exception:          # pragma: no cover — reader is fail-open
        return False


async def resolve_expression_settings(chat_id: int) -> ExpressionSettings:
    """Снимок слоя «Выражение» на ход (ADD-EXP §1.6/§1.2). Никогда не бросает.

    Читает документ ``character.expression`` (chat override → global) теми же
    источниками, что остальной рантайм (``chat_params``/``hot_config``), и
    строит ``ExpressionSettings`` ЕДИНЫМ builder-ом
    ``services.mca_expression.build_expression_settings`` — preview и бой
    рендерят один и тот же текст (EXP-ACCEPT.PREVIEW).

    Per-control merge chat→global→factory: частичный chat-документ больше не
    «затирает» контролы из global. Если конфигурационный слой недоступен
    (PG down) — честный ``expression_absent`` без выдуманной конфигурации
    (тот же инвариант, что у ``resolve_core_ref``).
    """
    from services import mca_expression as _expr

    try:
        from services import hot_config as hot
        raw_global = hot.get(_expr.EXPRESSION_DOC_KEY, None)
        layer_available = hot.get_config_cache() is not None
    except Exception:          # pragma: no cover — защитная ветка
        raw_global, layer_available = None, False
    raw_chat = None
    try:
        raw_chat = await _chat_override(chat_id, _expr.EXPRESSION_DOC_KEY)
    except Exception:          # pragma: no cover — защитная ветка
        raw_chat = None
    if (not isinstance(raw_global, Mapping)
            and not isinstance(raw_chat, Mapping) and not layer_available):
        # PG down: конфигурацию не выдумываем (честная причина видна в
        # манифесте/событии, а не «слой молча отсутствует»).
        return ExpressionSettings(source="default",
                                  skip_reason="expression_absent")
    try:
        return _expr.build_expression_settings(raw_chat, raw_global)
    except Exception:
        logger.warning("[composer] expression doc unreadable", exc_info=True)
        return ExpressionSettings(source="default",
                                  skip_reason="expression_absent")


async def speech_owner_block(chat_id: int | None, *, run_id: str | None = None,
                             speaker_user_id: int | None = None,
                             core: CoreRef | None = None) -> str:
    """Слои «Personality Core + Expression» для речевых маршрутов ВНЕ композера.

    UNIFIED-CORE (P0, владелец 20.10.2026): любой пользовательский текст бота —
    фактчек-вербализатор, Рассказчик саммари, search/checkup/youtube/web и
    fallback-пути — получает ТЕ ЖЕ слои личности и выражения, что и Direct
    (критерии спеки §5: один Core во всех маршрутах; нет исключений по имени
    модуля). Логическая схема «данные → жанровый контракт → Core + Expression
    → ответ»: блок дописывается ПОСЛЕ жанрового канона, 0 LLM-вызовов, второго
    Core/постпроцессора нет.

    Резолв — те же ``resolve_core_ref``/``resolve_expression_settings``
    (GLOBAL/per-chat + hot-apply), что у боевой сборки Direct. Порядок частей:
    Core, затем ``<Expression_Settings>`` (как в композере). Конфиг-слой
    недоступен или оба слоя пусты → ``""``: прежняя сборка остаётся байт-в-байт
    (OFF-паритет шва 2 — отсутствие инъекции не подменяет канон). Внутренние
    процессы (Stage-1 JSON, реранкер, tool-loop) блок НЕ получают — его
    передаёт только пользовательский маршрут. Никогда не бросает.
    """
    if not chat_id:
        return ""
    try:
        cid = int(chat_id)
    except (TypeError, ValueError):
        return ""
    if core is None:
        try:
            snapshot = await turn_snapshot(
                cid, run_id or new_response_id("speech"),
                speaker_user_id=speaker_user_id)
            core = snapshot.core
        except Exception:          # pragma: no cover — resolve уже fail-open
            logger.warning("[composer] speech_owner_block core failed",
                           exc_info=True)
    # A temporary personality is the authoritative effective character; do not
    # mix it with permanent speech habits or the old Expression settings.
    if core_is_temporary(core):
        return simplify_core_for_prompt(str(core.text or ""))
    parts: list[str] = []
    # SPEECH-SIMPLIFY §4: функциональные writer'ы получают тот же короткий
    # бытовой блок, но сохраняют собственный жанр; Core/Expression ниже.
    try:
        from services import prompt_style_blocks as _psb
        parts.append(_psb.speech_base_block())
    except Exception:          # pragma: no cover — fail-open
        logger.warning("[composer] speech base block unavailable",
                       exc_info=True)
    if core is not None and core.enabled \
            and str(core.text or "").strip():
        parts.append(simplify_core_for_prompt(str(core.text)))
    try:
        expr = await resolve_expression_settings(cid)
        if expr is not None and expr.enabled \
                and str(expr.text or "").strip():
            parts.append(str(expr.text))
    except Exception:          # pragma: no cover — resolve уже fail-open
        logger.warning("[composer] speech_owner_block expression failed",
                       exc_info=True)
    return "\n\n".join(parts)


async def speech_style_hint(chat_id: int | None, *,
                            run_id: str | None = None) -> str:
    """Активный Style Policy hint для речевых маршрутов ВНЕ композера.

    SOUL-16/ASAP3 §1: hint строит единственный владелец — ``style_policy``
    (``resolve_style_policy_ref``); второго сборщика здесь нет. Нужен
    функциональным Writer'ам (фактчек и родственные публичные маршруты),
    которые собирают system-промпт сами, а не через ``compose_turn``:
    без этого активный слой стиля владельца до публичного Writer не доходил
    (баг §5.2 EVOL: «корректные активные инструкции не доходят»).

    Ось выключена/правил нет/слой недоступен → ``""``: сборка вызывающего
    остаётся байт-в-байт прежней. Никогда не бросает.
    """
    if not chat_id:
        return ""
    try:
        cid = int(chat_id)
    except (TypeError, ValueError):
        return ""
    try:
        core = (recall_turn_refs(cid, run_id).core
                if run_id and recall_turn_refs(cid, run_id) is not None
                else None)
        if core is None:
            core = await resolve_core_ref(cid)
        if core_is_temporary(core):
            return ""
    except Exception:          # pragma: no cover — fail-open
        pass
    try:
        ref = await resolve_style_policy_ref(cid)
    except Exception:          # pragma: no cover — resolve уже fail-open
        return ""
    if ref is None or not ref.enabled:
        return ""
    return str(ref.hint or "").strip()


class ProtectedText(str):
    """Structured template text carrying exact deterministic spans.

    ``protected`` names fragments that must survive role voicing verbatim
    (titles, states, status clauses).  It is data attached to the template,
    not a post-generation string repair: the composer renders each protected
    span as a structured token, the model must keep every token exactly once
    in order, and the code renders the token to the original span.

    ``authorial=True`` is the explicit source declaration that the text
    outside ``protected`` spans is authorial speech and may be voiced by the
    role.  With no explicit ``protected`` spans the whole text is authorial
    (formal lexical facts such as URLs, commands, numbers/units and quoted
    text are still protected structurally).  A ProtectedText without
    ``authorial=True`` and a plain string are deterministic status/UI text
    and are returned exactly without a model call.  Plain deterministic
    templates never get free model prose through a boolean flag alone.
    """

    protected: tuple[str, ...]
    authorial: bool

    def __new__(cls, value: str, *, protected: Iterable[str] = (),
                authorial: bool = False):
        obj = super().__new__(cls, str(value))
        obj.protected = tuple(str(item) for item in protected if str(item))
        obj.authorial = bool(authorial)
        return obj


_FACT_URL_RE = re.compile(r"https?://[^\s)\]>]+")
_URL_TRAILING_PUNCT = frozenset(".,;:!?…»”’\"'")
_URL_BOUNDARY_PUNCT = frozenset(".,;:!?…)]}>»”’\"'–—-")
_FACT_CMD_RE = re.compile(r"(?<![\w/])/[A-Za-z][A-Za-z0-9_]*")
_FACT_UNIT = (
    r"(?:%|мб|гб|кб|тб|б|сек(?:унд[аы]?)?|с|мин(?:ут[аы]?)?|"
    r"ч(?:ас(?:а|ов)?)?|дн(?:я|ей)?|xtr|₽|руб(?:[.я]|лей)?|"
    r"лет|год(?:а|ов)?|месяц(?:а|ев)?)"
)
_FACT_DATE_RE = re.compile(
    r"(?<![\w])(?:"
    r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"
    r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
    r")(?:[ T]\d{1,2}:\d{2}(?::\d{2})?"
    r"(?:Z|[+-]\d{2}:?\d{2})?)?(?![\w])")
_FACT_TIME_RE = re.compile(
    r"(?<![\w:])\d{1,2}:\d{2}(?::\d{2})?(?![\w:])")
_FACT_GROUP_NUM_RE = re.compile(
    r"(?<![\w])[+-]?\d{1,3}(?:[ \u00A0\u202F]\d{3})+"
    r"(?:[.,]\d+)?" + r"(?:\s*" + _FACT_UNIT + r")?(?![\w])",
    re.IGNORECASE)
_FACT_NUM_RE = re.compile(
    r"(?<![\w])[+-]?\d+(?:[.,]\d+)?"
    r"(?:\s*" + _FACT_UNIT + r")?"
    r"(?![\w])", re.IGNORECASE)
# All supported quoted-text forms: guillemets, low/high curly quotes, high
# curly pair, curly single quotes, ASCII double quotes and ASCII single
# quotes. Matched before other lexical facts so a quoted phrase is one
# protected value (any number/url in it is not double-counted). An ASCII
# apostrophe inside a word (can't) is not an opening/closing quote.
_FACT_QUOTE_RE = re.compile(
    r"«[^«»]+»|„[^„“]+“|“[^“”]+”|‘[^‘’]+’|\"[^\"]+\""
    r"|(?<!\w)'[^']+'(?!\w)")
_QUOTE_CHARS = frozenset("«»„“”‘’\"'")


def _quote_signature(value: str) -> str:
    """Canonical quoted-value identity independent of quote typography."""
    raw = str(value or "")
    if len(raw) >= 2 and raw[0] in "«„“”‘’\"'" \
            and raw[-1] in "»“”‘’\"'":
        raw = raw[1:-1]
    return "quote:" + " ".join(raw.strip().lower().split())


def _merge_spans(spans: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    ordered = sorted((int(a), int(b)) for a, b in spans if b > a and a >= 0)
    merged: list[tuple[int, int]] = []
    for a, b in ordered:
        if merged and a < merged[-1][1]:
            if b > merged[-1][1]:
                merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged


def _iter_url_spans(base: str) -> list[tuple[int, int, str]]:
    """Structural URL spans: delimiter punctuation is not part of the URL
    token unless it is required inside the URL (scheme/path/query)."""
    out: list[tuple[int, int, str]] = []
    for match in _FACT_URL_RE.finditer(base):
        start, end = match.start(), match.end()
        while end > start and base[end - 1] in _URL_TRAILING_PUNCT:
            end -= 1
        if end > start and "://" in base[start:end]:
            out.append((start, end, base[start:end]))
    return out


def _literal_spans(base: str, explicit: Iterable[str]
                   ) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for value in explicit:
        needle = str(value or "")
        if not needle:
            continue
        start = 0
        while True:
            idx = base.find(needle, start)
            if idx < 0:
                break
            spans.append((idx, idx + len(needle)))
            start = idx + len(needle)
    return spans


def _is_lexical_fact_text(value: str) -> bool:
    """True only for structural fact forms (URL/command/quote/date/time/
    number/amount), never for prose status/negation/action clauses."""
    raw = str(value or "").strip()
    if not raw:
        return False
    if _FACT_QUOTE_RE.fullmatch(raw):
        return True
    if re.fullmatch(r"(?i)https?://[^\s)\]>]+", raw):
        return True
    if _FACT_CMD_RE.fullmatch(raw):
        return True
    for pattern in (_FACT_DATE_RE, _FACT_TIME_RE, _FACT_GROUP_NUM_RE,
                    _FACT_NUM_RE):
        if pattern.fullmatch(raw):
            return True
    return False


def _fact_spans(text: str, *, explicit: Iterable[str] = ()
                ) -> tuple[list[tuple[int, int]], list[str]]:
    """Locate deterministic spans structurally (explicit + formal lexical
    forms + all supported quote-pair styles). Overlapping spans merge into
    one exact value so a protected title inside quotes keeps its quote marks.
    Dates/times and grouped amounts are single exact units with separators.
    """
    base = str(text or "")
    spans: list[tuple[int, int]] = _literal_spans(base, explicit)
    for start, end, _value in _iter_url_spans(base):
        spans.append((start, end))
    for pattern in (_FACT_DATE_RE, _FACT_TIME_RE, _FACT_GROUP_NUM_RE,
                    _FACT_NUM_RE, _FACT_CMD_RE, _FACT_QUOTE_RE):
        for m in pattern.finditer(base):
            spans.append((m.start(), m.end()))
    merged = _merge_spans(spans)
    values = [base[a:b] for a, b in merged]
    return merged, values


def _tokenized_spans(text: str, spans: Sequence[tuple[int, int]]) -> str:
    """Replace structured spans in ``text`` with ``{{F1}}`` tokens."""
    base = str(text or "")
    parts: list[str] = []
    pos = 0
    for idx, (start, end) in enumerate(spans, 1):
        parts.append(base[pos:start])
        parts.append("{{F%d}}" % idx)
        pos = end
    parts.append(base[pos:])
    return "".join(parts)


def _tokenized_template(text: str, values: Sequence[str]) -> str:
    out = str(text or "")
    for idx, value in enumerate(values, 1):
        out = out.replace(value, "{{F%d}}" % idx)
    return out


def _fact_signature(text: str) -> list[str]:
    base = str(text or "")
    spans: list[tuple[int, int, str]] = []
    for start, end, value in _iter_url_spans(base):
        spans.append((start, end, value.strip().lower()))
    for pattern in (_FACT_DATE_RE, _FACT_TIME_RE, _FACT_GROUP_NUM_RE,
                    _FACT_NUM_RE, _FACT_CMD_RE):
        for m in pattern.finditer(base):
            spans.append((m.start(), m.end(),
                          m.group(0).strip().lower()))
    for m in _FACT_QUOTE_RE.finditer(base):
        spans.append((m.start(), m.end(), _quote_signature(m.group(0))))
    spans.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    result: list[str] = []
    occupied_end = -1
    for start, end, value in spans:
        if start < occupied_end:
            continue
        occupied_end = end
        if value:
            result.append(value)
    return result


def _stray_quote_mark(text: str) -> bool:
    """True if any quote-pair character remains outside recognized pairs."""
    remaining = _FACT_QUOTE_RE.sub("", str(text or ""))
    for idx, ch in enumerate(remaining):
        if ch not in _QUOTE_CHARS:
            continue
        if ch == "'" and 0 < idx < len(remaining) - 1 \
                and remaining[idx - 1].isalnum() \
                and remaining[idx + 1].isalnum():
            continue          # apostrophe inside a word, not a quote mark
        return True
    return False


def _fully_covered(base: str, spans: Sequence[tuple[int, int]]) -> bool:
    if not spans:
        return False
    covered = [False] * len(base)
    for a, b in spans:
        for idx in range(max(0, a), min(len(base), b)):
            covered[idx] = True
    return all(ch.isspace() or covered[idx]
               for idx, ch in enumerate(base))


def _token_boundary_ok(value: str, before: str, after: str) -> bool:
    """A rendered token preserves its lexical identity only at a structural
    boundary; punctuation/whitespace delimiters are allowed, direct word or
    URL/command continuation is not."""
    raw = str(value or "")
    if re.match(r"(?i)^https?://", raw):
        kind = "url"
    elif _FACT_CMD_RE.fullmatch(raw):
        kind = "cmd"
    elif any(pattern.fullmatch(raw)
             for pattern in (_FACT_DATE_RE, _FACT_TIME_RE,
                             _FACT_GROUP_NUM_RE, _FACT_NUM_RE)):
        kind = "num"
    elif raw and (raw[0] in "«„“”‘’\"'"
                  and raw[-1] in "»„“”‘’\"'"):
        kind = "quote"
    else:
        kind = "word"
    if before:
        if kind == "quote":
            pass
        elif kind in ("url", "cmd"):
            if before.isalnum() or before in "_/":
                return False
        elif kind == "num":
            if before.isalnum() or before in "_+-":
                return False
        elif before.isalnum() or before == "_":
            return False
    if not after or after.isspace():
        return True
    if kind == "quote":
        return True
    if kind == "url":
        return after in _URL_BOUNDARY_PUNCT
    if kind == "cmd":
        return not (after.isalnum() or after in "_/")
    if kind == "num":
        return not (after.isalnum() or after in "_%")
    return not (after.isalnum() or after == "_")


def _validate_protected_output(generated: Any, base: str,
                               tokens: Sequence[str], *,
                               full_covered: bool = False,
                               allow_commentary: bool = False) -> str | None:
    """Validate token preservation/fact/quote fidelity; ``None`` -> exact legacy."""
    if generated is None:
        return None
    out = str(generated).strip()
    if not out:
        return None
    positions: list[tuple[int, int]] = []
    pos = 0
    for idx, _value in enumerate(tokens, 1):
        token = "{{F%d}}" % idx
        first = out.find(token)
        if first < 0 or out.find(token, first + len(token)) >= 0:
            return None
        if first < pos:
            return None
        positions.append((first, first + len(token)))
        pos = first + len(token)
    if full_covered and not allow_commentary:
        # A fully deterministic template is one exact server record.  Even an
        # unpunctuated/prepended/appended clause can invert its status or
        # restore a removed note, so no model prose at all is accepted around
        # the protected token(s); any deviation falls back to the exact base.
        outside = re.sub(r"\{\{F\d+\}\}", "", out)
        if outside.strip():
            return None
        return str(base).strip() or None
    # Split model output into structured token / outside-commentary segments.
    segments: list[str] = []
    cursor = 0
    for start, end in positions:
        segments.append(out[cursor:start])
        cursor = end
    segments.append(out[cursor:])
    def _commentary_segment(index: int, seg: str) -> str:
        value = str(seg or "")
        if index > 0:
            while value and value[0] in _QUOTE_CHARS:
                value = value[1:]
        if index < len(tokens):
            while value and value[-1] in _QUOTE_CHARS:
                value = value[:-1]
        return value

    checked_segments: list[str] = []
    for idx, seg in enumerate(segments):
        checked = _commentary_segment(idx, seg)
        checked_segments.append(checked)
        if not checked.strip():
            continue
        if _stray_quote_mark(checked) or _fact_signature(checked):
            return None
    # Validate token boundaries against adjacent rendered characters (not
    # placeholder braces), including adjacent tokens without a separator.
    def _prev_char(index: int, seg_before: str) -> str:
        if seg_before:
            return seg_before[-1]
        if index == 0:
            return ""
        return str(tokens[index - 1] or "")[-1:]

    def _next_char(index: int, seg_after: str) -> str:
        if seg_after:
            return seg_after[0]
        if index + 1 >= len(tokens):
            return ""
        return str(tokens[index + 1] or "")[:1]

    for idx, value in enumerate(tokens):
        before = _prev_char(idx, segments[idx])
        after = _next_char(idx, segments[idx + 1])
        if not _token_boundary_ok(str(value or ""), before, after):
            return None
    # Protected token values must not be duplicated/reintroduced in free
    # commentary (case/final punctuation normalized).
    def _norm(v: str) -> str:
        return " ".join(str(v or "").strip().lower().split()).strip(" .!?…")

    normalized_tokens = [_norm(v) for v in tokens]
    for seg in checked_segments:
        if not seg.strip():
            continue
        seg_low = " ".join(str(seg).lower().split())
        for norm in normalized_tokens:
            if norm and len(norm) >= 2 and norm in seg_low:
                return None
    rendered = out
    for idx, value in enumerate(tokens, 1):
        rendered = rendered.replace("{{F%d}}" % idx, value)
    if "{{F" in rendered:
        return None
    return rendered.strip() or None


async def authorial_short_reply(*, chat_id: int | None, llm: Any = None,
                                 instruction: str, situation: str,
                                 run_id: str | None = None,
                                 task_id: str = "factcheck.verbalize"
                                 ) -> str | None:
    """Role-voiced short reply via the existing ``persona_short_reply`` seam.

    Used by authorial conversational templates whose legacy deterministic
    phrase is not a free-form model reply.  While a temporary personality is
    active and a model is available, the same existing authorial speech path
    speaks in that role.  The caller's actual channel task is forwarded to
    the existing model-routing registry unchanged.  Outside the paid window
    (ordinary personality) or without a model, returns ``None`` so the caller
    keeps its byte-identical existing template/fallback.  Never raises.
    """
    if not chat_id:
        return None
    try:
        cid = int(chat_id)
    except (TypeError, ValueError):
        return None
    try:
        if not await temporary_personality_active(cid, run_id=run_id):
            return None
    except Exception:          # pragma: no cover — fail-open legacy path
        return None
    if llm is None:
        try:
            from services.llm_client import get_default_chat_llm
            llm = get_default_chat_llm()
        except Exception:      # pragma: no cover — no registered client
            llm = None
    if llm is None:
        return None
    try:
        from types import SimpleNamespace
        from services.factcheck_orchestrator import persona_short_reply
        kwargs = {
            "instruction": str(instruction or ""),
            "situation": str(situation or ""),
            "fallback_phrases": (),
            "run_id": run_id,
        }
        try:
            from services.model_slots import accepts_kwarg
            if accepts_kwarg(persona_short_reply, "task_id"):
                kwargs["task_id"] = task_id
        except Exception:
            pass
        text = await persona_short_reply(
            SimpleNamespace(llm=llm), cid, **kwargs)
        return str(text or "").strip() or None
    except Exception:          # pragma: no cover — legacy fallback remains
        logger.warning("[composer] authorial short reply failed — legacy "
                       "template | chat=%s", chat_id, exc_info=True)
        return None


async def authorial_template(*, chat_id: int | None, llm: Any = None,
                            template: str, instruction: str,
                            situation: str = "",
                            run_id: str | None = None,
                            protected: Iterable[str] = (),
                            deterministic: bool = False,
                            freeform: bool = False,
                            allow_commentary: bool = False,
                            task_id: str = "factcheck.verbalize") -> str:
    """Speak a short template in the active role with exact protected facts.

    The source (caller) explicitly declares the text contract: a
    :class:`ProtectedText` with ``authorial=True`` declares free authorial
    text outside its protected spans (or the whole text when no explicit
    spans are given); a plain string or a ProtectedText without that flag is
    a deterministic status/UI record and is returned exactly without a model
    call, even if it has partial ``protected`` spans.  Explicit protected
    prose spans (status/negation/action records) in a partial mixed template
    are sealed: the exact template is kept with no free commentary.  Formal
    lexical facts (URLs, commands, dates/times with separators, grouped
    numbers/units, quoted titles, plain numbers) are replaced by structured
    tokens before the model call.  The model must preserve every token
    exactly once in order and must not introduce new facts; the code renders
    the tokens back to their exact original values.  Invalid or unavailable
    model output, or ``deterministic=True``, keeps the exact legacy template.
    Never raises.
    """
    base = str(template or "")
    if deterministic or not base:
        return base
    explicit = list(protected or ())
    structured_authorial = bool(getattr(template, "authorial", False))
    if isinstance(template, ProtectedText):
        explicit = list(template.protected) + explicit
    free_authorial = bool(freeform or structured_authorial)
    if not free_authorial:
        # Explicit source contract: anything not marked authorial is exact
        # status/UI text, including partial ProtectedText spans.
        return base
    spans, tokens = _fact_spans(base, explicit=explicit)
    full_covered = _fully_covered(base, spans) if spans else False
    if explicit:
        explicit_spans = _literal_spans(base, explicit)
        explicit_full = bool(explicit_spans) and _fully_covered(
            base, explicit_spans)
        # Sealed status/negation prose in a partial mixed template: never
        # allow free commentary around it (would permit contradictory action
        # or unmute claims).  A fully protected exact token with
        # authorial=True remains the explicit reminder-commentary contract.
        if not explicit_full and any(
                not _is_lexical_fact_text(value) for value in explicit):
            return base
    if not explicit and full_covered:
        # Authorial free text that consists solely of protected lexical
        # facts has no authorial segment to voice; keep it exact, no call.
        return base
    permit_commentary = True
    tokenized = _tokenized_spans(base, spans) if tokens else base
    prompt_instruction = str(instruction or "")
    if tokens:
        prompt_instruction = (
            prompt_instruction + " В тексте есть обязательные токены "
            + ", ".join("{{F%d}}" % (i + 1) for i in range(len(tokens)))
            + ". Сохрани каждый токен ровно один раз в исходном порядке, "
            "не меняй его, не добавляй новые числа, ссылки, команды, "
            "названия или статусы."
        )
    raw_situation = str(situation or "").strip() or base.strip()
    if tokens:
        safe_situation = _tokenized_template(raw_situation, tokens)
        tokenized_template = _tokenized_spans(base, spans)
        # The model must see every mandatory token in the user material.
        # Some callers pass a descriptive situation that does not repeat the
        # template text; include the tokenized template in that case.
        if not any("{{F%d}}" % (i + 1) in safe_situation
                   for i in range(len(tokens))):
            safe_situation = (safe_situation + "\n\n"
                              + tokenized_template).strip()
    else:
        safe_situation = raw_situation
    try:
        generated = await authorial_short_reply(
            chat_id=chat_id, llm=llm, instruction=prompt_instruction,
            situation=safe_situation, run_id=run_id, task_id=task_id)
    except Exception:          # pragma: no cover — template fallback stays
        generated = None
    if generated is None:
        return base
    try:
        rendered = _validate_protected_output(
            generated, base, tokens, full_covered=full_covered,
            allow_commentary=permit_commentary)
    except Exception:          # pragma: no cover — deterministic fallback
        rendered = None
    if rendered is None:
        logger.warning(
            "[composer] authorial template rejected unprotected output — "
            "exact legacy kept | chat=%s", chat_id)
        return base
    return rendered


async def compose_speech_system(*args, **kwargs):
    """Рантайм-сборка речевого system для Writer'ов (системный потребитель).

    Это входная функция сборки ответа бота: текст промпта здесь нужен для
    LLM, а не для отображения, поэтому она объявляет ``system`` scope —
    resolution пользовательского чатового ACL к ней не применяется (design
    choke point §2 п.3, §3.3)."""
    from services import prompt_text

    with prompt_text.system_scope("runtime_compose_speech_system"):
        return await _compose_speech_system_impl(*args, **kwargs)


async def _compose_speech_system_impl(*, chat_id: int, writer: str,
                                base_prompt: str,
                                run_id: str | None = None,
                                base_key: str = "", base_default: str = "",
                                gates: GateState | None = None,
                                profile: str = PROFILE_SPEECH_PLAIN,
                                channel: str = "plain",
                                html_safe: bool = False,
                                base_source: str = "",
                                include_mode_block: bool = True,
                                response_mode: str = "",
                                response_plan=None, extent_block: str = "",
                                identity_text: str = "",
                                identity_source: str = "chat",
                                identity_skipped: str = "",
                                style_block: str = "", style_skip: str = "",
                                lessons_block: str = "", lessons_skip: str = "",
                                speech_block: str = "", speech_skip: str = "",
                                context_text: str = "",
                                user_parts: tuple[str, ...] = (),
                                plan_skip: str = "",
                                humor_skip: str = "",
                                include_speech_base: bool | None = None,
                                context_representation: str = "",
                                speech_projection=None,
                                self_correction=None,
                                speaker_user_id: int | None = None,
                                pre_rendered_layers: Mapping | None = None,
                                ) -> tuple[str, PromptManifest | None]:
    """ЕДИНАЯ точка сборки речевого system для любого публичного Writer'а.

    ASAP-FC-VOICE-01 / A (§3 контракта): тело боевого метода Direct
    (``DirectChatService._compose_speech_system``) вынесено сюда, в модуль
    владельца сборки; ``DirectChatService`` остался тонким делегатом
    (байт-паритет Direct сохраняется). Жанровые публичные Writer'ы
    (фактчек) больше не склеивают Core/Expression вручную через
    ``speech_owner_block``: они получают ТЕ ЖЕ слои из одного ``compose_prompt``
    и манифест с причиной пропуска по каждому слою.

    Что это гарантирует (инварианты контракта §6):

    * один ``compose_prompt`` на маршрут: Core/Expression попадают в payload
      ровно один раз (двойной инъекции нет конструктивно);
    * пропуск слоя всегда назван кодом причины в манифесте
      (``LayerTrace.skip_reason``), включая жанровые причины
      ``no_l1_plan_in_genre`` / ``duplicate_of_persona`` /
      ``genre_argued_analysis``;
    * ``include_speech_base`` — явное решение вызывающего: ``None`` сохраняет
      прежнюю эвристику Direct байт-в-байт, ``True``/``False`` добавляет в
      манифест слой ``speech_base`` (рендер или честная причина).

    Никогда не бросает: сбой резолва слоя → слой пропущен по своей причине
    (резолверы fail-open), сбой самой сборки → возвращается база канала без
    слоёв владельца (``manifest=None``) с записью в лог.

    ``context_representation``/``speech_projection`` (EVOL v5 §4.5): вызывающий
    сообщает, какое представление контекста РЕАЛЬНО ушло в user-часть
    (``internal``|``writer``) и run-манифест проекции. Аддитивно: пишется в
    манифест рядом с ``user_parts``; на system-слои и размер промпта не влияет.
    """
    snapshot = None
    _pre_rendered = dict(pre_rendered_layers or {})
    effective_run_id = (run_id or new_response_id(str(writer or "speech")))
    try:
        snapshot = await turn_snapshot(
            chat_id, effective_run_id, speaker_user_id=speaker_user_id)
        source = base_source or await resolve_base_source(
            chat_id, base_key, base_default)
        _gates_now = gates or gates_from_config()
        _strategy = str(getattr(response_plan, "comic_strategy", "") or "")
        _extent_value = str(getattr(response_plan, "extent", "") or "")
        _structure = str(getattr(response_plan, "structure", "") or "")
        _tone = str(getattr(response_plan, "tone", "") or "")
        humor_ref = None
        sample_refs: tuple = ()
        if getattr(_gates_now, "humor_craft_enabled", False):
            try:
                from services import mca_humor_craft as _humor_craft
                _weight = 1.0
                if mca_gates.humor_feedback_enabled():
                    try:
                        from services import mca_humor_feedback as _humor_fb
                        from services import lore_runtime as _lore_rt
                        _weight = await _humor_fb.strategy_weight(
                            _lore_rt.get_lore_db(), chat_id, _strategy)
                    except Exception:
                        _weight = 1.0
                humor_ref = await _humor_craft.resolve_ref(
                    chat_id=chat_id, comic_strategy=_strategy,
                    extent=_extent_value, structure=_structure, tone=_tone,
                    context_weight=_weight)
            except Exception:
                logger.warning("compose_speech_system: humor craft resolve "
                               "failed (слой пропущен)", exc_info=True)
                humor_ref = None
        if getattr(_gates_now, "humor_library_enabled", False):
            try:
                from services import mca_sample_library as _samples_lib
                _penalties: dict = {}
                if mca_gates.humor_feedback_enabled():
                    try:
                        from services import mca_humor_feedback as _humor_fb
                        from services import lore_runtime as _lore_rt
                        _penalties = await _humor_fb.sample_penalties(
                            _lore_rt.get_lore_db(), chat_id)
                    except Exception:
                        _penalties = {}
                sample_refs, _selection = await _samples_lib.resolve_refs(
                    chat_id=chat_id, technique=_strategy,
                    extent=_extent_value, context=context_text or "",
                    penalties=_penalties)
            except Exception:
                logger.warning("compose_speech_system: sample library resolve "
                               "failed (слой пропущен)", exc_info=True)
                sample_refs = ()
        expression_ref = None
        try:
            expression_ref = await resolve_expression_settings(chat_id)
        except Exception:
            logger.warning("compose_speech_system: expression resolve failed "
                           "(слой пропущен)", exc_info=True)
            expression_ref = None
        expression_examples: tuple = ()
        if expression_ref is not None and str(
                getattr(expression_ref, "mode", "") or "") in (
                "off", "occasional", "frequent"):
            try:
                from services import mca_expression as _expr
                expression_examples = await _expr.build_expression_examples_refs(
                    chat_id, str(expression_ref.mode))
            except Exception:
                logger.warning("compose_speech_system: expression examples "
                               "resolve failed (слой пропущен)", exc_info=True)
                expression_examples = ()
        plan = PromptPlan(
            profile=profile, writer=writer, chat_id=chat_id, channel=channel,
            html_safe=html_safe, run_id=run_id, base_prompt=base_prompt,
            base_source=source, include_mode_block=include_mode_block,
            base_block_id=_base_block_id(base_key),
            response_mode=response_mode,
            core=snapshot.core,
            identity=identity_from_text(
                identity_text, chat_id=chat_id, run_id=run_id,
                source=identity_source, skipped=identity_skipped),
            response_plan=(plan_ref_from_response_plan(
                response_plan, extent_block)
                if plan_skip == "" else
                PlanRef(text="", source="l1", skip_reason=plan_skip)),
            expression=expression_ref,
            expression_examples=expression_examples,
            humor=humor_ref,
            humor_skip_reason=humor_skip,
            include_speech_base=include_speech_base,
            samples=sample_refs,
            style_policy=snapshot.style_policy,
            scoped_requests=(Block(
                "style_requests", style_block, owner="l1",
                source="participant", skip_reason=style_skip),),
            lessons=(Block(
                "verified_lessons", lessons_block, owner="experience",
                source="chat", skip_reason=lessons_skip),),
            speech=Block(
                "speech_understanding", speech_block, owner="l1",
                source="code", skip_reason=speech_skip),
            user_parts=tuple(str(p) for p in (user_parts or ())),
            gates=_gates_now,
            context_representation=str(context_representation or ""),
            speech_projection=dict(speech_projection or {}),
            self_correction=dict(self_correction or {}),
            pre_rendered_layers=dict(_pre_rendered))
        manifest = compose_prompt(plan)
        return manifest.system, manifest
    except Exception:
        logger.warning("[composer] compose_speech_system failed — база канала "
                       "без слоёв владельца", exc_info=True)
        fallback = str(base_prompt or "")
        try:
            core = snapshot.core if snapshot is not None else None
            if core is None:
                core = await resolve_core_ref(
                    int(chat_id), speaker_user_id=speaker_user_id)
            role_pre = bool(_pre_rendered.get(LAYER_CORE))
            if core_is_temporary(core) and not role_pre:
                fallback = _joined([
                    fallback,
                    simplify_core_for_prompt(str(core.text or ""))])
        except Exception:      # pragma: no cover — fallback must not throw
            pass
        return fallback, None


def _manifest_layer_rendered(manifest: Any, layer: str) -> bool:
    try:
        for tr in (getattr(manifest, "layers", ()) or ()):
            if (str(getattr(tr, "layer", "") or "") == layer
                    and bool(getattr(tr, "rendered", False))):
                return True
    except Exception:
        return False
    return False


def _manifest_layer_was_skipped(manifest: Any, layer: str) -> bool:
    try:
        for tr in (getattr(manifest, "layers", ()) or ()):
            if str(getattr(tr, "layer", "") or "") == layer:
                return bool(str(getattr(tr, "skip_reason", "") or "").strip())
    except Exception:
        return False
    return False


async def reuse_composed_speech_system(
        *, chat_id: int, writer: str, run_id: str | None, system: str,
        profile: str = PROFILE_SPEECH_PLAIN, channel: str = "plain",
        html_safe: bool = False,
        include_speech_base: bool = True) -> str:
    """Re-compose an already composed system using the actual request manifest.

    The presence of the ``core`` and ``identity`` layers is derived from the
    manifest of the request whose system is being reused, never from
    unconditional flags.  A complete request therefore keeps one copy of each
    layer; a layer that is actually missing from that request is restored
    exactly once.  A deliberately skipped identity (genre/profile/persona
    disabled/temporary replacement) is not reintroduced.  Never raises.
    """
    base = str(system or "")
    if not base.strip():
        return base
    try:
        manifest = get_manifest(int(chat_id), run_id=run_id, writer=writer)
        if manifest is None and run_id:
            manifest = get_manifest(int(chat_id), run_id=run_id)
        if manifest is None:
            return base
        snapshot = await turn_snapshot(
            int(chat_id), run_id or new_response_id(
                str(writer or "reused_request")))
        core = getattr(snapshot, "core", None)
        if not core_is_temporary(core):
            # Ordinary personality keeps the existing reused system unchanged.
            return base
        has_core = _manifest_layer_rendered(manifest, LAYER_CORE)
        has_identity = _manifest_layer_rendered(manifest, LAYER_IDENTITY)
        if has_core and (has_identity
                         or _manifest_layer_was_skipped(
                             manifest, LAYER_IDENTITY)):
            return base
        identity_text = ""
        identity_skipped = "duplicate_of_persona"
        if not has_identity and not _manifest_layer_was_skipped(
                manifest, LAYER_IDENTITY):
            try:
                from services import bot_persona as _bp
                identity_text, _ctx = await _bp.resolve_character_block(
                    int(chat_id), run_id=run_id)
                if str(identity_text or "").strip():
                    identity_skipped = ""
            except Exception:
                identity_text = ""
        composed, _manifest = await compose_speech_system(
            chat_id=int(chat_id), writer=str(writer or "reused_request"),
            run_id=run_id, base_prompt=base, base_source="code",
            profile=profile, channel=channel, html_safe=html_safe,
            include_mode_block=False,
            include_speech_base=include_speech_base,
            identity_text=identity_text,
            identity_skipped=identity_skipped,
            plan_skip="no_l1_plan_in_genre",
            humor_skip="genre_argued_analysis",
            pre_rendered_layers={
                LAYER_CORE: bool(has_core),
                LAYER_IDENTITY: bool(has_identity),
            })
        return str(composed or base)
    except Exception:
        logger.warning("[composer] reuse composed speech failed — base kept",
                       exc_info=True)
        return base


def core_detail_label(core_ref: CoreRef | None) -> str:
    """Короткая метка выбора Core для трассы/Inspector (без текста промпта)."""
    if core_ref is None:
        return ""
    detail = (f"level={core_ref.detail_level} "
              f"reason={core_ref.detail_reason or 'n/a'} "
              f"origin={core_ref.origin or 'n/a'} "
              f"words={int(core_ref.compact_words or 0)} "
              f"doc={core_ref.document_revision or 'factory'}")
    if core_ref.source == "temporary" or core_ref.order_id:
        # Paid personality provenance: IDs/timestamps only, never prompt text.
        detail += (f" chat={int(core_ref.chat_id or 0)} "
                   f"order={core_ref.order_id or '-'} "
                   f"directive={core_ref.directive_id or '-'} "
                   f"expires={int(core_ref.expires_at or 0)} "
                   f"source={core_ref.source or '-'}")
    return detail


def core_lineage(core_ref: CoreRef | None) -> dict:
    """Payload provenance of a paid temporary Core (empty for ordinary Core)."""
    if core_ref is None or core_ref.source != "temporary":
        return {}
    return {
        "chat_id": int(core_ref.chat_id or 0),
        "order_id": str(core_ref.order_id or ""),
        "directive_id": str(core_ref.directive_id or ""),
        "expires_at": float(core_ref.expires_at or 0.0),
        "revision": int(core_ref.document_revision or 1)
        if str(core_ref.document_revision or "").isdigit() else 1,
        "source": str(core_ref.source or ""),
        "origin": str(core_ref.origin or ""),
    }


async def core_inspection(chat_id: int) -> dict:
    """Inspector-вид Core на текущем конфиге: редакция, версии, причина выбора.

    Inspector-side данные (SOUL-AMD.6.4/§10 «Effective Prompt Inspector»):
    что именно получит модель в слое ``core`` и почему. Сырого текста не
    отдаёт — ревизии/размеры/провенанс; тексты доступны владельцу отдельно.
    """
    try:
        ref = await resolve_core_ref(chat_id)
    except Exception:          # pragma: no cover — resolve уже fail-open
        ref = CoreRef(skip_reason="core_read_error")
    try:
        from services import prompt_registry as _pr
        factory_view = _pr.core_selection_view(None, source="default")
    except Exception:          # pragma: no cover — реестр недоступен
        factory_view = {}
    return {
        "chat_id": int(chat_id or 0),
        "doc_key": CORE_KEY,
        "level": ref.detail_level,
        "reason": ref.detail_reason,
        "source": ref.source,
        "origin": ref.origin,
        "document_revision": ref.document_revision,
        "active_revision": ref.revision,
        "chars": len(ref.text or ""),
        "compact_words": int(ref.compact_words or 0),
        "enabled": bool(ref.enabled),
        "skip_reason": ref.skip_reason,
        "factory_revisions": dict(factory_view.get("factory_revisions") or {}),
        "factory": {"full": factory_view.get("full") or {},
                    "compact": factory_view.get("compact") or {}},
        "edit_blocks": dict(factory_view.get("edit_blocks") or {}),
        "source_provenance": dict(factory_view.get("source_provenance") or {}),
    }


async def resolve_style_policy_ref(chat_id: int) -> StylePolicyRef:
    """Снимок effective Style Policy (единый владелец — ``services.style_policy``).

    ASAP3 §1: второго сборщика hint нет. Прежний fallback строил свой hint с
    дублирующими 400/5 и обрезкой посередине строки — он удалён. Если
    W3-модуль недоступен, снимок честно помечается ``style_policy_unavailable``
    (манифест не выдаёт частичный hint за полный). Никогда не бросает."""
    try:
        from services import style_policy as _sp
        ref = await _sp.resolve_style_policy_ref(chat_id)
        if ref is not None:
            return ref
    except Exception:          # pragma: no cover — защитная ветка
        logger.warning("[composer] style policy (W3) недоступна",
                       exc_info=True)
    return StylePolicyRef(skip_reason="style_policy_unavailable")


# ═════════════════════════════════════════════════════════════════════════════
# Per-turn snapshot (SOUL-15.5): один рендер личности на ход
# ═════════════════════════════════════════════════════════════════════════════

TURN_CACHE_MAX = 64
MANIFEST_CACHE_MAX = 32
_EVENT_DEDUP_MAX = 512
# Минимальная длина нормализованного фрагмента, который считается дублем
# owner-характера (короче — совпадение случайно: «бот», «да» и т.п.).
_DUPLICATE_MIN_CHARS = 8


@dataclass(frozen=True)
class TurnRefs:
    """Закреплённые на ход refs (immutable snapshot начатого запроса)."""

    core: CoreRef | None = None
    identity: IdentityRef | None = None
    style_policy: StylePolicyRef | None = None


_turn_lock = threading.Lock()
_turn_refs: "OrderedDict[tuple[int, str], TurnRefs]" = OrderedDict()
_manifest_lock = threading.Lock()
_manifests: "OrderedDict[tuple[int, str, str], PromptManifest]" = OrderedDict()
_last_layers: "OrderedDict[tuple[int, str], tuple[str, dict, int]]" = \
    OrderedDict()
_diffs: "OrderedDict[str, dict]" = OrderedDict()
_event_lock = threading.Lock()
_emitted_reasons: "OrderedDict[tuple[int, str], None]" = OrderedDict()

#: INS-TRACE/INS-EXACT: bounded журнал РЕАЛЬНЫХ provider-вызовов.
#: Хранит структуру + хэши + санитизированный точный текст (owner-debug).
#: Не телеметрия и не публичный лог: доступ только через Inspector.
PROVIDER_CALL_MAX = 24
_PROVIDER_TEXT_MAX = 60000
_provider_lock = threading.Lock()
_provider_calls: "OrderedDict[str, dict]" = OrderedDict()
#: Уникальный ключ записи: одинаковые тела ретраев не перезаписывают друг
#: друга (иначе «все попытки» фактически схлопывались в одну).
_provider_seq = itertools.count(1)


def _turn_key(chat_id: int, run_id: str | None) -> tuple[int, str] | None:
    if not run_id:
        return None
    return (int(chat_id or 0), str(run_id))


def pin_turn_refs(chat_id: int, run_id: str | None = None, *,
                  core: CoreRef | None = None,
                  identity: IdentityRef | None = None,
                  style_policy: StylePolicyRef | None = None) -> TurnRefs:
    """Закрепить refs за ходом: первый вызов выигрывает, далее — кэш.

    Так две LLM-стадии одного хода (tool-phase и L2 Writer) получают ОДИН
    рендер ``identity`` c одной ревизией, а правка Core/Policy в середине
    хода не раскалывает сборку на «половину новых правил» (SOUL-15.5).
    Без ``run_id`` — обычный проходной вызов (ничего не закрепляется).
    """
    key = _turn_key(chat_id, run_id)
    if key is None:
        return TurnRefs(core=core, identity=identity, style_policy=style_policy)
    with _turn_lock:
        stored = _turn_refs.get(key)
        if stored is None:
            stored = TurnRefs(core=core, identity=identity,
                              style_policy=style_policy)
        else:
            # Сливаем по слоям: уже закреплённый ref выигрывает, `None` в
            # закреплённом наборе означает «эта стадия слой не поставляет»
            # (turn_snapshot не знает про identity, tool-phase — про policy).
            stored = TurnRefs(
                core=stored.core if stored.core is not None else core,
                identity=(stored.identity if stored.identity is not None
                          else identity),
                style_policy=(stored.style_policy
                              if stored.style_policy is not None
                              else style_policy))
        _turn_refs[key] = stored
        while len(_turn_refs) > TURN_CACHE_MAX:
            _turn_refs.popitem(last=False)
        return stored


def recall_turn_refs(chat_id: int, run_id: str | None) -> TurnRefs | None:
    """Что уже закреплено за ходом (для тестов/Inspector/diagnostics)."""
    key = _turn_key(chat_id, run_id)
    if key is None:
        return None
    with _turn_lock:
        return _turn_refs.get(key)


def identity_from_text(text: str, *, chat_id: int = 0,
                       run_id: str | None = None, source: str = "chat",
                       skipped: str = "") -> IdentityRef:
    """Единый рендер личности: строится из УЖЕ собранного блока.

    Может быть вызван в обеих стадиях хода — ревизия останется общей.
    """
    ref = IdentityRef(text=str(text or ""), revision=_sha16(text),
                      source=str(source or "chat"), skipped=skipped)
    pinned = pin_turn_refs(chat_id, run_id, identity=ref).identity
    return pinned if pinned is not None else ref


async def turn_snapshot(chat_id: int, run_id: str | None, *,
                        speaker_user_id: int | None = None) -> TurnRefs:
    """Core/Policy хода: резолв + пин (SOUL-15.5). Никогда не бросает.

    Значения читаются ОДИН раз за ход: правка Core/Style Policy в середине
    хода не даёт «половину новых правил» ни в tool-phase, ни в L2 Writer.
    ``speaker_user_id`` (аддитивно) выбирает participant-scoped Core для
    ответа конкретному участнику; без него действует прежний chat-скоуп.
    """
    try:
        core = await resolve_core_ref(
            chat_id, speaker_user_id=speaker_user_id)
    except Exception:          # pragma: no cover — resolve уже fail-open
        core = CoreRef(skip_reason="core_read_error")
    try:
        policy = await resolve_style_policy_ref(chat_id)
    except Exception:          # pragma: no cover
        policy = StylePolicyRef(skip_reason="style_policy_read_error")
    return pin_turn_refs(chat_id, run_id, core=core, style_policy=policy)


async def resolve_base_source(chat_id: int, pg_key: str,
                              code_default: str = "") -> str:
    """Провенанс базы канала: chat override → global → default (код-канон)."""
    try:
        from services import hot_config as hot
        from services.chat_params import get_chat_param as _cpg
    except Exception:          # pragma: no cover
        return "default"
    try:
        value = await _cpg(chat_id, pg_key, None)
    except Exception:
        return "default"
    if value is None:
        return "default"
    try:
        global_value = hot.get(pg_key, None)
    except Exception:
        global_value = None
    if global_value is None:
        return "chat"
    return "global" if str(global_value) == str(value) else "chat"


def plan_ref_from_response_plan(response_plan: Any, extent_block: str,
                                *, source: str = "l1") -> PlanRef | None:
    """PlanRef из ResponsePlan: extent едет ЗНАЧЕНИЕМ (без алиасов, шов 3)."""
    if response_plan is None:
        return None
    extent = str(getattr(response_plan, "extent", "") or "")
    structure = str(getattr(response_plan, "structure", "") or "")
    tone = str(getattr(response_plan, "tone", "") or "")
    strategy = str(getattr(response_plan, "comic_strategy", "") or "")
    text = str(extent_block or "")
    return PlanRef(
        text=text, revision=(sha12(text) if text else ""), source=str(source),
        extent=extent, structure=structure, tone=tone,
        comic_strategy=strategy)


def reset_state() -> None:
    """Сброс кэшей композера (тесты, Inspector, длинный рантайм)."""
    with _turn_lock:
        _turn_refs.clear()
    with _manifest_lock:
        _manifests.clear()
        _last_layers.clear()
    with _event_lock:
        _emitted_reasons.clear()
    reset_provider_calls()


def get_manifest(chat_id: int, *, run_id: str | None = None,
                 writer: str | None = None) -> PromptManifest | None:
    """Манифест хода (seam W6 Prompt Inspector: «покажи effective layers»)."""
    with _manifest_lock:
        if writer is not None:
            exact = _manifests.get((int(chat_id or 0), str(run_id or "-"),
                                    str(writer)))
            if exact is not None or run_id is not None:
                return exact
            # Caller asked only by writer (no run_id): return the latest
            # manifest for that chat/writer, including generated response ids.
            for key, manifest in reversed(list(_manifests.items())):
                if (key[0] == int(chat_id or 0)
                        and key[2] == str(writer)):
                    return manifest
            return None
        for key, manifest in reversed(list(_manifests.items())):
            if key[0] != int(chat_id or 0):
                continue
            if run_id and key[1] != str(run_id):
                continue
            return manifest
        return None


# ═════════════════════════════════════════════════════════════════════════════
# Сборка
# ═════════════════════════════════════════════════════════════════════════════


def _trace(layer: str, *, block_id: str = "", text: str = "", owner: str = "",
           source: str = "code", revision: str = "", rendered: bool = False,
           skip_reason: str = "", conflict: str = "",
           detail: str = "") -> LayerTrace:
    origin = str(source or "code")
    if origin not in SOURCES:
        # Ref может называть свой этап («l1»/«library»); контракт трассы —
        # закрытый набор провенанса, поэтому неизвестный ярлык → `code`.
        origin = "code"
    return LayerTrace(
        layer=layer,
        block_id=str(block_id or layer),
        owner=str(owner or ""),
        source=origin,
        revision=str(revision or ""),
        chars=len(text or ""),
        tokens=(estimate_tokens(text) if rendered and text else 0),
        rendered=bool(rendered),
        skip_reason=str(skip_reason or ""),
        conflict=str(conflict or ""),
        detail=str(detail or ""),
        # Текст блока хранится только для ВКЛЮЧЁННЫХ слоёв: пропущенный слой
        # объясняется причиной, а не содержимым, которого модель не видела.
        text=(str(text) if rendered and text else ""),
    )


def _block_reason(block: Block, default: str) -> str:
    if not block.enabled:
        return block.skip_reason or default
    if not str(block.text or "").strip():
        return block.skip_reason or default
    return ""


def _append(parts: list[str], text: str) -> bool:
    if str(text or "").strip():
        parts.append(str(text))
        return True
    return False


def _joined(parts: Sequence[str]) -> str:
    return "\n\n".join(p for p in parts if p)


#: SPEECH-SIMPLIFY §4 / SPEECH-P0-CORE-SERIOUS: ИСТОРИЧЕСКИЕ слепки точных
#: абзацев, которые раньше вырезались из payload. P0-CORRECTIVE (25.10.2026,
#: §3) снял обрезку: активный owner-Core уходит в модель целиком, поэтому
#: литералы ниже в сборке не участвуют и сохранены только как история.
_CORE_HUMOR_TECHNIQUE_PARAGRAPH = (
    "Как рождается юмор. Когда разговор располагает к шутке, ищи неожиданную "
    "интерпретацию сказанного. Можешь принять оговорку, нелепую предпосылку "
    "или метафору буквально и исследовать её последствия. Если нашёл смешную "
    "идею, развивай её конкретными бытовыми деталями, воображаемыми правилами, "
    "предметами и ситуациями. Абсурд может нарастать, пока не закончится "
    "неожиданным, но внутренне связным выводом. Смешивай несовместимые "
    "области - бытовуху, философию, бюрократию, экономику, биологию, "
    "технологии, религию и устройство общества. Интересны не случайные "
    "сравнения, а связи, которые после прочтения кажутся почти логичными."
)
_CORE_RHYTHM_PARAGRAPH = (
    "Ритм. Не придерживайся одной длины или композиции ответа. Иногда "
    "достаточно трёх слов, иногда шутке требуется несколько предложений и "
    "нарастающий абсурд. Не обрывай удачную мысль ради искусственной "
    "краткости. Можно начать с неожиданного вывода, детали, возражения, "
    "воображаемой сцены или продолжения чужой мысли. Не объясняй собственные "
    "шутки, не объявляй используемые приёмы."
)


#: SPEECH-P0-CORE-SERIOUS (25.10.2026, active-core.md §5): точный
#: абзац P2 активного owner-Core (759 симв., sha12 e551049be4d0) —
#: байт-в-байт равен PREV_PERSONALITY_CORE v1/v2. Конкурирует с
#: короткой HUMOR-директивой: эскалация, «развивай идею»,
#: несколько предложений ради шутки.
_CORE_ACTIVE_HUMOR_PARAGRAPH = (
    "**Как рождается юмор.** Когда разговор располагает к шутке, ищи "
    "неожиданную интерпретацию сказанного. Можешь принять случайную "
    "оговорку, нелепую предпосылку или метафору буквально и "
    "исследовать, к каким последствиям это приведёт. Если нашёл смешную "
    "идею, развивай её, а не бросай после первой фразы. Добавляй "
    "неожиданные, но логически связанные последствия, конкретные "
    "бытовые детали, воображаемые правила, предметы и ситуации. Абсурд "
    "может постепенно нарастать, пока не закончится неожиданным "
    "выводом. Свободно смешивай несовместимые области: бытовуху, "
    "философию, бюрократию, экономику, биологию, технологии, религию, "
    "криминалистику, устройство общества. Интересны не случайные "
    "сравнения, а неожиданные связи, которые после прочтения кажутся "
    "почти логичными."
)

#: Точный абзац P5 активного owner-Core (498 симв.,
#: sha12 3cad0802336d) — оперативный регулятор длины/композиции;
#: конкурирует с коротким RESPONSE_LENGTH.
_CORE_ACTIVE_RHYTHM_PARAGRAPH = (
    "**Ритм.** Не придерживайся одной длины ответа. Иногда достаточно "
    "трёх слов или одного слова. Иногда хорошая шутка требует "
    "нескольких предложений и нарастающего абсурда. Не обрывай удачную "
    "мысль ради искусственной краткости. Не используй постоянно одну "
    "композицию. Можешь начать с неожиданного вывода, нелепой детали, "
    "возражения, воображаемой сцены или продолжения мысли другого "
    "человека. Не объясняй собственные шутки, не называй использованные "
    "приёмы и не сообщай, что сейчас будешь иронизировать."
)


def simplify_core_for_prompt(text: str) -> str:
    """Payload-сборка Core: БЕЗ обрезки, только fail-safe нормализация входа.

    P0-CORRECTIVE (25.10.2026, §3 source-owner-p0-corrective «проверить
    применение полного актуального Core без произвольного бюджетного
    обрезания»): прежний allowlist вырезал из активного owner-Core абзацы
    P2/P5/P3 (759+498+785 симв.) и отдавал модели 1246 вместо 3294. Это
    произвольная подмена авторского текста на сборке, поэтому фильтр снят:
    функция оставлена как identity/fail-safe (совместимость вызовов и
    ``speech_owner_block``), хранимый Core в БД не меняется, ни один абзац
    не удаляется и не переписывается.

    Точные прежние абзацы-литералы ниже сохранены как исторические слепки
    (``_CORE_*``): они больше не участвуют в сборке.
    """
    try:
        return str(text or "")
    except Exception:      # pragma: no cover — сборка промпта не падает
        return ""


def _functional_identity_under_temporary(text: str) -> str:
    """Only functional identity guards survive a full temporary replacement.

    The permanent ``<Persona>`` block carries character, habits and accumulated
    behavior rules; under a paid temporary personality it must not be mixed
    with the new character.  Truthfulness rules and the owner's AI-disclosure
    setting are functional and stay in their existing blocks.
    """
    raw = str(text or "")
    if not raw.strip():
        return ""
    parts: list[str] = []
    try:
        for match in re.findall(
                r"<Character_Rules>.*?</Character_Rules>", raw,
                flags=re.DOTALL):
            if match.strip() and match.strip() not in parts:
                parts.append(match.strip())
    except Exception:          # pragma: no cover — defensive parse
        pass
    try:
        from services import bot_persona as _bp
        from services import mca_self_model as _msm
        for marker in (
                getattr(_bp, "_NO_AI_DISCLOSURE_BLOCK", ""),
                getattr(_msm, "SELF_MODEL_FALSE_BLOCK", "")):
            if marker and marker in raw and marker not in parts:
                parts.append(marker)
    except Exception:          # pragma: no cover — disclosure lookup fail-open
        pass
    return "\n\n".join(parts)


def _compose(plan: PromptPlan) -> PromptManifest:
    from services import prompt_style_blocks as psb
    from services import mca_expression as _expr_mod

    gates = plan.gates if isinstance(plan.gates, GateState) \
        else gates_from_config()
    profile = plan.profile if plan.profile in PROFILES else PROFILE_MACHINE_JSON
    writer = str(plan.writer or "")
    chat_id = int(plan.chat_id or 0)
    speech = profile in _SPEECH_PROFILES
    core_allowed = profile in _CORE_PROFILES
    profile_reason = _PROFILE_REASON.get(profile, "profile:machine_stage")

    traces: list[LayerTrace] = []
    conflicts: list[ConflictRecord] = []
    parts: list[str] = []
    # QUOTA-REMOVAL (ADDENDUM #3 §2.7): аддитивного бюджета инструкций нет.
    # Слои рендерятся по порядку и по смыслу (owner/gates/profile), а не по
    # остатку квоты. Реальное окно модели — `model_capacity` на стороне вызова.

    # ── 1. channel_contract: техническая база канала/профиля ────────────────
    base_raw = str(plan.base_prompt or "")
    mode_candidate = ""
    channel_output = ""
    base_reason = ""
    if speech and plan.include_mode_block:
        mode_candidate, base_text, mode_block = psb.resolve_mode_parts(
            base_raw, plan.response_mode,
            extent_block=(plan.response_plan.text
                          if plan.response_plan is not None else ""),
            modes_enabled=bool(gates.smart_verbalizer_modes_enabled))
        if not gates.smart_verbalizer_modes_enabled:
            # Тихая подстановка PREV-канона больше не «тихая»: причина видна.
            base_reason = "verbilizer_modes_disabled"
        if mode_candidate == "deep_research":
            channel_output = psb.format_block(plan.channel,
                                             html_safe=plan.html_safe)
    else:
        # tool-phase: база канала как есть (режимный блок на этом пути
        # никогда не рендерился), полнота едет слоем response_plan.
        base_text = base_raw
    base_rendered = _append(parts, base_text)
    if not base_rendered:
        base_reason = "channel_contract_missing"
    traces.append(_trace(
        LAYER_CHANNEL_CONTRACT, block_id="channel_canon", text=base_text,
        owner="channel", source=str(plan.base_source or "default"),
        revision=sha12(base_text), rendered=base_rendered,
        skip_reason=base_reason))
    # MODE-совместимость: часть L1-базы канала (source-of-truth §1.2), а не
    # план. Extent/план ЗАМЕНЯЕТ её (как и в `compose_verbalizer_system`),
    # поэтому при непустом плане блока нет вообще.
    mode_compat = ""
    if speech and plan.include_mode_block:
        plan_text_now = (str(plan.response_plan.text or "")
                         if plan.response_plan is not None else "")
        if not plan_text_now.strip():
            mode_compat = str(mode_block or "")
    if mode_compat:
        _append(parts, mode_compat)
        traces.append(_trace(
            LAYER_CHANNEL_CONTRACT, block_id="mode_block", text=mode_compat,
            owner="legacy_canon", source="code",
            revision=sha12(mode_compat), rendered=True))

    # ── 2. core: Personality Core (единственная точка инъекции) ─────────────
    core_text = ""
    core_ref = plan.core
    core_detail = core_detail_label(core_ref)
    if not core_allowed:
        traces.append(_trace(
            LAYER_CORE, block_id="core", owner="core",
            revision=(core_ref.revision if core_ref is not None else ""),
            skip_reason=profile_reason, detail=core_detail))
    elif (not gates.character_core_enabled
          and not core_is_temporary(core_ref)):
        # The feature switch enables the ordinary/base Core.  A purchased
        # temporary personality is already-authorized session state and must
        # be applied even when the base Core switch is off.
        traces.append(_trace(
            LAYER_CORE, block_id="core", owner="core",
            revision=(core_ref.revision if core_ref is not None else ""),
            source=(core_ref.source if core_ref is not None else "default"),
            skip_reason="core_disabled", detail=core_detail))
    else:
        reason = ""
        if core_ref is None:
            reason = "core_absent"
        elif not core_ref.enabled:
            reason = core_ref.skip_reason or "core_disabled"
        elif not str(core_ref.text or "").strip():
            reason = core_ref.skip_reason or "core_absent"
        if reason:
            traces.append(_trace(
                LAYER_CORE, block_id="core", owner="core",
                revision=(core_ref.revision if core_ref is not None else ""),
                source=(core_ref.source if core_ref is not None else "default"),
                skip_reason=reason, detail=core_detail))
        else:
            core_text = simplify_core_for_prompt(str(core_ref.text))
            # Reused/pre-composed requests carry layer metadata; the same
            # role layer is never appended a second time.  This is a formal
            # layer fact, not a substring search in prompt/user text.
            pre_core = bool((plan.pre_rendered_layers or {}).get(LAYER_CORE))
            if pre_core:
                traces.append(_trace(
                    LAYER_CORE, block_id="core", owner="core",
                    source=core_ref.source, revision=core_ref.revision,
                    rendered=False, skip_reason="already_rendered_metadata",
                    detail=(core_detail + " pre_rendered=metadata").strip()))
            else:
                # QUOTA-REMOVAL (ADDENDUM #3 §2.7): Core — обязательный слой и
                # никакой квотой не вытесняется и не понижается. `detail_level`
                # владельца — единственный источник выбора редакции (см.
                # `prompt_registry.core_selection`).
                _append(parts, core_text)
                traces.append(_trace(
                    LAYER_CORE, block_id="core", text=core_text, owner="core",
                    source=core_ref.source, revision=core_ref.revision,
                    rendered=True, detail=core_detail))

    # A rendered temporary Core is the authoritative effective personality.
    # Permanent character/voice layers below are not mixed into it; only
    # functional instructions (facts, tools, channel, current plan/request)
    # stay active.
    pre_core_rendered = bool(
        (plan.pre_rendered_layers or {}).get(LAYER_CORE))
    temporary_effective = bool(
        (core_text.strip() or pre_core_rendered) and core_ref is not None
        and core_ref.source == "temporary")

    # ── 3. identity: имя/биография/отношения/owner style ────────────────────
    identity_text = ""
    identity_ref = plan.identity
    if not speech:
        traces.append(_trace(
            LAYER_IDENTITY, block_id="identity", owner="persona",
            revision=(identity_ref.revision if identity_ref is not None else ""),
            skip_reason=profile_reason))
    elif bool((plan.pre_rendered_layers or {}).get(LAYER_IDENTITY)):
        # Reused/pre-composed request already carries the identity layer.
        traces.append(_trace(
            LAYER_IDENTITY, block_id="identity", owner="persona",
            revision=(identity_ref.revision if identity_ref is not None else ""),
            source=(identity_ref.source if identity_ref is not None else "chat"),
            skip_reason="already_rendered_metadata"))
    elif not gates.persona_enabled:
        traces.append(_trace(
            LAYER_IDENTITY, block_id="identity", owner="persona",
            revision=(identity_ref.revision if identity_ref is not None else ""),
            skip_reason="persona_disabled"))
    else:
        raw_identity = str(identity_ref.text or "") \
            if identity_ref is not None else ""
        degraded = "" if gates.character_layers_enabled \
            else "character_layers_disabled"
        source = str(identity_ref.source) if identity_ref is not None else "chat"
        if temporary_effective:
            raw_identity = _functional_identity_under_temporary(raw_identity)
        if not raw_identity.strip():
            reason = ("replaced_by_temporary_personality"
                      if temporary_effective else
                      ((identity_ref.skipped if identity_ref is not None else "")
                       or _ABSENT_REASON[LAYER_IDENTITY]))
            traces.append(_trace(
                LAYER_IDENTITY, block_id="identity", owner="persona",
                source=source, skip_reason=reason))
        else:
            identity_text = raw_identity
            revision = (identity_ref.revision if identity_ref is not None
                        else "") or _sha16(identity_text)
            duplicate = _duplicate_character_segment(identity_text, core_text)
            conflict_id = ""
            if duplicate:
                kept = [line for line in identity_text.splitlines()
                        if line.strip() != duplicate.strip()]
                identity_text = "\n".join(kept).strip("\n ")
                conflict_id = "duplicate_owner_character"
                conflicts.append(ConflictRecord(
                    conflict_id=conflict_id, outcome="keep_stronger",
                    layer=LAYER_IDENTITY, block_id="identity",
                    detail="owner_character_already_rendered_by_core",
                    provenance=f"core:{sha12(core_text)}|identity:{revision}"))
                revision = _sha16(identity_text)
            _append(parts, identity_text)
            traces.append(_trace(
                LAYER_IDENTITY, block_id="identity", text=identity_text,
                owner="persona", source=source,
                revision=revision, rendered=True, skip_reason=degraded,
                conflict=conflict_id,
                detail=("temporary_personality_replaced_legacy"
                        if temporary_effective else "")))

    # ── 4. self_model_traits ────────────────────────────────────────────────
    self_model = plan.self_model
    if not speech:
        traces.append(_trace(
            LAYER_SELF_MODEL_TRAITS, block_id="self_model_traits",
            owner="self_model", skip_reason=profile_reason))
    elif temporary_effective:
        traces.append(_trace(
            LAYER_SELF_MODEL_TRAITS, block_id="self_model_traits",
            owner="self_model", skip_reason="replaced_by_temporary_personality"))
    elif self_model is None or not str(self_model.text or "").strip():
        # В текущем рантайме черты/кадр SelfModel рендерятся ВНУТРИ
        # личности (bot_persona.resolve_character_context →
        # build_persona_prompt_block), поэтому отдельного блока нет. Это не
        # молчаливая потеря: причина названа явно.
        traces.append(_trace(
            LAYER_SELF_MODEL_TRAITS, block_id="self_model_traits",
            owner="self_model", skip_reason="self_model_folded_into_identity"))
    else:
        _append(parts, self_model.text)
        traces.append(_trace(
            LAYER_SELF_MODEL_TRAITS, block_id="self_model_traits",
            text=self_model.text, owner="self_model",
            source=str(self_model.source or "chat"),
            revision=str(self_model.revision or _sha16(self_model.text)),
            rendered=True))

    # ── 5. context_lessons: scoped prefs + verified lessons + сигнал речи ───
    lessons_traces: list[LayerTrace] = []
    if not speech:
        lessons_traces.append(_trace(
            LAYER_CONTEXT_LESSONS, block_id="context_lessons",
            owner="legacy_canon", skip_reason=profile_reason))
    else:
        ordered: list[tuple[Block, str]] = []
        ordered.extend((b, "l1") for b in (plan.scoped_requests or ()))
        ordered.extend((b, "experience") for b in (plan.lessons or ()))
        if plan.speech is not None:
            ordered.append((plan.speech, "l1"))
        for block, owner in ordered:
            # Experience lessons are filtered by their owner (the direct
            # path keeps technical lessons and drops only incompatible social
            # preferences under a full temporary personality).  The composer
            # must not blanket-suppress the remaining functional lessons.
            reason = _block_reason(
                block, _ABSENT_REASON[LAYER_CONTEXT_LESSONS])
            rendered = not reason
            if rendered:
                _append(parts, block.text)
            lessons_traces.append(_trace(
                LAYER_CONTEXT_LESSONS,
                block_id=str(block.block_id or LAYER_CONTEXT_LESSONS),
                text=str(block.text if rendered else ""), owner=owner,
                source=str(block.source or "code"),
                revision=str(block.revision or
                             (_sha12_safe(block.text) if rendered else "")),
                rendered=rendered, skip_reason=reason))
        if not lessons_traces:
            lessons_traces.append(_trace(
                LAYER_CONTEXT_LESSONS, block_id=LAYER_CONTEXT_LESSONS,
                owner="experience", skip_reason="lessons_absent"))
    traces.extend(lessons_traces)

    # ── 6. response_plan: extent/структура/тон + (опц.) comic_strategy ──────
    plan_ref = plan.response_plan
    plan_text = str(plan_ref.text or "") if plan_ref is not None else ""
    if not speech:
        traces.append(_trace(
            LAYER_RESPONSE_PLAN, block_id="response_plan", owner="l1",
            skip_reason=profile_reason))
    elif not gates.response_plan_enabled:
        traces.append(_trace(
            LAYER_RESPONSE_PLAN, block_id="response_plan", owner="l1",
            skip_reason="response_plan_disabled"))
    elif not plan_text.strip():
        reason = ""
        if plan_ref is not None:
            reason = plan_ref.skip_reason
        traces.append(_trace(
            LAYER_RESPONSE_PLAN, block_id="response_plan", owner="l1",
            source=(str(plan_ref.source) if plan_ref is not None else "l1"),
            revision=(str(plan_ref.revision) if plan_ref is not None else ""),
            skip_reason=reason or "response_plan_absent"))
    else:
        _append(parts, plan_text)
        plan_revision = str(plan_ref.revision or _sha16(plan_text))
        plan_conflict = ""
        if str(plan_ref.extent or "").strip() and _extent_unknown(
                plan_ref.extent):
            plan_conflict = "one_word_not_supported"
            conflicts.append(ConflictRecord(
                conflict_id=plan_conflict, outcome="conflict_reported",
                layer=LAYER_RESPONSE_PLAN, block_id="response_plan",
                detail=f"extent={plan_ref.extent}",
                provenance=f"plan:{plan_revision}"))
        traces.append(_trace(
            LAYER_RESPONSE_PLAN, block_id="response_plan", text=plan_text,
            owner="l1", source=str(plan_ref.source or "l1"),
            revision=plan_revision, rendered=True, conflict=plan_conflict))

    # ── 7. speech_base: короткая манера/юмор/длина/достоверность ───────────
    # P0 SPEECH-SIMPLIFY §2.1-2.3/§5: один короткий блок существующего
    # речевого слоя; не зависит от режима мата и не дублирует Core.
    _base_l = str(plan.base_prompt or "").lower()
    _functional_writer = (
        any(tag in str(plan.writer or "").lower()
            for tag in ("factcheck", "summary", "checkup", "search", "youtube",
                        "web"))
        or any(marker in _base_l
               for marker in ("фактчекер", "betterstack", "сводк", "checkup",
                              "summary")))
    _explicit_base = plan.include_speech_base
    if temporary_effective:
        speech_base_text = ""
        traces.append(_trace(
            LAYER_CHANNEL_CONTRACT, block_id="speech_base", owner="core",
            skip_reason="replaced_by_temporary_personality"))
    else:
        if _explicit_base is None:
            speech_base_on = (profile in ("speech_plain", "speech_rich")
                              and not _functional_writer)
        else:
            # Явное решение вызывающего (единый речевой шов жанра): прежняя
            # эвристика «функционального Writer'а» не применяется молча.
            speech_base_on = bool(_explicit_base)
        speech_base_text = psb.speech_base_block() if speech_base_on else ""
        if speech_base_text and speech_base_text not in "\n".join(parts):
            _append(parts, speech_base_text)
            if _explicit_base is not None:
                # Явный путь: слой виден в манифесте (пропуск слоя не бывает
                # неназванным — §6 инвариант 5 контракта).
                traces.append(_trace(
                    LAYER_CHANNEL_CONTRACT, block_id="speech_base",
                    text=speech_base_text, owner="core", source="code",
                    revision=sha12(speech_base_text), rendered=True))
        elif _explicit_base is not None:
            traces.append(_trace(
                LAYER_CHANNEL_CONTRACT, block_id="speech_base", owner="core",
                skip_reason="character_speech_disabled"))

    # ── 7. expression: эмоциональная температура/резкость (soft) ───────────
    expression = plan.expression
    expression_final = ""
    if not speech:
        traces.append(_trace(LAYER_EXPRESSION, block_id="expression",
                             owner="core", skip_reason=profile_reason))
    elif temporary_effective:
        traces.append(_trace(
            LAYER_EXPRESSION, block_id="expression", owner="core",
            source=(str(expression.source) if expression is not None
                    else "global"),
            revision=(str(expression.revision) if expression is not None
                      else ""),
            skip_reason="replaced_by_temporary_personality"))
    elif expression is None or not str(expression.text or "").strip() \
            or not expression.enabled:
        reason = (expression.skip_reason if expression is not None else "") \
            or "expression_absent"
        traces.append(_trace(
            LAYER_EXPRESSION, block_id="expression", owner="core",
            source=(str(expression.source) if expression is not None
                    else "global"),
            revision=(str(expression.revision) if expression is not None
                      else ""),
            skip_reason=reason))
    else:
        text = str(expression.text)
        # P0-E v2 (24.10.2026): тот же режим речи повторяется ФИНАЛЬНЫМ
        # контрактом в самом конце system. Замер: слой стоит на 85.0–96.3%
        # полной сборки, а последние ~320 симв. занимает другой слой —
        # поэтому хвост получает ту же директиву с явной пометкой приоритета.
        # Источник текста один (`mca_expression.PROFANITY_INSTRUCTIONS`):
        # второго регулятора частоты, квот и постпроцессора нет.
        expression_final = _expr_mod.render_expression_final_contract(
            getattr(expression, "mode", ""))
        # QUOTA-REMOVAL (ADDENDUM #3 §2.7): `budget_excluded` для Expression
        # удалён вместе с аддитивным бюджетом — режим речи не может исчезнуть
        # из payload из-за локальной квоты.
        _append(parts, text)
        traces.append(_trace(
            LAYER_EXPRESSION, block_id="expression",
            text=(text + ("\n\n" + expression_final if expression_final
                          else "")),
            owner="core", source=str(expression.source or "global"),
            revision=str(expression.revision or _sha16(text)),
            rendered=True,
            detail=(f"final_contract=tail chars={len(expression_final)}"
                    if expression_final else "")))

    # ── 8. humor_craft (приёмы, не личность; 0 доп. LLM) ───────────────────
    if not speech:
        traces.append(_trace(LAYER_HUMOR_CRAFT, block_id="humor_craft",
                             owner="library", skip_reason=profile_reason))
    elif temporary_effective:
        traces.append(_trace(
            LAYER_HUMOR_CRAFT, block_id="humor_craft", owner="library",
            revision=(plan.humor.revision if plan.humor is not None else ""),
            skip_reason="replaced_by_temporary_personality"))
    elif str(getattr(plan, "humor_skip_reason", "") or ""):
        # Жанровая причина (ASAP-FC-VOICE-01 / A): публичный жанр спорит
        # доказательствами, приёмы юмора Direct к нему не подключены — причина
        # названа явно, а не спрятана за общим «выключено настройкой».
        traces.append(_trace(
            LAYER_HUMOR_CRAFT, block_id="humor_craft", owner="library",
            revision=(plan.humor.revision if plan.humor is not None else ""),
            skip_reason=str(plan.humor_skip_reason)))
    elif not gates.humor_craft_enabled:
        # SOUL-06.7: диагностическое выключение ремесла (Core живёт).
        traces.append(_trace(LAYER_HUMOR_CRAFT, block_id="humor_craft",
                             owner="library",
                             revision=(plan.humor.revision
                                       if plan.humor is not None else ""),
                             skip_reason="humor_disabled"))
    elif plan.humor is None or not str(plan.humor.text or "").strip():
        reason = (plan.humor.skip_reason if plan.humor is not None else "") \
            or ("humor_no_strategy")
        strategy = str(getattr(plan.response_plan, "comic_strategy", "") or "") \
            if plan.response_plan is not None else ""
        if plan.humor is None and strategy and strategy != "none":
            reason = "humor_disabled"
        traces.append(_trace(LAYER_HUMOR_CRAFT, block_id="humor_craft",
                             owner="library",
                             revision=(plan.humor.revision
                                       if plan.humor is not None else ""),
                             skip_reason=reason))
    else:
        reason = "" if plan.humor.enabled else (
            plan.humor.skip_reason or "humor_disabled")
        if reason:
            traces.append(_trace(LAYER_HUMOR_CRAFT, block_id="humor_craft",
                                 owner="library",
                                 revision=plan.humor.revision,
                                 skip_reason=reason))
        else:
            humor_text = str(plan.humor.text)
            if humor_text.strip() and any(
                    humor_text.strip() in str(p) for p in parts):
                traces.append(_trace(
                    LAYER_HUMOR_CRAFT, block_id="humor_craft",
                    owner="library", revision=plan.humor.revision,
                    skip_reason="humor_folded_into_speech_base"))
            else:
                _append(parts, plan.humor.text)
                traces.append(_trace(
                    LAYER_HUMOR_CRAFT, block_id="humor_craft",
                    text=plan.humor.text, owner="library",
                    source=str(plan.humor.source or "library"),
                    revision=str(plan.humor.revision or _sha16(
                        plan.humor.text)),
                    rendered=True))

    # ── 9. few_shot ─────────────────────────────────────────────────────────
    # ADD-EXP §3.2/§3.3: набор регистра речи идёт ДО humor-примеров, своим
    # блоком (owner `core`) и со своими честными причинами пропуска.
    expr_examples = tuple(getattr(plan, "expression_examples", ()) or ())
    if not speech:
        traces.append(_trace(LAYER_FEW_SHOT, block_id="expression_examples",
                             owner="core", skip_reason=profile_reason))
    elif temporary_effective:
        traces.append(_trace(
            LAYER_FEW_SHOT, block_id="expression_examples", owner="core",
            skip_reason="replaced_by_temporary_personality"))
    elif not gates.expression_examples_enabled:
        traces.append(_trace(LAYER_FEW_SHOT, block_id="expression_examples",
                             owner="core",
                             skip_reason="expression_examples_disabled"))
    elif not expr_examples:
        traces.append(_trace(LAYER_FEW_SHOT, block_id="expression_examples",
                             owner="core",
                             skip_reason="expression_examples_absent"))
    else:
        for block in expr_examples:
            reason = _block_reason(block, "expression_examples_absent")
            if not reason and not gates.expression_examples_enabled:
                reason = "expression_examples_disabled"
            rendered = not reason
            if rendered:
                _append(parts, block.text)
            traces.append(_trace(
                LAYER_FEW_SHOT,
                block_id=block.block_id or "expression_examples",
                text=block.text if rendered else "", owner="core",
                source=str(block.source or "global"),
                revision=str(block.revision or
                             (_sha12_safe(block.text) if rendered else "")),
                rendered=rendered, skip_reason=reason))
    if not speech:
        traces.append(_trace(LAYER_FEW_SHOT, block_id="few_shot",
                             owner="library", skip_reason=profile_reason))
    elif temporary_effective:
        traces.append(_trace(
            LAYER_FEW_SHOT, block_id="few_shot", owner="library",
            skip_reason="replaced_by_temporary_personality"))
    elif not gates.humor_library_enabled and not plan.samples:
        traces.append(_trace(LAYER_FEW_SHOT, block_id="few_shot",
                             owner="library", skip_reason="samples_disabled"))
    elif not plan.samples:
        traces.append(_trace(LAYER_FEW_SHOT, block_id="few_shot",
                             owner="library", skip_reason="samples_absent"))
    else:
        for block in plan.samples:
            reason = _block_reason(block, "samples_absent")
            if not reason and not gates.humor_library_enabled:
                reason = "samples_disabled"
            rendered = not reason
            if rendered:
                _append(parts, block.text)
            traces.append(_trace(
                LAYER_FEW_SHOT, block_id=block.block_id or "few_shot",
                text=block.text if rendered else "", owner="library",
                source=str(block.source or "library"),
                revision=str(block.revision or
                             (_sha12_safe(block.text) if rendered else "")),
                rendered=rendered, skip_reason=reason))

    # ── 10. style_policy_hint (короткий hint; исполнение — W3) ─────────────
    policy = plan.style_policy
    if not speech:
        traces.append(_trace(LAYER_STYLE_POLICY_HINT,
                             block_id="style_policy_hint",
                             owner="style_policy", skip_reason=profile_reason))
    elif temporary_effective:
        traces.append(_trace(
            LAYER_STYLE_POLICY_HINT, block_id="style_policy_hint",
            owner="style_policy",
            revision=(policy.revision if policy is not None else ""),
            source=(str(policy.source) if policy is not None else "default"),
            skip_reason="replaced_by_temporary_personality"))
    elif not gates.speech_style_policy_enabled:
        traces.append(_trace(
            LAYER_STYLE_POLICY_HINT, block_id="style_policy_hint",
            owner="style_policy",
            revision=(policy.revision if policy is not None else ""),
            skip_reason="style_policy_disabled"))
    elif policy is None or not str(policy.hint or "").strip() \
            or not policy.enabled:
        reason = (policy.skip_reason if policy is not None else "") \
            or "style_policy_absent"
        traces.append(_trace(
            LAYER_STYLE_POLICY_HINT, block_id="style_policy_hint",
            owner="style_policy",
            revision=(policy.revision if policy is not None else ""),
            source=(str(policy.source) if policy is not None else "default"),
            skip_reason=reason))
    else:
        hint_text = str(policy.hint)
        # QUOTA-REMOVAL (ADDENDUM #3 §2.7): прод-симптом
        # `style_policy_hint → budget_excluded` устранён вместе с квотой —
        # hint рендерится всегда, когда он активен и разрешён осью.
        _append(parts, hint_text)
        traces.append(_trace(
            LAYER_STYLE_POLICY_HINT, block_id="style_policy_hint",
            text=hint_text, owner="style_policy",
            source=str(policy.source or "default"),
            revision=str(policy.revision or _sha16(hint_text)),
            rendered=True))

    # ── 11. channel_output: финальные ограничения вывода канала ────────────
    if not speech:
        traces.append(_trace(LAYER_CHANNEL_OUTPUT, block_id="channel_output",
                             owner="channel", skip_reason=profile_reason))
    elif not str(channel_output or "").strip():
        traces.append(_trace(LAYER_CHANNEL_OUTPUT, block_id="channel_output",
                             owner="channel",
                             skip_reason="channel_output_not_required"))
    else:
        _append(parts, channel_output)
        traces.append(_trace(
            LAYER_CHANNEL_OUTPUT, block_id="channel_output",
            text=channel_output, owner="channel",
            source=str(plan.channel or "plain"),
            revision=sha12(channel_output), rendered=True))

    # ── 12. expression final contract: тот же режим речи в САМОМ КОНЦЕ ──────
    # Слой стоит НЕ в конце сборки (85–96%), последним модель читает другой
    # блок. Финальный контракт повторяет ту же директиву из единственного
    # источника (`mca_expression.PROFANITY_INSTRUCTIONS`) с пометкой
    # приоритета; второго регулятора частоты не появляется. Учтён в трассе
    # слоя `expression` (`detail=final_contract=tail`), отдельного слоя нет.
    if expression_final:
        _append(parts, expression_final)

    system = _joined(parts)
    # INS-CONFLICT: устаревшие служебные метки `SOUL-*` не должны попадать в
    # модель. Проверка по ФАКТИЧЕСКИ отрендеренным блокам (не по конфигу):
    # метка есть в payload → честный conflict_reported с провенансом.
    for trace in traces:
        if not trace.rendered or not trace.text:
            continue
        found = _SOUL_LABEL_RE.findall(trace.text)
        if not found:
            continue
        conflicts.append(ConflictRecord(
            conflict_id="soul_legacy_label_in_payload",
            outcome="conflict_reported", layer=trace.layer,
            block_id=trace.block_id,
            detail="labels=%s" % ",".join(sorted(set(found))[:4]),
            provenance="%s:%s" % (trace.owner or "code",
                                  trace.revision or sha12(trace.text))))
    versions = _versions(plan, profile, base_text, core_text, identity_text,
                         lessons_traces, traces)
    manifest_flags = gates.as_flags()
    core_ref_for_flags = plan.core
    if core_ref_for_flags is not None:
        manifest_flags["personality_degraded"] = bool(
            getattr(core_ref_for_flags, "degraded", False))
        if str(getattr(core_ref_for_flags, "resolution_state", "") or ""):
            versions = dict(versions)
            versions["personality_resolution"] = str(
                getattr(core_ref_for_flags, "resolution_state", "") or "")
        if str(getattr(core_ref_for_flags, "degradation", "") or ""):
            versions = dict(versions)
            versions["personality_degradation"] = str(
                getattr(core_ref_for_flags, "degradation", "") or "")
    manifest = PromptManifest(
        system=system,
        user_parts=tuple(str(p) for p in (plan.user_parts or ())),
        layers=tuple(traces),
        versions=versions,
        flags=manifest_flags,
        conflicts=tuple(conflicts),
        manifest_id=_manifest_id(system, plan.user_parts or (), versions),
        profile=profile,
        writer=writer,
        chat_id=chat_id,
        run_id=(str(plan.run_id) if plan.run_id else None),
        tokens_total=estimate_tokens(system),
        context_representation=str(plan.context_representation or ""),
        speech_projection=dict(plan.speech_projection or {}),
        self_correction=dict(plan.self_correction or {}),
        core_lineage=(core_lineage(plan.core) if core_text else {}),
    )
    _remember(manifest)
    return manifest


def _sha12_safe(text: str) -> str:
    try:
        return sha12(text)
    except Exception:          # pragma: no cover
        return ""


def _extent_unknown(extent: str) -> bool:
    """Значение extent, которого нет в ``response_extent.EXTENTS`` (шов 3)."""
    try:
        from services import response_extent as _extent
        return str(extent).strip() not in _extent.EXTENTS
    except Exception:          # pragma: no cover
        return False


def _duplicate_character_segment(identity: str, core: str) -> str:
    """Найти owner-характер, который уже пришёл слоем Core (SOUL-03.6).

    Возвращает сегмент identity, который надо снять (или ""). Работает по
    значимым строкам: ``Характер: …`` и любые строки, дословно совпадающие с
    Core. Ничего не «сочиняет» и не трогает остальную персону.
    """
    core_norm = _norm_for_compare(core)
    if not core_norm:
        return ""
    for line in str(identity or "").splitlines():
        candidate = line.strip()
        if not candidate:
            continue
        value = candidate.split(":", 1)[1].strip() if ":" in candidate \
            else candidate
        norm = _norm_for_compare(value)
        if len(norm) < _DUPLICATE_MIN_CHARS:
            continue
        if norm and norm in core_norm:
            return candidate
    return ""


def _versions(plan: PromptPlan, profile: str, base_text: str, core_text: str,
              identity_text: str, lessons_traces: Sequence[LayerTrace],
              traces: Sequence[LayerTrace]) -> dict[str, str]:
    """Версии всех источников (§2: core/style_policy/identity/...)."""
    policy = plan.style_policy
    samples = plan.samples
    plan_ref = plan.response_plan
    lessons_rev = ",".join(t.revision for t in lessons_traces if t.revision)
    sample_rev = ",".join(
        str(s.revision or s.library_version or sha12(s.text))
        for s in samples) if samples else ""
    expr_trace = next((t for t in traces
                       if t.layer == LAYER_EXPRESSION and t.rendered), None)
    expr_examples_trace = next(
        (t for t in traces if t.block_id == "expression_examples"
         and t.rendered), None)
    identity = plan.identity
    core = plan.core
    return {
        "core": (core.revision if core is not None else ""),
        # Какая редакция Core действует и почему (SOUL-AMD.1.1/§10):
        # «compact:owner_setting» | «full:owner_setting» | «compact:factory_default».
        # QUOTA-REMOVAL (ADDENDUM #3 §2.7): причины `context_budget` больше нет.
        "core_detail": ((f"{core.detail_level}:{core.detail_reason}"
                         if core is not None and core.detail_reason else "")
                        if core is not None else ""),
        "style_policy": (policy.revision if policy is not None else ""),
        "identity": ((identity.revision if identity is not None else "")
                     or (_sha16(identity_text) if identity_text else "")),
        "self_model": (plan.self_model.revision
                       if plan.self_model is not None else ""),
        "lessons": (sha12(lessons_rev) if lessons_rev else ""),
        "samples_library": sample_rev,
        "response_plan": (str(plan_ref.revision)
                          if plan_ref is not None and plan_ref.revision
                          else (sha12(plan_ref.text)
                                if plan_ref is not None and plan_ref.text
                                else "")),
        # ADD-EXP: ревизия слоя «Выражение» (рендер) и набора примеров —
        # «present с ревизией» без expression_absent при активном режиме.
        "expression": (str(expr_trace.revision) if expr_trace is not None
                       else ""),
        "expression_examples": (
            str(expr_examples_trace.revision)
            if expr_examples_trace is not None else ""),
        "channel": f"{profile}/{plan.channel}/"
                   f"{'html' if plan.html_safe else 'text'}/{sha12(base_text)}",
        "composer": "w2",
    }


def _manifest_id(system: str, user_parts: Sequence[str],
                 versions: Mapping[str, str]) -> str:
    material = "\x1e".join((
        str(system or ""),
        "\x1f".join(str(p or "") for p in (user_parts or ())),
        json.dumps(dict(versions or {}), sort_keys=True, ensure_ascii=False),
    ))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def _remember(manifest: PromptManifest) -> None:
    key = (int(manifest.chat_id or 0), str(manifest.run_id or "-"),
           str(manifest.writer or ""))
    with _manifest_lock:
        _manifests[key] = manifest
        while len(_manifests) > MANIFEST_CACHE_MAX:
            _manifests.popitem(last=False)
        last_key = (int(manifest.chat_id or 0), str(manifest.writer or ""))
        layers = {t.layer: (t.revision, t.chars, t.rendered, t.skip_reason)
                  for t in manifest.layers}
        previous = _last_layers.get(last_key)
        if previous is not None:
            prev_id, prev_layers, prev_tokens = previous
            if prev_id != manifest.manifest_id:
                changed = [layer for layer in sorted(set(prev_layers)
                                                      | set(layers))
                           if prev_layers.get(layer) != layers.get(layer)]
                _diffs[manifest.manifest_id] = {
                    "previous_manifest_id": prev_id,
                    "changed_layers": changed,
                    "tokens_delta": (int(manifest.tokens_total or 0)
                                     - int(prev_tokens or 0)),
                }
                while len(_diffs) > MANIFEST_CACHE_MAX:
                    _diffs.popitem(last=False)
        _last_layers[last_key] = (manifest.manifest_id, layers,
                                  int(manifest.tokens_total or 0))
        while len(_last_layers) > MANIFEST_CACHE_MAX:
            _last_layers.popitem(last=False)


def _base_block_id(base_key: str) -> str:
    """Реестровый ``block_id`` базового ключа — провенанс fail-open-фолбэка.

    Нужен, чтобы слой ``channel_canon`` в `_fallback_manifest` нёс block_id
    реального блока и `prompt_text.guard_manifest` мог отказать (M1-C R4-F02).
    Пусто — ключ вне реестра (код-канон/машинный профиль): гейтить нечего."""
    if not base_key:
        return ""
    try:
        from services import prompt_registry as _pr
        spec = _pr.by_pg_key(str(base_key))
        return str(getattr(spec, "block_id", "") or "")
    except Exception:      # pragma: no cover — диагностика не ломает сборку
        return ""


def _fallback_manifest(plan: PromptPlan) -> PromptManifest:
    """Последний рубеж: композер никогда не бросает."""
    base = str(plan.base_prompt or "")
    system = base
    trace = _trace(LAYER_CHANNEL_CONTRACT,
                   block_id=(str(getattr(plan, "base_block_id", "") or "")
                             or "channel_canon"),
                   text=base, owner="channel",
                   source=str(plan.base_source or "default"),
                   revision=sha12(base), rendered=bool(base.strip()),
                   skip_reason="compose_error")
    traces = [trace]
    versions = {"composer": "w2", "channel": sha12(base)}
    try:
        gates = plan.gates if isinstance(plan.gates, GateState) \
            else gates_from_config()
        core = plan.core
        if (plan.profile in _CORE_PROFILES
                and core_is_temporary(core)
                and not (plan.pre_rendered_layers or {}).get(LAYER_CORE)):
            core_text = simplify_core_for_prompt(str(core.text or ""))
            if core_text.strip():
                system = _joined([base, core_text])
                versions["core"] = str(core.revision or sha12(core_text))
                traces.append(_trace(
                    LAYER_CORE, block_id="core", text=core_text,
                    owner="core", source=core.source,
                    revision=str(core.revision or sha12(core_text)),
                    rendered=True, detail=core_detail_label(core)))
    except Exception:      # pragma: no cover — fallback remains fail-open
        pass
    fallback_flags: dict[str, bool] = {}
    if plan.core is not None:
        fallback_flags["personality_degraded"] = bool(
            getattr(plan.core, "degraded", False))
        if str(getattr(plan.core, "resolution_state", "") or ""):
            versions = dict(versions)
            versions["personality_resolution"] = str(
                getattr(plan.core, "resolution_state", "") or "")
    return PromptManifest(
        system=system,
        user_parts=tuple(str(p) for p in (plan.user_parts or ())),
        layers=tuple(traces),
        versions=versions,
        flags=fallback_flags,
        conflicts=(),
        manifest_id=_manifest_id(system, plan.user_parts or (), versions),
        profile=str(plan.profile or ""),
        writer=str(plan.writer or ""),
        chat_id=int(plan.chat_id or 0),
        run_id=(str(plan.run_id) if plan.run_id else None),
        tokens_total=estimate_tokens(system),
        context_representation=str(plan.context_representation or ""),
        speech_projection=dict(plan.speech_projection or {}),
        self_correction=dict(plan.self_correction or {}),
    )


def compose_prompt(plan: PromptPlan) -> PromptManifest:
    """Собрать system/user + трассу слоёв. Сбой сборки не бросает (§2).

    Стража текста (`prompt_text.guard_manifest`) стоит ПОСЛЕ fail-open-ветки:
    отказ ACL — не «сбой сборки», его нельзя проглотить фолбэком, иначе
    манифест вернёт текст из другого слоя. Отказ ACL поэтому **перебрасывается**
    до общего `except Exception` (R4-F02)."""
    from services import prompt_text

    try:
        manifest = _compose(plan)
    except prompt_text.PromptTextDenied:
        raise
    except Exception:
        logger.warning("[composer] compose failed — fail-open (channel only)",
                       exc_info=True)
        try:
            manifest = _fallback_manifest(plan)
            emit_layer_events(manifest)
        except Exception:      # pragma: no cover — защитная ветка
            manifest = PromptManifest(system=str(plan.base_prompt or ""))
    prompt_text.guard_manifest(manifest)
    return manifest


def compose_machine_system(*args, **kwargs):
    """Профиль ``machine_json``: только канал-контракт (§2.2).

    Рантайм-сборка для машинных стадий (L1/Stage-1/factcheck/...): объявляет
    ``system`` scope — текст нужен LLM, не отображению."""
    from services import prompt_text

    with prompt_text.system_scope("runtime_compose_machine_system"):
        return _compose_machine_system_impl(*args, **kwargs)


def _compose_machine_system_impl(base_prompt: str, *, writer: str,
                                 chat_id: int = 0, run_id: str | None = None,
                                 base_source: str = "default") -> PromptManifest:
    """Профиль ``machine_json``: только канал-контракт (§2.2).

    Тот же владелец сборки для машинных стадий (L1/Stage-1/factcheck/...):
    Core и юмор физически не подключаются, байты базы не меняются.
    """
    return compose_prompt(PromptPlan(
        profile=PROFILE_MACHINE_JSON, writer=str(writer or ""),
        chat_id=int(chat_id or 0), run_id=run_id,
        base_prompt=str(base_prompt or ""), base_source=base_source))


# ═════════════════════════════════════════════════════════════════════════════
# INS-TRACE / INS-EXACT: журнал РЕАЛЬНЫХ provider-вызовов
# ═════════════════════════════════════════════════════════════════════════════


def sha256_text(text: Any) -> str:
    """sha256 произвольного текста (payload/сообщения)."""
    value = "" if text is None else str(text)
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def payload_checksum(payload: Any) -> str:
    """sha256 канонического JSON фактически отправленного payload.

    Канонизация (``sort_keys`` + компактные сепараторы) не зависит от порядка
    ключей в памяти, но полностью определяется значениями: два разных тела
    запроса не дадут одинаковый хеш.
    """
    try:
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), default=str)
    except Exception:       # pragma: no cover — защитная ветка
        body = str(payload)
    return sha256_text(body)


def messages_checksum(messages: Sequence[Mapping[str, Any]]) -> str:
    """sha256 канонического списка сообщений (role+content, порядок важен)."""
    norm = [{"role": str(m.get("role") or ""),
             "content": str(m.get("content") or "")}
            for m in (messages or ()) if isinstance(m, Mapping)]
    return payload_checksum(norm)


def _redact_chat_id(chat_id: Any) -> dict:
    """chat_id с privacy-redaction (INS-TRACE): raw не отдаётся наружу."""
    try:
        value = int(chat_id or 0)
    except (TypeError, ValueError):
        value = 0
    text = str(value)
    if len(text) <= 4:
        masked = text
    elif len(text) <= 7:
        masked = text[:2] + "*" * (len(text) - 3) + text[-1]
    else:
        masked = text[:2] + "*" * (len(text) - 4) + text[-2:]
    return {"chat_id_redacted": masked,
            "chat_sha12": sha256_text(text)[:12]}


def record_provider_call(*, payload: Any, messages: Sequence[Mapping[str, Any]],
                         model: str = "", provider: str = "",
                         module: str = "", step: str = "",
                         correlation_id: str = "", chat_id: Any = None,
                         channel: str = "primary", status: str = "ok",
                         error: str = "", task_id: str = "") -> dict:
    """Зафиксировать РЕАЛЬНЫЙ вызов провайдера (INS-TRACE/INS-EXACT).

    ``payload`` — ровно то тело, что ушло в HTTP (после adapt/fallback);
    ``messages`` — те же сообщения (system+user, порядок как в запросе).
    Текст обязан приходить уже санитизированным вызывающим (``llm_client``
    маскирует секреты каноническим маскером) — журнал R17-safe. Хеши
    считаются по фактическим байтам содержимого и остаются доказательством,
    даже если длинный текст усечён для памяти.

    Никогда не бросает: диагностика не должна ломать вызов модели.
    """
    try:
        checksum = payload_checksum(payload)
        parts: list[dict] = []
        for msg in (messages or ()):
            if not isinstance(msg, Mapping):
                continue
            content = str(msg.get("content") or "")
            truncated = len(content) > _PROVIDER_TEXT_MAX
            parts.append({
                "role": str(msg.get("role") or ""),
                "chars": len(content),
                "sha256": sha256_text(content),
                "truncated": bool(truncated),
                "text": (content[:_PROVIDER_TEXT_MAX] + "…"
                         if truncated else content),
            })
        system_text = next((p["text"] for p in parts
                            if p["role"] == "system"), "")
        entry = {
            "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "correlation_id": str(correlation_id or ""),
            "manifest_checksum": checksum,
            "checksum_algo": "sha256",
            "messages_checksum": messages_checksum(messages),
            "model": str(model or ""),
            "provider": str(provider or ""),
            "module": str(module or ""),
            "step": str(step or ""),
            "task_id": str(task_id or ""),
            "channel": str(channel or "primary"),
            "status": str(status or "ok"),
            "error": str(error or ""),
            "message_count": len(parts),
            "roles": [p["role"] for p in parts],
            "chars_total": sum(p["chars"] for p in parts),
            "messages": parts,
            "system": system_text,
            "system_chars": len(system_text),
            "system_sha256": sha256_text(system_text),
        }
        entry.update(_redact_chat_id(chat_id))
        with _provider_lock:
            key = "%s:%d" % (checksum[:16], next(_provider_seq))
            _provider_calls[key] = entry
            while len(_provider_calls) > PROVIDER_CALL_MAX:
                _provider_calls.popitem(last=False)
        return dict(entry)
    except Exception:       # pragma: no cover — защитная ветка
        logger.warning("[composer] provider trace failed — fail-open",
                       exc_info=True)
        return {}


def provider_calls(*, chat_id: Any = None, limit: int = 10,
                   module: str = "", status: str = "") -> list[dict]:
    """Последние реальные вызовы (новые → старые), фильтр по чату/этапу."""
    try:
        key_chat = int(chat_id or 0) if chat_id is not None else None
    except (TypeError, ValueError):
        key_chat = None
    out: list[dict] = []
    with _provider_lock:
        items = list(reversed(_provider_calls.values()))
    for entry in items:
        if module and str(entry.get("module") or "") != module:
            continue
        if status and str(entry.get("status") or "") != status:
            continue
        if key_chat is not None:
            raw = entry.get("chat_id_redacted") or ""
            # Точная привязка к чату — по хешу, а не по маске.
            if entry.get("chat_sha12") != sha256_text(key_chat)[:12]:
                continue
        out.append(dict(entry))
        if len(out) >= max(1, int(limit or 1)):
            break
    return out


def last_provider_call(*, chat_id: Any = None, module: str = "") -> dict | None:
    """Самый свежий реальный вызов (для «last actual request» в Inspector)."""
    calls = provider_calls(chat_id=chat_id, module=module, limit=1)
    return calls[0] if calls else None


def reset_provider_calls() -> None:
    """Очистить журнал вызовов (тесты/диагностика)."""
    with _provider_lock:
        _provider_calls.clear()


def render_layer_texts(manifest: PromptManifest) -> dict:
    """Текст каждого включённого блока манифеста (owner-debug, INS-HIERARCHY).

    Отдельный API, а не поле ``render_effective_layers``: провенанс-события и
    телеметрия остаются без сырого текста. Вызывать только из owner-gated
    поверхностей (Inspector).

    Защита в глубину: та же проверка провенанса, что у ``compose_prompt`` —
    манифест мог быть собран до появления чатового scope.
    """
    from services import prompt_text

    prompt_text.guard_manifest(manifest)
    rows = []
    for trace in manifest.layers:
        rows.append({
            "layer": trace.layer,
            "label": layer_label(trace.layer),
            "block_id": trace.block_id,
            "owner": trace.owner,
            "source": trace.source,
            "revision": trace.revision,
            "chars": trace.chars,
            "rendered": trace.rendered,
            "skip_reason": trace.skip_reason,
            "skip_reason_human": skip_reason_label(trace.skip_reason),
            "detail": trace.detail,
            "text": trace.text if trace.rendered else "",
        })
    return {"manifest_id": manifest.manifest_id, "layers": rows}


#: INS-TRACE: какие реальные каналы попадают в bounded-журнал, а какие — нет
#: (с причиной). Отсутствие канала не выдаётся за «покрыто всё».
PROVIDER_TRACE_COVERAGE: tuple[Mapping[str, Any], ...] = (
    {"channel": "generate", "covered": True,
     "reason": "LLMClient.generate: чат-ответы, L1/L2, Stage-1/2, tool-phase"},
    {"channel": "generate_chat", "covered": True,
     "reason": "LLMClient.generate_chat: реальные tool-calling вызовы"},
    {"channel": "generate_background", "covered": True,
     "reason": "LLMClient.generate_background: фоновые батчи"},
    {"channel": "generate_worker", "covered": True,
     "reason": "LLMClient.generate_worker: выделенные роли воркеров"},
    {"channel": "stream_chat_completion", "covered": True,
     "reason": ("SSE-стрим фиксируется при успешном завершении; ошибки "
                "стрима классифицируются существующими LLM*-исключениями")},
    {"channel": "embed", "covered": False,
     "reason": ("эмбеддинги не формируют «итоговый промпт» (контракт "
                "input/vectors, без messages) — в журнал вызовов модели "
                "не входят")},
)


def trace_coverage() -> list[dict]:
    """Что реально трассируется (INS-TRACE), без молчаливых пропусков."""
    return [dict(row) for row in PROVIDER_TRACE_COVERAGE]


# ═════════════════════════════════════════════════════════════════════════════
# «Покажи effective layers» + R17-safe события
# ═════════════════════════════════════════════════════════════════════════════

def render_effective_layers(manifest: PromptManifest) -> dict:
    """Публичный API эффективных слоёв (§2 правило 3).

    Отдаёт порядок слоёв, источник/ревизию/причину/конфликт, Σ токенов и
    разницу с прошлым манифестом того же (chat, writer). Сырого текста тут
    нет — только провенанс и размеры.
    """
    layers = []
    for trace in manifest.layers:
        layers.append({
            "layer": trace.layer,
            "block_id": trace.block_id,
            "owner": trace.owner,
            "source": trace.source,
            "revision": trace.revision,
            "chars": trace.chars,
            "tokens": trace.tokens,
            "rendered": trace.rendered,
            "skip_reason": trace.skip_reason,
            "conflict": trace.conflict,
            "detail": trace.detail,
        })
    order = [t.layer for t in manifest.layers]
    unique_order = list(dict.fromkeys(order))
    canonical_subset = [lay for lay in LAYER_ORDER if lay in set(order)]
    grouped = all(
        order.index(lay) + order.count(lay) ==
        len(order) - order[::-1].index(lay) for lay in unique_order)
    conflict_ids = list(dict.fromkeys(
        [t.conflict for t in manifest.layers if t.conflict]
        + [c.conflict_id for c in manifest.conflicts]))
    out = {
        "manifest_id": manifest.manifest_id,
        "profile": manifest.profile,
        "writer": manifest.writer,
        "layer_order": order,
        "layers_in_priority_order": unique_order,
        "canonical_order": list(LAYER_ORDER),
        "order_matches_canonical": bool(unique_order == canonical_subset
                                        and grouped),
        "layers": layers,
        "tokens_total": int(manifest.tokens_total or 0),
        "core_lineage": dict(manifest.core_lineage or {}),
        "context_representation": str(manifest.context_representation or ""),
        "speech_manifest": {
            "representation": (manifest.speech_projection or {}).get(
                "representation", ""),
            "counts": dict((manifest.speech_projection or {}).get("counts")
                           or {}),
            "suppressed_field_types": list(
                (manifest.speech_projection or {}).get(
                    "suppressed_field_types") or ()),
        } if manifest.speech_projection else {},
        "self_correction": dict(manifest.self_correction or {}),
        "versions": dict(manifest.versions or {}),
        "flags": dict(manifest.flags or {}),
        "conflicts": [dataclasses.asdict(c) for c in manifest.conflicts],
        "conflict_ids": conflict_ids,
        "rendered_layers": [t.layer for t in manifest.layers if t.rendered],
        "skipped_layers": [t.layer for t in manifest.layers
                           if not t.rendered],
        "diff_vs_previous": _diff_vs_previous(manifest),
    }
    return out


def _diff_vs_previous(manifest: PromptManifest) -> dict | None:
    """Разница с предыдущим манифестом того же (chat, writer), по manifest_id."""
    with _manifest_lock:
        diff = _diffs.get(manifest.manifest_id)
    return dict(diff) if diff else None


def manifest_for_events(manifest: PromptManifest) -> dict:
    """R17-safe представление манифеста (только трасса/версии, §2 правило 4).

    EVOL v5 §4.5: + фактическое представление контекста и СВОДКА проекции
    (представление, счётчики, типы вытесненных полей) — без пар «метка →
    ID» и без текстов: пары живут в защищённой трассе `speech_projection`
    (§9.4), событие манифеста описывает только состав.
    """
    speech = dict(manifest.speech_projection or {})
    speech_summary = {}
    if speech:
        speech_summary = {
            "representation": speech.get("representation", ""),
            "counts": dict(speech.get("counts") or {}),
            "suppressed_field_types": list(
                speech.get("suppressed_field_types") or ()),
        }
    return {
        "manifest_id": manifest.manifest_id,
        "profile": manifest.profile,
        "writer": manifest.writer,
        "chat_id": int(manifest.chat_id or 0),
        "run_id": manifest.run_id,
        "tokens_total": int(manifest.tokens_total or 0),
        "core_lineage": dict(manifest.core_lineage or {}),
        "context_representation": str(manifest.context_representation or ""),
        "speech_manifest": speech_summary,
        "self_correction": dict(manifest.self_correction or {}),
        "versions": dict(manifest.versions or {}),
        "flags": dict(manifest.flags or {}),
        "layers": [{
            "layer": t.layer,
            "block_id": t.block_id,
            "owner": t.owner,
            "source": t.source,
            "revision": t.revision,
            "chars": t.chars,
            "tokens": t.tokens,
            "rendered": t.rendered,
            "skip_reason": t.skip_reason,
            "conflict": t.conflict,
            "detail": t.detail,
        } for t in manifest.layers],
        "conflict_ids": [c.conflict_id for c in manifest.conflicts],
    }


def emit_layer_events(manifest: PromptManifest, *,
                      chat_id: int | None = None) -> list[dict]:
    """Notable-события деградации: причина видима, спама нет (SOUL-15.7).

    Одно событие на (chat, layer, reason) за процесс (bounded LRU);
    никакого текста промпта в полях — R17-safe.
    """
    emitted: list[dict] = []
    target_chat = int(manifest.chat_id or 0) if chat_id is None \
        else int(chat_id or 0)
    for trace in manifest.layers:
        reason = trace.skip_reason
        if not reason:
            continue
        status = f"{trace.layer}:{reason}"
        dedup_key = (target_chat, status)
        with _event_lock:
            if dedup_key in _emitted_reasons:
                continue
            _emitted_reasons[dedup_key] = None
            while len(_emitted_reasons) > _EVENT_DEDUP_MAX:
                _emitted_reasons.popitem(last=False)
        if reason in _ERROR_REASONS:
            outcome, level, code = "failed", "WARN", "source_missing"
        elif reason in _OFF_REASONS:
            outcome, level, code = "skipped", "INFO", "disabled"
        elif reason in ("profile:machine_stage", "profile:editorial_eligibility",
                        "profile:internal_silent"):
            outcome, level, code = "silent", "INFO", "disabled"
        else:
            outcome, level, code = "silent", "INFO", "source_missing"
        try:
            from services import mca_events
            event = mca_events.emit_mca_event(
                "prompt_layers", outcome=outcome, level=level,
                component="prompt_composer", stage="compose", status=status,
                chat_id=target_chat, reason_code=code)
        except Exception:      # pragma: no cover — fail-open
            event = None
        if event is not None:
            emitted.append(event)
        # ADD-EXP §6: класс `composer_excluded` — режим «Выражения» разрешён,
        # но слой не рендерен/вытеснен. Отдельная точка диагностики (свой
        # дедуп в `mca_expression`), событие prompt_layers не заменяет.
        if trace.layer == LAYER_EXPRESSION and reason in (
                "expression_absent", "expression_disabled"):
            try:
                from services import mca_expression as _expr
                _expr.emit_expression_diag(
                    "composer_excluded", chat_id=target_chat,
                    stage="compose", detail=reason)
            except Exception:      # pragma: no cover — fail-open
                pass
    return emitted


def emit_layer_events_once(manifest: PromptManifest) -> list:
    """Хелпер для вызывающих: эмиссия без исключений и без дублей."""
    try:
        return emit_layer_events(manifest)
    except Exception:          # pragma: no cover — fail-open
        return []
