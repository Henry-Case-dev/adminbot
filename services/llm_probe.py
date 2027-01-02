"""Раунд 10.6 (T-1210/A4/D4) — безопасный probe провайдеров для
`POST /api/llm/test`.

Тестирует ПЕРЕДАННЫЕ блоком `base_url`/`model`/`api_key` (можно до сохранения)
минимальным запросом. R17: `api_key` никогда не возвращается/не логируется,
тело ошибки санитизируется (без эха ключа). Никакого импорта тяжёлых
сервисов — только httpx (уже в стеке).

Контракт блоков:
  * chat-блоки: direct_main, direct_fallback, transcribe_openrouter,
    video_summary_openrouter, intel_history_main, intel_background_main,
    intel_reflection_main (нужны base_url+model+key);
  * STT-блок: transcribe_groq — POST /audio/transcriptions (Whisper не
    chat-модель; chat-probe давал ложный error и красную карточку);
  * embeddings — требует base_url; раунд 10.11+ UI рендерит кнопку
    «Проверить» у 3 подблоков (embeddings_main/fallback1/fallback2);
    primary embeds (10.12, OD-1) при пустом keys.embedding_api_key
    зеркалят runtime-фолбэк на keys.llm_api_key;
  * search_keys — НЕ требует base_url (ходит на фиксированные Exa/Tavily);
  * media_share — не сетевой: проверяет, что секрет задан.
`llm_guard` намеренно НЕ в KNOWN_BLOCKS: это не сетевой провайдер, а таймауты/
ретраи — UI не показывает кнопку «Проверить» для него.

MODEL-ROUTING-UX-01: помимо legacy-блоков probe принимает новые идентификаторы
через канонический ``services/model_slots``: ``service_primary``/
``service_reserve`` (и алиасы service/direct/answers), произвольные
``connection:<id>`` и индивидуальные текстовые задачи (``task:<id>`` /
``task:<id>:reserve``). Ключ service-профиля резолвится оттуда же, без
отдельного списка секретов. 2xx без валидного JSON/choices/content/embedding —
НЕ успех (`invalid_response`/`empty_response`).

MODEL-PROVIDER-COMPATIBILITY (2026-12-05): идентификатор модели стороннего
провайдера — непрозрачный параметр API. Ответное поле ``model`` справочное:
алиас, версия, внутренний id, балансировка или его отсутствие не влияют на
доступность подключения. Успех определяется только функциональным контрактом
ответа (валидный JSON/choices/content/embedding нужной размерности).
"""
import base64
import logging
import time

import httpx

from services.provider_routing import (
    embedding_fallback_targets, same_endpoint_host as _same_endpoint_host,
)

logger = logging.getLogger(__name__)

# Блоки, которые шлют OpenAI-совместимый chat-запрос (нужен base_url).
# 10.11 (spec §1.2B): video_fallback — запасная видео-модель (chat-probe).
# 10.13 (F4, ADR-1013-1 §2.4): intel_history_main / intel_background_main —
# выделенные LLM Интеллекта (Вехи/Лор и фоновые проверки).
# 10.14 (F8, UPD п.3, ADR-1013-1 §2.4): intel_reflection_main — LLM для
# саморефлексии (Экстрактор сути).
_LLM_BLOCKS = frozenset({
    "direct_main", "direct_fallback", "transcribe_groq",
    "transcribe_openrouter", "video_summary_openrouter", "video_fallback",
    "intel_history_main", "intel_background_main", "intel_reflection_main",
})
# Блоки эмбеддингов (нужен base_url).
# 10.11 (spec §1.2B): embeddings_main / _fallback1 / _fallback2 — подблоки
# блока «Эмбеддинги» (ADR-1011-2), probe → kind="embeddings".
_EMBEDDING_BLOCKS = frozenset({
    "embeddings", "embeddings_main",
    "embeddings_fallback1", "embeddings_fallback2",
})
# Все legacy-допустимые блоки (UI §6.2 + контракт §6.3).
# MINOR-2: `search_keys:tavily`/`search_keys:exa` — раздельные пробы ключей.
# MODEL-ROUTING-UX-01: new service/answers/connection/task ids are intentionally
# NOT duplicated here — ``probe_block`` resolves them through model_slots.
KNOWN_BLOCKS = _LLM_BLOCKS | _EMBEDDING_BLOCKS | {
    "search_keys", "search_keys:tavily", "search_keys:exa",
    "media_share",
}

# 10.11 (ADR-1011-1): блок → pg-ключ СОХРАНЁННОГО секрета. Если UI прислал
# пустой api_key (секрет не перепечатывают), probe подставляет сохранённое
# значение. Резолв ВНУТРЕННИЙ: ключ не возвращается/не логируется (R17).
_BLOCK_SAVED_KEY: dict[str, str] = {
    "direct_main": "keys.llm_api_key",
    "direct_fallback": "keys.llm_fallback_api_key",
    "transcribe_groq": "keys.groq_api_key",
    "transcribe_openrouter": "keys.openrouter_api_key",
    "video_summary_openrouter": "keys.openrouter_api_key",
    "video_fallback": "keys.openrouter_api_key",
    "embeddings": "keys.embedding_api_key",
    "embeddings_main": "keys.embedding_api_key",
    "embeddings_fallback1": "keys.embedding_fallback_api_key",
    "embeddings_fallback2": "keys.embedding_fallback_api_key_2",
    "search_keys:tavily": "keys.tavily_api_key",
    "search_keys:exa": "keys.exa_api_key",
    "search_keys:langsearch": "keys.langsearch_api_key",
    "search_keys:diffbot": "keys.diffbot_token",
    "media_share": "keys.media_share_secret",
    # 10.13 (F4, ADR-1013-1 §2.4): выделенные LLM Интеллекта.
    "intel_history_main": "keys.intel_history_api_key",
    "intel_background_main": "keys.intel_bg_api_key",
    # 10.14 (F8, UPD п.3): LLM саморефлексии (Экстрактор сути).
    "intel_reflection_main": "keys.intel_reflection_api_key",
    # P0 25.12.2026: model picker для медиа-подключений (тот же контекст
    # формы; ключ никогда не возвращается).
    "image_generation": "keys.image_api_key",
    "vision": "keys.vision_api_key",
}
# Keep the block maps above symmetric with KNOWN_BLOCKS only for the blocks
# that are actual network probes; list_models resolves saved key/base for any
# block in these maps without adding them to probe_block's KNOWN_BLOCKS.

_TIMEOUT_SECONDS = 15.0


