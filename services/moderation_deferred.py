"""Durable deferred moderation obligations for temporarily absent targets.

An approved ban / mute / media restriction keeps its meaning when the target
has voluntarily left the chat.  The executor first attempts the normal native
Telegram call (Telegram may accept it for a former member), verifies the real
state, and — only when Telegram cannot apply it yet or the state cannot be
confirmed — persists this durable obligation in the existing
``action_directives``/``obligation_effects`` execution machinery.  There is no
second scheduler: the existing directive runner executes the stored plan on a
``moderation_target_join`` event and the existing periodic shop-vote
reconciliation also checks active rows for a return that happened while the
bot was offline.
"""
from __future__ import annotations

import contextvars
import json
import logging
import time
from typing import Any, Mapping

from services import obligation_model as obligations

logger = logging.getLogger(__name__)

KIND = "moderation_deferred"
JOIN_EVENT = "moderation_target_join"


def _int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _now(now: float | int | None = None) -> int:
    return int(now if now is not None else time.time())


def _finite_window(targets: Mapping[str, Any], moment: int):
    """Return (plan, sub_index, window_end) for the active/future window.

    The chain starts at the original ``logical_start``; later recovery ticks
    must not recompute a shifted ``now + 366d`` window.  ``None`` means the
    term is malformed or fully elapsed.
    """
    from services import moderation_interaction as interaction
    logical_start = _int(targets.get("logical_start"))
    logical_end = _int(targets.get("logical_end"))
    if logical_start is None or logical_end is None \
            or logical_end <= logical_start:
        return None, None, None
    try:
        plan = interaction.plan_between(logical_start, logical_end)
    except (TypeError, ValueError):
        return None, None, None
    for index, sub in enumerate(plan.sub_intervals):
        if int(sub.end) > int(moment):
            return plan, index, int(sub.end)
    return plan, None, None


async def _renewal_owns_window(db, ctx, targets: Mapping[str, Any],
                               sub_index: int) -> bool:
    """True when an active renewal directive already owns this sub-window."""
    from services import managed_directives as directives
    scope_key = None
    chat_id = _int(getattr(ctx, "chat_id", None)) or _int(
        targets.get("chat_id"))
    if chat_id is not None:
        try:
            from services import action_grants as grants
            scope_key = grants.scope_key_for(int(chat_id))
        except Exception:      # noqa: BLE001 — fall back to all live rows
            scope_key = None
    try:
        active = await directives.list_directives(
            db, scope_key=scope_key, states=(directives.STATE_ACTIVE,),
            limit=None)
    except Exception:      # noqa: BLE001 — no proof = let the guard execute
        return False
    obligation = str(getattr(ctx, "obligation_id", "") or "")
    order_id = str(targets.get("order_id") or "")
    vote_id = str(targets.get("vote_id") or "")
    for directive in active or ():
        target = (directive.targets
                  if isinstance(directive.targets, Mapping) else {})
        if str(target.get("kind") or "") != "moderation_renewal":
            continue
        if _int(target.get("sub_index")) != int(sub_index):
            continue
        if obligation and str(getattr(directive, "obligation_id", "")
                             or "") == obligation:
            return True
        if order_id and str(getattr(directive, "order_id", "") or "") == order_id:
            return True
        if vote_id and str(target.get("vote_id") or "") == vote_id:
            return True
    return False


async def _has_active_renewal(db, ctx, targets: Mapping[str, Any]) -> bool:
    """True when any active renewal directive exists for this obligation."""
    from services import managed_directives as directives
    scope_key = None
    chat_id = _int(getattr(ctx, "chat_id", None)) or _int(
        targets.get("chat_id"))
    if chat_id is not None:
        try:
            from services import action_grants as grants
            scope_key = grants.scope_key_for(int(chat_id))
        except Exception:      # noqa: BLE001 — fall back to all live rows
            scope_key = None
    try:
        active = await directives.list_directives(
            db, scope_key=scope_key, states=(directives.STATE_ACTIVE,),
            limit=None)
    except Exception:      # noqa: BLE001
        return False
    obligation = str(getattr(ctx, "obligation_id", "") or "")
    order_id = str(targets.get("order_id") or "")
    vote_id = str(targets.get("vote_id") or "")
    for directive in active or ():
        target = (directive.targets
                  if isinstance(directive.targets, Mapping) else {})
        if str(target.get("kind") or "") != "moderation_renewal":
            continue
        if obligation and str(getattr(directive, "obligation_id", "")
                             or "") == obligation:
            return True
        if order_id and str(getattr(directive, "order_id", "") or "") == order_id:
            return True
        if vote_id and str(target.get("vote_id") or "") == vote_id:
            return True
    return False


def _deferrable(capability: str) -> bool:
    from services import moderation_interaction as interaction
    return str(capability or "") in interaction.ABSENCE_DEFERRABLE_ACTIONS


async def create_deferred_directive(
    db, *, authority, order_id: str, vote_id: str, chat_id: int,
    owner_user_id: int, execution_intent: Mapping[str, Any],
    until_ts: int | None, reason: str = "", now: int | None = None,
    logical_start: int | None = None, idempotency_key: str = "",
) -> tuple[str, str]:
    """Persist one authorized deferred moderation obligation.

    Returns ``(directive_id, failure_reason)``.  Creation goes through the
    existing ``managed_directives.create_directive`` store/grant/authority
    boundary; its idempotency key is vote/order scoped so a retry returns the
    same row instead of creating a duplicate duty.
    """
    from services import managed_directives as directives
    if db is None or authority is None:
        return "", "deferred_authority_unavailable"
    capability = str(
        execution_intent.get("capability")
        or getattr(authority, "target", {}).get("capability") or "")
    user_id = _int(execution_intent.get("target_user_id"))
    if _int(chat_id) is None or user_id is None or not capability \
            or not _deferrable(capability):
        return "", "deferred_scope_invalid"
    moment = _now(now)
    indefinite = bool(execution_intent.get("indefinite"))
    if until_ts is not None:
        try:
            until_value = int(until_ts)
        except (TypeError, ValueError):
            return "", "deferred_scope_invalid"
        if until_value <= moment:
            return "", "term_expired"
    else:
        until_value = None
        if not indefinite:
            # A finite action without an end cannot be deferred safely.
            return "", "duration_required"
    targets = dict(getattr(authority, "target", None) or {})
    targets.update({
        "kind": KIND,
        "capability": capability,
        "target_user_id": int(user_id),
        "chat_id": int(chat_id),
        "order_id": str(order_id or ""),
        "vote_id": str(vote_id or ""),
        "grant_capability": str(
            getattr(authority, "capability", "") or "shop_moderation_action"),
        "basis": str(getattr(authority, "basis", "") or ""),
        "logical_start": int(logical_start or moment),
        "logical_end": (until_value if until_value is not None else None),
        "indefinite": bool(indefinite),
        "deferred_reason": str(reason or "target_absent"),
        "match_media": str(execution_intent.get("match_media") or ""),
        "restricted_fields": [
            str(name) for name in
            (execution_intent.get("restricted_fields") or ())],
        "preserved_permissions": {
            str(key): bool(value)
            for key, value in (
                execution_intent.get("preserved_permissions") or {}).items()
            if isinstance(value, bool)},
    })
    if bool(execution_intent.get("refresh_preserved_on_apply")):
        # A media restriction deferred behind a full mute captured no truthful
        # media baseline at purchase time (the mute had all media false).
        # The first real application refreshes the snapshot from the live
        # post-mute state; this is never set for a normal immediate effect.
        targets["refresh_preserved_on_apply"] = True
    trigger = {
        "kind": directives.TRIGGER_EVENT,
        "event": JOIN_EVENT,
        "chat_id": int(chat_id),
        "user_id": int(user_id),
    }
    key = str(idempotency_key or "").strip() or (
        f"moderation-deferred:{vote_id}" if vote_id
        else f"moderation-deferred:{order_id}:{capability}:{user_id}")
    try:
        result = await directives.create_directive(
            db, owner_user_id=int(owner_user_id), chat_id=int(chat_id),
            steps=[{"action": "moderation"}], trigger=trigger,
            grant_id=str(getattr(authority, "grant_id", "") or ""),
            grant_generation=int(
                getattr(authority, "grant_generation", 0) or 0),
            source_kind=directives.SOURCE_SHOP_ORDER,
            order_id=str(order_id or "") or None,
            source_text="",
            targets=targets,
            starts_at=moment,
            expires_at=until_value,
            idempotency_key=key,
            obligation_id=(str(getattr(authority, "obligation_id", "") or "")
                           or None),
            indefinite=bool(indefinite),
            now=moment)
    except Exception:      # noqa: BLE001 — durable failure = no false success
        logger.warning("[moderation-deferred] create failed | vote=%s | "
                       "order=%s", vote_id, order_id, exc_info=True)
        return "", "deferred_store_unavailable"
    if not result.ok or result.directive is None:
        if (result.directive is not None
                and str(result.reason_code or "")
                == getattr(directives, "REASON_DIRECTIVE_IDEMPOTENCY_CONFLICT",
                           "")):
            existing_targets = (result.directive.targets
                                if isinstance(result.directive.targets,
                                              Mapping) else {})
            if (str(existing_targets.get("kind") or "") == KIND
                    and str(existing_targets.get("order_id") or "")
                    == str(order_id or "")
                    and _int(existing_targets.get("target_user_id"))
                    == int(user_id)
                    and str(existing_targets.get("capability") or "")
                    == capability):
                # The same vote/order already owns this durable obligation
                # (crash/retry): reuse it, never create a parallel duty.
                return str(result.directive.directive_id), ""
            return "", "deferred_idempotency_conflict"
        return "", str(result.reason_code or "deferred_create_failed")
    return str(result.directive.directive_id), ""


def _state_confirms(
    state, *, capability: str, indefinite: bool, until_ts: int | None,
    now: int, restricted_fields: list[str] | None = None,
) -> bool:
    """True only when Telegram proves the exact approved restriction.

    For a finite term the native ``until_date`` must equal the expected
    platform-bounded end; a bare "restricted/kicked" or HTTP 200 is not proof.
    An indefinite ban requires the actual ChatMemberBanned/kicked status with
    no finite until_date.
    """
    if state is None:
        return False
    capability = str(capability or "")
    expected = _int(until_ts)
    if capability == "ban":
        if not state.banned or str(
                getattr(state, "member_status", "") or "") not in (
                    "kicked", "banned"):
            return False
        if indefinite:
            return bool(state.ban_indefinite) and not int(
                state.ban_until or 0)
        if state.ban_indefinite:
            return False
        if expected is not None:
            return int(state.ban_until or 0) == int(expected)
        return int(state.ban_until or 0) > int(now)
    if capability == "mute":
        if not state.muted:
            return False
        if indefinite:
            return bool(state.mute_indefinite)
        if state.mute_indefinite:
            return False
        if expected is not None:
            return int(state.mute_until or 0) == int(expected)
        return int(state.mute_until or 0) > int(now)
    if capability == "media_restrict":
        if state.muted or state.banned or not state.restricted:
            return False
        permissions = dict(state.send_permissions or {})
        from services import moderation_interaction as interaction
        fields = [str(name) for name in (restricted_fields or ())
                  if str(name) in interaction.MEDIA_SEND_PERMISSION_FIELDS]
        if not fields:
            fields = list(interaction.MEDIA_SEND_PERMISSION_FIELDS)
        if not all(permissions.get(name) is False for name in fields):
            return False
        if indefinite:
            return bool(state.restriction_indefinite)
        if state.restriction_indefinite:
            return False
        if expected is not None:
            return int(state.restriction_until or 0) == int(expected)
        return int(state.restriction_until or 0) > int(now)
    if capability == "delete_message":
        # Bot API has no read-back proof that a concrete message is gone; the
        # durable effect journal remains the only evidence for this action.
        return False
    return False


