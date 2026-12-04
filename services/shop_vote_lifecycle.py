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
import logging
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
    MODERATION_MIN_DURATION_SECONDS,
    ProductKey,
)
from services.shop_orders import (
    Order,
    OrderStatus,
    RefundReason,
    RefundRecord,
    RefundScenario,
    decide_refund,
)
from services.shop_votes import (
    DECISION_OWNER_CONFIRMATION,
    DECISION_OWNER_DIRECT,
    DECISION_POLL,
    DECISION_UNPUBLISHABLE,
    KIND_MODERATION,
    KIND_PERSONALITY,
    OPTION_NO,
    OPTION_YES,
    RULE_ACTIVE,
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
    resolve_quorum,
    vote_policy,
)
from services.stars_payments import LedgerEntry, LedgerKind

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
                 notifier=None,
                 now_fn: Callable[[], int] | None = None) -> None:
        self._store = store
        self._orders = orders
        self._bot = bot
        self._grants = grants
        self._db = db
        self._persona = persona or BotPersonaPort()
        self._notifier = notifier
        self._now = now_fn or _now

    @property
    def store(self) -> votes.ShopVoteStore:
        """Durable vote store (read-only access for admin diagnostics)."""
        return self._store

    @property
    def notifier(self):
        """Notification coordinator wired into this lifecycle (or None)."""
        return self._notifier

    # ── publication ────────────────────────────────────────────────────
    async def publish_moderation(self, *, order: Order, grant_id: str,
                                 intent: moderation.IntentDraft,
                                 target_facts: moderation.TargetFacts,
                                 notification_policy: Mapping[str, Any]
                                 | None = None,
                                 policy_document: Mapping[str, Any]
                                 | None = None,
                                 before_send: Callable[[str], Awaitable[bool]]
                                 | None = None) -> PublishResult:
        return await self._publish(
            order=order, grant_id=grant_id, kind=KIND_MODERATION,
            intent=intent.as_intent(), question=moderation.build_question(
                intent),
            proposal_text=intent.proposal_text,
            question_fallback="Применить предложенное действие?",
            before_send=before_send, target_facts=target_facts,
            notification_policy=notification_policy,
            policy_document=policy_document)

    async def publish_personality(self, *, order: Order, grant_id: str,
                                  proposal_text: str,
                                  notification_policy: Mapping[str, Any]
                                  | None = None,
                                  policy_document: Mapping[str, Any]
                                  | None = None,
                                  before_send: Callable[[str], Awaitable[bool]]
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
            notification_policy=notification_policy,
            policy_document=policy_document)

    async def _publish(self, *, order: Order, grant_id: str, kind: str,
                       intent: Mapping[str, Any], question: str,
                       proposal_text: str, question_fallback: str,
                       before_send, target_facts,
                       notification_policy: Mapping[str, Any]
                       | None = None,
                       policy_document: Mapping[str, Any]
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
            mode = conditions.lifecycle_decision_mode(
                limits.get("decision_mode"))
            if mode == DECISION_UNPUBLISHABLE:
                return PublishResult(False, reason="unpublishable")
            if mode == DECISION_OWNER_DIRECT and (
                    decision is None or not decision.initiator_is_owner):
                # Owner-direct is only for a verified chat creator; an
                # ordinary initiator never receives the bypass.
                return PublishResult(False, reason="unpublishable")
            if (decision is not None and decision.microgroup
                    and mode != DECISION_OWNER_CONFIRMATION):
                return PublishResult(False, reason="small_chat_mode_invalid")
            poll_seconds = int(limits.get("poll_seconds") or 0)
            effective_quorum = int(limits.get("quorum") or 0)
            if poll_seconds <= 0 or effective_quorum < 0:
                return PublishResult(False, reason="policy_unavailable")
            approval = dict(limits.get("threshold") or {})
            min_open = int(limits.get("minimum_open_seconds") or 0)
            early_allowed = bool(limits.get("early_completion"))
            validity = int(limits.get("validity_seconds") or 0)
            policy = SimpleNamespace(
                poll_seconds=poll_seconds, quorum=effective_quorum,
                cleanup_guaranteed=(poll_seconds
                                    <= votes.MESSAGE_DELETE_WINDOW_SECONDS))
            quorum_source = "policy"
            notification_policy = dict(
                notification_policy
                or conditions.notification_policy_for_document(fixation))
        else:
            # Explicitly marked legacy path: no fixation record.  The fixed
            # settings are a compatibility fallback, never the adaptive main
            # path.  New intake purchases always carry a v60 document.
            policy = vote_policy()
            mode = DECISION_POLL
            if (policy.microgroup_owner_confirmation and decision is not None
                    and decision.microgroup and decision.owner_known):
                mode = DECISION_OWNER_CONFIRMATION
            effective_quorum, quorum_source = resolve_quorum(
                policy.quorum,
                (decision.eligible_voters if decision is not None else None),
                adaptive=policy.adaptive_quorum)
            approval = {"numerator": 1, "denominator": 2,
                        "comparison": "strictly_greater"}
            min_open = 0
            early_allowed = False
            validity = 0
            notification_policy = dict(notification_policy or {})
        stored_intent = dict(intent)
        stored_intent["decision_mode"] = mode
        stored_intent["configured_quorum"] = int(policy.quorum)
        stored_intent["effective_quorum"] = int(effective_quorum)
        stored_intent["quorum_source"] = quorum_source
        stored_intent["approval"] = dict(approval)
        stored_intent["minimum_open_seconds"] = int(min_open)
        stored_intent["early_completion"] = bool(early_allowed)
        stored_intent["proposal_validity_seconds"] = int(validity)
        if fixation is not None:
            stored_intent["policy_id"] = str(fixation.get("policy_id") or "")
        else:
            stored_intent["legacy_fixed_policy"] = True
        if decision is not None:
            stored_intent["initiator_is_owner"] = decision.initiator_is_owner
            if decision.eligible_voters is not None:
                stored_intent["eligible_voters"] = int(
                    decision.eligible_voters)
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
        owner_confirmed = bool(
            decision is not None and decision.initiator_is_owner)
        if (mode in (DECISION_OWNER_CONFIRMATION, DECISION_OWNER_DIRECT)
                and owner_confirmed):
            # Владелец сам подтвердил действие в предпросмотре (microgroup)
            # либо verified creator действует напрямую при недостижимом
            # кворуме: отдельного опроса нет, но исполнение идёт тем же путём
            # grant/action.  Обычный инициатор сюда не попадает.
            confirmed = {
                "decision_mode": mode,
                "confirmed_by": int(decision.owner_user_id),
                "confirmed_at": int(moment),
                "configured_quorum": int(policy.quorum),
                "effective_quorum": int(effective_quorum),
                "quorum_source": quorum_source,
            }
            if decision.eligible_voters is not None:
                confirmed["eligible_voters"] = int(decision.eligible_voters)
            row = VoteRecord(
                vote_id=vote_id, kind=kind, order_id=order.order_id,
                grant_id=str(grant_id), chat_id=chat_id,
                scope_key=scope_key,
                buyer_user_id=int(order.buyer_user_id),
                revision=int(quote.revision), state=VOTE_APPROVED,
                intent=stored_intent, question=_freeze_question(
                    question, fallback=question_fallback),
                description="",
                proposal_text=str(proposal_text or "")[:4000],
                closes_at=0, created_at=moment, updated_at=moment,
                result=confirmed,
                notification=(dict(notification_policy)
                              if notification_policy else {}),
                **policy_columns)
            if not self._store.create(row):
                again = self._store.find_by_order(
                    order.order_id, int(quote.revision), kind)
                if again is None:
                    return PublishResult(False, reason="store_conflict")
                return PublishResult(
                    True, vote_id=again.vote_id,
                    ref=f"{VOTE_REF_PREFIX}{again.vote_id}", duplicate=True)
            # Durable pre-effect курсор: рестарт между подтверждением и
            # действием не превращается в слепой повтор/ложный возврат.
            if before_send is not None:
                if not await before_send(f"{vote_id}"):
                    self._store.transition(
                        vote_id, expected=(VOTE_APPROVED,),
                        state=VOTE_FAILED,
                        failure_reason="checkpoint_unwritable")
                    self._store.record_event(
                        vote_id, "publish_failed", actor="system",
                        detail="checkpoint_unwritable")
                    return PublishResult(False, vote_id=vote_id,
                                         reason="checkpoint_unwritable")
            self._store.record_event(
                vote_id, "owner_confirmed", actor="buyer",
                detail=f"owner={int(decision.owner_user_id)}")
            logger.info("[shop-vote] owner confirmed directly | vote=%s | "
                        "order=%s | chat=%s", vote_id, order.order_id, chat_id)
            executed = await self._execute_approved(row, confirmed)
            return PublishResult(True, vote_id=vote_id,
                                 ref=f"{VOTE_REF_PREFIX}{vote_id}",
                                 executed=bool(executed))

        owner_mode = mode == DECISION_OWNER_CONFIRMATION
        row = VoteRecord(
            vote_id=vote_id, kind=kind, order_id=order.order_id,
            grant_id=str(grant_id), chat_id=chat_id, scope_key=scope_key,
            buyer_user_id=int(order.buyer_user_id),
            revision=int(quote.revision),
            state=(VOTE_OPEN if owner_mode else VOTE_PUBLISHING),
            intent=stored_intent, question=_freeze_question(
                question, fallback=question_fallback),
            description="", proposal_text=str(proposal_text or "")[:4000],
            closes_at=(int(moment) + int(policy.poll_seconds)
                       if owner_mode else 0),
            created_at=moment, updated_at=moment,
            notification=(dict(notification_policy)
                          if notification_policy else {}),
            **policy_columns)
        if not self._store.create(row):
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

        if owner_mode:
            # Durable pending ДО внешнего сообщения: рестарт после отправки
            # не превращает живое предложение в «outcome_unknown»/возврат.
            if before_send is not None:
                if not await before_send(f"{vote_id}"):
                    self._store.transition(
                        vote_id, expected=(VOTE_OPEN,), state=VOTE_FAILED,
                        failure_reason="checkpoint_unwritable")
                    return PublishResult(False, vote_id=vote_id,
                                         reason="checkpoint_unwritable")
            control_id = await self._send_control(
                vote_id, kind=kind, intent=stored_intent,
                proposal_text=proposal_text, chat_id=chat_id,
                policy=policy, order=order, target_facts=target_facts,
                decision_mode=mode, decision=decision,
                effective_quorum=int(effective_quorum),
                eligible_voters=(decision.eligible_voters
                                 if decision is not None else None))
            if control_id is None:
                self._store.transition(
                    vote_id, expected=(VOTE_OPEN,), state=VOTE_FAILED,
                    failure_reason="confirmation_message_failed")
                self._store.record_event(
                    vote_id, "publish_failed", actor="system",
                    detail="confirmation_message_failed")
                return PublishResult(False, vote_id=vote_id,
                                     reason="publish_failed")
            self._store.set_control_message(vote_id, control_id)
            self._store.record_event(
                vote_id, "awaiting_owner", actor="system",
                detail=f"owner={int(decision.owner_user_id)}")
            logger.info("[shop-vote] owner confirmation published | vote=%s "
                        "| order=%s | chat=%s", vote_id, order.order_id,
                        chat_id)
            return PublishResult(True, vote_id=vote_id,
                                 ref=f"{VOTE_REF_PREFIX}{vote_id}")

        if before_send is not None:
            if not await before_send(f"{vote_id}"):
                self._store.transition(
                    vote_id, expected=(VOTE_PUBLISHING,), state=VOTE_FAILED,
                    failure_reason="checkpoint_unwritable")
                return PublishResult(False, vote_id=vote_id,
                                     reason="checkpoint_unwritable")

        try:
            poll_silent = False
            if self._notifier is not None and notification_policy:
                silent_check = getattr(
                    self._notifier, "poll_disable_notification", None)
                if callable(silent_check):
                    try:
                        poll_silent = bool(silent_check(
                            notification_policy, chat_id=chat_id,
                            now=moment))
                    except Exception:      # noqa: BLE001 — poll важнее
                        poll_silent = False
            message = await self._bot.send_poll(
                chat_id=chat_id, question=row.question,
                options=["За", "Против"], is_anonymous=False,
                type="regular", allows_multiple_answers=False,
                open_period=int(policy.poll_seconds),
                disable_notification=poll_silent)
        except Exception as exc:      # noqa: BLE001 — честный исход
            logger.warning("[shop-vote] send_poll failed | order=%s | "
                           "error=%s", order.order_id, exc.__class__.__name__)
            self._store.transition(
                vote_id, expected=(VOTE_PUBLISHING,), state=VOTE_FAILED,
                failure_reason="publish_failed")
            self._store.record_event(vote_id, "publish_failed",
                                     actor="system",
                                     detail=exc.__class__.__name__)
            return PublishResult(False, vote_id=vote_id,
                                 reason="publish_failed")

        poll_id = str(getattr(getattr(message, "poll", None), "id", "") or "")
        message_id = int(getattr(message, "message_id", 0) or 0)
        if not poll_id or not message_id:
            self._store.transition(
                vote_id, expected=(VOTE_PUBLISHING,), state=VOTE_FAILED,
                failure_reason="delivery_unknown")
            return PublishResult(False, vote_id=vote_id,
                                 reason="delivery_unknown")
        closes_at = int(moment) + int(policy.poll_seconds)
        published = self._store.mark_published(
            vote_id, poll_id=poll_id, message_id=message_id,
            closes_at=closes_at, opens_at=int(moment),
            valid_until=policy_columns.get("valid_until"))
        if not published:
            # Другой публикатор уже подтвердил этот заказ: дубликат опроса
            # не остаётся в чате.
            await self._delete_message(chat_id, message_id)
            winner = self._store.find_by_order(
                order.order_id, int(quote.revision), kind)
            return PublishResult(
                False, vote_id=winner.vote_id if winner else vote_id,
                reason="duplicate_poll", duplicate=True)

        if self._notifier is not None:
            fresh = self._store.get(vote_id)
            if fresh is not None:
                try:
                    await self._notifier.on_published(fresh, now=moment)
                except Exception:      # noqa: BLE001 - gate stays fail-closed
                    logger.warning("[shop-vote] notification planning failed "
                                   "| vote=%s", vote_id, exc_info=True)
                    self._store.record_event(
                        vote_id, "notification_plan_failed", actor="system",
                        detail="planner_exception")

        control_id = await self._send_control(
            vote_id, kind=kind, intent=stored_intent,
            proposal_text=proposal_text, chat_id=chat_id, policy=policy,
            order=order, target_facts=target_facts,
            decision_mode=DECISION_POLL,
            effective_quorum=int(effective_quorum),
            eligible_voters=(decision.eligible_voters
                             if decision is not None else None),
            free=free)
        if control_id is not None:
            self._store.set_control_message(vote_id, control_id)
        self._store.record_event(
            vote_id, "published", actor="system",
            detail=f"poll={poll_id} message={message_id}")
        logger.info("[shop-vote] published | vote=%s | order=%s | chat=%s",
                    vote_id, order.order_id, chat_id)
        return PublishResult(True, vote_id=vote_id,
                             ref=f"{VOTE_REF_PREFIX}{vote_id}")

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
        owner_tag = ""
        if decision is not None and getattr(decision, "owner_username", ""):
            owner_tag = f" (@{str(decision.owner_username).lstrip('@')})"
        if kind == KIND_MODERATION:
            draft = moderation.IntentDraft(
                capability=str(intent.get("capability") or ""),
                target_user_id=intent.get("target_user_id"),
                target_label=str(intent.get("target_label") or ""),
                target_username=str(intent.get("target_username") or ""),
                target_message_id=intent.get("message_id"),
                duration_seconds=intent.get("duration_seconds"),
                cadence=int(intent.get("cadence") or 1),
                reason=str(intent.get("reason") or ""))
            if owner_mode:
                text = moderation.build_owner_confirmation_text(
                    draft, price_text=price_text, free=is_free,
                    initiator_is_owner=owner_is_initiator)
                if owner_tag:
                    text = text.replace(
                        "владелец группы",
                        f"владелец группы{owner_tag}", 1)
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
                                   if approval else ""))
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
                    initiator_is_owner=owner_is_initiator)
                if owner_tag:
                    text = text.replace(
                        "владелец группы",
                        f"владелец группы{owner_tag}", 1)
            else:
                effective = (int(policy.quorum) if effective_quorum is None
                             else int(effective_quorum))
                approval = (intent.get("approval")
                            if isinstance(intent.get("approval"),
                                          Mapping) else {})
                approval_text = (conditions.threshold_text(approval)
                                 if approval else "строгое большинство «За»")
                quorum_text = (f"Кворум: {effective} действительных голоса"
                               if eligible_voters is None else
                               f"Кворум: {effective} из "
                               f"{int(eligible_voters)} участников с правом "
                               "голоса")
                quorum_text = f"{quorum_text}; одобрение: {approval_text}"
                refund_text = ("Оплата не списывалась: возврат Stars не "
                               "требуется." if is_free else
                               "Если голосование не пройдёт, оплата не "
                               "возвращается (в отличие от модерации).")
                text = (
                    "Предложение новой личности для этого чата. Полный "
                    "текст ниже — неизменяемый, победившая ревизия будет "
                    f"применена после голосования.\n\n{proposal_text}\n\n"
                    f"Цена: {price_text}. Голосование открытое, один голос "
                    f"на участника, голос можно изменить. {quorum_text}, "
                    "строгое большинство «За». "
                    f"Длительность голосования: "
                    f"{_human_seconds(int(policy.poll_seconds))}."
                    f" {refund_text}")
        try:
            message = await self._bot.send_message(
                chat_id=int(chat_id), text=text[:4000],
                reply_markup=keyboard,
                disable_web_page_preview=True)
        except Exception:      # noqa: BLE001 — условия не критичны для poll
            logger.warning("[shop-vote] control message failed | vote=%s",
                           vote_id, exc_info=True)
            return None
        return int(getattr(message, "message_id", 0) or 0) or None

    @staticmethod
    def _price_text(order: Order) -> str:
        quote = order.quote
        if quote is None:
            return "неизвестно"
        if int(quote.actual_price_xtr) <= 0:
            return "Бесплатно"
        return f"{int(quote.actual_price_xtr)} ★"

    # ── ballots ────────────────────────────────────────────────────────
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
        due = self._store.due(self._now(), limit=limit)
        finalized: list[str] = []
        for vote in due:
            if await self._finalize(vote):
                finalized.append(vote.vote_id)
        return finalized

    async def finalize_vote(self, vote_id: str) -> bool:
        vote = self._store.get(vote_id)
        if vote is None:
            return False
        if conditions.is_v60(vote):
            if vote.state == VOTE_PUBLISHING:
                return False
            if vote.state == VOTE_OPEN:
                closes_at = int(vote.closes_at or 0)
                if closes_at <= 0 or self._now() < closes_at:
                    self._store.record_event(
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
        gate = self._notification_gate(vote)
        if gate == "wait":
            return False
        if not self._store.transition(
                vote.vote_id, expected=(VOTE_OPEN,), state=VOTE_FINALIZING):
            return False
        self._store.record_event(vote.vote_id, "finalizing",
                                 actor="system")
        if self._notifier is not None:
            cancel = getattr(self._notifier, "cancel", None)
            if callable(cancel):
                try:
                    await cancel(vote.vote_id, reason="vote_finalizing")
                except Exception:      # noqa: BLE001 — poll already closed
                    logger.warning("[shop-vote] notification cancel failed | "
                                   "vote=%s", vote.vote_id, exc_info=True)
        if gate == "undelivered":
            await self._fail_notification(vote)
            return True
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
        if self._notifier is not None:
            # Crash between open→finalizing and the gate must not approve a
            # serious/severe poll without a delivered notification.
            gate = self._notification_gate(fresh)
            if gate == "wait":
                return False
            if gate == "undelivered":
                await self._fail_notification(fresh)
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
        result: dict[str, Any] = {"stopped": bool(stopped),
                                  "reason": reason}
        if poll is not None:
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
        counted = [b for b in ballots if not b.retracted]
        result["native_total"] = (int(native_total)
                                  if native_total is not None else None)
        result["recorded"] = len(counted)
        if native_total is None and conditions.is_v60(fresh):
            # v60 never tallies an unproven total.  Wait (durably, still
            # ``finalizing``) for the authoritative closed update up to the
            # grace window, then fail honestly with refund/attention.
            closes_at = int(fresh.closes_at or 0)
            grace = _self_close_grace_seconds()
            if closes_at > 0 and int(self._now()) < closes_at + grace:
                self._store.record_event(
                    fresh.vote_id, "awaiting_closed_total", actor="system",
                    detail=f"until={closes_at + grace}")
                return False
            result["reason"] = "incomplete_ballots"
            await self._fail_undecidable(
                fresh, reason="incomplete_ballots", result=result)
            return True
        if native_total is not None and int(native_total) != len(counted):
            # Пропущенные poll_answer (рестарт/сбой) нельзя восстановить по
            # агрегатам: идентичность голосующих недоказуема. Проверка
            # применима только к достоверно известному native total;
            # самозакрывшийся опрос без snapshot tally-ится по durable
            # бюллетеням.
            if conditions.is_v60(fresh):
                result["reason"] = "incomplete_ballots"
                await self._fail_undecidable(
                    fresh, reason="incomplete_ballots", result=result)
                return True
            await self._reject(fresh, reason="incomplete_ballots",
                               result=result)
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
        if self._notifier is not None:
            coverage_getter = getattr(self._notifier, "coverage_for", None)
            if callable(coverage_getter):
                try:
                    coverage = dict(coverage_getter(fresh.vote_id) or {})
                except Exception:      # noqa: BLE001 — результат важнее
                    coverage = {}
                if coverage.get("partial"):
                    result["coverage_partial"] = True
                    result["notification"] = coverage
                    self._store.record_event(
                        fresh.vote_id, "notification_coverage_partial",
                        actor="system",
                        detail=str(coverage.get("gap_reason") or
                                   "partial_delivery")[:120])
        if not self._store.transition(
                fresh.vote_id, expected=(VOTE_FINALIZING,),
                state=VOTE_APPROVED, result=result):
            return True
        self._store.record_event(fresh.vote_id, "approved", actor="system")
        await self._execute_approved(fresh, result)
        return True

    def _notification_gate(self, vote: VoteRecord) -> str:
        if self._notifier is None:
            return "ok"
        gate = getattr(self._notifier, "finalize_gate", None)
        if not callable(gate):
            return "ok"
        try:
            return str(gate(vote, now=self._now()))
        except Exception:      # noqa: BLE001 — нет доказательства доставки
            logger.warning("[shop-vote] notification gate failed | vote=%s",
                           vote.vote_id, exc_info=True)
            closes_at = int(getattr(vote, "closes_at", 0) or 0)
            if closes_at and self._now() >= closes_at + 120:
                return "undelivered"
            return "wait"

    async def _fail_notification(self, vote: VoteRecord) -> None:
        """Serious/severe without any delivered notification: no approval."""
        fresh = self._store.get(vote.vote_id) or vote
        coverage: dict[str, Any] = {}
        coverage_getter = getattr(self._notifier, "coverage_for", None)
        if callable(coverage_getter):
            try:
                coverage = dict(coverage_getter(fresh.vote_id) or {})
            except Exception:      # noqa: BLE001 — итог уже fail-closed
                coverage = {}
        result = {"decision_mode": self._decision_mode(fresh),
                  "reason": "notification_undelivered",
                  "notification": coverage}
        if not self._store.transition(
                fresh.vote_id, expected=(VOTE_FINALIZING,),
                state=VOTE_FAILED, result=result,
                failure_reason="notification_undelivered"):
            return
        self._store.record_event(fresh.vote_id, "notification_undelivered",
                                 actor="system",
                                 detail="no chunk delivered")
        await self._cleanup_poll(fresh)
        order = _order_of(self._orders, fresh.order_id)
        if order is not None:
            self._refund(
                order, scenario=RefundScenario.SYSTEM_DELIVERY_FAILURE,
                reason="notification_undelivered", attention=True)
            free = order.payment is None
            tail = ("Оплата не списывалась." if free else
                    "Оплата будет проверена для возврата.")
            await self._announce(
                fresh, "Голосование остановлено: не удалось обеспечить "
                       f"обязательное уведомление участников. {tail}")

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
                    is_closed=True, total_voter_count=snapshot_total), False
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

    def record_poll_closed(self, poll_id: str, *, native_total: int) -> bool:
        """Достоверный ``poll`` update с ``is_closed`` от Telegram."""
        vote = self._store.find_by_poll(str(poll_id or ""))
        if vote is None:
            return False
        if vote.state not in (VOTE_OPEN, VOTE_FINALIZING):
            return False
        return self._store.record_poll_closed(
            vote.vote_id, native_total=int(native_total))

    async def _tally(self, vote: VoteRecord, ballots: Sequence[votes.Ballot]
                     ) -> tuple[dict, str]:
        document = self._verified_policy(vote)
        if document is not None:
            fixed = conditions.limits_from_policy(document)
            frozen_quorum = int(fixed.get("quorum") or 0)
            frozen_threshold = dict(fixed.get("threshold") or {})
            frozen_electorate = (document.get("electorate")
                                 if isinstance(document.get("electorate"),
                                               Mapping) else {})
            frozen_eligible = frozen_electorate.get("eligible_voters")
        else:
            # Explicit legacy fallback: the fixed global settings are used
            # only for rows that carry no fixation record.
            legacy = vote_policy()
            frozen_quorum = int(legacy.quorum)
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
            eligible.append(user_id)
            if ballot.choice == OPTION_YES:
                yes += 1
            elif ballot.choice == OPTION_NO:
                no += 1
        valid = yes + no
        eligible_voters = await moderation.count_eligible_voters(
            self._bot, chat_id=int(vote.chat_id))
        if document is not None:
            # Frozen v60 conditions: quorum and threshold never move after
            # publication and never use floating point/rounding.
            effective = int(frozen_quorum)
            quorum_source = "policy"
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
            frozen = frozen_eligible if isinstance(frozen_eligible, int) else (
                eligible_voters)
        else:
            # Explicit legacy fallback (no fixation record).
            effective, quorum_source = resolve_quorum(
                legacy.quorum, eligible_voters,
                adaptive=legacy.adaptive_quorum)
            quorum_met = valid >= int(effective)
            approved = bool(quorum_met and yes > no)
            frozen = eligible_voters
            if approved:
                tally_reason = ""
            elif not quorum_met:
                tally_reason = "quorum_short"
            elif yes == no:
                tally_reason = "tie"
            else:
                tally_reason = "vote_not_passed"
        return ({"yes": yes, "no": no, "valid": valid,
                 "eligible": len(eligible),
                 "eligible_voters": frozen,
                 "configured_quorum": int(frozen_quorum),
                 "quorum": int(effective),
                 "quorum_source": quorum_source,
                 "approval": frozen_threshold,
                 "approved": bool(approved)}, tally_reason)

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
        if not self._store.transition(
                vote.vote_id, expected=(VOTE_FINALIZING,),
                state=VOTE_FAILED, result=dict(result),
                failure_reason=reason):
            return
        self._store.record_event(vote.vote_id, "failed", actor="system",
                                 detail=reason)
        if self._notifier is not None:
            cancel = getattr(self._notifier, "cancel", None)
            if callable(cancel):
                try:
                    await cancel(vote.vote_id, reason="vote_failed")
                except Exception:      # noqa: BLE001
                    pass
        await self._cleanup_poll(vote)
        order = _order_of(self._orders, vote.order_id)
        if order is not None:
            # T14.13/§4.3: an undecidable outcome is a system failure, not a
            # lost vote.  It goes to the refund-attention lane (no automatic
            # double refund); the admin/reconciliation path owns the money.
            self._refund(
                order, scenario=RefundScenario.SYSTEM_DELIVERY_FAILURE,
                reason=reason, attention=True)
            tail = ("Оплата не списывалась." if order.payment is None else
                    "Оплата будет проверена для возврата.")
            await self._announce(
                vote, "Не удалось достоверно завершить голосование. "
                      f"{tail}")

    async def _reject(self, vote: VoteRecord, *, reason: str,
                      result: Mapping[str, Any]) -> None:
        if self._notifier is not None:
            coverage_getter = getattr(self._notifier, "coverage_for", None)
            if callable(coverage_getter):
                try:
                    coverage = dict(coverage_getter(vote.vote_id) or {})
                except Exception:      # noqa: BLE001 — исход важнее
                    coverage = {}
                if coverage.get("partial"):
                    result = dict(result)
                    result["coverage_partial"] = True
                    result["notification"] = coverage
                    self._store.record_event(
                        vote.vote_id, "notification_coverage_partial",
                        actor="system",
                        detail=str(coverage.get("gap_reason") or
                                   "partial_delivery")[:120])
        if not self._store.transition(
                vote.vote_id, expected=(VOTE_FINALIZING,),
                state=VOTE_REJECTED, result=result,
                failure_reason=reason):
            return
        self._store.record_event(vote.vote_id, "rejected", actor="system",
                                 detail=reason)
        if self._notifier is not None:
            cancel = getattr(self._notifier, "cancel", None)
            if callable(cancel):
                try:
                    await cancel(vote.vote_id, reason="vote_rejected")
                except Exception:      # noqa: BLE001 — решение уже durable
                    logger.warning("[shop-vote] notification cancel failed | "
                                   "vote=%s", vote.vote_id, exc_info=True)
        await self._cleanup_poll(vote)
        if self._decision_mode(vote) == DECISION_OWNER_CONFIRMATION:
            await self._grants.revoke_grant(vote.grant_id, "owner_rejected")
        order = _order_of(self._orders, vote.order_id)
        yes = int(result.get("yes", 0) or 0)
        no = int(result.get("no", 0) or 0)
        # Only a real tally may be announced as numbers. When the outcome
        # could not be determined (poll state unknown, incomplete ballots,
        # unverifiable membership) recorded ballots must never be reported as
        # "0 за, 0 против" (live defect VOTE-SELFCLOSE-01 wording).
        tallied = "approved" in result
        if order is not None:
            free = order.payment is None
            owner_mode = (self._decision_mode(vote)
                          == DECISION_OWNER_CONFIRMATION)
            undecidable = reason in (
                "incomplete_ballots", "membership_unverified",
                "poll_unavailable", "poll_not_closed", "policy_unavailable",
                "notification_undelivered")
            if undecidable:
                # The service was not delivered and the outcome is not
                # proven: system refund + attention, not "vote lost".
                self._refund(
                    order, scenario=RefundScenario.SYSTEM_DELIVERY_FAILURE,
                    reason=f"vote_{reason}", attention=False)
                tail = ("Оплата не списывалась." if free else
                        "Оплата будет проверена для возврата.")
                lead = ("Голосование остановлено: не удалось обеспечить "
                        "обязательное уведомление участников."
                        if reason == "notification_undelivered" else
                        "Не удалось достоверно определить итог голосования.")
                await self._announce(vote, f"{lead} {tail}")
                return
            if vote.kind == KIND_MODERATION:
                # Для бесплатного заказа _refund безопасно отменяет его без
                # обещания возврата Stars.
                self._refund(order, scenario=RefundScenario.
                             MODERATION_VOTE_NOT_PASSED,
                             reason="moderation_vote_not_passed")
                if owner_mode:
                    lead = ("Владелец группы отклонил действие."
                            if reason == "owner_rejected" else
                            "Владелец группы не подтвердил действие.")
                    tail = ("Действие не выполнено. Оплата не списывалась."
                            if free else
                            "Действие не выполнено. Оплата возвращается.")
                    await self._announce(vote, f"{lead} {tail}")
                else:
                    tail = ("Действие не выполнено. Оплата не списывалась."
                            if free else
                            "Действие не выполнено. Оплата возвращается.")
                    if tallied:
                        await self._announce(
                            vote, f"Голосование не прошло: {yes} за, "
                                  f"{no} против. {tail}")
                    else:
                        await self._announce(
                            vote, "Не удалось достоверно определить итог "
                                  f"голосования. {tail}")
            else:
                # §8.1: проигрыш корректно опубликованного голосования по
                # личности сам по себе не возвращается.
                decision = decide_refund(
                    RefundScenario.COLLECTIVE_VOTE_LOST, order)
                self._store.record_event(
                    vote.vote_id, "no_refund", actor="system",
                    detail=decision.reason.value)
                if owner_mode:
                    lead = ("Владелец группы отклонил действие."
                            if reason == "owner_rejected" else
                            "Владелец группы не подтвердил действие.")
                    tail = ("Новая личность не применена. Оплата не "
                            "списывалась." if free else
                            "Новая личность не применена; оплата не "
                            "возвращается по условиям товара.")
                    await self._announce(vote, f"{lead} {tail}")
                else:
                    tail = ("оплата не списывалась." if free else
                            "оплата не возвращается по условиям товара.")
                    if tallied:
                        await self._announce(
                            vote, f"Голосование не прошло: {yes} за, "
                                  f"{no} против. Новая личность не "
                                  f"применяется; {tail}")
                    else:
                        await self._announce(
                            vote, "Не удалось достоверно определить итог "
                                  f"голосования. Новая личность не "
                                  f"применяется; {tail}")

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
        if not self._store.transition(
                vote.vote_id, expected=(VOTE_APPROVED,),
                state=VOTE_EXECUTING, result=dict(result)):
            return False
        self._store.record_event(vote.vote_id, "executing", actor="system")
        now = self._now()
        if vote.kind == KIND_PERSONALITY:
            return await self._apply_personality(vote, result, now)
        return await self._apply_moderation(vote, result, now)

    async def _apply_moderation(self, vote: VoteRecord,
                                result: Mapping[str, Any], now: int) -> bool:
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
                "cadence": effect.get("cadence"),
                "target_user_id": target.get("user_id"),
                "target_message_id": target.get("message_id"),
            }
            mirror = {
                "capability": str(vote.intent.get("capability") or ""),
                "duration_seconds": vote.intent.get("duration_seconds"),
                "cadence": vote.intent.get("cadence"),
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
        facts = await moderation.verify_target(
            self._bot, chat_id=int(vote.chat_id),
            user_id=intent.target_user_id, needs_restrict=needs_restrict,
            needs_delete=needs_delete, buyer_user_id=int(vote.buyer_user_id))
        if not facts.ok:
            # Цель/права изменились после голосования: санкция не исполняется,
            # модерация возвращает оплату (§7.6/§7.4).
            self._store.transition(
                vote.vote_id, expected=(VOTE_EXECUTING,), state=VOTE_FAILED,
                result=dict(result), failure_reason=f"target:{facts.reason}")
            self._store.record_event(vote.vote_id, "execution_failed",
                                     actor="system",
                                     detail=f"target:{facts.reason}")
            await self._cleanup_poll(vote)
            order = _order_of(self._orders, vote.order_id)
            if order is not None:
                self._refund(order, scenario=RefundScenario.
                             MODERATION_TARGET_UNAVAILABLE,
                             reason="moderation_target_unavailable")
            return False
        # Compute the paid term from the *send* moment, not from the time the
        # finalization started: ``verify_target`` above performs network calls.
        # A stale ``now`` could already put a 60 s term inside Telegram's
        # "less than 30 s => permanent" window.
        send_now = self._now()
        restriction = await moderation.existing_restriction_state(
            self._bot, chat_id=int(vote.chat_id),
            user_id=intent.target_user_id, capability=intent.capability,
            duration_seconds=intent.duration_seconds, now=int(send_now))
        if restriction == "unknown":
            await self._fail_execution(
                vote, "membership_unverified", result, attention=True)
            return False
        if restriction == "equal_or_stronger":
            self._store.transition(
                vote.vote_id, expected=(VOTE_EXECUTING,), state=VOTE_FAILED,
                result=dict(result), failure_reason="already_restricted")
            self._store.record_event(vote.vote_id, "execution_failed",
                                     actor="system",
                                     detail="already_restricted")
            await self._cleanup_poll(vote)
            order = _order_of(self._orders, vote.order_id)
            if order is not None:
                self._refund(
                    order, scenario=RefundScenario.SYSTEM_DELIVERY_FAILURE,
                    reason="already_restricted", attention=False,
                    reason_override=RefundReason.ALREADY_RESTRICTED)
                await self._announce(
                    vote, "Участник уже находится под этим ограничением. "
                          "Действие не повторялось; оплата возвращается.")
            return False
        until_ts = _duration_until(execution_intent, send_now)
        if (until_ts is not None
                and until_ts - send_now < MODERATION_MIN_DURATION_SECONDS):
            # A legacy/frozen intent below the safe minimum must never be sent:
            # Telegram would turn it into a permanent restriction. Fail closed
            # and refund instead of applying a different term.
            await self._fail_execution(vote, "duration_too_short", result)
            return False
        outcome = await moderation.execute_capability(
            self._bot, chat_id=int(vote.chat_id), intent=execution_intent,
            until_ts=until_ts)
        if not outcome.ok:
            await self._fail_execution(vote, outcome.reason, result)
            return False
        rule_id = ""
        if intent.capability == moderation.CAP_DELETE_NEW:
            rule = ModerationRule(
                rule_id=uuid.uuid4().hex, vote_id=vote.vote_id,
                order_id=vote.order_id, grant_id=vote.grant_id,
                chat_id=int(vote.chat_id),
                target_user_id=int(intent.target_user_id or 0),
                cadence=int(intent.cadence or 1), state=RULE_ACTIVE,
                activated_at=int(send_now),
                expires_at=int(until_ts or send_now))
            if not self._store.create_rule(rule):
                await self._fail_execution(vote, "rule_store_failed", result)
                return False
            rule_id = rule.rule_id
            outcome = moderation.ExecutionOutcome(
                True, ref=f"rule:{rule_id}", rule_id=rule_id)
        if not self._store.transition(
                vote.vote_id, expected=(VOTE_EXECUTING,),
                state=VOTE_EXECUTED, result=dict(result),
                execution_ref=outcome.ref):
            return False
        self._store.record_event(vote.vote_id, "executed", actor="system",
                                 detail=outcome.ref)
        logger.info("[shop-vote] moderation executed | vote=%s | ref=%s",
                    vote.vote_id, outcome.ref)
        # Delivery = фактически выполненное действие, не публикация опроса.
        self._complete_delivery(vote, outcome.ref)
        if self._decision_mode(vote) == DECISION_OWNER_CONFIRMATION:
            await self._announce(
                vote, "Действие подтверждено владельцем группы и выполнено.")
        else:
            await self._announce(
                vote, "Голосование прошло. Действие выполнено.")
        await self._cleanup_poll(vote)
        return True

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
        if not self._store.transition(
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
        if not self._store.transition(
                vote.vote_id, expected=(VOTE_EXECUTING,),
                state=VOTE_EXECUTED, result=dict(result),
                execution_ref=f"persona:{vote.chat_id}",
                baseline=baseline,
                role_until=(int(apply_now) + duration
                            if duration > 0 else None)):
            return False
        self._store.record_event(vote.vote_id, "role_activated",
                                 actor="system",
                                 detail=f"until={int(apply_now) + duration}")
        self._complete_delivery(vote, f"persona:{vote.chat_id}")
        if self._decision_mode(vote) == DECISION_OWNER_CONFIRMATION:
            await self._announce(
                vote, "Владелец группы подтвердил новую личность. Она "
                      f"применена до {_human_seconds(duration)} с момента "
                      "активации.")
        else:
            await self._announce(
                vote, "Голосование прошло. Новая личность применена до "
                      f"{_human_seconds(duration)} с момента активации.")
        await self._cleanup_poll(vote)
        return True

    def _complete_delivery(self, vote: VoteRecord, execution_ref: str) -> bool:
        """Подтвердить delivery заказа только после фактического действия."""
        order = _order_of(self._orders, vote.order_id)
        if order is None:
            return False
        if order.status is OrderStatus.DELIVERED:
            return True
        if order.status is not OrderStatus.EXECUTING:
            return False
        try:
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
        if not self._store.transition(
                vote.vote_id,
                expected=(VOTE_OPEN, VOTE_FINALIZING, VOTE_APPROVED),
                state=VOTE_FAILED,
                result={"reason": "proposal_expired",
                        "valid_until": vote.valid_until},
                failure_reason="proposal_expired"):
            return False
        self._store.record_event(vote.vote_id, "proposal_expired",
                                 actor="system",
                                 detail=f"valid_until={vote.valid_until}")
        await self._cleanup_poll(vote)
        order = _order_of(self._orders, vote.order_id)
        if order is not None:
            self._refund(
                order, scenario=RefundScenario.PROPOSAL_EXPIRED,
                reason="proposal_expired",
                reason_override=RefundReason.PROPOSAL_EXPIRED)
            tail = ("Оплата не списывалась." if order.payment is None else
                    "Оплата возвращается.")
            await self._announce(
                vote, f"Предложение утратило актуальность до исполнения. {tail}")
        return True

    async def _fail_execution(self, vote: VoteRecord, reason: str,
                              result: Mapping[str, Any], *,
                              attention: bool = False,
                              refund_scenario: RefundScenario | None = None,
                              refund_reason_override: RefundReason | None = None
                              ) -> None:
        self._store.transition(
            vote.vote_id, expected=(VOTE_APPROVED, VOTE_EXECUTING),
            state=VOTE_FAILED,
            result=dict(result), failure_reason=str(reason)[:200])
        self._store.record_event(vote.vote_id, "execution_failed",
                                 actor="system", detail=str(reason)[:200])
        await self._cleanup_poll(vote)
        order = _order_of(self._orders, vote.order_id)
        if order is None:
            return
        owner_mode = (self._decision_mode(vote)
                      == DECISION_OWNER_CONFIRMATION)
        free = order.payment is None
        scenario = refund_scenario or (
            RefundScenario.SYSTEM_DELIVERY_FAILURE
            if vote.kind == KIND_MODERATION
            else RefundScenario.ACTIVATION_FAILED)
        if vote.kind == KIND_MODERATION:
            self._refund(order, scenario=scenario,
                         reason=f"execution_{reason}", attention=attention,
                         reason_override=refund_reason_override)
            if owner_mode:
                lead = "Действие подтверждено владельцем, но не выполнено."
            else:
                lead = "Голосование прошло, но действие не выполнено."
            if attention:
                tail = "Проверяю состояние платежа."
            elif free:
                tail = "Оплата не списывалась."
            else:
                tail = "Оплата возвращается."
            await self._announce(vote, f"{lead} {tail}")
        else:
            # Публикация состоялась, роль не применена по технической причине:
            # это недоставка — возврат (§8.1).
            self._refund(order, scenario=scenario,
                         reason=f"activation_{reason}", attention=attention,
                         reason_override=refund_reason_override)
            if owner_mode:
                lead = ("Владелец подтвердил личность, но она не применена.")
            else:
                lead = "Голосование прошло, но новая личность не применена."
            if attention:
                tail = "Проверяю состояние платежа."
            elif free:
                tail = "Оплата не списывалась."
            else:
                tail = "Оплата возвращается."
            await self._announce(vote, f"{lead} {tail}")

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
        if not self._store.transition(
                vote.vote_id, expected=(VOTE_PUBLISHING, VOTE_OPEN,
                                        VOTE_FINALIZING, VOTE_APPROVED),
                state=VOTE_CANCELLED, failure_reason=str(reason)[:200]):
            return CancelResult(False, "not_cancellable")
        self._store.record_event(
            vote.vote_id, "cancelled", actor=("admin" if admin else "buyer"),
            detail=str(reason)[:120])
        if self._notifier is not None:
            cancel = getattr(self._notifier, "cancel", None)
            if callable(cancel):
                try:
                    await cancel(vote.vote_id, reason="vote_cancelled")
                except Exception:      # noqa: BLE001 — отмена уже durable
                    logger.warning("[shop-vote] notification cancel failed | "
                                   "vote=%s", vote.vote_id, exc_info=True)
        await self._grants.revoke_grant(vote.grant_id, "vote_cancelled")
        await self._cleanup_poll(vote)
        order = _order_of(self._orders, vote.order_id)
        if order is None:
            return CancelResult(True)
        if admin:
            # Emergency stop: неизвестный исход → ручная сверка, не
            # автоматический refund за возможно оказанную услугу.
            self._refund(order, scenario=RefundScenario.ADMIN_EMERGENCY_STOP,
                         reason="admin_emergency_stop", attention=True)
        else:
            self._refund(order, scenario=RefundScenario.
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
            if self._store.transition(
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
            if not self._store.transition(
                    vote.vote_id, expected=(VOTE_OPEN,),
                    state=VOTE_FINALIZING, result=rejected):
                return DecisionResult(False, "not_pending")
            self._store.record_event(vote.vote_id, "owner_rejected",
                                     actor="owner",
                                     detail=f"owner={int(owner_id)}")
            await self._reject(vote, reason="owner_rejected",
                               result=rejected)
            return DecisionResult(True, "rejected")
        if not self._store.transition(
                vote.vote_id, expected=(VOTE_OPEN,),
                state=VOTE_APPROVED, result=result):
            return DecisionResult(False, "not_pending")
        self._store.record_event(vote.vote_id, "owner_approved",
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
        settled = self.reconcile_orders(limit=limit)
        expired_sessions = self._store.expire_sessions(now)
        purged = self._store.purge_sessions(now - SESSION_PURGE_SECONDS)
        return {"expired": expired, "finalizing": finalizing,
                "approved": approved,
                "executing": executing, "settled": settled,
                "sessions_expired": expired_sessions,
                "sessions_purged": purged}

    async def _recover_executing(self, vote: VoteRecord) -> None:
        """Незавершённое исполнение: доказать эффект или честный attention."""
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
                if self._store.transition(
                        vote.vote_id, expected=(VOTE_EXECUTING,),
                        state=VOTE_EXECUTED, result=dict(vote.result or {}),
                        execution_ref=f"persona:{vote.chat_id}",
                        baseline=baseline,
                        role_until=(int(self._now()) + duration
                                    if duration > 0 else None)):
                    self._store.record_event(
                        vote.vote_id, "execution_recovered", actor="system")
                    self._complete_delivery(vote, f"persona:{vote.chat_id}")
                return
        await self._fail_execution(
            vote, "outcome_unknown", dict(vote.result or {}),
            attention=True)

    def reconcile_orders(self, *, limit: int = 20) -> list[str]:
        """Терминальное голосование не оставляет оплаченный заказ висеть.

        Источник — реально исполняющиеся заказы, а не все терминальные голоса:
        иначе старые завершённые заказы навсегда занимали бы ``limit`` и новый
        зависший заказ никогда не дошёл бы до расчёта.
        """
        settled: list[str] = []
        lister = getattr(getattr(self._orders, "store", None),
                         "active_slot_orders", None)
        if not callable(lister):
            return settled
        try:
            candidates = [order for order in lister()
                          if order.status is OrderStatus.EXECUTING]
        except Exception:      # noqa: BLE001 — чтение не должно ронять tick
            logger.warning("[shop-vote] reconcile read failed", exc_info=True)
            return settled
        moment = datetime.now(timezone.utc)
        for order in candidates:
            if len(settled) >= int(limit):
                break
            votes = self._store.list_for_order(order.order_id)
            terminal = [v for v in votes
                        if v.state in (VOTE_EXECUTED, VOTE_EXPIRED,
                                       VOTE_REJECTED, VOTE_FAILED,
                                       VOTE_CANCELLED)]
            if not terminal:
                continue
            vote = terminal[-1]
            financial = str(getattr(order.financial_state, "value",
                                    order.financial_state or ""))
            if vote.state in (VOTE_EXECUTED, VOTE_EXPIRED):
                if self._complete_delivery(
                        vote, vote.execution_ref or vote.vote_id):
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
                    order, scenario=RefundScenario.SYSTEM_DELIVERY_FAILURE,
                    reason="reconciled_failed",
                    attention=(str(vote.failure_reason) == "outcome_unknown"))
            else:
                # Проигрыш голосования по личности не возвращается, но заказ
                # обязан выйти из executing честным «не выполнено».
                try:
                    self._orders.mark_failed(
                        order.order_id, expected_version=order.version,
                        idempotency_key=f"shop-vote-failed:{order.order_id}",
                        failure_reason="vote_not_passed", now=moment)
                except Exception:      # noqa: BLE001 — уже терминален
                    logger.info("[shop-vote] reconcile mark_failed skipped | "
                                "order=%s", order.order_id)
            settled.append(vote.vote_id)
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
                self._store.record_event(
                    vote.vote_id, "role_restore_skipped", actor="system",
                    detail=reason)
                if reason == "persona_conflict":
                    self._store.transition(
                        vote.vote_id, expected=(VOTE_EXECUTED,),
                        state=VOTE_EXPIRED,
                        failure_reason="role_restore_conflict")
                    expired.append(vote.vote_id)
                continue
            if self._store.transition(
                    vote.vote_id, expected=(VOTE_EXECUTED,),
                    state=VOTE_EXPIRED):
                self._store.record_event(vote.vote_id, "role_expired",
                                         actor="system")
                expired.append(vote.vote_id)
        return expired

    async def expire_rules(self, *, limit: int = 10) -> list[str]:
        finished: list[str] = []
        for rule in self._store.rules_due(self._now(), limit=limit):
            if self._store.finish_rule(rule.rule_id, state=RULE_COMPLETED):
                self._store.record_event(
                    rule.vote_id, "rule_completed", actor="system",
                    detail=f"seen={rule.seen_count} "
                           f"matched={rule.matched_count}")
                finished.append(rule.rule_id)
        return finished

    async def handle_message(self, *, chat_id: int, user_id: int,
                             message_id: int) -> bool:
        """Событийное правило §7.6: удалить N-е новое сообщение цели.

        Считаются только новые сообщения цели после активации; альбом/дубликат
        update даёт один и тот же ``message_id`` и второй раз не считается.
        """
        rules = self._store.active_rules(int(chat_id), int(user_id))
        if not rules:
            return False
        deleted = False
        for rule in rules:
            if int(message_id) <= 0:
                continue
            if rule.last_message_id == int(message_id):
                continue
            seen = int(rule.seen_count) + 1
            matched = (seen % max(1, int(rule.cadence))) == 0
            self._store.bump_rule(rule.rule_id, matched=matched,
                                  last_message_id=int(message_id))
            if not matched:
                continue
            try:
                await self._bot.delete_message(chat_id=int(chat_id),
                                               message_id=int(message_id))
            except Exception as exc:      # noqa: BLE001 — честный лог
                self._store.finish_rule(
                    rule.rule_id, state="failed",
                    failure_reason=exc.__class__.__name__)
                self._store.record_event(
                    rule.vote_id, "rule_delete_failed", actor="system",
                    detail=exc.__class__.__name__)
                continue
            deleted = True
            self._store.record_event(
                rule.vote_id, "rule_deleted", actor="system",
                detail=f"message={int(message_id)}")
        return deleted

    # ── cleanup ────────────────────────────────────────────────────────
    async def _cleanup_poll(self, vote: VoteRecord) -> None:
        if vote.message_id:
            try:
                await self._bot.delete_message(
                    chat_id=int(vote.chat_id), message_id=int(vote.message_id))
            except Exception as exc:      # noqa: BLE001 — итог уже записан
                self._store.record_event(
                    vote.vote_id, "poll_cleanup_failed", actor="system",
                    detail=exc.__class__.__name__)
        if vote.control_message_id:
            await self._delete_message(int(vote.chat_id),
                                       int(vote.control_message_id))

    async def _delete_message(self, chat_id: int, message_id: int) -> bool:
        try:
            await self._bot.delete_message(chat_id=int(chat_id),
                                           message_id=int(message_id))
            return True
        except Exception:      # noqa: BLE001 — остаточное сообщение без прав
            return False

    async def _announce(self, vote: VoteRecord, text: str) -> None:
        """Короткий публичный итог; сбой публикации не меняет состояние."""
        try:
            await self._bot.send_message(chat_id=int(vote.chat_id),
                                         text=str(text)[:500])
        except Exception:      # noqa: BLE001 — итог уже durable
            logger.warning("[shop-vote] result announcement failed | vote=%s",
                           vote.vote_id, exc_info=True)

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
                        amount_xtr: int) -> None:
        payment = order.payment
        if payment is None:
            return
        moment = datetime.now(timezone.utc)
        append = getattr(self._orders.store, "append", None)
        if append is None:
            logger.warning("[shop-vote] ledger append unavailable | order=%s",
                           order.order_id)
            return
        entry = LedgerEntry(
            entry_id=uuid.uuid4().hex, kind=LedgerKind.ADJUSTMENT,
            order_id=order.order_id, charge_id=payment.charge_id,
            amount_xtr=int(amount_xtr), balance_effect_xtr=0,
            idempotency_key=(
                f"shop-vote-refund:{order.order_id}:{payment.charge_id}"),
            created_at=moment, requires_refund=True,
            note=f"vote outcome: {reason}"[:200],
            payer_user_id=int(payment.payer_user_id))
        try:
            append(entry)
        except Exception:      # noqa: BLE001 — idempotent replay
            logger.info("[shop-vote] refund entry already exists | order=%s",
                        order.order_id)
        refund = RefundRecord(
            refund_id=f"shop-vote:{order.order_id}:{payment.charge_id}",
            amount_xtr=int(amount_xtr), reason_code=str(reason)[:64],
            status="pending", created_at=moment)
        try:
            self._orders.record_refund_pending(
                order.order_id, refund, expected_version=order.version,
                idempotency_key=f"shop-vote-refund-pending:{order.order_id}",
                now=moment)
        except Exception:      # noqa: BLE001 — уже возвращён/терминален
            logger.info("[shop-vote] refund pending not applied | order=%s",
                        order.order_id)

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
            if not self._store.transition(
                    vote.vote_id, expected=(VOTE_PUBLISHING,),
                    state=VOTE_FAILED,
                    failure_reason="publish_unconfirmed"):
                continue
            self._store.record_event(vote.vote_id, "publish_unconfirmed",
                                     actor="system")
            order = _order_of(self._orders, vote.order_id)
            if order is not None:
                self._refund(order,
                             scenario=RefundScenario.SYSTEM_DELIVERY_FAILURE,
                             reason="publish_unconfirmed", attention=True)
            resolved.append(vote.vote_id)
        return resolved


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
            await asyncio.sleep(self._interval)

    async def tick(self) -> dict:
        finalized = await self._lifecycle.finalize_due(limit=self._batch)
        notifications = {}
        notifier = getattr(self._lifecycle, "notifier", None)
        if notifier is not None:
            try:
                notifications = await notifier.tick(
                    limit=self._batch, now=self._now())
            except Exception:      # noqa: BLE001 — цикл не умирает
                logger.warning("[shop-vote] notification tick failed",
                               exc_info=True)
        recovered = await self._lifecycle.recover_stale(limit=self._batch)
        stopped = await self._lifecycle.cancel_stopped(limit=self._batch)
        roles = await self._lifecycle.expire_roles(limit=self._batch)
        rules = await self._lifecycle.expire_rules(limit=self._batch)
        stale = await self._lifecycle.resolve_stale_publishing(
            limit=self._batch)
        return {"finalized": finalized, "notifications": notifications,
                "recovered": recovered,
                "stopped": stopped, "roles": roles, "rules": rules,
                "stale": stale}


__all__ = [
    "ActionGrantsVotePort", "BotPersonaPort", "CancelResult", "DecisionResult",
    "GrantsPort", "PersonaConflict", "PersonaPort", "PublishResult",
    "ShopVoteLifecycle", "ShopVoteLifecycleWorker", "VOTE_REF_PREFIX",
]