def _utc_now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _saved_api_key(block: str, profile=None) -> str:
    """Сохранённый секрет блока из горячего конфига (R17: не логируется).

    ``hot.get(pg_key, settings_default)`` — кэш пуст/ключа нет → settings-дефолт
    (поведение до миграции). Ошибки резолва не роняют probe → "".

    MODEL-ROUTING-UX-01: legacy ``_BLOCK_SAVED_KEY`` остаётся первым (включая
    исторические фолбэки), а новые service/connection/task-блоки берут ключ из
    канонического ``model_slots`` профиля. ``profile`` можно передать заранее,
    чтобы не резолвить дважды; ключ наружу не возвращается.
    """
    pg_key = _BLOCK_SAVED_KEY.get(block)
    if pg_key:
        try:
            from config.settings import settings
            from services import hot_config as hot
            from services.param_catalog import get_by_pg_key
            spec = get_by_pg_key(pg_key)
            default = ""
            if spec is not None and spec.settings_field:
                default = getattr(settings, spec.settings_field, "") or ""
            value = (hot.get(pg_key, default) or "")
            # Раунд 10.12 (OD-1): primary embed-путь в рантайме падает на
            # keys.llm_api_key, если отдельный embed-ключ пуст. Probe «Проверить»
            # должен зеркалить это (R17: ключ не логируется/не возвращается).
            # Раунд 10.13 (F4, ADR-1013-1 §2.2): выделенные LLM Интеллекта при
            # пустом ключе также фоллбэкаются на ключ основной модели.
            if not value.strip() and pg_key in (
                    "keys.embedding_api_key", "keys.intel_history_api_key",
                    "keys.intel_bg_api_key", "keys.intel_reflection_api_key"):
                value = hot.get("keys.llm_api_key", settings.LLM_API_KEY) or ""
            return value
        except Exception:
            logger.warning("[llm_probe] не удалось получить сохранённый ключ блока",
                           exc_info=True)
            return ""
    if profile is None:
        profile = _resolve_reference_profile(block)
    return (getattr(profile, "api_key", "") or "") if profile is not None else ""


def _resolve_reference_profile(block: str):
    """Канонический профиль нового service/connection/task-блока (или None).

    Ленивый импорт: ``llm_probe`` не тянет model_slots на import-time.
    """
    try:
        from services.model_slots import resolve_text_profile_reference
        return resolve_text_profile_reference(block)
    except Exception:
        logger.warning("[llm_probe] не удалось разрешить профиль блока",
                       exc_info=True)
        return None


# S10.13-10: block → slug выделенной LLM Интеллекта (runtime-фолбэк
# generate_worker: пустые base/model берутся у основной модели).
_INTEL_BLOCK_SLUG = {
    "intel_history_main": "intel_history",
    "intel_background_main": "intel_bg",
    # 10.14 (F8, UPD п.3): LLM саморефлексии (Экстрактор сути).
    "intel_reflection_main": "intel_reflection",
}
_INTEL_SETTINGS_PREFIX = {
    "intel_history_main": "INTEL_HISTORY",
    "intel_background_main": "INTEL_BG",
    "intel_reflection_main": "INTEL_REFLECTION",
}
_EMBEDDING_FALLBACK_BLOCKS = {
    "embeddings_fallback1": "fallback_1", "embeddings_fallback2": "fallback_2",
}


def _setting_default(attr: str) -> str:
    try:
        from config.settings import settings
        return str(getattr(settings, attr, "") or "").strip()
    except Exception:
        return ""


def _hot_cfg(key: str, default: str = "") -> str:
    try:
        from services import hot_config as hot
        return str(hot.get(key, default) or "").strip()
    except Exception:
        return str(default or "").strip()


def _raw_saved_secret(pg_key: str, settings_attr: str = "") -> str:
    """Raw saved secret by pg key + settings default, never logged/returned."""
    try:
        from config.settings import settings
        from services import hot_config as hot
        default = (str(getattr(settings, settings_attr, "") or "")
                   if settings_attr else "")
        return str(hot.get(pg_key, default) or "").strip()
    except Exception:
        return ""


def _first_secret_for_host(effective_base: str,
                           candidates: list[tuple[str, str]]) -> str:
    if not (effective_base or "").strip():
        return ""
    for saved_base, secret in candidates:
        if secret and saved_base and _same_endpoint_host(effective_base,
                                                         saved_base):
            return secret
    return ""


def _intel_draft_effective(block: str, base_url: str, model: str
                           ) -> tuple[str, str, str, str]:
    """Draft inheritance for intel_*: empty base/model follow the main model
    (runtime shared chain), empty key follows a saved key only when its
    profile host matches the effective endpoint (no foreign-host credential
    transfer)."""
    slug = _INTEL_BLOCK_SLUG.get(block)
    if slug is None:
        return base_url, model, "", ""
    sp = _INTEL_SETTINGS_PREFIX.get(block, slug.upper())
    main_base = _hot_cfg("models.llm_base_url", _setting_default("LLM_BASE_URL"))
    main_model = _hot_cfg("models.llm_model_name",
                          _setting_default("LLM_MODEL_NAME"))
    main_key = _raw_saved_secret("keys.llm_api_key", "LLM_API_KEY")
    draft_base = (base_url or "").strip()
    draft_model = (model or "").strip()
    base = draft_base or main_base
    mdl = draft_model or main_model
    own_base = _hot_cfg(f"models.{slug}_base_url",
                        _setting_default(f"{sp}_BASE_URL"))
    own_key = _raw_saved_secret(f"keys.{slug}_api_key", f"{sp}_API_KEY")
    # Empty base/model means the block inherits the main runtime chain, so
    # its credential is the main-profile key; a dedicated key is only valid
    # for its own saved endpoint (when that endpoint is known).
    if not draft_base and not draft_model:
        candidates = [(main_base, main_key)]
    else:
        candidates = []
        if own_base:
            candidates.append((own_base, own_key))
        candidates.append((main_base, main_key))
    # Сохранённый endpoint блока сохраняем для честной диагностики смены
    # адреса: пустой черновик наследует main, но прежний ключ чужого host
    # не должен туда переноситься (missing_api_key для нового адреса).
    saved_endpoint = own_base or main_base
    key = _first_secret_for_host(base, candidates)
    return base, mdl, saved_endpoint, key


def _embedding_fallback_effective(block: str, base_url: str, model: str,
                                  draft_fields: set[str] | None
                                  ) -> tuple[str, str, str, str]:
    """Blank positional defaults mean omitted; explicit blank form fields inherit."""
    alias = _EMBEDDING_FALLBACK_BLOCKS[block]
    saved = embedding_fallback_targets()[alias]
    prefix = "models.embedding_" + block.removeprefix("embeddings_") + "_"
    overrides = {prefix + field: value for field, value in (
        ("base_url", base_url), ("model", model))
        if value or (draft_fields and field in draft_fields)}
    target = (embedding_fallback_targets(overrides=overrides)[alias]
              if overrides else saved)
    key = (_saved_api_key(block) if _same_endpoint_host(
        saved.base_url, target.base_url) else "")
    return target.base_url, target.model, saved.base_url, key


