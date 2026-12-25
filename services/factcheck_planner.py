"""CFG-06 W4 — планировщик проверки + структурный evidence (06C, бриф §W4).

Закрывает W0-находку 06A.4: поисковая формулировка была «дословный слайс
клейма + годы» (`temporal_factcheck.search_queries_for`). Здесь — осмысленные
запросы из claim_items (SuitabilityDecision, W2): сущности/числа/цитаты/годы,
2–4 запроса с различающей целью, структурный evidence (тезис → выдержка →
URL → тип) в
замороженные схемы `EvidenceRef`/`EvidenceMap` (W3, w3-schemas.md §1/§6).

Границы лейна W4:

* детерминированно — БЕЗ новых LLM-вызовов; поиск — существующий
  `SearchAggregator.search` (REUSE); первоисточники — существующий
  `SafeFetcher.fetch_text` (REUSE, «второй fetch-контур запрещён»), с
  инъекцией `fetch_text` для офлайн-тестов (прецедент
  `temporal_factcheck.enrich_evidence_dates`);
* план выполняется только за `FACTCHECK_PIPELINE_V2_ENABLED` (консолидация
  W3: планировщик — часть v2; OFF → модуль не вызывается);
* EvidenceMap наполняется только ДОКАЗАТЕЛЬСТВАМИ ТЕКУЩЕГО ПРОГОНА
  (allowlist = ID этого прогона, 06D/§18G3-совместимо);
* интеграция поиска в вычисление вердикта (поиск ДО вердикта строго по
  плану) — стадия W6; в W4 planner даёт структурированный evidence-слой
  presentation (аддитивно, ветки сервиса не меняются).
"""
from __future__ import annotations

import asyncio
import dataclasses
import datetime
import hashlib
import html as html_lib
import logging
import re
import time
import unicodedata

from services import temporal_factcheck as tf
from services.factcheck_orchestrator import EvidenceMap, EvidenceRef
from services.search_aggregator import (      # noqa: F401 — реэкспорт контракта
    DISPLAYABLE_EVIDENCE_ROLES,
    EVIDENCE_ROLE_BACKGROUND,
    EVIDENCE_ROLE_CONTRADICTS,
    EVIDENCE_ROLE_IRRELEVANT,
    EVIDENCE_ROLE_QUALIFIES,
    EVIDENCE_ROLE_SUPPORTS,
    EVIDENCE_ROLES,
    ClaimRelevance,
    term_key,
    claim_relevance,
    classify_publication_kind,
    classify_source_kind,
    extract_publication_date,
    PUBLICATION_KIND_UNKNOWN,
    PUBLICATION_NON_DIRECT_KINDS,
)

logger = logging.getLogger(__name__)

# fp2 (FC-SEMQUERY/FC-EVIDQ, owner 21.10.2026 §3.3–3.4): запросы строятся
# от самостоятельных частей клейма (claim_items/предложения) + generic
# синонимы; выдача проверяется на содержательную релевантность.
# fp3 (P0-FACTCHECK, owner 24.10.2026 §3.3/§3.5): КАЖДАЯ проверяемая часть
# получает свой запрос (бюджет тот же ≤3) — составная публикация больше не
# сводится к одному запросу; свидетельство без URL не считается
# доказательством; бюджет запроса урезает per-engine таймауты.
# fp4 (ASAP-FC-EVIDENCE-STYLE-02 §3.1–3.3): per-claim retrieval — единица
# проверки (ClaimUnit) строится из тех же claim_items/предложений, каждая
# получает попытку поиска и свой статус; ссылка привязывается к claim только
# при подтверждении ЯКОРЯ тезиса (метрика/сущность/тикер); общий жёсткий
# 10-секундный потолок заменён адаптивным бюджетом по числу частей.
PLANNER_VERSION = "fp4"

# ── Статусы поиска по claim (§3.1/§4; эквивалент существующих метрик) ────────
CLAIM_SEARCH_NOT_ATTEMPTED = "not_attempted"
CLAIM_SEARCH_SEARCHED = "searched"
CLAIM_SEARCH_SOURCE_READ = "source_read"
CLAIM_SEARCH_SOURCE_FAILED = "source_failed"
CLAIM_SEARCH_DEADLINE = "deadline_exceeded"
CLAIM_SEARCH_PROVIDER_FAILED = "provider_failed"
#: FCT-301 (S3): часть не проверена продуктовым лимитом — это не wall-clock
#: дедлайн и не «нет источников».
CLAIM_SEARCH_RESOURCE_LIMIT = "resource_limit"

#: §4: детализированный исход, который нельзя схлопывать в «данных
#: недостаточно». Публичные формулировки различают эти состояния; итоговый
#: verdict по-прежнему живёт в существующем enum ``FACTUAL_VERDICTS``.
CLAIM_STATUS_VERIFIED = "verified"
CLAIM_STATUS_REFUTED = "refuted"
CLAIM_STATUS_PARTIAL = "partial"
CLAIM_STATUS_NO_RELEVANT_SOURCES = "no_relevant_sources"
CLAIM_STATUS_EXACT_NUMBER = "evidence_insufficient_for_exact_number"
CLAIM_STATUS_CONFLICTING = "evidence_conflicting"
CLAIM_STATUS_SOURCE_EXTRACT = "source_extract_failed"
CLAIM_STATUS_PROVIDER_ERROR = "provider_error"
CLAIM_STATUS_DEADLINE = "deadline_exceeded"
CLAIM_STATUS_SEARCH_NOT_STARTED = "search_not_started"
CLAIM_STATUS_CLAIM_UNIDENTIFIED = "claim_unidentified"
#: FCT-301 (S3): точные коды исходов. Технический исход больше не маскируется
#: под «не проверялось»/«нет источников»: лимит, таймаут провайдера, его 429 и
#: отмена различимы машинно.
CLAIM_STATUS_SOURCE_UNREADABLE = "source_unreadable"
CLAIM_STATUS_PROVIDER_TIMEOUT = "provider_timeout"
CLAIM_STATUS_RATE_LIMIT = "rate_limit"
CLAIM_STATUS_RESOURCE_LIMIT = "resource_limit"
CLAIM_STATUS_CANCELLED = "cancelled"

# ── Итог проверки claim (§3.1; сопоставлен с FACTUAL_VERDICTS) ──────────────
CLAIM_OUTCOME_CONFIRMED = "confirmed"
CLAIM_OUTCOME_REFUTED = "refuted"
CLAIM_OUTCOME_PARTIAL = "partially_confirmed"
CLAIM_OUTCOME_CONFLICTING = "conflicting_evidence"
CLAIM_OUTCOME_INSUFFICIENT = "insufficient_evidence"
CLAIM_OUTCOME_TECHNICAL = "not_checked_technical"

CLAIM_OUTCOMES = (CLAIM_OUTCOME_CONFIRMED, CLAIM_OUTCOME_REFUTED,
                  CLAIM_OUTCOME_PARTIAL, CLAIM_OUTCOME_CONFLICTING,
                  CLAIM_OUTCOME_INSUFFICIENT, CLAIM_OUTCOME_TECHNICAL)

#: §4: сопоставление итога claim существующему verdict-enum (параллельной
#: системы вердиктов нет).
#:
#: FCT-193/FC-04.5 (S4 U2, 28.11.2026): ``PARTIAL`` — это ОДНОСТОРОННЕЕ
#: подтверждение (`_finalize_claim` ставит PARTIAL при supports|qualifies БЕЗ
#: contradicts), поэтому он не может маппиться в ``mixed``: агрегатор считает
#: ``mixed``-часть обеими сторонами, и один односторонний partial давал ложный
#: верхний ``mixed``. Честный partial остаётся ``insufficient_evidence``;
#: ``mixed`` — только для ``CONFLICTING`` (там действительно обе стороны).
CLAIM_OUTCOME_TO_VERDICT = {
    CLAIM_OUTCOME_CONFIRMED: "supported",
    CLAIM_OUTCOME_REFUTED: "refuted",
    CLAIM_OUTCOME_PARTIAL: "insufficient_evidence",
    CLAIM_OUTCOME_CONFLICTING: "mixed",
    CLAIM_OUTCOME_INSUFFICIENT: "insufficient_evidence",
    CLAIM_OUTCOME_TECHNICAL: "insufficient_evidence",
}

#: Итог claim → существующий reason-код реестра (mca_events.REASON_CODES).
#: FCT-301: новые ``status_detail`` маппятся только в существующие коды;
#: новых reason-кодов реестра не вводится (`cancelled` остаётся без reason).
CLAIM_OUTCOME_REASON = {
    CLAIM_STATUS_CONFLICTING: "contradictory_evidence",
    CLAIM_STATUS_DEADLINE: "deadline_exceeded",
    CLAIM_STATUS_PROVIDER_ERROR: "provider_unavailable",
    CLAIM_STATUS_PROVIDER_TIMEOUT: "provider_unavailable",
    CLAIM_STATUS_RATE_LIMIT: "provider_unavailable",
    CLAIM_STATUS_SOURCE_EXTRACT: "source_missing",
    CLAIM_STATUS_SOURCE_UNREADABLE: "source_missing",
    CLAIM_STATUS_RESOURCE_LIMIT: "deadline_exceeded",
    CLAIM_STATUS_NO_RELEVANT_SOURCES: "insufficient_evidence",
    CLAIM_STATUS_EXACT_NUMBER: "insufficient_evidence",
    CLAIM_STATUS_PARTIAL: "insufficient_evidence",
    CLAIM_STATUS_CLAIM_UNIDENTIFIED: "insufficient_evidence",
    CLAIM_STATUS_SEARCH_NOT_STARTED: "insufficient_evidence",
}

# ── Типы утверждений (§3.2: событие / величина / причинная интерпретация) ────
CLAIM_TYPE_FACT = "fact"
CLAIM_TYPE_NUMBER = "number"
CLAIM_TYPE_CHANGE = "change"
CLAIM_TYPE_CAUSE = "cause"
CLAIM_TYPE_QUOTE = "quote"
CLAIM_TYPE_FORECAST = "forecast"
CLAIM_TYPES = (CLAIM_TYPE_FACT, CLAIM_TYPE_NUMBER, CLAIM_TYPE_CHANGE,
               CLAIM_TYPE_CAUSE, CLAIM_TYPE_QUOTE, CLAIM_TYPE_FORECAST)

# Интенты запросов (06C: 2–4 запроса с различающей целью).
INTENT_ENTITY_CHECK = "entity_check"
INTENT_NUMERIC = "numeric_verification"
INTENT_TEMPORAL = "temporal_context"
INTENT_ORIGIN = "claim_origin"
INTENTS = (INTENT_ENTITY_CHECK, INTENT_NUMERIC, INTENT_TEMPORAL,
           INTENT_ORIGIN)

#: Назначение запроса в adaptive coverage-loop (§3.2): базовая попытка по
#: claim vs уточнение только для непокрытой части.
QUERY_PURPOSE_BASE = "base"
QUERY_PURPOSE_REFINE = "refine"

#: ── FCT-S3 §2.1: уровни Candidate/Evidence ────────────────────────────────
#: Candidate — recall-уровень с НУЛЕВОЙ доказательной властью: хит провайдера,
#: привязанный к запросу и claim. В EvidenceMap/citation_ids не попадает.
RECALL_ROLE_ON_TOPIC = "on_topic"
RECALL_ROLE_LOW_OVERLAP = "low_overlap"
RECALL_ROLE_OFF_TOPIC = "off_topic"
RECALL_ROLES = (RECALL_ROLE_ON_TOPIC, RECALL_ROLE_LOW_OVERLAP,
                RECALL_ROLE_OFF_TOPIC)

#: FCT-406: типизированная шапка модельного раздела с кандидатами. Раздел
#: явно помечен как НЕ доказательства: проверяемые ссылки — только EvidenceMap.
_CANDIDATE_CONTEXT_HEADER = (
    "[Непроверенные поисковые кандидаты — НЕ доказательства. "
    "Проверяемые ссылки и выдержки — только в EvidenceMap текущего прогона.]")

#: FCT-402: тип утверждения САМОГО passage (не тезиса); unknown — честный
#: дефолт, когда детерминированных маркеров нет.
ASSERTION_REPORT_FACT = "report_fact"
ASSERTION_ATTRIBUTED_QUOTE = "attributed_quote"
ASSERTION_OPINION = "opinion"
ASSERTION_CAUSAL = "causal_claim"
ASSERTION_STATISTIC = "statistic"
ASSERTION_LEGAL = "legal_status"
ASSERTION_UNKNOWN = "unknown"
ASSERTION_TYPES = (ASSERTION_REPORT_FACT, ASSERTION_ATTRIBUTED_QUOTE,
                   ASSERTION_OPINION, ASSERTION_CAUSAL, ASSERTION_STATISTIC,
                   ASSERTION_LEGAL, ASSERTION_UNKNOWN)

#: FCT-403: вторая ось — роль материала по происхождению, независимая от
#: «официальности домена». Успешный fetch роль НЕ повышает (FC-03.3).
MATERIAL_ROLE_ORIGINAL = "original"
MATERIAL_ROLE_REPRINT = "reprint"
MATERIAL_ROLE_ATTRIBUTED_REPRINT = "attributed_reprint"
MATERIAL_ROLE_SUMMARY = "summary"
MATERIAL_ROLE_UNKNOWN = "unknown"
MATERIAL_ROLES = (MATERIAL_ROLE_ORIGINAL, MATERIAL_ROLE_REPRINT,
                  MATERIAL_ROLE_ATTRIBUTED_REPRINT, MATERIAL_ROLE_SUMMARY,
                  MATERIAL_ROLE_UNKNOWN)

#: Стартовое число запросов для КОРОТКОГО клейма (одна-две части). Это НЕ
#: общий потолок исследования: составной клейм получает по запросу на часть,
#: а общий/уточняющий бюджеты задаются `FactcheckLimits` (S14).
_MAX_QUERIES = 3
#: S14 FACTCHECK-REQUEST-INTEGRITY §5.2: заводской общий бюджет поисковых
#: запросов (базовые + уточняющие ВМЕСТЕ), применяется только при
#: effective budgets ON.
_MAX_QUERIES_TOTAL_DEFAULT = 64
#: FCT-302 (S3): композиционная граница формулировки запроса. Не «увеличить
#: вслепую»: запрос собирается из термов/якорей/периода, режется по границе
#: слова, а якоря/метрики/период при нехватке места не отрезаются (см.
#: `_make_query`). 320 — обоснованный верхний предел композиции.
_QUERY_MAX_CHARS = 320
_MAX_PRIMARY_FETCHES = 2          # политика нагрузки при budgets ON
#: FCT-404 (S3): начальный размер окна claim-specific выдержки. Окно
#: расширяется до полного предложения/абзаца, если якорь найден за его
#: границей; жёсткой обрезкой якорь не теряется.
_EXCERPT_MAX_CHARS = 600          # размер стартового окна выдержки


_NUMERIC_PHRASE_RE = re.compile(
    # §F1: длинные единицы ИДУТ ПЕРЕД короткими (млрд/млн/тыс раньше «м»,
    # иначе «658 млрд» распознавалось как «658 м»), плюс валютный префикс.
    r"(?:[$€£₽]\s*)?\d+(?:[.,]\d+)?\s*(?:"
    r"млрд|млн|трлн|тыс\.?|"
    r"градус\w*|процент\w*|человек|чел|"
    r"руб\w*|доллар\w*|долл\.?|юан\w*|фунт\w*|евро|"
    r"мм|см|дм|км|кг|тонн|"
    r"%|п\.п\.?|"
    r"м|г"
    r")?", re.IGNORECASE)
_CAPITALIZED_RE = re.compile(
    r"(?<![.!?…]\s)(?<!^)\b[А-ЯЁA-Z][а-яёa-z]{3,}\b", re.UNICODE)
#: FCT-201 (S3): имена-аббревиатуры и тикеры (S&P, NASA, ЦБ, GPT4) — тоже
#: специфические анкеры тезиса: без них «S&P 500 упал» не имеет ни одного
#: якоря и корректный материал терял доказательную силу. Детерминированно,
#: без словарей: только структура токена (заглавные/&/+).
_ABBR_RE = re.compile(
    r"\b[A-ZА-ЯЁ][A-Za-zА-ЯЁ0-9]*(?:[&+][A-Za-zА-ЯЁ0-9]+)+\b"
    r"|\b[A-ZА-ЯЁ]{2,}[0-9]*\b", re.UNICODE)
_QUOTED_RE = re.compile(r"[«\"]([^«»\"]{12,160})[»\"]")
_TAG_RE = re.compile(r"<[^>]+>")


def planner_enabled() -> bool:
    """Планировщик — часть pipeline v2 (консолидация W3): тот же рубильник.
    Default OFF → модуль не вызывается. Никогда не бросает."""
    try:
        from config.settings import settings
        default = bool(getattr(settings, "FACTCHECK_PIPELINE_V2_ENABLED",
                               False))
        from services import hot_config as hot
        return bool(hot.get("flags.factcheck_pipeline_v2", default))
    except Exception:      # pragma: no cover
        return False


# ── Схемы плана (локальные; замороженные Evidence* не меняются) ─────────────

@dataclasses.dataclass(frozen=True)
class SearchQuery:
    """Один осмысленный поисковый запрос с целью."""
    text: str
    intent: str
    max_symbols: int = 2500
    #: §3.2: запрос принадлежит конкретному проверяемому claim
    claim_id: str = ""
    #: §3.2: базовая попытка по claim vs уточнение непокрытой части
    purpose: str = QUERY_PURPOSE_BASE


@dataclasses.dataclass(frozen=True)
class Candidate:
    """FCT-S3 §2.1: recall-кандидат с НУЛЕВОЙ доказательной властью.

    Один хит провайдера, привязанный к запросу и (после claim-aware прохода)
    к claim. Кандидат не попадает в `EvidenceMap`/`citation_ids` и не
    участвует в `CLAIM_OUTCOME_TO_VERDICT`; в модельный контекст он может
    попасть только как типизированный раздел «непроверенные кандидаты»
    (FCT-406). `recall_role`/`recall_anchors` заполняет claim-aware проход.
    """
    url: str | None
    title: str = ""
    snippet: str = ""
    intent: str = ""
    claim_id: str = ""
    provider: str = ""
    #: только то, что сообщил провайдер (UR-SRC-DATE); догадок нет
    published_at: int | None = None
    published_at_source: str = ""
    date_status: str = "unknown"
    recall_role: str = RECALL_ROLE_ON_TOPIC
    recall_anchors: tuple[str, ...] = ()
    snippet_only: bool = True

    @property
    def support(self) -> str:
        """Строка кандидата для EvidenceRef (title + snippet, без URL)."""
        joined = f"{self.title}. {self.snippet}".strip(". ")
        return joined[:400]

    def evidence_ref(self, *, claims: tuple[str, ...] = (),
                     event_at: int | None = None) -> EvidenceRef:
        return EvidenceRef(
            evidence_id="", url=self.url, support=self.support,
            source_kind=classify_source_kind(self.url),
            published_at=self.published_at, claims=claims,
            event_at=event_at)

    def block_text(self) -> str:
        """Блок модельного раздела: title → passage → дата → URL."""
        lines = [self.title or self.snippet or "",
                 self.snippet if self.title and self.snippet else ""]
        if self.published_at:
            lines.append("дата публикации: " + datetime.datetime.fromtimestamp(
                int(self.published_at), datetime.timezone.utc
            ).strftime("%Y-%m-%d"))
        if self.url:
            lines.append(str(self.url))
        return "\n".join(line for line in lines if line)


#: FCT-113 (S1, 28.11.2026): единая ось ТИПА УТВЕРЖДЕНИЯ для ClaimUnit — четыре
#: типа владельца + честный unknown. Ортогональна `claim_type` (форма тезиса:
#: факт/число/изменение/…) и `assertion_type` (свойство passage: report_fact/
#: attributed_quote/…): это разные представления, они не смешиваются.
ASSERTION_PUBLIC_STATEMENT = "public_statement_attribution"
ASSERTION_DECISION_STATUS = "decision_status"
ASSERTION_NORMATIVE_STATE = "normative_state_on_date"
ASSERTION_IMAGE_CONTENT = "image_content"
ASSERTION_KIND_UNKNOWN = "unknown"
ASSERTION_KINDS = (ASSERTION_PUBLIC_STATEMENT, ASSERTION_DECISION_STATUS,
                   ASSERTION_NORMATIVE_STATE, ASSERTION_IMAGE_CONTENT,
                   ASSERTION_KIND_UNKNOWN)
#: source_type конверта, при котором тезис пришёл из изображения (структурный
#: признак: подпись/OCR, а не догадка по словам).
_IMAGE_CLAIM_SOURCE_TYPES = ("caption", "ocr")
#: Источники claim-item, где тип утверждения ВАЖЕН для вывода: тезис из
#: ЦИТАТЫ без установленной атрибуции не может дать положительный вердикт
#: (reply_to — обычный адрес материала, не атрибуционное утверждение).
_ATTRIBUTION_SENSITIVE_SOURCES = ("quote",)
_NEGATION_TOKEN_RE = re.compile(r"(?<!\w)(?:не|ни)(?!\w)(?!\s+только)",
                                re.IGNORECASE)


def _detect_negation(text: str) -> bool | None:
    """Грамматическое отрицание: True при явной частице, иначе unknown (None).

    Это НЕ семантическая догадка и не список «смысловых» слов: детектор видит
    только грамматическую отрицательную частицу. Нет частицы — не утверждаем
    ложное `False`, остаётся честный unknown (owner §2.2: поля не заполняются
    догадкой)."""
    return True if _NEGATION_TOKEN_RE.search(str(text or "")) else None


def _assertion_kind_for(unit_text: str, *, attribution_detected: bool,
                        claim_source_type: str,
                        hint: str) -> str:
    """Детерминированный тип утверждения из СТРУКТУРНЫХ признаков.

    Порядок: явная подсказка уже установленного типа → изображение
    (source_type caption/ocr) → публичное заявление (существующий tool
    атрибуции сработал) → unknown. Никаких списков фамилий/слов: решение о
    смысле не подменяется лексиконом (owner §2.2)."""
    value = str(hint or "")
    if value and value != ASSERTION_KIND_UNKNOWN \
            and value in ASSERTION_KINDS:
        return value
    if str(claim_source_type or "") in _IMAGE_CLAIM_SOURCE_TYPES:
        return ASSERTION_IMAGE_CONTENT
    if attribution_detected:
        return ASSERTION_PUBLIC_STATEMENT
    return ASSERTION_KIND_UNKNOWN


@dataclasses.dataclass(frozen=True)
class ClaimUnit:
    """§3.1: единица проверки составной новости (минимальный контракт).

    ``claim_id`` + короткий текст + связь с исходным сообщением; сущности,
    метрики и единицы, временной интервал/часовой пояс; тип утверждения —
    событие / величина / изменение / причина / цитата / прогноз.
    """
    claim_id: str
    text: str
    source_link: str = ""
    entities: tuple[str, ...] = ()
    metrics: tuple[str, ...] = ()
    units: tuple[str, ...] = ()
    timeframe: str = ""
    timezone: str = ""
    claim_type: str = CLAIM_TYPE_FACT
    #: латинские имена/тикеры/варианты термина тезиса (международные новости)
    foreign_terms: tuple[str, ...] = ()
    #: временная точка события (unix ts), когда она однозначна
    event_at: int | None = None
    #: SFC-12-09 residual (`fc-anchor`): часть добавлена структурной гарантией
    #: вопроса, потому что вопрос склеен с материалом без границы предложения.
    #: Запрос такой части обязан нести предметный анкер материала: сам вопрос
    #: может ссылаться на «эту традицию», не называя предмет.
    from_glued_request: bool = False
    # ── FCT-112 (S1, 28.11.2026): контракт данных существенной части ────────
    # Поля заполняются только из уже существующих детерминированных данных;
    # неизвестное остаётся "" / None, а не догадкой (owner §2.2).
    #: субъект тезиса; "" = unknown (однозначная именованная сущность или "").
    subject: str = ""
    #: действие/отношение; "" = unknown (обобщённого семантического парсера нет).
    predicate: str = ""
    #: объект действия; "" = unknown.
    object: str = ""
    #: отрицание: True при явной грамматической частице; None = unknown.
    negation: bool | None = None
    #: предполагаемый автор части; "" = unknown (никогда не из display-name).
    author: str = ""
    #: анкор источника части (сообщение-носитель) и его чат; None = неизвестен.
    anchor_tg_message_id: int | None = None
    anchor_chat_id: int | None = None
    #: provenance части: детерминированные пары (ключ, значение) без текстов
    #: тезиса/чата, напр. (("origin","material"),("source","literal"),
    #: ("anchor","tg"),("assertion_signal","no"),("from_glued_request","no")).
    provenance: tuple[tuple[str, str], ...] = ()
    # ── FCT-113 (S1, 28.11.2026): единая ось типа утверждения ───────────────
    #: ASSERTION_KINDS: public_statement_attribution | decision_status |
    #: normative_state_on_date | image_content | unknown.
    assertion_kind: str = ASSERTION_KIND_UNKNOWN
    # ── FCT-501 (S4 U1): аддитивные поля времени ────────────────────────────
    #: Период действия тезиса из УЖЕ установленного предмета (envelope
    #: claim_period_*): отсутствует → None (unknown; now() не подставляется).
    valid_from: int | None = None
    valid_to: int | None = None
    #: Дата публикации ОРИГИНАЛА (envelope original_published_at); None =
    #: неизвестна (не заменяется датой запроса).
    original_posted_at: int | None = None
    # ── FCT-702 (S4 U1): per-claim структурный флаг медиа ───────────────────
    #: Часть пришла из медиа-материала (caption/OCR-сегмент), который в этом
    #: прогоне остался нераспознанным/непроверенным. Текстовая часть не
    #: помечается (оговорка — только про затронутую часть).
    unverified_media: bool = False
    # ── R05-FC (FC-02): границы, происхождение и медиа-провенанс части ─────
    #: heading|paragraph|quote|caption|album_item|question|ocr|vision|text
    fragment_kind: str = ""
    #: исходные фрагменты (до объединения смысловых дубликатов)
    source_fragments: tuple[str, ...] = ()
    #: элемент публикации-источника и диапазон в исходном тексте (0 = неизв.)
    element_id: int | None = None
    range_start: int = 0
    range_end: int = 0
    #: read|unread|pending|failed — фактическое состояние чтения фрагмента
    read_state: str = "read"
    #: для доказательства этой части нужен сам непрочитанный медиа-элемент
    image_required: bool = False
    #: окружающий фрагмент (предложение/клауза) для сохранения контекста
    context_text: str = ""
    #: контекстные якоря предмета (регион/имя) для привязки подтезиса
    context_anchor_terms: tuple[str, ...] = ()
    #: ключевые отношения внутри клаузы (возраст/период/признак) — метаданные
    relation_phrases: tuple[str, ...] = ()

    def vocabulary(self) -> str:
        """Словарь привязки источника к ЭТОМУ claim (текст + латинские
        имена/тикеры + метрики): по нему считается релевантность."""
        pieces = [self.text, self.context_text, *self.foreign_terms,
                  *self.metrics, *self.context_anchor_terms]
        return " ".join(p for p in pieces if p)

    def provenance_dict(self) -> dict:
        """provenance как словарь (для payload/диагностики)."""
        return {str(k): str(v) for k, v in (self.provenance or ())}

    def assertion_sensitive(self) -> bool:
        """Тип утверждения ВАЖЕН для этого claim (цитата/reply/медиа/атрибуция)."""
        return self.provenance_dict().get("assertion_signal") == "yes"

    def as_dict(self) -> dict:
        """Служебная сериализация (payload аналитика/диагностика)."""
        return {
            "claim_id": self.claim_id,
            "text": self.text,
            "claim_type": self.claim_type,
            "entities": list(self.entities),
            "metrics": list(self.metrics),
            "units": list(self.units),
            "timeframe": self.timeframe,
            "timezone": self.timezone,
            # FCT-112/113 (аддитивно): контракт части + ось типа утверждения.
            "subject": self.subject,
            "predicate": self.predicate,
            "object": self.object,
            "negation": self.negation,
            "author": self.author,
            "anchor_tg_message_id": self.anchor_tg_message_id,
            "anchor_chat_id": self.anchor_chat_id,
            "provenance": [list(pair) for pair in (self.provenance or ())],
            "assertion_kind": self.assertion_kind,
            # FCT-501/702 (аддитивно): время и медиа-флаг части.
            "valid_from": self.valid_from,
            "valid_to": self.valid_to,
            "original_posted_at": self.original_posted_at,
            "unverified_media": bool(self.unverified_media),
            "fragment_kind": self.fragment_kind,
            "source_fragments": list(self.source_fragments or ()),
            "element_id": self.element_id,
            "range_start": int(self.range_start or 0),
            "range_end": int(self.range_end or 0),
            "read_state": self.read_state,
            "image_required": bool(self.image_required),
            "context_text": self.context_text,
            "context_anchor_terms": list(self.context_anchor_terms or ()),
            "relation_phrases": list(self.relation_phrases or ()),
        }


