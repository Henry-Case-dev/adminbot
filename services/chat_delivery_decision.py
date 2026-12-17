"""Semantic delivery classification and pure/DB target resolution.

The L1 plan's delivery choice is semantic data, not a transport default.  This
module keeps the distinction lossless:

* ``explicit_chat``   - the model explicitly chose a plain chat message;
* ``explicit_reply``  - the model chose Telegram-reply with a concrete target;
* ``unresolved``      - delivery/target field is missing or invalid, or reply
                        was chosen without a target;
* ``not_applicable``  - non-text action (react/silent);
* ``legacy``          - no semantic L1 plan (L1 OFF / fallback) - explicitly
                        labelled legacy, never confused with a model choice.

Resolution never invents or replaces a target.  A missing target, a target
outside the trusted visible context, a deleted/unavailable/stale row or an
addressee/author contradiction yields ``effective_form="plain"`` with an
explicit reason (no binding).  A valid explicit reply keeps the chosen target.

No LLM call is made here, and the module is independent from the runtime
classes so it can be tested directly.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from config.settings import settings

logger = logging.getLogger(__name__)

# ── decision classes ────────────────────────────────────────────────────────
DEC_LEGACY = "legacy"
DEC_NOT_APPLICABLE = "not_applicable"
DEC_EXPLICIT_CHAT = "explicit_chat"
DEC_EXPLICIT_REPLY = "explicit_reply"
DEC_UNRESOLVED = "unresolved"

# ── effective forms (never collapse unresolved into intentional chat) ───────
FORM_REPLY = "reply"
FORM_CHAT = "chat"
FORM_PLAIN = "plain"
FORM_LEGACY = "legacy"

# ── statuses ────────────────────────────────────────────────────────────────
ST_RESOLVED = "resolved"
ST_UNRESOLVED = "unresolved"
ST_REJECTED = "rejected"
ST_LEGACY = "legacy"
ST_NOT_APPLICABLE = "not_applicable"

#: Reasons (also used for concise trace fields; no free text).
R_LEGACY_TRIGGER = "legacy_trigger_reply"
R_EXPLICIT_CHAT = "explicit_chat"
R_DELIVERY_UNRESOLVED = "delivery_missing_or_invalid"
R_DELIVERY_REPLY_NO_TARGET = "delivery_reply_missing_target"
R_TARGET_INVALID = "target_invalid"
R_TARGET_MISSING = "target_missing"
R_TARGET_NO_TG_ID = "target_no_tg_id"
R_TARGET_DELETED = "target_deleted"
R_TARGET_UNAVAILABLE = "target_unavailable"
R_TARGET_STALE = "target_stale"
R_TARGET_NOT_IN_CONTEXT = "target_not_in_context"
R_TARGET_ADDRESSEE_MISMATCH = "target_addressee_mismatch"

@dataclass(frozen=True)
class DeliveryClassification:
    decision: str
    source: str = ""
    delivery: str = ""
    target_message_id: int | None = None
    target_user_id: int | None = None
    reason: str = ""

    @property
    def semantic(self) -> bool:
        return self.source in ("llm", "repair")


@dataclass(frozen=True)
class ResolvedDelivery:
    """One immutable delivery decision for a turn (planner -> Writer -> send)."""

    decision: str
    source: str
    requested_delivery: str = ""
    requested_target_row_id: int | None = None
    requested_addressee_user_id: int | None = None
    status: str = ST_UNRESOLVED
    reason: str = ""
    effective_form: str = FORM_PLAIN
    target_row_id: int | None = None
    target_tg_id: int | None = None
    target_author_user_id: int | None = None
    semantic_addressee_user_id: int | None = None
    mismatch: str = ""

    @property
    def is_resolved_reply(self) -> bool:
        return (self.status == ST_RESOLVED and self.effective_form == FORM_REPLY
                and self.target_tg_id is not None)

    @property
    def is_explicit_chat(self) -> bool:
        return (self.status == ST_RESOLVED
                and self.effective_form == FORM_CHAT)

    @property
    def is_unresolved(self) -> bool:
        return self.status in (ST_UNRESOLVED, ST_REJECTED)

    @property
    def reply_to_tg_id(self) -> int | None:
        if self.effective_form == FORM_LEGACY:
            return self.target_tg_id
        return self.target_tg_id if self.is_resolved_reply else None

    def trace_fields(self) -> dict:
        """R17-safe fields for existing turn_trace (codes/ids only)."""
        return {
            "delivery_class": self.decision,
            "delivery_source": self.source,
            "requested_delivery": self.requested_delivery,
            "requested_target_row_id": self.requested_target_row_id,
            "semantic_addressee_user_id": self.semantic_addressee_user_id,
            "resolution_status": self.status,
            "resolution_reason": self.reason,
            "effective_form": self.effective_form,
            "effective_target_tg_id": self.target_tg_id,
            "delivery_mismatch": self.mismatch,
        }


def plan_delivery_is_semantic(plan) -> bool:
    """True only for a model-decided L1 plan (source llm|repair)."""
    try:
        return str(getattr(plan, "source", "") or "") in ("llm", "repair")
    except Exception:
        return False


def reply_binding_requested(plan) -> bool:
    """Legacy compatibility predicate: exact reply+delivery+target combo."""
    try:
        return (getattr(plan, "action", "") == "reply"
                and getattr(plan, "delivery", "") == "reply"
                and bool(getattr(plan, "target_message_id", None)))
    except Exception:
        return False


def _positive_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _semantic_addressee(plan) -> int | None:
    return _positive_int(getattr(plan, "target_user_id", None))


def classify_delivery(plan) -> DeliveryClassification:
    """Lossless classification of the model's delivery decision."""
    if plan is None:
        return DeliveryClassification(decision=DEC_LEGACY, source="")
    source = str(getattr(plan, "source", "") or "")
    if source not in ("llm", "repair"):
        return DeliveryClassification(decision=DEC_LEGACY, source=source)
    action = str(getattr(plan, "action", "") or "")
    if action != "reply":
        return DeliveryClassification(decision=DEC_NOT_APPLICABLE,
                                      source=source)
    delivery = str(getattr(plan, "delivery", "") or "")
    target = _positive_int(getattr(plan, "target_message_id", None))
    addressee = _semantic_addressee(plan)
    if delivery == "chat":
        return DeliveryClassification(
            decision=DEC_EXPLICIT_CHAT, source=source, delivery="chat",
            target_message_id=target, target_user_id=addressee,
            reason=R_EXPLICIT_CHAT)
    if delivery == "reply":
        if target is None:
            return DeliveryClassification(
                decision=DEC_UNRESOLVED, source=source, delivery="reply",
                target_message_id=None, target_user_id=addressee,
                reason=R_DELIVERY_REPLY_NO_TARGET)
        return DeliveryClassification(
            decision=DEC_EXPLICIT_REPLY, source=source, delivery="reply",
            target_message_id=target, target_user_id=addressee,
            reason="")
    return DeliveryClassification(
        decision=DEC_UNRESOLVED, source=source, delivery=delivery,
        target_message_id=target, target_user_id=addressee,
        reason=R_DELIVERY_UNRESOLVED)