def _intel_probe_fallback(block: str, base_url: str, model: str
                          ) -> tuple[str, str]:
    """Зеркалит runtime-фолбэк `LLMClient._worker_profile`: для выделенных
    LLM Интеллекта пустые base_url/model подставляются сохранёнными полями
    блока, затем значениями основной модели."""
    slug = _INTEL_BLOCK_SLUG.get(block)
    if slug is None:
        return base_url, model
    try:
        sp = _INTEL_SETTINGS_PREFIX.get(block, slug.upper())
        if not (base_url or "").strip():
            base_url = (_hot_cfg(f"models.{slug}_base_url",
                                 _setting_default(f"{sp}_BASE_URL"))
                        or _hot_cfg("models.llm_base_url",
                                    _setting_default("LLM_BASE_URL")))
        if not (model or "").strip():
            model = (_hot_cfg(f"models.{slug}_model_name",
                              _setting_default(f"{sp}_MODEL_NAME"))
                     or _hot_cfg("models.llm_model_name",
                                 _setting_default("LLM_MODEL_NAME")))
    except Exception:
        logger.warning("[llm_probe] intel fallback резолв не удался",
                       exc_info=True)
    return base_url, model


def sanitize_error(text: str | None, api_key: str | None) -> str:
    """Убирает ключ и общие секрето-подобные фрагменты (R17 — без эха)."""
    from services import secret_mask
    msg = (text or "").strip()
    if msg:
        msg = secret_mask.redact_secret_text(msg, api_key or "")
    # Обрезаем длинные HTML-простыни провайдера.
    if len(msg) > 300:
        msg = msg[:300] + "…"
    return msg or "ошибка провайдера"


def _masked_key_error() -> str:
    from services import secret_mask
    return secret_mask.SECRET_MASK_HINT_RU


def _local_probe_refusal(category: str, message: str | None = None) -> dict:
    """Uniform classification for probes refused before any network I/O.

    Every probe branch (including non-draft legacy blocks and early validation
    in ``probe_openai``/``probe_block``/``list_models``) must carry a
    machine-readable ``error_category`` and a human ``user_message``; the raw
    technical ``error`` stays available for diagnostics.
    """
    from services import provider_routing as _routing
    cat = str(category or _routing.CATEGORY_CONFIG_DEFECT)
    msg = str(message or _routing.provider_user_message(cat))
    return {"error_category": cat, "user_message": msg}


def _bearer(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def _safe_base(base_url: str) -> tuple[str, str | None]:
    """SSRF-минимум: только https; http разрешён ЛИШЬ для точных loopback-хостов.

    Хост определяется через ``urllib.parse.urlsplit`` (не префиксным
    `startswith`, который пропускал ``http://localhost.evil.com``).

    Возвращает (нормализованный base, ошибка|None)."""
    import urllib.parse
    base = (base_url or "").strip().rstrip("/")
    if not base:
        return "", "не задан base_url"
    try:
        parts = urllib.parse.urlsplit(base)
    except ValueError:
        return base, "base_url должен начинаться с https://"
    scheme = (parts.scheme or "").lower()
    host = (parts.hostname or "").lower()
    if scheme == "https":
        return base, None
    # http — строго точный loopback-хост (не `localhost.evil.com`).
    if scheme == "http" and host in {"localhost", "127.0.0.1", "::1"}:
        return base, None
    return base, "base_url должен начинаться с https://"


async def _post_json(client: httpx.AsyncClient, url: str, headers: dict,
                     body: dict) -> httpx.Response:
    return await client.post(url, headers=headers, json=body)


async def _post_multipart(client: httpx.AsyncClient, url: str, headers: dict,
                          data: dict, files: dict) -> httpx.Response:
    """multipart-запрос (STT-эндпоинт принимает файл, а не JSON)."""
    return await client.post(url, headers=headers, data=data, files=files)


def _silent_wav(seconds: float = 0.3, rate: int = 16000) -> bytes:
    """Минимальный валидный WAV с тишиной — полезная нагрузка STT-probe.

    Реальное `POST /audio/transcriptions` (Groq/Whisper) требует файл;
    пустой payload провайдеры часто отвергают. Тишина 0.3с безобидна и
    не расходует квоту на осмысленную расшифровку (ADR-109-3)."""
    import io
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * int(rate * seconds))
    return buf.getvalue()


#: Reasoning-черновик провайдеры кладут в разные поля сообщения. Набор совпадает
#: с runtime-клиентом (`services/llm_client._REASONING_ALIASES`), но probe
#: намеренно не импортирует тяжёлый llm_client (см. модульный контракт выше).
_REASONING_ALIASES = ("reasoning_content", "reasoning", "thinking")

#: Провайдерские значения finish_reason «output оборван по лимиту длины».
_TRUNCATION_FINISH_REASONS = frozenset({"length", "max_tokens"})


def _has_reasoning_evidence(message, data) -> bool:
    """Есть ли в 2xx-ответе доказательство reasoning-генерации.

    Reasoning-модель (OpenRouter/nemotron и др.) может израсходовать весь
    диагностический output-бюджет на рассуждение и вернуть ``content=None``
    с ``finish_reason=length``. Это рабочий эндпоинт/модель/ключ, а не пустой
    ответ провайдера. Содержимое черновика здесь только проверяется — наружу
    не возвращается и не логируется (R17).
    """
    if isinstance(message, dict):
        for alias in _REASONING_ALIASES:
            raw = message.get(alias)
            if isinstance(raw, str) and raw.strip():
                return True
        # Новый OpenRouter-формат: структурированные фрагменты рассуждения.
        details = message.get("reasoning_details")
        if isinstance(details, list) and details:
            return True
    usage = data.get("usage") if isinstance(data, dict) else None
    usage_details = (usage.get("completion_tokens_details")
                     if isinstance(usage, dict) else None)
    if isinstance(usage_details, dict):
        try:
            if int(usage_details.get("reasoning_tokens") or 0) > 0:
                return True
        except (TypeError, ValueError):
            pass
    return False


def _finish_reason(first_choice) -> str:
    value = (first_choice.get("finish_reason")
             if isinstance(first_choice, dict) else None)
    return str(value or "").strip().lower()


def _chat_capability_denial(base_url: str, *, model: str = "",
                            purpose: str = "chat", slot: str = "",
                            role: str = "", task_id: str = "",
                            inheritance: str = "",
                            connection_id: str = "",
                            purpose_evidence: str | None = None) -> str | None:
    """Configured-purpose chat capability denial for any chat probe path.

    Centralized for probe_openai/status/health and manual probes so a
    genuinely embedding-only endpoint never receives /chat/completions from
    diagnostics. Purpose/role/task/model travel with the check; an explicit
    saved chat reserve on a shared address is accepted by the same resolution
    used by runtime routing.
    """
    try:
        from services import provider_routing as _routing
        from services import model_slots as _slots
        return _routing.chat_capability_denial(
            base_url, hot_get=None,
            extra_chat_urls=_slots._chat_extra_endpoint_urls(
                _slots._make_reader()),
            model=model, purpose=purpose, slot=slot, role=role,
            task_id=task_id, inheritance=inheritance,
            connection_id=connection_id, purpose_evidence=purpose_evidence)
    except Exception:
        return None