async def confirm_moderation_state(
    bot, db, *, chat_id: int, user_id: int, capability: str,
    indefinite: bool, until_ts: int | None, now: int,
    restricted_fields: list[str] | None = None,
) -> bool | None:
    """Read and strictly confirm one native restriction; None = unreadable."""
    from services import shop_moderation_intent as moderation
    state = await moderation.read_moderation_state(
        bot, chat_id=int(chat_id), user_id=int(user_id), db=db,
        now=int(now))
    if state is None:
        return None
    return _state_confirms(
        state, capability=capability, indefinite=bool(indefinite),
        until_ts=until_ts, now=int(now),
        restricted_fields=list(restricted_fields or ()))


_APPLIED_GUARD_REASONS = frozenset({
    "applied_guard", "applied_absent_guard", "reconciled_applied_guard",
    "legacy_join_guard", "periodic_occurrence_guard",
})


async def _authority_priority_on(chat_id: int) -> bool:
    try:
        from services import shop_config
        return await shop_config.admin_authority_priority(int(chat_id))
    except Exception:      # noqa: BLE001 — owner default ON
        return True


def _journal_connection(db):
    if db is None:
        return None
    conn = getattr(db, "db", None)
    if conn is None and hasattr(db, "execute"):
        conn = db
    return conn if hasattr(conn, "execute") else None


async def _directive_applied_effects(
        db, directive_id: str, targets: Mapping[str, Any]) -> list[dict]:
    """Applied moderation effects proven by the journal for this directive.

    A deferred wait/holdoff occurrence completes the runner step but does not
    apply the purchased restriction.  Generic ``delivery_confirmed`` step
    completion is therefore never treated as an applied effect; only the
    journal row recorded by a real application (keyed under this directive's
    deferred operation) proves the effect.
    """
    from services import moderation_interaction as interaction
    from services import obligation_effects as effects
    from services import obligation_model as obligations
    conn = _journal_connection(db)
    if conn is None or not directive_id:
        return []
    capability = str(targets.get("capability") or "")
    chat_id = _int(targets.get("chat_id"))
    user_id = _int(targets.get("target_user_id"))
    if chat_id is None or user_id is None or not capability:
        return []
    try:
        rows = await effects.list_effects(
            conn, resource_key=interaction.resource_key(
                int(chat_id), int(user_id), capability),
            effect_kind=capability,
            states=(obligations.EFFECT_APPLIED,))
    except Exception:      # noqa: BLE001 — no proof = not applied
        return []
    prefix = f"deferred:{str(directive_id)}:"
    return [dict(row) for row in rows or ()
            if str(row.get("logical_run_key") or "").startswith(prefix)]


async def _directive_step_applied_payload(
        db, directive_id: str, *, renewal: bool,
        capability: str = "") -> dict | None:
    """Parse one done step into a durable applied-proof payload.

    A deferred occurrence only counts when its explicit ``result.applied`` is
    true.  A renewal step is different: its executor marks the step done only
    after the approved window was actually applied (fresh call or idempotent
    already-applied replay); recovery may leave an empty result after the
    journal already proved the effect, which is still a durable proof.
    """
    conn = _journal_connection(db)
    if conn is None or not directive_id:
        return None
    try:
        cursor = await conn.execute(
            "SELECT result_json FROM action_directive_steps "
            "WHERE directive_id=? AND state='done' "
            "ORDER BY updated_at ASC", (str(directive_id),))
        rows = await cursor.fetchall()
    except Exception:      # noqa: BLE001 — old schema/no proof
        return None
    for row in rows or ():
        raw = row["result_json"] if hasattr(row, "keys") else row[0]
        try:
            payload = json.loads(raw or "{}")
        except (TypeError, ValueError):
            continue
        if not isinstance(payload, Mapping):
            continue
        if capability and str(payload.get("capability") or "") not in (
                "", str(capability)):
            continue
        if payload.get("deferred") is True \
                or payload.get("applied") is False \
                or payload.get("ok") is False:
            continue
        if renewal:
            return dict(payload)
        if payload.get("applied") is True:
            return dict(payload)
    return None


async def _directive_step_result_applied(db, directive_id: str) -> bool:
    """Explicit durable ``result.applied`` fact from this directive's steps."""
    return await _directive_step_applied_payload(
        db, directive_id, renewal=False) is not None


def _proof_window_until(targets: Mapping[str, Any],
                        sub_index: Any) -> int | None:
    index = _int(sub_index)
    if index is None:
        return None
    start = _int(targets.get("logical_start"))
    end = _int(targets.get("logical_end"))
    if start is None or end is None or end <= start:
        return None
    try:
        from services import moderation_interaction as interaction
        plan = interaction.plan_between(start, end)
        return int(plan.sub(index).end)
    except Exception:      # noqa: BLE001 — no derivable window proof
        return None


async def _directive_applied_proof(
        db, directive_id: str, targets: Mapping[str, Any], *,
        renewal: bool) -> dict[str, Any] | None:
    """Durable applied proof for one directive (journal or applied step)."""
    rows = await _directive_applied_effects(db, directive_id, targets)
    if rows:
        row = rows[-1]
        ref = str(row.get("provider_receipt") or row.get("effect_key")
                  or "").strip()
        return {
            "ref": ref or f"deferred:{directive_id}",
            "until_ts": _int(row.get("expected_until")),
            "source": "journal",
            "directive_id": str(directive_id),
        }
    capability = str(targets.get("capability") or "")
    payload = await _directive_step_applied_payload(
        db, directive_id, renewal=renewal, capability=capability)
    if payload is None:
        return None
    ref = str(payload.get("ref") or payload.get("effect_ref")
              or "").strip() or f"directive:{directive_id}"
    until = _int(payload.get("effect_until"))
    if renewal and until is None:
        until = (_int(targets.get("logical_end"))
                 or _proof_window_until(targets, payload.get("sub_index")))
    return {
        "ref": ref,
        "until_ts": until,
        "source": "step",
        "directive_id": str(directive_id),
    }


def _same_moderation_chain(base_directive, base_targets: Mapping[str, Any],
                           candidate) -> bool:
    """True when a candidate directive belongs to the same renewal chain."""
    if candidate is None:
        return False
    base_id = str(getattr(base_directive, "directive_id", "") or "")
    if str(getattr(candidate, "directive_id", "") or "") == base_id:
        return False
    ct = (candidate.targets if isinstance(candidate.targets, Mapping)
          else {})
    if str(ct.get("kind") or "") != "moderation_renewal":
        return False
    if str(ct.get("capability") or "") != str(
            base_targets.get("capability") or ""):
        return False
    if _int(ct.get("target_user_id")) != _int(
            base_targets.get("target_user_id")):
        return False
    base_chat = _int(base_targets.get("chat_id")) or _int(
        getattr(base_directive, "chat_id", None))
    cand_chat = _int(ct.get("chat_id")) or _int(
        getattr(candidate, "chat_id", None))
    if base_chat is not None and cand_chat is not None \
            and base_chat != cand_chat:
        return False
    base_vote = str(base_targets.get("vote_id") or "").strip()
    cand_vote = str(ct.get("vote_id") or "").strip()
    if base_vote and cand_vote and base_vote != cand_vote:
        return False
    base_order = str(
        getattr(base_directive, "order_id", "")
        or base_targets.get("order_id") or "").strip()
    cand_order = str(
        getattr(candidate, "order_id", "")
        or ct.get("order_id") or "").strip()
    if base_order and cand_order and base_order != cand_order:
        return False
    base_obligation = str(
        getattr(base_directive, "obligation_id", "") or "").strip()
    cand_obligation = str(
        getattr(candidate, "obligation_id", "") or "").strip()
    if base_obligation and cand_obligation \
            and base_obligation != cand_obligation:
        return False
    return bool(
        (base_obligation and base_obligation == cand_obligation)
        or (base_vote and base_vote == cand_vote)
        or (base_order and base_order == cand_order))


async def _moderation_chain_candidates(db, directive) -> list:
    from services import managed_directives as directives
    targets = (directive.targets if isinstance(directive.targets, Mapping)
               else {})
    order_id = str(
        getattr(directive, "order_id", "") or targets.get("order_id")
        or "").strip()
    obligation_id = str(
        getattr(directive, "obligation_id", "") or "").strip()
    found: list = []
    seen = {str(getattr(directive, "directive_id", "") or "")}
    rows: list = []
    if obligation_id:
        try:
            rows.extend(await directives.list_by_obligation(
                db, obligation_id))
        except Exception:      # noqa: BLE001 — no chain proof on read fail
            pass
    if order_id:
        try:
            rows.extend(await directives.list_by_order(db, order_id))
        except Exception:      # noqa: BLE001 — no chain proof on read fail
            pass
    for item in rows:
        directive_id = str(getattr(item, "directive_id", "") or "")
        if not directive_id or directive_id in seen:
            continue
        seen.add(directive_id)
        found.append(item)
    return found


async def deferred_applied_proof(db, directive, *,
                                 targets: Mapping[str, Any] | None = None
                                 ) -> dict[str, Any] | None:
    """Durable proof that this deferred moderation obligation applied.

    Trusted over a later terminal directive state (cancellation/expiry/failure)
    and over a vote-result write that was lost after the external effect was
    journaled or its step completed.  Renewal directives share the obligation
    chain and carry their own applied-step proof.
    """
    if db is None or directive is None:
        return None
    directive_id = str(getattr(directive, "directive_id", "") or "")
    if not directive_id:
        return None
    base_targets = dict(
        targets if isinstance(targets, Mapping)
        else (getattr(directive, "targets", None) or {}))
    proof = await _directive_applied_proof(
        db, directive_id, base_targets, renewal=False)
    if proof is not None:
        return proof
    for candidate in await _moderation_chain_candidates(db, directive):
        if not _same_moderation_chain(
                directive, base_targets, candidate):
            continue
        candidate_targets = dict(
            candidate.targets if isinstance(candidate.targets, Mapping)
            else {})
        proof = await _directive_applied_proof(
            db, str(candidate.directive_id), candidate_targets,
            renewal=True)
        if proof is not None:
            return proof
    return None


