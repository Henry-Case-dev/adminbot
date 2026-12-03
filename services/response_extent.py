"""MCA-23 (Wave 3, §2/§4/§10-§12 current_task) — ResponsePlan: оси полноты.

Детерминированная (0 LLM-вызовов) классификация запроса по осям канона
MCA-23 §4: ``task_kind`` / ``extent`` / ``structure`` / ``delivery`` /
``tool_policy``. Строится ДО LLM-стадии в direct_chat (fast path §8 не
меняется: для очевидного chat/micro план не создаёт второго вызова).

Разделение осей (§4): ``complexity`` и ``extent`` не смешиваются - класс-
вопрос может требовать двух предложений, простой фанфик - длинного ответа.

Semantic-классификация задачи (task_kind/extent/structure) - работа L1
Planner (services/direct_l1). Явная форма длины от пользователя (§2.5/§12)
применяется детерминированно ПОВЕРХ L1-плана (``explicit_form_override`` +
``L1Plan.apply_form_override``).

REQ-DELTA-02-NO-WORD-HARDCODE: 0-LLM классификатор ``classify_request`` -
только semantic-neutral fallback (legacy ``DIRECT_L1_ENABLED=false`` и
L1-outage ``direct_l1.fallback_plan``). Ветвлений по словам запроса
(«проанализируй», «почему», «скачай», …) в нём нет; остаются только
структурные сигналы самого сообщения: пустой текст и короткий вопрос
(<=3 слов, заканчивается на «?» -> micro fast path §8).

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

# ── MCA-23 фаза 2 (§17/§39): multi-tool план ───────────────────────────────
# Потолки developer-level (§39). Числа код-константы; исполнение —
# services/tool_loop (поверх существующего цикла, НЕ второй агент).
# SMART-EXECUTION-RELIABILITY-01 (owner 2026-11-14 §B1): прежние
# ``PLAN_MAX_STEPS = 6`` / ``PLAN_MAX_REPLANS = 2`` удалены — нормализованный
# план больше не обрезается по числу шагов, а re-plan не выполнялся вовсе
# (мёртвая конфигурация). Число шагов ограничивает сам план и явная
# операторская политика при effective ``flags.budgets_enabled=true``.
# SXR-C2-01/C3-02 (SMART-EXECUTION-RELIABILITY-01 C2/C3): заводского потолка
# ссылок нет. Явная политика оператора — env `DIRECT_TOOL_PLAN_MAX_FETCH_STEPS`;
# `0` = план строится по всем ссылкам запроса (семантический отбор запроса
# сохранён: нужны 2+ ссылки И маркер сравнения). Константа — справочное
# заводское значение политики, реальный резолв в ``_fetch_steps_policy``.
PLAN_MAX_FETCH_STEPS = 0

# §14: предпочтительные capability names → реальные tools. Шаги с именем,
# отсутствующим в runtime-наборе (анонсированном LLM), не исполняются (§38).
CAPABILITY_TOOLS = {
    "memory_search": "query_chat_memory",
    "lore_search": "dig_into_lore",
    "web_search": "execute_web_search",
    "article_fetch": "fetch_article",
    "video_transcript": "transcribe_video",
    "video_summary": "summarize_video",
    "media_download": "download_media",
    "image_generation": "generate_image",
    # ASAP5 §20 (edit-route): существующий submit_edit-маршрут (Direct Chat).
    "image_edit": "edit_image",
    "factcheck": "fact_check",
    "user_context": "get_user_context",
    "health": "get_bot_health",
}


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


def tool_plan_enabled() -> bool:
    """Kill-switch ``DIRECT_TOOL_PLAN_ENABLED`` (env, default ON; фаза 2).

    OFF → мульти-шаговый DAG-план не строится вовсе (запросы идут прежним
    model-driven путём цикла; байт-паритет). Резолв per-call, не бросает."""
    try:
        from config.settings import settings
        return bool(getattr(settings, "DIRECT_TOOL_PLAN_ENABLED", True))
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
    "deep_research": ResponsePlan(task_kind="research", extent="detailed",
                                  structure="report", delivery_hint="rich",
                                  tool_policy="auto", source="mode_alias"),
}


def plan_from_response_mode(mode: str) -> ResponsePlan | None:
    """§5 mapping: старый режим -> оси плана (compat, не источник routing)."""
    candidate = str(mode or "").strip().lower()
    return MODE_ALIAS_PLANS.get(candidate)


# ── §12/§2.5: детерминированные структурные сигналы и явная форма (0 LLM) ────
# REQ-DELTA-02-NO-WORD-HARDCODE: словесные триггеры категорий задачи
# (_EXPLAIN/_COMPARE/_RESEARCH/_CREATIVE/_MEDIA/_SUMMARY/... ) удалены из
# fallback-классификатора. Остались: peer-префикс (нормализация адресата,
# не роутинг), структурный счёт слов, ЯВНЫЕ формы длины пользователя
# (§2.5 ``explicit_form_override`` - применяется поверх L1-плана в primary
# path) и маркеры мульти-чтения §17 для ``build_tool_plan``.

_PEER_PREFIX_RE = re.compile(
    r"^(?:(?:бот(?:ина|яра|ик)?|@[\w_]+)[,:]?\s+)+", re.IGNORECASE)

_EXPLICIT_LONG_RE = re.compile(
    r"подробн|детальн|разв[её]рнут|развернут|распиши|полный разбор|"
    r"по полочкам|исчерпывающ|максимально полно|вс[её] в деталях|напиши статью|"
    r"сделай статью", re.IGNORECASE)
_EXPLICIT_SHORT_RE = re.compile(
    r"коротко|короче|кратко|вкратце|в двух словах|пару слов|"
    r"пару предложений|одним предложением|одной фразой|одним словом|"
    r"только вывод|tl;?dr", re.IGNORECASE)
_TOOL_HINT_RE = re.compile(
    r"посмотри в интернете|поищи|погугли|прочитай ссылку|найди в интернете|"
    r"проверь в сети|проверь в интернете|свежие данные|актуальные новости",
    re.IGNORECASE)
# Фаза 2 (§17): явные мульти-данные запросы — сравнение/совместное чтение
# нескольких ссылок. ОДНА ссылка/без ссылок → план не строится (обычный путь).
_MULTI_READ_RE = re.compile(
    r"сравни|сравнение|что лучше|отличи|разниц|vs\.?\s|прочитай|изучи|"
    r"перескажи|выжимк|саммари|обе ссылки|что в (?:этих|обеих)", re.IGNORECASE)
_URL_STRIP_RE = re.compile(r"https?://\S+")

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

    Semantic-классификацию задачи делает L1 Planner (services/direct_l1);
    явная форма длины пользователя доезжает через ``explicit_form_override``
    поверх L1-плана (§2.5) и в fallback-outage-пути не теряется
    (``direct_chat`` применяет его к ``fallback_plan``). Legacy
    (``DIRECT_L1_ENABLED=false``) и L1-outage получают нейтральный план:
    Writer/Вербализатор работают на канон-дефолтах. R17: текст запроса
    не логируется."""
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


