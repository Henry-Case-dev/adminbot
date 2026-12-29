"""Раунд 10 (multi-chat-rbac-byok, F-7 §6, E1) — REST-модуль /api/access/*.

Матрица доступа — services/roles.access_for (глобальный срез + гранты
chat_admins); per-param права — services/access (default_matrix ⊕
DB-overrides ⊕ chat-переопределения). Все эндпоинты — под
Depends(get_tma_user) (401 без initData); менеджмент грантов и
param_permissions — ТОЛЬКО global admin (403 иначе); 404 — профиль/ключ
не найден; 422 — домен ролей/мусор; 409 — конфликт optimistic (нет в
этом модуле — запись chat_params идёт через F-7 set_chat_params).
"""
import asyncio
import inspect
import logging
from typing import Annotated

from aiogram.utils.web_app import WebAppUser
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field

from services import access as access_srv
from services import access_preview as preview_srv
from services import acl_audit
from services import chat_params, chat_keys, chat_usage
from services import roles as roles_srv
from services.access_errors import AccessStorageUnavailable
from services.roles import (
    ROLE_LOCAL_ADMIN,
    ROLE_MODERATOR,
)
from web.api.avatars import (
    chat_display_info,
    chat_display_info_cached,
    global_user_display_info,
)
from web.api.deps import get_cache, get_tma_user

logger = logging.getLogger(__name__)

access_router = APIRouter()

_CHAT_ROLE_DOMAIN = frozenset({ROLE_LOCAL_ADMIN, ROLE_MODERATOR})
# Overall bound for the optional `display=1` Bot API enrichment request.
_CHAT_DISPLAY_ENRICH_TIMEOUT_SECONDS = 4.0
_ROLETYPE_DOMAIN = frozenset(access_srv.ROLE_TYPES)
_FLAG_ROLE_DOMAIN = frozenset(access_srv.FLAG_ROLE_DOMAIN)

PROFILE_EXISTS_SQL = "SELECT 1 FROM chat_profiles WHERE chat_id = $1 LIMIT 1"
UPSERT_CHAT_ADMIN_SQL = (
    "INSERT INTO chat_admins (chat_id, telegram_id, role_name, added_by) "
    "VALUES ($1, $2, $3, $4) "
    "ON CONFLICT (chat_id, telegram_id) DO UPDATE "
    "SET role_name = EXCLUDED.role_name, added_by = EXCLUDED.added_by"
)
DELETE_CHAT_ADMIN_SQL = (
    "DELETE FROM chat_admins WHERE chat_id = $1 AND telegram_id = $2"
)
CHATS_FOR_USER_SQL = (
    "SELECT p.chat_id, p.is_active, a.role_name AS chat_role "
    "FROM chat_profiles p "
    "LEFT JOIN chat_admins a "
    "ON a.chat_id = p.chat_id AND a.telegram_id = $1 "
    "WHERE p.chat_id < 0 "          # F-14 (П.1): DM-строки не из PG — синтез ниже
    "ORDER BY p.chat_id"
)
ADMIN_EFF_SQL = (
    "INSERT INTO param_permissions (key, value) VALUES ($1, $2::jsonb) "
    "ON CONFLICT (key) DO NOTHING"
)
INSERT_HISTORY_SQL = (
    "INSERT INTO chat_lore_history (chat_id, field, changed_by, old_value, "
    "new_value) VALUES ($1, $2, $3, $4, $5)"
)


def _pool(cache):
    pg = getattr(cache, "pg", None)
    return getattr(pg, "pool", None) if pg is not None else None


def _require_pg(cache) -> None:
    if _pool(cache) is None:
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")


async def _profile_exists(conn, chat_id: int) -> bool:
    row = await conn.fetchrow(PROFILE_EXISTS_SQL, chat_id)
    return row is not None


class ChatAdminBody(BaseModel):
    telegram_id: int = Field(gt=0)
    role_name: str


class ParamPermissionBody(BaseModel):
    """Ре-дизайн 10.2, BUG-6 (spec §3.2.2/§3.2.4): НОВАЯ форма
    {view_roles: [..], edit_roles: [..]} (массивы доменных ролей; global_admin
    в массивах → 422) ЛИБО legacy {view_min_role, edit_min_role,
    hidden_from_local} (нормализуется сервером; БД-строки не трогаем —
    миграция на чтении).

    C3: optimistic-токены — `expected_updated_at` (CAS) либо `expect_absent`
    (создание только при отсутствии строки); вместе → 422."""
    view_roles: list[str] | None = None
    edit_roles: list[str] | None = None
    view_min_role: str | None = None
    edit_min_role: str | None = None
    hidden_from_local: bool | None = None
    expected_updated_at: str | None = None
    expect_absent: bool = False


class ChatParamPermissionBody(BaseModel):
    view_roles: list[str] | None = None
    edit_roles: list[str] | None = None
    view_min_role: str | None = None
    edit_min_role: str | None = None
    hidden_from_local: bool | None = None
    expected_updated_at: str | None = None
    expect_absent: bool = False


