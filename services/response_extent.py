"""MCA-23 (Wave 3, §2/§4/§10-§12 current_task) — ResponsePlan: оси полноты.

Детерминированная (0 LLM-вызовов) классификация запроса по осям канона
MCA-23 §4: ``task_kind`` / ``extent`` / ``structure`` / ``delivery`` /
``tool_policy``. Строится ДО LLM-стадии в direct_chat (fast path §8 не
меняется: для очевидного chat/micro план не создаёт второго вызова).

Разделение осей (§4): ``complexity`` и ``extent`` не смешиваются - класс-
вопрос может требовать двух предложений, простой фанфик - длинного ответа.

Semantic-классификация задачи (task_kind/extent/structure) - работа L1
Planner (services/direct_l1). Явная форма длины/формата от пользователя
понимается той же моделью и приезжает в структурном поле ``extent`` плана;
словарных детекторов формы в коде нет.

REQ-DELTA-02-NO-WORD-HARDCODE: 0-LLM классификатор ``classify_request`` -
только semantic-neutral fallback (legacy ``DIRECT_L1_ENABLED=false`` и
L1-outage ``direct_l1.fallback_plan``). Ветвлений по словам запроса
(«проанализируй», «почему», «скачай», …) в нём нет; остаются только
структурные сигналы самого сообщения: пустой текст и короткий вопрос
(<=3 слов, заканчивается на «?» -> micro fast path §8). Триггеров формы,
формата и «мульти-чтения» по фразам здесь нет: их решение - структурные
поля плана L1.

Здесь же - канон Direct extent-блоков для Вербализатора (§11: unconditional
«Коротко: одно-два предложения» заменён extent-блоком) и детерминированный
prompt-conflict scrub (§11/§32: старый cap-текст из PG-кастома вычищается из
финальной сборки промпта при longform-плане, БД не правится).

Языковая дисциплина: новые строки промптов без ёлочек и длинных тире
(прецедент R5/R9/R2020), без ``{}``-плейсхолдеров. R17: классификатор не
логирует текст запроса, только оси плана.
"""
from __future__ import annotations

import dataclasses
import logging
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# ── Оси канона §4 ────────────────────────────────────────────────────────────

# SOUL-1 (W3, SOUL-05): ``one_word`` — ДЕЙСТВУЮЩИЙ extent, не алиас ``micro``.
# Раньше L1 ``one_word`` схлопывался в ``micro`` (`direct_l1.to_response_plan`)
# и строгий контракт «ровно одно лексическое слово» терялся. Теперь это два
# разных extent со своими блоками/валидаторами: ``one_word`` = ровно одно
# слово; ``micro`` = очень кратко (обычно 2-8 слов, не жёстко одно).
EXTENTS = ("one_word", "micro", "compact", "normal", "detailed", "longform",
           "exhaustive")

# Семейство «полных» extent'ов: для них снимается cap-семантика (§10/§11),
# поднимается max_output_tokens и работает prompt-conflict scrub.
LONGFORM_FAMILY = frozenset({"detailed", "longform", "exhaustive"})

#: Мягкий целевой диапазон ``micro`` (SOUL-05: «очень кратко, обычно 2-8 слов
#: и не более одной короткой фразы, но не жёстко одно слово»). Верхняя граница
#: отчёта (не обрезки!): дальше — наблюдаемый ``conflict``, а не молчание.
MICRO_WORD_RANGE = (2, 8)
MICRO_REPORT_MAX_WORDS = 16
#: ``one_word``: ровно одно лексическое слово (SOUL-05.2/SOUL-16.3.2).
ONE_WORD_MAX = 1

TASK_KINDS = ("social_chat", "direct_answer", "explanation", "creative_writing",
              "research", "comparison", "summarization", "historical_recall",
              "media_download", "media_generation", "transcription")

STRUCTURES = ("chat", "answer", "explanation", "story", "summary",
              "comparison", "report", "steps")

TOOL_POLICIES = ("none", "auto", "required", "constrained")

DELIVERY_HINTS = ("plain", "rich", "media", "none", "")

