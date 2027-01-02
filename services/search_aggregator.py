"""Epic 33 — SearchAggregator: каскад Tavily → Exa → DuckDuckGo (R33-2, D105).

Один ленивый httpx.AsyncClient (прецедент LLMClient), per-request таймауты,
close() в on_shutdown. Уровень пропускается, если API-ключ пуст (D104).
Любая ошибка уровня (timeout/HTTP/пустой результат) → следующий уровень.
Все уровни упали → AllSearchEnginesFailedException.
Результат — единый текстовый формат БЕЗ собственной обрезки: объём ограничен
ответом провайдера (`max_results` и его контент), а упаковку в окно модели
делает потребитель существующим механизмом (`tool_router`: индекс кандидатов
+ continuation). Историческое имя ``max_symbols`` сохранено для совместимости
вызовов и НЕ режет выдачу (SMART-EXECUTION-RELIABILITY-01 §C2).
Дата публикации едет ТОЛЬКО из ответа провайдера: Exa ``results[].publishedDate``,
Tavily ``results[].published_date`` — строкой ``дата публикации: YYYY-MM-DD``
перед URL (см. :func:`normalise_publication_date`). DDG ``text()`` дату не
отдаёт вовсе — блок остаётся прежним, а evidence pack честно пишет, что дата
не сообщена. Дополнительных запросов за датой нет.

DDG (уровень 3): duckduckgo-search 8.x — sync-only (AsyncDDGS удалён в PR#268),
официальная рекомендация мейнтейнера — обёртка sync-вызова в executor
(здесь asyncio.to_thread). Контракт search() остаётся async.

ASAP-VISION-SYNC-01 §4 (другие потребители): агрегатор работает ТОЛЬКО с
текстовым запросом и текстовой выдачей — визуальное содержимое сюда не
попадает, поэтому собственная логика ожидания готовности ему не нужна
(единый контракт — `services.media_readiness`; запрос, зависящий от
изображения, собирается потребителем ДО вызова агрегатора).
"""
import asyncio
import dataclasses
import datetime
import inspect
import logging
import re
import time
from typing import Awaitable, Callable

import httpx

from config.settings import settings
from services.search_hits import (
    Deadline,
    QueryVariant,
    SearchBatch,
    SearchHit,
    SearchRequest,
)
from services import hot_config as hot
from services.text_morphology import (  # noqa: F401 — реэкспорт контракта
    _EN_SUFFIXES, _RU_SUFFIXES, stem_word)

try:
    from ddgs import DDGS  # maintained package (requirements.txt)
except ImportError:  # pragma: no cover — older env fallback for adapter tests
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        DDGS = None

logger = logging.getLogger(__name__)

TAVILY_URL = "https://api.tavily.com/search"
EXA_URL = "https://api.exa.ai/search"

#: Метка даты публикации в блоке выдачи (`SearchAggregator._format_hits`).
#: Один формат для всех уровней каскада: агрегатор его печатает, а downstream
#: (`services.direct_execution._parse_search_sources`) разбирает в структурное
#: поле источника. Дата едет ТОЛЬКО та, что сообщил провайдер.
PUBLISHED_LABEL = "дата публикации:"


def normalise_publication_date(value) -> str:
    """Дата публикации провайдера → ``YYYY-MM-DD`` (UTC) | ``""``.

    Принимает то, что реально приходит в выдаче: ISO 8601 (Exa
    ``publishedDate``) и RFC 2822 (Tavily ``published_date``). Валидация и
    sanity-границы — существующий парсер `temporal_factcheck._parse_date_value`
    (второго парсера дат не заводим; импорт ленивый, чтобы не создать цикл
    модулей). Неразбираемое значение → ``""``: пустая дата downstream
    рендерится честной пометкой «дата публикации не сообщается источником», а
    НЕ подставленным/обрезанным числом. Никогда не бросает."""
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        from services import temporal_factcheck as _tf
        stamp = _tf._parse_date_value(text)
        if stamp is None:
            return ""
        return datetime.datetime.fromtimestamp(
            stamp, datetime.timezone.utc).strftime("%Y-%m-%d")
    except Exception:      # pragma: no cover - защитная ветка
        return ""


class AllSearchEnginesFailedException(Exception):
    """Все уровни каскада (Tavily → Exa → DDG) упали.

    P0-FACTCHECK-CORRECTIVE (§5.1): ``reason`` — машинная причина ПОСЛЕДНЕГО
    неудачного уровня: ``provider_error`` (недоступность/ошибка API) |
    ``timeout`` | ``rate_limit`` (429/квота провайдера) | ``empty_results``
    (провайдер ответил пустой выдачей) | ``irrelevant_results`` (выдача не
    прошла relevance-фильтр) | ``budget``.
    Пустая/нерелевантная выдача — НЕ «провайдеры недоступны»."""

    def __init__(self, msg: str = "all search engines failed",
                 *, reason: str = "provider_error") -> None:
        super().__init__(msg)
        self.reason = reason


def level_failure_reason(exc: BaseException) -> str:
    """Классификация неудачи уровня каскада (§5.1): timeout / rate_limit /
    API-ошибка / пустая выдача / нерелевантная выдача / прочая ошибка
    провайдера. Детерминированно, без новых вызовов.

    FCT-301 (S3): 429/квота провайдера — отдельная причина ``rate_limit``,
    а не общий ``provider_error``: иначе limit провайдера смешивается с его
    недоступностью и на claim-уровне становится неразличимым."""
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    response = getattr(exc, "response", None)
    if isinstance(exc, httpx.HTTPStatusError) and response is not None and \
            int(getattr(response, "status_code", 0) or 0) == 429:
        return "rate_limit"
    text = str(exc or "").lower()
    if "429" in text or "rate limit" in text or "too many requests" in text \
            or "quota" in text:
        return "rate_limit"
    if "irrelevant" in text:
        return "irrelevant_results"
    if "empty" in text:
        return "empty_results"
    return "provider_error"


#: Порядок информативности причин каскада: «ответили, но пусто/нерелевантно»
#: честнее «не ответили», rate_limit/timeout конкретнее общей ошибки провайдера.
_REASON_PRECEDENCE = ("irrelevant_results", "empty_results", "rate_limit",
                      "timeout", "provider_error")


def _most_informative_reason(reasons) -> str:
    """Итоговая причина каскада: самая информативная из уровней (§5.1).
    Пусто → provider_error."""
    for reason in _REASON_PRECEDENCE:
        if reason in reasons:
            return reason
    return "provider_error"


# ── FC-EVIDQ (owner 21.10.2026 §3.4): лёгкая релевантность + тип источника ──
# Дешёвые детерминированные эвристики БЕЗ тяжёлого ранжировщика и БЕЗ
# дополнительных LLM-вызовов. Никаких доменных словарей темы клейма.

_WORD_TOKEN_RE = re.compile(r"[0-9a-zа-яё]+", re.IGNORECASE)
_RELEVANCE_WORD_RE = re.compile(r"[0-9a-zа-яё]{4,}", re.IGNORECASE)
_RELEVANCE_STOPWORDS = frozenset({
    "это", "этого", "этому", "того", "том", "тем", "чтобы", "как", "так",
    "вот", "или", "если", "когда", "тогда", "для", "над", "под", "про",
    "что", "чего", "чем", "все", "всё", "весь", "вся", "свои", "свой",
    "одно", "один", "два", "три", "будет", "были", "было", "есть", "нет",
    "они", "них", "него", "нее", "ней", "ним", "ими", "мне", "тебе",
    "себе", "даже", "уже", "ещё", "очень", "более", "менее", "самый",
    "который", "которые", "также", "этот", "эта", "эти", "сейчас", "год",
    "года", "году", "very", "this", "that", "with", "from", "have",
    "about", "the", "and", "for", "are", "was",
})


# FC-SHORT-TOKENS (backlog 05.11.2026): прежний порог «≥4 симв.» выкидывал
# значимые якоря из поисковых запросов: «RTX», «ЦБ», «РФ», «120», а также
# отрицание «не» («почему не работает принтер»). Порог снижен до 2 симв.,
# шум держится закрытым списком служебных слов 1–3 символа (предлоги,
# союзы, частицы, местоимения; rus+eng). «НЕ» в списке НЕТ и «no»/«not»
# тоже отсутствуют — отрицание обязано дойти до запроса. Токен с цифрой
# или латиницей переживает фильтр длины всегда (обозначения: RTX, 4060,
# K2, GPT, X); «sk-…» сюда не попадает — дефис режет токен у источника.
_SHORT_TOKEN_STOPWORDS = frozenset({
    # русские служебные (кроме «не» — смысловое отрицание)
    "в", "на", "и", "или", "из", "за", "по", "о", "об", "у", "к", "ко",
    "с", "со", "от", "до", "а", "но", "да", "же", "ли", "бы", "ну", "то",
    "та", "ту", "те", "при", "уж", "их", "им", "ей", "её", "ее", "он",
    "оно", "они", "мы", "вы", "нас", "вас", "них", "мне", "там", "тут",
    "изо", "обо",
    # английские служебные (кроме no/not — отрицания)
    "a", "i", "of", "to", "in", "on", "at", "is", "it", "or", "by", "an",
    "as", "be", "do", "up", "so", "if", "he", "we", "me", "my", "us",
    "am", "but", "did", "has", "had", "its", "our", "all", "any", "out",
    "off", "get", "got", "nor", "per", "via", "yet",
})


def content_terms(text: str, *, limit: "int | None" = 10,
                  stopwords: "frozenset[str] | None" = None) -> list[str]:
    """Содержательные термины запроса/текста (детерминированно, lowercase,
    без стоп-слов, в исходном порядке). Для overlap-эвристики релевантности
    и смысловых запросов fallback-поиска.

    ЕДИНЫЙ токенизатор (FC-SHORT-TOKENS): порог длины 2 симв., токены
    с цифрой/латиницей — любой длины, служебные слова 1–3 симв. отсекает
    закрытый список _SHORT_TOKEN_STOPWORDS, поверх — стоп-слова вызывающей
    стороны (параметр stopwords; по умолчанию _RELEVANCE_STOPWORDS).
    factcheck_planner._claim_terms передаёт сюда свой набор стоп-слов.
    limit=None — без обрезки (потребители, которые сами приоритезируют
    и режут: build_search_query)."""
    active_stop = _RELEVANCE_STOPWORDS if stopwords is None else stopwords
    seen: list[str] = []
    seen_set: set[str] = set()
    for match in _WORD_TOKEN_RE.finditer(str(text or "").lower()):
        word = match.group(0)
        if word in seen_set:
            continue
        if word in _SHORT_TOKEN_STOPWORDS or word in active_stop:
            continue
        if len(word) < 2 and not re.search(r"[0-9a-z]", word):
            continue
        seen_set.add(word)
        seen.append(word)
        if limit is not None and len(seen) >= max(1, int(limit)):
            break
    return seen


#: P0-FACTCHECK (owner 24.10.2026 §3.3/§3.4): лёгкая морфология без
#: зависимостей — русские словоизменения и английские окончания. Сравнение
#: идёт по «ключу» слова (основа), поэтому «заболеваемости» и «заболевших»
#: считаются одним термином, а «Claude» не становится доказательством
#: темы «агенты Telegram».
#: Таблицы и `stem_word` перенесены в нейтральный `text_morphology`:
#: ADR-1019 запрещает фоновым модулям (summary_memory и др.) импортировать
#: этот контур — здесь httpx. Реэкспорт выше сохраняет прежние импорты.


