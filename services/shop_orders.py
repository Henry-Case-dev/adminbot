"""EPIC-LIVING-PERSONALITY v0.6 §4 — заказы, FSM, заморозка предложения.

Это срез «storage interface»: строгий жизненный цикл заказа, идемпотентные
переходы, compare-and-set через ``OrderStore`` и чистая матрица возвратов
§4.3. Никаких DDL, Telegram API, handlers и UI здесь нет.

FSM:
    draft -> quoted -> awaiting_payment -> paid -> executing
          -> delivered | failed | refunded | cancelled

Раздельные факты (не один флаг ``success``):
  * ``status`` — стадия заказа/исполнения;
  * ``financial_state`` — денежный факт (Stars, zero-price, admin bypass,
    возврат);
  * ``payment`` — только подтверждённый backend ``successful_payment``;
  * ``refund`` — отдельная запись возврата;
  * ``execution_ref`` / ``failure_reason`` — результат исполнения.

Идемпотентность:
  * каждый переход принимает ``idempotency_key`` и сохраняет его в заказе;
  * повтор с тем же ключом возвращает уже применённый результат;
  * повтор с тем же ключом и другим target — ``IdempotencyConflict``;
  * ``mark_paid`` дополнительно идемпотентен по ``charge_id``; другой charge
    для уже оплаченного заказа — ``DuplicatePaymentError`` без второго
    эффекта.

Долговременный store и обработчики подключаются на интеграции; здесь есть
``OrderStore`` Protocol и эталонный ``InMemoryOrderStore`` для тестов.
"""
from __future__ import annotations

import copy
import logging
import threading
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Mapping, Sequence

from services.shop_catalog import (
    AuthorizationSource,
    OfferContext,
    ProductKey,
    ProductScope,
    Quote,
    ScopeMismatch,
    ShopCatalog,
    XTR_CURRENCY,
)

logger = logging.getLogger(__name__)


class OrderError(Exception):
    """Базовая ошибка заказов."""


class OrderNotFound(OrderError):
    def __init__(self, order_id: str):
        super().__init__(f"order not found: {order_id}")
        self.order_id = order_id


class OrderExists(OrderError):
    def __init__(self, order_id: str):
        super().__init__(f"order already exists: {order_id}")
        self.order_id = order_id


class InvalidOrderData(OrderError):
    pass


class OrderVersionConflict(OrderError):
    def __init__(self, order_id: str, expected: int, actual: int):
        super().__init__(
            f"order {order_id} version conflict: expected {expected}, actual {actual}")
        self.order_id = order_id
        self.expected = expected
        self.actual = actual


class IllegalTransition(OrderError):
    def __init__(self, order_id: str, source: "OrderStatus", target: "OrderStatus"):
        super().__init__(f"illegal order transition {source.value} -> {target.value}")
        self.order_id = order_id
        self.source = source
        self.target = target


class IdempotencyConflict(OrderError):
    def __init__(self, order_id: str, key: str):
        super().__init__(f"idempotency key {key!r} reused with another effect")
        self.order_id = order_id
        self.key = key


class PaymentStateError(OrderError):
    def __init__(self, order_id: str, reason: str):
        super().__init__(f"order {order_id} is not payable: {reason}")
        self.order_id = order_id
        self.reason = reason


class PaymentAfterExpiry(PaymentStateError):
    pass


class DuplicatePaymentError(PaymentStateError):
    def __init__(self, order_id: str, existing_charge_id: str,
                 new_charge_id: str):
        super().__init__(order_id, "duplicate_payment")
        self.existing_charge_id = existing_charge_id
        self.new_charge_id = new_charge_id


class RefundRequiredError(OrderError):
    def __init__(self, order_id: str):
        super().__init__(f"order {order_id} has a payment fact; use refund flow")
        self.order_id = order_id


class RefundNotAllowed(OrderError):
    def __init__(self, order_id: str, reason: str):
        super().__init__(f"refund not allowed for {order_id}: {reason}")
        self.order_id = order_id
        self.reason = reason


class OrderStatus(str, Enum):
    DRAFT = "draft"
    QUOTED = "quoted"
    AWAITING_PAYMENT = "awaiting_payment"
    # §4.1.4: цена 0 / admin-bypass авторизуются явно, но это НЕ оплата.
    # Отдельное состояние не даёт учитывать бесплатный запуск в выручке и
    # возвратах; его отмена/неудача — cancelled, а не refunded.
    AUTHORIZED_UNPAID = "authorized_unpaid"
    PAID = "paid"
    EXECUTING = "executing"
    DELIVERED = "delivered"
    FAILED = "failed"
    REFUNDED = "refunded"
    CANCELLED = "cancelled"


TERMINAL_STATUSES = frozenset({
    OrderStatus.DELIVERED,
    OrderStatus.REFUNDED,
    OrderStatus.CANCELLED,
})

# Разрешённые переходы. Смена quoted -> quoted и awaiting_payment -> quoted —
# это новая ревизия предложения до оплаты; старый invoice payload после
# повторной заморозки недействителен (nonce меняется).
ALLOWED_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.DRAFT: frozenset({OrderStatus.QUOTED, OrderStatus.CANCELLED}),
    OrderStatus.QUOTED: frozenset({OrderStatus.QUOTED,
                                   OrderStatus.AWAITING_PAYMENT,
                                   OrderStatus.CANCELLED}),
    OrderStatus.AWAITING_PAYMENT: frozenset({OrderStatus.PAID,
                                             OrderStatus.AUTHORIZED_UNPAID,
                                             OrderStatus.QUOTED,
                                             OrderStatus.CANCELLED}),
    OrderStatus.AUTHORIZED_UNPAID: frozenset({OrderStatus.EXECUTING,
                                              OrderStatus.CANCELLED}),
    OrderStatus.PAID: frozenset({OrderStatus.EXECUTING, OrderStatus.REFUNDED}),
    OrderStatus.EXECUTING: frozenset({OrderStatus.DELIVERED,
                                      OrderStatus.FAILED,
                                      OrderStatus.REFUNDED,
                                      OrderStatus.CANCELLED}),
    OrderStatus.FAILED: frozenset({OrderStatus.REFUNDED,
                                   OrderStatus.CANCELLED}),
    OrderStatus.DELIVERED: frozenset({OrderStatus.REFUNDED}),
    OrderStatus.REFUNDED: frozenset(),
    OrderStatus.CANCELLED: frozenset(),
}


class FinancialState(str, Enum):
    NONE = "none"
    AWAITING_PAYMENT = "awaiting_payment"
    STARS_PAID = "stars_paid"
    ZERO_PRICE = "zero_price"
    ADMIN_BYPASS = "admin_bypass"
    REFUND_PENDING = "refund_pending"
    REFUNDED = "refunded"
    REFUND_ATTENTION = "refund_attention"


@dataclass(frozen=True)
class PaymentRecord:
    """Подтверждённый backend-факт оплаты (не client invoiceClosed)."""

    charge_id: str
    amount_xtr: int
    currency: str
    payer_user_id: int
    payload_nonce: str
    paid_at: datetime
    provider_charge_id: str | None = None


