"""EPIC-LIVING-PERSONALITY §7/§8.1 — durable native-vote lifecycle.

Один серверный жизненный цикл для двух товаров:

* ``moderation`` (§7) — предложение модерационного действия публикуется
  нативным опросом в целевом чате; исполнение возможно только при
  достоверном положительном результате, действующем grant и отсутствии
  аварийной остановки;
* ``personality_vote`` (§8.1) — отдельный нативный опрос за коллективную
  смену личности; принятый результат применяется существующим путём
  ``services.bot_persona`` (per-chat ``system_prompt_overrides``) и
  восстанавливается по истечении срока.

Здесь нет второго исполнителя магазина: публикация вызывается из
зарегистрированного effect-обработчика (``services.shop_vote_effects``), а
финализация/истечение — единственный bounded-цикл, который читает durable
строки v55. Деньги и заказы идут только через существующие
``OrderService``/ledger/refund-outbox и ``services.action_grants``.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Awaitable, Callable, Mapping, Protocol, Sequence

from services import shop_votes as votes
from services import shop_moderation_intent as moderation
from services import hot_config as hot
from services import shop_vote_conditions as conditions
from services.shop_catalog import (
    MODERATION_ACTION_TITLES,
    MODERATION_MIN_DURATION_SECONDS,
    ProductKey,
    moderation_action_key,
)
from services.shop_orders import (
    FinancialState,
    Order,
    OrderStatus,
    RefundNotAllowed,
    RefundReason,
    RefundRecord,
    RefundScenario,
    decide_refund,
)
from services.shop_votes import (
    DECISION_OWNER_CONFIRMATION,
    DECISION_OWNER_DIRECT,
    DECISION_POLL,
    KIND_MODERATION,
    KIND_PERSONALITY,
    OPTION_NO,
    OPTION_YES,
    RULE_ACTIVE,
    RULE_CANCELLED,
    RULE_COMPLETED,
    VOTE_APPROVED,
    VOTE_CANCELLED,
    VOTE_EXECUTED,
    VOTE_EXECUTING,
    VOTE_EXPIRED,
    VOTE_FAILED,
    VOTE_FINALIZING,
    VOTE_OPEN,
    VOTE_PUBLISHING,
    VOTE_REJECTED,
    ModerationRule,
    VoteRecord,
    decision_mode_of,
    vote_policy,
)
from services.stars_payments import (
    LedgerConflict,
    LedgerEntry,
    LedgerKind,
)

logger = logging.getLogger(__name__)

VOTE_REF_PREFIX = "vote:"
POLL_SECONDS_MIN = votes.MIN_POLL_SECONDS
POLL_SECONDS_MAX = votes.MAX_POLL_SECONDS
PUBLISHING_STALE_SECONDS = 120
#: Recovery-окна (объявлены заранее; после них — возврат/attention, не
#: запоздалая санкция).
FINALIZING_STALE_SECONDS = 60
APPROVED_RETRY_SECONDS = 60
EXECUTION_WINDOW_SECONDS = 900
#: Engineering wait for the authoritative ``poll`` update after a self-close.
#: Basis: Bot API delivery + one worker tick; scope: v60 only; boundary:
#: ``VOTE_FAILED incomplete_ballots`` + refund/attention (never an invented
#: total).  Owner-configurable through the same key as NOTIFY's contract.
SELF_CLOSE_GRACE_SECONDS = 120
#: Marker written at poll publication when every vote/closed update is
#: captured through the write-ahead spool + durable update-acknowledgement
#: gate.  Only such a poll may use its durable period ballots as the final
#: local tally when ``stopPoll`` reports a self-closed poll without a native
#: closed snapshot; pre-marker legacy rows fail closed instead of guessing.
DURABLE_CAPTURE_GUARANTEE = "write_ahead_spool_v1"


def _self_close_grace_seconds() -> int:
    raw = hot.get("shop.votes.finalize.self_close_grace_seconds",
                  SELF_CLOSE_GRACE_SECONDS)
    if isinstance(raw, bool):
        return SELF_CLOSE_GRACE_SECONDS
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return SELF_CLOSE_GRACE_SECONDS
    return value if value >= 0 else SELF_CLOSE_GRACE_SECONDS
EXECUTING_STALE_SECONDS = 60
#: Result formatting follows the configured Writer/provider timeout (no
#: artificial fixed cutoff on an available model call, per §0/Law 03); any
#: exception/timeout is caught and the complete deterministic factual status
#: is sent instead.  The durable cleanup outbox is independent of this wait.
SESSION_PURGE_SECONDS = 30 * 86400
CLEANUP_REASON_LIMIT = 120


class GrantsPort(Protocol):
    async def managed_action_gate(self, action_ref: str,
                                  scope_key: str) -> tuple[bool, str]: ...

    async def consume_for_action(self, grant_id: str, action_key: str): ...

    async def register_managed_action(self, action_ref: str, grant_id: str,
                                      scope_key: str) -> bool: ...

    async def is_stopped(self, scope_key: str) -> bool: ...

    async def revoke_grant(self, grant_id: str, reason: str) -> bool: ...


class ActionGrantsVotePort:
    """Production-порт: тот же ``services.action_grants`` + тот же db."""

    def __init__(self, db) -> None:
        self._db = db

    def _module(self):
        from services import action_grants
        return action_grants

    async def managed_action_gate(self, action_ref: str,
                                  scope_key: str) -> tuple[bool, str]:
        try:
            return await self._module().managed_action_gate(
                self._db, action_ref, scope_key=scope_key)
        except Exception:      # noqa: BLE001 — неизвестность = отказ
            logger.warning("[shop-vote] gate failed — closed", exc_info=True)
            return False, "grant_store_unavailable"

    async def consume_for_action(self, grant_id: str, action_key: str):
        try:
            return await self._module().consume_for_action(
                self._db, grant_id, action_key)
        except Exception:      # noqa: BLE001 — отказ без эффекта
            logger.warning("[shop-vote] consume failed — closed",
                           exc_info=True)
            return None

    async def register_managed_action(self, action_ref: str, grant_id: str,
                                      scope_key: str) -> bool:
        try:
            return bool(await self._module().register_managed_action(
                self._db, action_ref=action_ref, grant_id=grant_id,
                scope_key=scope_key))
        except Exception:      # noqa: BLE001
            logger.warning("[shop-vote] managed action register failed",
                           exc_info=True)
            return False

    async def is_stopped(self, scope_key: str) -> bool:
        try:
            return bool(await self._module().is_stopped(self._db, scope_key))
        except Exception:      # noqa: BLE001 — нет доказательства = стоп
            logger.warning("[shop-vote] stop state unavailable — closed",
                           exc_info=True)
            return True

    async def revoke_grant(self, grant_id: str, reason: str) -> bool:
        try:
            return bool(await self._module().revoke_grant(
                self._db, grant_id, reason=reason))
        except Exception:      # noqa: BLE001 — grant останется до expiry
            logger.warning("[shop-vote] grant revoke failed", exc_info=True)
            return False
    async def _vote_authority(self, *, vote: VoteRecord, order,
                              operation_key: str,
                              preferred_capability: str):
        try:
            from services import action_grants, effect_authority, shop_grants
            grant = await action_grants.get_grant(self._db, vote.grant_id)
            if grant is None or order is None:
                return None
            caps = tuple(grant.capabilities)
            capability = (preferred_capability
                          if preferred_capability in caps
                          else (caps[0] if caps else ""))
            target = shop_grants.authority_target_for_order(
                order, vote_id=vote.vote_id)
            obligation = str(getattr(order, "obligation_id", "") or "")
            if not obligation:
                obligation = str(getattr(grant, "obligation_id", "") or "")
            if not obligation:
                obligation = f"{VOTE_REF_PREFIX}{vote.vote_id}"
            return effect_authority.AuthorityContext(
                obligation_id=obligation,
                grant_id=grant.grant_id,
                grant_generation=int(grant.generation),
                scope_key=action_grants.scope_key_for(grant.chat_id),
                capability=capability, target=target,
                operation_key=operation_key,
                actor_user_id=int(vote.buyer_user_id),
                basis=effect_authority.BASIS_VOTE)
        except Exception:      # noqa: BLE001 — нет контекста = нет записи
            logger.warning("[shop-vote] vote authority unavailable — "
                           "closed | vote=%s", vote.vote_id, exc_info=True)
            return None


    async def identity_authority(self, *, vote: VoteRecord, order,
                                 operation_key: str):
        """EFFECT-AUTHORITY-01: vote-basis context для persona save.

        Полномочие — уже выданный заказом durable grant; vote-факт читает
        единый guard из durable ``shop_votes``. Здесь нет второго registry.
        """
        return await self._vote_authority(
            vote=vote, order=order, operation_key=operation_key,
            preferred_capability="shop_vote_publish")


    async def moderation_authority(self, *, vote: VoteRecord, order,
                                   operation_key: str):
        """Vote-basis context for a renewable moderation sub-interval.

        The same already-issued order grant authorizes the continuation; the
        durable vote row and the frozen plan are the only extra facts.  No
        second grant or scheduler is created.
        """
        return await self._vote_authority(
            vote=vote, order=order, operation_key=operation_key,
            preferred_capability="shop_moderation_action")




@dataclass(frozen=True)
class PublishResult:
    ok: bool
    vote_id: str = ""
    ref: str = ""
    reason: str = ""
    duplicate: bool = False
    #: True — действие уже выполнено в этом же вызове (микрогруппа, владелец).
    executed: bool = False

    @property
    def pending_ref(self) -> str:
        """Ссылка «принято, доставка позже» для shop_order_execute worker."""
        return f"pending:{self.vote_id}" if self.vote_id else ""


@dataclass(frozen=True)
class CancelResult:
    ok: bool
    reason: str = ""
    refunded: bool = False


@dataclass(frozen=True)
class DecisionResult:
    """Исход подтверждения/отклонения владельцем микрогруппы."""

    ok: bool
    reason: str = ""
    executed: bool = False


class PersonaPort(Protocol):
    async def read(self, chat_id: int) -> tuple[str, str | None]: ...

    async def write(self, chat_id: int, overrides: str,
                    expected_updated_at: str | None) -> str | None: ...


class BotPersonaPort:
    """Существующий путь личности: ``services.bot_persona`` (не второй store)."""

    async def read(self, chat_id: int) -> tuple[str, str | None]:
        from services import bot_persona
        persona = await bot_persona.resolve_bot_persona(int(chat_id))
        return str(persona.overrides or ""), persona.updated_at

    async def write(self, chat_id: int, overrides: str,
                    expected_updated_at: str | None) -> str | None:
        from services import bot_persona
        persona = await bot_persona.save_persona(
            int(chat_id), {"system_prompt_overrides": overrides},
            expected_updated_at=expected_updated_at)
        return persona.updated_at


class PersonaConflict(RuntimeError):
    """Строку личности изменили вне механизма — не перезаписывать."""


def _now() -> int:
    return int(time.time())


def _order_of(orders, order_id: str) -> Order | None:
    try:
        return orders.store.get(order_id)
    except Exception:      # noqa: BLE001 — без заказа нет решения
        logger.warning("[shop-vote] order read failed | order=%s", order_id,
                       exc_info=True)
        return None


def _source_thread_id(*, intent: Mapping[str, Any] | None = None,
                      order: Order | None = None) -> int | None:
    """Durable source forum topic of the vote (never inferred from text).

    The checkout carries its source topic in the frozen typed intent/quote
    params.  A missing/unreadable value simply leaves the vote in the chat's
    general topic instead of inventing another thread.
    """
    candidates: list[Any] = []
    if isinstance(intent, Mapping):
        candidates.append(intent.get("thread_id"))
        nested = intent.get("params")
        if isinstance(nested, Mapping):
            candidates.append(nested.get("thread_id"))
    quote = getattr(order, "quote", None) if order is not None else None
    terms = getattr(quote, "terms", None) if quote is not None else None
    if isinstance(terms, Mapping):
        candidates.append(terms.get("thread_id"))
        nested = terms.get("params")
        if isinstance(nested, Mapping):
            candidates.append(nested.get("thread_id"))
    for raw in candidates:
        value = _int_or_none(raw)
        if value is not None and value > 0:
            return value
    return None


def _freeze_question(question: str, *, fallback: str) -> str:
    text = " ".join(str(question or "").split())
    if 0 < len(text) <= 300:
        return text
    # Bot API: 1..300 символов. Не обрезаем существенные параметры —
    # короткий вопрос, полные условия остаются в связанном сообщении.
    return fallback[:300]


def _duration_until(intent: Mapping[str, Any], now: int) -> int | None:
    try:
        value = intent.get("duration_seconds")
        if value is None:
            return None
        return int(now) + int(value)
    except (TypeError, ValueError):
        return None


class ShopVoteLifecycle:
    """Публикация, голоса, финализация, исполнение, отмена и очистка."""

    def __init__(self, *, store: votes.ShopVoteStore, orders, bot,
                 grants: GrantsPort, db=None,
                 persona: PersonaPort | None = None,
                 writer=None,
                 policy_resolver=None,
                 now_fn: Callable[[], int] | None = None,
                 ) -> None:
        self._store = store
        self._orders = orders
        self._bot = bot
        self._grants = grants
        self._db = db
        self._persona = persona or BotPersonaPort()
        #: Existing Direct L2 Writer (or None → resolved lazily from the
        #: singleton wired by ``handlers.direct_chat``).  No second Writer.
        self._writer = writer
        #: Optional existing shop config resolver (``vote_policy(chat_id)``).
        #: Production wires the same resolver used by intake; legacy/tests may
        #: keep ``None`` and fall back to the global vote policy.
        self._policy_resolver = policy_resolver
        self._now = now_fn or _now
        #: per-order moderation execution locks (lost-update guard between
        #: concurrent executions in the running process).
        self._moderation_locks: dict[tuple[int, int, str], asyncio.Lock] = {}
        #: single-flight guard for the heavy shop reconciliation; a concurrent
        #: caller skips this tick rather than overlapping/duplicating the scan
        #: (the running pass advances the durable cursor; next tick resumes).
        self._reconcile_lock = threading.Lock()
        self._order_reconcile_cursor = ""
        self._last_reconcile_metrics: dict[str, Any] = {}
        self._last_recovery_metrics: dict[str, Any] = {}

    @property
    def store(self) -> votes.ShopVoteStore:
        """Durable vote store (read-only access for admin diagnostics)."""
        return self._store

    async def _store_write(self, op: str, /, *args, **kwargs):
        """Write/read-sensitive store op вне event loop через worker-thread.

        ``ShopVoteStore`` — sync SQLite-store; вызов с event loop блокировал
        бы его на single-writer gate/commit основного соединения и мог
        держать write-lock до истечения busy_timeout. Штатный путь —
        ``run_async`` (``asyncio.to_thread``); тест-двойники без него
        вызываются напрямую.
        """
        runner = getattr(self._store, "run_async", None)
        if callable(runner):
            return await runner(op, *args, **kwargs)
        return getattr(self._store, op)(*args, **kwargs)

    async def run_async(self, op: str, /, *args, **kwargs):
        """Выполнить sync-метод lifecycle в worker-thread (не на event loop)."""
        return await asyncio.to_thread(getattr(self, op), *args, **kwargs)

    # ── publication ────────────────────────────────────────────────────
    async def publish_moderation(self, *, order: Order, grant_id: str,
                                 intent: moderation.IntentDraft,
                                 target_facts: moderation.TargetFacts,
                                 policy_document: Mapping[str, Any]
                                 | None = None,
                                 before_send: Callable[[str], Awaitable[bool]]
                                 | None = None,
                                 on_published: Callable[[Order], None]
                                 | None = None) -> PublishResult:
        return await self._publish(
            order=order, grant_id=grant_id, kind=KIND_MODERATION,
            intent=intent.as_intent(), question=moderation.build_question(
                intent),
            proposal_text=intent.proposal_text,
            question_fallback="Применить предложенное действие?",
            before_send=before_send, target_facts=target_facts,
            policy_document=policy_document, on_published=on_published)

    async def publish_personality(self, *, order: Order, grant_id: str,
                                  proposal_text: str,
                                  policy_document: Mapping[str, Any]
                                  | None = None,
                                  before_send: Callable[[str], Awaitable[bool]]
                                  | None = None,
                                  on_published: Callable[[Order], None]
                                  | None = None) -> PublishResult:
        duration = int(order.quote.duration_seconds) if order.quote else 0
        question = (f"Принять предложенную личность на "
                    f"{_human_seconds(duration)}?")
        return await self._publish(
            order=order, grant_id=grant_id, kind=KIND_PERSONALITY,
            intent={"kind": "personality", "duration_seconds": duration},
            question=question, proposal_text=proposal_text,
            question_fallback="Принять предложенную личность?",
            before_send=before_send, target_facts=None,
            policy_document=policy_document, on_published=on_published)

    # ── protected collective-vote claim (owner §13/§15) ────────────────
    def _claim_store(self):
        """The shop claim DAO on the order store, or ``None`` for legacy."""
        store = getattr(self._orders, "store", None)
        if store is None:
            return None
        if (callable(getattr(store, "insert_claim", None))
                and callable(getattr(store, "transition_claim", None))
                and callable(getattr(store, "claims_for_order", None))):
            return store
        return None

    @staticmethod
    def _vote_claim_resource(kind: str, *, chat_id: int,
                             intent: Mapping[str, Any]) -> str:
        from services import shop_claims
        if kind == KIND_PERSONALITY:
            return shop_claims.personality_key(chat_id)
        if kind == KIND_MODERATION:
            target = _int_or_none(intent.get("target_user_id"))
            if target is None:
                return ""
            return shop_claims.moderation_key(chat_id, int(target))
        return ""

    def acquire_vote_claim(self, *, vote: VoteRecord, order: Order,
                           intent: Mapping[str, Any], now: int,
                           active_until: int | None = None) -> str:
        """Acquire the protected pending claim that owns a running vote.

        Returns ``"ok"`` (also for an idempotent replay), ``"held"`` when an
        existing exclusive holder (e.g. a just-paid personality) owns the
        resource, ``"failed"`` when the claim store exists but the write/CAS
        outcome is unconfirmed (fail closed — the poll must not be exposed
        unprotected), ``"legacy"`` only when the store has no claim DAO at all
        (pre-v59 schema; the legacy slot stays authoritative), or ``"skipped"``
        when the vote kind has no claimable resource.  The row is durable
        before the poll is exposed (``send_poll``), so no purchase/payment can
        slip past an open collective decision; every terminal path releases it.
        """
        store = self._claim_store()
        if store is None:
            return "legacy"
        state_probe = getattr(store, "claim_store_state", None)
        bool_probe = getattr(store, "claim_store_available", None)
        has_probe = callable(state_probe) or callable(bool_probe)
        if callable(state_probe):
            try:
                store_state = str(state_probe())
            except Exception:      # noqa: BLE001 — unprovable = fail closed
                logger.warning("[shop-vote] claim store probe failed | "
                               "vote=%s", vote.vote_id, exc_info=True)
                return "failed"
            if store_state == "missing":
                return "legacy"    # confirmed pre-v59 database
            if store_state != "present":
                # Schema exists but is incompatible; the protection cannot be
                # trusted. Never publish unprotected.
                logger.warning("[shop-vote] claim schema %s | vote=%s",
                               store_state, vote.vote_id)
                return "failed"
        elif callable(bool_probe):
            try:
                if not bool_probe():
                    return "legacy"   # confirmed pre-v59 database
            except Exception:      # noqa: BLE001 — unprovable = fail closed
                logger.warning("[shop-vote] claim store probe failed | "
                               "vote=%s", vote.vote_id, exc_info=True)
                return "failed"
        resource_key = self._vote_claim_resource(
            str(vote.kind), chat_id=int(vote.chat_id), intent=intent)
        if not resource_key:
            return "skipped"
        from services import shop_claims
        moment = int(now)
        # A personality vote owns one exclusive core resource. A moderation
        # vote protects its target but must still coexist with the product's
        # legitimate parallel/accumulating moderation votes and settlements,
        # so it uses the same shared mode as ``moderation_contribution``.
        mode = (shop_claims.ClaimMode.EXCLUSIVE
                if str(vote.kind) == KIND_PERSONALITY
                else shop_claims.ClaimMode.SHARED)
        claim = shop_claims.Claim(
            resource_key=resource_key,
            holder_order_id=str(order.order_id),
            holder_user_id=int(order.buyer_user_id),
            mode=mode,
            state=shop_claims.ClaimState.PENDING,
            protected=True,
            holder_ref=f"{VOTE_REF_PREFIX}{vote.vote_id}",
            value={"kind": "collective_vote", "vote_kind": str(vote.kind),
                   "vote_id": str(vote.vote_id)},
            bid_xtr=0,
            bid_source="zero",
            revision=1,
            active_until=int(active_until) if active_until is not None else 0,
            created_at=moment,
            updated_at=moment,
        )
        try:
            store.insert_claim(claim)
        except shop_claims.ClaimAlreadyExists:
            return "ok"          # replayed publish: our row is already there
        except shop_claims.ExclusiveClaimHeld:
            # SQLite may report the partial unique index before the PK, so a
            # same-order replay can surface as ``ExclusiveClaimHeld`` too.
            # If the live holder is this very order, the protection is already
            # confirmed: idempotent success, never a false slot_occupied.
            try:
                own = store.claims_for_order(str(order.order_id))
            except Exception:      # noqa: BLE001 — cannot prove own = refuse
                own = ()
            if any(c.resource_key == resource_key
                   and str(getattr(c.state, "value", c.state))
                   in ("pending", "held") for c in own):
                return "ok"
            return "held"        # a real exclusive holder keeps its service
        except shop_claims.ClaimStoreUnavailable:
            if not has_probe:
                # A test double / plain store with no schema probe: keep the
                # documented legacy fallback.
                logger.info("[shop-vote] claim schema absent — legacy slot | "
                            "vote=%s", vote.vote_id)
                return "legacy"
            # The table was proven present, so this is a real persistence
            # failure: the protection is unconfirmed and the poll must not be
            # exposed (fail closed).
            logger.warning("[shop-vote] claim write unconfirmed | vote=%s",
                           vote.vote_id, exc_info=True)
            return "failed"
        except Exception:        # noqa: BLE001 — never open without a reason
            logger.warning("[shop-vote] vote claim acquire failed | vote=%s",
                           vote.vote_id, exc_info=True)
            return "failed"
        logger.info("[shop-vote] protected pending claim | vote=%s | "
                    "resource=%s", vote.vote_id, resource_key)
        return "ok"

    def release_vote_claim(self, vote: VoteRecord, reason: str) -> None:
        """Release this vote's pending/held claim exactly once.

        Idempotent and restart-safe: only rows held by this vote's order are
        transitioned, and a CAS on an already-released row is skipped.
        """
        store = self._claim_store()
        if store is None:
            return
        try:
            rows = store.claims_for_order(str(vote.order_id))
        except Exception:        # noqa: BLE001 — a tick must not crash
            return
        moment = int(self._now())
        for claim in rows:
            state = str(getattr(claim.state, "value", claim.state))
            if state not in ("pending", "held"):
                continue
            # Only the *acquisition guard* row is released on terminal. Once a
            # paid moderation vote has promoted its row into the authoritative
            # ``moderation_contribution`` it must stay held for reverse/refund
            # pricing; releasing it would erase the paid effect.
            if claim.value.get("kind") != "collective_vote":
                continue
            try:
                store.transition_claim(
                    claim.resource_key, str(vote.order_id),
                    expected_revision=int(claim.revision),
                    expected_state=state, new_state="released",
                    release_reason=str(reason)[:120], now=moment)
            except Exception:    # noqa: BLE001 — expiry/next tick settles
                logger.info("[shop-vote] vote claim release skipped | "
                            "vote=%s | resource=%s", vote.vote_id,
                            claim.resource_key)

    async def _publish(self, *, order: Order, grant_id: str, kind: str,
                       intent: Mapping[str, Any], question: str,
                       proposal_text: str, question_fallback: str,
                       before_send, target_facts,
                       policy_document: Mapping[str, Any]
                       | None = None,
                       on_published: Callable[[Order], None]
                       | None = None) -> PublishResult:
        quote = order.quote
        if quote is None or order.chat_id is None:
            return PublishResult(False, reason="order_invalid")
        chat_id = int(order.chat_id)
        existing = self._store.find_by_order(
            order.order_id, int(quote.revision), kind)
        if existing is not None:
            if existing.state == VOTE_PUBLISHING:
                # Публикация могла начаться и не подтвердиться: второй
                # sendPoll вслепую запрещён (§7.3.3).
                return PublishResult(False, vote_id=existing.vote_id,
                                     reason="delivery_unknown")
            return PublishResult(
                True, vote_id=existing.vote_id,
                ref=f"{VOTE_REF_PREFIX}{existing.vote_id}", duplicate=True)

        decision = await self._decision_facts(
            chat_id, initiator_user_id=int(order.buyer_user_id))
        fixation = None
        limits: dict[str, Any] = {}
        if policy_document:
            fixation = (dict(policy_document)
                        if conditions.verify_policy(policy_document) else None)
            if fixation is None:
                return PublishResult(False, reason="policy_unavailable")
            snapshot = (quote.terms.get("vote_policy_snapshot")
                        if isinstance(quote.terms, Mapping) else None)
            if isinstance(snapshot, Mapping) and snapshot:
                if str(snapshot.get("policy_id") or "") != str(
                        fixation.get("policy_id") or ""):
                    return PublishResult(False, reason="policy_unavailable")
            limits = conditions.limits_from_policy(fixation)
            poll_seconds = int(limits.get("poll_seconds") or 0)
            if poll_seconds <= 0:
                return PublishResult(False, reason="policy_unavailable")
            # A NEW vote row is always the single deterministic poll. A legacy
            # document that crosses deployment (microgroup owner confirmation,
            # owner-direct, frozen quorum) may only describe an already-existing
            # durable row; it must never create a new non-poll route. The
            # document still supplies the effect/target/timer provenance.
            effective_quorum = 0
            mode = DECISION_POLL
            approval = dict(limits.get("threshold") or {})
            min_open = int(limits.get("minimum_open_seconds") or 0)
            early_allowed = bool(limits.get("early_completion"))
            validity = int(limits.get("validity_seconds") or 0)
            policy = SimpleNamespace(
                poll_seconds=poll_seconds, quorum=0,
                cleanup_guaranteed=(poll_seconds
                                    <= votes.MESSAGE_DELETE_WINDOW_SECONDS))
        else:
            # No fixation record. A newly published row still follows the one
            # deterministic rule; the configured legacy quorum is not used.
            policy = vote_policy()
            poll_seconds = int(policy.poll_seconds)
            policy = SimpleNamespace(
                poll_seconds=poll_seconds, quorum=0,
                cleanup_guaranteed=(poll_seconds
                                    <= votes.MESSAGE_DELETE_WINDOW_SECONDS))
            mode = DECISION_POLL
            effective_quorum = 0
            approval = {"numerator": 1, "denominator": 2,
                        "comparison": "strictly_greater"}
            min_open = 0
            early_allowed = False
            validity = 0
        stored_intent = dict(intent)
        source_thread_id = _source_thread_id(intent=intent, order=order)
        if source_thread_id is not None:
            stored_intent["thread_id"] = int(source_thread_id)
        stored_intent["decision_mode"] = mode
        stored_intent["single_rule"] = True
        # Publication under the write-ahead spool + durable update gate is a
        # lossless capture guarantee for this poll's Telegram updates.  The
        # immutable marker lets finalization distinguish a poll created under
        # that guarantee from pre-marker/legacy rows (which must fail closed
        # when ``stopPoll`` closes without a native snapshot).
        stored_intent["durable_capture"] = DURABLE_CAPTURE_GUARANTEE
        # The buyer is the concrete initiator of this proposal.  Persist the
        # role explicitly instead of leaving the result path to infer it from
        # whichever participant happens to appear in the text.
        stored_intent["initiator_user_id"] = int(order.buyer_user_id)
        stored_intent["approval"] = dict(approval)
        stored_intent["minimum_open_seconds"] = int(min_open)
        stored_intent["early_completion"] = bool(early_allowed)
        stored_intent["proposal_validity_seconds"] = int(validity)
        if fixation is not None:
            stored_intent["policy_id"] = str(fixation.get("policy_id") or "")
            # Keep the execution mirror byte-for-byte comparable with the
            # frozen effect document.  Fields the document normalised
            # (cadence=1, indefinite=false, explicit nulls) must not differ
            # only because the raw intent omitted them.
            fixed_effect = (fixation.get("effect")
                            if isinstance(fixation.get("effect"),
                                          Mapping) else {})
            fixed_target = (fixation.get("target")
                            if isinstance(fixation.get("target"),
                                          Mapping) else {})
            for key in ("capability", "duration_seconds", "match_media",
                        "schedule", "effect_duration_seconds"):
                if key in fixed_effect:
                    stored_intent[key] = fixed_effect[key]
            stored_intent["indefinite"] = bool(
                fixed_effect.get("indefinite"))
            stored_intent["cadence"] = fixed_effect.get("cadence")
            if fixed_target.get("message_id") is not None:
                stored_intent["message_id"] = fixed_target.get("message_id")
        else:
            stored_intent["legacy_fixed_policy"] = True
        if decision is not None:
            stored_intent["initiator_is_owner"] = decision.initiator_is_owner
            if decision.owner_user_id is not None:
                stored_intent["owner_user_id"] = int(decision.owner_user_id)
        free = int(quote.actual_price_xtr) <= 0

        vote_id = uuid.uuid4().hex
        moment = self._now()
        scope_key = ("global" if quote.scope.value == "global"
                     else f"chat:{chat_id}")
        if fixation is not None:
            fixation = dict(fixation)
            fixation["proposal_id"] = vote_id
            fixation["order_ref"] = {
                "order_id": order.order_id,
                "quote_id": quote.quote_id,
                "quote_revision": int(quote.revision),
                "grant_id": str(grant_id),
            }
            # Linkage is outside the condition hash; policy_id stays the one
            # verified from the quote snapshot.
        policy_columns = {
            "policy": fixation or {},
            "policy_hash": (str(fixation.get("policy_id") or "")
                            if fixation else ""),
            "policy_schema_version": (60 if fixation else 0),
            "opens_at": int(moment),
            "valid_until": (int(moment) + int(validity)
                            if fixation and int(validity) > 0 else None),
        }
        # A newly published row is always an ordinary poll. The legacy owner-
        # confirmation direct-execution route exists only for durable rows
        # created before this change and is completed through owner_decision.
        row = VoteRecord(
            vote_id=vote_id, kind=kind, order_id=order.order_id,
            grant_id=str(grant_id), chat_id=chat_id, scope_key=scope_key,
            buyer_user_id=int(order.buyer_user_id),
            revision=int(quote.revision),
            state=VOTE_PUBLISHING,
            intent=stored_intent, question=_freeze_question(
                question, fallback=question_fallback),
            description="", proposal_text=str(proposal_text or "")[:4000],
            closes_at=0,
            created_at=moment, updated_at=moment,
            **policy_columns)
        if not await self._store_write("create", row):
            again = self._store.find_by_order(
                order.order_id, int(quote.revision), kind)
            if again is None:
                return PublishResult(False, reason="store_conflict")
            if again.state == VOTE_PUBLISHING:
                return PublishResult(False, vote_id=again.vote_id,
                                     reason="delivery_unknown")
            return PublishResult(
                True, vote_id=again.vote_id,
                ref=f"{VOTE_REF_PREFIX}{again.vote_id}", duplicate=True)

        # Owner §13/§15: an open collective decision is a protected effect.
        # Acquire the pending protected claim BEFORE the poll is exposed so a
        # concurrent purchase/pre-checkout/payment cannot slip past the vote.
        # The poll deadline (``closes_at``) is not ownership release: the
        # protected claim is held with no expiry until the *actual* terminal
        # vote transition (result applied/rejected/cancelled/failed), so a
        # paid competitor cannot slip in between poll close and processing.
        claim_status = await asyncio.to_thread(
            self.acquire_vote_claim,
            vote=row, order=order, intent=stored_intent, now=int(moment),
            active_until=0)
        if claim_status in ("held", "failed"):
            # "held": an existing exclusive holder (e.g. a just-paid
            # personality) keeps its service; a free/collective vote never
            # silently overrides a paid term.
            # "failed": the protection write/CAS outcome is unconfirmed, so the
            # poll must not be exposed unprotected. Either way the vote row is
            # terminal before send_poll and the paid effect handler fails the
            # order through the existing refund path (no lost paid commit).
            reason = ("slot_occupied" if claim_status == "held"
                      else "protection_unconfirmed")
            await self._store_write("transition",
                vote_id, expected=(VOTE_PUBLISHING,), state=VOTE_FAILED,
                failure_reason=reason)
            return PublishResult(False, vote_id=vote_id, reason=reason)

        if before_send is not None:
            if not await before_send(f"{vote_id}"):
                await self._store_write("transition",
                    vote_id, expected=(VOTE_PUBLISHING,), state=VOTE_FAILED,
                    failure_reason="checkpoint_unwritable")
                await asyncio.to_thread(self.release_vote_claim, row, "publish_failed")
                return PublishResult(False, vote_id=vote_id,
                                     reason="checkpoint_unwritable")

        try:
            # The mandatory poll pin below is the loud native notification; the
            # poll itself is published silently so Telegram does not emit two
            # consecutive mass notifications for the same poll.  Owner
            # contract: the pin notification is never disabled.
            poll_kwargs: dict[str, Any] = {
                "chat_id": chat_id, "question": row.question,
                "options": ["За", "Против"], "is_anonymous": False,
                "type": "regular", "allows_multiple_answers": False,
                "open_period": int(policy.poll_seconds),
                "disable_notification": True,
            }
            if source_thread_id is not None:
                poll_kwargs["message_thread_id"] = int(source_thread_id)
            message = await self._bot.send_poll(**poll_kwargs)
        except Exception as exc:      # noqa: BLE001 — честный исход
            logger.warning("[shop-vote] send_poll failed | order=%s | "
                           "error=%s", order.order_id, exc.__class__.__name__)
            await self._store_write("transition",
                vote_id, expected=(VOTE_PUBLISHING,), state=VOTE_FAILED,
                failure_reason="publish_failed")
            await self._store_write("record_event", vote_id, "publish_failed",
                                     actor="system",
                                     detail=exc.__class__.__name__)
            await asyncio.to_thread(self.release_vote_claim, row, "publish_failed")
            return PublishResult(False, vote_id=vote_id,
                                 reason="publish_failed")

        poll_id = str(getattr(getattr(message, "poll", None), "id", "") or "")
        message_id = int(getattr(message, "message_id", 0) or 0)
        if not poll_id or not message_id:
            await self._store_write("transition",
                vote_id, expected=(VOTE_PUBLISHING,), state=VOTE_FAILED,
                failure_reason="delivery_unknown")
            await asyncio.to_thread(self.release_vote_claim, row, "publish_failed")
            return PublishResult(False, vote_id=vote_id,
                                 reason="delivery_unknown")
        closes_at = int(moment) + int(policy.poll_seconds)
        published = await self._store_write("mark_published",
            vote_id, poll_id=poll_id, message_id=message_id,
            closes_at=closes_at, opens_at=int(moment),
            valid_until=policy_columns.get("valid_until"))
        if not published:
            # Другой публикатор уже подтвердил этот заказ: дубликат опроса
            # не остаётся в чате.
            await self._delete_message(chat_id, message_id)
            winner = self._store.find_by_order(
                order.order_id, int(quote.revision), kind)
            await asyncio.to_thread(self.release_vote_claim, row, "duplicate_poll")
            return PublishResult(
                False, vote_id=winner.vote_id if winner else vote_id,
                reason="duplicate_poll", duplicate=True)

        # Owner contract: every poll in this subsystem is pinned with a native
        # notification; the poll itself may have been published silently.  The
        # pin is idempotent (re-pinning the same message), recorded durably, and
        # never unpinned.  A failed pin is recorded, not hidden.
        pin_ok = await self._pin_poll(chat_id, message_id)
        if pin_ok:
            try:
                await self._store_write("mark_pinned",
                    vote_id, pinned_message_id=int(message_id))
            except Exception:      # noqa: BLE001 — marker is best effort
                pass
        await self._store_write("record_event",
            vote_id, "poll_pinned" if pin_ok else "poll_pin_failed",
            actor="system", detail=f"message={message_id}")

        # Owner contract (2026-12-09): the loud native pin above is the only
        # vote notification.  No mass mention message is planned or sent.
        fresh = self._store.get(vote_id) or row
        await self._record_poll_ledger(fresh)

        control_id = await self._send_control(
            vote_id, kind=kind, intent=stored_intent,
            proposal_text=proposal_text, chat_id=chat_id, policy=policy,
            order=order, target_facts=target_facts,
            decision_mode=DECISION_POLL,
            effective_quorum=int(effective_quorum),
            eligible_voters=None,
            free=free)
        if control_id is not None:
            await self._store_write("set_control_message", vote_id, control_id)
        await self._store_write("record_event",
            vote_id, "published", actor="system",
            detail=f"poll={poll_id} message={message_id}")
        # The poll is now really published.  This is the single user-facing
        # "vote started" stage; the optional in-character line is scheduled by
        # the existing outcome-notifier contour, never generated from the
        # preliminary EXECUTING transition.  A duplicate publisher returns
        # before this point, so a retry/restart cannot generate it twice.
        if on_published is not None:
            try:
                on_published(order)
            except Exception:      # noqa: BLE001 — reaction stays optional
                logger.info("[shop-vote] publication announcement failed | "
                            "order=%s", order.order_id, exc_info=True)
        logger.info("[shop-vote] published | vote=%s | order=%s | chat=%s",
                    vote_id, order.order_id, chat_id)
        return PublishResult(True, vote_id=vote_id,
                             ref=f"{VOTE_REF_PREFIX}{vote_id}")

    async def _vote_policy_for_chat(self, chat_id: int):
        """Scoped chat policy through the existing resolver, or global.

        The resolver is awaited before any short write transaction so a
        profile/config lookup can never hold a DB write lock.
        """
        resolver = self._policy_resolver
        if resolver is not None:
            scope_getter = getattr(resolver, "scope", None)
            if callable(scope_getter):
                try:
                    scope = scope_getter(int(chat_id))
                    if hasattr(scope, "__await__"):
                        scope = await scope
                except Exception:      # noqa: BLE001 — no scoped proof
                    logger.warning("[shop-vote] scoped policy failed | "
                                   "chat=%s", chat_id, exc_info=True)
                    return None
                if scope is None or not bool(
                        getattr(scope, "available", False)):
                    return None
                catalog_for = getattr(resolver, "catalog_for", None)
                if callable(catalog_for):
                    try:
                        catalog = catalog_for(scope)
                        if hasattr(catalog, "__await__"):
                            catalog = await catalog
                        return votes.vote_policy(source=catalog)
                    except Exception:      # noqa: BLE001
                        logger.warning("[shop-vote] scoped catalog failed | "
                                       "chat=%s", chat_id, exc_info=True)
                        return None
            try:
                getter = getattr(resolver, "vote_policy", None)
                value = (getter(int(chat_id)) if callable(getter)
                         else resolver(int(chat_id)))
                if hasattr(value, "__await__"):
                    value = await value
                return value
            except Exception:      # noqa: BLE001 — no scoped proof
                logger.warning("[shop-vote] scoped vote policy failed | "
                               "chat=%s", chat_id, exc_info=True)
                return None
        return vote_policy()

    async def _record_poll_ledger(self, vote: VoteRecord) -> None:
        """Provenance for the bot's own poll (never ordinary conversation)."""
        if self._db is None:
            return
        try:
            from services import bot_output_ledger as ledger
            await ledger.record_delivered_output(
                self._db, chat_id=int(vote.chat_id),
                tg_message_id=(int(vote.message_id)
                               if vote.message_id else None),
                text=str(vote.question or ""), output_kind="other",
                correlation_id=f"shop-vote-poll:{vote.vote_id}",
                source_feature="shop_vote_poll")
        except Exception:      # noqa: BLE001 — publish already durable
            logger.warning("[shop-vote] poll ledger write failed | vote=%s",
                           vote.vote_id, exc_info=True)

    async def _decision_facts(self, chat_id: int, *,
                              initiator_user_id: int | None):
        try:
            return await moderation.inspect_chat_decision(
                self._bot, chat_id=int(chat_id),
                initiator_user_id=initiator_user_id)
        except Exception:      # noqa: BLE001 — нет данных = обычный опрос
            logger.warning("[shop-vote] chat decision inspection failed | "
                           "chat=%s", chat_id, exc_info=True)
            return None

    async def _send_control(self, vote_id: str, *, kind: str,
                            intent: Mapping[str, Any], proposal_text: str,
                            chat_id: int, policy, order: Order,
                            target_facts, decision_mode: str = DECISION_POLL,
                            decision=None, effective_quorum: int | None = None,
                            eligible_voters: int | None = None,
                            free: bool | None = None) -> int | None:
        """Связанное immutable сообщение с фактическим способом решения."""
        owner_mode = decision_mode == DECISION_OWNER_CONFIRMATION
        try:
            from aiogram.types import (InlineKeyboardButton,
                                       InlineKeyboardMarkup)
            if owner_mode:
                keyboard = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(
                        text="Подтвердить действие",
                        callback_data=f"shopmod:ownerok:{vote_id}"),
                     InlineKeyboardButton(
                        text="Отклонить",
                        callback_data=f"shopmod:ownerno:{vote_id}")],
                    [InlineKeyboardButton(
                        text="Отмена",
                        callback_data=f"shopmod:cancel:{vote_id}")]])
            else:
                keyboard = InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(
                        text="Отменить предложение",
                        callback_data=f"shopmod:cancel:{vote_id}")]])
        except Exception:      # pragma: no cover — aiogram недоступен
            keyboard = None
        price_text = self._price_text(order)
        is_free = (int(order.quote.actual_price_xtr) <= 0
                   if order.quote is not None else False) if free is None \
            else bool(free)
        owner_is_initiator = bool(
            decision is not None and getattr(decision,
                                             "initiator_is_owner", False))
        initiator_user_id = _int_or_none(
            intent.get("initiator_user_id")
            or getattr(order, "buyer_user_id", None))
        initiator_label = (await self._identity_label(initiator_user_id)
                           if initiator_user_id is not None else "")
        if kind == KIND_MODERATION:
            draft = moderation.IntentDraft(
                capability=str(intent.get("capability") or ""),
                target_user_id=intent.get("target_user_id"),
                target_label=str(intent.get("target_label") or ""),
                target_username=str(intent.get("target_username") or ""),
                target_message_id=intent.get("message_id"),
                duration_seconds=intent.get("duration_seconds"),
                indefinite=bool(intent.get("indefinite")),
                cadence=int(intent.get("cadence") or 1),
                match_media=str(intent.get("match_media") or ""),
                schedule=(dict(intent.get("schedule") or {})
                          if isinstance(intent.get("schedule"), Mapping)
                          else None),
                effect_duration_seconds=intent.get(
                    "effect_duration_seconds"),
                reason=str(intent.get("reason") or ""))
            if owner_mode:
                text = moderation.build_owner_confirmation_text(
                    draft, price_text=price_text, free=is_free,
                    initiator_is_owner=owner_is_initiator,
                    initiator=initiator_label)
            else:
                approval = (intent.get("approval")
                            if isinstance(intent.get("approval"),
                                          Mapping) else {})
                text = moderation.build_terms_text(
                    draft, quorum=int(policy.quorum),
                    poll_seconds=int(policy.poll_seconds),
                    price_text=price_text,
                    cleanup_guaranteed=policy.cleanup_guaranteed,
                    free=is_free,
                    effective_quorum=effective_quorum,
                    eligible_voters=eligible_voters,
                    approval_text=(conditions.threshold_text(approval)
                                   if approval else ""),
                    initiator=initiator_label)
        else:
            if owner_mode:
                duration = 0
                try:
                    duration = int(intent.get("duration_seconds") or 0)
                except (TypeError, ValueError):
                    duration = 0
                text = moderation.build_personality_owner_confirmation_text(
                    proposal_text=proposal_text, duration_seconds=duration,
                    price_text=price_text, free=is_free,
                    initiator_is_owner=owner_is_initiator,
                    initiator=initiator_label)
            else:
                effective = (int(policy.quorum) if effective_quorum is None
                             else int(effective_quorum))
                approval = (intent.get("approval")
                            if isinstance(intent.get("approval"),
                                          Mapping) else {})
                approval_text = (conditions.threshold_text(approval)
                                 if approval else "строгое большинство «За»")
                if effective <= 0:
                    decision_text = (
                        "Решение: строгое большинство — голосов «За» должно "
                        "быть больше, чем «Против»")
                else:
                    quorum_text = (f"Кворум: {effective} действительных голоса"
                                   if eligible_voters is None else
                                   f"Кворум: {effective} из "
                                   f"{int(eligible_voters)} участников с правом "
                                   "голоса")
                    quorum_text = f"{quorum_text}; одобрение: {approval_text}"
                    decision_text = f"{quorum_text}, строгое большинство «За»"
                refund_text = ("Если голосование не пройдёт, оплата не "
                               "возвращается (в отличие от модерации)."
                               if not is_free else "")
                price_line = ("Бесплатно." if is_free
                              else f"Цена: {price_text}.")
                initiator_prefix = (
                    f"Инициатор: {initiator_label}\n\n"
                    if initiator_label else "")
                text = (
                    f"{initiator_prefix}"
                    "Предложение новой личности для этого чата.\n\n"
                    f"{proposal_text}\n\n"
                    f"{price_line} Голосование открытое, один голос "
                    f"на участника, голос можно изменить. {decision_text}. "
                    f"Длительность голосования: "
                    f"{_human_seconds(int(policy.poll_seconds))}."
                    f" {refund_text}")
        try:
            send_kwargs: dict[str, Any] = {
                "chat_id": int(chat_id), "text": text[:4000],
                "reply_markup": keyboard,
                "disable_web_page_preview": True,
            }
            source_thread_id = _source_thread_id(
                intent=intent, order=order)
            if source_thread_id is not None:
                send_kwargs["message_thread_id"] = int(source_thread_id)
            message = await self._bot.send_message(**send_kwargs)
        except Exception:      # noqa: BLE001 — условия не критичны для poll
            logger.warning("[shop-vote] control message failed | vote=%s",
                           vote_id, exc_info=True)
            return None
        return int(getattr(message, "message_id", 0) or 0) or None

    @staticmethod
    def _price_text(order: Order) -> str:
        from services.shop_commercial_display import order_price_display
        if order.quote is None:
            return "неизвестно"
        display = order_price_display(order)
        if (display.state in ("privilege_free", "free")
                or int(display.payable_price_xtr or 0) == 0):
            return "Бесплатно"
        return (display.display_label
                .replace("\u2b50\ufe0f", "★").replace("\u2b50", "★"))

    # ── ballots ────────────────────────────────────────────────────────
    async def flush_pending_ballots(self, *, limit: int = 50) -> dict:
        """Replay durable spooled poll answers before any tally/finalize."""
        op = getattr(self._store, "flush_ballot_spool", None)
        if not callable(op):
            return {"drained": 0, "remaining": 0, "retries": 0}
        runner = getattr(self._store, "run_async", None)
        try:
            if callable(runner):
                return await runner("flush_ballot_spool", limit=limit)
            return op(limit=limit)
        except Exception:      # noqa: BLE001 — never swallow: log and keep data
            logger.warning("[shop-vote] ballot spool flush failed",
                           exc_info=True)
            return {"drained": 0, "remaining": -1, "retries": 1}

    def record_ballot(self, poll_id: str, *, user_id: int,
                      option_ids: Sequence[int],
                      update_order: int = 0) -> bool:
        vote = self._store.find_by_poll(str(poll_id or ""))
        if vote is None:
            return False
        # The state check and the UPSERT are one store transaction, so a
        # ballot cannot slip in after open→finalizing CAS.
        return self._store.record_ballot_open(
            vote.vote_id, int(user_id), option_ids,
            update_order=int(update_order))

    # ── finalization ───────────────────────────────────────────────────
    async def finalize_due(self, *, limit: int = 10) -> list[str]:
        flushed = await self.flush_pending_ballots(limit=max(50, limit))
        if int(flushed.get("remaining", 0) or 0) != 0:
            # A received answer is still waiting for the write lock (or the
            # spool check failed). Never tally/finalize a poll while a durably
            # accepted ballot is not applied yet.
            logger.warning("[shop-vote] finalize deferred: ballot spool has "
                           "%s pending entries", flushed.get("remaining"))
            return []
        due = self._store.due(self._now(), limit=limit)
        finalized: list[str] = []
        for vote in due:
            if await self._finalize(vote):
                finalized.append(vote.vote_id)
        return finalized

    async def finalize_vote(self, vote_id: str) -> bool:
        flushed = await self.flush_pending_ballots(limit=50)
        if int(flushed.get("remaining", 0) or 0) != 0:
            return False
        vote = self._store.get(vote_id)
        if vote is None:
            return False
        if conditions.is_v60(vote):
            if vote.state == VOTE_PUBLISHING:
                return False
            if vote.state == VOTE_OPEN:
                closes_at = int(vote.closes_at or 0)
                if closes_at <= 0 or self._now() < closes_at:
                    await self._store_write("record_event",
                        vote_id, "finalize_early_denied", actor="system",
                        detail=f"now={self._now()} closes_at={closes_at}")
                    return False
        return await self._finalize(vote)

    def early_completion_proof(self, vote: VoteRecord) -> tuple[bool, str]:
        """Conservative early-close proof; v1 never asserts immovability.

        All three facts must hold: the frozen policy allows early completion,
        the minimum open period has elapsed, and the outcome cannot be changed
        by any remaining *allowed* action.  Telegram exposes neither a closed
        electorate (new members may join and vote) nor a ban on changing or
        retracting an existing ballot, so the last fact cannot be proven; the
        result is ``(False, "revote_or_electorate_not_closed")``.  The method
        exists so a future closed-electorate implementation has one explicit
        seam instead of silently closing early.
        """
        document = self._verified_policy(vote)
        if document is None:
            return False, "legacy"
        limits = conditions.limits_from_policy(document)
        if not limits.get("early_completion"):
            return False, "not_allowed_by_policy"
        opens_at = int(vote.opens_at or 0)
        minimum = int(limits.get("minimum_open_seconds") or 0)
        if opens_at <= 0 or self._now() < opens_at + minimum:
            return False, "minimum_open_not_elapsed"
        return False, "revote_or_electorate_not_closed"

    async def _finalize(self, vote: VoteRecord) -> bool:
        if not await self._store_write("transition",
                vote.vote_id, expected=(VOTE_OPEN,), state=VOTE_FINALIZING):
            return False
        await self._store_write("record_event", vote.vote_id, "finalizing",
                                 actor="system")
        return await self._finish_finalizing(vote)

    async def _finish_finalizing(self, vote: VoteRecord) -> bool:
        """Финализация из durable ``finalizing`` (в т.ч. после рестарта)."""
        fresh = self._store.get(vote.vote_id) or vote
        if fresh.v60 and self._verified_policy(fresh) is None:
            # Tampered/unreadable fixation record: never tally or execute.
            await self._fail_undecidable(
                fresh, reason="policy_unavailable",
                result={"reason": "policy_unavailable"})
            return True
        if self._decision_mode(fresh) == DECISION_OWNER_CONFIRMATION:
            # Микрогруппа: опроса нет. Истёкшее окно подтверждения — это
            # отсутствие разрешения, а не автоматическое одобрение.
            await self._reject(
                fresh, reason="owner_confirmation_missing",
                result={"decision_mode": DECISION_OWNER_CONFIRMATION,
                        "confirmed": False})
            return True
        reason, poll, stopped = await self._stop_poll(fresh)
        # Reload: a closed-poll update may have been persisted while stopPoll
        # was in flight (or just rejected the already closed poll).  Adopt the
        # authoritative closed snapshot instead of overwriting/losing it.
        fresh = self._store.get(vote.vote_id) or fresh
        result: dict[str, Any] = {"stopped": bool(stopped),
                                  "reason": reason}
        snapshot = fresh.result if isinstance(fresh.result, Mapping) else {}
        snapshot_total = (_int_or_none(snapshot.get("native_total"))
                          if snapshot.get("closed") else None)
        snapshot_closed = False
        if (poll is not None
                and getattr(poll, "total_voter_count", None) is None
                and snapshot.get("closed")
                and snapshot_total is not None):
            poll = SimpleNamespace(
                is_closed=True, total_voter_count=snapshot_total,
                option_counts=snapshot.get("native_options"))
            snapshot_closed = True
        if poll is not None:
            if snapshot_closed:
                result["closed_source"] = "closed_update"
            else:
                result["closed_source"] = (
                    "self_closed" if getattr(poll, "self_closed", False)
                    else ("closed_update" if not stopped else "stop_poll"))
        if reason:
            if conditions.is_v60(fresh) and reason in (
                    "poll_unavailable", "poll_not_closed"):
                result["reason"] = reason
                await self._fail_undecidable(
                    fresh, reason=reason, result=result)
                return True
            await self._reject(fresh, reason=reason, result=result)
            return True
        native_total = getattr(poll, "total_voter_count", None)
        ballots = self._store.ballots(fresh.vote_id)
        recorded = [b for b in ballots if not b.retracted]
        closes_at = int(fresh.closes_at or 0)
        deadline_reached = closes_at > 0 and int(self._now()) >= closes_at
        # Only answers inside the declared voting period decide the outcome.
        # A delivered poll_answer without a trustworthy timestamp is a stale
        # transport artifact; it must not change a closed result.
        counted = [
            b for b in recorded
            if not (closes_at > 0 and b.updated_at > 0
                    and b.updated_at > closes_at)
        ]
        native_options = self._poll_option_counts(poll, fresh.result or {})
        result["native_total"] = (int(native_total)
                                  if native_total is not None else None)
        result["recorded"] = len(recorded)
        result["period_recorded"] = len(counted)
        if native_options is not None:
            result["native_options"] = list(native_options)
        if len(counted) != len(recorded):
            result["late_excluded"] = len(recorded) - len(counted)
        if native_total is None:
            if deadline_reached and self._durable_capture_guaranteed(fresh):
                # Poll published under the lossless capture guarantee: every
                # Telegram update was durably captured before its offset was
                # acknowledged, so the durable period ballots are the
                # authoritative local tally even without a native closed
                # aggregate update.  Pre-marker/legacy rows lack this proof
                # and must never silently approve on missing native data.
                result["tally_source"] = "durable_period_ballots"
            else:
                if not deadline_reached:
                    # Before the declared deadline never tally an unproven
                    # total: wait durably for the authoritative closed update
                    # up to the grace window, then fail honestly.
                    grace = _self_close_grace_seconds()
                    if closes_at > 0 \
                            and int(self._now()) < closes_at + grace:
                        await self._store_write("record_event",
                            fresh.vote_id, "awaiting_closed_total",
                            actor="system",
                            detail=f"until={closes_at + grace}")
                        return False
                result["reason"] = "incomplete_ballots"
                result["unverified_durable_tally"] = True
                if conditions.is_v60(fresh):
                    await self._fail_undecidable(
                        fresh, reason="incomplete_ballots", result=result)
                else:
                    await self._reject(
                        fresh, reason="incomplete_ballots", result=result)
                return True
        period_yes = sum(1 for b in counted if b.choice == OPTION_YES)
        period_no = sum(1 for b in counted if b.choice == OPTION_NO)
        period_valid = period_yes + period_no
        native_total_int = (int(native_total)
                            if native_total is not None else None)
        native_data_invalid = False
        native_options_valid = False
        if native_total_int is not None:
            if native_total_int < 0:
                native_data_invalid = True
            elif period_valid != len(counted):
                native_data_invalid = True
            elif native_options is not None:
                if sum(native_options) != native_total_int:
                    native_data_invalid = True
                else:
                    native_options_valid = True
        elif native_options is not None:
            # Option counts without a total cannot define a closed poll state.
            native_data_invalid = True
        observed_mismatch = False
        if native_total_int is not None or native_options is not None:
            if native_data_invalid:
                observed_mismatch = True
            elif native_total_int != len(counted):
                observed_mismatch = True
            elif native_options_valid and (
                    int(native_options[0]) != period_yes
                    or int(native_options[1]) != period_no):
                observed_mismatch = True
        if observed_mismatch:
            if not conditions.is_v60(fresh):
                result["reason"] = "incomplete_ballots"
                await self._reject(
                    fresh, reason="incomplete_ballots", result=result)
                return True
            document = self._verified_policy(fresh)
            if document is None:
                result["reason"] = "policy_unavailable"
                await self._fail_undecidable(
                    fresh, reason="policy_unavailable", result=result)
                return True
            fixed = conditions.limits_from_policy(document)
            single_rule = bool(fresh.intent.get("single_rule"))
            frozen_quorum = (0 if single_rule
                             else int(fixed.get("quorum") or 0))
            strict_majority = frozen_quorum <= 0
            if native_data_invalid:
                result["reason"] = "incomplete_ballots"
                result["reconciliation"] = "native_record_inconsistent"
                await self._fail_undecidable(
                    fresh, reason="incomplete_ballots", result=result)
                return True
            if not strict_majority:
                # Legacy frozen quorum/threshold rows: lost updates can move
                # quorum participation and majority in opposite directions,
                # so aggregate native counts cannot prove an invariant.
                result["reason"] = "incomplete_ballots"
                result["reconciliation"] = (
                    "legacy_quorum_mismatch_fail_closed")
                await self._fail_undecidable(
                    fresh, reason="incomplete_ballots", result=result)
                return True
            # Once any native/durable mismatch is observed, updates were lost.
            # Do not assume a recorded durable voter kept that choice (a lost
            # revote/retraction can change it), and do not assume unknown
            # native voters are eligible.  Feasible eligible counts are any
            # subset of current native votes:
            #   0 <= eligible_yes <= native_yes,
            #   0 <= eligible_no  <= native_no
            # (or 0 <= y, n and y+n <= native_total when only total is known).
            # For strict majority (yes > no), (0,0) is always feasible and
            # rejects; approval is feasible iff at least one native yes vote
            # can be eligible.  Hence invariant approval is impossible once
            # native_yes > 0; invariant reject holds only when eligible yes=0.
            result["native_missing_updates_observed"] = True
            result["reconciled_from_native"] = True
            if native_options_valid:
                feasible_yes_max = int(native_options[0])
                feasible_no_max = int(native_options[1])
            else:
                feasible_yes_max = int(native_total_int)
                feasible_no_max = int(native_total_int)
            result["feasible_eligible_yes_max"] = feasible_yes_max
            result["feasible_eligible_no_max"] = feasible_no_max
            if feasible_yes_max > 0:
                result["reason"] = "incomplete_ballots"
                result["reconciliation"] = "ambiguous_after_lost_updates"
                result["tally_source"] = "native_mismatch_no_verified_tally"
                await self._fail_undecidable(
                    fresh, reason="incomplete_ballots", result=result)
                return True
            # No feasible eligible yes vote: outcome is reliably rejected.
            exact_zero_native = (native_total_int == 0)
            reject_reason = ("no_votes" if exact_zero_native
                             else "vote_not_passed")
            result.update({
                "reason": reject_reason,
                "approved": False,
                "yes": 0,
                "no": None,
                "tally_verified": False,
                "outcome_verified": True,
                "tally_source": "native_mismatch_invariant_reject",
                "reconciliation": "invariant_reject_zero_possible_yes",
            })
            await self._reject(fresh, reason=reject_reason, result=result)
            return True
        tally, tally_reason = await self._tally(fresh, counted)
        result.update(tally)
        if tally_reason:
            result = dict(result)
            result["reason"] = tally_reason
            if conditions.is_v60(fresh) and tally_reason in (
                    "membership_unverified", "incomplete_ballots"):
                await self._fail_undecidable(
                    fresh, reason=tally_reason, result=result)
                return True
            # Public terminal reason stays the historical "vote_not_passed";
            # the structured tally reason (quorum_short/tie/threshold) is
            # preserved in the durable result.
            terminal_reason = ("vote_not_passed"
                               if tally_reason in ("quorum_short", "tie")
                               else tally_reason)
            await self._reject(fresh, reason=terminal_reason, result=result)
            return True
        if not tally.get("approved"):
            await self._reject(fresh, reason="vote_not_passed", result=result)
            return True
        if not await self._store_write("transition",
                fresh.vote_id, expected=(VOTE_FINALIZING,),
                state=VOTE_APPROVED, result=result):
            return True
        await self._store_write("record_event", fresh.vote_id, "approved", actor="system")
        await self._execute_approved(fresh, result)
        return True

    @staticmethod
    def _poll_option_counts(poll: Any, snapshot: Mapping[str, Any]
                            ) -> tuple[int, int] | None:
        """Extract validated Telegram option voter counts when available."""
        raw: Any = None
        if poll is not None:
            if hasattr(poll, "option_counts"):
                candidate = getattr(poll, "option_counts", None)
                if candidate is not None:
                    raw = candidate
            if raw is None:
                options = getattr(poll, "options", None)
                if options is not None:
                    values: list[Any] = []
                    for item in options:
                        if isinstance(item, Mapping):
                            values.append(item.get("voter_count"))
                        else:
                            values.append(
                                getattr(item, "voter_count", None))
                    raw = values
        if raw is None and isinstance(snapshot, Mapping):
            raw = snapshot.get("native_options")
        if raw is None or isinstance(raw, (str, bytes)):
            return None
        try:
            items = list(raw)
        except TypeError:
            return None
        if len(items) != 2:
            return None
        out: list[int] = []
        for value in items:
            if isinstance(value, bool):
                return None
            try:
                number = int(value)
            except (TypeError, ValueError):
                return None
            if number < 0:
                return None
            out.append(number)
        return (out[0], out[1])

    @staticmethod
    def _durable_capture_guaranteed(vote: VoteRecord) -> bool:
        """True only for a poll published with the lossless capture marker."""
        intent = vote.intent if isinstance(vote.intent, Mapping) else {}
        return str(intent.get("durable_capture") or "") == \
            DURABLE_CAPTURE_GUARANTEE

    async def _stop_poll(self, vote: VoteRecord
                         ) -> tuple[str, Any | None, bool]:
        """Resolve the final poll state.

        Returns ``(reason, poll, stopped)``. A non-empty ``reason`` is an
        honest failure; ``poll`` carries the final state when it is known
        (``total_voter_count`` is ``None`` for a poll that closed by its own
        timer and whose update has not been stored yet); ``stopped`` tells
        whether this call actually stopped the poll.

        At ``closes_at`` the poll was created with ``open_period``, so
        Telegram has closed it by contract: ``stopPoll`` rejecting an
        already-closed poll is the normal self-close path, not the loss of
        the poll. The durable ballots remain the authoritative record.
        """
        if not vote.message_id:
            return "poll_unavailable", None, False
        try:
            poll = await self._bot.stop_poll(
                chat_id=int(vote.chat_id), message_id=int(vote.message_id))
        except Exception as exc:      # noqa: BLE001 — нет достоверного итога
            fresh = self._store.get(vote.vote_id) or vote
            snapshot = dict(fresh.result or {})
            if snapshot.get("closed"):
                # Опрос уже закрыт Telegram (open_period): достоверный closed
                # update сохранён, stopPoll больше не нужен.
                logger.info("[shop-vote] poll already closed | vote=%s",
                            vote.vote_id)
                snapshot_total = int(snapshot.get("native_total", 0))
                return "", SimpleNamespace(
                    is_closed=True, total_voter_count=snapshot_total,
                    option_counts=snapshot.get("native_options")), False
            closes_at = int(getattr(fresh, "closes_at", 0) or 0)
            if closes_at > 0 and int(self._now()) >= closes_at:
                # Poll closed by its own timer; only our copy of the final
                # total is missing. Tally the recorded ballots instead of
                # inventing a poll failure (live defect VOTE-SELFCLOSE-01).
                logger.info("[shop-vote] poll self-closed; tallying recorded "
                            "ballots | vote=%s | error=%s",
                            vote.vote_id, exc.__class__.__name__)
                return "", SimpleNamespace(
                    is_closed=True, total_voter_count=None,
                    self_closed=True), False
            logger.warning("[shop-vote] stop_poll failed | vote=%s | "
                           "error=%s", vote.vote_id, exc.__class__.__name__)
            return "poll_unavailable", None, False
        if not bool(getattr(poll, "is_closed", True)):
            return "poll_not_closed", None, False
        return "", poll, True

    def record_poll_closed(self, poll_id: str, *, native_total: int,
                           native_options: Sequence[int] | None = None
                           ) -> bool:
        """Достоверный ``poll`` update с ``is_closed`` от Telegram.

        Uses the store's durable spooled path when available so a SQLite lock
        does not drop the closed snapshot or block the event loop; falls back
        to the existing lookup/write for minimal test stores.
        """
        normalized = None
        if native_options is not None:
            try:
                values = list(native_options)
                if (len(values) == 2
                        and all(not isinstance(v, bool) and int(v) >= 0
                                for v in values)):
                    normalized = [int(v) for v in values]
            except (TypeError, ValueError):
                normalized = None
        updater = getattr(self._store, "record_poll_closed_update", None)
        if callable(updater):
            if normalized is None:
                return bool(updater(
                    str(poll_id or ""), native_total=int(native_total)))
            return bool(updater(
                str(poll_id or ""), native_total=int(native_total),
                native_options=normalized))
        vote = self._store.find_by_poll(str(poll_id or ""))
        if vote is None:
            return False
        if vote.state not in (VOTE_OPEN, VOTE_FINALIZING):
            return False
        if normalized is None:
            return self._store.record_poll_closed(
                vote.vote_id, native_total=int(native_total))
        return self._store.record_poll_closed(
            vote.vote_id, native_total=int(native_total),
            native_options=normalized)

    async def _tally(self, vote: VoteRecord, ballots: Sequence[votes.Ballot]
                     ) -> tuple[dict, str]:
        document = self._verified_policy(vote)
        single_rule = bool(vote.intent.get("single_rule"))
        if document is not None:
            fixed = conditions.limits_from_policy(document)
            frozen_quorum = (0 if single_rule
                             else int(fixed.get("quorum") or 0))
            frozen_threshold = dict(fixed.get("threshold") or {})
            frozen_electorate = (document.get("electorate")
                                 if isinstance(document.get("electorate"),
                                               Mapping) else {})
            frozen_eligible = frozen_electorate.get("eligible_voters")
        else:
            # No fixation record: the only truthful rule is the single
            # deterministic majority. The mutable configured quorum is not
            # consulted for a new or old unfixed row.
            frozen_quorum = 0
            frozen_threshold = {"numerator": 1, "denominator": 2,
                                "comparison": "strictly_greater"}
            frozen_eligible = None
            document = None
        bot_id = getattr(self._bot, "id", None)
        if bot_id is None:
            me = getattr(self._bot, "me", None)
            bot_id = getattr(me, "id", None)
        eligible: list[int] = []
        yes = no = 0
        # Frozen-voter evidence: an account that joined after opens_at (or
        # left and returned during the open vote) must not capture the poll.
        # Only durable join events are evidence; absence of an event never
        # strips a legitimate quiet voter.
        joined_after_start: set[int] = set()
        events_reader = getattr(self._store, "events", None)
        if callable(events_reader):
            try:
                vote_events = events_reader(vote.vote_id) or ()
            except Exception:      # noqa: BLE001 — audit store unavailable
                vote_events = ()
            opens_at = int(getattr(vote, "opens_at", 0) or 0)
            for event in vote_events:
                if not isinstance(event, Mapping):
                    continue
                if str(event.get("action") or "") != "member_joined":
                    continue
                try:
                    at = int(event.get("at") or 0)
                except (TypeError, ValueError):
                    at = 0
                if opens_at > 0 and at < opens_at:
                    continue
                detail = str(event.get("detail") or "")
                for part in detail.split(";"):
                    key, _, value = part.partition("=")
                    if key.strip() == "user":
                        try:
                            joined_after_start.add(int(value))
                        except (TypeError, ValueError):
                            pass
        excluded_joined_after_start = 0
        for ballot in ballots:
            user_id = int(ballot.user_id)
            if bot_id is not None and user_id == int(bot_id):
                continue
            try:
                member = await self._bot.get_chat_member(
                    chat_id=int(vote.chat_id), user_id=user_id)
            except Exception:      # noqa: BLE001 — неполные данные = отказ
                logger.warning("[shop-vote] voter membership failed | "
                               "vote=%s", vote.vote_id, exc_info=True)
                return {}, "membership_unverified"
            status = str(getattr(getattr(member, "status", ""), "value",
                                 getattr(member, "status", "")) or "")
            if status in ("creator", "administrator", "member"):
                pass
            elif status == "restricted" and bool(
                    getattr(member, "is_member", False)):
                pass
            else:
                continue
            voter = getattr(member, "user", None)
            if voter is not None and bool(getattr(voter, "is_bot", False)):
                # Голос другого бота не является голосом участника.
                continue
            if user_id in joined_after_start:
                excluded_joined_after_start += 1
                continue
            eligible.append(user_id)
            if ballot.choice == OPTION_YES:
                yes += 1
            elif ballot.choice == OPTION_NO:
                no += 1
        valid = yes + no
        eligible_voters: int | None = None
        if document is not None:
            # Frozen v60 conditions never move after publication and never use
            # floating point/rounding.
            effective = int(frozen_quorum)
            quorum_source = "policy"
            if effective <= 0:
                # New-contract quorum-free poll: the sole decision rule is the
                # deterministic server majority (no threshold, no quorum).
                # The population is never recounted here; the frozen document
                # and the valid ballots are the only facts that decide.
                outcome = conditions.decide_outcome(yes, no)
                approved = outcome == conditions.OUTCOME_APPROVED
                quorum_met = True
                if approved:
                    tally_reason = ""
                elif outcome == conditions.OUTCOME_NO_VOTES:
                    tally_reason = "no_votes"
                elif outcome == conditions.OUTCOME_TIE:
                    tally_reason = "tie"
                else:
                    tally_reason = "vote_not_passed"
                frozen = (frozen_eligible
                          if isinstance(frozen_eligible, int) else None)
            else:
                # Legacy frozen row (created before the deterministic contract):
                # honour its agreed quorum/threshold unchanged.  Its live
                # electorate read is the historical fallback, not a new rule.
                eligible_voters = await moderation.count_eligible_voters(
                    self._bot, chat_id=int(vote.chat_id))
                quorum_met = valid >= effective
                threshold_met = conditions.approval_holds(
                    frozen_threshold, yes, no)
                approved = bool(quorum_met and threshold_met)
                if approved:
                    tally_reason = ""
                elif not quorum_met:
                    tally_reason = "quorum_short"
                elif yes == no:
                    tally_reason = "tie"
                else:
                    tally_reason = "vote_not_passed"
                frozen = (frozen_eligible
                          if isinstance(frozen_eligible, int)
                          else eligible_voters)
        else:
            # No fixation record (new row or an older unfixed row): the only
            # truthful rule is the single deterministic majority.
            effective = 0
            quorum_source = "single_rule"
            outcome = conditions.decide_outcome(yes, no)
            approved = outcome == conditions.OUTCOME_APPROVED
            quorum_met = True
            frozen = None
            if approved:
                tally_reason = ""
            elif outcome == conditions.OUTCOME_NO_VOTES:
                tally_reason = "no_votes"
            elif outcome == conditions.OUTCOME_TIE:
                tally_reason = "tie"
            else:
                tally_reason = "vote_not_passed"
        result = {"yes": yes, "no": no, "valid": valid,
                  "eligible": len(eligible),
                  "approval": frozen_threshold,
                  "approved": bool(approved),
                  "excluded_joined_after_start":
                      int(excluded_joined_after_start)}
        if not single_rule and (document is None
                                or int(frozen_quorum) > 0):
            # Historical legacy rows keep their old result payload.
            result.update({
                "eligible_voters": frozen,
                "configured_quorum": int(frozen_quorum),
                "quorum": int(effective),
                "quorum_source": quorum_source,
            })
        return result, tally_reason

    # ── outcomes ───────────────────────────────────────────────────────
    def _verified_policy(self, vote: VoteRecord) -> dict | None:
        """Frozen conditions or ``None`` for an explicitly legacy row."""
        if not conditions.is_v60(vote):
            return None
        document = self._store.load_verified_policy(vote)
        if document is None:
            return None
        if document.get("proposal_id") not in (None, "", vote.vote_id):
            return None
        linkage = document.get("order_ref")
        if isinstance(linkage, Mapping):
            if linkage.get("order_id") not in (None, "", vote.order_id):
                return None
            if linkage.get("grant_id") not in (None, "", vote.grant_id):
                return None
        return document

    def _decision_mode(self, vote: VoteRecord) -> str:
        mode = decision_mode_of(vote.intent)
        if mode == DECISION_POLL:
            mode = decision_mode_of(vote.result)
        return mode

    async def _fail_undecidable(self, vote: VoteRecord, *, reason: str,
                                result: Mapping[str, Any]) -> None:
        """VOTE_FAILED for a v60 outcome that could not be determined.

        ``_reject`` is the "vote did not pass" path; an unproven total or
        missing fixation record is a system failure and must not be announced
        as a lost vote.  Refund follows ``SYSTEM_DELIVERY_FAILURE``.
        """
        if not await self._store_write("transition",
                vote.vote_id, expected=(VOTE_FINALIZING,),
                state=VOTE_FAILED,
                result=self._pending_result(result, vote),
                failure_reason=reason):
            return
        await self._store_write("record_event", vote.vote_id, "failed", actor="system",
                                 detail=reason)
        await self._grants.revoke_grant(vote.grant_id, reason)
        await self._cleanup_poll(vote)
        order = _order_of(self._orders, vote.order_id)
        if order is not None:
            release = getattr(self._orders.store,
                              "release_moderation_reservation", None)
            if vote.kind == KIND_MODERATION and callable(release):
                await asyncio.to_thread(release, order.order_id)
            # T14.13/§4.3: an undecidable outcome is a system failure, not a
            # lost vote.  It goes to the refund-attention lane (no automatic
            # double refund); the admin/reconciliation path owns the money.
            await asyncio.to_thread(self._refund,
                order, scenario=RefundScenario.SYSTEM_DELIVERY_FAILURE,
                reason=reason, attention=True)
            order = _order_of(self._orders, vote.order_id) or order
            tail = self._refund_phrase(order)
            await self._announce_terminal(
                vote, "Не удалось достоверно завершить голосование. "
                      f"{tail}".strip())

    async def _reject(self, vote: VoteRecord, *, reason: str,
                      result: Mapping[str, Any]) -> None:
        if not await self._store_write("transition",
                vote.vote_id, expected=(VOTE_FINALIZING,),
                state=VOTE_REJECTED,
                result=self._pending_result(result, vote),
                failure_reason=reason):
            return
        await self._store_write("record_event", vote.vote_id, "rejected", actor="system",
                                 detail=reason)
        order = _order_of(self._orders, vote.order_id)
        release = getattr(self._orders.store,
                          "release_moderation_reservation", None)
        if order is not None and callable(release):
            await asyncio.to_thread(release, order.order_id)
        await self._cleanup_poll(vote)
        owner_mode = (self._decision_mode(vote)
                      == DECISION_OWNER_CONFIRMATION)
        # Every negative moderation outcome voids the purchased grant.  The
        # real grant store is idempotent (already-revoked is a no-op), and the
        # terminal vote transition above prevents a second revocation on a
        # repeated finalize.  Owner-confirmation keeps its specific reason.
        if vote.kind == KIND_MODERATION or owner_mode:
            revoke_reason = ("owner_rejected" if owner_mode
                             else str((result or {}).get("reason")
                                      or reason or "vote_rejected"))
            await self._grants.revoke_grant(vote.grant_id, revoke_reason)
        order = _order_of(self._orders, vote.order_id)
        yes = int(result.get("yes", 0) or 0)
        no = int(result.get("no", 0) or 0)
        # Only a real tally may be announced as numbers. When the outcome
        # could not be determined (poll state unknown, incomplete ballots,
        # unverifiable membership) recorded ballots must never be reported as
        # "0 за, 0 против" (live defect VOTE-SELFCLOSE-01 wording).  A
        # mismatch-invariant reject has a proven outcome but no verified
        # eligible vote split, so it also must not print invented numbers.
        tallied = ("approved" in result
                   and bool(result.get("tally_verified", True)))
        outcome_only = bool(result.get("outcome_verified"))
        if order is not None:
            free = (order.payment is None and order.quote is not None
                    and int(order.quote.actual_price_xtr) <= 0)
            undecidable = reason in (
                "incomplete_ballots", "membership_unverified",
                "poll_unavailable", "poll_not_closed", "policy_unavailable")
            if undecidable:
                # The service was not delivered and the outcome is not
                # proven: system refund + attention, not "vote lost".
                await asyncio.to_thread(self._refund,
                    order, scenario=RefundScenario.SYSTEM_DELIVERY_FAILURE,
                    reason=f"vote_{reason}", attention=False)
                order = _order_of(self._orders, vote.order_id) or order
                tail = self._refund_phrase(order)
                lead = "Не удалось достоверно определить итог голосования."
                await self._announce_terminal(vote, f"{lead} {tail}")
                return
            if vote.kind == KIND_MODERATION:
                # Для бесплатного заказа _refund безопасно отменяет его без
                # обещания возврата Stars.
                await asyncio.to_thread(self._refund, order, scenario=RefundScenario.
                             MODERATION_VOTE_NOT_PASSED,
                             reason="moderation_vote_not_passed")
                order = _order_of(self._orders, vote.order_id) or order
                refund_phrase = self._refund_phrase(order)
                if owner_mode:
                    lead = ("Владелец группы отклонил действие."
                            if reason == "owner_rejected" else
                            "Владелец группы не подтвердил действие.")
                    tail = f"Действие не выполнено. {refund_phrase}"
                    await self._announce_terminal(vote, f"{lead} {tail}")
                else:
                    tail = f"Действие не выполнено. {refund_phrase}"
                    if tallied:
                        await self._announce_terminal(
                            vote, f"{self._vote_outcome_lead(yes, no, result)} "
                                  f"{tail}")
                    elif outcome_only:
                        await self._announce_terminal(
                            vote, f"Голосование не прошло. {tail}")
                    else:
                        await self._announce_terminal(
                            vote, "Не удалось достоверно определить итог "
                                  f"голосования. {tail}")
            else:
                # §8.1: проигрыш корректно опубликованного голосования по
                # личности сам по себе не возвращается.
                decision = decide_refund(
                    RefundScenario.COLLECTIVE_VOTE_LOST, order)
                await self._store_write("record_event",
                    vote.vote_id, "no_refund", actor="system",
                    detail=decision.reason.value)
                if owner_mode:
                    lead = ("Владелец группы отклонил действие."
                            if reason == "owner_rejected" else
                            "Владелец группы не подтвердил действие.")
                    tail = ("Новая личность не применена." if free else
                            "Новая личность не применена; оплата не "
                            "возвращается по условиям товара.")
                    await self._announce_terminal(vote, f"{lead} {tail}")
                else:
                    tail = ("Новая личность не применяется." if free else
                            "Новая личность не применяется; оплата не "
                            "возвращается по условиям товара.")
                    if tallied:
                        await self._announce_terminal(
                            vote, f"{self._vote_outcome_lead(yes, no, result)} "
                                  f"{tail}")
                    elif outcome_only:
                        await self._announce_terminal(
                            vote, f"Голосование не прошло. {tail}")
                    else:
                        await self._announce_terminal(
                            vote, "Не удалось достоверно определить итог "
                                  f"голосования. {tail}")

    def _validity_expired(self, vote: VoteRecord) -> bool:
        if not conditions.is_v60(vote):
            return False
        valid_until = vote.valid_until
        return bool(valid_until) and int(self._now()) > int(valid_until)

    async def _execute_approved(self, vote: VoteRecord,
                                result: Mapping[str, Any]) -> bool:
        if self._validity_expired(vote):
            # A short-lived proposal that waited through a long idle/restart
            # is not executed hours later; the paid action is refunded.
            await self._fail_execution(
                vote, "proposal_expired", result,
                refund_scenario=RefundScenario.PROPOSAL_EXPIRED,
                refund_reason_override=RefundReason.PROPOSAL_EXPIRED)
            return False
        # Owner contract: no paid effect before the poll pin is confirmed.
        # The check runs before the grant is consumed or any external call.
        if self._decision_mode(vote) == DECISION_POLL \
                and not await self._ensure_pinned(vote):
            await self._fail_execution(
                vote, "pin_unconfirmed", result,
                refund_scenario=RefundScenario.SYSTEM_DELIVERY_FAILURE)
            return False
        action_ref = f"{VOTE_REF_PREFIX}{vote.vote_id}:execute"
        registered = await self._grants.register_managed_action(
            action_ref, vote.grant_id, vote.scope_key)
        if not registered:
            await self._fail_execution(vote, "managed_action_unavailable",
                                       result)
            return False
        gate_ok, gate_reason = await self._grants.managed_action_gate(
            action_ref, vote.scope_key)
        if not gate_ok:
            await self._fail_execution(
                vote, f"gate:{gate_reason or 'denied'}", result)
            return False
        consumed = await self._grants.consume_for_action(
            vote.grant_id, f"{VOTE_REF_PREFIX}{vote.vote_id}:execute")
        if consumed is None or not bool(getattr(consumed, "ok", False)):
            reason = str(getattr(consumed, "reason_code", "") or "denied")
            await self._fail_execution(vote, f"grant:{reason}", result)
            return False
        # Durable marker BEFORE the external effect: после рестарта
        # незавершённое исполнение не повторяется вслепую (attention).
        if not await self._store_write("transition",
                vote.vote_id, expected=(VOTE_APPROVED,),
                state=VOTE_EXECUTING, result=dict(result)):
            return False
        await self._store_write("record_event", vote.vote_id, "executing", actor="system")
        now = self._now()
        if vote.kind == KIND_PERSONALITY:
            return await self._apply_personality(vote, result, now)
        return await self._apply_moderation(vote, result, now)

    async def _apply_moderation(self, vote: VoteRecord,
                                result: Mapping[str, Any], now: int, *,
                                allow_pending_reclaim: bool = False,
                                until_override: int | None = None) -> bool:
        current = self._store.get(vote.vote_id)
        if current is not None and current.state == VOTE_EXECUTED:
            # Heal a delivery record that failed after the durable executed
            # transition, but a repeated execution is never a new effect.
            await asyncio.to_thread(self._complete_delivery, current, current.execution_ref)
            # The durable executed transition is proof that this exact
            # operation finished.  A crash before the executor's ``finally``
            # must not leave its resource reservation armed forever; only this
            # proven owner is released, never an unproven unknown one.
            await moderation.finalize_proven_reservations(
                self._db, now=int(self._now()),
                operation_key=f"vote:{current.vote_id}:moderation")
            return False
        if current is None or current.state != VOTE_EXECUTING:
            return False
        execution_intent = dict(vote.intent)
        document = self._verified_policy(vote)
        if document is not None:
            effect = (document.get("effect")
                      if isinstance(document.get("effect"), Mapping) else {})
            target = (document.get("target")
                      if isinstance(document.get("target"), Mapping) else {})
            canonical = {
                "capability": str(effect.get("capability") or ""),
                "duration_seconds": effect.get("duration_seconds"),
                "indefinite": bool(effect.get("indefinite")),
                "cadence": effect.get("cadence"),
                "match_media": effect.get("match_media"),
                "schedule": effect.get("schedule"),
                "effect_duration_seconds": effect.get("effect_duration_seconds"),
                "target_user_id": target.get("user_id"),
                "target_message_id": target.get("message_id"),
            }
            mirror = {
                "capability": str(vote.intent.get("capability") or ""),
                "duration_seconds": vote.intent.get("duration_seconds"),
                "indefinite": bool(vote.intent.get("indefinite")),
                "cadence": vote.intent.get("cadence"),
                "match_media": vote.intent.get("match_media"),
                "schedule": vote.intent.get("schedule"),
                "effect_duration_seconds": vote.intent.get(
                    "effect_duration_seconds"),
                "target_user_id": vote.intent.get("target_user_id"),
                "target_message_id": vote.intent.get("message_id"),
            }
            if canonical != mirror:
                await self._fail_execution(
                    vote, "policy_effect_mismatch", result)
                return False
            execution_intent.update(canonical)
        try:
            intent = moderation.validate_frozen_intent(execution_intent)
        except moderation.IntentError as exc:
            await self._fail_execution(vote, exc.reason_code, result)
            return False
        needs_restrict, needs_delete = moderation.capability_needs(
            intent.capability)
        affected = intent.capability
        reverse_cap = {moderation.CAP_UNMUTE: moderation.CAP_MUTE,
                       moderation.CAP_UNBAN: moderation.CAP_BAN}.get(affected)
        if reverse_cap:
            affected = reverse_cap
        lock_target = (int(intent.target_user_id)
                       if intent.target_user_id is not None
                       else int(intent.target_message_id or 0))
        operation = f"vote:{vote.vote_id}:moderation"
        from services import obligation_model as obligations
        prior = await moderation._read_effect(
            self._db, obligations.effect_key(operation, -1, -1))
        resume_pending = False
        if prior is not None:
            state = str(prior.get("state") or "")
            recovered = None
            if state in ("unknown", "applied", "pending"):
                recovered = await moderation.reconcile_execution(
                    self._bot, self._db, operation_key=operation,
                    chat_id=int(vote.chat_id), now=int(self._now()))
            if recovered is not None:
                import json
                desired = json.loads(prior.get("desired_json") or "{}")
                if desired.get("indefinite"):
                    authority = await self._moderation_authority(
                        vote, _order_of(self._orders, vote.order_id))
                    if authority is not None:
                        await moderation._ensure_indefinite_obligation(
                            self._db, authority=authority,
                            intent=execution_intent, now=int(self._now()))
                return await self._finish_moderation(
                    vote, result, recovered, execution_intent,
                    desired.get("logical_end"),
                    int(desired.get("logical_start") or self._now()))
            if state == "pending":
                # A pending journal row is only safe to resume when its
                # durable pre-arm reservation is still ``pending`` (or absent):
                # ``arm_moderation_resource`` moves it to ``unknown`` right
                # before the native call. An armed ``unknown`` reservation
                # means the request may have reached Telegram -> reconcile
                # above or stay attention, never blind-retry.
                reservation_states = (
                    await moderation.execution_reservation_states(
                        self._db, chat_id=int(vote.chat_id),
                        user_id=intent.target_user_id,
                        message_id=intent.target_message_id,
                        operation_key=operation)
                    if callable(getattr(moderation,
                                        "execution_reservation_states", None))
                    else [])
                if "unknown" in reservation_states:
                    await self._hold_unknown_moderation(vote)
                    return False
                # Only a recovering/stale executor may reclaim its own old
                # pending reservation; a fresh duplicate execution is still
                # refused by the state/CAS boundaries.
                if not allow_pending_reclaim:
                    await self._hold_unknown_moderation(vote)
                    return False
                resume_pending = True
            elif state in ("failed", "reverted", "superseded"):
                # The durable journal proves this operation is terminal
                # (failed pre-send or superseded/reverted by a newer
                # legitimate operation). Never re-execute/overwrite the newer
                # outcome; settle the vote honestly (manual attention only
                # when the old action may have taken effect before reversal).
                await self._fail_execution(
                    vote, f"effect_{state}", result,
                    attention=(state != "failed"))
                return False
            else:
                await self._hold_unknown_moderation(vote)
                return False
        async with self._moderation_lock(
                chat_id=int(vote.chat_id), target_id=lock_target,
                capability=affected):
            guard = await moderation.claim_execution(
                self._db, chat_id=int(vote.chat_id),
                user_id=intent.target_user_id,
                message_id=intent.target_message_id,
                operation_key=operation, now=int(self._now()),
                reclaim_pending=bool(resume_pending))
            if guard is None:
                # A crash may leave a completed operation's reservation armed
                # (unknown) even though its durable effect is terminal.  Free
                # only reservations whose own operation is proven terminal and
                # retry once; a genuinely uncertain reservation stays held, so
                # the defer below remains the honest path.
                released = await moderation.finalize_proven_reservations(
                    self._db, now=int(self._now()),
                    chat_id=int(vote.chat_id),
                    user_id=intent.target_user_id,
                    message_id=intent.target_message_id)
                if released:
                    guard = await moderation.claim_execution(
                        self._db, chat_id=int(vote.chat_id),
                        user_id=intent.target_user_id,
                        message_id=intent.target_message_id,
                        operation_key=operation, now=int(self._now()))
            if guard is None:
                own = await moderation.resolve_own_reservation(
                    self._db, chat_id=int(vote.chat_id),
                    user_id=intent.target_user_id,
                    message_id=intent.target_message_id,
                    operation_key=operation, now=int(self._now()))
                if own is not None:
                    if own.ok or own.effect_state in ("pending", "unknown"):
                        # The armed reservation proves a previous attempt may
                        # have reached Telegram: attention/reconcile only.
                        await self._hold_unknown_moderation(vote)
                    else:
                        await self._fail_execution(vote, own.reason, result)
                    return False
            if guard is None:
                # Another proven operation still owns this target. Defer
                # durably; recovery resumes this order instead of treating
                # a never-started attempt as an unknown external outcome.
                await self._store_write("transition",
                    vote.vote_id, expected=(VOTE_EXECUTING,),
                    state=VOTE_EXECUTING,
                    result={**dict(result), "execution_deferred": True})
                await self._store_write("record_event", vote.vote_id, "execution_deferred",
                                         actor="system", detail="resource_busy")
                return False
            try:
                return await self._apply_moderation_locked(
                    vote, result, intent=intent,
                    execution_intent=execution_intent,
                    needs_restrict=needs_restrict, needs_delete=needs_delete,
                    resource_guard=guard,
                    allow_consumed_pending_resume=bool(resume_pending),
                    until_override=until_override)
            finally:
                current = self._store.get(vote.vote_id)
                await moderation.release_execution(
                    self._db, guard,
                    known=bool(current and current.state == VOTE_EXECUTED),
                    now=int(self._now()))

    async def _schedule_periodic_moderation(
            self, *, vote: VoteRecord, authority, intent,
            trigger: Mapping[str, Any], now: int,
            resource_key: str, logical_end: int | None = None) -> str:
        """Create the existing durable directive for a paid periodic effect.

        The purchased ``duration_seconds`` is the obligation term; one
        occurrence applies ``effect_duration_seconds``. The directive runner
        executes the one-shot moderation step at each trigger occurrence. No
        second scheduler or executor is introduced.
        """
        if self._db is None or authority is None:
            return ""
        from services import managed_directives as md
        capability = str(getattr(intent, "capability", "") or "")
        user_id = int(getattr(intent, "target_user_id", 0) or 0)
        effect_seconds = int(getattr(intent, "effect_duration_seconds", 0) or 0)
        term_seconds = int(getattr(intent, "duration_seconds", 0) or 0)
        if not capability or not user_id or effect_seconds <= 0 \
                or term_seconds <= 0:
            return ""
        # The schedule is bounded by the *effective logical end*: an existing
        # compatible restriction is accumulated (max(current, now) + term),
        # so fragmenting periodic purchases cannot shorten the final term.
        expires = int(logical_end) if logical_end is not None \
            and int(logical_end) > int(now) else int(now) + term_seconds
        targets = dict(getattr(authority, "target", None) or {})
        targets.update({
            "kind": "moderation_periodic",
            "capability": capability,
            "target_user_id": user_id,
            "effect_duration_seconds": effect_seconds,
            "resource_key": str(resource_key),
            "grant_capability": str(
                getattr(authority, "capability", "") or
                "shop_moderation_action"),
            "basis": str(getattr(authority, "basis", "") or ""),
            "schedule": dict(trigger),
        })
        order = _order_of(self._orders, vote.order_id)
        source_text = ""
        quote = getattr(order, "quote", None) if order is not None else None
        if quote is not None:
            terms = getattr(quote, "terms", None) or {}
            if isinstance(terms, Mapping):
                source_text = str(terms.get("proposal_text") or "")
        try:
            created = await md.create_directive(
                self._db, owner_user_id=int(vote.buyer_user_id),
                chat_id=int(vote.chat_id),
                steps=[{"action": "moderation"}],
                trigger=dict(trigger), grant_id=str(authority.grant_id),
                grant_generation=int(authority.grant_generation),
                source_text=source_text,
                source_kind=md.SOURCE_SHOP_ORDER, order_id=vote.order_id,
                # One transient occurrence failure must not kill the paid
                # recurring obligation; the existing runner advances to the
                # next occurrence and keeps the directive active. Unresolved
                # outcomes still persist the unknown/attention fact.
                limits={"stop_on_failure": False},
                targets=targets, starts_at=int(now),
                expires_at=expires,
                idempotency_key=f"moderation-periodic:{vote.vote_id}",
                obligation_id=str(getattr(authority, "obligation_id", "") or ""),
                actor_source="shop", now=int(now))
        except Exception:      # noqa: BLE001 — no directive = fail closed
            logger.warning("[shop-vote] periodic moderation schedule failed | "
                           "vote=%s", vote.vote_id, exc_info=True)
            return ""
        if not created.ok or created.directive is None:
            if created.directive is not None \
                    and str(created.reason_code or "") \
                    == md.REASON_DIRECTIVE_IDEMPOTENCY_CONFLICT:
                # The same vote already created its directive (crash between
                # create and the terminal transition).  The idempotency key
                # is vote-scoped, so this is the one authoritative schedule.
                return str(created.directive.directive_id)
            logger.warning("[shop-vote] periodic moderation refused | vote=%s "
                           "| reason=%s", vote.vote_id,
                           created.reason_code or "-")
            return ""
        return str(created.directive.directive_id)

    async def _apply_moderation_locked(
            self, vote: VoteRecord, result: Mapping[str, Any], *,
            intent, execution_intent: Mapping[str, Any],
            needs_restrict: bool, needs_delete: bool,
            resource_guard: str = "",
            allow_consumed_pending_resume: bool = False,
            until_override: int | None = None) -> bool:
        """Read-classify-execute under the per-resource lock.

        The actual Telegram state is re-read here, after every earlier network
        round-trip, and the pure ``interaction.classify`` decision (the same
        state machine the focused tests exercise) owns accumulation,
        cancellation, overrides and no-effect repeats.  The executor then
        applies exactly that decision through the single effect-authority /
        journal boundary.
        """
        from services import moderation_interaction as interaction
        affected = intent.capability
        reverse_cap = interaction.REVERSE_ACTIONS.get(affected)
        if reverse_cap:
            affected = reverse_cap
        allow_absent = bool(
            intent.capability in moderation.ABSENCE_TOLERANT_CAPABILITIES
            or intent.capability in interaction.REVERSE_ACTIONS)
        facts = await moderation.verify_target(
            self._bot, chat_id=int(vote.chat_id),
            user_id=intent.target_user_id, needs_restrict=needs_restrict,
            needs_delete=needs_delete, buyer_user_id=int(vote.buyer_user_id),
            reverse=intent.capability in interaction.REVERSE_ACTIONS,
            allow_banned=intent.capability == moderation.CAP_BAN,
            capability=intent.capability, allow_absent=allow_absent)
        if not facts.ok:
            # Цель/права изменились после голосования: санкция не исполняется,
            # модерация возвращает оплату (§7.6/§7.4).  Use the shared
            # permanent-execution-failure boundary so grant, order, refund and
            # public result stay consistent (no approved/waiting claim).
            await self._fail_execution(
                vote, f"target:{facts.reason}", result,
                refund_scenario=RefundScenario.MODERATION_TARGET_UNAVAILABLE,
                refund_reason="moderation_target_unavailable")
            return False
        stored_username = str(
            getattr(intent, "target_username", "") or "").strip().lstrip("@")
        current_username = str(getattr(facts, "username", "") or "").strip().lstrip("@")
        if stored_username and stored_username.casefold() != \
                current_username.casefold():
            await self._fail_execution(
                vote, "target_identity_changed", result,
                refund_scenario=RefundScenario.MODERATION_TARGET_UNAVAILABLE,
                refund_reason="moderation_target_unavailable")
            return False
        # Ownership snapshot BEFORE the native read, so an operation committed
        # while Telegram is observed cannot enter this cleanup's bound.
        fence = await moderation.observe_moderation_resource(
            self._db, chat_id=int(vote.chat_id),
            user_id=int(intent.target_user_id or 0),
            capability=affected)
        state = await moderation.read_moderation_state(
            self._bot, chat_id=int(vote.chat_id),
            user_id=intent.target_user_id,
            message_id=intent.target_message_id, db=self._db,
            now=int(self._now()))
        if state is None:
            await self._fail_execution(
                vote, "membership_unverified", result, attention=True)
            return False
        state = await moderation.with_durable_term(
            self._db, state, chat_id=int(vote.chat_id),
            user_id=int(intent.target_user_id or 0),
            capability=affected, fence=fence, now=int(self._now()))
        send_now = int(self._now())
        absent_target = bool(
            getattr(facts, "absent", False) or not bool(state.member))
        decision = moderation.classify_intent(
            state, execution_intent, chat_id=int(vote.chat_id),
            user_id=intent.target_user_id, now=send_now,
            allow_absent=bool(allow_absent and absent_target))
        if not decision.ok:
            # A repeated/absent reverse or an already-deleted message is never
            # a paid effect.  This is the second check (the intake path checks
            # before the invoice); the state may have changed after payment.
            reason = decision.reason or decision.outcome
            await self._fail_execution(vote, reason, result)
            return False
        if intent.capability in interaction.REVERSE_ACTIONS:
            if not await moderation.reverse_has_shop_origin(
                    self._db, chat_id=int(vote.chat_id),
                    user_id=int(intent.target_user_id or 0),
                    capability=intent.capability, state=state,
                    now=send_now):
                await self._fail_execution(
                    vote, moderation.REASON_PROTECTED_RESTRICTION, result)
                return False
        indefinite = bool(decision.indefinite)
        finite = intent.capability in interaction.FINITE_ACTIONS
        if intent.capability in interaction.REVERSE_ACTIONS or indefinite:
            until_ts = None
        elif until_override is not None:
            # Restoration preserves the original approved end instead of
            # extending the term from the later restoration moment.
            until_ts = int(until_override)
        else:
            until_ts = decision.effective_until
            if intent.capability == moderation.CAP_DELETE_NEW:
                until_ts = send_now + int(intent.duration_seconds or 0)
        if finite and not indefinite and until_ts is not None \
                and until_ts - send_now < MODERATION_MIN_DURATION_SECONDS:
            # A legacy/frozen intent below the safe minimum must never be sent:
            # Telegram would turn it into a permanent restriction. Fail closed
            # and refund instead of applying a different term.
            await self._fail_execution(vote, "duration_too_short", result)
            return False
        if finite and not indefinite and until_ts is None:
            await self._fail_execution(vote, "duration_required", result)
            return False
        external = intent.capability in (
            moderation.CAP_MUTE, moderation.CAP_BAN, moderation.CAP_KICK,
            moderation.CAP_UNMUTE, moderation.CAP_UNBAN,
            moderation.CAP_DELETE_MESSAGE,
            moderation.CAP_MEDIA_RESTRICT, moderation.CAP_MEDIA_ALLOW)
        authority = None
        if indefinite or external:
            # Every external moderation effect — permanent, finite, reverse or
            # delete — passes the same approved effect-authority boundary and
            # its durable journal.  A lifecycle constructed without a durable
            # store (embedded/legacy unit fixture) has no journal to write; the
            # production lifecycle always receives the DatabaseService.
            has_store = bool(
                self._db is not None and (
                    getattr(self._db, "db", None) is not None
                    or hasattr(self._db, "execute")))
            journal_required = (has_store or indefinite
                                or intent.capability
                                in interaction.REVERSE_ACTIONS)
            if journal_required:
                authority = await self._moderation_authority(
                    vote, _order_of(self._orders, vote.order_id))
                if authority is None:
                    await self._fail_execution(
                        vote, "moderation_authority_unavailable", result)
                    return False
            if authority is not None and (
                    intent.capability
                    in moderation.ABSENCE_DEFERRABLE_CAPABILITIES):
                # Every restriction whose meaning survives absence owns its own
                # durable join guard (it re-verifies/reapplies on return); this
                # also avoids a duplicate non-triggered indefinite state row.
                import dataclasses as _dc
                gtarget = dict(authority.target)
                gtarget["deferred_guard"] = True
                authority = _dc.replace(authority, target=gtarget)
        exec_intent = dict(execution_intent)
        exec_intent["indefinite"] = bool(indefinite)
        if intent.capability in (moderation.CAP_MUTE, moderation.CAP_UNMUTE):
            preserved = await moderation.preserved_permissions_for(
                self._db, chat_id=int(vote.chat_id),
                user_id=int(intent.target_user_id or 0), state=state,
                now=send_now)
            if not preserved and intent.capability == moderation.CAP_MUTE:
                preserved = dict(state.send_permissions)
            exec_intent["preserved_permissions"] = dict(preserved)
        if intent.capability in (moderation.CAP_MEDIA_RESTRICT,
                                 moderation.CAP_MEDIA_ALLOW):
            preserved = await moderation.preserved_permissions_for(
                self._db, chat_id=int(vote.chat_id),
                user_id=int(intent.target_user_id or 0), state=state,
                now=send_now, capability=moderation.CAP_MEDIA_RESTRICT)
            if (decision.defer_until is not None
                    and intent.capability == moderation.CAP_MEDIA_RESTRICT):
                # The active full mute reports every media field false; it is
                # not the media restriction's truthful pre-effect baseline.
                # Deferred application captures the live post-mute baseline.
                exec_intent["refresh_preserved_on_apply"] = True
                if not preserved:
                    preserved = {}
            elif not preserved \
                    and intent.capability == moderation.CAP_MEDIA_RESTRICT:
                preserved = dict(state.send_permissions)
            exec_intent["preserved_permissions"] = dict(preserved)
        if intent.capability == moderation.CAP_DELETE_MESSAGE \
                and intent.target_message_id is not None:
            res_key = interaction.message_resource_key(
                int(vote.chat_id), int(intent.target_message_id))
        else:
            res_key = interaction.resource_key(
                int(vote.chat_id), int(intent.target_user_id or 0), affected)
        exec_intent["resource_key"] = res_key
        if intent.capability in (moderation.CAP_MEDIA_RESTRICT,
                                 moderation.CAP_MEDIA_ALLOW):
            try:
                exec_intent["restricted_fields"] = list(
                    moderation._intent_media_scope_fields(exec_intent))
            except Exception:      # noqa: BLE001 — invalid scope fails closed
                pass
        order = _order_of(self._orders, vote.order_id)
        if order is not None:
            from services import shop_claims
            try:
                shop_claims.assert_moderation_agreement(
                    order, self._orders.store, now=send_now)
            except shop_claims.ShopClaimError:
                await self._fail_execution(vote, "moderation_agreement_stale", result)
                return False
        if decision.defer_until is not None:
            # The classifier proved an independent remainder that starts only
            # after the stronger native restriction ends. Sending it now would
            # overwrite that restriction and reopen the target prematurely.
            return await self._finish_moderation_deferred(
                vote, result, intent=intent,
                execution_intent=exec_intent, until_ts=until_ts,
                send_now=send_now, authority=authority,
                reason="deferred_after_mute")
        periodic = getattr(intent, "schedule", None)
        if isinstance(periodic, Mapping) and periodic:
            # The durable directive is created before the terminal transition,
            # while the vote is still EXECUTING; the real scheduled/failed
            # outcome is then written by exactly one transition.
            outcome = moderation.ExecutionOutcome(
                True, ref="periodic_pending")
        else:
            confirm_applied = None
            outcome = await moderation.execute_capability(
                self._bot, chat_id=int(vote.chat_id), intent=exec_intent,
                until_ts=until_ts, authority=authority, db=self._db,
                now=int(send_now), resource_key=res_key,
                plan=(None if until_override is not None
                      else (decision.plan if decision.plan is not None
                            else None)),
                resource_guard=resource_guard,
                allow_consumed_pending_resume=allow_consumed_pending_resume,
                confirm_applied=confirm_applied)
        if (not outcome.ok
                and intent.capability
                in moderation.ABSENCE_DEFERRABLE_CAPABILITIES
                and outcome.reason in ("target_not_member",
                                       "target_absent_deferred")):
            return await self._finish_moderation_deferred(
                vote, result, intent=intent, execution_intent=exec_intent,
                until_ts=until_ts, send_now=send_now,
                authority=authority, reason=outcome.reason)
        if not outcome.ok:
            if (outcome.effect_state == "retryable"
                    or outcome.retry_after is not None
                    or outcome.reason == "telegram_retry_after"):
                await self._defer_moderation_retry(
                    vote, result, reason=outcome.reason,
                    retry_after=outcome.retry_after)
                return False
            if outcome.effect_state in ("pending", "unknown"):
                reconciled = await moderation.reconcile_execution(
                    self._bot, self._db,
                    operation_key=f"vote:{vote.vote_id}:moderation",
                    chat_id=int(vote.chat_id), now=int(self._now()))
                if reconciled is not None:
                    outcome = reconciled
                else:
                    await self._hold_unknown_moderation(vote)
                    return False
        if not outcome.ok:
            if (intent.capability
                    in moderation.ABSENCE_DEFERRABLE_CAPABILITIES
                    and outcome.reason in ("target_not_member",
                                           "target_absent_deferred")):
                return await self._finish_moderation_deferred(
                    vote, result, intent=intent,
                    execution_intent=exec_intent, until_ts=until_ts,
                    send_now=send_now, authority=authority,
                    reason=outcome.reason)
            if (intent.capability == moderation.CAP_BAN
                    and outcome.reason in ("effect_outcome_unknown",
                                           "telegram_failed")):
                # HTTP/transport outcome is not proof of a permanent ban.
                # Keep the same approved action as an active durable guard so
                # the real state is verified/reapplied rather than claiming
                # applied or losing the decision to a terminal failure.
                return await self._finish_moderation_deferred(
                    vote, result, intent=intent,
                    execution_intent=exec_intent, until_ts=until_ts,
                    send_now=send_now, authority=authority,
                    reason=outcome.reason)
            await self._fail_execution(vote, outcome.reason, result)
            return False
        if outcome.ok and outcome.admin_rights_snapshot:
            # The post-action announcement must know a temporary demotion
            # happened; the durable snapshot itself is in the restore
            # obligation and the main effect journal.
            exec_intent["admin_rights_snapshot"] = dict(
                outcome.admin_rights_snapshot)
        periodic_schedule = getattr(intent, "schedule", None)
        if (outcome.ok and authority is not None
                and intent.capability
                in moderation.ABSENCE_DEFERRABLE_CAPABILITIES
                and not (isinstance(periodic_schedule, Mapping)
                         and periodic_schedule)):
            from services import moderation_deferred
            guard_reason = ("applied_absent_guard" if absent_target
                            else "applied_guard")
            guard_logical_start = (
                int(decision.plan.logical_start)
                if decision.plan is not None else int(send_now))
            guard_id, guard_fail = (
                await moderation_deferred.create_deferred_directive(
                    self._db, authority=authority,
                    order_id=str(vote.order_id), vote_id=str(vote.vote_id),
                    chat_id=int(vote.chat_id),
                    owner_user_id=int(vote.buyer_user_id),
                    execution_intent=exec_intent, until_ts=until_ts,
                    reason=guard_reason, now=int(send_now),
                    logical_start=guard_logical_start))
            if not guard_id:
                logger.warning(
                    "[shop-vote] absent-target guard create failed | vote=%s | "
                    "reason=%s", vote.vote_id, guard_fail or "-")
                await self._fail_execution(
                    vote, guard_fail or "deferred_guard_create_failed", result)
                return False
            exec_intent["deferred_guard_directive_id"] = guard_id
        rule_id = ""
        if intent.capability == moderation.CAP_DELETE_NEW:
            rule = ModerationRule(
                rule_id=uuid.uuid4().hex, vote_id=vote.vote_id,
                order_id=vote.order_id, grant_id=vote.grant_id,
                chat_id=int(vote.chat_id),
                target_user_id=int(intent.target_user_id or 0),
                cadence=int(intent.cadence or 1), state=RULE_ACTIVE,
                activated_at=int(send_now),
                # 0 is the canonical no-expiry sentinel for an indefinite
                # standing rule; finite rules keep their exact end.
                expires_at=(0 if until_ts is None else int(until_ts)),
                match_media=str(getattr(intent, "match_media", "") or ""))
            created = await self._store_write("create_rule", rule)
            if not created:
                # Recovery by the immutable vote_id: a previous process may
                # have committed the rule just before a crash and before the
                # vote finalization. Reuse it with its counter, never create a
                # second order/rule.
                existing_rule = await self._store_write(
                    "rule_for_vote", vote.vote_id)
                if existing_rule is None:
                    await self._fail_execution(
                        vote, "rule_store_failed", result)
                    return False
                rule_id = str(existing_rule.rule_id)
            else:
                rule_id = rule.rule_id
            outcome = moderation.ExecutionOutcome(
                True, ref=f"rule:{rule_id}", rule_id=rule_id)
        if isinstance(periodic, Mapping) and periodic:
            # The durable directive is created while the vote is still
            # EXECUTING, then exactly one terminal transition carries the
            # final scheduled/failed fact and the public-result marker.
            return await self._finalize_periodic_moderation(
                vote, result, intent=intent,
                execution_intent=exec_intent, until_ts=until_ts,
                send_now=send_now, trigger=periodic,
                resource_key=str(res_key), expected_state=VOTE_EXECUTING,
                prepare=True)
        return await self._finish_moderation(
            vote, result, outcome, exec_intent, until_ts, send_now)

    def _execution_payload(self, result, exec_intent, until_ts, send_now, *,
                           effect_state: str, effect_ref: str,
                           periodic: bool = False,
                           failure_reason: str = "") -> dict[str, Any]:
        """Durable facts for exactly one effect outcome."""
        indefinite = bool(exec_intent.get("indefinite"))
        capability = str(exec_intent.get("capability") or "")
        effect_until = None
        term_seconds = None
        if not indefinite:
            effect_until = _int_or_none(until_ts)
            if effect_until is not None:
                term_seconds = max(0, int(effect_until) - int(send_now))
        payload = dict(result)
        payload.update({
            "effect_state": effect_state,
            "effect_capability": capability,
            "effect_indefinite": indefinite,
            "effect_applied_at": (None if periodic else int(send_now)),
            "effect_until": effect_until,
            "effect_term_seconds": term_seconds,
            "effect_periodic": bool(periodic),
            "effect_ref": str(effect_ref or ""),
        })
        if exec_intent.get("admin_rights_snapshot"):
            payload["admin_rights_snapshot"] = dict(
                exec_intent.get("admin_rights_snapshot") or {})
        if failure_reason:
            payload["failure_reason"] = str(failure_reason)
        return payload

    async def _prepare_periodic_moderation(
            self, vote, result, *, exec_intent, until_ts, send_now) -> bool:
        """Persist planned schedule facts before creating the directive."""
        prepared = self._execution_payload(
            result, exec_intent, until_ts, send_now,
            effect_state="pending", effect_ref="", periodic=True)
        prepared["effect_prepared_at"] = int(send_now)
        return bool(await self._store_write("transition",
            vote.vote_id, expected=(VOTE_EXECUTING,),
            state=VOTE_EXECUTING, result=prepared))

    async def _finalize_periodic_moderation(
            self, vote, result, *, intent, execution_intent, until_ts,
            send_now, trigger, resource_key,
            expected_state: str = VOTE_EXECUTING,
            prepare: bool = False) -> bool:
        """Create the durable directive, then make one terminal transition."""
        if prepare:
            if not await self._prepare_periodic_moderation(
                    vote, result, exec_intent=execution_intent,
                    until_ts=until_ts, send_now=send_now):
                return False
        order = _order_of(self._orders, vote.order_id)
        authority = await self._moderation_authority(vote, order)
        directive_id = await self._schedule_periodic_moderation(
            vote=vote, authority=authority, intent=intent,
            trigger=trigger, now=int(send_now),
            resource_key=str(resource_key), logical_end=until_ts)
        effect_ref = (f"directive:{directive_id}" if directive_id
                      else "periodic_failed")
        payload = self._execution_payload(
            result, execution_intent, until_ts, send_now,
            effect_state=("scheduled" if directive_id else "failed"),
            effect_ref=effect_ref, periodic=True,
            failure_reason=("" if directive_id
                            else "periodic_schedule_failed"))
        final_result = self._pending_result(payload, vote)
        resolution: dict[str, Any] = {}
        if expected_state == VOTE_EXECUTED:
            # Recovery of an old terminal-pending row: resolve from the
            # CURRENT public-result marker inside the store transaction.  A
            # stale caller snapshot must never overwrite a marker already
            # claimed or completed by a publisher.
            resolution = await self._store_write("resolve_pending_periodic",
                vote.vote_id, result=final_result,
                execution_ref=effect_ref)
            status = str(resolution.get("status") or "")
            if status in (votes.PERIODIC_RESOLVE_BUSY,
                          votes.PERIODIC_RESOLVE_ALREADY,
                          votes.PERIODIC_RESOLVE_MISSING):
                return False
        elif not await self._store_write("transition",
                vote.vote_id, expected=(expected_state,),
                state=VOTE_EXECUTED, result=final_result,
                execution_ref=effect_ref):
            return False
        await self._store_write("record_event",
            vote.vote_id,
            ("periodic_scheduled" if directive_id
             else "periodic_schedule_failed"),
            actor="system", detail=effect_ref)
        if not directive_id and order is not None:
            await asyncio.to_thread(
                self._record_attention, order, "periodic_schedule_failed")
        await self._cleanup_poll(vote)
        if expected_state == VOTE_EXECUTED:
            status = str(resolution.get("status") or "")
            if status == votes.PERIODIC_RESOLVE_SENT_EDIT:
                # The publisher already sent the pending text; update exactly
                # that message and never send a second one.
                await self._edit_public_result_if_sent(vote)
            elif status == votes.PERIODIC_RESOLVE_SENT_MISSING_ID:
                # A sent marker without a message id cannot be edited and must
                # not be silently re-sent.  Keep the durable fact for repair.
                await self._store_write("record_event",
                    vote.vote_id, "periodic_result_edit_skipped",
                    actor="system", detail="message_id_missing")
                logger.warning(
                    "[shop-vote] periodic result has no message id | vote=%s",
                    vote.vote_id)
            else:
                await self._announce_terminal(
                    vote,
                    ("Голосование прошло. Периодическое действие "
                     "запланировано; первый запуск произойдёт по расписанию."
                     if directive_id else
                     "Голосование прошло, но запланировать периодическое "
                     "действие не удалось. Требуется проверка."))
        else:
            await self._announce_terminal(
                vote,
                ("Голосование прошло. Периодическое действие запланировано; "
                 "первый запуск произойдёт по расписанию."
                 if directive_id else
                 "Голосование прошло, но запланировать периодическое действие "
                 "не удалось. Требуется проверка."))
        return True

    async def _finish_moderation_deferred(
            self, vote, result, *, intent, execution_intent, until_ts,
            send_now, authority, reason: str) -> bool:
        """Persist the durable deferred duty instead of cancelling an approval.

        A voluntary leave does not cancel a legitimately approved moderation
        action.  The existing directive/obligation runner owns the duty; the
        vote/order reflect the truth as delivered-with-pending-enforcement.
        """
        from services import moderation_deferred
        if authority is None:
            order = _order_of(self._orders, vote.order_id)
            authority = await self._moderation_authority(vote, order)
        directive_id, failure = await moderation_deferred.create_deferred_directive(
            self._db, authority=authority, order_id=str(vote.order_id),
            vote_id=str(vote.vote_id), chat_id=int(vote.chat_id),
            owner_user_id=int(vote.buyer_user_id),
            execution_intent=execution_intent, until_ts=until_ts,
            reason=str(reason or "target_absent"), now=int(send_now))
        if not directive_id:
            logger.warning(
                "[shop-vote] deferred obligation create failed | vote=%s | "
                "reason=%s", vote.vote_id, failure or "-")
            await self._fail_execution(
                vote, failure or "deferred_create_failed", result)
            return False
        # A newer authorized deferred obligation supersedes older same-target
        # same-capability duties (their term was already folded into this one
        # by the interaction classifier), and a ban dominates a pending mute.
        try:
            from services import managed_directives as md
            active = await md.list_directives(
                self._db, states=(md.STATE_ACTIVE,), limit=None)
            for existing in active or ():
                if existing.directive_id == directive_id:
                    continue
                other = (existing.targets
                         if isinstance(existing.targets, Mapping) else {})
                if str(other.get("kind") or "") not in (
                        "moderation_deferred", "moderation_indefinite",
                        "moderation_renewal", "moderation_periodic"):
                    continue
                if int(other.get("target_user_id") or 0) \
                        != int(intent.target_user_id or 0):
                    continue
                if int(other.get("chat_id") or existing.chat_id or 0) \
                        != int(vote.chat_id):
                    continue
                other_cap = str(other.get("capability") or "")
                superseded = (
                    other_cap == intent.capability
                    or (intent.capability == moderation.CAP_BAN
                        and other_cap == moderation.CAP_MUTE))
                if not superseded:
                    continue
                await md.cancel_directive(
                    self._db, existing.directive_id,
                    expected_generation=existing.generation,
                    actor_source="system",
                    reason="superseded_by_authorized_moderation",
                    now=int(send_now))
        except Exception:      # noqa: BLE001 — new obligation already durable
            logger.warning("[shop-vote] superseded deferred cleanup failed | "
                           "vote=%s", vote.vote_id, exc_info=True)
        payload = self._execution_payload(
            result, execution_intent, until_ts, send_now,
            effect_state="deferred",
            effect_ref=f"deferred:{directive_id}")
        payload["deferred_directive_id"] = str(directive_id)
        payload["deferred_reason"] = str(reason or "target_absent")
        final_result = self._pending_result(payload, vote)
        if not await self._store_write(
                "transition", vote.vote_id, expected=(VOTE_EXECUTING,),
                state=VOTE_EXECUTED, result=final_result,
                execution_ref=f"deferred:{directive_id}"):
            return False
        await self._store_write(
            "record_event", vote.vote_id, "executed_deferred", actor="system",
            detail=f"directive={directive_id};reason={reason or 'target_absent'}")
        await asyncio.to_thread(
            self._complete_delivery, vote, f"deferred:{directive_id}")
        await self._cleanup_poll(vote)
        absent_reasons = ("target_not_member", "target_absent_deferred")
        if str(reason or "") in absent_reasons:
            if self._decision_mode(vote) == DECISION_OWNER_CONFIRMATION:
                await self._announce_terminal(
                    vote,
                    "Действие подтверждено владельцем. Участник сейчас "
                    "отсутствует, поэтому ограничение применится сразу после "
                    "его возвращения.")
            else:
                await self._announce_terminal(
                    vote,
                    "Решение принято. Участник сейчас отсутствует, поэтому "
                    "ограничение применится сразу после его возвращения.")
        elif str(reason or "") == "deferred_after_mute":
            await self._announce_terminal(
                vote,
                "Решение принято. Сейчас действует мут; запрет медиа "
                "начнёт действовать после окончания мута и не откроет "
                "текст раньше срока.")
        else:
            # A successful HTTP response that did not prove the native state
            # is not the same as an absent participant.  Say what is true:
            # the obligation is retained and checked again.
            await self._announce_terminal(
                vote,
                "Решение принято. Telegram пока не подтвердил ограничение; "
                "бот сохранил его и повторит проверку.")
        return True

    async def _finish_moderation(self, vote, result, outcome, exec_intent,
                                  until_ts, send_now, *,
                                  schedule_renewal: bool = True) -> bool:
        execution_result = self._execution_payload(
            result, exec_intent, until_ts, send_now,
            effect_state="applied", effect_ref=str(outcome.ref or ""))
        if not await self._store_write("transition",
                vote.vote_id, expected=(VOTE_EXECUTING,),
                state=VOTE_EXECUTED,
                result=self._pending_result(execution_result, vote),
                execution_ref=outcome.ref):
            return False
        await self._store_write("record_event", vote.vote_id, "executed", actor="system",
                                 detail=outcome.ref)
        # Settle the already-paid moderation contribution against the existing
        # claim registry only after the proven external effect. This is the
        # same delivery transaction contract as every other moderation effect;
        # no second executor or price path is introduced.
        order = _order_of(self._orders, vote.order_id)
        if order is not None:
            try:
                await asyncio.to_thread(self._settle_moderation_commerce, vote, order)
            except Exception:      # noqa: BLE001 — effect already applied
                logger.warning("[shop-vote] moderation settlement failed | "
                               "vote=%s", vote.vote_id, exc_info=True)
                await self._store_write("record_event",
                    vote.vote_id, "settlement_deferred", actor="system",
                    detail="claim_store_unavailable")
                await asyncio.to_thread(
                    self._mark_settlement_pending, vote.vote_id)
        logger.info("[shop-vote] moderation executed | vote=%s | ref=%s",
                    vote.vote_id, outcome.ref)
        # Delivery is the actual action, not the poll publication.
        await asyncio.to_thread(self._complete_delivery, vote, outcome.ref)
        # A logical term longer than one Telegram sub-interval continues in
        # the existing durable directive runner.  Scheduling happens only
        # after the durable executed transition above; a short term never
        # creates a directive.  Stale same-resource directives were already
        # superseded by the executor, so exactly one chain remains.
        if schedule_renewal:
            await self._schedule_moderation_renewal(
                vote, exec_intent, until_ts, send_now)
        # Telegram UI cleanup (unpin) is committed as a durable obligation
        # before any optional LLM-formatted result text; a slow/unavailable
        # Writer or a failed edit/unpin never rolls back the applied ban.
        await self._cleanup_poll(vote)
        if self._decision_mode(vote) == DECISION_OWNER_CONFIRMATION:
            await self._announce_terminal(
                vote, "Действие подтверждено владельцем группы и выполнено."
                      + self._admin_rights_result_note(exec_intent))
        else:
            await self._announce_terminal(
                vote, "Голосование прошло. Действие выполнено."
                      + self._admin_rights_result_note(exec_intent))
        await self._resume_goal_continuations(
            vote, outcome_ref=str(outcome.ref or ""))
        return True

    def _continuation_identity(self, vote) -> tuple[str, int | None, str]:
        order_checkout_id = ""
        confirmed_revision = None
        confirmed_action = ""
        order = _order_of(self._orders, str(vote.order_id))
        if order is not None:
            quote = getattr(order, "quote", None)
            terms = getattr(quote, "terms", None)
            params = (terms.get("params")
                      if isinstance(terms, Mapping) else None)
            if isinstance(params, Mapping):
                order_checkout_id = str(params.get("proposal_ref") or "")
            confirmation = (terms.get("checkout_confirmation")
                            if isinstance(terms, Mapping) else None)
            if isinstance(confirmation, Mapping):
                raw_revision = confirmation.get("revision")
                try:
                    confirmed_revision = (
                        int(raw_revision)
                        if raw_revision is not None else None)
                except (TypeError, ValueError):
                    confirmed_revision = None
                confirmed_action = str(confirmation.get("action") or "")
        return order_checkout_id, confirmed_revision, confirmed_action

    async def _resume_goal_continuations(
            self, vote, *, outcome_ref: str = "",
            action_result: Mapping[str, Any] | None = None) -> list[dict]:
        try:
            from services import action_continuations as _cont
            from handlers import direct_chat as _direct_chat
            service = getattr(_direct_chat, "_service", None)
            router = getattr(service, "tool_router", None)
            if router is None:
                return []
            (order_checkout_id, confirmed_revision,
             confirmed_action) = self._continuation_identity(vote)
            if action_result is None:
                action_result = {
                    "status": "success",
                    "order_id": str(vote.order_id),
                    "ref": str(outcome_ref or ""),
                    "text": str(outcome_ref or ""),
                }
            return await _cont.resume_for_target(
                self._db, chat_id=int(vote.chat_id),
                user_id=int(vote.buyer_user_id), router=router,
                bot=self._bot, order_id=str(vote.order_id),
                order_checkout_id=order_checkout_id,
                confirmed_revision=confirmed_revision,
                confirmed_action=confirmed_action,
                action_result=dict(action_result))
        except Exception:
            logger.warning("[shop-vote] continuation resume failed | vote=%s",
                           getattr(vote, "vote_id", "-"), exc_info=True)
            return []

    async def _deferred_moderation_fact(
            self, vote) -> tuple[str, str, dict[str, Any] | None]:
        """Resolve one deferred moderation vote to its terminal fact.

        Applied is proven by the durable vote result (the deferred executor
        marks it through the existing result seam); an un-applied terminal
        directive is cancellation/expiry/failure.  A live directive waits.
        """
        from services import managed_directives as md
        result = vote.result if isinstance(vote.result, Mapping) else {}
        effect_state = str(result.get("effect_state") or "")
        if effect_state == "applied" or result.get("deferred_applied_at"):
            ref = str(result.get("effect_ref")
                      or result.get("deferred_ref") or "")
            return ("applied", ref, {
                "status": "success", "order_id": str(vote.order_id),
                "ref": ref, "text": ref})
        if effect_state != "deferred":
            return ("", "", None)
        directive_id = str(result.get("deferred_directive_id") or "")
        directive = None
        if directive_id and self._db is not None:
            try:
                directive = await md.get_directive(self._db, directive_id)
            except Exception:
                directive = None
        if directive is None:
            return ("", "", None)
        from services import moderation_deferred
        proof = await moderation_deferred.deferred_applied_proof(
            self._db, directive)
        if proof is not None:
            ref = str(proof.get("ref") or f"directive:{directive_id}")
            until_ts = proof.get("until_ts")
            await moderation_deferred.mark_window_applied(
                self._db, vote_id=str(vote.vote_id), ref=ref,
                until_ts=until_ts, now=int(self._now()))
            return ("applied", ref, {
                "status": "success", "order_id": str(vote.order_id),
                "ref": ref, "text": ref})
        state = str(getattr(directive, "state", "") or "")
        if state == md.STATE_CANCELLED:
            return ("cancelled", "deferred_cancelled", {
                "status": "cancelled", "order_id": str(vote.order_id),
                "reason": "deferred_cancelled"})
        if state in (md.STATE_EXPIRED, md.STATE_COMPLETED):
            # The approved term elapsed without a proven effect.  The action
            # did not happen; dependent steps must not claim its result.
            return ("expired", "deferred_expired", {
                "status": "failed", "order_id": str(vote.order_id),
                "reason": "deferred_expired"})
        if state == md.STATE_FAILED:
            return ("failed", "deferred_failed", {
                "status": "failed", "order_id": str(vote.order_id),
                "reason": "deferred_failed"})
        return ("", "", None)

    async def _votes_for_continuation_row(
            self, row: Mapping[str, Any]) -> list[VoteRecord]:
        candidates: list[str] = []

        def add(value) -> None:
            text = str(value or "").strip()
            if text and text not in candidates:
                candidates.append(text)

        add(row.get("order_id"))
        add(row.get("order_intent_id"))
        checkout_id = str(row.get("checkout_id") or "").strip()
        checkout_kind = str(row.get("checkout_kind") or "").strip().lower()
        if checkout_id:
            try:
                from services import shop_checkout_claim as _claim
                if checkout_kind == "intake":
                    add(_claim.order_id_intake(checkout_id))
                elif checkout_kind == "panel":
                    add(_claim.order_id_panel(checkout_id))
            except Exception:
                pass
        found: list[VoteRecord] = []
        seen: set[str] = set()
        for order_ref in list(candidates):
            try:
                votes = self._store.list_for_order(order_ref)
            except Exception:
                votes = []
            for vote in votes or ():
                if vote.kind != KIND_MODERATION or vote.vote_id in seen:
                    continue
                seen.add(vote.vote_id)
                found.append(vote)
        if found:
            return found
        # A continuation may carry only a pre-order generation intent; match
        # the user's durable orders by the saved checkout/proposal identity.
        user_id = _int_or_none(row.get("user_id"))
        store = getattr(self._orders, "store", self._orders)
        lister = getattr(store, "list_by_user", None)
        if user_id is None or not callable(lister):
            return []
        try:
            orders = lister(int(user_id))
        except Exception:
            orders = []
        for order in orders or ():
            order_id = str(getattr(order, "order_id", "") or "")
            if not order_id:
                continue
            quote = getattr(order, "quote", None)
            terms = getattr(quote, "terms", None)
            params = (terms.get("params")
                      if isinstance(terms, Mapping) else None)
            proposal_ref = (str(params.get("proposal_ref") or "")
                            if isinstance(params, Mapping) else "")
            if order_id not in candidates and (
                    not checkout_id or proposal_ref != checkout_id):
                continue
            try:
                votes = self._store.list_for_order(order_id)
            except Exception:
                votes = []
            for vote in votes or ():
                if vote.kind != KIND_MODERATION or vote.vote_id in seen:
                    continue
                seen.add(vote.vote_id)
                found.append(vote)
        return found

    async def resume_deferred_continuations(
            self, *, vote_id: str = "", directive_id: str = "",
            order_id: str = "", now: int | None = None) -> list[dict]:
        """Resume waiting continuations from terminal deferred moderation facts.

        The durable vote result and directive state are the source of truth;
        repeated triggers, restarts and duplicate confirmations are idempotent
        because the continuation itself records its terminal outcome.
        """
        del now
        if self._db is None:
            return []
        from services import action_continuations as _cont
        from services import managed_directives as md
        votes_by_id: dict[str, VoteRecord] = {}

        def add_vote(candidate) -> None:
            if (candidate is not None
                    and candidate.kind == KIND_MODERATION
                    and candidate.vote_id not in votes_by_id):
                votes_by_id[candidate.vote_id] = candidate

        if directive_id:
            directive = None
            try:
                directive = await md.get_directive(
                    self._db, str(directive_id))
            except Exception:
                directive = None
            if directive is not None:
                targets = (directive.targets
                           if isinstance(directive.targets, Mapping) else {})
                direct_vote = str(targets.get("vote_id") or "")
                direct_order = str(targets.get("order_id")
                                   or directive.order_id or "")
                if direct_vote:
                    add_vote(self._store.get(direct_vote))
                if direct_order:
                    for vote in self._store.list_for_order(direct_order) or ():
                        add_vote(vote)
        if vote_id:
            add_vote(self._store.get(str(vote_id)))
        if order_id:
            for vote in self._store.list_for_order(str(order_id)) or ():
                add_vote(vote)
        if not votes_by_id and not (directive_id or vote_id or order_id):
            try:
                rows = await _cont.list_pending_rows(self._db)
            except Exception:
                rows = []
            for row in rows or ():
                for vote in await self._votes_for_continuation_row(row):
                    add_vote(vote)
        outcomes: list[dict] = []
        for vote in votes_by_id.values():
            fact, reason, action_result = (
                await self._deferred_moderation_fact(vote))
            if not fact or action_result is None:
                continue
            resumed = await self._resume_goal_continuations(
                vote, outcome_ref=reason, action_result=action_result)
            for outcome in resumed or ():
                outcomes.append({"vote_id": vote.vote_id, "fact": fact,
                                 **dict(outcome)})
        return outcomes

    @staticmethod
    def _admin_rights_result_note(execution_intent: Mapping[str, Any]) -> str:
        """One compact follow-up when a paid action temporarily demoted."""
        snapshot = execution_intent.get("admin_rights_snapshot")
        if not isinstance(snapshot, Mapping) or not snapshot:
            return ""
        capability = str(execution_intent.get("capability") or "")
        if capability == moderation.CAP_MUTE:
            return (" Административные права сняты на время мута; после "
                    "окончания бот восстановит их.")
        if capability == moderation.CAP_BAN:
            return (" Административные права сняты на время бана; после "
                    "окончания и возвращения участника бот восстановит их.")
        if capability == moderation.CAP_KICK:
            return (" Административные права сняты; после возвращения "
                    "участника бот восстановит их.")
        if capability == moderation.CAP_MEDIA_RESTRICT:
            return (" Административные права сняты на время ограничения; "
                    "после его окончания бот восстановит их.")
        return ""

    async def _defer_moderation_retry(
            self, vote: VoteRecord, result: Mapping[str, Any], *,
            reason: str, retry_after: int | None = None) -> None:
        """Persist a recoverable pre-effect transient refusal (no false success)."""
        fresh = self._store.get(vote.vote_id) or vote
        payload = dict(fresh.result or {})
        marker = payload.get("execution_retry")
        marker = dict(marker) if isinstance(marker, Mapping) else {}
        attempts = int(marker.get("attempts") or 0) + 1
        now = int(self._now())
        delay = max(int(retry_after or 0), EXECUTING_STALE_SECONDS)
        marker.update({
            "reason": str(reason or "telegram_retry_after"),
            "attempts": attempts,
            "last_attempt_at": now,
            "next_retry_at": now + delay,
        })
        payload["execution_retry"] = marker
        await self._store_write(
            "transition", fresh.vote_id, expected=(VOTE_EXECUTING,),
            state=VOTE_EXECUTING, result=payload)
        await self._store_write(
            "record_event", vote.vote_id, "execution_retry_scheduled",
            actor="system",
            detail=f"reason={marker['reason']};attempt={attempts};"
                   f"next_at={marker['next_retry_at']}")

    async def _hold_unknown_moderation(self, vote: VoteRecord) -> None:
        """Keep an ambiguous external outcome diagnosable and retryable.

        The approved decision stays in ``executing`` with a durable
        attention marker (reason, attempt count, next retry); a later tick may
        still prove the Telegram state through read-back reconciliation. It is
        never marked success and never blindly re-sent while ``unknown``.
        """
        fresh = self._store.get(vote.vote_id) or vote
        result = dict(fresh.result or {})
        marker = result.get("execution_attention")
        marker = dict(marker) if isinstance(marker, Mapping) else {}
        attempts = int(marker.get("attempts") or 0) + 1
        now = int(self._now())
        marker.update({
            "reason": "outcome_unknown",
            "attempts": attempts,
            "last_attempt_at": now,
            "next_retry_at": now + EXECUTING_STALE_SECONDS,
        })
        result["execution_attention"] = marker
        try:
            await self._store_write(
                "transition", fresh.vote_id, expected=(VOTE_EXECUTING,),
                state=VOTE_EXECUTING, result=result)
        except Exception:      # noqa: BLE001 — diagnostic still audited
            logger.warning("[shop-vote] attention marker failed | vote=%s",
                           fresh.vote_id, exc_info=True)
        await self._store_write(
            "record_event", vote.vote_id, "execution_attention",
            actor="system", detail=f"outcome_unknown;attempt={attempts}")
        order = _order_of(self._orders, vote.order_id)
        # The vote remains EXECUTING and may still be proven applied by
        # read-back.  A paid order gets a provisional durable attention row
        # (cleared on confirmed delivery, never processed by the refund
        # outbox); a free/owner-free order must not be cancelled before the
        # outcome is actually known, otherwise a later applied proof could
        # not deliver it.
        if order is not None and order.payment is not None:
            await asyncio.to_thread(self._record_attention, order, "moderation_outcome_unknown")

    async def _schedule_moderation_renewal(
            self, vote: VoteRecord, execution_intent: Mapping[str, Any],
            until_ts: int | None, now: int) -> None:
        """Create the next sub-interval through the existing directive runner.

        The first native call above applied only one platform window.  A
        long paid term is an ordered chain; the next window is scheduled from
        the same frozen plan/hash so a restart resumes exactly that chain.
        Failure to schedule is audited but cannot undo the already applied
        first window; it never turns the vote into a rejected/refunded one.
        """
        if self._db is None or until_ts is None:
            return
        if isinstance(execution_intent.get("schedule"), Mapping) \
                and execution_intent.get("schedule"):
            # A periodic obligation already owns its durable directive; the
            # renewal chain belongs to one long one-shot term only.
            return
        from services import moderation_interaction as interaction
        capability = str(execution_intent.get("capability") or "")
        if capability not in interaction.FINITE_ACTIONS:
            return
        try:
            if int(until_ts) - int(now) <= int(
                    interaction.SUB_INTERVAL_SECONDS):
                return
            plan = interaction.plan_between(int(now), int(until_ts))
        except Exception:      # noqa: BLE001 — нет плана = нет цепочки
            return
        if plan.count <= 1:
            return
        builder = getattr(self._grants, "moderation_authority", None)
        if not callable(builder):
            await asyncio.to_thread(
                self._renewal_event, vote, "renewal_schedule_failed",
                "authority_unavailable")
            return
        try:
            order = _order_of(self._orders, vote.order_id)
            authority = await builder(
                vote=vote, order=order,
                operation_key=f"{VOTE_REF_PREFIX}{vote.vote_id}:renewal")
        except Exception:      # noqa: BLE001 — полномочие не собрано
            authority = None
        if authority is None:
            await asyncio.to_thread(
                self._renewal_event, vote, "renewal_schedule_failed",
                "authority_unavailable")
            return
        try:
            scheduled, reason = await moderation.schedule_renewal_directive(
                self._db, authority=authority, plan=plan, sub_index=1,
                now=self._now())
        except Exception:      # noqa: BLE001 — первый интервал уже применён
            logger.warning("[shop-vote] renewal schedule failed | vote=%s",
                           vote.vote_id, exc_info=True)
            scheduled, reason = False, "renewal_store_unavailable"
        detail = (f"sub=1;plan={str(plan.plan_hash)[:16]};"
                  f"scheduled={int(bool(scheduled))};reason={reason or '-'}")
        await asyncio.to_thread(
            self._renewal_event, vote,
            "renewal_scheduled" if scheduled else "renewal_schedule_failed",
            detail)

    def _renewal_event(self, vote: VoteRecord, action: str,
                       detail: str) -> None:
        try:
            self._store.record_event(vote.vote_id, action, actor="system",
                                     detail=str(detail)[:500])
        except Exception:      # noqa: BLE001 — эффект уже durable
            logger.warning("[shop-vote] renewal audit failed | vote=%s",
                           vote.vote_id, exc_info=True)

    async def _apply_personality(self, vote: VoteRecord,
                                 result: Mapping[str, Any], now: int) -> bool:
        proposal = str(vote.proposal_text or "").strip()
        if not proposal:
            await self._fail_execution(vote, "proposal_missing", result)
            return False
        try:
            current, updated_at = await self._persona.read(int(vote.chat_id))
        except Exception:      # noqa: BLE001 — нет baseline = нет эффекта
            logger.warning("[shop-vote] persona read failed | vote=%s",
                           vote.vote_id, exc_info=True)
            await self._fail_execution(vote, "persona_unavailable", result)
            return False
        duration = 0
        document = self._verified_policy(vote)
        if document is not None:
            effect = (document.get("effect")
                      if isinstance(document.get("effect"), Mapping) else {})
            try:
                duration = int(effect.get("duration_seconds") or 0)
            except (TypeError, ValueError):
                duration = 0
        else:
            try:
                duration = int(vote.intent.get("duration_seconds") or 0)
            except (TypeError, ValueError):
                duration = 0
        # Baseline durable ДО применения: рестарт между записью и переходом
        # не теряет точку восстановления.
        baseline = {"overrides": current, "updated_at": updated_at,
                    "applied_token": None}
        if not await self._store_write("transition",
                vote.vote_id, expected=(VOTE_EXECUTING,),
                state=VOTE_EXECUTING, baseline=baseline):
            return False
        try:
            applied_token = await self._persona.write(
                int(vote.chat_id), proposal, expected_updated_at=updated_at)
        except Exception as exc:      # noqa: BLE001 — честный отказ
            reason = ("persona_conflict"
                      if exc.__class__.__name__ == "PersonaConflict"
                      else "persona_apply_failed")
            logger.warning("[shop-vote] persona apply failed | vote=%s | "
                           "reason=%s", vote.vote_id, reason)
            await self._fail_execution(vote, reason, result)
            return False
        baseline["applied_token"] = applied_token
        # §3: the paid role term starts at the *actual apply time*, after the
        # persona write, not when the execution attempt began.  A slow write
        # must not silently shorten the purchased term.
        apply_now = self._now()
        if not await self._store_write("transition",
                vote.vote_id, expected=(VOTE_EXECUTING,),
                state=VOTE_EXECUTED,
                result=self._pending_result(result, vote),
                execution_ref=f"persona:{vote.chat_id}",
                baseline=baseline,
                role_until=(int(apply_now) + duration
                            if duration > 0 else None)):
            return False
        await self._store_write("record_event", vote.vote_id, "role_activated",
                                 actor="system",
                                 detail=f"until={int(apply_now) + duration}")
        await asyncio.to_thread(
            self._complete_delivery, vote, f"persona:{vote.chat_id}")
        await self._cleanup_poll(vote)
        if self._decision_mode(vote) == DECISION_OWNER_CONFIRMATION:
            await self._announce_terminal(
                vote, "Владелец группы подтвердил новую личность. Она "
                      f"применена до {_human_seconds(duration)} с момента "
                      "активации.")
        else:
            await self._announce_terminal(
                vote, "Голосование прошло. Новая личность применена до "
                      f"{_human_seconds(duration)} с момента активации.")
        return True

    def _resolve_provisional_attention(self, order: Order) -> bool:
        """Resolve a provisional moderation attention marker on delivery.

        The refund-attention ledger/order state is only written while an
        external outcome is unknown.  Once the effect is proven applied, no
        manual refund is due: close the provisional ledger rows and let the
        delivery transition clear the order-level attention/refund record.
        A ledger write failure keeps the order executing so reconciliation
        retries the complete delivery without losing the proven effect.
        """
        payment = order.payment
        if payment is None:
            return True
        store = getattr(self._orders, "store", None)
        resolver = getattr(store, "resolve_refund_attention", None)
        if not callable(resolver):
            return True
        try:
            resolver(order.order_id, payment.charge_id)
            return True
        except Exception:      # noqa: BLE001 — retry through reconciliation
            logger.warning("[shop-vote] attention resolve failed | order=%s",
                           order.order_id, exc_info=True)
            return False

    def _complete_delivery(self, vote: VoteRecord, execution_ref: str,
                           *, order: Order | None = None) -> bool:
        """Подтвердить delivery заказа только после фактического действия."""
        if order is None:
            order = _order_of(self._orders, vote.order_id)
        if order is None:
            return False
        if order.status is OrderStatus.DELIVERED:
            # Idempotent replay: heal a provisional attention row left by a
            # crash between the order/ledger writes (best effort; the order
            # is already delivered).
            if order.payment is not None:
                self._resolve_provisional_attention(order)
            return True
        if order.status is not OrderStatus.EXECUTING:
            return False
        if not self._resolve_provisional_attention(order):
            return False
        try:
            try:
                self._orders.mark_delivered(
                    order.order_id, expected_version=order.version,
                    idempotency_key=f"shop-vote-delivered:{order.order_id}",
                    execution_ref=str(execution_ref)[:200],
                    now=datetime.now(timezone.utc),
                    known_order=order)
            except TypeError:
                # Legacy store/adapter contract without the optional
                # known_order fast path (still correct, resolves by id).
                self._orders.mark_delivered(
                    order.order_id, expected_version=order.version,
                    idempotency_key=f"shop-vote-delivered:{order.order_id}",
                    execution_ref=str(execution_ref)[:200],
                    now=datetime.now(timezone.utc))
            return True
        except Exception:      # noqa: BLE001 — reconciliation повторит
            logger.warning("[shop-vote] delivery record failed | order=%s",
                           order.order_id, exc_info=True)
            return False

    async def _expire_proposal(self, vote: VoteRecord) -> bool:
        """Proposal validity elapsed before a decision: honest terminal."""
        if not await self._store_write("transition",
                vote.vote_id,
                expected=(VOTE_OPEN, VOTE_FINALIZING, VOTE_APPROVED),
                state=VOTE_FAILED,
                result=self._pending_result(
                    {"reason": "proposal_expired",
                     "valid_until": vote.valid_until}, vote),
                failure_reason="proposal_expired"):
            return False
        await self._store_write("record_event", vote.vote_id, "proposal_expired",
                                 actor="system",
                                 detail=f"valid_until={vote.valid_until}")
        await self._grants.revoke_grant(vote.grant_id, "proposal_expired")
        await self._cleanup_poll(vote)
        order = _order_of(self._orders, vote.order_id)
        if order is not None:
            release = getattr(self._orders.store,
                              "release_moderation_reservation", None)
            if vote.kind == KIND_MODERATION and callable(release):
                await asyncio.to_thread(release, order.order_id)
            await asyncio.to_thread(self._refund,
                order, scenario=RefundScenario.PROPOSAL_EXPIRED,
                reason="proposal_expired",
                reason_override=RefundReason.PROPOSAL_EXPIRED)
            order = _order_of(self._orders, vote.order_id) or order
            tail = self._refund_phrase(order)
            await self._announce_terminal(
                vote, f"Предложение утратило актуальность до исполнения. {tail}")
        return True

    async def _fail_execution(self, vote: VoteRecord, reason: str,
                              result: Mapping[str, Any], *,
                              attention: bool = False,
                              refund_scenario: RefundScenario | None = None,
                              refund_reason_override: RefundReason | None = None,
                              refund_reason: str | None = None
                              ) -> None:
        fresh = self._store.get(vote.vote_id) or vote
        if not await self._store_write("transition",
            fresh.vote_id, expected=(VOTE_APPROVED, VOTE_EXECUTING),
            state=VOTE_FAILED,
            result=self._pending_result(result, fresh),
            failure_reason=str(reason)[:200]):
            return
        await self._store_write("record_event", fresh.vote_id, "execution_failed",
                                 actor="system", detail=str(reason)[:200])
        # A permanently failed approved execution must not leave a live grant
        # behind for a later retry/reuse: the paid action will not be applied.
        await self._grants.revoke_grant(fresh.grant_id, str(reason)[:128])
        await self._cleanup_poll(fresh)
        order = _order_of(self._orders, fresh.order_id)
        if order is None:
            return
        owner_mode = (self._decision_mode(fresh)
                      == DECISION_OWNER_CONFIRMATION)
        scenario = refund_scenario or (
            RefundScenario.SYSTEM_DELIVERY_FAILURE
            if fresh.kind == KIND_MODERATION
            else RefundScenario.ACTIVATION_FAILED)
        order_reason = (str(refund_reason) if refund_reason
                        else f"execution_{reason}")
        if fresh.kind == KIND_MODERATION:
            release = getattr(self._orders.store,
                              "release_moderation_reservation", None)
            if callable(release):
                await asyncio.to_thread(release, order.order_id)
            await asyncio.to_thread(self._refund, order, scenario=scenario,
                         reason=order_reason, attention=attention,
                         reason_override=refund_reason_override)
            order = _order_of(self._orders, fresh.order_id) or order
            if str(reason) == "pin_unconfirmed":
                lead = ("Не удалось закрепить опрос, поэтому действие "
                        "не применено.")
            elif str(reason).startswith("target:"):
                lead = ("Действие не выполнено: участник или условия "
                        "изменились.")
            elif owner_mode:
                lead = "Действие подтверждено владельцем, но не выполнено."
            else:
                lead = "Голосование прошло, но действие не выполнено."
            tail = self._refund_phrase(order)
            await self._announce_terminal(fresh, f"{lead} {tail}".strip())
        else:
            # Публикация состоялась, роль не применена по технической причине:
            # это недоставка — возврат (§8.1).
            await asyncio.to_thread(self._refund, order, scenario=scenario,
                         reason=f"activation_{reason}", attention=attention,
                         reason_override=refund_reason_override)
            order = _order_of(self._orders, fresh.order_id) or order
            if owner_mode:
                lead = ("Владелец подтвердил личность, но она не применена.")
            else:
                lead = "Голосование прошло, но новая личность не применена."
            tail = self._refund_phrase(order)
            await self._announce_terminal(fresh, f"{lead} {tail}".strip())

    # ── cancellation / admin stop ──────────────────────────────────────
    async def cancel(self, vote_id: str, *, actor_user_id: int,
                     admin: bool = False, reason: str = "buyer_cancelled"
                     ) -> CancelResult:
        vote = self._store.get(vote_id)
        if vote is None:
            return CancelResult(False, "not_found")
        if not admin and int(actor_user_id) != int(vote.buyer_user_id):
            return CancelResult(False, "not_owner")
        if conditions.is_v60(vote) and not admin:
            # §4.3: buyer-cancel is allowed in publishing/open before
            # ``closes_at`` and in approved before execution.  Once the poll
            # has closed (or counting/effect started), only the admin stop or
            # reconciliation may terminate it.
            if vote.state in (VOTE_FINALIZING, VOTE_EXECUTING):
                return CancelResult(False, "not_cancellable")
            if vote.state == VOTE_OPEN:
                closes_at = int(vote.closes_at or 0)
                if closes_at <= 0 or int(self._now()) >= closes_at:
                    return CancelResult(False, "not_cancellable")
        if not await self._store_write("transition",
                vote.vote_id, expected=(VOTE_PUBLISHING, VOTE_OPEN,
                                        VOTE_FINALIZING, VOTE_APPROVED),
                state=VOTE_CANCELLED,
                result=self._pending_result(
                    {"reason": "cancelled", "cancelled_by": (
                        "admin" if admin else "buyer")}, vote),
                failure_reason=str(reason)[:200]):
            return CancelResult(False, "not_cancellable")
        await self._store_write("record_event",
            vote.vote_id, "cancelled", actor=("admin" if admin else "buyer"),
            detail=str(reason)[:120])
        await self._grants.revoke_grant(vote.grant_id, "vote_cancelled")
        await self._cleanup_poll(vote)
        order = _order_of(self._orders, vote.order_id)
        if order is None:
            return CancelResult(True)
        if vote.kind == KIND_MODERATION:
            release = getattr(self._orders.store,
                              "release_moderation_reservation", None)
            if callable(release):
                await asyncio.to_thread(release, order.order_id)
        if admin:
            # Emergency stop: неизвестный исход → ручная сверка, не
            # автоматический refund за возможно оказанную услугу.
            await asyncio.to_thread(self._refund, order, scenario=RefundScenario.ADMIN_EMERGENCY_STOP,
                         reason="admin_emergency_stop", attention=True)
        else:
            await asyncio.to_thread(self._refund, order, scenario=RefundScenario.
                         BUYER_CANCELLED_BEFORE_EXECUTION,
                         reason="buyer_cancelled_before_execution")
        return CancelResult(True, refunded=order.payment is not None)

    async def owner_decision(self, vote_id: str, *, actor_user_id: int,
                             chat_id: int, approve: bool) -> DecisionResult:
        """Подтверждение/отклонение владельцем микрогруппы.

        Полномочия проверяются фактическим Telegram ``status=creator``, а не
        именем, подписью или текстом нажавшего. Подтверждение идёт тем же
        исполнительным путём, что и победившее голосование.
        """
        vote = self._store.get(str(vote_id))
        if vote is None:
            return DecisionResult(False, "not_found")
        if int(vote.chat_id) != int(chat_id):
            return DecisionResult(False, "wrong_chat")
        if self._decision_mode(vote) != DECISION_OWNER_CONFIRMATION:
            return DecisionResult(False, "not_applicable")
        # Полномочия подтверждающего — фактический Telegram status=creator
        # именно этого аккаунта, а не имя/подпись/сохранённый список.
        try:
            member = await self._bot.get_chat_member(
                chat_id=int(vote.chat_id), user_id=int(actor_user_id))
        except Exception:      # noqa: BLE001 — недоказуемо = отказ
            logger.warning("[shop-vote] owner status unavailable | vote=%s",
                           vote.vote_id, exc_info=True)
            return DecisionResult(False, "owner_unverified")
        status = str(getattr(getattr(member, "status", ""), "value",
                             getattr(member, "status", "")) or "")
        if status != "creator":
            return DecisionResult(False, "not_owner")
        owner_id = int(actor_user_id)
        if vote.state != VOTE_OPEN:
            return DecisionResult(False, "not_pending")
        moment = self._now()
        if int(vote.closes_at or 0) > 0 and moment > int(vote.closes_at):
            if await self._store_write("transition",
                    vote.vote_id, expected=(VOTE_OPEN,),
                    state=VOTE_FINALIZING):
                await self._reject(
                    vote, reason="owner_confirmation_missing",
                    result={"decision_mode": DECISION_OWNER_CONFIRMATION,
                            "confirmed": False})
            return DecisionResult(False, "expired")
        result = dict(vote.result or {})
        result.update({
            "decision_mode": DECISION_OWNER_CONFIRMATION,
            "confirmed_by": int(owner_id),
            "confirmed_at": int(moment),
        })
        if not approve:
            rejected = {
                "decision_mode": DECISION_OWNER_CONFIRMATION,
                "confirmed": False,
                "rejected_by": int(owner_id),
                "rejected_at": int(moment),
            }
            if not await self._store_write("transition",
                    vote.vote_id, expected=(VOTE_OPEN,),
                    state=VOTE_FINALIZING, result=rejected):
                return DecisionResult(False, "not_pending")
            await self._store_write("record_event", vote.vote_id, "owner_rejected",
                                     actor="owner",
                                     detail=f"owner={int(owner_id)}")
            await self._reject(vote, reason="owner_rejected",
                               result=rejected)
            return DecisionResult(True, "rejected")
        if not await self._store_write("transition",
                vote.vote_id, expected=(VOTE_OPEN,),
                state=VOTE_APPROVED, result=result):
            return DecisionResult(False, "not_pending")
        await self._store_write("record_event", vote.vote_id, "owner_approved",
                                 actor="owner",
                                 detail=f"owner={int(owner_id)}")
        fresh = self._store.get(vote.vote_id) or vote
        executed = await self._execute_approved(fresh, result)
        return DecisionResult(True, "approved", executed=bool(executed))

    async def cancel_stopped(self, *, limit: int = 10) -> list[str]:
        """Деактивировать открытые предложения в остановленной области."""
        stopped: dict[str, bool] = {}
        cancelled: list[str] = []
        for vote in self._store.open_for_scope_all(limit=limit):
            flag = stopped.get(vote.scope_key)
            if flag is None:
                flag = await self._grants.is_stopped(vote.scope_key)
                stopped[vote.scope_key] = flag
            if not flag:
                continue
            result = await self.cancel(
                vote.vote_id, actor_user_id=0, admin=True,
                reason="emergency_stop")
            if result.ok:
                cancelled.append(vote.vote_id)
        return cancelled

    # ── restart recovery ───────────────────────────────────────────────
    def has_pending_vote(self, order) -> bool:
        """Заказ с незавершённым голосованием не является orphan'ом.

        Пока по исполняющемуся заказу есть любое голосование, расчётом
        владеет vote lifecycle, а не orphan-sweep исполнителя: активный опрос,
        терминальный исход или уже истёкшая роль с неподтверждённым delivery.
        """
        if getattr(order, "status", None) is not None \
                and order.status is not OrderStatus.EXECUTING:
            return False
        order_id = getattr(order, "order_id", order)
        return bool(self._store.list_for_order(str(order_id)))

    def vote_status_for_order(self, order_id: str) -> str:
        """Пользовательский статус голосования заказа (для витрины/истории)."""
        votes = self._store.list_for_order(str(order_id))
        if not votes:
            return ""
        latest = votes[-1]
        if (latest.state == VOTE_OPEN
                and decision_mode_of(latest.intent)
                == DECISION_OWNER_CONFIRMATION):
            return "awaiting_owner"
        if (latest.state == VOTE_REJECTED
                and decision_mode_of(latest.intent)
                == DECISION_OWNER_CONFIRMATION):
            return "owner_rejected"
        mapping = {
            VOTE_PUBLISHING: "vote_open",
            VOTE_OPEN: "vote_open",
            VOTE_FINALIZING: "vote_open",
            VOTE_APPROVED: "vote_open",
            VOTE_EXECUTING: "vote_open",
            VOTE_REJECTED: "vote_rejected",
            VOTE_FAILED: "vote_failed",
            VOTE_CANCELLED: "vote_cancelled",
            VOTE_EXECUTED: "vote_executed",
            VOTE_EXPIRED: "vote_expired",
        }
        return mapping.get(latest.state, "")

    async def recover_stale(self, *, limit: int = 10) -> dict:
        """Довести до терминального исхода голосования, пережившие рестарт.

        ``finalizing`` — повторить stop/tally; ``approved`` — повторить
        исполнение в объявленном окне; ``executing`` — исход внешнего эффекта
        неизвестен, поэтому без слепого повтора: attention/возврат.
        """
        flushed_ballots = await self.flush_pending_ballots(limit=50)
        if int(flushed_ballots.get("remaining", 0) or 0) != 0:
            logger.warning("[shop-vote] recovery deferred: ballot spool has "
                           "%s pending entries", flushed_ballots.get("remaining"))
            return {"expired": [], "finalizing": [], "approved": [],
                    "executing": [], "periodic_pending": [],
                    "settled": [], "guards": [], "cleanup": [],
                    "sessions_expired": 0, "sessions_purged": 0,
                    "ballot_spool": flushed_ballots}
        now = self._now()
        expired: list[str] = []
        for vote in self._store.due_validity(now, limit=limit):
            try:
                if await self._expire_proposal(vote):
                    expired.append(vote.vote_id)
            except Exception:      # noqa: BLE001 — другие голоса важны
                logger.warning("[shop-vote] validity expiry failed | vote=%s",
                               vote.vote_id, exc_info=True)
        finalizing: list[str] = []
        for vote in self._store.stale_finalizing(
                now - FINALIZING_STALE_SECONDS, limit=limit):
            try:
                if await self._finish_finalizing(vote):
                    finalizing.append(vote.vote_id)
            except Exception:      # noqa: BLE001 — один сбой не блокирует tick
                logger.warning("[shop-vote] finalizing recovery failed | "
                               "vote=%s", vote.vote_id, exc_info=True)
        approved: list[str] = []
        for vote in self._store.stale_approved(
                now - APPROVED_RETRY_SECONDS, limit=limit):
            try:
                if now - int(vote.updated_at) > EXECUTION_WINDOW_SECONDS:
                    await self._fail_execution(
                        vote, "execution_window_expired",
                        dict(vote.result or {}))
                elif self._validity_expired(vote):
                    await self._fail_execution(
                        vote, "proposal_expired", dict(vote.result or {}),
                        refund_scenario=RefundScenario.PROPOSAL_EXPIRED,
                        refund_reason_override=RefundReason.PROPOSAL_EXPIRED)
                else:
                    await self._execute_approved(vote,
                                                 dict(vote.result or {}))
                approved.append(vote.vote_id)
            except Exception:      # noqa: BLE001 — остальные голоса важны
                logger.warning("[shop-vote] approved recovery failed | "
                               "vote=%s", vote.vote_id, exc_info=True)
        executing: list[str] = []
        for vote in self._store.stale_executing(
                now - EXECUTING_STALE_SECONDS, limit=limit):
            try:
                await self._recover_executing(vote)
                executing.append(vote.vote_id)
            except Exception:      # noqa: BLE001 — без ложного успеха
                logger.warning("[shop-vote] executing recovery failed | "
                               "vote=%s", vote.vote_id, exc_info=True)
        periodic_pending: list[str] = []
        for vote in self._store.pending_periodic_results(limit=limit):
            try:
                if await self._recover_pending_periodic(vote):
                    periodic_pending.append(vote.vote_id)
            except Exception:      # noqa: BLE001 - остальные строки прогрессируют
                logger.warning("[shop-vote] periodic recovery failed | "
                               "vote=%s", vote.vote_id, exc_info=True)
        # Heavy reconciliation is a bounded keyset page + batch hydration and
        # runs off the event loop, so vote callbacks/finalization stay
        # responsive while shop history is scanned.
        reconcile_started = time.monotonic()
        settled = await asyncio.to_thread(
            self.reconcile_orders, limit=limit)
        reconcile_seconds = time.monotonic() - reconcile_started
        guards = await asyncio.to_thread(
            self._reconcile_acquisition_guards, limit=limit)
        cleanup = await self.retry_pending_poll_cleanups(limit=limit)
        # Expiry/purge are writes: run them off the event loop and give each
        # tick the same bounded batch as the rest of recovery.  A long backlog
        # drains over subsequent ticks instead of holding one write lock.
        expired_sessions = await self._store.run_async(
            "expire_sessions", now, limit=int(limit))
        purged = await self._store.run_async(
            "purge_sessions", now - SESSION_PURGE_SECONDS, limit=int(limit))
        self._last_recovery_metrics = {
            "reconcile_seconds": round(reconcile_seconds, 6),
            "reconcile": dict(getattr(self, "_last_reconcile_metrics", {})),
            "settled": len(settled), "cleanup_retried": len(cleanup),
            "limit": int(limit),
        }
        logger.info("[shop-vote] recover_stale metrics | "
                    "reconcile_ms=%.2f | settled=%d | cleanup=%d | "
                    "limit=%d | reconcile=%s",
                    reconcile_seconds * 1000.0, len(settled), len(cleanup),
                    int(limit), getattr(self, "_last_reconcile_metrics", {}))
        try:
            from services import moderation_deferred
            deferred = await moderation_deferred.reconcile_deferred_obligations(
                self._db, self._bot, now=int(now), limit=None,
                lifecycle=self)
        except Exception:      # noqa: BLE001 — other recovery stays intact
            logger.warning("[shop-vote] deferred reconciliation failed",
                           exc_info=True)
            deferred = []
        resumed_continuations: list[dict] = []
        try:
            resumed_continuations = await self.resume_deferred_continuations(
                now=int(now))
        except Exception:      # noqa: BLE001 — continuation is recovered next tick
            logger.warning("[shop-vote] deferred continuation resume failed",
                           exc_info=True)
        return {"expired": expired, "finalizing": finalizing,
                "approved": approved,
                "executing": executing, "periodic_pending": periodic_pending,
                "settled": settled, "guards": guards,
                "cleanup": cleanup, "deferred": deferred,
                "deferred_continuations": resumed_continuations,
                "sessions_expired": expired_sessions,
                "sessions_purged": purged,
                "ballot_spool": flushed_ballots}

    def _reconcile_acquisition_guards(self, *, limit: int = 10) -> list[str]:
        """Release orphaned vote guards and retry deferred settlement.

        Covers a crash between a terminal vote state (including DELIVERED
        orders) and cleanup: the guard is released for a personality or a
        settled moderation vote, while an executed moderation vote with a
        failed settlement keeps its transient protection and is retried here
        (promotion only — the native mute is never repeated). Active
        contributions are never deleted.
        """
        store = self._claim_store()
        reader = getattr(store, "acquisition_claims", None) if store else None
        if not callable(reader):
            return []
        try:
            guards = tuple(reader(limit=int(limit)))
        except Exception:      # noqa: BLE001 — next tick retries
            logger.warning("[shop-vote] acquisition guard scan failed",
                           exc_info=True)
            return []
        terminal = {VOTE_EXECUTED, VOTE_EXPIRED, VOTE_REJECTED,
                    VOTE_FAILED, VOTE_CANCELLED}
        reconciled: list[str] = []
        for claim in guards:
            order_id = str(claim.holder_order_id)
            try:
                votes = self._store.list_for_order(order_id)
            except Exception:      # noqa: BLE001
                continue
            if not votes:
                continue
            vote = votes[-1]
            state = str(getattr(vote.state, "value", vote.state))
            if state not in terminal:
                continue
            order = _order_of(self._orders, order_id)
            if (str(vote.kind) == KIND_MODERATION and state == VOTE_EXECUTED
                    and order is not None):
                try:
                    self._settle_moderation_commerce(vote, order)
                except Exception:      # noqa: BLE001 — keep guard, retry
                    logger.warning("[shop-vote] deferred settlement retry "
                                   "failed | vote=%s", vote.vote_id,
                                   exc_info=True)
                    continue
                self._clear_settlement_pending(vote.vote_id)
            self.release_vote_claim(vote, f"reconciled_{state}")
            reconciled.append(vote.vote_id)
        return reconciled

    def _periodic_recovery_view(self, vote: VoteRecord, result: Mapping):
        from services import moderation_interaction as interaction
        intent = vote.intent if isinstance(vote.intent, Mapping) else {}
        capability = str(intent.get("capability") or "")
        target_user_id = _int_or_none(intent.get("target_user_id"))
        send_now = (_int_or_none(result.get("effect_prepared_at"))
                    or _int_or_none(result.get("effect_applied_at"))
                    or _int_or_none(vote.updated_at) or int(self._now()))
        until_ts = _int_or_none(result.get("effect_until"))
        if until_ts is None:
            duration = _int_or_none(
                result.get("effect_term_seconds")
                or intent.get("duration_seconds"))
            if duration:
                until_ts = int(send_now) + int(duration)
        intent_obj = SimpleNamespace(
            capability=capability, target_user_id=target_user_id,
            effect_duration_seconds=_int_or_none(
                intent.get("effect_duration_seconds")),
            duration_seconds=_int_or_none(
                result.get("effect_term_seconds")
                or intent.get("duration_seconds")))
        resource_key = ""
        if capability in ("mute", "ban") and target_user_id is not None:
            resource_key = interaction.resource_key(
                int(vote.chat_id), int(target_user_id), capability)
        return intent_obj, send_now, until_ts, resource_key

    async def _recover_pending_periodic(self, vote: VoteRecord) -> bool:
        """Repair an old terminal-pending periodic row exactly once."""
        result = dict(vote.result or {})
        if not result.get("effect_periodic") \
                or str(result.get("effect_state") or "") != "pending":
            return False
        intent = vote.intent if isinstance(vote.intent, Mapping) else {}
        trigger = intent.get("schedule")
        if not isinstance(trigger, Mapping) or not trigger:
            return False
        intent_obj, send_now, until_ts, resource_key = \
            self._periodic_recovery_view(vote, result)
        return await self._finalize_periodic_moderation(
            vote, result, intent=intent_obj, execution_intent=intent,
            until_ts=until_ts, send_now=send_now, trigger=trigger,
            resource_key=resource_key, expected_state=VOTE_EXECUTED,
            prepare=False)

    async def _has_moderation_execution_evidence(self, vote: VoteRecord
                                                 ) -> bool:
        """Durable proof that execution actually started (not a bare state).

        A crash after the approval/execution transition always leaves either
        the consumed managed-action usage (``_execute_approved``) or an
        effect-journal/reservation row. A synthetic row with none of these
        has no recoverable operation identity and stays the historical
        attention case instead of being blindly re-executed.
        """
        if self._db is None:
            return False
        conn = getattr(self._db, "db", None)
        if conn is None and hasattr(self._db, "execute"):
            conn = self._db
        if conn is None:
            return False
        try:
            from services import obligation_model as obligations
            key = obligations.effect_key(
                f"vote:{vote.vote_id}:moderation", -1, -1)
            cursor = await conn.execute(
                "SELECT 1 FROM obligation_effects WHERE effect_key=? LIMIT 1",
                (key,))
            if await cursor.fetchone() is not None:
                return True
        except Exception:      # noqa: BLE001 — pre-v62/store absent
            pass
        try:
            cursor = await conn.execute(
                "SELECT 1 FROM action_grant_usages "
                "WHERE grant_id=? AND action_key=? LIMIT 1",
                (str(vote.grant_id),
                 f"{VOTE_REF_PREFIX}{vote.vote_id}:execute"))
            return await cursor.fetchone() is not None
        except Exception:      # noqa: BLE001 — legacy/absent grants store
            return False

    async def _recover_executing(self, vote: VoteRecord) -> None:
        """Незавершённое исполнение: доказать эффект или честный attention."""
        if vote.kind == KIND_MODERATION:
            intent = vote.intent if isinstance(vote.intent, Mapping) else {}
            trigger = intent.get("schedule")
            if isinstance(trigger, Mapping) and trigger:
                result = dict(vote.result or {})
                intent_obj, send_now, until_ts, resource_key = \
                    self._periodic_recovery_view(vote, result)
                await self._finalize_periodic_moderation(
                    vote, result, intent=intent_obj,
                    execution_intent=intent, until_ts=until_ts,
                    send_now=send_now, trigger=trigger,
                    resource_key=resource_key,
                    expected_state=VOTE_EXECUTING, prepare=True)
                return
            retry_marker = (vote.result or {}).get("execution_retry")
            if isinstance(retry_marker, Mapping):
                next_retry = _int_or_none(retry_marker.get("next_retry_at"))
                if next_retry is not None and int(self._now()) < next_retry:
                    # Still inside the provider-mandated wait; update the
                    # durable lease timestamp so the bounded stale scan does
                    # not spin, and make no external call.
                    await self._store_write(
                        "transition", vote.vote_id,
                        expected=(VOTE_EXECUTING,),
                        state=VOTE_EXECUTING, result=dict(vote.result or {}))
                    return
            if await self._has_moderation_execution_evidence(vote):
                fresh = self._store.get(vote.vote_id) or vote
                await self._apply_moderation(
                    fresh, dict(fresh.result or {}), int(self._now()),
                    allow_pending_reclaim=True)
                return
        if vote.kind == KIND_PERSONALITY:
            proposal = str(vote.proposal_text or "").strip()
            try:
                current, applied_token = await self._persona.read(
                    int(vote.chat_id))
            except Exception:      # noqa: BLE001 — доказать нельзя
                current = None
                applied_token = None
            if current is not None and current == proposal:
                duration = 0
                try:
                    duration = int(vote.intent.get("duration_seconds") or 0)
                except (TypeError, ValueError):
                    duration = 0
                # baseline записан ДО apply; если запись токена не пережила
                # рестарт, восстанавливаем его из текущей ревизии — иначе
                # expire_roles не сможет безопасно вернуть прежнюю личность.
                baseline = dict(vote.baseline or {})
                baseline["applied_token"] = applied_token
                if await self._store_write("transition",
                        vote.vote_id, expected=(VOTE_EXECUTING,),
                        state=VOTE_EXECUTED,
                        result=self._pending_result(vote.result or {}, vote),
                        execution_ref=f"persona:{vote.chat_id}",
                        baseline=baseline,
                        role_until=(int(self._now()) + duration
                                    if duration > 0 else None)):
                    await self._store_write("record_event",
                        vote.vote_id, "execution_recovered", actor="system")
                    await asyncio.to_thread(self._complete_delivery, vote, f"persona:{vote.chat_id}")
                    await asyncio.to_thread(self.release_vote_claim, vote, "execution_recovered")
                return
        await self._fail_execution(
            vote, "outcome_unknown", dict(vote.result or {}),
            attention=True)

    #: Durable cursor name for bounded EXECUTING-order reconciliation.
    RECONCILE_CURSOR_NAME = "shop_vote_reconcile_orders"

    def reconcile_orders(self, *, limit: int = 20) -> list[str]:
        """Settle terminal votes for a bounded page of EXECUTING orders.

        Performance contract (incident 2026-12-15): never hydrate every
        active/delivered order with full event/idempotency history on the
        event loop. One call reads one keyset page of EXECUTING orders from
        the ``(status, order_id)`` index (bounded by ``limit``), hydrates the
        page's history/idempotency in batched queries, fetches the latest
        terminal votes for the whole page in one batched query, and stores a
        durable cursor so every order is eventually examined (no age cut, no
        starvation). A concurrent call skips rather than overlapping.
        """
        if not self._reconcile_lock.acquire(blocking=False):
            self._last_reconcile_metrics = {
                "skipped_overlap": True, "scanned": 0, "settled": 0,
                "limit": int(limit),
            }
            return []
        started = time.monotonic()
        shop_store = getattr(self._orders, "store", None)
        shop_metrics = getattr(shop_store, "metrics", None)
        before_shop = dict(shop_metrics()) if callable(shop_metrics) else {}
        vote_metrics = getattr(self._store, "metrics", None)
        before_vote = dict(vote_metrics()) if callable(vote_metrics) else {}
        settled: list[str] = []
        scanned = 0
        cursor_before = ""
        cursor_after = ""
        page_limit = max(1, int(limit))
        try:
            get_cursor = getattr(shop_store, "get_runtime_cursor", None)
            set_cursor = getattr(shop_store, "set_runtime_cursor", None)
            cursor_before = (str(get_cursor(self.RECONCILE_CURSOR_NAME) or "")
                             if callable(get_cursor)
                             else self._order_reconcile_cursor)
            lister = getattr(shop_store, "executing_orders_page", None)
            used_cursor = True
            if callable(lister):
                try:
                    try:
                        candidates = list(lister(
                            limit=page_limit,
                            after_order_id=cursor_before or None,
                            hydrate_meta=False))
                    except TypeError:
                        candidates = list(lister(
                            limit=page_limit,
                            after_order_id=cursor_before or None))
                except Exception:      # noqa: BLE001
                    logger.warning("[shop-vote] reconcile read failed",
                                   exc_info=True)
                    return settled
            else:
                used_cursor = False
                active_lister = getattr(shop_store, "active_slot_orders", None)
                if not callable(active_lister):
                    return settled
                try:
                    candidates = [order for order in active_lister()
                                  if order.status is OrderStatus.EXECUTING]
                except Exception:      # noqa: BLE001
                    logger.warning("[shop-vote] reconcile read failed",
                                   exc_info=True)
                    return settled
                candidates = candidates[:page_limit]
            scanned = len(candidates)
            if not candidates:
                # End of the ordered set: wrap to the beginning next tick so
                # newly-terminal/re-covered EXECUTING orders are revisited.
                if cursor_before:
                    if callable(set_cursor):
                        set_cursor(self.RECONCILE_CURSOR_NAME, "")
                    self._order_reconcile_cursor = ""
                    cursor_after = ""
                return settled
            order_ids = [order.order_id for order in candidates]
            latest_reader = getattr(self._store, "latest_terminal_votes", None)
            if callable(latest_reader):
                votes_by_order = latest_reader(order_ids)
            else:
                votes_by_order = {}
                for oid in order_ids:
                    terminal = [v for v in self._store.list_for_order(oid)
                                if v.state in (VOTE_EXECUTED, VOTE_EXPIRED,
                                               VOTE_REJECTED, VOTE_FAILED,
                                               VOTE_CANCELLED)]
                    if terminal:
                        votes_by_order[oid] = terminal[-1]
            moment = datetime.now(timezone.utc)
            for order in candidates:
                if len(settled) >= int(limit):
                    break
                vote = votes_by_order.get(order.order_id)
                if vote is None:
                    continue
                # The acquisition guard is released by the dedicated
                # ``_reconcile_acquisition_guards`` pass AFTER any deferred
                # settlement retry. Releasing it here (before settlement)
                # would lose the only retry row for an executed moderation
                # vote.
                financial = str(getattr(order.financial_state, "value",
                                        order.financial_state or ""))
                if vote.kind == KIND_MODERATION \
                        and vote.state == VOTE_EXECUTED:
                    intent = (vote.intent
                              if isinstance(vote.intent, Mapping) else {})
                    periodic = isinstance(intent.get("schedule"), Mapping) \
                        and bool(intent.get("schedule"))
                    if periodic or str(vote.execution_ref or "").startswith(
                            "directive:"):
                        # A periodic moderation order is delivered only by
                        # the directive settlement after a real occurrence.
                        continue
                if vote.state in (VOTE_EXECUTED, VOTE_EXPIRED):
                    if self._complete_delivery(
                            vote, vote.execution_ref or vote.vote_id,
                            order=order):
                        settled.append(vote.vote_id)
                    continue
                if financial in ("refund_pending", "refunded",
                                 "refund_attention"):
                    continue
                if vote.kind == KIND_MODERATION:
                    attention = str(vote.failure_reason) == "outcome_unknown"
                    scenario = (
                        RefundScenario.SYSTEM_DELIVERY_FAILURE
                        if attention or vote.state == VOTE_FAILED
                        else RefundScenario.MODERATION_VOTE_NOT_PASSED)
                    release = getattr(shop_store,
                                      "release_moderation_reservation", None)
                    if callable(release):
                        release(order.order_id)
                    self._refund(order, scenario=scenario,
                                 reason=f"reconciled_{vote.state}",
                                 attention=attention)
                    settled.append(vote.vote_id)
                    continue
                if vote.state == VOTE_CANCELLED:
                    self._refund(order, scenario=RefundScenario.
                                 BUYER_CANCELLED_BEFORE_EXECUTION,
                                 reason="reconciled_cancelled")
                elif vote.state == VOTE_FAILED:
                    self._refund(
                        order,
                        scenario=RefundScenario.SYSTEM_DELIVERY_FAILURE,
                        reason="reconciled_failed",
                        attention=(str(vote.failure_reason)
                                   == "outcome_unknown"))
                else:
                    # Проигрыш голосования по личности не возвращается, но
                    # заказ обязан выйти из executing честным «не выполнено».
                    try:
                        self._orders.mark_failed(
                            order.order_id,
                            expected_version=order.version,
                            idempotency_key=(
                                f"shop-vote-failed:{order.order_id}"),
                            failure_reason="vote_not_passed", now=moment)
                    except Exception:      # noqa: BLE001 — уже терминален
                        logger.info("[shop-vote] reconcile mark_failed skipped "
                                    "| order=%s", order.order_id)
                settled.append(vote.vote_id)
            # The cursor advances over the examined page even when some
            # orders are still waiting for their vote; a full pass therefore
            # drains every EXECUTING order without aging anyone out.
            if used_cursor and candidates:
                next_cursor = candidates[-1].order_id
                if len(candidates) < page_limit:
                    next_cursor = ""       # reached the end; wrap next tick
                if callable(set_cursor):
                    set_cursor(self.RECONCILE_CURSOR_NAME, next_cursor)
                self._order_reconcile_cursor = next_cursor
                cursor_after = next_cursor
        finally:
            after_shop = dict(shop_metrics()) if callable(shop_metrics) else {}
            after_vote = dict(vote_metrics()) if callable(vote_metrics) else {}
            elapsed = time.monotonic() - started
            self._last_reconcile_metrics = {
                "duration_ms": round(elapsed * 1000.0, 3),
                "limit": page_limit,
                "scanned": scanned,
                "settled": len(settled),
                "cursor_before": cursor_before,
                "cursor_after": cursor_after,
                "sql_statements": (
                    int(after_shop.get("sql_statements", 0))
                    - int(before_shop.get("sql_statements", 0))
                    + int(after_vote.get("sql_statements", 0))
                    - int(before_vote.get("sql_statements", 0))),
                "shop_sql_statements": (
                    int(after_shop.get("sql_statements", 0))
                    - int(before_shop.get("sql_statements", 0))),
                "vote_sql_statements": (
                    int(after_vote.get("sql_statements", 0))
                    - int(before_vote.get("sql_statements", 0))),
                "shop_lock_wait_seconds": (
                    float(after_shop.get("lock_wait_seconds", 0.0))
                    - float(before_shop.get("lock_wait_seconds", 0.0))),
                "vote_busy_retries": (
                    int(after_vote.get("busy_retries", 0))
                    - int(before_vote.get("busy_retries", 0))),
            }
            self._reconcile_lock.release()
        if settled or scanned or elapsed >= 0.05:
            logger.info("[shop-vote] reconcile metrics | duration_ms=%.2f | "
                        "scanned=%d | settled=%d | sql=%d | lock_wait_ms=%.2f",
                        elapsed * 1000.0, scanned, len(settled),
                        self._last_reconcile_metrics["sql_statements"],
                        self._last_reconcile_metrics[
                            "shop_lock_wait_seconds"] * 1000.0)
        return settled

    # ── roles / rules expiry ───────────────────────────────────────────
    async def expire_roles(self, *, limit: int = 10) -> list[str]:
        expired: list[str] = []
        for vote in self._store.roles_due(self._now(), limit=limit):
            baseline = dict(vote.baseline or {})
            try:
                await self._persona.write(
                    int(vote.chat_id),
                    str(baseline.get("overrides") or ""),
                    expected_updated_at=baseline.get("applied_token"))
            except Exception as exc:      # noqa: BLE001
                reason = ("persona_conflict"
                          if exc.__class__.__name__ == "PersonaConflict"
                          else "restore_failed")
                # Не перезаписываем чужую более новую правку; фиксируем факт.
                await self._store_write("record_event",
                    vote.vote_id, "role_restore_skipped", actor="system",
                    detail=reason)
                if reason == "persona_conflict":
                    await self._store_write("transition",
                        vote.vote_id, expected=(VOTE_EXECUTED,),
                        state=VOTE_EXPIRED,
                        failure_reason="role_restore_conflict")
                    await asyncio.to_thread(self.release_vote_claim, vote, "role_expired")
                    expired.append(vote.vote_id)
                continue
            if await self._store_write("transition",
                    vote.vote_id, expected=(VOTE_EXECUTED,),
                    state=VOTE_EXPIRED):
                await self._store_write("record_event", vote.vote_id, "role_expired",
                                         actor="system")
                await asyncio.to_thread(self.release_vote_claim, vote, "role_expired")
                expired.append(vote.vote_id)
        return expired

    async def expire_rules(self, *, limit: int = 10) -> list[str]:
        finished: list[str] = []
        for rule in self._store.rules_due(self._now(), limit=limit):
            if await self._store_write("finish_rule", rule.rule_id, state=RULE_COMPLETED):
                await self._store_write("record_event",
                    rule.vote_id, "rule_completed", actor="system",
                    detail=f"seen={rule.seen_count} "
                           f"matched={rule.matched_count}")
                finished.append(rule.rule_id)
        return finished

    async def standing_rule_live(self, *, order_id: str) -> bool:
        """True when a delivered order still has an active standing rule."""
        if not order_id:
            return False
        for vote in self._store.list_for_order(str(order_id)):
            if vote.kind != KIND_MODERATION:
                continue
            if self._store.active_rules_for_vote(vote.vote_id):
                return True
        if self._db is not None:
            from services import managed_directives as md
            try:
                directives = await md.list_by_order(self._db, str(order_id))
            except Exception:      # noqa: BLE001 — no proof = not live
                directives = ()
            for directive in directives:
                if (directive.state in md.LIVE_STATES
                        and str((directive.targets or {}).get("kind") or "")
                        in ("moderation_periodic", "moderation_deferred",
                            "moderation_indefinite", "moderation_renewal")):
                    return True
        return False

    async def stop_standing_rule(
            self, *, order_id: str, actor_user_id: int | None = None,
            actor_source: str = "shop_panel",
            reason: str = "admin_stop") -> bool:
        """Stop future deletes of a delivered standing rule (admin seam).

        This stops only the standing obligation: an already-applied native
        effect is never reverted or refunded here. The rule row moves to
        ``cancelled``, so the event hook can no longer match it; the grant is
        revoked as defense in depth. The order/session stop bookkeeping stays
        in the existing panel/service-cancel seam.
        """
        if not order_id:
            return False
        stopped = False
        vote_ids: list[str] = []
        for vote in self._store.list_for_order(str(order_id)):
            if vote.kind != KIND_MODERATION:
                continue
            for rule in self._store.active_rules_for_vote(vote.vote_id):
                if await self._store_write("finish_rule",
                        rule.rule_id, state=RULE_CANCELLED,
                        failure_reason=str(reason)[:200]):
                    stopped = True
                    await self._store_write("record_event",
                        rule.vote_id, "rule_stopped", actor=str(actor_source),
                        detail=str(reason)[:120])
            if stopped and vote.vote_id not in vote_ids:
                vote_ids.append(vote.vote_id)
        if self._db is not None:
            from services import managed_directives as md
            try:
                directives = await md.list_by_order(self._db, str(order_id))
            except Exception:      # noqa: BLE001 — rule rows already stopped
                directives = ()
            for directive in directives:
                if (directive.state not in md.LIVE_STATES
                        or str((directive.targets or {}).get("kind") or "")
                        not in ("moderation_periodic", "moderation_deferred",
                                "moderation_indefinite", "moderation_renewal")):
                    continue
                try:
                    result = await md.cancel_directive(
                        self._db, directive.directive_id,
                        actor_user_id=actor_user_id,
                        actor_source=str(actor_source or "shop_panel"),
                        reason=str(reason or "admin_stop"),
                        now=int(self._now()))
                    stopped = bool(stopped or result.ok)
                except Exception:      # noqa: BLE001 — grant revoke is next
                    logger.warning(
                        "[shop-vote] periodic moderation cancel failed | "
                        "directive=%s", directive.directive_id, exc_info=True)
            try:
                await self.resume_deferred_continuations(
                    order_id=str(order_id))
            except Exception:      # noqa: BLE001 — cancellation stays durable
                logger.warning("[shop-vote] deferred continuation cancel "
                               "resume failed | order=%s", order_id,
                               exc_info=True)
        if stopped:
            for vote in self._store.list_for_order(str(order_id)):
                if vote.kind == KIND_MODERATION \
                        and vote.vote_id not in vote_ids:
                    vote_ids.append(vote.vote_id)
        for vote_id in vote_ids:
            vote = self._store.get(vote_id)
            if vote is None:
                continue
            try:
                await self._grants.revoke_grant(
                    vote.grant_id, f"standing_rule_stop:{reason}"[:128])
            except Exception:      # noqa: BLE001 — rule row is already stopped
                logger.warning("[shop-vote] standing rule grant revoke failed | "
                               "vote=%s", vote_id, exc_info=True)
        return stopped

    async def _deletion_scope_stopped(self, chat_id: int) -> bool:
        try:
            from services import action_grants as _ag
            scope = _ag.scope_key_for(int(chat_id))
            return bool(await self._grants.is_stopped(scope))
        except Exception:
            return True

    async def _attempt_rule_deletion(self, rule_id: str, *, chat_id: int,
                                     message_id: int, event_key: str = "",
                                     now: int | None = None) -> bool:
        """Run one coordinated physical deletion for a matched rule event.

        All rules/orders for the same ``(chat_id, message_id)`` share one
        durable deletion row; only a claimed caller invokes Telegram.  A
        cancellation/expiry is checked at claim time, a provider 429 stores
        its Retry-After without terminating the series, and an ambiguous
        failure remains ``unknown`` instead of being retried blindly.
        """
        moment = int(self._now() if now is None else now)
        prepared = await self._store_write(
            "prepare_rule_deletion", rule_id, message_id=int(message_id),
            now=moment)
        if not isinstance(prepared, Mapping) or not prepared.get("allowed"):
            reason = str((prepared or {}).get("reason") or "")
            if reason in ("rule_expired", "rule_inactive", "rule_not_started"):
                await self._store_write(
                    "settle_rule_event", str(rule_id), int(message_id),
                    state=("expired" if reason in ("rule_expired",
                                                   "rule_not_started")
                           else "cancelled"),
                    reason=reason, now=moment)
            return False
        state = str(prepared.get("state") or "")
        if state in ("applied", "absent"):
            # Another rule/ground already settled the shared deletion: reflect
            # that confirmed outcome on this rule's own event without a call
            # and without overwriting the stored result.
            await self._store_write(
                "settle_rule_event", str(rule_id), int(message_id),
                state=("deleted" if state == "applied" else "absent"),
                reason="already_settled", now=moment)
            return False
        if await self._deletion_scope_stopped(int(chat_id)):
            await self._store_write(
                "settle_message_deletion", int(chat_id), int(message_id),
                state="cancelled", reason="emergency_stop",
                ground_key=f"rule:{rule_id}", rule_id=str(rule_id),
                now=moment)
            return False
        claim = await self._store_write(
            "claim_message_deletion", int(chat_id), int(message_id),
            ground_key=f"rule:{rule_id}", rule_id=str(rule_id), now=moment)
        if not isinstance(claim, Mapping) or not claim.get("claim"):
            claim_state = str((claim or {}).get("state") or "")
            claim_reason = str((claim or {}).get("reason") or "")
            if claim_reason == "outcome_unknown" \
                    or claim_state in ("unknown", "in_flight"):
                # A prior attempt may already have reached Telegram. Record
                # the honest unknown outcome; never repeat the network call.
                await self._store_write(
                    "settle_message_deletion", int(chat_id), int(message_id),
                    state="unknown", reason="outcome_unknown",
                    ground_key=f"rule:{rule_id}", rule_id=str(rule_id),
                    now=moment)
                await self._store_write(
                    "record_event", self._rule_vote_id(rule_id),
                    "rule_delete_failed", actor="system",
                    detail=(f"message={int(message_id)};"
                            "reason=outcome_unknown"))
            elif claim_reason == "already_settled" \
                    and claim_state in ("applied", "absent"):
                await self._store_write(
                    "settle_rule_event", str(rule_id), int(message_id),
                    state=("deleted" if claim_state == "applied"
                           else "absent"),
                    reason="already_settled", now=moment)
            elif claim_reason in ("rule_expired", "rule_inactive",
                                  "rule_not_started"):
                await self._store_write(
                    "settle_rule_event", str(rule_id), int(message_id),
                    state=("expired" if claim_reason in ("rule_expired",
                                                         "rule_not_started")
                           else "cancelled"),
                    reason=claim_reason, now=moment)
            return False
        try:
            await self._bot.delete_message(chat_id=int(chat_id),
                                           message_id=int(message_id))
        except Exception as exc:      # noqa: BLE001 — typed outcome per object
            from services import shop_moderation_intent as moderation
            retry_after = None
            try:
                retry_after = moderation._telegram_retry_after(exc)
            except Exception:
                retry_after = None
            if retry_after is None:
                try:
                    retry_after = _retry_after_seconds(exc)
                except Exception:
                    retry_after = None
            reason = ""
            try:
                reason = moderation.classify_telegram_failure(
                    exc, moderation.CAP_DELETE_MESSAGE)
            except Exception:
                reason = "telegram_failed"
            if retry_after is not None:
                retry_at = moment + int(retry_after)
                await self._store_write(
                    "settle_message_deletion", int(chat_id), int(message_id),
                    state="retry_after", reason="telegram_retry_after",
                    ground_key=f"rule:{rule_id}", rule_id=str(rule_id),
                    retry_after_at=retry_at, now=moment,
                    result={"retry_after": int(retry_after)})
                await self._store_write(
                    "record_event", self._rule_vote_id(rule_id),
                    "rule_delete_retry_after", actor="system",
                    detail=f"message={int(message_id)};retry_after={int(retry_after)}")
                return False
            permission = reason in (
                "bot_cannot_delete", "bot_unavailable", "chat_unavailable",
                "bot_cannot_restrict")
            if permission:
                await self._store_write(
                    "settle_message_deletion", int(chat_id), int(message_id),
                    state="permission", reason=reason,
                    ground_key=f"rule:{rule_id}", rule_id=str(rule_id),
                    now=moment)
                await self._store_write(
                    "record_event", self._rule_vote_id(rule_id),
                    "rule_paused_permission", actor="system",
                    detail=f"message={int(message_id)};reason={reason}")
                return False
            absent_reasons = {"message_not_found", "message_already_deleted"}
            invalid_reasons = {"message_id_invalid", "message_invalid"}
            too_old_reasons = {"message_too_old"}
            undeletable_reasons = {"message_undeletable"}
            if reason in absent_reasons:
                final_state = "absent"
            elif reason in invalid_reasons:
                final_state = "invalid"
            elif reason in too_old_reasons:
                final_state = "too_old"
            elif reason in undeletable_reasons:
                final_state = "failed"
            elif reason in ("telegram_failed", "telegram_rejected"):
                final_state = "unknown" if reason == "telegram_failed" else "failed"
            else:
                final_state = "failed"
            await self._store_write(
                "settle_message_deletion", int(chat_id), int(message_id),
                state=final_state, reason=reason,
                ground_key=f"rule:{rule_id}", rule_id=str(rule_id),
                now=moment)
            await self._store_write(
                "record_event", self._rule_vote_id(rule_id),
                "rule_delete_failed", actor="system",
                detail=f"message={int(message_id)};reason={reason}")
            return False
        await self._store_write(
            "settle_message_deletion", int(chat_id), int(message_id),
            state="applied", reason="deleted", ground_key=f"rule:{rule_id}",
            rule_id=str(rule_id), now=moment,
            result={"message_id": int(message_id),
                    "event_key": str(event_key or "")})
        await self._store_write(
            "record_event", self._rule_vote_id(rule_id), "rule_deleted",
            actor="system", detail=f"message={int(message_id)}")
        return True

    def _rule_vote_id(self, rule_id: str) -> str:
        try:
            rule = self._store.rule(str(rule_id))
            return str(rule.vote_id) if rule is not None else str(rule_id)
        except Exception:
            return str(rule_id)

    async def retry_rule_deletions(self, *, limit: int | None = None) -> int:
        """Retry due pending deletions (429 after Retry-After) once each."""
        now = int(self._now())
        try:
            pending = await asyncio.to_thread(
                self._store.rule_pending_deletions, now=now, limit=limit)
        except Exception:
            return 0
        deleted = 0
        for item in pending:
            rule_id = str(item.get("rule_id") or "")
            chat_id = int(item.get("chat_id") or 0)
            message_id = int(item.get("message_id") or 0)
            if not rule_id or not chat_id or not message_id:
                continue
            if await self._attempt_rule_deletion(
                    rule_id, chat_id=chat_id, message_id=message_id,
                    now=now):
                deleted += 1
        return deleted

    async def handle_message(self, *, chat_id: int, user_id: int,
                             message_id: int,
                             media_kind: str | None = None,
                             event_key: str = "",
                             event_time: int | None = None,
                             media_group_id: str = "") -> bool:
        """Единый событийный путь удаления новых сообщений цели.

        The store atomically records the unique event, increments the counter
        and computes the ordinal before any network call.  Several rules that
        match the same physical message advance their own counters but share
        one deletion record/attempt and one confirmed outcome.
        """
        rules = self._store.active_rules(int(chat_id), int(user_id))
        if not rules:
            return False
        actual_kind = str(media_kind or "").strip().lower()
        now = int(self._now())
        moment = int(event_time if event_time is not None else now)
        deleted = False
        for rule in rules:
            if int(message_id) <= 0:
                continue
            outcome = await self._store_write(
                "record_rule_message", rule.rule_id,
                chat_id=int(chat_id), target_user_id=int(user_id),
                message_id=int(message_id), media_kind=actual_kind,
                event_time=moment, media_group_id=str(media_group_id or ""),
                now=now)
            if not isinstance(outcome, Mapping):
                continue
            reason = str(outcome.get("reason") or "")
            if reason == "rule_expired":
                await self._store_write(
                    "record_event", rule.vote_id, "rule_expired",
                    actor="system", detail=f"seen={rule.seen_count}")
                continue
            if not outcome.get("inserted") or not outcome.get("matched"):
                continue
            if await self._attempt_rule_deletion(
                    rule.rule_id, chat_id=int(chat_id),
                    message_id=int(message_id), event_key=event_key,
                    now=now):
                deleted = True
        return deleted

    # ── cleanup ────────────────────────────────────────────────────────
    def _mark_settlement_pending(self, vote_id: str) -> None:
        """Persist a durable retry obligation after a failed settlement."""
        fresh = self._store.get(str(vote_id))
        if fresh is None or fresh.state != VOTE_EXECUTED:
            return
        result = dict(fresh.result or {})
        if result.get("settlement_pending"):
            return
        result["settlement_pending"] = True
        self._store.transition(
            fresh.vote_id, expected=(VOTE_EXECUTED,),
            state=VOTE_EXECUTED, result=result)

    def _clear_settlement_pending(self, vote_id: str) -> None:
        fresh = self._store.get(str(vote_id))
        if fresh is None or fresh.state != VOTE_EXECUTED:
            return
        result = dict(fresh.result or {})
        if "settlement_pending" not in result:
            return
        result.pop("settlement_pending", None)
        self._store.transition(
            fresh.vote_id, expected=(VOTE_EXECUTED,),
            state=VOTE_EXECUTED, result=result)

    async def _cleanup_poll(self, vote: VoteRecord) -> None:
        """Remove temporary controls and unpin exactly this finished poll.

        Owner contract: the poll and result stay in chat/history, but the
        finished or cancelled poll is no longer pinned so it does not keep an
        obsolete decision at the top.  Other pins and parallel active votes
        are never touched.  Explicitly legacy rows keep their historical delete
        behaviour.
        """
        # Release the protected pending claim on every terminal outcome
        # (executed/rejected/cancelled/expired/failed) and on restart recovery.
        # A failed moderation settlement keeps its transient guard until the
        # durable retry promotes it (never release a paid effect unaccounted).
        fresh = self._store.get(vote.vote_id) or vote
        pending_settlement = bool(
            str(getattr(fresh.state, "value", fresh.state))
            == VOTE_EXECUTED
            and str(fresh.kind) == KIND_MODERATION
            and (fresh.result or {}).get("settlement_pending"))
        if not pending_settlement:
            await asyncio.to_thread(self.release_vote_claim,
                fresh, str(getattr(fresh.state, "value", fresh.state))
                or "vote_closed")
        if vote.message_id and not conditions.is_v60(vote):
            try:
                await self._bot.delete_message(
                    chat_id=int(vote.chat_id), message_id=int(vote.message_id))
            except Exception as exc:      # noqa: BLE001 — итог уже записан
                await self._store_write("record_event",
                    vote.vote_id, "poll_cleanup_failed", actor="system",
                    detail=exc.__class__.__name__)
        if vote.control_message_id:
            await self._delete_message(int(vote.chat_id),
                                       int(vote.control_message_id))
        await self._unpin_poll(vote)

    @staticmethod
    def _poll_cleanup_terminal_error(exc: BaseException) -> bool:
        """Permanent unpin failure: target/message/permission unavailable.

        A deleted poll message or explicit Bot API refusal cannot be fixed by
        retrying the same idempotent unpin; the outcome and result message are
        preserved independently. Transient/network/flood errors remain
        recoverable through the durable cleanup outbox.
        """
        try:
            from aiogram import exceptions as tg
            if isinstance(exc, (getattr(tg, "TelegramBadRequest", ()),
                                getattr(tg, "TelegramForbiddenError", ()),
                                getattr(tg, "TelegramNotFound", ()))):
                return True
        except Exception:      # noqa: BLE001
            pass
        return False

    @staticmethod
    def _poll_cleanup_retry_after(exc: BaseException) -> int | None:
        raw = getattr(exc, "retry_after", None)
        if raw is None:
            response = getattr(exc, "response", None)
            raw = getattr(getattr(response, "parameters", None),
                          "retry_after", None)
        try:
            value = int(float(raw)) if raw is not None else 0
        except (TypeError, ValueError):
            value = 0
        return value if value > 0 else None

    async def _unpin_poll(self, vote: VoteRecord,
                          *, claim: bool = True) -> bool:
        """Durably unpin exactly this vote's finished poll.

        The pending obligation lives in ``result_json.poll_cleanup`` and is
        claimed with a token/lease (same pattern as public result delivery).
        A crash or Telegram failure leaves the effect/result untouched and is
        retried independently by :meth:`retry_pending_poll_cleanups`. Other
        pins and parallel active votes are never touched.
        """
        if not conditions.is_v60(vote):
            return False
        message_id = int(getattr(vote, "message_id", 0) or 0)
        if message_id <= 0:
            return False
        unpinner = getattr(self._bot, "unpin_chat_message", None)
        if not callable(unpinner):
            return False
        if claim:
            if not await self._store_write(
                    "ensure_poll_cleanup_pending", vote.vote_id):
                return False
            token = uuid.uuid4().hex
            claimed = await self._store_write(
                "claim_poll_cleanup",
                vote.vote_id, token=token, now=int(self._now()))
            if claimed is None:
                return False
        else:
            marker = (vote.result or {}).get("poll_cleanup")
            token = str((marker or {}).get("token") or "")
            if not token:
                return False
        try:
            await unpinner(chat_id=int(vote.chat_id), message_id=message_id)
        except Exception as exc:      # noqa: BLE001 — cleanup independent
            terminal = self._poll_cleanup_terminal_error(exc)
            retry_after = self._poll_cleanup_retry_after(exc)
            reason = str(getattr(exc, "message", "") or exc or
                         exc.__class__.__name__)
            detail = f"{exc.__class__.__name__}:{reason}"[:160]
            await self._store_write(
                "fail_poll_cleanup", vote.vote_id, token=token, reason=detail,
                now=int(self._now()),
                retry_in=(retry_after if retry_after is not None else 60),
                terminal=terminal)
            await self._store_write(
                "record_event", vote.vote_id,
                ("poll_unpin_skipped" if terminal else "poll_unpin_failed"),
                actor="system",
                detail=f"message={message_id};{detail}"[:500])
            if terminal:
                await self._store_write(
                    "record_event", vote.vote_id, "poll_unpinned",
                    actor="system",
                    detail=f"message={message_id};unavailable=true")
            return False
        await self._store_write(
            "complete_poll_cleanup", vote.vote_id, token=token,
            now=int(self._now()), outcome="unpinned")
        await self._store_write(
            "record_event", vote.vote_id, "poll_unpinned", actor="system",
            detail=f"message={message_id}")
        return True

    async def retry_pending_poll_cleanups(self, *, limit: int = 10
                                          ) -> list[str]:
        """Retry durable unpin obligations without touching vote outcome."""
        cleaned: list[str] = []
        try:
            votes = await self._store_write(
                "pending_poll_cleanups",
                int(self._now()), limit=max(1, int(limit)))
        except Exception:      # noqa: BLE001 — other recovery still runs
            logger.warning("[shop-vote] cleanup outbox read failed",
                           exc_info=True)
            return cleaned
        for vote in votes:
            try:
                if await self._unpin_poll(vote):
                    cleaned.append(vote.vote_id)
            except Exception:      # noqa: BLE001 — next tick retries
                logger.warning("[shop-vote] pending unpin retry failed | "
                               "vote=%s", vote.vote_id, exc_info=True)
        return cleaned

    async def _pin_poll(self, chat_id: int, message_id: int) -> bool:
        """Pin the poll message itself with a native notification.

        Idempotent: re-pinning the same message is a no-op reorder.  Never
        unpins, never touches admin pins, never cleans up old pins.
        """
        pinner = getattr(self._bot, "pin_chat_message", None)
        if not callable(pinner):
            return False
        try:
            await pinner(chat_id=int(chat_id), message_id=int(message_id),
                         disable_notification=False)
            return True
        except Exception:      # noqa: BLE001 — recorded, not fatal to publish
            logger.warning("[shop-vote] poll pin failed | chat=%s | message=%s",
                           chat_id, message_id, exc_info=True)
            return False

    async def _ensure_pinned(self, vote: VoteRecord) -> bool:
        """Confirm the poll pin before any paid effect is executed.

        A failed publication pin is recoverable: the same poll message is
        re-pinned (never a new poll, never a second mass notification).  Only
        a confirmed pin lets execution proceed; an impossible pin is a
        terminal cancellation with refund, not a silently shortened term.
        """
        fresh = self._store.get(vote.vote_id) or vote
        if self._decision_mode(fresh) != DECISION_POLL:
            return True
        if not fresh.message_id:
            return False
        if fresh.pinned_message_id:
            return True
        message_id = int(fresh.message_id)
        ok = await self._pin_poll(int(fresh.chat_id), message_id)
        if ok:
            try:
                await self._store_write("mark_pinned",
                    fresh.vote_id, pinned_message_id=message_id)
            except Exception:      # noqa: BLE001 — event still records proof
                pass
            await self._store_write("record_event",
                fresh.vote_id, "poll_pinned", actor="system",
                detail=f"message={message_id};recovered=true")
            return True
        await self._store_write("record_event",
            fresh.vote_id, "poll_pin_failed", actor="system",
            detail=f"message={message_id};execution_blocked=true")
        return False

    async def _delete_message(self, chat_id: int, message_id: int) -> bool:
        try:
            await self._bot.delete_message(chat_id=int(chat_id),
                                           message_id=int(message_id))
            return True
        except Exception:      # noqa: BLE001 — остаточное сообщение без прав
            return False

    # ── public result (existing Writer + durable one-shot delivery) ─────
    @staticmethod
    def _pending_result(result: Mapping[str, Any] | None,
                        vote: VoteRecord | None = None) -> dict[str, Any]:
        """Mark terminal result public/cleanup obligations before side effects.

        Both the public result message and the unpin of the finished v60 poll
        are durable outboxes inside ``result_json`` so a crash after the
        effect (or a failed Telegram edit/unpin) recovers independently
        without re-opening/re-running the vote.
        """
        payload = dict(result or {})
        current = (vote.result if vote is not None
                   and isinstance(vote.result, Mapping) else {})
        marker = payload.get("public_result")
        current_marker = current.get("public_result")
        sent_marker = None
        for candidate in (current_marker, marker):
            if isinstance(candidate, Mapping) and str(
                    candidate.get("state") or "") == "sent":
                sent_marker = dict(candidate)
                break
        if sent_marker is not None:
            payload["public_result"] = sent_marker
        elif not isinstance(marker, dict) or str(
                marker.get("state") or "") != "sent":
            payload["public_result"] = {
                "state": "pending",
                "attempts": int((marker if isinstance(marker, Mapping)
                                 else {}).get("attempts") or 0),
            }
        if (vote is not None and conditions.is_v60(vote)
                and int(getattr(vote, "message_id", 0) or 0) > 0):
            if not isinstance(payload.get("poll_cleanup"), dict):
                payload["poll_cleanup"] = {
                    "state": "pending", "attempts": 0, "next_at": 0}
        return payload

    @staticmethod
    def _result_correlation(vote: VoteRecord) -> str:
        return f"shop-vote-result:{vote.vote_id}"

    @staticmethod
    def _vote_outcome_lead(yes: int, no: int,
                           result: Mapping[str, Any]) -> str:
        tally_reason = str((result or {}).get("reason") or "")
        if tally_reason == "tie":
            return (f"Голосование завершилось ничьей: {yes} за, "
                    f"{no} против.")
        if tally_reason == "no_votes":
            return "В голосовании никто не участвовал."
        return f"Голосование не прошло: {yes} за, {no} против."

    def _refund_state(self, order: Order | None) -> str:
        """Truthful money state: confirmed / pending / failed / not_paid.

        ``not_applicable`` means the paid service was delivered and no
        refund is due.  ``unknown`` is honest when no order is readable.
        """
        if order is None:
            return "unknown"
        if order.payment is None:
            return "not_paid"
        financial = str(getattr(order.financial_state, "value",
                                order.financial_state))
        if order.status is OrderStatus.REFUNDED \
                or financial == FinancialState.REFUNDED.value:
            return "confirmed"
        refund = order.refund
        if financial == FinancialState.REFUND_PENDING.value:
            return "pending"
        if financial == FinancialState.REFUND_ATTENTION.value:
            return "failed"
        if refund is not None and refund.status == "confirmed":
            return "confirmed"
        if refund is not None and refund.status == "pending":
            return "pending"
        if refund is not None and refund.status == "attention":
            return "failed"
        return "not_applicable"

    def _refund_phrase(self, order: Order | None) -> str:
        """Existing factual fallback wording for the actual money state."""
        state = self._refund_state(order)
        if state == "not_paid":
            quote = getattr(order, "quote", None)
            if quote is not None and int(quote.actual_price_xtr) <= 0:
                # A free operation never had anything to charge.
                return ""
            return "Оплата не производилась."
        return {
            "confirmed": "Оплата возвращена.",
            "pending": "Оплата возвращается.",
            "failed": "Возврат оплаты требует ручной проверки.",
            "unknown": "Состояние оплаты уточняется.",
        }.get(state, "")

    def _effect_state(self, vote: VoteRecord) -> str:
        """applied / scheduled / partial / pending / not_applied / unknown."""
        result = vote.result if isinstance(vote.result, Mapping) else {}
        declared = str(result.get("effect_state") or "")
        if declared in ("applied", "scheduled", "partial", "pending",
                        "deferred", "not_applied", "failed", "unknown"):
            # The execution owner records the real outcome with its durable
            # transition; never re-derive a stronger claim from the generic
            # vote state alone.
            return declared
        if vote.state == VOTE_EXECUTED:
            if bool(result.get("effect_periodic")) \
                    or str(vote.execution_ref or "").startswith("directive:"):
                return "scheduled"
            return "applied"
        if vote.state in (VOTE_REJECTED, VOTE_CANCELLED):
            return "not_applied"
        if vote.state == VOTE_FAILED:
            reason = str(vote.failure_reason or "")
            if reason in ("outcome_unknown",) \
                    or bool(result.get("execution_deferred")):
                return "unknown"
            return "not_applied"
        if vote.state in (VOTE_APPROVED, VOTE_EXECUTING):
            return "pending"
        return "unknown"

    async def _identity_label(self, user_id: Any, fallback: str = "") -> str:
        """Canonical role label: display name/username plus the real user id.

        The identity registry is the existing authoritative store; a missing
        or unreadable row degrades to the numeric id instead of inventing a
        name or assuming the target performed another participant's role.
        """
        uid = _int_or_none(user_id)
        label = str(fallback or "").strip()
        if uid is None:
            return label
        row = None
        getter = getattr(self._db, "get_tg_identity", None) \
            if self._db is not None else None
        if callable(getter):
            try:
                value = getter(int(uid))
                if hasattr(value, "__await__"):
                    value = await value
                row = value if isinstance(value, Mapping) else None
            except Exception:      # noqa: BLE001 — identity is advisory
                row = None
        if isinstance(row, Mapping):
            name = " ".join(
                part for part in (
                    str(row.get("first_name") or "").strip(),
                    str(row.get("last_name") or "").strip()) if part).strip()
            username = str(row.get("username") or "").strip().lstrip("@")
            label = label or name or username
        label = moderation.sanitize_target_label(label)
        if not label:
            return f"участник #{uid}"
        return f"{label} (#{uid})"

    def _voter_ids(self, vote: VoteRecord) -> tuple[list[int], list[int]]:
        """Only ballots inside the declared voting period decide the result."""
        try:
            ballots = self._store.ballots(vote.vote_id)
        except Exception:      # noqa: BLE001 — no proof, no invented voters
            return [], []
        closes_at = int(vote.closes_at or 0)
        yes: list[int] = []
        no: list[int] = []
        for ballot in ballots:
            if ballot.retracted:
                continue
            if closes_at > 0 and ballot.updated_at > 0 \
                    and int(ballot.updated_at) > closes_at:
                continue
            if ballot.choice == OPTION_YES:
                yes.append(int(ballot.user_id))
            elif ballot.choice == OPTION_NO:
                no.append(int(ballot.user_id))
        return yes, no

    async def _result_facts(self, vote: VoteRecord) -> dict[str, Any]:
        fresh = self._store.get(vote.vote_id) or vote
        result = dict(fresh.result or {})
        intent = fresh.intent if isinstance(fresh.intent, Mapping) else {}
        document = self._verified_policy(fresh) or {}
        effect = (document.get("effect")
                  if isinstance(document.get("effect"), Mapping) else {})
        target = (document.get("target")
                  if isinstance(document.get("target"), Mapping) else {})
        order = _order_of(self._orders, fresh.order_id)
        yes = result.get("yes")
        no = result.get("no")
        tallied = ("approved" in result
                   and bool(result.get("tally_verified", True)))
        outcome_verified = bool(result.get("outcome_verified"))
        reason = str(result.get("reason")
                     or result.get("failure_reason")
                     or fresh.failure_reason or "")
        approved = result.get("approved")
        decision_mode = self._decision_mode(fresh)
        owner_mode = decision_mode in (DECISION_OWNER_CONFIRMATION,
                                       DECISION_OWNER_DIRECT)
        owner_confirmed = bool(
            owner_mode
            and result.get("confirmed") is not False
            and (result.get("confirmed_by") is not None
                 or result.get("confirmed_at") is not None))
        if fresh.state == VOTE_CANCELLED:
            outcome = "cancelled"
        elif fresh.state == VOTE_FAILED:
            # Terminal failure never keeps an approved/pending public claim:
            # a positive tally (or owner confirmation) whose execution failed
            # is a passed decision whose action was NOT applied.
            approved_decision = bool((tallied and approved is True)
                                     or owner_confirmed)
            outcome = "execution_failed" if approved_decision else "failed"
        elif not tallied:
            # Owner confirmation/direct approval has no poll tally, but it is
            # still a proven positive decision.  A proved negative decision
            # (active rejection or timeout) stays rejected; a mismatch-
            # invariant reject is a proven negative outcome without verified
            # vote split; anything else remains a technical failure.
            if owner_confirmed:
                outcome = "approved"
            elif owner_mode and (
                    result.get("confirmed") is False
                    or result.get("rejected_by") is not None
                    or str(fresh.failure_reason or "")
                    == "owner_confirmation_missing"):
                outcome = "rejected"
            elif outcome_verified and approved is False:
                if reason == "no_votes":
                    outcome = "no_votes"
                elif reason == "tie":
                    outcome = "tie"
                else:
                    outcome = "rejected"
            else:
                outcome = "failed"
        elif approved is True:
            outcome = "approved"
        elif reason == "no_votes" or (yes == 0 and no == 0):
            outcome = "no_votes"
        elif reason == "tie" or (
                isinstance(yes, int) and isinstance(no, int) and yes == no):
            outcome = "tie"
        else:
            outcome = "rejected"
        capability = str(result.get("effect_capability")
                         or intent.get("capability")
                         or effect.get("capability") or "")
        if "effect_indefinite" in result:
            indefinite = bool(result.get("effect_indefinite"))
        else:
            indefinite = bool(effect.get("indefinite")
                              or intent.get("indefinite"))
        duration = result.get("effect_term_seconds")
        if duration is None:
            duration = effect.get("duration_seconds")
        if duration is None:
            duration = intent.get("duration_seconds")
        projected = effect.get("projected_total_seconds")
        if projected is None:
            projected = intent.get("projected_total_seconds")
        existing = effect.get("existing_remaining_seconds")
        if existing is None:
            existing = intent.get("existing_remaining_seconds")
        schedule = effect.get("schedule") or intent.get("schedule")
        # Execution facts are authoritative for an applied effect; the frozen
        # quote/intent confirms the term for a vote that never applied.  The
        # original request is historical material and never overrides this.
        final_term = duration if duration is not None else projected
        original_request = str(fresh.proposal_text or "").strip()
        target_name = moderation.sanitize_target_label(
            intent.get("target_username") or target.get("username"))
        target_label = moderation.sanitize_target_label(
            intent.get("target_label") or target.get("label"))
        target_user_id = _int_or_none(
            intent.get("target_user_id") or target.get("user_id"))
        initiator_user_id = _int_or_none(
            document.get("initiator_user_id")
            or intent.get("initiator_user_id"))
        buyer_user_id = _int_or_none(fresh.buyer_user_id)
        confirmed_by = _int_or_none(result.get("confirmed_by"))
        rejected_by = _int_or_none(result.get("rejected_by"))
        target_identity = (
            await self._identity_label(
                target_user_id, target_label or target_name)
            if target_user_id is not None else
            (target_label or target_name
             or (f"сообщение #{intent.get('message_id')}"
                 if intent.get("message_id") else "")))
        initiator_identity = await self._identity_label(initiator_user_id)
        buyer_identity = await self._identity_label(buyer_user_id)
        confirmed_identity = await self._identity_label(confirmed_by)
        rejected_identity = await self._identity_label(rejected_by)
        voters_yes, voters_no = self._voter_ids(fresh)
        effect_state = self._effect_state(fresh)
        effect_applied_at = _int_or_none(result.get("effect_applied_at"))
        effect_until = _int_or_none(result.get("effect_until"))
        now = int(self._now())
        term_kind = "unknown"
        if capability in ("unmute", "unban", "kick", "delete_message",
                          "warn"):
            term_kind = "none"
        elif indefinite or bool(result.get("effect_periodic")):
            term_kind = "indefinite" if indefinite else "finite"
        elif effect_until is not None:
            term_kind = "finite"
        elif duration:
            term_kind = "finite"
        action_key = (moderation_action_key({"capability": capability})
                      if capability else None)
        if capability == "ban" and indefinite:
            action_key = "permanent_ban"
        action_label = MODERATION_ACTION_TITLES.get(action_key or "", "")
        media_filter = str(intent.get("match_media")
                           or effect.get("match_media") or "")
        if capability == moderation.CAP_MEDIA_RESTRICT and media_filter:
            action_label = moderation.media_restriction_action_label(
                media_filter)
        if fresh.kind == KIND_MODERATION:
            term_phrase = ""
            if term_kind == "indefinite":
                term_phrase = "бессрочно"
            elif final_term or duration:
                term_phrase = _human_seconds(final_term or duration)
            confirmed_goal = (
                f"{action_label or capability or 'модерационное действие'}: "
                f"{target_identity or 'цель не указана'}")
            if term_phrase:
                confirmed_goal += f", срок: {term_phrase}"
        else:
            confirmed_goal = original_request
        price = 0
        if order is not None and order.quote is not None:
            try:
                price = int(order.quote.actual_price_xtr or 0)
            except (TypeError, ValueError):
                price = 0
        return {
            "vote_id": fresh.vote_id,
            "kind": fresh.kind,
            "vote_state": fresh.state,
            "decision_mode": decision_mode,
            "goal": confirmed_goal,
            "original_request": original_request,
            "action": str(fresh.question or "").strip(),
            "action_label": action_label,
            "target": target_label or target_name,
            "target_identity": target_identity,
            "target_user_id": target_user_id,
            "target_username": target_name,
            "initiator_user_id": initiator_user_id,
            "initiator_identity": initiator_identity,
            "buyer_user_id": buyer_user_id,
            "buyer_identity": buyer_identity,
            "confirmed_by": confirmed_by,
            "confirmed_identity": confirmed_identity,
            "rejected_by": rejected_by,
            "rejected_identity": rejected_identity,
            "voters_yes": voters_yes,
            "voters_no": voters_no,
            "voters_total": len(voters_yes) + len(voters_no),
            "outcome": outcome,
            "yes": int(yes) if isinstance(yes, int) else None,
            "no": int(no) if isinstance(no, int) else None,
            "tallied": bool(tallied),
            "outcome_verified": outcome_verified,
            "capability": capability,
            "duration": int(duration) if duration else None,
            "indefinite": indefinite,
            "term_kind": term_kind,
            "final_term": int(final_term) if final_term else None,
            "extended": bool(projected is not None or existing is not None),
            "existing_remaining": (int(existing) if existing else None),
            "periodicity": self._periodicity_text(schedule),
            "media_filter": media_filter,
            "effect_state": effect_state,
            "effect_applied_at": effect_applied_at,
            "effect_until": effect_until,
            "effect_expired": bool(
                effect_until is not None and not indefinite
                and int(effect_until) <= now),
            "effect_ref": str(fresh.execution_ref or ""),
            "failure_reason": reason,
            "refund_state": self._refund_state(order),
            "price_xtr": price,
            "free": price <= 0,
            "now": now,
            "proposal_is_claim": bool(str(fresh.proposal_text or "").strip()),
        }

    @staticmethod
    def _periodicity_text(schedule: Any) -> str:
        if not isinstance(schedule, Mapping):
            return ""
        kind = str(schedule.get("kind") or "")
        if kind == "interval":
            every = _int_or_none(schedule.get("every"))
            return f"каждые {_human_seconds(every)}" if every else "по интервалу"
        if kind == "calendar":
            freq = str(schedule.get("freq") or "")
            at = str(schedule.get("at") or "")
            when = {"daily": "каждый день", "weekly": "каждую неделю",
                    "monthly": "каждый месяц"}.get(freq, "по расписанию")
            return f"{when} в {at}" if at else when
        return ""

    @staticmethod
    def _status_text(facts: Mapping[str, Any]) -> str:
        state = str(facts.get("vote_state") or "")
        outcome = str(facts.get("outcome") or "")
        effect = str(facts.get("effect_state") or "")
        if state == VOTE_PUBLISHING:
            return "предложение создаётся"
        if state == VOTE_OPEN:
            return "голосование идёт"
        if state == VOTE_FINALIZING:
            return "голосование завершается"
        if state == VOTE_APPROVED:
            return "предложение одобрено; действие ожидает применения"
        if state == VOTE_EXECUTING:
            return "действие ожидает применения"
        if state == VOTE_CANCELLED:
            return "отменено"
        if state == VOTE_EXPIRED:
            return "срок действия истёк"
        if state == VOTE_FAILED:
            if outcome == "execution_failed":
                return "голосование прошло, но действие не выполнено"
            return "не удалось достоверно завершить голосование"
        decision_mode = str(facts.get("decision_mode") or "")
        if decision_mode in (DECISION_OWNER_CONFIRMATION,
                             DECISION_OWNER_DIRECT) \
                and outcome == "rejected":
            if str(facts.get("failure_reason") or "") \
                    == "owner_confirmation_missing" \
                    or not facts.get("rejected_by"):
                return "владелец группы не подтвердил действие"
            return "отклонено владельцем"
        if outcome == "approved":
            if effect == "applied":
                return "принято; действие применено"
            if effect == "scheduled":
                return "принято; действие запланировано по расписанию"
            if effect == "deferred":
                return ("принято; участник отсутствует, действие применится "
                        "после его возвращения")
            if effect == "pending":
                return "принято; действие ожидает применения"
            if effect == "partial":
                return "принято; действие применено частично"
            if effect == "not_applied":
                return "принято; действие не применено"
            if effect == "failed":
                return "принято; действие завершилось ошибкой"
            return "принято; результат действия неизвестен"
        return {
            "rejected": "отклонено",
            "tie": "голосование завершилось ничьей",
            "no_votes": "голосование не состоялось: никто не голосовал",
            "execution_failed": "голосование прошло, но действие не выполнено",
            "cancelled": "отменено",
            "failed": "не удалось достоверно завершить голосование",
        }.get(outcome, "состояние не определено")

    @staticmethod
    def _term_text(facts: Mapping[str, Any]) -> str:
        if facts.get("indefinite") or facts.get("term_kind") == "indefinite":
            return "бессрочно"
        if facts.get("term_kind") == "none":
            return "не применяется"
        if facts.get("final_term"):
            return _human_seconds(facts["final_term"])
        if facts.get("duration"):
            return _human_seconds(facts["duration"])
        return "не указан"

    @staticmethod
    def _end_text(facts: Mapping[str, Any]) -> str:
        if facts.get("indefinite") or facts.get("term_kind") == "indefinite":
            return "срок окончания не установлен (бессрочно)"
        if facts.get("effect_expired"):
            return "срок истёк"
        until = _int_or_none(facts.get("effect_until"))
        if until is not None:
            when = datetime.fromtimestamp(
                int(until), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            now = _int_or_none(facts.get("now"))
            if now is not None and int(until) > int(now):
                return (f"{when} (через "
                        f"{_human_seconds(int(until) - int(now))})")
            return when
        if facts.get("term_kind") == "none":
            return "не применяется"
        if str(facts.get("effect_state") or "") in (
                "applied", "scheduled", "pending", "unknown"):
            return "точное время не зафиксировано"
        return "не наступило"

    @staticmethod
    def _facts_text(facts: Mapping[str, Any]) -> str:
        outcome_text = {
            "approved": "принято",
            "rejected": "отклонено",
            "tie": "ничья",
            "no_votes": "никто не голосовал",
            "execution_failed": "голосование прошло, но действие не выполнено",
            "cancelled": "отменено",
            "failed": "итог не определён",
        }.get(str(facts.get("outcome")), "итог не определён")
        action_text = (str(facts.get("action_label") or "").strip()
                       or str(facts.get("action") or "").strip()
                       or "модерационное действие")
        target_identity = str(
            facts.get("target_identity") or facts.get("target") or "").strip()
        lines = [
            "<Факты_голосования>",
            f"Статус: {ShopVoteLifecycle._status_text(facts)}",
            f"Цель предложения: {facts.get('goal') or 'не указана'}",
            f"Действие: {action_text}",
            f"Итог: {outcome_text}",
        ]
        if facts.get("tallied"):
            lines.append(
                f"Голоса: за {facts.get('yes', 0)}, против "
                f"{facts.get('no', 0)}")
        if target_identity:
            lines.append(f"Участник: {target_identity}")
        term_text = ShopVoteLifecycle._term_text(facts)
        if term_text not in ("не указан",):
            lines.append(f"Срок: {term_text}")
        elif facts.get("duration"):
            lines.append(f"Срок: {_human_seconds(facts['duration'])}")
        end_text = ShopVoteLifecycle._end_text(facts)
        if end_text and end_text != "не применяется":
            lines.append(f"Окончание: {end_text}")
        if facts.get("extended") and facts.get("final_term"):
            if facts.get("existing_remaining"):
                lines.append(
                    "Продление: уже действовало "
                    f"{_human_seconds(facts['existing_remaining'])}, "
                    f"итоговый срок "
                    f"{_human_seconds(facts['final_term'])}")
            else:
                lines.append(
                    f"Итоговый срок: {_human_seconds(facts['final_term'])}")
        if facts.get("periodicity"):
            lines.append(f"Периодичность: {facts['periodicity']}")
        if facts.get("media_filter"):
            filter_text = moderation.media_filter_phrase(
                facts["media_filter"]) or str(facts["media_filter"])
            lines.append(f"Фильтр: {filter_text}")
        lines.append("Роли (установлены сервером; не переставляй их):")
        if facts.get("initiator_identity"):
            lines.append(
                f"Инициатор предложения: {facts['initiator_identity']}")
        if facts.get("buyer_identity"):
            lines.append(f"Покупатель услуги: {facts['buyer_identity']}")
        if target_identity:
            lines.append(f"Цель действия: {target_identity}")
        decision_mode = str(facts.get("decision_mode") or "")
        if facts.get("confirmed_identity"):
            lines.append(f"Подтвердил: {facts['confirmed_identity']}")
        elif facts.get("rejected_identity"):
            lines.append(f"Отклонил: {facts['rejected_identity']}")
        elif decision_mode in (DECISION_OWNER_CONFIRMATION,
                               DECISION_OWNER_DIRECT) \
                and str(facts.get("outcome") or "") == "rejected":
            lines.append("Подтверждение владельца: не подтверждено (срок истёк)")
        elif facts.get("tallied"):
            yes = int(facts.get("yes") or 0)
            no = int(facts.get("no") or 0)
            total = int(facts.get("voters_total") or (yes + no))
            lines.append(
                f"Всего голосов: {total} (за {yes}, против {no})")
        else:
            lines.append("Проголосовавшие: данные не установлены")
        lines.append("Исполнитель: бот")
        effect = {
            "applied": "эффект применён",
            "scheduled": "эффект запланирован по расписанию",
            "partial": "эффект применён частично",
            "deferred": ("участник сейчас отсутствует; действие применится "
                         "сразу после его возвращения"),
            "pending": "эффект выполняется",
            "not_applied": "эффект не применён",
            "failed": "действие завершилось ошибкой",
            "unknown": "результат эффекта неизвестен",
        }.get(str(facts.get("effect_state")), "результат эффекта неизвестен")
        lines.append(f"Эффект: {effect}")
        money_state = str(facts.get("refund_state"))
        money = {
            "not_paid": "оплата не производилась",
            "confirmed": "возврат подтверждён",
            "pending": "возврат выполняется",
            "failed": "возврат временно не удался",
            "not_applicable": "возврат не требуется",
            "unknown": "состояние оплаты неизвестно",
        }.get(money_state, "состояние оплаты неизвестно")
        # A free vote has no money fact to hand to the public writer.
        if not (bool(facts.get("free")) and money_state == "not_paid"):
            lines.append(f"Оплата: {money}")
        lines.append("</Факты_голосования>")
        lines.append(
            "Сформулируй короткое публичное сообщение участникам. Обязательно "
            "явно назови цель, действие, срок и окончание (или бессрочность), "
            "итог голосования и состояние эффекта. Ключевые факты выдели "
            "жирным Markdown-разметкой (**...**), без HTML-тегов, чтобы они "
            "были заметны. Исходная просьба в истории может содержать другой "
            "срок или формулировку: подтверждённые действие, цель и срок — "
            "только в этом блоке фактов. Не меняй числа голосов, "
            "срок, факт применения эффекта и состояние оплаты. Если эффект не "
            "применён или действие не выполнено, прямо скажи, что действие не "
            "выполнено и не будет применено; не пиши, что оно ожидает "
            "исполнения или запланировано. Инициатор, "
            "покупатель и цель действия — разные роли: не переставляй их и не "
            "благодари цель за чужую инициативу. Причину предложения не "
            "выдавай за доказанный проступок.")
        return "\n".join(lines)

    def _render_factual_fallback(self, facts: Mapping[str, Any]) -> str:
        """Deterministic truthful fallback (not the normal speech form).

        It must keep every material fact visible even when the Writer is
        unavailable: target, action, term/end, vote tally, effect state and
        money state.  Key lines are bold Telegram HTML; the caller renders
        them through the existing safe markup boundary.
        """
        outcome = str(facts.get("outcome") or "")
        yes, no = facts.get("yes"), facts.get("no")
        decision_mode = str(facts.get("decision_mode") or "")
        reason = str(facts.get("failure_reason") or "")
        kind = str(facts.get("kind") or "")
        effect = str(facts.get("effect_state") or "")
        owner_mode = decision_mode in (DECISION_OWNER_CONFIRMATION,
                                       DECISION_OWNER_DIRECT)
        if reason == "pin_unconfirmed":
            lead = "Не удалось закрепить опрос, поэтому действие не применено."
        elif outcome == "execution_failed":
            lead = ("Владелец группы подтвердил действие, но оно не выполнено."
                    if owner_mode else
                    f"Голосование прошло: {yes} за, {no} против.")
        elif outcome == "cancelled":
            lead = "Голосование отменено."
        elif owner_mode and outcome == "rejected":
            lead = ("Владелец группы не подтвердил действие."
                    if reason == "owner_confirmation_missing"
                    else "Владелец группы отклонил действие.")
        elif owner_mode and outcome == "approved":
            lead = "Владелец группы подтвердил действие."
        elif outcome == "approved":
            lead = f"Голосование прошло: {yes} за, {no} против."
        elif outcome == "tie":
            lead = f"Голосование завершилось ничьей: {yes} за, {no} против."
        elif outcome == "no_votes":
            lead = "В голосовании никто не участвовал."
        elif facts.get("tallied"):
            lead = f"Голосование не прошло: {yes} за, {no} против."
        elif outcome == "rejected" and facts.get("outcome_verified"):
            lead = "Голосование не прошло."
        else:
            lead = "Не удалось достоверно определить итог голосования."
        if kind == KIND_PERSONALITY:
            if effect == "applied":
                tail = "Новая личность применена."
            elif effect == "scheduled":
                tail = "Новая личность запланирована по расписанию."
            elif effect == "pending":
                tail = "Применение новой личности выполняется."
            elif effect == "unknown":
                tail = "Результат применения новой личности уточняется."
            else:
                tail = "Новая личность не применена."
        elif effect == "applied":
            tail = "Действие выполнено."
        elif effect == "scheduled":
            tail = "Действие запланировано по расписанию."
        elif effect == "partial":
            tail = "Действие выполнено частично."
        elif effect == "deferred":
            tail = ("Участник сейчас отсутствует; действие применится сразу "
                    "после его возвращения.")
        elif effect == "pending":
            tail = "Действие выполняется."
        elif effect == "failed":
            tail = ("Периодическое действие не удалось запланировать."
                    if reason == "periodic_schedule_failed"
                    else "Действие не удалось применить.")
        elif effect == "unknown":
            tail = "Результат действия уточняется."
        elif outcome in ("approved", "execution_failed"):
            tail = "Действие не применено."
        else:
            tail = "Действие не выполнено."
        facts_lines: list[str] = []
        initiator = str(facts.get("initiator_identity") or "").strip()
        if initiator:
            facts_lines.append(f"**Инициатор:** {initiator}.")
        buyer = str(facts.get("buyer_identity") or "").strip()
        if buyer:
            facts_lines.append(f"**Покупатель:** {buyer}.")
        target = str(facts.get("target_identity")
                     or facts.get("target") or "").strip().rstrip(".")
        if target:
            facts_lines.append(f"**Цель:** {target}.")
        confirmed = str(facts.get("confirmed_identity") or "").strip()
        if confirmed:
            facts_lines.append(f"**Подтвердил:** {confirmed}.")
        rejected = str(facts.get("rejected_identity") or "").strip()
        if rejected:
            facts_lines.append(f"**Отклонил:** {rejected}.")
        action = (str(facts.get("action_label")
                      or facts.get("action") or "").strip()
                  .rstrip(".?"))
        if action:
            facts_lines.append(f"**Действие:** {action}.")
        term_text = ShopVoteLifecycle._term_text(facts).rstrip(".")
        if term_text not in ("не указан", "не применяется"):
            facts_lines.append(f"**Срок:** {term_text}.")
        end_text = ShopVoteLifecycle._end_text(facts).rstrip(".")
        if end_text and end_text != "не применяется":
            facts_lines.append(f"**Окончание:** {end_text}.")
        if facts.get("tallied"):
            facts_lines.append(
                f"**Голосование:** {yes} за, {no} против.")
        money = {
            "not_paid": ("" if (facts.get("free")
                                and str(facts.get("refund_state"))
                                == "not_paid")
                         else "Оплата не производилась."),
            "confirmed": "Оплата возвращена.",
            "pending": "Оплата возвращается.",
            "failed": "Возврат оплаты требует ручной проверки.",
            "unknown": "Состояние оплаты уточняется.",
        }.get(str(facts.get("refund_state")), "")
        return " ".join(
            part for part in [lead, tail, *facts_lines, money] if part)

    async def _compose_public_result(self, vote: VoteRecord,
                                     facts: Mapping[str, Any]) -> str:
        """Reuse the existing Direct L2 Writer; never a second writer.

        ``generate_initiative_reply`` is the same public-message channel used
        for initiatives: it applies Personality Core and the current chat
        context.  Only the server-authored fact block is new input.
        """
        writer = self._writer
        if writer is None:
            try:
                from handlers import direct_chat as _direct
                writer = getattr(_direct, "_service", None)
            except Exception:      # noqa: BLE001 — no writer, factual fallback
                writer = None
        generator = getattr(writer, "generate_initiative_reply", None)
        if not callable(generator):
            return ""
        intent_row = {
            "goal": self._facts_text(facts),
            "kind": "shop_vote_result",
            "origin": "shop_vote",
            "rationale": "",
        }
        try:
            text = await generator(
                int(vote.chat_id), intent_row, l1_plan=None,
                correlation_id=self._result_correlation(vote))
        except Exception:      # noqa: BLE001 — fallback keeps the fact visible
            logger.warning("[shop-vote] result writer failed | vote=%s",
                           vote.vote_id, exc_info=True)
            return ""
        return str(text or "").strip()

    async def _result_already_delivered(self, vote: VoteRecord) -> bool:
        getter = getattr(self._db, "get_bot_output_by_correlation", None)
        if not callable(getter):
            return False
        try:
            row = await getter(int(vote.chat_id),
                               self._result_correlation(vote))
        except Exception:      # noqa: BLE001 — ledger read is advisory
            return False
        return bool(row)

    async def _record_result_ledger(self, vote: VoteRecord, text: str,
                                    message_id: int | None) -> None:
        db = self._db
        if db is None:
            return
        try:
            from services import bot_output_ledger as ledger
            await ledger.record_delivered_output(
                db, chat_id=int(vote.chat_id), tg_message_id=message_id,
                text=text, output_kind="other",
                parent_message_ref=(f"tg:{int(vote.message_id)}"
                                    if vote.message_id else None),
                correlation_id=self._result_correlation(vote),
                source_feature=self._result_correlation(vote))
        except Exception:      # noqa: BLE001 — delivery already durable
            logger.warning("[shop-vote] result ledger write failed | vote=%s",
                           vote.vote_id, exc_info=True)

    @staticmethod
    def _render_result_payload(text: str) -> tuple[list[str], str | None]:
        """Safe Telegram HTML when one message fits; plain chunks otherwise."""
        from services import telegram_markup as _tm
        rendered = _tm.render_telegram_html(text)
        if len(rendered.encode("utf-16-le")) // 2 <= TELEGRAM_TEXT_LIMIT:
            return [rendered], "HTML"
        plain = _tm.render_tables_as_plain(text) or text
        return (_split_telegram_text(plain) or [plain]), None

    async def _send_result_message(self, vote: VoteRecord, text: str):
        parts, parse_mode = self._render_result_payload(text)
        order = (_order_of(self._orders, vote.order_id)
                 if getattr(vote, "order_id", None) else None)
        source_thread_id = _source_thread_id(
            intent=(vote.intent if isinstance(vote.intent, Mapping) else None),
            order=order)
        first = None
        for index, part in enumerate(parts):
            kwargs: dict[str, Any] = {
                "chat_id": int(vote.chat_id), "text": part}
            if parse_mode is not None:
                kwargs["parse_mode"] = parse_mode
            if source_thread_id is not None:
                kwargs["message_thread_id"] = int(source_thread_id)
            reply_to = (int(vote.message_id)
                        if index == 0 and vote.message_id else None)
            if reply_to is not None:
                kwargs["reply_to_message_id"] = reply_to
            try:
                message = await self._bot.send_message(**kwargs)
            except Exception:
                if index != 0 or reply_to is None:
                    raise
                # The poll may have been removed by an external moderator;
                # the result must still be truthful, but the link is lost.
                kwargs.pop("reply_to_message_id", None)
                message = await self._bot.send_message(**kwargs)
                await self._store_write("record_event",
                    vote.vote_id, "public_result_reply_lost", actor="system",
                    detail=f"message={reply_to}")
            if index == 0:
                first = message
        return first

    async def _build_public_result_text(
            self, vote: VoteRecord, facts: Mapping[str, Any], *,
            fallback: str = "") -> tuple[str, str]:
        text = ""
        source = "writer"
        if facts.get("kind") == KIND_MODERATION \
                or facts.get("kind") == KIND_PERSONALITY:
            text = await self._compose_public_result(vote, facts)
        if not text:
            text = self._render_factual_fallback(facts) \
                or str(fallback or "").strip()
            source = "fallback"
        return text, source

    async def _edit_public_result_if_sent(self, vote: VoteRecord) -> bool:
        """Reconcile an already-delivered result message in place.

        Used for terminal outcome corrections (failed/restored/periodic) and
        deferred->applied moderation updates.  The row owns at most one public
        message; editing that message updates the durable fact without a
        second send.  When the marker already records an edit for the current
        effect state (or the original send was made from that state), repeated
        join/recovery calls are a no-op, preserving one event per real change.
        """
        fresh = self._store.get(vote.vote_id) or vote
        result = fresh.result if isinstance(fresh.result, Mapping) else {}
        marker = result.get("public_result")
        if not isinstance(marker, Mapping) \
                or str(marker.get("state") or "") != "sent":
            return False
        message_id = _int_or_none(marker.get("message_id"))
        if message_id is None:
            return False
        effect_state = self._effect_state(fresh)
        if "presented_effect_state" in marker \
                and str(marker.get("presented_effect_state") or "") \
                == effect_state:
            return False
        facts = await self._result_facts(fresh)
        text, source = await self._build_public_result_text(fresh, facts)
        if not text:
            return False
        parts, parse_mode = self._render_result_payload(text)
        editor = getattr(self._bot, "edit_message_text", None)
        if not callable(editor):
            return False
        try:
            await editor(chat_id=int(fresh.chat_id), message_id=int(message_id),
                         text=parts[0], parse_mode=parse_mode)
            tracker = getattr(
                self._store, "mark_public_result_presented", None)
            if callable(tracker):
                await self._store_write(
                    "mark_public_result_presented", fresh.vote_id,
                    effect_state=str(facts.get("effect_state") or effect_state),
                    effect_ref=str(facts.get("effect_ref") or ""),
                    now=self._now())
            await self._store_write("record_event",
                fresh.vote_id, "public_result_edited", actor="system",
                detail=f"source={source};message={message_id}")
            return True
        except Exception:      # noqa: BLE001 — a retry still owns the row
            logger.warning("[shop-vote] result edit failed | vote=%s",
                           fresh.vote_id, exc_info=True)
            return False

    async def _deliver_public_result(self, vote: VoteRecord, *,
                                     fallback: str = "") -> bool:
        """One-shot public result: claim → compose → reply → ledger.

        The claim lives inside ``shop_votes.result_json`` (same durable store);
        after a crash before/after the send the existing ``mca_bot_outputs``
        ledger by the result ``correlation_id`` is checked before a retry.
        """
        fresh = self._store.get(vote.vote_id) or vote
        token = uuid.uuid4().hex
        claim = await self._store_write("claim_public_result",
            fresh.vote_id, token=token, now=self._now())
        if claim is None:
            return False
        if await self._result_already_delivered(fresh):
            await self._store_write("complete_public_result",
                fresh.vote_id, token=token, message_id=None, now=self._now())
            return True
        facts = await self._result_facts(fresh)
        text, source = await self._build_public_result_text(
            fresh, facts, fallback=fallback)
        try:
            message = await self._send_result_message(fresh, text)
        except Exception as exc:      # noqa: BLE001 — durable retry later
            await self._store_write("fail_public_result",
                fresh.vote_id, token=token,
                reason=exc.__class__.__name__, now=self._now())
            await self._store_write("record_event",
                fresh.vote_id, "public_result_failed", actor="system",
                detail=exc.__class__.__name__)
            logger.warning("[shop-vote] result send failed | vote=%s",
                           fresh.vote_id, exc_info=True)
            return False
        message_id = _int_or_none(getattr(message, "message_id", None))
        await self._store_write("complete_public_result",
            fresh.vote_id, token=token, message_id=message_id,
            now=self._now())
        await self._store_write("record_event",
            fresh.vote_id, "public_result_sent", actor="system",
            detail=f"source={source};message={message_id or 0}")
        await self._record_result_ledger(fresh, text, message_id)
        return True

    async def publish_pending_results(self, *, limit: int = 10) -> list[str]:
        """Retry result deliveries whose claim/lease allows another attempt."""
        published: list[str] = []
        for vote in self._store.pending_public_results(
                self._now(), limit=limit):
            try:
                if await self._deliver_public_result(vote):
                    published.append(vote.vote_id)
            except Exception:      # noqa: BLE001 — other rows still progress
                logger.warning("[shop-vote] pending result failed | vote=%s",
                               vote.vote_id, exc_info=True)
        return published

    async def _announce_terminal(self, vote: VoteRecord, text: str) -> None:
        """Publish a terminal result without dupes or stale approved claims.

        Normally this is the one-shot result send.  If a result message was
        already sent before the terminal outcome (a stale pending/approved
        claim), update exactly that message in place so the public state never
        keeps a false claim and no second message is spammed.
        """
        fresh = self._store.get(vote.vote_id) or vote
        result = fresh.result if isinstance(fresh.result, Mapping) else {}
        marker = result.get("public_result")
        if isinstance(marker, Mapping) \
                and str(marker.get("state") or "") == "sent":
            if _int_or_none(marker.get("message_id")) is not None:
                await self._edit_public_result_if_sent(fresh)
            return
        await self._announce(fresh, str(text or ""))

    async def _announce(self, vote: VoteRecord, text: str) -> None:
        """Publish the factual result through the existing Writer channel."""
        await self._deliver_public_result(vote, fallback=str(text or ""))

    # ── money ──────────────────────────────────────────────────────────
    def _refund(self, order: Order, *, scenario: RefundScenario, reason: str,
                attention: bool = False,
                reason_override: RefundReason | None = None) -> None:
        decision = decide_refund(scenario, order,
                                 reason_override=reason_override)
        if order.payment is None:
            self._cancel_free(order, reason)
            return
        if attention or decision.manual_review:
            self._record_attention(order, reason)
            return
        if decision.kind.value != "full" or not decision.should_call_refund_api:
            return
        self._record_pending(order, reason, decision.amount_xtr)

    def _cancel_free(self, order: Order, reason: str) -> None:
        if order.status in (OrderStatus.CANCELLED, OrderStatus.REFUNDED,
                            OrderStatus.DELIVERED):
            return
        try:
            self._orders.cancel(
                order.order_id, expected_version=order.version,
                idempotency_key=f"shop-vote-cancel:{order.order_id}",
                reason=str(reason)[:128],
                now=datetime.now(timezone.utc))
        except Exception:      # noqa: BLE001 — заказ уже терминален
            logger.warning("[shop-vote] free order cancel failed | order=%s",
                           order.order_id, exc_info=True)

    def _record_pending(self, order: Order, reason: str,
                        amount_xtr: int) -> bool:
        """Durably record the full-refund obligation exactly once.

        A duplicate is only the *same consistent* obligation (same key,
        payer, charge, amount, requires_refund) already in the ledger. A
        genuine write error, a conflicting reuse, an unreadable/unknown row or
        a non-idempotent order transition propagates so the caller's
        transaction rolls back all releases/replacement together.
        """
        payment = order.payment
        if payment is None:
            return False
        moment = datetime.now(timezone.utc)
        append = getattr(self._orders.store, "append", None)
        if append is None:
            logger.warning("[shop-vote] ledger append unavailable | order=%s",
                           order.order_id)
            return False
        entry = LedgerEntry(
            entry_id=uuid.uuid4().hex, kind=LedgerKind.ADJUSTMENT,
            order_id=order.order_id, charge_id=payment.charge_id,
            amount_xtr=int(amount_xtr), balance_effect_xtr=0,
            idempotency_key=(
                f"shop-vote-refund:{order.order_id}:{payment.charge_id}"),
            created_at=moment, requires_refund=True,
            note=f"vote outcome: {reason}"[:200],
            payer_user_id=int(payment.payer_user_id))
        result = append(entry)
        inserted = True
        existing = None
        if isinstance(result, tuple) and len(result) == 2:
            existing, inserted = result
        if not inserted:
            if existing is None:
                raise LedgerConflict(
                    "idempotent refund row could not be read")
            if (str(getattr(existing, "order_id", "")) != entry.order_id
                    or str(getattr(existing, "charge_id", ""))
                    != entry.charge_id
                    or int(getattr(existing, "amount_xtr", -1))
                    != entry.amount_xtr
                    or bool(getattr(existing, "requires_refund", False))
                    != True
                    or int(getattr(existing, "payer_user_id", 0) or 0)
                    != int(entry.payer_user_id or 0)):
                raise LedgerConflict(
                    "existing refund obligation is inconsistent")
        refund = RefundRecord(
            refund_id=f"shop-vote:{order.order_id}:{payment.charge_id}",
            amount_xtr=int(amount_xtr), reason_code=str(reason)[:64],
            status="pending", created_at=moment)
        try:
            self._orders.record_refund_pending(
                order.order_id, refund, expected_version=order.version,
                idempotency_key=f"shop-vote-refund-pending:{order.order_id}",
                now=moment)
        except RefundNotAllowed as exc:
            # Only a genuinely terminal/already-refunded order is an expected
            # duplicate. A write/version/unknown failure must propagate.
            if exc.reason in ("confirmed_refund_exists", "status_refunded",
                              "status_cancelled"):
                logger.info(
                    "[shop-vote] refund pending already terminal | order=%s "
                    "| reason=%s", order.order_id, exc.reason)
                return True
            raise
        return True

    def _record_attention(self, order: Order, reason: str) -> None:
        payment = order.payment
        if payment is None:
            self._cancel_free(order, reason)
            return
        moment = datetime.now(timezone.utc)
        append = getattr(self._orders.store, "append", None)
        if append is not None:
            entry = LedgerEntry(
                entry_id=uuid.uuid4().hex, kind=LedgerKind.REFUND_ATTENTION,
                order_id=order.order_id, charge_id=payment.charge_id,
                amount_xtr=int(payment.amount_xtr), balance_effect_xtr=0,
                idempotency_key=(
                    f"shop-vote-attention:{order.order_id}:"
                    f"{payment.charge_id}"),
                created_at=moment, requires_refund=False,
                note=f"vote outcome unknown: {reason}"[:200],
                payer_user_id=int(payment.payer_user_id))
            try:
                append(entry)
            except Exception:      # noqa: BLE001 — audit уже есть
                pass
        convert = getattr(
            self._orders.store, "convert_pending_refund_to_attention", None)
        if callable(convert):
            try:
                convert(order.order_id, payment.charge_id)
            except Exception:      # noqa: BLE001
                pass
        refund = RefundRecord(
            refund_id=f"shop-vote:{order.order_id}:{payment.charge_id}",
            amount_xtr=int(payment.amount_xtr),
            reason_code=str(reason)[:64], status="attention",
            created_at=moment)
        try:
            self._orders.mark_refund_attention(
                order.order_id, refund, expected_version=order.version,
                idempotency_key=f"shop-vote-attention:{order.order_id}",
                now=moment)
        except Exception:      # noqa: BLE001 — ledger attention durable
            logger.warning("[shop-vote] attention record failed | order=%s",
                           order.order_id, exc_info=True)

    # ── stale publishing ───────────────────────────────────────────────
    async def resolve_stale_publishing(self, *, limit: int = 10) -> list[str]:
        """Публикация без подтверждения: не повторять send, честный исход."""
        moment = self._now()
        resolved: list[str] = []
        for vote in self._store.publishing_stale(
                moment - PUBLISHING_STALE_SECONDS, limit=limit):
            if not await self._store_write("transition",
                    vote.vote_id, expected=(VOTE_PUBLISHING,),
                    state=VOTE_FAILED,
                    result=self._pending_result(
                        {"reason": "publish_unconfirmed"}, vote),
                    failure_reason="publish_unconfirmed"):
                continue
            await self._store_write("record_event", vote.vote_id, "publish_unconfirmed",
                                     actor="system")
            await asyncio.to_thread(self.release_vote_claim, vote, "publish_unconfirmed")
            order = _order_of(self._orders, vote.order_id)
            if order is not None:
                release = getattr(self._orders.store,
                                  "release_moderation_reservation", None)
                if vote.kind == KIND_MODERATION and callable(release):
                    await asyncio.to_thread(release, order.order_id)
                await asyncio.to_thread(self._refund, order,
                             scenario=RefundScenario.SYSTEM_DELIVERY_FAILURE,
                             reason="publish_unconfirmed", attention=True)
            resolved.append(vote.vote_id)
        return resolved
    async def _capture_frozen_roster(
            self, *, chat_id: int, opens_at: int,
            initiator_user_id: int | None,
            target_user_id: int | None) -> dict[str, Any]:
        """Verifiable snapshot of known eligible IDs at publication (§8).

        Sources: durable ``users_meta`` (known chat participants), the live
        administrator roster and freshly verified initiator/target.  Bot API
        cannot enumerate every member, so absence from this snapshot is *not*
        proof that a voter joined later; enforcement uses durable join events
        compared to ``opens_at`` (see ``_tally``).  The snapshot is stored so
        the frozen electorate is auditable.
        """
        bot_id = getattr(self._bot, "id", None)
        if bot_id is None:
            me = getattr(self._bot, "me", None)
            bot_id = getattr(me, "id", None)
        bot_id = _int_or_none(bot_id)
        ids: set[int] = set()
        sources: list[str] = []
        if self._db is not None:
            try:
                rows = await self._db.get_users_meta(int(chat_id))
            except Exception:      # noqa: BLE001 — снапшот не блокирует опрос
                rows = None
            if rows is not None:
                sources.append("users_meta")
                for row in rows:
                    user_id = _int_or_none(row.get("user_id"))
                    if user_id and user_id != bot_id:
                        ids.add(user_id)
        admins = None
        getter = getattr(self._bot, "get_chat_administrators", None)
        if callable(getter):
            try:
                admins = list(await getter(chat_id=int(chat_id),
                                           return_bots=True) or ())
            except Exception:      # noqa: BLE001 — права/транспорт недоступны
                admins = None
        if admins is not None:
            sources.append("chat_administrators")
            for member in admins:
                user = getattr(member, "user", None)
                user_id = _int_or_none(getattr(user, "id", None))
                if not user_id or user_id == bot_id:
                    continue
                if bool(getattr(user, "is_bot", False)):
                    continue
                ids.add(user_id)
        verified = 0
        for user_id in (initiator_user_id, target_user_id):
            if not user_id or user_id == bot_id or user_id in ids:
                continue
            try:
                member = await self._bot.get_chat_member(
                    chat_id=int(chat_id), user_id=int(user_id))
            except Exception:      # noqa: BLE001 — недоступный = не включаем
                continue
            verdict = integrity.voter_eligibility(
                member, bot_id=bot_id, user_id=int(user_id))
            if verdict.eligible:
                ids.add(int(user_id))
                verified += 1
        if verified:
            sources.append("chat_member")
        return {
            "schema": "vote-roster/v1",
            "opens_at": int(opens_at),
            "count": len(ids),
            "ids": sorted(int(item) for item in ids),
            "sources": sources,
            "available": bool(sources),
        }


    def _closed_total_horizon(self, vote: VoteRecord) -> int | None:
        """Latest instant a delayed authoritative closed total is recoverable.

        The frozen proposal validity (``valid_until``) is the owner/LLM-chosen
        execution-freshness bound: while it holds, a late ``poll`` update can
        still be reconciled without inventing a total.  Only a legacy v60 row
        with no frozen validity falls back to the engineering self-close grace;
        with neither bound there is no objective recovery window.
        """
        if not conditions.is_v60(vote):
            return None
        valid_until = int(vote.valid_until or 0)
        if valid_until > 0:
            return valid_until
        closes_at = int(vote.closes_at or 0)
        if closes_at > 0:
            return closes_at + _self_close_grace_seconds()
        return None


    async def _moderation_authority(self, vote: VoteRecord, order):
        """Effect-authority context for an indefinite native moderation call.

        The durable grant is the authority; the frozen order/quote is the
        server fact that the purchased term is indefinite.  A missing row or
        any mismatch is ``None`` (fail closed), never a synthesized grant.
        """
        if self._db is None or order is None:
            return None
        try:
            from services import action_grants, effect_authority, shop_grants
            grant = await action_grants.get_grant(self._db, vote.grant_id)
            if grant is None:
                return None
            caps = tuple(grant.capabilities)
            capability = ("shop_moderation_action"
                          if "shop_moderation_action" in caps
                          else (caps[0] if caps else ""))
            target = shop_grants.authority_target_for_order(
                order, vote_id=vote.vote_id)
            return effect_authority.AuthorityContext(
                obligation_id=(str(getattr(grant, "obligation_id", "") or "")
                               or f"vote:{vote.vote_id}"),
                grant_id=grant.grant_id,
                grant_generation=int(grant.generation),
                scope_key=action_grants.scope_key_for(grant.chat_id),
                capability=capability, target=target,
                operation_key="%s%s:moderation" % (VOTE_REF_PREFIX,
                                                   vote.vote_id),
                actor_user_id=int(vote.buyer_user_id),
                basis=effect_authority.BASIS_VOTE)
        except Exception:      # noqa: BLE001 — no proof = no permanent call
            logger.warning("[shop-vote] moderation authority unavailable — "
                           "closed | vote=%s", vote.vote_id, exc_info=True)
            return None


    def _moderation_lock(self, *, chat_id: int, target_id: int,
                         capability: str) -> asyncio.Lock:
        key = (int(chat_id), int(target_id), str(capability or ""))
        lock = self._moderation_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._moderation_locks[key] = lock
        return lock


    def _settle_moderation_commerce(self, vote, order) -> None:
        """Publish contributions or settle the frozen aggregate reverse.

        Uses the existing claim registry, replacement record and refund outbox
        in the delivery transaction. Payment and poll publication do not
        displace anyone; only the proven external effect reaches this method.
        """
        if vote.kind != KIND_MODERATION or order.quote is None:
            return
        from services import shop_claims as claims, shop_auction as auction
        from services.shop_orders import FinancialState
        terms = order.quote.terms
        if not isinstance(terms, Mapping) or "claims" not in terms:
            return  # pre-claim legacy order; native provenance still enforced
        try:
            specs = claims.claim_specs_from_terms(terms)
        except claims.ShopClaimError:
            return
        if not specs:
            return
        capability = str(vote.intent.get("capability") or "")
        lifted = {"unmute": "mute", "unban": "ban",
                  "media_allow": "media_restrict"}.get(capability)
        key = specs[0].resource_key
        store = self._orders.store
        moment = int(self._now())
        current_vote = self._store.get(vote.vote_id) or vote
        until = (current_vote.baseline or {}).get("moderation_until")
        state_probe = getattr(store, "claim_store_state", None)
        if callable(state_probe):
            store_state = str(state_probe())   # raises on unknown/error
            if store_state == "missing":
                return  # confirmed pre-v59: legacy delivery contract intact
            if store_state != "present":
                raise claims.ClaimStoreUnavailable(
                    f"claim schema {store_state}")
        else:
            probe = getattr(store, "claim_store_available", None)
            if callable(probe) and not probe():
                return
        try:
            live = tuple(store.live_claims((key,), now=moment))
        except claims.ClaimStoreUnavailable:
            # A read failure is not "settled": the native effect already ran,
            # so the acquisition guard must stay and the durable retry must
            # see settlement_pending rather than a fake success.
            raise
        source = (auction.BID_SOURCE_STARS if order.payment is not None
                  else auction.BID_SOURCE_ZERO)
        if capability in ("mute", "ban"):
            order_claims = list(store.claims_for_order(order.order_id))
            # Only the *authoritative* settled contribution is an idempotency
            # replay. The acquisition guard row created before poll exposure
            # (``collective_vote``) is NOT the paid effect, so it must be
            # promoted below, never treated as "already settled".
            if any(c.value.get("kind") == "moderation_contribution"
                   for c in order_claims):
                return
            for c in live:
                if c.value.get("kind") != "moderation_contribution":
                    # A concurrently created protected claim is not evidence
                    # that the already-applied external mute failed. Leave it
                    # untouched; a later reverse stays protected by the
                    # pre-send agreement check.
                    continue
                compatible = c.value.get("capability") == capability
                store.transition_claim(
                    key, c.holder_order_id, expected_revision=c.revision,
                    expected_state=c.state.value,
                    new_state="held" if compatible else "released",
                    active_until=int(until or 0), now=moment,
                    **({} if compatible else {"release_reason": "ban_dominates_mute"}))
            contribution_value = {
                "kind": "moderation_contribution", "capability": capability,
                "vote_id": vote.vote_id}
            pending = next(
                (c for c in order_claims
                 if c.resource_key == key
                 and c.value.get("kind") == "collective_vote"
                 and str(getattr(c.state, "value", c.state))
                 in ("pending", "held")), None)
            if pending is not None:
                # Transition the acquisition guard row in place into the paid
                # contribution: same durable row/provenance and financial
                # source, no duplicate (the PK is resource+order), idempotent
                # CAS so a replay sees the already-held contribution above.
                promote = getattr(store, "promote_claim", None)
                if not callable(promote):
                    return
                promote(
                    key, order.order_id,
                    expected_revision=int(pending.revision),
                    expected_state=str(getattr(pending.state, "value",
                                               pending.state)),
                    mode=claims.ClaimMode.SHARED,
                    state=claims.ClaimState.HELD,
                    protected=True,
                    value=contribution_value,
                    bid_xtr=int(order.payment.amount_xtr
                                if order.payment else 0),
                    bid_source=source, active_until=int(until or 0),
                    holder_ref=vote.execution_ref or "", now=moment)
            else:
                try:
                    store.insert_claim(claims.Claim(
                        resource_key=key, holder_order_id=order.order_id,
                        holder_user_id=order.buyer_user_id,
                        mode=claims.ClaimMode.SHARED,
                        state=claims.ClaimState.HELD,
                        protected=True, holder_ref=vote.execution_ref,
                        value=contribution_value,
                        bid_xtr=int(order.payment.amount_xtr
                                    if order.payment else 0),
                        bid_source=source, revision=1,
                        active_until=int(until or 0),
                        created_at=moment, updated_at=moment))
                except claims.ClaimAlreadyExists:
                    pass      # a concurrent replay already promoted it
        elif capability == "media_restrict":
            # Media is deliberately outside the paid contribution/auction
            # replacement contour.  It is a different permission action on
            # the same target, a later mute/ban dominates it, and a media
            # contribution would make the genuine ``media_allow`` reverse
            # look like a protected-claim conflict.  The executor keeps its
            # own native/effect provenance; no contribution row is fabricated.
            return
        elif lifted:
            agreement = terms.get("replace")
            if not isinstance(agreement, Mapping):
                return
            frozen = [dict(item) for item in (
                agreement.get("moderation_contributions") or ())
                if isinstance(item, Mapping)]
            if not frozen:
                raise claims.ReplaceStale(
                    claims.REASON_LIVE_CLAIM_MISSING)
            frozen_ids = {str(item.get("holder_order_id") or "")
                          for item in frozen}
            # One transaction for release + refund obligation + replacement.
            # A failure on the second contribution rolls the whole reverse
            # back, so the frozen agreement never becomes stale/partial. A
            # retry after a crash finishes any already-released rows
            # idempotently and refunds every original payer exactly once.
            atomic = getattr(store, "atomic", None)
            context = (atomic() if callable(atomic)
                       else contextlib.nullcontext())
            with context:
                if store.replacements_for_new(order.order_id):
                    return
                live_inner = tuple(store.live_claims((key,), now=moment))
                live_lifted = {
                    c.holder_order_id for c in
                    claims.moderation_contributions(live_inner, lifted)}
                if not live_lifted <= frozen_ids:
                    raise claims.ReplaceStale(
                        claims.REASON_HOLDER_CHANGED)
                refunded: list[str] = []
                for item in frozen:
                    holder = str(item.get("holder_order_id") or "")
                    rows = [c for c in store.claims_for_order(holder)
                            if c.resource_key == key]
                    if not rows:
                        raise claims.ReplaceStale(
                            claims.REASON_LIVE_CLAIM_MISSING)
                    claim = rows[0]
                    if claim.state is claims.ClaimState.HELD:
                        if int(claim.revision) != int(
                                item.get("revision") or 0):
                            raise claims.ReplaceStale(
                                claims.REASON_CLAIM_REVISION_STALE)
                        store.transition_claim(
                            key, holder,
                            expected_revision=int(claim.revision),
                            expected_state="held", new_state="released",
                            release_reason="authorized_reverse",
                            now=moment)
                    elif claim.state is not claims.ClaimState.RELEASED:
                        raise claims.ReplaceStale(
                            claims.REASON_HOLDER_CHANGED)
                    displaced = store.get(holder)
                    release = getattr(
                        store, "release_moderation_reservation", None)
                    if callable(release):
                        release(holder)
                    if (displaced is not None
                            and displaced.payment is not None
                            and displaced.financial_state
                            is FinancialState.STARS_PAID):
                        self._record_pending(
                            displaced, "superseded_by_bid",
                            displaced.payment.amount_xtr)
                        refunded.append(displaced.order_id)
                first = frozen[0]
                store.insert_replacement(auction.Replacement(
                    replacement_id=auction.replacement_id_for(
                        order.order_id, key),
                    resource_key=key, kind=auction.KIND_REPLACE,
                    new_order_id=order.order_id,
                    new_user_id=order.buyer_user_id,
                    new_bid_xtr=order.quote.actual_price_xtr,
                    replaced_order_id=str(
                        first.get("holder_order_id") or ""),
                    replaced_user_id=int(first.get("holder_user_id") or 0),
                    replaced_bid_xtr=sum(
                        int(item.get("bid_xtr") or 0) for item in frozen),
                    replaced_revision=int(first.get("revision") or 0),
                    factor_millis=int(
                        agreement.get("factor_millis") or 0),
                    refund_required=bool(refunded),
                    refund_queued=bool(refunded),
                    state=auction.STATE_APPLIED,
                    snapshot={"moderation_contributions": frozen,
                              "refunded_order_ids": refunded},
                    reason="authorized_reverse", created_at=moment,
                    updated_at=moment))


    def record_ballot_outcome(self, poll_id: str, *, user_id: int,
                              option_ids: Sequence[int],
                              update_order: int = 0,
                              update_id: int = 0
                              ) -> votes.BallotOutcome:
        """Record one PollAnswer and return a typed decision.

        Unknown/stale poll ids and responses after the durable vote state has
        left ``open`` are refused inside the same transaction as the ballot
        write; they are never counted.  A PollAnswer delivered after
        ``closes_at`` while the durable state is still ``open`` is a *lawful*
        ballot: Telegram gives PollAnswer no reliable vote timestamp, so the
        transition ``open→finalizing`` (not wall-clock) is the refusal
        boundary (§8).  Such a late-but-lawful delivery is audited so the
        ambiguity is visible and never presented as proven on time.
        """
        vote = self._store.find_by_poll(str(poll_id or ""))
        if vote is None:
            return votes.BallotOutcome(
                False, integrity.BALLOT_UNKNOWN_VOTE,
                user_id=int(user_id), update_order=int(update_order))
        closes_at = int(vote.closes_at or 0)
        late_delivery = (closes_at > 0 and int(self._now()) >= closes_at)
        outcome = self._store.record_ballot_open_result(
            vote.vote_id, int(user_id), option_ids,
            update_order=int(update_order), update_id=int(update_id))
        try:
            if (outcome.accepted and late_delivery
                    and not bool(outcome.duplicate)):
                # Honest audit: accepted on durable validity, but delivered
                # after the nominal deadline.  Never counts as a second vote.
                self._store.record_event(
                    vote.vote_id, "ballot_late_accepted", actor="transport",
                    detail=(f"user={int(user_id)};"
                            f"delivered_at={int(self._now())};"
                            f"closes_at={closes_at};"
                            f"update_id={int(update_id)}"))
            if not outcome.accepted:
                self._store.record_event(
                    vote.vote_id, "ballot_rejected", actor="transport",
                    detail=(f"reason={outcome.reason};"
                            f"user={int(user_id)};"
                            f"order={int(update_order)};"
                            f"update_id={int(update_id)}"))
            else:
                if outcome.retracted:
                    action = "ballot_retract"
                elif outcome.duplicate:
                    action = "ballot_repeat"
                elif outcome.first_cast:
                    action = "ballot"
                else:
                    action = "ballot_change"
                self._store.record_event(
                    vote.vote_id, action, actor="transport",
                    detail=(f"choice={outcome.choice};"
                            f"user={int(user_id)};"
                            f"order={int(update_order)};"
                            f"update_id={int(update_id)}"))
        except Exception:      # noqa: BLE001 — audit never blocks the vote
            logger.warning("[shop-vote] ballot audit failed | vote=%s",
                           vote.vote_id, exc_info=True)
        return outcome


    async def record_member_join(self, *, chat_id: int, user_id: int,
                                 at: int | None = None) -> bool:
        """Durably record an observed join off the event loop.

        Called from the real ``chat_member`` / ``new_chat_members`` transport
        signals.  The store writes under the shared writer gate and
        write-ahead spools on lock contention; the existing vote worker flushes
        that spool before tally/finalize, so the event loop is never blocked
        and the joined_after_start fact is not lost.
        """
        moment = int(at) if at is not None else int(self._now())
        try:
            store = self._store
            runner = getattr(store, "run_async", None)
            if callable(runner):
                return bool(await runner(
                    "record_member_join", int(chat_id), int(user_id), moment,
                    retry_on_lock=False, spool_on_lock=True, lock_wait_ms=0))
            return bool(await asyncio.to_thread(
                store.record_member_join, int(chat_id), int(user_id), moment,
                retry_on_lock=False, spool_on_lock=True, lock_wait_ms=0))
        except Exception:      # locked write is durably spooled already
            logger.warning("[shop-vote] join evidence write deferred | "
                           "chat=%s", chat_id, exc_info=True)
            return False




def _human_seconds(seconds: int | None) -> str:
    value = int(seconds or 0)
    if value and value % 86400 == 0:
        return f"{value // 86400} дн."
    if value and value % 3600 == 0:
        return f"{value // 3600} ч"
    if value and value % 60 == 0:
        return f"{value // 60} мин"
    return f"{value} с"


class ShopVoteLifecycleWorker:
    """Единственный bounded-цикл: финализация, стоп, сроки, cleanup."""

    def __init__(self, lifecycle: ShopVoteLifecycle, *,
                 interval_seconds: float = 5.0, batch: int = 10,
                 now_fn: Callable[[], int] | None = None) -> None:
        self._lifecycle = lifecycle
        self._interval = max(0.2, float(interval_seconds))
        self._batch = max(1, int(batch))
        self._now = now_fn or _now
        self._task: asyncio.Task | None = None
        self._stopped = False
        self.last_tick_metrics: dict[str, Any] = {}
        self.last_loop_lag_ms: float = 0.0

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stopped = False
        self._task = asyncio.create_task(self._loop(),
                                         name="shop_vote_lifecycle")

    async def stop(self) -> None:
        task, self._task = self._task, None
        self._stopped = True
        if task is None or task.done():
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    async def _loop(self) -> None:
        while not self._stopped:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:      # noqa: BLE001 — цикл не умирает
                logger.warning("[shop-vote] lifecycle tick failed",
                               exc_info=True)
            loop = asyncio.get_running_loop()
            scheduled = loop.time() + self._interval
            await asyncio.sleep(self._interval)
            # Observable loop lag: how late the next tick actually woke up.
            self.last_loop_lag_ms = max(
                0.0, (loop.time() - scheduled) * 1000.0)

    async def tick(self) -> dict:
        """Run bounded lifecycle stages with per-stage duration metrics.

        Priority order: due finalization/execution and stale recovery precede
        background result retries. Heavy shop reconciliation is offloaded to a
        worker thread and bounded by one durable-cursor page, so the asyncio
        loop remains available for vote callbacks and ordinary messages.
        """
        started = time.monotonic()
        stages: dict[str, float] = {}

        async def _stage(name: str, func):
            begin = time.monotonic()
            try:
                return await func()
            finally:
                stages[name] = round((time.monotonic() - begin) * 1000.0, 3)

        flushed_ballots = await _stage(
            "flush_ballots",
            lambda: self._lifecycle.flush_pending_ballots(limit=50))
        finalized = await _stage(
            "finalize_due",
            lambda: self._lifecycle.finalize_due(limit=self._batch))
        recovered = await _stage(
            "recover_stale",
            lambda: self._lifecycle.recover_stale(limit=self._batch))
        stopped = await _stage(
            "cancel_stopped",
            lambda: self._lifecycle.cancel_stopped(limit=self._batch))
        roles = await _stage(
            "expire_roles",
            lambda: self._lifecycle.expire_roles(limit=self._batch))
        rules = await _stage(
            "expire_rules",
            lambda: self._lifecycle.expire_rules(limit=self._batch))
        rule_dels = await _stage(
            "retry_rule_deletions",
            lambda: self._lifecycle.retry_rule_deletions(limit=None))
        stale = await _stage(
            "resolve_stale_publishing",
            lambda: self._lifecycle.resolve_stale_publishing(
                limit=self._batch))
        results = await _stage(
            "publish_pending_results",
            lambda: self._lifecycle.publish_pending_results(
                limit=self._batch))
        duration_ms = round((time.monotonic() - started) * 1000.0, 3)
        self.last_tick_metrics = {
            "duration_ms": duration_ms,
            "stages_ms": stages,
            "batch": int(self._batch),
            "finalized": len(finalized),
            "recovered": {key: (len(value) if isinstance(value, list)
                                else value)
                          for key, value in (recovered or {}).items()},
            "ballot_spool": flushed_ballots,
            "reconcile": dict(getattr(
                self._lifecycle, "_last_reconcile_metrics", {})),
            "loop_lag_ms": round(float(self.last_loop_lag_ms), 3),
        }
        if duration_ms >= 250.0:
            logger.warning("[shop-vote] tick slow | duration_ms=%.2f | "
                           "stages=%s | reconcile=%s", duration_ms, stages,
                           self.last_tick_metrics["reconcile"])
        else:
            logger.info("[shop-vote] tick metrics | duration_ms=%.2f | "
                        "stages=%s | reconcile_ms=%.2f",
                        duration_ms, stages,
                        float(self.last_tick_metrics["reconcile"].get(
                            "duration_ms", 0.0) or 0.0))
        return {"finalized": finalized,
                "recovered": recovered,
                "stopped": stopped, "roles": roles, "rules": rules,
                "rule_deletions": rule_dels,
                "stale": stale, "results": results,
                "metrics": self.last_tick_metrics}


async def resume_deferred_moderation_continuations(
        db, *, lifecycle=None, vote_id: str = "", directive_id: str = "",
        order_id: str = "", now: int | None = None) -> list[dict]:
    """Reconcile waiting continuations after a deferred moderation event.

    Hooks at the existing trigger/reconcile/admin-change boundaries call this
    helper; it resolves the active lifecycle and delegates to the same durable
    scan.  Failures are logged and never break the caller's event handling;
    the waiting continuation is picked up again by recovery.
    """
    if db is None:
        return []
    target = lifecycle
    if target is None:
        try:
            from handlers.shop_votes import get_shop_lifecycle
            target = get_shop_lifecycle()
        except Exception:
            target = None
    resume = getattr(target, "resume_deferred_continuations", None)
    if not callable(resume):
        return []
    try:
        return list(await resume(vote_id=vote_id, directive_id=directive_id,
                                 order_id=order_id, now=now) or [])
    except Exception:
        logger.warning("[shop-vote] deferred continuation hook failed",
                       exc_info=True)
        return []


__all__ = [
    "ActionGrantsVotePort", "BotPersonaPort", "CancelResult", "DecisionResult",
    "GrantsPort", "PersonaConflict", "PersonaPort", "PublishResult",
    "ShopVoteLifecycle", "ShopVoteLifecycleWorker", "VOTE_REF_PREFIX",
    "resume_deferred_moderation_continuations",
]


# --- moderation support (approved 71d9340f) ---

_DEFINITIVE_STOP_POLL_MARKERS = (
    "poll has already been closed",
)


def _poll_closed_definitive(exc: BaseException) -> bool:
    """True only for verified "poll already closed" evidence.

    A timeout, transport failure, 5xx, generic inability/not-found or any
    unrecognised error says nothing definitive about the poll state.  Treating
    such an unknown as confirmed closure would set a permanent
    ``self_closed_waiting`` marker and disable the authoritative reconciliation
    that is still available while the frozen proposal validity holds.  A
    trusted closed update and a successful ``stopPoll`` are the other confirmed
    closure sources.
    """
    text = str(getattr(exc, "message", "") or exc or "").lower()
    return any(marker in text for marker in _DEFINITIVE_STOP_POLL_MARKERS)


def _retry_after_seconds(exc: BaseException) -> int | None:
    """Provider-mandated wait from a real Telegram flood-control refusal.

    The installed aiogram ``check_response`` parses HTTP 429
    ``parameters.retry_after`` and raises ``TelegramRetryAfter(retry_after=N)``;
    the attribute is the authoritative provider bound.  Other errors carry no
    provider wait.
    """
    raw = getattr(exc, "retry_after", None)
    if raw is None:
        response = getattr(exc, "response", None)
        parameters = getattr(response, "parameters", None)
        raw = getattr(parameters, "retry_after", None)
    if raw is None:
        return None
    try:
        seconds = int(float(raw))
    except (TypeError, ValueError):
        return None
    return seconds if seconds > 0 else None


TELEGRAM_MESSAGE_LIMIT = 4096


def _utf16_units(value: str) -> int:
    """Length of ``value`` in the units Telegram applies to its 4096 limit."""
    return len(str(value).encode("utf-16-le")) // 2


def _split_for_telegram(text: str, *,
                        limit: int = TELEGRAM_MESSAGE_LIMIT) -> list[str]:
    """Continuation split for one logical control message.

    ``TELEGRAM_MESSAGE_LIMIT`` is the Bot API's physical per-message ceiling, so
    an over-long message is continued in the next message instead of being
    truncated. The whole text is preserved; boundaries prefer a newline, then
    whitespace, and only a single token longer than the ceiling is hard-cut.
    """
    raw = str(text or "")
    if not raw:
        return [""]
    if _utf16_units(raw) <= limit:
        return [raw]
    chunks: list[str] = []
    remaining = raw
    while _utf16_units(remaining) > limit:
        # Largest character prefix whose UTF-16 length fits the ceiling.
        low, high = 0, len(remaining)
        while low < high:
            mid = (low + high + 1) // 2
            if _utf16_units(remaining[:mid]) <= limit:
                low = mid
            else:
                high = mid - 1
        window = remaining[:low]
        cut = max(window.rfind("\n"), window.rfind(" "))
        if cut <= 0:
            cut = low
        # Keep every character: the split point (a space or newline) stays at
        # the start of the continuation, so joining the parts is byte-identical
        # to the original logical text.
        chunks.append(remaining[:cut])
        remaining = remaining[cut:]
    if remaining:
        chunks.append(remaining)
    return chunks


def _int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _frozen_roster(vote: VoteRecord) -> dict[str, Any]:
    """Audit snapshot captured at publication (never authorizes by absence)."""
    intent = vote.intent if isinstance(vote.intent, Mapping) else {}
    freeze = intent.get("freeze") if isinstance(intent.get("freeze"),
                                                Mapping) else {}
    roster = freeze.get("roster") if isinstance(freeze.get("roster"),
                                                 Mapping) else {}
    return dict(roster)


TELEGRAM_TEXT_LIMIT = 4096


def _split_telegram_text(text: str, *,
                         limit: int = TELEGRAM_TEXT_LIMIT) -> list[str]:
    """Split delivery at Telegram's physical limit; never truncate content."""
    source = str(text or "")
    if not source:
        return [""]
    if len(source.encode("utf-16-le")) // 2 <= limit:
        return [source]
    chunks: list[str] = []
    current: list[str] = []
    current_units = 0
    for char in source:
        units = len(char.encode("utf-16-le")) // 2
        if current and current_units + units > limit:
            chunks.append("".join(current))
            current = []
            current_units = 0
        current.append(char)
        current_units += units
    if current:
        chunks.append("".join(current))
    return chunks or [source]
