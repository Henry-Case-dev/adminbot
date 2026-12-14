"""EPIC-LIVING-PERSONALITY §5/§6 — real personality shop effect.

The product is sold through the existing catalog/orders/Stars/grant path.  This
module only supplies the real fulfillment registered in
``ShopEffectRegistry``; it does not add a scheduler, a second prompt editor or a
second payment path.

Application model
-----------------
* the free-text character comes from the immutable quote target and is kept
  verbatim;
* a durable ``action_directives`` row (v54) is the session record: owner, chat,
  order, grant, revision, absolute expiry, audit and admin cancellation all use
  the already-reviewed directive engine;
* the *effective* Core is a chat-scoped overlay in the existing
  ``chat_params.overrides`` document under ``shop.personality``.  The prompt
  composer reads it for the paid window and ignores it after expiry, so restore
  does not depend on a timer or on a restart;
* the overlay is not a permanent prompt revision and never touches
  ``character.core``; the owner editor and the prompt journal stay intact.

Restart/idempotency: directive creation is idempotent by order+revision, and
re-applying the same overlay is a no-op.  A crash between the two steps is
healed by the retry: the directive is found, then the overlay is written.
"""
from __future__ import annotations

import asyncio
import logging
import weakref
from datetime import datetime, timezone
from typing import Mapping, NamedTuple, Protocol

from services import chat_params
from services import managed_directives
from services import shop_catalog
from services import action_grants as grants
from services.shop_catalog import AuthorizationSource, ProductKey
from services.shop_execution import (
    CHECKPOINT_EFFECT_PRODUCED_PREFIX,
    ShopEffectFailed,
)
from services.shop_orders import Order, OrderStatus
from services.shop_personality_session import (
    PERSONALITY_OVERRIDE_KEY,
    active_personality,
    build_override,
    overlay_holders,
    personality_user_key,
)

logger = logging.getLogger(__name__)

CHAT_REQUIRED = "chat_required"
TARGET_MISSING = "target_missing"
INVALID_TERM = "invalid_term"
PAYMENT_REQUIRED = "payment_required"
DIRECTIVE_FAILED = "directive_failed"
OVERRIDE_FAILED = "personality_store_unavailable"
SESSION_TERMINAL = "personality_session_terminal"
EFFECT_REF_PREFIX = "directive:"
#: Durable retry marker in the existing directive's ``last_error`` slot.  It
#: records that the compensation for a failed execution still has to be
#: finished by the ordinary maintenance cycle (no second queue/table).  It is
#: deliberately outside the idempotent-creation identity (owner/chat/revision/
#: steps/trigger/limits/targets/expiry), so a retried ``create_directive``
#: still recognises the same session.
COMPENSATION_MARKER_PREFIX = "compensation:"
COMPENSATION_REASON_CHECKPOINT = "checkpoint_unwritable"

#: Why the single cancellation primitive did or did not stop the session.
#: The web control must not guess: "the overlay is still applied" and "the
#: overlay is gone but the durable row is not confirmed" are different states
#: and need different user-facing text.
CANCEL_CANCELLED = "cancelled"
CANCEL_ALREADY_TERMINAL = "already_terminal"
CANCEL_CLEAR_FAILED = "clear_failed"
CANCEL_CLEAR_UNVERIFIED = "clear_unverified"
CANCEL_TRANSITION_FAILED = "transition_failed"
CANCEL_NOT_FOUND = "not_found"


class CancelOutcome(NamedTuple):
    """Structured answer of ``_cancel_session``: ``ok`` plus the reason.

    ``ok`` is the historical boolean answer used by the panel/stop callers;
    ``reason`` explains a refusal without adding a second cancellation path.
    """

    ok: bool
    reason: str


class PersonalityOverrideStore(Protocol):
    async def get(self, chat_id: int) -> Mapping | None: ...
    async def apply(self, chat_id: int, document: Mapping) -> bool: ...
    async def clear(self, chat_id: int, *, order_id: str = "",
                    directive_id: str = "") -> bool: ...
    #: Participant-scoped overlay (additive; optional for older fakes).
    async def get_for_user(self, chat_id: int, user_id: int
                           ) -> Mapping | None: ...
    async def apply_for_user(self, chat_id: int, user_id: int,
                             document: Mapping) -> bool: ...
    async def clear_for_user(self, chat_id: int, user_id: int, *,
                             order_id: str = "",
                             directive_id: str = "") -> bool: ...


