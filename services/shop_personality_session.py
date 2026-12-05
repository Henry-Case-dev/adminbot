"""EPIC-LIVING-PERSONALITY §5/§6 — durable temporary-personality overlay.

A purchased personality is *temporary session state*, not a permanent prompt
revision.  It must therefore not be written into ``character.core`` (that
resource goes through the prompt journal / version policy), and it must not
create a second Core registry.  This module owns the tiny, dependency-free
contract shared by the shop effect and the prompt composer:

* one chat-scoped key inside the existing ``chat_params.overrides`` document
  (``shop.personality``); the key is not a prompt key, so writing it does not
  bypass prompt versioning;
* the overlay is a plain JSON document with the purchased text, the order and
  directive identity, a revision and an absolute expiry;
* readers (``prompt_composer.resolve_core_ref``) use the overlay only while it
  is enabled and not expired, so restore after expiry is a read-time fact even
  if no maintenance job has run yet.

The overlay never carries payment data, grants or tool authority.  Applying
or clearing it is done by the real shop effect through the existing
``services.chat_params`` single-writer path; there is no second store.
"""
from __future__ import annotations

import time
from typing import Any, Mapping

#: Key inside ``chat_params.overrides``.  Deliberately outside the
#: ``prompts.*`` / ``character.*`` / ``style.*`` guarded namespaces.
PERSONALITY_OVERRIDE_KEY = "shop.personality"

#: Participant-scoped behaviour lives under its own override key so several
#: speakers can have independent overlays without overwriting the chat one.
PERSONALITY_USER_KEY_PREFIX = "shop.personality.user:"


def personality_user_key(user_id: int) -> str:
    return f"{PERSONALITY_USER_KEY_PREFIX}{int(user_id)}"

#: Closed set of overlay status values.
STATUS_ACTIVE = "active"
STATUS_CLEARED = "cleared"


def _as_document(raw: Any) -> dict | None:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, (str, bytes, bytearray)):
        import json
        try:
            parsed = json.loads(raw.decode("utf-8") if isinstance(
                raw, (bytes, bytearray)) else raw)
        except Exception:
            return None
        return dict(parsed) if isinstance(parsed, Mapping) else None
    return None


def core_text_of(document: Mapping | None) -> str:
    """Purchased Core text, verbatim (no rewrite/truncation)."""
    doc = document if isinstance(document, Mapping) else {}
    for key in ("core_text", "text"):
        value = doc.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def active_personality(raw: Any, *, now: float | int | None = None
                       ) -> dict | None:
    """Return the overlay if it is active at ``now``, else ``None``.

    Expiry, not a timer, is the authority: an expired document is ignored by
    every reader even before cleanup removes it. A temporary personality
    without a finite, valid ``expires_at`` is never active — the unbounded
    overlay is invalid state, not an eternal session.
    """
    doc = _as_document(raw)
    if doc is None:
        return None
    if str(doc.get("status") or STATUS_ACTIVE) != STATUS_ACTIVE:
        return None
    if not bool(doc.get("enabled", True)):
        return None
    if not core_text_of(doc):
        return None
    expires_at = doc.get("expires_at")
    if expires_at is None:
        return None
    try:
        moment = time.time() if now is None else float(now)
        if moment >= float(expires_at):
            return None
    except (TypeError, ValueError):
        return None
    return doc


def build_override(*, order_id: str, directive_id: str, core_text: str,
                   expires_at: float | int, revision: int = 1,
                   chat_id: int | None = None) -> dict:
    """Canonical overlay document written into ``chat_params.overrides``.

    A bought personality is always temporary, so ``expires_at`` is required and
    must be a positive timestamp. There is no indefinite overlay form.
    """
    if expires_at is None or float(expires_at) <= 0:
        raise ValueError("personality override requires a finite expires_at")
    return {
        "status": STATUS_ACTIVE,
        "enabled": True,
        "order_id": str(order_id),
        "directive_id": str(directive_id or ""),
        "chat_id": int(chat_id) if chat_id is not None else None,
        "revision": max(1, int(revision or 1)),
        "core_text": str(core_text),
        "expires_at": float(expires_at),
    }


__all__ = [
    "PERSONALITY_OVERRIDE_KEY",
    "PERSONALITY_USER_KEY_PREFIX",
    "personality_user_key",
    "STATUS_ACTIVE",
    "STATUS_CLEARED",
    "active_personality",
    "build_override",
    "core_text_of",
]
