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

import math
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


def _now() -> float:
    """Current epoch seconds; tests/simulators may pin this seam."""
    return time.time()

#: Provenance carried into the prompt manifest for a paid temporary Core.
SOURCE_TEMPORARY = "temporary"
ORIGIN_SHOP_PURCHASE = "shop_purchase"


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


def _compose_texts(holders: list[dict]) -> str:
    """Formal composition of the live holders' approved texts.

    No model call: the purchased texts are authoritative. Distinct texts are
    kept in holder order so two independently purchased compatible rules are
    both effective, without inventing wording.
    """
    texts: list[str] = []
    for holder in holders:
        text = str(holder.get("core_text") or "").strip()
        if text and text not in texts:
            texts.append(text)
    return "\n\n".join(texts)


def core_text_of(document: Mapping | None) -> str:
    """Purchased Core text, verbatim (no rewrite/truncation).

    A multi-holder document exposes the formal composition of its holders; a
    legacy single-holder document keeps its exact text.
    """
    doc = document if isinstance(document, Mapping) else {}
    for key in ("core_text", "text"):
        value = doc.get(key)
        if isinstance(value, str) and value.strip():
            return value
    holders = doc.get("holders")
    if isinstance(holders, (list, tuple)):
        return _compose_texts([dict(item) for item in holders
                               if isinstance(item, Mapping)])
    return ""


def _finite_expiry(value: Any) -> float | None:
    """Absolute expiry as a finite, positive timestamp, else ``None``.

    A temporary personality is bounded by definition, so ``None`` (missing),
    zero/negative values, unparseable values and non-finite floats
    (``NaN``/``±Infinity``) are all invalid state rather than an unbounded or
    accidentally "active" window.  JSON cannot produce NaN/inf in strict
    mode, but a crafted overlay or a bad caller can; the reader and the writer
    share this single predicate.
    """
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return number


def active_personality(raw: Any, *, now: float | int | None = None
                       ) -> dict | None:
    """Return the active overlay at ``now``, else ``None``.

    Expiry, not a timer, is the authority: an expired document is ignored by
    every reader even before cleanup removes it.  ``now == expires_at`` is the
    first expired instant (restore), so a window is half-open
    ``[start, expires_at)``.  For a multi-holder overlay the effective text is
    the composition of **live** holders only, so an expired or removed holder
    never supplies the reader's text while another purchase is still active.
    A temporary personality without a finite, valid ``expires_at`` is never
    active.
    """
    doc = _as_document(raw)
    if doc is None:
        return None
    if str(doc.get("status") or STATUS_ACTIVE) != STATUS_ACTIVE:
        return None
    if not bool(doc.get("enabled", True)):
        return None
    if isinstance(doc.get("holders"), (list, tuple)) and doc.get("holders"):
        holders = overlay_holders(doc, now=now)
        if not holders:
            return None
        derived = dict(doc)
        derived["holders"] = holders
        derived["core_text"] = _compose_texts(holders)
        expiries = [_finite_expiry(h.get("expires_at")) for h in holders]
        if any(value is None for value in expiries):
            return None
        derived["expires_at"] = max(expiries)
        return derived
    if not core_text_of(doc):
        return None
    # A stale/crafted overlay without a finite, positive expiry is invalid
    # state, never an eternal session; restore is a read-time fact.
    expires_at = _finite_expiry(doc.get("expires_at"))
    if expires_at is None:
        return None
    try:
        moment = _now() if now is None else float(now)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(moment) or moment >= expires_at:
        return None
    return doc