@dataclass(frozen=True)
class RefundRecord:
    refund_id: str
    amount_xtr: int
    reason_code: str
    status: str  # pending | confirmed | attention
    created_at: datetime
    confirmed_at: datetime | None = None


@dataclass(frozen=True)
class IdempotencyRecord:
    target_status: OrderStatus
    result_version: int
    applied_at: datetime


@dataclass(frozen=True)
class OrderEvent:
    from_status: OrderStatus
    to_status: OrderStatus
    at: datetime
    reason: str | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True)
class Order:
    order_id: str
    product_key: ProductKey
    buyer_user_id: int
    chat_id: int | None
    origin_chat_id: int | None
    status: OrderStatus
    quote: Quote | None
    draft_revision: int
    created_at: datetime
    updated_at: datetime
    version: int
    financial_state: FinancialState
    reservation_until: datetime | None = None
    payment: PaymentRecord | None = None
    authorization_ref: str | None = None
    execution_ref: str | None = None
    failure_reason: str | None = None
    #: Durable Telegram invoice URL (createInvoiceLink). Its presence proves
    #: the same order has a reopenable invoice; it is not a delivery marker.
    invoice_link: str | None = None
    refund: RefundRecord | None = None
    idempotency_log: Mapping[str, IdempotencyRecord] = field(default_factory=dict)
    history: tuple[OrderEvent, ...] = ()

    @property
    def payment_charge_id(self) -> str | None:
        return self.payment.charge_id if self.payment else None

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES

    @property
    def has_payment_fact(self) -> bool:
        return self.payment is not None

    @property
    def is_free_authorization(self) -> bool:
        """Заказ авторизован ценой 0 / admin-bypass, а не оплатой."""
        return bool(self.quote is not None and self.quote.authorization_source in (
            AuthorizationSource.ZERO_PRICE, AuthorizationSource.ADMIN_BYPASS))


FREE_CANCELLED_TEXT = "Отменено"

#: Пользователь досрочно остановил уже доставленную активную сессию
#: (личность/поручение). Статус остаётся ``delivered``: услуга была
#: исполнена, финансовый факт и возврат не меняются; маркер лишь закрывает
#: активное окно и показывает «Отменено» в пользовательских поверхностях.
ACTIVE_SESSION_CANCELLED_REASON = "buyer_cancelled_active_session"

#: Durable same-status marker written after the provider accepted an invoice.
INVOICE_SENT_KEY_PREFIX = "shop-invoice-sent:"
INVOICE_READY_KEY_PREFIX = "shop-invoice-ready:"


def invoice_ready_key(order_id: str) -> str:
    return f"{INVOICE_READY_KEY_PREFIX}{order_id}"


def invoice_issued(order) -> bool:
    """True when the same order has a payable invoice (sent or stored link)."""
    if getattr(order, "invoice_link", None):
        return True
    log = getattr(order, "idempotency_log", None)
    return bool(log and invoice_ready_key(str(order.order_id)) in log)


def invoice_sent_key(order_id: str) -> str:
    return f"{INVOICE_SENT_KEY_PREFIX}{order_id}"


def invoice_sent(order) -> bool:
    """True only when this order has the durable invoice-accepted marker."""
    log = getattr(order, "idempotency_log", None)
    return bool(log and invoice_sent_key(str(order.order_id)) in log)


def active_session_cancelled(order: Order) -> bool:
    """Доставленный заказ, активная сессия которого остановлена покупателем."""
    return (order.status is OrderStatus.DELIVERED
            and str(order.failure_reason or "")
            == ACTIVE_SESSION_CANCELLED_REASON)


def order_outcome_text(order: Order) -> str:
    """Человеческая формулировка исхода без смешения оплаты и возврата.

    Бесплатный/admin-запуск никогда не говорит «Возвращено N ★»: для него
    существует только «Бесплатный запуск отменён». Возврат в Stars
    показывается только при реальном подтверждённом платеже.
    """
    if order.status is OrderStatus.CANCELLED and order.is_free_authorization:
        return FREE_CANCELLED_TEXT
    if active_session_cancelled(order):
        return "Отменено"
    if order.status is OrderStatus.REFUNDED:
        amount = order.refund.amount_xtr if order.refund else 0
        if amount > 0:
            return f"Возвращено {amount} ★"
        return "Возврат не требуется"
    if order.status is OrderStatus.AUTHORIZED_UNPAID:
        return "Запущено"
    if order.status is OrderStatus.DELIVERED:
        return "Заказ выполнен"
    if order.status is OrderStatus.EXECUTING:
        return "Заказ выполняется"
    if order.status is OrderStatus.PAID:
        return "Оплачено, запуск готовится"
    if order.status is OrderStatus.FAILED:
        return "Не выполнено"
    if order.status is OrderStatus.AWAITING_PAYMENT:
        return "Ожидает оплаты"
    if order.status is OrderStatus.QUOTED:
        return "Ожидает подтверждения"
    if order.status is OrderStatus.DRAFT:
        return "Черновик"
    if order.status is OrderStatus.CANCELLED:
        return "Отменено"
    return order.status.value


class OrderStore:
    """Минимальный атомарный интерфейс хранения заказов.

    ``transition`` обязан заменить заказ только если сохранённая версия равна
    ``expected_version``; иначе — ``OrderVersionConflict``. Durable-реализация
    (SQL compare-and-set) подключается на интеграции.
    """

    def create(self, order: Order) -> Order:
        raise NotImplementedError

    def get(self, order_id: str) -> Order | None:
        raise NotImplementedError

    def transition(self, order_id: str, *, expected_version: int,
                   new_order: Order) -> Order:
        raise NotImplementedError

    def list_by_user(self, buyer_user_id: int, *,
                     product_key: ProductKey | None = None,
                     statuses: Sequence[OrderStatus] | None = None) -> list[Order]:
        raise NotImplementedError

    def list_all(self, *, limit: int | None = None) -> list[Order]:
        """Admin journal: every order, newest first.

        Read-only; the admin payment surface must never infer the existence of
        other buyers' orders from a client-supplied filter, and a store that
        cannot list cannot be mistaken for "no orders".
        """
        raise NotImplementedError