def delivery_validation_error(plan) -> str:
    """Schema-level repair note for a plan that truly needs a machine field.

    Only an unresolved semantic text plan that names a concrete target or
    addressee (or chose reply without a target) is repaired through the
    existing L1 repair path.  An explicit valid chat/reply plan and a plain
    simple dialogue (no target/addressee) never trigger a second LLM call.
    """
    try:
        info = classify_delivery(plan)
    except Exception:
        return ""
    if info.decision == DEC_EXPLICIT_REPLY:
        return ""
    if info.decision == DEC_EXPLICIT_CHAT:
        return ""
    if info.decision != DEC_UNRESOLVED:
        return ""
    if info.delivery == "reply":
        return ("delivery=reply требует конкретный target_message_id из "
                "предоставленного контекста ([msg:N]); укажи цель или "
                "delivery=chat.")
    if info.target_message_id is not None or info.target_user_id is not None:
        return ("поле delivery отсутствует или невалидно: укажи "
                "\"chat\" (обычное сообщение) или \"reply\" с конкретным "
                "target_message_id.")
    # Simple text dialogue without target/addressee: no extra LLM call; the
    # resolver will honestly record unresolved -> effective plain.
    return ""


def semantic_repair_requested(plan) -> bool:
    return bool(delivery_validation_error(plan))


def _context_window_seconds() -> int:
    try:
        from services import hot_config as hot
        hours = float(hot.get("limits.summary_window_hours",
                              settings.SUMMARY_WINDOW_HOURS) or 0)
    except Exception:
        hours = float(getattr(settings, "SUMMARY_WINDOW_HOURS", 6.0) or 6.0)
    return max(3600, int(hours * 3600))


