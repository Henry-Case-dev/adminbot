"""Epic 24 — OpenAI-compatible LLM client (R4/R5, Section 33.4).

Per-credential httpx.AsyncClient pools (lazy, reference-counted; retired
clients close after their last request and close() drains every channel).
Endpoints: POST {base_url}/chat/completions and POST {base_url}/embeddings.

Epic 47 (Section 56, D186/D187): ретраятся ВСЕ транзиентные ошибки —
httpx.TransportError (timeout/connect/read/write/pool/network/protocol) +
HTTP 408/425/429/5xx. Сон = `min(BASE*2**attempt, CAP) + U(0, JITTER)`;
для 429/5xx заголовок Retry-After приоритетнее backoff
(сон = min(header_seconds, CAP)); жёсткий total-budget
LLM_TOTAL_BUDGET = asyncio.timeout на всю _post; 401/403 → LLMAuthError
мгновенно. Единственный владелец ретраев — _post (56.4).

Epic 53 (Section 62, D216): классы LLMServerError/LLMTransportError (62.3.2),
диаг-лог финальных 5xx с body_5xx ≤500 (62.5), опциональный фоллбэк-провайдер
LLM_FALLBACK_* (62.4, пустые env = ровно старое поведение). CB живёт в
direct_chat_service (llm_client о нём НЕ знает — контракт 62.3).

P0 SMART transport (2.58.206): `LLM_TIMEOUT` — окно ОДНОГО HTTP-ответа
(180с по умолчанию), `LLM_TOTAL_BUDGET` — предел одной основной попытки со
всеми ретраями (360с), НЕ дедлайн исследования. Модель/адрес и политика
транспорта читаются из горячего конфига на входе каждого вызова и на входе
`_post`/stream (per-request `httpx.Timeout`, кэшированный httpx-клиент не
пересоздаётся); in-flight запрос держит снимок политики. Фоллбэк и
эмбеддинги имеют СВОИ окна (фоллбэк — `LLM_FALLBACK_TIMEOUT_SECONDS`,
эмбеддинги — min(policy, 60с)).
"""
import asyncio
import copy
import functools
import json
import logging
import math
import random
import re
import time

from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from config.settings import settings
from services import hot_config as hot
from services import provider_routing as routing
from services.status_service import status as status_service

logger = logging.getLogger(__name__)

# Shared default chat client registered by the application bootstrap.  Used by
# authorial text helpers on routes that have no service dependency injected
# (infrastructure/character handlers, middleware, relays).  Tests/simulators
# register their own fake client through the same seam.  Never holds secrets
# itself; the LLMClient owns credentials.
_DEFAULT_CHAT_LLM = None


def set_default_chat_llm(client) -> None:
    global _DEFAULT_CHAT_LLM
    _DEFAULT_CHAT_LLM = client


def get_default_chat_llm():
    return _DEFAULT_CHAT_LLM

# Хотфикс-3 (T-2501, ADR-1025-7 D4): лёгкие process-метрики доли таймаутов и
# fallback-срабатываний. R17-safe: только числа (без ключей/URL/содержимого).
# Снимок — `llm_stats()`; счётчики сбрасываются при рестарте процесса (этого
# достаточно для мониторинга «прямо сейчас» + лог-события для истории).
_LLM_STATS: dict[str, int] = {"requests": 0, "timeouts": 0, "fallbacks": 0,
                              "budget_exhausted": 0, "read_timeouts": 0,
                              "route_circuit_skips": 0,
                              "route_capability_skips": 0}
_CAPABILITY_WARNED: set = set()

# SYS-MODEL-LATENCY-OBSERVABILITY-01: канонические точки времени транспорта.
# Неблокирующие process-local счётчики (R17-safe: только числа; при рестарте
# процесса обнуляются — как и `_LLM_STATS`). Отдельные фазы не смешиваются:
#   * queue_ms        — ожидание до первого HTTP-attempt (включая pool acquire
#                       и подготовку запроса);
#   * request_ms      — один HTTP-attempt: сетевой запрос + ожидание ответа/
#                       генерации провайдера (sync); для streaming — до конца
#                       чтения SSE-потока;
#   * network_ms      — streaming: от запроса до заголовков/открытия потока;
#   * ttfa_ms         — streaming: до первого содержательного delta-чанка;
#   * generation_ms   — streaming: от первого delta-чанка до [DONE];
#   * retry_sleep_ms  — суммарные паузы между ретраями (отдельные события);
#   * fallback_ms     — попытка/нога fallback-провайдера;
#   * transport_total_ms — весь вызов `_post` со всеми ретраями и паузами;
#   * logical_total_ms — весь публичный LLM-вызов (включая fallback-ноги).
# Sync-провайдер не отдаёт TTFT без streaming, поэтому для sync `request_ms`
# честно включает генерацию провайдера (помечено
# `sync_request_includes_server_generation=True`); streaming-путь разделяет
# network/ttfa/generation.
_LLM_LATENCY_COUNTERS = (
    "logical_calls", "transport_calls", "attempts", "retries",
    "fallback_calls", "fallback_legs", "fallback_attempts",
    "fallback_successes", "fallback_failures", "streaming_calls",
)
_LLM_LATENCY_FIELDS = (
    "logical_total_ms", "transport_total_ms", "queue_ms", "request_ms",
    "retry_sleep_ms", "fallback_ms", "ttfa_ms", "generation_ms",
    "network_ms",
)
_LLM_LATENCY: dict = {
    "counters": {name: 0 for name in _LLM_LATENCY_COUNTERS},
    "samples": {name: {"count": 0, "sum_ms": 0.0, "max_ms": 0.0}
                for name in _LLM_LATENCY_FIELDS},
}

# Отдельная ссылка на часы: тесты/диагностика могут подменять модульный
# `time` для логики бюджета; измерения латентности не должны ломать и не
# зависеть от этой подмены.
_latency_clock = time.monotonic


def _new_transport_stats() -> dict:
    """Чистый аккумулятор одной транспортной ноги/логического вызова."""
    return {
        "attempts": 0, "retries": 0,
        "queue_ms": None, "request_ms": 0.0,
        "retry_sleep_ms": 0.0, "total_ms": 0.0,
        "ttfa_ms": None, "generation_ms": None, "network_ms": None,
    }


def _merge_transport_stats(target: dict | None, source: dict | None) -> None:
    """Аддитивно слить счётчики/тайминги одной ноги в аккумулятор вызова."""
    if not isinstance(target, dict) or not isinstance(source, dict):
        return
    for key in ("attempts", "retries"):
        target[key] = int(target.get(key) or 0) + int(source.get(key) or 0)
    for key in ("request_ms", "retry_sleep_ms", "total_ms"):
        target[key] = float(target.get(key) or 0.0) + float(
            source.get(key) or 0.0)
    if source.get("queue_ms") is not None:
        target["queue_ms"] = float(target.get("queue_ms") or 0.0) + float(
            source["queue_ms"])
    for key in ("ttfa_ms", "generation_ms", "network_ms"):
        if source.get(key) is not None:
            if target.get(key) is None:
                target[key] = float(source[key])
            else:
                target[key] = float(target[key]) + float(source[key])


def _latency_sample(name: str, value_ms, *, amount: int = 1) -> None:
    try:
        value = float(value_ms)
    except (TypeError, ValueError):
        return
    if value != value or value < 0:
        return
    bucket = _LLM_LATENCY["samples"].get(name)
    if bucket is None:
        return
    n = max(1, int(amount))
    bucket["count"] += n
    bucket["sum_ms"] += value * n
    if value > bucket["max_ms"]:
        bucket["max_ms"] = value


def _latency_counter(name: str, amount: int = 1) -> None:
    if name in _LLM_LATENCY["counters"]:
        _LLM_LATENCY["counters"][name] += int(amount)


def _record_transport_duration(stats: dict | None, *,
                               elapsed_ms: float) -> None:
    """Записать длительность одной HTTP-попытки в локальный аккумулятор."""
    if isinstance(stats, dict):
        stats["attempts"] = int(stats.get("attempts") or 0) + 1
        stats["request_ms"] = float(stats.get("request_ms") or 0.0) + float(
            elapsed_ms or 0.0)
    _latency_counter("attempts", 1)
    _latency_sample("request_ms", elapsed_ms)


def _record_retry_sleep(stats: dict | None, sleep_s: float) -> None:
    try:
        sleep_ms = max(0.0, float(sleep_s or 0.0)) * 1000.0
    except (TypeError, ValueError):
        sleep_ms = 0.0
    if isinstance(stats, dict):
        stats["retries"] = int(stats.get("retries") or 0) + 1
        stats["retry_sleep_ms"] = float(stats.get("retry_sleep_ms") or 0.0)             + sleep_ms
    _latency_counter("retries", 1)
    _latency_sample("retry_sleep_ms", sleep_ms)


def _finalize_transport_stats(stats: dict | None, *,
                              transport_stats: dict | None) -> dict:
    """Завершить учёт вызова `_post`: total/queue + глобальный снимок."""
    if not isinstance(stats, dict):
        return _new_transport_stats()
    stats["total_ms"] = float(stats.get("total_ms") or 0.0)
    _latency_counter("transport_calls", 1)
    _latency_sample("transport_total_ms", stats["total_ms"])
    if stats.get("queue_ms") is not None:
        _latency_sample("queue_ms", stats["queue_ms"])
    _merge_transport_stats(transport_stats, stats)
    return stats


def _record_logical_call(total_ms: float, *, stats: dict | None = None,
                         fallback_used: bool = False) -> None:
    """Учесть один публичный логический LLM-вызов (после ретраев/fallback)."""
    try:
        value = max(0.0, float(total_ms))
    except (TypeError, ValueError):
        value = 0.0
    _latency_counter("logical_calls", 1)
    _latency_sample("logical_total_ms", value)
    if fallback_used:
        _latency_counter("fallback_calls", 1)


def _record_fallback_attempt(stats: dict | None, elapsed_ms: float,
                             *, ok: bool) -> None:
    if isinstance(stats, dict):
        stats["attempts"] = int(stats.get("attempts") or 0) + 1
        stats["request_ms"] = float(stats.get("request_ms") or 0.0) + float(
            elapsed_ms or 0.0)
        stats["total_ms"] = float(stats.get("total_ms") or 0.0) + float(
            elapsed_ms or 0.0)
    _latency_counter("attempts", 1)
    _latency_counter("fallback_attempts", 1)
    if ok:
        _latency_counter("fallback_successes", 1)
    else:
        _latency_counter("fallback_failures", 1)
    _latency_sample("fallback_ms", elapsed_ms)
    _latency_sample("request_ms", elapsed_ms)


def _record_fallback_call(stats: dict | None, total_ms: float,
                          *, ok: bool) -> None:
    """Учесть одну fallback-ногу (цепочка/профиль) без удвоения sample."""
    _ = stats, total_ms, ok
    _latency_counter("fallback_legs", 1)


def reset_llm_stats() -> None:
    """Тест-хелпер: сброс process-local счётчиков/латентностей."""
    for key in list(_LLM_STATS):
        _LLM_STATS[key] = 0
    for key in _LLM_LATENCY["counters"]:
        _LLM_LATENCY["counters"][key] = 0
    for bucket in _LLM_LATENCY["samples"].values():
        bucket["count"] = 0
        bucket["sum_ms"] = 0.0
        bucket["max_ms"] = 0.0


def llm_stats() -> dict:
    """Снимок LLM-метрик: ``requests``/``timeouts``/``fallbacks`` + доля
    таймаутов (0.0 без запросов). T-2501: наблюдаемость корня A — хронических
    таймаутов провайдера (``nano-gpt.com``). P0 SMART transport: отдельно
    ``budget_exhausted`` (предел попытки/бюджет) и ``read_timeouts`` (провайдер
    не прислал HTTP-ответ в окно запроса) — чтобы отличать медленный ответ от
    исчерпанного бюджета.

    SYS-MODEL-LATENCY-OBSERVABILITY-01: аддитивный блок ``latency`` —
    counts/avg/max фаз (queue/request/retry/fallback/ttfa/generation/network/
    total), снятых в канонических точках `_post`/fallback/streaming."""
    requests = _LLM_STATS["requests"]
    timeouts = _LLM_STATS["timeouts"]
    fallbacks = _LLM_STATS["fallbacks"]
    samples = {}
    for name, bucket in _LLM_LATENCY["samples"].items():
        count = int(bucket["count"])
        samples[name] = {
            "count": count,
            "avg_ms": (round(bucket["sum_ms"] / count, 3)
                       if count else None),
            "max_ms": round(bucket["max_ms"], 3) if count else None,
            "total_ms": round(bucket["sum_ms"], 3) if count else None,
        }
    return {
        "requests": requests,
        "timeouts": timeouts,
        "fallbacks": fallbacks,
        "budget_exhausted": _LLM_STATS["budget_exhausted"],
        "read_timeouts": _LLM_STATS["read_timeouts"],
        "route_circuit_skips": _LLM_STATS["route_circuit_skips"],
        "route_capability_skips": _LLM_STATS["route_capability_skips"],
        "timeout_share": (timeouts / requests) if requests else 0.0,
        "latency": {
            "counters": dict(_LLM_LATENCY["counters"]),
            "samples": samples,
            "sync_request_includes_server_generation": True,
        },
    }

_BODY_MAX_CHARS = 500   # Epic 49 (57.4) / Epic 53 (62.5): тело 4xx/5xx-ответа в диагн-логе
_AUTH_BODY_MAX_CHARS = 200   # Задача 2 (01.09.2026): тело 401/403 в LLMAuthError

# P0 SMART transport: технический потолок транспорта эмбеддингов. Чат-таймаут
# (180с) — про генерацию; «отпечатки» текста не должны висеть столько даже
# при ошибочно завышенном значении каталога.
_EMBED_TIMEOUT_CAP = 60.0
_MISSING = object()      # отличает «ключа нет в PG» от сохранённого None


def _policy_float(value, default: float, minimum: float) -> float:
    """Число политики транспорта: мусор/NaN/inf → default, иначе clamp.

    R17-safe: значения — тайминги, не секреты. Никогда не бросает."""
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return float(default)
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return float(default)
    return max(float(minimum), parsed)


def _policy_int(value, default: int, minimum: int) -> int:
    """Целое политики транспорта: мусор → default, иначе clamp ≥ minimum."""
    if isinstance(value, bool):
        return int(default)
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return int(default)
    return max(int(minimum), parsed)

# R17: маскировка потенциальных секретов в телах ошибок провайдера.
# (а) ключ-значение: api key/key/token/secret/authorization (пробел допустим,
# \b-границы) + (б) известные префиксы ключей в ЛЮБОМ контексте
# (sk-/sk-or-/gsk_/tvly-/xoxb- и т.п.) + (в) Bearer <токен>.
# JSON-форма (ревью-блокер 01.09.2026): '"key" : "value"' — опциональная
# кавычка ДО двоеточия тоже в сепараторе; значение в кавычках — целиком.
# Ревью-фикс: re.IGNORECASE — bearer/basic в любом регистре + Token/Api-Key
# (контракт log_ring.py, там Bearer уже IGNORECASE). \b сохраняет guard:
# 'pot_token'/'access_token' НЕ маскируются (граница слова).
_SECRET_PAIR_RE = re.compile(
    r'(\b(?:api[\s_-]?key|key|token|secret|authorization)\b)'
    r'(\s*"?\s*[:=]\s*"?)(?!Bearer\b|Basic\b)([^"\s,}]{4,})',
    re.IGNORECASE)
_SECRET_VALUE_RE = re.compile(
    r'(?<![A-Za-z0-9])(?:sk|gsk|tvly|xoxb)[_-][A-Za-z0-9_-]{8,}',
    re.IGNORECASE)
_BEARER_RE = re.compile(r'(\bBearer\s+)[^\s,}"\']+', re.IGNORECASE)
_BASIC_RE = re.compile(r'(\bBasic\s+)[^\s,}"\']+', re.IGNORECASE)


def _mask_secrets(text: str) -> str:
    """Маскировка секретов (R17): Bearer/Basic <токен> (сначала — иначе
    пара authorization: Bearer … съест 'Bearer' как значение), пары
    ключ=значение (в т.ч. JSON-форма '"key": "value"'), префикс-ключи
    (sk-…/gsk_…/tvly-…/xoxb-…) → ***. Префикс bearer/basic сохраняется
    в исходном регистре (контракт log_ring.py)."""
    masked = _BEARER_RE.sub(r"\1***", text)
    masked = _BASIC_RE.sub(r"\1***", masked)
    masked = _SECRET_PAIR_RE.sub(r"\1\2***", masked)
    return _SECRET_VALUE_RE.sub("***", masked)


def _sanitize_snippet(text: str, max_chars: int = _AUTH_BODY_MAX_CHARS) -> str:
    """Обрезанное (≤200) тело ответа с маскировкой секретов — для
    LLMAuthError/диаг-логов 401/403 (R17). Пусто/не str → ""."""
    if not text:
        return ""
    masked = _mask_secrets(text)
    masked = masked.replace("\n", " ").replace("\r", " ").strip()
    return masked[:max_chars]


def _record_provider_call(*, payload: dict, messages, model: str,
                          provider: str, module: str | None, step: str | None,
                          correlation_id: str | None, chat_id: int | None,
                          channel: str = "primary", status: str = "ok",
                          error: str = "", task_id: str = "") -> None:
    """INS-TRACE/INS-EXACT: снимок РЕАЛЬНОГО запроса к провайдеру.

    Тексты маскируются каноническим маскером логов ДО записи (R17): журнал
    хранит структуру, хэши и санитизированный текст (owner-debug). Любой сбой
    журнала не влияет на вызов модели (fail-open, только warning).

    UR-C-CLOCK (UR-26.7): на каждом фактическом вызове логируются
    stage/module/chat_id/timezone/as_of_utc/config_version/clock_included и
    причина пропуска (без приватных текстов).
    """
    try:
        from services import prompt_composer as _pcomp
        masked_msgs = [{"role": str(m.get("role") or ""),
                        "content": _mask_secrets(str(m.get("content") or ""))}
                       for m in (messages or ()) if isinstance(m, dict)]
        _pcomp.record_provider_call(
            payload=payload, messages=masked_msgs, model=str(model or ""),
            provider=str(provider or ""), module=str(module or ""),
            step=str(step or ""), correlation_id=str(correlation_id or ""),
            chat_id=chat_id, channel=channel, status=status, error=error,
            task_id=str(task_id or ""))
    except Exception:
        logger.warning("LLM provider trace failed — fail-open", exc_info=True)
    # UR-C-CLOCK (UR-26.7): observability часов на фактическом outbound
    # payload; R17-safe (только коды/числа). Fail-open.
    try:
        from services import chat_clock as _cclock
        _cclock.log_clock_call(module=str(module or ""), step=str(step or ""),
                               chat_id=chat_id, messages=(messages or ()),
                               channel=str(channel or "primary"))
    except Exception:
        pass


def _safe_exc_text(exc: BaseException, max_chars: int = 200) -> str:
    """T-2467 (ADR-1025-6 D4): R17-safe текст исключения для диаг-логов.

    У `httpx.ReadTimeout`/`asyncio.TimeoutError` `str(exc)` пуст — берём
    `repr`, чтобы лог не превращался в `error=ReadTimeout: `. Маскировка
    секретов (`_mask_secrets`), однострочно, с обрезкой. Никогда не бросает."""
    try:
        raw = str(exc) or repr(exc)
    except Exception:                              # pragma: no cover
        raw = ""
    raw = _mask_secrets(raw).replace("\n", " ").replace("\r", " ").strip()
    return raw[:max_chars] or type(exc).__name__


def _provider_host(base_url: str) -> str:
    """T-2467 (R17): только hostname провайдера — полный URL/креды в лог
    НЕ попадают (запрещено R17)."""
    try:
        return urlsplit(str(base_url or "")).hostname or "-"
    except ValueError:                             # pragma: no cover
        return "-"


_CLOSED_CLIENT_MARKERS = (
    "client has been closed",
    "client is closed",
    "cannot send a request",
)


def _is_closed_client_error(exc: BaseException) -> bool:
    """True for httpx's RuntimeError raised when a client was closed.

    httpx raises a plain ``RuntimeError`` (not ``httpx.TransportError``) from
    ``AsyncClient.send`` after ``aclose()``; it must be retried/refreshed like
    a transport failure, not escape as an untyped error.
    """
    if not isinstance(exc, RuntimeError):
        return False
    text = str(exc).strip().lower()
    return any(marker in text for marker in _CLOSED_CLIENT_MARKERS)


class _ClientPoolEntry:
    """One pooled client with its reference count and retirement state."""

    __slots__ = ("client", "key", "refs", "retired", "last_used", "drained",
                 "closed")

    def __init__(self, client: httpx.AsyncClient, key: str) -> None:
        self.client = client
        self.key = key
        self.refs = 0
        self.retired = False
        self.last_used = 0
        self.drained = asyncio.Event()
        self.closed = False


class _ClientPool:
    """Per-key httpx.AsyncClient pool with refcounted retirement.

    The old implementation kept one client per channel and closed it as soon
    as another key arrived (fire-and-forget).  Any coroutine still holding
    that client — or retrying with it — then failed with
    ``RuntimeError: Cannot send a request, as the client has been closed``.

    Now every credential owns a client; a client is closed only when no
    request references it and it has been retired (LRU eviction, broken
    transport, or ``close()``).  All mutation happens under an asyncio lock.
    """

    def __init__(self, factory, *, max_entries: int = 8) -> None:
        self._factory = factory
        self._max_entries = max(1, int(max_entries))
        self._lock = asyncio.Lock()
        self._entries: dict[str, _ClientPoolEntry] = {}
        self._retired: set[_ClientPoolEntry] = set()
        self._last: _ClientPoolEntry | None = None
        self._tick = 0

    @property
    def current_client(self) -> httpx.AsyncClient | None:
        return self._last.client if self._last is not None else None

    @property
    def current_key(self) -> str | None:
        return self._last.key if self._last is not None else None

    def _new_entry_locked(self, key: str) -> _ClientPoolEntry:
        entry = _ClientPoolEntry(self._factory(key), key)
        self._entries[key] = entry
        self._last = entry
        return entry

    def _retire_locked(self, entry: _ClientPoolEntry) -> None:
        if entry.retired:
            return
        entry.retired = True
        if self._entries.get(entry.key) is entry:
            self._entries.pop(entry.key, None)
        if self._last is entry:
            self._last = None
        if entry.refs > 0:
            # Still in use: release() closes it after the last request.
            self._retired.add(entry)

    @staticmethod
    async def _close_entry(entry: _ClientPoolEntry) -> None:
        if entry.closed:
            entry.drained.set()
            return
        entry.closed = True
        try:
            await entry.client.aclose()
        except Exception:  # pragma: no cover — cleanup must never raise
            pass
        entry.drained.set()

    async def _close_many(self, entries) -> None:
        for entry in entries:
            await self._close_entry(entry)

    def _evict_locked(self, keep_key: str) -> list[_ClientPoolEntry]:
        """Retire idle LRU entries when the pool grows beyond its bound.

        Busy entries are never evicted; the bound is a resource guard, not a
        concurrency limit.
        """
        to_close: list[_ClientPoolEntry] = []
        while len(self._entries) > self._max_entries:
            candidates = [entry for entry in self._entries.values()
                          if entry.key != keep_key and entry.refs <= 0
                          and not entry.retired]
            if not candidates:
                break
            victim = min(candidates, key=lambda entry: entry.last_used)
            self._retire_locked(victim)
            to_close.append(victim)
        return to_close

    async def acquire(self, key: str | None) -> _ClientPoolEntry:
        """Return a live entry for ``key`` and take one reference."""
        normalized = str(key or "")
        to_close: list[_ClientPoolEntry] = []
        async with self._lock:
            entry = self._entries.get(normalized)
            if entry is not None and entry.client.is_closed:
                # Someone closed it outside the pool: never reuse it.
                self._retire_locked(entry)
                to_close.append(entry)
                entry = None
            if entry is None:
                entry = self._new_entry_locked(normalized)
            self._tick += 1
            entry.last_used = self._tick
            entry.refs += 1
            self._last = entry
            to_close.extend(self._evict_locked(keep_key=normalized))
        await self._close_many(to_close)
        return entry

    async def release(self, entry: _ClientPoolEntry | None, *,
                      broken: bool = False) -> None:
        """Drop one reference; close retired entries after their last use."""
        if entry is None:
            return
        to_close: list[_ClientPoolEntry] = []
        async with self._lock:
            entry.refs = max(0, entry.refs - 1)
            if broken:
                self._retire_locked(entry)
            if entry.refs <= 0 and entry.retired:
                self._retired.discard(entry)
                to_close.append(entry)
        await self._close_many(to_close)

    async def close(self) -> None:
        """Retire every client and drain in-flight requests before closing.

        A busy client is closed by its last ``release()``; this method waits
        for that drain so shutdown cannot pull a client from under a request.
        """
        async with self._lock:
            entries = list(self._entries.values()) + list(self._retired)
            for entry in entries:
                entry.retired = True
            self._entries.clear()
            self._retired.clear()
            self._last = None
            idle = [entry for entry in entries if entry.refs <= 0]
            busy = [entry for entry in entries if entry.refs > 0]
        await self._close_many(idle)
        for entry in busy:
            await entry.drained.wait()

    def get_sync(self, key: str | None) -> httpx.AsyncClient:
        """Compatibility accessor for legacy synchronous callers/tests.

        Production transport uses :meth:`acquire`; this path performs no
        refcounting and is safe only when no concurrent request owns the
        client (the previous public surface).  It still never returns a
        client that is already closed.
        """
        normalized = str(key or "")
        entry = self._entries.get(normalized)
        to_close: list[_ClientPoolEntry] = []
        previous = self._last
        if (previous is not None and not previous.retired
                and previous.key != normalized and previous.refs <= 0):
            # Match the old single-client contract for synchronous callers:
            # a key switch retires the previous idle client.
            self._retire_locked(previous)
            to_close.append(previous)
        if entry is not None and entry.client.is_closed:
            self._retire_locked(entry)
            to_close.append(entry)
            entry = None
        if entry is None:
            entry = self._new_entry_locked(normalized)
        self._tick += 1
        entry.last_used = self._tick
        self._last = entry
        to_close.extend(self._evict_locked(keep_key=normalized))
        for victim in to_close:
            self._retired.add(victim)
            try:
                asyncio.get_running_loop().create_task(
                    self._close_entry(victim))
            except RuntimeError:       # no running loop — GC will reap it
                pass
        return entry.client

# Epic 53 (62.1): худший случай generate = бюджет primary + фоллбэк.
# Epic 64: бюджет фоллбэка больше НЕ константа 30с — настройка
# LLM_FALLBACK_TIMEOUT_SECONDS. Хотфикс-3 (T-2500, ADR-1025-7 D4, ревью M-2):
# fail-fast — дефолт снижен 120 → 60с. Это таймаут ОДНОЙ попытки фоллбэка
# (`asyncio.timeout` вокруг одного POST), НЕ суммарный бюджет цепочки; число
# ретраев (до 3 попыток) не менялось.


class LLMError(Exception):
    """Base error for all LLM client failures."""

    error_category = routing.CATEGORY_UNKNOWN

    def __init__(self, *args, cause_class: str = "") -> None:
        super().__init__(*args)
        # EVOL-013: класс исходной транспортной причины — machine-readable
        # атрибут: downstream-классификация не парсит текст сообщения
        # (type(exc).__name__ самого LLM*-класса причину не передаёт).
        # Пусто — когда транспортной причины не было (бюджет/бизнес-ошибка).
        self.cause_class = str(cause_class or "")
        # P0-C error taxonomy (2026-12-16): stable machine-readable category
        # (balance/quota/auth/rate_limit/...), provider error code, retry hint
        # and circuit marker. R17: only codes/numbers, never keys/body text.
        self.error_category = str(
            getattr(type(self), "error_category", routing.CATEGORY_UNKNOWN)
            or routing.CATEGORY_UNKNOWN)
        self.error_code = ""
        self.retry_after_seconds: float | None = None
        self.provider_account_wide = False
        self.retryable = False
        self.circuit_open = False


class LLMAuthError(LLMError):
    """401/403 — invalid or missing API key (real auth failure)."""
    error_category = routing.CATEGORY_AUTH


class LLMBalanceError(LLMError):
    """402/403 insufficient_balance — provider balance/reserve refusal."""
    error_category = routing.CATEGORY_INSUFFICIENT_BALANCE


class LLMQuotaError(LLMError):
    """403 insufficient_user_quota / quota_exceeded — account quota refusal,
    NOT evidence of an invalid API key."""
    error_category = routing.CATEGORY_INSUFFICIENT_QUOTA


class LLMRateLimitError(LLMError):
    """429 — provider rate limit (retries exhausted)."""
    error_category = routing.CATEGORY_RATE_LIMIT


class LLMTimeoutError(LLMError):
    """Request timed out (retries exhausted)."""
    error_category = routing.CATEGORY_TIMEOUT


