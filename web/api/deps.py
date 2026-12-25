"""Epic 85 (84.6) — FastAPI-зависимости: TMA-initData-валидация + RBAC.

get_tma_user: initData из заголовка X-Telegram-Init-Data (query «initData» /
JSON-тело «initData» — фолбеки), валидация
aiogram.utils.web_app.safe_parse_webapp_init_data (HMAC, ValueError → 401),
свежесть auth_date ≤ 24 ч (401). BOT_TOKEN — из settings.API_TOKEN (R17:
единственный источник, 84.6).

requires_permission(required) — фабрика FastAPI-dependency: роль юзера из
bot_admins (ConfigCache), матчинг services/permissions.py (84.14.2); нет
права → 403. MAC-DEF-01: глобальный админ (role_type `global_admin`,
legacy-роль `admin` или wildcard) проходит любой такой гейт — тот же канон,
что `user_is_global_admin`. Неизвестный Telegram ID → роль по умолчанию «user» (пустые
права): для /api/me|/api/status — ОК, для POST — 403 (84.6).
"""
import json
import logging
import math
import os
import time
from typing import Annotated

from aiogram.utils.web_app import WebAppUser, safe_parse_webapp_init_data
from fastapi import Depends, Header, HTTPException, Request

from config.settings import settings
from services.config_cache import ConfigCache
from services.permissions import (
    Permissions,
    requires_permission as match_permission,
)

def _tma_auth_max_age() -> float:
    """Максимальная свежесть initData в секундах (фин. доработка DevOps):
    TMA_AUTH_MAX_AGE из env, default 86400 (24 ч); 0/отрицательное — НЕ
    проверять свежесть (отладка/безопасные окружения); nan/inf/мусор →
    default (ревью-LOW)."""
    raw = os.getenv("TMA_AUTH_MAX_AGE")
    if raw is None:
        return 86400.0
    try:
        value = float(raw)
    except ValueError:
        logger.warning("[tma-auth] TMA_AUTH_MAX_AGE кривой (%r) → default 86400",
                       raw)
        return 86400.0
    if not math.isfinite(value):
        logger.warning("[tma-auth] TMA_AUTH_MAX_AGE не конечное (%r) → "
                       "default 86400", raw)
        return 86400.0
    return value

logger = logging.getLogger(__name__)


def get_cache(request: Request) -> ConfigCache:
    return request.app.state.cache


def _user_permissions(cache: ConfigCache, telegram_id: int) -> Permissions:
    """Права юзера; неизвестный ID → пустые права (роль user, 84.6)."""
    perms = cache.get_permissions_by_telegram_id(telegram_id)
    if perms is None:
        user_role = cache.get_permissions("user")
        return user_role if user_role is not None else Permissions.from_dict({})
    return perms


async def _init_data_from_json_body(request: Request) -> str | None:
    """JSON-тело {«initData»: ...} — фолбек для нулевых клиентов (84.6)."""
    content_type = (request.headers.get("content-type") or "").lower()
    if "json" not in content_type:
        return None
    try:
        raw = await request.body()
        body = json.loads(raw or b"{}")
    except Exception:
        return None
    return body.get("initData") if isinstance(body, dict) else None


