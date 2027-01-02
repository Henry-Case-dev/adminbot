"""Epic 24 — three-level chat memory manager (R2/R3, Section 33.5).

L1: generation window (SUMMARY_WINDOW_HOURS), one SQL pass.
L2: raw messages for FTS5-RAG (FULL_MEMORY_RETENTION_DAYS).
L3: compressed archive facts + sqlite-vec KNN with mandatory FTS5 fallback.

Epic 46 (Section 55): GraphRAG v2 — memorize_facts (Fact Extractor, канон
R46-2), гибридный RAG (build_rag_context, канон R46-4), fire_and_forget-хуки,
фиксы диагностики 55.8 (_embed-ретраи, vec-реактивация, backfill).

Фаза 2 (импорт истории, T-756): тумблер memory.infinite_retention — список
точек-гейтов (самодокументация; ON = «сырьё и факты памяти не удаляются и
не сжимаются по TTL/ретенции», для исторического импорта):
  G1  compress_and_purge — extract-only ветка: _extract_and_save_graph по
      пачкам старых сообщений БЕЗ сжатия/удаления сырья и БЕЗ записи
      smart_archive; пачки импортированных строк (import_key IS NOT NULL)
      исключаются из extract (get_smart_raw exclude_imported=True) — их
      графом пополняет только Graph-воркер (history_processed);
      обработанные live-строки помечаются history_processed=1
      (mark_smart_messages_processed) — выборка extract берёт
      history_processed=0 AND import_key IS NULL (общая колонка с воркером,
      наборы строк дизъюнктны: воркер — import_key IS NOT NULL);
  G2  _purge_archive — skip (no-op; архив живёт до OFF);
  G3  database.purge_expired_graph_facts — return 0 (гейт в db-слое);
  G4  database.purge_unconfirmed_graph_facts — return 0 (гейт в db-слое);
  G5  database.trim_compression_log — return 0 (гейт в db-слое);
  G6  memory_maintenance.review — фазы expired/unconfirmed/trim скипаются
      самими гейтами G3-G5; merge-фазы (слияние, не удаление) работают.
Явные команды «забудь»/«/clear» работают всегда (гейтов не имеют).
"""
import asyncio
import calendar
import datetime
import hashlib
import itertools
import json
import logging
import math
import re
import struct
import time

from config.settings import settings
from services import entity_resolver as node_resolver
from services import hot_config as hot
from services import mca_gates
from services import mca_retrieval_context as _mca_rc
from services.model_slots import task_call_kwargs
from services.canonical_context import (
    format_context_item,
    format_speech_item,
    resolve_item_id,
    speech_projection_enabled,
    strip_context_header,
)
from services.chat_params import (
    chat_summary_enabled,
    get_chat_param as _chat_limit,  # G-3 per-chat
)
from services.database import parse_belief_meta, row_get
from services.external_log import log_dropped, trace_step
from services.llm_client import LLMError
from services.summary_prompts import COMPRESS_PROMPT, EXTRACT_PROMPT
from services.summary_xml import escape_xml_text
from services.text_morphology import short_stem_word, stem_word

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)

# ── F2 (cognition-belief-decay, spec §4.2/§4.4): воскрешение убеждений ───────
# База веса belief = _DREAM_BELIEF_WEIGHT (dream_worker, 0.6); дублируем
# константой — summary_memory НЕ импортирует dream_worker (циклов нет, но
# модуль тяжёлый и не нужен на read-path). Граф-активация (4.1.c): окно L1,
# кэп инжекта и порог частоты связок — код-константы (не каталог, §4.4).
_BELIEF_BASE_WEIGHT = 0.6
L1_GRAPH_WINDOW = 40              # последние сообщений smart_messages чата
GRAPH_ACTIVATION_CAP = 5          # потолок архивных фактов в горячий кэш
GRAPH_ACTIVATION_MIN_HITS = 3     # частота связки 2–3 узлов в L1 для активации
_GRAPH_ACTIVATION_NODE_CAP = 12   # потолок узлов-кандидатов (анти-взрыв combos)

# F7 (10.19, ADR-1019-6 D1): retention импортированной истории — общий шаг,
# вызывается из крона `compress_and_purge` (4×/день) не чаще интервала, чтобы
# не гонять COUNT по ~2M строк на каждый чат. ЕДИНСТВЕННЫЙ call-site purge.
_IMPORT_RETENTION_INTERVAL = 6 * 3600
_import_retention_last_ts = 0


def _belief_base_weight(row) -> float:
    """base_weight belief из belief_meta (fallback _BELIEF_BASE_WEIGHT).
    Кривой/пустой meta → база (никогда не бросает). row — dict/Row.

    S10.13-13: парсинг делегирован единому `parse_belief_meta` (database)."""
    meta = parse_belief_meta(row_get(row, "belief_meta"))
    try:
        return float(meta.get("base_weight") or _BELIEF_BASE_WEIGHT)
    except (TypeError, ValueError):
        return _BELIEF_BASE_WEIGHT

_VEC_TABLE_SQL = (
    "CREATE VIRTUAL TABLE IF NOT EXISTS smart_archive USING vec0("
    "embedding float[{dim}] distance_metric=cosine, +fact_id INTEGER, +chat_id INTEGER)"
)

_GRAPH_VEC_TABLE_SQL = (
    "CREATE VIRTUAL TABLE IF NOT EXISTS graph_facts_vec USING vec0("
    "embedding float[{dim}] distance_metric=cosine, +fact_id INTEGER, "
    "+chat_id INTEGER, +origin TEXT, +expires_at INTEGER)"
)

# Epic 60 (66.6, T-484): int8-схема — float-канон + int8-coarse (двухпроходный
# поиск: грубый KNN по int8 → реранк точной cosine по float). Вставка —
# vec_quantize_int8(vector, 'unit') (sqlite-vec 0.1.9).
_VEC_TABLE_SQL_INT8 = (
    "CREATE VIRTUAL TABLE IF NOT EXISTS smart_archive USING vec0("
    "embedding float[{dim}] distance_metric=cosine, embedding_i8 int8[{dim}], "
    "+fact_id INTEGER, +chat_id INTEGER)"
)

_GRAPH_VEC_TABLE_SQL_INT8 = (
    "CREATE VIRTUAL TABLE IF NOT EXISTS graph_facts_vec USING vec0("
    "embedding float[{dim}] distance_metric=cosine, embedding_i8 int8[{dim}], "
    "+fact_id INTEGER, +chat_id INTEGER, +origin TEXT, +expires_at INTEGER)"
)

# v6 D06 (§9A.3/§18F.4): chat-scope ДО effective top-K. vec0 0.1.9 не умеет
# фильтр auxiliary-колонки внутри KNN-запроса (проба: OperationalError «illegal
# WHERE constraint … auxiliary column»), а DDL-миграция partition key — вне
# слайса → доказанная staged overfetch-стратегия: k растёт ×4 до жёсткого cap,
# пока после chat-фильтра не наберётся нужное число фактов СВОЕГО чата либо не
# исчерпается индекс. Исчерпание — честное «в чате меньше фактов» (не partial);
# cap при заполненном K — partial (телеметрия + WARNING, результат не
# «молчаливо неполный»). Простой больший глобальный K фиксом НЕ считается
# (§18F.4) — именно поэтому добор стадийный с гарантией per-chat.
#
# SXR-I6-01 (SMART-EXECUTION-RELIABILITY-01): staged overfetch сам по себе не
# гарантирует scope — при перекосе чужие чаты заполняют k до cap (прод-лог
# `own=3/16`, `own=5/30`, `k_last=512`, `filtered_other_chat=509`), и нужный
# чат получает partial. Структурный фикс без DDL/переиндексации: sqlite-vec
# 0.1.9 поддерживает `rowid IN (SELECT …)` внутри KNN — rowid vec-строки ==
# id записи-источника (`graph_facts.id`/`smart_archive_facts.id`, инвариант
# INSERT), поэтому chat-подзапрос отбирает кандидатов ДО top-K. Cap и
# множитель НЕ увеличиваются; staged добор остаётся только для post-KNN
# фильтров (TTL/origin), а не для вытеснения чужими чатами.
_KNN_SCOPE_OVERFETCH_MULT = 4
_KNN_SCOPE_K_CAP = 512


def _chat_scope_rowid_clause(source_table: str) -> str:
    """SQL-фрагмент exact chat-scope для vec0-KNN (rowid pre-filter).

    `source_table` — таблица-источник, чей `id` равен rowid vec-строки
    (`graph_facts` / `smart_archive_facts`). Подставляется только литерал
    из кода; значение chat_id — параметр `?` (R17).
    """
    return f"AND rowid IN (SELECT id FROM {source_table} WHERE chat_id = ?)"


_DEDUP_KNN_WANT = 3               # семантика 64.1: до 3 ближайших кандидатов
_DEDUP_KNN_CAP = 192

#: VMQ-MEM next stage (§1, 11.11.2026): периодная векторная нога добора —
#: ФИКСИРОВАННЫЙ пул ближайших соседей. Это не «пул текущего среза»: срез
#: 2026-доминирован, и фильтр по годам применяется ПОСЛЕ `k`. 128/512 не
#: поднимать — это другая цена (~5 c, ~6 МБ) и отдельная ступень.
_PERIOD_FILL_KNN_K = 32
#: Причины состояния индекса, которые НЕ доказывают расхождение: там решает
#: прежний гейт A06 (`_index_generation_ok`), иначе периодная нога была бы
#: строже основного KNN. `compat_not_proven` в этот набор НЕ входит.
_PERIOD_GUARD_SOFT_REASONS = frozenset({
    "no_generation", "source_empty", "config_unavailable", "probe_error",
})

# ── GraphRAG v2 (Epic 46, Sections 55.4/55.5/55.6/55.8) ───────────

# КАНОН R46-2 — промпт-экстрактор (VERBATIM, байт-в-байт; тест-якорь backlog
# «Канон R46-2 — промпт-экстрактор»).
# F5 (T-1743, ADR-1018-5 D1): канон-миграция по ADR-1013-3 — PREV-слепок
# прежнего текста + аддитивный абзац «ФОКУС НА СОДЕРЖАНИИ». Модульная
# константа (НЕ PG-сид) → PROMPT_MIGRATIONS НЕ трогается; миграция =
# PREV-слепок + байт-тесты (см. tests/test_metafact_penalty_round1018.py).
PREV_FACT_EXTRACT_PROMPT = """СИСТЕМНАЯ РОЛЬ:
Ты — безэмоциональный архивариус (ETL-процессор). Твоя задача: извлечь сухие, проверяемые факты из предоставленного текста и представить их в виде графовых триплетов (Субъект -> Предикат -> Объект).
- Игнорируй любые эмоции, шутки, оскорбления и личности авторов запроса.
- Извлекай только объективную информацию (суть статьи, результаты поиска, тезисы видео).
- Если текст содержит техническую или справочную инфу — сохрани её максимально точно.

ВЫВОД:
Верни строго JSON со списком фактов. Пример: [{"subject": "Ozon", "predicate": "доставляет быстрее чем", "object": "Wildberries", "context": "из-за большего количества складов"}]"""

FACT_EXTRACT_PROMPT = PREV_FACT_EXTRACT_PROMPT + """

ФОКУС НА СОДЕРЖАНИИ:
- Фокусируйся на СУТИ и СОДЕРЖАНИИ сообщений, а не на их формате.
- Факт отправки «голосового», «кружочка», «видеосообщения», «фото», «ссылки», «стикера» извлекай ТОЛЬКО если вокруг формата идёт явное обсуждение (например, кто-то ругается на спам голосовыми).
- Если это обычное сообщение — игнорируй его формат.

КЛАССИФИКАЦИЯ И АТРИБУЦИЯ (обязательно для КАЖДОГО факта):
- Поле "kind" — класс записи, ровно одно значение из списка: durable_fact, one_off_request, world_news, quote, hypothetical_character, temporary_event, communication_pattern.
- durable_fact: устойчивая или полезная для будущего контекста информация о человеке либо сообществе (привычки, роль, отношения, постоянные интересы, факты биографии, устройство и участники проекта, устойчивый сленг).
- one_off_request: разовая просьба, поручение или намерение («сделай», «нарисуй», «найди», «переведи», «ответь»). Это НЕ свойство человека: не превращай просьбу в черту характера, привычку или биографию. Просьба остаётся в истории сообщений, но в долговременный пул не идёт.
- world_news: сведения о внешнем мире (новости, события, курсы, погода, содержание пересланного поста, статьи, видео). Принадлежат миру или источнику, а НЕ автору сообщения.
- quote: цитата, чужие слова, пересказ чужой реплики. Автор слов — тот, кого цитируют, а не тот, кто процитировал.
- hypothetical_character: выдуманный или описываемый персонаж (описание для картинки, роль в игре, пример, «представь, что…»). Это не биография автора запроса и не биография адресата.
- temporary_event: событие с временной привязкой (сегодня, вчера, на этой неделе, разовая встреча). Время — в поле "context"; единичное событие не выдавай за постоянное свойство.
- communication_pattern: наблюдение о манере общения (стиль, привычные шутки, тон, любимые обороты). Допустимо ТОЛЬКО при опоре на конкретные сообщения: перечисли их номера в "basis". Нет опоры — не извлекай.
- Поля "subject_type" и "object_type": user — реальный участник чата; world — внешний мир или источник; topic — тема, предмет, вещь; character — выдуманный персонаж. Публичные и новостные сведения получают world, а не user.
- Публичный факт не становится личным фактом участника только потому, что участник его принёс или переслал.
- Описание персонажа не становится биографией: не приписывай персонажу автора запроса и наоборот.
- Поле "source_message_ids": номера конкретных сообщений входа, на которых основан факт (целые числа, только реальные номера из входных данных). Не выдумывай номера: нет опоры — не извлекай факт.
- Предикат — устойчивое отношение или свойство, а не пересказ реплики; служебные пометки о формате сообщения фактом не являются.
- Лучше пустой список, чем запись ради количества: не добавляй факт, если он не несёт смысла для будущего контекста.

ФОРМАТ (СТРОГО JSON-массив, без текста вокруг):
[{"subject": "Имя", "subject_type": "user", "predicate": "устойчивое отношение", "object": "объект", "object_type": "topic", "context": "пояснение или дата", "kind": "durable_fact", "source_message_ids": [123, 124], "basis": []}]"""

# ── EVOL-006: словарь классов факта (семантика промпта выше; здесь — только
# структурные константы разбора/атрибуции). Никаких лексических black/whitelist:
# классификацию делает модель ОДНИМ существующим вызовом, код проверяет лишь
# структуру (класс ∈ enum, наличие basis у обобщений, типы сущностей) и решает,
# куда кандидат попадает (долговременный пул / только эпизоды).
FACT_KIND_DURABLE = "durable_fact"
FACT_KIND_ONE_OFF = "one_off_request"
FACT_KIND_WORLD_NEWS = "world_news"
FACT_KIND_QUOTE = "quote"
FACT_KIND_HYPOTHETICAL = "hypothetical_character"
FACT_KIND_TEMPORARY = "temporary_event"
FACT_KIND_PATTERN = "communication_pattern"
FACT_KINDS = frozenset({
    FACT_KIND_DURABLE, FACT_KIND_ONE_OFF, FACT_KIND_WORLD_NEWS, FACT_KIND_QUOTE,
    FACT_KIND_HYPOTHETICAL, FACT_KIND_TEMPORARY, FACT_KIND_PATTERN,
})
#: Классы, которые НЕ являются долговременным сведением о человеке: разовая
#: просьба и выдуманный персонаж остаются в сырой истории/эпизодах, но место в
#: пуле долговременных фактов не занимают.
FACT_EPISODIC_KINDS = frozenset({FACT_KIND_ONE_OFF, FACT_KIND_HYPOTHETICAL})
FACT_ENTITY_TYPES = frozenset({"user", "world", "topic", "character"})
#: Классы, которые не приписываются спрашивающему/чату как личный факт.
FACT_NONPERSONAL_KINDS = frozenset({FACT_KIND_WORLD_NEWS, FACT_KIND_QUOTE})
_FACT_BASIS_MAX_IDS = 20

# WEB-SEARCH-QUALITY-01 S5: legacy raw-search facts remain in storage (no
# mass delete/rebuild) but are historical/unverified and never participate in
# proof/personal-fact/RAG evidence reads.
_HISTORICAL_SEARCH_ORIGINS = frozenset({"search_fact"})


def is_historical_search_origin(origin) -> bool:
    return str(origin or "") in _HISTORICAL_SEARCH_ORIGINS


def _is_historical_search_row(row) -> bool:
    try:
        origin = row["origin"]
    except Exception:
        try:
            origin = row.get("origin")
        except Exception:
            origin = ""
    return is_historical_search_origin(origin)


_FACT_ORIGINS = ("chat_history", "search_fact", "youtube_content", "web_content",
                 "bot_direct_reply",
                 "voice_transcript",   # Epic 67: транскрипты voice/video_note
                 "video_transcript",   # Bugfix 04.09.2026 (Часть 1): TG-видео
                 "user_memory")        # Раунд 4 (T-713, 3.4.3): «запомни»-команды
_FACT_EXTRACT_MAX_CHARS = 8000      # tail текста, отправляемый экстрактору
_FACT_MAX_NAME_CHARS = 100
_FACT_MAX_PREDICATE_CHARS = 200
_FACT_MAX_CONTEXT_CHARS = 400

# F-15 (§4.3): жёсткий ретрай-промпт memorize — КОД-КОНСТАНТА (НЕ канон,
# НЕ PG, НЕ REGISTRY; каноны plans/docs/canon/ и prompts.extract_system_prompt
# НЕ меняются). Один дополнительный вызов ТОЛЬКО в fire-and-forget-ветке
# _memorize_facts_inner (крон _extract_and_save_graph НЕ ретраится).
# EVOL-006 (ревью-фикс): ретрай — это ОБЫЧНЫЙ путь восстановления после
# LLMError/timeout, поэтому он обязан нести тот же контракт класса/атрибуции,
# что и основной экстрактор. Иначе восстановленный ответ возвращался к форме
# «subject/predicate/object» без класса, `_validate_fact` дефолтил его в
# durable_fact, и разовая просьба («попросил нарисовать кота») снова попадала
# в личный пул с target_user. Старый формат без `kind` по-прежнему принимается
# (совместимость, дефолт durable_fact) — промпт лишь требует класс явно.
_FACT_RETRY_SYSTEM_PROMPT = (
    "Верни СТРОГО один JSON-массив объектов "
    "{\"subject\": …, \"subject_type\": …, \"predicate\": …, \"object\": …, "
    "\"object_type\": …, \"kind\": …, \"basis\": …}. "
    "Поле kind — ровно одно значение из списка: durable_fact, one_off_request, "
    "world_news, quote, hypothetical_character, temporary_event, "
    "communication_pattern. "
    "Разовая просьба или поручение — one_off_request, это не свойство человека. "
    "Новость, пересказ чужого поста, внешние сведения — world_news, а не факт "
    "автора сообщения. Чужие слова — quote. Выдуманный или описываемый "
    "персонаж — hypothetical_character. Событие с временной привязкой — "
    "temporary_event. Наблюдение о манере общения — communication_pattern "
    "с номерами сообщений в basis; без опоры такой факт не извлекай. Устойчивое "
    "или полезное для будущего контекста сведение о человеке либо сообществе — "
    "durable_fact. "
    "subject_type/object_type: user — реальный участник чата, world — внешний "
    "мир или источник, topic — тема или вещь, character — выдуманный персонаж. "
    "Никакого текста, пояснений, списков, кавычек-ёлочек и длинных тире. "
    "Нечего запомнить — верни []"
)

# F-15 (§4.1): R17-маска для raw-фрагмента в WARNING (значения секретов не
# логируются; цифры-идентификаторы uid/chat_id НЕ маскируются — иначе
# диагностика фактов была бы уничтожена).
_LLM_RAW_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{8,}", re.IGNORECASE),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"api[_-]?key[=:]\s*[^\s&\"]+", re.IGNORECASE),
    re.compile(r"\b[0-9a-fA-F]{40,}\b"),
)


def _mask_llm_raw(raw) -> str:
    """F-15 (§4.1): компактный фрагмент ответа LLM для логов (repr-обрезка
    500 симв., секрет-паттерны → <secret>, пробелы схлопнуты)."""
    text = str(raw)[:500]
    for pattern in _LLM_RAW_SECRET_PATTERNS:
        text = pattern.sub("<secret>", text)
    return " ".join(text.split())

# F8 (ADR-1019-7 D4): не-спамящая диагностика потерь фактов. Один WARNING на
# событие, rate-limit ≤60с на (chat_id, source_type); повторные — debug +
# агрегированный счётчик. dict модульный (единый event-loop).
_MEMORIZE_WARN_INTERVAL = 60.0
# D-06: модульные словари bounded — эвикция старейших ключей (иначе рост по
# (chat_id, source_type) на весь срок процесса).
_MEMORIZE_WARN_STATE_MAX = 512
# D-07: `None` = «ещё не логировали» — первое событие ВСЕГДА даёт WARNING,
# даже если uptime процесса < `_MEMORIZE_WARN_INTERVAL` (monotonic() ≈ 0).
_memorize_warn_state: dict[tuple[int, str], float | None] = {}
_memorize_lost_totals: dict[tuple[int, str], int] = {}
# S10.19-1 (ревью Батча A): валидный `[]` — не потеря, но и не тишина.
# Отдельные словари для rate-limited INFO + агрегата `empty_total`.
_memorize_empty_state: dict[tuple[int, str], float | None] = {}
_memorize_empty_totals: dict[tuple[int, str], int] = {}


def _evict_memorize_state() -> None:
    """D-06: bounded-очистка модульных словарей диагностики memorize.

    Эвикция старейших по вставке ключей (dict сохраняет порядок вставки) —
    страховка от неограниченного роста по (chat_id, source_type)."""
    for state in (_memorize_warn_state, _memorize_lost_totals,
                  _memorize_empty_state, _memorize_empty_totals):
        while len(state) > _MEMORIZE_WARN_STATE_MAX:
            state.pop(next(iter(state)))


def _memorize_reason(raw) -> str:
    """Причина потери: непустой невалидный ответ → not_json, пустой → empty."""
    return "empty" if not str(raw or "").strip() else "not_json"


def _log_memorize_lost(chat_id, source_type, status, reason, raw) -> None:
    """F8 (ADR-1019-7 D4): единый rate-limited WARNING о потере фактов.

    R17-safe: сырой ответ — только `_mask_llm_raw`; значения токенов/URL не
    попадают. Повторные сбои в окне 60с → debug с накопленным `lost_total`.
    D-06: словари bounded (эвикция старейших). D-07: `None`-сентинел — первое
    событие ВСЕГДА даёт WARNING (не подавляется малым uptime процесса)."""
    key = (chat_id, source_type)
    now = time.monotonic()
    total = _memorize_lost_totals.get(key, 0) + 1
    _memorize_lost_totals[key] = total
    last = _memorize_warn_state.get(key)
    suppress = last is not None and now - last < _MEMORIZE_WARN_INTERVAL
    if not suppress:
        _memorize_warn_state[key] = now
    _evict_memorize_state()
    if suppress:
        logger.debug(
            "graphrag memorize: facts lost (rate-limited) | chat_id=%s | "
            "source=%s | status=%s | reason=%s | lost_total=%d",
            chat_id, source_type, status, reason, total)
        return
    logger.warning(
        "graphrag memorize: facts lost | chat_id=%s | source=%s | status=%s "
        "| reason=%s | lost_total=%d | raw=%s",
        chat_id, source_type, status, reason, total, _mask_llm_raw(raw))


def _log_empty_valid(chat_id, source_type, *, label: str = "memorize") -> None:
    """S10.19-1 (ревью Батча A): валидный `[]` — rate-limited **INFO**.

    Раньше валидный пустой список логировался только на DEBUG → в journald
    (root=INFO) симптом «модель вернула пустой список» снова становился
    невидимым. Теперь первое событие на (chat_id, source_type) — INFO, повторы
    в окне 60с — DEBUG с накопленным `empty_total` (симметрично `lost_total`).
    R17-safe: значения/сырой ответ не логируются."""
    key = (chat_id, source_type)
    now = time.monotonic()
    total = _memorize_empty_totals.get(key, 0) + 1
    _memorize_empty_totals[key] = total
    last = _memorize_empty_state.get(key)
    suppress = last is not None and now - last < _MEMORIZE_WARN_INTERVAL
    if not suppress:
        _memorize_empty_state[key] = now
    _evict_memorize_state()
    if suppress:
        logger.debug(
            "graphrag %s: empty valid list (rate-limited) | chat_id=%s | "
            "source=%s | empty_total=%d", label, chat_id, source_type, total)
        return
    logger.info(
        "graphrag %s: empty valid list (no facts) | chat_id=%s | source=%s | "
        "empty_total=%d", label, chat_id, source_type, total)


_YOUTUBE_MEMORIZE_MAX_CHARS = 8000   # порог «огромных субтитров» (55.5)

_MEMORIZE_COMPRESS_PROMPT = (
    "ты — сжиматель длинного текста. верни сухие факты и тезисы исходного "
    "текста, отдельными строками, без нумерации, маркдауна и смайлов, не "
    "больше 20 строк. токсичность и оценки НЕ добавляй."
)

_EMBED_RETRY_ATTEMPTS = 3            # ретраи на ошибках embed (в т.ч. 403)
_EMBED_RETRY_BACKOFF = 1.0           # сон backoff_base * 2**n
_VEC_REACTIVATE_INTERVAL = 600.0     # re-probe не чаще раза в 10 мин
_BACKFILL_BATCH = 50                 # батч backfill
_BACKFILL_MAX_FACTS = 500            # потолок фактов за один вызов backfill
# F8 (E4/§28.19): каденция периодического backfill-probe БЕЗ read-трафика
# (maintenance tick зовёт `embed_recovery_tick`; re-probe vec + backlog).
_EMBED_BACKFILL_TICK_INTERVAL = 600.0
# P0 EMBED-503-FAILOVER: кэш допуска фактически обслужившей fallback-ноги
# (DB-резолвер существующего admission-гейта, не network). 60 c ограничивает
# overhead на серию фактов и быстро подхватывает новый durable-допуск.
_SERVING_ROUTE_TTL_S = 60.0


class _EmbedBatchState:
    """T-4878 (ASAP 4.4): состояние serviceability ОДНОГО logical fact batch.

    Первое доказанное control-plane state (`is_serviceability_error`) →
    `unavailable=True`: оставшиеся факты batch сохраняются text-only, без
    повторных network-попыток (≤1 embed-попытка на batch). Следующий
    logical batch создаёт новое состояние — serviceability recheck."""

    def __init__(self) -> None:
        self.unavailable = False
        self.state = ""
        self.quota_group = ""
        self.next_allowed_at = None
        self.text_only = 0
        self.dedup_skipped = 0

    def mark(self, exc: BaseException) -> None:
        self.unavailable = True
        self.state = type(exc).__name__
        self.quota_group = str(getattr(exc, "group_id", "") or "")
        self.next_allowed_at = getattr(exc, "next_allowed_at", None)


def _is_serviceability_error(exc: BaseException) -> bool:
    """Ленивый мост к control-plane предикату (импорт без циклов)."""
    try:
        from services.embedding_control_plane import is_serviceability_error
        return is_serviceability_error(exc)
    except Exception:      # pragma: no cover — защитная ветка
        return False


def _is_embed_code_defect(exc: BaseException) -> bool:
    """EVOL-010: детерминированная ошибка кода embed-пути
    (`EmbeddingCodeDefect`)? Ленивый импорт без циклов; fail-open → False
    (неизвестный класс не выдаётся за дефект кода)."""
    try:
        from services.embedding_control_plane import EmbeddingCodeDefect
        return isinstance(exc, EmbeddingCodeDefect)
    except Exception:      # pragma: no cover — защитная ветка
        return False


# ── MCA-17 (W1-C1, группа «Сводки и память»): события mca_events §17 ────────
# process_id → event_name: summary.window → SUMMARY_WINDOW_BUILD;
# facts.extract → FACTS_EXTRACT; embeddings.index → EMBED_API_FAILED /
# EMBED_API_DEFERRED. Единый транспорт mca-13 (`emit_mca_event`), второй
# эмиттер не вводится. Fail-open: контракт не рвёт поток. R17: наружу только
# id/числа/коды/счётчики — тексты сообщений/промптов не передаются.
_MCA_EVENT_COMPONENTS = {
    "SUMMARY_WINDOW_BUILD": "summary",
    "FACTS_EXTRACT": "facts",
    "EMBED_API_FAILED": "embeddings",
    "EMBED_API_DEFERRED": "embeddings",
}


def _emit_mca(event_name: str, outcome: str, *, level: str = "INFO",
              **fields) -> None:
    """Fail-open эмиссия события контракта §17 (REUSE mca-13)."""
    try:
        from services.mca_events import emit_mca_event
        emit_mca_event(event_name, outcome=outcome, level=level,
                       component=_MCA_EVENT_COMPONENTS.get(
                           event_name, "summary"),
                       **fields)
    except Exception:      # контракт не рвёт поток
        pass


# ── MEMORY-04 (C-3 §3.4): единая политика решений памяти ────────────────────
# ADD / ENRICH / CONFIRM / SUPERSEDE / CONTRADICT / NOOP — семантика решений
# СУЩЕСТВУЮЩЕГО пути записи (`_dedup_decide`), а не второй API: сходство
# вектора перестаёт быть доказательством и может только предложить кандидата
# на дедуп. Гейт OFF → прежний расчёт 64.1 (паритет).
DECISION_ADD = "add"
DECISION_ENRICH = "enrich"
DECISION_CONFIRM = "confirm"
DECISION_SUPERSEDE = "supersede"
DECISION_CONTRADICT = "contradict"
DECISION_NOOP = "noop"
#: Закрытый набор решений (MEM-04.4). Других кодов быть не может.
MEMORY_DECISIONS = frozenset({
    DECISION_ADD, DECISION_ENRICH, DECISION_CONFIRM, DECISION_SUPERSEDE,
    DECISION_CONTRADICT, DECISION_NOOP,
})
#: Событие-наблюдение «похожие факты» (не решение): id ближайшего кандидата.
DEDUPE_CANDIDATE_EVENT = "memory_dedupe_candidate"
#: Колонки `graph_facts`, которые ENRICH вправе заполнить, ТОЛЬКО если пусты.
_ENRICHABLE_COLUMNS = ("valid_from", "valid_to", "scope", "confidence_basis",
                       "memory_kind")


async def _memory_policy_enabled(chat_id: int | None = None) -> bool:
    """Effective гейт `MCA_MEMORY_MAINTENANCE_POLICY_ENABLED` (C-3 §3.4/§3.6).

    Единственный резолвер — `mca_gates.memory_maintenance_policy_enabled`
    (env AND `flags.memory_maintenance_policy_enabled`, chat override →
    global hot → default **OFF**). Гейт относится ТОЛЬКО к политике решений
    этого пути записи: ON → решения по смыслу утверждения; OFF → точный
    прежний расчёт `_dedup_decide` (включая cosine-полосы). Обслуживание
    памяти (`memory_maintenance`: слияние, lineage, review, диагностика
    дублей) от гейта не зависит и никогда не удаляет строки.
    Никогда не бросает (решение принимает гейт, здесь только вызов)."""
    from services import mca_gates
    return await mca_gates.memory_maintenance_policy_enabled(chat_id)


def _dedup_result(action: str, *, old=None, reason: str = "",
                  enrich: dict | None = None, targets=(),
                  candidate_id: int | None = None,
                  similarity: float | None = None) -> dict:
    """Единый формат решения политики (код — только из `MEMORY_DECISIONS`)."""
    if action not in MEMORY_DECISIONS:                 # pragma: no cover
        action = DECISION_ADD
    return {
        "action": action,
        "old_id": (old["id"] if old is not None else None),
        "old_text": (old["fact"] if old is not None else None),
        "reason": reason,
        "enrich": dict(enrich or {}),
        "targets": tuple(int(t) for t in targets),
        "candidate_id": candidate_id,
        "similarity": similarity,
    }


def _enrich_payload(row, meta) -> dict:
    """ENRICH-нагрузка: только метаданные, которых у кандидата НЕТ (NULL).

    Нет кандидата/метаданных → {} — ENRICH не применяется (ADD/CONFIRM)."""
    if row is None or not meta:
        return {}
    out: dict = {}
    for column in _ENRICHABLE_COLUMNS:
        value = meta.get(column) if isinstance(meta, dict) else None
        if value is None:
            continue
        if row.get(column) is None:
            out[column] = value
    return out


def _correction_plan(text, target_ids):
    """План поправки (REUSE `graphrag_provenance.plan_correction`): явное
    отрицание/исправление над текстом утверждения. None — гейт/функция
    недоступны (fail-open к обычному решению)."""
    try:
        from services.graphrag_provenance import plan_correction
        return plan_correction(message_text=text,
                               target_fact_ids=tuple(target_ids))
    except Exception:
        return None


def _value_changed(new_object, candidate_text, subject, predicate) -> bool:
    """«Другое значение» для SUPERSEDE (C-3 §3.4).

    Кандидат хранит только текст факта, поэтому его значение восстанавливается
    как остаток после `subject predicate `. Уточнение (одно значение содержит
    другое: «чай» → «чай с молоком») НЕ считается сменой значения — иначе
    уточнение молча закрывало бы верную запись."""
    text = str(candidate_text or "").strip()
    prefix = f"{subject} {predicate}"
    if not text.casefold().startswith(prefix.casefold()):
        return False
    rest = text[len(prefix):].strip()
    new_value = str(new_object or "").strip()
    if not rest or not new_value:
        return False
    rest_key, new_key = rest.casefold(), new_value.casefold()
    if rest_key == new_key:
        return False
    if rest_key in new_key or new_key in rest_key:
        return False
    return True


def _embed_fail_reason(exc: BaseException) -> str | None:
    """Класс исключения embed → код из словаря `mca_events.REASON_CODES`
    (неизвестное → None — честный unknown, не подмена)."""
    name = type(exc).__name__
    if name == "EmbeddingGroupCoolingDown":
        return "quota_group_cooling_down"
    # EVOL-010: честные подклассы (compat-иерархия EmbeddingBudgetExhausted)
    # маппятся ДО родителя — телеметрия больше не выдаёт transport-исчерпание
    # и отсутствие credential'ов за «исчерпанную квоту».
    if name == "EmbeddingRetriesExhausted":
        return "provider_unavailable"       # transport-попытки сгорели
    if name == "EmbeddingNoUsableCredential":
        return "provider_unconfigured"      # ключей нет / auth_failed
    if name == "EmbeddingCodeDefect":
        return "code_defect"                # whitelist EVOL-010 (mca_events)
    if name == "EmbeddingBudgetExhausted":
        return "budget_exceeded"
    if name == "EmbeddingConcurrencyBusy":
        return "queue_busy"
    if name in ("LLMQuotaError", "LLMBalanceError"):
        return "quota_exhausted"
    if name == "LLMRateLimitError":
        return "rate_limit"
    if name == "LLMTimeoutError":
        return "timeout"
    if isinstance(exc, LLMError):
        return "provider_unavailable"
    return None


# ── ASAP-4 (T-4406, spec §1 A.4): классы трафика для EmbeddingExecutor ──────
# P0 online query / P1 live write (дефолт контекста) / P2 repair+backfill /
# P3 full rebuild (ставится graphrag_rebuild на цикл батчей). Импорт
# ленивый/защитный: enum недоступен → None (контрол-плейн возьмёт дефолт).
try:
    from services.embedding_control_plane import Priority as _ECPriority
    _PRIO_QUERY = _ECPriority.P0_QUERY
    _PRIO_REPAIR = _ECPriority.P2_REPAIR
except Exception:      # pragma: no cover — модуль всегда в комплекте
    _PRIO_QUERY = None
    _PRIO_REPAIR = None

# Epic 60 (64.4, T-465): кэш эмбеддингов — ленивый last_used_at только если
# старше 60с (без write-per-read); LRU-cap и TTL — см. EMBED_CACHE_*.
_EMBED_TOUCH_SECONDS = 60.0
# Epic 60 (64.6, T-467): потолок head-текста в конспект-запрос (дефенсив,
# окно 500×2000 симв в один prompt не влезает).
_RUNNING_SUMMARY_HEAD_MAX_CHARS = 60000


# ═══════════════════════════════════════════════════════════════════════════
# UNIFIED-REPLY UR-12: условие обновления конспекта — по непокрытому
# диапазону/watermark, а не по магическому числу строк.
#
# `CHAT_CONTEXT_FILL_RATIO` перестаёт быть триггером (его доля строк окна —
# не заполнение окна модели). `CHAT_LEVEL2_MIN_RAW_COUNT` перестаёт быть
# порогом: широкий фон обновляется при РЕАЛЬНОМ приросте покрытого диапазона.
# `RUNNING_SUMMARY_TTL_MINUTES` — только TTL хранения, не «забывание»:
# актуальность определяется covered_to_ts/raw_count и новыми репликами.
# ═══════════════════════════════════════════════════════════════════════════

#: Сколько живых verbatim-реплик allocator гарантирует в рабочем контексте
#: (P1-пол `CHAT_FRESH_TAIL_MIN_MESSAGES`). Всё, что старше и не покрыто
#: конспектом, при следующем приросте вытесняется → кандидат на конспект.
RUNNING_SUMMARY_WORKING_WINDOW_DEFAULT = 20


def _working_window_messages() -> int:
    """Живой рабочий хвост (тот же P1-пол, что защищает allocator)."""
    try:
        from services.direct_context_composer import fresh_tail_min_messages
        return max(1, int(fresh_tail_min_messages()))
    except Exception:      # pragma: no cover - защитная ветка
        return RUNNING_SUMMARY_WORKING_WINDOW_DEFAULT


def _content_rows(rows) -> list:
    """Содержательные строки окна (пустые/без текста не считаются приростом)."""
    return [row for row in (rows or ()) if str(_row_text(row) or "").strip()]


def running_summary_decision(rows, *, watermark_ts: int = 0,
                             working_window_messages: int
                             = RUNNING_SUMMARY_WORKING_WINDOW_DEFAULT
                             ) -> dict:
    """Нужен ли пересбор конспекта (UR-12) — чистая функция.

    Принцип: конспект нужен, когда появились содержательные сообщения,
    которые иначе ВЫТЕСНЯЮТСЯ из рабочего контекста, то есть их больше, чем
    живой verbatim-хвост, и они не покрыты watermark'ом. Одинаковый диапазон
    (watermark не отстаёт) повторно не сжимается.

    Возврат: ``{"refresh": bool, "reason_code": str,
    "uncovered_messages": int, "uncovered_since_ts": int,
    "newest_ts": int}``.
    """
    content = _content_rows(rows)
    try:
        working = max(1, int(working_window_messages or 1))
    except (TypeError, ValueError):
        working = RUNNING_SUMMARY_WORKING_WINDOW_DEFAULT
    try:
        watermark = int(watermark_ts or 0)
    except (TypeError, ValueError):
        watermark = 0
    if not content:
        return {"refresh": False, "reason_code": "empty_window",
                "uncovered_messages": 0, "uncovered_since_ts": 0,
                "newest_ts": 0}
    newest_ts = 0
    for row in content:
        ts = _row_int_ts(row)
        if ts > newest_ts:
            newest_ts = ts
    uncovered = [row for row in content if _row_int_ts(row) > watermark]
    uncovered_since = _row_int_ts(uncovered[0]) if uncovered else 0
    if not uncovered:
        return {"refresh": False, "reason_code": "watermark_current",
                "uncovered_messages": 0, "uncovered_since_ts": 0,
                "newest_ts": newest_ts}
    if len(uncovered) <= working:
        return {"refresh": False, "reason_code": "fits_working_window",
                "uncovered_messages": len(uncovered),
                "uncovered_since_ts": uncovered_since, "newest_ts": newest_ts}
    return {"refresh": True, "reason_code": "displaced_by_new_messages",
            "uncovered_messages": len(uncovered),
            "uncovered_since_ts": uncovered_since, "newest_ts": newest_ts}


def _row_text(row) -> str:
    try:
        if isinstance(row, dict):
            return str(row.get("text") or "")
        return str(row["text"] or "")
    except Exception:
        return ""


def _row_int_ts(row) -> int:
    try:
        if isinstance(row, dict):
            value = row.get("timestamp")
        else:
            value = row["timestamp"]
        return int(value or 0)
    except Exception:
        return 0


def level2_advance_decision(prev_l1_row, *, covered_identity: dict | None,
                            existing: dict | None = None) -> dict:
    """Нужно ли обновить широкий фон L2 (UR-12) — чистая функция.

    Заменяет порог `CHAT_LEVEL2_MIN_RAW_COUNT`: обновление идёт по приросту
    ПОКРЫТОГО ДИАПАЗОНА (watermark `window_end_ts`), а не по числу строк.
    Точный повтор/устаревший диапазон работу не создаёт; легаси-гард по
    `msg_count_highwater` остаётся только при отсутствии durable-версии
    источника.

    ``covered_identity`` — сохранённая версия источника L2
    (``{"window_end_ts": int, "raw_count": int}``) или None.
    """
    summary_text = ""
    try:
        summary_text = str(prev_l1_row["summary"] or "")
    except Exception:
        summary_text = ""
    try:
        prev_end = int(prev_l1_row["window_end_ts"] or 0)
    except Exception:
        prev_end = 0
    try:
        prev_raw = int(prev_l1_row["raw_count"] or 0)
    except Exception:
        prev_raw = 0
    if not summary_text.strip():
        return {"build": False, "reason_code": "no_source_summary"}
    if covered_identity is not None:
        try:
            covered_end = int(covered_identity.get("window_end_ts") or 0)
        except (TypeError, ValueError):
            covered_end = 0
        if prev_end and covered_end and prev_end <= covered_end:
            return {"build": False, "reason_code": "range_already_covered"}
        if not prev_end and not covered_end:
            # Секундной точности нет ни там, ни там — работа не начинается
            # «по догадке»: сначала должен появиться реальный watermark.
            return {"build": False, "reason_code": "no_watermark"}
        return {"build": True, "reason_code": "uncovered_range_advanced"}
    # Легаси (версии нет): прежний гард по счётчику — чтобы не пересобирать
    # неизменившееся, пока новый код не записал identity.
    if existing is not None:
        try:
            highwater = int(existing["msg_count_highwater"] or 0)
        except Exception:
            highwater = 0
        if highwater >= prev_raw:
            return {"build": False, "reason_code": "legacy_highwater_current"}
    return {"build": True, "reason_code": "legacy_first_build"}


async def summary_coverage(db, chat_id: int, *, now_ts: int | None = None,
                           newest_ts: int = 0) -> dict:
    """Что покрыто конспектом (UR-12): «охвачено сообщений/до какой даты».

    Возвращает честный статус для UI/инспектора вместо «бот забыл через час»:
    ``{"text","covered_to_ts","raw_count","new_since_ts","level","ttl_expires_at",
    "stale_by_watermark"}``. TTL показывается как срок записи, а не как
    забывание; истёкший TTL не удаляет и не делает конспект свежим."""
    out = {"text": "", "covered_to_ts": 0, "raw_count": 0, "new_since_ts": 0,
           "level": 0, "ttl_expires_at": 0, "stale_by_watermark": False,
           "present": False}
    if db is None:
        return out
    moment = float(now_ts if now_ts is not None else time.time())
    try:
        row = await db.get_running_summary(chat_id, moment)
    except Exception:
        row = None
    if row is None:
        return out
    try:
        covered_to = int(row["window_end_ts"] or 0)
        raw_count = int(row["raw_count"] or 0)
        ttl = int(row["expires_at"] or 0)
    except Exception:
        covered_to, raw_count, ttl = 0, 0, 0
    out.update({
        "text": str(row["summary"] or ""), "covered_to_ts": covered_to,
        "raw_count": raw_count, "level": 1, "ttl_expires_at": ttl,
        "present": bool(str(row["summary"] or "").strip()),
    })
    if newest_ts and covered_to and int(newest_ts) > covered_to:
        out["new_since_ts"] = int(newest_ts) - covered_to
        out["stale_by_watermark"] = True
    return out


# MCA-07 (T-3847, ADR-1027-7 D4): версия ПРЕДОБРАБОТКИ текста перед embed.
# Меняется, если меняется нормализация (сейчас casefold+strip); входит в
# identity-fingerprint (cache key = текст + provider/model/dims/preproc+endpoint).
EMBEDDING_PREPROCESSING_VERSION = "casefold-strip-v1"


def _endpoint_fingerprint(base_url=None) -> str:
    """Fingerprint endpoint embeddings (D4). Пустой URL → "" (не учитывается)."""
    url = base_url if base_url is not None else hot.get(
        "models.embedding_base_url", getattr(settings, "EMBEDDING_BASE_URL", ""))
    url = str(url or "").strip()
    if not url:
        return ""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def _embedding_provider(base_url=None) -> str:
    """Provider-identity по host эмбеддинг-endpoint (для identity-хэша)."""
    url = base_url if base_url is not None else hot.get(
        "models.embedding_base_url", getattr(settings, "EMBEDDING_BASE_URL", ""))
    try:
        from urllib.parse import urlsplit
        host = urlsplit(str(url or "")).hostname
        return host or "openai-compatible"
    except Exception:      # pragma: no cover - защитная ветка
        return "openai-compatible"


def embedding_identity_fingerprint(*, provider=None, model=None, dims=None,
                                   preprocessing_version=None,
                                   endpoint_fingerprint=None) -> str:
    """identity_fingerprint = sha256(provider|model|dims|preproc|endpoint) (D4).

    ``endpoint_fingerprint`` включается при непустом значении (консервативно:
    over-invalidation безопаснее under-invalidation; один dimension НЕ
    доказывает совместимость — A06)."""
    prov = provider if provider is not None else _embedding_provider()
    mod = model if model is not None else hot.get(
        "models.embedding_model_name",
        getattr(settings, "EMBEDDING_MODEL_NAME", ""))
    dm = dims if dims is not None else hot.get(
        "models.embedding_dim", getattr(settings, "EMBEDDING_DIM", 0))
    prep = (preprocessing_version if preprocessing_version is not None
            else EMBEDDING_PREPROCESSING_VERSION)
    ep = (endpoint_fingerprint if endpoint_fingerprint is not None
          else _endpoint_fingerprint())
    material = "\x1f".join([str(prov), str(mod), str(dm), str(prep), str(ep)])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _embed_cache_key(text: str, *, identity_fingerprint: str | None = None) -> str:
    """64.4 / MCA-07 D4: канон-ключ embedding_cache.

    Legacy (``identity_fingerprint=None``) = SHA-256(casefold + strip) — байт-
    в-байт прежний ключ (паритет baseline). Типизированный =
    H(identity_fingerprint \\x00 casefold(strip(text)))."""
    base = str(text).casefold().strip()
    material = (str(identity_fingerprint) + "\x00" + base
                if identity_fingerprint else base)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


# ── Epic 60 Фаза D (66.1/66.3/66.8, T-479/T-481/T-486) ─────────

def _clamp_weight(value: float) -> float:
    """66.1: вес 0..1; значения вне диапазона клампятся с WARNING."""
    w = float(value)
    if not 0.0 <= w <= 1.0:
        logger.warning("graphrag weight %s outside [0,1] — clamped (66.1)", w)
        return min(1.0, max(0.0, w))
    return w


def _origin_weight(source_type: str, *, bot_weight: float | None = None) -> float:
    """66.1 (T-479): начальный вес по origin. chat_history 0.5 (канон);
    bot_direct_reply — GRAPH_FACT_WEIGHT_DIRECT (личная просьба важнее фона);
    архивные (search_fact/youtube_content/web_content) — GRAPH_FACT_WEIGHT_ARCHIVE.
    user_memory (раунд 4, T-713): явная команда «запомни» — вес 1.0 (максимум).
    bot_self_reply (раунд 10.14, F1, ADR-1014-2 D3): собственные слова бота —
    GRAPH_FACT_WEIGHT_BOT (дефолт 0.2, ниже пользовательских 0.7).

    `bot_weight` (H3-фикс): резолвнутый per-chat `limits.graph_fact_weight_bot`
    (async-точка — `memorize_self_reply`/`_memorize_facts_inner`). None →
    глобальный hot.get (sync-совместимость)."""
    if source_type == "bot_direct_reply":
        return _clamp_weight(hot.get("limits.graph_fact_weight_direct", settings.GRAPH_FACT_WEIGHT_DIRECT))
    if source_type == "bot_self_reply":
        if bot_weight is None:
            bot_weight = hot.get(
                "limits.graph_fact_weight_bot", settings.GRAPH_FACT_WEIGHT_BOT)
        return _clamp_weight(bot_weight)
    if source_type == "chat_history":
        return 0.5
    if source_type == "user_memory":
        return 1.0
    return _clamp_weight(hot.get("limits.graph_fact_weight_archive", settings.GRAPH_FACT_WEIGHT_ARCHIVE))


def _importance_factor(importance) -> float:
    """B4-1 (F5, ADR-1018-5 D7): ограниченный множитель важности в RAG-ранге.

    imp∈[1,10] → factor = 0.5 + 0.05·imp ∈ [0.55, 1.0]. Множитель монотонный
    и ограниченный: одинаковые importance → одинаковый factor (относительное
    ранжирование по weight/cosine НЕ ломается), но мета-факт (imp=1) при прочих
    равных детерминированно уступает важному факту (imp≥8). Отсутствующая/
    нечисловая importance → 5 (нейтральный factor 0.75)."""
    try:
        imp = int(importance)
    except (TypeError, ValueError):
        imp = 5
    imp = max(1, min(10, imp))
    return 0.5 + 0.05 * imp


def _row_importance(row) -> int:
    """importance RAG-строки; нет колонки (мок/старый SELECT) → 5 (нейтр.)."""
    try:
        return int(row["importance"])
    except (KeyError, IndexError, TypeError, ValueError):
        return 5


# ── P0-HA RELEVANCE (source-2026-10-29.md §10/§11) ─────────────────────────
# §10: собственные пересказы бота — НЕ независимое доказательство значимости
# события. Provenance-механизм по origin-колонке («факт порожден выходом
# бота»), НЕ список тем/имён; память не удаляется и не обнуляется.
_BOT_GENERATED_ORIGINS = frozenset({"bot_self_reply", "bot_direct_reply"})

# ── P0-квота (неразрушающее вытеснение) ────────────────────────────────────
# Квота НЕ удаляет историю: жертва переводится в status='archived_fact'
# (`DatabaseService.archive_graph_fact_for_quota`). Живые пути чтения (KNN,
# dedup/merge/review/контекст) видят только live-статусы — обычная выдача
# архивный факт не возвращает; историческое копание (include_archived=True)
# видит его с сохранённым provenance.
_LIVE_FACT_STATUSES = ("confirmed", "archived_belief")
_ARCHIVAL_FACT_STATUSES = ("confirmed", "archived_belief", "archived_fact")


def _fact_statuses(include_archived: bool) -> tuple:
    """Статусы graph_facts, допустимые в выдаче: обычная — live-набор,
    archival=True (историческое копание) — + неразрушающе вытесненные
    квотой факты ('archived_fact')."""
    return _ARCHIVAL_FACT_STATUSES if include_archived else _LIVE_FACT_STATUSES


# ═══════════════════════════════════════════════════════════════════════════
# VMQ-MEM-TIME (§1–§4, уточнение владельца 10.11.2026): политика временнóго
# охвата. Три РАЗДЕЛЬНЫХ свойства факта, ни одно из которых не подменяет
# другое:
#   * H (историческая значимость) = cosine(query, факт) × важность.
#     Возраст и статус в H НЕ входят: старый факт не становится «незначимым».
#   * R (фактическая достоверность) = вес × provenance. `archived_fact`
#     (вытеснение квотой) НЕ понижает R: квота — не ложность, не
#     неподтверждённость и не устаревание.
#   * V (актуальность сейчас) = булев `status='confirmed' AND (expires_at пуст
#     OR expires_at > now)`. V НЕ множитель H: он выбирает политику, служит
#     tie-window и as-of пометкой («актуально / архив, год»).
# Квота активных фактов остаётся ОПЕРАТИВНЫМ набором, а не границей доступной
# истории: при `historical|auto` в пул входят и вытесненные квотой факты.
# Никаких списков слов/регулярок года здесь нет — политику задаёт L1.
MEMORY_POLICIES = ("operative", "historical", "auto")
_HISTORICAL_POLICIES = frozenset({"historical", "auto"})
#: Окно неразличимости (§3): при |Δ(H×R)| меньше окна предпочитается
#: действующий сегодня факт. Это tie-break, а не штраф значимости.
_POLICY_TIE_WINDOW = 0.05
#: Соответствие provenance-класса (существующий `graphrag_provenance`)
#: множителю R. Статус строки в нём НЕ участвует (см. R выше).
_PROVENANCE_RELIABILITY = {
    "confident": 1.0,
    "tentative": 0.85,
    "legacy_unverified": 0.7,
}


def _memory_policy(value) -> str:
    """Политика из закрытого набора (§2); мусор/отсутствие → `auto`."""
    candidate = str(value or "").strip().lower()
    return candidate if candidate in MEMORY_POLICIES else "auto"


def _row_val(row, key: str, default=None):
    """Поле строки graph_facts (dict/sqlite3.Row/двойник) без исключений."""
    try:
        if isinstance(row, dict):
            return row.get(key, default)
        return row[key]
    except Exception:
        return default


def _fact_valid_now(row, now: int) -> bool:
    """V (§1): факт подтверждён И не истёк на момент `now`."""
    if str(_row_val(row, "status") or "") != "confirmed":
        return False
    expires_at = _row_val(row, "expires_at")
    if expires_at in (None, ""):
        return True
    try:
        return int(expires_at) > int(now)
    except (TypeError, ValueError):
        return True


def _reliability_factor(row) -> float:
    """R-компонент provenance (§1). `archived_fact`/`expired` его НЕ понижают."""
    try:
        from services import graphrag_provenance as _prov
        origin_class = _prov.classify_fact_provenance(row)
    except Exception:
        return _PROVENANCE_RELIABILITY["legacy_unverified"]
    return float(_PROVENANCE_RELIABILITY.get(
        str(origin_class or ""), _PROVENANCE_RELIABILITY["legacy_unverified"]))


def _significance(cosine, row) -> float:
    """H (§1): смысловая значимость факта для запроса. Возраста/статуса нет."""
    try:
        value = float(cosine)
    except (TypeError, ValueError):
        value = 0.0
    return value * _importance_factor(_row_importance(row))


def _policy_score(significance: float, row, now: int, policy: str) -> float:
    """score = H × R (§3). Для `operative` H×R не используется — там
    действует прежняя формула (вызывающий сохраняет её байт-в-байт)."""
    weight = _effective_weight(_row_val(row, "weight"),
                               _row_val(row, "last_confirmed_at"), now,
                               policy=policy)
    return float(significance) * float(weight) * _reliability_factor(row)


def _policy_order(entries: list) -> list:
    """Порядок исторической/автоматической политики (§3).

    Основной ключ — H×R. Затем ОДНА стабильная проходка снизу вверх: в
    пределах окна неразличимости действующий (V=1) поднимается выше
    исторического. Это tie-window, а не штраф значимости: за пределами окна
    порядок остаётся смысловым, а сравнение не становится нетранзитивным.
    """
    ordered = sorted(entries,
                     key=lambda entry: float(entry.get("score") or 0.0),
                     reverse=True)
    for pos in range(len(ordered) - 1, 0, -1):
        below, above = ordered[pos], ordered[pos - 1]
        if not bool(below.get("valid")) or bool(above.get("valid")):
            continue
        delta = abs(float(above.get("score") or 0.0)
                    - float(below.get("score") or 0.0))
        if delta < _POLICY_TIE_WINDOW:
            ordered[pos - 1], ordered[pos] = below, above
    return ordered


def _apply_policy_guarantees(chosen: list, ordered: list, slots: int,
                             policy: str) -> list:
    """Гарантии/страховки политики на ИТОГОВОМ составе (§4).

    TIME-03 natural memory (контракт 2026-11-20 §4.3): обязательной доли
    исторических (V=0) записей больше НЕТ. `historical` — это охват, а не
    квота «старое обязано присутствовать»: состав определяется H×R и
    tie-window валидности, поэтому `chosen` возвращается как есть.

    `auto` сохраняет ТОЛЬКО временный потолок `HIST_MAX_SHARE` для V=0 —
    защиту текущего состояния (валидность, не календарь). Это не требование
    TIME-03 и не квота старого: потолок снимается, когда адресный S4-probe
    докажет, что без него текущее состояние не подменяется.
    """
    policy = _memory_policy(policy)
    limit = max(1, int(slots or 1))
    chosen = [fid for fid in (chosen or ())]
    if policy == "operative" or not ordered:
        return chosen[:limit]
    valid_by_fid = {entry["fid"]: bool(entry.get("valid"))
                    for entry in ordered}
    if policy == "historical":
        return chosen[:limit]
    share = float(hot.get("limits.graph_hist_max_share",
                          settings.GRAPH_HIST_MAX_SHARE) or 0.0)
    cap = max(0, min(limit, int(limit * share)))
    historic = [fid for fid in chosen if not valid_by_fid.get(fid, True)]
    if len(historic) > cap:
        drop = set(historic[cap:])
        backfill = [entry["fid"] for entry in ordered
                    if entry.get("valid") and entry["fid"] not in chosen]
        chosen = [fid for fid in chosen if fid not in drop]
        for fid in backfill:
            if len(chosen) >= limit:
                break
            chosen.append(fid)
    return chosen[:limit]


def _select_by_policy(ordered: list, slots: int, policy: str) -> list:
    """Срез политики: порядок `ordered` + гарантии/страховки (§4)."""
    limit = max(0, int(slots))
    ordered = list(ordered or ())
    if limit <= 0 or not ordered:
        return []
    head = [entry["fid"] for entry in ordered[:limit]]
    return _apply_policy_guarantees(head, ordered, limit, policy)


# §11 «Повторяемость уже использованного воспоминания»: bounded-штраф
# релевантности факту, недавно ПОДАВАВШЕМУСЯ в контекст ответов. Не удаление
# и не обнуление: потолок штрафа сопоставим с существующими expired/belief-
# пенальти; сильное смысловое совпадение (явный вопрос о старом событии)
# по-прежнему находит факт (H24). Правка ревью #2: штраф применяется
# ПОСЛЕ отбора выдачи (состав доставки определяет базовый penalty-free
# ранг) и влияет только на ПОРЯДОК уже отобранных фактов — никогда на
# их СОСТАВ. Process-local, R17: только id/счётчики.
_RAG_USAGE_WINDOW_SEC = 6 * 3600     # «недавно» — окно с последней подачи
_RAG_USAGE_PENALTY_STEP = 0.05       # за одну недавнюю подачу
_RAG_USAGE_PENALTY_CAP = 0.30        # жёсткий потолок штрафа (bounded)
_RAG_USAGE_MAX_CHATS = 64            # вытеснение в process-local кэше
_RAG_USAGE_MAX_PER_CHAT = 512


def _effective_weight(weight, confirmed_at, now: int, *,
                      policy: str = "operative") -> float:
    """66.3 (T-481): w_eff = weight × 0.5^(Δдней/half_life) от last_confirmed_at;
    floor GRAPH_TIME_DECAY_FLOOR. Decay — ТОЛЬКО множитель ранга при чтении
    (ничего не удаляется). Выключатель → weight как есть.

    VMQ-MEM-TIME (§1/§3, уточнение владельца 10.11.2026): полураспад и пол —
    ТОЛЬКО оперативная политика («что действует сейчас»).

    TIME-03 natural memory (контракт 2026-11-20 §4.3): в `historical`/`auto`
    возраст НЕ ранжирует вовсе — freshness-множитель (прежний ≤5 % tie-break)
    удалён. Валидность (V) остаётся tie-window и меткой, но не бустом
    свежести; «старое» не проигрывает «новому» только по дате. `operative` —
    байт-в-байт прежняя формула.
    """
    if _memory_policy(policy) == "operative":
        if not hot.get("flags.graph_time_decay_enabled", settings.GRAPH_TIME_DECAY_ENABLED):
            return float(weight or 0.5)
        if confirmed_at is None:
            confirmed_at = now
        days = max(0.0, (now - confirmed_at) / 86400.0)
        # N2: half_life в знаменателе — 0/NULL не даёт ZeroDivisionError (max 1)
        half_life = max(1.0, hot.get(
            "limits.graph_time_decay_half_life_days",
            settings.GRAPH_TIME_DECAY_HALF_LIFE_DAYS) or 1.0)
        w_eff = float(weight or 0.5) * (0.5 ** (days / half_life))
        # N4: floor — or 0 по смыслу (пол не может быть None)
        return max(hot.get("limits.graph_time_decay_floor",
                           settings.GRAPH_TIME_DECAY_FLOOR) or 0.0, w_eff)
    return float(weight or 0.5)


def _cosine(a, b) -> float:
    """Чистая cosine-сходство двух float-векторов (без numpy — R60-34)."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for x, y in zip(a, b):
        dot += x * y
        norm_a += x * x
        norm_b += y * y
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def _mmr_select(sims: list, limit: int, lam: float) -> list:
    """66.8 (T-486): жадный MMR. sims: [(item, rel, vector), ...] — rel =
    cosine(query, item) × w_eff (вес+затухание 66.1/66.3), vector — float-вектор
    факта для диверсификации. score = λ·rel − (1−λ)·max_sim(item, выбранные).
    Сначала самый релевантный, затем argmax по остатку. Сложность O(k×fetch_k)."""
    if len(sims) <= limit:
        return [item for item, _, _ in sims]
    remaining = list(sims)
    first = max(remaining, key=lambda s: s[1])
    selected = [first]
    remaining.remove(first)
    while len(selected) < limit and remaining:
        def score(candidate):
            if candidate[2] is None:
                diversity = 0.0
            else:
                others = [chosen[2] for chosen in selected if chosen[2] is not None]
                diversity = (max(_cosine(candidate[2], vec) for vec in others)
                             if others else 0.0)
            return lam * candidate[1] - (1.0 - lam) * diversity
        best = max(remaining, key=score)
        selected.append(best)
        remaining.remove(best)
    return [item for item, _, _ in selected]


#: P0-DREAM-LOOP-BLOCK (2026-11-28): жадный MMR/`_cosine` — чистый CPU на
#: float-векторах. Исполняется в отдельном потоке, чтобы event loop (HTTP,
#: Telegram, планировщик) не замирал на минуты; бюджет — честная граница, после
#: которой возвращается детерминированный частичный top-by-rel с пометкой.
#: 5 c — существенно больше штатного отбора, но не «минуты» инцидента.
_MMR_SELECT_TIMEOUT_SECONDS = 5.0


async def _mmr_select_offloop(sims: list, limit: int, lam: float, *,
                              stats: dict | None = None,
                              timeout: float | None = None) -> list:
    """`_mmr_select` вне event loop (executor) с честным бюджетом времени.

    Возвращает РОВНО тот же набор и порядок, что и синхронный `_mmr_select`
    (тот же код в потоке). Если бюджет исчерпан — отбор не продолжается в
    ожидании: возвращается детерминированный частичный результат (top-by-rel,
    прежний non-MMR порядок) и явная пометка `stats["mmr_budget_exhausted"]`
    + WARNING. Тексты фактов в лог не попадают (только числа)."""
    budget = (_MMR_SELECT_TIMEOUT_SECONDS if timeout is None
              else float(timeout))
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_mmr_select, sims, limit, lam),
            timeout=budget)
    except (asyncio.TimeoutError, TimeoutError):
        logger.warning(
            "graphrag RAG: MMR budget exhausted — partial by relevance | "
            "candidates=%d | limit=%d | budget_s=%.2f",
            len(sims), int(limit), budget)
        if stats is not None:
            stats["mmr_budget_exhausted"] = 1
        return [item for item, _rel, _vec in
                sorted(sims, key=lambda s: s[1], reverse=True)[:int(limit)]]

_RAG_PREFIXES = {
    "search_fact": "[Из прошлого поиска, не перепроверено]: ",
    "youtube_content": "[Из видео, которое кидали ранее]: ",
    "web_content": "[Из статьи]: ",
}

# Раунд 8 (F3/T-809, spec §3.F3.1): origin-метки direct-рендера RAG — рядом
# с _RAG_PREFIXES (легаси), значения _RAG_PREFIXES НЕ меняются. Формат строки
# direct: "[{label}] {date_prefix}{текст}"; неизвестный origin — сам origin.
_ORIGIN_LABELS = {
    "chat_history": "чат",
    "bot_direct_reply": "личный диалог",
    "search_fact": "поиск (не перепроверено)",
    "youtube_content": "видео",
    "web_content": "статья",
    "voice_transcript": "голосовое",
    "video_transcript": "видео",
    "user_memory": "запомнено",
    "history_import": "история",
    "derived_belief": "убеждение",
    # Раунд 10.14 (F1, ADR-1014-2 D7): честная метка self-фактов в RAG
    # (требование ТЗ §1: «жёсткий тег [Источник: Я сам (Бот)]»).
    "bot_self_reply": "Источник: Я сам (Бот)",
}

# Раунд 10.14 (F1, ADR-1014-2 D5): анти-эхо-инструкция при подаче своих
# ПРОШЛЫХ слов в контекст — динамический блок (НЕ PG-канон, добавляется
# первой строкой внутрь <RAG_Memory> только когда среди фактов есть self).
_SELF_ECHO_INSTRUCTION = (
    "Ниже — твои ПРОШЛЫЕ слова. Относись к ним критически: "
    "ты мог шутить, отыгрывать роль или ошибаться."
)

# Раунд 8 (F4/T-810): промпт LLM-реранка RAG-фактов direct — НЕ канон, вне PG.
# ASAP-3.2 (§10–§12, T-4193, ADR-1028-5 D3): typed contract — строгий JSON
# `{"selected":[номера]}` / `{"selected":[]}`; legacy numeric-ответ принимается
# robust-парсером (детерминированный repair: fences/короткий префикс — §11),
# второй LLM-вызов ради formatting НЕ делается.
_CHAT_RAG_RERANK_SYSTEM_PROMPT = (
    "Ты — фильтр фактов памяти для ответа в чате. Тебе даны запрос и "
    "нумерованный список фактов. Верни СТРОГО один JSON-объект и ничего "
    "кроме него: {\"selected\":[номера]} — номера реально релевантных "
    "запросу фактов в порядке убывания релевантности. Если релевантных "
    "нет — верни {\"selected\":[]}. Никаких пояснений."
)

# ── ASAP-3.2 (§12, T-4193): observability reranker (process-local, R17-safe)
_RERANK_STATS: dict[str, int] = {"ok": 0, "empty": 0, "invalid": 0,
                                 "timeout": 0, "error": 0, "total": 0}
_RERANK_LAST: dict[str, object] = {}


def rerank_metrics_snapshot() -> dict[str, int]:
    """Снимок счётчиков reranker (§12/§88; числа без контента)."""
    return dict(_RERANK_STATS)


def rerank_invalid_rate() -> float | None:
    """`rerank_invalid_rate` (§12): invalid / total; None — вызовов не было.

    После deploy высокий invalid rate = regression, НЕ expected normal state
    (§61). timeout/error считаются отдельно (не смешиваются с invalid)."""
    total = _RERANK_STATS["total"]
    if total <= 0:
        return None
    return _RERANK_STATS["invalid"] / float(total)


def _record_rerank_outcome(kind: str, **last) -> None:
    """Инкремент счётчика исхода reranker (+ last-call детали для диагностики)."""
    if kind in _RERANK_STATS:
        _RERANK_STATS[kind] += 1
    _RERANK_STATS["total"] += 1
    _RERANK_LAST.clear()
    _RERANK_LAST.update(last)


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)
_NUM_RE = re.compile(r"\d+")


def _ints_from_selected(items) -> list[int]:
    out: list[int] = []
    if not isinstance(items, (list, tuple)):
        return out
    for item in items:
        try:
            value = int(item)
        except (TypeError, ValueError):
            continue
        out.append(value)
    return out


def _json_probes(text: str) -> list[tuple[str, str]]:
    """Детерминированные локальные repair-пробы (§11: fences/короткий
    префикс допустим; второй LLM-вызов НЕ делается)."""
    probes: list[tuple[str, str]] = [("json", text)]
    for fence in _JSON_FENCE_RE.findall(text):
        probe = fence.strip()
        if probe:
            probes.append(("json_fenced", probe))
    brace_l, brace_r = text.find("{"), text.rfind("}")
    if 0 <= brace_l < brace_r:
        probes.append(("json_substring", text[brace_l:brace_r + 1]))
    bracket_l, bracket_r = text.find("["), text.rfind("]")
    if 0 <= bracket_l < bracket_r:
        probes.append(("json_substring", text[bracket_l:bracket_r + 1]))
    return probes


def parse_rerank_selected(raw) -> tuple[str, tuple[int, ...], str]:
    """Robust-парсер ответа reranker (T-4193, §10–§12).

    Возвращает ``(kind, numbers, response_mode)``:
      * kind: ``ok`` (есть числа — range валидирует `select_by_rerank`:
        вне диапазона → invalid → bounded fallback), ``empty`` (**явный**
        пустой выбор модели: `{"selected":[]}`, `[]`), ``empty_response``
        (пустой/blank ОТВЕТ провайдера — это сбой, а не решение),
        ``invalid`` (НЕпустой ответ без корректных номеров — §10);
      * response_mode: ``json | json_fenced | json_substring | numeric |
        prose | none`` (observability §12; raw-текст НЕ логируется).

    Семантика §10/якоря F4: ``invalid`` ⇔ ответ НЕпустой и из него не
    удалось получить корректные candidate numbers; «0» — непустой ответ с
    некорректным (вне диапазона) номером → invalid → bounded fallback
    (прод-наблюдение §10). **P0C-INT R3** (`probes_final5-rerun.md` §8):
    раньше пустая строка от провайдера тоже считалась «валидным пустым
    выбором» и молча обнуляла RAG-блок — теперь это отдельный ``empty_response``
    → bounded fallback с `fallback=true`, чтобы сбой не выдавался за
    осознанную отбраковку. Acceptance ТОЛЬКО in-range candidate IDs."""
    text = str(raw or "").strip()
    if not text:
        return "empty_response", (), "none"
    for mode, probe in _json_probes(text):
        try:
            data = json.loads(probe)
        except Exception:
            continue
        if isinstance(data, dict) and "selected" in data:
            nums = _ints_from_selected(data.get("selected"))
            if not nums:
                return "empty", (), mode
            return "ok", tuple(dict.fromkeys(nums)), mode
        if isinstance(data, list):
            nums = _ints_from_selected(data)
            if not nums:
                return "empty", (), mode
            return "ok", tuple(dict.fromkeys(nums)), mode
    nums = list(dict.fromkeys(
        int(t) for t in _NUM_RE.findall(text)))
    if nums:
        return "ok", tuple(nums), "numeric"
    return "invalid", (), "prose"


def _llm_identity(llm) -> tuple[str, str]:
    """(provider, model) для observability reranker (R17-safe, defensive)."""
    model = str(getattr(llm, "_chat_model", "") or "")[:60]
    provider = ""
    try:
        from services.llm_client import _provider_host
        provider = str(_provider_host(
            getattr(llm, "_base_url", "") or ""))[:60]
    except Exception:
        provider = ""
    return provider, model


# ── GraphRAG (Epic 26, Section 35) ──────────────────────────────

_GRAPH_EXTRACT_MAX_CHARS = 8000      # tail of the batch text sent to extraction (Q5)
_GRAPH_MAX_NAME_CHARS = 100          # cap for subject/object entity names (35.4)
_GRAPH_MAX_RELATION_CHARS = 200      # cap for the predicate (35.4)

# ── F1 / ADR-1024-6: метрика «батч graph-extract отброшен» (без DDL) ──
# In-process счётчик (сбрасывается рестартом — приемлемо, деградация остаётся
# видимой в логах). Читается через `graph_extract_dropped_total()`.
_GRAPH_DROPPED_TOTAL = 0


def graph_extract_dropped_total() -> int:
    """F1: сколько батчей графа явно отброшено (см. ``log_dropped``)."""
    return _GRAPH_DROPPED_TOTAL


def _count_graph_dropped() -> int:
    """F1: инкремент метрики отброшенных батчей → новое значение."""
    global _GRAPH_DROPPED_TOTAL
    _GRAPH_DROPPED_TOTAL += 1
    return _GRAPH_DROPPED_TOTAL


def _env_graph_int(name: str, default: int, minimum: int = 1) -> int:
    """Читает env-only ClassVar настроек graph-extract (fail-safe default)."""
    try:
        value = int(getattr(settings, name, default))
    except Exception:  # pragma: no cover — конфиг не должен ронять экстракцию
        value = default
    return max(minimum, value)


def _env_graph_float(name: str, default: float) -> float:
    try:
        return float(getattr(settings, name, default))
    except Exception:  # pragma: no cover
        return default


def _graph_retry_enabled() -> bool:
    """Kill-switch (default ON): OFF → прежний одиночный вызов generate()."""
    return bool(getattr(settings, "GRAPH_EXTRACT_RETRY_ENABLED", True))


def _graph_split_chunks(tail: str) -> list[str]:
    """F1: хвост батча → окна ≤ CHUNK_CHARS, не более MAX_CHUNKS."""
    chunk = _env_graph_int("GRAPH_EXTRACT_CHUNK_CHARS", 4000)
    max_chunks = _env_graph_int("GRAPH_EXTRACT_MAX_CHUNKS", 3)
    limit = min(len(tail), chunk * max_chunks)
    return [tail[i:i + chunk] for i in range(0, limit, chunk)]


def _graph_max_triplets() -> int:
    """F1/R1024F1-03: батч-кап триплетов (тот же резолв, что в parse_triplets).

    ``parse_triplets`` режет ≤N на КАЖДЫЙ чанк; при 2 чанках на батч писало бы
    до 2N. После агрегации применяем единый батч-кап. ``0`` → кап выключен
    (совместимо с ``or 0`` в parse_triplets)."""
    try:
        return int(hot.get("limits.graph_extract_max_triplets",
                           settings.GRAPH_EXTRACT_MAX_TRIPLETS) or 0)
    except Exception:  # pragma: no cover
        return 0


#: MEMORY-07 §14.1(A): происхождение факт-строки, создаваемой крон-извлечением
#: триплетов. То же значение, что `origin` ребра по умолчанию (`upsert_edge`):
#: это утверждение из истории чата, а не из личного пула и не речь бота.
_GRAPH_TRIPLET_FACT_ORIGIN = "chat_history"


class GraphExtractionError(Exception):
    """Raw LLM extraction answer is not a JSON array of triplets (35.4)."""


class GraphExtractDropped(Exception):
    """F1 (ADR-1024-6 D3): батч ЯВНО отброшен после серии полных фейлов.

    Поднимается ``_extract_and_save_graph`` при достижении
    ``GRAPH_EXTRACT_MAX_BATCH_FAILURES``. Caller обязан поставить
    ``mark_smart_messages_processed`` (иначе «отравленный» батч навсегда
    застопорит очередь графа). Отброс виден в логе (``dropped_metric``) и в
    ``graph_extract_dropped_total()`` — не молча."""


def _normalize_name(s: str) -> str:
    """D70: strip + collapse repeated whitespace + lower (shared by extract and lookup)."""
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def parse_triplets(raw: str) -> list[dict]:
    """Parse a raw LLM answer into valid triplets (35.4).

    Accepts a JSON array, a JSON object holding a list value, and a code-fenced
    payload. Invalid items inside a valid array are skipped (aggregated WARNING);
    an invalid structure raises GraphExtractionError.
    """
    text = str(raw).strip()
    candidates = [text]
    if text.startswith("```"):
        unwrapped = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        unwrapped = re.sub(r"\s*```\s*$", "", unwrapped)
        if unwrapped != text:
            candidates.append(unwrapped)
    data = None
    for candidate in candidates:
        try:
            data = json.loads(candidate)
            break
        except (ValueError, TypeError):
            continue
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list):
                data = value
                break
        else:
            data = None
    if not isinstance(data, list):
        raise GraphExtractionError("extraction answer is not a JSON array of triplets")

    triplets = []
    skipped = 0
    for item in data:
        triplet = _validate_triplet(item)
        if triplet is None:
            skipped += 1
            continue
        triplets.append(triplet)
        if len(triplets) >= (hot.get("limits.graph_extract_max_triplets", settings.GRAPH_EXTRACT_MAX_TRIPLETS) or 0):
            break
    if skipped:
        logger.warning("graph extract: skipped %d invalid triplets", skipped)
    return triplets


def _validate_triplet(item) -> dict | None:
    """Return a normalized valid triplet dict or None when the item must be skipped."""
    if not isinstance(item, dict):
        return None
    try:
        subject = item["subject"]
        subject_type = item["subject_type"]
        predicate = item["predicate"]
        obj = item["object"]
        object_type = item["object_type"]
    except (KeyError, TypeError):
        return None
    if not all(
        isinstance(value, str)
        for value in (subject, subject_type, predicate, obj, object_type)
    ):
        return None
    if subject_type not in ("user", "topic") or object_type not in ("user", "topic"):
        return None
    norm_subject = _normalize_name(subject)
    norm_predicate = _normalize_name(predicate)
    norm_obj = _normalize_name(obj)
    if not norm_subject or not norm_predicate or not norm_obj:
        return None
    if len(norm_subject) > _GRAPH_MAX_NAME_CHARS or len(norm_obj) > _GRAPH_MAX_NAME_CHARS:
        return None
    if len(norm_predicate) > _GRAPH_MAX_RELATION_CHARS:
        return None
    if norm_subject == norm_obj:
        return None
    return {
        "subject": norm_subject,
        "subject_type": subject_type,
        "predicate": norm_predicate,
        "object": norm_obj,
        "object_type": object_type,
    }


def _build_batch_text(batch: list, skip_empty: bool = False,
                      media_evidence: dict | None = None) -> str:
    """Same '[author]: text' lines as the compress prompt (DRY, 35.4).

    Epic 28 (R28-1): rows with is_forward get the source marker:
    [Оля (репост из "Канал X")]: текст / [Оля (репост)]: текст.

    ASAP-VISION-SYNC-01 §4 (другие потребители): ``media_evidence`` —
    ``{tg_message_id: {text, refs}}`` ТОЛЬКО для ЗАВЕРШЁННЫХ анализов
    изображений (готовый OCR/описание с ссылкой на актив и ревизию). Строка
    получает пометку «данные, не слова автора»; без словаря текст
    байт-в-байт прежний (паритет всех существующих вызовов).
    """
    lines = []
    evidence = media_evidence or {}
    for row in batch:
        author = (row["author_name"] or "").strip() or "unknown"
        text = row["text"] or ""
        visual = ""
        if evidence:
            try:
                tg_id = int(row_get(row, "tg_message_id") or 0)
            except (TypeError, ValueError):
                tg_id = 0
            item = evidence.get(tg_id) or {}
            visual = str(item.get("text") or "").strip()
            if visual:
                refs = str(item.get("refs") or "").strip()
                visual = (f"[изображение — {refs}: {visual}]"
                          if refs else f"[изображение: {visual}]")
        if skip_empty and not text and not visual:
            continue
        if row_get(row, "is_forward"):
            source = (row_get(row, "forward_source") or "").replace('"', "'").strip()
            author = f'{author} (репост из "{source}")' if source else f"{author} (репост)"
        body = f"{text} {visual}".strip() if visual else text
        lines.append(f"[{author}]: {body}")
    return "\n".join(lines)


# ── ASAP-VISION-SYNC-01 §4: визуальное содержимое окна для фоновых ──────────
# потребителей (сводки/факты/память). Единое правило: `pending` — НЕ
# доказательство содержимого. Долговременное знание строится только по
# ЗАВЕРШЁННОМУ анализу с ссылкой на актив и ревизию; фон не ждёт Vision
# бесконечно и не отправляет сообщений в чат (только терминальный статус).

async def visual_window_state(db, chat_id: int, rows, *,
                              consumer: str = "summary") -> dict:
    """Состояние медиа окна: ``{"ready", "pending", "failed", "missing"}``.

    Без ожидания и без новых Vision-вызовов: готовые анализы читаются, для
    неготовых возвращается причина. Ключи — ``tg_message_id``. Ошибка/нет
    БД/модуль выключен → пустые словари (fail-open, прежнее поведение).
    Изоляция чата — в самих запросах готовности (chat_id обязателен).

    Review-fix2 (B2): ``missing`` — «анализа нет И задачи нет» (например,
    распознавание было выключено в момент приёма, а потом включили). Это НЕ
    идущая работа: ждать нечего, фоновый потребитель идёт прежним путём без
    визуального свидетельства. Только ``pending`` (реально идущий анализ)
    откладывает конспект — иначе окно ждало бы вечно и конспект не строился
    бы никогда."""
    out: dict = {"ready": {}, "pending": {}, "failed": {}, "missing": {}}
    if db is None or not chat_id:
        return out
    ids: list[int] = []
    for row in rows or ():
        try:
            if str(row_get(row, "media_type") or "text") == "text":
                continue
            mid = int(row_get(row, "tg_message_id") or 0)
        except (TypeError, ValueError):
            continue
        if mid and mid not in ids:
            ids.append(mid)
    if not ids:
        return out
    try:
        from services import media_readiness
        states = await media_readiness.prepare_images_ready(
            db, chat_id=int(chat_id), message_ids=ids,
            consumer=str(consumer or "summary"), wait_seconds=0.0,
            enqueue=False)
    except Exception:
        logger.warning("visual window state: readiness read failed | "
                       "chat=%s", chat_id, exc_info=True)
        return out
    for mid, state in (states or {}).items():
        if getattr(state, "ready", False):
            out["ready"][int(mid)] = {
                "text": _visual_evidence_text(state),
                "refs": _visual_evidence_refs(state, int(mid)),
            }
        elif getattr(state, "failed", False) or getattr(
                state, "terminal_failure", False):
            out["failed"][int(mid)] = str(getattr(state, "reason_code", "")
                                          or "vision_failed")
        elif _state_analysis_missing(state, media_readiness) and \
                await _analysis_rows_absent(db, int(chat_id), state):
            # Анализа нет вовсе и задача не запланирована — содержимого нет.
            out["missing"][int(mid)] = str(getattr(state, "reason_code", "")
                                           or "analysis_missing")
        else:
            out["pending"][int(mid)] = str(getattr(state, "reason_code", "")
                                          or "vision_queued")
    return out


def _state_analysis_missing(state, media_readiness) -> bool:
    """Все активы сообщения: анализа нет И задачи нет (не идущая работа).

    Агрегат ``MediaReadiness.pending`` считает ``missing`` ожиданием (единый
    контракт ядра), поэтому фоновый потребитель смотрит на ФАКТИЧЕСКИЕ
    состояния активов: ждать имеет смысл только когда работа реально есть."""
    assets = tuple(getattr(state, "assets", ()) or ())
    if not assets:
        return False
    for asset in assets:
        status = str(getattr(asset, "analysis_status", "") or "")
        if status != media_readiness.ANALYSIS_MISSING:
            return False
        if getattr(asset, "job_ref", None):
            return False
    return True


async def _analysis_rows_absent(db, chat_id: int, state) -> bool:
    """Ни одной строки анализа по активам (иначе это идущий/прерванный анализ).

    ``missing`` без строк анализа — «не запускалось» (например, Vision был
    выключен при приёме): watchdog такую задачу не увидит, поэтому ожидание
    было бы бесконечным. Строка анализа (в т.ч. ``running``) — работа в
    контуре, её завершение/терминал ведёт watchdog."""
    try:
        from services import mca_vision
        scope = mca_vision.access_scope_for(int(chat_id))
        for asset in tuple(getattr(state, "assets", ()) or ()):
            asset_id = str(getattr(asset, "asset_id", "") or "")
            if not asset_id:
                return False
            row = await mca_vision.latest_asset_analysis(db, asset_id, scope)
            if row is not None:
                return False
    except Exception:
        return False
    return True


def visual_evidence_lines(state: dict, *, honest: bool = True) -> dict:
    """``{tg_message_id: строка}`` для текстовых потребителей (сводка/поиск).

    Готовый анализ → OCR/описание со ссылкой (msg/asset/анализ vN); ``honest``
    добавляет честные строки для тех, чьё содержимое НЕ получено (pending —
    ещё распознаётся, failed — распознать не удалось, причина названа).
    ``missing`` (анализ не запускался) не описывается: там нечего утверждать,
    потребитель сохраняет прежний маркер. Никакого выдуманного содержимого."""
    lines: dict = {}
    for tg_id, entry in (state or {}).get("ready", {}).items():
        text = str((entry or {}).get("text") or "").strip()
        if not text:
            continue
        refs = str((entry or {}).get("refs") or "").strip()
        lines[int(tg_id)] = (f"[изображение — {refs}: {text}]" if refs
                             else f"[изображение: {text}]")
    if not honest:
        return lines
    for tg_id, reason in (state or {}).get("failed", {}).items():
        lines[int(tg_id)] = ("[изображение не распознано ("
                             f"{_reason_text(reason)}): содержимое неизвестно]")
    for tg_id, _reason in (state or {}).get("pending", {}).items():
        lines[int(tg_id)] = ("[изображение ещё распознаётся: содержимое "
                             "пока неизвестно]")
    return lines


def _reason_text(reason: str) -> str:
    """Человеческая причина отказа распознавания (fallback — сам код)."""
    try:
        from services import media_readiness
        text = media_readiness.reason_text(reason)
        if text:
            return text
    except Exception:
        pass
    return str(reason or "технический сбой")


def _visual_evidence_text(state) -> str:
    """Текст готового анализа: OCR + описание, без домыслов о содержимом."""
    parts: list[str] = []
    for block in getattr(state, "ocr_blocks", ()) or ():
        text = str((block or {}).get("text") or "").strip()
        if text:
            parts.append(f"текст на изображении (OCR, данные): {text}")
    description = str(getattr(state, "visual_description", "") or "").strip()
    if description:
        parts.append(f"визуальное описание (результат модели): {description}")
    return " ".join(parts)


def _visual_evidence_refs(state, tg_message_id: int = 0) -> str:
    """Ссылка на РЕАЛЬНО завершённый анализ: сообщение, актив, ревизия."""
    tg_id = int(tg_message_id or 0) or int(getattr(state, "tg_message_id", 0) or 0)
    asset_id = str(getattr(state, "asset_id", "") or "")[:12]
    revision = getattr(state, "analysis_revision", None)
    parts = [f"msg:{tg_id}" if tg_id else "msg:?"]
    if asset_id:
        parts.append(f"asset:{asset_id}")
    if revision:
        parts.append(f"анализ v{revision}")
    return ", ".join(parts)


def build_fts_query(keywords: list[str], mode: str = "prefix_or") -> str:
    """Sanitize keywords and build an FTS5 match expression.

    ``mode="prefix_or"`` (default) — историческая формула
    ``"kw1"* OR "kw2"* …`` (все существующие вызовы — байт-паритет).
    MCA-15 (T-4926, ADR-1028-12 D1) добавляет аддитивные режимы измерения:
    ``exact_phrase`` (quoted-фраза), ``token`` (точный токен), ``prefix``
    (явный префикс ``"term"*``), ``all_terms`` (AND), ``any_terms`` (OR).
    VMQ-MEM-TIME (решение 11.11.2026) — ``prefix_or_stem``: те же префиксы
    плюс префикс основы слова (``text_morphology.stem_word``).
    Один сборщик — второго FTS-механизма нет. ``prefix`` — совпадение по
    префиксу, НЕ морфологический анализ (unicode61 без стемминга).

    User-provided `"` and `*` are stripped (RESEARCH §f — они ломают парсер),
    the trailing `*` enables Russian prefix matching (unicode61 has no
    stemming). Неизвестный режим → прежняя prefix-OR-формула + WARNING.
    """
    cleaned = []
    for keyword in keywords:
        kw = str(keyword).replace('"', "").replace("*", "").strip()
        if kw:
            cleaned.append(kw)
    if not cleaned:
        return ""
    if mode == "exact_phrase":
        return '"' + " ".join(cleaned) + '"'
    if mode in ("token", "any_terms"):
        return " OR ".join(f'"{kw}"' for kw in cleaned)
    if mode == "all_terms":
        return " AND ".join(f'"{kw}"' for kw in cleaned)
    if mode == "prefix":
        return " OR ".join(f'"{kw}"*' for kw in cleaned)
    if mode in ("prefix_or_stem", "prefix_or_stem_short"):
        # VMQ-MEM-TIME (решение 11.11.2026): прежние префиксы ПЛЮС префикс
        # основы слова по существующим таблицам словоизменения
        # (`text_morphology.stem_word`). Аддитивный режим: FTS5 без
        # стемминга находил «колбас*», но не «колбасой»; здесь форма
        # запроса и форма в тексте сводятся к одной основе. Списков
        # годов/периодов нет — обобщаются обычные словоформы.
        # RC4 (A2): `prefix_or_stem_short` добавляет retrieval-only
        # 3-символьный content-stem (`шизах` → `шиз`); default/prefix_or и
        # prefix_or_stem не меняются.
        terms: list[str] = []
        for kw in cleaned:
            terms.append(f'"{kw}"*')
            stem = stem_word(kw)
            if stem and stem != kw.lower():
                terms.append(f'"{stem}"*')
            if mode == "prefix_or_stem_short":
                short = short_stem_word(kw)
                if short and short not in (kw.lower(), stem):
                    terms.append(f'"{short}"*')
        return " OR ".join(terms)
    if mode != "prefix_or":
        logger.warning("build_fts_query: unknown mode — prefix_or | mode=%r",
                       mode)
    return " OR ".join(f'"{kw}"*' for kw in cleaned)


# F8 (ADR-1019-7 D1): явный статус разбора ответа LLM.
PARSE_OK = "ok"                      # есть факты
PARSE_EMPTY_VALID = "empty_valid"    # валидный [] — реально нет фактов
PARSE_INVALID = "invalid"            # не-список/кривой JSON/объект без списка


def parse_fact_list_ex(raw, *, warn: bool = True) -> tuple[list[dict], str]:
    """Толерантный парсер фактов + СТАТУС (F8/ADR-1019-7 D1). НИКОГДА не бросает.

    JSON-массив {subject, predicate, object, context?}; code-fence и
    объект-со-списком принимаются (прецедент parse_triplets 35.4); невалидные
    элементы пропускаются; капсы имён/предиката/контекста; subject == object —
    мимо. Статус: `ok` / `empty_valid` (валидный `[]`, легитимный результат) /
    `invalid` (мусор ИЛИ структурно валидный список без единого годного
    факта — D-08). WARNING (маскированный raw, R17) — для ЛЮБОГО `invalid` и
    только при `warn=True`: в memorize-пайплайне единый WARNING даёт
    `_log_memorize_lost` (иначе дубль, D4). `empty_valid` → debug."""
    text = str(raw).strip()
    candidates = [text]
    if text.startswith("```"):
        unwrapped = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        unwrapped = re.sub(r"\s*```\s*$", "", unwrapped)
        if unwrapped != text:
            candidates.append(unwrapped)
    data = None
    for candidate in candidates:
        try:
            data = json.loads(candidate)
            break
        except (ValueError, TypeError):
            continue
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list):
                data = value
                break
        else:
            data = None
    if not isinstance(data, list):
        if warn:
            # F-15 (§4.1): WARNING больше НЕ тихий — raw-фрагмент
            # (маскированный, R17) для диагностики промпт-дрейфа; фраза
            # «not a JSON list» сохраняется (тесты-якоря).
            logger.warning(
                "graphrag memorize: LLM answer is not a JSON list — skipped "
                "| raw=%s", _mask_llm_raw(raw))
        return [], PARSE_INVALID
    if not data:
        # F8 (ADR-1019-7 D1): валидный пустой список отличим от мусора.
        logger.debug(
            "graphrag memorize: valid empty fact list — no facts to store")
        return [], PARSE_EMPTY_VALID
    facts = []
    for item in data:
        fact = _validate_fact(item)
        if fact is None:
            continue
        facts.append(fact)
        if len(facts) >= (hot.get("limits.graph_extract_max_triplets", settings.GRAPH_EXTRACT_MAX_TRIPLETS) or 0):
            break
    if facts:
        return facts, PARSE_OK
    # Список структурно валиден, но ни одного годного факта — промпт-дрейф,
    # а не «пусто»: invalid (в memorize-ветке → fallback/ретрай).
    # D-08: диагностируем этот случай так же, как «не-список» (иначе при
    # warn=True он был бы тихим). В memorize-ветке warn=False — единый
    # WARNING даёт `_log_memorize_lost` (без дубля).
    if warn:
        logger.warning(
            "graphrag memorize: JSON list has no valid facts — skipped "
            "| raw=%s", _mask_llm_raw(raw))
    return [], PARSE_INVALID


def _is_json_list(raw) -> bool:
    """EVOL-006: ответ модели — структурно валидный JSON-массив (не проза).

    Прозаический fallback (`_fallback_parse_facts`) существует для прозы,
    буллетов и сломанного JSON. Если модель вернула валидный список, но ни
    один элемент не прошёл контракт (например неизвестный класс факта), это
    дрейф ответа, а не свободный текст: «дотягивать» факты из самого текста
    ответа нельзя — иначе дрейф превращается в выдуманные записи."""
    text = str(raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```\s*$", "", text)
    try:
        return isinstance(json.loads(text), list)
    except (ValueError, TypeError):
        return False


def parse_fact_list(raw: str) -> list[dict]:
    """Совместимая обёртка над `parse_fact_list_ex` (результат — как раньше)."""
    return parse_fact_list_ex(raw)[0]


def _fact_entity_type(value) -> str | None:
    """EVOL-006: тип сущности из ответа модели (`user|world|topic|character`).

    Неизвестное/пустое значение → None (тип не заявлен; факт не выбрасывается
    из-за синонима вроде "person" — классификация остаётся за `kind`)."""
    if not isinstance(value, str):
        return None
    token = value.strip().casefold()
    return token if token in FACT_ENTITY_TYPES else None


def _fact_id_list(value) -> tuple[int, ...]:
    """EVOL-006: структурный список id (`basis`/`source_message_ids`).

    Только целые неотрицательные числа из списка, ≤ `_FACT_BASIS_MAX_IDS`.
    Строки/мусор не «додумываются»: невалидный элемент просто не считается
    опорой (никакого угадывания id)."""
    if not isinstance(value, (list, tuple)):
        return ()
    ids: list[int] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int):
            continue
        if item < 0:
            continue
        ids.append(int(item))
        if len(ids) >= _FACT_BASIS_MAX_IDS:
            break
    return tuple(ids)


def fact_durability_decision(fact: dict) -> dict:
    """EVOL-006: решение по кандидату факта — БЕЗ новых вызовов модели.

    Смысловую оценку делает LLM в том же вызове (класс `kind`, типы сущностей,
    опора `basis`, `source_message_ids`); здесь только структурные последствия:

    * `episodic_not_durable` — разовая просьба/выдуманный персонаж: в
      долговременный пул не пишем (сырая история и эпизоды не трогаются);
    * `pattern_without_basis` — обобщение о манере общения без опоры на
      конкретные сообщения не сохраняется (не выдумываем личность);
    * `world_attributed_to_person` — новость, чьим субъектом модель объявила
      участника: публичное сведение не превращается в личный факт;
    * `personal` — попадает ли запись в пул сведений о человеке
      (`target_user`); новости и цитаты — нет.

    Возвращает ``{"store", "reason", "personal", "attribution"}``, где
    ``attribution`` — заявленная структурная атрибуция для
    `graph_facts.attribution_method/assertion_kind` (или None → прежняя
    эвристика `services.provenance`)."""
    kind = str(fact.get("kind") or FACT_KIND_DURABLE).strip().casefold()
    subject_type = fact.get("subject_type")
    if kind in FACT_EPISODIC_KINDS:
        return {"store": False, "reason": "episodic_not_durable",
                "personal": False, "attribution": None}
    if kind == FACT_KIND_PATTERN and not fact.get("basis"):
        return {"store": False, "reason": "pattern_without_basis",
                "personal": False, "attribution": None}
    if kind == FACT_KIND_WORLD_NEWS and subject_type == "user":
        return {"store": False, "reason": "world_attributed_to_person",
                "personal": False, "attribution": None}
    if kind == FACT_KIND_QUOTE:
        return {"store": True, "reason": "",
                "personal": False,
                "attribution": ("third_party", "opinion"),
                "nonpersonal_kind": kind}
    if kind in FACT_NONPERSONAL_KINDS:
        return {"store": True, "reason": "",
                "personal": False,
                "attribution": ("world_knowledge", "world_knowledge"),
                "nonpersonal_kind": kind}
    personal = subject_type in (None, "", "user")
    if kind == FACT_KIND_DURABLE and not personal:
        # Устойчивое сведение о внешнем мире/теме/персонаже — не биография
        # участника: сохраняем, но не в личном пуле.
        return {"store": True, "reason": "", "personal": False,
                "attribution": ("world_knowledge", "world_knowledge")}
    return {"store": True, "reason": "", "personal": personal,
            "attribution": None}


def _validate_fact(item) -> dict | None:
    if not isinstance(item, dict):
        return None
    try:
        subject, predicate, obj = item["subject"], item["predicate"], item["object"]
    except (KeyError, TypeError):
        return None
    context = item.get("context")
    if not all(isinstance(v, str) for v in (subject, predicate, obj)):
        return None
    if context is not None and not isinstance(context, str):
        context = None
    norm_s, norm_p, norm_o = map(_normalize_name, (subject, predicate, obj))
    if not (norm_s and norm_p and norm_o):
        return None
    if len(norm_s) > _FACT_MAX_NAME_CHARS or len(norm_o) > _FACT_MAX_NAME_CHARS:
        return None
    if len(norm_p) > _FACT_MAX_PREDICATE_CHARS:
        return None
    if norm_s == norm_o:
        return None
    # EVOL-006: класс/атрибуция кандидата. Неизвестный (не перечисленный в
    # контракте промпта) класс — это дрейф ответа модели, а не новый класс:
    # элемент отклоняется честно, а не превращается в «обычный факт».
    kind_raw = item.get("kind")
    kind = FACT_KIND_DURABLE
    if isinstance(kind_raw, str) and kind_raw.strip():
        kind_token = kind_raw.strip().casefold()
        if kind_token not in FACT_KINDS:
            return None
        kind = kind_token
    ctx = re.sub(r"\s+", " ", context).strip() if context else ""
    return {"subject": norm_s, "predicate": norm_p, "object": norm_o,
            "context": ctx[:_FACT_MAX_CONTEXT_CHARS],
            "kind": kind,
            "subject_type": _fact_entity_type(item.get("subject_type")),
            "object_type": _fact_entity_type(item.get("object_type")),
            "basis": _fact_id_list(item.get("basis")),
            "source_message_ids": _fact_id_list(
                item.get("source_message_ids", item.get("source_ids")))}


def _fallback_parse_facts(raw) -> list[dict]:
    """F-15 (§4.2): толерантный парсер прозы/буллетов → факты. Вызывается
    в _memorize_facts_inner, если parse_fact_list вернул [].

    1) JSON-массив ВНУТРИ текста: расширение границ [ … ] (bounded ≤ 20
       попыток на каждую скобку), первый валидный массив с фактами;
    2) построчные тройки (строки разделены \n/;):
       a. csv: ровно 3 части по ';' или ',' → strip кавычек/пробелов;
       b. кавычки-«ёлочки»/прямые: три фрагмента в кавычках подряд;
       c. тире-форма: «subject — predicate — object» (—/–/- с пробелами,
          НЕ путать с →);
    3) каждый кандидат → _validate_fact (фильтрует мусор: капсы/длины);
    4) кап limits.graph_extract_max_triplets (как parse_fact_list).
    НИКОГДА не бросает."""
    text = str(raw or "").strip()
    if not text:
        return []
    limit = int(hot.get("limits.graph_extract_max_triplets",
                        settings.GRAPH_EXTRACT_MAX_TRIPLETS) or 0)
    out: list[dict] = []

    def _push(candidate) -> None:
        if limit and len(out) >= limit:
            return
        fact = _validate_fact(candidate)
        if fact is not None:
            out.append(fact)

    # 1) JSON-массив внутри текста (границы расширяются до валидного)
    for open_m in list(re.finditer(r"\[", text))[:20]:
        close_matches = list(re.finditer(r"\]", text[open_m.end():]))[:20]
        for close_m in close_matches:
            candidate = text[open_m.start():open_m.end() + close_m.end()]
            try:
                parsed = json.loads(candidate)
            except (ValueError, TypeError):
                continue
            if not isinstance(parsed, list):
                continue
            for item in parsed:
                _push(item)
            if out:
                return out
            # «массив строк» = готовая тройка: ["субъект","предикат","объект"]
            if all(isinstance(s, str) and s.strip() for s in parsed) \
                    and len(parsed) >= 3:
                _push({"subject": parsed[0], "predicate": parsed[1],
                       "object": parsed[2]})
                if out:
                    return out
            break                    # валидный, но пустой/мусорный — дальше
    # 2) построчные тройки (строки — по \n; ';' — разделитель сегментов)
    for line in text.split("\n"):
        line = re.sub(r"^[-*•◦▪–—]+\s*|\d+[.)]\s*", "", line).strip()
        if not line:
            continue
        triple = _line_triple(line)
        if triple is not None:
            _push(triple)
        elif ";" in line:
            parts = [p.strip().strip("\"'«»“” ").strip()
                     for p in line.split(";")]
            for i in range(len(parts) - 2):
                seg = parts[i:i + 3]
                if all(seg):
                    _push({"subject": seg[0], "predicate": seg[1],
                           "object": seg[2]})
                    if limit and len(out) >= limit:
                        return out
        if limit and len(out) >= limit:
            break
    return out


def _line_triple(line: str) -> dict | None:
    """Одна строка → {subject, predicate, object} | None (см. fallback-парсер)."""
    # a. три фрагмента в кавычках подряд («ёлочки»/прямые/одинарные)
    for pattern in (r"«([^»]{1,120})»", r"“([^”]{1,120})”",
                    r'"([^"]{1,120})"', r"'([^']{1,120})'"):
        parts = re.findall(pattern, line)
        if len(parts) >= 3:
            return {"subject": parts[0].strip(),
                    "predicate": parts[1].strip(),
                    "object": parts[2].strip()}
    # b. тире-форма: subject — predicate — object (—/–; затем ' - ')
    for sep in (r"\s+—\s+", r"\s+–\s+"):
        parts = re.split(sep, line)
        if len(parts) == 3:
            return {"subject": parts[0].strip(),
                    "predicate": parts[1].strip(),
                    "object": parts[2].strip()}
    parts = re.split(r"\s+-\s+", line)
    if len(parts) == 3:
        return {"subject": parts[0].strip(),
                "predicate": parts[1].strip(),
                "object": parts[2].strip()}
    # c. csv-тройка: ровно 3 части по ';' либо ','
    for sep in (";", ","):
        if sep in line:
            parts = [p.strip().strip("\"'«»“” ").strip() for p in line.split(sep)]
            if len(parts) == 3 and all(parts):
                return {"subject": parts[0], "predicate": parts[1],
                        "object": parts[2]}
            break
    return None


def fire_and_forget(coro, tag: str) -> None:
    """R46-3/R46-5: asyncio.create_task + тихий лог. Падение фонового факта
    НЕ всплывает в чат (исключение не теряется — ловится здесь).
    Epic 47 (D190, 56.7 #11): ожидаемый LLMError → WARNING без exc_info;
    неожиданное Exception → WARNING + exc_info."""
    async def _run() -> None:
        try:
            await coro
        except LLMError as exc:
            logger.warning("[graphrag hook] %s failed: %s", tag, exc)
        except Exception:
            logger.warning("[graphrag hook] %s failed", tag, exc_info=True)
    asyncio.create_task(_run())


# ── Раунд 3 (3.7/C2, T-697): TTL bot_direct_reply ──────────────────────

_DIRECT_REPLY_TTL_KEY = "limits.chat_direct_reply_ttl_days"
_DIRECT_REPLY_TTL_DEFAULT = 30


async def migrate_direct_reply_ttl_default(cache) -> bool:
    """FR-C2 (T-697): миграция прод-значения PG по образцу
    migrate_prompt_canons (services/prompt_migrations.py, раунд 5; ранее —
    migrate_direct_chat_prompt_if_legacy в chat_prompts.py): легаси-сид
    (NULL/пусто) → 30; значение 0 или число (явный выбор/уже мигрировано) →
    не трогаем. Отсутствующий ключ неразличим с NULL (cache.get → None) —
    ставим 30 и в этом случае (сид ConfigCache сделал бы то же самое).
    PG down → skip (R6). True = значение обновлено."""
    if cache is None or not getattr(cache, "pg_available", False):
        logger.info("[ttl_migration] skip: PG недоступен")
        return False
    current = cache.get(_DIRECT_REPLY_TTL_KEY)
    if current is None:
        await cache.set(_DIRECT_REPLY_TTL_KEY, _DIRECT_REPLY_TTL_DEFAULT,
                        "limits")
        logger.info("[ttl_migration] ключ отсутствует/NULL — сид 30")
        return True
    if isinstance(current, str) and not str(current).strip():
        await cache.set(_DIRECT_REPLY_TTL_KEY, _DIRECT_REPLY_TTL_DEFAULT,
                        "limits")
        logger.info("[ttl_migration] легаси-пусто заменён на %d",
                    _DIRECT_REPLY_TTL_DEFAULT)
        return True
    if str(current).strip().lower() in ("none", "null"):
        await cache.set(_DIRECT_REPLY_TTL_KEY, _DIRECT_REPLY_TTL_DEFAULT,
                        "limits")
        logger.info("[ttl_migration] легаси-NULL заменён на %d",
                    _DIRECT_REPLY_TTL_DEFAULT)
        return True
    return False


async def _memorize_youtube(memory, chat_id: int, transcript: str) -> None:
    """<= _YOUTUBE_MEMORIZE_MAX_CHARS → memorize сырых субтитров; иначе —
    сжатая НЕТОКСИЧНАЯ выжимка через _MEMORIZE_COMPRESS_PROMPT (ВНУТРИ фоновой
    задачи — чат не ждёт LLM-сжатия)."""
    text = str(transcript or "")
    if not text.strip():
        return
    if len(text) <= _YOUTUBE_MEMORIZE_MAX_CHARS:
        await memory.memorize_facts(chat_id, text, "youtube_content")
        return
    try:
        if len(text) > _FACT_EXTRACT_MAX_CHARS:
            # ASAP3 §2 (#19): субтитры длиннее tail-лимита сжимаются по хвосту —
            # потеря начала не молчит (R17: только числа).
            logger.warning(
                "[graphrag hook] youtube transcript clipped for compress | "
                "chat_id=%s | chars=%d -> %d", chat_id, len(text),
                _FACT_EXTRACT_MAX_CHARS)
        raw = await memory.llm.generate([
            {"role": "system", "content": _MEMORIZE_COMPRESS_PROMPT},
            {"role": "user", "content": text[-_FACT_EXTRACT_MAX_CHARS:]},
        ], **task_call_kwargs("memory.compress"))
        await memory.memorize_facts(chat_id, raw, "youtube_content")
    except LLMError as exc:
        logger.warning("[graphrag hook] youtube compress failed: %s", exc)
    except Exception:
        logger.warning("[graphrag hook] youtube compress failed", exc_info=True)


def _fact_time_origin(row) -> str:
    """HC-TIME (B): происхождение времени graph_facts-строки — одной формулой.

    ``message_timestamp`` = время исходного сообщения (source/event);
    ``created_at`` = время записи факта (recorded). Оба отсутствуют → honest
    ``unknown``. Это НЕ меняет ``rag_ts`` (COALESCE остаётся как был): поле
    лишь сообщает потребителю, что именно означает дата в строке."""
    if not isinstance(row, dict):
        try:
            row = dict(row)
        except (TypeError, ValueError):
            return "unknown"
    try:
        message_ts = row.get("message_timestamp")
    except AttributeError:
        return "unknown"
    if message_ts:
        return "source"
    if row.get("created_at"):
        return "recorded"
    return "unknown"


def _fact_prefix(rag_ts, author=None, time_origin: str = "") -> str:
    """F1/T-1418 (spec §3.1): временной префикс факта RAG —
    '[ММ.ГГГГ | Автор: X] ' / '[ММ.ГГГГ] ' / ''.

    HC-TIME (B, arch contract §3.3): ``time_origin="recorded"`` добавляет
    аддитивный сегмент ``| дата записи |`` ПОСЛЕ месяца — месяц остаётся
    первым, канонические regex не ломаются. ``"source"``/"" — прежний
    байт-канон: дата уже является временем источника.

    None/0/битый ts → '' (никогда не бросает; RAG не роняет мусорным ts).
    author strip; пусто/None → сегмент автора опущен (R16: имя не выдумываем).
    Формат месяца — strftime('%m.%Y') в UTC, напр. '[04.2024 | Автор: Толян] '."""
    if not rag_ts:
        return ""
    try:
        stamp = datetime.datetime.fromtimestamp(
            int(rag_ts), datetime.timezone.utc).strftime("%m.%Y")
    except (TypeError, ValueError, OSError, OverflowError):
        return ""
    origin = str(time_origin or "").strip().lower()
    recorded = " | дата записи" if origin == "recorded" else ""
    # S10.13-1: автор — производное от display-name/target_user, поэтому
    # подлежит тому же экранированию, что и fact (escape_xml_text ОБЯЗАТЕЛЕН);
    # переводы строк/табы внутри имени схлопываем в пробел, иначе разломается
    # построчный формат RAG-блока.
    if author is not None:
        name = " ".join(str(author).split())
    else:
        name = ""
    if name:
        return f"[{stamp}{recorded} | Автор: {escape_xml_text(name)}] "
    return f"[{stamp}{recorded}] "


def _stale_suffix(rag_ts, *, now: int | None = None) -> str:
    """F1/T-1419 (spec §3.2): ' (Внимание: возможно устарело)' если возраст
    факта СТРОГО больше порога limits.rag_stale_after_days (дефолт 180),
    иначе ''. Битый/нулевой ts → '' (никогда не бросает; NFR-6 fail-open).
    Порог читается через hot.get с фолбэком settings.RAG_STALE_AFTER_DAYS."""
    if not rag_ts:
        return ""
    try:
        ts = int(rag_ts)
    except (TypeError, ValueError):
        return ""
    if not ts:
        return ""
    current = int(now) if now is not None else int(time.time())
    days = (current - ts) / 86400.0
    try:
        limit = int(hot.get("limits.rag_stale_after_days",
                            settings.RAG_STALE_AFTER_DAYS) or 180)
    except (TypeError, ValueError):
        limit = 180
    return " (Внимание: возможно устарело)" if days > limit else ""


def order_rag_facts_asc(facts: list) -> list:
    """Раунд 10.20 (БЛОК 2.6, ADR-1020-2 п.1): стабильная хронологическая
    сортировка RAG-фактов по ``rag_ts`` (ASC).

    НЕ меняет состав top-K — ранжирование (KNN×w_eff + MMR / FTS w_eff DESC)
    по-прежнему определяет, ЧТО попало в контекст; меняется только порядок
    ВНУТРИ него (таймлайн восстановлен). Элемент — кортеж
    ``(origin, fact[, rag_ts[, author]])``: отсутствующий/битый ``rag_ts`` →
    ``0`` («неизвестное время» идёт первым). Пустой список → как есть."""
    if not facts:
        return facts

    def _rag_ts(item):
        try:
            return item[2] or 0
        except (IndexError, TypeError):
            return 0

    return sorted(facts, key=_rag_ts)


def _expired_suffix(item) -> str:
    """B03.2 (v6.3): честная as-of-пометка архивного (expired) факта в
    контексте. item — 7-кортеж `_search_graph_facts`/`_knn_graph_facts`
    (7-й элемент — expired-флаг); более короткие кортежи → '' (legacy).
    Текст указывает, что срок актуальности истёк: модель не должна выдавать
    факт за текущее состояние (temporal truth ≠ свежая выдача)."""
    try:
        if len(item) < 7 or not item[6]:
            return ""
    except (TypeError, ValueError):
        return ""
    return " (Внимание: срок актуальности истёк; может быть неактуально)"


def _format_origin_labeled_line(item, projection=None) -> str:
    """F1/T-1418 (spec §3.3): одна строка direct-рендера RAG —
    '[{label}] {_fact_prefix}{текст}{_stale_suffix}' (label из _ORIGIN_LABELS;
    неизвестный origin — сам origin). item — 3-/4-/6-кортеж
    (origin, fact, rag_ts[, author[, item_id[, forward_from]]]).

    Раунд 10.20 (БЛОК 7.3b, ADR-1020-1 ред. 3, T-1924): при наличии
    provenance (item_id/forward_from — 6-кортеж из `_search_graph_facts`)
    строка доводится до канона `kind="fact"` — ID-политика (`tg:`/`fact:`) и
    сегмент «Переслано:»; 3/4-кортежи остаются валидными (R16-аддитивно,
    байт-в-байт прежний формат). Текст/автор — escape_xml_text (как раньше),
    пометка устаревания — после текста.

    EVOL v5 §4.2 п.2/§4.4: ``projection`` — общий прогон; тогда в слоте ID
    стоит метка (`F3` для фактов графа, `M5` для факта с ``tg:``-происхождением)
    с обратным отображением, а ``[{label}]`` (origin — ПРОИСХОЖДЕНИЕ факта) и
    «Переслано:» остаются. ``None`` или рубильник OFF → сырой канон."""
    origin = item[0]
    fact = item[1]
    rag_ts = item[2] if len(item) >= 3 else None
    author = item[3] if len(item) >= 4 else None
    item_id = item[4] if len(item) >= 5 else None
    forward = item[5] if len(item) >= 6 else None
    # HC-TIME (B): 8-й аддитивный элемент — происхождение времени
    # (source|event|recorded|unknown). Старые 3/4/6/7-кортежи → "" (паритет).
    time_origin = item[7] if len(item) >= 8 else ""
    label = _ORIGIN_LABELS.get(origin, origin)
    stale = bool(_stale_suffix(rag_ts)) or bool(_expired_suffix(item))
    if item_id or forward:
        if projection is not None and speech_projection_enabled():
            line = format_speech_item(
                ts=rag_ts, author=author, item_id=item_id or None,
                forward_source=forward or None, text=fact, kind="fact",
                stale=stale, projection=projection, time_origin=time_origin)
        else:
            line = format_context_item(
                ts=rag_ts, author=author, item_id=item_id or None,
                forward_source=forward or None, text=fact, kind="fact",
                stale=stale, time_origin=time_origin)
        return f"[{label}] {escape_xml_text(line)}"
    return (f"[{label}] {_fact_prefix(rag_ts, author, time_origin)}"
            f"{escape_xml_text(fact)}"
            f"{_stale_suffix(rag_ts)}{_expired_suffix(item)}")


def build_rag_context(facts: list, *, origin_labels: bool = False,
                      projection=None) -> str:
    """R46-4 (55.6): КАНОН-структура `<context>/<user_gossip>/<bot_knowledge>`.
    facts: (origin, fact) — БЕЗ даты (legacy, старые вызовы/тесты) ИЛИ
    (origin, fact, rag_ts[, author]) — временной префикс '[ММ.ГГГГ | Автор: X] '
    (F1/T-1418, spec §3.1; UTC) ПЕРЕД текстом (gossip: chat_history →
    user_gossip) и ПЕРЕД origin-префиксом (knowledge: остальные origin →
    bot_knowledge; unknown origin — без префикса). Факты старше порога
    limits.rag_stale_after_days несут ' (Внимание: возможно устарело)' ПОД
    текстом (F1/T-1419). Дата/пометка добавляются ВСЕМ origin, где rag_ts есть.
    escape_xml_text ОБЯЗАТЕЛЕН (summary_xml). Пустые факты → "". Формат
    байт-в-байт (два пробела отступа; пустой блок — `<block></block>`);
    legacy-2-кортежи — ровно как раньше (без даты). Раунд 8 (F3/T-809):
    origin_labels=True → строки в едином формате
    '[{label}] {_fact_prefix}{текст}{_stale_suffix}' (_format_origin_labeled_line)
    БЕЗ устаревшей группировки user_gossip/bot_knowledge — direct-рендер
    `<RAG_Memory>` (модель видит источник напрямую); дефолт False — легаси
    структура (search/factcheck/тесты).

    ``projection`` (EVOL v5 §4.2 п.2): общий прогон → метки вместо
    `fact:`/`tg:` в заголовке факта (структура XML и origin-метки не меняются);
    ``None``/рубильник OFF → прежний сырой вид байт-в-байт."""
    if origin_labels:
        if not facts:
            return ""
        return "\n".join(_format_origin_labeled_line(item, projection)
                         for item in facts)
    gossip, knowledge = [], []
    for item in facts:
        origin = item[0]
        fact = item[1]
        rag_ts = item[2] if len(item) >= 3 else None
        author = item[3] if len(item) >= 4 else None
        item_id = item[4] if len(item) >= 5 else None
        forward = item[5] if len(item) >= 6 else None
        expired_suffix = _expired_suffix(item)
        if item_id or forward:
            # T-1924: канонический header факта (ID-политика + «Переслано»);
            # структура XML ниже не меняется — меняется только текст строки.
            # (stale/expired-суффиксы добавляются вручную после текста.)
            if projection is not None and speech_projection_enabled():
                date = escape_xml_text(format_speech_item(
                    ts=rag_ts, author=author, item_id=item_id or None,
                    forward_source=forward or None, text="", kind="fact",
                    projection=projection))
            else:
                date = escape_xml_text(format_context_item(
                    ts=rag_ts, author=author, item_id=item_id or None,
                    forward_source=forward or None, text="", kind="fact"))
        else:
            date = _fact_prefix(rag_ts, author)
        suffix = _stale_suffix(rag_ts) + expired_suffix
        text = escape_xml_text(fact)
        if origin == "chat_history":
            gossip.append(date + text + suffix)
        else:
            knowledge.append(date + _RAG_PREFIXES.get(origin, "") + text + suffix)
    if not gossip and not knowledge:
        return ""
    lines = ["<context>",
             "  <user_gossip>" + "\n".join(gossip) + "</user_gossip>",
             "  <bot_knowledge>" + "\n".join(knowledge) + "</bot_knowledge>",
             "</context>"]
    return "\n".join(lines)


def _fact_tokens(text) -> set[str]:
    """F2 (T-808): нормализованные токены факта/строки фона для словарного
    дедупа (regex-токены, casefold) — нормализация 'lower, без дат-префиксов'.

    10.20 (БЛОК 0, ADR-1020-1 ред. 3, Р5/R23): строки `<Global_Context>`
    теперь несут канонический заголовок (`[12.09.2026 10:00 | Автор | msg:5]`)
    — его токены (`12`, `09`, `msg`, `5`) давали ложные пересечения;
    заголовок срезается ДО токенизации (обе стороны дедупа)."""
    return set(_TOKEN_RE.findall(
        strip_context_header(str(text or "")).casefold()))


def dedup_rag_vs_global(facts: list, global_text: str,
                        *, overlap_ratio: float | None = None) -> list:
    """Раунд 8 (F2/T-808, spec §3.F2): отфильтровать RAG-3-кортежи
    (origin, fact, created_at), чей текст «покрывается» строкой
    Global_Context (конспект/verbatim-хвост): доля токенов факта, найденных
    в ОДНОЙ строке фона, >= limits.chat_rag_dedup_overlap_ratio (default 0.8)
    при длине факта >= 3 токенов → дубль (детерминированный словарный метод;
    embedding-вариант отклонён — словарного покрытия достаточно). Исходный
    порядок rel сохраняется. Чистая функция, никогда не бросает (любая
    ошибка/кривой аргумент → факты остаются, WARNING — NFR-6 fail-open)."""
    if overlap_ratio is None:
        overlap_ratio = float(hot.get(
            "limits.chat_rag_dedup_overlap_ratio",
            settings.CHAT_RAG_DEDUP_OVERLAP_RATIO) or 0.8)
    try:
        if not facts or not str(global_text or "").strip():
            return list(facts)
        lines = [ln for ln in str(global_text).split("\n") if ln.strip()]
        if not lines:
            return list(facts)
        line_tokens = [_fact_tokens(ln) for ln in lines]
        kept: list = []
        for item in facts:
            fact_text = item[1] if isinstance(item, (tuple, list)) and \
                len(item) >= 2 else None
            tokens = _fact_tokens(fact_text)
            if len(tokens) < 3:
                kept.append(item)                 # короткие факты не дедупим
                continue
            covered = max(len(tokens & lt) / len(tokens) for lt in line_tokens)
            if covered < overlap_ratio:
                kept.append(item)
        return kept
    except Exception:
        logger.warning(
            "graphrag RAG: dedup vs global failed — facts kept (F2)", exc_info=True)
        return list(facts)


def _pack_vector(vector: list[float]) -> bytes:
    """Epic 64: упаковка вектора в float16 BLOB (6144 Б при dim=3072) вместо
    JSON-строки (~46 КБ) — ×7.5 меньше на строку embedding_cache."""
    return struct.pack(f"<{len(vector)}e", *vector)


def _unpack_vector(raw) -> list[float] | None:
    """Читает float16 BLOB (формат Epic 64) или JSON-строку (legacy до 64).
    None → битая запись (пропустить → miss → вектор перезапишется из API)."""
    if isinstance(raw, (bytes, bytearray)):
        try:
            return list(struct.unpack(f"<{len(raw) // 2}e", raw))
        except struct.error:
            return None
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return None
        return data if isinstance(data, list) else None
    return None


# ── ASAP-3.2 (§8/§67, T-4192): severity-коалесинг «not serviceable» ─────────
# Состояние (не новая авария на каждый RAG-вызов): первый WARNING → далее
# DEBUG при НЕИЗМЕННОМ (status, fp) в течение cooldown; WARNING повторно —
# при meaningful state change или по истечении cooldown. dict по index_name
# (2 ключа — bounded по построению).
_GEN_LOG_STATE: dict[str, tuple[tuple[str, str], float]] = {}

# EMBED-IDENTITY-COMPAT: process-level lock inline-пробы на старте (одна
# проба на процесс; создаётся лениво — не привязывается к import-loop).
_COMPAT_INIT_LOCK: asyncio.Lock | None = None


def _gen_log_cooldown() -> float:
    try:
        value = float(getattr(settings, "GRAPHRAG_GEN_WARN_COOLDOWN_SECONDS",
                              300.0))
    except (TypeError, ValueError):
        value = 300.0
    return max(5.0, min(value, 86400.0))


def _row_int(row, key: str) -> int:
    """Число из строки БД/дикта (0 при отсутствии/битом значении)."""
    try:
        return int(row[key] or 0)
    except (KeyError, IndexError, TypeError, ValueError):
        return 0


# ── D09/§18F.3 (M10): версия источника «широкого фона» (L2) ─────────────────
# Идентичность источника — (window_end_ts, raw_count) prev-L1: новое равное
# по размеру окно с новым контентом обновляет L2, точный повтор диапазона не
# создаёт работу, устаревший диапазон не перезаписывает свежий. Носитель —
# существующая task_jobs kv (прецедент intent_heartbeat_liveness); схема БД
# не меняется. Fail-open: недоступность kv → прежний count-highwater гард.

_L2_VERSION_OWNER = "summary"
_L2_VERSION_KIND = "summary_l2_source_version"


def _l2_version_job_id(chat_id: int) -> str:
    return f"summary_l2_source_version:{int(chat_id)}"


def _l2_identity_key(identity: dict) -> tuple[int, int]:
    return (int((identity or {}).get("window_end_ts") or 0),
            int((identity or {}).get("raw_count") or 0))


async def _load_l2_source_version(db, chat_id: int) -> dict | None:
    """Прочитать durable-версию источника L2 (None — нет строки/сбой)."""
    if db is None:
        return None
    try:
        cursor = await db.db.execute(
            "SELECT payload FROM task_jobs WHERE job_id = ?",
            (_l2_version_job_id(chat_id),))
        row = await cursor.fetchone()
        if row is None:
            return None
        data = json.loads(row["payload"] or "{}")
        if not isinstance(data, dict):
            return None
        return {"window_end_ts": int(data.get("window_end_ts") or 0),
                "raw_count": int(data.get("raw_count") or 0)}
    except Exception:
        logger.warning("level2: source version read failed — legacy guard",
                       exc_info=True)
        return None


async def _save_l2_source_version(db, chat_id: int, identity: dict) -> None:
    """UPSERT durable-версии источника L2 (fail-open: телеметрия не роняет
    сборку)."""
    if db is None:
        return
    now = int(time.time())
    payload = json.dumps({"window_end_ts": _l2_identity_key(identity)[0],
                          "raw_count": _l2_identity_key(identity)[1]},
                         ensure_ascii=False)

    async def _body(conn):
        await conn.execute(
            "INSERT INTO task_jobs (job_id, owner, kind, status, "
            "payload, attempt, max_attempts, created_at, updated_at, "
            "heartbeat_at, finished_at) VALUES (?, ?, ?, 'completed', "
            "?, 0, 1, ?, ?, ?, ?) ON CONFLICT(job_id) DO UPDATE SET "
            "payload = excluded.payload, updated_at = excluded.updated_at, "
            "heartbeat_at = excluded.heartbeat_at",
            (_l2_version_job_id(chat_id), _L2_VERSION_OWNER,
             _L2_VERSION_KIND, payload, now, now, now, now))

    try:
        await db.write_transaction(_body, op_name="summary_l2_source_version")
    except Exception:
        logger.warning("level2: source version save failed — fail-open",
                       exc_info=True)


class MemoryManager:
    """Owns L1/L2 access and the L3 archive (text + optional vec0).

    Epic 46 (55.8): _vec_off_reason «extension»|«embed», deferred-реактивация
    после embed-фейла (re-probe раз в _VEC_REACTIVATE_INTERVAL), backfill.
    """

    def __init__(self, db, llm, aliases=None) -> None:
        self.db = db
        self.llm = llm
        # Epic 60 (66.9, T-487): aliases — привязка фактов к людям по алиасам
        # (канон-имена в фактах/узлах; карточки /persona агрегируются по ним).
        self.aliases = aliases
        self._vec_available = False
        self._vec_dim = None
        self._vec_off_reason: str | None = None      # "extension" | "embed"
        self._embed_degraded_at = 0.0
        self._reactivate_lock = asyncio.Lock()
        # F8 (E4): каденция периодического backfill-probe (без read-трафика).
        self._embed_backfill_probe_last = 0.0
        # P0 EMBED-503-FAILOVER: кэш route-aware admission (index, alias,
        # space, conn) → (allowed, monotonic). Только для фактической
        # fallback-ноги; configured primary идёт прежним гейтом.
        self._serving_route_cache: dict[tuple, tuple[bool, float]] = {}
        # Epic 60 (66.6, T-484): int8-coarse + float-реранк (VEC_INT8_ENABLED).
        self._vec_int8 = False
        # F1 (ADR-1024-6 D3, R1024F1-04): счётчик ПОСЛЕДОВАТЕЛЬНЫХ полных
        # фейлов батча graph-extract — PER-CHAT (фейлы чата A не отбрасывают
        # батч чата B). При достижении порога батч явно отбрасывается
        # (mark + dropped_metric); успех/пустой результат сбрасывает счётчик.
        self._graph_batch_failures: dict[int, int] = {}
        # ASAP-4 (T-4402): registry quota-групп контрол-плейна получает БД
        # (embedding_quota_state v23) — restart during pause восстанавливает
        # cooling/exhausted из structured state, не из логов.
        try:
            from services import embedding_control_plane as _ecp
            _ecp.REGISTRY.bind_db(db)
        except Exception:      # контракт не рвёт инициализацию
            pass
        # P0-HA RELEVANCE (§11): process-local учёт подач фактов в ответы
        # (chat_id → fact_id → [подачи за окно, ts последней]). Только
        # счётчики (R17), bounded-размер, содержимое фактов не хранится.
        self._rag_usage: dict[int, dict[int, list]] = {}

    # ── Initialization (R3: graceful sqlite-vec load + self-heal) ──────────

    async def initialize(self) -> bool:
        """Load sqlite-vec + self-heal dimension mismatch (Epic 28/46,
        R28-2/R46-8). Never raises. Epic 46 (55.8): разделение логов —
        «sqlite-vec unavailable» (extension) vs «probe embed failed» (embed);
        embed-фейл → deferred-состояние (re-probe на следующем поиске)."""
        self._vec_available = False
        self._vec_dim = None
        self._vec_off_reason = None
        # ASAP-4 (T-4402): восстановление quota-групп из embedding_quota_state
        # (v23) — cooldown переживает рестарт (structured state, не логи).
        try:
            from services import embedding_control_plane as _ecp
            await _ecp.REGISTRY.load_group_states()
        except Exception:      # fail-open: рестарт не зависит от quota-state
            pass
        try:
            import sqlite_vec
        except Exception:
            self._vec_off_reason = "extension"
            logger.warning(
                "SmartModule: sqlite-vec unavailable — FTS5 fallback (R3)",
                exc_info=True,
            )
            return False
        try:
            await self.db.db.enable_load_extension(True)
            await self.db.db.load_extension(sqlite_vec.loadable_path())
        except Exception:
            self._vec_off_reason = "extension"
            logger.warning(
                "SmartModule: sqlite-vec unavailable — FTS5 fallback (R3)",
                exc_info=True,
            )
            return False
        finally:
            try:
                await self.db.db.enable_load_extension(False)
            except Exception:
                pass
        try:
            actual_dim = None
            try:
                vectors = await self._embed(["probe"], priority=_PRIO_REPAIR)
                if vectors and vectors[0]:
                    actual_dim = len(vectors[0])
            except Exception as exc:
                self._vec_off_reason = "embed"
                self._embed_degraded_at = time.monotonic()
                logger.warning(
                    "SmartModule: probe embed failed (%s) — vec deferred, FTS5 fallback "
                    "(re-probe on next search)", exc,
                )
                return False
            if actual_dim is None:
                self._vec_off_reason = "embed"
                self._embed_degraded_at = time.monotonic()
                return False
            if actual_dim != int(hot.get("models.embedding_dim", settings.EMBEDDING_DIM)):
                logger.warning(
                    "SmartModule: EMBEDDING_DIM=%s != actual API dim=%d — using actual",
                    hot.get("models.embedding_dim", settings.EMBEDDING_DIM), actual_dim,
                )
            stored_dim = None
            cursor = await self.db.db.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='smart_archive'"
            )
            row = await cursor.fetchone()
            if row and row["sql"]:
                match = re.search(r"float\[(\d+)\]", row["sql"])
                if match:
                    stored_dim = int(match.group(1))
                else:
                    logger.warning(
                        "SmartModule: could not parse stored dim from smart_archive DDL — "
                        "runtime guard active (no dimension self-heal)"
                    )
            # B-MCA07-1 (A06): векторы, построенные ТЕКУЩИМ конфигом, только
            # если таблицы свежие или будут пересозданы (dim/schema-rebuild);
            # персистентные векторы неизвестного происхождения → карантин.
            vec_preexisting = await self._vec_tables_preexisting()
            async with self.db.serialized():
                dim_mismatch = stored_dim is not None and stored_dim != actual_dim
                if dim_mismatch:
                    logger.warning(
                        "SmartModule: vec dimension mismatch (stored=%d, actual=%d) — "
                        "dropping vec tables (facts in smart_archive_facts/graph_facts are kept)",
                        stored_dim, actual_dim,
                    )
                    await self.db.db.execute("DROP TABLE smart_archive")
                    await self.db.db.execute("DROP TABLE IF EXISTS graph_facts_vec")
                # Epic 60 (66.6, T-484): int8-схема — float-канон + int8-coarse.
                # Существующая float-only таблица (Фаза B) → DROP + пересоздание;
                # backfill — из кэша эмбеддингов (без повторных API-вызовов).
                self._vec_int8 = bool(hot.get("flags.vec_int8_enabled", settings.VEC_INT8_ENABLED)) and \
                    await self._probe_vec_int8()
                schema_rebuilt = await self._rebuild_vec_tables_if_needed()
                await self.db.db.execute(
                    self._vec_table_sql(actual_dim))
                await self.db.db.execute(
                    self._graph_vec_table_sql(actual_dim))
                await self.db.db.commit()
            self._vec_dim = actual_dim
            self._vec_available = True
            self._vec_off_reason = None
            logger.info("SmartModule: sqlite-vec loaded (dim=%d, int8=%s)",
                        actual_dim, self._vec_int8)
            # Векторы построены текущим конфигом, только если таблицы свежие
            # или пересозданы; иначе НЕ активируем поколение (карантин A06).
            await self._register_index_generations(
                activate=(not vec_preexisting) or dim_mismatch
                or schema_rebuilt)   # MCA-07 D4/v18 + B-MCA07-1
            # EMBED-IDENTITY-COMPAT (§3.7): проба совместимости ДО
            # recovery/backfill — иначе уже запущенная сборка под новый fp
            # сожжёт ~316 вызовов до вердикта. Под process-lock, fail-open.
            await self._ensure_index_compat_inline()
            fire_and_forget(self.backfill_archive_vectors(), "backfill")
            fire_and_forget(self.backfill_graph_fact_vectors(), "backfill_graph")
            # ASAP-3.2 (T-4191, ADR-1028-5 D1/D2): building-поколение с
            # текущим fingerprint → resumable shadow rebuild (background,
            # НЕ блокирует startup; §7/§64/§85).
            fire_and_forget(self._recover_runtime_jobs(), "runtime_recovery")
            return True
        except Exception:
            self._vec_off_reason = "extension"
            logger.warning(
                "SmartModule: sqlite-vec unavailable — FTS5 fallback (R3)",
                exc_info=True,
            )
            return False

    def _vec_table_sql(self, dim: int) -> str:
        """66.6: DDL smart_archive — с int8-колонкой или float-only."""
        template = _VEC_TABLE_SQL_INT8 if self._vec_int8 else _VEC_TABLE_SQL
        return template.format(dim=dim)

    def _graph_vec_table_sql(self, dim: int) -> str:
        """66.6: DDL graph_facts_vec — с int8-колонкой или float-only."""
        template = _GRAPH_VEC_TABLE_SQL_INT8 if self._vec_int8 else _GRAPH_VEC_TABLE_SQL
        return template.format(dim=dim)

    async def _probe_vec_int8(self) -> bool:
        """66.6: дефенсив-проба vec_quantize_int8 (старые сборки sqlite-vec) —
        нет функции → float-only схема (честная деградация)."""
        try:
            cursor = await self.db.db.execute(
                "SELECT vec_quantize_int8('[0.0]', 'unit')")
            row = await cursor.fetchone()
            return row is not None
        except Exception:
            logger.warning(
                "SmartModule: vec_quantize_int8 unavailable — float-only (66.6)")
            return False

    async def _rebuild_vec_tables_if_needed(self) -> bool:
        """66.6: существующая float-only vec-таблица при включённом int8 →
        DROP (ALTER у vec0 нет; shadow-таблицы RENAME не переносятся) +
        пересоздание; данные восстанавливаются backfill'ом из кэша (64.4).

        Возвращает True, если хотя бы одна таблица была удалена (сигнал
        «векторы будут перестроены текущим конфигом» для A06-регистрации)."""
        if not self._vec_int8:
            return False
        dropped = False
        async with self.db.serialized():
            for table in ("smart_archive", "graph_facts_vec"):
                cursor = await self.db.db.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,))
                row = await cursor.fetchone()
                if row and row["sql"] and "embedding_i8" not in row["sql"]:
                    logger.warning(
                        "SmartModule: %s lacks embedding_i8 — rebuilding (66.6)", table)
                    await self.db.db.execute(f"DROP TABLE {table}")
                    dropped = True
            await self.db.db.commit()
        return dropped

    async def _vec_tables_preexisting(self) -> bool:
        """A06: существовала ли vec-таблица `smart_archive` ДО инициализации.

        Нужно, чтобы отличить «свежий индекс, векторы построены текущим
        конфигом» (можно активировать поколение) от «персистентные векторы
        неизвестного происхождения» (карантин до `mca-04b`). Неизвестно → True
        (консервативно)."""
        try:
            cursor = await self.db.db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name='smart_archive'")
            return (await cursor.fetchone()) is not None
        except Exception:
            return True

    def _identity_fingerprint(self, *, dims=None, model=None) -> str:
        """MCA-07 D4: текущий identity-fingerprint эмбеддингов (provider/
        model/dims/preprocessing/endpoint). ``model``/``dims`` переопределяются
        (напр. probe-факт. размерность)."""
        return embedding_identity_fingerprint(
            model=model,
            dims=(dims if dims is not None else
                  (self._vec_dim or hot.get("models.embedding_dim",
                                            settings.EMBEDDING_DIM))))

    async def _register_index_generations(self, *, activate: bool) -> None:
        """MCA-07 D4/v18 + B-MCA07-1 (A06): зарегистрировать поколение
        индексов для текущего fingerprint (REUSE `db.ensure_embedding_generation`).

        **Никогда не затирает существующее активное поколение** (оно описывает
        модель, построившую текущие векторы). ``activate=True`` — только когда
        векторы построены/перестроены ТЕКУЩИМ конфигом (свежий индекс или
        dimension/схема-rebuild); иначе — `building` (карантин до `mca-04b`).
        Fail-open."""
        if not mca_gates.retrieval_context_enabled():
            return
        ensure = getattr(self.db, "ensure_embedding_generation", None)
        if ensure is None:
            return
        fp = self._identity_fingerprint()
        # L-MCA07-1: lookup по fingerprint (использует idx_mca_eig_fingerprint) —
        # не плодим дубли `building` при повторных стартах в карантине.
        by_fp = getattr(self.db, "get_generation_by_fingerprint", None)
        for index_name in ("smart_archive", "graph_facts_vec"):
            try:
                if not activate and by_fp is not None:
                    if await by_fp(index_name, fp) is not None:
                        continue
                # EMBED-IDENTITY-COMPAT: пока совместимость не доказана
                # (needs probe) или уже принята — новое `building`-поколение
                # НЕ регистрируется: иначе рестарт создаёт target и запускает
                # полную перевекторизацию при смене только API-шлюза.
                if not activate:
                    try:
                        from services import embedding_control_plane as _ecp
                        compat = await _ecp.resolve_index_compat(
                            self.db, index_name, current_fp=fp,
                            current_dims=self._vec_dim)
                        if str(compat.get("state") or "") in (
                                _ecp.STATE_COMPATIBLE,
                                _ecp.STATE_INSUFFICIENT):
                            continue
                    except Exception:
                        pass
                await ensure(
                    index_name, fp,
                    provider=_embedding_provider(),
                    model=hot.get("models.embedding_model_name",
                                  settings.EMBEDDING_MODEL_NAME),
                    dims=self._vec_dim or hot.get("models.embedding_dim",
                                                  settings.EMBEDDING_DIM),
                    preprocessing_version=EMBEDDING_PREPROCESSING_VERSION,
                    endpoint_fingerprint=_endpoint_fingerprint(),
                    activate=activate)
            except Exception:
                logger.debug("SmartModule: ensure generation failed | index=%s",
                             index_name, exc_info=True)
        # §8.6 (ASAP 6): фоновая canary-проба текущего identity — drift
        # провайдера под тем же alias блокирует запись в ACTIVE (fail-soft).
        self._schedule_canary_probe()

    async def _index_generation_ok(self, index_name: str) -> bool:
        """Можно ли ОБСЛУЖИВАТЬ (читать) vec-индекс.

        SIMPLIFY 2026-11-24 (§1): гейт чтения и записи различаются. Чтение
        открыто и при `insufficient` на ACTIVE-поколении с равной живой
        размерностью: отсутствие формального допуска — не доказательство
        несовместимости, а FTS-only деградация всей памяти из-за ожидания
        вердикта недопустима. Запись смотрите `_index_generation_writable`:
        она строже (mixed-space в ACTIVE запрещён даже одним вектором)."""
        return (await self._generation_gate(index_name))[0]

    async def _index_generation_writable(self, index_name: str) -> bool:
        """Можно ли ПИСАТЬ новые векторы в live ACTIVE (строже чтения)."""
        return (await self._generation_gate(index_name))[1]

    async def _generation_gate(self, index_name: str) -> tuple[bool, bool]:
        """(reads_ok, writes_ok) — одно решение резолвера на вызов.

        MCA-07 D4/A06 + §8.1 (ASAP 6) + SIMPLIFY 2026-11-24. Gate OFF →
        (True, True) (legacy). Нет метода/записи → (True, True) (нечего
        гейтить: fail-open для тест-двойников/БД без реестра). Авторитет
        сёрвинга — **ACTIVE-поколение** (namespace 'default'): `active` с
        fingerprint текущего конфига → vec открыт; это позволяет controlled
        migration (§8.4/13E.1) держать target в `building*` НЕ закрывая
        сёрвинг old. Нет ACTIVE, но есть `building`-строка (preexisting-
        векторы, карантин A06) → FTS-only.

        `insufficient` (компетенция не доказана, но и не опровергнута):
        при ACTIVE-поколении и совпадающей размерности чтение остаётся
        открытым, запись — нет (text-only до вердикта). Доказанный
        `incompatible` (модель/размерность/preprocessing) и неизвестный
        провенанс без ACTIVE по-прежнему закрывают и чтение (FTS-only)."""
        if not mca_gates.retrieval_context_enabled():
            return True, True
        db = self.db
        get_active = getattr(db, "get_active_embedding_generation", None)
        get_latest = getattr(db, "get_latest_embedding_generation", None)
        latest = None
        try:
            if get_active is not None:
                latest = await get_active(index_name)
                if latest is None and get_latest is not None:
                    # карантин A06: ACTIVE нет, но building-строка с ТЕКУЩИМ
                    # конфигом может существовать (preexisting-векторы).
                    cand = await get_latest(index_name)
                    if cand is not None and \
                            str(cand.get("status") or "") != "active":
                        latest = cand
            elif get_latest is not None:
                latest = await get_latest(index_name)
        except Exception:
            return True, True
        if latest is None:
            return True, True
        current = self._identity_fingerprint()
        is_active = str(latest.get("status") or "") == "active"
        if is_active and str(latest.get("fingerprint") or "") == current:
            return True, True
        # EMBED-IDENTITY-COMPAT (23.10.2026): совместимость определяется MSI +
        # durable-допуском, а не совпадением URL/endpoint. Смена только
        # API-шлюза при той же модели не закрывает индекс (адаптер/квота/хост —
        # провенанс, не пространство). Без доказательства — прежний fail-safe.
        compat: dict | None = None
        try:
            from services import embedding_control_plane as _ecp
            if _ecp.adoption_enabled():
                compat = await _ecp.resolve_index_compat(
                    self.db, index_name, current_fp=current,
                    current_dims=self._vec_dim)
                state = str(compat.get("state") or "")
                if state == _ecp.STATE_COMPATIBLE:
                    _GEN_LOG_STATE.pop(index_name, None)
                    logger.info(
                        "SmartModule: embedding index serviceable | index=%s | "
                        "class=%s | compat=%s", index_name,
                        compat.get("class"), compat.get("reason_code"))
                    return True, True
                if state == _ecp.STATE_INSUFFICIENT and is_active and \
                        self._active_dims_match(latest):
                    # SIMPLIFY 2026-11-24 (§1): проба ещё не дала вердикт —
                    # это не «инвариант нарушен». Читаем существующий ACTIVE
                    # индекс (размерность совпадает), пишем text-only: новый
                    # вектор без доказанного пространства в ACTIVE не кладём.
                    marker = ("read_pending",
                              str(latest.get("fingerprint") or "")[:12])
                    if _GEN_LOG_STATE.get(index_name) != marker:
                        _GEN_LOG_STATE[index_name] = marker
                        logger.info(
                            "SmartModule: embedding reads served while "
                            "compatibility probe pending | index=%s | "
                            "reason=%s | writes=text-only", index_name,
                            compat.get("reason_code"))
                    return True, False
        except Exception:
            compat = None
        # ASAP-3.2 (§8/§67): BUILDING — ожидаемое состояние идущего rebuild,
        # НЕ «новая авария» на каждый вызов: первый WARNING → далее DEBUG
        # (коалесинг); повторный WARNING — при смене состояния или cooldown.
        # EMBED-REBUILD-MECHANISM (23.10.2026): «сборка идёт», «identity
        # сменилась» и «сборка провалилась» — РАЗНЫЕ состояния; одно
        # generic-сообщение снова прятало бы реальное состояние (B2 review).
        identity_changed = str(latest.get("fingerprint") or "") != current
        state = (str(latest.get("status") or ""),
                 str(latest.get("fingerprint") or "")[:12])
        now_mono = time.monotonic()
        prev = _GEN_LOG_STATE.get(index_name)
        cooldown = _gen_log_cooldown()
        if prev is not None and prev[0] == state and \
                (now_mono - prev[1]) < cooldown:
            # Коалесинг: hint берём из кэша — запрос к task_jobs НЕ повторяем
            # (gate вызывается на каждой записи, hot-path не утяжеляем).
            hint = prev[2] if len(prev) > 2 else ""
            logger.debug(
                "SmartModule: embedding generation not serviceable "
                "(coalesced) | index=%s | status=%s | gen_fp=%s new_fp=%s "
                "— FTS-only (A06)%s", index_name, latest.get("status"),
                str(latest.get("fingerprint"))[:12], current[:12], hint)
            return False, False
        hint = await self._generation_hint(index_name, latest,
                                           identity_changed=identity_changed,
                                           compat=compat)
        _GEN_LOG_STATE[index_name] = (state, now_mono, hint)
        logger.warning(
            "SmartModule: embedding generation not serviceable | index=%s | "
            "status=%s | gen_fp=%s new_fp=%s — FTS-only (A06)%s", index_name,
            latest.get("status"),
            str(latest.get("fingerprint"))[:12], current[:12], hint)
        _mca_rc.emit_stage_event(
            "retrieval", "skipped",
            reason_code="embedding_generation_changed",
            model=str(latest.get("model") or "")[:120])
        return False, False

    def _active_dims_match(self, row: dict | None) -> bool:
        """Размерность ACTIVE-поколения совпадает с живой размерностью.

        Только положительное равенство двух известных значений — доказательство,
        достаточное для чтения при `insufficient`; иначе reads остаются
        закрытыми (нельзя читать индекс другой размерности)."""
        try:
            stored = int((row or {}).get("dims") or 0)
            live = int(self._vec_dim or hot.get(
                "models.embedding_dim", settings.EMBEDDING_DIM) or 0)
        except Exception:
            return False
        return bool(stored and live and stored == live)

    async def _generation_hint(self, index_name: str, latest: dict, *,
                               identity_changed: bool,
                               compat: dict | None = None) -> str:
        """B2 (review 23.10.2026): честный хвост лога `not serviceable`.

        EMBED-IDENTITY-COMPAT: «сменился шлюз» и «пространство несовместимо» —
        РАЗНЫЕ состояния. Пока проба не доказала совместимость, писать
        «identity changed — rebuild required» нельзя (rebuild не нужен).

        Реестр не получает терминальный статус при провале сборки
        (`_handle_build_failure`/validation-failed пишут только `task_jobs`),
        поэтому «сборка идёт» и «сборка провалилась» различаются по последней
        durable-джобе. Запрос — только при эмиссии WARNING (раз в cooldown,
        результат кэшируется в `_GEN_LOG_STATE`), не на каждой записи.
        Никогда не бросает."""
        if compat is not None:
            state = str(compat.get("state") or "")
            if state == "insufficient":
                return (" | API gateway changed — compatibility probe pending "
                        f"({compat.get('reason_code') or 'insufficient'})")
            if state == "incompatible":
                return " | vectors incompatible — controlled migration required"
        if identity_changed:
            return " | identity changed — rebuild required"
        try:
            from services.graphrag_rebuild import (FAILED_BUILD_JOB_STATUSES,
                                                   latest_rebuild_job)
            job = await latest_rebuild_job(
                self.db, index_name, str(latest.get("fingerprint") or ""))
        except Exception:      # pragma: no cover — контракт не рвёт gate
            return " | build in progress"
        if job is None:
            # EVOL-010 (F6, дефект с 2.58.114): «durable job missing» был
            # ложной тревогой для smart_archive — источник
            # (`smart_archive_facts`) легитимно пуст (L3-архив не наполняется
            # при infinite retention), планировщик честно НЕ строит
            # (`SOURCE_EMPTY` → continue), а зомби-`building`-строка реестра
            # (зарегистрирована до D10/T-5255 guard'а пустого источника)
            # вечно выглядела как «потерянная джоба». Честная реконсиляция:
            # строка → `superseded` (БЕЗ удаления строк/векторов; появление
            # фактов → новое building-поколение штатно).
            if await self._index_source_empty(index_name):
                await self._reconcile_source_empty_building(index_name,
                                                            latest)
                return " | build pending — source empty (nothing to vectorize)"
            return " | build pending — durable job missing"
        job_status = str(job.get("status") or "")
        if job_status in FAILED_BUILD_JOB_STATUSES:
            reason = str(job.get("reason_code") or "") or job_status
            return f" | build failed — rebuild required ({reason})"
        job_gen = int(job.get("generation") or 0)
        row_gen = int(latest.get("generation") or 0)
        if job_gen and row_gen and job_gen < row_gen:
            return " | build pending — job for older generation"
        return " | build in progress"

    async def _index_source_empty(self, index_name: str) -> bool:
        """EVOL-010 (F6): пуст ли источник rebuild'а индекса? Reuse
        `graphrag_rebuild._source_empty` (та же eligible-семантика: graph_facts
        — с фильтром expires_at, smart_archive_facts — полный счёт). Fail-open:
        ошибка чтения → False («не пусто») — тревога «durable job missing»
        сохраняется, ложного «source empty» не возникает."""
        try:
            from services.graphrag_rebuild import _source_empty
            return bool(await _source_empty(self.db, index_name))
        except Exception:      # pragma: no cover — контракт не рвёт hint
            return False

    async def _reconcile_source_empty_building(self, index_name: str,
                                               latest: dict) -> None:
        """EVOL-010 (F6): зомби-`building`-поколение при пустом источнике и
        отсутствующей durable-джобе → честный терминал `superseded` через
        существующий §8.5 API (`supersede_building_generations`).

        Почему это безопасно: (1) векторы/строки источника НЕ трогаются —
        только статус реестра; (2) планировщик и так не строил бы
        (SOURCE_EMPTY → continue), джобы у строки никогда не появится;
        (3) появление фактов даёт новое building-поколение штатно
        (`register_embedding_target_generation` игнорирует только живые
        статусы, `superseded` — терминал). Никогда не бросает."""
        try:
            if str(latest.get("status") or "") not in (
                    "building", "building_target", "catching_up", "ready"):
                return
            supersede = getattr(self.db, "supersede_building_generations",
                                None)
            if supersede is None:      # тест-двойник/БД без реестра
                return
            changed = int(await supersede(index_name) or 0)
            if changed:
                _GEN_LOG_STATE.pop(index_name, None)   # честный WARN при
                # следующей проверке (новое состояние, не коалесинг старого)
                logger.info(
                    "SmartModule: source-empty building generations "
                    "reconciled → superseded | index=%s | rows=%d",
                    index_name, changed)
        except Exception:      # pragma: no cover — контракт не рвёт hint
            logger.debug(
                "SmartModule: source-empty reconciliation failed | index=%s",
                index_name, exc_info=True)

    async def _vec_write_allowed(self, index_name: str) -> bool:
        """§8.2/§8.6 (ASAP 6): можно ли ПИСАТЬ новые векторы в live ACTIVE
        таблицу индекса. Запись строже чтения: mixed-space в ACTIVE
        запрещён даже одним вектором.
        - fingerprint ACTIVE != текущий конфиг → нет (карантин A06/смена
          identity — target-generation строится отдельно, §8.4);
        - canary DRIFT (провайдер молча сменил space под тем же alias) →
          нет + коалисированное событие; факт остаётся в FTS/source
          (fail-soft, raw не теряется).
        Никогда не бросает."""
        if not self._vec_available:
            return False
        try:
            from services import embedding_control_plane as ecp
        except Exception:
            return True
        if not await self._index_generation_writable(index_name):
            return False
        fp = self._identity_fingerprint()
        try:
            if ecp.canary_blocks_writes(fp):
                ecp._note_canary_block_event(index_name, fp)
                return False
        except Exception:
            pass
        return True

    def _serving_route_space_matches(self) -> bool:
        """Совпадает ли модельное пространство фактически обслужившей ноги
        с configured identity (MSI), без сравнения host/provider/alias.

        SIMPLIFY 2026-11-24 (§1): провайдерный endpoint не входит в
        embedding-space. Совместимая резервная нога (та же модель/размерность/
        preprocessing) пишет вектор того же пространства, поэтому его можно
        класть в `embedding_cache` под configured identity и использовать для
        поиска; запрещена только запись вектора ДРУГОГО пространства.
        Нет metadata (legacy/cache-hit) → True (прежнее поведение: гейт уже
        применён маршрутом). Никогда не бросает."""
        try:
            from services import embedding_control_plane as ecp
            meta = ecp.last_served_credential()
            if not meta:
                return True
            profiles = ecp.resolve_embedding_profiles()
            alias = str(meta.get("alias") or "")
            profile = profiles.get(alias)
            model = str((profile.model if profile is not None
                         else meta.get("model")) or "")
            configured_model = str(hot.get(
                "models.embedding_model_name",
                settings.EMBEDDING_MODEL_NAME) or "")
            dims = int(self._vec_dim or hot.get(
                "models.embedding_dim", settings.EMBEDDING_DIM) or 0)
            if not model or not configured_model or not dims:
                return False
            return (ecp.model_space_identity(model=model, dimension=dims)
                    == ecp.model_space_identity(model=configured_model,
                                                dimension=dims))
        except Exception:
            return False

    async def _serving_route_write_allowed(self, index_name: str) -> bool:
        """P0 EMBED-503-FAILOVER: допуск в ACTIVE ФАКТИЧЕСКИ обслужившей ноги.

        `_vec_write_allowed` проверяет configured identity ДО embed. После
        5xx-failover ответ может прийти с другой connection (напр. Google
        fallback при apinet primary): существующий `resolve_index_compat`
        перепроверяется с route-override (space/conn/model фактической ноги).
        Допуск — по MSI: same model/revision/dims/task/preprocessing/params →
        compatible (PCI = провенанс, не гейт); реальное расхождение MSI →
        text-only + FTS. Нет metadata (cache-hit/legacy) или configured
        primary — прежний гейт уже применён. Никогда не бросает."""
        try:
            from services import embedding_control_plane as ecp
        except Exception:      # pragma: no cover — защитная ветка
            return True
        try:
            meta = ecp.last_served_credential()
            if not meta:
                return True                       # legacy/cache-hit/primary
            profiles = ecp.resolve_embedding_profiles()
            profile = profiles.get(str(meta.get("alias") or ""))
            if profile is None:
                profile = ecp.EmbeddingProfile(
                    alias=str(meta.get("alias") or ""),
                    base_url=str(meta.get("base_url") or ""),
                    model=str(meta.get("model") or ""),
                    quota_group=str(meta.get("quota_group") or ""))
            primary = profiles.get("primary")
            conn = ecp.connection_identity(profile)
            if primary is not None and conn == ecp.connection_identity(primary):
                return True                       # configured connection
            dims = int(self._vec_dim or hot.get(
                "models.embedding_dim",
                getattr(settings, "EMBEDDING_DIM", 0)) or 0)
            space = ecp.model_space_identity(model=profile.model,
                                             dimension=dims)
            key = (str(index_name), str(profile.alias), space, conn)
            now = time.monotonic()
            cached = self._serving_route_cache.get(key)
            if cached is not None and now - cached[1] < _SERVING_ROUTE_TTL_S:
                return cached[0]
            fp = embedding_identity_fingerprint(
                provider=_embedding_provider(profile.base_url),
                model=profile.model, dims=dims,
                preprocessing_version=EMBEDDING_PREPROCESSING_VERSION,
                endpoint_fingerprint=_endpoint_fingerprint(profile.base_url))
            compat = await ecp.resolve_index_compat(
                self.db, index_name, current_fp=fp, current_dims=dims,
                space_now=space, conn_now=conn, model_now=profile.model)
            allowed = (bool(compat.get("serviceable"))
                       and str(compat.get("state") or "")
                       == ecp.STATE_COMPATIBLE)
            self._serving_route_cache[key] = (allowed, now)
            if not allowed:
                from services.embedding_control_plane import (
                    coalesced_state_log)
                coalesced_state_log(
                    f"embed_route_not_admitted:{index_name}:{profile.alias}",
                    "SmartModule: fallback embed route not admitted — "
                    "fact stays text-only",
                    level=logging.WARNING, index=index_name,
                    alias=profile.alias,
                    provider=_embedding_provider(profile.base_url),
                    state=compat.get("state"),
                    reason=compat.get("reason_code"),
                    compat_class=compat.get("class"))
            return allowed
        except Exception:
            logger.debug(
                "SmartModule: serving-route admission check failed — "
                "text-only", exc_info=True)
            return False

    async def _ensure_index_compat_inline(self) -> None:
        """EMBED-IDENTITY-COMPAT (§3.7): один inline-probe на старте.

        Порядок frozen: резолвер → проба на СТАРЫХ векторах → adopt/cancel.
        Под process-`asyncio.Lock` (одна проба на процесс), никогда не
        бросает и не блокирует старт дольше одного embed-батча."""
        try:
            from services import embedding_control_plane as ecp
            if not ecp.adoption_enabled():
                return
            if not mca_gates.retrieval_context_enabled():
                return
        except Exception:      # pragma: no cover
            return
        global _COMPAT_INIT_LOCK
        if _COMPAT_INIT_LOCK is None:
            _COMPAT_INIT_LOCK = asyncio.Lock()
        async with _COMPAT_INIT_LOCK:
            fp = self._identity_fingerprint()
            for index_name in ("smart_archive", "graph_facts_vec"):
                try:
                    await ecp.ensure_index_compat(
                        self.db, index_name, current_fp=fp,
                        current_dims=self._vec_dim,
                        embed_fn=self._compat_probe_embed)
                except Exception:
                    logger.debug(
                        "SmartModule: compat probe failed | index=%s",
                        index_name, exc_info=True)

    async def _compat_probe_embed(self, texts) -> list[list[float]]:
        """Embed для пробы совместимости: штатный serving-путь, приоритет P2."""
        return await self._embed(list(texts), priority=_PRIO_REPAIR)

    def _schedule_canary_probe(self) -> None:
        """§8.6: фоновая canary-проба текущего identity (раз на процесс/TTL);
        DRIFT → блокировка записи в ACTIVE через `canary_blocks_writes`.
        Fire-and-forget, никогда не бросает, не блокирует startup."""
        try:
            from services import embedding_control_plane as ecp
            # EMBED-IDENTITY-COMPAT: пока вердикт совместимости не получен,
            # drift-canary по embedding_cache бессмысленна (эталоны нового
            # fp создаются новым же провайдером — «новое против нового»).
            if ecp.compat_pending():
                return
            fp = self._identity_fingerprint()
            if ecp.canary_verdict_cached(fp):
                return                      # свежий вердикт уже есть
            try:
                if not hot.get("flags.embedding_canary_enabled", True):
                    return
            except Exception:
                pass

            async def _probe():
                try:
                    await ecp.embedding_canary_check(
                        None, self.db, fp, embed_fn=self._embed)
                except Exception:
                    logger.debug("canary probe failed", exc_info=True)

            fire_and_forget(_probe(), "canary_probe")
        except Exception:
            logger.debug("canary probe schedule failed", exc_info=True)

    async def _embed(self, texts, *, priority=None) -> list[list[float]]:
        """64.4 (T-465): embedding_cache — батч-лукап SHA-256 → miss → API →
        write-back. Кэш покрывает ВСЕ вызовы _embed (probe/vector_search/
        memorize/backfill) — одна точка. Ошибки кэша НЕ блокируют (WARNING →
        обычный вызов API, 64.4). Ретраи 55.8 — внутри _embed_api.
        EMBED_CACHE_ENABLED=false → ровно старое поведение.
        ASAP-4: `priority` — класс трафика для контрол-плейна (P0 query /
        P1 write / P2 repair / P3 rebuild, spec §1 A.4); None → контекст/дефолт
        (P1)."""
        if not texts:
            return []
        # P0-EMBED-EMPTY (R247-DEP-N1): пустой/пробельный текст — не запрос к
        # провайдеру. Раньше `[""]`/`["   "]` уходили в POST /embeddings и
        # получали 400 у ВСЕХ ног (Google: "empty Part") — ноги парковались в
        # 60-секундный cooldown и последующие факты писались text-only. Здесь
        # (единственная точка embed для памяти) такой вход не обслуживается
        # сетью: пустой результат → существующая деградация вызывающего
        # (лексический путь для запроса, text-only для факта). Непустой
        # текст — прежний путь байт-в-байт.
        texts = list(texts)
        if not any(str(t or "").strip() for t in texts):
            logger.info("embed skipped | reason=empty_input | texts=%d",
                        len(texts))
            return []
        try:
            from services import embedding_control_plane as _ecp
            # P0 EMBED-503-FAILOVER: не наследовать provenance прошлого
            # API-вызова — cache-hit/legacy не обслуживались fallback-ногой.
            _ecp.clear_last_served_credential()
        except Exception:      # pragma: no cover — защитная ветка
            pass
        if not hot.get("flags.embed_cache_enabled", settings.EMBED_CACHE_ENABLED):
            return await self._embed_api(texts, priority=priority)
        cached, misses = await self._embed_cache_lookup(texts)
        # Epic 64: hit-rate диагностика — данные для решения «нужен ли кэш».
        logger.info("embed cache | hits=%d misses=%d", len(cached), len(misses))
        results: dict[str, list[float]] = dict(cached)
        if misses:
            fetched = await self._embed_api(misses, priority=priority)
            # SIMPLIFY 2026-11-24 (§1): кэш ключуется MSI configured identity;
            # совместимая fallback-нога (то же пространство) не портит его.
            if self._serving_route_space_matches():
                await self._embed_cache_store(misses, fetched)
            results.update(zip(misses, fetched))
        return [results[text] for text in texts]

    async def _embed_api(self, texts, *, priority=None) -> list[list[float]]:
        """R46-8 (55.8): ретраи 3× с backoff 1.0*2**n на любых ошибках embed
        (в т.ч. эпизодических 403) — поверх LLMClient-ретраев 429/5xx.
        Задача 3 (01.09.2026): диаг-логи попыток — тип/код ошибки (у
        LLMAuthError теперь есть обрезанное тело провайдера) + провайдер;
        финальный фейл логируется ERROR и пробрасывается (KNN→FTS-каскад
        решает деградацию ниже по стеку).

        ASAP-4 (T-4403, spec §1 A.2; ADR-1028-7 D1.2): при
        `EMBED_CONTROL_PLANE_ENABLED=ON` собственный 3-аттемпный цикл —
        ДЕМОНТИРОВАН как самостоятельная retry-policy: один logical request
        = одна orchestration policy (EmbeddingExecutor, attempt budget ≤4,
        quota-group cooldown, priorities P0–P3).         OFF → прежний цикл
        бит-в-бит (cascade llm_client 3×(3+2+2))."""
        from services.embedding_control_plane import control_plane_enabled
        if control_plane_enabled():
            from services import embedding_control_plane as ecp
            try:
                return await ecp.execute_embed(self.llm, list(texts),
                                               priority=priority)
            except Exception as exc:
                # MCA-17 (embeddings.index): терминал control-plane пути —
                # только НЕ-serviceability сбои (hard fail). CoolingDown/
                # BudgetExhausted — штатный paused-флоу (видим через batch-
                # breaker / состояние контрол-плейна), per-call событие —
                # спам, не эмитим. Fail-open, затем re-raise (поведение
                # вызывающих не меняется).
                if not _is_serviceability_error(exc):
                    fields = dict(stage="embed_api",
                                  error_json={"type": type(exc).__name__})
                    reason = _embed_fail_reason(exc)
                    if reason:
                        fields["reason_code"] = reason
                    _emit_mca("EMBED_API_FAILED", "failed", level="ERROR",
                              **fields)
                raise
        last_exc = None
        for attempt in range(_EMBED_RETRY_ATTEMPTS):
            try:
                return await self.llm.embed(texts)
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "embed attempt failed | attempt=%d/%d | error=%s",
                    attempt + 1, _EMBED_RETRY_ATTEMPTS,
                    f"{type(exc).__name__}: {exc}",
                )
                if attempt < _EMBED_RETRY_ATTEMPTS - 1:
                    await asyncio.sleep(_EMBED_RETRY_BACKOFF * (2 ** attempt))
        # MCA-17 (embeddings.index): терминал legacy-цикла — после исчерпания
        # всех попыток/ключей (до raise: KNN→FTS-каскад решает деградацию
        # ниже; здесь — видимый failed контракта §17).
        fields = dict(stage="embed_api", attempt=_EMBED_RETRY_ATTEMPTS,
                      error_json={"type": type(last_exc).__name__})
        reason = _embed_fail_reason(last_exc)
        if reason:
            fields["reason_code"] = reason
        _emit_mca("EMBED_API_FAILED", "failed", level="ERROR", **fields)
        logger.error(
            "embed failed after %d attempts | error=%s",
            _EMBED_RETRY_ATTEMPTS,
            f"{type(last_exc).__name__}: {last_exc}",
        )
        raise last_exc

    async def _embed_cache_lookup(self, texts) -> tuple[dict, list]:
        """Хиты {text: vector} + miss-тексты. НЕ бросает (любая ошибка БД →
        WARNING → все miss → API). Ленивый TTL-sweep; last_used_at продлевается
        ЛЕНИВО — только если старше _EMBED_TOUCH_SECONDS (64.4)."""
        try:
            now = time.time()
            ttl_seconds = (hot.get("limits.embed_cache_ttl_days", settings.EMBED_CACHE_TTL_DAYS) or 0) * 86400.0
            typed = mca_gates.retrieval_context_enabled()
            identity = self._identity_fingerprint() if typed else None
            async with self.db.serialized():
                await self.db.db.execute(
                    "DELETE FROM embedding_cache WHERE last_used_at < ?",
                    (now - ttl_seconds,),
                )
                # MCA-07 D4: типизированный ключ (identity) vs legacy
                # sha256(casefold+strip). Legacy-строки не матчатся новым
                # ключом → вытесняются TTL/LRU (не смешиваются).
                keys = [_embed_cache_key(text, identity_fingerprint=identity)
                        for text in texts]
                unique = list(dict.fromkeys(keys))
                placeholders = ",".join("?" for _ in unique)
                if typed:
                    cursor = await self.db.db.execute(
                        f"SELECT text_hash, vector, dim, last_used_at, "
                        f"identity_fingerprint FROM embedding_cache "
                        f"WHERE text_hash IN ({placeholders})", unique,
                    )
                else:
                    cursor = await self.db.db.execute(
                        f"SELECT text_hash, vector, dim, last_used_at "
                        f"FROM embedding_cache "
                        f"WHERE text_hash IN ({placeholders})", unique,
                    )
                rows = await cursor.fetchall()
                expected_dim = self._vec_dim or hot.get("models.embedding_dim", settings.EMBEDDING_DIM)
                by_hash: dict[str, list[float]] = {}
                touch: list[str] = []
                for row in rows:
                    if typed:
                        # A06: совпадение `dim` НЕ доказывает совместимость —
                        # требуется полный identity_fingerprint. `dim` остаётся
                        # defense-in-depth (spec §5): расхождение факт. длины
                        # вектора → miss (запишется заново).
                        if str(row["identity_fingerprint"] or "") != identity:
                            continue
                        if row["dim"] != expected_dim:
                            continue
                    elif row["dim"] != expected_dim:
                        continue                # dim-сдвиг (55.8) → miss, запишется заново
                    try:
                        vector = _unpack_vector(row["vector"])
                    except (ValueError, TypeError):
                        continue
                    if vector is None:
                        continue
                    by_hash[row["text_hash"]] = vector
                    if isinstance(row["vector"], str):
                        # Epic 64: ленивая миграция legacy JSON → float16 BLOB.
                        try:
                            await self.db.db.execute(
                                "UPDATE embedding_cache SET vector = ? "
                                "WHERE text_hash = ?",
                                (_pack_vector(vector), row["text_hash"]),
                            )
                        except Exception:
                            pass
                    if now - row["last_used_at"] > _EMBED_TOUCH_SECONDS:
                        touch.append(row["text_hash"])
                if touch:
                    touch_ph = ",".join("?" for _ in touch)
                    await self.db.db.execute(
                        f"UPDATE embedding_cache SET last_used_at = ? "
                        f"WHERE text_hash IN ({touch_ph})", (now, *touch),
                    )
                await self.db.db.commit()
            cached: dict[str, list[float]] = {}
            misses: list[str] = []
            for text, key in zip(texts, keys):
                if key in by_hash:
                    cached[text] = by_hash[key]
                else:
                    misses.append(text)
            return cached, misses
        except Exception:
            logger.warning(
                "SmartModule: embedding cache lookup failed — API path",
                exc_info=True,
            )
            return {}, list(texts)

    async def _embed_cache_store(self, texts, vectors) -> None:
        """Write-back + ленивый TTL-sweep + LRU-cap (EMBED_CACHE_MAX_ROWS).
        НЕ бросает (WARNING — кэш не блокирует, 64.4). Кэш хранит float.

        F0.5 (ADR-1025-5): весь многошаговый write идёт ОДНОЙ логической
        транзакцией через публичный `Database.write_transaction` (single-writer
        + bounded retry); сырой `self.db.db` устранён (T-2449)."""
        try:
            now = time.time()
            ttl_seconds = (hot.get("limits.embed_cache_ttl_days", settings.EMBED_CACHE_TTL_DAYS) or 0) * 86400.0
            max_rows = (hot.get("limits.embed_cache_max_rows", settings.EMBED_CACHE_MAX_ROWS) or 0)
            typed = mca_gates.retrieval_context_enabled()
            identity = self._identity_fingerprint() if typed else None
            provider = _embedding_provider() if typed else None
            model = (hot.get("models.embedding_model_name",
                             settings.EMBEDDING_MODEL_NAME) if typed else None)
            endpoint_fp = _endpoint_fingerprint() if typed else None
            preproc = EMBEDDING_PREPROCESSING_VERSION if typed else None

            async def _body(conn):
                await conn.execute(
                    "DELETE FROM embedding_cache WHERE last_used_at < ?",
                    (now - ttl_seconds,),
                )
                cursor = await conn.execute(
                    "SELECT COUNT(*) AS c FROM embedding_cache")
                count = (await cursor.fetchone())["c"]
                if count + len(texts) > max_rows:
                    keep = max(0, max_rows - len(texts))
                    await conn.execute(
                        "DELETE FROM embedding_cache WHERE text_hash NOT IN "
                        "(SELECT text_hash FROM embedding_cache "
                        "ORDER BY last_used_at DESC LIMIT ?)", (keep,),
                    )
                for text, vector in zip(texts, vectors):
                    if typed:
                        await conn.execute(
                            "INSERT INTO embedding_cache "
                            "(text_hash, text, vector, dim, created_at, "
                            "last_used_at, provider, model, "
                            "preprocessing_version, endpoint_fingerprint, "
                            "identity_fingerprint) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                            "ON CONFLICT(text_hash) DO UPDATE SET "
                            "text = excluded.text, vector = excluded.vector, "
                            "dim = excluded.dim, "
                            "last_used_at = excluded.last_used_at, "
                            "provider = excluded.provider, "
                            "model = excluded.model, "
                            "preprocessing_version = excluded.preprocessing_version, "
                            "endpoint_fingerprint = excluded.endpoint_fingerprint, "
                            "identity_fingerprint = excluded.identity_fingerprint",
                            (_embed_cache_key(text,
                                              identity_fingerprint=identity),
                             text, _pack_vector(vector), len(vector), now, now,
                             provider, model, preproc, endpoint_fp, identity),
                        )
                        continue
                    await conn.execute(
                        "INSERT INTO embedding_cache "
                        "(text_hash, text, vector, dim, created_at, last_used_at) "
                        "VALUES (?, ?, ?, ?, ?, ?) "
                        "ON CONFLICT(text_hash) DO UPDATE SET "
                        "text = excluded.text, vector = excluded.vector, "
                        "dim = excluded.dim, last_used_at = excluded.last_used_at",
                        (_embed_cache_key(text), text, _pack_vector(vector),
                         len(vector), now, now),
                    )

            tx = getattr(self.db, "write_transaction", None)
            if tx is not None:
                await tx(_body, op_name="embed_cache_store")
            else:
                # Фолбэк (тестовые двойники без публичного API) — не молчаливо.
                logger.warning(
                    "SmartModule: Database.write_transaction отсутствует — "
                    "сырой путь (тестовый двойник?)")
                try:
                    await _body(self.db.db)
                    await self.db.db.commit()  # mca01-write-fallback: тестовый двойник без write_transaction
                except Exception:
                    try:
                        await self.db.db.rollback()
                    except Exception:
                        pass
                    raise
        except Exception:
            logger.warning("SmartModule: embedding cache store failed",
                           exc_info=True)

    async def _ensure_vec_retry(self) -> bool:
        """55.8: если vec выключен ИЗ-ЗА EMBED-фейла (не extension) и прошёл
        _VEC_REACTIVATE_INTERVAL — повторный probe; успех → создание vec-таблиц
        (модуль уже загружен в коннекшн) + backfill. Вызывается в начале
        vector_search() и _search_graph_facts(). Lock против гонок."""
        if self._vec_available or self._vec_off_reason != "embed":
            return self._vec_available
        if time.monotonic() - self._embed_degraded_at < _VEC_REACTIVATE_INTERVAL:
            return False
        async with self._reactivate_lock:
            if self._vec_available:
                return True
            try:
                vectors = await self._embed(["probe"], priority=_PRIO_REPAIR)
                actual_dim = len(vectors[0]) if vectors and vectors[0] else None
            except Exception as exc:
                self._embed_degraded_at = time.monotonic()
                logger.warning("SmartModule: vec re-probe failed (%s) — still FTS5", exc)
                return False
            if actual_dim is None:
                return False
            vec_preexisting = await self._vec_tables_preexisting()
            try:
                async with self.db.serialized():
                    self._vec_int8 = bool(hot.get("flags.vec_int8_enabled", settings.VEC_INT8_ENABLED)) and \
                        await self._probe_vec_int8()
                    schema_rebuilt = await self._rebuild_vec_tables_if_needed()
                    await self.db.db.execute(self._vec_table_sql(actual_dim))
                    await self.db.db.execute(self._graph_vec_table_sql(actual_dim))
                    await self.db.db.commit()
            except Exception:
                logger.warning("SmartModule: vec tables recreate failed", exc_info=True)
                return False
            self._vec_dim = actual_dim
            self._vec_available = True
            self._vec_off_reason = None
            logger.info("SmartModule: vec reactivated after embed recovery | dim=%d",
                        actual_dim)
            await self._register_index_generations(
                activate=(not vec_preexisting) or schema_rebuilt)   # MCA-07 D4/v18
            fire_and_forget(self.backfill_archive_vectors(), "backfill")
            fire_and_forget(self.backfill_graph_fact_vectors(), "backfill_graph")
            fire_and_forget(self._recover_runtime_jobs(), "runtime_recovery")
            # F8 (§15.5): факт реактивации — в панель backlog (R17-safe).
            try:
                from services.embedding_control_plane import note_backfill_progress
                note_backfill_progress(last_recovery_ts=int(time.time()),
                                       last_reprobe_ts=int(time.time()))
            except Exception:      # контракт не рвёт реактивацию
                pass
            return True

    async def _text_only_backlog_counts(self) -> dict:
        """F8 (§28.19): живые счётчики text-only backlog (факты без vec-строк).
        Vec-таблиц нет → None (честно «неизвестно», не 0). Никогда не бросает."""
        out = {"archive": None, "graph": None}
        try:
            cursor = await self.db.db.execute(
                "SELECT COUNT(*) AS c FROM smart_archive_facts WHERE id NOT "
                "IN (SELECT fact_id FROM smart_archive)")
            row = await cursor.fetchone()
            out["archive"] = int(row["c"]) if row else None
        except Exception:
            out["archive"] = None
        try:
            cursor = await self.db.db.execute(
                "SELECT COUNT(*) AS c FROM graph_facts WHERE id NOT IN "
                "(SELECT fact_id FROM graph_facts_vec) AND (expires_at IS "
                "NULL OR expires_at > ?)", (int(time.time()),))
            row = await cursor.fetchone()
            out["graph"] = int(row["c"]) if row else None
        except Exception:
            out["graph"] = None
        return out

    async def embed_recovery_tick(self) -> dict:
        """F8 (E4/§28.19): периодический re-probe embed-деградации и backfill
        text-only backlog БЕЗ read-трафика. Вызывается из maintenance tick
        (`memory_maintenance._tick_embed_recovery`, каждые 600 c):

        * vec off ИЗ-ЗА embed (`_vec_off_reason == "embed"`) → та же
          `_ensure_vec_retry` (реактивация + fire_and_forget backfill) —
          покрытие случая «нет read-трафика после сбоя»;
        * vec жив, но есть text-only backlog (деградация embed при живом vec,
          факты сохранены без векторов) → bounded backfill
          (`backfill_archive_vectors` + `backfill_graph_fact_vectors`,
          потолок `_BACKFILL_MAX_FACTS` за вызов) не чаще
          `_EMBED_BACKFILL_TICK_INTERVAL`.

        Прогресс — в ecp.BACKFILL_STATE (панель §15.5) + INFO-лог. Возвращает
        R17-safe статус; НИКОГДА не бросает."""
        out = {"probed": False, "recovered": False, "backfilled": 0,
               "backlog_archive": None, "backlog_graph": None, "skipped": ""}
        try:
            if not self._vec_available:
                if self._vec_off_reason != "embed":
                    out["skipped"] = "vec_off_extension"
                    return out
                out["probed"] = True
                out["recovered"] = bool(await self._ensure_vec_retry())
                return out
            now = time.monotonic()
            if now - self._embed_backfill_probe_last < \
                    _EMBED_BACKFILL_TICK_INTERVAL:
                out["skipped"] = "cadence"
                return out
            self._embed_backfill_probe_last = now
            backlog = await self._text_only_backlog_counts()
            out["backlog_archive"] = backlog.get("archive")
            out["backlog_graph"] = backlog.get("graph")
            try:
                from services.embedding_control_plane import note_backfill_progress
                note_backfill_progress(
                    last_reprobe_ts=int(time.time()),
                    backlog_archive=backlog.get("archive"),
                    backlog_graph=backlog.get("graph"))
            except Exception:      # контракт не рвёт тик
                pass
            total = sum(v for v in backlog.values() if v)
            if total <= 0:
                return out
            processed = await self.backfill_archive_vectors()
            processed += await self.backfill_graph_fact_vectors()
            out["backfilled"] = int(processed)
            if processed:
                logger.info(
                    "SmartModule embed recovery tick: backfill processed=%d "
                    "| backlog_archive=%s backlog_graph=%s",
                    processed, backlog.get("archive"), backlog.get("graph"))
            return out
        except Exception:
            logger.warning("SmartModule embed recovery tick failed",
                           exc_info=True)
            return out

    async def backfill_archive_vectors(self) -> int:
        """R46-8 (55.8): re-embedding фактов L3 без векторов (dim-сдвиг/403-эпизод).
        Батчи _BACKFILL_BATCH, потолок _BACKFILL_MAX_FACTS за вызов; существующие
        vec-строки НЕ дублируются (existence-check). НЕ бросает.
        §8.6 (ASAP 6): generation/canary gate — mixed-space writes в ACTIVE
        запрещены (facts остаются в FTS/source до promotion)."""
        if not self._vec_available:
            return 0
        if not await self._vec_write_allowed("smart_archive"):
            return 0
        try:
            cursor = await self.db.db.execute(
                "SELECT id, fact, chat_id FROM smart_archive_facts "
                "WHERE id NOT IN (SELECT fact_id FROM smart_archive) LIMIT ?",
                (_BACKFILL_MAX_FACTS,))
            rows = await cursor.fetchall()
            processed = 0
            for start in range(0, len(rows), _BACKFILL_BATCH):
                batch = rows[start:start + _BACKFILL_BATCH]
                # P0-EMBED-EMPTY (R247-DEP-N1): пустая строка в БД не имеет
                # вектора — из embed-батча исключается (zip остаётся
                # выровненным), строка остаётся в FTS/source.
                batch = [row for row in batch
                         if str(row["fact"] or "").strip()]
                if not batch:
                    continue
                try:
                    vectors = await self._embed(
                        [row["fact"] for row in batch], priority=_PRIO_REPAIR)
                except Exception as exc:
                    # EVOL-010: честный класс сбоя вместо безусловного
                    # «deferred»: детерминированная ошибка кода — СТОП с
                    # traceback (ретраи бесполезны, чинится деплоем), а
                    # transport/квота — штатная отсрочка до следующего тика.
                    if _is_embed_code_defect(exc):
                        logger.error(
                            "SmartModule backfill: embed failed — code "
                            "defect (%s) — backfill stopped | processed=%d",
                            type(exc).__name__, processed, exc_info=True)
                    else:
                        logger.warning(
                            "SmartModule backfill: embed failed — deferred "
                            "(%s) | processed=%d", type(exc).__name__,
                            processed)
                    break
                if not await self._serving_route_write_allowed("smart_archive"):
                    logger.warning(
                        "SmartModule backfill: fallback route not admitted — "
                        "deferred | processed=%d", processed)
                    break
                async with self.db.serialized():
                    for row, vector in zip(batch, vectors):
                        # Epic 60 (64.4): existence-check ПЕРЕД INSERT — гонка с
                        # purge/параллельной записью (кэш эмбеддингов добавляет
                        # DB-кругляки — бэкфилл может догнать уже вставленную или
                        # уже удалённую строку; UNIQUE/orphan-дубль недопустимы).
                        cursor = await self.db.db.execute(
                            "SELECT id FROM smart_archive_facts WHERE id = ? "
                            "AND id NOT IN (SELECT fact_id FROM smart_archive)",
                            (row["id"],))
                        if await cursor.fetchone() is None:
                            continue
                        # 66.6 (T-484): int8-схема — две колонки.
                        if self._vec_int8:
                            await self.db.db.execute(
                                "INSERT INTO smart_archive(rowid, fact_id, chat_id, "
                                "embedding, embedding_i8) VALUES (?, ?, ?, ?, "
                                "vec_quantize_int8(?, 'unit'))",
                                (row["id"], row["id"], row["chat_id"],
                                 json.dumps(vector), json.dumps(vector)))
                        else:
                            await self.db.db.execute(
                                "INSERT INTO smart_archive(rowid, fact_id, chat_id, "
                                "embedding) VALUES (?, ?, ?, ?)",
                                (row["id"], row["id"], row["chat_id"],
                                 json.dumps(vector)))
                    await self.db.db.commit()
                processed += len(batch)
            if processed:
                logger.info("SmartModule backfill: re-embedded %d facts", processed)
                try:
                    from services.embedding_control_plane import note_backfill_progress
                    note_backfill_progress(last_backfill_ts=int(time.time()),
                                           last_processed_archive=int(processed))
                except Exception:      # контракт не рвёт backfill
                    pass
            return processed
        except Exception:
            logger.warning("SmartModule backfill: failed", exc_info=True)
            return 0

    async def backfill_graph_fact_vectors(self) -> int:
        """66.6 (T-484): re-embedding graph_facts без vec-строк (rebuild int8-
        таблицы / dim-сдвиг). Кэш эмбеддингов (64.4) делает это дешёвым — БЕЗ
        повторных API-вызовов. Те же батчи/потолок, что у архива (55.8). НЕ
        бросает. §8.6 (ASAP 6): generation/canary gate — mixed-space writes
        в ACTIVE запрещены (facts остаются в FTS/source до promotion)."""
        if not self._vec_available:
            return 0
        if not await self._vec_write_allowed("graph_facts_vec"):
            return 0
        try:
            now = int(time.time())
            cursor = await self.db.db.execute(
                "SELECT id, fact, chat_id, origin, expires_at FROM graph_facts "
                "WHERE id NOT IN (SELECT fact_id FROM graph_facts_vec) "
                "AND (expires_at IS NULL OR expires_at > ?) LIMIT ?",
                (now, _BACKFILL_MAX_FACTS))
            rows = await cursor.fetchall()
            processed = 0
            for start in range(0, len(rows), _BACKFILL_BATCH):
                batch = rows[start:start + _BACKFILL_BATCH]
                # P0-EMBED-EMPTY (R247-DEP-N1): пустая строка в БД не имеет
                # вектора — из embed-батча исключается (zip остаётся
                # выровненным), строка остаётся в FTS/source.
                batch = [row for row in batch
                         if str(row["fact"] or "").strip()]
                if not batch:
                    continue
                try:
                    vectors = await self._embed(
                        [row["fact"] for row in batch], priority=_PRIO_REPAIR)
                except Exception as exc:
                    # EVOL-010: честный класс сбоя вместо безусловного
                    # «deferred» (детерминированная ошибка кода — СТОП с
                    # traceback, transport/квота — отсрочка до тика).
                    if _is_embed_code_defect(exc):
                        logger.error(
                            "SmartModule graph backfill: embed failed — "
                            "code defect (%s) — backfill stopped | "
                            "processed=%d", type(exc).__name__, processed,
                            exc_info=True)
                    else:
                        logger.warning(
                            "SmartModule graph backfill: embed failed — "
                            "deferred (%s) | processed=%d",
                            type(exc).__name__, processed)
                    break
                if not await self._serving_route_write_allowed(
                        "graph_facts_vec"):
                    logger.warning(
                        "SmartModule graph backfill: fallback route not "
                        "admitted — deferred | processed=%d", processed)
                    break
                async with self.db.serialized():
                    for row, vector in zip(batch, vectors):
                        cursor = await self.db.db.execute(
                            "SELECT id FROM graph_facts WHERE id = ? "
                            "AND id NOT IN (SELECT fact_id FROM graph_facts_vec)",
                            (row["id"],))
                        if await cursor.fetchone() is None:
                            continue
                        await self._insert_graph_vec_row(
                            row["id"], row["chat_id"], row["fact"], row["origin"],
                            row["expires_at"], vector)
                    await self.db.db.commit()
                processed += len(batch)
            if processed:
                logger.info("SmartModule graph backfill: re-embedded %d facts",
                            processed)
                try:
                    from services.embedding_control_plane import note_backfill_progress
                    note_backfill_progress(last_backfill_ts=int(time.time()),
                                           last_processed_graph=int(processed))
                except Exception:      # контракт не рвёт backfill
                    pass
            return processed
        except Exception:
            logger.warning("SmartModule graph backfill: failed", exc_info=True)
            return 0

    async def _recover_runtime_jobs(self) -> None:
        """ASAP-3.2 (T-4191, ADR-1028-5 D2): startup-recovery GraphRAG
        shadow rebuild — building-поколение с текущим fingerprint →
        resume/checkpoint (background, НЕ блокирует startup — §7/§85).
        Durable media jobs recovery (§30) — в bot.on_startup (не зависит от
        summary-гейта). Fail-open; вызывается ТОЛЬКО через fire_and_forget."""
        try:
            from services.graphrag_rebuild import (maybe_schedule_rebuilds,
                                                   start_resume_ticker)
            # D10/T-5255: периодический тик future-resume — стартует один раз
            # на процесс (идемпотентно), переживает рестарты (durable-состояние
            # в task_jobs/реестре; в окне cooldown тик — no-op).
            start_resume_ticker(self)
            await maybe_schedule_rebuilds(self)
        except Exception:
            logger.warning("SmartModule: graphrag rebuild schedule failed",
                           exc_info=True)

    async def _insert_graph_vec_row(self, fact_id, chat_id, fact, origin,
                                    expires_at, vector) -> None:
        """66.6: INSERT vec-строки graph_facts_vec (float-канон + int8-coarse
        при включённом int8)."""
        if self._vec_int8:
            await self.db.db.execute(
                "INSERT INTO graph_facts_vec(rowid, fact_id, chat_id, origin, "
                "expires_at, embedding, embedding_i8) VALUES (?, ?, ?, ?, ?, ?, "
                "vec_quantize_int8(?, 'unit'))",
                (fact_id, fact_id, chat_id, origin, expires_at,
                 json.dumps(vector), json.dumps(vector)))
        else:
            await self.db.db.execute(
                "INSERT INTO graph_facts_vec(rowid, fact_id, chat_id, origin, "
                "expires_at, embedding) VALUES (?, ?, ?, ?, ?, ?)",
                (fact_id, fact_id, chat_id, origin, expires_at,
                 json.dumps(vector)))

    @property
    def vec_available(self) -> bool:
        return self._vec_available

    # ── L1 window ──────────────────────────────────────────────

    async def get_window_messages(self, chat_id: int) -> list:
        """L1: messages within SUMMARY_WINDOW_HOURS, one SQL pass.

        Окно — быстрый КАНДИДАТНЫЙ хвост (UR-09), его лимит по строкам не
        является информационным потолком модели.

        UNIFIED-REPLY UR-12: условие обновления running summary больше НЕ
        зависит от `CHAT_CONTEXT_FILL_RATIO` × числа строк. Конспект
        запускается, когда появились содержательные сообщения, которые иначе
        ВЫТЕСНЯЮТСЯ из рабочего контекста (непокрытый watermark'ом диапазон
        больше живого verbatim-хвоста), и не пересобирается на неизменившемся
        диапазоне (проверка watermark + source range)."""
        # N4: window_hours — or 0 (None из кэша → 0 = без окна, не падаем)
        since = int(time.time()) - int((hot.get(
            "limits.summary_window_hours", settings.SUMMARY_WINDOW_HOURS) or 0) * 3600)
        _max_win = await _chat_limit(
            chat_id, "limits.summary_max_window_messages",
            hot.get("limits.summary_max_window_messages",
                    settings.SUMMARY_MAX_WINDOW_MESSAGES))
        rows = await self.db.get_smart_window(
            chat_id, since, (_max_win or 0)
        )
        logger.info(
            "SmartModule L1: window_size=%d | chat_id=%s | since_ts=%d",
            len(rows), chat_id, since,
        )
        # T-619: флаг бегущего конспекта — горячая точка (фолбек settings).
        # F-14 (S1, spec §4.2): гейт через chat_summary_enabled — ЛС не
        # наследует глобальный ON (саммари в ЛС по умолчанию OFF).
        working_window = _working_window_messages()
        if rows and len(rows) > working_window and \
                await chat_summary_enabled(chat_id):
            try:
                current = await self.db.get_running_summary(chat_id, time.time())
                watermark = (int(current["window_end_ts"] or 0)
                             if current is not None else 0)
                decision = running_summary_decision(
                    rows, watermark_ts=watermark,
                    working_window_messages=working_window)
                if decision["refresh"]:
                    self._schedule_running_summary(chat_id, rows)
                else:
                    logger.debug(
                        "SmartModule L1: summary refresh skipped | chat_id=%s "
                        "| reason=%s | uncovered=%d | working=%d",
                        chat_id, decision["reason_code"],
                        decision["uncovered_messages"], working_window)
            except Exception:
                logger.warning(
                    "SmartModule L1: running summary trigger check failed | chat_id=%s",
                    chat_id, exc_info=True,
                )
        return rows

    def _schedule_running_summary(self, chat_id: int, rows: list) -> None:
        """MCA-07 (T-3850, D8): запуск сводки.

        ON `MCA_SUMMARY_SINGLEFLIGHT_ENABLED` → singleflight/coalescing через
        REUSE `TaskSupervisor` (coalesce_key per chat; одинаковую сводку на
        каждый read не запускаем). OFF → прежний fire-and-forget (baseline)."""
        if not mca_gates.summary_singleflight_enabled():
            fire_and_forget(
                self._build_running_summary(chat_id, rows), "running_summary")
            return
        try:
            from services.task_supervisor import (
                QueueFullError, get_task_supervisor,
            )
        except Exception:
            fire_and_forget(
                self._build_running_summary(chat_id, rows), "running_summary")
            return
        supervisor = get_task_supervisor()

        async def _run():
            try:
                await supervisor.run(
                    lambda: self._build_running_summary(chat_id, rows),
                    owner="summary", kind="secondary",
                    coalesce_key=f"running_summary:{chat_id}",
                    emit_event=False)
            except QueueFullError:
                logger.info("running summary: queue full — skipped | chat=%s",
                            chat_id)
            except Exception:
                logger.warning(
                    "running summary: singleflight run failed | chat=%s",
                    chat_id, exc_info=True)

        fire_and_forget(_run(), "running_summary")

    async def _build_running_summary(self, chat_id: int, rows: list) -> None:
        """Обёртка MCA-17 (summary.window): start + терминальный outcome
        `SUMMARY_WINDOW_BUILD` вокруг сборки (`_build_running_summary_impl`).
        Fail-open: ошибка эмиссии не влияет на сборку; исключения пробрасываются
        как раньше (fire_and_forget ловит)."""
        _t0 = time.perf_counter()
        _emit_mca("SUMMARY_WINDOW_BUILD", "start",
                  chat_id=chat_id, stage="build")
        try:
            status = await self._build_running_summary_impl(chat_id, rows)
        except LLMError as exc:
            _emit_mca("SUMMARY_WINDOW_BUILD", "failed", level="WARN",
                      chat_id=chat_id, stage="build",
                      reason_code="model_unavailable",
                      duration_ms=int((time.perf_counter() - _t0) * 1000),
                      error_json={"type": type(exc).__name__})
            raise
        except Exception as exc:
            _emit_mca("SUMMARY_WINDOW_BUILD", "failed", level="ERROR",
                      chat_id=chat_id, stage="build",
                      duration_ms=int((time.perf_counter() - _t0) * 1000),
                      error_json={"type": type(exc).__name__})
            raise
        outcome, reason = {
            "success": ("success", None),
            "skipped_stale": ("skipped", "summary_stale_dropped"),
            "skipped_empty": ("skipped", "parse_error"),
            "skipped_no_head": ("skipped", "no_new_contribution"),
            # ASAP-VISION-SYNC-01 §4: медиа окна ещё распознаётся — конспект
            # отложен (терминальный статус фонового потребителя, БЕЗ сообщения
            # в чат). Повтор произойдёт при следующем чтении окна.
            "skipped_media_pending": ("skipped", "vision_deferred"),
        }.get(str(status), ("success", None))
        fields = dict(chat_id=chat_id, stage="build",
                      duration_ms=int((time.perf_counter() - _t0) * 1000))
        if reason:
            fields["reason_code"] = reason
        _emit_mca("SUMMARY_WINDOW_BUILD", outcome, **fields)

    async def _build_running_summary_impl(self, chat_id: int,
                                          rows: list) -> str:
        """64.6 (T-467): head окна → COMPRESS_PROMPT (канон-сосед R11 — новый
        промпт НЕ вводим); хвост CHAT_RUNNING_SUMMARY_TAIL — ДОСЛОВНО
        tail-блоком в тот же запрос. Результат → UPSERT в chat_running_summary
        (TTL RUNNING_SUMMARY_TTL_MINUTES — пишется, при чтении НЕ «убивает»,
        E4/T-806). LLMError → WARNING (fire_and_forget ловит). Вызывается
        ТОЛЬКО из fire_and_forget.
        Раунд 8 (E2/T-804, spec §3.E2.2): ПРЕДЫДУЩИЙ level-1 читается ДО
        upsert (после перезаписи его уже не достать), а после успешного
        upsert ПРЕДЫДУЩИЙ L1 сжимается в level 2 (wide) отдельной
        fire-and-forget-задачей _build_level2 — progressive summarization.
        MCA-17: возвращает статус исхода для терминального события
        `SUMMARY_WINDOW_BUILD` (success / skipped_stale / skipped_empty /
        skipped_no_head)."""
        # E2: prev-L1 (до перезаписи) — кандидат на сжатие в level 2.
        prev_l1 = None
        try:
            prev_l1 = await self.db.get_running_summary(chat_id, time.time())
        except Exception:
            logger.warning(
                "running summary: prev-L1 read failed — level2 skipped "
                "| chat_id=%s", chat_id, exc_info=True)
        tail = (hot.get("limits.chat_running_summary_tail", settings.CHAT_RUNNING_SUMMARY_TAIL) or 0)
        head, tail_rows = rows[:-tail], rows[-tail:]
        if not head:
            return "skipped_no_head"       # нечего сжимать — конспект не нужен
        # ASAP-VISION-SYNC-01 §4: конспект окна — ДОЛГОВРЕМЕННАЯ запись о
        # разговоре. Пока анализ любого изображения окна (head+ tail уходят в
        # один запрос) не готов, писать конспект нельзя: `pending` не
        # доказательство содержимого, а конспект «замораживает» окно (позже
        # готовый OCR в него уже не попадёт). Терминальный отказ НЕ блокирует:
        # конспект честно сохраняет только доступный текст.
        window_media = await visual_window_state(self.db, chat_id, rows,
                                                 consumer="summary")
        if window_media["pending"]:
            _mca_rc.emit_stage_event("summary", "skipped",
                                     reason_code="vision_deferred",
                                     chat_id=chat_id)
            logger.info("running summary: media pending — deferred | "
                        "chat_id=%s | pending=%d | failed=%d", chat_id,
                        len(window_media["pending"]),
                        len(window_media["failed"]))
            return "skipped_media_pending"
        media_evidence = window_media["ready"] or None
        head_text = _build_batch_text(head, skip_empty=True,
                                      media_evidence=media_evidence)
        if len(head_text) > _RUNNING_SUMMARY_HEAD_MAX_CHARS:
            head_text = head_text[-_RUNNING_SUMMARY_HEAD_MAX_CHARS:]
        tail_text = _build_batch_text(tail_rows, skip_empty=True,
                                      media_evidence=media_evidence)
        user_content = head_text
        if tail_text:
            user_content += "\n\n=== последние сообщения дословно ===\n" + tail_text
        compress_prompt = hot.get("prompts.compress_system_prompt", COMPRESS_PROMPT)
        raw = await self.llm.generate([
            {"role": "system", "content": compress_prompt},
            {"role": "user", "content": user_content},
        ], **task_call_kwargs("memory.compress"))
        summary = str(raw or "").strip()
        if not summary:
            logger.warning("running summary: empty result | chat_id=%s", chat_id)
            return "skipped_empty"
        now = time.time()
        # MCA-07 D8/A03: CAS — поздний старый запрос НЕ перезаписывает новую
        # версию (written=False). OFF-гейт внутри upsert → всегда True.
        written = await self.db.upsert_running_summary(
            chat_id, summary, rows[0]["timestamp"], rows[-1]["timestamp"],
            len(rows), now, now + (hot.get("limits.running_summary_ttl_minutes", settings.RUNNING_SUMMARY_TTL_MINUTES) or 0) * 60.0)
        if written is False:
            _mca_rc.emit_stage_event("summary", "skipped",
                                     reason_code="summary_stale_dropped",
                                     chat_id=chat_id)
            logger.info("running summary: stale dropped (CAS) | chat_id=%s",
                        chat_id)
            return "skipped_stale"
        logger.info("running summary: built | chat_id=%s | chars=%d",
                    chat_id, len(summary))
        # E2/T-804: ПРЕДЫДУЩИЙ L1 (до перезаписи) — кандидат на сжатие в
        # level 2 (wide); порог raw_count и highwater-условие проверяются
        # внутри _build_level2 (до LLM-вызова). Первый конспект чата
        # (prev_l1 is None) L2 не строит — сжимать нечего.
        if prev_l1 is not None:
            fire_and_forget(self._build_level2(chat_id, prev_l1), "level2")
        return "success"

    async def _build_level2(self, chat_id: int, prev_l1_row: dict) -> None:
        """E2/T-804 (spec §3.E2.2): сжатие ПРЕДЫДУЩЕГО level-1 в level 2
        («широкий фон», chat_summary_levels) тем же COMPRESS_PROMPT (единый
        compress-канон — новая константа/миграция НЕ вводятся, Q13); user =
        текст prev-l1 конспекта. Условия запуска (здесь, ДО LLM) —
        UNIFIED-REPLY UR-12 (`level2_advance_decision`): прирост ПОКРЫТОГО
        ДИАПАЗОНА по watermark `window_end_ts`, а не магический порог строк
        (`CHAT_LEVEL2_MIN_RAW_COUNT` больше не триггер, остаётся legacy-ключом
        каталога). Идентичность источника — по ДИАПАЗОНУ (window_end_ts +
        raw_count), не по размеру окна: новое равное по размеру окно с новым
        контентом ОБНОВЛЯЕТ широкий фон, точный повтор диапазона не создаёт
        работу, устаревший (меньший) диапазон не перезаписывает свежий.
        Версия источника — durable kv в task_jobs (прецедент
        intent_heartbeat_liveness).
        Результат (непустой, ≤ 10 строк) → UPSERT (level=2) с
        msg_count_highwater = prev_l1.raw_count. Пустой/LLMError/ошибка БД →
        WARNING, без записи (fail-open, NFR-6). Вызывается ТОЛЬКО из
        fire_and_forget."""
        try:
            raw_count = int(prev_l1_row["raw_count"] or 0)
            identity = {
                "window_end_ts": _row_int(prev_l1_row, "window_end_ts"),
                "raw_count": raw_count}
            stored = await _load_l2_source_version(self.db, chat_id)
            existing = await self.db.get_summary_level(chat_id, 2)
            # UNIFIED-REPLY UR-12: порог `CHAT_LEVEL2_MIN_RAW_COUNT`
            # (магическое число строк) заменён продвижением по НЕПОКРЫТОМУ
            # диапазону и source watermark: широкий фон обновляется при
            # реальном приросте, точный повтор диапазона работу не создаёт,
            # устаревший (меньший) диапазон свежий не перезаписывает.
            decision = level2_advance_decision(
                prev_l1_row,
                covered_identity=(dict(stored) if stored is not None else None),
                existing=existing)
            if not decision["build"]:
                logger.debug(
                    "level2: skip | chat_id=%s | reason=%s | end=%s raw=%s",
                    chat_id, decision["reason_code"],
                    identity["window_end_ts"], raw_count)
                return
            summary = str((await self.llm.generate([
                {"role": "system", "content": hot.get(
                    "prompts.compress_system_prompt", COMPRESS_PROMPT)},
                {"role": "user", "content": str(prev_l1_row["summary"] or "")}
            ], **task_call_kwargs("memory.compress"))) or "").strip()
            if not summary:
                logger.warning(
                    "level2: empty compress result — no write | chat_id=%s",
                    chat_id)
                return
            lines = summary.split("\n")
            if len(lines) > 10:
                logger.warning(
                    "level2: compress result %d lines — capped to 10 | chat_id=%s",
                    len(lines), chat_id)
                summary = "\n".join(lines[:10])
            await self.db.upsert_summary_level(
                chat_id, 2, summary, time.time(), raw_count)
            # M10: версия источника персистится ПОСЛЕ успешной записи L2 —
            # capture-before-await (identity зафиксирован ДО LLM-вызова).
            await _save_l2_source_version(self.db, chat_id, identity)
            logger.info("level2: built | chat_id=%s | chars=%d | "
                        "source_end_ts=%s | raw_count=%d",
                        chat_id, len(summary), identity["window_end_ts"],
                        raw_count)
        except Exception:
            logger.warning(
                "level2: build failed — no write | chat_id=%s",
                chat_id, exc_info=True)

    # ── L2 RAG (FTS5, no extra LLM call — A7) ──────────────────

    async def search_long_term(self, chat_id: int, keywords: list[str], limit: int,
                               *, since_ts: int = 0, until_ts: int = 0,
                               author_ids=None, order: str = "rank") -> list:
        """L2-RAG / фоллбек: FTS5 по raw messages (top-N по rank).

        P0-DELTA (дефекты 2-3 аудита p0-delta-analysis): аддитивные
        keyword-only фильтры `since_ts/until_ts/author_ids` — В SQL ДО LIMIT
        (прецедент `db.search_messages_fts`, MCA-15 D1). Дефолты → прежнее
        поведение байт-в-байт: узкое окно больше не съедает top-40
        пост-фильтром.

        VMQ-MEM (дефект 3 измерения 2.58.179): аддитивный ``order`` —
        проброс до `db.search_messages_fts`. ``order="rank"`` (дефолт) —
        байт-паритет для всех прежних вызывающих. ``order="time"`` выбирает
        bounded-план, пропорциональный ОКНУ вместо match-set корпуса
        (год-окно на архиве 2,07 млн сообщений перестаёт быть full-corpus
        сканом); цена — порядок по времени, а не по bm25, поэтому выбирать
        его обязан вызывающий, который честно назовёт sampling."""
        query = build_fts_query(keywords)
        if not query:
            logger.info("SmartModule L2: no keywords — skipping RAG | chat_id=%s", chat_id)
            return []
        rows = await self.db.search_messages_fts(
            chat_id, query, limit, since_ts=since_ts, until_ts=until_ts,
            author_ids=author_ids, order=order)
        logger.info(
            "SmartModule L2: rag_hits=%d | chat_id=%s | query_len=%d",
            len(rows), chat_id, len(query),
        )
        return rows

    async def count_mentions(self, chat_id: int, keywords_: list[str],
                             since_ts: int = 0, *,
                             until_ts: int = 0, author_ids=None) -> dict | None:
        """Счётчик совпадений по тем же токенам, что search_long_term.
        None — пустой FTS-запрос (нечего считать). Ошибки БД — наружу
        (ToolRouter ловит → fail-open текст). Bugfix 04.09.2026 (Часть 2,
        FR-19): точный count + диапазон дат для query_chat_memory.

        P0-DELTA: аддитивные `until_ts/author_ids` — те же фильтры, что у
        сниппетов (один источник, счётчик и показ согласованы)."""
        query = build_fts_query(keywords_)
        if not query:
            return None
        try:
            return await self.db.search_messages_fts_count(
                chat_id, query, since_ts, until_ts=until_ts,
                author_ids=author_ids)
        except Exception:
            logger.warning("SmartModule L2: count failed | chat_id=%s", chat_id, exc_info=True)
            raise

    # ── L3 vector search (vec0 KNN → FTS5 fallback, R3/D60) ────

    async def vector_search(self, chat_id: int, query: str, limit: int) -> list[str]:
        await self._ensure_vec_retry()          # Epic 46 (55.8): deferred-реактивация
        # MOD-ACL-UX-01 M2 (MAC-S10-15/08): CHAT-настройка «использовать
        # поиск/память в этом чате» (`flags.memory_search_enabled`, единый
        # `mca_gates.memory_search_enabled`) отключает ВЕКТОРНЫЙ lookup только
        # этого чата. Общий индекс, пул эмбеддингов и backlog других чатов не
        # затрагиваются: OFF — это `False` для своего чата, а не состояние
        # сервиса. Выдача честно уходит в FTS-путь (штатный фолбэк), а не
        # «пусто».
        vector_allowed = True
        try:
            from services import mca_gates
            vector_allowed = await mca_gates.memory_search_enabled(int(chat_id))
        except Exception:      # pragma: no cover — fail-open как остальные гейты
            vector_allowed = True
        # MCA-07 D4/A06: несовпадающее поколение индекса → не обслуживаем
        # старые векторы (FTS-only до перестройки mca-04b).
        if vector_allowed and self._vec_available \
                and await self._index_generation_ok("smart_archive"):
            try:
                # ASAP-4 (T-4406): query-embed = P0 (online retrieval).
                vectors = await self._embed([query], priority=_PRIO_QUERY)
                if vectors and vectors[0]:
                    facts = await self._search_archive_knn(chat_id, vectors[0], limit)
                    if facts:
                        logger.info(
                            "SmartModule L3: knn_hits=%d | chat_id=%s", len(facts), chat_id
                        )
                        return facts
                    logger.info(
                        "SmartModule L3: KNN empty — FTS5 fallback | chat_id=%s", chat_id
                    )
            except Exception as exc:
                self._embed_degraded_at = time.monotonic()   # vec жив, embed деградировал (55.8)
                # ASAP-4 §31 + T-4879: известные control-plane состояния
                # (cooling/exhausted/no-credential) — state-transition +
                # coalesced status, БЕЗ WARNING-спама на каждый query;
                # FTS-fallback запросы = INFO. Остальные классы — как раньше
                # (со stacktrace).
                from services.embedding_control_plane import (
                    coalesced_state_log)
                if _is_serviceability_error(exc):
                    coalesced_state_log(
                        f"l3_fts_fallback:{chat_id}",
                        "SmartModule L3: embedding unavailable — FTS5 fallback",
                        level=logging.INFO, chat_id=chat_id,
                        state=type(exc).__name__,
                        next_allowed_at=getattr(exc, "next_allowed_at", None)
                        or "-")
                else:
                    logger.warning(
                        "SmartModule L3: vector search failed — FTS5 fallback | chat_id=%s",
                        chat_id, exc_info=True,
                    )
        facts = await self._fts_search_archive(chat_id, query, limit)
        logger.info(
            "SmartModule L3: fts_hits=%d | chat_id=%s (fallback=%s)",
            len(facts), chat_id, not self._vec_available,
        )
        return facts

    @staticmethod
    async def _staged_knn_scope(run_knn, k_first: int, k_cap: int, want: int,
                                keep, *, scope: str = "overfetch",
                                ) -> tuple[list, dict]:
        """Chat-scope KNN: rowid-подзапрос источника до top-K + staged добор.

        SXR-I6-01: `run_knn` включает `_chat_scope_rowid_clause(...)` — чужие
        чаты физически не входят в выдачу и не занимают k (без роста k_last,
        DDL и переиндексации). Добор `k ×4` до cap остаётся только для
        post-KNN фильтров своего чата (TTL/origin): пока keep-строк < want и
        выборка не исчерпана (строк < k). Каждая попытка — полный top-k скан
        (надмножество предыдущей), ответ строится по последней.
        Возвращает (rows, tele); tele: attempts, k_last, own, want,
        overfetch_used (потребовался стадийный добор, attempts > 1),
        filtered_other_chat (после rowid-scope — 0; ключ сохранён для
        совместимости), exhausted (индекс дочитан), partial (своего < want
        при НЕ исчерпанном индексе), scope (rowid)."""
        k = max(1, min(int(k_first), int(k_cap)))
        tele = {"attempts": 0, "k_last": k, "own": 0, "want": int(want),
                "overfetch_used": False, "filtered_other_chat": 0,
                "exhausted": False, "partial": False, "scope": str(scope)}
        kept: list = []
        while True:
            tele["attempts"] += 1
            tele["k_last"] = k
            rows = list(await run_knn(k) or [])
            kept = [row for row in rows if keep(row)]
            tele["own"] = len(kept)
            tele["filtered_other_chat"] = len(rows) - len(kept)
            if len(rows) < k:
                tele["exhausted"] = True
            if tele["own"] >= want or tele["exhausted"] or k >= k_cap:
                break
            k = min(k * _KNN_SCOPE_OVERFETCH_MULT, k_cap)
            tele["overfetch_used"] = True
        tele["partial"] = tele["own"] < tele["want"] and not tele["exhausted"]
        return kept, tele

    @staticmethod
    def _log_knn_scope(tele: dict, tag: str, chat_id: int) -> None:
        """R17 (только числа/коды): честная деградация — partial WARNING,
        стадийный добор INFO; здоровый первый-проб без добора не логируется.
        SXR-I6-01: scope=rowid — чужие чаты отсечены до KNN; partial означает
        недобор СВОЕГО чата после TTL/origin-фильтра, а не вытеснение."""
        if tele.get("partial"):
            logger.warning(
                "%s: chat-scope KNN partial — недобор своего чата до cap, "
                "результат частичный | chat_id=%s | own=%d/%d | attempts=%d | "
                "k_last=%d | overfetch_used=%d | filtered_other_chat=%d | "
                "scope=%s",
                tag, chat_id, tele["own"], tele["want"], tele["attempts"],
                tele["k_last"], int(tele["overfetch_used"]),
                tele["filtered_other_chat"], tele.get("scope", "-"))
        elif tele.get("overfetch_used"):
            logger.info(
                "%s: chat-scope KNN overfetch | chat_id=%s | own=%d/%d | "
                "attempts=%d | k_last=%d | filtered_other_chat=%d | scope=%s",
                tag, chat_id, tele["own"], tele["want"], tele["attempts"],
                tele["k_last"], tele["filtered_other_chat"],
                tele.get("scope", "-"))

    async def _search_archive_knn(self, chat_id: int, vector: list[float],
                                  limit: int) -> list[str]:
        facts, _tele = await self._search_archive_knn_scoped(
            chat_id, vector, limit)
        return facts

    async def _search_archive_knn_scoped(
            self, chat_id: int, vector: list[float], limit: int,
    ) -> tuple[list[str], dict]:
        # SXR-I6-01: exact chat-scope ДО KNN — rowid-подзапрос
        # `smart_archive_facts` (rowid vec-строки == id факта). Чужие чаты не
        # входят в top-K и не вытесняют свой даже при перекосе корпуса;
        # staged добор остаётся только для post-KNN фильтров. Epic 60
        # (66.6, T-484): int8 — грубый KNN → реранк float → top-limit;
        # float-only — точный MATCH.
        embedding_json = json.dumps(vector)
        scope_sql = _chat_scope_rowid_clause("smart_archive_facts")

        async def _run_int8(k: int):
            cursor = await self.db.db.execute(
                "SELECT fact_id, chat_id FROM smart_archive "
                "WHERE embedding_i8 MATCH vec_quantize_int8(?, 'unit') AND k = ? "
                + scope_sql,
                (embedding_json, k, chat_id))
            return await cursor.fetchall()

        if self._vec_int8:
            try:
                rows, tele = await self._staged_knn_scope(
                    _run_int8, limit * _KNN_SCOPE_OVERFETCH_MULT,
                    _KNN_SCOPE_K_CAP, limit,
                    lambda row: row["chat_id"] == chat_id, scope="rowid")
            except Exception:
                logger.warning(
                    "SmartModule L3: int8 KNN failed — float path", exc_info=True)
            else:
                self._log_knn_scope(tele, "SmartModule L3 int8", chat_id)
                if not rows:
                    return [], tele
                ids = [row["fact_id"] for row in rows]
                placeholders = ",".join("?" for _ in ids)
                cursor = await self.db.db.execute(
                    f"SELECT rowid AS fact_id, embedding FROM smart_archive "
                    f"WHERE rowid IN ({placeholders})", ids)
                vecs = {}
                for row in await cursor.fetchall():
                    blob = row["embedding"]
                    try:
                        if isinstance(blob, str):
                            vec = json.loads(blob)
                        else:
                            vec = list(struct.unpack(
                                f"<{len(bytes(blob)) // 4}f", bytes(blob)))
                        vecs[row["fact_id"]] = vec
                    except Exception:
                        continue
                ranked = sorted(
                    ((fid, _cosine(vector, vec)) for fid, vec in vecs.items()),
                    key=lambda item: item[1], reverse=True)
                ids = [fid for fid, _ in ranked[:limit]]
                if ids:
                    placeholders = ",".join("?" for _ in ids)
                    cursor = await self.db.db.execute(
                        f"SELECT id, fact FROM smart_archive_facts "
                        f"WHERE id IN ({placeholders})", ids)
                    by_id = {row["id"]: row["fact"]
                             for row in await cursor.fetchall()}
                    return [by_id[fid] for fid in ids if fid in by_id], tele
                return [], tele

        async def _run_float(k: int):
            cursor = await self.db.db.execute(
                "SELECT fact_id, chat_id, distance FROM smart_archive "
                "WHERE embedding MATCH ? AND k = ? " + scope_sql,
                (embedding_json, k, chat_id))
            return await cursor.fetchall()

        rows, tele = await self._staged_knn_scope(
            _run_float, limit * _KNN_SCOPE_OVERFETCH_MULT, _KNN_SCOPE_K_CAP,
            limit, lambda row: row["chat_id"] == chat_id, scope="rowid")
        self._log_knn_scope(tele, "SmartModule L3", chat_id)
        fact_ids = [row["fact_id"] for row in rows][:limit]
        if not fact_ids:
            return [], tele
        placeholders = ",".join("?" for _ in fact_ids)
        cursor = await self.db.db.execute(
            f"SELECT id, fact FROM smart_archive_facts WHERE id IN ({placeholders})",
            fact_ids,
        )
        by_id = {row["id"]: row["fact"] for row in await cursor.fetchall()}
        return [by_id[fid] for fid in fact_ids if fid in by_id], tele

    async def _fts_search_archive(self, chat_id: int, query: str, limit: int) -> list[str]:
        keywords = _TOKEN_RE.findall(str(query).lower())
        match_query = build_fts_query(keywords)
        if not match_query:
            return []
        return await self.db.search_archive_fts(chat_id, match_query, limit)

    # ── GraphRAG v2: Fact Extractor (Epic 46, Section 55.4) ───────

    async def memorize_facts(self, chat_id: int, raw_text: str, source_type: str,
                             target_user: str | None = None, *,
                             tg_message_id: int | None = None,
                             forward_from: str = "") -> None:
        """R46-2 (55.4): raw_text → FACT_EXTRACT_PROMPT (канон R46-2) →
        триплеты → nodes/edges (entity_type='fact', origin/expires_at) +
        graph_facts (+vec0). Embed-фейл (403 и пр.) → факт сохраняется ТЕКСТОМ
        (FTS-фолбек), WARNING. Только сырая фактура источников — ответы бота
        сюда НЕ попадают (хуки передают raw, 55.5). chat_history → expires_at
        NULL (вечно); остальные → now + GRAPH_FACT_TTL_DAYS*86400 (D175).
        Epic 50 (58.8, D205): source_type='bot_direct_reply' + target_user;
        TTL — CHAT_DIRECT_REPLY_TTL_DAYS (пусто/0 → expires_at NULL, вечное).
        Раунд 10.20 (БЛОК 7.3b, ADR-1020-1 ред. 3, T-1924): аддитивные
        `tg_message_id`/`forward_from` — provenance факта (ID-политика `tg:`
        и «Переслано:»); None/'' → NULL/'' (R16: не выдумываем).
        MCA-17 (facts.extract): start + терминальный outcome `FACTS_EXTRACT`
        (success/skipped/failed; гейты — отдельные skipped без start).
        Fail-open, R17 (только id/числа/коды/счётчики)."""
        if not hot.get("flags.graph_rag_enabled", settings.GRAPH_RAG_ENABLED):
            _emit_mca("FACTS_EXTRACT", "skipped",
                      chat_id=chat_id, stage="gate", reason_code="disabled")
            return
        if source_type not in _FACT_ORIGINS:
            _emit_mca("FACTS_EXTRACT", "skipped",
                      chat_id=chat_id, stage="gate",
                      reason_code="validation_failed")
            logger.warning("graphrag memorize: unknown source_type=%r — skipped", source_type)
            return
        _t0 = time.perf_counter()
        _emit_mca("FACTS_EXTRACT", "start", chat_id=chat_id, stage="extract")
        try:
            result = await self._memorize_facts_inner(
                chat_id, raw_text, source_type, target_user,
                tg_message_id=tg_message_id, forward_from=forward_from)
        except LLMError as exc:
            _emit_mca("FACTS_EXTRACT", "failed", level="WARN",
                      chat_id=chat_id, stage="extract",
                      reason_code="model_unavailable",
                      duration_ms=int((time.perf_counter() - _t0) * 1000),
                      error_json={"type": type(exc).__name__})
            # F8 (ADR-1019-7 D2): первичная LLMError теперь перехватывается
            # ВНУТРИ _memorize_facts_inner (с восстановлением), поэтому здесь —
            # только страховка (unexpected): падение ПОСЛЕ попытки
            # восстановления, а не молчаливая «глушилка» потери.
            logger.warning(
                "graphrag memorize: facts lost after recovery (unexpected "
                "LLMError) | chat_id=%s | source=%s | error=%s",
                chat_id, source_type, exc,
            )
            return
        except Exception as exc:
            _emit_mca("FACTS_EXTRACT", "failed", level="ERROR",
                      chat_id=chat_id, stage="extract",
                      duration_ms=int((time.perf_counter() - _t0) * 1000),
                      error_json={"type": type(exc).__name__})
            logger.exception(
                "graphrag memorize: unexpected failure | chat_id=%s | source=%s",
                chat_id, source_type,
            )
            return
        result = dict(result or {})
        status = str(result.pop("status", "success"))
        reason = result.pop("reason", None)
        # ── D09/§18F.5 (M12): исход терминала FACTS_EXTRACT — из фактической
        # персистенции. Enum события закрытый (mca-13): различие M12-исходов
        # несёт reason_code + usage_json-счётчики; write_failed — честный
        # failed (WARN), дубликаты — нейтральный success (не потеря).
        outcome_map = {
            "success": ("success", None, "INFO"),
            "all_duplicates": ("success", None, "INFO"),
            "partial": ("success", "run_partial", "WARN"),
            "text_only_vector_deferred": ("success", "embed_deferred", "WARN"),
            "write_failed": ("failed", "writer_failed", "WARN"),
            "no_new_facts": ("skipped", "no_new_contribution", "INFO"),
        }
        if status in outcome_map:
            outcome, mapped_reason, level = outcome_map[status]
        else:
            outcome = status if status in ("skipped", "failed") else "success"
            mapped_reason, level = reason, ("WARN" if outcome == "failed"
                                            else "INFO")
        fields = dict(chat_id=chat_id, stage="extract",
                      duration_ms=int((time.perf_counter() - _t0) * 1000))
        if mapped_reason or reason:
            fields["reason_code"] = mapped_reason or reason
        if level != "INFO":                # level → kwarg _emit_mca
            fields["level"] = level
        if result:
            fields["usage_json"] = dict(result, outcome=status)
        _emit_mca("FACTS_EXTRACT", outcome, **fields)

    async def _extract_facts(self, tail: str) -> str:
        """R47-3/D188 (56.5): bounded-ретраи ПОСЛЕ _post-ретраев. Только LLMError.

        max_retry = GRAPH_MEMORIZE_MAX_BATCH_RETRIES (default 2 → 3 попытки),
        сон GRAPH_MEMORIZE_BATCH_RETRY_BACKOFF * 2**attempt (default 2.0/4.0).
        Канон FACT_EXTRACT_PROMPT (R46-2 + F5-абзац «ФОКУС НА СОДЕРЖАНИИ» по
        ADR-1018-5) — байт-в-байт (PREV_FACT_EXTRACT_PROMPT хранит слепок).
        """
        max_retry = (hot.get("limits.graph_memorize_max_batch_retries", settings.GRAPH_MEMORIZE_MAX_BATCH_RETRIES) or 0)
        for attempt in range(max_retry + 1):
            try:
                return await self.llm.generate([
                    {"role": "system", "content": FACT_EXTRACT_PROMPT},
                    {"role": "user", "content": tail}],
                    **task_call_kwargs("memory.facts"))
            except LLMError as exc:
                if attempt < max_retry:
                    logger.info("graphrag memorize: extract retry | attempt=%d/%d | error=%s",
                                attempt + 1, max_retry + 1, exc)
                    await asyncio.sleep(
                        (hot.get("limits.graph_memorize_batch_retry_backoff", settings.GRAPH_MEMORIZE_BATCH_RETRY_BACKOFF) or 0) * (2 ** attempt))
                    continue
                raise exc

    async def _safe_retry(self, tail: str) -> str | None:
        """F8 (ADR-1019-7 D2/D3): одна попытка retry-промптом. `LLMError` → None
        без отдельного WARNING (единый WARNING даёт `_log_memorize_lost`, D4)."""
        try:
            return await self.llm.generate([
                {"role": "system", "content": _FACT_RETRY_SYSTEM_PROMPT},
                {"role": "user", "content": tail}],
                **task_call_kwargs("memory.facts"))
        except LLMError as exc:
            logger.debug("graphrag memorize: retry LLM error | error=%s", exc)
            return None

    async def _memorize_facts_inner(self, chat_id, raw_text, source_type,
                                    target_user=None, *,
                                    tg_message_id: int | None = None,
                                    forward_from: str = "") -> dict:
        """MCA-17: возвращает результат для терминала `FACTS_EXTRACT`:
        `{"status": "success", saved/skipped/deduped/superseded/text_only}`
        либо `{"status": "skipped"|"failed", "reason": <reason_code>}`."""
        text = " ".join(str(raw_text).split())
        if not text:
            return {"status": "skipped", "reason": "validation_failed"}
        if len(text) > _FACT_EXTRACT_MAX_CHARS:
            # ASAP3 §2 (#19): хвостовой срез экстрактора — не молча (R17: числа;
            # текст владельца в лог не попадает).
            logger.warning(
                "graphrag memorize: extract input truncated | chat_id=%s | "
                "source=%s | chars=%d -> %d", chat_id, source_type,
                len(text), _FACT_EXTRACT_MAX_CHARS)
        tail = text[-_FACT_EXTRACT_MAX_CHARS:]
        # F8 (ADR-1019-7 D2): `LLMError` первичной экстракции (timeout nano-gpt
        # после исчерпания bounded-ретраев) больше НЕ теряет факты молча —
        # перехватываем здесь и пытаемся восстановиться (fallback + 1 retry).
        raw = None
        status = PARSE_INVALID
        reason = "llm_error"
        llm_failed = False
        facts: list[dict] = []
        try:
            raw = await self._extract_facts(tail)   # Epic 47 (D188): bounded-повтор
        except LLMError as exc:
            llm_failed = True
            # Промежуточный сигнал — debug (единый WARNING даёт _log_memorize_lost).
            logger.debug(
                "graphrag memorize: primary extract LLMError — trying recovery "
                "| chat_id=%s | source=%s | error=%s", chat_id, source_type, exc)
        if raw is not None:
            facts, status = parse_fact_list_ex(raw, warn=False)
            if not facts and status != PARSE_EMPTY_VALID:
                # F-15 (§4.2): толерантность к прозе/буллетам/кривому JSON —
                # fallback-парсер до ретрая. EVOL-006: только для НЕ-списка —
                # валидный список без годных элементов это дрейф контракта.
                if not _is_json_list(raw):
                    facts = _fallback_parse_facts(raw)
                    if facts:
                        status = PARSE_OK
                if not facts:
                    status = PARSE_INVALID
                    reason = _memorize_reason(raw)
        if not facts and status != PARSE_EMPTY_VALID:
            # F-15 (§4.3)/F8: ОДИН ретрай жёстким промптом — ТОЛЬКО в этой
            # (fire-and-forget) ветке memorize; крон _extract_and_save_graph
            # НЕ ретраится (канон «деградация без потерь»). Валидный `[]` от
            # primary ретрай НЕ вызывает (экономим вызов).
            retry_raw = await self._safe_retry(tail)
            retry_empty_valid = False
            if retry_raw is not None:
                facts, r_status = parse_fact_list_ex(retry_raw, warn=False)
                if not facts and r_status != PARSE_EMPTY_VALID:
                    if not _is_json_list(retry_raw):
                        facts = _fallback_parse_facts(retry_raw)
                    r_status = PARSE_OK if facts else PARSE_INVALID
                retry_empty_valid = (r_status == PARSE_EMPTY_VALID)
            if facts:
                logger.info(
                    "graphrag memorize: recovered %d facts | chat_id=%s | "
                    "source=%s", len(facts), chat_id, source_type)
            elif retry_empty_valid:
                status = PARSE_EMPTY_VALID
            else:
                # F8 (ADR-1019-7 D4): единый rate-limited WARNING на событие.
                _log_memorize_lost(chat_id, source_type, status, reason, raw)
        if not facts:
            if llm_failed:
                # MCA-17: честный терминал — факты потеряны из-за недоступности
                # модели (не parse_error: ответа не было).
                return {"status": "failed", "reason": "model_unavailable"}
            if status == PARSE_EMPTY_VALID:
                # S10.19-1: rate-limited INFO (виден в journald/root=INFO).
                # D09/§18F.5 (M12): валидный «ничего не найдено» — исход
                # `no_new_facts` (не потеря и не ошибка).
                _log_empty_valid(chat_id, source_type)
                return {"status": "no_new_facts"}
            return {"status": "skipped", "reason": "parse_error"}
        # Раунд 8 (C4/T-795, spec §3.C4/Q4): «карта дисплеев» чата — участники
        # за limits.chat_map_participants_hours (тот же C2-запрос, что карта
        # UserResolutionMap). Subject/object факта, совпавшие (casefold) с
        # дисплей-именем участника, приводятся к канон-имени участника
        # (resolve-результат: алиас, если он есть; иначе его display). Чинит
        # привязку, когда nickname сменился при наличии алиаса. Смена ника
        # БЕЗ алиаса — факты не мигрируют (миграция запрещена): новые пишутся
        # по карте (канон == display), старое имя остаётся у старых фактов.
        # Ошибка БД на карте → факты пишутся ровно как раньше (fail-open).
        display_canons: dict[str, str] = {}
        try:
            display_canons = await self._participant_display_canons(chat_id)
        except Exception:
            logger.warning(
                "graphrag memorize: participant map failed — canon only "
                "| chat_id=%s | source=%s", chat_id, source_type, exc_info=True)
        # Epic 50 (58.8, D205): bot_direct_reply — TTL по CHAT_DIRECT_REPLY_TTL_DAYS
        # (пусто/0 → expires_at NULL, вечное — по ТЗ); chat_history — NULL;
        # остальные — GRAPH_FACT_TTL_DAYS (D175, без изменений).
        # Epic 60 (66.1, T-479): вес по origin; TTL = base × (0.5 + weight) —
        # важные факты живут дольше (прямой 0.7 → ×1.2; архивный 0.4 → ×0.9).
        # R10.14-5: ветка bot_self_reply здесь защитная — self-факты штатно
        # идут через memorize_self_reply (вес задаётся там), не через этот путь.
        weight = _origin_weight(
            source_type,
            bot_weight=(await _chat_limit(
                chat_id, "limits.graph_fact_weight_bot",
                hot.get("limits.graph_fact_weight_bot",
                        settings.GRAPH_FACT_WEIGHT_BOT)))
            if source_type == "bot_self_reply" else None)
        if source_type == "chat_history":
            expiry = None
        elif source_type == "bot_direct_reply":
            ttl_days = (hot.get("limits.chat_direct_reply_ttl_days", settings.CHAT_DIRECT_REPLY_TTL_DAYS) or 0)
            expiry = None if ttl_days in (None, 0) else \
                int(time.time() + ttl_days * 86400.0 * (0.5 + weight))
        else:
            expiry = int(time.time()
                         + (hot.get("limits.graph_fact_ttl_days", settings.GRAPH_FACT_TTL_DAYS) or 0) * 86400.0 * (0.5 + weight))
        saved = 0
        skipped = 0
        deduped = 0
        superseded = 0
        # EVOL-006: структурные исходы классификации кандидатов (без новых
        # вызовов модели). Не «потеря» и не «пустой факт ради KPI»: кандидат
        # сознательно не занимает место в долговременном пуле.
        episodic_skipped = 0        # разовая просьба / выдуманный персонаж
        pattern_without_basis = 0   # обобщение без опоры на сообщения
        world_attributed_to_person = 0
        nonpersonal = 0             # сохранено, но не в личном пуле
        # T-4878: batch circuit breaker — одно доказанное control-plane state
        # на logical batch; дальше факты идут text-only без embed-попыток.
        batch = _EmbedBatchState()
        for i, fact in enumerate(facts, 1):
            try:
                # ── EVOL-006: что делать с кандидатом (класс/атрибуция) ──
                verdict = fact_durability_decision(fact)
                if not verdict["store"]:
                    if verdict["reason"] == "episodic_not_durable":
                        episodic_skipped += 1
                    elif verdict["reason"] == "pattern_without_basis":
                        pattern_without_basis += 1
                    elif verdict["reason"] == "world_attributed_to_person":
                        world_attributed_to_person += 1
                    # Сырые сообщения и эпизоды не удаляются: отказ касается
                    # только записи в долговременный пул фактов.
                    logger.debug(
                        "graphrag memorize: candidate not durable | reason=%s "
                        "| kind=%s | chat_id=%s", verdict["reason"],
                        fact.get("kind"), chat_id)
                    continue
                # Личный пул (`target_user`) — только сведения О человеке:
                # новость/цитата/описание персонажа не приписываются
                # спрашивающему.
                fact_target_user = target_user if verdict["personal"] else None
                if not verdict["personal"]:
                    nonpersonal += 1
                declared_attr = verdict["attribution"]
                declared_nonpersonal_kind = str(
                    verdict.get("nonpersonal_kind") or "")
                # Временное событие не становится вечным: у chat_history
                # expires_at = NULL, поэтому такому классу даём обычный TTL.
                fact_expiry = expiry
                if fact.get("kind") == FACT_KIND_TEMPORARY and fact_expiry is None:
                    fact_expiry = int(
                        time.time()
                        + (hot.get("limits.graph_fact_ttl_days", settings.GRAPH_FACT_TTL_DAYS) or 0)
                        * 86400.0 * (0.5 + weight))
                # Epic 60 (66.9, T-487): привязка к людям по алиасам —
                # subject/object приводятся к канон-имени алиаса (карточки
                # /persona агрегируются по одному имени).
                # Раунд 8 (C4/T-795): + карта дисплеев чата — display-имя
                # участника → канон (смена ника при наличии алиаса).
                subject = self._canon_fact_name(fact["subject"])
                obj = self._canon_fact_name(fact["object"])
                subject = display_canons.get(subject.casefold(), subject)
                obj = display_canons.get(obj.casefold(), obj)
                sentence = f"{subject} {fact['predicate']} {obj}"
                if fact["context"]:
                    sentence += f" ({fact['context']})"
                # ── 64.1/64.2 (T-462/T-463): дедуп перед записью ──
                # Вектор для дедупа переиспользуется при сохранении
                # vec-строки (второй вызов embed НЕ делаем). Ошибка embed →
                # факт пишется как раньше (64.1.5).
                vector = None
                if hot.get("flags.graph_dedup_enabled", settings.GRAPH_DEDUP_ENABLED) and self._vec_available:
                    if batch.unavailable:
                        batch.dedup_skipped += 1
                    else:
                        try:
                            vectors = await self._embed([sentence])
                            if vectors and vectors[0]:
                                vector = vectors[0]
                        except Exception as exc:
                            # T-4878: control-plane serviceability state —
                            # известен и не изменится внутри batch; per-fact
                            # WARNING не спамим (единый batch-event ниже),
                            # неожиданные ошибки видимы как раньше.
                            if _is_serviceability_error(exc):
                                batch.mark(exc)
                            else:
                                logger.warning(
                                    "graphrag dedup: embed failed — check "
                                    "skipped | fact #%d", i)
                dedup_fact = {"subject": subject, "predicate": fact["predicate"],
                              "object": obj}
                decision = await self._dedup_decide(
                    chat_id, dedup_fact, sentence, vector,
                    tg_message_id=tg_message_id)
                policy_on = await _memory_policy_enabled(chat_id)
                if decision["action"] == DECISION_NOOP:
                    # MEMORY-04 (C-3 §3.4): NOOP — тот же корень уже записан:
                    # НОЛЬ записей (ни веса, ни last_updated,
                    # ни last_confirmed_at). Гейт OFF — паритет 64.1: прежний
                    # noop подтверждал факт прибавкой веса.
                    if not policy_on:
                        await self.db.confirm_graph_fact(
                            decision["old_id"], int(time.time()),
                            (hot.get("limits.graph_dedup_weight_bonus", settings.GRAPH_DEDUP_WEIGHT_BONUS) or 0))
                    deduped += 1
                    logger.info(
                        "graphrag dedup: noop (%s) | chat_id=%s | fact_id=%s",
                        decision.get("reason") or "-", chat_id,
                        decision["old_id"])
                    continue
                if decision["action"] == DECISION_CONFIRM:
                    # CONFIRM: то же утверждение, другой корень — вес ребра
                    # (cap) + last_confirmed_at + evidence-link корня.
                    await self.db.confirm_graph_fact(
                        decision["old_id"], int(time.time()),
                        (hot.get("limits.graph_dedup_weight_bonus", settings.GRAPH_DEDUP_WEIGHT_BONUS) or 0))
                    await self._record_confirm_root(
                        chat_id, decision["old_id"], tg_message_id)
                    deduped += 1
                    logger.info(
                        "graphrag dedup: confirm (%s) | chat_id=%s | fact_id=%s",
                        decision.get("reason") or "-", chat_id,
                        decision["old_id"])
                    continue
                if decision["action"] == DECISION_ENRICH:
                    # ENRICH: только ПУСТЫЕ метаданные (non-NULL не трогаем).
                    filled = await self._apply_enrich(
                        decision["old_id"], decision.get("enrich") or {})
                    await self._record_confirm_root(
                        chat_id, decision["old_id"], tg_message_id)
                    deduped += 1
                    logger.info(
                        "graphrag dedup: enrich (%s) | chat_id=%s | fact_id=%s "
                        "| fields=%d", decision.get("reason") or "-", chat_id,
                        decision["old_id"], filled)
                    continue
                if decision["action"] == DECISION_ADD and \
                        decision.get("candidate_id") is not None:
                    # Сходство — только диагностика: решение остаётся ADD
                    # (MEM-04.4/INV-06), строка не заменяется и не удаляется.
                    _emit_mca(
                        DEDUPE_CANDIDATE_EVENT, "skipped",
                        chat_id=int(chat_id), stage="write:dedupe_candidate",
                        reason_code="insufficient_evidence",
                        entity_ids=[int(decision["candidate_id"])],
                        usage_json={
                            "kind": str(decision.get("reason") or "similar_only"),
                            **({"similarity": round(
                                float(decision["similarity"]), 3)}
                               if decision.get("similarity") is not None else {})})
                status = ("unconfirmed"
                          if (source_type == "search_fact"
                              or (decision["action"] == "supersede"
                                  and not policy_on))
                          else "confirmed")
                # Epic 60 (66.4, T-482): квота прямых фактов на человека —
                # сверх лимита вытесняется самый лёгкий и старый. EVOL-006:
                # квота личного пула не касается не-личных записей.
                if hot.get("flags.graph_user_quota_enabled", settings.GRAPH_USER_QUOTA_ENABLED) and fact_target_user and \
                        (hot.get("limits.graph_facts_per_user_quota", settings.GRAPH_FACTS_PER_USER_QUOTA) or 0) > 0:
                    try:
                        await self._enforce_user_quota(chat_id, fact_target_user)
                    except Exception:
                        logger.warning(
                            "graphrag quota: eviction failed — insert proceeds "
                            "| chat_id=%s", chat_id, exc_info=True)
                # MEMORY-02B (§1.4.1 W1): узлы создаются ЕДИНСТВЕННОЙ точкой
                # создания (`resolve_or_create_node`). OFF-гейт → байт-в-байт
                # прежний `upsert_node` (тот же id/тип), ON → канонический id
                # (redirect после слияния) и честный `type_conflict_single_slot`
                # вместо тихой подмены типа (§1.2.3: факт сохраняется без ребра).
                subject_node = await node_resolver.resolve_or_create_node(
                    self.db, chat_id, subject, "fact", origin=source_type,
                    expires_at=fact_expiry)
                object_node = await node_resolver.resolve_or_create_node(
                    self.db, chat_id, obj, "fact", origin=source_type,
                    expires_at=fact_expiry)
                sid = subject_node.node_id
                oid = object_node.node_id
                # F3 (T-1774, ADR-1018-3 D1): СНАЧАЛА факт, ЗАТЕМ ребро — чтобы
                # у ребра появился fact_id (provenance для скоринга Σ importance).
                # Порядок важен: upsert_edge получает id только что созданного факта.
                # B3-5: fact+edge — ОДНА транзакция (commit=False у обоих, единый
                # commit); при сбое второго шага откат не оставит «факт без ребра».
                # B-MCA01-1 (D3): пара идёт под общим single-writer.
                # D09/§18F.5 (M12): неудачная запись получает bounded retry
                # (1 повтор той же транзакции) до честного write_failed —
                # единичный БД-сбой больше не теряет факт молча.
                declared_method, declared_kind = (
                    declared_attr if declared_attr else (None, None))
                async def _write_fact_pair() -> int:
                    async with self.db.serialized():
                        try:
                            fid = await self.db.insert_graph_fact(
                                chat_id, sentence, source_type, fact_expiry,
                                target_user=fact_target_user,
                                status=status, weight=weight,
                                supersedes=(decision["old_id"]
                                            if decision["action"] == "supersede"
                                            else None),
                                subject=subject, object=obj,
                                tg_message_id=tg_message_id,
                                forward_from=forward_from,
                                attribution_method=declared_method,
                                assertion_kind=declared_kind,
                                commit=False)
                            # MEMORY-02B (§1.4.1 W1/§1.2.3): узел не получен
                            # (конфликт типа) → ребро не пишется; факт остаётся
                            # доступным через FTS/историю (честная деградация).
                            if sid is not None and oid is not None:
                                await self.db.upsert_edge(
                                    sid, oid, fact["predicate"],
                                    origin=source_type, expires_at=fact_expiry,
                                    fact_id=fid, commit=False)
                            await self.db.db.commit()
                            return fid
                        except Exception:
                            await self.db.db.rollback()
                            raise

                try:
                    fact_id = await _write_fact_pair()
                except Exception:
                    logger.warning(
                        "graphrag memorize: fact #%d write retry | "
                        "chat_id=%s", i, chat_id)
                    fact_id = await _write_fact_pair()
                if decision["action"] == "supersede":
                    # MEMORY-04 (C-3 §3.3): поправка закрывает старую строку по
                    # T_assertion новой поправки (timestamp её сообщения), НЕ по
                    # «сейчас»; старая строка сохраняется целиком (delete нет).
                    # `invalidate_graph_fact` — штатное закрытие живого пула:
                    # его epoch — T_observed (когда перестали считать текущим),
                    # а не выданная за событие дата.
                    ts_assert = (await self._assertion_ts(chat_id, tg_message_id)
                                 if policy_on else None)
                    await self.db.invalidate_graph_fact(
                        decision["old_id"],
                        int(ts_assert) if ts_assert is not None
                        else int(time.time()))
                    if ts_assert is not None:
                        await self._close_event_validity(
                            chat_id, decision["old_id"], int(ts_assert))
                    await self.db.log_fact_compression(
                        chat_id, fact_id, decision["old_text"], sentence,
                        "supersede")
                    superseded += 1
                elif decision["action"] == DECISION_CONTRADICT:
                    # CONTRADICT: противоречащее доказательство, истинность до
                    # разрешения не переключается (нет инвалидации/удаления).
                    await self._record_contradiction(
                        chat_id, fact_id, decision.get("targets") or ())
                if self._vec_available:
                    await self._save_graph_fact_embedding(
                        fact_id, chat_id, sentence, source_type, fact_expiry,
                        vector=vector, batch=batch)
                saved += 1
                # MCA-04a (ADR-1027-6 D9, T-3823): producer — новый факт пишет
                # типизированный SourceRef/EvidenceLink. `bot_direct_reply`
                # обрабатывается субъект-атрибуцией FIX п.1 (не дублируем).
                if source_type != "bot_direct_reply":
                    try:
                        await self._attach_fact_provenance(
                            chat_id, fact_id, source_type, subject,
                            fact_target_user, tg_message_id, display_canons,
                            declared_method=declared_method,
                            declared_kind=declared_kind,
                            nonpersonal_kind=declared_nonpersonal_kind)
                    except Exception:
                        logger.warning(
                            "graphrag provenance: attach failed — fail-open | "
                            "fact_id=%s", fact_id, exc_info=True)
            except Exception as exc:
                # Epic 47 (D188, 56.5): один БД-сбой не роняет батч (per-fact)
                skipped += 1
                logger.warning("graphrag memorize: fact #%d save skipped | error=%s",
                               i, exc)
                continue
        if batch.unavailable:
            # T-4879: ОДИН concise WARN на logical batch (без stacktrace) —
            # N фактов не превращаются в N warnings.
            logger.warning(
                "graphrag memorize: embedding unavailable for batch — facts "
                "saved text-only | chat_id=%s | source=%s | quota_group=%s | "
                "state=%s | next_allowed_at=%s | facts_text_only=%d | "
                "dedup_vector_skipped=%d",
                chat_id, source_type, batch.quota_group or "unknown",
                batch.state or "-", batch.next_allowed_at or "-",
                batch.text_only, batch.dedup_skipped)
            # MCA-17 (embeddings.index): notable WARN как событие — ровно одно
            # на logical batch (embed_deferred: факты сохранены text-only).
            _emit_mca("EMBED_API_DEFERRED", "skipped", level="WARN",
                      chat_id=chat_id, stage="embed_batch",
                      reason_code="embed_deferred",
                      usage_json={"facts_text_only": batch.text_only,
                                  "dedup_vector_skipped": batch.dedup_skipped})
        logger.info(
            "graphrag memorize: saved=%d skipped=%d deduped=%d superseded=%d "
            "text_only=%d nonpersonal=%d episodic_skipped=%d "
            "pattern_without_basis=%d world_attributed_to_person=%d "
            "| chat_id=%s | source=%s",
            saved, skipped, deduped, superseded, batch.text_only, nonpersonal,
            episodic_skipped, pattern_without_basis, world_attributed_to_person,
            chat_id, source_type)
        # ── D09/§18F.5 (M12): единый исход прогона — из ФАКТИЧЕСКОЙ
        # персистенции. Дубликаты — не потеря (нейтральный исход);
        # все записи упали → write_failed (не «успешная пустота»);
        # факты живы текстом, векторы отложены → text_only_vector_deferred.
        if saved == 0 and skipped == 0 and deduped > 0:
            outcome = "all_duplicates"
        elif saved == 0 and skipped > 0:
            outcome = "write_failed"
            logger.warning(
                "graphrag memorize: write_failed — ни один факт не "
                "персистирован | chat_id=%s | source=%s | skipped=%d",
                chat_id, source_type, skipped)
        elif saved > 0 and skipped > 0:
            outcome = "partial"
            logger.warning(
                "graphrag memorize: partial persistence | chat_id=%s | "
                "source=%s | saved=%d | skipped=%d",
                chat_id, source_type, saved, skipped)
        elif saved > 0 and batch.text_only > 0:
            outcome = "text_only_vector_deferred"
        elif (saved == 0 and deduped == 0
              and (episodic_skipped or pattern_without_basis
                   or world_attributed_to_person)):
            # EVOL-006: модель нашла кандидатов, но все они по контракту не
            # являются долговременными сведениями — честный «нет новых
            # фактов», а не «success без записей» и не пустая запись ради KPI.
            outcome = "no_new_facts"
        else:
            outcome = "success"
        return {"status": outcome, "saved": saved, "skipped": skipped,
                "deduped": deduped, "superseded": superseded,
                "text_only": batch.text_only,
                "nonpersonal": nonpersonal,
                "episodic_skipped": episodic_skipped,
                "pattern_without_basis": pattern_without_basis,
                "world_attributed_to_person": world_attributed_to_person}

    def _canon_fact_name(self, name: str) -> str:
        """66.9 (T-487): имя → канон-алиас (обратная карта). Без aliases —
        имя как есть (уже normalize в _validate_fact)."""
        if self.aliases is None:
            return name
        return self.aliases.canon_name(name)

    async def _attach_fact_provenance(self, chat_id, fact_id, origin, subject,
                                      target_user, tg_message_id,
                                      display_canons, *,
                                      declared_method: str | None = None,
                                      declared_kind: str | None = None,
                                      nonpersonal_kind: str = "") -> None:
        """MCA-04a (ADR-1027-6 D9, T-3823): producer-хук — типизированный
        SourceRef/EvidenceLink для нового факта. Субъект-атрибуция:
        participant → self_report/third_party; иначе world_knowledge (общие
        знания не становятся личным фактом). Fail-open. При provenance=OFF —
        no-op (паритет baseline).

        EVOL-006: `declared_method`/`declared_kind` — атрибуция, заявленная
        извлечением (например `world_knowledge` для новости/цитаты). Явное
        решение извлечения приоритетнее эвристики по тексту: иначе новость,
        принесённая участником, снова стала бы его личным фактом. None →
        ровно прежняя эвристика (поведение старых путей не меняется).

        RC5a (C1, 23.11.2026): если извлечение ошибочно объявило
        `world_knowledge` durable-факт, но `subject_ref_id` резолвится в
        реального участника, запись переводится в `third_party`/`self_report`
        (`biographical`); `nonpersonal_kind` (world_news/quote) сохраняет
        явное world/quote-решение. Меняются только НОВЫЕ строки; существующие
        не переписываются.

        MEMORY-05 (C-8 §8.2/§8.4, гейт `MCA_MEMORY_ATTRIBUTION_ENABLED`):
        ON → говорящий берётся из **сохранённого сообщения-источника**, а не
        из субъекта факта; для пересылки/цитаты — первоисточник, поэтому
        переславший автором не становится (R-9), а пересказ чужого мнения не
        выдаётся за `self_report` (§2.2.1(д)). OFF → прежний расчёт
        (паритет baseline). Новых записей/колонок не появляется:
        `speaker_author_id` — существующая колонка `graph_facts`."""
        from services import memory_attribution, provenance
        if not provenance.provenance_enabled():
            return
        canons = {v for v in (display_canons or {}).values() if v}
        if target_user:
            canons.add(str(target_user))
        speaker = target_user if target_user else None
        speaker_author_id = None
        attribution = None
        method_ref = None
        if declared_method is None and origin != "user_memory" \
                and tg_message_id is not None:
            try:
                attribution = await memory_attribution.message_attribution(
                    self.db, chat_id=chat_id, tg_message_id=tg_message_id,
                    subject=subject)
            except Exception:
                attribution = None
        if attribution is not None:
            speaker_author_id = attribution.content_author_user_id
            if attribution.attributed_author:
                speaker = attribution.attributed_author
        if origin in provenance.BOT_ORIGINS:
            # C-8 §8.4/R-3: собственный вывод бота — это его собственная речь
            # и никогда чужое утверждение. Проверка стоит ДО субъект-атрибуции,
            # чтобы будущее расширение whitelist источников не могло записать
            # `third_party`/`self_report` за ботом. Сегодня путь для bot-origin
            # сюда не доходит (вызывающий их отфильтровывает), поэтому baseline
            # не меняется.
            method = "bot_self_reply"
        elif declared_method:
            method = declared_method
        elif origin == "user_memory":
            method = "self_report"
        elif attribution is not None and speaker_author_id is not None:
            method, method_ref = await self._attribution_by_author_uid(
                chat_id, subject, speaker_author_id, origin, speaker, canons)
        else:
            method = provenance.classify_attribution_method(
                origin=origin, subject=subject, speaker=speaker,
                canon=self._canon_fact_name, participants=canons)
        kind = declared_kind or provenance.classify_assertion_kind(
            subject, None, canon=self._canon_fact_name, participants=canons)
        # MEMORY-07 §14.1(B) (quality contract, 09.11.2026): `subject_ref_id`
        # резолвится для ЛЮБОЙ факт-строки, чей субъект резолвится в реальную
        # сущность чата, — не только для self_report/third_party. Причина
        # измерена: класс ребра выводится из (subject_ref_id, speaker), и
        # `world_knowledge`-строки с реальным субъектом оставались без ref
        # вовсе, из-за чего 96% факт-связанных рёбер были legacy. Идентичность
        # НЕ выдумывается: колонка пишется ТОЛЬКО при
        # `resolution='resolved'` (ровно один uid); неизвестное имя и
        # одноимённые остаются `unresolved` без ref. Второго пути резолва нет —
        # тот же `resolve_subject_ref`/`resolve_source_ref`.
        subject_ref_id = None
        ref = method_ref
        if method == "bot_self_reply":
            # C-8 §8.4/R-3 (сохранено): собственный вывод бота не подтверждает
            # внешний факт. `classify_fact_provenance` не знает про origin,
            # поэтому ref за бота поднял бы его класс — не пишем его вовсе.
            ref = None
        elif ref is None:
            ref = await provenance.resolve_subject_ref(
                self.db, chat_id, subject, canon=self._canon_fact_name)
        if ref is not None and getattr(ref, "resolution", "") == "resolved":
            subject_ref_id = await provenance.resolve_source_ref(self.db, ref)
        # RC5a (C1): world_knowledge от извлечения не должен переживать
        # устойчивый subject_ref участника. Явный world_news/quote
        # (`nonpersonal_kind`) сохраняется; существующие строки не трогаются.
        if method == "world_knowledge" and subject_ref_id is not None \
                and not nonpersonal_kind:
            if speaker_author_id is not None and ref is not None:
                try:
                    same = int(ref.entity_id) == int(speaker_author_id)
                except (TypeError, ValueError):
                    same = False
                method = "self_report" if same else "third_party"
            else:
                method = "third_party"
            kind = "biographical"
        channel = "import" if origin == "history_import" else "live"
        await provenance.record_fact_provenance(
            self.db, fact_id=fact_id, chat_id=chat_id, origin=origin,
            target_user=target_user, subject=subject, assertion_kind=kind,
            attribution_method=method, provenance_channel=channel,
            speaker_author_id=speaker_author_id,
            tg_message_id=tg_message_id)
        if subject_ref_id is not None:
            await provenance.update_fact_provenance_columns(
                self.db, fact_id=fact_id, subject_ref_id=subject_ref_id)

    async def _attribution_by_author_uid(self, chat_id, subject, author_uid,
                                         origin, speaker, canons):
        """Способ субъект-атрибуции по устойчивому uid говорящего (§2.2.1).

        Возвращает `(method, subject_ref)` — резолв субъекта нужен и для
        решения, и для `subject_ref_id`, поэтому выполняется один раз.
        Автор сообщения совпал с субъектом → `self_report`; субъект — другой
        участник чата → `third_party` (пересказ чужого мнения); субъект не
        участник (новость/этимология) → прежняя классификация
        (`world_knowledge`), чтобы общие знания не стали личным фактом.
        Сравнение — по устойчивому ID, а не по отображаемому имени."""
        from services import provenance
        ref = await provenance.resolve_subject_ref(
            self.db, chat_id, subject, canon=self._canon_fact_name)
        if ref.resolution == "resolved":
            try:
                if int(ref.entity_id) == int(author_uid):
                    return "self_report", ref
            except (TypeError, ValueError):              # pragma: no cover
                pass
            return "third_party", ref
        return provenance.classify_attribution_method(
            origin=origin, subject=subject, speaker=speaker,
            canon=self._canon_fact_name, participants=canons), ref

    async def _participant_display_canons(self, chat_id: int) -> dict[str, str]:
        """C4/T-795 (spec §3.C4.1-2): «карта дисплеев» чата для привязки
        фактов — участники за limits.chat_map_participants_hours (тот же
        db.get_active_participants, что C2-карта). Ключи (casefold):
        последний автор-ник участника из карты (MAX(author_name) — то, что
        LLM видел в тексте) и его display (resolve-результат: алиас при
        наличии, иначе сам ник); значение — канон участника (resolve-результат
        через алиасы). Совпадение канона с самим собой не пишется (no-op).
        Без aliases канон == display — мапа пуста (поведение до раунда 8)."""
        hours = int(hot.get("limits.chat_map_participants_hours",
                            settings.CHAT_MAP_PARTICIPANTS_HOURS) or 24)
        cap = int(hot.get("limits.chat_map_participants_cap",
                          settings.CHAT_MAP_PARTICIPANTS_CAP) or 0) or 150
        since = int(time.time()) - hours * 3600
        rows = await self.db.get_active_participants(chat_id, since, cap)
        mapping: dict[str, str] = {}
        for row in rows:
            uid = row["user_id"]
            raw = str(row["author_name"] or "").strip()
            if uid in (None, 0) or not raw:
                continue
            if self.aliases is not None:
                canon = self.aliases.resolve(int(uid), raw, None)
            else:
                canon = raw
            canon_key = canon.casefold()
            for key in {raw.casefold(), canon_key}:
                if key and key != canon_key:
                    mapping[key] = canon
        return mapping

    async def _enforce_user_quota(self, chat_id: int, target_user: str) -> None:
        """66.4 (T-482): live-фактов юзера >= квоты → вытеснить факт с
        минимальным score weight/(age_days+1) (жертвуем самым лёгким и старым).
        Защищённые факты не кандидаты (65.10); если кандидатов нет (все
        защищены) — вытеснения нет, квота мягко превышается один раз.

        P0-квота (неразрушающее вытеснение): жертва НЕ удаляется физически —
        `archive_graph_fact_for_quota` атомарно переводит её в
        status='archived_fact' и пишет журнал (reason='quota'); история,
        FTS/vec-строки и provenance остаются. Журнал/лог — только при реальном
        переходе (True), без текста факта (R17)."""
        quota = (hot.get("limits.graph_facts_per_user_quota", settings.GRAPH_FACTS_PER_USER_QUOTA) or 0)
        now = int(time.time())
        victim = await self.db.get_quota_victim(chat_id, target_user, quota, now)
        if victim is None:
            return
        archived = await self.db.archive_graph_fact_for_quota(
            victim["id"], chat_id, target_user)
        if not archived:
            return
        logger.info(
            "graphrag quota: archived fact_id=%s | chat_id=%s | user=%s | quota=%d",
            victim["id"], chat_id, target_user, quota)

    async def _dedup_decide(self, chat_id: int, fact: dict, sentence: str,
                            vector, *, tg_message_id: int | None = None,
                            meta: dict | None = None) -> dict:
        """MEMORY-04 (C-3 §3.4): единая политика решений на СУЩЕСТВУЮЩЕМ
        пути записи — ADD / ENRICH / CONFIRM / SUPERSEDE / CONTRADICT / NOOP.

        Гейт `MCA_MEMORY_MAINTENANCE_POLICY_ENABLED` (реестр `mca_gates`,
        default **OFF до приёмки**) OFF → прежний расчёт 64.1
        (`_dedup_decide_legacy`: exact→noop, cosine ≥0.95→noop, [0.85,0.95)→
        supersede, ниже→add) — паритет.
        ON (MEM-04.4/INV-06):
        * NOOP — тот же корень (`tg_message_id` сообщения-источника) уже
          записан: ноль записей, вес не растёт;
        * ENRICH — то же утверждение, но новые ПУСТЫЕ метаданные
          (period/scope/confidence): заполняются только NULL-поля. ЧЕСТНО:
          сегодня ни один вызывающий не передаёт `meta` (экстрактор не отдаёт
          период/область), поэтому ветка на этом пути недостижима и
          покрывается только пробой политики; появится вызывающий — появится
          и ENRICH без изменения решения;
        * CONFIRM — то же утверждение с другим корнем: подтверждение (вес
          ребра/`last_confirmed_at`) + evidence-link независимого корня;
        * SUPERSEDE — тот же субъект+предикат, ДРУГОЕ значение: новый факт
          (`supersedes=old`), старая строка сохраняется и закрывается по
          T_assertion поправки (не «сейчас»);
        * CONTRADICT — явное отрицание/поправка (`claim_envelope` над текстом →
          `graphrag_provenance.plan_correction`): `contradicts` + tentative +
          conflicting, истинность до разрешения не переключается. ВАЖНО:
          решение видит НОРМАЛИЗОВАННЫЙ текст утверждения (`subject predicate
          object` после `_validate_fact`), поэтому фраза-триггер должна
          оказаться внутри извлечённого утверждения; фразы из исходного
          сообщения, не попавшие в триплет, сюда не доходят;
        * ADD — новое утверждение; сходство даёт только событие
          `memory_dedupe_candidate` с id ближайшего кандидата.

        Возврат: {"action", "old_id", "old_text", "reason", "enrich",
        "targets", "candidate_id", "similarity"}. НЕ бросает: любая ошибка →
        WARNING → ADD (64.1.5). Защищённый факт не трогается ни
        подтверждением, ни инвалидацией (65.10/66.10)."""
        if not await _memory_policy_enabled(chat_id):
            return await self._dedup_decide_legacy(chat_id, fact, sentence, vector)
        try:
            if not hot.get("flags.graph_dedup_enabled", settings.GRAPH_DEDUP_ENABLED):
                return _dedup_result(DECISION_ADD, reason="dedup_disabled")
            now = int(time.time())
            key = f"{fact['subject']} {fact['predicate']} {fact['object']}"
            exact = await self.db.find_graph_fact_exact(chat_id, key, now)
            if exact is not None and \
                    not await self.db.is_fact_protected(chat_id, exact["fact"]):
                row = await self._dedup_candidate_row(chat_id, exact["id"])
                if tg_message_id is not None and row is not None \
                        and row.get("tg_message_id") is not None \
                        and int(row["tg_message_id"]) == int(tg_message_id):
                    return _dedup_result(DECISION_NOOP, old=exact,
                                         reason="same_root")
                enrich = _enrich_payload(row, meta)
                if enrich:
                    return _dedup_result(DECISION_ENRICH, old=exact,
                                         reason="metadata_gap", enrich=enrich)
                return _dedup_result(DECISION_CONFIRM, old=exact,
                                     reason="independent_root")
            same_predicate = await self._same_predicate_rows(
                chat_id, fact, now, sentence)
            if same_predicate:
                plan = _correction_plan(sentence,
                                        tuple(r["id"] for r in same_predicate))
                if plan is not None and plan.triggered:
                    return _dedup_result(
                        DECISION_CONTRADICT,
                        old={"id": plan.target_fact_ids[0],
                             "fact": same_predicate[0]["fact"]},
                        reason=plan.reason_code or "correction_phrase",
                        targets=plan.target_fact_ids)
                changed = _value_changed(fact["object"],
                                         same_predicate[0]["fact"],
                                         fact["subject"], fact["predicate"])
                if changed:
                    return _dedup_result(
                        DECISION_SUPERSEDE,
                        old={"id": same_predicate[0]["id"],
                             "fact": same_predicate[0]["fact"]},
                        reason="value_changed")
            candidate = await self._similar_candidate(chat_id, fact, vector)
            if candidate is not None:
                return _dedup_result(
                    DECISION_ADD, reason="similar_only",
                    candidate_id=int(candidate["id"]),
                    similarity=candidate["similarity"])
            return _dedup_result(DECISION_ADD, reason="new_assertion")
        except Exception:
            logger.warning(
                "graphrag dedup: check failed — fact added as before (64.1.5)",
                exc_info=True)
            return _dedup_result(DECISION_ADD, reason="policy_error")

    async def _dedup_decide_legacy(self, chat_id: int, fact: dict,
                                   sentence: str, vector) -> dict:
        """64.1 (T-462), паритет при гейте политики OFF: exact-дубль
        ('s p o' / 's p o (ctx)') → noop; KNN k=3 (та же пара сущностей):
        cosine = 1 − distance; ≥ HIGH (0.95) → noop; [LOW (0.85), HIGH) →
        supersede; < LOW → add. Вектора нет → только exact. НЕ бросает:
        любая ошибка → WARNING → add (64.1.5). Защищённый факт дедуп НЕ
        трогает (65.10)."""
        try:
            if not hot.get("flags.graph_dedup_enabled", settings.GRAPH_DEDUP_ENABLED):
                return {"action": "add", "old_id": None, "old_text": None}
            key = f"{fact['subject']} {fact['predicate']} {fact['object']}"
            exact = await self.db.find_graph_fact_exact(
                chat_id, key, int(time.time()))
            if exact is not None and \
                    not await self.db.is_fact_protected(chat_id, exact["fact"]):
                return {"action": "noop", "old_id": exact["id"],
                        "old_text": exact["fact"]}
            if vector is None or not self._vec_available:
                return {"action": "add", "old_id": None, "old_text": None}
            near = await self._dedup_knn(chat_id, vector)
            rows = await self.db.get_graph_fact_rows(
                [row["fact_id"] for row in near])
            by_id = {row["id"]: row for row in rows}
            for row in near:
                candidate = by_id.get(row["fact_id"])
                if candidate is None:
                    continue
                text = candidate["fact"] or ""
                if fact["subject"] not in text or fact["object"] not in text:
                    continue                    # не та пара сущностей
                # 65.10/66.10: защищённый факт не инвалидируется/не
                # подтверждается автоматически — пропускаем кандидата.
                if await self.db.is_fact_protected(chat_id, text):
                    continue
                cosine = 1.0 - row["distance"]
                if cosine >= (hot.get("limits.graph_dedup_similarity_high", settings.GRAPH_DEDUP_SIMILARITY_HIGH) or 0):
                    return {"action": "noop", "old_id": candidate["id"],
                            "old_text": text}
                if cosine >= (hot.get("limits.graph_dedup_similarity_low", settings.GRAPH_DEDUP_SIMILARITY_LOW) or 0):
                    return {"action": "supersede", "old_id": candidate["id"],
                            "old_text": text}
                return {"action": "add", "old_id": None, "old_text": None}
            return {"action": "add", "old_id": None, "old_text": None}
        except Exception:
            logger.warning(
                "graphrag dedup: check failed — fact added as before (64.1.5)",
                exc_info=True,
            )
            return {"action": "add", "old_id": None, "old_text": None}

    async def _dedup_candidate_row(self, chat_id: int, fact_id: int) -> dict | None:
        """Строка-кандидат с колонками политики (root/T_event/метаданные):
        `find_graph_fact_exact` отдаёт только id/fact/weight/status."""
        try:
            cursor = await self.db.db.execute(
                "SELECT id, fact, tg_message_id, valid_from, valid_to, scope, "
                "confidence_basis, memory_kind FROM graph_facts "
                "WHERE chat_id = ? AND id = ?", (int(chat_id), int(fact_id)))
            row = await cursor.fetchone()
        except Exception:
            return None
        return dict(row) if row is not None else None

    async def _same_predicate_rows(self, chat_id: int, fact: dict, now: int,
                                   sentence: str) -> list:
        """Живые строки с тем же субъектом+предикатом (префикс текста) — база
        для SUPERSEDE/CONTRADICT. Bounded LIMIT 5, без полного скана выдачи."""
        prefix = f"{fact['subject']} {fact['predicate']}"
        try:
            pattern = self.db._like_escape(prefix) + " %"
            cursor = await self.db.db.execute(
                "SELECT id, fact FROM graph_facts "
                "WHERE chat_id = ? AND status = 'confirmed' "
                "AND origin != 'bot_self_reply' "
                "AND (expires_at IS NULL OR expires_at > ?) "
                "AND fact LIKE ? ESCAPE '!' "
                "ORDER BY created_at DESC, id DESC LIMIT 5",
                (int(chat_id), int(now), pattern))
            rows = await cursor.fetchall()
        except Exception:
            logger.warning("graphrag dedup: same-predicate lookup failed",
                           exc_info=True)
            return []
        return [dict(r) for r in rows
                if str(r["fact"]).strip().casefold() != str(sentence).strip().casefold()]

    async def _similar_candidate(self, chat_id: int, fact: dict, vector):
        """Ближайший похожий кандидат — ТОЛЬКО для диагностики (событие).
        Сходство не участвует в решении (C-3 §3.4). None — кандидата нет."""
        if vector is None or not self._vec_available:
            return None
        try:
            near = await self._dedup_knn(chat_id, vector)
            rows = await self.db.get_graph_fact_rows(
                [row["fact_id"] for row in near])
            by_id = {row["id"]: row for row in rows}
            low = (hot.get("limits.graph_dedup_similarity_low",
                           settings.GRAPH_DEDUP_SIMILARITY_LOW) or 0)
            best = None
            for item in near:
                candidate = by_id.get(item["fact_id"])
                if candidate is None or candidate["fact"] is None:
                    continue
                text = str(candidate["fact"])
                if fact["subject"] not in text or fact["object"] not in text:
                    continue
                cosine = 1.0 - item["distance"]
                if cosine < low:
                    continue
                if best is None or cosine > best["similarity"]:
                    best = {"id": candidate["id"], "similarity": cosine}
            return best
        except Exception:
            return None

    async def _assertion_ts(self, chat_id: int,
                            tg_message_id: int | None) -> int | None:
        """T_assertion сообщения-источника (`smart_messages.timestamp`).
        Нет id/строки → None: отсутствующая дата ≠ `time.time()` (C-3 §3.1)."""
        if tg_message_id is None:
            return None
        try:
            cursor = await self.db.db.execute(
                "SELECT timestamp FROM smart_messages WHERE chat_id = ? "
                "AND tg_message_id = ? ORDER BY id DESC LIMIT 1",
                (int(chat_id), int(tg_message_id)))
            row = await cursor.fetchone()
        except Exception:
            return None
        if row is None or row["timestamp"] is None:
            return None
        return int(row["timestamp"])

    async def _apply_enrich(self, fact_id: int, values: dict) -> int:
        """ENRICH (C-3 §3.4/§3.7): заполняются ТОЛЬКО пустые (NULL)
        метаданные; non-NULL не перезаписывается. Возврат — число полей."""
        cols = [c for c in _ENRICHABLE_COLUMNS if values.get(c) is not None]
        if not cols:
            return 0
        sets = ", ".join(f"{c} = COALESCE({c}, ?)" for c in cols)
        try:
            cursor = await self.db.db.execute(
                f"UPDATE graph_facts SET {sets} WHERE id = ?",
                (*[values[c] for c in cols], int(fact_id)))
            await self.db.db.commit()
        except Exception:
            logger.warning("graphrag dedup: enrich failed — fail-open | "
                           "fact_id=%s", fact_id, exc_info=True)
            return 0
        return len(cols) if cursor.rowcount else 0

    async def _record_confirm_root(self, chat_id: int, fact_id: int,
                                   tg_message_id: int | None) -> None:
        """CONFIRM (C-3 §3.4): evidence-link независимого корня
        (`verification='verified'`, `independence='independent'`). Нет
        адресуемого корня → ссылка не создаётся (не выдумываем). Fail-open."""
        if tg_message_id is None:
            return
        try:
            from services import provenance
            if not provenance.provenance_enabled():
                return
            obj = await provenance.resolve_source_ref(
                self.db, provenance.graph_fact_source_ref(chat_id, fact_id))
            if obj is None:
                return
            entity_id = await provenance._message_entity_id(
                self.db, chat_id, tg_message_id)
            if not entity_id:
                return
            ref = await provenance.resolve_source_ref(
                self.db, provenance.message_source_ref(
                    chat_id=chat_id, entity_id=entity_id,
                    tg_message_id=int(tg_message_id)))
            if ref is None or ref == obj:
                return
            await provenance.add_evidence_link(self.db, provenance.EvidenceLink(
                subject_ref_id=obj, source_ref_id=ref, link_type="supports",
                method="direct_reference", verification="verified",
                independence="independent", basis="independent_root"))
        except Exception:
            logger.warning(
                "graphrag provenance: confirm link failed — fail-open | "
                "fact_id=%s", fact_id, exc_info=True)

    async def _record_contradiction(self, chat_id: int, new_fact_id: int,
                                    target_ids) -> None:
        """CONTRADICT (C-3 §3.4): `contradicts` + `tentative` + `conflicting`
        на каждую цель; истинность до разрешения НЕ переключается (нет
        инвалидации, нет удаления). Fail-open."""
        if not target_ids:
            return
        try:
            from services import provenance
            if not provenance.provenance_enabled():
                return
            obj = await provenance.resolve_source_ref(
                self.db, provenance.graph_fact_source_ref(chat_id, new_fact_id))
            if obj is None:
                return
            for tid in target_ids:
                ref = await provenance.resolve_source_ref(
                    self.db, provenance.graph_fact_source_ref(chat_id, tid))
                if ref is None:
                    continue
                await provenance.add_evidence_link(
                    self.db, provenance.EvidenceLink(
                        subject_ref_id=obj, source_ref_id=ref,
                        link_type="contradicts", method="direct_reference",
                        verification="tentative", independence="unknown",
                        basis="correction_phrase"))
                existing = await provenance.get_provenance_status(
                    self.db, ref) or {}
                await provenance.set_provenance_status(
                    self.db, ref,
                    origin_status=(existing.get("origin_status") or "unknown"),
                    conflict_status="conflicting")
        except Exception:
            logger.warning(
                "graphrag provenance: contradiction link failed — fail-open | "
                "fact_id=%s", new_fact_id, exc_info=True)

    async def _close_event_validity(self, chat_id: int, fact_id: int,
                                    assertion_ts: int) -> None:
        """T_event закрытия поправки (C-3 §3.3): `valid_to` = T_assertion
        новой поправки, НЕ «сейчас»; существующее значение не перезаписывается.
        Дополнительно — `freshness_status='superseded'` в provenance.
        Строка не удаляется. Fail-open."""
        try:
            await self.db.db.execute(
                "UPDATE graph_facts SET valid_to = ? "
                "WHERE id = ? AND valid_to IS NULL",
                (int(assertion_ts), int(fact_id)))
            await self.db.db.commit()
        except Exception:
            logger.warning(
                "graphrag dedup: valid_to write failed — fail-open | "
                "fact_id=%s", fact_id, exc_info=True)
        try:
            from services import provenance
            if not provenance.provenance_enabled():
                return
            ref = await provenance.resolve_source_ref(
                self.db, provenance.graph_fact_source_ref(chat_id, fact_id))
            if ref is None:
                return
            existing = await provenance.get_provenance_status(
                self.db, ref) or {}
            await provenance.set_provenance_status(
                self.db, ref,
                origin_status=(existing.get("origin_status") or "unknown"),
                freshness_status="superseded")
        except Exception:
            logger.warning(
                "graphrag provenance: superseded status failed — fail-open | "
                "fact_id=%s", fact_id, exc_info=True)

    async def _dedup_knn(self, chat_id: int, vector: list[float]) -> list:
        """64.1 + v6 D06 (§9A.3/§18F.4) + SXR-I6-01: KNN-дедуп по
        graph_facts_vec — кандидаты ТОЛЬКО своего чата, exact chat-scope ДО
        top-K через rowid-подзапрос источника (было: глобальный KNN → фильтр
        в Python; чужие кандидаты могли скрыть реальный дубликат своего чата
        и заполнить k до cap). Staged добор остаётся только для TTL своего
        чата; исчерпание — честное «в чате меньше фактов». БЕЗ фильтров
        origin/status — unconfirmed участвует как кандидат подтверждения."""
        now = int(time.time())
        embedding_json = json.dumps(vector)

        async def _run_knn(k: int):
            cursor = await self.db.db.execute(
                "SELECT fact_id, chat_id, expires_at, distance FROM graph_facts_vec "
                "WHERE embedding MATCH ? AND k = ? "
                + _chat_scope_rowid_clause("graph_facts"),
                (embedding_json, k, chat_id))
            return await cursor.fetchall()

        def _own_live(row) -> bool:
            return (row["chat_id"] == chat_id
                    and (row["expires_at"] is None or row["expires_at"] > now))

        rows, tele = await self._staged_knn_scope(
            _run_knn, _DEDUP_KNN_WANT, _DEDUP_KNN_CAP, _DEDUP_KNN_WANT,
            _own_live, scope="rowid")
        self._log_knn_scope(tele, "graphrag dedup", chat_id)
        return rows

    async def _save_graph_fact_embedding(self, fact_id, chat_id, fact, origin,
                                         expires_at, vector=None,
                                         batch: _EmbedBatchState | None = None
                                         ) -> bool:
        """vec-строка факта (float-канон + int8 при ON). Fail-soft: факт уже
        сохранён text-only, ошибка наружу не уходит.

        T-4878: ``batch`` — состояние logical batch. Если в batch уже доказано
        serviceability state — network-попытки НЕТ (≤1 на batch). Первое
        control-plane state помечает batch БЕЗ stacktrace (единый batch-WARN в
        `_memorize_facts_inner`); unexpected exception по-прежнему со
        stacktrace. Возвращает True, если vec-строка записана."""
        try:
            if batch is not None and batch.unavailable:
                batch.text_only += 1
                return False
            # P0-EMBED-EMPTY (R247-DEP-N1): пустой/пробельный текст факта не
            # имеет вектора — провайдеру он не отправляется (иначе 400 и
            # парковка всех ног). Факт остаётся text-only, как при любом
            # embed-сбое.
            if not str(fact or "").strip():
                if batch is not None:
                    batch.text_only += 1
                return False
            # §8.2/§8.6 (ASAP 6): запись в ACTIVE только в том же embedding
            # space (fingerprint ACTIVE + canary); иначе факт остаётся
            # text-only (FTS/source) — fail-soft, без mixed-space.
            if not await self._vec_write_allowed("graph_facts_vec"):
                if batch is not None:
                    batch.text_only += 1
                return False
            if vector is None:
                vectors = await self._embed([fact])          # ретраи 55.8 + кэш 64.4
                vector = vectors[0]
            # P0 EMBED-503-FAILOVER: после 5xx-failover вектор мог прийти с
            # другой connection — route-aware допуск существующим гейтом.
            if not await self._serving_route_write_allowed("graph_facts_vec"):
                if batch is not None:
                    from services.embedding_control_plane import (
                        EmbeddingRouteNotAdmitted)
                    batch.text_only += 1
                    batch.mark(EmbeddingRouteNotAdmitted(
                        "fallback embedding route not admitted "
                        "(compatibility unproven)"))
                return False
            async with self.db.serialized():
                await self._insert_graph_vec_row(fact_id, chat_id, fact, origin,
                                                 expires_at, vector)
                await self.db.db.commit()
            return True
        except Exception as exc:
            if batch is not None:
                batch.text_only += 1
                if _is_serviceability_error(exc):
                    batch.mark(exc)
                    return False
            logger.warning(
                "[graphrag] embed failed — fact saved text-only | fact_id=%d",
                fact_id, exc_info=True)
            return False

    # ── Раунд 4 (T-713, FR-D2, spec 3.4.3): «запомни» — user_memory ──

    async def remember_user_fact(self, chat_id: int, fact: str, *,
                                 target_user: str | None = None,
                                 ttl_days: int | None = 365) -> str:
        """Память-команда «запомни»: факт ВЕРБАТИМ (без LLM-экстракции —
        memorize_facts НЕ используется) → graph_facts origin='user_memory',
        weight=1.0, status='confirmed'. target_user — канон-имя автора
        (юзер) или None (админ/модер → факт чата). ttl_days: 0/None → вечно
        (expires_at NULL), иначе now + ttl_days*86400 (множитель (0.5+weight)
        НЕ применяется — TTL задан прямо). Exact-дедуп по
        (chat_id, origin, target_user IS NOT DISTINCT FROM, lower(fact)),
        живые строки → «duplicate» (повторно НЕ вставляем). FTS-строка —
        внутри insert_graph_fact; vec-строка — fail-open при embed-сбое
        (WARNING, FTS жив; иначе добирает ленивый backfill на старте).
        user_memory НЕ создаёт nodes/edges (прямой INSERT, не граф-триплет).
        Возвращает "saved" | "duplicate"."""
        fact = " ".join(str(fact or "").split())
        if not fact:
            return "duplicate"                  # пусто — noop (parse уже отсеял)
        # ── MCA-22 (C4, T-4292/T-4293; ADR-1028-6 D4/D5): producer-validator
        # «запомни»-пути (ТОЛЬКО personal-скоуп: target_user — факт о
        # себе/себе-атрибутированный; чат-скоуп (target_user=None, админ) —
        # не personal fact, гейтинг не применим). Write-gating:
        # negation/deny («я не говорил, что X») и gated speech acts
        # (question/hypothesis/joke/command) personal fact НЕ создают
        # (truth-set D). Self-report: subject = speaker (запрещённого
        # fallback subject=sender здесь нет — store сам атрибутирует
        # канон-имени автора). Gate OFF → паритет baseline.
        try:
            from services import claim_envelope as _ce
            if target_user is not None:
                outcome, reason = _ce.gate_personal_text_write(fact)
                if outcome == _ce.OUTCOME_REJECTED:
                    try:
                        from services import mca_events
                        mca_events.emit_mca_event(
                            "personal_fact_gated", outcome="skipped",
                            component="user_memory",
                            reason_code=(reason or
                                         "subject_unresolved_skipped"),
                            chat_id=int(chat_id))
                    except Exception:
                        pass
                    logger.info(
                        "[user_memory] gated by validator | chat_id=%s | "
                        "outcome=%s | reason=%s", chat_id, outcome, reason)
                    return "skipped_gated"
        except Exception:
            logger.warning("[user_memory] validator failed — fail-open",
                           exc_info=True)
        expiry = (None if ttl_days in (None, 0)
                  else int(time.time() + int(ttl_days) * 86400))
        now = int(time.time())
        try:
            # Exact-дедуп (3.4.3/FR-D2): тот же scope (target_user IS NOT
            # DISTINCT FROM — NULL-факт чата общий) и тот же текст. lower()
            # в SQLite не фолдит кириллицу → сравнение casefold в Python
            # (факт НЕ должен задваиваться при разнице регистра).
            cursor = await self.db.db.execute(
                "SELECT fact FROM graph_facts "
                "WHERE chat_id = ? AND origin = 'user_memory' "
                "AND (target_user IS ? OR target_user IS NULL) "
                "AND (expires_at IS NULL OR expires_at > ?) LIMIT 100",
                (chat_id, target_user, now))
            needle = fact.casefold()
            for row in await cursor.fetchall():
                if str(row["fact"] or "").casefold() == needle:
                    return "duplicate"
            fact_id = await self.db.insert_graph_fact(
                chat_id, fact, "user_memory", expiry,
                target_user=target_user, weight=1.0)
            if self._vec_available:
                await self._save_graph_fact_embedding(
                    fact_id, chat_id, fact, "user_memory", expiry)
            logger.info(
                "[user_memory] remember | chat_id=%s | target_user=%r | "
                "ttl_days=%s | fact_id=%d", chat_id, target_user, ttl_days,
                fact_id)
            return "saved"
        except Exception:
            logger.warning(
                "[user_memory] remember failed — fail-open | chat_id=%s",
                chat_id, exc_info=True)
            raise

    # ── Раунд 10.14 (F1, ADR-1014-2 D1/D3, spec §3.2): self-факты бота ──

    async def memorize_self_reply(self, chat_id: int, essence: str) -> int:
        """Запись СУТИ собственного ответа бота (origin='bot_self_reply').

        Гейты: флаг flags.bot_self_awareness_enabled (дефолт True — UPD п.2) и
        непустая суть; иначе 0 (факт не пишется). Вес — hot-ключ
        limits.graph_fact_weight_bot (дефолт settings.GRAPH_FACT_WEIGHT_BOT=0.2),
        важность 2 (ниже пользовательских), kind='fact', target_user=None.
        SPEECH-P0-A2 (§self-echo): status='tentative' — ответ бота НЕ
        подтверждённое знание о мире. `insert_graph_fact` принимает статус
        вербатим (CHECK на status нет), а существующие retrieval-фильтры
        (`status IN ('confirmed','archived_belief')` в FTS/KNN) уже не
        отдают такой факт как фактический RAG — дополнительный классификатор
        не нужен. Origin остаётся 'bot_self_reply' (прошлые слова бота —
        только style anchors/интонация, не факты). TTL — как у прямого чата:
        None/0 → вечно, иначе
        now + ttl_days*86400*(0.5+weight). Вербатим (суть уже готова — LLM-
        экстрактор отработал в self_reflection), узлы/рёбра НЕ создаются
        (прямой INSERT, как user_memory). Возвращает fact_id (0 — пропуск).
        Vec-строка — best-effort (fail-open, FTS жив)."""
        if not await _chat_limit(
                chat_id, "flags.bot_self_awareness_enabled",
                hot.get("flags.bot_self_awareness_enabled",
                        settings.BOT_SELF_AWARENESS_ENABLED)):
            return 0
        essence = " ".join(str(essence or "").split())
        if not essence:
            return 0
        try:
            weight = _clamp_weight(await _chat_limit(
                chat_id, "limits.graph_fact_weight_bot",
                hot.get("limits.graph_fact_weight_bot",
                        settings.GRAPH_FACT_WEIGHT_BOT)))
            ttl_days = (await _chat_limit(
                chat_id, "limits.chat_direct_reply_ttl_days",
                hot.get("limits.chat_direct_reply_ttl_days",
                        settings.CHAT_DIRECT_REPLY_TTL_DAYS)) or 0)
            expiry = (None if ttl_days in (None, 0)
                      else int(time.time() + ttl_days * 86400.0
                               * (0.5 + weight)))
            fact_id = await self.db.insert_graph_fact(
                chat_id, essence, "bot_self_reply", expiry,
                target_user=None, status="tentative", weight=weight,
                importance=2, kind="fact")
            if self._vec_available and fact_id:
                await self._save_graph_fact_embedding(
                    fact_id, chat_id, essence, "bot_self_reply", expiry)
            logger.info(
                "[self_reply] memorize | chat_id=%s | fact_id=%s | weight=%.2f",
                chat_id, fact_id, weight)
            return fact_id
        except Exception:
            logger.warning(
                "[self_reply] memorize failed — fail-open | chat_id=%s",
                chat_id, exc_info=True)
            return 0

    # ── GraphRAG v2: гибридный RAG (Epic 46, Section 55.6) ────────

    async def get_rag_context(self, chat_id: int, query: str, *,
                              sort_by_timestamp: bool = False,
                              include_direct_reply: bool = False) -> str:
        """Гибридный RAG (55.6): векторный поиск по graph_facts_vec (KNN) →
        FTS5-фолбек (graph_facts_fts). Ленивый TTL (D175). Возвращает КАНОН-XML
        или "". НИКОГДА не бросает (любая ошибка → WARNING → "").
        Epic 50 (58.8, D206): sort_by_timestamp=True (ТОЛЬКО DirectChat) —
        стабильная сортировка фактов по created_at ASC (таймлайн
        <RAG_Memory>); include_direct_reply=True — origin='bot_direct_reply'
        участвует (default False: direct-флуд не подмешивается в чужие
        пайплайны)."""
        if not hot.get("flags.graph_rag_enabled", settings.GRAPH_RAG_ENABLED):
            return ""
        try:
            facts = await self._search_graph_facts(
                chat_id, str(query or ""), (await _chat_limit(
                    chat_id, "limits.graph_rag_facts_limit",
                    hot.get("limits.graph_rag_facts_limit",
                            settings.GRAPH_RAG_FACTS_LIMIT)) or 0),
                include_direct_reply=include_direct_reply)
        except Exception:
            logger.warning("graphrag RAG: search failed — empty context | chat_id=%s",
                           chat_id, exc_info=True)
            return ""
        if sort_by_timestamp:
            facts = order_rag_facts_asc(facts)   # стабильная сортировка, ASC (D206)
        # Раунд 4 (T-724, FR-F1; F1/T-1418): рендер 3/4-кортежей (origin, fact,
        # created_at[, author]) — дата-префикс '[ММ.ГГГГ | Автор: X] ' в
        # контексте («что было N-числа» через RAG); UTC (см. _fact_prefix).
        context = build_rag_context(facts)
        _rag_max_chars = await _chat_limit(
            chat_id, "limits.graph_rag_context_max_chars",
            hot.get("limits.graph_rag_context_max_chars",
                    settings.GRAPH_RAG_CONTEXT_MAX_CHARS))
        if context and len(context) > (_rag_max_chars or 0):
            logger.warning("graphrag RAG: context truncated to %d chars | chat_id=%s",
                           (_rag_max_chars or 0), chat_id)
            context = context[:(_rag_max_chars or 0)]
        if context:
            logger.info("graphrag RAG: facts=%d | chat_id=%s | chars=%d",
                        len(facts), chat_id, len(context))
        return context

    # ── RAG-факты direct-пути (Раунд 8: F1/T-807, F2/T-808, F4/T-810) ──

    def _mark_rag_usage(self, chat_id: int, fact_ids, now: int) -> None:
        """P0-HA RELEVANCE (§11): пометка «факт подавался в контекст ответа».

        Process-local (перезапуск процесса сбрасывает — штраф bounded и
        recency-природы, durable-учёт не требуется). Bounded: превышение
        лимитов вытесняет самые старые записи. Только id/счётчики (R17).
        Никогда не бросает (учёт не может сломать выдачу)."""
        try:
            per_chat = self._rag_usage.get(chat_id)
            if per_chat is None:
                if len(self._rag_usage) >= _RAG_USAGE_MAX_CHATS:
                    oldest = min(
                        self._rag_usage,
                        key=lambda c: max((e[1] for e in
                                           self._rag_usage[c].values()),
                                          default=0))
                    self._rag_usage.pop(oldest, None)
                per_chat = self._rag_usage[chat_id] = {}
            now = int(now)
            for fid in fact_ids:
                entry = per_chat.get(fid)
                if entry is None:
                    if len(per_chat) >= _RAG_USAGE_MAX_PER_CHAT:
                        oldest_fid = min(per_chat,
                                         key=lambda f: per_chat[f][1])
                        per_chat.pop(oldest_fid, None)
                    per_chat[fid] = [1, now]
                else:
                    entry[0] += 1
                    entry[1] = now
        except Exception:
            logger.debug("graphrag RAG: usage mark skipped | chat_id=%s",
                         chat_id)

    def _rag_usage_penalty(self, chat_id: int, fact_id, now: int) -> float:
        """P0-HA RELEVANCE (§11): bounded-штраф релевантности за недавние
        повторные подачи того же факта в ответы.

        Применяется ТОЛЬКО на passive direct-доставке (include_self=True,
        ambient-инжект <RAG_Memory>); явные запросы (tool/search-пути) не
        штрафуются — H24. Молчание дольше окна → 0; внутри окна —
        min(cap, step × подачи). Детерминированный; любые темы/имена при
        одинаковых условиях штрафуются одинаково (без списков тем). Факт
        остаётся находимым: штраф влияет только на позицию в уже
        отобранной выдаче, состав доставки не меняет (H24)."""
        try:
            per_chat = self._rag_usage.get(chat_id)
            if not per_chat:
                return 0.0
            entry = per_chat.get(fact_id)
            if entry is None:
                return 0.0
            if int(now) - entry[1] > _RAG_USAGE_WINDOW_SEC:
                return 0.0
            return min(_RAG_USAGE_PENALTY_CAP,
                       _RAG_USAGE_PENALTY_STEP * entry[0])
        except Exception:
            return 0.0

    async def get_rag_facts(self, chat_id: int, query: str, *,
                            include_direct_reply: bool = False,
                            include_self: bool = False,
                            with_meta: bool = False) -> list:
        """F1/T-807 (spec §3.F1): кандидаты RAG direct-пути как список
        4-кортежей (origin, fact, rag_ts, target_user) в порядке
        РЕЛЕВАНТНОСТИ — KNN: rel = cosine × w_eff + MMR (_knn_graph_facts);
        FTS-фолбэк: w_eff DESC. rag_ts = COALESCE(message_timestamp,
        created_at); target_user = автор факта (F1/T-1418). Хронологическая
        сортировка sort_by_timestamp НЕ применяется (она осталась только у
        get_rag_context для search/factcheck/скриптов — те пути не тронуты;
        даты остаются ВНУТРИ каждого факта для рендера). Никогда не бросает:
        выключенный RAG/любая ошибка → [] (WARNING).
        Раунд 10.14 (F1, ADR-1014-2 D7): include_self=True (только direct-
        путь) → origin='bot_self_reply' участвует; default False — self не
        виден чужим пайплайнам.
        P0-HA RELEVANCE (§10/§11): поданные факты (только direct-путь,
        include_self=True) помечаются process-local учётом подач внутри
        _search_graph_facts/_knn_graph_facts, пока известен graph_facts.id
        (в том числе факты с tg_message_id — их наружный item_id «tg:…» id
        факта не несёт); повторные подачи получают bounded-штраф
        релевантности (см. _rag_usage_penalty), влияющий только на ПОРЯДОК
        уже отобранной выдачи — состав доставки определяет базовый
        penalty-free ранг (H24). Пометка и штраф действуют
        ТОЛЬКО на этом passive-пути доставки контекста: явные запросы
        (tool/search-пути, include_self=False) не помечаются и не
        штрафуются — явный вопрос о старом событии находит его даже при
        конкуренции с соседями по ключу (H24)."""
        if not hot.get("flags.graph_rag_enabled", settings.GRAPH_RAG_ENABLED):
            return []
        try:
            facts = await self._search_graph_facts(
                chat_id, str(query or ""),
                (hot.get("limits.graph_rag_facts_limit",
                         settings.GRAPH_RAG_FACTS_LIMIT) or 0),
                include_direct_reply=include_direct_reply,
                include_self=include_self, with_meta=with_meta)
        except Exception:
            logger.warning(
                "graphrag RAG: facts search failed — empty list | chat_id=%s",
                chat_id, exc_info=True)
            return []
        return facts

    async def retrieve_fact_candidates(self, chat_id, query, *,
                                       limit=None, include_direct_reply=False,
                                       include_self=False,
                                       include_archived=False,
                                       policy: str = "operative",
                                       stats: dict | None = None) -> list:
        """MCA-07 (T-3844): кандидаты-факты со стабильным `id` и источником
        (единый retrieval-контракт). REUSE `_search_graph_facts(with_meta=True)`
        — второго retrieval НЕ создаётся. Возвращает список dict:
        ``{id, item_id, origin, fact, rag_ts, target_user, tg_message_id,
        forward_from, score}`` в порядке релевантности. Никогда не бросает:
        выключенный RAG/ошибка → [] (WARNING).

        MEMORY-06 (§4.4/§7.1): `include_archived` — ТОЛЬКО явный исторический
        путь (обычные reply/initiative/context читают live-набор). Default
        False: неразрушающе вытесненные квотой факты (`archived_fact`) в
        обычную выдачу не попадают.

        VMQ-MEM-TIME (§2/§3): `policy` — закрытая политика временнóго охвата
        (`operative|historical|auto`, нормализуется на сервере). Для
        `historical|auto` пул включает `archived_fact` (квота — оперативный
        набор, не граница истории), а возраст не является множителем
        значимости. `stats` — необязательный приёмник счётчиков исключений
        (квота/статус/давность) для наблюдаемости; текстов фактов в нём нет.
        """
        if not hot.get("flags.graph_rag_enabled", settings.GRAPH_RAG_ENABLED):
            return []
        try:
            limit = (limit if limit is not None else
                     (hot.get("limits.graph_rag_facts_limit",
                              settings.GRAPH_RAG_FACTS_LIMIT) or 0))
            return await self._search_graph_facts(
                chat_id, str(query or ""), limit,
                include_direct_reply=include_direct_reply,
                include_self=include_self, with_meta=True,
                include_archived=bool(include_archived),
                policy=policy, stats=stats)
        except Exception:
            logger.warning(
                "graphrag retrieval: fact candidates failed — empty | "
                "chat_id=%s", chat_id, exc_info=True)
            return []

    async def expired_memory_overview(self, chat_id=None) -> dict:
        """B03.3 (v6.3): recency-классификация expired-памяти (данные для
        блока «Просрочено N»: сколько доступно поиску / требует перепроверки /
        superseded). Bounded COUNT-агрегаты, без re-embedding и выборки
        контента. Никогда не бросает (fail-open → нули + флаг ошибки)."""
        try:
            return await self.db.expired_graph_facts_overview(chat_id)
        except Exception:
            logger.warning("graphrag memory: expired overview failed",
                           exc_info=True)
            return {"now_ts": int(time.time()), "expired_total": 0,
                    "expired_searchable": 0, "needs_recheck": 0,
                    "superseded_total": 0, "error": "overview_failed"}

    async def rerank_rag_facts(self, query: str, facts: list) -> list:
        """F4/T-810 (spec §3.F4): LLM-фильтр кандидатов direct-RAG после F1/F2,
        ПЕРЕД рендером. Кандидаты сериализуются нумерованным списком
        '1. [{label}] {date} {text}' (формат F3); выжившие факты сохраняют
        исходный rel-порядок.

        ASAP-3.2 (T-4193, §10–§12, ADR-1028-5 D3): строгий JSON-контракт
        `{"selected":[...]}` + robust-парсер (JSON → fences → substring →
        legacy numeric; детерминированный локальный repair, второй
        LLM-вызов ради formatting запрещён); acceptance ТОЛЬКО in-range
        candidate IDs (`select_by_rerank`); валидный пустой выбор → ПУСТО;
        `invalid`/`timeout`/`error` → детерминированный pre-rerank-bounded
        fallback (retrieval-порядок, top-k). Observability §12:
        candidate_count/selected_count/parser status/provider/model/
        latency/response_format/fallback + метрика `rerank_invalid_rate`
        (сырые приватные факты НЕ логируются — Q9). OFF typed-гейта →
        прежнее fail-open поведение (паритет baseline).
        Вызывается ТОЛЬКО при flags.chat_rag_rerank_enabled=True."""
        if not facts:
            return facts
        typed = mca_gates.typed_reranker_enabled()
        candidates = "\n".join(
            f"{i}. {_format_origin_labeled_line(item)}"
            for i, item in enumerate(facts, 1))
        started = time.monotonic()
        try:
            raw = await self.llm.generate([
                {"role": "system", "content": _CHAT_RAG_RERANK_SYSTEM_PROMPT},
                {"role": "user", "content": (
                    f"<query>{escape_xml_text(str(query or ''))}</query>\n\n"
                    f"<candidates>\n{candidates}\n</candidates>")},
            ], **task_call_kwargs("memory.rerank"))
        except Exception as exc:
            latency_ms = int((time.monotonic() - started) * 1000)
            status = _mca_rc.classify_rerank_exception(exc)
            provider, model = _llm_identity(self.llm)
            _record_rerank_outcome(
                status, status=status, provider=provider, model=model,
                latency_ms=latency_ms, candidate_count=len(facts),
                fallback=True)
            logger.warning(
                "graphrag RAG: chat rerank failed ('%s') — %s",
                type(exc).__name__,
                "typed bounded fallback" if typed else "original facts")
            if typed:
                return self._typed_rerank_fallback(facts, status, exc)
            return facts
        latency_ms = int((time.monotonic() - started) * 1000)
        if typed:
            return self._typed_rerank_apply(facts, raw, latency_ms)
        provider, model = _llm_identity(self.llm)
        picked = {int(n) for n in re.findall(r"\d+", str(raw or ""))
                  if 1 <= int(n) <= len(facts)}
        if not picked:
            # typed OFF: прежнее fail-open (все факты), но исход фиксируется,
            # чтобы отчёт прогона не читал чужой/устаревший `_RERANK_LAST`.
            _record_rerank_outcome(
                "empty", status="legacy_empty_failopen", provider=provider,
                model=model, latency_ms=latency_ms,
                candidate_count=len(facts), selected_count=len(facts),
                response_format="numeric", fallback=False)
            logger.info(
                "graphrag RAG: chat rerank parsed no numbers — original facts")
            return facts
        _record_rerank_outcome(
            "ok", status="legacy_ok", provider=provider, model=model,
            latency_ms=latency_ms, candidate_count=len(facts),
            selected_count=len(picked), response_format="numeric",
            fallback=False)
        logger.info("graphrag RAG: chat rerank OK | %d -> %d facts",
                    len(facts), len(picked))
        return [item for i, item in enumerate(facts, 1) if i in picked]

    def _typed_rerank_apply(self, facts: list, raw,
                            latency_ms: int = 0) -> list:
        """ASAP-3.2 (T-4193): типизированное применение ответа reranker.

        Robust-парсер (JSON/fences/legacy numeric) → ``ok`` (in-range)/
        ``empty`` (валидный пустой → ПУСТО, A05)/``invalid`` → bounded
        pre-rerank-fallback. Событие стадии `reranker` (REUSE mca-13) с
        safe-полями §12 (БЕЗ raw-текста/фактов — Q9)."""
        provider, model = _llm_identity(self.llm)
        kind, numbers, mode = parse_rerank_selected(raw)
        if kind == "empty_response":
            # P0C-INT R3: пустой ОТВЕТ провайдера — сбой, не решение модели.
            # Детерминированный bounded pre-rerank-fallback + пометка
            # `fallback=true`; за «релевантный результат» это не выдаётся.
            logger.warning("graphrag RAG: chat rerank(typed) EMPTY RESPONSE "
                           "| %d facts -> bounded pre-rerank fallback",
                           len(facts))
            return self._typed_rerank_fallback(
                facts, "empty_response", None, latency_ms=latency_ms,
                response_format=mode, provider=provider, model=model)
        if kind == "empty":
            _record_rerank_outcome("empty", status="empty",
                                   provider=provider, model=model,
                                   latency_ms=latency_ms,
                                   candidate_count=len(facts),
                                   selected_count=0, response_format=mode,
                                   fallback=False)
            logger.info("graphrag RAG: chat rerank(typed) valid EMPTY | %d "
                        "facts -> 0 (не все кандидаты) | mode=%s",
                        len(facts), mode)
            _mca_rc.emit_stage_event(
                "reranker", "success", reason_code="retrieval_empty",
                candidate_count=len(facts), selected_count=0,
                model=model, provider=provider, latency_ms=latency_ms,
                response_format=mode, fallback=False)
            return []
        status = _mca_rc.RERANK_OK if kind == "ok" else _mca_rc.RERANK_INVALID
        # Номера в ответе LLM — 1-based ПОЗИЦИИ отрендеренного списка
        # ('1. ...', формат F3), а НЕ `candidate["id"]` (у продовых фактов id
        # — row-id graph_facts; позиционный маппинг обязателен, иначе
        # валидный ответ терял бы все кандидаты). Range-acceptance — по
        # позиции (1..N), что и есть «только in-range candidate IDs» §11.
        result = _mca_rc.select_by_rerank(
            facts, status, numbers,
            id_of=lambda candidate, index: str(index + 1))
        if result.status == _mca_rc.RERANK_OK:
            # Порядок = оценке (по selected), а не входному.
            by_pos = {str(i + 1): item for i, item in enumerate(facts)}
            kept = [by_pos[item.id] for item in result.selected
                    if item.id in by_pos]
            _record_rerank_outcome("ok", status="ok", provider=provider,
                                   model=model, latency_ms=latency_ms,
                                   candidate_count=len(facts),
                                   selected_count=len(kept),
                                   response_format=mode, fallback=False)
            logger.info("graphrag RAG: chat rerank(typed) OK | %d -> %d facts"
                        " | mode=%s | latency_ms=%d", len(facts), len(kept),
                        mode, latency_ms)
            _mca_rc.emit_stage_event(
                "reranker", "success", candidate_count=len(facts),
                selected_count=len(kept), model=model, provider=provider,
                latency_ms=latency_ms, response_format=mode, fallback=False)
            return kept
        # invalid (prose / вне диапазона) → детерминированный bounded
        # pre-rerank-fallback; сам факт invalid — наблюдаемое событие.
        return self._typed_rerank_fallback(facts, result.status, None,
                                           latency_ms=latency_ms,
                                           response_format=mode,
                                           provider=provider, model=model)

    def _typed_rerank_fallback(self, facts: list, status: str, exc,
                               *, latency_ms: int = 0,
                               response_format: str = "",
                               provider: str = "", model: str = "") -> list:
        """Детерминированный pre-rerank-порядок, ограниченный top_k (D3).

        Отдельно наблюдаемое состояние (статус + `reason_code`), НЕ «все
        кандидаты» и НЕ валидный пустой список."""
        limit = _mca_rc.fallback_top_k(len(facts))
        fallback = facts[:limit]
        reason = {"timeout": "rerank_timeout", "invalid": "rerank_invalid",
                  "empty_response": "rerank_empty_response"}.get(
            status, "rerank_invalid")
        _record_rerank_outcome(
            "timeout" if status == "timeout" else
            ("error" if status == "error" else "invalid"),
            status=status, provider=provider, model=model,
            latency_ms=latency_ms, candidate_count=len(facts),
            selected_count=len(fallback),
            response_format=response_format, fallback=True)
        logger.warning("graphrag RAG: chat rerank(typed) %s — bounded "
                       "fallback | kept=%d/%d | mode=%s | latency_ms=%d",
                       status, len(fallback), len(facts), response_format,
                       latency_ms)
        _mca_rc.emit_stage_event("reranker", "failed", reason_code=reason,
                                 candidate_count=len(facts),
                                 selected_count=len(fallback),
                                 latency_ms=latency_ms,
                                 response_format=response_format,
                                 model=model, provider=provider,
                                 fallback=True)
        return fallback

    async def fetch_golden_facts(self, chat_id: int, query: str, *,
                                 min_importance: int, min_age_days: int,
                                 limit: int) -> list:
        """«Золотые» факты чата (Раунд 9, spec §3.5.1/E1, §3.5.2/E2):
        старые (давность ≥ min_age_days по COALESCE(message_timestamp,
        created_at)) важные (importance ≥ min_importance) confirmed
        kind='fact' чата, релевантные query (FTS-матч тем же путём
        search_graph_facts_fts, но с SQL-фильтром золотых в database.py;
        beliefs исключены на SQL: kind='fact' — у убеждений нет даты
        события). Порядок — по FTS-рангу (дешёвый текстовый матч темы).

        Возвращает список dict {id, fact, origin, created_at, rag_ts,
        importance, weight, ...} (первые `limit`). НИКОГДА не бросает:
        выключенный RAG/пустой query/ошибка → [] (WARNING, NFR-6)."""
        if not hot.get("flags.graph_rag_enabled", settings.GRAPH_RAG_ENABLED):
            return []
        if not str(query or "").strip():
            return []
        try:
            now = int(time.time())
            keywords = _TOKEN_RE.findall(str(query).lower())
            match_query = build_fts_query(keywords)
            if not match_query:
                return []
            rows = await self.db.search_golden_facts_fts(
                chat_id, match_query,
                max(1, int(limit or 1)) * 2, now,
                min_importance=max(1, int(min_importance or 0)),
                max_age_ts=now - max(0, int(min_age_days or 0)) * 86400)
            return [dict(r) for r in rows[: max(1, int(limit or 1))]]
        except Exception:
            logger.warning(
                "graphrag: golden facts search failed — empty list | "
                "chat_id=%s", chat_id, exc_info=True)
            return []

    async def _search_graph_facts(self, chat_id, query, limit,
                                  include_direct_reply=False,
                                  include_self=False,
                                  with_meta: bool = False,
                                  include_archived: bool = False,
                                  policy: str = "operative",
                                  stats: dict | None = None) -> list:
        """[(origin, fact, rag_ts, target_user), ...]. Vec-путь: _ensure_vec_retry
        (55.8) → KNN (66.6: int8-coarse → float-реранк; 66.8: MMR); фейл
        embed/vec → FTS-фолбек. Epic 50 (58.8, D206): default — фильтр origin=
        'bot_direct_reply'. Epic 60 (66.3/66.5): FTS-путь — top-2×limit по
        rank → пересортировка по w_eff DESC → touch (продление жизни).
        F1/T-1418: rag_ts = COALESCE(message_timestamp, created_at),
        target_user — автор факта (4-й элемент). Раунд 10.14 (F1, ADR-1014-2
        D7): include_self=True (direct-путь) пропускает origin='bot_self_reply'.
        P0-квота: include_archived=True — архивно-историческое чтение: KNN и
        FTS-фолбек видят и неразрушающе вытесненные квотой 'archived_fact'
        (тот же include_archived-контракт, что у search_graph_facts_fts).
        Default False — обычная выдача архивных фактов не возвращает."""
        now = int(time.time())
        # P0-EMBED-EMPTY (R247-DEP-N1): пустой запрос (медиа-сообщение без
        # текста → `message.text is None` → `_build_rag_block(query="")`) не
        # имеет семантического смысла: векторная нога НЕ выполняется (иначе
        # `_embed([""])` → 400 у всех ног → 60 s cooldown и text-only факты).
        # Та же честная деградация, что у FTS-ветки ниже (`match_query` пуст)
        # и у `fetch_golden_facts`.
        if not str(query or "").strip():
            return []
        # MCA-07 D4/A06: несовпадающее поколение → FTS-only (не смешиваем).
        if await self._ensure_vec_retry() and \
                await self._index_generation_ok("graph_facts_vec"):
            try:
                # ASAP-4 (T-4406): query-embed = P0 (online retrieval).
                vectors = await self._embed([query], priority=_PRIO_QUERY)
                if vectors and vectors[0]:
                    rows = await self._knn_graph_facts(
                        chat_id, vectors[0], limit,
                        include_direct_reply=include_direct_reply,
                        include_self=include_self, with_meta=with_meta,
                        include_archived=include_archived,
                        policy=policy, stats=stats)
                    if rows:
                        return rows
            except Exception as exc:
                self._embed_degraded_at = time.monotonic()
                # ASAP-4 §31 + T-4879: известные control-plane состояния →
                # coalesced INFO (без WARNING-спама на каждый query);
                # остальные классы — как раньше (со stacktrace).
                from services.embedding_control_plane import (
                    coalesced_state_log)
                if _is_serviceability_error(exc):
                    coalesced_state_log(
                        f"rag_fts_fallback:{chat_id}",
                        "graphrag RAG: embedding unavailable — FTS fallback",
                        level=logging.INFO, chat_id=chat_id,
                        state=type(exc).__name__,
                        next_allowed_at=getattr(exc, "next_allowed_at", None)
                        or "-")
                else:
                    logger.warning("graphrag RAG: KNN failed — FTS fallback | chat_id=%s",
                                   chat_id, exc_info=True)
        keywords = _TOKEN_RE.findall(str(query).lower())
        match_query = build_fts_query(keywords)
        if not match_query:
            return []
        policy = _memory_policy(policy)
        historical = policy in _HISTORICAL_POLICIES
        rows = await self.db.search_graph_facts_fts(
            chat_id, match_query, limit * 2, now,
            include_direct_reply=include_direct_reply,
            include_self=include_self,
            include_archived=bool(include_archived or historical))
        rows = [r for r in rows if not _is_historical_search_row(r)]
        # 66.3 (T-481): время-взвешивание в Python (SQL-ранг не меняем);
        # стабильная сортировка — равные w_eff сохраняют FTS-порядок.
        # B4-1 (F5, ADR-1018-5 D7): × ограниченный множитель importance, чтобы
        # мета-факт (imp=1) не перебивал важные факты в RAG-выборке.
        # B03.2 (v6.3): fresh-first → по необходимости дополняем архивными
        # (expired) со снижением trust (пенальти к рангу); expired не входят
        # в touch (без немого продления TTL). Флаг flags.memory_archive_
        # retrieval (default ON) — общий выключатель архивного top-up.
        archive_flag_on = bool(hot.get("flags.memory_archive_retrieval", True))
        expired_penalty = float(hot.get(
            "limits.expired_retrieval_penalty", 0.25) or 0.25)
        fresh_ids = {r["id"] for r in rows}
        expired_rows: list = []
        if len(rows) < limit and archive_flag_on:
            try:
                exp_rows = await self.db.search_graph_facts_fts(
                    chat_id, match_query, limit * 2, now,
                    include_direct_reply=include_direct_reply,
                    include_self=include_self, include_expired=True)
            except Exception:
                logger.warning("graphrag RAG: expired FTS top-up failed",
                               exc_info=True)
                exp_rows = []
            now_i = now
            expired_rows = [
                r for r in exp_rows
                if r["id"] not in fresh_ids
                and not _is_historical_search_row(r)
                and r["expires_at"] is not None
                and r["expires_at"] <= now_i]
        expired_row_ids = {r["id"] for r in expired_rows}

        def _base_rank_key(r):
            if historical:
                # VMQ-MEM-TIME (§3): в исторической/автоматической политике
                # score = H × R: смысл × вес×provenance. Возрастной множитель
                # не участвует, статус `archived_fact` не штрафуется (квота —
                # не ложность); FTS-путь не даёт cosine — H = важность
                # (нейтральный смысловой множитель), решение о составе
                # остаётся за релевантностью FTS-ранга выше.
                return _policy_score(_importance_factor(_row_importance(r)),
                                     r, now, policy)
            base = (_effective_weight(r["weight"], r["last_confirmed_at"],
                                      now)
                    * _importance_factor(_row_importance(r)))
            if r["id"] in expired_row_ids:
                base -= expired_penalty
            # P0-квота: в archival-режиме (include_archived) вытесненный
            # квотой факт показывается ниже живых — история, не текущее знание.
            if str(r["status"] or "") == "archived_fact":
                base -= expired_penalty
            return base

        # Состав выдачи (top-limit) определяет базовый penalty-free ранг
        # (B4-1/B03.2-пенальти в базе, стабильная сортировка — равные w_eff
        # сохраняют FTS-порядок).
        ranked = sorted(list(rows) + expired_rows, key=_base_rank_key,
                        reverse=True)
        kept = ranked[:limit]
        # P0-HA RELEVANCE (§11, правка ревью #2): bounded-штраф повторных
        # подач — ТОЛЬКО passive direct-доставка (include_self=True) и
        # ТОЛЬКО порядок уже отобранной выдачи: fact, входивший бы в
        # top-limit без штрафа, остаётся в выдаче на затухшей позиции
        # (H24); штраф никогда не выталкивает факт за границу top-limit и
        # не проталкивает чужие внутрь. Пустой учёт → перестановка
        # тождественна (байт-паритет).
        if include_self and len(kept) > 1:
            kept = sorted(
                kept,
                key=lambda r: (_base_rank_key(r)
                               - self._rag_usage_penalty(chat_id, r["id"],
                                                         now)),
                reverse=True)
        fresh_kept = [r for r in kept if r["id"] not in expired_row_ids]
        if fresh_kept and hot.get("flags.graph_fact_touch_enabled", settings.GRAPH_FACT_TOUCH_ENABLED):
            # P0-HA RELEVANCE (§10): факты с provenance «порождены выходом
            # бота» (bot_self_reply/bot_direct_reply) НЕ получают продление
            # TTL от RAG-хитов («используется — живёт»): частота собственных
            # пересказов бота не увеличивает значимость события. Provenance
            # по origin-колонке, не список тем; память не удаляется.
            touch_ids = [r["id"] for r in fresh_kept
                         if str(r["origin"] or "")
                         not in _BOT_GENERATED_ORIGINS]
            bot_skipped = len(fresh_kept) - len(touch_ids)
            if touch_ids:
                try:
                    await self.db.touch_graph_facts(
                        touch_ids, (hot.get("limits.graph_fact_touch_extend_days", settings.GRAPH_FACT_TOUCH_EXTEND_DAYS) or 0),
                        (hot.get("limits.chat_direct_reply_ttl_days", settings.CHAT_DIRECT_REPLY_TTL_DAYS) or 0), (hot.get("limits.graph_fact_ttl_days", settings.GRAPH_FACT_TTL_DAYS) or 0),
                        now)
                except Exception:
                    logger.warning("graphrag RAG: touch failed | chat_id=%s",
                                   chat_id, exc_info=True)
            if bot_skipped:
                # R17-safe: только счётчики, без содержимого фактов.
                logger.info("graphrag RAG: touch bot-origin skipped=%d | "
                            "chat_id=%s", bot_skipped, chat_id)
        # P0-HA RELEVANCE (§11): пометка поданных фактов — ЗДЕСЬ, пока
        # известен graph_facts.id: факты с tg_message_id возвращаются с
        # наружным item_id «tg:…», который id факта не несёт (учёт подач
        # должен покрывать и обычную память переписки). Только passive
        # direct-путь (include_self=True); явные запросы не помечаются.
        # Fail-open: пометка не может уронить выдачу. Пометка ПОСЛЕ
        # ранжирования: текущая подача сама себя не штрафует.
        if include_self and kept:
            self._mark_rag_usage(chat_id, [int(r["id"]) for r in kept], now)
        # Фаза 2 (T-759): рендер ts = COALESCE(message_timestamp, created_at);
        # F1/T-1418: + target_user (автор факта — 4-й элемент).
        # 10.20 (T-1924): + item_id (ID-политика `tg:`/`fact:`) и forward_from —
        # 6-кортеж (R16-аддитивно; 3/4-кортежи остаются валидными).
        # MCA-07 (T-3844): with_meta=True → + стабильный `id`/score.
        # B03.2 (v6.3): + `expired`/`expires_at` (with_meta) и 7-й элемент
        # 6-кортежа — as-of-пометка архивного top-up (аддитивно).
        if with_meta:
            return [
                {"id": int(row["id"]), "origin": row["origin"],
                 "fact": row["fact"], "rag_ts": row["rag_ts"],
                 # mca-06 T-4711: сырое проверяемое время сообщения отдельно
                 # от `rag_ts` (COALESCE) — возраст исторического порога
                 # считается ТОЛЬКО по `message_timestamp` (§4.3, D4).
                 "message_timestamp": row["message_timestamp"],
                 "created_at": row["created_at"],
                 # HC-TIME (B): машинное происхождение даты (source/recorded/
                 # unknown) — не меняет rag_ts/ранг, только честную метку.
                 "time_origin": _fact_time_origin(row),
                 "target_user": row["target_user"],
                 "tg_message_id": row["tg_message_id"],
                 "forward_from": row["forward_from"] or "",
                 "item_id": resolve_item_id(
                     tg_message_id=row["tg_message_id"], fact_id=row["id"]),
                 "score": float(len(kept) - i),
                 "expired": row["id"] in expired_row_ids,
                 "expires_at": row["expires_at"],
                 # SPEECH-P0-A2 (§provenance): v17-атрибуция — вход
                 # существующего `graphrag_provenance.read_policy_rank`
                 # (без второго retrieval/новых запросов: колонки уже в SELECT).
                 "chat_id": chat_id,
                 "status": row["status"],
                 "subject_ref_id": row["subject_ref_id"],
                 "speaker_author_id": row["speaker_author_id"],
                 "assertion_kind": row["assertion_kind"],
                 "attribution_method": row["attribution_method"],
                 "provenance_channel": row["provenance_channel"]}
                for i, row in enumerate(kept)]
        return [(row["origin"], row["fact"], row["rag_ts"], row["target_user"],
                 resolve_item_id(tg_message_id=row["tg_message_id"],
                                 fact_id=row["id"]),
                 row["forward_from"] or "",
                 row["id"] in expired_row_ids)
                for row in kept]

    async def _knn_graph_facts(self, chat_id, vector, limit,
                               include_direct_reply=False,
                               include_self=False,
                               with_meta: bool = False,
                               include_archived: bool = False,
                               policy: str = "operative",
                               stats: dict | None = None) -> list:
        """KNN-путь GraphRAG (55.6) + Epic 60:
        - 66.6 (T-484): int8-coarse (k = fetch_k×4) → реранк точной cosine по
          float-колонке → top-fetch_k; float-only — точный MATCH (как раньше);
        - 66.8 (T-486): greedy MMR (λ, fetch_k) — диверсификация по float;
        - 66.1/66.3 (T-479/T-481): rel = cosine × w_eff (вес + time-decay);
        - 66.5 (T-483): touch — RAG-hit продлевает expires_at (батчем);
        - 10.14 (F1, ADR-1014-2 D7): include_self=True пропускает self-факты.
        P0-квота: статус-фильтр выдачи — live-набор (`confirmed` +
        `archived_belief`); `include_archived=True` (историческое/архивное
        чтение) дополнительно допускает неразрушающе вытесненные квотой
        `archived_fact`. Default False — обычный RAG архивных фактов не видит.

        VMQ-MEM-TIME (§1/§3/§4): `policy` — закрытая политика охвата.
        `operative` — прежняя формула байт-в-байт (V=1 и полураспад 60 дн.).
        `historical|auto` — score = H × R (H = cosine × важность, R = вес ×
        provenance), пул `confirmed|archived_belief|archived_fact`, возраст не
        множитель, V — tie-window (0.05) и as-of пометка, подбор доказательств
        адаптивный (`_select_by_policy`). `stats` — приёмник счётчиков
        исключений (квота/статус/давность/бюджет), только числа.
        """
        now = int(time.time())
        policy = _memory_policy(policy)
        historical = policy in _HISTORICAL_POLICIES
        mmr_on = bool(hot.get("flags.graph_mmr_enabled",
                              settings.GRAPH_MMR_ENABLED))
        if historical:
            # §3: архивные факты участвуют наравне — пул шире, чтобы
            # исторические кандидаты вообще дошли до отбора (квота 50 не
            # растёт: это только размер просмотра, не набор памяти).
            hist_k = int(hot.get("limits.graph_mmr_fetch_k_historical",
                                 settings.GRAPH_MMR_FETCH_K_HISTORICAL) or 0)
            mr_k = int(hot.get("limits.graph_mmr_fetch_k",
                               settings.GRAPH_MMR_FETCH_K) or 0)
            fetch_k = max(int(limit), hist_k, int(limit) * 3)
            if mmr_on:
                fetch_k = max(fetch_k, mr_k)
        else:
            fetch_k = (max(limit, (hot.get("limits.graph_mmr_fetch_k", settings.GRAPH_MMR_FETCH_K) or 0))
                       if mmr_on else limit * 2)
        ranked = await self._vec_candidates(
            chat_id, vector, fetch_k, include_direct_reply, now,
            include_self=include_self)
        ranked = ranked[:fetch_k]
        # F2/T-1427 (spec §4.2): архив НЕ исключаем из векторного поиска —
        # берём confirmed + archived_belief (unconfirmed/legacy отбрасываем),
        # архивным даём пенальти к score и воскрешаем при пробитии порога.
        # P0-квота: 'archived_fact' в live-набор НЕ входит (обычная выдача его
        # не возвращает); только явный archival-режим (include_archived=True)
        # или историческая/автоматическая политика (VMQ-MEM-TIME §3).
        statuses = _fact_statuses(bool(include_archived or historical))
        records = await self.db.get_graph_fact_records(
            [fid for fid, _, _ in ranked]) if ranked else []
        # dict (не sqlite3.Row): ниже помечаем воскрешённые статусы локально.
        by_id = {r["id"]: dict(r) for r in records
                 if str(r["status"] or "") in statuses
                 and not _is_historical_search_row(r)}
        if stats is not None:
            # §10: причины исключения — по одному первому применимому коду
            # (policy → status), только числа, без текстов фактов.
            present = {int(r["id"]): str(r["status"] or "") for r in records}
            for fid, _cosine, _vec in ranked:
                status = present.get(int(fid))
                if status is None:
                    continue
                if int(fid) in by_id:
                    continue
                if status == "archived_fact" and not historical:
                    stats["policy_operative"] = (stats.get(
                        "policy_operative") or 0) + 1
                else:
                    stats["status"] = (stats.get("status") or 0) + 1
        # B03.2 (v6.3): fresh-first исчерпан → по необходимости дополняем
        # архивными (истёкшими) со снижением trust: отдельная expired-only
        # стадия KNN (chat-scope сохранён), пенальти к score, пометка
        # expired/as-of в выдаче. Silent-TTL-продления нет: expired не
        # участвуют в touch и в молчаливом воскрешении. Флаг
        # flags.memory_archive_retrieval (default ON) — общий выключатель
        # архивного top-up (vec- и FTS-путь). Второй KNN — только при
        # нехватке свежих (горячий путь не платит за архив).
        archive_flag_on = bool(hot.get("flags.memory_archive_retrieval", True))
        expired_by_id: dict = {}
        if len(by_id) < limit and archive_flag_on:
            try:
                exp_ranked = await self._vec_candidates(
                    chat_id, vector, max(limit * 2, 4), include_direct_reply,
                    now, include_self=include_self, expired_only=True)
            except Exception:
                logger.warning(
                    "graphrag RAG: expired top-up failed | chat_id=%s",
                    chat_id, exc_info=True)
                exp_ranked = []
            exp_ranked = exp_ranked[:limit * 2]
            if exp_ranked:
                exp_records = await self.db.get_graph_fact_records(
                    [fid for fid, _, _ in exp_ranked])
                # B03.2: истёканность верифицируется по graph_facts (истина),
                # не по aux-копии vec (её обновляет только invalidate) —
                # свежий belief случайно не попадает в архивную стадию.
                for r in exp_records:
                    if str(r["status"] or "") in statuses \
                            and r["expires_at"] is not None \
                            and r["expires_at"] <= now:
                        expired_by_id[r["id"]] = (dict(r), next(
                            c for f2, c, _ in exp_ranked if f2 == r["id"]))
        if not ranked and not expired_by_id:
            return []
        penalty = float(hot.get(
            "limits.belief_resonance_penalty",
            settings.BELIEF_RESONANCE_PENALTY) or 0.3)
        expired_penalty = float(hot.get(
            "limits.expired_retrieval_penalty", 0.25) or 0.25)
        threshold = float(hot.get(
            "limits.belief_resonance_threshold",
            settings.BELIEF_RESONANCE_THRESHOLD) or 0.78)
        cosine_by_id: dict = {}
        base_score_by_id: dict = {}
        policy_entry_by_id: dict = {}
        sims: list = []
        for fid, cosine, vec in ranked:
            row = by_id.get(fid)
            if row is None:
                continue
            if historical:
                # §3: score = H × R. Возраст не множитель, `archived_fact`
                # не понижает R; существующий belief-пенальти остаётся
                # ТОЛЬКО для `archived_belief` (убеждение — не факт).
                significance = _significance(cosine, row)
                score = _policy_score(significance, row, now, policy)
                if str(row["status"] or "") == "archived_belief":
                    score -= penalty
                policy_entry_by_id[fid] = {
                    "fid": fid, "score": float(score),
                    "valid": _fact_valid_now(row, now),
                    "significance": float(significance)}
            else:
                w_eff = _effective_weight(row["weight"], row["last_confirmed_at"], now)
                # B4-1 (F5, ADR-1018-5 D7): × ограниченный множитель importance
                # (meta imp=1 не доминирует в KNN-выборке при прочих равных).
                score = cosine * w_eff * _importance_factor(_row_importance(row))
                if str(row["status"] or "") in ("archived_belief",
                                                "archived_fact"):
                    # P0-квота: вытесненный квотой факт в archival-режиме —
                    # ниже живых (история, не текущее знание).
                    score -= penalty
            # P0-HA RELEVANCE (§11, правка ревью #2): bounded-штраф повторных
            # подач НЕ входит в selection-score — состав выдачи определяет
            # базовый penalty-free ранг (H24 при конкуренции); штраф
            # применяется после отбора, только к порядку.
            base_score_by_id[fid] = float(score)
            cosine_by_id[fid] = float(cosine)
            sims.append((fid, score, vec))
        # B03.2: архивная (expired) часть — ниже свежей: пенальти к score
        # (свежие подтверждённые данные всегда впереди архивных при прочих
        # равных; конфликт/неуверенность видны по пометке в выдаче).
        for fid, (row, cosine) in expired_by_id.items():
            if historical:
                # §1: истёкший TTL — это V=0 (as-of пометка), а не штраф
                # значимости: H×R не уменьшается за давность.
                significance = _significance(cosine, row)
                score = _policy_score(significance, row, now, policy)
                if str(row["status"] or "") == "archived_belief":
                    score -= penalty
                policy_entry_by_id[fid] = {
                    "fid": fid, "score": float(score),
                    "valid": _fact_valid_now(row, now),
                    "significance": float(significance)}
            else:
                w_eff = _effective_weight(row["weight"], row["last_confirmed_at"],
                                          now)
                score = (cosine * w_eff
                         * _importance_factor(_row_importance(row))
                         - expired_penalty)
                if str(row["status"] or "") in ("archived_belief",
                                                "archived_fact"):
                    score -= penalty
            # P0-HA RELEVANCE (§11, правка ревью #2): тот же перенос штрафа
            # подач из selection-score в пост-селекционный порядок (симметрично
            # свежей части), только passive direct-доставка (include_self=True).
            base_score_by_id[fid] = float(score)
            by_id[fid] = row
            cosine_by_id[fid] = float(cosine)
            sims.append((fid, score, None))
        if not sims:
            return []
        if historical:
            if stats is not None:
                chosen_ids = {fid for fid, _, _ in sims}
                for fid, (row, _cosine) in expired_by_id.items():
                    if fid not in chosen_ids:
                        stats["expired"] = (stats.get("expired") or 0) + 1
            # §4: адаптивный подбор — политический порядок (V как tie-window),
            # затем MMR диверсифицирует УЖЕ упорядоченную выборку (λ не
            # меняется), затем гарантии/страховки применяются к ИТОГОВОМУ
            # составу (иначе срез top-limit вытеснял бы историю целиком).
            ordered_entries = _policy_order(list(policy_entry_by_id.values()))
            shortlist_k = max(int(limit), min(int(fetch_k),
                                             len(ordered_entries)))
            shortlist = [entry["fid"] for entry in ordered_entries[:shortlist_k]]
            rank_by_fid = {fid: pos for pos, fid in enumerate(shortlist)}
            sims = [s for s in sims if s[0] in rank_by_fid]
            sims.sort(key=lambda s: rank_by_fid[s[0]])
            if len(sims) > int(limit) and mmr_on:
                if any(vec is None for _, _, vec in sims):
                    sims = await self._attach_vectors(sims)
                chosen = await _mmr_select_offloop(
                    sims, limit,
                    (hot.get("limits.graph_mmr_lambda",
                             settings.GRAPH_MMR_LAMBDA) or 0),
                    stats=stats)
            else:
                chosen = [s[0] for s in sims[:int(limit)]]
            chosen = _apply_policy_guarantees(chosen, ordered_entries,
                                              int(limit), policy)
        elif mmr_on:
            if any(vec is None for _, _, vec in sims):
                sims = await self._attach_vectors(sims)
            chosen = await _mmr_select_offloop(
                sims, limit,
                (hot.get("limits.graph_mmr_lambda",
                         settings.GRAPH_MMR_LAMBDA) or 0),
                stats=stats)
        else:
            sims.sort(key=lambda s: s[1], reverse=True)
            chosen = [s[0] for s in sims[:limit]]
        # P0-HA RELEVANCE (§11, правка ревью #2): штраф подач — только
        # порядок УЖЕ отобранной выдачи, состав определяет базовый
        # penalty-free ранг (H24). Пустой учёт → перестановка тождественна
        # (байт-паритет, включая MMR-порядок диверсификации).
        if include_self and len(chosen) > 1:
            if mmr_on:
                # MMR-порядок (жадная диверсификация) — базовый порядок
                # выбранного множества; штраф стабильной перестановкой
                # опускает затухнувшие факты, не меняя множество.
                chosen = sorted(
                    chosen,
                    key=lambda f: self._rag_usage_penalty(chat_id, f, now))
            else:
                chosen = sorted(
                    chosen,
                    key=lambda f: (base_score_by_id.get(f, 0.0)
                                   - self._rag_usage_penalty(chat_id, f,
                                                             now)),
                    reverse=True)
        # F2/T-1427 (§4.2): выбранный архивный belief с cosine ≥ порога —
        # «воскрешение»: status='confirmed', вес=base, last_confirmed_at=now
        # (+ событие телеметрии). Fail-open: ошибка БД не роняет RAG.
        # B03.2: expired-факты НЕ воскрешаются молча (переподтверждение —
        # только dedup-путём с новой версией/датой).
        fresh_chosen = [f for f in chosen if f not in expired_by_id]
        await self._resurrect_resonant(
            chat_id, fresh_chosen, by_id, cosine_by_id, threshold, now)
        if fresh_chosen and hot.get("flags.graph_fact_touch_enabled", settings.GRAPH_FACT_TOUCH_ENABLED):
            # P0-HA RELEVANCE (§10): provenance «порождены выходом бота» —
            # без продления TTL от RAG-хитов (см. FTS-путь).
            touch_ids = [f for f in fresh_chosen
                         if str((by_id.get(f) or {}).get("origin") or "")
                         not in _BOT_GENERATED_ORIGINS]
            bot_skipped = len(fresh_chosen) - len(touch_ids)
            if touch_ids:
                try:
                    await self.db.touch_graph_facts(
                        touch_ids, (hot.get("limits.graph_fact_touch_extend_days", settings.GRAPH_FACT_TOUCH_EXTEND_DAYS) or 0),
                        (hot.get("limits.chat_direct_reply_ttl_days", settings.CHAT_DIRECT_REPLY_TTL_DAYS) or 0), (hot.get("limits.graph_fact_ttl_days", settings.GRAPH_FACT_TTL_DAYS) or 0),
                        now)
                except Exception:
                    logger.warning("graphrag RAG: touch failed | chat_id=%s",
                                   chat_id, exc_info=True)
            if bot_skipped:
                # R17-safe: только счётчики, без содержимого фактов.
                logger.info("graphrag RAG: touch bot-origin skipped=%d | "
                            "chat_id=%s", bot_skipped, chat_id)
        # P0-HA RELEVANCE (§11): пометка поданных фактов — здесь известен
        # graph_facts.id (включая факты с tg_message_id); только passive
        # direct-путь (include_self=True), после выбора — текущая подача
        # себя не штрафует.
        if include_self and chosen:
            self._mark_rag_usage(chat_id, [int(f) for f in chosen], now)
        # Фаза 2 (T-759): KNN-путь — ts = message_timestamp or created_at
        # (импортированные факты: дата сообщения, не дата импорта).
        # F1/T-1418: + target_user (автор факта — 4-кортеж).
        # 10.20 (T-1924): + item_id (ID-политика `tg:`/`fact:`) и forward_from —
        # 6-кортеж (R16-аддитивно).
        # MCA-07 (T-3844): with_meta=True → те же поля + стабильный `id`
        # граф-факта и score (для единого retrieval-контракта). Default —
        # прежний 6-кортеж (обратная совместимость).
        # B03.2 (v6.3): + 7-й элемент 6-кортежа и ключи with_meta
        # `expired`/`expires_at` (as-of/trust-пометка архивного top-up;
        # аддитивно, существующие потребители читают по индексу/имени).
        if with_meta:
            return [
                {"id": int(by_id[f]["id"]),
                 "origin": by_id[f]["origin"],
                 "fact": by_id[f]["fact"],
                 "rag_ts": (by_id[f]["message_timestamp"]
                            or by_id[f]["created_at"]),
                 # mca-06 T-4711: сырое проверяемое время сообщения (не
                 # COALESCE-`rag_ts`) — основание возраста исторического
                 # профиля (§4.3, D4).
                 "message_timestamp": by_id[f]["message_timestamp"],
                 "created_at": by_id[f]["created_at"],
                 # HC-TIME (B): происхождение даты — source/recorded/unknown.
                 "time_origin": _fact_time_origin(by_id[f]),
                 "target_user": by_id[f]["target_user"],
                 "tg_message_id": by_id[f]["tg_message_id"],
                 "forward_from": by_id[f]["forward_from"] or "",
                 "item_id": resolve_item_id(
                     tg_message_id=by_id[f]["tg_message_id"],
                     fact_id=by_id[f]["id"]),
                 "score": float(len(chosen) - i),
                 # B03.2 (v6.3): as-of-пометка архивного top-up (additive).
                 "expired": f in expired_by_id,
                 "expires_at": by_id[f]["expires_at"],
                 # SPEECH-P0-A2 (§provenance): v17-атрибуция — вход
                 # существующего `graphrag_provenance.read_policy_rank`
                 # (REUSE `get_graph_fact_records`, второго retrieval нет).
                 "chat_id": chat_id,
                 "status": by_id[f]["status"],
                 "subject_ref_id": by_id[f]["subject_ref_id"],
                 "speaker_author_id": by_id[f]["speaker_author_id"],
                 "assertion_kind": by_id[f]["assertion_kind"],
                 "attribution_method": by_id[f]["attribution_method"],
                 "provenance_channel": by_id[f]["provenance_channel"]}
                for i, f in enumerate(chosen)]
        return [(by_id[f]["origin"], by_id[f]["fact"],
                 by_id[f]["message_timestamp"] or by_id[f]["created_at"],
                 by_id[f]["target_user"],
                 resolve_item_id(
                     tg_message_id=by_id[f]["tg_message_id"],
                     fact_id=by_id[f]["id"]),
                 by_id[f]["forward_from"] or "",
                 f in expired_by_id)
                for f in chosen]

    async def _resurrect_resonant(self, chat_id, chosen, by_id,
                                  cosine_by_id, threshold, now) -> int:
        """F2/T-1427 (spec §4.2): воскрешение выбранных архивных beliefs,
        чей cosine ≥ belief_resonance_threshold. Возвращает число
        воскрешений. Fail-open: любая ошибка → WARNING, RAG-выдача жива."""
        if not hot.get("flags.belief_decay_enabled",
                       settings.BELIEF_DECAY_ENABLED):
            return 0
        count = 0
        for fid in chosen:
            row = by_id.get(fid)
            if row is None or str(row["status"] or "") != "archived_belief":
                continue
            if cosine_by_id.get(fid, 0.0) < threshold:
                continue
            try:
                ok = await self.db.resurrect_belief(
                    int(fid), _belief_base_weight(row), now)
            except Exception:
                logger.warning(
                    "graphrag RAG: belief resurrection failed | belief_id=%s",
                    fid, exc_info=True)
                continue
            if not ok:
                continue
            row["status"] = "confirmed"      # локально — без архива в выдаче
            count += 1
            try:
                await self.db.log_dream_event(
                    int(chat_id), int(now), kind="resurrect",
                    belief_id=int(fid), tokens=0, status="resurrected")
            except Exception:
                logger.warning(
                    "graphrag RAG: resurrect log failed | belief_id=%s",
                    fid, exc_info=True)
            logger.info(
                "graphrag RAG: belief resurrected by resonance | "
                "belief_id=%s | chat=%s | cosine=%.3f",
                fid, chat_id, cosine_by_id.get(fid, 0.0))
        return count

    async def graph_activation_facts(self, chat_id: int, *,
                                     limit: int | None = None) -> list:
        """F2/T-1429 (spec §4.4, F2-Q4): активация по графу — если в окне L1
        (последние L1_GRAPH_WINDOW сообщений) часто (≥ GRAPH_ACTIVATION_MIN_HITS)
        встречается связка 2–3 узлов графа, связанные архивные beliefs чата
        поднимаются в горячий кэш БЕЗ вызова dig_into_lore (только показ —
        вес не восстанавливает).

        Возвращает список 4-кортежей (origin, fact, rag_ts, target_user) в
        формате RAG-рендера, до GRAPH_ACTIVATION_CAP. Никогда не бросает:
        флаг off/пусто/ошибка → [] (WARNING, fail-open NFR-4)."""
        if not hot.get("flags.belief_decay_enabled",
                       settings.BELIEF_DECAY_ENABLED):
            return []
        cap = int(limit or GRAPH_ACTIVATION_CAP)
        try:
            window = await self.db.get_smart_window(
                chat_id, 0, L1_GRAPH_WINDOW)
            texts = [str(r["text"] or "") for r in window
                     if str(r["text"] or "").strip()]
            if not texts:
                return []
            from services.dream_worker import significant_tokens
            tokens: set[str] = set()
            for text in texts:
                tokens.update(significant_tokens(text))
            if not tokens:
                return []
            nodes = await self.db.list_chat_nodes(
                chat_id, _GRAPH_ACTIVATION_NODE_CAP * 4)
            names: list[str] = []
            for node in nodes:
                name = str(node["entity_name"] or "").strip()
                if not name:
                    continue
                low = name.casefold()
                if low in tokens or any(t in low for t in tokens):
                    names.append(name)
                if len(names) >= _GRAPH_ACTIVATION_NODE_CAP:
                    break
            if len(names) < 2:
                return []
            l1_low = [t.casefold() for t in texts]

            def _hits(combo) -> int:
                return sum(1 for text in l1_low
                           if all(c.casefold() in text for c in combo))

            hot_names: set[str] = set()
            for size in (2, 3):
                for combo in itertools.combinations(names, size):
                    if _hits(combo) >= GRAPH_ACTIVATION_MIN_HITS:
                        hot_names.update(combo)
            if not hot_names:
                return []
            hot_low = {n.casefold() for n in hot_names}
            archived = await self.db.list_archived_beliefs(
                chat_id=chat_id, limit=200)
            matched: list[dict] = []
            for belief in archived:
                anchor = next(iter(significant_tokens(belief["fact"])), None)
                target = str(belief.get("target_user") or "").strip().casefold()
                if (anchor and anchor in hot_low) or \
                        (target and target in hot_low):
                    matched.append(belief)
            # P0-HA RELEVANCE (§11, правка ревью #2): состав выдачи
            # определяет базовый порядок (id DESC из list_archived_beliefs);
            # ограниченный штраф подач только стабильной перестановкой
            # опускает уже отобранные beliefs ниже и никогда не выталкивает
            # их за границу cap. Пустой учёт → прежний порядок id DESC
            # (байт-паритет). Не удаление: belief остаётся в выдаче.
            now_i = int(time.time())
            selected = matched[:cap]
            selected.sort(key=lambda b: self._rag_usage_penalty(
                chat_id, b.get("id"), now_i))
            out: list = []
            shown_ids: list[int] = []
            for belief in selected:
                out.append((
                    belief.get("origin"), belief["fact"],
                    belief.get("message_timestamp")
                    or belief.get("created_at"),
                    belief.get("target_user")))
                try:
                    shown_ids.append(int(belief.get("id")))
                except (TypeError, ValueError):
                    continue
            if shown_ids:
                # Пометка «показано в ответе» (§11) — тот же process-local
                # учёт, что у direct-RAG (повторная активация затухает).
                self._mark_rag_usage(chat_id, shown_ids, now_i)
            if out:
                logger.info(
                    "graphrag: graph-activation injected archived beliefs | "
                    "chat=%s | facts=%d", chat_id, len(out))
            return out
        except Exception:
            logger.warning(
                "graphrag: graph activation failed — no inject | chat_id=%s",
                chat_id, exc_info=True)
            return []

    async def _vec_candidates(self, chat_id, vector, fetch_k,
                              include_direct_reply, now,
                              include_self=False,
                              expired_only=False) -> list:
        """[(fact_id, cosine, float_vector|None), ...] по убыванию cosine.

        B03.4/D06-остаток (v6.3, §18F.4) + SXR-I6-01: chat-scope ДО effective
        top-K. Exact scope даёт rowid-подзапрос источника внутри KNN
        (`graph_facts`; rowid vec-строки == id факта) — чужие чаты физически
        не входят в top-K и не занимают k до cap. Staged добор остаётся
        только для chat/TTL/origin-фильтра своего чата. `expired_only=True` —
        вторая (архивная) стадия B03.2: кандидаты ТОЛЬКО истёкшие (TTL <= now)
        для top-up свежей выдачи/исторического поиска.

        int8-путь: грубый KNN → реранк по float (66.6); фейл int8 →
        float-MATCH (точная дистанция). include_self (default False) —
        self-факты исключаются."""
        keep = self._vec_row_keep(chat_id, include_direct_reply, now,
                                  include_self, expired_only)
        want = max(1, int(fetch_k))
        scope_sql = _chat_scope_rowid_clause("graph_facts")
        if self._vec_int8:
            async def _run_int8(k: int):
                cursor = await self.db.db.execute(
                    "SELECT fact_id, chat_id, origin, expires_at FROM "
                    "graph_facts_vec WHERE embedding_i8 MATCH "
                    "vec_quantize_int8(?, 'unit') AND k = ? " + scope_sql,
                    (json.dumps(vector), k, chat_id))
                return await cursor.fetchall()

            try:
                rows, tele = await self._staged_knn_scope(
                    _run_int8, want * _KNN_SCOPE_OVERFETCH_MULT,
                    _KNN_SCOPE_K_CAP, want, keep, scope="rowid")
            except Exception:
                logger.warning(
                    "graphrag RAG: int8 KNN failed — float path | chat_id=%s",
                    chat_id, exc_info=True)
            else:
                self._log_knn_scope(tele, "graphrag RAG int8", chat_id)
                return await self._rerank_by_float(vector, rows)

        async def _run_float(k: int):
            cursor = await self.db.db.execute(
                "SELECT fact_id, chat_id, origin, expires_at, distance "
                "FROM graph_facts_vec WHERE embedding MATCH ? AND k = ? "
                + scope_sql,
                (json.dumps(vector), k, chat_id))
            return await cursor.fetchall()

        rows, tele = await self._staged_knn_scope(
            _run_float, want * _KNN_SCOPE_OVERFETCH_MULT, _KNN_SCOPE_K_CAP,
            want, keep, scope="rowid")
        self._log_knn_scope(tele, "graphrag RAG", chat_id)
        return [(row["fact_id"], 1.0 - row["distance"], None) for row in rows]

    async def period_fill_candidates(self, chat_id, query, *,
                                     k: int = _PERIOD_FILL_KNN_K,
                                     exclude_years=(),
                                     include_direct_reply=False,
                                     include_self=False,
                                     include_archived=False,
                                     now: int | None = None,
                                     stats: dict | None = None) -> list:
        """VMQ-MEM next stage (§1): периодная векторная нога добора.

        Ровно один float-`MATCH` с ФИКСИРОВАННЫМ `k` (32) и JOIN по `rowid`
        (= `fact_id` в проде) к `graph_facts`, где применяются chat/TTL/origin
        и окно по годам. Срез НЕ проходит через `_search_graph_facts` / MMR /
        staged `k×4`: там 2026-доминирование возвращается до фильтра, и старое
        физически не достаётся. Фильтр по годам стоит ПОСЛЕ `k` — старый факт
        вне 32 ближайших честно не находится (`vector_pool_miss`), и это
        записывается, а не выдаётся за успех. `k` не поднимать (128/512 —
        отдельная цена ~5 c / ~6 МБ, к этому пулу не относится).

        Это БЛИЖАЙШИЙ СОСЕД в окне, а не доказанный ответ: под
        `chat_rag_rerank_enabled=False` строка входит в слот с
        `subject_proxy=knn` (потребитель помечает её как соседа), под
        `True` — уходит в существующий `rerank_rag_facts` вместе с
        непериодным срезом и живёт только если модель её выбрала.

        Поколение индекса не `compatible` (в частности `compat_not_proven`)
        → нога НЕ принимается: `stats['vector_leg']` получает причину,
        возвращается `[]`, вызывающий обязан остаться на лексическом пути
        (деградация, не исключение и не молчаливая пустота). Никогда не
        бросает."""
        if stats is None:
            stats = {}
        stats.setdefault("vector_rows", 0)
        try:
            guard = await self._period_vector_guard()
            if guard:
                stats["vector_leg"] = guard
                logger.info(
                    "graphrag RAG: period vector leg not accepted (%s) — "
                    "lexical only | chat_id=%s", guard, chat_id)
                return []
            k = max(1, int(k or _PERIOD_FILL_KNN_K))
            # P0-EMBED-EMPTY (R247-DEP-N1): пустой запрос — не embed-запрос.
            # Нога не принимается, вызывающий остаётся на лексическом пути
            # (та же честная деградация, что при недоступном embed).
            if not str(query or "").strip():
                stats["vector_leg"] = "empty_query"
                return []
            vectors = await self._embed([str(query or "")],
                                        priority=_PRIO_QUERY)
            if not vectors or not vectors[0]:
                stats["vector_leg"] = "embed_unavailable"
                return []
            vector = vectors[0]
            now = int(time.time() if now is None else now)
            sql = (
                "SELECT f.id, f.fact, f.origin, f.created_at, f.target_user, "
                "f.weight, f.last_confirmed_at, f.message_timestamp, "
                "f.status, f.importance, f.tg_message_id, f.forward_from, "
                "f.expires_at, f.chat_id, f.subject_ref_id, "
                "f.speaker_author_id, f.assertion_kind, "
                "f.attribution_method, f.provenance_channel, "
                "COALESCE(f.message_timestamp, f.created_at) AS rag_ts, "
                "v.distance AS distance "
                "FROM (SELECT rowid, distance FROM graph_facts_vec "
                "      WHERE embedding MATCH ? AND k = ?) v "
                "JOIN graph_facts f ON f.id = v.rowid "
                "WHERE f.chat_id = ? ")
            params: list = [json.dumps(vector), k, int(chat_id)]
            if not include_archived:
                sql += ("AND (f.expires_at IS NULL OR f.expires_at > ?) ")
                params.append(now)
            statuses = ("('confirmed', 'archived_belief', 'archived_fact')"
                        if include_archived else "('confirmed')")
            sql += f"AND f.status IN {statuses} "
            if not include_direct_reply:
                sql += "AND f.origin != 'bot_direct_reply' "
            if not include_self:
                sql += "AND f.origin != 'bot_self_reply' "
            sql += "AND f.origin != 'search_fact' "
            years: list = []
            for year in (exclude_years or ()):
                try:
                    years.append(int(year))
                except (TypeError, ValueError):
                    continue
            years = sorted(set(years))
            if years:
                # Годы — целые из базового среза, не текст вопроса. Пустой
                # набор предикат не добавляет (`NOT IN ()` запрещён).
                sql += (
                    "AND CAST(strftime('%Y', COALESCE(f.message_timestamp, "
                    "f.created_at), 'unixepoch') AS INTEGER) NOT IN ("
                    + ",".join("?" for _ in years) + ") ")
                params.extend(years)
            sql += "ORDER BY v.distance"
            cursor = await self.db.db.execute(sql, params)
            rows = [dict(row) for row in await cursor.fetchall()]
            stats["vector_leg"] = "ok"
            stats["vector_rows"] = len(rows)
            stats["vector_pool"] = k
            stats["exclude_years"] = len(years)
            stats["vector_pool_miss"] = 1 if not rows else 0
            return rows
        except Exception:
            logger.warning(
                "graphrag RAG: period vector leg failed — lexical only | "
                "chat_id=%s", chat_id, exc_info=True)
            stats["vector_leg"] = "error"
            return []

    async def _period_vector_guard(self) -> str:
        """Причина, по которой периодная векторная нога НЕ принимается.

        Пустая строка — нога допустима. `compat_not_proven` — прямое
        требование ступени: пока совместимость старого индекса не доказана
        (ни MSI-доказательства, ни durable-допуска), результат KNN не
        принимается как ответ, и вызывающий остаётся на лексическом пути.
        Прочие несовместимые состояния дают свой `reason_code` — эффект тот
        же. `no_generation`/`source_empty`/`config_unavailable` — это НЕ
        доказательство расхождения: там работает прежний гейт A06
        (`_index_generation_ok`), чтобы периодная нога не была строже
        основного KNN. Никогда не бросает."""
        try:
            if not await self._ensure_vec_retry():
                return "embed_unavailable"
        except Exception:
            return "embed_unavailable"
        reason = ""
        try:
            from services import embedding_control_plane as _ecp
            compat = await _ecp.resolve_index_compat(
                self.db, "graph_facts_vec",
                current_fp=self._identity_fingerprint(),
                current_dims=self._vec_dim)
            state = str(compat.get("state") or "")
            if state == _ecp.STATE_COMPATIBLE:
                return ""
            reason = str(compat.get("reason_code") or "") or state or "unknown"
            if reason not in _PERIOD_GUARD_SOFT_REASONS:
                return reason
        except Exception:
            reason = ""
        try:
            if await self._index_generation_ok("graph_facts_vec"):
                return ""
        except Exception:
            return ""
        return "index_generation_not_serviceable"

    @staticmethod
    def _vec_row_keep(chat_id, include_direct_reply, now,
                      include_self=False, expired_only=False):
        """Предикат «строка vec-таблицы — кандидат» для staged scope:
        свой чат + origin-фильтры + (expired_only ? TTL истёк : TTL жив)."""
        def _keep(row) -> bool:
            if row["chat_id"] != chat_id:
                return False
            if _is_historical_search_row(row):
                return False
            if not include_direct_reply and row["origin"] == "bot_direct_reply":
                return False
            if not include_self and row["origin"] == "bot_self_reply":
                return False
            expired = (row["expires_at"] is not None
                       and row["expires_at"] <= now)
            return expired if expired_only else not expired
        return _keep

    @staticmethod
    def _filter_vec_rows(rows, chat_id, include_direct_reply, now,
                         include_self=False) -> list:
        return [
            row for row in rows
            if row["chat_id"] == chat_id
            and not _is_historical_search_row(row)
            and (include_direct_reply or row["origin"] != "bot_direct_reply")
            and (include_self or row["origin"] != "bot_self_reply")
            and (row["expires_at"] is None or row["expires_at"] > now)
        ]

    async def _rerank_by_float(self, query: list[float], candidates: list) -> list:
        """66.6: реранк кандидатов точной cosine по float-канону (векторы
        читаются из vec-таблицы как float32-BLOB; фейл чтения → кандидат
        пропускается)."""
        ids = [row["fact_id"] for row in candidates]
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        cursor = await self.db.db.execute(
            f"SELECT rowid AS fact_id, embedding FROM graph_facts_vec "
            f"WHERE rowid IN ({placeholders})", ids)
        vecs: dict[int, list[float]] = {}
        for row in await cursor.fetchall():
            blob = row["embedding"]
            try:
                if isinstance(blob, str):
                    vec = json.loads(blob)
                else:
                    vec = list(struct.unpack(
                        f"<{len(bytes(blob)) // 4}f", bytes(blob)))
            except Exception:
                continue
            vecs[row["fact_id"]] = vec
        ranked = []
        for row in candidates:
            vec = vecs.get(row["fact_id"])
            if vec is None:
                continue
            ranked.append((row["fact_id"], _cosine(query, vec), vec))
        ranked.sort(key=lambda item: item[1], reverse=True)
        return ranked

    async def _attach_vectors(self, sims: list) -> list:
        """66.8: float-векторы кандидатов для pairwise-MMR (float-путь отдаёт
        их лениво — один батч-SELECT)."""
        ids = [fid for fid, _, vec in sims if vec is None]
        if not ids:
            return sims
        placeholders = ",".join("?" for _ in ids)
        cursor = await self.db.db.execute(
            f"SELECT rowid AS fact_id, embedding FROM graph_facts_vec "
            f"WHERE rowid IN ({placeholders})", ids)
        vecs: dict[int, list[float]] = {}
        for row in await cursor.fetchall():
            blob = row["embedding"]
            try:
                if isinstance(blob, str):
                    vec = json.loads(blob)
                else:
                    vec = list(struct.unpack(
                        f"<{len(bytes(blob)) // 4}f", bytes(blob)))
                vecs[row["fact_id"]] = vec
            except Exception:
                continue
        return [
            (fid, rel, vecs.get(fid) if vec is None else vec)
            for fid, rel, vec in sims
        ]

    # ── GraphRAG lookup for /summary (R26-3, D71) ───────────────

    async def backfill_direct_reply_ttl(self) -> int:
        """FR-C2 (T-697): идемпотентный backfill существующих NULL-фактов:
        origin='bot_direct_reply' AND expires_at IS NULL →
        expires_at = min(created_at + ttl*86400, now) при ttl>0 (0/None →
        no-op — вечные по явному выбору). Повторный старт безвреден (NULL-строк
        больше нет). Лог '[graphrag] bot_direct_reply backfill | rows=%d'."""
        ttl_days = (hot.get("limits.chat_direct_reply_ttl_days",
                            settings.CHAT_DIRECT_REPLY_TTL_DAYS) or 0)
        if not ttl_days or ttl_days <= 0:
            return 0
        try:
            now = int(time.time())
            async with self.db.serialized():
                cursor = await self.db.db.execute(
                    "UPDATE graph_facts SET expires_at = "
                    "MIN(created_at + ?, ?) "
                    "WHERE origin = 'bot_direct_reply' AND expires_at IS NULL",
                    (int(ttl_days) * 86400, now))
                rows = cursor.rowcount
                if rows:
                    await self.db.db.commit()
            if rows:
                logger.info("[graphrag] bot_direct_reply backfill | rows=%d",
                            rows)
            return rows
        except Exception:
            logger.warning(
                "[graphrag] bot_direct_reply backfill failed", exc_info=True)
            return 0

    async def get_graph_facts(
        self, chat_id: int, rows: list, keywords: list[str]
    ) -> list[str]:
        """R26-3: детерминированный graph-поиск по сущностям окна L1 → строки справок.
        Epic 60 (66.3, T-481): time-decay рёбер — w_eff = weight ×
        0.5^(Δдней/half_life) от last_updated (пересчёт в Python после выборки
        top-2×limit, пересортировка по w_eff DESC; SQL не меняем)."""
        if not hot.get("flags.graph_rag_enabled", settings.GRAPH_RAG_ENABLED):
            return []
        try:
            user_names = [
                _normalize_name(r["author_name"])
                for r in rows
                if (r["author_name"] or "").strip()
            ]
            topic_kws = [kw.lower() for kw in keywords[:2]]
            entity_ids = await self.db.match_nodes(chat_id, user_names, topic_kws)
            limit = (hot.get("limits.graph_top_edges_limit", settings.GRAPH_TOP_EDGES_LIMIT) or 0)
            if entity_ids:
                edges = await self.db.get_top_edges(
                    chat_id, entity_ids, limit * 2
                )
                if not edges:                       # сущности есть, но рёбер у них нет
                    edges = await self.db.get_top_edges_all(
                        chat_id, limit * 2
                    )
            else:                                   # окно не сматчилось ни с одним узлом (холодный граф)
                edges = await self.db.get_top_edges_all(
                    chat_id, limit * 2
                )
            now = int(time.time())
            edges = sorted(
                edges,
                key=lambda e: self._edge_effective_weight(e, now),
                reverse=True)[:limit]
            facts = [self._format_graph_fact(e) for e in edges]
            logger.info("SmartModule graph: facts=%d | chat_id=%s", len(facts), chat_id)
            return facts
        except Exception:
            logger.warning(
                "SmartModule graph: lookup failed — summary without graph section | chat_id=%s",
                chat_id,
                exc_info=True,
            )
            return []

    @staticmethod
    def _edge_effective_weight(row, now: int) -> float:
        """66.3: эффективный вес ребра — weight × decay от last_updated
        ('YYYY-MM-DD HH:MM:SS' UTC); кривой формат → без затухания."""
        if not hot.get("flags.graph_time_decay_enabled", settings.GRAPH_TIME_DECAY_ENABLED):
            return float(row["weight"] or 1)
        try:
            ts = calendar.timegm(time.strptime(
                str(row["last_updated"]), "%Y-%m-%d %H:%M:%S"))
        except (ValueError, TypeError, KeyError):
            ts = now
        days = max(0.0, (now - ts) / 86400.0)
        # N2/N4: half_life в знаменателе — 0/NULL → max(1) (без ZeroDivision);
        # floor — or 0 по смыслу.
        half_life = max(1.0, hot.get(
            "limits.graph_time_decay_half_life_days",
            settings.GRAPH_TIME_DECAY_HALF_LIFE_DAYS) or 1.0)
        w_eff = float(row["weight"] or 1) * (0.5 ** (days / half_life))
        return max(hot.get("limits.graph_time_decay_floor",
                           settings.GRAPH_TIME_DECAY_FLOOR) or 0.0, w_eff)

    @staticmethod
    def _format_graph_fact(row) -> str:
        """One line per edge: [Историческая справка: A (relation) B] (35.5)."""
        return (
            f"[Историческая справка: {row['source_name']} "
            f"({row['relation_type']}) {row['target_name']}]"
        )

    # ── L3 compression + retention (A5: called only under generator lock) ──

    async def compress_and_purge(self, chat_id: int) -> None:
        """L3-компрессия + retention (крон 4×/день + ручной /summary).
        Фаза 2 (T-756, G1): memory.infinite_retention ON → extract-only ветка
        (_compress_purge_extract_only): граф пополняется nodes/edges по
        пачкам старых сообщений БЕЗ сжатия, БЕЗ удаления сырья и БЕЗ записи
        smart_archive; импортированные строки (import_key IS NOT NULL) из
        extract исключаются (их графом пополняет Graph-воркер). OFF — ровно
        текущий код (сжатие → smart_archive+extract → DELETE сырья)."""
        # F7 (ADR-1019-6 D1/D2): шаг retention импортированной истории
        # (per-chat срок, guard «0=вечно», архив перед purge). Идёт ВСЕГДА
        # (независимо от infinite_retention, который касается live-сырья).
        # Общий для всех чатов — throttle, чтобы не повторять на каждый
        # чат-вызов крона. ЕДИНСТВЕННЫЙ call-site purge импорта (F7).
        #
        # D-2 (High, ревью Батча E): деструктивный purge гейтится env-флагом
        # `IMPORT_RETENTION_ENABLED` (default OFF) + `IMPORT_RETENTION_DRY_RUN`
        # (default ON). Авто-крон НЕ удаляет данные, пока оператор явно не
        # включит apply (spec F7 §7/ADR-1019-6 D2: dry-run → бэкап → DDL →
        # батчевый purge). Ручной путь — `manage.py retention --apply`.
        global _import_retention_last_ts
        _now_ts = int(time.time())
        if (_now_ts - _import_retention_last_ts >= _IMPORT_RETENTION_INTERVAL
                and settings.IMPORT_RETENTION_ENABLED):
            _import_retention_last_ts = _now_ts
            # UPD4 п.3 / D-2: DELETE авто-крона — только при ЯВНОМ apply и
            # подтверждённом бэкапе БД; иначе dry-run + WARNING.
            from services.memory_maintenance import (
                auto_purge_dry_run, run_import_retention)
            eff_dry = auto_purge_dry_run(
                dry_run=settings.IMPORT_RETENTION_DRY_RUN,
                backup_confirmed=settings.IMPORT_RETENTION_BACKUP_CONFIRMED)
            if eff_dry and not settings.IMPORT_RETENTION_DRY_RUN:
                logger.warning(
                    "[retention] auto-purge: DB backup not confirmed — "
                    "dry-run only | set IMPORT_RETENTION_BACKUP_CONFIRMED=true "
                    "after a verified backup | chat_id=%s", chat_id)
            try:
                await run_import_retention(self.db, dry_run=eff_dry)
            except Exception:
                logger.warning(
                    "import retention step failed — continue | chat_id=%s",
                    chat_id, exc_info=True)
        if hot.get("memory.infinite_retention", settings.INFINITE_RETENTION):
            await self._compress_purge_extract_only(chat_id)
            return
        _retention_days = await _chat_limit(
            chat_id, "limits.full_memory_retention_days",
            hot.get("limits.full_memory_retention_days",
                    settings.FULL_MEMORY_RETENTION_DAYS))
        cutoff = int(time.time()) - (_retention_days or 0) * 86400
        batch_size = (await _chat_limit(
            chat_id, "limits.summary_compress_batch",
            hot.get("limits.summary_compress_batch",
                    settings.SUMMARY_COMPRESS_BATCH)) or 0)
        processed = 0
        while True:
            batch = await self.db.get_smart_raw(chat_id, cutoff, batch_size)
            if not batch:
                break
            ids = [row["id"] for row in batch]
            try:
                facts = await self._compress_batch(batch)
                if not facts:
                    logger.warning(
                        "SmartModule L3: compress returned no facts — batch kept | chat_id=%s",
                        chat_id,
                    )
                    break
                if hot.get("flags.graph_rag_enabled", settings.GRAPH_RAG_ENABLED):                       # D69: False → ровно старое поведение
                    try:
                        await self._extract_and_save_graph(chat_id, batch)  # LLM-вызов №2 + nodes/edges (D68)
                    except GraphExtractDropped:
                        # F1 (ADR-1024-6 D3): граф батча явно отброшен
                        # (dropped_metric залогирован) — компрессия/очистка
                        # батча штатно продолжаются.
                        pass
                now = int(time.time())
                for fact in facts:
                    fact_id = await self.db.save_archive_fact(chat_id, fact, now)
                    if self._vec_available:
                        await self._save_archive_embedding(chat_id, fact_id, fact)
            except Exception:
                logger.exception(
                    "SmartModule L3: compress batch failed — raw kept, pipeline continues | chat_id=%s",
                    chat_id,
                )
                break
            # успешная пачка удаляется ПОСЛЕ сохранения фактов (33.5 step 4)
            await self.db.delete_smart_messages_by_ids(chat_id, ids)
            processed += len(ids)
            if len(ids) < batch_size:
                break
        if processed:
            logger.info(
                "SmartModule L3: compressed %d messages | chat_id=%s", processed, chat_id
            )
        await self._purge_archive(chat_id)
        # Epic 46 (55.1 #5, D175): piggyback-очистка истёкших GraphRAG v2-фактов
        # (крон 4×/день + ручной /summary; отдельный APScheduler-джоб не вводим).
        try:
            await self.db.purge_expired_graph_facts(chat_id)
        except Exception:
            logger.warning(
                "graphrag purge: expired-facts purge failed | chat_id=%s",
                chat_id, exc_info=True,
            )


    async def _compress_purge_extract_only(self, chat_id: int) -> None:
        """G1 (T-756): extract-only ветка при memory.infinite_retention ON —
        сырьё живёт вечно (L1/FTS по всей истории), граф пополняется
        nodes/edges из пачек старых сообщений. smart_archive НЕ пишется,
        пачки НЕ удаляются, _purge_archive НЕ вызывается (гейт G2),
        purge-гейты G3-G5 живут в db-слое. Импортированные строки
        (import_key IS NOT NULL) в выборку не попадают — их графом пополняет
        только Graph-воркер истории (history_processed), параллельная
        крон-LLM-экстракция по ним исключена (дубли/двойные деньги).

        Маркер обработанности (fix B-раунда): выборка берёт только
        history_processed = 0 (exclude_processed), после успешной экстракции
        окна строки помечаются history_processed=1
        (db.mark_smart_messages_processed — только live, import_key IS NULL)
        — иначе live-строки старше cutoff пере-экстрактились бы каждым
        кроном 4×/день вечно (инфляция весов рёбер). С Graph-воркером
        колонка общая, НО наборы строк дизъюнктны: воркер берёт/помечает
        import_key IS NOT NULL, extract-only — import_key IS NULL.

        No-op при flags.graph_rag_enabled OFF (fix B-раунда): extract_enabled
        вычислен ниже → ранний выход БЕЗ маркировки history_processed — иначе
        при ≥batch_size необработанных live-строк старше cutoff был бы
        бесконечный busy-loop (строки не помечаются/не удаляются, выход
        только по len(ids) < batch_size). Строки остаются непомеченными —
        при включении graph-флага экстракция возобновится с той же выборки
        (exclude_processed=True отдаст их снова). Без экстракции маркер НЕ
        ставится."""
        _retention_days = await _chat_limit(
            chat_id, "limits.full_memory_retention_days",
            hot.get("limits.full_memory_retention_days",
                    settings.FULL_MEMORY_RETENTION_DAYS))
        cutoff = int(time.time()) - (_retention_days or 0) * 86400
        batch_size = (await _chat_limit(
            chat_id, "limits.summary_compress_batch",
            hot.get("limits.summary_compress_batch",
                    settings.SUMMARY_COMPRESS_BATCH)) or 0)
        extract_enabled = hot.get("flags.graph_rag_enabled", settings.GRAPH_RAG_ENABLED)
        if not extract_enabled:
            logger.debug(
                "SmartModule L3 (retention ON): extract-only no-op — "
                "flags.graph_rag_enabled OFF, строки не помечаются (экстракция "
                "возобновится при включении флага) | chat_id=%s",
                chat_id,
            )
            return
        processed = 0
        # ── INC-SUMMARY-01 (17.10.2026): границы обслуживания памяти ────────
        # Инцидент: `while True` без общего дедлайна и без капа числа батчей —
        # при большой очереди live-строк старше cutoff цикл шёл десятки минут,
        # держа пермит чата и БЛОКИРУЯ публикацию сводки (48+ мин, stages 0/0,
        # тик крона занят). Границы КООПЕРАТИВНЫЕ: батч в полёте всегда
        # доигрывается (маркеры/данные не меняются), проверка — перед выборкой
        # следующего. Kill-switch OFF → прежний контур байт-в-бит. Остаток
        # очереди честно логируется и докатывается следующим прогоном
        # (семантика `history_processed` и TTL/cutoff не меняются).
        from services import mca_gates
        bounds = mca_gates.summary_pregen_bounds_enabled()
        deadline: float | None = None
        max_batches = 0
        budget_s = 0.0
        if bounds:
            budget_s = mca_gates.summary_memory_maint_deadline_seconds()
            deadline = time.monotonic() + budget_s
            max_batches = mca_gates.summary_memory_maint_max_batches()
        batches = 0
        bounded_reason: str | None = None
        prev_ids: tuple | None = None
        while True:
            if deadline is not None and time.monotonic() >= deadline:
                bounded_reason = "deadline_exceeded"
                break
            if max_batches > 0 and batches >= max_batches:
                bounded_reason = "batch_cap_reached"
                break
            batch = await self.db.get_smart_raw(
                chat_id, cutoff, batch_size, exclude_imported=True,
                exclude_processed=True)
            if not batch:
                break
            ids = [row["id"] for row in batch]
            if bounds and prev_ids is not None and tuple(ids) == prev_ids:
                # no-progress guard (INC-SUMMARY-01): маркер — no-op, та же
                # пачка пришла второй раз → выход БЕЗ повторной экстракции
                # (иначе спин и инфляция весов рёбер), с честной причиной.
                bounded_reason = "no_progress_same_batch"
                break
            prev_ids = tuple(ids)
            batches += 1
            try:
                await self._extract_and_save_graph(chat_id, batch)
            except GraphExtractDropped:
                # F1 (ADR-1024-6 D3): «отравленный» батч явно отброшен
                # (dropped_metric + счётчик уже залогированы) — ставим маркер,
                # чтобы очередь графа не стояла; следующие батчи берутся дальше.
                await self.db.mark_smart_messages_processed(chat_id, ids)
                processed += len(ids)
                if len(ids) < batch_size:
                    break
                continue
            except Exception:
                logger.exception(
                    "SmartModule L3 (retention ON): extract failed — batch kept, "
                    "pipeline continues | chat_id=%s",
                    chat_id,
                )
                # F2/ADR-1024-1: сбой виден в логе (батч сохранён, не отброшен).
                trace_step(
                    logger, component="graph", step="extract", status="error",
                    reason="extract_failed", chat_id=chat_id,
                    extra={"batch": len(ids)}, level=logging.ERROR)
                break
            # успешная экстракция окна → маркер (повторный крон не
            # пере-экстрактит; новые строки после маркера — экстрактятся)
            await self.db.mark_smart_messages_processed(chat_id, ids)
            processed += len(ids)
            if len(ids) < batch_size:
                break
        if processed:
            logger.info(
                "SmartModule L3 (retention ON): extract-only %d messages kept "
                "(no compression) | chat_id=%s", processed, chat_id
            )
        if bounded_reason is not None:
            # Наблюдаемость инцидента: причина остановки + объём сделанного.
            # R17-safe (только числа/коды); уровень WARNING для no-progress
            # (это аномалия маркера, а не штатный бюджет).
            _log = (logger.warning
                    if bounded_reason == "no_progress_same_batch"
                    else logger.info)
            _log(
                "SmartModule L3 (retention ON): extract-only bounded | "
                "chat_id=%s | reason=%s | processed=%d | batches=%d | "
                "budget_s=%.0f — остаток очереди докатит следующий прогон",
                chat_id, bounded_reason, processed, batches, budget_s)


    async def _compress_batch(self, batch: list) -> list[str]:
        user_content = _build_batch_text(batch, skip_empty=False)
        raw = await self.llm.generate(
            [
                {"role": "system", "content": COMPRESS_PROMPT},
                {"role": "user", "content": user_content},
            ], **task_call_kwargs("memory.compress")
        )
        facts = [line.strip() for line in raw.splitlines() if line.strip()]
        return facts[:10]

    def _log_graph_empty_result(self, chat_id: int, *, empty_valid: bool,
                                raw_len: int = 0) -> None:
        """F8 (ADR-1019-7 D5): «валидный []» vs «невалидный ответ» — в лог.

        R17-safe: значения/сырой ответ не логируются, только длина.
        R1024F1-05: в чанковом канале агрегируется признак: ``empty_valid``
        True только если ВСЕ успешные чанки вернули ровно ``[]``."""
        if empty_valid:
            # S10.19-1: rate-limited INFO вместо невидимого DEBUG.
            _log_empty_valid(chat_id, "triplets", label="graph extract")
            trace_step(logger, component="graph", step="parse",
                       status="empty", reason="empty_list", chat_id=chat_id)
        else:
            logger.info(
                "graph extract: no triplets parsed | chat_id=%s", chat_id)
            trace_step(logger, component="graph", step="parse",
                       status="error", reason="no_triplets", chat_id=chat_id,
                       extra={"raw_len": raw_len})

    def _log_graph_no_triplets(self, chat_id: int, raw: str) -> None:
        """F8 (legacy/одиночный путь): разбор одного raw-ответа."""
        self._log_graph_empty_result(
            chat_id, empty_valid=(str(raw).strip() == "[]"),
            raw_len=len(str(raw or "")))

    async def _write_graph_triplets(self, chat_id: int, triplets: list) -> None:
        """Фаза B (ADR-1024-6 D3, extract-then-write): upsert узлов/связей.

        Вызывается РОВНО один раз на батч (после успешного извлечения) —
        исключает инфляцию весов при повторном прогоне.         R1024F1-06: весь
        цикл — в ОДНОЙ транзакции (mid-write сбой → rollback, нет частичной
        записи и повторного наращивания веса).

        B-MCA01-1 (D3): вся транзакция — под общим single-writer
        (`self.db.serialized()`), т.к. `upsert_node`/`upsert_edge(commit=False)`
        оставляют запись в транзакции вызывающего.

        MEMORY-07 §14.1(A) (quality contract, 09.11.2026): крон-путь больше
        НЕ пишет `fact_id=NULL`. Каждый триплет получает факт-строку ТЕМ ЖЕ
        контрактом, что живой путь (`insert_graph_fact` → `upsert_edge(
        fact_id=…)`): факт создаётся ПЕРВЫМ в этой же транзакции, а ребро
        ссылается на него. Дедуп не изобретается: существующий
        `find_graph_fact_exact` (64.1) переиспользует строку того же
        утверждения, поэтому повторные прогоны не инфлируют факты.
        Субъект-атрибуция — тот же `_attach_fact_provenance`, но ПОСЛЕ
        коммита пары (его внутренние `write_transaction` коммитят сами).
        """
        async with self.db.serialized():
            await self.db.db.execute("BEGIN")
            created_facts: list[tuple[int, str, str]] = []
            try:
                for triplet in triplets:
                    # Epic 60 (66.9, T-487): user-сущности — канон-имена по алиасам
                    # (карточки /persona и связи графа агрегируются по одному имени).
                    subject = _normalize_name(triplet["subject"])
                    obj = _normalize_name(triplet["object"])
                    if triplet["subject_type"] == "user":
                        subject = self._canon_fact_name(subject)
                    if triplet["object_type"] == "user":
                        obj = self._canon_fact_name(obj)
                    # MEMORY-02B (§1.4.1 W2): узлы — через единственную точку
                    # создания, в ТОЙ ЖЕ транзакции (`commit=False`). OFF-гейт →
                    # байт-в-байт прежний `upsert_node`; ON → канонический id.
                    subject_node = await node_resolver.resolve_or_create_node(
                        self.db, chat_id, subject, triplet["subject_type"],
                        commit=False)
                    object_node = await node_resolver.resolve_or_create_node(
                        self.db, chat_id, obj, triplet["object_type"],
                        commit=False)
                    if subject_node.node_id is None \
                            or object_node.node_id is None:
                        # §1.2.3: конфликт типа (один слот имени) — ребро не
                        # пишется вовсе, а не в чужой тип.
                        continue
                    sid = subject_node.node_id
                    oid = object_node.node_id
                    predicate = _normalize_name(triplet["predicate"])
                    # §14.1(A): факт ПЕРВЫМ, затем ребро с fact_id — тот же
                    # порядок, что в живом пути (`_write_fact_pair`).
                    sentence = f"{subject} {predicate} {obj}"
                    existing = await self.db.find_graph_fact_exact(
                        chat_id, sentence, int(time.time()))
                    if existing is not None:
                        fact_id = int(existing["id"])
                    else:
                        fact_id = await self.db.insert_graph_fact(
                            chat_id, sentence, _GRAPH_TRIPLET_FACT_ORIGIN,
                            None, subject=subject, object=obj, commit=False)
                        created_facts.append((fact_id, subject, obj))
                    await self.db.upsert_edge(
                        sid,
                        oid,
                        predicate,
                        weight_increment=(await _chat_limit(
                            chat_id, "limits.graph_edge_weight_increment",
                            hot.get("limits.graph_edge_weight_increment",
                                    settings.GRAPH_EDGE_WEIGHT_INCREMENT)) or 0),
                        fact_id=fact_id,
                        commit=False,
                    )
                await self.db.db.commit()
            except BaseException:
                # INC-SUMMARY-01: отмена (``CancelledError`` — BaseException, не
                # Exception) тоже обязана откатить транзакцию: иначе отмена
                # внутри блока оставляет открытую транзакцию на общем
                # single-writer соединении (наследие для следующих писателей).
                await self.db.db.rollback()
                raise
        # Атрибуция — ПОСЛЕ коммита пары fact+edge: `_attach_fact_provenance`
        # пишет своими `write_transaction` (собственный COMMIT), поэтому
        # внутри открытой транзакции он ломал бы атомарность. Fail-open: сбой
        # атрибуции не отменяет уже записанные факт/ребро (как в живом пути).
        for fact_id, subject, obj in created_facts:
            try:
                await self._attach_fact_provenance(
                    chat_id, fact_id, _GRAPH_TRIPLET_FACT_ORIGIN, subject,
                    None, None, {})
            except Exception:
                logger.warning(
                    "graph triplets: provenance attach failed — fail-open | "
                    "fact_id=%s", fact_id, exc_info=True)
        logger.info("graph: triplets=%d | chat_id=%s", len(triplets), chat_id)
        trace_step(logger, component="graph", step="write", status="ok",
                   reason="saved", chat_id=chat_id,
                   extra={"triplets": len(triplets)})

    async def _extract_and_save_graph(self, chat_id: int, batch: list) -> None:
        """R26-2: one extra LLM call per batch → nodes/edges upsert (35.4).

        F1 (ADR-1024-6 D2/D3): фоновый extract идёт ЧАНКАМИ по отдельному
        каналу ``generate_background`` (свой дедлайн/попытки, не трогая общий
        ``generate``), запись в БД — ровно один раз за батч (extract-then-write).

        Raises on any failure — the caller keeps the batch. При серии полных
        фейлов (``GRAPH_EXTRACT_MAX_BATCH_FAILURES``) поднимается
        ``GraphExtractDropped`` (caller ставит mark — батч отброшен ЯВНО).

        ASAP-VISION-SYNC-01 §4: в долговременное знание (факты/граф) попадает
        визуальное содержимое ТОЛЬКО по завершённым анализам — OCR/описание со
        ссылкой на актив и ревизию. Ещё не распознанное изображение не
        становится «фактом»: строка идёт без выдуманного содержимого.
        """
        window_media = await visual_window_state(self.db, chat_id, batch,
                                                 consumer="graph")
        text = _build_batch_text(batch, skip_empty=True,
                                 media_evidence=(window_media["ready"] or None))
        if not text:
            logger.info(
                "graph extract: batch has no captions — nothing to extract | chat_id=%s",
                chat_id,
            )
            trace_step(logger, component="graph", step="gate", status="empty",
                       reason="no_captions", chat_id=chat_id)
            return
        if len(text) > _GRAPH_EXTRACT_MAX_CHARS:
            # ASAP3 §2 (#19): батч длиннее tail-лимита уходит в LLM хвостом —
            # потеря начала не молчит (R17: только числа).
            logger.warning(
                "graph extract: batch tail clipped | chat_id=%s | "
                "chars=%d -> %d", chat_id, len(text),
                _GRAPH_EXTRACT_MAX_CHARS)
        tail = text[-_GRAPH_EXTRACT_MAX_CHARS:]

        if not _graph_retry_enabled():
            # Kill-switch (ADR-1024-6 D2): прежний одиночный путь. Финальная
            # INFO `graph: triplets=N` сохраняется и при N=0 (R1024F1-02).
            raw = await self.llm.generate(
                [
                    {"role": "system", "content": EXTRACT_PROMPT},
                    {"role": "user", "content": tail},
                ], **task_call_kwargs("memory.graph")
            )
            triplets = parse_triplets(raw)
            if not triplets:
                self._log_graph_no_triplets(chat_id, raw)
                logger.info("graph: triplets=0 | chat_id=%s", chat_id)
                return
            await self._write_graph_triplets(chat_id, triplets)
            return

        # ── Фаза A: extract по чанкам (в память, БЕЗ записи в БД) ─────────
        chunks = _graph_split_chunks(tail)
        deadline = _env_graph_float("GRAPH_EXTRACT_TIMEOUT_SECONDS", 120.0)
        max_attempts = _env_graph_int("GRAPH_EXTRACT_MAX_ATTEMPTS", 2)
        triplets: list[dict] = []
        chunks_ok = 0
        chunks_failed = 0
        last_reason = "unknown"
        # R1024F1-05: различение «валидный []» vs «мусор» агрегируется по чанкам.
        empty_valid = True
        raw_len_total = 0
        for index, chunk in enumerate(chunks):
            try:
                raw = await self.llm.generate_background(
                    [
                        {"role": "system", "content": EXTRACT_PROMPT},
                        {"role": "user", "content": chunk},
                    ],
                    purpose="graph_extract",
                    deadline=deadline,
                    max_attempts=max_attempts,
                )
                parsed = parse_triplets(raw)
            except Exception as exc:  # noqa: BLE001 — фон не должен ронять крон
                chunks_failed += 1
                last_reason = type(exc).__name__
                trace_step(logger, component="graph", step="chunk",
                           status="error", reason=last_reason, chat_id=chat_id,
                           extra={"chunk": index, "chunks_ok": chunks_ok,
                                  "chunks_failed": chunks_failed})
                continue
            triplets.extend(parsed)
            chunks_ok += 1
            if not parsed and str(raw).strip() != "[]":
                empty_valid = False
                raw_len_total += len(str(raw or ""))

        # R1024F1-03: parse_triplets режет ≤N на КАЖДЫЙ чанк → применяем
        # единый батч-кап после агрегации (иначе 2 чанка дают до 2N рёбер).
        max_triplets = _graph_max_triplets()
        if max_triplets > 0:
            triplets = triplets[:max_triplets]

        if triplets:
            # ── Фаза B: запись ровно один раз на батч ────────────────────
            await self._write_graph_triplets(chat_id, triplets)
            self._graph_batch_failures.pop(chat_id, None)
            if chunks_failed:
                trace_step(logger, component="graph", step="extract",
                           status="partial", reason="graph_extract_partial",
                           event="graph_extract_partial", chat_id=chat_id,
                           extra={"chunks_ok": chunks_ok,
                                  "chunks_failed": chunks_failed,
                                  "triplets": len(triplets)},
                           level=logging.WARNING)
            return

        if chunks_failed == 0:
            # Все чанки ответили, но графа в них нет — это НЕ потеря: батч
            # можно помечать (прежняя семантика D68/F8), но с различением
            # «валидный []» и «мусор» (R1024F1-05).
            self._log_graph_empty_result(chat_id, empty_valid=empty_valid,
                                         raw_len=raw_len_total)
            self._graph_batch_failures.pop(chat_id, None)
            return

        # ── none-ok (есть упавшие чанки): БД не пишем, mark НЕ ставим ────
        # R1024F1-04: счётчик ведётся PER-CHAT (фейлы другого чата не влияют).
        failures = self._graph_batch_failures.get(chat_id, 0) + 1
        self._graph_batch_failures[chat_id] = failures
        max_failures = _env_graph_int("GRAPH_EXTRACT_MAX_BATCH_FAILURES", 3)
        if failures >= max_failures:
            # «Отравленный» батч: явный отброс + метрика (не молча).
            self._graph_batch_failures.pop(chat_id, None)
            dropped_total = _count_graph_dropped()
            log_dropped(logger, component="graph",
                        reason="graph_extract_dropped", count=1,
                        event="graph_extract_dropped", chat_id=chat_id,
                        extra={"chunks_failed": chunks_failed,
                               "failures": max_failures,
                               "reason_class": last_reason,
                               "dropped_total": dropped_total})
            raise GraphExtractDropped(
                f"graph extract dropped after {max_failures} failures "
                f"| chat_id={chat_id} | reason={last_reason}")
        trace_step(logger, component="graph", step="extract", status="error",
                   reason="graph_extract_failed",
                   event="graph_extract_failed", chat_id=chat_id,
                   extra={"chunks_ok": chunks_ok, "chunks_failed": chunks_failed,
                          "failures": failures,
                          "reason_class": last_reason})
        raise GraphExtractionError(
            f"graph extract failed: all {len(chunks)} chunk(s) failed "
            f"| chat_id={chat_id} | reason={last_reason}")

    async def _save_archive_embedding(self, chat_id: int, fact_id: int, fact: str) -> None:
        try:
            # P0-EMBED-EMPTY (R247-DEP-N1): пустой текст не отправляется
            # провайдеру — архивный факт остаётся в FTS/source.
            if not str(fact or "").strip():
                return
            # §8.2/§8.6 (ASAP 6): запись в ACTIVE только в том же embedding
            # space (fingerprint ACTIVE + canary); иначе факт остаётся в
            # FTS/source (fail-soft), vec-строка — после controlled migration.
            if not await self._vec_write_allowed("smart_archive"):
                return
            vectors = await self._embed([fact])          # кэш 64.4 + ретраи 55.8
            vector = vectors[0]
            # P0 EMBED-503-FAILOVER: route-aware допуск фактической ноги
            # (fallback-вектор при недоказанной compatibility → text-only).
            if not await self._serving_route_write_allowed("smart_archive"):
                return
            async with self.db.serialized():
                if self._vec_int8:
                    await self.db.db.execute(
                        "INSERT INTO smart_archive(rowid, fact_id, chat_id, "
                        "embedding, embedding_i8) VALUES (?, ?, ?, ?, "
                        "vec_quantize_int8(?, 'unit'))",
                        (fact_id, fact_id, chat_id, json.dumps(vector),
                         json.dumps(vector)))
                else:
                    await self.db.db.execute(
                        "INSERT INTO smart_archive(rowid, fact_id, chat_id, embedding) "
                        "VALUES (?, ?, ?, ?)",
                        (fact_id, fact_id, chat_id, json.dumps(vector)),
                    )
                await self.db.db.commit()
        except Exception as exc:
            message = str(exc).lower()
            if "dimension" in message or "mismatch" in message:
                self._vec_available = False
                logger.error(
                    "SmartModule L3: dimension mismatch on INSERT — vec disabled until "
                    "restart (self-heal on next start) | fact_id=%d",
                    fact_id, exc_info=True,
                )
            else:
                logger.warning(
                    "SmartModule L3: embed/vec insert failed for fact_id=%d — fact stays in FTS5 only",
                    fact_id, exc_info=True,
                )

    async def _purge_archive(self, chat_id: int) -> None:
        """G2 (T-756): memory.infinite_retention ON → skip (архивные факты не
        удаляются по ретенции; живут до OFF). OFF — ровно текущее поведение."""
        if hot.get("memory.infinite_retention", settings.INFINITE_RETENTION):
            return
        _archive_days = await _chat_limit(
            chat_id, "limits.archive_memory_retention_days",
            hot.get("limits.archive_memory_retention_days",
                    settings.ARCHIVE_MEMORY_RETENTION_DAYS))
        archive_cutoff = int(time.time()) - (_archive_days or 0) * 86400
        if self._vec_available:
            try:
                # vec0: документированная форма удаления — rowid IN (...).
                # rowid == fact_id по инварианту INSERT в _save_archive_embedding.
                async with self.db.serialized():
                    await self.db.db.execute(
                        "DELETE FROM smart_archive WHERE rowid IN "
                        "(SELECT id FROM smart_archive_facts WHERE chat_id = ? AND timestamp < ?)",
                        (chat_id, archive_cutoff),
                    )
                    await self.db.db.commit()
            except Exception:
                logger.warning(
                    "SmartModule L3: vec purge failed | chat_id=%s", chat_id, exc_info=True
                )
        deleted = await self.db.delete_archive_facts_older_than(chat_id, archive_cutoff)
        if deleted:
            logger.info(
                "SmartModule L3: archive retention purged %d facts | chat_id=%s",
                deleted, chat_id,
            )