class LLMServerError(LLMError):
    """Epic 53 (62.3.2): исчерпание 5xx — устойчивый отказ апстрима.
    Текст без изменений: «LLM server error {code} after {N} attempts: {url}»."""
    error_category = routing.CATEGORY_SERVER_ERROR


class LLMTransportError(LLMError):
    """Epic 53 (62.3.2): исчерпание не-timeout httpx.TransportError.
    Текст без изменений: «LLM transport error after {N} attempts: …»."""
    error_category = routing.CATEGORY_TRANSPORT


class LLMBadResponseError(LLMError):
    """Malformed JSON or missing content in a 2xx response."""
    error_category = routing.CATEGORY_BAD_RESPONSE


class LLMUnsupportedCapabilityError(LLMError):
    """Configured endpoint has no capability for this purpose (e.g. an
    embeddings-only endpoint used as a chat route), or provider explicitly
    rejected an unsupported request parameter."""
    error_category = routing.CATEGORY_UNSUPPORTED


class LLMCircuitOpenError(LLMError):
    """Route/account circuit is open; no upstream request was made."""
    error_category = routing.CATEGORY_CIRCUIT_OPEN


class LLMBackgroundDeferredError(LLMError):
    """Background call deferred so interactive dialogue/commands keep the
    provider/route during recovery."""
    error_category = routing.CATEGORY_PRIORITY_DEFERRED


def _attach_provider_info(exc: LLMError, info) -> LLMError:
    """Attach classification metadata to an LLMError (fail-open)."""
    try:
        exc.error_category = str(info.category or routing.CATEGORY_UNKNOWN)
        exc.error_code = str(info.error_code or "")
        exc.provider_account_wide = bool(info.account_wide)
        exc.retryable = bool(info.retryable)
    except Exception:
        pass
    return exc


def _clone_llm_error(exc: BaseException, *, circuit_open: bool = False,
                     retry_after: float | None = None) -> LLMError:
    """Best-effort copy of a cached LLMError (preserve class/message/attrs)."""
    clone = exc
    try:
        clone = type(exc)(*getattr(exc, "args", ()))
    except Exception:
        pass
    for name in (
            "cause_class", "status", "body", "headers", "error_category",
            "error_code", "retry_after_seconds", "provider_account_wide",
            "retryable", "response_kind", "llm_finish_reason",
            "reasoning_chars", "model", "base_url", "context_info",
            "context_recovery"):
        if hasattr(exc, name):
            try:
                setattr(clone, name, getattr(exc, name))
            except Exception:
                pass
    try:
        clone.circuit_open = bool(circuit_open)
        if retry_after is not None:
            clone.retry_after_seconds = float(retry_after)
    except Exception:
        pass
    return clone


def _response_body_text(response) -> str:
    """Best-effort body text from an httpx/test response (never raises)."""
    try:
        text = getattr(response, "text", None)
        if isinstance(text, str):
            return text
    except Exception:
        pass
    try:
        content = getattr(response, "content", b"")
        if isinstance(content, (bytes, bytearray)):
            return bytes(content).decode("utf-8", errors="replace")
        if isinstance(content, str):
            return content
    except Exception:
        pass
    return ""


def provider_status_error(status: int, *, body: str = "",
                          headers=None, url: str = "",
                          base_url: str = "", model: str = "",
                          api_key: str = "") -> LLMError:
    """Shared HTTP status → typed LLM error taxonomy for every chat path
    (transport, fallback, streaming, supervised Summary fallback).

    Classifies 402 balance / 403 structured quota as distinct from real auth,
    attaches Retry-After, provider error code/category/account-wide flags and
    never logs or returns unmasked secrets.
    """
    from services import secret_mask as _secret_mask
    safe_body = _secret_mask.redact_secret_text(str(body or ""), api_key)
    info = routing.classify_provider_error(status, body=safe_body,
                                           headers=headers, model=model,
                                           api_key=api_key or None)
    snippet = _sanitize_snippet(safe_body) if body else ""
    retry_after = routing.parse_retry_after(
        headers, max_seconds=routing.ROUTE_CFG_RETRY_AFTER_MAX)
    suffix = f" | code={info.error_code}" if info.error_code else ""
    body_part = f" | body={snippet}" if snippet else ""
    if info.category == routing.CATEGORY_INSUFFICIENT_BALANCE:
        err: LLMError = LLMBalanceError(
            f"LLM insufficient balance ({status}): {url}{suffix}{body_part}")
    elif info.category in (routing.CATEGORY_INSUFFICIENT_QUOTA,
                           routing.CATEGORY_QUOTA):
        err = LLMQuotaError(
            f"LLM quota exceeded ({status}): {url}{suffix}{body_part}")
    elif int(status) == 429:
        err = LLMRateLimitError(
            f"LLM rate limited (429): {url}")
        err.retryable = True
    elif 500 <= int(status) < 600:
        err = LLMServerError(f"LLM server error {status}: {url}")
        err.retryable = True
    elif int(status) in (401, 403):
        err = LLMAuthError(
            f"LLM auth failed ({status}): {url}{body_part}")
    elif int(status) in (408, 425):
        err = LLMError(f"LLM HTTP {status}: {url}")
        err.retryable = True
    else:
        err = LLMError(f"LLM HTTP {status}: {url}")
    _attach_provider_info(err, info)
    err.status = int(status)
    err.body = safe_body[:4000]
    err.headers = headers
    err.retry_after_seconds = retry_after
    err.model = str(model or "")
    err.base_url = str(base_url or "")
    if info.retryable:
        err.retryable = True
    return err


class LLMContextOverflowError(LLMError):
    """SMART-EXECUTION-RELIABILITY-01 D6: провайдер отверг запрос из-за
    переполнения контекста (400/413 с structured reason).

    Несёт разобранную причину и план ограниченного восстановления:
    ``context_info`` (ContextOverflowInfo), ``context_recovery``
    (ContextRecoveryPlan | None), ``status``, ``body`` (in-memory, обрезанное
    тело ответа для диагностики — НЕ логируется), ``model``/``base_url``.
    Ёмкость endpoint/model к этому моменту уже обновлена
    (`model_capacity.record_proven_limit`), поэтому пересобранный payload
    считается по доказанному пределу. Наследник LLMError: существующие
    классификаторы/фолбэки продолжают работать. Текст сообщения — прежний
    (`LLM HTTP 400: <url>`, B1 ревью D): детали несут тип и атрибуты, а
    диагностический лог не меняется."""

    error_category = routing.CATEGORY_CONTEXT_OVERFLOW

    status: int | None = None
    body: str = ""
    model: str = ""
    base_url: str = ""
    context_info = None
    context_recovery = None


class NoApiKeyForChat(LLMError):
    """Раунд 10 (F-7 §5.2): у чата нет своего ключа, а глобальный
    недоступен ('forbidden' — запрет allow_global) или исчерпан ('budget').
    LLM НЕ вызывается: вызывающий отвечает sandbox-фразой
    content.no_key_reply (R16: тишины нет).
    F-15 (§3.1): аддитивный kwarg details — диагностический снапшот
    (resolve_path/day/used/limit — БЕЗ секретов, R17); дефолт None —
    существующие конструкторы/тесты не ломаются."""

    def __init__(self, chat_id: int, reason: str,
                 details: dict | None = None):
        self.chat_id = chat_id
        self.reason = reason
        self.details = details
        suffix = "" if not details else f" details={details!r}"
        super().__init__(
            f"no api key for chat: chat_id={chat_id} reason={reason}{suffix}")


def _byok_infrastructure_error_types() -> tuple[type[BaseException], ...]:
    """Инфраструктурные сбои (сеть/PG/кэш), допустимые для BYOK fail-open.

    Только реальная недоступность хранилища/сети/таймаут. Ошибки контракта
    и типов (TypeError, KeyError, AttributeError и т.п.) сюда не входят:
    они означают дефект кода и не должны превращаться в разрешение
    глобального ключа."""
    types: list[type[BaseException]] = [OSError, asyncio.TimeoutError]
    try:
        from services.access_errors import AccessStorageUnavailable
        types.append(AccessStorageUnavailable)
    except Exception:       # pragma: no cover — защитная ветка
        pass
    try:
        from services.config_cache import ConfigCacheUnavailableError
        types.append(ConfigCacheUnavailableError)
    except Exception:       # pragma: no cover — защитная ветка
        pass
    try:
        import asyncpg
    except Exception:       # pragma: no cover — опционально в минимальном env
        pass
    else:
        types.extend((asyncpg.PostgresError, asyncpg.InterfaceError,
                      asyncpg.InternalClientError))
    return tuple(types)


# ── Задача 2 (2026-09-05): человекочитаемая причина embed/LLM-сбоя ─────────
# Статус извлекается из текста исключения (наши форматы: «HTTP 403»,
# «server error 502», «auth failed (401)», «status=429»…) или атрибута;
# затем классификация по типу/тексту. Русская строка — для WARNING-логов
# фоллбэка и печати в консоли вместо голого исключения.

_HTTP_STATUS_IN_MSG_RE = re.compile(
    r"\b(?:HTTP\s+|server error |auth failed \(|status=|rate limited \()(\d{3})\b")
_EMBED_TIMEOUT_RE = re.compile(
    r"timed? ?out|timeout|таймаут|завис", re.IGNORECASE)
_EMBED_TRANSPORT_RE = re.compile(
    r"transport|транспорт|соединение|connect|read error|недоступ", re.IGNORECASE)


def _embed_error_status(exc: BaseException) -> int | None:
    """HTTP-статус причины из атрибута исключения либо его текста."""
    status = getattr(exc, "status_code", None)
    if isinstance(status, int) and 100 <= status < 1000:
        return status
    match = _HTTP_STATUS_IN_MSG_RE.search(str(exc))
    return int(match.group(1)) if match else None


def humanize_embed_error(exc: BaseException) -> str:
    """Понятная русская причина embed-сбоя: 401/403/429/5xx по статус-коду
    из текста/атрибутов исключения, затем таймаут/транспорт/битый ответ
    по типу и тексту. Незнакомое → общая строка (тип/код остаются в тексте
    исходного исключения, если оно печатается рядом)."""
    status = _embed_error_status(exc)
    if status == 401:
        return ("Ключ API не принят (401) — проверьте ключ основной модели "
                "памяти (и запасные ключи) в мини-аппе: «LLM Провайдеры» → "
                "«Эмбеддинги»")
    if status == 403:
        return ("Доступ запрещён (403): квота исчерпана или ключ без прав на "
                "эмбеддинги — пробуется запасной ключ; если исчерпаны все "
                "ключи — проверьте их в мини-аппе («LLM Провайдеры» → "
                "«Эмбеддинги»)")
    if status == 429:
        return ("Рейт-лимит (429) — воркер ждёт и повторит; если повторяется "
                "часто — снизьте --embed-concurrency")
    if status is not None and 500 <= status < 600:
        return "Облачный API нестабилен (5xx) — повтор с паузой"
    text = str(exc)
    name = type(exc).__name__.lower()
    if (isinstance(exc, (httpx.TimeoutException, TimeoutError))
            or "timeout" in name or _EMBED_TIMEOUT_RE.search(text)):
        return "Таймаут облачного API — повтор с паузой"
    if (isinstance(exc, httpx.TransportError)
            or "transport" in name or _EMBED_TRANSPORT_RE.search(text)):
        return "Сеть недоступна — проверьте соединение"
    if isinstance(exc, LLMBadResponseError) or "json" in text.lower() \
            or "data[].embedding" in text:
        return ("Ответ API не распознан (битый JSON или нет "
                "data[].embedding в ответе)")
    if status is not None and 400 <= status < 500:
        return (f"API отклонил запрос (HTTP {status}) — проверьте "
                f"конфигурацию/модель в мини-аппе «LLM Провайдеры» → "
                f"«Эмбеддинги»")
    return "Облачный API недоступен — см. детали выше"


# ── Эпик 04.09.2026 (3.3): результат generate_chat (Tool Calling) ──────────

@dataclass(frozen=True)
class LLMToolCall:
    """Один tool_call из ответа модели (3.3)."""

    id: str            # tool_call_id для role:"tool"
    name: str
    arguments: str     # JSON-строка аргументов (парсит исполнитель)

    def as_openai_dict(self) -> dict:
        """Сериализация для повторного запроса (assistant.tool_calls)."""
        return {"id": self.id, "type": "function",
                "function": {"name": self.name, "arguments": self.arguments}}


@dataclass(frozen=True)
class LLMChatResult:
    """Разобранный ответ /chat/completions (generate_chat)."""

    content: str | None        # текст финального ответа (None при tool_calls)
    tool_calls: list[LLMToolCall] | None
    finish_reason: str | None
    # Раунд 10.20 (БЛОК 7.2a, ADR-1020-7 §2, T-1920): reasoning-черновик
    # reasoning-моделей (reasoning_content/reasoning/thinking). АДДИТИВНО,
    # default None — существующие конструкторы/тесты не ломаются.
    # Никогда не уходит пользователю (см. reply_postprocess).
    reasoning: str | None = None
    # UR-F шаг 1 (delivery snapshot, Q1): defensive copy последнего фактически
    # отправленного body (после primary/fallback). Только in-process: не
    # сериализуется и не логируется. ``None`` у двойников/старых конструкторов
    # → доставка не доказана (under-count, ложного кредита нет).
    sent_body: dict | None = None
    #: P0 L1 (2026-11-17): класс формы ответа по единому нормализатору
    #: (`text`|`tool_calls`|`reasoning_only`|…). Аддитивно: прежние
    #: конструкторы/двойники без поля получают `text`.
    response_kind: str = "text"
    fallback_chain: tuple["LLMProviderAttempt", ...] = ()


# EMBED-META-WIRE (CANARY-03): метаданные embed-ответа провайдера.
# Ключи совпадают с контрактом пробы совместимости
# (`embedding_control_plane._PROBE_METADATA_FIELDS`).
_EMPTY_EMBED_META: dict = {"model": None, "revision": None,
                           "params": None, "dims": None}


def _validate_embed_vectors(vectors, expected: int) -> list[list[float]]:
    """Техническая валидация ответа `/embeddings` (owner §1, 24.11.2026).

    Отсекает повреждённый ответ провайдера до записи в индекс: число векторов,
    непустые векторы, единая размерность и только конечные числа (NaN/inf/
    нечисловые элементы). Нарушение — существующий `LLMBadResponseError`
    (не новый класс/флаг); вызывается и legacy `embed()`, и `embed_once()`
    контрол-плейна, поэтому оба контура защищены одинаково."""
    if not isinstance(vectors, list) or len(vectors) != int(expected):
        got = len(vectors) if isinstance(vectors, list) else "?"
        raise LLMBadResponseError(
            f"embeddings: vectors={got} != inputs={expected}")
    dim = None
    for idx, vector in enumerate(vectors):
        if not isinstance(vector, (list, tuple)) or not vector:
            raise LLMBadResponseError(
                f"embeddings: empty/non-list vector at index {idx}")
        if dim is None:
            dim = len(vector)
        elif len(vector) != dim:
            raise LLMBadResponseError(
                f"embeddings: ragged vectors (index {idx}: {len(vector)} != "
                f"{dim})")
        for value in vector:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise LLMBadResponseError(
                    f"embeddings: non-numeric element at index {idx}")
            if not math.isfinite(float(value)):
                raise LLMBadResponseError(
                    f"embeddings: non-finite element at index {idx}")
    return vectors


def _embed_response_meta(data, vectors) -> dict:
    """ФАКТИЧЕСКИЕ model/revision/params/dims из ТЕЛА ответа /embeddings.

    `model` НЕ подставляется из конфига: вопрос пробы — какую модель реально
    обслужил провайдер. Нет поля → `None` (неизвестность честно фиксируется
    потребителем как `*_known=False`, а не как несовместимость). Никогда не
    бросает: метаданные — побочный канал, а не условие успеха embed-вызова.
    """
    meta = dict(_EMPTY_EMBED_META)
    try:
        if isinstance(data, dict):
            model = data.get("model")
            if isinstance(model, str):
                meta["model"] = model.strip() or None
            revision = data.get("revision")
            if isinstance(revision, str):
                meta["revision"] = revision.strip() or None
            params = data.get("params")
            if isinstance(params, dict):
                meta["params"] = dict(params)
        first = vectors[0] if vectors else None
        if isinstance(first, (list, tuple)):
            meta["dims"] = len(first)
    except Exception:      # pragma: no cover — защитная ветка
        return dict(_EMPTY_EMBED_META)
    return meta


# ── UR-18 (UNIFIED-REPLY §7): структурированный результат генерации ────────
# Обратная совместимость: `generate()` остаётся текстовым фасадом над
# `generate_with_metadata()`; новые потребители получают объект с
# finish_reason/usage/max_output_tokens_sent и диагностикой fallback.

# ── P0 L1 (2026-11-17): классы исхода формы ответа (один нормализатор ниже) ─
RESPONSE_KIND_TEXT = "text"
RESPONSE_KIND_TOOL_CALLS = "tool_calls"
RESPONSE_KIND_REASONING_ONLY = "reasoning_only"
RESPONSE_KIND_TRUNCATED_REASONING = "truncated_reasoning"
RESPONSE_KIND_EMPTY = "empty"
RESPONSE_KIND_INVALID_CONTENT = "invalid_content"
RESPONSE_KIND_NO_CHOICES = "no_choices"
RESPONSE_KIND_PROVIDER_ERROR = "provider_error"
RESPONSE_KIND_INVALID_PAYLOAD = "invalid_payload"

#: Алиасы reasoning-черновика (провайдеры кладут его в разные поля).
_REASONING_ALIASES = ("reasoning_content", "reasoning", "thinking")

#: Документированные поля output-лимита OpenAI-compatible запроса. Клиент
#: пишет ровно то поле, которое выбрал маршрут (capability-слой
#: `services.model_capacity` объявляет то же имя модели/провайдера). Набор
#: закрытый: неизвестное поле не выдумывается, действует `max_tokens`.
_OUTPUT_LIMIT_FIELDS = ("max_tokens", "max_completion_tokens")

# Провайдерские эквиваленты «output оборван по лимиту длины» (нормализованные,
# т.е. уже strip().lower()): OpenAI/DeepSeek — 'length'; Anthropic — 'max_tokens'.
# Ничего не додумываем: значения вне этого сета остаются как есть.
_TRUNCATION_FINISH_REASONS = frozenset({"length", "max_tokens"})

# Поле finish_reason отсутствует/нестрока/пусто → честный 'unknown'.
# НЕ 'stop': незнакомое поле нельзя выдавать за штатное завершение (UR-18).
_FINISH_REASON_UNKNOWN = "unknown"


def is_truncation_finish_reason(value) -> bool:
    """``finish_reason`` сообщает НЕЗАКОНЧЕННЫЙ output (``length``/``max_tokens``).

    UR-19: единственная точка правды о провайдерских токенах обрезки. Сам
    клиент ничего не перегенерирует и не продолжает — решение принимает
    вызывающий (см. `services/l2_continuation.py`).
    """
    return str(value or "").strip().lower() in _TRUNCATION_FINISH_REASONS


@dataclass(frozen=True)
class LLMProviderAttempt:
    """UR-18: одна НОГА цепочки провайдеров в одном вызове generate.

    ``channel='primary'`` — основной провайдер, ``channel='fallback'`` —
    LLM_FALLBACK_*. Ретраи ВНУТРИ ноги (``_post``/LLM_MAX_RETRIES) отдельными
    ногами НЕ считаются: здесь только результат ноги, который видит generate.
    ``error_type is None`` → нога успешна.

    R17: ``error`` — ``_safe_exc_text`` (маскировка секретов, ≤200 симв.),
    без ключей и без полных URL.
    """

    channel: str
    model: str
    provider: str | None
    error_type: str | None = None
    error: str | None = None
    error_category: str | None = None
    error_code: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.error_type is None

    def as_dict(self) -> dict:
        return {"channel": self.channel, "model": self.model,
                "provider": self.provider, "error_type": self.error_type,
                "error": self.error,
                "error_category": self.error_category,
                "error_code": self.error_code}


@dataclass(frozen=True)
class LLMCompletion:
    """UR-18: полный результат /chat/completions для новых потребителей.

    ``generate_with_metadata()`` отдаёт этот объект; ``generate()`` продолжает
    возвращать ``str`` (байт-в-байт для всех существующих вызовов).

    Гарантии:
    * ``text`` — ровно ``choices[0].message.content`` (как у ``generate()``);
    * ``finish_reason`` — нормализованный (strip + lower) токен провайдера;
      отсутствующее/нестроковое/пустое поле → ``"unknown"``, НЕ ``"stop"``;
    * ``finish_reason_raw`` — исходное значение провайдера без изменений
      (``None``, если поля не было);
    * ``provider``/``model`` — провайдер и модель, которые РЕАЛЬНО произвели
      текст (при срабатывании fallback — фоллбэк-нога);
    * ``usage`` — ``usage`` ответа как есть; отсутствует → ``None`` (не нули);
    * ``max_output_tokens_sent`` — ``max_tokens`` из фактически отправленного
      тела (после fallback-recompose); ключ не отправлялся → ``None``;
    * ``attempt`` — номер успешной ноги: 1 = primary, 2 = первый fallback;
    * ``correlation_id`` — проброшенный вызывающим id (``None`` → ``None``,
      не выдумывается);
    * ``fallback_chain`` — неуспешные ноги ДО успешной, в порядке выполнения.
    """

    text: str
    finish_reason: str
    provider: str | None
    model: str
    usage: dict | None
    max_output_tokens_sent: int | None
    attempt: int
    correlation_id: str | None
    fallback_chain: tuple[LLMProviderAttempt, ...] = ()
    finish_reason_raw: str | None = None
    #: UR-F шаг 1 (delivery snapshot, Q1): что ФАКТИЧЕСКИ ушло провайдеру
    #: (после primary/fallback и recompose). Только in-process.
    sent_body: dict | None = None
    #: P0 L1 (2026-11-17): нормализованный класс формы ответа (`text` для
    #: штатного текста) + длина reasoning-черновика (число, без содержимого).
    response_kind: str = RESPONSE_KIND_TEXT
    reasoning_chars: int = 0

    @property
    def fallback_used(self) -> bool:
        """True, когда текст произвела не primary-модель."""
        return self.attempt > 1

    @property
    def is_truncated(self) -> bool:
        """UR-18: ``length``/эквивалент = НЕЗАКОНЧЕННЫЙ output, а не готовый
        ответ. Это только статус: продолжение/отказ решает вызывающий
        (UR-19), сам llm_client ничего не перегенеряет."""
        return is_truncation_finish_reason(self.finish_reason)


def _choice_finish_reason(data) -> tuple[str, str | None]:
    """(нормализованный, сырой) finish_reason первого choice.

    Отсутствие/пустое/нестроковое значение → ``("unknown", None)``. Сырое
    значение сохраняется как есть (без lower/strip) для честной диагностики.
    """
    raw = None
    if isinstance(data, dict):
        choices = data.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            raw = choices[0].get("finish_reason")
    if isinstance(raw, str) and raw.strip():
        return raw.strip().lower(), raw.strip()
    return _FINISH_REASON_UNKNOWN, None


def _sent_body(sent, payload: dict) -> tuple[str, dict]:
    """Фактически отправленное тело: последняя запись ``sent`` либо payload.

    ``sent`` заполняют точки отправки (``_post``/``_post_fallback``) РОВНО теми
    телами, что ушли в HTTP; поэтому model/max_tokens берутся отсюда, а не из
    исходного payload (fallback подменяет model, adapter — messages).
    """
    if sent:
        channel, body = sent[-1]
        if isinstance(body, dict):
            return str(channel), body
    return "primary", payload if isinstance(payload, dict) else {}


def _sent_max_output_tokens(body: dict) -> int | None:
    """Лимит вывода из отправленного тела (любое документированное поле).

    P0 L1: маршрут может использовать `max_tokens` ИЛИ
    `max_completion_tokens`; отчёт обязан показывать ФАКТИЧЕСКИ отправленное
    значение, а не только `max_tokens`. Ключа нет/некорректный/<=0 → None."""
    for field in _OUTPUT_LIMIT_FIELDS:
        try:
            value = int(body.get(field))
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    return None


def _context_overflow_exc(err: LLMError, *, status: int,
                          payload: dict, base_url: str
                          ) -> LLMContextOverflowError | None:
    """SMART D6: structured context-overflow → типизированная ошибка.

    Разбор и обновление ёмкости делает существующий `model_capacity`
    (`note_context_overflow`), сеть не используется, ключи/тело не
    логируются. Не-контекстная 400/413 → None (прежний LLMError)."""
    if status not in (400, 413, 422):
        return None
    model = str(payload.get("model") or "")
    try:
        from services import model_capacity as _mc
        reserve = None
        try:
            reserve = int(payload.get("max_tokens")) \
                if payload.get("max_tokens") else None
        except (TypeError, ValueError):
            reserve = None
        info, plan = _mc.note_context_overflow(
            err, base_url=base_url, model=model,
            output_reserve_tokens=reserve)
    except Exception:      # pragma: no cover - диагностика не рвёт ошибку
        logger.debug("LLM context-overflow parse failed", exc_info=True)
        return None
    if info is None:
        return None
    overflow = LLMContextOverflowError(str(err))
    overflow.status = status
    overflow.body = str(getattr(err, "body", "") or "")
    overflow.model = model or str(info.model or "")
    overflow.base_url = str(base_url or "")
    overflow.context_info = info
    overflow.context_recovery = plan
    return overflow


# ═══════════════════════════════════════════════════════════════════════════
# P0 L1 (2026-11-17) — ЕДИНЫЙ нормализатор ответа /chat/completions.
#
# Один разбор формы ответа для всех трёх потребителей (`generate_with_metadata`,
# `generate_chat`, `direct_l1.dedicated_generate`): content (строка/null/пустая/
# content-parts), reasoning-алиасы без финального текста, finish_reason,
# tool_calls, отсутствие choices и ошибка ВНУТРИ HTTP 200. Ничего не публикует
# и не логирует текст ответа/reasoning: только класс исхода и счётчики.
#
# Контракт исхода (ровно один класс):
#   text                 — есть непустой финальный текст (возможен truncated);
#   tool_calls           — текста нет, есть валидные tool_calls;
#   reasoning_only       — есть reasoning, финального текста нет (НЕ ответ);
#   truncated_reasoning  — reasoning + finish_reason=length|max_tokens;
#   empty                — content пуст/null без reasoning/tools;
#   invalid_content      — content неподдерживаемого типа;
#   no_choices           — choices отсутствуют/пусты/не список;
#   provider_error       — внутри HTTP 200 пришёл provider error payload;
#   invalid_payload      — ответ не JSON-объект.
# Reasoning никогда не становится `content` и не уходит как ответ.
# ═══════════════════════════════════════════════════════════════════════════

# ── Классы отказа вызова (единый taxonomy; R17 — коды, не тексты) ───────────
FAILURE_NO_KEY = "no_key"
FAILURE_RATE_LIMIT = "rate_limit"
FAILURE_AUTH = "auth"
FAILURE_INSUFFICIENT_BALANCE = routing.CATEGORY_INSUFFICIENT_BALANCE
FAILURE_INSUFFICIENT_QUOTA = routing.CATEGORY_INSUFFICIENT_QUOTA
FAILURE_UNSUPPORTED_CAPABILITY = routing.CATEGORY_UNSUPPORTED
FAILURE_CONFIG_DEFECT = routing.CATEGORY_CONFIG_DEFECT
FAILURE_CIRCUIT_OPEN = routing.CATEGORY_CIRCUIT_OPEN
FAILURE_PRIORITY_DEFERRED = routing.CATEGORY_PRIORITY_DEFERRED
FAILURE_INCOMPATIBLE_REQUEST = "incompatible_request"
FAILURE_BAD_REQUEST = "bad_request"
FAILURE_CONTEXT_OVERFLOW = "context_overflow"
FAILURE_SERVER_ERROR = "server_error"
FAILURE_TIMEOUT = "timeout"
FAILURE_DEADLINE_EXCEEDED = "deadline_exceeded"
FAILURE_CANCELLED = "cancelled"
FAILURE_BAD_RESPONSE = "bad_response"
FAILURE_TRANSPORT = "transport"
FAILURE_UNKNOWN = "unknown"

#: Параметры запроса, на которые провайдер отвечает «не поддерживается»
#: (4xx). Разбор по фактическому телу/тексту ответа, без имён моделей.
_INCOMPATIBLE_PARAMETERS = (
    ("max_completion_tokens", ("max_completion_tokens",)),
    ("max_tokens", ("max_tokens", "max_output_tokens")),
    ("temperature", ("temperature", "top_p")),
    ("response_format", ("response_format", "json mode", "json_mode",
                         "json_object", "structured output")),
)
_INCOMPATIBLE_HINTS = (
    "unsupported", "not supported", "unknown parameter", "unrecognized",
    "unexpected keyword", "invalid parameter", "not allowed", "does not support",
    "extra fields", "additional properties",
)