def term_key(word: str) -> str:
    """Ключ сравнения термина: срезать словоизменение и взять основу.

    Детерминированно, без внешних зависимостей. Числа и короткие токены
    (≤5 символов) не усекаются — иначе «2019» и «2024» стали бы одним
    термином."""
    low = str(word or "").lower()
    if not low:
        return ""
    suffix = ""
    for cand in _RU_SUFFIXES:
        if len(low) - len(cand) >= 4 and low.endswith(cand):
            suffix = cand
            break
    if not suffix:
        for cand in _EN_SUFFIXES:
            if len(low) - len(cand) >= 4 and low.endswith(cand):
                suffix = cand
                break
    stem = low[: len(low) - len(suffix)] if suffix else low
    if len(stem) <= 5:
        return stem
    return stem[:6]


def _term_keys(text: str) -> set[str]:
    low = str(text or "").lower()
    keys = {term_key(w) for w in _RELEVANCE_WORD_RE.findall(low) if w}
    # числа любой длины (цены/версии/сборки) — значимые термины, но их
    # нельзя усекать основой (иначе 2019 == 2024)
    keys.update(n for n in re.findall(r"\d+(?:[.,]\d+)?", low) if n)
    # FC-SHORT-TOKENS corrective: цифро-латинские обозначения 1–3 симв.
    # («RTX», «GPT», «AI», «K2») — теперь полноценные термы запроса
    # (content_terms их пропускает), поэтому haystack обязан их видеть,
    # иначе терм мёртв: матч невозможен, а пол знаменателя поднимает.
    # \b-границы не кромсают длинные слова («openai» не даст «ope»/«nai»),
    # кириллица в класс не входит («не» остаётся невидимым haystack'у).
    keys.update(re.findall(r"\b[a-z0-9]{1,3}\b", low))
    return keys


def _countable_term_word(word: str) -> bool:
    """FC-SHORT-TOKENS corrective: токен, который сравнение с текстом
    документа РЕАЛЬНО видит (см. _term_keys): слово ≥4 симв. — через
    _RELEVANCE_WORD_RE, цифры/латиница любой длины — через числовой и
    цифро-латинский сборы. Короткие кириллические якоря («не») остаются
    в термах/запросе, но в знаменателе пола не участвуют: иначе документ
    «только про принтер» при термах принтер/не/работает терял
    релевантность (floor рос 1 → 2), а чужой документ с одиночным «не»
    получал лишнюю ставку в знаменателе."""
    return len(word) >= 4 or re.search(r"[0-9a-z]", word) is not None


#: FC-03.1 (corrective 05.11.2026): тематический пол доказательства.
#: Самые специфичные (длинные) основы содержательных терминов тезиса.
#: Документ, в котором НЕТ ни одной такой основы, — другая тема: совпадение
#: общих слов («люди», «фото», «иначе») не делает его доказательством
#: (статья о датировке фотографий не подтверждает тестостероновую
#: типологию ни при каком словесном пересечении). Языково-нейтрально:
#: без предметных словарей и без белых списков доменов.
_TOPIC_STEM_LIMIT = 4


def topic_stems(text: str, *, limit: int = _TOPIC_STEM_LIMIT) -> frozenset[str]:
    """Тематические основы тезиса (детерминированно, без LLM).

    Берутся уникальные term_key содержательных терминов, сортируются по
    длине основы (специфичность) и берутся верхние ``limit``. Пустой/общий
    тезис → пустое множество (шлюз не активен)."""
    keyed: dict[str, int] = {}
    for word in content_terms(text, limit=12):
        key = term_key(word)
        if key:
            keyed.setdefault(key, len(key))
    best = sorted(keyed.items(), key=lambda kv: (-kv[1], kv[0]))[
        :max(1, int(limit))]
    return frozenset(key for key, _n in best)


def is_relevant_result(text: str, relevance_terms,
                       *, min_distinct: int | None = None) -> bool:
    """Overlap-эвристика «запрос ↔ выдача» с морфологией (P0-FACTCHECK).

    Нет терминов → True (поведение прежнее). Совпадение ОДНОГО слова не
    считается релевантностью при многотомном запросе: нужно ≥2 разных
    терминов (по основе) И ≥20% терминов. Это отсекает чужую тему, где
    случайно совпало одно имя («Claude Code» вместо «агентов Telegram»), и
    при этом пропускает пересказ другими словами («заболеваемости» ↔
    «заболевших»).

    FC-SHORT-TOKENS corrective: пол считают только токены, которые
    haystack реально видит (_countable_term_word) — короткие
    кириллические якоря знаменатель не поднимают."""
    terms = [str(t) for t in (relevance_terms or ()) if str(t or "").strip()]
    if not terms:
        return True
    haystack_keys = _term_keys(text)
    matched = 0
    seen: set[str] = set()
    for term in terms:
        for word in _RELEVANCE_WORD_RE.findall(term.lower()) or [term.lower()]:
            key = term_key(word)
            if not key or key in seen:
                continue
            if not _countable_term_word(word):
                continue
            seen.add(key)
            if key in haystack_keys:
                matched += 1
    floor = 2 if min_distinct is None else max(1, int(min_distinct))
    if min_distinct is None and len(seen) == 2:
        # P0-FACTCHECK-CORRECTIVE (§5.2): требовать ОБА стема у
        # двухтерминного запроса — генератор ложных отрицаний: документ,
        # пересказавший один термин другими словами, отбрасывался целиком.
        # Одно совпадение из двух при морфологии оставляет документ
        # аналитику (окончательное решение о пригодности — не за фильтром).
        floor = 1
    return matched >= min(floor, len(seen)) and matched >= 0.2 * len(seen)


# ── ASAP-FC-EVIDENCE-STYLE-02 §3.3: релевантность КОНКРЕТНОМУ claim ────────
# Роли доказательства для claim (закрытый набор §3.1). Оценка — лёгкая
# детерминированная (без LLM/ранжировщика): привязка якоря тезиса (число/
# метрика/латинское имя/тикер) + overlap содержательных терминов. Совпадение
# 1–2 слов/домена/общей темы доказательством НЕ является — поэтому роль
# background_only/irrelevant не попадает в «Источники».
EVIDENCE_ROLE_SUPPORTS = "supports"
EVIDENCE_ROLE_CONTRADICTS = "contradicts"
EVIDENCE_ROLE_QUALIFIES = "qualifies"
EVIDENCE_ROLE_BACKGROUND = "background_only"
EVIDENCE_ROLE_IRRELEVANT = "irrelevant"

EVIDENCE_ROLES = (EVIDENCE_ROLE_SUPPORTS, EVIDENCE_ROLE_CONTRADICTS,
                  EVIDENCE_ROLE_QUALIFIES, EVIDENCE_ROLE_BACKGROUND,
                  EVIDENCE_ROLE_IRRELEVANT)

#: Роли, которые можно показывать рядом с тезисом (background/irrelevant —
#: контекст, а не доказательство).
DISPLAYABLE_EVIDENCE_ROLES = (EVIDENCE_ROLE_SUPPORTS, EVIDENCE_ROLE_CONTRADICTS,
                              EVIDENCE_ROLE_QUALIFIES)

#: Общеязыковые признаки НАПРАВЛЕНИЯ (не предметный словарь): морфология
#: падения/снижения/удешевления против роста/повышения/подорожания. Закрытый
#: список конкретных словоформ заменён на основы — иначе «вырос» против
#: «подешевел/снизился» не распознавался (Reviewer F1).
_DOWN_RE = re.compile(
    r"\b(?:упал\w*|пада\w*|паден\w*|сниз\w*|сниж\w*|дешев\w*|подешев\w*|"
    r"обвал\w*|рухн\w*|потеря\w*|потерь|fell|fallen|fall|falls|drop\w*|"
    r"declin\w*|sank|slump\w*|plunge\w*|lost|loss\w*|down|lower)\b",
    re.IGNORECASE)
_UP_RE = re.compile(
    r"\b(?:вырос\w*|раст\w*|рост\w*|повыс\w*|повыш\w*|подорож\w*|дорож\w*|"
    r"grow\w*|grew|rose|rise|rises|risen|gain\w*|jump\w*|surge\w*|"
    r"higher|up)\b", re.IGNORECASE)

#: Причинная связка тезиса («из-за …») — отдельное требование к привязке:
#: статья о падении рынка не доказывает приписанную причину (Reviewer F1).
_CAUSAL_RE = re.compile(
    r"\b(?:из-за|потому что|в результате|вследствие|на фоне|причин\w*|"
    r"связан\w*|because|due to|caused|driven by|as a result)\b",
    re.IGNORECASE)

#: Классы единиц измерения: масштаб/валюта/проценты. Число без совместимого
#: класса НЕ подтверждает метрику (658 «млрд» ≠ 658 «million»).
_SCALE_CLASSES = (
    ("млрд", "billion"), ("млр", "billion"), ("billion", "billion"),
    ("bn", "billion"),
    ("трлн", "trillion"), ("trillion", "trillion"), ("tn", "trillion"),
    ("млн", "million"), ("million", "million"), ("mn", "million"),
    ("тыс", "thousand"), ("thousand", "thousand"),
)
_PERCENT_CLASSES = (
    ("%", "percent"), ("процент", "percent"), ("percent", "percent"),
    ("pct", "percent"), ("п.п", "pp"), ("пп", "pp"),
    ("пункт", "points"), ("point", "points"),
)
_CURRENCY_CLASSES = (
    ("$", "usd"), ("usd", "usd"), ("доллар", "usd"), ("долл", "usd"),
    ("dollar", "usd"), ("евро", "eur"), ("eur", "eur"), ("€", "eur"),
    ("фунт", "gbp"), ("gbp", "gbp"), ("£", "gbp"),
    ("руб", "rub"), ("rub", "rub"), ("₽", "rub"),
)


def _unit_class(token: str) -> str:
    """Канонический класс единицы/валюты токена (пустой → не класс)."""
    low = str(token or "").strip().lower()
    if not low:
        return ""
    for prefix, cls in (_SCALE_CLASSES + _PERCENT_CLASSES
                        + _CURRENCY_CLASSES):
        if low.startswith(prefix) or low == prefix:
            return cls
    return ""


def _unit_classes(text: str) -> set[str]:
    """Классы единиц/валют текста (масштаб/проценты/валюта)."""
    return {cls for token in _UNIT_TOKEN_RE.findall(str(text or "").lower())
            for cls in (_unit_class(token),) if cls}

_NUMBER_TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)?")
_UNIT_TOKEN_RE = re.compile(
    r"(млрд|млр|млн|мл|трлн|тыс|%|процент\w*|п\.п\.?|пункт\w*|руб\w*|"
    r"доллар\w*|долл\.?|юан\w*|фунт\w*|евро|\$|€|£|₽|"
    # валюты/проценты словами в источниках: «658 billion dollars» — это млрд
    # долларов, а не «billion» без валюты (иначе верный источник = расхождение)
    r"dollars?|euros?|pounds?|cents?|rubles?|percentage|"
    r"billion|trillion|million|thousand|percent|pct|points?|usd|eur|gbp|"
    r"rub|bn|mn)", re.IGNORECASE)


def _numbers_in(text: str) -> set[str]:
    """Нормализованные числа текста (658 / 0,8 → 658 / 0.8)."""
    out: set[str] = set()
    for raw in _NUMBER_TOKEN_RE.findall(str(text or "").lower()):
        out.add(raw.replace(",", ".").lstrip("0") or "0")
    return out


#: Значение даты, которое реально печатается после метки: наш нормализованный
#: ISO-вид, RFC 2822 (Tavily ``published_date``), текстовый и точечный вид.
#: Значение снимается ЦЕЛИКОМ: усечение до одного токена оставляло
#: «11 Mar 2025 17:00:00 GMT», и цифры даты снова участвовали в сопоставлении с
#: тезисом (review 82d21889, DEFECT 1). Последняя альтернатива — один токен:
#: покрывает значение, которого нет в списке форм.
_PUBLISHED_VALUE_RE = (
    r"(?:"
    r"\d{4}-\d{2}-\d{2}"                                  # ISO 8601 (дата)
    r"(?:[T ]\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?Z?"
    r"(?:[+-]\d{2}:?\d{2})?)?"                            # + время/зона
    r"|(?:[A-Za-z]{3},?\s+)?\d{1,2}\s+"
    r"[A-Za-zА-Яа-яЁё]{3,10}\.?"                          # RFC 2822 / «11 марта»
    r"(?:\s+\d{4})?"
    r"(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?"
    r"(?:\s+(?:[+-]\d{4}|[A-Za-z]{1,5}))?"
    r"|\d{1,2}\.\d{1,2}\.\d{2,4}"                         # 11.03.2025
    r"(?:\s+\d{1,2}:\d{2})?"
    r"|\S*"
    r")"
)

