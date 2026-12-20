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
import logging

import httpx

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
    "media_share": "keys.media_share_secret",
    # 10.13 (F4, ADR-1013-1 §2.4): выделенные LLM Интеллекта.
    "intel_history_main": "keys.intel_history_api_key",
    "intel_background_main": "keys.intel_bg_api_key",
    # 10.14 (F8, UPD п.3): LLM саморефлексии (Экстрактор сути).
    "intel_reflection_main": "keys.intel_reflection_api_key",
}

_TIMEOUT_SECONDS = 15.0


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


def _intel_probe_fallback(block: str, base_url: str, model: str
                          ) -> tuple[str, str]:
    """Зеркалит runtime-фолбэк `LLMClient._worker_profile`: для выделенных
    LLM Интеллекта пустые base_url/model подставляются значениями основной
    модели (иначе «Проверить» даёт ложный not_configured/error)."""
    slug = _INTEL_BLOCK_SLUG.get(block)
    if slug is None:
        return base_url, model
    try:
        from config.settings import settings
        from services import hot_config as hot
        if not (base_url or "").strip():
            base_url = (hot.get("models.llm_base_url",
                                settings.LLM_BASE_URL) or "")
        if not (model or "").strip():
            model = (hot.get("models.llm_model_name",
                             settings.LLM_MODEL_NAME) or "")
    except Exception:
        logger.warning("[llm_probe] intel fallback резолв не удался",
                       exc_info=True)
    return base_url, model


def sanitize_error(text: str | None, api_key: str | None) -> str:
    """Убирает ключ из текста ошибки и обрезает (R17 — без эха)."""
    msg = (text or "").strip()
    if api_key:
        msg = msg.replace(api_key, "***")
    # Обрезаем длинные HTML-простыни провайдера.
    if len(msg) > 300:
        msg = msg[:300] + "…"
    return msg or "ошибка провайдера"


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
        }
        if error:
            out["error"] = error
        out.update(extra)
        return out

    base, base_error = _safe_base(base_url)
    if base_error:
        return _res(False, "not_configured", None, base_error)
    if not (api_key or "").strip():
        return _res(False, "not_configured", None, "ключ не задан")
    if not (model or "").strip():
        return _res(False, "not_configured", None, "модель не задана")
    if kind == "chat":
        deny_reason = _chat_capability_denial(
            base, model=model, purpose=purpose or "chat", slot=slot,
            role=role, task_id=task_id, inheritance=inheritance,
            connection_id=connection_id,
            purpose_evidence=purpose_evidence)
        if deny_reason:
            return _res(
                False, "unsupported_capability", None,
                f"эндпоинт настроен только для эмбеддингов ({deny_reason}) — "
                "chat-запрос не отправлен",
                error_category="unsupported_capability",
                error_code=deny_reason,
                capability_reason=deny_reason,
                capability_denied=True,
                synthetic=True,
                result_source="config_denial",
                probe_skipped=True)

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if kind == "stt":
                resp = await _post_multipart(
                    client, f"{base}/audio/transcriptions", _bearer(api_key),
                    {"model": model},
                    {"file": ("probe.wav", _silent_wav(), "audio/wav")})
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
        return _res(False, "timeout", None, sanitize_error(str(exc), api_key))
    except httpx.HTTPError as exc:
        return _res(False, "unreachable", None,
                    sanitize_error(str(exc), api_key))
    except Exception as exc:   # защита от не-httpx сетевых ошибок
        return _res(False, "unreachable", None,
                    sanitize_error(str(exc), api_key))

    if resp.status_code < 400:
        requested = (model or "").strip()
        # STT legacy: Groq/Whisper отвечает текстом/JSON; расшифровка тишины
        # не обязана быть непустой. Контракт 2xx не ужесточаем без нужды.
        if kind == "stt":
            return _res(True, "ok", resp.status_code)
        try:
            data = resp.json()
        except Exception:
            return _res(False, "invalid_response", resp.status_code,
                        "провайдер вернул не-JSON ответ")
        if not isinstance(data, dict):
            return _res(False, "invalid_response", resp.status_code,
                        "провайдер вернул неожиданный ответ")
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
        info = _routing.classify_provider_error(
            int(resp.status_code), body=getattr(resp, "text", "") or "")
        extra["error_category"] = info.category
        if info.error_code:
            extra["error_code"] = info.error_code
        if int(resp.status_code) == 429 or 500 <= int(resp.status_code) < 600:
            _ra = _routing.parse_retry_after(
                getattr(resp, "headers", None),
                max_seconds=_routing.ROUTE_CFG_RETRY_AFTER_MAX)
            if _ra is not None:
                extra["retry_after_seconds"] = _ra
    except Exception:
        pass
    return _res(False, "error", resp.status_code,
                sanitize_error(getattr(resp, "text", ""), api_key), **extra)