class ChatParamsPersonalityStore:
    """Production overlay store over the existing chat_params writer."""

    def __init__(self, pg=None):
        self._pg = pg

    def _resolved_pg(self):
        if self._pg is not None:
            return self._pg
        cache = chat_params.get_chat_params_cache()
        return getattr(cache, "_pg", None)

    def _cache(self):
        cache = chat_params.get_chat_params_cache()
        if cache is None:
            raise RuntimeError("chat_params cache unavailable")
        return cache

    async def _read_full(self, chat_id: int) -> tuple[Mapping, str | None]:
        # A cached absence cannot certify that a holder is gone.
        root, updated_at, available = await self._cache().get_chat_params_fresh(
            int(chat_id))
        if not available or not isinstance(root, Mapping):
            raise chat_params.AccessStorageUnavailable(
                "chat_params profile unavailable")
        return root, updated_at

    async def get(self, chat_id: int) -> Mapping | None:
        root, _updated_at = await self._read_full(int(chat_id))
        return (root.get("overrides") or {}).get(
            PERSONALITY_OVERRIDE_KEY)

    async def get_for_user(self, chat_id: int, user_id: int
                           ) -> Mapping | None:
        root, _updated_at = await self._read_full(int(chat_id))
        return (root.get("overrides") or {}).get(
            personality_user_key(user_id))

    async def _write_key(self, chat_id: int, key: str, document, *,
                         owned=None) -> bool:
        pg = self._resolved_pg()
        if pg is None or getattr(pg, "pool", None) is None:
            logger.warning("[shop-personality] chat_params PG unavailable | "
                           "chat=%s", chat_id)
            return False
        for _ in range(3):
            try:
                root, updated_at = await self._read_full(int(chat_id))
            except Exception:  # noqa: BLE001 — unavailable is not empty
                logger.warning("[shop-personality] chat_params read failed | "
                               "chat=%s", chat_id, exc_info=True)
                return False
            overrides = dict((root or {}).get("overrides") or {})
            current = overrides.get(key)
            if owned is not None and not owned(current):
                # Ownership is re-evaluated against the SAME read the CAS
                # compares, on every attempt.  A stale cleanup (order A)
                # must never remove a newer replacement Core (order B) that
                # appeared between the pre-check and the write, including
                # after a conflict retry.  ``owned`` returning False means
                # the target state is already the desired one (nothing of
                # ours to clear), so no second write is attempted.
                return True
            # A CAS retry must recompute from the freshly read durable holders,
            # not replay a document precomputed before the concurrent write
            # (that would drop a new holder or resurrect a cleared one).
            target = document(current) if callable(document) else document
            if target is None:
                overrides.pop(key, None)
            else:
                overrides[key] = dict(target)
            try:
                # Include the deletion in the writer's CAS revalidation.
                removal = {"removed": frozenset({key})} if target is None else {}
                await chat_params.set_chat_params(
                    int(chat_id), {"overrides": overrides}, pg=pg,
                    expected_updated_at=updated_at, **removal)
                if owned is not None:
                    verified, _ = await self._read_full(chat_id)
                    return not owned((verified.get("overrides") or {}).get(key))
                return True
            except chat_params.ChatParamsConflict as exc:
                # A chat that never wrote parameters has no profile row yet.
                # Create it through the canonical helper, then retry the very
                # same single-writer patch (no second store / no raw INSERT).
                if getattr(exc, "current_updated_at", "missing") is None:
                    try:
                        await chat_params.ensure_scope_profile(
                            int(chat_id),
                            dm=chat_params.is_dm_scope(int(chat_id)), pg=pg)
                    except Exception:      # noqa: BLE001 — honest store failure
                        logger.warning(
                            "[shop-personality] profile ensure failed | chat=%s",
                            chat_id, exc_info=True)
                        return False
                continue
            except Exception:      # noqa: BLE001 — honest store failure
                logger.warning("[shop-personality] overlay write failed | "
                               "chat=%s", chat_id, exc_info=True)
                return False
        return False

    async def _write(self, chat_id: int, document) -> bool:
        return await self._write_key(
            int(chat_id), PERSONALITY_OVERRIDE_KEY, document)

    async def apply(self, chat_id: int, document) -> bool:
        return await self._write(int(chat_id), document)

    async def apply_for_user(self, chat_id: int, user_id: int,
                             document) -> bool:
        return await self._write_key(
            int(chat_id), personality_user_key(user_id), document)

    async def apply_mutated(self, chat_id: int, mutate) -> bool:
        """CAS-write the chat overlay, recomputing from fresh durable state."""
        return await self._write(int(chat_id), mutate)

    async def apply_mutated_for_user(self, chat_id: int, user_id: int,
                                     mutate) -> bool:
        return await self._write_key(
            int(chat_id), personality_user_key(user_id), mutate)

    async def clear(self, chat_id: int, *, order_id: str = "",
                    directive_id: str = "") -> bool:
        # Shared compatible behavior overlays keep one document with several
        # independent holders. Clearing one order/directive must remove only
        # its holder; only the last holder removes the document. A newer /
        # unrelated session is still never ours to clear. The owner check and
        # the mutator both run on the fresh CAS re-read, so a concurrent
        # apply/clear is not lost and a stale cleanup never deletes a newer
        # order's Core.
        from services.shop_personality_session import (
            overlay_holders, remove_overlay_holder)

        def owns(fresh) -> bool:
            if fresh is None:
                return False   # already clear — nothing to remove
            return any(_holder_owned_by(holder, order_id, directive_id)
                       for holder in overlay_holders(fresh))

        def mutate(fresh):
            document, hit = remove_overlay_holder(
                fresh, order_id=order_id, directive_id=directive_id)
            return fresh if not hit else document

        return await self._write_key(
            int(chat_id), PERSONALITY_OVERRIDE_KEY, mutate, owned=owns)

    async def clear_for_user(self, chat_id: int, user_id: int, *,
                             order_id: str = "",
                             directive_id: str = "") -> bool:
        from services.shop_personality_session import (
            overlay_holders, remove_overlay_holder)

        def owns(fresh) -> bool:
            if fresh is None:
                return False
            return any(_holder_owned_by(holder, order_id, directive_id)
                       for holder in overlay_holders(fresh))

        def mutate(fresh):
            document, hit = remove_overlay_holder(
                fresh, order_id=order_id, directive_id=directive_id)
            return fresh if not hit else document

        return await self._write_key(
            int(chat_id), personality_user_key(user_id), mutate, owned=owns)


def _now_ts(now: datetime | None = None) -> float:
    moment = now or datetime.now(timezone.utc)
    return moment.timestamp()


def _holder_owned_by(holder: Mapping, order_id: str,
                     directive_id: str) -> bool:
    """True when this overlay holder belongs to the given order/directive.

    Mirrors ``remove_overlay_holder``'s matcher exactly: an empty selector
    matches any holder, and a missing holder directive id is compatible.  The
    ownership check and the removal must agree, otherwise a stale cleanup can
    either delete a newer order or skip its own expired holder.
    """
    holder_order = str(holder.get("order_id") or "")
    holder_directive = str(holder.get("directive_id") or "")
    order_ok = (not order_id) or holder_order == str(order_id)
    directive_ok = (not directive_id) or not holder_directive \
        or holder_directive == str(directive_id)
    return order_ok and directive_ok


def _free_text(order: Order) -> str:
    quote = order.quote
    terms = quote.terms if quote is not None and isinstance(
        quote.terms, Mapping) else {}
    target = terms.get("target")
    if not isinstance(target, Mapping):
        raise ShopEffectFailed(TARGET_MISSING)
    text = target.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ShopEffectFailed(TARGET_MISSING)
    return text


def _is_indefinite(quote) -> bool:
    """A temporary personality must never be unbounded.

    Kept as an explicit rejection probe: a crafted/stale quote carrying the old
    ``indefinite`` flag is not a sellable personality and must fail closed
    before any directive or overlay exists.
    """
    if quote is None or not isinstance(quote.terms, Mapping):
        return False
    return bool(quote.terms.get("indefinite"))