# Rich-доставка (§Delivery Router): минимум контента, чтобы «статья» из трёх
# слов не уходила rich-каналом. Число код-константа (не PG).
RICH_MIN_ANSWER_CHARS = 400

# Env-дефолт max_output_tokens для longform-планов (§Model slots).
DEFAULT_LONGFORM_MAX_OUTPUT_TOKENS = 4096

# ── MCA-23 (W3): ResponsePlan ────────────────────────────────────────────────


@dataclass(frozen=True)
class ResponsePlan:
    """Внутренний план ответа (MCA-23 §3, минимальная семантика).

    Internal metadata - пользователь её не видит, в wire-JSON Stage-1/Stage-2
    не сериализуется (граница A7 сохранена). ``source`` - R17-safe код
    происхождения: ``explicit`` (явная инструкция длины) | ``task-kind`` |
    ``mode_alias`` | ``default``.
    """

    task_kind: str = "social_chat"
    extent: str = "compact"
    structure: str = "chat"
    delivery_hint: str = "plain"
    tool_policy: str = "auto"
    source: str = "default"
    #: SOUL-1 (W3, SOUL-05.1): ровно один необязательный совет по приёму
    #: юмора (закрытый набор ``direct_l1.COMIC_STRATEGIES``), по умолчанию
    #: ``none``. Это не приказ быть смешным и не расширение объёма
    #: (``resolve_extent_priority`` его не учитывает).
    comic_strategy: str = "none"

    def is_longform(self) -> bool:
        """Семейство «полных» extent'ов (см. :data:`LONGFORM_FAMILY`)."""
        return self.extent in LONGFORM_FAMILY


def normalize_extent(value) -> str:
    """Валидный extent или ``""`` (fail-open, никогда не бросает)."""
    candidate = str(value or "").strip().lower()
    return candidate if candidate in EXTENTS else ""


def normalize_task_kind(value) -> str:
    candidate = str(value or "").strip().lower()
    return candidate if candidate in TASK_KINDS else ""


def normalize_structure(value) -> str:
    candidate = str(value or "").strip().lower()
    return candidate if candidate in STRUCTURES else ""


def normalize_tool_policy(value) -> str:
    candidate = str(value or "").strip().lower()
    return candidate if candidate in TOOL_POLICIES else ""


def normalize_delivery_hint(value) -> str:
    candidate = str(value or "").strip().lower()
    return candidate if candidate in DELIVERY_HINTS else ""


def response_plan_enabled() -> bool:
    """Kill-switch ``DIRECT_RESPONSE_PLAN_ENABLED`` (env, default ON).

    OFF -> план не строится, extent-блок/scrub/max_tokens не применяются
    (точный legacy-путь). Резолв per-call, никогда не бросает (R3)."""
    try:
        from config.settings import settings
        return bool(getattr(settings, "DIRECT_RESPONSE_PLAN_ENABLED", True))
    except Exception:      # pragma: no cover - защитная ветка
        return True


def rich_delivery_enabled() -> bool:
    """Kill-switch ``DIRECT_RICH_DELIVERY_ENABLED`` (env, default ON)."""
    try:
        from config.settings import settings
        return bool(getattr(settings, "DIRECT_RICH_DELIVERY_ENABLED", True))
    except Exception:      # pragma: no cover - защитная ветка
        return True


def longform_max_output_tokens() -> int | None:
    """``max_tokens`` для longform-планов; ``<=0``/ошибка -> None (off).

    Консервативный код-дефолт 4096 (env ``DIRECT_LONGFORM_MAX_OUTPUT_TOKENS``);
    model-aware clamp - фаза 2 (реестр max_output асинхронный, per-turn
    сетевой вызов недопустим). Передаётся ТОЛЬКО для явно полных задач.

    SXR-C3-02: искусственный ceiling ``16384`` больше не урезает ЯВНУЮ
    операторскую политику (env больше 16384 возвращается как задан). Реальный
    ``max_output`` модели и остаток окна считает
    :func:`writer_max_output_tokens`; здесь подмены факта провайдера нет.
    """
    try:
        from config.settings import settings
        value = int(getattr(settings, "DIRECT_LONGFORM_MAX_OUTPUT_TOKENS",
                            DEFAULT_LONGFORM_MAX_OUTPUT_TOKENS))
    except (TypeError, ValueError):
        value = DEFAULT_LONGFORM_MAX_OUTPUT_TOKENS
    except Exception:      # pragma: no cover - защитная ветка
        return None
    if value <= 0:
        return None
    return value