class InMemoryOrderStore(OrderStore):
    """Эталонный in-memory store для тестов/dev; НЕ durable production store."""

    def __init__(self):
        self._orders: dict[str, Order] = {}
        self._lock = threading.Lock()

    def create(self, order: Order) -> Order:
        with self._lock:
            if order.order_id in self._orders:
                raise OrderExists(order.order_id)
            self._orders[order.order_id] = copy.deepcopy(order)
            return copy.deepcopy(order)

    def get(self, order_id: str) -> Order | None:
        with self._lock:
            stored = self._orders.get(order_id)
            return None if stored is None else copy.deepcopy(stored)

    def transition(self, order_id: str, *, expected_version: int,
                   new_order: Order) -> Order:
        with self._lock:
            stored = self._orders.get(order_id)
            if stored is None:
                raise OrderNotFound(order_id)
            if stored.version != expected_version:
                raise OrderVersionConflict(order_id, expected_version, stored.version)
            if new_order.order_id != order_id:
                raise InvalidOrderData("transition changed order_id")
            if new_order.version != expected_version + 1:
                raise InvalidOrderData("transition version must increment by one")
            self._orders[order_id] = copy.deepcopy(new_order)
            return copy.deepcopy(new_order)

    def list_by_user(self, buyer_user_id: int, *,
                     product_key: ProductKey | None = None,
                     statuses: Sequence[OrderStatus] | None = None) -> list[Order]:
        with self._lock:
            result = []
            for stored in self._orders.values():
                if stored.buyer_user_id != buyer_user_id:
                    continue
                if product_key is not None and stored.product_key is not product_key:
                    continue
                if statuses is not None and stored.status not in statuses:
                    continue
                result.append(copy.deepcopy(stored))
            result.sort(key=lambda o: (o.created_at, o.order_id))
            return result

    def list_all(self, *, limit: int | None = None) -> list[Order]:
        with self._lock:
            result = [copy.deepcopy(stored)
                      for stored in self._orders.values()]
        result.sort(key=lambda o: (o.created_at, o.order_id), reverse=True)
        if limit is not None:
            result = result[:max(0, int(limit))]
        return result


# ---------------------------------------------------------------------------
# §4.3 — чистая матрица возвратов
# ---------------------------------------------------------------------------


class RefundScenario(str, Enum):
    CHECKOUT_CLOSED_UNPAID = "checkout_closed_unpaid"
    FREE_OR_ADMIN_FAILED = "free_or_admin_failed"
    ACTIVATION_FAILED = "activation_failed"
    BUYER_CANCELLED_BEFORE_EXECUTION = "buyer_cancelled_before_execution"
    MODERATION_VOTE_NOT_PASSED = "moderation_vote_not_passed"
    MODERATION_TARGET_UNAVAILABLE = "moderation_target_unavailable"
    LATE_PAYMENT_AFTER_EXPIRY = "late_payment_after_expiry"
    SYSTEM_DELIVERY_FAILURE = "system_delivery_failure"
    BUYER_VOLUNTARY_CANCEL = "buyer_voluntary_cancel"
    COLLECTIVE_VOTE_LOST = "collective_vote_lost"
    SANCTION_COMPLETED = "sanction_completed"
    DUPLICATE_OR_REPLAY = "duplicate_or_replay"
    ADMIN_EMERGENCY_STOP = "admin_emergency_stop"
    CREDIT_PACK_PARTIAL_USE = "credit_pack_partial_use"
    # Adaptive voting v60 (§14): proposal validity elapsed before execution.
    PROPOSAL_EXPIRED = "proposal_expired"
    # Planned rollback drain of an unfinished v60 poll.
    ROLLBACK_DRAIN = "rollback_drain"


class RefundKind(str, Enum):
    FULL = "full"
    PARTIAL = "partial"
    NONE = "none"


class ExecutionAction(str, Enum):
    STOP = "stop"
    COMPENSATE = "compensate"
    KEEP = "keep"
    NONE = "none"


class RefundReason(str, Enum):
    CHECKOUT_CLOSED_UNPAID = "checkout_closed_unpaid"
    NO_CHARGE = "no_charge"
    SERVICE_NOT_DELIVERED = "service_not_delivered"
    BUYER_CANCELLED_BEFORE_EXECUTION = "buyer_cancelled_before_execution"
    MODERATION_VOTE_NOT_PASSED = "moderation_vote_not_passed"
    TARGET_UNAVAILABLE = "target_unavailable"
    LATE_PAYMENT_NO_SLOT = "late_payment_no_slot"
    SYSTEM_FAILURE_CONTRACT_UNMET = "system_failure_contract_unmet"
    VOLUNTARY_CANCEL_AFTER_START = "voluntary_cancel_after_start"
    VOTE_LOST_NO_REFUND = "vote_lost_no_refund"
    DELIVERED_FINAL = "delivered_final"
    REPLAY_ALREADY_HANDLED = "replay_already_handled"
    ADMIN_STOP_MANUAL_REVIEW = "admin_stop_manual_review"
    PARTIAL_CREDITS_REVOKED = "partial_credits_revoked"
    PARTIAL_AMOUNT_UNKNOWN = "partial_amount_unknown"
    DUPLICATE_CHARGE_REFUND = "duplicate_charge_refund"
    UNSOLICITED_PAYMENT_REFUND = "unsolicited_payment_refund"
    # Adaptive voting v60 (§14/§5.3): additive reasons.
    PROPOSAL_EXPIRED = "proposal_expired"
    ROLLBACK_DRAIN = "rollback_drain"
    ALREADY_RESTRICTED = "already_restricted"
    ACTION_CONFLICT = "action_conflict"


@dataclass(frozen=True)
class RefundDecision:
    scenario: RefundScenario
    kind: RefundKind
    reason: RefundReason
    amount_xtr: int
    requires_stars_refund: bool
    requires_ledger_reversal: bool
    execution_action: ExecutionAction
    manual_review: bool = False
    note: str | None = None

    @property
    def should_call_refund_api(self) -> bool:
        return self.requires_stars_refund and self.amount_xtr > 0

    @property
    def is_terminal_financial_decision(self) -> bool:
        return not self.manual_review


_FULL_SCENARIOS = {
    RefundScenario.ACTIVATION_FAILED: (
        RefundReason.SERVICE_NOT_DELIVERED, ExecutionAction.STOP),
    RefundScenario.BUYER_CANCELLED_BEFORE_EXECUTION: (
        RefundReason.BUYER_CANCELLED_BEFORE_EXECUTION, ExecutionAction.STOP),
    RefundScenario.MODERATION_VOTE_NOT_PASSED: (
        RefundReason.MODERATION_VOTE_NOT_PASSED, ExecutionAction.STOP),
    RefundScenario.MODERATION_TARGET_UNAVAILABLE: (
        RefundReason.TARGET_UNAVAILABLE, ExecutionAction.STOP),
    RefundScenario.LATE_PAYMENT_AFTER_EXPIRY: (
        RefundReason.LATE_PAYMENT_NO_SLOT, ExecutionAction.STOP),
    RefundScenario.SYSTEM_DELIVERY_FAILURE: (
        RefundReason.SYSTEM_FAILURE_CONTRACT_UNMET, ExecutionAction.COMPENSATE),
    # Adaptive voting v60: the proposal expired before execution or was
    # drained by a planned rollback.  The service was not delivered.
    RefundScenario.PROPOSAL_EXPIRED: (
        RefundReason.PROPOSAL_EXPIRED, ExecutionAction.STOP),
    RefundScenario.ROLLBACK_DRAIN: (
        RefundReason.ROLLBACK_DRAIN, ExecutionAction.STOP),
}

