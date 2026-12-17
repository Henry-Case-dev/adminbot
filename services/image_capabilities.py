"""EXTRA (extra-cover-style-pipeline, round1028, ADR-1028-4 D2; spec §3.7/§14–§18,
§37/§38/§53/§71) — Image Model Capability Resolver.

Резолв `provider + base_url + model → ImageModelCapabilities` **без** хардкода
лимитов (`800` НЕ переносится в код, §15/DC-7). Precedence (§16):

  1. explicit developer override (env-JSON/CSV, аварийный escape hatch);
  2. runtime/provider API metadata (`GET /api/v1/image-models?detailed=true`
     + `GET /api/v1/images/models/{model}/endpoints`);
  3. provider-specific model catalog;
  4. verified internal capability registry;
  5. `unknown`/conservative fallback (`image_edit=unknown`, `max_input_images=0`).

Cache по `provider+base_url+model` (TTL + invalidation на смену connection/
model/reload config/explicit refresh, §17/§71). Fail-open: discovery недоступен
→ conservative `unknown`, сохранение профиля не запрещено (§58).
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field, replace

from config.settings import settings

logger = logging.getLogger(__name__)

# Единицы prompt-лимита (§18): chars | tokens | bytes | unknown.
UNIT_CHARS = "chars"
UNIT_TOKENS = "tokens"
UNIT_BYTES = "bytes"
UNIT_UNKNOWN = "unknown"
PROMPT_UNITS = (UNIT_CHARS, UNIT_TOKENS, UNIT_BYTES, UNIT_UNKNOWN)

# Источники значения лимита (§11.2 D3).
SOURCE_OVERRIDE = "developer_override"
SOURCE_DISCOVERY = "provider_or_registry"
SOURCE_INTERNAL = "internal_config"
SOURCE_UNKNOWN = "unknown"
# ASAP 4.2 Step 2c-1 (T-4814): дополнительные уровни precedence.
SOURCE_LIVE_MODEL = "live_model_metadata"
SOURCE_LIVE_ROUTE = "live_route_metadata"
SOURCE_VERIFIED_REGISTRY = "verified_registry"
SOURCE_RUNTIME_DISCOVERED = "cached_runtime_discovered"
# ASAP 4.3 (§7.1, T-4847): ручной override из MiniApp — высший приоритет
# (per provider+base_url+model+operation; хранится в bot_settings).
SOURCE_MANUAL = "manual_override"
# ASAP 4.4 (§2, T-4875): успешный bounded adaptive retry без известного N —
# «безопасный потолок» (successful compiled length), НЕ exact provider max.
SOURCE_RUNTIME_SAFE = "runtime_safe"

# ASAP 4.4 (§2, T-4874): публичная таксономия источника prompt-лимита.
# UI/API обязаны показывать taxonomy источника и число, когда оно доказано
# (никакого «неизвестно» при наличии проверенной информации). Learned
# ceiling НЕ выдаётся за exact provider maximum.
TAXONOMY_PUBLISHED_EXACT = "published_exact"
TAXONOMY_RUNTIME_EXACT = "runtime_exact"
TAXONOMY_MANUAL = "manual"
TAXONOMY_LEARNED_SAFE_CEILING = "learned_safe_ceiling"
TAXONOMY_UNKNOWN = "unknown"

_SOURCE_TAXONOMY = {
    SOURCE_OVERRIDE: TAXONOMY_MANUAL,        # env escape hatch — явное число
    SOURCE_DISCOVERY: TAXONOMY_PUBLISHED_EXACT,
    SOURCE_INTERNAL: TAXONOMY_PUBLISHED_EXACT,
    SOURCE_LIVE_MODEL: TAXONOMY_PUBLISHED_EXACT,
    SOURCE_LIVE_ROUTE: TAXONOMY_PUBLISHED_EXACT,
    SOURCE_VERIFIED_REGISTRY: TAXONOMY_PUBLISHED_EXACT,
    SOURCE_RUNTIME_DISCOVERED: TAXONOMY_RUNTIME_EXACT,
    SOURCE_RUNTIME_SAFE: TAXONOMY_LEARNED_SAFE_CEILING,
    SOURCE_MANUAL: TAXONOMY_MANUAL,
    SOURCE_UNKNOWN: TAXONOMY_UNKNOWN,
}
_EXACT_TAXONOMIES = (TAXONOMY_PUBLISHED_EXACT, TAXONOMY_RUNTIME_EXACT)


def prompt_limit_source_taxonomy(source) -> str:
    """§2/T-4874: публичная taxonomy источника лимита (5 значений)."""
    return _SOURCE_TAXONOMY.get(str(source or ""), TAXONOMY_UNKNOWN)


def prompt_limit_is_exact(taxonomy) -> bool:
    """Exact provider max — только published/runtime exact; learned
    ceiling/manual/unknown НЕ выдаются за точный максимум провайдера."""
    return str(taxonomy or "") in _EXACT_TAXONOMIES


# Ключ `bot_settings` для ручных лимитов MiniApp:
# {"provider|base_url|model|operation": {"value": N, "unit": "chars"}}.
MANUAL_LIMIT_SETTING_KEY = "cover_style.prompt_limit_overrides"

# Операции capability (§7): generate/edit (обработка стиля — edit).
OPERATION_GENERATE = "image_generate"
OPERATION_EDIT = "image_edit"


def manual_limit_key(provider: str, base_url: str, model: str,
                     operation: str | None = None) -> str:
    """Ключ ручного override: provider+base_url+model+operation (§7).

    Без `operation` — generic-ключ слота (фолбэк для всех операций)."""
    base = _override_key(provider, base_url, model)
    return f"{base}|{operation}" if operation else base


def manual_limit_map() -> dict:
    """Ручные лимиты из `bot_settings` (MiniApp, §7.2). Fail-open → {}."""
    try:
        from services import hot_config as hot
        raw = hot.get(MANUAL_LIMIT_SETTING_KEY, {})
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    return raw


def _manual_prompt_limit(provider: str, base_url: str, model: str,
                         operation: str | None
                         ) -> PromptLimit | None:
    """Ручной limit (MiniApp) для слота: operation-ключ → generic-ключ.

    Возвращает `PromptLimit(source=SOURCE_MANUAL)` или None. Пустое/invalid
    значение не применяется (manual не превращается в ложный 0)."""
    table = manual_limit_map()
    if not table:
        return None
    entry = None
    if operation:
        entry = table.get(manual_limit_key(provider, base_url, model,
                                           operation))
    if entry is None:
        entry = table.get(manual_limit_key(provider, base_url, model))
    if not isinstance(entry, dict):
        return None
    raw_value = entry.get("value")
    if isinstance(raw_value, dict):
        raw_value = raw_value.get("value")
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    unit = str(entry.get("unit") or UNIT_UNKNOWN)
    return PromptLimit(value=value,
                       unit=unit if unit in PROMPT_UNITS else UNIT_UNKNOWN,
                       source=SOURCE_MANUAL)


def manual_limit_entry(provider: str, base_url: str, model: str,
                       operation: str | None = None) -> dict | None:
    """Публичное представление ручного override для UI (§7.2/§9)."""
    limit = _manual_prompt_limit(provider, base_url, model, operation)
    if limit is None:
        return None
    return {"value": limit.value, "unit": limit.unit,
            "source": SOURCE_MANUAL}


def _apply_manual(caps: ImageModelCapabilities, provider: str,
                  base_url: str, model: str,
                  operation: str | None) -> ImageModelCapabilities:
    """§7.1: manual override — высший приоритет; другие поля не затираются."""
    manual = _manual_prompt_limit(provider, base_url, model, operation)
    if manual is not None:
        caps.prompt_limit = manual
        if caps.source in (SOURCE_UNKNOWN, SOURCE_DISCOVERY,
                           SOURCE_RUNTIME_DISCOVERED, SOURCE_RUNTIME_SAFE):
            caps.source = SOURCE_MANUAL
    return caps


def dynamic_prompt_limit_enabled() -> bool:
    """Kill-switch `IMAGE_PROMPT_LIMIT_DYNAMIC_ENABLED` (ASAP 4.2 Step 2c-1,
    spec §3/R8-J; env-only, default ON). OFF → прежний precedence байт-в-байт."""
    try:
        return bool(getattr(settings, "IMAGE_PROMPT_LIMIT_DYNAMIC_ENABLED",
                            True))
    except Exception:      # pragma: no cover - защитная ветка
        return True

# Трёхзначная логика для capability-полей (может быть неизвестно, §3.7).
TRUE = "yes"
FALSE = "no"
UNKNOWN = "unknown"


@dataclass
class PromptLimit:
    """Лимит промпта: значение + единица + источник (§14/§18)."""

    value: int | None = None
    unit: str = UNIT_UNKNOWN
    source: str = SOURCE_UNKNOWN

    def as_dict(self) -> dict:
        return {"value": self.value, "unit": self.unit, "source": self.source}

    @property
    def known(self) -> bool:
        """T-4814: известен хотя бы числовой лимит; отсутствие единицы
        (`unknown`) не делает лимит недействительным (внутренняя арифметика
        трактует unknown как chars, §3)."""
        try:
            return self.value is not None and int(self.value) > 0
        except (TypeError, ValueError):
            return False


@dataclass
class ImageModelCapabilities:
    """Возможности image-модели (§14). Значения — из источника, не догма."""

    text_to_image: str = UNKNOWN
    image_edit: str = UNKNOWN
    prompt_limit: PromptLimit = field(default_factory=PromptLimit)
    max_input_images: int | None = None
    max_input_bytes: int | None = None
    supported_sizes: list[str] = field(default_factory=list)
    prompt_expansion: str = UNKNOWN
    async_jobs: bool = False
    source: str = SOURCE_UNKNOWN

    def as_dict(self) -> dict:
        return {
            "text_to_image": self.text_to_image,
            "image_edit": self.image_edit,
            "prompt_limit": self.prompt_limit.as_dict(),
            "max_input_images": self.max_input_images,
            "max_input_bytes": self.max_input_bytes,
            "supported_sizes": list(self.supported_sizes),
            "prompt_expansion": self.prompt_expansion,
            "async_jobs": self.async_jobs,
            "source": self.source,
        }

    @property
    def edit_supported(self) -> bool:
        """True — edit точно поддерживается; False/UNKNOWN — нет/неизвестно."""
        return self.image_edit == TRUE

    @property
    def references_available(self) -> int | None:
        """`max_input_images − base cover` = доступно references (§13/§37).

        base cover всегда занимает 1 input; None — если лимит неизвестен.
        """
        if self.max_input_images is None:
            return None
        return max(0, int(self.max_input_images) - 1)


def conservative_unknown() -> ImageModelCapabilities:
    """Conservative fallback (§16 п.5): edit неизвестен, 0 input images."""
    return ImageModelCapabilities(
        text_to_image=UNKNOWN, image_edit=UNKNOWN,
        prompt_limit=PromptLimit(), max_input_images=0,
        max_input_bytes=None, supported_sizes=[], prompt_expansion=UNKNOWN,
        async_jobs=False, source=SOURCE_UNKNOWN)


# ── Machine-readable 400 → prompt-limit extraction (T-4814, spec §3) ────────

_UNIT_WORDS = {
    "char": UNIT_CHARS, "chars": UNIT_CHARS, "character": UNIT_CHARS,
    "characters": UNIT_CHARS, "token": UNIT_TOKENS, "tokens": UNIT_TOKENS,
    "byte": UNIT_BYTES, "bytes": UNIT_BYTES,
}

_PROMPT_LIMIT_PATTERNS = (
    re.compile(r"prompt\s+(?:max|maximum)\s+(?:length\s+is\s+)?(\d+)\s*"
               r"(characters?|chars|tokens?|bytes?)?", re.IGNORECASE),
    re.compile(r"maximum\s+prompt\s+length\s+is\s+(\d+)\s*"
               r"(characters?|chars|tokens?|bytes?)?", re.IGNORECASE),
    re.compile(r"prompt\s+length\s+(?:must\s+be\s+)?(?:<=?|at\s+most|max)"
               r"\s*(\d+)\s*(characters?|chars|tokens?|bytes?)?", re.IGNORECASE),
    re.compile(r"maximum\s+(\d+)\s+(characters?|chars|tokens?|bytes?)",
               re.IGNORECASE),
    re.compile(r"max_prompt_length[\"'\s:=]+(\d+)", re.IGNORECASE),
    re.compile(r"prompt_limit[\"'\s:=]+(\d+)", re.IGNORECASE),
    # ASAP 4.4 (§2/T-4875): provider сам называет число в «please shorten…
    # to N characters» — это machine-readable runtime_exact, не hardcode.
    re.compile(r"(?:shorten|shorter|reduce)[^.\n]{0,120}?(\d+)\s*"
               r"(characters?|chars|tokens?|bytes?)", re.IGNORECASE),
)


def extract_prompt_limit(text) -> tuple[int, str] | None:
    """Извлечь `(value, unit)` из machine-readable provider-ошибки (spec §3).

    Никакого hardcode `800`: значение берётся ТОЛЬКО из явного сообщения
    провайдера. `unit` неизвестен → chars (prompt провайдера — текстовая
    величина). Возвращает None, если N не распознан."""
    raw = str(text or "")
    if not raw:
        return None
    for pattern in _PROMPT_LIMIT_PATTERNS:
        match = pattern.search(raw)
        if not match:
            continue
        try:
            value = int(match.group(1))
        except (TypeError, ValueError, IndexError):
            continue
        if value <= 0:
            continue
        unit = UNIT_CHARS
        try:
            word = (match.group(2) or "").lower()
        except IndexError:
            word = ""
        unit = _UNIT_WORDS.get(word, UNIT_CHARS)
        return value, unit
    return None


def looks_like_prompt_too_long(text, reason_code: str = "") -> bool:
    """ASAP 4.4 (§2/T-4875): семантическая классификация «prompt too long».

    Провайдер отклонил промпт как слишком длинный, но ЧИСЛА не сообщил
    (например «Your prompt is too long ... Please shorten»). Не заменяет
    machine-readable extraction: вызывается только когда N не извлечён.
    Консервативно: generic 400 без prompt-семантики остаётся `bad_request`."""
    code = str(reason_code or "").strip().lower()
    if code and "prompt" in code and any(
            token in code for token in ("long", "length", "exceed")):
        return True
    raw = re.sub(r"\s+", " ", str(text or "")).lower()
    if "prompt" not in raw:
        return False
    return any(hint in raw for hint in (
        "too long", "shorten", "too many characters", "exceeds",
        "maximum length", "character limit"))


def extract_provider_error(body) -> dict:
    """R17-safe diagnostics из provider error-body (T-4813, spec §2/§29).

    Возвращает ТОЛЬКО `{status, reason_code, message, request_id, route,
    model}`; ключи/промпты/data-URL/reference-bytes НЕ извлекаются. `message`
    санитизируется (truncate, без URL/query)."""
    out: dict = {}
    if isinstance(body, dict):
        err = body.get("error")
        code = ""
        if isinstance(err, str):
            code = err
        elif isinstance(err, dict):
            code = str(err.get("code") or err.get("type") or "")
        if not code:
            code = str(body.get("code") or body.get("type") or "")
        out["reason_code"] = code[:80]
        for key in ("request_id", "requestId", "id"):
            if body.get(key):
                out["request_id"] = str(body.get(key))[:80]
                break
        raw_msg = body.get("message") or body.get("detail")
        if isinstance(err, dict):
            raw_msg = raw_msg or err.get("message")
        if raw_msg:
            out["message"] = _sanitize_error_text(str(raw_msg))[:240]
    return out


def _sanitize_error_text(text: str) -> str:
    """Убрать из сообщения URL/query, data-URL/байты и key-подобные токены
    (R17)."""
    import re as _re
    clean = _re.sub(r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=]+",
                    "<data-url>", text)
    clean = _re.sub(r"https?://[^\s\"']+", "<url>", clean)
    clean = _re.sub(r"Bearer\s+\S+", "Bearer <redacted>", clean,
                    flags=_re.IGNORECASE)
    clean = _re.sub(r"sk-[A-Za-z0-9_\-]{3,}", "sk-<redacted>", clean)
    clean = _re.sub(r"\b[A-Za-z0-9_\-]{40,}\b", "<redacted>", clean)
    clean = _re.sub(r"\s+", " ", clean).strip()
    return clean


# ── developer override (уровень 1) ──────────────────────────────────────────

def _parse_override_entry(raw: dict) -> ImageModelCapabilities | None:
    if not isinstance(raw, dict):
        return None
    caps = conservative_unknown()
    caps.source = SOURCE_OVERRIDE
    if "text_to_image" in raw:
        caps.text_to_image = TRUE if raw["text_to_image"] else FALSE
    if "image_edit" in raw:
        caps.image_edit = TRUE if raw["image_edit"] else FALSE
    if "max_input_images" in raw:
        try:
            caps.max_input_images = int(raw["max_input_images"])
        except (TypeError, ValueError):
            pass
    if "max_input_bytes" in raw:
        try:
            caps.max_input_bytes = int(raw["max_input_bytes"])
        except (TypeError, ValueError):
            pass
    if isinstance(raw.get("supported_sizes"), list):
        caps.supported_sizes = [str(s) for s in raw["supported_sizes"]]
    if "prompt_expansion" in raw:
        caps.prompt_expansion = TRUE if raw["prompt_expansion"] else FALSE
    if "async_jobs" in raw:
        caps.async_jobs = bool(raw["async_jobs"])
    if isinstance(raw.get("prompt_limit"), dict):
        pl = raw["prompt_limit"]
        unit = str(pl.get("unit") or UNIT_UNKNOWN)
        caps.prompt_limit = PromptLimit(
            value=pl.get("value"), unit=unit if unit in PROMPT_UNITS
            else UNIT_UNKNOWN, source=SOURCE_OVERRIDE)
    return caps


def _override_map() -> dict[str, dict]:
    """env `COVER_STYLE_CAPABILITY_OVERRIDES` — JSON `{key: caps}` (§16/D2).

    Ключ — `provider+base_url+model` (или `*` wildcard). НЕ UI-настройка.
    """
    raw = os.getenv("COVER_STYLE_CAPABILITY_OVERRIDES", "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except ValueError:
        logger.warning("[image_caps] override JSON parse failed")
        return {}


def _override_key(provider: str, base_url: str, model: str) -> str:
    return f"{provider}|{base_url}|{model}"


# ── runtime discovery (уровень 2) ───────────────────────────────────────────

_PROMPT_LIMIT_KEYS = (
    "max_prompt_length", "prompt_length", "prompt_limit", "max_prompt_chars",
    "prompt_max_chars", "max_prompt_tokens", "max_input_tokens",
    "max_prompt_size",
)


def _extract_limit_value(raw) -> tuple[int, str] | None:
    """Значение лимита из metadata-поля (int | str «N chars» | dict)."""
    if raw is None:
        return None
    if isinstance(raw, dict):
        for key in ("value", "max", "limit", "length"):
            if key in raw:
                return _extract_limit_value(raw[key])
        return None
    if isinstance(raw, (int, float)):
        return (int(raw), UNIT_UNKNOWN) if int(raw) > 0 else None
    parsed = extract_prompt_limit(raw)
    if parsed is not None:
        return parsed
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return (value, UNIT_UNKNOWN) if value > 0 else None


def _prompt_limit_from_metadata(entry: dict | None
                                ) -> tuple[int, str] | None:
    """Найти prompt-limit в model/route metadata (без выдумывания)."""
    if not isinstance(entry, dict):
        return None
    for key in _PROMPT_LIMIT_KEYS:
        if key in entry:
            parsed = _extract_limit_value(entry.get(key))
            if parsed is not None:
                return parsed
    for container_key in ("limits", "capabilities", "parameters",
                          "route", "input_reference_constraints"):
        container = entry.get(container_key)
        if isinstance(container, dict):
            for key in _PROMPT_LIMIT_KEYS:
                if key in container:
                    parsed = _extract_limit_value(container.get(key))
                    if parsed is not None:
                        return parsed
    return None


def _positive_int(raw) -> int | None:
    """Положительное целое из metadata-поля; иначе None (не выдумываем)."""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _max_input_images_from_entry(entry: dict) -> int | None:
    """`max_input_images` из model/route metadata провайдера (§13/§37).

    Проверяются оба реальных места каталога NanoGPT (`image-models?detailed`)
    и endpoint-ответа: ``supported_parameters.max_input_images`` и
    ``input_image_constraints.max_items`` /
    ``input_reference_constraints.max_items``. Никаких модельных таблиц:
    значение берётся ТОЛЬКО из опубликованного metadata; отсутствие → None.
    """
    if not isinstance(entry, dict):
        return None
    params = entry.get("supported_parameters")
    if isinstance(params, dict):
        value = _positive_int(params.get("max_input_images"))
        if value is not None:
            return value
        for container_key in ("input_image_constraints",
                              "input_reference_constraints"):
            container = params.get(container_key)
            if isinstance(container, dict):
                value = _positive_int(container.get("max_items"))
                if value is not None:
                    return value
    for container_key in ("input_image_constraints",
                          "input_reference_constraints"):
        container = entry.get(container_key)
        if isinstance(container, dict):
            value = _positive_int(container.get("max_items"))
            if value is not None:
                return value
    return None


def _endpoint_entries(endpoints: dict | None) -> list[dict]:
    """Endpoint-записи discovery (§2.3).

    NanoGPT отдаёт конверт ``{id, endpoints: [{…}]}`` с per-endpoint
    ``supported_parameters``/``input_reference_constraints``; исторический
    (и тестовый) контракт — плоский dict. Оба вида читаются одинаково,
    без выдуманных полей.
    """
    if not isinstance(endpoints, dict):
        return []
    items = endpoints.get("endpoints")
    if isinstance(items, list):
        return [item for item in items if isinstance(item, dict)]
    return [endpoints]


def parse_discovery(model_entry: dict, endpoints: dict | None = None
                    ) -> ImageModelCapabilities:
    """Собрать capabilities из discovery-ответа провайдера (§3.7/§2.3).

    `model_entry` — элемент `GET /api/v1/image-models?detailed=true`;
    `endpoints` — ответ `GET /api/v1/images/models/{model}/endpoints`.
    Ничего не выдумываем: если поле отсутствует — остаётся `unknown`.
    ASAP 4.2 Step 2c-1 (T-4814): реально заполняем `prompt_limit` из live
    model/route metadata (precedence model → route), иначе честный unknown.
    """
    caps = conservative_unknown()
    caps.source = SOURCE_DISCOVERY
    caps.max_input_images = None
    if not isinstance(model_entry, dict):
        model_entry = {}
    arch = model_entry.get("architecture") or {}
    modalities = arch.get("input_modalities") or []
    if "image" in modalities or "text" in modalities:
        caps.text_to_image = TRUE
    procs = model_entry.get("capabilities") or {}
    if procs.get("image_generation") is True:
        caps.text_to_image = TRUE
    if procs.get("image_to_image") is True or procs.get("inpainting") is True:
        caps.image_edit = TRUE
    elif procs.get("image_to_image") is False and procs.get("inpainting") is False:
        caps.image_edit = FALSE
    params = model_entry.get("supported_parameters") or {}
    if isinstance(params.get("resolutions"), list):
        caps.supported_sizes = [str(s) for s in params["resolutions"]]
    # §13/§37: лимит входных изображений из live model metadata (реальные
    # поля каталога NanoGPT: `max_input_images` / `input_image_constraints`).
    # Один только лимит НЕ доказывает edit: text-to-image модели тоже могут
    # публиковать input-constraints; edit остаётся из `capabilities`.
    caps.max_input_images = _max_input_images_from_entry(model_entry)
    # T-4814: live model metadata → prompt_limit.
    model_limit = _prompt_limit_from_metadata(model_entry)
    if model_limit is not None:
        value, unit = model_limit
        caps.prompt_limit = PromptLimit(value=value, unit=unit,
                                        source=SOURCE_LIVE_MODEL)
    endpoint_entries = _endpoint_entries(endpoints)
    if endpoint_entries:
        # T-4814: live route metadata → prompt_limit (только если model-слой
        # не дал значения).
        if not caps.prompt_limit.known:
            for entry in endpoint_entries:
                route_limit = _prompt_limit_from_metadata(entry)
                if route_limit is not None:
                    value, unit = route_limit
                    caps.prompt_limit = PromptLimit(value=value, unit=unit,
                                                    source=SOURCE_LIVE_ROUTE)
                    break
        for entry in endpoint_entries:
            # Per-endpoint capabilities: явный TRUE на уровне маршрута —
            # поддержка edit; FALSE не затирает уже подтверждённый TRUE
            # (другой маршрут/слой), но фиксирует «не умеет» при unknown.
            eprocs = entry.get("capabilities")
            if isinstance(eprocs, dict):
                if eprocs.get("image_to_image") is True \
                        or eprocs.get("inpainting") is True:
                    caps.image_edit = TRUE
                elif eprocs.get("image_to_image") is False \
                        and eprocs.get("inpainting") is False \
                        and caps.image_edit == UNKNOWN:
                    caps.image_edit = FALSE
        for entry in endpoint_entries:
            max_inputs = _max_input_images_from_entry(entry)
            if max_inputs is not None:
                caps.max_input_images = max_inputs
                # Лимит входов сам по себе НЕ доказывает edit: text-to-image
                # модели тоже публикуют input-constraints (проверено на
                # реальном каталоге). Подтверждаем edit только если ни один
                # слой не сказал явно «нет».
                if caps.image_edit != FALSE:
                    caps.image_edit = TRUE
                break
        for entry in endpoint_entries:
            constraints = entry.get("input_reference_constraints")
            if not isinstance(constraints, dict):
                constraints = {}
            route = constraints.get("route") or entry.get("route") or {}
            if caps.max_input_bytes is None and isinstance(route, dict):
                value = _positive_int(route.get("max_bytes"))
                if value is not None:
                    caps.max_input_bytes = value
        if any("supports_streaming" in entry for entry in endpoint_entries):
            caps.async_jobs = False      # documented image routes non-streaming
    return caps


# ── cache (§17/§71) ─────────────────────────────────────────────────────────

_CACHE: dict[str, tuple[float, ImageModelCapabilities]] = {}
# AR-C3: результаты live-discovery (`resolve_capabilities_auto`) хранятся
# отдельно от `_CACHE`: sync-резолв пишет в `_CACHE` консервативный
# `unknown` при каждом холодном вызове, и раньше auto-discovery принимал эту
# запись за «готовый ответ» и НЕ ходил в каталог. Теперь auto уважает только
# свои собственные попытки (успех ИЛИ честную неудачу), а найденный результат
# зеркалится в `_CACHE`, чтобы его видел и sync-резолв (capability-gate и
# исполнение используют один verified-набор).
_DISCOVERY_CACHE: dict[str, tuple[float, ImageModelCapabilities]] = {}
_DEFAULT_TTL_SECONDS = 900.0

# COVER-400: learned safe ceilings живут ДОЛЬШЕ TTL-кеша capabilities.
# Иначе эмпирически выученный потолок (source `runtime_safe`) истекал через
# `_DEFAULT_TTL_SECONDS` и каждый следующий job снова шёл с лимитом `unknown`,
# отправлял полный prompt и получал 400 «prompt is too long». Ключ тот же,
# что у `_CACHE` (provider+base_url+model+route), значение — (value, unit).
_LEARNED_CEILINGS: dict[str, tuple[int, str]] = {}


def _ttl() -> float:
    try:
        return float(os.getenv("COVER_STYLE_CAPABILITY_TTL_SECONDS", "")
                     or _DEFAULT_TTL_SECONDS)
    except ValueError:
        return _DEFAULT_TTL_SECONDS


def reset_cache() -> None:
    """Полный сброс (тесты/смена конфигурации): TTL-кеш + learned ceilings."""
    _CACHE.clear()
    _DISCOVERY_CACHE.clear()
    _LEARNED_CEILINGS.clear()


def invalidate(provider: str, base_url: str, model: str) -> None:
    """Инвалидация конкретной записи (§17: смена connection/model)."""
    key = _override_key(provider, base_url, model)
    _CACHE.pop(key, None)
    _DISCOVERY_CACHE.pop(key, None)


def _cache_key(provider: str, base_url: str, model: str,
               route: str | None = None) -> str:
    """Cache key T-4814: `provider+base_url+model+route` (смена route/модели
    инвалидирует; `800` не протекает между route)."""
    base = _override_key(provider, base_url, model)
    return base if not route else f"{base}|{str(route).strip().lower()}"


def _cache_get(key: str):
    entry = _CACHE.get(key)
    if entry is None:
        return None
    ts, caps = entry
    if (time.monotonic() - ts) > _ttl():
        _CACHE.pop(key, None)
        return None
    return caps


def _cache_put(key: str, caps: ImageModelCapabilities) -> None:
    _CACHE[key] = (time.monotonic(), caps)


def _discovery_get(key: str):
    entry = _DISCOVERY_CACHE.get(key)
    if entry is None:
        return None
    ts, caps = entry
    if (time.monotonic() - ts) > _ttl():
        _DISCOVERY_CACHE.pop(key, None)
        return None
    return caps


def _discovery_put(key: str, caps: ImageModelCapabilities) -> None:
    """Результат live-discovery (успех ИЛИ честная неудача) → TTL-кеш."""
    _DISCOVERY_CACHE[key] = (time.monotonic(), caps)


def _merge_caps(primary: ImageModelCapabilities | None,
                secondary: ImageModelCapabilities | None
                ) -> ImageModelCapabilities | None:
    """Discovery — база; известные поля более сильного кэша не теряются.

    Нужен, чтобы verified discovery-ответ не затирал, например, выученный
    prompt-limit (`runtime_safe`) или runtime-discovered лимит: поля
    заполняются только там, где discovery оставил честный `unknown`/None.
    """
    if primary is None:
        return replace(secondary) if secondary is not None else None
    if secondary is None:
        try:
            return replace(primary)
        except Exception:      # pragma: no cover - защитная ветка
            return primary
    try:
        merged = replace(primary)
    except Exception:      # pragma: no cover - защитная ветка
        return primary
    if not merged.prompt_limit.known and secondary.prompt_limit.known:
        merged.prompt_limit = secondary.prompt_limit
    if merged.image_edit == UNKNOWN and secondary.image_edit != UNKNOWN:
        merged.image_edit = secondary.image_edit
    if merged.text_to_image == UNKNOWN and secondary.text_to_image != UNKNOWN:
        merged.text_to_image = secondary.text_to_image
    if merged.max_input_images is None \
            and secondary.max_input_images is not None:
        merged.max_input_images = secondary.max_input_images
    if merged.max_input_bytes is None and secondary.max_input_bytes is not None:
        merged.max_input_bytes = secondary.max_input_bytes
    return merged


def record_runtime_limit(provider: str, base_url: str, model: str,
                         route: str | None, value: int, unit: str) -> None:
    """Закэшировать prompt-limit, извлечённый из machine-readable 400
    (T-4814): уровень `cached runtime-discovered`, per
    `provider+base_url+model+route`. Существующие capability-поля
    сохраняются (обновляется только prompt_limit)."""
    provider = str(provider or "").strip()
    base_url = str(base_url or "").strip().rstrip("/")
    model = str(model or "").strip()
    key = _cache_key(provider, base_url, model, route)
    existing = _cache_get(key)
    caps = existing if existing is not None else conservative_unknown()
    unit = unit if unit in PROMPT_UNITS else UNIT_CHARS
    caps.source = SOURCE_RUNTIME_DISCOVERED
    caps.prompt_limit = PromptLimit(value=int(value), unit=unit,
                                    source=SOURCE_RUNTIME_DISCOVERED)
    _cache_put(key, caps)


def record_runtime_safe_ceiling(provider: str, base_url: str, model: str,
                                route: str | None, value: int,
                                unit: str = UNIT_CHARS, *,
                                only_raise: bool = False) -> int | None:
    """T-4875: успешный bounded adaptive retry без известного N → route-specific
    `learned_safe_ceiling` (successful compiled length) с source
    `runtime_safe`, НЕ exact provider max.

    Не понижает более сильный источник: если в кэше уже known-лимит
    (published/runtime exact), запись не перезаписывается; обновляется только
    unknown/предыдущий learned ceiling.

    ASAP 7 B5 (``only_raise=True``): learned ceiling НЕ ракетится вниз —
    повторный squeeze-retry с более коротким промптом оставляет прежний
    (больший) ceiling, иначе будущие Style Edit хронически теряют
    cover_brief/story. Возвращает сохранённое значение (или None)."""
    provider = str(provider or "").strip()
    base_url = str(base_url or "").strip().rstrip("/")
    model = str(model or "").strip()
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    key = _cache_key(provider, base_url, model, route)
    existing = _cache_get(key)
    caps = existing if existing is not None else conservative_unknown()
    if existing is None and key in _LEARNED_CEILINGS:
        # COVER-400: TTL истёк, но выученный потолок помним — `only_raise`
        # bound должен сравнивать с ним, а не с пустым unknown.
        prev_value, prev_unit = _LEARNED_CEILINGS[key]
        caps.source = SOURCE_RUNTIME_SAFE
        caps.prompt_limit = PromptLimit(value=prev_value, unit=prev_unit,
                                        source=SOURCE_RUNTIME_SAFE)
    current = caps.prompt_limit
    if current.known and current.source not in (SOURCE_UNKNOWN,
                                                SOURCE_RUNTIME_SAFE):
        return current.value
    if only_raise and current.known and current.source == SOURCE_RUNTIME_SAFE \
            and value < int(current.value):
        # B5: bound — не понижаем уже выученный safe-ceiling.
        return current.value
    if caps.source in (SOURCE_UNKNOWN, SOURCE_DISCOVERY,
                       SOURCE_RUNTIME_DISCOVERED, SOURCE_RUNTIME_SAFE):
        caps.source = SOURCE_RUNTIME_SAFE
    unit = unit if unit in PROMPT_UNITS else UNIT_CHARS
    caps.prompt_limit = PromptLimit(value=value, unit=unit,
                                    source=SOURCE_RUNTIME_SAFE)
    _cache_put(key, caps)
    _LEARNED_CEILINGS[key] = (int(value), unit)
    return value


# ── public resolver ─────────────────────────────────────────────────────────

# Verified adapter/docs registry (T-4814, уровень 4): подтверждённые лимиты
# из документации провайдера. Сейчас пуст (честный unknown) — заполняется
# ТОЛЬКО при появлении верифицированного внешнего источника, не hardcode.
VERIFIED_PROMPT_LIMIT_REGISTRY: dict[str, tuple[int, str]] = {}


def _lookup_verified_registry(provider: str, model: str
                              ) -> ImageModelCapabilities | None:
    if not VERIFIED_PROMPT_LIMIT_REGISTRY:
        return None
    for key in (f"{provider}|{model}".lower(), str(model or "").lower()):
        entry = VERIFIED_PROMPT_LIMIT_REGISTRY.get(key)
        if entry is not None:
            value, unit = entry
            caps = conservative_unknown()
            caps.source = SOURCE_VERIFIED_REGISTRY
            caps.prompt_limit = PromptLimit(
                value=value, unit=unit if unit in PROMPT_UNITS else UNIT_CHARS,
                source=SOURCE_VERIFIED_REGISTRY)
            return caps
    return None


def _resolve_legacy(provider: str, base_url: str, model: str, *,
                    discovery: dict | None = None,
                    endpoints: dict | None = None,
                    refresh: bool = False, route: str | None = None,
                    operation: str | None = None
                    ) -> ImageModelCapabilities:
    """OFF-контур `IMAGE_PROMPT_LIMIT_DYNAMIC_ENABLED=false` (байт-в-байт
    2.58.47): override → cache → discovery → unknown.

    ASAP 4.3 (§7.1): ручной MiniApp-override применяется поверх результата
    (высший приоритет), не меняя остальные поля."""
    caps = _resolve_legacy_base(
        provider, base_url, model, discovery=discovery, endpoints=endpoints,
        refresh=refresh, route=route)
    return _apply_manual(caps, provider, base_url, model, operation)


def _resolve_legacy_base(provider: str, base_url: str, model: str, *,
                         discovery: dict | None = None,
                         endpoints: dict | None = None,
                         refresh: bool = False, route: str | None = None
                         ) -> ImageModelCapabilities:
    key = _cache_key(provider, base_url, model, route)
    if refresh:
        _CACHE.pop(key, None)
    override_key = _override_key(provider, base_url, model)
    overrides = _override_map()
    for candidate in (override_key, _override_key("*", base_url, model),
                      _override_key(provider, "*", model),
                      _override_key(provider, base_url, "*")):
        if candidate in overrides:
            caps = _parse_override_entry(overrides[candidate])
            if caps is not None:
                _cache_put(key, caps)
                return caps
    cached = _cache_get(key)
    if cached is not None and discovery is None and endpoints is None:
        return cached
    if discovery is not None or endpoints is not None:
        caps = parse_discovery(discovery or {}, endpoints or {})
        _cache_put(key, caps)
        return caps
    caps = conservative_unknown()
    _cache_put(key, caps)
    return caps


def resolve_capabilities(provider: str, base_url: str, model: str, *,
                         discovery: dict | None = None,
                         endpoints: dict | None = None,
                         refresh: bool = False,
                         route: str | None = None,
                         operation: str | None = None
                         ) -> ImageModelCapabilities:
    """Резолв capabilities по `provider+base_url+model` (precedence §16).

    `discovery`/`endpoints` — уже полученные данные провайдера (сетевой вызов
    делает вызывающий контур). Без них — override/TTL-кеш/conservative
    `unknown`. `refresh=True` — форс-инвалидация (§17). `operation`
    (image_generate/image_edit) — для operation-specific manual override
    (§7/§7.1, T-4847).

    ASAP 4.2 Step 2c-1 (T-4814): precedence override → live model metadata →
    live route metadata → verified registry → cached runtime-discovered →
    unknown; cache key включает `route`. OFF-kill-switch → прежний контур.
    """
    provider = str(provider or "").strip()
    base_url = str(base_url or "").strip().rstrip("/")
    model = str(model or "").strip()
    if not dynamic_prompt_limit_enabled():
        return _resolve_legacy(provider, base_url, model,
                               discovery=discovery, endpoints=endpoints,
                               refresh=refresh, route=route,
                               operation=operation)
    caps = _resolve_dynamic(provider, base_url, model, discovery=discovery,
                            endpoints=endpoints, refresh=refresh, route=route)
    return _apply_manual(caps, provider, base_url, model, operation)


def _resolve_dynamic(provider: str, base_url: str, model: str, *,
                     discovery: dict | None = None,
                     endpoints: dict | None = None,
                     refresh: bool = False, route: str | None = None
                     ) -> ImageModelCapabilities:
    key = _cache_key(provider, base_url, model, route)
    override_key = _override_key(provider, base_url, model)
    if refresh:
        _CACHE.pop(key, None)

    # Уровень 1: developer override (аварийный escape hatch).
    overrides = _override_map()
    for candidate in (override_key, _override_key("*", base_url, model),
                      _override_key(provider, "*", model),
                      _override_key(provider, base_url, "*")):
        if candidate in overrides:
            caps = _parse_override_entry(overrides[candidate])
            if caps is not None:
                _cache_put(key, caps)
                return caps

    # Уровни 2/3: live model/route metadata.
    if discovery is not None or endpoints is not None:
        caps = parse_discovery(discovery or {}, endpoints or {})
        _cache_put(key, caps)
        return caps

    # Уровень 4: verified adapter/docs registry.
    registry_caps = _lookup_verified_registry(provider, model)
    if registry_caps is not None:
        _cache_put(key, registry_caps)
        return registry_caps

    # Уровень 5: verified discovery (AR-C3) → cached runtime-discovered.
    # Discovery-результат виден и sync-резолву: иначе capability-gate и
    # исполнение работали бы с консервативным unknown при живом каталоге.
    cached = _cache_get(key)
    discovered = _discovery_get(key)
    if discovered is not None:
        caps = _merge_caps(discovered, cached)
        if caps is not None and not caps.prompt_limit.known:
            learned = _LEARNED_CEILINGS.get(key)
            if learned is not None:
                value, unit = learned
                caps.prompt_limit = PromptLimit(value=value, unit=unit,
                                                source=SOURCE_RUNTIME_SAFE)
        if caps is not None:
            return caps
    if cached is not None and cached.prompt_limit.known:
        return cached

    # Уровень 5b (COVER-400): learned safe ceiling переживает TTL-кеш —
    # иначе каждый новый job после 15 минут снова шёл в unknown-limit.
    learned = _LEARNED_CEILINGS.get(key)
    if learned is not None:
        value, unit = learned
        caps = conservative_unknown()
        caps.source = SOURCE_RUNTIME_SAFE
        caps.prompt_limit = PromptLimit(value=value, unit=unit,
                                        source=SOURCE_RUNTIME_SAFE)
        _cache_put(key, caps)
        return caps

    if cached is not None:
        return cached

    # Уровень 6: conservative unknown.
    caps = conservative_unknown()
    _cache_put(key, caps)
    return caps


async def _discover_live(base_url: str, model: str, *, chat_id=None):
    """Одна live-discovery попытка провайдера (fail-open → None).

    IMG-SIM-01: ``chat_id`` — фактический чат операции; при включённой
    симуляции discovery с потерянным/чужим контекстом fail-closed (исключение
    ловится ниже → None), без реального сетевого клиента."""
    try:
        from services.media_execution import detect_adapter
        adapter = detect_adapter(base_url)
        return await adapter.discover_capabilities(model, chat_id=chat_id)
    except Exception:
        logger.warning("[image_caps] auto discovery failed — conservative "
                       "unknown | model=%s", str(model or "")[:60])
        return None


async def resolve_capabilities_auto(provider: str, base_url: str, model: str,
                                    *, refresh: bool = False,
                                    operation: str | None = None,
                                    chat_id: int | None = None
                                    ) -> ImageModelCapabilities:
    """ASAP-3.2 (T-4196, §21/Q4): discovery вызывается АВТОМАТИЧЕСКИ.

    Сетевой live-discovery (каталог NanoGPT `image-models?detailed=true` +
    endpoints — ЕДИНСТВЕННЫЕ маршруты, подтверждённые кодом, §2.2) выполняется
    здесь, а не только при переданном вызывающим готовом dict; TTL-кеш
    уважается (refresh → инвалидация). Недоступен каталог → conservative
    `unknown` (честный unknown остаётся unknown, §21). Fail-open.

    AR-C3: собственная история discovery (`_DISCOVERY_CACHE`) приоритетна.
    Консервативный `unknown`, записанный sync-резолвом, НЕ считается ответом
    каталога (раньше он глушил auto-discovery), а известный prompt-limit из
    runtime-кэша/discovery не затирается (`_merge_caps`)."""
    provider = str(provider or "").strip()
    base_url = str(base_url or "").strip().rstrip("/")
    model = str(model or "").strip()
    key = _cache_key(provider, base_url, model)
    if refresh:
        _CACHE.pop(key, None)
        _DISCOVERY_CACHE.pop(key, None)
    overrides = _override_map()
    for candidate in (_override_key(provider, base_url, model),
                      _override_key("*", base_url, model),
                      _override_key(provider, "*", model),
                      _override_key(provider, base_url, "*")):
        if candidate in overrides:
            caps = _parse_override_entry(overrides[candidate])
            if caps is not None:
                _cache_put(key, caps)
                return _apply_manual(caps, provider, base_url, model,
                                     operation)
    cached = _cache_get(key)
    if not refresh:
        discovered = _discovery_get(key)
        if discovered is not None:
            return _apply_manual(_merge_caps(discovered, cached), provider,
                                 base_url, model, operation)
        # Информативный кэш (override/runtime limit/известный edit) — ответ;
        # полностью консервативный unknown — повод реально сходить в каталог.
        if cached is not None and (
                cached.prompt_limit.known
                or cached.image_edit in (TRUE, FALSE)
                or cached.source not in (SOURCE_UNKNOWN, SOURCE_DISCOVERY)):
            return _apply_manual(cached, provider, base_url, model, operation)
    caps = await _discover_live(base_url, model, chat_id=chat_id)
    # IMG-SIM-01/IMG-SIM-ISOLATION-01 (B4): simulated discovery results
    # (fail-closed None OR synthetic success) are chat-scoped test state and
    # must never be written to the global provider cache — otherwise ordinary
    # users would later see synthetic capabilities.  A real result for an
    # ordinary user chat is cached exactly as before.
    from services import image_provider_sim as _sim
    simulated = _sim.simulated_operation(_sim.OPERATION_EDIT,
                                         chat_id=chat_id)
    if caps is None:
        caps = conservative_unknown()
        if not _sim.simulation_enabled():
            _discovery_put(key, caps)
    elif not simulated:
        _discovery_put(key, caps)
    return _apply_manual(_merge_caps(caps, cached), provider, base_url, model,
                         operation)


def cached_capabilities(provider: str, base_url: str, model: str, *,
                        operation: str | None = None
                        ) -> ImageModelCapabilities:
    """Read already-known provider capabilities without network/discovery.

    Uses the same override/TTL caches as ``resolve_capabilities`` but never
    performs provider discovery and never writes a conservative unknown into
    the cache.  A caller that only needs to report known/unknown status (e.g.
    the per-turn capability truth) can therefore expose a cached
    ``image_edit=no/yes`` without triggering an external call.
    """
    provider = str(provider or "").strip()
    base_url = str(base_url or "").strip().rstrip("/")
    model = str(model or "").strip()
    overrides = _override_map()
    for candidate in (_override_key(provider, base_url, model),
                      _override_key("*", base_url, model),
                      _override_key(provider, "*", model),
                      _override_key(provider, base_url, "*")):
        if candidate in overrides:
            caps = _parse_override_entry(overrides[candidate])
            if caps is not None:
                return _apply_manual(caps, provider, base_url, model,
                                     operation)
    key = _cache_key(provider, base_url, model)
    merged = _merge_caps(_discovery_get(key), _cache_get(key))
    caps = merged if merged is not None else conservative_unknown()
    return _apply_manual(caps, provider, base_url, model, operation)


async def resolve_capabilities_verified(provider: str, base_url: str,
                                        model: str, *, refresh: bool = False,
                                        operation: str | None = None,
                                        chat_id: int | None = None
                                        ) -> ImageModelCapabilities:
    """AR-C3: verified capabilities для capability-gate И исполнения.

    Единый контур §16/§21: sync-резолв (override/manual/TTL-кеш, без сети) →
    если он уже даёт решающий ответ (``image_edit=no``, override, либо
    ``yes`` с известным лимитом входных изображений) — он и используется.
    Иначе выполняется штатный live-discovery того же engine (TTL-кеш,
    fail-open): проверенный результат обязан дойти и до capability-проверки,
    и до edit-исполнения, а не оставаться в отдельном кэше. Сеть — только при
    отсутствии решающего ответа и не чаще TTL.

    Модельная таблица НЕ создаётся: ответ приходит из discovery-метаданных
    провайдера; недоступный каталог → честный ``unknown`` (не «умеет»).
    """
    provider = str(provider or "").strip()
    base_url = str(base_url or "").strip().rstrip("/")
    model = str(model or "").strip()
    caps = resolve_capabilities(provider, base_url, model,
                                refresh=refresh, operation=operation)
    if caps.image_edit == FALSE:
        return caps                      # подтверждённое «не умеет»
    if caps.source == SOURCE_OVERRIDE:
        return caps                      # явный developer override
    if caps.image_edit == TRUE and caps.max_input_images is not None:
        return caps                      # verified yes + verified лимит
    key = _cache_key(provider, base_url, model)
    if refresh:
        _DISCOVERY_CACHE.pop(key, None)
    discovered = _discovery_get(key)
    if discovered is None:
        discovered = await _discover_live(base_url, model, chat_id=chat_id)
        from services import image_provider_sim as _sim
        simulated = _sim.simulated_operation(_sim.OPERATION_EDIT,
                                             chat_id=chat_id)
        if discovered is None:
            discovered = conservative_unknown()
            # IMG-SIM-01 (B4): fail-closed sim discovery is chat-dependent;
            # never store its conservative unknown globally.
            if not _sim.simulation_enabled():
                _discovery_put(key, discovered)
        elif not simulated:
            # Simulated success is synthetic test metadata; ordinary chats
            # and production OFF cache real provider discovery.
            _discovery_put(key, discovered)
    auto = _apply_manual(_merge_caps(discovered, _cache_get(key)), provider,
                         base_url, model, operation)
    if auto.image_edit in (TRUE, FALSE):
        return auto                      # discovery дал решающий ответ
    return caps if caps.image_edit == TRUE else auto