# ── UR-19/UR-19.1/UR-19.2 (UNIFIED-REPLY §7): динамический output Writer'а ───

async def writer_max_output_tokens(*, model: str, base_url: str,
                                   input_tokens: int) -> int | None:
    """Физически допустимый output Writer'а для КОНКРЕТНОГО вызова.

    UR-19/UR-19.1/UR-19.2: ``max_tokens`` (если платформа требует ключ)
    вычисляется из РЕАЛЬНОГО ``max_output`` модели и реального остатка окна
    под фактический размер входа; универсальные константы (инициативный
    ``700``, longform-дефолт ``4096``, ceiling ``16384``) семантическими
    границами больше не являются — провайдерский ``max_output`` сохраняется
    как жёсткая граница, а ставится наибольшее физически валидное значение
    (то есть «с запасом» относительно ожидаемой полноты: короткий extent не
    создаёт технический обрубок, модель завершает мысль сама, границу
    незавершённого вывода держит continuation-контур UR-19.3/19.4).

    Ожидаемая полнота (``response_plan.extent``) управляет промптом
    (extent-блок плана) и резервом вывода в аллокаторе стадий
    (``auto_budget``), но НЕ ужимает этот предел.

    Ресурс модели неизвестен (резолвер вернул fallback без ``max_output``)
    → ``None``: ключ ``max_tokens`` не отправляется, дефолт провайдера
    действует; константа «для всех» вместо факта не подставляется.
    Никогда не бросает.
    """
    try:
        from services import model_capacity as _mcap
        capacity = await _mcap.resolve_capacity(base_url=str(base_url or ""),
                                                model=str(model or ""))
    except Exception:      # pragma: no cover - защитная ветка
        return None
    max_out = getattr(capacity, "max_output_tokens", None)
    try:
        max_out = int(max_out) if max_out is not None else None
    except (TypeError, ValueError):
        max_out = None
    if max_out is not None and max_out <= 0:
        max_out = None
    if max_out is None:
        # Факт провайдера неизвестен: ключ не ставим (паритет «None → ключа
        # нет»), фиктивное число не подставляем.
        return None
    try:
        window = int(getattr(capacity, "effective_context_window", 0) or 0)
    except (TypeError, ValueError):
        window = 0
    try:
        used = max(0, int(input_tokens or 0))
    except (TypeError, ValueError):
        used = 0
    allowed = max_out
    if window > 0:
        fits = window - used
        if fits <= 0:
            # Вход не помещается в окно: это не лечится уменьшением лимита
            # вывода — честный None (лимитирование не маскирует переполнение).
            return None
        allowed = min(max_out, fits)
    # Исторический «floor 1024» (F3 review) был no-op: выражение
    # ``max(1024, allowed) if allowed >= 1024 else allowed`` всегда
    # возвращало ``allowed``. Ниже — честный кламп без мёртвой ветки.
    return allowed


# ── §5: backward-compat алиасы casual/serious/deep_research ─────────────────

MODE_ALIAS_PLANS: dict[str, ResponsePlan] = {
    "casual": ResponsePlan(task_kind="social_chat", extent="compact",
                           structure="chat", delivery_hint="plain",
                           tool_policy="auto", source="mode_alias"),
    "serious": ResponsePlan(task_kind="explanation", extent="normal",
                            structure="answer", delivery_hint="plain",
                            tool_policy="auto", source="mode_alias"),
    # DIRECT-CHAT-SEMANTIC-P0-01 §5/§2: the legacy ``deep_research`` alias
    # used to bundle four independent properties (task kind, depth, report
    # form and rich transport) into one preset, which made an explicit
    # research depth silently force a report and a rich delivery. The alias
    # keeps only its semantic meaning (research task); depth, result form and
    # transport stay independent model decisions and are not inferred here.
    "deep_research": ResponsePlan(task_kind="research", extent="normal",
                                  structure="answer", delivery_hint="plain",
                                  tool_policy="auto", source="mode_alias"),
}


