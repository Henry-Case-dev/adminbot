"""EPIC-LIVING-PERSONALITY §7/§8.1 — семантический checkout в Mini App.

Заменяет ручную форму модерации (mute/kick/delete_message + user/message id).
Пользователь описывает действие словами, сервер разбирает намерение, проверяет
цель/права/цену и возвращает предпросмотр; платёж создаётся только после
подтверждения. Сеанс принадлежит паре (Telegram user, chat) из подписанного
initData/заголовка и не может быть прочитан/подтверждён другим участником.
"""
from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field

from handlers.shop import get_shop_service
from handlers.shop_votes import get_shop_intake
from services.shop_moderation_intake import (
    STATUS_PREVIEW,
    STATUS_UNAVAILABLE,
)
from web.api.deps import get_tma_user

logger = logging.getLogger(__name__)

shop_votes_router = APIRouter(prefix="/shop", tags=["shop"])

_UNAVAILABLE = {
    "status": "unavailable",
    "message": "Магазин временно недоступен. Звёзды не списаны.",
}

#: Reasons that mean the confirmed card no longer matches the live material
#: offer. The API then returns the current preview (with its new fingerprint)
#: instead of creating an order; the Mini App must be confirmed again.
_MATERIAL_CHANGE_REASONS = frozenset(
    {"price_changed", "offer_changed", "preview_changed"})


class DescribeBody(BaseModel):
    product_key: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=64)


class SessionBody(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)


class ConfirmBody(SessionBody):
    """Confirm must present the opaque material fingerprint that was shown.

    ``None``/absent is kept only so a legacy/outdated client receives the
    current preview instead of a generic 422; it is passed to the canonical
    service as an *unbound* value and is refused there.
    """

    fingerprint: str | None = Field(default=None, max_length=64)


def _chat_id(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value != 0 else None


def _payload(outcome) -> dict[str, Any]:
    return {
        "status": outcome.status,
        "session_id": outcome.session_id,
        "message": outcome.text,
        "question": outcome.question,
        "missing": list(outcome.missing),
        "preview": dict(outcome.preview or {}),
        "order_id": outcome.order_id,
        "invoice_sent": bool(outcome.invoice_sent),
        "free_authorized": bool(outcome.free_authorized),
        "revision": int(outcome.revision or 0),
    }


def _require(
        user, x_chat_id: str | None) -> tuple[Any, int] | dict[str, Any]:
    service = get_shop_service()
    intake = get_shop_intake()
    if service is None or intake is None:
        return dict(_UNAVAILABLE)
    chat_id = _chat_id(x_chat_id)
    if chat_id is None:
        return {"status": "chat_required",
                "message": "Выберите групповой чат: действие происходит в нём."}
    if chat_id >= 0:
        return {"status": "chat_required",
                "message": "Этот товар работает только в групповом чате."}
    return intake, chat_id


@shop_votes_router.post("/describe")
async def shop_describe(
    request: Request,
    body: DescribeBody,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Свободный текст → уточнения/предпросмотр. Заказ НЕ создаётся."""
    ready = _require(user, x_chat_id)
    if isinstance(ready, dict):
        return ready
    intake, chat_id = ready
    outcome = await intake.describe(
        user_id=int(user.id), chat_id=int(chat_id),
        product_key=body.product_key, text=body.text,
        session_id=body.session_id or "")
    return _payload(outcome)


@shop_votes_router.post("/confirm")
async def shop_confirm(
    body: ConfirmBody,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Подтверждение предпросмотра: счёт/бесплатный запуск на покупателя.

    The submitted ``fingerprint`` is the opaque material version of the card
    the user saw; the canonical intake refuses an empty/mismatched value.  On a
    material change the API returns the refreshed preview so the Mini App can
    show the actual terms and require a new confirmation; no order, invoice or
    effect is created by a stale/unbound call.
    """
    ready = _require(user, x_chat_id)
    if isinstance(ready, dict):
        return ready
    intake, chat_id = ready
    outcome = await intake.confirm(
        user_id=int(user.id), chat_id=int(chat_id),
        session_id=body.session_id,
        expected_fingerprint=str(body.fingerprint or ""))
    if (outcome.status == STATUS_UNAVAILABLE
            and outcome.reason in _MATERIAL_CHANGE_REASONS):
        fresh = await intake.refresh_preview(
            user_id=int(user.id), chat_id=int(chat_id),
            session_id=body.session_id)
        if fresh.status == STATUS_PREVIEW:
            payload = _payload(fresh)
            # Keep the honest "terms changed" explanation while the preview
            # carries the actual current conditions and its new fingerprint.
            payload["message"] = outcome.text or payload.get("message") or ""
            payload["refreshed"] = True
            return payload
        return _payload(fresh)
    return _payload(outcome)


@shop_votes_router.post("/cancel")
async def shop_cancel(
    body: SessionBody,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    ready = _require(user, x_chat_id)
    if isinstance(ready, dict):
        return ready
    intake, chat_id = ready
    outcome = await intake.cancel(
        user_id=int(user.id), chat_id=int(chat_id),
        session_id=body.session_id)
    return _payload(outcome)


@shop_votes_router.get("/session/{session_id}")
async def shop_session(
    session_id: str,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Восстановление фактического состояния (§23) без нового заказа."""
    ready = _require(user, x_chat_id)
    if isinstance(ready, dict):
        return ready
    intake, chat_id = ready
    outcome = intake.session_view(
        user_id=int(user.id), chat_id=int(chat_id), session_id=session_id)
    if outcome is None:
        return {"status": "not_found", "message": "Сеанс не найден."}
    return _payload(outcome)


__all__ = ["shop_votes_router"]