_NONE_SCENARIOS = {
    RefundScenario.CHECKOUT_CLOSED_UNPAID: (
        RefundReason.CHECKOUT_CLOSED_UNPAID, ExecutionAction.NONE),
    RefundScenario.FREE_OR_ADMIN_FAILED: (
        RefundReason.NO_CHARGE, ExecutionAction.STOP),
    RefundScenario.BUYER_VOLUNTARY_CANCEL: (
        RefundReason.VOLUNTARY_CANCEL_AFTER_START, ExecutionAction.STOP),
    RefundScenario.COLLECTIVE_VOTE_LOST: (
        RefundReason.VOTE_LOST_NO_REFUND, ExecutionAction.KEEP),
    RefundScenario.SANCTION_COMPLETED: (
        RefundReason.DELIVERED_FINAL, ExecutionAction.NONE),
    RefundScenario.DUPLICATE_OR_REPLAY: (
        RefundReason.REPLAY_ALREADY_HANDLED, ExecutionAction.NONE),
}


def decide_refund(scenario: RefundScenario, order: Order, *,
                  payment_amount_xtr: int | None = None,
                  credit_amount_xtr: int | None = None,
                  now: datetime | None = None,
                  reason_override: RefundReason | None = None
                  ) -> RefundDecision:
    """Чистое решение §4.3; не вызывает refund API и не меняет заказ.

    ``payment_amount_xtr`` позволяет оценить поздний/дублированный платёж,
    который ещё не привязан к ``order.payment``. ``credit_amount_xtr`` задаёт
    стоимость неизрасходованных кредитов для ledger-товаров; для обычных
    XTR-товаров частичный Stars-возврат не изобретается.
    """
    del now  # решение детерминировано и не зависит от часов
    if not isinstance(scenario, RefundScenario):
        scenario = RefundScenario(scenario)

    if payment_amount_xtr is not None:
        amount = payment_amount_xtr
    elif order.payment is not None:
        amount = order.payment.amount_xtr
    else:
        amount = 0
    if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
        raise InvalidOrderData("payment amount must be a non-negative integer")

    if scenario is RefundScenario.CREDIT_PACK_PARTIAL_USE:
        if credit_amount_xtr is None:
            return RefundDecision(
                scenario=scenario,
                kind=RefundKind.NONE,
                reason=RefundReason.PARTIAL_AMOUNT_UNKNOWN,
                amount_xtr=0,
                requires_stars_refund=False,
                requires_ledger_reversal=False,
                execution_action=ExecutionAction.STOP,
                manual_review=True,
                note="partial credits require a computed unused balance",
            )
        credit = max(0, min(int(credit_amount_xtr), amount))
        return RefundDecision(
            scenario=scenario,
            kind=RefundKind.PARTIAL,
            reason=RefundReason.PARTIAL_CREDITS_REVOKED,
            amount_xtr=credit,
            requires_stars_refund=False,
            requires_ledger_reversal=True,
            execution_action=ExecutionAction.STOP,
            note="revoke only unused credits; no partial Stars refund",
        )

    if scenario is RefundScenario.ADMIN_EMERGENCY_STOP:
        return RefundDecision(
            scenario=scenario,
            kind=RefundKind.NONE,
            reason=RefundReason.ADMIN_STOP_MANUAL_REVIEW,
            amount_xtr=0,
            requires_stars_refund=False,
            requires_ledger_reversal=False,
            execution_action=ExecutionAction.STOP,
            manual_review=True,
            note="administrative stop: authorized manual refund path only",
        )

    if scenario in _FULL_SCENARIOS:
        reason, action = _FULL_SCENARIOS[scenario]
        if reason_override is not None:
            reason = reason_override
        if amount <= 0:
            return RefundDecision(
                scenario=scenario,
                kind=RefundKind.NONE,
                reason=RefundReason.NO_CHARGE,
                amount_xtr=0,
                requires_stars_refund=False,
                requires_ledger_reversal=False,
                execution_action=action,
                note="no confirmed Stars charge to refund",
            )
        return RefundDecision(
            scenario=scenario,
            kind=RefundKind.FULL,
            reason=reason,
            amount_xtr=amount,
            requires_stars_refund=True,
            requires_ledger_reversal=True,
            execution_action=action,
        )

    reason, action = _NONE_SCENARIOS[scenario]
    return RefundDecision(
        scenario=scenario,
        kind=RefundKind.NONE,
        reason=reason,
        amount_xtr=0,
        requires_stars_refund=False,
        requires_ledger_reversal=False,
        execution_action=action,
    )