def plan_from_response_mode(mode: str) -> ResponsePlan | None:
    """§5 mapping: старый режим -> оси плана (compat, не источник routing)."""
    candidate = str(mode or "").strip().lower()
    return MODE_ALIAS_PLANS.get(candidate)


# ── §12: детерминированные структурные сигналы (0 LLM) ──────────────────────
# REQ-DELTA-02-NO-WORD-HARDCODE: словесные триггеры категорий задачи
# (_EXPLAIN/_COMPARE/_RESEARCH/_CREATIVE/_MEDIA/_SUMMARY/... ) удалены из
# fallback-классификатора. Остались только peer-префикс (нормализация
# адресата, не роутинг) и структурный счёт слов. Решения формы/формата и
# «мульти-чтения» приходят структурными полями плана L1, а не словами.

_PEER_PREFIX_RE = re.compile(
    r"^(?:(?:бот(?:ина|яра|ик)?|@[\w_]+)[,:]?\s+)+", re.IGNORECASE)

_WORD_SPLIT_RE = re.compile(r"\s+")


def classify_request(query) -> ResponsePlan:
    """Semantic-neutral fallback-план по структурным сигналам (никогда не
    бросает).

    REQ-DELTA-02-NO-WORD-HARDCODE: ветвлений по словам запроса НЕТ -
    литеральные триггеры категорий задачи удалены из этого классификатора
    (примеры слов - в карте требований, не в коде; source-scan тест держит
    тело функции чистым). Остаются только структурные сигналы самого
    сообщения:

    * пустой/пробельный текст -> дефолт social_chat/compact/chat;
    * короткий вопрос (<=3 слов, заканчивается на «?») -> micro/
      direct_answer (§8 fast path: без плана такой вопрос остаётся micro).

    Semantic-классификацию задачи и явной формы делает L1 Planner
    (services/direct_l1): структурные поля ``extent``/``structure``/
    ``capabilities_needed``/``execution_mode``; словарных override поверх
    плана больше нет. Legacy (``DIRECT_L1_ENABLED=false``) и L1-outage
    получают нейтральный план: Writer/Вербализатор работают на
    канон-дефолтах. R17: текст запроса не логируется."""
    text = str(query or "").strip()
    if not text:
        return ResponsePlan(source="default")
    stripped = _PEER_PREFIX_RE.sub("", text).strip() or text
    if stripped.endswith("?") \
            and len(_WORD_SPLIT_RE.split(stripped)) <= 3:
        return ResponsePlan(task_kind="direct_answer", extent="micro",
                            structure="answer", delivery_hint="plain",
                            tool_policy="auto", source="default")
    return ResponsePlan(source="default")


# ── §11: extent-блоки Вербализатора / системного промпта ────────────────────

