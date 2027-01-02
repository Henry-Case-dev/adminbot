"""Search module admin API (status, real probe, real test run, trace).

Paths are mounted under ``/api`` by routes registration; RBAC — global admin
for provider/status/run operations, chat scope checked when ``chat_id`` is
given; secrets are never returned (only configured/last4).
"""
from __future__ import annotations

import logging
import time
from typing import Annotated

from aiogram.utils.web_app import WebAppUser
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from config.settings import settings
from services import access as access_srv
from services import roles as roles_srv
from services import search_admin
from web.api.deps import get_cache, get_tma_user, user_is_global_admin

logger = logging.getLogger(__name__)

search_admin_router = APIRouter()

_PROBE_MIN_INTERVAL = 5.0
_PROBE_LAST: dict[tuple[int, str], float] = {}


def reset_search_probe_rate_limit() -> None:
    _PROBE_LAST.clear()


def _require_global_admin(request: Request, user: WebAppUser) -> None:
    tid = getattr(user, "id", None)
    if tid is not None and int(tid) == int(settings.ADMIN_USER_ID):
        return
    if not user_is_global_admin(get_cache(request), tid):
        raise HTTPException(status_code=403, detail="permission denied")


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


class SearchProbeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=64)
    chat_id: int | None = None


class SearchRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=2000)
    route: str = Field(default="manual_test", max_length=32)
    intent_class: str = Field(default="general", max_length=32)
    provider: str | None = Field(default=None, max_length=64)
    site: str | None = Field(default=None, max_length=255)
    region: str | None = Field(default=None, max_length=32)
    language: str | None = Field(default=None, max_length=16)
    freshness: str | None = Field(default=None, max_length=16)
    chat_id: int | None = None


class SearchRunCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1, max_length=64)


@search_admin_router.get("/search/admin/status")
async def get_search_admin_status(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: int | None = Query(default=None),
):
    _require_global_admin(request, user)
    scope = int(chat_id) if chat_id not in (None, 0) else None
    if scope is not None:
        await _require_chat_scope(request, user, scope)
    try:
        return await search_admin.status(scope)
    except Exception:
        logger.warning("[search-admin] status failed", exc_info=True)
        raise HTTPException(status_code=503,
                            detail="состояние поиска недоступно") from None


@search_admin_router.post("/search/admin/probe")
async def post_search_admin_probe(
    payload: SearchProbeRequest,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    _require_global_admin(request, user)
    if payload.chat_id not in (None, 0):
        await _require_chat_scope(request, user, int(payload.chat_id))
    provider = str(payload.provider or "").strip().lower()
    now = time.monotonic()
    rl_key = (int(user.id), provider)
    last = _PROBE_LAST.get(rl_key, 0.0)
    if now - last < _PROBE_MIN_INTERVAL:
        raise HTTPException(status_code=429,
                            detail="повтор пробы чаще 5 секунд")
    _PROBE_LAST[rl_key] = now
    try:
        return await search_admin.probe_provider(provider)
    except Exception:
        logger.warning("[search-admin] probe failed | provider=%s",
                       provider, exc_info=True)
        return {"ok": False, "provider": provider, "status": "unavailable",
                "error_code": "probe_failed", "checked_at": time.time()}


@search_admin_router.post("/search/admin/run")
async def post_search_admin_run(
    payload: SearchRunRequest,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    _require_global_admin(request, user)
    if payload.chat_id not in (None, 0):
        await _require_chat_scope(request, user, int(payload.chat_id))
    return await search_admin.run_test(
        query=payload.query,
        route=payload.route,
        intent_class=payload.intent_class,
        provider=payload.provider,
        site=payload.site,
        region=payload.region,
        language=payload.language,
        freshness=payload.freshness,
        chat_id=int(payload.chat_id) if payload.chat_id not in (None, 0)
        else None,
    )


@search_admin_router.post("/search/admin/run/cancel")
async def post_search_admin_run_cancel(
    payload: SearchRunCancelRequest,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    _require_global_admin(request, user)
    result = search_admin.cancel_run(payload.run_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail="запуск не найден")
    return result


@search_admin_router.get("/search/admin/traces")
async def get_search_admin_traces(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    route: str | None = Query(default=None),
    since: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
):
    _require_global_admin(request, user)
    rows = search_admin.list_runs(route=route, since=since, limit=limit)
    return {"ok": True, "count": len(rows), "runs": rows}


@search_admin_router.get("/search/admin/traces/{run_id}")
async def get_search_admin_trace(
    run_id: str,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    _require_global_admin(request, user)
    run = search_admin.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="запуск не найден")
    events: list[dict] = []
    try:
        from services import lore_runtime
        from services import mca_events
        db = lore_runtime.get_lore_db()
        if db is not None:
            events = await mca_events.query_events(
                db, pipeline_run_id=str(run_id), limit=200)
    except Exception:
        events = []
    return {"ok": True, "run": run, "mca_events": events}


__all__ = [
    "search_admin_router",
    "reset_search_probe_rate_limit",
]