@dataclass(frozen=True)
class ChatResponse:
    """Нормализованный ответ /chat/completions (один класс исхода)."""

    kind: str
    content: str | None
    reasoning_chars: int
    tool_calls: tuple["LLMToolCall", ...]
    finish_reason: str
    finish_reason_raw: str | None
    usage: dict | None
    error_code: str | None
    content_parts: int = 0
    #: reasoning-черновик ТОЛЬКО для существующего in-process контракта
    #: `LLMChatResult.reasoning`; никогда не становится `content`, никогда не
    #: логируется (в события идут только `reasoning_chars`).
    reasoning: str | None = None

    @property
    def has_text(self) -> bool:
        return self.kind == RESPONSE_KIND_TEXT and bool(self.content)

    @property
    def truncated(self) -> bool:
        return is_truncation_finish_reason(self.finish_reason)

    @property
    def reasoning_only(self) -> bool:
        return self.kind in (RESPONSE_KIND_REASONING_ONLY,
                             RESPONSE_KIND_TRUNCATED_REASONING)

    def as_event_fields(self) -> dict:
        """R17-safe поля телеметрии (без текста/reasoning/ключей)."""
        return {
            "response_kind": self.kind,
            "finish_reason": self.finish_reason,
            "reasoning_chars": int(self.reasoning_chars),
            "tool_calls": len(self.tool_calls),
            "content_parts": int(self.content_parts),
            "error_code": self.error_code,
        }


def _content_text(value) -> tuple[str | None, int]:
    """content → ``(текст|None, число content-parts)``.

    * строка: пустая/пробельная → ``(None, 0)`` (не «ответ из пробелов»);
    * список content-parts: склеиваются ТОЛЬКО текстовые части (документ.
      форма OpenAI `{"type": "text", "text": ...}`); остальные типы
      игнорируются (изображения инструментов не становятся ответом);
    * None/иное → ``(None, 0)``."""
    if isinstance(value, str):
        text = value
        return (text if text.strip() else None), 0
    if isinstance(value, (list, tuple)):
        chunks: list[str] = []
        parts = 0
        for part in value:
            if isinstance(part, str):
                parts += 1
                if part.strip():
                    chunks.append(part)
                continue
            if not isinstance(part, dict):
                continue
            parts += 1
            part_type = str(part.get("type") or "text").strip().lower()
            if part_type not in ("text", "output_text", "input_text"):
                continue
            chunk = part.get("text")
            if isinstance(chunk, str) and chunk.strip():
                chunks.append(chunk)
        joined = "\n".join(chunks).strip()
        return (joined or None), parts
    return None, 0


def _parse_tool_calls(raw_calls) -> tuple["LLMToolCall", ...]:
    """Валидные tool_calls (без имени функции — malformed, не ответ)."""
    parsed: list[LLMToolCall] = []
    if not isinstance(raw_calls, (list, tuple)):
        return ()
    for call in raw_calls:
        if not isinstance(call, dict):
            continue
        function = call.get("function")
        if not isinstance(function, dict):
            continue
        name = str(function.get("name") or "").strip()
        if not name:
            continue
        parsed.append(LLMToolCall(
            id=str(call.get("id", "") or ""),
            name=name,
            arguments=str(function.get("arguments", "") or ""),
        ))
    return tuple(parsed)


def _provider_error_code(data: dict) -> tuple[str | None, str]:
    """Ошибка провайдера ВНУТРИ HTTP 200: ``(код, короткая причина)``."""
    error = data.get("error")
    if error is None:
        return None, ""
    if isinstance(error, dict):
        code = str(error.get("code") or error.get("type") or "").strip()
        return (code[:48] or "provider_error"), "error_payload"
    if isinstance(error, str):
        return "provider_error", "error_payload"
    return "provider_error", "error_payload"


def classify_chat_response(data) -> ChatResponse:
    """Единый разбор формы ответа (pure; никогда не бросает).

    Один и тот же класс исхода для всех потребителей: «HTTP 200» сам по себе
    НЕ означает валидный ответ. Текст ответа/reasoning здесь только
    классифицируется и счётчиком измеряется — не логируется."""
    if not isinstance(data, dict):
        return ChatResponse(
            kind=RESPONSE_KIND_INVALID_PAYLOAD, content=None,
            reasoning_chars=0, tool_calls=(), finish_reason=_FINISH_REASON_UNKNOWN,
            finish_reason_raw=None, usage=None, error_code=None)
    error_code, _reason = _provider_error_code(data)
    if error_code:
        finish_reason, finish_raw = _choice_finish_reason(data)
        return ChatResponse(
            kind=RESPONSE_KIND_PROVIDER_ERROR, content=None,
            reasoning_chars=0, tool_calls=(), finish_reason=finish_reason,
            finish_reason_raw=finish_raw, usage=_usage_dict(data),
            error_code=error_code)
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices \
            or not isinstance(choices[0], dict):
        return ChatResponse(
            kind=RESPONSE_KIND_NO_CHOICES, content=None, reasoning_chars=0,
            tool_calls=(), finish_reason=_FINISH_REASON_UNKNOWN,
            finish_reason_raw=None, usage=_usage_dict(data), error_code=None)
    choice = choices[0]
    finish_reason, finish_raw = _choice_finish_reason(data)
    usage = _usage_dict(data)
    message = choice.get("message")
    if not isinstance(message, dict):
        # choices есть, но сообщения нет — ответа нет (не пустой content).
        return ChatResponse(
            kind=RESPONSE_KIND_NO_CHOICES, content=None, reasoning_chars=0,
            tool_calls=(), finish_reason=finish_reason,
            finish_reason_raw=finish_raw, usage=usage, error_code=None)
    reasoning_chars = 0
    reasoning_text = None
    for alias in _REASONING_ALIASES:
        raw_reasoning = message.get(alias)
        if isinstance(raw_reasoning, str) and raw_reasoning.strip():
            reasoning_chars = len(raw_reasoning)
            reasoning_text = raw_reasoning
            break
    text, parts = _content_text(message.get("content"))
    tool_calls = _parse_tool_calls(message.get("tool_calls"))
    if text:
        return ChatResponse(
            kind=RESPONSE_KIND_TEXT, content=text,
            reasoning_chars=reasoning_chars, tool_calls=tool_calls,
            finish_reason=finish_reason, finish_reason_raw=finish_raw,
            usage=usage, error_code=None, content_parts=parts,
            reasoning=reasoning_text)
    raw_content = message.get("content")
    if raw_content is not None and not isinstance(raw_content, (str, list, tuple)):
        return ChatResponse(
            kind=RESPONSE_KIND_INVALID_CONTENT, content=None,
            reasoning_chars=reasoning_chars, tool_calls=tool_calls,
            finish_reason=finish_reason, finish_reason_raw=finish_raw,
            usage=usage, error_code=None, content_parts=parts,
            reasoning=reasoning_text)
    if tool_calls:
        return ChatResponse(
            kind=RESPONSE_KIND_TOOL_CALLS, content=None,
            reasoning_chars=reasoning_chars, tool_calls=tool_calls,
            finish_reason=finish_reason, finish_reason_raw=finish_raw,
            usage=usage, error_code=None, content_parts=parts,
            reasoning=reasoning_text)
    if reasoning_chars:
        kind = (RESPONSE_KIND_TRUNCATED_REASONING
                if is_truncation_finish_reason(finish_reason)
                else RESPONSE_KIND_REASONING_ONLY)
        return ChatResponse(
            kind=kind, content=None, reasoning_chars=reasoning_chars,
            tool_calls=(), finish_reason=finish_reason,
            finish_reason_raw=finish_raw, usage=usage, error_code=None,
            content_parts=parts, reasoning=reasoning_text)
    return ChatResponse(
        kind=RESPONSE_KIND_EMPTY, content=None, reasoning_chars=0,
        tool_calls=(), finish_reason=finish_reason,
        finish_reason_raw=finish_raw, usage=usage, error_code=None,
        content_parts=parts)


def _usage_dict(data) -> dict | None:
    usage = data.get("usage") if isinstance(data, dict) else None
    return usage if isinstance(usage, dict) else None


def usage_output_tokens(usage) -> tuple[int | None, int | None]:
    """``(completion_tokens, reasoning_tokens)`` из usage (None = не сообщено).

    Провайдеры кладут reasoning-токены в разные места
    (`completion_tokens_details.reasoning_tokens`); отсутствие поля — честный
    None, а не 0."""
    if not isinstance(usage, dict):
        return None, None
    completion = usage.get("completion_tokens")
    try:
        completion = int(completion) if completion is not None else None
    except (TypeError, ValueError):
        completion = None
    details = usage.get("completion_tokens_details")
    reasoning = details.get("reasoning_tokens") \
        if isinstance(details, dict) else None
    try:
        reasoning = int(reasoning) if reasoning is not None else None
    except (TypeError, ValueError):
        reasoning = None
    return completion, reasoning


def incompatible_parameter(exc: BaseException) -> str | None:
    """Какой request-параметр провайдер отверг (только реальный 4xx-сигнал).

    Возвращает имя параметра либо ``None``. Источник — `status` и `body`
    исключения (in-memory, не логируется). Никаких догадок по имени модели:
    без 4xx и без явного маркера «unsupported/unknown parameter» → None."""
    status = getattr(exc, "status", None)
    if status not in (400, 404, 409, 415, 422):
        return None
    body = str(getattr(exc, "body", "") or "")
    text = f"{body} {exc}".lower()
    if not any(hint in text for hint in _INCOMPATIBLE_HINTS):
        return None
    for parameter, needles in _INCOMPATIBLE_PARAMETERS:
        if any(needle in text for needle in needles):
            return parameter
    return "unknown"


def classify_llm_failure(exc: BaseException, *,
                         body: str | None = None) -> str:
    """Единый класс отказа вызова (R17: код, не текст исключения).

    Владелец повтора остаётся у существующих слоёв: transport-ретраи — `_post`
    (единственный владелец), LLM-канал — `LLMClient`, L1 — матрица исхода
    хода. Эта функция только КЛАССИФИЦИРУЕТ, ничего не ретраит."""
    if isinstance(exc, asyncio.CancelledError):
        return FAILURE_CANCELLED
    if isinstance(exc, NoApiKeyForChat):
        return FAILURE_NO_KEY
    if isinstance(exc, LLMContextOverflowError):
        return FAILURE_CONTEXT_OVERFLOW
    if isinstance(exc, LLMBalanceError):
        return FAILURE_INSUFFICIENT_BALANCE
    if isinstance(exc, LLMQuotaError):
        return FAILURE_INSUFFICIENT_QUOTA
    if isinstance(exc, LLMUnsupportedCapabilityError):
        return FAILURE_UNSUPPORTED_CAPABILITY
    if isinstance(exc, LLMCircuitOpenError):
        return FAILURE_CIRCUIT_OPEN
    if isinstance(exc, LLMBackgroundDeferredError):
        return FAILURE_PRIORITY_DEFERRED
    if isinstance(exc, LLMRateLimitError):
        return FAILURE_RATE_LIMIT
    if isinstance(exc, LLMAuthError):
        return FAILURE_AUTH
    if isinstance(exc, LLMTimeoutError):
        cause = str(getattr(exc, "cause_class", "") or "")
        return (FAILURE_DEADLINE_EXCEEDED
                if cause == "budget" else FAILURE_TIMEOUT)
    if isinstance(exc, LLMServerError):
        return FAILURE_SERVER_ERROR
    if isinstance(exc, LLMBadResponseError):
        return FAILURE_BAD_RESPONSE
    if isinstance(exc, LLMTransportError):
        return FAILURE_TRANSPORT
    if isinstance(exc, LLMError):
        category = str(getattr(exc, "error_category", "") or "")
        if category == routing.CATEGORY_AUTH:
            return FAILURE_AUTH
        if category == routing.CATEGORY_INSUFFICIENT_BALANCE:
            return FAILURE_INSUFFICIENT_BALANCE
        if category in (routing.CATEGORY_INSUFFICIENT_QUOTA,
                        routing.CATEGORY_QUOTA):
            return FAILURE_INSUFFICIENT_QUOTA
        if category == routing.CATEGORY_CONFIG_DEFECT:
            return FAILURE_CONFIG_DEFECT
        if category == routing.CATEGORY_CIRCUIT_OPEN:
            return FAILURE_CIRCUIT_OPEN
        if category == routing.CATEGORY_PRIORITY_DEFERRED:
            return FAILURE_PRIORITY_DEFERRED
        status = getattr(exc, "status", None)
        if status in (400, 404, 409, 415, 422) and incompatible_parameter(exc):
            return FAILURE_INCOMPATIBLE_REQUEST
        if status in (400, 404, 409, 415, 422):
            return FAILURE_BAD_REQUEST
        if status is not None:
            return FAILURE_UNKNOWN
        return FAILURE_UNKNOWN
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return FAILURE_TIMEOUT
    return FAILURE_UNKNOWN


def _instrument_logical_call(fn):
    """SYS-MODEL-LATENCY-OBSERVABILITY-01: замерить полный логический
    LLM-вызов (включая ретраи/fallback-ноги/подготовку) на публичной границе.
    Аддитивно к транспортным фазам; ошибка/отмена тоже учитывается."""
    if not asyncio.iscoroutinefunction(fn):
        return fn

    @functools.wraps(fn)
    async def _wrapped(self, *args, **kwargs):
        started = _latency_clock()
        try:
            return await fn(self, *args, **kwargs)
        finally:
            _record_logical_call(
                max(0.0, (_latency_clock() - started) * 1000.0))

    return _wrapped