@dataclasses.dataclass(frozen=True)
class ClaimEvidence:
    """§3.1: доказательство с РОЛЬЮ для конкретного claim.

    FC-03.2 (corrective 05.11.2026): кандидат хранит provenance-набор —
    claim_id, url, нормализованный title, extracted passage (``note``/роль
    в ClaimCoverage), дата/тип источника, relation (роль) и strength
    (direct/indirect), плюс факт открытия страницы. Нечитаемая страница не
    помечается прочитанной (``opened=False``), одна ссылка не доказывает
    все части (claim_id входящей части).

    FCT-S3 §2.2/§7: аддитивные поля уровня Evidence — ``basis`` (реально
    совпавшие якоря; пустой запрещён для displayable-ролей),
    ``assertion_type`` (тип утверждения САМОГО passage), ``snippet_only``/
    ``full_text_available``/``evidence_version`` (провенанс фрагмента),
    ``material_role``/``role_basis`` (официальность ≠ первичность),
    ``independence_group``/``independent`` (копии одной публикации),
    ``published_at_source``/``date_status`` (источник даты).
    """
    claim_id: str
    evidence_id: str
    url: str | None = None
    role: str = EVIDENCE_ROLE_QUALIFIES
    published_at: int | None = None
    event_at: int | None = None
    note: str = ""
    #: FCT-221 corrective (01.12.2026): фактическая выдержка источника
    #: (passage), по которой merge-стадия проверяет дословную привязку
    #: `evidence_quotes`. ``note`` — пояснение/пробел (не пассаж!), поэтому
    #: цитата, найденная в нём, доказательством не является. Реальный пассаж
    #: здесь тот же `EvidenceRef.support`, что попал в durable evidence.
    passage: str = ""
    #: FC-03.2: direct — источник прямо подтверждает/опровергает тезис;
    #: indirect — уточняет/косвенный (форум, корреляция без причинной связки)
    strength: str = ""
    #: нормализованный заголовок кандидата (первое предложение выдержки)
    title: str = ""
    #: страница кандидата была открыта и прочитана в этом прогоне
    opened: bool = False
    #: FCT-402: объяснимое основание роли (перечень совпавших признаков)
    basis: tuple[str, ...] = ()
    #: FCT-402: тип утверждения passage (не claim); unknown — честный дефолт
    assertion_type: str = ASSERTION_UNKNOWN
    #: FCT-404: страница не открывалась (кандидат — только сниппет)
    snippet_only: bool = True
    #: FCT-404: открытый текст длиннее выдержки
    full_text_available: bool = False
    #: FCT-404: стабильная версия выдержки (url+дата+нормализованный passage)
    evidence_version: str = ""
    #: FCT-403: роль материала по происхождению (не по «официальности домена»)
    material_role: str = MATERIAL_ROLE_UNKNOWN
    role_basis: str = ""
    #: FCT-405: группа копий одной публикации и независимость в её пределах
    independence_group: str = ""
    independent: bool = True
    #: FCT-502: откуда дата (provider|page|"") и её статус (known|unknown)
    published_at_source: str = ""
    date_status: str = "unknown"
    # ── FCT-023 (S4 U1, D2): форма публикации — отдельная ось ───────────────
    #: preprint | press_release | journal_article | secondary_report |
    #: interpretation | unknown. `source_kind` не расширяется.
    publication_kind: str = PUBLICATION_KIND_UNKNOWN
    #: Короткая метка признака (host:/path:/default:), без текстов/секретов.
    publication_kind_basis: str = ""
    # ── FCT-501 (S4 U1): раздельные поля времени ────────────────────────────
    #: Период действия тезиса (из установленного предмета); None = unknown.
    claim_valid_from: int | None = None
    claim_valid_to: int | None = None
    #: Момент фактического получения документа в этом прогоне; None = неизвестен
    #: (для неоткрытого сниппета получения не было).
    retrieved_at: int | None = None
    #: Дата публикации ОРИГИНАЛА (не дата запроса); None = unknown.
    original_posted_at: int | None = None
    #: Часовой пояс предмета/даты, если он реально известен; "" = unknown.
    timezone: str = ""
    #: Откуда взята published_at (provider|page|planner_fetch|html_meta|…|"").
    timestamp_source: str = ""
    #: high | medium | low | unknown — детерминированная оценка надёжности
    #: источника даты (не «уверенность модели»).
    timestamp_confidence: str = "unknown"
    # ── FCT-702 (S4 U1): per-evidence медиа-флаг ────────────────────────────
    unverified_media: bool = False

    def as_dict(self) -> dict:
        return {
            "claim_id": self.claim_id,
            "evidence_id": self.evidence_id,
            "url": self.url,
            "role": self.role,
            "published_at": self.published_at,
            "event_at": self.event_at,
            "note": self.note,
            "strength": self.strength,
            "title": self.title,
            "opened": self.opened,
            "basis": list(self.basis),
            "assertion_type": self.assertion_type,
            "snippet_only": self.snippet_only,
            "full_text_available": self.full_text_available,
            "evidence_version": self.evidence_version,
            "material_role": self.material_role,
            "role_basis": self.role_basis,
            "independence_group": self.independence_group,
            "independent": self.independent,
            "published_at_source": self.published_at_source,
            "date_status": self.date_status,
            # FCT-023/501/702 (аддитивно): форма, раздельные даты, медиа.
            "publication_kind": self.publication_kind,
            "publication_kind_basis": self.publication_kind_basis,
            "claim_valid_from": self.claim_valid_from,
            "claim_valid_to": self.claim_valid_to,
            "retrieved_at": self.retrieved_at,
            "original_posted_at": self.original_posted_at,
            "timezone": self.timezone,
            "timestamp_source": self.timestamp_source,
            "timestamp_confidence": self.timestamp_confidence,
            "unverified_media": bool(self.unverified_media),
        }


@dataclasses.dataclass(frozen=True)
class ClaimCoverage:
    """§3.1/§4: полный исход проверки одного claim."""
    claim: ClaimUnit
    search_status: str = CLAIM_SEARCH_NOT_ATTEMPTED
    status_detail: str = CLAIM_STATUS_SEARCH_NOT_STARTED
    outcome: str = CLAIM_OUTCOME_INSUFFICIENT
    reason_code: str | None = None
    gap_note: str = ""
    queries_count: int = 0
    candidates: int = 0
    opened: int = 0
    provider_status: tuple[str, ...] = ()
    evidence: tuple[ClaimEvidence, ...] = ()
    citation_ids: tuple[str, ...] = ()
    #: S14 §13.3: часть остановлена продуктовым бюджетом (ON), а не
    #: техническим дедлайном/отказом провайдера. Различает причины в
    #: метриках, не меняя пользовательский enum-статус.
    budget_exhausted: bool = False
    #: FCT-203 (S3): журнал запросов ЭТОЙ части — план (text/intent/purpose)
    #: плюс фактический исход попытки (provider/cause/latency). Тексты
    #: запросов — деперсонализированные поисковые строки; в публичное
    #: событие они не попадают (там только счётчики/коды).
    queries: tuple[dict, ...] = ()

    @property
    def displayable_evidence(self) -> tuple[ClaimEvidence, ...]:
        """Только роли, которые можно показывать рядом с тезисом (§3.3)."""
        return tuple(e for e in self.evidence if e.role in
                     DISPLAYABLE_EVIDENCE_ROLES)

    def as_dict(self) -> dict:
        return {
            "claim": self.claim.as_dict(),
            "search_status": self.search_status,
            "status_detail": self.status_detail,
            "outcome": self.outcome,
            "reason_code": self.reason_code,
            "gap_note": self.gap_note,
            "queries_count": self.queries_count,
            "candidates": self.candidates,
            "opened": self.opened,
            "provider_status": list(self.provider_status),
            "evidence": [e.as_dict() for e in self.evidence],
            "citation_ids": list(self.citation_ids),
            "budget_exhausted": bool(self.budget_exhausted),
            "queries": [dict(q) for q in self.queries],
        }


@dataclasses.dataclass(frozen=True)
class RetrievalPlan:
    """План поисковых действий (06C.1): запросы, порядок, типы источников."""
    queries: tuple[SearchQuery, ...] = ()
    needs_web: bool = False
    needs_chat_history: bool = False
    needs_primary_fetch: bool = False
    claim_text: str = ""
    plan_version: str = PLANNER_VERSION
    #: §3.1: проверяемые единицы составной новости (каждая получает попытку)
    claims: tuple[ClaimUnit, ...] = ()
    #: §3.1: ссылка на исходное сообщение/цитату (трассировка claim → пост)
    source_link: str = ""
    #: EVOL §1.5 (M6): claim_id → сообщение/автор, которому принадлежит
    #: проверяемая часть. Часть без установленной принадлежности остаётся с
    #: пустым анкором (приписывать «наверное этому» запрещено).
    claim_anchors: tuple[dict, ...] = ()
    #: S13 FACTCHECK-REQUEST-INTEGRITY: структурное происхождение предмета
    #: (material | request | mixed) и его кэш-идентичность. План строится
    #: ТОЛЬКО от уже установленного предмета; исходное сообщение повторно
    #: приоритетным текстом не выбирается.
    subject_origin: str = ""
    subject_fingerprint: str = ""
    #: S14: чат прогона — для per-chat effective-настроек бюджетов фактчека
    #: (chat override → global → default). Берётся из уже разрешённой цели,
    #: второго резолва чата планировщик не делает.
    chat_id: int | None = None

    def queries_for(self, claim_id: str) -> tuple[SearchQuery, ...]:
        """Запросы КОНКРЕТНОЙ части; непомеченные — только когда часть одна
        (ручной/legacy план), иначе один запрос пошёл бы всем частям."""
        labeled = tuple(q for q in self.queries if q.claim_id == claim_id)
        if labeled:
            return labeled
        if len(self.claims) <= 1:
            return tuple(q for q in self.queries if not q.claim_id)
        return ()



def _claim_terms(text: str, *, limit: int = 8) -> list[str]:
    """Ключевые термины клейма — ДЕТЕРМИНИРОВАННО по исходному порядку
    (W6: set-итерация давала плавающий порядок запросов между процессам).
    Токены в lowercase (поисковый запрос), без стоп-слов, дедуп.

    FC-SHORT-TOKENS: единый токенизатор с search_aggregator.content_terms
    (порог 2 симв., обозначения RTX/4060 и отрицание «не» выживают),
    поверх — стоп-слова factcheck_context._STOPWORDS."""
    from services.factcheck_context import _STOPWORDS
    from services.search_aggregator import content_terms
    return content_terms(text, limit=limit, stopwords=_STOPWORDS)


# ── FC-SEMQUERY (owner §3.3): generic синонимы/терминология ─────────────────
# Общие разговорные→книжные пары БЕЗ предметных терминов (работают на
# произвольной теме: медицина, история, экономика, технологии). Дают
# поисковику вторую формулировку того же смысла: в публикациях для широкой
# аудитории почти всегда разговорное слово, в проверяемых источниках —
# книжное. Никаких медицинских/тематических словарей.
_SYNONYM_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("всплеск", ("рост", "увеличение")),
    ("скачок", ("рост", "повышение")),
    ("рекорд", ("максимум", "рекордный")),
    ("болезнь", ("заболевание",)),
    ("заболели", ("заболеваемость",)),
    ("врачи", ("медики", "специалисты")),
    ("учёные", ("исследователи", "специалисты")),
    ("молодёжь", ("молодые",)),
    ("подорожал", ("рост", "цен")),
    ("подешевел", ("снижение", "цен")),
    ("вырос", ("рост",)),
    ("упал", ("снижение",)),
    ("запретили", ("запрет", "ограничение")),
    ("разрешили", ("разрешение",)),
    ("отменили", ("отмена",)),
    ("закрыли", ("закрытие",)),
    ("открыли", ("открытие",)),
    ("выпустил", ("выпуск", "запуск")),
)


def _expand_terms(terms: list[str], *, limit: int = 12) -> list[str]:
    """Дописать 1–2 generic-синонима для встретившихся слов (порядок
    детерминированный, дедуп, потолок ``limit``)."""
    out = list(terms)
    low = {t.lower() for t in out}
    for word, synonyms in _SYNONYM_GROUPS:
        if word in low:
            for syn in synonyms:
                if syn not in low and len(out) < limit:
                    out.append(syn)
                    low.add(syn)
    return out


#: SFC-12-09 residual (`fc-anchor`, 2.58.203): сколько ПЕРВЫХ содержательных
#: термов материала гарантированно уходит в запрос части, пришедшей из
#: склеенного вопроса. Следствие live-разбора 2.58.202: вопрос ссылался на
#: «эту традицию» и не называл предмет, поэтому запрос по вопросу уходил в
#: общий поиск и приносил страницы не по теме (claim c2 → cbinsights).
#: Это НЕ потолок запроса: термы вопроса добавляются как прежде, а длину
#: формулировки ограничивает существующий `_QUERY_MAX_CHARS`.
_MATERIAL_ANCHOR_TERMS = 3


def _material_anchor_terms(material_text: str) -> list[str]:
    """Предметный анкер материала: первые содержательные термы его начала.

    Детерминированно и без предметных словарей: анкер берётся из сохранённого
    материала (материал начинается с названия предмета), а не из списка
    стран/категорий. Нужен частям, пришедшим из вопроса: вопрос может
    ссылаться на «эту традицию», не называя предмет."""
    return _claim_terms(search_thesis_text(material_text),
                        limit=_MATERIAL_ANCHOR_TERMS)


def _with_material_anchor(terms: list[str],
                          anchor_terms: list[str]) -> list[str]:
    """Дописать анкер материала ПЕРЕД термами части.

    Существующий потолок термов (`[:10]`) применяется к термам вопроса до
    вызова, поэтому анкер не может быть вытеснен из запроса."""
    known = {str(term).lower() for term in terms}
    missing = [term for term in anchor_terms if str(term).lower() not in known]
    return missing + list(terms)


def _entities(text: str) -> list[str]:
    """Потенциальные именованные сущности: капитализированные токены НЕ в
    начале предложения (детерминированно, без LLM) + имена-аббревиатуры/
    тикеры (S&P, NASA, ЦБ)."""
    out: list[str] = []
    for match in _CAPITALIZED_RE.finditer(str(text or "")):
        token = match.group(0)
        if token.lower() not in {t.lower() for t in out}:
            out.append(token)
    for match in _ABBR_RE.finditer(str(text or "")):
        token = match.group(0)
        if token.lower() in {t.lower() for t in out}:
            continue
        out.append(token)
    return out[:4]


def _numeric_phrases(text: str) -> list[str]:
    """Числовые фразы с единицами (для numeric_verification)."""
    phrases: list[str] = []
    for match in _NUMERIC_PHRASE_RE.finditer(str(text or "")):
        phrase = match.group(0).strip()
        if phrase and any(ch.isdigit() for ch in phrase):
            phrases.append(phrase)
    return phrases[:3]


def _years(text: str) -> list[str]:
    years: list[str] = []
    for match in tf._YEAR_RE.finditer(str(text or "")):
        year = match.group(1)
        if year not in years:
            years.append(year)
    return years[:3]


#: FC-01.1/FC-02.2 (corrective 05.11.2026): собственные служебные обёртки
#: материала изображений (метки способа распознавания/инструментов) — не
#: тезис и не поисковые термы. Убираются ТОЛЬКО на поисковом пути; тексты
#: внутри обёрток остаются тезисом (для картинки это и есть утверждение).
#: Inline-совпадение: предложение-разбиение может отрезать метку от
#: закрывающей скобки, поэтому сбрасываются и строки-остатки меток.
_SEARCH_SERVICE_LABEL_RE = re.compile(
    r"Текст с изображения(?:\s+\d+)?[ \t]*"
    r"\(OCR, не слова автора\)[ \t]*:?"
    r"|Визуальное описание изображения(?:\s+\d+)?[ \t]*"
    r"\(результат модели;[^)]*\)[ \t]*:?")

_SEARCH_LABEL_PREFIXES = ("Текст с изображения",
                          "Визуальное описание изображения")


def search_thesis_text(text: str) -> str:
    """Тезис для ПОИСКОВОГО пути: без служебных обёрток OCR/vision-меток
    (FC-01.1: служебные данные хранятся отдельно от формулировки тезиса и
    никогда не считаются доказательством; FC-02.2: произвольный OCR-блок с
    техметками в публичный поисковик не уходит — запросы строятся от
    смысловых формулировок). Детерминированно, без LLM."""
    cleaned = _SEARCH_SERVICE_LABEL_RE.sub("", str(text or ""))
    lines = []
    for line in cleaned.splitlines():
        if line.strip().startswith(_SEARCH_LABEL_PREFIXES):
            continue          # строка-остаток метки (после разбиения на части)
        lines.append(line)
    return re.sub(r"\n{2,}", "\n", "\n".join(lines)).strip()


def _make_query(terms: list[str], intent: str, *, tail: str = "",
                quoted: str = "", claim_id: str = "",
                purpose: str = QUERY_PURPOSE_BASE) -> SearchQuery | None:
    """Собрать запрос; длину ограничивает композиционная граница.

    FCT-302 (S3): прежний ``text[:200]`` резал строку посередине слова и мог
    отрезать метрику/период/тикер в хвосте. Теперь:
    * при превышении лимита режем по границе слова;
    * якоря (цитата/метрика/период) сохраняются: при нехватке места
      урезаются обычные термы, а не хвост запроса;
    * общая граница композиции — ``_QUERY_MAX_CHARS`` (обоснованный верхний
      предел, а не «увеличить вслепую»).
    """
    parts = list(terms)
    if quoted:
        parts.insert(0, f"«{quoted}»")
    if tail:
        parts.append(tail)
    text = " ".join(p for p in parts if p)
    text = re.sub(r"\s{2,}", " ", text).strip()
    if len(text) > _QUERY_MAX_CHARS:
        essentials = [p for p in (f"«{quoted}»" if quoted else "", tail) if p]
        essence = " ".join(essentials).strip()
        if essence and len(essence) < _QUERY_MAX_CHARS:
            head_room = _QUERY_MAX_CHARS - len(essence) - 1
            head = _cut_on_word_boundary(" ".join(terms), head_room)
            text = (head + " " + essence).strip() if head else essence
        text = _cut_on_word_boundary(text, _QUERY_MAX_CHARS)
    if len(text) < 6:
        return None
    return SearchQuery(text=text, intent=intent,
                       claim_id=claim_id, purpose=purpose)


def _cut_on_word_boundary(text: str, limit: int) -> str:
    """Урезать строку до ``limit`` по границе слова (не рвать токен)."""
    value = str(text or "")
    if limit <= 0:
        return ""
    if len(value) <= limit:
        return value
    cut = value[:limit]
    space = cut.rfind(" ")
    if space > 0:
        cut = cut[:space]
    return cut.rstrip(" ,;:—-")


def build_retrieval_plan(decision, *,
                         claim_text: str | None = None,
                         max_queries: int | None = None,
                         subject_origin: str = "",
                         subject_fingerprint: str = "",
                         subject_anchor_tg_message_id: int | None = None,
                         subject_anchor_chat_id: int | None = None,
                         subject_author: str = "",
                         subject_request_text: str = "",
                         subject_material_text: str = "",
                         subject_full_material_text: str = "",
                         claim_source_type: str = "",
                         attribution_detected: bool = False,
                         assertion_kind_hint: str = "",
                         claim_valid_from: int | None = None,
                         claim_valid_to: int | None = None,
                         original_posted_at: int | None = None,
                         media_unverified: bool = False,
                         media_segments: tuple[str, ...] = (),
                         media_elements: tuple[dict, ...] = (),
                         ) -> RetrievalPlan | None:
    """SuitabilityDecision/ClaimItem → план поисковых действий.

    Gate/планировщик OFF (default) или проверять нечего → None — вызывающий
    не выполняет НИКАКИХ платных запросов (OFF-паритет). ``max_queries=None``
    → адаптивный бюджет по числу частей (§3.2); явное число — потолок
    вызывающего. Никогда не бросает.

    S13 FACTCHECK-REQUEST-INTEGRITY: ``claim_text`` — УЖЕ установленный
    предмет проверки (CheckSubject), а не исходная публикация. Планировщик не
    выбирает исходное сообщение повторно: без предмета план не строится.
    ``subject_origin``/``subject_fingerprint`` — структурный провенанс и
    кэш-идентичность; ``subject_anchor_tg_message_id``/``subject_author`` —
    анкор частей, происходящих из запроса пользователя (не из материала).

    BGS-01: контекст чата (участники) планировщику больше НЕ передаётся —
    у него нет доступа к именам, поэтому обязательная деперсонализация
    запроса не может быть возвращена «по привычке».

    SFC-12-09 residual (`fc-anchor`): ``subject_full_material_text`` — полный
    сохранённый материал предмета (а не только вошедшая часть). Он остаётся
    источником ПРЕДМЕТНОГО АНКЕРА для запроса части, пришедшей из вопроса,
    когда сам вопрос называет предмет только как «эту традицию». Без
    параметра (старые вызывающие) анкер берётся из ``subject_material_text``,
    поэтому поведение прежних планов не меняется."""
    if not planner_enabled():
        return None
    try:
        return _build_plan_inner(decision, claim_text=claim_text,
                                 max_queries=max_queries,
                                 subject_origin=subject_origin,
                                 subject_fingerprint=subject_fingerprint,
                                 subject_anchor_tg_message_id=(
                                     subject_anchor_tg_message_id),
                                 subject_anchor_chat_id=(
                                     subject_anchor_chat_id),
                                 subject_author=subject_author,
                                 subject_request_text=subject_request_text,
                                 subject_material_text=subject_material_text,
                                 subject_full_material_text=(
                                     subject_full_material_text),
                                 claim_source_type=claim_source_type,
                                 attribution_detected=attribution_detected,
                                 assertion_kind_hint=assertion_kind_hint,
                                 claim_valid_from=claim_valid_from,
                                 claim_valid_to=claim_valid_to,
                                 original_posted_at=original_posted_at,
                                 media_unverified=media_unverified,
                                 media_segments=media_segments,
                                 media_elements=media_elements)
    except Exception:
        logger.warning("[factcheck_planner] plan build failed", exc_info=True)
        return None


def _unit_key(text: str) -> str:
    """Ключ сравнения единицы: нормализованные пробелы без завершающей
    пунктуации (SFC-12-09: склеенный вопрос сравнивается с предложениями
    предмета)."""
    return " ".join(str(text).lower().split()).rstrip(".!?;…")


def _request_glued_keys(claim: str, request_text: str) -> set[str]:
    """Ключи предложений запроса, склеенных с материалом в предмете.

    SFC-12-09 residual (`fc-anchor`): `_subject_from_decision` соединяет
    `material_part` и `request_part` одиночным пробелом; если материал не
    заканчивается терминатором, вопрос не становится отдельным предложением
    предмета. Именно такая часть получает собственный запрос, который без
    предметного анкера материала уходит в общий поиск."""
    if not request_text:
        return set()
    claim_keys = {_unit_key(sentence) for sentence in re.split(
        r"(?<=[.!?;])\s+", search_thesis_text(claim)) if sentence.strip()}
    request_sentences = [sentence.strip() for sentence in re.split(
        r"(?<=[.!?;])\s+", " ".join(str(request_text).split()))
        if sentence.strip()]
    return {_unit_key(sentence) for sentence in request_sentences
            if _unit_key(sentence) not in claim_keys}


# ── R05-FC (FC-02): границы фрагментов, отношения, смысловые дубли ──────────

#: Символы-эмоции/реакции в начале строки — не часть тезиса.
_DECOR_PREFIX_RE = re.compile(r"^[\s\u200b-\u200f\uFE0F\u2600-\u27BF"
                              r"\U0001F000-\U0001FAFF]+")
_OCR_LABEL_SPLIT_RE = re.compile(
    r"^\s*(Текст с изображения\s*\d*\s*\(OCR[^)]*\)|"
    r"Визуальное описание изображения\s*\d*\s*\([^)]*\))\s*:\s*(.*)$",
    re.IGNORECASE | re.DOTALL)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")
_VERB_LIKE_RE = re.compile(
    r"\b[а-яёa-z]{3,}(?:л|ла|ло|ли|ет|ют|ит|ат|ят|ал|ала|али|ила|или|"
    r"ела|ели|алось|илось|ается|яется|ется|ются|ся|тся|ться)\b",
    re.IGNORECASE)
_STARTS_PREDICATE_RE = re.compile(
    r"^(?:не\s+|ни\s+)?[а-яёa-z]{3,}(?:л|ла|ло|ли|ет|ют|ит|ат|ят|ал|"
    r"ала|али|ила|или|ела|ели|ся|тся|ться)\b", re.IGNORECASE)
_ADJECTIVE_LIKE_RE = re.compile(
    r"[а-яё]{4,}(?:ый|ий|ая|яя|ое|ее|ые|ие|ую|юю|ого|его|ому|ему|"
    r"ым|им|ых|их|ыми|ими)\b", re.IGNORECASE)
_AGE_RE = re.compile(
    r"\b\d{1,2}\s*[- ]?\s*летн\w*(?:\s+[А-ЯЁа-яёA-Za-z-]+){0,2}",
    re.IGNORECASE)
_PERIOD_PHRASE_RE = re.compile(
    r"\b(?:с|со)\s+(?:\d{1,2}\s+)?[^\s,;.]+\s+\d{4}"
    r"(?:\s*года?)?\s+по\s+(?:\d{1,2}\s+)?[^\s,;.]+"
    r"\s+\d{4}(?:\s*года?)?", re.IGNORECASE)
_QUALIFIER_RE = re.compile(
    r"(?<!\w)(?:с|со|без|при)\s+([А-ЯЁа-яёA-Za-z-]+"
    r"(?:\s+[А-ЯЁа-яёA-Za-z-]+){1,4})",
    re.IGNORECASE)
_SIGNATURE_DASH_RE = re.compile(r"[—–|]|\s-\s")
_SIGNATURE_ASK_RE = re.compile(
    r"(?i)(?:автор|подпис|канал|кто\s+вед[её]т|принадлеж|источник\s+подписи)")
_PROMO_RE = re.compile(
    r"(?i)^\s*(?:реклама|промокод|подписывайт\w*|подписывайтесь|"
    r"читайте\s+также|переходите|жми\b|спонсор|партн[её]рск\w*\s+материал)")
_URL_ONLY_RE = re.compile(r"^\s*https?://\S+\s*$", re.IGNORECASE)


def _strip_leading_decor(text: str) -> str:
    value = str(text or "").strip()
    guard = 0
    while value and guard < 64:
        guard += 1
        ch = value[0]
        cat = unicodedata.category(ch)
        if ch.isspace() or cat[0] in ("S", "C", "M"):
            value = value[1:]
            continue
        if ord(ch) >= 0x1F000:
            value = value[1:]
            continue
        break
    return value.strip()


def _is_reaction_only(text: str) -> bool:
    rest = _strip_leading_decor(text)
    core = re.sub(r"[^\w\d]+", "", rest, flags=re.UNICODE)
    return len(core) < 3


_SHORT_PREDICATE_RE = re.compile(
    r"(?i)(?<!\w)[а-яёa-z]{4,}(?:ен|ён|ан|ян|т|та|то|ты|ены|ана|ано|"
    r"аны|ова|ово|ево|ится|ется|ются|ут|ют|ал|ала|али|ила|или|ило|"
    r"ился|илась|ились)(?!\w)")
_PRONOUN_SUBJECT_RE = re.compile(
    r"(?i)^(?:я|ты|он|она|оно|они|мы|вы|это)\b")


def _is_standalone_commentary(text: str, request_text: str = "") -> bool:
    """Короткая самостоятельная реакция/междометие/слоган/подпись/emoji.

    R05-FC (FC-02): исключаем такие фрагменты в ЛЮБОЙ позиции (не только в
    хвосте), но НЕ трогаем настоящие короткие фактические утверждения:
    copular через тире («Москва — столица России.»), причастные/глагольные
    предикаты («Работы завершены.», «Женщину оправдали.»), предложения с
    субъектом-местоимением, числами/сущностями. Явный вопрос о
    подписи/авторе сохраняет подпись/реакцию. Никаких словарей каналов.
    """
    rest = _strip_leading_decor(str(text or "")).strip()
    if not rest:
        return True
    req = str(request_text or "")
    if req and _SIGNATURE_ASK_RE.search(req) \
            and _request_mentions_fragment(req, rest):
        return False
    if _is_reaction_only(rest):
        return True
    if _looks_like_signature_block(rest, req):
        return True
    if _looks_like_promo_block(rest, req):
        return True
    words = re.findall(r"[\wа-яёА-ЯЁ]+", rest.lower())
    if len(words) > 4:
        return False
    # Короткое восклицание без имени/числа/тире с единственным содержательным
    # термином — структурная реакция/слоган/CTA («Круто!», «Подпишись!»,
    # «Всё будет хорошо!»), а не проверяемое утверждение (FC-02).
    if (rest.endswith("!") and not _entities(rest)
            and not re.search(r"\d|[—–]", rest)
            and len(_content_keys(rest)) <= 1):
        return True
    if (_has_predicate(rest) or _SHORT_PREDICATE_RE.search(rest)
            or re.search(r"[—–]", rest) or re.search(r"\d", rest)
            or _entities(rest) or _PRONOUN_SUBJECT_RE.match(rest)):
        return False
    # Однословный клейм-имя («Маша») — не реакция; короткие междометия
    # («Увы.», «Нет.») остаются reaction-only по длине/структуре.
    if len(words) == 1 and len(re.sub(r"[^\w]", "", rest, flags=re.UNICODE)) >= 4:
        return False
    keys = _content_keys(rest)
    if len(keys) <= 1:
        return True
    # Короткий восклицательный слоган без фактического предиката/субъекта.
    if rest.endswith("!") and len(words) <= 3:
        return True
    return False


def _predicate_keys(text: str) -> set[str]:
    """Основы глагольных словоформ (для смыслового слияния пересказов)."""
    out: set[str] = set()
    for word in re.findall(r"[0-9a-zA-Zа-яёА-ЯЁ]+", str(text or "")):
        if len(word) < 3:
            continue
        if _VERB_LIKE_RE.fullmatch(word):
            key = term_key(word)
            if key:
                out.add(key)
    return out


def _content_keys(text: str) -> list[str]:
    """Ключи содержательных терминов (для смыслового дублирования)."""
    from services.factcheck_context import _STOPWORDS
    from services.search_aggregator import content_terms
    out: list[str] = []
    for word in content_terms(text, limit=None, stopwords=_STOPWORDS):
        key = term_key(word)
        if key and key not in out:
            out.append(key)
    return out