#: Метка даты публикации вместе со значением (без перехода на новую строку:
#: ``[^\S\n]`` — горизонтальные пробелы, чтобы метка не съела следующую строку
#: выдачи, даже если значение отрезано).
_PUBLISHED_LABEL_RE = re.compile(
    re.escape(PUBLISHED_LABEL) + r"[^\S\n]*" + _PUBLISHED_VALUE_RE,
    re.IGNORECASE)


def strip_publication_labels(text: str) -> str:
    """Текст без меток «дата публикации: <значение>».

    Дата публикации — метаданные о времени публикации, а не утверждение
    источника: её цифры (2025/03/11) не должны попадать в числовое и словарное
    сопоставление с тезисом, иначе «день месяца» подтверждает заявленный
    процент (review 791e4009, BLOCKER 1). Значение снимается В ЛЮБОЙ из форм,
    которые печатают провайдеры — ISO 8601, RFC 2822 (Tavily
    ``published_date``: «Tue, 11 Mar 2025 17:00:00 GMT»), текстовый и точечный
    вид: частичное удаление оставляло «11 Mar 2025 …» и цифры даты снова
    работали доказательством (review 82d21889, DEFECT 1). Тот же класс уже
    отсечён на стороне тезиса (`factcheck_planner.build_claim_units`: числа
    временного интервала не становятся метриками). Удаляется только метка со
    СВОИМ значением — остальной текст строки сохраняется, а памятки без
    значения («дата публикации не сообщается источником») не затрагиваются:
    цифр в них нет. Никогда не бросает."""
    try:
        return _PUBLISHED_LABEL_RE.sub(" ", str(text or ""))
    except Exception:      # pragma: no cover — защитная ветка
        return str(text or "")


def extract_publication_date(text) -> tuple[str, int | None]:
    """Разобрать печатную метку даты провайдера → (текст без метки, unix ts).

    FCT-502 (S3) переиспользует контракт UR-SRC-DATE: формат пака и константа
    ``PUBLISHED_LABEL`` не меняются, второй парсер дат не заводится —
    нормализация идёт существующими ``normalise_publication_date`` (внутри —
    ``temporal_factcheck._parse_date_value``). Метка со СВОИМ значением
    удаляется из текста (метаданные «когда» не являются утверждением), а
    неразбираемое/отсутствующее значение честно даёт ``None`` — никакой
    подстановки now()/года по смыслу. Никогда не бросает."""
    try:
        raw = str(text or "")
        if not raw:
            return "", None
        match = _PUBLISHED_LABEL_RE.search(raw)
        if match is None:
            return raw, None
        cleaned = _PUBLISHED_LABEL_RE.sub(" ", raw)
        iso = normalise_publication_date(
            match.group(0)[len(PUBLISHED_LABEL):])
        if not iso:
            return cleaned, None
        from services import temporal_factcheck as _tf
        stamp = _tf._parse_date_value(iso)
        return cleaned, (int(stamp) if stamp is not None else None)
    except Exception:      # pragma: no cover — дата не рвёт разбор пака
        return str(text or ""), None


def _directions(text: str) -> tuple[bool, bool]:
    """(есть_падение, есть_рост) по морфологии направления."""
    low = str(text or "").lower()
    return bool(_DOWN_RE.search(low)), bool(_UP_RE.search(low))


def _opposite_direction(claim_low: str, text_low: str) -> bool:
    """Источник утверждает ПРОТИВОПОЛОЖНОЕ направление тезиса.

    Общая морфология, а не закрытый список пар: «вырос» против
    «подешевел/снизился» распознаётся так же, как «упал» против «rose».
    Двунаправленный текст (в источнике есть и рост, и падение) опровержением
    не считается — консервативно.
    """
    c_down, c_up = _directions(claim_low)
    t_down, t_up = _directions(text_low)
    if c_down and not c_up and t_up and not t_down:
        return True
    if c_up and not c_down and t_down and not t_up:
        return True
    return False


@dataclasses.dataclass(frozen=True)
class ClaimRelevance:
    """Оценка одного источника относительно одного claim (§3.3)."""
    role: str
    score: int = 0
    word_hits: int = 0
    number_hits: int = 0
    entity_hit: bool = False
    opposite: bool = False
    #: тема/сущность совпали, но число тезиса в источнике ДРУГОЕ
    #: (расхождение оценок: «2,8%» против заявленных «3,4%»)
    number_mismatch: bool = False
    #: FCT-402 (S3): объяснимое основание роли — какие проверяемые признаки
    #: реально совпали. Пустой basis у displayable-роли запрещён контрактом.
    basis: tuple[str, ...] = ()
    #: шлюз темы отбросил документ (ни одной тематической основы/якоря)
    topic_miss: bool = False
    #: найден специфический якорь (сущность/имя, число+совместимая единица,
    #: цитата/тикер). Именно он, а не количество общих слов, разрешает
    #: supports/contradicts в evidence-профиле (FCT-201/401).
    anchor: bool = False
    quoted_hit: bool = False
    causal_link: bool = False

    @property
    def displayable(self) -> bool:
        return self.role in DISPLAYABLE_EVIDENCE_ROLES

    @property
    def strong(self) -> bool:
        """Источник покрывает ИМЕННО тезис: якорь + совместимые единицы."""
        return self.role == EVIDENCE_ROLE_SUPPORTS and not self.opposite \
            and not self.number_mismatch \
            and (self.entity_hit or self.word_hits >= 2)

    @property
    def strength(self) -> str:
        """FC-03.2/FC-04: direct — прямое подтверждение/опровержение тезиса
        (причинный тезис требует причинной связки: без неё роль уже
        qualifies → indirect); qualifies — всегда косвенное. Пусто для
        background/unrelated (они evidence-ролью не становятся)."""
        if self.role in (EVIDENCE_ROLE_SUPPORTS, EVIDENCE_ROLE_CONTRADICTS) \
                and not self.number_mismatch:
            return "direct"
        if self.role == EVIDENCE_ROLE_QUALIFIES:
            return "indirect"
        return ""


_QUOTED_CLAIM_RE = re.compile(r"«([^«»]{8,200})»|\"([^\"]{8,200})\"")

#: FCT-192 (U1, 28.11.2026): явный 4-значный год. Обобщённый разбор даты
#: (owner §2.2 разрешает его), а не список слов; месяц/день не разбираются,
#: поэтому кросс-язычный кейс «30 октября 2026» ↔ «October 30» без года в
#: пассаже конфликтом не становится.
_EXPLICIT_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
#: FCT-U1-R1-F1 (28.11.2026): 4-значный токен — год, только если он не
#: количество/сумма. Единица/валюта/масштаб сразу после числа означает
#: денежную или количественную величину («2025 рублей», «2025 млн рублей»,
#: «2025 тыс. тонн», «2025%»), а не год: пассаж без года конфликта не даёт
#: (решения §2.1 п.1, §2.4). Список — единицы и валюты, а не «слова-годы»;
#: годовые маркеры («2025 году», «2025 г.») намеренно не входят.
_YEAR_QUANTITY_TAIL_RE = re.compile(
    r"\s*(?:"
    r"тыс[а-яё]*|млн|млрд|трлн|миллион[а-яё]*|миллиард[а-яё]*|"
    r"рубл[а-яё]*|руб\.?|₽|\$|€|евро|долл[а-яё]*|"
    r"процент[а-яё]*|%|тонн[а-яё]*|"
    r"человек[а-яё]*|чел[а-яё]*|кг|шт"
    r")(?![а-яёa-z0-9])",
    re.IGNORECASE)
#: Валюта/масштаб перед числом («$2025 млн», «₽2025»).
_YEAR_QUANTITY_PREFIX = "$€₽"
#: URL внутри пассажа — адрес, а не утверждение источника: год из «/2024/»
#: не участвует в проверке года и не даёт ложного конфликта.
_URL_IN_TEXT_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def _year_is_quantity(text: str, match: re.Match) -> bool:
    """4-значный токен — сумма/количество, а не год (FCT-U1-R1-F1)."""
    prefix = text[:match.start()].rstrip()
    if prefix and prefix[-1] in _YEAR_QUANTITY_PREFIX:
        return True
    return bool(_YEAR_QUANTITY_TAIL_RE.match(text[match.end():]))


def _explicit_years(text: str) -> tuple[int, ...]:
    """Явные 4-значные годы текста: по возрастанию, без повторов.

    Суммы и количества («2025 рублей», «$2025 млн», «2025 тыс. тонн») годами
    не считаются — это числа, а не дата (FCT-U1-R1-F1)."""
    source = str(text or "")
    found = {int(m.group(1))
             for m in _EXPLICIT_YEAR_RE.finditer(source)
             if not _year_is_quantity(source, m)}
    return tuple(sorted(found))


def _year_conflict(claim_timeframe: str, body: str) -> bool:
    """FCT-192 (U1): тезис и пассаж говорят о РАЗНЫХ годах.

    Конфликт только при трёх условиях одновременно: (1) у тезиса есть явный
    год во временном интервале, (2) в пассаже есть явные годы, (3) ни один
    год пассажа не попадает в интервал годов тезиса. Нет года в пассаже
    (кросс-язычный кейс) или нет года у тезиса — конфликта нет; диапазон
    тезиса («2023–2025») не конфликтует с годом внутри него. Год из URL
    пассажа утверждением источника не считается; 4-значная сумма/количество
    («2025 рублей», «2025 млн рублей») — не год (FCT-U1-R1-F1).
    """
    claim_years = _explicit_years(claim_timeframe)
    if not claim_years:
        return False
    body_years = _explicit_years(_URL_IN_TEXT_RE.sub(" ", str(body or "")))
    if not body_years:
        return False
    low, high = claim_years[0], claim_years[-1]
    return not any(low <= year <= high for year in body_years)


def _quoted_fragment_hit(claim_text: str, body_low: str) -> str:
    """Дословная цитата тезиса, найденная в источнике (FCT-402 basis).

    Якорь-цитата: если тезис цитирует фразу и она дословно есть в passage —
    это специфический признак, разрешающий supports в evidence-профиле.
    Пустая строка → цитаты нет/не найдена."""
    for match in _QUOTED_CLAIM_RE.finditer(str(claim_text or "")):
        fragment = (match.group(1) or match.group(2) or "").strip()
        if fragment and fragment.lower() in body_low:
            return fragment
    return ""


_NEGATION_WORDS = frozenset({
    "не", "ни", "нет", "без", "not", "no", "never", "cannot",
})
_ACCUSATION_REPORT_RE = re.compile(
    r"(?i)\b(?:обвиня\w*|предъявлен\w*\s+обвинени\w*|подозрева\w*|"
    r"вменя\w*|по\s+версии\s+(?:следствия|прокуратуры|обвинения)|"
    r"следствие\s+(?:считает|полагает|установило))\b")
_CONVICTION_RE = re.compile(
    r"(?i)\b(?:осужд\w*|признан\w*\s+виновн\w*|обвинительн\w*\s+"
    r"приговор\w*|приговор\w*\s+суда|убил\w*|совершил\w*)\b")