async def _directive_preserved_snapshot(
        db, directive_id: str, targets: Mapping[str, Any]) -> dict:
    """Prior applied permission baseline for this directive, if journaled."""
    from services import shop_moderation_intent as moderation
    rows = await _directive_applied_effects(db, directive_id, targets)
    for row in reversed(rows):
        snapshot = moderation._effect_snapshot(row)
        if snapshot:
            return dict(snapshot)
    return {}


async def _directive_has_applied_effect(
        db, directive_id: str, targets: Mapping[str, Any]) -> bool:
    if await _directive_applied_effects(db, directive_id, targets):
        return True
    return await _directive_step_result_applied(db, directive_id)


async def _obligation_was_applied(db, directive,
                                  targets: Mapping[str, Any]) -> bool:
    """Whether this active row proves a previously applied restriction.

    Reconciliation under priority OFF accepts a mismatched live state for an
    already-applied obligation (manual admin change/technical loss) without
    restoring it.  A never-applied deferred duty (for example target absent
    or waiting behind a mute) still executes normally when it can apply; a
    deferred no-op step completion is not proof of an applied restriction.
    """
    if str(targets.get("kind") or "") in LEGACY_OBLIGATION_KINDS:
        return True
    if str(targets.get("deferred_reason") or "") in (
            _APPLIED_GUARD_REASONS):
        return True
    return await _directive_has_applied_effect(
        db, str(getattr(directive, "directive_id", "") or ""), targets)


async def _membership_absence_recorded(db, chat_id: int,
                                       user_id: int) -> bool:
    """True when the canonical membership row records absence/left.

    Used under priority OFF to preserve an obligation across a missed
    voluntary exit/return cycle: the live member state is present but the
    canonical directory still records the target as absent, so the mismatch
    is not treated as an administrator change.
    """
    getter = getattr(db, "get_tg_membership", None)
    if not callable(getter):
        return False
    try:
        row = await getter(int(chat_id), int(user_id))
    except Exception:      # noqa: BLE001 — unknown is not proof
        return False
    if not isinstance(row, Mapping):
        return False
    if row.get("is_member") is False:
        return True
    status = str(row.get("status") or "").strip().lower()
    return status in ("left", "kicked", "banned")


def _obligation_superseded(state, capability: str) -> bool:
    """True when a stronger independent restriction already covers this one.

    A full mute covers a media restriction; a ban covers mute/media.  Such a
    state is not a lift: the active obligation stays durable without a native
    call and is re-checked when the stronger restriction is removed.  This
    prevents restoring a narrower effect from silently lifting an independent
    administrator restriction.
    """
    if state is None:
        return False
    capability = str(capability or "")
    banned = bool(getattr(state, "banned", False))
    muted = bool(getattr(state, "muted", False))
    if capability == "mute":
        return banned
    if capability == "media_restrict":
        return banned or muted
    return False


def _directive_needs_restore(state, targets: Mapping[str, Any], *,
                             moment: int) -> bool:
    """Does the live Telegram state fail an active authorized obligation?"""
    if state is None:
        return False
    from services import moderation_interaction as interaction
    capability = str(targets.get("capability") or "")
    if capability not in (
            interaction.ACTION_BAN, interaction.ACTION_MUTE,
            interaction.ACTION_MEDIA_RESTRICT):
        return False
    indefinite = bool(targets.get("indefinite"))
    restricted_fields = list(targets.get("restricted_fields") or ())
    until_ts = None
    if not indefinite:
        _plan, _index, window_end = _finite_window(targets, int(moment))
        if window_end is None:
            return False
        until_ts = int(window_end)
    if _state_confirms(
            state, capability=capability, indefinite=indefinite,
            until_ts=until_ts, now=int(moment),
            restricted_fields=restricted_fields):
        return False
    if _obligation_superseded(state, capability):
        return False
    present = bool(state.member or state.banned or state.muted
                   or state.restricted)
    if not present:
        # A missing ban is restored immediately even when Telegram reports
        # the target as left (a manual unban); narrower restrictions wait for
        # a real return or reconciliation.
        return capability == interaction.ACTION_BAN
    return True


async def _active_obligation_directives(db, *, chat_id: int,
                                        user_id: int) -> list[tuple[Any, dict]]:
    from services import managed_directives as directives
    try:
        active = await directives.list_directives(
            db, states=(directives.STATE_ACTIVE,), limit=None)
    except Exception:      # noqa: BLE001 — no proof = no directive action
        return []
    rows: list[tuple[Any, dict]] = []
    for directive in active or ():
        targets = (directive.targets
                   if isinstance(directive.targets, Mapping) else {})
        if str(targets.get("kind") or "") not in OBLIGATION_KINDS:
            continue
        if _int(targets.get("chat_id") or directive.chat_id) != int(chat_id):
            continue
        if _int(targets.get("target_user_id")) != int(user_id):
            continue
        rows.append((directive, dict(targets)))
    return rows


def _member_blocks_media_fields(member, fields: tuple[str, ...]) -> bool:
    if member is None:
        return False
    if _member_status(member) in ("kicked", "banned"):
        return True
    if _member_status(member) != "restricted":
        return False
    return all(_member_permission(member, name) is False for name in fields)


def _admin_change_conflicts_obligation(old_member, new_member,
                                        targets: Mapping[str, Any]) -> bool:
    """Did the external admin change the restriction this obligation owns?

    Adding an unrelated/extra restriction is not a conflict.  A lift, shortened
    (or otherwise changed) term, or partial media lift of an obligation-owned
    capability is a conflict; under priority OFF it accepts the admin's state
    and retires the obligation.
    """
    if old_member is None or new_member is None:
        return False
    from services import moderation_interaction as interaction
    capability = str(targets.get("capability") or "")
    if capability == interaction.ACTION_BAN:
        old_ban = _member_status(old_member) in ("kicked", "banned")
        new_ban = _member_status(new_member) in ("kicked", "banned")
        if not old_ban:
            return False
        if not new_ban:
            return True
        return _member_until_ts(old_member) != _member_until_ts(new_member)
    if capability == interaction.ACTION_MUTE:
        old_muted = _member_muted(old_member)
        new_muted = _member_muted(new_member)
        if not old_muted:
            return False
        if not new_muted:
            return True
        return _member_until_ts(old_member) != _member_until_ts(new_member)
    if capability == interaction.ACTION_MEDIA_RESTRICT:
        fields = tuple(
            str(name) for name in (targets.get("restricted_fields") or ())
            if str(name) in interaction.MEDIA_SEND_PERMISSION_FIELDS)
        if not fields:
            fields = tuple(interaction.MEDIA_SEND_PERMISSION_FIELDS)
        old_blocked = _member_blocks_media_fields(old_member, fields)
        new_blocked = _member_blocks_media_fields(new_member, fields)
        if not old_blocked:
            return False
        if not new_blocked:
            return True
        return _member_until_ts(old_member) != _member_until_ts(new_member)
    return False


async def _record_existing_applied(
    db, *, authority, intent: Mapping[str, Any], operation_key: str,
    resource_key: str, chat_id: int, user_id: int, capability: str,
    indefinite: bool, until_ts: int | None, ref: str, now: int,
    settle: bool = True,
) -> None:
    """Record a Telegram-proven applied effect in the existing journal."""
    from services import shop_moderation_intent as moderation
    key = obligations.effect_key(operation_key, -1, -1)
    existing = await moderation._read_effect(db, key)
    state = str((existing or {}).get("state") or "")
    if state not in (obligations.EFFECT_APPLIED,):
        desired = dict(intent)
        desired.update({
            "capability": capability,
            "target_user_id": int(user_id),
            "indefinite": bool(indefinite),
            "logical_end": until_ts,
            "contributions": [key],
        })
        if existing is None:
            await moderation._record_pending(
                db, effect_key=key, authority=authority, intent=desired,
                resource_key=resource_key,
                expected_until=until_ts, now=now)
        await moderation._settle_effect(
            db, key, obligations.EFFECT_APPLIED, ref=ref,
            until=until_ts, now=now)
    if settle:
        await moderation.settle_moderation_resource(
            db, chat_id=int(chat_id), user_id=int(user_id),
            capability=capability, effect_key=key,
            indefinite=bool(indefinite), now=now)


async def _mark_vote_deferred_applied(
    db, *, vote_id: str, ref: str, until_ts: int | None, now: int,
) -> None:
    """Update an already-executed deferred vote result to the real applied fact."""
    if not vote_id or db is None:
        return
    conn = getattr(db, "db", None) or db
    if not hasattr(conn, "execute"):
        return

    async def op(c):
        try:
            cursor = await c.execute(
                "SELECT result_json FROM shop_votes WHERE vote_id=?",
                (str(vote_id),))
            row = await cursor.fetchone()
        except Exception:
            return None
        if row is None:
            return None
        try:
            raw = row["result_json"] if hasattr(row, "keys") else row[0]
            payload = json.loads(raw or "{}")
        except Exception:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        payload["effect_state"] = "applied"
        payload["effect_ref"] = str(ref or "")
        payload["deferred_applied_at"] = int(now)
        if until_ts is not None:
            payload["effect_until"] = int(until_ts)
        try:
            await c.execute(
                "UPDATE shop_votes SET result_json=?, updated_at=? "
                "WHERE vote_id=?", (json.dumps(payload, ensure_ascii=False),
                                    int(now), str(vote_id)))
            detail = str(ref or "deferred")[:500]
            await c.execute(
                "INSERT INTO shop_vote_events "
                "(vote_id, at, actor, action, detail) "
                "SELECT ?,?,?,?,? WHERE NOT EXISTS ("
                " SELECT 1 FROM shop_vote_events WHERE vote_id=? "
                " AND action='deferred_applied' AND detail=?)",
                (str(vote_id), int(now), "system", "deferred_applied",
                 detail, str(vote_id), detail))
        except Exception:
            return None
        return True

    writer = getattr(db, "write_transaction", None)
    try:
        if callable(writer):
            await writer(op, op_name="moderation_deferred_applied")
        else:
            await op(conn)
            committer = getattr(conn, "commit", None)
            if callable(committer):
                result = committer()
                if hasattr(result, "__await__"):
                    await result
    except Exception:      # noqa: BLE001 — effect already proven/durable
        logger.warning("[moderation-deferred] vote result update failed | "
                       "vote=%s", vote_id, exc_info=True)


