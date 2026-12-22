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
import inspect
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
    # ── P0-R05-FC: структурированный семантический контракт ──────────────
    semantic_role: str = ""
    attribution: str = ""
    modality: str = "fact"
    period_text: str = ""
    numeric_assertions: tuple[dict, ...] = ()
    #: model-marked independence requirement (see SemanticClaim)
    requires_independent_sources: bool = False
    required_independent_sources: int | None = None
    independence_claim: bool = False
    independence_required_count: int | None = None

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
            "semantic_role": self.semantic_role,
            "attribution": self.attribution,
            "modality": self.modality,
            "period_text": self.period_text,
            "numeric_assertions": list(self.numeric_assertions or ()),
            "requires_independent_sources": bool(
                self.requires_independent_sources or self.independence_claim),
            "required_independent_sources": (
                self.required_independent_sources
                or self.independence_required_count),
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
    #: model-provided origin chain label (e.g. shared press release), if any
    origin_chain: str = ""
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
            "origin_chain": self.origin_chain,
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



    # P0-R05-FC: structured semantic analysis owned by the run
    semantic_scope: object = None
    search_blocked: bool = False
    search_block_reason: str = ""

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


def _claim_terms(text: str, *, limit: int = 8) -> list[str]:
    """Deterministic tokenization helper shared with search content_terms."""
    from services.factcheck_context import _STOPWORDS
    from services.search_aggregator import content_terms
    return content_terms(text, limit=limit, stopwords=_STOPWORDS)


_SEARCH_SERVICE_LABEL_RE = re.compile(
    r"(?:Текст с изображения|Визуальное описание изображения)\s*\d*"
    r"\s*\([^)]*\)\s*:\s*", re.IGNORECASE)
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
                         semantic_scope=None,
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
    if not planner_enabled() and semantic_scope is None:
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
                                 media_elements=media_elements,
                                 semantic_scope=semantic_scope)
    except Exception:
        logger.warning("[factcheck_planner] plan build failed", exc_info=True)
        return None


# ── R05-FC (FC-02): границы фрагментов, отношения, смысловые дубли ──────────

_OCR_LABEL_SPLIT_RE = re.compile(
    r"^\s*(Текст с изображения\s*\d*\s*\(OCR[^)]*\)|"
    r"Визуальное описание изображения\s*\d*\s*\([^)]*\))\s*:\s*(.*)$",
    re.IGNORECASE | re.DOTALL)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")


def _split_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"[ \t]+", " ", str(text or "")).strip()
    if not cleaned:
        return []
    return [s.strip() for s in _SENTENCE_SPLIT_RE.split(cleaned) if s.strip()]


def _extract_claim_fragments(claim: str, request_text: str = "") -> list[dict]:
    """Формальные границы публикации БЕЗ смысловой фильтрации.

    Сохраняются все абзацы/строки/предложения с диапазонами и происхождением.
    Разделение на подпись/цитату/мнение/факт/реакцию — обязанность
    структурированного LLM-анализа (`factcheck_semantics`), сервер лишь
    закрепляет ID и сохраняет основание исключения.
    """
    raw = str(claim or "").replace("\r\n", "\n").replace("\r", "\n")
    if not raw.strip():
        return []
    paragraphs = [p for p in re.split(r"\n\s*\n", raw) if p.strip()]
    fragments: list[dict] = []
    offset = 0
    first_block = True
    for para in paragraphs:
        para_start = raw.find(para, offset)
        if para_start < 0:
            para_start = offset
        lines = [line for line in para.splitlines() if line.strip()]
        for line_index, line in enumerate(lines):
            line_clean = line.strip()
            label_match = _OCR_LABEL_SPLIT_RE.match(line_clean)
            kind = ""
            if label_match:
                label = label_match.group(1)
                body = label_match.group(2).strip()
                kind = ("ocr_block" if label.lower().startswith("текст")
                        else "vision_block")
                line_clean = body
            elif line_clean.startswith(">"):
                kind = "quote"
                line_clean = line_clean.lstrip(">").strip()
            if not line_clean:
                continue
            if not kind:
                kind = ("heading" if first_block and
                        not line_clean.rstrip().endswith((".", "!", "?", "…"))
                        and len(line_clean) <= 160 else "paragraph")
            sentences = _split_sentences(line_clean) or [line_clean]
            for sentence in sentences:
                if not sentence.strip():
                    continue
                frag_kind = ("question"
                             if sentence.rstrip().endswith("?") else kind)
                start = raw.find(sentence, para_start)
                if start < 0:
                    start = para_start
                fragments.append({
                    "text": sentence.strip(),
                    "kind": frag_kind,
                    "source_fragment": sentence.strip(),
                    "source_fragments": (sentence.strip(),),
                    "context_text": sentence.strip(),
                    "relation_phrases": (),
                    "range_start": start,
                    "range_end": start + len(sentence.strip()),
                    "sentence_index": 0,
                    "sentence_count": len(sentences),
                    "line_index": line_index,
                })
            first_block = False
        offset = para_start + len(para)
    return fragments


def _claim_unit_fragments(items, claim: str, request_text: str = "") -> list[dict]:
    """Формальные единицы предмета с полным сохранением материала.

    Никакого смыслового отсева/слияния по словам и длине: все фрагменты
    материала и явного запроса остаются с происхождением. Семантическая
    декомпозиция приходит из `factcheck_semantics.analyze_scope` и
    используется planner/temporal/main с одними серверными ID.
    """
    claim_thesis = search_thesis_text(claim).strip()
    item_frags: list[dict] = []
    for item in items or ():
        text = search_thesis_text(
            str(getattr(item, "text", "") or "")).strip()
        if not text:
            continue
        if claim_thesis and text.lower() not in claim_thesis.lower():
            continue
        if getattr(item, "verifiable", True) is False:
            continue
        item_frags.extend(_extract_claim_fragments(text, request_text))
    parse_claim = str(claim or "")
    if request_text:
        request_clean = " ".join(str(request_text).split())
        if request_clean:
            pattern = re.compile(re.escape(request_clean), re.IGNORECASE)
            if pattern.search(parse_claim):
                parse_claim = pattern.sub(" ", parse_claim, count=1).strip()
    all_frags = _extract_claim_fragments(parse_claim, request_text)
    result: list[dict] = []
    seen_exact: set[str] = set()
    for frag in list(item_frags) + list(all_frags):
        key = " ".join(str(frag.get("text") or "").split())
        if not key or key in seen_exact:
            continue
        seen_exact.add(key)
        result.append(frag)
    if request_text:
        request_sentences = [
            s.strip() for s in re.split(
                r"(?<=[.!?;])\s+", " ".join(str(request_text).split()))
            if s.strip()]
        for sentence in request_sentences:
            key = " ".join(sentence.split())
            if key and key not in seen_exact:
                result.append({
                    "text": sentence, "kind": "question",
                    "source_fragment": sentence,
                    "source_fragments": (sentence,),
                    "context_text": sentence,
                    "relation_phrases": (),
                    "range_start": 0, "range_end": len(sentence)})
                seen_exact.add(key)
    return result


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


# ── §3.1/§3.2: разбор claim-единицы (сущности/метрики/интервал/тип) ──────────

#: S14 §5.2/§6.6: размер ПОРЦИИ декомпозиции (было жёсткое 16). Части сверх
#: порции не исчезают: материал обрабатывается последовательными порциями
#: (``build_claim_units``), поэтому 32 — не максимум на весь запрос.
_CLAIM_UNITS_PORTION = 32

def _matching_item(items, unit_text):
    """Exact normalized match claim-item → unit in formal no-scope fallback.

    No substring/containment heuristic: provenance must come from exact
    server/model item identity, not from one phrase being contained in another.
    """
    text = " ".join(str(unit_text or "").split()).casefold()
    if not text:
        return None
    for item in items or ():
        item_text = " ".join(
            str(getattr(item, "text", "") or "").split()).casefold()
        if item_text == text:
            return item
    return None