def _value_from_payload(payload) -> dict:
    """Новая форма → {view_roles, edit_roles} (валидация домена: global_admin
    в массивах → 422; view_roles := view_roles ∪ edit_roles — «запись
    подразумевает чтение», spec §3.2.4). Legacy-поля → как есть (нормализуются
    на чтении)."""
    value = {}
    if payload.view_roles is not None or payload.edit_roles is not None:
        view_roles = list(payload.view_roles or [])
        edit_roles = list(payload.edit_roles or [])
        for role in (*view_roles, *edit_roles):
            if role not in _FLAG_ROLE_DOMAIN:
                raise HTTPException(
                    status_code=422,
                    detail=f"флаг-роль вне домена: {role}")
        allowed = set(view_roles) | set(edit_roles)
        value["view_roles"] = [
            r for r in access_srv.FLAG_ROLE_DOMAIN if r in allowed]
        value["edit_roles"] = edit_roles
    else:
        if payload.view_min_role is not None:
            if payload.view_min_role not in _ROLETYPE_DOMAIN:
                raise HTTPException(
                    status_code=422,
                    detail=f"role вне домена: {payload.view_min_role}")
            value["view_min_role"] = payload.view_min_role
        if payload.edit_min_role is not None:
            if payload.edit_min_role not in _ROLETYPE_DOMAIN:
                raise HTTPException(
                    status_code=422,
                    detail=f"role вне домена: {payload.edit_min_role}")
            value["edit_min_role"] = payload.edit_min_role
        if payload.hidden_from_local is not None:
            value["hidden_from_local"] = bool(payload.hidden_from_local)
    return value


def _chat_id_or_none(x_chat_id: str | None) -> int | None:
    if x_chat_id is None:
        return None
    try:
        return int(x_chat_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422,
                            detail="X-Chat-Id — целое число")


def _storage_unavailable(detail: str = "") -> HTTPException:
    """Единый 503 строгого чтения прав (C2): «не прочитано» ≠ «нет прав»."""
    message = ("PostgreSQL или кэш прав недоступен: данные прав не читаются. "
               "Это временная недоступность, а не отсутствие доступа.")
    if detail:
        message = f"{message} ({detail})"
    return HTTPException(status_code=503,
                         detail={"code": "access_storage_unavailable",
                                 "message": message})


def _ambiguous_tokens() -> HTTPException:
    return HTTPException(status_code=422,
                         detail={"code": "ambiguous_tokens",
                                 "message": "expected_updated_at и "
                                            "expect_absent несовместимы"})


def _matrix_conflict(exc: "access_srv.ParamPermissionConflict"
                     ) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={"code": "conflict", "reason": exc.reason,
                "current_updated_at": exc.current_updated_at,
                "current": exc.current})


def _chat_perm_conflict(current_updated_at: str | None, key: str,
                        reason: str | None = None) -> HTTPException:
    detail = {"code": "conflict", "current_updated_at": current_updated_at,
              "conflicting": [key]}
    if reason:
        detail["reason"] = reason
    return HTTPException(status_code=409, detail=detail)


async def _preview_actor_info(actor: dict, *, caller_id: int,
                              delegated: bool) -> None:
    """Best-effort display_name актора (ошибка/нет бота → None, не решение)."""
    if delegated:
        # Чужой telegram_id показывается только global admin — проверено
        # в preview.evaluate до вызова этого помощника.
        pass
    try:
        info = await global_user_display_info(int(actor["telegram_id"]))
        actor["display_name"] = info.get("display_name")
    except Exception:
        actor["display_name"] = None


