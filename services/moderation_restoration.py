"""Generic audited restoration of an approved moderation order.

The production incident left an approved moderation vote failed and its order
cancelled because the target had left the chat, even though the approved
obligation remained valid.  This module provides one idempotent, generic
service/CLI path to resume such an existing order/vote obligation:

* validates the original persisted approval and its frozen target/quote/grant;
* preserves every previous failed/cancelled event and result as audit facts;
* reopens the same order/vote rows (no new order, vote, charge or ballots);
* reconciles the actual Telegram state: an already-applied restriction is
  recorded as an applied effect without calling Telegram again; otherwise the
  normal moderation executor applies it or creates a durable deferred duty;
* sends exactly one truthful clarification message through the existing
  Telegram/ledger seam.

No concrete order/user/chat ids are embedded here; callers provide them.
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

logger = logging.getLogger(__name__)

_ACTION_LABELS = {
    "ban": "бан",
    "mute": "мут",
    "kick": "исключение",
    "media_restrict": "ограничение медиа",
    "media_allow": "снятие ограничения медиа",
    "unmute": "снятие мута",
    "unban": "разбан",
    "delete_message": "удаление сообщения",
    "delete_new_messages": "удаление новых сообщений",
    "warn": "предупреждение",
}


@dataclass(frozen=True)
class RestorationResult:
    ok: bool
    reason: str
    vote_id: str = ""
    order_id: str = ""
    changed: bool = False
    applied: bool = False
    deferred: bool = False
    directive_id: str = ""
    clarification_sent: bool = False
    clarification_message_id: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": bool(self.ok), "reason": str(self.reason),
            "vote_id": self.vote_id, "order_id": self.order_id,
            "changed": bool(self.changed), "applied": bool(self.applied),
            "deferred": bool(self.deferred),
            "directive_id": self.directive_id,
            "clarification_sent": bool(self.clarification_sent),
            "clarification_message_id": self.clarification_message_id,
        }


def _int(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _now(value) -> int:
    return int(value if value is not None else time.time())


def _dt(now: int) -> datetime:
    return datetime.fromtimestamp(int(now), tz=timezone.utc)


def _clarification_text(capability: str, *, applied: bool) -> str:
    label = _ACTION_LABELS.get(str(capability or ""), "модерация")
    if applied:
        if capability == "ban":
            return ("Уточнение по голосованию: решение о бане принято. "
                    "Telegram показывает участника заблокированным; бот "
                    "сохраняет активную проверку ограничения.")
        return (f"Уточнение по голосованию: решение о действии "
                f"«{label}» принято; ограничение применено, бот сохраняет "
                "активную проверку.")
    if capability == "ban":
        return ("Уточнение по голосованию: решение о бане принято. "
                "Участник сейчас отсутствует, поэтому бан применится сразу "
                "после его возвращения.")
    return (f"Уточнение по голосованию: решение о действии «{label}» "
            "принято. Участник сейчас отсутствует, поэтому ограничение "
            "применится сразу после его возвращения.")


def _approved_finite_until(vote, result: Mapping[str, Any],
                           duration: int, fallback: int) -> int | None:
    """The original approved finite end, never a fresh restoration end."""
    def pick(mapping):
        if not isinstance(mapping, Mapping):
            return None
        for key in ("effect_until", "approved_until", "moderation_until",
                    "logical_end"):
            value = _int(mapping.get(key))
            if value is not None and value > 0:
                return value
        return None

    value = pick(result)
    if value is not None:
        return value
    baseline = getattr(vote, "baseline", None)
    value = pick(baseline)
    if value is not None:
        return value
    restoration = result.get("restoration")
    if isinstance(restoration, Mapping):
        value = pick(restoration.get("previous_result"))
        if value is not None:
            return value
    start = (_int(getattr(vote, "closes_at", None))
             or _int(getattr(vote, "created_at", None)) or int(fallback))
    return int(start) + int(duration)


def _restore_finite_window(vote, result: Mapping[str, Any],
                           approved_until: int, moment: int):
    """(plan, index, bounded window end) for the current approved window."""
    from services import moderation_interaction as interaction
    start = (_int(result.get("effect_applied_at"))
             or _int(getattr(vote, "closes_at", None))
             or _int(getattr(vote, "created_at", None)) or int(moment))
    if approved_until <= start:
        return None, None, None
    try:
        plan = interaction.plan_between(start, approved_until)
    except (TypeError, ValueError):
        return None, None, None
    for index, sub in enumerate(plan.sub_intervals):
        if int(sub.end) > int(moment):
            return plan, index, int(sub.end)
    return plan, None, None


def _restoration_correlation(vote_id: str) -> str:
    return f"shop-vote-restoration:{vote_id}"


async def _send_clarification(lifecycle, vote_id: str, text: str,
                              *, now: int) -> tuple[bool, int | None]:
    """Deliver one clarification through the existing Telegram+ledger seam."""
    store = lifecycle._store
    db = lifecycle._db
    bot = lifecycle._bot
    fresh = store.get(vote_id)
    if fresh is None:
        return False, None
    result = dict(fresh.result or {})
    marker = result.get("restoration_clarification")
    marker = dict(marker) if isinstance(marker, Mapping) else {}
    if str(marker.get("state") or "") == "sent":
        return True, _int(marker.get("message_id"))
    correlation = _restoration_correlation(vote_id)
    # Ledger proof survives a crash after send but before the row update.
    getter = getattr(db, "get_bot_output_by_correlation", None) \
        if db is not None else None
    if callable(getter):
        try:
            existing = await getter(int(fresh.chat_id), correlation)
        except Exception:      # noqa: BLE001
            existing = None
        if existing:
            message_id = _int(existing.get("tg_message_id"))
            marker.update({"state": "sent", "sent_at": int(now),
                           "message_id": message_id})
            result["restoration_clarification"] = marker
            store.transition(fresh.vote_id, expected=("executed",),
                             state="executed", result=result)
            return True, message_id
    token = uuid.uuid4().hex
    marker.update({"state": "sending", "token": token,
                   "claimed_at": int(now)})
    result["restoration_clarification"] = marker
    if not store.transition(fresh.vote_id, expected=("executed",),
                            state="executed", result=result):
        return False, None
    reply_to = None
    old_marker = result.get("public_result")
    if isinstance(old_marker, Mapping):
        reply_to = _int(old_marker.get("message_id"))
    kwargs: dict[str, Any] = {"chat_id": int(fresh.chat_id), "text": text}
    if reply_to is not None:
        kwargs["reply_to_message_id"] = reply_to
    try:
        try:
            message = await bot.send_message(**kwargs)
        except Exception:
            if reply_to is None:
                raise
            kwargs.pop("reply_to_message_id", None)
            message = await bot.send_message(**kwargs)
    except Exception as exc:      # noqa: BLE001 — retryable, no false success
        logger.warning("[moderation-restoration] clarification send failed | "
                       "vote=%s | error=%s", vote_id, exc.__class__.__name__)
        current = store.get(vote_id)
        if current is not None:
            payload = dict(current.result or {})
            current_marker = dict(payload.get("restoration_clarification") or {})
            current_marker.update({"state": "pending",
                                   "last_error": exc.__class__.__name__})
            current_marker.pop("token", None)
            payload["restoration_clarification"] = current_marker
            store.transition(fresh.vote_id, expected=("executed",),
                             state="executed", result=payload)
        return False, None
    message_id = _int(getattr(message, "message_id", None))
    current = store.get(vote_id) or fresh
    payload = dict(current.result or {})
    payload_marker = dict(payload.get("restoration_clarification") or {})
    payload_marker.update({"state": "sent", "sent_at": int(now),
                           "message_id": message_id})
    payload_marker.pop("token", None)
    payload_marker.pop("last_error", None)
    payload["restoration_clarification"] = payload_marker
    store.transition(vote_id, expected=("executed",), state="executed",
                     result=payload)
    store.record_event(vote_id, "restoration_clarification_sent",
                       actor="system",
                       detail=f"message={message_id or 0}")
    try:
        from services import bot_output_ledger as ledger
        if db is not None:
            await ledger.record_delivered_output(
                db, chat_id=int(fresh.chat_id), tg_message_id=message_id,
                text=text, output_kind="other",
                parent_message_ref=(f"tg:{int(fresh.message_id)}"
                                    if fresh.message_id else None),
                correlation_id=correlation,
                source_feature="moderation_restoration")
    except Exception:      # noqa: BLE001 — already durable in vote row
        logger.warning("[moderation-restoration] ledger write failed | "
                       "vote=%s", vote_id, exc_info=True)
    return True, message_id


def _validate_frozen(order, vote, intent) -> tuple[str, str]:
    if order is None:
        return "", "order_not_found"
    if vote is None:
        return "", "vote_not_found"
    if str(getattr(vote, "kind", "")) != "moderation":
        return "", "not_moderation_vote"
    quote = getattr(order, "quote", None)
    if quote is None or not isinstance(getattr(quote, "terms", None), Mapping):
        return "", "order_quote_missing"
    params = quote.terms.get("params")
    params = dict(params) if isinstance(params, Mapping) else {}
    capability = str(intent.get("capability") or params.get("capability") or "")
    if not capability:
        return "", "intent_missing"
    if str(params.get("capability") or capability) != capability:
        return "", "intent_quote_mismatch"
    target_user_id = _int(intent.get("target_user_id")) or _int(
        params.get("target_user_id"))
    if target_user_id is None:
        return "", "target_missing"
    if params.get("target_user_id") is not None \
            and _int(params.get("target_user_id")) != target_user_id:
        return "", "intent_quote_mismatch"
    if order.chat_id is not None and int(order.chat_id) != int(vote.chat_id):
        return "", "order_vote_chat_mismatch"
    if params.get("chat_id") is not None \
            and int(params.get("chat_id")) != int(vote.chat_id):
        return "", "intent_quote_mismatch"
    return capability, ""


async def restore_approved_moderation_order(
    lifecycle, order_id: str, *,
    actor_user_id: int | None = None,
    actor_source: str = "admin_restore",
    now: int | None = None,
    dry_run: bool = False,
    send_clarification: bool = True,
) -> RestorationResult:
    """Generic idempotent restoration entry point (see module docstring)."""
    from services import action_grants
    from services import moderation_deferred
    from services import moderation_interaction as interaction
    from services import obligation_model as obligations
    from services import shop_grants
    from services import shop_moderation_intent as moderation
    from services.shop_votes import (
        KIND_MODERATION, VOTE_CANCELLED, VOTE_EXECUTED, VOTE_EXECUTING,
        VOTE_FAILED,
    )

    del actor_user_id
    moment = _now(now)
    store = lifecycle._store
    orders = lifecycle._orders
    db = lifecycle._db
    bot = lifecycle._bot
    order = orders.store.get(str(order_id))
    if order is None:
        return RestorationResult(False, "order_not_found",
                                 order_id=str(order_id))
    votes = [item for item in store.list_for_order(str(order_id))
             if str(item.kind) == KIND_MODERATION]
    if not votes:
        return RestorationResult(False, "vote_not_found",
                                 order_id=str(order_id))
    vote = votes[-1]
    result = dict(vote.result or {})
    intent = dict(vote.intent or {}) if isinstance(vote.intent, Mapping) else {}
    capability, invalid = _validate_frozen(order, vote, intent)
    if invalid:
        return RestorationResult(False, invalid, vote_id=vote.vote_id,
                                 order_id=order.order_id)
    if str(result.get("approved")) not in ("True", "true") \
            and result.get("approved") is not True:
        # Only a proven positive moderation decision is restorable.
        return RestorationResult(False, "decision_not_approved",
                                 vote_id=vote.vote_id,
                                 order_id=order.order_id)
    yes, no = result.get("yes"), result.get("no")
    if isinstance(yes, int) and isinstance(no, int) and yes <= no:
        return RestorationResult(False, "decision_tally_inconsistent",
                                 vote_id=vote.vote_id,
                                 order_id=order.order_id)
    target_user_id = _int(intent.get("target_user_id")) or _int(
        (order.quote.terms.get("params") or {}).get("target_user_id"))
    indefinite = bool(intent.get("indefinite"))
    duration = _int(intent.get("duration_seconds"))
    if not indefinite and (duration is None or duration <= 0):
        return RestorationResult(False, "duration_required",
                                 vote_id=vote.vote_id,
                                 order_id=order.order_id)
    grant = await action_grants.get_grant(db, vote.grant_id)
    if grant is None or str(grant.order_id or "") != str(order.order_id) \
            or str(grant.kind) != action_grants.KIND_MODERATION:
        return RestorationResult(False, "grant_mismatch",
                                 vote_id=vote.vote_id,
                                 order_id=order.order_id)
    if str(grant.state) != action_grants.STATE_ACTIVE:
        # Only an active grant can be re-opened.  A true `consumed` grant is
        # rejected here, before any order/vote mutation, because the effect
        # authority would later deny it and leave the rows stuck EXECUTING.
        # Production active grants whose *usage* is consumed remain valid.
        return RestorationResult(False, "grant_inactive",
                                 vote_id=vote.vote_id,
                                 order_id=order.order_id)
    if capability not in tuple(grant.capabilities or ()) \
            and "shop_moderation_action" not in tuple(
                grant.capabilities or ()):
        # shop_moderation_action is the capability binding checked by the
        # effect authority; capability-mapped grants carry it.
        return RestorationResult(False, "grant_capability_mismatch",
                                 vote_id=vote.vote_id,
                                 order_id=order.order_id)
    if order.chat_id is None or int(order.chat_id) != int(vote.chat_id):
        return RestorationResult(False, "chat_mismatch",
                                 vote_id=vote.vote_id,
                                 order_id=order.order_id)
    if str(order.product_key.value if hasattr(order.product_key, "value")
           else order.product_key) != "moderation":
        return RestorationResult(False, "not_moderation_order",
                                 vote_id=vote.vote_id,
                                 order_id=order.order_id)

    idempotent_applied = (vote.state == VOTE_EXECUTED
                          and str(result.get("effect_state")) == "applied")
    idempotent_deferred = (vote.state == VOTE_EXECUTED
                           and str(result.get("effect_state")) == "deferred")
    if idempotent_applied or idempotent_deferred:
        if dry_run:
            return RestorationResult(
                True, "dry_run_ready", vote_id=vote.vote_id,
                order_id=order.order_id, changed=False,
                applied=idempotent_applied, deferred=idempotent_deferred,
                directive_id=str(result.get("deferred_directive_id") or ""))
        # Idempotent repeat still repairs an already-sent result message if a
        # prior edit was interrupted; the public-result seam is a no-op once
        # the marker already records the current presented effect state.
        try:
            editor = getattr(lifecycle, "_edit_public_result_if_sent", None)
            if callable(editor):
                await editor(vote)
        except Exception:      # noqa: BLE001 — clarification/status still run
            logger.warning("[moderation-restoration] public result reconcile "
                           "failed | vote=%s", vote.vote_id, exc_info=True)
        clarification_sent = False
        message_id = None
        if send_clarification:
            label = _clarification_text(capability,
                                        applied=idempotent_applied)
            clarification_sent, message_id = await _send_clarification(
                lifecycle, vote.vote_id, label, now=moment)
            if not clarification_sent:
                return RestorationResult(
                    False, "clarification_failed",
                    vote_id=vote.vote_id, order_id=order.order_id,
                    applied=idempotent_applied,
                    deferred=idempotent_deferred,
                    directive_id=str(result.get("deferred_directive_id") or ""))
        return RestorationResult(
            True, "already_restored", vote_id=vote.vote_id,
            order_id=order.order_id, changed=False,
            applied=idempotent_applied, deferred=idempotent_deferred,
            directive_id=str(result.get("deferred_directive_id") or ""),
            clarification_sent=clarification_sent,
            clarification_message_id=message_id)

    if vote.state not in (VOTE_FAILED, VOTE_CANCELLED, VOTE_EXECUTING) \
            or order.status.value not in ("cancelled", "failed", "executing"):
        return RestorationResult(
            False,
            f"state_not_restorable:{vote.state}:{order.status.value}",
            vote_id=vote.vote_id, order_id=order.order_id)
    if order.status.value not in ("cancelled", "failed", "executing"):
        return RestorationResult(False, "order_not_restorable",
                                 vote_id=vote.vote_id,
                                 order_id=order.order_id)

    approved_until = None
    if not indefinite:
        approved_until = _approved_finite_until(
            vote, result, int(duration or 0), fallback=moment)
        if approved_until is not None and int(approved_until) <= int(moment):
            # The originally approved finite term has already elapsed.  Do not
            # reopen/extend it and do not mutate the failed/cancelled rows.
            return RestorationResult(False, "term_expired",
                                     vote_id=vote.vote_id,
                                     order_id=order.order_id)
    finite_plan = None
    finite_index = None
    finite_window_end = None
    original_start = None
    if not indefinite:
        finite_plan, finite_index, finite_window_end = _restore_finite_window(
            vote, result, int(approved_until), moment)
        original_start = (_int(result.get("effect_applied_at"))
                          or _int(getattr(vote, "closes_at", None))
                          or _int(getattr(vote, "created_at", None))
                          or int(moment))
        if finite_window_end is None:
            return RestorationResult(False, "term_expired",
                                     vote_id=vote.vote_id,
                                     order_id=order.order_id)
    state = await moderation.read_moderation_state(
        bot, chat_id=int(vote.chat_id), user_id=int(target_user_id),
        db=db, now=moment)
    if state is None:
        return RestorationResult(False, "membership_unverified",
                                 vote_id=vote.vote_id,
                                 order_id=order.order_id)
    restore_fields = list(intent.get("restricted_fields") or ())
    if capability == moderation.CAP_MEDIA_RESTRICT and not restore_fields:
        restore_fields = list(
            moderation._intent_media_scope_fields(intent))
    already_applied = moderation_deferred._state_confirms(
        state, capability=capability, indefinite=indefinite,
        until_ts=(None if indefinite else finite_window_end), now=moment,
        restricted_fields=restore_fields)
    if dry_run:
        return RestorationResult(
            True, "dry_run_ready", vote_id=vote.vote_id,
            order_id=order.order_id, changed=False,
            applied=bool(already_applied),
            deferred=not bool(already_applied))

    # Preserve prior audit in the order event stream and vote events, then
    # reopen the same rows for the approved action.
    previous_vote_state = vote.state
    previous_failure = str(vote.failure_reason or "")
    restoration_meta = {
        "previous_vote_state": previous_vote_state,
        "previous_failure_reason": previous_failure,
        "previous_order_status": order.status.value,
        "previous_result": dict(vote.result or {}),
        "source": str(actor_source or "admin_restore"),
        "started_at": int(moment),
    }
    if order.status.value in ("cancelled", "failed"):
        try:
            restored_order = orders.restore_for_execution(
                order.order_id, expected_version=order.version,
                idempotency_key=(
                    f"moderation-restore:{order.order_id}:{vote.vote_id}"),
                reason="approved_moderation_restoration",
                now=_dt(moment))
        except Exception as exc:      # noqa: BLE001 — conflict = no mutation
            return RestorationResult(
                False, f"order_restore_failed:{exc.__class__.__name__}",
                vote_id=vote.vote_id, order_id=order.order_id)
        order = restored_order
    result = dict(vote.result or {})
    result["restoration"] = restoration_meta
    if vote.state in (VOTE_FAILED, VOTE_CANCELLED):
        if not store.transition(
                vote.vote_id, expected=(vote.state,),
                state=VOTE_EXECUTING, result=result, failure_reason=""):
            return RestorationResult(False, "vote_restore_conflict",
                                     vote_id=vote.vote_id,
                                     order_id=order.order_id)
        store.record_event(vote.vote_id, "restoration_started",
                           actor="system",
                           detail=f"from={previous_vote_state};"
                                  f"reason={previous_failure or '-'}")
    else:
        # Crashed mid-restoration: persist the restoration metadata.
        store.transition(vote.vote_id, expected=(VOTE_EXECUTING,),
                         state=VOTE_EXECUTING, result=result)
    fresh_vote = store.get(vote.vote_id) or vote
    restored_result = dict(fresh_vote.result or {})

    authority = await lifecycle._moderation_authority(fresh_vote, order)
    if authority is None:
        return RestorationResult(False, "moderation_authority_unavailable",
                                 vote_id=vote.vote_id,
                                 order_id=order.order_id, changed=True)
    validated = moderation.validate_frozen_intent(intent)
    exec_intent = dict(intent)
    exec_intent["capability"] = validated.capability
    exec_intent["target_user_id"] = validated.target_user_id
    exec_intent["indefinite"] = bool(validated.indefinite)
    if validated.duration_seconds is not None:
        exec_intent["duration_seconds"] = int(validated.duration_seconds)
    effect_until = None if validated.indefinite else finite_window_end

    guard_directive_id = ""
    if already_applied:
        ref = f"reconciled:{capability}:{target_user_id}"
        restore_key = obligations.effect_key(
            f"restoration:{vote.vote_id}:moderation", -1, -1)
        resource_capability = interaction.REVERSE_ACTIONS.get(
            capability, capability)
        resource_key = interaction.resource_key(
            int(vote.chat_id), int(target_user_id), resource_capability)
        try:
            await moderation._record_pending(
                db, effect_key=restore_key, authority=authority,
                intent=exec_intent, resource_key=resource_key,
                expected_until=effect_until, now=moment)
            existing = await moderation._read_effect(db, restore_key)
            if str((existing or {}).get("state") or "") != "applied":
                await moderation._settle_effect(
                    db, restore_key, obligations.EFFECT_APPLIED, ref=ref,
                    until=effect_until, now=moment)
            await moderation.settle_moderation_resource(
                db, chat_id=int(vote.chat_id), user_id=int(target_user_id),
                capability=resource_capability, effect_key=restore_key,
                indefinite=validated.indefinite, now=moment)
            guard_directive_id = ""
            if capability in moderation.ABSENCE_DEFERRABLE_CAPABILITIES:
                # Keep a durable join guard even when Telegram currently shows
                # the restriction as applied: an absent/former member ban may
                # turn out to be only a transient kick when the user returns.
                guard_directive_id, guard_fail = (
                    await moderation_deferred.create_deferred_directive(
                        db, authority=authority, order_id=str(vote.order_id),
                        vote_id=str(vote.vote_id), chat_id=int(vote.chat_id),
                        owner_user_id=int(vote.buyer_user_id),
                        execution_intent=exec_intent,
                        until_ts=(None if validated.indefinite else approved_until),
                        reason="reconciled_applied_guard", now=moment,
                        logical_start=(None if validated.indefinite
                                       else original_start)))
                if not guard_directive_id:
                    raise RuntimeError(
                        guard_fail or "deferred_guard_create_failed")
                if (not validated.indefinite
                        and finite_plan is not None
                        and finite_index is not None
                        and finite_plan.has_remaining(finite_index)):
                    scheduled, schedule_reason = (
                        await moderation.schedule_renewal_directive(
                            db, authority=authority, plan=finite_plan,
                            sub_index=finite_index + 1, now=moment))
                    if not scheduled:
                        return RestorationResult(
                            False,
                            f"renewal_chain_failed:{schedule_reason}",
                            vote_id=vote.vote_id, order_id=order.order_id,
                            changed=True, applied=True)
            elif validated.indefinite:
                await moderation._ensure_indefinite_obligation(
                    db, authority=authority, intent=exec_intent,
                    now=moment)
        except Exception as exc:      # noqa: BLE001 — fail honestly
            logger.warning("[moderation-restoration] applied record failed | "
                           "vote=%s", vote.vote_id, exc_info=True)
            return RestorationResult(
                False, f"effect_record_failed:{exc.__class__.__name__}",
                vote_id=vote.vote_id, order_id=order.order_id, changed=True)
        outcome = moderation.ExecutionOutcome(
            True, ref=ref, effect_state="applied",
            expected_until=effect_until)
        ok = await lifecycle._finish_moderation(
            fresh_vote, restored_result, outcome, exec_intent,
            (None if validated.indefinite else approved_until), moment,
            schedule_renewal=False)
        if not ok:
            return RestorationResult(
                False, "finish_restoration_failed",
                vote_id=vote.vote_id, order_id=order.order_id, changed=True)
        clarification_sent = False
        message_id = None
        if send_clarification:
            clarification_sent, message_id = await _send_clarification(
                lifecycle, vote.vote_id,
                _clarification_text(capability, applied=True), now=moment)
            if not clarification_sent:
                return RestorationResult(
                    False, "clarification_failed",
                    vote_id=vote.vote_id, order_id=order.order_id,
                    changed=True, applied=True)
        return RestorationResult(
            True, "restored_applied", vote_id=vote.vote_id,
            order_id=order.order_id, changed=True, applied=True,
            directive_id=str(guard_directive_id or ""),
            clarification_sent=clarification_sent,
            clarification_message_id=message_id)

    # Not yet applied: use the standard executor; it attempts Telegram and
    # falls back to the durable deferred obligation on absence/refusal.
    try:
        applied_now = await lifecycle._apply_moderation(
            fresh_vote, restored_result, moment,
            until_override=(None if validated.indefinite
                            else finite_window_end))
    except Exception as exc:      # noqa: BLE001 — report actual failure
        logger.warning("[moderation-restoration] execution failed | vote=%s",
                       vote.vote_id, exc_info=True)
        return RestorationResult(
            False, f"execution_failed:{exc.__class__.__name__}",
            vote_id=vote.vote_id, order_id=order.order_id, changed=True)
    final_vote = store.get(vote.vote_id)
    if final_vote is None or not applied_now and final_vote.state != VOTE_EXECUTED:
        return RestorationResult(
            False,
            f"execution_not_completed:{getattr(final_vote, 'failure_reason', '')}",
            vote_id=vote.vote_id, order_id=order.order_id, changed=True)
    if (applied_now and not validated.indefinite
            and finite_plan is not None and finite_index is not None
            and finite_plan.has_remaining(finite_index)):
        try:
            scheduled, schedule_reason = (
                await moderation.schedule_renewal_directive(
                    db, authority=authority, plan=finite_plan,
                    sub_index=finite_index + 1, now=moment))
        except Exception as exc:      # noqa: BLE001 — first window is applied
            logger.warning("[moderation-restoration] renewal schedule failed | "
                           "vote=%s", vote.vote_id, exc_info=True)
            return RestorationResult(
                False, f"renewal_chain_failed:{exc.__class__.__name__}",
                vote_id=vote.vote_id, order_id=order.order_id,
                changed=True, applied=True)
        if not scheduled:
            return RestorationResult(
                False, f"renewal_chain_failed:{schedule_reason}",
                vote_id=vote.vote_id, order_id=order.order_id,
                changed=True, applied=True)
    final_result = dict(final_vote.result or {})
    effect_state = str(final_result.get("effect_state") or "")
    is_deferred = (effect_state == "deferred"
                   or str(final_vote.execution_ref or "").startswith("deferred:"))
    is_applied = effect_state == "applied"
    clarification_sent = False
    message_id = None
    if send_clarification:
        clarification_sent, message_id = await _send_clarification(
            lifecycle, vote.vote_id,
            _clarification_text(capability, applied=is_applied),
            now=moment)
        if not clarification_sent:
            return RestorationResult(
                False, "clarification_failed", vote_id=vote.vote_id,
                order_id=order.order_id, changed=True,
                applied=is_applied, deferred=is_deferred,
                directive_id=str(final_result.get("deferred_directive_id") or ""))
    return RestorationResult(
        True, "restored_deferred" if is_deferred else "restored_applied",
        vote_id=vote.vote_id, order_id=order.order_id, changed=True,
        applied=is_applied, deferred=is_deferred,
        directive_id=str(final_result.get("deferred_directive_id") or ""),
        clarification_sent=clarification_sent,
        clarification_message_id=message_id)


__all__ = ["RestorationResult", "restore_approved_moderation_order"]