def claim_units_from_semantic_scope(scope, *,
                                    request_text: str = "",
                                    attribution_detected: bool = False,
                                    claim_source_type: str = "",
                                    claim_valid_from: int | None = None,
                                    claim_valid_to: int | None = None,
                                    original_posted_at: int | None = None,
                                    media_unverified: bool = False,
                                    media_segments: tuple[str, ...] = (),
                                    media_elements: tuple[dict, ...] = ()
                                    ) -> tuple[ClaimUnit, ...]:
    """Convert server-validated semantic claims into plan ClaimUnits.

    Semantic fields (role/type/negation/entities/metrics/units/period/
    timezone/author/subject/predicate/object/foreign_terms) come ONLY from
    the model analysis; server validates structure/IDs and never classifies
    meaning with regex/dictionaries.  Media provenance comes from server
    source-fragment ranges.
    """
    if scope is None:
        return ()
    claims = tuple(getattr(scope, "claims", ()) or ())
    units: list[ClaimUnit] = []
    for sc in claims:
        text = str(getattr(sc, "text", "") or "").strip()
        if not text:
            continue
        role = str(getattr(sc, "role", "") or "fact")
        src_texts = tuple(getattr(sc, "source_texts", ()) or ())
        frag_ids = tuple(getattr(sc, "fragment_ids", ()) or ())
        media_derived = bool(getattr(sc, "media_unverified", False))
        period_text = str(getattr(sc, "period", "") or "")
        raw_type = str(getattr(sc, "claim_type", "") or "fact")
        if raw_type not in CLAIM_TYPES:
            raw_type = ("quote" if role == "quote"
                        else "forecast" if role == "forecast"
                        else CLAIM_TYPE_FACT)
        raw_neg = getattr(sc, "negation", None)
        negation = raw_neg if isinstance(raw_neg, bool) else None
        metrics = tuple(str(x) for x in
                        (getattr(sc, "metrics", ()) or ()) if str(x))
        units_list = tuple(str(x) for x in
                           (getattr(sc, "units", ()) or ()) if str(x))
        entities = tuple(str(x) for x in
                         (getattr(sc, "entities", ()) or ()) if str(x))
        foreign_terms = tuple(str(x) for x in
                              (getattr(sc, "foreign_terms", ()) or ())
                              if str(x))
        sc_from = getattr(sc, "period_from", None)
        sc_to = getattr(sc, "period_to", None)
        valid_from = sc_from if sc_from is not None else claim_valid_from
        valid_to = sc_to if sc_to is not None else claim_valid_to
        sc_prov = dict(getattr(sc, "provenance", ()) or ())
        provenance = (("semantic_role", role),
                      ("fragments", ",".join(frag_ids)),
                      ("coverage", str(sc_prov.get("coverage", "model"))))
        if str(sc_prov.get("source", "") or ""):
            provenance = provenance + (("source",
                                        str(sc_prov.get("source"))),)
        if attribution_detected:
            provenance = provenance + (("assertion_signal", "yes"),)
        units.append(ClaimUnit(
            claim_id=str(getattr(sc, "claim_id", "") or f"c{len(units)+1}"),
            text=text,
            entities=entities,
            metrics=metrics,
            units=units_list,
            timeframe=period_text,
            timezone=str(getattr(sc, "timezone", "") or ""),
            claim_type=raw_type,
            foreign_terms=foreign_terms,
            event_at=getattr(sc, "event_at", None),
            subject=str(getattr(sc, "subject", "") or ""),
            predicate=str(getattr(sc, "predicate", "") or ""),
            object=str(getattr(sc, "object", "") or ""),
            negation=negation,
            author=str(getattr(sc, "author", "") or ""),
            provenance=provenance,
            assertion_kind=_assertion_kind_for(
                text, attribution_detected=attribution_detected,
                claim_source_type=claim_source_type, hint=""),
            valid_from=valid_from,
            valid_to=valid_to,
            original_posted_at=original_posted_at,
            unverified_media=bool(media_unverified and media_derived),
            fragment_kind=("caption"
                           if str(claim_source_type or "") == "caption"
                           and media_derived else "semantic"),
            source_fragments=src_texts or (text,),
            range_start=0, range_end=len(text),
            read_state=("unread" if (media_unverified and media_derived)
                        else "read"),
            image_required=bool(media_derived),
            context_text=str(getattr(sc, "context", "") or ""),
            semantic_role=role,
            attribution=str(getattr(sc, "attribution", "") or ""),
            modality=str(getattr(sc, "modality", "fact") or "fact"),
            period_text=period_text,
            numeric_assertions=tuple(
                dict(x) for x in (getattr(sc, "numeric_assertions", ()) or ())
                if isinstance(x, dict)),
            requires_independent_sources=bool(
                getattr(sc, "requires_independent_sources", False)
                or getattr(sc, "independence_claim", False)),
            required_independent_sources=(
                getattr(sc, "required_independent_sources", None)
                or getattr(sc, "independence_required_count", None)),
            independence_claim=bool(
                getattr(sc, "requires_independent_sources", False)
                or getattr(sc, "independence_claim", False)),
            independence_required_count=(
                getattr(sc, "required_independent_sources", None)
                or getattr(sc, "independence_required_count", None)),
        ))
    return tuple(units)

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
                      media_elements: tuple[dict, ...] = (),
                      semantic_scope=None,
                      semantic_claims=None,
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
    if semantic_claims is not None or semantic_scope is not None:
        if semantic_scope is None:
            class _ScopeShim:
                claims = tuple(semantic_claims or ())
                public_search_blocked = False
                block_reason = ""
                queries = ()
            semantic_scope = _ScopeShim()
        semantic_units = claim_units_from_semantic_scope(
            semantic_scope, request_text=request_text,
            attribution_detected=attribution_detected,
            claim_source_type=claim_source_type,
            claim_valid_from=claim_valid_from,
            claim_valid_to=claim_valid_to,
            original_posted_at=original_posted_at,
            media_unverified=media_unverified,
            media_segments=media_segments,
            media_elements=media_elements)
        if semantic_units:
            return semantic_units
    # Formal-only fallback: no model semantic scope -> preserve fragment
    # text/IDs/provenance but do NOT classify meaning with regex/dictionaries.
    units: list[ClaimUnit] = []
    raw_frags = _claim_unit_fragments(items, claim, request_text=request_text)
    for start_idx in range(0, len(raw_frags), _CLAIM_UNITS_PORTION):
        for frag_offset, frag in enumerate(
                raw_frags[start_idx:start_idx + _CLAIM_UNITS_PORTION]):
            unit = str(frag.get("text") or "").strip()
            if not unit:
                continue
            item = _matching_item(items, unit)
            item_source = str(getattr(item, "source", "") or "")
            assertion_kind = _assertion_kind_for(
                unit, attribution_detected=attribution_detected,
                claim_source_type=claim_source_type,
                hint=assertion_kind_hint)
            units.append(ClaimUnit(
                claim_id=f"c{len(units) + 1}",
                text=unit,
                source_link=source_link,
                claim_type=CLAIM_TYPE_FACT,
                assertion_kind=assertion_kind,
                provenance=(
                    ("source", item_source),
                    ("assertion_kind", assertion_kind),
                ),
                valid_from=claim_valid_from,
                valid_to=claim_valid_to,
                original_posted_at=original_posted_at,
                unverified_media=False,
                fragment_kind=str(frag.get("kind") or ""),
                source_fragments=tuple(
                    str(s) for s in (frag.get("source_fragments")
                                     or (unit,)) if str(s or "").strip()),
                range_start=int(frag.get("range_start") or 0),
                range_end=int(frag.get("range_end") or 0),
                read_state="read",
                context_text=str(frag.get("context_text") or ""),
            ))
    return tuple(units)

def _anchor_rows_from_units(units) -> tuple[dict, ...]:
    rows: list[dict] = []
    for unit in units or ():
        rows.append({
            "claim_id": str(getattr(unit, "claim_id", "") or ""),
            "anchor_tg_message_id": getattr(unit, "anchor_tg_message_id", None),
            "anchor_chat_id": getattr(unit, "anchor_chat_id", None),
            "author": str(getattr(unit, "author", "") or ""),
            "source": dict(getattr(unit, "provenance", ()) or ()).get("source", ""),
            "origin": dict(getattr(unit, "provenance", ()) or ()).get("origin", ""),
        })
    return tuple(rows)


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