_GUILT_CLAIM_RE = re.compile(
    r"(?i)\b(?:убил\w*|замор\w*|совершил\w*|виновн\w*|лишал\w*|"
    r"причинил\w*|истязал\w*|избил\w*|отравил\w*|умор\w*)\b")
_ACQUITTAL_CLAIM_RE = re.compile(
    r"(?i)оправд\w*|невиновн\w*|вердикт\w*|не\s+установлен\w*|"
    r"приговор\w*")


_NEGATABLE_WORD_RE = re.compile(
    r"(?:л|ла|ли|ло|ет|ют|ит|ат|ят|ал|ала|али|ила|или|ела|ели|"
    r"ался|алась|ались|ился|илась|ились|илось|"
    r"ается|яется|ется|ются|тся|ться|"
    r"установлен\w*|опроверг\w*|подтвержд\w*)$")
#: Связочные/вспомогательные формы не образуют смыслового отрицания
#: самостоятельного предиката («не было» ≠ отрицание «было» в другом
#: предложении).
_NEGATION_AUX_TOKENS = frozenset({
    "был", "была", "были", "было", "есть", "быть", "стал", "стала",
    "стали", "стало", "может", "могут", "будет", "будут", "должен",
    "должна", "должны", "нужно", "надо",
})


def _negated_term_keys(text: str) -> set[str]:
    """Основы непосредственно отрицаемого сказуемого/признака.

    Только ближайшее слово после отрицания и только глагольная/причастная
    форма: «не соблюдала рекомендации» даёт отрицание «соблюдала», а не
    «рекомендации»; иначе любой общий существительный термин ложно объявлялся
    бы противоположным утверждением (R05-FC FC-03)."""
    tokens = re.findall(r"[0-9a-zа-яё]+", str(text or "").lower())
    out: set[str] = set()
    for index, token in enumerate(tokens):
        if token not in _NEGATION_WORDS:
            continue
        if index + 1 >= len(tokens):
            continue
        nxt = tokens[index + 1]
        if nxt in _NEGATION_WORDS or nxt in _NEGATION_AUX_TOKENS:
            continue
        if len(nxt) < 4 or not _NEGATABLE_WORD_RE.search(nxt):
            continue
        key = term_key(nxt)
        if key:
            out.add(key)
    return out


def _negation_conflict(claim_text: str, body_low: str,
                       claim_keys: set[str], body_keys: set[str]) -> bool:
    """Один и тот же содержательный предикат/термин утверждается и
    отрицается в двух текстах (симметрично в обе стороны)."""
    if not claim_text or not body_low:
        return False
    claim_neg = _negated_term_keys(claim_text) & claim_keys
    body_neg = _negated_term_keys(body_low) & body_keys
    if claim_neg & (body_keys - body_neg):
        return True
    if body_neg & (claim_keys - claim_neg):
        return True
    return False


def claim_relevance(text: str, *, claim_text: str = "",
                    anchor_terms=(), metrics=(), entities=(),
                    claim_type: str = "", timeframe: str = "",
                    require_anchor: bool = False) -> ClaimRelevance:
    """Релевантность источника КОНКРЕТНОМУ claim (§3.3), затем пригодность.

    Порядок: сначала связь с тезисом (якоря: числа/метрики тезиса, латинские
    имена и тикеры, содержательные термины), и только потом роль источника.
    Смысл: «золото» в статье о золоте не подтверждает потерю капитализации
    Alphabet; заголовок о падении индекса не подтверждает конкретную сумму.

    Reviewer F1: совпадение числа без совместимой ЕДИНИЦЫ/ВАЛЮТЫ не является
    подтверждением («$658 млрд» ≠ «$658 million»), а тезис-причина
    (`claim_type="cause"`) подтверждается только при наличии причинной связки
    в источнике.

    FC-03.1 (corrective 05.11.2026): документ без ни одной тематической
    основы тезиса (``topic_stems``) — другая тема: роль irrelevant (off_topic)
    при любом словесном пересечении; форум о датировке фотографий не
    становится «доказательством» биологической типологии.

    Review 791e4009 (BLOCKER 1): метка даты публикации вырезается из тела
    ДО числового/словарного сопоставления
    (:func:`strip_publication_labels`) — это метаданные о КОГДА, а не
    утверждение источника. Здесь, а не в одном вызывающем: тот же
    ``claim_relevance`` — общий гейт для планировщика фактчека
    (``factcheck_planner._relevance_for``), ``direct_execution._contradicts`` и
    ``evidence_policy._supported``; вырезание upstream оставило бы два других
    потребителя с тем же дефектом («11» из «2025-03-11» подтверждает «11 %»).

    Детерминированно, без LLM. Никогда не бросает.

    FCT-201/401 (S3, evidence-профиль): ``require_anchor=True`` разрешает
    ``supports``/``contradicts`` только при специфическом якоре (сущность/имя,
    число с совместимой единицей, дословная цитата/тикер). Совпадение только
    общих слов (``word_hits>=2`` без якоря) понижается до ``background_only``
    с основанием ``word_overlap_only``: лексика — recall/предфильтр, не судья
    доказательности. Профиль по умолчанию (False) сохраняет прежний
    байт-паттерн для ``direct_execution``/``evidence_policy``.
    """
    try:
        body = strip_publication_labels(str(text or ""))
        body_low = body.lower()
        claim_low = str(claim_text or "").lower()
        if not body_low.strip():
            return ClaimRelevance(role=EVIDENCE_ROLE_IRRELEVANT)
        vocab = _term_keys(claim_text)
        body_keys = _term_keys(body)
        matched = vocab & body_keys
        word_hits = sum(1 for k in matched if not k.isdigit())
        body_numbers = _numbers_in(body)
        claim_numbers = {n for m in (metrics or ())
                         for n in _numbers_in(str(m))}
        number_hits = len(claim_numbers & body_numbers)
        anchors = [str(a).lower() for a in (anchor_terms or ()) if str(a)]
        entity_hit = any(a and a in body_low for a in anchors)
        entity_hit = entity_hit or any(
            str(e).lower() in body_low for e in (entities or ())
            if len(str(e)) >= 3)
        opposite = _opposite_direction(claim_low, body_low) if claim_low else False
        if claim_low and not opposite:
            opposite = _negation_conflict(claim_low, body_low, vocab, body_keys)
        # §F1: единицы/валюта тезиса против источника
        claim_classes = _unit_classes(" ".join(str(m) for m in
                                               (metrics or ())))
        body_classes = _unit_classes(body)
        units_ok = (not claim_classes) or claim_classes <= body_classes
        units_conflict = bool(claim_classes and not units_ok)
        causal_missing = (str(claim_type or "") == "cause"
                          and not _CAUSAL_RE.search(body))
        causal_link = (str(claim_type or "") == "cause"
                       and not causal_missing)
        quoted_fragment = _quoted_fragment_hit(claim_text, body_low)
        #: FCT-192 (U1): узкий конфликт года — только в evidence-профиле
        #: (профиль по умолчанию сохраняет прежний байт-паттерн потребителей
        #: direct_execution/evidence_policy). Другой год в пассаже — не
        #: прямое подтверждение/опровержение тезиса.
        year_conflict = require_anchor and _year_conflict(timeframe, body)
        #: FCT-201: временной интервал тезиса — специфический анкер, когда в
        #: источнике совпали минимум две его компоненты (день + месяц/год):
        #: иначе «мировые рынки обвалились» не имеет ни одного якоря.
        timeframe_hit = False
        if str(timeframe or "").strip():
            parts = re.findall(r"\d{1,4}|[а-яёa-z]{4,}",
                               str(timeframe).lower())
            if len(parts) >= 2 and sum(1 for p in set(parts)
                                       if p in body_low) >= 2:
                timeframe_hit = True
        #: FCT-201/401: специфический якорь, а не количество слов
        anchor_hit = bool((number_hits and units_ok) or entity_hit
                          or quoted_fragment or timeframe_hit)
        # FC-03.1: тематический пол. Другая тема (ни одной тематической
        # основы тезиса в документе) — off_topic, а не evidence, при любом
        # словесном пересечении. Якорные совпадения (латинское имя/тикер,
        # число/метрика тезиса) шлюз не проходят: они уже специфичны и
        # работают между языками (русский тезис → английский источник).
        topic = topic_stems(claim_text)
        topic_miss = bool(topic) and not (topic & body_keys) \
            and not entity_hit and not number_hits

        def _basis(role: str) -> tuple[str, ...]:
            """FCT-402: какие проверяемые признаки реально совпали."""
            items: list[str] = []
            if entity_hit:
                hit = next((a for a in anchors if a and a in body_low), "")
                if not hit:
                    hit = next((str(e) for e in (entities or ())
                                if len(str(e)) >= 3
                                and str(e).lower() in body_low), "")
                items.append("entity:" + (hit[:60] or "match"))
            if number_hits:
                hit_number = sorted(claim_numbers & body_numbers)[0]
                classes = ",".join(sorted(claim_classes)) or "unitless"
                items.append(f"number:{hit_number}+{classes}")
            if quoted_fragment:
                items.append("quoted:" + quoted_fragment[:60])
            if timeframe_hit:
                items.append("time:" + str(timeframe)[:60])
            if causal_link:
                items.append("causal_link")
            if opposite:
                items.append("opposite_direction")
            if role in (EVIDENCE_ROLE_BACKGROUND, EVIDENCE_ROLE_QUALIFIES) \
                    and not items:
                items.append("word_overlap_only")
            return tuple(items)

        def _result(role: str, *, mismatch: bool = False) -> ClaimRelevance:
            effective = role
            if require_anchor and role in (EVIDENCE_ROLE_SUPPORTS,
                                           EVIDENCE_ROLE_CONTRADICTS) \
                    and not anchor_hit:
                # Только общие слова: контекст, не доказательство (FCT-401).
                effective = EVIDENCE_ROLE_BACKGROUND
            # R05-FC (FC-03): сообщение о предъявленном обвинении/позиции
            # следствия подтверждает факт обвинения, но само по себе не
            # доказывает вину. Для тезиса-утверждения о виновности такая
            # публикация — квалификация/косвенное, не supports.
            accusation_only = (
                effective == EVIDENCE_ROLE_SUPPORTS
                and bool(_GUILT_CLAIM_RE.search(claim_low))
                and not bool(_ACQUITTAL_CLAIM_RE.search(claim_low))
                and _ACCUSATION_REPORT_RE.search(body_low)
                and not _ACCUSATION_REPORT_RE.search(claim_low)
                and not _CONVICTION_RE.search(body_low))
            if accusation_only:
                effective = EVIDENCE_ROLE_QUALIFIES
            conflict_years = False
            if year_conflict and effective in (EVIDENCE_ROLE_SUPPORTS,
                                               EVIDENCE_ROLE_CONTRADICTS):
                # FCT-192 (U1): пассаж о другом годе квалифицирует тезис,
                # а не подтверждает/опровергает его (strength → indirect).
                effective = EVIDENCE_ROLE_QUALIFIES
                conflict_years = True
            basis = _basis(effective)
            if accusation_only:
                basis = basis + ("accusation_report_only",)
            if conflict_years:
                basis = basis + ("time:year_conflict",)
            return ClaimRelevance(role=effective,
                                  score=len(matched) + number_hits,
                                  word_hits=word_hits, number_hits=number_hits,
                                  entity_hit=entity_hit, opposite=opposite,
                                  number_mismatch=mismatch,
                                  basis=basis,
                                  topic_miss=topic_miss, anchor=anchor_hit,
                                  quoted_hit=bool(quoted_fragment),
                                  causal_link=causal_link)

        if topic_miss:
            return _result(EVIDENCE_ROLE_IRRELEVANT)

        if claim_numbers:
            if number_hits and units_ok:
                if word_hits >= 1 or entity_hit:
                    if causal_missing and not opposite:
                        return _result(EVIDENCE_ROLE_QUALIFIES)
                    return _result(EVIDENCE_ROLE_CONTRADICTS if opposite
                                   else EVIDENCE_ROLE_SUPPORTS)
                # совпало только число — совпадение, а не доказательство
                return _result(EVIDENCE_ROLE_BACKGROUND)
            if number_hits and units_conflict:
                # то же число, но другая единица/масштаб/валюта — расхождение
                return _result(EVIDENCE_ROLE_QUALIFIES, mismatch=True)
            if entity_hit or word_hits >= 2:
                # событие/тема те же, но заявленного числа в источнике нет:
                # либо другой период/методология (не подтверждение), либо
                # другое число С ТОЙ ЖЕ единицей — расхождение оценок.
                numbers_differ = bool(body_numbers) and bool(
                    claim_classes & body_classes)
                return _result(EVIDENCE_ROLE_QUALIFIES,
                               mismatch=numbers_differ and not opposite)
            if word_hits == 1 or entity_hit:
                return _result(EVIDENCE_ROLE_BACKGROUND)
            return _result(EVIDENCE_ROLE_IRRELEVANT)
        if entity_hit and (word_hits >= 1 or opposite):
            if causal_missing and not opposite:
                return _result(EVIDENCE_ROLE_QUALIFIES)
            return _result(EVIDENCE_ROLE_CONTRADICTS if opposite
                           else EVIDENCE_ROLE_SUPPORTS)
        if word_hits >= 2:
            if causal_missing and not opposite:
                return _result(EVIDENCE_ROLE_QUALIFIES)
            return _result(EVIDENCE_ROLE_CONTRADICTS if opposite
                           else EVIDENCE_ROLE_SUPPORTS)
        if word_hits == 1 or entity_hit:
            return _result(EVIDENCE_ROLE_BACKGROUND)
        return _result(EVIDENCE_ROLE_IRRELEVANT)
    except Exception:      # pragma: no cover — оценка не рвёт контур
        logger.debug("[search_aggregator] claim relevance failed", exc_info=True)
        return ClaimRelevance(role=EVIDENCE_ROLE_IRRELEVANT)