_EXTENT_BLOCKS: dict[str, str] = {
    # SOUL-1 (W3, SOUL-05.2/SOUL-16.3.2): строгий one_word — отдельный блок,
    # не подмена micro. Формулировка без ёлочек и длинных тире (R5/R9/R2020).
    "one_word": (
        "ОЖИДАЕМАЯ ПОЛНОТА: РОВНО ОДНО СЛОВО. Ответ - ровно одно лексическое "
        "слово: без второго слова, пояснения, вступления, emoji-хвоста и "
        "служебных меток. Одно слово может быть составным (через дефис) и с "
        "одним знаком в конце."),
    "micro": (
        "ОЖИДАЕМАЯ ПОЛНОТА: МИКРО. Ответ - одна короткая фраза или да/нет. "
        "Без разворотов и списков: ровно то, о чём спросили."),
    "compact": (
        "ОЖИДАЕМАЯ ПОЛНОТА: КОМПАКТНО. Несколько коротких живых предложений "
        "по делу. Без вступлений и итоговых обобщений."),
    "normal": (
        "ОЖИДАЕМАЯ ПОЛНОТА: ОБЫЧНАЯ. Раскрой суть в меру: несколько "
        "предложений, самая важная деталь не выбрасывается."),
    "detailed": (
        "ОЖИДАЕМАЯ ПОЛНОТА: ПОДРОБНО. Раскрой тему полностью: ключевые "
        "пункты, причины и нужные детали. Не сокращай ответ так, чтобы "
        "задача осталась неполной. Воду не лей, но и не обрубай."),
    "longform": (
        "ОЖИДАЕМАЯ ПОЛНОТА: РАЗВЁРНУТЫЙ ТЕКСТ. Задача требует законченного "
        "полного результата. Заверши её до конца: не обрывай после "
        "вступления и не подменяй результат пересказом. Длина определяется "
        "задачей, а не лимитом предложений."),
    "exhaustive": (
        "ОЖИДАЕМАЯ ПОЛНОТА: ИСЧЕРПЫВАЮЩЕ. Включи все найденные детали и "
        "оговорки. Заверши задачу полностью, ничего существенного не "
        "выбрасывай."),
}

_STRUCTURE_RU = {
    "chat": "болтовня",
    "answer": "прямой ответ",
    "explanation": "разбор",
    "story": "история",
    "summary": "выжимка",
    "comparison": "сравнение",
    "report": "отчёт",
    "steps": "шаги",
}


def render_extent_block(plan: ResponsePlan | None) -> str:
    """Блок «ОЖИДАЕМАЯ ПОЛНОТА» для промпта; неизвестный/None -> "".

    Extent-блок заменяет собой старый mode-блок длины (§11) и едет и в
    системный промпт Stage-1, и в собранный Вербализатор."""
    if plan is None:
        return ""
    extent = normalize_extent(plan.extent)
    if not extent:
        return ""
    block = _EXTENT_BLOCKS[extent]
    structure = normalize_structure(plan.structure)
    if structure and structure != "chat":
        block = (block + " Форма результата: "
                 + _STRUCTURE_RU[structure] + ".")
    return block


# ── §11/§32: prompt-conflict scrub (старый cap-текст из PG-кастома) ─────────

_CAP_PATTERNS: tuple[re.Pattern, ...] = (
    re.compile(r"Ты должен отвечать ОЧЕНЬ коротко\.?", re.IGNORECASE),
    re.compile(
        r"Твой ответ должен состоять СТРОГО ИЗ ОДНОГО ИЛИ ДВУХ "
        r"ПРЕДЛОЖЕНИЙ\.?", re.IGNORECASE),
    re.compile(
        r"Если напишешь больше двух предложений\s*[-—]\s*система упадет\.?",
        re.IGNORECASE),
    re.compile(r"Максимум пара язвительных фраз\.?", re.IGNORECASE),
    re.compile(r"Коротко\s*:\s*одно[-\s]два предложения\.?", re.IGNORECASE),
)
_ORPHAN_NUMBERING_RE = re.compile(r"^\s*\d+\.\s*$", re.MULTILINE)
_BLANK_RUN_RE = re.compile(r"\n{3,}")


def strip_cap_phrases(text: str) -> tuple[str, int]:
    """Вычистить канонические cap-фразы из собранного промпта.

    Возвращает ``(очищенный текст, число удалённых фраз)``. БД/PG не правит -
    только финальная сборка (§11). Никогда не бросает."""
    cleaned = str(text or "")
    removed = 0
    for pattern in _CAP_PATTERNS:
        cleaned, n = pattern.subn("", cleaned)
        removed += n
    if removed:
        cleaned = _ORPHAN_NUMBERING_RE.sub("", cleaned)
        cleaned = _BLANK_RUN_RE.sub("\n\n", cleaned)
    return cleaned, removed


#: C5 (20.10.2026): для структурированных планов (шаги/сравнение/сводка/
#: пояснение/отчёт) снимаем запрет перечней из ANTI_BOT п.4 — план требует
#: структуру, а общий канон её запрещал (взаимоисключающие инструкции).
_C5_LIST_BAN = "4. Списки с буллитами и нумерованные перечни в самом ответе."
_C5_LIST_ALLOWED = ('4. Перечисления оформляй простыми буллитами "- ": в '
                    "этом ответе они разрешены.")