async def get_tma_user(
    request: Request,
    x_telegram_init_data: Annotated[str | None, Header()] = None,
) -> WebAppUser:
    """TMA-auth (84.6): валидный initData → WebAppUser; иначе 401."""
    init_data = x_telegram_init_data
    if not init_data:
        init_data = request.query_params.get("initData")
    if not init_data:
        init_data = await _init_data_from_json_body(request)
    if not init_data:
        request.state.tma_deny_reason = "missing_init_data"
        request.state.guard_path = "web.api.deps.get_tma_user"
        _tma_trace(valid=False, err="missing init data",
                   init_data_len=0, src="none",
                   path=request.url.path)
        raise HTTPException(status_code=401, detail="missing init data")
    try:
        parsed = safe_parse_webapp_init_data(
            token=settings.API_TOKEN, init_data=init_data)
    except ValueError:
        request.state.tma_deny_reason = "invalid_init_data"
        request.state.guard_path = "web.api.deps.get_tma_user"
        _tma_trace(valid=False, err="invalid init data",
                   init_data_len=len(init_data),
                   src=_init_data_src(request, x_telegram_init_data),
                   path=request.url.path)
        raise HTTPException(status_code=401, detail="invalid init data")
    if parsed.user is None:
        request.state.tma_deny_reason = "no_user_in_init_data"
        request.state.guard_path = "web.api.deps.get_tma_user"
        _tma_trace(valid=False, err="no user in init data",
                   init_data_len=len(init_data),
                   src=_init_data_src(request, x_telegram_init_data),
                   path=request.url.path)
        raise HTTPException(status_code=401, detail="no user in init data")
    # Наблюдаемость (web/request_status.py): HMAC подтвердил личность —
    # telegram_id попадает в строку non-2xx ответа (даже если дальше откажет
    # свежесть/права). Никаких других данных в state не кладём.
    request.state.telegram_id = parsed.user.id
    auth_date = parsed.auth_date
    auth_ts = auth_date.timestamp() if hasattr(auth_date, "timestamp") \
        else (auth_date or 0)
    age = time.time() - auth_ts
    max_age = _tma_auth_max_age()
    if max_age > 0 and age > max_age:
        request.state.tma_deny_reason = "init_data_expired"
        request.state.guard_path = "web.api.deps.get_tma_user"
        _tma_trace(valid=False, err="expired", age=age,
                   init_data_len=len(init_data),
                   src=_init_data_src(request, x_telegram_init_data),
                   path=request.url.path)
        raise HTTPException(status_code=401, detail="init data expired")
    src = _init_data_src(request, x_telegram_init_data)
    role = None
    perm = None
    cache_attr = getattr(request.app.state, "cache", None)
    if cache_attr is not None:
        role = cache_attr.get_role(parsed.user.id) or "user"
        perms = _user_permissions(cache_attr, parsed.user.id)
        perm = "wildcard" if perms.wildcard else (
            "actions" if perms.actions else
            ("sections" if perms.sections else "none"))
    request.state.auth_ok = True
    request.state.role_name = role or "user"
    request.state.request_scope = (
        "chat" if (request.headers.get("x-chat-id")
                   or request.query_params.get("chat_id")) else "global")
    _tma_trace(valid=True, user=parsed.user.id,
               age=age, init_data_len=len(init_data),
               src=src, role=role, perm=perm)
    # MOD-ACL-UX-01 M1-C (choke point): единственный момент, когда решение по
    # тексту промпта для этого запроса известно до вызова сервисов. Скоуп
    # ставится здесь и сбрасывается ASGI-middleware; вне HTTP действует
    # `system`.
    from services import prompt_text

    scope = await prompt_text.build_scope(
        cache_attr, parsed.user.id, chat_id=_chat_scope_id(request))
    request.state.prompt_text_scope = scope
    request.state.prompt_text_token = prompt_text.set_scope(scope)
    return parsed.user


def _chat_scope_id(request: Request) -> int | None:
    """Чат запроса: ``X-Chat-Id`` (как у всех ручек) → ``?chat_id=``.

    Иных способов адресации чата в API нет; новый способ — предмет ревью
    (инвариант A подставляет chat во все известные)."""
    raw = request.headers.get("x-chat-id")
    if raw in (None, ""):
        raw = request.query_params.get("chat_id")
    if raw in (None, ""):
        return None
    try:
        return int(str(raw))
    except (TypeError, ValueError):
        return None


def _init_data_src(request: Request, header_value: str | None) -> str:
    """Источник initData для диагностического трейса (84.21.4)."""
    if header_value:
        return "header"
    if request.query_params.get("initData"):
        return "query"
    return "body"


def _tma_trace(valid: bool, err: str | None = None, user: int | None = None,
               role: str | None = None, age: float | None = None,
               init_data_len: int = 0, src: str = "?",
               perm: str | None = None, path: str | None = None) -> None:
    """84.21.4: диагностический лог авторизации ЗА ФЛАГОМ DEBUG_TMA_TRACE.
    БЕЗ содержимого initData (R17): только длина/результат; роль/пермишены —
    для диагностики «прав нет»; path — без query (секреты/initData не
    логировать)."""
    if os.getenv("DEBUG_TMA_TRACE") != "1":
        return
    if valid:
        logger.info(
            "[tma-auth] src=%s user=%s role=%s perm=%s valid=True age=%ss "
            "init_data_len=%s", src, user, role or "?",
            perm or "-", round(age, 1) if age is not None else "?",
            init_data_len)
    else:
        logger.info(
            "[tma-auth] src=%s valid=False reason=%r age=%s init_data_len=%s "
            "path=%s", src, err, round(age, 1) if age is not None else "?",
            init_data_len, path or "-")


async def tma_context(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
) -> WebAppUser:
    """TMA-контекст: user + роль/права в request.state (для маршрутов)."""
    cache: ConfigCache = get_cache(request)
    role_name = cache.get_role(user.id) or "user"
    request.state.user = user
    request.state.role_name = role_name
    request.state.permissions = _user_permissions(cache, user.id)
    return user