_PRIMARY_HOST_RE = re.compile(r"\.(?:gov(?:\.[a-z]{2})?|edu|mil)(?:/|:|$)",
                              re.IGNORECASE)
_RESEARCH_HOST_RE = re.compile(
    r"(pubmed|ncbi\.nlm|doi\.org|arxiv\.org|medrxiv|biorxiv|jstor\.org|"
    r"nature\.com|science\.org|sciencedirect|springer\.com|wiley\.com|"
    r"oup\.com|thelancet|bmj\.com|nejm\.org|jamanetwork|cell\.com|"
    r"plos\.org|frontiersin|mdpi\.com|tandfonline|scielo|elibrary\.ru|"
    r"cyberleninka|e-library)", re.IGNORECASE)
_RESEARCH_PATH_RE = re.compile(
    r"/(?:doi|pmc|pubmed|abstract|articles?/|paper|records?)/", re.IGNORECASE)
_REFERENCE_HOST_RE = re.compile(
    r"(wikipedia\.org|britannica\.com|academic\.ru|encyclopedia)", re.IGNORECASE)


def classify_source_kind(url: str) -> str:
    """Тип источника по лёгким признакам домена/структуры (§3.4, без LLM):
    primary (официальные gov/edu/mil) | research (журналы/препринты/DOI) |
    reference (энциклопедии/справочники) | secondary (пересказ, дефолт).
    Классифицируется ДОСТУПНОСТЬ источника, не истинность утверждений."""
    low = str(url or "").lower()
    if not low.startswith(("http://", "https://")):
        return "secondary"
    # research раньше primary: pubmed.ncbi.nlm.nih.gov — индекс
    # исследований, хотя домен формально gov
    if _RESEARCH_HOST_RE.search(low) or _RESEARCH_PATH_RE.search(low):
        return "research"
    if _PRIMARY_HOST_RE.search(low):
        return "primary"
    if _REFERENCE_HOST_RE.search(low):
        return "reference"
    return "secondary"


# ── FCT-023 (S4 U1, D2): тип публикации — ОТДЕЛЬНАЯ ось ClaimEvidence ──────
# `source_kind` (4 значения) не расширяется: это доступность/официальность
# источника. `publication_kind` различает ФОРМУ публикации (статья/препринт/
# пресс-релиз/пересказ/интерпретация). Детерминированно по метаданным URL
# (host/path), без новых запросов и без LLM; значение по умолчанию — unknown.
PUBLICATION_PREPRINT = "preprint"
PUBLICATION_PRESS_RELEASE = "press_release"
PUBLICATION_JOURNAL = "journal_article"
PUBLICATION_SECONDARY = "secondary_report"
PUBLICATION_INTERPRETATION = "interpretation"
PUBLICATION_KIND_UNKNOWN = "unknown"
PUBLICATION_KINDS = (PUBLICATION_PREPRINT, PUBLICATION_PRESS_RELEASE,
                     PUBLICATION_JOURNAL, PUBLICATION_SECONDARY,
                     PUBLICATION_INTERPRETATION, PUBLICATION_KIND_UNKNOWN)
#: Значения, которые НЕ могут быть прямым подтверждением факта: пресс-релиз
#: (вторичная упаковка чужого заявления) и авторская интерпретация.
PUBLICATION_NON_DIRECT_KINDS = frozenset({PUBLICATION_PRESS_RELEASE,
                                          PUBLICATION_INTERPRETATION})

_PREPRINT_HOST_RE = re.compile(
    r"(arxiv\.org|medrxiv\.org|biorxiv\.org|ssrn\.com|researchsquare\.com|"
    r"preprints\.org|chemrxiv\.org|techrxiv\.org|osf\.io/preprints)",
    re.IGNORECASE)
_JOURNAL_HOST_RE = re.compile(
    r"(doi\.org|pubmed\.ncbi\.nlm\.nih\.gov|ncbi\.nlm\.nih\.gov|"
    r"nature\.com|science\.org|cell\.com|sciencedirect\.com|"
    r"link\.springer\.com|onlinelibrary\.wiley\.com|tandfonline\.com|"
    r"sagepub\.com|jamanetwork\.com|nejm\.org|bmj\.com|thelancet\.com|"
    r"journals\.plos\.org|frontiersin\.org|mdpi\.com|"
    r"academic\.oup\.com|cambridge\.org/core|jstor\.org)",
    re.IGNORECASE)
_JOURNAL_PATH_RE = re.compile(
    r"/(?:doi|pmc|pubmed|abstract|full|pdf|records?|"
    r"content/[^/]+/)/", re.IGNORECASE)
_PRESS_HOST_RE = re.compile(
    r"(eurekalert\.org|prnewswire\.com|businesswire\.com|globenewswire\.com|"
    r"newswise\.com|prweb\.com|pressrelease|newsroom\.)",
    re.IGNORECASE)
_PRESS_PATH_RE = re.compile(
    r"/(?:press[-_]?releases?|newsroom|media[-_]?releases?)",
    re.IGNORECASE)
_INTERPRETATION_PATH_RE = re.compile(
    r"/(?:opinion|opinions|commentary|editorial|viewpoint|analysis|blog)"
    r"(?:/|$|\?)", re.IGNORECASE)


def classify_publication_kind(url: str) -> tuple[str, str]:
    """(publication_kind, basis) — ФОРМА публикации по метаданным URL.

    Порядок: препринт → интерпретация (path) → журнальная статья → пресс-релиз
    → вторичный пересказ (http-страница) → unknown (нет URL/не http).
    Только host/path: смысл текста не угадывается (owner §2.2), LLM/сеть не
    используются. ``basis`` — короткая метка совпавшего признака для
    диагностики (без текстов и секретов)."""
    low = str(url or "").strip().lower()
    if not low.startswith(("http://", "https://")):
        return PUBLICATION_KIND_UNKNOWN, "no_url"
    if _PREPRINT_HOST_RE.search(low):
        return PUBLICATION_PREPRINT, "host:preprint"
    if _INTERPRETATION_PATH_RE.search(low):
        return PUBLICATION_INTERPRETATION, "path:interpretation"
    if _JOURNAL_HOST_RE.search(low):
        return PUBLICATION_JOURNAL, "host:journal"
    if _JOURNAL_PATH_RE.search(low):
        return PUBLICATION_JOURNAL, "path:journal"
    if _PRESS_HOST_RE.search(low):
        return PUBLICATION_PRESS_RELEASE, "host:press_release"
    if _PRESS_PATH_RE.search(low):
        return PUBLICATION_PRESS_RELEASE, "path:press_release"
    return PUBLICATION_SECONDARY, "default:secondary_report"