def personality_state(raw: Any, *, now: float | int | None = None) -> str:
    """Read-time state of an overlay document (no prompt text).

    Distinguishes real absence/invalid state from an expired/cleared term so
    readers and diagnostics never report an expired or unreadable paid session
    as successfully applied.  Never raises.
    """
    if raw is None:
        return "absent"
    doc = _as_document(raw)
    if doc is None:
        return "invalid"
    if str(doc.get("status") or STATUS_ACTIVE) != STATUS_ACTIVE:
        return "cleared"
    if not bool(doc.get("enabled", True)):
        return "disabled"
    try:
        moment = _now() if now is None else float(now)
    except (TypeError, ValueError, OverflowError):
        return "invalid"
    if not math.isfinite(moment):
        return "invalid"
    holders = doc.get("holders")
    if isinstance(holders, (list, tuple)) and holders:
        valid_holders = [dict(item) for item in holders
                         if isinstance(item, Mapping)
                         and core_text_of(item)]
        if not valid_holders:
            return "invalid"
        finite = []
        expired = False
        invalid = False
        for holder in valid_holders:
            expiry = _finite_expiry(holder.get("expires_at"))
            if expiry is None:
                invalid = True
                continue
            finite.append(expiry)
            if moment >= expiry:
                expired = True
        if not finite:
            return "invalid"
        if any(moment < expiry for expiry in finite):
            return "active"
        return "expired" if expired and not invalid else (
            "invalid" if invalid else "expired")
    expires_at = _finite_expiry(doc.get("expires_at"))
    if expires_at is None or not core_text_of(doc):
        return "invalid"
    return "active" if moment < expires_at else "expired"


def _holder_from_document(doc: Mapping) -> dict:
    return {
        "order_id": str(doc.get("order_id") or ""),
        "directive_id": str(doc.get("directive_id") or ""),
        "core_text": core_text_of(doc),
        "expires_at": doc.get("expires_at"),
        "revision": int(doc.get("revision") or 1),
        "target_user_id": doc.get("target_user_id"),
        "source": str(doc.get("source") or ""),
    }


def overlay_holders(raw: Any, *, now: float | int | None = None) -> list[dict]:
    """Normalized independent holders of one shared overlay document.

    A legacy single-holder document is synthesized into a one-element list, so
    old rows keep working. Expired holders are dropped; the remaining holders
    keep their own order/directive provenance and lifetime.
    """
    doc = _as_document(raw)
    if doc is None or str(doc.get("status") or STATUS_ACTIVE) != STATUS_ACTIVE:
        return []
    try:
        moment = _now() if now is None else float(now)
    except (TypeError, ValueError, OverflowError):
        return []
    if not math.isfinite(moment):
        return []
    raw_holders = doc.get("holders")
    if isinstance(raw_holders, (list, tuple)):
        holders = [dict(item) for item in raw_holders
                   if isinstance(item, Mapping) and core_text_of(item)]
    else:
        holder = _holder_from_document(doc)
        holders = [holder] if holder["core_text"] else []
    live: list[dict] = []
    for holder in holders:
        expiry = _finite_expiry(holder.get("expires_at"))
        if expiry is None or moment >= expiry:
            continue
        holder.setdefault("order_id", "")
        holder.setdefault("directive_id", "")
        holder.setdefault("revision", 1)
        holder.setdefault("target_user_id", None)
        holder.setdefault("source", "")
        live.append(holder)
    return live


def compose_overlay(holders: list[dict], *, now: float | int | None = None,
                    chat_id: int | None = None, source: str | None = None,
                    target_user_id: int | None = None) -> dict | None:
    """One document representing several independently owned holders.

    The first live holder is the representative text; the document expires
    only when the *last* holder does. Removing/expiring one holder therefore
    preserves the others' effect instead of tearing the overlay down.
    """
    live = [dict(h) for h in holders if core_text_of(h)]
    if not live:
        return None
    try:
        moment = _now() if now is None else float(now)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(moment):
        return None
    kept: list[dict] = []
    expires: list[float] = []
    for holder in live:
        expiry = _finite_expiry(holder.get("expires_at"))
        if expiry is None or expiry <= moment:
            continue
        holder["expires_at"] = expiry
        kept.append(holder)
        expires.append(expiry)
    if not kept:
        return None
    representative = kept[0]
    document = build_override(
        order_id=str(representative.get("order_id") or ""),
        directive_id=str(representative.get("directive_id") or ""),
        core_text=core_text_of(representative),
        expires_at=max(expires),
        revision=int(representative.get("revision") or 1),
        chat_id=chat_id)
    if source is not None:
        document["source"] = str(source)
    elif representative.get("source"):
        document["source"] = str(representative["source"])
    target = (target_user_id if target_user_id is not None
              else representative.get("target_user_id"))
    if target is not None:
        document["target_user_id"] = int(target)
    # The effective reader text is the composition of ALL live holders, not a
    # representative label; expiry remains the last holder's.
    document["core_text"] = _compose_texts(kept)
    document["expires_at"] = (max(expires) if expires else 0)
    document["holders"] = kept
    return document