def _transport_failure(exc, status: str, api_key: str, res_fn) -> dict:
    """Classify a client-side transport failure into an honest category."""
    extra: dict = {}
    try:
        from services import provider_routing as _routing
        info = _routing.classify_transport_error(exc)
        extra["error_category"] = info.category
        if info.error_code:
            extra["error_code"] = info.error_code
        extra["user_message"] = info.user_message
    except Exception:
        pass
    return res_fn(False, status, None,
                  sanitize_error(str(exc), api_key), **extra)


def _response_request_id(resp, api_key: str = "") -> str:
    try:
        from services import provider_routing as _routing
        return _routing.extract_request_id(
            getattr(resp, "headers", None),
            getattr(resp, "text", "") or "",
            secrets=(api_key,) if api_key else ())
    except Exception:
        return ""


async def probe_openai(base_url: str, api_key: str = "", model: str = "",
                       kind: str = "chat",
                       timeout: float = _TIMEOUT_SECONDS,
                       *, purpose: str | None = None, slot: str = "",
                       role: str = "", task_id: str = "",
                       inheritance: str = "", connection_id: str = "",
                       purpose_evidence: str | None = None) -> dict:
    """Единый минимальный probe провайдера (ADR-109-3).

    ``kind``:
      * ``chat`` → POST /chat/completions (max_tokens=256 — диагностический
        output-бюджет, достаточный reasoning-модели, чтобы вернуть и
        рассуждение, и финальный content; это не продуктовый лимит);
      * ``embeddings`` → POST /embeddings;
      * ``stt`` → POST /audio/transcriptions с минимальным WAV (Groq/Whisper;
        chat-модель whisper не поддерживает, поэтому chat-probe всегда падал).

    Возвращает ``{ok, status, http_status, latency_ms[, error]}`` со статусами
    ``ok | reasoning_only | error | timeout | unreachable | not_configured |
    invalid_response | empty_response``. Секреты не возвращаются (R17): тело
    ошибки санитизируется; 2xx без валидного содержимого не считается успехом.
    Ответный ``model`` — только справочное поле и не влияет на ``ok``."""
    import time
    started = time.monotonic()

    def _res(ok: bool, status: str, http_status=None, error=None,
             **extra) -> dict:
        out = {
            "ok": ok,
            "status": status,
            "http_status": http_status,
            "latency_ms": int((time.monotonic() - started) * 1000.0),
            "checked_at": _utc_now_iso(),
        }
        if error:
            out["error"] = error
        out.update(extra)
        return out

    base_raw = str(base_url or "").strip()
    if not base_raw:
        return _res(
            False, "not_configured", None, "не задан base_url",
            **_local_probe_refusal("not_configured",
                                   "Укажите адрес сервера подключения."))
    base, base_error = _safe_base(base_url)
    if base_error:
        try:
            from services import provider_routing as _routing
            _cat = _routing.CATEGORY_BAD_URL
            _msg = _routing.provider_user_message(_cat)
        except Exception:
            _cat = "bad_url"
            _msg = "Проверьте адрес сервера и путь API."
        return _res(False, "not_configured", None, base_error,
                    **_local_probe_refusal(_cat, _msg))
    from services import secret_mask as _secret_mask
    if _secret_mask.is_secret_mask_value(api_key):
        _mask_msg = _masked_key_error()
        return _res(False, "not_configured", None, _mask_msg,
                    **_local_probe_refusal("config_defect", _mask_msg))
    if not (api_key or "").strip():
        return _res(False, "not_configured", None, "ключ не задан",
                    **_local_probe_refusal("not_configured",
                                           "Укажите API-ключ подключения."))
    if not (model or "").strip():
        return _res(False, "not_configured", None, "модель не задана",
                    **_local_probe_refusal("not_configured",
                                           "Укажите идентификатор модели."))
    if kind in ("chat", "audio_chat"):
        deny_reason = _chat_capability_denial(
            base, model=model, purpose=purpose or "chat", slot=slot,
            role=role, task_id=task_id, inheritance=inheritance,
            connection_id=connection_id,
            purpose_evidence=purpose_evidence)
        if deny_reason:
            from services import provider_routing as _routing
            return _res(
                False, "unsupported_capability", None,
                f"эндпоинт настроен только для эмбеддингов ({deny_reason}) — "
                "chat-запрос не отправлен",
                error_code=deny_reason,
                capability_reason=deny_reason,
                capability_denied=True,
                synthetic=True,
                result_source="config_denial",
                probe_skipped=True,
                **_local_probe_refusal(
                    _routing.CATEGORY_UNSUPPORTED,
                    _routing.provider_user_message(
                        _routing.CATEGORY_UNSUPPORTED)))

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if kind == "stt":
                resp = await _post_multipart(
                    client, f"{base}/audio/transcriptions", _bearer(api_key),
                    {"model": model},
                    {"file": ("probe.wav", _silent_wav(), "audio/wav")})
            elif kind == "audio_chat":
                # Same input_audio contract as OpenRouterTranscriber; text
                # alone cannot establish that this model accepts speech.
                audio = base64.b64encode(_silent_wav()).decode('ascii')
                resp = await _post_json(
                    client, f"{base}/chat/completions", _bearer(api_key),
                    {"model": model, "messages": [{"role": "user", "content": [
                        {"type": "text", "text": "Transcribe the audio or report silence."},
                        {"type": "input_audio", "input_audio": {"data": audio, "format": "wav"}},
                    ]}]})
            elif kind == "embeddings":
                resp = await _post_json(
                    client, f"{base}/embeddings", _bearer(api_key),
                    {"model": model, "input": "ping"})
            else:
                # max_tokens=1 (and even 32) was a false-negative trap for
                # reasoning models: OpenRouter/nemotron spends the budget on
                # reasoning and returns content=None with finish_reason=length.
                # 256 keeps the diagnostic payload small but is enough for a
                # real reasoning model to also emit final content; a remaining
                # reasoning-only answer is reported honestly below, not as
                # empty_response. This is a diagnostic budget, not a product
                # quota.
                resp = await _post_json(
                    client, f"{base}/chat/completions", _bearer(api_key),
                    {"model": model, "max_tokens": 256,
                     "messages": [{"role": "user", "content": "ping"}]})
    except httpx.TimeoutException as exc:
        return _transport_failure(exc, "timeout", api_key, _res)
    except httpx.HTTPError as exc:
        return _transport_failure(exc, "unreachable", api_key, _res)
    except Exception as exc:   # защита от не-httpx сетевых ошибок
        return _transport_failure(exc, "unreachable", api_key, _res)

    if 200 <= resp.status_code < 300:
        requested = (model or "").strip()
        try:
            data = resp.json()
        except Exception:
            return _res(False, "invalid_response", resp.status_code,
                        "провайдер вернул не-JSON ответ")
        if not isinstance(data, dict):
            return _res(False, "invalid_response", resp.status_code,
                        "провайдер вернул неожиданный ответ")
        if kind == 'stt':
            # Silence may legitimately have an empty transcript.
            if isinstance(data.get('text'), str) and not data.get('error'):
                return _res(True, 'ok', resp.status_code)
            return _res(False, 'invalid_response', resp.status_code,
                        'Провайдер не вернул расшифровку.')
        # MODEL-PROVIDER-COMPATIBILITY: returned `model` is provider metadata
        # (alias/version/internal id/absent). It is passed through for
        # diagnostics only and never gates the functional result below.
        returned = data.get("model")
        returned_model = str(returned).strip() if returned else ""

        if kind == "embeddings":
            entries = data.get("data")
            if not isinstance(entries, list):
                return _res(False, "invalid_response", resp.status_code,
                            "в ответе нет data")
            if not entries:
                return _res(False, "empty_response", resp.status_code,
                            "провайдер вернул пустой ответ")
            first = entries[0] if isinstance(entries[0], dict) else {}
            vec = first.get("embedding")
            if not isinstance(vec, list) or not vec:
                return _res(False, "empty_response", resp.status_code,
                            "в ответе нет эмбеддинга")
            out = _res(True, "ok", resp.status_code)
            # D11 (asap5-final-fixes, T-5257, 13C.3): фактическая размерность
            # из ответа probe — вход классификации совместимости. R17: только
            # число, без тела ответа.
            out["dims"] = len(vec)
            out["requested_model"] = requested
            if returned_model:
                out["returned_model"] = returned_model
            return out

        # chat-контракт: 2xx без choices/content — не успех.
        choices = data.get("choices")
        if not isinstance(choices, list):
            return _res(False, "invalid_response", resp.status_code,
                        "в ответе нет choices")
        if not choices:
            return _res(False, "empty_response", resp.status_code,
                        "провайдер вернул пустой ответ")
        first = choices[0] if isinstance(choices[0], dict) else {}
        message = first.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            # Reasoning-модель может потратить весь диагностический
            # output-бюджет на reasoning и вернуть content=None с
            # finish_reason=length. Эндпоинт/модель/ключ при этом рабочие —
            # сообщаем честный non-fatal статус reasoning_only, но НЕ выдаём
            # его за ok-контент. Реальная ошибка провайдера и пустой ответ
            # без reasoning остаются ошибкой.
            if isinstance(message, dict) and _has_reasoning_evidence(
                    message, data):
                out = _res(True, "reasoning_only", resp.status_code)
                note = ("ответ без финального content: модель вернула "
                        "только reasoning")
                if _finish_reason(first) in _TRUNCATION_FINISH_REASONS:
                    note += (f" (finish_reason={_finish_reason(first)}: "
                             "диагностический output-бюджет исчерпан)")
                out["note"] = note
                out["requested_model"] = requested
                if returned_model:
                    out["returned_model"] = returned_model
                return out
            return _res(False, "empty_response", resp.status_code,
                        "в ответе нет содержимого")
        out = _res(True, "ok", resp.status_code)
        out["requested_model"] = requested
        if returned_model:
            out["returned_model"] = returned_model
        return out
    extra = {}
    try:
        from services import provider_routing as _routing
        _headers = getattr(resp, "headers", None)
        _body = getattr(resp, "text", "") or ""
        info = _routing.classify_provider_error(
            int(resp.status_code), body=_body, headers=_headers,
            model=model, api_key=api_key)
        extra["error_category"] = info.category
        if info.error_code:
            extra["error_code"] = info.error_code
        if info.request_id:
            extra["request_id"] = info.request_id
        if info.user_message:
            extra["user_message"] = info.user_message
        _ra = None
        if int(resp.status_code) == 429 or 500 <= int(resp.status_code) < 600:
            _ra = _routing.parse_retry_after(
                getattr(resp, "headers", None),
                max_seconds=_routing.ROUTE_CFG_RETRY_AFTER_MAX)
            if _ra is not None:
                extra["retry_after_seconds"] = _ra
        # Recompute the message with the clamped reliable Retry-After value.
        if _ra is not None:
            extra["user_message"] = _routing.provider_user_message(
                info.category, retry_after_seconds=_ra)
    except Exception:
        pass
    return _res(False, "error", resp.status_code,
                sanitize_error(getattr(resp, "text", ""), api_key), **extra)