def _expiry(order: Order, now: datetime | None = None) -> float:
    """Absolute end of the paid term.

    v0.6 §2.2/§4.1 п.7: the term starts at the CONFIRMED ACTIVATION (when the
    effect actually runs), not when the form was opened or the invoice frozen.
    A delayed payment therefore does not lose part of the purchased term.
    """
    quote = order.quote
    if quote is None or not quote.duration_seconds:
        raise ShopEffectFailed(INVALID_TERM)
    activation = now or datetime.now(timezone.utc)
    expires_at = _now_ts(activation) + int(quote.duration_seconds)
    if expires_at <= _now_ts(now):
        raise ShopEffectFailed(INVALID_TERM)
    return expires_at


def _assert_authorized(order: Order) -> None:
    quote = order.quote
    if quote is None:
        raise ShopEffectFailed(PAYMENT_REQUIRED)
    if quote.authorization_source is AuthorizationSource.STARS \
            and order.payment is None:
        raise ShopEffectFailed(PAYMENT_REQUIRED)
    if order.status is not OrderStatus.EXECUTING:
        raise ShopEffectFailed("order_not_executing")


def preview(order: Order) -> dict:
    """Human-readable preview: character, scope, term, price, conditions."""
    quote = order.quote
    terms = quote.terms if quote is not None else {}
    target = terms.get("target") if isinstance(terms, Mapping) else None
    text = target.get("text") if isinstance(target, Mapping) else ""
    duration = (int(quote.duration_seconds)
                if quote is not None and quote.duration_seconds else 0)
    hours = duration // 3600
    label = (quote.tier_label if quote is not None else "") or (
        f"{hours} ч" if hours else f"{duration} с")
    return {
        "product": ProductKey.PERSONALITY.value,
        "what": "Временная смена характера и манеры речи бота",
        "character": str(text or ""),
        "scope": ("В выбранном чате" if quote is None or
                  quote.scope is shop_catalog.ProductScope.CHAT
                  else "Во всех чатах"),
        "term_seconds": duration,
        "term_label": label,
        "indefinite": False,
        "price_xtr": int(quote.actual_price_xtr) if quote is not None else 0,
        "conditions": (
            "Действует только оплаченный срок; по окончании "
            "автоматически возвращается обычная личность. "
            "Отмена доступна администратору."),
    }


async def _directive_for_order(db, order: Order):
    ref = str(order.execution_ref or "")
    if ref.startswith(EFFECT_REF_PREFIX):
        directive = await managed_directives.get_directive(
            db, ref[len(EFFECT_REF_PREFIX):])
        if directive is not None:
            return directive
    # The order id is the durable link.  During a cancellation race the
    # execution_ref is still unbound and the chat may already hold hundreds of
    # older directives, so a bounded oldest-first chat lookup would miss the
    # just-created row (BLK-R4-01).  Prefer a live row, then the newest one.
    directives = await managed_directives.list_by_order(db, order.order_id)
    for directive in directives:
        if directive.state in managed_directives.LIVE_STATES:
            return directive
    return directives[0] if directives else None


