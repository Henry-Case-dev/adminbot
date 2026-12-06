"""Раунд 7 (chat-lore-management-v2, T-779, E1) — REST «Лор чатов» /api/chat_lore.

Раунд 9 (AGI Memory, spec §3.6.1, T-828/F1/F2) — relations-эндпоинты в этом
же модуле (общие helpers _components/can_access_chat/_conflict; отдельный
файл НЕ заводим — D-решение §3.6.1): GET список участников (SQLite-скоры
users_meta через RelationsService из lore_runtime — Q2 + PG manual из
chat_profiles.relations), PUT/DELETE ручной пометки юзера (optimistic 409
по updated_at профиля), PUT тумблер relations_enabled. История правок —
внутри JSONB (D-2), НЕ в chat_lore_history.

APIRouter (включение в web/app.py рядом с api_router, prefix="/api"); ВСЕ
эндпоинты под `Depends(get_tma_user)` + матрица доступа Q6 (spec §3.8):

  * глобальный admin (role_type global_admin / legacy-роль admin / wildcard /
    ADMIN_USER_ID) — все чаты и все операции (включая remap и CRUD chat_admins);
  * остальные — чат доступен ТОЛЬКО при строке (telegram_id, chat_id) в
    chat_admins (moderator/custom с секцией chat_lore — тоже только свои
    строки; секция на сервере не расширяет список);
  * remap и POST/DELETE chat_admins — только глобальный admin (403 иначе).

Коды ошибок по конвенции 84.5: 401 (нет initData) / 403 / 404 / 409
(optimistic-метка, auto_disabled, locked) / 422 (валидация) / 503 (PG down,
fail-open лора: ChatLorePgUnavailable → 503, не 500).

DI: store/cache/worker — из services.lore_runtime (set_lore_components в
bot.py on_startup); компонент не установлен / PG недоступен → 503.
"""
import asyncio
import logging
import math
import secrets
import time
from typing import Annotated, Literal

from aiogram.utils.web_app import WebAppUser
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from config.settings import settings
from services import chat_params, lore_runtime
from services import dossier_rebuild_jobs as drj
from services import participant_directory
from services.chat_lore_store import ChatLoreConflict, ChatLorePgUnavailable
from services.database import row_get
from services import summary_aliases
from services.dossier_prompts import format_dossier_block
from services.summary_aliases import AliasResolver
from web.api.deps import get_cache, get_tma_user, user_is_global_admin
# UI-полировка TMA: RAM-кэши обогащения (title/фото чата, username/фото
# участника) — те же TTL-словари, что у аватар-прокси (web/api/avatars.py).
from web.api.avatars import chat_display_info, user_display_info

logger = logging.getLogger(__name__)

chat_lore_router = APIRouter()

_MANUAL_MAX_CHARS = 4000            # FR-2: cap ручной правки (422)
_PERIOD_MIN = 1                     # auto_period_hours/auto_window_hours
_PERIOD_MAX = 720                   # валидация 1..720 (422; spec §3.8)
_PREVIEW_CHARS = 80                 # превью в списке чатов
_RELATION_NOTE_MAX = 4000           # F2: cap заметки отношений (422)
# Раунд 10.20 (БЛОК 3.2/T-1896): Досье участников.
_DOSSIER_NOTE_MAX = 4000            # cap ручной правки досье (422)
_DOSSIER_MAX_ITEMS = 10             # фактов/связей в досье (как 66.9)
_DOSSIER_MAX_CHARS = 1200           # бюджет рендера досье (как _PERSONA_*)
_RELATIONS_LIST_MAX = 100           # F2: потолок строк списка отношений
_RELATIONS_ENRICH_TOP = 50          # Hotfix-R10 (raw-имена/нет аватаров):
_RELATIONS_SEMAPHORE_LIMIT = 5     # Раунд 10.4 (H-2): параллельные Bot API
# UI-полировка: Bot API-обогащение (username/фото) для первых 50 строк
# (топ по activity); остальным — None, аватар лениво догружает фронт
# (client avatarUrl с стаггер 300мс, негатив-кэш прокси 1ч — NFR ок).
# Кэши обогащения — 1ч, как раньше (к 30 не возвращаемся: юзер жаловался
# на сплошные ID/инициалы без аватаров при 30+ участниках).


# ── Pydantic-модели ─────────────────────────────────────────────────────────

class ManualLoreUpdate(BaseModel):
    manual_lore: str = Field(max_length=_MANUAL_MAX_CHARS)
    updated_at: str                  # Q8: optimistic-метка ОБЯЗАТЕЛЬНА в теле


class SettingsUpdate(BaseModel):
    auto_enabled: bool | None = None
    auto_period_hours: int | None = Field(
        default=None, ge=_PERIOD_MIN, le=_PERIOD_MAX)
    auto_window_hours: int | None = Field(
        default=None, ge=_PERIOD_MIN, le=_PERIOD_MAX)
    # Раунд 9 (F2, spec §3.6.1/D-3): per-chat тумблер тона по стадиям —
    # колонка relations_enabled; история НЕ пишется (D-2).
    relations_enabled: bool | None = None
    updated_at: str                  # Q8: обязательна в теле


# ── Раунд 9 (T-828/F2, spec §3.6.1): relations ──────────────────────────────
# Ручная пометка {manual_stage, note} живёт в PG chat_profiles.relations
# (Q1); правки — store-методами с optimistic-409 по updated_at профиля.
# stage_manual: 'auto' → сброс на авто (удаление ключа при пустой заметке);
# иначе стадия из MANUAL_STAGES (422 вне enum).
RelationStage = Literal["auto", "stranger", "acquaintance", "regular",
                        "veteran"]


class RelationUpsert(BaseModel):
    """PUT /chat_lore/{chat_id}/relations — user_id в теле (сессионная
    форма F2); сегментный вариант PUT /{user_id} — RelationStageBody."""
    user_id: int | None = Field(default=None, gt=0)
    stage_manual: RelationStage | None = None
    note: str | None = Field(default=None, max_length=_RELATION_NOTE_MAX)
    updated_at: str


class RelationStageBody(BaseModel):
    """PUT /chat_lore/{chat_id}/relations/{user_id} (spec §3.6.1/T-828)."""
    stage_manual: RelationStage | None = None
    note: str | None = Field(default=None, max_length=_RELATION_NOTE_MAX)
    updated_at: str


class RelationRemove(BaseModel):
    """DELETE — user_id в теле (сессионная форма); сегментный вариант —
    только updated_at."""
    user_id: int | None = Field(default=None, gt=0)
    updated_at: str


class RelationStageRemove(BaseModel):
    """DELETE /chat_lore/{chat_id}/relations/{user_id} (spec §3.6.1)."""
    updated_at: str


