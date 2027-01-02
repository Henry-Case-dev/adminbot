"""Эпик 04.09.2026 (3.3, Часть 2) — исполнение инструментов Tool Calling.

Фиксированный реестр имён (dispatch по таблице, БЕЗ исполнения произвольного
кода); аргументы валидируются (кривой JSON/тип → текст ошибки); результаты НЕ
режутся собственным «потолком символов» (SMART-EXECUTION-RELIABILITY-01 §C2:
семантическая выборка остаётся, слепой срез — нет; окно модели обслуживает
существующий резолвер `auto_budget`); параллельного исполнения НЕТ
(последовательно, по одному tool_call за раунд — бюджет в tool_loop).

dispatch ВСЕГДА возвращает строку результата (в т.ч. 'ОШИБКА …') — НЕ бросает
(FR-14: результат ошибки уходит модели как role:"tool").

Раунд 9 (AGI Memory, T-820, spec §3.2.1/Q6): ветка _dig_into_lore — глубокое
копание в историю чата (датированные сниппеты L1 по FTS5 + факты графа);
флаг flags.dig_enabled (default true; hot-фолбек settings.DIG_ENABLED); год →
диапазон по timestamp (в т.ч. «N лет назад» из query); person → user_id-
фильтр (если алиас) + OR-токены имён + расширение именами из граф-обхода
(nodes/edges, глубина limits.dig_graph_hop_depth; фолбэк target_user);
лимиты — hot-ключи группы limits_memory с фолбэком settings (REGISTRY
фикс-раунда, spec §3.6.4). НЕ бросает: ошибка этапа → WARNING + секция пуста.

Раунд 10.15 (F8, ADR-1015-3, T-1612…T-1615): +4 инструмента tool-сета —
summarize_video (делегирование YoutubeSummarizerService), download_media
(корнер-кейс: бэкенд сам шлёт MP4, в LLM — фиктивный tool_response),
get_bot_health (CheckupLogsFetcher+CheckupService) и get_recent_history
(полная реализация — F9, см. ниже). ToolDeps/ToolContext расширены аддитивно
(обратная совместимость: старые вызовы без новых kwargs работают).

Раунд 10.15 (F9, spec §2-§6, T-1620…T-1623): `_get_recent_history` реализован
полностью — сырая хронологическая стенограмма недавних сообщений чата
(«Имя: текст»): путь `depth` (без верхнего предела — P0-HA §3.1) через
`database.get_recent_messages` либо путь `query` (FTS + окно последних часов +
ASC). Лимиты — код-константы (каталог-Δ=0); R17: логи только chat_id/fetched/
count/out_chars.

Раунд 10.17 (F2, ADR-1017-2 — SUPERSEDE ADR-1016-1 §2 п.3/§3): tool
`download_media` для платформенного URL делает `probe()` → инлайн-меню
качества `tdq:<height>` → фиктивный `tool_response {"status":"needs_quality"}`
(скачивание доводит callback `tdq:` в роутере 4e); прямой медиа-URL или явно
названное `quality` — сразу `download(url, quality)`; провал probe — одна
bounded попытка `download(url, None)`. Кулдаун (D279) — только после успеха.

Раунд 10.20 (БЛОК 1/О3, ADR-1020-4 п.1-4, T-1887): 8-й тул
`compile_lore_story(topic)` — «Летописец». Dispatch делегирует в
изолированный `LoreCompilerService` (Шаг А граф + Шаг Б хронология → свой
канон `LORE_STORY_SYSTEM_PROMPT` → готовый рассказ), ставит
`ToolContext.lore_compiled = True` (сигнал доставки HTML — ADR-1020-6);
гейт `flags.lore_compiler_enabled` (default ON). Ошибки → «ОШИБКА …».

Раунд 10.24 (F19, ADR-1024-20 §2.2): `transcribe_video` — СЫРАЯ
транскрибация (дословный текст, без пересказа), отдельно от `summarize_video`.
Источник link/native (voice/video_note включительно); YouTube → субтитры raw,
иначе download→STT; native → fetch→STT. Возвращает ПОЛНУЮ строку транскрипта
(без собственного символьного потолка, SXR-C2-01), никогда не бросает.
Egress не расширяется.
"""
import asyncio
import base64
import copy
import datetime
import dataclasses
import hashlib
import hmac
import inspect
import json
import logging
import re
import secrets
import time
import zoneinfo
from typing import Any, Mapping

from config.settings import settings
from services import hot_config as hot
from services import image_context_memory
from services import image_generation
from services import mca_gates
from services import mca_events as _mca_events
from services import media_share
from services import native_media
from services.canonical_context import (
    SpeechProjection,
    format_context_item,
    format_speech_item,
    resolve_item_id,
    speech_projection_enabled,
)
from services.media_send import send_media, send_quality_menu
from services.persistent_throttling import (
    cooldown_refresh,
    cooldown_remaining,
    cooldown_touch,
)
from services.search_aggregator import (
    PUBLISHED_LABEL as _SEARCH_PUBLISHED_LABEL,
    AllSearchEnginesFailedException,
    normalise_publication_date,
)
from services.smartmodule_urls import extract_urls, extract_youtube_video_id
from services import auto_budget
from services import action_runtime as _action_runtime
from services import source_reuse
from services import tool_result as _tool_result
from services.tool_schemas import _memory_lookup_enabled
from services.web_content_extractor import (
    WebContentExtractionFailedException,
    build_source_pointer,
    clip_at_boundary,
    content_terms,
    select_excerpt,
)
from tools.video_downloader import DownloadError, is_direct_media_url

logger = logging.getLogger(__name__)

# Лимиты результатов инструментов (3.3): символы.
#
# ASAP-EVIDENCE-ROUTING-01 v3 (§3 Retrieve, limits-audit.md №1–3): 4000/8000
# больше НЕ «потолок качества» — это legacy-дефолт вызовов БЕЗ бюджета и
# нижний пол поиска. Фактический лимит приходит per-call из
# `auto_budget.resolve_evidence_tool_window` (реальное окно модели / бюджет
# композера), см. `_evidence_window`.
_SEARCH_MAX_SYMBOLS = auto_budget.LEGACY_SEARCH_MAX_SYMBOLS   # legacy-пол
# SXR-C2-01: заводского символьного потолка памяти/транскриптов/чекапа больше
# нет. Выборка памяти — семантическая (`_MEMORY_FTS_LIMIT`/`_MEMORY_VEC_LIMIT`
# — top-K ранжирования, не обрыв достаточного набора); объём доставленного
# результата ограничивает только реальное окно модели (существующий
# `auto_budget`) и composer.
_MEMORY_FTS_LIMIT = 40
_MEMORY_VEC_LIMIT = 15
# Legacy advanced tool timeout (kept as compatibility constant only): auto
# mode has no hidden total invocation cutoff; per-call provider network
# timeouts and the shared Deadline bound the work.  An explicit non-default
# override of this module constant is honored as the legacy advanced knob.
LEGACY_SEARCH_TOOL_TIMEOUT_DEFAULT = 25.0
_SEARCH_TOOL_TIMEOUT = LEGACY_SEARCH_TOOL_TIMEOUT_DEFAULT

# Раунд 10.15 (F8, ADR-1015-3 §8): таймауты новых инструментов — код-константы
# (новых каталог-ключей нет). download_media — в пределах NFR-4 скачивания;
# summarize_video — страховка поверх внутреннего бюджета сервиса.
_DOWNLOAD_TOOL_TIMEOUT = 180.0
_SUMMARIZE_TOOL_TIMEOUT = 300.0
# Раунд 10.20 (БЛОК 1, ADR-1020-4 п.3, T-1887): «Летописец» делает ВТОРОЙ
# LLM-вызов (синтез) — страховочный wait_for поверх него (как summarize_video).
_LORE_TOOL_TIMEOUT = 300.0
# Служебная инструкция tool-response: детерминизм доставки — в ctx
# (`lore_compiled`), но модель просим вернуть story дословно (мягкая страховка).
_LORE_RETURN_INSTRUCTION = (
    "[СИСТЕМНАЯ ИНСТРУКЦИЯ: верни пользователю текст из поля \"story\" "
    "ДОСЛОВНО, без сокращений, без пересказа и без собственных добавлений.]")
# SXR-C2-01: cap транскрипта 20000 удалён — субтитры YouTube отдаются
# целиком (объём ограничен самим провайдером/видео, не нашим срезом).

# Раунд 10.24 (F14, ADR-1024-15 §2.3/§2.5): нативный источник инструментов
# (summarize_video/download_media) — только video/видео-document; bytes берём
# из разрешённого aiogram-объекта `ToolContext.native_media` (не из текста
# модели). STT-таймаут — паритет с youtube (`limits.video_stt_timeout_seconds`);
# download-кулдаун на нативную пересылку НЕ жжётся (копирование TG-файла,
# паритет Fast-Track). Kill-switch `NATIVE_MEDIA_TOOLS_ENABLED` гейтит нативный
# резолв (OFF → прежние ошибки, native fetch/STT не запускаются).
# F19 (ADR-1024-20 §2.5): наборы kind-ов — единый источник `services.native_media`
# (`VIDEO_KINDS` для summarize/download; `MEDIA_KINDS` — включая voice/video_note
# для `transcribe_video`), без дублирующих локальных констант.
_DOWNLOAD_NATIVE_MAX_BYTES = 2_000_000_000

# Раунд 10.26 (A2, ADR-1026-15 D5): инструмент `fetch_article` — извлечение
# статьи по URL в Markdown+метаданные через reuse `WebContentExtractor.extract`
# (каскад trafilatura 10 c / Tavily 15 c / Exa 15 c + запас). Код-константы
# (Δ каталога = 0).
_ARTICLE_TOOL_TIMEOUT = 45.0
# ASAP-EVIDENCE-ROUTING-01 v3: 8000 — legacy-дефолт (динамика OFF) и нижний
# пол; фактический лимит доставки — `auto_budget.resolve_evidence_tool_window`
# (окно модели / бюджет композера), извлечение — `article_extract_ceiling`.
_ARTICLE_MAX_SYMBOLS = auto_budget.LEGACY_ARTICLE_MAX_SYMBOLS

# COR-01 (p0-nostalgia corrective §COR-01): исходник edit сохраняется во
# временный файл с расширением по СНИФФЕР-формату (mca_vision.DownloadedImage
# .mime), а не «всё в .png» — иначе MIME edit-запроса врал (JPEG/WebP-исходник
# объявлялся image/png). Неизвестный mime → консервативный прежний .png.
_EDIT_SOURCE_SUFFIX_BY_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}

# ── A6 (раунд 10.26, ADR-1026-18 D3/D4/D5): structured memory lookup
# `get_user_context`. Капы — код-константы (Δ каталога = 0); инструмент
# read-only и free/local (не в METERED_TOOLS). R17: в логи — только
# purpose/user_id/chat_id/count/latency/empty_reason.
# SXR-C2-01: hard-ceiling max_items=20, срез сообщений ≤5/10, символьные
# срезы фрагментов 240 и общий бюджет результата 4000 удалены: явный
# `max_items` уважается, тексты фактов/сообщений доставляются целиком.
_MEMORY_LOOKUP_CONFIRMED_WEIGHT = 0.5       # graph_facts.weight → confirmed/likely
_MEMORY_LOOKUP_APPEARANCE_SCAN = 200        # bounded-пул под лексиконный фильтр
_MEMORY_LOOKUP_STYLE_SCAN = 120             # bounded-пул recent-сообщений
#: Минимум характерных сообщений (D3). Теперь это лишь порог «тонкого»
#: среза: сам срез читает канал `recent` единого retrieval (§7.5).
_MEMORY_LOOKUP_STYLE_MIN_MESSAGES = 2
# Per-purpose дефолты max_items (D5, spec §3.5).
_MEMORY_LOOKUP_PURPOSE_DEFAULTS = {
    "identity": 5,
    "appearance": 10,
    "speech_style": 5,
    "biography": 10,
    "relationships": 10,
    "general": 8,
}
_MEMORY_LOOKUP_PURPOSES = tuple(_MEMORY_LOOKUP_PURPOSE_DEFAULTS)
# MEMORY-06 (§7.5, фикс регрессии ре-ревью): профильные назначения читают
# ФАКТЫ О СУБЪЕКТЕ — канал `subject` единого retrieval отбирает их по
# существующим колонкам субъекта (`subject_ref_id` по uid / legacy
# `target_user`), а не по совпадению текста с запросом. FTS-каналы
# (exact/lexical) для этого не годятся: факт «любит дронов» о человеке не
# содержит его имени, а `exact` требует кавычек в запросе, поэтому не
# компенсировал потерю. «Ленивый» vector-канал здесь не читается (прежняя
# семантика D3); срез собственной речи — канал `recent` (scope=participants).
_MEMORY_LOOKUP_SUBJECT_CHANNELS = ("subject",)
# Лексикон внешности — generic-фильтр поверх graph_facts (A6). Извлечение/
# классификация внешности (в т.ч. из изображений) — граница A4 (U1).
_APPEARANCE_LEXICON = (
    "внешн", "выгляд", "причёс", "причес", "волос", "бород", "усы", "очк",
    "одет", "одежд", "носит", "высок", "низк", "худ", "полн", "толст",
    "стройн", "глаз", "улыб", "тату", "шрам", "рост", "лицо", "шляп", "кепк",
    "куртк", "костюм", "кроссовк", "пальто", "стриж", "бров", "родинк",
    "веснушк", "седин", "лыс", "модн",
)

# Раунд 10.17 (F2, ADR-1017-2 §2.1/§2.6): tool-скачивание спрашивает качество
# (probe → инлайн-меню `tdq:<height>` → callback доводит download). Таймаут
# probe в tool-пути — с запасом над внутренним `_PROBE_TIMEOUT_SECONDS=20`;
# pending-состояние — in-memory с TTL (как Fast-Track `_PENDING`). Код-константы
# (каталог-Δ=0).
_PROBE_TOOL_TIMEOUT = 25.0
_TOOL_DL_PENDING_TTL_SECONDS = 600
_TOOL_QUALITY_PREFIX = "tdq:"             # callback меню качества tool-пути

# Раунд 10.15 (F9, spec §6): лимиты get_recent_history — код-константы
# (каталог-Δ=0; прецедент _DIG_GRAPH_MAX_HOP_DEPTH/_MEMORY_FTS_LIMIT).
# P0-HA (снапшот 2026-10-29, §3.1): _HISTORY_MAX_DEPTH=150 удалён как общий
# потолок — depth передаётся в БД-выборку без уменьшения; дефолт 50 — НЕ
# максимум. Физический размер одного чтения БД ограничивает только
# database._RECENT_MESSAGES_PAGE_SIZE (страница); число страниц определяется
# фактическим размером выборки, нового общего потолка нет.
# P0-HA TRUNC-PAGES (§4 директивы + архконтракт §1): символьная обрезка
# результата истории (константа 3500 + вызов усечки) УДАЛЕНА полностью —
# символьное ограничение как способ определения доступной истории исчезло
# (не заменено ни 5000, ни 100000). Если выборка помещается в страницу
# целиком — возвращается целиком; иначе — структурированные страницы целых
# сообщений с честными счётителями и подписанным cursor (§4.2).
_HISTORY_DEFAULT_DEPTH = 50              # default при отсутствии параметров
_HISTORY_SEARCH_LIMIT = 80               # FTS-строк на этапе query (до фильтра)
_HISTORY_QUERY_WINDOW_SECONDS = 12 * 3600  # «последние часы» для query
_HISTORY_TOOL_TIMEOUT = 10.0             # страховочный wait_for (локальная SQLite)
# VMQ/MEM-TIME (16.11.2026, ARCH_DECISION): технический предел ОДНОГО
# запрошенного окна истории. Это НЕ тихий срез: окно шире/кривое получает
# явный unsupported-отказ (`time_window_too_wide`/`...`), а не молча
# обрезанную «пустоту». Месяц покрывает «последние часы/смену/сутки/неделю»;
# более длинные периоды — задача query_chat_memory (не расширение этого
# инструмента). Хвост для окна только с `until` — сутки.
_HISTORY_WINDOW_MAX_SECONDS = 31 * 24 * 3600
_HISTORY_WINDOW_DEFAULT_SECONDS = 24 * 3600
# Верхняя граница ключа (timestamp, id) для окна по времени: `timestamp <=
# time_to` включительно для любого id той же секунды.
_HISTORY_WINDOW_EDGE_ID = (1 << 62) - 1
_HISTORY_WINDOW_STATUSES = ("ok", "empty_window", "no_match", "error")
# Технический предел ОДНОГО возврата инструмента — в целых сообщениях
# (архконтракт §1 «Размер страницы»). НЕ потолок выборки: совпадает с уже
# существующим техническим батчем эпизода (episode_max_messages, дефолт 40).
_HISTORY_PAGE_ROWS = 40
# Честная фраза при пустом результате: модель не выдумывает (spec §3).
_HISTORY_EMPTY = "За последние сообщения ничего не нашлось"

# ── TRUNC-PAGES: структурированное продолжение выборки (архконтракт §1) ──
# Стабильная машина-читаемая голова результата + хвостовой сентинел (не
# заканчивается на «…», чтобы tool_result не помечал конверт truncated).
_HISTORY_SAMPLE_HEADER = "@@HISTORY_SAMPLE v1"
_HISTORY_HEADER_END = "@@END_HEADER"
_HISTORY_SAMPLE_END = "@@HISTORY_SAMPLE_END"
# Ключ подписи cursor: secrets на импорте модуля (архконтракт §1 Cursor —
# рестарт процесса инвалидирует подпись → честная ошибка, не новая выборка).
_HISTORY_CURSOR_KEY = secrets.token_bytes(32)
# Коды отказа cursor (fail closed: путь B и дефолт 50 запрещены).
_HISTORY_CURSOR_ERRORS = ("unknown_cursor", "stale_cursor", "anchor_missing")
# HC-A-R2-F1: статусы bound, которые НЕ являются «пустым периодом». Пока
# такой bound активен, get_recent_history обязан отдавать error/reason, а
# coverage — range_read=0/range_complete=0.
_HISTORY_RANGE_ERROR_STATUSES = ("capture_failed", "unresolved", "unread",
                                 "error")


class _HistoryCursorError(Exception):
    """Структурированный отказ cursor (не подменяется новой выборкой)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = str(reason)

# Окна query_chat_memory (3.3): time_range → секунды (0 = всё время).
_TIME_RANGE_SECONDS = {
    "last_day": 24 * 3600,
    "last_week": 7 * 24 * 3600,
    "last_month": 30 * 24 * 3600,
    "all": 0,
}

# Bugfix 04.09.2026 (Часть 2, 3.3(г)): человечные лейблы окна для заголовка
# счётчика query_chat_memory.
_TIME_RANGE_LABELS = {
    "last_day": "за сутки",
    "last_week": "за неделю",
    "last_month": "за месяц",
    "all": "за всё время",
}

# ── P0-DELTA (26.10.2026, дефекты 2/4 аудита p0-delta-analysis) ─────────
# «Мои сообщения» = uid говорящего (ctx.user_id); значение author/person
# «123»/«id:123»/«user:123» — явный Telegram uid. Похожие ники НЕ сливаются.
_ME_ALIASES = frozenset({"me", "self", "myself", "я", "себя", "мои"})
_UID_RE = re.compile(r"^(?:id:|user:)?(\d{3,})$")

# Происхождение фактов dig (дефект 5/provenance): пересказ/вывод не выдаются
# за независимые свидетельства и за дословные сообщения (kind="msg"
# сниппеты — прямые цитаты корпуса). Неизвестный origin — сам origin.
_DIG_FACT_ORIGIN_LABELS = {
    "chat_history": "[пересказ из чата]",
    "derived_belief": "[вывод бота]",
    "user_memory": "[запомнено]",
    "history_import": "[импорт истории]",
    "search_fact": "[из поиска]",
    "web_content": "[из статьи]",
    "youtube_content": "[из видео]",
    "video_transcript": "[из видео]",
    "voice_transcript": "[из голосового]",
    "bot_self_reply": "[прошлые слова бота]",
    "bot_direct_reply": "[прошлые слова бота]",
}

_TOKEN_RE = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)

# Валидация ссылок инструментов (F8): только http(s)-URL.
_HTTP_URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)


def _is_http_url(url: str) -> bool:
    """True — строка похожа на http(s)-ссылку (иначе инструмент → ОШИБКА)."""
    return bool(_HTTP_URL_RE.match(str(url or "").strip()))


def _action_step_id(ctx, tool: str) -> str:
    """Per-call step identity for typed outputs (bound plan step > run > tool)."""
    return str(getattr(ctx, "current_plan_step", "") or
               getattr(ctx, "run_id", None) or tool)


def _path_ext(path) -> str:
    """Расширение tmp-файла для STT (без точки); пусто/нет суффикса → ``mp4``."""
    try:
        suffix = str(getattr(path, "suffix", "") or "").lstrip(".")
    except Exception:
        suffix = ""
    return suffix or "mp4"


def _native_tools_enabled() -> bool:
    """env-only kill-switch ``NATIVE_MEDIA_TOOLS_ENABLED`` (default ON).

    Единая точка чтения флага для нативного резолва инструментов
    (F14 §9/ADR-1024-15 §2.5). OFF → нативные вызовы без ``url`` не
    исполняются (прежние строки ошибок, native fetch/STT не запускаются)."""
    return bool(getattr(settings, "NATIVE_MEDIA_TOOLS_ENABLED", True))


def _download_status(status: str, message: str) -> str:
    """Фиктивный tool_response для download_media (ADR-1015-3 §4): LLM видит
    JSON, а реальный MP4 уходит в чат на бэкенде (модель не «печатает» файл).
    Статусы: success | needs_quality (меню отправлено) | error (ADR-1017-2 §3.2)."""
    return json.dumps({"status": status, "message": message},
                      ensure_ascii=False)


# Раунд 10.17 (F2, ADR-1017-2 §2.6): pending выбора качества tool-скачивания.
# Key `(chat_id, user_id)`; TTL `_TOOL_DL_PENDING_TTL_SECONDS`; ленивая чистка
# при каждом обращении. In-memory (без PG/DDL) — по ADR.
_TOOL_DL_PENDING: dict[tuple[int, int], dict] = {}


def _purge_stale_pending(now: float) -> None:
    """Ленивая чистка протухших записей pending (без отдельного таймера)."""
    for key in [k for k, v in _TOOL_DL_PENDING.items()
                if v.get("expires", 0) <= now]:
        _TOOL_DL_PENDING.pop(key, None)


def store_tool_download_pending(chat_id: int, user_id, *, url: str,
                                title, qualities, trigger_message_id) -> None:
    """Сохранить выбор качества для callback `tdq:` (producer — tool)."""
    now = time.monotonic()
    _purge_stale_pending(now)
    _TOOL_DL_PENDING[(chat_id, user_id)] = {
        "url": url,
        "title": title,
        "qualities": tuple(qualities or ()),
        "trigger_message_id": trigger_message_id,
        "expires": now + _TOOL_DL_PENDING_TTL_SECONDS,
    }


def pop_tool_download_pending(chat_id: int, user_id) -> dict | None:
    """Забрать pending (одноразово). Нет/протух → None (callback «протухла»)."""
    now = time.monotonic()
    _purge_stale_pending(now)
    entry = _TOOL_DL_PENDING.pop((chat_id, user_id), None)
    if entry is None or entry.get("expires", 0) <= now:
        return None
    return entry


def peek_tool_download_pending(chat_id: int, user_id) -> dict | None:
    """Pending БЕЗ изъятия — валидация callback до consume (ревью-итер.1 L1).

    Позволяет отвергнуть подделанную/несуществующую высоту, не теряя pending
    и не снимая рабочую клавиатуру. Нет/протух → None.
    """
    now = time.monotonic()
    _purge_stale_pending(now)
    entry = _TOOL_DL_PENDING.get((chat_id, user_id))
    if entry is None or entry.get("expires", 0) <= now:
        return None
    return entry


def keywords(query: str) -> list[str]:
    """Токены запроса для FTS-поиска (L2-путь query_chat_memory)."""
    return _TOKEN_RE.findall(str(query or "").lower())


def _time_range_since(time_range: str) -> int:
    """Секунды с эпохи для окна (0 = без фильтра по времени)."""
    seconds = _TIME_RANGE_SECONDS.get((time_range or "all").strip().lower(), 0)
    return 0 if not seconds else int(time.time()) - seconds


def _history_depth(raw) -> int:
    """depth get_recent_history → int ≥ 1.

    Отсутствие/кривой тип → _HISTORY_DEFAULT_DEPTH; 0/отрицательное → 1.
    P0-HA (снапшот 2026-10-29, §3.1): верхнего предела больше нет —
    запрошенное число (200/400/2000/…) идёт в выборку как есть, без
    уменьшения до фиксированного числа; дефолт 50 — НЕ максимум."""
    if raw is None or raw == "":
        return _HISTORY_DEFAULT_DEPTH
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return _HISTORY_DEFAULT_DEPTH
    return max(1, value)


# ── TRUNC-PAGES: фиксация границы выборки, cursor, экстрактор N ──────────


def _history_sample_id(chat_id: int, anchor_ts: int, anchor_id: int,
                       requested: int, *, window_from: int = 0,
                       window_to: int = 0) -> str:
    """Стабильный id выборки (архконтракт §0): ``hs_`` + 12 hex от sha256
    (chat_id|anchor_ts|anchor_id|requested[|wfrom:wto]). Не UUID: та же
    граница — тот же id. VMQ/MEM-TIME: окно по времени входит в материал id,
    иначе «весь период» и N-выборка с тем же якорем неотличимы."""
    material = (f"{int(chat_id)}|{int(anchor_ts)}|{int(anchor_id)}|"
                f"{int(requested)}")
    if window_from or window_to:
        material += f"|w{int(window_from)}:{int(window_to)}"
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()
    return f"hs_{digest[:12]}"


def _history_cursor_ttl() -> float:
    """Срок жизни cursor — существующая техническая константа цепочки.

    SMART-EXECUTION-RELIABILITY-01 (owner 2026-11-14 §B1): 360 c больше НЕ
    продуктовый дедлайн исследования; для cursor это просто срок жизни
    подписанного состояния (тот же, что у `diagnostic_collector`). Новый TTL
    не вводится (архконтракт §1 Cursor), значение не изменилось."""
    from services.diagnostic_collector import _CURSOR_TTL_SECONDS
    try:
        value = float(getattr(settings, "MCA_TOOL_CHAIN_TIMEOUT_SECONDS", 0)
                      or 0)
    except (TypeError, ValueError):
        return _CURSOR_TTL_SECONDS
    return value if value > 0 else _CURSOR_TTL_SECONDS


def _history_cursor_encode(bound: dict, after_ts: int, after_id: int,
                           processed: int = 0) -> str:
    """Подписанный самодостаточный cursor (архконтракт §1, формат v3).

    Payload (ASCII, без текста сообщений), base64url без padding:
    ``v3|chat_id|anchor_ts|anchor_id|oldest_ts|oldest_id|requested|
    available|processed|after_ts|after_id|exp|sample_id|window_from|
    window_to``; подпись — первые 16 hex hmac.sha256(process_key, payload).
    ``available``/``processed`` — захваченные счётчики выборки (ревью H14,
    2026-10-29): продолжение сверяет обещанный остаток (available - processed)
    с живой БД и честно рапортует удалённые строки, а не молча ужмёт available
    до выжившего COUNT. VMQ/MEM-TIME: ``window_from``/``window_to`` (0/0 —
    выборка без окна) сохраняют запрошенный период через страницы — заголовок
    продолжения называет ТО ЖЕ окно, а не только границу N-й строки; страница
    читается тем же окном. Формат v3 принят fail-closed: v2/v1 payload'ы
    разбираются как unknown_cursor. Тела страниц в состоянии НЕ хранятся:
    следующая страница перечитывается из БД тем же предикатом."""
    payload = "|".join(str(v) for v in (
        "v3", int(bound["chat_id"]), int(bound["anchor_ts"]),
        int(bound["anchor_id"]), int(bound["oldest_ts"]),
        int(bound["oldest_id"]), int(bound["requested"]),
        int(bound["available"]), max(0, int(processed)),
        int(after_ts), int(after_id),
        int(bound.get("exp") or (time.time() + _history_cursor_ttl())),
        str(bound.get("sample_id") or ""),
        max(0, int(bound.get("window_from") or 0)),
        max(0, int(bound.get("window_to") or 0)),
    ))
    token = base64.urlsafe_b64encode(payload.encode("ascii")).decode("ascii").rstrip("=")
    sig = hmac.new(_HISTORY_CURSOR_KEY, payload.encode("ascii"),
                   hashlib.sha256).hexdigest()[:16]
    return f"v3.{token}.{sig}"


def _history_cursor_decode(cursor: str, chat_id: int) -> tuple[dict | None, str]:
    """Разбор + проверка cursor. (None, reason) при отказе — fail closed:
    путь B и дефолт 50 запрещены (архконтракт §1). Чужой chat_id и битая
    подпись неотличимы для caller'а — оба ``unknown_cursor``. Только формат
    v3 (с захваченными available/processed и окном): payload старой сборки
    (v2/v1) → ``unknown_cursor`` — молчаливое чтение по другому/уменьшенному
    окну запрещено (ревью H14, VMQ/MEM-TIME)."""
    parts = str(cursor or "").strip().split(".")
    if len(parts) != 3 or parts[0] != "v3" or not parts[1] or not parts[2]:
        return None, "unknown_cursor"
    try:
        pad = "=" * (-len(parts[1]) % 4)
        payload = base64.urlsafe_b64decode(parts[1] + pad).decode("ascii")
    except Exception:
        return None, "unknown_cursor"
    expected = hmac.new(_HISTORY_CURSOR_KEY, payload.encode("ascii"),
                        hashlib.sha256).hexdigest()[:16]
    if not hmac.compare_digest(expected, parts[2]):
        return None, "unknown_cursor"
    fields = payload.split("|")
    if len(fields) != 15 or fields[0] != "v3":
        return None, "unknown_cursor"
    try:
        cur_chat = int(fields[1])
        anchor_ts, anchor_id = int(fields[2]), int(fields[3])
        oldest_ts, oldest_id = int(fields[4]), int(fields[5])
        requested = int(fields[6])
        available, processed = int(fields[7]), int(fields[8])
        after_ts, after_id = int(fields[9]), int(fields[10])
        exp = int(fields[11])
        window_from, window_to = int(fields[13]), int(fields[14])
    except (TypeError, ValueError):
        return None, "unknown_cursor"
    sample_id = fields[12]
    if not sample_id.startswith("hs_") or len(sample_id) != 15:
        return None, "unknown_cursor"
    # Счётчики выборки обязательны и согласованы; кривые значения — отказ,
    # не «лучшая догадка» (fail closed).
    if available < 1 or processed < 0 or processed > available:
        return None, "unknown_cursor"
    if window_from < 0 or window_to < 0:
        return None, "unknown_cursor"
    if bool(window_from) != bool(window_to):
        return None, "unknown_cursor"
    if window_from and window_to and window_from > window_to:
        return None, "unknown_cursor"
    if cur_chat != int(chat_id):
        return None, "unknown_cursor"
    if exp < int(time.time()):
        return None, "stale_cursor"
    return {
        "chat_id": cur_chat, "anchor_ts": anchor_ts, "anchor_id": anchor_id,
        "oldest_ts": oldest_ts, "oldest_id": oldest_id,
        "requested": requested, "available": available,
        "processed": processed, "after_ts": after_ts, "after_id": after_id,
        "exp": exp, "sample_id": sample_id,
        "window_from": window_from, "window_to": window_to,
    }, ""


def _history_window(bound: dict) -> tuple[int, int, int, int]:
    """Окно выборки (anchor_ts, anchor_id, oldest_ts, oldest_id) из bound."""
    return (int(bound["anchor_ts"]), int(bound["anchor_id"]),
            int(bound["oldest_ts"]), int(bound["oldest_id"]))


# Предикат окна выборки (chat_id + верхняя граница «до якоря включительно»,
# нижняя — «не старее oldest включительно»); параметризуется как SQL.
_HISTORY_WINDOW_SQL = (
    "chat_id = ? AND (timestamp < ? OR (timestamp = ? AND id <= ?)) "
    "AND (timestamp > ? OR (timestamp = ? AND id >= ?))"
)


async def _history_probe_row(db, sql: str, params: tuple):
    """Точечное чтение метаданных (id/timestamp, БЕЗ тел сообщений) —
    архконтракт §0: захват границы выбирает только метаданные. Доступ через
    существующий aiosqlite-коннект DatabaseService (прецедент:
    canonical_messages.py / chat_lore.py). Duck-typing фейков (нет коннекта)
    → None — caller обязан иметь честный fallback."""
    conn = getattr(db, "db", None)
    if conn is None or not hasattr(conn, "execute"):
        return None
    cursor = await conn.execute(sql, params)
    row = await cursor.fetchone()
    return row


def _bound_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _row_field(row, key: str, default: int = 0) -> int:
    """Толерантное чтение числового поля строки (dict ИЛИ aiosqlite.Row —
    у Row нет .get, отсутствующий ключ → default)."""
    try:
        value = row[key]
    except (KeyError, IndexError, TypeError):
        return default
    return _bound_int(value, default)


_HISTORY_COUNT_IN_WINDOW_SQL = (
    "SELECT COUNT(*) AS n FROM smart_messages WHERE chat_id = ? "
    "AND (timestamp < ? OR (timestamp = ? AND id <= ?)) "
    "AND timestamp >= ?"
)

#: Точные счётчики по календарным дням (UTC) за ВЕСЬ диапазон выборки.
#: Предикат окна — тот же, что у `_HISTORY_COUNT_IN_WINDOW_SQL`, поэтому сумма
#: дневных COUNT равна `available`; страница/её размер в агрегат не входят.
_HISTORY_COUNT_BY_DAY_SQL = (
    "SELECT date(timestamp, 'unixepoch') AS day, COUNT(*) AS n "
    "FROM smart_messages WHERE chat_id = ? "
    "AND (timestamp < ? OR (timestamp = ? AND id <= ?)) "
    "AND timestamp >= ? GROUP BY day ORDER BY day"
)

#: Верхняя граница signed 64-bit для keyset-якоря «все строки на time_to».
_HISTORY_MAX_ROW_ID = 2 ** 63 - 1


async def _history_count_by_day_in_window(db, chat_id: int, lower: int,
                                          anchor_ts: int, anchor_id: int):
    """`[[YYYY-MM-DD, n], ...]` по ВСЕМУ диапазону `[lower..anchor]`.

    Это SQL-агрегация по полному диапазону, а не пересчёт уже доставленной
    страницы: число переданных модели строк не определяет объём данных,
    которые система способна посчитать. `None` — коннект недоступен
    (честное «неизвестно», не ноль). Никогда не бросает."""
    if db is None:
        return None
    conn = getattr(db, "db", None)
    if conn is None or not hasattr(conn, "execute"):
        return None
    try:
        cursor = await conn.execute(
            _HISTORY_COUNT_BY_DAY_SQL,
            (int(chat_id), int(anchor_ts), int(anchor_ts), int(anchor_id),
             int(lower)))
        rows = await cursor.fetchall()
    except Exception:      # pragma: no cover - защитная ветка
        return None
    out: list[list] = []
    for row in rows:
        try:
            day = str(row["day"] or "")
            count = int(row["n"] or 0)
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if day:
            out.append([day, count])
    return out


async def _history_count_all_in_window(db, chat_id: int, time_from: int,
                                       time_to: int):
    """COUNT всех сообщений чата в [time_from, time_to] (метаданные, не
    тела). None — коннект недоступен/ошибка (честное «неизвестно», не ноль)."""
    if db is None:
        return None
    try:
        row = await _history_probe_row(
            db, "SELECT COUNT(*) AS n FROM smart_messages WHERE chat_id = ? "
                "AND timestamp >= ? AND timestamp <= ?",
            (int(chat_id), int(time_from), int(time_to)))
    except (TypeError, AttributeError):
        return None
    if row is None:
        return None
    return _bound_int(row["n"] if row is not None else row, 0)


def _history_window_label(time_from, time_to) -> str:
    """Человекочитаемая метка окна: ``ДД.ММ.ГГГГ ЧЧ:ММ UTC – ... UTC``.

    Одна явная шкала: каждая граница помечена UTC, поэтому локальное «13:30»
    Chat_Time_Context больше не читается как то же время. Кривые значения →
    ``""`` (не выдумываем время)."""
    start = _history_utc_stamp(time_from)
    end = _history_utc_stamp(time_to)
    if not start or not end:
        return ""
    return f"{start} – {end}"


def _history_utc_stamp(ts) -> str:
    """unix ts → ``ДД.ММ.ГГГГ ЧЧ:ММ UTC`` (пусто при кривом/пустом ts)."""
    try:
        moment = datetime.datetime.fromtimestamp(
            int(ts), datetime.timezone.utc)
    except (TypeError, ValueError, OSError, OverflowError):
        return ""
    return moment.strftime("%d.%m.%Y %H:%M UTC")


def _history_parse_time_window(raw, *, now: float | None = None
                               ) -> tuple[tuple[int, int] | None, str]:
    """Валидация ``time_window`` инструмента через общий `parse_time_window`.

    Здесь нет второй реализации: хвост по умолчанию передаётся как
    технический параметр (`_HISTORY_WINDOW_DEFAULT_SECONDS`).
    Пустой объект — не «окно по умолчанию», а явный отказ: для истории
    безымянный период вернул бы произвольный час. Непустой словарь
    валидируется построчно.

    Owner amendment 2026-12-07 §5: user periods are not limited by the
    31-day source segment width — the model understands the period, code
    computes exact boundaries/timezones. The physical guard is only the
    representable epoch (start ≥ 0, end ≤ now), whatever form the model used
    (``since``/``until`` or ``last_seconds``). No phrase handlers are added.
    """
    if not isinstance(raw, dict):
        return None, "time_window_must_be_object"
    if not raw:
        return None, "invalid_time_window"
    from services.runtime_probes import parse_time_window
    now_value = time.time() if now is None else float(now)
    # Любой корректный диапазон внутри представимой эпохи; это не
    # продуктовый лимит периода, а физическая граница времени.
    max_seconds = max(1, int(now_value) + 300)
    return parse_time_window(
        raw, now=now_value,
        default_seconds=_HISTORY_WINDOW_DEFAULT_SECONDS,
        max_seconds=max_seconds)


def _history_window_unsupported(reason: str) -> str:
    """Структурный отказ кривого окна (JSON, не «пусто» и не тихая обрезка).

    R17: только код причины/схема, без текста запроса."""
    return json.dumps({
        "tool": "get_recent_history",
        "status": "unsupported",
        "reason_code": str(reason or "invalid_time_window"),
        "time_window_contract": {
            "since": "ISO-8601 UTC (optional)",
            "until": "ISO-8601 UTC (optional)",
            "last_seconds": "integer >= 1 (alternative to since/until)",
        },
        "hint": ("Pass a valid period; do not put the human period phrase "
                 "into query."),
    }, ensure_ascii=False)


def _history_window_bound(chat_id: int, window: tuple[int, int], *,
                          requested: int, available: int,
                          window_total: int | None = None,
                          matched: int | None = None,
                          anchor: tuple[int, int] | None = None,
                          oldest: tuple[int, int] | None = None,
                          query_page: bool = False, as_of: int = 0,
                          clamped: int = 0, range_status: str = "ok"
                          ) -> dict:
    """Граница выборки окна: верх ≤ time_to, низ — окно или N-я строка.

    ``anchor``/``oldest`` — фактические границы строк (для запроса это
    первый/последний матч); без них — края запрошенного интервала. Окно
    входит в sample_id и переживает страницы через подписанный cursor."""
    time_from, time_to = int(window[0]), int(window[1])
    a_ts, a_id = anchor if anchor else (time_to, _HISTORY_WINDOW_EDGE_ID)
    o_ts, o_id = oldest if oldest else (time_from, 0)
    bound = {
        "sample_id": _history_sample_id(
            chat_id, a_ts, a_id, int(requested),
            window_from=time_from, window_to=time_to),
        "chat_id": int(chat_id),
        "anchor_ts": int(a_ts), "anchor_id": int(a_id),
        "oldest_ts": int(o_ts), "oldest_id": int(o_id),
        "requested": int(requested),
        "available": int(available),
        "window_from": time_from,
        "window_to": time_to,
        # HC-COV: range-метаданные (аддитивно; count-захват их не ставит).
        "window_kind": "time_range",
        "as_of": int(as_of or 0),
        "clamped": 1 if clamped else 0,
        "range_status": str(range_status or "ok"),
    }
    if window_total is not None:
        bound["window_total"] = int(window_total)
    if matched is not None:
        bound["matched"] = int(matched)
    if query_page:
        bound["query_page"] = True
    return bound


async def capture_history_sample(db, chat_id: int, requested: int | None = None,
                                 *, time_from: int | None = None,
                                 time_to: int | None = None) -> dict | None:
    """Захват границы выборки (архконтракт §0): точечные чтения метаданных
    (якорь + граница N-й строки) и COUNT в окне. Тела сообщений НЕ
    выбирает — вторая полная копия истории в памяти процесса запрещена.

    VMQ/MEM-TIME (16.11.2026): аддитивное окно по времени
    ``time_from``/``time_to`` (epoch, оба края включительно). Тогда якорь —
    последняя строка НЕ ПОЗЖЕ ``time_to``, нижний край — ``time_from``;
    ``requested=None`` → ``0``: выборка = ВСЁ окно (available = COUNT окна),
    ``requested`` > 0 — последние N строк внутри окна. Окно входит в
    ``sample_id`` и границы. Без окна/с прежними аргументами поведение
    байт-в-байт прежнее (дефолт requested=None без окна → 1 — защита от
    пустой выборки). Возвращает маленький объект границы (dict) или None
    (пустой чат/пустое окно)."""
    if db is None or not hasattr(db, "get_recent_messages"):
        raise RuntimeError("db недоступен")
    windowed = time_from is not None or time_to is not None
    wanted = 0 if requested is None else max(1, int(requested))
    if windowed:
        lower = max(0, int(time_from or 0))
        upper = int(time_to) if time_to is not None else None
        window_total = 0
        try:
            if upper is not None:
                row = await _history_probe_row(
                    db, "SELECT id, timestamp FROM smart_messages WHERE "
                        "chat_id = ? AND timestamp <= ? "
                        "ORDER BY timestamp DESC, id DESC LIMIT 1",
                    (int(chat_id), upper))
            else:
                row = await _history_probe_row(
                    db, "SELECT id, timestamp FROM smart_messages WHERE "
                        "chat_id = ? ORDER BY timestamp DESC, id DESC LIMIT 1",
                    (int(chat_id),))
            if row is None:
                return None
            a_ts, a_id = _bound_int(row["timestamp"]), _bound_int(row["id"])
            if a_ts < lower:
                return None
            count_row = await _history_probe_row(
                db, _HISTORY_COUNT_IN_WINDOW_SQL,
                (int(chat_id), a_ts, a_ts, a_id, lower))
            in_window = _bound_int(
                count_row["n"] if count_row is not None else count_row, 0)
            if in_window <= 0:
                return None
            window_total = in_window
            if wanted and in_window > wanted:
                row = await _history_probe_row(
                    db, "SELECT id, timestamp FROM smart_messages WHERE "
                        "chat_id = ? AND (timestamp < ? OR (timestamp = ? "
                        "AND id <= ?)) AND timestamp >= ? "
                        "ORDER BY timestamp DESC, id DESC LIMIT 1 OFFSET ?",
                    (int(chat_id), a_ts, a_ts, a_id, lower, wanted - 1))
                if row is None:
                    return None
                o_ts, o_id = _bound_int(row["timestamp"]), _bound_int(row["id"])
                available = min(in_window, wanted)
            else:
                row = await _history_probe_row(
                    db, "SELECT id, timestamp FROM smart_messages WHERE "
                        "chat_id = ? AND (timestamp < ? OR (timestamp = ? "
                        "AND id <= ?)) AND timestamp >= ? "
                        "ORDER BY timestamp ASC, id ASC LIMIT 1",
                    (int(chat_id), a_ts, a_ts, a_id, lower))
                if row is None:
                    return None
                o_ts, o_id = _bound_int(row["timestamp"]), _bound_int(row["id"])
                available = in_window
        except (TypeError, AttributeError):
            # Duck-typed фейк без aiosqlite-коннекта: только bounded-чтение,
            # честно ограниченное запрошенным объёмом (прод-путь — SQL выше).
            rows = await db.get_recent_messages(
                chat_id, wanted or _HISTORY_PAGE_ROWS)
            in_window_rows = [
                r for r in (rows or [])
                if lower <= _row_field(r, "timestamp")
                and (upper is None or _row_field(r, "timestamp") <= upper)
            ]
            if not in_window_rows:
                return None
            ordered = sorted(
                in_window_rows,
                key=lambda r: (_row_field(r, "timestamp"), _row_field(r, "id")))
            if wanted and len(ordered) > wanted:
                ordered = ordered[-wanted:]
            a_ts, a_id = _row_field(
                ordered[-1], "timestamp"), _row_field(ordered[-1], "id")
            o_ts, o_id = _row_field(
                ordered[0], "timestamp"), _row_field(ordered[0], "id")
            available = len(ordered)
            window_total = len(in_window_rows)
        return {
            "sample_id": _history_sample_id(
                chat_id, a_ts, a_id, wanted,
                window_from=lower, window_to=upper or a_ts),
            "chat_id": int(chat_id),
            "anchor_ts": a_ts, "anchor_id": a_id,
            "oldest_ts": o_ts, "oldest_id": o_id,
            "requested": wanted,
            "available": max(1, available),
            "window_from": lower,
            "window_to": upper if upper is not None else a_ts,
            "window_total": max(available, window_total),
            "captured_wall": time.time(),
        }
    if wanted < 1:
        wanted = 1
    anchor_row = await db.get_recent_messages(chat_id, 1)
    if not anchor_row:
        return None
    newest = anchor_row[-1]
    a_ts, a_id = _row_field(newest, "timestamp"), _row_field(newest, "id")
    window = (a_ts, a_id, 0, 0)          # нижняя граница пока «весь чат»
    available = wanted
    o_ts, o_id = 0, 0
    try:
        # COUNT в окне «до якоря включительно» (метаданные, не тела).
        row = await _history_probe_row(
            db, f"SELECT COUNT(*) AS n FROM smart_messages WHERE {_HISTORY_WINDOW_SQL}",
            (chat_id, a_ts, a_ts, a_id, 0, 0, 0))
        in_window = _bound_int(row["n"] if row is not None else row, 0)
        if in_window <= 0:
            return None
        if in_window <= wanted:
            # Окно короче запроса: доступно ровно in_window (H7), нижний край
            # — фактическое самое старое сообщение окна.
            available = in_window
            row = await _history_probe_row(
                db,
                "SELECT id, timestamp FROM smart_messages WHERE "
                + _HISTORY_WINDOW_SQL + " ORDER BY timestamp ASC, id ASC LIMIT 1",
                (chat_id, a_ts, a_ts, a_id, 0, 0, 0))
            if row is None:
                return None
            o_ts, o_id = _bound_int(row["timestamp"]), _bound_int(row["id"])
        else:
            # N-я строка назад от якоря включительно (OFFSET wanted-1) —
            # второй точечный метаданный захват.
            row = await _history_probe_row(
                db,
                "SELECT id, timestamp FROM smart_messages WHERE "
                + _HISTORY_WINDOW_SQL + " ORDER BY timestamp DESC, id DESC "
                "LIMIT 1 OFFSET ?",
                (chat_id, a_ts, a_ts, a_id, 0, 0, 0, wanted - 1))
            if row is None:
                return None
            o_ts, o_id = _bound_int(row["timestamp"]), _bound_int(row["id"])
    except (TypeError, AttributeError):
        # Коннект недоступен (duck-typed фейк без aiosqlite): честный
        # fallback на существующий reader — окна ≤ wanted; прод-путь всегда
        # идёт через метаданные выше. Тела не сохраняются между вызовами.
        rows = await db.get_recent_messages(chat_id, wanted)
        if not rows:
            return None
        ordered = sorted(
            rows, key=lambda r: (_row_field(r, "timestamp"),
                                 _row_field(r, "id")))
        newest = ordered[-1]
        a_ts, a_id = _row_field(newest, "timestamp"), _row_field(newest, "id")
        oldest = ordered[0]
        o_ts, o_id = _row_field(oldest, "timestamp"), _row_field(oldest, "id")
        available = min(wanted, len(ordered))
    return {
        "sample_id": _history_sample_id(chat_id, a_ts, a_id, wanted),
        "chat_id": int(chat_id),
        "anchor_ts": a_ts, "anchor_id": a_id,
        "oldest_ts": o_ts, "oldest_id": o_id,
        "requested": wanted,
        "available": max(1, min(available, wanted)),
        "captured_wall": time.time(),
    }


# ── P0-CORRECTIVE HC-COV (2026-11-21): запрошенный ПЕРИОД ─────────────────
# Один разобранный период (duration/local_day/local_day_range) → один bound
# той же формы, что P0-HA. Грамматика — закрытый список маркеров, без тем и
# имён; она не «понимает» вопрос, а только выделяет сильную временную границу.
# Слабые/неоднозначные фразы → None (паритет); похожее на период, но не
# разобранное → kind="unresolved" (fail closed, без FTS).


@dataclasses.dataclass(frozen=True)
class HistoryWindowSpec:
    """Разобранная временная граница запроса (без I/O и без времени)."""

    kind: str                       # duration|local_day|local_day_range|unresolved
    amount: int = 0
    unit: str = ""                  # minutes|hours|days|weeks
    day_offset: int = 0             # 0 сегодня, -1 вчера, -2 позавчера
    from_hm: tuple[int, int] | None = None
    to_hm: tuple[int, int] | None = None
    date_from: tuple[int, int, int | None] | None = None
    date_to: tuple[int, int, int | None] | None = None
    raw: str = ""


_HISTORY_DAY_OFFSETS = {"сегодня": 0, "вчера": -1, "позавчера": -2}
_HISTORY_UNIT_SECONDS = {
    "minutes": 60,
    "hours": 3600,
    "days": 86400,
    "weeks": 7 * 86400,
}
_HISTORY_MONTHS = {
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма": 5, "июн": 6,
    "июл": 7, "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11,
    "декабр": 12,
}
_HISTORY_MONTH_RE = (
    r"(январ\w*|феврал\w*|март\w*|апрел\w*|ма[яй]|июн\w*|июл\w*|"
    r"август\w*|сентябр\w*|октябр\w*|ноябр\w*|декабр\w*)"
)
_HISTORY_DURATION_RE = re.compile(
    r"(?:последн\w*|в\s+последн\w*)\s+(?:(\d+)\s+)?"
    r"(минут\w*|час\w*|дн\w*|день|сут\w*|недел\w*)")
_HISTORY_AGO_RE = re.compile(
    r"(\d+)\s*(минут\w*|час\w*|дн\w*|день|сут\w*|недел\w*)\s+назад")
# P0-ACCEPT F1: одиночное число без цифры — «час назад», «минуту назад».
# Только единственное число: plural-формы («часов назад», «пару часов
# назад») сюда не попадают и остаются unresolved (количество не угадываем).
# Паттерн применяется к уже нормализованному тексту (lower, ё→е).
_HISTORY_BARE_AGO_RE = re.compile(
    r"\b(час|минуту|день|неделю|сутки)\s+назад\b")
_HISTORY_ZA_RE = re.compile(
    r"(?<!последн)\bза\s+(\d+)\s*(минут\w*|час\w*|дн\w*|день|сут\w*|"
    r"недел\w*)\b(?!\s+до\b)")
_HISTORY_HALF_HOUR_RE = re.compile(
    r"(?:последн\w*|за)\s+полчас\w*|полчас\w*\s+назад")
_HISTORY_DAY_AGO_RE = re.compile(
    r"(?:последние\s+)?сутки\s+назад|(?:последние|за)\s+сутки")
_HISTORY_DAY_RE = re.compile(
    r"(сегодня|вчера|позавчера)(?:\s+с\s+(\d{1,2})(?::(\d{2}))?\s*"
    r"(?:до|по)\s+(\d{1,2})(?::(\d{2}))?)?")
_HISTORY_DATE_RANGE_RE = re.compile(
    r"с\s+(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\s+(?:по|до)\s+"
    r"(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?")
_HISTORY_MONTH_RANGE_RE = re.compile(
    r"с\s+(\d{1,2})\s+" + _HISTORY_MONTH_RE +
    r"(?:\s+(\d{4}))?\s+(?:по|до)\s+(\d{1,2})\s+" + _HISTORY_MONTH_RE +
    r"(?:\s+(\d{4}))?")
_HISTORY_SAME_MONTH_RE = re.compile(
    r"с\s+(\d{1,2})\s+(?:по|до)\s+(\d{1,2})\s+" + _HISTORY_MONTH_RE +
    r"(?:\s+(\d{4}))?")
_HISTORY_UNRESOLVED_RES = (
    re.compile(r"последн\w*\s+\d+"),
    re.compile(r"(?:минут|час|дн|недел|месяц|год|лет)\w*\s+назад"),
    re.compile(r"(?:сегодня|вчера|позавчера)\s+с\s+\d"),
    re.compile(r"с\s+\d{1,2}[./]\d{1,2}"),
    re.compile(r"с\s+\d{1,2}\s+" + _HISTORY_MONTH_RE),
    re.compile(r"за\s+\d+\s+(?:месяц|год|лет)\w*"),
)


def _history_normalize_text(text) -> str:
    """Нижний регистр, ё→е, единые пробелы; без изменения смысла."""
    value = str(text or "").lower().replace("ё", "е")
    value = re.sub(r"[\u00a0\u202f]", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _history_unit(word: str) -> str:
    word = str(word or "").lower()
    if word.startswith("минут"):
        return "minutes"
    if word.startswith("час"):
        return "hours"
    if word.startswith(("дн", "день", "сут")):
        return "days"
    if word.startswith("недел"):
        return "weeks"
    return ""


def _history_clock_hm(hour, minute) -> tuple[int, int] | None:
    try:
        hh, mm = int(hour), int(minute or 0)
    except (TypeError, ValueError):
        return None
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    return hh, mm


def _history_month_number(word: str) -> int:
    value = str(word or "").lower().replace("ё", "е")
    for stem, number in _HISTORY_MONTHS.items():
        if value.startswith(stem):
            return number
    return 0


def _history_year(value) -> int | None:
    if value in (None, ""):
        return None
    try:
        year = int(value)
    except (TypeError, ValueError):
        return None
    if 0 <= year < 100:
        year += 2000
    return year


def extract_history_window(text: str) -> HistoryWindowSpec | None:
    """Чистая функция: сильная временная граница запроса или None.

    Closed-грамматика (§2.2 архконтракта): duration с маркером
    «последн/назад/за», local_day «сегодня/вчера/позавчера [с HH до HH]»,
    local_day_range «с DD.MM[.YYYY] по DD.MM[.YYYY]» / «с DD <месяц>».
    Голое «10 часов» без маркера — None. Похожее на период, но не
    разобранное — unresolved (не повод молча уходить в FTS)."""
    value = _history_normalize_text(text)
    if not value:
        return None
    raw = ""
    match = _HISTORY_HALF_HOUR_RE.search(value)
    if match:
        return HistoryWindowSpec("duration", amount=30, unit="minutes",
                                 raw=match.group(0))
    match = _HISTORY_DAY_AGO_RE.search(value)
    if match:
        return HistoryWindowSpec("duration", amount=1, unit="days",
                                 raw=match.group(0))
    # P0-ACCEPT F1: «час/минуту/день/неделю/сутки назад» — ровно 1 единица
    # (единственное число). Numeric-формы ниже не затрагиваются: «30 минут
    # назад» = 30, «за 3 дня» = 3; plural без цифры остаётся unresolved.
    match = _HISTORY_BARE_AGO_RE.search(value)
    if match:
        unit = _history_unit(match.group(1))
        if unit:
            return HistoryWindowSpec("duration", amount=1, unit=unit,
                                     raw=match.group(0))
    for pattern in (_HISTORY_DURATION_RE, _HISTORY_AGO_RE, _HISTORY_ZA_RE):
        match = pattern.search(value)
        if not match:
            continue
        groups = match.groups()
        if pattern is _HISTORY_DURATION_RE:
            amount_raw, unit_raw = groups[0], groups[1]
            amount = int(amount_raw) if amount_raw else 1
        else:
            amount_raw, unit_raw = groups[0], groups[1]
            amount = int(amount_raw)
        unit = _history_unit(unit_raw)
        if amount >= 1 and unit:
            return HistoryWindowSpec("duration", amount=amount, unit=unit,
                                     raw=match.group(0))
    match = _HISTORY_DAY_RE.search(value)
    if match:
        day_word = match.group(1)
        from_hm = _history_clock_hm(match.group(2), match.group(3)) \
            if match.group(2) else None
        to_hm = _history_clock_hm(match.group(4), match.group(5)) \
            if match.group(4) else None
        if (match.group(2) and from_hm is None) \
                or (match.group(4) and to_hm is None):
            return HistoryWindowSpec("unresolved", raw=match.group(0))
        return HistoryWindowSpec(
            "local_day", day_offset=_HISTORY_DAY_OFFSETS[day_word],
            from_hm=from_hm, to_hm=to_hm, raw=match.group(0))
    date_match = _HISTORY_DATE_RANGE_RE.search(value)
    month_match = _HISTORY_MONTH_RANGE_RE.search(value)
    match = date_match or month_match
    if match:
        groups = match.groups()
        if date_match is match:
            d1, m1, y1, d2, m2, y2 = groups
            date_from = (int(d1), int(m1), _history_year(y1))
            date_to = (int(d2), int(m2), _history_year(y2))
        else:
            d1, mon1, y1, d2, mon2, y2 = groups
            date_from = (int(d1), _history_month_number(mon1),
                         _history_year(y1))
            date_to = (int(d2), _history_month_number(mon2), _history_year(y2))
        if 1 <= date_from[1] <= 12 and 1 <= date_to[1] <= 12:
            return HistoryWindowSpec("local_day_range", date_from=date_from,
                                     date_to=date_to, raw=match.group(0))
    match = _HISTORY_SAME_MONTH_RE.search(value)
    if match:
        d1, d2, mon, year = match.groups()
        month = _history_month_number(mon)
        if month:
            return HistoryWindowSpec(
                "local_day_range",
                date_from=(int(d1), month, _history_year(year)),
                date_to=(int(d2), month, _history_year(year)),
                raw=match.group(0))
    for pattern in _HISTORY_UNRESOLVED_RES:
        match = pattern.search(value)
        if not match:
            continue
        tail = value[match.start():match.end() + 32]
        if re.search(r"\d+\s*(сообщени|messages|реплик)", tail):
            # «последние 400 сообщений» — количественная выборка, не период.
            continue
        return HistoryWindowSpec("unresolved", raw=match.group(0))
    return None


_HISTORY_INTENT_RES = (
    re.compile(r"\bчто\s+(?:было|происход\w*|случил\w*|произош\w*|"
               r"обсуд\w*|писал\w*|говорил\w*|делал\w*)"),
    re.compile(r"\bкто\s+(?:был|были|писал\w*|говорил\w*|срал\w*|"
               r"спор\w*|обсуд\w*)"),
    re.compile(r"\bсколько\s+(?:сообщени|сообщений|реплик|раз)\w*"),
    re.compile(r"\b(?:обсуждал\w*|срал\w*|спор\w*|перепис\w*|писал\w*|"
               r"говорил\w*)"),
    re.compile(r"\b(?:саммари|summary|проанализ\w*|анализ\w*|разбор\w*|"
               r"хронолог\w*|истори\w*|статистик\w*)"),
)
_HISTORY_ZA_DAY_RE = re.compile(r"\bза\s+(?:сегодня|вчера|позавчера)\b")
_HISTORY_EXPLICIT_ZA_RE = re.compile(r"\bза\s+\d+")


def is_history_period_request(text, spec: HistoryWindowSpec | None) -> bool:
    """Turn-level gate: temporal word alone is NOT a history request.

    F3: «как дела сегодня?» — current-state, не период. Сильная граница
    принимается только при history-маркере («что было/происходило/…»,
    «сколько сообщений», «саммари», «обсуждали»…), явном «за сегодня/
    вчера/позавчера», явном «за N <unit>» или «последние …». Явный
    интервал дат (`local_day_range`) — сам по себе запрошенный период.
    None/чужой spec → False. Никогда не бросает."""
    if not isinstance(spec, HistoryWindowSpec):
        return False
    value = _history_normalize_text(text)
    if not value:
        return False
    if any(pattern.search(value) for pattern in _HISTORY_INTENT_RES):
        return True
    if spec.kind == "local_day_range":
        return True
    if spec.kind == "local_day":
        return bool(_HISTORY_ZA_DAY_RE.search(value))
    if spec.kind in ("duration", "unresolved"):
        return bool(re.search(r"\bпоследн", value)
                    or _HISTORY_EXPLICIT_ZA_RE.search(value))
    return False


def is_history_intent(text) -> bool:
    """Turn is a chat-history/recap/statistics request (existing markers).

    Uses the SAME closed marker set as :func:`is_history_period_request`
    (``_HISTORY_INTENT_RES``); it is not a new filter. Unlike the period gate
    it does NOT require an explicit time boundary: «подробная хронология» or
    «что обсуждали чаще всего» are history requests over the available span,
    so the caller may capture that span for the existing history/count tools.
    Never raises."""
    value = _history_normalize_text(text)
    if not value:
        return False
    return any(pattern.search(value) for pattern in _HISTORY_INTENT_RES)


def _history_zone(timezone_name):
    """IANA-зона резолва; неизвестная/пустая → явный UTC (не серверная)."""
    try:
        return zoneinfo.ZoneInfo(str(timezone_name or "UTC"))
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, FileNotFoundError,
            KeyError, OSError):
        return datetime.timezone.utc


def _local_epoch(day, hour: int, minute: int, tz) -> int:
    """Локальные (date, HH:MM) → epoch. Делегирует ЕДИНСТВЕННОМУ владельцу
    календарной математики ChatClock (UR-25/25.4): gap → первый валидный
    instant вперёд, fold → fold=0. Сигнатура прежняя (вызывающие/тесты
    `test_p0_hc_coverage` не меняются); поведение обязано совпадать."""
    from services import chat_clock as _cclock
    instant = _cclock.local_wall_to_utc(
        tz, day=day, hour=hour, minute=minute)
    return int(instant.utc.timestamp())


def _history_date(value, *, year: int) -> datetime.date | None:
    try:
        return datetime.date(int(year), int(value[1]), int(value[0]))
    except (TypeError, ValueError, IndexError):
        return None


def resolve_history_window_at(spec: HistoryWindowSpec, *, as_of: int,
                              timezone: str = "UTC") -> dict:
    """Резолв spec в epoch-границы. Чистая функция календаря: одна IANA-зона,
    локальная полночь/DST, без `time.time()` и серверной зоны."""
    as_of = int(as_of)
    if not isinstance(spec, HistoryWindowSpec):
        return {"from": 0, "to": 0, "as_of": as_of, "clamped": 0,
                "reason": "window_invalid"}
    if spec.kind == "duration":
        seconds = _HISTORY_UNIT_SECONDS.get(spec.unit, 0) * int(spec.amount)
        if seconds < 1:
            return {"from": 0, "to": 0, "as_of": as_of, "clamped": 0,
                    "reason": "window_invalid"}
        return {"from": max(0, as_of - seconds), "to": as_of,
                "as_of": as_of, "clamped": 0, "reason": ""}
    tz = _history_zone(timezone)
    try:
        local_now = datetime.datetime.fromtimestamp(as_of, tz)
    except (OverflowError, OSError, ValueError):
        return {"from": 0, "to": 0, "as_of": as_of, "clamped": 0,
                "reason": "window_invalid"}
    if spec.kind == "local_day":
        target = local_now.date() + datetime.timedelta(days=spec.day_offset)
        if spec.from_hm or spec.to_hm:
            fh, fm = spec.from_hm or (0, 0)
            th, tm = spec.to_hm or (23, 59)
            start = _local_epoch(target, fh, fm, tz)
            end = _local_epoch(target, th, tm, tz)
            if end <= start:
                end = _local_epoch(target + datetime.timedelta(days=1),
                                   th, tm, tz)
        else:
            start = _local_epoch(target, 0, 0, tz)
            end = _local_epoch(target + datetime.timedelta(days=1),
                               0, 0, tz) - 1
    elif spec.kind == "local_day_range":
        if not spec.date_from or not spec.date_to:
            return {"from": 0, "to": 0, "as_of": as_of, "clamped": 0,
                    "reason": "window_unresolved"}
        year_from = spec.date_from[2] or local_now.year
        year_to = spec.date_to[2] or year_from
        start_day = _history_date(spec.date_from, year=year_from)
        end_day = _history_date(spec.date_to, year=year_to)
        if start_day is None or end_day is None:
            return {"from": 0, "to": 0, "as_of": as_of, "clamped": 0,
                    "reason": "window_invalid"}
        if end_day < start_day:
            end_day = _history_date(spec.date_to, year=end_day.year + 1)
            if end_day is None:
                return {"from": 0, "to": 0, "as_of": as_of, "clamped": 0,
                        "reason": "window_invalid"}
        if spec.date_from[2] is None and spec.date_to[2] is None \
                and start_day > local_now.date():
            start_day = _history_date(spec.date_from, year=year_from - 1)
            end_day = _history_date(spec.date_to, year=year_to - 1)
            if start_day is None or end_day is None:
                return {"from": 0, "to": 0, "as_of": as_of, "clamped": 0,
                        "reason": "window_invalid"}
            if end_day < start_day:
                end_day = _history_date(spec.date_to, year=end_day.year + 1)
                if end_day is None:
                    return {"from": 0, "to": 0, "as_of": as_of, "clamped": 0,
                            "reason": "window_invalid"}
        start = _local_epoch(start_day, 0, 0, tz)
        # Включительно до последней секунды локальных суток (23:59:59).
        end = _local_epoch(end_day, 23, 59, tz) + 59
    else:
        return {"from": 0, "to": 0, "as_of": as_of, "clamped": 0,
                "reason": "window_unresolved"}
    clamped = 1 if end > as_of else 0
    end = min(end, as_of)
    return {"from": int(start), "to": int(end), "as_of": as_of,
            "clamped": clamped, "reason": ""}


def _history_range_sample_id(chat_id: int, time_from: int, time_to: int,
                             as_of: int) -> str:
    """Стабильный id диапазона: ``hs_`` + 12 hex от
    sha256(chat_id|time_range|from|to|as_of). Формат/длина прежние."""
    material = (f"{int(chat_id)}|time_range|{int(time_from)}|"
                f"{int(time_to)}|{int(as_of)}")
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()
    return f"hs_{digest[:12]}"


def _empty_history_range_bound(chat_id: int, time_from: int, time_to: int,
                               as_of: int, *, clamped: int = 0,
                               reason: str = "range_empty",
                               status: str = "empty") -> dict:
    """Пустой/непрочитанный диапазон — та же форма bound, но без выдачи
    cursor: available=0, requested=0, anchor=0, oldest=from."""
    return {
        "sample_id": _history_range_sample_id(
            chat_id, time_from, time_to, as_of),
        "chat_id": int(chat_id),
        "anchor_ts": 0, "anchor_id": 0,
        "oldest_ts": int(time_from), "oldest_id": 0,
        "requested": 0, "available": 0,
        "window_kind": "time_range",
        "window_from": int(time_from), "window_to": int(time_to),
        "as_of": int(as_of), "clamped": 1 if clamped else 0,
        "range_status": str(status or "empty"),
        "reason": str(reason or "range_empty"),
        "window_total": 0,
        "captured_wall": time.time(),
    }


async def _history_read_full_window(db, chat_id: int, lower: int, upper: int):
    """Полное окно `[lower..upper]` существующим reader'ом, постранично.

    Fallback только для duck-typed БД без aiosqlite-коннекта (прод-путь —
    точечный SQL выше). Читает ВПЕРЁД по ASC с keyset-продолжением
    (`after`), пока reader не исчерпается: никакого `10000`/иного счётного
    потолка, одна страница — не весь объём. Если reader не поддерживает
    документированные `anchor`/`after`, возвращает `None` — частичную
    выборку за полное покрытие не выдаём. Возвращает ASC-список строк или
    `None`; `CancelledError` пробрасывается."""
    page_size = _HISTORY_PAGE_ROWS
    anchor = (int(upper), _HISTORY_MAX_ROW_ID, int(lower), 0)
    out: list = []
    after = None
    while True:
        try:
            page = await db.get_recent_messages(
                int(chat_id), page_size, anchor=anchor, after=after)
        except asyncio.CancelledError:
            raise
        except TypeError:
            return None
        except Exception:
            return None
        page = list(page or ())
        if not page:
            break
        out.extend(page)
        if len(page) < page_size:
            break
        last = page[-1]
        after = (_row_field(last, "timestamp"), _row_field(last, "id"))
    return out


async def capture_history_range(db, chat_id: int, time_from: int, time_to: int,
                                *, as_of: int, clamped: int = 0) -> dict:
    """Захват диапазона [time_from, time_to] существующими метаданными.

    Якорь — реальная самая новая строка ``<= time_to``; нижний край — реальная
    самая старая строка ``>= time_from``; ``available`` — COUNT строк между
    ними. Пустой диапазон — честный bound (available=0, reason=range_empty),
    не None и не ошибка. Тела не читаются; страницы — существующий reader."""
    if db is None or not hasattr(db, "get_recent_messages"):
        raise RuntimeError("db недоступен")
    lower, upper = int(time_from), int(time_to)
    as_of = int(as_of)
    if lower > upper:
        return _empty_history_range_bound(
            chat_id, lower, upper, as_of, clamped=clamped)
    fallback_rows = None
    try:
        row = await _history_probe_row(
            db,
            "SELECT id, timestamp FROM smart_messages WHERE chat_id = ? "
            "AND timestamp <= ? ORDER BY timestamp DESC, id DESC LIMIT 1",
            (int(chat_id), upper))
        if row is None:
            return _empty_history_range_bound(
                chat_id, lower, upper, as_of, clamped=clamped)
        a_ts, a_id = _bound_int(row["timestamp"]), _bound_int(row["id"])
        if a_ts < lower:
            return _empty_history_range_bound(
                chat_id, lower, upper, as_of, clamped=clamped)
        count_row = await _history_probe_row(
            db, _HISTORY_COUNT_IN_WINDOW_SQL,
            (int(chat_id), a_ts, a_ts, a_id, lower))
        available = _bound_int(
            count_row["n"] if count_row is not None else count_row, 0)
        if available <= 0:
            return _empty_history_range_bound(
                chat_id, lower, upper, as_of, clamped=clamped)
        oldest_row = await _history_probe_row(
            db,
            "SELECT id, timestamp FROM smart_messages WHERE "
            "chat_id = ? AND (timestamp < ? OR (timestamp = ? AND id <= ?)) "
            "AND timestamp >= ? ORDER BY timestamp ASC, id ASC LIMIT 1",
            (int(chat_id), a_ts, a_ts, a_id, lower))
        if oldest_row is None:
            return _empty_history_range_bound(
                chat_id, lower, upper, as_of, clamped=clamped)
        o_ts, o_id = _bound_int(oldest_row["timestamp"]), \
            _bound_int(oldest_row["id"])
    except (TypeError, AttributeError):
        # Duck-typed БД без aiosqlite-коннекта: читаем ВСЁ окно существующим
        # reader'ом постранично (keyset `after`), без счётного потолка. Ранее
        # здесь стоял `get_recent_messages(chat_id, 10000)`: на окне >10000
        # сообщений `available` и дневные суммы занижались. Если reader не
        # умеет продолжение, честно отказываем, а не выдаём часть за полное.
        ordered = await _history_read_full_window(db, chat_id, lower, upper)
        if ordered is None:
            raise RuntimeError("history reader cannot paginate full window")
        in_window = [
            r for r in ordered
            if lower <= _row_field(r, "timestamp") <= upper
        ]
        if not in_window:
            return _empty_history_range_bound(
                chat_id, lower, upper, as_of, clamped=clamped)
        a_ts, a_id = _row_field(in_window[-1], "timestamp"), \
            _row_field(in_window[-1], "id")
        o_ts, o_id = _row_field(in_window[0], "timestamp"), \
            _row_field(in_window[0], "id")
        available = len(in_window)
        fallback_rows = in_window
    # Точные счётчики по дням — по ПОЛНОМУ диапазону, независимо от того,
    # сколько строк попадёт в одну страницу инструмента. Считаем только для
    # явно ограниченного нижнего края (lower > 0): запрос «весь доступный
    # период» не запрашивает разбивку по каждому дню всей истории, а его
    # общий объём уже несёт window_total.
    day_counts = None
    if lower > 0:
        day_counts = await _history_count_by_day_in_window(
            db, chat_id, lower, a_ts, a_id)
        if day_counts is None:
            # SQL-коннекта нет: тот же агрегат по УЖЕ прочитанному полному
            # окну (без второго чтения и без второго счётного потолка).
            rows_for_days = fallback_rows
            if rows_for_days is None:
                rows_for_days = await _history_read_full_window(
                    db, chat_id, lower, upper)
            if rows_for_days is not None:
                buckets: dict[str, int] = {}
                for _row in rows_for_days:
                    _ts = _row_field(_row, "timestamp")
                    if lower <= _ts <= upper:
                        _day = datetime.datetime.fromtimestamp(
                            _ts, datetime.timezone.utc).strftime("%Y-%m-%d")
                        buckets[_day] = buckets.get(_day, 0) + 1
                day_counts = [[day, buckets[day]] for day in sorted(buckets)]
    bound = {
        "sample_id": _history_range_sample_id(
            chat_id, lower, upper, as_of),
        "chat_id": int(chat_id),
        "anchor_ts": int(a_ts), "anchor_id": int(a_id),
        "oldest_ts": int(o_ts), "oldest_id": int(o_id),
        "requested": int(available), "available": int(available),
        "window_kind": "time_range",
        "window_from": lower, "window_to": upper,
        "as_of": as_of, "clamped": 1 if clamped else 0,
        "range_status": "ok", "reason": "",
        "window_total": int(available),
        "captured_wall": time.time(),
    }
    if day_counts:
        bound["day_counts"] = day_counts
        bound["day_counts_source"] = "sql_full_range"
    return bound


async def _history_count_in_window(db, bound: dict, up_to: tuple | None,
                                   after: tuple | None = None):
    """COUNT строк окна выборки (метаданные). ``up_to=(ts, id)`` — только
    строки не позже точки; ``after=(ts, id)`` — только строки строго после
    точки (выжившие остатки для H14). Коннект недоступен → None."""
    params: list = [int(bound["chat_id"]), _bound_int(bound["anchor_ts"]),
                    _bound_int(bound["anchor_ts"]), _bound_int(bound["anchor_id"]),
                    _bound_int(bound["oldest_ts"]), _bound_int(bound["oldest_ts"]),
                    _bound_int(bound["oldest_id"])]
    sql = f"SELECT COUNT(*) AS n FROM smart_messages WHERE {_HISTORY_WINDOW_SQL}"
    if up_to is not None:
        sql += " AND (timestamp < ? OR (timestamp = ? AND id <= ?))"
        params.extend([up_to[0], up_to[0], up_to[1]])
    if after is not None:
        sql += " AND (timestamp > ? OR (timestamp = ? AND id > ?))"
        params.extend([after[0], after[0], after[1]])
    try:
        row = await _history_probe_row(db, sql, tuple(params))
    except (TypeError, AttributeError):
        return None
    if row is None:
        return None
    return _bound_int(row["n"] if row is not None else row, 0)


async def _history_anchor_exists(db, fields: dict) -> bool:
    """Проверка «якорь выборки ещё в БД» (устойчивая идентичность строки —
    пара timestamp+id, не только timestamp). Коннект недоступен → None
    (проверка невозможна — не блокируем; прод-путь проверяет всегда)."""
    try:
        row = await _history_probe_row(
            db,
            "SELECT id FROM smart_messages WHERE chat_id = ? AND id = ? "
            "AND timestamp = ? LIMIT 1",
            (int(fields["chat_id"]), int(fields["anchor_id"]),
             int(fields["anchor_ts"])))
    except (TypeError, AttributeError):
        return True
    return row is not None


_HISTORY_NUM_RE = re.compile(r"\d[\d \u00A0,]*\d|\d")
_HISTORY_UNIT_RE = re.compile(r"(сообщени|messages|реплик)", re.IGNORECASE)
_HISTORY_RECENT_RE = re.compile(r"(последн|last|недавн)", re.IGNORECASE)


def extract_history_depth(text: str) -> int | None:
    """Чистая функция (архконтракт §1): целое N ≥ 1 (допускается разделитель
    тысяч «2 000» / «2,000») в окне ~40 символов от единицы счёта
    («сообщени»/«messages»/«реплик») И от маркера недавности
    («последн»/«last»/«недавн»). Нет числа/единицы/недавности → None (путь B
    / дефолт, как сейчас). Числа 400 и 2000 не особые; список тем пуст."""
    value = str(text or "")
    if not value:
        return None
    lowered = value.lower()
    for match in _HISTORY_NUM_RE.finditer(lowered):
        digits = re.sub(r"[ \u00A0,]", "", match.group())
        if not digits.isdigit():
            continue
        start, end = match.span()
        window = lowered[max(0, start - 40):end + 40]
        if _HISTORY_UNIT_RE.search(window) and _HISTORY_RECENT_RE.search(window):
            number = int(digits)
            if number >= 1:
                return number
    return None


def parse_history_sample(text: str) -> dict | None:
    """Парсер головы ``@@HISTORY_SAMPLE v1 … @@END_HEADER`` (архконтракт §1).
    Блока нет (старый результат / путь B / ошибка) → None. Числовые поля —
    int, остальные — строки. Текст сообщений в блок не входит."""
    value = str(text or "")
    start = value.find(_HISTORY_SAMPLE_HEADER)
    if start < 0:
        return None
    end = value.find(_HISTORY_HEADER_END, start)
    if end < 0:
        return None
    fields: dict = {"raw_header": value[start:end + len(_HISTORY_HEADER_END)]}
    for line in value[start + len(_HISTORY_SAMPLE_HEADER):end].splitlines():
        line = line.strip()
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip()
        if key in ("requested", "available", "processed", "remaining",
                   "has_next", "incomplete", "window_from", "window_to",
                   "window_total", "matched", "truncated", "as_of",
                   "clamped", "lines", "skipped"):
            try:
                fields[key] = int(val)
            except (TypeError, ValueError):
                fields[key] = val
        else:
            fields[key] = val
    return fields


# ── структурная обрезка результата (§4.4 Preserve, limits-audit.md №3) ─────


@dataclasses.dataclass(frozen=True)
class Truncation:
    """Наблюдаемый конверт обрезки: `effective_limit/source/used/truncated/
    why/retrievable_remainder` (контракт замера §8).

    ``retrievable_remainder`` — число символов/кандидатов, которые можно
    догрузить существующим инструментом (не «потеряно навсегда»)."""

    text: str = ""
    effective_limit: int = 0
    source: str = ""
    used: int = 0
    total: int = 0
    truncated: bool = False
    why: str = ""
    retrievable_remainder: int = 0
    unit: str = "chars"
    candidates_total: int = 0
    candidates_kept: int = 0

    def as_event_fields(self) -> dict:
        return {
            "effective_limit": int(self.effective_limit),
            "limit_source": self.source,
            "used": int(self.used),
            "total": int(self.total),
            "truncated": bool(self.truncated),
            "why": self.why,
            "retrievable_remainder": int(self.retrievable_remainder),
            "unit": self.unit,
            "candidates_total": int(self.candidates_total),
            "candidates_kept": int(self.candidates_kept),
        }


def _truncate(text: str, limit: int) -> str:
    """Обрезка результата до лимита символов БЕЗ разрыва URL/JSON.

    Было: ``text[:limit].rstrip() + "…"`` — рвало ссылку/JSON/пару
    claim→source (limits-audit.md №3). Теперь: граница слова/токена
    (`web_content_extractor.clip_at_boundary`), валидный JSON не режется
    вовсе (структурную обрезку делает владелец схемы, например
    ``_dig_json_payload``); маркер ``…`` сохранён (tool_result отличает
    усечённый конверт по нему)."""
    body = str(text or "")
    try:
        boundary = int(limit)
    except (TypeError, ValueError):
        return body
    if boundary <= 0 or len(body) <= boundary:
        return body
    stripped = body.lstrip()
    if stripped.startswith(("{", "[")):
        try:
            json.loads(body)
            return body
        except Exception:
            pass
    return clip_at_boundary(body, boundary).rstrip() + "…"


def _fit_social_payload(payload: dict, limit: int,
                        *, source: str = "window") -> tuple[dict, "Truncation"]:
    """LP-12-B: уложить JSON социального результата в окно evidence.

    Структура (platform/url/id/даты/границы) не режется; только тексты
    публикаций укорачиваются, чтобы не разорвать JSON. Наблюдаемый конверт —
    существующий :class:`Truncation` (тот же журнал `evidence_limits`)."""
    original = dict(payload or {})
    raw = json.dumps(original, ensure_ascii=False)
    total = len(raw)
    try:
        boundary = int(limit)
    except (TypeError, ValueError):
        boundary = 0
    if boundary <= 0 or total <= boundary:
        return original, Truncation(
            text=raw, effective_limit=max(0, boundary), source=source,
            used=total, total=total, truncated=False, unit="chars")
    fitted = copy.deepcopy(original)
    batch = fitted.get("batch")
    hits = batch.get("hits") if isinstance(batch, dict) else None
    texts: list[dict] = []
    if isinstance(hits, list):
        texts = [hit for hit in hits if isinstance(hit, dict)
                 and isinstance(hit.get("text"), str) and hit.get("text")]
    fixed = total - sum(len(hit["text"]) for hit in texts)
    budget = max(0, boundary - fixed)
    per_text = budget // len(texts) if texts else 0
    for hit in texts:
        text = hit["text"]
        hit["text"] = text[:per_text].rstrip() if per_text > 0 else ""
    fitted_raw = json.dumps(fitted, ensure_ascii=False)
    used = len(fitted_raw)
    return fitted, Truncation(
        text=fitted_raw, effective_limit=boundary, source=source,
        used=used, total=total, truncated=True,
        why="social_payload_chars", retrievable_remainder=max(0, total - used),
        unit="chars", candidates_total=len(texts), candidates_kept=len(texts))


def _parse_hit_blocks(text: str) -> list[dict]:
    """Разобрать выдачу поиска на кандидатов:
    ``{title, snippet, url[, published_at]}``.

    Формат `SearchAggregator._format_hits`: блоки через ``\\n\\n``, внутри
    ``title\\nsnippet\\n[дата публикации: YYYY-MM-DD\\n]url``. Строка даты
    вынимается в ОТДЕЛЬНОЕ поле: иначе она попадала бы в сниппет и её срезало
    бы сжатие сниппета (дата молча пропадала бы из выдачи). Незнакомый
    формат → пустой список (тогда работает обычная текстовая обрезка)."""
    blocks: list[dict] = []
    for chunk in str(text or "").split("\n\n"):
        lines = [line for line in chunk.splitlines() if line.strip()]
        if not lines:
            continue
        published_at = ""
        kept: list[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped.lower().startswith(_SEARCH_PUBLISHED_LABEL):
                if not published_at:
                    published_at = normalise_publication_date(
                        stripped[len(_SEARCH_PUBLISHED_LABEL):])
                # Метка — метаданные источника, а не текст: в сниппет не идёт.
                # Кривое значение отбрасывается (дата остаётся пустой, а не
                # «правдоподобной»).
                continue
            kept.append(line)
        lines = kept
        if not lines:
            continue
        url = ""
        if lines and re.match(r"^https?://", lines[-1].strip()):
            url = lines[-1].strip()
            lines = lines[:-1]
        title = lines[0].strip() if lines else ""
        snippet = " ".join(line.strip() for line in lines[1:]).strip()
        if not url and not title:
            continue
        block = {"title": title, "snippet": snippet, "url": url}
        if published_at:
            block["published_at"] = published_at
        blocks.append(block)
    return blocks


def _render_hit_blocks(blocks: list[dict]) -> str:
    """Собрать кандидатов обратно в формат выдачи (без потери URL и даты)."""
    parts: list[str] = []
    for block in blocks:
        lines = [str(block.get("title") or "")]
        snippet = str(block.get("snippet") or "").strip()
        if snippet:
            lines.append(snippet)
        published = normalise_publication_date(block.get("published_at"))
        if published:
            lines.append(f"{_SEARCH_PUBLISHED_LABEL} {published}")
        url = str(block.get("url") or "").strip()
        if url:
            lines.append(url)
        parts.append("\n".join(line for line in lines if line))
    return "\n\n".join(part for part in parts if part)


def _compact_search_candidates(text: str, limit: int, *,
                               source: str = "", stage: str = "retrieve"
                               ) -> Truncation:
    """Сжать выдачу поиска, НЕ теряя ни одного URL (сценарий 36).

    Выдача поиска — индекс кандидатов (§4.3). Прежний слепой срез 4000
    выкидывал URL, оказавшийся после 4k (сценарий 36): релевантный источник
    становился недостижим для `fetch_article`. Здесь:
      1) если всё влезает — без изменений;
      2) иначе сначала сокращаются СНИППЕТЫ (все URL и заголовки остаются);
      3) если даже `title+url` не влезают — оставшиеся кандидаты уходят
         списком URL, а их число попадает в ``retrievable_remainder``.
    Никогда не режет внутри URL/JSON."""
    body = str(text or "")
    total = len(body)
    try:
        cap = int(limit)
    except (TypeError, ValueError):
        cap = 0
    if cap <= 0 or total <= cap:
        blocks_all = _parse_hit_blocks(body)
        return Truncation(text=body, effective_limit=cap, source=source,
                          used=total, total=total, truncated=False,
                          unit="blocks",
                          candidates_total=len(blocks_all),
                          candidates_kept=len(blocks_all))
    blocks = _parse_hit_blocks(body)
    if not blocks:
        cut = clip_at_boundary(body, cap)
        return Truncation(text=cut + "…", effective_limit=cap, source=source,
                          used=len(cut), total=total, truncated=True,
                          why="over_window_single_block",
                          retrievable_remainder=max(0, total - len(cut)),
                          unit="chars")
    total_candidates = len(blocks)
    # 1) Урезать сниппеты, сохранив каждый title+url (+дату публикации: это
    #    метаданные источника, а не текст, сжимать её нельзя).
    skeleton = [{"title": b["title"], "snippet": "", "url": b["url"],
                 "published_at": b.get("published_at", "")}
                for b in blocks]
    skeleton_len = len(_render_hit_blocks(skeleton))
    if skeleton_len <= cap:
        allowance = cap - skeleton_len
        snippet_lengths = [len(b["snippet"]) for b in blocks]
        raw_total = sum(snippet_lengths)
        scaled: list[dict] = []
        for block in blocks:
            length = len(block["snippet"])
            if not length:
                scaled.append(block)
                continue
            share = int(allowance * (length / raw_total)) if raw_total else 0
            if share < 40:
                # Сниппет без полезной информации не несём: URL и дата остаются.
                scaled.append({"title": block["title"], "snippet": "",
                               "url": block["url"],
                               "published_at": block.get("published_at", "")})
                continue
            scaled.append({
                "title": block["title"],
                "snippet": clip_at_boundary(block["snippet"], share),
                "url": block["url"],
                "published_at": block.get("published_at", "")})
        compacted = _render_hit_blocks(scaled)
        while len(compacted) > cap and any(b["snippet"] for b in scaled):
            # добор переполнения: самый длинный сниппет урезаем первым
            idx = max(range(len(scaled)),
                      key=lambda k: len(scaled[k]["snippet"]))
            snippet = scaled[idx]["snippet"]
            if not snippet:
                break
            over = len(compacted) - cap
            scaled[idx]["snippet"] = clip_at_boundary(
                snippet, max(0, len(snippet) - over - 8))
            compacted = _render_hit_blocks(scaled)
        kept_all = sum(1 for block in scaled if block["url"])
        # Маркер частичности (tool_result отличает усечённый конверт по «…»);
        # это не потеря URL: индекс кандидатов полон, сокращены только сниппеты.
        compacted = compacted.rstrip() + "\n…"
        return Truncation(
            text=compacted, effective_limit=cap, source=source,
            used=len(compacted), total=total, truncated=True,
            why="over_window_snippets_compacted",
            retrievable_remainder=max(0, total - len(compacted)),
            unit="blocks", candidates_total=total_candidates,
            candidates_kept=kept_all)
    # 2) Даже title+url не влезают: полные первые K + список URL остальных.
    kept: list[dict] = []
    tail_urls: list[str] = []
    used = 0
    for block in blocks:
        piece = _render_hit_blocks([block])
        addition = len(piece) + (2 if kept else 0)
        if used + addition <= cap:
            kept.append(block)
            used += addition
        elif block["url"]:
            tail_urls.append(block["url"])
    urls_only = "\n".join(tail_urls)
    if tail_urls:
        header = f"…ещё {len(tail_urls)} кандидатов (только ссылки):"
        room = max(0, cap - used - len(header) - 2)
        urls_text = clip_at_boundary(urls_only, room) if room else ""
        compacted = "\n\n".join(
            part for part in (_render_hit_blocks(kept),
                              (header + "\n" + urls_text) if urls_text else "")
            if part)
        shown_urls = sum(1 for url in tail_urls if url in compacted)
    else:
        compacted = _render_hit_blocks(kept)
        shown_urls = 0
    compacted = compacted.rstrip() + "\n…"
    return Truncation(
        text=compacted, effective_limit=cap, source=source, used=len(compacted),
        total=total, truncated=True, why="over_window_url_index",
        retrievable_remainder=max(0, len(tail_urls) - shown_urls),
        unit="blocks", candidates_total=total_candidates,
        candidates_kept=len(kept) + shown_urls)


def _image_memory_note(request) -> str:
    """A4 (ADR-1026-19 D5/D6): reply-заметка tool-пути (уточнение/
    дисклеймер/запрос фото) — только при memory-aware запросе.

    F2 (T-3640): `exact_likeness` — независимый интент-сигнал, поэтому
    заметка эмитится при `context_required OR exact_likeness` (иначе
    exact-запрос с неразрешённым субъектом молча терял ветку фото/референса)."""
    if request is None:
        return ""
    mc = getattr(request, "memory_context", None)
    exact = bool(mc.get("exact_likeness")) if isinstance(mc, dict) else False
    if not (bool(getattr(request, "context_required", False)) or exact):
        return ""
    try:
        return image_context_memory.build_reply_note(mc)
    except Exception:  # pragma: no cover
        return ""


def _dig_json_payload(result: dict, limit: int) -> str:
    """S10.20-3: сериализовать dig-контракт, ужимая СЕКЦИИ по бюджету.

    ``_truncate(json.dumps(...))`` рвал JSON (невалидные скобки). Здесь
    сначала выкидываются хвостовые элементы ``snippets``/``facts``, затем
    укорачиваются самые длинные строки — итог ВСЕГДА валидный JSON. При
    усечении добавляется ``"truncated": true`` (честный сигнал модели).

    MCA-15 (T-4926, §24.1 п.8; K1 ON): голое число без метода не остаётся.
    После секций уходят необязательные поля; schema/status/unit/method/scope
    сохраняются; если обязательное не помещается — structured
    ``{"status": "insufficient_output_budget", "value": null}`` вместо
    ``{truncated, total_mentions}``. K1 OFF → прежний контракт байт-в-байт.

    ``limit <= 0`` — бюджета нет: контракт возвращается целиком (SXR-C2-01;
    заводской ``DIG_MAX_SYMBOLS=3500`` больше не применяется автоматически).
    """
    try:
        budget = int(limit or 0)
    except (TypeError, ValueError):
        budget = 0
    payload = json.dumps(result, ensure_ascii=False)
    if budget <= 0 or len(payload) <= budget:
        return payload
    if not mca_gates.chat_statistics_enabled():
        out = dict(result)
        out["snippets"] = list(result.get("snippets") or [])
        out["facts"] = list(result.get("facts") or [])
        out["truncated"] = True

        def _size() -> int:
            return len(json.dumps(out, ensure_ascii=False))

        # 1) выкидываем хвостовые элементы секций (сначала facts — они дешевле).
        while _size() > budget and (out["snippets"] or out["facts"]):
            if out["facts"]:
                out["facts"].pop()
            else:
                out["snippets"].pop()
        # 2) усекаем самые длинные строки (валидность JSON сохраняется).
        for _ in range(100):
            if _size() <= budget:
                break
            target = out["snippets"] if out["snippets"] else out["facts"]
            if not target:
                break
            idx = max(range(len(target)), key=lambda k: len(str(target[k])))
            text = str(target[idx])
            if len(text) <= 1:
                break
            overshoot = _size() - budget
            target[idx] = text[:max(1, len(text) - overshoot - 8)]
        serialized = json.dumps(out, ensure_ascii=False)
        if len(serialized) > budget:
            # Даже метаданные не влезли — честный минимум (JSON валиден).
            serialized = json.dumps(
                {"truncated": True,
                 "total_mentions": int(result.get("total_mentions") or 0)},
                ensure_ascii=False)
        return serialized

    # ── K1 ON: сохраняем обязательное (status/stats), жертвуем остальным ──
    out = dict(result)
    out["snippets"] = list(result.get("snippets") or [])
    out["facts"] = list(result.get("facts") or [])
    out["truncated"] = True

    def _size() -> int:
        return len(json.dumps(out, ensure_ascii=False))

    # 1) секции — первыми (сначала facts).
    while _size() > budget and (out["snippets"] or out["facts"]):
        if out["facts"]:
            out["facts"].pop()
        else:
            out["snippets"].pop()
    # 2) длинные строки секций.
    for _ in range(100):
        if _size() <= budget:
            break
        target = out["snippets"] if out["snippets"] else out["facts"]
        if not target:
            break
        idx = max(range(len(target)), key=lambda k: len(str(target[k])))
        text = str(target[idx])
        if len(text) <= 1:
            break
        overshoot = _size() - budget
        target[idx] = text[:max(1, len(text) - overshoot - 8)]
    # 3) необязательные поля (status/stats неприкосновенны).
    for key in ("authors", "mentions_by_authors", "first_seen", "last_seen",
                "data_as_of", "time_bounds", "message", "total_mentions",
                "facts", "snippets"):
        if _size() <= budget:
            break
        if key in out and key not in ("status", "stats", "truncated"):
            out.pop(key, None)
    has_content = bool(out.get("snippets") or out.get("facts")
                       or out.get("status") or out.get("stats"))
    serialized = json.dumps(out, ensure_ascii=False)
    if len(serialized) <= budget and has_content:
        return serialized
    # 4) обязательное не помещается (или не осталось содержательного) —
    #    structured honest error (не голое число и не context-free `{truncated}`).
    compact = {"status": "insufficient_output_budget", "value": None,
               "reason": "insufficient_output_budget"}
    serialized = json.dumps(compact, ensure_ascii=False)
    if len(serialized) <= budget:
        return serialized
    return json.dumps({"status": "insufficient_output_budget"},
                      ensure_ascii=False)


# Обязательные ключи stats-контракта (T-4932): schema/status/unit/scope/method
# сохраняются при любом урезании; голое число не остаётся никогда.
_STATS_MANDATORY_KEYS = ("metric_id", "status", "value", "unit", "method",
                         "method_label", "scope", "coverage")


def _stats_json_payload(result: dict, limit: int) -> str:
    """Сериализовать stats-контракт с честным урезанием (T-4932, §4.3).

    Порядок: сначала уходят ``examples``, затем необязательные поля
    (authors/time_bounds/watermark/...); обязательные schema/status/unit/
    scope/method остаются. Если обязательное не помещается —
    ``{"status":"insufficient_output_budget","value":null}`` (не голое
    число и не частичный JSON). ``limit <= 0`` — бюджета нет (SXR-C2-01)."""
    try:
        budget = int(limit or 0)
    except (TypeError, ValueError):
        budget = 0
    out = dict(result or {})
    payload = json.dumps(out, ensure_ascii=False)
    if budget <= 0 or len(payload) <= budget:
        return payload

    def _size() -> int:
        return len(json.dumps(out, ensure_ascii=False))

    # 1) examples — первыми (сначала убираются примеры, T-4932).
    examples = list(out.get("examples") or [])
    while _size() > budget and examples:
        examples.pop()
    out["examples"] = examples
    # 2) необязательные поля.
    for key in ("examples", "authors", "human_label", "verified_phrase",
                "time_bounds", "watermark", "data_as_of", "duration_ms",
                "excluded_count", "unknown_count", "reason"):
        if _size() <= budget:
            break
        if key in out and key not in _STATS_MANDATORY_KEYS:
            out.pop(key, None)
    serialized = json.dumps(out, ensure_ascii=False)
    if len(serialized) <= budget and all(k in out
                                         for k in _STATS_MANDATORY_KEYS):
        return serialized
    compact = {"status": "insufficient_output_budget", "value": None,
               "reason": "insufficient_output_budget"}
    serialized = json.dumps(compact, ensure_ascii=False)
    if len(serialized) <= budget:
        return serialized
    return json.dumps({"status": "insufficient_output_budget"},
                      ensure_ascii=False)


def _dig_result_budget() -> int:
    """Явный ОПЕРАТОРСКИЙ бюджет результата dig (каталог/горячий ключ).

    SXR-C2-01: заводской ``settings.DIG_MAX_SYMBOLS=3500`` больше НЕ
    применяется автоматически — потолок существует только когда администратор
    реально задал `limits.dig_max_symbols`. Отсутствие ключа/мусор/0 → 0 =
    бюджета нет (результат отдаётся целиком)."""
    try:
        raw = hot.get("limits.dig_max_symbols", None)
    except Exception:      # pragma: no cover - защитная ветка
        return 0
    if raw in (None, ""):
        return 0
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 0
    return value if value > 0 else 0


async def resolve_lore_compiler_flag(chat_id: int | None) -> bool:
    """S10.20-2: флаг «Летописца» тем же per-chat каскадом, что DirectChat
    (override → hot → канон). ``chat_id=None`` — глобальный hot-слой."""
    base = hot.get("flags.lore_compiler_enabled",
                   settings.LORE_COMPILER_ENABLED)
    if chat_id is None:
        return bool(base)
    try:
        from services.chat_params import get_chat_param
        value = await get_chat_param(
            chat_id, "flags.lore_compiler_enabled", base)
        return bool(value)
    except Exception:
        logger.warning("[tools] lore flag resolve failed — global | chat=%s",
                       chat_id)
        return bool(base)


def _format_timestamp(ts) -> str:
    """timestamp (int/float) → 'YYYY-MM-DD HH:MM UTC' (пусто при отсутствии).

    VMQ/MEM-TIME (16.11.2026): явная UTC-шкала. Прежний `fromtimestamp`
    без tz печатал контейнерное локальное время без метки — в чате +05:00
    метка UTC-сообщения не совпадала с Chat_Time_Context и не называла шкалу.
    Формат строки для query_chat_memory/dig сохранён (год-месяц-день), но
    шкала теперь одна и помечена."""
    if not ts:
        return ""
    try:
        return datetime.datetime.fromtimestamp(
            int(ts), datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except (ValueError, OSError, OverflowError):
        return ""


class ToolHealthDeps:
    """Контейнер health-инструмента: CheckupService + CheckupLogsFetcher.

    Инжектится из bot.py (тот же путь, что роутер 0g), чтобы инструмент
    get_bot_health не тянул хендлер в сервисный слой.
    """

    def __init__(self, service, fetcher) -> None:
        self.service = service            # CheckupService
        self.fetcher = fetcher            # CheckupLogsFetcher


class ToolDeps:
    """Контейнер зависимостей инструментов (инжектится из bot.py).

    Раунд 10.15 (F8): video/downloader/health/db — аддитивные keyword-only
    (старые вызовы `ToolDeps(search, memory, aliases)` не ломаются).
    """

    def __init__(self, search, memory, aliases=None, *, video=None,
                 downloader=None, health=None, db=None,
                 download_cooldown=None, llm=None, transcriber=None,
                 extractor=None, source_reader=None, diagnostics=None) -> None:
        self.search = search            # SearchAggregator
        self.memory = memory            # MemoryManager
        self.aliases = aliases          # AliasResolver | None
        self.video = video              # YoutubeSummarizerService | None
        self.downloader = downloader    # VideoDownloader | None
        self.health = health            # ToolHealthDeps | None
        self.db = db                    # Database | None (F9)
        # R10.15-9: zero-arg-провайдер общего download-кулдауна роутера 4e
        # (ленивая ссылка: `setup_video_download` пересоздаёт трекер в
        # on_startup уже после сборки ToolDeps). None → гейта нет.
        self.download_cooldown = download_cooldown
        # Раунд 10.20 (БЛОК 1, ADR-1020-4 п.3, T-1887): LLM-клиент для
        # изолированного синтеза истории «Летописца» (compile_lore_story).
        # None → инструмент честно вернёт «сервис недоступен».
        self.llm = llm                  # LLMClient | None
        # Раунд 10.24 (F14, ADR-1024-15 §2.3): STT-сервис для нативного
        # пути summarize_video (STT-фолбэк выжимки). Тот же инстанс, что у
        # youtube/voice (DI в bot.py). None → честная деградация.
        self.transcriber = transcriber  # VoiceTranscriber | None
        # Раунд 10.26 (A2, ADR-1026-15 D5): extractor для `fetch_article`
        # (reuse `WebContentExtractor`; тот же инстанс, что у web-модуля).
        # None → инструмент честно вернёт структурный error.
        self.extractor = extractor      # WebContentExtractor | None
        # EVOL-SRC-READER (W6): SourceReader для `read_source_code`. None →
        # роутер собирает штатный (SafeFetcher + GitHubProvider) лениво; тесты
        # передают подменный провайдер (детерминизм, без сети).
        self.source_reader = source_reader
        # SELF-DIAG-01 D3: единый read-only диагностический collector для
        # `inspect_runtime` И `get_bot_health` (не вторая инсталляция probes).
        # None → роутер собирает один экземпляр лениво из существующих
        # db/memory/logs-зависимостей.
        self.diagnostics = diagnostics


class ToolContext:
    """Контекст вызова инструментов (одно сообщение direct_chat).

    Раунд 10.15 (F8): bot/reply_to_message_id/user_id — аддитивные
    keyword-only (у download_media есть куда отправить файл и на что
    ответить реплаем).

    Раунд 10.20 (БЛОК 1, ADR-1020-6 п.2, T-1887/T-1892): ``lore_compiled`` —
    детерминированный СИГНАЛ РЕЖИМА. Ставится инструментом
    compile_lore_story (успешный синтез) и читается DirectChat ПОСЛЕ цикла
    `chat_with_tools`: `True` → доставка истории локально с parse_mode=HTML
    (О5), иначе — обычный plain-путь байт-в-байт. Сам цикл (`tool_loop.py`)
    сигнал НЕ обрабатывает — он лишь проносит ctx.
    """

    def __init__(self, chat_id: int, query: str, *, bot=None,
                 reply_to_message_id=None, user_id=None,
                 reply_source_message_id=None, reply_source_text="",
                 media_target_message_id=None,
                 message_thread_id: int | None = None,
                 external_media_required: bool = False,
                 lore_verbatim_instruction: bool = True,
                 correlation_id: str | None = None,
                 native_media=None,
                 resolved_url: str | None = None,
                 image_request_handled: bool = False,
                 speech=None,
                 diagnostic_research: dict | None = None,
                 turn_as_of: int = 0,
                 run_id: str | None = None,
                 step_outputs: dict | None = None,
                 policy_revision: int = 0,
                 authorization_ref=None) -> None:
        self.chat_id = chat_id
        self.query = str(query or "")
        # P0-CORRECTIVE HC-COV: одна точка фиксации времени хода (int epoch).
        # 0 → инструмент берёт time.time() (паритет старых вызовов).
        self.turn_as_of = int(turn_as_of or 0)
        self.bot = bot
        self.reply_to_message_id = reply_to_message_id
        # TR-FIX2 (live 2.58.91, findings 3/5): ``reply_to_message_id`` —
        # сообщение-ТРИГГЕР хода (на него бот отвечает); ``reply_source_*`` —
        # сообщение, на которое ответил ПОЛЬЗОВАТЕЛЬ (``reply_to_message``):
        # источник медиа (recognize_image) и claim'а reply-фактчека.
        # ``media_target_message_id`` — разрешённая медиа-цель хода
        # (своё медиа → текущее, иначе reply-медиа → replied-сообщение).
        self.reply_source_message_id = reply_source_message_id
        self.reply_source_text = str(reply_source_text or "")
        self.media_target_message_id = media_target_message_id
        self.message_thread_id = (int(message_thread_id)
                                  if message_thread_id else None)
        #: Typed turn requirement: when the L1 plan asks for external
        #: search/download of media, chat-history/context images are not a
        #: valid substitute for a missing external result.  Set from the
        #: structured plan (not from phrase heuristics) and carried through
        #: simple/adaptive/action-router execution.
        self.external_media_required = bool(external_media_required)
        #: Artifacts actually fetched from the external source in THIS turn.
        #: Used by external-media grounding so a saved history artifact cannot
        #: substitute a missing current external result.
        self.turn_fetched_media_ids: set[str] = set()
        self.user_id = user_id
        # F7 (ADR-1023-7 D4): сквозной id ответа — прокидывается в
        # инструменты, которые пишут телеметрию (generate_image → step='image').
        self.correlation_id = correlation_id
        # Раунд 10.24 (F14, ADR-1024-15 §2.3): разрешённый aiogram-объект
        # нативного медиа (``native_media.NativeMedia`` | None). Заполняется
        # DirectChat (F13), потребляется нативным путём инструментов (F14).
        self.native_media = native_media
        # Раунд 10.26 (A2, ADR-1026-15 D6): общий контекстный резолв ссылки
        # (текущее сообщение → reply). `fetch_article` без `url` берёт её
        # отсюда; None → честный `no_url`.
        self.resolved_url = str(resolved_url or "").strip() or None
        # A3 (ADR-1026-16 D3): авторитетный маркер прогона «изображение уже
        # обработано на этом ходу» (срабатывание пре-гейта ключевика →
        # direct_chat_service прокидывает image_pre_gate_fired). Читается
        # _generate_image ПЕРВЫМ делом → skipped/already_handled не сгенерирует.
        self.image_request_handled = bool(image_request_handled)
        # EVOL-REPLY-CONTEXT-INTEGRITY-01 v5 (§4.2 п.2/п.5): ОБЩАЯ проекция
        # прогона хода (``SpeechProjection`` | None) — результаты инструментов
        # (история/копание/факты) адресуют сообщения ТЕМИ ЖЕ метками, что
        # остальной payload. None → сырой канон байт-в-байт (прежнее
        # поведение, машинные потребители не затронуты).
        self.speech = speech
        # P0 MEME-IMAGE-ONLY (owner 02.11.2026): «изображение уже доставлено в
        # чат на этом ходу» — отличает УСПЕШНУЮ доставку от простого
        # срабатывания пре-гейта (тот ставится и при отказе провайдера).
        # Ставится единственной точкой доставки: `_generate_image` (tool) и
        # `image_generation.maybe_handle_keyword` (пре-гейт). Читается
        # `DirectChatService.handle` ПОСЛЕ цикла инструментов: ход, который
        # ответил картинкой, не добавляет к ней текстовое сообщение.
        self.image_delivered = False
        # Раунд 10.26 (A2, ADR-1026-15 D1): out-of-band envelope-журнал
        # прогона (структурные результаты/ошибки/лимиты) — программный
        # A→B-handoff для инструментов и Синтезатора. В модельный ввод НЕ
        # сериализуется.
        self.tool_results: list[dict] = []
        # MCA-11 (ADR-1028-13 D1/D3): out-of-band сигнал инструмента
        # (SafeFetcher stage/retryable, `delivery_unknown`, usage) —
        # одноразово читается tool_loop и очищается на входе dispatch.
        # В модельно-видимый канал не попадает (R17-safe: коды/числа/id).
        self.tool_result_signal: dict | None = None
        self.lore_compiled = False
        # Раунд 10.20 (БЛОК 7.2c, ADR-1020-7 §2, T-1922): готовый текст
        # истории «Летописца» (HTML). DirectChat при `lore_compiled` доставляет
        # его детерминированно, не полагаясь на «верни дословно».
        self.lore_story = ""
        # S10.20-4: служебная инструкция «верни story ДОСЛОВНО» нужна только
        # DirectChat (там сигнал доставки уже есть, это мягкая страховка).
        # В фактчеке она провоцировала вердикт-историю → caller ставит False.
        self.lore_verbatim_instruction = bool(lore_verbatim_instruction)
        # MCA-15 (T-4920, ADR-1028-12 D6): детерминированный intent текущего
        # хода (`chat_statistics`/`historical_evidence`/`social_banter`/
        # `mixed`; "" — классификатор не работал). Аддитивное поле; инструменты
        # читают его только как сигнал (глобальной блокировки инструментов нет).
        self.stats_intent = ""
        # MCA-15 (T-4929/T-4931, ADR-1028-12 D4/D5): per-turn реестр
        # MetricResult (in-memory, один ход) — источник NumericClaim для
        # numeric-гарда; durable-хранения чисел нет (пересчёт).
        self.metric_results: list = []
        # MCA-15 (T-4932, §7.3): доставлена lore-история UPD-ветки `unchanged`
        # со старыми агрегатами → пометка на перепроверку (lore не удаляется).
        self.lore_stats_recheck = False
        # ASAP-EVIDENCE-ROUTING-01 v3 (§4.3): per-call бюджет evidence в
        # символах, который композер уже посчитал под реальное окно L2 БЕЗ
        # output reserve (один резерв — один раз, C4). 0 → лимит инструмента
        # выводится из реального окна модели (`_evidence_window`).
        self.evidence_budget_chars = 0
        # Наблюдаемый конверт обрезки инструментов (§8 «Контракт замера»):
        # effective_limit/source/used/truncated/why/retrievable_remainder.
        # Out-of-band (в модельный ввод не сериализуется), R17-safe.
        self.evidence_limits: list[dict] = []
        # VMQ-MEM-TIME (§2): политика временнóго охвата памяти из плана L1
        # (`operative|historical|auto`; "" — план не давал значения, тогда
        # действует серверный `auto`). Аддитивное поле, читается профилем и
        # обзором памяти; второй meanings-канал не создаётся.
        self.memory_scope = ""
        # D2 (live 2.58.340): this turn is a structural dispute/recheck of the
        # bot's own delivered output (the correction frame is present) or the
        # L1 plan asked to re-verify. Set by DirectChat's trusted code, never by
        # model arguments. On such a turn the current-state read must include
        # the terminal history (rejected votes / cancelled or failed orders) so
        # an immediately preceding failed vote is in the first recheck answer.
        self.recheck_state = False
        # SELF-DIAG-01 D3: решение политики D2 для текущего диагностического
        # вызова (без секретов). Заполняется `_diagnostic_guard` ДО исполнения;
        # `inspect_runtime` кладёт его в bundle.access.permission_decision.
        self.diagnostic_decision: dict | None = None
        # SELF-DIAG-01 corrective (13.11.2026): исполняемое структурированное
        # решение L1 `diagnostic_research` (+ серверная identity своего repo).
        # Заполняется вызывающим ТОЛЬКО после target=self; аргументы модели
        # этот контекст не задают и прав не повышают. None — обычный вызов.
        self.diagnostic_research: dict | None = (
            dict(diagnostic_research)
            if isinstance(diagnostic_research, dict) else None)
        # AR-C1 (ACTION-RUNTIME-01): аддитивные trusted-поля действия.
        # ``run_id`` — id прогона/шага для типизированных выходов и receipts;
        # ``step_outputs`` — per-turn снимок опубликованных AR-C1-выходов
        # (копия, чтобы caller не мутировал контекст задним числом);
        # ``policy_revision`` — ревизия применённой серверной политики (0 =
        # политика слайса AR-C1, default allow). Идентичность/права по-прежнему
        # берутся только отсюда (ctx), не из аргументов модели.
        self.run_id = str(run_id) if run_id is not None else None
        self.step_outputs = (dict(step_outputs)
                             if hasattr(step_outputs, "items") else {})
        try:
            self.policy_revision = int(policy_revision or 0)
        except (TypeError, ValueError):
            self.policy_revision = 0
        # AR-GRANT: ссылка на durable grant. Ставится ТОЛЬКО серверным
        # кодом (заказ/сессия/одобренный опрос); аргументы модели и текст
        # чата сюда не попадают. Строка/список непрозрачных id; проверка —
        # ``services.action_grants.verify_dispatch`` перед handler'ом.
        if isinstance(authorization_ref, str):
            authorization_ref = authorization_ref.strip() or None
        elif isinstance(authorization_ref, (list, tuple, set, frozenset)):
            authorization_ref = tuple(
                str(ref).strip() for ref in authorization_ref if ref)
        else:
            authorization_ref = None
        self.authorization_ref = authorization_ref

    def result_for(self, tool_name: str) -> dict | None:
        """A2 (ADR-1026-15 D1/D6): последний envelope-результат инструмента.

        Общий (не per-combination) программный handoff A→B: инструмент B
        (или Синтезатор) может прочитать структурный результат A. Возвращает
        envelope-запись или ``None`` (инструмент не вызывался).
        """
        for entry in reversed(getattr(self, "tool_results", []) or []):
            if entry.get("tool") == tool_name:
                return entry
        return None


# ── dig_into_lore (раунд 9, T-820): код-дефолты (spec §3.6.4; REGISTRY-ключи
# flags.dig_*/limits.dig_* заведены фикс-раундом — группы flags_memory/
# limits_memory; код читает через hot.get с фолбэком settings, код-константы
# ниже — только страховка для пустого значения).
_DIG_YEAR_MIN = 2000
_DIG_PERSON_MAX_CHARS = 100
# «N лет назад» в query без year (major-2/D-fix): слова-количества → N.
_DIG_YEARS_AGO_NUM_RE = re.compile(
    r"(\d{1,2})\s+(?:лет|год(?:а)?)\s+назад")
_DIG_YEARS_AGO_WORD_RE = re.compile(
    r"(несколько|пару|тройку)\s+лет\s+назад")
_DIG_YEARS_AGO_WORDS = {"несколько": 3, "пару": 2, "тройку": 3}
# Верхний предел глубины BFS по графу (защита от кривого hot-значения).
_DIG_GRAPH_MAX_HOP_DEPTH = 5


#: SELF-CAPABILITY-TRUTH-NATURAL-01: the canonical dispatch table itself.
#: It is the single source used by ``ToolRouter.dispatch`` and by the
#: read-only capability projection to verify that a legacy tool has a real
#: registered method.  No parallel handler list exists.
TOOL_DISPATCH_METHODS: dict[str, str] = {
    "execute_web_search": "_execute_web_search",
    "query_chat_memory": "_query_chat_memory",
    "dig_into_lore": "_dig_into_lore",
    "summarize_video": "_summarize_video",
    "download_media": "_download_media",
    "get_bot_health": "_get_bot_health",
    "get_recent_history": "_get_recent_history",
    "compile_lore_story": "_compile_lore_story",
    "generate_image": "_generate_image",
    "transcribe_video": "_transcribe_video",
    "fetch_article": "_fetch_article",
    "get_user_context": "_get_user_context",
    "recognize_image": "_recognize_image",
    "fact_check": "_fact_check",
    "edit_image": "_edit_image",
    "read_source_code": "_read_source_code",
    "inspect_runtime": "_inspect_runtime",
    "search_social_sources": "_search_social_sources",
    "prompt_readback": "_prompt_readback",
    "get_current_state": "_get_current_state",
}


def registered_tool_handler(tool_name: str) -> bool:
    """True when the legacy dispatch table resolves a real method."""
    method = TOOL_DISPATCH_METHODS.get(str(tool_name or "").strip())
    return bool(method and callable(getattr(ToolRouter, method, None)))


class ToolRouter:
    """Реестр исполнения инструментов (3.3). Никогда не бросает."""

    def __init__(self, deps: ToolDeps) -> None:
        self.deps = deps

    async def dispatch(self, name: str, arguments: dict, ctx: ToolContext) -> str:
        """→ строка результата инструмента (в т.ч. 'ОШИБКА …') — НЕ бросает."""
        # MCA-11 (ADR-1028-13 D1): слот сигнала — строго per-call.
        _tool_result.clear_signal(ctx)
        method_name = TOOL_DISPATCH_METHODS.get(name)
        method = (getattr(self, method_name, None)
                  if method_name else None)
        if method is None:
            # Capabilities registered through the canonical catalog are
            # dispatched by their declared handler; a subclass/test may also
            # provide an explicit _<name> override.
            override = getattr(self, f"_{name}", None)
            if callable(override):
                method = override
            else:
                try:
                    from services import capability_catalog as _catalog
                    handler = _catalog.get_handler(name)
                    if handler is not None:
                        async def _declared_handler(arguments, ctx,
                                                    _handler=handler):
                            return await _handler(self, arguments, ctx)
                        method = _declared_handler
                except Exception:
                    method = None
        if method is None:
            logger.warning("[tools] unknown tool | name=%s", name)
            return f"ОШИБКА: неизвестный инструмент {name}"
        # Canonical capability declaration gate is checked at execution time
        # (server-side), not only when the schema set was announced.
        try:
            from services import capability_catalog as _catalog
            if _catalog.declaration_for_tool(name) is not None and \
                    not await _catalog.is_tool_enabled_for_chat(
                        name, getattr(ctx, "chat_id", None)):
                return json.dumps({
                    "status": "error",
                    "reason": "capability_disabled",
                    "error": "capability_disabled",
                    "tool": name,
                    "message": "Действие недоступно в этом чате",
                }, ensure_ascii=False)
        except Exception:      # pragma: no cover - defensive import boundary
            pass
        # SELF-DIAG-01 D2 (owner amendment 2026-11-09): решение политики
        # доступа принимается ДО выполнения инструмента; principal берётся
        # только из Telegram-контекста (chat_id/user_id), не из arguments.
        blocked = await self._diagnostic_guard(name, ctx)
        if blocked is not None:
            return blocked
        # SHOP-UNIVERSAL-SCOPE-01: execution-time delegation scope for
        # universal task execution.  Direct-chat contexts carry no server
        # marker and are not affected; a task dispatch re-reads the fresh
        # policy on every call so a later revocation stops deferred work.
        try:
            from services import task_scope as _task_scope
            if _task_scope.context_of(ctx) is not None:
                scope_decision = await _task_scope.authorize_tool(
                    ctx, name, arguments)
                if not scope_decision.allowed:
                    logger.warning(
                        "[tools] task scope denied | tool=%s | reason=%s",
                        name, scope_decision.reason_code or "denied")
                    return (f"ОШИБКА {name}: действие отклонено "
                            f"({scope_decision.reason_code or 'task_scope_denied'})")
        except Exception:      # pragma: no cover - never fail open in task
            if getattr(ctx, "task_scope_context", None) is not None:
                logger.warning("[tools] task scope check failed — deny | "
                               "tool=%s", name, exc_info=True)
                return (f"ОШИБКА {name}: действие отклонено "
                        "(scope_unavailable)")
        # AR-C1 (ACTION-RUNTIME-01 §2.4): единственная точка серверного
        # решения перед handler'ом. Слайс AR-C1 — default allow (политика не
        # меняется); идентичность/права authorize_action берёт только из ctx,
        # модельные arguments в решение не входят. Fail-open: сбой хука не
        # ломает существующий dispatch.
        #
        # AR-GRANT (EPIC-LIVING-PERSONALITY v0.6 §5.3/§6.2/§7.6/§9.1):
        # для grant-классов проверка идёт по durable-хранилищу ДО решения
        # политики. Источник grant id — только доверенный ctx (server code);
        # args модели его не выбирают. Сбой проверки → deny (fail-closed)
        # внутри verify_dispatch, а не default allow.
        grant_token = None
        try:
            from services import action_grants as _grants
            grant_decision = await _grants.verify_dispatch(
                self.deps.db, ctx, name, arguments)
            grant_token = _grants.bind_dispatch_decision(grant_decision)
        except Exception:      # pragma: no cover - защитная ветка
            grant_token = None
        try:
            decision = _action_runtime.authorize_action(ctx, name, arguments)
        except Exception:      # pragma: no cover - защитная ветка
            decision = None
        finally:
            if grant_token is not None:
                try:
                    from services import action_grants as _grants
                    _grants.reset_dispatch_decision(grant_token)
                except Exception:      # pragma: no cover - защитная ветка
                    pass
        if decision is None:
            # POLICY-DEFAULT-DENY: an unavailable policy seam must not become
            # an implicit allow. This branch is unreachable while
            # ``authorize_action`` catches internally, but a future failure
            # here must still fail closed.
            reason = getattr(_action_runtime, "REASON_POLICY_UNAVAILABLE",
                             "policy_unavailable")
            logger.warning("[tools] action policy unavailable — deny | "
                           "tool=%s", name)
            return (f"ОШИБКА {name}: действие отклонено ({reason})")
        if not decision.allowed:
            logger.warning("[tools] action denied | tool=%s | reason=%s",
                           name, decision.reason_code or "denied")
        # AR-C6: per-call policy decision (allow/deny/class/reason) —
        # аддитивная R17-safe эмиссия до handler'а; решение не меняется.
        if decision is not None:
            try:
                from services import agentic_events as _ae
                _ae.emit_agentic_event(
                    _ae.ACTION_POLICY,
                    run_id=(getattr(ctx, "correlation_id", None)
                            or getattr(ctx, "run_id", None)),
                    chat_id=getattr(ctx, "chat_id", None),
                    step=str(getattr(ctx, "current_plan_step", "") or ""),
                    tool=name,
                    status=("allowed" if decision.allowed else "denied"),
                    allowed=bool(decision.allowed),
                    reason=decision.reason_code, auth_class=decision.auth_class,
                    policy=decision.policy, origin=decision.origin,
                    capability=decision.capability)
            except Exception:      # pragma: no cover - наблюдаемость
                pass
        if decision is not None and not decision.allowed:
            return (f"ОШИБКА {name}: действие отклонено "
                    f"({decision.reason_code or 'denied'})")
        # Explicit directional chat-link boundary for any foreign chat target.
        # The source is always the trusted ctx.chat_id; no grant/class alone
        # authorizes export or foreign-chat moderation.
        link_context: dict[str, Any] = {}
        try:
            from services import chat_links as _chat_links
            from services import lore_runtime as _lore_runtime
            args_map = arguments if isinstance(arguments, dict) else {}
            target_raw = args_map.get("target_chat_id")
            if target_raw is not None:
                try:
                    target_num = int(target_raw)
                except (TypeError, ValueError):
                    target_num = None
                source_num = int(getattr(ctx, "chat_id", 0) or 0)
                # A resumed continuation carries the already-validated link
                # context from its durable row.  The per-call link check still
                # revalidates the active link, but the saved topic is the
                # scope that was authorized for this exact source/target
                # direction, so it is used when the step itself does not
                # repeat a topic argument.  A different target never inherits
                # it.
                auth_args = args_map
                saved_link_id = str(getattr(ctx, "link_id", "") or "")
                saved_target = getattr(ctx, "link_target_chat_id", None)
                if (saved_link_id and target_num is not None
                        and target_num != source_num
                        and saved_target is not None
                        and int(saved_target) == target_num
                        and not any(key in args_map for key in (
                            "topic_id", "thread_id", "message_thread_id"))):
                    saved_topic = getattr(ctx, "link_topic_id", None)
                    if saved_topic is not None:
                        auth_args = dict(args_map)
                        auth_args["topic_id"] = saved_topic
                link_db = getattr(self.deps, "db", None) \
                    or _lore_runtime.get_lore_db()
                (ok_link, link_reason, active_link, link_action,
                 link_class, link_topic) = await _chat_links.authorize_tool_call(
                        link_db, source_chat_id=source_num,
                        tool_name=name, arguments=auth_args,
                        user_id=getattr(ctx, "user_id", None),
                        bot=getattr(ctx, "bot", None))
                if not ok_link:
                    logger.warning("[tools] chat link denied | tool=%s | "
                                   "reason=%s", name, link_reason)
                    return json.dumps({
                        "status": "error",
                        "reason": str(link_reason or "link_denied"),
                        "error": "chat_link_denied",
                        "tool": name,
                        "message": "Действие с другим чатом отклонено: нет "
                                   "действующей разрешённой связи.",
                    }, ensure_ascii=False)
                if active_link is not None and target_num is not None:
                    link_context = {
                        "authorized_target_chat_id": target_num,
                        "link_id": str(active_link.get("link_id") or ""),
                        "link_action": link_action,
                        "link_source_chat_id": int(getattr(ctx, "chat_id", 0) or 0),
                        "link_target_chat_id": target_num,
                        "link_data_class": link_class,
                        "link_topic_id": link_topic,
                    }
                    for key, value in link_context.items():
                        try:
                            setattr(ctx, key, value)
                        except Exception:
                            pass
        except Exception:
            logger.warning("[tools] chat link check failed — deny | tool=%s",
                           name, exc_info=True)
            return (f"ОШИБКА {name}: действие отклонено (link_unavailable)")
        started = time.monotonic()
        if name == "read_source_code":
            self._emit_diag_tool_event(
                "read_source_attempted", ctx,
                status=str((arguments or {}).get("operation") or "read")
                if isinstance(arguments, dict) else "read")
        try:
            result = await method(arguments, ctx)
        except Exception as exc:
            # R17: только класс исключения (без str(exc) — он может нести
            # URL/секреты; ревью-итер.1 L7).
            logger.warning("[tools] exec failed | tool=%s | error=%s",
                           name, type(exc).__name__)
            return f"ОШИБКА {name}: {type(exc).__name__}"
        finally:
            for key in link_context:
                try:
                    setattr(ctx, key, None)
                except Exception:
                    pass
        # SELF-DIAG-01 D6: машинная телеметрия существующих диагностических
        # инструментов (без текстов/URL/ключей) — источник аналитики админки.
        self._emit_tool_outcome(name, arguments, result, ctx, started)
        # SELF-DIAG-01 D2: перепроверка прав ПЕРЕД возвратом защищённого
        # результата (revocation действует на уже запущенную проверку) +
        # структурное удаление секретов из результата инструмента.
        final_result = await self._diagnostic_output(name, ctx, result)
        # AR-C1/A→B handoff: publish a canonical typed output for the tool
        # result when the handler did not already publish one. This makes
        # single tool results usable by the next plan step (bind) and keeps
        # intermediate state structured instead of only prose.
        try:
            _action_runtime.publish_tool_outputs(
                ctx, name, final_result, step_id=_action_step_id(ctx, name))
        except Exception:      # pragma: no cover - observation must not break
            pass
        return final_result

    # ── SELF-DIAG-01 D2: политика доступа к диагностике ────────────
    #
    # Единая точка для ЛЮБОГО Tool Calling: решение принимается до
    # выполнения инструмента и перепроверяется перед возвратом результата.
    # Роль актора берётся только из Telegram-контекста (`ctx.chat_id`,
    # `ctx.user_id`); аргументы модели (`arguments`) прав не повышают.
    @staticmethod
    def _diag_runtime():
        """(cache, pg) существующего слоя прав; недоступность — не падение."""
        try:
            from services import hot_config as hot
            cache = hot.get_config_cache()
        except Exception:
            cache = None
        pg = getattr(cache, "pg", None) if cache is not None else None
        if getattr(pg, "pool", None) is None:
            pg = None
        return cache, pg

    async def _diagnostic_guard(self, name: str, ctx) -> str | None:
        """Отказ политики до выполнения инструмента (None — можно)."""
        from services import diagnostic_policy as diag
        if name not in diag.TOOL_CAPABILITIES:
            return None
        cache, pg = self._diag_runtime()
        decision = await diag.check_tool_call(
            name,
            telegram_id=getattr(ctx, "user_id", None),
            chat_id=getattr(ctx, "chat_id", None),
            cache=cache, bot=getattr(ctx, "bot", None), pg=pg,
            destination="tool")
        if decision is None or decision.allowed:
            self._remember_decision(ctx, decision)
            return None
        return diag.denial_message(decision, tool_name=name)

    @staticmethod
    def _remember_decision(ctx, decision) -> None:
        """SELF-DIAG-01 D3: сохранить решение политики для bundle.access.

        Только машинные поля (role/effect/reason/class) — без message и без
        секретных значений; аргументы модели сюда не попадают.
        """
        if decision is None:
            return
        try:
            ctx.diagnostic_decision = {
                "evaluated": True,
                "effect": decision.effect,
                "reason_code": decision.reason_code,
                "capability": decision.capability,
                "action": decision.action,
                "data_class": decision.data_class,
                "role": decision.role,
                "matrix_role": decision.matrix_role,
                "source": decision.source,
            }
        except Exception:      # pragma: no cover - защитная ветка
            ctx.diagnostic_decision = None

    async def _diagnostic_output(self, name: str, ctx, result: str) -> str:
        """Перепроверка прав + удаление секретов перед отдачей результата."""
        from services import diagnostic_policy as diag
        from services import output_projection as projection
        cache, pg = self._diag_runtime()
        capability = diag.TOOL_CAPABILITIES.get(name)
        try:
            if capability is not None:
                # fresh_telegram: отзыв админства действует на уже
                # запущенный вызов, поэтому перепроверка идёт мимо кэша.
                decision = await diag.check_tool_call(
                    name,
                    telegram_id=getattr(ctx, "user_id", None),
                    chat_id=getattr(ctx, "chat_id", None),
                    cache=cache, bot=getattr(ctx, "bot", None), pg=pg,
                    destination="tool_result", fresh_telegram=True)
                if decision is not None and not decision.allowed:
                    return diag.denial_message(decision, tool_name=name)
            # Секреты вычищаются из ЛЮБОГО результата инструмента (ТЗ §9.2:
            # output validation перед моделью и перед Telegram). Для
            # диагностических инструментов дополнительно учитывается
            # BYOK-ключ конкретного чата; для остальных — глобальные
            # источники (без БД).
            if capability is not None:
                secrets = await projection.known_secret_values_async(
                    cache=cache, pg=pg, chat_id=getattr(ctx, "chat_id", None))
            else:
                secrets = projection.known_secret_values(cache=cache)
            sanitized = projection.sanitize(result, kind="tool_result",
                                            secrets=secrets)
        except Exception as exc:
            # Политика/санитайзер недоступны → fail-closed: сырой результат
            # не отдаём (никогда не бросаем — контракт ToolRouter).
            logger.warning("[tools] diag output failed | tool=%s | error=%s",
                           name, type(exc).__name__)
            return (f"ОШИБКА {name}: вывод заблокирован "
                    "(политика недоступна)")
        if not sanitized.allowed:
            self._emit_diag_tool_event("diagnostic_output_validated", ctx,
                                       status="blocked")
            return f"ОШИБКА {name}: вывод заблокирован политикой секретов"
        # SELF-DIAG-01 D6 (`SD1-D6-17`): измеренный enforcement — каждая
        # отдача защищённого результата проходит через sanitize; статус
        # redaction виден аналитике (значения не пишутся).
        self._emit_diag_tool_event(
            "diagnostic_output_validated", ctx,
            status=str(sanitized.report.status or "clean")[:40],
            stage=name)
        return sanitized.text

    # ── SELF-DIAG-01 D6: prompt_readback + машинная телеметрия ─────────
    #
    # Регистрация инструмента = ровно три шва (D5 §«Регистрация»):
    # `tool_schemas.TOOL_CALLING_TOOLS`, этот реестр и
    # `diagnostic_policy.CAPABILITIES["prompts"].tool_names`. Ни второго
    # tool-loop, ни второго ACL, ни второго промпта здесь нет.

    async def _prompt_readback(self, arguments: dict, ctx) -> str:
        """Серверный readback промпта: типизированный запрос D5 handler'а.

        Модель не получает тело промпта — только машинный ack. Права
        проверяет существующая политика D2 внутри handler'а; аргументы
        модели доступа не повышают.
        """
        from handlers.prompt_readback import prompt_readback as _handler
        self._emit_diag_tool_event(
            "prompt_readback_requested", ctx,
            status=str((arguments or {}).get("requested_revision") or "")
            if isinstance(arguments, dict) else "")
        result = await _handler(arguments, ctx)
        self._note_prompt_readback_outcome(ctx, result)
        return result

    @staticmethod
    def _ack_fields(text) -> dict:
        """Разобрать машинный ack `prompt_readback` (без свободного текста)."""
        fields: dict = {}
        for token in str(text or "").split():
            if "=" not in token:
                continue
            key, _, value = token.partition("=")
            if key in ("status", "reason", "destination", "chunks",
                       "prompt_id", "revision", "source", "classification"):
                fields[key] = value
        return fields

    def _note_prompt_readback_outcome(self, ctx, text) -> None:
        """Статус ack → out-of-band сигнал ToolResult (denied ≠ ok)."""
        fields = self._ack_fields(text)
        status = fields.get("status") or ("error" if str(text).startswith(
            "ОШИБКА") else "")
        reason = str(fields.get("reason") or "")[:64]
        signal: dict = {"partial": status in ("partial", "ambiguous",
                                              "unverified", "not_found")}
        if status in ("denied", "unverified", "blocked"):
            signal["status"] = "denied"
        elif status in ("invalid_request", "unavailable", "ambiguous",
                        "not_found", "revision_unavailable", "partial"):
            signal["status"] = "error"
        if reason:
            signal["error_code"] = reason
            signal["reason"] = reason
        try:
            ctx.tool_result_signal = signal
        except Exception:      # pragma: no cover - произвольный ctx в тестах
            pass
        if status in ("denied", "unverified", "blocked"):
            self._emit_diag_tool_event("prompt_readback_denied", ctx,
                                       status=reason or status)
        elif status == "delivered":
            # SELF-DIAG-01 D6 B1: `allowed` — ТОЛЬКО фактически доставленный
            # промпт. partial/invalid_request/not_found/revision_unavailable/
            # unavailable/ambiguous не считаются разрешённой выдачей.
            self._emit_diag_tool_event("prompt_readback_allowed", ctx,
                                       status=status)

    def _emit_read_source_outcome(self, result, ctx, duration_ms: int) -> None:
        """`read_source_attempted/verified` и `code_unavailable` по payload.

        SELF-DIAG-01 D6 (`SD1-D6-19`): в `source_ref_json` существующего
        события кладётся ТОЛЬКО identity (`revision_kind`, `deployed_sha`,
        `checkout_sha`, `sha_match`, `version_verified`, `reason`) —
        уже имеющиеся поля payload, без путей/URL/текста кода.
        """
        try:
            payload = json.loads(str(result or ""))
        except Exception:
            return
        if not isinstance(payload, dict):
            return
        status = str(payload.get("status") or "")
        identity = self._read_source_identity(payload)
        if bool(payload.get("verified")):
            self._emit_diag_tool_event(
                "read_source_verified", ctx,
                status=str(payload.get("read_level") or status)[:40],
                duration_ms=duration_ms, source_ref_json=identity)
        if status in ("unavailable", "not_configured", "permission_denied",
                      "unsupported") or payload.get("error") == "disabled":
            self._emit_diag_tool_event(
                "code_unavailable", ctx,
                status=status or str(payload.get("error") or "")[:40],
                duration_ms=duration_ms, source_ref_json=identity)

    @staticmethod
    def _read_source_identity(payload: dict) -> dict:
        """Identity чтения кода из СУЩЕСТВУЮЩЕГО payload (без путей/кода).

        Пустой/непроверяемый SHA остаётся `None` — «не доказан», а не
        выдуманный commit.
        """
        provenance = payload.get("provenance")
        provenance = provenance if isinstance(provenance, dict) else {}

        def _sha(value):
            text = str(value or "").strip().lower()
            return text if re.fullmatch(r"[0-9a-f]{40}", text) else None

        deployed = _sha(provenance.get("deployed_sha")
                        or payload.get("deployed_sha")
                        or payload.get("exact_remote_commit"))
        checkout = _sha(provenance.get("checkout_sha")
                        or payload.get("checkout_sha"))
        version_verified = provenance.get("version_verified")
        if not isinstance(version_verified, bool):
            version_verified = None
        revision_kind = str(provenance.get("revision_kind")
                            or payload.get("revision_kind")
                            or "none")[:40]
        sha_match = None
        if deployed and checkout:
            sha_match = deployed == checkout
        reason = ""
        for key in ("reason", "reason_code", "detail", "error"):
            candidate = payload.get(key)
            if isinstance(candidate, str) and candidate.strip():
                reason = candidate.strip()[:64]
                break
        return {
            "check": "source_identity",
            "revision_kind": revision_kind,
            "version_verified": version_verified,
            "deployed_sha": deployed,
            "checkout_sha": checkout,
            "sha_match": sha_match,
            "reason": reason or None,
        }

    @staticmethod
    def _claim_kind_counts(claims) -> dict | None:
        """Счётчики claim-kind без самих statements (текстов не пишем)."""
        kinds = ("observed", "correlated", "not_checked", "unknown")
        if isinstance(claims, dict):
            counts: dict = {}
            for kind in kinds:
                value = claims.get(kind)
                counts[kind] = (int(value)
                                if isinstance(value, (int, float))
                                and not isinstance(value, bool) else None)
            return counts if any(v is not None for v in counts.values()) \
                else None
        if isinstance(claims, (list, tuple)):
            counts = {kind: 0 for kind in kinds}
            for item in claims:
                if not isinstance(item, dict):
                    continue
                kind = str(item.get("kind") or "")
                if kind in counts:
                    counts[kind] += 1
            return counts if any(counts.values()) else None
        return None

    def _emit_tool_outcome(self, name: str, arguments, result, ctx,
                           started: float) -> None:
        """Один хук: телеметрия существующих диагностических инструментов."""
        duration_ms = int((time.monotonic() - started) * 1000)
        if name == "read_source_code":
            self._emit_read_source_outcome(result, ctx, duration_ms)
        elif name == "search_social_sources":
            self._emit_social_outcome(result, ctx, duration_ms)

    def _emit_social_outcome(self, result, ctx, duration_ms: int) -> None:
        """LP-12-C (§12.6): исход социального вызова в существующий журнал.

        Единственный стор — `mca_events` (component `social_sources`);
        второго журнала нет. Только коды/числа/имена операций, без текстов,
        URL и секретов; `trace_id` — существующее correlation_id хода, чтобы
        событие приклеивалось к диагностике хода.
        """
        try:
            payload = json.loads(result) if isinstance(result, str) else {}
            if not isinstance(payload, dict):
                return
            from services.social_sources import control_plane as _social_cp
            fields = _social_cp.outcome_fields(payload)
            _mca_events.emit_mca_event(
                "social_source_outcome", outcome=str(fields["outcome"]),
                component="social_sources", stage="retrieve",
                status=str(fields.get("status") or "") or None,
                reason_code=str(fields.get("reason_code") or "") or None,
                duration_ms=int(duration_ms or 0),
                chat_id=getattr(ctx, "chat_id", None),
                trace_id=getattr(ctx, "correlation_id", None),
                source_ref_json={"platform": fields.get("platform") or "",
                                 "operation": fields.get("operation") or ""})
        except Exception:      # pragma: no cover - телеметрия fail-open
            return

    @staticmethod
    def _emit_diag_tool_event(event_name: str, ctx, *, status: str = "",
                              duration_ms: int = 0,
                              stage: str = "tool",
                              source_ref_json: dict | None = None) -> None:
        """Существующий контракт `mca_events` (код/числа, без payloads)."""
        try:
            _mca_events.emit_mca_event(
                event_name, outcome="success", component="self_diag",
                stage=str(stage or "tool")[:120],
                status=str(status or "")[:40] or None,
                duration_ms=int(duration_ms or 0),
                chat_id=getattr(ctx, "chat_id", None),
                source_ref_json=source_ref_json)
        except Exception:      # pragma: no cover - телеметрия fail-open
            return

    # ── execute_web_search ────────────────────────────────────────

    def _evidence_window(self, kind: str, ctx: ToolContext):
        """Окно ОДНОГО tool-вызова: бюджет композера → окно модели → legacy.

        Учитывает уже доставленный в этом ходе evidence (суммарная доля окна
        ограничена — защита от лавины tool-результатов). Никогда не бросает;
        возвращает ``auto_budget.EvidenceToolWindow``."""
        try:
            budget = int(getattr(ctx, "evidence_budget_chars", 0) or 0)
        except (TypeError, ValueError):
            budget = 0
        spent = 0
        for record in (getattr(ctx, "evidence_limits", None) or ()):
            if not isinstance(record, dict) or record.get("reused"):
                continue
            try:
                spent += max(0, int(record.get("used") or 0))
            except (TypeError, ValueError):
                continue
        try:
            # SMART D4: окно считается для ФАКТИЧЕСКИ назначенной модели
            # провайдера этого роутера, а не «всегда главной модели чата».
            _llm = getattr(self, "llm", None)
            _model = str(getattr(_llm, "_chat_model", "") or "") or None
            _base = str(getattr(_llm, "_base_url", "") or "") or None
            return auto_budget.resolve_evidence_tool_window(
                kind, call_budget_chars=budget, turn_spent_chars=spent,
                model=_model, base_url=_base)
        except Exception:      # pragma: no cover - защитная ветка
            floor = (auto_budget.SEARCH_RESULT_SOFT_FLOOR
                     if kind == "search" else 0)
            legacy = (auto_budget.LEGACY_SEARCH_MAX_SYMBOLS
                      if kind == "search"
                      else auto_budget.LEGACY_ARTICLE_MAX_SYMBOLS)
            return auto_budget.EvidenceToolWindow(
                kind=str(kind or ""), effective_limit=max(floor, legacy),
                source="legacy", hard_ceiling=legacy, floor=floor)

    def _record_limit(self, ctx: ToolContext, tool: str, truncation,
                      *, stage: str, extra: dict | None = None) -> None:
        """Записать наблюдаемый лимит (out-of-band, R17-safe)."""
        try:
            record = {"tool": tool, "stage": stage}
            record.update(truncation.as_event_fields())
            if extra:
                record.update({k: v for k, v in extra.items()
                               if isinstance(v, (str, int, float, bool))})
            bucket = getattr(ctx, "evidence_limits", None)
            if isinstance(bucket, list):
                bucket.append(record)
            logger.info(
                "[tools] evidence window | tool=%s | limit=%s | source=%s | "
                "used=%s/%s | truncated=%s | why=%s | remainder=%s",
                tool, record.get("effective_limit"), record.get("limit_source"),
                record.get("used"), record.get("total"),
                record.get("truncated"), record.get("why") or "-",
                record.get("retrievable_remainder"))
        except Exception:      # pragma: no cover - защитная ветка
            pass

    @staticmethod
    def _claim_keys(ctx: ToolContext, arguments: dict) -> list:
        """Claim-key текущего хода (§1.6/§3.2): аргумент → ctx → пусто.

        Ключи приходят из существующей аннотации L1 (`external_claims`) через
        `ctx.claim_keys` (ставит policy-слой) либо явным аргументом
        ``claim``/``claims``. Невалидные элементы отбрасываются."""
        raw_items: list = []
        args = arguments if isinstance(arguments, dict) else {}
        for name in ("claim", "claims", "claim_keys"):
            value = args.get(name)
            if isinstance(value, (list, tuple)):
                raw_items.extend(value)
            elif isinstance(value, dict):
                raw_items.append(value)
            elif isinstance(value, str) and value.strip():
                raw_items.append(value)
        for name in ("claim_keys", "claims", "external_claims"):
            value = getattr(ctx, name, None)
            if isinstance(value, (list, tuple)):
                raw_items.extend(value)
        keys: list = []
        for item in raw_items:
            key = None
            if isinstance(item, str) and "|" in item:
                parts = [part.strip() for part in item.split("|")]
                parts += [""] * (5 - len(parts))
                key = source_reuse.claim_key(parts[0], parts[1], parts[2],
                                             parts[3], parts[4])
            elif not isinstance(item, str):
                key = source_reuse.claim_key_from_mapping(item)
            if key is not None and all(key.key() != existing.key()
                                       for existing in keys):
                keys.append(key)
        return keys

    @staticmethod
    def _reuse_bypass(arguments: dict, ctx: ToolContext) -> bool:
        """Явная просьба «обнови/проверь заново» → bypass кеша (§3.3)."""
        args = arguments if isinstance(arguments, dict) else {}
        for name in ("refresh", "force_refresh", "no_cache"):
            if args.get(name):
                return True
        return bool(getattr(ctx, "force_refresh", False))

    def _reuse_search(self, arguments: dict, ctx: ToolContext) -> str | None:
        """Поиск по уже прочитанному claim-bound источнику без сети.

        Возвращает готовый текст выдачи с машинной строкой ``reuse:`` либо
        ``None`` (тогда выполняется обычный поиск)."""
        keys = self._claim_keys(ctx, arguments)
        if not keys:
            return None
        bypass = self._reuse_bypass(arguments, ctx)
        chat_id = getattr(ctx, "chat_id", None)
        records = []
        for key in keys:
            record = source_reuse.lookup(key, scope="public", chat_id=chat_id,
                                          bypass=bypass)
            if record is not None:
                records.append(record)
        if not records:
            return None
        blocks: list[str] = []
        for record in records:
            title = (record.snippet.splitlines()[0] if record.snippet else "")
            snippet = record.snippet[:600]
            # Дата публикации уже прочитанного источника: reuse дату НЕ
            # выдумывает и сети не делает — берёт сохранённое поле записи.
            published = normalise_publication_date(
                getattr(record, "published_at", ""))
            blocks.append("\n".join(part for part in
                                    (title, snippet,
                                     (f"{_SEARCH_PUBLISHED_LABEL} {published}"
                                      if published else ""),
                                     record.url) if part))
        query = str(arguments.get("query") or getattr(ctx, "query", "") or "")
        lines = [source_reuse.reuse_line(record) for record in records]
        bucket = getattr(ctx, "evidence_limits", None)
        if isinstance(bucket, list):
            bucket.append({
                "tool": "execute_web_search", "stage": "retrieve",
                "reused": True, "network_calls": 0,
                "reuse_count": len(records),
                "source_read_level": records[0].read_level,
                "limit_source": "reuse",
                "effective_limit": 0, "used": 0, "total": 0,
                "truncated": False, "why": "", "retrievable_remainder": 0,
                "unit": "blocks"})
        logger.info("[tools] web search skipped (reuse) | claims=%d",
                    len(records))
        return (f"Результаты поиска по запросу «{query}» (reuse):\n"
                + "\n\n".join(blocks) + "\n\n" + "\n".join(lines))

    # ── execute_web_search ────────────────────────────────────────

    # ── typed discovery/read path (WEB-SEARCH-QUALITY-01) ──────────

    async def _resolve_typed_request(self, request, *, chat_id=None):
        """Apply S6 deadline/strategy/candidate modes to a SearchRequest."""
        import dataclasses as _dc
        from services import search_limits
        from services.search_hits import SearchRequest
        req = request
        if req.expected_aspects is None:
            req = _dc.replace(req, expected_aspects=())
        if req.claim_ids is None:
            req = _dc.replace(req, claim_ids=())
        if req.direct_urls is None:
            req = _dc.replace(req, direct_urls=())
        if not req.request_id:
            import uuid as _uuid
            req = _dc.replace(
                req, request_id="sr_" + _uuid.uuid4().hex[:16])
        if req.deadline is None:
            deadline_res = await search_limits.resolve_search_deadline(
                chat_id)
            deadline = search_limits.deadline_from_mode_resolution(
                deadline_res)
            if deadline is not None:
                req = _dc.replace(req, deadline=deadline)
        if req.strategy_override is None:
            try:
                _res, override = await search_limits.resolve_strategy_mode(
                    chat_id)
                if override is not None and override.mode == "manual" \
                        and override.validated:
                    req = _dc.replace(req, strategy_override=override)
            except Exception:
                pass
        if req.intent_class not in (
                "general", "fresh_news", "technical", "regional_ru",
                "claim_check", "science", "url_read", "chat_memory",
                "unknown"):
            req = _dc.replace(req, intent_class="general")
        return req

    async def _discover_batch(self, request, ctx):
        """Run typed discovery via the single SearchAggregator.

        Production ``SearchAggregator`` is always called through
        ``search_batch``.  Legacy test doubles that only implement the
        deprecated text ``search`` method are adapted from parsed source
        blocks so existing isolated contracts keep working; no production
        path depends on the wrapper.
        """
        import inspect as _inspect
        from services.search_hits import (
            SearchBatch, SearchHit, canonicalize_url, compute_coverage,
            compute_novelty, merge_hits,
        )
        req = await self._resolve_typed_request(
            request, chat_id=getattr(ctx, "chat_id", None))
        if req.user_forbidden or str(req.intent_class) == "chat_memory":
            return SearchBatch(
                request_id=req.request_id, route=req.route,
                intent_class=req.intent_class,
                stop_reason="user_forbidden",
                limitations=("user_forbidden",))
        if not str(req.query or "").strip():
            return SearchBatch(
                request_id=req.request_id, route=req.route,
                intent_class=req.intent_class,
                stop_reason="no_new_hits",
                limitations=("empty_query",))
        search = getattr(self.deps, "search", None)
        if search is not None:
            batch_fn = getattr(search, "search_batch", None)
            if callable(batch_fn) and _inspect.iscoroutinefunction(batch_fn):
                from services import search_limits
                candidates_res = await search_limits.resolve_candidates_mode(
                    getattr(ctx, "chat_id", None))
                return await batch_fn(
                    req, candidates_limit=candidates_res.value)
        if search is None or not callable(getattr(search, "search", None)):
            return SearchBatch(
                request_id=req.request_id, route=req.route,
                intent_class=req.intent_class,
                stop_reason="no_provider_configured",
                limitations=("search_service_absent",))
        # Legacy injected double (isolated tests): convert its text feed to
        # typed hits via the existing parser.
        text_fn = getattr(search, "search", None) or getattr(
            search, "search_relevant", None)
        cap = None
        try:
            _window = self._evidence_window("search", ctx)
            cap = int(_window.hard_ceiling or _window.effective_limit or 0) or None
        except Exception:
            cap = None
        try:
            text = await text_fn(req.query, max_symbols=cap)
        except TypeError:
            try:
                text = await text_fn(req.query, cap)
            except TypeError:
                text = await text_fn(req.query)
        try:
            from services.direct_execution import _parse_search_sources
            records = _parse_search_sources(
                str(text or ""), tool="execute_web_search")
        except Exception:
            records = []
        hits = []
        for idx, rec in enumerate(records, start=1):
            if not getattr(rec, "url", ""):
                continue
            hits.append(SearchHit(
                query=req.query,
                title=str(getattr(rec, "title", "") or ""),
                url=str(rec.url),
                canonical_url=canonicalize_url(str(rec.url)),
                snippet=str(getattr(rec, "snippet", "") or ""),
                provider="legacy_search_double",
                upstream_index="unknown",
                index_identity="unknown",
                independence_known=False,
                rank=idx,
                published_at=str(getattr(rec, "published_at", "") or ""),
                published_at_source=("provider"
                                     if getattr(rec, "published_at", "")
                                     else ""),
                retrieved_at=int(__import__("time").time()),
                discovered_at=int(__import__("time").time()),
                read_level="snippet",
                status="snippet_found",
                epistemic_state="snippet_found",
            ))
        if not hits and str(text or "").strip():
            # Plain-text legacy doubles without URLs: preserve their text as a
            # legacy candidate block (snippet-only, unknown provenance).
            hits.append(SearchHit(
                query=req.query, title=str(text).strip(), url="",
                canonical_url="", snippet="", provider="legacy_search_double",
                upstream_index="unknown", index_identity="unknown",
                independence_known=False, rank=1,
                read_level="snippet", status="snippet_found",
                epistemic_state="snippet_found",
            ))
        if not hits:
            return SearchBatch(
                request_id=req.request_id, route=req.route,
                intent_class=req.intent_class,
                stop_reason="no_new_hits",
                limitations=("legacy_double_empty",))
        merged = merge_hits(tuple(hits), query=req.query)
        return SearchBatch(
            request_id=req.request_id, route=req.route,
            intent_class=req.intent_class,
            hits=tuple(hits), merged_hits=merged, ranked_hits=merged,
            coverage=compute_coverage(
                req, merged, evidence_basis="snippet"),
            novelty=compute_novelty(new_hits=merged),
            stop_reason="needs_followup",
            limitations=("legacy_search_double",),
        )

    async def run_web_research(self, request, ctx):
        """Internal typed research method of the existing ToolRouter.

        Discovery through the single SearchAggregator, then reading selected
        promising URLs through the existing ``_fetch_article`` /
        WebContentExtractor / SafeFetcher path.  Returns ``WebResearchResult``
        with honest read levels, dates, failures, delivered/remainder chars.
        No second router/fetcher/pipeline.
        """
        import dataclasses as _dc
        from services import search_read
        from services import search_limits
        from services.search_hits import (
            WebResearchResult, compute_coverage,
            count_independent_confirmations,
        )
        req = await self._resolve_typed_request(
            request, chat_id=getattr(ctx, "chat_id", None))
        batch = await self._discover_batch(req, ctx)
        sources = []
        failures = []
        limitations = list(batch.limitations or ())
        delivered_chars = 0
        remainder_chars = 0
        truncated_any = False
        deadline_exhausted = False
        capacity_reached = False
        candidates = search_read.select_promising_hits(batch, req)
        for hit in candidates:
            if req.deadline is not None and req.deadline.expired(
                    __import__("time").time()):
                deadline_exhausted = True
                limitations.append("deadline")
                break
            cap = req.evidence_capacity
            if cap is not None:
                cap_limits = [v for v in (
                    cap.effective_article_limit_chars,
                    cap.evidence_budget_chars, cap.hard_ceiling_chars)
                    if v is not None and int(v) > 0]
                if cap_limits and delivered_chars >= min(
                        int(v) for v in cap_limits):
                    capacity_reached = True
                    limitations.append("capacity")
                    break
            try:
                payload_text = await self._fetch_article(
                    {"url": hit.url}, ctx)
                import json as _json
                payload = _json.loads(payload_text)
            except Exception as exc:
                payload = {"status": "error", "error": type(exc).__name__,
                           "retryable": True, "url": hit.url}
            if not isinstance(payload, dict):
                payload = {"status": "error", "error": "bad_payload",
                           "retryable": False, "url": hit.url}
            if str(payload.get("status") or "") == "ok":
                source = search_read.evidence_source_from_payload(
                    hit, payload)
                sources.append(source)
                delivered_chars += int(source.delivered_chars or 0)
                remainder_chars += int(source.remainder_chars or 0)
                truncated_any = truncated_any or bool(source.truncated)
            else:
                failures.append(search_read.read_failure_from_payload(
                    hit, payload))
        basis = search_read.evidence_basis_for_sources(tuple(sources))
        covered_aspects = tuple(dict.fromkeys(
            aid for src in sources for aid in (src.aspect_ids or ())
            if aid))
        covered_claims = tuple(dict.fromkeys(
            cid for src in sources for cid in (src.claim_ids or ())
            if cid))
        independent = count_independent_confirmations(
            batch.clusters, batch.merged_hits or batch.hits)
        primary_read = any(str(s.evidence_role) == "primary"
                           or str(s.read_level) in (
                               "fetched", "parsed", "selected")
                           and str(s.status) == "ok" for s in sources)
        coverage = compute_coverage(
            req, batch.merged_hits or batch.hits,
            evidence_basis=basis,
            primary_source_read=primary_read,
            independent_confirmations=independent,
            covered_aspect_ids=covered_aspects,
            covered_claim_ids=covered_claims,
        )
        stop_reason = str(batch.stop_reason)
        structured = bool(req.expected_aspects or req.claim_ids)
        if deadline_exhausted:
            stop_reason = "deadline"
        elif capacity_reached:
            stop_reason = "capacity"
        elif stop_reason not in (
                "user_forbidden", "deadline", "capacity", "quota",
                "retry_after", "all_unavailable", "no_provider_configured"):
            if sources:
                if structured:
                    stop_reason = ("sufficient" if not (
                        coverage.uncovered_aspect_ids or
                        coverage.uncovered_claim_ids) else "needs_followup")
                else:
                    # Unstructured discovery goal: a substantive source was
                    # actually read and no applicable gap remains.
                    stop_reason = "sufficient"
            elif failures and not batch.ranked_hits:
                stop_reason = "no_new_hits"
            elif failures:
                stop_reason = "all_candidates_read"
        for failure in failures:
            limitations.append(
                f"{failure.provider or 'fetch'}:{failure.stage}:"
                f"{failure.error_code}")
        updated_batch = _dc.replace(
            batch,
            coverage=coverage,
            stop_reason=stop_reason,
            limitations=tuple(dict.fromkeys(
                str(x) for x in limitations if str(x))),
        )
        return WebResearchResult(
            batch=updated_batch,
            sources=tuple(sources),
            read_failures=tuple(failures),
            limitations=updated_batch.limitations,
            delivered_chars=delivered_chars,
            truncated=truncated_any,
            remainder_chars=remainder_chars,
            trace_id=req.request_id or batch.batch_id,
            route=req.route,
        )

    # ── execute_web_search ────────────────────────────────────────

    async def _execute_web_search(self, arguments: dict,
                                  ctx: ToolContext) -> str:
        """Поиск = индекс кандидатов (§4.3): formatting adapter over the
        typed discovery path; URLs/dates are never lost during packing."""
        query = self._require_query(arguments, ctx)
        window = self._evidence_window("search", ctx)
        reuse = self._reuse_search(arguments, ctx)
        if reuse is not None:
            return reuse
        from services import search_limits
        from services.search_aggregator import SearchAggregator
        from services.search_hits import SearchRequest
        deadline_res = await search_limits.resolve_search_deadline(
            getattr(ctx, "chat_id", None))
        deadline = search_limits.deadline_from_mode_resolution(deadline_res)
        strategy_override = None
        try:
            _sres, override = await search_limits.resolve_strategy_mode(
                getattr(ctx, "chat_id", None))
            if override is not None and override.mode == "manual" \
                    and override.validated:
                strategy_override = override
        except Exception:
            strategy_override = None
        request = SearchRequest(
            route="direct", query=query, intent_class="general",
            deadline=deadline, strategy_override=strategy_override)
        tool_timeout = await search_limits.resolve_tool_timeout(
            getattr(ctx, "chat_id", None))
        if (tool_timeout is None
                and _SEARCH_TOOL_TIMEOUT is not None
                and float(_SEARCH_TOOL_TIMEOUT)
                != float(LEGACY_SEARCH_TOOL_TIMEOUT_DEFAULT)):
            tool_timeout = float(_SEARCH_TOOL_TIMEOUT)
        try:
            coro = self._discover_batch(request, ctx)
            if tool_timeout is not None:
                batch = await asyncio.wait_for(coro, timeout=tool_timeout)
            else:
                batch = await coro
        except asyncio.TimeoutError:
            return "ОШИБКА execute_web_search: поиск недоступен (timeout)"
        except AllSearchEnginesFailedException as exc:
            return f"ОШИБКА execute_web_search: поиск недоступен ({exc})"
        except Exception as exc:      # FR-11: любой сбой — структурированный текст
            logger.warning("[tools] web search failed | query=%r | error=%s",
                           query, f"{type(exc).__name__}: {exc}")
            return (f"ОШИБКА execute_web_search: поиск недоступен "
                    f"({type(exc).__name__})")
        hits = tuple(batch.ranked_hits or batch.merged_hits or ())
        if not hits:
            return "ОШИБКА execute_web_search: поиск недоступен (empty result)"
        text = SearchAggregator._format_hit_objects(hits)
        truncation = _compact_search_candidates(
            str(text), window.effective_limit, source=window.source)
        self._record_limit(
            ctx, "execute_web_search", truncation, stage="retrieve",
            extra={"window_source": window.window_source,
                   "capacity_source": window.capacity_source,
                   "turn_capped": window.turn_capped,
                   "source_read_level": source_reuse.READ_LEVEL_SNIPPET})
        return (f"Результаты поиска по запросу «{query}»:\n{truncation.text}")

    # ── query_chat_memory ─────────────────────────────────────────

    async def _query_chat_memory(self, arguments: dict, ctx: ToolContext) -> str:
        query = self._require_query(arguments, ctx)
        stats_arg = arguments.get("stats")
        topics_arg = arguments.get("topics")
        if topics_arg is not None:
            # LP-11-C (§11.5-11.6): аддитивный topics-режим того же
            # инструмента. Canon не меняется; без `topics` — прежние ветки
            # байт-в-байт.
            if not isinstance(topics_arg, dict):
                return self._topics_unsupported_payload(
                    "invalid_arguments", "topics: ожидается объект")
            if isinstance(stats_arg, dict) and stats_arg:
                return self._topics_unsupported_payload(
                    "ambiguous_arguments",
                    "topics и stats одновременно: выберите один режим")
            return await self._query_chat_memory_topics(topics_arg, ctx)
        if (mca_gates.chat_statistics_enabled()
                and isinstance(stats_arg, dict) and stats_arg):
            # MCA-15 (T-4929, ADR-1028-12 D3): структурированный stats-режим
            # существующего инструмента (canon 12 не меняется). K1 OFF →
            # прежний путь байт-в-байт.
            return await self._query_chat_memory_stats(arguments, stats_arg,
                                                       ctx)
        # P0-DELTA (дефект 4): author в ОБЫЧНОМ режиме — тот же единый
        # резолв субъекта, что в stats/dig (Telegram uid → «me/self» = uid
        # говорящего → алиас/имя set-семантикой). Не найден/неоднозначен →
        # честный unsupported: поиск без фильтра автора не выполняется,
        # чужие сообщения не выдаются за сообщения субъекта.
        author_ids: tuple[int, ...] = ()
        author_arg = self._dig_person_text(arguments.get("author"))
        if author_arg is not None:
            uid, detail, _terms = self._resolve_person_identity(author_arg,
                                                                ctx)
            if uid is None:
                return self._identity_unsupported_payload(
                    "query_chat_memory", "author", author_arg, detail)
            author_ids = (uid,)
        # P0-DELTA (дефект 2): произвольный период year_from/year_to (годы)
        # пересекается с legacy time_range (since = max). Инвалидный явный
        # период → честный unsupported, не молчаливое игнорирование.
        time_range, since, until, year_from, year_to, invalid = \
            self._parse_memory_period(arguments)
        if invalid:
            return self._period_unsupported_payload(year_from, year_to)
        lines: list[str] = []
        indirect_lines: list[str] = []

        # 1. FTS по L1-сообщениям (search_long_term): фильтры окна/автора —
        # В SQL ДО LIMIT (P0-DELTA дефект 3: top-40 по rank больше не съедает
        # узкое окно/автора пост-фильтром; пост-фильтр ниже — страховка для
        # memory-заглушек без SQL-фильтров). Новые kwargs передаются только
        # при реально заданном фильтре: дефолтный вызов — прежний байт-в-байт.
        search_kwargs: dict = {}
        if since:
            search_kwargs["since_ts"] = since
        if until:
            search_kwargs["until_ts"] = until
        if author_ids:
            search_kwargs["author_ids"] = author_ids
        rows = await self.deps.memory.search_long_term(
            ctx.chat_id, keywords(query), limit=_MEMORY_FTS_LIMIT,
            **search_kwargs)
        # T-678 (прод-лог): реальные строки — aiosqlite.Row, у которого НЕТ
        # .get (AttributeError в проде) → нормализация в dict ДО обработки.
        rows = [dict(row) for row in rows]
        for row in rows:
            ts = int(row.get("timestamp") or 0)
            if since and ts < since:
                continue
            if until and ts > until:
                continue
            name = self._resolve_name(row)
            ts_fmt = _format_timestamp(row.get("timestamp"))
            stamp = f" [{ts_fmt}]" if ts_fmt else ""
            text = str(row.get("text") or "").strip()
            if text:
                lines.append(f"[{name}{stamp}]: {text}")
        fts_shown = len(lines)

        # 1b. Счётчик + диапазон дат (best-effort; ошибка не роняет результат)
        # — ТЕ ЖЕ фильтры, что у сниппетов (один источник, показ и число
        # согласованы). `since_ts` — легаси-kwargs, новые — при фильтре.
        stats = None
        try:
            count_kwargs: dict = {"since_ts": since}
            if until:
                count_kwargs["until_ts"] = until
            if author_ids:
                count_kwargs["author_ids"] = author_ids
            stats = await self.deps.memory.count_mentions(
                ctx.chat_id, keywords(query), **count_kwargs)
        except Exception:
            logger.warning("[tools] query_chat_memory count failed | query=%r",
                           query, exc_info=True)
        if isinstance(stats, dict) and stats.get("count"):
            logger.info("[tools] query_chat_memory | query=%r | count=%d | since_ts=%d",
                        query, stats["count"], since)

        # 2. Векторный поиск по фактам архива/графа (только широкие окна и
        # БЕЗ фильтра автора: vector/RAG не умеют фильтровать по автору —
        # честно не смешиваем). P0-DELTA (дефект 5/provenance): производные
        # факты — обобщения/пересказы, рендерятся отдельным маркированным
        # блоком, не как дословные сообщения.
        if not lines and not author_ids \
                and time_range in ("last_month", "all"):
            facts = await self.deps.memory.vector_search(
                ctx.chat_id, query, limit=_MEMORY_VEC_LIMIT)
            indirect_lines.extend(str(fact).strip() for fact in facts
                                  if str(fact).strip())

        # 3. Гибридный RAG-контекст, если всё ещё пусто (тот же запрет
        # смешивания при фильтре автора).
        if not lines and not indirect_lines and not author_ids:
            # 10.20 (БЛОК 2.6, ADR-1020-2): ASC-хронология перед рендером.
            rag = await self.deps.memory.get_rag_context(
                ctx.chat_id, query, sort_by_timestamp=True)
            if rag and str(rag).strip():
                indirect_lines.append(str(rag).strip())

        if not lines and not indirect_lines and not \
                (isinstance(stats, dict) and stats.get("count")):
            return f"По запросу «{query}» в памяти ничего не найдено."
        parts: list[str] = []
        if lines:
            parts.append("Сообщения участников (дословно):")
            parts.extend(lines)
        if indirect_lines:
            parts.append("Отдельные сведения из памяти (обобщения и "
                         "пересказ, не дословные сообщения):")
            parts.extend(indirect_lines)
        # P0 memory-relevance (2026-11-25): служебные метаданные поиска
        # (метод/счётчик/показанный объём/диапазон) отделены от материала
        # собственным блоком в конце. Раньше счётчик с названием метода шёл
        # ПЕРВОЙ строкой результата и попадал в генеративный контекст как
        # готовый «отчёт о поиске», который модель пересказывала вместо
        # выполнения запроса. Числа сохранены (нужны для вопросов о
        # количестве и для диагностики) — меняется только их место и роль:
        # служебный блок, а не материал.
        service: list[str] = []
        if isinstance(stats, dict) and stats.get("count"):
            period = _TIME_RANGE_LABELS.get(time_range, "за всё время")
            if year_from is not None or year_to is not None:
                period = self._period_label(year_from, year_to, period)
            stamp = ""
            if stats.get("first_seen") or stats.get("last_seen"):
                first = _format_timestamp(stats.get("first_seen"))
                last = _format_timestamp(stats.get("last_seen"))
                if first and last and first != last:
                    stamp = f"; диапазон {first} - {last}"
            method = ("широкий префиксный поиск, не морфология"
                      if mca_gates.chat_statistics_enabled()
                      else "лексический поиск")
            service.append(
                f"служебное (диагностика выдачи, не содержание ответа): "
                f"метод={method}; совпадений={stats['count']}; "
                f"показано={fts_shown}; период={period}{stamp}")
            if fts_shown and int(stats["count"]) > fts_shown:
                service.append(
                    "выдача неполная (показан верх по релевантности); "
                    "при необходимости сузьте период или автора")
        if service:
            parts.append("<поиск_служебное>\n" + "\n".join(service)
                         + "\n</поиск_служебное>")
        return "\n".join(parts)

    # ── query_chat_memory stats-режим (MCA-15 T-4929, ADR-1028-12 D3/D4) ──

    def _resolve_author_id(self, name: str) -> tuple[int | None, str]:
        """Имя/алиас → канонический user_id (mca-03-контур, без второго
        identity). Неоднозначность/ненайденность → (None, detail) —
        `ambiguous_identity`, без угадывания и без слияния по имени."""
        mapping = getattr(self.deps.aliases, "_aliases", None)
        low = str(name or "").strip().casefold()
        matches: set[int] = set()
        if isinstance(mapping, dict) and low:
            for key, value in mapping.items():
                if str(value).casefold() != low:
                    continue
                try:
                    matches.add(int(key))
                except (TypeError, ValueError):
                    continue
        if len(matches) == 1:
            return matches.pop(), ""
        return None, ("author_ambiguous" if len(matches) > 1
                      else "author_unresolved")

    # ── P0-DELTA (26.10.2026, дефекты 2/4 аудита p0-delta-analysis) ─────

    def _resolve_person_identity(self, raw, ctx: ToolContext
                                 ) -> tuple[int | None, str, list[str]]:
        """Единый резолв субъекта анализа для author/person-аргументов
        инструментов памяти (дефект 4: «искать по Telegram ID, а не имени»).

        Порядок: Telegram uid («123», «id:123», «user:123») → «me/self/я» =
        uid говорящего (``ctx.user_id``) → алиас/имя (set-семантика
        `_resolve_author_id`: ровно одно совпадение; 0 → author_unresolved;
        >1 → author_ambiguous — похожие ники НЕ сливаются, «первое
        совпадение побеждает» устранено).

        Возвращает (uid|None, detail, name_terms): name_terms — OR-токены
        имени (для facts/target_user-фильтров); у uid/me — пусто (вызывающий
        добавляет каноническое имя резолвенного uid). Никогда не бросает."""
        text = str(raw or "").strip()
        if not text:
            return None, "", []
        low = text.casefold()
        if low in _ME_ALIASES:
            uid = getattr(ctx, "user_id", None)
            try:
                uid = int(uid) if uid is not None else None
            except (TypeError, ValueError):
                uid = None
            if uid is None:
                return None, "caller_unknown", []
            return uid, "", []
        m = _UID_RE.match(low)
        if m:
            return int(m.group(1)), "", []
        resolved, detail = self._resolve_author_id(text)
        return resolved, detail, keywords(text)

    @staticmethod
    def _identity_unsupported_payload(tool: str, argument: str, value: str,
                                      detail: str) -> str:
        """Дефект 4: честный JSON-отказ, когда субъект анализа НЕ
        идентифицирован. Фильтр автора не исчезает молча (прежний путь
        превращал имя в OR-токены и выдавал упоминания разными людьми за
        «сообщения субъекта»); поиск без фильтра не выполняется. Reasons —
        существующий словарь идентичности (stats-контракт)."""
        message = {
            "author_ambiguous":
                f"«{value}» соответствует нескольким участникам чата "
                f"(похожие имена не объединяются): уточни точное "
                f"имя/алиас или укажи Telegram id",
            "caller_unknown":
                "«мои сообщения»: на этом ходу неизвестен uid говорящего",
        }.get(detail,
              f"субъект «{value}» не найден в алиасах чата: фильтр по "
              f"автору НЕ применён; уточни точное имя/алиас, укажи "
              f"Telegram id (или «me») либо убери {argument} для поиска "
              f"по упоминаниям разными людьми")
        return json.dumps({
            "status": "unsupported",
            "reason": (detail or "subject_unresolved"),
            "tool": tool,
            "argument": argument,
            "value": value,
            "message": message,
        }, ensure_ascii=False)

    @staticmethod
    def _optional_year(raw) -> tuple[int | None, bool]:
        """(year|None, was_given) для period-параметров инструментов памяти
        (дефект 2). Отсутствует/пусто → (None, False). Присутствует, но вне
        [2000, текущий] или не число → (None, True) — вызывающий отвечает
        честным unsupported вместо молчаливого игнорирования периода."""
        if raw in (None, ""):
            return None, False
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return None, True
        if value < _DIG_YEAR_MIN or value > datetime.datetime.now().year:
            return None, True
        return value, False

    @classmethod
    def _parse_memory_period(cls, arguments: dict) -> tuple:
        """(time_range, since, until, year_from, year_to, invalid) — окно
        инструментов памяти (дефект 2). time_range — legacy enum; годовой
        диапазон year_from/year_to аддитивен: since = max(...), until =
        конец года year_to. Явно инвалидный период (вне диапазона/год_to <
        year_from) → invalid=True (вызывающий отвечает unsupported)."""
        time_range = str(arguments.get("time_range") or "all")
        if time_range not in _TIME_RANGE_SECONDS:
            time_range = "all"
        since = _time_range_since(time_range)
        year_from, given_from = cls._optional_year(arguments.get("year_from"))
        year_to, given_to = cls._optional_year(arguments.get("year_to"))
        invalid = ((given_from and year_from is None)
                   or (given_to and year_to is None)
                   or (year_from is not None and year_to is not None
                       and year_to < year_from))
        if year_from is not None:
            start = cls._year_bounds(year_from)[0]
            since = max(since, start) if since else start
        until = cls._year_bounds(year_to)[1] if year_to is not None else 0
        return time_range, since, until, year_from, year_to, invalid

    @staticmethod
    def _period_unsupported_payload(year_from, year_to) -> str:
        """Честный отказ на инвалидный период (дефект 2): окно не исчезает
        молча, модель может повторить с валидными годами."""
        return json.dumps({
            "status": "unsupported",
            "reason": "invalid_period",
            "period": {"year_from": year_from, "year_to": year_to},
            "message": ("период задан неверно: годы вне [2000, текущий] "
                        "или year_to раньше year_from; повтори с "
                        "year_from <= year_to"),
        }, ensure_ascii=False)

    @staticmethod
    def _period_label(year_from, year_to, fallback: str) -> str:
        """Человечная метка явного периода для заголовка счётчика."""
        if year_from is not None and year_to is not None:
            if year_from == year_to:
                return f"за {year_from} год"
            return f"за {year_from}-{year_to} годы"
        if year_from is not None:
            return f"с {year_from} года"
        if year_to is not None:
            return f"до {year_to} года"
        return fallback

    @staticmethod
    def _fact_origin_label(row: dict) -> str:
        """Дефект 5 (provenance): метка происхождения факта графа в рендере
        dig — пересказ/вывод не выдаются за дословные сообщения и за
        независимые свидетельства. Неизвестный origin — сам origin; пустой —
        честная «память»."""
        origin = str(row.get("origin") or "").strip()
        if not origin:
            return "[память]"
        return _DIG_FACT_ORIGIN_LABELS.get(origin, f"[{origin}]")

    @staticmethod
    def _stats_unsupported_payload(metric: str, reason: str,
                                   detail: str = "") -> str:
        """Честный structured-отказ stats-режима (не число и не ноль)."""
        payload = {
            "status": "unsupported",
            "value": None,
            "unit": {"messages": "messages", "occurrences": "occurrences",
                     "distinct_authors": "authors"}.get(metric, metric),
            "reason": reason,
        }
        if detail:
            payload["scope"] = {"detail": detail}
        return json.dumps(payload, ensure_ascii=False)

    async def chat_analytics(self, arguments: dict, ctx: ToolContext) -> str:
        """Canonical public analytics entrypoint for the universal capability.

        Delegates to the existing ``query_chat_memory`` stats implementation so
        validation, identity resolution, period windows, coverage honesty and
        ``MetricResult`` registration stay in one place.
        """
        args = arguments if isinstance(arguments, dict) else {}
        stats_arg: dict = {}
        for key in ("metric", "match_mode", "terms", "author", "sender",
                    "quote_forward"):
            if args.get(key) is not None:
                stats_arg[key] = args.get(key)
        phrase = str(args.get("phrase") or "").strip()
        if phrase:
            stats_arg["phrase"] = phrase
        query_args: dict = {"query": phrase}
        for key in ("time_range", "year_from", "year_to"):
            if args.get(key) is not None:
                query_args[key] = args.get(key)
        return await self._query_chat_memory_stats(query_args, stats_arg, ctx)

    async def _query_chat_memory_stats(self, arguments: dict,
                                       stats_arg: dict,
                                       ctx: ToolContext) -> str:
        """Stats-режим (T-4929/D3): одна нормализованная спека → `measure()`
        → типизированный JSON + `MetricResult` в `ctx.metric_results`
        (источник NumericClaim хода). Никогда не бросает."""
        from services import chat_statistics as _cs
        db = self.deps.db if self.deps.db is not None \
            else getattr(self.deps.memory, "db", None)
        metric = str(stats_arg.get("metric") or _cs.METRIC_MESSAGES).strip()
        match_mode = str(stats_arg.get("match_mode")
                         or _cs.MATCH_TOKEN).strip()
        phrase = str(stats_arg.get("phrase")
                     or arguments.get("query") or "").strip()
        raw_terms = stats_arg.get("terms")
        terms: tuple[str, ...] = ()
        if isinstance(raw_terms, (list, tuple)):
            terms = tuple(str(t).strip() for t in raw_terms
                          if str(t or "").strip())
        if match_mode == _cs.MATCH_EXACT_PHRASE:
            text, query_terms = phrase, ()
        else:
            text = ""
            query_terms = ((phrase,) if phrase else ()) + terms
        quote_forward = str(stats_arg.get("quote_forward")
                            or _cs.QUOTE_INCLUDE).strip()
        sender = str(stats_arg.get("sender") or _cs.SENDER_ANY).strip()
        # P0-DELTA (дефект 2): годовой диапазон в точной статистике — те же
        # year_from/year_to, что в обычном режиме (interval_to SQL-фильтр).
        time_range, since, until, year_from, year_to, invalid = \
            self._parse_memory_period(arguments)
        if invalid:
            return self._stats_unsupported_payload(
                metric, "invalid_period",
                f"year_from={year_from} year_to={year_to}")
        author_ids: tuple[int, ...] = ()
        author_name = str(stats_arg.get("author") or "").strip()
        if author_name:
            # P0-DELTA (дефект 4): тот же единый резолв субъекта (uid →
            # «me/self» → алиас/имя). R16/mca-03: имя — подпись, не ключ;
            # не угадываем и не сливаем двух людей. Reason — существующий
            # `ambiguous_identity` (detail различает
            # ambiguous/unresolved/caller_unknown).
            resolved, detail, _terms = self._resolve_person_identity(
                author_name, ctx)
            if resolved is None:
                _mca_events.emit_mca_event(
                    "chat_statistics", outcome="skipped",
                    component="tool_router", stage="measurement",
                    reason_code="ambiguous_identity", chat_id=ctx.chat_id)
                return self._stats_unsupported_payload(
                    metric, "ambiguous_identity", detail)
            author_ids = (resolved,)
        if db is None:
            return self._stats_unsupported_payload(
                metric, _cs.REASON_STATS_UNSUPPORTED, "db_unavailable")
        query = _cs.StatsQuery(
            chat_id=ctx.chat_id, metric=metric, match_mode=match_mode,
            text=text, terms=query_terms, author_ids=author_ids,
            interval_from=(since or None), interval_to=(until or None),
            quote_forward=quote_forward,
            sender_kinds=sender)
        try:
            result = await _cs.measure(db, query)
        except Exception as exc:      # measure не бросает, но не доверяем
            logger.warning("[tools] stats measure failed | error=%s",
                           type(exc).__name__)
            return self._stats_unsupported_payload(
                metric, _cs.REASON_STATS_COUNT_ERROR, "measure_failed")
        metric_result = _cs.build_metric_result(result, query)
        ctx.metric_results.append(metric_result)
        _cs.emit_measurement_event(metric_result, chat_id=ctx.chat_id,
                                   intent=ctx.stats_intent)
        payload = _cs.metric_result_payload(result, query,
                                            metric_result=metric_result)
        # SXR-C2-01: stats-контракт отдаётся целиком; урезание осталось
        # только для явно заданного вызывающим бюджета (limit>0).
        return _stats_json_payload(payload, 0)

    # ── query_chat_memory topics-режим (LP-11-C, §11.5-11.6) ──────────────

    @staticmethod
    def _topics_unsupported_payload(reason: str, detail: str = "",
                                    extra: dict | None = None) -> str:
        """Честный structured-отказ topics-режима (не число и не ноль).

        Единица `topics`: значение неизвестно, поэтому `value=null`; причина
        из закрытого словаря режима. Сырой текст запроса не логируется.
        """
        message = {
            "invalid_arguments": "объект topics задан неверно",
            "invalid_mode": "режим тем: catalog или topic",
            "invalid_topic": "укажите тему: topic_key или topic_id",
            "topic_not_found": "тема не найдена в этом чате",
            "invalid_period": "период тем: YYYY или YYYY-MM",
            "period_not_representable":
                "период запроса не сводится к одному году или месяцу; "
                "используй историю за тот же диапазон",
            "ambiguous_arguments":
                "нельзя одновременно запрашивать темы и точечную статистику",
            "db_unavailable": "база памяти недоступна",
            "topics_unavailable": "агрегаты тем временно недоступны",
        }.get(reason, "темы недоступны")
        payload = {"status": "unsupported", "value": None, "unit": "topics",
                   "reason": reason, "message": message}
        if detail:
            payload["scope"] = {"detail": detail}
        if isinstance(extra, dict):
            payload.update(extra)
        return json.dumps(payload, ensure_ascii=False)

    @staticmethod
    def _topics_int(raw, default: int, low: int, high: int) -> int:
        """Целое из аргумента с клампом в границы read API (не квота)."""
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return default
        return max(low, min(high, value))

    @staticmethod
    def _topics_period_bounds(period: str, *,
                              as_of: int = 0) -> tuple[int, int] | None:
        """``[from_ts, to_ts]`` календарного периода ``YYYY``/``YYYY-MM`` (UTC).

        Та же нарезка, что у ``memory_topics`` (месяц/год, UTC). Текущий
        (period-to-date) период заканчивается на ``as_of`` хода, прошлый — на
        своей календарной границе. Нужен только для честного продолжения по
        main history при пустом реестре тем; нового разбора периода нет.
        Невалидный/неподдержанный период → ``None``. Никогда не бросает.
        """
        try:
            parts = str(period or "").strip().split("-")
            year = int(parts[0])
            if year < 1970 or year > 9999:
                return None
            if len(parts) == 1:
                start = datetime.datetime(
                    year, 1, 1, tzinfo=datetime.timezone.utc)
                nxt = datetime.datetime(
                    year + 1, 1, 1, tzinfo=datetime.timezone.utc)
            elif len(parts) == 2 and 1 <= int(parts[1]) <= 12:
                month = int(parts[1])
                start = datetime.datetime(
                    year, month, 1, tzinfo=datetime.timezone.utc)
                if month == 12:
                    nxt = datetime.datetime(
                        year + 1, 1, 1, tzinfo=datetime.timezone.utc)
                else:
                    nxt = datetime.datetime(
                        year, month + 1, 1, tzinfo=datetime.timezone.utc)
            else:
                return None
            low = int(start.timestamp())
            high = int(nxt.timestamp()) - 1
            as_of = int(as_of or 0)
            if as_of and low <= as_of < int(nxt.timestamp()):
                high = min(high, as_of)
            return low, high
        except (TypeError, ValueError, OverflowError):
            return None

    @staticmethod
    def _topics_period_from_window(sample, *, as_of: int = 0) -> tuple[str, str]:
        """Период каталога тем из УЖЕ установленного окна хода.

        DIRECT-CHAT-SEMANTIC-P0-01 §10: один семантически определённый
        диапазон применяется ко всем потребителям. Если модель не передала
        явный ``period``, но на ходу уже есть окно ``history_sample`` (его
        зафиксировал существующий механизм периода), каталог тем читается за
        ЭТОТ период, а не за всю историю. Месяцы считаются в UTC — та же
        календарная нарезка, что у ``memory_topics``. Нового разбора периода
        здесь нет.

        Переход в ``YYYY``/``YYYY-MM`` допустим ТОЛЬКО когда окно точно
        совпадает с полным календарным годом/месяцем (включительно или
        эксклюзивно на следующей границе) либо является корректным
        period-to-date: начинается на календарной границе и заканчивается
        ровно в ``as_of`` текущего хода, не выходя за границу. Любой частичный
        диапазон внутри года/месяца → ``period_not_representable``: расширять
        его нельзя. Никогда не бросает.
        """
        try:
            if not isinstance(sample, dict):
                return "", "no_window"
            if str(sample.get("window_kind") or "") != "time_range":
                return "", "no_window"
            start = int(sample.get("window_from") or 0)
            end = int(sample.get("window_to") or 0)
            if start <= 0 or end < start:
                return "", "no_window"
            as_of = int(as_of or 0)
            first = datetime.datetime.fromtimestamp(
                start, tz=datetime.timezone.utc)
            year_start = datetime.datetime(
                first.year, 1, 1, tzinfo=datetime.timezone.utc)
            year_next = datetime.datetime(
                first.year + 1, 1, 1, tzinfo=datetime.timezone.utc)
            month_start = datetime.datetime(
                first.year, first.month, 1, tzinfo=datetime.timezone.utc)
            if first.month == 12:
                month_next = datetime.datetime(
                    first.year + 1, 1, 1, tzinfo=datetime.timezone.utc)
            else:
                month_next = datetime.datetime(
                    first.year, first.month + 1, 1,
                    tzinfo=datetime.timezone.utc)

            def _matches(boundary_start, boundary_next) -> bool:
                low = int(boundary_start.timestamp())
                high = int(boundary_next.timestamp())
                if start != low:
                    return False
                # Полный календарный период: конец включительно (high-1) или
                # эксклюзивная граница следующего периода (high).
                if end in (high - 1, high):
                    return True
                # Корректный period-to-date: ровно до as_of, не выходя за
                # текущую календарную границу.
                if as_of and end == as_of and low <= as_of < high:
                    return True
                return False

            if _matches(month_start, month_next):
                return f"{first.year:04d}-{first.month:02d}", ""
            if _matches(year_start, year_next):
                return f"{first.year:04d}", ""
            return "", "period_not_representable"
        except Exception:      # pragma: no cover - защитная ветка
            return "", "period_not_representable"

    async def _query_chat_memory_topics(self, topics_arg: dict,
                                        ctx: ToolContext) -> str:
        """Topics-режим (LP-11-C): ровно `memory_topics.list_topics`/
        `aggregate_topic` — тот же измеренный код, что read API LP-11-A.

        `MetricResult` каждого ответа уходит в `ctx.metric_results`, поэтому
        существующий numeric-гард проверяет числа темы как обычные claim'ы.
        Никогда не бросает; raw-текст в лог не пишется (chat_id/режим).
        """
        from services import memory_topics as _mt
        db = self.deps.db if self.deps.db is not None \
            else getattr(self.deps.memory, "db", None)
        mode = str(topics_arg.get("mode") or "catalog").strip().lower()
        if mode not in ("catalog", "topic"):
            return self._topics_unsupported_payload("invalid_mode", mode)
        period = str(topics_arg.get("period") or "").strip() or None
        same_window = None
        sample = getattr(ctx, "history_sample", None)
        if isinstance(sample, dict) \
                and str(sample.get("window_kind") or "") == "time_range":
            try:
                _w_from = int(sample.get("window_from") or 0)
                _w_to = int(sample.get("window_to") or 0)
                if _w_from > 0 and _w_to >= _w_from:
                    same_window = {"from_ts": _w_from, "to_ts": _w_to}
            except (TypeError, ValueError):
                same_window = None
        if period is None:
            # DIRECT-CHAT-SEMANTIC-P0-01 §10/§9: use the turn's established
            # range instead of silently returning the all-history catalogue.
            # If that range is not expressible as one year/month, report it
            # honestly so the agent continues with the main history for the
            # same window rather than presenting older topics as the answer.
            derived, reason = self._topics_period_from_window(
                sample, as_of=int(getattr(ctx, "turn_as_of", 0) or 0))
            if derived:
                period = derived
            elif reason == "period_not_representable":
                return self._topics_unsupported_payload(
                    "period_not_representable",
                    extra=({"same_period_window": same_window}
                           if same_window else None))
        if db is None:
            return self._topics_unsupported_payload("db_unavailable")
        try:
            if mode == "topic":
                raw_ref = topics_arg.get("topic")
                if isinstance(raw_ref, bool) or raw_ref in (None, ""):
                    return self._topics_unsupported_payload("invalid_topic")
                text_ref = str(raw_ref).strip()
                if text_ref.isdigit():
                    topic_ref: int | str = int(text_ref)
                    if topic_ref < 1:
                        return self._topics_unsupported_payload(
                            "invalid_topic")
                else:
                    topic_ref = text_ref
                payload = await _mt.aggregate_topic(
                    db, ctx.chat_id, topic_ref, period=period,
                    include_links=True)
                if payload is None:
                    return self._topics_unsupported_payload(
                        "topic_not_found")
            else:
                limit = self._topics_int(
                    topics_arg.get("limit"), 10, 1, 100)
                offset = self._topics_int(
                    topics_arg.get("offset"), 0, 0, 10 ** 6)
                order = str(
                    topics_arg.get("order") or "recent").strip().lower()
                payload = await _mt.list_topics(
                    db, ctx.chat_id, period=period, limit=limit,
                    offset=offset, order=order)
        except ValueError as exc:
            return self._topics_unsupported_payload(
                "invalid_period", str(exc))
        except Exception:
            logger.warning(
                "[tools] topics read failed | chat=%s | mode=%s",
                ctx.chat_id, mode)
            return self._topics_unsupported_payload("topics_unavailable")
        ctx.metric_results.extend(_mt.flatten_metric_results(payload))
        if same_window and isinstance(payload, dict):
            # The same semantic range is available to the agent for the main
            # history tools if the derived topic registry is insufficient
            # (DIRECT-CHAT-SEMANTIC-P0-01 §9/§10). Data only, no instruction.
            payload.setdefault("same_period_window", same_window)
        # DIRECT-CHAT-SEMANTIC-P0-01 §9/§10 + owner amendment 2026-12-07 §4/§6:
        # an EMPTY registry for a representable year/month is an insufficiency
        # of THIS source, not an answer and not a stop. Report it as a typed
        # empty result (top-level status) with the same period bounds, so the
        # existing generic agentic contour can continue with another available
        # tool. No special "topics → fixed history call" chain is created here.
        if (mode == "catalog" and period is not None
                and isinstance(payload, dict)
                and not (payload.get("topics") or [])):
            bounds = self._topics_period_bounds(
                period, as_of=int(getattr(ctx, "turn_as_of", 0) or 0))
            payload["registry_status"] = "insufficient"
            payload["reason"] = "registry_empty"
            payload["status"] = "unsupported"
            payload["unit"] = "topics"
            payload["value"] = None
            if bounds is not None:
                payload["same_period_window"] = {
                    "from_ts": int(bounds[0]), "to_ts": int(bounds[1])}
        return json.dumps(_mt.jsonable(payload), ensure_ascii=False)

    # ── dig_into_lore (раунд 9, AGI Memory T-820, spec §3.2.1/Q6) ────────

    async def _dig_into_lore(self, arguments: dict, ctx: ToolContext) -> str:
        """Глубокое копание в историю чата: FTS5-сниппеты L1 с датами
        (mode messages/both) + факты графа (mode facts/both); пост-фильтры
        периода (year / «N лет назад» из query) и участника (person, с
        расширением именами из граф-обхода nodes/edges). НЕ бросает: ошибка
        этапа → WARNING, секция пуста; всё пусто → «ничего не нашёл по
        запросу»; флаг flags.dig_enabled=false → строка отключения."""
        if not hot.get("flags.dig_enabled", settings.DIG_ENABLED):
            return "Инструмент dig_into_lore отключен."
        # EVOL v5 (§4.1 P5): результаты копания — тоже речевая поверхность
        # (модель пересказывает их в ответе); берём ОБЩУЮ проекцию хода.
        _speech = getattr(ctx, "speech", None)
        query = self._require_query(arguments, ctx)
        mode = str(arguments.get("mode") or "both").strip().lower()
        if mode not in ("messages", "facts", "both"):
            logger.warning("[tools] dig mode invalid - default 'both' | "
                           "mode=%r", mode)
            mode = "both"
        year = self._dig_year(arguments.get("year"))
        if year is None:
            # major-2(а): query «(\d+|несколько|пару) лет назад» без year →
            # год = now.year − N (spec §3.2.1 п.3(б), фикс-раунд).
            year = self._dig_year_from_query(query)
        # P0-DELTA (дефект 2): опциональный year_to — период [year..year_to],
        # а не один календарный год (многолетний диапазон выразим без
        # второго роутера). Инвалидный явный период → честный unsupported.
        year_to = None
        year_to_raw = arguments.get("year_to")
        if year_to_raw not in (None, ""):
            year_to = self._dig_year(year_to_raw)
            if year_to is None:
                return json.dumps({
                    "status": "unsupported", "reason": "invalid_period",
                    "message": "year_to указан, но вне диапазона [2000, "
                               "текущий год]; повтори с валидным годом"},
                    ensure_ascii=False)
        bounds = self._year_bounds(year) if year is not None else None
        if year is not None and bounds is None:
            logger.warning("[tools] dig year вне диапазона | year=%s", year)
        if year_to is not None:
            if year is not None and year_to < year:
                return json.dumps({
                    "status": "unsupported", "reason": "invalid_period",
                    "message": f"период задан неверно: year_to ({year_to}) "
                               f"раньше year ({year}); нужен year <= year_to"},
                    ensure_ascii=False)
            start = bounds[0] if bounds else 0
            bounds = (start, self._year_bounds(year_to)[1])
        person = self._dig_person_text(arguments.get("person"))
        # P0-DELTA (дефект 4): единый резолв субъекта (Telegram uid →
        # «me/self» = uid говорящего → алиас/имя set-семантикой, дубликаты
        # имён обнаруживаются). Ненайден/неоднозначен → честный unsupported:
        # фильтр автора НЕ исчезает молча и имя не превращается в OR-токены
        # (чужие сообщения не выдаются за сообщения субъекта).
        person_uid = None
        person_terms: list[str] = []
        if person is not None:
            person_uid, person_detail, person_terms = \
                self._resolve_person_identity(person, ctx)
            if person_uid is None:
                return self._identity_unsupported_payload(
                    "dig_into_lore", "person", person, person_detail)
            # каноническое имя резолвенного uid — в name-формы для
            # facts/target_user-фильтров (uid в тексте не встречается).
            canonical = self._resolve_name(
                {"user_id": person_uid, "author_name": ""})
            for word in keywords(canonical):
                if word and word not in person_terms:
                    person_terms.append(word)
        tokens = keywords(query)
        # Имена-формы (person) расширяют запрос OR-токенами (spec п.2).
        merged = list(dict.fromkeys(tokens + person_terms))
        # MCA-15 (T-4926/T-4927, ADR-1028-12 D1/D3): K1 ON — измерение
        # строится ТОЛЬКО по явным токенам запроса и person-формам;
        # graph-expansion — кандидаты для примеров (через `retrieve()`), НЕ
        # условие измерения. K1 OFF — прежний merged (байт-паритет).
        k1_stats = mca_gates.chat_statistics_enabled()
        # major-2(б): имена из граф-обхода (BFS по nodes/edges глубиной
        # limits.dig_graph_hop_depth; фолбэк target_user) — источник ИМЁН
        # для FTS (spec п.4; best-effort, пусто при любой ошибке).
        graph_names = await self._dig_graph_names(
            ctx, person_terms if person is not None else tokens)
        if graph_names and not k1_stats:
            for name in graph_names:
                for word in keywords(name):
                    if len(word) >= 3 and word not in merged:
                        merged.append(word)
                if len(merged) >= 40:
                    break
        # Условие измерения: K1 ON — без graph-expansion; K1 OFF — как было.
        measurement_tokens = (list(dict.fromkeys(tokens + person_terms))
                              if k1_stats else list(merged))

        # SXR-C2-01: заводской потолок 3500 не применяется; только явная
        # операторская политика (`limits.dig_max_symbols`), иначе — целиком.
        dig_max_symbols = _dig_result_budget()
        max_snippets = int(hot.get("limits.dig_max_snippets",
                                   settings.DIG_MAX_SNIPPETS)
                           or settings.DIG_MAX_SNIPPETS)
        max_facts = int(hot.get("limits.dig_max_facts",
                                settings.DIG_MAX_FACTS)
                        or settings.DIG_MAX_FACTS)

        msg_lines: list[str] = []
        fact_lines: list[str] = []
        seen_texts: set[str] = set()
        stage_error = None
        count_status = "ok"
        total_mentions = 0
        mentions_by_authors: dict[str, int] = {}
        authors_list: list[dict] = []
        first_seen = None
        last_seen = None
        if not merged:
            if k1_stats:
                return self._dig_not_found(query, stats_block={
                    "status": "unsupported", "value": None,
                    "unit": "messages", "method": "", "method_label": "",
                    "scope": {"chat_id": ctx.chat_id,
                              "corpus": "smart_messages"},
                    "coverage": "unknown", "reason": "stats_unsupported"})
            return self._dig_not_found(query)
        # (в) mode messages/both: FTS5 по smart_messages (search_long_term) +
        #     пост-фильтр периода/user_id; рендер «[Имя YYYY-MM-DD]: текст».
        if mode in ("messages", "both"):
            try:
                # P0-DELTA (дефекты 2-3): фильтры окна/автора — В SQL ДО
                # LIMIT (top-40 по rank больше не теряет старые периоды и
                # сообщения персоны); пост-фильтры ниже — страховка для
                # memory-заглушек без SQL-фильтров. Новые kwargs — только
                # при заданном фильтре (дефолтный вызов прежний).
                dig_search_kwargs: dict = {}
                if bounds:
                    dig_search_kwargs["since_ts"] = bounds[0]
                    dig_search_kwargs["until_ts"] = bounds[1]
                    # VMQ-MEM (дефект 3 измерения 2.58.179): окно периода
                    # обслуживается bounded-планом (`order="time"`: диапазон
                    # `idx_smart_messages_chat_ts` + один проход doclist'ов
                    # FTS). Rank-план читал content-таблицу на КАЖДОЕ
                    # совпадение корпуса и на 2,07 млн сообщений не
                    # укладывался в бюджет запроса. Порядок тогда — по
                    # времени; это названо в payload (`coverage.sampling`).
                    dig_search_kwargs["order"] = "time"
                if person_uid is not None:
                    dig_search_kwargs["author_ids"] = (person_uid,)
                rows = await self.deps.memory.search_long_term(
                    ctx.chat_id, merged, limit=_MEMORY_FTS_LIMIT,
                    **dig_search_kwargs)
                rows = [dict(row) for row in rows]     # T-678: aiosqlite.Row
                for row in rows:
                    ts = int(row.get("timestamp") or 0)
                    if bounds and not (bounds[0] <= ts <= bounds[1]):
                        continue
                    if person_uid is not None and \
                            int(row.get("user_id") or 0) != person_uid:
                        continue
                    text = str(row.get("text") or "").strip()
                    if not text or text in seen_texts:
                        continue
                    seen_texts.add(text)
                    name = self._resolve_name(row)
                    # 10.20 (БЛОК 2.8, ADR-1020-2 п.2): канонический рендер
                    # строки контекста (§2.2, kind="msg") — дата ВРЕМЯ | автор
                    # | ID (tg:→msg:) | Переслано.
                    item_id = resolve_item_id(
                        tg_message_id=row.get("tg_message_id"),
                        message_id=row.get("id"))
                    forward_source = (row.get("forward_source")
                                      if row.get("is_forward") else None)
                    if _speech is not None and speech_projection_enabled():
                        msg_lines.append(format_speech_item(
                            ts=ts, author=name,
                            author_uid=row.get("user_id"), item_id=item_id,
                            forward_source=forward_source, text=text,
                            kind="msg", projection=_speech))
                    else:
                        msg_lines.append(format_context_item(
                            ts=ts, author=name, item_id=item_id,
                            forward_source=forward_source, text=text,
                            kind="msg"))
                    if len(msg_lines) >= max_snippets:
                        break
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                stage_error = f"{type(exc).__name__}"
                logger.warning("[tools] dig messages failed | query=%r | "
                               "error=%s", query, stage_error, exc_info=True)
        # MCA-15 (T-4927, L-MCA07-5): graph-expansion — кандидаты ТОЛЬКО
        # через единую точку mca-07 `retrieve()`; второй комбинированный
        # retrieval не создаётся, условие измерения НЕ меняется.
        if k1_stats and graph_names and mode in ("messages", "both"):
            try:
                from services import chat_statistics as _cs
                expansion = await _cs.collect_candidates(
                    getattr(self.deps.memory, "db", None), self.deps.memory,
                    chat_id=ctx.chat_id, query=query,
                    top_k=max(1, max_snippets), mode="history",
                    time_from=bounds[0] if bounds else None,
                    time_to=bounds[1] if bounds else None,
                    participants=((person_uid,) if person_uid is not None
                                  else ()))
                for cand in expansion.candidates or ():
                    if len(msg_lines) >= max_snippets:
                        break
                    if cand.entity_type != "message" or not cand.preview:
                        continue
                    if person_uid is not None and cand.author_id is not None \
                            and int(cand.author_id) != person_uid:
                        continue
                    text = str(cand.preview).strip()
                    if not text or text in seen_texts:
                        continue
                    seen_texts.add(text)
                    if _speech is not None and speech_projection_enabled():
                        msg_lines.append(format_speech_item(
                            ts=cand.sent_at,
                            author=self._resolve_name(
                                {"user_id": cand.author_id,
                                 "author_name": ""}),
                            author_uid=cand.author_id,
                            item_id=cand.id, text=text, kind="msg",
                            projection=_speech))
                    else:
                        msg_lines.append(format_context_item(
                            ts=cand.sent_at,
                            author=self._resolve_name(
                                {"user_id": cand.author_id, "author_name": ""}),
                            item_id=cand.id, text=text, kind="msg"))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("[tools] dig expansion candidates failed | "
                               "error=%s", type(exc).__name__)
        # (г) mode facts/both: FTS по graph_facts (v7-совместимо: колонки v8
        #     не используются); пост-фильтр периода и target_user (person).
        if mode in ("facts", "both"):
            try:
                db = getattr(self.deps.memory, "db", None)
                if db is not None and hasattr(db, "search_graph_facts_fts"):
                    from services.summary_memory import (
                        _stale_suffix,
                        build_fts_query,
                    )
                    match = build_fts_query(merged)
                    if match:
                        # F2/T-1426 (spec §2): dig_into_lore — прямое копание,
                        # архивные beliefs участвуют (include_archived=True).
                        rows = await db.search_graph_facts_fts(
                            ctx.chat_id, match,
                            limit=max_facts * 3,
                            now_ts=int(time.time()),
                            include_direct_reply=False,
                            include_archived=True)
                        seen_facts: set[str] = set()
                        for row in (dict(r) for r in rows):
                            ts = int(row.get("rag_ts") or 0)
                            if bounds and not (bounds[0] <= ts <= bounds[1]):
                                continue
                            if person is not None:
                                target = str(row.get("target_user") or "").strip()
                                if not target or not any(
                                        term in target.casefold()
                                        for term in person_terms):
                                    continue
                            text = str(row.get("fact") or "").strip()
                            if not text or text in seen_facts:
                                continue
                            seen_facts.add(text)
                            # 10.20 (БЛОК 2.8, ADR-1020-2 п.2): единый
                            # канонический рендер факта (§2.2, kind="fact"):
                            # «[ММ.ГГГГ | Автор | fact:ID]: текст (+ устарело)».
                            # Автор — target_user строки (R16, не выдумываем).
                            # P0-DELTA (дефект 5/provenance): метка
                            # происхождения — пересказ/вывод бота не
                            # выдаются за дословные сообщения и независимые
                            # свидетельства; архивные убеждения помечены.
                            ts_render = ts if ts else None
                            if _speech is not None and \
                                    speech_projection_enabled():
                                line = format_speech_item(
                                    ts=ts_render,
                                    author=row.get("target_user"),
                                    item_id=resolve_item_id(
                                        fact_id=row.get("id")),
                                    text=text, kind="fact",
                                    stale=bool(_stale_suffix(ts_render)),
                                    projection=_speech)
                            else:
                                line = format_context_item(
                                    ts=ts_render,
                                    author=row.get("target_user"),
                                    item_id=resolve_item_id(
                                        fact_id=row.get("id")),
                                    text=text, kind="fact",
                                    stale=bool(_stale_suffix(ts_render)))
                            if str(row.get("status") or "") \
                                    == "archived_belief":
                                line = f"{line} (архивное убеждение)"
                            elif str(row.get("status") or "") \
                                    == "archived_fact":
                                # P0-квота: вытеснено квотой без удаления —
                                # в историческом копании помечаем как архив.
                                line = f"{line} (архивный факт)"
                            fact_lines.append(
                                f"{self._fact_origin_label(row)} {line}")
                            if len(fact_lines) >= max_facts:
                                break
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                stage_error = f"{type(exc).__name__}"
                logger.warning("[tools] dig facts failed | query=%r | "
                               "error=%s", query, stage_error, exc_info=True)
        # (д) 10.20 (БЛОК 2.8, ADR-1020-2 п.2): агрегация упоминаний по
        # авторам — GROUP BY в SQL, имя резолвится тем же R16-каскадом
        # (_resolve_name). Считается по окну year (since/until).
        # MCA-15 (T-4926): K1 ON — счётчик применяет ТЕ ЖЕ фильтры, что
        # сниппеты (person_uid, окно года); graph-expansion в измерение НЕ
        # входит; ошибка счётчика — отдельный статус `stats_count_error`,
        # НЕ ноль (A40); ключ автора — канонический user_id, имя — подпись.
        if mode in ("messages", "both") and merged:
            try:
                db = getattr(self.deps.memory, "db", None)
                counter = getattr(
                    db, "search_messages_fts_count_by_author", None)
                from services.summary_memory import build_fts_query
                match = build_fts_query(measurement_tokens)
                if callable(counter) and match:
                    counter_kwargs = {}
                    if k1_stats and person_uid is not None:
                        counter_kwargs["author_ids"] = (person_uid,)
                    stats = await counter(
                        ctx.chat_id, match,
                        since_ts=bounds[0] if bounds else 0,
                        until_ts=bounds[1] if bounds else 0,
                        **counter_kwargs)
                    total_mentions = int(stats.get("count") or 0)
                    if k1_stats:
                        by_id: dict = {}
                        for entry in stats.get("by_author") or []:
                            uid = entry.get("user_id")
                            label = self._resolve_name(entry)
                            key = (int(uid) if uid is not None
                                   else ("unknown", label))
                            item = by_id.get(key)
                            if item is None:
                                by_id[key] = {
                                    "user_id": uid, "label": label,
                                    "count": int(entry.get("count") or 0)}
                            else:
                                item["count"] += int(
                                    entry.get("count") or 0)
                        authors_list = sorted(
                            by_id.values(),
                            key=lambda a: (-a["count"], str(a["label"])))
                    else:
                        for entry in stats.get("by_author") or []:
                            name = self._resolve_name(entry)
                            mentions_by_authors[name] = (
                                mentions_by_authors.get(name, 0)
                                + int(entry.get("count") or 0))
                    first_seen = _format_timestamp(stats.get("first_seen"))
                    last_seen = _format_timestamp(stats.get("last_seen"))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                count_status = "error"
                logger.warning("[tools] dig count failed | query=%r | "
                               "error=%s", query, type(exc).__name__)

        def _dig_coverage() -> dict:
            """Честное покрытие показа (VMQ-MEM, дефект 3): чем именно
            сформирован срез сниппетов и обрезан ли он счётчиком периода."""
            return {
                "messages_total": int(total_mentions),
                "messages_shown": len(msg_lines),
                "facts_shown": len(fact_lines),
                # Без периода сниппеты — верх по релевантности (bm25 FTS5).
                # С периодом запрос идёт bounded-планом по времени
                # (`search_messages_fts(order="time")`: стоимость ∝ окну, а не
                # match-set корпуса) — порядок тогда «последние совпадения
                # периода», и это названо, а не выдано за релевантность.
                "sampling": ("window_scan_by_time" if bounds
                             else "top_by_relevance"),
                "truncated": bool(total_mentions
                                  and len(msg_lines) < int(total_mentions)),
            }

        if k1_stats:
            from services import chat_statistics as _cs
            if mode == "facts":
                # Режим facts не измеряет сообщения: честный unsupported,
                # а не ложный ноль.
                stats_block = {
                    "status": "unsupported", "value": None,
                    "unit": "messages", "method": "", "method_label": "",
                    "scope": {"chat_id": ctx.chat_id,
                              "corpus": "smart_messages"},
                    "coverage": "unknown", "reason": "stats_unsupported",
                }
            else:
                stats_block = {
                    "status": ("error" if count_status == "error" else "ok"),
                    "value": (None if count_status == "error"
                              else int(total_mentions)),
                    "unit": "messages",
                    "method": _cs.FTS_PREFIX_OR_METHOD,
                    "method_label": _cs.method_label(_cs.MATCH_PREFIX),
                    "scope": {"chat_id": ctx.chat_id,
                              "corpus": "smart_messages",
                              "since_ts": bounds[0] if bounds else None,
                              "until_ts": bounds[1] if bounds else None,
                              "person_user_id": person_uid},
                    "coverage": "known_complete",
                    "reason": ("stats_count_error"
                               if count_status == "error" else None),
                }
            # T-4929/T-4934 (D4/D7): измерение dig регистрируется как
            # MetricResult (источник NumericClaim хода) и видно в
            # диагностике; ошибка счётчика — value=None (без claim), ноль —
            # только после успешного расчёта области.
            self._register_dig_measurement(
                ctx, stats_block, measurement_tokens, person_uid, bounds)
            has_material = bool(msg_lines or fact_lines)
            if not has_material and count_status == "error":
                if stage_error:
                    return (f"ОШИБКА dig_into_lore: этап поиска не выполнен "
                            f"({stage_error})")
                result = {
                    "status": "error",
                    "stats": stats_block,
                    "authors": authors_list,
                    "first_seen": first_seen or None,
                    "last_seen": last_seen or None,
                    "snippets": msg_lines,
                    "facts": fact_lines,
                    "message": "счётчик недоступен — число не публикуется",
                }
                return _dig_json_payload(result, dig_max_symbols)
            if not has_material and not total_mentions:
                if stage_error:
                    return (f"ОШИБКА dig_into_lore: этап поиска не выполнен "
                            f"({stage_error})")
                return self._dig_not_found(query, stats_block=stats_block)
            result = {
                "status": ("partial" if count_status == "error" else "ok"),
                "stats": stats_block,
                "authors": authors_list,
                "first_seen": first_seen or None,
                "last_seen": last_seen or None,
                # P0-DELTA (дефект 3): честное покрытие показа — счётчик
                # корпус-полный, сниппеты/факты — верх по релевантности;
                # показанное не выдаётся за весь корпус.
                "coverage": _dig_coverage(),
                "snippets": msg_lines,
                "facts": fact_lines,
            }
            return _dig_json_payload(result, dig_max_symbols)
        if not msg_lines and not fact_lines and not total_mentions:
            if stage_error:
                return (f"ОШИБКА dig_into_lore: этап поиска не выполнен "
                        f"({stage_error})")
            return self._dig_not_found(query)
        result = {
            "total_mentions": total_mentions,
            "mentions_by_authors": mentions_by_authors,
            "first_seen": first_seen or None,
            "last_seen": last_seen or None,
            # P0-DELTA (дефект 3): честное покрытие показа (см. K1-ветку).
            "coverage": _dig_coverage(),
            "snippets": msg_lines,
            "facts": fact_lines,
        }
        return _dig_json_payload(result, dig_max_symbols)

    # ── F8 (раунд 10.15, ADR-1015-3): новые инструменты ──────────────

    async def _summarize_video(self, arguments: dict, ctx: ToolContext) -> str:
        """Выжимка видео (F14, ADR-1024-15 §2.3/§4.5; UPD5 — только
        саммаризация, без `mode`). Источник: http(s)-`url` → ссылочный путь
        (YouTube → каскад; иная ссылка → мультимодальная выжимка); иначе
        нативное видео из `ctx.native_media` (видео-document) → tmp →
        публикация `media_share` + L1/L2 → STT-фолбэк выжимки. Нет источника →
        понятная ОШИБКА. Результат НЕ усечён собственным потолком (SXR-C2-01):
        выжимка отдаётся целиком. R17: URL/пути не логируются."""
        source, url, native = self._resolve_tool_source(arguments, ctx)
        if source is None:
            # F14 §2.5: OFF → прежняя (до-F14) строка ошибки; ON → понятная
            # «нет источника» (нужна ссылка или видео из реплая).
            if not _native_tools_enabled():
                return "ОШИБКА summarize_video: некорректная ссылка"
            return ("ОШИБКА summarize_video: нет источника "
                    "(нужна ссылка или видео из реплая)")
        service = self.deps.video
        if service is None:
            return "ОШИБКА summarize_video: сервис недоступен"
        try:
            if source == "link":
                text = await asyncio.wait_for(
                    self._video_summary(service, url, ctx),
                    timeout=_SUMMARIZE_TOOL_TIMEOUT)
            else:
                text = await asyncio.wait_for(
                    self._video_native_summary(service, ctx, native),
                    timeout=_SUMMARIZE_TOOL_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning("[tools] summarize_video timeout | source=%s",
                           source)
            return "ОШИБКА summarize_video: timeout"
        except Exception as exc:
            logger.warning("[tools] summarize_video failed | source=%s | "
                           "error=%s", source, type(exc).__name__)
            return f"ОШИБКА summarize_video: {type(exc).__name__}"
        text = str(text or "").strip()
        if not text:
            return "ОШИБКА summarize_video: пустой результат"
        return text

    @staticmethod
    async def _video_transcript(service, url: str) -> str:
        """Субтитры YouTube БЕЗ потолка (`0` = весь текст). F14 сохраняет
        хелпер для F19 (`transcribe_video`); ссылочный STT/direct — зона F19."""
        video_id = extract_youtube_video_id(url)
        if video_id is None:
            raise ValueError("transcript доступен только для YouTube")
        return await service.engine.fetch_transcript(
            video_id, 0, on_retry=None)

    @staticmethod
    async def _video_summary(service, url: str, ctx: ToolContext) -> str:
        """Ссылочная выжимка: YouTube → каскад выжимки по video_id;
        прямая/платформа → мультимодальная выжимка по video_url."""
        video_id = extract_youtube_video_id(url)
        if video_id is not None:
            return await service.summarize_cascade(video_id,
                                                   chat_id=ctx.chat_id)
        return await service.summarize_media_url(chat_id=ctx.chat_id,
                                                 video_url=url)

    async def _video_native_summary(self, service, ctx: ToolContext,
                                    native) -> str:
        """Нативная выжимка (F14, ADR-1024-15 §2.3): tmp-файл → публикация
        `media_share` → L1/L2 (`summarize_media_url`); при недоступности/пустом
        результате — STT-фолбэк выжимки (`deps.transcriber` +
        `summarize_transcript`). tmp чистится в finally. R17: без URL/путей."""
        path = None
        text = ""
        try:
            path = await native_media.download_to_tmp(
                ctx.bot, native, timeout=_DOWNLOAD_TOOL_TIMEOUT)
            video_client = getattr(service, "video_client", None)
            if (video_client is not None
                    and getattr(video_client, "available", False)
                    and media_share.enabled()):
                ttl = int(hot.get("limits.media_share_ttl_seconds",
                                  settings.MEDIA_SHARE_TTL_SECONDS) or 0)
                ticket = await media_share.publish_media_file(str(path), ttl)
                if ticket is not None:
                    try:
                        text = await service.summarize_media_url(
                            chat_id=ctx.chat_id, video_url=ticket.abs_url,
                            label="tg-file")
                    except Exception as exc:
                        logger.warning("[tools] native summarize L1/L2 "
                                       "unavailable — STT fallback | error=%s",
                                       type(exc).__name__)
                        text = ""
                    finally:
                        await media_share.delete_file(ticket.file_id)
            if not str(text or "").strip():
                transcript = await self._native_stt(path, native)
                text = await service.summarize_transcript(
                    chat_id=ctx.chat_id, transcript=transcript)
            return text
        finally:
            if path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass

    async def _native_stt(self, path, native) -> str:
        """STT нативного видео-файла (F14): `deps.transcriber.transcribe_voice`
        с видео-расширением; нет сервиса → RuntimeError (dispatch → ОШИБКА).
        Таймаут — паритет youtube (`limits.video_stt_timeout_seconds`)."""
        transcriber = getattr(self.deps, "transcriber", None)
        if transcriber is None:
            raise RuntimeError("transcriber unavailable")
        ext = native_media.media_suffix(native).lstrip(".") or "mp4"
        timeout = float(hot.get("limits.video_stt_timeout_seconds",
                                settings.VIDEO_STT_TIMEOUT_SECONDS)
                        or settings.VIDEO_STT_TIMEOUT_SECONDS)
        return await transcriber.transcribe_voice(
            str(path), ext, timeout=timeout)

    # ── F19 (раунд 10.24, ADR-1024-20): transcribe_video (сырой текст) ──

    async def _transcribe_video(self, arguments: dict,
                                ctx: ToolContext) -> str:
        """Сырая транскрибация (F19, ADR-1024-20 §2.2/§2.5): дословный текст
        БЕЗ пересказа. Источник: http(s)-``url`` → ссылочный путь (YouTube →
        субтитры raw, иначе download+STT); иначе нативное медиа из
        ``ctx.native_media`` (video/document/voice/video_note) → fetch → STT.
        Нет источника → понятная ОШИБКА. Результат НЕ усечён собственным
        потолком (SXR-C2-01): транскрипт отдаётся целиком. НИКОГДА не бросает
        (контракт dispatch). R17: только
        ``source``/``kind``/``out_chars``/``error=<Class>``."""
        source, url, native = self._resolve_tool_source(
            arguments, ctx, kinds=native_media.MEDIA_KINDS)
        if source is None:
            return ("ОШИБКА transcribe_video: нет источника "
                    "(нужна ссылка или медиа из реплая)")
        kind = getattr(native, "kind", "") if source == "native" else "link"
        try:
            if source == "link":
                text = await asyncio.wait_for(
                    self._link_transcript(url),
                    timeout=_SUMMARIZE_TOOL_TIMEOUT)
            else:
                text = await asyncio.wait_for(
                    self._native_transcript(ctx, native),
                    timeout=_SUMMARIZE_TOOL_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning("[tools] transcribe_video timeout | source=%s | "
                           "kind=%s", source, kind)
            return "ОШИБКА transcribe_video: timeout"
        except Exception as exc:
            logger.warning("[tools] transcribe_video failed | source=%s | "
                           "kind=%s | error=%s", source, kind,
                           type(exc).__name__)
            return f"ОШИБКА transcribe_video: {type(exc).__name__}"
        text = str(text or "").strip()
        if not text:
            logger.info("[tools] transcribe_video | source=%s | kind=%s | "
                        "out_chars=0", source, kind)
            return "ОШИБКА transcribe_video: пустой результат"
        logger.info("[tools] transcribe_video | source=%s | kind=%s | "
                    "out_chars=%d", source, kind, len(text))
        return text

    async def _link_transcript(self, url: str) -> str:
        """Ссылочный путь: YouTube → субтитры raw (cap); при недоступности
        субтитров (или для direct/platform) → download+STT. R17: без URL в
        логах (только класс ошибки)."""
        video_id = extract_youtube_video_id(url)
        if video_id is not None and self.deps.video is not None:
            try:
                return await self._video_transcript(self.deps.video, url)
            except Exception as exc:
                logger.warning(
                    "[tools] transcribe_video subtitles unavailable — "
                    "download+STT | error=%s", type(exc).__name__)
        return await self._link_stt(url)

    async def _link_stt(self, url: str) -> str:
        """direct/platform (и YouTube-фолбэк): download → STT raw. tmp-файл
        удаляется в finally. R17: без URL/путей в логах."""
        downloader = getattr(self.deps, "downloader", None)
        if downloader is None:
            raise RuntimeError("downloader unavailable")
        path = await asyncio.wait_for(
            downloader.download(url, None), timeout=_DOWNLOAD_TOOL_TIMEOUT)
        try:
            return await self._stt_media(path, _path_ext(path))
        finally:
            try:
                path.unlink(missing_ok=True)
            except (OSError, AttributeError):
                pass

    async def _native_transcript(self, ctx: ToolContext, native) -> str:
        """Нативный путь (F19): ``download_to_tmp`` → STT raw. tmp чистится в
        finally. R17: без file_id/путей в логах."""
        path = None
        try:
            path = await native_media.download_to_tmp(
                ctx.bot, native, timeout=_DOWNLOAD_TOOL_TIMEOUT)
            return await self._stt_media(
                path, native_media.media_suffix(native).lstrip(".") or "mp4")
        finally:
            if path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass

    async def _stt_media(self, path, ext: str) -> str:
        """STT файла ``deps.transcriber`` (F19): нет сервиса → RuntimeError
        (dispatch → ОШИБКА). Таймаут — паритет youtube
        (``limits.video_stt_timeout_seconds``)."""
        transcriber = getattr(self.deps, "transcriber", None)
        if transcriber is None:
            raise RuntimeError("transcriber unavailable")
        timeout = float(hot.get("limits.video_stt_timeout_seconds",
                                settings.VIDEO_STT_TIMEOUT_SECONDS)
                        or settings.VIDEO_STT_TIMEOUT_SECONDS)
        return await transcriber.transcribe_voice(str(path), ext,
                                                  timeout=timeout)

    # ── fetch_article (A2, раунд 10.26, ADR-1026-15 D5) ──────────────────

    async def _fetch_article(self, arguments: dict, ctx: ToolContext) -> str:
        """Извлечение статьи по URL → JSON (ADR-1026-15 D5 + v3 §4.3/§4.4).

        Сохранены прежние ключи (`status,url,source_id,chars,truncated,
        markdown[,title]`), добавлены: ``excerpt_chars, line_range,
        selected_by, sections, remainder_chars, budget_chars, budget_source,
        effective_limit, full_source_pointer, read_level, total_chars,
        published_at, published_at_source, source_kind, links, links_source,
        short_content``.

        Отличия (P0, `limits-audit.md` №2/№4/№6):
          * извлечение до `article_extract_ceiling` (класс C), а не до 8000 —
            нужный раздел после 8k достижим (сценарий 37);
          * доставка — section selection по терминам claim (`terms`) либо по
            явным `section`/`offset` (догрузка остатка тем же инструментом);
          * `truncated` = есть `remainder_chars`, а не «chars >= 8000»;
          * `full_source_pointer` и `line_range` — отдельные поля, поэтому
            обрезка не ломает указатель на полный источник (§4.4).

        Один экземпляр текста в payload: ``markdown`` — доставленная выдержка.
        Дублировать её в ``excerpt`` значило бы удвоить tool-payload в окне
        модели; эквивалент по информации дают ``excerpt_chars``,
        ``line_range`` и ``selected_by`` (см. отчёт w13).
        НИКОГДА не бросает (контракт dispatch). R17: в логи — только
        ``source``/``chars``/класс ошибки, без URL/текста/заголовка."""
        args = arguments if isinstance(arguments, dict) else {}
        raw_url = str(args.get("url") or "").strip()
        source = "argument"
        if raw_url:
            candidates = extract_urls(raw_url)    # reuse smartmodule_urls
            url = candidates[0] if candidates else ""
        else:
            source = "context"
            url = str(getattr(ctx, "resolved_url", "") or "").strip()
        if not url:
            # Честный no_url: нет ссылки в аргументах и однозначной в контексте.
            return json.dumps({"status": "error", "error": "no_url",
                               "reason": "no_url", "retryable": False},
                              ensure_ascii=False)
        source_id = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
        extractor = getattr(self.deps, "extractor", None)
        if extractor is None:
            return json.dumps({"status": "error",
                               "error": "service_unavailable",
                               "reason": "service_unavailable",
                               "retryable": False,
                               "url": url, "source_id": source_id},
                              ensure_ascii=False)
        claim_keys = self._claim_keys(ctx, args)
        bypass = self._reuse_bypass(args, ctx)
        chat_id = getattr(ctx, "chat_id", None)
        if claim_keys and not bypass:
            for key in claim_keys:
                record = source_reuse.lookup(key, scope="public",
                                              chat_id=chat_id)
                if record is None:
                    continue
                # §3.4: Writer получает ТУ ЖЕ выдержку; источник не перечитывается.
                reused_payload = {
                    "status": "ok", "url": record.url or url,
                    "source_id": record.source_id or source_id,
                    "chars": len(record.snippet), "truncated": True,
                    "markdown": record.snippet,
                    "excerpt_chars": len(record.snippet),
                    "selected_by": "reuse",
                    "remainder_chars": max(
                        0, int(record.full_source_pointer.get("total_chars") or 0)
                        - len(record.snippet)),
                    "read_level": record.read_level,
                    "source_kind": record.source_kind,
                    "published_at": record.published_at,
                    "published_at_source": record.published_at_source,
                    "full_source_pointer": dict(record.full_source_pointer or {}),
                    "reused": True, "reuse": source_reuse.reuse_line(record),
                    "budget_source": "reuse", "network_calls": 0,
                }
                bucket = getattr(ctx, "evidence_limits", None)
                if isinstance(bucket, list):
                    bucket.append({
                        "tool": "fetch_article", "stage": "retrieve",
                        "reused": True, "network_calls": 0,
                        "source_read_level": record.read_level,
                        "limit_source": "reuse", "effective_limit": 0,
                        "used": len(record.snippet),
                        "total": int(record.full_source_pointer.get(
                            "total_chars") or 0),
                        "truncated": False, "why": "",
                        "retrievable_remainder": reused_payload[
                            "remainder_chars"], "unit": "chars"})
                logger.info("[tools] fetch_article reuse | read=%s | chars=%d",
                            record.read_level, len(record.snippet))
                return json.dumps(reused_payload, ensure_ascii=False)
        window = self._evidence_window("article", ctx)
        ceiling, ceiling_source = auto_budget.article_extract_ceiling()
        started = time.monotonic()
        try:
            fetch = getattr(extractor, "extract_document", None)
            document = None
            if callable(fetch):
                candidate = await asyncio.wait_for(
                    fetch(url, ceiling=ceiling), timeout=_ARTICLE_TOOL_TIMEOUT)
                from services.web_content_extractor import ExtractedDocument
                if isinstance(candidate, ExtractedDocument):
                    document = candidate
            if document is None:
                # Совместимость: экстрактор без document-режима (двойники в
                # тестах, внешние обёртки) → прежний вход `extract`.
                from services.web_content_extractor import ExtractedDocument
                raw_text = await asyncio.wait_for(
                    extractor.extract(url, ceiling),
                    timeout=_ARTICLE_TOOL_TIMEOUT)
                text_value = raw_text if isinstance(raw_text, str) else ""
                document = ExtractedDocument(
                    url=url, text=text_value,
                    total_chars=len(text_value), ceiling=ceiling)
        except asyncio.TimeoutError:
            logger.warning("[tools] fetch_article timeout | source=%s", source)
            return json.dumps({"status": "error", "error": "timeout",
                               "reason": "deadline_exceeded", "retryable": True,
                               "url": url, "source_id": source_id},
                              ensure_ascii=False)
        except WebContentExtractionFailedException as exc:
            logger.warning("[tools] fetch_article failed | source=%s | error=%s",
                           source, type(exc).__name__)
            # MCA-11 (D1/T-4948, M-MCA02-3): SafeFetchError code/stage/
            # retryable → ToolResult через out-of-band сигнал (payload
            # модельно-видимого канала не меняется).
            safe = getattr(exc, "safe_error", None)
            if safe is not None:
                _tool_result.set_signal(ctx, {
                    "error_code": str(getattr(safe, "code", "") or ""),
                    "stage": str(getattr(safe, "stage", "") or ""),
                    "reason": str(getattr(safe, "reason", "") or ""),
                    "retryable": bool(getattr(safe, "retryable", False)),
                })
            # Сценарий 9: честная деградация с различимой причиной — никогда
            # «источник не существует»/фантомный URL/неверная причина.
            payload = {"status": "error", "error": "extract_failed",
                       "reason": ("destination_blocked"
                                  if getattr(safe, "code", "") in
                                  ("destination_blocked", "metadata_endpoint_blocked",
                                   "redirect_blocked") else
                                  "source_unavailable"),
                       "retryable": bool(getattr(safe, "retryable", False)),
                       "url": url, "source_id": source_id}
            if safe is not None and getattr(safe, "code", ""):
                payload["safe_error_code"] = str(safe.code)
            return json.dumps(payload, ensure_ascii=False)
        except Exception as exc:
            logger.warning("[tools] fetch_article failed | source=%s | error=%s",
                           source, type(exc).__name__)
            return json.dumps({"status": "error", "error": type(exc).__name__,
                               "reason": "source_unavailable",
                               "retryable": True,
                               "url": url, "source_id": source_id},
                              ensure_ascii=False)
        markdown_full = str(getattr(document, "text", "") or "")
        total_chars = int(getattr(document, "total_chars", 0)
                          or len(markdown_full))
        if not markdown_full.strip():
            return json.dumps({"status": "error", "error": "empty",
                               "reason": "no_relevant_results",
                               "retryable": False,
                               "url": url, "source_id": source_id},
                              ensure_ascii=False)
        terms = self._article_terms(args, ctx)
        excerpt = select_excerpt(
            markdown_full, budget_chars=window.effective_limit, terms=terms,
            section=args.get("section"), offset=args.get("offset"))
        delivered = excerpt.text
        # Остаток: внутри извлечённого документа (достижим тем же инструментом
        # через offset) ЛИБО потерянный на extraction-ceiling'е (недостижим).
        retrievable = int(excerpt.remainder_chars or 0)
        remainder = max(retrievable, max(0, total_chars - int(excerpt.end or 0)))
        extraction_truncated = bool(
            getattr(document, "truncated_at_extraction", False))
        pointer = build_source_pointer(
            url, source_id, offset=int(excerpt.end or 0),
            total_chars=total_chars, line_range=excerpt.line_range)
        read_level = (source_reuse.READ_LEVEL_SELECTED
                      if (excerpt.selected_by != "whole" or remainder)
                      else source_reuse.READ_LEVEL_PARSED)
        try:
            from services.search_aggregator import classify_source_kind
            source_kind = str(classify_source_kind(url) or "")
        except Exception:      # pragma: no cover - защитная ветка
            source_kind = ""
        sections = list(excerpt.sections or ())[:40]
        payload = {
            "status": "ok", "url": url, "source_id": source_id,
            "chars": len(delivered), "truncated": bool(remainder),
            "markdown": delivered,
            # ── v3: выдержка, provenance и достижимый остаток ────────────
            "excerpt_chars": len(delivered),
            "line_range": [int(excerpt.line_range[0]),
                           int(excerpt.line_range[1])],
            "selected_by": excerpt.selected_by,
            "sections": sections,
            "sections_total": len(excerpt.sections or ()),
            "remainder_chars": remainder,
            "budget_chars": int(window.budget_chars),
            "budget_source": window.source,
            "effective_limit": int(window.effective_limit),
            "window_source": window.window_source,
            "capacity_source": window.capacity_source,
            "full_source_pointer": pointer,
            "read_level": read_level,
            "total_chars": total_chars,
            "extraction_ceiling": int(getattr(document, "ceiling", 0) or 0),
            "extraction_ceiling_source": ceiling_source,
            "truncated_at_extraction": extraction_truncated,
            # v3 (review fix): «сколько осталось в источнике» и «сколько из
            # этого можно добрать тем же инструментом» — разные числа; при
            # extraction-ceiling'е разница честно видна.
            "remainder_retrievable_chars": retrievable,
            "short_content": bool(getattr(document, "short_content", False)),
            "provider": str(getattr(document, "provider", "") or ""),
            "source_kind": source_kind,
            "published_at": str(getattr(document, "published_at", "") or ""),
            "published_at_source": str(
                getattr(document, "published_at_source", "") or ""),
            "links_source": str(getattr(document, "links_source", "")
                                or "unavailable"),
            "links": list(getattr(document, "links", ()) or ())[:20],
            "latency_ms": int((time.monotonic() - started) * 1000),
        }
        title = self._article_title(delivered)
        if title:
            payload["title"] = title
        self._record_limit(
            ctx, "fetch_article",
            Truncation(
                text=delivered, effective_limit=window.effective_limit,
                source=window.source, used=len(delivered), total=total_chars,
                truncated=bool(remainder),
                why=("over_window" if retrievable else
                     ("extraction_ceiling"
                      if extraction_truncated else "")),
                retrievable_remainder=retrievable, unit="chars"),
            stage="retrieve",
            extra={"window_source": window.window_source,
                   "capacity_source": window.capacity_source,
                   "turn_capped": window.turn_capped,
                   "source_read_level": read_level,
                   "extraction_ceiling_source": ceiling_source})
        logger.info("[tools] fetch_article | source=%s | chars=%d | "
                    "total=%d | remainder=%d | selected_by=%s | limit=%d | "
                    "limit_source=%s", source, len(delivered), total_chars,
                    remainder, excerpt.selected_by, window.effective_limit,
                    window.source)
        # §3.3/§3.4: запомнить прочитанный источник под claim-key (если ход
        # аннотирован claims). Хранится ограниченная выдержка + указатель, а не
        # весь документ; после рестарта кеш пуст — обычный fetch.
        for key in claim_keys:
            source_reuse.store(
                key, url=url, source_id=source_id,
                snippet=delivered[:2000], read_level=read_level,
                source_kind=source_kind,
                published_at=str(getattr(document, "published_at", "") or ""),
                published_at_source=str(
                    getattr(document, "published_at_source", "") or ""),
                scope="public", chat_id=chat_id,
                full_source_pointer=pointer)
        return json.dumps(payload, ensure_ascii=False)

    @staticmethod
    def _article_terms(args: dict, ctx: ToolContext) -> list[str]:
        """Термины claim для секционного отбора (``terms`` → запрос хода)."""
        raw = args.get("terms")
        terms: list[str] = []
        if isinstance(raw, (list, tuple)):
            terms = [str(item) for item in raw if str(item).strip()]
        elif isinstance(raw, str) and raw.strip():
            terms = [item for item in re.split(r"[,;\s]+", raw) if item.strip()]
        if terms:
            return terms[:24]
        query = str(getattr(ctx, "query", "") or "")
        return sorted(content_terms(query))

    @staticmethod
    def _article_title(markdown: str) -> str:
        """Best-effort заголовок статьи: первый markdown-заголовок `# …`."""
        for line in str(markdown or "").splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                title = stripped.lstrip("#").strip()
                if title:
                    return title[:200]
        return ""

    # ── read_source_code (EVOL-SRC-READER, W6) ───────────────────────────

    #: Атрибут ``ToolContext``: резолв effective-политики бюджетов на ход.
    #: Один резолв на контекст: nested/repeat/fallback-вызовы инструмента
    #: получают ту же политику, что и остальной контур этого хода.
    BUDGET_POLICY_ATTR = "_tool_budget_policy"

    async def _budget_policy(self, ctx) -> dict:
        """Effective ``flags.budgets_enabled`` для области этого вызова.

        SMART-CORRECTIVE-01 §3: единственный резолвер — существующий
        ``source_reader.budget_limits_enforced`` (→ ``services.budget_gate``:
        chat override → global → заводской default). Второй механизм ON/OFF
        не создаётся, предикат не дублируется.

        Область исполнения — ``ToolContext.chat_id``: она передаётся и в
        резолвер, и в ``SourceReader``. Политика кэшируется на КОНТЕКСТЕ ХОДА
        и инвалидируется при смене scope, поэтому настройка одного чата не
        может достаться другому. Отсутствие chat_id не подменяется
        безусловным ON/OFF: резолвер читается для ``None`` (глобальный слой),
        как и до этой правки в самом SourceReader.
        """
        from services import source_reader as _sr
        scope = getattr(ctx, "chat_id", None)
        cached = getattr(ctx, self.BUDGET_POLICY_ATTR, None)
        if isinstance(cached, dict) and cached.get("scope") == scope:
            return cached
        try:
            enforced = bool(await _sr.budget_limits_enforced(scope))
            failed = False
        except Exception:      # pragma: no cover - предикат сам не бросает
            logger.warning("[tools] budget policy resolve failed | chat=%s",
                           scope, exc_info=True)
            enforced, failed = False, True
        policy = {"scope": scope, "enforced": enforced, "failed": failed,
                  "resolver": "source_reader.budget_limits_enforced"}
        try:
            setattr(ctx, self.BUDGET_POLICY_ATTR, policy)
        except Exception:      # pragma: no cover - frozen-контекст/заглушка
            pass
        return policy

    async def _search_social_sources(self, arguments: dict,
                                     ctx: ToolContext) -> str:
        """LP-12-B (§12.4): социальные источники → ToolResult-shaped JSON.

        Единственный вход в `services/social_sources/`; типизированные
        аргументы валидируются до любой сети. В этом слайсе реально работает
        только dvach: ``read`` (тред/один пост) и ``browse`` (обзор доски/
        каталог досок); ``search`` честно ``unsupported`` (нативного API нет).
        Никакой shell/CLI: model text в команды не попадает.

        Гейт (мастер поиска AND секция AND platform-ось) проверяется здесь же
        (defence in depth): stale-вызов при OFF → ``disabled`` без сети.
        Лимит — существующее окно ``search`` + журнал ``evidence_limits``;
        социальный контент остаётся недоверенными ДАННЫМИ, не инструкциями.
        """
        from services.social_sources import contract as _social_contract
        from services.social_sources import dvach as _dvach
        from services.social_sources import gates as _social_gates

        args = arguments if isinstance(arguments, dict) else {}
        allowed = {"platform", "operation", "query", "url", "board",
                   "thread", "num", "source"}
        unknown = sorted(set(args) - allowed)
        if unknown:
            return self._social_error("invalid_arguments", "unknown_field",
                                      stage="validate")
        platform = str(args.get("platform") or "").strip().lower()
        operation = str(args.get("operation") or "").strip().lower()
        if platform not in ("dvach",):
            return self._social_error("invalid_arguments", "invalid_platform",
                                      stage="validate")
        if operation not in _social_contract.OPERATIONS:
            return self._social_error("invalid_arguments", "invalid_operation",
                                      stage="validate")
        chat_id = getattr(ctx, "chat_id", None)
        if not await _social_gates.social_sources_enabled_for_chat(
                chat_id, platform):
            logger.info("[tools] search_social_sources disabled | chat=%s | "
                        "platform=%s", chat_id, platform)
            return json.dumps({"status": "disabled", "error": "disabled",
                               "reason": "disabled", "retryable": False,
                               "stage": "retrieve"}, ensure_ascii=False)
        if operation == _social_contract.OP_SEARCH:
            return json.dumps({
                "status": "unsupported", "error": "unsupported",
                "reason": "no_native_search", "retryable": False,
                "stage": "retrieve"}, ensure_ascii=False)

        url = str(args.get("url") or "").strip()
        board = str(args.get("board") or "").strip()
        thread = str(args.get("thread") or "").strip()
        num = str(args.get("num") or "").strip()
        source = str(args.get("source") or "index").strip().lower()
        if source not in ("index", "catalog"):
            return self._social_error("invalid_arguments", "invalid_source",
                                      stage="validate")
        if operation == _social_contract.OP_READ:
            if url:
                target = _dvach.parse_dvach_url(url)
                if target is None:
                    return self._social_error("invalid_arguments",
                                              "invalid_url",
                                              stage="validate")
                if target.kind != "thread":
                    return self._social_error("invalid_arguments",
                                              "thread_url_required",
                                              stage="validate")
                board, thread = target.board, target.thread or ""
            if not board:
                return self._social_error("invalid_arguments",
                                          "board_required",
                                          stage="validate")
            if not thread:
                # R1-LP12A-F2 закрыт на tool-границе: одиночный пост без
                # явного треда не читается по `parent` (эвристика адаптера
                # не меняется) — только явный thread.
                return self._social_error(
                    "invalid_arguments",
                    "thread_required_for_post" if num else "thread_required",
                    stage="validate")
        elif operation == _social_contract.OP_BROWSE:
            if thread or num:
                return self._social_error("invalid_arguments",
                                          "browse_does_not_accept_thread",
                                          stage="validate")
            if url:
                target = _dvach.parse_dvach_url(url)
                if target is None or target.kind != "board":
                    return self._social_error("invalid_arguments",
                                              "invalid_url",
                                              stage="validate")
                board = target.board

        # LP-12-C (§12.6): управляемый набор разрешённых досок. Пустой
        # список = без ограничения (поведение LP-12-B не меняется). Доска
        # вне списка — типизированный unsupported без сети; это не выключает
        # источник и не влияет на другие доски/веб-поиск.
        from services.social_sources import boards as _social_boards
        if board and not _social_boards.is_board_allowed(board):
            return json.dumps({"status": "unsupported", "error": "unsupported",
                               "reason": "board_not_allowed",
                               "retryable": False, "stage": "retrieve"},
                              ensure_ascii=False)

        fetcher = getattr(self.deps, "social_fetcher", None)
        adapter = _dvach.DvachAdapter(fetcher=fetcher)
        try:
            if operation == _social_contract.OP_BROWSE:
                if board:
                    result = await adapter.read_board(board, source=source)
                else:
                    result = await adapter.list_boards()
            elif num:
                result = await adapter.read_post(board, num, thread=thread)
            else:
                result = await adapter.read_thread(board, thread)
        finally:
            await adapter.aclose()

        payload = result.to_dict()
        window = self._evidence_window("search", ctx)
        payload, truncation = _fit_social_payload(
            payload, window.effective_limit, source=window.source)
        self._record_limit(
            ctx, "search_social_sources", truncation, stage="retrieve",
            extra={"source_read_level": "snippet"})
        try:
            from services import capability_registry as _caps
            if result.status in (_social_contract.STATUS_OK,
                                 _social_contract.STATUS_PARTIAL):
                _caps.record_outcome(_caps.SOCIAL_DVACH_OUTCOME,
                                     chat_id=chat_id, ok=True)
                _caps.record_outcome("social_sources",
                                     chat_id=chat_id, ok=True)
            elif result.status == _social_contract.STATUS_ERROR:
                code = (result.safe_error.code
                        if result.safe_error is not None else "provider_error")
                _caps.record_outcome(_caps.SOCIAL_DVACH_OUTCOME,
                                     chat_id=chat_id, ok=False, code=code)
                # Верхнеуровневый ключ нужен для инвалидации кеша capability
                # (`resolve("social_sources")`), даже если наблюдаемый исход
                # привязан к platform-подсостоянию.
                _caps.record_outcome("social_sources",
                                     chat_id=chat_id, ok=False, code=code)
        except Exception:      # pragma: no cover - телеметрия fail-open
            pass
        if result.status == _social_contract.STATUS_UNSUPPORTED:
            return json.dumps({
                "status": "unsupported", "error": "unsupported",
                "reason": "no_native_search", "retryable": False,
                "stage": "retrieve", "result": payload},
                ensure_ascii=False)
        if result.status == _social_contract.STATUS_ERROR:
            error = result.safe_error
            return json.dumps({
                "status": "error", "error": "social_source_error",
                "reason": (error.code if error is not None
                           else "provider_error"),
                "retryable": bool(error.retryable) if error else True,
                "stage": "retrieve", "result": payload}, ensure_ascii=False)
        return json.dumps({"status": result.status, "stage": "retrieve",
                           "result": payload}, ensure_ascii=False)

    @staticmethod
    def _social_error(error: str, reason: str, *, stage: str) -> str:
        """Типизированный отказ валидации социального инструмента (без сети)."""
        return json.dumps({"status": "error", "error": error,
                           "reason": reason, "retryable": False,
                           "stage": stage}, ensure_ascii=False)

    async def _read_source_code(self, arguments: dict,
                                ctx: ToolContext) -> str:
        """Проверенное чтение исходников → JSON Evidence Contract (§1.1).

        Инструмент делает сетевую работу через существующий `SafeFetcher`
        (`services/source_reader.py`), поэтому здесь только проводка
        существующих контуров:

        * env-рубильник `SOURCE_READ_ENABLED` OFF → честный `disabled`
          (инструмент при этом не объявляется — гейт анонса в tool_schemas);
        * динамическое окно evidence (`_evidence_window("code")`) — БЕЗ нового
          потолка 4000/8000: неизвестный вид использует существующий legacy;
        * qualified reuse (`source_reuse`): тот же claim + та же идентичность
          источника (repo/ref/commit/path) → 0 сетевых вызовов; смена
          ref/commit инвалидирует запись (§3.3); приватный доступ (токен) —
          scope=chat, поэтому между чатами не переиспользуется;
        * `truncation`/`not_checked` пишутся в существующий out-of-band
          журнал `evidence_limits` (`_record_limit`).

        НИКОГДА не бросает (контракт dispatch). R17: в логи — только коды и
        числа, без URL/текста кода/токенов."""
        from services import source_reader as _sr

        args = arguments if isinstance(arguments, dict) else {}
        if not _sr.source_read_enabled():
            logger.info("[tools] read_source_code disabled (env kill-switch)")
            # Форма отказа как у существующих выключенных инструментов
            # (`vision/fact_check`): status=disabled → ToolResult `denied`
            # с кодом `disabled`. Сетевой lookup не выполняется.
            return json.dumps({"status": "disabled", "error": "disabled",
                               "reason": "disabled", "retryable": False,
                               "stage": _sr.STAGE_DISCOVER},
                              ensure_ascii=False)
        operation = str(args.get("operation") or _sr.OPERATION_READ).strip() \
            .lower()
        if operation not in _sr.OPERATIONS:
            return json.dumps(
                {"status": "error", "error": "invalid_arguments",
                 "reason": "invalid_operation", "retryable": False,
                 "stage": _sr.STAGE_DISCOVER}, ensure_ascii=False)
        target = str(args.get("target") or "").strip().lower()
        if target and target not in ("self", "external"):
            return json.dumps(
                {"status": "error", "error": "invalid_arguments",
                 "reason": "invalid_target", "retryable": False,
                 "stage": _sr.STAGE_DISCOVER}, ensure_ascii=False)
        search_terms_arg = args.get("search_terms")
        if search_terms_arg is not None:
            if isinstance(search_terms_arg, str):
                search_terms_arg = [search_terms_arg]
            elif isinstance(search_terms_arg, (list, tuple)) and all(
                    isinstance(item, str) for item in search_terms_arg):
                search_terms_arg = list(search_terms_arg)
            else:
                return json.dumps(
                    {"status": "error", "error": "invalid_arguments",
                     "reason": "invalid_search_terms", "retryable": False,
                     "stage": _sr.STAGE_DISCOVER}, ensure_ascii=False)
        else:
            search_terms_arg = []
        url = str(args.get("url") or "").strip()
        if not url:
            # Существующий резолв ссылки хода (`fetch_article` берёт так же).
            url = str(getattr(ctx, "resolved_url", "") or "").strip()
        query = str(args.get("query") or "").strip()
        if not query:
            query = str(getattr(ctx, "query", "") or "").strip()
        repo = str(args.get("repo") or "").strip()
        path = str(args.get("path") or "").strip()
        ref = str(args.get("ref") or "").strip()
        # SELF-DIAG-01 corrective (§3/§4) + natural own-code research:
        # структурированное решение модели `target=self` (L1 diagnostic_research
        # ИЛИ явный аргумент инструмента `target='self'`) разрешает серверную
        # каноническую identity своего repo. Это исполнение решения модели, а не
        # угадывание по словам/URL. Явный target='external' не подменяется
        # собственным repo; явный target='self' не уходит во внешний поиск даже
        # при пустом/неточном repo.
        _diag = getattr(ctx, "diagnostic_research", None)
        _l1_diag = _diag if isinstance(_diag, dict) \
            and str(_diag.get("target") or "") == "self" else None
        explicit_self = target == "self"
        explicit_external = target == "external"
        diag_ctx = None if explicit_external else _l1_diag
        if explicit_self and diag_ctx is None:
            try:
                _resolved_identity = await asyncio.to_thread(
                    _sr.resolve_self_repo_identity)
            except Exception:
                _resolved_identity = {}
            diag_ctx = (_resolved_identity
                        if isinstance(_resolved_identity, dict) else {})
            if not str(diag_ctx.get("repo") or "").strip():
                diag_ctx = dict(diag_ctx)
                diag_ctx["repo"] = _sr.configured_repo_origin()
        _diag_repo = str((diag_ctx or {}).get("repo") or "").strip()
        if not _diag_repo and diag_ctx is not None:
            _diag_repo = _sr.configured_repo_origin()
        _requested_repo = repo
        _requested_url = url
        _self_resolution = None
        if explicit_self:
            canonical = _diag_repo or _sr.configured_repo_origin()
            _inferred_path = ""
            _inferred_ref = ""
            if url:
                try:
                    _resolved_ref = _sr.resolve_self_repo_reference(
                        url, origin=canonical, loose=True)
                except Exception:
                    _resolved_ref = None
                if isinstance(_resolved_ref, dict):
                    _inferred_path = str(_resolved_ref.get("path") or "")
                    _inferred_ref = str(_resolved_ref.get("ref") or "")
            elif repo:
                try:
                    _resolved_ref = _sr.resolve_self_repo_reference(
                        repo, origin=canonical, loose=True)
                except Exception:
                    _resolved_ref = None
                if isinstance(_resolved_ref, dict):
                    _inferred_path = str(_resolved_ref.get("path") or "")
                    _inferred_ref = str(_resolved_ref.get("ref") or "")
            if _inferred_path and not path:
                path = _inferred_path
            if _inferred_ref and not ref:
                ref = _inferred_ref
            url = ""
            repo = canonical
            if not ref:
                ref = str((diag_ctx or {}).get("ref") or "").strip()
            _self_resolution = {
                "repo": repo, "path": path,
                "form": "explicit_self_target",
                "requested": _requested_repo or _requested_url,
            }
        else:
            # Собственный код может быть назван голым именем, URL без схемы,
            # путём внутри приложения или именем сервиса. Такие формы сводятся к
            # канонической identity ДО провайдера, поэтому локальный источник
            # читается без сетевого 404. Внешний owner/name не переписывается.
            if url:
                _self_resolution = _sr.resolve_self_repo_reference(
                    url, origin=_diag_repo or None,
                    loose=diag_ctx is not None)
                if _self_resolution is not None:
                    url = ""
                    repo = _self_resolution["repo"]
                    if not path:
                        path = _self_resolution.get("path") or ""
                    if not ref and _self_resolution.get("ref"):
                        ref = str(_self_resolution.get("ref") or "").strip()
            elif repo:
                _self_resolution = _sr.resolve_self_repo_reference(
                    repo, origin=_diag_repo or None,
                    loose=diag_ctx is not None)
                if _self_resolution is not None:
                    repo = _self_resolution["repo"]
                    if not path:
                        path = _self_resolution.get("path") or ""
                    if not ref and _self_resolution.get("ref"):
                        ref = str(_self_resolution.get("ref") or "").strip()
            if diag_ctx is not None and not repo and not url:
                repo = _diag_repo
                _self_resolution = {
                    "repo": repo, "path": "",
                    "form": "diagnostic_identity",
                    "requested": _requested_repo or _requested_url}
            if (diag_ctx is not None and not ref and repo
                    and repo.casefold() == _diag_repo.casefold()):
                ref = str(diag_ctx.get("ref") or "").strip()
            if diag_ctx is not None and not ref and url:
                try:
                    _parsed_diag = _sr.parse_source_url(url)
                    if (_parsed_diag is not None
                            and str(_parsed_diag.repo or "").casefold()
                            == _diag_repo.casefold()):
                        ref = str(diag_ctx.get("ref") or "").strip()
                except Exception:      # pragma: no cover - защитная ветка
                    pass
        if not url and not repo and not query:
            return json.dumps({"status": "error", "error": "invalid_url",
                               "reason": "no_url_no_repo_no_query",
                               "retryable": False,
                               "stage": _sr.STAGE_DISCOVER},
                              ensure_ascii=False)
        symbol = str(args.get("symbol") or "").strip()
        line_start = args.get("line_start")
        line_end = args.get("line_end")
        for value in (line_start, line_end):
            if value is not None and (not isinstance(value, int)
                                      or isinstance(value, bool) or value < 1):
                return json.dumps(
                    {"status": "error", "error": "invalid_arguments",
                     "reason": "invalid_line_range", "retryable": False,
                     "stage": _sr.STAGE_DISCOVER}, ensure_ascii=False)
        window = self._evidence_window("code", ctx)
        reader = self._source_reader()
        claim_keys = self._claim_keys(ctx, args)
        chat_id = getattr(ctx, "chat_id", None)
        # SMART-CORRECTIVE-01 §3: effective-политика бюджетов читается ОДИН
        # раз на контекст и передаётся в SourceReader ЯВНО (chat_id +
        # budget_enforced). Вложенный инструмент больше не резолвит политику
        # без контекста конкретного чата (SC-BUD-FIX/SC-BUD-RESOLVER).
        budget = await self._budget_policy(ctx)
        # Opaque continuation cursor (S1-контракт): передаётся как есть.
        cursor = str(args.get("cursor") or "").strip()
        scope = "chat" if _sr.github_token() else "public"
        if explicit_self or (not explicit_external and (
                diag_ctx is not None or _self_resolution is not None)):
            _identity_target = "self"
        elif explicit_external:
            _identity_target = "external"
        else:
            _identity_target = ""
        identity = self._source_identity(
            url=url, repo=repo, ref=ref, path=path, symbol=symbol,
            query=query, search_terms=search_terms_arg,
            target=_identity_target, operation=operation)
        bypass = self._reuse_bypass(args, ctx)
        # Reuse — про ПРОЧИТАННЫЙ источник: discovery всегда ищет заново
        # (дешёвый вызов, а «найденный ранее репозиторий» может устареть).
        # Продолжение (cursor) reuse НЕ использует: иначе модель получила бы
        # уже выданную первую порцию вместо следующего диапазона.
        reuse_allowed = (operation in (_sr.OPERATION_READ, _sr.OPERATION_LOCATE)
                         and not cursor)
        if claim_keys and not bypass and reuse_allowed:
            reused = self._source_reuse_payload(
                reader, claim_keys, identity=identity, scope=scope,
                chat_id=chat_id, operation=operation)
            if reused is not None:
                bucket = getattr(ctx, "evidence_limits", None)
                if isinstance(bucket, list):
                    bucket.append({
                        "tool": "read_source_code", "stage": "retrieve",
                        "reused": True, "network_calls": 0,
                        "source_read_level": reused.get("read_level") or "",
                        "limit_source": "reuse", "effective_limit": 0,
                        "used": int(reused.get("snippet_chars") or 0),
                        "total": int(reused.get("file_total_lines") or 0),
                        "truncated": False, "why": "",
                        "retrievable_remainder": 0, "unit": "chars",
                        "budgets_enforced": bool(budget["enforced"]),
                        "budget_scope_chat": budget["scope"]})
                logger.info("[tools] read_source_code reuse | read=%s | "
                            "chars=%d | budgets_on=%s",
                            reused.get("read_level"),
                            int(reused.get("snippet_chars") or 0),
                            bool(budget["enforced"]))
                return json.dumps(reused, ensure_ascii=False)
        payload = await reader.run(
            operation=operation, url=url, repo=repo, query=query, ref=ref,
            path=path, symbol=symbol, line_start=line_start,
            line_end=line_end, follow=args.get("follow"),
            language=str(args.get("language") or ""),
            budget_chars=int(window.effective_limit or 0),
            context_query=str(getattr(ctx, "query", "") or ""),
            chat_id=chat_id, budget_enforced=bool(budget["enforced"]),
            cursor=cursor, search_terms=search_terms_arg)
        # Если сервер уже знает `target=self`, а модель прислала внешний
        # repo, который не существует, разрешён ровно один retry с
        # канонической identity: это исполнение решения «мой код», а не
        # подмена явной внешней ссылки (URL не переписывается).
        _retried = None
        if (diag_ctx is not None and _requested_repo and not _requested_url
                and _self_resolution is None and not cursor
                and _diag_repo
                and str(_requested_repo).casefold() != _diag_repo.casefold()
                and str(payload.get("status") or "") == _sr.STATUS_ERROR
                and str(payload.get("stage") or "") == _sr.STAGE_DISCOVER
                and str(payload.get("error") or "") == _sr.ERR_SOURCE_MISSING):
            _first_error = payload.get("error_detail")
            _first_error = (_first_error if isinstance(_first_error, dict)
                            else {})
            _retry_ref = str(diag_ctx.get("ref") or "").strip()
            _retry_payload = await reader.run(
                operation=operation, url="", repo=_diag_repo, query=query,
                ref=_retry_ref, path=path, symbol=symbol,
                line_start=line_start, line_end=line_end,
                follow=args.get("follow"),
                language=str(args.get("language") or ""),
                budget_chars=int(window.effective_limit or 0),
                context_query=str(getattr(ctx, "query", "") or ""),
                chat_id=chat_id, budget_enforced=bool(budget["enforced"]),
                cursor="", search_terms=search_terms_arg)
            _retried = {
                "from": _requested_repo,
                "to": _diag_repo,
                "reason": "self_target_repo_unresolved",
                "discarded_error": str(_first_error.get("code") or ""),
                "discarded_http": int(_first_error.get("http") or 0),
                "network_calls_before": int(
                    payload.get("network_calls") or 0),
            }
            payload = _retry_payload
            repo, url, ref = _diag_repo, "", _retry_ref
            identity = self._source_identity(
                url=url, repo=repo, ref=ref, path=path, symbol=symbol,
                query=query, search_terms=search_terms_arg,
                target="self", operation=operation)
            logger.info("[tools] read_source_code canonical retry | "
                        "from=%s | to=%s | reason=self_target",
                        _retried["from"], _retried["to"])
        if _self_resolution is not None:
            payload["repo_resolution"] = {
                "requested": str(_self_resolution.get("requested") or ""),
                "resolved_repo": repo,
                "form": str(_self_resolution.get("form") or ""),
                "match": "self_canonical",
                "is_self": True,
                "canonical_repo": _diag_repo or _sr.configured_repo_origin(),
                "path": str(path or ""),
            }
        elif _retried is not None:
            resolution = payload.get("repo_resolution")
            resolution = resolution if isinstance(resolution, dict) else {}
            resolution.update({
                "requested": _retried["from"],
                "resolved_repo": repo,
                "form": "canonical_retry",
                "match": "self_canonical_retry",
                "is_self": True,
                "canonical_repo": _diag_repo,
                "path": str(path or ""),
            })
            payload["repo_resolution"] = resolution
            payload["canonical_retry"] = _retried
        _resolution = payload.get("repo_resolution")
        _resolution = _resolution if isinstance(_resolution, dict) else {}
        _canonical_origin = _diag_repo or _sr.configured_repo_origin()
        _resolved_repo = str(payload.get("repo") or repo or "").strip()
        _provider_name = str(payload.get("provider") or "").strip()
        _resolved_is_self = bool(
            explicit_self
            or (not explicit_external and (
                diag_ctx is not None or _self_resolution is not None
                or _retried is not None
                or _resolution.get("is_self") is True))
            or (_resolved_repo
                and _resolved_repo.casefold() == _canonical_origin.casefold()
                and _provider_name == _sr.PROVIDER_LOCAL))
        payload["source_target"] = {
            "requested": target,
            "resolved": "self" if _resolved_is_self else "external",
            "is_self": _resolved_is_self,
        }
        truncation = payload.get("truncation") or {}
        if isinstance(truncation, dict) and truncation:
            # Источник лимита — существующее окно (`call_budget|window|legacy`),
            # а не «своя» константа инструмента.
            truncation["limit_source"] = window.source
            truncation["effective_limit"] = int(window.effective_limit or 0)
            payload["truncation"] = truncation
        self._record_limit(
            ctx, "read_source_code",
            Truncation(
                text=str(payload.get("snippet") or ""),
                effective_limit=int(truncation.get("effective_limit")
                                    or window.effective_limit or 0),
                source=str(truncation.get("limit_source") or window.source),
                used=int(payload.get("snippet_chars") or 0),
                total=int(payload.get("file_total_lines") or 0),
                truncated=bool(truncation.get("truncated")),
                why=str(truncation.get("why") or ""),
                retrievable_remainder=int(
                    truncation.get("retrievable_remainder_lines") or 0),
                unit="lines"),
            stage=str(payload.get("stage") or "fetch"),
            extra={"window_source": window.window_source,
                   "capacity_source": window.capacity_source,
                   "turn_capped": window.turn_capped,
                   "source_read_level": payload.get("read_level") or "",
                   "verified": bool(payload.get("verified")),
                   "budgets_enforced": bool(budget["enforced"]),
                   "budget_scope_chat": budget["scope"],
                   "budget_policy_failed": bool(budget.get("failed")),
                   "network_calls": int(payload.get("network_calls") or 0)})
        # MCA-11 (M-MCA02-3, контракт §2): SafeFetchError-код/стадия/retryable →
        # out-of-band сигнал ToolResult. Полная запись лежит в `error_detail`
        # (`error` — строкой-кодом ради `tool_result`), поэтому читаем её;
        # dict-форма поддержана для совместимости.
        error = payload.get("error_detail")
        if not isinstance(error, dict):
            candidate = payload.get("error")
            error = candidate if isinstance(candidate, dict) else {}
        if error.get("code"):
            _tool_result.set_signal(ctx, {
                "error_code": str(error.get("code") or ""),
                "stage": str(error.get("stage") or ""),
                "reason": str(error.get("detail") or ""),
                "retryable": bool(error.get("retryable")),
            })
        logger.info("[tools] read_source_code | op=%s | status=%s | stage=%s "
                    "| verified=%s | lines=%s | files=%s | calls=%s | "
                    "budgets_on=%s | chat=%s",
                    operation, payload.get("status"), payload.get("stage"),
                    bool(payload.get("verified")),
                    payload.get("line_range"), len(payload.get("files") or ()),
                    payload.get("network_calls"), bool(budget["enforced"]),
                    budget["scope"])
        if diag_ctx is not None:
            requested_repo = repo
            if not requested_repo and url:
                try:
                    parsed = _sr.parse_source_url(url)
                    requested_repo = str(getattr(parsed, "repo", "") or "")
                except Exception:      # pragma: no cover - защитная ветка
                    requested_repo = ""
            origin = str(diag_ctx.get("repo") or "").casefold()
            if not requested_repo or requested_repo.casefold() == origin:
                payload["repo_identity"] = {
                    "target": "self",
                    "repo": diag_ctx.get("repo") or "",
                    "requested_ref": str(diag_ctx.get("ref") or ""),
                    "ref_source": str(diag_ctx.get("ref_source") or ""),
                    "deployed_sha": diag_ctx.get("deployed_sha"),
                    "checkout_sha": diag_ctx.get("checkout_sha"),
                    "deployed_matches_checkout": diag_ctx.get(
                        "deployed_matches_checkout"),
                    "local_source_verification": diag_ctx.get(
                        "local_source_verification"),
                    "manifest_stale": bool(diag_ctx.get("manifest_stale")),
                    "manifest_stale_reason": str(
                        diag_ctx.get("manifest_stale_reason") or ""),
                    "dirty": diag_ctx.get("dirty"),
                    "conflict": list(diag_ctx.get("conflict") or ()),
                    "identity_error": str(
                        diag_ctx.get("identity_error") or ""),
                    "note": str(diag_ctx.get("note") or ""),
                    # SXR-E3: что именно прочитано и насколько это доказано.
                    "source": str(diag_ctx.get("source") or ""),
                    "verification": str(diag_ctx.get("verification") or ""),
                    "version_verified": bool(
                        diag_ctx.get("version_verified")),
                    "files_only": bool(diag_ctx.get("files_only")),
                    "selection_reason": str(
                        diag_ctx.get("selection_reason") or ""),
                    "source_note": str(diag_ctx.get("source_note") or ""),
                }
        # §3.3/§3.5: запомнить ПРОЧИТАННЫЙ источник под claim-key. Повторный
        # read той же идентичности = reuse (0 сетевых вызовов); изменённый
        # ref/commit/path → другой указатель → запись не подходит.
        if claim_keys and payload.get("status") == _sr.STATUS_OK \
                and payload.get("verified"):
            for key in claim_keys:
                # Хранится ровно доставленный фрагмент (без среза): иначе reuse
                # отдавал бы меньше текста, чем первый ответ, и не мог бы
                # честно сообщить обрезку (§1.1, прецедент `fetch_article`).
                source_reuse.store(
                    key, url=str(payload.get("verified_url") or ""),
                    source_id=str(payload.get("source_id") or ""),
                    snippet=str(payload.get("snippet") or ""),
                    read_level=str(payload.get("read_level")
                                   or source_reuse.READ_LEVEL_SELECTED),
                    source_kind=str(payload.get("source_kind") or ""),
                    scope=scope, chat_id=chat_id,
                    full_source_pointer=self._source_pointer(payload))
        return json.dumps(payload, ensure_ascii=False)

    def _source_reader(self):
        """Инстанс `SourceReader` (DI из ToolDeps либо один штатный на deps).

        Собранный инстанс кэшируется на контейнере зависимостей: иначе каждый
        вызов создавал бы новый `httpx.AsyncClient` (утечка соединений), а
        транспорт проекта единственный — `SafeFetcher`."""
        from services import source_reader as _sr
        reader = getattr(self.deps, "source_reader", None)
        if reader is not None:
            return reader
        reader = _sr.SourceReader(search=getattr(self.deps, "search", None))
        try:
            self.deps.source_reader = reader
        except Exception:      # pragma: no cover - защита от frozen-контейнера
            pass
        return reader

    @staticmethod
    def _source_pointer(payload: dict) -> dict:
        """Указатель источника для reuse (без текста кода — identity/строки)."""
        truncation = payload.get("truncation") or {}
        return {
            "provider": str(payload.get("provider") or "github"),
            "host": str(payload.get("host") or "github.com"),
            "repo": str(payload.get("repo") or ""),
            "ref": str(payload.get("ref") or ""),
            "commit": str(payload.get("commit") or ""),
            "path": str(payload.get("path") or ""),
            "line_range": list(payload.get("line_range") or []),
            "file_total_lines": int(payload.get("file_total_lines") or 0),
            "source_kind": str(payload.get("source_kind") or ""),
            "sha256": str((payload.get("provenance") or {}).get("sha256") or ""),
            # Метаданные ДОСТАВЛЕННОГО фрагмента: без них reuse-ответ врал бы
            # «truncated=false, остаток 0» (§1.1 «объём/обрезка»).
            "delivered_chars": int(payload.get("snippet_chars") or 0),
            # SMART-CORRECTIVE-01 §1: identity/continuation результата — reuse
            # обязан отдавать ТО ЖЕ исследование (outcome/progress/next page),
            # а не только текст.
            "outcome": str(payload.get("outcome") or ""),
            "partial": bool(payload.get("partial")),
            "query": str(payload.get("query") or ""),
            "search_terms": list(payload.get("search_terms") or []),
            "source_target": dict(payload.get("source_target") or {}),
            "repo_resolution": dict(payload.get("repo_resolution") or {}),
            "repo_identity": dict(payload.get("repo_identity") or {}),
            "operation": str(payload.get("operation") or ""),
            "progress_id": str(payload.get("progress_id") or ""),
            "idempotency_key": str(payload.get("idempotency_key") or ""),
            "continuation": dict(payload.get("continuation") or {}),
            "source_selection": dict(payload.get("source_selection") or {}),
            "truncated": bool(truncation.get("truncated")),
            "why": str(truncation.get("why") or ""),
            "effective_limit": int(truncation.get("effective_limit") or 0),
            "remainder_lines": int(
                truncation.get("retrievable_remainder_lines") or 0),
            "language": str(payload.get("language") or ""),
            "symbol": str(payload.get("symbol") or ""),
            "symbol_found": bool(payload.get("symbol_found")),
            "parameter_only": bool(payload.get("parameter_only")),
            "stage": str(payload.get("stage") or ""),
            # SELF-DIAG-01 D4-B: локальный источник обязан сохранить свою
            # пометку и в reuse-ответе (не выдавать local_unverified за GitHub).
            "local_source_verification": str(
                payload.get("local_source_verification") or ""),
            "local_source_note": str(payload.get("local_source_note") or ""),
        }

    @staticmethod
    def _normalize_reuse_text(value) -> str:
        return " ".join(str(value or "").split())[:500].casefold()

    @staticmethod
    def _normalize_reuse_terms(values) -> tuple[str, ...]:
        if isinstance(values, str):
            items = [values]
        elif isinstance(values, (list, tuple)):
            items = list(values)
        else:
            items = []
        out: set[str] = set()
        for item in items:
            if not isinstance(item, str):
                continue
            text = " ".join(item.split()).casefold()
            if text:
                out.add(text)
        return tuple(sorted(out))

    @staticmethod
    def _source_identity(*, url: str, repo: str, ref: str, path: str,
                         symbol: str, query: str = "",
                         search_terms=None, target: str = "",
                         operation: str = "") -> dict:
        """Идентичность запроса для qualified reuse (B2).

        Считается из ФАКТИЧЕСКОГО адреса поверх явных аргументов: ссылка сама
        несёт repo/ref/path (`url is enough, no repo needed`), поэтому сверка
        по сырым аргументам пропускала бы смену версии и файла и отдавала бы
        чужой commit как `verified` (§3.3 контракта).

        ``pairs`` — все допустимые пары (ref, path) из ссылки («короткий ref
        первым», как в провайдере) и из аргументов: указатель совпадает, если
        попал хотя бы в одну из них (ветка со слэшем разрешается однозначно)."""
        from services import source_reader as _sr
        parsed = _sr.parse_source_url(url) if str(url or "").strip() else None
        repo_full = ""
        if parsed is not None and parsed.owner and parsed.repo:
            repo_full = f"{parsed.owner}/{parsed.repo}"
        if not repo_full:
            spec = _sr.parse_repo_spec(repo)
            if spec is not None:
                repo_full = f"{spec[0]}/{spec[1]}"
        ref = str(ref or "").strip()
        path = str(path or "").strip()
        pairs: list[tuple[str, str]] = []
        if ref and path:
            pairs.append((ref, path))
        if parsed is not None:
            for pair in parsed.ref_path_candidates or ():
                if pair not in pairs:
                    pairs.append(pair)
        return {
            "repo": repo_full, "pairs": tuple(pairs[:4]), "ref": ref,
            "path": path, "symbol": str(symbol or ""),
            "query": ToolRouter._normalize_reuse_text(query),
            "search_terms": ToolRouter._normalize_reuse_terms(search_terms),
            "target": str(target or "").strip().lower(),
            "operation": str(operation or "").strip().lower(),
        }

    @staticmethod
    def _source_pointer_matches(pointer: dict, identity: dict) -> bool:
        """Совпадает ли указатель записи с запрошенной идентичностью (B2/R-1)."""
        repo = str(identity.get("repo") or "").lower()
        if repo and str(pointer.get("repo") or "").lower() != repo:
            return False
        target = str(identity.get("target") or "").strip().lower()
        pointer_target = str(
            ((pointer.get("source_target") or {}) or {}).get("resolved")
            or "").strip().lower()
        if target and pointer_target and target != pointer_target:
            return False
        # Иная исследовательская формулировка/термины не должны молча
        # возвращать файл, найденный под другой запрос (B2 follow-up).
        wanted_query = ToolRouter._normalize_reuse_text(identity.get("query"))
        stored_query = ToolRouter._normalize_reuse_text(pointer.get("query"))
        if wanted_query != stored_query:
            return False
        wanted_terms = ToolRouter._normalize_reuse_terms(
            identity.get("search_terms"))
        stored_terms = ToolRouter._normalize_reuse_terms(
            pointer.get("search_terms"))
        if wanted_terms != stored_terms:
            return False
        # R-1: фрагмент окна относится к конкретному СИМВОЛУ. Если запрошен
        # другой символ, отдавать прежний файл как `verified` (с прежним
        # `symbol_found`) нельзя — пусть будет честный fetch/несовпадение.
        symbol = str(identity.get("symbol") or "").strip()
        if symbol and str(pointer.get("symbol") or "").strip() != symbol:
            return False
        pairs = tuple(identity.get("pairs") or ())
        stored = (str(pointer.get("ref") or ""), str(pointer.get("path") or ""))
        if pairs:
            return stored in pairs
        # Явных (ref, path) нет (запрос «найди реализацию X»): reuse допустим
        # только внутри того же репозитория и только на уже найденный файл —
        # иначе это была бы подмена адреса.
        return bool(repo and stored[1])

    def _source_reuse_payload(self, reader, claim_keys, *, identity: dict,
                              scope: str, chat_id, operation: str):
        """Готовый payload из свежей записи `source_reuse` (0 сетевых вызовов).

        Запись принимается, только если её указатель совпадает с запрошенной
        идентичностью (repo/ref/path/operation): изменённая версия/ветка/
        commit обязана привести к новому fetch (§3.3), а не к старому
        доказательству. `verified` НЕ выдумывается: он берётся из реального
        указателя прочитанных байт (`sha256` + line_range), записанного после
        успешного чтения."""
        try:
            for key in claim_keys:
                record = source_reuse.lookup(key, scope=scope, chat_id=chat_id)
                if record is None:
                    continue
                pointer = dict(record.full_source_pointer or {})
                if not pointer.get("commit") or not pointer.get("path"):
                    continue
                if not pointer.get("sha256"):
                    continue
                if not self._source_pointer_matches(pointer, identity):
                    continue
                # Запись и доставленный текст обязаны быть согласованы: если
                # сохранённый фрагмент короче записанного объёма, честнее
                # перечитать файл, чем отдавать усечённое как полное.
                if int(pointer.get("delivered_chars") or 0) != \
                        len(record.snippet):
                    continue
                _resolution = dict(pointer.get("repo_resolution") or {})
                _reuse_target = dict(pointer.get("source_target") or {})
                if not _reuse_target:
                    _is_self = bool(
                        _resolution.get("is_self") is True
                        or str(pointer.get("provider") or "")
                        == "local_snapshot")
                    _reuse_target = {
                        "requested": "",
                        "resolved": "self" if _is_self else "external",
                        "is_self": _is_self,
                    }
                return {
                    "status": "ok", "stage": "fetch", "verified": True,
                    "host": str(pointer.get("host") or "github.com"),
                    "provider": str(pointer.get("provider") or "github"),
                    "local_source_verification": str(
                        pointer.get("local_source_verification") or ""),
                    "local_source_note": str(
                        pointer.get("local_source_note") or ""),
                    "repo": str(pointer.get("repo") or ""),
                    "ref": str(pointer.get("ref") or ""),
                    "commit": str(pointer.get("commit") or ""),
                    "path": str(pointer.get("path") or ""),
                    "source_kind": str(pointer.get("source_kind") or "file"),
                    "verified_url": record.url,
                    "line_range": list(pointer.get("line_range") or []),
                    "snippet": record.snippet,
                    "snippet_chars": len(record.snippet),
                    "file_total_lines": int(pointer.get("file_total_lines")
                                            or 0),
                    "language": str(pointer.get("language") or ""),
                    "symbol": str(pointer.get("symbol")
                                  or identity.get("symbol") or ""),
                    "symbol_found": bool(pointer.get("symbol_found")),
                    "parameter_only": bool(pointer.get("parameter_only")),
                    # Честная обрезка ДОСТАВЛЕННОГО фрагмента: те же числа, что
                    # были в первом ответе (§1.1 «объём/обрезка»).
                    "truncation": {
                        "truncated": bool(pointer.get("truncated")),
                        "why": str(pointer.get("why") or ""),
                        "effective_limit": int(pointer.get("effective_limit")
                                               or 0),
                        "limit_source": "reuse",
                        "retrievable_remainder_lines": int(
                            pointer.get("remainder_lines") or 0)},
                    "not_checked": {
                        "files_considered": 0, "files_read": 0,
                        "depth_left": 0, "reason": "reuse"},
                    "followup_incomplete": False,
                    "files": [],
                    "read_level": record.read_level,
                    "reused": True,
                    "reuse": source_reuse.reuse_line(record),
                    "source_id": record.source_id,
                    "network_calls": 0,
                    "latency_ms": 0,
                    "operation": operation,
                    # SMART-CORRECTIVE-01 §1: reuse возвращает identity того же
                    # исследования — outcome/partial/progress/continuation и
                    # provenance выбора источника (не только текст фрагмента).
                    "outcome": str(pointer.get("outcome") or "ok"),
                    "partial": bool(pointer.get("partial")),
                    "query": str(pointer.get("query") or ""),
                    "search_terms": list(pointer.get("search_terms") or []),
                    "source_target": _reuse_target,
                    "repo_resolution": dict(
                        pointer.get("repo_resolution") or {}),
                    **({"repo_identity": dict(pointer.get("repo_identity"))}
                       if isinstance(pointer.get("repo_identity"), dict)
                       and pointer.get("repo_identity") else {}),
                    "progress_id": str(pointer.get("progress_id") or ""),
                    "idempotency_key": str(pointer.get("idempotency_key")
                                            or ""),
                    "continuation": dict(pointer.get("continuation") or {}),
                    "source_selection": dict(
                        pointer.get("source_selection") or {}),
                    "provenance": {
                        "provider": str(pointer.get("provider") or "github"),
                        "endpoint": "reuse",
                        "fetched_at": int(record.retrieved_at or 0),
                        "bytes": 0,
                        "sha256": str(pointer.get("sha256") or ""),
                        "read_level": record.read_level,
                        "network_calls": 0,
                        # Те же identity-поля, что SourceReader кладёт в
                        # provenance живого чтения (§1): reuse не меняет
                        # семантику результата.
                        "repo": str(pointer.get("repo") or ""),
                        "commit": str(pointer.get("commit") or ""),
                        "operation": operation,
                        "outcome": str(pointer.get("outcome") or "ok"),
                        "progress_id": str(pointer.get("progress_id") or ""),
                    },
                }
        except Exception:      # pragma: no cover - reuse не рвёт инструмент
            logger.warning("[tools] read_source_code reuse lookup failed",
                           exc_info=True)
        return None

    # ── get_user_context (A6, раунд 10.26, ADR-1026-18 D1–D8) ───────────

    async def _get_user_context(self, arguments: dict,
                                ctx: ToolContext) -> str:
        """Structured memory lookup по инициативе LLM (ADR-1026-18).

        Единая точка: валидация аргументов (§52 п.14) → резолв субъекта
        существующим AliasResolver (`chat_id` — из ``ToolContext``, НЕ параметр
        модели, D2) → purpose-роутинг (D3; lazy RAG только general/speech_style)
        → envelope из 5 полей §33 (D4: facts/sources/confidence/time/no_data) →
        R17-лог (purpose/user_id/chat_id/count/latency/empty_reason). Read-only,
        reuse существующего досье/RAG (D9): НЕ второй резолвер/RAG/БД.
        НИКОГДА не бросает (контракт dispatch)."""
        started = time.monotonic()
        purpose = ""
        try:
            if not _memory_lookup_enabled():
                return self._memory_lookup_finish(
                    ctx, purpose, None, 0, started, "disabled",
                    {"status": "error", "error": "disabled"})
            args = arguments if isinstance(arguments, dict) else {}
            raw_purpose = str(args.get("purpose") or "").strip().lower()
            parsed, detail = self._memory_lookup_parse(args)
            if detail is not None:
                return self._memory_lookup_finish(
                    ctx, raw_purpose, None, 0, started, detail,
                    {"status": "error", "error": "invalid_arguments",
                     "detail": detail})
            purpose = parsed["purpose"]
            aliases = await self._memory_lookup_aliases(ctx)
            person = self._memory_lookup_resolve(parsed, aliases)
            payload = await self._memory_lookup_build(ctx, parsed, person)
            return self._memory_lookup_finish(
                ctx, purpose, person.get("user_id"),
                len(payload.get("facts") or []), started,
                str(payload.get("empty_reason") or ""), payload)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("[tools] memory lookup failed | purpose=%s | "
                           "error=%s", purpose or "-", type(exc).__name__)
            return self._memory_lookup_finish(
                ctx, purpose, None, 0, started, "lookup_failed",
                {"status": "error", "error": "lookup_failed"})

    @staticmethod
    def _memory_lookup_finish(ctx, purpose, user_id, count, started,
                              empty_reason, payload) -> str:
        """R17-лог (только разрешённые поля) + JSON результата (кап 4000)."""
        latency = int((time.monotonic() - started) * 1000)
        label = purpose if purpose in _MEMORY_LOOKUP_PURPOSE_DEFAULTS else "-"
        logger.info(
            "[memory] lookup | purpose=%s | user_id=%s | chat_id=%s | "
            "count=%d | latency_ms=%d | empty_reason=%s",
            label, user_id if user_id is not None else "-",
            getattr(ctx, "chat_id", None), int(count), latency,
            empty_reason or "")
        return ToolRouter._memory_lookup_serialize(payload)

    @staticmethod
    def _memory_lookup_serialize(payload: dict) -> str:
        """JSON-строка результата БЕЗ общего бюджета 4000.

        SXR-C2-01: слепое урезание хвостовых facts/sources и текстов фактов
        удалено — ToolResult отдаёт весь отобранный `max_items` набор; объём
        ограничивает только реальное окно модели (существующий composer)."""
        return json.dumps(payload, ensure_ascii=False)

    @staticmethod
    def _memory_lookup_parse(arguments):
        """Валидация аргументов (§52 п.14/D2) → (parsed | None, detail | None).

        detail ∈ {missing_person, invalid_person, invalid_purpose,
        invalid_max_items}. НИКОГДА не бросает."""
        args = arguments if isinstance(arguments, dict) else {}
        raw_person = args.get("person")
        if raw_person is not None and not isinstance(raw_person, str):
            return None, "invalid_person"
        person = str(raw_person or "").strip()
        raw_uid = args.get("user_id")
        uid = None
        if raw_uid not in (None, ""):
            if isinstance(raw_uid, bool):
                return None, "invalid_person"
            try:
                uid = int(raw_uid)
            except (TypeError, ValueError):
                return None, "invalid_person"
        if not person and uid is None:
            return None, "missing_person"
        purpose = str(args.get("purpose") or "").strip().lower()
        if purpose not in _MEMORY_LOOKUP_PURPOSE_DEFAULTS:
            return None, "invalid_purpose"
        max_items = _MEMORY_LOOKUP_PURPOSE_DEFAULTS[purpose]
        raw_max = args.get("max_items")
        if raw_max not in (None, ""):
            if isinstance(raw_max, bool):
                return None, "invalid_max_items"
            try:
                value = int(raw_max)
            except (TypeError, ValueError):
                return None, "invalid_max_items"
            if value < 1:
                return None, "invalid_max_items"
            max_items = value
        # SXR-C2-01: hard-ceiling 20 удалён — явный max_items уважается.
        max_items = max(1, int(max_items))
        return ({"person": person, "user_id": uid, "purpose": purpose,
                 "max_items": max_items}, None)

    async def _memory_lookup_aliases(self, ctx):
        """Существующий AliasResolver (deps.aliases) либо per-chat fail-open
        `build_alias_resolver` — второй резолвер НЕ создаётся (D9)."""
        aliases = getattr(self.deps, "aliases", None)
        if aliases is not None:
            return aliases
        try:
            from services.summary_aliases import build_alias_resolver
            return await build_alias_resolver(ctx.chat_id)
        except Exception:
            logger.warning("[tools] memory lookup aliases unavailable | "
                           "chat=%s", getattr(ctx, "chat_id", None))
            return None

    def _memory_lookup_resolve(self, parsed: dict, aliases) -> dict:
        """Идентичность субъекта (D2): user_id → AliasResolver; иначе alias-карта
        (коллизия одинаковых имён → ambiguous, без слияния фактов); иначе
        canon-имя для точечного чтения. Возврат: name/user_id/resolution/
        aliases/candidates."""
        uid = parsed.get("user_id")
        person = str(parsed.get("person") or "").strip().lstrip("@")
        mapping = (getattr(aliases, "_aliases", None)
                   if aliases is not None else None)
        if uid is None and person.isdigit():
            uid = int(person)
        if uid is not None:
            name = self._memory_lookup_resolve_name(aliases, uid, person)
            return {"name": name, "user_id": uid, "resolution": "resolved",
                    "aliases": self._memory_lookup_person_aliases(
                        mapping, uid, name),
                    "candidates": []}
        candidates = self._memory_lookup_alias_candidates(mapping, person)
        if len(candidates) > 1:
            return {"name": "", "user_id": None, "resolution": "ambiguous",
                    "aliases": [], "candidates": candidates}
        if len(candidates) == 1:
            uid = candidates[0]
            name = self._memory_lookup_resolve_name(aliases, uid, person)
            return {"name": name, "user_id": uid, "resolution": "resolved",
                    "aliases": self._memory_lookup_person_aliases(
                        mapping, uid, name),
                    "candidates": []}
        name = person
        if aliases is not None and hasattr(aliases, "canon_name"):
            try:
                name = str(aliases.canon_name(person) or person)
            except Exception:
                name = person
        return {"name": name, "user_id": None, "resolution": "resolved",
                "aliases": [], "candidates": []}

    @staticmethod
    def _memory_lookup_resolve_name(aliases, uid, fallback) -> str:
        if aliases is not None and hasattr(aliases, "resolve"):
            try:
                return str(aliases.resolve(int(uid), fallback or None, None))
            except Exception:
                pass
        return str(fallback or uid)

    @staticmethod
    def _memory_lookup_alias_candidates(mapping, person) -> list:
        if not isinstance(mapping, dict) or not person:
            return []
        low = str(person).casefold()
        out: list[int] = []
        for key, value in mapping.items():
            if str(value).casefold() != low:
                continue
            try:
                uid = int(key)
            except (TypeError, ValueError):
                continue
            if uid not in out:
                out.append(uid)
        return sorted(out)

    @staticmethod
    def _memory_lookup_person_aliases(mapping, uid, name) -> list:
        if not isinstance(mapping, dict) or uid is None:
            return []
        value = mapping.get(str(uid), mapping.get(uid))
        if not value:
            return []
        value = str(value).strip()
        return [value] if value and value != name else []

    async def _get_current_state(self, arguments: dict,
                                 ctx: ToolContext) -> str:
        """Read-only current-state query over existing registries.

        CURRENT-STATE-AWARENESS-01 (§§5-11/§14): composes the same durable
        sources the executor/shop own. It performs NO write: it never buys,
        applies, resumes, lifts or cancels. ``chat_id`` is trusted context, not
        a model argument; a named participant is resolved through the existing
        per-chat alias resolver. The ACTUAL Telegram restriction is reported
        side-by-side with the internal record and a mismatch is explicit.
        """
        from services import current_state as state
        try:
            args = arguments if isinstance(arguments, dict) else {}
            scope = str(args.get("scope") or "all").strip().lower()
            if scope not in ("all", "moderation", "obligations", "votes",
                             "personality", "services", "capabilities"):
                return json.dumps({"status": "error", "error": "invalid_scope",
                                   "detail": scope}, ensure_ascii=False)
            chat_id = int(getattr(ctx, "chat_id", 0) or 0)
            if chat_id == 0:
                return json.dumps({"status": "error", "error": "no_chat"},
                                  ensure_ascii=False)
            viewer = int(getattr(ctx, "user_id", 0) or 0) or None
            now = int(getattr(ctx, "turn_as_of", 0) or 0) or None
            if scope == "capabilities":
                # SELF-CAPABILITY-TRUTH-NATURAL-01: on-demand compact
                # machine-readable capability contract lookup over the same
                # single projection used by L1/Writer/SelfModel.  Read-only:
                # so the existing self-state tool remains the single lookup
                # entrypoint, without adding another tool/loop.
                from services import self_capability_truth as _sct
                _votes = None
                _votes_src = ""
                try:
                    _rows, _votes_src = await state.read_open_votes(
                        self.deps.db, chat_id=chat_id, now=now)
                    if _votes_src == "ok":
                        _votes = tuple(_rows or ())
                except Exception:      # noqa: BLE001
                    _votes = None
                    _votes_src = ""
                _truth = await _sct.build_truth(
                    chat_id=chat_id, viewer_user_id=viewer,
                    active_votes=_votes, votes_source=_votes_src)
                _cap_id = str(args.get("capability_id") or "").strip() or None
                payload = _truth.detail_payload(_cap_id)
                payload["scope"] = "capabilities"
                payload["now"] = now or state.now_ts()
                return json.dumps(payload, ensure_ascii=False)
            tz_name = ""
            try:
                from services import chat_clock
                tz_name = str((await chat_clock.resolve_chat_timezone(
                    chat_id))[0] or "")
            except Exception:
                tz_name = ""
            include_all = scope == "all"
            payload: dict[str, Any] = {
                "status": "ok", "chat_id": chat_id,
                "now": now or state.now_ts(), "scope": scope,
            }
            summary = await state.read_summary(
                self.deps.db, chat_id=chat_id, now=now, tz_name=tz_name,
                viewer_user_id=viewer)
            data = summary.as_dict()
            if include_all or scope == "moderation":
                payload["effects"] = data["effects"]
            if include_all or scope == "votes":
                payload["votes"] = data["votes"]
            if include_all or scope == "obligations":
                payload["obligations"] = data["obligations"]
            if include_all or scope == "personality":
                payload["personality"] = data["personality"]
                if data.get("personality_participant") is not None:
                    payload["personality_participant"] = data[
                        "personality_participant"]
            if include_all or scope == "services":
                all_services = data["services"]
                visible = [item for item in all_services
                           if item["phase"] == "active"
                           or (viewer is not None
                               and item.get("owner_user_id") == viewer)]
                payload["services"] = visible
                payload["pending_execution"] = data["pending_execution"]
                payload["pending_services_count"] = sum(
                    1 for item in all_services if item["phase"] == "pending")
            payload["sources"] = data["sources"]

            subject: dict[str, Any] | None = None
            uid: int | None = None
            raw_uid = args.get("user_id")
            if raw_uid not in (None, "") and not isinstance(raw_uid, bool):
                try:
                    uid = int(raw_uid)
                except (TypeError, ValueError):
                    uid = None
            person = str(args.get("person") or "").strip()
            if uid is None and person:
                aliases = await self._memory_lookup_aliases(ctx)
                resolved = self._memory_lookup_resolve(
                    {"person": person, "user_id": None}, aliases)
                if resolved.get("resolution") == "resolved":
                    uid = resolved.get("user_id")
                subject = {"name": resolved.get("name"),
                           "user_id": uid,
                           "resolution": resolved.get("resolution"),
                           "candidates": resolved.get("candidates") or []}
            elif uid is not None:
                subject = {"user_id": uid, "resolution": "resolved"}
            if subject is not None:
                payload["subject"] = subject

            if (include_all or scope in ("moderation", "personality")) \
                    and uid is not None:
                # CS-01: participant-scoped personality is private. It may be
                # read only for the trusted viewer (ctx.user_id), never for an
                # arbitrary uid from arguments/alias resolution. Public
                # moderation state of a target stays readable.
                own_overlay = bool(viewer is not None and uid == viewer)
                if (include_all or scope == "personality") and own_overlay:
                    person_doc = await state.read_active_personality(
                        chat_id, now=now, user_id=uid, tz_name=tz_name)
                    if person_doc is not None:
                        payload["personality_participant"] = person_doc
                if include_all or scope == "moderation":
                    actual = await state.moderation_actual(
                        ctx.bot, chat_id=chat_id, user_id=uid, now=now,
                        tz_name=tz_name)
                    recorded = await state.effective_end(
                        self.deps.db, chat_id=chat_id, user_id=uid, now=now,
                        tz_name=tz_name)
                    payload["actual"] = actual
                    payload["recorded"] = recorded
                    comparison = state.compare_moderation(actual, recorded)
                    payload["comparison"] = comparison
                    payload["mismatch"] = comparison.get("mismatch")
                    authoritative = comparison.get("authoritative")
                    if isinstance(authoritative, Mapping):
                        payload["authoritative_end"] = dict(authoritative)
                        payload["authoritative_remaining_seconds"] = (
                            authoritative.get("remaining_seconds"))
            elif (include_all or scope == "personality") \
                    and uid is None and viewer is not None:
                # The current authorized viewer's own overlay (no enumeration
                # of other participants' confidential per-user settings).
                viewer_doc = await state.read_active_personality(
                    chat_id, now=now, user_id=viewer, tz_name=tz_name)
                if viewer_doc is not None:
                    payload["personality_participant"] = viewer_doc

            if bool(args.get("include_history")):
                hist_ob, ob_src = await state.read_obligation_history(
                    self.deps.db, chat_id=chat_id, now=now)
                hist_votes, vote_src = await state.vote_history(
                    self.deps.db, chat_id=chat_id)
                history: dict[str, Any] = {
                    "obligations": hist_ob, "votes": hist_votes,
                    "sources": {"obligations": ob_src, "votes": vote_src}}
                if uid is not None:
                    mod_hist, mod_src = await state.moderation_history(
                        self.deps.db, chat_id=chat_id, user_id=uid)
                    history["moderation"] = mod_hist
                    history["sources"]["moderation"] = mod_src
                payload["history"] = history
            return json.dumps(payload, ensure_ascii=False)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("[tools] current state failed | chat=%s | error=%s",
                           getattr(ctx, "chat_id", None), type(exc).__name__)
            return json.dumps({"status": "error", "error": "state_unavailable"},
                              ensure_ascii=False)

    async def _memory_lookup_build(self, ctx, parsed: dict,
                                   person: dict) -> dict:
        """Purpose-роутинг (D3) — единая таблица без per-combination веток."""
        purpose = parsed["purpose"]
        max_items = parsed["max_items"]
        if person.get("resolution") == "ambiguous":
            return self._memory_lookup_payload(
                "ok", purpose, person, [], [], no_data=True,
                empty_reason="ambiguous")
        if not person.get("name") and person.get("user_id") is None:
            return self._memory_lookup_payload(
                "ok", purpose, person, [], [], no_data=True,
                empty_reason="unknown_person")
        handler = {
            "identity": self._memory_lookup_identity,
            "appearance": self._memory_lookup_appearance,
            "speech_style": self._memory_lookup_speech_style,
            "biography": self._memory_lookup_biography,
            "relationships": self._memory_lookup_relationships,
            "general": self._memory_lookup_general,
        }[purpose]
        return await handler(ctx, person, max_items)

    async def _memory_lookup_identity(self, ctx, person, max_items) -> dict:
        """identity: AliasResolver (name/aliases/id) + факты субъекта.

        MEMORY-06 (§7.5/MEM-06.10): сами факты читаются ЕДИНЫМ retrieval
        (`retrieve`, канал `subject` — факты О субъекте, не поиск по тексту),
        envelope прежний (status/facts/sources/confidence/time/no_data)."""
        result = await self._memory_lookup_unified(
            ctx, person, purpose="identity", max_items=max_items,
            channels=_MEMORY_LOOKUP_SUBJECT_CHANNELS)
        facts, sources = await self._memory_lookup_unified_items(
            ctx, result, max_items, entity_types=("graph_fact",))
        if not facts:
            return self._memory_lookup_payload(
                "ok", "identity", person, [], [], no_data=True,
                empty_reason="unknown_person")
        return self._memory_lookup_payload(
            "ok", "identity", person, facts, sources,
            extra=self._memory_lookup_dossier_extra(facts))

    async def _memory_lookup_appearance(self, ctx, person, max_items) -> dict:
        """appearance: generic-фильтр поверх graph_facts + honest no_data.

        Извлечение/классификация внешности (в т.ч. из изображений) — A4 (U1);
        здесь только лексиконный отбор существующих подтверждённых фактов,
        отобранных единым retrieval (§7.5) ПО СУБЪЕКТУ."""
        result = await self._memory_lookup_unified(
            ctx, person, purpose="appearance",
            max_items=_MEMORY_LOOKUP_APPEARANCE_SCAN,
            channels=_MEMORY_LOOKUP_SUBJECT_CHANNELS)
        rows, row_sources = await self._memory_lookup_unified_items(
            ctx, result, _MEMORY_LOOKUP_APPEARANCE_SCAN,
            entity_types=("graph_fact",))
        facts, sources = [], []
        for fact, source in zip(rows, row_sources):
            if not self._memory_lookup_is_appearance(
                    str(fact.get("text") or "")):
                continue
            facts.append(fact)
            sources.append(source)
            if len(facts) >= max_items:
                break
        if not facts:
            return self._memory_lookup_payload(
                "ok", "appearance", person, [], [], no_data=True,
                empty_reason="no_storage_for_purpose")
        return self._memory_lookup_payload(
            "ok", "appearance", person, facts, sources)

    async def _memory_lookup_biography(self, ctx, person, max_items) -> dict:
        """biography: факты субъекта (единый retrieval) + generated слой Б;
        плюс bounded overview (покрытие/независимые периоды/контрпримеры/
        ограничения) того же вызова (VMQ-M2, M-04)."""
        result = await self._memory_lookup_unified(
            ctx, person, purpose="biography", max_items=max_items,
            channels=_MEMORY_LOOKUP_SUBJECT_CHANNELS, include_overview=True)
        facts, sources = await self._memory_lookup_unified_items(
            ctx, result, max_items, entity_types=("graph_fact",))
        # VMQ-MEM/TIME Slice B: субъектный multi-year материал (включая
        # собственную атрибуцию `speaker_author_id`, годы 2023/2024). Это
        # ОДНО существующее чтение БД, не второй поиск/резолвер. Субъектные
        # строки идут ПЕРВЫМИ: иначе unattributed-контекст чата занимает весь
        # бюджет envelope и материал о человеке не доходит.
        profile_facts, profile_sources = \
            await self._memory_lookup_subject_profile_facts(
                ctx, person, max_items)
        facts, sources = self._memory_lookup_merge_items(
            profile_facts, profile_sources, facts, sources, max_items)
        db = getattr(self.deps, "db", None)
        dossier = await self._memory_lookup_generated_dossier(db, ctx, person)
        if dossier:
            facts.append(self._memory_lookup_portrait_item(dossier))
            sources.append({
                "kind": "dossier_portrait", "ref": "dossier_portrait",
                "origin": "dossier_portrait",
                "ts": int(dossier.get("updated_at") or 0) or None})
        subject_material = self._memory_lookup_subject_material(facts)
        if not facts:
            extra = self._memory_lookup_overview_extra(result)
            extra["subject_material"] = subject_material
            # VMQ-MEM/TIME Slice D (15.11.2026): у ИЗВЕСТНОГО человека
            # (resolved uid) отсутствие материала — это `no_subject_bound_material`,
            # а не «unknown_person»: причина потери названа, а не замаскирована.
            empty_reason = ("no_subject_bound_material"
                            if person.get("user_id") is not None
                            else "unknown_person")
            return self._memory_lookup_payload(
                "ok", "biography", person, [], [], no_data=True,
                empty_reason=empty_reason, extra=extra)
        extra = dict(self._memory_lookup_dossier_extra(facts))
        extra.update(self._memory_lookup_overview_extra(result))
        extra["subject_material"] = subject_material
        return self._memory_lookup_payload(
            "ok", "biography", person, facts, sources, extra=extra)

    async def _memory_lookup_relationships(self, ctx, person,
                                           max_items) -> dict:
        """relationships: рёбра субъекта — санкционированная проекция единого
        retrieval (`include_relations`).

        MEMORY-06 (§7.5, MEM-06.10): ветка не создаётся и не переименовывается
        — она уже диспатчится. Основание ребра (`legacy_ids`,
        `has_unsupported_sources`) приходит из `RetrievalResult.relations`
        (проекция существующего чтения C-2/common retrieval), собственного
        SQL-поиска здесь нет. Ребро без основания честно помечается «источник
        не указан», но остаётся в выдаче (не деградирует до `general`)."""
        result = await self._memory_lookup_unified(
            ctx, person, purpose="relationships", max_items=max_items,
            channels=(), include_relations=True)
        facts, sources = [], []
        years: list[int] = []
        for rel in getattr(result, "relations", ()) or ():
            if len(facts) >= max_items:
                break
            legacy_ids = [str(v) for v in (rel.get("legacy_ids") or [])]
            unsupported = bool(rel.get("has_unsupported_sources"))
            ts = rel.get("ts")
            try:
                ts = int(ts) if ts not in (None, "") else None
            except (TypeError, ValueError):
                ts = None
            year = None
            if ts:
                try:
                    year = datetime.datetime.fromtimestamp(
                        ts, datetime.timezone.utc).year
                except (ValueError, OSError, OverflowError):
                    year = None
            if year:
                years.append(year)
            facts.append({
                "text": str(rel.get("text") or ""),
                "confidence": "unknown", "weight": rel.get("weight"),
                "time": ts, "as_of_year": year,
                "source_id": str(rel.get("fact_id") or ""),
                "legacy_ids": legacy_ids,
                "has_unsupported_sources": unsupported,
                "source_basis": str(rel.get("source_basis") or "")})
            sources.append({"kind": "edge",
                            "ref": str(rel.get("edge_id") or ""),
                            "origin": str(rel.get("origin") or "graph_edge"),
                            "ts": ts, "year": year,
                            "legacy_ids": legacy_ids,
                            "has_unsupported_sources": unsupported})
        edges_total = len(getattr(result, "relations", ()) or ())
        year_bearing = len(years)
        if not edges_total:
            reason = "no_edges"
        elif not year_bearing:
            reason = "no_year_bearing_edges"
        else:
            reason = "ok"
        temporal = {
            "edges_total": edges_total,
            "year_bearing": year_bearing,
            "years": sorted(set(years)),
            "reason": reason,
            # Выдуманных рёбер нет по построению: проекция только читает
            # существующие edges; знаменатель — реальные рёбра, не 0/0.
            "invented": 0,
        }
        if not facts:
            return self._memory_lookup_payload(
                "ok", "relationships", person, [], [], no_data=True,
                empty_reason="empty",
                extra={"temporal_projection": temporal})
        return self._memory_lookup_payload(
            "ok", "relationships", person, facts, sources,
            extra={"temporal_projection": temporal})

    async def _memory_lookup_unified(self, ctx, person: dict, *,
                                     purpose: str, max_items: int,
                                     mode: str = "specific",
                                     channels=None,
                                     participants=(),
                                     include_relations: bool = False,
                                     preserve_channel_order: bool = True,
                                     memory_scope: str | None = None,
                                     include_overview: bool = False):
        """MEMORY-06 (§4.4/§7.5): ЕДИНСТВЕННОЕ чтение памяти lookup-ветки.

        Все шесть purpose (`identity`/`appearance`/`speech_style`/
        `biography`/`relationships`/`general`) идут через ОДНУ существующую
        точку `mca_retrieval_context.retrieve`; различаются только
        документированные поля запроса — каналы, scope, участники, имена
        субъекта, проекция связей — а не второй поиск/резолвер. Двойники без
        поисковых каналов → ``None`` (честная деградация, второй движок не
        создаётся). Ноль LLM-вызовов. Никогда не бросает.

        §7.5 (фикс регрессии): `subject_names` — имена/алиасы субъекта для
        канала `subject`: факты о человеке отбираются по колонкам субъекта
        (`subject_ref_id`/`target_user`), а не по совпадению текста с запросом
        (иначе терялись факты без имени в тексте). `preserve_channel_order`
        оставляет порядок самого канала (`weight DESC` профиля / `recent`-
        срез) — это принятый контракт выдачи этих purpose."""
        db = getattr(self.deps, "db", None)
        memory = getattr(self.deps, "memory", None)
        capable = (callable(getattr(db, "search_messages_fts", None))
                   or callable(getattr(db, "search_graph_facts_fts", None))
                   or callable(getattr(db, "get_user_context_facts", None))
                   or callable(getattr(db, "get_persona_card", None))
                   or callable(getattr(memory, "retrieve_fact_candidates",
                                       None)))
        if not capable:
            return None
        try:
            from services import mca_retrieval_context as _rc
            uid = person.get("user_id")
            try:
                subjects = (int(uid),) if uid is not None else ()
            except (TypeError, ValueError):
                subjects = ()
            uids: tuple[int, ...] = ()
            for raw in participants or ():
                try:
                    uids += (int(raw),)
                except (TypeError, ValueError):
                    continue
            names: list[str] = []
            for value in [person.get("name")] + list(
                    person.get("aliases") or ()):
                name = " ".join(str(value or "").split())
                if name and name not in names:
                    names.append(name)
            request = _rc.RetrievalRequest(
                chat_id=int(ctx.chat_id),
                query=str(person.get("name") or ""),
                mode=mode, top_k=max(1, int(max_items)),
                purpose="dossier", intent="who",
                subject_entity_ids=subjects,
                subject_names=tuple(names),
                channels=channels,
                scope=("participants" if uids else "auto"),
                participants=uids,
                preserve_channel_order=bool(preserve_channel_order),
                include_relations=bool(include_relations),
                # VMQ-MEM-TIME (§5): профиль человека строится из нескольких
                # периодов; identity/внешность/речь/связи — действующие
                # сведения. Явное «сейчас» от L1 понижает и профиль.
                memory_scope=self._memory_lookup_scope(
                    ctx, purpose, memory_scope),
                # VMQ-M2 (M-04): overview — только person-overview/временной
                # путь (biography/general); bounded-проекция ТОГО ЖЕ вызова,
                # второго retrieval нет.
                include_overview=bool(include_overview))
            return await _rc.retrieve(db, memory, request)
        except Exception:
            logger.warning("[tools] unified memory retrieval failed | "
                           "purpose=%s | chat=%s", purpose,
                           getattr(ctx, "chat_id", None))
            return None

    #: VMQ-MEM-TIME (§5): purpose, чей профиль строится из НЕСКОЛЬКИХ
    #: периодов истории человека (`biography`/общий обзор). Identity,
    #: внешность, речь и связи — действующие сведения (`operative`).
    _MEMORY_SCOPE_HISTORY_PURPOSES = frozenset({"biography", "general"})

    @classmethod
    def _memory_lookup_scope(cls, ctx, purpose: str,
                             memory_scope: str | None = None) -> str:
        """Политика охвата памяти для профиля (§5), закрытый набор.

        Источник — `L1Plan.memory_scope` (через `ToolContext`), нормализация
        серверная: явное `operative` («что сейчас») понижает и профиль,
        `historical` не понижается, отсутствие/мусор → `auto` (по существу).
        Никаких словарных триггеров года.
        """
        if str(purpose or "") not in cls._MEMORY_SCOPE_HISTORY_PURPOSES:
            return "operative"
        value = str(memory_scope or getattr(ctx, "memory_scope", "") or "")
        value = value.strip().lower()
        if value == "operative":
            return "operative"
        if value == "historical":
            return "historical"
        return "auto"

    @staticmethod
    def _memory_lookup_row_get(row, key: str, default=None):
        """Поле строки graph_facts (dict или sqlite3.Row) без исключений."""
        try:
            if isinstance(row, dict):
                return row.get(key, default)
            return row[key]
        except Exception:
            return default

    async def _memory_lookup_unified_items(self, ctx, result, max_items: int,
                                           *, entity_types=("graph_fact",)
                                           ) -> tuple[list, list]:
        """Кандидаты единого retrieval → прежний envelope фактов/источников.

        Отбор/ранжирование — в `retrieve`; здесь только сборка envelope и
        bounded batch-чтение полных строк уже отобранных фактов
        (`get_graph_fact_records`, не поиск) — поэтому weight/status/source
        остаются прежними. Порядок отбора сохраняется."""
        facts: list = []
        sources: list = []
        if result is None:
            return facts, sources
        types = tuple(entity_types or ())
        limit = max(1, int(max_items))
        # Отобранные строки graph_facts приходят вместе с результатом
        # (`fact_rows` — канал их уже прочитал); второго чтения нет.
        by_id: dict = {}
        if "graph_fact" in types:
            for row in getattr(result, "fact_rows", ()) or ():
                try:
                    by_id[int(self._memory_lookup_row_get(row, "id"))] = row
                except (TypeError, ValueError):
                    continue
        for cand in getattr(result, "candidates", ()) or ():
            if len(facts) >= limit:
                break
            entity_type = getattr(cand, "entity_type", "")
            if entity_type not in types:
                continue
            if entity_type == "graph_fact":
                try:
                    row = by_id.get(int(str(getattr(cand, "entity_id", ""))))
                except (TypeError, ValueError):
                    row = None
                if row is None:
                    continue
                try:
                    data = dict(row)
                except (TypeError, ValueError):
                    continue
                fact = self._memory_lookup_fact_item(data)
                facts.append(fact)
                sources.append(self._memory_lookup_source_item(data))
            else:
                built = self._memory_lookup_candidate_message_item(cand)
                if built is None:
                    continue
                facts.append(built["fact"])
                sources.append(built["source"])
        return facts, sources

    @staticmethod
    def _memory_lookup_candidate_message_item(cand):
        """Кандидат-сообщение единого retrieval → короткий факт + источник."""
        text = str(getattr(cand, "preview", "") or "").strip()
        if not text:
            return None
        ref = str(getattr(cand, "id", "") or "")
        ts = int(getattr(cand, "sent_at", 0) or 0) or None
        # SXR-C2-01: фрагмент отдаётся целиком (срез 240 удалён).
        fact = {"text": text,
                "confidence": "unknown", "weight": None, "time": ts,
                "source_id": ref}
        source = {"kind": "message", "ref": ref, "origin": "chat_history",
                  "ts": ts}
        return {"fact": fact, "source": source}

    async def _memory_lookup_general(self, ctx, person, max_items) -> dict:
        """general: lazy RAG — graph-факты + релевантные сообщения (D3).

        MEMORY-06 (§4.4/§7.5): сначала ЕДИНЫЙ retrieval (exact/FTS/vector/
        reply/episode через один `retrieve`, плюс канал `subject` — факты о
        человеке, отобранные по субъекту, а не по тексту); если зависимостей
        для него нет (двойник без каналов) — прежний путь без изменений.
        Порядок здесь — типизированный ранг: general смешивает факты о
        субъекте с релевантными сообщениями (прежняя семантика D3)."""
        unified = await self._memory_lookup_unified(
            ctx, person, purpose="general", max_items=max_items,
            preserve_channel_order=False, include_overview=True)
        subject_facts, subject_sources = \
            await self._memory_lookup_subject_profile_facts(
                ctx, person, max_items)
        if unified is not None:
            facts, sources = await self._memory_lookup_unified_items(
                ctx, unified, max_items,
                entity_types=("graph_fact", "message"))
            facts, sources = self._memory_lookup_merge_items(
                subject_facts, subject_sources, facts, sources, max_items)
            if facts:
                extra = self._memory_lookup_overview_extra(unified)
                extra["subject_material"] = \
                    self._memory_lookup_subject_material(facts)
                return self._memory_lookup_payload(
                    "ok", "general", person, facts, sources, extra=extra)
        memory = getattr(self.deps, "memory", None)
        name = person.get("name") or ""
        # SXR-C2-01: число сообщений = явный/дефолтный max_items запроса,
        # скрытого потолка 5/10 больше нет.
        message_cap = max(1, int(max_items))
        facts, sources = [], []
        if memory is not None and hasattr(memory, "get_rag_facts"):
            try:
                rag = await memory.get_rag_facts(ctx.chat_id, name)
            except Exception:
                rag = []
            for entry in rag or []:
                built = self._memory_lookup_rag_fact_item(entry)
                if built is None:
                    continue
                facts.append(built["fact"])
                sources.append(built["source"])
                if len(facts) >= max_items:
                    break
        if (memory is not None and hasattr(memory, "search_long_term")
                and len(facts) < max_items):
            try:
                rows = await memory.search_long_term(
                    ctx.chat_id, keywords(name), limit=message_cap)
            except Exception:
                rows = []
            for row in rows or []:
                built = self._memory_lookup_message_item(row)
                if built is None:
                    continue
                facts.append(built["fact"])
                sources.append(built["source"])
                if len(facts) >= max_items:
                    break
        if not facts and memory is not None \
                and hasattr(memory, "get_rag_context"):
            try:
                text = await memory.get_rag_context(ctx.chat_id, name)
            except Exception:
                text = ""
            text = str(text or "").strip()
            if text:
                facts.append({
                    "text": text,
                    "confidence": "unknown", "weight": None, "time": None,
                    "source_id": "rag:context"})
                sources.append({"kind": "rag", "ref": "rag:context",
                                "origin": "rag", "ts": None})
        facts, sources = self._memory_lookup_merge_items(
            subject_facts, subject_sources, facts, sources, max_items)
        subject_material = self._memory_lookup_subject_material(facts)
        if not facts:
            return self._memory_lookup_payload(
                "ok", "general", person, [], [], no_data=True,
                empty_reason="empty",
                extra={"subject_material": subject_material})
        return self._memory_lookup_payload(
            "ok", "general", person, facts, sources,
            extra={"subject_material": subject_material})

    async def _memory_lookup_speech_style(self, ctx, person,
                                          max_items) -> dict:
        """speech_style: bounded per-user slice + patterns досье → compact
        профиль. Системная личность бота НЕ меняется (стилизация — дело
        caller'а, §34).

        MEMORY-06 (§7.5): срез собственной речи человека читается ТЕМ ЖЕ
        единым retrieval (канал `recent` + `scope='participants'` с uid
        субъекта — существующее bounded-чтение `get_recent_messages`), а не
        прямым обращением к БД из ветки. Прежний lazy-RAG фолбэк не нужен:
        `recent` уже является каналом единого контракта."""
        db = getattr(self.deps, "db", None)
        uid = person.get("user_id")
        # SXR-C2-01: срез речи = запрошенный max_items (скрытых 5/10 нет).
        slice_cap = max(1, int(max_items))
        participants = ()
        if uid is not None:
            try:
                participants = (int(uid),)
            except (TypeError, ValueError):
                participants = ()
        result = await self._memory_lookup_unified(
            ctx, person, purpose="speech_style",
            max_items=max(slice_cap, _MEMORY_LOOKUP_STYLE_MIN_MESSAGES),
            channels=("recent",), participants=participants)
        facts, sources = await self._memory_lookup_unified_items(
            ctx, result, slice_cap, entity_types=("message",))
        facts, sources = list(facts[:slice_cap]), list(sources[:slice_cap])
        dossier = await self._memory_lookup_generated_dossier(db, ctx, person)
        if dossier:
            patterns = [str(x).strip() for x in (dossier.get("patterns") or [])
                        if str(x).strip()]
            themes = [str(x).strip() for x in (dossier.get("themes") or [])
                      if str(x).strip()]
            profile = self._memory_lookup_style_profile(patterns, themes)
            if profile:
                ts = int(dossier.get("updated_at") or 0) or None
                facts.append({"text": profile, "confidence": "unknown",
                              "weight": None, "time": ts,
                              "source_id": "dossier_portrait"})
                sources.append({"kind": "profile", "ref": "dossier_patterns",
                                "origin": "dossier_portrait", "ts": ts})
        if not facts:
            return self._memory_lookup_payload(
                "ok", "speech_style", person, [], [], no_data=True,
                empty_reason="empty")
        return self._memory_lookup_payload(
            "ok", "speech_style", person, facts, sources)

    async def _memory_lookup_generated_dossier(self, db, ctx, person):
        """Reuse `db.get_generated_dossier` (Слой Б) — fail-open → None."""
        getter = getattr(db, "get_generated_dossier", None)
        name = person.get("name")
        if not callable(getter) or not name:
            return None
        try:
            return await getter(ctx.chat_id, name)
        except Exception:
            logger.warning("[tools] memory lookup dossier read failed | "
                           "chat=%s", getattr(ctx, "chat_id", None))
            return None

    def _memory_lookup_fact_item(self, row: dict) -> dict:
        """graph_facts-строка → факт envelope (per-fact confidence/source).

        VMQ-MEM-TIME (§6): аддитивные поля `status`, `valid_now`, `as_of_year`
        — Writer (и человек) видит, историчность это или действующее
        сведение. Промпты не меняются: маркировка живёт в данных, как
        «(не подтверждено)». `confidence` — по R (вес+provenance), статус
        `archived_fact` её НЕ понижает (квота ≠ ложность).
        """
        weight = row.get("weight")
        status = str(row.get("status") or "")
        now = int(time.time())
        expires_at = row.get("expires_at")
        valid_now = status == "confirmed"
        if valid_now and expires_at not in (None, ""):
            try:
                valid_now = int(expires_at) > now
            except (TypeError, ValueError):
                valid_now = True
        ts = row.get("message_timestamp") or row.get("created_at")
        as_of_year = None
        try:
            if ts:
                as_of_year = datetime.datetime.fromtimestamp(
                    int(ts), datetime.timezone.utc).year
        except (TypeError, ValueError, OSError, OverflowError, AttributeError):
            as_of_year = None
        return {
            "text": str(row.get("fact") or "").strip(),
            "confidence": self._memory_lookup_conf_label(
                status, weight),
            "weight": float(weight) if weight is not None else None,
            "time": int(row.get("message_timestamp")
                        or row.get("created_at") or 0) or None,
            "source_id": resolve_item_id(
                tg_message_id=row.get("tg_message_id"), fact_id=row.get("id")),
            "status": status,
            "valid_now": bool(valid_now),
            "as_of_year": as_of_year,
            # VMQ-MEM/TIME Slice B (15.11.2026): субъектные ссылки строки.
            # `subject_ref_id`/`target_user` — о ком факт, `speaker_author_id` —
            # кто его сообщил (роль приходит отдельно, `subject_role`).
            # `author=subject` здесь не подставляется: отсутствие ссылки
            # остаётся отсутствием.
            "subject_ref_id": row.get("subject_ref_id"),
            "speaker_author_id": row.get("speaker_author_id"),
            "target_user": str(row.get("target_user") or "") or None,
            "attribution_method": str(row.get("attribution_method") or "")
                                  or None,
            "provenance_channel": str(row.get("provenance_channel") or "")
                                  or None,
            "subject_role": str(row.get("subject_role") or "") or None,
            # VMQ-MEM-TIME (§5, блокер 3 ре-ревью 10.11.2026): строка —
            # исторический контекст ЧАТА без привязки к субъекту (архив
            # импортирован без `subject_ref_id`/`target_user`/автора).
            # `True` = это НЕ сведение о названном человеке.
            "unattributed": bool(row.get("unattributed")),
        }

    def _memory_lookup_source_item(self, row: dict) -> dict:
        ts = int(row.get("message_timestamp")
                 or row.get("created_at") or 0) or None
        year = None
        if ts:
            try:
                year = datetime.datetime.fromtimestamp(
                    ts, datetime.timezone.utc).year
            except (ValueError, OSError, OverflowError):
                year = None
        return {
            "kind": "graph_fact",
            "ref": resolve_item_id(tg_message_id=row.get("tg_message_id"),
                                   fact_id=row.get("id")),
            "origin": str(row.get("origin") or ""),
            "ts": ts,
            "year": year,
            "subject_ref_id": row.get("subject_ref_id"),
            "speaker_author_id": row.get("speaker_author_id"),
            "subject_role": str(row.get("subject_role") or "") or None,
        }

    async def _memory_lookup_subject_profile_facts(self, ctx, person,
                                                   max_items) -> tuple:
        """VMQ-MEM/TIME Slice B: субъектный материал нескольких периодов.

        Единственное чтение — `DatabaseService.get_subject_profile_facts`
        (факты О субъекте + его собственная атрибуция `speaker_author_id`,
        годовая квота). Чужие строки не подмешиваются; роль
        `subject|speaker` остаётся в факте. Двойник без чтения → пусто
        (честная деградация, второй поиск не создаётся)."""
        db = getattr(self.deps, "db", None)
        reader = getattr(db, "get_subject_profile_facts", None)
        name = str(person.get("name") or "").strip()
        if not callable(reader) or not name:
            return [], []
        uid = person.get("user_id")
        try:
            rows = await reader(
                int(ctx.chat_id), name, max(1, int(max_items)),
                int(time.time()),
                user_id=(int(uid) if uid is not None else None))
        except Exception:
            logger.warning("[tools] subject profile read failed | chat=%s",
                           getattr(ctx, "chat_id", None))
            return [], []
        facts: list = []
        sources: list = []
        for row in rows or ():
            try:
                data = dict(row)
            except (TypeError, ValueError):
                continue
            if not str(data.get("fact") or "").strip():
                continue
            facts.append(self._memory_lookup_fact_item(data))
            sources.append(self._memory_lookup_source_item(data))
            if len(facts) >= max(1, int(max_items)):
                break
        # Канонические сообщения самого автора (P1): профиль не ограничен
        # graph_facts, где за 2023/2024 фактов о нём может не быть. Это
        # ТОЧНЫЙ uid, не author=subject fallback.
        # Slice D (review r1, TIME-02): субъектные факты могут заполнить ВЕСЬ
        # envelope одним годом (топ-автор: 10/10 фактов 2026) — тогда сообщения
        # не читались вовсе (`len(facts) < max_items`). Теперь для известного
        # uid резервируется годовая квота `max_items // 5` под недостающие
        # старые годы; релевантные факты вытесняются только в пределах этой
        # резервации. Если субъектных фактов нет — берутся все сообщения.
        message_reader = getattr(db, "get_author_message_periods", None)
        current_year = datetime.datetime.now(datetime.timezone.utc).year
        limit_items = max(1, int(max_items))
        covered_years = {int(fact["as_of_year"]) for fact in facts
                         if fact.get("as_of_year")}
        covered_old = any(year != current_year for year in covered_years)
        if callable(message_reader) and uid is not None and not covered_old:
            try:
                message_rows = await message_reader(
                    int(ctx.chat_id), int(uid), limit_items)
            except Exception:
                logger.warning("[tools] subject message read failed | "
                               "chat=%s", getattr(ctx, "chat_id", None))
                message_rows = []
            reserve = max(1, limit_items // 5)
            # Slice D / N2 (ARCH_DECISION): `reserve` — ПОЛ, а не потолок.
            # Свободный конверт сначала: при неполном facts-конверте добираем
            # до свободного места, при полном — прежние `reserve` слотов.
            free_slots = max(0, limit_items - len(facts))
            target = max(1, reserve, free_slots)
            additions: list = []
            added_refs: set = set()
            seen_years = set(covered_years)

            def _build_addition(row):
                try:
                    year = (int(row.get("as_of_year"))
                            if row.get("as_of_year") is not None else None)
                except (TypeError, ValueError):
                    year = None
                if year is None or year == current_year:
                    return None
                built = self._memory_lookup_message_item(row)
                if built is None:
                    return None
                fact = built["fact"]
                ref = str(fact.get("source_id") or "")
                if not ref or ref in added_refs:
                    return None
                fact.update({
                    "as_of_year": year,
                    "speaker_author_id": int(uid),
                    "subject_role": "speaker",
                    "authored_by_subject": True,
                })
                source = built["source"]
                source.update({"speaker_author_id": int(uid),
                               "year": year,
                               "subject_role": "speaker"})
                return fact, source, year, ref

            # Проход 1 — разнообразие: по одной строке на недостающий год.
            for row in message_rows or ():
                if len(additions) >= reserve:
                    break
                built = _build_addition(row)
                if built is None:
                    continue
                fact, source, year, ref = built
                if year in seen_years:
                    continue
                additions.append((fact, source))
                added_refs.add(ref)
                seen_years.add(year)
            # Проход 2 — добить свободные слоты остальными старыми строками.
            for row in message_rows or ():
                if len(additions) >= target:
                    break
                built = _build_addition(row)
                if built is None:
                    continue
                fact, source, _year, ref = built
                additions.append((fact, source))
                added_refs.add(ref)
            if additions:
                keep = max(0, limit_items - len(additions))
                facts = facts[:keep]
                sources = sources[:len(facts)]
                for fact, source in additions:
                    facts.append(fact)
                    sources.append(source)
        return facts, sources

    @staticmethod
    def _memory_lookup_merge_items(facts, sources, extra_facts, extra_sources,
                                   max_items) -> tuple:
        """Слить два набора fact/source без дублей по `source_id`.

        Порядок первого набора сохраняется; субъектные строки добавляются
        после, только если их источника ещё нет. Размер ограничен
        `max_items` (бюджет envelope не расширяется)."""
        merged_facts = list(facts or ())
        merged_sources = list(sources or ())
        seen = {str(f.get("source_id") or "") for f in merged_facts
                if isinstance(f, dict)}
        for fact, source in zip(extra_facts or (), extra_sources or ()):
            if len(merged_facts) >= max(1, int(max_items)):
                break
            key = str((fact or {}).get("source_id") or "")
            if key and key in seen:
                continue
            merged_facts.append(fact)
            merged_sources.append(source)
            if key:
                seen.add(key)
        return merged_facts, merged_sources

    @staticmethod
    def _memory_lookup_subject_material(facts) -> dict:
        """Покрытие субъектного материала: сколько строк с реальной ссылкой
        на субъекта/его речь и какие годы. Нет таких строк → честная причина,
        а не author=subject fallback."""
        bound: list = []
        for fact in facts or ():
            if not isinstance(fact, dict):
                continue
            if fact.get("unattributed"):
                continue
            if (fact.get("subject_ref_id") or fact.get("speaker_author_id")
                    or fact.get("target_user") or fact.get("subject_role")):
                bound.append(fact)
        years = sorted({int(fact["as_of_year"]) for fact in bound
                        if fact.get("as_of_year")})
        return {
            "subject_bound": len(bound),
            "years": years,
            "limitation": ("" if bound else "no_subject_bound_material"),
        }

    def _memory_lookup_rag_fact_item(self, entry):
        """RAG-факт (4-кортеж origin/fact/ts/target или dict) → fact+source."""
        if isinstance(entry, dict):
            origin = str(entry.get("origin") or "")
            text = str(entry.get("fact") or entry.get("text") or "").strip()
            ts = int(entry.get("rag_ts") or entry.get("message_timestamp")
                     or entry.get("created_at") or 0) or None
        elif isinstance(entry, (tuple, list)) and len(entry) >= 2:
            origin = str(entry[0] or "")
            text = str(entry[1] or "").strip()
            ts = (int(entry[2] or 0) or None) if len(entry) > 2 else None
        else:
            return None
        if not text:
            return None
        fact = {"text": text,
                "confidence": "unknown", "weight": None, "time": ts,
                "source_id": ""}
        source = {"kind": "rag", "ref": "", "origin": origin or "rag",
                  "ts": ts}
        return {"fact": fact, "source": source}

    def _memory_lookup_message_item(self, row):
        """smart_messages-строка → факт ЦЕЛИКОМ + msg/tg-источник."""
        try:
            item = dict(row)
        except (TypeError, ValueError):
            return None
        text = str(item.get("text") or "").strip()
        if not text:
            return None
        ts = int(item.get("timestamp") or 0) or None
        ref = resolve_item_id(tg_message_id=item.get("tg_message_id"),
                              message_id=item.get("id"))
        fact = {"text": text,
                "confidence": "unknown", "weight": None, "time": ts,
                "source_id": ref}
        source = {"kind": "message", "ref": ref, "origin": "chat_history",
                  "ts": ts}
        return {"fact": fact, "source": source}

    @staticmethod
    def _memory_lookup_dossier_extra(facts) -> dict:
        """Reuse `format_dossier_block` для компактного рендера фактов.

        VMQ-MEM-TIME (§5, ре-ревью 10.11.2026): строки с `unattributed`
        (история ЧАТА, не привязанная к субъекту) в досье НЕ попадают.
        Досье — компактная сводка О ЧЕЛОВЕКЕ; даже помеченная строка внутри
        него читается как сведение о нём, поэтому такой факт остаётся только
        в `facts` и в RAG-блоке (где несёт «(общий контекст чата)»).
        """
        try:
            from services.dossier_prompts import format_dossier_block
            texts = [str(f.get("text") or "") for f in facts
                     if isinstance(f, dict) and not f.get("unattributed")
                     and str(f.get("text") or "").strip()]
            # SXR-C2-01: без символьного бюджета 4000 (0 = без ограничения);
            # факты уже присутствуют в `facts` — это компактный рендер.
            block = format_dossier_block(texts, [], 0)
        except Exception:
            block = ""
        return {"dossier": block} if block else {}

    @staticmethod
    def _memory_lookup_overview_extra(result) -> dict:
        """Bounded overview в envelope person-overview (VMQ-M2, M-04).

        Источник — `RetrievalResult.overview` ТОГО ЖЕ вызова (никакого
        второго retrieval/чтения): coverage, независимые периоды,
        контрпримеры и limitations в существующем едином формате модуля
        (`mca_retrieval_context.overview_bundle_slots`). Нет overview →
        ``{}`` (прежний envelope байт-в-байт)."""
        overview = getattr(result, "overview", None)
        if overview is None:
            return {}
        try:
            from services import mca_retrieval_context as _rc
            slots = _rc.overview_bundle_slots(overview)
        except Exception:
            return {}
        if not slots:
            return {}
        return {
            "coverage": [str(line) for line in slots.get("coverage") or ()],
            "independent_periods": [str(value) for value
                                    in slots.get("independent_periods") or ()],
            "counterexamples": [str(line) for line
                                in slots.get("counterexamples") or ()],
            "limitations": [str(code) for code in
                            slots.get("limitations") or ()],
        }

    @staticmethod
    def _memory_lookup_portrait_item(dossier: dict) -> dict:
        text = str(dossier.get("portrait") or "").strip()
        if not text:
            patterns = [str(x).strip() for x in (dossier.get("patterns") or [])
                        if str(x).strip()]
            themes = [str(x).strip() for x in (dossier.get("themes") or [])
                      if str(x).strip()]
            parts = []
            if patterns:
                parts.append("Паттерны: " + "; ".join(patterns))
            if themes:
                parts.append("Темы: " + "; ".join(themes))
            text = " ".join(parts)
        # SXR-C2-01: портрет-производная отдаётся целиком (срез 600 удалён).
        return {"text": text,
                "confidence": "unknown", "weight": None,
                "time": int(dossier.get("updated_at") or 0) or None,
                "source_id": "dossier_portrait"}

    @staticmethod
    def _memory_lookup_style_profile(patterns, themes) -> str:
        # SXR-C2-01: без среза «первые 5» и без потолка 600 — весь профиль.
        parts = []
        if patterns:
            parts.append("Паттерны речи: " + "; ".join(patterns))
        if themes:
            parts.append("Темы: " + "; ".join(themes))
        return " ".join(parts)

    @staticmethod
    def _memory_lookup_conf_label(status, weight) -> str:
        """graph_facts.status+weight → confirmed/likely/unconfirmed (D4).

        VMQ-MEM-TIME (§6): `archived_fact` (вытеснение квотой) — не признак
        недостоверности: достоверность считается из веса и provenance, статус
        квоты в неё не входит. `valid_now`/`as_of_year` несут историчность
        отдельными полями.
        """
        if str(status or "").strip().lower() not in ("confirmed",
                                                     "archived_fact"):
            return "unconfirmed"
        try:
            value = float(weight) if weight is not None else None
        except (TypeError, ValueError):
            value = None
        if value is None or value >= _MEMORY_LOOKUP_CONFIRMED_WEIGHT:
            return "confirmed"
        return "likely"

    @staticmethod
    def _memory_lookup_is_appearance(text: str) -> bool:
        low = str(text or "").casefold()
        return any(stem in low for stem in _APPEARANCE_LEXICON)

    @staticmethod
    def _memory_lookup_person_dict(person: dict) -> dict:
        out = {
            "name": str(person.get("name") or ""),
            "user_id": person.get("user_id"),
            "resolution": str(person.get("resolution") or "resolved"),
        }
        aliases = list(person.get("aliases") or [])
        if aliases:
            out["aliases"] = aliases
        if out["resolution"] == "ambiguous":
            out["candidates"] = list(person.get("candidates") or [])
        return out

    @staticmethod
    def _memory_lookup_confidence(facts) -> dict:
        """Агрегат подтверждённости (D4): нет носителя → available=false/unknown;
        ни один элемент не помечен confirmed без подтверждения носителем."""
        labels = [str(f.get("confidence") or "unknown") for f in facts or []]
        weights = [float(f.get("weight")) for f in facts or []
                   if f.get("weight") is not None]
        if not labels or all(lbl == "unknown" for lbl in labels):
            return {"available": False, "label": "unknown", "value": None}
        if "confirmed" in labels:
            label = "confirmed"
        elif "likely" in labels:
            label = "likely"
        else:
            label = "unconfirmed"
        return {"available": True, "label": label,
                "value": max(weights) if weights else None}

    @staticmethod
    def _memory_lookup_time_context(facts) -> dict:
        times = [int(f.get("time")) for f in facts or [] if f.get("time")]
        if not times:
            return {"from": None, "to": None, "label": ""}
        lo, hi = min(times), max(times)
        try:
            y_lo = datetime.datetime.fromtimestamp(lo).year
            y_hi = datetime.datetime.fromtimestamp(hi).year
        except (ValueError, OSError, OverflowError):
            return {"from": lo, "to": hi, "label": ""}
        label = str(y_lo) if y_lo == y_hi else f"{y_lo}–{y_hi}"
        return {"from": lo, "to": hi, "label": label}

    def _memory_lookup_payload(self, status, purpose, person, facts, sources,
                               *, no_data=False, empty_reason="",
                               extra=None) -> dict:
        """Envelope из 5 полей §33 (D4) + служебные (status/purpose/person/
        no_data/empty_reason/truncated). SXR-C2-01: без скрытого среза 20 —
        набор уже ограничен явным `max_items` запроса."""
        facts = list(facts or [])
        sources = list(sources or [])
        is_empty = bool(no_data) or not facts
        payload = {
            "status": status,
            "purpose": purpose,
            "person": self._memory_lookup_person_dict(person),
            "facts": facts,
            "sources": sources,
            "confidence": self._memory_lookup_confidence(facts),
            "time_context": self._memory_lookup_time_context(facts),
            "no_data": is_empty,
            "empty_reason": (empty_reason if is_empty else ""),
            "truncated": False,
        }
        if extra:
            payload.update(extra)
        return payload

    # ── recognize_image (MCA-19, ADR-1028-19 D22/D23, round 10.43) ────────

    async def _recognize_image(self, arguments: dict, ctx: ToolContext) -> str:
        """Vision-инструмент (канон 13): target MessageRef → ЕДИНЫЙ сервис
        mca-19 (`mca_vision.recognize_target`; auto/manual/tool — один вход).
        ACL (D22): chat scope — из доверенного рантайма (ctx.chat_id); цель
        в ДРУГОМ чате отклоняется (кэш/права не переносятся, TH-5);
        произвольные URL/API key/модель от LLM НЕ принимаются (schema
        additionalProperties: false + игнор неизвестных полей).
        Серверная проверка OFF — defence in depth (инструмент может быть
        скрыт из набора, устаревший вызов всё равно получает честный
        disabled). Результат — JSON ToolResult-контракта D22 (прецедент
        get_user_context): status ready/pending/disabled/unavailable/
        unsupported/ambiguous/missing/failed + reason из финального
        словаря (269) + cache_hit/analysis_revision/source refs.
        Pending — связка с job; «посмотрю» ≠ «посмотрел» (D23)."""
        import json as _json
        from services import mca_gates, mca_vision
        if not (mca_gates.vision_enabled()
                and mca_gates.vision_tool_enabled()):
            return _json.dumps({"status": "disabled",
                                "reason": "vision_disabled"},
                               ensure_ascii=False)
        db = self.deps.db
        if db is None:
            return _json.dumps({"status": "failed",
                                "reason": "vision_unavailable"},
                               ensure_ascii=False)
        args = arguments if isinstance(arguments, dict) else {}
        target = args.get("target") if isinstance(args.get("target"),
                                                  dict) else {}
        try:
            target_chat = int(target.get("chat_id"))
            target_msg = int(target.get("message_id"))
        except (TypeError, ValueError, AttributeError):
            return _json.dumps(
                {"status": "failed", "reason": "vision_failed",
                 "note": "target required: chat_id + message_id"},
                ensure_ascii=False)
        if target_chat != int(ctx.chat_id):
            # TH-5/SC-R3c: другой чат — вне ACL доверенного рантайма.
            return _json.dumps(
                {"status": "missing", "reason": "vision_missing_source",
                 "out_of_scope": True},
                ensure_ascii=False)
        reply_id = (target_msg or getattr(ctx, "media_target_message_id", None)
                    or ctx.reply_to_message_id)
        selector = str(args.get("asset_selector") or "").strip() or None
        question = str(args.get("question") or "").strip()[:200]
        try:
            result = await mca_vision.recognize_target(
                db, chat_id=int(ctx.chat_id), reply_tg_id=reply_id,
                selector=selector, question=question,
                wait_seconds=mca_vision.RECOGNIZE_TOOL_WAIT_SECONDS)
        except Exception as exc:
            logger.warning("[tools] recognize_image failed | error=%s",
                           type(exc).__name__)
            return _json.dumps({"status": "failed",
                                "reason": "vision_failed"},
                               ensure_ascii=False)
        return _json.dumps(result, ensure_ascii=False)

    # ── fact_check (MCA-20, ADR-1028-20 D4/§7.5, round 10.44) ─────────────

    @staticmethod
    def _guard_tool_verdict(run):
        """CFG-07C-G-хвост (07C.5, v2-only): human-language verdict-текст
        tool-ответа агент ретранслирует в чат → public_speech_guard.
        Служебные поля конверта (reason-коды/статусы/даты/claim) — машинный
        JSON, НЕ трогаются (07C.5: guard не применяется к машинному JSON).
        BGS-03: guard только наблюдает — verdict-текст возвращается
        байт-в-байт (находки видны в событии/логе). Сбой guard'а → run как
        есть (fail-soft)."""
        try:
            from services.public_speech_guard import guard_public_text
            g = guard_public_text(run.verdict_text)
        except Exception:
            logger.warning("[tools] fact_check speech guard failed — "
                           "passthrough", exc_info=True)
            return run
        if not g.findings:
            return run
        logger.warning("[tools] fact_check guard | findings=%s | "
                       "repaired=%s", ",".join(g.findings), g.repaired)
        try:
            from services import temporal_factcheck as tf
            tf.stage_event("egress_guard", "failed",
                           reason_code=",".join(g.findings)[:120])
        except Exception:      # события не рвут tool-ответ
            pass
        if not g.text:
            return None
        return (dataclasses.replace(run, verdict_text=g.text)
                if g.changed else run)

    async def _fact_check(self, arguments: dict, ctx: ToolContext) -> str:
        """Tool временного фактчека (канон 14): ОДИН адаптер к общему
        сервису (FactCheckService.check_claim_envelope) — не второй
        пайплайн (CA-20-1). ACL (D2/D4): scope — из доверенного рантайма
        (ctx.chat_id); target чужого чата отклоняется; chat_id/URL/даты
        от LLM НЕ принимаются (additionalProperties: false + игнор).
        claim_period_hint — НЕавторитетная extracted-подсказка (D5).
        Серверная проверка OFF — defence in depth (K2/каталог-тумблер).
        Свободный текст без цели → explicit unknown origin без выдуманных
        message/date (D3). Рекурсия невозможна: стадии — data-only
        (service.tool_router в адаптере не передаётся), belt-and-suspenders
        depth-guard в tool loop (CA-20-12). ToolResult-контракт D4:
        status ∈ {ready, disabled, unavailable, insufficient_evidence,
        failed} + payload. CFG-06 (REV-CFG-06 F1, 06B.1/06H.2): при v2 ON
        (pipeline_v2_enabled) tool-интент идёт через ЕДИННЫЙ контур
        оркестратора, как handler-маршрут: suitability-gate + широкий
        контекст ДО платного поиска; no_claim/ambiguous → структурный
        JSON агенту БЕЗ платного поиска (status="skipped"); иначе тот же
        check_claim_envelope с chat_context=feed. OFF → прежний вызов
        байт-в-байт (2.58.98)."""
        import json as _json
        from services import mca_gates, temporal_factcheck as tf
        if not (mca_gates.temporal_factcheck_enabled()
                and mca_gates.temporal_factcheck_tool_enabled()
                and bool(getattr(settings, "TEMPORAL_TOOL_ENABLED", True))):
            return _json.dumps({"status": "disabled",
                                "reason": "fact_check_disabled"},
                               ensure_ascii=False)
        args = arguments if isinstance(arguments, dict) else {}
        claim = str(args.get("claim") or "").strip()
        if not claim:
            return _json.dumps(
                {"status": "failed", "reason": "temporal_envelope_rejected",
                 "note": "claim required"},
                ensure_ascii=False)
        mode = str(args.get("mode") or "").strip() or None
        if mode is not None and mode not in tf.ASSESSMENT_MODES:
            # D7/F-1: невалидный mode от LLM — честный отказ, не молча
            # (существующий reason-код, без молчаливой подмены дефолтом).
            return _json.dumps({"status": "failed",
                                "reason": "temporal_envelope_rejected",
                                "note": "invalid mode"},
                               ensure_ascii=False)
        # CFG-06 (live 2.58.91, finding 5): референтный вопрос («бот, это
        # правда?» / «проверь его слова» / «не врёт?») — claim берётся из
        # replied-сообщения (тот же кейс, что канонический reply-фактчек 0g,
        # ``handlers.factcheck``: цель reply'я и есть проверяемый текст).
        # Собственный claim и нереферентные вопросы («как работает фактчек?»)
        # не подменяются. Единый пайплайн: тот же envelope-путь ниже.
        reply_text = str(getattr(ctx, "reply_source_text", "") or "").strip()
        reply_src_id = getattr(ctx, "reply_source_message_id", None)
        claim_from_reply = bool(reply_text and reply_src_id is not None
                                and tf.is_referential_claim(claim))
        # BD-9 (§1.4/M7): происхождение тезиса tool-маршрута фиксируется
        # явно: тезис пришёл от LLM (`tool_claim`) и мог быть усечён. Это
        # допустимо для tool-ветки, но обязано быть видно в трассе, а не
        # выглядеть как дословный текст цели.
        claim_origin = "tool_claim"
        if claim_from_reply:
            # SXR-C2: тезис из replied-сообщения передаётся в фактчек ЦЕЛИКОМ
            # (срез 300 удалён): усечённый тезис менял предмет проверки.
            claim = reply_text
        target = args.get("target") if isinstance(args.get("target"),
                                                  dict) else {}
        try:
            target_chat = int(target.get("chat_id"))
            target_msg = int(target.get("message_id"))
        except (TypeError, ValueError, AttributeError):
            target_chat, target_msg = None, None
        if target_chat is not None and target_chat != int(ctx.chat_id):
            # CA-20-7/12: другой чат — вне ACL доверенного рантайма.
            return _json.dumps(
                {"status": "unavailable",
                 "reason": "temporal_envelope_rejected",
                 "out_of_scope": True},
                ensure_ascii=False)
        if claim_from_reply and (target_msg is None
                                 or target_msg == ctx.reply_to_message_id):
            # Источник claim'а — replied-сообщение, а не триггер хода:
            # даты/происхождение envelope берутся из него (D2/D5).
            target_msg = int(reply_src_id)
        db = self.deps.db
        ref = tf.InputRef(
            kind="tool", chat_id=int(ctx.chat_id) if ctx.chat_id else None,
            target_tg_message_id=target_msg,
            trigger_tg_message_id=ctx.reply_to_message_id,
            claim_text=claim,
            # F-1/§30.2 `:1783`: явный mode tool-вызова — структурное поле,
            # идёт в envelope МИМО фразового resolver'а (hint — не для enum).
            explicit_mode=mode,
            source_type="text")
        envelope, reject_reason = await tf.build_envelope(db, ref)
        if envelope is None:
            tf.stage_event("target_resolve", "failed",
                           reason_code=reject_reason, chat_id=ctx.chat_id)
            return _json.dumps(
                {"status": "unavailable", "reason": reject_reason},
                ensure_ascii=False)
        try:
            from services.factcheck_service import FactCheckService
            service = FactCheckService(self.deps.search, self.deps.llm)
        except Exception:
            return _json.dumps({"status": "failed",
                                "reason": "provider_unavailable"},
                               ensure_ascii=False)
        # CFG-06 (REV-CFG-06 F1): v2-контур оркестратора на tool-маршруте.
        # Gate ДО платного поиска; сбой гейта → честный failed БЕЗ вызова
        # check_claim_envelope (не обходим gate платным поиском).
        v2 = False
        try:
            from services.factcheck_orchestrator import pipeline_v2_enabled
            v2 = bool(pipeline_v2_enabled())
        except Exception:
            v2 = False
        feed = None
        if v2:
            skip_reason = None
            try:
                from services import factcheck_suitability as fsg
                from services.smart_cache import get_smart_cache
                decision, fctx = await fsg.evaluate_with_expansion(
                    db, int(ctx.chat_id) if ctx.chat_id else 0,
                    claim_text=claim, user_hint=None,
                    target_tg_message_id=target_msg,
                    trigger_tg_message_id=ctx.reply_to_message_id,
                    cache=get_smart_cache())
                feed = fctx.render_feed(
                    projection=SpeechProjection(
                        run_id=f"factcheck-tool:{int(ctx.chat_id or 0)}")) \
                    if fctx is not None else ""
                if decision is not None and decision.decision in (
                        fsg.DECISION_NO_CLAIM, fsg.DECISION_AMBIGUOUS):
                    skip_reason = decision.decision
            except Exception:
                logger.warning("[tools] fact_check v2 gate failed",
                               exc_info=True)
                return _json.dumps({"status": "failed",
                                    "reason": "temporal_insufficient_evidence"},
                                   ensure_ascii=False)
            # CFG-06 06G.3: атрибуционный спор («кто это сказал») —
            # локальная резолюция по ConversationContext ДО платного
            # поиска; совпадения нет → честный skip, реплика найдена →
            # поисковые стадии получают тезис клейма (BGS-01: имена внутри
            # тезиса не вычищаются).
            try:
                from services import factcheck_attribution as fat
                attribution = fat.detect_attribution_claim(claim)
                if (attribution is not None and fat.mention_is_participant(
                        fctx, attribution.author_mention)):
                    if fat.resolve_attribution(fctx, attribution) is None:
                        skip_reason = "attribution_not_found"
                    else:
                        envelope = fat.with_claim_thesis(
                            envelope,
                            fat.attribution_thesis(claim, attribution))
            except Exception:
                logger.warning("[tools] fact_check attribution failed",
                               exc_info=True)
            if skip_reason is not None:
                tf.stage_event("deliver", "skipped",
                               reason_code=skip_reason, chat_id=ctx.chat_id)
                return _json.dumps({"status": "skipped",
                                    "reason": skip_reason},
                                   ensure_ascii=False)
        try:
            if v2:
                run = await service.check_claim_envelope(
                    envelope, chat_context=feed or None)
                run = self._guard_tool_verdict(run)
                if run is None:
                    # CFG-07C-G-хвост: вердикт-текст невыразим (сплошная
                    # метаречь) → честный failed БЕЗ записи прогона и БЕЗ
                    # ретранслируемой агентом метаречи (07C.4).
                    return _json.dumps(
                        {"status": "failed",
                         "reason": "temporal_insufficient_evidence"},
                        ensure_ascii=False)
            else:
                run = await service.check_claim_envelope(envelope)
        except Exception as exc:
            logger.warning("[tools] fact_check failed | error=%s",
                           type(exc).__name__)
            return _json.dumps({"status": "failed",
                                "reason": "temporal_insufficient_evidence"},
                               ensure_ascii=False)
        scope = f"chat:{int(ctx.chat_id)}" if ctx.chat_id else "global"
        run_id = await tf.record_temporal_run(db, run, scope=scope)
        verdict = run.verdict
        # EVOL-REPLY-CONTEXT-INTEGRITY-01 v5 (§9.2/§9.3 п.3/§4.1 P5):
        # результат инструмента читает МОДЕЛЬ, поэтому в нём не должно быть
        # служебных идентификаторов прогона (`run_id` — метаданные §9.2):
        # корреляция уходит в машинный слой (`tf.stage_event(..., pipeline_run_id)`).
        # Зато содержательные опоры — тезис, даты, автор тезиса и РЕАЛЬНЫЕ
        # проверенные ссылки — видны структурно, а не только внутри текста
        # вердикта: модель может на них сослаться, не пересказывая трассу.
        attribution = dict(getattr(envelope, "attribution", None) or {})
        claim_author = str(attribution.get("author") or "").strip() \
            or str(getattr(envelope, "origin_display_name", "") or "").strip()
        evidence_payload = []
        for row in (run.evidence_rows or ()):
            try:
                item = {
                    "url": str(row.get("url") or "").strip() or None,
                    "published_at": row.get("published_at"),
                    "source_kind": str(row.get("source_kind") or "").strip() or None,
                    "excerpt": str(row.get("support") or "").strip()[:300] or None,
                }
            except AttributeError:
                continue
            if item["url"] or item["excerpt"]:
                evidence_payload.append(item)
        # SXR-C2: в фактчек уходит ПОЛНЫЙ тезис (срез 300 удалён); флаг
        # `claim_truncated` теперь описывает только поле ответа `claim`
        # (бюджет отображения 400), а не проверенный тезис.
        claim_truncated = len(str(envelope.claim_text or "")) > 400
        payload = {
            "status": "ready",
            "reason": verdict.reason,
            "claim": envelope.claim_text[:400],
            "claim_author": claim_author or None,
            "factual_verdict": verdict.factual_verdict,
            "temporal_status": verdict.temporal_status,
            "evaluated_period": verdict.evaluated_period,
            "assessment_mode": verdict.assessment_mode,
            "as_of": verdict.as_of,
            "date_source": envelope.date_source,
            "original_published_at": envelope.original_published_at,
            "repost_received_at": envelope.repost_received_at,
            "uncertainty": verdict.uncertainty,
            "evidence": evidence_payload,
            "cache_hit": False,
            "verdict": run.verdict_text[:2000],
            # M7/BD-9: происхождение тезиса tool-ветки и его анкор. Без этих
            # полей пересказ LLM выглядел бы как дословный Target.
            "claim_origin": claim_origin,
            "target_source": "tool",
            "claim_anchor_tg_message_id": (
                int(reply_src_id) if claim_from_reply and reply_src_id
                else target_msg),
            "claim_truncated": claim_truncated,
        }
        tf.stage_event("target_resolve", "success",
                       reason_code="tool_claim", chat_id=ctx.chat_id,
                       pipeline_run_id=run_id)
        tf.stage_event("deliver", "success", chat_id=ctx.chat_id,
                       pipeline_run_id=run_id)
        return _json.dumps(payload, ensure_ascii=False)

    def _resolve_tool_source(self, arguments: dict, ctx: ToolContext,
                             kinds: tuple[str, ...] | None = None):
        """Общий резолв источника медиа-инструментов (F14, §4.5):

        * ``source == "reply"`` → нативный путь при доступном видео (приоритет
          над http-``url`` — спецификация §4.5); иначе нет источника;
        * http(s)-``url`` → ``("link", url, None)``;
        * иначе при нативном медиа в ``ctx.native_media`` (по умолчанию
          video/видео-document) → ``("native", None, media)``;
        * иначе ``(None, None, None)``.

        ``kinds`` — какие виды нативного медиа допустимы: по умолчанию
        ``native_media.VIDEO_KINDS`` (F14, video/document); F19
        ``transcribe_video`` передаёт ``native_media.MEDIA_KINDS``
        (включая voice/video_note). Kill-switch ``NATIVE_MEDIA_TOOLS_ENABLED``
        OFF → нативный резолв не срабатывает (прежнее поведение: нужен
        http-``url``)."""
        allowed = kinds if kinds is not None else native_media.VIDEO_KINDS
        args = arguments if isinstance(arguments, dict) else {}
        url = str(args.get("url") or "").strip()
        source = str(args.get("source") or "").strip().lower()
        native = getattr(ctx, "native_media", None)
        native_ok = (native is not None
                     and getattr(native, "kind", "") in allowed)
        if source == "reply":
            if _native_tools_enabled() and native_ok:
                return "native", None, native
            return None, None, None
        if _is_http_url(url):
            return "link", url, None
        if _native_tools_enabled() and native_ok:
            return "native", None, native
        return None, None, None

    def download_cooldown(self):
        """Public canonical download-cooldown provider (shared with tools)."""
        return self._download_cooldown()

    def _download_cooldown(self):
        """Общий download-кулдаун роутера 4e | None (R10.15-9). Провайдер —
        zero-arg callable (ленивая ссылка на трекер); сбой провайдера → None
        (не роняем tool-loop)."""
        provider = getattr(self.deps, "download_cooldown", None)
        if provider is None:
            return None
        try:
            return provider() if callable(provider) else provider
        except Exception:
            logger.warning("[tools] download cooldown unavailable")
            return None

    async def _download_media(self, arguments: dict, ctx: ToolContext) -> str:
        """Корнер-кейс файлов (ADR-1015-3 §4) + запрос качества (ADR-1017-2).

        Раунд 10.17 (F2, ADR-1017-2 §2 — SUPERSEDE ADR-1016-1 §2 п.3/§3):
        платформенный URL → `probe()` → инлайн-меню качества `tdq:<height>` →
        фиктивный `tool_response {"status":"needs_quality"}`; скачивание
        доводит callback `tdq:` (роутер 4e). Прямой медиа-URL или ЯВНО
        названное пользователем `quality` → скачиваем сразу без меню. Провал
        probe → одна bounded попытка `download(url, None)` без меню.

        Файл шлём САМИ (send_media), в LLM — фиктивный JSON (модель не
        «печатает» видео). Кулдаун (D279) жжётся только после успешного probe
        (ask-ветка) либо успешного download. R17: без URL/текстов в логах."""
        source, url, native = self._resolve_tool_source(arguments, ctx)
        if source is None:
            return _download_status("error", "Некорректная ссылка")
        # MOD-ACL-UX-01 M2.1: гейт модуля — per chat (GLOBAL-дефолт → явный
        # CHAT-override) через канонический резолвер; иначе настройка чата не
        # действовала на tool-путь. Транспорт/DI не останавливаются.
        from services import media_download as _media_download
        if not await _media_download.module_enabled(ctx.chat_id):
            return _download_status("error", "Скачивание отключено")
        if ctx.bot is None:
            return _download_status("error", "Скачивание недоступно")
        # (а) нативный источник (F14): пересылка TG-файла без меню качества и
        # без download-кулдауна (паритет Fast-Track `_handle_native_media`).
        if source == "native":
            return await self._download_native(ctx, native)
        if self.deps.downloader is None:
            return _download_status("error", "Скачивание недоступно")
        # Follow-up R10.15-9: уважаем общий download-кулдаун роутера 4e
        # (тот же трекер через DI-провайдер; R17 — без URL/текстов в логах).
        cooldown = self._download_cooldown()
        if cooldown is not None and ctx.user_id is not None:
            cooldown_refresh(cooldown, hot.get("limits.download_cooldown",
                                               settings.DOWNLOAD_COOLDOWN))
            remaining = await cooldown_remaining(cooldown, ctx.chat_id,
                                                 ctx.user_id)
            if remaining > 0:
                return _download_status("error",
                                        "Скачивание на кулдауне — позже")

        # (а) явное качество ИЛИ прямой медиа-URL → без меню (ADR-1017-2 §2.3/§2.2).
        explicit = self._quality_arg(arguments.get("quality"))
        if explicit is not None or is_direct_media_url(url):
            return await self._download_now(ctx, url, explicit, cooldown)

        # (б) платформа → probe → меню качества (эталон Fast-Track :284-343).
        try:
            probe = await asyncio.wait_for(self.deps.downloader.probe(url),
                                           timeout=_PROBE_TOOL_TIMEOUT)
        except DownloadError as exc:
            # R17: только класс + safe-reason, БЕЗ str(exc) (может нести URL).
            logger.warning(
                "[tools] download probe failed | tool=download_media | "
                "error=%s reason=%s", type(exc).__name__, exc.reason)
            return await self._download_now(ctx, url, None, cooldown)
        except Exception as exc:
            logger.warning(
                "[tools] download probe failed | tool=download_media | "
                "error=%s", type(exc).__name__)
            # (в) bounded fallback: одна попытка без меню (ADR-1017-2 §2.4).
            return await self._download_now(ctx, url, None, cooldown)

        # D279: touch только после успешного probe (fail кулдаун не жжёт).
        # Ревью-итер.1 L5: touch — ПОСЛЕ успешной отправки меню, чтобы провал
        # доставки не оставлял пользователя без меню, но с кулдауном.
        title = getattr(probe, "title", None)
        qualities = getattr(probe, "qualities", ()) or ()
        store_tool_download_pending(
            ctx.chat_id, ctx.user_id, url=url, title=title,
            qualities=qualities, trigger_message_id=ctx.reply_to_message_id)
        try:
            await self._send_quality_menu(ctx, title, qualities)
        except Exception as exc:
            logger.warning(
                "[tools] quality menu send failed | tool=download_media | "
                "error=%s", type(exc).__name__)
            _TOOL_DL_PENDING.pop((ctx.chat_id, ctx.user_id), None)
            return _download_status("error", "Не удалось отправить меню качества")
        if cooldown is not None and ctx.user_id is not None:
            await cooldown_touch(cooldown, ctx.chat_id, ctx.user_id)
        return _download_status(
            "needs_quality",
            "Пользователю предложен выбор качества — меню с кнопками "
            "отправлено в чат")

    async def _download_native(self, ctx: ToolContext, native) -> str:
        """Нативная пересылка TG-файла (F14, ADR-1024-15 §2.1/§2.3):
        `fetch_media_to_tmp` → `send_media`; меню качества НЕ предлагается,
        download-кулдаун НЕ жжётся; лимит 2 ГБ (лимит Telegram). tmp чистится в
        finally. R17: без file_id/URL/локальных путей в логах."""
        path = None
        try:
            path = await asyncio.wait_for(
                native_media.download_to_tmp(
                    ctx.bot, native, timeout=_DOWNLOAD_TOOL_TIMEOUT),
                timeout=_DOWNLOAD_TOOL_TIMEOUT)
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            if size > _DOWNLOAD_NATIVE_MAX_BYTES:
                logger.warning(
                    "[tools] native download too big | tool=download_media | "
                    "bytes=%d", size)
                return _download_status("error",
                                        "Файл больше лимита Telegram")
            await send_media(ctx.bot, ctx.chat_id, path,
                             reply_to=ctx.reply_to_message_id)
        except asyncio.TimeoutError:
            logger.warning(
                "[tools] native download timeout | tool=download_media")
            return _download_status("error", "Таймаут нативного скачивания")
        except Exception as exc:
            logger.warning(
                "[tools] native download failed | tool=download_media | "
                "error=%s", type(exc).__name__)
            return _download_status("error", "Не удалось переслать видео")
        finally:
            if path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
        return _download_status("success", "Файл успешно загружен в чат")

    async def _download_now(self, ctx: ToolContext, url: str, quality,
                            cooldown) -> str:
        """Скачать и отправить без меню (direct / явное качество / fallback).

        Успех — только после реальной отправки файла; провал download или
        send → честный `status:"error"` (без URL в логах, R17)."""
        path = None
        try:
            path = await asyncio.wait_for(
                self.deps.downloader.download(url, quality),
                timeout=_DOWNLOAD_TOOL_TIMEOUT)
        except DownloadError as exc:
            logger.warning(
                "[tools] download failed | tool=download_media | "
                "error=%s reason=%s", type(exc).__name__, exc.reason)
            return _download_status("error", "Не удалось скачать видео")
        except Exception as exc:
            logger.warning(
                "[tools] download failed | tool=download_media | error=%s",
                type(exc).__name__)
            return _download_status("error", "Не удалось скачать видео")
        try:
            from services import media_artifacts as _store
            try:
                _store.validate_media_file(
                    path, filename=getattr(path, "name", "") or "",
                    require_known_media=True)
            except _store.MediaContentError as exc:
                logger.warning(
                    "[tools] downloaded media rejected | tool=download_media "
                    "| reason=%s", exc.reason)
                return _download_status(
                    "error",
                    exc.message or "Скачанный файл не является медиа")
            if cooldown is not None and ctx.user_id is not None:
                # D279: успешный download жжёт кулдаун (провал — нет).
                await cooldown_touch(cooldown, ctx.chat_id, ctx.user_id)
            try:
                await send_media(ctx.bot, ctx.chat_id, path,
                                 reply_to=ctx.reply_to_message_id)
            except Exception as exc:
                logger.warning(
                    "[tools] media send failed | tool=download_media | "
                    "error=%s", type(exc).__name__)
                return _download_status("error", "Не удалось отправить файл")
        finally:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        return _download_status("success", "Файл успешно загружен в чат")

    def _quality_arg(self, raw):
        """enum-значение `quality` из аргументов → нормализованный `"max"`/`"1080"`.

        Мусор/пусто → None (не роняем: тогда работает меню). Нормализация —
        тот же `_normalize_quality` downloader'а, что и Fast-Track (T-1679)."""
        if raw is None or str(raw).strip() == "":
            return None
        try:
            return self.deps.downloader._normalize_quality(raw)
        except DownloadError:
            return None
        except Exception:
            logger.warning("[tools] invalid quality arg | tool=download_media")
            return None

    async def _send_quality_menu(self, ctx: ToolContext, title,
                                 qualities) -> None:
        """Инлайн-меню качества tool-пути `tdq:<height>` — единый хелпер
        `services.media_send.send_quality_menu` (T-1679; без дублирования меню
        с Fast-Track). R17: в лог — только chat_id и число качеств."""
        await send_quality_menu(
            ctx.bot, ctx.chat_id, reply_to=ctx.reply_to_message_id, title=title,
            qualities=qualities, callback_prefix=_TOOL_QUALITY_PREFIX)
        logger.info("[tools] download quality menu sent | chat=%s | qualities=%d",
                    ctx.chat_id, len(qualities))

    async def _inspect_runtime(self, arguments: dict,
                               ctx: ToolContext) -> str:
        """SELF-DIAG-01 D3: единый read-only диагностический вход.

        Один инструмент на все области; конкретная операция — зарегистрированный
        typed probe. Без LLM, без shell/SQL и без чтения чужого chat scope:
        ``chat_id`` берётся только из ``ctx``, аргументы модели проходят
        валидацию схемы probe. Никогда не бросает (контракт ToolRouter).
        """
        from services import diagnostic_collector as dc
        from services import runtime_probes as probes

        args = arguments if isinstance(arguments, dict) else {}
        # SELF-DIAG-SOURCE-READER-INCIDENT-01: контракт аргументов должен
        # совпадать с тем, как инструмент реально вызывается. L1/adaptive
        # orchestrator видит только имя+описание (без JSON-схемы) и кладёт
        # аргументы конкретного probe НА ВЕРХНИЙ уровень; прежняя проверка
        # `key not in allowed` отвергала такой валидный по смыслу вызов как
        # `unknown_tool_argument` (production: 13 отказов / 0 успехов).
        # Здесь верхнеуровневые ключи, кроме управляющих, передаются тому же
        # типизированному валидатору probe: неизвестные/запрещённые имена
        # по-прежнему отвергаются (`unknown_argument`, `argument_not_allowed`),
        # path/unit/sql/chat_id не получают доступа.
        control = {"area", "probe", "scope", "time_window", "cursor",
                   "arguments"}
        flattened = {key: value for key, value in args.items()
                     if key not in control}
        area = str(args.get("area") or "").strip()
        if area and area not in probes.AREAS:
            return self._inspect_error("unknown_area", ctx)
        probe = str(args.get("probe") or "").strip()
        if flattened and not probe:
            # Без probe нечего валидировать: прежний честный отказ (этот же
            # код покрывает catalog-вызов с мусорными ключами).
            return self._inspect_error("unknown_tool_argument", ctx)
        scope = str(args.get("scope") or "current_chat").strip()
        if scope not in probes.REQUEST_SCOPES:
            return self._inspect_error("invalid_scope", ctx)
        cursor = str(args.get("cursor") or "").strip()
        op_args = args.get("arguments")
        if op_args is None:
            op_args = {}
        if not isinstance(op_args, dict):
            return self._inspect_error("arguments_must_be_object", ctx)
        # Верхнеуровневые аргументы probe: явно вложенные (`arguments`)
        # имеют приоритет; остальные валидирует коллектор.
        if flattened:
            merged = dict(flattened)
            merged.update(op_args)
            op_args = merged
        # Окно наблюдения: модель часто передаёт since/until/last_seconds
        # напрямую, а не объектом `time_window`. Схема допускает оба
        # представления по смыслу — нормализуем в той же точке.
        time_window = args.get("time_window")
        if time_window is None:
            window_fields = {key: op_args.pop(key)
                             for key in ("since", "until", "last_seconds")
                             if key in op_args}
            if window_fields:
                time_window = window_fields
        try:
            collector = self._diagnostics()
        except Exception as exc:
            logger.warning("[tools] diagnostics init failed | error=%s",
                           type(exc).__name__)
            return "ОШИБКА inspect_runtime: коллектор недоступен"
        if not probe:
            catalog = probes.probe_catalog(deps=collector.deps, area=area)
            catalog["scope_values"] = list(probes.REQUEST_SCOPES)
            catalog["hint"] = (
                "call inspect_runtime again with area+probe; "
                "probe='investigate_incident' is the incident scenario")
            offset = 0
            if cursor:
                payload, cursor_error = dc.decode_cursor(cursor)
                if cursor_error:
                    return self._inspect_cursor_error(cursor_error, ctx, probes)
                if (str(payload.get("p") or "") != "catalog"
                        or str(payload.get("k") or "") != "page"
                        or (area and str(payload.get("a") or "") != area)):
                    return self._inspect_cursor_error(
                        "unknown_cursor", ctx, probes)
                try:
                    offset = max(0, int(payload.get("o") or 0))
                except (TypeError, ValueError):
                    offset = 0
            limit = int(collector.limits.max_output_chars or 0)
            page = self._inspect_catalog_page(
                catalog, offset=offset, area=area,
                chat_id=getattr(ctx, "chat_id", None),
                probes=probes, dc=dc, limit=limit)
            page = self._fit_catalog_page(page, limit)
            partial = bool(page.get("next_cursor") or page.get("truncated"))
            ctx.tool_result_signal = {"partial": partial}
            if page.get("next_cursor"):
                ctx.tool_result_signal["reason"] = "output_budget"
            return json.dumps(page, ensure_ascii=False)
        request = dc.CollectionRequest(
            probe=probe, area=area, scope=scope,
            time_window=time_window, cursor=cursor,
            arguments=op_args, chat_id=getattr(ctx, "chat_id", None),
            permission=getattr(ctx, "diagnostic_decision", None),
            request_id=secrets.token_hex(16))
        try:
            _, page = await collector.collect(request)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("[tools] inspect_runtime failed | probe=%s | "
                           "error=%s", probe, type(exc).__name__)
            return f"ОШИБКА inspect_runtime: {type(exc).__name__}"
        limit = int(collector.limits.max_output_chars or 0)
        text = json.dumps(page, ensure_ascii=False)
        if limit and len(text) > limit:
            # Collector already pages by an explicit budget; this is a final
            # safety net for a custom/stub collector returning an oversized
            # page. Never replace a usable partial page + continuation with an
            # empty skeleton: keep sources/next_cursor/page metadata and only
            # shed optional bulk in a bounded way.
            page = self._fit_inspect_page(page, limit)
            text = json.dumps(page, ensure_ascii=False)
        status = str(page.get("status") or "")
        reason = str(page.get("reason_code") or "")[:120]
        truncated = bool(page.get("truncated")
                         or page.get("next_cursor")
                         or page.get("probe_next_cursor"))
        partial = status not in ("", "ok") or truncated
        signal: dict = {"partial": partial}
        if status == "unavailable":
            signal["status"] = "error"
            signal["error_code"] = reason or "runtime_unavailable"
        elif status == "permission_denied":
            signal["status"] = "denied"
            signal["error_code"] = reason or "permission_denied"
        if reason:
            signal["reason"] = reason
        refs = [str(src.get("source_id")) for src in page.get("sources") or ()
                if isinstance(src, dict) and src.get("source_id")]
        if refs:
            signal["evidence_refs"] = refs
        ctx.tool_result_signal = signal
        self._emit_inspect_event(ctx, page)
        return text

    @staticmethod
    def _inspect_cursor_error(reason: str, ctx: ToolContext,
                              probes) -> str:
        """Структурный отказ продолжения каталога (без выполнения probes)."""
        status = "stale" if reason == "stale_cursor" else "unsupported"
        ctx.tool_result_signal = {
            "status": "error",
            "error_code": str(reason or "unknown_cursor")[:64],
            "reason": str(reason or "unknown_cursor")[:120],
            "partial": True,
        }
        payload = {
            "schema": "self-diag-01/d3-catalog-v1",
            "areas": list(probes.AREAS),
            "scope_values": list(probes.REQUEST_SCOPES),
            "status": status,
            "reason_code": str(reason or "unknown_cursor"),
            "probes": [],
            "truncated": True,
            "not_checked": [str(reason or "unknown_cursor")],
        }
        return json.dumps(payload, ensure_ascii=False)

    @staticmethod
    def _inspect_catalog_page(catalog: dict, *, offset: int, area: str,
                              chat_id, probes, dc, limit: int) -> dict:
        """Страница каталога с continuation cursor (существующий механизм
        подписанных cursor'ов collector'а). Ни один probe не теряется: при
        переполнении бюджета возвращается часть каталога + next_cursor."""
        all_probes = list(catalog.get("probes") or ())
        total = len(all_probes)
        offset = max(0, min(int(offset or 0), total))
        base = {key: value for key, value in catalog.items()
                if key != "probes"}
        base["scope_values"] = list(probes.REQUEST_SCOPES)
        ttl = 360.0
        try:
            ttl = float(dc._cursor_ttl())
        except Exception:      # pragma: no cover - defensive
            ttl = 360.0

        def _build(selected: list, next_offset: int) -> dict:
            page = dict(base)
            page["probes"] = list(selected)
            page["page"] = {"offset": offset, "next_offset": int(next_offset),
                            "total_probes": total}
            if next_offset < total:
                page["truncated"] = True
                page["next_cursor"] = dc.encode_cursor({
                    "v": 1, "p": "catalog", "k": "page",
                    "o": int(next_offset), "a": str(area or ""),
                    "c": chat_id,
                    "exp": int(time.time() + ttl),
                })
            else:
                # Complete final page (all probes up to total_probes shown):
                # never mark it truncated/partial merely because offset > 0.
                page["truncated"] = False
            return page

        def _size(obj: dict) -> int:
            return len(json.dumps(obj, ensure_ascii=False))

        remaining = all_probes[offset:]
        if not remaining:
            return _build([], total)
        chosen: list = []
        for entry in remaining:
            candidate = chosen + [entry]
            page = _build(candidate, offset + len(candidate))
            if not limit or _size(page) <= limit:
                chosen = candidate
                continue
            if chosen:
                break
            # Even one full catalog entry exceeds a tight budget: keep its
            # actionable metadata and advance the continuation cursor by one.
            variants = [
                {k: entry.get(k) for k in (
                    "probe", "area", "title", "read_scope",
                    "request_scopes", "declared", "configured",
                    "reason_code", "arguments", "expensive", "scenario",
                    "requires", "health_criterion", "children") if k in entry},
                {k: entry.get(k) for k in (
                    "probe", "area", "title", "read_scope",
                    "request_scopes", "declared", "configured",
                    "arguments") if k in entry},
                {k: entry.get(k) for k in (
                    "probe", "area", "read_scope", "request_scopes",
                    "declared", "configured") if k in entry},
                {"probe": entry.get("probe"), "area": entry.get("area")},
            ]
            picked = None
            for variant in variants:
                page = _build([variant], offset + 1)
                if not limit or _size(page) <= limit:
                    picked = variant
                    break
            if picked is None:
                picked = variants[-1]
            chosen = [picked]
            break
        next_offset = offset + len(chosen)
        page = _build(chosen, next_offset)
        return ToolRouter._fit_catalog_page(page, limit)

    @staticmethod
    def _fit_catalog_page(page: dict, limit: int) -> dict:
        """Bounded catalog page keeping probes/page/continuation under the
        output budget; compacts metadata instead of returning an empty or
        oversized skeleton."""
        def _size(obj: dict) -> int:
            return len(json.dumps(obj, ensure_ascii=False))

        if not limit or _size(page) <= limit:
            return page
        out = dict(page)
        for key in ("hint", "areas"):
            if _size(out) <= limit:
                break
            out.pop(key, None)
        probes = out.get("probes")
        if _size(out) > limit and isinstance(probes, list):
            keep_fields = ("probe", "area", "title", "read_scope",
                           "request_scopes", "declared", "configured",
                           "reason_code", "arguments")
            out["probes"] = [
                {key: item.get(key) for key in keep_fields if key in item}
                if isinstance(item, dict) else item for item in probes]
        if _size(out) > limit and isinstance(out.get("probes"), list):
            keep_fields = ("probe", "area", "read_scope", "request_scopes")
            out["probes"] = [
                {key: item.get(key) for key in keep_fields if key in item}
                if isinstance(item, dict) else item
                for item in out["probes"]]
        if _size(out) > limit and isinstance(out.get("probes"), list):
            keep_fields = ("probe", "area")
            out["probes"] = [
                {key: item.get(key) for key in keep_fields if key in item}
                if isinstance(item, dict) else item
                for item in out["probes"]]
        if _size(out) > limit:
            keep = ("schema", "status", "scope_values", "probes", "page",
                    "truncated", "next_cursor", "reason_code", "not_checked")
            out = {key: out.get(key) for key in keep if key in out}
        if _size(out) > limit:
            keep = ("schema", "status", "probes", "page", "truncated",
                    "next_cursor")
            out = {key: out.get(key) for key in keep if key in out}
        return out

    @staticmethod
    def _fit_inspect_page(page: dict, limit: int) -> dict:
        """Bounded fit of an already-paged diagnostic envelope.

        Preserves status/probe/page/next_cursor/probe_next_cursor and at least
        one compact source whenever it fits; never returns an empty envelope
        when continuation or source data exists."""
        def _size(obj: dict) -> int:
            return len(json.dumps(obj, ensure_ascii=False))

        if not limit or _size(page) <= limit:
            return page
        out = dict(page)
        sources = []
        for src in out.get("sources") or ():
            if isinstance(src, dict):
                compact = dict(src)
                compact.pop("facts", None)
                compact["facts_omitted"] = True
                sources.append(compact)
            else:
                sources.append(src)
        out["sources"] = sources
        out["claims"] = []
        out["claims_truncated"] = True
        if _size(out) > limit:
            keep = ("schema", "status", "reason_code", "observed_at",
                    "probe", "scope", "chat_scope", "page", "next_cursor",
                    "probe_next_cursor", "truncated", "coverage",
                    "not_checked", "request_id")
            reduced = {key: out.get(key) for key in keep if key in out}
            reduced["sources"] = sources[:1]
            reduced["claims"] = []
            reduced["truncated"] = True
            reduced.setdefault("reason_code", "output_budget_exceeded")
            reduced.setdefault("not_checked", ["output_budget_exceeded"])
            out = reduced
        if _size(out) > limit:
            out["sources"] = []
        if _size(out) > limit:
            keep = ("schema", "status", "reason_code", "probe", "page",
                    "next_cursor", "probe_next_cursor", "truncated",
                    "scope", "chat_scope")
            out = {key: out.get(key) for key in keep if key in out}
        return out

    @staticmethod
    def _inspect_error(reason: str, ctx: ToolContext) -> str:
        """Структурный отказ валидатора без исполнения probes."""
        status = ("permission_denied"
                  if reason in ("invalid_scope", "argument_not_allowed")
                  else "unsupported")
        ctx.tool_result_signal = {
            "status": ("denied" if status == "permission_denied" else "error"),
            "error_code": reason[:64],
            "reason": reason[:120],
            "partial": True,
        }
        payload = {
            "schema": "self-diag-01/d3-bundle-v1",
            "status": status,
            "reason_code": reason,
            "sources": [],
            "not_checked": [reason],
            "access": {"chat_id": getattr(ctx, "chat_id", None)},
        }
        return json.dumps(payload, ensure_ascii=False)

    @staticmethod
    def _emit_inspect_event(ctx: ToolContext, page: dict) -> None:
        """Существующая телеметрия §13.3: код/числа, без payloads.

        SELF-DIAG-01 D6 (`SD1-D6-19`): счётчики claim-kind из уже
        существующего `page["claims"]` — без statements и текста вывода.
        """
        try:
            status = str(page.get("status") or "")
            outcome = ("success" if status in ("ok", "degraded")
                       else "failed" if status == "unavailable" else "skipped")
            level = ("INFO" if status == "ok" else "WARN")
            counts = ToolRouter._claim_kind_counts(page.get("claims"))
            _mca_events.emit_mca_event(
                "inspect_runtime_called", outcome=outcome, level=level,
                component="self_diag",
                stage=str(page.get("probe") or "inspect_runtime")[:120],
                status=status[:40],
                duration_ms=int(page.get("latency_ms") or 0),
                chat_id=getattr(ctx, "chat_id", None),
                source_ref_json=({"claims": counts} if counts else None))
        except Exception:      # pragma: no cover - телеметрия fail-open
            return

    def _status_service(self):
        try:
            from services.status_service import status as _status
            return _status
        except Exception:
            return None

    def _diagnostics(self):
        """Один collector на роутер (общий для inspect_runtime/get_bot_health)."""
        existing = getattr(self.deps, "diagnostics", None)
        if existing is not None:
            return existing
        from services.diagnostic_collector import DiagnosticCollector
        from services.runtime_probes import ProbeDeps, ProbeLimits

        health = self.deps.health
        db = self.deps.db or getattr(self.deps.memory, "db", None)
        collector = DiagnosticCollector(
            deps=ProbeDeps(
                db=db, memory=self.deps.memory,
                logs_fetcher=getattr(health, "fetcher", None),
                status=self._status_service()),
            limits=ProbeLimits.from_env())
        self.deps.diagnostics = collector
        return collector

    async def _get_bot_health(self, arguments: dict, ctx: ToolContext) -> str:
        """Здоровье бота: тот же путь, что роутер 0g — CheckupLogsFetcher.fetch
        → CheckupService.checkup. Кулдаун не применяем (вызов по интенту LLM;
        ограничение — лимиты tool-loop). R17: без текстов логов.

        Follow-up R10.15-2: уважаем master-флаг модуля (`flags.checkup_enabled`,
        тот же гейт, что `handlers/checkup.py`) — при выключенном модуле
        инструмент не делает сетевой/LLM-вызов, а возвращает честную ошибку.
        MOD-ACL-UX-01 M2.1: флаг решается per chat (GLOBAL-дефолт → явный
        CHAT-override) через канонический резолвер."""
        from services import feature_gates as _fg
        if not await _fg.module_enabled(
                ctx.chat_id, key="flags.checkup_enabled",
                default=settings.CHECKUP_ENABLED):
            return "ОШИБКА get_bot_health: модуль выключен"
        # SELF-DIAG-01 D6 (`SD1-D6-17`): счётчик реальных вызовов входа.
        self._emit_diag_tool_event("get_bot_health_called", ctx,
                                   status="called")
        health = self.deps.health
        if health is None or getattr(health, "service", None) is None \
                or getattr(health, "fetcher", None) is None:
            return "ОШИБКА get_bot_health: сервис недоступен"
        try:
            logs, used_fallback = await health.fetcher.fetch()
            # SELF-DIAG-01 D3 (§2.1 п.1, AC-04): тот же collector, что у
            # `inspect_runtime`, отдаёт структурированные факты и в этот вход.
            # Ошибка collector'а не отменяет исправный чекап (graceful
            # degradation): отчёт строится на логах, как раньше.
            facts_text = ""
            try:
                collector = self._diagnostics()
                _, facts_text = await collector.collect_for_checkup(
                    logs_text=logs, used_fallback=used_fallback,
                    chat_id=getattr(ctx, "chat_id", None),
                    permission=getattr(ctx, "diagnostic_decision", None))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("[tools] get_bot_health facts failed | "
                               "error=%s", type(exc).__name__)
                facts_text = ""
            payload = (facts_text + "\n" + logs) if facts_text else logs
            report = await health.service.checkup(payload, used_fallback)
        except Exception as exc:
            logger.warning("[tools] get_bot_health failed | error=%s",
                           type(exc).__name__)
            return f"ОШИБКА get_bot_health: {type(exc).__name__}"
        text = str(report or "").strip()
        if not text:
            return "ОШИБКА get_bot_health: пустой отчёт"
        # SXR-C2-01: отчёт чекапа не режется собственным потолком 3500.
        return text

    async def _get_recent_history(self, arguments: dict,
                                  ctx: ToolContext) -> str:
        """F9 (spec §2-§5): сырая хронологическая стенограмма недавних
        сообщений чата («Имя: текст») — кратковременная память, НЕ RAG.

        P0-HA TRUNC-PAGES (§4.2 директивы + архконтракт §1): символьной
        обрезки НЕТ. Если выборка помещается в одну страницу — возвращается
        целиком; иначе — структурированная страница целых сообщений с
        машиной-читаемой головой @@HISTORY_SAMPLE (id выборки, границы,
        requested/available/processed/remaining, has_next, подписанный
        cursor). Маршрутизация (жёсткий порядок):
        1) непустой ``cursor`` → только продолжение этой выборки (путь B и
           дефолт запрещены; неверный cursor НЕ подменяется depth=50);
        2) ``ctx.history_sample`` задан → страница этой выборки;
        3) явный ``depth`` → путь A (якорь фиксируется этим вызовом);
        4) ``extract_history_depth`` нашёл N в тексте → путь A с этим N
           (защита simple-пути, который шлёт только query);
        5) иначе ``query`` → путь B (FTS) без изменений;
        6) иначе depth = 50 (дефолт не максимум).

        НЕ бросает: ошибка/пусто/сбой → структурная строка (R17: в логах
        только chat_id/sample_id/счётчики/has_next/reason, без текстов/URL/
        имён)."""
        args = arguments if isinstance(arguments, dict) else {}
        db = self.deps.db if self.deps.db is not None \
            else getattr(self.deps.memory, "db", None)
        # 1. Cursor → продолжение выборки, только он (fail closed).
        cursor_raw = str(args.get("cursor") or "").strip()
        if cursor_raw:
            try:
                return await asyncio.wait_for(
                    self._history_continue(ctx, db, cursor_raw),
                    timeout=_HISTORY_TOOL_TIMEOUT)
            except asyncio.TimeoutError:
                logger.warning("[tools] get_recent_history timeout | chat=%s",
                               ctx.chat_id)
                return "ОШИБКА get_recent_history: timeout"
            except asyncio.CancelledError:
                raise
            except _HistoryCursorError as exc:
                logger.warning(
                    "[tools] get_recent_history cursor rejected | chat=%s | "
                    "reason=%s", ctx.chat_id, exc.reason)
                return f"ОШИБКА get_recent_history: {exc.reason}"
            except Exception as exc:
                logger.warning(
                    "[tools] get_recent_history failed | chat=%s | error=%s",
                    ctx.chat_id, type(exc).__name__)
                return f"ОШИБКА get_recent_history: {type(exc).__name__}"

        # 2-7. Маршрутизация без cursor.
        # P0-CORRECTIVE HC-COV: один as_of хода для last_*/extract/resolve.
        as_of = int(getattr(ctx, "turn_as_of", 0) or 0) or int(time.time())
        # VMQ/MEM-TIME (16.11.2026): time_window валидируется общим
        # parse_time_window; кривое окно — структурный unsupported-отказ,
        # НЕ «пусто» и не тихая замена на дефолт. Relative last_* считается
        # от as_of ХОДА, не от повторного time.time().
        window = None
        if "time_window" in args:
            window, window_error = _history_parse_time_window(
                args.get("time_window"), now=as_of)
            if window is None:
                logger.info(
                    "[tools] get_recent_history window rejected | chat=%s | "
                    "reason=%s", ctx.chat_id, window_error)
                return _history_window_unsupported(window_error)
        depth_raw = args.get("depth")
        explicit_depth = (None if depth_raw in (None, "")
                          else _history_depth(depth_raw))
        query_arg = str(args.get("query") or "").strip()
        query_text = query_arg or str(getattr(ctx, "query", "") or "").strip()
        extracted_depth = extract_history_depth(query_text)
        bound = self._history_bound_from_ctx(ctx)
        if bound is not None and window is not None:
            # DCS-F2: явный time_window модели авторитетен для этого вызова.
            # Широкая пред-выборка хода («сегодня»/счётчик) не имеет права
            # молча подменить запрошенный период. Пред-выборку переиспользуем
            # ТОЛЬКО если она уже точно равна этому диапазону (пагинация) и не
            # является error-bound; иначе сбрасываем и захватываем заново.
            is_range = str(bound.get("window_kind") or "") == "time_range"
            same_range = (
                is_range
                and _bound_int(bound.get("window_from"), -1) == int(window[0])
                and _bound_int(bound.get("window_to"), -1) == int(window[1]))
            range_error = (
                is_range and str(bound.get("range_status") or "")
                in _HISTORY_RANGE_ERROR_STATUSES)
            if range_error or not same_range:
                # F1: новый валидный explicit window — это retry; старый
                # error-bound/широкий bound не маскирует новую попытку.
                ctx.history_sample = None
                bound = None
            elif query_arg:
                # DCS-F2: time_window WITH query обязан применить фильтр
                # внутри периода. Ранее захваченная хронология того же окна
                # не должна молча вернуть всю стенограмму вместо совпадений.
                ctx.history_sample = None
                bound = None
        if bound is not None \
                and str(bound.get("window_kind") or "") == "time_range":
            # 2a. Диапазон хода — всегда хронология; query/FTS не подменяют
            # период (в т.ч. пустой/непрочитанный диапазон: fail closed).
            return await self._history_range_bound_page(ctx, db, bound)
        if bound is not None:                       # 2b. N-выборка хода
            requested = _bound_int(bound.get("requested"), 0)
            if requested < 1:
                bound, requested = None, 0
        elif window is not None:                    # 3. окно (+depth)
            # ctx.query при явном окне НЕ становится FTS-фильтром: без
            # аргумента query возвращается полная хронология периода.
            if query_arg:
                return await self._history_query_in_window(
                    ctx, db, query_arg, window)
            return await self._history_chronology_in_window(
                ctx, db, window, explicit_depth)
        elif explicit_depth is not None:            # 4. явный depth
            requested = explicit_depth
        elif extracted_depth is not None:           # 5. N в тексте хода
            requested = extracted_depth
        else:
            requested = 0
        if requested < 1 and query_text:
            # 5a. P0-CORRECTIVE HC-COV: граница периода в самом тексте (L1
            # simple-путь часто шлёт только query). Диапазон фиксируется и
            # читается хронологией; FTS при активном диапазоне запрещён.
            spec = extract_history_window(query_text)
            if spec is not None:
                try:
                    resolved = await self.resolve_history_window(
                        spec, as_of=as_of, chat_id=ctx.chat_id)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning(
                        "[tools] get_recent_history window resolve failed | "
                        "chat=%s | error=%s", ctx.chat_id,
                        type(exc).__name__)
                    return "ОШИБКА get_recent_history: window_invalid"
                reason = str((resolved or {}).get("reason") or "")
                if resolved is None or reason == "window_unresolved":
                    logger.info(
                        "[tools] get_recent_history window unresolved | "
                        "chat=%s", ctx.chat_id)
                    return "ОШИБКА get_recent_history: window_unresolved"
                if reason:
                    return f"ОШИБКА get_recent_history: {reason}"
                try:
                    bound = await asyncio.wait_for(
                        capture_history_range(
                            db, ctx.chat_id, resolved["from"],
                            resolved["to"], as_of=as_of,
                            clamped=resolved.get("clamped", 0)),
                        timeout=_HISTORY_TOOL_TIMEOUT)
                except asyncio.TimeoutError:
                    logger.warning(
                        "[tools] get_recent_history timeout | chat=%s",
                        ctx.chat_id)
                    return "ОШИБКА get_recent_history: timeout"
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning(
                        "[tools] get_recent_history range capture failed | "
                        "chat=%s | error=%s", ctx.chat_id,
                        type(exc).__name__)
                    return "ОШИБКА get_recent_history: db_error"
                # Диапазон фиксируется на ход: следующие вызовы без cursor
                # читают ту же выборку (H8), а не новую.
                ctx.history_sample = bound
                return await self._history_range_bound_page(ctx, db, bound)
        if requested < 1 and query_text:            # 6. путь B (FTS)
            try:
                result = await asyncio.wait_for(
                    self._recent_history_by_query(ctx, query_text, db=db),
                    timeout=_HISTORY_TOOL_TIMEOUT)
            except asyncio.TimeoutError:
                logger.warning("[tools] get_recent_history timeout | chat=%s",
                               ctx.chat_id)
                return "ОШИБКА get_recent_history: timeout"
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "[tools] get_recent_history failed | chat=%s | error=%s",
                    ctx.chat_id, type(exc).__name__)
                return f"ОШИБКА get_recent_history: {type(exc).__name__}"
            # P0-HA §4.1: путь B больше НЕ проходит через символьную обрезку —
            # выборка ограничена собственным FTS-лимитом (_HISTORY_SEARCH_LIMIT).
            lines = result["lines"]
            fetched = result["fetched"]
            text = "\n".join(lines)
            if not lines:
                logger.info("[tools] get_recent_history | chat=%s | mode=query "
                            "| fetched=%d | count=0 | out_chars=0",
                            ctx.chat_id, fetched)
                return _HISTORY_EMPTY
            logger.info("[tools] get_recent_history | chat=%s | mode=query | "
                        "fetched=%d | count=%d | out_chars=%d",
                        ctx.chat_id, fetched, len(lines), len(text))
            return text
        if requested < 1:                           # 7. дефолт (не максимум)
            requested = _HISTORY_DEFAULT_DEPTH
        # Путь A: страница выборки (якорь фиксируется при необходимости).
        try:
            if bound is None:
                bound = await asyncio.wait_for(
                    capture_history_sample(db, ctx.chat_id, requested),
                    timeout=_HISTORY_TOOL_TIMEOUT)
                if bound is None:
                    logger.info("[tools] get_recent_history | chat=%s | "
                                "fetched=0 | count=0 | out_chars=0",
                                ctx.chat_id)
                    return _HISTORY_EMPTY
            page = await asyncio.wait_for(
                self._history_read_page(db, bound, after=None,
                                        projection=getattr(ctx, "speech", None)),
                timeout=_HISTORY_TOOL_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning("[tools] get_recent_history timeout | chat=%s",
                           ctx.chat_id)
            return "ОШИБКА get_recent_history: timeout"
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "[tools] get_recent_history failed | chat=%s | error=%s",
                ctx.chat_id, type(exc).__name__)
            return f"ОШИБКА get_recent_history: {type(exc).__name__}"
        return self._format_history_page(bound, page, processed_before=0)

    async def _history_chronology_in_window(self, ctx: ToolContext, db,
                                            window: tuple[int, int],
                                            depth: int | None) -> str:
        """Хронология ОКНА (без query): существующая страница истории с
        нижним краем time_from и верхним ≤ time_to. ``depth`` ограничивает
        выборку последними N строками окна; без depth — всё окно (каждая
        страница несёт честные счётчики и подписанный cursor)."""
        requested = depth if depth is not None else None
        as_of = int(getattr(ctx, "turn_as_of", 0) or 0) or int(time.time())
        try:
            bound = await asyncio.wait_for(
                capture_history_sample(db, ctx.chat_id, requested,
                                       time_from=window[0],
                                       time_to=window[1]),
                timeout=_HISTORY_TOOL_TIMEOUT)
            if bound is not None:
                # Явный time_window — тоже диапазон: голова/coverage называют
                # окно и as_of хода (count-захват сюда не попадает). Для
                # range requested = available (не пользовательское N).
                bound.update({
                    "window_kind": "time_range", "as_of": as_of,
                    "clamped": 0, "range_status": "ok", "reason": "",
                })
                if _bound_int(getattr(ctx, "turn_as_of", 0), 0) > 0:
                    # Live turn: range requested = available (HC-COV §2.3).
                    # Legacy tool-only calls without turn_as_of keep the
                    # accepted TIME-03 requested=0/depth unit contract.
                    bound["requested"] = int(bound.get("available") or 0)
                # F4: chronology явного окна — такая же выборка хода, как
                # текстовый range: coverage/продолжение видят тот же bound.
                ctx.history_sample = bound
            if bound is None:
                empty = _history_window_bound(
                    ctx.chat_id, window, requested=requested or 0,
                    available=0, window_total=0, as_of=as_of,
                    range_status="empty")
                ctx.history_sample = empty
                logger.info(
                    "[tools] get_recent_history | chat=%s | mode=window | "
                    "status=empty_window | window_from=%d | window_to=%d",
                    ctx.chat_id, window[0], window[1])
                return self._format_history_page(
                    empty, {"rows": [], "lines": [], "fetched": 0,
                            "page_from": "", "page_to": ""},
                    processed_before=0, status="empty_window",
                    reason="range_empty")
            page = await asyncio.wait_for(
                self._history_read_page(db, bound, after=None,
                                        projection=getattr(ctx, "speech", None)),
                timeout=_HISTORY_TOOL_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning("[tools] get_recent_history timeout | chat=%s",
                           ctx.chat_id)
            return self._history_window_error_page(
                ctx, window, reason="timeout", requested=requested or 0)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "[tools] get_recent_history failed | chat=%s | error=%s",
                ctx.chat_id, type(exc).__name__)
            return self._history_window_error_page(
                ctx, window, reason="db_error", requested=requested or 0)
        status = "ok" if page.get("fetched") else "empty_window"
        return self._format_history_page(
            bound, page, processed_before=0, status=status)

    async def _history_range_bound_page(self, ctx: ToolContext, db,
                                        bound: dict) -> str:
        """Страница активного диапазона (HC-COV): пустой диапазон — честный
        ``empty_window/range_empty``; непрочитанный — explicit error/reason;
        активный — существующая страница с range-головой. FTS не вызывается."""
        empty_page = {"rows": [], "lines": [], "fetched": 0,
                      "page_from": "", "page_to": ""}
        range_status = str(bound.get("range_status") or "ok")
        if range_status in _HISTORY_RANGE_ERROR_STATUSES:
            default_reason = ("capture_failed" if range_status
                              == "capture_failed" else "window_unresolved"
                              if range_status == "unresolved" else "db_error")
            reason = str(bound.get("reason") or default_reason)
            logger.info(
                "[tools] get_recent_history range unread | chat=%s | "
                "status=%s | reason=%s", ctx.chat_id, range_status, reason)
            return self._format_history_page(
                bound, empty_page, processed_before=0, status="error",
                reason=reason, next_cursor_enabled=False)
        if _bound_int(bound.get("available"), 0) < 1:
            return self._format_history_page(
                bound, empty_page, processed_before=0,
                status="empty_window",
                reason=str(bound.get("reason") or "range_empty"),
                next_cursor_enabled=False)
        try:
            page = await asyncio.wait_for(
                self._history_read_page(
                    db, bound, after=None,
                    projection=getattr(ctx, "speech", None)),
                timeout=_HISTORY_TOOL_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning("[tools] get_recent_history timeout | chat=%s",
                           ctx.chat_id)
            return self._format_history_page(
                bound, empty_page, processed_before=0, status="error",
                reason="timeout", next_cursor_enabled=False)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "[tools] get_recent_history failed | chat=%s | error=%s",
                ctx.chat_id, type(exc).__name__)
            return self._format_history_page(
                bound, empty_page, processed_before=0, status="error",
                reason="db_error", next_cursor_enabled=False)
        status = "ok" if page.get("fetched") else "empty_window"
        reason = ""
        if status == "empty_window":
            # available>0, но страница пуста: строки могли исчезнуть между
            # COUNT и чтением (retention) — не выдаём это за «период пуст».
            reason = "anchor_missing"
        return self._format_history_page(
            bound, page, processed_before=0, status=status, reason=reason)

    async def _history_query_in_window(self, ctx: ToolContext, db,
                                       query: str,
                                       window: tuple[int, int]) -> str:
        """Совпадения query ВНУТРИ окна: since/until и order=time уходят в
        SQL ДО limit (не пост-фильтр top-80 по корпусу). Заголовок честно
        различает ok|empty_window|no_match|error и называет matched/
        window_total/truncated; cursor для FTS-выдачи не выдаётся."""
        try:
            result = await asyncio.wait_for(
                self._recent_history_by_query(
                    ctx, query, time_from=window[0], time_to=window[1],
                    db=db),
                timeout=_HISTORY_TOOL_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning("[tools] get_recent_history timeout | chat=%s",
                           ctx.chat_id)
            return self._history_window_error_page(
                ctx, window, reason="timeout",
                requested=_HISTORY_SEARCH_LIMIT)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "[tools] get_recent_history failed | chat=%s | error=%s",
                ctx.chat_id, type(exc).__name__)
            return self._history_window_error_page(
                ctx, window, reason="search_failed",
                requested=_HISTORY_SEARCH_LIMIT)
        lines = list(result.get("lines") or [])
        window_total = result.get("window_total")
        matched = int(result.get("matched") or 0)
        truncated = 1 if result.get("truncated") else 0
        as_of = int(getattr(ctx, "turn_as_of", 0) or 0) or int(time.time())
        if lines:
            status = "ok"
            bound = _history_window_bound(
                ctx.chat_id, window, requested=_HISTORY_SEARCH_LIMIT,
                available=matched, window_total=window_total,
                matched=matched, anchor=result.get("last"),
                oldest=result.get("first"), query_page=True, as_of=as_of)
        else:
            status = ("empty_window" if window_total == 0 else "no_match")
            bound = _history_window_bound(
                ctx.chat_id, window, requested=_HISTORY_SEARCH_LIMIT,
                available=0, window_total=window_total, matched=matched,
                query_page=True, as_of=as_of)
        logger.info(
            "[tools] get_recent_history | chat=%s | mode=window_query | "
            "status=%s | window_total=%s | matched=%d | shown=%d | "
            "truncated=%d", ctx.chat_id, status, window_total, matched,
            len(lines), truncated)
        page = {"rows": [], "lines": lines,
                "page_from": result.get("page_from") or "",
                "page_to": result.get("page_to") or "",
                "fetched": len(lines)}
        return self._format_history_page(
            bound, page, processed_before=0, status=status,
            truncated=truncated, next_cursor_enabled=False)

    def _history_window_error_page(self, ctx: ToolContext,
                                   window: tuple[int, int], *, reason: str,
                                   requested: int) -> str:
        """Структурный error-заголовок окна: техническая ошибка названа
        (status=error/reason), а не выдаётся за пустой период."""
        bound = _history_window_bound(
            ctx.chat_id, window, requested=requested, available=0,
            window_total=None,
            as_of=int(getattr(ctx, "turn_as_of", 0) or 0),
            range_status="unread")
        # F1: причина живёт в bound, а не только в отрендеренном заголовке —
        # иначе следующий get_recent_history({}) теряет db_error.
        bound["reason"] = str(reason or "db_error")
        ctx.history_sample = bound
        return self._format_history_page(
            bound, {"rows": [], "lines": [], "fetched": 0,
                    "page_from": "", "page_to": ""},
            processed_before=0, status="error", reason=reason)

    def _history_bound_from_ctx(self, ctx: ToolContext) -> dict | None:
        """Граница выборки хода (архконтракт §0: setattr ``tool_ctx.history_
        sample``; волна SEGMENTS ставит её до сборки контекста). Кривой/чужой
        объект игнорируется → свежий захват (это новый ход, не подмена
        продолжения)."""
        bound = getattr(ctx, "history_sample", None)
        if not isinstance(bound, dict):
            return None
        # HC-COV: диапазон хода принимается и пустым/непрочитанным — его
        # нельзя подменять FTS/дефолтом. Для range обязательны границы окна.
        if str(bound.get("window_kind") or "") == "time_range":
            if "window_from" not in bound or "window_to" not in bound:
                return None
            normalized = dict(bound)
            normalized.setdefault("chat_id", int(ctx.chat_id))
            return normalized
        required = ("sample_id", "anchor_ts", "anchor_id", "oldest_ts",
                    "oldest_id", "requested", "available")
        if any(key not in bound for key in required):
            return None
        if _bound_int(bound.get("available"), 0) < 1 \
                or _bound_int(bound.get("requested"), 0) < 1:
            return None
        normalized = dict(bound)
        normalized.setdefault("chat_id", int(ctx.chat_id))
        return normalized

    async def _history_read_page(self, db, bound: dict, *,
                                 after: tuple | None,
                                 projection=None) -> dict:
        """Одна страница выборки: ASC-чтение вперёд от точки after по окну
        (keyset по timestamp+id через существующий reader wave 1), LIMIT
        _HISTORY_PAGE_ROWS целых сообщений. Тел больше страницы не читается и
        в памяти не копится."""
        if db is None or not hasattr(db, "get_recent_messages"):
            raise RuntimeError("db недоступен")
        rows = await db.get_recent_messages(
            int(bound["chat_id"]), _HISTORY_PAGE_ROWS,
            anchor=_history_window(bound), after=after)
        rows = list(rows or [])
        page_from = ""
        page_to = ""
        if rows:
            first, last = rows[0], rows[-1]
            page_from = (f"{_row_field(first, 'timestamp')}:"
                         f"{_row_field(first, 'id')}")
            page_to = (f"{_row_field(last, 'timestamp')}:"
                       f"{_row_field(last, 'id')}")
        # P0-HA волна 4 (блокер 2 review-w4): строки страницы выборки несут
        # Telegram user_id (сравнение людей по uid, не по id сообщения).
        lines = self._history_lines(rows, with_user_id=True,
                                    projection=projection)
        return {"rows": rows, "lines": lines, "page_from": page_from,
                "page_to": page_to,
                "fetched": len(rows)}

    async def _history_continue(self, ctx: ToolContext, db,
                                cursor_raw: str) -> str:
        """Продолжение по cursor: проверка подписи/чата/срока/якоря — fail
        closed (архконтракт §1). Следующая страница перечитывается из БД тем
        же предикатом; тел между вызовами не хранится. Счётчики выборки
        (available/processed) берутся из подписанного cursor, а не живым
        COUNT: иначе удалённые между страницами строки молча ужали бы
        выборку до «полной» (ревью H14). Обещанный остаток сверяется с
        живыми строками после точки курсора; выживших меньше обещанного →
        incomplete=1/reason=tail_missing, строки всё равно отдаются."""
        fields, reason = _history_cursor_decode(cursor_raw, ctx.chat_id)
        if fields is None:
            raise _HistoryCursorError(reason or "unknown_cursor")
        if not await _history_anchor_exists(db, fields):
            raise _HistoryCursorError("anchor_missing")
        after = (fields["after_ts"], fields["after_id"])
        processed_before = int(fields["processed"])
        expected_remaining = max(0, int(fields["available"]) - processed_before)
        survivors_after = await _history_count_in_window(db, fields,
                                                         up_to=None, after=after)
        if survivors_after is None:
            # Счётчики без БД не выдумываются: честный структурированный отказ.
            raise _HistoryCursorError("db_error")
        bound = {
            "sample_id": fields["sample_id"], "chat_id": fields["chat_id"],
            "anchor_ts": fields["anchor_ts"], "anchor_id": fields["anchor_id"],
            "oldest_ts": fields["oldest_ts"], "oldest_id": fields["oldest_id"],
            "requested": fields["requested"],
            "available": int(fields["available"]),  # захваченный available
            "exp": fields["exp"],
            "window_from": fields.get("window_from") or 0,
            "window_to": fields.get("window_to") or 0,
        }
        # HC-COV: cursor v3 не меняется; range-метаданные продолжения берутся
        # из ctx.history_sample по совпавшему sample_id (без v4/новых полей).
        ctx_sample = getattr(ctx, "history_sample", None)
        if isinstance(ctx_sample, dict) \
                and str(ctx_sample.get("sample_id") or "") \
                == str(fields["sample_id"]) \
                and str(ctx_sample.get("window_kind") or "") == "time_range":
            for key in ("window_kind", "as_of", "clamped", "range_status",
                        "reason"):
                if key in ctx_sample:
                    bound[key] = ctx_sample[key]
        page = await self._history_read_page(
            db, bound, after=after, projection=getattr(ctx, "speech", None))
        return self._format_history_page(bound, page,
                                         processed_before=processed_before,
                                         expected_remaining=expected_remaining,
                                         survivors_after=survivors_after)

    def _format_history_page(self, bound: dict, page: dict,
                             *, processed_before: int,
                             expected_remaining: int | None = None,
                             survivors_after: int | None = None,
                             status: str = "ok", reason: str = "",
                             truncated: int = 0,
                             next_cursor_enabled: bool = True) -> str:
        """Голова @@HISTORY_SAMPLE (компактная, стабильная, разбирается кодом,
        без текста сообщений) + канонические строки целых сообщений +
        хвостовой сентинел (не «…», чтобы tool_result не помечал truncated).
        Отдельная страница никогда не подаётся как полная выборка: при
        has_next=1 / incomplete=1 это видно в голове (REQ-HA-PAGES-NOT-FULL).

        ``expected_remaining``/``survivors_after`` — только на продолжении по
        cursor: обещанный остаток выборки (из подписанного cursor) против
        живого числа строк после точки курсора. Живых строк меньше
        обещанных → incomplete=1/reason=tail_missing; выжившие строки всё
        равно отдаются, счётчик processed не пересчитывается живым COUNT —
        потеря названа, не скрыта (ревью H14).

        VMQ/MEM-TIME (16.11.2026): голова называет ОКНО (``window_from``/
        ``window_to`` epoch + ``window_label`` UTC) и честный ``status``:
        ``ok|empty_window|no_match|error``. Исходная семантика счётчиков
        сохранена; ``truncated=1`` — хвост FTS-совпадений не показан
        (``reason=match_limit``, cursor не выдаётся: продолжение FTS-выборки
        не keyset-страница). Для ``query_page`` границы строк не печатаются:
        у запроса нет «якоря выборки»."""
        fetched = int(page.get("fetched") or 0)
        processed = processed_before + fetched
        available = _bound_int(bound.get("available"), 0)
        remaining = max(0, available - processed)
        has_next = remaining > 0 and fetched > 0 and next_cursor_enabled
        incomplete = 0
        page_status = str(status or "ok")
        if page_status not in _HISTORY_WINDOW_STATUSES:
            page_status = "ok"
        if truncated and page_status == "ok":
            # FTS-хвост сверх лимита: потеря названа; cursor не выдаётся.
            incomplete = 1
            if not reason:
                reason = "match_limit"
        if expected_remaining is not None and survivors_after is not None:
            if survivors_after < expected_remaining:
                # H14: часть недочитанного хвоста удалена из БД (retention)
                # — promised остаток выборки недостижим, неполнота объявлена
                # явно; выжившие строки ниже всё равно отдаются.
                incomplete = 1
                reason = "tail_missing"
            # has_next — по живым строкам: цепочка дочитывает выживших,
            # потеря уже названа в этой голове.
            has_next = (next_cursor_enabled and fetched > 0
                        and survivors_after > fetched)
            if fetched == 0 and remaining > 0 and incomplete == 0:
                # Гонка: окно опустело между COUNT и чтением страницы.
                has_next = False
                incomplete = 1
                reason = "anchor_missing"
        elif fetched == 0 and remaining > 0:
            # Остаток выборки исчез из БД (retention) — честная неполнота,
            # молчаливого обрыва нет (REQ-HA-INCOMPLETENESS-REPORTING).
            has_next = False
            incomplete = 1
            reason = "anchor_missing"
        if not next_cursor_enabled:
            has_next = False
        cursor_field = ""
        if has_next and page.get("page_to"):
            to_ts, _, to_id = str(page["page_to"]).partition(":")
            # Свежий захват: exp = сейчас + TOOL_CHAIN_TIMEOUT_SECONDS;
            # продолжение наследует срок исходной выборки (не новый TTL).
            cursor_field = _history_cursor_encode(bound, int(to_ts), int(to_id),
                                                  processed)
        query_page = bool(bound.get("query_page"))
        window_from = _bound_int(bound.get("window_from"), 0)
        window_to = _bound_int(bound.get("window_to"), 0)
        if window_from <= 0:
            window_from = _bound_int(bound.get("oldest_ts"), 0)
        if window_to <= 0:
            window_to = _bound_int(bound.get("anchor_ts"), 0)
        page_lines = list(page.get("lines") or [])
        range_page = str(bound.get("window_kind") or "") == "time_range"
        if range_page:
            # HC-COV: range-поля печатаются ТОЛЬКО для диапазона; count-голова
            # остаётся байт-в-байт прежней. Порядок: sample_id → range-поля →
            # существующие счётчики/статусы.
            header_lines = [
                _HISTORY_SAMPLE_HEADER,
                f"sample_id={bound.get('sample_id') or ''}",
                "window_kind=time_range",
                f"window_from={window_from}",
                f"window_to={window_to}",
                f"as_of={_bound_int(bound.get('as_of'), 0)}",
                f"clamped={1 if _bound_int(bound.get('clamped'), 0) else 0}",
                f"requested={_bound_int(bound.get('requested'), 0)}",
                f"available={available}",
                f"processed={processed}",
                f"remaining={remaining}",
                f"has_next={1 if has_next else 0}",
                f"window_label="
                f"{_history_window_label(window_from, window_to)}",
                f"status={page_status}",
                f"truncated={1 if truncated else 0}",
            ]
        else:
            header_lines = [
                _HISTORY_SAMPLE_HEADER,
                f"sample_id={bound.get('sample_id') or ''}",
                f"requested={_bound_int(bound.get('requested'), 0)}",
                f"available={available}",
                f"processed={processed}",
                f"remaining={remaining}",
                f"has_next={1 if has_next else 0}",
                f"window_from={window_from}",
                f"window_to={window_to}",
                f"window_label="
                f"{_history_window_label(window_from, window_to)}",
                f"status={page_status}",
                f"truncated={1 if truncated else 0}",
            ]
        if bound.get("window_total") is not None:
            header_lines.append(
                f"window_total={_bound_int(bound.get('window_total'), 0)}")
        if bound.get("matched") is not None:
            header_lines.append(f"matched={_bound_int(bound.get('matched'), 0)}")
        if not query_page:
            header_lines.extend((
                f"boundary_to={_bound_int(bound.get('anchor_ts'))}:"
                f"{_bound_int(bound.get('anchor_id'))}",
                f"boundary_from={_bound_int(bound.get('oldest_ts'))}:"
                f"{_bound_int(bound.get('oldest_id'))}",
            ))
        header_lines.extend((
            f"page_from={page.get('page_from') or ''}",
            f"page_to={page.get('page_to') or ''}",
        ))
        if range_page:
            # lines — реально отданные строки страницы; skipped — сохранённые
            # строки без презентабельного содержимого (fetched - lines).
            header_lines.extend((
                f"lines={len(page_lines)}",
                f"skipped={max(0, fetched - len(page_lines))}",
            ))
        header_lines.extend((
            f"incomplete={incomplete}",
            f"reason={reason}",
            f"cursor={cursor_field}",
            _HISTORY_HEADER_END,
        ))
        header = "\n".join(header_lines)
        lines = page_lines
        text = header
        if lines:
            text += "\n" + "\n".join(lines)
        text += "\n" + _HISTORY_SAMPLE_END
        # P0-HA (§3.3): честный охват в логах — fetched (страница из БД) vs
        # count (строк в стенограмме страницы); без текстов/URL/имён (R17).
        logger.info("[tools] get_recent_history | chat=%s | sample=%s | "
                    "page_from=%s | page_to=%s | fetched=%d | count=%d | "
                    "processed=%d | remaining=%d | has_next=%d | "
                    "status=%s | out_chars=%d",
                    bound.get("chat_id"), bound.get("sample_id"),
                    page.get("page_from") or "-", page.get("page_to") or "-",
                    fetched, len(lines), processed, remaining,
                    1 if has_next else 0, page_status, len(text))
        return text

    async def _recent_history_by_query(self, ctx: ToolContext, query: str, *,
                                       time_from: int | None = None,
                                       time_to: int | None = None,
                                       db=None) -> dict:
        """Путь B: FTS по L1 ВНУТРИ окна [time_from, time_to].

        VMQ/MEM-TIME (16.11.2026, ARCH_DECISION): окно уходит в SQL ДО limit
        (`since_ts`/`until_ts`/`order="time"` у `search_long_term`) — прежний
        пост-фильтр после top-80 по всему корпусу оставлял 1 строку из 80
        при живых 163 сообщениях за 2 часа. Без явного окна — прежние
        «последние часы» (`_HISTORY_QUERY_WINDOW_SECONDS`), но тоже
        filter-before-limit. Пост-фильтр в Python остаётся страховкой для
        memory-заглушек без SQL-фильтров (в проде он ничего не отбрасывает).

        Возвращает dict: ``lines`` (ASC-стенограмма матчей), ``fetched``,
        ``window_total`` (COUNT всех сообщений окна; None — неизвестно),
        ``matched`` (полный счётчик совпадений в окне; при недоступном
        счётчике — показанное), ``truncated`` (matched > показанного),
        ``first``/``last`` — границы строк (timestamp, id) и
        ``page_from``/``page_to`` для головы. Ошибки БД/поиска — наружу
        (caller решает статус error)."""
        now = int(time.time())
        to_ts = int(time_to) if time_to is not None else now
        from_ts = (int(time_from) if time_from is not None
                   else max(0, to_ts - _HISTORY_QUERY_WINDOW_SECONDS))
        search = self.deps.memory.search_long_term
        window_kwargs_supported = True
        try:
            params = inspect.signature(search).parameters
            window_kwargs_supported = (
                "since_ts" in params
                or any(item.kind is inspect.Parameter.VAR_KEYWORD
                       for item in params.values()))
        except (TypeError, ValueError):
            # Неинтроспектируемый callable — считаем, что контракт штатный.
            window_kwargs_supported = True
        if window_kwargs_supported:
            rows = await search(
                ctx.chat_id, keywords(query), limit=_HISTORY_SEARCH_LIMIT,
                since_ts=from_ts, until_ts=to_ts, order="time")
        else:
            # Duck-typed memory-заглушка без SQL-фильтров (прод-реализация
            # `summary_memory.search_long_term` kwargs принимает): прежний
            # вызов + честный пост-фильтр ниже. Внутренний TypeError
            # штатного вызова НЕ маскируется этим путём.
            logger.debug("[tools] get_recent_history: memory without SQL "
                         "window kwargs — post-filter fallback")
            rows = await search(
                ctx.chat_id, keywords(query), limit=_HISTORY_SEARCH_LIMIT)
        # T-678: aiosqlite.Row не имеет .get → нормализация в dict.
        rows = [dict(row) for row in rows]
        rows = [r for r in rows
                if from_ts <= int(r.get("timestamp") or 0) <= to_ts]
        rows.sort(key=lambda r: (int(r.get("timestamp") or 0),
                                 int(r.get("id") or 0)))
        lines = self._history_lines(
            rows, projection=getattr(ctx, "speech", None))
        window_total = await _history_count_all_in_window(
            db, ctx.chat_id, from_ts, to_ts)
        matched = len(rows)
        counter = getattr(self.deps.memory, "count_mentions", None)
        if callable(counter):
            try:
                stats = await counter(
                    ctx.chat_id, keywords(query), since_ts=from_ts,
                    until_ts=to_ts)
                if isinstance(stats, dict) and stats.get("count") is not None:
                    matched = max(int(stats.get("count") or 0), len(rows))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Счётчик — уточнение покрытия, не условие выдачи: ошибка
                # названа в логе, показанное не выдаётся за полный счёт.
                logger.warning(
                    "[tools] get_recent_history count failed | chat=%s | "
                    "error=%s", ctx.chat_id, type(exc).__name__)
        if window_total is not None and window_total < len(rows):
            # Согласованность источников: показанные строки входят в окно.
            window_total = len(rows)
        first = last = None
        page_from = page_to = ""
        if rows:
            first = (int(rows[0].get("timestamp") or 0),
                     int(rows[0].get("id") or 0))
            last = (int(rows[-1].get("timestamp") or 0),
                    int(rows[-1].get("id") or 0))
            page_from = f"{first[0]}:{first[1]}"
            page_to = f"{last[0]}:{last[1]}"
        return {
            "lines": lines,
            "fetched": len(rows),
            "window_total": window_total,
            "matched": matched,
            "truncated": matched > len(rows),
            "first": first,
            "last": last,
            "page_from": page_from,
            "page_to": page_to,
            "time_from": from_ts,
            "time_to": to_ts,
        }

    def _history_lines(self, rows, *, with_user_id: bool = False,
                       projection=None) -> list[str]:
        """Строки smart_messages → канонические строки контекста (10.20,
        БЛОК 0, ADR-1020-1 ред. 3, точка 8): «[ts | Имя | ID | Переслано]:
        текст» (R16-каскад имён; пустой текст без медиа пропускается;
        медиа-событие — маркером).

        P0-HA волна 4 (блокер 2 review-w4): ``with_user_id=True`` — только
        строки КОЛИЧЕСТВЕННОЙ ВЫБОРКИ (путь A `get_recent_history`) несут
        Telegram user_id тем же приёмом, что `_speaker_tag` («Имя [uid]»):
        анализ последних N различает одинаковые имена разных участников и
        сравнивает людей по uid, а не по id сообщения. Путь B (FTS-query) и
        прочие вызовы — прежний формат (байт-паритет).

        EVOL v5 (§4.1 P5 / §4.2 п.2): ``projection`` — общая проекция хода.
        Тогда uid различается `U`-меткой (а не числом в скобках), а id
        сообщения — меткой прогона; автор, абсолютная дата, `Переслано:` и
        медиа-тип остаются. Reply-родитель тоже адресуется меткой прогона
        (REL226-F1): raw `tg:`/uid в речь не попадают, а если метки родителя
        ещё нет (родитель вне показанных строк) — ребро не выдумывается.
        ``None``/рубильник OFF → сырой канон байт-в-байт."""
        lines: list[str] = []
        for row in rows or []:
            try:
                item = dict(row)
            except (TypeError, ValueError):
                continue
            text = str(item.get("text") or "").strip()
            media_type = ""
            if not text:
                media = str(item.get("media_type") or "").strip()
                if not media or media == "text":
                    continue
                media_type = media
                text = f"[медиа: {media}]"
            forward_source = (item.get("forward_source")
                              if item.get("is_forward") else None)
            author = self._resolve_name(item)
            if with_user_id:
                uid = item.get("user_id")
                if uid not in (None, "", 0):
                    author = f"{author} [{uid}]"
            # HC-TIME (B, arch contract §3.2): reply/edit-связи уже лежат в
            # smart_messages (`get_recent_messages`/`get_smart_window` теперь
            # их выбирают) — аддитивные сегменты канона. Нет полей → прежний
            # байт-канон; связь/редакцию не выдумываем (R16).
            reply_ref = ""
            parent_tg = item.get("reply_to_id")
            if parent_tg:
                reply_ref = resolve_item_id(tg_message_id=parent_tg)
                reply_uid = item.get("reply_to_author_id")
                if reply_ref and reply_uid not in (None, "", 0):
                    reply_ref = f"{reply_ref} (uid {reply_uid})"
            edited_at = item.get("edited_at")
            if projection is not None:
                if speech_projection_enabled():
                    item_id = resolve_item_id(
                        tg_message_id=item.get("tg_message_id"),
                        message_id=item.get("id"))
                    if media_type:
                        from services.media_marker import media_marker
                        text = media_marker(media_type, item_id,
                                            projection=projection)
                    # REL226-F1: в речи reply адресуется меткой прогона, а не
                    # сырым `tg:`/uid (как в `_context_row_line`). Метки нет
                    # (родитель вне показанных строк) → ребра не выдумываем.
                    reply_label = None
                    if reply_ref:
                        try:
                            reply_label = projection.label_of_item(
                                resolve_item_id(
                                    tg_message_id=parent_tg)) or None
                        except Exception:
                            reply_label = None
                    lines.append(format_speech_item(
                        ts=item.get("timestamp"),
                        author=self._resolve_name(item),
                        author_uid=item.get("user_id"),
                        item_id=item_id, forward_source=forward_source,
                        text=text, kind="msg", projection=projection,
                        reply_to=reply_label, edited_at=edited_at))
                    continue
            lines.append(format_context_item(
                ts=item.get("timestamp"), author=author,
                item_id=resolve_item_id(
                    tg_message_id=item.get("tg_message_id"),
                    message_id=item.get("id")),
                forward_source=forward_source, text=text, kind="msg",
                reply_to=reply_ref or None, edited_at=edited_at))
        return lines

    # ── compile_lore_story (раунд 10.20, БЛОК 1, ADR-1020-4 п.1-4, T-1887) ──

    async def resolve_history_window(self, spec, *, as_of: int,
                                     chat_id: int | None) -> dict | None:
        """P0-CORRECTIVE HC-COV: spec периода → epoch-границы в IANA-зоне
        ЧАТА (ChatClock — единственный резолвер зоны; серверная локальная
        зона запрещена). Локальный календарь нужен только local_day/
        local_day_range; duration — абсолютные секунды. Unresolved/None →
        структурный reason, без FTS и без дефолта."""
        if not isinstance(spec, HistoryWindowSpec):
            return None
        if spec.kind == "unresolved":
            return {"from": 0, "to": 0, "as_of": int(as_of), "clamped": 0,
                    "reason": "window_unresolved"}
        tz_name = "UTC"
        if spec.kind in ("local_day", "local_day_range"):
            tz_name = await self._chat_timezone(chat_id)
        return resolve_history_window_at(
            spec, as_of=int(as_of), timezone=tz_name)

    async def _chat_timezone(self, chat_id: int | None) -> str:
        """S10.20-14 → UR-C-CLOCK: tz чата через ЕДИНСТВЕННЫЙ резолвер
        ChatClock (каноническая цепочка UR-24.3: per-chat canonical →
        legacy summary → global → GOODMORNING_TZ(env) → factory). Второй
        копии цепочки нет (UR-25: без независимых резолверов). Возвращает
        ВАЛИДНОЕ имя tz (неизвестное → явный UTC-fallback)."""
        from services.canonical_context import resolve_timezone
        try:
            from services import chat_clock as _cclock
            tz, _source, _cv = await _cclock.resolve_chat_timezone(chat_id)
            return resolve_timezone(tz, fallback="UTC")
        except Exception:
            logger.warning("[tools] chat tz resolve failed — UTC | chat=%s",
                           chat_id, exc_info=True)
            return "UTC"


    async def _compile_lore_story(self, arguments: dict,
                                  ctx: ToolContext) -> str:
        """«Летописец»: Шаг А (граф) + Шаг Б (хронология) → JSON-контракт →
        изолированный синтез своим каноном `LORE_STORY_SYSTEM_PROMPT`
        (LoreCompilerService) → готовый рассказ. При успехе ставит
        ``ctx.lore_compiled = True`` (сигнал доставки, ADR-1020-6 п.2).

        Гейт: ``flags.lore_compiler_enabled`` (О3, default ON) — OFF → честная
        строка отключения, LLM не вызывается. НЕ бросает: таймаут/сбой →
        «ОШИБКА …» (диалог не роняется, NFR-4). R17: без текстов истории."""
        if not await resolve_lore_compiler_flag(ctx.chat_id):
            return "Инструмент compile_lore_story отключен."
        topic = self._require_str(arguments, "topic") or str(ctx.query or "")
        topic = topic.strip()
        if not topic:
            return "ОШИБКА compile_lore_story: не указан topic"
        db = self.deps.db if self.deps.db is not None \
            else getattr(self.deps.memory, "db", None)
        if db is None or self.deps.llm is None:
            return "ОШИБКА compile_lore_story: сервис недоступен"
        try:
            from services.lore_compiler_service import LoreCompilerService
            tz_name = await self._chat_timezone(ctx.chat_id)
            service = LoreCompilerService(db, self.deps.llm, self.deps.aliases,
                                          tz_name=tz_name)
            result = await asyncio.wait_for(
                service.compile(ctx.chat_id, topic), timeout=_LORE_TOOL_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning("[tools] compile_lore_story timeout | chat=%s",
                           ctx.chat_id)
            return "ОШИБКА compile_lore_story: timeout"
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("[tools] compile_lore_story failed | chat=%s | "
                           "error=%s", ctx.chat_id, type(exc).__name__)
            return f"ОШИБКА compile_lore_story: {type(exc).__name__}"
        status = str(result.get("status") or "")
        if status != "ok":
            return str(result.get("message")
                       or "ОШИБКА compile_lore_story: не удалось собрать историю")
        story = str(result.get("story") or "").strip()
        if not story:
            return "ОШИБКА compile_lore_story: пустая история"
        ctx.lore_compiled = True
        ctx.lore_story = story
        # MCA-15 (T-4930/T-4932, §7.3): свежая компиляция — её измерение
        # становится NumericClaim хода (числа истории проверяемы); UPD-ветка
        # `unchanged` отдаёт СТАРЫЕ агрегаты — помечаем на перепроверку
        # (`lore_stats_recheck_flagged`), lore не удаляется; непроверенные
        # числа снимет финальный numeric-гард direct.
        metric_result = result.get("metric_result")
        if metric_result is not None:
            ctx.metric_results.append(metric_result)
        stats_recheck = bool(result.get("stats_recheck"))
        if stats_recheck:
            ctx.lore_stats_recheck = True
            _mca_events.emit_mca_event(
                "chat_statistics", outcome="skipped",
                component="tool_router", stage="claim_check",
                reason_code="lore_stats_recheck_flagged",
                chat_id=ctx.chat_id)
            logger.info("[tools] lore stats recheck flagged | chat=%s",
                        ctx.chat_id)
        payload = json.dumps({
            "status": "ok",
            "is_update": bool(result.get("is_update")),
            "previous_story_at": result.get("previous_story_at"),
            "story": story,
            "stats_recheck": stats_recheck,
        }, ensure_ascii=False)
        if getattr(ctx, "lore_verbatim_instruction", True):
            return f"{payload}\n\n{_LORE_RETURN_INSTRUCTION}"
        return payload

    async def _generate_image(self, arguments: dict, ctx: ToolContext) -> str:
        """Раунд 10.23 (F5, ADR-1023-5): генерация изображения по промпту.

        Бэкенд САМ отправляет изображение в чат (`services.image_generation`),
        модели возвращается короткий JSON-статус (прецедент `download_media`).
        Гейт модуля: env-рубильник + каталоговый тумблер (per-chat). Провал
        провайдера/бюджета → циничная отмазка в статусе, бот жив. R17: без
        промпта/URL/ключа в логах.

        A3 (§21/ADR-1026-16 D3/D2/D4): (1) ПЕРВЫМ делом проверяется
        авторитетный маркер прогона ``ctx.image_request_handled`` — True →
        ``{"status":"skipped","reason":"already_handled"}`` без генерации/
        списания бюджета (двойная генерация исключена); гейтился киль-свитчем
        ``UNIFIED_IMAGE_REQUEST_ENABLED``; (2) запрос строится как единый
        ``ImageRequest`` (source="tool") → единый раннер → существующий
        ``generate_and_send``; OFF — прежний прямой вызов; (3) валидация
        аргументов fail-closed (статус `error` НЕ роняет цикл, FAIL-closed
        исключений нет); (4) реальный `reason` генератора доводится —
        вымышленный «отказ модели» не подставляется."""
        # D3, слой 2: маркер прогона — до любого гейта модуля/генерации.
        if image_generation.unified_image_request_enabled() \
                and getattr(ctx, "image_request_handled", False):
            logger.info("[tools] generate_image skipped | reason="
                        "already_handled | chat=%s", ctx.chat_id)
            return json.dumps(
                {"status": "skipped", "reason": "already_handled",
                 "message": "Изображение на этом ходу уже обработано "
                            "(генерация выполняется один раз)"},
                ensure_ascii=False)
        if not await image_generation.resolve_module_enabled(ctx.chat_id):
            return json.dumps({"status": "error",
                               "message": "Генерация изображений отключена"},
                              ensure_ascii=False)
        prompt = self._require_str(arguments, "prompt")
        if not prompt:
            return json.dumps({"status": "error",
                               "message": "Не указан prompt"},
                              ensure_ascii=False)
        if image_generation.unified_image_request_enabled():
            request = image_generation.build_image_request(
                "tool", ctx.chat_id, prompt,
                requester_id=getattr(ctx, "user_id", None),
                original_message_id=getattr(ctx, "reply_to_message_id", None))
            # A4 (ADR-1026-19 D1/D2/§7.3): тот же helper, что у direct-пути;
            # память читается только при ON kill-switch и разрешённом субъекте.
            if image_generation.image_context_memory_enabled():
                deps = getattr(self, "deps", None)
                data = await image_context_memory.build_image_memory_context(
                    chat_id=ctx.chat_id, user_request=prompt,
                    requester_id=getattr(ctx, "user_id", None),
                    aliases=getattr(deps, "aliases", None),
                    db=getattr(deps, "db", None),
                    memory=getattr(deps, "memory", None))
                image_context_memory.attach_image_memory(request, data)
            with image_generation.artifact_db_scope(self._tool_db(ctx)):
                result = await image_generation.run_image_request(
                    request, bot=ctx.bot,
                    correlation_id=getattr(ctx, "correlation_id", None))
        else:
            # A5 (ADR-1026-17 D3): source="tool" — idem-дискриминатор
            # входа (резерв/журнал); генератор и контракт прежние.
            # CFG-02B (§02B.3): участник — тот же вход, что у A3-ветки.
            request = None
            with image_generation.artifact_db_scope(self._tool_db(ctx)):
                result = await image_generation.generate_and_send(
                    ctx.bot, ctx.chat_id, prompt,
                    reply_to_message_id=ctx.reply_to_message_id,
                    correlation_id=getattr(ctx, "correlation_id", None),
                    source="tool",
                    user_id=getattr(ctx, "user_id", None))
        # MCA-11 (ADR-1028-13 D3/D4): out-of-band сигнал медиа-пути —
        # `delivery_unknown` при неясной Telegram-доставке (без слепого
        # повтора, A21) и usage-детализация (цена провайдера не заявляется
        # нулём: unknown ≠ 0). Модельно-видимый payload не меняется.
        signal: dict = {}
        if _tool_result.cost_accounting_enabled():
            signal["usage"] = {
                "input_tokens": 0, "output_tokens": 0, "cached_tokens": None,
                "cost_usd": None, "price_known": False, "currency": "USD",
                "price_version": "unknown", "source": "image"}
        if (not result.ok and result.reason == "send_failed"
                and _tool_result.delivery_guard_enabled()):
            signal.update({"status": _tool_result.STATUS_DELIVERY_UNKNOWN,
                           "error_code": "delivery_unknown",
                           "retryable": False})
        if signal:
            _tool_result.set_signal(ctx, signal)
        # AR-C3: typed-выход шага — артефакт и receipt (наблюдаемость; в
        # модельно-видимый payload не попадают). Артефакт уже произведён до
        # отправки; ссылка публикуется после подтверждённой доставки.
        self._publish_media_outputs(
            ctx, "generate_image",
            artifacts=[result.media_artifact] if getattr(
                result, "media_artifact", None) is not None else (),
            receipt_message_id=getattr(result, "tg_message_id", None))
        if result.ok:
            # SOUL-1 W10 (SOUL-AMD.5.12): «вызов успешно завершён» — отдельное
            # наблюдаемое состояние (result.ok=False при send_failed).
            try:
                from services import capability_registry as _caps
                _caps.record_outcome("image_generation", chat_id=ctx.chat_id,
                                     ok=True, code=str(result.reason or ""))
            except Exception:      # pragma: no cover
                pass
            # P0 MEME-IMAGE-ONLY (owner 02.11.2026): успешная НОВАЯ отправка
            # изображения — единственный ответ хода; повтор («already») новой
            # доставки не делал и ответом хода не является.
            if str(getattr(result, "reason", "") or "") != "already":
                try:
                    ctx.image_delivered = True
                except Exception:      # pragma: no cover
                    pass
            payload = {"status": "success",
                       "message": "Изображение сгенерировано и отправлено в чат"}
            note = _image_memory_note(request)
            if note:
                payload["note"] = note
            # ADD-TR.4 (ADTR-POSTGEN, M-ADTR-POSTGEN-DEFECT): Writer получает
            # data-only распознавание ФАКТИЧЕСКИ отправленного bitmap — только
            # по нему допустимы фразы «получилось X, Y»; при OFF/unavailable/
            # pending — честный статус без описания. Replay («already») не
            # анализируется: новой отправки не было. Bounded/fail-open.
            if str(getattr(result, "reason", "") or "") != "already":
                try:
                    from services import postgen_vision
                    outcome = await postgen_vision.analyze_generated_image(
                        getattr(result, "content", None) or b"",
                        chat_id=ctx.chat_id,
                        correlation_id=getattr(ctx, "correlation_id", None))
                    analysis = postgen_vision.tool_payload(outcome)
                    if analysis is not None:
                        payload["image_analysis"] = analysis
                except Exception:      # pragma: no cover - fail-open
                    logger.warning("[tools] postgen analysis skipped — "
                                   "fail-open | chat=%s", ctx.chat_id,
                                   exc_info=True)
            return json.dumps(payload, ensure_ascii=False)
        logger.info("[tools] generate_image failed | chat=%s | reason=%s",
                    ctx.chat_id, result.reason)
        # SOUL-1 W10 (SOUL-AMD.5.15/5.17): сообщение модели — управляемый
        # Factory Default по РЕАЛЬНОМУ коду отказа (реестр
        # `message.image_failure.*`); успех/доставка не заявляются, если их не
        # подтвердил исполнитель. Реальный `reason` доводится как есть.
        try:
            from services import capability_registry as _caps
            _caps.record_outcome(
                "image_generation", chat_id=ctx.chat_id, ok=False,
                code=str(result.reason or ""))
            _msg, _block_id, _src = _caps.failure_message_for_reason(
                str(result.reason or ""))
        except Exception:      # pragma: no cover - реестр не рвёт цикл
            _msg, _block_id = "Генерация не удалась", ""        # CFG-02A (§02A.5): исчерпание СУТОЧНОЙ квоты — честное фактическое
        # время следующего сброса (единый helper с direct-путём; не cooldown).
        if str(result.reason or "") == "budget":
            _note = image_generation.image_quota_reset_note(ctx.chat_id)
            if _note:
                _msg = f"{_msg} {_note}"
        # CFG-02B (§02B.6/§02B.7): отказ короткой паузы — фактический остаток
        # («снова можно через …»); при исчерпании обоих лимитов — обе строки
        # (тот же helper, что у direct-пути; второго текста нет).
        try:
            _freq_note = await image_generation.image_denial_details(
                result, ctx.chat_id, user_id=getattr(ctx, "user_id", None),
                # дневной сброс выше уже назван для reason='budget' — не дублим
                daily_already_shown=(str(result.reason or "") == "budget"))
        except Exception:      # pragma: no cover - диагностика не рвёт цикл
            _freq_note = ""
        if _freq_note:
            _msg = f"{_msg} {_freq_note}"
        return json.dumps(
            {"status": "error", "reason": result.reason,
             "message": _msg, "message_id": _block_id},
            ensure_ascii=False)

    # ── ASAP5 §20 (edit-route): изменение СУЩЕСТВУЮЩЕГО изображения ────────

    #: kinds исходника, пригодные для edit (растровые; preview-покрытые
    #: носители дают обложку того же kind — W1 §7.2).
    _EDIT_SOURCE_KINDS = frozenset({"photo", "document", "sticker",
                                    "video_preview", "animation_preview"})
    #: При равном tg_message_id сначала берётся ОРИГИНАЛ, не preview-вариант.
    _EDIT_VARIANT_PRIORITY = {"photo": 0, "document": 0, "sticker": 1,
                              "animation_preview": 2, "video_preview": 3}

    # ── AR-C3: медиа-источники edit-пути (produce → deliver) ─────────────

    def _tool_db(self, ctx):
        """DatabaseService того же хода: deps.db приоритетен, затем ctx.db."""
        deps = getattr(self, "deps", None)
        db = getattr(deps, "db", None)
        return db if db is not None else getattr(ctx, "db", None)

    def _edit_source_spec(self, asset: dict, *, chat_id: int,
                          producer: str = "telegram") -> dict:
        """Актив реестра → внутренний spec источника (стабильный asset_id)."""
        asset_id = str(asset.get("asset_id") or "")
        if not asset_id:
            # Совместимость с реестровыми строками без явного id: та же
            # детерминированная идентичность mca-19 (не «первый файл»).
            try:
                from services.mca_vision import make_asset_id
                asset_id = make_asset_id(
                    int(chat_id), asset.get("tg_message_id") or 0,
                    str(asset.get("file_unique_id") or ""),
                    str(asset.get("size_variant") or "default"))
            except Exception:
                asset_id = ""
        return {
            "asset_id": asset_id,
            "tg_message_id": asset.get("tg_message_id"),
            "media_group_id": str(asset.get("media_group_id") or ""),
            "asset_kind": str(asset.get("asset_kind") or ""),
            "file_id": str(asset.get("file_id") or ""),
            "mime": str(asset.get("mime") or ""),
            "sha256": str(asset.get("content_hash") or ""),
            "producer": producer,
            "local": None,
        }

    async def _edit_target_specs(self, db, chat_id, message_id) -> list:
        """Все пригодные изображения сообщения/альбома (stable order).

        Существующий resolver `media_readiness.resolve_target_media` отдаёт
        альбом целиком (base + references), поэтому дополнительные кадры не
        теряются и не подменяются «первым файлом»."""
        if db is None or not message_id:
            return []
        try:
            from services import media_readiness
            resolved = await media_readiness.resolve_target_media(
                db, chat_id=int(chat_id), message_id=int(message_id))
        except Exception:
            logger.warning("[tools] edit_image source resolve failed | chat=%s",
                           chat_id)
            return []
        if str(resolved.get("association_status") or "") \
                != media_readiness.ASSOC_RESOLVED:
            return []
        specs: list[dict] = []
        for asset in resolved.get("assets") or ():
            if str(asset.get("asset_kind") or "") not in self._EDIT_SOURCE_KINDS:
                continue
            spec = self._edit_source_spec(asset, chat_id=int(chat_id))
            if spec["asset_id"]:
                specs.append(spec)
        specs.sort(key=lambda item: (
            int(item.get("tg_message_id") or 0),
            self._EDIT_VARIANT_PRIORITY.get(str(item.get("asset_kind") or ""),
                                            9),
            str(item.get("asset_id") or "")))
        # Один исходник на сообщение: разные asset_id с тем же
        # tg_message_id — варианты одной картинки (preview/масштаб), а не
        # отдельные референсы; остаётся приоритетный вариант (оригинал).
        unique: list[dict] = []
        seen_messages: set[int] = set()
        for spec in specs:
            try:
                message_key = int(spec.get("tg_message_id") or 0)
            except (TypeError, ValueError):
                message_key = 0
            if message_key:
                if message_key in seen_messages:
                    continue
                seen_messages.add(message_key)
            unique.append(spec)
        return unique

    async def _edit_bot_artifact_spec(self, db, chat_id, message_id):
        """Ранее доставленное ботом изображение → источник по (chat, message).

        Артефакт ищется ТОЛЬКО через ledger этого чата; чужой чат не читается.
        """
        if db is None or not message_id:
            return None
        try:
            from services import bot_output_ledger
            record = await bot_output_ledger.resolve_bot_output_by_tg(
                db, int(chat_id), int(message_id))
            asset_id = bot_output_ledger.artifact_asset_id_from_output(record)
        except Exception:
            return None
        if not asset_id:
            return None
        artifact = image_generation.load_artifact_bytes(
            asset_id, chat_id=int(chat_id))
        if artifact is None:
            return None
        return {
            "asset_id": artifact.asset_id,
            "tg_message_id": int(message_id),
            "media_group_id": "",
            "asset_kind": "edited",
            "file_id": "",
            "mime": artifact.mime,
            "sha256": artifact.sha256,
            "producer": "image_generation",
            "local": artifact.content,
        }

    @staticmethod
    def _edit_reference_items(references) -> tuple[list, str]:
        """Список MessageRef-референсов (list-aware, AR-C3/F-1).

        Принимает реальный JSON-массив и bind-style отображение
        ``{"0": ref, "1": ref}`` (AR-C2 setter не list-aware): индексы обязаны
        быть плотными ``0..N-1``, иначе честный ``reference_missing`` — без
        молчаливой потери референса и без доступа по ``path[0]`` наугад.
        """
        if references is None:
            return [], ""
        if isinstance(references, (list, tuple)):
            return list(references), ""
        if isinstance(references, dict):
            if "chat_id" in references and "message_id" in references:
                return [references], ""
            indexed: list[tuple[int, object]] = []
            for key, value in references.items():
                try:
                    index = int(key)
                except (TypeError, ValueError):
                    return [], "reference_missing"
                if index < 0:
                    return [], "reference_missing"
                indexed.append((index, value))
            indexed.sort(key=lambda item: item[0])
            if [index for index, _ in indexed] != list(range(len(indexed))):
                return [], "reference_missing"
            return [value for _index, value in indexed], ""
        return [], "reference_missing"

    async def _edit_reference_specs(self, db, chat_id, references) -> tuple:
        """Явные MessageRef-референсы: строго тот же чат, без молчаливых потерь."""
        items, items_error = self._edit_reference_items(references)
        if items_error:
            return [], items_error
        specs: list[dict] = []
        seen: set[str] = set()
        for ref in items:
            if not isinstance(ref, dict):
                return [], "reference_missing"
            try:
                ref_chat = int(ref.get("chat_id"))
                ref_msg = int(ref.get("message_id"))
            except (TypeError, ValueError):
                return [], "reference_missing"
            if ref_chat != int(chat_id):
                # Переход в другой чат запрещён (как у recognize_image).
                return [], "ref_out_of_scope"
            found = await self._edit_target_specs(db, chat_id, ref_msg)
            if not found:
                return [], "reference_missing"
            for spec in found:
                if spec["asset_id"] in seen:
                    continue
                seen.add(spec["asset_id"])
                specs.append(spec)
        return specs, ""

    async def _edit_reply_parent_id(self, db, chat_id: int,
                                    message_id) -> int | None:
        """Telegram-id сообщения, на которое отвечает ``message_id``.

        Структурная связь из durable ``smart_messages.reply_to_id`` (не
        текстовый разбор): IMG-ACTION-ROUTER-01 F-2 — при ответе на фото,
        которое само отвечает на предыдущее фото, «раньше названный» кадр
        является реальным reference'ом текущего edit-действия. Нет
        БД/строки/связи → None (ничего не выдумываем)."""
        if db is None or not message_id:
            return None
        getter = getattr(db, "get_smart_message_by_tg_id", None)
        if getter is None:
            return None
        try:
            from services.database import row_get
            row = await getter(int(chat_id), int(message_id))
        except Exception:
            return None
        if row is None:
            return None
        try:
            parent = int(row_get(row, "reply_to_id") or 0)
        except (TypeError, ValueError):
            return None
        return parent or None

    async def _edit_context_reference_specs(self, db, ctx, base_specs) -> list:
        """Все структурно приложенные к ходу изображения-референсы.

        AR-C3/IMG-ACTION-ROUTER-01 F-2: источник edit-а не исчерпывается
        одним вложением. В reference-набор входят:
          * replied-сообщение пользователя (если база — своё фото);
          * его ближайший media-родитель по durable reply-цепочке (случай
            «используй фото из более раннего сообщения» при ответе на кадр,
            который сам является ответом);
          * каждый кадр альбома этих сообщений (``_edit_target_specs`` уже
            разворачивает media_group целиком).
        Порядок стабилен (ближайшие сначала), дубликаты убирает ``_take``
        вызывающего. Никогда не бросает."""
        try:
            base_ids: set[int] = set()
            for spec in base_specs or ():
                try:
                    value = int(spec.get("tg_message_id") or 0)
                except (TypeError, ValueError):
                    value = 0
                if value:
                    base_ids.add(value)
            candidates: list[int] = []
            for attr in ("reply_source_message_id", "reply_to_message_id",
                         "media_target_message_id"):
                raw = getattr(ctx, attr, None)
                try:
                    value = int(raw) if raw is not None else 0
                except (TypeError, ValueError):
                    value = 0
                if value and value not in candidates:
                    candidates.append(value)
            specs: list[dict] = []
            seen_ids: set[int] = set(base_ids)
            for message_id in candidates:
                if message_id in seen_ids:
                    continue
                found = await self._edit_target_specs(db, ctx.chat_id,
                                                      message_id)
                if not found:
                    continue
                specs.extend(found)
                seen_ids.add(message_id)
            # Ответ на фото, которое само отвечает на предыдущее фото:
            # предыдущий кадр — структурный reference, а не догадка по словам.
            reply_src = getattr(ctx, "reply_source_message_id", None)
            try:
                reply_src_id = int(reply_src) if reply_src is not None else 0
            except (TypeError, ValueError):
                reply_src_id = 0
            if reply_src_id and reply_src_id in base_ids:
                parent = await self._edit_reply_parent_id(
                    db, ctx.chat_id, reply_src_id)
                if parent and parent not in seen_ids:
                    found = await self._edit_target_specs(
                        db, ctx.chat_id, parent)
                    if found:
                        specs.extend(found)
                        seen_ids.add(parent)
            return specs
        except asyncio.CancelledError:
            raise
        except Exception:      # наблюдательный резолв не рвёт edit
            logger.debug("[tools] edit context refs resolve failed",
                         exc_info=True)
            return []

    async def _prepare_edit_source(self, ctx, spec: dict) -> str | None:
        """Источник → временный файл с реальным суффиксом (byte-exact)."""
        import os
        import tempfile

        from services import mca_vision
        local = spec.get("local")
        if local:
            data = bytes(local)
            mime = str(spec.get("mime") or "") or \
                image_generation.sniff_image_mime(data)
        else:
            file_id = str(spec.get("file_id") or "")
            if not file_id:
                return None
            try:
                img = await mca_vision.download_telegram_file(ctx.bot, file_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                return None
            data = bytes(img.data)
            mime = str(getattr(img, "mime", "") or "") or \
                image_generation.sniff_image_mime(data)
        suffix = _EDIT_SOURCE_SUFFIX_BY_MIME.get(mime, ".png")
        fd, path = tempfile.mkstemp(suffix=suffix)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        return path

    @staticmethod
    def _edit_media_ref(spec: dict, chat_id: int):
        """MediaRef исходного актива (typed observation до провайдера)."""
        try:
            return _action_runtime.MediaRef(
                ref_id=str(spec["asset_id"]), chat_scope=int(chat_id),
                origin=str(spec.get("asset_kind") or "photo"),
                producer=str(spec.get("producer") or "telegram"),
                sha256=str(spec.get("sha256") or "") or None)
        except Exception:
            return None

    def _publish_media_outputs(self, ctx, tool: str, *, media=(),
                               artifacts=(), receipt_message_id=None) -> None:
        """Опубликовать typed-выходы шага (AR-C1) — вне модельного payload."""
        try:
            steps = []
            for candidate in (getattr(ctx, "current_plan_step", "") or "",
                              getattr(ctx, "run_id", None) or "",
                              tool):
                text_step = str(candidate or "")
                if text_step and text_step not in steps:
                    steps.append(text_step)
            media_refs = tuple(ref for ref in media if ref is not None)
            artifact_refs = tuple(
                item.as_ref() for item in artifacts
                if item is not None and hasattr(item, "as_ref"))
            if media_refs or artifact_refs:
                for step in steps:
                    outputs = _action_runtime.TypedOutputs(
                        step_id=step, media=media_refs,
                        artifacts=artifact_refs)
                    _action_runtime.publish_outputs(ctx, step, outputs,
                                                    tool=tool)
            if receipt_message_id is not None:
                chat_id = int(getattr(ctx, "chat_id", 0) or 0)
                receipt = _action_runtime.DeliveryReceipt(
                    ref_id=f"tg:{chat_id}:{int(receipt_message_id)}",
                    chat_scope=chat_id, origin="telegram",
                    producer="telegram_send",
                    tg_message_id=int(receipt_message_id),
                    delivered_at=time.time())
                setattr(ctx, "action_delivery_receipt", receipt.as_dict())
        except Exception:      # наблюдаемость не рвёт само действие
            logger.debug("[tools] media outputs publish failed", exc_info=True)

    async def _edit_image(self, arguments: dict, ctx: ToolContext) -> str:
        """ASAP5 §20 + AR-C3 (MEDIA-PRODUCE-DELIVER): изменение СУЩЕСТВУЮЩЕГО
        изображения через единственный edit-путь
        (``media_execution.submit_edit`` → ``cover_style_edit``).

        AR-C3: источники — typed ``MediaRef`` исходных активов (reply/альбом/
        ранее доставленное ботом медиа; строго тот же чат), затем ПРОИЗВОДСТВО
        артефакта (``produce``: байты + durable ``ArtifactRef`` ДО отправки) и
        отдельная ДОСТАВКА (ровно одна отправка + receipt с реальным
        ``tg_message_id``). Один вызов провайдера; сбой отправки не удаляет
        артефакт и не повторяет платный вызов. R17: без промпта/URL/ключа в
        логах."""

        def _err(reason: str, message: str) -> str:
            try:
                from services import capability_registry as _caps
                _caps.record_outcome("image_edit", chat_id=ctx.chat_id,
                                     ok=False, code=reason)
                _msg, _block_id, _src = _caps.failure_message_for_reason(
                    reason)
            except Exception:      # pragma: no cover - реестр не рвёт отказ
                _msg, _block_id = message, ""
            # LIVE 2.58.291 (photo + caption edit): a missing source/download
            # failure is not a generic provider failure. Keep the precise,
            # actionable reason for the Writer instead of "the generator
            # couldn't handle it" or an external-service suggestion.
            if reason in ("no_source_image", "download_failed",
                          "reference_unavailable", "reference_missing",
                          "ref_out_of_scope", "empty", "empty_prompt"):
                _msg = message
            return json.dumps(
                {"status": "error", "reason": reason, "message": _msg,
                 "message_id": _block_id}, ensure_ascii=False)

        if not await image_generation.resolve_module_enabled(ctx.chat_id):
            return _err("module_disabled", "Генерация изображений отключена")
        try:
            from services import capability_registry as _capreg
            state = await _capreg.resolve("image_edit", ctx.chat_id)
            if state.status == "unsupported":
                return _err("edit_unsupported",
                            "Модель не умеет редактировать изображения")
            if state.status != "ready":
                return _err(state.reason_code or state.status,
                            "Редактирование сейчас недоступно")
        except asyncio.CancelledError:
            raise
        except Exception:      # pragma: no cover - реестр fail-open
            pass
        prompt = self._require_str(arguments, "prompt")
        if not prompt:
            return _err("empty_prompt", "Не указан prompt")

        # ── Источник: target аргумента → разрешённая медиа-цель хода ──────
        target = arguments.get("target") if isinstance(arguments, dict) \
            else None
        src_chat = src_msg = None
        if isinstance(target, dict):
            try:
                src_chat = int(target.get("chat_id"))
                src_msg = int(target.get("message_id"))
            except (TypeError, ValueError):
                src_chat = src_msg = None
            if src_chat is not None and src_chat != int(ctx.chat_id):
                # Переход в другой чат запрещён (как у recognize_image).
                src_chat = src_msg = None
        if src_msg is None:
            for attr in ("media_target_message_id",
                         "reply_source_message_id", "reply_to_message_id"):
                raw = getattr(ctx, attr, None)
                try:
                    rid = int(raw) if raw is not None else None
                except (TypeError, ValueError):
                    rid = None
                if rid:
                    src_chat, src_msg = int(ctx.chat_id), rid
                    break
        db = self._tool_db(ctx)
        base_specs: list[dict] = []
        if src_msg is not None:
            base_specs = await self._edit_target_specs(db, ctx.chat_id, src_msg)
            if not base_specs:
                bot_spec = await self._edit_bot_artifact_spec(
                    db, ctx.chat_id, src_msg)
                if bot_spec is not None:
                    base_specs = [bot_spec]
        if not base_specs:
            # Честный отказ: исходник не найден. НИКАКОЙ генерации «вместо».
            return _err("no_source_image",
                        "Исходное изображение не найдено: пришли картинку "
                        "или сделай Reply на неё")
        references = arguments.get("references") \
            if isinstance(arguments, dict) else None
        ref_specs, ref_error = await self._edit_reference_specs(
            db, ctx.chat_id, references)
        if ref_error:
            return _err(ref_error, "Дополнительные изображения недоступны")
        # IMG-ACTION-ROUTER-01 F-2: к явным references добавляются все
        # структурно приложенные к ходу изображения (reply-медиа, его
        # альбом/reply-родитель). Одно вложение больше не считается полным
        # набором исходников. Дедуп ниже не пропускает ни базу, ни её
        # альбом-кадры повторно.
        context_ref_specs = await self._edit_context_reference_specs(
            db, ctx, base_specs)
        base_spec = base_specs[0]
        # Дедупликация по идентичности актива (asset_id и/или sha256, AR-C3):
        # база НИКОГДА не считается дополнительным референсом, а тот же байт,
        # пришедший и как «следующий кадр альбома», и как явный reference
        # (разные строки реестра с одинаковым содержимым), не отправляется
        # провайдеру дважды. Порядок стабилен: база → кадры альбома → явные.
        used_ids: set[str] = set()
        used_hashes: set[str] = set()

        def _take(spec: dict) -> bool:
            asset_id = str(spec.get("asset_id") or "")
            sha = str(spec.get("sha256") or "")
            if asset_id and asset_id in used_ids:
                return False
            if sha and sha in used_hashes:
                return False
            if asset_id:
                used_ids.add(asset_id)
            if sha:
                used_hashes.add(sha)
            return True

        _take(base_spec)
        reference_specs: list[dict] = []
        for spec in list(base_specs[1:]) + list(ref_specs) \
                + list(context_ref_specs):
            if _take(spec):
                reference_specs.append(spec)
        media_refs = [self._edit_media_ref(spec, int(ctx.chat_id))
                      for spec in [base_spec] + reference_specs]
        # Observation ДО провайдера: модель/наблюдатель видит, какие именно
        # исходники участвуют (base + references), без «первого файла».
        self._publish_media_outputs(ctx, "edit_image", media=media_refs)

        # ── effective-настройки чата (тот же резолв, что у capability) ────
        from services import capability_registry as _capcfg
        from services.media_execution import detect_adapter
        base_url = str(await _capcfg.chat_value(
            ctx.chat_id, image_generation.KEY_BASE_URL,
            getattr(settings, "IMAGE_BASE_URL", "")) or "").strip()
        model = str(await _capcfg.chat_value(
            ctx.chat_id, image_generation.KEY_MODEL,
            getattr(settings, "IMAGE_MODEL", "")) or "").strip()
        api_key = str(await _capcfg.chat_value(
            ctx.chat_id, image_generation.KEY_API_KEY,
            getattr(settings, "IMAGE_API_KEY", "")) or "").strip()
        # COMP-13: провайдер без поддержки референсов — честный unsupported,
        # никогда не text-to-image, выданная за edit. AR-C3: лимит входных
        # изображений берётся из verified discovery (тот же engine, TTL-кеш),
        # иначе холодный sync-кеш отдавал бы «0 references» при живом каталоге.
        if reference_specs:
            try:
                from services import image_capabilities as _icap
                caps_obj = await _icap.resolve_capabilities_verified(
                    image_generation._provider_from_url(base_url), base_url,
                    model, operation=_icap.OPERATION_EDIT,
                    chat_id=ctx.chat_id)
                available = caps_obj.references_available
            except Exception:
                available = None
            if available is None or int(available) < len(reference_specs):
                # COMP-13: honest unsupported — провайдеру НЕ передаётся
                # text-to-image вместо edit; исход фиксируется в реестре.
                try:
                    _capreg.record_outcome(
                        "image_edit", chat_id=ctx.chat_id, ok=False,
                        code="references_unsupported")
                except Exception:      # pragma: no cover
                    pass
                return json.dumps(
                    {"status": "error",
                     "reason": "references_unsupported",
                     "message": "Модель не поддерживает дополнительные "
                                "изображения-референсы: редактирование с "
                                "ними не выполнялось."},
                    ensure_ascii=False)
        # A5/D7: one worker_budget reserve/commit for the edit call, the same
        # ledger as generation. No debit on pre-reserve validation failures;
        # failures after the reserve release exactly once; deliver_artifact
        # commits exactly once on success/delivery failure.
        try:
            from services import image_generation as _ig
            _action, idem_key, _reserve_reason = await _ig._reserve_or_consume(
                ctx.chat_id, source="edit", message_id=None,
                correlation_id=getattr(ctx, "correlation_id", None))
        except Exception:      # pragma: no cover - fail-open legacy
            _action, idem_key, _reserve_reason = "legacy", "", "failopen"
        if _action == "deny":
            return _err(str(_reserve_reason or "budget"),
                        "Лимит редактирования исчерпан")
        if _action == "already_ok":
            # Idempotent replay within the same turn: the image was already
            # produced and delivered; no second provider call or send.
            try:
                ctx.image_request_handled = True
            except Exception:      # pragma: no cover
                pass
            return json.dumps(
                {"status": "success", "reason": "already",
                 "message": "Это изображение уже отредактировано в этом ходе",
                 "operation": "edit", "already": True},
                ensure_ascii=False)

        async def _release_reserve(reason: str) -> None:
            if not idem_key:
                return
            try:
                from services import image_generation as _ig
                await _ig._commit_or_release(
                    idem_key, ctx.chat_id, generation_failed=True,
                    error_code=str(reason or "edit_failed")[:64])
            except Exception:      # pragma: no cover - fail-open
                pass

        adapter = detect_adapter(base_url)
        paths: list[str] = []
        result = None
        try:
            for spec in [base_spec] + reference_specs:
                path = await self._prepare_edit_source(ctx, spec)
                if path is None:
                    reason = "download_failed" if spec is base_spec \
                        else "reference_unavailable"
                    await _release_reserve(reason)
                    return _err(reason,
                                "Исходное изображение не удалось скачать")
                paths.append(path)
            # Единственный вызов провайдера: base = paths[0], references =
            # paths[1:] (существующий submit_edit-контракт).
            result = await adapter.submit_edit(
                prompt=prompt, model=model, image_paths=list(paths),
                api_key=api_key, chat_id=ctx.chat_id,
                correlation_id=getattr(ctx, "correlation_id", None))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("[tools] edit_image failed | chat=%s | error=%s",
                           ctx.chat_id, type(exc).__name__)
            result = None
        finally:
            import os
            for path in paths:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        if result is None or not getattr(result, "ok", False):
            reason = str(getattr(result, "reason", "") or "error") if result \
                else "error"
            logger.info("[tools] edit_image failed | chat=%s | reason=%s",
                        ctx.chat_id, reason)
            await _release_reserve(reason)
            return _err(reason, "Редактирование не удалось")

        # ── ПРОИЗВОДСТВО: артефакт существует ДО отправки ─────────────────
        content = bytes(result.content or b"")
        if not content:
            # Пустой результат не выдаётся за успешное редактирование и не
            # отправляется как изображение.
            await _release_reserve("empty")
            return _err("empty", "Редактирование не дало изображения")
        artifact = image_generation.make_artifact(
            ctx.chat_id, content,
            kind=image_generation.ARTIFACT_KIND_EDITED,
            filename="image_edit.png",
            run_id=(getattr(ctx, "run_id", None)
                    or getattr(ctx, "correlation_id", None)),
            action_id="edit", message_id=src_msg)
        await image_generation.persist_artifact(db, artifact)
        self._publish_media_outputs(
            ctx, "edit_image", media=media_refs,
            artifacts=[artifact] if artifact is not None else ())
        production = image_generation.ArtifactProduction(
            result=image_generation.GenerationResult(
                ok=True, reason="ok", content=content,
                filename=(artifact.filename if artifact is not None
                          else "image_edit.png")),
            artifact=artifact, chat_id=int(ctx.chat_id),
            correlation_id=getattr(ctx, "correlation_id", None),
            started_at=time.monotonic(), deliverable=True,
            idem_key=idem_key)
        # ── ДОСТАВКА: ровно одна отправка + receipt (tg_message_id) ───────
        delivered = await image_generation.deliver_artifact(
            ctx.bot, production,
            reply_to_message_id=getattr(ctx, "reply_to_message_id", None),
            db=db, bot_user_id=getattr(ctx, "user_id", None),
            source_feature="image_edit")
        if not delivered.ok:
            try:
                _capreg.record_outcome("image_edit", chat_id=ctx.chat_id,
                                       ok=False, code="send_failed")
            except Exception:      # pragma: no cover
                pass
            _tool_result.set_signal(ctx, {
                "status": _tool_result.STATUS_DELIVERY_UNKNOWN,
                "error_code": "delivery_unknown", "retryable": False})
            return json.dumps(
                {"status": "error", "reason": "delivery_unknown",
                 "message": "Отредактированное изображение не удалось "
                            "отправить: доставка неизвестна",
                 "artifact": ({"asset_id": artifact.asset_id}
                              if artifact is not None else None)},
                ensure_ascii=False)
        _capreg.record_outcome("image_edit", chat_id=ctx.chat_id, ok=True,
                               code="ok")
        # Маркер прогона: edit на этом ходу обработан — повторный
        # generate_image/edit_image в том же ходе не создаёт дубликат.
        try:
            ctx.image_request_handled = True
        except Exception:      # pragma: no cover
            pass
        self._publish_media_outputs(
            ctx, "edit_image", media=media_refs,
            artifacts=[artifact] if artifact is not None else (),
            receipt_message_id=delivered.tg_message_id)
        logger.info("[tools] edit_image sent | chat=%s | bytes=%d",
                    ctx.chat_id, len(result.content or b""))
        return json.dumps(
            {"status": "success",
             "message": "Изображение отредактировано и отправлено в чат",
             "operation": "edit",
             "source": {"chat_id": int(ctx.chat_id),
                        "message_id": int(src_msg) if src_msg else None},
             "artifact": ({"asset_id": artifact.asset_id,
                           "kind": artifact.kind,
                           "stored": bool(artifact.stored)}
                          if artifact is not None else None),
             "references": len(reference_specs),
             "message_id": delivered.tg_message_id},
            ensure_ascii=False)

    # ── helpers dig (T-820; переиспользуют _require_query/_resolve_name) ──
    @staticmethod
    def _dig_year(raw) -> int | None:
        """year-параметр → int (вне [2000, текущий] → None; кривой тип →
        None). Период «N лет назад» парсится отдельно — _dig_year_from_query."""
        if raw in (None, ""):
            return None
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return None
        if value < _DIG_YEAR_MIN or value > datetime.datetime.now().year:
            return None
        return value

    @classmethod
    def _dig_year_from_query(cls, query: str) -> int | None:
        """Фикс-раунд (major-2): «N лет назад» в тексте запроса при year
        None → год = текущий − N (N 1..50); слова «несколько/пару/тройку
        лет назад» → 3/2/3. Вне диапазона [2000, текущий] → None."""
        text = str(query or "").casefold()
        n = None
        m = _DIG_YEARS_AGO_NUM_RE.search(text)
        if m:
            try:
                n = int(m.group(1))
            except (TypeError, ValueError):
                n = None
        else:
            m = _DIG_YEARS_AGO_WORD_RE.search(text)
            if m:
                n = _DIG_YEARS_AGO_WORDS.get(m.group(1))
        if not n or n < 1 or n > 50:
            return None
        year = datetime.datetime.now().year - n
        if year < _DIG_YEAR_MIN:
            return None
        return year

    async def _dig_graph_names(self, ctx: ToolContext,
                               seed_terms: list[str]) -> list[str]:
        """major-2(б)/spec п.4: имена из графа для FTS-расширения: BFS по
        nodes/edges (db.dig_graph_related_names, глубина limits.
        dig_graph_hop_depth); если узлы/рёбра пусты или недоступны — фолбэк
        db.dig_fallback_target_names (target_user фактов, содержащие токен).
        Best-effort: любая ошибка/нет db/нет токенов → [] (WARNING)."""
        db = getattr(self.deps.memory, "db", None)
        seeds = [str(t).strip() for t in (seed_terms or [])
                 if len(str(t).strip()) >= 4]
        if db is None or not seeds:
            return []
        depth = int(hot.get("limits.dig_graph_hop_depth",
                            settings.DIG_GRAPH_HOP_DEPTH)
                    or settings.DIG_GRAPH_HOP_DEPTH)
        depth = min(max(1, depth), _DIG_GRAPH_MAX_HOP_DEPTH)
        try:
            if hasattr(db, "dig_graph_related_names"):
                names = await db.dig_graph_related_names(
                    ctx.chat_id, seeds, max_depth=depth)
                if names:
                    return names
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning(
                "[tools] dig graph names failed — fallback target_user | "
                "chat=%s", ctx.chat_id, exc_info=True)
        try:
            if hasattr(db, "dig_fallback_target_names"):
                return await db.dig_fallback_target_names(
                    ctx.chat_id, seeds)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning(
                "[tools] dig fallback target_user failed — empty | "
                "chat=%s", ctx.chat_id, exc_info=True)
        return []

    @staticmethod
    def _year_bounds(year: int) -> tuple[int, int] | None:
        """[Y-01-01 00:00, Y-12-31 23:59:59] local — unix-диапазон для
        пост-фильтра по timestamp (spec §3.2.1 п.3(а))."""
        if not year:
            return None
        start = datetime.datetime(year, 1, 1, 0, 0).timestamp()
        end = datetime.datetime(year, 12, 31, 23, 59, 59).timestamp()
        return int(start), int(end)

    @staticmethod
    def _dig_date(ts) -> str:
        """timestamp → 'YYYY-MM-DD' (дата сниппета; без времени)."""
        try:
            return datetime.datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
        except (ValueError, OSError, OverflowError):
            return ""

    @staticmethod
    def _dig_not_found(query: str, stats_block: dict | None = None) -> str:
        """Честный JSON-контракт при отсутствии попаданий (БЛОК 2.8/R16):
        нули + текст «ничего не нашёл» — БЕЗ выдуманных цифр.

        Сохраняет обратную совместимость по подстроке «ничего не нашёл по
        запросу» (снапшот-тесты: plain→JSON обновлены осознанно).
        MCA-15 (K1 ON): вместо голого `total_mentions` — типизированный
        `stats`-блок (status/value/unit/method/scope) с value=0 после
        успешного расчёта области."""
        payload = {
            "total_mentions": 0,
            "mentions_by_authors": {},
            "first_seen": None,
            "last_seen": None,
            "snippets": [],
            "facts": [],
            "status": "not_found",
            "message": f"ничего не нашёл по запросу «{query}»",
        }
        if stats_block is not None:
            payload.pop("total_mentions", None)
            payload["stats"] = stats_block
        return json.dumps(payload, ensure_ascii=False)

    @staticmethod
    def _register_dig_measurement(ctx: ToolContext, stats_block: dict,
                                  measurement_tokens: list,
                                  person_uid: int | None,
                                  bounds) -> None:
        """MetricResult для dig-измерения (T-4929/D4; без второго измерения).

        Спека строится по тем же токенам/окну/person, что применялись к
        счётчику; ошибка/unsupported → value=None (claim не создаётся)."""
        try:
            from services import chat_statistics as _cs
            query = _cs.StatsQuery(
                chat_id=ctx.chat_id, metric=_cs.METRIC_MESSAGES,
                match_mode=_cs.MATCH_PREFIX,
                terms=tuple(measurement_tokens),
                author_ids=((person_uid,) if person_uid is not None else ()),
                interval_from=(bounds[0] if bounds else None),
                interval_to=(bounds[1] if bounds else None))
            metric_result = _cs.build_metric_result(stats_block, query)
            ctx.metric_results.append(metric_result)
            _cs.emit_measurement_event(
                metric_result, chat_id=ctx.chat_id,
                intent=ctx.stats_intent)
        except Exception:
            logger.warning("[tools] dig measurement register failed",
                           exc_info=True)

    @staticmethod
    def _dig_person_text(raw) -> str | None:
        """person → строка ≤ _DIG_PERSON_MAX_CHARS (None — пусто)."""
        text = str(raw or "").strip()
        if not text:
            return None
        return text[:_DIG_PERSON_MAX_CHARS]

    # ── helpers ───────────────────────────────────────────────────

    def _require_query(self, arguments: dict, ctx: ToolContext) -> str:
        """query из аргументов (fallback — исходное сообщение юзера)."""
        raw = arguments.get("query")
        text = str(raw or "").strip() if isinstance(raw, str) else str(raw or "").strip()
        return text or ctx.query

    @staticmethod
    def _require_str(arguments: dict, key: str) -> str:
        """Строковый аргумент инструмента (None/не-строка → "")."""
        raw = arguments.get(key)
        if raw is None:
            return ""
        return str(raw).strip()

    def _resolve_name(self, row: dict) -> str:
        """Имя автора строки FTS: алиас → имя → ник → user_id (R7-каскад)."""
        user_id = row.get("user_id")
        if self.deps.aliases is not None and user_id is not None:
            try:
                return self.deps.aliases.resolve(
                    int(user_id), (row.get("author_name") or None), None)
            except (TypeError, ValueError):
                pass
        author = str(row.get("author_name") or "").strip()
        if author:
            return author
        return str(user_id) if user_id is not None else "кто-то"