@access_router.get("/me")
async def access_me(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Текущий доступ юзера: глобальная роль, роль в активном чате, список
    доступных чатов {chat_id, role} (spec §6)."""
    cache = get_cache(request)
    chat_id = _chat_id_or_none(x_chat_id)
    ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    rows = []
    pool = _pool(cache)
    try:
        async with pool.acquire() as conn:
            db = await conn.fetch(CHATS_FOR_USER_SQL, user.id)
    except Exception:
        db = []
    for r in db:
        role = None
        if ctx.is_global_admin:
            role = roles_srv.ROLE_GLOBAL_ADMIN
        elif r.get("chat_role") in _CHAT_ROLE_DOMAIN:
            role = r["chat_role"]
        else:
            continue
        rows.append({"chat_id": r["chat_id"], "role": role})
    # F-14 (§3.2, П.1): синтез DM-строки для ЛЮБОГО авторизованного
    # (включая global admin) — свои ЛС настраиваются отдельно (AC-4).
    rows.append({"chat_id": user.id, "role": "dm"})
    return {
        "role_global": ctx.role_global,
        "role_chat": ctx.role_chat,
        "is_global_admin": ctx.is_global_admin,
        "is_local_admin": ctx.is_local_admin,
        "rank": ctx.rank,
        "chats": rows,
    }


@access_router.get("/chats")
async def access_chats(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    display: bool = False,
):
    """Список чатов для TMA-селектора (spec §6): is_active, access.

    Boot-critical default (`display=false`) is served from RAM-cached titles
    only and never waits for Telegram. Extended titles/photos are loaded by
    the secondary `display=1` request: missing entries are fetched
    concurrently with the bounded Bot API timeout, still best-effort."""
    cache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, cache=cache)
    pool = _pool(cache)
    try:
        async with pool.acquire() as conn:
            db = await conn.fetch(CHATS_FOR_USER_SQL, user.id)
    except Exception:
        db = []
    visible = []
    for r in db:
        if ctx.is_global_admin:
            access = "global_admin"
        elif r.get("chat_role") in _CHAT_ROLE_DOMAIN:
            access = r["chat_role"]
        else:
            continue
        visible.append((r, access))
    infos = {}
    if display and visible:
        sem = asyncio.Semaphore(5)

        async def _display(chat_id: int) -> dict:
            cached = chat_display_info_cached(chat_id)
            if cached:
                return cached
            async with sem:
                try:
                    info = chat_display_info(chat_id)
                    if inspect.isawaitable(info):
                        info = await info
                    return info if isinstance(info, dict) else {}
                except Exception:
                    return {}

        tasks = [asyncio.ensure_future(_display(r["chat_id"]))
                 for r, _ in visible]
        done, pending = await asyncio.wait(
            tasks, timeout=_CHAT_DISPLAY_ENRICH_TIMEOUT_SECONDS)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        for (r, _), task in zip(visible, tasks):
            if task in done and not task.cancelled():
                try:
                    infos[r["chat_id"]] = task.result()
                except Exception:
                    pass
    out = []
    for r, access in visible:
        info = infos.get(r["chat_id"]) if display else \
            chat_display_info_cached(r["chat_id"])
        if not isinstance(info, dict):
            info = {}
        out.append({
            "chat_id": r["chat_id"],
            "title": info.get("title") or f"Чат {r['chat_id']}",
            "photo_file_id": info.get("photo_file_id"),
            "is_active": bool(r["is_active"]),
            "access": access,
        })
    # F-14 (§3.2, П.1): DM-строка — селектор TMA (запись «Личные
    # сообщения», access:'dm'); title синтезирован (chat_display_info НЕ
    # зовём — ЛС нет в Bot API-кэше групп).
    out.append({
        "chat_id": user.id,
        "title": "Личные сообщения",
        "photo_file_id": None,
        "is_active": True,
        "access": "dm",
        "is_dm": True,
    })
    return out


# ═══════════════════════════════════════════════════════════════════════════
# MOD-ACL-UX-01 M4C C2 — read-only «Проверить доступ» (person+scope).
#
# Три аддитивных GET: effective-решение по каноническому namespace, чатовые
# перекрытия матрицы и чатовые гранты. Только чтение: write-маршрутов не
# добавляется, guards матрицы/грантов (global admin) не ослабляются.
# ═══════════════════════════════════════════════════════════════════════════

@access_router.get("/effective")
async def access_effective(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    resource: str,
    operation: str,
    telegram_id: int | None = None,
    chat_id: int | None = None,
):
    """Effective-решение реального актора (self/делегировано global admin).

    200 — для валидного ресурса; решение в теле (`decision`), не HTTP 403.
    403 — только право вызывающего (чужой актор/DM/недоступный чат);
    404 — нет группового профиля; 422 — ресурс/операция/chat_id; 503 —
    строгое чтение прав недоступно (НЕ «deny»).
    """
    cache = get_cache(request)
    actor_id = user.id if telegram_id is None else int(telegram_id)
    try:
        data = await preview_srv.evaluate(
            caller_id=user.id, actor_id=actor_id, chat_id=chat_id,
            resource=resource, operation=operation, cache=cache)
    except preview_srv.PreviewInvalidResource as exc:
        raise HTTPException(status_code=422,
                            detail={"code": exc.code, "message": exc.message})
    except preview_srv.PreviewForbidden as exc:
        raise HTTPException(status_code=403,
                            detail={"code": exc.code, "message": exc.message})
    except preview_srv.PreviewChatNotFound:
        raise HTTPException(status_code=404,
                            detail={"code": "chat_not_found",
                                    "message": "профиль чата не найден"})
    except AccessStorageUnavailable:
        logger.warning("[access] preview strict read failed (PG down)")
        raise _storage_unavailable()
    await _preview_actor_info(data["actor"], caller_id=user.id,
                              delegated=data["mode"] == "delegated")
    scope = data.get("scope") or {}
    if scope.get("kind") == "chat":
        # Доступ вызывающего к чату уже проверен preview.evaluate → title
        # не является утечкой чужого чата.
        try:
            info = await chat_display_info(int(scope["chat_id"]))
            scope["title"] = info.get("title") or scope.get("title")
        except Exception:
            pass
    logger.info("[access] preview | caller=%s actor=%s chat=%s res=%s op=%s "
                "decision=%s", user.id, actor_id, chat_id, resource,
                operation, data.get("decision"))
    return data


@access_router.get("/chats/{chat_id}/param_permissions")
async def chat_param_permissions_read(
    chat_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Чатовые перекрытия матрицы (чтение, без значений/промптов).

    group — только global admin (strict auth); DM — только владелец.
    404 — групповой профиль отсутствует; 503 — строгое чтение недоступно.
    """
    cache = get_cache(request)
    try:
        ctx = await roles_srv.access_for(user.id, cache=cache, strict=True)
    except AccessStorageUnavailable:
        raise _storage_unavailable()
    if chat_id < 0:
        if not ctx.is_global_admin:
            raise HTTPException(status_code=403,
                                detail="доступ только для global admin")
    elif chat_id != user.id:
        raise HTTPException(status_code=403, detail="только владелец ЛС")
    try:
        return await preview_srv.chat_param_permissions(chat_id, cache=cache)
    except preview_srv.PreviewChatNotFound:
        raise HTTPException(status_code=404,
                            detail={"code": "chat_not_found",
                                    "message": "профиль чата не найден"})
    except AccessStorageUnavailable:
        logger.warning("[access] chat param_permissions strict read failed | "
                       "chat=%s", chat_id)
        raise _storage_unavailable()


@access_router.get("/chats/{chat_id}/admins")
async def chat_admins_read(
    chat_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Гранты чата `chat_admins` (только global admin): роль/кто выдал/когда.

    Существующий `GET /api/chat_lore/admins` отдаёт только telegram_id и
    требует доступ к чату — этот GET его не заменяет.
    """
    cache = get_cache(request)
    try:
        ctx = await roles_srv.access_for(user.id, cache=cache, strict=True)
    except AccessStorageUnavailable:
        raise _storage_unavailable()
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403,
                            detail="доступ только для global admin")
    try:
        admins = await preview_srv.chat_admins(chat_id, cache=cache)
    except preview_srv.PreviewChatNotFound:
        raise HTTPException(status_code=404,
                            detail={"code": "chat_not_found",
                                    "message": "профиль чата не найден"})
    except AccessStorageUnavailable:
        logger.warning("[access] chat_admins strict read failed | chat=%s",
                       chat_id)
        raise _storage_unavailable()
    for row in admins:
        try:
            info = await global_user_display_info(int(row["telegram_id"]))
            row["display_name"] = info.get("display_name")
        except Exception:
            row["display_name"] = None
    return {"chat_id": chat_id, "admins": admins}


@access_router.post("/chats/{chat_id}/admins")
async def chat_admins_add(
    chat_id: int,
    request: Request,
    payload: ChatAdminBody,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Только global admin: upsert chat_admins + роль (domain local_admin/
    moderator; 422 иначе) + история field='chat_admin'; 404 — нет профиля."""
    cache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, cache=cache)
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403, detail="доступ только для global admin")
    if payload.role_name not in _CHAT_ROLE_DOMAIN:
        raise HTTPException(status_code=422,
                            detail=f"роль вне домена: {payload.role_name}")
    _require_pg(cache)
    try:
        async with _pool(cache).acquire() as conn:
            async with conn.transaction():
                if not await _profile_exists(conn, chat_id):
                    raise HTTPException(status_code=404,
                                        detail="профиль чата не найден")
                exists = await conn.fetchrow(
                    "SELECT role_name FROM chat_admins "
                    "WHERE chat_id = $1 AND telegram_id = $2",
                    chat_id, payload.telegram_id)
                old_role = exists["role_name"] if exists else None
                await conn.execute(UPSERT_CHAT_ADMIN_SQL, chat_id,
                                   payload.telegram_id, payload.role_name,
                                   user.id)
                await conn.execute(
                    INSERT_HISTORY_SQL, chat_id, "chat_admin", user.id,
                    old_role or "", payload.role_name)
                # C3: durable ACL-audit — вторая строка в ТОЙ ЖЕ транзакции;
                # legacy chat_admin-строка сохранена для lore-таймлайна
                # (форматы не унифицируются). Audit fail → rollback → 503.
                await acl_audit.insert_access_audit(
                    conn, chat_id=chat_id, changed_by=user.id,
                    event=acl_audit.build_event(
                        entity=acl_audit.ENTITY_CHAT_ADMIN,
                        op=(acl_audit.OP_UPDATE if old_role
                            else acl_audit.OP_CREATE),
                        telegram_id=payload.telegram_id,
                        before=({"role_name": old_role} if old_role else None),
                        after={"role_name": payload.role_name}))
    except HTTPException:
        raise
    except Exception:
        logger.exception("[access] admin upsert failed | chat=%s", chat_id)
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    logger.info("[access] chat admin upsert | chat=%s tg=%s role=%s by=%s",
                chat_id, payload.telegram_id, payload.role_name, user.id)
    return {"chat_id": chat_id, "telegram_id": payload.telegram_id,
            "role_name": payload.role_name}