def requires_permission(required: str):
    """Фабрика FastAPI-dependency (84.6): нет права → 403.

    MAC-DEF-01: гейт спрашивает `user_has_permission` — тот же канон
    «глобальный админ», что `user_is_global_admin` (role_type
    `global_admin` / legacy-роль `admin` / wildcard). Иначе роль с
    role_type=global_admin, но без wildcard получала 403 на /api/admins,
    /api/roles, /api/cover/* и остальных гейтах секции `access`.
    """

    async def dependency(
        request: Request,
        user: Annotated[WebAppUser, Depends(get_tma_user)],
    ) -> WebAppUser:
        cache: ConfigCache = get_cache(request)
        if not user_has_permission(cache, user.id, required):
            request.state.tma_deny_reason = "permission_denied"
            request.state.guard_path = "web.api.deps.requires_permission"
            raise HTTPException(status_code=403, detail="permission denied")
        return user

    return dependency


def _role_type_of_user(cache: ConfigCache, telegram_id: int) -> str:
    """role_type роли юзера: колонка `bot_roles.role_type` → legacy `admin`
    → custom (канон `services.roles.role_type_of`)."""
    role = cache.get_role(telegram_id)
    try:
        role_data = cache.roles().get(role) if role else None
    except Exception:
        role_data = None
    from services.roles import role_type_of
    return role_type_of(
        role, role_data,
        (role_data or {}).get("role_type") if role_data else None)


def user_is_global_admin(cache: ConfigCache, telegram_id: int) -> bool:
    """Раунд 10 (F-12 §4, Q3) + ASAP 4.2 (D5.7): единая проверка «глобальный
    админ» — role_type `global_admin`, legacy-роль `admin` или wildcard.
    Используется и как FastAPI-dependency, и для точечных проверок внутри
    маршрутов (seeded-стиль мутирует только админ)."""
    perms = _user_permissions(cache, telegram_id)
    return bool(perms.wildcard
                or _role_type_of_user(cache, telegram_id) == "global_admin"
                or cache.get_role(telegram_id) == "admin")


def user_has_permission(cache: ConfigCache, telegram_id: int,
                        required: str) -> bool:
    """MAC-DEF-01: право есть, если его даёт роль (матчинг 84.14.2 —
    `match_permission` не меняется) ИЛИ юзер глобальный админ (тот же
    `user_is_global_admin`: role_type `global_admin`, legacy `admin`,
    wildcard). Глобальный админ проходит; custom-роль без конкретного права
    и обычный юзер — нет."""
    if match_permission(_user_permissions(cache, telegram_id), required):
        return True
    return user_is_global_admin(cache, telegram_id)


def requires_global_admin():
    """Раунд 10 (F-12 §4, Q3): глобальный админ — role_type global_admin
    или wildcard (добавка-гейт; существующие сигнатуры не меняются)."""

    async def dependency(
        request: Request,
        user: Annotated[WebAppUser, Depends(get_tma_user)],
    ) -> WebAppUser:
        if not user_is_global_admin(get_cache(request), user.id):
            request.state.tma_deny_reason = "not_global_admin"
            request.state.guard_path = "web.api.deps.requires_global_admin"
            raise HTTPException(status_code=403,
                                detail="только для глобального админа")
        return user

    return dependency


def can_view_key_value(cache: ConfigCache, telegram_id: int,
                       pg_key: str) -> bool:
    """84.12.4: полное значение ключа видит ТОЛЬКО роль с правом на
    конкретный ключ (key.<cat>.<key>) / секцию keys / wildcard."""
    perms = _user_permissions(cache, telegram_id)
    return match_permission(perms, f"key.{pg_key}")


def can_edit_param(cache: ConfigCache, telegram_id: int,
                   pg_key: str) -> bool:
    """F2 (84.14.2): право на РЕДАКТИРОВАНИЕ параметра (POST /api/config).
    Для категорий кроме keys — param.<category>.<key> (конкретное право в
    params или покрытие секцией категории); для keys — key.<category>.<key>.

    MAC-DEF-02: идентичность глобального админа (role_type `global_admin`,
    legacy `admin`, wildcard — тот же канон `user_is_global_admin`) может
    сохранять глобальные параметры и без явного `param.*`. Видимость полного
    значения секрета (`can_view_key_value`) этим не расширяется: она
    по-прежнему требует права на конкретный ключ."""
    perms = _user_permissions(cache, telegram_id)
    if match_permission(perms, f"param.{pg_key}"):
        return True
    return user_is_global_admin(cache, telegram_id)