_DB_QUERY_UNAVAILABLE = object()
_ROW_MISSING = object()


async def _load_target_row(db, chat_id: int, row_id: int):
    if db is None:
        return _DB_QUERY_UNAVAILABLE
    inner = getattr(db, "db", None)
    if inner is None:
        return _DB_QUERY_UNAVAILABLE
    try:
        cursor = await inner.execute(
            "SELECT id, tg_message_id, user_id, author_name, timestamp, "
            "message_state, text, caption, media_type, reply_to_id "
            "FROM smart_messages WHERE id = ? AND chat_id = ?",
            (int(row_id), int(chat_id)))
        row = await cursor.fetchone()
    except Exception:
        logger.debug("[delivery] target row lookup failed | chat=%s",
                     chat_id, exc_info=True)
        return _DB_QUERY_UNAVAILABLE
    if row is None:
        return _ROW_MISSING
    if isinstance(row, dict):
        return row
    try:
        return dict(row)
    except Exception:
        return row


def _field(row, key, default=None):
    if row is None:
        return default
    if isinstance(row, dict):
        return row.get(key, default)
    try:
        return row[key]
    except Exception:
        return getattr(row, key, default)


def _target_ref_from_row(row, refs=None, row_id=None):
    """Return a small dict describing the canonical target row/ref."""
    if row is not None:
        rid = _positive_int(_field(row, "id"))
        tg = _positive_int(_field(row, "tg_message_id"))
        uid = _positive_int(_field(row, "user_id"))
        ts = _positive_int(_field(row, "timestamp"))
        state = str(_field(row, "message_state", "") or "").strip().lower()
        return {
            "row_id": rid, "tg_id": tg, "author_uid": uid, "timestamp": ts,
            "state": state,
        }
    if refs is not None and row_id is not None:
        ref = refs.ref_by_row_id(row_id)
        if ref is not None:
            return {
                "row_id": ref.row_id, "tg_id": ref.tg_message_id,
                "author_uid": ref.author_user_id,
                "timestamp": ref.timestamp,
                "state": str(ref.state or "").strip().lower(),
            }
    return None


def _stale_same_author_window_target(refs, *, target_ref: dict,
                                      target_row_id) -> bool:
    """A reply to a newer message by the same author must not jump back to an
    older window message from that author (live 2.58.363: user replied to the
    bot's answer, L1 picked the previous user message two steps back).

    This is structural: current author == target author, the target is not the
    current message or the direct reply-parent, and the current message itself
    replies to somebody else.  Explicit quoted-parent targets remain valid
    (the reply-parent anchor is not stale).
    """
    try:
        if refs is None or refs.current is None or target_ref is None:
            return False
        current = refs.current
        target_row = _positive_int(target_row_id)
        if target_row is not None and current.row_id == target_row:
            return False
        target_uid = _positive_int(target_ref.get("author_uid"))
        if (target_uid is None or current.author_user_id is None
                or target_uid != int(current.author_user_id)):
            return False
        rp = refs.reply_parent
        if rp is None:
            return False
        if rp.row_id is not None and target_row == rp.row_id:
            return False
        if (rp.tg_message_id is not None
                and _positive_int(target_ref.get("tg_id")) == rp.tg_message_id):
            return False
        if rp.author_user_id is not None \
                and rp.author_user_id == current.author_user_id:
            return False
        target_tg = _positive_int(target_ref.get("tg_id"))
        if (target_tg is not None and rp.tg_message_id is not None
                and target_tg < int(rp.tg_message_id)):
            return True
        target_ts = _positive_int(target_ref.get("timestamp")) or 0
        rp_ts = _positive_int(getattr(rp, "timestamp", None)) or 0
        if target_ts and rp_ts and target_ts < rp_ts:
            return True
        return False
    except Exception:
        return False