class SearchAggregator:
    """Single search orchestrator over internal provider adapters.

    Typed production path: :meth:`search_batch(SearchRequest) -> SearchBatch`.
    :meth:`search()` is the deprecated text wrapper over the same typed
    discovery path (kept for compatibility tests/legacy callers only).
    """

    #: Network-hygiene circuit breaker (real transport failure protection;
    #: recovery is automatic: after open_until expires the next call is
    #: half-open and success resets the state).
    CIRCUIT_FAILURE_THRESHOLD = 3
    CIRCUIT_BASE_BACKOFF_SECONDS = 30.0
    CIRCUIT_MAX_BACKOFF_SECONDS = 300.0

    def __init__(
        self,
        tavily_api_key: str | None = None,
        exa_api_key: str | None = None,
        tavily_timeout: float = 5.0,      # ТЗ: таймаут >5с → фолбек (D105)
        exa_timeout: float = 10.0,        # Exa медленнее (живой краулинг)
        ddg_timeout: float = 15.0,
        max_results: int | None = None,
        *,
        langsearch_api_key: str | None = None,
        diffbot_token: str | None = None,
        adapters: dict | None = None,
        strategy_config=None,
        ranking_config=None,
    ) -> None:
        # Explicit constructor overrides (tests/manual injection only) are
        # never cached secrets in production: live hot config still wins per
        # call via ``_resolve_key``.
        self._tavily_api_key = tavily_api_key
        self._exa_api_key = exa_api_key
        self._langsearch_api_key = langsearch_api_key
        self._diffbot_token = diffbot_token
        self._tavily_timeout = float(tavily_timeout)
        self._exa_timeout = float(exa_timeout)
        self._ddg_timeout = float(ddg_timeout)
        self._max_results = max_results
        self._client: httpx.AsyncClient | None = None
        self._strategy_config = strategy_config
        self._ranking_config = ranking_config
        self._provider_state: dict[str, dict] = {}
        from services.search_providers import build_adapters
        if adapters is not None:
            self._adapters = dict(adapters)
        else:
            self._adapters = build_adapters(
                client_provider=self._get_client,
                key_resolver=self._resolve_key,
                overrides={},
                timeout_overrides={
                    "tavily": self._tavily_timeout,
                    "exa": self._exa_timeout,
                    "ddgs": self._ddg_timeout,
                },
                ddgs_factory=lambda: globals().get("DDGS"),
            )
            # Explicit injected constructor keys are resolved per call by
            # ``_resolve_key`` (which yields to live hot config); adapters do
            # not keep a second cached copy.

    # ── key/timeout resolution (per call, hot config → env fallback) ─────

    def _resolve_key(self, pg_key: str) -> str:
        mapping = {
            "keys.tavily_api_key": ("_tavily_api_key", "TAVILY_API_KEY"),
            "keys.exa_api_key": ("_exa_api_key", "EXA_API_KEY"),
            "keys.langsearch_api_key": ("_langsearch_api_key",
                                        "LANGSEARCH_API_KEY"),
            "keys.diffbot_token": ("_diffbot_token", "DIFFBOT_TOKEN"),
        }
        attr, env_name = mapping.get(pg_key, ("", ""))
        explicit = getattr(self, attr, None) if attr else None
        if explicit is None:
            fallback = str(getattr(settings, env_name, "") or "")
        else:
            fallback = str(explicit)
        try:
            value = hot.get(pg_key, fallback)
        except Exception:
            value = fallback
        if value is None:
            value = ""
        value = str(value).strip()
        if not value and explicit is not None:
            value = str(explicit).strip()
        return value

    def _current_strategy_config(self):
        if self._strategy_config is not None:
            return self._strategy_config
        from services.search_strategy import load_strategy_config
        return load_strategy_config()

    def _current_ranking_config(self):
        if self._ranking_config is not None:
            return self._ranking_config
        from services.search_ranking import load_ranking_config
        return load_ranking_config()

    # ── lifecycle ────────────────────────────────────────────────────────

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient()
        return self._client

    async def close(self) -> None:
        if self._adapters:
            for adapter in self._adapters.values():
                try:
                    await adapter.close()
                except Exception:
                    pass
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def log_config(self) -> None:
        if not self._resolve_key("keys.tavily_api_key"):
            logger.warning("Tavily level disabled: TAVILY_API_KEY is empty")
        if not self._resolve_key("keys.exa_api_key"):
            logger.warning("Exa level disabled: EXA_API_KEY is empty")
        if not self._resolve_key("keys.langsearch_api_key"):
            logger.info("LangSearch adapter not_configured: LANGSEARCH_API_KEY is empty")
        if not self._resolve_key("keys.diffbot_token"):
            logger.info("Diffbot adapter not_configured: DIFFBOT_TOKEN is empty")

    # ── provider health / runtime snapshots ────────────────────────────

    def _provider_state_entry(self, provider_id: str) -> dict:
        return self._provider_state.setdefault(provider_id, {
            "retry_after_until": 0.0,
            "open_until": 0.0,
            "consecutive_failures": 0,
        })

    def _blocked_seconds(self, provider_id: str, now: float) -> float:
        state = self._provider_state.get(provider_id)
        if not state:
            return 0.0
        until = max(float(state.get("retry_after_until", 0.0) or 0.0),
                    float(state.get("open_until", 0.0) or 0.0))
        return max(0.0, until - now)

    def _record_health(self, provider_id: str, outcome) -> None:
        state = self._provider_state_entry(provider_id)
        status = str(getattr(outcome, "status", "") or "")
        now = time.time()
        if status in ("ok", "empty"):
            state["consecutive_failures"] = 0
            state["open_until"] = 0.0
            return
        if status == "rate_limited":
            retry = getattr(outcome, "retry_after_seconds", None)
            if retry is not None and float(retry) > 0:
                state["retry_after_until"] = max(
                    float(state.get("retry_after_until", 0.0)),
                    now + float(retry))
            return
        if status in ("timeout", "network_error", "unavailable", "bad_payload"):
            state["consecutive_failures"] = int(
                state.get("consecutive_failures", 0)) + 1
            failures = state["consecutive_failures"]
            if failures >= self.CIRCUIT_FAILURE_THRESHOLD:
                exponent = min(failures - self.CIRCUIT_FAILURE_THRESHOLD, 6)
                backoff = min(
                    self.CIRCUIT_MAX_BACKOFF_SECONDS,
                    self.CIRCUIT_BASE_BACKOFF_SECONDS * (2 ** exponent))
                state["open_until"] = now + backoff

    def _provider_health_scores(self) -> dict[str, float]:
        now = time.time()
        out: dict[str, float] = {}
        for pid, adapter in self._adapters.items():
            if not adapter.is_configured():
                out[pid] = 0.0
                continue
            if self._blocked_seconds(pid, now) > 0:
                out[pid] = 0.0
                continue
            state = self._provider_state.get(pid) or {}
            failures = int(state.get("consecutive_failures", 0) or 0)
            out[pid] = max(0.0, 1.0 - 0.15 * failures)
        return out

    def _provider_runtimes(self, now: float | None = None):
        from services.search_strategy import ProviderRuntime
        moment = time.time() if now is None else float(now)
        runtimes = []
        for pid, adapter in self._adapters.items():
            configured = bool(adapter.is_configured())
            if not configured and getattr(adapter, "requires_key", False):
                logger.info(
                    "SearchAggregator: level skipped (no api key) | provider=%s",
                    pid)
            blocked = self._blocked_seconds(pid, moment)
            runtimes.append(ProviderRuntime(
                provider_id=pid,
                index_identity=str(getattr(adapter, "index_identity", "unknown")
                                   or "unknown"),
                capabilities=frozenset(
                    getattr(adapter, "capabilities", ()) or ("general",)),
                requires_key=bool(getattr(adapter, "requires_key", False)),
                configured=configured,
                available=bool(configured and blocked <= 0.0),
                quota_exhausted=False,
                retry_after_seconds=(blocked if blocked > 0 else None),
                free_mode=bool(getattr(adapter, "free_mode", True)),
            ))
        return runtimes

    # ── typed production discovery path ────────────────────────────────

    async def search_batch(
        self,
        request: SearchRequest,
        *,
        trace: dict | None = None,
        candidates_limit: int | None = None,
        cancel_check=None,
    ) -> SearchBatch:
        """Run adaptive discovery and return a complete typed batch.

        Never raises on provider failures; partial provider success is always
        preserved in ``hits``/``merged_hits``/``ranked_hits`` with an honest
        ``stop_reason`` and outcomes.
        """
        import uuid
        from services.search_strategy import (
            canonical_variant_key,
            capacity_exhausted,
            deadline_remaining,
            initial_variants,
            next_wave,
            round_outcome_decision,
            select_providers,
        )
        from services.search_hits import (
            SearchBatch, SearchRound, compute_coverage, compute_novelty,
            count_independent_confirmations, merge_hits, soft_cluster_hits,
            ProviderOutcome,
        )
        from services.search_ranking import fuse_and_rank

        now = time.time()
        queried_at = int(now)
        batch_id = "sb_" + uuid.uuid4().hex[:16]
        request_id = str(request.request_id or "")
        limitations: list[str] = []
        outcomes_all: list[ProviderOutcome] = []
        rounds: list[SearchRound] = []
        raw_hits_all: list[SearchHit] = []
        selected_trace: dict = {}
        observed_chars = 0

        def _finish(stop_reason: str) -> SearchBatch:
            merged = merge_hits(tuple(raw_hits_all), query=request.query)
            clustered_hits, clusters = soft_cluster_hits(merged)
            independent = count_independent_confirmations(clusters, merged)
            coverage = compute_coverage(
                request, clustered_hits,
                evidence_basis="snippet" if clustered_hits else "none",
                primary_source_read=False,
                independent_confirmations=independent)
            ranking_cfg = self._current_ranking_config()
            ranked = fuse_and_rank(
                clustered_hits or merged, request=request,
                config=ranking_cfg,
                provider_health=self._provider_health_scores(), now=now)
            candidates_meta: dict = {
                "candidates_limit": None,
                "candidates_total": len(ranked),
                "candidates_kept": len(ranked),
                "candidates_remainder": 0,
            }
            if candidates_limit is not None:
                try:
                    limit_value = int(candidates_limit)
                except (TypeError, ValueError):
                    limit_value = 0
                if limit_value > 0 and len(ranked) > limit_value:
                    candidates_meta.update({
                        "candidates_limit": limit_value,
                        "candidates_kept": limit_value,
                        "candidates_remainder": len(ranked) - limit_value,
                    })
                    limitations.append(
                        f"candidates_limit_applied:{limit_value}"
                        f" (of {len(ranked)})")
                    ranked = ranked[:limit_value]
                elif limit_value > 0:
                    candidates_meta["candidates_limit"] = limit_value
            else:
                candidates_meta["candidates_limit"] = None
            # Final novelty relative to the last round's progress (or empty).
            final_novelty = rounds[-1].progress if rounds else compute_novelty()
            usage = {
                "provider_calls": sum(
                    1 for o in outcomes_all
                    if o.status not in ("skipped",)),
                "rounds": len(rounds),
                "provider_statuses": {
                    o.provider: o.status for o in outcomes_all},
                "selected_indexes": list(
                    dict.fromkeys(o.index_identity for o in outcomes_all
                                  if o.index_identity not in ("", "unknown"))),
                "strategy": selected_trace,
                **candidates_meta,
            }
            batch = SearchBatch(
                batch_id=batch_id,
                request_id=request_id,
                route=request.route,
                intent_class=request.intent_class,
                queried_at=queried_at,
                rounds=tuple(rounds),
                outcomes=tuple(outcomes_all),
                hits=tuple(raw_hits_all),
                merged_hits=merged,
                ranked_hits=ranked,
                clusters=clusters,
                coverage=coverage,
                novelty=final_novelty,
                stop_reason=stop_reason,  # type: ignore[arg-type]
                limitations=tuple(dict.fromkeys(
                    str(x) for x in limitations if str(x))),
                usage=usage,
            )
            if trace is not None:
                attempts = []
                for o in outcomes_all:
                    attempts.append({
                        "provider": o.provider,
                        "outcome": (
                            "ok" if o.status == "ok"
                            else "empty" if o.status == "empty"
                            else "error"),
                        "reason": (
                            "ok" if o.status == "ok"
                            else "empty_results" if o.status == "empty"
                            else "rate_limit" if o.status == "rate_limited"
                            else "timeout" if o.status == "timeout"
                            else "provider_error"),
                        "latency_ms": o.latency_ms,
                        "status": o.status,
                        "result_count": o.result_count,
                        "retry_after_seconds": o.retry_after_seconds,
                    })
                trace["attempts"] = attempts
                trace["levels"] = [f"{o.provider}:{o.status}"
                                   for o in outcomes_all]
                trace["provider"] = (ranked[0].provider if ranked else "")
                trace["reason"] = (
                    "budget" if stop_reason in ("deadline", "capacity")
                    else "rate_limit" if stop_reason in ("retry_after", "quota")
                    else stop_reason)
                if stop_reason in ("deadline", "capacity") and not attempts:
                    trace.setdefault("budget_skips", []).append(
                        {"provider": "", "reason": "budget"})
                trace["selected_indexes"] = usage["selected_indexes"]
                trace["rounds"] = len(rounds)
                trace["stop_reason"] = stop_reason
                trace["limitations"] = list(batch.limitations)
                trace["strategy"] = selected_trace
            return batch

        # Forbidden / memory-only / empty queries never touch providers.
        if request.user_forbidden or str(request.intent_class) == "chat_memory":
            limitations.append("user_forbidden")
            return _finish("user_forbidden")
        if not str(request.query or "").strip():
            limitations.append("empty_query")
            return _finish("no_new_hits")

        variants = initial_variants(request)
        if not variants:
            limitations.append("empty_query")
            return _finish("no_new_hits")
        attempted_keys: set[tuple] = {
            canonical_variant_key(v) for v in variants}
        strategy_cfg = self._current_strategy_config()
        runtimes = self._provider_runtimes(now)
        provider_ids, selected_trace = select_providers(
            request, runtimes, strategy_cfg)
        _providers_by_id = {r.provider_id: r for r in runtimes}
        if not provider_ids:
            configured = [r for r in runtimes if r.configured]
            if not configured:
                limitations.append("no_provider_configured")
                return _finish("no_provider_configured")
            blocked = [r for r in configured if not r.available]
            if blocked:
                synthetic = []
                for r in blocked:
                    synthetic.append(ProviderOutcome(
                        provider=r.provider_id,
                        index_identity=r.index_identity,
                        status="rate_limited",
                        latency_ms=0, result_count=0,
                        retry_after_seconds=r.retry_after_seconds,
                        error_code="retry_after_cooldown",
                        round_index=0,
                    ))
                outcomes_all.extend(synthetic)
                rounds.append(SearchRound(
                    round_index=0, variants=variants,
                    outcomes=tuple(synthetic), progress=compute_novelty(),
                    started_at=int(now), finished_at=int(now)))
                decision = round_outcome_decision(
                    tuple(synthetic), total_hits=0,
                    total_raw_hits_this_round=0,
                    deadline_remaining=deadline_remaining(request.deadline))
                reason = decision.reason if decision else "all_unavailable"
                if decision and decision.detail:
                    limitations.append(decision.detail)
                return _finish(reason)
            limitations.append("no_provider_selected")
            return _finish("no_provider_configured")

        seen_urls: set[str] = set()
        seen_clusters: set[str] = set()
        seen_aspects: set[str] = set()
        seen_claims: set[str] = set()
        stop_reason: str | None = None
        pending_variants = variants
        current_provider_ids = list(provider_ids)
        round_index = 0
        fallback_order = [
            pid for pid in self._adapters
            if pid not in current_provider_ids
            and _providers_by_id.get(pid) is not None
            and _providers_by_id[pid].configured
            and _providers_by_id[pid].available
        ]
        runtimes_now = list(runtimes)

        while pending_variants and stop_reason is None:
            if callable(cancel_check) and cancel_check():
                stop_reason = "needs_followup"
                limitations.append("cancelled")
                break
            if request.deadline is not None and request.deadline.expired(
                    time.time()):
                stop_reason = "deadline"
                limitations.append("deadline")
                break
            if capacity_exhausted(request, observed_chars):
                stop_reason = "capacity"
                limitations.append("capacity")
                break
            round_started = int(time.time())
            outcomes_round: list[ProviderOutcome] = []
            round_hits: list[SearchHit] = []
            tried_this_wave: set[str] = set()
            wave_queue = list(current_provider_ids)
            wave_index = 0
            wave_has_hit = False
            while wave_index < len(wave_queue):
                pid = wave_queue[wave_index]
                wave_index += 1
                if pid in tried_this_wave:
                    continue
                adapter = self._adapters.get(pid)
                if adapter is None:
                    continue
                blocked = self._blocked_seconds(pid, time.time())
                if blocked > 0.0:
                    outcomes_round.append(ProviderOutcome(
                        provider=pid,
                        index_identity=str(getattr(
                            adapter, "index_identity", "unknown") or "unknown"),
                        status="rate_limited",
                        latency_ms=0, result_count=0,
                        retry_after_seconds=blocked,
                        error_code="retry_after_cooldown",
                        round_index=round_index,
                    ))
                    continue
                tried_this_wave.add(pid)
                for variant in pending_variants:
                    if callable(cancel_check) and cancel_check():
                        limitations.append("cancelled")
                        break
                    if request.deadline is not None and \
                            request.deadline.expired(time.time()):
                        outcomes_round.append(ProviderOutcome(
                            provider=pid,
                            index_identity=str(getattr(
                                adapter, "index_identity", "unknown") or
                                "unknown"),
                            status="timeout", latency_ms=0, result_count=0,
                            error_code="deadline", round_index=round_index,
                        ))
                        break
                    try:
                        outcome, hits = await adapter.search(variant, request)
                    except Exception as exc:  # defensive: adapter contract
                        from services.search_providers.base import (
                            outcome_from_exception)
                        outcome = outcome_from_exception(
                            provider=pid,
                            index_identity=str(getattr(
                                adapter, "index_identity", "unknown") or
                                "unknown"),
                            exc=exc, latency_ms=0,
                            round_index=round_index)
                        hits = ()
                    outcome = dataclasses.replace(
                        outcome, round_index=round_index)
                    annotated: list[SearchHit] = []
                    for hit in hits:
                        signals = dict(hit.quality_signals or {})
                        changed = False
                        if variant.purpose == "refine" and \
                                hit.canonical_url and \
                                hit.canonical_url not in seen_urls:
                            if variant.aspect_ids:
                                existing = set(
                                    signals.get("aspect_ids") or ())
                                existing.update(variant.aspect_ids)
                                signals["aspect_ids"] = tuple(sorted(existing))
                                changed = True
                            if variant.claim_ids:
                                existing_c = set(
                                    signals.get("claim_ids") or ())
                                existing_c.update(variant.claim_ids)
                                signals["claim_ids"] = tuple(sorted(existing_c))
                                changed = True
                        if changed:
                            hit = dataclasses.replace(
                                hit, quality_signals=signals)
                        annotated.append(hit)
                    hits = tuple(annotated)
                    outcomes_round.append(outcome)
                    round_hits.extend(hits)
                    observed_chars += sum(len(h.snippet or "") for h in hits)
                    if hits:
                        wave_has_hit = True
                    self._record_health(pid, outcome)
                    if outcome.status in ("unauthorized", "forbidden",
                                          "not_configured"):
                        fallback_order = [x for x in fallback_order
                                          if x != pid]
                # Fallback for a wave that has yielded no hits yet: try the
                # next available unselected provider (no fixed cap; stops as
                # soon as useful hits appear or providers are exhausted).
                if not wave_has_hit:
                    for cand in list(fallback_order):
                        if cand in tried_this_wave or cand in wave_queue:
                            continue
                        cand_rt = next(
                            (r for r in runtimes_now
                             if r.provider_id == cand), None)
                        if cand_rt is None or not cand_rt.configured:
                            continue
                        if self._blocked_seconds(cand, time.time()) > 0:
                            continue
                        wave_queue.append(cand)
                        break
            round_finished = int(time.time())
            raw_hits_all.extend(round_hits)

            merged_round = merge_hits(tuple(raw_hits_all), query=request.query)
            clustered_round, clusters_round = soft_cluster_hits(merged_round)
            independent_round = count_independent_confirmations(
                clusters_round, merged_round)
            coverage = compute_coverage(
                request, clustered_round,
                evidence_basis="snippet" if clustered_round else "none",
                primary_source_read=False,
                independent_confirmations=independent_round)
            new_aspects = tuple(
                a for a in coverage.covered_aspect_ids
                if a not in seen_aspects)
            new_claims = tuple(
                c for c in coverage.covered_claim_ids
                if c not in seen_claims)
            novelty = compute_novelty(
                previous_canonical_urls=seen_urls,
                previous_clusters=seen_clusters,
                previous_aspects=seen_aspects,
                previous_claims=seen_claims,
                new_hits=tuple(round_hits),
                new_aspects=new_aspects,
                new_claims=new_claims,
            )
            rounds.append(SearchRound(
                round_index=round_index,
                variants=tuple(pending_variants),
                outcomes=tuple(outcomes_round),
                progress=novelty,
                started_at=round_started,
                finished_at=round_finished,
            ))
            outcomes_all.extend(outcomes_round)
            for h in round_hits:
                if h.canonical_url:
                    seen_urls.add(h.canonical_url)
                if h.document_cluster_id:
                    seen_clusters.add(h.document_cluster_id)
            seen_aspects.update(coverage.covered_aspect_ids)
            seen_claims.update(coverage.covered_claim_ids)
            for o in outcomes_round:
                if o.status not in ("ok", "empty") and o.error_code:
                    limitations.append(f"{o.provider}:{o.status}:{o.error_code}")

            decision = round_outcome_decision(
                tuple(outcomes_round),
                total_hits=len(merged_round),
                total_raw_hits_this_round=len(round_hits),
                novelty=novelty,
                had_previous_hits=bool(round_index > 0),
                deadline_remaining=deadline_remaining(request.deadline),
            )
            if decision is not None:
                stop_reason = decision.reason
                if decision.detail:
                    limitations.append(decision.detail)
                break
            if not novelty.is_progress:
                if (request.expected_aspects or request.claim_ids) and \
                        not round_hits:
                    stop_reason = "no_coverage_gain"
                else:
                    stop_reason = "no_new_hits"
                limitations.append(novelty.reason)
                break
            if capacity_exhausted(request, observed_chars):
                stop_reason = "capacity"
                limitations.append("capacity")
                break
            if request.deadline is not None and request.deadline.expired(
                    time.time()):
                stop_reason = "deadline"
                limitations.append("deadline")
                break

            current_runtimes = self._provider_runtimes()
            runtimes_now = list(current_runtimes)
            batch_stub = SearchBatch(
                batch_id=batch_id, request_id=request_id,
                route=request.route, intent_class=request.intent_class,
                queried_at=queried_at, rounds=tuple(rounds),
                outcomes=tuple(outcomes_all), hits=tuple(raw_hits_all),
                merged_hits=merged_round, ranked_hits=merged_round,
                clusters=clusters_round, coverage=coverage,
                novelty=novelty, stop_reason="needs_followup",
            )
            plan = next_wave(
                request, batch_stub,
                attempted_keys=attempted_keys,
                round_index=round_index + 1,
                coverage=coverage,
                providers=current_runtimes,
                config=strategy_cfg,
            )
            if plan is None:
                if merged_round:
                    stop_reason = "needs_followup"
                elif request.expected_aspects or request.claim_ids:
                    stop_reason = "no_coverage_gain"
                else:
                    stop_reason = "no_new_hits"
                break
            pending_variants = plan.variants
            current_provider_ids = list(plan.provider_ids or provider_ids)
            round_index += 1

        if stop_reason is None:
            stop_reason = "needs_followup" if raw_hits_all else "no_new_hits"
        return _finish(stop_reason)

    # ── deprecated text compatibility wrapper ──────────────────────────

    def _has_legacy_engine_hooks(self) -> bool:
        """True only for legacy callers/subclasses overriding the old raw
        engine methods (``_search_tavily``/``_search_exa``/``_search_ddg``).

        Used solely by the deprecated text wrapper/FC compatibility path; the
        typed production path always uses provider adapters.
        """
        own = getattr(self, "__dict__", {})
        for name in ("_search_tavily", "_search_exa", "_search_ddg"):
            if name in own:
                return True
            cls_attr = getattr(type(self), name, None)
            base_attr = getattr(SearchAggregator, name, None)
            if cls_attr is not None and cls_attr is not base_attr:
                return True
        return False

    async def _legacy_adapter_text(self, provider_id: str, query: str,
                                   timeout_budget: float | None = None
                                   ) -> str:
        adapter = self._adapters.get(provider_id)
        if adapter is None:
            raise RuntimeError(f"{provider_id}: adapter absent")
        request = SearchRequest(
            route="manual_test", query=str(query or ""),
            deadline=(Deadline(deadline_at=time.time() + float(timeout_budget),
                               source="caller", hard=False)
                      if timeout_budget is not None else None))
        outcome, hits = await adapter.search(
            QueryVariant(text=str(query or "")), request)
        if outcome.status == "ok" and hits:
            return self._format_hit_objects(hits)
        if outcome.status == "empty":
            raise ValueError(f"{provider_id}: empty results")
        if outcome.status == "timeout":
            raise httpx.TimeoutException(
                f"{provider_id}: timeout", request=None)
        raise RuntimeError(
            f"{provider_id}: {outcome.error_code or outcome.status}")

    async def _search_tavily(self, query: str,
                             timeout_budget: float | None = None) -> str:
        return await self._legacy_adapter_text(
            "tavily", query, timeout_budget)

    async def _search_exa(self, query: str,
                          timeout_budget: float | None = None) -> str:
        return await self._legacy_adapter_text("exa", query, timeout_budget)

    async def _search_ddg(self, query: str,
                          timeout_budget: float | None = None) -> str:
        return await self._legacy_adapter_text("ddgs", query, timeout_budget)

    async def _legacy_cascade_search(self, query: str,
                                     timeout_budget: float | None = None,
                                     trace: dict | None = None) -> str:
        started_budget = time.monotonic()
        reasons: list[str] = []
        attempts: list[dict] = []
        if trace is not None:
            trace["attempts"] = attempts
        levels = (
            ("tavily", self._search_tavily,
             self._resolve_key("keys.tavily_api_key")),
            ("exa", self._search_exa,
             self._resolve_key("keys.exa_api_key")),
            ("ddg", self._search_ddg, None),
        )
        for name, fn, key in levels:
            if key is not None and not str(key).strip():
                continue
            left = None
            if timeout_budget is not None:
                left = float(timeout_budget) - (
                    time.monotonic() - started_budget)
                if left <= 0.2:
                    if trace is not None:
                        trace.update({
                            "provider": "", "reason": "budget",
                            "levels": list(reasons), "attempts": attempts,
                            "budget_skips": [{"provider": name,
                                              "reason": "budget"}]})
                    raise AllSearchEnginesFailedException(
                        f"search budget exhausted | query={query!r}",
                        reason="budget")
            started = time.monotonic()
            try:
                if left is not None and _accepts_budget_name(fn):
                    text = await fn(query, timeout_budget=left)
                else:
                    text = await fn(query)
                if not str(text or "").strip():
                    raise ValueError("empty result")
                latency = (time.monotonic() - started) * 1000.0
                attempts.append({
                    "provider": name, "outcome": "ok", "reason": "ok",
                    "latency_ms": round(latency, 1)})
                if trace is not None:
                    trace.update({
                        "provider": name, "reason": "ok",
                        "latency_ms": round(latency, 1),
                        "levels": list(reasons) + [f"{name}:ok"],
                        "attempts": attempts})
                return str(text)
            except Exception as exc:
                cause = level_failure_reason(exc)
                reasons.append(cause)
                attempts.append({
                    "provider": name,
                    "outcome": ("empty" if cause == "empty_results"
                                else "irrelevant"
                                if cause == "irrelevant_results"
                                else "error"),
                    "reason": cause,
                    "latency_ms": round(
                        (time.monotonic() - started) * 1000.0, 1)})
                if trace is not None:
                    trace.update({
                        "provider": name, "reason": cause,
                        "levels": list(reasons), "attempts": attempts})
        if trace is not None:
            trace.update({"provider": "", "reason": "provider_error",
                          "levels": list(reasons), "attempts": attempts})
        raise AllSearchEnginesFailedException(
            f"all search engines failed | query={query!r}",
            reason=_most_informative_reason(reasons))

    async def search(self, query: str, max_symbols: int | None = None,
                     relevance_terms: list[str] | None = None,
                     timeout_budget: float | None = None,
                     trace: dict | None = None) -> str:
        """DEPRECATED text wrapper over ``search_batch``.

        ``max_symbols``/``relevance_terms`` are accepted only for legacy
        call-signature compatibility; they never cut discovery results and do
        not decide semantic relevance.  Production call sites use
        ``search_batch``.  Legacy subclasses/instance hooks overriding the old
        raw engine methods get the old cascade ordering for compatibility.
        """
        if self._has_legacy_engine_hooks():
            return await self._legacy_cascade_search(
                query, timeout_budget=timeout_budget, trace=trace)
        request = SearchRequest(
            route="manual_test",
            query=str(query or ""),
            intent_class="general",
            deadline=(Deadline(deadline_at=time.time() + float(timeout_budget),
                               source="caller", hard=False)
                      if timeout_budget is not None else None),
        )
        batch = await self.search_batch(request, trace=trace)
        attempts = [
            {
                "provider": o.provider,
                "outcome": (
                    "ok" if o.status == "ok"
                    else "empty" if o.status == "empty"
                    else "error"),
                "reason": ("ok" if o.status == "ok"
                           else "empty_results" if o.status == "empty"
                           else "rate_limit" if o.status == "rate_limited"
                           else "timeout" if o.status == "timeout"
                           else "empty_results"
                           if o.status == "not_configured"
                           else "provider_error"),
                "latency_ms": o.latency_ms,
                "status": o.status,
                "result_count": o.result_count,
                "retry_after_seconds": o.retry_after_seconds,
            }
            for o in batch.outcomes
        ]
        if trace is not None:
            trace["attempts"] = attempts
            trace["levels"] = [f"{o.provider}:{o.status}"
                               for o in batch.outcomes]
            trace["provider"] = (batch.ranked_hits[0].provider
                                 if batch.ranked_hits else "")
            trace["reason"] = (
                "budget" if batch.stop_reason in ("deadline", "capacity")
                else "rate_limit" if batch.stop_reason in ("retry_after", "quota")
                else "ok" if batch.ranked_hits
                else batch.stop_reason)
            if batch.stop_reason in ("deadline", "capacity"):
                trace.setdefault("budget_skips", []).append(
                    {"provider": "", "reason": "budget"})
        if batch.ranked_hits:
            return self._format_hit_objects(batch.ranked_hits)
        reason = self._legacy_failure_reason(batch)
        raise AllSearchEnginesFailedException(
            f"all search engines failed (tavily → exa → ddg) | query={query!r}",
            reason=reason,
        )

    async def search_relevant(self, query: str, max_symbols: int | None = None,
                              relevance_terms: list[str] | None = None,
                              timeout_budget: float | None = None,
                              trace: dict | None = None
                              ) -> str:
        """Compatibility alias: delegates to the same typed discovery path."""
        return await self.search(query, max_symbols,
                                 relevance_terms=relevance_terms,
                                 timeout_budget=timeout_budget, trace=trace)

    async def probe_provider(self, provider_id: str):
        from services.search_providers.base import ProbeOutcome
        adapter = self._adapters.get(str(provider_id or ""))
        if adapter is None:
            return ProbeOutcome(
                provider=str(provider_id or ""), index_identity="unknown",
                status="not_configured", checked_at=int(time.time()),
                error_code="unknown_provider")
        return await adapter.probe()

    @staticmethod
    def _legacy_failure_reason(batch: SearchBatch) -> str:
        if batch.stop_reason in ("deadline", "capacity"):
            return "budget"
        if batch.stop_reason in ("retry_after", "quota"):
            return "rate_limit"
        statuses = [o.status for o in batch.outcomes]
        if any(s == "timeout" for s in statuses):
            return "timeout"
        if any(s == "rate_limited" for s in statuses):
            return "rate_limit"
        if any(s == "empty" for s in statuses):
            return "empty_results"
        if statuses and all(s == "skipped" for s in statuses):
            return "empty_results"
        return "provider_error"

    # ── formatting helpers (legacy text shape / evidence parser) ───────

    @staticmethod
    def _format_hit_objects(hits) -> str:
        blocks: list[str] = []
        for hit in hits:
            lines = [str(hit.title or "")]
            snippet = str(hit.snippet or "").strip()
            if snippet:
                lines.append(snippet)
            published = normalise_publication_date(hit.published_at)
            if published:
                lines.append(f"{PUBLISHED_LABEL} {published}")
            if hit.url:
                lines.append(str(hit.url))
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    @staticmethod
    def _format_hits(title_snippet_pairs: list[tuple[str, ...]]) -> str:
        """Format raw provider hit tuples (title, snippet, url[, date]).

        URL remains the last line of each block (downstream parser relies on
        it); the provider date, when present, is a separate line before URL.
        """
        blocks: list[str] = []
        for hit in title_snippet_pairs:
            parts = list(hit) + ["", "", ""]
            title, snippet, url = str(parts[0]), str(parts[1]), str(parts[2])
            published = normalise_publication_date(
                parts[3] if len(parts) > 3 else "")
            lines = [title, snippet]
            if published:
                lines.append(f"{PUBLISHED_LABEL} {published}")
            lines.append(url)
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)