def _digit_tokens(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", str(text or "")))


def _request_mentions_fragment(request_text: str, fragment: str) -> bool:
    req = str(request_text or "").strip()
    if not req:
        return False
    if _SIGNATURE_ASK_RE.search(req):
        # Явная просьба об авторе/подписи — не исключаем такой фрагмент.
        if not fragment or not _content_keys(fragment):
            return True
        return True
    req_keys = set(_content_keys(req))
    frag_keys = set(_content_keys(fragment))
    return bool(req_keys & frag_keys)


def _looks_like_signature_block(block: str, request_text: str) -> bool:
    text = str(block or "").strip()
    if not text or len(text) > 120:
        return False
    if _request_mentions_fragment(request_text, text) and _SIGNATURE_ASK_RE.search(
            str(request_text or "")):
        return False
    words = re.findall(r"[\wа-яёА-ЯЁ]+", text.lower())
    if len(words) > 9:
        return False
    decorated = bool(_DECOR_PREFIX_RE.match(text))
    has_dash = bool(_SIGNATURE_DASH_RE.search(text))
    # R05-FC (FC-02): подпись канала без ведущей декорации («W — значит
    # White.») распознаётся только по очень короткому латинскому/цифровому
    # маркеру перед тире (1–2 символа). Обычные фактические copular-клаймы
    # («Илон Маск — основатель Tesla.», «OpenAI — разработчик ChatGPT.»,
    # «Apple — американская компания.») не становятся подписью.
    short_mark = bool(re.search(
        r"(?:^|\s)[A-Za-z0-9]{1,2}\s*[—–|-]\s*", text))
    signature_shape = bool(has_dash and short_mark)
    return bool((decorated or signature_shape)
                and (has_dash or len(words) <= 6))


def _looks_like_promo_block(block: str, request_text: str) -> bool:
    text = str(block or "").strip()
    if not text:
        return False
    if _request_mentions_fragment(request_text, text):
        return False
    if _PROMO_RE.search(text) or _URL_ONLY_RE.match(text):
        return True
    if "t.me/" in text.lower() and len(text) <= 140:
        return True
    return False


def _split_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"[ \t]+", " ", str(text or "")).strip()
    if not cleaned:
        return []
    return [s.strip() for s in _SENTENCE_SPLIT_RE.split(cleaned) if s.strip()]


def _has_predicate(text: str) -> bool:
    return bool(_VERB_LIKE_RE.search(str(text or "")))


def _split_clauses(sentence: str) -> list[str]:
    """Разделить предложение на самостоятельные клаузы, НЕ теряя субъект и
    сказуемое (R05-FC FC-02).

    Делим только по точке с запятой и перед противительным союзом «а/но/однако»
    с собственным сказуемым. Сочинение через «и» не дробим: в русском вторая
    часть обычно опускает общее подлежащее/модальность, и отдельный фрагмент
    терял контекст («обвиняли …, и не соблюдала …» → бессубъектное «не
    соблюдала»). Если вторая часть всё же самостоятельна (своё подлежащее),
    её можно проверить в составе общего предложения — тезис не теряет смысл.
    """
    base = str(sentence or "").strip()
    if not base:
        return []
    out: list[str] = []
    for chunk in re.split(r"\s*;\s*", base):
        chunk = chunk.strip()
        if not chunk:
            continue
        pieces = [p.strip() for p in re.split(
            r",\s+(?=(?:а|но|однако|при\s+этом)\b)",
            chunk, flags=re.IGNORECASE) if p.strip()]
        merged: list[str] = []
        for piece in pieces:
            if (merged and re.match(r"^(?:а|но|однако|при\s+этом)\b",
                                    piece, re.IGNORECASE)
                    and not _has_predicate(piece)):
                merged[-1] = merged[-1] + ", " + piece
            else:
                merged.append(piece)
        out.extend(merged)
    return [p for p in out if p.strip()]


def _relation_phrases(clause: str) -> tuple[str, ...]:
    """Выделить упоминания ключевых отношений (возраст, период,
    квалифицирующий признак) как метаданные фрагмента, НЕ отдельные тезисы."""
    found: list[str] = []
    for regex in (_PERIOD_PHRASE_RE, _AGE_RE):
        for match in regex.finditer(str(clause or "")):
            phrase = match.group(0).strip(" ,;")
            if phrase and phrase not in found:
                found.append(phrase)
    for match in _QUALIFIER_RE.finditer(str(clause or "")):
        phrase = match.group(0).strip(" ,;")
        if re.search(r"\b\d{4}\b", phrase):
            continue
        if not _ADJECTIVE_LIKE_RE.search(phrase):
            continue
        if phrase and phrase not in found:
            found.append(phrase)
    return tuple(found)


def _extract_relation_fragments(sentence: str, *, kind: str,
                                base_offset: int = 0) -> list[dict]:
    """Разбить предложение на клаузы; отношения сохраняются метаданными.

    Текст каждой единицы — сама клауза целиком: модальность («обвиняли»),
    отрицание, дата и субъект не теряются. Возраст/период/квалифицирующий
    признак попадают в ``relation_phrases`` для поиска и трассы, но не
    становятся бессмысленными самостоятельными тезисами.
    """
    sentence = str(sentence or "").strip()
    if not sentence:
        return []
    results: list[dict] = []
    for clause in _split_clauses(sentence):
        clause = clause.strip(" ,;")
        if not clause:
            continue
        results.append({
            "text": clause,
            "kind": kind,
            "source_fragment": clause,
            "context_text": sentence,
            "relation_phrases": _relation_phrases(clause),
            "start": base_offset,
            "end": base_offset + len(clause),
        })
    if not results:
        results.append({
            "text": sentence,
            "kind": kind,
            "source_fragment": sentence,
            "context_text": sentence,
            "relation_phrases": _relation_phrases(sentence),
            "start": base_offset,
            "end": base_offset + len(sentence),
        })
    return results

def _extract_claim_fragments(claim: str, request_text: str = "") -> list[dict]:
    """Структурные границы публикации: заголовок/абзац/цитата/подпись/OCR.

    Возвращает фрагменты с видом и исходными диапазонами. Реакции, подпись
    канала и рекламная обвязка исключаются, если пользователь прямо не
    спрашивает о них. Никаких словарей каналов/географии.
    """
    raw = str(claim or "").replace("\r\n", "\n").replace("\r", "\n")
    if not raw.strip():
        return []
    # поисковый тезис убирает служебные OCR/vision-метки, но вид блока нужен
    paragraphs = [p for p in re.split(r"\n\s*\n", raw) if p.strip()]
    # отдельная строка-подпись/реклама в конце документа
    while paragraphs and (
            _looks_like_signature_block(paragraphs[-1], request_text)
            or _looks_like_promo_block(paragraphs[-1], request_text)):
        paragraphs.pop()
    blocks: list[tuple[str, str]] = []  # (text, base kind)
    first_block = True
    pending_kind = ""
    for para in paragraphs:
        lines = [line.strip() for line in para.splitlines() if line.strip()]
        for line in lines:
            label_match = _OCR_LABEL_SPLIT_RE.match(line)
            if label_match:
                label = label_match.group(1)
                body = label_match.group(2).strip()
                kind = ("ocr_block" if label.lower().startswith("текст")
                        else "vision_block")
                if body:
                    blocks.append((body, kind))
                else:
                    pending_kind = kind
                first_block = False
                continue
            if line.startswith(">"):
                value = _strip_leading_decor(line.lstrip("> ").strip())
                if value and not _is_reaction_only(value):
                    blocks.append((value, "quote"))
                first_block = False
                pending_kind = ""
                continue
            value = _strip_leading_decor(line)
            if not value or _is_reaction_only(value):
                continue
            if _is_standalone_commentary(value, request_text):
                continue
            if _looks_like_promo_block(value, request_text):
                continue
            if pending_kind:
                blocks.append((value, pending_kind))
                pending_kind = ""
                first_block = False
                continue
            kind = ("heading" if first_block
                    and not value.rstrip().endswith((".", "!", "?", "…"))
                    else "paragraph")
            # heading также по отдельной короткой первой строке без терминатора
            if first_block and len(value) <= 160:
                kind = "heading"
            blocks.append((value, kind))
            first_block = False
    fragments: list[dict] = []
    offset = 0
    for text, kind in blocks:
        sentences = _split_sentences(text) or [text]
        for sentence in sentences:
            if _looks_like_signature_block(sentence, request_text) \
                    and kind != "heading":
                continue
            if _is_standalone_commentary(sentence, request_text):
                continue
            if _looks_like_promo_block(sentence, request_text):
                continue
            if not sentence.strip():
                continue
            frag_kind = kind
            if sentence.rstrip().endswith("?"):
                frag_kind = "question"
            elif kind == "paragraph" and _OCR_LABEL_SPLIT_RE.match(sentence):
                frag_kind = "ocr_block"
            sentence_pos = sentences.index(sentence)
            for rel in _extract_relation_fragments(
                    sentence, kind=frag_kind, base_offset=offset):
                rel["range_start"] = offset
                rel["range_end"] = offset + len(sentence)
                rel["sentence_index"] = sentence_pos
                rel["sentence_count"] = len(sentences)
                fragments.append(rel)
            offset += len(sentence) + 1
    return fragments


_DEDUPE_MODAL_RE = re.compile(
    r"(?i)(?<!\w)(?:обвиня\w*|установлен\w*|по\s+мнению|по\s+версии|"
    r"мог\w*|может|могут|якобы|будто|должен\w*|обязан\w*|"
    r"alleged\w*|could|might|may)(?!\w)")
def _dedupe_signature(text: str) -> tuple:
    """Структурный отпечаток безопасного слияния дублей: полярность
    (частица «не» и приставка не-: виновной/невиновной), модальность и
    именованный субъект не должны различаться."""
    value = str(text or "")
    low = value.lower().replace("ё", "е")
    words = re.findall(r"[0-9a-zа-я]+", low)
    lexical_neg = frozenset(
        term_key(w[2:]) for w in words
        if w.startswith("не") and len(w) > 4
        and term_key(w[2:]))
    polarity = (bool(_detect_negation(value)), lexical_neg)
    return (
        polarity,
        frozenset(term_key(m.group(0))
                  for m in _DEDUPE_MODAL_RE.finditer(value)),
        frozenset(term_key(e) for e in _entities(value)),
    )


def _dedupe_token(word: str) -> str:
    """Полный нормализованный токен для сравнения аргументов (без клипа
    ``term_key`` до 6 символов, иначе «гражданина»/«гражданку»,
    «материалы»/«материю», «Иванова»/«Ивановича» схлопываются)."""
    return str(word or "").lower().replace("ё", "е")


def _dedupe_args(text: str) -> tuple[set[str], set[str], set[str]] | None:
    """(subject, object, extra) содержательные токены вокруг сказуемого.

    Используется только для смыслового слияния: разные подлежащие
    (Иванов/Петров), дополнения (инженера/врача, мужчину/женщину) и
    лексическая полярность не должны схлопываться в один тезис.
    """
    from services.factcheck_context import _STOPWORDS
    stop = {str(w).lower() for w in _STOPWORDS}
    words = [w for w in re.findall(
        r"[0-9a-zа-я]+", str(text or "").lower().replace("ё", "е"))
        if len(w) >= 3 and w not in stop
        and w not in ("не", "ни", "нет")]
    if not words:
        return None
    preds = [i for i, w in enumerate(words) if _VERB_LIKE_RE.fullmatch(w)]
    if not preds:
        return None
    first, last = preds[0], preds[-1]
    before = [_dedupe_token(w) for w in words[:first] if _dedupe_token(w)]
    after = [_dedupe_token(w) for w in words[last + 1:] if _dedupe_token(w)]
    if after:
        subject, obj = set(before), set(after)
    else:
        subject, obj = set(), set(before)
    extra = set(subject) | set(obj)
    return subject, obj, extra


def _raw_object_words(text: str) -> list[tuple[str, bool]]:
    """(словоформа, можно_как_нарицательное) для дополнения.

    Собственные имена в середине предложения (капитализированные токены)
    не считаются уверенным человек-термином: «Братов/Иванова» остаются
    неизвестными, пока объект не совпадёт точно.
    """
    from services.factcheck_context import _STOPWORDS
    stop = {str(w).lower() for w in _STOPWORDS}
    entries: list[tuple[int, str, bool]] = []
    for idx, raw in enumerate(re.findall(
            r"[0-9A-Za-zА-Яа-яЁё]+", str(text or ""))):
        low = raw.lower().replace("ё", "е")
        if len(low) < 3 or low in stop or low in ("не", "ни", "нет"):
            continue
        # Капитализация в начале предложения не делает слово именем
        # собственным; капитализация внутри предложения — делает.
        safe_common = idx == 0 or not raw[0].isupper()
        entries.append((idx, low, safe_common))
    if not entries:
        return []
    words = [entry[1] for entry in entries]
    preds = [i for i, w in enumerate(words) if _VERB_LIKE_RE.fullmatch(w)]
    if not preds:
        return []
    first, last = preds[0], preds[-1]
    chosen = entries[last + 1:] if last + 1 < len(entries) else entries[:first]
    return [(entry[1], entry[2]) for entry in chosen]


#: Уверенные человек-термины: только точные словоформы с известным родом.
#: Неизвестные/собственные/неодушевлённые формы не получают рода и не
#: допускают short-summary слияние. (generic=True — родовой термин вроде
#: «женщина/мужчина/гражданин», который может пересказывать роль.)
_PERSON_TERMS: tuple[tuple[re.Pattern, str, bool], ...] = tuple(
    (re.compile(pattern), gender, generic)
    for pattern, gender, generic in (
        (r"женщин(?:а|ы|е|у|ой|ам|ами|ах)?", "f", True),
        (r"девушк(?:а|и|е|у|ой|ам|ами|ах)?", "f", True),
        (r"гражданк(?:а|и|е|у|ой|ам|ами|ах)?", "f", True),
        (r"мужчин(?:а|ы|е|у|ой|ам|ами|ах)?", "m", True),
        (r"юнош(?:а|и|е|у|ей|ам|ами|ах)?", "m", True),
        (r"гражданин|гражданина|гражданину|гражданином|гражданине|"
         r"граждане", "m", True),
        (r"мать|матери|матерью|матерей|матерям|матерями|матерях", "f", False),
        (r"отец|отца|отцу|отцом|отце|отцы|отцов|отцам|отцами|отцах",
         "m", False),
        (r"брат|брата|брату|братом|брате|братья|братьев|братьям|"
         r"братьями|братьях", "m", False),
        (r"сестра|сестры|сестре|сестру|сестрой|сестер|сестрам|"
         r"сестрами|сестрах", "f", False),
        (r"сын|сына|сыну|сыном|сыне|сыновья|сыновей|сыновьям|"
         r"сыновьями|сыновьях", "m", False),
        (r"дочь|дочери|дочерью|дочерей|дочерям|дочерьми|дочерях|"
         r"дочка|дочки|дочке|дочку|дочкой", "f", False),
        (r"девочка|девочки|девочке|девочку|девочкой|девочек|девочкам|"
         r"девочками|девочках", "f", False),
        (r"мальчик|мальчика|мальчику|мальчиком|мальчике|мальчики|"
         r"мальчиков|мальчикам|мальчиками|мальчиках", "m", False),
    ))


def _person_term_info(word: str) -> tuple[str, bool] | None:
    """(род, generic?) для уверенного человек-термина, иначе None."""
    low = str(word or "").lower().replace("ё", "е")
    for pattern, gender, generic in _PERSON_TERMS:
        if pattern.fullmatch(low):
            return gender, generic
    return None

def _generic_object_gender(text: str) -> str | None:
    for word, safe_common in _raw_object_words(text):
        if not safe_common:
            continue
        info = _person_term_info(word)
        if info and info[1]:
            return info[0]
    return None


def _object_person_infos(text: str) -> list[tuple[str, bool]]:
    out: list[tuple[str, bool]] = []
    for word, safe_common in _raw_object_words(text):
        if not safe_common:
            continue
        info = _person_term_info(word)
        if info:
            out.append(info)
    return out


def _object_has_gender(text: str, gender: str) -> bool:
    """Есть ли в дополнении уверенный человек-термин того же рода.

    Неизвестные/собственные фамилии и неодушевлённые объекты сюда не
    попадают: для них слияние допустимо только при точном равенстве объекта.
    Если уверенные человек-термины есть, их род должен быть единым и
    совпадать с generic-родом короткого финала.
    """
    infos = _object_person_infos(text)
    if not infos:
        return False
    genders = {info[0] for info in infos}
    return len(genders) == 1 and genders == {gender}


def _object_person_gate_compatible(text: str, old_text: str) -> bool:
    """Гейт человек-терминов для всех merge-веток: при наличии уверенного
    термина с другой стороны должен быть уверенный термин того же рода;
    неизвестные/собственные/неодушевлённые объекты не смешиваются с людьми."""
    left = _object_person_infos(text)
    right = _object_person_infos(old_text)
    if not left and not right:
        return True
    if not left or not right:
        return False
    left_genders = {info[0] for info in left}
    right_genders = {info[0] for info in right}
    return (len(left_genders) == 1 and len(right_genders) == 1
            and left_genders == right_genders)


def _adverb_like_token(token: str) -> bool:
    return bool(re.search(r"(?:о|е|ью|ски|ому|ему|ем)$",
                          str(token or "").lower()))


def _dedupe_args_compatible(text: str, old_text: str,
                            kind_text: str, kind_old: str) -> bool:
    # Заголовок и короткая финальная строка об одном событии могут быть
    # пересказом одного тезиса, но НЕ обходят проверку субъекта/объекта:
    # «Иванов/Петров», «инженера/врача», «мужчину/женщину» остаются разными.
    heading_pair = (
        (kind_text == "heading") != (kind_old == "heading")
        and min(len(str(text or "")), len(str(old_text or ""))) <= 35)
    left = _dedupe_args(text)
    right = _dedupe_args(old_text)
    if left is None or right is None:
        return True
    subj_l, obj_l, _ = left
    subj_r, obj_r, _ = right
    if not _object_person_gate_compatible(text, old_text):
        return False
    # Дополнение должно совпадать; допустимо только адвербиальное уточнение.
    if obj_l != obj_r:
        shared = obj_l & obj_r
        only_l = obj_l - obj_r
        only_r = obj_r - obj_l
        if not shared:
            # Заголовок + короткая бессубъектная финальная строка могут
            # пересказывать объект уверенным generic-человеком («мать» →
            # «Женщину оправдали»). Неизвестные/собственные/неодушевлённые
            # объекты, разные роли и конфликт с субъектом запрещены.
            short_summary = False
            if heading_pair and bool(subj_l) != bool(subj_r):
                if not subj_l:
                    short_text, long_text = text, old_text
                    short_obj, long_subj = obj_l, subj_r
                else:
                    short_text, long_text = old_text, text
                    short_obj, long_subj = obj_r, subj_l
                summary_gender = _generic_object_gender(short_text)
                short_summary = bool(
                    summary_gender
                    and not (short_obj & long_subj)
                    and _object_has_gender(long_text, summary_gender))
            if not short_summary:
                return False
        else:
            raw_l = [w for w in re.findall(r"[0-9a-zа-я]+",
                                          str(text or "").lower().replace("ё", "е"))]
            raw_r = [w for w in re.findall(r"[0-9a-zа-я]+",
                                          str(old_text or "").lower().replace("ё", "е"))]
            if only_l and not all(any(k == _dedupe_token(w)
                                      and _adverb_like_token(w)
                                      for w in raw_l) for k in only_l):
                return False
            if only_r and not all(any(k == _dedupe_token(w)
                                      and _adverb_like_token(w)
                                      for w in raw_r) for k in only_r):
                return False
    # Подлежащее: одно может быть опущено/уточнено, но не заменено.
    if subj_l and subj_r and subj_l != subj_r:
        if not (subj_l <= subj_r or subj_r <= subj_l):
            return False
    return True


def _dedupe_fragments(fragments: list[dict]) -> list[dict]:
    """Объединить смысловые дубликаты, сохранив исходные фрагменты.

    Дублирование по смыслу — детерминированное: точное совпадение,
    вложенность/пересказ краткой строкой и высокая близость основ при
    совместимых числах/датах, одинаковой полярности/модальности и
    совместимом субъекте. Противоположные утверждения (с «не»/без него)
    и разные субъекты никогда не склеиваются.
    """
    result: list[dict] = []
    for frag in fragments:
        text = " ".join(str(frag.get("text") or "").split()).strip()
        if not text:
            continue
        norm = text.lower().rstrip(".!?;…")
        keys = set(_content_keys(text))
        digits = _digit_tokens(text)
        sig = _dedupe_signature(text)
        merged = False
        for existing in result:
            old_text = existing["text"]
            old_norm = old_text.lower().rstrip(".!?;…")
            old_digits = _digit_tokens(old_text)
            old_sig = _dedupe_signature(old_text)
            if digits and old_digits and digits != old_digits:
                continue
            if sig[0] != old_sig[0] or sig[1] != old_sig[1]:
                continue
            if sig[2] and old_sig[2] and not (sig[2] & old_sig[2]):
                continue
            if ((frag.get("kind") == "relation"
                 or existing.get("kind") == "relation")
                    and norm != old_norm):
                continue
            if ((str(frag.get("kind") or "") == "question"
                 or str(existing.get("kind") or "") == "question")
                    and norm != old_norm):
                continue
            if norm == old_norm or norm in old_norm or old_norm in norm:
                if not _dedupe_args_compatible(
                        text, old_text, str(frag.get("kind") or ""),
                        str(existing.get("kind") or "")):
                    continue
                existing["source_fragments"] = tuple(dict.fromkeys(
                    tuple(existing.get("source_fragments") or (old_text,))
                    + tuple(frag.get("source_fragments") or (text,))
                    + (text, frag.get("source_fragment") or "")))
                # более информативный текст-представитель
                if len(norm) > len(old_norm):
                    existing["text"] = text
                merged = True
                break
            old_keys = set(_content_keys(old_text))
            if not keys or not old_keys:
                continue
            shared = keys & old_keys
            if not shared:
                continue
            small, large = ((keys, old_keys) if len(keys) <= len(old_keys)
                            else (old_keys, keys))
            # краткий пересказ (<=4 терминов) с общим предикатом/темой и не
            # более одного нового термина — тот же тезис
            pred_small = shared & _predicate_keys(
                text if len(keys) <= len(old_keys) else old_text)
            pred_large = shared & _predicate_keys(
                old_text if len(keys) <= len(old_keys) else text)
            if (len(small) <= 4 and len(small - large) <= 2
                    and len(shared) >= 1
                    and pred_small and pred_large
                    and (len(shared) / max(1, len(large)) >= 0.34
                         or len(small - large) <= 1)):
                if not _dedupe_args_compatible(
                        text, old_text, str(frag.get("kind") or ""),
                        str(existing.get("kind") or "")):
                    continue
                existing["source_fragments"] = tuple(dict.fromkeys(
                    tuple(existing.get("source_fragments") or (old_text,))
                    + tuple(frag.get("source_fragments") or (text,))
                    + (text, frag.get("source_fragment") or "")))
                merged = True
                break
        if not merged:
            source_fragments = tuple(dict.fromkeys(
                tuple(frag.get("source_fragments") or ())
                + (text, frag.get("source_fragment") or "")))
            result.append({
                **frag,
                "text": text,
                "source_fragments": tuple(s for s in source_fragments if s),
            })
    return result


def _claim_unit_fragments(items, claim: str, request_text: str = "") -> list[dict]:
    """Единицы проверки с сохранением границ и исходных фрагментов."""
    claim_thesis = search_thesis_text(claim).strip()
    claim_low = claim_thesis.lower()
    item_frags: list[dict] = []
    for item in items or ():
        text = search_thesis_text(
            str(getattr(item, "text", "") or "")).strip()
        if not text:
            continue
        if claim_thesis and text.lower() not in claim_low:
            continue
        if getattr(item, "verifiable", True) is False:
            continue
        item_frags.extend(_extract_claim_fragments(text, request_text))
    parse_claim = str(claim or "")
    if request_text:
        request_clean = " ".join(str(request_text).split())
        # SFC-12-09 / R05-FC: структурно известный вопрос выносится из
        # склеенного материала в собственную единицу с границей kind=question.
        if request_clean:
            pattern = re.compile(re.escape(request_clean), re.IGNORECASE)
            if pattern.search(parse_claim):
                parse_claim = pattern.sub(" ", parse_claim, count=1).strip()
    all_frags = _extract_claim_fragments(parse_claim, request_text)
    if not item_frags or (
            len(item_frags) == 1
            and item_frags[0]["text"].lower() == claim_low):
        result = all_frags
    else:
        result = list(item_frags)
        covered = [" ".join(f["text"].lower().split()) for f in result]
        for frag in all_frags:
            low = " ".join(frag["text"].lower().split())
            if low == claim_low:
                continue
            if any(low in c or c in low for c in covered):
                continue
            result.append(frag)
            covered.append(low)
    if request_text:
        request_sentences = [
            s.strip() for s in re.split(
                r"(?<=[.!?;])\s+", " ".join(str(request_text).split()))
            if s.strip()]
        matched = {_unit_key(f["text"]) for f in result}
        for sentence in request_sentences:
            key = _unit_key(sentence)
            if key and key not in matched:
                result.append({
                    "text": sentence, "kind": "question",
                    "source_fragment": sentence,
                    "range_start": 0, "range_end": len(sentence)})
                matched.add(key)
    return _dedupe_fragments(result)


def _claim_units(items, claim: str, *, cap: int | None = None,
                 request_text: str = "") -> list[str]:
    """FC-SEMQUERY / R05-FC: самостоятельные проверяемые части для запросов.

    Границы заголовка/абзаца/цитаты/подписи/элемента альбома/вопроса
    сохраняются; внутри предложения выделяются самостоятельные отношения
    (возраст, период, квалифицирующий признак, действие). Смысловые дубли
    объединяются, числа/даты и отрицание не смешиваются. BGS-01/S13:
    принимаются только фрагменты установленного предмета; часть запроса
    структурно гарантируется отдельной единицей.
    """
    claim_thesis = search_thesis_text(claim).strip()
    if not claim_thesis:
        return []
    fragments = _claim_unit_fragments(items, claim_thesis,
                                      request_text=request_text)
    result = [search_thesis_text(f.get("text") or "")
              for f in fragments if str(f.get("text") or "").strip()]
    return result[:cap] if cap is not None else result

_YEAR_ONLY_RE = re.compile(
    r"^\s*\d{4}\s*(?:г\.?|год[а-я]*|года|году)?\s*$", re.IGNORECASE)


def _numeric_refinements(unit: str, years: list[str]) -> list[str]:
    """Числовые уточнения БЕЗ годов и возрастных форм: «2019 г» / «44-летняя»
    — временной/возрастной контекст, а не измеряемая метрика («120 мм»)."""
    out: list[str] = []
    text = str(unit or "")
    for match in _NUMERIC_PHRASE_RE.finditer(text):
        phrase = match.group(0).strip()
        if not phrase or not any(ch.isdigit() for ch in phrase):
            continue
        if re.match(r"\s*[- ]?\s*лет", text[match.end():match.end() + 8],
                    re.IGNORECASE):
            continue
        if _YEAR_ONLY_RE.match(phrase) or phrase in years:
            continue
        if phrase not in out:
            out.append(phrase)
        if len(out) >= 3:
            break
    return out


# ── §3.1/§3.2: разбор claim-единицы (сущности/метрики/интервал/тип) ──────────

#: S14 §5.2/§6.6: размер ПОРЦИИ декомпозиции (было жёсткое 16). Части сверх
#: порции не исчезают: материал обрабатывается последовательными порциями
#: (``build_claim_units``), поэтому 32 — не максимум на весь запрос.
_CLAIM_UNITS_PORTION = 32

#: Латинские имена/тикеры/варианты термина (международные новости: «Alphabet
#: (GOOGL)», «S&P 500», «Nasdaq»). Именно они уходят в англоязычный запрос —
#: русская формулировка поста больше не запирает поиск в русских пересказах.
_LATIN_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9&.\-]{1,}")
_LATIN_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "are", "was", "were",
    "has", "have", "had", "but", "not", "you", "all", "any", "can", "its",
    "his", "her", "our", "their", "they", "will", "would", "could", "should",
    "after", "before", "over", "under", "than", "into", "out", "off", "per",
    "on", "in", "of", "to", "as", "at", "by", "is", "it", "be", "or", "an",
    "a", "vs", "via", "amp", "http", "https", "www", "com", "ru",
})

#: Относительные временные формулировки (сохраняются как интервал тезиса).
_RELATIVE_TIMEFRAME_RE = re.compile(
    r"\b(сегодня|вчера|позавчера|на этой неделе|на прошлой неделе|"
    r"в этом месяце|в прошлом месяце|today|yesterday|last week|this week)\b",
    re.IGNORECASE)
_DATE_DOTTED_RE = re.compile(r"\b(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4}|\d{2})\b")
_DATE_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_RU_MONTH_FORMS = {
    # точные словоформы — никаких префиксов внутри слов/брендов
    "январь": 1, "января": 1, "январе": 1, "январю": 1, "январем": 1,
    "февраль": 2, "февраля": 2, "феврале": 2, "февралю": 2, "февралем": 2,
    "март": 3, "марта": 3, "марте": 3, "марту": 3, "мартом": 3,
    "апрель": 4, "апреля": 4, "апреле": 4, "апрелю": 4, "апрелем": 4,
    "май": 5, "мая": 5, "мае": 5, "маю": 5, "маем": 5,
    "июнь": 6, "июня": 6, "июне": 6, "июню": 6, "июнем": 6,
    "июль": 7, "июля": 7, "июле": 7, "июлю": 7, "июлем": 7,
    "август": 8, "августа": 8, "августе": 8, "августу": 8, "августом": 8,
    "сентябрь": 9, "сентября": 9, "сентябре": 9, "сентябрю": 9,
    "сентябрем": 9,
    "октябрь": 10, "октября": 10, "октябре": 10, "октябрю": 10,
    "октябрем": 10,
    "ноябрь": 11, "ноября": 11, "ноябре": 11, "ноябрю": 11, "ноябрем": 11,
    "декабрь": 12, "декабря": 12, "декабре": 12, "декабрю": 12,
    "декабрем": 12,
}
_RU_MONTH_ALT = "|".join(sorted(_RU_MONTH_FORMS, key=len, reverse=True))
_RU_DATE_RE = re.compile(
    r"(?:(?<![0-9a-zа-яё])(?P<prep>в|во|с|со|на|к|ко|от|до|по)\s+)?"
    r"(?:(?<!\d)(?P<day>\d{1,2})\s+)?"
    r"(?<![0-9a-zа-яё])(?P<month>" + _RU_MONTH_ALT + r")"
    r"(?![0-9a-zа-яё])"
    r"(?:\s+(?P<year>(?:19|20)\d{2})"
    r"(?:\s*(?:года?|г\.?))?)?"
    r"(?P<dot>\.(?=\s|$))?",
    re.IGNORECASE)