# ── ASAP 7 (§1.8/§2.5): explicit-form parser — deterministic override ────────
# Явная форма пользователя применяется ПОСЛЕ L1 поверх semantic extent.
# Закрытый результат — токены L1_EXTENTS (services/direct_l1): одна из форм
# или "" (нет явной формы). Regex-семейства существующие (§12); «одним
# словом» добавлено (§2.5 ТЗ). Никогда не бросает.

_EXPLICIT_ONE_WORD_RE = re.compile(r"одним словом|в одно слово", re.IGNORECASE)
#: OBS-2 (2.58.303 live, r3): explicit "each item as its own message"
#: instruction.  Recognition is clause/subordination-aware, not a global word
#: scan: a separation term counts only when it is governed by a non-negated
#: send/split request, and negated requests keep one message (fail closed).
_SEPARATE_MESSAGES_RE = re.compile(
    r"(?:отдельн\w*|раздельн\w*|разными|по\s+отдельности)"
    r"[^.!?\n]{0,40}сообщени\w*"
    r"|сообщени\w*[^.!?\n]{0,40}(?:отдельн\w*|раздельн\w*)"
    r"|\b(?:each|every)\b[^.!?\n]{0,60}\bseparate\b"
    r"|\bseparate\s+messages?\b",
    re.IGNORECASE)
_SEPARATE_TERM_RE = re.compile(
    r"отдельн\w*|раздельн\w*|разными|по\s+отдельности|\bseparate\w*",
    re.IGNORECASE)
#: Intensifiers that may sit between a negation cue and the separation term
#: without breaking the "direct negation" relation ("не совсем отдельными",
#: "не по отдельности").  Content words/numerals are deliberately excluded so
#: "без воды тремя отдельными" is not a direct negation.
_NEGATION_ADVERBS = (
    r"очень|совсем|уж|же|именно|прямо|всё|все|строго|исключительно|"
    r"только|лишь|опять|снова|по|бы|ли|нибудь|really|actually|just|only|"
    r"ever|always|necessarily")