async def execute_deferred_step(step, ctx, *, db, bot, now_fn=None) -> dict:
    """Execute one active deferred obligation through the existing runner.

    The runner owns the directive lease, grant check/consumption and step
    journal.  This executor only performs the approved moderation effect and
    returns a typed outcome; it never calls an LLM and never invents success.
    """
    del step
    from services import effect_authority
    from services import managed_directives as directives
    from services import moderation_interaction as interaction
    from services import shop_moderation_intent as moderation

    targets = dict(ctx.targets or {})
    capability = str(targets.get("capability") or "")
    user_id = _int(targets.get("target_user_id"))
    chat_id = _int(ctx.chat_id) if ctx.chat_id is not None else _int(
        targets.get("chat_id"))
    indefinite = bool(targets.get("indefinite"))
    logical_end = _int(targets.get("logical_end"))
    if _int(ctx.expires_at) is not None:
        logical_end = _int(ctx.expires_at)
    moment = _int(ctx.now) or _now(now_fn() if now_fn is not None else None)
    if chat_id is None or user_id is None or not capability:
        return {"ok": False, "reason": "deferred_scope_invalid",
                "permanent_failure": True}
    plan_obj = None
    sub_index = 0
    expected_call_until = None
    if not indefinite:
        if logical_end is None:
            return {"ok": False, "reason": "duration_required",
                    "permanent_failure": True}
        if logical_end <= moment:
            return {"ok": True,
                    "result": {"deferred": False, "applied": False,
                               "complete": True, "finalize_directive": True,
                               "reason": "term_expired"}}
        window_targets = dict(targets)
        window_targets["logical_end"] = int(logical_end)
        plan_obj, sub_index, expected_call_until = _finite_window(
            window_targets, moment)
        if expected_call_until is None:
            return {"ok": True,
                    "result": {"deferred": False, "applied": False,
                               "complete": True, "finalize_directive": True,
                               "reason": "term_expired"}}
        if sub_index is not None and await _renewal_owns_window(
                db, ctx, targets, int(sub_index)):
            # The renewal directive owns this exact sub-window.  Do not issue
            # a second native call from the join guard; the existing runner
            # executes the renewal at its frozen start.
            return {"ok": True, "step_state": "skipped",
                    "result": {"deferred": True, "applied": False,
                               "capability": capability,
                               "reason": "renewal_owns_window"}}
    window_ref = (f"window:0:indefinite" if indefinite else
                  f"window:{int(sub_index or 0)}:{int(expected_call_until)}")
    restricted_fields = [
        str(name) for name in (targets.get("restricted_fields") or ())]
    authority_target = dict(targets)
    # The order row itself advances its version when the vote transitions to
    # delivered/executing; authority must name the current authoritative row
    # version, not the value frozen at obligation creation.
    order_id = str(targets.get("order_id") or "")
    if order_id:
        try:
            order_state = await effect_authority._load_order_state(db, order_id)
        except Exception:      # noqa: BLE001 — authority will deny if unknown
            order_state = None
        if order_state is not None and order_state.get("version") is not None:
            authority_target["order_version"] = int(order_state["version"])
    # Authority time check uses the remaining logical window while the
    # original grant parameters stay intact for exact binding verification.
    if not indefinite:
        # The authority check must see the remaining approved term, but the
        # actual native call is one bounded sub-window.  For a long term the
        # remaining term is larger than one window, which is correct.
        authority_target["renewal_remaining_seconds"] = max(
            0, int(logical_end) - moment)
        authority_target["logical_end"] = int(logical_end)
    authority_target["deferred_guard"] = True
    authority = effect_authority.AuthorityContext(
        obligation_id=str(ctx.obligation_id or ""),
        grant_id=str(ctx.grant_id or ""),
        grant_generation=int(ctx.grant_generation or 0),
        scope_key=str(ctx.scope_key or ""),
        capability=str(targets.get("grant_capability")
                       or "shop_moderation_action"),
        target=authority_target,
        operation_key=f"deferred:{ctx.directive_id}:{ctx.occurrence}",
        actor_user_id=ctx.owner_user_id,
        basis=str(targets.get("basis") or effect_authority.BASIS_VOTE))
    operation_key = authority.operation_key
    resource_key = interaction.resource_key(chat_id, user_id, capability)

    _fence = {"reason": ""}

    async def before_send():
        current = await directives.get_directive(db, ctx.directive_id)
        if (current is None or current.state != directives.STATE_ACTIVE
                or int(current.generation) != int(ctx.directive_generation)
                or int(current.revision) != int(ctx.directive_revision)):
            _fence["reason"] = "directive_fenced"
            return False
        # The target must still not be protected/changed at send time.
        facts = await moderation.verify_target(
            bot, chat_id=chat_id, user_id=user_id, needs_restrict=True,
            needs_delete=False,
            buyer_user_id=int(ctx.owner_user_id or 0),
            reverse=False, allow_banned=(capability == "ban"),
            capability=capability, allow_absent=True)
        if not facts.ok:
            _fence["reason"] = str(facts.reason or "target_unavailable")
            return False
        return True

    window_ref = (f"window:{int(sub_index or 0)}:"
                  f"{int(expected_call_until or 0)}")
    observed = await moderation.read_moderation_state(
        bot, chat_id=chat_id, user_id=user_id, db=db, now=moment)
    preserved = dict(targets.get("preserved_permissions") or {})
    if capability == moderation.CAP_MEDIA_RESTRICT:
        origin = await moderation.latest_resource_effect(
            db, resource_key=resource_key,
            effect_kind=moderation.CAP_MEDIA_RESTRICT)
        if (origin is not None
                and str(origin.get("state") or "") == "applied"
                and moderation.effect_matches_state(
                    origin, observed,
                    capability=moderation.CAP_MEDIA_RESTRICT, now=moment)):
            origin_snapshot = moderation._effect_snapshot(origin)
            if origin_snapshot:
                preserved = origin_snapshot
        elif bool(targets.get("refresh_preserved_on_apply")):
            prior_applied = await _directive_has_applied_effect(
                db, ctx.directive_id, targets)
            if prior_applied:
                # A previously applied deferred media restriction keeps its
                # journaled pre-restriction baseline; only the first real
                # application after the blocking mute refreshes it.
                prior_snapshot = await _directive_preserved_snapshot(
                    db, ctx.directive_id, targets)
                if prior_snapshot:
                    preserved = prior_snapshot
            else:
                # First real application after the blocking mute: the live
                # state is the truthful pre-restriction baseline (including
                # any admin restriction added meanwhile), not the muted
                # all-false snapshot.  A deferred no-op/holdoff step never
                # counts as an applied effect and cannot suppress this.
                observed_perms = dict(
                    getattr(observed, "send_permissions", {}) or {})
                if observed_perms and not bool(
                        getattr(observed, "muted", False)) \
                        and not bool(getattr(observed, "banned", False)):
                    preserved = observed_perms
    if _state_confirms(
            observed, capability=capability, indefinite=indefinite,
            until_ts=expected_call_until, now=moment,
            restricted_fields=restricted_fields):
        ref = f"deferred-existing:{capability}:{user_id}"
        await _record_existing_applied(
            db, authority=authority, intent={
                "capability": capability, "target_user_id": user_id,
                "indefinite": indefinite, "logical_end": logical_end,
                "preserved_permissions": dict(preserved),
            },
            operation_key=operation_key, resource_key=resource_key,
            chat_id=chat_id, user_id=user_id, capability=capability,
            indefinite=indefinite,
            until_ts=(None if indefinite else expected_call_until),
            ref=window_ref, now=moment, settle=False)
        if (not indefinite and plan_obj is not None
                and plan_obj.has_remaining(sub_index)
                and not await _has_active_renewal(db, ctx, targets)):
            try:
                await moderation.schedule_renewal_directive(
                    db, authority=authority, plan=plan_obj,
                    sub_index=int(sub_index) + 1, now=moment)
            except Exception:      # noqa: BLE001 — first window is proven
                logger.warning(
                    "[moderation-deferred] existing-window renewal schedule "
                    "failed | directive=%s", ctx.directive_id, exc_info=True)
        await _mark_vote_deferred_applied(
            db, vote_id=str(targets.get("vote_id") or ""), ref=window_ref,
            until_ts=(None if indefinite else expected_call_until), now=moment)
        return {"ok": True, "result": {
            "applied": True, "already_applied": True, "ref": ref,
            "capability": capability, "finalize_directive": False}}
    if _obligation_superseded(observed, capability):
        # A stronger independent restriction already covers this obligation;
        # do not overwrite it or fail the durable directive.  The obligation
        # will be re-checked when the stronger restriction is removed.
        return {"ok": True, "step_state": "skipped", "result": {
            "deferred": True, "applied": False, "capability": capability,
            "reason": "target_other_restriction"}}
    intent_payload = {
        "capability": capability,
        "target_user_id": user_id,
        "duration_seconds": (None if indefinite else max(
            0, int(logical_end) - moment)),
        "indefinite": indefinite,
        "logical_start": moment,
        "logical_end": None if indefinite else logical_end,
        "preserved_permissions": dict(preserved),
        "match_media": str(targets.get("match_media") or ""),
        "restricted_fields": list(restricted_fields),
        "resource_key": resource_key,
    }
    _confirm_token = _CONFIRM_CONTEXT.set({
        "moderation": moderation, "bot": bot, "db": db,
        "chat_id": chat_id, "user_id": user_id, "now": moment,
        "until_ts": expected_call_until,
    })
    try:
        outcome = await moderation.execute_capability(
            bot, chat_id=chat_id, intent=intent_payload,
            until_ts=(None if indefinite else expected_call_until),
            authority=authority, db=db, now=moment,
            consume_authority=False, journal=True,
            plan=plan_obj, sub_index=int(sub_index or 0),
            resource_key=resource_key,
            schedule_renewal=False, before_send=before_send,
            confirm_applied=_confirm_deferred_state,
        )
    finally:
        _CONFIRM_CONTEXT.reset(_confirm_token)
    if (not outcome.ok and outcome.reason == "moderation_runner_fenced"
            and _fence.get("reason")):
        fence_reason = str(_fence["reason"])
        transient_fence = fence_reason in (
            "bot_cannot_restrict", "bot_rights_unavailable",
            "bot_unavailable", "target_unavailable",
            "chat_unavailable")
        if transient_fence:
            # A temporary bot/participant permission or Telegram availability
            # state never destroys an authorized obligation; the directive
            # stays active for the next join/reconciliation attempt.
            return {"ok": False, "reason": fence_reason,
                    "step_state": "skipped",
                    "result": {"deferred": True, "applied": False,
                               "capability": capability,
                               "reason": fence_reason}}
        return {"ok": False, "reason": fence_reason,
                "permanent_failure": True,
                "result": {"deferred": False, "applied": False,
                           "capability": capability,
                           "reason": fence_reason}}
    # A proof from the actual Telegram state may resolve an ambiguous call.
    if not outcome.ok and outcome.reason in (
            "effect_outcome_unknown", "telegram_failed", "effect_failed"):
        reconciled = await moderation.reconcile_execution(
            bot, db, operation_key=operation_key, chat_id=chat_id,
            now=moment)
        if reconciled is not None:
            outcome = reconciled
    if outcome.ok:
        await _record_existing_applied(
            db, authority=authority, intent={
                "capability": capability, "target_user_id": user_id,
                "indefinite": indefinite, "logical_end": logical_end,
                "preserved_permissions": dict(preserved),
            },
            operation_key=operation_key, resource_key=resource_key,
            chat_id=chat_id, user_id=user_id, capability=capability,
            indefinite=indefinite,
            until_ts=(None if indefinite else expected_call_until),
            ref=window_ref, now=moment)
        # A longer finite term continues through the existing renewal runner.
        if (not indefinite and plan_obj is not None
                and plan_obj.has_remaining(sub_index)
                and not await _has_active_renewal(db, ctx, targets)):
            try:
                await moderation.schedule_renewal_directive(
                    db, authority=authority, plan=plan_obj,
                    sub_index=int(sub_index) + 1, now=moment)
            except Exception:      # noqa: BLE001 — first window applied
                logger.warning("[moderation-deferred] renewal schedule failed | "
                               "directive=%s", ctx.directive_id, exc_info=True)
        await _mark_vote_deferred_applied(
            db, vote_id=str(targets.get("vote_id") or ""),
            ref=window_ref,
            until_ts=(None if indefinite else expected_call_until), now=moment)
        return {"ok": True, "result": {
            "applied": True, "ref": str(outcome.ref or ""),
            "capability": capability, "finalize_directive": False}}
    if outcome.reason in ("target_absent_deferred", "target_not_member"):
        # API accepted nothing / target is absent / state did not prove it:
        # keep the duty active (absence is deferrable for these actions).
        return {"ok": True, "step_state": "skipped", "result": {
            "deferred": True, "applied": False, "capability": capability,
            "reason": outcome.reason or "target_absent_deferred"}}
    if outcome.reason == "target_other_restriction":
        # A stronger independent mute/ban covers this obligation right now;
        # keep it durable without overwriting that restriction.
        return {"ok": True, "step_state": "skipped", "result": {
            "deferred": True, "applied": False, "capability": capability,
            "reason": "target_other_restriction"}}
    if (outcome.reason == "telegram_retry_after"
            or getattr(outcome, "retry_after", None)):
        retry_after = _int(getattr(outcome, "retry_after", None))
        return {"ok": False,
                "reason": outcome.reason or "telegram_retry_after",
                "step_state": "skipped",
                "retry_at": (moment + max(1, retry_after)
                             if retry_after else None),
                "result": {"deferred": True, "applied": False,
                           "capability": capability,
                           "reason": outcome.reason or "telegram_retry_after"}}
    if outcome.reason in (
            "bot_cannot_restrict", "bot_rights_unavailable",
            "bot_unavailable", "chat_unavailable", "target_unavailable"):
        # Loss of the bot's own rights or a temporary Telegram/chat outage
        # must not destroy an authorized obligation or fight the revocation;
        # it stays durable for the next event/reconciliation attempt.
        return {"ok": True, "step_state": "skipped", "result": {
            "deferred": True, "applied": False, "capability": capability,
            "reason": outcome.reason}}
    if outcome.reason in ("effect_outcome_unknown", "telegram_failed"):
        # The call may have reached Telegram, but neither the response nor the
        # read-back proved the effect.  The active obligation stays durable;
        # reconciliation/next join re-checks the real state, never a blind
        # duplicate success.
        return {"ok": True, "step_state": "skipped", "result": {
            "deferred": True, "applied": False, "capability": capability,
            "reason": outcome.reason}}
    if outcome.reason == "moderation_resource_busy":
        return {"ok": True, "step_state": "skipped", "result": {
            "deferred": True, "applied": False, "capability": capability,
            "reason": "moderation_resource_busy"}}
    if outcome.reason in ("effect_already_applied",
                          "effect_authority_replayed"):
        # Idempotent replay of a proven applied episode: treat as completed
        # and fix the vote result so the continuation fact is also applied.
        ref = str(outcome.ref or window_ref)
        await _mark_vote_deferred_applied(
            db, vote_id=str(targets.get("vote_id") or ""), ref=ref,
            until_ts=(None if indefinite else expected_call_until),
            now=moment)
        return {"ok": True, "result": {
            "applied": True, "ref": str(outcome.ref or ""),
            "capability": capability, "finalize_directive": False}}
    permanent = bool(
        outcome.reason in (
            "target_protected", "target_own_bot", "target_self",
            "chat_unavailable", "chat_not_group", "chat_not_supergroup",
            "bot_cannot_restrict", "bot_cannot_delete", "bot_unavailable",
            "bot_rights_unavailable", "target_unavailable",
            "target_admin_immutable", "bot_cannot_edit_admin",
            "target_not_member", "target_banned",
            "moderation_authority_unavailable", "intent_invalid",
            "unsupported_capability", "duration_required", "duration_too_short",
            "term_expired", "term_too_short", "moderation_agreement_stale")
        or outcome.reason.startswith("effect_authority_"))
    return {"ok": False,
            "reason": outcome.reason or "deferred_execution_failed",
            "permanent_failure": permanent,
            "result": {"deferred": False, "applied": False,
                       "capability": capability,
                       "reason": outcome.reason or "deferred_execution_failed"}}