def _ru_month_of(token: str) -> int | None:
    """Номер месяца по точной русской словоформе (без префиксов и брендов)."""
    return _RU_MONTH_FORMS.get(str(token or "").lower().replace("ё", "е"))
_MONTHS_EN = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12, "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_EN_MONTH_ALT = "|".join(sorted(_MONTHS_EN, key=len, reverse=True))
_EN_MONTH_TITLE_ALT = "|".join(sorted(
    {name.capitalize() for name in _MONTHS_EN}, key=len, reverse=True))
_EN_MONTH_RE = re.compile(
    r"(?<![A-Za-z])(?P<month>" + _EN_MONTH_ALT + r")(?![A-Za-z])",
    re.IGNORECASE)
_EN_DATE_PREP_RE = re.compile(
    r"(?<![A-Za-z])(?:in|on|at|during|since|until|by|before|after|from|to|"
    r"of)\s+$", re.IGNORECASE)
_EN_DATE_PART_TITLE = (
    r"(?:(?:(?i:the)\s+)?(?:\d{1,2}\s+)?(?:" + _EN_MONTH_TITLE_ALT + r")"
    r"(?:\s+\d{1,2})?(?:,?\s+(?:19|20)\d{2})?)")
_EN_PERIOD_RE = re.compile(
    r"\b(?i:from|between)\s+(?P<start>" + _EN_DATE_PART_TITLE + r")"
    r"\s+(?i:to|and|through|until)\s+(?P<end>" + _EN_DATE_PART_TITLE + r")\b")
_TZ_RE = re.compile(
    r"\b(UTC|GMT|MSK|EST|EDT|PST|CET|CEST|по Москве|по Нью-Йорку)\b",
    re.IGNORECASE)
_CAUSE_RE = re.compile(
    r"\b(из-за|потому что|в результате|на фоне|вследствие|причин\w*|"
    r"because|due to|caused by|after)\b", re.IGNORECASE)
_FORECAST_RE = re.compile(
    r"\b(прогноз\w*|ожида\w*|предсказ\w*|может|могут|будет|будут|"
    r"forecast\w*|expected|may|might|will)\b", re.IGNORECASE)
_CHANGE_RE = re.compile(
    r"\b(упал\w*|падени\w*|снизил\w*|снижени\w*|вырос\w*|рост\w*|"
    r"подорожал\w*|подешевел\w*|потерял\w*|потери|обвал\w*|рухнул\w*|"
    r"fell|dropped|declined|slumped|rose|gained|lost|plunge\w*)\b",
    re.IGNORECASE)
_UNIT_RE = re.compile(
    r"(млрд|млр|млн|мл|тыс\.?|трлн|%|процент\w*|п\.п\.?|пункт\w*|"
    r"руб\w*|доллар\w*|долл\.?|юан\w*|фунт\w*|евро|\$|€|£|₽|"
    r"billion|trillion|million|thousand|percent|pct|points?|usd|eur|gbp|"
    r"rub|bn|mn)", re.IGNORECASE)


def _latin_terms(text: str) -> list[str]:
    """Латинские имена/тикеры/варианты термина тезиса (детерминированно)."""
    out: list[str] = []
    low_seen: set[str] = set()
    for match in _LATIN_TOKEN_RE.finditer(str(text or "")):
        token = match.group(0).strip(".-")
        low = token.lower()
        if len(low) < 2 or low in _LATIN_STOPWORDS or low in low_seen:
            continue
        low_seen.add(low)
        out.append(token)
    return out


def _claim_metrics(unit: str, years: list[str]) -> list[str]:
    """Метрики тезиса: числа с единицами/валютой (§3.2 «величина»)."""
    return _numeric_refinements(unit, years)


def _metric_units(metrics: list[str]) -> list[str]:
    """Единицы измерения из метрик (млрд/млн/%/$/billion …) — различают
    абсолютное значение, проценты и пункты при сверке с источником."""
    out: list[str] = []
    for metric in metrics:
        for match in _UNIT_RE.finditer(str(metric)):
            unit = match.group(1).lower()
            if unit not in out:
                out.append(unit)
    return out


def _date_point_ts(day: int, month: int, year: int | None) -> int | None:
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return None
    year_value = year if year and year >= 1990 else None
    if year_value is None:
        return None
    try:
        return int(datetime.datetime(
            year_value, month, day, tzinfo=datetime.timezone.utc).timestamp())
    except ValueError:
        return None


def _claim_timeframe(unit: str, claim_years: list[str]) -> tuple[str, int | None]:
    """Временной интервал тезиса: фраза + точная точка события (§3.3).

    «30 октября» (без года) остаётся фразой без unix-точки — нельзя
    сравнивать с датой публикации, но и терять интервал нельзя."""
    text = str(unit or "")
    iso = _DATE_ISO_RE.search(text)
    if iso:
        ts = _date_point_ts(int(iso.group(3)), int(iso.group(2)),
                            int(iso.group(1)))
        return iso.group(0), ts
    dotted = _DATE_DOTTED_RE.search(text)
    if dotted:
        year = int(dotted.group(3))
        if year < 100:
            year += 2000
        ts = _date_point_ts(int(dotted.group(1)), int(dotted.group(2)), year)
        return dotted.group(0), ts
    low = text.lower().replace("ё", "е")
    period = _PERIOD_PHRASE_RE.search(text)
    if period:
        return period.group(0).strip(" ,;"), None
    en_period = _EN_PERIOD_RE.search(text)
    if en_period:
        return en_period.group(0).strip(" ,;")[:80], None
    for match in _RU_DATE_RE.finditer(low):
        token = match.group("month")
        month = _ru_month_of(token)
        if not month:
            continue
        day_token = match.group("day")
        year_token = match.group("year")
        prep = (match.group("prep") or "").lower()
        # Голое слово-бренд/имя без даты и предлога — не время («Компания
        # «Май»»); «1 мая 2024 года» и «в марте 2024 года» — да.
        if not day_token and not year_token and prep not in (
                "в", "во", "с", "со", "на", "по"):
            continue
        phrase = match.group(0).strip(" ,;")
        # Убрать случайный хвостовой предлог (страховка от старого окна).
        phrase = re.sub(
            r"\s+(?:в|во|с|со|на|к|ко|от|до|по)$", "", phrase,
            flags=re.IGNORECASE).strip()
        year = int(year_token) if year_token else (
            int(claim_years[0]) if claim_years else None)
        day = int(day_token) if day_token else 1
        ts = (_date_point_ts(day, month, year)
              if day_token and year else None)
        return phrase[:80], ts
    for match in _EN_MONTH_RE.finditer(low):
        raw_month = text[match.start():match.end()]
        if not raw_month or not raw_month[0].isupper():
            # Английские месяцы в датах капитализированы; строчные
            # «march»/«may» — глагол/модальность, не месяц.
            continue
        token = raw_month.lower()
        month = _MONTHS_EN.get(token)
        if not month:
            continue
        start, end = match.start(), match.end()
        before = low[:start]
        after = low[end:]
        prep_match = _EN_DATE_PREP_RE.search(before)
        prep = prep_match.group(0).strip() if prep_match else ""
        # День после месяца — только с запятой и СРАЗУ следующим годом:
        # "May 5, 2024" / "Mar 5, 2024".
        day_after = re.match(
            r"\s+(\d{1,2})\s*,\s*((?:19|20)\d{2})(?![0-9])", after)
        # День до месяца — только с СРАЗУ следующим годом: "5 May 2024".
        day_before = re.search(r"(?<!\d)(\d{1,2})\s*$", before)
        # Год сразу после месяца: "May 2024" / "May, 2024".
        year_after = re.match(
            r"\s*,?\s*((?:19|20)\d{2})(?![0-9])", after)
        raw_day_after = re.match(r"\s+(\d{1,2})(?![0-9])", after)
        day: int | None = None
        year_token: str | None = None
        if day_after:
            day = int(day_after.group(1))
            year_token = day_after.group(2)
            end_pos = end + day_after.end()
        elif day_before and year_after:
            day = int(day_before.group(1))
            start = start - (len(before) - day_before.start())
            year_token = year_after.group(1)
            end_pos = end + year_after.end()
        elif (not raw_day_after and not day_before and year_after):
            year_token = year_after.group(1)
            end_pos = end + year_after.end()
        elif prep and not raw_day_after and not day_before:
            # "in May", "during March": месяц без числа/года — допустим
            # только с датовым предлогом; иначе это модальный/обычный глагол
            # ("the company may report..."), имя ("band called March 3")
            # или число/количество ("March 5 workers").
            end_pos = end
        else:
            # Неполная/недатированная конструкция month+number, далёкий
            # год в другом предложении, имя/глагол — не timeframe.
            continue
        phrase_start = start
        if prep:
            phrase_start = start - (len(before) - prep_match.start())
        phrase = text[phrase_start:end_pos].strip(" ,;")
        if not phrase:
            continue
        year = int(year_token) if year_token else (
            int(claim_years[0]) if claim_years else None)
        ts = _date_point_ts(day, month, year) if day and year else None
        return phrase[:60], ts
    relative = _RELATIVE_TIMEFRAME_RE.search(text)
    if relative:
        return relative.group(0), None
    if claim_years:
        return claim_years[0], None
    return "", None


def _claim_timezone(unit: str) -> str:
    match = _TZ_RE.search(str(unit or ""))
    return match.group(0) if match else ""


def _claim_type(unit: str, metrics: list[str]) -> str:
    """Тип утверждения (§3.2): цитата / причина / прогноз / изменение /
    величина / факт. Одна статья о падении рынка не доказывает ни сумму,
    ни причину — тип задаёт требования к привязке."""
    text = str(unit or "")
    if _QUOTED_RE.search(text):
        return CLAIM_TYPE_QUOTE
    if _CAUSE_RE.search(text):
        return CLAIM_TYPE_CAUSE
    if _FORECAST_RE.search(text):
        return CLAIM_TYPE_FORECAST
    if metrics and _CHANGE_RE.search(text):
        return CLAIM_TYPE_CHANGE
    if metrics:
        return CLAIM_TYPE_NUMBER
    if _CHANGE_RE.search(text):
        return CLAIM_TYPE_CHANGE
    return CLAIM_TYPE_FACT


def _matching_item(items, unit_text):
    """Детерминированный матч claim-item → часть (точное совпадение текста,
    затем вложенность). Один и тот же порядок для полей ClaimUnit и для
    анкоров: второй матчер не создаётся."""
    text = str(unit_text or "").strip().lower()
    by_text = {}
    for item in items or ():
        item_text = str(getattr(item, "text", "") or "").strip().lower()
        if item_text:
            by_text[item_text] = item
    item = by_text.get(text)
    if item is None:
        for item_text, candidate in by_text.items():
            if text and (text in item_text or item_text in text):
                return candidate
    return item


def build_claim_units(items, claim: str, *,
                      source_link: str = "",
                      request_text: str = "",
                      attribution_detected: bool = False,
                      claim_source_type: str = "",
                      assertion_kind_hint: str = "",
                      claim_valid_from: int | None = None,
                      claim_valid_to: int | None = None,
                      original_posted_at: int | None = None,
                      media_unverified: bool = False,
                      media_segments: tuple[str, ...] = (),
                      media_elements: tuple[dict, ...] = ()
                      ) -> tuple[ClaimUnit, ...]:
    """§3.1: исходная новость → проверяемые claim-единицы (без LLM).

    Переиспользует существующую декомпозицию (`_claim_units`, те же
    claim_items/предложения), добавляя контракт: сущности, метрики/единицы,
    временной интервал/часовой пояс, тип утверждения и связь с сообщением.

    FCT-112/FCT-113 (S1, 28.11.2026): каждая часть получает аддитивные поля
    контракта (`subject/predicate/object/negation/assertion_kind/provenance`);
    заполняются ТОЛЬКО уже существующие детерминированные данные:
    ``_entities`` (subject — единственная однозначная сущность), грамматическая
    отрицательная частица (negation), структурный `source_type` конверта
    (`caption`/`ocr` → image_content), результат существующего tool'а
    атрибуции (`attribution_detected` → public_statement_attribution). Автор и
    анкор источника добавляются вторым проходом из `_claim_anchor_map` (там уже
    есть item.author/anchor), поэтому догадок здесь нет. ``predicate``/
    ``object`` остаются unknown: обобщённого смыслового парсера нет, а списки
    слов для решения о смысле запрещены (owner §2.2). ``decision_status`` и
    ``normative_state_on_date`` — значения оси для уже установленного типа
    (`assertion_kind_hint`), автоматический лексикон их не выдумывает.

    BGS-01 (§0.1): текст части — это ЕЁ СОБСТВЕННЫЙ текст. Имена участников
    не вычищаются: упоминание человека в реплике не запрещает проверку, а
    удаление имени из тезиса ломало смысл запроса.

    Reviewer (nonblocking): части сверх бюджета запросов больше не исчезают
    молча — они остаются в плане, получают ``deadline_exceeded`` в покрытии
    и честно называются как непроверенные.

    S14 §6.6: 32 — размер ПОРЦИИ. Материал с большим числом существенных
    частей обрабатывается последовательными порциями по 32, хвост исходного
    текста не удаляется; ``claim_id`` сквозной по всему материалу.

    SFC-12-09: ``request_text`` — структурно известная часть запроса; она
    получает собственную единицу даже если приклеена к материальному
    предложению (см. ``_claim_units``).
    """
    claim_years = _years(claim)
    units: list[ClaimUnit] = []
    raw_frags = _claim_unit_fragments(items, claim, request_text=request_text)
    clean_anchor_text = " ".join(
        str(f.get("text") or "") for f in raw_frags
        if str(f.get("kind") or "") != "relation")
    global_anchor_terms = tuple(dict.fromkeys(
        [e for e in _entities(clean_anchor_text) if len(str(e)) >= 3]
        + _region_terms(clean_anchor_text)))[:4]
    #: SFC-12-09 residual (`fc-anchor`): ключи предложений запроса, склеенных
    #: с материалом. Их запрос обязан нести предметный анкер материала.
    glued_keys = _request_glued_keys(claim, request_text)
    # FCT-702 / R05-FC: непроверенный медиа-сегмент — только OCR/vision
    # (caption доступна независимо от OCR и не помечается этим флагом).
    media_norm = [
        " ".join(str(seg or "").lower().split())
        for seg in (media_segments or ()) if str(seg or "").strip()]
    element_rows = [dict(row) for row in (media_elements or ())
                    if isinstance(row, dict)]
    for start in range(0, len(raw_frags), _CLAIM_UNITS_PORTION):
        for frag_offset, frag in enumerate(
                raw_frags[start:start + _CLAIM_UNITS_PORTION]):
            frag_index = start + frag_offset
            unit = str(frag.get("text") or "").strip()
            if not unit:
                continue
            unit_norm = " ".join(unit.lower().split())
            media_derived = bool(unit_norm) and len(unit_norm) >= 4 and any(
                unit_norm in seg or (len(seg) >= 8 and seg in unit_norm)
                for seg in media_norm)
            media_meta = next((
                row for row in element_rows
                if unit_norm and (
                    unit_norm in " ".join(str(row.get("text") or "").lower().split())
                    or " ".join(str(row.get("text") or "").lower().split())
                    in unit_norm)), {})
            uterms = _claim_terms(unit, limit=8)
            # R05-FC (FC-03): именованные сущности/регион — специфический
            # якорь даже если термин одновременно входит в поисковые terms.
            entities = list(dict.fromkeys(
                _entities(unit) + _region_terms(unit)))[:3]
            # Год всего сообщения не перетекает в отдельную клаузу/соседнее
            # предложение; допустим только для первой части (обычный запрос).
            fallback_years = claim_years if frag_index == 0 else []
            uyears = _years(unit) or fallback_years
            metrics = _claim_metrics(unit, uyears)
            timeframe, event_at = _claim_timeframe(unit, uyears)
            if timeframe:
                # Числа самого временного интервала («30», «2026») — это КОГДА
                # событие, а не ЧТО измерено: иначе «30 октября» подтверждало бы
                # заявленную сумму совпадением дня месяца (§3.3).
                frame_numbers = set(re.findall(r"\d+", timeframe))
                metrics = [m for m in metrics
                           if set(re.findall(r"\d+", m)) - frame_numbers
                           or not set(re.findall(r"\d+", m))]
            glued = _unit_key(unit) in glued_keys
            item = _matching_item(items, unit)
            item_source = str(getattr(item, "source", "") or "")
            assertion_signal = bool(
                attribution_detected
                or str(claim_source_type or "") in _IMAGE_CLAIM_SOURCE_TYPES
                or item_source in _ATTRIBUTION_SENSITIVE_SOURCES)
            assertion_kind = _assertion_kind_for(
                unit, attribution_detected=attribution_detected,
                claim_source_type=claim_source_type,
                hint=assertion_kind_hint)
            # subject: только ОДНОЗНАЧНАЯ именованная сущность; при нескольких
            # кандидатах честное unknown (не угадываем, какая из них субъект).
            subject = entities[0] if len(entities) == 1 else ""
            units.append(ClaimUnit(
                claim_id=f"c{len(units) + 1}",
                text=unit,
                source_link=source_link,
                entities=tuple(entities),
                metrics=tuple(metrics),
                units=tuple(_metric_units(metrics)),
                timeframe=timeframe,
                timezone=_claim_timezone(unit),
                claim_type=_claim_type(unit, metrics),
                foreign_terms=tuple(_latin_terms(unit)),
                event_at=event_at,
                from_glued_request=glued,
                subject=subject,
                predicate="",
                object="",
                negation=_detect_negation(unit),
                assertion_kind=assertion_kind,
                provenance=(
                    ("source", item_source),
                    ("from_glued_request", "yes" if glued else "no"),
                    ("assertion_kind", assertion_kind),
                    ("assertion_signal", "yes" if assertion_signal else "no"),
                ),
                # FCT-501/702 (S4 U1): время предмета и медиа-флаг части.
                valid_from=claim_valid_from,
                valid_to=claim_valid_to,
                original_posted_at=original_posted_at,
                unverified_media=bool(media_unverified and media_derived),
                fragment_kind=(
                    "caption"
                    if (str(claim_source_type or "") == "caption"
                        or str(media_meta.get("kind") or "") == "caption")
                    and str(frag.get("kind") or "") in ("heading", "paragraph")
                    else str(frag.get("kind") or "")),
                source_fragments=tuple(
                    str(s) for s in (frag.get("source_fragments")
                                     or ()) if str(s or "").strip()),
                element_id=(int(media_meta.get("element_id"))
                            if media_meta.get("element_id") not in (None, "")
                            else None),
                range_start=int(media_meta.get("range_start")
                                or frag.get("range_start") or 0),
                range_end=int(media_meta.get("range_end")
                              or frag.get("range_end") or 0),
                read_state=("unread" if (media_unverified and media_derived)
                            else str(media_meta.get("read_state") or "read")),
                image_required=bool(media_derived),
                context_text=str(frag.get("context_text") or ""),
                context_anchor_terms=tuple(
                    t for t in global_anchor_terms
                    if t.lower() not in unit_norm)[:4],
                relation_phrases=tuple(
                    str(p) for p in (frag.get("relation_phrases") or ())
                    if str(p or "").strip())))
    return tuple(units)


def _units_with_anchor_fields(units, anchors) -> tuple[ClaimUnit, ...]:
    """FCT-112: автор/анкор/provenance части — из уже вычисленного
    `_claim_anchor_map` (не второй матчер). Имена/тексты в provenance НЕ
    пишутся: только структурные факты (origin/source/anchor/author_known)."""
    by_id = {str(row.get("claim_id") or ""): row for row in (anchors or ())}
    enriched: list[ClaimUnit] = []
    for unit in units or ():
        row = by_id.get(str(getattr(unit, "claim_id", "") or ""), {})
        author = str(row.get("author") or "")
        anchor_tg = row.get("anchor_tg_message_id")
        provenance = {str(k): str(v) for k, v in (unit.provenance or ())}
        provenance["origin"] = str(row.get("origin") or "")
        # RV-S1-01 (review r1): `source` строки анкора обязан переноситься в
        # часть. Ветка request-origin ставит `source="user_request"` в
        # `_claim_anchor_map`; без переноса проекция обратно в
        # `_anchor_rows_from_units` теряла значение (base его отдавал), а
        # `origin=user_request` соседствовал с пустым `source` — противоречие
        # провенанс-контракта FCT-112. Пустой source строки не затирает уже
        # известный source части (item-строки и так совпадают).
        row_source = str(row.get("source") or "")
        if row_source:
            provenance["source"] = row_source
        provenance["anchor"] = "tg" if anchor_tg not in (None, "", 0) else "none"
        provenance["author_known"] = "yes" if author else "no"
        enriched.append(dataclasses.replace(
            unit,
            author=author,
            anchor_tg_message_id=(
                int(anchor_tg) if anchor_tg not in (None, "", 0) else None),
            anchor_chat_id=(
                int(row["anchor_chat_id"])
                if row.get("anchor_chat_id") not in (None, "", 0) else None),
            provenance=tuple(provenance.items())))
    return tuple(enriched)


def _anchor_rows_from_units(units) -> tuple[dict, ...]:
    """FCT-112: `plan.claim_anchors` строится ИЗ ClaimUnit, а не параллельно.

    Форма строки сохранена байт-совместимой по ключам старого словаря
    (claim_id/anchor_tg_message_id/author/source/origin) + аддитивный
    `anchor_chat_id`."""
    rows: list[dict] = []
    for unit in units or ():
        provenance = {str(k): str(v) for k, v in (unit.provenance or ())}
        rows.append({
            "claim_id": str(getattr(unit, "claim_id", "") or ""),
            "anchor_tg_message_id": getattr(unit, "anchor_tg_message_id", None),
            "anchor_chat_id": getattr(unit, "anchor_chat_id", None),
            "author": str(getattr(unit, "author", "") or ""),
            "source": provenance.get("source", ""),
            "origin": provenance.get("origin", ""),
        })
    return tuple(rows)


def _claim_anchor_map(items, units, *, subject_origin: str = "",
                      subject_anchor_tg_message_id: int | None = None,
                      subject_anchor_chat_id: int | None = None,
                      subject_author: str = "",
                      subject_request_text: str = "",
                      subject_material_text: str = "") -> tuple[dict, ...]:
    """M6: claim_id → анкор/автор исходного фрагмента (без догадок).

    Часть плана сопоставляется с claim-item по совпадению текста (пункт может
    быть целым предложением части). Нет однозначного совпадения → анкор
    пустой: приписывать часть «ближайшему» сообщению запрещено §4.3.

    FCT-112 (S1): строка дополнительно несёт `anchor_chat_id`; анкор части
    происхождения запроса получает и чат (`subject_anchor_chat_id`).

    S13: часть самостоятельного вопроса пользователя (``subject_origin ==
    "request"``) без item-совпадения принадлежит СООБЩЕНИЮ ЗАПРОСА, а не
    материалу: пользовательский вопрос не становится цитатой исходного автора.
    Для mixed-предмета так же структурно определяется часть, дословно взятая
    из request_part. Для material/mixed без такого совпадения анкор не
    угадывается."""
    rows: list[dict] = []
    request_low = str(subject_request_text or "").strip().lower()
    material_low = str(subject_material_text or "").strip().lower()
    for unit in units or ():
        item = _matching_item(items, getattr(unit, "text", ""))
        row = {
            "claim_id": str(getattr(unit, "claim_id", "") or ""),
            "anchor_tg_message_id": (getattr(item, "anchor_tg_message_id", None)
                                     if item is not None else None),
            "anchor_chat_id": (getattr(item, "anchor_chat_id", None)
                               if item is not None else None),
            "author": (str(getattr(item, "author", "") or "")
                       if item is not None else ""),
            "source": (str(getattr(item, "source", "") or "")
                       if item is not None else ""),
        }
        if item is not None and row["source"] == "user_request":
            row["origin"] = "user_request"
        elif item is None and subject_anchor_tg_message_id not in (None, "", 0):
            unit_low = str(getattr(unit, "text", "") or "").strip().lower()
            in_material = bool(
                material_low and unit_low
                and (unit_low in material_low or material_low in unit_low))
            from_request = bool(
                request_low and unit_low
                and (unit_low in request_low or request_low in unit_low))
            if (subject_origin == "request" and not in_material) or \
                    (from_request and not in_material):
                row["anchor_tg_message_id"] = int(subject_anchor_tg_message_id)
                row["anchor_chat_id"] = (
                    int(subject_anchor_chat_id)
                    if subject_anchor_chat_id not in (None, "", 0) else None)
                row["author"] = str(subject_author or "")
                row["source"] = "user_request"
                row["origin"] = "user_request"
            else:
                row["origin"] = ""
        else:
            row["origin"] = "material" if row["anchor_tg_message_id"] else ""
        rows.append(row)
    return tuple(rows)


#: S14: прежние `adaptive_query_budget`/`_max_queries_total` удалены как
#: второй, скрытый источник потолка запросов. Единственный источник —
#: `FactcheckLimits` (plan строит запросы по числу частей; исполнение
#: применяет общий бюджет ON и не применяет его при OFF).


#: Варианты единиц измерения для уточняющего запроса (§3.2: «варианты
#: термина»). Это общеязыковые единицы, а не предметный словарь.
_UNIT_VARIANTS = {
    "млрд": "billion", "млр": "billion", "млн": "million", "мл": "million",
    "тыс": "thousand", "трлн": "trillion",
    "$": "dollars", "usd": "dollars", "€": "euros", "eur": "euros",
    "%": "percent",
}


def refinement_query_for(claim: ClaimUnit) -> SearchQuery | None:
    """§3.2: уточняющий запрос ТОЛЬКО для непокрытой части.

    Сохраняет метрику с единицей и временной интервал (или латинское имя/
    тикер для международной новости) — то, чего не хватило базовой попытке.
    Reviewer F5: для спорного ЧИСЛА добавляется вариант единицы
    (млрд→billion, $→dollars, %→percent), поэтому уточнение не повторяет
    базовую формулировку и реально может найти первоисточник с суммой.
    """
    try:
        if claim.foreign_terms:
            terms = list(claim.foreign_terms[:4])
        else:
            seen_terms: set[str] = set()
            raw_terms: list[str] = []
            for candidate in (
                    list(claim.entities[:2])
                    + list(claim.context_anchor_terms[:2])
                    + _claim_terms(claim.text, limit=8)):
                low = str(candidate or "").lower()
                if low and low not in seen_terms:
                    seen_terms.add(low)
                    raw_terms.append(low)
            terms = _expand_terms(raw_terms[:12])
        tail_bits: list[str] = []
        if claim.metrics:
            numbers = [re.sub(r"[^\d.,]", "", str(m)) for m in claim.metrics]
            tail_bits.extend(n for n in numbers if n)
            for unit in claim.units:
                variant = _UNIT_VARIANTS.get(str(unit).lower())
                if variant:
                    tail_bits.append(variant)
        if claim.timeframe:
            tail_bits.append(claim.timeframe)
        tail = " ".join(dict.fromkeys(tail_bits)).strip()
        intent = INTENT_NUMERIC if claim.metrics else INTENT_ENTITY_CHECK
        return _make_query(terms, intent, tail=tail,
                           claim_id=claim.claim_id,
                           purpose=QUERY_PURPOSE_REFINE)
    except Exception:      # pragma: no cover — уточнение не рвёт контур
        return None


# ── R05-FC (FC-03): адресные поисковые запросы по обстоятельствам ──────────

_REGION_AFTER_PREP_RE = re.compile(
    r"(?:^|[\s,;(])(?i:в|во|на|под|из|по|среди)\s+([А-ЯЁ][а-яё-]{2,})")
_AGE_TOKEN_RE = re.compile(r"\b\d{1,2}\s*[- ]?\s*летн\w*", re.IGNORECASE)


def _region_terms(text: str) -> list[str]:
    out: list[str] = []
    for match in _REGION_AFTER_PREP_RE.finditer(str(text or "")):
        token = match.group(1).lower()
        if token not in out:
            out.append(token)
        if len(out) >= 3:
            break
    return out


def _age_terms(text: str) -> list[str]:
    out: list[str] = []
    for match in _AGE_TOKEN_RE.finditer(str(text or "")):
        token = " ".join(match.group(0).lower().split())
        if token not in out:
            out.append(token)
        if len(out) >= 2:
            break
    return out