_DIRECT_NEGATION_RE = re.compile(
    r"(?<![\wё])(?:не|без|нет|никак\w*|not\b|no\b|without\b|never\b|n't)\s+"
    r"(?:(?:" + _NEGATION_ADVERBS + r")\s+){0,2}$",
    re.IGNORECASE)
#: Negated request predicate: desire/modal ("не хочу/не надо/не нужно") or a
#: send/split verb ("не отправляй/не присылай"), including English.
_NEGATED_PREDICATE_RE = re.compile(
    r"(?<![\wё])(?:не|без|not\b|no\b|without\b|never\b|n't|"
    r"do\s+not|don't|doesn't|didn't)\s+"
    r"(?:(?:" + _NEGATION_ADVERBS + r")\s+){0,2}"
    r"(?:хочу|хотел\w*|хочется|хотелось|надо|нужно|нужн\w*|прошу|просил\w*|"
    r"требую|требова\w*|стоит|"
    r"отправля\w*|отправь\w*|присыла\w*|пришли\w*|пришл\w*|дели\w*|"
    r"разделя\w*|раздели\w*|разбива\w*|разбей\w*|пиши\w*|напиши\w*|"
    r"сдела\w*|send\w*|split\w*|divide\w*|write\w*|make|want|need|ask)",
    re.IGNORECASE)
#: Positive imperative send/split request ("пришли/отправь/раздели/…").
_IMPERATIVE_SEND_RE = re.compile(
    r"(?<![\wё])(?:пришли|пришлите|отправь|отправьте|отправляй|отправляйте|"
    r"присылай|присылайте|напиши|напишите|пиши|пишите|раздели|разделите|"
    r"разделяй|разделяйте|дели|делите|разбей|разбейте|сделай|сделайте|"
    r"дай|дайте|скинь|скиньте|send|split|divide|write|give|list)\b",
    re.IGNORECASE)
_SUBORDINATOR_RE = re.compile(r",\s*(?:чтобы|чтоб|что)\b", re.IGNORECASE)
_ADVERSATIVE_RE = re.compile(r"(?<![\wё])(?:но|однако|зато)(?![\wё])",
                             re.IGNORECASE)
_SENTENCE_BREAK_RE = re.compile(r"[.!?;\n]")
#: "не одним сообщением, а каждым отдельно": contrast clause that does ask
#: for separate delivery.  Anchored at the separation term, so the negation
#: applies to "one message", not to the contrast clause.
_CONTRAST_RE = re.compile(
    r"(?<![\wё])не\s+(?:одним|единым)\s+сообщением"
    r"[^.!?\n]{0,30}(?<![\wё])(?:а|но|однако|зато)(?![\wё])"
    r"[^.!?\n]{0,40}$",
    re.IGNORECASE)


def _term_directly_negated(text: str, position: int) -> bool:
    """A cue immediately before the term (adverbs only in between)."""
    return bool(_DIRECT_NEGATION_RE.search(text[:int(position)]))


def _term_in_contrast(text: str, position: int) -> bool:
    window = text[max(0, int(position) - 120):int(position)]
    return bool(_CONTRAST_RE.search(window))


def _predicate_link_ok(between: str) -> bool:
    """Whether a predicate before ``between`` governs the following term.

    Same clause is accepted; a comma is accepted only when it opens a
    subordinate ``чтобы/что`` clause and no adversative (``но/однако/зато``)
    appears anywhere between the predicate and the term.  An adversative means
    the following clause is a positive contrast, not the object of the
    negation: "не хочу, чтобы … , но пришли отдельными" stays a request.
    """
    if _SENTENCE_BREAK_RE.search(between):
        return False
    if "," not in between:
        return True
    sub = _SUBORDINATOR_RE.search(between)
    if sub is None:
        return False
    return _ADVERSATIVE_RE.search(between) is None


def _term_negated_by_predicate(text: str, position: int) -> bool:
    window = text[max(0, int(position) - 200):int(position)]
    for match in _NEGATED_PREDICATE_RE.finditer(window):
        if _predicate_link_ok(window[match.end():]):
            return True
    return False


def _term_negated_after(text: str, end: int) -> bool:
    """Post-term negation in the same clause/short window ("…: не надо")."""
    window = text[int(end):min(len(text), int(end) + 80)]
    cut = _SENTENCE_BREAK_RE.search(window)
    if cut is not None:
        window = window[:cut.start()]
    return bool(_NEGATED_PREDICATE_RE.search(window))


_FINAL_ONE_IMPERATIVE_RE = re.compile(
    r"(?<![\wё])(?:пришли|пришлите|отправь|отправьте|присылай|присылайте|"
    r"напиши|напишите|сделай|сделайте|дай|дайте)\b",
    re.IGNORECASE)