_BLOCK_SAVED_BASE: dict[str, str] = {
    "direct_main": "models.llm_base_url",
    "direct_fallback": "models.llm_fallback_base_url",
    "embeddings": "models.embedding_base_url",
    "embeddings_main": "models.embedding_base_url",
    "intel_history_main": "models.intel_history_base_url",
    "intel_background_main": "models.intel_bg_base_url",
    "intel_reflection_main": "models.intel_reflection_base_url",
    "image_generation": "models.image_base_url",
    "vision": "models.vision_api_base_url",
}


def _saved_base_url(block: str, profile=None) -> str:
    if profile is not None and getattr(profile, "base_url", ""):
        return str(profile.base_url or "").strip()
    pg_key = _BLOCK_SAVED_BASE.get(block)
    if not pg_key:
        return ""
    try:
        from services import hot_config as hot
        return str(hot.get(pg_key, "") or "").strip()
    except Exception:
        return ""


def _kind_from_purpose(purpose: str | None) -> str:
    low = str(purpose or "").strip().lower()
    if "embed" in low:
        return "embeddings"
    if low in ("stt", "audio", "transcribe", "transcription", "speech"):
        return "stt"
    return "chat"


async def probe_block(block: str, base_url: str = "", model: str = "",
                      api_key: str = "", *, draft: bool = False,
                      draft_fields: set[str] | None = None,
                      purpose: str | None = None,
                      kind: str | None = None,
                      provider: str | None = None) -> dict:
    """Возвращает {"ok", "http_status", "latency_ms", "model"[, "error"]}.

    MODEL-ROUTING-UX-01: блок принимается, если он legacy-known ИЛИ разрешается
    каноническим ``model_slots`` (service/answers primary+reserve,
    ``connection:<id>``, per-task ``task:<id>[:reserve]``). Переданные UI
    base/model/key имеют приоритет (проба до сохранения), пустые поля
    добираются из разрешённого профиля; неполный профиль → честный
    ``not_configured``, а не ``неизвестный блок``.

    P0 25.12.2026: ``draft=True`` — проверка именно видимого черновика. В
    этом режиме НИКОГДА не подставляются сохранённые base_url/model; ключ
    сохранённого профиля допустим только для того же host (смена сервера
    не передаёт прежний секрет новому получателю). Рабочая конфигурация не
    изменяется.
    """
    import time
    started = time.monotonic()

    def _result(ok: bool, http_status, error=None, **extra) -> dict:
        out = {
            "ok": ok,
            "http_status": http_status,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "model": model,
            "checked_at": _utc_now_iso(),
        }
        if error:
            out["error"] = error
        out.update(extra)
        return out

    legacy = block in KNOWN_BLOCKS
    profile = None

    # media_share — не сетевой LLM: проверяем, что секрет задан (видимый
    # черновик в draft-режиме, иначе сохранённый секрет).
    if block == "media_share":
        key = (api_key or "").strip()
        if not key:
            key = _saved_api_key(block)
        from services import secret_mask as _secret_mask
        if _secret_mask.is_secret_mask_value(key):
            msg = _masked_key_error()
            return _result(
                False, None, msg, status="not_configured",
                **_local_probe_refusal("config_defect", msg))
        if key:
            return _result(True, None, status='configured', probe_skipped=True,
                           user_message='Секрет задан. Сетевая проверка не предусмотрена.')
        msg = "Укажите ключ доступа."
        return _result(False, None, msg, status="not_configured",
                       **_local_probe_refusal("not_configured", msg))

    # MAJOR-1: search_keys НЕ требует base_url — ходит на фиксированные
    # Exa/Tavily; ветка обрабатывается ДО проверки base_url.
    # MINOR-2: суффикс `:tavily`/`:exa` тестирует КОНКРЕТНЫЙ ключ.
    if block.startswith("search_keys"):
        from services.search_providers.registry import (
            get_spec, implemented_specs,
        )
        search_provider = None
        if ":" in block:
            search_provider = block.split(":", 1)[1]
            known_provider = (
                search_provider in ("tavily", "exa")
                or any(s.provider_id == search_provider
                       for s in implemented_specs()))
            if search_provider is not None and not known_provider:
                return _result(
                    False, None, "неизвестный блок",
                    **_local_probe_refusal("config_defect",
                                           "Неизвестный блок проверки."))
        if search_provider in ("tavily", "exa", None):
            key = (api_key or "").strip() or _saved_api_key(block)
            from services import secret_mask as _secret_mask
            if _secret_mask.is_secret_mask_value(key):
                msg = _masked_key_error()
                return _result(False, None, msg, status="not_configured",
                               **_local_probe_refusal("config_defect", msg))
            if not key:
                msg = "Укажите API-ключ подключения."
                return _result(False, None, msg, status="not_configured",
                               **_local_probe_refusal("not_configured", msg))
            try:
                async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
                    resp = await _probe_search(client, (base_url or "").strip(),
                                               key, provider=search_provider)
            except Exception as exc:
                from services import provider_routing as _routing
                classified = _routing.classify_transport_error(exc)
                return _result(
                    False, None, sanitize_error(str(exc), key),
                    error_category=classified.category,
                    error_code=(classified.error_code or ""),
                    user_message=(classified.user_message
                                  or _routing.provider_user_message(
                                      classified.category)))
            if 200 <= resp.status_code < 300:
                try:
                    data = resp.json()
                except ValueError:
                    data = None
                if isinstance(data, dict) and isinstance(data.get('results'), list) and not data.get('error'):
                    return _result(True, resp.status_code)
                msg = 'Сервис не вернул результаты поиска. Проверьте настройки подключения.'
                return _result(False, resp.status_code, msg, status='invalid_response',
                               user_message=msg, error_category='bad_response')
            from services import provider_routing as _routing
            classified = _routing.classify_provider_error(
                resp.status_code,
                body=sanitize_error(resp.text, key),
                headers=dict(resp.headers or {}),
                request_id=_routing.extract_request_id(
                    resp.headers, resp.text, secrets=(key,)),
                model=model, api_key=key)
            return _result(
                False, resp.status_code, classified.user_message,
                error_category=classified.category,
                error_code=(classified.error_code or ""),
                user_message=(classified.user_message
                              or _routing.provider_user_message(
                                  classified.category)),
                retry_after_seconds=classified.retry_after_seconds,
                request_id=classified.request_id)
        # NEW providers/keyless: through the existing adapter probe contract
        # (ProbeOutcome), no second probe subsystem.
        spec = get_spec(search_provider)
        if spec is None or spec.adapter_cls is None:
            return _result(
                False, None, "неизвестный блок",
                **_local_probe_refusal("config_defect",
                                       "Неизвестный блок проверки."))
        key = (api_key or "").strip()
        if spec.requires_key:
            if not key:
                key = _saved_api_key(block)
            from services import secret_mask as _secret_mask
            if _secret_mask.is_secret_mask_value(key):
                msg = _masked_key_error()
                return _result(False, None, msg, status="not_configured",
                               **_local_probe_refusal("config_defect", msg))
            if not key:
                msg = "Укажите API-ключ подключения."
                return _result(False, None, msg, status="not_configured",
                               **_local_probe_refusal("not_configured", msg))
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
                overrides = ({spec.pg_key: key}
                             if spec.requires_key and spec.pg_key and key
                             else {})
                adapter = spec.adapter_cls(
                    client_provider=lambda c=client: c,
                    key_resolver=lambda _k: "",
                    overrides=overrides,
                    timeout=_TIMEOUT_SECONDS,
                )
                try:
                    probe_out = await adapter.probe()
                finally:
                    try:
                        await adapter.close()
                    except Exception:
                        pass
        except Exception as exc:
            return _result(False, None, sanitize_error(str(exc), key or ""),
                           error_category="provider_error",
                           error_code=type(exc).__name__[:48],
                           status="error")
        ok = probe_out.status == "ok"
        return _result(
            ok, 200 if ok else None,
            None if ok else (probe_out.error_code or probe_out.status),
            status=probe_out.status,
            error_category=("" if ok else probe_out.status),
            error_code=probe_out.error_code,
            latency_ms=probe_out.latency_ms,
            retry_after_seconds=probe_out.retry_after_seconds,
            quota_state=probe_out.quota_state,
            usage=probe_out.usage,
            probe_provider=probe_out.provider,
        )

    if draft or block in _EMBEDDING_FALLBACK_BLOCKS:
        if not legacy:
            profile = _resolve_reference_profile(block)
            if profile is None:
                return _result(
                    False, None, "неизвестный блок",
                    status="config_defect",
                    **_local_probe_refusal("config_defect",
                                           "Неизвестный блок проверки."))
        elif block in _LLM_BLOCKS or block in _EMBEDDING_BLOCKS:
            profile = _resolve_reference_profile(block)
        base = (base_url or "").strip()
        mdl = (model or "").strip()
        inherited_key = None
        inherited_saved_base = None
        if block in _INTEL_BLOCK_SLUG:
            base, mdl, inherited_saved_base, inherited_key = (
                _intel_draft_effective(block, base, mdl))
        elif block in _EMBEDDING_FALLBACK_BLOCKS:
            base, mdl, inherited_saved_base, inherited_key = (
                _embedding_fallback_effective(block, base, mdl, draft_fields))
        if not base:
            msg = "Укажите адрес сервера подключения."
            return _result(False, None, msg, status="not_configured",
                           **_local_probe_refusal("not_configured", msg))
        if not mdl:
            msg = "Укажите идентификатор модели."
            return _result(False, None, msg, status="not_configured",
                           **_local_probe_refusal("not_configured", msg))
        base_url, model = base, mdl
        from services import secret_mask as _secret_mask
        if _secret_mask.is_secret_mask_value(api_key):
            msg = _masked_key_error()
            return _result(False, None, msg, status="not_configured",
                           **_local_probe_refusal("config_defect", msg))
        if not (api_key or "").strip():
            saved_base = (inherited_saved_base
                          if inherited_saved_base is not None
                          else _saved_base_url(block, profile))
            same_host = bool(saved_base
                             and _same_endpoint_host(saved_base, base))
            if inherited_key is not None:
                api_key = inherited_key
            elif same_host:
                api_key = (_saved_api_key(block, profile)
                           if profile is not None else _saved_api_key(block))
                if not api_key and profile is not None:
                    api_key = profile.api_key or ""
            if not (api_key or "").strip():
                msg = ("Укажите API-ключ для нового адреса сервера."
                       if saved_base and not same_host
                       else "Укажите API-ключ подключения.")
                return _result(
                    False, None, msg, status="not_configured",
                    **_local_probe_refusal(
                        "missing_api_key" if saved_base
                        else "not_configured", msg))
        if _secret_mask.is_secret_mask_value(api_key):
            msg = _masked_key_error()
            return _result(False, None, msg, status="not_configured",
                           **_local_probe_refusal("config_defect", msg))
    else:
        if legacy:
            # S10.13-10: выделенные LLM Интеллекта при пустых base/model
            # зеркалят runtime-фолбэк на сохранённые поля/основную модель.
            base_url, model = _intel_probe_fallback(block, base_url, model)
        else:
            profile = _resolve_reference_profile(block)
            if profile is None:
                return _result(
                    False, None, "неизвестный блок",
                    **_local_probe_refusal("config_defect",
                                           "Неизвестный блок проверки."))
            # Переданные UI несохранённые значения не перетираем.
            if not (base_url or "").strip():
                base_url = profile.base_url
            if not (model or "").strip():
                model = profile.model

        # Добираем недостающие base/model legacy-блока из резолвера (direct_*,
        # intel_*), не трогая уже переданные поля. Профиль также несёт
        # назначение/роль/подключение для единой проверки возможности чата.
        if legacy:
            resolved = profile or _resolve_reference_profile(block)
            if resolved is not None:
                profile = resolved
                if not (base_url or "").strip():
                    base_url = resolved.base_url
                if not (model or "").strip():
                    model = resolved.model

        # 10.11 (ADR-1011-1): UI не перепечатывает сохранённый секрет (R17) —
        # пустой api_key → сохранённый ключ legacy-блока либо канонического
        # профиля.
        if not (api_key or "").strip():
            api_key = (_saved_api_key(block, profile) if profile is not None
                       else _saved_api_key(block))
        if not (api_key or "").strip() and profile is not None:
            api_key = profile.api_key or ""
        from services import secret_mask as _secret_mask
        if _secret_mask.is_secret_mask_value(api_key):
            msg = _masked_key_error()
            return _result(False, None, msg, status="not_configured",
                           **_local_probe_refusal("config_defect", msg))

    kind_name = ('audio_chat' if block == 'transcribe_openrouter'
                 else str(kind or "").strip().lower() or None)
    if kind_name is None:
        if block == "transcribe_groq":
            kind_name = "stt"
        elif block in _EMBEDDING_BLOCKS:
            kind_name = "embeddings"
        elif purpose:
            kind_name = _kind_from_purpose(purpose)
        elif profile is not None and getattr(profile, "purpose", ""):
            kind_name = _kind_from_purpose(profile.purpose)
        else:
            kind_name = "chat"

    # ADR-109-3: chat/embeddings/stt — единый probe_openai.
    #   * transcribe_groq — Whisper-модель принимает только
    #     POST /audio/transcriptions (chat давал ложный error);
    #   * transcribe_openrouter — расшифровка идёт через chat.completions с
    #     input_audio (см. openrouter_transcriber), поэтому chat-probe корректен;
    #   * embeddings — POST /embeddings; остальные — POST /chat/completions.
    kind_value = kind_name or "chat"
    meta = {
        "purpose": (purpose if purpose else
                    (profile.purpose if profile is not None else None)),
        "slot": (profile.slot or profile.name if profile is not None else block),
        "role": (profile.role if profile is not None else ""),
        "task_id": (profile.task_id if profile is not None else ""),
        "inheritance": (profile.inherited_from or "" if profile is not None
                        else ""),
        "connection_id": (profile.connection_id if profile is not None else ""),
        "purpose_evidence": (profile.evidence or None if profile is not None
                             else None),
    }
    # Compatibility with narrow test doubles / legacy wrappers that accept
    # only the original probe_openai signature.
    try:
        import inspect
        params = inspect.signature(probe_openai).parameters
        has_var = any(p.kind == inspect.Parameter.VAR_KEYWORD
                      for p in params.values())
        call_meta = ({k: v for k, v in meta.items() if has_var or k in params})
    except Exception:
        call_meta = {}
    result = await probe_openai(
        base_url, api_key, model, kind=kind_value,
        timeout=_TIMEOUT_SECONDS, **call_meta)
    extra = {}
    for field in ("status", "requested_model", "returned_model", "dims",
                  "note", "error_category", "error_code",
                  "retry_after_seconds", "capability_reason",
                  "capability_denied", "synthetic", "result_source",
                  "probe_skipped", "request_id", "user_message", "checked_at"):
        if field in result:
            extra[field] = result[field]
    if provider:
        extra["provider"] = str(provider)
    if draft:
        extra["draft"] = True
    return _result(result["ok"], result["http_status"],
                   result.get("error"), **extra)