class RelationsEnabledBody(BaseModel):
    """PUT /chat_lore/{chat_id}/relations_enabled {enabled, updated_at}."""
    enabled: bool
    updated_at: str


class DossierOverrideBody(BaseModel):
    """Раунд 10.20 (БЛОК 3.2/T-1896): PUT ручной правки Досье.

    `traits` — свободный текст (пусто → сброс правки на авто-досье).
    `updated_at` — аддитивно (зарезервировано под optimistic-метку;
    текущее хранилище — SQLite без версионирования, поле не требуется)."""
    traits: str = Field(default="", max_length=_DOSSIER_NOTE_MAX)
    updated_at: str | None = None


class RemapRequest(BaseModel):
    new_chat_id: int


class ChatAdminAdd(BaseModel):
    chat_id: int
    telegram_id: int


# ── helpers: права и компоненты ─────────────────────────────────────────────

def _is_global_admin(cache, telegram_id: int) -> bool:
    """Глобальный admin: канон web/api/deps.user_is_global_admin
    (role_type `global_admin` / legacy-роль admin / wildcard) + прежний
    shortcut settings.ADMIN_USER_ID (services/chat_access.is_admin).

    MOD-ACL-UX-01 (M1): раньше здесь была вторая копия проверки по имени
    роли — пользователь с role_type=global_admin получал отказ.
    """
    if telegram_id == settings.ADMIN_USER_ID:
        return True
    return user_is_global_admin(cache, telegram_id)


async def can_access_chat(cache, store, telegram_id: int,
                          chat_id: int) -> bool:
    """Матрица Q6: глобальный admin ИЛИ строка chat_admins (telegram_id,
    chat_id). Ошибки PG — НЕ глотаем (наверх 503)."""
    if _is_global_admin(cache, telegram_id):
        return True
    return await store.is_chat_admin(telegram_id, chat_id)


def _components() -> tuple:
    """(store, cache, worker) из lore_runtime; отсутствие → 503."""
    store = lore_runtime.get_lore_store()
    if store is None:
        raise HTTPException(status_code=503,
                            detail="chat lore недоступен (не инициализирован)")
    return store, lore_runtime.get_lore_cache(), lore_runtime.get_lore_worker()


def _pg_guard(exc: Exception) -> HTTPException:
    """ChatLorePgUnavailable и прочие PG-сбои → 503 (fail-open по конвенции
    routes.py: PostgreSQL недоступен (R6))."""
    return HTTPException(status_code=503, detail="PostgreSQL недоступен (R6)")


async def _store_call(awaitable):
    """Выполнить store-вызов; ChatLorePgUnavailable → 503 (fail-open)."""
    try:
        return await awaitable
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc


def _conflict(exc: ChatLoreConflict) -> HTTPException:
    """409 optimistic-метки: {"detail": {"code": "conflict",
    "current_updated_at": …}} (Q8)."""
    return HTTPException(status_code=409, detail={
        "code": "conflict",
        "current_updated_at": exc.current_updated_at,
    })


async def _require_chat(cache, store, user: WebAppUser,
                        chat_id: int) -> int:
    """Резолв chat_id + матрица доступа → доступный (резолвнутый) id.
    403 — нет доступа; 503 — PG недоступен.
    F-14 (П.5): DM-скоуп (chat_id > 0) — лор недоступен → 404 (изоляция)."""
    try:
        resolved = await store.resolve_chat_id(chat_id)
        if chat_params.is_dm_scope(resolved):
            raise HTTPException(status_code=404,
                                detail="профиль чата не найден")
        allowed = await can_access_chat(cache, store, user.id, resolved)
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    if not allowed:
        raise HTTPException(status_code=403, detail="permission denied")
    return resolved


async def _profile_or_404(store, chat_id: int):
    """Профиль чата (резолв внутри store); нет → 404."""
    profile = await _store_call(store.get_profile(chat_id))
    if profile is None:
        raise HTTPException(status_code=404, detail="профиль чата не найден")
    return profile


def _preview(text: str) -> str:
    text = str(text or "")
    return text[:_PREVIEW_CHARS] + ("…" if len(text) > _PREVIEW_CHARS else "")


# ── GET /chat_lore/chats ────────────────────────────────────────────────────

@chat_lore_router.get("/chat_lore/chats")
async def list_chats(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Список доступных чатов (Q6): admin — все профили; остальные — только
    свои (строки chat_admins). Неактивные включены с пометкой is_active=false
    (диагностика; spec §3.8)."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    try:
        profiles = await store.list_profiles()
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    if not _is_global_admin(cache, user.id):
        accessible = []
        for profile in profiles:
            try:
                if await store.is_chat_admin(user.id, profile.chat_id):
                    accessible.append(profile)
            except ChatLorePgUnavailable as exc:
                raise _pg_guard(exc) from exc
        profiles = accessible
    # UI-полировка TMA: title/photo_file_id — best-effort через Bot API
    # (RAM-кэш 1ч в web/api/avatars.py); ошибка/нет бота → None-поля.
    enriched = []
    for p in profiles:
        info = await chat_display_info(p.chat_id)
        enriched.append({
            "chat_id": p.chat_id,
            "title": info["title"],
            "photo_file_id": info["photo_file_id"],
            "manual_preview": _preview(p.manual_lore),
            "auto_preview": _preview(p.auto_lore),
            "has_manual": bool((p.manual_lore or "").strip()),
            "has_auto": bool((p.auto_lore or "").strip()),
            "auto_enabled": p.auto_enabled,
            "is_active": p.is_active,
            "updated_at": p.updated_at,
        })
    return enriched


# ── /chat_lore/admins (только глобальный admin на POST/DELETE) ──────────────
# ВАЖНО: регистрируются ДО GET /chat_lore/{chat_id} — иначе литеральный
# сегмент "admins" съедался бы generic-роутом (422 int-парсинг).

@chat_lore_router.get("/chat_lore/admins")
async def list_admins(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int, Query()],
):
    """Список telegram_id админов чата (для доступного чата)."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    try:
        admins = await store.list_chat_admins(chat_id)
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    return admins


@chat_lore_router.post("/chat_lore/admins")
async def add_admin(
    payload: ChatAdminAdd,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Добавить админа чата — ТОЛЬКО глобальный admin (D8/Q6; история
    field='chat_admin', new_value=str(telegram_id))."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    if not _is_global_admin(cache, user.id):
        raise HTTPException(status_code=403, detail="permission denied")
    try:
        added = await store.add_chat_admin(
            payload.chat_id, payload.telegram_id, added_by=user.id)
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    return {"added": bool(added)}


@chat_lore_router.delete("/chat_lore/admins")
async def remove_admin(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int, Query()],
    telegram_id: Annotated[int, Query()],
):
    """Удалить админа чата — ТОЛЬКО глобальный admin (история
    field='chat_admin', old_value=str(telegram_id))."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    if not _is_global_admin(cache, user.id):
        raise HTTPException(status_code=403, detail="permission denied")
    try:
        removed = await store.remove_chat_admin(chat_id, telegram_id)
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    return {"removed": bool(removed)}