_ONE_WORD_RE = re.compile(r"(?<![\wё])одним(?![\wё])", re.IGNORECASE)


def _final_one_message_request(text: str, end: int) -> bool:
    """A later imperative asks for one message ("…, но пришли одним").

    The user's final instruction wins over an earlier quoted/contrast phrase:
    «Он сказал: "не одним сообщением, но отдельными", но пришли одним» stays
    one message.  A negated "не одним" does not count as a one-message request.
    """
    window = text[int(end):min(len(text), int(end) + 100)]
    cut = _SENTENCE_BREAK_RE.search(window)
    if cut is not None:
        window = window[:cut.start()]
    for match in _FINAL_ONE_IMPERATIVE_RE.finditer(window):
        rest = window[match.end():]
        one = _ONE_WORD_RE.search(rest)
        if one is None:
            continue
        before = rest[:one.start()].strip().lower()
        if re.search(r"(?<![\wё])не$", before):
            continue
        return True
    return False


def _term_has_positive_request(text: str, position: int) -> bool:
    """A non-negated imperative send/split verb in the request context."""
    window = text[max(0, int(position) - 160):int(position)]
    for match in _IMPERATIVE_SEND_RE.finditer(window):
        if _DIRECT_NEGATION_RE.search(window[:match.start()]):
            continue
        between = window[match.end():]
        if len(_SENTENCE_BREAK_RE.findall(between)) > 1:
            continue
        return True
    return False


def _term_requests_separate(text: str, start: int, end: int) -> bool:
    """Polarity for one separation term; ambiguity fails closed (single).

    Negation is evaluated before contrast: a contrast clause that itself
    negates the term («не одним сообщением, но не надо отдельными») is not a
    request to split.  Post-term and final one-message instructions also win.
    """
    if _term_directly_negated(text, start):
        return False
    if _term_negated_by_predicate(text, start):
        return False
    if _term_negated_after(text, end):
        return False
    if _final_one_message_request(text, end):
        return False
    if _term_in_contrast(text, start):
        return True
    return _term_has_positive_request(text, start)


def explicit_separate_messages(query) -> bool:
    """True when the user explicitly asked for separate messages.

    A per-message request is a delivery instruction, not content: the direct
    reply path uses it to split one Writer answer into several messages (the
    same bound and blank-line boundary as the directive delivery).  Recognition
    is object/subordination-aware:

    * a direct cue before the term ("не отдельными", "без отдельных") is
      negative;
    * a negated send/split/desire predicate governs the term even across
      ", чтобы/что" ("не хочу, чтобы … отдельными") and is negative;
    * otherwise a positive imperative send/split verb must govern the term
      ("пришли/отправь … отдельными"), so unrelated "без воды", "без лишних
      слов", "не спеши" do not negate a genuine request;
    * the contrast "не одним сообщением, а каждым отдельно" is positive;
    * any remaining ambiguity stays single (fail closed).
    Never throws.
    """
    try:
        text = _PEER_PREFIX_RE.sub("", str(query or "")).strip()
        if not text:
            return False
        for candidate in _SEPARATE_MESSAGES_RE.finditer(text):
            # Extend to the end of the sentence: a contrast clause may repeat
            # "отдельными" without repeating "сообщениями" ("…, но пришли
            # отдельными"), and the governing request lives in that clause.
            end = candidate.end()
            sentence_end = _SENTENCE_BREAK_RE.search(text, end)
            end = sentence_end.start() if sentence_end is not None \
                else min(len(text), end + 120)
            for term in _SEPARATE_TERM_RE.finditer(
                    text, candidate.start(), end):
                if _term_requests_separate(
                        text, term.start(), term.end()):
                    return True
        return False
    except Exception:      # pragma: no cover - parser не роняет запрос
        return False