@access_router.delete("/chats/{chat_id}/admins/{telegram_id}")
async def chat_admins_remove(
    chat_id: int,
    telegram_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Только global admin: удаление гранта + история."""
    cache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, cache=cache)
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403, detail="доступ только для global admin")
    _require_pg(cache)
    try:
        async with _pool(cache).acquire() as conn:
            async with conn.transaction():
                exists = await conn.fetchrow(
                    "SELECT role_name FROM chat_admins "
                    "WHERE chat_id = $1 AND telegram_id = $2",
                    chat_id, telegram_id)
                await conn.execute(DELETE_CHAT_ADMIN_SQL, chat_id, telegram_id)
                if exists is not None:
                    await conn.execute(
                        INSERT_HISTORY_SQL, chat_id, "chat_admin", user.id,
                        exists["role_name"] or "", "")
                    await acl_audit.insert_access_audit(
                        conn, chat_id=chat_id, changed_by=user.id,
                        event=acl_audit.build_event(
                            entity=acl_audit.ENTITY_CHAT_ADMIN,
                            op=acl_audit.OP_DELETE,
                            telegram_id=telegram_id,
                            before={"role_name": exists["role_name"]},
                            after=None))
    except Exception:
        logger.exception("[access] admin remove failed | chat=%s", chat_id)
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    logger.info("[access] chat admin removed | chat=%s tg=%s by=%s",
                chat_id, telegram_id, user.id)
    return {"removed": True}


@access_router.get("/param_permissions")
async def param_permissions_list(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Эффективная матрица key → {view_roles, edit_roles, default} (новая
    форма; hidden_from_local БОЛЬШЕ не отдаётся) — ТОЛЬКО global admin;
    дефолт ⊕ перекрытия (строки таблицы НЕ сидятся, см. services/access.py)."""
    cache = get_cache(request)
    # MOD-ACL-UX-01 M4C C2 (F-C2-1): auth-check матрицы идёт через strict
    # access_for — холодный кэш + PG down даёт 503 «сервис недоступен», а не
    # ложный 403 настоящему global admin. Нормальные seeded/403-пути не
    # меняются (default strict=False у остальных runtime-вызовов).
    try:
        ctx = await roles_srv.access_for(user.id, cache=cache, strict=True)
    except AccessStorageUnavailable:
        logger.warning("[access] matrix auth strict read failed (cold/PG down)")
        raise _storage_unavailable()
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403, detail="доступ только для global admin")
    # MOD-ACL-UX-01 M4C C1: строгое чтение. При недоступном PG/пуле GET
    # отдаёт 503, а НЕ 200 с выдуманной дефолтной матрицей. Runtime-путь
    # services.access.db_override_map(strict=False) остаётся fail-open.
    # C3: тот же строгий снимок отдаёт per-item updated_at (без TTL-кэша;
    # runtime-кэш не мутируется).
    try:
        snapshot = await access_srv.param_permissions_snapshot(cache.pg)
    except AccessStorageUnavailable:
        logger.warning("[access] matrix strict read failed (PG down)")
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    from services.param_catalog import (
        CONFIG_TAB_TITLES,
        GROUPS,
        NAV_ORDER,
        NAV_TITLES,
        REGISTRY,
        group_tab,
        tab_nav,
    )
    groups_by_id = {g.id: (g.title_ru, g.category, g.order) for g in GROUPS}
    items = {}
    for spec_key in sorted(REGISTRY):
        spec = REGISTRY[spec_key]
        if spec.category is None:
            continue
        entry = snapshot.get(spec.pg_key)
        matrix = access_srv.effective_matrix(
            spec.pg_key, (entry or {}).get("raw_value"))
        matrix["default"] = entry is None
        # C3: момент записи глобального override (None — строки нет или
        # легаси-значение без метки); момент из того же строгого SELECT.
        matrix["updated_at"] = (entry or {}).get("updated_at")
        # OD10/T-1130: метаданные группировки матрицы по СЕКЦИЯМ мини-аппа
        # (config-вкладки TAB_RULES), а не по внутренним категориям каталога.
        gtitle, gcat, gorder = groups_by_id.get(
            spec.group, (spec.group, spec.category, 999))
        tab = group_tab(spec.group)
        # OD10/T-1130: tab/tab_title; F6 (D2, ADR-1018-6): аддитивные
        # nav/nav_title/nav_order — фактический navbar-раздел мини-аппа
        # (Модули/ИИ/PERMsoc) для группировки матрицы на фронте.
        nav = tab_nav(tab)
        matrix["category"] = spec.category
        matrix["group"] = spec.group
        matrix["group_title"] = gtitle
        matrix["group_order"] = gorder
        matrix["tab"] = tab
        matrix["tab_title"] = CONFIG_TAB_TITLES.get(tab) if tab else None
        matrix["nav"] = nav
        matrix["nav_title"] = NAV_TITLES.get(nav) if nav else None
        matrix["nav_order"] = NAV_ORDER.index(nav) if nav in NAV_ORDER else 999
        matrix["title"] = spec.title_ru
        matrix["secret"] = spec.secret
        items[spec.pg_key] = matrix
    return {"items": items}