class PersonalityEffect:
    """Effect handler + admin cancellation for ``ProductKey.PERSONALITY``."""

    def __init__(self, *, db, overrides: PersonalityOverrideStore,
                 now_fn=None, order_reader=None, order_lookup=None):
        self._db = db
        self._overrides = overrides
        self._now = now_fn or (lambda: datetime.now(timezone.utc))
        # Re-read the durable order around the long part of the handler so a
        # panel cancellation cannot be outrun by a stale EXECUTING snapshot.
        self._order_reader = order_reader
        #: Durable order lookup (``order_id -> Order``), wired from the shop
        #: store in production.  Maintenance uses the terminal order state as
        #: an independent recovery signal: when the checkpoint rollback could
        #: not even persist its marker, a failed/cancelled order still makes
        #: the ACTIVE session selectable for compensation after the store
        #: recovers.  ``None`` keeps the marker-only behaviour for callers
        #: that do not own the order store.
        self.order_lookup = order_lookup
        # Serialize effect installation with cancellation for the same order.
        self._order_locks = weakref.WeakValueDictionary()

    def _order_lock(self, order_id: str) -> asyncio.Lock:
        return self._order_locks.setdefault(str(order_id), asyncio.Lock())

    async def _fresh_order(self, order: Order) -> Order:
        reader = self._order_reader
        if reader is None:
            return order
        try:
            fresh = reader(order.order_id)
            if hasattr(fresh, "__await__"):
                fresh = await fresh
        except Exception:      # noqa: BLE001 — stale snapshot is the fallback
            logger.warning("[shop-personality] order re-read failed | order=%s",
                           order.order_id, exc_info=True)
            return order
        return fresh if isinstance(fresh, Order) else order

    async def _cancel_created_effect(self, order: Order, directive,
                                     reason: str = "order_not_executing") -> None:
        """Stop a just-created effect through the same primitive as cancel().

        Directive cancel and overlay clear are independent: an error in one
        must not skip the other, otherwise the temporary character survives.
        """
        try:
            await managed_directives.cancel_directive(
                self._db, directive.directive_id,
                actor_source="shop", reason=reason,
                now=_now_ts(self._now()))
        except Exception:      # noqa: BLE001 — overlay still cleared
            logger.warning("[shop-personality] post-effect directive cancel "
                           "failed | directive=%s",
                           directive.directive_id, exc_info=True)
        if order.chat_id is None:
            return
        try:
            await self._overrides.clear(
                int(order.chat_id), order_id=order.order_id,
                directive_id=directive.directive_id)
        except Exception:      # noqa: BLE001 — effect is fenced anyway
            logger.warning("[shop-personality] post-effect overlay clear "
                           "failed | directive=%s",
                           directive.directive_id, exc_info=True)

    #: Result kinds of ``_observe_order``.  "unavailable" is distinct from
    #: "absent": when a configured lookup raises we cannot prove the order is
    #: delivered, so a marker alone must not cancel the session.
    ORDER_OK = "ok"
    ORDER_ABSENT = "absent"
    ORDER_UNAVAILABLE = "unavailable"

    def _observe_order(self, order_id) -> tuple[str, object | None]:
        """Read the durable order state, distinguishing absence from failure."""
        if self.order_lookup is None or not order_id:
            return self.ORDER_ABSENT, None
        try:
            order = self.order_lookup(str(order_id))
        except Exception:      # noqa: BLE001 — configured but unreadable
            logger.warning(
                "[shop-personality] order state read failed | order=%s",
                order_id, exc_info=True)
            return self.ORDER_UNAVAILABLE, None
        if order is None:
            return self.ORDER_ABSENT, None
        status = getattr(order, "status", None)
        if status is None:
            # A row without a status cannot confirm a healthy delivery.
            logger.warning(
                "[shop-personality] order state without status | order=%s",
                order_id)
            return self.ORDER_UNAVAILABLE, None
        return self.ORDER_OK, status

    def _compensation_decision(self, directive) -> tuple[str, str, object | None]:
        """Decide whether this ACTIVE session may be compensated now.

        Returns ``(action, reason, order_status)`` with action one of
        ``compensate``, ``defer`` or ``none``.  A marker is sufficient only
        when the order is readable (or the lookup is not configured at all);
        a configured lookup that raises must defer: preserve ACTIVE/overlay/
        marker and retry on the next maintenance pass.  A readable DELIVERED
        order is healthy and suppresses a stale marker.
        """
        marker = directive.last_error or ""
        kind, state = self._observe_order(directive.order_id)
        if marker.startswith(COMPENSATION_MARKER_PREFIX):
            if kind == self.ORDER_UNAVAILABLE:
                return "defer", "", None
            if kind == self.ORDER_OK and state is OrderStatus.DELIVERED:
                return "none", "", state
            return ("compensate",
                    marker[len(COMPENSATION_MARKER_PREFIX):]
                    or COMPENSATION_REASON_CHECKPOINT, state)
        if kind == self.ORDER_OK and state in (
                OrderStatus.FAILED, OrderStatus.CANCELLED,
                OrderStatus.REFUNDED):
            return "compensate", COMPENSATION_REASON_CHECKPOINT, state
        return "none", "", state

    async def _set_compensation(self, directive, reason: str | None) -> bool:
        """Record/remove the durable retry intent on the existing directive.

        ``reason=None`` removes the marker (a later retried execution that
        produced a durable checkpoint owns the healthy session again).  Any
        other value records why the ordinary maintenance pass must finish the
        rollback.  The marker lives in the existing directive's ``last_error``
        and is written by the directive engine's transactional helper, so it
        survives a restart without changing the session's creation identity.
        """
        if reason is None:
            marker = directive.last_error or ""
            if not marker.startswith(COMPENSATION_MARKER_PREFIX):
                return True
            try:
                return await managed_directives.set_retry_marker(
                    self._db, directive.directive_id, "",
                    expected_marker=marker, now=_now_ts(self._now()))
            except Exception:      # noqa: BLE001 — honest store failure
                logger.warning(
                    "[shop-personality] compensation intent clear failed | "
                    "directive=%s", directive.directive_id, exc_info=True)
                return False
        marker = f"{COMPENSATION_MARKER_PREFIX}{reason}"
        try:
            return await managed_directives.set_retry_marker(
                self._db, directive.directive_id, marker,
                now=_now_ts(self._now()))
        except Exception:      # noqa: BLE001 — honest store failure
            logger.warning(
                "[shop-personality] compensation intent write failed | "
                "directive=%s", directive.directive_id, exc_info=True)
            return False

    async def handler(self, order: Order, *, grant_id: str, job_id: str,
                      action_key: str, resume_cursor: str = "",
                      checkpoint=None) -> str:
        del job_id, action_key, resume_cursor
        async with self._order_lock(order.order_id):
            return await self._install(order, grant_id, checkpoint)

    async def _install(self, order: Order, grant_id: str, checkpoint) -> str:
        order = await self._fresh_order(order)
        if order.product_key is not ProductKey.PERSONALITY:
            raise ShopEffectFailed("wrong_product")
        if order.chat_id is None:
            raise ShopEffectFailed(CHAT_REQUIRED)
        _assert_authorized(order)
        text = _free_text(order)
        quote = order.quote
        if _is_indefinite(quote):
            # The old unbounded personality path (no-expiry grant + manual
            # directive + overlay without a term) is retired. A stale/crafted
            # quote must fail closed before any durable effect exists.
            raise ShopEffectFailed(INVALID_TERM)
        # A temporary personality is always finite: the paid term starts at
        # confirmed activation and the directive/overlay end at the same time.
        expires_at = _expiry(order, self._now())
        target = dict((quote.terms or {}).get("target") or {}) \
            if quote is not None else {}

        # Fencing: the worker's EXECUTING snapshot may be stale after a panel
        # cancel during a long preparation. Never create a live directive for
        # an order that is no longer executing.
        order = await self._fresh_order(order)
        if order.status is not OrderStatus.EXECUTING:
            raise ShopEffectFailed("order_not_executing")

        result = await managed_directives.create_directive(
            self._db,
            owner_user_id=order.buyer_user_id,
            chat_id=int(order.chat_id),
            steps=[{"action": "noop"}],
            trigger={"kind": managed_directives.TRIGGER_AT,
                     "at": int(expires_at)},
            grant_id=grant_id,
            source_text=text,
            source_kind=managed_directives.SOURCE_SHOP_ORDER,
            order_id=order.order_id,
            expires_at=int(expires_at),
            targets={
                "kind": "shop_personality",
                "order_id": order.order_id,
                "core_text": text,
                "preview": preview(order),
                "rules": target.get("rules") or [],
            },
            idempotency_key=(
                f"shop-personality:{order.order_id}:"
                f"{quote.revision if quote is not None else 1}"),
            actor_source="shop",
            now=_now_ts(self._now()),
        )
        if not result.ok or result.directive is None:
            raise ShopEffectFailed(result.reason_code or DIRECTIVE_FAILED)
        directive = result.directive
        if directive.state != managed_directives.STATE_ACTIVE \
                or (directive.expires_at is not None
                    and _now_ts(self._now()) >= int(directive.expires_at)):
            raise ShopEffectFailed(SESSION_TERMINAL)

        document = build_override(
            order_id=order.order_id,
            directive_id=directive.directive_id,
            core_text=text,
            expires_at=expires_at,
            revision=directive.revision,
            chat_id=int(order.chat_id),
        )
        if not await self._overrides.apply(int(order.chat_id), document):
            try:
                await managed_directives.cancel_directive(
                    self._db, directive.directive_id,
                    actor_source="shop", reason="override_write_failed",
                    now=_now_ts(self._now()))
            except Exception:      # noqa: BLE001 — best-effort compensation
                logger.warning("[shop-personality] compensation failed | "
                               "directive=%s", directive.directive_id)
            raise ShopEffectFailed(OVERRIDE_FAILED)
        # Durable proof before the worker records delivery. A restart between
        # apply and effect_done must not refund an active personality and must
        # not re-apply a different one; the produced cursor makes the retry
        # idempotent (create/apply are already idempotent by order).
        if checkpoint is not None:
            saved = await checkpoint(
                f"{CHECKPOINT_EFFECT_PRODUCED_PREFIX}{directive.directive_id}")
            if saved and (directive.last_error or "").startswith(
                    COMPENSATION_MARKER_PREFIX):
                # A retried execution produced a durable result after an
                # earlier failed rollback.  Drop the stale retry intent; if it
                # cannot be removed the session must fail closed, otherwise
                # maintenance would later cancel a legitimately delivered one.
                if not await self._set_compensation(directive, None):
                    raise ShopEffectFailed(COMPENSATION_REASON_CHECKPOINT)
            if not saved:
                settled = False
                try:
                    # Same invariant as admin cancel: the live paid Core must
                    # be removed before the session becomes terminal.  A
                    # refused removal leaves the directive ACTIVE for a retry
                    # instead of stranding a CANCELLED session above an
                    # overlay that readers keep applying until expiry.
                    cleared = await self._overrides.clear(
                        int(order.chat_id), order_id=order.order_id,
                        directive_id=directive.directive_id)
                except Exception:      # noqa: BLE001 — honest store failure
                    cleared = False
                    logger.warning(
                        "[shop-personality] checkpoint rollback clear failed | "
                        "directive=%s", directive.directive_id, exc_info=True)
                if cleared:
                    try:
                        result = await managed_directives.cancel_directive(
                            self._db, directive.directive_id,
                            actor_source="shop",
                            reason=COMPENSATION_REASON_CHECKPOINT,
                            now=_now_ts(self._now()))
                        state = getattr(result.directive, "state", "")
                        settled = bool(result.ok) or state in \
                            managed_directives.TERMINAL_STATES
                        if not settled:
                            logger.warning(
                                "[shop-personality] checkpoint rollback "
                                "cancel refused | directive=%s | reason=%s",
                                directive.directive_id, result.reason_code)
                    except Exception:      # noqa: BLE001 — retry via maintain
                        logger.warning(
                            "[shop-personality] checkpoint rollback cancel "
                            "failed | directive=%s", directive.directive_id,
                            exc_info=True)
                else:
                    logger.warning(
                        "[shop-personality] checkpoint rollback kept session "
                        "active — overlay clear failed | directive=%s",
                        directive.directive_id)
                if not settled:
                    # Keep the retry intent on the session itself so the
                    # ordinary maintain/worker cycle finishes the rollback
                    # after the store recovers or the process restarts.  The
                    # write is not the only durable signal: the worker marks
                    # the order failed/cancelled, and maintenance treats that
                    # terminal order state as compensation evidence even when
                    # no marker could be persisted.
                    recorded = await self._set_compensation(
                        directive, COMPENSATION_REASON_CHECKPOINT)
                    if not recorded:
                        logger.error(
                            "[shop-personality] compensation marker not "
                            "durable — falling back to terminal order state | "
                            "directive=%s | order=%s | chat=%s",
                            directive.directive_id, order.order_id,
                            order.chat_id)
                raise ShopEffectFailed(COMPENSATION_REASON_CHECKPOINT)
        # Post-effect fence: if the buyer cancelled while create/apply/checkpoint
        # ran, the just-created effect must be stopped instead of firing later
        # on a CANCELLED order (the worker cannot record delivery for it).
        fenced = await self._fresh_order(order)
        if fenced.status is not OrderStatus.EXECUTING:
            await self._cancel_created_effect(order, directive)
            raise ShopEffectFailed("order_not_executing")
        logger.info("[shop-personality] applied | order=%s | directive=%s | "
                    "chat=%s | expires=%s", order.order_id,
                    directive.directive_id, order.chat_id,
                    "-" if expires_at is None else int(expires_at))
        return f"{EFFECT_REF_PREFIX}{directive.directive_id}"

    async def _cancel_session(self, *, order_id: str, chat_id: int | None,
                              directive, actor_user_id=None,
                              reason: str = "admin_cancel",
                              actor_source: str = "admin") -> CancelOutcome:
        """The one cancellation primitive: clear the live Core, then stop.

        ``actor_source`` distinguishes the buyer's own panel action
        (``shop_panel``) from an administrative stop without creating a second
        cancellation path. A directive that is already terminal is treated as
        a completed cancellation; the overlay is still cleared so a generic
        panel cancel can never leave the temporary personality active.

        The overlay (the effective paid Core) is cleared BEFORE the durable
        transition.  Cancelling first would strand a terminal directive above
        a still-active overlay: readers keep applying the purchased Core even
        though the session is over.  If the single-writer layer refuses the
        removal, the session stays ACTIVE and ``clear_failed`` is returned — no
        false success and nothing left inconsistent for a retry to heal.

        The outcome distinguishes the two failure states so the caller can
        tell the admin the truth: ``clear_failed`` means the purchased Core is
        still in effect, ``transition_failed`` means the Core is already gone
        but the durable row could not be confirmed as stopped.
        """
        directive_id = directive.directive_id if directive is not None else ""
        # An empty selector would match ANY overlay holder, so a session this
        # caller cannot identify is not ours to clear.  Refuse instead of
        # wiping another purchase's Core and claiming a successful cancel.
        if chat_id is not None and not (order_id or directive_id):
            logger.warning("[shop-personality] cancel without selector — "
                           "refused | chat=%s", chat_id)
            return CancelOutcome(False, CANCEL_CLEAR_FAILED)
        # The overlay is the live effect: clear it by order id even when no
        # directive row was found (or the lookup raced), otherwise the chat
        # keeps the old character although the order is stopped.  Clearing
        # first means a refused single-writer removal leaves the session
        # ACTIVE with its Core still applied: no terminal-but-live state and
        # nothing a retry cannot converge.  A failed chat_params write must
        # NOT be reported as success.
        cleared = True
        if chat_id is not None:
            try:
                cleared = bool(await self._overrides.clear(
                    int(chat_id), order_id=order_id,
                    directive_id=directive_id))
            except Exception:      # noqa: BLE001 — retry must stay possible
                cleared = False
                logger.warning("[shop-personality] overlay clear failed | "
                               "order=%s", order_id, exc_info=True)
            if not cleared:
                # A false writer result can mean either that the paid holder
                # remains or that the write committed but its verification
                # read failed. Inspect the fresh effective state before
                # choosing user-facing failure semantics.
                if await self.overlay_state(chat_id, order_id, directive_id) == "active":
                    return CancelOutcome(False, CANCEL_CLEAR_FAILED)
                return CancelOutcome(False, CANCEL_CLEAR_UNVERIFIED)
        if directive is None:
            # Nothing durable to stop; the overlay clear is the whole
            # cancellation and never claims success over a failed write.
            return CancelOutcome(True, CANCEL_CANCELLED)
        result = None
        try:
            result = await managed_directives.cancel_directive(
                self._db, directive.directive_id,
                actor_user_id=actor_user_id, actor_source=actor_source,
                reason=reason, now=_now_ts(self._now()))
        except Exception:      # noqa: BLE001 — cancellation is idempotent
            logger.warning(
                "[shop-personality] cancel failed | directive=%s",
                directive.directive_id, exc_info=True)
        stopped = bool(getattr(result, "ok", False)) \
            or directive.state in managed_directives.TERMINAL_STATES
        if not stopped:
            # The overlay has already been removed above: the paid Core is
            # gone, only the durable row is unconfirmed.  Reporting this as a
            # refused clear would tell the admin the personality still acts.
            outcome = CancelOutcome(False, CANCEL_TRANSITION_FAILED)
        elif directive.state in managed_directives.TERMINAL_STATES:
            outcome = CancelOutcome(True, CANCEL_ALREADY_TERMINAL)
        else:
            outcome = CancelOutcome(True, CANCEL_CANCELLED)
        logger.info("[shop-personality] cancelled | order=%s | directive=%s | "
                    "ok=%s | cleared=%s | reason=%s", order_id, directive_id,
                    outcome.ok, cleared, outcome.reason)
        return outcome

    async def cancel(self, order: Order, *, actor_user_id=None,
                     reason: str = "admin_cancel",
                     actor_source: str = "admin") -> bool:
        """Owner/admin/stop cancellation by order: clear overlay, stop session."""
        async with self._order_lock(order.order_id):
            directive = await _directive_for_order(self._db, order)
            outcome = await self._cancel_session(
                order_id=str(order.order_id or ""), chat_id=order.chat_id,
                directive=directive, actor_user_id=actor_user_id,
                reason=reason, actor_source=actor_source)
            return outcome.ok

    async def cancel_directive(self, directive_id: str, *, actor_user_id=None,
                               reason: str = "admin_cancel",
                               actor_source: str = "admin") -> CancelOutcome:
        """Admin cancellation keyed by the durable directive (web control).

        The admin surface knows the directive id, not the ``Order``; it must
        still stop the effect through this same primitive instead of only
        transitioning the row, otherwise the purchased Core keeps applying
        until expiry while the caller reports a cancellation (F1).  ``ok`` is
        false when the directive is unknown or the overlay removal was refused;
        no caller may turn that into a success.  ``reason`` says which of the
        two happened so the web control can describe the real state.
        """
        directive = await managed_directives.get_directive(
            self._db, str(directive_id))
        if directive is None:
            return CancelOutcome(False, CANCEL_NOT_FOUND)
        async with self._order_lock(directive.order_id):
            # The worker can finish its profile write while this request waits.
            # Resolve the row again under the lock and stop the resulting state.
            directive = await managed_directives.get_directive(
                self._db, str(directive_id))
            if directive is None:
                return CancelOutcome(False, CANCEL_NOT_FOUND)
            return await self._cancel_session(
                order_id=str(directive.order_id or ""),
                chat_id=directive.chat_id, directive=directive,
                actor_user_id=actor_user_id, reason=reason,
                actor_source=actor_source)

    async def session_live(self, order: Order, *, now: datetime | None = None
                           ) -> bool:
        """Only the effective overlay changes the Core, even after a partial stop."""
        directive = await _directive_for_order(self._db, order)
        return await self.overlay_state(
            order.chat_id, order.order_id, getattr(directive, "directive_id", ""),
            now=now) == "active"

    async def overlay_state(self, chat_id, order_id, directive_id, *, now=None) -> str:
        """Distinguish this purchase, another holder, base Core and read failure."""
        if chat_id is None:
            return "unknown"
        try:
            document = await self._overrides.get(int(chat_id))
        except Exception:  # noqa: BLE001 — unknown is not a positive state
            logger.warning(
                "[shop-personality] overlay state read failed | directive=%s",
                directive_id, exc_info=True)
            return "unknown"
        moment = _now_ts(now or self._now())
        active = active_personality(document, now=moment)
        if active is None:
            return "base"
        if any(_holder_owned_by(holder, order_id, directive_id)
               for holder in overlay_holders(active, now=moment)):
            return "active"
        return "other"

    async def current_document(self, chat_id: int) -> Mapping | None:
        return await self._overrides.get(int(chat_id))

    async def supersede_replaced(self, *, replaced_order_id: str,
                                 holder_ref: str = "") -> bool:
        """Terminate a displaced personality effect (SHOP-AUCTION-01 §4.4).

        Idempotent and tolerant of an already-terminal directive.  The overlay
        is cleared only when it still belongs to the displaced order, so a
        newer purchase is never touched (``clear`` already refuses a newer
        order).  A displaced effect whose directive was never applied (the
        replacement landed before activation) has no ``holder_ref`` and
        nothing to stop — its own effect will fail the claim check.
        """
        directive_id = ""
        ref = str(holder_ref or "")
        if ref.startswith(EFFECT_REF_PREFIX):
            directive_id = ref[len(EFFECT_REF_PREFIX):]
        if not directive_id:
            return False
        directive = await managed_directives.get_directive(self._db, directive_id)
        if directive is None:
            return False
        if str(directive.order_id or "") not in ("", str(replaced_order_id)):
            logger.warning("[shop-personality] supersede refused: directive "
                           "belongs to another order | directive=%s",
                           directive_id)
            return False
        try:
            if directive.state == managed_directives.STATE_ACTIVE:
                await managed_directives.cancel_directive(
                    self._db, directive_id, actor_source="system",
                    reason="superseded", now=_now_ts(self._now()))
        except Exception:      # noqa: BLE001 — termination is idempotent
            logger.warning("[shop-personality] supersede cancel failed | "
                           "directive=%s", directive_id, exc_info=True)
            return False
        if directive.chat_id is not None:
            await self._overrides.clear(
                int(directive.chat_id), order_id=str(replaced_order_id),
                directive_id=directive_id)
        logger.info("[shop-personality] superseded | order=%s | directive=%s",
                    replaced_order_id, directive_id)
        return True

    async def maintain(self, *, limit: int = 50) -> list[str]:
        """Bounded maintenance on the existing shop worker cycle.

        Expiry is already enforced by readers; this pass releases the durable
        session and clears the overlay so a stopped/expired personality cannot
        linger in chat_params.  A chat-scoped emergency stop cancels only the
        affected chat occurrence and restores the ordinary Core.

        ACTIVE and COMPLETED are read by SEPARATE bounded queries.  Completed
        rows are never purged and sort by ``created_at ASC``; sharing one
        query would let an old completed backlog hide an active session and
        starve its expiry/emergency-stop cleanup (R2-F1).
        """
        budget = max(1, int(limit))
        cleaned: list[str] = []
        try:
            # ACTIVE covers the paid window and emergency-stop release.  This
            # query must never be mixed with COMPLETED rows.
            active = await managed_directives.list_directives(
                self._db, states={managed_directives.STATE_ACTIVE},
                limit=budget)
        except Exception:      # noqa: BLE001 — maintenance must not kill loop
            logger.warning("[shop-personality] maintenance read failed",
                           exc_info=True)
            return cleaned
        now_ts = _now_ts(self._now())
        for directive in active:
            targets = directive.targets if isinstance(
                directive.targets, Mapping) else {}
            has_behavior = any(
                str(step.get("action") or "") == "behavior"
                for step in directive.steps or ())
            if str(targets.get("kind") or "") != "shop_personality" \
                    and not has_behavior:
                continue
            action, reason, order_status = self._compensation_decision(
                directive)
            if action != "none":
                # Re-read immediately before touching the overlay.  The list
                # snapshot is not authoritative: a concurrent successful
                # retry removes the marker, and a delivered order must never
                # be cancelled from a stale ACTIVE/marker snapshot.
                fresh = await managed_directives.get_directive(
                    self._db, directive.directive_id)
                if fresh is None or fresh.state != \
                        managed_directives.STATE_ACTIVE:
                    continue
                directive = fresh
                action, reason, order_status = \
                    self._compensation_decision(directive)
            expired = (directive.expires_at is not None
                       and now_ts >= int(directive.expires_at))
            try:
                # A global emergency stop must also restore the ordinary Core
                # in every chat; the scope check alone sees only chat stops.
                stopped = await grants.is_stopped(
                    self._db, directive.scope_key) or await grants.is_stopped(
                    self._db, grants.SCOPE_GLOBAL)
            except Exception:      # noqa: BLE001 — unknown stop is not a stop
                stopped = False
            if action == "defer" and not stopped:
                # A configured order lookup failed, so a marker alone cannot
                # prove the order is not delivered.  Do not clear the healthy
                # overlay or cancel the session on unverifiable evidence; keep
                # ACTIVE/overlay/marker and retry on the next pass.  An
                # explicit emergency stop is independent evidence and is still
                # applied below even while the order store is unreadable.
                logger.warning(
                    "[shop-personality] maintenance compensation deferred — "
                    "order state unavailable | directive=%s",
                    directive.directive_id)
                continue
            if action == "compensate":
                # A checkpoint rollback could not finish before (overlay
                # writer unavailable and/or directive transition refused), or
                # the order is already terminal-failed so the marker write
                # itself was not the only durable evidence.  This ordinary
                # pass owns the retry regardless of expiry/emergency stop: an
                # ACTIVE session must never keep applying a Core whose
                # execution failed.  A repeated failure keeps the intent.
                if directive.chat_id is not None:
                    try:
                        cleared = await self._overrides.clear(
                            int(directive.chat_id),
                            order_id=directive.order_id,
                            directive_id=directive.directive_id)
                    except Exception:      # noqa: BLE001 — retry next pass
                        cleared = False
                        logger.warning(
                            "[shop-personality] maintenance compensation "
                            "clear failed | directive=%s",
                            directive.directive_id, exc_info=True)
                    if not cleared:
                        logger.warning(
                            "[shop-personality] maintenance compensation kept "
                            "session active — overlay clear failed | "
                            "directive=%s", directive.directive_id)
                        continue
                try:
                    result = await managed_directives.cancel_directive(
                        self._db, directive.directive_id,
                        actor_source="system", reason=reason, now=now_ts)
                except Exception:      # noqa: BLE001 — retry next pass
                    logger.warning(
                        "[shop-personality] maintenance compensation "
                        "transition failed | directive=%s",
                        directive.directive_id, exc_info=True)
                    continue
                state = getattr(result.directive, "state", "")
                if result.ok or state in managed_directives.TERMINAL_STATES:
                    logger.info(
                        "[shop-personality] maintenance compensation "
                        "completed | directive=%s", directive.directive_id)
                    cleaned.append(directive.directive_id)
                else:
                    logger.warning(
                        "[shop-personality] maintenance compensation "
                        "transition refused | directive=%s | reason=%s",
                        directive.directive_id, result.reason_code)
                continue
            if (directive.last_error or "").startswith(
                    COMPENSATION_MARKER_PREFIX) and \
                    order_status is OrderStatus.DELIVERED:
                # A stale marker above a delivered session is not a rollback
                # intent: the paid delivery is healthy.  Drop it best-effort
                # and leave the overlay/term alone.
                await self._set_compensation(directive, None)
            if not expired and not stopped:
                continue
            # A stop of a still-unexpired session must remove the live paid
            # Core BEFORE the directive becomes terminal.  Readers apply the
            # overlay until its expiry and never consult directive state, so a
            # failed removal after a CANCELLED transition would keep the
            # purchased Core in effect with no sweep left to retry it (R6 F1).
            # Keeping the session ACTIVE is the safe direction: the next
            # maintenance pass retries and converges once the writer works.
            # An expired session is different: readers already ignore its
            # overlay, so the durable transition is safe even if the row
            # cleanup has to be retried by the existing sweep.
            live_stop = stopped and not expired
            if live_stop and directive.chat_id is not None:
                cleared = await self._overrides.clear(
                    int(directive.chat_id), order_id=directive.order_id,
                    directive_id=directive.directive_id)
                if not cleared:
                    logger.warning(
                        "[shop-personality] maintenance clear failed — "
                        "session kept active | directive=%s",
                        directive.directive_id)
                    continue
            try:
                if stopped:
                    await managed_directives.cancel_directive(
                        self._db, directive.directive_id,
                        actor_source="system", reason="emergency_stop",
                        now=now_ts)
                else:
                    await managed_directives.expire_directive(
                        self._db, directive.directive_id,
                        actor_source="scheduler", reason="expired",
                        now=now_ts)
            except Exception:      # noqa: BLE001 — overlay still cleaned
                logger.warning("[shop-personality] maintenance transition "
                               "failed | directive=%s",
                               directive.directive_id, exc_info=True)
            # Expired / already-inert overlay: best-effort row cleanup, same
            # as before (its removal cannot change the effective Core).
            if not live_stop and directive.chat_id is not None:
                await self._overrides.clear(
                    int(directive.chat_id), order_id=directive.order_id,
                    directive_id=directive.directive_id)
                if has_behavior and hasattr(self._overrides, "clear_for_user"):
                    for user_id in await managed_directives.behavior_targets(
                            self._db, directive.directive_id):
                        await self._overrides.clear_for_user(
                            int(directive.chat_id), int(user_id),
                            order_id=directive.order_id,
                            directive_id=directive.directive_id)
            cleaned.append(directive.directive_id)
        # A COMPLETED `at` directive (the session's own end marker) may still
        # leave its overlay row behind.  Readers already ignore an expired
        # overlay; this only removes the row, in its own bounded sweep.
        try:
            completed = await managed_directives.list_directives(
                self._db, states={managed_directives.STATE_COMPLETED},
                limit=budget)
        except Exception:      # noqa: BLE001 — completed sweep is best-effort
            logger.warning("[shop-personality] completed sweep failed",
                           exc_info=True)
            completed = []
        for directive in completed:
            targets = directive.targets if isinstance(
                directive.targets, Mapping) else {}
            has_behavior = any(
                str(step.get("action") or "") == "behavior"
                for step in directive.steps or ())
            if str(targets.get("kind") or "") != "shop_personality" \
                    and not has_behavior:
                continue
            if directive.chat_id is None:
                continue
            await self._overrides.clear(
                int(directive.chat_id), order_id=directive.order_id,
                directive_id=directive.directive_id)
            if has_behavior and hasattr(self._overrides, "clear_for_user"):
                for user_id in await managed_directives.behavior_targets(
                        self._db, directive.directive_id):
                    await self._overrides.clear_for_user(
                        int(directive.chat_id), int(user_id),
                        order_id=directive.order_id,
                        directive_id=directive.directive_id)
            cleaned.append(directive.directive_id)
        # Terminated non-completed plans (cancel/expiry/failure/stop) must
        # restore immediately; readers already ignore an expired overlay, but
        # a failed/stopped one can otherwise stay live until its own expiry.
        try:
            terminated = await managed_directives.list_directives(
                self._db,
                states={managed_directives.STATE_CANCELLED,
                        managed_directives.STATE_EXPIRED,
                        managed_directives.STATE_FAILED,
                        managed_directives.STATE_STOPPED},
                step_action="behavior", not_expired_before=int(now_ts),
                limit=budget)
        except Exception:      # noqa: BLE001 — terminated sweep best-effort
            logger.warning("[shop-personality] terminated sweep failed",
                           exc_info=True)
            terminated = []
        for directive in terminated:
            if directive.chat_id is None:
                continue
            if not any(str(step.get("action") or "") == "behavior"
                       for step in directive.steps or ()):
                continue
            await self._overrides.clear(
                int(directive.chat_id), order_id=directive.order_id,
                directive_id=directive.directive_id)
            if hasattr(self._overrides, "clear_for_user"):
                for user_id in await managed_directives.behavior_targets(
                        self._db, directive.directive_id):
                    await self._overrides.clear_for_user(
                        int(directive.chat_id), int(user_id),
                        order_id=directive.order_id,
                        directive_id=directive.directive_id)
            cleaned.append(directive.directive_id)
        return cleaned