def explicit_form_override(query) -> str:
    """Явная инструкция формы (§2.5): ``one_word`` | ``longform`` |
    ``compact`` | ``""``. Приоритет: one_word > longform > compact
    (как в classify_request §12: явная длинная сильнее явной короткой).
    Никогда не бросает."""
    try:
        text = str(query or "").strip()
        if not text:
            return ""
        low = _PEER_PREFIX_RE.sub("", text).strip().lower()
        if not low:
            return ""
        if _EXPLICIT_ONE_WORD_RE.search(low):
            return "one_word"
        if _EXPLICIT_LONG_RE.search(low):
            return "longform"
        if _EXPLICIT_SHORT_RE.search(low):
            return "compact"
        return ""
    except Exception:      # pragma: no cover - parser не роняет запрос
        return ""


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
    Возвращает ``(effective_extent, source)``; никогда не бросает."""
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


# ── MCA-23 фаза 2 (§17): детерминированный multi-tool план (0 LLM) ──────────

def resolve_tool_name(name) -> str:
    """§14: capability name → реальный tool; реальное имя — как есть.
    Неизвестные строки проходят как есть — валидацию по runtime-набору
    (неизвестный tool не исполняется, §38) делает нормализация плана
    в tool_loop.normalize_tool_plan. Никогда не бросает."""
    candidate = str(name or "").strip()
    if not candidate:
        return ""
    return CAPABILITY_TOOLS.get(candidate, candidate)


def _fetch_steps_policy() -> int:
    """Явная политика оператора по числу fetch-шагов; ``0`` = потолка нет.

    SXR-C2-01: заводского потолка 3 больше нет. Политика применяется лишь
    если env реально задана; мусор/ноль/минус = все ссылки запроса получают
    шаг (семантический отбор запроса сохранён, продолжение не теряется).
    """
    import os as _os
    raw = _os.environ.get("DIRECT_TOOL_PLAN_MAX_FETCH_STEPS")
    if raw is None:
        return 0
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return 0
    return value if value > 0 else 0


def build_tool_plan(query, *, available_tools=None,
                    max_fetch_steps: int | None = None) -> list[dict]:
    """План инструментов для ЯВНЫХ мульти-данных запросов (§17, 0 LLM).

    ASAP 7 (§1.4/§1.8 demote): дет. fast-path ТОЛЬКО для объективного факта
    «2+ URL + явное сравнение»; primary источник мульти-тул — capability-
    подсет L1 (services/direct_capabilities). В L1-ветке вызывается с
    ``available_tools`` = resolved-подсет.

    Активация — только при (а) маркере совместного чтения/сравнения и
    (б) ≥2 уникальных http(s)-ссылках в запросе. Шаги:

    .. code-block:: python
        {"step_id": str, "tool": str, "arguments": dict,
         "depends_on": [step_id...], "failure_policy": "required|optional"}

    Контракт: инструменты — ТОЛЬКО имена из runtime-набора (``available_tools``
    — имена анонсированных LLM схем; шаг с неизвестным именем выбрасывается,
    §38); <2 исполняемых шага → ``[]`` (обычный model-driven путь, байт-
    паритет). failure_policy fetch-шагов = ``optional`` (§19: partial failure
    сохраняет успешные результаты), явный web-hint → optional web-шаг (§E).
    SXR-C2-01: при ``max_fetch_steps=None``/``0`` шаг получает КАЖДАЯ ссылка
    запроса — первая порция не выдаётся за исчерпывающую, продолжение не
    отбрасывается; положительное значение остаётся явной политикой вызова.
    R17: текст запроса не логируется. Никогда не бросает.
    """
    try:
        text = str(query or "").strip()
        if not text or not tool_plan_enabled():
            return []
        stripped = _PEER_PREFIX_RE.sub("", text).strip() or text
        low = stripped.lower()
        if not _MULTI_READ_RE.search(low):
            return []
        from services.smartmodule_urls import extract_urls
        urls: list[str] = []
        for url in extract_urls(stripped):
            if url not in urls:
                urls.append(url)
        policy = (max_fetch_steps if max_fetch_steps is not None
                  else _fetch_steps_policy())
        if len(urls) < 2:
            return []
        if policy > 0 and len(urls) > policy:
            return []
        steps: list[dict] = []
        for index, url in enumerate(urls, 1):
            steps.append({
                "step_id": f"fetch_{index}",
                "tool": "fetch_article",
                "arguments": {"url": url},
                "depends_on": [],
                "failure_policy": "optional",
            })
        if _TOOL_HINT_RE.search(low):
            # §E: опциональная проверка интернета поверх сравнения ссылок.
            search_query = _URL_STRIP_RE.sub(" ", stripped)
            search_query = re.sub(r"\s{2,}", " ", search_query).strip(" ,;-")
            if search_query:
                steps.append({
                    "step_id": "web_1",
                    "tool": "execute_web_search",
                    "arguments": {"query": search_query},
                    "depends_on": [],
                    "failure_policy": "optional",
                })
        # §38: шаги с именем вне runtime-набора не исполняются.
        if available_tools is not None:
            allowed = {str(t or "") for t in available_tools}
            steps = [s for s in steps if s["tool"] in allowed]
        return steps if len(steps) >= 2 else []
    except Exception:      # pragma: no cover - план не роняет запрос
        return []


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