# ── R05-FC (FC-03): адресные поисковые запросы по обстоятельствам ──────────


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
                      media_elements: tuple[dict, ...] = (),
                      semantic_scope=None,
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
    # ── P0-R05-FC: structured semantic scope is the sole decomposition/query
    # source for the active product path.  Every admitted factcheck requires
    # real web search, regardless of prior scope shortcuts.
    if semantic_scope is not None:
        units = claim_units_from_semantic_scope(
            semantic_scope, request_text=subject_request_text,
            attribution_detected=attribution_detected,
            claim_source_type=claim_source_type,
            claim_valid_from=claim_valid_from,
            claim_valid_to=claim_valid_to,
            original_posted_at=original_posted_at,
            media_unverified=media_unverified,
            media_segments=media_segments,
            media_elements=media_elements)
        if not units:
            units = (ClaimUnit(
                claim_id="c1",
                text=search_thesis_text(claim) or "утверждение",
                valid_from=claim_valid_from,
                valid_to=claim_valid_to,
                original_posted_at=original_posted_at),)
        # Per-claim material/request provenance and anchors: only the
        # server/model-owned provenance marker ``source=user_request`` (from
        # semantic scope request_claims) or an explicit request-origin
        # subject determines the request anchor.  No lexical text/substring
        # comparison decides attribution.
        def _is_request_unit(unit) -> bool:
            prov = dict(getattr(unit, "provenance", ()) or ())
            if str(prov.get("source", "") or "") == "user_request":
                return True
            return subject_origin == "request"

        def _anchor_row(u):
            request_side = _is_request_unit(u)
            has_anchor = subject_anchor_tg_message_id not in (None, "", 0)
            if request_side:
                anchor_tg = subject_anchor_tg_message_id if has_anchor else None
                anchor_chat = (subject_anchor_chat_id if has_anchor else None)
                author = str(subject_author or (u.author or ""))
                source = "user_request"
            elif subject_origin == "request":
                anchor_tg = subject_anchor_tg_message_id if has_anchor else None
                anchor_chat = (subject_anchor_chat_id if has_anchor else None)
                author = str(subject_author or (u.author or ""))
                source = "user_request"
            elif subject_origin == "material":
                anchor_tg = subject_anchor_tg_message_id if has_anchor else None
                anchor_chat = (subject_anchor_chat_id if has_anchor else None)
                author = str(subject_author or (u.author or ""))
                source = "user_request" if subject_origin == "request" else ""
            else:
                anchor_tg = None
                anchor_chat = None
                author = str(getattr(u, "author", "") or "")
                source = ""
            return {
                "claim_id": u.claim_id,
                "anchor_tg_message_id": (
                    int(anchor_tg)
                    if anchor_tg not in (None, "", 0) else None),
                "anchor_chat_id": (
                    int(anchor_chat)
                    if anchor_chat not in (None, "", 0) else None),
                "author": author,
                "source": source,
                "origin": subject_origin or "",
            }
        anchor_rows = tuple(_anchor_row(u) for u in units)
        units = _units_with_anchor_fields(units, anchor_rows)
        blocked = bool(getattr(semantic_scope, "public_search_blocked", False))
        block_reason = str(getattr(semantic_scope, "block_reason", "") or "")
        semantic_queries = tuple(getattr(semantic_scope, "queries", ()) or ())
        queries: list[SearchQuery] = []
        seen_q: set[str] = set()
        for q in semantic_queries:
            qtext = str(getattr(q, "text", "") or "").strip()
            if not qtext:
                continue
            official_domain = str(
                getattr(q, "official_domain", "") or "").strip().lower()
            if official_domain and re.fullmatch(
                    r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
                    r"(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+",
                    official_domain) and \
                    f"site:{official_domain}" not in qtext.casefold():
                qtext = f"{qtext} site:{official_domain}"
            key = qtext.casefold()
            if key in seen_q:
                continue
            seen_q.add(key)
            public_safe = getattr(q, "public_safe", None) is True
            if not public_safe:
                # unsafe/private query part removed; keep safe queries
                continue
            purpose = str(getattr(q, "purpose", "base") or "base")
            search_purpose = (QUERY_PURPOSE_REFINE
                              if purpose in ("alternative", "refutation")
                              else QUERY_PURPOSE_BASE)
            claim_ids = tuple(str(x) for x in
                              (getattr(q, "claim_ids", ()) or ()) if str(x))
            target_ids = [cid for cid in claim_ids
                          if any(u.claim_id == cid for u in units)]
            if not target_ids:
                target_ids = [u.claim_id for u in units]
            for cid in target_ids:
                sq = SearchQuery(text=qtext, intent=(
                    INTENT_TEMPORAL if purpose == "alternative"
                    else INTENT_ENTITY_CHECK), claim_id=cid,
                    purpose=search_purpose)
                pair_key = (qtext.casefold(), cid)
                if pair_key in seen_q:
                    continue
                seen_q.add(pair_key)
                queries.append(sq)
        # deduplicate query text per claim while preserving all purposes
        deduped: list[SearchQuery] = []
        seen_pairs: set[tuple[str, str]] = set()
        for q in queries:
            k = (q.text.casefold(), q.claim_id)
            if k in seen_pairs:
                continue
            seen_pairs.add(k)
            deduped.append(q)
        if not deduped and not blocked:
            blocked = True
            block_reason = block_reason or "semantic_queries_missing"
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
            queries=tuple(deduped), needs_web=True,
            needs_chat_history=needs_chat,
            needs_primary_fetch=True,
            claim_text=claim, claims=tuple(units), source_link=source_link,
            claim_anchors=_anchor_rows_from_units(units),
            subject_origin=subject_origin,
            subject_fingerprint=subject_fingerprint,
            chat_id=chat_id,
            semantic_scope=semantic_scope,
            search_blocked=blocked, search_block_reason=block_reason)

    # No model semantic scope: no semantic query formulation / heuristic
    # classification.  Return an honest blocked plan (formal fragments kept)
    # so callers cannot fake a search or invent semantic queries in code.
    units = build_claim_units(
        items, claim, request_text=subject_request_text,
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
        units = (ClaimUnit(
            claim_id="c1",
            text=search_thesis_text(claim) or "утверждение",
            valid_from=claim_valid_from,
            valid_to=claim_valid_to,
            original_posted_at=original_posted_at),)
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
        queries=(), needs_web=True,
        needs_chat_history=needs_chat,
        needs_primary_fetch=True,
        claim_text=claim, claims=tuple(units), source_link=source_link,
        claim_anchors=_anchor_rows_from_units(units),
        subject_origin=subject_origin,
        subject_fingerprint=subject_fingerprint,
        chat_id=chat_id,
        semantic_scope=None,
        search_blocked=True,
        search_block_reason="semantic_scope_required")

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


def extract_full_document_text(html_text: str) -> str:
    """Extract main readable text of an opened page (no claim preselection).

    Uses the existing trafilatura dependency when available; falls back to
    script/style stripping and paragraph joining. Returns the complete main
    text so the semantic model can match every claim against it.
    """
    raw = str(html_text or "")
    # Formal HTML5 landmark boilerplate: navigation/footer are not article
    # content (structural markup only, no text heuristics).
    raw = re.sub(r"(?is)<(nav|footer)\b[^>]*>.*?</\1\s*>", " ", raw)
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
    if extracted.strip():
        paras = [re.sub(r"\s+", " ", p).strip()
                 for p in re.split(r"\n+", extracted)]
        paras = [p for p in paras if p]
        return "\n\n".join(paras).strip()
    cleaned = re.sub(
        r"(?is)<(script|style|noscript|svg|template)\b[^>]*>.*?</\1\s*>",
        " ", raw)
    cleaned = re.sub(r"(?s)<!--.*?-->", " ", cleaned)
    cleaned = re.sub(r"(?is)<(?:/p|/div|/li|/tr|/h[1-6]|br\s*/?)\s*>",
                     "\n\n", cleaned)
    clean = html_lib.unescape(_TAG_RE.sub(" ", cleaned))
    paras = [re.sub(r"\s+", " ", p).strip()
             for p in re.split(r"\n\s*\n+", clean)]
    return "\n\n".join(p for p in paras if p).strip()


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

def _looks_like_unusable_page(text: str) -> bool:
    """Shared formal page-availability guard (challenge/HTTP error/empty shell)."""
    from services.safe_fetch import looks_like_unusable_page
    return looks_like_unusable_page(text)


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
    injected_fetch = fetch_text is not None
    passage = ""
    matched = True
    html_text = ""
    failure = ""
    failure_code = ""
    http_status = None
    try:
        if fetch_text is None:
            from services.safe_fetch import SafeFetcher
            fetch_text = SafeFetcher().fetch_text
        html_text = await fetch_text(str(url), max_bytes=max_bytes,
                                     timeout=timeout)
        raw_status = getattr(html_text, "status_code", None)
        if isinstance(raw_status, int) and not isinstance(raw_status, bool):
            http_status = raw_status
    except Exception as exc:
        logger.info("[factcheck_planner] primary fetch failed | url=%s",
                    url, exc_info=True)
        failure = "unreadable"
        failure_code = str(getattr(exc, "code", "") or "")
    if not failure and http_status is not None and http_status >= 400:
        # SafeFetcher returned an HTTP error response body (403/404/5xx):
        # never treat that shell as opened evidence or a primary citation.
        failure = "extract"
        failure_code = f"http_{http_status}"
        passage = ""
    if not failure:
        full_text = extract_full_document_text(html_text)
        passage, matched = full_text, True
        if not passage or len(passage) < 1:
            failure = "extract"
        elif _looks_like_unusable_page(passage):
            failure = "extract"
            failure_code = "page_unavailable_or_challenge"
            passage = ""
    cloud_used = ""
    cloud_published_at = ""
    cloud_published_source = ""
    if failure and not injected_fetch:
        # Existing alternative extraction providers (Tavily/Exa) for
        # JS/challenge/blocked pages; never a second fetch contour or a snippet
        # promoted to proof.  Only real extracted text becomes opened evidence.
        try:
            from services.web_content_extractor import (
                POLICY_BLOCK_CODES, WebContentExtractor,
                validate_cloud_target_url,
            )
            if failure_code in POLICY_BLOCK_CODES or \
                    failure_code.startswith("http_"):
                # SafeFetcher rejected the destination or returned an HTTP
                # error status (403/404/5xx): never forward that URL to a
                # third-party cloud provider or promote the error shell.
                logger.info("[factcheck_planner] cloud extraction skipped | "
                            "failure_code=%s | url=%s",
                            failure_code, url)
            else:
                # Re-validate URL policy before constructing/calling any cloud
                # extractor so an injected or alternative extractor cannot see
                # a forbidden destination either.
                cloud_target = validate_cloud_target_url(str(url))
                extractor = WebContentExtractor()
                try:
                    cloud_doc = await extractor.extract_cloud(cloud_target)
                finally:
                    await extractor.close()
                cloud_text = str(cloud_doc.text or "").strip()
                if cloud_text and not _looks_like_unusable_page(cloud_text):
                    passage = cloud_text
                    matched = True
                    failure = ""
                    failure_code = ""
                    cloud_used = str(getattr(cloud_doc, "provider", "") or "")
                    cloud_published_at = getattr(
                        cloud_doc, "published_at", "")
                    cloud_published_source = str(
                        getattr(cloud_doc, "published_at_source", "") or "")
                    if meta is not None:
                        meta["full_text_available"] = bool(
                            int(getattr(cloud_doc, "total_chars", 0) or 0)
                            > len(cloud_text))
        except Exception:
            logger.info("[factcheck_planner] cloud extraction fallback failed "
                        "| url=%s", url, exc_info=True)
    if failure:
        if meta is not None:
            meta["failure"] = failure
            meta["failure_code"] = failure_code
            if http_status is not None:
                meta["http_status"] = int(http_status)
        return None
    if cloud_used:
        published_at = None
        if isinstance(cloud_published_at, (int, float)) and not isinstance(
                cloud_published_at, bool):
            published_at = int(cloud_published_at)
        elif cloud_published_at:
            try:
                published_at = tf._parse_date_value(cloud_published_at)
            except Exception:
                published_at = None
        if published_at is None:
            published_at, _source = tf.parse_publication_date("", url)
        source_tag = (cloud_published_source
                      if published_at else "")
        if published_at and not source_tag:
            source_tag = "provider"
    else:
        published_at, _source = tf.parse_publication_date(
            html_text if html_text else "", url)
        source_tag = "page" if published_at else ""
    if meta is not None:
        if html_text:
            meta["_document_html"] = str(html_text or "")
        meta["_document_text"] = passage
        meta["passage_matched"] = bool(matched)
        if cloud_used:
            meta["fetch_provider"] = cloud_used
        else:
            full_length = len(re.sub(r"\s{2,}", " ", _TAG_RE.sub(" ", str(
                html_text or ""))).strip())
            meta["full_text_available"] = full_length > len(passage)
        meta["published_at_source"] = source_tag
        meta["date_status"] = "known" if published_at else "unknown"
        if http_status is not None:
            meta["http_status"] = int(http_status)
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


