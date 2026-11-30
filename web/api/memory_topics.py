"""LP-11-A TOPIC-REGISTRY — read-only REST API «Темы и история».

Два маршрута (отдельный файл-зона, прецедент `web/api/stories.py`; общий
`web/api/routes.py` не меняется):

* `GET /api/memory/topics` — каталог тем чата с точными агрегатами,
  покрытием, сериями и `MetricResult`;
* `GET /api/memory/topics/{topic_id}` — карточка темы (периоды, покрытие,
  ссылки на эпизоды/сообщения).

Границы:

* RBAC — только глобальный admin (`_require_global_admin`, канон
  `web/api/memory_agi.py`) и chat scope через существующую матрицу
  `roles.access_for` + `access.can_access_chat` (прецедент stories). Тема
  другого чата не резолвится: 404 без раскрытия существования.
* Read-only: ни одной записи, миграции и фоновой работы в обработчике.
* R17: наружу — ID/ключи/числа/периоды; сырой текст сообщений не отдаётся и
  не логируется (только chat_id/topic_id и коды).
"""
from __future__ import annotations

import dataclasses
import logging
from typing import Annotated

from aiogram.utils.web_app import WebAppUser
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from services import access as access_srv
from services import memory_topics
from services import roles as roles_srv
from web.api.deps import get_cache, get_tma_user
from web.api.memory_agi import _db_or_503, _require_global_admin

logger = logging.getLogger(__name__)

memory_topics_router = APIRouter()

_PERIOD_PATTERN = r"^\d{4}(-\d{2})?$"


async def _require_chat_scope(request: Request, user: WebAppUser,
                              chat_id: int) -> None:
    """Доступ к чату — существующая матрица; чужой чат → 403."""
    cache = get_cache(request)
    try:
        ctx = await roles_srv.access_for(user.id, chat_id, cache=cache)
    except Exception:
        raise HTTPException(status_code=403,
                            detail="permission denied") from None
    if not access_srv.can_access_chat(ctx, chat_id):
        raise HTTPException(status_code=403, detail="permission denied")


def _jsonable(value):
    """Рекурсивно сериализовать `MetricResult`/tuple в JSON-совместимое."""
    if dataclasses.is_dataclass(value):
        return _jsonable(dataclasses.asdict(value))
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _read_failed(chat_id: int, topic_id: int | None = None) -> HTTPException:
    logger.warning("[memory_topics] read failed | chat=%s | topic=%s",
                   chat_id, topic_id, exc_info=True)
    return HTTPException(status_code=503,
                         detail="агрегаты тем недоступны")


@memory_topics_router.get("/memory/topics")
async def memory_topics_list(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int, Query()],
    period: Annotated[str | None, Query(pattern=_PERIOD_PATTERN)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Каталог тем чата: точные агрегаты, серии, покрытие, MetricResult."""
    _require_global_admin(request, user)
    if int(chat_id) == 0:
        raise HTTPException(status_code=422, detail="chat_id обязателен")
    await _require_chat_scope(request, user, chat_id)
    db = _db_or_503()
    try:
        payload = await memory_topics.list_topics(
            db, chat_id, period=period, limit=limit, offset=offset)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except Exception:
        raise _read_failed(chat_id) from None
    return _jsonable(payload)


@memory_topics_router.get("/memory/topics/{topic_id}")
async def memory_topic_detail(
    request: Request,
    topic_id: Annotated[int, Path(ge=1)],
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int, Query()],
    period: Annotated[str | None, Query(pattern=_PERIOD_PATTERN)] = None,
):
    """Карточка темы; тема другого чата → 404 без раскрытия существования."""
    _require_global_admin(request, user)
    if int(chat_id) == 0:
        raise HTTPException(status_code=422, detail="chat_id обязателен")
    await _require_chat_scope(request, user, chat_id)
    db = _db_or_503()
    try:
        payload = await memory_topics.aggregate_topic(
            db, chat_id, topic_id, period=period, include_links=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except Exception:
        raise _read_failed(chat_id, topic_id) from None
    if payload is None:
        raise HTTPException(status_code=404, detail="тема не найдена")
    return _jsonable(payload)


__all__ = ["memory_topics_router"]