_C5_STRUCTURES: tuple[str, ...] = ("report", "explanation", "comparison",
                                   "summary", "steps")


def scrub_for_plan(text: str, plan: ResponsePlan | None) -> tuple[str, int]:
    """Scrub longform-cap (MCA-23) + снятие запрета перечней для
    структурированных планов (C5); иначе текст без изменений."""
    text = str(text or "")
    if plan is None:
        return text, 0
    changed = 0
    if plan.is_longform():
        text, n = strip_cap_phrases(text)
        changed += n
    if normalize_structure(getattr(plan, "structure", "")) in _C5_STRUCTURES \
            and _C5_LIST_BAN in text:
        text = text.replace(_C5_LIST_BAN, _C5_LIST_ALLOWED)
        changed += 1
    return text, changed


def plan_snapshot(plan: ResponsePlan | None) -> dict:
    """R17-safe словарь осей плана (observability/логи, без текста запроса)."""
    if plan is None:
        return {}
    return dataclasses.asdict(plan)


# ── SOUL-1 (W3, SOUL-05/SOUL-16.3): extent check на финальном тексте ────────
# Порядок единого пост-прохода (design-composer-contract §6):
#   content/evidence invariants -> extent check -> style policy -> serialization
# Владелец extent-семантики — этот модуль; исполняет проход
# ``services/style_policy`` (один владелец нормализации).

#: Лексическое слово: буквы/цифры Unicode, составные через дефис/апостроф
#: (SOUL-05.5: русские, латиница, составные слова; ``кто-то``, ``don't``).
_LEXICAL_TOKEN_RE = re.compile(r"[^\W_]+(?:[-'\u2019][^\W_]+)*", re.UNICODE)
#: Служебные хвосты/метки, которые не являются словом ответа (SOUL-05.2:
#: «второе слово, пояснение, emoji-хвост и служебные метки — нет»).
_SERVICE_TAIL_RE = re.compile(
    r"(?:\s*[\[(](?:reply|re|id|msg|ответ|реплай)[^\])]*[\])])+\s*$",
    re.IGNORECASE)
_EMOJI_RUN_RE = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u2049\u203C]+")
_PUNCT_ONLY_RE = re.compile(r"^[^\w]+$", re.UNICODE)


@dataclass
class ExtentCheck:
    """Результат extent-проверки финального текста (объяснимый, без обрезки)."""

    extent: str = ""
    status: str = "not_applicable"
    text: str = ""
    words: tuple[str, ...] = ()
    reason: str = ""
    detail: dict = dataclasses.field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"extent": self.extent, "status": self.status,
                "words": len(self.words), "reason": self.reason,
                **dict(self.detail)}


def lexical_words(text, *, ignore_ranges=()) -> tuple[str, ...]:
    """Лексические слова текста (диапазоны ``ignore_ranges`` исключаются).

    ``ignore_ranges`` — защищённые сегменты (URL/код/verbatim): их байты не
    считаются словами ответа (SOUL-05.5: ограничения не ломают ссылки/код).
    Никогда не бросает."""
    try:
        source = str(text or "")
        if not source:
            return ()
        ranges = sorted((int(a), int(b)) for a, b in (ignore_ranges or ())
                        if int(b) > int(a))
        out: list[str] = []
        for match in _LEXICAL_TOKEN_RE.finditer(source):
            start, end = match.span()
            if any(start < b and end > a for a, b in ranges):
                continue
            token = match.group(0)
            if _PUNCT_ONLY_RE.match(token):
                continue
            out.append(token)
        return tuple(out)
    except Exception:      # pragma: no cover - счёт не роняет ответ
        return ()