@access_router.put("/param_permissions/{key}")
async def param_permissions_put(
    key: str,
    request: Request,
    payload: ParamPermissionBody,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Только global admin: перекрытие дефолта (INSERT ON CONFLICT).
    Принимает ОБЕ формы (новая/legacy), ответ — нормализованная новая.

    C3: `expected_updated_at`/`expect_absent` → атомарный CAS; audit —
    `param_global` в той же транзакции. 409 не маскируется под 200."""
    cache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, cache=cache)
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403, detail="доступ только для global admin")
    if payload.expect_absent and payload.expected_updated_at is not None:
        raise _ambiguous_tokens()
    value = _value_from_payload(payload)
    if not value:
        raise HTTPException(status_code=422, detail="пустое тело — нечего сохранить")
    _require_pg(cache)
    try:
        result = await access_srv.upsert_param_permission(
            cache.pg, key, value,
            expected_updated_at=payload.expected_updated_at,
            expect_absent=bool(payload.expect_absent),
            audit=True, changed_by=user.id)
    except access_srv.ParamPermissionConflict as exc:
        raise _matrix_conflict(exc)
    except Exception:
        logger.exception("[access] param_permission upsert failed | key=%s", key)
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    logger.info("[access] param_permission upsert | key=%s by=%s", key, user.id)
    return {"key": key,
            "view_roles": list(result["value"]["view_roles"]),
            "edit_roles": list(result["value"]["edit_roles"]),
            "updated_at": result["updated_at"],
            "unchanged": bool(result["unchanged"])}


@access_router.delete("/param_permissions/{key}")
async def param_permissions_delete(
    key: str,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    expected_updated_at: str | None = Query(default=None),
):
    """Только global admin (spec §3.2.4): удаляет строку-оверрайд (404 — нет
    строки) → ключ возвращается к DEFAULT_MATRIX.

    C3: `expected_updated_at` → CAS (409 revision_mismatch); audit
    `param_global` в той же транзакции."""
    cache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, cache=cache)
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403, detail="доступ только для global admin")
    _require_pg(cache)
    try:
        removed = await access_srv.delete_param_permission(
            cache.pg, key, expected_updated_at=expected_updated_at,
            audit=True, changed_by=user.id)
    except access_srv.ParamPermissionConflict as exc:
        raise _matrix_conflict(exc)
    except Exception:
        logger.exception("[access] param_permission delete failed | key=%s", key)
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    if not removed:
        raise HTTPException(status_code=404,
                            detail=f"нет override-строки: {key}")
    logger.info("[access] param_permission reset | key=%s by=%s", key, user.id)
    return {"key": key, "reset": True}


@access_router.post("/chats/{chat_id}/param_permissions/{key}")
async def chat_param_permission_put(
    chat_id: int,
    key: str,
    request: Request,
    payload: ChatParamPermissionBody,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Только global admin: чат-скоуп прав в chat_params.perm_overrides.

    C3: атомарный `set_perm_override` (FOR UPDATE + CAS + NOTIFY + audit в
    одной транзакции). Нет профиля → 404 `chat_profile_absent` (раньше 409
    с null); 409 — `{current_updated_at, conflicting:[key]}` без значений.
    """
    cache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, cache=cache)
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403, detail="доступ только для global admin")
    if payload.expect_absent and payload.expected_updated_at is not None:
        raise _ambiguous_tokens()
    value = _value_from_payload(payload)
    if not value:
        raise HTTPException(status_code=422, detail="пустое тело — нечего сохранить")
    _require_pg(cache)
    try:
        result = await chat_params.set_perm_override(
            chat_id, key, value,
            expected_updated_at=payload.expected_updated_at,
            expect_absent=bool(payload.expect_absent),
            changed_by=user.id, pg=cache.pg)
    except chat_params.ChatProfileAbsent:
        raise HTTPException(
            status_code=404,
            detail={"code": "chat_profile_absent",
                    "message": "профиль чата не найден"})
    except chat_params.OverrideExists as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "conflict", "reason": "override_exists",
                    "current_updated_at": exc.current_updated_at,
                    "conflicting": [key]})
    except chat_params.ChatParamsConflict as exc:
        # Наружу — только ключ, без значений (полный conflicting не отдаём).
        raise _chat_perm_conflict(exc.current_updated_at, key,
                                  "revision_mismatch")
    except Exception:
        logger.exception("[access] chat param_permission failed | chat=%s | key=%s",
                         chat_id, key)
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    logger.info("[access] chat param_permission upsert | chat=%s key=%s by=%s",
                chat_id, key, user.id)
    out = {"chat_id": chat_id, "key": key,
           "view_roles": list(result["view_roles"]),
           "edit_roles": list(result["edit_roles"]),
           "updated_at": result.updated_at}
    if getattr(result, "revalidated", False):
        out["unchanged"] = True
    return out