def _composite_material_terms(units, claim: str) -> list[str]:
    """Компактная смысловая формулировка составного материала.

    Детерминированно объединяет структурные компоненты разных частей:
    регион/сущности, главное действие/актора, возраст/числа с соседними
    существительными, дополнительные исходные фрагменты (например,
    повторное оправдание) и содержательные фрагменты отношений/обвинения
    из остальных частей. Никаких предметных/вердикт-специфичных словарей:
    только реальные термины самого материала.
    """
    anchors: list[str] = []

    def add_anchor(value) -> None:
        low = str(value or "").strip().lower().replace("ё", "е")
        if len(low) < 3 or low in anchors or re.search(r"\d", low):
            return
        anchors.append(low)

    sources = [str(getattr(u, "text", "") or "") for u in (units or ())]
    for unit in (units or ()):
        sources.extend(str(f) for f in
                       (getattr(unit, "source_fragments", ()) or ())
                       if str(f or "").strip())
    for source in sources:
        for entity in _entities(source):
            add_anchor(entity)
        for region in _region_terms(source):
            add_anchor(region)
    if not anchors:
        for entity in _entities(claim):
            add_anchor(entity)
        for region in _region_terms(claim):
            add_anchor(region)
    anchors = anchors[:2]

    selected: list[str] = []

    def add(word) -> None:
        low = str(word or "").strip().lower().replace("ё", "е")
        if ((len(low) < 2 and not low.isdigit()) or low in anchors
                or low in selected
                or re.fullmatch(
                    r"(?:и|в|на|с|со|по|не|ни|что|как|это|для|при|от|до|"
                    r"из|за|то|а|но|или|его|ее|их|она|они|оно|был|была|"
                    r"были|быть|есть)\b", low)):
            return
        selected.append(low)

    if not units:
        for term in _claim_terms(claim, limit=8):
            add(term)
        return anchors + selected

    first = units[0]
    first_terms = _claim_terms(first.text, limit=None)
    added = 0
    for term in first_terms:
        if term in anchors:
            continue
        before = len(selected)
        add(term)
        if len(selected) > before:
            added += 1
            if added >= 2:
                break
    first_set = set(first_terms)
    extra = 0
    for frag in (getattr(first, "source_fragments", ()) or ()):
        for term in _claim_terms(str(frag), limit=None):
            if term in first_set:
                continue
            before = len(selected)
            add(term)
            if len(selected) > before:
                extra += 1
                if extra >= 2:
                    break
        if extra >= 2:
            break
    # Ключевое отношение/обвинение из последней части — до числовых
    # уточнений, чтобы композитный запрос оставался компактным.
    if len(units) >= 2:
        last_words = _claim_terms(getattr(units[-1], "text", ""), limit=None)
        verbs = [i for i, word in enumerate(last_words)
                 if _VERB_LIKE_RE.fullmatch(word)]
        if len(verbs) >= 2:
            for term in last_words[verbs[0] + 1: verbs[-1]][-3:]:
                add(term)
        elif last_words:
            for term in last_words[:3]:
                add(term)
    # Возраст/числа с непосредственно следующими существительными.
    for unit in units:
        words = _claim_terms(getattr(unit, "text", ""), limit=None)
        for idx, word in enumerate(words):
            if re.fullmatch(r"\d{1,2}", word):
                for neighbour in words[idx: idx + 3]:
                    add(neighbour)
    return anchors + selected[:14]


def _unit_importance(unit) -> tuple:
    """Структурная важность части для отбора при нехватке слотов.

    Без предметных/правовых словарей: выше части с числами/метриками, датой
    и самостоятельным сказуемым; короткие ярлыки — ниже.
    """
    text = str(getattr(unit, "text", "") or "")
    score = 0
    if getattr(unit, "metrics", ()) or re.search(r"\d", text):
        score += 5
    if getattr(unit, "timeframe", ""):
        score += 3
    if _has_predicate(text):
        score += 2
    if len(text) < 12:
        score -= 2
    return (-score, len(text))

def _build_plan_inner(decision, *, claim_text, max_queries,
                      subject_origin: str = "",
                      subject_fingerprint: str = "",
                      subject_anchor_tg_message_id: int | None = None,
                      subject_anchor_chat_id: int | None = None,
                      subject_author: str = "",
                      subject_request_text: str = "",
                      subject_material_text: str = "",
                      subject_full_material_text: str = "",
                      claim_source_type: str = "",
                      attribution_detected: bool = False,
                      assertion_kind_hint: str = "",
                      claim_valid_from: int | None = None,
                      claim_valid_to: int | None = None,
                      original_posted_at: int | None = None,
                      media_unverified: bool = False,
                      media_segments: tuple[str, ...] = (),
                      media_elements: tuple[dict, ...] = ()
                      ) -> RetrievalPlan | None:
    if decision is None:
        return None
    scope = str(getattr(decision, "scope", "") or "")
    needs_web = scope in ("web", "web_and_chat")
    needs_chat = scope in ("chat_history", "web_and_chat")
    items = list(getattr(decision, "claim_items", ()) or ())
    claim = (str(claim_text) if claim_text else "").strip()
    if not claim and subject_origin:
        # S13: предмет уже установлен — planner НЕ выбирает исходное
        # сообщение повторно в качестве более приоритетного текста.
        return None
    if not claim:
        for item in items:
            if getattr(item, "source", "") == "literal":
                claim = str(getattr(item, "text", "") or "").strip()
                break
    if not claim:
        for item in items:
            text = str(getattr(item, "text", "") or "").strip()
            if text:
                claim = text
                break
    if not claim or not needs_web:
        return None

    terms = _claim_terms(claim)
    entities = [e for e in _entities(claim)
                if e.lower() not in {t.lower() for t in terms}][:3]

    queries: list[SearchQuery] = []
    seen: set[str] = set()

    # §3.1/§3.2 (ASAP-FC-EVIDENCE-STYLE-02): единица проверки — claim unit.
    # Каждая существенная часть получает СВОЙ запрос (проход 1), уточнения
    # (числа/интервал) идут на остаток бюджета (проход 2). Бюджет зависит от
    # числа частей (§3.2), а не «≤3 на всю новость».
    # SFC-12-09: структура запроса (``subject_request_text``) участвует в
    # единицах проверки, а не только в анкорах: вопрос пользователя обязан
    # получать собственный поисковый запрос даже если склеен с материалом.
    units = build_claim_units(items, claim,
                              request_text=subject_request_text,
                              attribution_detected=attribution_detected,
                              claim_source_type=claim_source_type,
                              assertion_kind_hint=assertion_kind_hint,
                              claim_valid_from=claim_valid_from,
                              claim_valid_to=claim_valid_to,
                              original_posted_at=original_posted_at,
                              media_unverified=media_unverified,
                              media_segments=media_segments,
                              media_elements=media_elements)
    if not units:
        units = (ClaimUnit(claim_id="c1",
                           text=search_thesis_text(claim),
                           valid_from=claim_valid_from,
                           valid_to=claim_valid_to,
                           original_posted_at=original_posted_at),)
    # FCT-112 (S1): автор/анкор/provenance — из уже существующего
    # `_claim_anchor_map`; `plan.claim_anchors` затем строится ИЗ ClaimUnit
    # (одна точка истины, а не параллельный словарь).
    anchor_rows = _claim_anchor_map(
        items, units, subject_origin=subject_origin,
        subject_anchor_tg_message_id=subject_anchor_tg_message_id,
        subject_anchor_chat_id=subject_anchor_chat_id,
        subject_author=subject_author,
        subject_request_text=subject_request_text,
        subject_material_text=subject_material_text)
    units = _units_with_anchor_fields(units, anchor_rows)
    # SFC-12-09 residual (`fc-anchor`): анкер берётся из ПОЛНОГО материала
    # предмета; склеенный вопрос может называть предмет только как «эту
    # традицию», и без анкера его запрос уходит в общий поиск. Полный материал
    # приоритетен, вошедшая часть — fallback для старых вызывающих.
    material_anchor = _material_anchor_terms(
        subject_full_material_text or subject_material_text)
    # SFC-12-09 residual (`fc-anchor`): LLM мог сузить ВОШЕДШУЮ часть материала
    # до подстроки без названия предмета («она распространена…»). Тогда и её
    # единица уходит в общий поиск без темы. Анкер нужен и ей, но только когда
    # темы нет в самой вошедшей части: обычный фактчек (вошедшая часть = полный
    # материал) и request-only планы не меняются.
    material_basis = " ".join(
        search_thesis_text(str(subject_material_text or "")).lower().split())
    material_anchor_lost = bool(
        material_anchor and material_basis
        and not any(term.lower() in material_basis for term in material_anchor))

    def _material_side(unit_text: str) -> bool:
        """Единица пришла из вошедшей части материала (в т.ч. склеенной с
        вопросом), а не из отдельного предложения запроса."""
        norm = " ".join(str(unit_text or "").lower().split())
        return bool(norm) and bool(material_basis) and (
            norm.startswith(material_basis)
            or material_basis.startswith(norm))

    def _needs_material_anchor(unit: ClaimUnit) -> bool:
        if not material_anchor:
            return False
        return bool(unit.from_glued_request) or (
            material_anchor_lost and _material_side(unit.text))

    # R05-FC (FC-03): общие структурные якоря обстоятельств (регион/возраст)
    # добавляются к запросам, если их нет в самой части. Verdict-специфичные
    # слова не инжектируются, бюджет плана не расширяется безусловно.
    region_terms = _region_terms(claim)
    age_terms = _age_terms(claim)
    # Возраст/число привязаны к своей части (или composite merged-первой
    # части), а не дублируются общим хвостом в запросах всех частей.
    context_anchor = region_terms[:2]

    explicit_cap = max_queries is not None and int(max_queries) > 0
    # S14 §5.2/§6.3: план строится по числу существенных частей; 64 — это
    # бюджет ИСПОЛНЕНИЯ (run_retrieval), а не причина терять части плана.
    max_queries_value = (int(max_queries) if explicit_cap
                         else max(len(units), _MAX_QUERIES))

    def _budget_reached() -> bool:
        return len(queries) >= max_queries_value

    def _add(query: SearchQuery | None) -> bool:
        if query is None or _budget_reached():
            return False
        key = query.text.lower()
        if key in seen:
            return False
        # 06A.4-фикс: запрос НЕ весь клейм дословно (реформулировка)
        if key == str(claim).lower().strip()[:_QUERY_MAX_CHARS]:
            return False
        seen.add(key)
        queries.append(query)
        return True

    # В пределах существующего бюджета сначала покрываем существенные части;
    # сортировка по структурной важности — только при нехватке слотов.
    base_capacity = min(len(units), max_queries_value) if units else 0
    ordered_units = (sorted(units, key=_unit_importance)
                     if len(units) > base_capacity else list(units))
    base_units = ordered_units[:base_capacity]
    refine_room = max(0, max_queries_value - len(base_units))
    composite_terms = (_composite_material_terms(units, claim)
                       if len(units) >= 2 else [])

    for unit in base_units:
        uyears = _years(unit.text) or _years(claim)
        if unit.foreign_terms:
            # §3.2: международная новость — запрос по английскому имени/
            # тикеру/метрике, а не по русскому пересказу. Временной интервал
            # сохраняется, чтобы не искать «вообще когда-то» (§3.3).
            latin = list(unit.foreign_terms[:6])
            tail_bits = list(unit.metrics[:2])
            if refine_room <= 0 and uyears:
                tail_bits.extend(uyears[:1])
            if unit.timeframe and unit.timeframe not in tail_bits:
                tail_bits.append(unit.timeframe)
            _add(_make_query(latin, INTENT_ENTITY_CHECK,
                             tail=" ".join(tail_bits),
                             claim_id=unit.claim_id))
            continue
        uterms = _claim_terms(unit.text, limit=12)
        uents = [e for e in _entities(unit.text)
                 if e.lower() not in {t.lower() for t in uterms}][:3]
        # SFC-12-09 residual (`fc-anchor`): запрос части, пришедшей из
        # склеенного вопроса, несёт предметный анкер материала ПЕРВЫМ — вопрос
        # может называть предмет только как «эту традицию», а существующий
        # потолок термов иначе оставляет запрос без темы.
        # R05-FC (FC-03): составной запрос нужен, когда первая единица
        # объединила несколько исходных фрагментов (заголовок + повтор/итог):
        # её собственные термины не описывают остальные части материала.
        # Для обычных независимых предложений сохраняется прежний запрос
        # части (байт-паритет зафиксированных планов 2.58.200).
        merged_first = bool(
            units and unit.claim_id == units[0].claim_id
            and len(getattr(units[0], "source_fragments", ()) or ()) > 1)
        if composite_terms and merged_first:
            question_terms = list(composite_terms)
        else:
            question_terms = (uents + uterms)[:12]
        if _needs_material_anchor(unit):
            question_terms = _with_material_anchor(question_terms,
                                                   material_anchor)
        base = _expand_terms(question_terms)
        context_tail_terms = [t for t in context_anchor if t not in base]
        anchor_tail = " ".join(
            context_tail_terms
            + ([unit.timeframe] if unit.timeframe and unit.timeframe not in base
               else []))
        if refine_room <= 0:
            # Слотов на отдельные уточнения нет — числа/годы/интервал части
            # идут в ЕЁ ЖЕ запрос, чтобы не потеряться (F4), а заявленный
            # временной интервал не размывается (§3.3).
            tail_bits = list(unit.metrics)
            if unit.metrics:
                tail_bits.extend(uyears)
            if unit.timeframe and unit.timeframe not in tail_bits:
                tail_bits.append(unit.timeframe)
            tail_bits.extend(context_tail_terms)
            tail = " ".join(dict.fromkeys(x for x in tail_bits if x)).strip()
            _add(_make_query(base, INTENT_ENTITY_CHECK, tail=tail,
                             claim_id=unit.claim_id))
        else:
            _add(_make_query(base, INTENT_ENTITY_CHECK, tail=anchor_tail,
                             claim_id=unit.claim_id))
    # Проход 2: отдельные уточняющие интенты — только остаток бюджета.
    for unit in ordered_units:
        if _budget_reached():
            break
        if unit.foreign_terms:
            continue
        # R05-FC (FC-03): уточнение сохраняет не только первые термины
        # части, но и регион/сущности/дополнительные исходные фрагменты.
        uterms = list(dict.fromkeys(
            [str(e).lower() for e in (unit.context_anchor_terms or ())]
            + [str(e).lower() for e in (unit.entities or ())]
            + _claim_terms(unit.text, limit=10)
        ))[:12]
        years = _years(unit.text) or _years(claim)
        if _needs_material_anchor(unit):
            # Уточнение по склеенному вопросу тоже не уходит в общий поиск без
            # предмета (та же гарантия, что у базового запроса части).
            uterms = _with_material_anchor(uterms, material_anchor)
        if unit.metrics:
            _add(_make_query(_expand_terms(uterms), INTENT_NUMERIC,
                             tail=" ".join(unit.metrics), claim_id=unit.claim_id,
                             purpose=QUERY_PURPOSE_REFINE))
        if _budget_reached():
            break
        if years:
            _add(_make_query(_expand_terms(uterms), INTENT_TEMPORAL,
                             tail=" ".join(years), claim_id=unit.claim_id,
                             purpose=QUERY_PURPOSE_REFINE))
    # Цитата → проверка происхождения (цитата может быть в любой части)
    quoted = _QUOTED_RE.search(claim)
    if quoted:
        _add(_make_query(entities or terms[:4], INTENT_ORIGIN,
                         quoted=quoted.group(1),
                         claim_id=units[0].claim_id if units else ""))
    # Деградация: ни одна часть не дала запроса (например, короткий клейм)
    if not queries:
        base = _expand_terms((entities + terms)[:8])
        _add(_make_query(base, INTENT_ENTITY_CHECK,
                         claim_id=units[0].claim_id if units else ""))
        years = _years(claim)
        if years:
            _add(_make_query(base, INTENT_TEMPORAL, tail=" ".join(years),
                             claim_id=units[0].claim_id if units else ""))
    if not queries:
        return None
    target_ref = getattr(decision, "target_ref", None)
    source_link = ""
    chat_id = None
    if isinstance(target_ref, dict):
        if target_ref.get("target_tg_message_id"):
            source_link = f"tg:{target_ref.get('target_tg_message_id')}"
        raw_chat_id = target_ref.get("chat_id")
        try:
            chat_id = int(raw_chat_id) if raw_chat_id is not None else None
        except (TypeError, ValueError):
            chat_id = None
    return RetrievalPlan(
        queries=tuple(queries), needs_web=True,
        needs_chat_history=needs_chat,
        needs_primary_fetch=True,
        claim_text=claim, claims=tuple(units), source_link=source_link,
        # FCT-112: анкоры — проекция ClaimUnit (не параллельный словарь).
        claim_anchors=_anchor_rows_from_units(units),
        subject_origin=subject_origin,
        subject_fingerprint=subject_fingerprint,
        chat_id=chat_id)



# ── Структурный evidence (06C.5/06D.4) ───────────────────────────────────────

def search_candidates(results_text: str, *,
                      intent: str | None = None,
                      max_rows: int = 6) -> tuple[Candidate, ...]:
    """Пак агрегатора → recall-кандидаты (FCT-S3 §2.1).

    Формат пака не меняется (контракт UR-SRC-DATE): блок = title / snippet /
    ``дата публикации: <значение>`` / URL. Дата разбирается существующим
    `search_aggregator.extract_publication_date` и в support не входит;
    отсутствие даты — честный ``unknown`` (год по смыслу не создаётся).
    Кандидаты — только recall: роль/якоря определяет claim-aware проход.
    Никогда не бросает."""
    if not results_text or not str(results_text).strip():
        return ()
    blocks = [b.strip() for b in re.split(r"\n\s*\n", str(results_text))
              if b.strip()]
    candidates: list[Candidate] = []
    seen: set[str] = set()
    for block in blocks:
        if len(candidates) >= max(1, int(max_rows)):
            break
        cleaned, stamp = extract_publication_date(block)
        lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
        if not lines:
            continue
        url = None
        text_lines: list[str] = []
        for line in lines:
            if url is None and line.lower().startswith(("http://", "https://")):
                url = line
                continue
            text_lines.append(line)
        if not text_lines:
            continue
        title = text_lines[0][:200]
        snippet = " ".join(text_lines[1:]).strip()
        support = f"{title}. {snippet}".strip(". ")[:400]
        if not support:
            continue
        # FC-EVIDQ §3.4: url=None дубли срезаются по тексту. Копии одной
        # публикации на РАЗНЫХ URL — не дубль пака, а групповая
        # независимость (FCT-405): их группирует `independence_group`.
        key = (f"u:{url}" if url
               else "s:" + re.sub(r"\W+", "", support.lower())[:100])
        if key in seen:
            continue
        seen.add(key)
        candidates.append(Candidate(
            url=url, title=title, snippet=snippet, intent=str(intent or ""),
            published_at=stamp,
            published_at_source="provider" if stamp else "",
            date_status="known" if stamp else "unknown"))
    return tuple(candidates)


def evidence_refs_from_search(results_text: str, *,
                              intent: str | None = None,
                              max_rows: int = 6) -> tuple[EvidenceRef, ...]:
    """Структурированные EvidenceRef из выдачи агрегатора: URL отдельно от
    текста (06D.4), support = заголовок+сниппет (без URL-дублирования).
    FC-EVIDQ (§3.4): тип источника — classify_source_kind (первоисточник/
    исследование/энциклопедия/пересказ); дубли-блоки (url=None дубль) со
    срезаны.

    FCT-502 (S3): дата провайдера больше не теряется — разбирается
    существующим `extract_publication_date` и пишется в ``published_at``;
    метка из support исключена. Совместимая обёртка над `search_candidates`
    (единый разбор пака, второго нет)."""
    return tuple(
        cand.evidence_ref()
        for cand in search_candidates(results_text, intent=intent,
                                      max_rows=max_rows))


def _sentence_windows(text: str) -> list[str]:
    """Разбить текст на предложения-кандидаты (детерминированно)."""
    cleaned = re.sub(r"\s{2,}", " ", str(text or "")).strip()
    if not cleaned:
        return []
    return [part.strip() for part in re.split(r"(?<=[.!?…])\s+", cleaned)
            if part.strip()]


def _claim_anchor_tokens(claim) -> tuple[str, ...]:
    """Токены-анкеры claim для выбора passage (метрики/имена/термы)."""
    tokens: list[str] = []
    if claim is None:
        return ()
    for metric in getattr(claim, "metrics", ()) or ():
        tokens.append(str(metric).lower())
        for number in re.findall(r"\d+(?:[.,]\d+)?", str(metric)):
            tokens.append(number)
    for term in getattr(claim, "foreign_terms", ()) or ():
        tokens.append(str(term).lower())
    for entity in getattr(claim, "entities", ()) or ():
        tokens.append(str(entity).lower())
    for anchor in getattr(claim, "context_anchor_terms", ()) or ():
        tokens.append(str(anchor).lower())
    for word in _claim_terms(getattr(claim, "text", ""), limit=8):
        if len(word) >= 4:
            tokens.append(word)
    unique: list[str] = []
    for token in tokens:
        if token and token not in unique:
            unique.append(token)
    return tuple(unique)


def _score_passage(window: str, tokens: tuple[str, ...]) -> int:
    low = str(window or "").lower()
    if not low:
        return 0
    stemmed = None
    score = 0
    for token in tokens:
        if not token:
            continue
        token_low = str(token).lower()
        if token_low in low:
            score += 1
            continue
        # R05-FC: морфологическое совпадение словоформ («оправдали» ↔
        # «оправдательный»), числа/короткие токены — только точно.
        if len(token_low) < 4 or re.search(r"\d", token_low):
            continue
        if stemmed is None:
            stemmed = {term_key(w) for w in
                       re.findall(r"[0-9a-zа-яё]+", low, re.IGNORECASE)}
        if term_key(token_low) in stemmed:
            score += 1
    return score


def _passage_matches_claim(passage: str, claim) -> bool:
    """R05-FC (FC-03): открытый текст действительно относится к тезису.

    Учитывает нормальное словоизменение/пересказ через существующую лёгкую
    морфологию (`stem_word`: снизила/снижение/снизили, выбросы/выбросов,
    полиция/полиции) и собственные структурные анкеры (число/метрика/
    сущность). При этом короткие общие слова и один регион/контекст
    материала не делают постороннюю статью доказательством.
    """
    from services.text_morphology import stem_word

    claim_text = str(getattr(claim, "text", claim) or "")
    tokens = tuple(_claim_terms(claim_text, limit=None))
    claim_stems = {stem_word(str(tok).lower().replace("ё", "е"))
                   for tok in tokens if str(tok)}
    distinctive = {st for st in claim_stems if len(st) >= 5}
    active_stems = distinctive or {st for st in claim_stems if len(st) >= 3}
    anchor_stems: set[str] = set()
    anchor_values: list[str] = []
    for source in (getattr(claim, "entities", ()) or (),
                   getattr(claim, "foreign_terms", ()) or ()):
        for value in source:
            value_low = (str(value or "").strip().lower()
                         .replace("ё", "е"))
            if len(value_low) >= 3:
                if value_low not in anchor_values:
                    anchor_values.append(value_low)
                anchor_stems.add(stem_word(value_low))
    numeric_anchors: set[str] = set()
    metric_numbers: set[str] = set()
    for metric in (getattr(claim, "metrics", ()) or ()):
        for number in re.findall(r"\d+(?:[.,]\d+)?", str(metric or "")):
            normalized = number.replace(",", ".")
            numeric_anchors.add(normalized)
            metric_numbers.add(normalized)
    for tok in tokens:
        if re.fullmatch(r"\d{2,}(?:[.,]\d+)?", str(tok)):
            numeric_anchors.add(str(tok).replace(",", "."))
    # Ведущий содержательный термин обычно субъект («Компания», «Полиция»):
    # совпадение одного субъекта с чужим числом не делает статью источником.
    lead_stem = (stem_word(str(tokens[0]).lower().replace("ё", "е"))
                 if tokens else "")

    low = str(passage or "").lower().replace("ё", "е").replace(",", ".")
    passage_stems = {
        stem_word(word) for word in re.findall(r"[0-9a-zа-яё]+", low)
        if len(word) >= 3}
    def _norm_stem(value: str) -> str:
        # частая русская чередующаяся согласная основы: снизить→снижение
        return value.replace("ж", "з")

    def _stem_matches(stem: str) -> bool:
        if stem in passage_stems:
            return True
        if len(stem) < 5:
            return False
        norm_stem = _norm_stem(stem)
        for candidate in passage_stems:
            if len(candidate) < 5:
                continue
            left_stem, right_stem = norm_stem, _norm_stem(candidate)
            common = 0
            for left, right in zip(left_stem, right_stem):
                if left != right:
                    break
                common += 1
            # лёгкая морфология/чередование основы: снизила→снижение
            # (снизи/снижен), выбросы→выбросов и т.п.
            if common >= 4 and abs(len(left_stem) - len(right_stem)) <= 2:
                return True
        return False

    matched_active = {st for st in active_stems if _stem_matches(st)}
    matched_anchor_values = [
        value for value in anchor_values
        if value in low or _stem_matches(stem_word(value))]
    matched_numbers = {num for num in numeric_anchors if num in low}
    matched_metric_numbers = {num for num in metric_numbers if num in low}
    content_ratio = len(matched_active) / max(1, len(active_stems))
    # Содержательное совпадение не сводится к ведущему субъекту/якорям
    # («Компания» + «10» в чужой заметке о расходах, «Камчатка» + «44»).
    non_anchor_content = {
        st for st in matched_active
        if st not in anchor_stems and st != lead_stem}
    # 1) существенный пересказ/словоизменение самого тезиса; для 4 терминов
    #    требуется 3 совпадения (иначе «Полиция задержала водителя»).
    if len(matched_active) >= 2 and content_ratio >= 0.7:
        return True
    # 2) собственные сильные анкеры: имена/метрики (3+) либо 2+ и
    #    содержательный термин помимо анкеров. Регион+возраст без метрики
    #    сюда не входят (44-летнюю не является измеряемой метрикой тезиса).
    strong_anchor_count = (len(matched_anchor_values)
                           + len(matched_metric_numbers))
    if strong_anchor_count >= 2:
        # именованный субъект/тикер + заявленная метрика в одном документе
        # (в т.ч. англоязычный источник с переводом остального текста).
        return True
    # 3) один собственный анкер + содержательный термин тезиса (не ведущий
    #    субъект и не сам анкер/регион-контекст).
    anchor_count = len(matched_anchor_values) + len(matched_numbers)
    if anchor_count >= 1 and non_anchor_content:
        return True
    # 4) именованный собственный анкер в документе о том же субъекте, но без
    #    заявленной метрики: страница относится к событию/субъекту тезиса и
    #    даёт конкретный пробел «сумма/число», не подтверждая число (FC-03).
    #    Обычный субъект без анкера («Компания», «Полиция») сюда не входит.
    if (matched_anchor_values and getattr(claim, "metrics", ())
            and not matched_metric_numbers):
        return True
    return False


def _claim_passage_from_html(html_text: str, *, claim=None,
                             limit: int | None = _EXCERPT_MAX_CHARS
                             ) -> tuple[str, bool]:
    """FCT-404 / R05-FC (FC-03/05): claim-specific фрагмент открытого документа.

    Документ читается ПО АБЗАЦАМ. Выбирается непрерывный диапазон от первого
    до последнего релевантного абзаца целиком: пропуск среднего абзаца из-за
    лимита запрещён (период/квалификация/основание не теряются), границы
    абзацев сохраняются, несвязанные абзацы ДО диапазона не подмешиваются.
    ``limit`` ограничивает только несвязанный fallback без якорей.
    """
    tokens = _claim_anchor_tokens(claim)
    raw = str(html_text or "")
    # R05-FC (FC-03/05, live 2.58.375): современные новостные страницы —
    # HTML с навигацией/шапкой/лентой рекомендаций вокруг статьи. Сначала
    # извлекаем основной текст существующим средством проекта (trafilatura,
    # REUSE `web_content_extractor`), иначе даже без <script> в passage
    # попадают меню, cookie-баннеры и чужие заголовки. Отсутствие библиотеки или
    # простой HTML/plain-text fixture → штатный разбор абзацев ниже.
    extracted = ""
    if re.search(r"<(?:html|body|article|main|p|div)\b", raw, re.I):
        try:
            import trafilatura
            extracted = trafilatura.extract(
                raw, include_comments=False, include_tables=True,
                include_formatting=False, include_links=False,
                favor_recall=True) or ""
        except Exception:
            extracted = ""
    paragraphs: list[str] = []
    if extracted.strip():
        paragraphs = [re.sub(r"\s+", " ", part).strip()
                      for part in re.split(r"\n+", extracted)]
        paragraphs = [
            p for p in paragraphs
            if p and not (
                len(p) < 180
                and re.search(r"(?<!\d)\d{1,2}:\d{2}(?:\s|$)", p)
                and not p.rstrip().endswith((".", "!", "?", "»")))]
    if not paragraphs:
        # HTML-обёртки пересказа часто несут огромные inline JS/CSS/JSON-LD:
        # это не текст статьи и не должно попадать в доказательную выдержку,
        # corpus финальной проверки или writer payload.
        raw = re.sub(
            r"(?is)<(script|style|noscript|svg|template)\b[^>]*>.*?</\1\s*>",
            " ", raw)
        raw = re.sub(r"(?s)<!--.*?-->", " ", raw)
        raw = re.sub(r"(?is)<(?:/p|/div|/li|/tr|/h[1-6]|br\s*/?)\s*>",
                     "\n\n", raw)
        clean = html_lib.unescape(_TAG_RE.sub(" ", raw))
        paragraphs = [re.sub(r"\s+", " ", part).strip()
                      for part in re.split(r"\n\s*\n+", clean)]
        paragraphs = [p for p in paragraphs if p]
    if not paragraphs:
        return "", False
    scored_indexes = [
        index for index, paragraph in enumerate(paragraphs)
        if _score_passage(paragraph, tokens) > 0]
    if not scored_indexes:
        fallback = next((p for p in paragraphs if len(p) >= 80),
                        paragraphs[0])
        return (fallback if limit is None
                else fallback[:limit].rstrip()), False
    # R05-FC (FC-03/05): даже при неограниченной excerpt-ёмкости отдаём
    # непрерывный релевантный диапазон абзацев, а не всю страницу с
    # скриптами/навигацией/рекламой. Внутренние абзацы диапазона не
    # пропускаются (период/квалификация/основание/обжалование сохраняются).
    first_index = min(scored_indexes)
    last_index = max(scored_indexes)
    span_text = "\n\n".join(paragraphs[first_index:last_index + 1])
    span_keys = set(_content_keys(span_text))
    # Следующий абзац может продолжать атрибуцию/итог того же события —
    # включаем его, только если он тематически связан; иначе контекст
    # остаётся непрерывным и не захватывает посторонний текст.
    while last_index + 1 < len(paragraphs):
        nxt = paragraphs[last_index + 1]
        nxt_keys = set(_content_keys(nxt))
        if nxt_keys & span_keys:
            last_index += 1
            span_keys |= nxt_keys
        else:
            break
    passage = "\n\n".join(paragraphs[first_index:last_index + 1]).strip()
    return passage, True

