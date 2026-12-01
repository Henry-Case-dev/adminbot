"""EPIC-GRANT-01 §9.1 — admin control path for managed-action emergency stop.

Reachable, ACL-scoped API for the existing admin surface. It does not add a
second executor, scheduler or LLM path: the endpoint resolves the operator
from Telegram WebApp initData with the existing global-admin dependency and
calls the durable ``services.action_grants`` control switch.

Security:

* operator identity/permission comes only from the signed initData dependency
  (`requires_global_admin`), never from request fields;
* `admin_verified=True` is passed to the store only after that dependency;
* CSRF is covered by the signed WebApp initData; a replayed clear is rejected
  by the mandatory `expected_generation` compare-and-set, and replaying a stop
  is idempotent (it can only keep a scope stopped);
* every stop/clear is written to `action_control_audit` with actor, source,
  request id, generation and reason.

Scope: a global admin may stop/clear the global scope or one chat scope. The
chat-admin-local scope path remains a later UI/ACL slice; this API does not
accept an admin flag or a user id from the body.
"""
from __future__ import annotations

import logging
from typing import Annotated

from aiogram.utils.web_app import WebAppUser
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from services import action_grants as grants
from web.api.deps import requires_global_admin

logger = logging.getLogger(__name__)

action_control_router = APIRouter()


class ActionControlBody(BaseModel):
    scope: str | int | None = None
    chat_id: int | None = None
    reason: str = Field(default="", max_length=200)
    confirm: bool = False
    expected_generation: int | None = None
    request_id: str | None = Field(default=None, max_length=128)


class ActionControlResponse(BaseModel):
    ok: bool
    action: str
    scope: str
    stopped: bool
    generation: int
    revoked_grants: int = 0
    cancelled_actions: int = 0
    reason_code: str = ""
    actor_user_id: int


def _scope_of(body: ActionControlBody) -> str:
    """Resolve ``global`` or one chat scope; reject ambiguous/spoofed input."""
    if body.chat_id is not None:
        if body.scope not in (None, "") and str(body.scope) != str(
                body.chat_id):
            raise HTTPException(status_code=422,
                                detail={"code": "ambiguous_scope"})
        return grants.scope_key_for(int(body.chat_id))
    raw = body.scope
    if raw is None or raw == "" or raw == "global":
        return grants.SCOPE_GLOBAL
    if isinstance(raw, bool):
        raise HTTPException(status_code=422,
                            detail={"code": "invalid_scope"})
    if isinstance(raw, int):
        return grants.scope_key_for(int(raw))
    text = str(raw).strip()
    if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
        return grants.scope_key_for(int(text))
    if text.startswith("chat:"):
        suffix = text[5:]
        if suffix.isdigit() or (suffix.startswith("-")
                                and suffix[1:].isdigit()):
            return grants.scope_key_for(int(suffix))
    raise HTTPException(status_code=422, detail={"code": "invalid_scope"})


def _db():
    """Explicit action-control SQLite dependency bound in bot.py.

    Raises :class:`grants.ControlDatabaseUnavailable` when startup did not
    bind it; the routes translate that into a fail-closed 503.
    """
    return grants.get_control_db()


def _error_response(action: str, scope: str, result, actor_id: int):
    reason = str(result.reason_code or "control_failed")
    if reason == grants.REASON_ADMIN_REQUIRED:
        status = 403
    elif reason == grants.REASON_STALE_CONTROL_GENERATION:
        status = 409
    else:
        status = 503
    return JSONResponse(
        status_code=status,
        content={
            "ok": False, "action": action, "scope": scope,
            "stopped": bool(result.stopped),
            "generation": int(result.generation or 0),
            "revoked_grants": int(result.revoked_grants or 0),
            "cancelled_actions": int(result.cancelled_actions or 0),
            "reason_code": reason, "actor_user_id": int(actor_id),
        })


def _unbound_response(action: str, scope: str, actor_id: int):
    """Fail-closed result when the explicit control DB dependency is unbound."""
    result = grants.StopResult(
        False, scope_key=scope,
        reason_code=grants.REASON_GRANT_STORE_UNAVAILABLE)
    return _error_response(action, scope, result, actor_id)


@action_control_router.post(
    "/action-control/stop", response_model=ActionControlResponse)
async def stop_managed_actions(
    body: ActionControlBody,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Engage the durable emergency stop for global or one chat scope."""
    if not body.confirm:
        raise HTTPException(status_code=422,
                            detail={"code": "confirmation_required"})
    scope = _scope_of(body)
    # The dependency above already validated the signed initData and global
    # ACL; request fields cannot supply admin identity or this flag.
    try:
        db = _db()
    except grants.ControlDatabaseUnavailable:
        return _unbound_response("stop", scope, user.id)
    result = await grants.engage_emergency_stop(
        db, scope_key=scope, reason=body.reason,
        actor_user_id=user.id, actor_source="telegram_webapp_acl",
        admin_verified=True, expected_generation=body.expected_generation,
        request_id=body.request_id or "")
    if result.reason_code:
        return _error_response("stop", scope, result, user.id)
    return ActionControlResponse(
        ok=True, action="stop", scope=scope, stopped=bool(result.stopped),
        generation=int(result.generation),
        revoked_grants=int(result.revoked_grants),
        cancelled_actions=int(result.cancelled_actions),
        reason_code="", actor_user_id=int(user.id))


@action_control_router.post(
    "/action-control/clear", response_model=ActionControlResponse)
async def clear_managed_actions(
    body: ActionControlBody,
    user: Annotated[WebAppUser, Depends(requires_global_admin())],
):
    """Clear a stop; the mandatory generation CAS rejects replayed clears."""
    if not body.confirm:
        raise HTTPException(status_code=422,
                            detail={"code": "confirmation_required"})
    if body.expected_generation is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "expected_generation_required"})
    scope = _scope_of(body)
    # Same server-derived ACL proof; the body only carries scope/reason/CAS.
    try:
        db = _db()
    except grants.ControlDatabaseUnavailable:
        return _unbound_response("clear", scope, user.id)
    result = await grants.clear_emergency_stop(
        db, scope_key=scope, reason=body.reason,
        actor_user_id=user.id, actor_source="telegram_webapp_acl",
        admin_verified=True, expected_generation=body.expected_generation,
        request_id=body.request_id or "")
    if result.reason_code:
        return _error_response("clear", scope, result, user.id)
    return ActionControlResponse(
        ok=True, action="clear", scope=scope, stopped=bool(result.stopped),
        generation=int(result.generation),
        revoked_grants=0, cancelled_actions=0,
        reason_code="", actor_user_id=int(user.id))
