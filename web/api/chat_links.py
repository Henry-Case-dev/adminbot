"""Management/status API for explicit directional adjacent-chat links.

Extends the existing access control surface (`/api/access/*`); it is not a
separate administration app or transport.  Both chats' administrators (or an
authenticated global administrator with verified Telegram admin rights) can
create/revoke links; listing never reveals unlinked/inaccessible chats.
"""
from __future__ import annotations

import asyncio
from typing import Annotated, Any

from aiogram.utils.web_app import WebAppUser
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from services import chat_links
from services import lore_runtime
from services import roles as roles_srv
from services import web_runtime
from web.api.deps import get_cache, get_tma_user

chat_links_router = APIRouter()


class ChatLinkBody(BaseModel):
    source_chat_id: int
    target_chat_id: int
    permissions: dict[str, bool] = Field(default_factory=dict)
    topics: list[int] = Field(default_factory=list)
    initiators: list[int] = Field(default_factory=list)
    data_classes: list[str] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    expires_at: int | None = None


class ChatLinkRevokeBody(BaseModel):
    reason: str = ""


_LINK_ERROR_MESSAGES = {
    "chat_scope_invalid": "Укажите корректные ID обоих чатов",
    "same_chat_not_a_link": "Нужны два разных чата",
    "actor_required": "Не определён администратор",
    "permissions_required": "Выберите хотя бы одно разрешённое действие",
    "both_chat_admins_required": (
        "Нужны права администратора обеих групп"),
    "expires_invalid": "Некорректный срок действия",
    "expires_in_past": "Срок действия уже истёк",
    "link_store_unavailable": "Хранилище связей временно недоступно",
}


def _create_error(reason: str) -> dict:
    code = str(reason or "link_invalid")
    return {"code": code,
            "message": _LINK_ERROR_MESSAGES.get(
                code, "Не удалось создать связь; проверьте параметры")}


def _db():
    db = lore_runtime.get_lore_db()
    if db is None:
        raise HTTPException(status_code=503,
                            detail="Хранилище связей недоступно")
    return db


async def _both_admin(bot, user_id: int, source: int, target: int) -> bool:
    if bot is None:
        return False
    source_ok, target_ok = await asyncio.gather(
        chat_links.is_chat_admin(bot, source, user_id),
        chat_links.is_chat_admin(bot, target, user_id),
    )
    return bool(source_ok and target_ok)


def _link_payload(link: dict, dependents: list[dict]) -> dict[str, Any]:
    return {
        "link_id": link.get("link_id"),
        "source_chat_id": link.get("source_chat_id"),
        "target_chat_id": link.get("target_chat_id"),
        "direction": (f"Чат {link.get('source_chat_id')} → "
                      f"Чат {link.get('target_chat_id')}"),
        "permissions": dict(link.get("permissions") or {}),
        "topics": list(link.get("topics") or []),
        "initiators": list(link.get("initiators") or []),
        "data_classes": list(link.get("data_classes") or []),
        "actions": list(link.get("actions") or []),
        "created_at": link.get("created_at"),
        "expires_at": link.get("expires_at"),
        "revoked_at": link.get("revoked_at"),
        "revoked_by": link.get("revoked_by"),
        "revoke_reason": link.get("revoke_reason", ""),
        "active": link.get("revoked_at") is None,
        "dependent_tasks": dependents,
        "consequences": (
            "Отключение остановит будущие, ожидающие и повторные действия "
            "по этой связи; независимые задачи и обратное направление не "
            "затрагиваются."),
    }


@chat_links_router.get("/chat_links")
async def list_chat_links(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    include_revoked: bool = False,
):
    cache = get_cache(request)
    ctx = await roles_srv.access_for(user.id, cache=cache)
    db = _db()
    await chat_links.ensure_schema(db)
    links = await chat_links.list_all_links(
        db, include_revoked=bool(include_revoked))
    if ctx.is_global_admin:
        visible_links = list(links)
    else:
        bot = web_runtime.get_web_bot()
        checks = await asyncio.gather(*[
            _both_admin(bot, user.id, int(link["source_chat_id"]),
                        int(link["target_chat_id"]))
            for link in links
        ], return_exceptions=True)
        visible_links = [
            link for link, ok in zip(links, checks) if ok is True
        ]
    out = []
    for link in visible_links:
        deps = await chat_links.list_link_dependents(
            db, str(link["link_id"]))
        out.append(_link_payload(link, deps))
    return {"links": out, "is_global_admin": bool(ctx.is_global_admin)}


@chat_links_router.post("/chat_links")
async def create_chat_link(
    payload: ChatLinkBody,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    bot = web_runtime.get_web_bot()
    if bot is None:
        raise HTTPException(status_code=503,
                            detail="Проверка администраторов недоступна")
    if not await _both_admin(bot, user.id, int(payload.source_chat_id),
                             int(payload.target_chat_id)):
        raise HTTPException(
            status_code=403,
            detail="Нужны права администратора обеих групп")
    db = _db()
    await chat_links.ensure_schema(db)
    link, reason = await chat_links.create_link(
        db, actor_user_id=int(user.id),
        source_chat_id=int(payload.source_chat_id),
        target_chat_id=int(payload.target_chat_id),
        permissions=payload.permissions,
        topics=payload.topics, initiators=payload.initiators,
        data_classes=payload.data_classes, actions=payload.actions,
        expires_at=payload.expires_at, bot=bot)
    if link is None:
        code = 409 if reason in ("same_chat_not_a_link",) else 422
        raise HTTPException(status_code=code, detail=_create_error(reason))
    return _link_payload(link, [])


@chat_links_router.post("/chat_links/{link_id}/revoke")
async def revoke_chat_link(
    link_id: str,
    payload: ChatLinkRevokeBody,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    db = _db()
    await chat_links.ensure_schema(db)
    link = await chat_links.get_link(db, str(link_id))
    if link is None:
        raise HTTPException(status_code=404, detail="Связь не найдена")
    bot = web_runtime.get_web_bot()
    if not await _both_admin(
            bot, user.id, int(link["source_chat_id"]),
            int(link["target_chat_id"])):
        raise HTTPException(
            status_code=403,
            detail="Нужны права администратора обеих групп")
    ok = await chat_links.revoke_link(
        db, str(link_id), actor_user_id=int(user.id),
        reason=payload.reason or "revoked_by_admin")
    if not ok:
        raise HTTPException(status_code=409,
                            detail="Связь уже отключена")
    fresh = await chat_links.get_link(db, str(link_id)) or link
    deps = await chat_links.list_link_dependents(db, str(link_id))
    return _link_payload(fresh, deps)


__all__ = ["chat_links_router"]