class LLMClient:
    """Provider-agnostic async client for chat completions and embeddings."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        chat_model: str,
        embed_model: str,
        timeout: float = settings.LLM_TIMEOUT,
        max_retries: int = settings.LLM_MAX_RETRIES,
        fallback_base_url: str = settings.LLM_FALLBACK_BASE_URL,
        fallback_model: str = settings.LLM_FALLBACK_MODEL,
        fallback_api_key: str = settings.LLM_FALLBACK_API_KEY,
        # Embed-фоллбэк (EMBEDDING_FALLBACK_*): НЕЗАВИСИМ от chat-фоллбэка
        # LLM_FALLBACK_* (62.4) — только для /embeddings.
        embed_fallback_base_url: str = settings.EMBEDDING_FALLBACK_BASE_URL,
        embed_fallback_api_key: str = settings.EMBEDDING_FALLBACK_API_KEY,
        # Задача 1 (2026-09-05): второй слой ключа каскада (Google AI Studio,
        # запасной аккаунт) — тот же endpoint/модель; ключи пробуются по очереди.
        embed_fallback_api_key_2: str = settings.EMBEDDING_FALLBACK_API_KEY_2,
        embed_fallback_model: str = settings.EMBEDDING_FALLBACK_MODEL,
        embed_fallback_timeout: float = settings.EMBEDDING_FALLBACK_TIMEOUT_SECONDS,
        embed_fallback_max_retries: int = settings.EMBEDDING_FALLBACK_MAX_RETRIES,
        # Раунд 10.12 (ADR-1012-1 D1, OD-1): primary embed-путь развязан от
        # chat-base_url/ключа. None → эмбеддинги идут на chat-base/ключ
        # (полная обратная совместимость 4-аргументных вызовов и тестов).
        embed_base_url: str | None = None,
        embed_api_key: str | None = None,
        route_circuits=None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._chat_model = chat_model
        self._embed_model = embed_model
        # Раунд 10.12: независимый адрес/ключ primary-эмбеддингов.
        # hot.get-приоритет; пустой адрес → chat-base (паритет).
        _embed_base = hot.get(
            "models.embedding_base_url",
            embed_base_url if embed_base_url is not None else self._base_url)
        self._embed_base_url = ((_embed_base or self._base_url) or "").rstrip("/")
        self._embed_api_key = (hot.get(
            "keys.embedding_api_key",
            (embed_api_key or "").strip()) or "").strip()
        # P0-C: route/account circuit registry shared by all roles of this client.
        self._route_circuits = (route_circuits if route_circuits is not None
                                else routing.RouteCircuitRegistry())
        # Миграция read-пути (2026-09-03): таймауты/ретраи читаются через
        # hot.get ВНУТРИ __init__ (в дефолтах бейкдились при импорте) —
        # значения из админки действуют при создании клиента.
        self._timeout = hot.get("models.llm_timeout", timeout)
        self._max_retries = hot.get("models.llm_max_retries", max_retries)
        # Epic 53 (62.4): фоллбэк активен ТОЛЬКО при всех трёх параметрах;
        # частичная конфигурация → WARNING (R17: только факты, без значений),
        # пустые env = ровно старое поведение.
        self._fallback_base_url = (hot.get("models.llm_fallback_base_url",
                                           fallback_base_url)
                                   or fallback_base_url or "").strip()
        self._fallback_model = (hot.get("models.llm_fallback_model",
                                        fallback_model)
                                or fallback_model or "").strip()
        self._fallback_api_key = (fallback_api_key or "").strip()
        configured = (bool(self._fallback_base_url), bool(self._fallback_model),
                      bool(self._fallback_api_key))
        self._fallback_active = all(configured)
        if any(configured) and not all(configured):
            logger.warning(
                "LLM fallback partially configured — disabled | base=%s model=%s key=%s",
                *configured,
            )
        # Epic 47 (D186): backoff base/cap/jitter + total budget (56.3/56.4).
        # Test-hook: tests may set `client.backoff_base = 0` → сон 0 (jitter тоже 0).
        self.backoff_base = hot.get("models.llm_retry_backoff_base", settings.LLM_RETRY_BACKOFF_BASE)
        self._backoff_cap = hot.get("models.llm_retry_backoff_cap", settings.LLM_RETRY_BACKOFF_CAP)
        self._jitter_max = hot.get("models.llm_retry_jitter_max", settings.LLM_RETRY_JITTER_MAX)
        self._budget = hot.get("models.llm_total_budget", settings.LLM_TOTAL_BUDGET)
        # Epic 64: бюджет фоллбэка — настройка (было жёстко 30с), плюс ретраи
        # транзиентных отказов самого фоллбэка.
        self._fallback_timeout = hot.get("models.llm_fallback_timeout_seconds", settings.LLM_FALLBACK_TIMEOUT_SECONDS)
        self._fallback_max_retries = hot.get("models.llm_fallback_max_retries", settings.LLM_FALLBACK_MAX_RETRIES)
        # Embed-фоллбэк (раунд 5): активен ТОЛЬКО при base_url + >=1 ключе;
        # пустая модель → primary embed-модель. 10.11 (ADR-1011-2): параметры
        # переведены в first-class каталог → hot.get (дефолт = прежний
        # settings/kwarg → паритет в тестах без кэша). Задача 1: упорядоченный
        # список ключей каскада [key1, key2, …] (пустые отбрасываются);
        # значение НИКОГДА не логируется (R17).
        self._embed_fallback_base_url = (hot.get(
            "models.embedding_fallback_base_url",
            (embed_fallback_base_url or "").strip()) or "").strip()
        self._embed_fallback_model = ((hot.get(
            "models.embedding_fallback_model",
            (embed_fallback_model or "").strip()) or "").strip()
                                      or self._embed_model)
        self._embed_fallback_timeout = embed_fallback_timeout
        self._embed_fallback_max_retries = embed_fallback_max_retries
        # Keep constructor defaults separate from the live PG overrides.
        self._embed_fallback_defaults = (embed_fallback_base_url, embed_fallback_model,
                                         embed_fallback_api_key, embed_fallback_api_key_2)
        # P0 SMART transport: снимок последних значений, пришедших ИЗ КОНФИГА
        # (PG/settings/kwarg). Hot-apply меняет рабочий атрибут только когда
        # конфиг реально изменился; ручные/тестовые переопределения атрибута
        # (`client._timeout = 0.05`, `client.backoff_base = 0`) сохраняются.
        # Модель/адрес — именно КОНФИГ-значение (``_MISSING`` — ключа нет), а
        # не рабочий kwarg: иначе явный constructor-level model/base (Speech
        # Try, per-call каналы) считался бы «изменившимся» и затирался
        # hot-значением на первом же вызове.
        self._policy_chat_model = hot.get("models.llm_model_name", _MISSING)
        self._policy_base_url = hot.get("models.llm_base_url", _MISSING)
        self._policy_timeout = _policy_float(self._timeout, settings.LLM_TIMEOUT,
                                             1.0)
        self._policy_budget = _policy_float(self._budget,
                                            settings.LLM_TOTAL_BUDGET, 1.0)
        self._policy_max_retries = _policy_int(self._max_retries,
                                               settings.LLM_MAX_RETRIES, 0)
        self._policy_backoff_base = _policy_float(self.backoff_base,
                                                  settings.LLM_RETRY_BACKOFF_BASE,
                                                  0.0)
        self._policy_backoff_cap = _policy_float(self._backoff_cap,
                                                 settings.LLM_RETRY_BACKOFF_CAP,
                                                 0.0)
        self._policy_jitter_max = _policy_float(self._jitter_max,
                                                settings.LLM_RETRY_JITTER_MAX,
                                                0.0)
        self._policy_fallback_timeout = _policy_float(
            self._fallback_timeout, settings.LLM_FALLBACK_TIMEOUT_SECONDS, 1.0)
        self._policy_fallback_max_retries = _policy_int(
            self._fallback_max_retries, settings.LLM_FALLBACK_MAX_RETRIES, 0)
        # HOTFIX 2.58.289: per-key client pools.  One channel no longer holds
        # a single mutable client, so a key/config switch cannot close a
        # client that another coroutine is still using.  Chat/embed/fallback
        # separation is preserved; retired clients are closed only after the
        # last reference is released (see `_ClientPool`).
        self._chat_pool = _ClientPool(self._new_chat_client)
        self._embed_pool = _ClientPool(self._new_embed_client)
        self._fallback_pool = _ClientPool(self._new_fallback_client)
        self._embed_fallback_pool = _ClientPool(
            lambda _key: self._new_embed_fallback_client())
        # Раунд 10 (F-7 §5.2): последний BYOK-источник (для счётчика).
        self._byok_source: str = "global"      # 'chat' | 'global'
        self._byok_chat_id: int | None = None
        # EMBED-META-WIRE (CANARY-03): ФАКТИЧЕСКИЕ метаданные последнего
        # embed-ответа провайдера. Аддитивный побочный канал: возвращаемый
        # тип `embed()`/`embed_once()` (list[list[float]]) НЕ меняется.
        self.last_embed_meta: dict = dict(_EMPTY_EMBED_META)

    def _current_api_key(self) -> str:
        """T-619 (84.4): ключ читается из ConfigCache на ВЫЗОВ; ключа нет в
        БД → значение из .env/settings (ровно старое поведение до миграции).
        ГЛОБАЛЬНЫЙ слой (embed/vision/видео — вне скоупа BYOK, F-7 §5.2)."""
        return hot.get("keys.llm_api_key", self._api_key) or ""

    def _current_api_key_source(self) -> str:
        """Глобальный слой нетронут: источник 'global' (для резолва)."""
        return "global"

    def _chat_extra_urls(self) -> tuple[str, ...]:
        """Explicitly configured chat endpoints (legacy tasks/connections)."""
        try:
            from services import model_slots as _slots
            return _slots._chat_extra_endpoint_urls(_slots._make_reader())
        except Exception:
            return ()

    def _chat_capability_denied(self, base_url: str, *, model: str = "",
                                purpose: str = "chat", extra_urls=None,
                                slot: str = "", role: str = "",
                                task_id: str = "", inheritance: str = "",
                                connection_id: str = "",
                                purpose_evidence: str | None = None
                                ) -> str | None:
        extra = (self._chat_extra_urls() if extra_urls is None
                 else extra_urls)
        return routing.chat_capability_denial(
            base_url, hot_get=hot.get, extra_chat_urls=extra, model=model,
            purpose=purpose, slot=slot, role=role, task_id=task_id,
            inheritance=inheritance, connection_id=connection_id,
            purpose_evidence=purpose_evidence)

    def _fallback_chat_allowed(self, *, extra_urls=None) -> tuple[bool, str]:
        if not getattr(self, "_fallback_active", False):
            return False, "fallback_not_configured"
        reason = self._chat_capability_denied(
            getattr(self, "_fallback_base_url", ""),
            model=str(getattr(self, "_fallback_model", "") or ""),
            purpose="chat", slot="answers.reserve", role="answers",
            extra_urls=extra_urls)
        if reason:
            return False, reason
        return True, ""

    def _provider_status_error(self, status: int, response, *,
                               url: str = "", base_url: str = "",
                               model: str = "", api_key: str = "") -> LLMError:
        return provider_status_error(
            status, body=_response_body_text(response),
            headers=getattr(response, "headers", None), url=url,
            base_url=base_url, model=model,
            api_key=(api_key or self._current_api_key()))

    def _filter_chat_profiles(self, profiles, *, role: str,
                              failures: list | None = None,
                              extra_urls=None) -> tuple:
        """Drop profiles whose endpoint lacks chat capability for this purpose."""
        extra = (self._chat_extra_urls() if extra_urls is None
                 else extra_urls)
        allowed = []
        for profile in tuple(profiles or ()):
            if not getattr(profile, "configured", False):
                continue
            reason = routing.chat_capability_denial(
                profile.base_url, hot_get=hot.get, extra_chat_urls=extra,
                model=profile.model,
                purpose=getattr(profile, "purpose", "chat") or "chat",
                slot=getattr(profile, "slot", "") or profile.name,
                role=getattr(profile, "role", ""),
                task_id=getattr(profile, "task_id", ""),
                inheritance=getattr(profile, "inherited_from", "") or "",
                connection_id=getattr(profile, "connection_id", ""),
                purpose_evidence=getattr(profile, "evidence", "") or None)
            if reason:
                key = (role, routing.endpoint_key(profile.base_url),
                       profile.model, reason)
                if key not in _CAPABILITY_WARNED:
                    _CAPABILITY_WARNED.add(key)
                    logger.warning(
                        "LLM route capability rejected | role=%s | "
                        "provider=%s | model=%s | category=%s | reason=%s",
                        role, _provider_host(profile.base_url),
                        profile.model, routing.CATEGORY_UNSUPPORTED, reason)
                if failures is not None:
                    failures.append(LLMProviderAttempt(
                        channel=profile.name, model=profile.model,
                        provider=_provider_host(profile.base_url),
                        error_type="LLMUnsupportedCapabilityError",
                        error=f"category={routing.CATEGORY_UNSUPPORTED} "
                              f"reason={reason}"))
                continue
            allowed.append(profile)
        return tuple(allowed)

    def _provider_label(self, model: str) -> str:
        """Хост провайдера для trace Inspector (без URL-путей и ключей)."""
        try:
            base = (self._fallback_base_url
                    if model == self._fallback_model else self._base_url)
            return _provider_host(str(base or ""))
        except Exception:       # pragma: no cover — защитная ветка
            return ""

    def _channel_label(self, model: str) -> str:
        """Канал trace: 'fallback' только когда реально ушёл fallback-модели."""
        return "fallback" if model == self._fallback_model else "primary"

    # ── P0 SMART transport: hot-apply модели/адреса и политики транспорта ──
    def _config_source(self, key: str) -> str:
        """Источник действующего значения ключа: ``pg`` | ``settings``.

        R17-safe диагностика (без значений): ключ есть в ConfigCache → pg,
        иначе process-default/settings."""
        cache = hot.get_config_cache()
        if cache is None:
            return "settings"
        try:
            return "pg" if cache.get(key, _MISSING) is not _MISSING else "settings"
        except Exception:      # pragma: no cover — диагностика не рвёт вызов
            return "settings"

    def _refresh_chat_model(self) -> None:
        """Модель/адрес чата — из горячего конфига на входе вызова.

        ``_policy_chat_model``/``_policy_base_url`` хранят последнее
        КОНФИГ-значение (``_MISSING`` — ключа в конфиге не было), а НЕ рабочий
        атрибут: hot-apply срабатывает только при реальном изменении настроек.
        Поэтому явный constructor-level model/base (per-call каналы, Speech
        Try) уважается на первом вызове, а ручные переопределения атрибутов не
        затираются. Пустое значение конфига — не подмена (паритет).
        Двойники без полного ``__init__`` (subclass/__new__) безопасны:
        отсутствующий ``_policy_*`` трактуется как «конфиг не наблюдался» →
        первое доступное значение применяется как раньше."""
        tracked_model = getattr(self, "_policy_chat_model", _MISSING)
        config_model = hot.get("models.llm_model_name", _MISSING)
        if config_model != tracked_model:
            model = (str(config_model or "").strip()
                     if config_model is not _MISSING else "")
            if model:
                self._chat_model = model
            self._policy_chat_model = config_model
        tracked_base = getattr(self, "_policy_base_url", _MISSING)
        config_base = hot.get("models.llm_base_url", _MISSING)
        if config_base != tracked_base:
            base = (str(config_base or "").strip().rstrip("/")
                    if config_base is not _MISSING else "")
            if base:
                self._base_url = base
            self._policy_base_url = config_base

    def _refresh_transport_policy(self) -> None:
        """Политика транспорта — из горячего конфига на входе вызова.

        timeout/budget/ретраи/backoff/фоллбэк: применяется к следующему
        вызову без рестарта. Значение атрибута меняется только при реальной
        смене конфига (см. ``_policy_*``), поэтому тест-хук
        ``client.backoff_base = 0`` и ручные переопределения сохраняются.
        Никакой адаптивности per-model/provider здесь нет (отложено до p95).
        Двойники без полного ``__init__`` безопасны (getattr-дефолты)."""
        timeout = _policy_float(
            hot.get("models.llm_timeout",
                    getattr(self, "_policy_timeout",
                            getattr(self, "_timeout", settings.LLM_TIMEOUT))),
            getattr(self, "_policy_timeout",
                    getattr(self, "_timeout", settings.LLM_TIMEOUT)), 1.0)
        if timeout != getattr(self, "_policy_timeout", timeout):
            self._timeout = timeout
        self._policy_timeout = timeout
        budget = _policy_float(
            hot.get("models.llm_total_budget",
                    getattr(self, "_policy_budget",
                            getattr(self, "_budget",
                                    settings.LLM_TOTAL_BUDGET))),
            getattr(self, "_policy_budget",
                    getattr(self, "_budget", settings.LLM_TOTAL_BUDGET)), 1.0)
        if budget != getattr(self, "_policy_budget", budget):
            self._budget = budget
        self._policy_budget = budget
        retries = _policy_int(
            hot.get("models.llm_max_retries",
                    getattr(self, "_policy_max_retries",
                            getattr(self, "_max_retries",
                                    settings.LLM_MAX_RETRIES))),
            getattr(self, "_policy_max_retries",
                    getattr(self, "_max_retries", settings.LLM_MAX_RETRIES)), 0)
        if retries != getattr(self, "_policy_max_retries", retries):
            self._max_retries = retries
        self._policy_max_retries = retries
        tracked_backoff = getattr(self, "_policy_backoff_base",
                                  getattr(self, "backoff_base",
                                          settings.LLM_RETRY_BACKOFF_BASE))
        backoff = _policy_float(
            hot.get("models.llm_retry_backoff_base", tracked_backoff),
            tracked_backoff, 0.0)
        if backoff != tracked_backoff:
            self.backoff_base = backoff
        self._policy_backoff_base = backoff
        tracked_cap = getattr(self, "_policy_backoff_cap",
                              getattr(self, "_backoff_cap",
                                      settings.LLM_RETRY_BACKOFF_CAP))
        cap = _policy_float(
            hot.get("models.llm_retry_backoff_cap", tracked_cap),
            tracked_cap, 0.0)
        if cap != tracked_cap:
            self._backoff_cap = cap
        self._policy_backoff_cap = cap
        tracked_jitter = getattr(self, "_policy_jitter_max",
                                 getattr(self, "_jitter_max",
                                         settings.LLM_RETRY_JITTER_MAX))
        jitter = _policy_float(
            hot.get("models.llm_retry_jitter_max", tracked_jitter),
            tracked_jitter, 0.0)
        if jitter != tracked_jitter:
            self._jitter_max = jitter
        self._policy_jitter_max = jitter
        tracked_fb_timeout = getattr(
            self, "_policy_fallback_timeout",
            getattr(self, "_fallback_timeout",
                    settings.LLM_FALLBACK_TIMEOUT_SECONDS))
        fallback_timeout = _policy_float(
            hot.get("models.llm_fallback_timeout_seconds", tracked_fb_timeout),
            tracked_fb_timeout, 1.0)
        if fallback_timeout != tracked_fb_timeout:
            self._fallback_timeout = fallback_timeout
        self._policy_fallback_timeout = fallback_timeout
        tracked_fb_retries = getattr(
            self, "_policy_fallback_max_retries",
            getattr(self, "_fallback_max_retries",
                    settings.LLM_FALLBACK_MAX_RETRIES))
        fallback_retries = _policy_int(
            hot.get("models.llm_fallback_max_retries", tracked_fb_retries),
            tracked_fb_retries, 0)
        if fallback_retries != tracked_fb_retries:
            self._fallback_max_retries = fallback_retries
        self._policy_fallback_max_retries = fallback_retries
        # Двойники/подклассы без полного __init__: гарантируем существование
        # рабочих атрибутов (значения — из текущей политики), не перетирая
        # уже заданные ручные переопределения.
        for attr, value in (
            ("_timeout", timeout),
            ("_budget", budget),
            ("_max_retries", retries),
            ("backoff_base", backoff),
            ("_backoff_cap", cap),
            ("_jitter_max", jitter),
            ("_fallback_timeout", fallback_timeout),
            ("_fallback_max_retries", fallback_retries),
        ):
            if not hasattr(self, attr):
                setattr(self, attr, value)

    def _effective_timeout(self, *, channel: str = "chat",
                           timeout: float | None = None) -> float:
        """Действующий per-request таймаут HTTP-ответа.

        ``timeout`` (per-call override Summary supervisor и пр.) — как есть
        (без нижнего clamp: sub-second дедлайны легитимны). Иначе —
        действующее policy-значение; для ``channel='embed'`` — технический
        потолок ``_EMBED_TIMEOUT_CAP`` (60с), чтобы 180-секундный чат-таймаут
        не растягивал память."""
        if timeout is not None:
            # Per-call окно (supervised Summary) — как передано; мусор/≤0 →
            # policy (никакого clamp до 1с: sub-second дедлайны легитимны).
            try:
                explicit = float(timeout)
            except (TypeError, ValueError):
                explicit = 0.0
            if explicit > 0:
                return explicit
        # self._timeout — уже действующее значение (конфиг clamp-ится ≥1 в
        # `_refresh_transport_policy`); ручные/тестовые переопределения
        # (например 0.05с) НЕ затираются повторным clamp'ом.
        effective = _policy_float(self._timeout, settings.LLM_TIMEOUT, 0.0)
        if effective <= 0:
            effective = _policy_float(settings.LLM_TIMEOUT, 180.0, 1.0)
        if channel == "embed":
            effective = min(effective, _EMBED_TIMEOUT_CAP)
        return effective

    def _record_sent_attempts(self, sent, *, payload: dict, messages, module,
                              step, correlation_id, chat_id,
                              status: str = "error", error: str = "",
                              limit: int = 8, channel: str = "",
                              task_id: str = ""):
        """Записать ВСЕ фактические попытки вызова (ретраи не схлопываются).

        «last actual request» в Inspector = последняя запись журнала, поэтому
        неудачные попытки пишутся по порядку ДО финального результата.
        ``channel`` ограничивает выборку (fallback-провал не дублирует уже
        записанные primary-попытки).
        """
        rows = list(sent or ())
        if channel:
            rows = [r for r in rows if r[0] == channel]
        rows = rows[-max(1, int(limit)):]
        if not rows:
            self._record_sent_call(
                [], payload=payload, messages=messages, module=module,
                step=step, correlation_id=correlation_id, chat_id=chat_id,
                status=status, error=error, task_id=task_id)
            return
        for channel, body in rows:
            self._record_sent_call(
                [(channel, body)], payload=payload, messages=messages,
                module=module, step=step, correlation_id=correlation_id,
                chat_id=chat_id, status=status, error=error, task_id=task_id)

    def _note_runtime_route(self, *, reserve: bool, model: str = "",
                            provider: str = "", primary_model: str = "",
                            primary_provider: str = "",
                            reserve_model: str = "",
                            reserve_provider: str = "",
                            reason_category: str = "", reason_exc=None,
                            retry_after_seconds=None,
                            source: str = "runtime_call") -> None:
        """Зафиксировать фактический маршрут последнего рабочего вызова (§7).

        R17-safe: только хосты/идентификаторы моделей, категория ошибки и
        нормализованное пользовательское сообщение. Наблюдаемость не должна
        влиять на вызов модели — ошибки проглатываются.
        """
        try:
            from services import provider_routing as _routing
            cat = str(reason_category or "")
            if not cat and reason_exc is not None:
                cat = str(getattr(reason_exc, "error_category", "") or "")
            if not cat and reserve and reason_exc is not None:
                cat = _routing.CATEGORY_UNKNOWN
            retry_after = retry_after_seconds
            if retry_after is None and reason_exc is not None:
                retry_after = getattr(reason_exc, "retry_after_seconds", None)
            message = ""
            if reserve and cat:
                message = _routing.provider_user_message(
                    cat, retry_after_seconds=retry_after)
            _routing.record_runtime_route(
                active="reserve" if reserve else "primary",
                model=model or (self._fallback_model if reserve
                                else self._chat_model),
                provider=provider or _provider_host(
                    self._fallback_base_url if reserve else self._base_url),
                primary_model=primary_model or self._chat_model,
                primary_provider=primary_provider or _provider_host(
                    self._base_url),
                reserve_model=reserve_model or self._fallback_model,
                reserve_provider=reserve_provider or _provider_host(
                    self._fallback_base_url),
                reason_category=cat if reserve else "",
                reason_message=message if reserve else "",
                source=source)
        except Exception:       # pragma: no cover - наблюдаемость fail-open
            pass

    def _record_sent_call(self, sent, *, payload: dict, messages, module,
                          step, correlation_id, chat_id, status: str = "ok",
                          error: str = "", task_id: str = ""):
        """INS-EXACT/INS-TRACE: журнал = ПОСЛЕДНЕЕ фактически отправленное тело.

        ``sent`` заполняют точки отправки (`_post_with_key` — primary,
        `_post_fallback` — тело с подменённой model). Поэтому checksum и
        сообщения в журнале совпадают с HTTP-телом даже при fallback, а не
        описывают payload до адаптера/подмены модели.
        """
        channel, body = ("primary", payload)
        if sent:
            channel, body = sent[-1]
        try:
            body_messages = body.get("messages") or messages
            model = str(body.get("model") or self._chat_model)
        except Exception:       # pragma: no cover — защитная ветка
            body_messages, model = messages, self._chat_model
        _record_provider_call(
            payload=body, messages=body_messages, model=model,
            provider=self._provider_label(model), module=module, step=step,
            correlation_id=correlation_id, chat_id=chat_id,
            channel=channel, status=status, error=error, task_id=task_id)

    def _current_embed_api_key(self) -> str:
        """OD-1 (раунд 10.12): ключ primary-эмбеддингов из горячего конфига
        (keys.embedding_api_key). Пусто → keys.llm_api_key (обратная
        совместимость). R17: значение ключа не логируется."""
        return (hot.get("keys.embedding_api_key", self._embed_api_key)
                or self._current_api_key() or "")

    @property
    def _embed_fallback_profiles(self) -> list[dict]:
        base, model, key1, key2 = self._embed_fallback_defaults
        primary_model = (hot.get("models.embedding_model_name",
                                 self._embed_model) or self._embed_model)
        targets = routing.embedding_fallback_targets(
            legacy_base=base, legacy_model=model, primary_model=primary_model)
        keys = {
            "fallback_1": str(hot.get(
                "keys.embedding_fallback_api_key", key1) or "").strip(),
            "fallback_2": str(hot.get(
                "keys.embedding_fallback_api_key_2", key2) or "").strip(),
        }
        return [{"alias": alias, "base_url": target.base_url,
                 "model": target.model, "key": keys[alias]}
                for alias, target in targets.items()
                if target.base_url and keys[alias]]

    @property
    def _embed_fallback_active(self) -> bool:
        return bool(self._embed_fallback_profiles)

    @property
    def _embed_fallback_api_keys(self) -> list[str]:
        return [profile["key"] for profile in self._embed_fallback_profiles]

    async def _resolve_api_key_and_source(self, chat_id: int | None = None, *,
                                          base_url: str | None = None
                                          ) -> tuple[str, str]:
        """ФИКС R6 (F-7 §5.2): (key, source) РЕЗОЛВ НА ВЫЗОВ — без записи
        в self-атрибуты (гонка параллельных чатов перекручивала
        _byok_chat_id и ложно учитывала usage другому чату).

        1) chat_keys[chat_id]['keys.llm_api_key'] → свой ключ (бюджет не
           тратится; source 'chat');
        2) elif not chat_params['keys']['allow_global'] (default True) →
           NoApiKeyForChat (source 'forbidden');
        3) elif budget_exceeded(chat_id) → повторная проверка СВОЕГО ключа
           (F-15 §3.2: фоллбэк, покрывает гонку/персист — ключ добавлен
           между шагом 1 и 3; бюджет НЕ тратится); найден → source 'chat';
           нет → NoApiKeyForChat (source 'budget', details-снапшот);
        4) иначе глобальный hot.get (source 'global' + счётчик на конце
           вызова).
        Без собственного ключа/с запретом/с исчерпанием → NoApiKeyForChat
        (sandbox-путь F-7: бот отвечает content.no_key_reply, LLM не
        вызывается). Fail-open: PG/кэш недоступен → глобальный ключ (source
        'global'), бот жив (§1.2-4)."""
        if chat_id is None:
            return self._current_api_key(), "global"
        try:
            from services import chat_params, chat_usage, chat_keys
            recipient = base_url if base_url is not None else self._base_url
            own = await chat_keys.get_chat_key(
                self._pg(), chat_id, "keys.llm_api_key", base_url=recipient)
            if own:
                return own, "chat"
            root = await chat_params.get_all_chat_params(chat_id)
            allow_global = bool((root.get("keys") or {}).get("allow_global",
                                                             True))
            if not allow_global:
                raise NoApiKeyForChat(chat_id, "forbidden",
                                      details={"resolve_path": "forbidden",
                                               "allow_global": False})
            # F2 (ADR-1019-2 D4): единый снимок — и решение, и details (один
            # резолв лимитов + одно чтение usage; без двойного PG-раундтрипа и
            # TOCTOU — D-5 ревью Батча B).
            snapshot = await chat_usage.budget_snapshot(self._pg(), chat_id)
            if snapshot["exceeded"]:
                # F-15 (§3.2): BYOK-фоллбэк — дешёвый re-read своего ключа
                # (гонка/персист); строгий порядок: свой → глобал-бюджет →
                # свой-фоллбэк → sandbox.
                fallback_own = await chat_keys.get_chat_key(
                    self._pg(), chat_id, "keys.llm_api_key", base_url=recipient)
                if fallback_own:
                    return fallback_own, "chat"
                # F2 (ADR-1019-2 D4): details — из того же снимка (добавлены
                # exceeded_metric/unlimited/forbidden/source; R17-safe).
                details = {
                    "resolve_path": "budget",
                    "allow_global": bool(allow_global),
                    **snapshot,
                }
                raise NoApiKeyForChat(chat_id, "budget", details=details)
            return self._current_api_key(), "global"
        except chat_keys.RecipientChanged as exc:
            raise NoApiKeyForChat(chat_id, 'recipient_changed') from exc
        except NoApiKeyForChat:
            raise
        except Exception as exc:
            if not isinstance(exc, _byok_infrastructure_error_types()):
                raise
            # Реальная недоступность PG/кэша (сеть/таймаут/хранилище) —
            # обоснованный fail-open §1.2-4. Ошибки контракта/типа и прочие
            # дефекты кода не превращаются в разрешение глобального ключа.
            logger.warning(
                "[llm_client] BYOK-резолв недоступен — fail-open global | "
                "chat=%s", chat_id, exc_info=True)
            return self._current_api_key(), "global"

    async def _resolve_api_key(self, chat_id: int | None = None) -> str:
        """Легаси-обёртка (совместимость API): ключ + запись источника в
        _byok_source/_byok_chat_id (для диагностики/тестов). Горячий путь —
        использовать _resolve_api_key_and_source (фикс R6)."""
        key, source = await self._resolve_api_key_and_source(chat_id)
        self._byok_source = source
        self._byok_chat_id = chat_id
        return key

    def _pg(self):
        """PgDatabase из runtime-кэша (для BYOK/бюджета); None при его нет."""
        cache = hot.get_config_cache()
        if cache is None:
            return None
        return getattr(cache, "pg", None)

    async def _record_global_usage(self, chat_id: int | None,
                                   text: str | None,
                                   source: str = "global") -> None:
        """Счётчик бюджета глобального ключа на КОНЦЕ вызова (источник
        'global'): 1 вызов + токены (оценка len/4, приблизительность —
        README F-7 §5.2). Свой ключ чата бюджет НЕ тратит. ФИКС R6:
        source передаётся per-call (не читается из self — гонка)."""
        if chat_id is None or source != "global":
            return
        try:
            from services import chat_usage
            await chat_usage.report_call(
                self._pg(), chat_id,
                chat_usage.estimate_tokens(text))
        except Exception:
            logger.warning(
                "[llm_client] usage counters failed — fail-open | chat=%s",
                chat_id, exc_info=True)

    def _current_fallback_key(self) -> str:
        return hot.get("keys.llm_fallback_api_key",
                       self._fallback_api_key) or ""

    async def _record_analytics(
        self, usage, messages, content, *, source: str,
        module: str | None, step: str | None,
        correlation_id: str | None, chat_id: int | None,
        model: str | None = None, tool_name: str = "",
    ) -> None:
        """F7 (ADR-1023-7): запись обогащённого usage-события в PG.

        Аналитика **аддитивна** и fail-open: ошибка/нет PG/флаг OFF → только
        WARNING (или no-op), бюджетный учёт (`_record_global_usage`) не
        затрагивается. Реальные токены — из `usage` ответа; при отсутствии —
        честная оценка + `tokens_estimated=true`. R17: только числа/коды."""
        try:
            from services import usage_events
            in_tokens, out_tokens, estimated = \
                usage_events.resolve_token_counts(usage, messages, content)
            await usage_events.record(
                self._pg(),
                module=module or "llm",
                step=step or "single",
                correlation_id=correlation_id,
                # BYOK-ключ чата (source='chat') в аналитике = 'byok'.
                source=("byok" if source == "chat" else source),
                chat_id=chat_id,
                model=model or self._chat_model,
                tool_name=tool_name,
                input_tokens=in_tokens,
                output_tokens=out_tokens,
                tokens_estimated=estimated,
            )
        except Exception:
            logger.warning(
                "[llm_client] analytics record failed — fail-open | module=%s",
                module, exc_info=True)

    async def _record_embedding_analytics(self, data, texts, *,
                                          model: str | None = None) -> None:
        """MCA-11 (ADR-1028-13 D4): usage-событие embeddings (fail-open).

        K3 `MCA_COST_ACCOUNTING_ENABLED` гейтит только эту НОВУЮ точку записи;
        source='embedding'. Токены — из usage ответа, иначе честная оценка
        (`tokens_estimated=true`); цена через `llm_pricing` (нет цены →
        `price_known=false`, unknown ≠ 0). R17: только числа/коды."""
        try:
            from services import usage_events
            if not usage_events.cost_accounting_enabled():
                return
            usage = data.get("usage") if isinstance(data, dict) else None
            messages = [{"content": str(t or "")} for t in (texts or [])]
            in_tokens, _out_tokens, estimated = \
                usage_events.resolve_token_counts(usage, messages, "")
            await usage_events.record(
                self._pg(),
                module="embedding",
                step="embed",
                correlation_id=None,
                source="embedding",
                chat_id=None,
                model=model or self._embed_model,
                input_tokens=in_tokens,
                output_tokens=0,
                tokens_estimated=estimated,
            )
        except Exception:
            logger.warning(
                "[llm_client] embedding analytics record failed — fail-open",
                exc_info=True)

    # ── pooled client factories (called under the pool lock) ───────────────
    def _new_chat_client(self, key: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout, connect=10.0),
            headers={"Authorization": f"Bearer {key}"},
        )

    def _new_embed_client(self, key: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(self._effective_timeout(channel="embed"),
                                  connect=10.0),
            headers={"Authorization": f"Bearer {key}"},
        )

    def _new_fallback_client(self, key: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(self._fallback_timeout, connect=10.0),
            headers={"Authorization": f"Bearer {key}"},
        )

    def _new_embed_fallback_client(self) -> httpx.AsyncClient:
        # Shared unauthenticated client: the cascade key is a per-request
        # Authorization header, so headers never leak between cascade keys.
        return httpx.AsyncClient(
            timeout=httpx.Timeout(self._embed_fallback_timeout, connect=10.0),
        )

    # ── compatibility views (old single-client attributes) ─────────────────
    @property
    def _client(self) -> httpx.AsyncClient | None:
        return self._chat_pool.current_client

    @property
    def _client_key(self) -> str | None:
        return self._chat_pool.current_key

    @property
    def _embed_client(self) -> httpx.AsyncClient | None:
        return self._embed_pool.current_client

    @property
    def _embed_client_key(self) -> str | None:
        return self._embed_pool.current_key

    @property
    def _fallback_client(self) -> httpx.AsyncClient | None:
        return self._fallback_pool.current_client

    @property
    def _fallback_key(self) -> str | None:
        return self._fallback_pool.current_key

    @property
    def _embed_fallback_client(self) -> httpx.AsyncClient | None:
        return self._embed_fallback_pool.current_client

    def _client_accessor_is_overridden(self, name: str) -> bool:
        """True when a call site/Test double replaced a legacy accessor.

        Existing tests and a few narrow adapters monkeypatch
        ``_get_client``/``_get_fallback_client`` directly; those seams keep
        working (without pooling) while normal instances use the pools.
        """
        bound = getattr(self, name, None)
        if bound is None:
            return False
        base = getattr(LLMClient, name, None)
        func = getattr(bound, "__func__", None)
        if func is None:
            return True                 # instance-level lambda/fake
        return func is not base

    def _get_client(self, key: str | None = None) -> httpx.AsyncClient:
        """Legacy synchronous accessor (tests/older callers).

        Production transport acquires a reference-counted entry through
        ``_chat_pool.acquire``; this compatibility path never returns a
        client that is already closed.
        """
        if key is None:
            key = self._current_api_key()
        return self._chat_pool.get_sync(key)

    def _get_embed_client(self, key: str | None = None) -> httpx.AsyncClient:
        if key is None:
            key = self._current_embed_api_key()
        return self._embed_pool.get_sync(key)

    def _get_fallback_client(self) -> httpx.AsyncClient:
        return self._fallback_pool.get_sync(self._current_fallback_key())

    def _get_embed_fallback_client(self) -> httpx.AsyncClient:
        return self._embed_fallback_pool.get_sync("")

    async def close(self) -> None:
        """Drain and close every pooled client (chat/embed/fallback).

        Busy clients are closed by their last release; this waits for that
        drain instead of pulling a client from under an in-flight request.
        """
        await asyncio.gather(
            self._chat_pool.close(),
            self._embed_pool.close(),
            self._fallback_pool.close(),
            self._embed_fallback_pool.close(),
            return_exceptions=True,
        )

    def _sleep_seconds(
        self,
        attempt: int,
        status: int | None = None,
        headers: httpx.Headers | None = None,
        *,
        base: float | None = None,
        cap: float | None = None,
        jitter: float | None = None,
    ) -> float:
        """Epic 47 (56.3): сон перед retry.

        Retry-After (429/5xx, парсится как float, ≥0) приоритетнее обычного
        backoff; значение капится LLM_RETRY_BACKOFF_CAP. Кривой/отрицательный
        header либо статус ≠ 429/5xx → обычный backoff
        `min(BASE*2**attempt, CAP) + U(0, JITTER)`. backoff_base == 0 → сон 0.

        P0 SMART transport: ``base``/``cap``/``jitter`` — снимок политики
        ОДНОГО вызова (``_post`` берёт его на входе), чтобы hot-apply
        посреди in-flight запроса не менял ритм текущей попытки."""
        base_value = self.backoff_base if base is None else base
        cap_value = self._backoff_cap if cap is None else cap
        jitter_value = self._jitter_max if jitter is None else jitter
        if base_value == 0:
            return 0.0
        if status is not None and (status == 429 or 500 <= status < 600):
            header_seconds = routing.parse_retry_after(headers)
            if header_seconds is not None:
                return min(header_seconds, cap_value)
        base_sleep = min(base_value * (2 ** attempt), cap_value)
        return base_sleep + random.uniform(0, jitter_value)

    async def _post(self, path: str, payload: dict,
                    api_key: str | None = None,
                    base_url: str | None = None,
                    channel: str = "chat",
                    budget: float | None = None,
                    max_retries: int | None = None,
                    retry_statuses: tuple[int, ...] | None = None,
                    timeout: float | None = None,
                    budget_reason_label: str | None = None,
                    sent: list | None = None,
                    module: str | None = None,
                    step: str | None = None,
                    transport_stats: dict | None = None) -> httpx.Response:
        """P0-C transport entry: capability validation + shared route circuit.

        Chat requests to an endpoint configured for embeddings are rejected
        before any HTTP call (no hardcoded host/model). Chat route/account
        failures open a shared circuit so other roles fail fast and a single
        controlled half-open probe recovers after cooldown. Embedding traffic
        keeps the existing control-plane circuit and is not blocked by chat.
        """
        purpose = "embed" if channel == "embed" else "chat"
        base = (base_url or self._base_url).rstrip("/")
        model = str(payload.get("model") or self._chat_model) \
            if isinstance(payload, dict) else str(self._chat_model)
        if purpose == "chat":
            reason = self._chat_capability_denied(
                base, model=model, purpose=purpose)
            if reason:
                _LLM_STATS["route_capability_skips"] += 1
                warn_key = ("post", routing.endpoint_key(base), model, reason)
                if warn_key not in _CAPABILITY_WARNED:
                    _CAPABILITY_WARNED.add(warn_key)
                    logger.warning(
                        "LLM route capability rejected | provider=%s | model=%s "
                        "| channel=%s | module=%s | step=%s | category=%s | "
                        "reason=%s",
                        _provider_host(base), model, channel, module or "-",
                        step or "-", routing.CATEGORY_UNSUPPORTED, reason)
                err = LLMUnsupportedCapabilityError(
                    f"LLM endpoint is not chat-capable: {reason} | "
                    f"provider={_provider_host(base)} | model={model}")
                err.error_category = routing.CATEGORY_UNSUPPORTED
                err.error_code = reason
                err.model = model
                raise err
        registry = getattr(self, "_route_circuits", None)
        if registry is None:
            registry = self._route_circuits = routing.RouteCircuitRegistry()
        lease = None
        if purpose == "chat":
            priority = routing.request_priority(module, step)
            decision, lease = registry.acquire(
                base_url=base, model=model, api_key=api_key,
                purpose=purpose, priority=priority)
            if not decision.allowed:
                _LLM_STATS["route_circuit_skips"] += 1
                if decision.reason == routing.CATEGORY_PRIORITY_DEFERRED:
                    logger.info(
                        "LLM background call deferred for interactive priority "
                        "| provider=%s | model=%s | module=%s | step=%s | "
                        "category=%s",
                        _provider_host(base), model, module or "-",
                        step or "-", routing.CATEGORY_PRIORITY_DEFERRED)
                    err = LLMBackgroundDeferredError(
                        "LLM background call deferred for interactive priority: "
                        f"provider={_provider_host(base)} | model={model}")
                    err.error_category = routing.CATEGORY_PRIORITY_DEFERRED
                    raise err
                retry_after = float(decision.retry_after_seconds or 0.0)
                if isinstance(decision.last_exception, LLMError):
                    err = _clone_llm_error(
                        decision.last_exception, circuit_open=True,
                        retry_after=retry_after)
                else:
                    err = LLMCircuitOpenError(
                        "LLM route circuit open | "
                        f"category={decision.last_category or 'unknown'} | "
                        f"provider={_provider_host(base)} | model={model} | "
                        f"retry_after={retry_after:.1f}s")
                    err.error_category = (decision.last_category
                                          or routing.CATEGORY_CIRCUIT_OPEN)
                err.circuit_open = True
                err.retry_after_seconds = retry_after
                logger.warning(
                    "LLM route circuit skip | provider=%s | model=%s | "
                    "channel=%s | module=%s | step=%s | category=%s | "
                    "last_category=%s | error_code=%s | retry_after=%.1fs | "
                    "circuit=open",
                    _provider_host(base), model, channel, module or "-",
                    step or "-", routing.CATEGORY_CIRCUIT_OPEN,
                    decision.last_category or "-",
                    decision.last_error_code or "-", retry_after)
                raise err
        def _retry_observer(*, category, error, retry_after_seconds=None,
                            account_wide=False, error_code=""):
            if lease is not None and not lease.closed:
                lease.observe_transient(
                    category=category, error=error,
                    retry_after_seconds=retry_after_seconds,
                    account_wide=account_wide, error_code=error_code)

        try:
            response = await self._post_transport(
                path, payload, api_key=api_key, base_url=base_url,
                channel=channel, budget=budget, max_retries=max_retries,
                retry_statuses=retry_statuses, timeout=timeout,
                budget_reason_label=budget_reason_label, sent=sent,
                module=module, step=step,
                retry_observer=_retry_observer if lease is not None else None,
                transport_stats=transport_stats)
        except BaseException as exc:
            if lease is not None:
                if isinstance(exc, LLMError):
                    category = str(getattr(
                        exc, "error_category", "") or
                        routing.CATEGORY_UNKNOWN)
                    recordable = {
                        routing.CATEGORY_INSUFFICIENT_BALANCE,
                        routing.CATEGORY_INSUFFICIENT_QUOTA,
                        routing.CATEGORY_QUOTA,
                        routing.CATEGORY_AUTH,
                        routing.CATEGORY_RATE_LIMIT,
                        routing.CATEGORY_SERVER_ERROR,
                        routing.CATEGORY_TIMEOUT,
                        routing.CATEGORY_TRANSPORT,
                        routing.CATEGORY_CONFIG_DEFECT,
                        routing.CATEGORY_UNKNOWN,
                    }
                    if category in recordable:
                        account_wide = bool(getattr(
                            exc, "provider_account_wide", False)) or (
                            category in (
                                routing.CATEGORY_INSUFFICIENT_BALANCE,
                                routing.CATEGORY_INSUFFICIENT_QUOTA,
                                routing.CATEGORY_QUOTA,
                                routing.CATEGORY_AUTH))
                        lease.failure(
                            category=category, error=exc,
                            retry_after_seconds=getattr(
                                exc, "retry_after_seconds", None),
                            account_wide=account_wide,
                            error_code=str(getattr(exc, "error_code", "") or ""))
                    else:
                        lease.release()
                else:
                    lease.release()
            raise
        else:
            if lease is not None:
                lease.success()
            return response

    async def _post_transport(self, path: str, payload: dict,
                              api_key: str | None = None,
                              base_url: str | None = None,
                              channel: str = "chat",
                              budget: float | None = None,
                              max_retries: int | None = None,
                              retry_statuses: tuple[int, ...] | None = None,
                              timeout: float | None = None,
                              budget_reason_label: str | None = None,
                              sent: list | None = None,
                              module: str | None = None,
                              step: str | None = None,
                              retry_observer=None,
                              transport_stats: dict | None = None
                              ) -> httpx.Response:
        """POST with retry on all transient errors; auth errors raised immediately.

        Единственный владелец LLM-ретраев (56.4, D187). Жёсткий дедлайн всей
        _post — asyncio.timeout(LLM_TOTAL_BUDGET) (56.4).
        Раунд 10 (F-7 §5.2): api_key — BYOK-результат резолва (None →
        глобальный слой).
        Раунд 10.12 (ADR-1012-1 D1): base_url — per-call override (embed-путь
        ходит на `_embed_base_url`, chat — на `_base_url`).
        Раунд 10.24 (F1, ADR-1024-6 D1): `budget`/`max_retries` — опциональные
        per-call override для фонового канала. ``None`` → ровно прежнее
        поведение (self._budget/self._max_retries), не смещая других
        потребителей (байт-в-байт).
        ASAP-4 (spec §1 A.2, ADR-1028-7 D1.2): ``retry_statuses`` — allowlist
        нижнеуровневых статус-ретраев. ``None`` (default) → бит-в-бит прежнее
        поведение (ретраятся 408/425/429/5xx); кортеж → ретраится ТОЛЬКО
        явно перечисленное, остальное уходит наверх немедленно (``()`` → ни
        одного статус-ретрая: 429/5xx отдаются наверх сразу — quota-retry
        исключительно EmbeddingExecutor, нижнему слою остаётся только
        transport retry, который от параметра не зависит).
        Fix H-ASAP4-1 (review round 1): прежняя blocklist-семантика
        (``status in retry_statuses`` = «не ретраить») при ``()`` была
        всегда-ложной → 429 уходил в legacy-ветку и ретраился (2 HTTP-вызова
        на вызов адаптера, первый ретрай спал min(Retry-After, cap) —
        анти-паттерн §9/Q4).

        ASAP 4.1 волна 4 (spec §4 D.1/D.5, ADR-1028-8 D5; scope = Summary
        только): ``timeout`` — per-request transport-окно (None → прежний
        клиентский timeout, байт-в-бит); ``budget_reason_label`` — метка
        supervised-канала: при ``"summary_supervised"`` две time-budget
        точки эмиссии ниже переименованы (§30 ТЗ: ``total_budget_exceeded``
        → ``execution_deadline_exceeded`` (fuse-ветка) / ``budget_exhausted``
        → ``retry_time_budget_exhausted`` (исчерпание попыток по времени)).
        Для всех остальных потребителей (None) — прежние строки байт-в-бит.

        P0 SMART transport (2.58.206): на входе вызова политика обновляется
        из горячего конфига и СНИМАЕТСЯ в локалы (in-flight изменения не
        влияют на текущую попытку). Per-request `httpx.Timeout` передаётся
        ВСЕГДА: `timeout` (если задан) либо действующий `LLM_TIMEOUT`
        (для channel='embed' — min(…, 60с)). Клиент берётся из per-key pool
        под блокировкой; транспортный сбой/закрытый клиент ретраится на
        СВЕЖЕМ клиенте, а смена ключа другим вызовом не закрывает текущий.
        `module`/`step` — только R17-safe поля логов.
        """
        # SYS-MODEL-LATENCY-OBSERVABILITY-01: канонические фазы вызова.
        call_started_lat = _latency_clock()
        local_stats = _new_transport_stats()
        # P0 SMART transport: hot-apply политики на входе вызова + СНИМОК
        # значений. Всё, что ниже, читает локалы — изменение настроек
        # посреди in-flight запроса не меняет текущую попытку.
        self._refresh_transport_policy()
        # HOTFIX 2.58.289: acquire a reference-counted client from the
        # channel pool for THIS credential.  Another coroutine switching to a
        # different key can no longer close the client this call will retry
        # with; retirement happens only after the last reference is released.
        if channel == "embed":
            key = (api_key if api_key is not None
                   else self._current_embed_api_key())
            pool = (None if self._client_accessor_is_overridden(
                "_get_embed_client") else getattr(self, "_embed_pool", None))
        else:
            key = (api_key if api_key is not None
                   else self._current_api_key())
            pool = (None if self._client_accessor_is_overridden(
                "_get_client") else getattr(self, "_chat_pool", None))
        entry = None
        if pool is not None:
            entry = await pool.acquire(key)
            client = entry.client
        else:                      # legacy/test subclass without pools
            client = (self._get_embed_client(api_key)
                      if channel == "embed" else self._get_client(api_key))
        entry_broken = False
        base = (base_url or self._base_url).rstrip("/")
        url = f"{base}{path}"
        request_len = len(str(payload))
        model = str(payload.get("model") or self._chat_model) \
            if isinstance(payload, dict) else str(self._chat_model)
        tools_count = len(payload.get("tools") or []) \
            if isinstance(payload, dict) else 0
        effective_timeout = self._effective_timeout(channel=channel,
                                                    timeout=timeout)
        timeout_source = self._config_source("models.llm_timeout")
        budget_source = self._config_source("models.llm_total_budget")
        # Кэшированный httpx-клиент НЕ пересоздаётся: окно — per-request.
        post_kwargs: dict = {
            "timeout": httpx.Timeout(effective_timeout, connect=10.0),
        }
        # F1: per-call override (None = снимок политики этого вызова).
        # Явный per-call бюджет НЕ clamp-ится до 1с: sub-second дедлайны
        # supervised-канала легитимны (паритет байт-в-бит).
        if budget is None:
            # self._budget уже действующее (конфиг clamp-ится ≥1 при refresh);
            # ручные/тестовые переопределения (0.05с) сохраняются.
            call_budget = _policy_float(self._budget,
                                        settings.LLM_TOTAL_BUDGET, 0.0)
            if call_budget <= 0:
                call_budget = _policy_float(settings.LLM_TOTAL_BUDGET, 360.0,
                                            1.0)
        else:
            call_budget = _policy_float(budget, self._budget, 0.0)
        call_retries = _policy_int(
            self._max_retries if max_retries is None else max_retries,
            self._max_retries, 0)
        snapshot_backoff = self.backoff_base
        snapshot_cap = self._backoff_cap
        snapshot_jitter = self._jitter_max
        total_attempts = call_retries + 1
        # R17-safe контекст диаг-логов: провайдер-хост, модель, канал, шаг и
        # действующие лимиты. Промптов/ключей/тел здесь нет.
        log_ctx = (
            f"provider={_provider_host(base)} | model={model} | "
            f"channel={channel} | module={module or '-'} | "
            f"step={step or '-'} | effective_timeout={effective_timeout:.1f} | "
            f"effective_budget={call_budget:.1f} | "
            f"timeout_source={timeout_source} | budget_source={budget_source} | "
            f"request_chars={request_len} | tools_count={tools_count} | "
            f"streaming=False"
        )
        # ASAP-4 / H-ASAP4-1: allowlist статус-ретраев (см. docstring).
        if retry_statuses is None:

            def _retryable(status: int) -> bool:
                # Бит-в-бит прежний сет нижнеуровневых ретраев.
                return status in (408, 425, 429) or 500 <= status < 600
        else:
            _allowed = frozenset(retry_statuses)

            def _retryable(status: int) -> bool:
                # Ретраится ТОЛЬКО явно перечисленное; остальные статусы —
                # наверх немедленно (() → ни одного статус-ретрая).
                return status in _allowed
        started_total = time.monotonic()
        budget_exceeded = False
        _LLM_STATS["requests"] += 1
        try:
            async with asyncio.timeout(call_budget):
                for attempt in range(total_attempts):
                    if attempt > 0 and (time.monotonic() - started_total) >= call_budget:
                        budget_exceeded = True
                        break                   # попытка не стартует (56.4)
                    started = time.monotonic()
                    attempt_started_lat = _latency_clock()
                    if local_stats.get("queue_ms") is None:
                        local_stats["queue_ms"] = max(
                            0.0, (attempt_started_lat - call_started_lat)
                            * 1000.0)
                    try:
                        # INS-TRACE: каждая фактическая HTTP-попытка — в
                        # per-call список (ретраи не схлопываются в одну).
                        if sent is not None:
                            sent.append(("primary", payload))
                        # Окно ответа провайдера (`LLM_TIMEOUT` / per-call
                        # supervised deadline) — предел ВСЕГО HTTP-ответа, а
                        # не только паузы между чтениями: медленно
                        # «капающий» chunked-ответ больше не растягивает
                        # один request за пределы настроенного окна.
                        try:
                            async with asyncio.timeout(effective_timeout):
                                response = await client.post(
                                    url, json=payload, **post_kwargs)
                        except TimeoutError:
                            raise httpx.ReadTimeout(
                                "LLM response window exceeded "
                                f"({effective_timeout:.1f}s)"
                            ) from None
                    except (httpx.TransportError, RuntimeError) as exc:
                        # Transport failures and the httpx "client has been
                        # closed" RuntimeError are retryable on a FRESH client.
                        # The old retry reused the same (possibly retired)
                        # client; after a concurrent key switch it was already
                        # closed and every retry raised RuntimeError instead
                        # of reaching the provider.
                        closed_client = _is_closed_client_error(exc)
                        if not closed_client and not isinstance(
                                exc, httpx.TransportError):
                            raise
                        # Для transport-ошибки замеряем длительность попытки
                        # тем же каноническим таймером (R17-safe число).
                        transport_elapsed_ms = max(
                            0.0, (_latency_clock() - attempt_started_lat)
                            * 1000.0)
                        _record_transport_duration(
                            local_stats, elapsed_ms=transport_elapsed_ms)
                        if attempt < call_retries:
                            sleep = self._sleep_seconds(
                                attempt, base=snapshot_backoff,
                                cap=snapshot_cap, jitter=snapshot_jitter)
                            _record_retry_sleep(local_stats, sleep)
                            logger.warning(
                                "LLM request retry | url=%s | attempt=%d/%d | "
                                "sleep=%.1fs | reason=%s | category=%s",
                                url, attempt + 1, total_attempts, sleep,
                                f"{type(exc).__name__}: {exc}",
                                (routing.CATEGORY_TIMEOUT
                                 if isinstance(exc, httpx.TimeoutException)
                                 else routing.CATEGORY_TRANSPORT),
                            )
                            if retry_observer is not None:
                                try:
                                    retry_observer(
                                        category=(routing.CATEGORY_TIMEOUT
                                                  if isinstance(
                                                      exc,
                                                      httpx.TimeoutException)
                                                  else routing.CATEGORY_TRANSPORT),
                                        error=LLMTimeoutError(
                                            f"LLM timeout: {url}")
                                        if isinstance(exc, httpx.TimeoutException)
                                        else LLMTransportError(
                                            f"LLM transport error: {exc}: {url}"),
                                        account_wide=False)
                                except Exception:
                                    pass
                            # Retire the failed client and continue on a
                            # newly acquired one (never reuse a closed or
                            # transport-broken client).
                            if pool is not None:
                                await pool.release(entry, broken=True)
                                entry = None
                                entry = await pool.acquire(key)
                                client = entry.client
                            else:
                                client = (self._get_embed_client(api_key)
                                          if channel == "embed"
                                          else self._get_client(api_key))
                            await asyncio.sleep(sleep)
                            continue
                        entry_broken = True
                        if isinstance(exc, httpx.TimeoutException):
                            # T-2500 (ADR-1025-7 D4): R17-safe причина
                            # (класс: ReadTimeout/ConnectTimeout/…) + провайдер.
                            _LLM_STATS["timeouts"] += 1
                            if isinstance(exc, httpx.ReadTimeout):
                                _LLM_STATS["read_timeouts"] += 1
                            logger.error(
                                "LLM timeout | url=%s | attempt=%d/%d | "
                                "elapsed_ms=%.0f | reason=%s | cause_class=%s | "
                                "request_ms=%.0f | retries=%d | %s",
                                url, attempt + 1, total_attempts,
                                transport_elapsed_ms,
                                type(exc).__name__, type(exc).__name__,
                                transport_elapsed_ms,
                                int(local_stats.get("retries") or 0), log_ctx)
                            err_to = LLMTimeoutError(
                                f"LLM request timed out after {total_attempts} attempts: {url}",
                                cause_class=type(exc).__name__,
                            )
                            err_to.retryable = True
                            raise err_to from exc
                        err_tr = LLMTransportError(
                            f"LLM transport error after {total_attempts} attempts: {exc}: {url}",
                            cause_class=type(exc).__name__,
                        )
                        err_tr.retryable = True
                        raise err_tr from exc
                    except httpx.HTTPError as exc:
                        # Не-транспортное (InvalidURL и пр.) → мгновенно
                        raise LLMError(f"LLM HTTP client error: {exc}") from exc

                    status = response.status_code
                    latency_ms = (time.monotonic() - started) * 1000.0
                    # Фактическая длительность HTTP-попытки для метрик — по
                    # каноническому таймеру (не зависит от подмены time в
                    # тестах бюджета).
                    attempt_elapsed_ms = max(
                        0.0, (_latency_clock() - attempt_started_lat)
                        * 1000.0)
                    _record_transport_duration(
                        local_stats, elapsed_ms=attempt_elapsed_ms)
                    # Epic 85 (84.11.2): замер латентности для /api/status
                    status_service.record_llm(
                        "deepseek", latency_ms,
                        None if status < 500 else f"status={status}")
                    if _retryable(status) and attempt < call_retries:
                        # Статус разрешён allowlist'ом (или legacy-сетом при
                        # None) и бюджет ретраев не исчерпан → нижнеуровневый
                        # ретрай (Retry-After приоритетнее backoff — 56.3).
                        sleep = self._sleep_seconds(
                            attempt, status, response.headers,
                            base=snapshot_backoff, cap=snapshot_cap,
                            jitter=snapshot_jitter)
                        _record_retry_sleep(local_stats, sleep)
                        obs_info = routing.classify_provider_error(
                            status, body=_response_body_text(response))
                        obs_ra = routing.parse_retry_after(
                            response.headers,
                            max_seconds=routing.ROUTE_CFG_RETRY_AFTER_MAX)
                        logger.warning(
                            "LLM request retry | url=%s | attempt=%d/%d | "
                            "sleep=%.1fs | reason=%s | category=%s | "
                            "retry_after=%s",
                            url, attempt + 1, total_attempts, sleep,
                            f"status={status}", obs_info.category,
                            obs_ra if obs_ra is not None else "-",
                        )
                        if retry_observer is not None:
                            try:
                                obs_err = (LLMRateLimitError(
                                    f"LLM rate limited (429): {url}")
                                    if status == 429 else LLMServerError(
                                        f"LLM server error {status}: {url}"))
                                obs_err.status = status
                                obs_err.error_category = obs_info.category
                                obs_err.error_code = obs_info.error_code
                                obs_err.retry_after_seconds = obs_ra
                                retry_observer(
                                    category=obs_info.category,
                                    error=obs_err,
                                    retry_after_seconds=obs_ra,
                                    account_wide=obs_info.account_wide,
                                    error_code=obs_info.error_code)
                            except Exception:
                                pass
                        await asyncio.sleep(sleep)
                        continue
                    # Terminal-классификация статуса: ретраи исчерпаны ЛИБО
                    # статус не входит в allowlist → наверх немедленно
                    # (H-ASAP4-1: retry_statuses=() → 429/5xx без ретрая и
                    # без сна нижним слоем).
                    _attempts_suffix = (f" after {total_attempts} attempts"
                                        if _retryable(status) else "")
                    if status == 429:
                        # R17: тело/заголовки прикладываются к исключению
                        # in-memory для классификации EmbeddingExecutor
                        # (Retry-After/kind) — НИЧЕГО из них не логируется.
                        info = routing.classify_provider_error(
                            429, body=_response_body_text(response))
                        exc_429 = LLMRateLimitError(
                            f"LLM rate limited (429){_attempts_suffix}: {url}")
                        exc_429.headers = response.headers
                        exc_429.body = _response_body_text(response)[:2000]
                        exc_429.status = 429
                        exc_429.retry_after_seconds = routing.parse_retry_after(
                            response.headers,
                            max_seconds=routing.ROUTE_CFG_RETRY_AFTER_MAX)
                        exc_429.error_category = info.category
                        exc_429.error_code = info.error_code
                        exc_429.provider_account_wide = info.account_wide
                        exc_429.retryable = True
                        raise exc_429
                    if status in (408, 425):
                        info = routing.classify_provider_error(
                            status, body=_response_body_text(response))
                        err = LLMError(f"LLM HTTP {status}: {url}")
                        err.status = status
                        err.body = _response_body_text(response)[:4000]
                        err.error_category = info.category
                        err.error_code = info.error_code
                        err.retryable = True
                        raise err
                    if 500 <= status < 600:
                        if retry_statuses is None:
                            # Epic 53 (62.5): диаг-лог финального 5xx ДО raise
                            # LLMServerError — инцидентный сигнал Betterstack.
                            # R17: url без query/секретов, заголовки не
                            # логируются, тело ≤ _BODY_MAX_CHARS. (Allowlist-
                            # путь исключения не логирует — классификация/
                            # ретрай решаются наверху контрол-плейном.)
                            logger.error(
                                "LLM HTTP %d | url=%s | request_len=%d | content_chars=%d | num_messages=%d | body_5xx=%r",
                                status, url, request_len,
                                sum(len(str(m.get("content", ""))) for m in payload.get("messages", [])),
                                len(payload.get("messages", [])),
                                _response_body_text(response)[:_BODY_MAX_CHARS],
                            )
                        info = routing.classify_provider_error(
                            status, body=_response_body_text(response))
                        err_5xx = LLMServerError(
                            f"LLM server error {status}{_attempts_suffix}: {url}"
                        )
                        err_5xx.status = status
                        err_5xx.body = _response_body_text(response)[:4000]
                        err_5xx.error_category = info.category
                        err_5xx.error_code = info.error_code
                        err_5xx.retry_after_seconds = routing.parse_retry_after(
                            response.headers,
                            max_seconds=routing.ROUTE_CFG_RETRY_AFTER_MAX)
                        err_5xx.retryable = True
                        raise err_5xx
                    if status in (401, 402, 403):
                        # Задача 2 (01.09.2026): диаг-лог + тело в исключении
                        # (обрезанное, секреты замаскированы — R17), чтобы
                        # 403 «insufficient balance» был диагностируемым.
                        # P0-C: 402/403 with structured code are balance/quota
                        # refusals, NOT automatic proof of an invalid key.
                        snippet = _sanitize_snippet(_response_body_text(response))
                        info = routing.classify_provider_error(
                            status, body=_response_body_text(response))
                        logger.error(
                            "LLM HTTP %d | url=%s | body_auth=%r | "
                            "category=%s | error_code=%s | retryable=%s",
                            status, url, snippet, info.category,
                            info.error_code or "-", info.retryable,
                        )
                        if info.category == routing.CATEGORY_INSUFFICIENT_BALANCE:
                            err_bal = LLMBalanceError(
                                f"LLM insufficient balance ({status}): {url} | "
                                f"code={info.error_code or '-'}"
                                f"{f' | body={snippet}' if snippet else ''}")
                            _attach_provider_info(err_bal, info)
                            err_bal.status = status
                            err_bal.body = _response_body_text(response)[:4000]
                            raise err_bal
                        if info.category in (
                                routing.CATEGORY_INSUFFICIENT_QUOTA,
                                routing.CATEGORY_QUOTA):
                            err_quota = LLMQuotaError(
                                f"LLM quota exceeded ({status}): {url} | "
                                f"code={info.error_code or '-'}"
                                f"{f' | body={snippet}' if snippet else ''}")
                            _attach_provider_info(err_quota, info)
                            err_quota.status = status
                            err_quota.body = _response_body_text(response)[:4000]
                            raise err_quota
                        err_auth = LLMAuthError(
                            f"LLM auth failed ({status}): {url}"
                            f"{f' | body={snippet}' if snippet else ''}"
                        )
                        _attach_provider_info(err_auth, info)
                        err_auth.status = status
                        err_auth.body = _response_body_text(response)[:4000]
                        raise err_auth
                    if status >= 400:
                        # Epic 49 (57.4, D197): детерминированное отклонение провайдера —
                        # инцидентный сигнал в Betterstack. R17: url без query/секретов,
                        # тело ≤ 500 симв., заголовки не логируются.
                        logger.error(
                            "LLM HTTP %d | url=%s | request_len=%d | content_chars=%d | num_messages=%d | body_4xx=%r",
                            status, url, request_len,
                            sum(len(str(m.get("content", ""))) for m in payload.get("messages", [])),
                            len(payload.get("messages", [])),
                            response.text[:_BODY_MAX_CHARS],
                        )
                        # SMART D6: тело/модель/endpoint доступны in-memory
                        # (не логируются) — по ним распознаётся context
                        # overflow и обновляется ФИЗИЧЕСКИЙ предел endpoint.
                        err = LLMError(f"LLM HTTP {status}: {url}")
                        err.status = status
                        err.body = response.text[:4000]
                        err.model = str(payload.get("model") or "")
                        err.base_url = base
                        info = routing.classify_provider_error(
                            status, body=response.text)
                        _attach_provider_info(err, info)
                        overflow = _context_overflow_exc(
                            err, status=status, payload=payload,
                            base_url=base)
                        if overflow is not None:
                            raise overflow
                        raise err

                    # Epic 60 (64.7, T-468): фактический лимит — usage из
                    # API-ответа (источник истины для бюджетов/метрик);
                    # парсинг fail-open (нет usage в ответе → нет лога).
                    try:
                        data = response.json()
                    except Exception:
                        data = None
                    finish_reason = (_choice_finish_reason(data)[0]
                                     if isinstance(data, dict)
                                     else _FINISH_REASON_UNKNOWN)
                    total_elapsed_ms = max(
                        0.0, (_latency_clock() - call_started_lat) * 1000.0)
                    logger.info(
                        "LLM request OK | url=%s | status=%d | latency_ms=%.0f "
                        "| in=%d chars | out=%d chars | elapsed_ms=%.0f | "
                        "attempt=%d/%d | retry_sleep_ms=%.0f | "
                        "request_ms=%.0f | total_ms=%.0f | %s | finish_reason=%s",
                        url, status, latency_ms, request_len,
                        len(response.content), latency_ms, attempt + 1,
                        total_attempts,
                        float(local_stats.get("retry_sleep_ms") or 0.0),
                        float(local_stats.get("request_ms") or 0.0),
                        total_elapsed_ms, log_ctx, finish_reason,
                    )
                    if isinstance(data, dict):
                        usage = data.get("usage")
                        if isinstance(usage, dict):
                            logger.info(
                                "LLM usage in=%d out=%d",
                                int(usage.get("prompt_tokens") or 0),
                                int(usage.get("completion_tokens") or 0),
                            )
                    return response
        except asyncio.TimeoutError:
            _LLM_STATS["timeouts"] += 1
            _LLM_STATS["budget_exhausted"] += 1
            # ASAP 4.1 волна 4 (T-4615, §30 ТЗ): для supervised Summary-канала
            # fuse-ветка = execution_deadline_exceeded; не-Summary потребители —
            # прежняя строка total_budget_exceeded (байт-в-бит).
            budget_reason = ("execution_deadline_exceeded"
                             if budget_reason_label == "summary_supervised"
                             else "total_budget_exceeded")
            logger.error(
                "LLM timeout | url=%s | attempt=%d/%d | elapsed_ms=%.0f | "
                "reason=%s | cause_class=budget | %s",
                url, total_attempts, total_attempts,
                (time.monotonic() - started_total) * 1000.0,
                budget_reason, log_ctx)
            raise LLMTimeoutError(
                f"LLM request timed out after {total_attempts} attempts: {url}",
                cause_class="budget",
            ) from None
        finally:
            # SYS-MODEL-LATENCY-OBSERVABILITY-01: завершить учёт фаз вызова
            # (total/queue + счётчики) на всех путях, включая ошибки/отмену.
            local_stats["total_ms"] = max(
                0.0, (_latency_clock() - call_started_lat) * 1000.0)
            _finalize_transport_stats(local_stats,
                                      transport_stats=transport_stats)
            # Release the reference even on cancellation/timeout; a retired
            # client is closed here if this was its last in-flight request.
            if pool is not None:
                await pool.release(entry, broken=entry_broken)
        if budget_exceeded:
            _LLM_STATS["timeouts"] += 1
            _LLM_STATS["budget_exhausted"] += 1
            # T-4615: попытка не стартовала — время call_budget исчерпано →
            # supervised Summary-канал: retry_time_budget_exhausted;
            # не-Summary: прежний budget_exhausted.
            budget_reason = ("retry_time_budget_exhausted"
                             if budget_reason_label == "summary_supervised"
                             else "budget_exhausted")
            logger.error(
                "LLM timeout | url=%s | attempt=%d/%d | elapsed_ms=%.0f | "
                "reason=%s | cause_class=budget | %s",
                url, total_attempts, total_attempts,
                (time.monotonic() - started_total) * 1000.0,
                budget_reason, log_ctx)
            raise LLMTimeoutError(
                f"LLM request timed out after {total_attempts} attempts: {url}",
                cause_class="budget",
            )
        raise LLMError(f"LLM request failed after retries: {url}")

    async def stream_chat_completion(
            self, messages: list[dict[str, str]], *,
            model: str | None = None,
            api_key: str | None = None,
            base_url: str | None = None,
            timeout: float | None = None,
            on_activity=None,
            extra_payload: dict | None = None,
            transport_stats: dict | None = None) -> tuple[str, dict | None]:
        """ASAP 4.2 Step 2c-1 (T-4810/AM-2): реальный SSE-стрим
        OpenAI-совместимого `POST /chat/completions` (`stream=true`).

        P0-C F1/F2: stream is a chat entry point too — configured-purpose
        capability guard rejects embedding-only endpoints before network; the
        shared route/account circuit guards against provider storms; non-2xx
        responses use the same typed taxonomy as transport/fallback (402
        balance, 403 quota != auth, 429 Retry-After, 5xx). Transport errors and
        cancellation release/clear half-open probe claims safely. Никогда не
        логирует prompt/ключи/тело чанков (R17)."""
        # P0 SMART transport: модель/адрес/политика — из горячего конфига на
        # входе вызова (явные per-call model/base_url ниже имеют приоритет).
        self._refresh_chat_model()
        self._refresh_transport_policy()
        key = api_key if api_key is not None else self._current_api_key()
        base = (base_url or self._base_url).rstrip("/")
        model_id = str(model or self._chat_model)
        # P0-C capability validation (no host/model hardcoding).
        deny_fn = getattr(self, "_chat_capability_denied", None)
        cap_reason = None
        if callable(deny_fn):
            try:
                cap_reason = deny_fn(base, model=model_id, purpose="chat")
            except TypeError:
                try:
                    cap_reason = deny_fn(base)
                except Exception:
                    cap_reason = None
            except Exception:
                cap_reason = None
        if cap_reason:
            _LLM_STATS["route_capability_skips"] += 1
            logger.warning(
                "LLM stream capability rejected | provider=%s | model=%s | "
                "category=%s | reason=%s", _provider_host(base), model_id,
                routing.CATEGORY_UNSUPPORTED, cap_reason)
            err = LLMUnsupportedCapabilityError(
                f"LLM stream endpoint is not chat-capable: {cap_reason} | "
                f"provider={_provider_host(base)} | model={model_id}")
            err.error_code = cap_reason
            raise err
        url = f"{base}/chat/completions"
        payload: dict = {
            "model": model_id,
            "messages": messages,
            "stream": True,
        }
        if extra_payload:
            payload.update(extra_payload)
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        to = httpx.Timeout(self._effective_timeout(channel="chat",
                                                   timeout=timeout),
                           connect=10.0)
        # Shared route/account circuit for the streaming path.
        lease = None
        registry = getattr(self, "_route_circuits", None)
        if registry is not None:
            priority = routing.request_priority("summary_stream",
                                                "chat_stream")
            decision, lease = registry.acquire(
                base_url=base, model=model_id, api_key=key,
                purpose="chat", priority=priority)
            if not decision.allowed:
                _LLM_STATS["route_circuit_skips"] += 1
                if decision.reason == routing.CATEGORY_PRIORITY_DEFERRED:
                    deferred = LLMBackgroundDeferredError(
                        "LLM stream deferred for interactive priority")
                    deferred.error_category = routing.CATEGORY_PRIORITY_DEFERRED
                    raise deferred
                retry_after = float(decision.retry_after_seconds or 0.0)
                if isinstance(decision.last_exception, LLMError):
                    err = _clone_llm_error(
                        decision.last_exception, circuit_open=True,
                        retry_after=retry_after)
                else:
                    err = LLMCircuitOpenError(
                        "LLM stream circuit open | "
                        f"category={decision.last_category or 'unknown'} | "
                        f"provider={_provider_host(base)} | "
                        f"retry_after={retry_after:.1f}s")
                    err.error_category = (decision.last_category
                                          or routing.CATEGORY_CIRCUIT_OPEN)
                err.circuit_open = True
                err.retry_after_seconds = retry_after
                logger.warning(
                    "LLM stream circuit skip | provider=%s | model=%s | "
                    "category=%s | retry_after=%.1fs", _provider_host(base),
                    model_id, routing.CATEGORY_CIRCUIT_OPEN, retry_after)
                raise err
        parts: list[str] = []
        usage: dict | None = None
        stream_started = _latency_clock()
        headers_at = None
        first_content_at = None
        local_stats = _new_transport_stats()
        local_stats["queue_ms"] = 0.0
        try:
            try:
                async with httpx.AsyncClient(timeout=to) as client:
                    async with client.stream("POST", url, json=payload,
                                             headers=headers) as resp:
                        headers_at = _latency_clock()
                        status = resp.status_code
                        if status is not None and int(status) >= 400:
                            await resp.aread()
                            st_err = self._provider_status_error(
                                int(status), resp, url=url, base_url=base,
                                model=model_id, api_key=key)
                            if lease is not None:
                                lease.failure(
                                    category=str(getattr(
                                        st_err, "error_category", "") or
                                        routing.CATEGORY_UNKNOWN),
                                    error=st_err,
                                    retry_after_seconds=getattr(
                                        st_err, "retry_after_seconds", None),
                                    account_wide=bool(getattr(
                                        st_err, "provider_account_wide", False)),
                                    error_code=str(getattr(
                                        st_err, "error_code", "") or ""))
                            logger.warning(
                                "LLM stream HTTP %d | provider=%s | model=%s | "
                                "category=%s | error_code=%s | retry_after=%s",
                                int(status), _provider_host(base), model_id,
                                getattr(st_err, "error_category", "-"),
                                getattr(st_err, "error_code", "") or "-",
                                getattr(st_err, "retry_after_seconds", None))
                            raise st_err
                        async for line in resp.aiter_lines():
                            if on_activity is not None:
                                try:
                                    on_activity()
                                except Exception:      # наблюдаемость не рвёт
                                    pass
                            line = (line or "").strip()
                            if not line or not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data)
                            except ValueError:
                                continue
                            if not isinstance(chunk, dict):
                                continue
                            chunk_usage = chunk.get("usage")
                            if isinstance(chunk_usage, dict):
                                usage = chunk_usage
                            for choice in chunk.get("choices") or []:
                                if not isinstance(choice, dict):
                                    continue
                                delta = choice.get("delta") or {}
                                piece = delta.get("content")
                                if isinstance(piece, str) and piece:
                                    if first_content_at is None:
                                        first_content_at = _latency_clock()
                                    parts.append(piece)
            except httpx.TransportError as exc:
                elapsed_ms = max(
                    0.0, (_latency_clock() - stream_started) * 1000.0)
                _record_transport_duration(local_stats, elapsed_ms=elapsed_ms)
                local_stats["total_ms"] = elapsed_ms
                _finalize_transport_stats(local_stats,
                                          transport_stats=transport_stats)
                is_timeout = isinstance(exc, httpx.TimeoutException)
                if is_timeout:
                    _LLM_STATS["timeouts"] += 1
                    if isinstance(exc, httpx.ReadTimeout):
                        _LLM_STATS["read_timeouts"] += 1
                err = (LLMTimeoutError(
                    f"LLM stream timed out: {url}",
                    cause_class=type(exc).__name__)
                    if is_timeout else LLMTransportError(
                        f"LLM stream transport error: {exc}: {url}",
                        cause_class=type(exc).__name__))
                err.retryable = True
                if lease is not None:
                    lease.failure(
                        category=(routing.CATEGORY_TIMEOUT if is_timeout
                                  else routing.CATEGORY_TRANSPORT),
                        error=err, account_wide=False)
                raise err from exc
            content = "".join(parts)
            if not content.strip():
                raise LLMBadResponseError("LLM stream: empty content")
            if lease is not None:
                lease.success()
            stream_finished = _latency_clock()
            request_ms = max(0.0, (stream_finished - stream_started) * 1000.0)
            network_ms = max(
                0.0, ((headers_at or stream_started) - stream_started) * 1000.0)
            ttfa_ms = max(
                0.0, ((first_content_at or stream_finished) - stream_started)
                * 1000.0)
            generation_ms = (max(0.0, (stream_finished - first_content_at)
                                 * 1000.0)
                             if first_content_at is not None else 0.0)
            _record_transport_duration(local_stats, elapsed_ms=request_ms)
            local_stats["total_ms"] = request_ms
            local_stats["network_ms"] = network_ms
            local_stats["ttfa_ms"] = ttfa_ms
            local_stats["generation_ms"] = generation_ms
            _latency_counter("streaming_calls", 1)
            _latency_counter("logical_calls", 1)
            _latency_sample("logical_total_ms", request_ms)
            _latency_sample("network_ms", network_ms)
            _latency_sample("ttfa_ms", ttfa_ms)
            _latency_sample("generation_ms", generation_ms)
            _finalize_transport_stats(local_stats,
                                      transport_stats=transport_stats)
            logger.info(
                "LLM stream OK | provider=%s | model=%s | status=200 | "
                "latency_ms=%.0f | network_ms=%.0f | ttfa_ms=%.0f | "
                "generation_ms=%.0f | chars=%d",
                _provider_host(base), str(payload.get("model") or ""),
                request_ms, network_ms, ttfa_ms, generation_ms, len(content))
            # INS-TRACE: успешный SSE-стрим — тоже реальный вызов провайдера.
            # Ошибки стрима классифицируются существующими LLM*-исключениями и
            # в журнал не пишутся (trace_coverage Inspector).
            _record_provider_call(
                payload=payload, messages=messages,
                model=str(payload.get("model") or ""),
                provider=_provider_host(base), module="summary_stream",
                step="chat_stream", correlation_id="", chat_id=None,
                status="ok")
            return content, usage
        finally:
            if lease is not None and not lease.closed:
                # Cancellation / non-provider exception: clear any half-open
                # probe claim so the next request can recover (never wedge).
                lease.release()

    async def _post_with_key(self, path: str, payload: dict,
                             chat_id: int | None = None,
                             key: str | None = None,
                             sent: list | None = None,
                             module: str | None = None,
                             step: str | None = None,
                             transport_stats: dict | None = None) -> httpx.Response:
        """Раунд 10 (F-7 §5.2): резолв ключа чата + _post с этим ключом.
        `key` — уже решённый per-call источник (фикс R6); None → резолв
        здесь (легаси-путь).

        ``sent`` — INS-EXACT: per-call список фактически отправленных тел
        (``(channel, body)``); дописывается ТОТ ЖЕ объект, что уходит в HTTP.
        ``module``/``step`` — только для R17-safe полей диаг-лога транспорта.
        """
        if key is None:
            key, _source = await self._resolve_api_key_and_source(chat_id)
        return await self._post(path, payload, api_key=key, sent=sent,
                                module=module, step=step,
                                transport_stats=transport_stats)

    async def _post_fallback(self, payload: dict, path: str = "/chat/completions",
                             model: str | None = None,
                             timeout: float | None = None,
                             sent: list | None = None,
                             base_url: str | None = None,
                             api_key: str | None = None,
                             transport_stats: dict | None = None,
                             circuit_lease=None) -> httpx.Response:
        """Epic 53 (62.4): РОВНО одна попытка на фоллбэке, БЕЗ ретраев.

        Тот же payload, model заменён на LLM_FALLBACK_MODEL (или переданную —
        для /embeddings используется primary embed-модель на фоллбэк-базе).
        Ошибки (транспорт/не-2xx) разбирает вызывающий — проброс исходного
        исключения primary.
        ASAP 4.1 волна 4 (spec §4 D.1/D.2, ADR-1028-8 D5): ``timeout`` —
        per-request transport-окно supervised-попытки (None → СОБСТВЕННЫЙ
        таймаут фоллбэка `LLM_FALLBACK_TIMEOUT_SECONDS`, не primary 180с;
        ретрай fallback-ноги решает Supervisor — один транспорт-ретрай =
        ≤1 fallback-transport-retry из attempt-потолка ≤4 HTTP).
        """
        self._refresh_transport_policy()
        effective_base = (base_url or self._fallback_base_url).rstrip("/")
        # P0-C F1: the fallback endpoint is still a chat endpoint and must pass
        # the configured-purpose capability check (an embeddings-only legacy
        # fallback must never receive /chat/completions).
        deny_fn = getattr(self, "_chat_capability_denied", None)
        cap_reason = None
        fb_model = str(
            model or getattr(self, "_fallback_model", "") or
            (payload.get("model") if isinstance(payload, dict) else "") or "")
        if callable(deny_fn):
            try:
                cap_reason = deny_fn(
                    effective_base, model=fb_model, purpose="chat",
                    slot="answers.reserve", role="answers")
            except TypeError:
                try:
                    cap_reason = deny_fn(effective_base)
                except Exception:
                    cap_reason = None
            except Exception:
                cap_reason = None
        if cap_reason:
            logger.warning(
                "LLM fallback capability rejected | provider=%s | model=%s | "
                "category=%s | reason=%s",
                _provider_host(effective_base),
                model or getattr(self, "_fallback_model", "-"),
                routing.CATEGORY_UNSUPPORTED, cap_reason)
            cap_err = LLMUnsupportedCapabilityError(
                f"LLM fallback endpoint is not chat-capable: {cap_reason} | "
                f"provider={_provider_host(effective_base)}")
            cap_err.error_code = cap_reason
            raise cap_err
        if api_key is None:
            legacy = self._client_accessor_is_overridden(
                "_get_fallback_client")
            pool = None if legacy else getattr(self, "_fallback_pool", None)
            key = self._current_fallback_key() if pool is not None else None
        else:
            legacy = self._client_accessor_is_overridden("_get_client")
            pool = None if legacy else getattr(self, "_chat_pool", None)
            key = api_key
        entry = None
        if pool is not None:
            entry = await pool.acquire(key)
            client = entry.client
        else:                      # legacy/test subclass without pools
            client = (self._get_fallback_client() if api_key is None
                      else self._get_client(api_key))
        entry_broken = False
        url = f"{effective_base}{path}"
        fallback_payload = dict(payload)
        fallback_payload["model"] = model or self._fallback_model
        # INS-EXACT: журнал получает РОВНО это тело (с подменённой model),
        # а не payload до fallback-подмены.
        if sent is not None:
            sent.append(("fallback", fallback_payload))
        # P0 SMART: фоллбэк использует СОБСТВЕННОЕ окно попытки
        # (LLM_FALLBACK_TIMEOUT_SECONDS), а не primary-таймаут 180с. Явный
        # per-call timeout (supervised Summary) сохраняется как есть.
        effective_fallback_timeout = _policy_float(
            self._fallback_timeout, settings.LLM_FALLBACK_TIMEOUT_SECONDS, 1.0)
        if timeout is not None:
            try:
                explicit_fb = float(timeout)
            except (TypeError, ValueError):
                explicit_fb = 0.0
            if explicit_fb > 0:
                effective_fallback_timeout = explicit_fb
        # Direct callers may not pass an outer lease; acquire one here so a
        # direct fallback call is also guarded by the shared circuit.
        own_lease = None
        if circuit_lease is None:
            registry = getattr(self, "_route_circuits", None)
            if registry is not None:
                eff_key = (key if key is not None else
                           (self._current_fallback_key()
                            if callable(getattr(self, "_current_fallback_key",
                                                None)) else ""))
                decision, own_lease = registry.acquire(
                    base_url=effective_base,
                    model=str(fallback_payload.get("model") or ""),
                    api_key=eff_key, purpose="chat", priority="interactive")
                if not decision.allowed:
                    _LLM_STATS["route_circuit_skips"] += 1
                    if decision.reason == routing.CATEGORY_PRIORITY_DEFERRED:
                        deferred = LLMBackgroundDeferredError(
                            "LLM fallback deferred for interactive priority")
                        deferred.error_category = (
                            routing.CATEGORY_PRIORITY_DEFERRED)
                        raise deferred
                    retry_after = float(decision.retry_after_seconds or 0.0)
                    if isinstance(decision.last_exception, LLMError):
                        err = _clone_llm_error(
                            decision.last_exception, circuit_open=True,
                            retry_after=retry_after)
                    else:
                        err = LLMCircuitOpenError(
                            "LLM fallback circuit open | "
                            f"category={decision.last_category or 'unknown'} | "
                            f"provider={_provider_host(effective_base)} | "
                            f"retry_after={retry_after:.1f}s")
                        err.error_category = (
                            decision.last_category
                            or routing.CATEGORY_CIRCUIT_OPEN)
                    err.circuit_open = True
                    err.retry_after_seconds = retry_after
                    logger.warning(
                        "LLM fallback circuit skip | provider=%s | model=%s | "
                        "category=%s | retry_after=%.1fs",
                        _provider_host(effective_base),
                        fallback_payload.get("model") or "-",
                        routing.CATEGORY_CIRCUIT_OPEN, retry_after)
                    raise err
        call_started = _latency_clock()
        local_stats = _new_transport_stats()
        fb_host = _provider_host(url)
        fb_model_label = str(fallback_payload.get("model") or "")
        try:
            try:
                try:
                    async with asyncio.timeout(effective_fallback_timeout):
                        response = await client.post(
                            url, json=fallback_payload,
                            timeout=httpx.Timeout(effective_fallback_timeout,
                                                  connect=10.0))
                except TimeoutError:
                    raise httpx.ReadTimeout(
                        "LLM fallback response window exceeded "
                        f"({effective_fallback_timeout:.1f}s)") from None
                elapsed_ms = max(
                    0.0, (_latency_clock() - call_started) * 1000.0)
                status = getattr(response, "status_code", None)
                ok = (not isinstance(status, int)) or 200 <= status < 300
                _record_fallback_attempt(local_stats, elapsed_ms, ok=ok)
                if ok:
                    logger.info(
                        "LLM fallback request OK | provider=%s | model=%s | "
                        "status=%s | latency_ms=%.0f",
                        fb_host, fb_model_label, status, elapsed_ms)
                else:
                    logger.warning(
                        "LLM fallback request failed | provider=%s | model=%s | "
                        "status=%s | latency_ms=%.0f",
                        fb_host, fb_model_label, status, elapsed_ms)
                if own_lease is not None:
                    if isinstance(status, int) and status >= 400:
                        st_err = self._provider_status_error(
                            status, response, url=url,
                            base_url=effective_base,
                            model=str(fallback_payload.get("model") or ""),
                            api_key=self._current_fallback_key())
                        own_lease.failure(
                            category=str(getattr(st_err, "error_category", "")
                                         or routing.CATEGORY_UNKNOWN),
                            error=st_err,
                            retry_after_seconds=getattr(
                                st_err, "retry_after_seconds", None),
                            account_wide=bool(getattr(
                                st_err, "provider_account_wide", False)),
                            error_code=str(getattr(st_err, "error_code", "")
                                           or ""))
                    else:
                        own_lease.success()
                return response
            except (httpx.TransportError, RuntimeError) as exc:
                elapsed_ms = max(
                    0.0, (_latency_clock() - call_started) * 1000.0)
                _record_fallback_attempt(local_stats, elapsed_ms, ok=False)
                is_timeout = isinstance(exc, httpx.TimeoutException)
                if _is_closed_client_error(exc) or isinstance(
                        exc, httpx.TransportError):
                    entry_broken = True
                if own_lease is not None:
                    err_cls = (LLMTimeoutError if is_timeout
                               else LLMTransportError)
                    fb_err = err_cls(
                        f"LLM fallback "
                        f"{'timeout' if is_timeout else 'transport'}"
                        f" error: {_safe_exc_text(exc)}: {url}")
                    fb_err.retryable = True
                    own_lease.failure(
                        category=(routing.CATEGORY_TIMEOUT if is_timeout
                                  else routing.CATEGORY_TRANSPORT),
                        error=fb_err, account_wide=False)
                logger.warning(
                    "LLM fallback request failed | provider=%s | model=%s | "
                    "latency_ms=%.0f | reason=%s",
                    fb_host, fb_model_label, elapsed_ms,
                    f"{type(exc).__name__}: {_safe_exc_text(exc)}")
                raise
            except BaseException:
                if own_lease is not None:
                    own_lease.release()
                raise
        finally:
            local_stats["total_ms"] = max(
                0.0, (_latency_clock() - call_started) * 1000.0)
            _merge_transport_stats(transport_stats, local_stats)
            if pool is not None:
                await pool.release(entry, broken=entry_broken)

    async def _fallback_with_retries(self, payload: dict,
                                     sent: list | None = None,
                                     transport_stats: dict | None = None
                                     ) -> httpx.Response | None:
        """Epic 64: фоллбэк с ретраями транзиентных отказов (429/5xx/транспорт).

        Детерминированные не-200 (400/401/403/404…) НЕ ретраятся. По исчерпании
        попыток логируется СТАРЫЙ формат «LLM fallback failed | error=…»
        (диаг-контракт Betterstack) и возвращается None → вызывающий пробрасывает
        ИСХОДНОЕ исключение primary.

        P0-C: legacy fallback uses the same shared route circuit, so an
        allowed fallback provider cannot be stormed independently either.
        """
        deny_fn = getattr(self, "_chat_capability_denied", None)
        cap_reason = None
        if callable(deny_fn):
            try:
                cap_reason = deny_fn(
                    self._fallback_base_url,
                    model=str(getattr(self, "_fallback_model", "") or ""),
                    purpose="chat", slot="answers.reserve", role="answers")
            except TypeError:
                try:
                    cap_reason = deny_fn(self._fallback_base_url)
                except Exception:
                    cap_reason = None
            except Exception:
                cap_reason = None
        if cap_reason:
            logger.warning(
                "LLM fallback skipped | provider=%s | model=%s | category=%s "
                "| reason=%s", _provider_host(self._fallback_base_url),
                self._fallback_model, routing.CATEGORY_UNSUPPORTED, cap_reason)
            return None
        total_attempts = self._fallback_max_retries + 1
        last_error = "unknown"
        fallback_started = _latency_clock()
        local_stats = _new_transport_stats()
        fallback_ok = False
        last_exc: BaseException | None = None
        last_info = None
        last_status: int | None = None
        lease = None
        registry = getattr(self, "_route_circuits", None)
        if registry is not None:
            decision, lease = registry.acquire(
                base_url=self._fallback_base_url,
                model=self._fallback_model,
                api_key=self._current_fallback_key(),
                purpose="chat", priority="interactive")
            if not decision.allowed:
                _LLM_STATS["route_circuit_skips"] += 1
                logger.warning(
                    "LLM fallback circuit skip | provider=%s | model=%s | "
                    "category=%s | retry_after=%.1fs",
                    _provider_host(self._fallback_base_url),
                    self._fallback_model, routing.CATEGORY_CIRCUIT_OPEN,
                    float(decision.retry_after_seconds or 0.0))
                return None
        try:
            for attempt in range(total_attempts):
                if attempt > 0:
                    sleep = 0.0
                    if self.backoff_base > 0:
                        sleep = min(self.backoff_base * (2 ** (attempt - 1)),
                                    self._backoff_cap)
                        if sleep > 0:
                            await asyncio.sleep(sleep)
                    _record_retry_sleep(local_stats, sleep)
                    logger.warning(
                        "LLM fallback retry | attempt=%d/%d | reason=%s",
                        attempt + 1, total_attempts, last_error,
                    )
                leg_stats = _new_transport_stats()
                try:
                    post_kwargs = {"transport_stats": leg_stats}
                    if sent is not None:
                        post_kwargs["sent"] = sent
                    if lease is not None:
                        post_kwargs["circuit_lease"] = lease
                    async with asyncio.timeout(self._fallback_timeout):
                        fb_resp = await self._post_fallback(
                            payload, **post_kwargs)
                except Exception as fb_exc:
                    # T-2467: содержательный R17-safe текст (repr при пустом
                    # str) вместо `Type: ` у ReadTimeout/TimeoutError.
                    last_exc = fb_exc
                    last_error = (f"{type(fb_exc).__name__}: "
                                  f"{_safe_exc_text(fb_exc)}")
                    _merge_transport_stats(local_stats, leg_stats)
                    continue
                _merge_transport_stats(local_stats, leg_stats)
                if fb_resp.status_code == 200:
                    fallback_ok = True
                    if lease is not None:
                        lease.success()
                        lease = None
                    break
                last_status = fb_resp.status_code
                last_error = f"status={fb_resp.status_code}"
                last_info = routing.classify_provider_error(
                    fb_resp.status_code, body=fb_resp.text,
                    api_key=self._current_fallback_key())
                if not (fb_resp.status_code == 429 or 500 <= fb_resp.status_code < 600):
                    break
            total_ms = max(
                0.0, (_latency_clock() - fallback_started) * 1000.0)
            _record_fallback_call(local_stats, total_ms, ok=fallback_ok)
            _merge_transport_stats(transport_stats, local_stats)
            if fallback_ok:
                return fb_resp
            # T-2467: контекст диагностики (провайдер/model/таймаут/число попыток)
            # без секретов и полного URL. Логику ретраев выше НЕ меняем.
            logger.warning(
                "LLM fallback failed | error=%s | provider=%s | model=%s | "
                "timeout=%s | attempts=%d | latency_ms=%.0f",
                last_error, _provider_host(self._fallback_base_url),
                self._fallback_model, self._fallback_timeout, total_attempts,
                total_ms,
            )
            if lease is not None:
                category = (last_info.category if last_info is not None else
                            (routing.CATEGORY_TIMEOUT
                             if isinstance(last_exc, (TimeoutError,
                                                      asyncio.TimeoutError))
                             else routing.CATEGORY_TRANSPORT))
                err = LLMError(f"LLM fallback failed: {last_error}")
                err.error_category = category
                if last_info is not None:
                    err.error_code = last_info.error_code
                    err.provider_account_wide = last_info.account_wide
                lease.failure(
                    category=category, error=err,
                    account_wide=bool(last_info.account_wide)
                    if last_info is not None else False,
                    error_code=(last_info.error_code
                                if last_info is not None else ""))
                lease = None
            return None
        finally:
            if lease is not None:
                lease.release()

    async def _post_embed_fallback(self, payload: dict,
                                   api_key: str,
                                   base_url: str | None = None,
                                   model: str | None = None) -> httpx.Response:
        """Одна попытка POST {embed_fallback}/embeddings на ОБЩЕМ клиенте
        embed-фоллбэка; Bearer <api_key> каскада — заголовок конкретного
        запроса (клиент без auth, ключей в нём нет). base_url/model —
        профиль D11 (13C.1): None → легаси-общие значения (паритет)."""
        pool = (None if self._client_accessor_is_overridden(
            "_get_embed_fallback_client")
                else getattr(self, "_embed_fallback_pool", None))
        entry = None
        if pool is not None:
            entry = await pool.acquire("")
            client = entry.client
        else:                      # legacy/test subclass without pools
            client = self._get_embed_fallback_client()
        entry_broken = False
        url = (f"{(base_url or self._embed_fallback_base_url).rstrip('/')}"
               "/embeddings")
        fallback_payload = dict(payload)
        fallback_payload["model"] = model or self._embed_fallback_model
        # P0 SMART: окно — СОБСТВЕННЫЙ таймаут embed-фоллбэка (не primary).
        try:
            return await client.post(
                url, json=fallback_payload,
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=httpx.Timeout(self._embed_fallback_timeout,
                                      connect=10.0))
        except (httpx.TransportError, RuntimeError) as exc:
            if _is_closed_client_error(exc) or isinstance(
                    exc, httpx.TransportError):
                entry_broken = True
            raise
        finally:
            if pool is not None:
                await pool.release(entry, broken=entry_broken)

    async def _embed_fallback_with_retries(self,
                                           payload: dict,
                                           api_key: str,
                                           base_url: str | None = None,
                                           model: str | None = None
                                           ) -> httpx.Response | None:
        """Embed-фоллбэк ОДНИМ ключом каскада с ретраями транзиентных отказов
        (429/5xx/транспорт; EMBEDDING_FALLBACK_MAX_RETRIES), общий таймаут
        попытки EMBEDDING_FALLBACK_TIMEOUT_SECONDS (asyncio.timeout).
        Детерминированные не-200 (400/401/403/404…) НЕ ретраятся (break).
        По исчерпании попыток — WARNING «LLM fallback failed | kind=embed |
        error=…» (диаг-контракт Betterstack) и None → вызывающий пробует
        следующий ключ каскада либо пробрасывает ИСХОДНОЕ исключение primary."""
        total_attempts = self._embed_fallback_max_retries + 1
        last_error = "unknown"
        for attempt in range(total_attempts):
            if attempt > 0:
                if self.backoff_base > 0:
                    await asyncio.sleep(
                        min(self.backoff_base * (2 ** (attempt - 1)),
                            self._backoff_cap))
                logger.warning(
                    "LLM embed fallback retry | attempt=%d/%d | reason=%s",
                    attempt + 1, total_attempts, last_error)
            try:
                async with asyncio.timeout(self._embed_fallback_timeout):
                    fb_resp = await self._post_embed_fallback(
                        payload, api_key, base_url=base_url, model=model)
            except Exception as fb_exc:
                last_error = f"{type(fb_exc).__name__}: {fb_exc}"
                continue
            if fb_resp.status_code == 200:
                return fb_resp
            last_error = f"status={fb_resp.status_code}"
            if not (fb_resp.status_code == 429 or 500 <= fb_resp.status_code < 600):
                break
        logger.warning("LLM fallback failed | kind=embed | error=%s", last_error)
        return None

    async def generate(self, messages: list[dict[str, str]],
                       temperature: float | None = None,
                       chat_id: int | None = None, *,
                       module: str | None = None,
                       step: str | None = None,
                       correlation_id: str | None = None,
                       fallback_payload_adapter=None,
                       supervised_transport: dict | None = None,
                       max_output_tokens: int | None = None,
                       output_field: str | None = None,
                       role: str | None = None,
                       profiles_override=None,
                       transport_stats: dict | None = None,
                       task_id: str | None = None) -> str:
        """Текстовый фасад: ровно ``(await generate_with_metadata(...)).text``.

        UR-18: сигнатура и возвращаемый ``str`` не менялись — все прежние
        потребители (и тест-двойники, переопределяющие ``generate``) работают
        байт-в-байт. Полный контракт (payload, ретраи, fallback, логи,
        аналитика) — в ``generate_with_metadata()``.
        """
        completion = await self.generate_with_metadata(
            messages, temperature, chat_id, module=module, step=step,
            correlation_id=correlation_id,
            fallback_payload_adapter=fallback_payload_adapter,
            supervised_transport=supervised_transport,
            max_output_tokens=max_output_tokens,
            output_field=output_field, role=role,
            profiles_override=profiles_override,
            transport_stats=transport_stats, task_id=task_id)
        return completion.text

    @_instrument_logical_call
    async def generate_with_metadata(self, messages: list[dict[str, str]],
                                     temperature: float | None = None,
                                     chat_id: int | None = None, *,
                                     module: str | None = None,
                                     step: str | None = None,
                                     correlation_id: str | None = None,
                                     fallback_payload_adapter=None,
                                     supervised_transport: dict | None = None,
                                      max_output_tokens: int | None = None,
                                      output_field: str | None = None,
                                      role: str | None = None,
                                      profiles_override=None,
                                      transport_stats: dict | None = None,
                                      task_id: str | None = None
                                      ) -> LLMCompletion:
        """POST /chat/completions → choices[0].message.content.

        Epic 60 (65.8, T-476): temperature — опциональный kwarg; None →
        ключ в payload НЕ добавляется (ровно старое поведение для всех
        остальных вызовов; дефолт провайдера).

        MCA-23 (Wave 3, §Model slots): ``max_output_tokens`` — опциональный
        kwarg; None/<=0 → ключ лимита в payload НЕ добавляется
        (байт-паритет всех прежних вызовов). Передаётся только явно
        longform-планами (services/response_extent); fallback-адаптер
        затрагивает только messages, ключ переживает recompose.

        P0 L1 (2026-11-17): ``output_field`` — какое поле лимита использовать
        у этого маршрута (`max_tokens` по умолчанию, либо
        `max_completion_tokens`, если так объявил провайдер/каталог). None →
        прежнее поведение (`max_tokens`); значение вне документированного
        набора → fallback на `max_tokens` (без выдуманных полей).

        Раунд 10 (F-7 §5.2): chat_id — BYOK-слой (свой ключ чата →
        глобальный с бюджетом; None → ровно старое поведение — глобальный
        ключ, embed-путь). Без ключа → NoApiKeyForChat (sandbox).

        Epic 53 (62.4): при LLMError primary (кроме LLMBadResponseError) и
        активном фоллбэке — 1 попытка на фоллбэке; фейл фоллбэка → проброс
        ИСХОДНОГО исключения primary (CB-классификация работает по классу).

        Эпик 04.09.2026 (3.3): контракт {model, messages[, temperature]}
        НЕ меняется — tools уходят ТОЛЬКО новым generate_chat (FR-10).

        ASAP-3.1 (ADR-1028-3 §14/§42) / UR-11b: ``fallback_payload_adapter`` —
        необязательный callable ``(payload) -> payload``; вызывается РОВНО
        ОДИН раз при переключении на fallback ДО отправки (recompose под
        меньшее окно fallback-модели). Адаптер бросил/вернул непригодную
        форму → fallback-транспорт НЕ вызывается с primary payload; исходная
        primary-ошибка пробрасывается (honest refusal). None → прежнее
        поведение (fallback as-is допустим только как legacy).

        ASAP 4.1 волна 4 (spec §4 D.1, ADR-1028-8 D5; scope = Summary
        только): ``supervised_transport`` — transport-контракт, который
        передаёт LLMExecutionSupervisor (ЕДИНСТВЕННЫЙ источник; прочие
        потребители не передают → байт-в-бит). При переданном контракте:
        per-call ``budget``/``max_retries=1``/``retry_statuses=()``/per-
        request ``timeout`` идут в ``_post``, а ВНУТРЕННИЙ fallback-каскад
        ``_fallback_with_retries`` ВЫКЛЮЧЕН — provider-fallback решает
        Supervisor (no retry multiplication: 1 primary + ≤1 primary
        transport retry + ≤1 fallback + ≤1 fallback transport retry).

        UR-18 (UNIFIED-REPLY §7): возвращает ``LLMCompletion`` — тот же текст
        плюс finish_reason/provider/model/usage/max_output_tokens_sent/
        attempt/correlation_id и цепочку fallback-ног. Поведение вызова
        (ретраи, таймауты, temperature, выбор модели, промпты, бюджеты,
        логи, аналитика) НЕ менялось: это ровно прежний generate + сбор
        метаданных из уже полученного ответа (никаких новых LLM-вызовов).
        """
        # An explicit role uses the atomic profile resolver. Calls without a
        # role retain the established Answers transport for compatibility with
        # older callers and specialized adapters.
        if str(role or "").strip().lower() in {"answers", "service"}:
            return await self._generate_role_with_metadata(
                str(role).strip().lower(), messages, temperature=temperature,
                chat_id=chat_id,
                module=module, step=step, correlation_id=correlation_id,
                fallback_payload_adapter=fallback_payload_adapter,
                supervised_transport=supervised_transport,
                max_output_tokens=max_output_tokens, output_field=output_field,
                profiles_override=profiles_override,
                transport_stats=transport_stats, task_id=task_id)

        # P0 SMART transport: hot-apply модели/адреса/политики ДО сборки
        # payload — смена в админке действует на этот вызов без рестарта.
        self._refresh_chat_model()
        self._refresh_transport_policy()
        # ФИКС R6: key/source — per-call локалы (нет гонки параллельных чатов).
        key, source = await self._resolve_api_key_and_source(chat_id)
        payload = {"model": self._chat_model, "messages": messages}
        if temperature is not None:
            payload["temperature"] = temperature
        # MCA-23 (Wave 3): модельный слот длины для longform-планов. Не-верхняя
        # граница ответа, а потолок; None → ключ отсутствует (паритет).
        # P0 L1: поле лимита выбирает вызывающий по capability маршрута.
        if max_output_tokens is not None:
            try:
                _max_out = int(max_output_tokens)
            except (TypeError, ValueError):
                _max_out = 0
            if _max_out > 0:
                _field = str(output_field or "").strip()
                if _field not in _OUTPUT_LIMIT_FIELDS:
                    _field = "max_tokens"
                payload[_field] = _max_out
        # F7 (review iter1): фактически использованная модель — при срабатывании
        # фоллбэка цена/токены атрибутируются правильной модели.
        used_model = self._chat_model
        # INS-EXACT/INS-TRACE: per-call список фактически отправленных тел
        # (канал, тело). Журнал берёт ПОСЛЕДНЕЕ — то, что реально ушло.
        sent: list = []
        # UR-18: неуспешные ноги цепочки провайдеров ДО успешной.
        fallback_chain: list[LLMProviderAttempt] = []
        try:
            if supervised_transport is not None:
                # ASAP 4.1 волна 4: supervised Summary-канал — per-call
                # transport-контракт Supervisor'а (ADR-1028-8 D5.2); ключ
                # уже резолвнут выше (тот же BYOK-слой).
                response = await self._post(
                    "/chat/completions", payload, api_key=key,
                    budget=supervised_transport.get("budget"),
                    max_retries=int(supervised_transport.get("max_retries", 1)),
                    retry_statuses=tuple(
                        supervised_transport.get("retry_statuses", ()) or ()),
                    timeout=supervised_transport.get("timeout"),
                    budget_reason_label=str(
                        supervised_transport.get("budget_reason_label") or ""),
                    sent=sent, module=module, step=step,
                )
            else:
                response = await self._post_with_key(
                    "/chat/completions", payload, chat_id=chat_id, key=key,
                    sent=sent, module=module, step=step,
                    transport_stats=transport_stats)
        except NoApiKeyForChat:
            raise
        except LLMError as exc:
            # INS-TRACE: неудачная попытка тоже реальный вызов провайдера —
            # фиксируем ВСЕ отправленные тела этой попытки (ретраи видны).
            self._record_sent_attempts(
                sent, payload=payload, messages=messages,
                module=module, step=step, correlation_id=correlation_id,
                chat_id=chat_id, status="error", error=type(exc).__name__,
                task_id=task_id)
            if supervised_transport is not None:
                # Supervisor — единственный владелец fallback-решения
                # (ADR-1028-8 D5.3: no retry multiplication) — внутренний
                # каскад для supervised-канала не запускается.
                raise
            fb_allowed, fb_denied = self._fallback_chat_allowed()
            if (not fb_allowed or isinstance(exc, LLMBadResponseError)):
                if self._fallback_active and fb_denied:
                    logger.warning(
                        "LLM fallback skipped | provider=%s | model=%s | "
                        "category=%s | reason=%s",
                        _provider_host(self._fallback_base_url),
                        self._fallback_model,
                        routing.CATEGORY_UNSUPPORTED, fb_denied)
                raise
            _LLM_STATS["fallbacks"] += 1
            # UR-18: отказ primary фиксируется ДО отправки fallback-ноги, чтобы
            # метаданные успешного фоллбэка всегда содержали причину перехода.
            fallback_chain.append(LLMProviderAttempt(
                channel="primary", model=str(self._chat_model),
                provider=_provider_host(self._base_url),
                error_type=type(exc).__name__,
                error=_safe_exc_text(exc),
                error_category=(str(getattr(exc, "error_category", "") or "")
                                or classify_llm_failure(exc)),
                error_code=str(getattr(exc, "error_code", "") or "") or None))
            logger.warning(
                "LLM fallback attempt | primary_error=%s | provider=%s | "
                "category=%s | error_code=%s | retry_after=%s | circuit=%s",
                exc, _provider_host(self._fallback_base_url),
                getattr(exc, "error_category", "") or classify_llm_failure(exc),
                getattr(exc, "error_code", "") or "-",
                getattr(exc, "retry_after_seconds", None),
                bool(getattr(exc, "circuit_open", False)))
            if fallback_payload_adapter is not None:
                adapter_failed = False
                try:
                    adapted = fallback_payload_adapter(payload)
                    if isinstance(adapted, tuple) and len(adapted) == 2:
                        # UR-F шаг 1 (Q6): адаптер возвращает (body,
                        # prepared-вариант); вариант держит сервис, здесь нужен
                        # только body.
                        adapted = adapted[0]
                    if isinstance(adapted, dict) and adapted.get("messages"):
                        payload = adapted
                        logger.info(
                            "LLM fallback recompose | blocks_ok=1")
                    else:
                        # UR-11b: непригодная форма — fallback-транспорт
                        # получать primary payload НЕ должен (honest refusal).
                        logger.warning(
                            "LLM fallback recompose invalid (shape) — "
                            "fallback skipped | capacity_error=1 | "
                            "adapted_type=%s", type(adapted).__name__)
                        adapter_failed = True
                except Exception:
                    # UR-11b: recompose failure — fallback skipped, исходная
                    # primary-ошибка пробрасывается; primary as-is запрещён.
                    logger.warning(
                        "LLM fallback recompose FAILED — fallback skipped | "
                        "capacity_error=1 | fallback_window=%s",
                        self._fallback_model, exc_info=True)
                    adapter_failed = True
                if adapter_failed:
                    raise exc
            _latency_counter("fallback_calls", 1)
            fallback_kwargs = {"sent": sent}
            try:
                from services.model_slots import accepts_kwarg
                if accepts_kwarg(self._fallback_with_retries,
                                 "transport_stats"):
                    fallback_kwargs["transport_stats"] = transport_stats
            except Exception:      # pragma: no cover — legacy test shape
                pass
            fb_response = await self._fallback_with_retries(
                payload, **fallback_kwargs)
            if fb_response is None:
                # review r2 F2: общий провал — в журнал пишутся ВСЕ фактические
                # fallback-попытки (status=error), последняя = last actual.
                self._record_sent_attempts(
                    sent, payload=payload, messages=messages, module=module,
                    step=step, correlation_id=correlation_id, chat_id=chat_id,
                    status="error", error=type(exc).__name__, channel="fallback",
                    task_id=task_id)
                raise exc from None
            response = fb_response
            used_model = self._fallback_model
            logger.warning("LLM fallback OK | model=%s", self._fallback_model)
        try:
            data = response.json()
        except ValueError as exc:
            self._record_sent_call(
                sent, payload=payload, messages=messages, module=module,
                step=step, correlation_id=correlation_id, chat_id=chat_id,
                status="error", error="LLMBadResponseError", task_id=task_id)
            raise LLMBadResponseError("chat/completions: invalid JSON response") from exc
        # P0 L1 (2026-11-17): ЕДИНЫЙ нормализатор формы ответа. «HTTP 200» сам
        # по себе не ответ: content-parts/reasoning-only/пустой content/ошибка
        # провайдера внутри 200 получают явный класс вместо падения на
        # индексации словаря. Reasoning в текст ответа НЕ подставляется.
        classified = classify_chat_response(data)
        content = classified.content
        if classified.kind != RESPONSE_KIND_TEXT or not content:
            self._record_sent_call(
                sent, payload=payload, messages=messages, module=module,
                step=step, correlation_id=correlation_id, chat_id=chat_id,
                status="error", error="LLMBadResponseError", task_id=task_id)
            reason = classified.kind
            if classified.error_code:
                reason = f"{reason}:{classified.error_code}"
            exc = LLMBadResponseError(
                "chat/completions: no final text | "
                f"kind={reason} | finish_reason={classified.finish_reason}")
            # P0 L1: класс исхода/причина доступны вызывающему in-process
            # (матрица repair/retry решает по ним, а не по тексту сообщения).
            exc.response_kind = classified.kind
            exc.llm_finish_reason = classified.finish_reason
            exc.reasoning_chars = int(classified.reasoning_chars)
            raise exc
        logger.info(
            "LLM generate OK | model=%s | out_chars=%d", self._chat_model, len(content)
        )
        # INS-TRACE/INS-EXACT: снимок ровно того тела, что ушло провайдеру
        # (после adapt/fallback-recompose): checksum считается по этому телу.
        self._record_sent_call(
            sent, payload=payload, messages=messages, module=module,
            step=step, correlation_id=correlation_id, chat_id=chat_id,
            task_id=task_id)
        await self._record_global_usage(chat_id, content, source=source)
        usage = data.get("usage") if isinstance(data, dict) else None
        await self._record_analytics(usage, messages, content, source=source,
                                     module=module, step=step,
                                     correlation_id=correlation_id,
                                     chat_id=chat_id, model=used_model)
        # UR-18: метаданные собираются из УЖЕ полученного ответа и последнего
        # фактически отправленного тела — новых вызовов/изменений поведения нет.
        finish_reason, finish_reason_raw = _choice_finish_reason(data)
        sent_channel, sent_body = _sent_body(sent, payload)
        provider = _provider_host(
            self._fallback_base_url if sent_channel == "fallback"
            else self._base_url)
        model = str(sent_body.get("model") or used_model)
        if sent_channel == "fallback":
            reason_cat = ""
            for _att in fallback_chain:
                if _att.channel == "primary" and _att.error_category:
                    reason_cat = _att.error_category
            self._note_runtime_route(
                reserve=True, model=model, provider=provider,
                reason_category=reason_cat or routing.CATEGORY_UNKNOWN)
        else:
            self._note_runtime_route(
                reserve=False, model=model, provider=provider)
        return LLMCompletion(
            text=content,
            finish_reason=finish_reason,
            provider=provider,
            model=model,
            usage=usage if isinstance(usage, dict) else None,
            max_output_tokens_sent=_sent_max_output_tokens(sent_body),
            attempt=len(fallback_chain) + 1,
            correlation_id=correlation_id,
            fallback_chain=tuple(fallback_chain),
            finish_reason_raw=finish_reason_raw,
            sent_body=copy.deepcopy(sent_body) if isinstance(sent_body, dict)
            else None,
            response_kind=classified.kind,
            reasoning_chars=int(classified.reasoning_chars),
        )

    async def _generate_role_with_metadata(
        self, role: str, messages: list[dict[str, str]], *,
        temperature: float | None = None, chat_id: int | None = None,
        module: str | None = None, step: str | None = None,
        correlation_id: str | None = None, max_output_tokens: int | None = None,
        output_field: str | None = None, fallback_payload_adapter=None,
        supervised_transport: dict | None = None,
        profiles_override=None,
        transport_stats: dict | None = None,
        task_id: str | None = None) -> LLMCompletion:
        """Run one immutable role-chain snapshot through the existing transport."""
        from services.model_slots import resolve_text_profiles

        profiles = (profiles_override if profiles_override is not None else
                    self._text_role_profiles(role))
        # Existing callers may inject the legacy profile directly into the
        # client while hot_config has no saved pair. Keep it as the terminal
        # compatibility profile without moving it ahead of configured roles.
        from services.model_slots import TextModelProfile
        legacy_profile = TextModelProfile(
            name="answers.primary", base_url=self._base_url,
            model=self._chat_model, api_key=self._current_api_key(),
            source="answers")
        profiles = tuple(profiles)
        if legacy_profile.configured and all(
                candidate.identity != legacy_profile.identity
                for candidate in profiles):
            profiles = (*profiles, legacy_profile)
        if supervised_transport is not None:
            profiles = profiles[:1]
        failures: list[LLMProviderAttempt] = []
        extra_urls = self._chat_extra_urls()
        raw_profiles = tuple(profiles)
        profiles = self._filter_chat_profiles(
            raw_profiles, role=role, failures=failures,
            extra_urls=extra_urls)
        if not profiles:
            if failures:
                raise LLMUnsupportedCapabilityError(
                    f"no chat-capable text profiles for role={role} | "
                    f"rejected={len(failures)} | "
                    f"category={routing.CATEGORY_UNSUPPORTED}")
            raise LLMError(f"no configured text profiles for role={role}")
        payload_base = {"messages": messages}
        if temperature is not None:
            payload_base["temperature"] = temperature
        if max_output_tokens is not None:
            try:
                limit = int(max_output_tokens)
            except (TypeError, ValueError):
                limit = 0
            if limit > 0:
                field = (output_field if output_field in _OUTPUT_LIMIT_FIELDS
                         else "max_tokens")
                payload_base[field] = limit
        previous_error: BaseException | None = None
        for profile_index, profile in enumerate(profiles):
            payload = dict(payload_base)
            if profile_index and fallback_payload_adapter is not None:
                try:
                    try:
                        adapted = fallback_payload_adapter(payload)
                    except TypeError:
                        # Existing adapters may use the richer two-argument
                        # contract. Role routing has no prepared object.
                        adapted = fallback_payload_adapter(payload, None)
                    if isinstance(adapted, tuple) and len(adapted) == 2:
                        adapted = adapted[0]
                    if not isinstance(adapted, dict) or not adapted.get("messages"):
                        raise ValueError("invalid fallback payload shape")
                    payload = adapted
                except Exception as exc:
                    previous_error = exc
                    failures.append(LLMProviderAttempt(
                        channel=profile.name, model=profile.model,
                        provider=_provider_host(profile.base_url),
                        error_type=type(exc).__name__,
                        error=_safe_exc_text(exc)))
                    continue
            payload["model"] = profile.model
            sent: list = []
            source = "global"
            api_key = profile.api_key
            # Preserve the existing per-chat BYOK contract when the role chain
            # reaches an Answers profile. The global key stays on this
            # immutable profile snapshot; only the chat-owned credential may
            # replace it for this logical call.
            if (supervised_transport is None
                    and profile.name == "answers.primary"
                    and chat_id is not None):
                try:
                    byok_key, byok_source = await self._resolve_api_key_and_source(
                        chat_id, base_url=profile.base_url)
                    if byok_source == "chat":
                        api_key, source = byok_key, byok_source
                except NoApiKeyForChat:
                    raise
            leg_stats = _new_transport_stats()
            if profile_index > 0:
                if profile_index == 1:
                    _latency_counter("fallback_calls", 1)
                _latency_counter("fallback_legs", 1)
            profile_started = time.monotonic()
            try:
                post_kwargs = {
                    "api_key": api_key,
                    "base_url": profile.base_url,
                    "sent": sent,
                    "module": module,
                    "step": step,
                    "transport_stats": leg_stats,
                }
                if supervised_transport is not None:
                    post_kwargs.update({
                        "budget": supervised_transport.get("budget"),
                        "max_retries": int(
                            supervised_transport.get("max_retries", 1)),
                        "retry_statuses": tuple(
                            supervised_transport.get("retry_statuses", ()) or ()),
                        "timeout": supervised_transport.get("timeout"),
                        "budget_reason_label": str(
                            supervised_transport.get("budget_reason_label") or ""),
                    })
                response = await self._post(
                    "/chat/completions", payload, **post_kwargs)
                try:
                    data = response.json()
                except ValueError as exc:
                    raise LLMBadResponseError(
                        "role chain: invalid JSON response") from exc
                classified = classify_chat_response(data)
                if classified.kind != RESPONSE_KIND_TEXT or not classified.content:
                    raise LLMBadResponseError(
                        "role chain: no final text | "
                        f"kind={classified.kind}")
            except NoApiKeyForChat as exc:
                _merge_transport_stats(transport_stats, leg_stats)
                self._record_sent_attempts(
                    sent, payload=payload, messages=messages,
                    module=module, step=step,
                    correlation_id=correlation_id, chat_id=chat_id,
                    status="error", error=type(exc).__name__,
                    task_id=task_id)
                raise
            except LLMError as exc:
                _merge_transport_stats(transport_stats, leg_stats)
                if profile_index > 0:
                    _latency_counter("fallback_attempts",
                                     int(leg_stats.get("attempts") or 0))
                    _latency_sample("fallback_ms",
                                    float(leg_stats.get("total_ms") or 0.0))
                    _latency_counter("fallback_failures", 1)
                previous_error = exc
                category = str(getattr(exc, "error_category", "") or
                               classify_llm_failure(exc))
                failures.append(LLMProviderAttempt(
                    channel=profile.name, model=profile.model,
                    provider=_provider_host(profile.base_url),
                    error_type=type(exc).__name__,
                    error=_safe_exc_text(exc),
                    error_category=category,
                    error_code=str(getattr(exc, "error_code", "") or "") or None))
                logger.warning(
                    "LLM role leg failed | role=%s | channel=%s | provider=%s "
                    "| model=%s | category=%s | error_code=%s | error_type=%s "
                    "| retry_after=%s | circuit=%s | latency_ms=%.0f | "
                    "correlation_id=%s | step=%s",
                    role, profile.name, _provider_host(profile.base_url),
                    profile.model, category,
                    str(getattr(exc, "error_code", "") or "-"),
                    type(exc).__name__,
                    getattr(exc, "retry_after_seconds", None),
                    bool(getattr(exc, "circuit_open", False)),
                    (time.monotonic() - profile_started) * 1000.0,
                    correlation_id or "-", step or "-")
                self._record_sent_attempts(
                    sent, payload=payload, messages=messages, module=module,
                    step=step, correlation_id=correlation_id, chat_id=chat_id,
                    status="error", error=type(exc).__name__, task_id=task_id)
                continue
            _merge_transport_stats(transport_stats, leg_stats)
            if profile_index > 0:
                _latency_counter("fallback_attempts",
                                 int(leg_stats.get("attempts") or 0))
                _latency_sample("fallback_ms",
                                float(leg_stats.get("total_ms") or 0.0))
                _latency_counter("fallback_successes", 1)
            content = classified.content
            if failures:
                logger.warning(
                    "LLM role fallback selected | role=%s | provider=%s | "
                    "model=%s | legs=%s | latency_ms=%.0f | correlation_id=%s",
                    role, _provider_host(profile.base_url), profile.model,
                    ";".join(
                        f"{f.channel}:{f.model}:{f.error_type}:"
                        f"{f.error_category or '-'}" for f in failures)[:240],
                    (time.monotonic() - profile_started) * 1000.0,
                    correlation_id or "-")
            self._record_sent_call(
                sent, payload=payload, messages=messages, module=module,
                step=step, correlation_id=correlation_id, chat_id=chat_id,
                task_id=task_id)
            await self._record_global_usage(chat_id, content, source=source)
            usage = data.get("usage") if isinstance(data, dict) else None
            await self._record_analytics(
                usage, messages, content, source=source, module=module,
                step=step, correlation_id=correlation_id, chat_id=chat_id,
                model=profile.model)
            finish_reason, finish_reason_raw = _choice_finish_reason(data)
            _reason_cat = ""
            if profile_index > 0:
                for _fail in reversed(failures):
                    if getattr(_fail, "error_category", ""):
                        _reason_cat = str(_fail.error_category)
                        break
                if not _reason_cat:
                    _reason_cat = routing.CATEGORY_UNKNOWN
            _fb_profile = profiles[1] if len(profiles) > 1 else None
            self._note_runtime_route(
                reserve=profile_index > 0, model=profile.model,
                provider=_provider_host(profile.base_url),
                primary_model=profiles[0].model,
                primary_provider=_provider_host(profiles[0].base_url),
                reserve_model=(_fb_profile.model if _fb_profile
                               else self._fallback_model),
                reserve_provider=(
                    _provider_host(_fb_profile.base_url) if _fb_profile
                    else _provider_host(self._fallback_base_url)),
                reason_category=_reason_cat)
            return LLMCompletion(
                text=content, finish_reason=finish_reason,
                provider=_provider_host(profile.base_url), model=profile.model,
                usage=usage if isinstance(usage, dict) else None,
                max_output_tokens_sent=_sent_max_output_tokens(payload),
                attempt=len(failures) + 1, correlation_id=correlation_id,
                fallback_chain=tuple(failures),
                finish_reason_raw=finish_reason_raw,
                sent_body=copy.deepcopy(payload),
                response_kind=classified.kind,
                reasoning_chars=int(classified.reasoning_chars))
        if previous_error is not None:
            raise previous_error
        raise LLMError(f"no configured text profiles for role={role}")

    def _text_role_profiles(self, role: str):
        """Return the configured role chain with legacy client values appended."""
        from services.model_slots import TextModelProfile, resolve_text_profiles

        normalized_role = str(role).strip().lower()
        profiles = tuple(resolve_text_profiles().get(normalized_role, ()))
        legacy_primary = TextModelProfile(
            name="answers.primary", base_url=self._base_url,
            model=self._chat_model, api_key=self._current_api_key(),
            source="answers")
        legacy_reserve = TextModelProfile(
            name="answers.reserve", base_url=self._fallback_base_url,
            model=self._fallback_model, api_key=self._current_fallback_key(),
            source="answers", role="answers", slot="answers.reserve",
            evidence="client_legacy_reserve")
        extra_urls = self._chat_extra_urls()
        def _chat_ok(profile):
            return bool(profile.configured) and not routing.chat_capability_denial(
                profile.base_url, hot_get=hot.get, extra_chat_urls=extra_urls,
                model=profile.model,
                purpose=getattr(profile, "purpose", "chat") or "chat",
                slot=getattr(profile, "slot", "") or profile.name,
                role=getattr(profile, "role", ""),
                task_id=getattr(profile, "task_id", ""),
                inheritance=getattr(profile, "inherited_from", "") or "",
                connection_id=getattr(profile, "connection_id", ""),
                purpose_evidence=getattr(profile, "evidence", "") or None)
        legacy_primary_ok = _chat_ok(legacy_primary)
        legacy_reserve_ok = _chat_ok(legacy_reserve)
        if normalized_role == "service" and not profiles:
            profiles = tuple(p for p in (legacy_primary, legacy_reserve)
                             if _chat_ok(p))
        elif legacy_primary_ok and all(
                profile.identity != legacy_primary.identity
                for profile in profiles):
            profiles = (*profiles, legacy_primary)
        if legacy_reserve_ok and all(
                profile.identity != legacy_reserve.identity
                for profile in profiles):
            profiles = (*profiles, legacy_reserve)
        unique_profiles = []
        seen_profiles = set()
        for profile in profiles:
            if _chat_ok(profile) and profile.identity not in seen_profiles:
                seen_profiles.add(profile.identity)
                unique_profiles.append(profile)
        return tuple(unique_profiles)

    @_instrument_logical_call
    async def generate_background(self, messages: list[dict[str, str]], *,
                                  purpose: str,
                                  deadline: float | None = None,
                                  max_attempts: int | None = None) -> str:
        """F1 (ADR-1024-6 D1): отдельный канал для ФОНОВЫХ LLM-вызовов.

        Не участвует в ``physical-two-call`` (не пишет System-2 аналитику) и
        НЕ меняет общие ``self._budget``/``self._max_retries``. Использует
        глобальный ключ (chat-независимо).

        ``deadline``/``max_attempts`` — необязательные per-call override.
        ``None`` означает действующую транспортную политику клиента
        (hot-config ``models.llm_timeout``/``models.llm_total_budget``/
        ``models.llm_max_retries``): только она владеет таймаутом, бюджетом,
        backoff и числом попыток. Caller не изобретает собственный бюджет
        там, где достаточно штатной политики; при исчерпании попыток
        бросается ``LLMError``-подкласс — решение (повтор/отброс батча)
        принимает caller.
        """
        # P0 SMART transport: hot-apply модели/адреса/политики на входе.
        self._refresh_chat_model()
        self._refresh_transport_policy()
        key = self._current_api_key()
        payload = {"model": self._chat_model, "messages": messages}
        sent: list = [("primary", payload)]
        # None → действующая транспортная политика (не подменяем её локальной
        # константой): budget=None/max_retries=None читаются в `_post`.
        budget = None if deadline is None else float(deadline)
        max_retries = (None if max_attempts is None
                       else max(0, int(max_attempts) - 1))
        try:
            response = await self._post(
                "/chat/completions", payload, api_key=key,
                budget=budget,
                max_retries=max_retries,
                module="background", step=str(purpose or "background"))
        except Exception as exc:
            self._record_sent_call(
                sent, payload=payload, messages=messages, module="background",
                step=str(purpose or "background"), correlation_id=None,
                chat_id=None, status="error", error=type(exc).__name__)
            raise
        try:
            data = response.json()
        except ValueError as exc:
            self._record_sent_call(
                sent, payload=payload, messages=messages, module="background",
                step=str(purpose or "background"), correlation_id=None,
                chat_id=None, status="error", error="LLMBadResponseError")
            raise LLMBadResponseError(
                "chat/completions background: invalid JSON response") from exc
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            self._record_sent_call(
                sent, payload=payload, messages=messages, module="background",
                step=str(purpose or "background"), correlation_id=None,
                chat_id=None, status="error", error="LLMBadResponseError")
            raise LLMBadResponseError(
                "chat/completions background: no choices[0].message.content"
            ) from exc
        if not isinstance(content, str) or not content.strip():
            self._record_sent_call(
                sent, payload=payload, messages=messages, module="background",
                step=str(purpose or "background"), correlation_id=None,
                chat_id=None, status="error", error="LLMBadResponseError")
            raise LLMBadResponseError("chat/completions background: empty content")
        # INS-TRACE: фоновый канал фиксируется тем же bounded-журналом — и
        # только после валидного ответа (review r2 F4: не «ok» перед падением).
        self._record_sent_call(
            sent, payload=payload, messages=messages, module="background",
            step=str(purpose or "background"), correlation_id=None, chat_id=None)
        logger.info(
            "LLM background OK | purpose=%s | model=%s | out_chars=%d",
            purpose, self._chat_model, len(content))
        return content

    # ── F3/T-1439 (cognition-deep-sleep, ADR-1013-1): роутер воркеров ───────
    # Единые PG-ключи выделенных LLM (role history → intel_history,
    # background → intel_bg, reflection → intel_reflection). Пустые поля →
    # основная модель (no-op, нулевой регресс); ошибка dedicated → фоллбэк на
    # основную. R17: ключ не логируем.
    # Раунд 10.14 (F1 anti-echo-self-reply): роль `reflection` — экстрактор
    # сути self-ответа (F8 может наполнить keys/models.intel_reflection_*;
    # при пустых полях — прозрачный фоллбэк на основную модель).
    _WORKER_ROLE_PREFIX = {
        "history": "intel_history",
        "background": "intel_bg",
        "bg": "intel_bg",
        "reflection": "intel_reflection",
    }
    # Existing worker roles → canonical text-task identity of the registry.
    _WORKER_TASKS = {
        "intel_history": "intel.history",
        "intel_bg": "intel.background",
        "intel_reflection": "intel.reflection",
    }

    @_instrument_logical_call
    async def _generate_worker_completion(
            self, role: str, messages: list[dict[str, str]],
            *, temperature: float | None = None,
            chat_id: int | None = None,
            task_id: str | None = None) -> LLMCompletion:
        from services.model_slots import resolve_task_text_profiles

        slug = self._WORKER_ROLE_PREFIX.get(str(role or "").strip().lower())
        if slug is None:
            raise ValueError(f"unknown worker role: {role!r}")
        task_id = task_id or self._WORKER_TASKS[slug]
        profiles = resolve_task_text_profiles(task_id)
        return await self._generate_role_with_metadata(
            "service", messages, temperature=temperature, chat_id=chat_id,
            module="worker", step=str(role or "worker"),
            profiles_override=profiles, task_id=task_id)

    async def generate_worker(self, role: str, messages: list[dict[str, str]],
                              *, temperature: float | None = None,
                              chat_id: int | None = None,
                              task_id: str | None = None) -> str:
        """Вызов выделенной LLM роли воркера (`history` | `background` |
        `reflection`) через канонический реестр текстовых задач.

        ``task_id`` narrows the stage to its own registry entry (dream,
        nostalgia, lore worker); without it the historical role → intel task
        mapping applies. The saved dedicated connection (`models.intel_*`)
        keeps its priority, a reference override of the same task applies
        next, and the effective service chain (→ answers → answers reserve) is
        the honest fallback. Пустые поля → shared service chain (главная —
        terminal fallback). R17: ключи не логируются."""
        completion = await self._generate_worker_completion(
            role, messages, temperature=temperature, chat_id=chat_id,
            task_id=task_id)
        return completion.text

    async def generate_worker_with_metadata(
            self, role: str, messages: list[dict[str, str]],
            *, temperature: float | None = None,
            chat_id: int | None = None,
            task_id: str | None = None) -> LLMCompletion:
        """Тот же worker-вызов, но с ``finish_reason``/usage для продолжения
        обрезанного ответа через существующий ``services.l2_continuation``."""
        return await self._generate_worker_completion(
            role, messages, temperature=temperature, chat_id=chat_id,
            task_id=task_id)

    @_instrument_logical_call
    async def generate_chat(self, messages, *, temperature: float | None = None,
                            tools: list[dict] | None = None,
                            tool_choice: str | dict = "auto",
                            chat_id: int | None = None,
                            module: str | None = None,
                            step: str | None = None,
                            correlation_id: str | None = None,
                            tool_name: str = "",
                            fallback_payload_adapter=None,
                            max_output_tokens: int | None = None,
                            role: str | None = None,
                            profiles_override=None,
                            transport_stats: dict | None = None
                            ) -> "LLMChatResult":
        """POST /chat/completions с tools/tool_choice (Эпик 04.09.2026, 3.3).

        Контракт {model, messages}: температура — как в generate (None →
        ключа нет); tools/tool_choice добавляются в payload ТОЛЬКО когда
        tools передан. Ретраи/фоллбэк _post/_fallback_with_retries — как в
        generate (payload сквозной). Парсинг: content (может быть None при
        tool_calls) + tool_calls + finish_reason. Легаси generate() НЕ
        меняется (0 регрессий, FR-10/AC-2.1).

        MCA-23 фаза 2 (§Model slots): ``max_output_tokens`` — тот же
        контракт, что в generate(): None/<=0 → ключ ``max_tokens`` в
        payload НЕ добавляется (байт-паритет всех прежних tool-вызовов);
        передаётся только явно longform-планами (services/response_extent).
        Ключ переживает fallback-recompose (адаптер меняет только messages).
        Раунд 10 (F-7 §5.2): chat_id — BYOK-слой (см. generate). ФИКС R6:
        key/source — per-call локалы.

        ASAP-3.2 (ADR-1028-5 D10, §44–§46): ``fallback_payload_adapter`` —
        тот же контракт, что в ``generate()``: callable ``(payload) ->
        payload``; вызывается РОВНО ОДИН раз при переключении на fallback
        ДО отправки — recompose ПОЛНОГО logical context (messages +
        tool schemas + tool state) под окно fallback-модели. Tool
        schemas входят в fallback budget (§45) — recompose обязан их
        учитывать (адаптер получает payload с ``tools``/``tool_choice``).
        None/ошибка адаптера → payload байт-в-байт прежний (fail-open с
        громкой oversized-risk диагностикой, паритет generate()).
        """
        if str(role or "").strip().lower() in {"answers", "service"}:
            return await self._generate_role_chat(
                str(role).strip().lower(), messages, temperature=temperature,
                tools=tools, tool_choice=tool_choice, chat_id=chat_id,
                module=module, step=step, correlation_id=correlation_id,
                tool_name=tool_name,
                fallback_payload_adapter=fallback_payload_adapter,
                max_output_tokens=max_output_tokens,
                profiles_override=profiles_override,
                transport_stats=transport_stats)

        # P0 SMART transport: hot-apply модели/адреса/политики на входе.
        self._refresh_chat_model()
        self._refresh_transport_policy()
        key, source = await self._resolve_api_key_and_source(chat_id)
        payload = {"model": self._chat_model, "messages": messages}
        if temperature is not None:
            payload["temperature"] = temperature
        if tools is not None:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice
        # MCA-23 фаза 2 (§Model slots): модельный слот длины — тот же
        # контракт, что в generate(); None → ключа нет (паритет).
        if max_output_tokens is not None:
            try:
                _max_out = int(max_output_tokens)
            except (TypeError, ValueError):
                _max_out = 0
            if _max_out > 0:
                payload["max_tokens"] = _max_out
        # F7 (review iter1): фактически использованная модель (фоллбэк).
        used_model = self._chat_model
        primary_failure: BaseException | None = None
        # INS-EXACT/INS-TRACE: тот же bounded-журнал, что у generate().
        sent: list = []
        try:
            response = await self._post_with_key(
                "/chat/completions", payload, chat_id=chat_id, key=key,
                sent=sent, module=module, step=step,
                transport_stats=transport_stats)
        except NoApiKeyForChat:
            raise
        except LLMError as exc:
            primary_failure = exc
            # INS-TRACE: все фактические попытки primary (ретраи видны),
            # а не только последнее тело — как в generate().
            self._record_sent_attempts(
                sent, payload=payload, messages=messages, module=module,
                step=step, correlation_id=correlation_id, chat_id=chat_id,
                status="error", error=type(exc).__name__)
            fb_allowed, fb_denied = self._fallback_chat_allowed()
            if (not fb_allowed or isinstance(exc, LLMBadResponseError)):
                if self._fallback_active and fb_denied:
                    logger.warning(
                        "LLM fallback skipped | provider=%s | model=%s | "
                        "category=%s | reason=%s",
                        _provider_host(self._fallback_base_url),
                        self._fallback_model,
                        routing.CATEGORY_UNSUPPORTED, fb_denied)
                raise
            _LLM_STATS["fallbacks"] += 1
            logger.warning(
                "LLM fallback attempt | primary_error=%s | provider=%s | "
                "category=%s | error_code=%s | retry_after=%s | circuit=%s",
                exc, _provider_host(self._fallback_base_url),
                getattr(exc, "error_category", "") or classify_llm_failure(exc),
                getattr(exc, "error_code", "") or "-",
                getattr(exc, "retry_after_seconds", None),
                bool(getattr(exc, "circuit_open", False)))
            if fallback_payload_adapter is not None:
                adapter_failed = False
                try:
                    adapted = fallback_payload_adapter(payload)
                    if isinstance(adapted, tuple) and len(adapted) == 2:
                        # UR-F шаг 1 (Q6): адаптер возвращает (body,
                        # prepared-вариант); вариант держит сервис, здесь нужен
                        # только body.
                        adapted = adapted[0]
                    if isinstance(adapted, dict) and adapted.get("messages"):
                        payload = adapted
                        logger.info(
                            "LLM fallback recompose | blocks_ok=1 | "
                            "tools=%s",
                            "kept" if adapted.get("tools") else "none")
                    else:
                        # UR-11b: непригодная форма — fallback-транспорт
                        # получать primary payload НЕ должен (honest refusal).
                        logger.warning(
                            "LLM fallback recompose invalid (shape) — "
                            "fallback skipped | capacity_error=1 | "
                            "adapted_type=%s", type(adapted).__name__)
                        adapter_failed = True
                except Exception:
                    # UR-11b: recompose failure — fallback skipped, исходная
                    # primary-ошибка пробрасывается; primary as-is запрещён.
                    logger.warning(
                        "LLM fallback recompose FAILED — fallback skipped | "
                        "capacity_error=1 | tools_in_payload=%s",
                        bool(payload.get("tools")), exc_info=True)
                    adapter_failed = True
                if adapter_failed:
                    raise exc
            _latency_counter("fallback_calls", 1)
            fallback_kwargs = {"sent": sent}
            try:
                from services.model_slots import accepts_kwarg
                if accepts_kwarg(self._fallback_with_retries,
                                 "transport_stats"):
                    fallback_kwargs["transport_stats"] = transport_stats
            except Exception:      # pragma: no cover — legacy test shape
                pass
            fb_response = await self._fallback_with_retries(
                payload, **fallback_kwargs)
            if fb_response is None:
                # review r2 F2: общий провал — в журнал пишутся ВСЕ фактические
                # fallback-попытки (status=error), последняя = last actual.
                self._record_sent_attempts(
                    sent, payload=payload, messages=messages, module=module,
                    step=step, correlation_id=correlation_id, chat_id=chat_id,
                    status="error", error=type(exc).__name__, channel="fallback")
                raise exc from None
            response = fb_response
            used_model = self._fallback_model
            logger.warning("LLM fallback OK | model=%s", self._fallback_model)
        try:
            data = response.json()
        except ValueError as exc:
            self._record_sent_call(
                sent, payload=payload, messages=messages, module=module,
                step=step, correlation_id=correlation_id, chat_id=chat_id,
                status="error", error="LLMBadResponseError")
            raise LLMBadResponseError("chat/completions: invalid JSON response") from exc
        # P0 L1 (2026-11-17): тот же единый нормализатор, что у generate()/
        # dedicated-Generate: content (строка/null/пустая/content-parts),
        # tool_calls, reasoning-алиасы и ошибка внутри HTTP 200 разбираются
        # один раз и одинаково. Reasoning НЕ смешивается с content.
        classified = classify_chat_response(data)
        # P0 L1 (review D1): сырой `choices` здесь больше НЕ индексируется —
        # `{"0": {...}}`/`5`/`{}`/None давали KeyError/TypeError мимо
        # LLMError-обработки (`tool_loop` ловит только LLMError). Всё, что
        # нужно, отдаёт единый классификатор.
        content = classified.content
        tool_calls = list(classified.tool_calls) or None
        reasoning_text = classified.reasoning
        if classified.kind not in (RESPONSE_KIND_TEXT,
                                   RESPONSE_KIND_TOOL_CALLS) \
                and not reasoning_text:
            # review r2 F3: HTTP 200 с пустым content — реальный вызов, но
            # ответ невалиден: журнал не должен молча терять эту попытку.
            self._record_sent_call(
                sent, payload=payload, messages=messages, module=module,
                step=step, correlation_id=correlation_id, chat_id=chat_id,
                status="error", error="LLMBadResponseError")
            reason = classified.kind
            if classified.error_code:
                reason = f"{reason}:{classified.error_code}"
            exc = LLMBadResponseError(
                "chat/completions: empty content (no tool_calls) | "
                f"kind={reason} | finish_reason={classified.finish_reason}")
            exc.response_kind = classified.kind
            exc.llm_finish_reason = classified.finish_reason
            exc.reasoning_chars = int(classified.reasoning_chars)
            raise exc
        logger.info(
            "LLM generate_chat OK | model=%s | out_chars=%s | tool_calls=%d",
            self._chat_model,
            len(str(content)) if content is not None else "-",
            len(tool_calls) if tool_calls else 0,
        )
        if classified.reasoning_only:
            # Reasoning-only ответ: штатной деградации (молчание/🗿) — без
            # нештатного LLMBadResponseError. Содержимое черновика не логируем.
            logger.warning(
                "LLM generate_chat reasoning-only | model=%s | "
                "reasoning_chars=%d | finish_reason=%s",
                self._chat_model, int(classified.reasoning_chars),
                classified.finish_reason)
        content_text = content if classified.kind == RESPONSE_KIND_TEXT else None
        # INS-TRACE: tool-calling вызов фиксируется тем же журналом (реальный
        # Stage-1/tool вызов — не только generate()).
        self._record_sent_call(
            sent, payload=payload, messages=messages, module=module,
            step=step or "tool_call", correlation_id=correlation_id,
            chat_id=chat_id)
        await self._record_global_usage(chat_id, content_text, source=source)
        usage = classified.usage
        await self._record_analytics(usage, messages, content, source=source,
                                     module=module, step=step,
                                     correlation_id=correlation_id,
                                     chat_id=chat_id, model=used_model,
                                     tool_name=tool_name)
        _chat_channel, _chat_body = _sent_body(sent, payload)
        _chat_provider = _provider_host(
            self._fallback_base_url if _chat_channel == "fallback"
            else self._base_url)
        _chat_model = str(_chat_body.get("model") or used_model)
        if _chat_channel == "fallback":
            self._note_runtime_route(
                reserve=True, model=_chat_model, provider=_chat_provider,
                reason_exc=primary_failure,
                reason_category=(
                    str(getattr(primary_failure, "error_category", "") or "")
                    or routing.CATEGORY_UNKNOWN))
        else:
            self._note_runtime_route(
                reserve=False, model=_chat_model, provider=_chat_provider)
        return LLMChatResult(
            content=content_text,
            tool_calls=tool_calls,
            finish_reason=classified.finish_reason_raw,
            reasoning=reasoning_text,
            response_kind=classified.kind,
            # UR-F шаг 1 (Q1): фактически отправленный body (после fallback).
            sent_body=(copy.deepcopy(_sent_body(sent, payload)[1])
                       if isinstance(_sent_body(sent, payload)[1], dict)
                       else None),
        )

    async def _generate_role_chat(
        self, role: str, messages, *, temperature: float | None = None,
        tools: list[dict] | None = None, tool_choice: str | dict = "auto",
        chat_id: int | None = None, module: str | None = None,
        step: str | None = None, correlation_id: str | None = None,
        tool_name: str = "", fallback_payload_adapter=None,
        max_output_tokens: int | None = None,
        profiles_override=None,
        transport_stats: dict | None = None) -> "LLMChatResult":
        """Role chain for tool calls, preserving the normal transport ledger."""
        from services.model_slots import resolve_text_profiles

        profiles = (profiles_override if profiles_override is not None
                    else resolve_text_profiles().get(role, ()))
        role_failures: list[LLMProviderAttempt] = []
        profiles = self._filter_chat_profiles(
            profiles, role=role, failures=role_failures,
            extra_urls=self._chat_extra_urls())
        if not profiles:
            if role_failures:
                raise LLMUnsupportedCapabilityError(
                    f"no chat-capable text profiles for role={role} | "
                    f"category={routing.CATEGORY_UNSUPPORTED}")
            raise LLMError(f"no configured text profiles for role={role}")
        base_payload = {"messages": messages}
        if temperature is not None:
            base_payload["temperature"] = temperature
        if tools is not None:
            base_payload["tools"] = tools
            base_payload["tool_choice"] = tool_choice
        if max_output_tokens is not None:
            try:
                limit = int(max_output_tokens)
            except (TypeError, ValueError):
                limit = 0
            if limit > 0:
                base_payload["max_tokens"] = limit
        failures: list[LLMProviderAttempt] = list(role_failures)
        last_error: BaseException | None = None
        for index, profile in enumerate(profiles):
            payload = dict(base_payload)
            if index and fallback_payload_adapter is not None:
                try:
                    adapted = fallback_payload_adapter(payload)
                    if isinstance(adapted, tuple) and len(adapted) == 2:
                        adapted = adapted[0]
                    if not isinstance(adapted, dict) or not adapted.get("messages"):
                        raise ValueError("invalid fallback payload shape")
                    payload = adapted
                except Exception as exc:
                    last_error = exc
                    failures.append(LLMProviderAttempt(
                        channel=profile.name, model=profile.model,
                        provider=_provider_host(profile.base_url),
                        error_type=type(exc).__name__,
                        error=_safe_exc_text(exc)))
                    continue
            payload["model"] = profile.model
            sent: list = []
            api_key = profile.api_key
            source = "global"
            leg_stats = _new_transport_stats()
            if index > 0:
                if index == 1:
                    _latency_counter("fallback_calls", 1)
                _latency_counter("fallback_legs", 1)
            if profile.name == "answers.primary" and chat_id is not None:
                byok_key, byok_source = await self._resolve_api_key_and_source(
                    chat_id, base_url=profile.base_url)
                if byok_source == "chat":
                    api_key, source = byok_key, byok_source
            profile_started = time.monotonic()
            try:
                response = await self._post(
                    "/chat/completions", payload, api_key=api_key,
                    base_url=profile.base_url, sent=sent, module=module,
                    step=step, transport_stats=leg_stats)
                try:
                    data = response.json()
                except ValueError as exc:
                    raise LLMBadResponseError(
                        "role chat: invalid JSON response") from exc
                classified = classify_chat_response(data)
                if classified.kind not in (
                        RESPONSE_KIND_TEXT, RESPONSE_KIND_TOOL_CALLS) \
                        and not classified.reasoning_only:
                    raise LLMBadResponseError(
                        "role chat: no usable completion | "
                        f"kind={classified.kind}")
            except NoApiKeyForChat as exc:
                _merge_transport_stats(transport_stats, leg_stats)
                self._record_sent_attempts(
                    sent, payload=payload, messages=messages, module=module,
                    step=step, correlation_id=correlation_id, chat_id=chat_id,
                    status="error", error=type(exc).__name__)
                raise
            except LLMError as exc:
                _merge_transport_stats(transport_stats, leg_stats)
                if index > 0:
                    _latency_counter("fallback_attempts",
                                     int(leg_stats.get("attempts") or 0))
                    _latency_sample("fallback_ms",
                                    float(leg_stats.get("total_ms") or 0.0))
                    _latency_counter("fallback_failures", 1)
                last_error = exc
                category = str(getattr(exc, "error_category", "") or
                               classify_llm_failure(exc))
                failures.append(LLMProviderAttempt(
                    channel=profile.name, model=profile.model,
                    provider=_provider_host(profile.base_url),
                    error_type=type(exc).__name__,
                    error=_safe_exc_text(exc),
                    error_category=category,
                    error_code=str(getattr(exc, "error_code", "") or "") or None))
                logger.warning(
                    "LLM role chat leg failed | role=%s | channel=%s | "
                    "provider=%s | model=%s | category=%s | error_code=%s | "
                    "error_type=%s | retry_after=%s | circuit=%s | "
                    "latency_ms=%.0f | correlation_id=%s",
                    role, profile.name, _provider_host(profile.base_url),
                    profile.model, category,
                    str(getattr(exc, "error_code", "") or "-"),
                    type(exc).__name__,
                    getattr(exc, "retry_after_seconds", None),
                    bool(getattr(exc, "circuit_open", False)),
                    (time.monotonic() - profile_started) * 1000.0,
                    correlation_id or "-")
                self._record_sent_attempts(
                    sent, payload=payload, messages=messages, module=module,
                    step=step, correlation_id=correlation_id, chat_id=chat_id,
                    status="error", error=type(exc).__name__)
                continue
            _merge_transport_stats(transport_stats, leg_stats)
            if index > 0:
                _latency_counter("fallback_attempts",
                                 int(leg_stats.get("attempts") or 0))
                _latency_sample("fallback_ms",
                                float(leg_stats.get("total_ms") or 0.0))
                _latency_counter("fallback_successes", 1)
            content = (classified.content
                       if classified.kind == RESPONSE_KIND_TEXT else None)
            self._record_sent_call(
                sent, payload=payload, messages=messages, module=module,
                step=step, correlation_id=correlation_id, chat_id=chat_id)
            await self._record_global_usage(chat_id, content, source=source)
            await self._record_analytics(
                data.get("usage") if isinstance(data, dict) else None,
                messages, content, source=source, module=module, step=step,
                correlation_id=correlation_id, chat_id=chat_id,
                model=profile.model, tool_name=tool_name)
            _reason_cat = ""
            if index > 0:
                for _fail in reversed(failures):
                    if getattr(_fail, "error_category", ""):
                        _reason_cat = str(_fail.error_category)
                        break
                if not _reason_cat:
                    _reason_cat = routing.CATEGORY_UNKNOWN
            _fb_profile = profiles[1] if len(profiles) > 1 else None
            self._note_runtime_route(
                reserve=index > 0, model=profile.model,
                provider=_provider_host(profile.base_url),
                primary_model=profiles[0].model,
                primary_provider=_provider_host(profiles[0].base_url),
                reserve_model=(_fb_profile.model if _fb_profile
                               else self._fallback_model),
                reserve_provider=(
                    _provider_host(_fb_profile.base_url) if _fb_profile
                    else _provider_host(self._fallback_base_url)),
                reason_category=_reason_cat)
            return LLMChatResult(
                content=content,
                tool_calls=list(classified.tool_calls) or None,
                finish_reason=classified.finish_reason_raw,
                reasoning=classified.reasoning,
                response_kind=classified.kind,
                sent_body=copy.deepcopy(payload),
                fallback_chain=tuple(failures),
            )
        if last_error is not None:
            raise last_error
        raise LLMError(f"no configured text profiles for role={role}")

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """POST /embeddings → data[i].embedding. Raises LLMError on any failure (R3).

        Embed-фоллбэк (EMBEDDING_FALLBACK_*, независим от chat-фоллбэка
        62.4): при LLMError primary (кроме LLMBadResponseError) и активном
        embed-фоллбэке — КАСКАД по ключам: каждый ключ (с ретраями
        транзиентных отказов EMBEDDING_FALLBACK_MAX_RETRIES) на
        {EMBEDDING_FALLBACK_BASE_URL}/embeddings; фейл ВСЕХ ключей → проброс
        ИСХОДНОГО исключения primary (KNN→FTS-каскад в summary_memory решает
        деградацию)."""
        # P0 SMART transport: политика — на входе; для embed действует
        # технический потолок 60с (не 180с чата), per-request окно в _post.
        self._refresh_transport_policy()
        if not texts:
            return []
        # Resolve one coherent snapshot before the first await. A concurrent
        # save can only affect the next request, not a retry of this one.
        fallbacks = self._embed_fallback_profiles
        used_model = (hot.get("models.embedding_model_name", self._embed_model)
                      or self._embed_model)
        base = (hot.get("models.embedding_base_url", self._embed_base_url)
                or self._embed_base_url)
        try:
            response = await self._post(
                "/embeddings",
                {"model": used_model, "input": texts},
                api_key=self._current_embed_api_key(),
                base_url=(base or self._base_url).rstrip("/"),
                channel="embed",
                module="embedding", step="embed",
            )
        except LLMError as exc:
            if not fallbacks or isinstance(exc, LLMBadResponseError):
                raise
            fb_response = None
            fb_idx = 0
            fb_model = self._embed_fallback_model
            # D11 (13C.1): каскад по НЕЗАВИСИМЫМ профилям (Fallback 1 →
            # Fallback 2), у каждого свой base_url/model/key.
            for idx, prof in enumerate(fallbacks):
                logger.warning(
                    "LLM embed fallback attempt | profile=%s | primary_error=%s",
                    prof.get("alias") or idx, f"{type(exc).__name__}: {exc}",
                )
                fb_response = await self._embed_fallback_with_retries(
                    {"input": texts}, prof["key"],
                    base_url=prof.get("base_url") or None,
                    model=prof.get("model") or None)
                if fb_response is not None:
                    fb_idx = idx
                    fb_model = prof.get("model") or self._embed_fallback_model
                    break
                logger.warning("LLM embed fallback profile %s failed",
                               prof.get("alias") or idx)
            if fb_response is None:
                # Задача 2: человекочитаемая причина + рекомендация (консоль)
                logger.warning(
                    "LLM embed fallback exhausted | profiles=%d | reason=%s",
                    len(fallbacks),
                    humanize_embed_error(exc))
                raise exc from None
            response = fb_response
            used_model = fb_model
            logger.warning("LLM embed fallback OK | model=%s | profile_idx=%d",
                           used_model, fb_idx)
        try:
            data = response.json()
        except ValueError as exc:
            raise LLMBadResponseError("embeddings: invalid JSON response") from exc
        try:
            vectors = [item["embedding"] for item in data["data"]]
        except (KeyError, TypeError) as exc:
            raise LLMBadResponseError("embeddings: no data[].embedding in response") from exc
        vectors = _validate_embed_vectors(vectors, len(texts))
        # EMBED-META-WIRE: фактические метаданные ответа — для пробы
        # совместимости (возвращаемое значение не меняется).
        self.last_embed_meta = _embed_response_meta(data, vectors)
        logger.info(
            "LLM embed OK | model=%s | texts=%d", used_model, len(vectors)
        )
        await self._record_embedding_analytics(data, texts, model=used_model)
        return vectors

    async def embed_once(
        self,
        texts: list[str],
        *,
        api_key: str,
        base_url: str | None = None,
        model: str | None = None,
        max_retries: int = 0,
        retry_statuses: tuple[int, ...] | None = (),
    ) -> list[list[float]]:
        """ASAP-4 (spec §1 A.2/A.3, ADR-1028-7 D1.2): embed ОДНИМ credential
        БЕЗ key-каскада и без нижнеуровневых quota-ретраев — точка
        переиспользования сети/клиентов `LLMClient` адаптером
        `EmbeddingProviderAdapter` (EmbeddingExecutor — единственный владелец
        retry-policy).

        * api_key обязателен (контрол-плейн сам выбирает credential);
        * base_url/model — override (None → embed-дефолты клиента);
        * max_retries — transport retry нижнего слоя (0–1 по контракту A.2);
        * retry_statuses=() (default) → 429/5xx отдаются наверх немедленно
          как исключения (Executor классифицирует); None → нижний слой
          ретраит 429/5xx как раньше (не используется контрол-плейном).
        R17: ключ не логируется; тело ответа не логируется на 429.

        НЕ трогает каскад `embed()` (62.4) — тот остаётся legacy-контуром
        `EMBED_CONTROL_PLANE_ENABLED=false` (бит-в-бит)."""
        # P0 SMART transport: политика — на входе (тот же embed-cap 60с).
        self._refresh_transport_policy()
        if not texts:
            return []
        used_model = model or self._embed_model
        response = await self._post(
            "/embeddings",
            {"model": used_model, "input": texts},
            api_key=api_key,
            base_url=(base_url or self._embed_base_url),
            channel="embed",
            max_retries=max_retries,
            retry_statuses=retry_statuses,
            module="embedding", step="embed",
        )
        try:
            data = response.json()
        except ValueError as exc:
            raise LLMBadResponseError("embeddings: invalid JSON response") from exc
        try:
            vectors = [item["embedding"] for item in data["data"]]
        except (KeyError, TypeError) as exc:
            raise LLMBadResponseError("embeddings: no data[].embedding in response") from exc
        vectors = _validate_embed_vectors(vectors, len(texts))
        # EMBED-META-WIRE: тот же побочный канал, что и в `embed()` —
        # контрол-плейн читает `client.last_embed_meta` после embed_fn.
        self.last_embed_meta = _embed_response_meta(data, vectors)
        # R17: сам ключ не логируется НИКОГДА — алиас credential'а пишет
        # контрол-плейн на своём уровне (spec §0.3/§63).
        logger.info(
            "LLM embed_once OK | model=%s | texts=%d",
            used_model, len(vectors),
        )
        return vectors