async def _validate_target(plan, refs, *, db, chat_id: int, now: int,
                           require_visible: bool,
                           semantic_addressee: int | None
                           ) -> tuple[dict | None, str]:
    target = _positive_int(getattr(plan, "target_message_id", None))
    if target is None:
        return None, R_TARGET_INVALID
    loaded = await _load_target_row(db, chat_id, target)
    if loaded is _ROW_MISSING:
        return None, R_TARGET_MISSING
    row = None if loaded is _DB_QUERY_UNAVAILABLE else loaded
    info = _target_ref_from_row(row, refs, row_id=target)
    if info is None:
        return None, R_TARGET_MISSING
    if info["state"] == "deleted":
        return None, R_TARGET_DELETED
    if info["state"] == "unavailable":
        return None, R_TARGET_UNAVAILABLE
    if info["tg_id"] is None:
        return None, R_TARGET_NO_TG_ID
    if require_visible:
        ref = refs.ref_by_row_id(target) if refs is not None else None
        if ref is None or not refs.is_allowed_target(ref):
            return None, R_TARGET_NOT_IN_CONTEXT
    is_anchor = False
    if refs is not None and refs.is_anchor(row_id=target):
        is_anchor = True
    ts = info.get("timestamp") or 0
    if (not is_anchor and ts > 0
            and int(now) - int(ts) > _context_window_seconds()):
        return None, R_TARGET_STALE
    if semantic_addressee is not None:
        author = info.get("author_uid")
        if author != int(semantic_addressee):
            return None, R_TARGET_ADDRESSEE_MISMATCH
    if _stale_same_author_window_target(refs, target_ref=info,
                                        target_row_id=target):
        return None, R_TARGET_STALE
    return info, ""


async def resolve_delivery(plan, refs, *, db, chat_id: int,
                           mode: str = "reply",
                           now: int | None = None,
                           require_visible: bool = True) -> ResolvedDelivery:
    """Resolve the semantic plan's delivery once (pure except one DB lookup).

    Never reassigns or invents a target.  A failed/absent target returns an
    explicit plain effective form and reason; legacy remains labelled legacy.
    """
    moment = int(now if now is not None else time.time())
    try:
        info = classify_delivery(plan)
    except Exception:
        info = DeliveryClassification(decision=DEC_LEGACY)

    if mode == "react":
        addressee = _semantic_addressee(plan) if plan is not None else None
        target, code = await _validate_target(
            plan, refs, db=db, chat_id=chat_id, now=moment,
            require_visible=require_visible,
            semantic_addressee=addressee)
        if target is None:
            return ResolvedDelivery(
                decision="react", source=str(getattr(plan, "source", "") or ""),
                requested_delivery="react",
                requested_target_row_id=_positive_int(
                    getattr(plan, "target_message_id", None)),
                requested_addressee_user_id=addressee,
                status=ST_REJECTED, reason=code,
                effective_form=FORM_PLAIN,
                semantic_addressee_user_id=addressee, mismatch=code)
        return ResolvedDelivery(
            decision="react", source=str(getattr(plan, "source", "") or ""),
            requested_delivery="react",
            requested_target_row_id=target["row_id"],
            requested_addressee_user_id=addressee,
            status=ST_RESOLVED, reason="l1_react",
            effective_form="react",
            target_row_id=target["row_id"],
            target_tg_id=target["tg_id"],
            target_author_user_id=target["author_uid"],
            semantic_addressee_user_id=addressee)

    if info.decision == DEC_NOT_APPLICABLE:
        return ResolvedDelivery(
            decision=info.decision, source=info.source,
            requested_delivery=info.delivery,
            requested_target_row_id=info.target_message_id,
            requested_addressee_user_id=info.target_user_id,
            status=ST_NOT_APPLICABLE, reason="not_text_action",
            effective_form=FORM_PLAIN,
            semantic_addressee_user_id=info.target_user_id)

    if info.decision == DEC_LEGACY:
        tg = None
        if mode == "reply" and refs is not None and refs.current is not None:
            tg = refs.current.tg_message_id
        return ResolvedDelivery(
            decision=DEC_LEGACY, source=info.source,
            status=ST_LEGACY,
            reason=(R_LEGACY_TRIGGER if tg is not None else "legacy_no_target"),
            effective_form=FORM_LEGACY, target_tg_id=tg,
            target_author_user_id=(refs.current.author_user_id
                                   if (refs is not None
                                       and refs.current is not None) else None))

    if info.decision == DEC_UNRESOLVED:
        return ResolvedDelivery(
            decision=info.decision, source=info.source,
            requested_delivery=info.delivery,
            requested_target_row_id=info.target_message_id,
            requested_addressee_user_id=info.target_user_id,
            status=ST_UNRESOLVED, reason=info.reason or R_DELIVERY_UNRESOLVED,
            effective_form=FORM_PLAIN,
            semantic_addressee_user_id=info.target_user_id,
            mismatch=(info.reason or R_DELIVERY_UNRESOLVED))

    if info.decision == DEC_EXPLICIT_CHAT:
        return ResolvedDelivery(
            decision=DEC_EXPLICIT_CHAT, source=info.source,
            requested_delivery="chat",
            requested_target_row_id=info.target_message_id,
            requested_addressee_user_id=info.target_user_id,
            status=ST_RESOLVED, reason=R_EXPLICIT_CHAT,
            effective_form=FORM_CHAT,
            semantic_addressee_user_id=info.target_user_id)

    # explicit_reply -> technical validation of the model-selected target
    target, code = await _validate_target(
        plan, refs, db=db, chat_id=chat_id, now=moment,
        require_visible=require_visible,
        semantic_addressee=info.target_user_id)
    if target is None:
        return ResolvedDelivery(
            decision=DEC_EXPLICIT_REPLY, source=info.source,
            requested_delivery="reply",
            requested_target_row_id=info.target_message_id,
            requested_addressee_user_id=info.target_user_id,
            status=ST_REJECTED, reason=code,
            effective_form=FORM_PLAIN,
            semantic_addressee_user_id=info.target_user_id,
            mismatch=code)
    return ResolvedDelivery(
        decision=DEC_EXPLICIT_REPLY, source=info.source,
        requested_delivery="reply",
        requested_target_row_id=info.target_message_id,
        requested_addressee_user_id=info.target_user_id,
        status=ST_RESOLVED, reason="",
        effective_form=FORM_REPLY,
        target_row_id=target["row_id"],
        target_tg_id=target["tg_id"],
        target_author_user_id=target["author_uid"],
        semantic_addressee_user_id=info.target_user_id)


