"""Epic 85 (84.11.2, T-629) — StatusService: сводка для /api/status.

Singleton `status`. Метрики:
  * bot: started_at (monotonic), uptime_seconds, state
    (starting|polling|polling_error — задача polling done() с exception),
    mode=«polling», version=APP_VERSION, errors_total из log_ring;
  * server: psutil — cpu_percent, virtual_memory, disk_usage(путь проекта),
    getloadavg (Linux; на Windows — None), Process(os.getpid()) →
    rss_mb/threads/cpu;
  * llm: реестр из param_catalog/ConfigCache — deepseek (llm_base_url +
    llm_model_name, фоллбэк LLM_FALLBACK_*), groq, openrouter. Ключи — ТОЛЬКО
    {configured, last4} (решение человека №5: полное значение никогда не
    отдаётся). last_latency_ms — record_llm() из LLMClient/транскриберов;
    health — лёгкий GET {base}/models (таймаут 5с, кэш 60с, ТОЛЬКО по запросу
    /api/status); недоступен → status «unreachable»/«not_configured» —
    запрос НЕ роняется;
  * uptime: последние 24ч из uptime_events → 5-минутные бакеты (≤288 точек)
    + last_heartbeat.

status_service НЕ импортирует llm_client — циклических зависимостей нет.
"""
import asyncio
import datetime
import json
import logging
import os
import time
import urllib.parse
from typing import Any

import psutil

from config.settings import APP_VERSION, settings
from services import hot_config as hot
from services.key_history import KeyHistory
from services.local_bot_api import telegram_local_mode_enabled

logger = logging.getLogger(__name__)

# OD12/OD19 (T-1140/T-1148): персистентная (in-memory ring + JSON-снимок)
# история доступности ключей. Ленивая загрузка — без I/O на import.
key_history = KeyHistory()

# ADR-109-3: кэш health по module_id — 2xx 60с, ошибки 10с (никакого stale-200).
_HEALTH_CACHE_SECONDS = 60.0
_HEALTH_ERROR_CACHE_SECONDS = 10.0
_HEALTH_TIMEOUT_SECONDS = 5.0
_UPTIME_WINDOW_SECONDS = 86400   # 24 ч
_UPTIME_BUCKET_SECONDS = 300     # 5 мин

# R10.9-4 (F5 round1014): health провайдера зависит ТОЛЬКО от base_url/model/key,
# которые живут в категориях models.*/keys.*. Сохранение прочих категорий кэш
# не трогает (не плодим лишние сетевые probe).
_HEALTH_AFFECTING_PREFIXES = ("models.", "keys.")


def _mask_key(key: str | None) -> dict:
    """84.11.2 (решение 5): только configured/last4 — полное значение НИКОГДА."""
    value = (key or "").strip()
    return {"configured": bool(value), "last4": value[-4:] if value else None}