@access_router.delete("/chats/{chat_id}/param_permissions/{key}")
async def chat_param_permission_delete(
    chat_id: int,
    key: str,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    expected_updated_at: str | None = Query(default=None),
):
    """C3 (new): сброс чатового override «в наследование» — только global
    admin, атомарно (FOR UPDATE + CAS + NOTIFY + audit `access`).

    Удаляет ТОЛЬКО `perm_overrides[key]`; значения (`overrides`), gates,
    keys и глобальная матрица не затрагиваются. 404 — нет профиля
    (`chat_profile_absent`) или ключа (`override_absent`); 409 — токен.
    """
    cache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, cache=cache)
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403, detail="доступ только для global admin")
    _require_pg(cache)
    try:
        result = await chat_params.set_perm_override(
            chat_id, key, None, expected_updated_at=expected_updated_at,
            changed_by=user.id, pg=cache.pg)
    except chat_params.ChatProfileAbsent:
        raise HTTPException(
            status_code=404,
            detail={"code": "chat_profile_absent",
                    "message": "профиль чата не найден"})
    except chat_params.PermOverrideAbsent:
        raise HTTPException(
            status_code=404,
            detail={"code": "override_absent",
                    "message": f"перекрытия нет: {key}"})
    except chat_params.ChatParamsConflict as exc:
        raise _chat_perm_conflict(exc.current_updated_at, key,
                                  "revision_mismatch")
    except Exception:
        logger.exception("[access] chat param_permission delete failed | "
                         "chat=%s | key=%s", chat_id, key)
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    logger.info("[access] chat param_permission reset | chat=%s key=%s by=%s",
                chat_id, key, user.id)
    return {"chat_id": chat_id, "key": key, "reset": True,
            "updated_at": result.updated_at}


AUDIT_ENTITY_DOMAIN = frozenset(acl_audit.ENTITY_DOMAIN)


@access_router.get("/audit")
async def access_audit_read(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    scope: str = "global",
    chat_id: int | None = None,
    entity: str | None = None,
    limit: int = 50,
    before_id: int | None = None,
):
    """C3: durable ACL-audit (metadata only) — только global admin.

    `scope=global` — `chat_id=0`; `scope=chat` требует chat_id (<0 — группа,
    только global admin; >0 — только свой ЛМ). `entity` — домен
    role/admin/chat_admin/param_global/param_chat (422 иначе); `limit`
    зажимается 1..200; `before_id` — курсор. Пустая история — 200/[].
    Значений/prompt/last4/секретов нет.
    """
    cache = get_cache(request)
    try:
        ctx = await roles_srv.access_for(user.id, cache=cache, strict=True)
    except AccessStorageUnavailable:
        raise _storage_unavailable()
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403,
                            detail="доступ только для global admin")
    if scope not in ("global", "chat"):
        raise HTTPException(status_code=422,
                            detail={"code": "bad_scope",
                                    "message": "scope: global|chat"})
    if entity is not None and entity not in AUDIT_ENTITY_DOMAIN:
        raise HTTPException(status_code=422,
                            detail={"code": "bad_entity",
                                    "message": f"entity вне домена: {entity}"})
    if scope == "global":
        audit_chat_id = chat_keys.GLOBAL_AUDIT_CHAT_ID
    else:
        if chat_id is None:
            raise HTTPException(status_code=422,
                                detail={"code": "chat_id_required",
                                        "message": "scope=chat требует chat_id"})
        if chat_id == 0:
            raise HTTPException(status_code=422,
                                detail={"code": "bad_chat_id",
                                        "message": "chat_id=0 — только global"})
        if chat_id > 0 and chat_id != user.id:
            raise HTTPException(status_code=403, detail="только владелец ЛС")
        audit_chat_id = int(chat_id)
    limit = max(1, min(200, int(limit)))
    params: list = [audit_chat_id]
    where = "chat_id = $1 AND field = $2"
    params.append(acl_audit.AUDIT_FIELD)
    idx = 3
    if entity is not None:
        where += f" AND new_value LIKE ${idx}"
        params.append(f'%"entity":"{entity}"%')
        idx += 1
    if before_id is not None:
        where += f" AND id < ${idx}"
        params.append(int(before_id))
        idx += 1
    params.append(limit + 1)
    sql = ("SELECT id, chat_id, changed_by, new_value, created_at "
           "FROM chat_lore_history WHERE " + where
           + f" ORDER BY created_at DESC, id DESC LIMIT ${idx}")
    pool = _pool(cache)
    if pool is None:
        raise _storage_unavailable()
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, *params)
    except Exception:
        logger.exception("[access] audit read failed")
        raise _storage_unavailable()
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = []
    for r in rows:
        event = acl_audit.parse_event(r["new_value"])
        item = {
            "id": r["id"],
            "created_at": (r["created_at"].isoformat()
                           if hasattr(r["created_at"], "isoformat")
                           else r["created_at"]),
            "changed_by": r["changed_by"],
        }
        if event is None:
            item.update({"entity": None, "op": None, "role_name": None,
                         "telegram_id": None, "key": None,
                         "before": None, "after": None, "malformed": True})
        else:
            item.update({
                "entity": event["entity"], "op": event["op"],
                "role_name": event["role_name"],
                "telegram_id": event["telegram_id"],
                "key": event["key"], "before": event["before"],
                "after": event["after"],
            })
        items.append(item)
    return {"scope": scope, "chat_id": chat_id, "items": items,
            "has_more": has_more}