async def probe_block(block: str, base_url: str = "", model: str = "",
                      api_key: str = "") -> dict:
    """Возвращает {"ok", "http_status", "latency_ms", "model"[, "error"]}.

    MODEL-ROUTING-UX-01: блок принимается, если он legacy-known ИЛИ разрешается
    каноническим ``model_slots`` (service/answers primary+reserve,
    ``connection:<id>``, per-task ``task:<id>[:reserve]``). Переданные UI
    base/model/key имеют приоритет (проба до сохранения), пустые поля
    добираются из разрешённого профиля; неполный профиль → честный
    ``not_configured``, а не ``неизвестный блок``.
    """
    import time
    started = time.monotonic()

    def _result(ok: bool, http_status, error=None, **extra) -> dict:
        out = {
            "ok": ok,
            "http_status": http_status,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "model": model,
        }
        if error:
            out["error"] = error
        out.update(extra)
        return out

    legacy = block in KNOWN_BLOCKS
    profile = None
    if legacy:
        # S10.13-10: выделенные LLM Интеллекта при пустых base/model зеркалят
        # runtime-фолбэк на основную модель (до резолва ключа/сети).
        base_url, model = _intel_probe_fallback(block, base_url, model)
    else:
        profile = _resolve_reference_profile(block)
        if profile is None:
            return _result(False, None, "неизвестный блок")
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
    # пустой api_key → сохранённый ключ legacy-блока либо канонического профиля.
    if not (api_key or "").strip():
        api_key = (_saved_api_key(block, profile) if profile is not None
                   else _saved_api_key(block))
    if not (api_key or "").strip() and profile is not None:
        api_key = profile.api_key or ""

    # media_share — не сетевой LLM: проверяем, что секрет задан.
    if block == "media_share":
        if api_key:
            return _result(True, 200)
        return _result(False, None, "секрет подписи не задан")

    # MAJOR-1: search_keys НЕ требует base_url — ходит на фиксированные
    # Exa/Tavily; ветка обрабатывается ДО проверки base_url.
    # MINOR-2: суффикс `:tavily`/`:exa` тестирует КОНКРЕТНЫЙ ключ.
    if block.startswith("search_keys"):
        provider = None
        if ":" in block:
            provider = block.split(":", 1)[1]
            if provider not in ("tavily", "exa"):
                return _result(False, None, "неизвестный блок")
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
                resp = await _probe_search(client, (base_url or "").strip(),
                                           api_key, provider=provider)
        except httpx.HTTPError as exc:
            return _result(False, None, sanitize_error(str(exc), api_key))
        if resp.status_code < 400:
            return _result(True, resp.status_code)
        return _result(False, resp.status_code,
                       sanitize_error(resp.text, api_key))

    # ADR-109-3: chat/embeddings/stt — единый probe_openai.
    #   * transcribe_groq — Whisper-модель принимает только
    #     POST /audio/transcriptions (chat давал ложный error);
    #   * transcribe_openrouter — расшифровка идёт через chat.completions с
    #     input_audio (см. openrouter_transcriber), поэтому chat-probe корректен;
    #   * embeddings — POST /embeddings; остальные — POST /chat/completions.
    if block == "transcribe_groq":
        kind = "stt"
    elif block in _EMBEDDING_BLOCKS:
        kind = "embeddings"
    else:
        kind = "chat"
    meta = {
        "purpose": (profile.purpose if profile is not None else None),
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
        base_url, api_key, model, kind=kind,
        timeout=_TIMEOUT_SECONDS, **call_meta)
    extra = {}
    for field in ("status", "requested_model", "returned_model", "dims",
                  "note", "error_category", "error_code",
                  "retry_after_seconds", "capability_reason",
                  "capability_denied", "synthetic", "result_source",
                  "probe_skipped"):
        if field in result:
            extra[field] = result[field]
    return _result(result["ok"], result["http_status"],
                   result.get("error"), **extra)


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