# ── GET /chat_lore/{chat_id} ────────────────────────────────────────────────

@chat_lore_router.get("/chat_lore/{chat_id}")
async def get_profile(
    chat_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Профиль чата (полный объект, поля §3.2); 403/404 по матрице."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    profile = await _profile_or_404(store, chat_id)
    return profile.to_dict()


# ── PUT /chat_lore/{chat_id} (manual) ───────────────────────────────────────

@chat_lore_router.put("/chat_lore/{chat_id}")
async def update_manual(
    chat_id: int,
    payload: ManualLoreUpdate,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Ручная правка manual_lore (FR-2): ≤ 4000 символов (422); история
    field='manual', changed_by=telegram_id; optimistic-метка `updated_at` из
    тела (Q8) → 409 {"detail": {"code": "conflict", "current_updated_at"}}."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    try:
        profile = await store.set_manual(
            chat_id, payload.manual_lore,
            changed_by=user.id, expected_updated_at=payload.updated_at)
    except ChatLoreConflict as exc:
        raise _conflict(exc) from exc
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    return profile.to_dict()


# ── PUT /chat_lore/{chat_id}/settings ───────────────────────────────────────

@chat_lore_router.put("/chat_lore/{chat_id}/settings")
async def update_settings(
    chat_id: int,
    payload: SettingsUpdate,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Настройки авто-генерации (по-полевая история; 409 optimistic;
    period/window 1..720 → 422). Раунд 9 (F2/§3.6.1): relations_enabled —
    per-chat тумблер тона по стадиям (БЕЗ истории, D-2; 409 по updated_at)."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    try:
        profile = await store.update_settings(
            chat_id,
            auto_enabled=payload.auto_enabled,
            auto_period_hours=payload.auto_period_hours,
            auto_window_hours=payload.auto_window_hours,
            relations_enabled=payload.relations_enabled,
            changed_by=user.id,
            expected_updated_at=payload.updated_at)
    except ChatLoreConflict as exc:
        raise _conflict(exc) from exc
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    return profile.to_dict()


# ── POST /chat_lore/{chat_id}/generate ──────────────────────────────────────

@chat_lore_router.post("/chat_lore/{chat_id}/generate")
async def generate_now(
    chat_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """«Сгенерировать сейчас» (FR-4): синхронный generate_for_chat(manual=
    True); auto_enabled=false → 409 {"detail": {"code": "auto_disabled"}}."""
    cache = get_cache(request)
    store, _cache_c, worker = _components()
    await _require_chat(cache, store, user, chat_id)
    profile = await _profile_or_404(store, chat_id)
    if not profile.auto_enabled:
        raise HTTPException(status_code=409, detail={"code": "auto_disabled"})
    if worker is None:
        raise HTTPException(status_code=503,
                            detail="chat lore воркер недоступен")
    try:
        result = await worker.generate_for_chat(chat_id, manual=True)
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    status = result.get("status")
    if status == "ok":
        return {"status": "ok", "changed": bool(result.get("changed"))}
    if result.get("reason") in ("auto_disabled", "locked"):
        raise HTTPException(status_code=409,
                            detail={"code": result["reason"]})
    if status in ("failed", "error"):
        raise HTTPException(status_code=500,
                            detail="генерация не удалась (fail-open)")
    return result                        # skipped: quiet_window/no_profile/...


# ── POST /chat_lore/{chat_id}/clear_auto ────────────────────────────────────

@chat_lore_router.post("/chat_lore/{chat_id}/clear_auto")
async def clear_auto(
    chat_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Очистка auto_lore: история field='auto' old=текст new='';
    last_auto_at=NULL (следующий авто-прогон не ждёт период)."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    try:
        profile = await store.clear_auto(chat_id, changed_by=user.id)
    except ChatLoreConflict as exc:
        raise _conflict(exc) from exc
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    return profile.to_dict()


# ── POST /chat_lore/{chat_id}/remap ─────────────────────────────────────────

@chat_lore_router.post("/chat_lore/{chat_id}/remap")
async def remap_chat(
    chat_id: int,
    payload: RemapRequest,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Перепривязка chat_id (D5/Q9): ТОЛЬКО глобальный admin (иначе 403);
    merge-семантика (409 на занятый new НЕ возвращаем); 404 — профиля нет."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    if not _is_global_admin(cache, user.id):
        raise HTTPException(status_code=403, detail="permission denied")
    if payload.new_chat_id == chat_id:
        raise HTTPException(status_code=422, detail="new_chat_id == chat_id")
    await _profile_or_404(store, chat_id)
    try:
        result = await store.migrate_profile(
            old_chat_id=chat_id, new_chat_id=payload.new_chat_id,
            changed_by=user.id)
        profile = await store.get_profile(payload.new_chat_id)
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    if profile is None:
        raise HTTPException(status_code=404, detail="профиль чата не найден")
    return {"status": "ok", "moved": bool(result.get("moved")),
            "merged": bool(result.get("merged")), "profile": profile.to_dict()}


# ── GET /chat_lore/{chat_id}/history ────────────────────────────────────────

@chat_lore_router.get("/chat_lore/{chat_id}/history")
async def get_history(
    chat_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    """Timeline DESC: created_at ISO, field, changed_by, is_ai (changed_by
    NULL = бот/воркер), old_value, new_value (полные — фронт режет на рендер)."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    try:
        rows = await store.history(chat_id, limit=limit,
                                   exclude_fields=("access",))
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    return [
        {
            "created_at": r["created_at"],
            "field": r["field"],
            "changed_by": r["changed_by"],
            "is_ai": r["changed_by"] is None,
            "old_value": r["old_value"],
            "new_value": r["new_value"],
        }
        for r in rows
    ]


# ═══ Раунд 9 (AGI Memory, spec §3.6.1/Q2, T-828/F2): relations ═════════════

def _db_component() -> tuple:
    """(db, relations_service) из lore_runtime (Q2): db None → SQLite-часть
    пуста (fail-open); None-компоненты ловят вызывающие."""
    return lore_runtime.get_lore_db(), lore_runtime.get_relations_service()


@chat_lore_router.get("/chat_lore/{chat_id}/relations")
async def list_relations(
    chat_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Список участников чата с отношениями (spec §3.6.1): SQLite-скоры/
    авто-стадии (users_meta через RelationsService — refresh топ-N по
    limits.relations_api_max_users) + PG manual-стадии/заметки (relations
    JSONB, мерж по str(user_id)); имя — каскад aliases. Сортировка —
    activity_score DESC (None/0 в конце), cap _RELATIONS_LIST_MAX (100).
    Права — can_access_chat; 404 — профиля чата нет; PG down → 503."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    profile = await _profile_or_404(store, chat_id)
    db, relations_service = _db_component()
    # Hotfix-R10 (имена = raw-ID) + раунд 10.4 (B-13): алиасы привязываем
    # НАПРЯМУЮ из per-chat резолва (override чата → глобальные; fail-open →
    # глобальные — то же зеркало bot.py:322), НЕ через
    # RelationsService.aliases — тот гейтится flags.summary_enabled
    # (bot.py:570-571) и при выключенном саммари список участников без
    # алиасов уходил в чистые ID.
    alias_resolver = await summary_aliases.build_alias_resolver(chat_id)
    users: list = []
    names = None
    if relations_service is not None and db is not None:
        try:
            names = await _participant_names(db, chat_id)
            snapshot = await relations_service.get_relations_snapshot(
                chat_id, names=names or None)
            users = [dict(u) for u in snapshot]
        except Exception:
            logger.warning(
                "[relations] SQLite-чтение не удалось — список пуст | "
                "chat_id=%s", chat_id, exc_info=True)
            users = []
    users.sort(key=lambda u: (not bool(u.get("activity_score")),
                              -(float(u.get("activity_score") or 0.0)),
                              int(u.get("user_id") or 0)))
    # UI-полировка TMA + раунд 10.4 (H-2): username — Bot API-обогащение
    # для ВСЕХ строк списка (до _RELATIONS_LIST_MAX=100): Semaphore(5),
    # положительные кэши 1ч, ошибка/None → username=None (fail-open);
    # photo_file_id — только первые _RELATIONS_ENRICH_TOP (фронт лениво
    # догружает аватар с стаггером — существующий механизм).
    semaphore = asyncio.Semaphore(_RELATIONS_SEMAPHORE_LIMIT)

    async def _enrich(u: dict) -> None:
        uid = int(u.get("user_id") or 0)
        try:
            async with semaphore:
                meta = await user_display_info(chat_id, uid)
            u["username"] = meta["username"]
        except Exception:
            logger.warning(
                "[relations] user_display_info failed — fail-open | chat=%s "
                "uid=%s", chat_id, uid, exc_info=True)
            u["username"] = None

    await asyncio.gather(*[_enrich(u) for u in users])
    # photo-обогащение: отдельный проход (кэш отдаёт результат username-раунда);
    photo_meta = {}
    for u in users[:_RELATIONS_ENRICH_TOP]:
        uid = int(u.get("user_id") or 0)
        if uid not in photo_meta:
            try:
                photo_meta[uid] = await user_display_info(chat_id, uid)
            except Exception:
                photo_meta[uid] = {"photo_file_id": None}
        u["photo_file_id"] = photo_meta[uid]["photo_file_id"]
    for u in users[_RELATIONS_ENRICH_TOP:]:
        u["username"] = u.get("username")
        if "photo_file_id" not in u:
            u["photo_file_id"] = None
    # Раунд 10.2 (owner-реквизит): каскад alias → nickname (name-map из
    # _participant_names) → username. Имена — КАК ЕСТЬ: никакой чистки/
    # срезов/капа не делаем (эмодзи/спецсимволы/пробелы внутри — допустимы);
    # «@» с username снимается ВСЕГДА (реквизит: без «@» username показывается
    # только когда имени нет). ID как имя — НИКОГДА: alias_resolver.resolve
    # при пустых алиасах вернул бы str(uid) — пропускаем; если каскад пуст —
    # ключ name удаляем (снапшот мог оставить str(user_id) из _display_name),
    # фронт покажет ''/username, а user_id и так мелким рядом.
    for u in users:
        tidy_name = None
        uid = int(u.get("user_id") or 0)
        alias = alias_resolver.resolve(uid, None, None)
        if str(alias) != str(uid):
            tidy_name = str(alias)
        if not tidy_name and names is not None and uid in names:
            nick = str(names[uid])
            if nick and str(nick) != str(uid):
                tidy_name = nick
        if not tidy_name and u.get("username"):
            tidy_name = str(u["username"]).lstrip("@")
        if tidy_name:
            u["name"] = tidy_name
        elif "name" in u:
            s = u["name"]
            if not s or str(s).strip() == "" or str(s) == str(uid):
                del u["name"]
        # инвариант 10.2: id как имя — никогда (страховка, источник любой)
        if "name" in u and str(u["name"]) == str(uid):
            del u["name"]
    return {
        "chat_id": chat_id,
        "relations_enabled": bool(profile.relations_enabled),
        "users": users[:_RELATIONS_LIST_MAX],
    }


# ── MODERATION-MTPROTO-IDENTITY-01: identity/MTProto diagnostics ────────────
# Small read-only panel in the existing chat management UI: connection state,
# known participants, Telegram count (when available), last sync, completeness
# and the concrete reason. Manual re-sync targets one chat; no new admin module.
@chat_lore_router.get("/chat_lore/{chat_id}/identity")
async def get_identity_status(
    chat_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    resolved = await _require_chat(cache, store, user, chat_id)
    runtime = participant_directory.get_runtime()
    if runtime is not None:
        return await runtime.chat_snapshot(resolved)
    db, _relations = _db_component()
    snapshot = await participant_directory.ParticipantDirectory(
        db).chat_snapshot(resolved)
    snapshot["chat_id"] = resolved
    snapshot["mtproto"] = {"state": "disabled"}
    snapshot["can_resync"] = False
    return snapshot


@chat_lore_router.post("/chat_lore/{chat_id}/identity/resync")
async def resync_identity(
    chat_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    resolved = await _require_chat(cache, store, user, chat_id)
    runtime = participant_directory.get_runtime()
    if runtime is None:
        raise HTTPException(status_code=503,
                            detail="identity source is not initialized")
    return await runtime.resync(resolved)


async def _participant_names(db, chat_id: int) -> dict | None:
    """{user_id: display} из последних авторов сообщений чата (best-effort;
    поверх — каскад aliases в RelationsService; пусто → None = uid).
    Значения — КАК ЕСТЬ (никакого strip/чистки — раунд 10.2); пустые/
    пробельные имена пропускаются как отсутствующие."""
    try:
        rows = await db.get_active_participants(
            chat_id, int(time.time()) - 30 * 86400, 200)
        # R10.24 F18 / ADR-1024-19: источник — aiosqlite.Row (sqlite3.Row),
        # у которого НЕТ .get; читаем поля через канонический row_get,
        # иначе AttributeError глотался broad-except'ом и имена терялись.
        names = {
            int(row_get(r, "user_id")): str(row_get(r, "author_name"))
            for r in rows
            if row_get(r, "user_id")
            and str(row_get(r, "author_name") or "").strip()
        }
    except Exception:
        logger.warning(
            "[relations] имена участников недоступны — uid fallback | "
            "chat_id=%s", chat_id, exc_info=True)
        return None
    return names or None


async def _save_relation(cache, store, user, chat_id: int,
                         user_id: int, stage_manual, note: str | None,
                         updated_at: str) -> dict:
    """Общая реализация PUT relations: stage_manual 'auto'/None → сброс на
    авто (удаление ключа при пустой заметке — store.put_relation);
    иначе — ручная стадия + заметка (updated_by=telegram_id в JSONB-аудит,
    D-2). 409 optimistic → _conflict; 503 PG."""
    await _require_chat(cache, store, user, chat_id)
    stage = None if stage_manual in (None, "auto") else stage_manual
    try:
        profile = await store.put_relation(
            chat_id, user_id, stage=stage, note=note,
            expected_updated_at=updated_at, updated_by=user.id)
    except ChatLoreConflict as exc:
        raise _conflict(exc) from exc
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    return profile.to_dict()


# PUT /chat_lore/{chat_id}/relations — user_id в теле (форма F2-сессии)
@chat_lore_router.put("/chat_lore/{chat_id}/relations")
async def put_relation_body(
    chat_id: int,
    payload: RelationUpsert,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Ручная пометка юзера {user_id, stage_manual, note} (форма F2)."""
    if payload.user_id is None:
        raise HTTPException(status_code=422, detail="user_id обязателен")
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    return await _save_relation(cache, store, user, chat_id,
                                payload.user_id, payload.stage_manual,
                                payload.note, payload.updated_at)


# PUT /chat_lore/{chat_id}/relations/{user_id} (spec §3.6.1/T-828)
@chat_lore_router.put("/chat_lore/{chat_id}/relations/{user_id}")
async def put_relation_path(
    chat_id: int,
    user_id: int,
    payload: RelationStageBody,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Ручная пометка юзера {stage_manual, note, updated_at} — сегментная
    форма (spec). user_id вне (0, …] → 422."""
    if user_id <= 0:
        raise HTTPException(status_code=422, detail="user_id вне диапазона")
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    return await _save_relation(cache, store, user, chat_id, user_id,
                                payload.stage_manual, payload.note,
                                payload.updated_at)


# DELETE /chat_lore/{chat_id}/relations — user_id в теле (форма F2)
@chat_lore_router.delete("/chat_lore/{chat_id}/relations")
async def delete_relation_body(
    chat_id: int,
    payload: RelationRemove,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Сброс юзера на авто (удаление ключа relations; 409 optimistic)."""
    if payload.user_id is None:
        raise HTTPException(status_code=422, detail="user_id обязателен")
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    return await _delete_relation(cache, store, user, chat_id,
                                  payload.user_id, payload.updated_at)


# DELETE /chat_lore/{chat_id}/relations/{user_id} (spec §3.6.1/T-828)
@chat_lore_router.delete("/chat_lore/{chat_id}/relations/{user_id}")
async def delete_relation_path(
    chat_id: int,
    user_id: int,
    payload: RelationStageRemove,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Сброс юзера на авто — сегментная форма (spec)."""
    if user_id <= 0:
        raise HTTPException(status_code=422, detail="user_id вне диапазона")
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    return await _delete_relation(cache, store, user, chat_id, user_id,
                                  payload.updated_at)


async def _delete_relation(cache, store, user, chat_id: int, user_id: int,
                           updated_at: str) -> dict:
    await _require_chat(cache, store, user, chat_id)
    try:
        profile = await store.delete_relation(
            chat_id, user_id, expected_updated_at=updated_at)
    except ChatLoreConflict as exc:
        raise _conflict(exc) from exc
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    return profile.to_dict()


# PUT /chat_lore/{chat_id}/relations_enabled (D-3/§3.6.1: тумблер per-chat)
@chat_lore_router.put("/chat_lore/{chat_id}/relations_enabled")
async def set_relations_enabled(
    chat_id: int,
    payload: RelationsEnabledBody,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Включение/выключение тона по стадиям для чата (БЕЗ истории, D-2;
    optimistic 409 по updated_at профиля). Профиля нет → ensure-профиль
    (store.set_relations_enabled). Ответ — обновлённый профиль."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    try:
        profile = await store.set_relations_enabled(
            chat_id, payload.enabled, expected_updated_at=payload.updated_at)
    except ChatLoreConflict as exc:
        raise _conflict(exc) from exc
    except ChatLorePgUnavailable as exc:
        raise _pg_guard(exc) from exc
    return profile.to_dict()


# ═══ Раунд 10.20 (БЛОК 3.2/T-1896): Досье участника (чтение + правка) ═══════
# Досье — агрегация graph_facts (get_persona_card, 66.9) + ручная правка
# админа (persona_dossier_overrides, аддитивная SQLite-таблица). Контракты
# аддитивны (R16): user_id — ключ, имя — производное. Канонический resolve
# имени — тот же AliasResolver, что у relations (fail-open).


async def _dossier_name(chat_id: int, user_id: int,
                        fallback_name: str | None) -> str:
    """Канон-имя участника: AliasResolver → fallback (query) → ''. ID как имя
    — никогда (инвариант 10.2: имя-заглушка не показывается)."""
    name = ''
    try:
        resolver = await summary_aliases.build_alias_resolver(chat_id)
        resolved = resolver.resolve(user_id, None, None)
        if resolved and str(resolved) != str(user_id):
            name = str(resolved)
    except Exception:
        logger.warning("[dossier] alias-резолв не удался — fallback | "
                       "chat=%s uid=%s", chat_id, user_id, exc_info=True)
    if not name:
        candidate = str(fallback_name or '').strip()
        if candidate and candidate != str(user_id):
            name = candidate
    return name


async def _dossier_payload(db, chat_id: int, user_id: int,
                           name: str) -> dict:
    """Собрать досье участника (без записи). Fail-open: ошибка чтения →
    пустое досье (200), но ручная правка возвращается.

    F1 (spec §3.2.1): аддитивно отдаём сгенерированный Слоем Б портрет
    (`portrait`/`patterns`/`themes`/`generated_updated_at`/`portrait_source`
    + `generated_portrait`). Приоритет — ручная правка (`manual_traits`):
    при непустой правке `portrait_source='manual'`."""
    now_ts = int(time.time())
    facts: list = []
    links: list = []
    override = ''
    generated: dict | None = None
    if name:
        try:
            card = await db.get_persona_card(
                chat_id, name, _DOSSIER_MAX_ITEMS, now_ts, user_id=user_id)
            facts = list(card.get("facts") or [])
            links = [
                {"source_name": link.get("source_name"),
                 "relation_type": link.get("relation_type"),
                 "target_name": link.get("target_name")}
                for link in (card.get("links") or [])
            ]
        except Exception:
            logger.warning("[dossier] card read failed — пусто | chat=%s "
                           "uid=%s", chat_id, user_id, exc_info=True)
        try:
            generated = await db.get_generated_dossier(chat_id, name)
        except Exception:
            logger.warning("[dossier] generated read failed — пусто | "
                           "chat=%s uid=%s", chat_id, user_id, exc_info=True)
    try:
        override = await db.get_dossier_override(chat_id, user_id)
    except Exception:
        logger.warning("[dossier] override read failed — пусто | chat=%s "
                       "uid=%s", chat_id, user_id, exc_info=True)
    extracted = format_dossier_block(facts, [], _DOSSIER_MAX_CHARS)
    generated_portrait = str((generated or {}).get("portrait") or "")
    if str(override or "").strip():
        portrait_source = "manual"
        effective_portrait = override
    elif generated_portrait:
        portrait_source = "generated"
        effective_portrait = generated_portrait
    else:
        portrait_source = "none"
        effective_portrait = ""
    payload = {
        "chat_id": chat_id,
        "user_id": user_id,
        "name": name,
        "facts": facts[:_DOSSIER_MAX_ITEMS],
        "links": links[:_DOSSIER_MAX_ITEMS],
        "extracted": extracted,
        "manual_traits": override,
        # F1 (аддитивно, R16): сгенерированный портрет/паттерны/темы.
        "portrait": effective_portrait,
        "generated_portrait": generated_portrait,
        "patterns": list((generated or {}).get("patterns") or []),
        "themes": list((generated or {}).get("themes") or []),
        "generated_updated_at": (generated or {}).get("updated_at"),
        "portrait_source": portrait_source,
    }
    # mca-04b (режим 2, T-3896/T-3903, D-MCA04A-2): чтение старой записи —
    # read-time восстановление происхождения через контракт §98
    # (`reconstruct_fact_provenance`; вектор — кандидат, не доказательство;
    # `original` не присваивается). Bounded (≤5 фактов), fail-open, гейт —
    # `MCA_DOSSIER_READ_RECONSTRUCTION_ENABLED` (инертен при OFF нижележащего
    # `MCA_EVIDENCE_RECONSTRUCTION_ENABLED`).
    await _reconstruct_missing_provenance(db, chat_id, name)
    return payload


async def _reconstruct_missing_provenance(db, chat_id: int,
                                           name: str | None) -> None:
    """Bounded read-time reconstruction (режим 2 §8.3). Никогда не бросает."""
    try:
        from services import mca_gates, provenance
    except Exception:
        return
    if not mca_gates.dossier_read_reconstruction_enabled():
        return
    try:
        rows = await db.facts_without_evidence_links(
            chat_id, target_user=(name or None), limit=5)
    except Exception:
        return
    for row in rows[:5]:
        try:
            await provenance.reconstruct_fact_provenance(
                db, fact_id=int(row["id"]), chat_id=int(chat_id),
                fact_text=str(row["fact"] or ""))
        except Exception:
            continue



@chat_lore_router.get("/chat_lore/{chat_id}/dossier/{user_id}")
async def get_dossier(
    chat_id: int,
    user_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    name: Annotated[str | None, Query(max_length=200)] = None,
):
    """GET досье участника: авто-досье (экстрактор Личности) + ручная правка."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    db, _relations_service = _db_component()
    if db is None:
        raise HTTPException(status_code=503, detail="память недоступна")
    canon = await _dossier_name(chat_id, user_id, name)
    return await _dossier_payload(db, chat_id, user_id, canon)


@chat_lore_router.put("/chat_lore/{chat_id}/dossier/{user_id}")
async def put_dossier(
    chat_id: int,
    user_id: int,
    payload: DossierOverrideBody,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    name: Annotated[str | None, Query(max_length=200)] = None,
):
    """PUT ручной правки досье участника. Пустой `traits` → сброс на авто
    (удаление строки). Ответ — актуальное досье (extracted + manual_traits)."""
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    db, _relations_service = _db_component()
    if db is None:
        raise HTTPException(status_code=503, detail="память недоступна")
    canon = await _dossier_name(chat_id, user_id, name)
    traits = str(payload.traits or "")
    if len(traits) > _DOSSIER_NOTE_MAX:
        raise HTTPException(status_code=422, detail="traits слишком длинный")
    try:
        if traits.strip():
            await db.set_dossier_override(
                chat_id, user_id, traits, int(time.time()))
        else:
            await db.delete_dossier_override(chat_id, user_id)
    except Exception as exc:
        logger.warning("[dossier] override write failed | chat=%s uid=%s",
                       chat_id, user_id, exc_info=True)
        raise HTTPException(status_code=503,
                            detail="не удалось сохранить досье") from exc
    logger.info("[dossier] override saved | chat=%s uid=%s by=%s",
                chat_id, user_id, user.id)
    return await _dossier_payload(db, chat_id, user_id, canon)


# ═══ F8 round 10.22 (ADR-1022-8): асинхронная пересборка досье ═════════════
# Фоновая пересборка (job-store → snapshot → confirmed-cleanup → чанковый
# Слой А/Б → rollback при отмене). Флаг DOSSIER_REBUILD_UI_ENABLED (env-only,
# default ON): OFF → все эндпоинты 404. R17: job-view — числа/коды.

_PERIOD_WINDOW = {"30": 720, "90": 2160, "180": 4320, "all": 0}
_TERMINAL_REBUILD_STATUSES = frozenset({"done", "failed", "cancelled"})


def _rebuild_rollback_retryable(job: dict) -> bool:
    """Spec §2.6 п.5 (F8): разрешает повторный cancel-rollback для `failed`.

    Терминальные статусы отдают 200 без действий, но два случая требуют
    восстановления производных из снапшота:
      * `error_code == 'rollback_failed'` — прошлый откат упал, снапшот цел;
      * `cleaned > 0` / `rebuilt > 0` — пересборка оборвалась, часть фактов
        участника уже изменена/удалена (ручной откат иначе недостижим).
    Условие `rollback.done == false` + наличие `snapshot_ref` — иначе
    откатывать нечего."""
    if not isinstance(job, dict) or job.get("status") != "failed":
        return False
    rollback = job.get("rollback") or {}
    if rollback.get("done"):
        return False
    if not str(job.get("snapshot_ref") or "").strip():
        return False
    return (job.get("error_code") == "rollback_failed"
            or int(job.get("cleaned") or 0) > 0
            or int(job.get("rebuilt") or 0) > 0)


class DossierRebuildBody(BaseModel):
    """Тело POST rebuild: период окна (default 180 дней)."""
    period: Literal["30", "90", "180", "all"] = "180"


def _rebuild_enabled() -> bool:
    return bool(getattr(settings, "DOSSIER_REBUILD_UI_ENABLED", True))


def _dossier_full_enabled() -> bool:
    """mca-04b (ADR-1027-9 D13): мастер-гейт единого контракта full rebuild
    (`MCA_DOSSIER_REBUILD_ENABLED`, default ON). OFF → точный legacy-путь
    (bounded-window прогресс/подсчёт, паритет baseline)."""
    try:
        from services import mca_gates
        return mca_gates.dossier_rebuild_enabled()
    except Exception:
        return False


def _rebuild_disabled() -> HTTPException:
    return HTTPException(status_code=404, detail="пересборка досье выключена")


def _schedule_rebuild(coro):
    """Запуск фоновой задачи (прецедент web/api/memory_agi.py:335). Тесты
    подменяют, чтобы захватить/закрыть корутину детерминированно."""
    return asyncio.create_task(coro)


def _rebuild_jobs():
    return drj.get_job_store()


async def _rebuild_job_or_404(jobs, job_id: str, chat_id: int,
                              user_id: int) -> dict:
    try:
        job = await jobs.get(job_id)
    except Exception:
        job = None
    if (job is None or int(job.get("chat_id") or 0) != int(chat_id)
            or int(job.get("user_id") or 0) != int(user_id)):
        raise HTTPException(status_code=404, detail="job не найден")
    return job


# GET latest — регистрируется ДО `{job_id}`, иначе литерал съестся job_id.
@chat_lore_router.get(
    "/chat_lore/{chat_id}/dossier/{user_id}/rebuild/latest")
async def latest_dossier_rebuild(
    chat_id: int,
    user_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Последний job юзера (для persistence при reopen мини-аппа) или 204.
    Fail-open: ошибка job-store → 204 (UI не падает)."""
    if not _rebuild_enabled():
        raise _rebuild_disabled()
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    try:
        job = await _rebuild_jobs().latest(chat_id, user_id)
    except Exception:
        job = None
    if job is None:
        return Response(status_code=204)
    return drj.job_view(job)


# GET статус job'а (идемпотентно; polling ~2с только пока job активен).
@chat_lore_router.get(
    "/chat_lore/{chat_id}/dossier/{user_id}/rebuild/{job_id}")
async def get_dossier_rebuild(
    chat_id: int,
    user_id: int,
    job_id: str,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Статус/прогресс job'а (R17-safe job-view). Чужой/неизвестный → 404."""
    if not _rebuild_enabled():
        raise _rebuild_disabled()
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    job = await _rebuild_job_or_404(_rebuild_jobs(), job_id, chat_id, user_id)
    return drj.job_view(job)


# POST старт пересборки → 202 {job_id, ...} (HTTP не блокируется).
@chat_lore_router.post(
    "/chat_lore/{chat_id}/dossier/{user_id}/rebuild")
async def start_dossier_rebuild(
    chat_id: int,
    user_id: int,
    payload: DossierRebuildBody,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    name: Annotated[str | None, Query(max_length=200)] = None,
):
    """Запуск фоновой пересборки досье участника (period 30/90/180/all).

    409 `{code:'already_running', job_id}` при активном job на (chat,user);
    409 `{code:'chat_locked'}` при кросс-процессном lock (CLI F1)."""
    if not _rebuild_enabled():
        raise _rebuild_disabled()
    cache = get_cache(request)
    store, _cache_c, worker = _components()
    await _require_chat(cache, store, user, chat_id)
    db, _relations_service = _db_component()
    if db is None:
        raise HTTPException(status_code=503, detail="память недоступна")
    if worker is None or not hasattr(worker, "rebuild_dossier_for_user"):
        raise HTTPException(status_code=503, detail="воркер пересборки недоступен")
    canon = await _dossier_name(chat_id, user_id, name)
    if not canon:
        raise HTTPException(status_code=422,
                            detail="не удалось определить участника")
    jobs = _rebuild_jobs()
    try:
        active = await jobs.find_active(chat_id, user_id)
    except Exception:
        active = None
    if active is not None:
        # mca-04b (ADR-1027-9 D3/A89): `paused` (budget exhaustion/модель) —
        # НЕ терминал: повторный старт ВОЗОБНОВЛЯЕТ тот же job с checkpoint
        # (cursor), attempt+1; неполный диапазон остаётся в очереди.
        if (str(active.get("status") or "") == "paused"
                and str(active.get("mode") or "") == "full"):
            return await _resume_paused_rebuild(
                jobs, db, worker, active, chat_id=chat_id, user_id=user_id,
                lock=lock, jobs_dir=jobs.dir_path)
        raise HTTPException(status_code=409, detail={
            "code": "already_running",
            "job_id": str(active.get("job_id") or ""),
        })
    # S10.22-5: `interrupted` больше не блокирует новый старт. Фиксируем
    # вытеснение прерванного job'а (он остаётся в store для ручного отката).
    try:
        previous = await jobs.latest(chat_id, user_id)
    except Exception:
        previous = None
    if previous is not None and str(
            previous.get("status") or "") == "interrupted":
        logger.warning("[dossier] rebuild supersedes interrupted job | "
                       "chat=%s uid=%s", chat_id, user_id)
    lock = drj.acquire_chat_lock(jobs.dir_path, chat_id)
    if lock is None:
        raise HTTPException(status_code=409, detail={"code": "chat_locked"})
    period = payload.period
    window_hours = int(_PERIOD_WINDOW.get(period, 4320))
    chunk = max(1, int(getattr(
        settings, "DOSSIER_REBUILD_CHUNK_SIZE", 40) or 40))
    # mca-04b (ADR-1027-9 D1/REQ-MCA04B-10): при master-гейте ON — единый
    # контракт full rebuild: прогресс/total считаются от ПОЛНОГО диапазона
    # (не от bounded window; live-window limit ≠ предел пересборки).
    # OFF → точный legacy-подсчёт (bounded window, паритет baseline).
    full_mode = _dossier_full_enabled() and hasattr(
        worker, "rebuild_dossier_full")
    count = 0
    try:
        if full_mode:
            count = int(await worker.count_range_messages(
                chat_id, window_hours=window_hours) or 0)
        else:
            count = int(await worker.count_window_messages(
                chat_id, window_hours=window_hours) or 0)
    except Exception:
        count = 0
    if full_mode:
        bounded = max(0, count)
    else:
        max_msgs = max(1, int(getattr(
            settings, "LORE_WINDOW_MAX_MESSAGES", 300) or 300))
        bounded = min(count, max_msgs) if count > 0 else 0
    total = int(math.ceil(bounded / chunk)) if bounded > 0 else 0
    job_id = secrets.token_hex(16)
    try:
        await jobs.create(
            job_id, chat_id=chat_id, user_id=user_id, target_name=canon,
            actor_id=user.id, period=period, window_hours=window_hours,
            chunk_size=chunk, total=total)
        if full_mode:
            # Контракт full rebuild: поля job'а аддитивно (R17-safe).
            await jobs.update(job_id, mode="full",
                              scope_kind=("full" if window_hours <= 0
                                          else "range"))
        task = _schedule_rebuild(drj.run_dossier_rebuild(
            store=jobs, db=db, worker=worker, job_id=job_id, chat_id=chat_id,
            user_id=user_id, target_name=canon, window_hours=window_hours,
            chunk_size=chunk, jobs_dir=jobs.dir_path,
            archive_dir=getattr(settings, "MEMORY_BACKUP_DIR", "backups"),
            lock=lock))
        jobs.register_task(job_id, task)
    except Exception as exc:
        lock.release()
        try:
            await jobs.update(job_id, status="failed",
                              error_code="schedule_failed",
                              finished_at=int(time.time()))
        except Exception:
            pass
        logger.warning("[dossier] rebuild schedule failed | chat=%s uid=%s",
                       chat_id, user_id, exc_info=True)
        raise HTTPException(status_code=503,
                            detail="не удалось запустить пересборку") from exc
    logger.info("[dossier] rebuild started | chat=%s uid=%s period=%s "
                "total=%s by=%s", chat_id, user_id, period, total, user.id)
    body = {
        "job_id": job_id, "status": "queued", "period": period,
        "window_hours": window_hours, "total": total, "processed": 0,
    }
    if full_mode:
        body["mode"] = "full"
        body["scope_kind"] = "full" if window_hours <= 0 else "range"
    return JSONResponse(status_code=202, content=body)


async def _resume_paused_rebuild(jobs, db, worker, active: dict, *,
                                 chat_id: int, user_id: int, lock, jobs_dir):
    """mca-04b (A89): resume `paused` full-rebuild job'а с checkpoint
    (cursor) — тот же job_id, attempt+1; дублей нет (дедуп записей + keyset
    от курсора). Fail-closed: ошибка планирования → 503 (статус остаётся
    paused — неполный диапазон в очереди)."""
    job_id = str(active.get("job_id") or "")
    window_hours = int(active.get("window_hours") or 0)
    chunk = max(1, int(active.get("chunk_size") or 40))
    target_name = str(active.get("target_name") or "")
    try:
        task = _schedule_rebuild(drj.run_dossier_rebuild(
            store=jobs, db=db, worker=worker, job_id=job_id, chat_id=chat_id,
            user_id=user_id, target_name=target_name,
            window_hours=window_hours, chunk_size=chunk, jobs_dir=jobs_dir,
            archive_dir=getattr(settings, "MEMORY_BACKUP_DIR", "backups"),
            lock=lock))
        jobs.register_task(job_id, task)
    except Exception as exc:
        lock.release()
        logger.warning("[dossier] rebuild resume failed | chat=%s uid=%s",
                       chat_id, user_id, exc_info=True)
        raise HTTPException(status_code=503,
                            detail="не удалось возобновить пересборку") from exc
    logger.info("[dossier] rebuild resumed | chat=%s uid=%s job=%s",
                chat_id, user_id, job_id)
    return JSONResponse(status_code=202, content={
        "job_id": job_id, "status": "queued", "resumed": True,
        "mode": "full",
        "cursor_ts": active.get("cursor_ts"),
        "cursor_id": active.get("cursor_id"),
        "processed": int(active.get("processed") or 0),
        "total": int(active.get("total") or 0),
    })


# POST cancel: активный → 202 cancelling (кооперативно → rollback);
# interrupted → 202 + ручной rollback; terminal → 200 текущий статус/rollback.
@chat_lore_router.post(
    "/chat_lore/{chat_id}/dossier/{user_id}/rebuild/{job_id}/cancel")
async def cancel_dossier_rebuild(
    chat_id: int,
    user_id: int,
    job_id: str,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Отмена = rollback (не kill): восстановление досье/фактов юзера из
    стартового снапшота. Идемпотентно на terminal-статусах."""
    if not _rebuild_enabled():
        raise _rebuild_disabled()
    cache = get_cache(request)
    store, _cache_c, _worker = _components()
    await _require_chat(cache, store, user, chat_id)
    jobs = _rebuild_jobs()
    job = await _rebuild_job_or_404(jobs, job_id, chat_id, user_id)
    status = str(job.get("status") or "")
    view = drj.job_view(job)
    # F8 §2.6 п.5: `failed` из-за упавшего rollback (или частичной пересборки)
    # — не тупик: разрешаем повторный откат из сохранённого снапшота.
    retryable = _rebuild_rollback_retryable(job)
    if status in _TERMINAL_REBUILD_STATUSES and not retryable:
        return {"status": status, "rollback": view["rollback"]}
    if status == "paused" and str(job.get("mode") or "") == "full":
        # mca-04b (SC-12): full-контракт не удалял производные (staging/
        # аддитивная запись) — отмена паузы = терминальный `cancelled` БЕЗ
        # деструктивного rollback (старые факты и так целы).
        await jobs.update(job_id, status="cancelled", stage="finalize",
                          reason_code="cancelled",
                          finished_at=int(time.time()))
        return {"status": "cancelled",
                "rollback": view["rollback"]}
    if status == "cancelling" and job.get("cancel_requested"):
        raise HTTPException(status_code=409, detail={"code": "cancelling"})
    try:
        await jobs.update(job_id, cancel_requested=True, status="cancelling")
    except Exception as exc:
        raise HTTPException(status_code=503,
                            detail="job-store недоступен") from exc
    task = jobs.get_task(job_id)
    if task is None or task.done():
        # interrupted (после рестарта) / нет живого раннера → ручной rollback.
        db, _relations_service = _db_component()
        if db is None:
            raise HTTPException(status_code=503, detail="память недоступна")
        _schedule_rebuild(drj.perform_rollback(
            jobs, db, job_id, jobs_dir=jobs.dir_path, chat_id=chat_id,
            target_name=str(job.get("target_name") or ""),
            reason="cancelled"))
    logger.info("[dossier] rebuild cancel requested | chat=%s uid=%s "
                "status=%s", chat_id, user_id, status)
    return JSONResponse(status_code=202, content={"status": "cancelling"})