async def _confirm_deferred_state(*, intent: Mapping[str, Any], ref: str):
    """Confirm callback installed on execute_capability for deferred effects."""
    # Bound by closure in execute_deferred_step via a lightweight context
    # variable: the callback receives only intent/ref from execute_capability.
    context = _CONFIRM_CONTEXT.get()
    if context is None:
        return None
    moderation = context["moderation"]
    bot = context["bot"]
    db = context["db"]
    capability = str(intent.get("capability") or "")
    if capability not in ("ban", "mute", "media_restrict"):
        return True
    state = await moderation.read_moderation_state(
        bot, chat_id=int(context["chat_id"]),
        user_id=int(context["user_id"]), db=db, now=int(context["now"]))
    if state is None:
        return None
    return _state_confirms(
        state, capability=capability,
        indefinite=bool(intent.get("indefinite")),
        until_ts=context.get("until_ts"), now=int(context["now"]),
        restricted_fields=list(intent.get("restricted_fields") or ()))


_CONFIRM_CONTEXT: contextvars.ContextVar[dict[str, Any] | None] = (
    contextvars.ContextVar("moderation_deferred_confirm", default=None))


def _resolve_lifecycle(lifecycle=None):
    """Use the active ShopVoteLifecycle for the shared public-result seam."""
    if lifecycle is not None:
        return lifecycle
    try:
        # Existing runtime wiring: the same lifecycle used by handlers/panel/
        # restoration is registered in setup_shop_votes (production + sim).
        from handlers.shop_votes import get_shop_lifecycle
        return get_shop_lifecycle()
    except Exception:      # noqa: BLE001 — public-message sync is best effort
        return None


async def _reconcile_vote_public_result(
        lifecycle, *, vote_id: str, now: int) -> bool:
    """Edit the existing public result message to the current effect state.

    The lifecycle's ``_edit_public_result_if_sent`` seam is idempotent via
    ``public_result.presented_effect_state``: duplicate joins/reconcile ticks
    do not re-edit or add duplicate events, while a crash after marking the
    vote applied is repaired on the next join/reconcile.
    """
    del now
    if lifecycle is None or not vote_id:
        return False
    try:
        store = getattr(lifecycle, "_store", None)
        getter = getattr(store, "get", None)
        editor = getattr(lifecycle, "_edit_public_result_if_sent", None)
        if not callable(getter) or not callable(editor):
            return False
        vote = getter(str(vote_id))
        if vote is None:
            return False
        result = vote.result if isinstance(vote.result, Mapping) else {}
        if str(result.get("effect_state") or "") not in (
                "deferred", "applied"):
            return False
        return bool(await editor(vote))
    except Exception:      # noqa: BLE001 — deferred execution already durable
        logger.warning("[moderation-deferred] public result reconcile failed | "
                       "vote=%s", vote_id, exc_info=True)
        return False


async def mark_window_applied(db, *, vote_id: str, ref: str,
                              until_ts: int | None, now: int) -> None:
    """Idempotently record one applied window for a deferred/renewal chain."""
    await _mark_vote_deferred_applied(
        db, vote_id=vote_id, ref=ref, until_ts=until_ts, now=now)


LEGACY_OBLIGATION_KINDS = frozenset({
    "moderation_indefinite", "moderation_renewal",
})
OBLIGATION_KINDS = frozenset({KIND, *LEGACY_OBLIGATION_KINDS})


async def _note_membership_present(
    db, chat_id: int, user_id: int, state, now: int,
) -> None:
    """Refresh the canonical membership row when recovery proves return."""
    if db is None or state is None or not bool(getattr(state, "member", False)):
        return
    status = str(getattr(state, "member_status", "") or "member")
    if status not in ("member", "restricted", "administrator", "creator"):
        return
    try:
        existing = None
        getter = getattr(db, "get_tg_membership", None)
        if callable(getter):
            existing = await getter(int(chat_id), int(user_id))
        if isinstance(existing, Mapping) and int(
                existing.get("user_id") or user_id) == int(user_id):
            if str(existing.get("status") or "") == status and bool(
                    existing.get("is_member")):
                return
        upsert = getattr(db, "upsert_tg_membership", None)
        if callable(upsert):
            await upsert(
                int(chat_id), int(user_id), status=status, is_member=True,
                source="moderation_reconcile", confidence=0.95, now=int(now))
    except Exception:      # noqa: BLE001 — observation must not block recovery
        logger.debug("[moderation-deferred] membership refresh failed",
                     exc_info=True)


async def _ensure_legacy_guard(
    db, directive, *, now: int, active_guards: set[tuple[str, str, str]] | None = None,
) -> str:
    """Create a join guard for an active legacy indefinite/renewal directive.

    Older releases stored indefinite mute/media obligations as
    ``moderation_indefinite`` (an event that never fires) and long finite
    chains as ``moderation_renewal``.  A returning target must still be covered
    by one join-triggered durable guard; this reuses the same deferred
    obligation store and canonical authority identity.
    """
    from types import SimpleNamespace
    from services import managed_directives as directives
    from services import moderation_interaction as interaction
    targets = dict(directive.targets or {})
    kind = str(targets.get("kind") or "")
    if kind not in LEGACY_OBLIGATION_KINDS:
        return ""
    capability = str(targets.get("capability") or "")
    if capability not in interaction.ABSENCE_DEFERRABLE_ACTIONS:
        return ""
    chat_id = _int(targets.get("chat_id") or directive.chat_id)
    user_id = _int(targets.get("target_user_id"))
    if chat_id is None or user_id is None:
        return ""
    vote_id = str(targets.get("vote_id") or "")
    order_id = str(directive.order_id or targets.get("order_id") or "")
    if active_guards is not None:
        key = (str(chat_id), str(user_id), capability)
        if key in active_guards:
            return ""
    indefinite = kind == "moderation_indefinite" or bool(
        directive.indefinite or targets.get("indefinite"))
    logical_end = None if indefinite else _int(targets.get("logical_end"))
    if not indefinite and (logical_end is None or logical_end <= now):
        return ""
    authority = SimpleNamespace(
        target=targets,
        capability=str(targets.get("grant_capability")
                       or "shop_moderation_action"),
        basis=str(targets.get("basis") or ""),
        grant_id=str(directive.grant_id or ""),
        grant_generation=int(directive.grant_generation or 0),
        obligation_id=str(directive.obligation_id or ""),
        actor_user_id=int(directive.owner_user_id or 0),
    )
    intent = {
        "capability": capability,
        "target_user_id": int(user_id),
        "indefinite": bool(indefinite),
        "match_media": str(targets.get("match_media") or ""),
        "restricted_fields": [
            str(name) for name in (targets.get("restricted_fields") or ())],
        "preserved_permissions": dict(
            targets.get("preserved_permissions") or {}),
    }
    guard_id, _failure = await create_deferred_directive(
        db, authority=authority, order_id=order_id, vote_id=vote_id,
        chat_id=int(chat_id), owner_user_id=int(directive.owner_user_id),
        execution_intent=intent, until_ts=logical_end,
        reason="legacy_join_guard", now=now,
        logical_start=(None if indefinite
                       else _int(targets.get("logical_start")) or now),
        idempotency_key=(
            f"moderation-deferred:legacy:{directive.directive_id}"))
    if guard_id and kind == "moderation_indefinite":
        try:
            await directives.cancel_directive(
                db, directive.directive_id,
                expected_generation=directive.generation,
                actor_source="system", reason="migrated_join_guard",
                now=now)
        except Exception:      # noqa: BLE001 — guard exists; cleanup retries
            logger.warning("[moderation-deferred] legacy cancel failed | %s",
                           directive.directive_id, exc_info=True)
    return guard_id