def _extract_model_ids(payload) -> list[str]:
    """Model identifiers from common OpenAI-compatible list shapes."""
    items = payload
    if isinstance(payload, dict):
        for key in ("data", "models", "result"):
            if isinstance(payload.get(key), list):
                items = payload[key]
                break
        else:
            if isinstance(payload.get("id"), str):
                items = [payload]
            else:
                items = []
    if not isinstance(items, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        if isinstance(item, str):
            mid = item.strip()
        elif isinstance(item, dict):
            raw = (item.get("id") or item.get("name")
                   or item.get("model") or "")
            mid = str(raw).strip()
        else:
            mid = ""
        if not mid:
            continue
        if len(mid) > 300:
            continue
        if mid.startswith("models/"):
            mid = mid[len("models/"):].strip()
        if not mid:
            continue
        if mid in seen:
            continue
        seen.add(mid)
        out.append(mid)
    out.sort(key=lambda value: value.casefold())
    return out


async def list_models(block: str = "", base_url: str = "", api_key: str = "",
                      *, draft: bool = True, provider: str = "",
                      draft_fields: set[str] | None = None,
                      timeout: float = _TIMEOUT_SECONDS) -> dict:
    """Fetch provider model list for the visible form draft.

    Uses only the same endpoint/key rules as ``probe_block(draft=True)``: a
    saved key is reused only for the same endpoint host; a new host requires
    a new key. Never returns the key or raw provider body.
    """
    started = time.monotonic()

    def _res(ok: bool, *, error: str = "", http_status=None,
             **extra) -> dict:
        out = {
            "ok": ok,
            "models": [],
            "http_status": http_status,
            "latency_ms": int((time.monotonic() - started) * 1000.0),
            "checked_at": _utc_now_iso(),
        }
        if error:
            out["error"] = error
        out.update(extra)
        return out

    profile = None
    legacy = block in KNOWN_BLOCKS
    if block:
        if not legacy or block in _LLM_BLOCKS or block in _EMBEDDING_BLOCKS:
            profile = _resolve_reference_profile(block)
    base = (base_url or "").strip()
    key = (api_key or "").strip()
    if draft or block in _EMBEDDING_FALLBACK_BLOCKS:
        inherited_key = None
        inherited_saved_base = None
        if block in _INTEL_BLOCK_SLUG:
            base, _mdl, inherited_saved_base, inherited_key = (
                _intel_draft_effective(block, base, ""))
        elif block in _EMBEDDING_FALLBACK_BLOCKS:
            base, _mdl, inherited_saved_base, inherited_key = (
                _embedding_fallback_effective(block, base, "", draft_fields))
        if not base:
            msg = "Укажите адрес сервера подключения."
            return _res(False, error=msg, status="not_configured",
                        **_local_probe_refusal("not_configured", msg))
        if not key:
            saved_base = (inherited_saved_base
                          if inherited_saved_base is not None
                          else (_saved_base_url(block, profile)
                                if block else ""))
            same_host = bool(saved_base
                             and _same_endpoint_host(saved_base, base))
            if inherited_key is not None:
                key = inherited_key
            elif same_host:
                key = (_saved_api_key(block, profile)
                       if profile is not None else _saved_api_key(block))
                if not key and profile is not None:
                    key = profile.api_key or ""
            if not key:
                msg = ("Укажите API-ключ для нового адреса сервера."
                       if saved_base and not same_host
                       else "Укажите API-ключ подключения.")
                return _res(
                    False, error=msg, status="not_configured",
                    **_local_probe_refusal(
                        "missing_api_key" if saved_base
                        else "not_configured", msg))
    else:
        if not base and block:
            base = _saved_base_url(block, profile)
        if not key and block:
            key = (_saved_api_key(block, profile) if profile is not None
                   else _saved_api_key(block))
        if not base:
            msg = "Укажите адрес сервера подключения."
            return _res(False, error=msg, status="not_configured",
                        **_local_probe_refusal("not_configured", msg))
        if not key:
            msg = "Укажите API-ключ подключения."
            return _res(False, error=msg, status="not_configured",
                        **_local_probe_refusal("not_configured", msg))

    safe_base, base_error = _safe_base(base)
    if base_error:
        from services import provider_routing as _routing
        msg = _routing.provider_user_message(_routing.CATEGORY_BAD_URL)
        return _res(
            False, error=base_error, status="not_configured",
            **_local_probe_refusal(_routing.CATEGORY_BAD_URL, msg))
    from services import secret_mask as _secret_mask
    if _secret_mask.is_secret_mask_value(key):
        msg = _masked_key_error()
        return _res(False, error=msg, status="not_configured",
                    **_local_probe_refusal("config_defect", msg))

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(f"{safe_base}/models",
                                    headers=_bearer(key))
    except httpx.TimeoutException as exc:
        from services import provider_routing as _routing
        info = _routing.classify_transport_error(exc)
        return _res(False, error=sanitize_error(str(exc), key),
                    error_category=info.category,
                    error_code=info.error_code or None,
                    user_message=info.user_message,
                    status="timeout")
    except Exception as exc:
        from services import provider_routing as _routing
        info = _routing.classify_transport_error(exc)
        return _res(False, error=sanitize_error(str(exc), key),
                    error_category=info.category,
                    error_code=info.error_code or None,
                    user_message=info.user_message,
                    status="unreachable")

    latency_ms = int((time.monotonic() - started) * 1000.0)
    if resp.status_code < 400:
        try:
            data = resp.json()
        except Exception:
            from services import provider_routing as _routing
            msg = "Провайдер вернул неожиданный ответ на запрос списка моделей."
            return _res(
                False, status="invalid_response",
                error="провайдер вернул не-JSON ответ",
                error_category=_routing.CATEGORY_BAD_RESPONSE,
                user_message=msg, http_status=int(resp.status_code),
                latency_ms=latency_ms)
        models = _extract_model_ids(data)
        return _res(
            True, models=models, http_status=int(resp.status_code),
            latency_ms=latency_ms,
            request_id=_response_request_id(resp, key))

    from services import provider_routing as _routing
    headers = getattr(resp, "headers", None)
    body = getattr(resp, "text", "") or ""
    info = _routing.classify_provider_error(
        int(resp.status_code), body=sanitize_error(body, key),
        headers=headers,
        request_id=_routing.extract_request_id(headers, body, secrets=(key,)),
        api_key=key)
    user_message = info.user_message
    status_code = int(resp.status_code)
    if status_code in (404, 405):
        user_message = ("Провайдер не предоставил список моделей. "
                        "Введите идентификатор модели вручную.")
    ra = info.retry_after_seconds
    if ra is not None and info.category == _routing.CATEGORY_RATE_LIMIT:
        user_message = _routing.provider_user_message(
            info.category, retry_after_seconds=ra)
    return _res(
        False, error=user_message, status="error",
        http_status=status_code, latency_ms=latency_ms,
        error_category=info.category,
        error_code=(info.error_code or None),
        user_message=user_message,
        retry_after_seconds=ra,
        request_id=info.request_id)


async def _probe_search(client: httpx.AsyncClient, base: str,
                        api_key: str, provider: str | None = None
                        ) -> httpx.Response:
    """Поисковый ключ: provider ('tavily'|'exa') либо авто по base/api_key."""
    low = base.lower()
    if provider is None:
        provider = "exa" if ("exa" in low
                             or (api_key or "").startswith("exa-")) else "tavily"
    if provider == "exa":
        return await client.post(
            "https://api.exa.ai/search",
            headers={"x-api-key": api_key},
            json={"query": "ping", "numResults": 1})
    return await client.post(
        "https://api.tavily.com/search",
        json={"api_key": api_key, "query": "ping", "max_results": 1})
