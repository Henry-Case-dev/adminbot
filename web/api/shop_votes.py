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
    EDIT_FIELD_DURATION,
    STATUS_ERROR,
    STATUS_PREVIEW,
    STATUS_UNAVAILABLE,
)
from web.api.deps import get_tma_user

logger = logging.getLogger(__name__)

shop_votes_router = APIRouter(prefix="/shop", tags=["shop"])

_UNAVAILABLE = {
    "status": "unavailable",
    # Transport-unavailable reason; no repeated no-debit suffix is added.
    # The server has no session/price context in this branch.
    "message": "Магазин временно недоступен.",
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
    revision: int | None = Field(default=None, ge=0)
    question: str | None = Field(default=None, max_length=1000)


class ConfirmBody(SessionBody):
    """Confirm must present the opaque material fingerprint that was shown.

    ``None``/absent is kept only so a legacy/outdated client receives the
    current preview instead of a generic 422; it is passed to the canonical
    service as an *unbound* value and is refused there.
    """

    fingerprint: str | None = Field(default=None, max_length=128)


class DurationBody(SessionBody):
    """Formal duration/tier button selection bound to the shown card.

    ``fingerprint`` is mandatory for this new button: selecting a term is a
    material change of the shown offer and must present the same opaque card
    version as confirm.  A stale/missing card never mutates the proposal and
    never creates an order; the canonical intake returns the current preview
    (with a new fingerprint) for an explicit re-confirmation.
    """

    fingerprint: str = Field(min_length=1, max_length=128)
    tier_id: str | None = Field(default=None, max_length=64)
    duration_seconds: int | None = Field(default=None, ge=0)
    indefinite: bool = False


class TargetChoiceBody(SessionBody):
    target_user_id: int = Field(gt=0)


class TermModeBody(SessionBody):
    mode: str = Field(min_length=1, max_length=32)


class ActionChoiceBody(SessionBody):
    capability: str = Field(min_length=1, max_length=64)


class ClarificationDurationBody(SessionBody):
    tier_id: str | None = Field(default=None, max_length=64)
    duration_seconds: int | None = Field(default=None, ge=0)
    indefinite: bool = False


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


@shop_votes_router.post("/duration")
async def shop_duration(
    body: DurationBody,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Select a duration/tier of the shown card; never pays by itself.

    The submitted ``fingerprint`` is compared by the canonical intake on the
    SAME loaded session that the edit uses, before any async work; the
    existing ``expected_revision`` CAS then guards a concurrent writer.  The
    selected tier id is canonical and the server resolves its live duration,
    price and availability.  A stale/missing card returns the current honest
    preview with a new fingerprint (no order/invoice/effect); corrected terms
    still require the normal explicit ``/confirm``.
    """
    ready = _require(user, x_chat_id)
    if isinstance(ready, dict):
        return ready
    intake, chat_id = ready
    if not (body.indefinite or body.duration_seconds is not None
            or body.tier_id):
        return {"status": "selection_required",
                "message": "Выберите тариф или срок."}
    outcome = await intake.edit_field(
        user_id=int(user.id), chat_id=int(chat_id),
        session_id=body.session_id, field=EDIT_FIELD_DURATION,
        duration_seconds=body.duration_seconds, tier_id=body.tier_id,
        indefinite=bool(body.indefinite),
        expected_fingerprint=str(body.fingerprint))
    if (outcome.status == STATUS_UNAVAILABLE
            and outcome.reason in _MATERIAL_CHANGE_REASONS):
        fresh = await intake.refresh_preview(
            user_id=int(user.id), chat_id=int(chat_id),
            session_id=body.session_id)
        if fresh.status == STATUS_PREVIEW:
            payload = _payload(fresh)
            payload["message"] = outcome.text or payload.get("message") or ""
            payload["refreshed"] = True
            return payload
        return _payload(fresh)
    if (outcome.status == STATUS_ERROR
            and getattr(outcome, "reason", "") == "state_changed"):
        # The final expected_revision CAS lost to another writer.  Return
        # that writer's current card without mutating it again.
        view = intake.session_view(
            user_id=int(user.id), chat_id=int(chat_id),
            session_id=body.session_id)
        if view is not None:
            payload = _payload(view)
            payload["message"] = outcome.text or payload.get("message") or ""
            payload["refreshed"] = True
            return payload
    return _payload(outcome)


@shop_votes_router.post("/select-target")
async def shop_select_target(
    body: TargetChoiceBody,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    ready = _require(user, x_chat_id)
    if isinstance(ready, dict):
        return ready
    intake, chat_id = ready
    outcome = await intake.select_target(
        user_id=int(user.id), chat_id=int(chat_id),
        session_id=body.session_id,
        target_user_id=int(body.target_user_id),
        expected_revision=body.revision,
        expected_question=str(body.question or ""))
    return _payload(outcome)


@shop_votes_router.post("/select-term-mode")
async def shop_select_term_mode(
    body: TermModeBody,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    ready = _require(user, x_chat_id)
    if isinstance(ready, dict):
        return ready
    intake, chat_id = ready
    outcome = await intake.select_term_mode(
        user_id=int(user.id), chat_id=int(chat_id),
        session_id=body.session_id, mode=body.mode,
        expected_revision=body.revision,
        expected_question=str(body.question or ""))
    return _payload(outcome)


@shop_votes_router.post("/select-action")
async def shop_select_action(
    body: ActionChoiceBody,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    ready = _require(user, x_chat_id)
    if isinstance(ready, dict):
        return ready
    intake, chat_id = ready
    outcome = await intake.edit_field(
        user_id=int(user.id), chat_id=int(chat_id),
        session_id=body.session_id, field="action",
        capability=body.capability, expected_revision=body.revision,
        expected_question=str(body.question or ""))
    return _payload(outcome)


@shop_votes_router.post("/select-duration")
async def shop_select_duration(
    body: ClarificationDurationBody,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    ready = _require(user, x_chat_id)
    if isinstance(ready, dict):
        return ready
    intake, chat_id = ready
    outcome = await intake.edit_field(
        user_id=int(user.id), chat_id=int(chat_id),
        session_id=body.session_id, field=EDIT_FIELD_DURATION,
        duration_seconds=body.duration_seconds, tier_id=body.tier_id,
        indefinite=bool(body.indefinite), expected_revision=body.revision,
        expected_question=str(body.question or ""))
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