async def ensure_guard_for_renewal(
    db, ctx, targets: Mapping[str, Any], *, now: int,
) -> str:
    """Persist a join guard for a renewal chain before an absent skip.

    Deployed hotfix builds created a guard only for ban/absent-target initial
    effects; legacy long-finite mute/media_restrict chains had only the
    renewal directive.  If such a renewal is skipped because the target is
    absent, its TRIGGER_AT occurrence completes; this guard preserves the
    remaining approved windows and executes them when the target returns.
    """
    from types import SimpleNamespace
    from services import action_grants as grants
    from services import managed_directives as directives
    from services import moderation_interaction as interaction
    chat_id = _int(getattr(ctx, "chat_id", None)) or _int(
        targets.get("chat_id"))
    user_id = _int(targets.get("target_user_id"))
    capability = str(targets.get("capability") or "")
    if chat_id is None or user_id is None \
            or capability not in interaction.ABSENCE_DEFERRABLE_ACTIONS:
        return ""
    scope_key = grants.scope_key_for(int(chat_id))
    try:
        active = await directives.list_directives(
            db, scope_key=scope_key, states=(directives.STATE_ACTIVE,),
            limit=None)
    except Exception:      # noqa: BLE001 — create still idempotent below
        active = ()
    for directive in active or ():
        other = (directive.targets
                 if isinstance(directive.targets, Mapping) else {})
        if str(other.get("kind") or "") != KIND:
            continue
        if _int(other.get("target_user_id")) != int(user_id):
            continue
        if str(other.get("capability") or "") != capability:
            continue
        if _int(other.get("chat_id") or directive.chat_id) != int(chat_id):
            continue
        expires = _int(directive.expires_at)
        if expires is not None and expires <= int(now):
            continue
        return str(directive.directive_id)
    synthetic = SimpleNamespace(
        directive_id=str(getattr(ctx, "directive_id", "") or "renewal"),
        owner_user_id=int(getattr(ctx, "owner_user_id", 0) or 0),
        chat_id=int(chat_id),
        grant_id=str(getattr(ctx, "grant_id", "") or ""),
        grant_generation=int(getattr(ctx, "grant_generation", 0) or 0),
        obligation_id=str(getattr(ctx, "obligation_id", "") or ""),
        order_id=str(getattr(ctx, "order_id", "") or ""),
        generation=int(getattr(ctx, "directive_generation", 0) or 0),
        revision=int(getattr(ctx, "directive_revision", 0) or 0),
        targets=dict(targets),
        indefinite=False,
    )
    return await _ensure_legacy_guard(
        db, synthetic, now=int(now), active_guards=set())


async def active_obligation_exists(
    db, *, chat_id: int, user_id: int, capability: str = "",
) -> bool:
    """True when an active shop obligation still owns this target/capability.

    Used by the reverse-action intake/assessment boundary: an absent target is
    still resolvable for unban/unmute/media_allow when and only when there is a
    real active obligation to cancel.
    """
    if db is None or chat_id is None or user_id is None:
        return False
    from services import managed_directives as directives
    try:
        active = await directives.list_directives(
            db, states=(directives.STATE_ACTIVE,), limit=None)
    except Exception:      # noqa: BLE001 — no proof = not eligible
        return False
    for directive in active or ():
        targets = (directive.targets
                   if isinstance(directive.targets, Mapping) else {})
        kind = str(targets.get("kind") or "")
        if kind not in OBLIGATION_KINDS and kind != "moderation_periodic":
            continue
        if _int(targets.get("chat_id") or directive.chat_id) != int(chat_id):
            continue
        if _int(targets.get("target_user_id")) != int(user_id):
            continue
        if capability and str(targets.get("capability") or "") \
                != str(capability):
            continue
        expires = _int(directive.expires_at)
        if expires is not None and expires <= _now():
            continue
        return True
    return False


async def reconcile_deferred_obligations(
    db, bot, *, now: int | None = None, limit: int | None = None,
    lifecycle=None, chat_id: int | None = None,
) -> list[str]:
    """Recover deferred obligations whose join happened while bot was down.

    Runs inside the existing shop-vote lifecycle recovery tick; it never
    creates a worker.  Active obligation state is durable in
    ``action_directives``.  A row whose target is absent stays active; a row
    whose target is present (or already matches the restriction) is scheduled
    on the same event path and executed immediately through the existing
    ``DirectiveRunner``.
    """
    from services import managed_directives as directives
    from services import obligation_model as obligations
    from services import shop_moderation_intent as moderation
    moment = _now(now)
    lifecycle = _resolve_lifecycle(lifecycle)
    try:
        active = await directives.list_directives(
            db, states=(directives.STATE_ACTIVE,), limit=None)
    except Exception:      # noqa: BLE001 — store unavailable = no-op tick
        return []
    rows = []
    for directive in active or ():
        targets = (directive.targets
                   if isinstance(directive.targets, Mapping) else {})
        if str(targets.get("kind") or "") not in OBLIGATION_KINDS:
            continue
        row_chat = _int(targets.get("chat_id") or directive.chat_id)
        if chat_id is not None and row_chat != int(chat_id):
            continue
        rows.append((directive, targets))
    if not rows:
        return []
    active_guards = {
        (str(targets.get("chat_id") or directive.chat_id),
         str(_int(targets.get("target_user_id"))),
         str(targets.get("capability") or ""))
        for directive, targets in rows
        if str(targets.get("kind") or "") == KIND}
    runner = None
    processed: list[str] = []
    selected = rows if limit is None else rows[:max(1, int(limit))]
    for directive, targets in selected:
        expires = _int(directive.expires_at)
        if expires is not None and expires <= moment:
            try:
                await directives.expire_directive(
                    db, directive.directive_id,
                    expected_generation=directive.generation,
                    actor_source="system", reason="expired", now=moment)
                processed.append(directive.directive_id)
            except Exception:      # noqa: BLE001
                logger.warning("[moderation-deferred] expiry failed | %s",
                               directive.directive_id, exc_info=True)
            continue
        next_due = _int(getattr(directive, "next_due_at", None))
        if next_due is not None and next_due > moment:
            # Provider rate-limit/retry scheduling: do not issue native calls
            # or new event occurrences before the recorded retry instant.
            continue
        kind = str(targets.get("kind") or "")
        chat_id = _int(targets.get("chat_id") or directive.chat_id)
        user_id = _int(targets.get("target_user_id"))
        capability = str(targets.get("capability") or "")
        if chat_id is None or user_id is None or not capability:
            continue
        state = await moderation.read_moderation_state(
            bot, chat_id=chat_id, user_id=user_id, db=db, now=moment)
        if state is None:
            continue
        priority_on = await _authority_priority_on(int(chat_id))
        present = bool(state.member or state.banned
                       or state.muted or state.restricted)
        if kind in LEGACY_OBLIGATION_KINDS:
            # Legacy indefinite/renewal rows migrate to one canonical guard.
            # A previously applied legacy ban may be absent after a manual
            # unban; under priority ON it must still migrate and be restored.
            # Under priority OFF that manual unban wins and retires the duty.
            if not present:
                if not (capability == moderation.CAP_BAN
                        and await _obligation_was_applied(
                            db, directive, targets)):
                    continue
                if not priority_on:
                    await _note_membership_present(
                        db, chat_id, user_id, state, moment)
                    cancelled = await cancel_deferred_obligations(
                        db, chat_id=int(chat_id), user_id=int(user_id),
                        capability=capability, reason="external_admin_change",
                        now=moment, actor_source="reconciliation")
                    await _reconcile_vote_public_result(
                        lifecycle,
                        vote_id=str(targets.get("vote_id") or ""),
                        now=moment)
                    if cancelled:
                        processed.append(directive.directive_id)
                    continue
                # priority ON: migrate absent legacy ban to guard and restore
            guard_id = await _ensure_legacy_guard(
                db, directive, now=moment, active_guards=active_guards)
            if not guard_id:
                continue
            key = (str(chat_id), str(user_id), capability)
            active_guards.add(key)
            directive = await directives.get_directive(db, guard_id)
            if directive is None:
                continue
            targets = dict(directive.targets or {})
            kind = str(targets.get("kind") or KIND)
            capability = str(targets.get("capability") or capability)
        indefinite = bool(targets.get("indefinite"))
        restricted_fields = list(targets.get("restricted_fields") or ())
        if indefinite:
            window_ends = [None]
        else:
            plan, _index, window_end = _finite_window(targets, moment)
            if window_end is None:
                # The approved chain is fully elapsed or malformed; leave the
                # row for the existing expiry path instead of re-sending.
                continue
            window_ends = [item.end for item in plan.sub_intervals
                           if int(item.end) > moment]
        already = any(
            _state_confirms(
                state, capability=capability, indefinite=indefinite,
                until_ts=window_end, now=moment,
                restricted_fields=restricted_fields)
            for window_end in window_ends)
        # An active guard whose restriction is currently proven applied needs
        # no periodic re-run: the join event will re-verify/reapply if the
        # participant actually returns.  This also avoids rescheduling the
        # guard every recovery tick.  Still reconcile an already-sent result
        # message if a prior applied transition crashed before editing it.
        superseded = _obligation_superseded(state, capability)
        if already or superseded:
            await _reconcile_vote_public_result(
                lifecycle, vote_id=str(targets.get("vote_id") or ""),
                now=moment)
            continue
        if not present:
            # Still-absent targets wait for the real join event.  An applied
            # ban whose target became absent (left) is a manual unban:
            # under priority OFF it is accepted and retired, under priority
            # ON reconciliation attempts the approved ban once per directive
            # revision through the normal runner and the join event still
            # re-applies it on return if Telegram did not persist it.
            applied_guard = await _obligation_was_applied(
                db, directive, targets)
            if capability == moderation.CAP_BAN and applied_guard:
                if not priority_on:
                    await _note_membership_present(
                        db, chat_id, user_id, state, moment)
                    cancelled = await cancel_deferred_obligations(
                        db, chat_id=int(chat_id), user_id=int(user_id),
                        capability=capability, reason="external_admin_change",
                        now=moment, actor_source="reconciliation")
                    await _reconcile_vote_public_result(
                        lifecycle,
                        vote_id=str(targets.get("vote_id") or ""),
                        now=moment)
                    if cancelled:
                        processed.append(directive.directive_id)
                    continue
                if kind != KIND:
                    continue
            else:
                continue
            event_key = (f"reconcile-absent-ban:{int(chat_id)}:"
                         f"{int(user_id)}:{int(directive.revision)}")
            try:
                notified = await directives.notify_event(
                    db, {"kind": JOIN_EVENT, "chat_id": chat_id,
                         "user_id": user_id, "event_key": event_key},
                    now=moment)
            except Exception:      # noqa: BLE001 — next tick retries
                logger.warning("[moderation-deferred] absent ban notify failed"
                               " | dir=%s", directive.directive_id,
                               exc_info=True)
                continue
            if directive.directive_id not in set(
                    getattr(notified, "scheduled", ()) or ()):
                continue
            if runner is None:
                executor = directives.build_tool_executor(
                    None, bot, db=db, now_fn=(lambda: moment))
                runner = directives.DirectiveRunner(
                    db, executor=executor,
                    worker_id="moderation-deferred-reconcile")
            try:
                await runner.run_directive(
                    directive.directive_id, now=moment)
                processed.append(directive.directive_id)
                await _reconcile_vote_public_result(
                    lifecycle, vote_id=str(targets.get("vote_id") or ""),
                    now=moment)
            except Exception:      # noqa: BLE001
                logger.warning("[moderation-deferred] absent ban reconcile "
                               "failed | dir=%s", directive.directive_id,
                               exc_info=True)
            continue
        # OFF priority accepts the live Telegram state for an already-applied
        # obligation instead of fighting the administrator's change; retire
        # the obligation and align active services/history.  A never-applied
        # deferred duty still executes on return because no admin change
        # cancelled it.
        if not priority_on and await _obligation_was_applied(
                db, directive, targets):
            missed_cycle = False
            if capability != moderation.CAP_BAN:
                # A recorded absence before this present state is a missed
                # voluntary exit/return, not an administrator change: keep
                # the obligation and restore it even under priority OFF.
                missed_cycle = await _membership_absence_recorded(
                    db, chat_id, user_id)
            if not missed_cycle:
                await _note_membership_present(
                    db, chat_id, user_id, state, moment)
                cancelled = await cancel_deferred_obligations(
                    db, chat_id=int(chat_id), user_id=int(user_id),
                    capability=capability, reason="external_admin_change",
                    now=moment, actor_source="reconciliation")
                await _reconcile_vote_public_result(
                    lifecycle, vote_id=str(targets.get("vote_id") or ""),
                    now=moment)
                if cancelled:
                    processed.append(directive.directive_id)
                    logger.info(
                        "[moderation-deferred] reconciliation accepted external "
                        "state (priority OFF) | chat=%s | target=%s | "
                        "capability=%s | canceled=%s", chat_id, user_id,
                        capability, cancelled)
                continue
        # An active authorized obligation is the source of truth here.  The
        # membership row may already say ``member`` because the observation
        # middleware or join handlers recorded the actual return before this
        # reconciliation tick (or because a delayed join update raced a
        # confirmed kick).  That is not proof of an authorized cancellation:
        # only an explicit product cancellation (reverse action/admin cancel),
        # expiry or a newer authorized supersession removes the directive.
        # Re-check the live Telegram state above and re-apply the approved
        # effect whenever the target is present and the restriction is gone.
        await _note_membership_present(db, chat_id, user_id, state, moment)
        try:
            event_key = (f"reconcile:{chat_id}:{user_id}:"
                         f"{int(moment)}")
            notified = await directives.notify_event(
                db, {"kind": JOIN_EVENT, "chat_id": chat_id,
                     "user_id": user_id, "event_key": event_key},
                now=moment)
        except Exception:      # noqa: BLE001 — next tick retries
            logger.warning("[moderation-deferred] notify failed | dir=%s",
                           directive.directive_id, exc_info=True)
            continue
        if directive.directive_id not in set(
                getattr(notified, "scheduled", ()) or ()):
            # It may already have a pending occurrence from the join handler.
            continue
        if runner is None:
            executor = directives.build_tool_executor(
                None, bot, db=db, now_fn=(lambda: moment))
            runner = directives.DirectiveRunner(
                db, executor=executor, worker_id="moderation-deferred-reconcile")
        try:
            await runner.run_directive(
                directive.directive_id, now=moment)
            processed.append(directive.directive_id)
            await _reconcile_vote_public_result(
                lifecycle, vote_id=str(targets.get("vote_id") or ""),
                now=moment)
        except Exception:      # noqa: BLE001
            logger.warning("[moderation-deferred] reconcile run failed | "
                           "dir=%s", directive.directive_id, exc_info=True)
    return processed