# ---------------------------------------------------------------------------
# Order service
# ---------------------------------------------------------------------------


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _require_str(value: str | None, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidOrderData(f"{field_name} must be a non-empty string")
    return value


class OrderService:
    def __init__(self, store: OrderStore, catalog: ShopCatalog, *,
                 reservation_ttl: timedelta = timedelta(minutes=15),
                 now_fn=None):
        self.store = store
        self.catalog = catalog
        self.reservation_ttl = reservation_ttl
        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))

    # --- helpers --------------------------------------------------------
    def _now(self, now: datetime | None) -> datetime:
        return _as_utc(now) if now is not None else _as_utc(self._now_fn())

    def _get(self, order_id: str) -> Order:
        order = self.store.get(order_id)
        if order is None:
            raise OrderNotFound(order_id)
        return order

    def _replayed(self, order: Order, *, key: str | None,
                  target: OrderStatus) -> Order | None:
        if not key:
            return None
        record = order.idempotency_log.get(key)
        if record is None:
            return None
        if record.target_status is not target:
            raise IdempotencyConflict(order.order_id, key)
        return order

    @staticmethod
    def _check_expected(order: Order, expected_version: int | None) -> None:
        if expected_version is not None and order.version != expected_version:
            raise OrderVersionConflict(order.order_id, expected_version,
                                       order.version)

    def _release_pricing_reservation(self, order_id: str) -> None:
        """A cancelled/expired order can never apply the term it reserved."""
        release = getattr(self.store, "release_moderation_reservation", None)
        if not callable(release):
            return
        try:
            release(str(order_id))
        except Exception:      # noqa: BLE001 — the durable transition is primary
            logger.warning("[shop-orders] reservation release failed | "
                           "order=%s", order_id, exc_info=True)

    def _commit(self, order: Order, target: OrderStatus, *, expected_version: int,
                idempotency_key: str | None, reason: str | None,
                now: datetime, changes: Mapping[str, object]) -> Order:
        replayed = self._replayed(order, key=idempotency_key, target=target)
        if replayed is not None:
            return replayed
        if order.version != expected_version:
            raise OrderVersionConflict(order.order_id, expected_version, order.version)
        if target is not order.status and target not in ALLOWED_TRANSITIONS[order.status]:
            raise IllegalTransition(order.order_id, order.status, target)

        new_version = order.version + 1
        log = dict(order.idempotency_log)
        if idempotency_key:
            log[idempotency_key] = IdempotencyRecord(
                target_status=target,
                result_version=new_version,
                applied_at=now,
            )
        event = OrderEvent(
            from_status=order.status,
            to_status=target,
            at=now,
            reason=reason,
            idempotency_key=idempotency_key,
        )
        new_order = replace(
            order,
            status=target,
            version=new_version,
            updated_at=now,
            idempotency_log=log,
            history=order.history + (event,),
            **dict(changes),
        )
        try:
            return self.store.transition(
                order.order_id, expected_version=expected_version,
                new_order=new_order)
        except OrderVersionConflict:
            current = self.store.get(order.order_id)
            if current is not None and idempotency_key:
                replayed = self._replayed(current, key=idempotency_key, target=target)
                if replayed is not None:
                    return replayed
            raise

    # --- creation -------------------------------------------------------
    def create_draft(self, *, buyer_user_id: int,
                     product_key: ProductKey | str,
                     chat_id: int | None = None,
                     order_id: str | None = None,
                     now: datetime | None = None) -> Order:
        if isinstance(buyer_user_id, bool) or not isinstance(buyer_user_id, int):
            raise InvalidOrderData("buyer_user_id must be an integer")
        if chat_id is not None and (isinstance(chat_id, bool)
                                    or not isinstance(chat_id, int)):
            raise InvalidOrderData("chat_id must be an integer or None")
        spec = self.catalog.get_spec(product_key)
        if spec.scope is ProductScope.CHAT and chat_id is None:
            raise InvalidOrderData("chat scope requires chat_id")
        moment = self._now(now)
        order = Order(
            order_id=order_id or uuid.uuid4().hex,
            product_key=spec.key,
            buyer_user_id=buyer_user_id,
            chat_id=chat_id if spec.scope is ProductScope.CHAT else None,
            origin_chat_id=chat_id,
            status=OrderStatus.DRAFT,
            quote=None,
            draft_revision=0,
            created_at=moment,
            updated_at=moment,
            version=0,
            financial_state=FinancialState.NONE,
            history=(OrderEvent(from_status=OrderStatus.DRAFT,
                                to_status=OrderStatus.DRAFT, at=moment,
                                reason="created"),),
        )
        return self.store.create(order)

    # --- quoting --------------------------------------------------------
    def freeze_quote(self, order_id: str, *, context: OfferContext,
                     expected_version: int,
                     idempotency_key: str,
                     duration_seconds: int | None = None,
                     tier_id: str | None = None,
                     directives: Sequence = (),
                     indefinite: bool = False,
                     catalog: ShopCatalog | None = None,
                     now: datetime | None = None) -> Order:
        order = self._get(order_id)
        replayed = self._replayed(order, key=idempotency_key,
                                  target=OrderStatus.QUOTED)
        if replayed is not None:
            return replayed
        self._check_expected(order, expected_version)
        if order.status not in (OrderStatus.DRAFT, OrderStatus.QUOTED,
                                OrderStatus.AWAITING_PAYMENT):
            raise IllegalTransition(order_id, order.status, OrderStatus.QUOTED)
        active_catalog = catalog or self.catalog
        spec = active_catalog.get_spec(order.product_key)
        if spec.scope is ProductScope.CHAT:
            if context.chat_id is None or context.chat_id != order.chat_id:
                raise ScopeMismatch(order.product_key.value, str(order.chat_id),
                                    str(context.chat_id))
        moment = self._now(now)
        quote = active_catalog.build_quote(
            order.product_key,
            context,
            buyer_user_id=order.buyer_user_id,
            duration_seconds=duration_seconds,
            tier_id=tier_id,
            directives=directives,
            revision=order.draft_revision + 1,
            quote_id=order.order_id,
            now=moment,
            indefinite=bool(indefinite),
        )
        target = OrderStatus.QUOTED
        changes = {
            "quote": quote,
            "draft_revision": quote.revision,
            "reservation_until": None,
            "financial_state": FinancialState.NONE,
            "failure_reason": None,
            "authorization_ref": None,
        }
        return self._commit(order, target, expected_version=expected_version,
                            idempotency_key=idempotency_key, reason="quote_frozen",
                            now=moment, changes=changes)

    # --- checkout -------------------------------------------------------
    def begin_checkout(self, order_id: str, *, expected_version: int,
                       idempotency_key: str, now: datetime | None = None,
                       reservation_ttl: timedelta | None = None) -> Order:
        order = self._get(order_id)
        replayed = self._replayed(order, key=idempotency_key,
                                  target=OrderStatus.AWAITING_PAYMENT)
        if replayed is not None:
            return replayed
        self._check_expected(order, expected_version)
        if order.status is not OrderStatus.QUOTED or order.quote is None:
            raise PaymentStateError(order_id, "quote_required")
        moment = self._now(now)
        ttl = reservation_ttl or self.reservation_ttl
        # A zero-price/admin-bypass checkout has no Stars payment reservation
        # to hold: the free path goes straight to authorization without an
        # invoice, reserve or charge.
        free_checkout = bool(order.quote is not None
                             and not order.quote.requires_stars)
        return self._commit(
            order, OrderStatus.AWAITING_PAYMENT,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reason="checkout_started",
            now=moment,
            changes={
                "reservation_until": None if free_checkout else moment + ttl,
                "financial_state": FinancialState.AWAITING_PAYMENT,
            },
        )

    def record_invoice_sent(self, order_id: str, *, expected_version: int,
                            idempotency_key: str,
                            now: datetime | None = None) -> Order:
        """Durably mark that the provider accepted the invoice for this order.

        Same-status transition: no financial/state change, only an
        idempotency-log fact (and history event) that lets recovery distinguish
        "checkout started, invoice was sent" from "interrupted before send".
        Repeating the exact key replays the marker without a second event.
        """
        order = self._get(order_id)
        replayed = self._replayed(order, key=idempotency_key,
                                  target=order.status)
        if replayed is not None:
            return replayed
        return self._commit(
            order, order.status,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reason="invoice_sent",
            now=self._now(now),
            changes={},
        )

    def record_invoice_ready(self, order_id: str, *, expected_version: int,
                             idempotency_key: str, invoice_link: str,
                             now: datetime | None = None) -> Order:
        """Persist the invoice URL of this order without marking it delivered.

        A URL returned to an HTTP caller is reopenable through the buyer's
        order API; delivery is a separate fact (``invoice_sent`` or buyer open).
        """
        order = self._get(order_id)
        replayed = self._replayed(order, key=idempotency_key,
                                  target=order.status)
        if replayed is not None:
            return replayed
        return self._commit(
            order, order.status,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reason="invoice_ready",
            now=self._now(now),
            changes={"invoice_link": str(invoice_link)},
        )

    def expire_if_due(self, order_id: str, *, now: datetime | None = None,
                      idempotency_key: str | None = None) -> Order:
        order = self._get(order_id)
        if order.status is not OrderStatus.AWAITING_PAYMENT:
            if order.status is OrderStatus.CANCELLED:
                self._release_pricing_reservation(order.order_id)
            return order
        moment = self._now(now)
        deadline = order.reservation_until
        if deadline is None:
            free_checkout = bool(
                order.quote is not None and not order.quote.requires_stars
                and order.financial_state is FinancialState.AWAITING_PAYMENT)
            if not free_checkout:
                return order
            deadline = order.updated_at + self.reservation_ttl
        if moment < deadline:
            return order
        key = idempotency_key or (
            f"expire:{order.order_id}:{deadline.isoformat()}")
        expired = self._commit(
            order, OrderStatus.CANCELLED,
            expected_version=order.version,
            idempotency_key=key,
            reason="reservation_expired",
            now=moment,
            changes={
                "financial_state": FinancialState.NONE,
                "failure_reason": "reservation_expired",
            },
        )
        self._release_pricing_reservation(expired.order_id)
        return expired

    # --- payment facts --------------------------------------------------
    def mark_paid(self, order_id: str, payment: PaymentRecord, *,
                  expected_version: int | None = None,
                  idempotency_key: str | None = None,
                  now: datetime | None = None) -> Order:
        order = self._get(order_id)
        self._validate_payment(order, payment)
        if order.payment is not None:
            if order.payment.charge_id == payment.charge_id:
                return order
            raise DuplicatePaymentError(order_id, order.payment.charge_id,
                                        payment.charge_id)
        if order.status is OrderStatus.CANCELLED:
            raise PaymentAfterExpiry(order_id, "reservation_expired_or_cancelled")
        if order.status is not OrderStatus.AWAITING_PAYMENT:
            raise PaymentAfterExpiry(order_id, f"status_{order.status.value}")
        moment = self._now(now or payment.paid_at)
        # §2.2/§4.1.5: даже пока заказ формально ещё awaiting_payment, платёж
        # после истечения резерва не активирует заказ. Финансовый факт и
        # полный возврат остаются штатному verify_successful_payment.
        if order.reservation_until is not None and moment >= order.reservation_until:
            raise PaymentAfterExpiry(order_id, "reservation_expired")
        key = idempotency_key or f"payment:{payment.charge_id}"
        return self._commit(
            order, OrderStatus.PAID,
            expected_version=order.version if expected_version is None
            else expected_version,
            idempotency_key=key,
            reason="stars_payment_confirmed",
            now=moment,
            changes={
                "payment": payment,
                "financial_state": FinancialState.STARS_PAID,
                "reservation_until": None,
                "failure_reason": None,
            },
        )

    def authorize_free(self, order_id: str, *, expected_version: int,
                       idempotency_key: str, now: datetime | None = None) -> Order:
        """Zero-price/admin bypass: авторизация без invoice, charge и «оплаты».

        Заказ переходит в ``authorized_unpaid``: он исполняется как обычный,
        но не учитывается в выручке и не получает Stars-возврат. Отмена —
        ``cancelled`` с человеческой формулировкой «Бесплатный запуск отменён».
        """
        order = self._get(order_id)
        key = idempotency_key
        replayed = self._replayed(order, key=key,
                                  target=OrderStatus.AUTHORIZED_UNPAID)
        if replayed is not None:
            return replayed
        self._check_expected(order, expected_version)
        if order.status is not OrderStatus.AWAITING_PAYMENT or order.quote is None:
            raise PaymentStateError(order_id, "checkout_required")
        quote = order.quote
        if quote.actual_price_xtr != 0 or quote.authorization_source not in (
                AuthorizationSource.ZERO_PRICE, AuthorizationSource.ADMIN_BYPASS):
            raise PaymentStateError(order_id, "not_a_free_authorization")
        moment = self._now(now)
        financial = (FinancialState.ADMIN_BYPASS
                     if quote.authorization_source is AuthorizationSource.ADMIN_BYPASS
                     else FinancialState.ZERO_PRICE)
        return self._commit(
            order, OrderStatus.AUTHORIZED_UNPAID,
            expected_version=expected_version,
            idempotency_key=key,
            reason=f"free_authorization:{quote.authorization_source.value}",
            now=moment,
            changes={
                "payment": None,
                "financial_state": financial,
                "authorization_ref": f"{quote.authorization_source.value}:{quote.nonce}",
                "reservation_until": None,
                "failure_reason": None,
            },
        )

    def _validate_payment(self, order: Order, payment: PaymentRecord) -> None:
        if not isinstance(payment, PaymentRecord):
            raise InvalidOrderData("payment must be a PaymentRecord")
        _require_str(payment.charge_id, "charge_id")
        if isinstance(payment.amount_xtr, bool) or not isinstance(
                payment.amount_xtr, int) or payment.amount_xtr < 0:
            raise InvalidOrderData("payment amount must be a non-negative integer")
        if not isinstance(payment.paid_at, datetime):
            raise InvalidOrderData("payment.paid_at must be a datetime")
        if payment.currency != XTR_CURRENCY:
            raise PaymentStateError(order.order_id, "currency_mismatch")
        if payment.payer_user_id != order.buyer_user_id:
            raise PaymentStateError(order.order_id, "payer_mismatch")
        if order.quote is None:
            raise PaymentStateError(order.order_id, "quote_missing")
        if payment.amount_xtr != order.quote.actual_price_xtr:
            raise PaymentStateError(order.order_id, "amount_mismatch")
        if order.quote.actual_price_xtr <= 0:
            raise PaymentStateError(order.order_id, "zero_price_has_no_charge")
        if payment.payload_nonce != order.quote.nonce:
            raise PaymentStateError(order.order_id, "payload_nonce_mismatch")

    # --- execution ------------------------------------------------------
    def start_execution(self, order_id: str, *, expected_version: int,
                        idempotency_key: str,
                        now: datetime | None = None) -> Order:
        order = self._get(order_id)
        replayed = self._replayed(order, key=idempotency_key,
                                  target=OrderStatus.EXECUTING)
        if replayed is not None:
            return replayed
        self._check_expected(order, expected_version)
        if order.status not in (OrderStatus.PAID,
                                OrderStatus.AUTHORIZED_UNPAID):
            raise IllegalTransition(order_id, order.status, OrderStatus.EXECUTING)
        if order.financial_state not in (FinancialState.STARS_PAID,
                                         FinancialState.ZERO_PRICE,
                                         FinancialState.ADMIN_BYPASS):
            raise PaymentStateError(order_id, "authorization_missing")
        moment = self._now(now)
        return self._commit(order, OrderStatus.EXECUTING,
                            expected_version=expected_version,
                            idempotency_key=idempotency_key,
                            reason="execution_started", now=moment, changes={})

    def mark_delivered(self, order_id: str, *, expected_version: int,
                       idempotency_key: str, execution_ref: str,
                       now: datetime | None = None,
                       known_order: Order | None = None) -> Order:
        if known_order is not None:
            if str(known_order.order_id) != str(order_id):
                raise OrderNotFound(order_id)
            order = known_order
        else:
            order = self._get(order_id)
        replayed = self._replayed(order, key=idempotency_key,
                                  target=OrderStatus.DELIVERED)
        if replayed is not None:
            return replayed
        self._check_expected(order, expected_version)
        if order.status is not OrderStatus.EXECUTING:
            raise IllegalTransition(order_id, order.status, OrderStatus.DELIVERED)
        moment = self._now(now)
        changes = {
            "execution_ref": _require_str(execution_ref, "execution_ref")}
        # A provisional refund-attention marker is not a money decision: if
        # the externally verified effect is delivered, the debit stands and
        # any uncertain refund record written before read-back is cleared.
        # Only the attention state is cleared; pending/confirmed refunds keep
        # their canonical money meaning.
        attention_refund = (
            order.refund is None
            or (order.refund.status == "attention"
                and order.refund.confirmed_at is None))
        if (order.payment is not None
                and order.financial_state is FinancialState.REFUND_ATTENTION
                and attention_refund):
            changes["financial_state"] = FinancialState.STARS_PAID
            changes["refund"] = None
        return self._commit(
            order, OrderStatus.DELIVERED,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reason="delivered",
            now=moment,
            changes=changes,
        )

    def mark_failed(self, order_id: str, *, expected_version: int,
                    idempotency_key: str, failure_reason: str,
                    now: datetime | None = None) -> Order:
        order = self._get(order_id)
        replayed = self._replayed(order, key=idempotency_key,
                                  target=OrderStatus.FAILED)
        if replayed is not None:
            return replayed
        self._check_expected(order, expected_version)
        if order.status is not OrderStatus.EXECUTING:
            raise IllegalTransition(order_id, order.status, OrderStatus.FAILED)
        moment = self._now(now)
        return self._commit(
            order, OrderStatus.FAILED,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reason="execution_failed",
            now=moment,
            changes={"failure_reason": _require_str(failure_reason,
                                                    "failure_reason")},
        )

    def attach_execution_ref(self, order_id: str, *, expected_version: int,
                             idempotency_key: str, execution_ref: str,
                             now: datetime | None = None) -> Order:
        """Сохраняет durable ссылку на задание исполнения (без смены стадии).

        Это отдельный факт, а не «оплата»: повтор с тем же execution_ref
        идемпотентен, а повторный enqueue после рестарта видит ссылку и не
        создаёт вторую задачу.
        """
        order = self._get(order_id)
        ref = _require_str(execution_ref, "execution_ref")
        if order.execution_ref == ref:
            return order
        replayed = self._replayed(order, key=idempotency_key,
                                  target=order.status)
        if replayed is not None:
            return replayed
        self._check_expected(order, expected_version)
        moment = self._now(now)
        return self._commit(
            order, order.status,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reason="execution_enqueued", now=moment,
            changes={"execution_ref": ref},
        )

    # --- refunds/cancellation ------------------------------------------
    def record_refund_pending(self, order_id: str, refund: RefundRecord, *,
                              expected_version: int,
                              idempotency_key: str,
                              now: datetime | None = None) -> Order:
        order = self._get(order_id)
        replayed = self._replayed(order, key=idempotency_key,
                                  target=order.status)
        if replayed is not None:
            return replayed
        self._check_expected(order, expected_version)
        if order.status not in (OrderStatus.PAID, OrderStatus.EXECUTING,
                                OrderStatus.FAILED, OrderStatus.DELIVERED):
            raise RefundNotAllowed(order_id, f"status_{order.status.value}")
        if order.payment is None:
            # Бесплатный/admin-запуск не имеет Stars-платежа и не создаёт
            # фиктивный «возврат»: он отменяется отдельным путём.
            raise RefundNotAllowed(order_id, "no_payment_fact")
        if order.refund is not None and order.refund.confirmed_at is not None:
            raise RefundNotAllowed(order_id, "confirmed_refund_exists")
        if refund.status != "pending":
            raise InvalidOrderData("pending refund must have status='pending'")
        moment = self._now(now)
        return self._commit(
            order, order.status,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reason="refund_pending",
            now=moment,
            changes={"refund": refund, "financial_state": FinancialState.REFUND_PENDING},
        )

    def mark_refunded(self, order_id: str, refund: RefundRecord, *,
                      expected_version: int, idempotency_key: str,
                      now: datetime | None = None) -> Order:
        order = self._get(order_id)
        if order.status is OrderStatus.REFUNDED:
            if order.refund and order.refund.refund_id == refund.refund_id:
                return order
            raise RefundNotAllowed(order_id, "already_refunded")
        self._check_expected(order, expected_version)
        if order.status not in (OrderStatus.PAID, OrderStatus.EXECUTING,
                                OrderStatus.FAILED, OrderStatus.DELIVERED):
            raise RefundNotAllowed(order_id, f"status_{order.status.value}")
        if refund.status != "confirmed":
            raise RefundNotAllowed(order_id, "refund_not_confirmed")
        if order.payment is None:
            raise RefundNotAllowed(order_id, "no_payment_fact")
        if order.refund is not None and order.refund.confirmed_at is not None \
                and order.refund.refund_id != refund.refund_id:
            raise RefundNotAllowed(order_id, "confirmed_refund_exists")
        # Частичный и нулевой Stars-возврат структурно не поддерживаются:
        # оплаченный заказ закрывается только полным возвратом исходного
        # charge. Бесплатный/admin-путь (без payment fact) идёт через
        # cancel(), а не через этот метод.
        if (refund.amount_xtr <= 0
                or refund.amount_xtr != order.payment.amount_xtr):
            raise RefundNotAllowed(order_id,
                                   "partial_stars_refund_not_supported")
        moment = self._now(now)
        return self._commit(
            order, OrderStatus.REFUNDED,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reason="refund_confirmed",
            now=moment,
            changes={"refund": refund, "financial_state": FinancialState.REFUNDED},
        )

    def mark_refund_attention(self, order_id: str, refund: RefundRecord, *,
                              expected_version: int, idempotency_key: str,
                              now: datetime | None = None) -> Order:
        order = self._get(order_id)
        replayed = self._replayed(order, key=idempotency_key,
                                  target=order.status)
        if replayed is not None:
            return replayed
        self._check_expected(order, expected_version)
        # Attention — это исход неизвестного/потерянного refund-ответа, а не
        # универсальная запись. Терминальные и неоплаченные заказы не
        # мутируются, подтверждённый RefundRecord не затирается.
        if order.status not in (OrderStatus.PAID, OrderStatus.EXECUTING,
                                OrderStatus.FAILED):
            raise RefundNotAllowed(order_id, f"status_{order.status.value}")
        if order.payment is None:
            raise RefundNotAllowed(order_id, "no_payment_fact")
        if order.refund is not None:
            if order.refund.confirmed_at is not None:
                raise RefundNotAllowed(order_id, "confirmed_refund_exists")
            if (order.refund.refund_id == refund.refund_id
                    and order.refund.status == "attention"):
                return order
        if refund.status != "attention":
            raise InvalidOrderData("attention refund must have status='attention'")
        moment = self._now(now)
        return self._commit(
            order, order.status,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reason="refund_attention",
            now=moment,
            changes={"refund": refund,
                     "financial_state": FinancialState.REFUND_ATTENTION},
        )

    def cancel_active_session(self, order_id: str, *,
                              expected_version: int,
                              idempotency_key: str,
                              reason: str = ACTIVE_SESSION_CANCELLED_REASON,
                              now: datetime | None = None) -> Order:
        """Close a delivered active session without touching its payment fact.

        A delivered personality/task is terminal for finance: the service was
        already produced and no Stars refund is implied. This records the
        buyer's early stop on the same terminal status (``delivered``) so the
        order leaves «Активные действия», keeps truthful history, and cannot
        be cancelled/refunded a second time by this path.
        """
        order = self._get(order_id)
        if active_session_cancelled(order) \
                and str(order.failure_reason or "") == reason:
            # A previous stop may have committed while its claim release
            # failed; the retry must heal that state, not skip it.
            self._release_claims_for_order(
                order_id, reason=reason, now=self._now(now))
            return order
        self._check_expected(order, expected_version)
        if order.status is not OrderStatus.DELIVERED:
            raise IllegalTransition(order_id, order.status,
                                    OrderStatus.DELIVERED)
        if order.financial_state in (FinancialState.REFUND_PENDING,
                                     FinancialState.REFUND_ATTENTION,
                                     FinancialState.REFUNDED):
            raise RefundRequiredError(order_id)
        moment = self._now(now)
        closed = self._commit(
            order, OrderStatus.DELIVERED,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reason=_require_str(reason, "reason"),
            now=moment,
            changes={"failure_reason": reason},
        )
        # Stopping the session ends the exclusive effect: release its live
        # claims, otherwise the shop keeps showing the stopped service as
        # occupied until the original term ends and a paid bid could displace
        # an effect that is no longer running.  The CAS is idempotent and a
        # failure keeps the safe claim-until-expiry behaviour.
        self._release_claims_for_order(order_id, reason=reason, now=moment)
        return closed

    def _release_claims_for_order(self, order_id: str, *, reason: str,
                                  now: datetime) -> None:
        store = self.store
        reader = getattr(store, "claims_for_order", None)
        transition = getattr(store, "transition_claim", None)
        if not callable(reader) or not callable(transition):
            return
        try:
            claims = tuple(reader(order_id))
        except Exception:      # noqa: BLE001 — panel/cancel stays available
            logger.info("[shop-orders] claim lookup failed | order=%s",
                        order_id, exc_info=True)
            return
        moment = int(now.timestamp())
        for claim in claims:
            state = str(getattr(getattr(claim, "state", ""), "value",
                                getattr(claim, "state", "")))
            if state not in ("held", "pending"):
                continue
            try:
                transition(
                    claim.resource_key, order_id,
                    expected_revision=int(getattr(claim, "revision", 0) or 0),
                    expected_state=state, new_state="released",
                    release_reason=str(reason)[:120], now=moment)
            except Exception:      # noqa: BLE001 — expiry still ends it
                logger.info("[shop-orders] claim release skipped | order=%s | "
                            "resource=%s", order_id,
                            getattr(claim, "resource_key", "?"))

    def cancel(self, order_id: str, *, expected_version: int,
               idempotency_key: str, reason: str,
               now: datetime | None = None) -> Order:
        order = self._get(order_id)
        replayed = self._replayed(order, key=idempotency_key,
                                  target=OrderStatus.CANCELLED)
        if replayed is not None:
            self._release_pricing_reservation(replayed.order_id)
            return replayed
        if order.status is OrderStatus.CANCELLED:
            self._release_pricing_reservation(order.order_id)
            return order
        self._check_expected(order, expected_version)
        if order.has_payment_fact or order.financial_state in (
                FinancialState.STARS_PAID, FinancialState.REFUND_PENDING,
                FinancialState.REFUND_ATTENTION):
            raise RefundRequiredError(order_id)
        if order.status not in (OrderStatus.DRAFT, OrderStatus.QUOTED,
                                OrderStatus.AWAITING_PAYMENT,
                                OrderStatus.AUTHORIZED_UNPAID,
                                OrderStatus.EXECUTING, OrderStatus.FAILED):
            raise IllegalTransition(order_id, order.status, OrderStatus.CANCELLED)
        free_authorized = order.financial_state in (
            FinancialState.ZERO_PRICE, FinancialState.ADMIN_BYPASS)
        moment = self._now(now)
        cancelled = self._commit(
            order, OrderStatus.CANCELLED,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reason=_require_str(reason, "reason"),
            now=moment,
            changes={
                # Бесплатный запуск сохраняет свой раздельный финансовый
                # факт: это не оплата и не возврат.
                "financial_state": (order.financial_state if free_authorized
                                    else FinancialState.NONE),
                "reservation_until": None,
                "failure_reason": reason,
            },
        )
        self._release_pricing_reservation(cancelled.order_id)
        return cancelled

    def restore_for_execution(self, order_id: str, *,
                              expected_version: int,
                              idempotency_key: str, reason: str,
                              now: datetime | None = None) -> Order:
        """Reopen a cancelled/failed order for an audited restoration.

        This is an explicit recovery-only transition added for a proven
        approved obligation that was cancelled by a technical defect.  It
        preserves the complete historical events and payment/refund facts;
        it never invents a charge, a new order or a second vote.  A repeat
        with the same idempotency key returns the already-restored row.
        """
        order = self._get(order_id)
        replayed = self._replayed(order, key=idempotency_key,
                                  target=OrderStatus.EXECUTING)
        if replayed is not None:
            return replayed
        self._check_expected(order, expected_version)
        if order.status not in (OrderStatus.CANCELLED, OrderStatus.FAILED):
            raise IllegalTransition(order_id, order.status,
                                    OrderStatus.EXECUTING)
        if order.financial_state in (
                FinancialState.REFUND_PENDING,
                FinancialState.REFUND_ATTENTION,
                FinancialState.REFUNDED):
            raise RefundRequiredError(order_id)
        if order.payment is not None and order.refund is not None \
                and order.refund.status == "confirmed":
            raise RefundRequiredError(order_id)
        moment = self._now(now)
        key = str(idempotency_key or "")
        new_version = order.version + 1
        log = dict(order.idempotency_log)
        if key:
            log[key] = IdempotencyRecord(
                target_status=OrderStatus.EXECUTING,
                result_version=new_version,
                applied_at=moment,
            )
        event = OrderEvent(
            from_status=order.status,
            to_status=OrderStatus.EXECUTING,
            at=moment,
            reason=_require_str(reason, "reason"),
            idempotency_key=key or None,
        )
        restored = replace(
            order,
            status=OrderStatus.EXECUTING,
            version=new_version,
            updated_at=moment,
            idempotency_log=log,
            history=order.history + (event,),
            reservation_until=None,
            failure_reason=None,
        )
        try:
            return self.store.transition(
                order.order_id, expected_version=expected_version,
                new_order=restored)
        except OrderVersionConflict:
            current = self.store.get(order.order_id)
            if current is not None and key:
                replayed = self._replayed(
                    current, key=key, target=OrderStatus.EXECUTING)
                if replayed is not None:
                    return replayed
            raise

    # --- reads ----------------------------------------------------------
    def list_by_user(self, buyer_user_id: int, *,
                     product_key: ProductKey | None = None,
                     statuses: Sequence[OrderStatus] | None = None) -> list[Order]:
        return self.store.list_by_user(buyer_user_id, product_key=product_key,
                                       statuses=statuses)
