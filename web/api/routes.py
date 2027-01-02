"""Epic 85 (84.5 + дельты 84.13/84.14, T-617/T-638) — REST-эндпоинты /api/*.

Все маршруты (кроме /api/health) — за TMA-initData (get_tma_user); права —
requires_permission по 84.14.2. Коды ошибок по 84.5: 400/401/403/404/409/
422/500. Маскировка секретов (84.12.4): значение ключа категории keys без
права на КОНКРЕТНЫЙ ключ → {«configured», «last4»} — никогда в открытую.
"""
import datetime
import asyncio
import hashlib
import json
import logging
import math
import re
import threading
import time
import zoneinfo
from typing import Any, Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field

from aiogram.utils.web_app import WebAppUser

from config.settings import settings
from services import access as access_srv
from services import acl_audit
from services import bot_persona, chat_clock, chat_keys, chat_params, chat_usage, param_catalog
from services import secret_mask
from services import hot_config as hot
from services import prompt_text
from services import roles as roles_srv
from services import budget_gate
from services.access_errors import AccessStorageUnavailable as _AccessStorageUnavailable
from services.config_cache import (
    ConfigCache,
    ConfigCacheUnavailableError,
    _INFO_KEY,
)
# L3-фикс: приватный реэкспорт `_GUIDE_KEY` больше не тянется через
# config_cache — импорт напрямую из модуля-владельца.
from services.info_service import GUIDE_KEY as _GUIDE_KEY
from services.debug_config import (
    build_dump,
    is_pg_only,
    resolve_param_key,
)
from services.param_catalog import (
    CATEGORIES,
    CATEGORY_CONTENT,
    CATEGORY_KEYS,
    CATEGORY_LIMITS,
    CATEGORY_PROMPTS,
    GROUPS,
    effective_meta,
    get_by_pg_key,
    group_order,
    known_param_keys,
    known_secret_keys,
    known_sections,
    provider_ignores_temperature,
    resolve_progressive_level,
    validate_value_rule,
)
from services.permissions import (
    ACTION_IDS,
    ACTIONS_TREE,
    Permissions,
    RoleGuardError,
    guard_last_wildcard,
    requires_permission as match_permission,
    validate_permissions,
)
from web.api.avatars import chat_display_info
from web.api.deps import (
    can_edit_param,
    can_view_key_value,
    get_cache,
    get_tma_user,
    requires_global_admin,
    requires_permission,
    user_is_global_admin,
)

from web.api import prompt_access

logger = logging.getLogger(__name__)

api_router = APIRouter()


def _invalidate_provider_health(keys) -> None:
    """R10.9-4 (F5 round1014): после записи конфигурации провайдеров сбросить
    кэш health (status_service._health_cache) — иначе ``/api/status`` до 60с
    отдаёт ``ok`` на старые base_url/model/key. ``keys`` — сохранённые
    pg-ключи; сброс затрагивает только ``models.*``/``keys.*``. Ошибка
    инвалидации не должна ронять успешный save (best-effort).

    P0 25.12.2026: смена модели/адреса/ключа делает недействительным и
    снимок фактического runtime-маршрута («работает резерв» относился к
    прежней конфигурации)."""
    try:
        from services.status_service import status as _status
        _status.invalidate_health_cache(keys)
    except Exception:
        logger.warning("[api] health cache invalidation failed", exc_info=True)
    try:
        key_list = list(keys) if keys is not None else None
        if key_list is None or any(
                str(k).startswith(("models.", "keys.")) for k in key_list):
            from services import provider_routing as _routing
            _routing.reset_runtime_route_state()
    except Exception:
        logger.warning("[api] runtime route invalidation failed",
                       exc_info=True)


def _reject_secret_mask_value(key: str, value) -> None:
    """P0: маска сохранённого секрета не может быть записана как ключ."""
    if secret_mask.is_secret_mask_value(value):
        raise HTTPException(
            status_code=422,
            detail=f"{key}: маска сохранённого секрета не может быть "
                   "значением ключа — введите реальный ключ")

_RICH_TEXT_LIMIT = 32768   # лимит rich-HTML (53.3, T-447; 84.13.4)
_GUIDE_LIMIT = 65536       # F6 (10.14): лимит Markdown-гайда (spec §2.3)

_ACCESS_SECTION_TITLE = "Управление доступом"


# ── Pydantic-модели ─────────────────────────────────────────────────────────

class ConfigItemUpdate(BaseModel):
    key: str
    value: Any = None
    # F0.1 (ADR-1025-2 D-409-3): per-key optimistic-токен для глобального
    # пути (аддитивно; клиент может не присылать). Несовпадение при
    # совпадающем значении → revalidated; при отличающемся → 409 conflicting.
    updated_at: str | None = None
    # MOD-ACL-UX-01 M2 (§2.4-3): три-состояние настройки ЧАТА.
    # mode="set" (по умолчанию) — записать значение; mode="inherit" —
    # УДАЛИТЬ override этого чата (явное «наследовать глобальный дефолт»).
    # Второй store/новый endpoint не появляется: запись идёт тем же
    # `chat_params.set_chat_params`.
    mode: str | None = None


class ConfigUpdateRequest(BaseModel):
    items: list[ConfigItemUpdate]
    # Раунд 10 (F-7 §6): optimistic-метка чата при X-Chat-Id (409-протокол).
    updated_at: str | None = None
    # PVR-02/PVR-03: идемпотентность повторного POST (double click/сетевой
    # retry) по operation ID и scope. Аддитивно: клиент может не присылать —
    # тогда сохранение идёт прежним путём (тот же текст → skipped_same).
    operation_id: str | None = Field(default=None, max_length=128)


class AdminUpsert(BaseModel):
    telegram_id: int
    role_name: str


class AdminRemove(BaseModel):
    telegram_id: int


class RoleUpsert(BaseModel):
    role_name: str = Field(min_length=1, max_length=64)
    permissions: dict[str, Any] = Field(default_factory=dict)
    is_custom: bool | None = None
    # C3: optimistic-токены. create_only — «только создать» (409
    # role_exists, если роль уже есть); expected_revision — ревизия
    # текущего объекта (409 role_absent/revision_mismatch). Вместе → 422.
    expected_revision: str | None = None
    create_only: bool = False


class RoleRename(BaseModel):
    """OD15/T-1141: переименование пользовательской роли."""
    new_name: str = Field(min_length=1, max_length=64)
    # C3: ревизия СТАРОГО имени; mismatch → 409 (без слепого retry).
    expected_revision: str | None = None


class InfoUpdate(BaseModel):
    html: str


class GuideUpdate(BaseModel):
    """F6 (10.14, spec §2.3): Markdown-гайд по возможностям бота."""
    markdown: str


class ConfigChatDelete(BaseModel):
    key: str


class ChatKeyBody(BaseModel):
    key_name: str
    value: str = ""
    # F11 (10.24, ADR-1024-12 D1): опциональный scope. "auto" — без X-Chat-Id
    # и для глобального allowlist → global, иначе chat; "global" — только
    # global admin + is_global_secret; "chat" — прежний per-chat BYOK.
    scope: str = "auto"


class ChatKeyDelete(BaseModel):
    key_name: str


class ChatKeysStatus(BaseModel):
    pass


class LlmTestRequest(BaseModel):
    """Раунд 10.6 (T-1210/A4): per-block test провайдера (можно до сохранения).

    P0 25.12.2026: ``draft=True`` — проверка видимого черновика без подстановки
    сохранённых base/model и без изменения рабочей конфигурации."""
    block: str
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    draft: bool = False
    purpose: str = ""
    kind: str = ""
    provider: str = ""


class LlmModelsRequest(BaseModel):
    """P0 25.12.2026: список моделей провайдера для видимого черновика формы."""
    block: str = ""
    base_url: str = ""
    api_key: str = ""
    draft: bool = True
    provider: str = ""


class ImageTestRequest(BaseModel):
    """Раунд 10.24 (F12, ADR-1024-4 D3): тест подключения image-провайдера.

    ``prompt`` пуст → нейтральный тестовый промпт на бэкенде (R17).
    P0 25.12.2026: необязательные поля черновика проверяются без изменения
    сохранённой конфигурации."""
    prompt: str = ""
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    get_mode: bool | None = None
    draft: bool = False


class RandomTestRequest(BaseModel):
    """Проверка подключения квантового источника.

    ``key`` — черновой ключ из поля формы (только POST-body, не URL; пусто →
    проверяется сохранённый). ``provider`` — канонический id; пустое значение
    сохраняет прежний контракт ANU. ``crn`` — отдельный черновой CRN IBM
    (только POST-body). Секреты не эхо-ятся и не логируются (R17)."""
    key: str = Field(default="", max_length=512)
    provider: str = Field(default="", max_length=32)
    crn: str = Field(default="", max_length=1024)


class RandomIbmSmokeRequest(BaseModel):
    """Отдельное явное действие «Проверить получение измерений» IBM.

    ``confirm`` обязателен: это осознанное подтверждение возможного QPU job и
    расхода квоты. ``shots`` ограничивается сервисом. Секреты — только body."""
    key: str = Field(default="", max_length=512)
    crn: str = Field(default="", max_length=1024)
    shots: int = Field(default=256, ge=64, le=4096)
    confirm: bool = False



class VisionTestRequest(BaseModel):
    """MCA-19 (round 10.43, ADR-1028-19 D4/T-5103): проверка подключения
    модели распознавания изображений. ``prompt`` игнорируется (проба —
    нейтральное 1×1 PNG на бэкенде, не текст пользователя; R17).

    P0 25.12.2026: ``draft`` — проверка видимого черновика формы без
    изменения сохранённой конфигурации (base_url/model/api_type/api_key)."""
    prompt: str = ""
    base_url: str = ""
    model: str = ""
    api_type: str = ""
    api_key: str = ""
    draft: bool = False


class PersonaUpdate(BaseModel):
    """Раунд 10.14 (F2 persona-storage-core, spec §5): partial-правка персоны.

    `reset=true` → удаление per-chat override (наследование global);
    `updated_at` — optimistic-токен (409 при несовпадении)."""
    name: str | None = None
    biography: str | None = None
    system_prompt_overrides: str | None = None
    is_aware_ai: bool | None = None
    reset: bool = False
    updated_at: str | None = None


# ── helpers ─────────────────────────────────────────────────────────────────

def _coerce_value(spec, raw) -> Any:
    """Конвертация значения к типу каталога; неудача → ValueError (422).

    UR-24.4: после типа применяются правила каталога
    (`param_catalog.validate_value_rule`) — непустой не-IANA
    ``limits.chat_timezone`` отклоняется на сохранении (оба write-пути,
    global и per-chat, идут через эту функцию). QRNG P3: правила действуют
    также для json-значений (`random.fallback_order` — только id реестра,
    без дублей) и для select-строки primary (только действующие id)."""
    if raw is None:
        raise ValueError("value не может быть null")
    if spec.type == "bool":
        if isinstance(raw, bool):
            value = raw
        elif isinstance(raw, str) and raw.strip().lower() in ("true", "false"):
            value = raw.strip().lower() == "true"
        elif isinstance(raw, int) and raw in (0, 1):
            value = bool(raw)
        else:
            raise ValueError(f"ожидается bool, получено {type(raw).__name__}")
    elif spec.type == "int":
        if isinstance(raw, bool):
            raise ValueError("ожидается int, получено bool")
        if isinstance(raw, int):
            value = raw
        elif isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
            value = int(raw)
        else:
            raise ValueError(f"ожидается int, получено {type(raw).__name__}")
    elif spec.type == "float":
        if isinstance(raw, bool):
            raise ValueError("ожидается float, получено bool")
        if isinstance(raw, (int, float)):
            value = float(raw)
        elif isinstance(raw, str):
            try:
                value = float(raw.strip())
            except ValueError:
                raise ValueError(f"ожидается float, получено {type(raw).__name__}")
        else:
            raise ValueError(f"ожидается float, получено {type(raw).__name__}")
    elif spec.type == "json":
        if isinstance(raw, (dict, list, tuple)):
            value = raw
        elif isinstance(raw, str):
            try:
                value = json.loads(raw)
            except ValueError:
                value = raw
        else:
            value = raw
    else:
        value = raw if isinstance(raw, str) else str(raw)
    # UR-24.4 + QRNG P3: правила каталога поверх типа — невалидный пояс чата
    # или неизвестный id провайдера блокируются на сохранении (422).
    rule_error = validate_value_rule(spec.pg_key, value)
    if rule_error:
        raise ValueError(rule_error)
    return value


def _validate_canonical_config_value(key: str, value: Any) -> Any:
    """Per-key owner-contract validation for scoped JSON settings.

    ``shop.votes.timers`` is the only current entry: the UI writes the same
    canonical table the vote resolver reads, so invalid ranges/unknown
    actions are rejected here instead of being persisted and silently
    falling back to defaults.
    """
    if str(key) == "shop.votes.timers":
        from services import shop_votes
        try:
            return shop_votes.validate_timers_config(value)
        except shop_votes.TimerConfigError as exc:
            raise ValueError(str(exc))
    return value


def _ensure_keyvalue_object(value, *, pg_key: str = "") -> dict:
    """F2 round1022: вход KV-редактора (`widget='keyvalue'`) — ВСЕГДА объект.

    Defense-in-depth от двойного кодирования jsonb: строка JSON распаковывается
    (до 2 уровней); если объект так и не получен — пустой объект + WARNING
    (R17: логируем только ключ/форму, без значений). Остальные `json`-виджеты
    (textarea) не затронуты — helper вызывается точечно."""
    current = value
    for _ in range(2):
        if not isinstance(current, str):
            break
        try:
            current = json.loads(current)
        except (TypeError, ValueError):
            break
    if isinstance(current, dict):
        return current
    if current not in (None, ""):
        logger.warning("[api] keyvalue-значение не объект — отдаю пустой | "
                       "key=%s | shape=%s", pg_key, type(current).__name__)
    return {}


def _chat_id_or_none(x_chat_id: str | None) -> int | None:
    """X-Chat-Id: прозрачный заголовок; мусор → 422; отсутствует → None
    (ровно старое поведение — глобальный конфиг, F-7 §6)."""
    if x_chat_id is None:
        return None
    try:
        return int(x_chat_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422,
                            detail="X-Chat-Id — целое число")


def _chat_state_of(spec, chat_root: dict, key: str,
                   chat_id: int | None) -> str | None:
    """Три-состояние настройки чата для UI (`inherit`/`on`/`off`).

    Источник семантики — `chat_params.chat_state` (единственная реализация
    три-состояния); `None` для небулевых ключей и глобального запроса: у них
    нет состояния «выключено», и выдумывать его нельзя (§2.2)."""
    if chat_id is None or spec is None or spec.type != "bool":
        return None
    try:
        return chat_params.chat_state(chat_root, key)
    except Exception:      # pragma: no cover — защитная ветка
        return None


def _mask_secret(value, telegram_id: int, pg_key: str, cache: ConfigCache) -> dict:
    """84.12.4 + ФИКС 2026-09-03: ЕДИНЫЙ контракт — секреты ВСЕГДА отдаются
    как {"configured": bool, "last4": str|None}; полное значение (даже для
    admin/wildcard) в фронт НЕ отдаём — замена только через POST /api/config."""
    if not value:
        return {"configured": False, "last4": None}
    if isinstance(value, dict) and set(value) <= {"configured", "last4"}:
        return {"configured": bool(value.get("configured")),
                "last4": value.get("last4")}
    return {"configured": True, "last4": secret_mask.secret_tail(value)}


# F11 (10.24, ADR-1024-12 D1): допустимые scope безопасного эндпоинта.
_KEY_SCOPES = ("auto", "global", "chat")


def _resolve_key_scope(scope: str, chat_id: int | None, key_name: str) -> str:
    """Effective scope для `/api/config/keys/own`.

    `auto` без X-Chat-Id → global ТОЛЬКО для allowlist глобальных секретов
    (иначе chat → 422 «нужен X-Chat-Id», как раньше). Явный `chat` требует
    X-Chat-Id. Явный `global` — без X-Chat-Id (права/allowlist проверяет
    вызывающая ветка)."""
    if scope not in _KEY_SCOPES:
        raise HTTPException(status_code=422,
                            detail=f"неизвестный scope: {scope}")
    if scope == "global":
        return "global"
    if scope == "chat":
        if chat_id is None:
            raise HTTPException(status_code=422,
                                detail="scope=chat требует X-Chat-Id")
        return "chat"
    if chat_id is None and chat_keys.is_global_secret(key_name):
        return "global"
    return "chat"


async def _ctx_global_admin(cache: ConfigCache, user: WebAppUser):
    """AccessCtx для глобального пути без X-Chat-Id (F11: RBAC global-ветки)."""
    return await roles_srv.access_for(user.id, cache=cache)


# ── Health / me ─────────────────────────────────────────────────────────────

@api_router.get("/health")
async def health():
    """84.5: без auth (ngrok/мониторинг)."""
    return {"status": "ok"}


@api_router.get("/me")
async def me(request: Request, user: Annotated[WebAppUser, Depends(get_tma_user)]):
    """84.5: {telegram_id, username, first_name, last_name, photo_url,
    role_name, permissions, is_custom} (UI-полировка: + last_name/photo_url).
    Раунд 10.24 (F3, ADR-1024-13): аддитивно + `ui_flags` — доставка env-only
    kill-switch'ей во фронт без inline-скриптов (CSP). Наружу только булевы."""
    cache: ConfigCache = get_cache(request)
    role_name = cache.get_role(user.id)
    if role_name is None:
        role_name = "user"
    role = cache.roles().get(role_name)
    permissions = (role or {}).get("permissions", {})
    is_custom = bool((role or {}).get("is_custom", False))
    # F11 (10.24, ADR-1024-12; review iter2 M1): эффективный глобальный админ
    # по единому источнику `services/roles.access_for` (role_type ==
    # global_admin ИЛИ wildcard) — паритет UI с RBAC safe-эндпоинта.
    # R16: поле аддитивно, наружу только bool.
    ctx_me = await roles_srv.access_for(user.id, cache=cache)
    return {
        "telegram_id": user.id,
        "username": user.username,
        "first_name": user.first_name,
        # UI-полировка TMA: last_name/photo_url (WebAppUser-поля initData;
        # photo_url может быть None — фронт тогда берёт /api/avatar/user/*)
        "last_name": user.last_name,
        "photo_url": user.photo_url,
        "role_name": role_name,
        "permissions": permissions,
        "is_custom": is_custom,
        "is_global_admin": bool(ctx_me.is_global_admin),
        # ADR-1024-13: UI-флаги (R16-аддитивно, R17-безопасно — только bool).
        "ui_flags": {
            "TOKEN_FLOW_NODEFLOW_ENABLED":
                bool(settings.TOKEN_FLOW_NODEFLOW_ENABLED),
            # F5 (10.24, ADR-1024-9 D6): гейт карточки/вкладки «Генерация
            # изображений» в «Модулях» (default ON). OFF → карточка скрыта,
            # диплинк `#/mod_images` → `#/modules`; главный тумблер в UI
            # недостижим (возврат — env-флаг ON / git revert).
            "IMAGE_MODULE_CARD_ENABLED":
                bool(settings.IMAGE_MODULE_CARD_ENABLED),
            # F6 (10.24, ADR-1024-10 D5): гейт новой раскладки вкладки
            # «Промпты» (плоский grid без аккордеонов, табы режимов в
            # карточках, fallback-дропдаун один раз). default ON.
            "PROMPTS_UI_V2_ENABLED":
                bool(settings.PROMPTS_UI_V2_ENABLED),
            # F11 (10.24, ADR-1024-12 D6): гейт безопасного пути глобального
            # image-ключа. default ON; OFF → прежняя (сбойная) маршрутизация.
            "BYOK_IMAGE_KEY_ENABLED": bool(settings.BYOK_IMAGE_KEY_ENABLED),
            # F4 (10.24, ADR-1024-8 D5): гейт вертикальной кликабельной
            # «Живой ленты досье». default ON; OFF → горизонталь 42s,
            # строки некликабельны (10.20/ADR-1022-8 байт-в-байт).
            "DOSSIER_LIVE_FEED_ENABLED":
                bool(settings.DOSSIER_LIVE_FEED_ENABLED),
            # F10 (10.24, ADR-1024-11 D5): гейт реального data-binding
            # KV-редактора алиасов (deep-watch item + :key). default ON;
            # OFF → прежний (сломанный) watcher 'item.value'.
            "ALIASES_KEYSVALUE_RENDER_ENABLED":
                bool(settings.ALIASES_KEYSVALUE_RENDER_ENABLED),
            # F1 (10.25, ADR-1025-1 D5): гейт новой IA/app-shell. default ON;
            # OFF → прежний navbar (6 пунктов) байт-в-байт, без sidebar/
            # bottom-nav (возврат — env-флаг ON / git revert). ВРЕМЕННЫЙ
            # механизм отката (UPD §9.5), удаляется post-Epic-1.
            "IA_V2_ENABLED": bool(settings.IA_V2_ENABLED),
            # Хотфикс-6 (10.25, ADR-1025-12 D6): env-only флаги областей
            # A/B/C/D. R16-аддитивно, R17-безопасно (строки/числа/bool, без
            # секретов). Не UI-тумблеры каталога — Δ каталога = 0.
            "UI_GLASS_TIER_OVERRIDE":
                str(settings.UI_GLASS_TIER_OVERRIDE or "auto"),
            "UI_HEARTBEAT_CANVAS_ENABLED":
                bool(settings.UI_HEARTBEAT_CANVAS_ENABLED),
            "UI_HEADER_COMPACT_V2": bool(settings.UI_HEADER_COMPACT_V2),
            "UI_LENS_MAX_NODES": int(settings.UI_LENS_MAX_NODES),
            # Хотфикс-7 (10.25, ADR-1025-13 D5.3): три независимых env-only
            # отката областей layout/glass-shell/premium-heartbeat.
            # R16-аддитивно, R17-безопасно (только bool), Δ каталога = 0.
            "UI_SHELL_GLASS_V2": bool(settings.UI_SHELL_GLASS_V2),
            "UI_HEARTBEAT_PREMIUM": bool(settings.UI_HEARTBEAT_PREMIUM),
            "UI_SHELL_LAYOUT_V2": bool(settings.UI_SHELL_LAYOUT_V2),
            # Хотфикс-8 (10.25, ADR-1025-16 D5): shell v3 (§4, графитовый glass)
            # и aurora/mesh фон. R16-аддитивно, R17-safe (bool), Δ каталога = 0.
            "UI_SHELL_V3": bool(settings.UI_SHELL_V3),
            "UI_AURORA_BG_ENABLED": bool(settings.UI_AURORA_BG_ENABLED),
            # Хотфикс-9 (10.25, ADR-1025-17 D1/D4/D5/D6): flex-геометрия,
            # графитовый shell, Liquid Glass (vendored), Dark Aurora Flow.
            # R16-аддитивно, R17-safe (bool), Δ каталога = 0.
            "UI_SHELL_FLEX_V3": bool(settings.UI_SHELL_FLEX_V3),
            "UI_SHELL_GRAPHITE_V3": bool(settings.UI_SHELL_GRAPHITE_V3),
            "UI_LIQUID_GLASS_LIB": bool(settings.UI_LIQUID_GLASS_LIB),
            "UI_AURORA_FLOW_V2": bool(settings.UI_AURORA_FLOW_V2),
            # round 10.26 (ADR-1026-3 D2/T-3166): env-only kill-switch
            # полигонального фона (Canvas 2D + Delaunator 5.0.0). Default ON;
            # OFF → мягкий откат к Dark Aurora Flow. R16-аддитивно, R17-safe
            # (bool), Δ каталога = 0.
            "UI_POLYGON_BG_ENABLED": bool(settings.UI_POLYGON_BG_ENABLED),
            # F7 (10.25, ADR-1025-20 D7): env-only kill-switch per-chat
            # блок-гейтов «Общие реакции»/«Расписания» (default ON; OFF →
            # baseline + новые блок-тумблеры честно read-only).
            # R16-аддитивно, R17-safe (bool), Δ каталога = 0.
            "PERMSOC_BLOCK_GATES_ENABLED":
                bool(settings.PERMSOC_BLOCK_GATES_ENABLED),
            # F11 (10.25, ADR-1025-23 D6): env-only kill-switch композиции
            # витрины «Статус» (§12-сетка, Hero/метрики, сон, факты, счётчики).
            # Default ON; OFF → одноколоночный безопасный режим (не byte-identical
            # legacy-DOM; M-F11S-1) без редеплоя. R16-аддитивно, R17-safe (bool),
            # Δ каталога = 0.
            "UI_STATUS_GRID_V2": bool(settings.UI_STATUS_GRID_V2),
            # ASAP-3.1 (round 1028, ADR-1028-3): env-only kill-switch'и
            # разводки бюджетов и блока «Автобюджеты» (default ON; OFF →
            # прежняя структура байт-в-байт / блок не рендерится). R16-
            # аддитивно, R17-safe (bool), Δ каталога = 0.
            "UI_BUDGETS_SPLIT_ENABLED":
                bool(settings.UI_BUDGETS_SPLIT_ENABLED),
            "ANALYTICS_CONTEXT_BUDGETS_ENABLED":
                bool(settings.ANALYTICS_CONTEXT_BUDGETS_ENABLED),
        },
    }


# ── Config ──────────────────────────────────────────────────────────────────

def _module_global_state(spec, cache: ConfigCache) -> dict:
    """MOD-ACL-UX-01 M4A (design §6.2 п.2/§5): состояние оси для GLOBAL scope.

    Источник — существующий `gate_snapshot` (master `hot.get` + PRODUCT_DEFAULTS
    + env-ось) и `cache.get_updated_at` (есть ли явная глобальная строка).
    `ready`/`observed` = None: на глобальном слое эти оси не оценивались и
    показывать «Норма»/«Работает» было бы ложью (invariant И-2). `desired=None`
    (нет master-оси: «Время», chat-use «Векторной памяти») — честное «неизвестно»,
    а не «выключено».
    """
    from services import module_registry as registry
    snapshot = registry.gate_snapshot(spec.id)
    master = spec.master_param
    desired: bool | None = None
    source: str | None = None
    if master:
        desired = bool(hot.get(master, registry.PRODUCT_DEFAULTS.get(master,
                                                                   True)))
        source = ("global" if cache.get_updated_at(master) is not None
                  else "default")
    elif spec.scope_capability and spec.runtime_gate == "per_chat" \
            and spec.id != "embeddings":
        # chat-use ключ не является глобальным слоем: на GLOBAL scope его
        # значение не читается (иначе показали бы чужую ось как master).
        desired = None
    return {
        "capability": spec.id,
        "key": master,
        "domain": "gate" if spec.gate_feature else "override",
        "chat_id": None,
        "chat_state": None,
        "desired": desired,
        "source": source,
        "global_value": desired,
        "global_source": source,
        "emergency_block": not bool(snapshot.get("env_enabled", True)),
        "effective_runtime": (None if desired is None
                              else bool(snapshot.get("effective"))),
        "ready": None,
        "authorized": None,
        "observed": None,
        "observed_at": None,
        "last_activity_at": None,
        "reason_code": None,
        "pending_restart": False,
        "version": None,
        "consent": None,
        "conflict": None,
    }


async def _module_states_for_config(
    *, chat_id: int | None, chat_root: dict, ctx, cache: ConfigCache,
    user_id: int, db_overrides: dict,
) -> dict:
    """MOD-ACL-UX-01 M4A (design §6.2 п.2–4): состояния/права всех карточек.

    Единственные источники: `feature_gates.gate_state` (gate-домен
    dream/nostalgia), `chat_params.resolve_module_capability` (per_chat +
    master), `resolve_param_capability` (chat-use «Векторной памяти»),
    `gate_snapshot` (GLOBAL). `permissions` считаются ТЕМИ ЖЕ guard'ами, что и
    запись — новых ACL-функций нет. Никакого второго чтения chat_root.
    """
    from services import feature_gates as fc
    from services import module_registry as registry
    states: dict = {}
    # design §5/И-4: `checked_at` — момент ЭТОГО снимка (не «последняя
    # активность»); UI подписывает его «Проверено:».
    checked_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for mid, spec in registry.MODULE_REGISTRY.items():
        if spec.visibility == "hidden":
            continue
        state = None
        if chat_id is not None:
            if spec.gate_feature:
                state = await fc.gate_state(
                    chat_id, spec.gate_feature, root=chat_root, ctx=ctx,
                    with_readiness=True, with_observation=True)
            elif spec.id == "embeddings":
                state = await chat_params.resolve_param_capability(
                    chat_id, "flags.memory_search_enabled",
                    capability="embeddings",
                    default=registry.PRODUCT_DEFAULTS.get(
                        "flags.memory_search_enabled", True),
                    root=chat_root, with_observation=True)
            elif spec.runtime_gate == "per_chat" and spec.master_param:
                state = await chat_params.resolve_module_capability(
                    chat_id, mid, root=chat_root, with_observation=True)
        state_dict = (state.as_dict() if state is not None
                      else _module_global_state(spec, cache))
        # ── permissions: те же guard'ы, что и запись (design §6.2 п.2) ──
        can_read: bool | None
        can_edit: bool | None
        key = spec.master_param or spec.scope_capability
        if chat_id is not None:
            if spec.gate_feature:
                can_read, can_edit = fc.gate_authorization(
                    ctx, spec.gate_feature, chat_id)
            elif spec.id == "time":
                matrix = access_srv.effective_matrix(
                    "limits.chat_timezone", db_overrides.get(
                        "limits.chat_timezone"), None)
                can_read = bool(ctx is not None
                                and access_srv.can_access_chat(ctx, chat_id))
                can_edit = bool(access_srv.can_edit_param(ctx, matrix))
            elif key:
                # M1-C/F02: та же сборка матрицы, что у промпт-маршрутов
                # (`access.chat_param_matrix`) — одно правило видимости.
                matrix = access_srv.chat_param_matrix(
                    key, db_overrides, chat_root)
                can_read = bool(access_srv.can_view_param(ctx, matrix))
                can_edit = bool(access_srv.can_edit_param(ctx, matrix))
            else:
                can_read = bool(ctx is not None)
                can_edit = False
        elif spec.id == "time":
            # «Время» — чатовая policy-страница: глобального контрола нет.
            can_read = True
            can_edit = False
        elif spec.master_param:
            can_read = True          # master-ключи не секреты
            can_edit = bool(can_edit_param(cache, user_id, spec.master_param))
        else:
            can_read = True
            can_edit = False
        state_dict["can_read"] = can_read
        state_dict["can_edit"] = can_edit
        state_dict["checked_at"] = checked_at
        states[mid] = state_dict
    return states


# MODEL-ROUTING-UX-01 / MR-COMPLETE-03: the reusable text-connection registry
# and its per-connection credentials are owned by the routing endpoints only.
# The generic config surface must never return them (the secret rows would
# additionally be masked as keys, but they stay out of the surface entirely).
_INTERNAL_CONFIG_KEYS = frozenset({"models.text_connections"})
_INTERNAL_CONFIG_KEY_PREFIXES = ("keys.text_connection_",)


def _is_internal_config_key(key: str) -> bool:
    return (key in _INTERNAL_CONFIG_KEYS
            or key.startswith(_INTERNAL_CONFIG_KEY_PREFIXES))


@api_router.get("/config")
async def get_config(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """84.5: любая роль; секреты маскируются (84.12.4 + 2026-09-03: всегда
    {configured,last4}). Плюс title/type из param_catalog — фронту для
    рендера форм (84.7). 84.24 (02.09.2026): groups[] + group/description
    в items; сортировка (category, group.order, title_ru).
    Раунд 10 (F-7 §6): X-Chat-Id → слой чата: per-param фильтры
    (can_view_param: hidden_from_local/min-роль view; keys-секция для
    локального админа — полностью исключается), значения = chat_params
    (overrides) → глобал → дефолт; 403 «нет доступа к чату»."""
    cache: ConfigCache = get_cache(request)
    chat_id = _chat_id_or_none(x_chat_id)
    ctx = None
    chat_root: dict = {}
    db_overrides: dict = {}
    try:
        db_overrides = await access_srv.db_override_map(cache.pg)
    except Exception:
        db_overrides = {}
    if chat_id is not None:
        ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
        if not access_srv.can_access_chat(ctx, chat_id):
            raise HTTPException(status_code=403, detail="нет доступа к чату")
        chat_root = await chat_params.get_all_chat_params(chat_id)
    else:
        # F-7 §1.2-2: глобальный путь тоже требует роль-контекст — иначе
        # секрет-ключи (в т.ч. {configured,last4} global key) были видны
        # любой TMA-роли (фикс S1).
        ctx = await roles_srv.access_for(user.id, cache=cache)
    # MAC-S10-13 AC11 (26.11.2026): у глобального пути нет чатовых перекрытий,
    # поэтому ресурсная матрица ключей ТЕКСТА промпта — дефолт ⊕ DB-override
    # (`prompt_access.global_resources.visible`). Тот же актор в чате решается
    # `ChatResources` из `chat_resources(...)`; правило одно, scope разный.
    global_access = (prompt_access.global_resources(ctx, db_overrides)
                     if chat_id is None and ctx is not None else None)
    # FCT-906: metadata must use the same effective chat/global master state as
    # the factcheck runtime, not the static catalog fallback.
    budget_state = await budget_gate.resolve_budgets(chat_id)
    items = []
    # QRNG P3/F1 (arch D4): глобальные ключи селектора источника не
    # показываются чатовому non-admin (см. фильтр в chat-scope ниже).
    from services import mca_random_source as _random_source
    for key, value in sorted(cache.get_all().items()):
        if _is_internal_config_key(key):
            # MR-COMPLETE-03: routing-only registry/credentials never leak
            # through the generic config surface.
            continue
        spec = get_by_pg_key(key)
        # F2 (10.23, ADR-1023-2): внутренние ключи (hidden) — вне UI-каталога
        # (остаются в реестре/правах; значения/миграции не затрагиваются).
        if spec is not None and spec.hidden:
            continue
        category = spec.category if spec else key.split(".")[0]
        secret = bool(spec.secret) if spec else category == CATEGORY_KEYS
        if chat_id is not None and ctx is not None:
            # F-7 §6: фильтр видимости per-chat (hidden/min-роль view);
            # keys-секция: локальному админу — полностью исключается
            if secret and not ctx.is_global_admin:
                continue
            # QRNG P3/F1 (arch D4): селектор источника — глобальная настройка
            # (global_only). Чатовому non-admin её не видно; global admin
            # видит как раньше. Запись в chat-scope уже отбивается 422.
            if (not ctx.is_global_admin
                    and key in _random_source.SELECTOR_SETTING_KEYS):
                continue
            matrix = access_srv.chat_param_matrix(key, db_overrides, chat_root)
            if not access_srv.can_view_param(ctx, matrix):
                continue
        elif ctx is not None:
            # ФИКС S1 (F-7 §1.2-2/§3.1): на ГЛОБАЛЬНОМ пути ключи-секреты
            # отдаются только глобальному админу; local/moderator/user не
            # видят глобальный ключ НИ в каком виде (в т.ч. без last4).
            if secret and not ctx.is_global_admin:
                continue
            # MAC-S10-13 AC11 (26.11.2026, SELF-DIAG postdeploy): ключи ТЕКСТА
            # промпта (`prompt_text.guarded_key`) в глобальном скоупе
            # подчиняются той же ресурсной матрице, что и в чате, — без
            # чатовых перекрытий (`global_resources.visible`). Роль без гранта
            # значения не получает и ключ в items не появляется — ровно как
            # чатовая ветка ниже. Прочие настройки НЕ сужаем: у limits/flags/
            # content/models нет права чтения текста промпта, и они остаются
            # видимы любой аутентифицированной роли (кроме секретов).
            if (global_access is not None
                    and prompt_text.guarded_key(key)
                    and not global_access.visible(key)):
                continue
        chat_source = ""
        # F3/D-3 (ревью Батча C): значение ГЛОБАЛЬНОГО слоя до наложения
        # per-chat override — нужно тумблеру «Безлимит» для OFF-ветки
        # (пишем явные дефолты вместо DELETE, сохраняя meta; не секрет).
        global_value = None
        matrix = access_srv.effective_matrix(
            key, db_overrides.get(key),
            (chat_root.get("perm_overrides") or {}).get(key)
            if chat_id is not None else None)
        if secret:
            value = _mask_secret(value, user.id, key, cache)
        elif chat_id is not None:
            global_value = value
            overrides = chat_root.get("overrides") or {}
            if key in overrides:
                is_per_chat = bool(spec.per_chat) if spec else False
                if is_per_chat:
                    value = overrides[key]
                    chat_source = "chat"
        # F2 round1022: KV-редактор получает ВСЕГДА объект (в т.ч. при
        # двойном кодировании jsonb). Другие json-виджеты не затронуты.
        if spec is not None and spec.widget == "keyvalue" and not secret:
            value = _ensure_keyvalue_object(value, pg_key=key)
            if chat_id is not None and global_value is not None:
                global_value = _ensure_keyvalue_object(global_value, pg_key=key)
        # ── UR-F (UR-22.1/UR-21.24/BGS-06.5): эффективная применимость ──
        # source — 3 честных состояния: chat (per-chat override) / global
        # (явная строка в bot_settings) / default (код-дефолт, строки нет).
        # Дискриминатор global vs default — updated_at из PG (None = строки
        # нет, значение синтетическое из каталога). UI не угадывает.
        if chat_source == "chat":
            eff_source = "chat"
        elif cache.get_updated_at(key) is not None:
            eff_source = "global"
        else:
            eff_source = "default"
        eff = effective_meta(key, budgets_enabled=budget_state.enabled)
        # UR-21.23 + SAC-S1-TEMP-KEY-ONLY (28.11.2026): честная пометка
        # «провайдер игнорирует temperature» относится ТОЛЬКО к самим
        # значениям температуры (float-ключи группы «Свобода формулировок»),
        # а не к селектору режима и НЕ к применимости личности/речи. Раньше
        # `spec.group == "limits_temperature"` помечал inactive всю группу,
        # включая `limits.chat_temperature_preset_default` (str-селектор) —
        # отсюда ложная плашка «Речь и характер — не применяется» при
        # reasoning-модели. Поддержка temperature — техническая
        # характеристика генеративного API (передача параметра), она не
        # определяет применение текстовых инструкций (SAC-S1-TEMP-INDEPENDENT).
        if (spec is not None and spec.group == "limits_temperature"
                and spec.type == "float"
                and not eff["reason_inactive"]
                and provider_ignores_temperature(_primary_model_name())):
            eff["reason_inactive"] = (
                "Текущая модель ответов относится к reasoning-семейству: "
                "провайдер принимает, но игнорирует temperature — значение "
                "влияет только на подбор слов и не отключает инструкции "
                "личности и речи.")
            eff["status"] = "inactive"
        items.append({"key": key, "value": value, "category": category,
                      "secret": secret,
                      "chat_source": chat_source,
                      "global_value": global_value,
                      # UR-22.1: эффективное значение + источник + мета.
                      "effective_value": value,
                      "source": eff_source,
                      "eff": eff,
                      "title": spec.title_ru if spec else key,
                      "type": spec.type if spec else "str",
                      # F7: updated_at из PG; in-memory/деградация — null
                      "updated_at": cache.get_updated_at(key),
                      # 84.24: группа и простое описание (для ключей без
                      # spec — пустые; фронт складывает в «Прочее»)
                      "group": spec.group if spec else "",
                      "permsoc_owner": (spec.permsoc_owner
                                        if spec else ""),
                      "description": spec.description if spec else "",
                      # Эпик 04.09.2026 (3.1/FR-28): виджет рендера (""
                      # дефолт | "keyvalue" — KV-редактор пар)
                      "widget": spec.widget if spec else "",
                      # Раунд 10.4 (B-7/8): опции/подписи select-виджета
                      # (None для не-select — фронт рендерит пустой список
                      # только при widget=="select")
                      "select_options": list(spec.select_options)
                      if (spec and spec.widget == "select") else None,
                      "select_labels": list(spec.select_labels)
                      if (spec and spec.widget == "select") else None,
                      # Раунд 10 (F-7 §4.4/F-11 §4.1): per-chat-граница и
                      # уровень прогрессивного раскрытия (без значений)
                      "per_chat": bool(spec.per_chat) if spec else False,
                      "progressive_level":
                          resolve_progressive_level(spec) if spec else "basic",
                      # F8 (10.23, ADR-1023-8 D3): стадия System 2
                      # (synthesizer/verbalizer/mode/None) — UI-секции карточек
                      # «Промпты»; None у прочих ключей.
                      "stage": spec.stage if spec else None,
                      # Ре-дизайн 10.2, BUG-6 (spec §3.2): флаги-роли —
                      # новая форма (view_roles/edit_roles) для роль-пикера TMA
                      "view_roles": list(matrix.get("view_roles") or []),
                      "edit_roles": list(matrix.get("edit_roles") or []),
                      "chat_updated_at": chat_root.get("meta", {}).get(
                          "updated_at") if chat_id is not None else None,
                      # MOD-ACL-UX-01 M2 (§2.4-3): три-состояние настройки
                      # ЧАТА для ключа — inherit (записи нет) | on | off.
                      # Для небулевых параметров tri_state=None: у них нет
                      # «выключено», есть только «задано/наследуется».
                      "chat_state": _chat_state_of(spec, chat_root, key,
                                                   chat_id)})
    # 84.24.3: сортировка (category, group.order, title_ru)
    items.sort(key=lambda it: (it["category"], group_order(it["group"]),
                               it["title"]))
    # 84.24.3: метаданные групп для категорий, присутствующих в items
    present = {it["category"] for it in items}
    groups = [
        {"id": g.id, "category": g.category, "title": g.title_ru,
         "description": g.description, "order": g.order}
        for g in GROUPS if g.category in present
    ]
    groups.sort(key=lambda g: g["order"])
    out = {"items": items, "groups": groups}
    # ASAP 7 (F3, §3.1): аддитивный ключ реестра модулей (ModuleSpec →
    # services/module_registry.py). Frontend обогащает/дополняет MODULES
    # при наличии записи; fallback — текущий hardcoded список (Δ риска = 0).
    # MOD-ACL-UX-01 M2 §2.2: для модулей с runtime_gate="per_chat" отдаём
    # каноническое состояние ЕДИНОГО резолвера (истина по чату), иначе
    # витрина показывала бы глобальный requested/effective и расходилась с
    # фактическим поведением (E-инвентарь: ни один читатель не решает сам).
    module_states: dict = {}
    if chat_id is not None or ctx is not None:
        try:
            module_states = await _module_states_for_config(
                chat_id=chat_id, chat_root=chat_root, ctx=ctx, cache=cache,
                user_id=user.id, db_overrides=db_overrides)
        except Exception:          # pragma: no cover — fail-open
            logger.warning("[api] module states failed", exc_info=True)
            module_states = {}
    try:
        from services.module_registry import registry_for_frontend
        out["modules"] = registry_for_frontend(module_states)
    except Exception:          # pragma: no cover — fail-open (fallback JS)
        logger.warning("[api] module registry failed", exc_info=True)
        out["modules"] = []
    if chat_id is not None:
        out["chat_id"] = chat_id
        out["updated_at"] = await chat_params.get_chat_updated_at(chat_id)
        out["ctx"] = {
            "role_chat": ctx.role_chat if ctx else None,
            "is_local_admin": bool(ctx and ctx.is_local_admin),
            "is_global_admin": bool(ctx and ctx.is_global_admin),
            # F-14 (§3.2): DM-скоуп (свой ЛС) — фронт включает isDmCtx
            "is_dm": bool(ctx and ctx.is_dm_owner),
        }
    return out


@api_router.get("/model-routing")
async def get_model_routing(
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Effective text-model routing for the global Models & Connections page.

    This read-side view is independent of analytics feature switches and never
    includes provider credentials: role chains, the individual task registry
    and reference-only overrides are exposed as model/provider names only.
    """
    from services.model_slots import (collect_text_connections,
                                      collect_text_routing,
                                      collect_text_task_routing)

    from services import provider_routing as provider_routing
    return {"text_routing": collect_text_routing(),
            "text_tasks": collect_text_task_routing(),
            "connections": collect_text_connections(),
            "effective_slots": provider_routing.collect_effective_slots(),
            "runtime": provider_routing.runtime_route_snapshot()}


class TextTaskAssignmentRequest(BaseModel):
    """One task assignment: inherit, reference override or saved connection."""

    mode: str = "inherit"
    primary: str | None = None
    reserve: str | None = None
    base_url: str | None = None
    model: str | None = None
    display_name: str | None = None
    secret: str | None = None


class TextRoleResetRequest(BaseModel):
    mode: str = "inherit"
    primary: str | None = None
    reserve: str | None = None


def _routing_snapshot() -> dict:
    from services.model_slots import (collect_text_connections,
                                      collect_text_routing,
                                      collect_text_task_routing)

    from services import provider_routing as provider_routing
    return {"text_routing": collect_text_routing(),
            "text_tasks": collect_text_task_routing(),
            "connections": collect_text_connections(),
            "effective_slots": provider_routing.collect_effective_slots(),
            "runtime": provider_routing.runtime_route_snapshot()}


async def _write_routing_entries(cache: ConfigCache, entries: list) -> None:
    if not entries:
        raise HTTPException(status_code=422, detail="нет изменений")
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    keys = [entry["key"] for entry in entries]
    try:
        await cache.set_many([
            (entry["key"], entry["value"], entry["category"])
            for entry in entries
        ])
    except Exception as exc:      # ConfigCacheUnavailableError и прочее
        raise HTTPException(
            status_code=503,
            detail="не удалось сохранить назначение модели") from exc
    _invalidate_provider_health(keys)


@api_router.put("/model-routing/tasks/{task_id}")
async def put_model_routing_task(
    task_id: str,
    payload: TextTaskAssignmentRequest,
    request: Request,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Save/reset one individual text-task assignment (global admin only).

    Reference overrides point at already complete connections; saved
    specialized connections (L1, Summary, workers) are edited in place. The
    endpoint is the single writer of the task registry, so there is no second
    configuration source and no raw JSON editing.
    """
    from services.model_slots import plan_text_task_assignment

    cache: ConfigCache = get_cache(request)
    try:
        entries = plan_text_task_assignment(task_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    await _write_routing_entries(cache, entries)
    return _routing_snapshot()


@api_router.put("/model-routing/roles/{role_id}")
async def put_model_routing_role(
    role_id: str,
    payload: TextRoleResetRequest,
    request: Request,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Reset a shared group or assign reusable connections to it.

    ``mode="inherit"`` resets the Service group (and drops any connection
    assignment); ``mode="own"`` accepts ``connection:<id>`` primary/reserve
    references in the same single assignment store as per-task overrides.
    """
    from services.model_slots import (plan_text_role_assignment,
                                      plan_text_role_reset)

    cache: ConfigCache = get_cache(request)
    mode = str(payload.mode or "").strip().lower()
    try:
        if mode == "inherit":
            entries = plan_text_role_reset(role_id)
        elif mode == "own":
            entries = plan_text_role_assignment(role_id, payload.model_dump())
        else:
            raise ValueError(
                "режим должен быть «inherit» или «own»")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    await _write_routing_entries(cache, entries)
    return _routing_snapshot()


class TextConnectionCreateRequest(BaseModel):
    """One reusable text connection; the key is never returned."""

    name: str
    base_url: str
    model: str
    api_key: str | None = None
    purpose: str | None = None
    provider: str | None = None


class TextConnectionUpdateRequest(BaseModel):
    """Partial connection update; empty/absent ``api_key`` keeps the stored key."""

    name: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    purpose: str | None = None
    provider: str | None = None
    revoke_api_key: bool = False


@api_router.post("/model-routing/connections", status_code=201)
async def post_model_routing_connection(
    payload: TextConnectionCreateRequest,
    request: Request,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Create an arbitrary reusable text connection (global admin only).

    Only non-secret metadata goes to ``models.text_connections``; the key is
    written through the existing protected ``keys.*`` setting category. The
    response is the credential-free connection view.
    """
    from services.model_slots import plan_connection_create

    cache: ConfigCache = get_cache(request)
    try:
        entries, view = plan_connection_create(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    await _write_routing_entries(cache, entries)
    return view


@api_router.put("/model-routing/connections/{connection_id}")
async def put_model_routing_connection(
    connection_id: str,
    payload: TextConnectionUpdateRequest,
    request: Request,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Update one connection; an empty/absent key keeps the stored credential."""
    from services.model_slots import (ConnectionNotFound,
                                      plan_connection_update)

    cache: ConfigCache = get_cache(request)
    try:
        entries, view = plan_connection_update(connection_id,
                                               payload.model_dump())
    except ConnectionNotFound:
        raise HTTPException(status_code=404, detail="подключение не найдено")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if entries:
        await _write_routing_entries(cache, entries)
    return view


@api_router.delete("/model-routing/connections/{connection_id}")
async def delete_model_routing_connection(
    connection_id: str,
    request: Request,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Delete a connection and clear every assignment that referenced it.

    Affected tasks become inherited; their ids are reported so the UI can
    refresh truthfully. The credential row is cleared with the metadata.
    """
    from services.model_slots import (ConnectionNotFound,
                                      plan_connection_delete)

    cache: ConfigCache = get_cache(request)
    try:
        entries, affected_tasks, affected_roles, deleted = \
            plan_connection_delete(connection_id)
    except ConnectionNotFound:
        raise HTTPException(status_code=404, detail="подключение не найдено")
    await _write_routing_entries(cache, entries)
    snapshot = _routing_snapshot()
    snapshot["deleted"] = deleted
    snapshot["affected_tasks"] = affected_tasks
    snapshot["affected_roles"] = affected_roles
    return snapshot


async def _write_chat_overrides_with_retry(
    chat_id: int,
    new_overrides: dict,
    meta: dict,
    cache: ConfigCache,
    *,
    expected_updated_at: str | None,
    removed: frozenset[str] | set[str] = frozenset(),
    recheck=None,
    explicit_keys: set[str] | frozenset[str] | None = None,
) -> dict:
    """P0 admin-toggle-save (28.10.2026): запись per-chat overrides с ОДНИМ
    ограниченным ретраем на ``ChatParamsConflict``.

    Root cause бага «Сохранено 0 из 1; не сохранено: тумблер конфига»
    (прод 2.58.139; исторический пример — снятая вкладка «Умный кэш»):
    optimistic-токен UI
    (``configChatUpdatedAt``) систематически устаревает — chat_params пишут
    и другие потоки (гейты модулей, speech/persona правки, вторая вкладка
    TMA на другом устройстве), а ``set_gates_opt_in`` сдвигает
    ``chat_profiles.updated_at`` вообще без NOTIFY (исправлено там же).
    Strict-409 превращал ЛЮБУЮ конкурентную мета-запись в полный провал
    сохранения тумблера; recovery в UI сравнивал значения и оставлял
    черновик dirty → повторное «Сохранить изменения» ловило 409 снова
    (токен мог быть отдан снова устаревшим из ``ChatParamsCache`` TTL 120 с).

    Семантика ретрая: перечитываем СВЕЖИЙ root (напрямую PG, мимо кэша) и
    мержим патч ПОВЕРХ него — чужие ключи не теряются (база merge свежая);
    last-writer-wins только на пересекающихся ключах (приемлемо для
    админ-UI владельца в 1-2 чатах). Первая попытка сохраняет честный
    optimistic-протокол (включая идемпотентный short-circuit D-409-1).
    Права/типизация проверены до записи; C3 добавляет обязательный
    ``recheck`` перед recovery/повторной записью (S4-176/S10-17): отзыв
    прав между первым конфликтом и retry не должен приводить к записи.
    Профиль чата отсутствует (current_updated_at=None; join-событие
    потеряно) → ensure дефолтного профиля, как DM-ветка F-14 выше.

    ``removed`` (MOD-ACL-UX-01 M2 §2.4-3): ключи, снятые явным INHERIT.
    Merge поверх свежего root обязан ИХ УДАЛИТЬ: иначе при устаревшем токене
    снятый override молча возвращался из свежих данных, и «наследовать»
    переставало работать ровно в конкурентном случае."""
    try:
        return await chat_params.set_chat_params(
            chat_id, {"overrides": new_overrides, "meta": meta},
            changed_by=meta.get("updated_by"), pg=cache.pg,
            expected_updated_at=expected_updated_at, removed=removed,
            explicit_keys=explicit_keys)
    except chat_params.ChatParamsConflict as exc:
        # C3 (S4-176/S10-17): recheck ПЕРЕД ветками recovery/повторной
        # записи — права могли отозвать между конфликтом и retry.
        if recheck is not None:
            await recheck()
        if getattr(exc, "current_updated_at", None) is None:
            await chat_params.ensure_scope_profile(chat_id, dm=False,
                                                   pg=cache.pg)
            if recheck is not None:
                await recheck()
            return await chat_params.set_chat_params(
                chat_id, {"overrides": new_overrides, "meta": meta},
                changed_by=meta.get("updated_by"), pg=cache.pg,
                expected_updated_at=None, removed=removed,
                explicit_keys=explicit_keys)
        fresh_root = await chat_params.get_all_chat_params(chat_id,
                                                           pg=cache.pg)
        fresh_overrides = dict(fresh_root.get("overrides") or {})
        fresh_overrides.update(new_overrides)
        for key in removed:
            fresh_overrides.pop(key, None)
        fresh_meta = dict(fresh_root.get("meta") or {})
        fresh_meta["updated_by"] = meta.get("updated_by")
        # C3: свежий root прочитан — повторная проверка прав ДО второй
        # записи (используются те же strict-функции; не второй резолвер).
        if recheck is not None:
            await recheck()
        return await chat_params.set_chat_params(
            chat_id, {"overrides": fresh_overrides, "meta": fresh_meta},
            changed_by=meta.get("updated_by"), pg=cache.pg,
            expected_updated_at=None, explicit_keys=explicit_keys)


@api_router.post("/config")
async def post_config(
    request: Request,
    payload: ConfigUpdateRequest,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """84.5: право — на КАЖДЫЙ ключ (param./key.<категория>.<ключ> покрывается
    секцией категории / конкретным правом; пустая роль → 403 на каждый ключ).

    Раунд 10 (F-7 §6): X-Chat-Id → запись в chat_params (атомарная, в ОДНУ
    операцию set_chat_params с полной валидацией ДО записи): keys.* → 422
    (это путь chat_keys, не сюда); per_chat=False → 422 «ключ нельзя
    переносить на уровень чата»; per-param min-роли (can_edit_param по
    матрице чата: local admin/moderator — per-параметры, global admin —
    всё); optimistic 409; hidden_from_local запись локальным → 403."""
    cache: ConfigCache = get_cache(request)
    if not payload.items:
        raise HTTPException(status_code=422, detail="items пуст")
    chat_id = _chat_id_or_none(x_chat_id)
    if chat_id is None:
        # §2.4-3: «наследовать» есть только у ЧАТА (снять override). У
        # глобального слоя нет родителя — отказ, а не запись null.
        # Исключение — явный сброс глобальных QRNG-селекторов к заводскому
        # значению (удаление строки bot_settings) через тот же POST.
        for item in payload.items:
            if (item.mode or "set").strip().lower() == "inherit" \
                    and item.key not in _GLOBAL_RANDOM_RESET_KEYS:
                raise HTTPException(
                    status_code=422,
                    detail=f"{item.key}: «наследовать» доступно только для "
                           "настроек чата (X-Chat-Id)")
        return await _post_config_global(request, payload, user)
    ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    if not access_srv.can_access_chat(ctx, chat_id):
        raise HTTPException(status_code=403, detail="нет доступа к чату")
    if not cache.pg_available:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    # F-14 (§3.1): первый write в DM-скоупе — ленивое создание профиля
    # (иначе set_chat_params даст мусорный 409 «профиля нет»).
    if ctx.is_dm_owner:
        await chat_params.ensure_scope_profile(chat_id, dm=True, pg=cache.pg)
    try:
        db_overrides = await access_srv.db_override_map(cache.pg)
    except Exception:
        db_overrides = {}
    root = await chat_params.get_all_chat_params(chat_id)
    # F20 (раунд 10.24, ADR-1024-21 D1/D2): два НЕЗАВИСИМЫХ namespace.
    #   perm_overrides  — матрица прав (chat-скоуп view/edit ролей ключа);
    #                     в POST используется ТОЛЬКО для effective_matrix ниже.
    #   value_overrides — ЗНАЧЕНИЯ per-chat (root["overrides"]) — база merge.
    # Смешение этих пространств и было багом: одиночный save затирал значения.
    perm_overrides = dict(root.get("perm_overrides") or {})
    patch_overrides = {}
    inherit_keys: set[str] = set()
    for item in payload.items:
        mode = (item.mode or "set").strip().lower()
        if mode not in ("set", "inherit"):
            raise HTTPException(
                status_code=422,
                detail=f"{item.key}: неизвестный режим записи: {item.mode!r}")
        spec = get_by_pg_key(item.key)
        if spec is not None and spec.hidden:
            # ASAP-3.2 (§102/§124): скрытые ключи (например
            # `prompts.summary_cover_style_id` — выбор стиля) не вводятся
            # руками; один user-facing источник правды — соответствующий
            # модуль (Summary → Стили обложки / POST /api/cover/select).
            raise HTTPException(
                status_code=422,
                detail=f"{item.key}: значение задаётся в соответствующем "
                       "разделе Mini App, а не вручную")
        if spec is None or spec.category is None:
            raise HTTPException(status_code=422,
                                detail=f"неизвестный ключ: {item.key}")
        if spec.category == CATEGORY_KEYS:
            raise HTTPException(
                status_code=422,
                detail=f"{item.key}: ключ-секрет задаётся через "
                       "/api/config/keys/own (BYOK-путь)")
        if not spec.per_chat:
            raise HTTPException(
                status_code=422,
                detail=f"{item.key}: ключ нельзя переносить на уровень чата")
        matrix = access_srv.effective_matrix(
            item.key, db_overrides.get(item.key),
            perm_overrides.get(item.key))
        if not access_srv.can_edit_param(ctx, matrix):
            raise HTTPException(status_code=403,
                                detail=f"нет права на {item.key}")
        if mode == "inherit":
            # §2.4-3/§2.5: снятие override — только значение настройки;
            # тексты промптов живут в журнале ревизий и «наследование» для
            # них не определено (честный отказ вместо тихой подмены).
            if _prompt_block_for_key(item.key) is not None:
                raise HTTPException(
                    status_code=422,
                    detail=f"{item.key}: для промптов «наследовать» не "
                           "поддерживается — выберите версию/значение")
            inherit_keys.add(item.key)
            patch_overrides.pop(item.key, None)
            continue
        try:
            value = _coerce_value(spec, item.value)
            value = _validate_canonical_config_value(item.key, value)
        except ValueError as exc:
            raise HTTPException(status_code=422,
                                detail=f"{item.key}: {exc}")
        if spec.secret or spec.category == CATEGORY_KEYS:
            _reject_secret_mask_value(item.key, value)
        # Раунд 10.4 (B-9): select-виджет — значение из набора опций
        if spec.widget == "select" and spec.select_options                 and value not in spec.select_options:
            raise HTTPException(
                status_code=422,
                detail=f"{item.key}: недопустимая опция: {value!r}")
        if spec.type == "str" and spec.category in (CATEGORY_PROMPTS,
                                                    CATEGORY_CONTENT):
            if not isinstance(value, str) or not value.strip():
                raise HTTPException(
                    status_code=422,
                    detail=f"{item.key}: промпт не может быть пустым")
        _meme_template_guard(item.key, value)
        patch_overrides[item.key] = value
    if not patch_overrides and not inherit_keys:
        raise HTTPException(status_code=422, detail="items пуст")
    prompt_items: list = []
    settings_overrides: dict = {}
    for key, value in patch_overrides.items():
        spec_block = _prompt_block_for_key(key)
        if spec_block is None:
            settings_overrides[key] = value
        else:
            prompt_items.append(prompt_policy.PromptWriteItem(
                block_id=spec_block.block_id, text=str(value),
                expected_updated_at=payload.updated_at))

    async def _recheck_config_chat_rights() -> None:
        """C3 (S4-176/S10-17): свежая проверка права на КАЖДЫЙ ключ перед
        recovery/повторной записью. Те же функции, что в начале запроса
        (strict access_for + strict snapshot + effective_matrix +
        can_edit_param); отказ → 403 без записи, PG/кэш down → 503."""
        try:
            fresh_ctx = await roles_srv.access_for(
                user.id, chat_id, cache=cache, strict=True)
        except _AccessStorageUnavailable:
            raise HTTPException(
                status_code=503,
                detail={"code": "access_storage_unavailable",
                        "message": "права не перечитаны перед повторной "
                                   "записью: PostgreSQL/кэш недоступен"})
        if not access_srv.can_access_chat(fresh_ctx, chat_id):
            raise HTTPException(
                status_code=403,
                detail={"code": "denied",
                        "keys": sorted(set(settings_overrides)
                                       | set(inherit_keys)),
                        "message": "доступ к чату отозван"})
        try:
            fresh_db = await access_srv.param_permissions_snapshot(cache.pg)
            fresh_root, _updated, _present = \
                await chat_params.read_chat_params_strict(chat_id,
                                                          pg=cache.pg)
        except _AccessStorageUnavailable:
            raise HTTPException(
                status_code=503,
                detail={"code": "access_storage_unavailable",
                        "message": "права не перечитаны перед повторной "
                                   "записью: PostgreSQL/кэш недоступен"})
        fresh_perm_overrides = dict(fresh_root.get("perm_overrides") or {})
        denied: list[str] = []
        # C3-R1-B01: effective_matrix должен считаться по RAW-значению (как
        # request-time db_override_map), а не по нормализованному
        # snapshot.value: partial legacy/new-form override наследует
        # отсутствующие поля (edit_roles) из дефолта.
        # C3-R1-N01: inherit-ключи тоже требуют права редактирования.
        for check_key in sorted(set(settings_overrides) | set(inherit_keys)):
            entry = fresh_db.get(check_key)
            matrix = access_srv.effective_matrix(
                check_key, (entry or {}).get("raw_value"),
                fresh_perm_overrides.get(check_key))
            if not access_srv.can_edit_param(fresh_ctx, matrix):
                denied.append(check_key)
        if denied:
            raise HTTPException(
                status_code=403,
                detail={"code": "denied", "keys": sorted(denied),
                        "message": "права изменены во время сохранения"})
    new_root = None
    prompt_result: dict = {}
    noop_inherit = False
    if prompt_items:
        # §3.5: промпты — ПЕРВЫМИ и одной транзакцией (CAS-токен — тот же
        # payload.updated_at); только после них пишутся прочие настройки
        # чата. Обратный порядок запрещён.
        prompt_result = await _write_prompt_items(
            cache, prompt_items, scope="chat", chat_id=chat_id, actor=user.id,
            pg=cache.pg, reason="owner_edit",
            operation_id=getattr(payload, "operation_id", None))
    if settings_overrides or inherit_keys:
        try:
            # Полный набор overrides читается ПОСЛЕ записи промптов: иначе
            # повторная запись namespace вернула бы прежние промптные байты.
            fresh = await chat_params.get_all_chat_params(chat_id, pg=cache.pg)
            new_overrides = dict((fresh or {}).get("overrides") or {})
            base_overrides = dict(new_overrides)
            new_overrides.update(settings_overrides)
            for key in sorted(inherit_keys):
                new_overrides.pop(key, None)
            meta = dict((fresh or {}).get("meta") or {})
            meta["updated_by"] = user.id
            if not settings_overrides and new_overrides == base_overrides:
                # Идемпотентность (§2.4-3): запись уже отсутствует — не
                # двигаем optimistic-токен, не пишем историю и NOTIFY. Только
                # чистый INHERIT: явная установка значения идёт прежним путём
                # (иначе «сохранить то же значение» перестало бы обновлять
                # updated_at/кэш — механика hot-config, §2.4-6). Метку
                # возвращаем ниже — текущую, без сдвига.
                noop_inherit = True
            else:
                new_root = await _write_chat_overrides_with_retry(
                    chat_id, new_overrides, meta, cache,
                    expected_updated_at=(None if prompt_items
                                         else payload.updated_at),
                    removed=inherit_keys,
                    explicit_keys=(set(settings_overrides) | set(inherit_keys)),
                    recheck=(
                        _recheck_config_chat_rights
                        if (settings_overrides or inherit_keys) else None))
                updated_at_out = None
        except chat_params.ChatParamsConflict as exc:
            if prompt_items:
                # §3.5: второй этап упал — честный частичный отчёт.
                logger.warning("[api] config chat: промпты сохранены, "
                               "остальные настройки отклонены | chat=%s",
                               chat_id)
                raise HTTPException(
                    status_code=503,
                    detail={"code": "partial_save",
                            "message": "Промпты сохранены, остальные настройки "
                                       "— нет: значение изменено другим путём",
                            "applied": list(prompt_result.get("applied") or []),
                            "rejected": [{"key": key, "reason": "conflict"}
                                         for key in sorted(settings_overrides)],
                            "current_updated_at": exc.current_updated_at,
                            "prompt_snapshots":
                                list(prompt_result.get("prompt_snapshots")
                                     or [])})
            raise HTTPException(
                status_code=409,
                detail={"code": "conflict",
                        "current_updated_at": exc.current_updated_at,
                        "conflicting": getattr(exc, "conflicting", []) or [],
                        "applied": []})
    updated_at_out = (
        getattr(new_root, "updated_at", None) if new_root is not None else None)
    if not updated_at_out:
        updated_at_out = (prompt_result.get("chat_updated_at")
                          or await chat_params.get_chat_updated_at(chat_id))
    logger.info("[api] config chat updated | chat=%s | keys=%d | inherit=%d | "
                "by=%s | revalidated=%s",
                chat_id, len(patch_overrides), len(inherit_keys), user.id,
                bool(getattr(new_root, "revalidated", False) or noop_inherit))
    out_chat = {"updated": sorted(set(patch_overrides) | inherit_keys),
                "inherit": sorted(inherit_keys),
                "chat_id": chat_id,
                "revalidated": bool(getattr(new_root, "revalidated", False)
                                    or noop_inherit),
                "updated_at": updated_at_out}
    snapshots = list(prompt_result.get("prompt_snapshots") or [])
    if snapshots:
        out_chat["prompt_snapshots"] = snapshots
    skipped_same = list(prompt_result.get("skipped_same") or [])
    if skipped_same:
        out_chat["skipped_same"] = skipped_same
    return out_chat


@api_router.get("/config/params-meta")
async def get_params_meta(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Раунд 10 (F-7 §4.4): мета-каталог {pg_key: {per_chat,
    progressive_level, group, title, type, secret_mask}} — без значений
    секретов (для TMA-витрины и F-11 прогрессивного раскрытия).
    P0 round1028 (таксономия секретов): secret_mask строго по spec.secret —
    категория keys целиком секрет-категорией не является (keys_random:
    ровно одно секрет-поле, ANU-ключ; остальные параметры — обычные)."""
    items = {}
    for spec_key in sorted(param_catalog.REGISTRY):
        spec = param_catalog.REGISTRY[spec_key]
        if spec.category is None:
            continue
        # F2 (10.23, ADR-1023-2): скрытые (внутренние) ключи не отдаём в UI.
        if spec.hidden:
            continue
        items[spec.pg_key] = {
            "per_chat": bool(spec.per_chat),
            "progressive_level": resolve_progressive_level(spec),
            "group": spec.group,
            "title": spec.title_ru,
            "type": spec.type,
            "secret_mask": bool(spec.secret),
        }
    return {"items": items}


# ── UR-F (UR-24.2/UR-29.1/UR-29.2): единая поверхность «Модули → Время» ─────
# Канонический ключ limits.chat_timezone скрыт из общего каталога
# (param_catalog._UR_F_WITHOUT_RUNTIME_READER); его чтение/запись живёт
# ЗДЕСЬ: полный справочник IANA-зон, эффективное значение + источник,
# серверные часы (не браузерные), сохранение с валидацией и возвратом
# validated effective + now_local, сброс override = «наследование».

#: Канонический ключ пояса (зеркало services.chat_clock.CANON_TZ_KEY).
_CANON_TZ_PG_KEY = "limits.chat_timezone"


def _primary_model_name() -> str:
    """Имя текущей основной модели ответов (hot → settings-дефолт).

    Нужно для честной пометки UR-21.23 (провайдер игнорирует temperature).
    Fail-open: пустая строка → пометка не рисуется."""
    try:
        return str(hot.get("models.llm_model_name",
                           settings.LLM_MODEL_NAME) or "").strip()
    except Exception:      # pragma: no cover - fail-open
        return ""


@api_router.get("/config/timezones")
async def get_config_timezones(
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """UR-29.1: ПОЛНЫЙ справочник IANA-зон для редактора «Модули → Время».

    Источник — ``zoneinfo.available_timezones()`` (тот же tzdata, которым
    валидирует chat_clock/validate_value_rule); нового стора и статического
    поля каталога нет. Секретов нет — публичный справочник часовых поясов.
    Никогда не бросает: пустой список — честная деградация редактора."""
    try:
        zones = sorted(zoneinfo.available_timezones())
    except Exception:
        logger.warning("[api] zoneinfo list unavailable", exc_info=True)
        zones = []
    return {"zones": zones, "count": len(zones)}


async def _summary_schedule_state(chat_id: int | None, snap,
                                  *, now_utc: datetime.datetime | None = None
                                  ) -> dict | None:
    """UR-28.4: следующий плановый запуск саммари в ЛОКАЛЬНОМ времени чата.

    Только читает существующие точки истины: ChatClock-снапшот (один пояс
    чата), шкалу слотов планировщика и единый per-chat резолвер включённости.
    Нового пояса/настройки для саммари не создаёт; глобальный скоуп (без
    чата) честно не имеет «следующего запуска» (None).

    F-14: в ЛС (``chat_id > 0``) периодических сводок нет — тик планировщика
    пропускает такие чаты до резолвера/слотов. Поэтому для ЛС блок честно
    не содержит «следующего запуска» и помечает причину
    ``enabled_source="dm_no_periodic"``; ручной /summary при этом работает."""
    if chat_id is None:
        return None
    try:
        from services.slot_claims import next_due_utc
        from services.summary_scheduler import (
            SLOT_TIMES,
            summary_effective_enabled,
        )
    except Exception:      # pragma: no cover - импортная деградация
        logger.warning("[api] summary schedule imports failed", exc_info=True)
        return None
    labels = ["%02d:%02d" % (h, m) for h, m in SLOT_TIMES]
    schedule = {
        "available": True,
        "timezone": snap.timezone,
        "timezone_source": snap.timezone_source,
        "slots": labels,
        "next_run_utc": None,
        "next_run_local": None,
        "enabled": None,
        "enabled_source": "",
    }
    try:
        is_dm = int(chat_id) > 0
    except (TypeError, ValueError):      # pragma: no cover - нетипизированный id
        is_dm = False
    if is_dm:
        # F-14 (spec §4.2): ЛС исключены из периодических саммари в самом
        # планировщике (``SummarySchedulerService._tick``: chat_id > 0 →
        # continue). Показывать «следующий запуск» здесь — выдуманное время:
        # дата не наступает никогда. enabled=None: вопрос «включено?» к ЛС
        # не относится, честная причина — в enabled_source.
        schedule["enabled_source"] = "dm_no_periodic"
        return schedule
    try:
        moment = now_utc or datetime.datetime.now(datetime.timezone.utc)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=datetime.timezone.utc)
        moment = moment.astimezone(datetime.timezone.utc)
        try:
            enabled, enabled_source = await summary_effective_enabled(chat_id)
            schedule["enabled"] = bool(enabled)
            schedule["enabled_source"] = str(enabled_source)
        except Exception:      # честный unknown, время всё равно считаем
            logger.warning("[api] summary enabled resolver failed | chat=%s",
                           chat_id, exc_info=True)
        nxt = await next_due_utc(chat_id, SLOT_TIMES, now_utc=moment)
        if nxt is not None:
            nxt = nxt.astimezone(datetime.timezone.utc)
            schedule["next_run_utc"] = nxt.isoformat()
            try:
                local = nxt.astimezone(zoneinfo.ZoneInfo(snap.timezone))
            except (zoneinfo.ZoneInfoNotFoundError, ValueError,
                    FileNotFoundError, KeyError, OSError):
                local = nxt
            schedule["next_run_local"] = local.strftime("%d.%m.%Y %H:%M")
    except Exception:      # pragma: no cover - fail-open к честному статусу
        logger.warning("[api] summary schedule computation failed | chat=%s",
                       chat_id, exc_info=True)
        schedule["available"] = False
    return schedule


async def _build_time_state(chat_id: int | None, cache: ConfigCache,
                            *, now_utc: datetime.datetime | None = None
                            ) -> dict:
    """Рабочая сборка состояния «Времени» (GET и POST-response, UR-29.2).

    Эффективное значение + источник берёт ChatClock (каноническая цепочка
    UR-24.3), локальные часы — ZoneInfo на серверном UTC-инstant; сырое
    per-chat значение (``configured``) — chat_params overrides. Для
    глобального скоупа ``configured`` — глобальное значение из кэша.
    ``now_utc`` — инъекция мгновения (детерминированные проверки/повтор
    ответа), прод-вызовы не передают."""
    snap = await chat_clock.snapshot(chat_id, at_utc=now_utc)
    configured = None
    if chat_id is not None:
        try:
            from services.chat_params import get_chat_params_cache
            cache_chat = get_chat_params_cache()
            if cache_chat is not None:
                root = await cache_chat.get_chat_params(int(chat_id))
                raw = (dict((root or {}).get("overrides") or {})
                       .get(_CANON_TZ_PG_KEY))
                if raw is not None:
                    configured = str(raw)
        except Exception:      # pragma: no cover - fail-open
            configured = None
    else:
        try:
            raw = cache.get(_CANON_TZ_PG_KEY)
            configured = str(raw) if raw is not None else None
        except Exception:      # pragma: no cover - fail-open
            configured = None
    offset = snap.local_datetime.utcoffset()
    is_dst = False
    try:
        dst = offset.dst() if offset is not None else None
        is_dst = bool(dst and dst != datetime.timedelta(0))
    except Exception:      # pragma: no cover
        is_dst = False
    return {
        "chat_id": chat_id,
        "iana": snap.timezone,
        "source": snap.timezone_source,
        "config_version": snap.config_version,
        "configured": configured,
        "now_local": snap.local_datetime.isoformat(),
        "as_of_utc": snap.as_of_utc.isoformat(),
        "utc_offset": snap.utc_offset,
        "is_dst": is_dst,
        "weekday": snap.weekday,
        # Явная деградация (UR-24.4) видна UI как отдельный статус.
        "utc_fallback": snap.timezone_source == "utc_fallback",
        # UR-28.4: следующий плановый запуск саммари — тот же чатовый пояс,
        # без второй настройки времени; для глобального скоупа None.
        "summary_schedule": await _summary_schedule_state(
            chat_id, snap, now_utc=now_utc),
    }


async def _time_write_payload(chat_id: int | None, value: str,
                              cache: ConfigCache, actor_id: int) -> dict:
    """Записать пояс (per-chat override или глобально) и вернуть честное
    состояние ПОСЛЕ записи: validated effective timezone + now_local по
    UTC (UR-29.2). Валидация IANA — общий validate_value_rule."""
    error = validate_value_rule(_CANON_TZ_PG_KEY, value)
    if error:
        raise HTTPException(status_code=422, detail=error)
    if chat_id is None:
        if not can_edit_param(cache, actor_id, _CANON_TZ_PG_KEY):
            raise HTTPException(status_code=403,
                                detail="нет права на параметр")
        await cache.set(_CANON_TZ_PG_KEY, value, CATEGORY_LIMITS)
    else:
        root = await chat_params.get_all_chat_params(chat_id, pg=cache.pg)
        overrides = dict(root.get("overrides") or {})
        overrides[_CANON_TZ_PG_KEY] = value
        meta = dict(root.get("meta") or {})
        meta["updated_by"] = actor_id
        try:
            await chat_params.set_chat_params(
                chat_id, {"overrides": overrides, "meta": meta},
                changed_by=actor_id, pg=cache.pg)
        except chat_params.ChatParamsConflict as exc:
            raise HTTPException(
                status_code=409,
                detail={"code": "conflict",
                        "current_updated_at": exc.current_updated_at,
                        "conflicting": [], "applied": []})
    state = await _build_time_state(chat_id, cache)
    state["saved"] = value
    return state


@api_router.get("/config/time")
async def get_config_time(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
    chat_id: int | None = Query(default=None),
):
    """UR-29.1/29.2: эффективный пояс чата/глобала + источник + серверные
    часы. Скоуп — ``chat_id`` (query или X-Chat-Id); без чата — глобальный
    слой. 403 — нет доступа к чату. Никогда не вычисляет время в браузере."""
    cache: ConfigCache = get_cache(request)
    scope_chat = chat_id if chat_id is not None \
        else _chat_id_or_none(x_chat_id)
    if scope_chat is not None:
        ctx = await roles_srv.access_for(user.id, scope_chat, cache=cache)
        if not access_srv.can_access_chat(ctx, scope_chat):
            raise HTTPException(status_code=403, detail="нет доступа к чату")
    return await _build_time_state(scope_chat, cache)


class TimezoneUpdateRequest(BaseModel):
    """Тело POST /config/time: пустая строка = наследование (в per-chat
    скоупе сохраняется как явное значение "" — тождественно наследованию)."""
    timezone: str
    chat_id: int | None = None


@api_router.post("/config/time")
async def post_config_time(
    request: Request,
    payload: TimezoneUpdateRequest,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """UR-29.2: сохранить пояс и вернуть validated effective + now_local.

    Права: per-chat — как POST /api/config на ключ (доступ к чату +
    can_edit по матрице); глобально — can_edit_param. Ошибка валидации →
    422 с причиной (прежнее значение остаётся — UI не применяет черновик)."""
    cache: ConfigCache = get_cache(request)
    scope_chat = payload.chat_id if payload.chat_id is not None \
        else _chat_id_or_none(x_chat_id)
    if scope_chat is not None:
        ctx = await roles_srv.access_for(user.id, scope_chat, cache=cache)
        if not access_srv.can_access_chat(ctx, scope_chat):
            raise HTTPException(status_code=403, detail="нет доступа к чату")
        if not cache.pg_available:
            raise HTTPException(status_code=503,
                                detail="PostgreSQL недоступен (R6)")
        if chat_params.is_dm_scope(scope_chat) and not ctx.is_dm_owner:
            raise HTTPException(
                status_code=403, detail="в чужом ЛС пояс не меняется")
        try:
            db_overrides = await access_srv.db_override_map(cache.pg)
        except Exception:
            db_overrides = {}
        matrix = access_srv.effective_matrix(
            _CANON_TZ_PG_KEY, db_overrides.get(_CANON_TZ_PG_KEY), None)
        if not access_srv.can_edit_param(ctx, matrix):
            raise HTTPException(status_code=403, detail="нет права на ключ")
    value = str(payload.timezone or "")
    return await _time_write_payload(scope_chat, value, cache, user.id)


@api_router.delete("/config/time")
async def delete_config_time(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
    chat_id: int | None = Query(default=None),
):
    """«Вернуть общую настройку»: снять per-chat override пояса →
    наследование (UR-29.1). Гейт — как DELETE /api/config/chat/{key};
    404 — override нет; глобальный слой не удаляется."""
    cache: ConfigCache = get_cache(request)
    scope_chat = chat_id if chat_id is not None \
        else _chat_id_or_none(x_chat_id)
    if scope_chat is None:
        raise HTTPException(status_code=422,
                            detail="сброс возможен только для чата")
    ctx = await roles_srv.access_for(user.id, scope_chat, cache=cache)
    if chat_params.is_dm_scope(scope_chat):
        dm_allowed = bool(ctx.is_dm_owner)
    else:
        dm_allowed = bool(ctx.is_global_admin or ctx.is_local_admin)
    if not dm_allowed:
        raise HTTPException(status_code=403, detail="нет доступа к чату")
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    if ctx.is_dm_owner:
        await chat_params.ensure_scope_profile(scope_chat, dm=True,
                                               pg=cache.pg)
    root = await chat_params.get_all_chat_params(scope_chat, pg=cache.pg)
    overrides = dict(root.get("overrides") or {})
    if _CANON_TZ_PG_KEY not in overrides:
        raise HTTPException(status_code=404,
                            detail="override пояса не установлен")
    overrides.pop(_CANON_TZ_PG_KEY, None)
    meta = dict(root.get("meta") or {})
    meta["updated_by"] = user.id
    try:
        await chat_params.set_chat_params(
            scope_chat, {"overrides": overrides, "meta": meta},
            changed_by=user.id, pg=cache.pg)
    except chat_params.ChatParamsConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "conflict",
                    "current_updated_at": exc.current_updated_at,
                    "conflicting": [], "applied": []})
    state = await _build_time_state(scope_chat, cache)
    state["reset"] = True
    return state


def _alias_diagnostics_payload(report: dict, names: dict) -> dict:
    """R17-safe срез диагностики алиасов (P0 corrective 25.10.2026, F7).

    Только счётчики/слой/факт наличия имени по каждому Telegram ID; САМИ
    значения алиасов не выходят ни в API, ни в логи (R17). Источник слоя —
    единственный владелец карты (`build_alias_resolver` → `scope_report`).
    """
    by_uid = report.get("by_uid") or {}
    return {
        "scope": report.get("scope"),
        "ok": bool(report.get("ok")),
        "global": int(report.get("global") or 0),
        "chat": int(report.get("chat") or 0),
        "inherited": int(report.get("inherited") or 0),
        "merged": int(report.get("merged") or 0),
        "invalid": list(report.get("invalid_json") or []),
        # per_uid: alias_source = слой действующего имени, name_present =
        # имя реально разрешилось (не uid). Ни имён, ни сырых значений.
        "per_uid": [
            {"user_id": int(uid),
             "alias_source": str(source),
             "name_present": bool(str(names.get(str(uid)) or "").strip())}
            for uid, source in sorted(by_uid.items(),
                                      key=lambda item: int(item[0]))
        ],
    }


@api_router.get("/direct/context-diagnostics")
async def direct_context_diagnostics(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: int = Query(...),
):
    """ASAP-3 (round 1028, ADR-1028-2 D17, §34 ТЗ): read-only диагностика
    последнего ON-прогона Direct Context Composer по чату.

    Источник — process-local snapshot (`direct_context_composer.
    get_diagnostics`): только числа/коды (R17: без private raw messages).
    Существующий RBAC-слой (доступ к чату — как GET /config с X-Chat-Id).
    Δ каталога = 0. Fail-open: прогонов не было → ``available: false``."""
    cache: ConfigCache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    if not access_srv.can_access_chat(ctx, chat_id):
        raise HTTPException(status_code=403, detail="нет доступа к чату")
    from services import direct_context_composer as _asap3_composer
    data = _asap3_composer.get_diagnostics(chat_id)
    out: dict = {"chat_id": chat_id, "available": bool(data)}
    if data:
        out.update(data)
    out["metrics"] = _asap3_composer.direct_metrics_snapshot()
    # ASAP 8 v6 (D03/D04, §18C.6/§18C.7): R17-safe оси последнего L1-прогона
    # (configured vs applied temperature, credential source, execution_mode,
    # planner fallback reasons). Аддитивное поле; UI не меняется.
    try:
        from services import direct_l1 as _direct_l1
        out["l1"] = _direct_l1.get_l1_diagnostics(chat_id)
    except Exception:
        pass
    # P0 corrective 25.10.2026 (F7): R17-safe источник действующего имени по
    # каждому uid (слой + наличие имени), без значений алиасов.
    try:
        from services.summary_aliases import build_alias_resolver
        resolver = await build_alias_resolver(chat_id)
        out["aliases"] = _alias_diagnostics_payload(
            resolver.scope_report, resolver.aliases)
    except Exception:
        pass
    return out


# ── UR-F/R-ADM.5 (RLR-06 §7): диагностика ОДНОГО ответа ─────────────────────
# Единственный источник — существующие durable-события трассы хода
# (services/turn_trace.py → mca_events, trace_id = correlation_id):
#   direct_turn_context (L1 + tools + clock + llm_calls),
#   direct_turn_writer  (манифест + completion + honest checks),
#   direct_turn_delivery (ops + digest + divergence + итог).
# UR-F шаг 2 к ним добавлены ДЕТАЛИ (см. `_TURN_DETAIL_EVENTS`): снимок выбора,
# факты поиска, tool-фаза и правила стиля.
# Нового стора нет; сырых текстов чата нет (turn_trace уже шёл на digest'ы).
_TURN_STAGE_EVENTS = frozenset({
    "direct_turn_context", "direct_turn_writer", "direct_turn_delivery",
})

#: UR-F шаг 2: события-ДЕТАЛИ хода. Их строки приклеиваются к уже
#: существующей цепочке по `trace_id` и НОВЫХ цепочек не создают (иначе
#: `style_policy`/`tool_phase` без контекста фабриковали бы «ходы»).
_TURN_DETAIL_EVENTS = frozenset({
    "direct_turn_selection",     # turn_trace.EVENT_SELECTION (снимок выбора)
    "reply_search_evidence",     # direct_execution.emit_search_trace
    "tool_phase",                # turn_payload_events.STAGE_TOOL_PHASE
    "style_policy",              # style_policy: проекция снимка хода
})

#: Предел окна чтения телеметрии чата (bounded, как и раньше).
_TURN_ROW_LIMIT = 400
#: Предел оригинального текста в `include_text=1` (контракт §4).
_TURN_TEXT_MAX = 600

#: Форма кода/enum, допустимая в ответе: без пробелов, кириллицы и
#: произвольной пунктуации (кроме разделителей кодов).
_TURN_CODE_RE = re.compile(r"^[A-Za-z0-9_.:/+@()\-]{1,96}$")
#: Объявленные пространства имён стабильных id — ровно те, что реально
#: эмитит код (`direct_context_composer`/`direct_chat_service`/
#: `direct_execution`/`bot_output_ledger`). Всё остальное — не id.
_TURN_ID_NAMESPACES = frozenset({
    "msg", "tg", "row", "fact", "episode", "summary", "web", "src",
    "source", "bot_output", "bot_output_tg",
})
#: Хвост id после `namespace:` — один сегмент `[A-Za-z0-9_.-]` (до 48).
#: Два сегмента разрешены ТОЛЬКО `summary:<chat>:<level>` — единственное
#: место, где код реально эмитит составной id.
_TURN_ID_TAIL_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,48}$")
_TURN_SUMMARY_TAIL_RE = re.compile(
    r"^[A-Za-z0-9_.\-]{1,40}:[A-Za-z0-9_.\-]{1,8}$")
#: Границы чисел: за ними значение — мусор, а не факт.
_TURN_INT_MAX = 2 ** 53
#: Ссылка выдачи — только публичный http(s)-адрес объявленной длины (§3).
_TURN_URL_RE = re.compile(r"^https?://\S{4,300}$")
_TURN_URL_MAX = 300
#: Любой управляющий символ (C0, DEL и C1) в адресе — признак не-адреса.
_TURN_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_TURN_IDS_MAX = 16
_TURN_STATUS_COUNT_MAX = 16


async def mca_events_query(db, **kwargs) -> list[dict]:
    """Тонкая обёртка над существующим mca_events.query_events (REUSE)."""
    from services import mca_events as _me
    return await _me.query_events(db, **kwargs)


def _turn_json_obj(raw) -> dict:
    """Разобрать JSON-слой события (строка или готовый dict).

    Неразбираемое/пустое/битое → {} — «нет данных», а не 500: слой мог быть
    обрезан лимитом хранилища или записан старой версией кода."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}
    return {}


def _turn_usage_json(row: dict) -> dict:
    """Безопасно разобрать usage_json события (строка JSON или dict)."""
    return _turn_json_obj(row.get("usage_json"))


def _turn_source_ref(row: dict) -> dict:
    """Безопасно разобрать source_ref_json (слой `reply_search_evidence`)."""
    return _turn_json_obj(row.get("source_ref_json"))


def _turn_int(value):
    """Целое из события; всё остальное → None (неизвестно ≠ ноль).

    Точный предикат (никаких «почти целых»): bool — не число; int — только
    ``|value| ≤ 2**53``; float — только конечный, ЦЕЛЫЙ (``is_integer()``) и в
    том же диапазоне; иначе ``None``. Дробное `501.9` раньше превращалось в
    чужое значение `501` (и `include_text` читал сообщение 501 по уже
    спроецированному id) — это ложь, а не округление."""
    if isinstance(value, bool):
        return None                      # True/False — не числа
    if isinstance(value, int):
        return value if abs(value) <= _TURN_INT_MAX else None
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            return None
        if abs(value) > _TURN_INT_MAX:
            return None
        return int(value)
    return None


def _turn_code(value, limit: int = 64) -> str:
    """Код/enum/id из события: ТОЛЬКО строка объявленной формы.

    Свободный текст, число, структура и мусор отбрасываются (дефект 1):
    durable-слой мог быть засорён, а страница инспектора показывает только
    коды контракта — не произвольные строки из события."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text or len(text) > 96 or not _TURN_CODE_RE.match(text):
        return ""
    return text[:limit]


def _turn_id(value) -> str:
    """Стабильный id (`msg:1`, `tg:123`, `web:ab12`) или "".

    Требование: объявленное пространство имён + ОДИН сегмент
    `[A-Za-z0-9_.-]{1,48}` (два — только для `summary:<chat>:<level>`).
    Поэтому `web:javascript:alert` и любой URL-подобный мусор в списках id
    не появляются."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text:
        return ""
    head, sep, tail = text.partition(":")
    if not sep or head not in _TURN_ID_NAMESPACES:
        return ""
    if head == "summary":
        if not (_TURN_ID_TAIL_RE.match(tail)
                or _TURN_SUMMARY_TAIL_RE.match(tail)):
            return ""
    elif not _TURN_ID_TAIL_RE.match(tail):
        return ""
    return text[:64]


def _turn_text(value, limit: int, *, required: bool = False) -> str:
    """Свободный текст ТОЛЬКО объявленного текстового поля (алиас/заголовок).

    Единственное место, где строка события остаётся строкой: снимаются
    управляющие символы (C0/DEL/C1), переводы строк, длина ограничена."""
    if not isinstance(value, str):
        return ""
    text = _TURN_CONTROL_RE.sub(" ", value).replace("\t", " ")
    text = " ".join(text.split())
    return text[:int(limit)]


def _turn_bool(value) -> bool | None:
    """bool-поле: только настоящий bool (строка «false» — не факт)."""
    return value if isinstance(value, bool) else None


def _turn_url(value) -> str:
    """Публичный адрес выдачи: ТОЛЬКО `^https?://\\S{4,300}$` и без
    управляющих символов C0/DEL/C1 (`[\\x00-\\x1f\\x7f-\\x9f]`).

    Иначе пусто: `javascript:`/`data:`/текст чата/DEL-инъекция в поле адреса
    не отдаются никогда — ни целиком, ни «как есть»."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if len(text) > _TURN_URL_MAX or not _TURN_URL_RE.match(text):
        return ""
    if _TURN_CONTROL_RE.search(text):
        return ""
    return text


def _turn_ids(values) -> list[str]:
    """Стабильные id в исходном порядке, БЕЗ повторов.

    Только список/кортеж (строка `source_ids` — не список id, а мусор) и
    только коды: повтор положительного факта не рендерится дважды."""
    if not isinstance(values, (list, tuple)):
        return []
    out: list[str] = []
    for value in values[:_TURN_IDS_MAX]:
        text = _turn_id(value)
        if text and text not in out:
            out.append(text)
    return out or []


# ════════════════════════════════════════════════════════════════════════════
# UR-F шаг 2: ЕДИНЫЙ путь значения в ответ (схема + проекция)
# ════════════════════════════════════════════════════════════════════════════
# Причина существования этого слоя: durable-слой может быть засорён, поэтому
# ни один dict/list из события не попадает в ответ «как есть». Каждая секция
# описана схемой (явный allowlist ключей + объявленный тип значения), и ЛЮБАЯ
# новая вложенная структура обязана идти через `_turn_project` — иначе она не
# имеет права появиться в ответе.
#
# Спецификация значения:
#   "int" | "bool" | "url"
#   ("code", limit) | ("text", limit) | ("id",) | ("ids", max)
#   ("ints", max) | ("dict", {key: spec}) | ("list", spec, max)
#   ("map", key_limit, value_spec, max)
_TURN_SPEC_KINDS = frozenset({"code", "text", "id", "ids", "ints", "dict",
                              "list", "map"})


def _turn_project(spec, value):
    """Спроецировать значение по объявленной схеме. Никогда не бросает.

    Всё, что не соответствует объявленному типу, превращается в ``None``
    (объявлено, но неизвестно) — а не в подставленное значение."""
    try:
        if isinstance(spec, str):
            if spec == "int":
                return _turn_int(value)
            if spec == "bool":
                return _turn_bool(value)
            if spec == "url":
                return _turn_url(value) or None
            if spec == "status_counts":
                return _turn_status_counts(value)
            return None
        kind = spec[0]
        if kind == "code":
            return _turn_code(value, spec[1]) or None
        if kind == "text":
            return _turn_text(value, spec[1]) or None
        if kind == "id":
            return _turn_id(value) or None
        if kind == "ids":
            return _turn_ids(value)[:spec[1]] or None
        if kind == "codes":
            return _turn_codes(value, spec[1])
        if kind == "ints":
            return _turn_int_list(value, spec[1])
        if kind == "dict":
            return _turn_project_dict(spec[1], value)
        if kind == "list":
            return _turn_project_list(spec[1], value, spec[2])
        if kind == "map":
            return _turn_project_map(spec[1], spec[2], value, spec[3])
        if kind == "status_counts":
            return _turn_status_counts(value)
    except Exception:      # pragma: no cover - защитная ветка (R3)
        logger.warning("[turn-diagnostics] projection failed | kind=%r",
                       spec if isinstance(spec, str) else spec[:1],
                       exc_info=True)
    return None


def _turn_codes(values, limit: int) -> list | None:
    """Список КОДОВ (например стадии часов `l1`/`tool`/`l2`) без повторов.

    Отличается от `_turn_ids`: у стадий нет пространства имён."""
    if not isinstance(values, (list, tuple)):
        return None
    out: list = []
    for item in list(values)[:int(limit)]:
        code = _turn_code(item, 32)
        if code and code not in out:
            out.append(code)
    return out or None


def _turn_int_list(value, limit: int) -> list | None:
    """Список целых (например `delivery.tg_message_ids`), без выдуманных нулей."""
    if not isinstance(value, (list, tuple)):
        return None
    out: list = []
    for item in list(value)[:int(limit)]:
        number = _turn_int(item)
        if number is not None and number not in out:
            out.append(number)
    return out or None


def _turn_project_dict(schema: dict, value) -> dict | None:
    """Оставить ТОЛЬКО объявленные ключи, каждый — по своей схеме."""
    if not isinstance(value, dict):
        return None
    out: dict = {}
    for key, spec in schema.items():
        if key not in value:
            continue
        out[key] = _turn_project(spec, value.get(key))
    return out or None


def _turn_project_list(spec, value, limit: int) -> list | None:
    if not isinstance(value, (list, tuple)):
        return None
    out: list = []
    for item in list(value)[:int(limit)]:
        projected = _turn_project(spec, item)
        if projected is not None:
            out.append(projected)
    return out or None


def _turn_project_map(key_limit: int, spec, value, limit: int) -> dict | None:
    """Карта «код → значение» (llm_calls/revisions): ключи тоже проверяются."""
    if not isinstance(value, dict):
        return None
    out: dict = {}
    for key, item in list(value.items())[:int(limit)]:
        name = _turn_code(key, int(key_limit))
        projected = _turn_project(spec, item)
        if not name or projected is None:
            continue
        out[name] = projected
    return out or None


#: Часы хода: значения ChatClock + стадии, реально получившие TimeContext.
_TURN_CLOCK_SCHEMA = {
    "timezone": ("code", 64),
    "as_of_utc": ("code", 32),
    "timezone_source": ("code", 32),
    "config_version": ("code", 64),
    "stages": ("codes", 3),
}
#: Источник хода (UR-20.4): id/дата + два пер-ходовых алиаса (имена — текст).
#: Ключи КОНТРАКТА → ключи события (в событии они названы иначе).
_TURN_SOURCE_FIELDS = {
    "message_id": "source_message_id",
    "author_id": "source_author_id",
    "author_alias": "alias_source_author",
    "message_ts": "source_message_ts",
    "reply_to_id": "reply_to_message_id",
    "reply_to_author_id": "reply_to_author_id",
    "reply_to_ts": "reply_to_message_ts",
    "reply_to_alias": "alias_reply_parent",
}
_TURN_SOURCE_SCHEMA = {
    "message_id": "int",
    "author_id": "int",
    "author_alias": ("text", 48),
    "message_ts": "int",
    "reply_to_id": "int",
    "reply_to_author_id": "int",
    "reply_to_ts": "int",
    "reply_to_alias": ("text", 48),
}
#: Ключи контракта → ключи события для часов (`clock_*` в трассе).
_TURN_CLOCK_FIELDS = {
    "timezone": "clock_timezone",
    "as_of_utc": "clock_as_of_utc",
    "timezone_source": "clock_timezone_source",
    "config_version": "clock_config_version",
    "stages": "clock_stages",
}
_TURN_BUDGET_SCHEMA = {
    "slot": ("code", 32),
    "window": "int",
    "window_source": ("code", 32),
    "output_reserve": "int",
    "available": "int",
    "budget": "int",
    "policy_mode": ("code", 32),
    "payload_tokens": "int",
    "fallback_window": "int",
}
_TURN_COUNTS_SCHEMA = {
    "available_messages": "int",
    "included_messages": "int",
    "window_messages": "int",
}
_TURN_BLOCK_SCHEMA = {
    "kind": ("code", 32),
    "role": ("code", 16),
    "rendered": "bool",
    "skip_reason": ("code", 32),
    "source_ids": ("ids", 8),
    "first_ts": "int",
    "last_ts": "int",
    "tokens": "int",
    # VMQ-TIME-09: покрытие Writer-блока по годам источника (UTC). `None` —
    # не зафиксировано; измеренный `{}` отличим по `years_present`.
    "years": ("map", 4, "int", 8),
    "years_present": "bool",
}
_TURN_DROPPED_SCHEMA = {
    "reason_code": ("code", 40),
    "kind": ("code", 32),
    "count": "int",
}
_TURN_SELF_OUTPUT_SCHEMA = {
    "source_id": ("id",),
    "tg_message_id": "int",
    "ts": "int",
}
_TURN_PERIOD_SCHEMA = {
    "policy": ("code", 32),
    "replace_allowed": "int",
    "period_skipped": ("code", 32),
    "intent": ("dict", {
        "kind": ("code", 32),
        "years": ("ints", 8),
        "source": ("code", 32),
    }),
    "intent_source": ("code", 32),
    "pool": "int",
    "kept": "int",
    "historical_quota": "int",
    "multi_year_quota": "int",
    "dropped_subject": "int",
    "dropped_budget": "int",
    "dropped_status": "int",
    "dropped_out_of_target_year": "int",
    "dropped_unknown_year": "int",
    "pool_status": ("dict", {
        "confirmed": "int",
        "archived": "int",
        "other": "int",
    }),
    "pool_expired": "int",
    "age_policy": ("code", 32),
    "vector_leg": ("code", 32),
    "vector_rows": "int",
}
_TURN_SELECTION_SCHEMA = {
    "policy_version": ("code", 32),
    "counts": ("dict", _TURN_COUNTS_SCHEMA),
    "budget": ("dict", _TURN_BUDGET_SCHEMA),
    "blocks": ("list", ("dict", _TURN_BLOCK_SCHEMA), 16),
    "dropped": ("list", ("dict", _TURN_DROPPED_SCHEMA), 8),
    "dropped_total": "int",
    "self_outputs": ("list", ("dict", _TURN_SELF_OUTPUT_SCHEMA), 6),
    "truncated": "bool",
    "memory_period": ("dict", _TURN_PERIOD_SCHEMA),
}
#: VMQ-TIME-09: причина исключения кандидата-факта из выдачи retrieval.
#: Единственный источник значений — `memory_diagnostics._RETRIEVAL_EXCLUSION_KEYS`;
#: равенство списков защищено тестом (дрейф невозможен молча). Числа — это
#: кандидаты-факты данного вызова, не «доли» и не сообщения.
_RETRIEVAL_EXCLUSION_KEYS = ("policy_operative", "status", "expired",
                             "relevance", "budget")
#: Максимум вызовов retrieve() в ответе (bounded; UI показывает 3 + details).
_TURN_RETRIEVAL_MAX = 6
#: Окно отдельного запроса retrieval-событий выбранного хода (не 400 строк).
_TURN_RETRIEVAL_QUERY_LIMIT = 32
_TURN_RETRIEVAL_SCHEMA = {
    "ts": "int",
    "outcome": ("code", 32),
    "reason_code": ("code", 40),
    "policy": ("code", 16),
    "period": "bool",
    "years": ("map", 4, "int", 8),
    "years_present": "bool",
    "excluded": ("map", 24, "int", 8),
    "excluded_present": "bool",
}
_TURN_LINK_SCHEMA = {
    "source_id": ("id",),
    "source_url": "url",
    "source_title": ("text", 120),
    "published_at": ("code", 32),
}
_TURN_SEARCH_SCHEMA = {
    "decision": ("code", 32),
    "called": "bool",
    "status": ("code", 32),
    "skip_reason": ("code", 40),
    "evidence_class": ("code", 32),
    "required": "bool",
    "source_count": "int",
    "source_ids": ("ids", 16),
    "links": ("list", ("dict", _TURN_LINK_SCHEMA), 6),
}
_TURN_RULE_SCHEMA = {
    "rule_id": ("code", 64),
    "kind": ("code", 24),
    "status": ("code", 24),
    "reason": ("code", 48),
    "source": ("code", 24),
}
_TURN_STYLE_SCHEMA = {
    "revision": ("code", 32),
    "source": ("code", 32),
    "applied": "bool",
    "counts": "status_counts",
    "rules": ("list", ("dict", _TURN_RULE_SCHEMA), 12),
}
#: Три ЯКОРНЫХ события: контекст/Writer/доставка. Каждое вложенное поле —
#: только объявленные ключи объявленных типов (никаких сырых dict).
_TURN_CONTEXT_SCHEMA = {
    "outcome": ("code", 32),
    "ts": "int",
    "flow": ("code", 32),
    "trigger": ("code", 64),
    "l1": ("dict", {
        "action": ("code", 24),
        "response_act": ("code", 32),
        "structure": ("code", 24),
        "plan_source": ("code", 24),
        "execution_mode": ("code", 24),
        "override": ("code", 48),
        "model": ("code", 64),
        "fallback": ("code", 64),
        # UR-20.6: слот L1 (`SlotBudgetMeta.slot`: main | l1_slot). Строка
        # кода, поэтому проходит те же enum-правила; свободный текст — None.
        "slot": ("code", 24),
    }),
    "tool_rounds": "int",
    "tool_degraded": "bool",
    "tool_reason": ("code", 40),
    "tools": ("list", ("dict", {
        "tool": ("code", 40),
        "round": "int",
        "status": ("code", 32),
        "error": ("code", 40),
        "out_chars": "int",
        "truncated": "bool",
        "attempt": "int",
        "refs": "int",
    }), 12),
    "coverage": ("dict", {
        "sources": "int",
        "delivered": "int",
        "capacity_chars": "int",
        "delivered_chars": "int",
        "limits": "int",
        "required_claims": "int",
        "evidence_class": ("code", 32),
        "required": "bool",
    }),
    "llm_calls": ("map", 32, "int", 12),
    "idempotency_key": ("code", 96),
    "stop_reason": ("code", 64),
}
_TURN_WRITER_SCHEMA = {
    "outcome": ("code", 32),
    "ts": "int",
    "manifest": ("dict", {
        "manifest_id": ("code", 40),
        "writer": ("code", 24),
        "profile": ("code", 24),
        "composer": "bool",
        "context_representation": ("code", 16),
        "tokens_total": "int",
        "blocks": ("list", ("dict", {
            "block": ("code", 64),
            "rendered": "bool",
            "skip": ("code", 32),
        }), 16),
        "revisions": ("map", 48, ("code", 48), 8),
    }),
    "request": ("dict", {
        "provider": ("code", 48),
        "model": ("code", 64),
        "fallback_model": ("code", 64),
        "max_output_tokens": "int",
    }),
    "completion": ("dict", {
        "finish_reason": ("code", 48),
        "finish_reason_raw": ("code", 48),
        "metadata_available": "bool",
        "completed": "bool",
        "is_truncated": "bool",
        "attempt": "int",
        "fallback_used": "bool",
        "provider": ("code", 48),
        "model": ("code", 64),
        "usage": ("dict", {
            "prompt_tokens": "int",
            "completion_tokens": "int",
            "total_tokens": "int",
        }),
        "max_output_tokens_sent": "int",
        "chars": "int",
        "raw_final_digest": ("code", 64),
        "continuation_calls": "int",
        "continuation_stop_reason": ("code", 48),
        "text_source": ("code", 32),
        "refused": "bool",
        "refused_reason": ("code", 64),
        "checks": ("dict", {
            "form_guard": ("code", 40),
            "protected_facts_mismatch": "bool",
            "needs_clarification": "bool",
            "numeric_mismatch": "int",
            "cliche_observed": "int",
            "format_observed": "int",
        }),
    }),
    "semantic_rewrite_count": "int",
    "llm_calls": ("map", 32, "int", 12),
}
_TURN_DELIVERY_SCHEMA = {
    "outcome": ("code", 32),
    "ts": "int",
    # Причина итога доставки: `note_delivery(reason=...)` на реальной отправке
    # и причина остановки хода, которой `turn_trace.close()` закрывает
    # трассу без текста. Код закрытого набора, поэтому те же enum-правила.
    "reason": ("code", 64),
    "ops": ("list", ("dict", {
        "op": ("code", 40),
        "digest": ("code", 64),
        "chars": "int",
        "changed": "bool",
        "chunks": "int",
    }), 24),
    "raw_final_digest": ("code", 64),
    "delivered_digest": ("code", 64),
    "digest_match": "bool",
    "divergence_reason": ("code", 96),
    "semantic_rewrite_count": "int",
    "delivery": ("dict", {
        "outcome": ("code", 24),
        "channel": ("code", 16),
        "reason": ("code", 64),
        "chat_id": "int",
        "tg_message_ids": ("ints", 8),
        "idempotency_key": ("code", 96),
    }),
    "llm_calls": ("map", 32, "int", 12),
}


def _turn_status_counts(value) -> dict | None:
    """Счётчики статусов стиля: ТОЛЬКО известный статус → целое.

    Ключ обязан быть статусом из закрытого набора `style_policy.STATUSES`:
    произвольный «код» (`text`, `snippet`, `content`) полем контракта не
    является и в ответ не проходит (дефект 1)."""
    if not isinstance(value, dict):
        return None
    try:
        from services.style_policy import STATUSES as _statuses
    except Exception:      # pragma: no cover - защитная ветка
        _statuses = ()
    allowed = set(_statuses)
    if not allowed:
        return None
    out: dict = {}
    for key, item in list(value.items())[:_TURN_STATUS_COUNT_MAX]:
        name = _turn_code(key, 32)
        if name not in allowed:
            continue
        out[name] = _turn_int(item)     # None — «неизвестно», не 0
    return out or None


def _turn_clock_view(payload: dict) -> dict | None:
    """Часы хода + стадии, которые РЕАЛЬНО получили TimeContext (UR-20.8).

    ``stages = null`` — «неизвестно» (трасса старше слайса): пустой список
    означал бы «ни одна стадия часов не получила», чего мы не знаем.
    Значения — только коды объявленной формы (свободный текст не проходит).
    Все пять ключей контракта присутствуют всегда (null = не зафиксировано)."""
    if not isinstance(payload, dict):
        return None
    data = {key: payload.get(source)
            for key, source in _TURN_CLOCK_FIELDS.items()}
    return _turn_project(("dict", _TURN_CLOCK_SCHEMA), data)


def _turn_source_view(payload: dict) -> dict | None:
    """UR-20.4: кто/когда/в ответ на что — только id, дата и два алиаса."""
    if not isinstance(payload, dict):
        return None
    data = {key: payload.get(source)
            for key, source in _TURN_SOURCE_FIELDS.items()}
    return _turn_project(("dict", _TURN_SOURCE_SCHEMA), data)


def _turn_block_view(row) -> dict | None:
    """Один блок контекста: kind/role/rendered/ссылки/даты/токены/годы.

    ``role`` здесь — ПРИОРИТЕТ ВЫТЕСНЕНИЯ piece'а в аллокации композера
    (`p0`…`p3`: P0 не вытесняется, P3 режется первым), а НЕ авторская роль
    участника. Это разные сущности, и UI обязан подписывать его как
    приоритет.

    VMQ-TIME-09: `years_present` — присутствовал ли словарь `years` в
    событии. Так измеренный `{}` (ноль фактов) не путается с «не
    зафиксировано» (событие старше TIME-04 или детализация усечена)."""
    if isinstance(row, dict):
        row = dict(row)
        row["years_present"] = isinstance(row.get("years"), dict)
    block = _turn_project(("dict", _TURN_BLOCK_SCHEMA), row)
    if not block or not block.get("kind"):
        return None      # блок без объявленного kind — не блок
    return block


def _turn_dropped_views(rows) -> list[dict] | None:
    """Потерянное на аллокации: агрегат по (reason_code, kind) без повторов."""
    if not isinstance(rows, list):
        return None
    out: list[dict] = []
    seen: set = set()
    for row in rows:
        item = _turn_project(("dict", _TURN_DROPPED_SCHEMA), row)
        if not item or not (item.get("reason_code") or item.get("kind")):
            continue
        key = (item.get("reason_code"), item.get("kind"))
        if key in seen:      # тот же агрегат повторно — считаем один раз
            continue
        seen.add(key)
        out.append(item)
    return out or None


def _turn_self_output_views(rows) -> list[dict] | None:
    """Свои реплики в истории: source_id/tg id/дата, без текста и повторов."""
    if not isinstance(rows, list):
        return None
    out: list[dict] = []
    seen: set = set()
    for row in rows:
        item = _turn_project(("dict", _TURN_SELF_OUTPUT_SCHEMA), row)
        if not item:
            continue
        if item.get("source_id") is None and item.get("tg_message_id") is None:
            continue
        key = (item.get("source_id"), item.get("tg_message_id"))
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out or None


def _turn_selection_view(payload: dict) -> dict:
    """UR-20.5/20.6: что именно попало в запрос L2 (снимок выбора).

    Секция существует ровно потому, что событие есть; отсутствующие внутри
    поля — ``null`` («не зафиксировано»), а не 0. Единственный путь значений —
    схема `_TURN_SELECTION_SCHEMA` (сырых вложенных объектов не бывает)."""
    raw = payload if isinstance(payload, dict) else {}
    data = {key: raw.get(key) for key in _TURN_SELECTION_SCHEMA}
    view = _turn_project(("dict", _TURN_SELECTION_SCHEMA), data) or {}
    # Списки дополнительно дедуплицируются, но каждый элемент всё равно
    # проходит схему (объявленные ключи объявленных типов).
    blocks = raw.get("blocks")
    view["blocks"] = ([block for block in
                       (_turn_block_view(item) for item in blocks
                        if isinstance(item, dict)) if block]
                      if isinstance(blocks, list) else None)
    view["dropped"] = _turn_dropped_views(raw.get("dropped"))
    view["self_outputs"] = _turn_self_output_views(raw.get("self_outputs"))
    return view


def _turn_retrieval_view(row) -> dict | None:
    """VMQ-TIME-09: ОДИН вызов `retrieve()` этого хода — только коды/числа.

    Источник — durable-событие `mca07_retrieval` (тот же `trace_id`, что у
    `direct_turn_selection`). Схема закрыта: свободный текст (`fact_text`,
    `note`, ids сообщений) в ответ не проходит (R17).

    `period_selection` — не второй вызов: его данные уже в
    `selection.memory_period`, поэтому строка отбрасывается (иначе двойной
    счёт годов). `years_present`/`excluded_present` отличают измеренный
    пустой набор от отсутствия данных."""
    if not isinstance(row, dict):
        return None
    if str(row.get("event_name") or "") != "mca07_retrieval":
        return None
    reason = _turn_code(row.get("reason_code"), 40)
    if reason == "period_selection":
        return None
    payload = _turn_usage_json(row)
    years = payload.get("years")
    excluded = payload.get("excluded")
    years_present = isinstance(years, dict)
    excluded_present = isinstance(excluded, dict)
    normalized_excluded = None
    if excluded_present:
        # Producer пишет только ненулевые категории. Если в событии есть
        # хотя бы одна причина — ответ несёт закрытый набор из пяти ключей
        # (отсутствующие = 0). Измеренный пустой словарь остаётся `{}`:
        # UI скажет «исключений не было», а не нарисует пять нулей.
        non_zero = {}
        for key in _RETRIEVAL_EXCLUSION_KEYS:
            number = _turn_int(excluded.get(key))
            if number is not None and number > 0:
                non_zero[key] = number
        normalized_excluded = (
            {key: non_zero.get(key, 0) for key in _RETRIEVAL_EXCLUSION_KEYS}
            if non_zero else {})
    candidate = {
        "ts": _turn_int(row.get("ts")),
        "outcome": row.get("outcome"),
        "reason_code": reason or None,
        "policy": payload.get("policy"),
        "period": isinstance(payload.get("period_fill"), dict),
        "years": years if years_present else None,
        "years_present": years_present,
        "excluded": normalized_excluded,
        "excluded_present": excluded_present,
    }
    view = _turn_project(("dict", _TURN_RETRIEVAL_SCHEMA), candidate)
    if view is not None and years_present and view.get("years") is None:
        # Замеренный пустой набор: `map`-проекция схлопывает `{}` в None,
        # но presence=true говорит UI «ноль измерен», а не «нет данных».
        view["years"] = {}
    if view is not None and excluded_present and view.get("excluded") is None:
        view["excluded"] = {}      # измеренный пустой набор причин
    return view


def _turn_retrieval_views(rows: list[dict]) -> list[dict]:
    """Bounded-список вызовов retrieve() одного хода (≤6, по времени).

    Один запрос к слою (`limit=32`), без расширения окна 400 строк.
    `period_selection` отфильтрован в `_turn_retrieval_view`."""
    out: list[dict] = []
    for row in sorted(rows or (), key=_turn_row_order):
        item = _turn_retrieval_view(row)
        if not item:
            continue
        out.append(item)
        if len(out) >= _TURN_RETRIEVAL_MAX:
            break
    return out


def _turn_search_view(rows: list[dict], coverage: dict) -> dict | None:
    """UR-20.7: решение о поиске + что реально сделано + ссылки выдачи.

    Скаляры берутся из ПОСЛЕДНЕГО события хода (финальное состояние), а
    положительные списки (`source_ids`, `links`) объединяются без повторов:
    повторный факт того же источника не рендерится дважды. `evidence_class`/
    `required` берутся из `coverage` контекст-события (там живёт решение
    политики), а не придумываются."""
    if not rows:
        return None
    last: dict = {}
    source_ids: list[str] = []
    links: list[dict] = []
    for row in sorted(rows, key=_turn_row_order):
        payload = _turn_source_ref(row)
        if not payload:
            continue
        last = payload
        source_ids.extend(_turn_ids(payload.get("source_ids")))
        raw_links = payload.get("source_links")
        for link in (raw_links if isinstance(raw_links, list) else ()):
            # Ссылка проходит ту же схему, что и всё остальное: адрес — только
            # публичный http(s) без управляющих символов, иначе ссылки нет.
            item = _turn_project(("dict", _TURN_LINK_SCHEMA), link)
            if not item or not item.get("source_url"):
                continue
            key = (item.get("source_id"), item.get("source_url"))
            if any((row_link.get("source_id"), row_link.get("source_url"))
                   == key for row_link in links):
                continue      # повторный факт той же ссылки — один раз
            links.append(item)
    coverage = coverage if isinstance(coverage, dict) else {}
    candidate = {
        # Код решения политики (`required`/`beneficial`/`not_applicable`).
        "decision": last.get("search_intent"),
        "called": last.get("search_called"),
        "status": last.get("search_status"),
        "skip_reason": last.get("search_skip_reason"),
        "evidence_class": coverage.get("evidence_class"),
        "required": coverage.get("required"),
        "source_count": last.get("source_count"),
        "source_ids": source_ids,
        "links": links,
    }
    return _turn_project(("dict", _TURN_SEARCH_SCHEMA), candidate)


def _turn_style_view(rows: list[dict]) -> dict | None:
    """UR-20.8: сработавшие правила стиля (id/kind/status/причина, без текста).

    Правила объединяются по всем событиям хода с дедупом `(rule_id,status)`:
    один и тот же факт «правило сработало» не повторяется. Статус правила —
    ТОЛЬКО из закрытого набора `style_policy.STATUSES`; правило с необъявленным
    статусом не выводится вовсе (а не помечается выдуманным кодом)."""
    if not rows:
        return None
    try:
        from services.style_policy import STATUSES as _statuses
    except Exception:      # pragma: no cover - защитная ветка
        _statuses = ()
    declared = frozenset(_statuses)
    last: dict = {}
    revision = None
    rules: list[dict] = []
    seen: set = set()
    for row in sorted(rows, key=_turn_row_order):
        payload = _turn_usage_json(row)
        if payload:
            last = payload
        revision = _turn_code(payload.get("policy_revision"), 32) or revision
        if revision is None:
            revision = _turn_int(row.get("style_revision"))
        raw_rules = payload.get("rules")
        for rule in (raw_rules if isinstance(raw_rules, (list, tuple)) else ()):
            item = _turn_project(("dict", _TURN_RULE_SCHEMA), rule)
            if not item or not item.get("rule_id"):
                continue
            if item.get("status") not in declared:
                continue      # необъявленный статус — правило не выводим
            key = (item["rule_id"], item.get("status"))
            if key in seen:
                continue
            seen.add(key)
            rules.append(item)
    candidate = {
        "revision": revision,
        "source": last.get("policy_source"),
        "applied": last.get("applied"),
        "counts": last.get("counts"),
        "rules": rules,
    }
    return _turn_project(("dict", _TURN_STYLE_SCHEMA), candidate)


def _turn_chain_view(rows: list[dict]) -> dict:
    """Собрать L1 → tools → Writer → ops → delivery из событий одной трассы.

    Отдаёт только коды/числа (R17). Отсутствующая стадия — честное
    «нет данных» (None), не выдуманный успех.

    UR-F шаг 2: `_TURN_STAGE_EVENTS` остаётся ЯКОРЕМ цепочки (3 события), а
    детали (`_TURN_DETAIL_EVENTS`) только дополняют уже существующую
    цепочку. Старая трасса поэтому остаётся валидной: `selection/search/style
    = None`, `stages.* = false`, `available: true` не меняется."""
    context: dict | None = None
    context_payload: dict = {}
    writer: dict | None = None
    delivery: dict | None = None
    first_ts = 0
    selection_rows: list[dict] = []
    search_rows: list[dict] = []
    tool_rows: list[dict] = []
    style_rows: list[dict] = []
    for row in rows:
        name = str(row.get("event_name") or "")
        if name in _TURN_DETAIL_EVENTS:
            if name == "direct_turn_selection":
                selection_rows.append(row)
            elif name == "reply_search_evidence":
                search_rows.append(row)
            elif name == "tool_phase":
                tool_rows.append(row)
            else:
                style_rows.append(row)
            continue
        if name not in _TURN_STAGE_EVENTS:
            continue
        # Любое неразбираемое значение в событии не должно ронять страницу:
        # сбой одного ряда = «нет данных» этого ряда, а не 500 (R3).
        try:
            payload = _turn_usage_json(row)
            payload = payload if isinstance(payload, dict) else {}
            ts = _turn_int(row.get("ts"))
            if ts is not None and (first_ts == 0 or ts < first_ts):
                first_ts = ts or first_ts
            # Единственный путь значений — объявленная схема события:
            # ни один вложенный объект не копируется «как есть».
            if name == "direct_turn_context" and context is None:
                context_payload = payload
                data = dict(payload)
                data["outcome"] = row.get("outcome")
                data["ts"] = ts
                context = _turn_project(("dict", _TURN_CONTEXT_SCHEMA), data)
                if context is not None:
                    # `clock` — производная от `clock_*`/`clock_stages` того же
                    # события (тоже через схему, а не сырой объект).
                    context["clock"] = _turn_clock_view(payload)
                else:
                    context_payload = {}
            elif name == "direct_turn_writer" and writer is None:
                data = dict(payload)
                data["outcome"] = row.get("outcome")
                data["ts"] = ts
                writer = _turn_project(("dict", _TURN_WRITER_SCHEMA), data)
            elif name == "direct_turn_delivery" and delivery is None:
                data = dict(payload)
                data["outcome"] = row.get("outcome")
                data["ts"] = ts
                delivery = _turn_project(("dict", _TURN_DELIVERY_SCHEMA), data)
        except Exception:      # pragma: no cover - защитная ветка (R3)
            logger.warning("[turn-diagnostics] chain row unreadable | "
                           "event=%s", name, exc_info=True)
            continue
    return {
        "context": context, "writer": writer, "delivery": delivery,
        "ts": first_ts,
        # Присутствие стадии (bool) — UI не угадывает по пустым объектам.
        "stages": {
            "context": context is not None,
            "writer": writer is not None,
            "delivery": delivery is not None,
            "selection": bool(selection_rows),
            "search": bool(search_rows),
            "tool_phase": bool(tool_rows),
            "style": bool(style_rows),
            # VMQ-TIME-09: retrieval-вызовы приклеиваются отдельным bounded
            # запросом по тому же trace_id; значение ставит endpoint.
            "retrieval": False,
        },
        # UR-20.4: источник хода (id/дата/два алиаса).
        "source": _turn_source_view(context_payload) if context else None,
        # UR-29.3+UR-20.8 (расширение существующего `context.clock`).
        "clock": _turn_clock_view(context_payload) if context else None,
        # UR-20.5/20.6: снимок выбора — один на ход (повтор не дублируется).
        "selection": (_turn_selection_view(
            _turn_usage_json(_latest_row(selection_rows)))
            if selection_rows else None),
        # UR-20.7: решение/факты поиска + ссылки выдачи.
        "search": _turn_search_view(
            search_rows, (context_payload.get("coverage") or {})),
        # UR-20.8: сработавшие правила стиля.
        "style": _turn_style_view(style_rows),
    }


def _turn_row_order(row: dict) -> tuple:
    """Порядок рядов трассы: время, затем id вставки (детерминизм в секунде)."""
    return (_turn_int(row.get("ts")) or 0, _turn_int(row.get("id")) or 0)


#: Значение, которое не имеет права попасть в JSON (объект, байты, NaN-строка).
_TURN_DROP = object()


def _turn_json_safe(value, depth: int = 0):
    """Финальный пропуск на границе сериализации.

    Гарантия «страница не падает»: не-конечные float → ``None``, любой объект
    не из JSON-примитивов/контейнеров отбрасывается, вложенность ограничена.
    Это последний рубеж после схем: даже если в ответ попадёт что-то
    непредусмотренное (новое поле, чужой тип), сериализатор не упадёт."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return value
    if depth >= 6:
        return _TURN_DROP      # глубже контрактных секций не бывает
    if isinstance(value, dict):
        out: dict = {}
        for key, item in value.items():
            if not isinstance(key, str):
                continue
            safe = _turn_json_safe(item, depth + 1)
            if safe is not _TURN_DROP:
                out[key] = safe
        return out
    if isinstance(value, (list, tuple)):
        out_items: list = []
        for item in value:
            safe = _turn_json_safe(item, depth + 1)
            if safe is not _TURN_DROP:
                out_items.append(safe)
        return out_items
    return _TURN_DROP


def _latest_row(rows: list[dict]) -> dict:
    """Последний по времени ряд детали (финальное состояние хода).

    Порядок детерминированный (`ts`, затем `id`): повтор того же снимка в
    трассе не создаёт второй раздел — положительный факт рендерится один раз."""
    ordered = sorted(rows, key=_turn_row_order)
    return ordered[-1] if ordered else {}


def _turn_text_slice(raw) -> dict:
    """Оригинальный текст из существующего хранилища: ≤600 + флаг усечения."""
    text = str(raw or "").strip()
    if not text:
        return {"text": None, "truncated": False}
    return {"text": text[:_TURN_TEXT_MAX],
            "truncated": len(text) > _TURN_TEXT_MAX}


async def _turn_source_text(db, chat_id: int, tg_message_id):
    """Текст сообщения по (chat_id, tg_message_id) — строго в этом чате.

    Каждое чтение ограничено `chat_id`, а строка проверяется на тот же чат:
    сообщение другого чата не отдаётся даже при совпадении tg id. Текст не
    логируется и не кэшируется."""
    if not tg_message_id:
        return None
    try:
        row = await db.get_smart_message_by_tg_id(int(chat_id),
                                                  int(tg_message_id))
    except Exception:
        logger.warning("[turn-diagnostics] text lookup failed", exc_info=True)
        return None
    if row is None:
        return None
    try:
        if _turn_int(row["chat_id"]) != int(chat_id):
            return None
        return row["text"] or row["caption"]
    except Exception:      # pragma: no cover - защитная ветка
        return None


async def _turn_reply_parent_text(db, chat_id: int, tg_message_id):
    """Текст сообщения, на которое отвечали, — только точный anchor чата.

    `get_messages_around(before=0, after=0)` откатывается к «последним
    сообщениям», если якоря нет; поэтому берётся ТОЛЬКО строка с нужным
    `tg_message_id` (иначе вернулся бы текст постороннего сообщения)."""
    if not tg_message_id:
        return None
    try:
        rows = await db.get_messages_around(int(chat_id), int(tg_message_id),
                                            before=0, after=0)
    except Exception:
        logger.warning("[turn-diagnostics] reply lookup failed", exc_info=True)
        return None
    for row in (rows or ()):
        try:
            if _turn_int(row["tg_message_id"]) != int(tg_message_id):
                continue
            if _turn_int(row["chat_id"]) != int(chat_id):
                continue
            return row["text"] or row["caption"]
        except Exception:      # pragma: no cover - защитная ветка
            continue
    return None


async def _turn_self_output_text(db, chat_id: int, tg_message_id):
    """Текст собственной реплики бота по (chat_id, tg_message_id)."""
    if not tg_message_id:
        return None
    try:
        row = await db.get_bot_output_by_tg(int(chat_id), int(tg_message_id))
    except Exception:
        logger.warning("[turn-diagnostics] own output lookup failed",
                       exc_info=True)
        return None
    if not isinstance(row, dict):
        return None
    try:
        if _turn_int(row.get("chat_id")) != int(chat_id):
            return None
    except Exception:      # pragma: no cover - защитная ветка
        return None
    return row.get("content_text")


async def _turn_attach_text(db, chat_id: int, view: dict, *, ctx) -> None:
    """UR-F §3/§4: `include_text=1` — оригинальный текст из СУЩЕСТВУЮЩИХ
    хранилищ (в `mca_events` текста нет и не будет).

    Предикат доступа проверяется ЗДЕСЬ, на границе чтения текста и на ТОМ ЖЕ
    `chat_id`, что в пути (без него — 403, а не пустая строка). Дальше каждое
    чтение ограничено `chat_id`, каждая строка проверена на этот чат; текст не
    логируется и не кэшируется."""
    if not access_srv.can_access_chat(ctx, chat_id):
        raise HTTPException(status_code=403, detail="нет доступа к чату")
    source = view.get("source")
    if isinstance(source, dict):
        source.update(_turn_text_slice(
            await _turn_source_text(db, chat_id, source.get("message_id"))))
        reply_to_id = source.get("reply_to_id")
        if reply_to_id:
            parent = _turn_text_slice(
                await _turn_reply_parent_text(db, chat_id, reply_to_id))
            source["reply_parent"] = {"message_id": reply_to_id, **parent}
    selection = view.get("selection")
    rows = selection.get("self_outputs") if isinstance(selection, dict) else None
    for row in (rows or ()):
        if not isinstance(row, dict):
            continue
        row.update(_turn_text_slice(
            await _turn_self_output_text(db, chat_id, row.get("tg_message_id"))))


@api_router.get("/direct/turn-diagnostics")
async def direct_turn_diagnostics(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: int = Query(...),
    trace_id: str | None = Query(default=None),
    turn: int = Query(default=1, ge=1, le=8),
    include_text: int = Query(default=0, ge=0, le=1),
):
    """R-ADM.5/UR-20.3: диагностика ОДНОГО ответа — L1 → tools → Writer →
    фактические deterministic ops → delivery, из существующей трассы
    ``turn_trace`` (mca_events, trace_id = correlation_id хода).

    UR-F шаг 2: цепочка строится только по ``_TURN_STAGE_EVENTS`` (якорь), а
    события-детали (`direct_turn_selection`, `reply_search_evidence`,
    `tool_phase`, `style_policy`) приклеиваются к ней по ``trace_id``.
    Выбор хода: явный ``trace_id`` либо N-я (``turn``) из последних цепочек
    чата. R17: только коды/числа/digest'ы — сырых текстов нет (их нет и в
    самих событиях); ``include_text=1`` (по умолчанию 0 — полная обратная
    совместимость) добавляет текст из существующих хранилищ под предикатом
    доступа к этому же чату. Отсутствие данных — честное ``available: false``
    с причиной; никаких фейковых успехов. RBAC — как /api/config на чат."""
    cache: ConfigCache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    if not access_srv.can_access_chat(ctx, chat_id):
        raise HTTPException(status_code=403, detail="нет доступа к чату")
    want_text = bool(include_text)
    from services import lore_runtime
    db = lore_runtime.get_lore_db()
    out: dict = {"chat_id": chat_id, "available": False, "turns": []}
    if db is None:
        out["reason"] = "telemetry_unavailable"
        return out
    try:
        rows = await mca_events_query(db, chat_id=chat_id,
                                     limit=_TURN_ROW_LIMIT)
    except Exception:
        logger.warning("[turn-diagnostics] query failed", exc_info=True)
        rows = []
    # §3: каждый ряд проверен по чату (фильтр запроса — единственная защита
    # от смешивания чатов, его нельзя ослаблять).
    rows = [row for row in rows
            if _turn_int(row.get("chat_id")) == int(chat_id)]
    chains: dict[str, list[dict]] = {}
    order: list[str] = []
    details: list[dict] = []
    for row in rows:
        tid = str(row.get("trace_id") or "")
        if not tid:
            continue
        name = str(row.get("event_name") or "")
        if name in _TURN_STAGE_EVENTS:
            chains.setdefault(tid, []).append(row)
            if tid not in order:
                order.append(tid)
        elif name in _TURN_DETAIL_EVENTS:
            details.append(row)
    # Детали НЕ создают цепочек: строка приклеивается только к уже
    # существующему ходу того же `trace_id` (и того же чата).
    for row in details:
        bucket = chains.get(str(row.get("trace_id") or ""))
        if bucket is not None:
            bucket.append(row)
    if not chains:
        out["reason"] = "no_turn_traces"
        return out
    # Новые цепочки — первыми (по максимальному ts ЯКОРНОГО события).
    def _chain_max_ts(tid: str) -> int:
        return max((_turn_int(r.get("ts")) or 0 for r in chains[tid]
                    if str(r.get("event_name") or "") in _TURN_STAGE_EVENTS),
                   default=0)
    ordered = sorted(order, key=_chain_max_ts, reverse=True)
    out["turns"] = [{"trace_id": tid,
                     "ts": _chain_max_ts(tid),
                     "trigger": next((
                         _turn_code(r.get("stage"), 64) for r in chains[tid]
                         if r.get("event_name") == "direct_turn_context"),
                         "")}
                    for tid in ordered[:8]]
    selected: list[dict] | None = None
    selected_id = ""
    if trace_id:
        selected_id = str(trace_id)
        selected = chains.get(selected_id)
        if selected is None:
            out["reason"] = "trace_not_found"
            return out
    else:
        index = min(max(1, int(turn)), len(ordered)) - 1
        selected_id = ordered[index]
        selected = chains[selected_id]
    view = _turn_chain_view(selected)
    # VMQ-TIME-09: retrieval-вызовы ТОГО ЖЕ хода — отдельным bounded-запросом
    # по `trace_id` (окно 400 строк не расширяется). Событие
    # `mca07_retrieval` не создаёт свою цепочку: связь только с выбранным
    # ходом, чужие чаты отсечены и запросом, и проверкой ниже.
    try:
        retrieval_rows = await mca_events_query(
            db, trace_id=selected_id, chat_id=chat_id,
            limit=_TURN_RETRIEVAL_QUERY_LIMIT)
    except Exception:
        logger.warning("[turn-diagnostics] retrieval query failed",
                       exc_info=True)
        retrieval_rows = []
    retrieval_rows = [
        row for row in (retrieval_rows or ())
        if _turn_int(row.get("chat_id")) == int(chat_id)]
    view["retrieval"] = _turn_retrieval_views(retrieval_rows)
    view["stages"]["retrieval"] = bool(view["retrieval"])
    out["available"] = True
    out["trace_id"] = _turn_text(selected_id, 128)
    out.update(view)
    if want_text:
        await _turn_attach_text(db, chat_id, out, ctx=ctx)
    # Последний рубеж сериализации: не-конечные float → null, не-JSON значения
    # отбрасываются. Даже непредусмотренное поле не может уронить страницу.
    safe = _turn_json_safe(out)
    return safe if isinstance(safe, dict) else out


@api_router.get("/config/keys/own")
async def config_keys_own(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Раунд 10 (F-7 §6): маски СОБСТВЕННЫХ ключей чата (R17: никогда raw).
    Права: local admin чата / global admin. F-14 (§3.2): + DM-владелец
    (BYOK своего ЛС).
    F11 (10.24, ADR-1024-12 D1): без X-Chat-Id → маски ГЛОБАЛЬНЫХ секретов
    (только global admin; raw никогда)."""
    cache: ConfigCache = get_cache(request)
    chat_id = _chat_id_or_none(x_chat_id)
    if chat_id is None:
        ctx = await _ctx_global_admin(cache, user)
        if not ctx.is_global_admin:
            raise HTTPException(status_code=403,
                                detail="только для глобального админа")
        masks = [chat_keys.mask_key_info(name, cache.get(name))
                 for name in sorted(chat_keys.global_secret_keys())]
        return {"keys": masks}
    ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    # F-14 (§3.2/§3.3): в DM-скоупе доступ ТОЛЬКО владельцу (глобальный
    # админ в ЧУЖОМ ЛС → 403); в группах — global/local admin как раньше.
    if chat_params.is_dm_scope(chat_id):
        dm_allowed = bool(ctx.is_dm_owner)
    else:
        dm_allowed = bool(ctx.is_global_admin or ctx.is_local_admin)
    if not dm_allowed:
        raise HTTPException(status_code=403, detail="нет доступа к чату")
    return {"keys": await chat_keys.list_own_keys(cache.pg, chat_id)}


async def _chat_key_editor(cache, user, chat_id):
    if chat_id is None:
        raise HTTPException(status_code=422, detail="Выберите чат.")
    ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    allowed = (ctx.is_dm_owner if chat_params.is_dm_scope(chat_id)
               else ctx.is_global_admin or ctx.is_local_admin)
    if not allowed:
        raise HTTPException(status_code=403, detail="нет доступа к чату")
    if not cache.pg_available:
        raise HTTPException(status_code=503, detail="Хранилище ключей недоступно.")
    return ctx


@api_router.post("/config/keys/own/test")
async def config_keys_own_test(
    request: Request, payload: ChatKeyBody,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Only the caller's chat key, only the server's primary Answers recipient."""
    cache = get_cache(request)
    chat_id = _chat_id_or_none(x_chat_id)
    await _chat_key_editor(cache, user, chat_id)
    if not chat_keys.is_whitelisted(payload.key_name) or payload.scope == 'global':
        raise HTTPException(status_code=422, detail="Выберите ключ чата.")
    _reject_secret_mask_value(payload.key_name, payload.value)
    base = cache.get('models.llm_base_url', settings.LLM_BASE_URL)
    model = cache.get('models.llm_model_name', settings.LLM_MODEL_NAME)
    try:
        key = payload.value.strip() or await chat_keys.get_chat_key(
            cache.pg, chat_id, payload.key_name, strict=True, base_url=base or '')
    except chat_keys.RecipientChanged as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not key:
        raise HTTPException(status_code=422, detail="Введите ключ чата.")
    _claim_llm_test(user.id, 'chat_key')
    from services import llm_probe
    result = await llm_probe.probe_openai(base, key, model, slot='answers.primary')
    return {k: result[k] for k in (
        'ok', 'status', 'user_message', 'error_category', 'error_code',
        'http_status', 'checked_at', 'latency_ms', 'retry_after_seconds', 'request_id'
    ) if k in result}


@api_router.put("/config/keys/own")
async def config_keys_own_put(
    request: Request,
    payload: ChatKeyBody,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Раунд 10 (F-7 §6): запись BYOK-ключа чата (insert-or-replace).
    422 key_name вне whitelist; 403 чужие права; маска в ответе (R17).
    F-14 (§3.1): DM-владелец своего ЛС + ensure_scope_profile.
    F11 (10.24, ADR-1024-12 D1/D2): `scope="global"` (или auto без X-Chat-Id
    для allowlist) → запись ГЛОБАЛЬНОГО секрета в глобальный слой, ответ —
    маска; строка в chat_keys не создаётся."""
    cache: ConfigCache = get_cache(request)
    chat_id = _chat_id_or_none(x_chat_id)
    scope = _resolve_key_scope(payload.scope, chat_id, payload.key_name)
    _reject_secret_mask_value(payload.key_name, payload.value)
    if not payload.value.strip():
        raise HTTPException(status_code=422, detail='Введите ключ или отдельно подтвердите его отзыв.')
    if scope == "global":
        ctx = await _ctx_global_admin(cache, user)
        if not ctx.is_global_admin:
            raise HTTPException(status_code=403,
                                detail="только для глобального админа")
        if not chat_keys.is_global_secret(payload.key_name):
            raise HTTPException(
                status_code=422,
                detail=f"{payload.key_name}: не глобальный секрет")
        if not cache.pg_available:
            raise HTTPException(status_code=503,
                                detail="PostgreSQL недоступен (R6)")
        old_value = cache.get(payload.key_name)
        await cache.set(payload.key_name, payload.value, CATEGORY_KEYS)
        await chat_keys.record_global_secret_audit(
            cache.pg, payload.key_name, user.id, old_value, payload.value)
        _invalidate_provider_health((payload.key_name,))
        logger.info("[api] global secret upsert | key=%s | by=%s | mode=mask",
                    payload.key_name, user.id)
        return chat_keys.mask_key_info(payload.key_name, payload.value)
    ctx = await _chat_key_editor(cache, user, chat_id)
    if ctx.is_dm_owner:
        await chat_params.ensure_scope_profile(chat_id, dm=True, pg=cache.pg)
    try:
        mask = await chat_keys.set_chat_key(
            cache.pg, chat_id, payload.key_name, payload.value.strip(),
            changed_by=user.id, base_url=cache.get('models.llm_base_url', settings.LLM_BASE_URL) or '')
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    # R10.9-4: BYOK-ключ чата питает probe (_saved_api_key) → health стейл.
    _invalidate_provider_health(("keys.llm_api_key",))
    logger.info("[api] chat key upsert | chat=%s | key=%s | by=%s",
                chat_id, payload.key_name, user.id)
    return mask


@api_router.delete("/config/keys/own/{key_name}")
async def config_keys_own_delete(
    key_name: str,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Раунд 10 (F-7 §6): удаление BYOK-ключа чата.
    F-14 (§3.2): гейт + DM-владелец своего ЛС.
    F11 (10.24, ADR-1024-12 D1): без X-Chat-Id → удаление ГЛОБАЛЬНОГО секрета
    (global admin + allowlist; сброс глобального слоя + аудит)."""
    cache: ConfigCache = get_cache(request)
    chat_id = _chat_id_or_none(x_chat_id)
    if chat_id is None:
        ctx = await _ctx_global_admin(cache, user)
        if not ctx.is_global_admin:
            raise HTTPException(status_code=403,
                                detail="только для глобального админа")
        if not chat_keys.is_global_secret(key_name):
            raise HTTPException(status_code=422,
                                detail=f"{key_name}: не глобальный секрет")
        if not cache.pg_available:
            raise HTTPException(status_code=503,
                                detail="PostgreSQL недоступен (R6)")
        had_value = bool(cache.get(key_name))
        if had_value:
            await cache.set(key_name, "", CATEGORY_KEYS)
            await chat_keys.record_global_secret_audit(
                cache.pg, key_name, user.id, True, "")
        _invalidate_provider_health((key_name,))
        logger.info("[api] global secret delete | key=%s | by=%s | removed=%s",
                    key_name, user.id, had_value)
        return {"removed": had_value}
    await _chat_key_editor(cache, user, chat_id)
    try:
        removed = await chat_keys.delete_chat_key(cache.pg, chat_id,
                                                  key_name, changed_by=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    # R10.9-4: удаление BYOK-ключа → probe снова смотрит глобальный/дефолт.
    _invalidate_provider_health(("keys.llm_api_key",))
    return {"removed": removed}


@api_router.get("/config/keys/status")
async def config_keys_status(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Раунд 10 (F-7 §6): статусы ключей чата. Глобальный ключ в поле
    `global` — ТОЛЬКО для global admin (локальный его НЕ видит — §1.2-2)."""
    cache: ConfigCache = get_cache(request)
    chat_id = _chat_id_or_none(x_chat_id)
    if chat_id is None:
        raise HTTPException(status_code=422, detail="нужен X-Chat-Id")
    ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    if not access_srv.can_access_chat(ctx, chat_id):
        raise HTTPException(status_code=403, detail="нет доступа к чату")
    root = await chat_params.get_all_chat_params(chat_id)
    own = {r["key_name"]: r for r in
           await chat_keys.list_own_keys(cache.pg, chat_id)}
    allow_global = bool((root.get("keys") or {}).get("allow_global", True))
    global_key_value = cache.get_all().get("keys.llm_api_key")
    out = {
        "own": own,
        "allow_global": allow_global,
        "budgets": await chat_usage.key_status(cache.pg, chat_id),
    }
    if ctx.is_global_admin:
        out["global"] = _mask_secret(global_key_value, user.id,
                                     "keys.llm_api_key", cache)
    return out


@api_router.delete("/config/chat/{key}")
async def delete_chat_param(
    key: str,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
    expected_updated_at: Annotated[str | None, Query()] = None,
):
    """Раунд 10 (F-7 §6): сброс override чата на глобальный
    (jsonb_remove('overrides', key)); 404 — override отсутствует;
    403 — чужие права; 409 optimistic.
    F-14 (§3.2): гейт (is_global_admin or is_local_admin or is_dm_owner) —
    DM-владелец сбрасывает ТОЛЬКО override своего ЛС; ensure профиля."""
    cache: ConfigCache = get_cache(request)
    chat_id = _chat_id_or_none(x_chat_id)
    if chat_id is None:
        raise HTTPException(status_code=422, detail="нужен X-Chat-Id")
    ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    # F-14 (§3.2/§3.3): в DM-скоупе доступ ТОЛЬКО владельцу (глобальный
    # админ в ЧУЖОМ ЛС → 403); в группах — global/local admin как раньше.
    if chat_params.is_dm_scope(chat_id):
        dm_allowed = bool(ctx.is_dm_owner)
    else:
        dm_allowed = bool(ctx.is_global_admin or ctx.is_local_admin)
    if not dm_allowed:
        raise HTTPException(status_code=403, detail="нет доступа к чату")
    if not cache.pg_available:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    if ctx.is_dm_owner:
        await chat_params.ensure_scope_profile(chat_id, dm=True, pg=cache.pg)
    root = await chat_params.get_all_chat_params(chat_id, pg=cache.pg)
    overrides = dict(root.get("overrides") or {})
    # Hidden keys are managed by their dedicated surface; the alternate
    # generic DELETE path must not bypass the same rule as GET/POST.
    spec = get_by_pg_key(key)
    if spec is not None and spec.hidden:
        raise HTTPException(
            status_code=422,
            detail=f"{key}: значение задаётся в соответствующем разделе "
                   "Mini App, а не вручную")
    spec_block = _prompt_block_for_key(key)
    if spec_block is not None:
        # Ресурс текста промпта — тот же edit-гейт, что у активации/записи.
        await _prompt_require_edit(request, user, spec_block, chat_id)
    if key not in overrides:
        raise HTTPException(status_code=404,
                            detail=f"нет override: {key}")
    if spec_block is not None:
        # §3.4: снятие чатового override промпта = журнальная операция
        # (снимок последнего текста + событие chat_inherit_reset + удаление
        # ключа в одной транзакции). Без журнала — 503 и ключ не снят.
        try:
            result = await _remove_prompt_override(
                cache, spec_block, chat_id=chat_id, actor=user.id,
                pg=cache.pg, expected_updated_at=expected_updated_at)
        except chat_params.ChatParamsConflict as exc:
            raise HTTPException(
                status_code=409,
                detail={"code": "conflict",
                        "message": "переопределение чата изменено в другом "
                                   "окне — обновите данные",
                        "current_updated_at": exc.current_updated_at,
                        "conflicting": [{"key": key}],
                        "applied": []})
        except prompt_policy.JournalUnavailable as exc:
            logger.warning("[api] журнал промптов недоступен — override не "
                           "снят | key=%s | reason=%s", key, exc)
            raise HTTPException(status_code=503,
                                detail=PROMPT_JOURNAL_UNAVAILABLE)
        if not result.get("applied"):
            raise HTTPException(
                status_code=409,
                detail=str(result.get("reason") or "не снято"))
        logger.info("[api] prompt chat override reset | chat=%s | key=%s | "
                    "revision=%s | by=%s", chat_id, key,
                    result.get("revision_id", ""), user.id)
        return {"reset": key, "chat_id": chat_id,
                "prompt_snapshot": {
                    "key": key,
                    "revision_id": result.get("revision_id", "")},
                "journal": "chat_inherit_reset",
                "inherits_global": True,
                "updated_at": result.get("updated_at")}
    overrides.pop(key, None)
    # D-3 (ревью Батча C): merge `meta`, НЕ затираем чужой meta (например,
    # `chat_settings_seed_version`) — иначе сид переприменит политику на рестарте.
    meta = dict(root.get("meta") or {})
    meta["updated_by"] = user.id
    try:
        await chat_params.set_chat_params(
            chat_id, {"overrides": overrides, "meta": meta},
            changed_by=user.id, pg=cache.pg)
    except chat_params.ChatParamsConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "conflict",
                    "current_updated_at": exc.current_updated_at,
                    "conflicting": getattr(exc, "conflicting", []) or [],
                    "applied": []})
    logger.info("[api] chat param reset | chat=%s | key=%s | by=%s",
                chat_id, key, user.id)
    return {"reset": key, "chat_id": chat_id}


# D07 (ASAP 8 v6, §9B.2/§9B.3): карта per-chat overrides для global-view.
# Читаем chat_profiles целиком (админ-масштаб — десятки чатов); RBAC-фильтр —
# в Python (chat_admins-гранты + F-14 DM-правило), каталог-фильтр — тоже.
OVERRIDES_FOR_USER_SQL = (
    "SELECT p.chat_id, p.chat_params->'overrides' AS overrides, "
    "a.role_name AS chat_role "
    "FROM chat_profiles p "
    "LEFT JOIN chat_admins a ON a.chat_id = p.chat_id AND a.telegram_id = $1 "
    "WHERE p.chat_params ? 'overrides' "
    "AND p.chat_params->'overrides' IS NOT NULL "
    "ORDER BY p.chat_id"
)


@api_router.get("/config/overrides-map")
async def config_overrides_map(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    key: Annotated[str | None, Query()] = None,
):
    """D07 (v6 §9B.2/§9B.3): карта per-chat overrides — global-view popover.

    Read-only. Для per_chat-ключей — список чатов с ЯВНЫМ override:
    {key, chat_id, chat_title, value, source:'chat', access, is_dm}.
    Без `key` — все ключи (avatar stack на карточках); с `key` — только
    этот ключ (popover конкретной карточки).

    RBAC: только чаты, доступные текущему админу — global admin → все
    группы; chat-грант local_admin/moderator → свои чаты; ЛС → только
    свои (F-14: чужие ЛС не видны никому, включая global admin).
    Plain user без админ-грантов (rank < moderator) → 403. Значения
    секретов маскируются ({configured,last4}, R17: секреты не отдаются).
    """
    cache: ConfigCache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, cache=cache)
    pool = getattr(cache.pg, "pool", None) if cache.pg is not None else None
    if pool is None:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(OVERRIDES_FOR_USER_SQL, user.id)
    except Exception:
        logger.warning("[api] overrides-map read failed", exc_info=True)
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    out: list[dict] = []
    for r in rows:
        chat_id = int(r["chat_id"])
        role = r["chat_role"]
        if chat_params.is_dm_scope(chat_id):
            # F-14: DM-скоуп — только свои ЛС; чужие ЛС не видит никто.
            if chat_id != user.id:
                continue
            access, is_dm = "dm", True
        else:
            if ctx.is_global_admin:
                access, is_dm = "global_admin", False
            elif role in (roles_srv.ROLE_LOCAL_ADMIN,
                          roles_srv.ROLE_MODERATOR):
                access, is_dm = role, False
            else:
                continue    # чужой чат без гранта — настройки не утекают
        overrides = r["overrides"]
        if isinstance(overrides, str):
            try:
                overrides = json.loads(overrides)
            except ValueError:
                continue
        if not isinstance(overrides, dict):
            continue
        title: str | None = None    # лениво: только если ключ виден
        for okey, raw in overrides.items():
            if key is not None and okey != key:
                continue
            spec = get_by_pg_key(okey)
            # Каталог-фильтр: в popover живут только per_chat-ключи;
            # легаси-мусор (не per_chat/hidden/секреты) в chat_params
            # наружу не отдаём.
            if spec is None or spec.hidden or not spec.per_chat:
                continue
            if spec.category == CATEGORY_KEYS:
                continue   # defense-in-depth: секреты через overrides не ходят
            if title is None:
                if is_dm:
                    title = "Личные сообщения"
                else:
                    try:
                        info = await chat_display_info(chat_id)
                    except Exception:
                        info = {}
                    title = info.get("title") or f"Чат {chat_id}"
            value = raw
            if spec.secret:
                value = _mask_secret(value, user.id, okey, cache)
            out.append({"key": okey, "chat_id": chat_id,
                        "chat_title": title, "value": value,
                        "source": "chat", "access": access,
                        "is_dm": is_dm})
    out.sort(key=lambda it: (it["key"], it["chat_id"]))
    # Гейт «не-админ → 403»: либо есть админ-доступ вообще (global admin /
    # moderator+ / custom с правами — can_access_chat), либо пользователь
    # видит хотя бы свой chat-grant/свои ЛС (иначе список пуст и прав нет).
    if not access_srv.can_access_chat(ctx) and not out:
        raise HTTPException(status_code=403, detail="нет доступа")
    return {"key": key, "items": out}


def _same_global_value(a, b) -> bool:
    """F0.1 (D-409-3): равенство значений глобального ключа (без секретов —
    только сравнение; наружу значения не отдаются)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if a == b:
        return True
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return float(a) == float(b)
    try:
        return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    except Exception:
        return False


async def _post_config_global(request: Request, payload: ConfigUpdateRequest,
                              user: WebAppUser) -> dict:
    """Глобальный путь (no X-Chat-Id).

    F0.1 (ADR-1025-2 D-409-3): ДВА прохода — сперва ПОЛНАЯ валидация всего
    пакета (права/типизация/опции/промпты), затем per-key optimistic-проверка
    (если клиент прислал `updated_at` для ключа) и АТОМАРНАЯ запись через
    `cache.set_many` (одна транзакция). Несовпадение версии при совпадающем
    значении → `revalidated`; при отличающемся → 409 `conflicting`."""
    cache: ConfigCache = get_cache(request)
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    # QRNG P1 (arch D8, `QAN-REC-RBAC-01/02`): ключи подключения провайдера —
    # операция провайдера, а не «просмотр секрета»: запись/удаление только
    # global admin. Право `key.keys.random_quantum_*` (`can_view_key_value`)
    # такие операции больше не открывает; новая матрица ролей не вводится.
    from services import mca_random_source as _random_source
    prepared: list[dict] = []
    # ── Проход 1: валидация ВСЕГО пакета ДО любой записи ───────────────────
    for item in payload.items:
        spec = get_by_pg_key(item.key)
        if spec is not None and spec.hidden:
            # ASAP-3.2 (§102/§124): скрытые ключи не редактируются вручную
            # (значение — через соответствующий модуль, напр.
            # POST /api/cover/select для выбора стиля).
            raise HTTPException(
                status_code=422,
                detail=f"{item.key}: значение задаётся в соответствующем "
                       "разделе Mini App, а не вручную")
        if spec is None or spec.category is None:
            raise HTTPException(status_code=422,
                                detail=f"неизвестный ключ: {item.key}")
        mode = (item.mode or "set").strip().lower()
        if mode not in ("set", "inherit"):
            raise HTTPException(status_code=422,
                                detail=f"{item.key}: неизвестный режим "
                                       f"записи: {item.mode!r}")
        if spec.category == CATEGORY_KEYS:
            if item.key in _random_source.PROVIDER_KEY_SETTINGS:
                if not user_is_global_admin(cache, user.id):
                    raise HTTPException(
                        status_code=403,
                        detail=f"{item.key}: операция провайдера — только для "
                               "глобального админа")
                allowed = True
            elif chat_keys.is_global_secret(item.key):
                # Паритет с PUT /api/config/keys/own (scope=global): глобальный
                # секрет-провайдер правит только глобальный администратор.
                if not user_is_global_admin(cache, user.id):
                    raise HTTPException(
                        status_code=403,
                        detail=f"{item.key}: глобальный секрет — только для "
                               "глобального администратора")
                allowed = True
            else:
                allowed = can_view_key_value(cache, user.id, item.key)
        else:
            allowed = can_edit_param(cache, user.id, item.key)
        if not allowed:
            raise HTTPException(status_code=403,
                                detail=f"нет права на {item.key}")
        if mode == "inherit":
            if item.key not in _GLOBAL_RANDOM_RESET_KEYS:
                raise HTTPException(
                    status_code=422,
                    detail=f"{item.key}: сброс к наследованию недоступен")
            prepared.append({"key": item.key, "value": None,
                             "category": spec.category, "mode": "inherit",
                             "token": getattr(item, "updated_at", None)})
            continue
        try:
            value = _coerce_value(spec, item.value)
            value = _validate_canonical_config_value(item.key, value)
        except ValueError as exc:
            raise HTTPException(status_code=422,
                                detail=f"{item.key}: {exc}")
        if spec.secret or spec.category == CATEGORY_KEYS:
            _reject_secret_mask_value(item.key, value)
        # P5B-R2: key/CRN/instance вводятся как значения без ведущих/хвостовых
        # пробелов; whitespace-only — это пустое значение (clear/reset), а не
        # "configured". Иначе пробел сохранялся бы как секрет/instance.
        if item.key in (_random_source.SETTING_IBM_KEY,
                        _random_source.SETTING_IBM_CRN,
                        _random_source.SETTING_IBM_INSTANCE):
            value = str(value or "").strip()
        # P5B: форма защищённых IBM-полей проверяется ДО записи/сети. Пустое
        # значение — ЯВНОЕ удаление/сброс (как у остальных провайдеров):
        # очищаем секрет/поле, а не 422. Точную валидность непустого значения
        # подтверждает только ответ IBM.
        if item.key == _random_source.SETTING_IBM_KEY:
            text = str(value or "").strip()
            if text:
                shape = _random_source.ibm_key_shape_error(text)
                if shape is not None:
                    raise HTTPException(
                        status_code=422,
                        detail=f"{item.key}: форма ключа IBM не распознана "
                               f"({shape})")
        elif item.key == _random_source.SETTING_IBM_CRN:
            shape = _random_source.ibm_crn_shape_error(value)
            if shape is not None:
                raise HTTPException(
                    status_code=422,
                    detail=f"{item.key}: форма CRN IBM не распознана "
                           f"({shape})")
        elif item.key == _random_source.SETTING_IBM_INSTANCE:
            text = str(value or "").strip()
            if text:
                shape = _random_source.ibm_instance_shape_error(text)
                if shape is not None:
                    raise HTTPException(
                        status_code=422,
                        detail=f"{item.key}: форма instance IBM не распознана "
                               f"({shape})")
        elif item.key == _random_source.SETTING_IBM_REGION:
            text = str(value or "").strip()
            if text and (len(text) > 32 or any(
                    not (ch.isalnum() or ch in "-_") for ch in text)):
                raise HTTPException(
                    status_code=422,
                    detail=f"{item.key}: форма региона IBM не распознана")
        elif item.key == _random_source.SETTING_IBM_CHANNEL:
            text = str(value or "").strip()
            if text and text != _random_source.IBM_CHANNEL:
                raise HTTPException(
                    status_code=422,
                    detail=f"{item.key}: канал IBM не разрешён: {text[:32]}")
        # Раунд 10.4 (B-9): select-виджет — значение из набора опций
        if spec.widget == "select" and spec.select_options                 and value not in spec.select_options:
            raise HTTPException(
                status_code=422,
                detail=f"{item.key}: недопустимая опция: {value!r}")
        if spec.type == "str" and spec.category in (CATEGORY_PROMPTS,
                                                    CATEGORY_CONTENT):
            if not isinstance(value, str) or not value.strip():
                raise HTTPException(
                    status_code=422,
                    detail=f"{item.key}: промпт не может быть пустым")
        _meme_template_guard(item.key, value)
        prepared.append({"key": item.key, "value": value,
                         "category": spec.category, "mode": "set",
                         "token": getattr(item, "updated_at", None)})
    if not prepared:
        raise HTTPException(status_code=422, detail="items пуст")
    # P0 25.12.2026: сохранённый секрет прежнего провайдера не передаётся
    # новому хосту. Смена base_url без нового ключа в ТОМ ЖЕ атомарном пакете
    # → явная ошибка до любой записи (пользователь вводит ключ для нового
    # сервера либо очищает прежний).
    from services import provider_routing as _provider_routing
    batch_values = {entry["key"]: entry["value"] for entry in prepared
                    if entry.get("mode") == "set"}
    from services import youtube_transcript_engine as youtube
    proxy_changed = any(k in batch_values for k in youtube.PROXY_FIELDS)
    if proxy_changed:
        try:
            youtube.proxy_settings(batch_values, read=cache.get)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if batch_values:
        host_conflicts = _provider_routing.legacy_host_change_conflicts(
            batch_values, hot_get=cache.get)
        if host_conflicts:
            first = host_conflicts[0]
            if first["key"] not in batch_values:
                slot = 2 if first["key"] == "models.embedding_fallback2_base_url" else 1
                raise HTTPException(
                    status_code=422,
                    detail=(f"Запасная модель {slot} унаследует другой сервер. "
                            "Укажите для неё новый API-ключ или отзовите "
                            "сохранённый ключ."))
            raise HTTPException(
                status_code=422,
                detail=("Адрес сервера изменён на другой хост — укажите новый "
                        "API-ключ для нового сервера. Сохранённый ключ не "
                        "передаётся другому получателю."))
    global_secret_old: dict[str, object] = {}
    for entry in prepared:
        if (entry.get("mode") == "set"
                and entry.get("category") == CATEGORY_KEYS
                and chat_keys.is_global_secret(entry["key"])):
            try:
                global_secret_old[entry["key"]] = cache.get(entry["key"])
            except Exception:
                global_secret_old[entry["key"]] = None
    # QRNG P3 (arch D4/D5): кросс-полевой инвариант селектора проверяется на
    # ИТОГОВОМ состоянии пакета ДО атомарной записи (primary ∉ fallback_order).
    reset_selector_keys = frozenset(
        e["key"] for e in prepared if e.get("mode") == "inherit")
    _random_selector_guard(cache, prepared,
                           removed_keys=reset_selector_keys)
    # ── Проход 2: per-key optimistic + атомарная запись пакета ─────────────
    # §3.5: промптные ключи пишутся ЕДИНЫМ журнальным слоем (одна транзакция,
    # all-or-nothing по промптам) и ДО остальных настроек; непромптные —
    # прежним путём байт-в-байт.
    prompt_items = []
    for entry in prepared:
        spec_block = _prompt_block_for_key(entry["key"])
        if spec_block is None:
            continue
        prompt_items.append(prompt_policy.PromptWriteItem(
            block_id=spec_block.block_id, text=str(entry["value"]),
            expected_updated_at=entry["token"]))
    to_write: list[tuple[str, object, str]] = []
    to_remove: list[str] = []
    updated: list[str] = []
    conflicting: list[dict] = []
    revalidated = False
    tokens_used = False
    prompt_result: dict = {}
    for entry in prepared:
        if _prompt_block_for_key(entry["key"]) is not None:
            tokens_used = tokens_used or entry["token"] is not None
            continue                     # промпт — ниже, единым слоем
        if entry.get("mode") == "inherit":
            to_remove.append(entry["key"])
            updated.append(entry["key"])
            continue
        token = entry["token"]
        if token is None:
            to_write.append((entry["key"], entry["value"], entry["category"]))
            updated.append(entry["key"])
            continue
        tokens_used = True
        try:
            current_token = cache.get_updated_at(entry["key"])
        except Exception:
            current_token = None
        if current_token == token:
            to_write.append((entry["key"], entry["value"], entry["category"]))
            updated.append(entry["key"])
            continue
        # Токен устарел: D-409-1 — значение уже на сервере?
        try:
            current = cache.get(entry["key"])
        except Exception:
            current = None
        if _same_global_value(current, entry["value"]):
            revalidated = True                 # уже применено → успех
            updated.append(entry["key"])
        else:
            # M-3 (ревью, R17): для секретных ключей (keys.*) НЕ возвращаем
            # сырое серверное значение — только признак конфликта/маску.
            conflict_item = {"key": entry["key"],
                             "your_value": entry["value"]}
            entry_spec = param_catalog.get_by_pg_key(entry["key"])
            if (entry["category"] == CATEGORY_KEYS
                    or (entry_spec is not None and entry_spec.secret)):
                conflict_item["your_value"] = None
                conflict_item["server_value"] = None
                conflict_item["secret"] = True
            else:
                conflict_item["server_value"] = current
            conflicting.append(conflict_item)
    if conflicting:
        raise HTTPException(
            status_code=409,
            detail={"code": "conflict", "current_updated_at": None,
                    "conflicting": conflicting, "applied": []})
    if prompt_items:
        # Первый этап: промпты. Сбой журнала → 503, остальное НЕ пишется.
        prompt_result = await _write_prompt_items(
            cache, prompt_items, scope="global", actor=user.id,
            reason="owner_edit",
            operation_id=getattr(payload, "operation_id", None))
        for key in prompt_result["applied"] + prompt_result["skipped_same"]:
            if key not in updated:
                updated.append(key)
    if to_write or to_remove:
        try:
            set_many = getattr(cache, "set_many", None)
            if set_many is not None:
                await set_many(to_write, removed=tuple(to_remove))
            elif to_remove:
                raise ConfigCacheUnavailableError(
                    "кэш не поддерживает атомарный сброс к наследованию")
            else:
                # Совместимость с лёгкими кэшами-двойниками без пакета.
                for key, value, category in to_write:
                    await cache.set(key, value, category)
        except Exception as exc:
            # §3.5: второй этап упал — честный частичный отчёт: промптные
            # ключи уже сохранены (журнальная транзакция закоммичена),
            # непромптные — отклонены. «Сохранено» ни для чего не выдумываем.
            logger.warning("[api] config global: пакет настроек не сохранён | "
                           "keys=%s", [row[0] for row in to_write],
                           exc_info=True)
            raise HTTPException(
                status_code=503,
                detail={"code": "partial_save",
                        "message": "Промпты сохранены, настройки — нет: "
                                   "PostgreSQL недоступен (R6)",
                        "applied": list(prompt_result.get("applied") or []),
                        "rejected": [{"key": row[0],
                                      "reason": type(exc).__name__}
                                     for row in to_write],
                        "prompt_snapshots":
                            list(prompt_result.get("prompt_snapshots") or [])})
    if global_secret_old:
        # F11 паритет: глобальный секрет, сохранённый атомарным пакетом
        # /api/config, получает тот же аудит (fail-open), что и safe-эндпоинт.
        for gkey, old_value in global_secret_old.items():
            if gkey not in updated:
                continue
            try:
                await chat_keys.record_global_secret_audit(
                    getattr(cache, "pg", None), gkey, user.id, old_value,
                    batch_values.get(gkey, ""))
            except Exception:
                logger.warning(
                    "[api] global secret audit failed — fail-open | key=%s",
                    gkey, exc_info=True)
    for key in updated:
        logger.info("[api] config updated | key=%s | by=%s", key, user.id)
    # R10.9-4 (F5 round1014): смена base_url/model/key → health переспрашивается.
    _invalidate_provider_health(updated)
    if proxy_changed:
        youtube.invalidate_proxy_health()
    out: dict = {"updated": updated}
    masks = {k: _mask_secret(cache.get(k), user.id, k, cache) for k in updated
             if (spec := param_catalog.get_by_pg_key(k)) and spec.secret}
    if masks:
        out['secret_states'] = masks
    if to_remove:
        out["inherit"] = sorted(to_remove)
    if tokens_used:
        # Аддитивно (R16): поле появляется только при per-key-токенах —
        # базовая форма ответа `{"updated": [...]}` не меняется.
        out["revalidated"] = revalidated
    snapshots = list(prompt_result.get("prompt_snapshots") or [])
    if snapshots:
        out["prompt_snapshots"] = snapshots
    skipped = list(prompt_result.get("skipped_same") or [])
    if skipped:
        out["skipped_same"] = skipped
    return out


# ── Admins ──────────────────────────────────────────────────────────────────

_ACL_LOCK_STATE_ATTR = "acl_mutation_lock"


def _acl_mutation_lock(request: Request) -> asyncio.Lock:
    """MOD-ACL-UX-01 M4C S2: сериализация ACL-мутаций (per-app + loop).

    Guard «снимок → проверка → запись → reload» неатомарен: две
    одновременные self-демоции проходят проверку по одному снимку и обе
    дают 0 администраторов. Lock создаётся лениво на `app.state` (не
    module-global: asyncio.Lock привязан к event loop, общий глобал ломал
    бы тесты и второй app) и пересоздаётся при смене loop.
    Один процесс — достаточная атомарность (deploy-preflight по контракту
    §4.6/S3); multi-process требует PostgreSQL advisory lock — отдельное
    решение, здесь не вводится.
    """
    loop = asyncio.get_running_loop()
    cached = getattr(request.app.state, _ACL_LOCK_STATE_ATTR, None)
    if isinstance(cached, tuple) and cached[0] is loop:
        return cached[1]
    lock = asyncio.Lock()
    setattr(request.app.state, _ACL_LOCK_STATE_ATTR, (loop, lock))
    return lock


def _role_revision_of(role_name: str, role: dict | None) -> str:
    """C3: ревизия из cache-снимка — одна функция для GET/POST/DELETE."""
    role = role or {}
    return roles_srv.role_revision(
        role_name, role.get("permissions"), role.get("role_type"),
        bool(role.get("is_custom")))


def _role_conflict(reason: str, current_revision: str | None,
                   role: dict | None) -> HTTPException:
    current = None
    if role is not None:
        current = {
            "permissions": Permissions.from_dict(
                role.get("permissions")).to_dict(),
            "role_type": role.get("role_type"),
            "is_custom": bool(role.get("is_custom")),
        }
    return HTTPException(
        status_code=409,
        detail={"code": "conflict", "reason": reason,
                "current_revision": current_revision, "current": current})


@api_router.get("/admins")
async def get_admins(
    request: Request,
    user: Annotated[WebAppUser, Depends(requires_permission("access"))],
):
    """84.5 + F7: полные карточки (added_by/created_at; при деградации — null).

    10.10 (п.5, ADR-1010-3): копии строк обогащаются display_name/
    photo_file_id через global_user_display_info (bot.get_chat(user_id),
    RAM-TTL 1ч); fail-open — без бота/ошибки поля None, фронт покажет ID.
    Модель admins_full()/bot_admins не меняется, секретов не добавляем."""
    cache: ConfigCache = get_cache(request)
    rows = [dict(a) for a in cache.admins_full()]
    # MOD-ACL-UX-01 M4C C1: холодный старт без PG — честный 503, а не
    # «админов нет». Непустой кэш (runtime-снимок) по-прежнему 200.
    if not rows and not cache.admins() and not cache.pg_available:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    if rows:
        sem = asyncio.Semaphore(5)
        from web.api.avatars import global_user_display_info

        async def _enrich(row: dict) -> dict:
            async with sem:
                info = await global_user_display_info(int(row["telegram_id"]))
            row["display_name"] = info.get("display_name")
            row["photo_file_id"] = info.get("photo_file_id")
            return row

        rows = list(await asyncio.gather(*[_enrich(r) for r in rows]))
    return {"admins": rows}


@api_router.post("/admins")
async def post_admins(
    request: Request,
    payload: AdminUpsert,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """84.5: upsert; несуществующая роль → 422; added_by = текущий юзер.

    MOD-ACL-UX-01 M4C S1: мутация админов — только effective global admin."""
    cache: ConfigCache = get_cache(request)
    if payload.role_name not in cache.roles():
        raise HTTPException(status_code=422,
                            detail=f"несуществующая роль: {payload.role_name}")
    async with _acl_mutation_lock(request):
        # S2: I2/I1 по назначенным админам до записи (check-then-write в
        # одной критической секции). before — текущий cache-снимок.
        before_roles = cache.roles()
        before_admins = cache.admins()
        previous_role = before_admins.get(payload.telegram_id)
        if previous_role == payload.role_name:
            # C3: no-op — не пишем audit и не обновляем added_by (иначе
            # фантомная история «кто назначил» без реального изменения).
            return {"telegram_id": payload.telegram_id,
                    "role_name": payload.role_name, "unchanged": True}
        after_admins = dict(before_admins)
        after_admins[payload.telegram_id] = payload.role_name
        try:
            roles_srv.guard_admin_lockout(
                before_roles, before_admins, before_roles, after_admins)
        except RoleGuardError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))
        audit = acl_audit.build_event(
            entity=acl_audit.ENTITY_ADMIN,
            op=(acl_audit.OP_UPDATE if previous_role
                else acl_audit.OP_CREATE),
            telegram_id=payload.telegram_id,
            before=({"role_name": previous_role} if previous_role else None),
            after={"role_name": payload.role_name})
        try:
            await cache.upsert_admin(payload.telegram_id, payload.role_name,
                                     added_by=user.id, audit=audit,
                                     changed_by=user.id)
        except ConfigCacheUnavailableError:
            raise HTTPException(status_code=503,
                                detail="PostgreSQL недоступен (R6)")
    return {"telegram_id": payload.telegram_id, "role_name": payload.role_name}


@api_router.post("/admins/remove")
async def remove_admin(
    request: Request,
    payload: AdminRemove,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """84.5: {removed:true}; guard'ы: последний админ в списке → 409 (F8),
    последний wildcard/global админ → 409 (84.14.4 + M4C S2)."""
    cache: ConfigCache = get_cache(request)
    async with _acl_mutation_lock(request):
        target_role = cache.get_role(payload.telegram_id)
        if target_role is None:
            raise HTTPException(status_code=404, detail="админ не найден")
        before_admins = cache.admins()
        if len(before_admins) <= 1:
            # F8: нельзя оставить систему без единого админа вообще
            raise HTTPException(
                status_code=409,
                detail="нельзя удалить последнего админа")
        # S2: I2/I1 по назначенным админам — общий guard, а не только
        # inline-подсчёт wildcard (снятие wildcard с роли в post_roles
        # использует тот же mechanism).
        before_roles = cache.roles()
        after_admins = {
            telegram_id: role_name
            for telegram_id, role_name in before_admins.items()
            if telegram_id != payload.telegram_id
        }
        try:
            roles_srv.guard_admin_lockout(
                before_roles, before_admins, before_roles, after_admins)
        except RoleGuardError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))
        audit = acl_audit.build_event(
            entity=acl_audit.ENTITY_ADMIN, op=acl_audit.OP_DELETE,
            telegram_id=payload.telegram_id,
            before={"role_name": target_role}, after=None)
        try:
            removed = await cache.remove_admin(payload.telegram_id,
                                               audit=audit,
                                               changed_by=user.id)
        except ConfigCacheUnavailableError:
            raise HTTPException(status_code=503,
                                detail="PostgreSQL недоступен (R6)")
    return {"removed": removed}


# ── Roles ───────────────────────────────────────────────────────────────────

@api_router.get("/roles")
async def get_roles(
    request: Request,
    user: Annotated[WebAppUser, Depends(requires_permission("access"))],
):
    cache: ConfigCache = get_cache(request)
    # MOD-ACL-UX-01 M4C C1: пустой кэш при недоступном PG — 503, не пустой
    # список ролей. Seed/runtime-снимок (непустой кэш) остаётся 200.
    if not cache.roles() and not cache.pg_available:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    return {
        "roles": [
            {"role_name": name, "permissions": role["permissions"],
             "is_custom": role["is_custom"],
             # OD15/T-1141: role_type нужен UI, чтобы disabled-ить
             # rename/delete встроенных ролей (superuser — тоже).
             "role_type": role.get("role_type"),
             # C3: optimistic-ревизия для save/rename/delete (409).
             "revision": _role_revision_of(name, role)}
            for name, role in sorted(cache.roles().items())
        ]
    }


@api_router.post("/roles")
async def post_roles(
    request: Request,
    payload: RoleUpsert,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """84.14.4: upsert ЛЮБОЙ роли (включая системные); guard последней
    wildcard → 409; неизвестный id права → 422; is_custom — флаг
    происхождения (для новой роли из запроса/дефолт true, для существующей
    сохраняется).

    MOD-ACL-UX-01 M4C S1: мутация ролей — только effective global admin;
    S2: снятие wildcard не должно обнулять назначенных wildcard/global
    админов (I2/I1) — иначе role-edit lockout обходил бы role-level guard."""
    cache: ConfigCache = get_cache(request)
    try:
        validate_permissions(
            payload.permissions,
            known_sections=known_sections(),
            known_params=known_param_keys(),
            known_keys=known_secret_keys(),
            known_actions=ACTION_IDS,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if payload.create_only and payload.expected_revision is not None:
        raise HTTPException(status_code=422,
                            detail={"code": "ambiguous_tokens",
                                    "message": "create_only и "
                                               "expected_revision несовместимы"})

    new_perms = Permissions.from_dict(payload.permissions)
    async with _acl_mutation_lock(request):
        before_roles = cache.roles()
        existing = before_roles.get(payload.role_name)
        current_revision = (_role_revision_of(payload.role_name, existing)
                            if existing is not None else None)
        if payload.create_only and existing is not None:
            raise _role_conflict("role_exists", current_revision, existing)
        if payload.expected_revision is not None:
            if existing is None:
                # C3: токен не может ПЕРЕСОЗДАТЬ удалённую роль.
                raise _role_conflict("role_absent", None, None)
            if current_revision != payload.expected_revision:
                raise _role_conflict("revision_mismatch", current_revision,
                                     existing)
        if existing is not None:
            old_perms = Permissions.from_dict(existing["permissions"])
            if old_perms.wildcard and not new_perms.wildcard:
                try:
                    guard_last_wildcard(
                        {name: Permissions.from_dict(r["permissions"])
                         for name, r in before_roles.items()},
                        payload.role_name, new_perms)
                except RoleGuardError as exc:
                    raise HTTPException(status_code=exc.status_code,
                                        detail=str(exc))
            is_custom = bool(existing["is_custom"])   # сервер сохраняет флаг
        else:
            is_custom = (payload.is_custom
                         if payload.is_custom is not None else True)
        role_type = (existing or {}).get("role_type")
        new_revision = roles_srv.role_revision(
            payload.role_name, new_perms.to_dict(), role_type, is_custom)
        if existing is not None \
                and Permissions.from_dict(existing["permissions"]).to_dict() \
                == new_perms.to_dict():
            # C3: no-op по нормализованным правам — ни записи, ни audit,
            # ни сдвига ревизии (честный «сохранено» без следа).
            return {"role_name": payload.role_name,
                    "permissions": new_perms.to_dict(),
                    "is_custom": is_custom, "role_type": role_type,
                    "revision": current_revision, "unchanged": True}
        after_roles = dict(before_roles)
        after_roles[payload.role_name] = {
            "permissions": new_perms.to_dict(),
            "is_custom": is_custom,
            "role_type": role_type,
        }
        try:
            roles_srv.guard_admin_lockout(
                before_roles, cache.admins(), after_roles, cache.admins())
        except RoleGuardError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))
        if existing is None:
            audit = acl_audit.build_event(
                entity=acl_audit.ENTITY_ROLE, op=acl_audit.OP_CREATE,
                role_name=payload.role_name, before=None,
                after=acl_audit.permissions_snapshot(new_perms.to_dict()))
        else:
            audit = acl_audit.build_event(
                entity=acl_audit.ENTITY_ROLE, op=acl_audit.OP_UPDATE,
                role_name=payload.role_name,
                before=acl_audit.permissions_snapshot(
                    existing.get("permissions")),
                after=acl_audit.permissions_snapshot(new_perms.to_dict()))
            # Для update тело события — минимальный diff (§6.1): полные
            # снимки before/after нужны только create/delete.
            audit["before"] = None
            audit["after"] = acl_audit.permissions_diff(
                existing.get("permissions"), new_perms.to_dict())
        try:
            await cache.upsert_role(payload.role_name, new_perms.to_dict(),
                                    is_custom, audit=audit,
                                    changed_by=user.id)
        except ConfigCacheUnavailableError:
            raise HTTPException(status_code=503,
                                detail="PostgreSQL недоступен (R6)")
    logger.info("[api] role upserted | role=%s | by=%s", payload.role_name, user.id)
    return {"role_name": payload.role_name, "permissions": new_perms.to_dict(),
            "is_custom": is_custom, "role_type": role_type,
            "revision": new_revision}


# ── OD15/T-1141 (раунд 10.5): защита ролей при rename/delete ──────────────
_SUPERUSER_ROLE_NAMES = frozenset({"admin", "global_admin", "superuser"})


def _is_superuser_role(role_name: str, role: dict | None) -> bool:
    """superuser — абсолютная защита (OD15): никогда не rename/delete."""
    if role_name in _SUPERUSER_ROLE_NAMES:
        return True
    return bool(role and role.get("role_type") == "global_admin")


def _is_builtin_role(role: dict | None) -> bool:
    """Встроенные (role_type задан) — rename/delete запрещены (OD15)."""
    return bool(role and role.get("role_type"))


@api_router.delete("/roles/{role_name}")
async def delete_role_endpoint(
    request: Request,
    role_name: str,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
    expected_revision: str | None = Query(default=None),
):
    """OD15/T-1141: удалить пользовательскую роль. Superuser → 403;
    встроенные → 409; занятые (bot_admins) → 409; последняя wildcard → 409.

    MOD-ACL-UX-01 M4C S1: мутация роли — только effective global admin;
    S2: проверки и удаление — в критической секции ACL-мутаций.
    C3: expected_revision (ревизия цели) → 409 без удаления; audit — в той
    же транзакции."""
    cache: ConfigCache = get_cache(request)
    async with _acl_mutation_lock(request):
        role = cache.roles().get(role_name)
        if role is None:
            raise HTTPException(status_code=404,
                                detail=f"роль не найдена: {role_name}")
        current_revision = _role_revision_of(role_name, role)
        if expected_revision is not None \
                and expected_revision != current_revision:
            raise _role_conflict("revision_mismatch", current_revision, role)
        if _is_superuser_role(role_name, role):
            raise HTTPException(status_code=403,
                                detail="роль суперпользователя защищена")
        if _is_builtin_role(role):
            raise HTTPException(status_code=409,
                                detail="встроенную роль нельзя удалить")
        used = await cache.role_usage(role_name)
        if used:
            raise HTTPException(
                status_code=409,
                detail=f"роль назначена {used} админ(ам) — сначала переназначьте")
        try:
            guard_last_wildcard(
                {n: Permissions.from_dict(r["permissions"])
                 for n, r in cache.roles().items()},
                role_name, None)
        except RoleGuardError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))
        audit = acl_audit.build_event(
            entity=acl_audit.ENTITY_ROLE, op=acl_audit.OP_DELETE,
            role_name=role_name,
            before=acl_audit.permissions_snapshot(role.get("permissions")),
            after=None)
        try:
            removed = await cache.delete_role(role_name, audit=audit,
                                              changed_by=user.id)
        except ConfigCacheUnavailableError:
            raise HTTPException(status_code=503,
                                detail="PostgreSQL недоступен (R6)")
    if not removed:
        raise HTTPException(status_code=404, detail=f"роль не найдена: {role_name}")
    logger.info("[api] role deleted | role=%s | by=%s | audit=role",
                role_name, user.id)
    return {"removed": True, "role_name": role_name}


@api_router.post("/roles/{role_name}/rename")
async def rename_role_endpoint(
    request: Request,
    role_name: str,
    payload: RoleRename,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """OD15/T-1141: переименовать пользовательскую роль (каскад — в
    ConfigCache.rename_role). Superuser → 403; встроенные → 409;
    имя занято → 409.

    MOD-ACL-UX-01 M4C S1: мутация роли — только effective global admin;
    S2: проверки и rename — в критической секции ACL-мутаций."""
    cache: ConfigCache = get_cache(request)
    async with _acl_mutation_lock(request):
        role = cache.roles().get(role_name)
        if role is None:
            raise HTTPException(status_code=404,
                                detail=f"роль не найдена: {role_name}")
        current_revision = _role_revision_of(role_name, role)
        if payload.expected_revision is not None \
                and payload.expected_revision != current_revision:
            raise _role_conflict("revision_mismatch", current_revision, role)
        if _is_superuser_role(role_name, role):
            raise HTTPException(status_code=403,
                                detail="роль суперпользователя защищена")
        if _is_builtin_role(role):
            raise HTTPException(status_code=409,
                                detail="встроенную роль нельзя переименовать")
        new_name = payload.new_name.strip()
        if not new_name:
            raise HTTPException(status_code=422, detail="пустое новое имя")
        if new_name != role_name and new_name in cache.roles():
            raise HTTPException(status_code=409,
                                detail=f"роль уже существует: {new_name}")
        if new_name == role_name:
            return {"role_name": role_name, "old_name": role_name,
                    "renamed": False, "revision": current_revision}
        audit = acl_audit.build_event(
            entity=acl_audit.ENTITY_ROLE, op=acl_audit.OP_RENAME,
            role_name=role_name, before={"role_name": role_name},
            after={"role_name": new_name})
        try:
            await cache.rename_role(role_name, new_name, audit=audit,
                                    changed_by=user.id)
        except ConfigCacheUnavailableError:
            raise HTTPException(status_code=503,
                                detail="PostgreSQL недоступен (R6)")
        new_revision = roles_srv.role_revision(
            new_name, role.get("permissions"), role.get("role_type"),
            bool(role.get("is_custom")))
    logger.info("[api] role renamed | old=%s | new=%s | by=%s | audit=role",
                role_name, new_name, user.id)
    return {"role_name": new_name, "old_name": role_name, "renamed": True,
            "revision": new_revision}


@api_router.get("/roles/tree")
async def get_roles_tree(
    request: Request,
    user: Annotated[WebAppUser, Depends(requires_permission("access"))],
    role_name: str | None = Query(default=None),
):
    """84.14.4 (бэкенд-часть T-640): дерево доступных прав из param_catalog +
    ACTIONS_TREE; checked — отметки прав роли (для чекбокс-конструктора)."""
    cache: ConfigCache = get_cache(request)
    # MOD-ACL-UX-01 M4C C1: холодный 503 раньше 404 — иначе «роли нет» при
    # недоступном PG неотличимо от реального отсутствия роли.
    if not cache.roles() and not cache.pg_available:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    target_perms: Permissions | None = None
    if role_name:
        target_perms = cache.get_permissions(role_name)
        if target_perms is None:
            raise HTTPException(status_code=404,
                                detail=f"роль не найдена: {role_name}")

    def checked(required: str) -> bool:
        if target_perms is None:
            return False
        return match_permission(target_perms, required)

    sections = []
    for category in CATEGORIES:
        specs = param_catalog.by_category(category)
        if not specs:
            continue
        params = []
        keys = []
        for spec in sorted(specs, key=lambda s: s.pg_key):
            node = {"key": spec.pg_key, "title": spec.title_ru,
                    "type": spec.type, "secret": spec.secret,
                    "checked": checked(f"param.{spec.pg_key}")}
            if category == CATEGORY_KEYS:
                node["checked"] = checked(f"key.{spec.pg_key}")
                keys.append(node)
            else:
                params.append(node)
        sections.append({
            "id": category,
            "title": _category_title(category),
            "checked": checked(f"section.{category}"),
            "params": params,
            "keys": keys,
        })
    sections.append({
        "id": "access",
        "title": _ACCESS_SECTION_TITLE,
        "checked": checked("section.access"),
        "params": [],
        "keys": [],
    })
    actions = [
        {"id": action["id"], "title": action["title"],
         "checked": checked(f"action.{action['id']}")}
        for action in ACTIONS_TREE
    ]
    return {"sections": sections, "actions": actions}


# ── Info («Как это работает», 84.13) ────────────────────────────────────────

@api_router.get("/info")
async def get_info(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """84.13.4: публичный (TMA-auth, ЛЮБАЯ роль, без requires_permission).
    F2 10.16 (аддитивно, ADR-1016-3): + `canon_version`/`canon_current_version`/
    `canon_drift` (drift=true — текст не совпадает с код-каноном; UI-подсказка
    для force-reset). Существующие поля не меняются."""
    from services.info_service import (
        INFO_CANON_VERSION,
        canon_drift,
    )

    cache: ConfigCache = get_cache(request)
    value = cache.get(_INFO_KEY)
    if isinstance(value, dict):
        html = value.get("html", "")
        return {
            "key": _INFO_KEY,
            "html": html,
            "updated_at": value.get("updated_at"),
            "updated_by": value.get("updated_by"),
            "canon_version": value.get("canon_version"),
            "canon_current_version": INFO_CANON_VERSION,
            "canon_drift": canon_drift(html),
        }
    return {"key": _INFO_KEY, "html": value or "", "updated_at": None,
            "updated_by": None, "canon_version": None,
            "canon_current_version": INFO_CANON_VERSION,
            "canon_drift": canon_drift(value if isinstance(value, str) else None)}


@api_router.post("/info")
async def post_info(
    request: Request,
    payload: InfoUpdate,
    user: Annotated[WebAppUser, Depends(requires_permission("edit_info"))],
):
    """84.13.4: право edit_info (по сиду — только admin через wildcard);
    лимит 32768 (прецедент _RICH_TEXT_LIMIT 53.3); пусто → 422.
    F2 10.16 (ADR-1016-3 §4): запись **PG-only** через InfoService.save_text()
    (tracked `info_text.md` НЕ пишется — pull не блокируется). F18/F2:
    PG down → 503 (локально-только НЕ пишем)."""
    cache: ConfigCache = get_cache(request)
    html = payload.html
    if not html.strip():
        raise HTTPException(status_code=422, detail="html пуст")
    if len(html) > _RICH_TEXT_LIMIT:
        raise HTTPException(status_code=422,
                            detail=f"html превышает {_RICH_TEXT_LIMIT} символов")
    if not cache.pg_available:
        # F18: без PG значение не персистентно — честный 503
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    try:
        from services.info_service import InfoService
        value = await InfoService().save_text(html, updated_by=user.id, cache=cache)
    except ConfigCacheUnavailableError:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    except Exception:
        logger.exception("[api] info save failed | by=%s", user.id)
        raise HTTPException(status_code=500, detail="сохранение не удалось")
    logger.info("[api] info updated | by=%s | chars=%d", user.id, len(html))
    return {"key": _INFO_KEY, "updated_at": value["updated_at"],
            "updated_by": user.id}


@api_router.post("/info/reset-canon")
async def post_info_reset_canon(
    request: Request,
    user: Annotated[WebAppUser, Depends(requires_permission("edit_info"))],
):
    """F2 10.16 (ADR-1016-3 §3): явный force-reset «Гайда по фичам» к код-канону.
    RBAC `edit_info` (как /api/info); текущий текст бэкапится в `prev_html` +
    `prev_updated_at`, аудит — `updated_by`/`updated_at` (R16/R17).
    PG down → 503. Ответ: `{canon_version, updated_at, updated_by}`."""
    from services.info_service import InfoService

    cache: ConfigCache = get_cache(request)
    if not cache.pg_available:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    try:
        value = await InfoService().reset_canon(updated_by=user.id, cache=cache)
    except ConfigCacheUnavailableError:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    except Exception:
        logger.exception("[api] info canon reset failed | by=%s", user.id)
        raise HTTPException(status_code=500, detail="сброс к канону не удался")
    logger.info("[api] info canon reset | by=%s | version=%s",
                user.id, value.get("canon_version"))
    return {"key": _INFO_KEY, "canon_version": value.get("canon_version"),
            "updated_at": value.get("updated_at"), "updated_by": user.id}


# ── F6 (10.14): гайд по возможностям (Markdown, PG-only) ─────────────────────

@api_router.get("/info/guide")
async def get_info_guide(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """F6 (spec §2.3): TMA-auth, ЛЮБАЯ роль. PG down/нет ключа → код-канон
    (сид-файл) или пусто — fail-open, всегда 200."""
    from services.info_service import InfoService

    guide = InfoService().get_guide()
    return {"key": _GUIDE_KEY, **guide}


@api_router.get("/info/guide/backup")
async def get_info_guide_backup(
    request: Request,
    user: Annotated[WebAppUser, Depends(requires_permission("edit_info"))],
):
    """F9 10.23 (review iter2): бэкап прежней ревизии гайда — ТОЛЬКО под RBAC
    `edit_info` (принцип наименьших привилегий: там может лежать неопубликованный
    черновик владельца). Публичный `GET /api/info/guide` бэкап НЕ отдаёт.
    Fail-open, всегда 200; нет бэкапа → оба поля None (R16/R17)."""
    from services.info_service import InfoService

    return {"key": _GUIDE_KEY, **InfoService().get_guide_backup()}


@api_router.post("/info/guide")
async def post_info_guide(
    request: Request,
    payload: GuideUpdate,
    user: Annotated[WebAppUser, Depends(requires_permission("edit_info"))],
):
    """F6 (spec §2.3): право edit_info (как /api/info); пусто → 422;
    > _GUIDE_LIMIT → 422; PG down → 503. Запись через InfoService.save_guide
    (единственная точка записи)."""
    cache: ConfigCache = get_cache(request)
    markdown = payload.markdown
    if not markdown.strip():
        raise HTTPException(status_code=422, detail="markdown пуст")
    if len(markdown) > _GUIDE_LIMIT:
        raise HTTPException(
            status_code=422,
            detail=f"markdown превышает {_GUIDE_LIMIT} символов")
    if not cache.pg_available:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    try:
        from services.info_service import InfoService
        value = await InfoService().save_guide(markdown, updated_by=user.id)
    except ConfigCacheUnavailableError:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    except Exception:
        logger.exception("[api] guide save failed | by=%s", user.id)
        raise HTTPException(status_code=500, detail="сохранение не удалось")
    logger.info("[api] guide updated | by=%s | chars=%d", user.id, len(markdown))
    return {"key": _GUIDE_KEY, "updated_at": value["updated_at"],
            "updated_by": user.id}


@api_router.post("/info/guide/reset")
async def post_info_guide_reset(
    request: Request,
    user: Annotated[WebAppUser, Depends(requires_permission("edit_info"))],
):
    """F9 10.23 (ADR-1023-9 Decision 6): явный force-reset «Гайда по
    возможностям» к код-канону (сид-файл). RBAC `edit_info` (как /api/info/guide);
    прежний текст бэкапится в `prev_markdown`/`prev_updated_at`, аудит —
    `updated_by`/`updated_at` (R16/R17). PG down / нет канона → 503.
    Ответ: `{guide_version, updated_at, updated_by}`. Аддитивно (R16)."""
    from services.info_service import InfoService

    cache: ConfigCache = get_cache(request)
    if not cache.pg_available:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    try:
        value = await InfoService().reset_guide(updated_by=user.id, cache=cache)
    except ConfigCacheUnavailableError:
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    except Exception:
        logger.exception("[api] guide canon reset failed | by=%s", user.id)
        raise HTTPException(status_code=500, detail="сброс гайда к канону не удался")
    logger.info("[api] guide canon reset | by=%s | version=%s",
                user.id, value.get("guide_version"))
    return {"key": _GUIDE_KEY, "guide_version": value.get("guide_version"),
            "updated_at": value.get("updated_at"), "updated_by": user.id,
            "prev_markdown": value.get("prev_markdown"),
            "prev_updated_at": value.get("prev_updated_at")}


def _category_title(category: str) -> str:
    return {
        "prompts": "Промпты",
        "models": "Модели и провайдеры",
        "keys": "API-ключи",
        "limits": "Лимиты и кулдауны",
        "flags": "Флаги модулей",
        "reactions": "Реакции и персоны",
        "content": "Контент",
        "memory": "Память",
        "temporal": "Временной фактчек",
    }.get(category, category)


# ── Status (84.11.4, T-631): публично для любого валидного TMA-юзера ────────

@api_router.get("/status")
async def get_status(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Сводка bot/server/llm/uptime. БЕЗ requires_permission (84.11 —
    RBAC-исключение); ключи LLM — только configured/last4 для global admin,
    {configured} для остальных (фикс S2, F-7 §1.2-2). X-Chat-Id (опц.) —
    F-9 §6 телеметрия PERMsoc для контекста чата."""
    from services.status_service import status
    from services import roles as roles_srv
    cache: ConfigCache = get_cache(request)
    chat_id = _chat_id_or_none(x_chat_id)
    ctx = None
    try:
        ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    except Exception:
        ctx = None
    # MCA-10a (ADR-1028-14 D9): журнал draw блока «Источник случайности» —
    # в рамках прав на чат (RBAC-проверка существующим `can_access_chat`;
    # без доступа/контекста журнал не отдаётся, состояние источника — да).
    chat_scope_allowed = bool(
        chat_id is None or (ctx is not None
                            and access_srv.can_access_chat(ctx, chat_id)))
    return await status.build_snapshot(
        cache, ctx=ctx, chat_id=chat_id, chat_scope_allowed=chat_scope_allowed)


@api_router.get("/status/summary")
async def get_status_summary(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Fast status projection from existing metrics (no live provider probes,
    no heavy diagnostics). Preserves /api/status contract and masking; the
    full snapshot remains available separately. The lightweight read-only
    random block is included so Random settings does not wait for a slow
    full status cold start."""
    from services.status_service import status
    from services import roles as roles_srv
    cache: ConfigCache = get_cache(request)
    chat_id = _chat_id_or_none(x_chat_id)
    ctx = None
    try:
        ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    except Exception:
        ctx = None
    chat_scope_allowed = bool(
        chat_id is None or (ctx is not None
                            and access_srv.can_access_chat(ctx, chat_id)))
    snapshot = await status.build_snapshot(
        cache, ctx=ctx, chat_id=chat_id,
        chat_scope_allowed=chat_scope_allowed, quick=True,
        include_random=True)
    # Projection marker belongs only to the summary endpoint; the existing
    # /api/status response contract stays unchanged.
    snapshot["projection"] = "summary"
    return snapshot


@api_router.get("/status/key-history")
async def get_status_key_history(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """B1/OD8 + OD12/OD19 (T-1128/T-1129/T-1140): история доступности ключей.

    Только allowlist-поля (R17/leak-safety): module_id/module_title/provider/
    model/samples[{ts,ok,http_status}] + version/generated_at. Сырые ключи,
    Authorization, base_url с credentials, last4 — НЕ отдаются.
    """
    from services.status_service import key_history
    return key_history.api_payload()


# D-5 (ревью Батча E): TTL-кэш тяжёлой диагностики медиа (COUNT + обход ФС).
_MEDIA_HEALTH_TTL = 120.0
_media_health_cache: dict = {}          # chat_id -> (db, ts, payload)


def _media_health_cached(db, chat_id):
    entry = _media_health_cache.get(chat_id)
    if entry is not None:
        c_db, ts, payload = entry
        if c_db is db and (time.monotonic() - ts) < _MEDIA_HEALTH_TTL:
            return payload
    return None


def _media_health_store(db, chat_id, payload) -> None:
    _media_health_cache[chat_id] = (db, time.monotonic(), payload)


@api_router.get("/status/media-health")
async def get_status_media_health(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """F6 (ADR-1019-5 D3, R16): рассинхрон ФС↔БД медиа-файлов.

    Аддитивный блок «Сводки»: ТОЛЬКО числа и хвосты имён (`photos/file_*.jpg`)
    — строка `<bot_id>:<token>` и абсолютные пути не отдаются (R17).
    Fail-open: нет БД/бота/ошибка → нулевые счётчики (не 500).

    D-5 (ревью Батча E): результат TTL-кэшируется (120с на chat_id), чтобы
    `COUNT(*) … media_type IN (…)` и обход диска не выполнялись на каждом
    запросе. `reliable=false`/`basis='text_scan'` — honest-контракт (D-4):
    missing/orphan — эвристика по тексту, а не точный рассинхрон."""
    from services import lore_runtime, media_integrity, web_runtime
    chat_id = _chat_id_or_none(x_chat_id)
    db = lore_runtime.get_lore_db()
    if db is None:
        return {"available": False}
    cached = _media_health_cached(db, chat_id)
    if cached is not None:
        return {"available": True, **cached}
    audit = await media_integrity.audit_media_files(
        db, web_runtime.get_web_bot(), chat_id=chat_id)
    _media_health_store(db, chat_id, audit)
    return {"available": True, **audit}


# ── SELF-DIAG-01 D6: «Самодиагностика» (существующая страница Статуса) ──────
#
# Один read-only снимок фактического состояния + аналитика существующего
# события `inspect_runtime_called`. Новых страниц/агентов/LLM/DDL нет:
# источники — `status_service`, каталог `runtime_probes` (без исполнения),
# `deploy_identity` (D4), `memory_health`/`mca_events` (существующие).

_SELF_DIAG_TTL = 30.0
_self_diag_cache: dict = {}          # key -> (monotonic_ts, payload)


def _self_diag_jsonable(value):
    try:
        return json.loads(json.dumps(value, ensure_ascii=False, default=str))
    except Exception:
        return None


def _self_diag_window(hours: int = 24) -> tuple[int, int]:
    """(since_ts, until_ts) окна аналитики — unix секунды."""
    until = int(time.time())
    return until - int(max(1, min(168, hours)) * 3600), until


async def _self_diag_event_rows(db, since: int, *, limit: int = 2000):
    """Bounded выборка существующих событий (без новых таблиц)."""
    if db is None:
        return []
    try:
        cursor = await db.db.execute(
            "SELECT ts, event_name, outcome, status, stage, duration_ms, "
            "attempt, source_ref_json FROM mca_events WHERE ts >= ? "
            "ORDER BY ts DESC LIMIT ?", (int(since), int(limit)))
        return [dict(row) for row in await cursor.fetchall()]
    except Exception:
        logger.warning("[api] self-diagnosis events query failed", exc_info=True)
        return []


# ── SELF-DIAG-01 D6-19/D6-20: аналитика с честными null ────────────────────
#
# Каждый блок читает ТОЛЬКО существующий стор (mca_incidents/mca_events/
# self_diag_samples). Пустой или нечитаемый источник — `null` + `measured=false`
# + `reason`; ноль выдаётся исключительно после реально прочитанного стора.

_SELF_DIAG_CLAIM_EVENTS = ("checkup_triggered", "inspect_runtime_called")
_SELF_DIAG_READ_EVENTS = ("read_source_verified", "code_unavailable")
_SELF_DIAG_CLAIM_KINDS = ("observed", "correlated", "not_checked")
_SELF_DIAG_MISMATCH_REASONS = frozenset({
    "commit_mismatch", "requested_commit_unavailable", "commit_not_available",
    "repo_origin_mismatch", "version_conflict",
})
_SELF_DIAG_SEVERITY_RANK = {4: "CRITICAL", 3: "ERROR", 2: "WARN", 1: "INFO"}


async def _self_diag_rows_or_none(db, sql: str, params=()):
    """Bounded SELECT: список строк или `None` (источник не прочитан)."""
    if db is None:
        return None
    try:
        cursor = await db.db.execute(sql, params)
        return [dict(row) for row in await cursor.fetchall()]
    except Exception:
        logger.warning("[api] self-diagnosis source query failed",
                       exc_info=True)
        return None


def _self_diag_int(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _self_diag_sha40(value) -> str | None:
    text = str(value or "").strip().lower()
    return text if re.fullmatch(r"[0-9a-f]{40}", text) else None


def _self_diag_claim_counts(raw) -> dict | None:
    """Счётчики claim-kind из `source_ref_json` (statements не читаются)."""
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except Exception:
            return None
    elif isinstance(raw, dict):
        data = raw
    else:
        return None
    if not isinstance(data, dict):
        return None
    claims = data.get("claims")
    if isinstance(claims, dict):
        counts = {}
        for kind in _SELF_DIAG_CLAIM_KINDS:
            value = claims.get(kind)
            counts[kind] = (int(value)
                            if isinstance(value, int)
                            and not isinstance(value, bool) else None)
        return counts if any(v is not None for v in counts.values()) else None
    if isinstance(claims, list):
        counts = {kind: 0 for kind in _SELF_DIAG_CLAIM_KINDS}
        for item in claims:
            if not isinstance(item, dict):
                continue
            kind = str(item.get("kind") or "")
            if kind in counts:
                counts[kind] += 1
        return counts if any(counts.values()) else None
    return None


async def _self_diag_incidents(db, since: int) -> dict:
    """`SD1-D6-19`: инциденты durable-очереди + отдельная ось ошибок.

    Стор `mca_incidents` наполняет ТОЛЬКО watchdog задач, поэтому это
    `scope=job_watchdog`, а не «все подсистемы». `errors_by_component` —
    ошибки (`level='ERROR'`), не инциденты.
    """
    block = {
        "available": False, "measured": False, "reason": "store_unavailable",
        "scope": "job_watchdog", "active": None, "unacknowledged": None,
        "in_window": None, "by_subsystem": [], "errors_by_component": [],
        "source": "mca_incidents+mca_events",
    }
    if db is None:
        return block
    try:
        from services import mca_gates
        enabled = bool(mca_gates.incidents_enabled())
    except Exception:
        enabled = False
    if not enabled:
        block["reason"] = "incidents_disabled"
        return block
    rows = await _self_diag_rows_or_none(
        db,
        "SELECT COALESCE(pipeline_type, process_id, 'unknown') AS subsystem, "
        "COUNT(*) AS active, "
        "SUM(CASE WHEN acknowledged_at IS NULL THEN 1 ELSE 0 END) "
        "AS unacknowledged, SUM(repeat_count) AS repeats, "
        "MAX(CASE severity WHEN 'CRITICAL' THEN 4 WHEN 'ERROR' THEN 3 "
        "WHEN 'WARN' THEN 2 WHEN 'INFO' THEN 1 ELSE 0 END) AS worst_rank, "
        "MAX(last_ts) AS last_ts FROM mca_incidents "
        "WHERE resolved_at IS NULL GROUP BY subsystem "
        "ORDER BY active DESC, subsystem ASC LIMIT 20")
    if rows is None:
        return block
    errors = await _self_diag_rows_or_none(
        db,
        "SELECT component, COUNT(*) AS errors FROM mca_events "
        "WHERE ts >= ? AND level = 'ERROR' GROUP BY component "
        "ORDER BY errors DESC LIMIT 10", (int(since),))
    if errors is None:
        return block
    window_rows = await _self_diag_rows_or_none(
        db, "SELECT COUNT(*) AS c FROM mca_incidents WHERE last_ts >= ?",
        (int(since),))
    if window_rows is None:
        return block
    by_subsystem = []
    for row in rows:
        by_subsystem.append({
            "subsystem": str(row.get("subsystem") or "unknown")[:120],
            "active": _self_diag_int(row.get("active")) or 0,
            "unacknowledged": _self_diag_int(row.get("unacknowledged")) or 0,
            "repeats": _self_diag_int(row.get("repeats")) or 0,
            "worst_severity": _SELF_DIAG_SEVERITY_RANK.get(
                _self_diag_int(row.get("worst_rank"))),
            "last_ts": _self_diag_int(row.get("last_ts")),
        })
    block.update({
        "available": True,
        "measured": True,
        "reason": None,
        "active": sum(item["active"] for item in by_subsystem),
        "unacknowledged": sum(item["unacknowledged"]
                              for item in by_subsystem),
        "in_window": _self_diag_int(window_rows[0].get("c")) or 0,
        "by_subsystem": by_subsystem,
        "errors_by_component": [{
            "component": str(row.get("component") or "unknown")[:120],
            "errors": _self_diag_int(row.get("errors")) or 0,
        } for row in errors],
    })
    return block


async def _self_diag_observed_vs_hypothesis(db, since: int) -> dict:
    """`SD1-D6-19`: доли observed по счётчикам claims в существующих событиях.

    `hypothesis` — честный парк: прод-коллектор не порождает таких claims,
    поэтому значение `null` и `hypothesis_available=false` (без «0 гипотез»).
    """
    block = {
        "available": False, "measured": False, "reason": "store_unavailable",
        "observed": None, "correlated": None, "not_checked": None,
        "hypothesis": None, "hypothesis_available": False,
        "hypothesis_share": None, "note": "no_hypothesis_producer",
        "runs": None, "observed_share": None,
        "source": "mca_events.source_ref_json.claims",
    }
    if db is None:
        return block
    rows = await _self_diag_rows_or_none(
        db,
        "SELECT source_ref_json FROM mca_events WHERE ts >= ? "
        "AND event_name IN (?, ?) AND source_ref_json IS NOT NULL "
        "ORDER BY ts DESC LIMIT 5000",
        (int(since), *_SELF_DIAG_CLAIM_EVENTS))
    if rows is None:
        return block
    totals = {kind: 0 for kind in _SELF_DIAG_CLAIM_KINDS}
    runs = 0
    for row in rows:
        counts = _self_diag_claim_counts(row.get("source_ref_json"))
        if counts is None:
            continue
        runs += 1
        for kind in _SELF_DIAG_CLAIM_KINDS:
            value = counts.get(kind)
            if value:
                totals[kind] += value
    denominator = (totals["observed"] + totals["correlated"]
                   + totals["not_checked"])
    measured = denominator > 0
    block.update({
        "available": True,
        "measured": measured,
        "reason": None if measured else "no_diagnostic_runs_in_window",
        "runs": runs,
        "observed": totals["observed"] if runs else None,
        "correlated": totals["correlated"] if runs else None,
        "not_checked": totals["not_checked"] if runs else None,
        "observed_share": (round(totals["observed"] / denominator, 4)
                           if measured else None),
    })
    return block


async def _self_diag_golden_eval(db, since: int) -> dict:
    """`SD1-D6-19`: последний записанный прогон golden-набора (без LLM)."""
    block = {
        "available": False, "measured": False, "reason": "store_unavailable",
        "run_ts": None, "case_total": None, "passed": None, "failed": None,
        "false_diagnosis": None, "false_diagnosis_ids": [],
        "by_category": None, "code_sha": None, "schema": None,
    }
    if db is None:
        return block
    rows = await _self_diag_rows_or_none(
        db,
        "SELECT ts, source_ref_json FROM mca_events "
        "WHERE ts >= ? AND event_name = 'self_diag_golden_run' "
        "ORDER BY ts DESC LIMIT 1", (int(since),))
    if rows is None:
        return block
    if not rows:
        block["reason"] = "no_golden_run_recorded"
        return block
    try:
        data = json.loads(str(rows[0].get("source_ref_json") or ""))
    except Exception:
        data = None
    if not isinstance(data, dict):
        return block
    ids = [str(item)[:40] for item in (data.get("false_diagnosis_ids") or [])
           if isinstance(item, str)][:20]
    by_category = data.get("by_category")
    if not isinstance(by_category, dict):
        by_category = None
    else:
        by_category = {str(key)[:60]: _self_diag_int(value) or 0
                       for key, value in by_category.items()}
    block.update({
        "available": True,
        "measured": True,
        "reason": None,
        "run_ts": _self_diag_int(rows[0].get("ts")),
        "case_total": _self_diag_int(data.get("case_total")),
        "passed": _self_diag_int(data.get("passed")),
        "failed": _self_diag_int(data.get("failed")),
        "false_diagnosis": _self_diag_int(data.get("false_diagnosis")),
        "false_diagnosis_ids": ids,
        "by_category": by_category,
        "code_sha": _self_diag_sha40(data.get("code_sha")),
        "schema": _self_diag_int(data.get("schema")),
    })
    return block


async def _self_diag_code_checks(db, since: int) -> dict:
    """`SD1-D6-19`: чтения кода против неправильного/недоказанного SHA."""
    block = {
        "available": False, "measured": False, "reason": "store_unavailable",
        "window_hours": 24, "reads": None, "sha_verified_reads": None,
        "sha_unproven_reads": None, "wrong_sha_reads": None,
        "mismatch_reasons": {},
    }
    if db is None:
        return block
    rows = await _self_diag_rows_or_none(
        db,
        "SELECT source_ref_json FROM mca_events WHERE ts >= ? "
        "AND event_name IN (?, ?) AND source_ref_json IS NOT NULL "
        "ORDER BY ts DESC LIMIT 5000",
        (int(since), *_SELF_DIAG_READ_EVENTS))
    if rows is None:
        return block
    reads = verified = unproven = wrong = 0
    mismatch: dict = {}
    for row in rows:
        raw = row.get("source_ref_json")
        try:
            data = json.loads(str(raw or ""))
        except Exception:
            continue
        if not isinstance(data, dict) or data.get("check") != "source_identity":
            continue
        reads += 1
        reason = str(data.get("reason") or "")
        revision_kind = str(data.get("revision_kind") or "none")
        sha_match = data.get("sha_match")
        version_verified = data.get("version_verified")
        if sha_match is False or reason in _SELF_DIAG_MISMATCH_REASONS:
            wrong += 1
            if reason in _SELF_DIAG_MISMATCH_REASONS:
                mismatch[reason] = mismatch.get(reason, 0) + 1
        elif version_verified is True or sha_match is True:
            verified += 1
        elif revision_kind in ("deployed_files", "files"):
            # SHA не доказан — это НЕ «неправильный SHA».
            unproven += 1
    measured = reads > 0
    block.update({
        "available": True,
        "measured": measured,
        "reason": None if measured else "no_reads_in_window",
        "reads": reads if measured else None,
        "sha_verified_reads": verified if measured else None,
        "sha_unproven_reads": unproven if measured else None,
        "wrong_sha_reads": wrong if measured else None,
        "mismatch_reasons": mismatch if measured else {},
    })
    return block


async def _self_diag_samples_block(db, since: int) -> dict:
    """`SD1-D6-20`: окно `self_diag_samples` + сводка роста.

    `process_segments` — число различных `(pid, process_started_at)`:
    процессные поля через рестарт не усредняются.
    """
    from services import self_diag_samples
    block = {"available": False, "samples": [], "process_segments": None,
             "summary": None}
    rows = await self_diag_samples.series(
        db, since=int(since),
        limit=self_diag_samples.SELF_DIAG_SAMPLE_WINDOW_MAX_POINTS)
    if rows is None:
        return block
    samples = []
    for row in rows:
        total = _self_diag_int(row.get("disk_total_bytes"))
        used = _self_diag_int(row.get("disk_used_bytes"))
        disk_percent = (round(used / total * 100, 1)
                        if total and used is not None else None)
        samples.append({
            "ts": _self_diag_int(row.get("ts")),
            "pid": _self_diag_int(row.get("pid")),
            "process_started_at": _self_diag_int(row.get("process_started_at")),
            "cpu_percent": row.get("cpu_percent"),
            "mem_percent": row.get("mem_percent"),
            "rss_mb": row.get("rss_mb"),
            "disk_percent": disk_percent,
            "disk_free_bytes": _self_diag_int(row.get("disk_free_bytes")),
            "db_bytes": _self_diag_int(row.get("db_bytes")),
            "wal_bytes": _self_diag_int(row.get("wal_bytes")),
            "queue_depth": _self_diag_int(row.get("queue_depth")),
            "app_version": row.get("app_version"),
            "source": row.get("sample_source"),
        })
    summary = self_diag_samples.summarize(rows)
    block.update({
        "available": True,
        "samples": samples,
        "process_segments": summary["segments"],
        "summary": summary,
    })
    return block


def _self_diag_growth_blocks(samples_block: dict) -> tuple[dict, dict]:
    """Собрать `db_growth`/`queue_growth` из сводки окна срезов."""
    available = bool(samples_block.get("available"))
    summary = samples_block.get("summary")
    if not available or not isinstance(summary, dict):
        base = {
            "available": False, "measured": False,
            "reason": "store_unavailable", "window_hours": 24,
            "sample_count": None, "segments": None,
        }
        db_block = {**base, "first": None, "last": None,
                    "db_bytes_now": None, "wal_bytes_now": None,
                    "free_bytes_now": None, "db_growth_bytes": None,
                    "wal_growth_bytes": None, "free_delta_bytes": None,
                    "source": "self_diag_samples", "db_scope": "sqlite"}
        queue_block = {**base, "current": None, "first": None, "last": None,
                       "peak_depth": None, "delta_depth": None}
        return db_block, queue_block
    db_block = {
        "available": True,
        "window_hours": 24,
        "sample_count": summary["sample_count"],
        "segments": summary["segments"],
        **summary["db"],
        "source": "self_diag_samples",
        "db_scope": "sqlite",
    }
    queue_block = {
        "available": True,
        "window_hours": 24,
        "sample_count": summary["sample_count"],
        "segments": summary["segments"],
        **summary["queue"],
    }
    return db_block, queue_block


async def _self_diag_extras(db, since: int, *,
                            samples_block: dict | None = None) -> dict:
    """Шесть новых блоков аналитики (D6-19 + D6-20) без новых маршрутов."""
    incidents = await _self_diag_incidents(db, since)
    observed = await _self_diag_observed_vs_hypothesis(db, since)
    golden = await _self_diag_golden_eval(db, since)
    code_checks = await _self_diag_code_checks(db, since)
    if samples_block is None:
        samples_block = await _self_diag_samples_block(db, since)
    db_growth, queue_growth = _self_diag_growth_blocks(samples_block)
    return {
        "incidents": incidents,
        "observed_vs_hypothesis": observed,
        "golden_eval": golden,
        "code_checks": code_checks,
        "db_growth": db_growth,
        "queue_growth": queue_growth,
    }



#: SELF-DIAG-01 D6 B2: закрытый маппинг статусов существующих событий.
#: `report_sent` (чекап) и `called` (get_bot_health) — это УСПЕХ, а не partial;
#: `clean`/`delivered` — тоже закрытый успех. Всё остальное решается по
#: outcome/статусу ниже, без «успех = только status in ("", "ok")».
_SELF_DIAG_SUCCESS_STATUSES = frozenset({
    "", "ok", "success", "report_sent", "called", "clean", "delivered",
})
#: События, которые вообще не являются попыткой измерения (не идут в calls).
_SELF_DIAG_SKIP_STATUSES = frozenset({
    "skipped", "denied", "busy", "cooldown", "no_gate", "disabled",
})
#: Закрытые исходы провала/деградации (partial, не complete).
_SELF_DIAG_FAIL_STATUSES = frozenset({
    "degraded", "partial", "blocked", "unavailable", "permission_denied",
    "not_configured", "stale", "not_checked", "unknown", "unsupported",
    "llm_error", "logs_unavailable", "publication_blocked",
    "publication_guard_failed", "unexpected_error", "silent", "empty_answer",
    # S5 (SMART P0 checkup): доставка состоялась, но исследование неполно
    # (partial/premature_stop/not_executed) — не выдаём за complete.
    "report_sent_partial", "report_sent_unresearched",
})


def _self_diag_row_state(row: dict) -> str:
    """`complete` | `partial` | `skipped` для строки события.

    Закрытые статусы старше outcome; outcome — только фолбэк для событий без
    статуса. Никакого «неизвестное = ok».
    """
    status = str(row.get("status") or "")
    outcome = str(row.get("outcome") or "")
    if status in _SELF_DIAG_SKIP_STATUSES:
        return "skipped"
    if status in _SELF_DIAG_SUCCESS_STATUSES:
        return "complete"
    if status in _SELF_DIAG_FAIL_STATUSES:
        return "partial"
    if outcome == "success":
        return "partial"
    if outcome in ("failed", "silent", "interrupted", "cancelled"):
        return "partial"
    return "partial"


def _self_diag_stats(rows: list, event_name: str) -> dict:
    """p50/p95/partial по существующим полям события (без домыслов).

    B2-residual: skipped-статусы (`cooldown/denied/busy/no_gate/...`) — не
    измерение: они не входят ни в `calls`, ни в длительности, ни в `by_stage`.
    Общее число триггеров остаётся в `triggered`.
    """
    from web.api.analytics import _p50, _p95
    subset = [r for r in rows if r.get("event_name") == event_name]
    states = [(row, _self_diag_row_state(row)) for row in subset]
    measured = [(row, state) for row, state in states
                if state != "skipped"]
    skipped = len(states) - len(measured)
    durations = [row.get("duration_ms") for row, _state in measured
                 if isinstance(row.get("duration_ms"), (int, float))]
    complete = sum(1 for _row, state in measured if state == "complete")
    partial = len(measured) - complete
    by_stage: dict = {}
    for row, state in measured:
        stage = str(row.get("stage") or "")
        bucket = by_stage.setdefault(stage, {"calls": 0, "failed": 0,
                                             "durations": []})
        bucket["calls"] += 1
        if state == "partial":
            bucket["failed"] += 1
        if isinstance(row.get("duration_ms"), (int, float)):
            bucket["durations"].append(row["duration_ms"])
    stages = []
    for stage, bucket in sorted(by_stage.items(),
                                key=lambda kv: -kv[1]["calls"]):
        stages.append({
            "stage": stage,
            "calls": bucket["calls"],
            "failed": bucket["failed"],
            "p50_ms": _p50(bucket["durations"]),
            "p95_ms": _p95(bucket["durations"]),
        })
    last_ok = None
    for row, state in states:
        if state == "complete":
            last_ok = int(row.get("ts") or 0)
            break
    return {
        "triggered": len(subset),
        "calls": len(measured),
        "partial": partial,
        "complete": complete,
        "skipped": skipped,
        "partial_share": (round(partial / len(measured), 4)
                          if measured else None),
        "p50_ms": _p50(durations),
        "p95_ms": _p95(durations),
        "by_stage": stages,
        "last_success_ts": last_ok,
        "measured": bool(measured),
    }


def _self_diag_count(rows: list, event_name: str) -> int:
    return sum(1 for r in rows if r.get("event_name") == event_name)


def _self_diag_count_status(rows: list, event_name: str, statuses) -> int:
    wanted = set(statuses)
    return sum(1 for r in rows
               if r.get("event_name") == event_name
               and str(r.get("status") or "") in wanted)


def _self_diag_validation_coverage(rows: list) -> dict:
    """SELF-DIAG-01 D6 B3: измерен ли output-enforcement У КАЖДОЙ доставки.

    `diagnostic_output_validated` несёт `stage=<tool>`; для чекапа есть
    отдельное `checkup_output_validated` (чекап не идёт через tool-слой).
    Счётчики коррелируются по типу доставки, а не «общий validated >= всего».
    """
    validated_by_tool: dict = {}
    for row in rows:
        if row.get("event_name") != "diagnostic_output_validated":
            continue
        stage = str(row.get("stage") or "")
        if stage:
            validated_by_tool[stage] = validated_by_tool.get(stage, 0) + 1
    # S5 (SMART P0 checkup): доставкой считаются все исходы оси доставки;
    # enforcement проверяется у каждой, независимо от полноты исследования.
    checkup_delivered = _self_diag_count_status(
        rows, "checkup_triggered", {"report_sent", "report_sent_partial",
                                    "report_sent_unresearched"})
    # B3-residual: только РАЗРЕШЁННАЯ публикация (clean/partially_redacted)
    # доказывает enforcement для доставленного отчёта; blocked/denied —
    # не доставка и не закрывает gap.
    checkup_validated = _self_diag_count_status(
        rows, "checkup_output_validated", {"clean", "partially_redacted"})
    tool_deliveries = {
        "inspect_runtime": _self_diag_count(rows, "inspect_runtime_called"),
        "get_bot_health": _self_diag_count(rows, "get_bot_health_called"),
        "prompt_readback": _self_diag_count(rows, "prompt_readback_allowed"),
        "read_source_code": _self_diag_count(rows, "read_source_attempted"),
    }
    gaps = {}
    if checkup_validated < checkup_delivered:
        gaps["checkup"] = checkup_delivered - checkup_validated
    for tool, delivered in tool_deliveries.items():
        validated = validated_by_tool.get(tool, 0)
        if validated < delivered:
            gaps[tool] = delivered - validated
    total_deliveries = checkup_delivered + sum(tool_deliveries.values())
    measured = total_deliveries > 0 and not gaps
    if measured:
        reason = "enforcement_measured"
    elif total_deliveries <= 0:
        reason = "no_deliveries_in_window"
    else:
        reason = "validation_not_correlated"
    return {
        "value": 0 if measured else None,
        "measured": measured,
        "reason": reason,
        "deliveries": {"checkup": checkup_delivered, **tool_deliveries},
        "validated": {"checkup": checkup_validated,
                      "tools": validated_by_tool},
        "gaps": gaps,
    }


def _self_diag_log_backend(probe_deps) -> dict:
    """SELF-DIAG-01 SD1-D6-12: фактическая identity локального log backend.

    Не смешивается с GitHub code-check state (``code_check.provider``).
    Источник — существующий ``CheckupLogsFetcher`` того же чекапа; при
    отсутствии/сбое возвращается честное unavailable/unknown, а не github.
    """
    fetcher = getattr(probe_deps, "logs_fetcher", None) \
        if probe_deps is not None else None
    if fetcher is None:
        try:
            from handlers import checkup as _checkup_handler
            fetcher = getattr(_checkup_handler, "_fetcher", None)
        except Exception:
            fetcher = None
    if fetcher is None:
        return {
            "available": False,
            "kind": "unknown",
            "backend": "unknown",
            "unit": "",
            "source": "лог-бэкенд не настроен",
            "reason_code": "no_log_backend",
            "last_state": None,
            "last_journal_state": None,
            "used_fallback": None,
        }
    getter = getattr(fetcher, "backend_identity", None)
    if callable(getter):
        try:
            data = getter()
            if isinstance(data, dict):
                return {
                    "available": bool(data.get("available")),
                    "kind": str(data.get("kind") or "unknown")[:40],
                    "backend": str(data.get("backend") or "unknown")[:60],
                    "unit": str(data.get("unit") or "")[:120],
                    "source": str(data.get("source") or "")[:200],
                    "reason_code": str(data.get("reason_code") or "")[:60],
                    "last_state": data.get("last_state"),
                    "last_journal_state": data.get("last_journal_state"),
                    "used_fallback": data.get("used_fallback"),
                }
        except Exception:
            logger.warning("[api] self-diagnosis log backend failed",
                           exc_info=True)
    describe = getattr(fetcher, "describe_source", None)
    source = ""
    if callable(describe):
        try:
            source = str(describe() or "")[:200]
        except Exception:
            source = ""
    if source:
        lowered = source.lower()
        if lowered.startswith("systemd"):
            kind, backend = "systemd", "systemd_journal"
        elif lowered.startswith("container"):
            kind, backend = "container", "container_stream_or_ledger"
        elif lowered.startswith("standalone"):
            kind, backend = "standalone", "standalone_stream_or_ledger"
        else:
            kind, backend = "unknown", "unknown"
        return {
            "available": kind != "unknown",
            "kind": kind,
            "backend": backend,
            "unit": "",
            "source": source,
            "reason_code": "" if kind != "unknown" else "identity_unavailable",
            "last_state": None,
            "last_journal_state": None,
            "used_fallback": None,
        }
    return {
        "available": False,
        "kind": "unknown",
        "backend": "unknown",
        "unit": "",
        "source": "идентичность лог-бэкенда недоступна",
        "reason_code": "identity_unavailable",
        "last_state": None,
        "last_journal_state": None,
        "used_fallback": None,
    }


async def _self_diag_payload(chat_id: int | None) -> dict:
    from config.settings import APP_VERSION
    from services import deploy_identity as deploy
    from services import memory_health, mca_events as _me
    from services import runtime_probes as probes
    from services import source_reader
    from services.status_service import status as _status
    from services import lore_runtime

    since, until = _self_diag_window(24)
    db = lore_runtime.get_lore_db()
    rows = await _self_diag_event_rows(db, since)
    # SELF-DIAG-01 D6 B4: `configured` каталога должен отражать реальную
    # среду. Берём тот же набор зависимостей, что у чекапа/inspect_runtime
    # (db/memory/fetcher/status), — каталог только читает метаданные probes
    # и НЕ исполняет их.
    probe_deps = None
    try:
        from handlers import checkup as _checkup_handler
        probe_deps = _checkup_handler.checkup_probe_deps()
    except Exception:
        probe_deps = None
    if probe_deps is None:
        probe_deps = probes.ProbeDeps(db=db)
    elif getattr(probe_deps, "db", None) is None:
        probe_deps.db = db

    server = _status._server_metrics()
    started_at = getattr(_status, "started_at", None)
    # MAC-S10-13 AC11 / SELF-DIAG: `started_at` — ISO-строка (JSON-контракт
    # `/api/status`), поэтому арифметика идёт от типизированного значения
    # (`StatusService.started_at_dt`, одна точка разбора), а не от строки.
    started_dt = None
    try:
        started_dt = _status.started_at_dt()
    except Exception:      # pragma: no cover - защитная ветка
        started_dt = None
    started_iso = None
    uptime_seconds = None
    if started_at is not None:
        started_iso = (started_at.isoformat()
                       if hasattr(started_at, "isoformat")
                       else str(started_at))
    if started_dt is not None:
        uptime_seconds = int((datetime.datetime.now(
            datetime.timezone.utc) - started_dt).total_seconds())
    runtime: dict = {
        "app_version": getattr(_status, "version", APP_VERSION),
        "pid": (server.get("process") or {}).get("pid"),
        "started_at": started_iso,
        "uptime_seconds": uptime_seconds,
        "runtime_type": "python",
    }
    try:
        import platform
        runtime["python"] = platform.python_version()
        runtime["platform"] = platform.system()
    except Exception:      # pragma: no cover - защитная ветка
        pass
    identity: dict = {}
    try:
        root = probes.default_repo_root(probes.ProbeDeps())
        identity = await asyncio.to_thread(
            deploy.collect_identity, root, process_started_at=started_at)
    except Exception:
        logger.warning("[api] self-diagnosis identity failed", exc_info=True)
    identity = identity if isinstance(identity, dict) else {}
    runtime.update({
        "deployed_sha": str(identity.get("deployed_sha") or "")[:40],
        "checkout_sha": str(identity.get("checkout_sha") or "")[:40],
        "branch": str(identity.get("branch") or "")[:120],
        "dirty": (bool(identity.get("dirty")) if identity else None),
        "repo_origin": str(identity.get("repo_origin") or "")[:120],
        "identity_source": str(identity.get("source") or "")[:40],
        "commits_since_deploy": identity.get("commits_since_deploy"),
        "local_source_verification": str(
            identity.get("local_source_verification") or "")[:40],
    })
    # Источники: declared/configured из каталога probes (без исполнения) +
    # последнее НАБЛЮДЁННОЕ событие по этому probe (lineage/время).
    last_by_stage: dict = {}
    for row in rows:
        if row.get("event_name") != "inspect_runtime_called":
            continue
        stage = str(row.get("stage") or "")
        if stage and stage not in last_by_stage:
            last_by_stage[stage] = row
    try:
        catalog = probes.probe_catalog(area="", deps=probe_deps)
        items = catalog.get("probes") or []
    except Exception:
        items = []
    sources = []
    for item in items:
        probe_id = str(item.get("probe") or "")
        seen = last_by_stage.get(probe_id)
        sources.append({
            "id": probe_id,
            "area": str(item.get("area") or ""),
            "title": str(item.get("title") or "")[:160],
            "declared": True,
            "configured": bool(item.get("configured")),
            "status": (str(seen.get("status") or "ok") if seen
                       else "not_checked"),
            "last_observed": (int(seen.get("ts") or 0) if seen else None),
            "duration_ms": (int(seen.get("duration_ms") or 0)
                            if seen else None),
            "lineage": (f"probe:{probe_id}" if seen else "catalog:declared"),
            "fact_kind": "observed" if seen else "declared",
        })
    missing = [s for s in sources if s["status"] in ("not_checked", "stale")]
    inspect = _self_diag_stats(rows, "inspect_runtime_called")
    checkup = _self_diag_stats(rows, "checkup_triggered")
    health = _self_diag_stats(rows, "get_bot_health_called")
    validation = _self_diag_validation_coverage(rows)
    event_names = (
        "checkup_triggered", "get_bot_health_called",
        "inspect_runtime_called", "read_source_attempted",
        "read_source_verified", "code_unavailable",
        "prompt_readback_requested", "prompt_readback_allowed",
        "prompt_readback_denied", "diagnostic_output_validated",
        "checkup_output_validated",
    )
    analytics = {
        "window_hours": 24,
        "generated_at": datetime.datetime.now(
            datetime.timezone.utc).isoformat(),
        "inspect_runtime": inspect,
        "checkup": checkup,
        "get_bot_health": health,
        "event_counts": {name: _self_diag_count(rows, name)
                         for name in event_names},
        # SELF-DIAG-01 D6 B3: `0` выдаётся ТОЛЬКО когда enforcement измерен
        # у КАЖДОЙ доставки окна (чекап — своим событием, tool — stage'ом
        # инструмента). Иначе — null + причина, а не ложный «зелёный».
        "secret_value_disclosures": validation,
        "retries": {"value": None, "measured": False},
        "cache_hits": {"value": None, "measured": False},
        "stale_reads": {"value": None, "measured": False},
    }
    # SELF-DIAG-01 D6-19/D6-20: инциденты/доли/golden/проверки SHA/рост.
    samples_block = await _self_diag_samples_block(db, since)
    analytics.update(await _self_diag_extras(
        db, since, samples_block=samples_block))
    resources: dict = {"available": bool(server), "source": "psutil"}
    if server:
        resources.update({
            "cpu_percent": server.get("cpu_percent"),
            "cpu_count": server.get("cpu_count"),
            "memory": server.get("memory"),
            "disk": server.get("disk"),
            "process": server.get("process"),
            "loadavg": server.get("loadavg"),
        })
    # SELF-DIAG-01 D6-20: ряд срезов из существующего тика (окно 24 ч,
    # <=288 точек). Пустой/нечитаемый стор → пустой список и null-сегменты,
    # а не выдуманный «срез сейчас».
    resources["samples"] = samples_block["samples"]
    resources["process_segments"] = samples_block["process_segments"]
    try:
        metrics = await _me.metrics(db)
    except Exception:
        metrics = {}
    groups = (metrics.get("metrics") or {}) if metrics else {}
    resources["db"] = _self_diag_jsonable(groups.get("db"))
    resources["known_missing"] = _self_diag_jsonable(metrics.get("unknown")) \
        if metrics else None
    jobs = _self_diag_jsonable(
        {key: groups.get(key) for key in ("tasks", "archive", "lock")}) \
        if metrics else None
    try:
        storage_text = await memory_health.collect_metrics(db, None)
    except Exception:
        storage_text = None
    integrations = _self_diag_jsonable(groups.get("providers")) \
        if metrics else None
    return {
        "available": True,
        "generated_at": datetime.datetime.now(
            datetime.timezone.utc).isoformat(),
        "chat_id": chat_id,
        "runtime": runtime,
        "log_backend": _self_diag_log_backend(probe_deps),
        "sources": sources,
        "missing_evidence": {
            "count": len(missing),
            "items": [s["id"] for s in missing][:40],
        },
        "resources": resources,
        "jobs": jobs,
        "integrations": integrations,
        "code_check": {
            "source_read_enabled": bool(source_reader.source_read_enabled()),
            "provider": ("local_snapshot"
                         if str(getattr(settings,
                                        "SELF_DIAG_LOCAL_REPO_ROOT", "")
                                or "").strip() else "github"),
            "repo_origin": runtime.get("repo_origin") or "",
        },
        "storage_text": storage_text,
        "analytics": analytics,
        "window": {"since": since, "until": until},
    }


@api_router.get("/status/self-diagnosis")
async def get_status_self_diagnosis(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """SELF-DIAG-01 D6 (`SD1-D6-12`, `SD1-D6-16`-`SD1-D6-20`).

    Снимок фактического состояния процесса/хоста и аналитика существующего
    события `inspect_runtime_called` (+ счётчики входов чекапа/readback/
    read_source и измеренного output-enforcement). Источник — существующие
    сервисы и таблица `mca_events`; TTL-кэш 30с, чтобы не дёргать psutil/БД
    на каждый рендер. Значения без источника — null/`measured=false`, не 0.
    """
    chat_id = _chat_id_or_none(x_chat_id)
    cache = get_cache(request)
    # Права: те же существующие категории D2. Наблюдаемость без защищённых
    # значений: credential values не выдаются никому (см. secret_policy).
    allowed = True
    try:
        from services import diagnostic_policy as diag_srv
        role_ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
        decision = await diag_srv.decide(
            "bot_server_state", "view", telegram_id=user.id,
            chat_id=chat_id, cache=cache,
            pg=(getattr(cache, "pg", None)
                if getattr(getattr(cache, "pg", None), "pool", None) else None),
            destination="web_status")
        allowed = bool(decision.allowed)
        role = getattr(role_ctx, "role", None)
    except Exception:
        allowed = False
        role = None
    if not allowed:
        return {"available": False, "restricted": True,
                "reason": "denied_bot_server_state_view",
                "role": role}
    key = ("self-diag", chat_id)
    cached = _self_diag_cache.get(key)
    if cached is not None and (time.monotonic() - cached[0]) < _SELF_DIAG_TTL:
        return cached[1]
    payload = await _self_diag_payload(chat_id)
    _self_diag_cache[key] = (time.monotonic(), payload)
    return payload


@api_router.get("/status/logs")
async def get_status_logs(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    level: str = Query(default="INFO"),
    limit: int = Query(default=200, ge=1, le=1000),
    trace_id: str | None = Query(default=None),
    chat_id: int | None = Query(default=None),
    component: str | None = Query(default=None),
    reason_code: str | None = Query(default=None),
    pipeline_run_id: str | None = Query(default=None),
):
    """Логи из ring-buffer (84.11.4): публично; секреты замаскированы уже
    в буфере (84.11.1). level: DEBUG|INFO|WARNING|ERROR|CRITICAL|ALL|
    ERROR+WARNING (F6/§3.1: ERROR+WARNING = WARNING ∪ ERROR ∪ CRITICAL;
    дефолт INFO = INFO и выше); от новых к старым.

    Раунд 10.27 (`mca-17a`, carry-over §94.5/SC-14): аддитивные фильтры
    `trace_id`/`chat_id`/`component`/`reason_code`/`pipeline_run_id`; при
    наличии фильтра отдаются связанные `mca_events` (bounded `query_events`)
    в поле `events` — переход из карточки к связанным событиям trace.
    Новых endpoint/панелей нет (REUSE существующего log viewer)."""
    from services.log_ring import get_log_ring
    ring = get_log_ring()
    entries = ring.get_entries(level=level, limit=limit)
    # F11 (H-F11S-1, §20): аддитивный `counts` — точные числа по уровням по
    # ВСЕМУ ring-буферу. Поле `count` ограничено `limit` (обратная
    # совместимость сохранена). Новых endpoint'ов/DDL/каталога нет
    # (R16-аддитивно, R17-безопасно: те же значения уровней, что и в логах).
    result = {"count": len(entries), "counts": ring.level_counts(),
              "period": ring.period_snapshot(),
              "logs": entries, "events": []}
    has_filter = any(v is not None for v in (
        trace_id, chat_id, component, reason_code, pipeline_run_id))
    if has_filter:
        # F11/RBAC: связанные `mca_events` по произвольному `chat_id` — только
        # для глобального админа (chat isolation/R17; сам log viewer остаётся
        # прежним `get_tma_user`). Не-админ получает честный пустой `events`
        # + `events_restricted=true` (без раскрытия чужих чатов).
        if not _is_global_admin(request, user):
            result["events_restricted"] = True
            return result
        from services import mca_events as _me
        from services import lore_runtime
        db = lore_runtime.get_lore_db()
        try:
            result["events"] = await _me.query_events(
                db, trace_id=trace_id, chat_id=chat_id, component=component,
                reason_code=reason_code, pipeline_run_id=pipeline_run_id,
                limit=min(int(limit), 500))
        except Exception:
            logger.warning("[status/logs] mca_events query failed — empty",
                           exc_info=True)
            result["events"] = []
    return result


def _is_global_admin(request: Request, user: WebAppUser) -> bool:
    """F11: глобальный админ (wildcard/role admin/global_admin) — REUSE логики
    `requires_global_admin`; fail-closed (ошибка → False)."""
    try:
        cache = get_cache(request)
        perms = cache.get_permissions_by_telegram_id(user.id)
        if perms is not None and getattr(perms, "wildcard", False):
            return True
        role = cache.get_role(user.id)
        if role == "admin":
            return True
        from services.roles import role_type_of
        roles = cache.roles()
        role_meta = roles.get(role) if role else None
        rt = role_type_of(role, role_meta,
                          role_meta.get("role_type") if role_meta else None)
        return rt == "global_admin"
    except Exception:
        return False


# ── Control (84.15, T-641): POST /api/control/restart|stop|start ────────────

async def _run_control(request: Request, action: str, user: WebAppUser) -> dict:
    from services.control_service import (
        ControlDebouncedError,
        ControlStartUnavailableError,
    )
    control = getattr(request.app.state, "control", None)
    if control is None:
        raise HTTPException(status_code=503, detail="control недоступен")
    try:
        return await control.request(action, user.id)
    except ControlDebouncedError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except ControlStartUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@api_router.post("/control/restart", status_code=202)
async def control_restart(
    request: Request,
    user: Annotated[WebAppUser,
                    Depends(requires_permission("action.control.restart"))],
):
    return await _run_control(request, "restart", user)


@api_router.post("/control/stop", status_code=202)
async def control_stop(
    request: Request,
    user: Annotated[WebAppUser,
                    Depends(requires_permission("action.control.stop"))],
):
    return await _run_control(request, "stop", user)


@api_router.post("/control/start", status_code=202)
async def control_start(
    request: Request,
    user: Annotated[WebAppUser,
                    Depends(requires_permission("action.control.start"))],
):
    return await _run_control(request, "start", user)


# ── In-Memory State Dump (84.18.5, T-656): GET /api/debug/config ────────────

@api_router.get("/debug/config")
async def get_debug_config(
    request: Request,
    user: Annotated[WebAppUser,
                    Depends(requires_permission("action.debug.config"))],
    key: str | None = Query(default=None),
):
    """84.20.4: JSON-дамп RAM-кэша (не PostgreSQL). key принимает env-имя
    (case-insensitive), settings_field и pg-ключ — через resolve_param_key;
    неизвестный ключ → 404. Право action.debug.config; 401/403 — штатно."""
    cache: ConfigCache = get_cache(request)
    if key:
        spec = resolve_param_key(key)
        if spec is None:
            raise HTTPException(status_code=404,
                                detail=f"не найден: {key}")
        dump = build_dump(cache, key=spec.pg_key)
        item = dump["item"]
        item["name"] = spec.env_name or spec.settings_field or item["key"]
        if is_pg_only(spec):
            item["pg_only"] = True
        return {"meta": dump["meta"], "item": item}
    dump = build_dump(cache)
    for item in dump["items"]:
        spec = get_by_pg_key(item["key"])
        if spec is None:
            item["name"] = item["key"]
            continue
        item["name"] = spec.env_name or spec.settings_field or item["key"]
        if is_pg_only(spec):
            item["pg_only"] = True
    return dump


# ── Раунд 10.6 (T-1210/A4/D4): POST /api/llm/test ───────────────────────────
# Global admin, rate-limit ≥5с на (user, block), R17 (ключ не эхо/не логируется).
_LLM_TEST_MIN_INTERVAL = 5.0
# INFO/ревью: ограничиваем рост dict — записи старше TTL вычищаются.
_LLM_TEST_LAST_TTL = 3600.0
_LLM_TEST_LAST: dict[tuple[int, str], float] = {}


def reset_llm_test_rate_limit() -> None:
    """Тестовая точка сброса серверного rate-limit."""
    _LLM_TEST_LAST.clear()


def _prune_llm_test_last(now: float) -> None:
    """Удаляет устаревшие (user, block) — защита от роста словаря."""
    if len(_LLM_TEST_LAST) < 256:
        return
    stale = [k for k, ts in _LLM_TEST_LAST.items()
             if now - ts > _LLM_TEST_LAST_TTL]
    for k in stale:
        _LLM_TEST_LAST.pop(k, None)


def _claim_llm_test(user_id: int, block: str):
    now = time.monotonic()
    _prune_llm_test_last(now)
    rl_key = (user_id, block)
    last = _LLM_TEST_LAST.get(rl_key, 0.0)
    if now - last < _LLM_TEST_MIN_INTERVAL:
        raise HTTPException(status_code=429, detail="повтор блока чаще 5 секунд")
    _LLM_TEST_LAST[rl_key] = now


@api_router.post("/llm/test")
async def post_llm_test(
    request: Request,
    payload: LlmTestRequest,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Тестовый запрос провайдера ПЕРЕДАННЫМИ блоком key/model/base_url.

    Всегда 200 с {ok,...} для результата провайдера (плохой key/model →
    ok=false + санитизированное error); 403 — не глобальный админ; 429 —
    повтор того же блока чаще 5 секунд (R17: ключ не возвращается).
    """
    _claim_llm_test(user.id, payload.block)
    from services import llm_probe
    extra = {}
    if payload.draft:
        extra["draft"] = True
        extra["draft_fields"] = payload.model_fields_set
    if payload.purpose:
        extra["purpose"] = payload.purpose
    if payload.kind:
        extra["kind"] = payload.kind
    if payload.provider:
        extra["provider"] = payload.provider
    # Compatibility with narrow test doubles that only accept the original
    # 4-argument probe_block signature.
    try:
        import inspect
        params = inspect.signature(llm_probe.probe_block).parameters
        has_var = any(p.kind == inspect.Parameter.VAR_KEYWORD
                      for p in params.values())
        extra = {k: v for k, v in extra.items() if has_var or k in params}
    except Exception:
        extra = {}
    return await llm_probe.probe_block(
        payload.block, payload.base_url, payload.model, payload.api_key,
        **extra)


@api_router.post("/llm/models")
async def post_llm_models(
    payload: LlmModelsRequest,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """P0 25.12.2026: список моделей провайдера для выбора в форме.

    Проверяет видимый черновик (или сохранённый профиль), не меняет
    конфигурацию и не возвращает ключ/сырое тело ответа провайдера.
    """
    from services import llm_probe
    return await llm_probe.list_models(
        payload.block, payload.base_url, payload.api_key, draft=payload.draft,
        draft_fields=payload.model_fields_set if payload.draft else None)


# ── Раунд 10.24 (F12, ADR-1024-4 D3): POST /api/images/test ─────────────────
# «Проверить подключение»: global admin шлёт тестовый промпт image-провайдеру
# и получает ProbeResult (успех или сырой безопасный текст ошибки). Rate-limit
# ≥10с на пользователя; 200 даже при неуспехе провайдера (ok=false). R17:
# ключ не эхо/не логируется (`probe` возвращает только safe_text тела).
_IMAGES_TEST_MIN_INTERVAL = 10.0
_IMAGES_TEST_LAST_TTL = 3600.0
_IMAGES_TEST_LAST: dict[int, float] = {}


def reset_images_test_rate_limit() -> None:
    """Тестовая точка сброса серверного rate-limit диагностики изображений."""
    _IMAGES_TEST_LAST.clear()


def _prune_images_test_last(now: float) -> None:
    if len(_IMAGES_TEST_LAST) < 256:
        return
    stale = [k for k, ts in _IMAGES_TEST_LAST.items()
             if now - ts > _IMAGES_TEST_LAST_TTL]
    for k in stale:
        _IMAGES_TEST_LAST.pop(k, None)


@api_router.post("/images/test")
async def post_images_test(
    payload: ImageTestRequest,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Тестовый промпт image-провайдеру; всегда 200 с ProbeResult.

    403 — не глобальный админ; 429 — повтор чаще 10 секунд. Реальный сбой
    провайдера → ``ok=false`` + ``body_excerpt`` (R17-safe)."""
    now = time.monotonic()
    _prune_images_test_last(now)
    last = _IMAGES_TEST_LAST.get(user.id, 0.0)
    if now - last < _IMAGES_TEST_MIN_INTERVAL:
        raise HTTPException(status_code=429,
                            detail="повтор теста чаще 10 секунд")
    _IMAGES_TEST_LAST[user.id] = now
    from services import image_generation
    draft_kwargs = {}
    if (payload.base_url or payload.model or payload.api_key
            or payload.get_mode is not None or payload.draft):
        draft_kwargs = {
            "base_url": payload.base_url,
            "model": payload.model,
            "api_key": payload.api_key,
            "get_mode": payload.get_mode,
            "draft": bool(payload.draft),
        }
        try:
            import inspect
            params = inspect.signature(image_generation.probe).parameters
            has_var = any(p.kind == inspect.Parameter.VAR_KEYWORD
                          for p in params.values())
            draft_kwargs = {k: v for k, v in draft_kwargs.items()
                            if has_var or k in params}
        except Exception:
            draft_kwargs = {}
    if draft_kwargs:
        result = await image_generation.probe(prompt=payload.prompt,
                                              **draft_kwargs)
    else:
        result = await image_generation.probe(prompt=payload.prompt)
    return result.as_dict()


# ── ASAP 8 F9 (§16, Y4/Y5): YouTube proxy health ────────────────────────────
# Connection test YouTube-прокси: GET — последний результат (без пробы),
# POST — живая проверка (auth-проба + yt-dlp путь + transcript-api путь).
# Оба — global-admin, fail-closed 403. В ответах ТОЛЬКО замаскированный
# endpoint (host:port) и коды классов/HTTP-статусы: логин/пароль/полный URL
# прокси НИКОГДА не возвращаются и не логируются (Y5). Rate-limit POST —
# ≥10с на пользователя (прецедент /api/images/test).
_YT_PROXY_TEST_MIN_INTERVAL = 10.0
_YT_PROXY_TEST_LAST_TTL = 3600.0
_YT_PROXY_TEST_LAST: dict[int, float] = {}


def reset_youtube_proxy_test_rate_limit() -> None:
    """Тестовая точка сброса серверного rate-limit диагностики YouTube-прокси."""
    _YT_PROXY_TEST_LAST.clear()


def _prune_youtube_proxy_test_last(now: float) -> None:
    if len(_YT_PROXY_TEST_LAST) < 256:
        return
    stale = [k for k, ts in _YT_PROXY_TEST_LAST.items()
             if now - ts > _YT_PROXY_TEST_LAST_TTL]
    for k in stale:
        _YT_PROXY_TEST_LAST.pop(k, None)


@api_router.get("/youtube/proxy/health")
async def get_youtube_proxy_health(
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Последний результат проверки YouTube-прокси (без запуска новой пробы).

    403 — не глобальный админ; никогда не проверявшаяся → {status:
    "never_run"}; секреты не возвращаются (Y5)."""
    from services.youtube_transcript_engine import proxy_health_snapshot
    snap = proxy_health_snapshot()
    if snap is None:
        return {"status": "never_run"}
    return dict(snap)


@api_router.post("/youtube/proxy/test")
async def post_youtube_proxy_test(
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
    changes: dict[str, str] | None = None,
):
    """Живая проверка YouTube-прокси (auth OK/FAIL + оба движка-пути).

    Всегда 200 с результатом шагов (fail движка/прокси → status-поля, не
    HTTP-ошибка); 403 — не глобальный админ; 429 — повтор чаще 10 секунд.
    Singleflight в движке: параллельный вызов → последний результат +
    in_progress. Общий бюджет живой пробы — 90с (wait_for), сам движок
    ограничивает каждый сетевой шаг. R17/Y5: секреты не эхо/не логируются."""
    from services.youtube_transcript_engine import PROXY_FIELDS
    for key, value in (changes or {}).items():
        if key not in PROXY_FIELDS:
            raise HTTPException(status_code=422, detail='Неизвестная настройка прокси.')
        _reject_secret_mask_value(key, value)
    now = time.monotonic()
    _prune_youtube_proxy_test_last(now)
    last = _YT_PROXY_TEST_LAST.get(user.id, 0.0)
    if now - last < _YT_PROXY_TEST_MIN_INTERVAL:
        raise HTTPException(status_code=429,
                            detail="повтор теста чаще 10 секунд")
    _YT_PROXY_TEST_LAST[user.id] = now
    from services.youtube_transcript_engine import run_proxy_health_check_locked
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(run_proxy_health_check_locked,
                              **({'changes': changes} if changes else {})), timeout=90.0)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail='Проверьте адрес прокси, логин и пароль для этого сервера.') from exc
    except asyncio.TimeoutError:
        return {
            "status": "timeout",
            "checked_at": datetime.datetime.now(
                datetime.timezone.utc).isoformat(timespec="seconds"),
            "took_ms": int(90.0 * 1000),
        }


# ── Раунд 10.37 (MCA-10a, ADR-1028-14 D8/T-4977): POST /api/random/test ─────
# «Проверить подключение» QRNG: backend-only, draft-ключ в POST-body (не URL,
# не эхо), RBAC — ТОЛЬКО global admin (QRNG P1 / arch D8, `QAN-REC-RBAC-01/02`:
# право просмотра секрета больше НЕ является правом запускать операцию с
# глобальным аккаунтом). Singleflight/cooldown — в сервисе
# (`RandomSourceService.test_connection`: общий результат на повторные клики,
# окно cooldown и min interval провайдера). Ответ: status/latency/дата/размер
# партии/очищенная ошибка/key_present/deposited; значения ЧЕРНОВОЙ проверки в
# рабочий запас не зачисляются (`deposited=false`).
@api_router.post("/random/test")
async def post_random_test(
    request: Request,
    payload: RandomTestRequest,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Проверка подключения квантового источника (ANU или IBM).

    ANU: прежний контракт (черновой ключ из body, партия только при
    сохранённом ключе). IBM: строго read-only key/CRN/instance/region/
    backends/queue/usage, без Sampler и без job; результат называет стадию
    отказа и не эхо-ит секреты."""
    from services import lore_runtime, mca_random_source
    if (secret_mask.is_secret_mask_value(payload.key)
            or secret_mask.is_secret_mask_value(payload.crn)):
        raise HTTPException(status_code=422,
                            detail=secret_mask.SECRET_MASK_HINT_RU)
    provider = (mca_random_source.canonical_provider_id(payload.provider)
                if str(payload.provider or "").strip()
                else mca_random_source.PROVIDER_ID_ANU)
    if provider not in (mca_random_source.PROVIDER_ID_ANU,
                        mca_random_source.PROVIDER_ID_IBM,
                        mca_random_source.PROVIDER_ID_LFDR):
        raise HTTPException(status_code=422,
                            detail="неизвестный провайдер проверки")
    service = mca_random_source.get_service(lore_runtime.get_lore_db())
    draft_key = (payload.key or None
                 if provider != mca_random_source.PROVIDER_ID_LFDR
                 else None)
    draft_crn = (payload.crn or None
                 if provider == mca_random_source.PROVIDER_ID_IBM
                 else None)
    return await service.test_connection(
        draft_key=draft_key, provider=provider, draft_crn=draft_crn)


@api_router.post("/random/ibm/smoke")
async def post_random_ibm_smoke(
    request: Request,
    payload: RandomIbmSmokeRequest,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """«Проверить получение измерений» IBM — отдельный платный QPU job.

    Требует явного ``confirm`` (предупреждение о расходе квоты показано
    клиентом). Использует тот же durable `task_jobs`/лимиты/`max_inflight`,
    что и refill; результат в рабочий запас НЕ зачисляется."""
    if not payload.confirm:
        raise HTTPException(status_code=422,
                            detail="confirmation_required: QPU job/квота")
    if (secret_mask.is_secret_mask_value(payload.key)
            or secret_mask.is_secret_mask_value(payload.crn)):
        raise HTTPException(status_code=422,
                            detail=secret_mask.SECRET_MASK_HINT_RU)
    from services import lore_runtime, mca_random_source
    service = mca_random_source.get_service(lore_runtime.get_lore_db())
    return await service.ibm_hardware_smoke(
        draft_key=payload.key or None, draft_crn=payload.crn or None,
        shots=payload.shots)



# ── MCA-19 (round 10.43, ADR-1028-19 D4/D15, T-5103/T-5116): /api/vision/* ──
# POST /api/vision/test — «Проверить подключение» (прецедент /api/random/test:
# backend-only, RBAC global admin ИЛИ право на keys.vision_api_key; R17:
# ключ/endpoint не эхо и не логируются; проба — сгенерированное бэкендом
# валидное изображение 512×512+, НЕ текст пользователя; P0: `visible_reason`
# + фактический провайдер/модель/тип подключения). GET /api/vision/state —
# живая effective-линия карточки + компакт «Аналитики» (стадии/очередь/
# последний анализ; без сетевых вызовов).
_VISION_TEST_MIN_INTERVAL = 10.0
_VISION_TEST_LAST_TTL = 3600.0
_VISION_TEST_LAST: dict[int, float] = {}


def reset_vision_test_rate_limit() -> None:
    """Тестовая точка сброса серверного rate-limit диагностики vision."""
    _VISION_TEST_LAST.clear()


def _prune_vision_test_last(now: float) -> None:
    if len(_VISION_TEST_LAST) < 256:
        return
    stale = [k for k, ts in _VISION_TEST_LAST.items()
             if now - ts > _VISION_TEST_LAST_TTL]
    for k in stale:
        _VISION_TEST_LAST.pop(k, None)


async def _scoped_chat_or_none(cache: ConfigCache, user: WebAppUser,
                               chat_id: int | None,
                               x_chat_id: str | None) -> int | None:
    """Контекст ЧАТА запроса: явный `chat_id` (query) или `X-Chat-Id`
    (header, его ставит `web/api()` при активном чате).

    Нет контекста → None (глобальный слой). Чужой чат (нет доступа по
    `can_access_chat`) → тоже None: per-chat данные чужого чата наружу не
    отдаются (прецедент `/api/status`). Единая реализация для
    `/api/vision/*`, `/api/experience/pipeline` (EVOL-020) — вторая копия
    проверки прав не создаётся."""
    scope_chat = chat_id if chat_id is not None \
        else _chat_id_or_none(x_chat_id)
    if scope_chat is None:
        return None
    try:
        scoped = await roles_srv.access_for(user.id, scope_chat, cache=cache)
        if scoped is not None and access_srv.can_access_chat(scoped,
                                                             scope_chat):
            return scope_chat
    except Exception:
        logger.debug("[api] chat scope resolve failed | chat=%s",
                     scope_chat, exc_info=True)
    return None


async def _vision_chat_scope(cache: ConfigCache, user: WebAppUser,
                             chat_id: int | None,
                             x_chat_id: str | None) -> int | None:
    """Контекст ЧАТА для `/api/vision/*` (FIX2 + NF-1).

    Тонкая обёртка над `_scoped_chat_or_none` (имя сохранено: его используют
    vision-эндпоинты и существующие тесты)."""
    return await _scoped_chat_or_none(cache, user, chat_id, x_chat_id)


def _vision_probe_extra(verdict, *, latency_ms=None) -> dict:
    """P0 25.12.2026: unified classification + honest confirmation fields for
    the vision connection probe (draft or saved)."""
    from services import mca_vision as _mv
    from services import provider_routing as _routing
    from datetime import datetime, timezone
    ok = bool(verdict.capability == "ok" and verdict.image_input)
    visible = _mv.capability_visible_reason(
        verdict.capability, verdict.reason, verdict.detail)
    category = ""
    if not ok:
        cap = str(verdict.capability or "")
        det = str(verdict.detail or "").lower()
        if cap == "access_error":
            category = _routing.CATEGORY_AUTH
        elif cap == "rate_limited":
            category = _routing.CATEGORY_RATE_LIMIT
        elif cap == "no_vision":
            category = _routing.CATEGORY_UNSUPPORTED
        elif det.startswith(("vision_key_missing", "not_configured",
                             "api_type_unsupported")):
            category = _routing.CATEGORY_CONFIG_DEFECT
        elif det.startswith("timeout"):
            category = _routing.CATEGORY_TIMEOUT
        elif det.startswith("transport"):
            category = _routing.CATEGORY_CONNECTION
        elif det.startswith("model_not_found"):
            category = _routing.CATEGORY_MODEL_NOT_FOUND
        elif det.startswith("image_modality"):
            category = _routing.CATEGORY_UNSUPPORTED
        elif det.startswith(("empty_completion", "provider_error")):
            category = _routing.CATEGORY_BAD_RESPONSE
        elif det.startswith("http_5"):
            category = _routing.CATEGORY_SERVER_ERROR
        elif det.startswith("http_404"):
            category = _routing.CATEGORY_BAD_URL
        elif det.startswith(("bad_request", "image_rejected")):
            category = _routing.CATEGORY_BAD_REQUEST
        else:
            category = _routing.CATEGORY_UNKNOWN
    return {
        "error_category": category,
        "error_code": (str(verdict.detail or "")[:120] or None),
        "user_message": ("" if ok else visible),
        "ui_state": (_routing.provider_ui_state(category) if category
                     else "ok"),
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


@api_router.post("/vision/test")
async def post_vision_test(
    request: Request,
    payload: VisionTestRequest,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: int | None = Query(default=None),
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Проверка подключения модели распознавания (D4/T-5103).

    403 — нет прав; 429 — повтор чаще 10 секунд. Ответ всегда 200:
    ``ok`` + capability/image_input/reason (доказанные по пробе, НЕ по имени
    модели) + живая effective-линия (``state``) после проверки.

    NF-1 (ревью `e3fa4e97`): `state` — контекстно-корректный (та же резолюция
    скоупа, что у `GET /api/vision/state`), иначе UI перетирал им per-chat
    линию после пробы: глобально OFF + per-chat ON → кнопка «Проверить
    подключение» возвращала `vision_disabled` на ~30 с. Без контекста и для
    чужого чата — прежний глобальный слой."""
    cache: ConfigCache = get_cache(request)
    ctx = await _ctx_global_admin(cache, user)
    if not (ctx.is_global_admin or can_view_key_value(
            cache, user.id, "keys.vision_api_key")):
        raise HTTPException(status_code=403,
                            detail="нет прав на управление ключом vision")
    now = time.monotonic()
    _prune_vision_test_last(now)
    last = _VISION_TEST_LAST.get(user.id, 0.0)
    if now - last < _VISION_TEST_MIN_INTERVAL:
        raise HTTPException(status_code=429,
                            detail="повтор теста чаще 10 секунд")
    _VISION_TEST_LAST[user.id] = now
    scope_chat = await _vision_chat_scope(cache, user, chat_id, x_chat_id)
    from services import lore_runtime, mca_vision
    if payload.draft:
        from services import llm_probe as _lp
        draft_key = (payload.api_key or "").strip()
        draft_route, inherited_key = mca_vision.resolve_draft_route(
            base_url=payload.base_url or "",
            model=payload.model or "",
            api_type=payload.api_type or "")

        def _draft_error(msg: str, category: str) -> dict:
            from services import provider_routing as _routing
            from datetime import datetime, timezone
            return {
                "ok": False, "capability": "misconfigured",
                "image_input": False, "status_code": None,
                "latency_ms": 0, "model": draft_route.model,
                "reason": category, "detail": msg, "visible_reason": msg,
                "error_category": category, "error_code": category,
                "user_message": msg, "provider": "",
                "api_type": draft_route.api_type,
                "source": "draft", "state": None, "draft": True,
                "ui_state": _routing.provider_ui_state(category),
                "checked_at": datetime.now(timezone.utc).isoformat(
                    timespec="seconds"),
            }

        if secret_mask.is_secret_mask_value(draft_key):
            return _draft_error(secret_mask.SECRET_MASK_HINT_RU,
                                "config_defect")
        if not draft_key:
            draft_key = inherited_key
        if not draft_key:
            saved_route = mca_vision.resolve_route()
            if saved_route.base_url and not _lp._same_endpoint_host(
                    saved_route.base_url, draft_route.base_url):
                return _draft_error(
                    "Укажите API-ключ для нового адреса сервера.",
                    "missing_api_key")
            return _draft_error("Укажите API-ключ подключения.",
                                "missing_api_key")
        revision = hashlib.sha256(
            f"draft|{draft_route.base_url}|{draft_route.model}|"
            f"{draft_route.api_type}|{mca_vision._key_fingerprint(draft_key)}"
            .encode("utf-8")
        ).hexdigest()[:16]
        draft_route = mca_vision.VisionRoute(
            source="draft", base_url=draft_route.base_url,
            model=draft_route.model, api_type=draft_route.api_type,
            api_key_present=True, config_revision=revision)
        _probe_started = time.monotonic()
        verdict = await mca_vision.probe_connection(
            draft_route, api_key=draft_key, store=False)
        _latency = int((time.monotonic() - _probe_started) * 1000)
        _extra = _vision_probe_extra(verdict, latency_ms=_latency)
        return {
            "ok": bool(verdict.capability == "ok" and verdict.image_input),
            "capability": verdict.capability,
            "image_input": verdict.image_input,
            "status_code": None,
            "latency_ms": _latency,
            "model": draft_route.model,
            "reason": verdict.reason,
            "detail": (verdict.detail or ""),
            "visible_reason": _extra.get("user_message")
                or mca_vision.capability_visible_reason(
                    verdict.capability, verdict.reason, verdict.detail),
            "provider": "",
            "api_type": draft_route.api_type,
            "source": "draft",
            "state": None,
            "draft": True,
            **_extra,
        }
    _probe_started = time.monotonic()
    verdict = await mca_vision.probe_connection()
    _latency = int((time.monotonic() - _probe_started) * 1000)
    state = await mca_vision.runtime_snapshot(lore_runtime.get_lore_db(),
                                              chat_id=scope_chat)
    _extra = _vision_probe_extra(verdict, latency_ms=_latency)
    return {
        "ok": bool(verdict.capability == "ok" and verdict.image_input),
        "capability": verdict.capability,
        "image_input": verdict.image_input,
        "status_code": None,          # R17: сырой статус не раскрываем
        "latency_ms": _latency,
        "model": state.get("model") or "",
        "reason": verdict.reason,
        "detail": (verdict.detail or ""),   # класс ошибки, без тела/ключа
        # P0 (recon D11/D12): понятная причина + фактический
        # провайдер/модель/тип — витрина UI-фазы (код остаётся в reason).
        "visible_reason": _extra.get("user_message")
            or mca_vision.capability_visible_reason(
                verdict.capability, verdict.reason, verdict.detail),
        "provider": state.get("provider") or "",
        "api_type": state.get("api_type") or "",
        "source": state.get("source") or "",
        "state": state,
        **_extra,
    }


@api_router.get("/vision/state")
async def get_vision_state(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: int | None = Query(default=None),
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Живая effective-линия карточки «Распознавание изображений» + компакт
    «Аналитики» (D15/T-5116): requested/effective с человеческой причиной,
    очередь (durable task_jobs), последний анализ, стадии `vision.media` v1.
    БЕЗ сетевых вызовов (effective — из кеша capabilities). RBAC — как у
    /api/vision/test. R17: без bytes/base64/OCR-текстов.

    FIX2 (live 2.58.91): контекст ЧАТА — `X-Chat-Id` (его ставит `web/api()`
    при активном чате) или явный `chat_id`; без них — глобальный слой, как
    было. Раньше состояние всегда считалось глобальным и в чате с включённым
    per-chat override (`flags.vision_enabled`) отдавало
    `requested=false/vision_disabled`, хотя рантайм в этом чате работает
    (`resolve_effective_state(chat)`). Чужой чат (нет доступа) → глобальный
    слой, без утечки per-chat настроек (прецедент `/api/status`)."""
    cache: ConfigCache = get_cache(request)
    ctx = await _ctx_global_admin(cache, user)
    if not (ctx.is_global_admin or can_view_key_value(
            cache, user.id, "keys.vision_api_key")):
        raise HTTPException(status_code=403,
                            detail="нет прав на управление ключом vision")
    scope_chat = await _vision_chat_scope(cache, user, chat_id, x_chat_id)
    from services import lore_runtime, mca_vision
    return await mca_vision.runtime_snapshot(lore_runtime.get_lore_db(),
                                             chat_id=scope_chat)


# ── MCA-20 (ADR-1028-20 D11/D13/T-5116-прецедент): Temporal Factcheck —
# routes +2 в СУЩЕСТВУЮЩЕМ экране «Аналитика» (без нового раздела/маршрута
# UI). RBAC — прецедент /api/random/test (global admin; runs — аналитика
# кросс-чат). R17: список БЕЗ claim/verdict-текста (компакт), полный
# контент — только в деталях под global admin; JSON-колонки отдаются
# готовыми объектами.
def _factcheck_run_json(raw: dict, *, compact: bool) -> dict:
    """Строка v33 → API-объект; JSON-колонки парсятся на сервере."""
    import json as _json

    def _j(name):
        val = raw.get(name)
        if val is None:
            return None
        if isinstance(val, (dict, list)):
            return val
        try:
            return _json.loads(val)
        except (TypeError, ValueError):
            return None

    from services import audit_redaction as _audit_redaction
    payload = {
        "run_id": raw.get("run_id"),
        "created_at": raw.get("created_at"),
        "chat_id": raw.get("chat_id"),
        "trigger_tg_message_id": raw.get("trigger_tg_message_id"),
        "target_tg_message_id": raw.get("target_tg_message_id"),
        "target_revision": raw.get("target_revision"),
        "source_type": raw.get("source_type"),
        "origin_type": raw.get("origin_type"),
        "repost_received_at": raw.get("repost_received_at"),
        "original_published_at": raw.get("original_published_at"),
        "original_published_precision": raw.get(
            "original_published_precision"),
        "claim_period_from": raw.get("claim_period_from"),
        "claim_period_to": raw.get("claim_period_to"),
        "date_source": raw.get("date_source"),
        "requested_mode": raw.get("requested_mode"),
        "assessment_mode": raw.get("assessment_mode"),
        "analysis_as_of": raw.get("analysis_as_of"),
        "factual_verdict": raw.get("factual_verdict"),
        "temporal_status": raw.get("temporal_status"),
        "fallback_used": bool(raw.get("fallback_used")),
        "cache_hit": bool(raw.get("cache_hit")),
        "pipeline_version": raw.get("pipeline_version"),
        "tz_resolution_version": raw.get("tz_resolution_version"),
        "reason": raw.get("reason"),
    }
    if compact:
        return payload
    payload.update({
        "claim_text": _audit_redaction.mask_text(raw.get("claim_text")),
        "claim_span": _j("claim_span"),
        "attribution": _audit_redaction.mask_value(_j("attribution")),
        "date_timezone": raw.get("date_timezone"),
        "date_uncertainty": _j("date_uncertainty"),
        "related_asset_id": raw.get("related_asset_id"),
        "related_analysis_revision": raw.get("related_analysis_revision"),
        "evaluated_period": _j("evaluated_period"),
        "verdict_text": _audit_redaction.mask_text(
            raw.get("verdict_text")),
        "verdict_uncertainty": _audit_redaction.mask_value(
            _j("verdict_uncertainty")),
        "stage_trace": _audit_redaction.mask_value(
            _j("stage_trace") or []),
        "revision": raw.get("revision"),
    })
    trace_list = payload.get("stage_trace") or []
    payload["claim_trace"] = next(
        (item for item in reversed(trace_list)
         if isinstance(item, dict) and item.get("stage") == "claim_trace"),
        None)
    return payload


def _factcheck_evidence_json(rows: list[dict]) -> list[dict]:
    import json as _json

    def _j(val):
        if val is None:
            return None
        if isinstance(val, (dict, list)):
            return val
        try:
            return _json.loads(val)
        except (TypeError, ValueError):
            return None

    from services import audit_redaction as _audit_redaction
    return [{
        "evidence_id": r.get("evidence_id"),
        "claim_part": r.get("claim_part"),
        "url": _audit_redaction.mask_text(r.get("url")),
        "support": _audit_redaction.mask_text(r.get("support")),
        "source_ref": _audit_redaction.mask_value(
            _j(r.get("source_ref"))),
        "published_at": r.get("published_at"),
        "published_at_source": r.get("published_at_source"),
        "retrieved_at": r.get("retrieved_at"),
        "temporal_relevance": r.get("temporal_relevance"),
        "relation": r.get("relation"),
        "source_kind": r.get("source_kind"),
        "opened": r.get("opened"),
        "strength": r.get("strength"),
    } for r in rows]


@api_router.get("/factcheck/temporal/runs")
async def get_factcheck_temporal_runs(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    limit: int = Query(default=20, ge=1, le=100),
    chat_id: int | None = Query(default=None),
):
    """Последние runs временного фактчека (D14/T-5143): компактный список
    (без claim/verdict-текста — R17), фильтр по чату опционален. RBAC —
    global admin (прецедент /api/random/test)."""
    from services import mca_gates, lore_runtime
    cache: ConfigCache = get_cache(request)
    ctx = await _ctx_global_admin(cache, user)
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403,
                            detail="нет прав на аналитику фактчека")
    db = lore_runtime.get_lore_db()
    if db is None:
        return {"runs": []}
    rows = await db.list_factcheck_runs(
        chat_id=chat_id,
        limit=min(int(limit), mca_gates.temporal_max_runs_list()))
    return {"runs": [_factcheck_run_json(r, compact=True) for r in rows]}


@api_router.get("/factcheck/temporal/aggregate")
async def get_factcheck_temporal_aggregate(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    since: int | None = Query(default=None, ge=0),
    until: int | None = Query(default=None, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
):
    """FCT-S6 U3: сводные показатели сохранённых прогонов временного
    фактчека за период (read-only). Тело — ровно
    `temporal_factcheck.summarize_factcheck_aggregates`: распределения
    execution_status/cause, доли snippet_only/date_unknown/
    verdict_mismatch; сигналы без durable-поля остаются `null`.
    RBAC — global admin (прецедент /api/factcheck/temporal/runs)."""
    from services import lore_runtime, temporal_factcheck
    cache: ConfigCache = get_cache(request)
    ctx = await _ctx_global_admin(cache, user)
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403,
                            detail="нет прав на аналитику фактчека")
    if since is not None and until is not None and int(since) > int(until):
        raise HTTPException(status_code=422,
                            detail="since больше until")
    db = lore_runtime.get_lore_db()
    return await temporal_factcheck.summarize_factcheck_aggregates(
        db, since_ts=since, until_ts=until, limit=min(int(limit), 100))


@api_router.get("/factcheck/temporal/runs/{run_id}")
async def get_factcheck_temporal_run(
    request: Request,
    run_id: str,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Детали run (D14/T-5143): timeline (original/repost/claim/as_of),
    «почему выбрана эта дата» (date_source+uncertainty+каскад), evidence-
    карточки, trace стадий, версии. RBAC — global admin."""
    from services import lore_runtime
    cache: ConfigCache = get_cache(request)
    ctx = await _ctx_global_admin(cache, user)
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403,
                            detail="нет прав на аналитику фактчека")
    db = lore_runtime.get_lore_db()
    if db is None:
        raise HTTPException(status_code=404, detail="run не найден")
    raw = await db.get_factcheck_run(run_id)
    if raw is None:
        raise HTTPException(status_code=404, detail="run не найден")
    evidence = await db.get_factcheck_evidence(run_id)
    return {"run": _factcheck_run_json(raw, compact=False),
            "evidence": _factcheck_evidence_json(evidence)}


# ── Раунд 10.14 (F2 persona-storage-core, spec §5): /api/persona ────────────
# Scope через X-Chat-Id (None = global). RBAC: global — global admin или
# действие edit_persona; chat — действие edit_persona или секция content.
_PERSONA_TEXT_LIMIT = 8192
_PERSONA_TRAITS_LIMIT = 50


def _persona_has_edit_action(ctx) -> bool:
    """Роль с action `edit_persona` или global admin (spec §5, H2)."""
    if bool(getattr(ctx, "is_global_admin", False)):
        return True
    perms = getattr(ctx, "effective_permissions", None)
    if perms is None:
        perms = Permissions.from_dict({})
    return match_permission(perms, "edit_persona")


def _persona_can_edit(ctx, *, is_global: bool) -> bool:
    """Право правки персоны (spec §5): global — action edit_persona/global
    admin; chat — action edit_persona или секция content."""
    if _persona_has_edit_action(ctx):
        return True
    if is_global:
        return False
    perms = getattr(ctx, "effective_permissions", None)
    if perms is None:
        perms = Permissions.from_dict({})
    return match_permission(perms, "section.content")


def _persona_can_view(ctx, *, is_global: bool, chat_id: int | None) -> bool:
    """R10.14-1: согласовано с `_persona_can_edit` — роль с action
    `edit_persona`, которая может PUT global, должна и GET global (иначе
    глобальный экран «Личность» в UI недостижим). Chat-scope — доступ к
    чату; право правки chat подразумевает просмотр."""
    if bool(getattr(ctx, "is_global_admin", False)):
        return True
    if _persona_has_edit_action(ctx):
        return True
    if is_global:
        return False
    return access_srv.can_access_chat(ctx, chat_id)


def _persona_scope_payload(chat_id: int | None, persona) -> dict:
    val = {
        "name": persona.name,
        "biography": persona.biography,
        "system_prompt_overrides": persona.overrides,
        "is_aware_ai": persona.is_aware_ai,
    }
    return {
        "scope": "global" if chat_id is None else "chat",
        "chat_id": None if chat_id is None else chat_id,
        "values": val,
        "is_global": bool(persona.is_global),
        # H1 (F2 §5): optimistic-токен строки персоны для 409-протокола.
        "updated_at": getattr(persona, "updated_at", None),
    }


def _validate_persona_payload(payload: PersonaUpdate) -> None:
    for field in ("name", "biography", "system_prompt_overrides"):
        value = getattr(payload, field)
        if value is not None and len(str(value)) > _PERSONA_TEXT_LIMIT:
            raise HTTPException(status_code=422,
                                detail=f"{field} > {_PERSONA_TEXT_LIMIT}")


async def _persona_access(request: Request, user: WebAppUser,
                          x_chat_id: str | None):
    cache: ConfigCache = get_cache(request)
    chat_id = _chat_id_or_none(x_chat_id)
    ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    return cache, chat_id, ctx


# F8/ADR-1024-5 D3 (round 10.24): категория статуса эволюции характера для UI
# (details остаётся в traits_reason — R17-safe код причины, spec §5.1).
_TRAITS_STATUS_CATEGORY = {
    "ok": "ok",
    "error": "error",
    "never": "never",
    "no_self_facts": "empty",
    "empty": "empty",
    "duplicate": "empty",
    "budget_skip": "skip",
    "persona_disabled": "skip",
    "master_off": "skip",
    "cooldown": "skip",
    "daily_limit": "skip",
}


async def _persona_traits_meta(out: dict, *, chat_id: int | None) -> None:
    """F8/ADR-1024-5 D3: явные traits_status/traits_reason/self_facts_count.

    Причина приоритетно выводится из числа self-фактов за окно (нет →
    `no_self_facts`) и мастер-гейта `persona_enabled`; иначе — код последнего
    прогона из persona_state. Fail-open: ошибка БД → нейтральные значения,
    API не падает (не 500). Значения — R17-safe коды, не тексты."""
    try:
        health = await bot_persona.get_persona_health()
    except Exception:
        health = {}
    raw = str((health or {}).get("last_trait_status") or "never")
    self_facts_count = None
    if chat_id is not None:
        try:
            from services import lore_runtime
            from services.dream_worker import (
                _PERSONA_SELF_LOOKBACK_DAYS, load_self_facts)
            db = lore_runtime.get_lore_db()
        except Exception:
            db = None
            _PERSONA_SELF_LOOKBACK_DAYS = 30
            load_self_facts = None
        if db is not None:
            try:
                now = int(time.time())
                if load_self_facts is not None:
                    facts = await load_self_facts(
                        db, int(chat_id), now=now, limit=50)
                else:
                    facts = await db.get_dream_candidates(
                        int(chat_id), now, origins=("bot_self_reply",),
                        since_ts=now - _PERSONA_SELF_LOOKBACK_DAYS * 86400,
                        limit=50)
                self_facts_count = len(facts or [])
            except Exception:
                self_facts_count = None
    if out.get("dynamic_traits"):
        status, reason = "ok", "ok"
    elif not out.get("persona_enabled", True):
        status, reason = "skip", "persona_disabled"
    elif self_facts_count == 0:
        status, reason = "empty", "no_self_facts"
    else:
        status = _TRAITS_STATUS_CATEGORY.get(raw, "empty")
        reason = raw
    out["traits_status"] = status
    out["traits_reason"] = reason
    out["self_facts_count"] = self_facts_count


@api_router.get("/persona")
async def get_persona(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """GET /api/persona: эффективная личность скоупа + dynamic_traits (F4).

    Contract (spec §5): scope, chat_id, values{...}, is_global,
    persona_enabled, dynamic_traits[{ts,text,source}]. Fail-open: PG down →
    пустые значения (200), промпт жив."""
    cache, chat_id, ctx = await _persona_access(request, user, x_chat_id)
    is_global = chat_id is None
    if not _persona_can_view(ctx, is_global=is_global, chat_id=chat_id):
        raise HTTPException(status_code=403, detail="нет доступа к персоне")
    persona = await bot_persona.resolve_bot_persona(chat_id)
    out = _persona_scope_payload(chat_id, persona)
    # R10.14-3: per-chat override флага отражается в UI-индикаторе; global
    # (chat_id is None) — hot.get (спец §4.5 chat_params только для чатов).
    enabled_default = hot.get("flags.persona_enabled", settings.PERSONA_ENABLED)
    if chat_id is None:
        out["persona_enabled"] = bool(enabled_default)
    else:
        from services.chat_params import get_chat_param
        out["persona_enabled"] = bool(await get_chat_param(
            chat_id, "flags.persona_enabled", enabled_default))
    out["dynamic_traits"] = await bot_persona.get_traits(
        _PERSONA_TRAITS_LIMIT)
    # F8/ADR-1024-5 D3 (round 10.24): статус/причина эволюции характера для
    # Empty State UI (аддитивно, R16; fail-open внутри).
    await _persona_traits_meta(out, chat_id=chat_id)
    return out


# ── mca-18 (T-5085/T-5086, ADR-1028-18 D8/D10): SelfModel в существующем
# редакторе личности — effective/наследование/пояснения трёх переключателей,
# правила (правка/пауза/источники), компакт «Что сейчас формирует характер».
# БЕЗ нового раздела/маршрута (CA-18-8); fail-open; R17 (коды/числа/refs).

_SELF_MODEL_SWITCH_EXPLANATIONS = {
    "persona_enabled":
        "Использование характера и образа в речи. OFF — без характера, "
        "но авторство, тех-ограничения и разделение участников "
        "сохраняются (не отмена авторства).",
    "is_aware_ai":
        "Самопредставление персонажа: True — знает техническую природу и "
        "может назвать её уместно; False — держится образа, без "
        "тех-самоописания без повода. Режим роли, не онтология.",
    "bot_self_awareness_enabled":
        "Рефлексия собственных ответов: извлечение сути своих реплик в "
        "память. OFF останавливает производные наблюдения, не склеивая "
        "слова пользователя и бота.",
}


async def _self_model_payload(chat_id: int | None) -> dict:
    """Компакт SelfModel для UI (fail-open; R17: ID/коды/числа/refs)."""
    out: dict = {"enabled": False, "stages": (), "widget_id": None,
                 "explanations": _SELF_MODEL_SWITCH_EXPLANATIONS}
    try:
        from services import lore_runtime, mca_gates, mca_self_model as msm
        from services import mca_process_registry as registry
        out["enabled"] = bool(mca_gates.self_model_enabled())
        out["trait_rules_enabled"] = bool(mca_gates.trait_rules_enabled())
        out["legacy_parse_enabled"] = bool(
            mca_gates.legacy_traits_migration_enabled())
        proc = registry.get_process("self.model")
        if proc is not None:
            out["stages"] = tuple(proc.stages)
            out["widget_id"] = proc.widget_id
        if not out["enabled"]:
            return out
        db = lore_runtime.get_lore_db()
        if db is None:
            out["status"] = "no_db"
            return out
        snap = await msm.resolve_self_model(db, chat_id)
        frame = msm.select_behavior(snap)
        out["version"] = snap.version
        out["frame_version"] = frame.version
        out["stale"] = snap.stale
        out["fallback"] = snap.fallback
        out["rules_status"] = snap.rules_status
        out["self_presentation_mode"] = snap.self_presentation_mode
        out["identity"] = {
            "agent_id": snap.agent_id,
            "bot_user_id": snap.bot_user_id,
            "binding": snap.identity_binding,
        }
        out["switches"] = {
            "persona_enabled": {
                "value": snap.persona_enabled.value,
                "source": snap.persona_enabled.source,
                "error": snap.persona_enabled.error},
            "is_aware_ai": {
                "value": snap.is_aware_ai.value,
                "source": snap.is_aware_ai.source,
                "error": snap.is_aware_ai.error},
            "bot_self_awareness_enabled": {
                "value": snap.bot_self_awareness.value,
                "source": snap.bot_self_awareness.source,
                "error": snap.bot_self_awareness.error},
        }
        out["active_rules"] = [
            {"id": t.rule_id, "dimension": t.dimension,
             "version": t.version, "target_value": t.target_value,
             "scope": t.scope, "included": t.included,
             "excluded_reason": t.excluded_reason}
            for t in snap.traits]
        out["applied_now"] = [
            {"id": r.rule_id, "dimension": r.dimension,
             "version": r.version, "instruction": r.instruction}
            for r in frame.applied_rules]
        out["rejected_now"] = [
            {"id": r.rule_id, "dimension": r.dimension, "reason": r.reason}
            for r in frame.rejected_rules]
        out["state"] = ({"text": snap.state.text,
                         "valid_to": snap.state.valid_to}
                        if snap.state is not None else None)
        out["positions_count"] = len(snap.positions)
        out["composition"] = {
            "base": bool(snap.name or snap.biography or snap.traits),
            "dynamics": len(snap.traits),
            "mood": snap.state is not None,
            "versions": {"snapshot": snap.version,
                         "persona": snap.persona_version},
        }
    except Exception:
        logger.warning("[mca18] self-model payload failed", exc_info=True)
        out["status"] = "error"
    return out


@api_router.get("/persona/self-model")
async def get_persona_self_model(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """GET /api/persona/self-model: компакт «Что сейчас формирует характер»
    + effective/наследование трёх переключателей + правила. Fail-open 200."""
    cache, chat_id, ctx = await _persona_access(request, user, x_chat_id)
    is_global = chat_id is None
    if not _persona_can_view(ctx, is_global=is_global, chat_id=chat_id):
        raise HTTPException(status_code=403,
                            detail="нет доступа к персоне")
    return await _self_model_payload(chat_id)


async def _self_model_db():
    from services import lore_runtime
    return lore_runtime.get_lore_db()


@api_router.post("/persona/rules/{rule_id}/pause")
async def post_persona_rule_pause(
    rule_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """POST pause: правка владельца = основание (приостановка правила;
    не удаление истории). K1 OFF → 409 (честный disabled)."""
    cache, chat_id, ctx = await _persona_access(request, user, x_chat_id)
    if not _persona_can_edit(ctx, is_global=chat_id is None):
        raise HTTPException(status_code=403, detail="нет права edit_persona")
    from services import mca_gates, mca_self_model as msm
    if not mca_gates.self_model_enabled():
        raise HTTPException(status_code=409, detail="self_model disabled")
    db = await _self_model_db()
    if db is None:
        raise HTTPException(status_code=503, detail="локальная БД недоступна")
    ok = await msm.suspend_rule(db, rule_id, reason="owner_paused",
                                scope_chat_id=chat_id)
    if not ok:
        raise HTTPException(status_code=404, detail="правило не найдено")
    return {"ok": True, "id": int(rule_id), "status": "suspended"}


@api_router.post("/persona/rules/{rule_id}/resume")
async def post_persona_rule_resume(
    rule_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """POST resume: возобновление приостановленного правила владельцем."""
    cache, chat_id, ctx = await _persona_access(request, user, x_chat_id)
    if not _persona_can_edit(ctx, is_global=chat_id is None):
        raise HTTPException(status_code=403, detail="нет права edit_persona")
    from services import mca_gates, mca_self_model as msm
    if not mca_gates.self_model_enabled():
        raise HTTPException(status_code=409, detail="self_model disabled")
    db = await _self_model_db()
    if db is None:
        raise HTTPException(status_code=503, detail="локальная БД недоступна")
    ok = await msm.reactivate_rule(db, rule_id, reason="owner_resumed",
                                   scope_chat_id=chat_id)
    if not ok:
        raise HTTPException(status_code=404,
                            detail="правило не найдено/терминально")
    return {"ok": True, "id": int(rule_id), "status": "active"}


@api_router.get("/persona/rules/{rule_id}/sources")
async def get_persona_rule_sources(
    rule_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """GET sources: основания правила → наблюдения (клик-цепочка
    «черта → основания → примеры → результат»; R17 — refs/числа)."""
    cache, chat_id, ctx = await _persona_access(request, user, x_chat_id)
    if not _persona_can_view(ctx, is_global=chat_id is None,
                             chat_id=chat_id):
        raise HTTPException(status_code=403, detail="нет доступа к персоне")
    from services import mca_gates, mca_self_model as msm
    if not mca_gates.self_model_enabled():
        raise HTTPException(status_code=409, detail="self_model disabled")
    db = await _self_model_db()
    if db is None:
        raise HTTPException(status_code=503, detail="локальная БД недоступна")
    out = {"rule_id": int(rule_id), "observations": []}
    rule = None
    try:
        cursor = await db.db.execute(
            "SELECT dimension, status, version, source_observation_ids "
            "FROM mca_behavior_rules WHERE id = ?", (int(rule_id),))
        rule = await cursor.fetchone()
    except Exception:
        logger.warning("[mca18] rule sources lookup failed — fail-open",
                       exc_info=True)
        return out
    if rule is None:
        raise HTTPException(status_code=404, detail="правило не найдено")
    # M-1 (rework): основания — ТОЛЬКО наблюдения ЭТОГО правила
    # (`source_observation_ids`), а не последние 200 наблюдений всем.
    try:
        obs_ids = [int(x) for x in json.loads(
            rule["source_observation_ids"] or "[]")]
    except (TypeError, ValueError):
        obs_ids = []
    obs_ids = obs_ids[:200]
    out["dimension"] = rule["dimension"]
    out["status"] = rule["status"]
    out["version"] = rule["version"]
    out["source_observation_ids"] = obs_ids
    if not obs_ids:
        return out
    marks = ",".join("?" for _ in obs_ids)
    try:
        cursor = await db.db.execute(
            "SELECT id, dimension, subject_status, observed_at, chat_id, "
            "legacy_ref, source_refs, normalized FROM mca_trait_observations "
            f"WHERE id IN ({marks}) ORDER BY id DESC LIMIT 200",
            tuple(obs_ids))
        rows = await cursor.fetchall()
    except Exception:
        rows = []
    for row in (rows or []):
        try:
            refs = tuple(json.loads(row["source_refs"] or "[]"))
        except (TypeError, ValueError):
            refs = ()
        out["observations"].append({
            "id": row["id"], "dimension": row["dimension"],
            "subject_status": row["subject_status"],
            "observed_at": row["observed_at"], "chat_id": row["chat_id"],
            "legacy_ref": row["legacy_ref"], "source_refs": refs,
            "preview_len": len(str(row["normalized"] or "")),
        })
    return out


@api_router.put("/persona")
async def put_persona(
    request: Request,
    payload: PersonaUpdate,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """PUT /api/persona: partial UPSERT (chat — после ensure_scope_profile;
    global — singleton). reset:true → DELETE override чата. 403/409/422/503."""
    cache, chat_id, ctx = await _persona_access(request, user, x_chat_id)
    is_global = chat_id is None
    if not _persona_can_edit(ctx, is_global=is_global):
        raise HTTPException(status_code=403, detail="нет права edit_persona")
    _validate_persona_payload(payload)
    if is_global and payload.reset:
        raise HTTPException(status_code=422,
                            detail="reset доступен только для чата")
    if payload.reset:
        if not cache.pg_available:
            raise HTTPException(status_code=503,
                                detail="PostgreSQL недоступен (R6)")
        try:
            removed = await bot_persona.delete_persona(chat_id)
        except bot_persona.PersonaUnavailable:
            raise HTTPException(status_code=503,
                                detail="PostgreSQL недоступен (R6)")
        if not removed:
            raise HTTPException(status_code=404,
                                detail="override персоны отсутствует")
        return {"reset": True, "chat_id": chat_id, "removed": True}
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    patch = payload.model_dump(exclude={"reset", "updated_at"},
                               exclude_none=True)
    try:
        persona = await bot_persona.save_persona(
            chat_id, patch, expected_updated_at=payload.updated_at)
    except bot_persona.PersonaConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "conflict",
                    "current_updated_at": exc.current_updated_at})
    except bot_persona.PersonaUnavailable:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    logger.info("[api] persona save | scope=%s | chat=%s | by=%s",
                "global" if is_global else "chat", chat_id, user.id)
    return _persona_scope_payload(chat_id, persona)


@api_router.delete("/persona")
async def delete_persona(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """DELETE /api/persona: удаление per-chat override (наследование global).
    422 без X-Chat-Id; 403 чужие права; 404 нет строки; 503 PG down."""
    cache, chat_id, ctx = await _persona_access(request, user, x_chat_id)
    if chat_id is None:
        raise HTTPException(status_code=422, detail="нужен X-Chat-Id")
    if not _persona_can_edit(ctx, is_global=False):
        raise HTTPException(status_code=403, detail="нет права edit_persona")
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    try:
        removed = await bot_persona.delete_persona(chat_id)
    except bot_persona.PersonaUnavailable:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    if not removed:
        raise HTTPException(status_code=404,
                            detail="override персоны отсутствует")
    logger.info("[api] persona reset | chat=%s | by=%s", chat_id, user.id)
    return {"reset": True, "chat_id": chat_id, "removed": True}


@api_router.get("/persona/health")
async def get_persona_health(
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """GET /api/persona/health: метрики Личности (spec §5, F4). Global admin."""
    return await bot_persona.get_persona_health()


# ═══ EVOL-017: «История версий» промптов (журнал CONTRACT 1) ════════════════
# HTTP-слой над сервисным API ``services/prompt_release_policy.py``
# (list_versions / get_revision_source / diff_revisions / activate_revision).
# Журнал — единственный источник истории; таблицы напрямую не читаются.
#
# RBAC (два слоя, честно разделённых):
#   * ПОЛНАЯ проверка — здесь, в маршрутах (async, полный AccessCtx: гранты
#     chat_admins, hidden-ключи, per-key права);
#   * sync-хук сервиса (контракт: «HTTP-слой обязан установить») — fail-closed
#     backstop: пустой actor / «пустая» роль при активации отвергаются; он НЕ
#     заменяет маршруточную проверку (chat-грант sync-недоступен).

from services import prompt_registry as prompt_reg          # noqa: E402
from services import prompt_release_policy as prompt_policy  # noqa: E402


def _prompt_journal(cache: ConfigCache):
    """Стор журнала (публичный API сервиса); точка инъекции в тестах."""
    return prompt_policy.default_journal(cache)


def _prompt_perm_hook(actor: str, action: str, ctx: dict) -> bool:
    """RBAC-хук сервисного API (устанавливается ниже, при импорте).

    Правила: пустой actor — отказ; source/diff — блок-уровень проверяет
    маршрут после резолва ревизии; вне веб-процесса (hot-кэш не установлен)
    действует прежнее сервисное правило «непустой actor»; в веб-процессе
    активация требует существующей роли у telegram-id (не «пустой» user).
    Строковые не-int акторы (сервисные вызовы с actor="owner") не сужаются.
    """
    actor_s = str(actor or "").strip()
    if not actor_s:
        return False
    if action in ("prompt.get_revision_source", "prompt.diff_revisions",
                  "prompt.read_baseline"):
        return True
    cache = hot.get_config_cache()
    if cache is None:
        return True
    try:
        tg_id = int(actor_s)
    except ValueError:
        return True
    if action in ("prompt.activate", "prompt.assign_baseline",
                  "prompt.clear_baseline", "prompt.restore_factory",
                  "prompt.copy_to_global") and not cache.get_role(tg_id):
        return False
    return True


prompt_policy.set_permission_checker(_prompt_perm_hook)


class PromptActivateRequest(BaseModel):
    """Тело POST /api/prompts/{key}/activate: выбор СОХРАНЁННОЙ версии."""
    revision_id: str
    expected_updated_at: str | None = None


class PromptBaselineRequest(BaseModel):
    """Тело POST /api/prompts/{key}/baseline: какую ревизию назначить базовой."""
    revision_id: str


class PromptFactoryRestoreRequest(BaseModel):
    """Тело POST /api/prompts/{key}/factory/restore: подтверждение действия.

    «Вернуть исходную из кода» — активация, поэтому сервер требует явного
    ``confirm=true``: без него 422 ``confirmation_required`` (§2.4 п.7).
    """
    confirm: bool = False


class PromptCopyToGlobalRequest(BaseModel):
    """Тело POST /api/prompts/revisions/{id}/copy-to-global."""
    revision_id: str = ""
    target_chat_id: int | None = None


def _prompt_block_or_404(prompt_key: str):
    """config-ключ (``prompts.*``) ИЛИ block_id → spec реестра."""
    spec = prompt_reg.by_pg_key(prompt_key) or prompt_reg.block(prompt_key)
    if spec is None:
        raise HTTPException(
            status_code=404,
            detail=f"промпт вне реестра версий: {prompt_key}")
    return spec


def _prompt_value_scope(spec):
    """Кодовые блоки без ``pg_key`` не имеют переключаемого значения (§1.5).
    История и сравнение для них доступны; включение — 422 с причиной."""
    if not spec.pg_key:
        raise HTTPException(
            status_code=422,
            detail=f"{spec.block_id}: нет переключаемого значения в базе — "
                   "включение из админки недоступно, просмотр истории доступен")


def _prompt_is_hidden(spec) -> bool:
    """Скрытость — свойство каталога параметров, не реестра промптов.

    Правило одно (`web.api.prompt_access.is_hidden_key`); здесь — адаптер под
    объект-спеку реестра для каталожных/ответных полей `hidden`/`manageable`."""
    return prompt_access.is_hidden_key(getattr(spec, "pg_key", None))


def _prompt_list_scope(spec, chat_id: int | None) -> str:
    if chat_id is not None:
        return "chat"
    if getattr(spec, "scope", "") == "code":
        return "code"
    return "global"


def _prompt_reason_text(result: dict) -> str:
    """Человеческая причина гейта сервиса. Активный указатель при отказе
    не меняется — это говорит и текст."""
    reason = str(result.get("reason") or "")
    if reason in ("ok", ""):
        if result.get("outcome") == "skipped_same":
            return "Сервер подтвердил: эта версия уже активна."
        return "Сервер подтвердил включение. Активная версия обновлена."
    if reason == "revision_retired":
        return ("Снята с регистрации (retired): включение заблокировано. "
                "Просмотр и сравнение доступны. Активная версия не изменилась.")
    if reason == "schema_incompatible":
        schema = result.get("schema_compat") or "неизвестная"
        return (f"Несовместима со схемой «{schema}» (schema_incompatible): "
                "включение заблокировано. Просмотр и сравнение доступны. "
                "Безопасный путь — новая заводская поставка или новая правка, "
                "совместимая с текущей схемой. Активная версия не изменилась.")
    if reason == "revision_unknown":
        return "Такой сохранённой версии нет. Активная версия не изменилась."
    if reason == "block_not_pg_managed":
        return ("Нет переключаемого значения в базе: включение недоступно. "
                "Просмотр истории доступен. Активная версия не изменилась.")
    if reason == "journal_unavailable":
        return "Журнал версий недоступен. Активная версия не изменилась."
    return f"Включение не выполнено ({reason}). Активная версия не изменилась."


def _prompt_hidden_admin(request: Request, user: WebAppUser) -> bool:
    """Глобальный админ (для hidden-ключей; зеркало GET /config)."""
    from web.api.deps import user_is_global_admin
    return user_is_global_admin(get_cache(request), user.id)


async def _prompt_require_view(request: Request, user: WebAppUser,
                               spec, chat_id: int | None) -> None:
    """Право ПРОСМОТРА истории/текста промпта.

    Решение целиком — в `web.api.prompt_access.decide` (один владелец правила
    для `/api/prompts/*`, `/api/speech/*` и `GET /api/config`): hidden →
    глобальный админ; global → админ или явное право на ключ; chat → доступ к
    чату + грант чата + действующая матрица ресурса (`view_roles`)."""
    cache: ConfigCache = get_cache(request)
    access = await prompt_access.decide(cache, user.id, spec.pg_key, chat_id)
    if not access.view:
        raise HTTPException(status_code=403,
                            detail=access.detail or "нет доступа к промпту")


async def _prompt_require_edit(request: Request, user: WebAppUser,
                               spec, chat_id: int | None) -> None:
    """Право АКТИВАЦИИ (= право записи значения, как POST /api/config).

    Один вызов того же решения: `view_roles |= edit_roles` гарантирует, что
    право записи не теряется из-за проверки просмотра. Нет права → 403 ДО
    вызова сервиса."""
    cache: ConfigCache = get_cache(request)
    access = await prompt_access.decide(cache, user.id, spec.pg_key, chat_id)
    if not access.view:
        raise HTTPException(status_code=403,
                            detail=access.detail or "нет доступа к промпту")
    if not access.edit:
        raise HTTPException(status_code=403,
                            detail=f"нет права на {spec.pg_key}")


def _prompt_scope_of(chat_id: int | None) -> str:
    return "chat" if chat_id is not None else "global"


def _prompt_journal_or_none(cache: ConfigCache):
    try:
        return _prompt_journal(cache)
    except Exception:                      # pragma: no cover — журнал не роняет
        return None


#: Текст отказа записи промпта, когда журнал версий недоступен (§3.3).
#: Формулировка честная: значение НЕ сохранено (не «сохранено без истории»).
PROMPT_JOURNAL_UNAVAILABLE = (
    "Не сохранено: журнал версий промптов недоступен. Текст остался прежним.")

#: Ключи пакета, которые пишутся единым журнальным слоем (§3.5).
def _prompt_block_for_key(key: str):
    """Блок реестра для config-ключа (``None`` — обычная настройка)."""
    spec = prompt_reg.by_pg_key(str(key))
    if spec is None or not spec.pg_key:
        return None
    return spec


#: Идемпотентность повторного POST по operation ID (PVR-02 §3/PVR-03):
#: результат последнего УСПЕШНОГО журнального сохранения промптов в пределах
#: процесса. Retry/double-click с тем же operation ID получает ТОТ ЖЕ ответ
#: без второй записи — ни дубля ревизии, ни дубля события активации.
#: F-01 (LP-COMBINED-F01-FIX-01): запись привязана к отпечатку точного
#: запроса (scope/chat_id/actor/reason/kind + ключи/тексты/токены/флаги
#: items). Тот же operation_id с ДРУГИМ содержимым не возвращает старый
#: успех — это явный 409 `operation_id_conflict` без записи. Кэш защищён
#: threading.Lock, а незавершённая операция резервирует ключ, чтобы
#: параллельный запрос с тем же operation_id и другим payload не проскочил
#: мимо проверки. Ошибки (503/409/422) не кэшируются: повтор после сбоя
#: повторяет операцию честно. TTL/размер — прежние эксплуатационные пределы.
_PROMPT_OP_RESULTS: dict = {}
_PROMPT_OP_TTL = 900.0          # секунд
_PROMPT_OP_MAX = 512
_PROMPT_OP_LOCK = threading.Lock()


def _prompt_operation_key(operation_id: str, scope: str,
                          chat_id: int | None) -> tuple:
    return (str(operation_id), str(scope), chat_id)


def _prompt_operation_fingerprint(items, *, scope: str,
                                  chat_id: int | None, actor=None,
                                  reason: str = "", kind: str = "") -> str:
    """Канонический SHA-256 отпечаток запроса журнальной записи промптов."""
    rows = []
    for item in items:
        text = getattr(item, "text", None)
        rows.append({
            "block_id": str(getattr(item, "block_id", "") or ""),
            "text": "" if text is None else str(text),
            "expected_updated_at": getattr(item, "expected_updated_at", None),
            "set_level": bool(getattr(item, "set_level", True)),
        })
    payload = {
        "scope": str(scope),
        "chat_id": chat_id,
        "actor": None if actor is None else str(actor),
        "reason": str(reason or ""),
        "kind": str(kind or ""),
        "items": rows,
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _prompt_operation_begin(operation_id: str, scope: str,
                            chat_id: int | None,
                            fingerprint: str) -> tuple[str, dict | None]:
    """Проверить кэш и/или зарезервировать operation_id под payload.

    Возвращает: ("hit", result) — точный повтор уже завершённой операции;
    ("conflict", None) — operation_id занят другим payload;
    ("pending", None) — тот же payload уже выполняется;
    ("reserved", None) — ключ зарезервирован за текущим запросом.
    """
    key = _prompt_operation_key(operation_id, scope, chat_id)
    now = time.monotonic()
    with _PROMPT_OP_LOCK:
        hit = _PROMPT_OP_RESULTS.get(key)
        if hit is not None:
            ts, stored_fp, result = hit
            if now - ts <= _PROMPT_OP_TTL:
                if stored_fp != fingerprint:
                    return "conflict", None
                if result is not None:
                    return "hit", result
                return "pending", None
            _PROMPT_OP_RESULTS.pop(key, None)
        _PROMPT_OP_RESULTS[key] = (now, fingerprint, None)
        while len(_PROMPT_OP_RESULTS) > _PROMPT_OP_MAX:
            # dict сохраняет порядок вставки: вытесняется самый старый ключ.
            oldest = next(iter(_PROMPT_OP_RESULTS))
            _PROMPT_OP_RESULTS.pop(oldest, None)
        return "reserved", None


def _prompt_operation_store(operation_id: str, scope: str,
                            chat_id: int | None, fingerprint: str,
                            result: dict) -> None:
    key = _prompt_operation_key(operation_id, scope, chat_id)
    with _PROMPT_OP_LOCK:
        _PROMPT_OP_RESULTS[key] = (time.monotonic(), fingerprint, result)
        while len(_PROMPT_OP_RESULTS) > _PROMPT_OP_MAX:
            # dict сохраняет порядок вставки: вытесняется самый старый ключ.
            oldest = next(iter(_PROMPT_OP_RESULTS))
            _PROMPT_OP_RESULTS.pop(oldest, None)


def _prompt_operation_release(operation_id: str, scope: str,
                              chat_id: int | None, fingerprint: str) -> None:
    """Снять незавершённую резервацию после ошибки/отмены (повтор честный)."""
    key = _prompt_operation_key(operation_id, scope, chat_id)
    with _PROMPT_OP_LOCK:
        hit = _PROMPT_OP_RESULTS.get(key)
        if (hit is not None and hit[1] == fingerprint
                and hit[2] is None):
            _PROMPT_OP_RESULTS.pop(key, None)


async def _write_prompt_items(cache: ConfigCache, items, *, scope: str,
                              chat_id: int | None = None, actor=None,
                              reason: str = "owner_edit",
                              kind: str = "manual_edit", pg=None,
                              operation_id: str | None = None) -> dict:
    """Единый слой записи значения промптов + отображение отказов на HTTP.

    §3.3: журнал недоступен/лок занят → 503 и значение НЕ записано;
    CAS-конфликт чата → 409 с `current_updated_at`; устаревший global-токен →
    409 `FactoryConflict`; гейты значения → 422.
    PVR-02: повтор с тем же ``operation_id`` (scope+chat) и тем же payload
    возвращает тот же успешный результат без второй записи (retry/double-click
    идемпотентны). Тот же ``operation_id`` с другим payload → 409
    `operation_id_conflict` (никогда не отдаём старый успех молча).
    """
    if not items:
        return {"applied": [], "skipped_same": [], "rejected": [],
                "prompt_snapshots": [], "chat_updated_at": None,
                "journal_recorded": True}
    operation_id = str(operation_id or "").strip() or None
    fingerprint = None
    if operation_id:
        fingerprint = _prompt_operation_fingerprint(
            items, scope=scope, chat_id=chat_id, actor=actor,
            reason=reason, kind=kind)
        while True:
            state, cached = _prompt_operation_begin(
                operation_id, scope, chat_id, fingerprint)
            if state == "hit":
                logger.info("[api] prompt save idempotent replay | op=%s… | "
                            "scope=%s | chat=%s", operation_id[:8], scope,
                            chat_id)
                return json.loads(json.dumps(cached))   # копия, не алиас
            if state == "conflict":
                logger.warning("[api] prompt save operation_id conflict | "
                               "op=%s… | scope=%s | chat=%s",
                               operation_id[:8], scope, chat_id)
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "operation_id_conflict",
                        "message": ("Изменения не сохранены: идентификатор "
                                    "операции уже использован с другим "
                                    "содержимым. Повторите сохранение."),
                        "applied": []})
            if state == "reserved":
                break
            # state == "pending": тот же payload уже пишется другим запросом —
            # дожидаемся его результата (без фиктивного тайм-аута).
            await asyncio.sleep(0.01)
    try:
        store = _prompt_journal(cache)
        try:
            result = await prompt_policy.write_prompt_values(
                items, scope=scope, chat_id=chat_id, cache=cache, store=store,
                pg=pg, actor=actor, reason=reason, kind=kind)
        except prompt_policy.JournalUnavailable as exc:
            logger.warning("[api] журнал промптов недоступен — значения не "
                           "записаны | scope=%s | chat=%s | reason=%s",
                           scope, chat_id, exc)
            raise HTTPException(status_code=503,
                                detail=PROMPT_JOURNAL_UNAVAILABLE)
        except prompt_policy.PromptJournalError as exc:
            logger.error("[api] сбой журнала промптов — значения не записаны "
                         "| scope=%s | chat=%s", scope, chat_id, exc_info=True)
            raise HTTPException(status_code=503,
                                detail=PROMPT_JOURNAL_UNAVAILABLE)
        except chat_params.ChatParamsConflict as exc:
            raise HTTPException(
                status_code=409,
                detail={"code": "conflict",
                        "current_updated_at": exc.current_updated_at,
                        "conflicting": getattr(exc, "conflicting", []) or [],
                        "applied": []})
        except Exception as exc:
            from services.prompt_factory import FactoryConflict
            if isinstance(exc, FactoryConflict):
                values = {str(getattr(item, "block_id", "")): item
                          for item in items}
                matched = values.get(str(exc.pg_key))
                raise HTTPException(
                    status_code=409,
                    detail={"code": "conflict", "current_updated_at": None,
                            "conflicting": [{
                                "key": exc.pg_key,
                                "your_value": (getattr(matched, "text", None)
                                               if matched is not None else None),
                                "server_value": exc.current}],
                            "applied": []})
            raise
        if result["rejected"]:
            first = result["rejected"][0]
            detail = f"{first['key']}: {first.get('reason', 'rejected')}"
            if first.get("detail"):
                detail = f"{detail} ({first['detail']})"
            raise HTTPException(status_code=422, detail=detail)
    except BaseException:
        if operation_id:
            _prompt_operation_release(
                operation_id, scope, chat_id, fingerprint)
        raise
    if operation_id:
        _prompt_operation_store(
            operation_id, scope, chat_id, fingerprint, result)
    return result


async def _remove_prompt_override(cache: ConfigCache, spec_block, *,
                                  chat_id: int, actor, pg=None,
                                  reason: str = "chat_override_removed",
                                  expected_updated_at: str | None = None
                                  ) -> dict:
    """Снять чатовый override промпта журнальным путём (§3.6)."""
    return await prompt_policy.remove_prompt_override(
        spec_block.block_id, chat_id=chat_id, actor=actor, cache=cache,
        store=_prompt_journal(cache), pg=pg, reason=reason,
        expected_updated_at=expected_updated_at)


async def _prompt_require_revision_view(request: Request, user: WebAppUser,
                                        cache: ConfigCache, store,
                                        revision_id: str) -> None:
    """Резолв ревизии → блок/(scope, chat) и право просмотра её текста."""
    if store is None:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    try:
        row = await store.get_revision(revision_id)
    except Exception:                      # pragma: no cover — PG-сбой
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    if row is None:
        raise HTTPException(status_code=404,
                            detail=f"ревизия не найдена: {revision_id}")
    spec = prompt_reg.block(row.block_id)
    if spec is None:
        raise HTTPException(status_code=404,
                            detail=f"блок вне реестра: {row.block_id}")
    # Chat-ревизия — данные чата: чужой scope не отдаём (изоляция).
    chat_id = row.chat_id if row.scope == "chat" else None
    await _prompt_require_view(request, user, spec, chat_id)


@api_router.get("/prompts/revisions/diff")
async def get_prompt_revision_diff(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    a: str = Query(..., description="revision_id «было»"),
    b: str = Query(..., description="revision_id «стало»"),
):
    """Сравнение двух сохранённых ревизий (сервисный difflib, unified).

    RBAC: обе ревизии резолвятся в блок; просмотр — по правам на блок
    (chat-ревизия отдаётся только с доступом к её чату). 404 — неизвестная
    ревизия; 503 — журнал недоступен."""
    cache: ConfigCache = get_cache(request)
    store = _prompt_journal_or_none(cache)
    for rev_id in (a, b):
        await _prompt_require_revision_view(request, user, cache, store,
                                            rev_id)
    try:
        result = await prompt_policy.diff_revisions(a, b, cache=cache,
                                                    store=store,
                                                    actor=str(user.id))
    except prompt_policy.PromptPermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    if not result.get("known"):
        reason = result.get("reason") or "unknown"
        if reason == "journal_unavailable":
            raise HTTPException(status_code=503,
                                detail="журнал версий недоступен")
        raise HTTPException(status_code=404,
                            detail=f"ревизия не найдена: {reason}")
    logger.info("[api] prompt diff | a=%s | b=%s | by=%s", a[:20], b[:20],
                user.id)
    return result


@api_router.get("/prompts/revisions/{revision_id}/source")
async def get_prompt_revision_source(
    request: Request,
    revision_id: str,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Полный текст сохранённой ревизии (просмотр, без права активации).

    RBAC как у diff: резолв ревизии → блок + (scope, chat) → право просмотра;
    chat-ревизия чужого чата не отдаётся."""
    cache: ConfigCache = get_cache(request)
    store = _prompt_journal_or_none(cache)
    await _prompt_require_revision_view(request, user, cache, store,
                                        revision_id)
    try:
        data = await prompt_policy.get_revision_source(
            revision_id, cache=cache, store=store, actor=str(user.id))
    except prompt_policy.PromptPermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    if not data.get("known"):
        if data.get("reason") == "journal_unavailable":
            raise HTTPException(status_code=503,
                                detail="журнал версий недоступен")
        raise HTTPException(status_code=404, detail="ревизия не найдена")
    return data


async def _prompt_can_activate(request: Request, user: WebAppUser,
                               spec, chat_id: int | None) -> bool:
    """Тихая проверка права активации (для бейджа UI; 403 здесь не бросаем).
    Полная проверка всё равно выполняется в POST-маршруте."""
    try:
        await _prompt_require_edit(request, user, spec, chat_id)
    except HTTPException:
        return False
    return True


_PROMPT_FAMILY_TITLES = {
    "internal": "Внутренние инструкции",
    "message": "Сообщения",
    "style": "Стиль",
    "summary": "Саммаризация",
    "direct": "Прямой чат",
    "humor": "Юмор",
    "factcheck": "Фактчек",
    "memory": "Память",
    "response": "Ответ",
    "genre": "Жанр",
    "identity": "Личность",
    "image": "Изображения",
    "search": "Поиск",
    "youtube": "YouTube",
    "core": "Ядро",
    "experience": "Опыт",
    "checkup": "Проверка",
    "web": "Веб",
    "initiative": "Инициатива",
}


@api_router.get("/prompts/catalog")
async def get_prompt_catalog(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Каталог всех зарегистрированных промптов (EVOL-017), без текстов.

    Только глобальный админ. Группировка по подсистемам (family). Тела,
    секреты и акторы сюда не входят — история открывается отдельным
    запросом по block_id / pg_key."""
    if not _prompt_hidden_admin(request, user):
        raise HTTPException(status_code=403,
                            detail="только для глобального админа")
    grouped: dict[str, list] = {}
    for spec in prompt_reg.all_blocks():
        purpose = str(spec.purpose or "").strip()
        if len(purpose) > 180:
            purpose = purpose[:177] + "…"
        grouped.setdefault(spec.family or "other", []).append({
            "block_id": spec.block_id,
            "pg_key": spec.pg_key or "",
            "purpose": purpose,
            "ui": spec.ui,
            "scope": spec.scope,
            "manageable": bool(spec.pg_key) and not _prompt_is_hidden(spec),
            "factory_revision": prompt_reg.factory_revision(spec.block_id),
        })
    families = []
    for fam in sorted(grouped):
        items = sorted(grouped[fam], key=lambda row: row["block_id"])
        families.append({
            "id": fam,
            "title": _PROMPT_FAMILY_TITLES.get(fam, fam),
            "prompts": items,
        })
    return {"families": families, "count": sum(len(f["prompts"])
                                               for f in families)}


@api_router.get("/prompts/{prompt_key}/versions")
async def get_prompt_versions(
    request: Request,
    prompt_key: str,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
    page_size: int | None = Query(
        None, description="размер страницы истории (1..200)"),
    cursor: str | None = Query(None, description="курсор следующей страницы"),
    revisions_cursor: str | None = Query(None),
    activations_cursor: str | None = Query(None),
):
    """«История версий» промпта (EVOL-017): активная ревизия, заводская,
    хронология ревизий/активаций. X-Chat-Id → chat-скоуп (изоляция по
    can_access_chat); без него — global. 404 — ключ вне реестра. Тексты по
    умолчанию не отдаются (только /source и /diff).

    EPIC-PROMPT-VERSIONING-UX-01 §3.5 (PVR-S3): история НЕ обрезается числом
    записей. ``page_size`` — размер одной страницы, ``cursor`` — непрозрачный
    стабильный курсор объединённой ленты ``entries``; ``has_more``/``next_cursor``
    в ``page`` показывают, что дальше есть ещё. 422 — испорченный курсор.
    """
    spec = _prompt_block_or_404(prompt_key)
    chat_id = _chat_id_or_none(x_chat_id)
    await _prompt_require_view(request, user, spec, chat_id)
    cache: ConfigCache = get_cache(request)
    store = _prompt_journal_or_none(cache)
    if store is None:
        # P0-2 (01.11.2026): нет журнала/PG — история НЕ пустая, она
        # недоступна. Честный 503 вместо `200: []` (UI показывает причину,
        # несохранённая правка остаётся в редакторе).
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен (нет PostgreSQL)")
    try:
        out = await prompt_policy.list_versions(
            spec.block_id, scope=_prompt_list_scope(spec, chat_id),
            chat_id=chat_id, cache=cache, store=store, actor=str(user.id),
            page_size=prompt_policy.clamp_page_size(page_size)
            if page_size is not None else prompt_policy.HISTORY_PAGE_DEFAULT,
            cursor=cursor, revisions_cursor=revisions_cursor,
            activations_cursor=activations_cursor)
    except ValueError:
        raise HTTPException(status_code=422,
                            detail="курсор истории недействителен")
    except prompt_policy.PromptPermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    except prompt_policy.JournalUnavailable:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен (ошибка чтения)")
    if not out.get("known"):
        raise HTTPException(status_code=404,
                            detail=f"промпт вне реестра версий: {prompt_key}")
    # Аддитивные поля UI-слоя (R16): scope/права/доступность журнала —
    # чтобы фронт честно показывал и состояние, и допустимые действия.
    out["prompt_key"] = spec.pg_key or ""
    out["block_id"] = spec.block_id
    out["scope"] = _prompt_list_scope(spec, chat_id)
    out["chat_id"] = chat_id
    out["journal_available"] = True
    out["hidden"] = _prompt_is_hidden(spec)
    out["manageable"] = bool(spec.pg_key) and not _prompt_is_hidden(spec)
    # Время события включения теперь есть в журнале (prompt_activations.
    # created_at): UI показывает его, когда поле непустое; старые/неполные
    # строки без времени не превращаются в выдуманные часы.
    out["activation_time_available"] = any(
        str(a.get("created_at") or "").strip()
        for a in (out.get("activations") or []))
    out["supported_schema_compat"] = sorted(
        prompt_policy.SUPPORTED_SCHEMA_COMPAT)
    out["can_activate"] = bool(out["manageable"]) and \
        await _prompt_can_activate(request, user, spec, chat_id)
    # §2.4/§6.1: capability-флаги baseline в ТОМ ЖЕ ответе истории — UI-слой
    # рисует действия по фактическим правам, без второго API.
    can_write = bool(out["manageable"]) and await _prompt_can_edit(
        request, user, spec, chat_id)
    baseline = out.get("baseline") or {}
    out["capabilities"] = _prompt_baseline_capabilities(can_write, spec,
                                                       baseline)
    if chat_id is not None:
        # «Скопировать как новую глобальную версию» требует права записи и в
        # чате-источнике, и в глобальном значении (§2.4 п.8).
        out["capabilities"]["can_copy_to_global"] = bool(
            can_write and await _prompt_can_edit(request, user, spec, None))
    return out


@api_router.post("/prompts/{prompt_key}/activate")
async def post_prompt_activate(
    request: Request,
    prompt_key: str,
    payload: PromptActivateRequest,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Активировать СОХРАНЁННУЮ версию (откат/вперёд; история не удаляется).

    Права — уровень записи значения (как POST /api/config: global —
    can_edit_param; chat — доступ + матрица чата). Гейты сервиса
    (retired/schema_compat) отдаются как 200 applied=false c причиной —
    UI показывает конкретную причину; активный указатель не меняется.
    503 — журнал/PG недоступен; 403 — нет права; 422 — пустой revision_id."""
    if not str(payload.revision_id or "").strip():
        raise HTTPException(status_code=422, detail="revision_id обязателен")
    spec = _prompt_block_or_404(prompt_key)
    _prompt_value_scope(spec)
    if _prompt_is_hidden(spec):
        raise HTTPException(
            status_code=422,
            detail=f"{spec.pg_key}: значение задаётся в соответствующем "
                   "разделе Mini App, а не вручную")
    chat_id = _chat_id_or_none(x_chat_id)
    await _prompt_require_edit(request, user, spec, chat_id)
    cache: ConfigCache = get_cache(request)
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    store = _prompt_journal_or_none(cache)
    if store is None:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    try:
        result = await prompt_policy.activate_revision(
            spec.block_id, payload.revision_id,
            scope=_prompt_scope_of(chat_id), chat_id=chat_id,
            actor=str(user.id), cache=cache, store=store,
            expected_updated_at=(payload.expected_updated_at
                                 if chat_id is not None else None))
    except chat_params.ChatParamsConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "conflict",
                    "message": "переопределение чата изменено в другом "
                               "окне — обновите данные",
                    "current_updated_at": exc.current_updated_at,
                    "conflicting": [{"key": spec.pg_key}],
                    "applied": []})
    except prompt_policy.PromptPermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    except prompt_policy.PromptJournalError:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен (R6)")
    if result.get("reason") == "journal_unavailable":
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    logger.info("[api] prompt revision activate | block=%s | scope=%s | "
                "chat=%s | rev=%s | applied=%s | outcome=%s | kind=%s | "
                "by=%s", spec.block_id, result.get("scope"),
                result.get("chat_id"),
                str(payload.revision_id)[:20], result.get("applied"),
                result.get("outcome"), result.get("activation_kind"),
                user.id)
    result = dict(result)
    result["reason_text"] = _prompt_reason_text(result)
    result["active_unchanged"] = not bool(result.get("applied"))
    return result


# ═══ EPIC-PROMPT-VERSIONING-UX-01 §2/§4: owner baseline ═════════════════════
# Baseline — УКАЗАТЕЛЬ на существующую неизменяемую ревизию (событие того же
# журнала). Новых таблиц/эндпоинтов-дублей нет: всё живёт в существующем
# HTTP-слое истории версий и в тех же ответах, которые читает UI (§6.1).
# RBAC — тот же, что у записи значения: global → can_edit_param, chat → доступ
# к чату + матрица чата; просмотр baseline — право просмотра истории.

#: Человеческие причины отказа baseline-действий (§2.4 п.1–9).
_PROMPT_BASELINE_REASONS = {
    "ok": "Сервер подтвердил действие.",
    "baseline_same": "Эта версия уже назначена базовой — повтор не нужен.",
    "baseline_absent": ("Базовая версия не назначена: действует исходная "
                        "из кода."),
    "revision_unknown": "Такой сохранённой версии нет.",
    "revision_retired": ("Версия снята с регистрации (retired): её можно "
                         "читать и сравнивать, но нельзя сделать базовой."),
    "schema_incompatible": ("Версия несовместима с текущей схемой: её можно "
                            "читать и сравнивать, но нельзя сделать базовой."),
    "revision_foreign_scope": ("Версия принадлежит другому чату/области. "
                               "Перенос текста — отдельное действие "
                               "«Скопировать как новую глобальную версию»."),
    "copy_source_not_chat": ("Скопировать как глобальную можно только "
                             "чатовую версию."),
    "copy_target_is_global_only": "Копирование поддерживает только global.",
    "confirmation_required": ("Возврат к исходной из кода требует "
                              "подтверждения."),
    "factory_unverifiable": ("Печать заводского текста не совпадает с кодом: "
                             "возврат к исходной отклонён, текст не изменён."),
    "block_not_pg_managed": ("У промпта нет переключаемого значения в базе: "
                             "действие недоступно, история доступна."),
    "journal_unavailable": ("Журнал версий недоступен: ничего не изменено."),
}


def _prompt_baseline_reason_text(result: dict) -> str:
    reason = str(result.get("reason") or "")
    text = _PROMPT_BASELINE_REASONS.get(reason)
    if text is not None:
        return text
    return f"Действие не выполнено ({reason})."


def _prompt_no_auto_activation(result: dict) -> dict:
    """Явно сказать UI: назначение/снятие baseline не меняет активный текст."""
    out = dict(result)
    out.setdefault("active_unchanged", True)
    return out


def _prompt_with_baseline_state(result: dict) -> dict:
    """Единая форма ответа baseline-действий (§6.1): состояние + результат.

    Все пять действий возвращают ТО ЖЕ состояние, что ``GET .../baseline``
    (``source``/``baseline``/``cleared_at``/``capabilities``-совместимые поля),
    плюс служебные поля действия (``applied``/``outcome``/``reason``/
    ``revision_id``). UI не делает второй запрос и не склеивает два формата.
    """
    out = dict(result)
    state = out.pop("baseline", None)
    if not isinstance(state, dict) or "source" not in state:
        return out
    merged = {k: v for k, v in state.items() if k != "baseline"}
    merged.update({k: v for k, v in out.items()})
    merged["baseline"] = state.get("baseline")
    return merged


async def _prompt_can_edit(request: Request, user: WebAppUser, spec,
                           chat_id: int | None) -> bool:
    """Тихая проверка ПРАВА ЗАПИСИ значения (для флагов UI; 403 не бросаем)."""
    return await _prompt_can_activate(request, user, spec, chat_id)


def _prompt_baseline_capabilities(can_edit: bool, spec, base: dict) -> dict:
    """Что UI вправе предложить по этому промпту в этом scope (§6.1)."""
    has_owner = bool((base or {}).get("baseline"))
    return {
        "can_assign_baseline": bool(can_edit and spec.pg_key),
        "can_clear_baseline": bool(can_edit and spec.pg_key and has_owner),
        "can_restore_baseline": bool(can_edit and spec.pg_key and has_owner),
        "can_restore_factory": bool(can_edit and spec.pg_key),
    }


async def _prompt_finish_baseline(request: Request, user: WebAppUser, spec,
                                  chat_id: int | None,
                                  result: dict) -> dict:
    """Довести ответ baseline-действия до единой формы (§6.1)."""
    out = _prompt_with_baseline_state(_prompt_no_auto_activation(result))
    out["reason_text"] = _prompt_baseline_reason_text(out)
    can_edit = await _prompt_can_edit(request, user, spec, chat_id)
    out["capabilities"] = _prompt_baseline_capabilities(can_edit, spec, out)
    return out


@api_router.get("/prompts/{prompt_key}/baseline")
async def get_prompt_baseline(
    request: Request,
    prompt_key: str,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Действующий owner baseline промпта в выбранном scope (§2.1).

    X-Chat-Id → baseline этого чата (он относится ТОЛЬКО к нему), без него —
    глобальный. Тела текста в ответе нет: ``sha256_12``/длина + провенанс;
    текст читается существующим ``/prompts/revisions/{id}/source``.
    503 — журнал недоступен (это не «baseline нет»).
    """
    spec = _prompt_block_or_404(prompt_key)
    chat_id = _chat_id_or_none(x_chat_id)
    await _prompt_require_view(request, user, spec, chat_id)
    cache: ConfigCache = get_cache(request)
    store = _prompt_journal_or_none(cache)
    if store is None:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен (нет PostgreSQL)")
    scope = _prompt_list_scope(spec, chat_id)
    try:
        out = await prompt_policy.read_baseline(
            spec.block_id, scope=scope, chat_id=chat_id, cache=cache,
            store=store, actor=str(user.id))
    except prompt_policy.PromptPermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    except prompt_policy.JournalUnavailable:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен (ошибка чтения)")
    if not out.get("known"):
        raise HTTPException(status_code=404,
                            detail=f"промпт вне реестра версий: {prompt_key}")
    can_edit = await _prompt_can_edit(request, user, spec, chat_id)
    out["capabilities"] = _prompt_baseline_capabilities(can_edit, spec, out)
    out["prompt_key"] = spec.pg_key or ""
    return out


@api_router.post("/prompts/{prompt_key}/baseline")
async def post_prompt_baseline_assign(
    request: Request,
    prompt_key: str,
    payload: PromptBaselineRequest,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """«Назначить базовой» — только указатель, БЕЗ активации текста (§2.4 п.1).

    Идемпотентно для уже назначенной версии. Активный текст не меняется:
    ответ честно говорит ``active_text_changed=false`` и UI показывает
    «Базовая версия изменена, действующий текст пока прежний».
    Гейты сервиса (чужой scope/retired/schema) → 200 с причиной и
    ``reason_text``; 503 — журнал/PG недоступен; 403 — нет права.
    """
    if not str(payload.revision_id or "").strip():
        raise HTTPException(status_code=422, detail="revision_id обязателен")
    spec = _prompt_block_or_404(prompt_key)
    _prompt_value_scope(spec)
    if _prompt_is_hidden(spec):
        raise HTTPException(
            status_code=422,
            detail=f"{spec.pg_key}: значение задаётся в соответствующем "
                   "разделе Mini App, а не вручную")
    chat_id = _chat_id_or_none(x_chat_id)
    await _prompt_require_edit(request, user, spec, chat_id)
    cache: ConfigCache = get_cache(request)
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    store = _prompt_journal_or_none(cache)
    if store is None:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    try:
        result = await prompt_policy.assign_baseline(
            spec.block_id, payload.revision_id,
            scope=_prompt_scope_of(chat_id), chat_id=chat_id,
            actor=str(user.id), cache=cache, store=store)
    except prompt_policy.PromptPermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    except prompt_policy.JournalUnavailable:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    except prompt_policy.PromptJournalError:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен (R6)")
    logger.info("[api] prompt baseline assign | block=%s | scope=%s | chat=%s "
                "| rev=%s | applied=%s | reason=%s | by=%s", spec.block_id,
                result.get("scope", _prompt_scope_of(chat_id)),
                chat_id, str(payload.revision_id)[:20], result.get("applied"),
                result.get("reason"), user.id)
    return await _prompt_finish_baseline(request, user, spec, chat_id, result)


@api_router.delete("/prompts/{prompt_key}/baseline")
async def delete_prompt_baseline(
    request: Request,
    prompt_key: str,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """«Снять назначение» — baseline снова встроенная из кода (§2.4 п.4).

    Активный текст НЕ меняется: снятие назначения и «снять чатовый override» —
    разные операции. Идемпотентно, если baseline не назначен.
    """
    spec = _prompt_block_or_404(prompt_key)
    _prompt_value_scope(spec)
    if _prompt_is_hidden(spec):
        raise HTTPException(
            status_code=422,
            detail=f"{spec.pg_key}: значение задаётся в соответствующем "
                   "разделе Mini App, а не вручную")
    chat_id = _chat_id_or_none(x_chat_id)
    await _prompt_require_edit(request, user, spec, chat_id)
    cache: ConfigCache = get_cache(request)
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    store = _prompt_journal_or_none(cache)
    if store is None:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    try:
        result = await prompt_policy.clear_baseline(
            spec.block_id, scope=_prompt_scope_of(chat_id), chat_id=chat_id,
            actor=str(user.id), cache=cache, store=store)
    except prompt_policy.PromptPermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    except prompt_policy.JournalUnavailable:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    except prompt_policy.PromptJournalError:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен (R6)")
    logger.info("[api] prompt baseline clear | block=%s | scope=%s | chat=%s "
                "| applied=%s | reason=%s | by=%s", spec.block_id,
                _prompt_scope_of(chat_id), chat_id, result.get("applied"),
                result.get("reason"), user.id)
    return await _prompt_finish_baseline(request, user, spec, chat_id, result)


@api_router.post("/prompts/{prompt_key}/baseline/restore")
async def post_prompt_baseline_restore(
    request: Request,
    prompt_key: str,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """«Восстановить базовую» — явная активация эталона (§2.4 п.6).

    Не путать со снятием чатового override: наследвание от глобального
    происходит отдельным действием и baseline чата при этом не применяется.
    """
    spec = _prompt_block_or_404(prompt_key)
    _prompt_value_scope(spec)
    if _prompt_is_hidden(spec):
        raise HTTPException(
            status_code=422,
            detail=f"{spec.pg_key}: значение задаётся в соответствующем "
                   "разделе Mini App, а не вручную")
    chat_id = _chat_id_or_none(x_chat_id)
    await _prompt_require_edit(request, user, spec, chat_id)
    cache: ConfigCache = get_cache(request)
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    store = _prompt_journal_or_none(cache)
    if store is None:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    try:
        result = await prompt_policy.restore_baseline(
            spec.block_id, scope=_prompt_scope_of(chat_id), chat_id=chat_id,
            actor=str(user.id), cache=cache, store=store)
    except prompt_policy.PromptPermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    except prompt_policy.JournalUnavailable:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    except prompt_policy.PromptJournalError:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен (R6)")
    if result.get("reason") == "journal_unavailable":
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    logger.info("[api] prompt baseline restore | block=%s | scope=%s | "
                "chat=%s | applied=%s | reason=%s | by=%s", spec.block_id,
                _prompt_scope_of(chat_id), chat_id, result.get("applied"),
                result.get("reason"), user.id)
    return await _prompt_finish_baseline(request, user, spec, chat_id, result)


@api_router.post("/prompts/{prompt_key}/factory/restore")
async def post_prompt_factory_restore(
    request: Request,
    prompt_key: str,
    payload: PromptFactoryRestoreRequest,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """«Вернуть исходную из кода» — подтверждённая активация (§2.4 п.7).

    422 без ``confirm=true``; ``factory_unverifiable`` при сломанной печати
    (значение не меняется); owner baseline этим действием не снимается.
    """
    spec = _prompt_block_or_404(prompt_key)
    _prompt_value_scope(spec)
    chat_id = _chat_id_or_none(x_chat_id)
    await _prompt_require_edit(request, user, spec, chat_id)
    if payload.confirm is not True:
        raise HTTPException(
            status_code=422,
            detail={"code": "confirmation_required",
                    "reason_text": _PROMPT_BASELINE_REASONS[
                        "confirmation_required"]})
    cache: ConfigCache = get_cache(request)
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    store = _prompt_journal_or_none(cache)
    if store is None:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    try:
        result = await prompt_policy.restore_shipped_factory(
            spec.block_id, scope=_prompt_scope_of(chat_id), chat_id=chat_id,
            actor=str(user.id), cache=cache, store=store, confirm=True)
    except prompt_policy.PromptPermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    except prompt_policy.JournalUnavailable:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    except prompt_policy.PromptJournalError:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен (R6)")
    if result.get("reason") == "journal_unavailable":
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    logger.info("[api] prompt factory restore | block=%s | scope=%s | chat=%s "
                "| applied=%s | reason=%s | by=%s", spec.block_id,
                _prompt_scope_of(chat_id), chat_id, result.get("applied"),
                result.get("reason"), user.id)
    result = dict(result)
    result["reason_text"] = _prompt_baseline_reason_text(result)
    result["active_unchanged"] = not bool(result.get("applied"))
    return _prompt_with_baseline_state(result)


@api_router.post("/prompts/revisions/{revision_id}/copy-to-global")
async def post_prompt_copy_to_global(
    request: Request,
    revision_id: str,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    payload: PromptCopyToGlobalRequest | None = None,
):
    """«Скопировать как новую глобальную версию» (§2.4 п.8).

    Текст чужого чата становится НОВОЙ ревизией global-scope:
    ``origin='restored'``, ``reason='copied_from_chat:<revision_id>'``.
    ``revision_id`` источника не перепривязывается, активный текст не
    меняется (копирование не активирует). Права: доступ к чату-источнику и
    право записи глобального значения этого промпта.
    """
    cache: ConfigCache = get_cache(request)
    store = _prompt_journal_or_none(cache)
    await _prompt_require_revision_view(request, user, cache, store,
                                        revision_id)
    row = await store.get_revision(revision_id)
    spec = prompt_reg.block(row.block_id)
    if row.scope != "chat" or row.chat_id is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "copy_source_not_chat",
                    "reason_text": _PROMPT_BASELINE_REASONS[
                        "copy_source_not_chat"]})
    await _prompt_require_edit(request, user, spec, None)
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    target_chat_id = (payload.target_chat_id if payload is not None else None)
    try:
        result = await prompt_policy.copy_revision_to_global(
            spec.block_id, revision_id, actor=str(user.id), cache=cache,
            store=store, target_chat_id=target_chat_id)
    except prompt_policy.PromptPermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    except prompt_policy.JournalUnavailable:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен")
    except prompt_policy.PromptJournalError:
        raise HTTPException(status_code=503,
                            detail="журнал версий недоступен (R6)")
    logger.info("[api] prompt revision copy-to-global | block=%s | src=%s | "
                "chat=%s | new=%s | by=%s", spec.block_id,
                str(revision_id)[:20], row.chat_id,
                str(result.get("revision_id"))[:20], user.id)
    if not result.get("applied"):
        raise HTTPException(
            status_code=422,
            detail={"code": result.get("reason"),
                    "reason_text": _prompt_baseline_reason_text(result)})
    result["reason_text"] = _prompt_baseline_reason_text(result)
    return result


# ═══ EVOL-019/020/021/014 (Wave 4 UI wiring) ═══════════════════════════════
# HTTP-слой над УЖЕ принятыми сервисами; новых store/агрегаторов и второй
# конфигурации нет:
#   * EVOL-019 — `POST /api/vision/recognition-check` поверх
#     `mca_vision.recognition_check()` (структурированные состояния вместо
#     одного «ок» по HTTP 200; проверка делает ОДИН реальный запрос — платный
#     вызов, о чём ответ говорит явно через `paid_call`/`budget_note`);
#   * EVOL-020 — `GET /api/experience/pipeline` поверх
#     `experience_diagnostics` (8 стадий, реальные отметки времени, окна
#     24ч/7д/30д, причины пропусков, классификатор состояния);
#   * EVOL-021 — `GET /api/episodes/feed|recovery|{episode_id}` поверх
#     `episode_diagnostics` (смысловые эпизоды + группа восстановления +
#     карточка РОВНО выбранного эпизода разрешённого чата);
#   * EVOL-014 — `GET/POST /api/initiative/meme-settings` поверх
#     `meme_initiative` (настройки мемов, квота, аналитика, шаблон промпта).
# R17: ни ключ Vision, ни base_url, ни сырое тело провайдера в ответ не
# попадают — только классы/коды/длины; образец содержимого ограничен сервисом.

# ── EVOL-019: «Проверить распознавание» ────────────────────────────────────
# Отдельный rate-limit от `/api/vision/test`: это ДРУГОЕ действие (не
# «проверить подключение»), и общий счётчик позволил бы обойти ограничение
# чередованием кнопок. Политика та же (10 с, платный вызов).
_VISION_RECOGNITION_MIN_INTERVAL = 10.0
_VISION_RECOGNITION_LAST: dict[int, float] = {}
_VISION_RECOGNITION_TTL = 3600.0


def reset_vision_recognition_rate_limit() -> None:
    """Тестовая точка сброса серверного rate-limit проверки распознавания."""
    _VISION_RECOGNITION_LAST.clear()


def _prune_vision_recognition_last(now: float) -> None:
    if len(_VISION_RECOGNITION_LAST) < 256:
        return
    stale = [k for k, ts in _VISION_RECOGNITION_LAST.items()
             if now - ts > _VISION_RECOGNITION_TTL]
    for k in stale:
        _VISION_RECOGNITION_LAST.pop(k, None)


@api_router.post("/vision/recognition-check")
async def post_vision_recognition_check(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: int | None = Query(default=None),
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """EVOL-019: «Проверить распознавание» — структурированный результат.

    В отличие от `POST /api/vision/test` («Проверить подключение»), проверяет
    ВЕСЬ путь: конфигурация → доступность провайдера → принятие медиа →
    завершённость распознавания → полученное содержимое → производная
    готовность pipeline. HTTP 200 с не-JSON/неверной схемой/пустым
    содержимым НЕ считается работающим распознаванием — ответ приходит с
    `state` (`schema_invalid`/`content_empty`/...) и `terminal_reason`.

    Права — как у `/api/vision/test` (global admin ИЛИ право на
    `keys.vision_api_key`); 429 — повтор чаще 10 секунд; 503 — проверка
    недоступна (сервис бросил исключение). Ответ всегда 200 с честными
    полями: `config_ok`/`provider_reachable`/`media_accepted`/
    `recognition_completed`/`content_received`/`duration_ms`/`model`/
    `timestamp`/`terminal_reason`/`pipeline`/`media_coverage`/`paid_call`.
    """
    cache: ConfigCache = get_cache(request)
    ctx = await _ctx_global_admin(cache, user)
    if not (ctx.is_global_admin or can_view_key_value(
            cache, user.id, "keys.vision_api_key")):
        raise HTTPException(status_code=403,
                            detail="нет прав на управление ключом vision")
    now = time.monotonic()
    _prune_vision_recognition_last(now)
    if now - _VISION_RECOGNITION_LAST.get(user.id, 0.0) \
            < _VISION_RECOGNITION_MIN_INTERVAL:
        raise HTTPException(status_code=429,
                            detail="повтор проверки чаще 10 секунд")
    _VISION_RECOGNITION_LAST[user.id] = now
    scope_chat = await _vision_chat_scope(cache, user, chat_id, x_chat_id)
    from services import mca_vision
    try:
        result = await mca_vision.recognition_check(chat_id=scope_chat)
    except Exception:
        logger.warning("[api] vision recognition check failed", exc_info=True)
        raise HTTPException(status_code=503,
                            detail="проверка распознавания недоступна")
    out = dict(result)
    # Чат-скоуп, в котором считались модуль/типы медиа: без него UI не может
    # отличить «модуль выключен глобально» от «выключен в этом чате».
    out["chat_id"] = scope_chat
    return out


# ── EVOL-020: цепочка опыта (8 стадий) ─────────────────────────────────────

@api_router.get("/experience/pipeline")
async def get_experience_pipeline(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: int | None = Query(default=None),
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """EVOL-020: состояние цепочки опыта по ФАКТИЧЕСКИМ отметкам.

    Источник — `services.experience_diagnostics` (те же таблицы/события, что
    у витрины «Опыт»): 8 стадий (`order`), счётчики за 24ч/7д/30д, реальные
    `last_run_at`/`last_success_at`, причины пропусков, классификатор
    (`working`/`idle`/`broken`/`disabled`/`stale`/`never_run`) и словарь
    определений. `reason_details` — причины по стадиям за 7 дней (типизированные
    события; пусто — честно пусто). Ничего не пишет, внешних вызовов нет.

    RBAC — прецедент `/api/oversight/experience/funnel`: global admin.
    `chat_id`/`X-Chat-Id` сужает срез до РАЗРЕШЁННОГО чата; чужой чат → None
    (глобальный срез, без утечки per-chat данных).
    """
    cache: ConfigCache = get_cache(request)
    ctx = await _ctx_global_admin(cache, user)
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403,
                            detail="нет прав на диагностику цепочки опыта")
    from services import lore_runtime
    db = lore_runtime.get_lore_db()
    if db is None:
        raise HTTPException(status_code=503, detail="локальная БД недоступна")
    scope_chat = await _scoped_chat_or_none(cache, user, chat_id, x_chat_id)
    from services import experience_diagnostics as exp_diag
    snapshot = await exp_diag.experience_pipeline_snapshot(db,
                                                          chat_id=scope_chat)
    try:
        reasons = await exp_diag.experience_pipeline_reasons(
            db, chat_id=scope_chat)
    except Exception:
        logger.warning("[api] experience reasons failed — fail-open",
                       exc_info=True)
        reasons = {"items": [], "window_seconds": None}
    snapshot["reason_details"] = reasons.get("items") or []
    snapshot["reasons_window_seconds"] = reasons.get("window_seconds")
    return snapshot


# ── EVOL-021: смысловые эпизоды (лента/восстановление/карточка) ─────────────

async def _require_chat_access(request: Request, user: WebAppUser,
                               chat_id: int) -> None:
    """Чат-скоуп (TH-1): доступ к чату проверяется ДО чтения; чужой → 403
    без раскрытия существования (прецедент `web/api/stories.py`)."""
    cache = get_cache(request)
    try:
        ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    except Exception:
        raise HTTPException(status_code=403,
                            detail="permission denied") from None
    if not access_srv.can_access_chat(ctx, chat_id):
        raise HTTPException(status_code=403, detail="permission denied")


def _episodes_no_chat() -> dict:
    """Честное «выберите чат»: эпизоды живут в конкретном чате."""
    return {"enabled": True, "state": "no_chat", "chat_id": None,
            "generated_at": int(time.time()), "items": [],
            "requires_recovery": None, "last_build": None,
            "message": "Выберите чат — эпизоды показываются для выбранного чата"}


def _episodes_db_unavailable() -> dict:
    return {"enabled": True, "state": "unavailable", "chat_id": None,
            "generated_at": int(time.time()), "items": [],
            "requires_recovery": None, "last_build": None,
            "message": "Эпизоды недоступны: локальная БД не открыта"}


@api_router.get("/episodes/feed")
async def get_episodes_feed(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """EVOL-021: лента смысловых эпизодов разрешённого чата.

    В ленту попадают ТОЛЬКО эпизоды с восстановленным описанием (пустые
    технические записи не выдаются за «новые истории»); незавершённые
    сгруппированы в `requires_recovery` с реальной причиной и числом.
    `last_build` — последняя сборка из существующего прогресса витрины.
    Пустой архив → честный `state=empty`, без выдуманных заголовков.
    """
    chat_id = _chat_id_or_none(x_chat_id)
    if chat_id is None:
        return _episodes_no_chat()
    await _require_chat_access(request, user, chat_id)
    from services import lore_runtime
    db = lore_runtime.get_lore_db()
    if db is None:
        return _episodes_db_unavailable()
    from services import episode_diagnostics as ed
    return await ed.episode_feed(db, chat_id, limit=limit)


@api_router.get("/episodes/recovery")
async def get_episodes_recovery(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """EVOL-021: группа «Требуют восстановления» (свёрнутая по умолчанию).

    Каждый элемент несёт реальную причину (`no_source_messages`/
    `no_substantive_text`/`summary_not_built`/`title_stub_only`) и статус
    (`unrecoverable`/`pending_rebuild`). Архив не удаляется, новые сюжеты
    не генерируются.
    """
    chat_id = _chat_id_or_none(x_chat_id)
    if chat_id is None:
        return {"enabled": True, "state": "no_chat", "chat_id": None,
                "generated_at": int(time.time()), "count": 0, "items": [],
                "by_reason": [], "truncated": False,
                "group": "requires_recovery",
                "group_label": "Требуют восстановления",
                "message": "Выберите чат — группа считается для выбранного чата"}
    await _require_chat_access(request, user, chat_id)
    from services import lore_runtime
    db = lore_runtime.get_lore_db()
    if db is None:
        return {"enabled": True, "state": "unavailable", "chat_id": chat_id,
                "generated_at": int(time.time()), "count": 0, "items": [],
                "by_reason": [], "truncated": False,
                "group": "requires_recovery",
                "group_label": "Требуют восстановления",
                "message": "Эпизоды недоступны: локальная БД не открыта"}
    from services import episode_diagnostics as ed
    return await ed.recovery_group(db, chat_id, limit=limit)


@api_router.get("/episodes/{episode_id}")
async def get_episode_card(
    request: Request,
    episode_id: str,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """EVOL-021: карточка РОВНО выбранного эпизода (не «общий каталог»).

    Изоляция чатов проверяется ДО чтения: эпизод чужого чата и
    несуществующий одинаково дают 404 без раскрытия существования
    (сервис тоже возвращает None при чужом `chat_id`).
    """
    chat_id = _chat_id_or_none(x_chat_id)
    if chat_id is None:
        raise HTTPException(status_code=422, detail="нужен X-Chat-Id")
    await _require_chat_access(request, user, chat_id)
    from services import lore_runtime
    db = lore_runtime.get_lore_db()
    if db is None:
        raise HTTPException(status_code=503, detail="локальная БД недоступна")
    from services import episode_diagnostics as ed
    card = await ed.episode_card(db, chat_id, str(episode_id))
    if card is None:
        raise HTTPException(status_code=404, detail="эпизод не найден")
    return card


# ── EVOL-014: настройки мемов внутри модуля «Инициатива» ───────────────────
# Мастер модуля (`flags.initiative_enabled`) НЕ дублируется: мемы имеют свой
# ключ (`flags.meme_initiative_enabled`), отдельный от текстовой инициативы.
# Запись идёт тем же per-chat override-путём, что и остальные настройки чата
# (POST /api/config не подходит: `initiative.meme_*` — не ключи каталога).
# Тихие часы: `HH:MM-HH:MM` (пусто = не заданы). Часы строго 00–23, минуты
# 00–59 — «25:00-26:00» не время суток и отклоняется (422), а не сохраняется.
_MEME_QUIET_HOURS_RE = (
    r"^(?:(?:[01]?\d|2[0-3]):[0-5]\d-(?:[01]?\d|2[0-3]):[0-5]\d)?$"
)

#: Поля потолка длины: у них ТРИ состояния (см. `MemeSettingsUpdate`).
_MEME_LENGTH_FIELDS = ("length_limit", "length_override")
#: Верхняя граница, которую принимает форма (0/пусто = авто, не «нет длины»).
_MEME_LENGTH_MAX = 8000
_MEME_LENGTH_ERROR = ("Потолок длины: целое число больше нуля или пусто "
                      "(авто)")


def _meme_length_field_error(field: str, message: str) -> HTTPException:
    """422 в форме Pydantic-списка: клиент показывает причину У ПОЛЯ."""
    return HTTPException(status_code=422,
                         detail=[{"loc": ["body", field], "msg": message}])


def _parse_length_ceiling(field: str, value) -> int | None:
    """Строгий разбор потолка длины: ``None`` = АВТО (§1.4.1).

    Пусто/``null``/пробелы → авто (снятие чатового потолка). Положительное
    целое → фиксированный потолок. Отрицательное, десятичное или текст →
    точная ошибка поля, а не «тихо стало нулём». Исторический ``0`` читается
    как авто (совместимость), но сам он здесь НЕ записывается: снятие
    переопределения — отдельный путь сохранения.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise _meme_length_field_error(field, _MEME_LENGTH_ERROR)
    if isinstance(value, (int, float)):
        number = float(value)
        if number != int(number):
            raise _meme_length_field_error(
                field, "Потолок длины: нужно целое число, а не дробное")
        number = int(number)
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            number = int(text)
        except (TypeError, ValueError):
            raise _meme_length_field_error(field, _MEME_LENGTH_ERROR)
    if number < 0:
        raise _meme_length_field_error(
            field, "Потолок длины: число не может быть отрицательным")
    if number == 0:
        # Историческая совместимость: 0 читался как «не задано» — это авто.
        return None
    if number > _MEME_LENGTH_MAX:
        raise _meme_length_field_error(
            field, f"Потолок длины: не больше {_MEME_LENGTH_MAX} символов")
    return int(number)


class MemeSettingsUpdate(BaseModel):
    """Частичная правка настроек мемов (все поля опциональны).

    Границы совпадают с валидацией сервиса (`meme_initiative.load_settings`):
    квота `0` = выключено, окно ≥ 1, вероятность 0..1, тихие часы
    `HH:MM-HH:MM` (пусто = не заданы). `summarizer_model` пустой = наследовать
    общий суммаризатор. Мастер модуля здесь отсутствует намеренно.

    `extra="forbid"`: неизвестное имя поля — ошибка запроса (422), а не
    молчаливый no-op. Иначе клиент, собранный по другому имени (например
    `joke_prompt`/`image_prompt` вместо `prompt_joke`/`prompt_image`), получал
    бы 422 «нет изменений» или 200 без сохранения и искренне считал правку
    сохранённой. Цена — ровно один честный отказ на опечатку в имени поля.
    """
    model_config = {"extra": "forbid"}

    enabled: bool | None = None
    window_messages: int | None = Field(default=None, ge=1, le=5000)
    daily_limit: int | None = Field(default=None, ge=0, le=50)
    cooldown_seconds: int | None = Field(default=None, ge=0, le=604800)
    min_messages: int | None = Field(default=None, ge=0, le=500)
    trigger_probability: float | None = Field(default=None, ge=0, le=1)
    summarizer_model: str | None = Field(default=None, max_length=120)
    quiet_hours: str | None = Field(default=None, max_length=11)
    # P0.5 (§1.4.1): ТРИ состояния, а не два. Поле, которого нет в теле =
    # «не менять». Поле, пришедшее пустым (`null`/`""`/пробелы) = АВТО
    # (снять чатовый потолок → наследование). Положительное целое =
    # фиксированный потолок. Поэтому тип принимает и строку: пустое поле
    # формы приходит строкой, а точную ошибку ввода даёт наш разбор
    # (`_parse_length_ceiling`), а не общий текст валидатора.
    length_limit: int | float | str | None = None
    length_override: int | float | str | None = None
    # MEME-PIPELINE-REFactor-01 (§3 ТЗ, P2): два РЕДАКТИРУЕМЫХ промпта мемов.
    # Это чатовое переопределение ключей каталога `prompts.meme_joke` /
    # `prompts.meme_image` (уровень чата). Пустая строка = снять
    # переопределение (действует глобальный слой → заводской текст).
    # Длины здесь НЕ ограничиваем: инструкции модели не режем искусственно.
    prompt_joke: str | None = None
    prompt_image: str | None = None
    updated_at: str | None = None


def _meme_payload_field_map() -> dict[str, str]:
    """Поле API → ключ параметра чата (единый источник соответствия).

    Промпты мемов — штатные ключи каталога (`prompts.meme_joke` /
    `prompts.meme_image`); их pg_key берётся у блоков реестра, литералов здесь
    нет (иначе второй источник правды для того же ключа).
    """
    from services import meme_initiative as mi
    return {
        "enabled": mi.KEY_ENABLED,
        "window_messages": mi.KEY_WINDOW,
        "daily_limit": mi.KEY_DAILY_LIMIT,
        "cooldown_seconds": mi.KEY_COOLDOWN,
        "min_messages": mi.KEY_MIN_MESSAGES,
        "trigger_probability": mi.KEY_PROBABILITY,
        "summarizer_model": mi.KEY_SUMMARIZER_MODEL,
        "quiet_hours": mi.KEY_QUIET_HOURS,
        "length_limit": mi.KEY_LENGTH_ADMIN,
        "length_override": mi.KEY_LENGTH_OVERRIDE,
        "prompt_joke": mi.prompt_setting_key(mi.JOKE_PROMPT_BLOCK_ID),
        "prompt_image": mi.prompt_setting_key(mi.IMAGE_PROMPT_BLOCK_ID),
    }


def _meme_template_guard(key: str, value: Any) -> None:
    """422 на невалидный шаблон картинки (≥2 `{joke}`), иначе — no-op.

    Один и тот же гейт на ВСЕХ путях записи шаблона (карточка мемов и
    `POST /api/config`): конфигурация с двумя приклолами не сохраняется молча.
    """
    from services import meme_initiative as mi
    if key != mi.prompt_setting_key(mi.IMAGE_PROMPT_BLOCK_ID):
        return
    reason = mi.template_validation_error(str(value))
    if reason:
        raise HTTPException(status_code=422, detail=f"{key}: {reason}")


_RANDOM_PRIMARY_KEY = "random.primary_provider"
_RANDOM_ORDER_KEY = "random.fallback_order"
# Глобальные QRNG-настройки селектора, для которых явное «сбросить к
# наследованию» (удалить строку → заводской дефолт) — штатное действие UI.
_GLOBAL_RANDOM_RESET_KEYS = frozenset({
    "random.primary_provider",
    "random.fallback_order",
    "random.fallback_enabled",
})


def _random_selector_guard(cache, prepared: list[dict], *,
                           removed_keys=frozenset()) -> None:
    """Кросс-полевой инвариант селектора QRNG P3: primary ∉ fallback_order.

    Проверяется ИТОГОВОЕ состояние пакетной записи (значение из payload, иначе
    текущее сохранённое). Заводской порядок (строки в bot_settings нет) не
    проверяется: он выводится относительно действующего primary и сам его
    исключает. Осознанный 422 вместо тихой правки чужого поля."""
    from services import mca_random_source as random_source
    removed = set(removed_keys or ())
    primary = None
    order = None
    order_present = False
    for entry in prepared:
        if entry.get("mode") == "inherit":
            continue
        if entry["key"] == _RANDOM_PRIMARY_KEY:
            primary = entry["value"]
        elif entry["key"] == _RANDOM_ORDER_KEY:
            order = entry["value"]
            order_present = True
    if primary is None and _RANDOM_PRIMARY_KEY not in removed:
        try:
            primary = cache.get(_RANDOM_PRIMARY_KEY, None)
        except Exception:
            primary = None
    if _RANDOM_ORDER_KEY in removed:
        return                # сброс к заводскому порядку — производный
    if not order_present:
        try:
            saved = cache.get(_RANDOM_ORDER_KEY, None)
        except Exception:
            saved = None
        if saved is None:
            return            # заводской порядок — производный, не хранится
        order = saved
    text = str(primary or "").strip()
    primary_id = (random_source.canonical_provider_id(text)
                  or random_source.DEFAULT_PRIMARY_PROVIDER)
    items = random_source.normalize_fallback_order(order)
    if primary_id in items:
        raise HTTPException(
            status_code=422,
            detail=(f"{_RANDOM_ORDER_KEY}: основной провайдер "
                    f"{primary_id!r} не может быть в запасном порядке — "
                    "исключите его из списка"))


async def _meme_settings_payload(chat_id: int, db, visible=None) -> dict:
    """Полный срез настроек мемов для витрины модуля «Инициатива».

    Всё читается существующими функциями сервиса; витрина не считает
    собственных квот/счётчиков и НЕ подставляет заводской шаблон вместо
    действующего: числа бюджета считаются от ЭФФЕКТИВНОГО шаблона картинки
    (чат → глобальный → заводской), той же функцией `resolve_meme_budget`,
    что и в рантайме. Иначе витрина показывала бы один J, а пайплайн работал
    с другим. `availability.reason` — конкретная причина недоступности
    (инициатива выключена / мемы выключены / image-провайдер не настроен /
    схема квоты отсутствует), а не общее «не работает».

    ``visible`` — действующее решение по ключу промпта (M1-C). Текст
    ресурса, который матрица чата не разрешает, не читается и не отдаётся:
    поля помечаются существующим ``source: "unavailable"`` («не прочитан»),
    как при любой недоступности чтения.
    """
    from services import meme_initiative as mi
    cfg = await mi.load_settings(chat_id)
    ledger = (await asyncio.to_thread(mi.open_ledger, db)
              if db is not None else None)
    day = mi.day_window(chat_id)
    quota = await asyncio.to_thread(
        mi.quota_view, ledger, chat_id=chat_id, day=day,
        limit=cfg.daily_limit)
    analytics = await asyncio.to_thread(
        mi.analytics_snapshot, ledger, chat_id=chat_id, day=day,
        limit=cfg.daily_limit)
    availability = await mi.availability(chat_id, settings=cfg, ledger=ledger)
    try:
        model_chars = await mi.model_prompt_chars()
    except Exception:
        model_chars = None
    prompts: dict[str, Any] = {}
    prompt_specs = (
        ("image", mi.IMAGE_PROMPT_BLOCK_ID, mi.MEME_IMAGE_PROMPT),
        ("joke", mi.JOKE_PROMPT_BLOCK_ID, mi.MEME_JOKE_PROMPT),
        ("summary", mi.SUMMARY_PROMPT_BLOCK_ID, mi.MEME_SUMMARY_SYSTEM_PROMPT),
    )
    for name, block_id, factory in prompt_specs:
        setting_key = mi.prompt_setting_key(block_id)
        if visible is not None and not visible(setting_key):
            prompts[name] = {"block_id": block_id, "text": "",
                             "source": "unavailable",
                             "differs_from_factory": False,
                             "factory_revision": "", "revision": 0,
                             "setting_key": setting_key}
            continue
        try:
            prompts[name] = await mi.effective_meme_prompt(
                chat_id, block_id, factory=factory)
        except Exception:
            logger.debug("[api] meme prompt view failed | block=%s", block_id,
                         exc_info=True)
            prompts[name] = {"block_id": block_id, "text": "",
                             "source": "unavailable",
                             "differs_from_factory": False,
                             "factory_revision": "", "revision": 0,
                             "setting_key": mi.prompt_setting_key(block_id)}
    template = str((prompts.get("image") or {}).get("text") or "")
    budget = mi.resolve_meme_budget(
        model_chars=model_chars, admin=cfg.length_admin,
        explicit=cfg.length_override, template=template)
    template_error = mi.template_validation_error(template)
    skip_reasons = dict(analytics.get("skip_reasons") or {})
    return {
        "chat_id": int(chat_id),
        "generated_at": int(time.time()),
        "settings": cfg.as_dict(),
        "availability": availability,
        "quota": quota,
        "analytics": analytics,
        "day": {"bucket": day.bucket,
                "timezone_name": day.timezone_name,
                "timezone_source": day.timezone_source,
                "next_reset": day.next_reset_iso},
        # Три числа §3 ТЗ одной структурой: потолок итогового промпта (L),
        # длина шаблона (T) и бюджет прикола (J = max(0, L - T)) — ровно те же
        # имена, что у `MemeBudget`, без совместимых алиасов (P4 перевёл на них
        # карточку): одно число — одно имя. P0.5: `mode`/`known` различают
        # «фиксированный потолок» и «авто» (в авто `joke_budget` = null).
        "length_limit": budget.as_dict(),
        "template": {
            "text": template,
            "source": str((prompts.get("image") or {}).get("source") or ""),
            "placeholders": mi.joke_placeholder_count(template),
            "valid": not template_error,
            "error": template_error,
        },
        "image_prefix": mi.MEME_IMAGE_PROMPT,
        "prompts": prompts,
        "delivery": {
            "output_kind": mi.OUTPUT_KIND,
            "blocks_text_initiative": mi.blocks_text_initiative(),
            "publish_blocked_count": int(skip_reasons.get(mi.SKIP_PUBLISH, 0)),
            "skip_reasons": skip_reasons,
            "stages": list(mi.STAGES),
            # §1.3 P0: цепочка событий свежей попытки. Генерация и доставка
            # различаются: `image_ready` — картинка готова, `publication_sent`
            # — реально доставлено. Пусто → «нет данных», не нули.
            "events": list(analytics.get("events") or ()),
            "event_names": list(mi.MEME_EVENTS),
        },
        "schema_present": bool(
            ledger is not None
            and await asyncio.to_thread(ledger.table_present)),
        "defaults": {
            "enabled": mi.DEFAULT_ENABLED,
            "window_messages": mi.DEFAULT_WINDOW_MESSAGES,
            "daily_limit": mi.DEFAULT_DAILY_LIMIT,
            "cooldown_seconds": mi.DEFAULT_COOLDOWN_SECONDS,
            "min_messages": mi.DEFAULT_MIN_MESSAGES,
            "trigger_probability": mi.DEFAULT_TRIGGER_PROBABILITY,
        },
        "master_key": "flags.initiative_enabled",
        "own_key": mi.KEY_ENABLED,
    }


@api_router.get("/initiative/meme-settings")
async def get_meme_settings(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """EVOL-014: настройки мемов + квота дня + аналитика по стадиям.

    Права — доступ к чату (чтение). Без `X-Chat-Id` → 422: мемы включаются
    и квотируются ПО ЧАТУ, глобального «включено для всех» здесь нет.
    """
    chat_id = _chat_id_or_none(x_chat_id)
    if chat_id is None:
        raise HTTPException(status_code=422, detail="нужен X-Chat-Id")
    await _require_chat_access(request, user, chat_id)
    from services import lore_runtime
    db = lore_runtime.get_lore_db()
    # M1-C: текст промптов мемов — тот же ресурс; в чате его видимость
    # решает действующая матрица ключа (как у значения в GET /api/config).
    res = await prompt_access.chat_resources(cache=get_cache(request),
                                             user_id=user.id, chat_id=chat_id)
    return await _meme_settings_payload(chat_id, db, visible=res.visible)


@api_router.post("/initiative/meme-settings")
async def post_meme_settings(
    request: Request,
    payload: MemeSettingsUpdate,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """EVOL-014: правка настроек мемов (per-chat override).

    Гейт прав — прецедент `DELETE /api/config/chat/{key}`: в ЛС — владелец,
    в группе — global/local admin. Мастер модуля «Инициатива» НЕ меняется
    (ключ `flags.initiative_enabled` в этом теле отсутствует). Ответ — свежий
    срез (тот же, что GET), чтобы витрина показывала фактическое состояние,
    а не эхо запроса. 409 — оптимистичный конфликт, 422 — недопустимое
    значение, 503 — PostgreSQL недоступен.
    """
    chat_id = _chat_id_or_none(x_chat_id)
    if chat_id is None:
        raise HTTPException(status_code=422, detail="нужен X-Chat-Id")
    cache: ConfigCache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    if chat_params.is_dm_scope(chat_id):
        allowed = bool(ctx.is_dm_owner)
    else:
        allowed = bool(ctx.is_global_admin or ctx.is_local_admin)
    if not allowed:
        raise HTTPException(status_code=403, detail="нет доступа к чату")
    if not cache.pg_available:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    if payload.quiet_hours is not None:
        import re as _re
        if not _re.match(_MEME_QUIET_HOURS_RE, str(payload.quiet_hours)):
            raise HTTPException(
                status_code=422,
                detail="тихие часы: формат HH:MM-HH:MM или пусто")
    field_map = _meme_payload_field_map()
    patch: dict[str, Any] = {}
    removals: list[str] = []
    # P0.5: отличаем «поля нет в теле» (не менять) от «поле пришло пустым»
    # (авто = снять чатовое переопределение). `None` в теле — это решение
    # пользователя, а не отсутствие решения.
    provided = set(getattr(payload, "model_fields_set", set()) or ())
    for field, key in field_map.items():
        value = getattr(payload, field)
        if field in _MEME_LENGTH_FIELDS:
            if field not in provided:
                continue
            number = _parse_length_ceiling(field, value)
            if number is None:
                removals.append(key)
            else:
                patch[key] = int(number)
            continue
        if value is None:
            continue
        if field in ("summarizer_model", "quiet_hours"):
            patch[key] = str(value).strip()
        elif field in ("prompt_joke", "prompt_image"):
            # Пусто/пробельно = снять чатовое переопределение: действует
            # глобальный слой, затем заводской текст. Пустота НЕ обнуляет
            # промпт (иначе мем остался бы без инструкции).
            text = str(value)
            if not text.strip():
                removals.append(key)
                continue
            if field == "prompt_image":
                _meme_template_guard(key, text)
            patch[key] = text
        elif field == "enabled":
            patch[key] = bool(value)
        else:
            patch[key] = value
    if not patch and not removals:
        raise HTTPException(status_code=422, detail="нет изменений")
    root = await chat_params.get_all_chat_params(chat_id, pg=cache.pg)
    overrides = dict(root.get("overrides") or {})
    # Пустая строка = снять переопределение. Если снимать нечего и менять
    # нечего — это не «успешное сохранение», а отсутствие изменений (422).
    removals = [key for key in removals if key in overrides]
    if not patch and not removals:
        raise HTTPException(status_code=422, detail="нет изменений")
    if ctx.is_dm_owner:
        await chat_params.ensure_scope_profile(chat_id, dm=True, pg=cache.pg)
    # §3.4: промптные поля идут ЕДИНЫМ журнальным слоем (ревизия + событие
    # активации + значение), прочие настройки — прежним путём
    # `_write_chat_overrides_with_retry`. Обхода журнала у спец-эндпоинта
    # больше нет (§1 п.1 ТЗ).
    prompt_items: list = []
    prompt_removals: list[str] = []
    settings_patch: dict = {}
    settings_removals: list[str] = []
    for key, value in patch.items():
        spec_block = _prompt_block_for_key(key)
        if spec_block is None:
            settings_patch[key] = value
        else:
            prompt_items.append(prompt_policy.PromptWriteItem(
                block_id=spec_block.block_id, text=str(value),
                expected_updated_at=payload.updated_at))
    for key in removals:
        if _prompt_block_for_key(key) is not None:
            prompt_removals.append(key)
        else:
            settings_removals.append(key)
    prompt_result: dict = {}
    prompt_snapshots: list[dict] = []
    if prompt_items:
        prompt_result = await _write_prompt_items(
            cache, prompt_items, scope="chat", chat_id=chat_id, actor=user.id,
            pg=cache.pg, reason="owner_edit")
        prompt_snapshots = list(prompt_result.get("prompt_snapshots") or [])
    for key in prompt_removals:
        spec_block = _prompt_block_for_key(key)
        try:
            removed = await _remove_prompt_override(
                cache, spec_block, chat_id=chat_id, actor=user.id,
                pg=cache.pg)
        except prompt_policy.JournalUnavailable as exc:
            logger.warning("[api] журнал промптов недоступен — override не "
                           "снят | key=%s | reason=%s", key, exc)
            raise HTTPException(status_code=503,
                                detail=PROMPT_JOURNAL_UNAVAILABLE)
        if removed.get("applied"):
            prompt_snapshots.append({"key": key,
                                     "revision_id": removed.get("revision_id",
                                                                "")})
    if settings_patch or settings_removals:
        try:
            fresh = await chat_params.get_all_chat_params(chat_id, pg=cache.pg)
            fresh_overrides = dict((fresh or {}).get("overrides") or {})
            for key in settings_removals:
                fresh_overrides.pop(key, None)
            fresh_overrides.update(settings_patch)
            meta = dict((fresh or {}).get("meta") or {})
            meta["updated_by"] = user.id

            async def _recheck_meme_rights() -> None:
                """C3: тот же гейт, что в начале запроса, перед retry."""
                fresh_ctx = await roles_srv.access_for(
                    user.id, chat_id, cache=cache)
                if chat_params.is_dm_scope(chat_id):
                    still_allowed = bool(fresh_ctx.is_dm_owner)
                else:
                    still_allowed = bool(fresh_ctx.is_global_admin
                                         or fresh_ctx.is_local_admin)
                if not still_allowed:
                    raise HTTPException(
                        status_code=403,
                        detail={"code": "denied",
                                "keys": sorted(settings_patch),
                                "message": "права на настройки мемов "
                                           "отозваны во время сохранения"})

            await _write_chat_overrides_with_retry(
                chat_id, fresh_overrides, meta, cache,
                expected_updated_at=(
                    None if (prompt_items or prompt_removals)
                    else payload.updated_at),
                recheck=_recheck_meme_rights)
        except chat_params.ChatParamsConflict as exc:
            if prompt_items or prompt_removals:
                # §3.5: промпты уже закоммичены — честный частичный отчёт.
                raise HTTPException(
                    status_code=503,
                    detail={"code": "partial_save",
                            "message": "Промпты сохранены, остальные настройки "
                                       "— нет: значение изменено другим путём",
                            "applied": list(prompt_result.get("applied") or []),
                            "rejected": [{"key": key, "reason": "conflict"}
                                         for key in sorted(settings_patch)],
                            "current_updated_at": exc.current_updated_at,
                            "prompt_snapshots": prompt_snapshots})
            raise HTTPException(
                status_code=409,
                detail={"code": "conflict",
                        "current_updated_at": exc.current_updated_at,
                        "conflicting": getattr(exc, "conflicting", []) or [],
                        "applied": []})
    logger.info("[api] meme settings updated | chat=%s | keys=%s | prompts=%s"
                " | by=%s", chat_id, sorted(patch),
                sorted(row["key"] for row in prompt_snapshots), user.id)
    from services import lore_runtime
    db = lore_runtime.get_lore_db()
    res = await prompt_access.chat_resources(cache=cache, user_id=user.id,
                                             chat_id=chat_id)
    payload_out = await _meme_settings_payload(chat_id, db,
                                               visible=res.visible)
    if prompt_snapshots:
        payload_out["prompt_snapshots"] = prompt_snapshots
    skipped_same = list(prompt_result.get("skipped_same") or [])
    if skipped_same:
        payload_out["skipped_same"] = skipped_same
    return payload_out


# WEB-SEARCH-QUALITY-01: Search module admin API (status/probe/run/trace).
# Separate file zone `web/api/search_admin.py` (precedent social_sources);
# router included here before app-level inclusion so /api prefix applies.
from web.api.search_admin import (  # noqa: E402
    search_admin_router as _search_admin_router,
)
api_router.include_router(_search_admin_router)
