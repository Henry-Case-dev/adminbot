"""EPIC-LIVING-PERSONALITY v0.6 §4.1 — чистый контракт Telegram Stars (XTR).

Здесь НЕТ вызовов Telegram API: функции только кодируют/проверяют payload,
валидируют pre-checkout, сверяют подтверждённый ``successful_payment`` с
замороженным предложением и пишут credit/refund-записи в ledger. Сетевые
методы ``createInvoiceLink``/``answerPreCheckoutQuery``/``refundStarPayment``
подключает интеграция.

Ключевые инварианты:
  * invoice payload подписан HMAC и содержит order_id + nonce + amount;
  * ``successful_payment`` — единственное доказательство оплаты;
  * повтор того же ``charge_id`` идемпотентен и не создаёт второй credit;
  * другой ``charge_id`` для уже оплаченного заказа не даёт второго эффекта:
    фиксируется audit-запись и полный возврат лишнего charge;
  * поздний платёж после истечения резерва/отмены сохраняется как финансовый
    факт и ведёт к полному возврату, а не к воскрешению заказа;
  * проверка успешной оплаты идёт по замороженной quote, а не по текущей
    цене; изменение цены до оплаты отклоняется на pre-checkout.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Mapping, Protocol

from services.shop_catalog import (
    AuthorizationSource,
    OfferContext,
    OfferUnavailable,
    ProductScope,
    Quote,
    ShopCatalog,
    XTR_CURRENCY,
)
from services.shop_orders import (
    ExecutionAction,
    Order,
    OrderStatus,
    RefundDecision,
    RefundKind,
    RefundReason,
    RefundScenario,
    decide_refund,
)

PAYLOAD_VERSION = "v1"
_MIN_SECRET_BYTES = 16
_SIGNATURE_BYTES = 16


class PaymentError(Exception):
    """Базовая ошибка платёжного контракта."""


class PaymentConfigError(PaymentError):
    pass


class MalformedPayloadError(PaymentError):
    pass


class PayloadIntegrityError(PaymentError):
    pass


class AmountMismatchError(PaymentError):
    def __init__(self, expected: int, actual: int):
        super().__init__(f"amount mismatch: expected {expected}, got {actual}")
        self.expected = expected
        self.actual = actual


class CurrencyMismatchError(PaymentError):
    def __init__(self, expected: str, actual: str):
        super().__init__(f"currency mismatch: expected {expected}, got {actual}")
        self.expected = expected
        self.actual = actual


class PayerMismatchError(PaymentError):
    def __init__(self, expected: int, actual: int):
        super().__init__(f"payer mismatch: expected {expected}, got {actual}")
        self.expected = expected
        self.actual = actual


class OrderMismatchError(PaymentError):
    pass


class PriceChangedError(PaymentError):
    def __init__(self, order_id: str, quoted_price: int,
                 current_price: int | None):
        super().__init__(
            f"price changed for {order_id}: quoted {quoted_price}, "
            f"current {current_price}")
        self.order_id = order_id
        self.quoted_price = quoted_price
        self.current_price = current_price


class QuoteStaleError(PaymentError):
    def __init__(self, order_id: str, reason: str):
        super().__init__(f"quote stale for {order_id}: {reason}")
        self.order_id = order_id
        self.reason = reason


class OrderNotPayableError(PaymentError):
    def __init__(self, order_id: str, reason: str):
        super().__init__(f"order {order_id} is not payable: {reason}")
        self.order_id = order_id
        self.reason = reason


class LedgerConflict(PaymentError):
    pass


class DuplicateRefundError(PaymentError):
    def __init__(self, charge_id: str):
        super().__init__(f"confirmed refund already exists for charge {charge_id}")
        self.charge_id = charge_id


# ---------------------------------------------------------------------------
# Invoice payload
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InvoicePayload:
    order_id: str
    nonce: str
    amount_xtr: int


def _secret_bytes(secret: str | bytes) -> bytes:
    raw = secret.encode("utf-8") if isinstance(secret, str) else secret
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < _MIN_SECRET_BYTES:
        raise PaymentConfigError(
            f"payload secret must be at least {_MIN_SECRET_BYTES} bytes")
    return bytes(raw)


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _sign(body: str, secret: bytes) -> str:
    digest = hmac.new(secret, body.encode("utf-8"), hashlib.sha256).digest()
    return _b64encode(digest[:_SIGNATURE_BYTES])


def encode_invoice_payload(*, order_id: str, nonce: str, amount_xtr: int,
                           secret: str | bytes) -> str:
    """Компактный подписанный payload (order_id + nonce + amount)."""
    if not isinstance(order_id, str) or not order_id or "|" in order_id:
        raise MalformedPayloadError("invalid order_id")
    if not isinstance(nonce, str) or not nonce or "|" in nonce:
        raise MalformedPayloadError("invalid nonce")
    if isinstance(amount_xtr, bool) or not isinstance(amount_xtr, int) \
            or amount_xtr < 0:
        raise MalformedPayloadError("invalid amount")
    key = _secret_bytes(secret)
    body = f"{PAYLOAD_VERSION}|{order_id}|{nonce}|{amount_xtr}"
    payload = f"{body}|{_sign(body, key)}"
    if len(payload.encode("utf-8")) > 128:
        raise MalformedPayloadError("invoice payload exceeds Telegram 128 bytes")
    return payload


def decode_invoice_payload(payload: str, *,
                           secret: str | bytes) -> InvoicePayload:
    if not isinstance(payload, str):
        raise MalformedPayloadError("payload must be a string")
    parts = payload.split("|")
    if len(parts) != 5:
        raise MalformedPayloadError("payload must have five parts")
    version, order_id, nonce, amount_raw, signature = parts
    if version != PAYLOAD_VERSION:
        raise MalformedPayloadError(f"unsupported payload version: {version}")
    if not order_id or not nonce:
        raise MalformedPayloadError("empty order_id/nonce")
    if not amount_raw.isdigit():
        raise MalformedPayloadError("invalid amount")
    key = _secret_bytes(secret)
    body = f"{version}|{order_id}|{nonce}|{amount_raw}"
    expected = _sign(body, key)
    try:
        provided_bytes = _b64decode(signature)
    except Exception as exc:  # noqa: BLE001 — любой мусор = malformed payload
        raise MalformedPayloadError("invalid signature encoding") from exc
    if not hmac.compare_digest(provided_bytes, _b64decode(expected)):
        raise PayloadIntegrityError("payload signature mismatch")
    return InvoicePayload(order_id=order_id, nonce=nonce,
                          amount_xtr=int(amount_raw))


# ---------------------------------------------------------------------------
# Pre-checkout
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PreCheckoutRequest:
    pre_checkout_query_id: str
    payer_user_id: int
    currency: str
    total_amount: int
    invoice_payload: str


@dataclass(frozen=True)
class PreCheckoutApproval:
    pre_checkout_query_id: str
    order_id: str
    buyer_user_id: int
    amount_xtr: int
    quote_revision: int
    nonce: str


def validate_pre_checkout(request: PreCheckoutRequest, *, order: Order | None,
                          catalog: ShopCatalog, secret: str | bytes,
                          context: OfferContext | None = None,
                          now: datetime | None = None) -> PreCheckoutApproval:
    """Повторная серверная проверка до списания.

    Не запускает LLM и не делает сетевых вызовов. ``context`` передаётся,
    если интеграция хочет повторно проверить слот/права/доступность в момент
    pre-checkout; без него проверяются заказ, payload, сумма, срок резерва и
    актуальность тарифа.
    """
    payload = decode_invoice_payload(request.invoice_payload, secret=secret)
    if order is None:
        raise OrderNotPayableError(payload.order_id, "order_not_found")
    if payload.order_id != order.order_id:
        raise OrderMismatchError("payload order_id does not match order")
    if order.status is OrderStatus.CANCELLED:
        raise OrderNotPayableError(order.order_id,
                                   "reservation_expired_or_cancelled")
    if order.status is not OrderStatus.AWAITING_PAYMENT:
        raise OrderNotPayableError(order.order_id, "not_awaiting_payment")
    quote = order.quote
    if quote is None:
        raise OrderNotPayableError(order.order_id, "quote_missing")
    spec = catalog.get_spec(order.product_key)
    if quote.product_key is not order.product_key:
        raise OrderMismatchError("quote product does not match order")
    if quote.scope is not spec.scope:
        raise OrderMismatchError("quote scope does not match product")
    if spec.scope is ProductScope.CHAT and quote.chat_id != order.chat_id:
        raise OrderMismatchError("quote chat does not match order")
    if quote.authorization_source is not AuthorizationSource.STARS \
            or quote.actual_price_xtr <= 0:
        raise OrderNotPayableError(order.order_id, "no_stars_invoice")
    if request.payer_user_id != order.buyer_user_id:
        raise PayerMismatchError(order.buyer_user_id, request.payer_user_id)
    if request.currency != XTR_CURRENCY or quote.currency != XTR_CURRENCY:
        raise CurrencyMismatchError(XTR_CURRENCY, request.currency)
    if not isinstance(request.total_amount, int) or isinstance(
            request.total_amount, bool):
        raise AmountMismatchError(quote.actual_price_xtr, request.total_amount)
    if payload.amount_xtr != request.total_amount:
        raise AmountMismatchError(payload.amount_xtr, request.total_amount)
    if request.total_amount != quote.actual_price_xtr:
        raise AmountMismatchError(quote.actual_price_xtr, request.total_amount)
    if payload.nonce != quote.nonce:
        raise PayloadIntegrityError("payload nonce does not match frozen quote")
    if order.reservation_until is not None:
        moment = now or datetime.now(timezone.utc)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        if moment >= order.reservation_until:
            raise OrderNotPayableError(order.order_id, "reservation_expired")

    fresh = catalog.quote_freshness(quote, context=context)
    if not fresh.is_current:
        if fresh.reasons:
            raise QuoteStaleError(
                order.order_id, ",".join(r.value for r in fresh.reasons))
        if not fresh.price_matches:
            current_price = catalog.price_for_duration(
                quote.product_key, quote.duration_seconds)
            raise PriceChangedError(
                order.order_id, quote.list_price_xtr, current_price)
        raise QuoteStaleError(order.order_id, "configuration_changed")

    if context is not None:
        catalog.assert_quote_scope(quote, context)
        terms = quote.terms if isinstance(quote.terms, Mapping) else {}
        offer = catalog.evaluate(
            quote.product_key, context,
            duration_seconds=quote.duration_seconds,
            # An indefinite quote has duration 0; its stable tier id is the
            # only unambiguous selector at pre-checkout.
            tier_id=(terms.get("tier_id")
                     if isinstance(terms.get("tier_id"), str) else None),
            directives=quote.directives)
        if not offer.can_execute:
            raise OfferUnavailable(quote.product_key.value, offer.reasons)

    return PreCheckoutApproval(
        pre_checkout_query_id=request.pre_checkout_query_id,
        order_id=order.order_id,
        buyer_user_id=order.buyer_user_id,
        amount_xtr=quote.actual_price_xtr,
        quote_revision=quote.revision,
        nonce=quote.nonce,
    )


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------


class LedgerKind(str, Enum):
    PAYMENT_CREDIT = "payment_credit"
    LATE_PAYMENT_CREDIT = "late_payment_credit"
    UNSOLICITED_PAYMENT = "unsolicited_payment"
    DUPLICATE_CHARGE = "duplicate_charge"
    REFUND_CONFIRMED = "refund_confirmed"
    REFUND_ATTENTION = "refund_attention"
    ADJUSTMENT = "adjustment"


@dataclass(frozen=True)
class LedgerEntry:
    entry_id: str
    kind: LedgerKind
    order_id: str
    charge_id: str | None
    amount_xtr: int
    balance_effect_xtr: int
    idempotency_key: str
    created_at: datetime
    requires_refund: bool = False
    note: str | None = None
    # Real payer of this charge (Telegram successful_payment). Required to
    # refund an orphan/unsolicited charge whose order is unknown or whose
    # buyer differs from the payer; never inferred from the order alone.
    payer_user_id: int | None = None
    # Durable outbox state (``pending``/``attention``/``confirmed``/``done``)
    # when the entry came from the store; None for in-memory ledgers.
    refund_state: str | None = None


class PaymentLedger(Protocol):
    def append(self, entry: LedgerEntry) -> tuple[LedgerEntry, bool]: ...

    def entries_for_order(self, order_id: str) -> list[LedgerEntry]: ...

    def balance_xtr(self) -> int: ...


class InMemoryPaymentLedger(PaymentLedger):
    """Эталонный ledger для тестов; durable-версия подключается интеграцией."""

    def __init__(self):
        self._entries: dict[str, LedgerEntry] = {}
        self._confirmed_refunds: dict[str, str] = {}
        self._lock = threading.Lock()

    def append(self, entry: LedgerEntry) -> tuple[LedgerEntry, bool]:
        if not isinstance(entry, LedgerEntry):
            raise LedgerConflict("ledger entry must be a LedgerEntry")
        if isinstance(entry.amount_xtr, bool) or not isinstance(entry.amount_xtr, int) \
                or entry.amount_xtr < 0:
            raise LedgerConflict("invalid ledger amount")
        with self._lock:
            existing = self._entries.get(entry.idempotency_key)
            if existing is not None:
                if (existing.kind is not entry.kind
                        or existing.order_id != entry.order_id
                        or existing.charge_id != entry.charge_id
                        or existing.amount_xtr != entry.amount_xtr):
                    raise LedgerConflict(
                        f"idempotency key {entry.idempotency_key!r} reused")
                return existing, False
            if entry.kind is LedgerKind.REFUND_CONFIRMED and entry.charge_id:
                prior = self._confirmed_refunds.get(entry.charge_id)
                if prior is not None and prior != entry.idempotency_key:
                    raise DuplicateRefundError(entry.charge_id)
                self._confirmed_refunds[entry.charge_id] = entry.idempotency_key
            self._entries[entry.idempotency_key] = entry
            return entry, True

    def entries_for_order(self, order_id: str) -> list[LedgerEntry]:
        with self._lock:
            return sorted(
                (e for e in self._entries.values() if e.order_id == order_id),
                key=lambda e: (e.created_at, e.entry_id))

    def balance_xtr(self) -> int:
        with self._lock:
            return sum(e.balance_effect_xtr for e in self._entries.values())


def _ledger_entry(*, kind: LedgerKind, order_id: str, charge_id: str | None,
                  amount_xtr: int, balance_effect_xtr: int,
                  idempotency_key: str, now: datetime,
                  requires_refund: bool = False,
                  note: str | None = None,
                  payer_user_id: int | None = None) -> LedgerEntry:
    return LedgerEntry(
        entry_id=uuid.uuid4().hex,
        kind=kind,
        order_id=order_id,
        charge_id=charge_id,
        amount_xtr=amount_xtr,
        balance_effect_xtr=balance_effect_xtr,
        idempotency_key=idempotency_key,
        created_at=now,
        requires_refund=requires_refund,
        note=note,
        payer_user_id=payer_user_id,
    )


def _ensure_payment(ledger: PaymentLedger, order_id: str, charge_id: str,
                    amount_xtr: int, now: datetime, *,
                    payer_user_id: int | None = None) -> LedgerEntry:
    entry = _ledger_entry(
        kind=LedgerKind.PAYMENT_CREDIT, order_id=order_id, charge_id=charge_id,
        amount_xtr=amount_xtr, balance_effect_xtr=amount_xtr,
        idempotency_key=f"payment:{order_id}:{charge_id}", now=now,
        payer_user_id=payer_user_id)
    return ledger.append(entry)[0]


def _record_late(ledger: PaymentLedger, order_id: str, charge_id: str,
                 amount_xtr: int, now: datetime, *,
                 unsolicited: bool = False,
                 payer_user_id: int | None = None) -> LedgerEntry:
    kind = (LedgerKind.UNSOLICITED_PAYMENT if unsolicited
            else LedgerKind.LATE_PAYMENT_CREDIT)
    prefix = "unsolicited" if unsolicited else "late"
    entry = _ledger_entry(
        kind=kind, order_id=order_id, charge_id=charge_id,
        amount_xtr=amount_xtr, balance_effect_xtr=amount_xtr,
        idempotency_key=f"{prefix}:{order_id}:{charge_id}", now=now,
        requires_refund=True,
        note="confirmed payment without a deliverable reservation",
        payer_user_id=payer_user_id)
    return ledger.append(entry)[0]


def _record_duplicate(ledger: PaymentLedger, order_id: str, charge_id: str,
                      amount_xtr: int, now: datetime, *,
                      payer_user_id: int | None = None) -> LedgerEntry:
    entry = _ledger_entry(
        kind=LedgerKind.DUPLICATE_CHARGE, order_id=order_id,
        charge_id=charge_id, amount_xtr=amount_xtr, balance_effect_xtr=0,
        idempotency_key=f"duplicate:{order_id}:{charge_id}", now=now,
        requires_refund=True,
        note="extra charge for an already effective order; refund full",
        payer_user_id=payer_user_id)
    return ledger.append(entry)[0]


def record_refund_result(*, order_id: str, refund_id: str,
                         charge_id: str | None, amount_xtr: int,
                         confirmed: bool, ledger: PaymentLedger,
                         now: datetime | None = None,
                         payer_user_id: int | None = None) -> LedgerEntry:
    """Сохраняет результат ``refundStarPayment``; повтор идемпотентен."""
    if not isinstance(refund_id, str) or not refund_id:
        raise LedgerConflict("refund_id must be a non-empty string")
    if isinstance(amount_xtr, bool) or not isinstance(amount_xtr, int) \
            or amount_xtr < 0:
        raise LedgerConflict("invalid refund amount")
    moment = now or datetime.now(timezone.utc)
    kind = (LedgerKind.REFUND_CONFIRMED if confirmed
            else LedgerKind.REFUND_ATTENTION)
    entry = _ledger_entry(
        kind=kind, order_id=order_id, charge_id=charge_id,
        amount_xtr=amount_xtr,
        balance_effect_xtr=(-amount_xtr if confirmed else 0),
        idempotency_key=f"refund:{refund_id}", now=moment,
        requires_refund=not confirmed,
        note=("refund confirmed" if confirmed else "refund result unknown"),
        payer_user_id=payer_user_id,
    )
    return ledger.append(entry)[0]


# ---------------------------------------------------------------------------
# successful_payment verification
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SuccessfulPaymentData:
    payer_user_id: int
    currency: str
    total_amount: int
    invoice_payload: str
    telegram_payment_charge_id: str
    provider_payment_charge_id: str | None = None
    paid_at: datetime | None = None


class PaymentOutcome(str, Enum):
    CREDITED = "credited"
    REPLAYED = "replayed"
    LATE_PAYMENT = "late_payment"
    DUPLICATE_CHARGE = "duplicate_charge"
    UNSOLICITED_PAYMENT = "unsolicited_payment"


@dataclass(frozen=True)
class PaymentVerification:
    outcome: PaymentOutcome
    order_id: str
    charge_id: str
    amount_xtr: int
    accepted: bool
    ledger_entry: LedgerEntry | None = None
    refund_decision: RefundDecision | None = None
    reason: str | None = None


def _full_refund_decision(*, scenario: RefundScenario, reason: RefundReason,
                          amount_xtr: int,
                          execution_action: ExecutionAction,
                          note: str) -> RefundDecision:
    return RefundDecision(
        scenario=scenario,
        kind=RefundKind.FULL,
        reason=reason,
        amount_xtr=amount_xtr,
        requires_stars_refund=True,
        requires_ledger_reversal=True,
        execution_action=execution_action,
        note=note,
    )


def verify_successful_payment(payment: SuccessfulPaymentData, *, order: Order,
                              secret: str | bytes, ledger: PaymentLedger,
                              now: datetime | None = None) -> PaymentVerification:
    """Сверяет backend-факт оплаты с замороженной quote.

    Возвращает типизированный результат; для повторного charge не создаёт
    второго эффекта. Ошибки формата/суммы/плательщика поднимаются как
    исключения, потому что доверять такому платежу нельзя.
    """
    payload = decode_invoice_payload(payment.invoice_payload, secret=secret)
    if payload.order_id != order.order_id:
        raise OrderMismatchError("payload order_id does not match order")
    if order.quote is None:
        raise OrderNotPayableError(order.order_id, "quote_missing")
    quote: Quote = order.quote
    if quote.product_key is not order.product_key:
        raise OrderMismatchError("quote product does not match order")
    if payload.nonce != quote.nonce:
        raise PayloadIntegrityError("payload nonce does not match frozen quote")
    if payload.amount_xtr != payment.total_amount:
        raise AmountMismatchError(payload.amount_xtr, payment.total_amount)
    if payment.currency != XTR_CURRENCY or quote.currency != XTR_CURRENCY:
        raise CurrencyMismatchError(XTR_CURRENCY, payment.currency)
    if payment.payer_user_id != order.buyer_user_id:
        raise PayerMismatchError(order.buyer_user_id, payment.payer_user_id)
    if not isinstance(payment.telegram_payment_charge_id, str) \
            or not payment.telegram_payment_charge_id:
        raise MalformedPayloadError("empty telegram_payment_charge_id")

    charge_id = payment.telegram_payment_charge_id
    amount = payment.total_amount
    moment = now or payment.paid_at or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    # Уже есть платёжный факт: тот же charge — replay, другой — лишний charge.
    if order.payment is not None:
        if order.payment.charge_id == charge_id:
            if amount != order.payment.amount_xtr:
                raise AmountMismatchError(order.payment.amount_xtr, amount)
            entry = _ensure_payment(ledger, order.order_id, charge_id, amount, moment,
                                    payer_user_id=payment.payer_user_id)
            return PaymentVerification(
                outcome=PaymentOutcome.REPLAYED, order_id=order.order_id,
                charge_id=charge_id, amount_xtr=amount, accepted=True,
                ledger_entry=entry, reason="duplicate_update_same_charge")
        entry = _record_duplicate(ledger, order.order_id, charge_id, amount, moment,
                                  payer_user_id=payment.payer_user_id)
        decision = _full_refund_decision(
            scenario=RefundScenario.DUPLICATE_OR_REPLAY,
            reason=RefundReason.DUPLICATE_CHARGE_REFUND,
            amount_xtr=amount,
            execution_action=ExecutionAction.NONE,
            note="extra charge for an already effective order; no second effect",
        )
        return PaymentVerification(
            outcome=PaymentOutcome.DUPLICATE_CHARGE, order_id=order.order_id,
            charge_id=charge_id, amount_xtr=amount, accepted=False,
            ledger_entry=entry, refund_decision=decision,
            reason="duplicate_charge")

    if order.status is OrderStatus.AWAITING_PAYMENT:
        is_stars_quote = (quote.authorization_source is AuthorizationSource.STARS
                          and quote.actual_price_xtr > 0)
        if not is_stars_quote:
            entry = _record_late(ledger, order.order_id, charge_id, amount,
                                 moment, unsolicited=True,
                                 payer_user_id=payment.payer_user_id)
            decision = _full_refund_decision(
                scenario=RefundScenario.ACTIVATION_FAILED,
                reason=RefundReason.UNSOLICITED_PAYMENT_REFUND,
                amount_xtr=amount,
                execution_action=ExecutionAction.STOP,
                note="payment arrived for a zero-price/admin authorization",
            )
            return PaymentVerification(
                outcome=PaymentOutcome.UNSOLICITED_PAYMENT,
                order_id=order.order_id, charge_id=charge_id, amount_xtr=amount,
                accepted=False, ledger_entry=entry, refund_decision=decision,
                reason="order_not_stars_invoice")
        if payment.total_amount != quote.actual_price_xtr:
            raise AmountMismatchError(quote.actual_price_xtr, payment.total_amount)
        if order.reservation_until is not None and moment >= order.reservation_until:
            entry = _record_late(ledger, order.order_id, charge_id, amount, moment,
                                 payer_user_id=payment.payer_user_id)
            decision = decide_refund(
                RefundScenario.LATE_PAYMENT_AFTER_EXPIRY, order,
                payment_amount_xtr=amount, now=moment)
            return PaymentVerification(
                outcome=PaymentOutcome.LATE_PAYMENT, order_id=order.order_id,
                charge_id=charge_id, amount_xtr=amount, accepted=False,
                ledger_entry=entry, refund_decision=decision,
                reason="reservation_expired")
        entry = _ensure_payment(ledger, order.order_id, charge_id, amount, moment,
                                payer_user_id=payment.payer_user_id)
        return PaymentVerification(
            outcome=PaymentOutcome.CREDITED, order_id=order.order_id,
            charge_id=charge_id, amount_xtr=amount, accepted=True,
            ledger_entry=entry)

    # Отменённый/неплатёжный заказ: не воскрешаем, но финансовый факт храним.
    entry = _record_late(ledger, order.order_id, charge_id, amount, moment,
                         payer_user_id=payment.payer_user_id)
    decision = decide_refund(
        RefundScenario.LATE_PAYMENT_AFTER_EXPIRY, order,
        payment_amount_xtr=amount, now=moment)
    return PaymentVerification(
        outcome=PaymentOutcome.LATE_PAYMENT, order_id=order.order_id,
        charge_id=charge_id, amount_xtr=amount, accepted=False,
        ledger_entry=entry, refund_decision=decision,
        reason=f"status_{order.status.value}")


__all__ = [
    "AmountMismatchError",
    "CurrencyMismatchError",
    "DuplicateRefundError",
    "InMemoryPaymentLedger",
    "InvoicePayload",
    "LedgerConflict",
    "LedgerEntry",
    "LedgerKind",
    "MalformedPayloadError",
    "OrderMismatchError",
    "OrderNotPayableError",
    "PayloadIntegrityError",
    "PayerMismatchError",
    "PaymentConfigError",
    "PaymentError",
    "PaymentLedger",
    "PaymentOutcome",
    "PaymentVerification",
    "PreCheckoutApproval",
    "PreCheckoutRequest",
    "PriceChangedError",
    "QuoteStaleError",
    "SuccessfulPaymentData",
    "decode_invoice_payload",
    "encode_invoice_payload",
    "record_refund_result",
    "validate_pre_checkout",
    "verify_successful_payment",
]