def _parse_started_at(value) -> datetime.datetime | None:
    """`started_at` (ISO-строка или datetime) → aware UTC.

    Единственная точка разбора `status.started_at`. Поле публичного JSON
    остаётся ISO-строкой (`/api/status`), но вычисления (`/api/status/
    self-diagnosis`) берут типизированное значение: вычитание строки из
    datetime давало TypeError → uptime=null. Naive-значение трактуется как
    UTC (контракт `deploy_identity._parse_datetime` для этого же поля).
    """
    if isinstance(value, datetime.datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00").replace("z", "+00:00")
        try:
            parsed = datetime.datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed.astimezone(datetime.timezone.utc)


def _mask_key_for_role(key: str | None, is_global_admin: bool) -> dict:
    """ФИКС S2 (F-7 §1.2-2): глобальный admin — {configured,last4};
    local admin/moderator/user — {configured} БЕЗ last4 (маску не отдаём)."""
    if is_global_admin:
        return _mask_key(key)
    value = bool((key or "").strip())
    return {"configured": value}


class _ReadOnlyDbView:
    """Минимальный DatabaseService-совместимый view для summary-снимка.

    Даёт RandomStore/_ibm_task_rows только `.db` (aiosqlite connection);
    write_transaction здесь не используется — режим mode=ro/query_only."""
    def __init__(self, conn):
        self.db = conn


class StatusService:
    """Сводка здоровья бота/сервера/LLM/аптайма."""

    def __init__(self) -> None:
        self.started_monotonic = time.monotonic()
        self.started_at = datetime.datetime.now(
            datetime.timezone.utc).isoformat()
        self.state = "starting"
        self.version = APP_VERSION
        self._llm_latency: dict[str, float | None] = {}
        self._health_cache: dict[str, tuple[float, dict]] = {}
        self._health_seq: dict[str, int] = {}
        # Monotonic invalidation epoch: never reset on invalidation so an
        # in-flight probe started before a save can never win against a newer
        # probe for the same cache key (even when the revision is unchanged).
        self._health_epoch: int = 0
        self._health_lock = asyncio.Lock()

    def mark_started(self) -> None:
        """Первая строка main() (84.11.2)."""
        self.started_monotonic = time.monotonic()
        self.started_at = datetime.datetime.now(
            datetime.timezone.utc).isoformat()
        self.state = "starting"

    def started_at_dt(self) -> datetime.datetime | None:
        """Типизированный `started_at` (aware UTC) для расчётов аптайма.

        JSON-контракт `/api/status` не меняется (там строка); потребители,
        которым нужна арифметика, не вычитают строку из datetime.
        """
        return _parse_started_at(self.started_at)

    def set_polling_state(self, state: str) -> None:
        """starting | polling | polling_error."""
        self.state = state

    def record_llm(self, provider: str, latency_ms: float | None = None,
                   error: str | None = None) -> None:
        """Вызывается из LLMClient._post и транскриберов (84.11.2)."""
        self._llm_latency[provider] = latency_ms
        if error:
            logger.info("[status] llm error | provider=%s | error=%s",
                        provider, error)

    # ── реестр LLM (из ConfigCache через hot_config, фолбек settings) ──────

    @staticmethod
    def _resolve(key: str, default) -> tuple[Any, str]:
        """(value, source): source='config' — ключ есть в bot_settings,
        'code' — используется дефолт (литерал/константа код-канона)."""
        cache = hot.get_config_cache()
        if cache is not None:
            try:
                sentinel = object()
                value = cache.get(key, sentinel)
                if value is not sentinel and value is not None:
                    return value, "config"
            except Exception:
                pass
        return default, "code"

    # Функциональные группы блока «Доступность ключей» (порядок рендера).
    GROUP_LLM = ("llm_functions", "Основные функции ИИ")
    GROUP_STT = ("transcription", "Транскрибация")
    GROUP_VIDEO = ("video_summary", "Саммаризация видео")
    GROUP_EMB = ("embeddings", "Эмбеддинги")

    @staticmethod
    def _host(base_url: str) -> str:
        """Реальный провайдер = host из base_url (без хардкода имён)."""
        import urllib.parse
        raw = (base_url or "").strip()
        try:
            host = urllib.parse.urlsplit(raw).hostname
        except ValueError:
            host = None
        return (host or raw or "—").lower()

    @staticmethod
    def _safe_base_url(base_url: str) -> str:
        """R05-UX: provider address for the status table without userinfo,
        query or fragment (no credentials in UI/logs)."""
        raw = (base_url or "").strip()
        if not raw:
            return ""
        try:
            parsed = urllib.parse.urlsplit(raw)
            host = parsed.hostname or ""
            if not host:
                return ""
            port = (":" + str(parsed.port)) if parsed.port else ""
            path = (parsed.path or "").rstrip("/")
            scheme = (parsed.scheme or "https").lower()
            return scheme + "://" + host + port + path
        except Exception:
            return ""

    @staticmethod
    def _display(pg_key: str, settings_field: str, fallback: str) -> str:
        """Кастомное имя модели (ADR-109-1) → fallback, если пусто."""
        default = getattr(settings, settings_field, "")
        value, _src = StatusService._resolve(pg_key, default)
        if isinstance(value, str) and value.strip():
            return value.strip()
        return fallback

    @staticmethod
    def _model_from(cache_key: str, default: str):
        """(model, source): data-driven модель из ConfigCache либо дефолт.

        ``_resolve`` уже возвращает source ∈ {"config", "code"} — отдельная
        legacy-ветка не нужна (LOW-5)."""
        return StatusService._resolve(cache_key, default)

    @staticmethod
    def llm_registry() -> list[dict]:
        """8 записей по функциям: main/fb, stt groq/or, video, emb main+2fb.

        Провайдер — host из base_url (ноль хардкода имён). Каждая запись несёт
        group_id/group_title/display_name для единого блока «Доступность
        ключей» и kind (chat|stt|embeddings) для реального probe (ADR-109-3)."""
        from SmartModule.transcriber.groq_transcriber import (
            GROQ_BASE_URL,
            GROQ_TRANSCRIBE_MODEL,
        )
        from SmartModule.transcriber.openrouter_transcriber import (
            OPENROUTER_BASE_URL,
            OPENROUTER_TRANSCRIBE_MODEL,
        )

        from services import provider_routing as _routing
        from services import model_slots as _slots
        main_base, main_base_source, _ = _routing.effective_value(
            "models.llm_base_url", "LLM_BASE_URL")
        main_model, main_model_source, _ = _routing.effective_value(
            "models.llm_model_name", "LLM_MODEL_NAME")
        main_src = ("config" if main_model_source in (
            "config", "config_empty") else "code")
        fallback_base, fallback_base_source, _ = _routing.effective_value(
            "models.llm_fallback_base_url", "LLM_FALLBACK_BASE_URL")
        fallback_model, fallback_model_source, _ = _routing.effective_value(
            "models.llm_fallback_model", "LLM_FALLBACK_MODEL")
        revision = _routing.config_revision()
        try:
            extra_chat_urls = _slots._chat_extra_endpoint_urls(
                _slots._make_reader())
        except Exception:
            extra_chat_urls = ()
        groq_base, _ = StatusService._resolve(
            "models.groq_base_url", GROQ_BASE_URL)
        groq_model, groq_src = StatusService._model_from(
            "models.groq_transcribe_model", GROQ_TRANSCRIBE_MODEL)
        or_base, _ = StatusService._resolve(
            "models.openrouter_base_url", OPENROUTER_BASE_URL)
        or_model, or_src = StatusService._model_from(
            "models.openrouter_transcribe_model", OPENROUTER_TRANSCRIBE_MODEL)
        video_model, _ = StatusService._resolve(
            "models.video_primary_model", settings.VIDEO_PRIMARY_MODEL)
        emb_model, _ = StatusService._resolve(
            "models.embedding_model_name", settings.EMBEDDING_MODEL_NAME)
        # Раунд 10.12 (ADR-1012-1 D1): адрес primary-эмбеддингов — НЕ main_base.
        emb_base, _ = StatusService._resolve(
            "models.embedding_base_url", settings.EMBEDDING_BASE_URL)

        llm_key = hot.get("keys.llm_api_key", settings.LLM_API_KEY)
        # OD-1: отдельный ключ эмбеддингов; пусто → основной ключ.
        emb_key = (hot.get("keys.embedding_api_key", settings.EMBEDDING_API_KEY)
                   or llm_key)
        or_key = hot.get("keys.openrouter_api_key", settings.OPENROUTER_API_KEY)

        g_llm_id, g_llm_title = StatusService.GROUP_LLM
        g_stt_id, g_stt_title = StatusService.GROUP_STT
        g_vid_id, g_vid_title = StatusService.GROUP_VIDEO
        g_emb_id, g_emb_title = StatusService.GROUP_EMB

        def _entry(module_id, module_title, group, display_name, base_url,
                   model, key, latency_key, kind, model_source="code", *,
                   purpose="chat", api=None, slot="", role="",
                   connection_id="", source="config", config_revision=""):
            api_kind = api or (
                "embeddings" if kind == "embeddings"
                else ("audio_transcriptions" if kind == "stt"
                      else "chat_completions"))
            return {
                "module_id": module_id,
                "module_title": module_title,
                "group_id": group[0],
                "group_title": group[1],
                "display_name": display_name,
                "provider": StatusService._host(base_url),
                "base_url": base_url,
                "model": model,
                "model_source": model_source,
                "key": key,
                "latency_key": latency_key,
                "kind": kind,
                "purpose": purpose,
                "api": api_kind,
                "slot": slot or module_id,
                "role": role or module_title,
                "connection_id": connection_id,
                "source": source,
                "config_revision": config_revision or revision,
            }

        providers = [
            _entry("llm_main", "Прямые ответы", (g_llm_id, g_llm_title),
                   StatusService._display(
                       "models.llm_display_name", "LLM_DISPLAY_NAME",
                       "Основная модель"),
                   main_base, main_model, llm_key, "deepseek", "chat",
                   main_src, purpose="chat", slot="answers.primary",
                   role="answers", source=main_base_source),
        ]
        if fallback_base and fallback_model:
            fallback_entry = _entry(
                "llm_fallback", "Резерв ответов", (g_llm_id, g_llm_title),
                StatusService._display(
                    "models.llm_fallback_display_name",
                    "LLM_FALLBACK_DISPLAY_NAME", "Резерв ответов"),
                fallback_base, fallback_model,
                hot.get("keys.llm_fallback_api_key",
                        settings.LLM_FALLBACK_API_KEY),
                "deepseek", "chat", purpose="chat",
                slot="answers.reserve", role="answers",
                source=fallback_base_source)
            # Shared resolution: an inherited legacy fallback pointing at a
            # genuinely embeddings-only endpoint is not a chat fallback; an
            # explicitly saved old-editor reserve on a shared address with a
            # distinct chat model is accepted. Health/probe never runs for a
            # locally denied assignment.
            cap_reason = None
            try:
                cap_reason = _routing.chat_capability_denial(
                    fallback_base, hot_get=hot.get,
                    extra_chat_urls=extra_chat_urls,
                    model=fallback_model, purpose="chat",
                    slot="answers.reserve", role="answers")
            except Exception:
                cap_reason = None
            fallback_entry["chat_capable"] = not bool(cap_reason)
            if cap_reason:
                fallback_entry["capability_denied"] = True
                fallback_entry["capability_reason"] = str(cap_reason)
            providers.append(fallback_entry)
        providers.append(_entry(
            "stt_groq", "Распознавание речи", (g_stt_id, g_stt_title),
            StatusService._display(
                "models.groq_display_name", "GROQ_DISPLAY_NAME",
                "Транскрибация"),
            groq_base, groq_model,
            hot.get("keys.groq_api_key", settings.GROQ_API_KEY),
            "groq", "stt", groq_src, purpose="stt",
            slot="stt.groq", role="transcription"))   # ADR-109-3: POST /audio/transcriptions
        providers.append(_entry(
            "stt_openrouter", "Распознавание речи (резерв)",
            (g_stt_id, g_stt_title),
            StatusService._display(
                "models.openrouter_transcribe_display_name",
                "OPENROUTER_TRANSCRIBE_DISPLAY_NAME",
                "Транскрибация (резерв)"),
            # OpenRouter-расшифровка идёт через chat.completions с
            # input_audio (openrouter_transcriber), поэтому kind="chat".
            or_base, or_model, or_key, "openrouter", "chat", or_src,
            purpose="chat", slot="stt.openrouter", role="transcription"))
        providers.append(_entry(
            "video_openrouter", "Саммаризация видео",
            (g_vid_id, g_vid_title),
            StatusService._display(
                "models.openrouter_display_name", "OPENROUTER_DISPLAY_NAME",
                "Саммаризация видео"),
            or_base, video_model, or_key, "openrouter", "chat",
            purpose="chat", slot="video.openrouter", role="video_summary"))
        providers.append(_entry(
            "emb_main", "Основная модель памяти", (g_emb_id, g_emb_title),
            StatusService._display(
                "models.embedding_display_name", "EMBEDDING_DISPLAY_NAME",
                "Основная модель памяти"),
            emb_base, emb_model, emb_key, None, "embeddings",
            purpose="embeddings", slot="embeddings.primary",
            role="embeddings"))
        # 10.11 (ADR-1011-2): embed-фоллбэк — first-class каталог (hot.get);
        # дефолт = settings → паритет без кэша (R1). Значения не логируются.
        # Scanner LOW: семантика fb_model ДОЛЖНА совпадать с runtime
        # (`llm_client._embed_fallback_model`): hot.get → пустая строка →
        # ГЛАВНАЯ embed-модель. Прежний `or settings.EMBEDDING_FALLBACK_MODEL`
        # при ПУСТОМ значении в PG (не отсутствующем) возвращал env-модель,
        # тогда как рантайм брал главную.
        # D11 (asap5-final-fixes, T-5256, 13C.1): три честных профиля —
        # зеркальный резолв рантайма (`llm_client`): Fallback 1 — новые
        # ключи `models.embedding_fallback1_*` → легаси-общие значения;
        # Fallback 2 — свои `…fallback2_*` → незадано = наследует Fallback 1
        # (режим миграции по умолчанию; ключ у F2 всегда свой).
        fb1_base_new = (hot.get("models.embedding_fallback1_base_url", "")
                        or "").strip()
        fb1_model_new = (hot.get("models.embedding_fallback1_model", "")
                         or "").strip()
        fb_base = (fb1_base_new
                   or (hot.get("models.embedding_fallback_base_url",
                               settings.EMBEDDING_FALLBACK_BASE_URL)
                       or "").strip())
        fb_model = ((fb1_model_new
                     or (hot.get("models.embedding_fallback_model",
                                 settings.EMBEDDING_FALLBACK_MODEL)
                        or "").strip()) or emb_model)
        fb_key1 = (hot.get("keys.embedding_fallback_api_key",
                           settings.EMBEDDING_FALLBACK_API_KEY) or "").strip()
        fb_key2 = (hot.get("keys.embedding_fallback_api_key_2",
                           settings.EMBEDDING_FALLBACK_API_KEY_2) or "").strip()
        if fb_base and fb_key1:
            providers.append(_entry(
                "emb_fallback", "Запасная модель памяти",
                (g_emb_id, g_emb_title),
                StatusService._display(
                    "models.embedding_fallback_display_name",
                    "EMBEDDING_FALLBACK_DISPLAY_NAME",
                    "Запасная модель памяти"),
                fb_base, fb_model, fb_key1,
                None, "embeddings", purpose="embeddings",
                slot="embeddings.fallback", role="embeddings"))
        fb2_base = ((hot.get("models.embedding_fallback2_base_url", "")
                     or "").strip() or fb_base)
        fb2_model = ((hot.get("models.embedding_fallback2_model", "")
                      or "").strip() or fb_model)
        if fb2_base and fb_key2:
            providers.append(_entry(
                "emb_fallback2", "Запасная модель памяти 2",
                (g_emb_id, g_emb_title),
                StatusService._display(
                    "models.embedding_fallback2_display_name",
                    "EMBEDDING_FALLBACK2_DISPLAY_NAME",
                    "Запасная модель памяти 2"),
                fb2_base, fb2_model, fb_key2,
                None, "embeddings", purpose="embeddings",
                slot="embeddings.fallback2", role="embeddings"))
        return providers

    # ── health-check (ADR-109-3): реальный POST, кэш по module_id ──────────

    @staticmethod
    def _health_cache_key(module_id: str, base_url: str, key: str,
                          model: str, kind: str, *, purpose: str = "chat",
                          connection_id: str = "",
                          config_revision: str = "") -> str:
        """Cache identity: purpose + connection + normalized path + model +
        config revision + credential fingerprint. One provider capability can
        never borrow another's cached result."""
        from services import provider_routing as _routing
        revision = config_revision or _routing.config_revision()
        return "|".join((
            str(module_id or ""),
            "purpose=" + str(purpose or ("embeddings" if kind == "embeddings"
                                          else "chat")),
            "kind=" + str(kind or "chat"),
            "conn=" + str(connection_id or ""),
            "ep=" + (_routing.endpoint_key(base_url) or "-"),
            "model=" + str(model or ""),
            "rev=" + str(revision),
            "cred=" + _routing._credential_fingerprint(key),
        ))

    def _bump_health_seq(self, key: str) -> int:
        seq = int(self._health_seq.get(key, 0)) + 1
        self._health_seq[key] = seq
        return seq

    def _store_health_result(self, key: str, seq: int,
                             result: dict, *,
                             generation: int | None = None) -> None:
        # A late result from an older probe must not overwrite a newer
        # result. Both the per-key sequence and the monotonic invalidation
        # epoch must still match; invalidation never resets either counter.
        if generation is not None and int(generation) != int(self._health_epoch):
            return
        if int(self._health_seq.get(key, 0)) != int(seq):
            return
        self._health_cache[key] = (time.monotonic(), result)

    async def _check_health(self, module_id: str, base_url: str, key: str,
                            model: str = "", kind: str = "chat", *,
                            purpose: str = "",
                            connection_id: str = "",
                            config_revision: str = "") -> dict:
        """Реальный probe (ADR-109-3): 2xx кэш 60с, ошибки 10с.

        Cache key is split by purpose, connection, normalized endpoint path,
        model, credential identity and configuration revision. Save
        invalidates results; an older in-flight probe cannot overwrite a
        newer result for the current configuration."""
        if not purpose:
            purpose = "embeddings" if kind == "embeddings" else "chat"
        cache_key = self._health_cache_key(
            module_id, base_url, key, model, kind, purpose=purpose,
            connection_id=connection_id,
            config_revision=config_revision)
        now = time.monotonic()
        async with self._health_lock:
            cached = self._health_cache.get(cache_key)
            if cached:
                ttl = (_HEALTH_CACHE_SECONDS if cached[1].get("ok")
                       else _HEALTH_ERROR_CACHE_SECONDS)
                if now - cached[0] < ttl:
                    return cached[1]
            seq = self._bump_health_seq(cache_key)
            generation = self._health_epoch
        if not (base_url and key):
            result = {"ok": False, "status": "not_configured",
                      "http_status": None, "latency_ms": None,
                      "checked_at": None,
                      "synthetic": True, "result_source": "config"}
        else:
            result = await self._ping_provider(base_url, key, model, kind)
        async with self._health_lock:
            self._store_health_result(cache_key, seq, result,
                                      generation=generation)
        return result

    def invalidate_health_cache(self, keys=None) -> int:
        """R10.9-4 (F5 round1014): сброс кэша health после записи конфигурации.

        ``keys`` — сохранённые pg-ключи (итерируемое) либо ``None`` для
        принудительного полного сброса. При указанных ключах кэш чистится
        ТОЛЬКО если затронут провайдерный слой (``models.*``/``keys.*``) —
        смена base_url/model/key иначе осталась бы стейл-ok до 60с.
        Возвращает число снятых записей. Потокобезопасен для dict.clear().
        """
        if keys is not None:
            try:
                affected = any(str(k).startswith(_HEALTH_AFFECTING_PREFIXES)
                               for k in keys)
            except TypeError:
                affected = True
            if not affected:
                return 0
        dropped = len(self._health_cache)
        # Advance the epoch even when the cache is currently empty: an
        # in-flight probe may exist without a cached entry yet and must still
        # be discarded after this save invalidation.
        self._health_epoch = int(getattr(self, "_health_epoch", 0)) + 1
        self._health_cache.clear()
        if dropped:
            logger.info("[status] health cache invalidated | entries=%d",
                        dropped)
        return dropped

    @staticmethod
    async def _ping_provider(base_url: str, key: str, model: str = "",
                             kind: str = "chat") -> dict:
        """Провайдер через ``llm_probe.probe_openai`` (ленивый импорт)."""
        checked_at = datetime.datetime.now(
            datetime.timezone.utc).isoformat()
        try:
            from services import llm_probe
            res = await llm_probe.probe_openai(
                base_url, key, model, kind=kind,
                timeout=_HEALTH_TIMEOUT_SECONDS)
        except Exception:
            logger.warning("[status] probe_openai failed", exc_info=True)
            return {"ok": False, "status": "unreachable", "http_status": None,
                    "latency_ms": None, "checked_at": checked_at}
        out = {
            "ok": bool(res.get("ok")),
            "status": res.get("status") or "unreachable",
            "http_status": res.get("http_status"),
            "latency_ms": res.get("latency_ms"),
            "checked_at": checked_at,
        }
        for field in ("error_category", "error_code",
                      "retry_after_seconds", "capability_reason",
                      "capability_denied", "synthetic", "result_source",
                      "probe_skipped"):
            value = res.get(field)
            if value is not None and value != "":
                out[field] = value
        out.setdefault("result_source", "provider")
        out.setdefault("provider_checked", True)
        return out

    # ── «Источник случайности» (MCA-10a, ADR-1028-14 D9/T-4979) ────────────

    # Поля журнала draw, безопасные для витрины (R17: ID/числа/коды; сырой
    # текст/ключи не существуют в журнале конструктивно).
    _DRAW_PUBLIC_FIELDS = (
        "draw_id", "created_at", "chat_id", "purpose", "source", "provider",
        "batch_id", "value", "pool_size", "probability", "policy_version",
        "selected_id", "fallback_reason", "config_version",
    )
    _RECENT_DRAWS_LIMIT = 8
    _RECENT_CANDIDATES_CAP = 20

    # Раунд 10.41 (MCA-10b, ADR-1028-17 D11/§14.11): живая лента применений —
    # read-only проекция событий exploration-журнала (`mca_events`, компонент
    # `random`). Δ routes = 0 (поле `uses` СУЩЕСТВУЮЩЕГО `random`-блока).
    # Инварианты: НИКАКИХ QRNG/LLM-вызовов; bounded history (последние 20);
    # права/chat scope как у recent_draws; сырой контекст/ключи в журнале
    # отсутствуют конструктивно (R17); OFF (master или
    # `random.uses.ui_visualization`) → честный `enabled: false`.
    _USES_EVENTS_LIMIT = 20
    _USES_EVENT_FIELDS = ("ts", "event_name", "outcome", "level",
                          "reason_code", "stage", "chat_id",
                          "pipeline_run_id", "operation_id")
    # Q-07 (VMQ-Q0): окно аддитивного подблока `random.field` — то же чтение
    # журнала, что у `recent_draws` (30 дней), без нового маршрута/поллера.
    _FIELD_WINDOW_DAYS = 30

    @classmethod
    def _public_uses_event(cls, row: dict, seq: int) -> dict:
        """Whitelist-проекция события применений (R17: ID/коды/числа)."""
        out = {k: row.get(k) for k in cls._USES_EVENT_FIELDS}
        out["key"] = f"{row.get('ts') or 0}:{seq}"
        raw = row.get("entity_ids")
        if raw:
            try:
                parsed = json.loads(raw) if isinstance(raw, str) else raw
                if isinstance(parsed, dict):
                    # VMQ-Q1: пропускать R17-safe скаляры по всему entity
                    # (списки/вложенные refs не вытесняют флаги влияния);
                    # bounded до 20 ключей, чтобы витрина оставалась лёгкой.
                    details: dict = {}
                    for key, value in parsed.items():
                        if isinstance(value, (str, int, float, bool)):
                            details[str(key)[:64]] = value
                            if len(details) >= 20:
                                break
                    out["details"] = details
            except Exception:
                out["details"] = {}
        return out

    @classmethod
    async def random_uses_snapshot(cls, *, chat_id: int | None = None,
                                   is_global_admin: bool = False,
                                   chat_scope_allowed: bool = True,
                                   db=None) -> dict:
        """Лента применений случайности (T-5060): только записанные события;
        «Пока нет событий» — пустой список (без имитации); повтор/анимация
        воспроизводят записанное (новых вызовов нет — A35/THR-12).
        `db` — инъекция для тестов; прод: lore_runtime.get_lore_db()."""
        try:
            from services import mca_gates
            master = bool(mca_gates.random_uses_enabled())
        except Exception:
            master = True
        if not master:
            return {"enabled": False, "events": [], "cursor": None,
                    "scope": ""}
        if db is None:
            try:
                from services import lore_runtime
                db = lore_runtime.get_lore_db()
            except Exception:
                db = None
        use_on = False
        try:
            from services import mca_exploration
            use_on = await mca_exploration.use_enabled(
                db, mca_exploration.USE_UI_VISUALIZATION, chat_id)
        except Exception:
            use_on = True      # fail-open дефолт каталога (read-path True)
        if not use_on:
            return {"enabled": False, "events": [], "cursor": None,
                    "scope": ""}
        scope = "restricted"
        try:
            from services import mca_events as _me
            if chat_id is not None and chat_scope_allowed:
                rows = await _me.query_events(
                    db, chat_id=int(chat_id), component="random",
                    limit=cls._USES_EVENTS_LIMIT)
                scope = "chat"
            elif chat_id is None and is_global_admin:
                rows = await _me.query_events(
                    db, component="random", limit=cls._USES_EVENTS_LIMIT)
                scope = "global"
            else:
                rows = []
        except Exception:
            logger.warning("[status] random uses snapshot failed — fail-open",
                           exc_info=True)
            rows = []
        events = [cls._public_uses_event(r, i) for i, r in enumerate(rows)
                  if str(r.get("event_name") or "").startswith("random_uses")]
        cursor = max((int(e.get("ts") or 0) for e in events), default=None)
        return {"enabled": True, "events": events, "cursor": cursor,
                "scope": scope}

    @classmethod
    def _public_draw(cls, row: dict) -> dict:
        """Whitelist-проекция строки журнала draw (без сырого текста)."""
        out = {k: row.get(k) for k in cls._DRAW_PUBLIC_FIELDS}
        raw = row.get("candidates_json")
        candidates = []
        if raw:
            try:
                parsed = json.loads(raw) if isinstance(raw, str) else raw
                if isinstance(parsed, list):
                    candidates = [str(c)[:120]
                                  for c in parsed[:cls._RECENT_CANDIDATES_CAP]]
            except Exception:
                candidates = []
        out["candidates"] = candidates
        return out

    @classmethod
    async def _field_block(cls, service, *, chat_id: int | None,
                           is_global_admin: bool,
                           chat_scope_allowed: bool) -> dict:
        """Q-07: аддитивный подблок `random.field` внутри `/api/status.random`.

        Read-only производное от существующего журнала `mca_random_draws`;
        scope повторяет правило `recent_draws` (чат → global admin →
        restricted). Ошибка чтения НЕ ломает остальной статус: блок
        деградирует в `{ready: False, state: "unavailable"}`."""
        try:
            from services import mca_random_source as _mrs
            scope = "restricted"
            query_chat = None
            include_refs = False
            if chat_id is not None and chat_scope_allowed:
                scope, query_chat, include_refs = "chat", chat_id, True
            elif chat_id is None and is_global_admin:
                scope, include_refs = "global", True
            if scope == "restricted":
                # Без права на журнал — честный пустой снимок, без чтения
                # чужих/глобальных строк.
                return {
                    "ready": True,
                    "policy_version": _mrs.FIELD_POLICY,
                    "window_days": cls._FIELD_WINDOW_DAYS,
                    "generated_at": int(time.time()),
                    "scope": scope,
                    "maps": 0,
                    "records": {"rows": 0, "used": 0,
                                "skipped_no_selection": 0,
                                "skipped_unmappable": 0,
                                "skipped_malformed": 0,
                                "by_source": {"quantum": 0,
                                              "pseudorandom": 0}},
                    "primary": _mrs.classify_field(
                        cells=(), observed={}, include_refs=False),
                    "others": [],
                }
            snap = await service.field_snapshot(
                chat_id=query_chat, include_refs=include_refs,
                window_days=cls._FIELD_WINDOW_DAYS)
            snap["scope"] = scope
            return snap
        except Exception:
            logger.warning("[status] random field block failed — fail-open",
                           exc_info=True)
            return {"ready": False, "state": "unavailable"}

    @classmethod
    async def random_funnel_snapshot(
            cls, *, chat_id: int | None = None, is_global_admin: bool = False,
            chat_scope_allowed: bool = True, db=None,
            window_days: int = 30) -> dict:
        """Read-only S-03 QAN run funnel (durable rows, TTL-safe).

        Same chat/global/restricted scope rules as the uses feed; no external
        QRNG/LLM calls. Master OFF -> honest disabled (not fake zeros)."""
        try:
            from services import mca_gates
            master = bool(mca_gates.random_uses_enabled())
        except Exception:
            master = True
        if not master:
            return {"enabled": False, "state": "disabled", "scope": "",
                    "counts": {"runs": 0, "suggested": 0, "accepted": 0,
                               "persisted_or_published": 0,
                               "not_persisted": 0, "silent": 0, "failed": 0,
                               "skipped": 0, "no_draw": 0},
                    "denominators": {
                        "accepted": {"numerator": 0, "denominator": 0,
                                     "rate": None},
                        "persisted_or_published": {
                            "numerator": 0, "denominator": 0, "rate": None}},
                    "funnel": [], "outcomes": {},
                    "detail_replay": {"available": False,
                                      "reason": "disabled"}}
        try:
            if db is None:
                try:
                    from services import lore_runtime
                    db = lore_runtime.get_lore_db()
                except Exception:
                    db = None
            from services import mca_exploration as _mx
            snap = await _mx.random_funnel_snapshot(
                db, chat_id=chat_id, is_global_admin=is_global_admin,
                chat_scope_allowed=chat_scope_allowed,
                window_days=window_days)
            snap["enabled"] = True
            return snap
        except Exception:
            logger.warning("[status] random funnel snapshot failed — "
                           "fail-open", exc_info=True)
            return {"enabled": True, "state": "unavailable",
                    "scope": "restricted",
                    "counts": {"runs": 0, "suggested": 0, "accepted": 0,
                               "persisted_or_published": 0,
                               "not_persisted": 0, "silent": 0, "failed": 0,
                               "skipped": 0, "no_draw": 0},
                    "denominators": {}, "funnel": [], "outcomes": {},
                    "detail_replay": {"available": False,
                                      "reason": "store_unavailable"}}

    async def random_source_snapshot(self, *, chat_id: int | None = None,
                                     is_global_admin: bool = False,
                                     chat_scope_allowed: bool = True,
                                     lightweight: bool = False) -> dict:
        """Read-only снимок источника случайности для «Статуса» (D9).

        Инварианты: НИКАКИХ QRNG/LLM-вызовов и изменений поведения (A35) —
        только чтение v27-таблиц; K1 OFF → honest `disabled` без данных;
        при фактическом PRNG quantum-статус не выдаётся (`quantum_active`
        false + точный `blocker`); `key_fingerprint` наружу НЕ отдаётся;
        журнал draw — в рамках прав (chat scope: `chat_scope_allowed` от
        RBAC-проверки роута; без чата — только global admin). Ошибка чтения
        не роняет сводку (fail-open)."""
        try:
            from services import mca_gates
            enabled = bool(mca_gates.random_source_enabled())
        except Exception:
            enabled = True
        if not enabled:
            return {"enabled": False, "available": False,
                    "state": "disabled", "quantum_active": False,
                    "field": {"ready": False, "state": "unavailable"},
                    "uses": {"enabled": False, "events": [], "cursor": None,
                             "scope": ""},
                    "funnel": {"enabled": False, "state": "disabled",
                               "scope": "",
                               "detail_replay": {"available": False,
                                                 "reason": "disabled"}}}
        try:
            from services import mca_random_source
            service = mca_random_source.get_service()
            ro_conn = None
            ro_store = None
            ro_view = None
            # R04-04 live 2.58.372: summary не должен стоять в очереди общего
            # aiosqlite-соединения production-процесса (там периодические
            # 30–45s блокировки). Для лёгкого summary читаем БД отдельным
            # read-only WAL-соединением (mode=ro, query_only), не разделяя
            # очередь с main DatabaseService.db. Ошибка/отсутствие пути —
            # прежний путь через service_store (тесты/legacy).
            if lightweight:
                try:
                    import aiosqlite
                    from services import lore_runtime
                    live_db = getattr(service, "db", None) or \
                        lore_runtime.get_lore_db()
                    db_path = getattr(live_db, "db_path", None)
                    if db_path is not None:
                        ro_conn = await aiosqlite.connect(
                            db_path.resolve().as_uri() + "?mode=ro",
                            uri=True, timeout=2.0)
                        ro_conn.row_factory = aiosqlite.Row
                        await ro_conn.execute("PRAGMA query_only = ON")
                        await ro_conn.execute("PRAGMA busy_timeout = 1500")
                        ro_view = _ReadOnlyDbView(ro_conn)
                        ro_store = mca_random_source.RandomStore(ro_view)
                except Exception:
                    logger.warning("[status] summary readonly read unavailable "
                                   "— fallback shared store", exc_info=True)
                    if ro_conn is not None:
                        try:
                            await ro_conn.close()
                        except Exception:
                            pass
                    ro_conn = None
                    ro_view = None
                    ro_store = None
            try:
                snap = await service.status_snapshot(
                    chat_id, store=ro_store, db=ro_view,
                    include_ibm_jobs=True)
                recent: list = []
                scope = "restricted"
                try:
                    if chat_id is not None and chat_scope_allowed:
                        recent = (await service.recent_draws(
                            limit=self._RECENT_DRAWS_LIMIT,
                            chat_id=chat_id, store=ro_store)
                            if ro_store is not None else
                            await service.recent_draws(
                                limit=self._RECENT_DRAWS_LIMIT,
                                chat_id=chat_id))
                        scope = "chat"
                    elif chat_id is None and is_global_admin:
                        recent = (await service.recent_draws(
                            limit=self._RECENT_DRAWS_LIMIT,
                            store=ro_store)
                            if ro_store is not None else
                            await service.recent_draws(
                                limit=self._RECENT_DRAWS_LIMIT))
                        scope = "global"
                except Exception:
                    recent = []
                effective = snap.get("effective_source")
                last_use = None
                try:
                    if chat_id is not None and chat_scope_allowed:
                        last_use = (await service.last_use(
                            chat_id=chat_id, store=ro_store)
                            if ro_store is not None else
                            await service.last_use(chat_id=chat_id))
                    elif chat_id is None and is_global_admin:
                        last_use = (await service.last_use(store=ro_store)
                                    if ro_store is not None else
                                    await service.last_use())
                except Exception:
                    last_use = None
            finally:
                if ro_conn is not None:
                    try:
                        await ro_conn.close()
                    except Exception:
                        pass
            # Отдельная дата последнего события: использование/пополнение/
            # проверка доступа — без права выдавать историю за текущее
            # состояние.
            event_candidates = []
            if last_use and last_use.get("created_at"):
                event_candidates.append((int(last_use["created_at"]), "use"))
            lb = snap.get("last_batch") or {}
            if lb.get("created_at"):
                event_candidates.append((int(lb["created_at"]), "refill"))
            for p in (snap.get("providers") or []):
                for field, kind in (("last_refill_at", "refill"),
                                    ("last_check_at", "check")):
                    if p.get(field):
                        try:
                            event_candidates.append((int(p[field]), kind))
                        except (TypeError, ValueError):
                            pass
            last_event_at = None
            last_event_kind = None
            if event_candidates:
                last_event_at, last_event_kind = max(event_candidates)
            return {
                "enabled": True,
                "available": True,
                "selected_source": snap.get("selected_source"),
                "effective_source": effective,
                # «Не показывать quantum-статус при фактическом PRNG»: явный
                # флаг для UI + точный блокер рядом.
                "quantum_active": effective == "quantum",
                "source_kind": snap.get("source_kind"),
                "anu_state": snap.get("anu_state"),
                "blocker": snap.get("fallback_reason"),
                "fallback_provider": snap.get("fallback_provider"),
                "key_present": bool(snap.get("key_present")),
                # QRNG P1 (arch D1/G4/D6): канонический провайдер, класс
                # энтропии (только при фактическом quantum), реестр трёх
                # провайдеров и per-provider остаток; явная подпись PRNG-отката
                # (значение настройки не перезаписывается).
                "provider": snap.get("provider"),
                "entropy_class": snap.get("entropy_class"),
                "providers": snap.get("providers") or [],
                "provider_reserve": snap.get("provider_reserve") or {},
                "provider_quarantined": snap.get("provider_quarantined") or {},
                "reserve_quarantined": snap.get("reserve_quarantined"),
                "fallback_setting_label": snap.get("fallback_setting_label"),
                # R05B §3.3: общий запас / запас по действующей цепочке /
                # per-provider остаток — раздельно; reserve_remaining сохранён
                # как совместимый общий итог.
                "reserve_total": snap.get(
                    "reserve_total", snap.get("reserve_remaining")),
                "reserve_reachable": snap.get("reserve_reachable"),
                "reserve_remaining": snap.get("reserve_remaining"),
                "forecast": snap.get("forecast"),
                "skip_reasons": snap.get("skip_reasons") or [],
                "last_use": last_use,
                "last_event_at": last_event_at,
                "last_event_kind": last_event_kind,
                "buffer_max": snap.get("buffer_max"),
                "low_watermark": snap.get("low_watermark"),
                "last_batch": snap.get("last_batch"),
                "draws": snap.get("draws") or {"quantum": 0,
                                               "pseudorandom": 0},
                "last_fallback_reason": snap.get("last_fallback_reason"),
                "last_fallback_at": snap.get("last_fallback_at"),
                "activated_at": snap.get("activated_at"),
                # T-5261 (asap5-final-fixes, §14): проверяемое поле
                # config-state — разрешены ли PRNG-откаты настройкой.
                "fallback_setting": snap.get("fallback_setting"),
                # QRNG P3 (arch D4/D5/D6): селектор источника и явный
                # PRNG-режим. Сырое сохранённое значение отдаётся как есть
                # (строка провайдера, не секрет) вместе с состоянием
                # requires_resolution — статус не подменяет его фактическим.
                "primary_provider": snap.get("primary_provider"),
                "primary_setting_raw": str(
                    snap.get("primary_setting_raw") or "")[:64],
                "primary_setting_state": snap.get("primary_setting_state"),
                "resolved_primary": snap.get("resolved_primary"),
                "effective_provider": snap.get("effective_provider"),
                "fallback_enabled": snap.get("fallback_enabled"),
                "fallback_order": snap.get("fallback_order") or [],
                "fallback_order_raw": snap.get("fallback_order_raw"),
                "fallback_order_state": snap.get("fallback_order_state"),
                "fallback_order_mode": snap.get("fallback_order_mode"),
                "effective_order": snap.get("effective_order") or [],
                "prng_active": snap.get("prng_active"),
                "prng_setting": snap.get("prng_setting"),
                "lfdr_state": snap.get("lfdr_state"),
                # QRNG P5: IBM state/provenance/jobs — read-only, без key/CRN.
                "ibm_state": snap.get("ibm_state"),
                "ibm_jobs": snap.get("ibm_jobs") or [],
                "ibm_last_job": snap.get("ibm_last_job"),
                "ibm_plan": snap.get("ibm_plan"),
                "ibm_usage": snap.get("ibm_usage"),
                # IBM-02: остаток RU/секунд из фактического usage() виден
                # и плоско, без парсинга вложенного dict.
                "ibm_usage_remaining_ru": (snap.get("ibm_usage") or {}).get(
                    "usage_remaining_ru"),
                "ibm_usage_remaining_seconds": (snap.get("ibm_usage")
                                                or {}).get(
                    "usage_remaining_seconds"),
                "ibm_usage_limit_reached": (snap.get("ibm_usage") or {}).get(
                    "usage_limit_reached"),
                "ibm_key_present": bool(snap.get("ibm_key_present")),
                "ibm_crn_present": bool(snap.get("ibm_crn_present")),
                "ibm_dependency": snap.get("ibm_dependency"),
                # Q-05/Q-06: отдельный IBM-пул измеренных битов/claims
                # (только счётчики/provenance, без сырых битов и секретов).
                "ibm_pool": snap.get("ibm_pool") or {},
                # S-02: раздельные факты IBM (connected / backend /
                # last_qpu_job_completed / quota / jobs / queue / pool /
                # fallback) — read-only, без QPU-вызовов.
                "ibm_runtime": snap.get("ibm_runtime") or {},
                # S-01: TTL свежести sample по провайдерам (для прозрачной
                # подписи «не проверено/устарело» в интерфейсе).
                "provider_probe_ttl_seconds": (
                    snap.get("provider_probe_ttl_seconds") or {}),
                # R05B §3.4: безопасный диагноз доступа/пополнения (без
                # токена/заголовков/полного CRN/тел исключений).
                "ibm_diagnosis": snap.get("ibm_diagnosis") or {},
                "plan": snap.get("plan"),
                "policy_version": snap.get("policy_version"),
                "recent_draws": [self._public_draw(r) for r in recent],
                "recent_draws_scope": scope,
                # Q-07 (VMQ-Q0): производная карта поля допустимых фокусов —
                # тяжёлая диагностика полного /api/status; в лёгком summary
                # честно отложена до полной сводки.
                "field": (
                    {"ready": False, "state": "deferred",
                     "deferred": True,
                     "policy_version": getattr(
                         mca_random_source, "FIELD_POLICY", ""),
                     "window_days": self._FIELD_WINDOW_DAYS,
                     "generated_at": int(time.time()), "scope": scope}
                    if lightweight else await self._field_block(
                        service, chat_id=chat_id,
                        is_global_admin=is_global_admin,
                        chat_scope_allowed=chat_scope_allowed)),
                # Раунд 10.41 (MCA-10b, D11/T-5060): живая лента применений —
                # тяжёлая диагностика полного статуса; в summary отложена,
                # чтобы не сканировать mca_events в запросе Random.
                "uses": (
                    {"enabled": None, "deferred": True, "events": [],
                     "cursor": None, "scope": scope}
                    if lightweight else await self.random_uses_snapshot(
                        chat_id=chat_id, is_global_admin=is_global_admin,
                        chat_scope_allowed=chat_scope_allowed)),
                # S-03: durable QAN run funnel; lightweight summary defers
                # heavy reads just like uses/field.
                "funnel": (
                    {"enabled": None, "deferred": True, "scope": scope,
                     "detail_replay": {"available": False,
                                       "reason": "deferred"}}
                    if lightweight else await self.random_funnel_snapshot(
                        chat_id=chat_id, is_global_admin=is_global_admin,
                        chat_scope_allowed=chat_scope_allowed,
                        db=(ro_view or getattr(service, "db", None)))),
                **({"diagnostics_deferred": True} if lightweight else {}),
            }
        except Exception:
            logger.warning("[status] random source snapshot failed — "
                           "fail-open", exc_info=True)
            return {"enabled": True, "available": False,
                    "state": "unavailable", "quantum_active": False,
                    "field": {"ready": False, "state": "unavailable"},
                    "uses": {"enabled": False, "events": [], "cursor": None,
                             "scope": ""},
                    "funnel": {"enabled": True, "state": "unavailable",
                               "scope": "restricted",
                               "detail_replay": {"available": False,
                                                 "reason": "store_unavailable"}}}

    # ── «Опыт» (MCA-16, ADR-1028-15 D9/T-5006) ─────────────────────────────

    #: Вид записи ленты → русская подпись (канон §25.7; без выдуманного
    #: улучшения — только реальные статусы/исходы).
    _EXPERIENCE_FEED_LIMIT = 5

    @staticmethod
    def _experience_feed_label(kind: str, lesson_type: str) -> str:
        if kind == "applied":
            return "урок применён"
        if kind == "suspended":
            return "урок приостановлен"
        if kind == "activated" and lesson_type == "social_preference":
            return "учтено предпочтение"
        if kind == "activated":
            return "исправлен способ действия"
        return "опыт"

    async def experience_snapshot(self, *, chat_id: int | None = None,
                                  chat_scope_allowed: bool = True) -> dict:
        """Read-only компактная лента «Опыт» для «Статуса» (D9/T-5006).

        Только реальные записи уроков/применений; НИКАКИХ LLM/внешних
        вызовов и изменений поведения. K1 OFF → честный `disabled`; записей
        нет → `not_run`; при неизвестных исходах — без выдуманного улучшения
        (A57: видны основания и недостаток измерений; число уроков не
        подменяет эффект). Права: без разрешённого чата видны только
        `global`-уроки (чужие чаты не раскрываются)."""
        empty = {"enabled": True, "state": "not_run", "items": [],
                 "counters": {"lessons": 0, "active": 0, "suspended": 0,
                              "applications": 0, "success": 0, "failure": 0,
                              "unknown": 0},
                 "improvement": {"measured": False,
                                 "note": "измеренного улучшения нет — "
                                         "нужен реальный исход применения"}}
        try:
            from services import mca_gates
            enabled = bool(mca_gates.experience_lessons_enabled())
        except Exception:
            enabled = True
        if not enabled:
            return {"enabled": False, "state": "disabled", "items": [],
                    "counters": empty["counters"],
                    "improvement": empty["improvement"]}
        try:
            from services import lore_runtime
            from services import mca_experience as me
            db = lore_runtime.get_lore_db()
            if db is None:
                return empty
            svc = me.get_service(db)
            allowed_chat = chat_id if (chat_id is not None
                                       and chat_scope_allowed) else None
            lessons = await svc.list_lessons(limit=200)
            counters = {"lessons": len(lessons), "active": 0, "suspended": 0,
                        "applications": 0, "success": 0, "failure": 0,
                        "unknown": 0}
            visible: list[dict] = []
            for lesson in lessons:
                scope = str(lesson.get("scope") or "")
                scope_chat = lesson.get("scope_chat_id")
                if scope == "global":
                    pass
                elif allowed_chat is not None and scope_chat is not None \
                        and int(scope_chat) == int(allowed_chat):
                    pass
                else:
                    continue                      # чужой чат не раскрывается
                status = str(lesson.get("status") or "")
                if status == "active":
                    counters["active"] += 1
                if status == "suspended":
                    counters["suspended"] += 1
                counters["success"] += int(lesson.get("counters_success") or 0)
                counters["failure"] += int(lesson.get("counters_failure") or 0)
                counters["unknown"] += int(lesson.get("counters_unknown") or 0)
                counters["applications"] += int(
                    lesson.get("applications_count") or 0)
                if status == "suspended":
                    visible.append({
                        "kind": "suspended", "ts": lesson.get("updated_at"),
                        "lesson_id": lesson.get("lesson_id"),
                        "type": lesson.get("type"), "scope": scope,
                        "summary": lesson.get("recommendation"),
                        "status": status})
                elif status == "active":
                    visible.append({
                        "kind": "activated", "ts": lesson.get("updated_at"),
                        "lesson_id": lesson.get("lesson_id"),
                        "type": lesson.get("type"), "scope": scope,
                        "summary": lesson.get("recommendation"),
                        "status": status})
            if allowed_chat is not None:
                cursor = await db.db.execute(
                    "SELECT a.applied_at, a.lesson_id, a.lesson_version, "
                    "a.measurement, a.outcome, l.type, l.scope, "
                    "l.recommendation FROM mca_lesson_applications a "
                    "LEFT JOIN mca_lessons l ON l.lesson_id = a.lesson_id "
                    "AND l.version = a.lesson_version "
                    "WHERE a.chat_id = ? ORDER BY a.applied_at DESC LIMIT ?",
                    (int(allowed_chat), self._EXPERIENCE_FEED_LIMIT))
                for row in await cursor.fetchall():
                    row = dict(row)
                    visible.append({
                        "kind": "applied", "ts": row.get("applied_at"),
                        "lesson_id": row.get("lesson_id"),
                        "type": row.get("type"), "scope": row.get("scope"),
                        "summary": row.get("recommendation"),
                        "status": "applied",
                        "outcome": row.get("outcome") or "unknown",
                        "measurement": row.get("measurement")})
            visible.sort(key=lambda item: int(item.get("ts") or 0),
                         reverse=True)
            items = []
            for item in visible[:self._EXPERIENCE_FEED_LIMIT]:
                item = dict(item)
                item["label"] = self._experience_feed_label(
                    str(item.get("kind") or ""), str(item.get("type") or ""))
                items.append(item)
            if not lessons:
                return {"enabled": True, "state": "not_run", "items": [],
                        "counters": counters,
                        "improvement": empty["improvement"]}
            return {"enabled": True, "state": "implemented", "items": items,
                    "counters": counters,
                    "improvement": empty["improvement"]}
        except Exception:
            logger.warning("[status] experience snapshot failed — fail-open",
                           exc_info=True)
            return {"enabled": True, "state": "unavailable", "items": [],
                    "counters": empty["counters"],
                    "improvement": empty["improvement"]}

    # ── «Намерения и инициатива» (MCA-09, ADR-1028-16 D9/T-5040) ───────────

    #: Витрина: top активных намерений (компактно; полное раскрытие — журнал).
    _INTENT_TOP_LIMIT = 5

    async def intent_snapshot(self, *, chat_id: int | None = None,
                              chat_scope_allowed: bool = True) -> dict:
        """Read-only снимок §16.3 для «Статуса» (контракт mca-12; рендер не
        здесь): активные намерения (число + top: kind/goal/status/
        next_check_at/priority), последнее инициативное действие/пропуск +
        краткая причина. НИКАКИХ LLM/внешних вызовов; данные — из
        `mca_intents` + `mca_events`; K1 OFF → honest `disabled/not_run`;
        RBAC/чат-скоуп: без разрешённого чата данные не раскрываются.

        ASAP 7 (F3, §3.2/§3.3): аддитивный блок ``module`` —
        requested/effective/source гейта Initiative (module_registry),
        статус heartbeat-джобы, последнее решение/пропуск и ближайший due.
        Существующие ключи не меняются (аддитивно; рендер — карточка
        mod_initiative и блок «Инициатива» Статуса)."""
        try:
            from services import module_registry
            module_gate = module_registry.gate_snapshot("initiative")
        except Exception:      # pragma: no cover — fail-open (контракт mca-12)
            module_gate = {}
        heartbeat = {
            "job": "intent_heartbeat_tick",
            "tick_seconds": 300,
            # K1+K2 effective (env AND product; hot, без рестарта)
            "enabled": False,
            # Честная restart-семантика: env-ось читается при старте процесса
            # → правка env требует рестарта; каталоговые тумблеры — hot.
            "restart_required_env": True,
        }
        try:
            from services import mca_gates
            heartbeat["enabled"] = bool(mca_gates.intent_heartbeat_enabled())
        except Exception:      # pragma: no cover
            pass
        # v6 C06A: раздельно registered (джоба в живом планировщике) /
        # next_tick (next_run_time) / last_tick (durable-штамп последнего
        # тика: ts/due/enabled) — факты liveness, а не только гейт.
        try:
            from services import memory_maintenance as _mm
            heartbeat.update(_mm.intent_heartbeat_job_info())
            heartbeat["last_tick"] = dict(
                getattr(_mm, "_heartbeat_last_tick", {}) or {})
        except Exception:      # pragma: no cover
            pass
        module_block = dict(module_gate)
        module_block["heartbeat"] = heartbeat
        empty = {"enabled": True, "state": "not_run", "active": 0, "top": [],
                 "last_action": None, "module": module_block}
        try:
            from services import mca_gates
            enabled = bool(mca_gates.intents_enabled())
        except Exception:
            enabled = True
        if not enabled:
            return {"enabled": False, "state": "disabled", "active": 0,
                    "top": [], "last_action": None, "module": module_block}
        if chat_id is None:
            # P0-хотфикс (18.10.2026): «чат не выбран» ≠ «нет прав». Прежний
            # ответ `restricted` («нет разрешённого чата») читался владельцем
            # как отказ доступа/RBAC, хотя инициатива просто привязана к чату.
            # Состояние остаётся нераскрывающим данные (0/пусто), но названо
            # честно; реальный запрет доступа — по-прежнему `restricted`.
            return dict(empty, state="no_chat")
        if not chat_scope_allowed:
            return dict(empty, state="restricted")
        try:
            from services import lore_runtime
            from services import mca_intents as mi
            db = lore_runtime.get_lore_db()
            if db is None:
                return empty
            svc = mi.get_service(db)
            rows = await svc.store.list_active(int(chat_id),
                                               limit=self._INTENT_TOP_LIMIT)
            count = await svc.store.count_active(int(chat_id))
            top = [{
                "intent_id": str(r.get("intent_id") or ""),
                "kind": str(r.get("kind") or ""),
                "goal": str(r.get("goal") or ""),
                "status": str(r.get("status") or ""),
                "next_check_at": r.get("next_check_at"),
                "priority": int(r.get("priority") or 0),
            } for r in rows]
            last = None
            last_decision = None
            last_skip = None
            next_due = None
            try:
                cursor = await db.db.execute(
                    "SELECT ts, event_name, outcome, reason_code, stage, "
                    "status FROM mca_events WHERE chat_id = ? AND event_name "
                    "IN ('initiative_decided','intent_created','intent_merged',"
                    "'intent_fulfilled','intent_abandoned','intent_archived',"
                    "'recheck_deferred') ORDER BY ts DESC LIMIT 1",
                    (int(chat_id),))
                row = await cursor.fetchone()
                if row is not None:
                    last = {
                        "ts": row["ts"], "event": row["event_name"],
                        "outcome": row["outcome"],
                        "reason_code": row["reason_code"],
                        "trigger_kind": row["stage"],
                        "action": row["status"],
                    }
                # F3 (§3.2): последнее решение и последний пропуск/отсрочка —
                # отдельными честными строками (enumerate-события mca-09).
                cursor = await db.db.execute(
                    "SELECT ts, outcome, reason_code, stage, status FROM "
                    "mca_events WHERE chat_id = ? AND event_name = "
                    "'initiative_decided' ORDER BY ts DESC LIMIT 1",
                    (int(chat_id),))
                row = await cursor.fetchone()
                if row is not None:
                    last_decision = {"ts": row["ts"],
                                     "outcome": row["outcome"],
                                     "reason_code": row["reason_code"],
                                     "action": row["status"]}
                cursor = await db.db.execute(
                    "SELECT ts, event_name, reason_code FROM mca_events "
                    "WHERE chat_id = ? AND event_name IN ('recheck_deferred',"
                    "'intent_abandoned','intent_expired') "
                    "ORDER BY ts DESC LIMIT 1", (int(chat_id),))
                row = await cursor.fetchone()
                if row is not None:
                    last_skip = {"ts": row["ts"], "event": row["event_name"],
                                 "reason_code": row["reason_code"]}
                cursor = await db.db.execute(
                    "SELECT MIN(next_check_at) AS next_due FROM mca_intents "
                    "WHERE chat_id = ? AND status IN ('pending','deferred') "
                    "AND merged_into_id IS NULL", (int(chat_id),))
                row = await cursor.fetchone()
                if row is not None and row["next_due"] is not None:
                    next_due = row["next_due"]
            except Exception:
                # fail-open: частичные данные честнее нулей (контракт mca-12)
                pass
            # ── ASAP 8 (F6, §13.3/§28.14/I8): funnel — producers/due/
            # decisions/writer/recheck/sent за 24ч + диагностическая формула
            # вместо «не запускалось». Источники: mca_events (producers по
            # origin в stage; решения/генерации/recheck), mca_intents (due),
            # mca_bot_outputs (sent, output_kind=initiative_reply),
            # memory_maintenance (in-memory штамп тика). Fail-open по осям.
            funnel: dict = {}
            state_label = ""
            top_block_reason = ""
            try:
                since = int(time.time()) - 86400
                funnel = {"producers_24h": {}, "intents_created_24h": 0,
                          "due": 0, "decisions_24h": 0,
                          "writer_generated_24h": 0, "recheck_passed_24h": 0,
                          "sent_24h": 0}
                cursor = await db.db.execute(
                    "SELECT COALESCE(stage, 'unknown') AS origin, "
                    "COUNT(*) AS c FROM mca_events WHERE chat_id = ? AND "
                    "event_name = 'intent_created' AND ts >= ? "
                    "GROUP BY origin", (int(chat_id), since))
                async_rows = await cursor.fetchall()
                for grow in async_rows or ():
                    funnel["producers_24h"][str(grow["origin"])] = \
                        int(grow["c"])
                funnel["intents_created_24h"] = sum(
                    funnel["producers_24h"].values())
                for event_name, key in (
                        ("initiative_decided", "decisions_24h"),
                        ("initiative_writer_generated",
                         "writer_generated_24h"),
                        ("initiative_recheck_passed",
                         "recheck_passed_24h"),
                        ("initiative_sent", "sent_24h")):
                    cursor = await db.db.execute(
                        "SELECT COUNT(*) AS c FROM mca_events WHERE "
                        "chat_id = ? AND event_name = ? AND ts >= ?",
                        (int(chat_id), event_name, since))
                    row = await cursor.fetchone()
                    funnel[key] = int(row["c"]) if row is not None else 0
                cursor = await db.db.execute(
                    "SELECT COUNT(*) AS c FROM mca_intents WHERE chat_id = ? "
                    "AND status IN ('pending','deferred') AND "
                    "merged_into_id IS NULL AND ((next_check_at IS NOT NULL "
                    "AND next_check_at <= ?) OR (activation_condition = "
                    "'time_due' AND not_before IS NOT NULL AND "
                    "not_before <= ?))", (int(chat_id), int(time.time()),
                                          int(time.time())))
                row = await cursor.fetchone()
                funnel["due"] = int(row["c"]) if row is not None else 0
                try:
                    from services import memory_maintenance as _mm
                    last_tick = dict(getattr(_mm, "_heartbeat_last_tick",
                                             {}) or {})
                except Exception:
                    last_tick = {}
                funnel["heartbeat_last_tick"] = last_tick.get("ts")
                decisions = funnel["decisions_24h"]
                writers = funnel["writer_generated_24h"]
                sent = funnel["sent_24h"]
                created = funnel["intents_created_24h"]
                if last_tick.get("ts") is None:
                    # F6-fix (REV-F6 F2): liveness честно — до первого тика
                    # (или при неработающем воркере) заявлять «работает»
                    # нельзя; heartbeat_last_tick=None = тик ещё не был.
                    state_label = ("Heartbeat ещё не запускался — тика "
                                   "инициативы не было")
                    top_block_reason = "heartbeat_not_run"
                elif last_tick.get("enabled") is False:
                    # v6 C06A: тик проходит (планировщик жив), но гейт K1/K2
                    # OFF — «тик активен» заявлять нельзя.
                    state_label = ("Heartbeat выключен — гейт K1/K2 OFF, "
                                   "тики остановлены")
                    top_block_reason = "heartbeat_disabled"
                elif created == 0 and not funnel["producers_24h"]:
                    state_label = ("Heartbeat работает, но producers за 24ч "
                                   "не создали ни одного намерения")
                elif created > 0 and decisions == 0:
                    state_label = ("Из-за чего остановлено: из-за намерений "
                                   "не принято ни одного решения за 24ч")
                    top_block_reason = str(
                        (last_skip or {}).get("reason_code") or "no_decision")
                elif decisions > 0 and writers == 0:
                    state_label = ("Решения принимаются, генерации текста "
                                   "нет (candidate/defer)")
                    top_block_reason = "no_writer"
                elif writers > 0 and sent == 0:
                    state_label = "Текст готовится, но отправка не проходит"
                    top_block_reason = str(
                        (last_skip or {}).get("reason_code")
                        or "recheck_blocked")
                elif sent > 0:
                    state_label = ("Инициатива работает: "
                                   f"отправлено {sent} за 24ч")
            except Exception:
                # fail-open: funnel не рвёт снимок (контракт mca-12)
                funnel = {}
                state_label = ""
            state = "ok" if (count or last) else "not_run"
            module_block.update({
                "pending": int(count or 0),
                "last_decision": last_decision,
                "last_skip": last_skip,
                "next_due": next_due,
                "funnel": funnel,
                "state_label": state_label,
                "top_block_reason": top_block_reason,
            })
            return {"enabled": True, "state": state, "active": count,
                    "top": top, "last_action": last, "module": module_block}
        except Exception:
            logger.warning("[status] intent snapshot failed — fail-open",
                           exc_info=True)
            return {"enabled": True, "state": "unavailable", "active": 0,
                    "top": [], "last_action": None, "module": module_block}

    # ── psutil-метрики сервера ─────────────────────────────────────────────
    @staticmethod
    def _server_metrics() -> dict:
        try:
            vm = psutil.virtual_memory()
            # F11: на Linux — корень диска, на Windows — диск CWD
            disk_path = "/" if os.name == "posix" else os.getcwd()
            disk = psutil.disk_usage(disk_path)
            proc = psutil.Process(os.getpid())
            loadavg = None
            if hasattr(psutil, "getloadavg"):
                try:
                    loadavg = psutil.getloadavg()
                except (OSError, AttributeError):
                    loadavg = None   # Windows: getloadavg отсутствует → None
            return {
                "cpu_percent": psutil.cpu_percent(interval=None),
                # F6 (T-1460): число ядер — для нормализации loadavg на фронте
                # (EKG-пульс = loadavg[0]/cpu_count; Windows → CPU/RAM-фолбэк).
                "cpu_count": (psutil.cpu_count()
                              if hasattr(psutil, "cpu_count") else None) or 1,
                "memory": {"total": vm.total, "used": vm.used,
                           "percent": vm.percent},
                "disk": {"total": disk.total, "used": disk.used,
                         "percent": disk.percent},
                "loadavg": loadavg,
                "process": {"pid": proc.pid,
                            "rss_mb": round(proc.memory_info().rss / 1024 / 1024, 1),
                            "threads": proc.num_threads(),
                            "cpu": proc.cpu_percent(interval=None)},
            }
        except Exception:
            logger.warning("[status] server metrics failed", exc_info=True)
            return {}

    # ── uptime-бакеты (84.11.3) ────────────────────────────────────────────

    @staticmethod
    def _bucketize(rows: list, bucket_seconds: int = _UPTIME_BUCKET_SECONDS,
                   window_seconds: int = _UPTIME_WINDOW_SECONDS) -> list[dict]:
        """Сырые строки {ts, status} → непрерывная 5-мин сетка за 24ч (≤288).

        10.7 (2b): пропущенные слоты (нет heartbeat ⇒ процесс не писал 'up')
        заполняются status='down'. Иначе фронт рисовал непрерывную линию
        из одних 'up' — «плоский график».
        """
        if not rows:
            return []
        now = datetime.datetime.now(datetime.timezone.utc)
        since = now - datetime.timedelta(seconds=window_seconds)
        buckets: dict[int, dict] = {}
        for row in rows:
            ts = row["ts"]
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=datetime.timezone.utc)
            if ts < since:
                continue
            slot = int(ts.timestamp() // bucket_seconds) * bucket_seconds
            buckets[slot] = {
                "ts": datetime.datetime.fromtimestamp(
                    slot, datetime.timezone.utc).isoformat(),
                "status": row.get("status") or "up",
            }
        # Синтез непрерывной сетки: от самого раннего слота (в окне) до
        # текущего; слот без строк = простой ('down').
        if not buckets:
            return []          # все строки старше окна → как раньше, пусто
        now_slot = int(now.timestamp() // bucket_seconds) * bucket_seconds
        first_slot = min(buckets)
        slot = first_slot
        while slot <= now_slot:
            if slot not in buckets:
                buckets[slot] = {
                    "ts": datetime.datetime.fromtimestamp(
                        slot, datetime.timezone.utc).isoformat(),
                    "status": "down",
                }
            slot += bucket_seconds
        return sorted(buckets.values(), key=lambda b: b["ts"])[-288:]

    async def fetch_uptime_rows(self, pg) -> list:
        """Последние 24ч из uptime_events (пусто при PG down — R6)."""
        if pg is None or getattr(pg, "pool", None) is None:
            return []
        try:
            async with pg.pool.acquire() as conn:
                return await conn.fetch(
                    "SELECT ts, status FROM uptime_events "
                    "WHERE ts >= now() - interval '24 hours' ORDER BY ts")
        except Exception:
            logger.warning("[status] uptime fetch failed (PG down?) — R6",
                           exc_info=True)
            return []

    # ── полная сводка для /api/status ──────────────────────────────────────

    async def build_snapshot(self, cache=None, *, ctx=None,
                             chat_id: int | None = None,
                             chat_scope_allowed: bool = True,
                             quick: bool = False,
                             include_random: bool = False) -> dict:
        """{bot, server, llm, uptime, permsoc} по 84.11.4 + F-9 §6.

        ФИКС S2 (F-7 §1.2-2): маска ключей зависит от роли — `ctx`
        (AccessCtx): is_global_admin видит {configured,last4}, остальные —
        только {configured}. ctx=None (fail-open) → НЕ отдаём last4.
        `chat_scope_allowed` (MCA-10a D9): RBAC-проверка доступа к `chat_id`
        для журнала draw (роут передаёт результат `can_access_chat`)."""
        is_global_admin = bool(ctx is not None and ctx.is_global_admin)
        uptime_rows: list = []
        if not quick and cache is not None and hasattr(cache, "pg"):
            uptime_rows = await self.fetch_uptime_rows(cache.pg)
        # F19: health-check'и провайдеров — ПАРАЛЛЕЛЬНО (asyncio.gather),
        # суммарно ≤ max(таймаут 5с, кэш-хиты), а не N×5с. Quick projection
        # for the fast summary uses only cached health values (no probes).
        providers = self.llm_registry()
        cards = await asyncio.gather(
            *(self._build_llm_card(p, is_global_admin=is_global_admin,
                                   use_cached=quick)
              for p in providers))
        if not quick:
            key_history.maybe_save()   # T-1140: атомарный снимок раз в 5 мин
        if quick:
            permsoc = {"master": None, "enabled": None, "total": 0,
                       "modules": {}, "pending": True}
        else:
            permsoc = await self.permsoc_telemetry(chat_id)
        from services.log_ring import get_log_ring
        now = datetime.datetime.now(datetime.timezone.utc)
        buckets = self._bucketize(list(uptime_rows))
        # Хотфикс-3 (T-2501, review fix M): аддитивная наблюдаемость доли
        # таймаутов/fallback LLM. R17-safe — ТОЛЬКО числа (requests/timeouts/
        # fallbacks/timeout_share), без ключей/URL/содержимого. Lazy import:
        # `services.llm_client` импортирует status_service (цикл на уровне
        # модулей недопустим); ошибка сбора не роняет сводку.
        try:
            from services.llm_client import llm_stats as _llm_stats
            llm_stats_field = _llm_stats()
        except Exception:  # pragma: no cover - defensive
            logger.warning("[status] llm stats unavailable", exc_info=True)
            llm_stats_field = None
        # F5 (cognition-dashboard-round1013, spec §3.6/F5-Q4): аддитивное поле
        # context — in-memory accounting последнего собранного контекста
        # (оценка токенов, cap, признак урезания). R17-safe: только числа;
        # данных нет (рестарт/контекст не собирался) → used=null, фронт «—».
        try:
            from services.direct_chat_service import get_process_accounting
            acct = get_process_accounting()
        except Exception:
            logger.warning("[status] context accounting unavailable", exc_info=True)
            acct = {}
        ctx_cap = hot.get("limits.chat_context_budget_tokens",
                          settings.CHAT_CONTEXT_BUDGET_TOKENS)
        # 10.20 (БЛОК 5.4): per-chat резолв контекст-бюджета — при смене чата
        # виджет «Бюджет контекста» реактивен; `-1` (безлимит) → `unlimited`
        # → фронт «Безлимит (∞)» (без ложных 100%). Fail-open: PG down →
        # глобальный слой как раньше.
        per_chat_unlimited = False
        per_chat_limit = None
        if chat_id is not None and not quick:
            try:
                from services import budget_limits as _bl
                from services.chat_params import (
                    get_chat_param as _chat_budget,
                )
                value = await _chat_budget(
                    chat_id, "limits.chat_context_budget_tokens", ctx_cap)
                state = _bl.context_state(value)
                if state == "unlimited":
                    per_chat_unlimited = True
                elif state == "cap" and value != ctx_cap:
                    # S10.20-7: per-chat cap важнее процесс-глобального acct —
                    # иначе виджет не был реактивен по чату (кроме unlimited).
                    # `value == ctx_cap` → override нет, ведём себя как раньше.
                    ctx_cap = value
                    per_chat_limit = value
            except Exception:
                logger.warning("[status] per-chat context budget resolve "
                               "failed — global | chat=%s", chat_id,
                               exc_info=True)
        # D-7 (10.19): безлимит общего бюджета (`-1`) → `limit=null` +
        # `unlimited=true`, фронт показывает «Безлимит (∞)», а не ложные 100%.
        ctx_unlimited = (bool(acct.get("context_unlimited"))
                         or per_chat_unlimited)
        effective_limit = (per_chat_limit if per_chat_limit is not None
                           else (acct.get("context_limit") or ctx_cap))
        context_field = {
            "used": acct.get("context_used"),
            "limit": None if ctx_unlimited else effective_limit,
            "unlimited": ctx_unlimited,
            "truncated": bool(acct.get("context_truncated")),
            # S10.20-7: явный источник — «chat» (override), «account», «global».
            "source": ("chat" if per_chat_limit is not None else
                       ("account" if acct.get("context_limit") else "global")),
        }
        # ФИКС (2026-09-03): uptime_events пуст/недоступен (PG down, робот
        # только-только поднялся) → НЕ отдаём пустой список (фронт показывал
        # «Нет данных» и плоский график), а минимально-осмысленные бакеты:
        # два последних 5-мин слота со status='down' (heartbeat не было).
        # + generated_at — момент формирования сводки (диагностика).
        if not buckets and not quick:
            bucket_seconds = _UPTIME_BUCKET_SECONDS
            last_slot = int(now.timestamp() // bucket_seconds) * bucket_seconds
            buckets = [
                {"ts": datetime.datetime.fromtimestamp(
                    last_slot - 2 * bucket_seconds,
                    datetime.timezone.utc).isoformat(), "status": "down"},
                {"ts": datetime.datetime.fromtimestamp(
                    last_slot - bucket_seconds,
                    datetime.timezone.utc).isoformat(), "status": "down"},
            ]
        if quick:
            # Fast summary projection: no provider probes/heavy diagnostics.
            # The random block is a lightweight read-only DB snapshot (no
            # external calls), so /api/status/summary may include it for the
            # Random settings screen without waiting for full /api/status.
            if include_random:
                random_snap = await self.random_source_snapshot(
                    chat_id=chat_id, is_global_admin=is_global_admin,
                    chat_scope_allowed=chat_scope_allowed,
                    lightweight=True)
            else:
                random_snap = None
            quantum_snap = None
            experience_snap = None
            intents_snap = None
        else:
            random_snap = await self.random_source_snapshot(
                chat_id=chat_id, is_global_admin=is_global_admin,
                chat_scope_allowed=chat_scope_allowed)
            quantum_snap = await self._quantum_snapshot(chat_id=chat_id)
            experience_snap = await self.experience_snapshot(
                chat_id=chat_id, chat_scope_allowed=chat_scope_allowed)
            intents_snap = await self.intent_snapshot(
                chat_id=chat_id, chat_scope_allowed=chat_scope_allowed)
        return {
            "bot": {
                "uptime_seconds": round(time.monotonic()
                                        - self.started_monotonic, 1),
                "state": self.state,
                "mode": "polling",
                # P0 18.11.2026: local_api — ФАКТИЧЕСКИЙ режим endpoint'а
                # (инфраструктурный TELEGRAM_LOCAL, паритет с контейнером), а
                # не функциональный flags.download_enabled. Флаг модуля
                # остаётся отдельным полем download_enabled.
                "local_api": telegram_local_mode_enabled(),
                "download_enabled": bool(hot.get(
                    "flags.download_enabled", settings.DOWNLOAD_ENABLED)),
                "version": self.version,
                "errors_total": get_log_ring().get_errors_total(),
                "started_at": self.started_at,
            },
            "server": self._server_metrics(),
            "llm": cards,
            # Хотфикс-3 (T-2501): процессные числа LLM (таймауты/fallback).
            "llm_stats": llm_stats_field,
            "permsoc": permsoc,
            "context": context_field,
            # Раунд 10.37 (MCA-10a, ADR-1028-14 D9/T-4979): читающий блок
            # «Источник случайности» — только данные журнала/состояния, БЕЗ
            # внешних вызовов (A35). K1 OFF → honest disabled без данных.
            "random": random_snap,
            # QND-NONDET §5: honest mechanisms snapshot (skipped in quick).
            "quantum": quantum_snap,
            # MCA-16: experience snapshot (skipped in quick).
            "experience": experience_snap,
            # MCA-09: intents snapshot (skipped in quick).
            "intents": intents_snap,
            "uptime": {
                "buckets": buckets,
                # 10.7 (2b): ts последнего 'up'-бакета, иначе None (не
                # buckets[-1].ts — после gap-fill последний слот часто 'down').
                "last_heartbeat": next(
                    (b["ts"] for b in reversed(buckets) if b["status"] == "up"),
                    None),
                "since": (now - datetime.timedelta(
                    seconds=_UPTIME_WINDOW_SECONDS)).isoformat(),
                "until": now.isoformat(),
                "generated_at": now.isoformat(),
            },
        }

    async def _quantum_snapshot(self, *, chat_id: int | None = None) -> dict:
        """QND-NONDET §5: фактические данные расписания/публикации.

        Читающий блок: только durable-строки и durable-события, без внешних
        вызовов. Ошибка сбора не роняет «Статус» (`enabled=False` +
        честная причина), ноль данных показывается нулём.
        """
        try:
            from services import lore_runtime
            from services import qnd_diagnostics as qnd
            db = lore_runtime.get_lore_db()
            if db is None:
                return {"enabled": False, "reason": "db_unavailable",
                        "mechanisms": {}}
            return {"enabled": True,
                    **await qnd.collect_quantum(db, chat_id=chat_id)}
        except Exception:      # pragma: no cover - defensive
            logger.warning("[status] quantum snapshot unavailable",
                           exc_info=True)
            return {"enabled": False, "reason": "unavailable",
                    "mechanisms": {}}

    async def _build_llm_card(self, provider: dict, *,
                              is_global_admin: bool = False,
                              use_cached: bool = False) -> dict:
        """Карточка провайдера: group/display + key-маска + реальный health.

        ADR-109-3: health — POST probe, кэш по module_id. B1/OD8: module_id/
        module_title/model_source + запись сэмпла в leak-safe историю."""
        module_id = provider.get("module_id") or provider["provider"]
        capability_denied = bool(provider.get("capability_denied"))
        capability_reason = str(provider.get("capability_reason") or "")
        cache_key = self._health_cache_key(
            module_id, provider["base_url"], provider["key"] or "",
            provider.get("model") or "", provider.get("kind", "chat"),
            purpose=provider.get("purpose") or (
                "embeddings" if provider.get("kind") == "embeddings"
                else "chat"),
            connection_id=provider.get("connection_id") or "",
            config_revision=provider.get("config_revision") or "")
        if capability_denied:
            # No network probe: a locally denied assignment is not a
            # provider response. Keep it visibly synthetic (no checked_at,
            # provider_checked=false) so UI never shows OK/real result from
            # configuration alone.
            health = {
                "ok": False,
                "status": "unsupported_capability",
                "http_status": None,
                "latency_ms": None,
                "checked_at": None,
                "error_category": "unsupported_capability",
                "error_code": capability_reason or "embedding_only_endpoint",
                "capability_reason": capability_reason,
                "capability_denied": True,
                "synthetic": True,
                "result_source": "config_denial",
                "provider_checked": False,
                "probe_skipped": True,
            }
        elif use_cached:
            cached = self._health_cache.get(cache_key)
            if cached and not cached[1].get("synthetic"):
                health = cached[1]
            else:
                health = {
                    "ok": None,
                    "status": "pending",
                    "http_status": None,
                    "latency_ms": None,
                    "checked_at": None,
                    "result_source": "pending",
                }
        else:
            health = await self._check_health(
                module_id, provider["base_url"], provider["key"] or "",
                provider.get("model") or "", provider.get("kind", "chat"),
                purpose=provider.get("purpose") or "",
                connection_id=provider.get("connection_id") or "",
                config_revision=provider.get("config_revision") or "")
        if not use_cached:
            key_history.record(
                module_id=module_id,
                provider=provider["provider"],
                model=provider["model"] or "",
                ok=bool(health.get("ok")),
                http_status=health.get("http_status"),
                module_title=provider.get("module_title", ""),
            )
        return {
            "module_id": module_id,
            "module_title": provider.get("module_title", ""),
            "group_id": provider.get("group_id", ""),
            "group_title": provider.get("group_title", ""),
            "display_name": provider.get("display_name", ""),
            "provider": provider["provider"],
            "base_url": self._safe_base_url(provider.get("base_url") or ""),
            "model": provider["model"],
            "model_source": provider.get("model_source", "code"),
            "key": _mask_key_for_role(provider["key"], is_global_admin),
            "last_latency_ms": self._llm_latency.get(
                provider.get("latency_key") or ""),
            "role": provider.get("role") or provider.get("module_title", ""),
            "purpose": provider.get("purpose", "chat"),
            "api": provider.get("api", "chat_completions"),
            "slot": provider.get("slot", module_id),
            "source": provider.get("source", "config"),
            "connection_id": provider.get("connection_id", ""),
            "config_revision": provider.get("config_revision", ""),
            "chat_capable": not capability_denied,
            "capability_denied": capability_denied,
            "capability_reason": capability_reason,
            "health": health,
        }

    @staticmethod
    async def permsoc_telemetry(chat_id: int | None = None) -> dict:
        """F-9 §6: телеметрия «N из M» модулей PERMsoc для текущего чат-контекста
        (без секретов/ключей). Реестр модулей — PERMSOC_MODULES; состояние —
        эффективное (master AND под-флаг; модули без под-флага — derived от
        master). Решение по alan не затрагивается: считаем по текущему
        effective-режиму реестра."""
        try:
            from services import permsoc
        except Exception:
            return {"master": False, "enabled": 0, "total": 0,
                    "modules": {}}
        modules = permsoc.PERMSOC_MODULES
        states: dict[str, bool] = {m.module_id: False for m in modules}
        master = False
        try:
            if chat_id is not None:
                master = await permsoc.master_enabled(chat_id)
                for m in modules:
                    if master:
                        states[m.module_id] = bool(
                            await permsoc.module_enabled(chat_id, m.module_id))
            else:
                from services import hot_config as hot
                master = await permsoc.master_enabled_global()
                for m in modules:
                    if not master:
                        continue
                    if m.sub_flag_key is None:
                        states[m.module_id] = True
                    else:
                        states[m.module_id] = bool(hot.get(
                            m.sub_flag_key,
                            permsoc.DEFAULT_SUB_FLAGS.get(
                                m.sub_flag_key, False)))
        except Exception:
            logger.warning(
                "[status] permsoc telemetry failed — fail-open zeros",
                exc_info=True)
            master = False
        enabled = sum(1 for v in states.values() if v)
        return {"master": master, "enabled": enabled,
                "total": len(states), "modules": states}


status = StatusService()