def remove_overlay_holder(raw: Any, *, order_id: str = "",
                          directive_id: str = "",
                          now: float | int | None = None
                          ) -> tuple[dict | None, bool]:
    """Remove one order/directive holder; return ``(document_or_None, hit)``.

    ``hit`` is False when the caller does not own the overlay, so a stale
    session never clears a newer purchase.
    """
    holders = overlay_holders(raw, now=now)
    if not holders:
        return None, False
    kept: list[dict] = []
    hit = False
    for holder in holders:
        holder_order = str(holder.get("order_id") or "")
        holder_directive = str(holder.get("directive_id") or "")
        order_ok = (not order_id) or holder_order == str(order_id)
        directive_ok = (not directive_id) or not holder_directive \
            or holder_directive == str(directive_id)
        if order_ok and directive_ok:
            hit = True
            continue
        kept.append(holder)
    if not hit:
        return _as_document(raw), False
    if not kept:
        return None, True
    return compose_overlay(kept, now=now), True


def lineage_of(document: Mapping | None, *, chat_id: int | None = None
               ) -> dict:
    """Provenance of an overlay for the prompt manifest (no prompt text)."""
    doc = document if isinstance(document, Mapping) else {}
    default_chat = int(chat_id) if chat_id is not None else 0
    try:
        document_chat = int(doc.get("chat_id") or default_chat)
    except (TypeError, ValueError):
        document_chat = default_chat
    expires_at = _finite_expiry(doc.get("expires_at"))
    if expires_at is None:
        expires_at = 0.0
    try:
        revision = int(doc.get("revision") or 1)
    except (TypeError, ValueError):
        revision = 1
    return {
        "chat_id": document_chat,
        "order_id": str(doc.get("order_id") or ""),
        "directive_id": str(doc.get("directive_id") or ""),
        "expires_at": expires_at,
        "revision": revision,
        "source": str(doc.get("source") or SOURCE_TEMPORARY),
        "origin": str(doc.get("origin") or ORIGIN_SHOP_PURCHASE),
    }


def build_override(*, order_id: str, directive_id: str, core_text: str,
                   expires_at: float | int, revision: int = 1,
                   chat_id: int | None = None) -> dict:
    """Canonical overlay document written into ``chat_params.overrides``.

    A bought personality is always temporary, so ``expires_at`` is required
    and must be a finite, positive timestamp. There is no indefinite overlay
    form; ``None``, zero/negative, unparseable and ``NaN``/``±Infinity``
    values are rejected before anything reaches ``chat_params``.
    """
    expiry = _finite_expiry(expires_at)
    if expiry is None:
        raise ValueError(
            "personality override requires a finite positive expires_at")
    return {
        "status": STATUS_ACTIVE,
        "enabled": True,
        "source": SOURCE_TEMPORARY,
        "origin": ORIGIN_SHOP_PURCHASE,
        "order_id": str(order_id),
        "directive_id": str(directive_id or ""),
        "chat_id": int(chat_id) if chat_id is not None else None,
        "revision": max(1, int(revision or 1)),
        "core_text": str(core_text),
        "expires_at": expiry,
    }


__all__ = [
    "PERSONALITY_OVERRIDE_KEY",
    "PERSONALITY_USER_KEY_PREFIX",
    "personality_user_key",
    "STATUS_ACTIVE",
    "STATUS_CLEARED",
    "SOURCE_TEMPORARY",
    "ORIGIN_SHOP_PURCHASE",
    "active_personality",
    "personality_state",
    "build_override",
    "compose_overlay",
    "core_text_of",
    "overlay_holders",
    "remove_overlay_holder",
    "lineage_of",
]