async def validate_plan_target(db, chat_id: int, plan, *, mode: str = "reply",
                               refs=None, require_visible: bool = False,
                               now: int | None = None) -> tuple[int | None, str]:
    """Compatibility wrapper for initiative/legacy target validation.

    Returns ``(tg_message_id | None, reason_code)``.  For reply mode only a
    real semantic reply binding is validated; for react action/target.
    """
    try:
        if plan is None:
            return None, ""
        if mode == "reply":
            if not reply_binding_requested(plan):
                return None, ""
            if not plan_delivery_is_semantic(plan):
                return None, ""
            res = await resolve_delivery(
                plan, refs, db=db, chat_id=chat_id, mode="reply",
                require_visible=require_visible, now=now)
            if res.is_resolved_reply:
                return res.target_tg_id, ""
            return None, (res.reason or R_TARGET_UNAVAILABLE)
        if mode == "react":
            if str(getattr(plan, "action", "") or "") != "react":
                return None, ""
            res = await resolve_delivery(
                plan, refs, db=db, chat_id=chat_id, mode="react",
                require_visible=require_visible, now=now)
            if res.status == ST_RESOLVED and res.target_tg_id is not None:
                return res.target_tg_id, ""
            return None, res.reason or R_TARGET_UNAVAILABLE
        return None, R_TARGET_INVALID
    except Exception:
        logger.warning("[delivery] target validate failed | chat=%s",
                       chat_id, exc_info=True)
        return None, R_TARGET_UNAVAILABLE


__all__ = [
    "DEC_LEGACY", "DEC_NOT_APPLICABLE", "DEC_EXPLICIT_CHAT",
    "DEC_EXPLICIT_REPLY", "DEC_UNRESOLVED", "FORM_REPLY", "FORM_CHAT",
    "FORM_PLAIN", "FORM_LEGACY", "ST_RESOLVED", "ST_UNRESOLVED",
    "ST_REJECTED", "ST_LEGACY", "ST_NOT_APPLICABLE",
    "DeliveryClassification", "ResolvedDelivery", "classify_delivery",
    "delivery_validation_error", "semantic_repair_requested",
    "plan_delivery_is_semantic", "reply_binding_requested",
    "resolve_delivery", "validate_plan_target", "R_TARGET_INVALID",
    "R_TARGET_MISSING", "R_TARGET_NO_TG_ID", "R_TARGET_DELETED",
    "R_TARGET_UNAVAILABLE", "R_TARGET_STALE", "R_TARGET_NOT_IN_CONTEXT",
    "R_TARGET_ADDRESSEE_MISMATCH", "R_DELIVERY_UNRESOLVED",
    "R_DELIVERY_REPLY_NO_TARGET", "R_LEGACY_TRIGGER",
]
