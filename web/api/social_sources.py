"""LP-12-C (EPIC-LIVING-PERSONALITY §12.6) — social-sources control plane API.

Отдельный файл-зона (прецедент `stories.py`/`memory_topics.py`); общий
`web/api/routes.py` не меняется. Маршруты:

* ``GET  /api/search/social``            — effective-статус (per-platform),
  разрешённые доски и последние исходы из существующего `mca_events`;
* ``POST /api/search/social/probe``      — реальная проба публичных операций
  (bounded, timeout, только `SafeFetcher`), всегда 200 для известной
  площадки; сбой не отключает источник;
* ``GET  /api/search/social/boards``     — живой каталог досок (кэш);
* ``PUT  /api/search/social/dvach/boards`` — сохранить разрешённые доски
  ПОСЛЕ валидации по каталогу; невалидный набор → 422 без записи.

RBAC: глобальный админ (канон `_require_global_admin`). Чат-скоуп статуса —
существующая матрица `roles.access_for` + `access.can_access_chat`; подставить
чужой чат аргументом нельзя. Секреты не читаются и не возвращаются (R17).
"""
from __future__ import annotations

import logging
import time
from typing import Annotated

from aiogram.utils.web_app import WebAppUser
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from services import access as access_srv
from services import lore_runtime
from services import roles as roles_srv
from services.social_sources import control_plane
from web.api.deps import get_cache, get_tma_user
from web.api.memory_agi import _require_global_admin

logger = logging.getLogger(__name__)

social_sources_router = APIRouter()

#: Прецедент `/api/llm/test`: повтор той же пробы чаще 5 секунд → 429.
_PROBE_MIN_INTERVAL = 5.0
_PROBE_LAST_TTL = 3600.0
_PROBE_LAST: dict[tuple[int, str], float] = {}


def reset_social_probe_rate_limit() -> None:
    """Тест-точка сброса серверного rate-limit пробы."""
    _PROBE_LAST.clear()


def _prune_probe_last(now: float) -> None:
    if len(_PROBE_LAST) < 256:
        return
    stale = [key for key, ts in _PROBE_LAST.items()
             if now - ts > _PROBE_LAST_TTL]
    for key in stale:
        _PROBE_LAST.pop(key, None)


class SocialProbeRequest(BaseModel):
    """Типизированная проба площадки (никакого free-form CLI/shell)."""

    model_config = ConfigDict(extra="forbid")

    platform: str = Field(default="dvach", max_length=32)
    board: str | None = Field(default=None, max_length=32)
    thread: str | None = Field(default=None, max_length=12)


class SocialBoardsUpdate(BaseModel):
    """Полный набор разрешённых досок (пустой = без ограничения)."""

    model_config = ConfigDict(extra="forbid")

    boards: list[str] = Field(default_factory=list, max_length=1000)


async def _require_chat_scope(request: Request, user: WebAppUser,
                              chat_id: int) -> None:
    cache = get_cache(request)
    try:
        ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    except Exception:
        raise HTTPException(status_code=403,
                            detail="permission denied") from None
    if not access_srv.can_access_chat(ctx, chat_id):
        raise HTTPException(status_code=403, detail="permission denied")


def _lore_db_or_none():
    try:
        return lore_runtime.get_lore_db()
    except Exception:          # pragma: no cover - защитная ветка
        return None


@social_sources_router.get("/search/social")
async def get_social_sources_status(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: int | None = Query(default=None),
):
    """Effective-статус без сети; чат-скоуп — канонический ACL."""
    _require_global_admin(request, user)
    scope = int(chat_id) if chat_id not in (None, 0) else None
    if scope is not None:
        await _require_chat_scope(request, user, scope)
    try:
        return await control_plane.control_plane_status(
            scope, db=_lore_db_or_none(), cache=get_cache(request))
    except HTTPException:
        raise
    except Exception:
        logger.warning("[social-control] status failed | chat=%s",
                       scope, exc_info=True)
        raise HTTPException(status_code=503,
                            detail="состояние социальных источников "
                                   "недоступно") from None


@social_sources_router.post("/search/social/probe")
async def post_social_sources_probe(
    payload: SocialProbeRequest,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Реальная публичная проба; всегда 200 для dvach (в т.ч. при сбое)."""
    _require_global_admin(request, user)
    platform = str(payload.platform or "").strip().lower()
    if platform != control_plane.PLATFORM:
        raise HTTPException(status_code=422,
                            detail="неизвестная площадка для пробы")
    now = time.monotonic()
    _prune_probe_last(now)
    rl_key = (int(user.id), platform)
    last = _PROBE_LAST.get(rl_key, 0.0)
    if now - last < _PROBE_MIN_INTERVAL:
        raise HTTPException(status_code=429,
                            detail="повтор пробы чаще 5 секунд")
    _PROBE_LAST[rl_key] = now
    try:
        return await control_plane.probe_platform(
            platform, board=payload.board, thread=payload.thread)
    except Exception:
        logger.warning("[social-control] probe failed | platform=%s",
                       platform, exc_info=True)
        return {"ok": False, "platform": platform,
                "checked_at": control_plane.now_iso(), "latency_ms": 0,
                "status": "unavailable", "operations": [],
                "message": "проба не выполнена"}


@social_sources_router.get("/search/social/boards")
async def get_social_sources_boards(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    refresh: int = Query(default=0, ge=0, le=1),
):
    """Живой каталог досок (кэш свежести); ошибка — честный ``ok:false``."""
    _require_global_admin(request, user)
    try:
        return await control_plane.board_catalog(
            force_refresh=bool(refresh), cache=get_cache(request))
    except Exception:
        logger.warning("[social-control] boards failed", exc_info=True)
        return {"ok": False, "checked_at": control_plane.now_iso(),
                "count": 0, "boards": [],
                "error": {"code": "catalog_unavailable", "retryable": True}}


@social_sources_router.put("/search/social/dvach/boards")
async def put_social_sources_dvach_boards(
    payload: SocialBoardsUpdate,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Сохранить разрешённые доски с валидацией по живому каталогу."""
    _require_global_admin(request, user)
    cache = get_cache(request)
    if not getattr(cache, "pg_available", False):
        raise HTTPException(status_code=503,
                            detail="PostgreSQL недоступен: список не сохранён")
    try:
        result = await control_plane.save_boards(cache, payload.boards)
    except control_plane.CatalogUnavailable:
        raise HTTPException(
            status_code=503,
            detail="живой каталог досок недоступен: список не изменён") \
            from None
    except HTTPException:
        raise
    except Exception:
        logger.warning("[social-control] save boards failed", exc_info=True)
        raise HTTPException(status_code=503,
                            detail="список досок не сохранён") from None
    if not result.get("ok"):
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_boards",
                    "rejected": result.get("rejected") or [],
                    "message": "список не сохранён: есть неизвестные доски"})
    return result


__all__ = ["social_sources_router", "reset_social_probe_rate_limit"]