async def trigger_deferred_for_target(
    db, bot, *, chat_id: int, user_id: int, event_key: str = "",
    now: int | None = None, limit: int | None = None, lifecycle=None,
    capabilities: set[str] | frozenset[str] | tuple[str, ...] | None = None,
    strict: bool = False,
) -> list[str]:
    """Immediately execute active deferred obligations for one returning user.

    ``strict`` is used by durable event-ingress recovery: storage/executor
    failures are raised instead of swallowed so the ingress row remains
    pending for retry rather than being marked processed with no effect.
    """
    from services import managed_directives as directives
    moment = _now(now)
    lifecycle = _resolve_lifecycle(lifecycle)
    if db is None or chat_id is None or user_id is None:
        return []
    try:
        active = await directives.list_directives(
            db, states=(directives.STATE_ACTIVE,), limit=None)
    except Exception:      # noqa: BLE001
        if strict:
            raise
        return []
    matching = []
    legacy = []
    active_guards = set()
    priority_on = await _authority_priority_on(int(chat_id))
    off_cancel_caps: list[str] = []
    for directive in active or ():
        targets = (directive.targets
                   if isinstance(directive.targets, Mapping) else {})
        kind = str(targets.get("kind") or "")
        if kind not in OBLIGATION_KINDS:
            continue
        if _int(targets.get("chat_id") or directive.chat_id) != int(chat_id):
            continue
        if _int(targets.get("target_user_id")) != int(user_id):
            continue
        if capabilities is not None and str(
                targets.get("capability") or "") not in capabilities:
            continue
        next_due = _int(getattr(directive, "next_due_at", None))
        if next_due is not None and next_due > moment:
            # Respect Telegram Retry-After recorded on the directive.
            continue
        expires = _int(directive.expires_at)
        if expires is not None and expires <= moment:
            try:
                await directives.expire_directive(
                    db, directive.directive_id,
                    expected_generation=directive.generation,
                    actor_source="system", reason="expired", now=moment)
            except Exception:      # noqa: BLE001
                pass
            continue
        capability = str(targets.get("capability") or "")
        if (not priority_on and capability == "ban"
                and await _obligation_was_applied(db, directive, targets)):
            # A joined target cannot have a still-effective applied ban; the
            # absent state reflected a manual unban, which wins under OFF.
            if capability not in off_cancel_caps:
                off_cancel_caps.append(capability)
            continue
        if kind == KIND:
            matching.append(directive)
            active_guards.add(
                (str(chat_id), str(int(user_id)),
                 str(targets.get("capability") or "")))
        else:
            legacy.append(directive)
    if off_cancel_caps:
        # A join/update can be a delayed service message after a confirmed
        # ban. Check live Telegram state before accepting a manual unban under
        # priority OFF: still-banned target preserves the active guard without
        # re-banning; not-banned target reflects the administrator's lift.
        from services import shop_moderation_intent as moderation
        live_state = await moderation.read_moderation_state(
            bot, chat_id=int(chat_id), user_id=int(user_id), db=db,
            now=moment)
        if live_state is None or bool(getattr(live_state, "banned", False)):
            off_cancel_caps = []
    for capability in off_cancel_caps:
        await cancel_deferred_obligations(
            db, chat_id=int(chat_id), user_id=int(user_id),
            capability=capability, reason="external_admin_change",
            now=int(moment) if moment is not None else int(_now()),
            actor_source="reconciliation")
    for directive in legacy:
        targets = dict(directive.targets or {})
        guard_id = await _ensure_legacy_guard(
            db, directive, now=moment, active_guards=active_guards)
        if not guard_id:
            continue
        active_guards.add((str(chat_id), str(int(user_id)),
                           str(targets.get("capability") or "")))
        guard = await directives.get_directive(db, guard_id)
        if guard is not None and guard.state == directives.STATE_ACTIVE:
            matching.append(guard)
    if not matching:
        return []
    runner = directives.DirectiveRunner(
        db,
        executor=directives.build_tool_executor(
            None, bot, db=db, now_fn=(lambda: moment)),
        worker_id="moderation-deferred-join")
    processed: list[str] = []
    base_key = event_key or f"join:{int(chat_id)}:{int(user_id)}:{moment}"
    selected = matching if limit is None else matching[:max(1, int(limit))]
    try:
        # One presence transition is published once; notify_event inserts at
        # most one unique pending occurrence per matching obligation.  The old
        # per-obligation loop re-published the same join to the whole list and
        # produced duplicate pending rows.
        await directives.notify_event(
            db, {"kind": JOIN_EVENT, "chat_id": int(chat_id),
                 "user_id": int(user_id), "event_key": base_key},
            now=moment)
    except Exception:
        logger.warning("[moderation-deferred] join event publish failed",
                       exc_info=True)
        if strict:
            raise
    for directive in selected:
        try:
            await runner.run_directive(directive.directive_id, now=moment)
            processed.append(directive.directive_id)
            targets = (directive.targets
                       if isinstance(directive.targets, Mapping) else {})
            await _reconcile_vote_public_result(
                lifecycle, vote_id=str(targets.get("vote_id") or ""),
                now=moment)
        except Exception:      # noqa: BLE001 — join handler never breaks chat
            logger.warning("[moderation-deferred] join trigger failed | "
                           "dir=%s", directive.directive_id, exc_info=True)
            if strict:
                raise
    return processed