STOP_SUFFICIENT_EVIDENCE = "sufficient_evidence"
STOP_NO_PROGRESS = "no_progress"
STOP_PROVIDERS_UNAVAILABLE = "providers_unavailable"
STOP_RESOURCE_LIMIT = "resource_limit"
STOP_GLOBAL_DEADLINE = "global_deadline"
STOP_PROVIDER_TIMEOUT = "provider_timeout"
STOP_RATE_LIMIT = "rate_limit"
STOP_BUDGET_EXHAUSTED = STOP_RESOURCE_LIMIT
STOP_TECHNICAL_LIMIT = STOP_PROVIDER_TIMEOUT
STOP_PATHS_EXHAUSTED = "paths_exhausted"
STOP_CANCELLED = "cancelled"
STOP_UNEXPLAINED = "unexplained_stop"
STOP_NOT_STARTED = "not_started"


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

    # P0-R05-FC: provider-level trace + semantic documents/assessments
    provider_calls: tuple = ()
    search_status: str = ""
    search_blocked: bool = False
    search_block_reason: str = ""
    documents: tuple = ()
    assessments: tuple = ()
    assessment_docs: object = None
    semantic_scope: object = None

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
    """Formal pseudo-claim for plans without explicit claim units."""
    text = str(claim_text or "").strip() or "утверждение"
    return ClaimUnit(claim_id="c1", text=text, claim_type=CLAIM_TYPE_FACT)

def _normalized_title(support: str, *, limit: int = 200) -> str:
    """FC-03.2: нормализованный title кандидата — первое предложение
    выдержки (support = «title. snippet» у строк поиска). Детерминированно."""
    text = re.sub(r"\s{2,}", " ", str(support or "")).strip()
    if not text:
        return ""
    first = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
    return first[:limit].strip()


# ── FCT-S3 §2.2/§7: детерминированные провенанс-признаки evidence ─────────

_HOST_RE = re.compile(r"^[a-z0-9.-]+", re.IGNORECASE)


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


def _evidence_version(url: str | None, published_at: int | None,
                      support: str) -> str:
    """FCT-404: стабильная версия выдержки (не зависит от времени прогона)."""
    normalized = " ".join(str(support or "").lower().split())
    payload = f"{url or ''}|{int(published_at or 0)}|{normalized}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]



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


_URL_DATE_TOKEN_RE = re.compile(
    r"(?<!\d)(?:(?P<day>\d{1,2})\.(?P<mon>\d{1,2})\.(?P<year>\d{4})"
    r"|(?P<iy>\d{4})-(?P<im>\d{2})-(?P<id>\d{2})"
    r"|(?P<sy>\d{4})/(?P<sm>\d{1,2})/(?P<sd>\d{1,2}))(?!\d)")


def _variant_target_dates(claims, plan, material_text: str,
                          request_text: str) -> set[str]:
    """Formal dates present in the checked material/request (ISO strings)."""
    try:
        from services import factcheck_semantics as _sem
    except Exception:
        return set()
    texts = [str(getattr(plan, "claim_text", "") or ""),
             str(material_text or ""), str(request_text or "")]
    for c in claims or ():
        texts.append(str(getattr(c, "text", "") or ""))
    out: set[str] = set()
    for text in texts:
        if not text:
            continue
        try:
            out.update(_sem._formal_dates_in_text(text))
        except Exception:
            continue
    return out


def _official_hosts_for_plan(plan) -> set[str]:
    """Model-provided official hosts from explicit site:<host> queries or
    ScopeQuery.official_domain. No built-in domains."""
    hosts: set[str] = set()
    for q in (getattr(plan, "queries", ()) or ()):
        txt = str(getattr(q, "text", "") or "")
        for m in re.finditer(r"(?i)\bsite:([a-z0-9.-]+)", txt):
            h = m.group(1).strip().strip(".,;:!?)]}").lower().rstrip(".")
            if h:
                hosts.add(h.removeprefix("www."))
    scope = getattr(plan, "semantic_scope", None)
    for q in (getattr(scope, "queries", ()) or ()) if scope is not None else ():
        h = str(getattr(q, "official_domain", "") or "").strip().lower()
        if h:
            hosts.add(h.removeprefix("www.").rstrip("."))
    return hosts


def _date_variant_url(url: str, target_iso: str) -> str:
    """Replace formal date tokens in an already-discovered URL with target
    date, preserving the token's format. Formal string operation only; no
    host/path heuristics and no new domain generation."""
    parts = target_iso.split("-")
    if len(parts) != 3:
        return ""
    try:
        import datetime as _dt
        y, m, d = (int(x) for x in parts)
        _dt.date(y, m, d)
    except Exception:
        return ""
    changed = {"v": False}

    def _repl(match):
        if match.group("day"):
            od, om, oy = match.group("day"), match.group("mon"), match.group("year")
            dd = f"{d:02d}" if len(od) == 2 else str(d)
            mm = f"{m:02d}" if len(om) == 2 else str(m)
            changed["v"] = True
            return f"{dd}.{mm}.{y:04d}"
        if match.group("iy"):
            changed["v"] = True
            return f"{y:04d}-{m:02d}-{d:02d}"
        if match.group("sy"):
            sd, sm, sy = match.group("sd"), match.group("sm"), match.group("sy")
            dd = f"{d:02d}" if len(sd) == 2 else str(d)
            mm = f"{m:02d}" if len(sm) == 2 else str(m)
            changed["v"] = True
            return f"{y:04d}/{mm}/{dd}"
        return match.group(0)

    new_url = _URL_DATE_TOKEN_RE.sub(_repl, str(url or ""))
    return new_url if changed["v"] and new_url != url else ""


def _expand_date_variant_candidates(candidates: dict, candidate_order: list,
                                    *, claims, plan, material_text: str,
                                    request_text: str) -> list[str]:
    """Add target-date variants of already discovered URL templates.

    If a search hit points to an official/primary table URL carrying another
    formal date (adjacent day/month/year), the same URL with the claim's date
    is tried immediately after it (generic date-addressable coverage, no
    domain/path hardcoding). Variants are only made for dates actually present
    in the checked material/request; SafeFetcher policy still validates them.
    """
    target_dates = _variant_target_dates(
        claims, plan, material_text, request_text)
    if not target_dates or not candidate_order:
        return list(candidate_order)
    official_hosts = _official_hosts_for_plan(plan)
    if not official_hosts:
        # Date-sibling URL generation is restricted to model-derived official
        # hosts; arbitrary discovered secondary hosts are never expanded.
        return list(candidate_order)
    from urllib.parse import urlsplit
    expanded: list[str] = []
    seen: set[str] = set()
    for url in candidate_order:
        if url in seen:
            continue
        seen.add(url)
        expanded.append(url)
        cand = candidates.get(url)
        if cand is None:
            continue
        host = ""
        try:
            host = str(urlsplit(str(url)).hostname or "").lower()
        except Exception:
            host = ""
        if host.removeprefix("www.") not in official_hosts:
            continue
        for target in sorted(target_dates):
            variant = _date_variant_url(str(url), target)
            if not variant or variant in seen:
                continue
            if variant not in candidates:
                candidates[variant] = dataclasses.replace(
                    cand, url=variant,
                    provider=(f"{cand.provider}+date_variant"
                              if str(getattr(cand, "provider", "") or "")
                              else "date_variant"))
            seen.add(variant)
            expanded.append(variant)
    expanded.extend(u for u in candidate_order if u not in seen)
    return expanded