def _one_word_tail_trim(text: str, word: str, ignore_ranges=()) -> tuple:
    """Убрать не-лексический хвост/голову вокруг единственного слова.

    ``Да 😀`` → ``Да``; ``[reply] Да`` → ``Да``; ``Да!!!`` остаётся (восклицания
    разрешены). Защищённые сегменты не трогаются: пересечение с
    ``ignore_ranges`` → текст как есть. Возвращает ``(текст, изменён)``."""
    try:
        source = str(text or "")
        needle = str(word or "")
        if not source or not needle:
            return source, False
        start = source.find(needle)
        if start < 0:
            return source, False
        end = start + len(needle)
        head, tail = source[:start], source[end:]
        ranges = sorted((int(a), int(b)) for a, b in (ignore_ranges or ())
                        if int(b) > int(a))
        for begin, finish in ranges:
            if (head and begin < end and finish > 0) or \
                    (tail and begin < len(source) and finish > end):
                return source, False
        allowed = set("!?…")
        head_clean = _EMOJI_RUN_RE.sub("", head).strip()
        tail_clean = _EMOJI_RUN_RE.sub("", tail).strip()
        if head_clean or (tail_clean and set(tail_clean) - allowed):
            return source, False        # в остатке есть содержательное — не режем
        trailing_match = re.match(r"[!?…]+", tail)
        trailing = trailing_match.group(0) if trailing_match else ""
        if not head.strip() and not _EMOJI_RUN_RE.search(tail):
            return source, False        # уже чисто: ничего не меняем
        trimmed = (needle + trailing).strip()
        return (trimmed or source), True
    except Exception:      # pragma: no cover - защитная ветка
        return str(text or ""), False


def resolve_extent_priority(*, explicit_form: str = "", l1_extent: str = "auto",
                            comic_strategy: str = "") -> tuple[str, str]:
    """Приоритет источника extent: ``explicit`` (явная просьба пользователя) >
    ``l1`` (семантический план) > ``auto``.

    ``comic_strategy`` — совет L2 (SOUL-05), а не расширение объёма: он НИКОГДА
    не перекрывает явное ограничение длины пользователя и не меняет extent.
    Возвращает ``(extent, source)``; никогда не бросает."""
    explicit = str(explicit_form or "").strip().lower()
    if explicit in EXTENTS:
        return explicit, "explicit"
    semantic = str(l1_extent or "").strip().lower()
    if semantic in EXTENTS:
        return semantic, "l1"
    return "", "auto"


def check_extent(text, plan, *, explicit_form: str = "", ignore_ranges=(),
                 context: str = "regular") -> ExtentCheck:
    """Extent check финального текста (SOUL-05.2/05.5, SOUL-16.3.2).

    ``one_word`` — ровно одно лексическое слово; нарушение → одна минимальная
    локальная правка (служебный/emoji-хвост), затем честный ``failed``/
    ``conflict``. ``micro`` — НЕ ограничение в одно слово: мягкий целевой
    диапазон 2-8 слов, дальний выход (``MICRO_REPORT_MAX_WORDS``) — наблюдаемый
    ``conflict`` без обрезки текста. Защищённые сегменты не портятся никогда.
    Никогда не бросает."""
    source = str(text or "")
    extent, _origin = resolve_extent_priority(
        explicit_form=explicit_form,
        l1_extent=(getattr(plan, "extent", "") if plan is not None else ""))
    if not extent:
        return ExtentCheck(text=source, status="not_applicable",
                           reason="extent_auto")
    words = lexical_words(source, ignore_ranges=ignore_ranges)
    if extent == "one_word":
        if not words:
            return ExtentCheck(extent=extent, status="failed", text=source,
                               words=words, reason="one_word_empty")
        if len(words) <= ONE_WORD_MAX:
            trimmed, removed = _one_word_tail_trim(source, words[0],
                                                   ignore_ranges)
            if removed:
                return ExtentCheck(
                    extent=extent, status="repaired", text=trimmed,
                    words=words, reason="one_word_extra_tail_removed",
                    detail={"removed_chars": len(source) - len(trimmed)})
            return ExtentCheck(extent=extent, status="pass", text=source,
                               words=words)
        trimmed = source
        trimmed = _SERVICE_TAIL_RE.sub("", trimmed)
        trimmed = _EMOJI_RUN_RE.sub(" ", trimmed)
        trimmed = trimmed.strip()
        words2 = lexical_words(trimmed, ignore_ranges=ignore_ranges)
        if len(words2) <= ONE_WORD_MAX and words2:
            return ExtentCheck(extent=extent, status="repaired", text=trimmed,
                               words=words2,
                               reason="one_word_service_tail_removed",
                               detail={"removed_words": len(words) - len(words2)})
        if ignore_ranges:
            # Сложный код/URL/дословная цитата: форму не навязываем (SOUL-05.5).
            return ExtentCheck(extent=extent, status="conflict", text=source,
                               words=words,
                               reason="one_word_vs_protected_content")
        return ExtentCheck(extent=extent, status="failed", text=source,
                           words=words, reason="one_word_multiple_words",
                           detail={"words": len(words)})
    if extent == "micro":
        count = len(words)
        if count <= MICRO_WORD_RANGE[1]:
            return ExtentCheck(extent=extent, status="pass", text=source,
                               words=words)
        if count <= MICRO_REPORT_MAX_WORDS:
            return ExtentCheck(extent=extent, status="pass", text=source,
                               words=words, reason="micro_soft_exceeded",
                               detail={"words": count})
        return ExtentCheck(extent=extent, status="conflict", text=source,
                           words=words, reason="micro_extent_exceeded",
                           detail={"words": count})
    return ExtentCheck(extent=extent, status="pass", text=source, words=words)