# ═══════════════════════════════════════════════════════════════════════════
# SELF-DIAG-01 D2 — подраздел «Самодиагностика» раздела «Доступы».
#
# Матрица диагностических возможностей живёт в ТОМ ЖЕ слое прав:
# глобальные перекрытия — таблица `param_permissions` (ключ `diag.<cap>`),
# чат-скоуп — `chat_params.perm_overrides` с тем же ключом. Изменения
# применяются к реальным tool calls сразу (сброс кэша прав), переживают
# рестарт (PostgreSQL) и аудируются без секретов и текстов промптов.
# ═══════════════════════════════════════════════════════════════════════════

class DiagnosticMatrixBody(BaseModel):
    """Перекрытие матрицы: роли, которым разрешены просмотр/запуск/правка."""

    view_roles: list[str] | None = None
    run_roles: list[str] | None = None
    edit_roles: list[str] | None = None


def _diag_capability_or_404(capability: str):
    from services import diagnostic_policy as diag_srv
    cap = diag_srv.CAPABILITY_MAP.get(capability)
    if cap is None:
        raise HTTPException(status_code=404,
                            detail=f"нет такой возможности: {capability}")
    return cap


def _diag_matrix_from_payload(payload) -> dict:
    value: dict[str, list[str]] = {}
    for field in ("view_roles", "run_roles", "edit_roles"):
        raw = getattr(payload, field, None)
        if raw is None:
            continue
        for role in raw:
            if role not in access_srv.DIAG_ROLE_DOMAIN:
                raise HTTPException(
                    status_code=422,
                    detail=f"роль вне домена диагностики: {role}")
        value[field] = list(raw)
    return value


async def _require_diag_admin(request: Request, user: WebAppUser):
    cache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, cache=cache)
    if not ctx.is_global_admin:
        raise HTTPException(status_code=403,
                            detail="доступ только для global admin")
    return cache


@access_router.get("/diagnostic_policy")
async def diagnostic_policy_get(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
):
    """Матрица «Самодиагностика» с наследованием (дефолт ⊕ глобально ⊕ чат)."""
    from services import diagnostic_policy as diag_srv
    cache = await _require_diag_admin(request, user)
    chat_id = _chat_id_or_none(x_chat_id)
    pg = getattr(cache, "pg", None) if _pool(cache) is not None else None
    snapshot = await diag_srv.matrix_snapshot(pg=pg, chat_id=chat_id)
    snapshot["effective_state"] = diag_srv.effective_state()
    return snapshot


@access_router.get("/diagnostic_policy/explain")
async def diagnostic_policy_explain(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    telegram_id: int,
    x_chat_id: Annotated[str | None, Header()] = None,
    capability: str | None = None,
):
    """Почему конкретному пользователю разрешено/отказано (без данных)."""
    from services import diagnostic_policy as diag_srv
    cache = await _require_diag_admin(request, user)
    chat_id = _chat_id_or_none(x_chat_id)
    return await diag_srv.explain_for(
        telegram_id, chat_id, cache=cache, pg=getattr(cache, "pg", None),
        capability=capability, fresh_telegram=False)


@access_router.get("/diagnostic_policy/audit")
async def diagnostic_policy_audit(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    limit: int = 100,
):
    """Последние записи аудита решений (без секретов и текстов промптов)."""
    from services import diagnostic_policy as diag_srv
    await _require_diag_admin(request, user)
    return {"items": diag_srv.audit_snapshot(limit), "limit": limit}