async def run_semantic_retrieval(plan: RetrievalPlan, *, aggregator,
                                  fetch_text=None,
                                  max_rows_per_query: int | None = None,
                                  budget_seconds: float | None = None,
                                  refine_calls: int | None = None,
                                  limits: "FactcheckLimits | None" = None,
                                  is_cancelled=None,
                                  semantic_assessor=None,
                                  temporal_context=None,
                                  material_text: str = "",
                                  request_text: str = "",
                                  context: str = "",
                                  correlation_id: str | None = None,
                                  ) -> RetrievalOutcome:
    """Retrieval for the P0 structured-semantic active path.

    * one real provider call per unique semantic query (provider trace kept);
    * no lexical relevance/passage preselection: every candidate document is
      opened (full main text) and every claim is assessed against every
      opened passage by the semantic model;
    * snippet-only pages are context, not proof;
    * all claim<->document links are preserved in both directions.
    """
    from services import factcheck_semantics as sem
    from services.search_aggregator import (AllSearchEnginesFailedException,
                                           classify_source_kind)

    loop = asyncio.get_running_loop()
    claims = tuple(plan.claims) if plan is not None and plan.claims else ()
    if limits is None:
        limits = await resolve_factcheck_limits(
            getattr(plan, "chat_id", None) if plan is not None else None)
    budget = (float(budget_seconds) if budget_seconds is not None
              else _budget_seconds(len(claims) or 1, limits))
    deadline = loop.time() + budget if budget is not None else None
    page_limit = (max(1, int(max_rows_per_query))
                  if max_rows_per_query is not None
                  else max(1, int(limits.page_size)))
    total_limit = (limits.total_queries
                   if bool(limits.budgets_enabled) and limits.total_queries
                   is not None else None)
    if refine_calls is not None:
        refine_limit = max(0, int(refine_calls))
    elif bool(limits.budgets_enabled) and limits.refine_calls is not None:
        refine_limit = max(0, int(limits.refine_calls))
    else:
        refine_limit = None
    resource_limit_hit = False
    refine_attempted = 0

    def _deadline_now() -> bool:
        return deadline is not None and loop.time() >= deadline

    def _cancel_requested() -> bool:
        if is_cancelled is None:
            return False
        try:
            return bool(is_cancelled())
        except Exception:
            return False

    blocked = bool(getattr(plan, "search_blocked", False))
    block_reason = str(getattr(plan, "search_block_reason", "") or "")
    base_outcome_kwargs = dict(
        evidence_map=None, search_text="", queries_attempted=0,
        queries_used=0, refs_collected=0, fetch_errors=0,
        budget_exhausted=False, provider_failures=0,
        claims=(), budget_seconds=budget, stop_reason=STOP_NOT_STARTED,
        budgets_enabled=bool(limits.budgets_enabled),
        budget_source=str(limits.budget_source),
        budget_known=bool(limits.budget_known),
        limit_sources=tuple(limits.sources),
        search_blocked=blocked, search_block_reason=block_reason,
        semantic_scope=getattr(plan, "semantic_scope", None))

    def _empty_outcome(status: str, stop: str, *, gap: str = ""):
        cov = []
        for claim in claims:
            cov.append(ClaimCoverage(
                claim=claim,
                search_status=CLAIM_SEARCH_NOT_ATTEMPTED,
                status_detail=CLAIM_STATUS_SEARCH_NOT_STARTED,
                outcome=CLAIM_OUTCOME_INSUFFICIENT,
                reason_code="insufficient_evidence",
                gap_note=gap or block_reason or status))
        return RetrievalOutcome(
            **{**base_outcome_kwargs, "claims": tuple(cov),
               "search_status": status, "stop_reason": stop,
               "documents": (), "assessments": (),
               "assessment_docs": {}, "provider_calls": ()})

    if blocked:
        return _empty_outcome("blocked_private_query", STOP_NOT_STARTED,
                              gap=block_reason or "public_search_blocked")
    if plan is None or not plan.queries or aggregator is None or not claims:
        return _empty_outcome("not_started", STOP_NOT_STARTED)

    # Unique queries -> assigned claim IDs (actual provider call per text).
    unique_queries: dict[str, dict] = {}
    for q in plan.queries:
        key = str(q.text).strip()
        if not key:
            continue
        entry = unique_queries.setdefault(key, {
            "query": q, "claim_ids": []})
        cid = str(getattr(q, "claim_id", "") or "")
        if cid and cid not in entry["claim_ids"]:
            entry["claim_ids"].append(cid)

    provider_calls: list[dict] = []
    per_claim_log: dict[str, list[dict]] = {c.claim_id: [] for c in claims}
    per_claim_attempts: dict[str, int] = {c.claim_id: 0 for c in claims}
    per_claim_provider_failed: dict[str, bool] = {c.claim_id: False for c in claims}
    per_claim_queries: dict[str, list[str]] = {c.claim_id: [] for c in claims}
    per_claim_deadline: dict[str, bool] = {c.claim_id: False for c in claims}
    per_claim_rate_limit: dict[str, bool] = {c.claim_id: False for c in claims}
    per_claim_timeout: dict[str, bool] = {c.claim_id: False for c in claims}
    per_claim_budget: dict[str, bool] = {c.claim_id: False for c in claims}
    per_claim_cancelled: dict[str, bool] = {c.claim_id: False for c in claims}
    candidates: dict[str, Candidate] = {}
    candidate_order: list[str] = []
    counters = {"queries_attempted": 0, "queries_used": 0,
                "provider_failures": 0, "empty": 0, "timeouts": 0,
                "rate_limits": 0, "fetch_errors": 0, "unreadable": 0,
                "extract_failed": 0}
    global_deadline_hit = False
    cancelled = False
    actual_provider_attempts = 0
    untraced_queries = 0

    def _accepts_params(fn, names):
        try:
            params = inspect.signature(fn).parameters
        except (TypeError, ValueError):
            return {n: False for n in names}
        var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD
                     for p in params.values())
        return {n: (var_kw or n in params) for n in names}

    async def _invoke_search(q: SearchQuery, timeout_left):
        trace: dict = {}
        search_fn = getattr(aggregator, "search", None)
        try:
            if search_fn is not None:
                acc = _accepts_params(
                    search_fn, ("max_symbols", "timeout_budget", "trace"))
                kwargs = {}
                if timeout_left is not None and acc["timeout_budget"]:
                    kwargs["timeout_budget"] = timeout_left
                if acc["trace"]:
                    kwargs["trace"] = trace
                if acc["max_symbols"]:
                    chunk = await search_fn(q.text, q.max_symbols, **kwargs)
                else:
                    chunk = await search_fn(q.text, **kwargs)
            else:
                fn = aggregator.search_relevant
                acc = _accepts_params(
                    fn, ("max_symbols", "relevance_terms", "timeout_budget",
                         "trace"))
                kwargs = {}
                if timeout_left is not None and acc["timeout_budget"]:
                    kwargs["timeout_budget"] = timeout_left
                if acc["relevance_terms"]:
                    kwargs["relevance_terms"] = None
                if acc["trace"]:
                    kwargs["trace"] = trace
                if acc["max_symbols"]:
                    chunk = await fn(q.text, q.max_symbols, **kwargs)
                else:
                    chunk = await fn(q.text, **kwargs)
            return chunk, trace, None
        except Exception as exc:
            return None, trace, exc

    for qtext, entry in unique_queries.items():
        claim_ids = entry["claim_ids"] or [c.claim_id for c in claims]
        if _cancel_requested():
            cancelled = True
            for cid in claim_ids:
                per_claim_cancelled[cid] = True
            break
        if _deadline_now():
            global_deadline_hit = True
            for cid in claim_ids:
                per_claim_deadline[cid] = True
            break
        q: SearchQuery = entry["query"]
        if refine_limit is not None and q.purpose == QUERY_PURPOSE_REFINE \
                and refine_attempted >= refine_limit:
            resource_limit_hit = True
            for cid in claim_ids:
                per_claim_budget[cid] = True
            continue
        if total_limit is not None and counters["queries_attempted"] >= int(total_limit):
            resource_limit_hit = True
            for cid in claim_ids:
                per_claim_budget[cid] = True
            continue
        remaining = (deadline - loop.time()) if deadline is not None else None
        started = loop.time()
        counters["queries_attempted"] += 1
        if q.purpose == QUERY_PURPOSE_REFINE:
            refine_attempted += 1
        chunk, trace, exc = await _invoke_search(q, remaining)
        latency = int((loop.time() - started) * 1000)
        attempts = list(trace.get("attempts") or ())
        budget_skips = list(trace.get("budget_skips") or ())
        if not attempts and not budget_skips:
            untraced_queries += 1
        for att in attempts:
            row = dict(att)
            row["query"] = qtext
            row["claim_ids"] = list(claim_ids)
            row["purpose"] = "provider_call"
            provider_calls.append(row)
            if att.get("provider") and att.get("outcome") not in (None, "skipped"):
                actual_provider_attempts += 1
        entry_log = {
            "text": qtext[:160], "intent": q.intent,
            "purpose": q.purpose, "provider": str(trace.get("provider") or ""),
            "outcome": "", "cause": "", "latency_ms": latency,
            "attempts": [dict(a) for a in attempts],
            "budget_skips": [dict(b) for b in budget_skips],
        }
        try:
            if exc is not None:
                raise exc
            if not chunk or not str(chunk).strip():
                counters["empty"] += 1
                entry_log.update({"outcome": "empty",
                                  "cause": "empty_results"})
                for cid in claim_ids:
                    per_claim_attempts[cid] += 1
                    per_claim_queries[cid].append(qtext)
                    per_claim_log[cid].append({**entry_log,
                                               "claim_id": cid})
                continue
            counters["queries_used"] += 1
            counters["queries_used"] = counters["queries_used"]
            entry_log.update({"outcome": "ok", "cause": ""})
            cands = search_candidates(str(chunk), intent=q.intent,
                                      max_rows=page_limit)
            for cand in cands:
                if not cand.url:
                    continue
                if cand.url not in candidates:
                    candidates[cand.url] = cand
                    candidate_order.append(cand.url)
            if _deadline_now():
                global_deadline_hit = True
            for cid in claim_ids:
                per_claim_attempts[cid] += 1
                per_claim_queries[cid].append(qtext)
                per_claim_log[cid].append({**entry_log, "claim_id": cid})
        except Exception as exc2:
            cause = str(getattr(exc2, "reason", "") or "")
            if not cause:
                cause = "provider_error"
            entry_log.update({"outcome": "failed",
                              "cause": cause})
            if cause == "empty_results":
                counters["empty"] += 1
            elif cause == "rate_limit":
                counters["rate_limits"] += 1
                counters["provider_failures"] += 1
            elif cause == "budget" and budget_skips:
                # Product budget/deadline exhausted before any provider call:
                # not a provider timeout/failure attempt.
                global_deadline_hit = True
            elif cause in ("timeout", "budget"):
                counters["timeouts"] += 1
                counters["provider_failures"] += 1
            else:
                counters["provider_failures"] += 1
            for cid in claim_ids:
                per_claim_attempts[cid] += 1
                per_claim_queries[cid].append(qtext)
                per_claim_log[cid].append({**entry_log, "claim_id": cid})
                if cause == "empty_results":
                    pass
                elif cause == "rate_limit":
                    per_claim_rate_limit[cid] = True
                elif cause == "budget" and budget_skips:
                    per_claim_deadline[cid] = True
                elif cause in ("timeout", "budget"):
                    per_claim_timeout[cid] = True
                else:
                    per_claim_provider_failed[cid] = True
            if _deadline_now():
                global_deadline_hit = True
                for cid in claim_ids:
                    per_claim_deadline[cid] = True

    # Generic date-addressable URL coverage for discovered official/primary
    # table templates (e.g. adjacent-date archive URLs).
    if candidates and candidate_order:
        candidate_order[:] = _expand_date_variant_candidates(
            candidates, candidate_order, claims=claims, plan=plan,
            material_text=material_text, request_text=request_text)

    # Document fetch: all unique candidate URLs (full page, no claim preselect)
    documents: list = []
    doc_by_url: dict[str, object] = {}
    doc_meta_by_url: dict[str, dict] = {}
    doc_failures: dict[str, str] = {}
    if limits.primary_fetches is None:
        fetch_limit = None
    else:
        fetch_limit = max(1, int(limits.primary_fetches))
    fetch_attempts = 0
    fetch_skipped_budget = 0
    fetch_skipped_deadline = 0
    if candidates:
        for url in candidate_order:
            if _cancel_requested():
                cancelled = True
                for _c in claims:
                    per_claim_cancelled[_c.claim_id] = True
                break
            if fetch_limit is not None and fetch_attempts >= fetch_limit:
                fetch_skipped_budget += len(candidate_order) - candidate_order.index(url)
                break
            if _deadline_now():
                global_deadline_hit = True
                fetch_skipped_deadline += len(candidate_order) - candidate_order.index(url)
                break
            cand = candidates[url]
            fetch_attempts += 1
            meta: dict = {}
            ref = await fetch_primary_evidence(
                url, fetch_text=fetch_text, claim=None,
                excerpt_chars=limits.excerpt_chars if limits.excerpt_chars else None,
                meta=meta)
            if ref is None:
                counters["fetch_errors"] += 1
                failure = str(meta.get("failure") or "unreadable")
                doc_failures[url] = failure
                if failure == "extract":
                    counters["extract_failed"] += 1
                else:
                    counters["unreadable"] += 1
                # snippet-only document (context, never proof)
                snippet= str(cand.support or "").strip()
                doc_id = f"doc-{len(documents) + 1}"
                doc = sem.build_evidence_document(
                    doc_id, url=url, support=snippet, opened=False,
                    title=cand.title)
                documents.append(doc)
                doc_by_url[url] = doc
                doc_meta_by_url[url] = {
                    "fetch_failure": failure,
                    "retrieved_at": None,
                    "published_at": getattr(cand, "published_at", None),
                    "published_at_source": (
                        str(getattr(cand, "published_at_source", "") or "")
                        if getattr(cand, "published_at", None) is not None
                        else ""),
                    "candidate": cand,
                    "evidence_id": "",
                }
            else:
                doc_text = str(getattr(ref, "support", "") or "")
                doc_id = f"doc-{len(documents) + 1}"
                doc = sem.build_evidence_document(
                    doc_id, url=url, support=doc_text, opened=True,
                    title=cand.title)
                documents.append(doc)
                doc_by_url[url] = doc
                page_date = getattr(ref, "published_at", None)
                provider_date = getattr(cand, "published_at", None)
                date_value = page_date if page_date is not None else provider_date
                date_source = (
                    "page" if page_date is not None
                    else (str(getattr(cand, "published_at_source", "") or
                              "provider") if provider_date is not None else ""))
                doc_meta_by_url[url] = {
                    "candidate": cand,
                    "published_at": date_value,
                    "published_at_source": date_source,
                    "source_kind": getattr(ref, "source_kind", "") or
                    classify_source_kind(url),
                    "retrieved_at": meta.get("retrieved_at"),
                    "full_text_available": bool(meta.get("full_text_available")),
                    "fetch_failure": "",
                    "evidence_id": "",
                }

    # Semantic pairwise assessment by model
    assessments = ()
    assessment_docs: dict = {}
    semantic_assessor_error = ""
    if semantic_assessor is not None and claims and documents:
        try:
            _assess_kwargs = dict(
                claims=claims, documents=tuple(documents),
                temporal_context=temporal_context or {},
                material_text=material_text, request_text=request_text)
            try:
                import inspect as _inspect
                _params = _inspect.signature(semantic_assessor).parameters
                if "context" in _params or any(
                        p.kind == _inspect.Parameter.VAR_KEYWORD
                        for p in _params.values()):
                    _assess_kwargs["context"] = context
            except (TypeError, ValueError):
                pass
            result = semantic_assessor(**_assess_kwargs)
            if asyncio.iscoroutine(result):
                result = await result
            assessments, assessment_docs = result
        except Exception as exc:
            logger.warning("[factcheck_planner] semantic assessment failed: %s",
                           type(exc).__name__)
            semantic_assessor_error = f"semantic_assessment_failed:{type(exc).__name__}"
            assessments, assessment_docs = (), {}
    assessments = tuple(assessments or ())
    assessment_docs = dict(assessment_docs or {})
    # Numeric integrity gate BEFORE building links/coverage: a rejected
    # assessment must not remain as relation=support in assessments or links.
    _claim_by_id = {c.claim_id: c for c in claims}
    _doc_by_id = {d.doc_id: d for d in documents}
    _numeric_defects: dict[str, list[str]] = {}
    filtered_assessments = []
    for a in assessments:
        doc = _doc_by_id.get(str(a.doc_id))
        claim_obj = _claim_by_id.get(str(a.claim_id))
        problem = None
        if doc is not None and claim_obj is not None \
                and str(a.relation) in ("support", "refute", "partial") \
                and doc.opened:
            part_text = next((p["text"] for p in doc.parts
                              if p["part_id"] == a.part_id), "")
            problem = sem.numeric_claim_problem(claim_obj, a, part_text)
        if problem:
            _numeric_defects.setdefault(str(a.claim_id), []).append(problem)
            logger.warning("[factcheck_planner] numeric integrity defect | "
                           "claim=%s | doc=%s | problem=%s",
                           a.claim_id, a.doc_id, problem)
            continue
        filtered_assessments.append(a)
    assessments = tuple(filtered_assessments)

    # Group links: claim -> assessments, doc -> claim IDs (both directions)
    assessments_by_claim: dict[str, list] = {}
    for a in assessments:
        assessments_by_claim.setdefault(str(a.claim_id), []).append(a)
    doc_claims: dict[str, list[str]] = {}
    for a in assessments:
        if a.relation in ("support", "refute", "partial"):
            doc_claims.setdefault(str(a.doc_id), [])
            if a.claim_id not in doc_claims[str(a.doc_id)]:
                doc_claims[str(a.doc_id)].append(a.claim_id)

    # Build EvidenceRefs / EvidenceMap with stable ev-N IDs
    doc_id_by_url = {str(getattr(d, "url", "") or ""): d.doc_id
                     for d in documents}
    from services.factcheck_orchestrator import EvidenceRef, EvidenceMap
    refs: list[EvidenceRef] = []
    ev_id_by_doc: dict[str, str] = {}
    for idx, doc in enumerate(documents):
        doc_id = doc.doc_id
        url = doc.url
        meta = doc_meta_by_url.get(str(url or ""), {})
        cand = meta.get("candidate")
        ev_id = f"ev-{idx + 1}"
        ev_id_by_doc[doc_id] = ev_id
        if meta is not None:
            meta["evidence_id"] = ev_id
        model_doc_meta = (assessment_docs.get(doc_id)
                          if isinstance(assessment_docs, dict) else None)
        model_source_kind = (
            str(model_doc_meta.get("source_kind") or "")
            if isinstance(model_doc_meta, dict) else "")
        if doc.opened and model_source_kind in (
                "primary", "research", "reference", "secondary"):
            meta["source_kind"] = model_source_kind
        linked_claims = tuple(doc_claims.get(doc_id, ()))
        support = str(doc.support or "")
        # opened documents carry full extracted text; unopened only snippet
        refs.append(EvidenceRef(
            evidence_id=ev_id, url=url, support=support,
            source_kind=str(meta.get("source_kind") or
                            classify_source_kind(url)),
            published_at=meta.get("published_at"),
            claims=linked_claims,
            event_at=None))
    evidence_map = EvidenceMap(refs=tuple(refs),
                              allowlist=tuple(r.evidence_id for r in refs)) if refs else None

    # Determine search status (distinguish provider error vs empty vs unread)
    traced_ok = [a for a in provider_calls
                 if a.get("provider") and a.get("outcome") == "ok"]
    outcome_ok = len(traced_ok)
    outcome_empty = sum(1 for a in provider_calls
                        if a.get("provider") and a.get("outcome") == "empty")
    outcome_error = sum(1 for a in provider_calls
                        if a.get("provider") and a.get("outcome") == "error")
    if cancelled:
        search_status = "cancelled"
    elif untraced_queries and not outcome_ok:
        search_status = "provider_trace_unavailable"
    elif provider_calls and outcome_ok == 0 and outcome_error > 0:
        search_status = ("provider_unavailable"
                         if outcome_empty == 0 else "provider_partial_error")
    elif provider_calls and outcome_ok == 0 and outcome_empty > 0:
        search_status = "empty_results"
    elif outcome_ok > 0 and actual_provider_attempts > 0:
        search_status = "provider_ok"
    else:
        search_status = "provider_trace_unavailable" if untraced_queries else "not_started"
    opened_count = sum(1 for d in documents if d.opened)
    if search_status == "provider_ok" and documents and opened_count == 0:
        # provider returned candidates but every page was unreadable/extract failed
        if counters["extract_failed"] and not counters["unreadable"]:
            search_status = "source_extract_failed"
        else:
            search_status = "source_unreadable"
    elif search_status == "provider_ok" and candidates and not documents:
        search_status = "candidates_unopened"

    # Build per-claim coverage from model assessments
    cov_rows: list[ClaimCoverage] = []
    # origin chain independence from model-provided doc meta
    chain_groups: dict[str, str] = {}
    _doc_ids = [d.doc_id for d in documents]
    _parent = {did: did for did in _doc_ids}

    def _find(x):
        while _parent[x] != x:
            _parent[x] = _parent[_parent[x]]
            x = _parent[x]
        return x

    def _union(a, b):
        if a in _parent and b in _parent:
            ra, rb = _find(a), _find(b)
            if ra != rb:
                _parent[rb] = ra

    _first_chain_doc: dict[str, str] = {}
    for doc in documents:
        did = doc.doc_id
        meta = assessment_docs.get(did) if isinstance(assessment_docs, dict) else None
        chain = ""
        rep = ""
        if isinstance(meta, dict):
            chain = str(meta.get("origin_chain") or "").strip()
            rep = str(meta.get("reprint_of_doc_id") or "").strip()
        if rep and rep in _parent:
            _union(rep, did)
        if chain:
            key = " ".join(chain.casefold().split())
            if key in _first_chain_doc:
                _union(_first_chain_doc[key], did)
            else:
                _first_chain_doc[key] = did
    chain_labels: dict[str, str] = {}
    for doc in documents:
        meta = assessment_docs.get(doc.doc_id) if isinstance(assessment_docs, dict) else None
        if isinstance(meta, dict):
            label = str(meta.get("origin_chain") or "").strip()
            if label:
                chain_labels[doc.doc_id] = label
    for did in _doc_ids:
        root = _find(did)
        if _parent[root] != root or any(
                _find(other) == root and other != root for other in _doc_ids):
            chain_groups[did] = root
        else:
            chain_groups[did] = ""
    first_by_chain: dict[str, str] = {}

    for claim in claims:
        cid = claim.claim_id
        cavs = assessments_by_claim.get(cid, [])
        evidence_items: list[ClaimEvidence] = []
        proofs_support = False
        proofs_refute = False
        proofs_partial = False
        for a in cavs:
            did = str(a.doc_id)
            doc = next((d for d in documents if d.doc_id == did), None)
            if doc is None:
                continue
            meta = doc_meta_by_url.get(str(doc.url or ""), {})
            ev_id = ev_id_by_doc.get(did, "")
            part_text = next((p["text"] for p in doc.parts
                              if p["part_id"] == a.part_id), "")
            relation = str(a.relation or "unknown")
            problem = None
            if relation in ("support", "refute", "partial") and doc.opened:
                problem = sem.numeric_claim_problem(claim, a, part_text)
            if problem:
                relation = "unknown"
                logger.warning("[factcheck_planner] numeric integrity defect | "
                               "claim=%s | doc=%s | problem=%s", cid, did, problem)
            if not doc.opened and relation in ("support", "refute", "partial"):
                relation = "context"
            role = {
                "support": EVIDENCE_ROLE_SUPPORTS,
                "refute": EVIDENCE_ROLE_CONTRADICTS,
                "partial": EVIDENCE_ROLE_QUALIFIES,
                "context": EVIDENCE_ROLE_BACKGROUND,
            }.get(relation)
            if relation == "support":
                proofs_support = True
            elif relation == "refute":
                proofs_refute = True
            elif relation == "partial":
                proofs_partial = True
            if role is None:
                continue
            chain = chain_groups.get(did, "")
            group = ("c:" + hashlib.sha1(chain.encode("utf-8")).hexdigest()[:12]
                     if chain else "")
            if group:
                if group in first_by_chain:
                    independent = False
                else:
                    first_by_chain[group] = did
                    independent = True
            else:
                independent = True
            note = str(a.rationale or "")
            if problem:
                note = f"numeric_integrity:{problem}; " + note
            evidence_items.append(ClaimEvidence(
                claim_id=cid, evidence_id=ev_id, url=doc.url,
                role=role,
                published_at=meta.get("published_at"),
                event_at=getattr(claim, "event_at", None),
                note=note,
                passage=(str(a.quote or part_text) if doc.opened else
                         str(doc.support or "")),
                strength=("direct" if (doc.opened and relation in ("support", "refute", "partial"))
                          else "indirect"),
                title=(str(meta.get("candidate").title)
                       if meta.get("candidate") is not None else ""),
                opened=bool(doc.opened), basis=(f"model:{relation}",),
                assertion_type=str(getattr(a, "assertion_type", "")
                                   or ASSERTION_UNKNOWN),
                snippet_only=not doc.opened,
                full_text_available=bool(meta.get("full_text_available")),
                evidence_version=_evidence_version(doc.url,
                                                   meta.get("published_at"),
                                                   doc.support),
                material_role=str(getattr(a, "material_role", "")
                                  or MATERIAL_ROLE_UNKNOWN),
                role_basis=f"model:{relation}", independence_group=group,
                origin_chain=(chain_labels.get(did) or
                              str(getattr(a, "origin_chain", "") or "")),
                publication_kind=str(getattr(a, "publication_kind", "")
                                     or PUBLICATION_KIND_UNKNOWN),
                publication_kind_basis=("model" if getattr(
                    a, "publication_kind", "") else ""),
                independent=independent,
                published_at_source=str(meta.get("published_at_source") or ""),
                date_status=("known" if meta.get("published_at") else "unknown"),
                claim_valid_from=getattr(claim, "valid_from", None),
                claim_valid_to=getattr(claim, "valid_to", None),
                retrieved_at=meta.get("retrieved_at"),
                original_posted_at=getattr(claim, "original_posted_at", None),
                timezone=str(getattr(claim, "timezone", "") or ""),
                timestamp_source=str(meta.get("published_at_source") or ""),
                timestamp_confidence=_timestamp_confidence(
                    meta.get("published_at_source")),
                unverified_media=bool(getattr(claim, "unverified_media", False))))

        # outcome from actual model proof relations
        if proofs_support and proofs_refute:
            outcome = CLAIM_OUTCOME_CONFLICTING
            detail = CLAIM_STATUS_CONFLICTING
        elif proofs_refute:
            outcome = CLAIM_OUTCOME_REFUTED
            detail = CLAIM_STATUS_REFUTED
        elif proofs_support:
            outcome = CLAIM_OUTCOME_CONFIRMED
            detail = CLAIM_STATUS_VERIFIED
        elif proofs_partial:
            outcome = CLAIM_OUTCOME_PARTIAL
            detail = CLAIM_STATUS_PARTIAL
        else:
            outcome = CLAIM_OUTCOME_INSUFFICIENT
            detail = (CLAIM_STATUS_NO_RELEVANT_SOURCES
                      if candidates else CLAIM_STATUS_NO_RELEVANT_SOURCES)
        # technical / search failures distinction per claim.  Only actual
        # proof relations (support/refute/partial, opened) count as evidence
        # for this precedence; context/background documents and model
        # assessments without proof role must not mask a provider/timeout/
        # deadline failure of this claim's search.
        has_proof_evidence = bool(
            proofs_support or proofs_refute or proofs_partial)
        if not has_proof_evidence:
            if per_claim_cancelled.get(cid) or (
                    cancelled and not has_proof_evidence):
                outcome, detail = CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_CANCELLED
            elif per_claim_provider_failed.get(cid):
                outcome, detail = CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_PROVIDER_ERROR
            elif per_claim_rate_limit.get(cid):
                outcome, detail = CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_RATE_LIMIT
            elif per_claim_timeout.get(cid):
                outcome, detail = CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_PROVIDER_TIMEOUT
            elif per_claim_budget.get(cid) or (
                    resource_limit_hit and per_claim_attempts.get(cid, 0) == 0):
                outcome, detail = CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_RESOURCE_LIMIT
            elif per_claim_deadline.get(cid) or (
                    global_deadline_hit and per_claim_attempts.get(cid, 0) == 0):
                outcome, detail = CLAIM_OUTCOME_TECHNICAL, CLAIM_STATUS_DEADLINE
            elif not cavs:
                if (search_status in ("source_unreadable",
                                      "source_extract_failed")
                        and documents and not any(d.opened
                                                  for d in documents)):
                    outcome = CLAIM_OUTCOME_TECHNICAL
                    detail = (CLAIM_STATUS_SOURCE_EXTRACT
                              if search_status == "source_extract_failed"
                              else CLAIM_STATUS_SOURCE_UNREADABLE)
                elif not candidates:
                    if search_status == "provider_unavailable":
                        outcome, detail = (CLAIM_OUTCOME_TECHNICAL,
                                           CLAIM_STATUS_PROVIDER_ERROR)
                    elif search_status == "empty_results":
                        outcome, detail = (CLAIM_OUTCOME_INSUFFICIENT,
                                           CLAIM_STATUS_NO_RELEVANT_SOURCES)
                    elif search_status in ("source_unreadable",
                                           "source_extract_failed"):
                        outcome, detail = (CLAIM_OUTCOME_TECHNICAL,
                                           CLAIM_STATUS_SOURCE_UNREADABLE)
        # search_status per claim
        _claim_deadline = bool(
            per_claim_deadline.get(cid)
            or (global_deadline_hit and per_claim_attempts.get(cid, 0) == 0))
        _claim_budget = bool(
            per_claim_budget.get(cid)
            or (resource_limit_hit and per_claim_attempts.get(cid, 0) == 0))
        _provider_technical = bool(
            per_claim_provider_failed.get(cid)
            or per_claim_rate_limit.get(cid)
            or per_claim_timeout.get(cid))
        if not has_proof_evidence and _claim_deadline:
            c_search_status = CLAIM_SEARCH_DEADLINE
        elif not has_proof_evidence and _claim_budget:
            c_search_status = CLAIM_SEARCH_RESOURCE_LIMIT
        elif not has_proof_evidence and _provider_technical:
            c_search_status = CLAIM_SEARCH_PROVIDER_FAILED
        elif any(e.opened for e in evidence_items):
            c_search_status = CLAIM_SEARCH_SOURCE_READ
        elif evidence_items:
            c_search_status = CLAIM_SEARCH_SEARCHED
        elif _claim_deadline:
            c_search_status = CLAIM_SEARCH_DEADLINE
        elif _claim_budget:
            c_search_status = CLAIM_SEARCH_RESOURCE_LIMIT
        elif _provider_technical:
            c_search_status = CLAIM_SEARCH_PROVIDER_FAILED
        elif counters["unreadable"] or counters["extract_failed"]:
            c_search_status = CLAIM_SEARCH_SOURCE_FAILED
        elif per_claim_attempts.get(cid):
            c_search_status = CLAIM_SEARCH_SEARCHED
        else:
            c_search_status = CLAIM_SEARCH_NOT_ATTEMPTED
        gaps = [e.note for e in evidence_items if e.note]
        gap_note = ""
        if outcome not in (CLAIM_OUTCOME_CONFIRMED, CLAIM_OUTCOME_REFUTED):
            if semantic_assessor_error:
                gap_note = ("не удалось сопоставить утверждения с источниками — "
                            "проверка не завершена")
            elif outcome == CLAIM_OUTCOME_CONFLICTING:
                gap_note = "источники расходятся"
            elif outcome == CLAIM_OUTCOME_PARTIAL:
                gap_note = "источники расходятся: подтверждают только часть утверждения"
            elif _numeric_defects.get(cid):
                gap_note = "конкретное число/сумма не подтверждены"
            elif per_claim_rate_limit.get(cid):
                gap_note = ("поисковый сервис ограничил частоту запросов "
                            "(429)")
            elif per_claim_timeout.get(cid):
                gap_note = "поисковый сервис не ответил вовремя (таймаут)"
            elif per_claim_provider_failed.get(cid):
                gap_note = "поисковый сервис недоступен — технический сбой"
            elif _claim_deadline:
                gap_note = "поиск прерван по лимиту времени"
            elif _claim_budget:
                gap_note = "поиск остановлен лимитом объёма запросов"
            elif search_status == "provider_unavailable":
                gap_note = "поисковые провайдеры недоступны"
            elif search_status == "empty_results":
                gap_note = "поиск ответил пустой выдачей"
            elif search_status in ("source_unreadable", "source_extract_failed"):
                gap_note = "источники не открылись/текст не извлечён"
            elif not documents:
                gap_note = "проверяемые документы не получены"
            else:
                gap_note = "источники не подтверждают этот пункт"
        cov_rows.append(ClaimCoverage(
            claim=claim,
            search_status=c_search_status,
            status_detail=detail,
            outcome=outcome,
            reason_code=CLAIM_OUTCOME_REASON.get(detail),
            gap_note=gap_note,
            queries_count=per_claim_attempts.get(cid, 0),
            candidates=len(candidates),
            opened=sum(1 for e in evidence_items if e.opened),
            budget_exhausted=bool(
                _claim_budget and per_claim_attempts.get(cid, 0) == 0),
            provider_status=tuple(
                f"{a.get('provider')}:{a.get('outcome')}"
                for a in provider_calls
                if cid in (a.get("claim_ids") or ())),
            evidence=tuple(evidence_items),
            citation_ids=tuple(e.evidence_id for e in evidence_items
                               if e.evidence_id and e.role in
                               DISPLAYABLE_EVIDENCE_ROLES),
            queries=tuple(dict(x) for x in per_claim_log.get(cid, ()))))

    # search_text projection: all retrieved candidate blocks (no semantic drop)
    projection = []
    for url in candidate_order:
        c = candidates[url]
        block = c.block_text().strip()
        if block:
            projection.append(block)
    full_text = ("\n\n".join(projection)
                 if projection else "")
    portions = _text_portions(full_text, limits.search_text_chars)
    search_text = portions[0] if portions else ""

    if cancelled:
        stop_reason = STOP_CANCELLED
    elif resource_limit_hit:
        stop_reason = STOP_RESOURCE_LIMIT
    elif global_deadline_hit:
        stop_reason = STOP_GLOBAL_DEADLINE
    elif (counters["provider_failures"] and not candidates
          and not counters["queries_used"]):
        stop_reason = (STOP_RATE_LIMIT if counters["rate_limits"]
                       else STOP_PROVIDER_TIMEOUT if counters["timeouts"]
                       else STOP_PROVIDERS_UNAVAILABLE)
    elif any(c.outcome in (CLAIM_OUTCOME_CONFIRMED, CLAIM_OUTCOME_REFUTED,
                           CLAIM_OUTCOME_CONFLICTING) for c in cov_rows):
        stop_reason = STOP_SUFFICIENT_EVIDENCE
    elif counters["queries_attempted"] == 0:
        stop_reason = STOP_PATHS_EXHAUSTED
    elif counters["queries_used"] == 0 and counters["provider_failures"] > 0:
        stop_reason = (STOP_RATE_LIMIT if counters["rate_limits"]
                       else STOP_PROVIDER_TIMEOUT if counters["timeouts"]
                       else STOP_PROVIDERS_UNAVAILABLE)
    elif counters["queries_used"] == 0:
        stop_reason = STOP_NO_PROGRESS
    else:
        stop_reason = STOP_PATHS_EXHAUSTED

    return RetrievalOutcome(
        evidence_map=evidence_map, search_text=search_text,
        queries_attempted=counters["queries_attempted"],
        queries_used=counters["queries_used"],
        refs_collected=len(refs), fetch_errors=counters["fetch_errors"],
        budget_exhausted=bool(resource_limit_hit or global_deadline_hit),
        provider_failures=counters["provider_failures"],
        empty_results=counters["empty"],
        refine_calls=refine_attempted,
        budget_seconds=budget,
        claims=tuple(cov_rows),
        stop_reason=stop_reason,
        budgets_enabled=bool(limits.budgets_enabled),
        budget_source=str(limits.budget_source),
        budget_known=bool(limits.budget_known),
        limit_sources=tuple(limits.sources),
        fetch_skipped_budget=fetch_skipped_budget,
        fetch_skipped_deadline=fetch_skipped_deadline,
        attempted_queries=tuple(dict.fromkeys(
            str(a.get("query")) for a in provider_calls
            if a.get("query"))),
        search_text_portions=portions,
        search_text_total_chars=len(full_text),
        search_text_truncated=len(portions) > 1,
        provider_timeouts=counters["timeouts"],
        rate_limits=counters["rate_limits"],
        cancelled=cancelled,
        source_unreadable=counters["unreadable"],
        source_extract_failed=counters["extract_failed"],
        provider_calls=tuple(provider_calls),
        search_status=search_status,
        search_blocked=blocked,
        search_block_reason=block_reason,
        documents=tuple(documents),
        assessments=assessments,
        assessment_docs=assessment_docs,
        semantic_scope=getattr(plan, "semantic_scope", None))


async def run_retrieval(plan: RetrievalPlan, *, aggregator,
                        fetch_text=None,
                        max_rows_per_query: int | None = None,
                        budget_seconds: float | None = None,
                        refine_calls: int | None = None,
                        limits: "FactcheckLimits | None" = None,
                        is_cancelled=None,
                        semantic_assessor=None,
                        temporal_context=None,
                        material_text: str = "",
                        request_text: str = "",
                        context: str = "",
                        correlation_id: str | None = None,
                        ) -> RetrievalOutcome:
    """Single retrieval contour: real semantic queries -> provider -> opened
    full documents -> server-validated model assessments."""
    return await run_semantic_retrieval(
        plan, aggregator=aggregator, fetch_text=fetch_text,
        max_rows_per_query=max_rows_per_query,
        budget_seconds=budget_seconds, refine_calls=refine_calls,
        limits=limits, is_cancelled=is_cancelled,
        semantic_assessor=semantic_assessor,
        temporal_context=temporal_context,
        material_text=material_text, request_text=request_text,
        context=context,
        correlation_id=correlation_id)