# ── MCA-23 фаза 2 (§20): clarification — один конкретный вопрос ─────────────

CLARIFY_MEDIA_TARGET = (
    "Скинь ссылку на видео — скачаю. Если видео уже есть в чате, "
    "просто ответь реплаем на него.")

_CLARIFY_KINDS = frozenset({"media_download", "transcription"})


def clarification_question(plan: ResponsePlan | None, *,
                           has_target: bool) -> str:
    """§20: media/transcription без разрешимой цели → ОДИН конкретный
    вопрос (что именно сделать, а не «уточните пожалуйста»). Цель
    разрешима из сообщения/реплая/нативного медиа → ``""`` — не спрашиваем.
    Никогда не бросает."""
    if plan is None or has_target:
        return ""
    if str(getattr(plan, "task_kind", "")) in _CLARIFY_KINDS:
        return CLARIFY_MEDIA_TARGET
    return ""


# ── MCA-23 фаза 2 (§18-I/§23): media-ветка Delivery Router ──────────────────

def is_media_delivery(plan: ResponsePlan | None) -> bool:
    """План требует media-канала (media_download/media_generation)."""
    return plan is not None and plan.delivery_hint == "media"


def rich_delivery_wanted(plan: ResponsePlan | None, answer, *,
                          lore_compiled: bool = False) -> bool:
    """Нужен ли rich-канал для этого результата.

    DIRECT-CHAT-SEMANTIC-P0-01 §5/§15: rich — способ ТРАНСПОРТА, а не форма
    результата. Канал выбирается по явному ``delivery_hint`` модели и
    реальному объёму ответа; он не требует отчёта/deep-research и не задаёт
    форму. Лор-история и выключенный kill-switch остаются прежними
    исключениями. Никогда не бросает.
    """
    try:
        if plan is None or getattr(plan, "delivery_hint", "") != "rich":
            return False
        if not rich_delivery_enabled() or lore_compiled:
            return False
        return len(str(answer or "")) >= RICH_MIN_ANSWER_CHARS
    except Exception:      # pragma: no cover - защитная ветка
        return False


def media_writer_needed(plan: ResponsePlan | None, raw) -> bool:
    """§18-I: нужен ли Writer после tool-цикла.

    media-план с УСПЕШНО доставленным медиа → False (тул уже доставил
    медиа; бесполезная Writer-регенерация не запускается, idempotent).
    Провал media-тула / не-media план / нет envelopes → True (честная
    деградация §19 и прежнее поведение). Никогда не бросает."""
    if not is_media_delivery(plan):
        return True
    try:
        from services.tool_loop import media_delivered
        return not media_delivered(raw)
    except Exception:      # pragma: no cover - защитная ветка
        return True