def _excerpt_from_html(html_text: str, *, limit: int | None = _EXCERPT_MAX_CHARS
                       ) -> str:
    """Совместимая обёртка: текст выдержки без claim-профиля.

    Оставлена для существующих вызовов/тестов; выбор claim-specific окна
    делает `_claim_passage_from_html` (FCT-404)."""
    text = _TAG_RE.sub(" ", str(html_text or ""))
    text = re.sub(r"\s{2,}", " ", text)
    for chunk in re.split(r"(?<=[.!?])\s+", text.strip()):
        chunk = chunk.strip()
        if len(chunk) >= 80:
            return chunk if limit is None else chunk[:limit].rstrip()
    if not text.strip():
        return ""
    return text.strip() if limit is None else text.strip()[:limit]


#: R05-FC (FC-03, live 2.58.375): современные новостные страницы с одним
#: HTML-документом и inline-данными регулярно превышают 64 КБ; прежний
#: потолок обрывал открытие RIA/RG/региональных агентств с too_many_bytes.
#: 1 МБ — реалистичный размер полной статьи (SafeFetcher HTML-профиль всё равно
#: ограничен своим общим 5 МБ и SSRF/redirect-политикой).
_PRIMARY_FETCH_MAX_BYTES = 1_000_000
_PRIMARY_FETCH_TIMEOUT = 8.0


async def fetch_primary_evidence(url: str, *, fetch_text=None,
                                 max_bytes: int = _PRIMARY_FETCH_MAX_BYTES,
                                 timeout: float = _PRIMARY_FETCH_TIMEOUT,
                                 excerpt_chars: int | None = _EXCERPT_MAX_CHARS,
                                 claim=None,
                                 meta: dict | None = None
                                 ) -> EvidenceRef | None:
    """Открыть страницу-кандидат через СУЩЕСТВУЮЩИЙ SafeFetcher (REUSE;
    инъекция `fetch_text` — прецедент enrich_evidence_dates). Fail-open →
    None.

    FC-03.3 (corrective 05.11.2026): успешный fetch больше НЕ повышает
    ``source_kind`` до primary. Тип источника — по происхождению
    (``classify_source_kind``: gov/edu/research/reference/secondary), поэтому
    форум, соцпост или SEO-пересказ после открытия страницы остаются
    secondary и «первоисточником» не становятся.

    FCT-404/FCT-502 (S3): из открытого документа берётся claim-specific
    фрагмент (`_claim_passage_from_html`), а не первый абзац; в ``meta``
    (out-параметр, старые вызывающие не меняются) возвращаются
    ``passage_matched``/``full_text_available``/``published_at_source``/
    ``date_status``/``failure`` для провенанса ClaimEvidence."""
    if meta is not None:
        meta.clear()
        meta.update({"passage_matched": False, "full_text_available": False,
                     "published_at_source": "", "date_status": "unknown",
                     "failure": ""})
    if not url or not str(url).lower().startswith(("http://", "https://")):
        if meta is not None:
            meta["failure"] = "unreadable"
        return None
    try:
        if fetch_text is None:
            from services.safe_fetch import SafeFetcher
            fetch_text = SafeFetcher().fetch_text
        html_text = await fetch_text(str(url), max_bytes=max_bytes,
                                     timeout=timeout)
    except Exception as exc:
        logger.info("[factcheck_planner] primary fetch failed | url=%s",
                    url, exc_info=True)
        if meta is not None:
            meta["failure"] = "unreadable"
            meta["failure_code"] = str(getattr(exc, "code", "") or "")
        return None
    passage, matched = _claim_passage_from_html(
        html_text, claim=claim,
        limit=excerpt_chars if excerpt_chars is not None else None)
    if not passage or len(passage) < 40:
        if meta is not None:
            meta["failure"] = "extract"
        return None
    published_at, _source = tf.parse_publication_date(html_text, url)
    if meta is not None:
        meta["_document_html"] = str(html_text or "")
        meta["passage_matched"] = bool(matched)
        full_length = len(re.sub(r"\s{2,}", " ", _TAG_RE.sub(" ", str(
            html_text or ""))).strip())
        meta["full_text_available"] = full_length > len(passage)
        meta["published_at_source"] = "page" if published_at else ""
        meta["date_status"] = "known" if published_at else "unknown"
        # FCT-501 (S4 U1): момент фактического получения документа — отдельная
        # ось от published_at; НЕ подставляется как дата публикации.
        meta["retrieved_at"] = int(time.time())
    return EvidenceRef(evidence_id="", url=str(url), support=passage,
                       source_kind=classify_source_kind(str(url)),
                       published_at=published_at)


def _assemble(refs: list[EvidenceRef]) -> EvidenceMap | None:
    """Проставить стабильные ID ev-N текущего прогона + allowlist.

    S14: прежний жёсткий потолок 12 ссылок снят — он молча отбрасывал уже
    полученные полезные доказательства и не входил ни в один бюджетный
    параметр. Дедупликация/allowlist сохранены; ограничение доставки —
    задача порций evidence (S15), а не скрытая потеря здесь.
    """
    assembled: list[EvidenceRef] = []
    for ref in refs:
        assembled.append(dataclasses.replace(
            ref, evidence_id=f"ev-{len(assembled) + 1}"))
    if not assembled:
        return None
    return EvidenceMap(refs=tuple(assembled),
                       allowlist=tuple(r.evidence_id for r in assembled))


async def execute_retrieval(plan: RetrievalPlan, *, aggregator,
                            fetch_text=None,
                            max_rows_per_query: int | None = None,
                            limits: "FactcheckLimits | None" = None
                            ) -> EvidenceMap | None:
    """Выполнить план: bounded запросы через существующий агрегатор +
    первоисточники через SafeFetcher → EvidenceMap текущего прогона.

    S14: размер страницы/политика открытий берутся из `FactcheckLimits`
    (заводской 20 при ON; OFF — без продуктовых caps). Ошибки запросов/
    фетчей не прерывают сбор (честная деградация); пусто → None.
    Никогда не бросает."""
    outcome = await run_retrieval(plan, aggregator=aggregator,
                                  fetch_text=fetch_text,
                                  max_rows_per_query=max_rows_per_query,
                                  limits=limits)
    return outcome.evidence_map


# ── S14: единый ресурсный контракт фактчека ─────────────────────────────────
# Заводские значения (owner §5.2, 14.11.2026). При effective budgets OFF ни
# одно из бюджетных значений не ограничивает исследование; при ON они —
# политика, а не обязательный минимум.
FACTCHECK_BUDGET_SECONDS = 120.0
FACTCHECK_BUDGET_SECONDS_MAX = 600.0
FACTCHECK_REFINE_CALLS = 24
FACTCHECK_QUERIES_TOTAL = 64
FACTCHECK_SEARCH_TEXT_CHARS = 100_000
FACTCHECK_PAGE_SIZE = 20
FACTCHECK_CLAIM_PORTION = 32
FACTCHECK_PRIMARY_FETCHES = 2
FACTCHECK_EXCERPT_CHARS = 600

#: Суммарный размер порции текстовой выдачи, уходящей в user-content ветки.
#: S14: 100 000 — размер ПОРЦИИ; остаток не уничтожается
#: (`RetrievalOutcome.search_text_portions`).
_SEARCH_TEXT_BUDGET_CHARS = FACTCHECK_SEARCH_TEXT_CHARS
#: Базовый бюджет retrieval-контура (owner §5.2): стартовый планировочный
#: бюджет, а не обязательная длительность. Имена сохранены для совместимости
#: существующих тестов/вызывающих.
_BUDGET_SECONDS_DEFAULT = FACTCHECK_BUDGET_SECONDS
_BUDGET_SECONDS_PER_EXTRA_CLAIM = 0.5
_BUDGET_SECONDS_MAX = FACTCHECK_BUDGET_SECONDS_MAX
#: §3.2/§6.4: сколько уточняющих запросов допускается на прогон при ON.
_REFINE_CALLS_DEFAULT = FACTCHECK_REFINE_CALLS

#: PG/hot-ключи ресурсного контракта (chat → global → default). Значения —
#: числа; FCT-303 (28.11.2026) регистрирует их в существующем каталоге
#: (`limits_factcheck`) с заводскими значениями `FACTCHECK_*` выше, поэтому
#: владелец задаёт их в админке, а чатовый override штатно наследуется.
_LIMIT_BASE = "limits.factcheck_retrieval_seconds"
_LIMIT_BASE_MAX = "limits.factcheck_retrieval_seconds_max"
_LIMIT_REFINE = "limits.factcheck_refine_calls"
_LIMIT_TOTAL_QUERIES = "limits.factcheck_max_queries_total"
_LIMIT_SEARCH_CHARS = "limits.factcheck_search_text_chars"
_LIMIT_PAGE_SIZE = "limits.factcheck_page_size"
_LIMIT_CLAIM_PORTION = "limits.factcheck_claim_portion"
_LIMIT_PRIMARY_FETCHES = "limits.factcheck_primary_fetches"
_LIMIT_EXCERPT_CHARS = "limits.factcheck_excerpt_chars"
#: PG-ключ master-рубильника (резолв принадлежит S1 `budget_gate`).
_BUDGETS_KEY = "flags.budgets_enabled"


@dataclasses.dataclass(frozen=True)
class FactcheckLimits:
    """Эффективные ресурсы фактчека + происхождение каждого значения.

    ``budgets_enabled=False`` (master `flags.budgets_enabled` OFF): бюджетные
    поля ``None`` — никакого продуктового deadline/cap не применяется.
    Размеры порций (``page_size``/``claim_portion``) — структурные, не бюджет.
    ``sources`` — пары (ключ, chat|global|default): сохранённое значение не
    перезаписывается, а материализованный default не выдаётся за выбор
    пользователя (SFC-5-09).
    """

    budgets_enabled: bool = True
    budget_source: str = "default"
    budget_known: bool = True
    base_seconds: float | None = FACTCHECK_BUDGET_SECONDS
    max_seconds: float | None = FACTCHECK_BUDGET_SECONDS_MAX
    refine_calls: int | None = FACTCHECK_REFINE_CALLS
    total_queries: int | None = FACTCHECK_QUERIES_TOTAL
    search_text_chars: int | None = FACTCHECK_SEARCH_TEXT_CHARS
    page_size: int = FACTCHECK_PAGE_SIZE
    claim_portion: int = FACTCHECK_CLAIM_PORTION
    primary_fetches: int | None = FACTCHECK_PRIMARY_FETCHES
    excerpt_chars: int | None = FACTCHECK_EXCERPT_CHARS
    sources: tuple[tuple[str, str], ...] = ()

    def as_meta(self) -> dict:
        """R17-safe снимок (без текстов/секретов)."""
        return {
            "budgets_enabled": bool(self.budgets_enabled),
            "budget_source": str(self.budget_source),
            "budget_known": bool(self.budget_known),
            "base_seconds": self.base_seconds,
            "max_seconds": self.max_seconds,
            "refine_calls": self.refine_calls,
            "total_queries": self.total_queries,
            "search_text_chars": self.search_text_chars,
            "page_size": self.page_size,
            "claim_portion": self.claim_portion,
            "primary_fetches": self.primary_fetches,
            "excerpt_chars": self.excerpt_chars,
            "sources": dict(self.sources),
        }


def _as_int(value, default: int) -> int:
    try:
        if isinstance(value, bool):
            return int(value)
        return int(float(value))
    except (TypeError, ValueError):
        return int(default)