async def cancel_deferred_obligations(
    db, *, chat_id: int, user_id: int, capability: str, reason: str,
    now: int | None = None, actor_user_id: int | None = None,
    actor_source: str = "system",
) -> int:
    """Cancel active obligations invalidated by a later authorized action.

    ``actor_user_id``/``actor_source`` record the real initiator in the
    existing directive cancellation audit (for example a Telegram
    administrator who legitimately lifted the restriction).
    """
    from services import managed_directives as directives
    moment = _now(now)
    try:
        active = await directives.list_directives(
            db, states=(directives.STATE_ACTIVE,), limit=None)
    except Exception:      # noqa: BLE001
        return 0
    cancelled = 0
    for directive in active or ():
        targets = (directive.targets
                   if isinstance(directive.targets, Mapping) else {})
        kind = str(targets.get("kind") or "")
        if kind not in OBLIGATION_KINDS and kind != "moderation_periodic":
            continue
        if _int(targets.get("chat_id") or directive.chat_id) != int(chat_id):
            continue
        if _int(targets.get("target_user_id")) != int(user_id):
            continue
        if str(targets.get("capability") or "") != str(capability):
            continue
        try:
            result = await directives.cancel_directive(
                db, directive.directive_id,
                expected_generation=directive.generation,
                actor_user_id=actor_user_id,
                actor_source=str(actor_source or "system"),
                reason=str(reason or "cancelled"), now=moment)
            if result.ok:
                cancelled += 1
        except Exception:      # noqa: BLE001
            logger.warning("[moderation-deferred] cancel failed | dir=%s",
                           directive.directive_id, exc_info=True)
    return cancelled


def _member_status(member) -> str:
    if member is None:
        return ""
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status) or "")


def _member_permission(member, name: str) -> bool | None:
    value = getattr(member, name, None)
    if value is None:
        permissions = getattr(member, "permissions", None)
        if permissions is not None:
            value = getattr(permissions, name, None)
    return value if isinstance(value, bool) else None


def _member_muted(member) -> bool:
    return (_member_status(member) == "restricted"
            and _member_permission(member, "can_send_messages") is False)


def _member_media_blocked(member) -> bool:
    if _member_status(member) != "restricted":
        return False
    from services import moderation_interaction as interaction
    return any(
        _member_permission(member, name) is False
        for name in interaction.MEDIA_SEND_PERMISSION_FIELDS)


def external_admin_lifted_capabilities(old_member, new_member) -> tuple[str, ...]:
    """Capabilities whose native restriction an external actor removed.

    Derived strictly from the real Telegram ``ChatMemberUpdated`` old/new
    payloads.  Self leave/join is handled by the caller and never reaches
    this comparison (leaving the chat does not cancel an obligation).
    """
    if old_member is None or new_member is None:
        return ()
    from services import moderation_interaction as interaction
    lifted: list[str] = []
    old_status = _member_status(old_member)
    new_status = _member_status(new_member)
    if old_status in ("kicked", "banned") \
            and new_status not in ("kicked", "banned"):
        lifted.append(interaction.ACTION_BAN)
    if _member_muted(old_member) and not _member_muted(new_member):
        lifted.append(interaction.ACTION_MUTE)
    if _member_media_blocked(old_member) \
            and not _member_media_blocked(new_member):
        lifted.append(interaction.ACTION_MEDIA_RESTRICT)
    return tuple(lifted)


def _member_until_ts(member) -> int:
    """Raw Telegram until timestamp (datetime/int/None) as epoch seconds."""
    value = getattr(member, "until_date", None)
    if value is None or isinstance(value, bool):
        return 0
    if hasattr(value, "timestamp"):
        try:
            return max(0, int(value.timestamp()))
        except Exception:
            return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _member_media_fields(member) -> tuple[str, ...]:
    if _member_status(member) != "restricted":
        return ()
    from services import moderation_interaction as interaction
    return tuple(
        name for name in interaction.MEDIA_SEND_PERMISSION_FIELDS
        if _member_permission(member, name) is False)


def external_admin_changed_capabilities(old_member, new_member) -> tuple[str, ...]:
    """Restriction capabilities whose native state an external admin changed.

    Covers not only a full lift but also a shortened/extended term and a
    changed media permission subset, so the priority setting can restore the
    original authorized state and the OFF mode can accept the new state.
    """
    if old_member is None or new_member is None:
        return ()
    from services import moderation_interaction as interaction
    changed: list[str] = []
    old_ban = _member_status(old_member) in ("kicked", "banned")
    new_ban = _member_status(new_member) in ("kicked", "banned")
    if old_ban != new_ban or (
            old_ban and new_ban and _member_until_ts(old_member)
            != _member_until_ts(new_member)):
        changed.append(interaction.ACTION_BAN)
    old_muted = _member_muted(old_member)
    new_muted = _member_muted(new_member)
    if old_muted != new_muted or (
            old_muted and new_muted and _member_until_ts(old_member)
            != _member_until_ts(new_member)):
        changed.append(interaction.ACTION_MUTE)
    old_media = _member_media_fields(old_member)
    new_media = _member_media_fields(new_member)
    if old_media != new_media or (
            old_media and new_media and _member_until_ts(old_member)
            != _member_until_ts(new_member)):
        changed.append(interaction.ACTION_MEDIA_RESTRICT)
    return tuple(dict.fromkeys(changed))


async def _persist_live_member_state(db, bot, *, chat_id: int,
                                     user_id: int, now: int) -> None:
    """Refresh canonical membership after the bot restored an obligation."""
    try:
        member = await bot.get_chat_member(
            chat_id=int(chat_id), user_id=int(user_id))
        if member is None:
            return
        user = getattr(member, "user", None)
        if user is None:
            return
        status = str(getattr(getattr(member, "status", ""), "value",
                             getattr(member, "status", "")) or "")
        is_member = status in ("member", "administrator", "creator",
                               "restricted")
        from services import participant_directory as pdir
        rights = pdir.rights_json(member) if hasattr(pdir, "rights_json") else ""
        await pdir.persist_membership(
            db, int(chat_id), user, status=status, is_member=is_member,
            rights=rights, clear_rights=(not rights and status not in (
                "creator", "administrator")),
            source="moderation_authority_restore", confidence=0.95,
            now=int(now))
    except Exception:      # noqa: BLE001 — observation must not break restore
        logger.debug("[moderation-deferred] live membership refresh failed",
                     exc_info=True)


async def observe_external_admin_change(
    db, *, chat_id: int, user_id: int, actor_user_id: int | None,
    old_member, new_member, actor_source: str = "telegram_admin",
    now: int | None = None, bot=None,
) -> int:
    """Handle an external Telegram admin/moderator restriction change.

    With the default-ON «Приоритет над администраторами» setting, a manual
    admin change does not cancel the authorized obligation: the existing
    durable obligation is re-applied through the ordinary directive runner,
    preserving the original authorized term.  With the setting OFF, the
    previous behavior remains: the matching active obligation is cancelled
    with the real actor in the audit; later reconciliation must not fight the
    admin decision.  A voluntary action by the target itself is never treated
    as an admin change.
    """
    if (db is None or actor_user_id is None or user_id is None
            or chat_id is None):
        return 0
    if int(actor_user_id) == int(user_id):
        return 0
    if bot is not None and int(getattr(bot, "id", 0) or 0) == int(actor_user_id):
        # Own restoration/execution event: never re-trigger or cancel itself.
        return 0
    changed = external_admin_changed_capabilities(old_member, new_member)
    if not changed:
        return 0
    moment = _now(now)
    priority_on = await _authority_priority_on(int(chat_id))
    active_rows = await _active_obligation_directives(
        db, chat_id=int(chat_id), user_id=int(user_id))
    if not active_rows:
        return 0
    if priority_on:
        if bot is None:
            logger.debug("[moderation-deferred] priority restore skipped — "
                         "bot unavailable | chat=%s | target=%s",
                         chat_id, user_id)
            return 0
        from services import shop_moderation_intent as moderation
        state = await moderation.read_moderation_state(
            bot, chat_id=int(chat_id), user_id=int(user_id), db=db,
            now=moment)
        if state is None:
            # A transient Telegram read failure never cancels the obligation;
            # the next event/reconciliation restores it.
            logger.debug("[moderation-deferred] priority restore deferred — "
                         "state unavailable | chat=%s | target=%s",
                         chat_id, user_id)
            return 0
        needed: list[str] = []
        for directive, targets in active_rows:
            expires = _int(directive.expires_at)
            if expires is not None and expires <= moment:
                continue
            if _directive_needs_restore(state, targets, moment=moment):
                capability = str(targets.get("capability") or "")
                if capability and capability not in needed:
                    needed.append(capability)
        if not needed:
            logger.debug(
                "[moderation-deferred] admin change needs no priority restore"
                " | chat=%s | target=%s | actor=%s | changed=%s",
                chat_id, user_id, actor_user_id, ",".join(changed))
            return 0
        processed = await trigger_deferred_for_target(
            db, bot, chat_id=int(chat_id), user_id=int(user_id),
            event_key=(f"admin-change:{int(chat_id)}:{int(user_id)}:"
                       f"{int(actor_user_id)}:{int(moment)}"),
            now=moment, capabilities=tuple(needed))
        if processed:
            await _persist_live_member_state(
                db, bot, chat_id=int(chat_id), user_id=int(user_id),
                now=moment)
            logger.info(
                "[moderation-deferred] external admin change overridden by "
                "priority | chat=%s | target=%s | actor=%s | capabilities=%s "
                "| restored=%s", chat_id, user_id, actor_user_id,
                ",".join(needed), len(processed))
        return len(processed)
    lifted = set(external_admin_lifted_capabilities(old_member, new_member))
    live_state = None
    if bot is not None:
        from services import shop_moderation_intent as moderation
        live_state = await moderation.read_moderation_state(
            bot, chat_id=int(chat_id), user_id=int(user_id), db=db,
            now=moment)
        if live_state is None:
            # Without the live state we cannot prove the obligation no longer
            # matches; preserve it (Telegram outage must not cancel duty).
            logger.debug(
                "[moderation-deferred] external admin change deferred — "
                "state unavailable | chat=%s | target=%s | actor=%s",
                chat_id, user_id, actor_user_id)
            return 0
    conflict_caps: list[str] = []
    for directive, targets in active_rows:
        capability = str(targets.get("capability") or "")
        if not capability or capability not in changed:
            continue
        if capability in conflict_caps:
            continue
        expires = _int(directive.expires_at)
        if expires is not None and expires <= moment:
            continue
        live_present = bool(
            live_state is not None and (
                live_state.member or live_state.banned
                or live_state.muted or live_state.restricted))
        if live_present:
            conflict = _directive_needs_restore(
                live_state, targets, moment=moment)
        else:
            # Live absence cannot prove the obligation is still satisfied;
            # trust the admin-authored event proof of lift/term change.
            conflict = _admin_change_conflicts_obligation(
                old_member, new_member, targets)
        if conflict:
            conflict_caps.append(capability)
    cancelled = 0
    for capability in conflict_caps:
        reason = ("external_admin_lift" if capability in lifted
                  else "external_admin_change")
        cancelled += await cancel_deferred_obligations(
            db, chat_id=int(chat_id), user_id=int(user_id),
            capability=capability, reason=reason,
            now=moment, actor_user_id=int(actor_user_id),
            actor_source=str(actor_source or "telegram_admin"))
    if cancelled:
        logger.info(
            "[moderation-deferred] external admin change honored (priority "
            "OFF) | chat=%s | target=%s | actor=%s | capabilities=%s | "
            "canceled=%s", chat_id, user_id, actor_user_id,
            ",".join(conflict_caps), cancelled)
    return cancelled