def legacy_failure_reason(batch: SearchBatch) -> str:
    """Map a typed batch stop/outcomes to legacy FC exception reason codes."""
    stop = str(getattr(batch, "stop_reason", "") or "")
    if stop in ("deadline", "capacity"):
        return "budget"
    if stop in ("retry_after", "quota"):
        return "rate_limit"
    statuses = [str(o.status) for o in (batch.outcomes or ())]
    if any(s == "timeout" for s in statuses):
        return "timeout"
    if any(s == "rate_limited" for s in statuses):
        return "rate_limit"
    if any(s == "empty" for s in statuses):
        return "empty_results"
    if statuses and all(s == "skipped" for s in statuses):
        return "empty_results"
    return "provider_error"


def _accepts_kwargs(fn, names) -> dict:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return {n: False for n in names}
    var_kw = any(p.kind is inspect.Parameter.VAR_KEYWORD
                 for p in params.values())
    return {n: bool(var_kw or n in params) for n in names}


async def search_text_via_typed(
        aggregator,
        request: SearchRequest,
        *,
        max_symbols: int | None = None,
        timeout_budget: float | None = None,
        trace: dict | None = None,
) -> tuple[str, SearchBatch | None]:
    """Run typed discovery and return legacy-formatted text for callers that
    still need text (FC planner/service), without depending on the legacy
    wrapper when a real SearchAggregator typed API is available.

    Legacy injected doubles without ``search_batch`` are called through their
    existing text method for isolated contract tests only.
    """
    batch_fn = getattr(aggregator, "search_batch", None)
    is_typed = callable(batch_fn) and inspect.iscoroutinefunction(batch_fn)
    if is_typed and getattr(aggregator, "_has_legacy_engine_hooks", None) \
            and aggregator._has_legacy_engine_hooks():
        text = await aggregator.search(
            request.query, max_symbols, timeout_budget=timeout_budget,
            trace=trace)
        return str(text or ""), None
    if is_typed:
        req = request
        if request.deadline is None and timeout_budget is not None:
            req = dataclasses.replace(
                request,
                deadline=Deadline(
                    deadline_at=time.time() + float(timeout_budget),
                    source="fc_budget", hard=False))
        batch = await batch_fn(req, trace=trace)
        if not batch.ranked_hits:
            if trace is not None and "attempts" not in trace:
                # Ensure FC sees provider attempt trace even on failure.
                attempts = []
                for o in batch.outcomes or ():
                    attempts.append({
                        "provider": o.provider,
                        "outcome": ("ok" if o.status == "ok" else
                                    "empty" if o.status == "empty" else
                                    "error"),
                        "reason": ("ok" if o.status == "ok" else
                                   "empty_results" if o.status == "empty" else
                                   "rate_limit"
                                   if o.status == "rate_limited" else
                                   "timeout" if o.status == "timeout" else
                                   "provider_error"),
                        "latency_ms": o.latency_ms,
                    })
                trace["attempts"] = attempts
                trace["levels"] = [f"{o.provider}:{o.status}"
                                   for o in (batch.outcomes or ())]
                trace["provider"] = ""
                reason = str(batch.stop_reason or "")
                if reason in ("deadline", "capacity"):
                    trace.setdefault("budget_skips", []).append(
                        {"provider": "", "reason": "budget"})
                    trace["reason"] = "budget"
                else:
                    trace["reason"] = legacy_failure_reason(batch)
            raise AllSearchEnginesFailedException(
                f"all search engines failed (typed) | query={request.query!r}",
                reason=legacy_failure_reason(batch))
        return SearchAggregator._format_hit_objects(batch.ranked_hits), batch
    # Legacy test double path.
    fn = getattr(aggregator, "search", None)
    if fn is None:
        fn = getattr(aggregator, "search_relevant", None)
    if fn is None:
        raise AllSearchEnginesFailedException(
            "search aggregator has no search method", reason="provider_error")
    acc = _accepts_kwargs(fn, ("max_symbols", "timeout_budget", "trace",
                               "relevance_terms"))
    kwargs = {}
    if max_symbols is not None and acc.get("max_symbols"):
        kwargs["max_symbols"] = max_symbols
    if timeout_budget is not None and acc.get("timeout_budget"):
        kwargs["timeout_budget"] = timeout_budget
    if trace is not None and acc.get("trace"):
        kwargs["trace"] = trace
    if acc.get("relevance_terms"):
        kwargs["relevance_terms"] = None
    text = await fn(request.query, **kwargs)
    return str(text or ""), None


def _accepts_budget_name(fn) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return ("timeout_budget" in params
            or any(p.kind is inspect.Parameter.VAR_KEYWORD
                   for p in params.values()))