def _as_float(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _limits_from_values(*, enabled: bool, budget_source: str,
                        budget_known: bool, values: dict,
                        sources: dict) -> FactcheckLimits:
    """Собрать контракт: OFF снимает бюджеты, ON применяет значения."""
    page_size = max(1, _as_int(values["page"], FACTCHECK_PAGE_SIZE))
    portion = max(1, _as_int(values["portion"], _CLAIM_UNITS_PORTION))
    if not enabled:
        return FactcheckLimits(
            budgets_enabled=False, budget_source=budget_source,
            budget_known=budget_known,
            base_seconds=None, max_seconds=None, refine_calls=None,
            total_queries=None, search_text_chars=None,
            page_size=page_size, claim_portion=portion,
            primary_fetches=None, excerpt_chars=None,
            sources=tuple(sorted(sources.items())))
    base = max(0.0, _as_float(values["base"], _BUDGET_SECONDS_DEFAULT))
    cap = max(base, _as_float(values["max"], _BUDGET_SECONDS_MAX))
    refine = max(0, _as_int(values["refine"], _REFINE_CALLS_DEFAULT))
    total = max(1, _as_int(values["total"], _MAX_QUERIES_TOTAL_DEFAULT))
    chars = max(1, _as_int(values["chars"], _SEARCH_TEXT_BUDGET_CHARS))
    fetches = max(0, _as_int(values["fetches"], _MAX_PRIMARY_FETCHES))
    excerpt = max(1, _as_int(values["excerpt"], _EXCERPT_MAX_CHARS))
    return FactcheckLimits(
        budgets_enabled=True, budget_source=budget_source,
        budget_known=budget_known, base_seconds=base, max_seconds=cap,
        refine_calls=refine, total_queries=total, search_text_chars=chars,
        page_size=page_size, claim_portion=portion,
        primary_fetches=fetches, excerpt_chars=excerpt,
        sources=tuple(sorted(sources.items())))


async def _read_limit(key: str, default, *, chat_id):
    """(значение, source) из единого read-path; fail-open на default."""
    try:
        from services import worker_settings
        value, source = await worker_settings.resolve_setting_with_source(
            key, chat_id=chat_id, default=default)
        return value, source
    except Exception:      # pragma: no cover — конфиг не рвёт контур
        return default, "default"


async def resolve_factcheck_limits(
        chat_id=None, *,
        budgets_enabled: bool | None = None,
        budget_source: str | None = None,
        budget_known: bool | None = None,
) -> FactcheckLimits:
    """Единственная async-точка эффективных ресурсов фактчека (S14).

    Приоритет master-флага принадлежит S1 (`budget_gate.resolve_budgets`):
    chat override → global → default, с last-known-valid. Фактчек не вводит
    второй master и не угадывает происхождение сохранённых значений.
    """
    if budgets_enabled is None:
        try:
            from services import budget_gate
            state = await budget_gate.resolve_budgets(chat_id)
            enabled = bool(state.enabled)
            source = str(getattr(state, "source", "default") or "default")
            known = bool(getattr(state, "known", True))
        except Exception:      # pragma: no cover — fail-open как прежде
            from config.settings import settings
            enabled = bool(getattr(settings, "BUDGETS_ENABLED", True))
            source, known = "default", False
    else:
        enabled = bool(budgets_enabled)
        source = str(budget_source or "default")
        known = bool(True if budget_known is None else budget_known)

    values, sources = {}, {}
    for name, key, default in (
            ("base", _LIMIT_BASE, _BUDGET_SECONDS_DEFAULT),
            ("max", _LIMIT_BASE_MAX, _BUDGET_SECONDS_MAX),
            ("refine", _LIMIT_REFINE, _REFINE_CALLS_DEFAULT),
            ("total", _LIMIT_TOTAL_QUERIES, _MAX_QUERIES_TOTAL_DEFAULT),
            ("chars", _LIMIT_SEARCH_CHARS, _SEARCH_TEXT_BUDGET_CHARS),
            ("page", _LIMIT_PAGE_SIZE, FACTCHECK_PAGE_SIZE),
            ("portion", _LIMIT_CLAIM_PORTION, _CLAIM_UNITS_PORTION),
            ("fetches", _LIMIT_PRIMARY_FETCHES, _MAX_PRIMARY_FETCHES),
            ("excerpt", _LIMIT_EXCERPT_CHARS, _EXCERPT_MAX_CHARS)):
        value, src = await _read_limit(key, default, chat_id=chat_id)
        values[name], sources[key] = value, src
    sources[_BUDGETS_KEY] = source
    return _limits_from_values(
        enabled=enabled, budget_source=source, budget_known=known,
        values=values, sources=sources)


def resolve_factcheck_limits_sync(chat_id=None) -> FactcheckLimits:
    """Sync-проекция для планирования (без I/O): прогретый chat override →
    hot/global → settings default. Исполнение всё равно перечитывает async
    (`run_retrieval`), поэтому sync-значение не является решающим."""
    from config.settings import settings
    from services import hot_config as hot
    from services import chat_params as cp

    enabled = None
    source = "default"
    known = True
    try:
        from services import budget_gate
        state = budget_gate.last_known_state(chat_id)
        if state is not None:
            enabled = bool(state.enabled)
            source = str(state.source)
            known = bool(state.known)
    except Exception:      # pragma: no cover
        state = None
    if enabled is None and chat_id is not None:
        value, found = cp.read_override_sync(
            int(chat_id), _BUDGETS_KEY, None)
        if found:
            enabled, source = bool(value), "chat"
    if enabled is None:
        sentinel = object()
        value = hot.get(_BUDGETS_KEY, sentinel)
        if value is not sentinel and value is not None:
            enabled, source = bool(value), "global"
    if enabled is None:
        enabled = bool(getattr(settings, "BUDGETS_ENABLED", True))
        source = "default"
        # Для глобального скоупа заводской default — достоверная резолюция;
        # для чата отсутствие прогретого слоя не позволяет исключить chat
        # override, поэтому происхождение честно помечается unknown.
        known = chat_id is None

    def _sync_value(key: str, default):
        if chat_id is not None:
            value, found = cp.read_override_sync(int(chat_id), key, None)
            if found:
                return value, "chat"
        sentinel = object()
        value = hot.get(key, sentinel)
        if value is not sentinel and value is not None:
            return value, "global"
        return default, "default"

    values, sources = {}, {}
    for name, key, default in (
            ("base", _LIMIT_BASE, _BUDGET_SECONDS_DEFAULT),
            ("max", _LIMIT_BASE_MAX, _BUDGET_SECONDS_MAX),
            ("refine", _LIMIT_REFINE, _REFINE_CALLS_DEFAULT),
            ("total", _LIMIT_TOTAL_QUERIES, _MAX_QUERIES_TOTAL_DEFAULT),
            ("chars", _LIMIT_SEARCH_CHARS, _SEARCH_TEXT_BUDGET_CHARS),
            ("page", _LIMIT_PAGE_SIZE, FACTCHECK_PAGE_SIZE),
            ("portion", _LIMIT_CLAIM_PORTION, _CLAIM_UNITS_PORTION),
            ("fetches", _LIMIT_PRIMARY_FETCHES, _MAX_PRIMARY_FETCHES),
            ("excerpt", _LIMIT_EXCERPT_CHARS, _EXCERPT_MAX_CHARS)):
        value, src = _sync_value(key, default)
        values[name], sources[key] = value, src
    sources[_BUDGETS_KEY] = source
    return _limits_from_values(
        enabled=bool(enabled), budget_source=source, budget_known=known,
        values=values, sources=sources)


def _hot_number(key: str, default: float) -> float:
    """Числовая настройка из существующего конфиг-слоя (fail-open)."""
    try:
        from services import hot_config as hot
        return float(hot.get(key, default))
    except Exception:      # pragma: no cover — конфиг не рвёт контур
        return float(default)


def _budget_seconds(claims_count: int, limits: FactcheckLimits):
    """Адаптивный бюджет ON; ``None`` — бюджеты OFF (дедлайна нет)."""
    if not limits.budgets_enabled or limits.base_seconds is None:
        return None
    extra = max(0, int(claims_count) - 1)
    base = float(limits.base_seconds)
    cap = float(limits.max_seconds if limits.max_seconds is not None else base)
    return max(base, min(cap, base * (1.0 + _BUDGET_SECONDS_PER_EXTRA_CLAIM
                                      * extra)))


def resolve_retrieval_budget(claims_count: int,
                            *, base: float | None = None,
                            limits: FactcheckLimits | None = None):
    """§3.2: адаптивный бюджет по числу существенных частей.

    S14: при effective budgets OFF возвращает ``None`` — продуктового
    deadline нет. ``base``/hot-ключи сохранены для совместимости; при
    явном ``base`` (тест/вызывающий) значение используется как политика
    вызывающего.
    """
    if limits is not None:
        if base is not None:
            return float(base)
        return _budget_seconds(claims_count, limits)
    base_value = float(_BUDGET_SECONDS_DEFAULT if base is None
                       else base)
    base_value = _hot_number(_LIMIT_BASE, base_value)
    cap = _hot_number(_LIMIT_BASE_MAX, _BUDGET_SECONDS_MAX)
    extra = max(0, int(claims_count) - 1)
    return max(base_value, min(cap, base_value *
                               (1.0 + _BUDGET_SECONDS_PER_EXTRA_CLAIM * extra)))


#: S14: прежний `_refine_calls_limit` удалён — единственный источник
#: уточняющего бюджета `FactcheckLimits.refine_calls` (OFF снимает его).


@dataclasses.dataclass(frozen=True)
class RetrievalOutcome:
    """Результат единого retrieval-контура v2 + метрики 06G.7.

    P0-FACTCHECK (§3.6): ``provider_failures`` — сколько запросов упало на
    провайдерах/транспорте; вместе с ``budget_exhausted`` это позволяет
    factcheck_service отличить технический сбой от реального отсутствия
    доказательств (сегодня оба превращались в insufficient_evidence).

    P0-FACTCHECK-CORRECTIVE (§5.1): ``empty_results`` — провайдер ОТВЕТИЛ,
    но выдача пустая; ``irrelevant_results`` — выдача была, но не прошла
    relevance-фильтр. Оба — НЕ «провайдеры недоступны» и не входят в
    ``provider_failures``.

    ASAP-FC-EVIDENCE-STYLE-02 §3.1–§3.3: ``claims`` — покрытие ПО КАЖДОЙ
    проверяемой части (запросы/провайдеры/кандидаты/открытые/роль/итог/
    причина пробела); ``off_topic_sources_dropped`` — ссылки, снятые как
    нерелевантные конкретному тезису (в «Источники» не попадают)."""
    evidence_map: EvidenceMap | None
    search_text: str                 # объединённая выдача для user-content
    queries_attempted: int
    queries_used: int
    refs_collected: int
    fetch_errors: int
    budget_exhausted: bool
    planner_version: str = PLANNER_VERSION
    provider_failures: int = 0
    empty_results: int = 0
    irrelevant_results: int = 0
    claims: tuple[ClaimCoverage, ...] = ()
    off_topic_sources_dropped: int = 0
    stale_sources_dropped: int = 0
    refine_calls: int = 0
    budget_seconds: float | None = 0.0
    #: §11.2 п.2 (ES-3): сколько кандидатов на открытие первоисточника
    #: осталось без попытки именно из-за дедлайна стадии. Отдельный счётчик:
    #: это не `source_extract_failed` и не «материалы не удалось разобрать».
    fetch_skipped_deadline: int = 0
    #: S14: сколько кандидатов не открыто из-за политики нагрузки при ON
    #: (не смешивается с дедлайном; при OFF счётчик всегда 0).
    fetch_skipped_budget: int = 0
    #: FC-07.1 (corrective 05.11.2026): все attempted queries прогона —
    #: в приватную диагностику (корреляция с correlation_id); это уже
    #: деперсонализированные строки, ушедшие в поисковик, а не текст чата.
    attempted_queries: tuple[str, ...] = ()
    #: S14 §13: машинная причина завершения retrieval (различает ранний
    #: успех, достаточное evidence, отсутствие прогресса, отказ провайдера,
    #: технический и бюджетный предел; не маскирует скрытый enforcement).
    stop_reason: str = ""
    #: S14: effective-состояние бюджетов и источник значений (без секретов).
    budgets_enabled: bool = True
    budget_source: str = "default"
    budget_known: bool = True
    limit_sources: tuple[tuple[str, str], ...] = ()
    #: S14 §5.2/§7: 100 000 символов — размер ПОРЦИИ. Полный текст не теряется:
    #: `search_text` = первая порция (совместимый контракт), `search_text_
    #: portions` = все порции, `search_text_truncated` — есть ли остаток.
    search_text_portions: tuple[str, ...] = ()
    search_text_total_chars: int = 0
    search_text_truncated: bool = False
    #: FCT-301 (S3): различимые run-level причины (не смешиваются с
    #: `providers_unavailable` и не выдаются за отсутствие фактов).
    provider_timeouts: int = 0
    rate_limits: int = 0
    cancelled: bool = False
    source_unreadable: int = 0
    source_extract_failed: int = 0

    @property
    def ok(self) -> bool:
        return bool(self.search_text) or self.evidence_map is not None

    def coverage_summary(self) -> dict:
        """§6: компактный итог охвата одного хода (без текстов и секретов)."""
        def _n(pred) -> int:
            return sum(1 for c in self.claims if pred(c))
        return {
            "total_claims": len(self.claims),
            "claims_searched": _n(lambda c: c.search_status in (
                CLAIM_SEARCH_SEARCHED, CLAIM_SEARCH_SOURCE_READ)),
            "claims_with_direct_evidence": _n(
                lambda c: bool(c.displayable_evidence)),
            "claims_partial": _n(
                lambda c: c.outcome in (CLAIM_OUTCOME_PARTIAL,
                                       CLAIM_OUTCOME_CONFLICTING)),
            "claims_unchecked_due_to_deadline": _n(
                lambda c: c.search_status == CLAIM_SEARCH_DEADLINE
                or c.status_detail == CLAIM_STATUS_DEADLINE),
            "claims_unchecked_due_to_budget": _n(
                lambda c: bool(c.budget_exhausted) and not c.displayable_evidence),
            "off_topic_sources_dropped": self.off_topic_sources_dropped,
            "stale_sources_dropped": self.stale_sources_dropped,
            "refine_calls": self.refine_calls,
            "queries_attempted": self.queries_attempted,
            "queries_used": self.queries_used,
            "budget_exhausted": bool(self.budget_exhausted),
            "stop_reason": str(self.stop_reason),
            "budgets_enabled": bool(self.budgets_enabled),
            "budget_source": str(self.budget_source),
            "planner_version": self.planner_version,
            # FCT-203/301 (S3): новые run-level поля видны в диагностике;
            # query_log_count — только счётчик (тексты запросов в событие не
            # уходят: они остаются в приватном журнале планировщика).
            "provider_timeouts": int(self.provider_timeouts),
            "rate_limits": int(self.rate_limits),
            "cancelled": bool(self.cancelled),
            "source_unreadable": int(self.source_unreadable),
            "source_extract_failed": int(self.source_extract_failed),
            "query_log_count": sum(len(getattr(c, "queries", ()) or ())
                                   for c in self.claims),
        }


def _pseudo_claim(claim_text: str) -> ClaimUnit:
    """План без claim-единиц (ручные/legacy планы) → одна единица проверки."""
    text = str(claim_text or "").strip() or "утверждение"
    years = _years(text)
    metrics = _claim_metrics(text, years)
    timeframe, event_at = _claim_timeframe(text, years)
    return ClaimUnit(claim_id="c1", text=text,
                     entities=tuple(_entities(text)),
                     metrics=tuple(metrics),
                     units=tuple(_metric_units(metrics)),
                     timeframe=timeframe,
                     timezone=_claim_timezone(text),
                     claim_type=_claim_type(text, metrics),
                     foreign_terms=tuple(_latin_terms(text)),
                     event_at=event_at)


def _combined_claim_for_passage(base: ClaimUnit,
                                claims) -> ClaimUnit:
    """R05-FC (FC-03): объединить контекст тезисов одного открытого URL.

    Один документ может покрывать несколько частей публикации; выдержка
    выбирается по совокупности их якорей, чтобы не терять соседние факты
    из-за того, что URL открылся впервые для одной части."""
    texts: list[str] = []
    entities: list[str] = []
    metrics: list[str] = []
    foreign: list[str] = []
    anchors: list[str] = []
    timeframes: list[str] = []
    for claim in claims or ():
        if claim is None:
            continue
        value = str(getattr(claim, "text", "") or "").strip()
        if value and value not in texts:
            texts.append(value)
        for target, attr in ((entities, "entities"), (metrics, "metrics"),
                             (foreign, "foreign_terms"),
                             (anchors, "context_anchor_terms")):
            for item in (getattr(claim, attr, ()) or ()):
                if str(item) and str(item) not in target:
                    target.append(str(item))
        tf_value = str(getattr(claim, "timeframe", "") or "").strip()
        if tf_value and tf_value not in timeframes:
            timeframes.append(tf_value)
    if not texts:
        return base
    return dataclasses.replace(
        base,
        text=" ".join(texts),
        entities=tuple(entities)[:8],
        metrics=tuple(metrics)[:8],
        foreign_terms=tuple(foreign)[:8],
        context_anchor_terms=tuple(anchors)[:8],
        timeframe=" ".join(timeframes[:2]).strip())


class _ClaimRun:
    """Изменяемый аккумулятор покрытия ОДНОЙ части (внутренний)."""

    def __init__(self, claim: ClaimUnit) -> None:
        self.claim = claim
        self.attempts = 0
        self.candidates = 0
        self.opened = 0
        self.providers: list[str] = []
        self.bound: dict[str, tuple[EvidenceRef, str, str]] = {}
        self.fetch_failed = 0
        self.provider_failed = 0
        self.deadline_hit = False
        self.budget_hit = False
        self.empty = 0
        self.irrelevant = 0
        #: тексты уже выполненных запросов этой части (без повторов «того же»)
        self.attempted_texts: set[str] = set()
        #: FC-07.1: URL, открытые и прочитанные в этом прогоне (run-level
        #: ``opened`` остаётся счётчиком; здесь — факт открытия по кандидату)
        self.opened_urls: set[str] = set()
        #: найденая публикация оказалась старше заявленного события (§3.3)
        self.stale_hit = False
        #: FCT-301 (S3): различимые технические исходы этой части
        self.provider_timeouts = 0
        self.rate_limits = 0
        self.unreadable = 0
        self.extract_failed = 0
        self.cancelled = False
        #: FCT-203: журнал запросов части (план + фактический исход попытки)
        self.query_log: list[dict] = []
        #: FCT-406: кандидаты, пережившие recall-гейт (для модельного раздела)
        self.kept_candidates: list[Candidate] = []
        #: FCT-404: провенанс открытых страниц (ключ — URL)
        self.opening_meta: dict[str, dict] = {}

    def key(self, ref: EvidenceRef) -> str:
        return (str(ref.url) if ref.url
                else re.sub(r"\W+", "", str(ref.support or "").lower())[:100])


def _is_stale(ref: EvidenceRef, claim: ClaimUnit) -> bool:
    """§3.3: дата ПУБЛИКАЦИИ против даты СОБЫТИЯ — старую статью нельзя
    выдавать за свежее подтверждение (таймзоны учитываются только при
    известной точке события; неизвестная точка → честно не проверяем)."""
    published = getattr(ref, "published_at", None)
    event_at = claim.event_at
    if not published or not event_at:
        return False
    return int(published) < int(event_at) - 86400


def _relevance_for(ref: EvidenceRef, claim: ClaimUnit) -> ClaimRelevance:
    """Роль доказательства для КОНКРЕТНОЙ части (словарь: текст части +
    латинские имена/тикеры + метрики; тип тезиса — причина требует причинной
    связки в источнике).

    FCT-201/401 (S3): фактчековый путь использует evidence-профиль
    ``require_anchor=True`` — supports/contradicts только при специфическом
    якоре (сущность/тикер, число с единицей, цитата, совпавший временной
    интервал); совпадение общих слов понижается до background_only. Профиль
    по умолчанию у ``claim_relevance`` сохраняет байт-паритет для
    ``direct_execution``/``evidence_policy``.
    """
    anchor_terms = tuple(dict.fromkeys(
        tuple(getattr(claim, "foreign_terms", ()) or ())
        + tuple(getattr(claim, "context_anchor_terms", ()) or ())))
    # R05-FC (FC-02): год, унаследованный поисковым запросом из соседнего
    # предложения публикации, не превращается в временной якорь/конфликт
    # доказательства для этой части.
    timeframe = str(getattr(claim, "timeframe", "") or "")
    if timeframe and timeframe.lower() not in claim.vocabulary().lower():
        timeframe = ""
    return claim_relevance(
        str(getattr(ref, "support", "") or ""),
        claim_text=claim.vocabulary(),
        anchor_terms=anchor_terms,
        metrics=claim.metrics,
        entities=claim.entities,
        claim_type=claim.claim_type,
        timeframe=timeframe,
        require_anchor=True)


def _recall_role(relevance: ClaimRelevance) -> str:
    """FCT-S3 §2.1: recall-роль кандидата из claim-aware оценки.

    off_topic — шлюз темы/роль irrelevant: в модельный раздел не попадает;
    low_overlap — контекст (background_only/слабый overlap), но не evidence;
    on_topic — displayable-роль, может стать Evidence при открытии/якоре."""
    if relevance.topic_miss or relevance.role == EVIDENCE_ROLE_IRRELEVANT:
        return RECALL_ROLE_OFF_TOPIC
    if relevance.role == EVIDENCE_ROLE_BACKGROUND:
        return RECALL_ROLE_LOW_OVERLAP
    return RECALL_ROLE_ON_TOPIC


def _strong_binding(ref: EvidenceRef, claim: ClaimUnit) -> bool:
    return _relevance_for(ref, claim).strong


def _strong_contradiction(ref: EvidenceRef, claim: ClaimUnit) -> bool:
    """R05-FC (FC-03): симметричное требование доказательности для
    опровержения. Слабое/нерелевантное «противоречие» (другая дата, человек,
    стадия, соседнее число) не завершает поиск."""
    rel = _relevance_for(ref, claim)
    if rel.role != EVIDENCE_ROLE_CONTRADICTS:
        return False
    if rel.topic_miss or rel.number_mismatch:
        return False
    return bool(rel.anchor and (rel.opposite or rel.quoted_hit
                                or rel.number_hits or rel.entity_hit))


def _has_strong_conflict(run: "_ClaimRun") -> bool:
    strong_support = False
    strong_contradict = False
    for ref, role, _note in run.bound.values():
        if role == EVIDENCE_ROLE_SUPPORTS and _strong_binding(ref, run.claim):
            strong_support = True
        if role == EVIDENCE_ROLE_CONTRADICTS and _strong_contradiction(
                ref, run.claim):
            strong_contradict = True
    return strong_support and strong_contradict


def _conflict_retry_query(claim: ClaimUnit) -> SearchQuery | None:
    """Адресный повторный запрос при конфликте сильных источников."""
    try:
        terms = _expand_terms(_claim_terms(claim.text, limit=6))
        tail_bits = list(claim.metrics)
        if claim.timeframe:
            tail_bits.append(claim.timeframe)
        tail_bits.append("опровержение")
        return _make_query(terms, INTENT_ENTITY_CHECK,
                           tail=" ".join(dict.fromkeys(
                               b for b in tail_bits if b)),
                           claim_id=claim.claim_id,
                           purpose=QUERY_PURPOSE_REFINE)
    except Exception:
        return None


def _claim_settled(run: "_ClaimRun") -> bool:
    """Тезис уже покрыт по существу: сильное подтверждение ИЛИ сильное
    опровержение при отсутствии сильного конфликта.

    R05-FC (FC-03): порог доказательности симметричен для обеих сторон;
    конфликт сильных источников НЕ завершает поиск — нужен адресный повтор
    в рамках бюджета. `qualifies` (событие без числа) — не покрытие.
    """
    if _has_strong_conflict(run):
        return False
    for ref, role, _note in run.bound.values():
        if role == EVIDENCE_ROLE_CONTRADICTS and _strong_contradiction(
                ref, run.claim):
            return True
        if role == EVIDENCE_ROLE_SUPPORTS and _strong_binding(ref, run.claim):
            return True
    return False


def _gap_note(status_detail: str, *, stale: bool = False,
              number_mismatch: bool = False) -> str:
    """§3.1/§4: КОНКРЕТНАЯ причина пробела (не «данных недостаточно»).

    FCT-301 (S3): технический исход называется своим именем и не выдаётся за
    отсутствие факта; коды не печатаются, печатается понятная причина."""
    notes = {
        CLAIM_STATUS_CONFLICTING: (
            "источники расходятся в числе/единице: заявленное значение не "
            "совпадает с тем, что дают источники"
            if number_mismatch else
            "источники расходятся: есть данные и за тезис, и против него"),
        CLAIM_STATUS_PARTIAL: ("найдено только косвенное подтверждение — "
                               "прямого источника по этому пункту нет"),
        CLAIM_STATUS_EXACT_NUMBER: ("источник по событию есть, но конкретная "
                                    "сумма/число из поста не подтверждены"),
        CLAIM_STATUS_NO_RELEVANT_SOURCES: ("подходящих источников именно по "
                                           "этому пункту не нашлось"),
        CLAIM_STATUS_SOURCE_EXTRACT: ("источник найден, но содержимое открыть "
                                      "или извлечь не удалось — технический "
                                      "исход, а не отсутствие данных"),
        CLAIM_STATUS_SOURCE_UNREADABLE: ("источник найден, но страницу не "
                                         "удалось прочитать — технический "
                                         "исход, а не отсутствие данных"),
        CLAIM_STATUS_PROVIDER_ERROR: ("поиск не ответил (технический сбой) — "
                                      "это не отсутствие данных"),
        CLAIM_STATUS_PROVIDER_TIMEOUT: ("поиск не ответил вовремя — пункт не "
                                        "проверен"),
        CLAIM_STATUS_RATE_LIMIT: ("провайдер ограничил частоту запросов — "
                                  "пункт не проверен"),
        CLAIM_STATUS_RESOURCE_LIMIT: ("исчерпан лимит поиска/источников — "
                                      "пункт не проверен полностью"),
        CLAIM_STATUS_CANCELLED: ("проверка отменена — пункт не проверен"),
        CLAIM_STATUS_DEADLINE: ("поиск прерван по лимиту времени — пункт не "
                                "проверен"),
        CLAIM_STATUS_SEARCH_NOT_STARTED: "пункт не проверялся",
        CLAIM_STATUS_CLAIM_UNIDENTIFIED: "проверяемая часть не опознана",
    }
    note = notes.get(str(status_detail or ""), "")
    if stale:
        note = (note + "; " if note else "") + (
            "найденная публикация старше заявленного события")
    return note


def _normalized_title(support: str, *, limit: int = 200) -> str:
    """FC-03.2: нормализованный title кандидата — первое предложение
    выдержки (support = «title. snippet» у строк поиска). Детерминированно."""
    text = re.sub(r"\s{2,}", " ", str(support or "")).strip()
    if not text:
        return ""
    first = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
    return first[:limit].strip()


# ── FCT-S3 §2.2/§7: детерминированные провенанс-признаки evidence ─────────

_LEGAL_RE = re.compile(
    r"\b(?:закон\w*|законопроект\w*|указ\w*|постановлени\w*|поправк\w*|"
    r"нормативн\w*|вступил\w*\s+в\s+силу|ратифик\w*)\b", re.IGNORECASE)
_STATISTIC_RE = re.compile(
    r"(?:\d+(?:[.,]\d+)?\s*%|\bопрос\w*|\bисследован\w*|\bстатистик\w*|"
    r"\bвыборк\w*|в\s+среднем)", re.IGNORECASE)
_CAUSAL_TEXT_RE = re.compile(
    r"(?:потому\s+что|из-за|в\s+результате|вследствие|причин\w*|"
    r"привел\w*\s+к)", re.IGNORECASE)
_OPINION_RE = re.compile(
    r"(?:\bсчитает\b|\bполагает\b|\bмнени\w*|по-моему|по\s+мнению|"
    r"\bоценива\w*|\bвероятно\b)", re.IGNORECASE)
_QUOTE_MARK_RE = re.compile(r"«[^«»]{8,200}»|\"[^\"]{8,200}\"")
_SPEECH_VERB_RE = re.compile(
    r"\b(?:сказа\w*|заяви\w*|сообщи\w*|цитиру\w*|отметил\w*|"
    r"подчеркну\w*|написал\w*)\b", re.IGNORECASE)
_DECLARATIVE_RE = re.compile(
    r"\b\w{3,}(?:л|ла|ло|ли|ет|ют|ит|ат|ся|тся)\b", re.IGNORECASE)
_ATTRIBUTION_RE = re.compile(
    r"(?:сообща\w*|сообщи\w*|по\s+сообщению|передаёт|передает|цитиру\w*|"
    r"по\s+данным|пресс-служб\w*|со\s+ссылкой\s+на|как\s+пиш\w*|"
    r"агентств\w*)", re.IGNORECASE)
_SUMMARY_RE = re.compile(
    r"(?:\bсводк\w*|\bитог\w*|\bдайджест\w*|\bобзор\w*)", re.IGNORECASE)
_HOST_RE = re.compile(r"^[a-z0-9.-]+", re.IGNORECASE)


def _assertion_type(support: str) -> tuple[str, str]:
    """FCT-402: тип утверждения САМОГО passage → (тип, basis-признак).

    Детерминированные маркеры; при их отсутствии — ``unknown``, а не
    догадка. Тип берётся из passage, не из claim (M-S3-18)."""
    text = str(support or "")
    if _QUOTE_MARK_RE.search(text) and _SPEECH_VERB_RE.search(text):
        return ASSERTION_ATTRIBUTED_QUOTE, "quote+speech_verb"
    if _LEGAL_RE.search(text):
        return ASSERTION_LEGAL, "legal_marker"
    if _CAUSAL_TEXT_RE.search(text):
        return ASSERTION_CAUSAL, "causal_marker"
    if _STATISTIC_RE.search(text):
        return ASSERTION_STATISTIC, "statistic_marker"
    if _OPINION_RE.search(text):
        return ASSERTION_OPINION, "opinion_marker"
    if _DECLARATIVE_RE.search(text):
        return ASSERTION_REPORT_FACT, "declarative"
    return ASSERTION_UNKNOWN, ""


def _material_role(url: str | None, support: str,
                   source_kind: str) -> tuple[str, str]:
    """FCT-403: роль материала по происхождению (официальность ≠ первичность).

    Гос-домен сам по себе ``original`` не даёт: страница с признаками чужой
    атрибуции — пресс-сводка/перепечатка. Успешный fetch роль не повышает
    (FC-03.3). ``role_basis`` — какие признаки сработали (без них ``unknown``).
    """
    text = str(support or "")
    if _SUMMARY_RE.search(text):
        return MATERIAL_ROLE_SUMMARY, "summary_marker"
    if _ATTRIBUTION_RE.search(text):
        return MATERIAL_ROLE_ATTRIBUTED_REPRINT, "attribution_marker"
    kind = str(source_kind or "secondary")
    if kind in ("primary", "research"):
        return MATERIAL_ROLE_ORIGINAL, f"host:{kind}"
    if kind == "reference":
        return MATERIAL_ROLE_SUMMARY, "host:reference"
    return MATERIAL_ROLE_UNKNOWN, f"host:{kind}"


def _host_of(url: str | None) -> str:
    raw = str(url or "").strip().lower()
    if not raw:
        return ""
    raw = re.sub(r"^https?://", "", raw)
    host = _HOST_RE.match(raw).group(0) if _HOST_RE.match(raw) else raw
    host = host.strip(".")
    parts = [p for p in host.split(".") if p]
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return host


def _independence_group(support: str, url: str | None) -> str:
    """FCT-405: детерминированная группа копий одной публикации.

    Ядро заголовка/первого предложения — общий признак перепечатки на разных
    доменах; короткое/пустое ядро группу не создаёт (тогда — домен)."""
    core = re.sub(r"\W+", " ", _normalized_title(support, limit=120).lower())
    core = " ".join(core.split())[:80]
    if len(core) >= 24:
        digest = hashlib.sha1(core.encode("utf-8")).hexdigest()[:12]
        return "t:" + digest
    host = _host_of(url)
    return ("h:" + host) if host else ""


def _evidence_version(url: str | None, published_at: int | None,
                      support: str) -> str:
    """FCT-404: стабильная версия выдержки (не зависит от времени прогона)."""
    normalized = " ".join(str(support or "").lower().split())
    payload = f"{url or ''}|{int(published_at or 0)}|{normalized}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]



def _technical_detail(run: _ClaimRun) -> tuple[str, str]:
    """Технический `status_detail` части по фактическим причинам попыток.

    FCT-301 (S3): лимит, wall-clock дедлайн, таймаут провайдера, его 429,
    нечитаемая страница и непрочитанная страница различимы; «не проверялось»
    не выдаётся ни за «нет источников», ни за лимит."""
    if run.cancelled:
        return CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_CANCELLED
    # Причины КОНКРЕТНЫХ попыток важнее run-level лимита: часть, чей провайдер
    # ответил отказом, не должна называться «исчерпан лимит».
    if run.provider_failed:
        return CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_PROVIDER_ERROR
    if run.deadline_hit:
        # Wall-clock бюджет прогона истёк до завершения части — это именно
        # deadline (публичная подпись существует), а не «нет источников».
        return CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_DEADLINE
    if run.provider_timeouts:
        return CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_PROVIDER_TIMEOUT
    if run.rate_limits:
        return CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_RATE_LIMIT
    if run.unreadable:
        return CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_SOURCE_UNREADABLE
    if run.fetch_failed or run.extract_failed:
        return CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_SOURCE_EXTRACT
    if run.budget_hit:
        return CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_RESOURCE_LIMIT
    return CLAIM_OUTCOME_INSUFFICIENT, CLAIM_STATUS_SEARCH_NOT_STARTED


#: FCT-501 (S4 U1): детерминированная оценка надёжности источника даты.
#: Это НЕ «уверенность модели»: только тип метаданных, из которых дата взята.
_TIMESTAMP_CONFIDENCE = {
    "json_ld": "high",
    "html_meta": "high",
    "page": "high",
    "planner_fetch": "high",
    "html_time": "medium",
    "url_path": "medium",
    "provider": "medium",
}


def _timestamp_confidence(source: str) -> str:
    """high|medium|low|unknown по фактическому источнику даты."""
    return _TIMESTAMP_CONFIDENCE.get(str(source or ""), "unknown")


#: FCT-023 (S4 U1): форма публикации влияет на ДОКАЗАТЕЛЬНУЮ силу. Пресс-релиз
#: (не официальный первичный источник) и авторская интерпретация не дают прямой
#: силы — на ЛЮБОМ пути привязки evidence (сниппет И открытая страница).
_NON_DIRECT_NOTE = ("пресс-релиз/интерпретация — не прямое подтверждение "
                    "факта")


def _non_direct_publication(ref, relevance) -> bool:
    """Форма публикации запрещает прямую силу этой привязке?"""
    pub_kind, _basis = classify_publication_kind(getattr(ref, "url", None))
    if pub_kind not in PUBLICATION_NON_DIRECT_KINDS:
        return False
    if relevance.role not in (EVIDENCE_ROLE_SUPPORTS,
                              EVIDENCE_ROLE_CONTRADICTS):
        return False
    return (pub_kind == "interpretation"
            or str(getattr(ref, "source_kind", "") or "") != "primary")


def _bound_role(ref, relevance) -> tuple[str, str]:
    """(эффективная роль, note) — единая точка демоции формы публикации.

    RV-S4U1-01 (review r1): путь открытия страницы пересчитывает relevance
    заново, поэтому демоция обязана применяться и там; `strength` выводится из
    роли (`qualifies → indirect`), note не теряется."""
    if _non_direct_publication(ref, relevance):
        return EVIDENCE_ROLE_QUALIFIES, _NON_DIRECT_NOTE
    return relevance.role, ""


def _finalize_claim(run: _ClaimRun) -> ClaimCoverage:
    """Итог части: статус поиска, детализированный исход, роль/ссылки, пробел.

    FCT-S3 §5: coverage части НЕ выводится из run-level статуса. Часть без
    попытки получает `claim_not_searched`, часть с evidence сохраняет его при
    любом run-level лимите. Технический исход (лимит/таймаут/429/отмена) не
    смешивается с содержательной недостаточностью."""
    claim = run.claim
    roles = [(ref, role, note) for ref, role, note in run.bound.values()]
    supports = [(r, n) for r, role, n in roles if role == EVIDENCE_ROLE_SUPPORTS]
    contradicts = [(r, n) for r, role, n in roles if role
                   == EVIDENCE_ROLE_CONTRADICTS]
    qualifies = [(r, n) for r, role, n in roles if role
                 == EVIDENCE_ROLE_QUALIFIES]
    def _read_ref(ref) -> bool:
        url = str(getattr(ref, "url", "") or "")
        return bool(url) and url in run.opened_urls

    # FC-03/04: сниппет — только навигация. Подтверждение и опровержение
    # требуют реально прочитанного документа; расхождение сниппета остаётся
    # сигналом конфликта/пробела, но не доказательством факта.
    strong_supports_all = [r for r, _n in supports
                           if _strong_binding(r, claim)]
    strong_contradicts_all = [r for r, _n in contradicts
                              if _strong_contradiction(r, claim)]
    strong_supports = [r for r in strong_supports_all if _read_ref(r)]
    strong_contradicts = [r for r in strong_contradicts_all if _read_ref(r)]
    # Числовое расхождение в сниппете — сигнал конфликта/пробела, а не
    # подтверждение или опровержение: показываем его честно, но confirmed/
    # refuted по-прежнему требуют открытого документа.
    mismatched = any(_relevance_for(r, claim).number_mismatch
                     for r, _n in qualifies + supports)
    stale = run.stale_hit or any("старше" in (n or "")
                                 for _r, _role, n in roles)

    # R05-FC (FC-03): порог доказательности симметричен для обеих сторон.
    # Слабое «противоречие» (другая дата/стадия/соседнее число) не завершает
    # поиск и не превращает тезис в опровергнутый.
    if strong_supports and not strong_contradicts_all and not mismatched:
        outcome, detail = CLAIM_OUTCOME_CONFIRMED, CLAIM_STATUS_VERIFIED
    elif strong_supports and (strong_contradicts_all or mismatched):
        outcome, detail = CLAIM_OUTCOME_CONFLICTING, CLAIM_STATUS_CONFLICTING
    elif strong_contradicts and strong_supports_all:
        outcome, detail = CLAIM_OUTCOME_CONFLICTING, CLAIM_STATUS_CONFLICTING
    elif strong_supports_all and strong_contradicts_all:
        # расхождение видно уже по сниппетам: честно сообщаем конфликт, не
        # подтверждая тезис без открытого документа
        outcome, detail = CLAIM_OUTCOME_CONFLICTING, CLAIM_STATUS_CONFLICTING
    elif strong_contradicts and not strong_supports_all:
        outcome, detail = CLAIM_OUTCOME_REFUTED, CLAIM_STATUS_REFUTED
    elif mismatched:
        # Reviewer F2: расходящиеся оценки (2,8 % и 3,1 % против заявленных
        # 3,4 %) — конфликт, а не «число не подтверждено» в вакууме.
        outcome, detail = CLAIM_OUTCOME_CONFLICTING, CLAIM_STATUS_CONFLICTING
    elif supports or qualifies:
        has_metric_hit = any(_relevance_for(r, claim).number_hits
                             for r, _n in supports)
        if claim.metrics and not has_metric_hit:
            outcome, detail = (CLAIM_OUTCOME_INSUFFICIENT,
                               CLAIM_STATUS_EXACT_NUMBER)
        else:
            outcome, detail = CLAIM_OUTCOME_PARTIAL, CLAIM_STATUS_PARTIAL
    elif run.attempts == 0:
        # FCT-301: часть без попытки — именно «не проверялась», если нет
        # более точной технической причины (лимит/дедлайн/отмена).
        outcome, detail = _technical_detail(run)
    else:
        # FCT-301 (review F1): технический исход попытки приоритетнее
        # содержательной недостаточности при ЛЮБОЙ смешанной комбинации
        # (база/уточнение, empty/429/timeout/provider_error в обе стороны):
        # часть, где поиск не завершился технически, нельзя выдавать за
        # «подходящих источников не нашлось» (§3.3).
        outcome, detail = _technical_detail(run)
        if detail == CLAIM_STATUS_SEARCH_NOT_STARTED:
            outcome, detail = (CLAIM_OUTCOME_INSUFFICIENT,
                               CLAIM_STATUS_NO_RELEVANT_SOURCES)

    if run.opened or any(str(r.source_kind) == "primary" for r in
                         (item[0] for item in roles)):
        search_status = CLAIM_SEARCH_SOURCE_READ
    elif run.bound:
        search_status = CLAIM_SEARCH_SEARCHED
    elif run.provider_failed or run.provider_timeouts or run.rate_limits:
        search_status = CLAIM_SEARCH_PROVIDER_FAILED
    elif run.fetch_failed or run.unreadable or run.extract_failed:
        search_status = CLAIM_SEARCH_SOURCE_FAILED
    elif run.budget_hit:
        search_status = CLAIM_SEARCH_RESOURCE_LIMIT
    elif run.deadline_hit:
        search_status = CLAIM_SEARCH_DEADLINE
    elif run.attempts:
        search_status = CLAIM_SEARCH_SEARCHED
    else:
        search_status = CLAIM_SEARCH_NOT_ATTEMPTED

    detail_for_note = detail
    if outcome == CLAIM_OUTCOME_INSUFFICIENT and stale and detail in (
            CLAIM_STATUS_PARTIAL, CLAIM_STATUS_NO_RELEVANT_SOURCES):
        detail_for_note = CLAIM_STATUS_NO_RELEVANT_SOURCES
    note = "" if outcome in (CLAIM_OUTCOME_CONFIRMED,
                             CLAIM_OUTCOME_REFUTED) else _gap_note(
        detail_for_note, stale=stale,
        number_mismatch=bool(mismatched and not strong_supports))

    seen_groups: set[str] = set()
    evidence_items: list[ClaimEvidence] = []
    for ref, role, note_item in roles:
        url = ref.url
        support = str(getattr(ref, "support", "") or "")
        relevance = _relevance_for(ref, claim)
        opening = run.opening_meta.get(str(url or ""), {})
        opened = str(url or "") in run.opened_urls
        source_kind = str(getattr(ref, "source_kind", "") or "secondary")
        material_role, role_basis = _material_role(url, support, source_kind)
        assertion_type, assertion_basis = _assertion_type(support)
        group = _independence_group(support, url)
        independent = not (group and group in seen_groups)
        if group:
            seen_groups.add(group)
        published_at = getattr(ref, "published_at", None)
        published_source = str(opening.get("published_at_source") or "")
        if not published_source and published_at:
            published_source = "provider"
        basis = tuple(relevance.basis)
        if role in DISPLAYABLE_EVIDENCE_ROLES and not basis:
            # FCT-402: displayable-роль без объяснимого основания запрещена
            basis = (assertion_basis or "anchor",)
        # FCT-023 (S4 U1): сила выводится из ЭФФЕКТИВНОЙ роли привязки (с
        # учётом демоции формы публикации), а не из свежего пересчёта:
        # qualifies/неоткрытый сниппет — indirect; supports+opened — direct
        # (кроме расхождения числа).
        if role == EVIDENCE_ROLE_QUALIFIES:
            strength = "indirect"
        elif role in (EVIDENCE_ROLE_SUPPORTS, EVIDENCE_ROLE_CONTRADICTS):
            strength = relevance.strength if opened else "indirect"
        else:
            strength = relevance.strength
        # FCT-023 (S4 U1, D2): форма публикации — отдельная ось; source_kind
        # не меняется. Пресс-релиз/интерпретация не дают прямой силы (роль
        # понижена при привязке), но остаются видимыми с честной меткой.
        pub_kind, pub_basis = classify_publication_kind(url)
        evidence_items.append(ClaimEvidence(
            claim_id=claim.claim_id,
            evidence_id=str(getattr(ref, "evidence_id", "") or ""),
            url=url, role=role, published_at=published_at,
            event_at=claim.event_at, note=note_item,
            passage=support,
            strength=strength,
            title=_normalized_title(support),
            opened=opened,
            basis=basis,
            assertion_type=assertion_type,
            snippet_only=not opened,
            full_text_available=bool(opening.get("full_text_available")),
            evidence_version=_evidence_version(url, published_at, support),
            material_role=material_role,
            role_basis=role_basis,
            independence_group=group,
            independent=independent,
            published_at_source=published_source,
            date_status=("known" if published_at else "unknown"),
            publication_kind=pub_kind,
            publication_kind_basis=pub_basis,
            # FCT-501: раздельные даты; неизвестное остаётся None/unknown.
            claim_valid_from=getattr(claim, "valid_from", None),
            claim_valid_to=getattr(claim, "valid_to", None),
            retrieved_at=(int(opening["retrieved_at"])
                          if opening.get("retrieved_at") is not None else None),
            original_posted_at=getattr(claim, "original_posted_at", None),
            timezone=str(getattr(claim, "timezone", "") or ""),
            timestamp_source=published_source,
            timestamp_confidence=_timestamp_confidence(published_source),
            # FCT-702: медиа-флаг только у затронутой части.
            unverified_media=bool(getattr(claim, "unverified_media", False))))
    evidence_tuple = tuple(evidence_items)
    return ClaimCoverage(
        claim=claim, search_status=search_status, status_detail=detail,
        outcome=outcome, reason_code=CLAIM_OUTCOME_REASON.get(detail_for_note),
        gap_note=note, queries_count=run.attempts,
        candidates=run.candidates, opened=run.opened,
        provider_status=tuple(run.providers),
        evidence=evidence_tuple,
        citation_ids=tuple(e.evidence_id for e in evidence_tuple
                           if e.evidence_id),
        budget_exhausted=bool(run.budget_hit),
        queries=tuple(dict(entry) for entry in run.query_log))


#: S14 §6.3: содержательные причины завершения retrieval. Значения —
#: машинные (для логов/метрик); текст причины не является пользовательским
#: ответом. `unexplained_stop` — специальный маркер скрытого enforcement:
#: исполнение прекратилось без отслеженной причины.
STOP_SUFFICIENT_EVIDENCE = "sufficient_evidence"
STOP_NO_PROGRESS = "no_progress"
STOP_PROVIDERS_UNAVAILABLE = "providers_unavailable"
#: FCT-301 (S3): продуктовый лимит и wall-clock бюджет различимы; сам
#: `budget_exhausted` остаётся совместимым агрегатом для старых потребителей.
STOP_RESOURCE_LIMIT = "resource_limit"
STOP_GLOBAL_DEADLINE = "global_deadline"
STOP_PROVIDER_TIMEOUT = "provider_timeout"
STOP_RATE_LIMIT = "rate_limit"
#: Совместимые псевдонимы прежних значений (не эмитятся новым кодом):
#: оставлены, чтобы старые читатели/тесты импортировались без NameError.
STOP_BUDGET_EXHAUSTED = STOP_RESOURCE_LIMIT
STOP_TECHNICAL_LIMIT = STOP_PROVIDER_TIMEOUT
STOP_PATHS_EXHAUSTED = "paths_exhausted"
STOP_CANCELLED = "cancelled"
STOP_UNEXPLAINED = "unexplained_stop"
STOP_NOT_STARTED = "not_started"


def _text_portions(text: str, size: int | None) -> tuple[str, ...]:
    """Разбить текст на порции БЕЗ потери: `"".join(portions) == text`."""
    value = str(text or "")
    if not value:
        return ()
    if size is None or int(size) <= 0 or len(value) <= int(size):
        return (value,)
    step = int(size)
    return tuple(value[start:start + step]
                 for start in range(0, len(value), step))


async def run_retrieval(plan: RetrievalPlan, *, aggregator,
                        fetch_text=None,
                        max_rows_per_query: int | None = None,
                        budget_seconds: float | None = None,
                        refine_calls: int | None = None,
                        limits: "FactcheckLimits | None" = None,
                        is_cancelled=None,
                        ) -> RetrievalOutcome:
    """Единый контур: план → запросы ПО КАЖДОЙ части → структурный evidence +
    типизированный раздел кандидатов. Дедлайн бюджета/ошибки запросов —
    честная деградация (partial результат, пусто → ok=False).

    ASAP-FC-EVIDENCE-STYLE-02 §3: каждая claim-единица получает базовую
    попытку; далее coverage-loop добавляет уточнение ТОЛЬКО для непокрытых
    частей.

    S14 FACTCHECK-REQUEST-INTEGRITY §5–6: ресурсы берутся из
    `FactcheckLimits`. При effective budgets OFF (`budgets_enabled=False`)
    нет продуктового дедлайна, общего/уточняющего cap и char-бюджета —
    исполняются все запросы плана и уточнения по содержательной надобности;
    при ON действуют 120/600 с, 24 уточняющих и 64 общих (базовые+уточняющие
    ВМЕСТЕ), 100 000 символов — размер порции, 20 результатов на страницу,
    32 claim units — размер порции. Поиск завершается по содержательному
    состоянию (`stop_reason`), а не по счётчику.

    FCT-S3 §3/§5/§6: run-level лимит (`resource_limit`/`global_deadline`) и
    явная отмена (`is_cancelled`) различимы; `search_text` — проекция
    переживших recall-гейт кандидатов с типизированной шапкой, а не сырой
    пак (отсеянные кандидаты в модель не попадают); фетчи распределяются по
    частям, а не забираются первой. `CancelledError` наружу пробрасывается
    (семантика asyncio не ломается), фактическая отмена фиксируется
    вызывающим через `is_cancelled`.
    """
    loop = asyncio.get_running_loop()
    claims = tuple(plan.claims) if plan is not None and plan.claims else ()
    if not claims and plan is not None:
        base_text = str(plan.claim_text or "").strip()
        if not base_text and plan.queries:
            base_text = str(plan.queries[0].text or "")
        if base_text:
            claims = (_pseudo_claim(base_text),)
    if limits is None:
        limits = await resolve_factcheck_limits(
            getattr(plan, "chat_id", None) if plan is not None else None)
    if budget_seconds is not None:
        budget: float | None = float(budget_seconds)
    else:
        budget = _budget_seconds(len(claims) or 1, limits)
    deadline = loop.time() + budget if budget is not None else None
    page_limit = (max(1, int(max_rows_per_query))
                  if max_rows_per_query is not None
                  else max(1, int(limits.page_size)))
    refine_limit = (max(0, int(refine_calls)) if refine_calls is not None
                    else limits.refine_calls)
    total_limit = limits.total_queries
    #: FCT-302 §5: открытий не больше, чем частей (при ON); OFF — без cap.
    if limits.primary_fetches is None:
        fetch_limit = None
    else:
        fetch_limit = min(int(limits.primary_fetches),
                          max(1, len(claims) or 1))
    excerpt_chars = limits.excerpt_chars
    outcome_empty = RetrievalOutcome(
        evidence_map=None, search_text="", queries_attempted=0,
        queries_used=0, refs_collected=0, fetch_errors=0,
        budget_exhausted=False, provider_failures=0,
        claims=(), budget_seconds=budget, stop_reason=STOP_NOT_STARTED,
        budgets_enabled=bool(limits.budgets_enabled),
        budget_source=str(limits.budget_source),
        budget_known=bool(limits.budget_known),
        limit_sources=tuple(limits.sources))
    if plan is None or not plan.queries or aggregator is None:
        return outcome_empty

    relevance_search = getattr(aggregator, "search_relevant", None)
    runs: list[_ClaimRun] = [_ClaimRun(claim) for claim in claims]
    counters = {"attempted": 0, "used": 0, "fetch_errors": 0,
                "provider_failures": 0, "empty": 0, "irrelevant": 0,
                "off_topic": 0, "stale": 0, "refine": 0,
                "timeouts": 0, "rate_limits": 0, "unreadable": 0,
                "extract_failed": 0}
    resource_limit_hit = False
    global_deadline_hit = False
    technical_deadline = False
    cancelled = False
    stop_reason = ""

    def _deadline_now() -> bool:
        return deadline is not None and loop.time() >= deadline

    def _cancel_requested() -> bool:
        if is_cancelled is None:
            return False
        try:
            return bool(is_cancelled())
        except Exception:      # pragma: no cover — отмена не рвёт контур
            return False

    async def _invoke(query: SearchQuery, query_terms, timeout_budget, trace):
        if relevance_search is not None:
            if timeout_budget is not None:
                try:
                    return await relevance_search(
                        query.text, query.max_symbols,
                        relevance_terms=query_terms,
                        timeout_budget=timeout_budget, trace=trace)
                except TypeError:
                    try:
                        return await relevance_search(
                            query.text, query.max_symbols,
                            relevance_terms=query_terms,
                            timeout_budget=timeout_budget)
                    except TypeError:
                        pass
            try:
                return await relevance_search(
                    query.text, query.max_symbols,
                    relevance_terms=query_terms, trace=trace)
            except TypeError:
                return await relevance_search(
                    query.text, query.max_symbols,
                    relevance_terms=query_terms)
        try:
            return await aggregator.search(query.text, query.max_symbols,
                                           trace=trace)
        except TypeError:
            return await aggregator.search(query.text, query.max_symbols)

    async def _attempt(query: SearchQuery, run: _ClaimRun) -> None:
        nonlocal resource_limit_hit, global_deadline_hit, technical_deadline
        nonlocal cancelled
        if total_limit is not None and counters["attempted"] >= int(total_limit):
            resource_limit_hit = True
            run.budget_hit = True
            return
        remaining = None
        if deadline is not None:
            remaining = deadline - loop.time()
            if remaining <= 0:
                global_deadline_hit = True
                run.budget_hit = True
                return
        if _cancel_requested():
            cancelled = True
            run.cancelled = True
            return
        counters["attempted"] += 1
        run.attempts += 1
        run.attempted_texts.add(str(query.text).lower())
        query_terms = _claim_terms(query.text, limit=10)
        per_query_budget = None
        if remaining is not None:
            # Не делим бюджет на «среднюю долю» каждого запроса: это создавало
            # искусственно короткий транспортный timeout при 40–64 запросах.
            # Каждый вызов может использовать остаток продуктового бюджета;
            # фактический сетевой timeout провайдера сохраняется внутри
            # агрегатора, а дедлайн проверяется после вызова.
            per_query_budget = max(1.0, remaining)
        log_entry = {"claim_id": run.claim.claim_id, "text": str(query.text)[:160],
                     "intent": query.intent, "purpose": query.purpose,
                     "provider": "", "outcome": "", "cause": "",
                     "latency_ms": None}
        run.query_log.append(log_entry)
        trace: dict = {}
        started_at = loop.time()
        try:
            chunk = await _invoke(query, query_terms, per_query_budget, trace)
        except Exception as exc:
            cause = str(getattr(exc, "reason", "") or "")
            provider = str(trace.get("provider") or "") or "search"
            log_entry.update({"provider": provider,
                              "outcome": "failed", "cause": cause or "provider_error",
                              "latency_ms": int((loop.time() - started_at) * 1000)})
            if cause == "empty_results":
                counters["empty"] += 1
                run.empty += 1
            elif cause == "irrelevant_results":
                counters["irrelevant"] += 1
                run.irrelevant += 1
            elif cause == "rate_limit":
                # FCT-301: 429/квота провайдера — отдельный исход, не общий сбой.
                counters["rate_limits"] += 1
                run.rate_limits += 1
                counters["provider_failures"] += 1
            elif cause in ("timeout", "budget"):
                # Транспортный/провайдерский предел конкретного вызова —
                # НЕ продуктовый бюджет всего исследования (SFC-13-03).
                technical_deadline = True
                counters["timeouts"] += 1
                run.provider_timeouts += 1
                counters["provider_failures"] += 1
            else:
                counters["provider_failures"] += 1
                run.provider_failed += 1
            run.providers.append(
                f"{query.intent}:{provider}:{cause or 'provider_error'}")
            logger.info("[factcheck_planner] query failed | claim=%s | "
                        "intent=%s | provider=%s | cause=%s",
                        run.claim.claim_id, query.intent, provider,
                        cause or "provider_error")
            if _deadline_now():
                global_deadline_hit = True
                run.deadline_hit = True
            return
        if not chunk or not str(chunk).strip():
            counters["empty"] += 1
            run.empty += 1
            log_entry.update({"provider": "", "outcome": "empty",
                              "cause": "empty_results",
                              "latency_ms": int(
                                  (loop.time() - started_at) * 1000)})
            run.providers.append(f"{query.intent}:empty")
            return
        counters["used"] += 1
        if _deadline_now():
            # §3.2/§5.2: wall-clock бюджет ИСЧЕРПАН этим вызовом — честно
            # фиксируем, чтобы оставшиеся части не выдавались за проверенные.
            global_deadline_hit = True
            run.deadline_hit = True
        candidates = search_candidates(str(chunk), intent=query.intent,
                                       max_rows=page_limit)
        run.candidates += len(candidates)
        provider = str(trace.get("provider") or "") or "search"
        latency = int((loop.time() - started_at) * 1000)
        log_entry.update({"provider": provider, "outcome": "ok",
                          "latency_ms": latency})
        run.providers.append(f"{query.intent}:{provider}:ok:{latency}ms")
        for cand in candidates:
            if not cand.url:
                # Строка без URL не может быть доказательством (её нельзя
                # открыть и проверить) и в модельный раздел не идёт: это
                # некандидат, а не «контекст».
                counters["irrelevant"] += 1
                run.irrelevant += 1
                continue
            ref = cand.evidence_ref()
            key = run.key(ref)
            if key in run.bound:
                continue
            relevance = _relevance_for(ref, run.claim)
            # FCT-023 (S4 U1, D2): форма публикации влияет на ДОКАЗАТЕЛЬНУЮ
            # силу, не только на подпись: пресс-релиз (если это не
            # официальный первичный источник) и авторская интерпретация не
            # дают прямой силы — роль понижается до qualifies (strength →
            # indirect). `source_kind` не меняется.
            bound_role, non_direct_note = _bound_role(ref, relevance)
            if bound_role != relevance.role:
                relevance = dataclasses.replace(relevance, role=bound_role)
            if _is_stale(ref, run.claim):
                counters["stale"] += 1
                run.stale_hit = True
                continue
            recall_role = _recall_role(relevance)
            if recall_role == RECALL_ROLE_OFF_TOPIC:
                counters["off_topic"] += 1
                continue
            # FCT-406: в модельный раздел попадают только пережившие
            # recall-гейт кандидаты; отсеянные — только счётчиком.
            run.kept_candidates.append(dataclasses.replace(
                cand, claim_id=run.claim.claim_id,
                recall_role=recall_role,
                recall_anchors=tuple(relevance.basis)))
            if recall_role == RECALL_ROLE_LOW_OVERLAP:
                continue            # контекст, но не evidence
            note = non_direct_note
            if not note and relevance.role == EVIDENCE_ROLE_QUALIFIES \
                    and run.claim.metrics:
                note = "число/сумма тезиса в источнике не найдены"
            run.bound[key] = (dataclasses.replace(
                ref, claims=(run.claim.claim_id,),
                event_at=run.claim.event_at), relevance.role, note)

    # Проход 1 (§3.2): базовая попытка ПО КАЖДОЙ существенной части.
    for run in runs:
        queries = plan.queries_for(run.claim.claim_id)
        if not queries:
            # Запроса нет: при ON это упёршийся общий бюджет, при OFF —
            # структурная аномалия вызывающего (честно отмечаем, не прячем).
            if total_limit is not None:
                run.budget_hit = True
                resource_limit_hit = True
            continue
        for query in queries:
            if query.purpose == QUERY_PURPOSE_REFINE:
                continue
            if _deadline_now():
                global_deadline_hit = True
                run.deadline_hit = True
                break
            if total_limit is not None and \
                    counters["attempted"] >= int(total_limit):
                resource_limit_hit = True
                run.budget_hit = True
                break
            await _attempt(query, run)
    # Части, до которых общий бюджет не дошёл, честно помечаются лимитом
    # (а не «источников не нашлось»); wall-clock дедлайн — отдельной причиной.
    if resource_limit_hit:
        for run in runs:
            if run.attempts == 0 and not _claim_settled(run):
                run.budget_hit = True
    if global_deadline_hit:
        for run in runs:
            if run.attempts == 0 and not _claim_settled(run):
                run.deadline_hit = True

    # Проход 2 (§3.2/§6.4): уточнения — только непокрытым частям; при ON
    # 24 уточняющих и общий 64 включают и базовые, и уточняющие запросы.
    refine_left = refine_limit
    for run in runs:
        if _claim_settled(run):
            continue
        if total_limit is not None and \
                counters["attempted"] >= int(total_limit):
            resource_limit_hit = True
            break
        if _deadline_now():
            global_deadline_hit = True
            break
        if refine_left is not None and refine_left <= 0:
            resource_limit_hit = True
            break
        # Reviewer F5: уточнение нужно, пока тезис НЕ подтверждён сильно и не
        # опровергнут. Любая показанная ссылка (в т.ч. `qualifies` — «событие
        # есть, числа нет») покрытием не считается.
        if run.attempts == 0 and not run.provider_failed:
            continue
        planned = [q for q in plan.queries_for(run.claim.claim_id)
                   if q.purpose == QUERY_PURPOSE_REFINE]
        query = planned[0] if planned else refinement_query_for(run.claim)
        if _has_strong_conflict(run):
            conflict_query = _conflict_retry_query(run.claim)
            if (conflict_query is not None
                    and conflict_query.text.lower()
                    not in run.attempted_texts):
                query = conflict_query
        if query is None:
            continue
        if query.text.lower() in run.attempted_texts:
            # §3.2: не повторять уже сделанный запрос — это не уточнение.
            continue
        if refine_left is not None:
            refine_left -= 1
        counters["refine"] += 1
        await _attempt(query, run)
    if resource_limit_hit:
        for run in runs:
            if run.attempts == 0 and not _claim_settled(run):
                run.budget_hit = True
    if global_deadline_hit:
        for run in runs:
            if run.attempts == 0 and not _claim_settled(run):
                run.deadline_hit = True

    # §3.3: URL ≠ доказательство — содержимое достаётся только для строк,
    # привязанных к своей части; превышение бюджета больше не маскируется.
    # ES-3: кандидаты, не открытые ИМЕННО из-за дедлайна, считаются отдельно.
    eligible: dict[str, list[tuple[EvidenceRef, str]]] = {}
    eligible_urls: list[str] = []
    if plan.needs_primary_fetch:
        for run in runs:
            queued = sorted(
                ((ref, role) for ref, role, _n in run.bound.values()
                 if role in (EVIDENCE_ROLE_SUPPORTS, EVIDENCE_ROLE_QUALIFIES)
                 and ref.url),
                key=lambda pair: 0 if pair[1] == EVIDENCE_ROLE_SUPPORTS else 1)
            eligible[run.claim.claim_id] = queued
            for ref, _role in queued:
                if ref.url not in eligible_urls:
                    eligible_urls.append(ref.url)
    fetch_skipped_budget = 0
    fetch_limit_reached = False
    fetched_total = 0
    fetch_attempts = 0
    seen_urls: set[str] = set()
    queues = [eligible.get(run.claim.claim_id, []) for run in runs]
    if plan.needs_primary_fetch:
        stop_fetch = False
        while not stop_fetch:
            progressed = False
            for index, run in enumerate(runs):
                if fetch_limit is not None and \
                        fetch_attempts >= int(fetch_limit):
                    fetch_limit_reached = True
                    stop_fetch = True
                    break
                if _deadline_now() or _cancel_requested():
                    if _cancel_requested():
                        cancelled = True
                        run.cancelled = True
                    else:
                        global_deadline_hit = True
                    stop_fetch = True
                    break
                queue = queues[index]
                ref = None
                while queue:
                    candidate_ref, _role = queue.pop(0)
                    if candidate_ref.url and candidate_ref.url not in seen_urls:
                        ref = candidate_ref
                        break
                if ref is None:
                    continue
                # FCT-302: одно открытие на часть за раунд — первая часть не
                # забирает весь cap, неразрешённые части получают попытку.
                seen_urls.add(ref.url)
                fetch_attempts += 1
                fetch_meta: dict = {}
                url_claims = [
                    other.claim for other in runs
                    if any(str(getattr(bound_ref, "url", "") or "")
                           == str(ref.url)
                           for bound_ref, _r, _n in other.bound.values())]
                passage_claim = _combined_claim_for_passage(
                    run.claim, url_claims)
                primary = await fetch_primary_evidence(
                    ref.url, fetch_text=fetch_text,
                    excerpt_chars=excerpt_chars, claim=passage_claim,
                    meta=fetch_meta)
                progressed = True
                if primary is None:
                    counters["fetch_errors"] += 1
                    run.fetch_failed += 1
                    if fetch_meta.get("failure") == "unreadable":
                        counters["unreadable"] += 1
                        run.unreadable += 1
                    else:
                        counters["extract_failed"] += 1
                        run.extract_failed += 1
                    continue
                # R05-FC (FC-03/05): документ открыт один раз, но его абзацы
                # привязываются к КАЖДОЙ части, цитирующей этот URL. Иначе
                # соседние части подтверждались бы старым коротким сниппетом
                # без фактов открытого текста.
                document_html = str(fetch_meta.pop("_document_html", "") or "")
                clean_meta = dict(fetch_meta)
                if document_html:
                    # R05-FC (FC-03, live 2.58.375): открытый документ
                    # проверяется также против частей материала, оставшихся
                    # вообще без привязанных кандидатов (их собственный поиск
                    # не дал релевантных источников). Части с техническим
                    # сбоем/дедлайном/бюджетом не маскируются; связь возникает
                    # только по relevance персонального абзацного диапазона.
                    citing_runs = [
                        other for other in runs
                        if other is run or any(
                            str(getattr(bound_ref, "url", "") or "")
                            == str(ref.url)
                            for bound_ref, _r, _n in other.bound.values())]
                    extra_runs = [
                        other for other in runs
                        if other not in citing_runs and not other.bound
                        and other.attempts > 0
                        and not other.provider_failed
                        and not other.deadline_hit
                        and not other.budget_hit]
                    url_runs = citing_runs + extra_runs
                    extra_run_ids = {id(other) for other in extra_runs}
                else:
                    url_runs = [run]
                    extra_run_ids = set()
                for target_run in url_runs:
                    passage = str(primary.support or "")
                    matched_meta = dict(clean_meta)
                    if document_html:
                        claim_passage, claim_matched = _claim_passage_from_html(
                            document_html, claim=target_run.claim,
                            limit=excerpt_chars)
                        if claim_passage:
                            passage = claim_passage
                        matched_meta["passage_matched"] = bool(claim_matched)
                    # R05-FC (FC-03): открытая страница засчитывается как
                    # прочитанное доказательство только при содержательном
                    # совпадении с тезисом (не по одному общему региону/дате
                    # из кандидата/snippet). Иначе оставляем сниппет как был:
                    # посторонний текст (например, чужая статья на сайте) не
                    # становится «supports».
                    if document_html and not _passage_matches_claim(
                            passage, target_run.claim):
                        # Открытая страница тематически относится к тезису,
                        # но не содержит его существа (другое действие/объект):
                        # старый «подходящий» сниппет этого URL не остаётся
                        # доказательством. Полностью посторонняя страница
                        # (ошибка/заглушка по URL) не отменяет сниппет как
                        # навигацию, но открытой опорой он всё равно не станет.
                        page_ref = dataclasses.replace(
                            primary, support=passage,
                            claims=(target_run.claim.claim_id,),
                            event_at=target_run.claim.event_at)
                        page_rel = _relevance_for(page_ref, target_run.claim)
                        if (not page_rel.topic_miss
                                and page_rel.role in DISPLAYABLE_EVIDENCE_ROLES):
                            if target_run.bound.pop(str(ref.url or ""), None
                                                    ) is not None:
                                counters["off_topic"] += 1
                        continue
                    target_primary = dataclasses.replace(
                        primary, support=passage or primary.support,
                        claims=(target_run.claim.claim_id,),
                        event_at=target_run.claim.event_at)
                    relevance = _relevance_for(target_primary, target_run.claim)
                    bound_role, non_direct_note = _bound_role(
                        target_primary, relevance)
                    if bound_role != relevance.role:
                        relevance = dataclasses.replace(
                            relevance, role=bound_role)
                    key = target_run.key(target_primary)
                    if _is_stale(target_primary, target_run.claim):
                        counters["stale"] += 1
                        target_run.stale_hit = True
                        if target_run.bound.pop(key, None) is not None:
                            counters["off_topic"] += 1
                        continue
                    if relevance.role not in DISPLAYABLE_EVIDENCE_ROLES:
                        counters["off_topic"] += 1
                        if target_run is not run:
                            # Старый сниппет этого URL не должен оставаться
                            # доказательством, если открытый текст не покрывает
                            # тезис.
                            target_run.bound.pop(key, None)
                        continue
                    fetched_total += 1
                    target_run.opened += 1
                    target_run.opened_urls.add(str(target_primary.url or ""))
                    target_run.opening_meta[str(ref.url)] = dict(matched_meta)
                    previous = target_run.bound.get(key)
                    kind = str(target_primary.source_kind or "secondary")
                    if previous is not None:
                        prev_kind = str(previous[0].source_kind or "")
                        if prev_kind and prev_kind != "secondary":
                            kind = prev_kind
                    target_primary = dataclasses.replace(
                        target_primary, source_kind=kind)
                    target_run.bound[key] = (
                        target_primary, relevance.role, non_direct_note)
            if not progressed:
                break
    if fetch_limit_reached:
        # Политика нагрузки ON: сколько релевантных кандидатов осталось
        # неоткрытыми именно из-за предела (не «источников не нашлось»).
        fetch_skipped_budget = len(
            [u for u in eligible_urls if u not in seen_urls])

    # Сборка EvidenceMap: только привязанные к claim ссылки; ev-N назначаются
    # после сортировки (сильные подтверждения и покрытие нескольких частей
    # первыми), поэтому порядок ссылок детерминирован.
    grouped: dict[str, EvidenceRef] = {}
    for run in runs:
        for ref, _role, _note in run.bound.values():
            key = str(ref.url) if ref.url else \
                re.sub(r"\W+", "", str(ref.support or "").lower())[:100]
            existing = grouped.get(key)
            if existing is None:
                grouped[key] = dataclasses.replace(
                    ref, claims=(run.claim.claim_id,))
            else:
                grouped[key] = dataclasses.replace(
                    existing,
                    claims=tuple(sorted(set(existing.claims)
                                        | {run.claim.claim_id})))
    ordered = sorted(
        grouped.values(),
        key=lambda r: (-_strong_binding_count(r, runs), -len(r.claims),
                       str(r.url or "")))
    evidence_map = _assemble(list(ordered))
    # ID назначаются в _assemble → переносим их в покрытие частей.
    ids_by_url = {}
    if evidence_map is not None:
        for ref in evidence_map.refs:
            ids_by_url[ref.url or re.sub(
                r"\W+", "", str(ref.support or "").lower())[:100]] = \
                ref.evidence_id
    coverage: list[ClaimCoverage] = []
    for run in runs:
        remapped = []
        for ref, role, note in run.bound.values():
            key = ref.url or re.sub(r"\W+", "", str(ref.support or "").lower())[:100]
            remapped.append((dataclasses.replace(
                ref, evidence_id=ids_by_url.get(key, "")), role, note))
        run.bound = {f"{i}": item for i, item in enumerate(remapped)}
        coverage.append(_finalize_claim(run))

    # FCT-406: модельный раздел — проекция recall-выживших кандидатов с
    # типизированной шапкой. Отсеянные (off_topic) в текст не попадают;
    # проверяемые ссылки живут только в EvidenceMap.
    projection: list[str] = []
    projected_urls: set[str] = set()
    for run in runs:
        for cand in run.kept_candidates:
            key = str(cand.url or "")
            if key and key in projected_urls:
                continue
            if key:
                projected_urls.add(key)
            block = cand.block_text().strip()
            if block:
                projection.append(block)
    if projection:
        full_text = _CANDIDATE_CONTEXT_HEADER + "\n\n" + "\n\n".join(projection)
    else:
        full_text = ""
    portions = _text_portions(full_text, limits.search_text_chars)
    search_text = portions[0] if portions else ""
    fetch_skipped = 0
    if eligible_urls and (global_deadline_hit or _deadline_now()):
        # Дедлайн — фактическая причина, по которой открытие не состоялось.
        fetch_skipped = len([u for u in eligible_urls if u not in seen_urls])

    all_settled = bool(runs) and all(_claim_settled(run) for run in runs)
    planned_base = sum(
        1 for run in runs
        for query in plan.queries_for(run.claim.claim_id)
        if query.purpose != QUERY_PURPOSE_REFINE)
    # FCT-301: закрытый словарь stop_reason; лимит и дедлайн различимы, а
    # provider_timeout/rate_limit не маскируются под «недоступность».
    if cancelled:
        stop_reason = STOP_CANCELLED
    elif resource_limit_hit:
        stop_reason = STOP_RESOURCE_LIMIT
    elif global_deadline_hit:
        stop_reason = STOP_GLOBAL_DEADLINE
    elif all_settled:
        stop_reason = STOP_SUFFICIENT_EVIDENCE
    elif counters["attempted"] == 0:
        stop_reason = STOP_PATHS_EXHAUSTED
    elif counters["used"] == 0 and counters["provider_failures"] > 0:
        # FCT-301 (review F1): технический отказ провайдера не маскируется
        # пустой/нерелевантной выдачей других попыток — иначе run-level
        # `stop_reason` лгал бы «no_progress» при реальном 429/таймауте.
        if counters["rate_limits"] and not counters["timeouts"]:
            stop_reason = STOP_RATE_LIMIT
        elif counters["timeouts"]:
            stop_reason = STOP_PROVIDER_TIMEOUT
        else:
            stop_reason = STOP_PROVIDERS_UNAVAILABLE
    elif counters["used"] == 0:
        stop_reason = STOP_NO_PROGRESS
    elif planned_base and counters["attempted"] < planned_base \
            and not (resource_limit_hit or global_deadline_hit):
        # Скрытый enforcement: запросы плана остались без попытки без
        # отслеженного бюджета/дедлайна/содержательной причины.
        stop_reason = STOP_UNEXPLAINED
    else:
        stop_reason = STOP_PATHS_EXHAUSTED
    budget_exhausted = bool(resource_limit_hit or global_deadline_hit)
    # FCT-203 (S3): приватная диагностика хода — по каждой части видны
    # запросы (claim_id/intent/purpose), фактический провайдер/исход и причина
    # остановки. Тексты запросов остаются в приватном журнале и в событие не
    # уходят; URL/текстов чата здесь нет.
    for run in runs:
        if not run.query_log:
            continue
        logger.info(
            "[factcheck_retrieval] claim=%s | queries=%d | intents=%s | "
            "providers=%s | stop=%s | plan_queries=%d",
            run.claim.claim_id, len(run.query_log),
            ",".join(sorted({str(q.get("intent") or "")
                             for q in run.query_log})),
            ",".join(f"{q.get('provider') or '-'}:"
                     f"{q.get('outcome') or q.get('cause') or '-'}"
                     for q in run.query_log[:8]),
            stop_reason,
            sum(1 for q in plan.queries
                if q.claim_id == run.claim.claim_id))
    # FC-07.1: attempted queries прогона (порядок попыток, без повторов).
    attempted: list[str] = []
    for run in runs:
        for text in run.attempted_texts:
            if text not in {a.lower() for a in attempted}:
                attempted.append(text)
    return RetrievalOutcome(
        evidence_map=evidence_map, search_text=search_text,
        queries_attempted=counters["attempted"], queries_used=counters["used"],
        refs_collected=len(evidence_map.refs) if evidence_map else 0,
        fetch_errors=counters["fetch_errors"],
        budget_exhausted=budget_exhausted,
        provider_failures=counters["provider_failures"],
        empty_results=counters["empty"],
        irrelevant_results=counters["irrelevant"],
        claims=tuple(coverage),
        off_topic_sources_dropped=counters["off_topic"],
        stale_sources_dropped=counters["stale"],
        refine_calls=counters["refine"],
        budget_seconds=budget,
        fetch_skipped_deadline=fetch_skipped,
        fetch_skipped_budget=fetch_skipped_budget,
        attempted_queries=tuple(attempted),
        stop_reason=stop_reason,
        budgets_enabled=bool(limits.budgets_enabled),
        budget_source=str(limits.budget_source),
        budget_known=bool(limits.budget_known),
        limit_sources=tuple(limits.sources),
        search_text_portions=portions,
        search_text_total_chars=len(full_text),
        search_text_truncated=len(portions) > 1,
        provider_timeouts=counters["timeouts"],
        rate_limits=counters["rate_limits"],
        cancelled=cancelled,
        source_unreadable=counters["unreadable"],
        source_extract_failed=counters["extract_failed"])


def _strong_binding_count(ref: EvidenceRef, runs: list[_ClaimRun]) -> int:
    """Сколько частей эта ссылка подтверждает сильно (порядок выдачи)."""
    count = 0
    for run in runs:
        if run.claim.claim_id not in (ref.claims or ()):
            continue
        if _strong_binding(ref, run.claim):
            count += 1
    return count