def build_personality_effect(*, db, pg=None, now_fn=None,
                             order_reader=None,
                             order_lookup=None) -> PersonalityEffect:
    return PersonalityEffect(
        db=db, overrides=ChatParamsPersonalityStore(pg), now_fn=now_fn,
        order_reader=order_reader, order_lookup=order_lookup)


_DEFAULT_EFFECT: PersonalityEffect | None = None


def set_default_effect(effect: PersonalityEffect | None) -> None:
    """Publish the live effect for admin/control callers (no second store)."""
    global _DEFAULT_EFFECT
    _DEFAULT_EFFECT = effect


def default_effect() -> PersonalityEffect | None:
    return _DEFAULT_EFFECT


__all__ = [
    "CANCEL_ALREADY_TERMINAL",
    "CANCEL_CANCELLED",
    "CANCEL_CLEAR_FAILED",
    "CANCEL_CLEAR_UNVERIFIED",
    "CANCEL_NOT_FOUND",
    "CANCEL_TRANSITION_FAILED",
    "CancelOutcome",
    "ChatParamsPersonalityStore",
    "EFFECT_REF_PREFIX",
    "PersonalityEffect",
    "PersonalityOverrideStore",
    "build_personality_effect",
    "default_effect",
    "preview",
    "set_default_effect",
]