@access_router.get("/diagnostic_policy/effective")
async def diagnostic_policy_effective(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Текущее effective-state политики процесса (наблюдаемость)."""
    from services import diagnostic_policy as diag_srv
    await _require_diag_admin(request, user)
    return diag_srv.effective_state()


@access_router.put("/diagnostic_policy/{capability}")
async def diagnostic_policy_put(
    capability: str,
    request: Request,
    payload: DiagnosticMatrixBody,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Глобальное перекрытие матрицы (только global admin)."""
    from services import diagnostic_policy as diag_srv
    cache = await _require_diag_admin(request, user)
    cap = _diag_capability_or_404(capability)
    if cap.data_class == diag_srv.SECRET_VALUE:
        raise HTTPException(
            status_code=422,
            detail="класс SECRET_VALUE не настраивается: значения секретов "
                   "не выдаются никогда")
    value = _diag_matrix_from_payload(payload)
    if not value:
        raise HTTPException(status_code=422,
                            detail="пустое тело — нечего сохранить")
    _require_pg(cache)
    before = (await access_srv.diag_global_overrides(cache.pg)).get(capability)
    try:
        effective = await access_srv.upsert_diag_matrix(cache.pg, capability,
                                                        value)
    except Exception:
        logger.exception("[access] diagnostic policy upsert failed | cap=%s",
                         capability)
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    diag_srv.notify_policy_change(changed_by=user.id, capability=capability,
                                  before=before, after=effective,
                                  scope="global")
    logger.info("[access] diagnostic policy upsert | cap=%s by=%s",
                capability, user.id)
    return {"capability": capability, "matrix": effective,
            "source": diag_srv.SOURCE_GLOBAL_OVERRIDE}


@access_router.delete("/diagnostic_policy/{capability}")
async def diagnostic_policy_delete(
    capability: str,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Сброс глобального перекрытия к дефолту класса."""
    from services import diagnostic_policy as diag_srv
    cache = await _require_diag_admin(request, user)
    _diag_capability_or_404(capability)
    _require_pg(cache)
    before = (await access_srv.diag_global_overrides(cache.pg)).get(capability)
    try:
        removed = await access_srv.delete_diag_matrix(cache.pg, capability)
    except Exception:
        logger.exception("[access] diagnostic policy delete failed | cap=%s",
                         capability)
        raise HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")
    if not removed:
        raise HTTPException(status_code=404,
                            detail=f"нет перекрытия: {capability}")
    diag_srv.notify_policy_change(changed_by=user.id, capability=capability,
                                  before=before, after=None, scope="global")
    logger.info("[access] diagnostic policy reset | cap=%s by=%s",
                capability, user.id)
    return {"capability": capability, "reset": True}


@access_router.post("/chats/{chat_id}/diagnostic_policy/{capability}")
async def diagnostic_policy_chat_put(
    chat_id: int,
    capability: str,
    request: Request,
    payload: DiagnosticMatrixBody,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Чат-скоуп перекрытие матрицы (perm_overrides, тот же слой прав)."""
    from services import diagnostic_policy as diag_srv
    cache = await _require_diag_admin(request, user)
    cap = _diag_capability_or_404(capability)
    if cap.data_class == diag_srv.SECRET_VALUE:
        raise HTTPException(status_code=422,
                            detail="класс SECRET_VALUE не настраивается")
    value = _diag_matrix_from_payload(payload)
    if not value:
        raise HTTPException(status_code=422,
                            detail="пустое тело — нечего сохранить")
    _require_pg(cache)
    key = access_srv.diag_perm_key(capability)
    normalized = access_srv.normalize_diag_matrix(value)
    try:
        root = await chat_params.get_all_chat_params(chat_id, pg=cache.pg)
        overrides = dict((root or {}).get("perm_overrides") or {})
        overrides[key] = normalized
        await chat_params.set_chat_params(
            chat_id, {"perm_overrides": overrides},
            changed_by=user.id, pg=cache.pg)
    except chat_params.ChatParamsConflict as exc:
        raise HTTPException(status_code=409,
                            detail={"code": "conflict",
                                    "current_updated_at": exc.current_updated_at})
    except Exception:
        logger.exception("[access] chat diagnostic policy failed | chat=%s | "
                         "cap=%s", chat_id, capability)
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    diag_srv.notify_policy_change(changed_by=user.id, capability=capability,
                                  before=None, after=normalized,
                                  scope=f"chat:{chat_id}")
    logger.info("[access] chat diagnostic policy upsert | chat=%s cap=%s by=%s",
                chat_id, capability, user.id)
    return {"chat_id": chat_id, "capability": capability,
            "matrix": normalized}


@access_router.delete("/chats/{chat_id}/diagnostic_policy/{capability}")
async def diagnostic_policy_chat_delete(
    chat_id: int,
    capability: str,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Сброс чат-перекрытия (возврат к глобальному/дефолту)."""
    from services import diagnostic_policy as diag_srv
    cache = await _require_diag_admin(request, user)
    _diag_capability_or_404(capability)
    _require_pg(cache)
    key = access_srv.diag_perm_key(capability)
    try:
        root = await chat_params.get_all_chat_params(chat_id, pg=cache.pg)
        overrides = dict((root or {}).get("perm_overrides") or {})
        if key not in overrides:
            raise HTTPException(status_code=404,
                                detail=f"нет чат-перекрытия: {capability}")
        overrides.pop(key)
        await chat_params.set_chat_params(
            chat_id, {"perm_overrides": overrides},
            changed_by=user.id, pg=cache.pg)
    except HTTPException:
        raise
    except Exception:
        logger.exception("[access] chat diagnostic policy delete failed | "
                         "chat=%s | cap=%s", chat_id, capability)
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен (R6)")
    diag_srv.notify_policy_change(changed_by=user.id, capability=capability,
                                  before=None, after=None,
                                  scope=f"chat:{chat_id}")
    logger.info("[access] chat diagnostic policy reset | chat=%s cap=%s by=%s",
                chat_id, capability, user.id)
    return {"chat_id": chat_id, "capability": capability, "reset": True}
