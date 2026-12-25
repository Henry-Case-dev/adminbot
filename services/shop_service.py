"""EPIC-SHOP-01 — runtime магазина: invoice, pre-checkout, paid, free/admin.

Сетевые вызовы Telegram изолированы в ``ShopBotPort``; ядро остаётся
оффлайн-тестируемым фейками. Инварианты:

* invoice создаётся только для STARS-quote с ценой > 0 и свежей ревизией;
  disabled/missing/invalid товар не выставляет счёт;
* pre-checkout повторно проверяет подписанный payload, замороженную quote,
  сумму/валюту/плательщика и (если передан) ``OfferContext``; ответ всегда
  отправляется, включая отказ;
* ``successful_payment`` — единственное доказательство оплаты; verify и
  mark_paid идут одной транзакцией durable-стора, ingress дедуплицируется
  глобальным charge_id;
* execution ставится в очередь только после paid/authorized_unpaid и только
  с выданным grant; ошибка grant/enqueue — честный отказ, а не обход;
* цена 0 и admin-bypass не выставляют invoice: ``authorize_free`` →
  ``authorized_unpaid``; admin дополнительно проходит ACL и logged grant;
* ``/paysupport`` не обещает возврат, а показывает фактическое состояние.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from collections.abc import Callable
from collections.abc import Mapping as MappingABC
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Mapping, Protocol, Sequence

from config.settings import settings
from services import shop_catalog
from services import shop_claims
from services.shop_catalog import (
    AuthorizationSource,
    EffectiveProduct,
    Offer,
    OfferContext,
    PricingMode,
    ProductKey,
    ProductScope,
    ProductSpec,
    ShopCatalog,
    ViewerContext,
)
from services.shop_grants import GrantPort
from services.shop_orders import (
    ExecutionAction,
    FinancialState,
    Order,
    OrderService,
    OrderStatus,
    PaymentRecord,
    PaymentStateError,
    RefundDecision,
    RefundKind,
    RefundNotAllowed,
    RefundReason,
    RefundRecord,
    RefundScenario,
    invoice_issued,
    invoice_ready_key,
    invoice_sent,
    invoice_sent_key,
    order_outcome_text,
)
from services.shop_runtime import ExecutionQueuePort
from services.shop_store import SQLiteShopStore
from services.stars_payments import (
    AmountMismatchError,
    CurrencyMismatchError,
    OrderMismatchError,
    OrderNotPayableError,
    PaymentConfigError,
    PaymentError,
    PaymentLedger,
    PaymentOutcome,
    PayerMismatchError,
    PriceChangedError,
    QuoteStaleError,
    SuccessfulPaymentData,
    decode_invoice_payload,
    encode_invoice_payload,
    validate_pre_checkout,
    verify_successful_payment,
    LedgerEntry,
    LedgerKind,
)

logger = logging.getLogger(__name__)

MIN_PAYLOAD_SECRET_BYTES = 16


def resolve_payload_secret(value: str | bytes | None = None) -> str | bytes:
    """Секрет из env/настройки; никогда не логируется и не уходит в ошибку."""
    raw: Any = value
    if raw is None:
        raw = getattr(settings, "SHOP_PAYLOAD_SECRET", "")
    if isinstance(raw, bytes):
        ok = len(raw) >= MIN_PAYLOAD_SECRET_BYTES
    else:
        text = str(raw or "")
        ok = len(text.encode("utf-8")) >= MIN_PAYLOAD_SECRET_BYTES
        raw = text
    if not ok:
        raise PaymentConfigError(
            "shop payload secret missing or shorter than 16 bytes")
    return raw


def avatar_payload_present(value: Any) -> bool:
    """True when a quote/target carries a real avatar image reference."""
    if not isinstance(value, MappingABC) or not value:
        return False
    for key in ("target", "avatar", "payload", "params"):
        nested = value.get(key)
        if isinstance(nested, MappingABC) and avatar_payload_present(nested):
            return True
    for key in ("file_id", "asset_id"):
        text = value.get(key)
        if isinstance(text, str) and text.strip():
            return True
    media_ref = value.get("media_ref")
    if isinstance(media_ref, MappingABC) and media_ref:
        return True
    return callable(getattr(media_ref, "as_dict", None))


def _avatar_quote_payload_present(order) -> bool:
    quote = getattr(order, "quote", None)
    terms = getattr(quote, "terms", None)
    return avatar_payload_present(terms)


#: Same free-text aliases ``shop_catalog.normalize_product_payload`` accepts.
_TASK_TEXT_KEYS = ("text", "source_text", "core_text", "description", "prompt")


def _task_text(target: MappingABC) -> str:
    for key in _TASK_TEXT_KEYS:
        value = target.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _task_plan_present(target: MappingABC) -> bool:
    """A flattened plan or a nested one is already compiled; do not re-plan."""
    plan = target.get("plan")
    if isinstance(plan, MappingABC) \
            and isinstance(plan.get("trigger"), MappingABC) \
            and plan.get("steps"):
        return True
    return isinstance(target.get("trigger"), MappingABC) \
        and bool(target.get("steps"))


def _task_plan_indefinite_conflict(plan) -> bool:
    """True when an explicit indefinite plan also carries a finite bound.

    This is a small commercial-boundary consistency check, not a second plan
    validator: the owning planner schema rejects the same contradiction before
    checkout. It ensures a caller that supplies a precompiled typed fixture
    cannot create a quote/invoice for a self-contradictory term; the effect
    keeps the same defense in depth.
    """
    if not isinstance(plan, MappingABC) or not bool(plan.get("indefinite")):
        return False
    trigger = plan.get("trigger")
    limits = plan.get("limits")
    return bool(
        plan.get("expires_at")
        or (isinstance(trigger, MappingABC) and trigger.get("until"))
        or (isinstance(limits, MappingABC) and limits.get("max_runs")))


def _quote_material(quote) -> str:
    """Canonical material of a frozen quote (no ids/timestamps/prices cache).

    Includes the confirmed target/description/plan, tier, logical duration,
    public price and conflict replacement terms.  Two quotes with the same
    material may be resumed; a changed description/plan/target/term/price must
    not silently reuse the old frozen quote.
    """
    terms = quote.terms if isinstance(getattr(quote, "terms", None),
                                      MappingABC) else {}
    pricing = terms.get("pricing") if isinstance(
        terms.get("pricing"), MappingABC) else {}
    payload = terms.get("payload") or terms.get("target")
    material = {
        "product": str(getattr(getattr(quote, "product_key", None), "value",
                               getattr(quote, "product_key", "")) or ""),
        "duration_seconds": int(getattr(quote, "duration_seconds", 0) or 0),
        "tier_id": terms.get("tier_id"),
        "indefinite": bool(terms.get("indefinite")),
        "price_xtr": pricing.get("price_xtr"),
        "params": terms.get("params"),
        "payload": payload,
        "plan": terms.get("plan"),
        "vote_policy": terms.get("vote_policy_snapshot"),
        "replace": terms.get("replace"),
        "unit": terms.get("unit"),
        "pack_size": terms.get("pack_size"),
    }
    return json.dumps(material, sort_keys=True, default=str,
                      ensure_ascii=False, separators=(",", ":"))


class NoInvoiceRequired(PaymentError):
    """Free/admin authorization не создаёт Stars-invoice."""

    def __init__(self, reason: str):
        super().__init__(f"invoice not required: {reason}")
        self.reason = reason


class AdminRequired(PaymentError):
    def __init__(self):
        super().__init__("global admin ACL required for admin free launch")
        self.reason = "admin_required"


class PurchaseClaimLost(PaymentError):
    """The durable checkout claim was released/replaced before order create.

    Raised by the synchronous fence at the order-creation boundary.  A stale
    confirm worker must not create an order after another confirm/cancel won.
    """

    def __init__(self):
        super().__init__("checkout claim is no longer owned")
        self.reason = "claim_lost"


class StaleCheckoutMaterial(PaymentError):
    """The frozen quote's material no longer matches the confirmed one.

    The old un-invoiced quote/order is cancelled; the buyer must re-confirm
    the current proposal instead of silently charging the old content.
    """

    def __init__(self):
        super().__init__("checkout material changed before quote resume")
        self.reason = "stale_material"


class ShopBotPort(Protocol):
    async def create_invoice_link(self, **kwargs: Any) -> str: ...

    async def send_invoice(self, **kwargs: Any) -> Any: ...

    async def answer_pre_checkout_query(self, *args: Any,
                                        **kwargs: Any) -> Any: ...


@dataclass(frozen=True)
class InvoiceCreationResult:
    order: Order
    payload: str
    amount_xtr: int
    invoice: Any
    sent: bool


@dataclass(frozen=True)
class PreCheckoutResult:
    approved: bool
    order_id: str | None
    reason: str | None = None


@dataclass(frozen=True)
class ShopProductOffer:
    """Витрина: продукт, effective-тарифы и оценка каждого варианта."""

    product: ProductSpec
    effective: EffectiveProduct
    offers: tuple[Offer, ...] = ()
    error: str | None = None
    #: Canonical live display projection for moderation actions (conditions,
    #: individual free periods/prices) shared with the Web/Mini App.
    moderation: Mapping[str, Any] | None = None

    @property
    def available(self) -> bool:
        return any(offer.can_purchase for offer in self.offers)

    @property
    def default_offer(self) -> Offer | None:
        return self.offers[0] if self.offers else None


@dataclass(frozen=True)
class PurchaseResult:
    """Итог явного checkout из чата (invoice или authorized_unpaid)."""

    order: Order
    offer: Offer
    invoice: InvoiceCreationResult | None = None
    free_result: PaymentHandlingResult | None = None

    @property
    def requires_stars(self) -> bool:
        return self.invoice is not None


@dataclass(frozen=True)
class PaymentHandlingResult:
    outcome: str
    order: Order | None
    enqueued: bool = False
    job_id: str | None = None
    reason: str | None = None
    refund_decision: Any = None
    # True only when a durable ledger/outbox fact (or an existing payment
    # fact) was actually written/read. The handler must not claim "payment
    # recorded" when this is False.
    durable: bool = False
    # True only when a durable refund outbox row exists for this charge.
    refund_pending: bool = False
    # Replayed Telegram updates must not produce a second user-visible reply.
    notify: bool = True


class _ChargeFactReadError(RuntimeError):
    """The durable charge lookup itself failed.

    Distinct from ``None`` (no fact): a read error must fail closed instead
    of being treated as "no payment fact" and fabricating a refundable
    record for an already accepted charge.
    """


class TaskScheduleUnreachable(shop_catalog.ShopCatalogError):
    """The confirmed periodic task schedule can no longer keep its promise.

    The plan fit when the card was compiled, but the confirmation/payment
    instant has consumed one of its slots, so the durable runtime would
    deliver fewer runs than ``limits.max_runs`` and the paid effect would fail
    closed afterwards.  This is refused *before* any order/invoice exists:
    the buyer re-confirms an updated schedule instead of paying for an
    unreachable one (F2).  The post-payment fail-closed/refund path remains as
    defense in depth.
    """

    def __init__(self, product_key: str, *, promised: int,
                 available: int) -> None:
        self.product_key = str(product_key)
        self.promised = int(promised)
        self.available = int(available)
        super().__init__(
            f"task schedule unreachable: {self.available} of "
            f"{self.promised} runs")


def _task_schedule_gap(plan, *, now: int) -> tuple[int, int] | None:
    """``(promised, available)`` when a periodic plan no longer fits.

    Uses the canonical runtime count (``schedule_calendar.scheduled_runs``),
    the same number the card shows and the plan validator checks.  A plan
    without an explicit ``trigger.until`` is anchored at directive creation
    and therefore always keeps its requested count; only an absolute deadline
    can truncate it.
    """
    from services import schedule_calendar

    if not isinstance(plan, MappingABC):
        return None
    trigger = plan.get("trigger")
    limits = plan.get("limits")
    if not isinstance(trigger, MappingABC):
        return None
    if not isinstance(limits, MappingABC):
        limits = {}
    kind = str(trigger.get("kind") or "")
    if kind not in ("interval", "calendar"):
        return None
    try:
        max_runs = int(limits.get("max_runs") or 1)
    except (TypeError, ValueError):
        return None
    until = trigger.get("until")
    if max_runs <= 0 or until is None:
        return None
    try:
        available = schedule_calendar.scheduled_runs(
            trigger, starts_at=plan.get("starts_at"), now=int(now),
            until=until, max_runs=max_runs)
    except Exception:      # noqa: BLE001 — unverifiable schedule is not sold
        logger.info("[shop] schedule reachability check failed", exc_info=True)
        return int(max_runs), 0
    if int(available) < int(max_runs):
        return int(max_runs), int(available)
    return None


def _order_task_plan(order) -> MappingABC | None:
    """The frozen typed plan of a quote, in either stored shape."""
    quote = getattr(order, "quote", None)
    terms = getattr(quote, "terms", None) if quote is not None else None
    if not isinstance(terms, MappingABC):
        return None
    plan = terms.get("plan")
    if isinstance(plan, MappingABC) and isinstance(
            plan.get("trigger"), MappingABC):
        return plan
    payload = terms.get("payload") or terms.get("target")
    if not isinstance(payload, MappingABC):
        return None
    nested = payload.get("plan")
    if isinstance(nested, MappingABC) and isinstance(
            nested.get("trigger"), MappingABC):
        return nested
    if isinstance(payload.get("trigger"), MappingABC) \
            and payload.get("steps"):
        return payload
    return None


def _assert_task_schedule_reachable(order, *, now: datetime) -> None:
    """Refuse an already-quoted task whose frozen schedule no longer fits.

    This is the same pre-payment guard as ``start_purchase`` for entry points
    that freeze their own quote (the web/Mini App checkout calls
    ``authorize_free``/``create_invoice`` directly): no execution and no
    invoice may be created for a schedule that can no longer keep its
    promised count.  A plan without a hard ``until`` is anchored at directive
    creation and is always reachable.
    """
    if getattr(order, "product_key", None) is not ProductKey.TASK:
        return
    gap = _task_schedule_gap(_order_task_plan(order),
                             now=int(now.timestamp()))
    if gap is None:
        return
    promised, available = gap
    logger.info("[shop] task schedule unreachable before charge | "
                "order=%s | promised=%s | available=%s",
                getattr(order, "order_id", ""), promised, available)
    raise TaskScheduleUnreachable(
        ProductKey.TASK.value, promised=promised, available=available)


class ShopPaymentService:
    def __init__(self, *, order_service: OrderService, catalog: ShopCatalog,
                 ledger: PaymentLedger, bot: ShopBotPort,
                 execution_queue: ExecutionQueuePort, grant_port: GrantPort,
                 secret: str | bytes | None = None, now_fn=None,
                 context_provider=None, image_credits_db=None,
                 checkout_preflight=None, task_planner=None,
                 resolver=None):
        self.orders = order_service
        self.catalog = catalog
        self.resolver = resolver
        self.ledger = ledger
        self.bot = bot
        self.execution_queue = execution_queue
        self.grants = grant_port
        self._checkout_preflight = checkout_preflight
        # Product-owned release for a checkout whose invoice/free
        # authorization was never confirmed. Installed by the owning product
        # (avatar session/slot) next to its preflight; the payment service is
        # the single boundary every entrypoint (chat, web, panel) shares.
        self._checkout_abort = None
        # Server-side target validation for the web boundary: a browser has no
        # trusted media, so the product's own resolver must accept the target
        # before a draft/quote exists (same rule as the later preflight).
        self._checkout_target_validator = None
        # SHOP-PREPAY-CLARIFY-01: the *same* plan compiler the paid task
        # effect uses, called before an order exists. It lets the panel ask
        # for a genuinely missing parameter and re-run the real planner without
        # charging first; the frozen plan is then reused after payment.
        self._task_planner = task_planner
        # Optional real availability provider (slot/permission/vote/target/
        # executor). Wired by the UI/session slice; without it the service
        # still re-validates order/payload/price but cannot see runtime
        # availability, and no user-facing handler creates paid invoices yet.
        self.context_provider = context_provider
        # IMAGE-STARS-CREDITS: optional durable ledger for the UI/service
        # balance surface. Bot wiring may pass the same DatabaseService;
        # image_generation.get_entitlement_db() remains the fallback.
        self._image_credits_db = image_credits_db
        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self._secret: str | bytes | None = None
        self._secret_error: str | None = None
        try:
            self._secret = resolve_payload_secret(secret)
        except PaymentConfigError as exc:
            # Бот стартует, но денежные операции честно закрыты.
            self._secret_error = str(exc)
            logger.warning("[shop] payload secret unavailable; payments fail "
                           "closed")

    # --- helpers --------------------------------------------------------
    def _now(self, value: datetime | None = None) -> datetime:
        moment = value or self._now_fn()
        return (moment.replace(tzinfo=timezone.utc)
                if moment.tzinfo is None else moment)

    def now(self, value: datetime | None = None) -> datetime:
        """The checkout clock, exposed to presentation for the same instant.

        The pre-purchase card computes its schedule count/end from this clock,
        never from a second wall clock: otherwise a preview and the checkout
        it confirms could disagree about which slots are still ahead (F1/F2).
        """
        return self._now(value)

    async def catalog_for(self, chat_id: int | None):
        """Scoped catalog для конкретного чата; legacy tests keep self.catalog."""
        if self.resolver is not None:
            return await self.resolver.catalog(chat_id)
        return self.catalog

    async def vote_ready(self, chat_id: int | None) -> bool | None:
        """Реальная готовность голосования для availability payload.

        ``None`` — провайдер её не умеет (тестовый/альтернативный контекст);
        не выдаём это за подтверждённую доступность.
        """
        provider = self.context_provider
        checker = getattr(provider, "vote_ready", None)
        if not callable(checker):
            return None
        try:
            result = await checker(chat_id)
        except Exception:      # noqa: BLE001 — неизвестно, не «доступно»
            logger.warning("[shop] vote readiness check failed | chat=%s",
                           chat_id, exc_info=True)
            return None
        return None if result is None else bool(result)

    def _require_secret(self) -> str | bytes:
        if self._secret is None:
            raise PaymentConfigError(
                self._secret_error or "shop payload secret unavailable")
        return self._secret

    def _require_execution_available(self) -> None:
        """Fail closed when the grants/managed-execution store is absent.

        Selling a paid product whose grant cannot be issued would take
        Stars for an unexecutable order. Test fakes without ``available``
        are treated as available; the production port reports honestly.
        """
        if getattr(self.grants, "available", True) is False:
            raise PaymentConfigError("managed execution grants unavailable")

    def set_checkout_preflight(self, hook) -> None:
        """Install an optional product preflight before payment/invoice."""
        self._checkout_preflight = hook

    async def _run_checkout_preflight(self, order, context=None) -> None:
        """Run every installed product preflight (composable seam).

        SHOP-CONFLICT-MODEL-01: avatar and task/claims preflights are separate
        concerns; a single overwriting hook silently disabled one of them.
        """
        hooks = self._checkout_preflight
        if hooks is None:
            return
        if callable(hooks):
            hooks = (hooks,)
        for hook in hooks:
            value = hook(order, context)
            if hasattr(value, "__await__"):
                await value

    def add_checkout_preflight(self, hook) -> None:
        """Append a preflight without replacing an already installed one."""
        current = self._checkout_preflight
        if current is None:
            self._checkout_preflight = hook
            return
        if callable(current):
            current = (current,)
        self._checkout_preflight = tuple(current) + (hook,)

    def has_checkout_preflight(self) -> bool:
        return self._checkout_preflight is not None

    def set_checkout_abort(self, hook) -> None:
        """Install the product's release for an unconfirmed checkout.

        Called when any stage of a checkout fails before a payable invoice or
        a free/admin authorization exists (preflight, ``begin_checkout``, the
        authorization itself, or the invoice transport). The product owner
        releases its own session/slot; the payment service keeps owning the
        order row.
        """
        self._checkout_abort = hook

    async def _run_checkout_abort(self, order_id: str, *,
                                  reason: str) -> bool:
        """Run the product release; report whether it released an attempt.

        A truthy hook result means the product cancelled the session that
        owned this attempt (its assets/slot went with it). That attempt can
        never be resumed on the same order id, so the row itself must become
        terminal too; otherwise a retry would find a resumable quote whose
        session is already gone.
        """
        hooks = self._checkout_abort
        if hooks is None:
            return False
        if callable(hooks):
            hooks = (hooks,)
        released = False
        for hook in hooks:
            try:
                value = hook(str(order_id), reason=reason)
                if hasattr(value, "__await__"):
                    value = await value
                if value:
                    released = True
            except Exception:      # noqa: BLE001 - cleanup never masks cause
                logger.warning("[shop] checkout abort hook failed | order=%s",
                               order_id, exc_info=True)
        return released

    async def abandon_checkout(self, order_id: str, *, reason: str,
                               now: datetime | None = None) -> None:
        """Release every side effect of a checkout that never got confirmed.

        A recorded payment or the durable invoice-sent marker is never
        cancelled; the order and the product session are preserved in that
        case. Used by every entrypoint so chat, web and panel cannot diverge:
        a bare ``awaiting_payment`` row never survives a failed attempt, and
        when the product released its own session the quote/draft that owned
        it becomes terminal as well (it cannot be resumed without a session).
        """
        released = await self._run_checkout_abort(order_id, reason=reason)
        await asyncio.to_thread(
            self._cancel_unconfirmed_order, order_id, reason=reason, now=now,
            released=released)

    def set_checkout_target_validator(self, hook) -> None:
        """Install the product's server-side target resolver.

        Unlike the post-quote preflight this runs before a draft/quote exists.
        The web adapter uses it so a client-supplied ``file_id``/``asset_id``
        is resolved by the owning product (chat media / uploaded asset) instead
        of being trusted as a non-empty string.
        """
        self._checkout_target_validator = hook

    def has_checkout_target_validator(self) -> bool:
        return self._checkout_target_validator is not None

    async def validate_checkout_target(self, *, product_key, target,
                                       chat_id: int | None) -> None:
        """Resolve a product target before any order exists.

        The validator is the same product owner used by the checkout preflight;
        no second media engine or price/authorization path is introduced.
        """
        validator = self._checkout_target_validator
        if validator is None:
            raise PaymentConfigError(
                "checkout target validator is not configured")
        value = validator(product_key=product_key, target=target,
                          chat_id=chat_id)
        if hasattr(value, "__await__"):
            await value

    # --- SHOP-PREPAY-CLARIFY-01: pre-payment plan compile ----------------
    def set_task_planner(self, planner) -> None:
        """Install the same compiler the task effect uses (shared seat)."""
        self._task_planner = planner

    def task_planner_available(self) -> bool:
        return self._task_planner is not None

    async def compile_task_plan(
            self, *, chat_id: int | None, text: str,
            duration_seconds: int | None = None,
            buyer_user_id: int | None = None,
            media_refs=None,
            selected_addressee_user_id: int | None = None,
            selected_author_user_id: int | None = None,
            reply_target=None, thread_id: int | None = None) -> dict:
        """Compile the typed plan before any order/invoice exists.

        It is the exact planner seam the paid effect uses; a missing user
        parameter is raised as ``PlanClarificationRequired`` and an honest
        planner failure as ``TaskPlanUnavailable``. Nothing is created here.
        """
        from services.shop_task_plan import (
            TaskPlanRequest,
            TaskPlanUnavailable,
        )

        planner = self._task_planner
        if planner is None:
            raise PaymentConfigError("task planner unavailable")
        reply_data = reply_target if isinstance(reply_target, MappingABC) else {}

        def _opt_int(value):
            if isinstance(value, bool):
                return None
            try:
                return int(value) if value is not None else None
            except (TypeError, ValueError):
                return None

        def _opt_positive_int(value):
            number = _opt_int(value)
            return number if number is not None and number > 0 else None

        request = TaskPlanRequest(
            chat_id=(int(chat_id) if chat_id is not None else None),
            buyer_user_id=(int(buyer_user_id)
                           if buyer_user_id is not None else None),
            duration_seconds=duration_seconds,
            media_refs=tuple(dict(item) for item in (media_refs or ())
                             if isinstance(item, MappingABC)),
            selected_addressee_user_id=(
                int(selected_addressee_user_id)
                if selected_addressee_user_id is not None else None),
            selected_author_user_id=(
                int(selected_author_user_id)
                if selected_author_user_id is not None else None),
            reply_user_id=_opt_int(reply_data.get("user_id")),
            reply_message_id=_opt_int(reply_data.get("message_id")),
            reply_username=str(reply_data.get("username") or ""),
            reply_name=str(reply_data.get("name") or ""),
            thread_id=_opt_positive_int(thread_id))
        try:
            plan = await planner(order=request, text=text)
        except Exception as exc:      # noqa: BLE001 — typed outcomes pass on
            from services.shop_task_plan import PlanClarificationRequired
            if isinstance(exc, PlanClarificationRequired):
                raise
            logger.warning("[shop] pre-payment plan compile failed | chat=%s",
                           chat_id, exc_info=True)
            raise TaskPlanUnavailable(type(exc).__name__) from exc
        if not isinstance(plan, MappingABC) or not plan:
            raise TaskPlanUnavailable("task_plan_unavailable")
        return dict(plan)

    async def _task_target(self, product_key: ProductKey | str, *,
                           target, chat_id: int | None, user_id: int,
                           duration_seconds: int | None,
                           precompiled=None):
        """Freeze a pre-payment plan into the checkout target for a task.

        Without a configured planner the historical flow is kept unchanged
        (the paid effect still compiles/fails closed). With one, a missing
        parameter never reaches draft/quote/invoice: it asks first. A caller
        that already compiled before claiming the panel draft passes that
        exact plan here, so the claimed section never waits on the model.
        """
        from services.shop_task_plan import (
            CONTENT_QUESTION,
            PlanClarification,
            PlanClarificationRequired,
            TaskPlanUnavailable,
        )

        if product_key is not ProductKey.TASK:
            return target
        current = dict(target) if isinstance(target, MappingABC) else {}
        if _task_plan_present(current):
            return current
        if precompiled is not None:
            if not isinstance(precompiled, MappingABC) or not precompiled:
                raise TaskPlanUnavailable("task_plan_unavailable")
            current["plan"] = dict(precompiled)
            return current
        if self._task_planner is None:
            return target
        text = _task_text(current)
        if not text:
            raise PlanClarificationRequired(
                PlanClarification("content", CONTENT_QUESTION))
        plan = await self.compile_task_plan(
            chat_id=chat_id, text=text, duration_seconds=duration_seconds,
            buyer_user_id=user_id,
            media_refs=current.get("media_refs"),
            thread_id=current.get("thread_id"))
        current["plan"] = plan
        return current

    def _require_avatar_payload(self, order, context=None) -> None:
        """Avatar checkout must carry an image reference before payment."""
        if order.product_key is not ProductKey.AVATAR:
            return
        if self._checkout_preflight is not None:
            return          # preflight resolves and binds it
        target = getattr(context, "target", None) if context is not None else None
        if avatar_payload_present(target) or _avatar_quote_payload_present(order):
            return
        raise shop_catalog.OfferUnavailable(
            ProductKey.AVATAR.value,
            (shop_catalog.UnavailableReason.TARGET_UNAVAILABLE,))

    def _get(self, order_id: str) -> Order:
        order = self.orders.store.get(order_id)
        if order is None:
            from services.shop_orders import OrderNotFound
            raise OrderNotFound(order_id)
        return order

    def _atomic(self):
        if isinstance(self.orders.store, SQLiteShopStore):
            return self.orders.store.atomic()
        return contextlib.nullcontext()

    @staticmethod
    async def _store_call(target, op: str, /, *args, **kwargs):
        """Выполнить sync-запись/операцию заказа в worker-thread.

        Event loop не должен ждать single-writer gate/commit SQLite: иначе
        aiosqlite-транзакция основного соединения не успевает завершиться и
        сохраняется класс lock-контеншна. Семантика операций не меняется.
        """
        return await asyncio.to_thread(getattr(target, op), *args, **kwargs)

    async def _require_context(self, order: Order | None, *,
                               explicit: OfferContext | None = None
                               ) -> OfferContext:
        """Resolve real availability, or refuse. Never fabricate defaults.

        A paid Stars checkout needs slot/permission/vote/target/executor
        facts. The caller (UI/session slice) may supply them explicitly; once
        an invoice exists, pre-checkout has no caller context and must use a
        configured provider. Without either source the checkout fails closed:
        the default ``OfferContext`` is all-available, which would approve a
        payment we cannot honour.
        """
        if explicit is not None:
            return explicit
        if self.context_provider is None:
            raise PaymentConfigError(
                "real offer context is not configured; paid checkout is closed")
        if order is None:
            raise PaymentConfigError(
                "real offer context required to validate the order")
        value = self.context_provider(order)
        if hasattr(value, "__await__"):
            value = await value
        if value is None:
            raise PaymentConfigError("offer context provider returned no data")
        return value

    def _reverse_adjusted_for_order(self, order: Order | None,
                                    context: OfferContext, *,
                                    catalog: ShopCatalog,
                                    now: datetime | None = None
                                    ) -> OfferContext:
        """Apply the claims-owner reverse agreement for a frozen reverse quote.

        The provider context is ordinary (the live protected conflict); a
        reverse quote must carry the frozen reverse ``ConflictView`` at every
        consumer boundary (preview/confirm/invoice/pre-checkout/payment). This
        is the same helper the checkout and intake offer boundaries use; it
        never invents a second price or bypasses a protected claim.
        """
        if order is None:
            return context
        quote = order.quote
        if quote is None:
            return context
        terms = quote.terms if isinstance(quote.terms, Mapping) else {}
        replace = terms.get("replace")
        if not (isinstance(replace, MappingABC)
                and str(replace.get("kind") or "") == "moderation_reverse"):
            return context
        target = terms.get("params") or terms.get("target")
        return self.reverse_adjusted_context(
            context, product_key=quote.product_key,
            user_id=order.buyer_user_id, target=target,
            catalog=catalog, now=now)

    def _validate_offer_context(self, order: Order,
                                context: OfferContext,
                                catalog: ShopCatalog | None = None,
                                now: datetime | None = None) -> None:
        quote = order.quote
        if quote is None:
            raise PaymentStateError(order.order_id, "quote_required")
        active = catalog or self.catalog
        terms = quote.terms if isinstance(quote.terms, Mapping) else {}
        context = self._reverse_adjusted_for_order(
            order, context, catalog=active, now=now)
        active.assert_quote_scope(quote, context)
        offer = active.evaluate(
            quote.product_key, context,
            duration_seconds=quote.duration_seconds,
            # Carry the frozen stable tier id: an indefinite quote has
            # duration 0, so duration alone cannot select its tariff.
            tier_id=(terms.get("tier_id")
                     if isinstance(terms.get("tier_id"), str) else None),
            directives=quote.directives,
            indefinite=bool(quote.indefinite))
        if not offer.can_execute:
            raise shop_catalog.OfferUnavailable(
                quote.product_key.value, offer.reasons)
        self._assert_order_claims(order, catalog=catalog, now=now)

    def _assert_order_claims(self, order: Order,
                             now: datetime | None = None,
                             catalog: ShopCatalog | None = None) -> None:
        """Re-assert frozen claims against live rows (same store).

        Read-only; the auction lane executes a swap inside the payment
        transaction.  Here a stale/conflicting bid must fail before an
        invoice or activation, never be silently repriced.

        When the catalog is supplied, the current canonical commercial policy
        is also re-asserted for a reverse quote: a base-price/auction-factor
        change after the shown consent is a material change (owner §10/§19)
        and must not apply the frozen stale price.
        """
        try:
            shop_claims.assert_order_claims(
                order, self.orders.store,
                now=int(self._now(now).timestamp()))
        except shop_claims.ShopClaimError:
            logger.info("[shop] order claim check refused | order=%s",
                        getattr(order, "order_id", "-"))
            raise
        if catalog is not None:
            self._assert_reverse_material_current(order, catalog)

    def _assert_reverse_material_current(self, order: Order,
                                         catalog: ShopCatalog) -> None:
        """Recompute the current reverse price from live commercial policy.

        The reverse agreement freezes its base tariff and auction factor so
        the payment/effect path re-asserts the exact same set. A later change
        of either material input is still a new commercial condition: the
        confirmed money must be retained for a canonical refund instead of
        crediting the stale price (owner §10 material consent, §19 atomic
        replacement). The comparison uses the same pure price formula as the
        quote/payment agreement. A resolution error (unknown policy) still
        does not fabricate a refusal; a resolved but non-CONFIGURED/None
        price is refused below instead of being coerced to 0.
        """
        quote = order.quote
        if quote is None:
            return
        terms = quote.terms if isinstance(quote.terms, Mapping) else {}
        replace = terms.get("replace")
        if not (isinstance(replace, MappingABC)
                and str(replace.get("kind") or "") == "moderation_reverse"):
            return
        try:
            frozen_sum = int(replace.get("sum_bid_xtr"))
            frozen_quoted = int(replace.get("quoted_price_xtr"))
        except (TypeError, ValueError):
            return
        if frozen_sum < 0 or frozen_quoted < 0:
            return
        capability = str(replace.get("capability") or "")
        if not capability:
            return
        from services import shop_auction
        try:
            effective = catalog.effective(
                ProductKey.MODERATION, action_key=capability)
        except Exception:      # noqa: BLE001 — unknown policy: no refusal
            logger.info("[shop] reverse current policy unavailable | order=%s",
                        getattr(order, "order_id", "-"), exc_info=True)
            return
        # The canonical price-state contract: only a CONFIGURED price is a
        # real current material input (an explicit 0/NULL free value resolves
        # to CONFIGURED 0).  INVALID/MISSING must never be coerced to 0: with
        # an active bid that would reproduce the frozen quote and silently
        # credit the stale price.  An authorized admin bypass is explicitly
        # not tariff-priced (``required_price(admin=True) == 0``) and is
        # recognized from the canonical frozen authorization, so it stays
        # valid without a configured public price.
        authorized_admin = (
            bool(replace.get("admin"))
            or quote.authorization_source is AuthorizationSource.ADMIN_BYPASS)
        if (not authorized_admin
                and (effective.price_state
                     is not shop_catalog.PriceState.CONFIGURED
                     or effective.price_xtr is None)):
            logger.info("[shop] reverse current price unresolved | order=%s | "
                        "state=%s", getattr(order, "order_id", "-"),
                        getattr(effective.price_state, "value",
                                effective.price_state))
            raise shop_claims.ReplaceStale(
                shop_claims.REASON_BID_PRICE_STALE)
        current = shop_auction.required_price(
            tier_price_xtr=effective.price_xtr,
            active_bid_xtr=frozen_sum,
            factor_millis=shop_auction.factor_millis_for(catalog),
            holder_is_buyer=bool(replace.get("holder_is_buyer")),
            admin=authorized_admin)
        if (int(current) != int(frozen_quoted)
                or int(frozen_quoted) != int(quote.actual_price_xtr)):
            logger.info("[shop] reverse material policy changed | order=%s | "
                        "frozen=%s current=%s", order.order_id,
                        frozen_quoted, current)
            raise shop_claims.ReplaceStale(
                shop_claims.REASON_BID_PRICE_STALE)

    # --- SHOP-AUCTION-01: claim arbiter inside the payment transaction ---
    @staticmethod
    def _claim_bid_source(quote) -> str:
        from services import shop_auction
        source = getattr(quote, "authorization_source", None)
        value = str(getattr(source, "value", source) or "")
        if value == "admin_bypass":
            return shop_auction.BID_SOURCE_ADMIN
        if value == "stars" and int(getattr(quote, "actual_price_xtr", 0) or 0) > 0:
            return shop_auction.BID_SOURCE_STARS
        return shop_auction.BID_SOURCE_ZERO

    def _displaced_refund_check(self, replaced_order_id: str) -> bool:
        """Only a real Stars charge is refunded (owner §18)."""
        try:
            order = self.orders.store.get(replaced_order_id)
        except Exception:      # noqa: BLE001 — unknown payment = no refund
            return False
        if order is None or order.payment is None:
            return False
        if str(order.payment.currency or "") != shop_catalog.XTR_CURRENCY:
            return False
        return int(order.payment.amount_xtr or 0) > 0

    def _swap_claims_for_order(self, order: Order, *, now: datetime,
                               price_xtr: int | None = None,
                               bid_source: str | None = None,
                               catalog: ShopCatalog | None = None) -> int:
        """Apply the claim swap for a paid/free/admin order (same tx).

        MUST be called inside ``store.atomic()``: claim transition, new claim,
        replacement row, payment credit and ``mark_paid`` commit or roll back
        together.  A conflicting/stale claim raises, the transaction rolls
        back, and the existing confirmed-unmatched path refunds the charge.
        """
        from services import shop_auction
        store = self.orders.store
        if not isinstance(store, SQLiteShopStore):
            return 0
        quote = order.quote
        if quote is None or not isinstance(quote.terms, Mapping):
            return 0
        # Vote/moderation claims are owned by the vote lifecycle (a `pending`
        # protected row); the payment path must not fabricate a `held` claim
        # for them, or it would block its own vote and become displaceable.
        if quote.product_key in (ProductKey.PERSONALITY_VOTE,
                                 ProductKey.MODERATION):
            return 0
        try:
            specs = tuple(spec for spec in shop_claims.claim_specs_from_terms(
                quote.terms) if not spec.protected)
        except shop_claims.ShopClaimError:
            return 0
        if not specs:
            return 0
        moment = int(self._now(now).timestamp())
        keys = tuple(dict.fromkeys(spec.resource_key for spec in specs))
        # An expired row still occupies the partial unique index; natural end
        # is not a replacement and never refunds (owner §18).
        release_expired = getattr(store, "release_expired_claims", None)
        if callable(release_expired):
            for key in keys:
                release_expired(key, now=moment)
        live = tuple(store.live_claims(keys, now=moment))
        replace_terms = quote.terms.get("replace")
        if not isinstance(replace_terms, Mapping):
            replace_terms = None
        actual_price = (int(quote.actual_price_xtr)
                        if price_xtr is None else int(price_xtr))
        source = bid_source or self._claim_bid_source(quote)
        steps = shop_auction.build_swap_plan(
            specs, live, order_id=order.order_id,
            user_id=int(order.buyer_user_id), price_xtr=actual_price,
            bid_source=source,
            duration_seconds=int(quote.duration_seconds or 0),
            replace_terms=replace_terms,
            indefinite=bool(quote.terms.get("indefinite")),
            factor_millis=shop_auction.factor_millis_for(
                catalog or self.catalog),
            refund_check=self._displaced_refund_check, now=moment)
        applied = 0
        for step in steps:
            if step.displaced is not None:
                store.transition_claim(
                    step.displaced.resource_key,
                    step.displaced.holder_order_id,
                    expected_revision=int(step.displaced.revision),
                    expected_state=step.displaced.state.value,
                    new_state=shop_claims.ClaimState.RELEASED.value,
                    release_reason="superseded", now=moment)
            try:
                store.insert_claim(step.new_claim)
            except shop_claims.ClaimAlreadyExists:
                pass             # replayed payment: the row is already ours
            except shop_claims.ClaimStoreUnavailable:
                # pre-v59 database / plain store: the legacy slot stays
                # authoritative; the v59 migration owns the real schema.
                logger.warning("[shop] claim schema unavailable; legacy "
                               "slot path")
                return 0
            if step.replacement is not None:
                try:
                    store.insert_replacement(step.replacement)
                except shop_claims.ClaimConflict as exc:
                    if exc.reason != "replacement_already_exists":
                        raise
                except shop_claims.ClaimStoreUnavailable:
                    logger.warning("[shop] replacement schema unavailable; "
                                   "legacy slot path")
                    return 0
            applied += 1
        return applied

    @staticmethod
    def _assert_existing_order_compatible(existing, *, spec, user_id,
                                          chat_id) -> None:
        """Refuse an order id already owned by another buyer/chat/product."""
        if existing is None:
            return
        if (int(existing.buyer_user_id) != int(user_id)
                or existing.product_key != spec.key):
            raise PaymentStateError(existing.order_id, "order_owner_mismatch")
        if (existing.chat_id is not None and chat_id is not None
                and int(existing.chat_id) != int(chat_id)):
            raise PaymentStateError(existing.order_id, "order_scope_mismatch")

    def _reserve_moderation_restriction(
            self, *, spec, context, offer, order_id: str | None,
            now: datetime) -> str | None:
        """Atomically reserve the resulting per-target end before purchase.

        This is commerce serialization, not a second moderation executor: the
        existing executor still applies the native restriction. It makes two
        concurrent confirmations evaluate against the same already-owned future
        term instead of each buying a free extension from the same stale value.

        Returns the exact resource key this call reserved (``None`` when the
        serialization does not apply), so a later refusal can release only this
        call's target instead of every target that shares the order id.
        """
        if spec.key is not ProductKey.MODERATION:
            return None
        if not order_id:
            # Normal checkout always has a stable order id; a direct no-id
            # call has no idempotency key to own the reservation row.
            return None
        action = shop_catalog.moderation_pricing_action(
            shop_catalog.moderation_action_key(context.target))
        if shop_catalog.moderation_action_kind(action) != "duration":
            return None
        if offer.indefinite or offer.duration_seconds <= 0:
            return None
        if bool(getattr(context, "moderation_restriction_indefinite", False)):
            # A finite purchase cannot extend an already indefinite native
            # restriction; there is no meaningful finite end to reserve.
            return None
        remaining = context.moderation_remaining_seconds
        if remaining is None:
            return None
        store = self.orders.store
        reserve = getattr(store, "reserve_moderation_restriction", None)
        if not callable(reserve):
            return None
        existing = store.get(order_id)
        if existing is not None and existing.status in (
                OrderStatus.CANCELLED, OrderStatus.FAILED,
                OrderStatus.REFUNDED):
            release = getattr(store, "release_moderation_reservation", None)
            if callable(release):
                release(str(order_id))
        target = context.target if isinstance(context.target, Mapping) else {}
        try:
            user_id = int(target.get("target_user_id") or 0)
            chat_id = int(context.chat_id or 0)
        except (TypeError, ValueError):
            return None
        if not user_id or not chat_id:
            return None
        end = (int(now.timestamp()) + max(0, int(remaining))
               + int(offer.duration_seconds))
        key = shop_catalog.moderation_pricing_resource_key(
            chat_id, user_id, action)
        ok, existing = reserve(
            key, end, order_id=str(order_id or ""),
            now=int(now.timestamp()))
        if not ok:
            raise shop_catalog.OfferChanged(
                spec.key.value, f"restriction_reserved:{int(existing)}")
        return key

    def _release_moderation_reservation(
            self, order_id: str | None, *,
            resource_key: str | None = None) -> None:
        """Drop a reservation created for a checkout that did not happen."""
        if not order_id:
            return
        release = getattr(self.orders.store,
                          "release_moderation_reservation", None)
        if not callable(release):
            return
        try:
            if resource_key is not None:
                release(str(order_id), resource_key=str(resource_key))
            else:
                release(str(order_id))
        except Exception:      # noqa: BLE001 - never mask the real refusal
            logger.warning("[shop] moderation reservation release failed | "
                           "order=%s", order_id, exc_info=True)

    def _moderation_reservation_committed(
            self, order_id: str | None, resource_key: str) -> bool:
        """True only when the order really represents this exact purchase.

        ``begin_checkout`` alone is not acceptance: a Stars order whose invoice
        was never accepted, and a free order that was never authorized, give
        the buyer no service and must not keep a ghost accumulation term.  A
        reused/appeared order for another target must never keep the term that
        this call reserved for its own target.
        """
        if not order_id:
            return False
        try:
            order = self.orders.store.get(str(order_id))
        except Exception:      # noqa: BLE001 - unreadable means not accepted
            return False
        if order is None:
            return False
        if order.status is OrderStatus.AWAITING_PAYMENT:
            if not invoice_issued(order):
                return False
        elif order.status not in (OrderStatus.AUTHORIZED_UNPAID,
                                  OrderStatus.PAID, OrderStatus.EXECUTING,
                                  OrderStatus.DELIVERED):
            return False
        return self._order_moderation_resource_key(order) == str(resource_key)

    @staticmethod
    def _order_moderation_resource_key(order) -> str | None:
        """The reservation key the accepted order actually bought, if any."""
        quote = getattr(order, "quote", None)
        terms = quote.terms if quote is not None and isinstance(
            quote.terms, MappingABC) else {}
        params = terms.get("params") if isinstance(terms, MappingABC) else None
        if not isinstance(params, MappingABC):
            return None
        target_id = params.get("target_user_id")
        chat_id = params.get("chat_id")
        if chat_id in (None, ""):
            chat_id = (order.chat_id if order.chat_id is not None
                       else order.origin_chat_id)
        if target_id in (None, "") or chat_id in (None, ""):
            return None
        try:
            return shop_catalog.moderation_pricing_resource_key(
                int(chat_id), int(target_id),
                shop_catalog.moderation_action_key(params))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _assert_expected_bid(product_key, offer, expected_conflict,
                             expected_price_xtr: int | None,
                             expected_authorization:
                             Sequence[str] | None = None) -> None:
        """Refuse when the confirmed holder/bid/price/basis is no longer live."""
        if expected_authorization is not None:
            current = sorted(
                str(getattr(item, "value", item))
                for item in (offer.authorization_options or ()))
            if list(expected_authorization) != current:
                raise shop_catalog.OfferChanged(
                    product_key.value
                    if hasattr(product_key, "value") else str(product_key),
                    "authorization_changed")
        if expected_conflict is not None:
            fresh = offer.conflict
            if fresh is None:
                raise shop_catalog.OfferChanged(
                    product_key.value
                    if hasattr(product_key, "value") else str(product_key),
                    shop_claims.REASON_LIVE_CLAIM_MISSING)
            terms = shop_claims.replacement_terms(expected_conflict)
            ok, reason = shop_claims.replace_view_matches(terms, fresh)
            if not ok:
                raise shop_catalog.OfferChanged(
                    product_key.value
                    if hasattr(product_key, "value") else str(product_key),
                    reason)
            if (expected_conflict.required_xtr is not None
                    and fresh.required_xtr != expected_conflict.required_xtr):
                raise shop_catalog.OfferChanged(
                    product_key.value
                    if hasattr(product_key, "value") else str(product_key),
                    shop_claims.REASON_BID_PRICE_STALE)
            expected_agreement = getattr(expected_conflict, "agreement", None)
            if isinstance(expected_agreement, MappingABC):
                fresh_agreement = getattr(fresh, "agreement", None)
                if not isinstance(fresh_agreement, MappingABC):
                    raise shop_catalog.OfferChanged(
                        product_key.value
                        if hasattr(product_key, "value") else str(product_key),
                        shop_claims.REASON_LIVE_CLAIM_MISSING)
                ok, reason = shop_claims.reverse_agreement_matches(
                    expected_agreement, fresh_agreement)
                if not ok:
                    raise shop_catalog.OfferChanged(
                        product_key.value
                        if hasattr(product_key, "value") else str(product_key),
                        reason)
        if expected_price_xtr is not None:
            current = int(offer.price_xtr or 0)
            if current != int(expected_price_xtr):
                raise shop_catalog.OfferChanged(
                    product_key.value
                    if hasattr(product_key, "value") else str(product_key),
                    shop_claims.REASON_BID_PRICE_STALE)

    async def _context_for_product(self, product_key: ProductKey | str, *,                                   user_id: int, chat_id: int | None,
                                   duration_seconds: int | None = None,
                                   target=None,
                                   exclude_order_id: str | None = None
                                   ) -> OfferContext:
        """Реальный контекст витрины/checkout; без провайдера — отказ."""
        provider = self.context_provider
        if provider is None:
            raise PaymentConfigError(
                "real offer context is not configured; paid checkout is closed")
        builder = getattr(provider, "context_for_offer", None)
        if builder is None:
            raise PaymentConfigError(
                "offer context provider cannot build a pre-order context")
        value = builder(product_key, user_id=int(user_id), chat_id=chat_id,
                        duration_seconds=duration_seconds, target=target,
                        exclude_order_id=exclude_order_id)
        if hasattr(value, "__await__"):
            value = await value
        if value is None:
            raise PaymentConfigError("offer context provider returned no data")
        return value

    def reverse_adjusted_context(
            self, context: OfferContext, *, product_key,
            user_id: int, target=None, catalog=None,
            now: datetime | None = None) -> OfferContext:
        """Apply the claims-owner reverse agreement view (owner §5).

        Consumer boundary only: the frozen API builds the agreement and the
        reverse ``ConflictView``; this method never invents a second policy or
        bypasses a protected claim. It applies only when every live claim on
        the target is an eligible held shop contribution for the lifted
        capability; a pending/rejected vote or another live restriction keeps
        the ordinary blocked conflict.
        """
        if catalog is None:
            return context
        try:
            spec = catalog.get_spec(product_key)
        except Exception:      # noqa: BLE001 — unknown product = no reverse
            return context
        if getattr(spec, "key", None) is not ProductKey.MODERATION:
            return context
        if not isinstance(target, MappingABC):
            return context
        capability = shop_catalog.moderation_action_key(target)
        lifted = shop_claims.reverse_moderation_capability(capability)
        if not lifted:
            return context
        try:
            target_user_id = int(target.get("target_user_id"))
        except (TypeError, ValueError):
            return context
        chat_id = context.chat_id
        if chat_id is None:
            return context
        store = self.orders.store
        reader = getattr(store, "live_claims", None)
        if not callable(reader):
            return context
        moment = int(self._now(now).timestamp())
        try:
            key = shop_claims.moderation_key(chat_id, target_user_id)
            live = tuple(reader((key,), now=moment))
        except Exception:      # noqa: BLE001 — unknown live state = ordinary
            return context

        def eligible(claim) -> bool:
            return (
                claim.state is shop_claims.ClaimState.HELD
                and claim.mode is shop_claims.ClaimMode.SHARED
                and claim.value.get("kind") == "moderation_contribution"
                and claim.value.get("capability") == lifted)

        if not any(eligible(claim) for claim in live):
            return context
        if any(not eligible(claim) for claim in live):
            # Pending/rejected vote or another live restriction: keep the
            # ordinary protected conflict. The reverse must not lift it.
            return context
        try:
            effective = catalog.effective(ProductKey.MODERATION,
                                          action_key=capability)
            from services import shop_auction
            factor = shop_auction.factor_millis_for(catalog)
            admin = bool(context.viewer and context.viewer.has_global_bypass)
            agreement = shop_claims.moderation_reverse_terms(
                live, chat_id=chat_id, target_user_id=target_user_id,
                capability=capability, requester_user_id=int(user_id),
                base_price_xtr=effective.price_xtr,
                factor_millis=factor, admin=admin, now=moment)
            view = shop_claims.reverse_conflict_view(
                (), live, reverse_terms=agreement, now=moment)
        except shop_claims.ShopClaimError:
            return context
        except Exception:      # noqa: BLE001 — no agreement = ordinary conflict
            logger.info("[shop] reverse agreement unavailable", exc_info=True)
            return context
        return replace(context, conflict=view)

    async def list_offers(self, *, user_id: int, chat_id: int | None,
                          now: datetime | None = None) -> list[ShopProductOffer]:
        """Витрина из реального каталога/контекста, без фейковых цен."""
        del now
        if self.context_provider is None:
            raise PaymentConfigError(
                "real offer context is not configured; shop is closed")
        views: list[ShopProductOffer] = []
        catalog = await self.catalog_for(chat_id)
        for spec in catalog.products:
            effective = catalog.effective(spec.key)
            # Offer every administratively enabled tariff so the surface can
            # explain a real per-tier reason. A tariff whose executor cannot
            # represent it (e.g. indefinite) is included here but carries
            # ``can_purchase=False``; buttons are only built for purchasable
            # offers. Free mode ignores the saved tariff grid (any supported
            # term is allowed), so the surface gets one canonical free offer
            # and never advertises saved paid tiers as active choices.
            if effective.pricing_mode is PricingMode.FREE:
                durations = [None]
            else:
                tiers = tuple(t for t in effective.tiers if t.is_purchasable)
                durations = (list(tiers) or [None])
            offers: list[Offer] = []
            error: str | None = None
            owner_privilege = False
            for tier in durations:
                try:
                    # SHOP-AUCTION-01: the claim view (holder + auction price)
                    # depends on the chosen term, so the context is built per
                    # tier instead of once per product.
                    duration = None if tier is None else tier.duration_seconds
                    context = await self._context_for_product(
                        spec.key, user_id=user_id, chat_id=chat_id,
                        duration_seconds=duration)
                    viewer = getattr(context, "viewer", None)
                    if viewer is not None and getattr(
                            viewer, "has_global_bypass", False):
                        owner_privilege = True
                except Exception as exc:      # noqa: BLE001 — товар витрины
                    error = exc.__class__.__name__
                    continue
                try:
                    offers.append(catalog.evaluate(
                        spec.key, context, duration_seconds=duration,
                        tier_id=(tier.tier_id if tier is not None else None)))
                except Exception as exc:      # noqa: BLE001
                    logger.info("[shop] offer evaluation failed | product=%s | "
                                "reason=%s", spec.key.value,
                                exc.__class__.__name__)
            moderation_info = None
            if spec.key is ProductKey.MODERATION:
                from services.shop_commercial_display import (
                    moderation_action_views,
                )
                moderation_info = {
                    "actions": moderation_action_views(
                        catalog, owner_privilege=owner_privilege),
                }
            views.append(ShopProductOffer(
                spec, effective, tuple(offers), error=error,
                moderation=moderation_info))
        return views

    async def start_purchase(self, product_key: ProductKey | str, *,
                             user_id: int, chat_id: int | None,
                             duration_seconds: int | None = None,
                             tier_id: str | None = None,
                             target=None,
                             expected_conflict=None,
                             expected_price_xtr: int | None = None,
                             expected_authorization: Sequence[str] | None = None,
                             expected_restriction_revision:
                             int | None = None,
                             indefinite: bool = False,
                             task_plan=None,
                             vote_policy: Mapping[str, Any] | None = None,
                             checkout_confirmation:
                             Mapping[str, Any] | None = None,
                             claim_guard: Callable[[], bool] | None = None,
                             order_id: str | None = None,
                             now: datetime | None = None) -> PurchaseResult:
        """Явный checkout из чата: quote -> invoice или authorized_unpaid.

        Контекст реальный; неисполнимый/недоступный товар не выставляет счёт.

        SHOP-AUCTION-01: ``expected_conflict``/``expected_price_xtr`` are the
        exact holder/bid/price the user confirmed.  When they no longer match
        live state the checkout is refused before any order/invoice so a
        stale bid is re-confirmed instead of charged (owner §16/§19).

        ``claim_guard`` is the synchronous fencing check for a panel/intake
        confirm generation.  It runs immediately before any order is created
        and must be cheap and non-blocking (a durable read); a stale worker
        whose claim was released/replaced by another confirm or cancel is
        refused before it can create an order/invoice/effect.

        ``order_id`` is the durable idempotency key of the checkout
        (derived from the panel draft/intake session).  If an interrupted
        attempt already created a DRAFT/QUOTED order, this call resumes that
        exact order instead of creating a second one; the caller links the
        returned order id afterwards.
        """
        spec = self.catalog.get_spec(product_key)
        self._require_execution_available()
        if spec.scope is ProductScope.CHAT and chat_id is None:
            raise shop_catalog.OfferUnavailable(
                spec.key.value, (shop_catalog.UnavailableReason.INVALID_SCOPE,))
        # SHOP-PREPAY-CLARIFY-01: a purchased task's typed plan is compiled
        # before any draft/quote/invoice. A missing user parameter is asked in
        # the panel; only a real plan is frozen into the quote.
        target = await self._task_target(
            spec.key, target=target, chat_id=chat_id, user_id=user_id,
            duration_seconds=duration_seconds, precompiled=task_plan)
        # The open-ended term is an explicit typed plan marker only. A missing
        # or zero ``duration_seconds`` never means indefinite (ordinary one-off
        # tasks use 0), and the source text is never inspected here.
        plan_for_term = (task_plan if isinstance(task_plan, MappingABC)
                         else (target.get("plan")
                               if isinstance(target, MappingABC) else None))
        # The open-ended term marker can arrive from more than one
        # authoritative source: an explicit caller flag (the staged moderation
        # intake), the typed task plan (the calendar panel), or the typed
        # target params. Honour all of them; otherwise an explicit indefinite
        # ban reaches the pricing boundary as a finite tariff and the frozen
        # confirm price no longer matches.
        plan_indefinite = bool(
            isinstance(plan_for_term, MappingABC)
            and plan_for_term.get("indefinite"))
        target_indefinite = bool(
            isinstance(target, MappingABC) and target.get("indefinite"))
        indefinite = bool(indefinite or plan_indefinite or target_indefinite)
        if indefinite and _task_plan_indefinite_conflict(plan_for_term):
            # Contradictory explicit term: refuse before draft/quote/invoice.
            raise shop_catalog.OfferUnavailable(
                spec.key.value,
                (shop_catalog.UnavailableReason.INVALID_DURATION,))
        moment = self._now(now)
        catalog = await self.catalog_for(chat_id)
        context = await self._context_for_product(
            spec.key, user_id=user_id, chat_id=chat_id,
            duration_seconds=duration_seconds, target=target,
            exclude_order_id=order_id)
        context = self.reverse_adjusted_context(
            context, product_key=spec.key, user_id=user_id,
            target=target, catalog=catalog, now=now)
        if vote_policy is not None:
            # The intake froze this record before the card was confirmed; the
            # quote carries it so the executor/lifecycle cannot re-plan.
            context = replace(context, vote_policy=dict(vote_policy))
        if checkout_confirmation is not None:
            # Non-material metadata: the confirmed card revision/action is
            # durable on the order and can be verified when a continuation
            # resumes after confirmation.
            context = replace(context,
                              checkout_confirmation=dict(checkout_confirmation))
        offer = catalog.evaluate(
            spec.key, context, duration_seconds=duration_seconds,
            tier_id=tier_id, indefinite=bool(indefinite))
        if (expected_restriction_revision is not None
                and spec.key is ProductKey.MODERATION
                and offer.restriction_revision is not None
                and int(offer.restriction_revision)
                != int(expected_restriction_revision)):
            raise shop_catalog.OfferChanged(
                spec.key.value, "restriction_changed")
        self._assert_expected_bid(spec.key, offer, expected_conflict,
                                  expected_price_xtr, expected_authorization)
        if not offer.can_purchase:
            raise shop_catalog.OfferUnavailable(spec.key.value, offer.reasons)
        # F2: a periodic plan that fit when the card was shown can lose a slot
        # while the buyer is confirming. Refuse before any order/invoice so an
        # unreachable schedule is re-confirmed, never charged; the
        # post-payment materialization check remains the fail-closed backstop.
        checked_plan = plan_for_term
        if not isinstance(checked_plan, MappingABC) \
                and isinstance(target, MappingABC) \
                and _task_plan_present(target):
            checked_plan = target
        schedule_gap = (None if indefinite else
                        _task_schedule_gap(checked_plan,
                                           now=int(moment.timestamp())))
        if schedule_gap is not None:
            promised, available = schedule_gap
            logger.info("[shop] task schedule unreachable before checkout | "
                        "product=%s | promised=%s | available=%s",
                        spec.key.value, promised, available)
            raise TaskScheduleUnreachable(
                spec.key.value, promised=promised, available=available)
        # An incompatible existing order must be refused before this call
        # reserves anything: the reservation key belongs to the *new* target,
        # while the order id may already belong to another buyer/target's
        # accepted purchase.  Reserving first would either create a phantom
        # term for the wrong target or risk deleting the accepted one.
        self._assert_existing_order_compatible(
            self.orders.store.get(order_id) if order_id else None,
            spec=spec, user_id=user_id, chat_id=chat_id)
        # Durable per-target serialization of accumulation: the native
        # restriction is applied asynchronously, so a second confirmed purchase
        # must observe the first purchase's reserved interval end before it is
        # priced. The reservation is created before any order/invoice exists.
        reserved = await asyncio.to_thread(
            self._reserve_moderation_restriction,
            spec=spec, context=context, offer=offer, order_id=order_id,
            now=moment)
        # No refusal/error after this point may leave the reservation
        # behind: a phantom term inflates the next honest quote and
        # blocks competitors for a purchase that never existed. The same
        # failure boundary releases the durable order/product state of an
        # attempt that never produced an invoice or an authorization.
        attempt_order_id: str | None = None
        try:
            # The checkout claim is the one winner for this generation.  The
            # fence runs after every await and immediately before the first
            # durable order write/read, so a stale executor cannot create or
            # resurrect an order after cancel/recovery.
            if claim_guard is not None and not claim_guard():
                raise PurchaseClaimLost()
            # The stable checkout id makes order creation+recovery idempotent:
            # an interrupted attempt that already inserted DRAFT/QUOTED is
            # resumed, never duplicated.  A non-resumable existing status is
            # refused and the caller can report/link the real order.
            existing = (self.orders.store.get(order_id)
                        if order_id else None)
            if existing is not None:
                self._assert_existing_order_compatible(
                    existing, spec=spec, user_id=user_id, chat_id=chat_id)
                if existing.status not in (OrderStatus.DRAFT,
                                           OrderStatus.QUOTED):
                    raise PaymentStateError(order_id, "order_not_resumable")
                # From here the row is this buyer's own resumable attempt; a
                # later failure may release exactly this attempt.
                attempt_order_id = existing.order_id
                if existing.status is OrderStatus.QUOTED \
                        and existing.quote is not None:
                    # Never replay a frozen quote for different material.  Build
                    # the current prospective quote without persisting it and
                    # compare the exact confirmed content (description/plan/
                    # target/term/price/conflict).  A mismatch cancels the old
                    # un-invoiced quote and requires a truthful re-confirm.
                    frozen_terms = existing.quote.terms if isinstance(
                        existing.quote.terms, MappingABC) else {}
                    comparison_tier = tier_id or frozen_terms.get("tier_id")
                    comparison_duration = (
                        None if indefinite else
                        (duration_seconds
                         if duration_seconds is not None
                         else existing.quote.duration_seconds))
                    try:
                        prospective = catalog.build_quote(
                            spec.key, context, buyer_user_id=int(user_id),
                            duration_seconds=comparison_duration,
                            tier_id=comparison_tier,
                            revision=existing.draft_revision + 1,
                            quote_id=existing.order_id, now=moment,
                            indefinite=bool(indefinite))
                    except Exception:      # noqa: BLE001 — unavailable = no resume
                        raise StaleCheckoutMaterial() from None
                    if _quote_material(prospective) \
                            != _quote_material(existing.quote):
                        try:
                            await self._store_call(
                                self.orders, "cancel", existing.order_id,
                                expected_version=existing.version,
                                idempotency_key=(
                                    "shop-material-change:"
                                    f"{existing.order_id}:{existing.version}"),
                                reason="checkout_material_changed",
                                now=moment)
                        except Exception:      # noqa: BLE001 — report stale anyway
                            logger.warning(
                                "[shop] stale quote cancel failed | order=%s",
                                existing.order_id, exc_info=True)
                        raise StaleCheckoutMaterial()
                draft = existing
            else:
                # The quote boundary uses the same server-resolved ADMIN_BYPASS
                # contract as evaluate(): payment is waived, execution checks stay.
                draft = await self._store_call(
                    self.orders, "create_draft",
                    buyer_user_id=int(user_id), product_key=spec.key,
                    chat_id=chat_id, order_id=order_id, now=moment)
            attempt_order_id = draft.order_id
            quoted = await self._store_call(
                self.orders, "freeze_quote",
                draft.order_id, context=context,
                expected_version=draft.version,
                idempotency_key=f"shop-quote:{draft.order_id}",
                duration_seconds=duration_seconds, tier_id=tier_id,
                indefinite=bool(indefinite), now=moment,
                catalog=catalog)
            self._require_avatar_payload(quoted, context)
            await self._run_checkout_preflight(quoted, context)
            checkout = await self._store_call(
                self.orders, "begin_checkout",
                quoted.order_id, expected_version=quoted.version,
                idempotency_key=f"shop-checkout:{draft.order_id}", now=moment)
            quote = checkout.quote
            if quote is None:
                raise PaymentStateError(checkout.order_id, "quote_required")
            if quote.requires_stars:
                invoice = await self.create_invoice(
                    checkout.order_id, context=context,
                    expected_version=checkout.version,
                    idempotency_key=f"shop-invoice:{checkout.order_id}",
                    send=True, now=moment)
                return PurchaseResult(order=invoice.order, offer=offer,
                                      invoice=invoice)
            admin_mode = (
                quote.authorization_source is AuthorizationSource.ADMIN_BYPASS)
            # The frozen free/paid basis must still be live at the moment the free
            # execution is authorized. A revoked owner-free privilege or a changed
            # free-upto/current restriction is a new commercial condition, not a
            # silent free run.
            fresh = catalog.quote_freshness(quote, context=context)
            if not fresh.is_current:
                try:
                    await self._store_call(
                        self.orders, "cancel",
                        checkout.order_id, expected_version=checkout.version,
                        idempotency_key=f"shop-free-stale:{checkout.order_id}",
                        reason="checkout_commercial_changed", now=moment)
                except Exception:      # noqa: BLE001 - report stale anyway
                    logger.warning("[shop] stale free quote cancel failed | "
                                   "order=%s", checkout.order_id, exc_info=True)
                if fresh.price_matches and fresh.authorization_matches:
                    raise QuoteStaleError(
                        checkout.order_id,
                        ",".join(r.value for r in fresh.reasons)
                        or "configuration_changed")
                current = catalog.evaluate(
                    spec.key, context,
                    duration_seconds=(0 if quote.indefinite
                                      else quote.duration_seconds),
                    tier_id=quote.terms.get("tier_id")
                    if isinstance(quote.terms, Mapping) else None,
                    directives=quote.directives,
                    indefinite=bool(quote.indefinite))
                raise PriceChangedError(
                    checkout.order_id, quote.list_price_xtr,
                    current.effective_price_xtr)
            result = await self.authorize_free(
                checkout.order_id, user_id=int(user_id),
                expected_version=checkout.version,
                idempotency_key=f"shop-free:{checkout.order_id}",
                admin_mode=admin_mode, now=moment)
            return PurchaseResult(order=result.order, offer=offer,
                                  free_result=result)
        except BaseException as exc:
            if reserved and not await asyncio.to_thread(
                    self._moderation_reservation_committed,
                    order_id, reserved):
                await asyncio.to_thread(
                    self._release_moderation_reservation,
                    order_id, resource_key=reserved)
            # Only a real failure (not task cancellation/shutdown) releases the
            # durable side effects; a cancelled worker keeps its attempt
            # resumable, and the caller's recovery path owns it.
            if isinstance(exc, Exception):
                await self._release_unconfirmed_checkout(
                    attempt_order_id, reason="checkout_failed", now=moment)
            raise

    # --- invoice --------------------------------------------------------
    def _cancel_unconfirmed_order(self, order_id: str, *,
                                  reason: str = "checkout_failed",
                                  now: datetime | None = None,
                                  released: bool = False) -> None:
        """Drop an attempt that never produced an invoice or an authorization.

        ``begin_checkout`` is not payment: if the invoice transport fails
        before it returns a link, the order must not stay
        ``awaiting_payment`` (which would show «Ожидаю оплату»). A recorded
        payment, the durable invoice-sent marker and
        authorized/paid/executing/delivered/refunded orders are never
        cancelled.

        A draft/quote stays resumable on purpose (the buyer may retry the same
        offer), unless the product already released the session that owned it
        (``released``): then the stable id can never be resumed and the row
        must become terminal too.
        """
        try:
            current = self.orders.store.get(order_id)
        except Exception:      # noqa: BLE001 - cleanup is best-effort
            return
        if current is None:
            return
        if current.payment is not None or invoice_issued(current):
            return
        if current.status is OrderStatus.AWAITING_PAYMENT:
            pass
        elif current.status in (OrderStatus.DRAFT, OrderStatus.QUOTED) \
                and released:
            pass
        else:
            return
        try:
            self.orders.cancel(
                order_id, expected_version=current.version,
                idempotency_key=f"shop-checkout-failed:{order_id}",
                reason=reason, now=self._now(now))
        except Exception:      # noqa: BLE001 - never mask the transport error
            logger.warning("[shop] unconfirmed checkout cleanup skipped | "
                           "order=%s", order_id, exc_info=True)

    async def _release_unconfirmed_checkout(self, order_id: str | None, *,
                                            reason: str,
                                            now: datetime | None = None,
                                            user_id: int | None = None) -> None:
        """Release every side effect of a checkout attempt that failed.

        One call site contract for chat, web, panel, free and admin paths: the
        order row must not stay awaiting and the owning product must cancel its
        own session/slot. Nothing confirmed is touched. ``user_id`` restricts
        the release to the buyer's own attempt, so a foreign order id can
        never be cancelled by a failed call.
        """
        if not order_id:
            return
        if user_id is not None:
            try:
                current = self.orders.store.get(str(order_id))
            except Exception:      # noqa: BLE001 - cleanup is best-effort
                return
            if current is None or int(current.buyer_user_id) != int(user_id):
                return
        try:
            await self.abandon_checkout(str(order_id), reason=reason, now=now)
        except Exception:      # noqa: BLE001 - cleanup never masks the cause
            logger.warning("[shop] unconfirmed checkout release failed | "
                           "order=%s", order_id, exc_info=True)

    async def create_invoice(self, order_id: str, *, context: OfferContext,
                             expected_version: int, idempotency_key: str,
                             title: str | None = None,
                             description: str | None = None,
                             send: bool = False,
                             now: datetime | None = None) -> InvoiceCreationResult:
        secret = self._require_secret()
        self._require_execution_available()
        if context is None:
            # No fabricated all-available default: without real facts the
            # paid checkout must not open.
            raise PaymentConfigError(
                "real offer context required for a paid invoice")
        order = self._get(order_id)
        # Entry-point parity (F2): a quote frozen by the web/Mini App path
        # must not become an invoice when its schedule can no longer fit.
        # This refusal is not a failed invoice attempt: it runs before the
        # checkout try below, so the order and its version stay unchanged and
        # the buyer can re-confirm an updated schedule (calendar review
        # F2-M1). The release boundary inside the try is only for an invoice
        # attempt that already started.
        _assert_task_schedule_reachable(order, now=self._now(now))
        try:
            commerce_chat = (order.quote.commerce_chat_id
                             if order.quote else None)
            if commerce_chat is None:
                commerce_chat = order.chat_id or order.origin_chat_id
            catalog = await self.catalog_for(commerce_chat)
            if order.quote is not None:
                # Refuse before the quote transitions: an unavailable slot/
                # permission/target must not mutate the order into checkout.
                self._validate_offer_context(order, context, catalog)
            self._require_avatar_payload(order, context)
            await self._run_checkout_preflight(order, context)
            if order.status is OrderStatus.QUOTED:
                order = await self._store_call(
                    self.orders, "begin_checkout",
                    order.order_id, expected_version=expected_version,
                    idempotency_key=idempotency_key, now=self._now(now))
            if order.status is not OrderStatus.AWAITING_PAYMENT \
                    or order.quote is None:
                raise PaymentStateError(order_id, "checkout_required")
            quote = order.quote
            if (quote.authorization_source is not AuthorizationSource.STARS
                    or quote.actual_price_xtr <= 0):
                raise NoInvoiceRequired(quote.authorization_source.value)
            # Real availability at invoice creation: disabled/unpermitted/
            # occupied slot, missing vote or target, unavailable executor block
            # the Stars invoice before money can move.
            self._validate_offer_context(order, context, catalog)
            fresh = catalog.quote_freshness(quote, context=context)
            if not fresh.is_current:
                if fresh.reasons:
                    raise QuoteStaleError(
                        order.order_id,
                        ",".join(r.value for r in fresh.reasons))
                params = (quote.terms or {}).get("params") \
                    if isinstance(quote.terms, Mapping) else None
                action_key = shop_catalog.moderation_action_key(
                    params if isinstance(params, Mapping) else None)
                current = catalog.price_for_duration(
                    quote.product_key, quote.duration_seconds,
                    action_key=action_key)
                raise PriceChangedError(order.order_id, quote.list_price_xtr,
                                        current)
            payload = encode_invoice_payload(
                order_id=order.order_id, nonce=quote.nonce,
                amount_xtr=quote.actual_price_xtr, secret=secret)
            label = title or self.catalog.get_spec(quote.product_key).title
            text = description or (
                f"{label}: {quote.duration_seconds // 3600} ч."
                if quote.duration_seconds >= 3600 else label)
            from aiogram.types import LabeledPrice
            prices = [LabeledPrice(label=label, amount=quote.actual_price_xtr)]
            kwargs = dict(title=label, description=text, payload=payload,
                          provider_token="", currency="XTR", prices=prices)
            if send:
                # sendInvoice has no ephemeral/observer transport: it is only
                # ever sent to the buyer's private chat, never to the group.
                invoice = await self.bot.send_invoice(
                    chat_id=int(order.buyer_user_id), **kwargs)
            else:
                invoice = await self.bot.create_invoice_link(**kwargs)
            if not _invoice_is_deliverable(invoice):
                # Telegram answered without raising but produced no payable
                # invoice. Recording ``invoice_sent`` here would leave the
                # order in «Ожидаю оплату» with nothing to open (web
                # ``invoice_link: null``, chat promise without an invoice).
                raise PaymentStateError(order.order_id,
                                        "invoice_not_returned")
        except NoInvoiceRequired:
            # Not an invoice failure: the caller asked for an invoice on a
            # free/admin order. Leave its state untouched.
            raise
        except Exception:
            # A checkout that never produced a payable invoice must not stay
            # in ``awaiting_payment`` ("Ожидаю оплату"). A recorded payment or
            # invoice-sent marker is preserved by the helper; the owning
            # product releases its own session/slot through the abort hook.
            await self.abandon_checkout(order.order_id,
                                        reason="invoice_failed", now=now)
            raise
        if send:
            marked = await self._store_call(
                self.orders, "record_invoice_sent",
                order.order_id, expected_version=order.version,
                idempotency_key=invoice_sent_key(order.order_id),
                now=self._now(now))
        else:
            marked = await self._store_call(
                self.orders, "record_invoice_ready",
                order.order_id, expected_version=order.version,
                idempotency_key=invoice_ready_key(order.order_id),
                invoice_link=str(invoice), now=self._now(now))
        return InvoiceCreationResult(order=marked, payload=payload,
                                     amount_xtr=quote.actual_price_xtr,
                                     invoice=invoice, sent=bool(send))

    # --- pre-checkout ---------------------------------------------------
    async def handle_pre_checkout(self, *, query_id: str, payer_user_id: int,
                                  currency: str, total_amount: int,
                                  invoice_payload: str,
                                  context: OfferContext | None = None,
                                  now: datetime | None = None) -> PreCheckoutResult:
        order_id: str | None = None
        try:
            secret = self._require_secret()
            self._require_execution_available()
            payload = decode_invoice_payload(invoice_payload, secret=secret)
            order_id = payload.order_id
            order = self.orders.store.get(order_id)
            context = await self._require_context(
                order, explicit=context)
            commerce_chat = (order.quote.commerce_chat_id
                            if order.quote is not None else None)
            if commerce_chat is None and order is not None:
                commerce_chat = order.chat_id or order.origin_chat_id
            catalog = await self.catalog_for(commerce_chat)
            # The reverse quote's provider context is the ordinary protected
            # conflict; the validator must see the frozen reverse agreement
            # exactly like start_purchase/create_invoice (owner §5/§19).
            context = self._reverse_adjusted_for_order(
                order, context, catalog=catalog, now=now)
            from services.stars_payments import PreCheckoutRequest
            request = PreCheckoutRequest(
                pre_checkout_query_id=query_id, payer_user_id=int(payer_user_id),
                currency=currency, total_amount=total_amount,
                invoice_payload=invoice_payload)
            validate_pre_checkout(
                request, order=order,
                catalog=catalog,
                secret=secret, context=context, now=self._now(now))
            self._assert_order_claims(order, now=now, catalog=catalog)
        except PaymentConfigError as exc:
            await self._answer_pre_checkout(query_id, False,
                                            "Оплата временно недоступна")
            return PreCheckoutResult(False, order_id, exc.__class__.__name__)
        except Exception as exc:      # noqa: BLE001 — always answer Telegram
            reason = exc.__class__.__name__
            await self._answer_pre_checkout(
                query_id, False, _precheckout_message(exc))
            logger.info("[shop] pre-checkout rejected | order=%s | reason=%s",
                        order_id, reason)
            return PreCheckoutResult(False, order_id, reason)
        await self._answer_pre_checkout(query_id, True)
        return PreCheckoutResult(True, order_id)

    async def _answer_pre_checkout(self, query_id: str, ok: bool,
                                   error_message: str | None = None) -> None:
        kwargs: dict[str, Any] = {"ok": ok}
        if error_message:
            kwargs["error_message"] = error_message[:200]
        await self.bot.answer_pre_checkout_query(query_id, **kwargs)

    # --- successful_payment --------------------------------------------
    async def handle_successful_payment(
            self, *, payer_user_id: int, chat_id: int | None,
            currency: str, total_amount: int, invoice_payload: str,
            charge_id: str, provider_charge_id: str | None = None,
            paid_at: datetime | None = None,
            now: datetime | None = None) -> PaymentHandlingResult:
        store = self.orders.store
        charge = str(charge_id or "")
        payment = SuccessfulPaymentData(
            payer_user_id=int(payer_user_id), currency=currency,
            total_amount=int(total_amount), invoice_payload=invoice_payload,
            telegram_payment_charge_id=charge,
            provider_payment_charge_id=provider_charge_id, paid_at=paid_at)
        moment = self._now(now or paid_at)

        try:
            secret = self._require_secret()
        except PaymentConfigError:
            # A missing/short payload secret must not drop confirmed money.
            # The charge/payer/amount from Telegram are enough to persist an
            # orphan fact and refund it; only order activation is impossible.
            logger.warning("[shop] payload secret unavailable on confirmed "
                           "payment; recording orphan + refund")
            try:
                existing = self._existing_charge_fact(store, charge)
            except _ChargeFactReadError:
                return self._charge_lookup_failure(None, charge)
            if existing is not None:
                return self._existing_charge_result(existing, order=None)
            return await asyncio.to_thread(
                self._record_confirmed_unmatched,
                order=None, payment=payment,
                reason="payload_secret_unavailable")

        try:
            payload = decode_invoice_payload(invoice_payload, secret=secret)
        except PaymentError as exc:
            logger.warning("[shop] payment payload rejected | reason=%s",
                           exc.__class__.__name__)
            # The backend already confirmed money for this charge. Never
            # drop it just because the payload/secret/quote cannot be
            # verified: persist the financial fact and queue a full refund.
            try:
                existing = self._existing_charge_fact(store, charge)
            except _ChargeFactReadError:
                return self._charge_lookup_failure(None, charge)
            if existing is not None:
                if existing.kind is LedgerKind.PAYMENT_CREDIT:
                    # The charge is already accepted, but this update cannot
                    # prove the frozen order/nonce/amount linkage because its
                    # payload failed signature validation. Never issue an
                    # ActionGrant or enqueue work from unverified identity;
                    # the accepted payment fact itself stays untouched.
                    owner = store.get(existing.order_id)
                    logger.warning(
                        "[shop] accepted charge with unverified payload "
                        "refused | order=%s | charge=%s",
                        existing.order_id, charge)
                    return PaymentHandlingResult(
                        "duplicate_replay", owner, durable=True,
                        notify=False,
                        reason="accepted_charge_payload_unverified")
                return self._existing_charge_result(existing, order=None)
            return await asyncio.to_thread(
                self._record_confirmed_unmatched,
                order=None, payment=payment,
                reason=exc.__class__.__name__)

        order = store.get(payload.order_id)
        if order is None:
            try:
                existing = self._existing_charge_fact(store, charge)
            except _ChargeFactReadError:
                return self._charge_lookup_failure(None, charge)
            if existing is not None:
                return self._existing_charge_result(existing, order=None)
            # Valid signature but no order row: still a real confirmed
            # charge. Persist it with a synthetic order id so the payer and
            # amount survive for refundStarPayment.
            return await asyncio.to_thread(
                self._record_confirmed_unmatched,
                order=None, payment=payment, reason="order_not_found")

        if isinstance(store, SQLiteShopStore):
            other = store.find_by_charge(charge)
            if other is not None and other.order_id != order.order_id:
                # Charge already bound to a delivered order: this is a
                # replayed update with a foreign payload, not a second
                # payment. Refunding it would return money for a delivered
                # order, so durable audit + manual review only.
                entry = LedgerEntry(
                    entry_id=uuid.uuid4().hex,
                    kind=LedgerKind.DUPLICATE_CHARGE,
                    order_id=order.order_id, charge_id=charge,
                    amount_xtr=int(total_amount), balance_effect_xtr=0,
                    idempotency_key=f"duplicate:{order.order_id}:{charge}",
                    created_at=moment, requires_refund=False,
                    note="charge already bound to another shop order; no "
                         "second effect, manual review")
                await self._store_call(self.ledger, "append", entry)
                return PaymentHandlingResult(
                    "duplicate_replay", order, durable=True, notify=False,
                    reason="charge_bound_to_another_order")

        # Canonical accepted-charge identity. The same charge id already
        # accepted for this order is never new money: validate the duplicate
        # against the durable payment fact and answer idempotently. A
        # malformed duplicate must produce no ledger/outbox/refund/job/order
        # change at all; it must never fall into the unmatched-charge path.
        if self._accepted_charge_identity_mismatch(order, payment, payload):
            logger.warning(
                "[shop] malformed duplicate of accepted charge refused | "
                "order=%s | charge=%s", order.order_id, charge)
            return PaymentHandlingResult(
                "duplicate_replay", order, durable=True, notify=False,
                reason="accepted_charge_identity_mismatch")
        accepted = order.payment
        if accepted is not None and accepted.charge_id == charge:
            # A valid replay preserves the original accepted decision; do not
            # re-run quote/claim/freshness validation or write a new fact.
            return await self._enqueue_after_paid(
                order, PaymentOutcome.REPLAYED.value, notify=False)

        try:
            existing = self._existing_charge_fact(store, charge)
        except _ChargeFactReadError:
            return self._charge_lookup_failure(order, charge)
        if existing is not None and (
                existing.order_id != order.order_id
                or existing.kind is not LedgerKind.PAYMENT_CREDIT):
            # A previous attempt already persisted this confirmed charge as
            # late/unsolicited with a refund decision. Do not credit it a
            # second time or promise activation: the refund row is primary.
            return self._existing_charge_result(existing, order=order)

        verification = None
        payment_catalog = await self.catalog_for(
            order.quote.commerce_chat_id
            if order.quote is not None and order.quote.commerce_chat_id
            is not None else order.chat_id or order.origin_chat_id)
        try:
            def _commit_payment():
                local_order = order
                with self._atomic():
                    # The canonical verifier decides first, so an already
                    # accepted charge is recognised as a replay before any
                    # freshness/claim re-assertion.  A replay must preserve the
                    # original accepted decision: re-checking current
                    # commercial material after a later price change would
                    # otherwise turn the duplicate update into a second
                    # late_payment credit and refund the already delivered
                    # charge.
                    local_verification = verify_successful_payment(
                        payment, order=local_order, secret=secret,
                        ledger=self.ledger, now=moment)
                    if local_verification.outcome is not \
                            PaymentOutcome.REPLAYED:
                        # SHOP-CONFLICT-MODEL-01: a confirmed charge must not
                        # honour a stale bid.  Runs in the same BEGIN IMMEDIATE
                        # transaction as verify+mark_paid; a mismatch raises and
                        # the existing unmatched-charge path refunds in full with
                        # no effect.
                        self._assert_order_claims(
                            local_order, now=moment,
                            catalog=payment_catalog)
                    if local_verification.outcome is PaymentOutcome.CREDITED:
                        # SHOP-AUCTION-01: release the displaced claim, insert the
                        # new holder and the exactly-once replacement token in the
                        # SAME transaction as the credit + mark_paid below.
                        self._swap_claims_for_order(
                            local_order, now=moment,
                            price_xtr=int(
                                local_order.quote.actual_price_xtr
                                if local_order.quote is not None else 0),
                            catalog=payment_catalog)
                        local_order = self.orders.mark_paid(
                            local_order.order_id,
                            PaymentRecord(
                                charge_id=charge,
                                amount_xtr=int(total_amount),
                                currency=currency,
                                payer_user_id=int(payer_user_id),
                                payload_nonce=payload.nonce,
                                paid_at=moment,
                                provider_charge_id=provider_charge_id),
                            expected_version=local_order.version,
                            idempotency_key=f"payment:{charge}",
                            now=moment)
                return local_verification, local_order

            verification, order = await asyncio.to_thread(_commit_payment)
        except Exception as exc:      # noqa: BLE001 — honest failure, no crash
            from services.shop_orders import (DuplicatePaymentError,
                                              OrderVersionConflict,
                                              PaymentAfterExpiry)
            current = store.get(order.order_id) or order
            if isinstance(exc, (DuplicatePaymentError, OrderVersionConflict)):
                if (current.payment is not None
                        and current.payment.charge_id == charge):
                    return await self._enqueue_after_paid(
                        current, PaymentOutcome.REPLAYED.value, notify=False)
            if isinstance(exc, PaymentAfterExpiry):
                # Race with sweep/expire: the transaction rolled the credit
                # back, so re-verify against the current order — a late
                # payment must stay a durable fact with a refund decision.
                try:
                    late = verify_successful_payment(
                        payment, order=current, secret=secret,
                        ledger=self.ledger, now=moment)
                except Exception:      # noqa: BLE001 — fall through
                    logger.warning("[shop] late payment verify failed | "
                                   "order=%s", order.order_id)
                else:
                    if late.outcome in (PaymentOutcome.CREDITED,
                                        PaymentOutcome.REPLAYED):
                        return await self._enqueue_after_paid(
                            current, late.outcome.value, notify=False)
                    return PaymentHandlingResult(
                        late.outcome.value, current, durable=True,
                        refund_pending=late.refund_decision is not None
                        and late.refund_decision.should_call_refund_api,
                        refund_decision=late.refund_decision,
                        reason=late.reason or "reservation_expired")
            logger.warning("[shop] successful_payment failed | order=%s | "
                           "reason=%s", order.order_id,
                           exc.__class__.__name__)
            # Re-quote/nonce change, invalid payload details, payer/amount
            # mismatch, CAS conflict or a store race: the charge is
            # confirmed by Telegram and must not disappear. Persist the
            # financial fact + refund outbox entry, or answer honestly if
            # even the ledger write failed.
            return await asyncio.to_thread(
                self._record_confirmed_unmatched,
                order=current, payment=payment,
                reason=exc.__class__.__name__)

        if verification.outcome in (PaymentOutcome.CREDITED,
                                    PaymentOutcome.REPLAYED):
            return await self._enqueue_after_paid(
                order, verification.outcome.value,
                notify=verification.outcome is PaymentOutcome.CREDITED)
        return PaymentHandlingResult(
            verification.outcome.value, order, durable=True,
            refund_pending=verification.refund_decision is not None
            and verification.refund_decision.should_call_refund_api,
            refund_decision=verification.refund_decision,
            reason=verification.reason)

    @staticmethod
    def _existing_charge_fact(store, charge: str):
        if not charge or not hasattr(store, "charge_entry"):
            return None
        try:
            return store.charge_entry(charge)
        except Exception as exc:      # noqa: BLE001 — lookup failed, not absent
            logger.warning(
                "[shop] charge fact read failed | charge=%s | reason=%s",
                charge, exc.__class__.__name__)
            raise _ChargeFactReadError(str(exc)) from exc

    def _charge_lookup_failure(self, order: Order | None,
                               charge: str) -> PaymentHandlingResult:
        """Fail closed when the durable charge fact cannot be read.

        A confirmed payment must never be turned into a fabricated
        ``unsolicited_payment``/refundable fact merely because the lookup
        raised. Return an honest unrecorded state (``/paysupport`` is the
        recovery path) and write nothing.
        """
        logger.warning(
            "[shop] charge lookup unavailable; refusing financial write | "
            "order=%s | charge=%s",
            getattr(order, "order_id", "-"), charge)
        return PaymentHandlingResult(
            "payment_unrecorded", order, durable=False,
            reason="charge_lookup_unavailable")

    @staticmethod
    def _accepted_charge_identity_mismatch(
            order: Order, payment: SuccessfulPaymentData,
            payload: Any) -> bool:
        """Whether the update reuses an accepted charge with bad identity.

        A charge already accepted for this order is not new confirmed money.
        The duplicate must match the durable ``PaymentRecord`` (payer,
        currency, amount, invoice nonce); anything else is a malformed
        duplicate to refuse without touching ledger/outbox/order/job.
        """
        accepted = order.payment
        if accepted is None or accepted.charge_id != str(
                payment.telegram_payment_charge_id or ""):
            return False
        return bool(
            int(payment.payer_user_id) != int(accepted.payer_user_id)
            or str(payment.currency) != str(accepted.currency)
            or int(payment.total_amount) != int(accepted.amount_xtr)
            or int(payload.amount_xtr) != int(accepted.amount_xtr)
            or str(payload.nonce) != str(accepted.payload_nonce))

    def _charge_already_accepted(self, order: Order | None,
                                 charge: str) -> bool | None:
        """Canonical accepted-charge identity across order + ledger facts.

        Returns ``True`` when the charge is already accepted, ``False`` when
        a successful lookup proves it is not, and ``None`` when the durable
        lookup itself failed. ``None`` is a fail-closed signal: the caller
        must not treat an unreadable charge as "not accepted" and fabricate
        a refundable record.
        """
        if (order is not None and order.payment is not None
                and order.payment.charge_id == charge):
            return True
        try:
            entry = self._existing_charge_fact(self.orders.store, charge)
        except _ChargeFactReadError:
            return None
        return entry is not None and entry.kind is LedgerKind.PAYMENT_CREDIT

    def _existing_charge_result(self, entry: LedgerEntry,
                                *, order: Order | None) -> PaymentHandlingResult:
        refundable = bool(entry.requires_refund)
        if refundable and hasattr(self.orders.store, "confirmed_refund_for"):
            try:
                if self.orders.store.confirmed_refund_for(entry.charge_id):
                    refundable = False
            except Exception:      # noqa: BLE001
                pass
        decision = self._full_refund_decision(entry.amount_xtr) \
            if refundable else None
        outcome = {
            LedgerKind.LATE_PAYMENT_CREDIT: "late_payment",
            LedgerKind.UNSOLICITED_PAYMENT: "unsolicited_payment",
            LedgerKind.DUPLICATE_CHARGE: "duplicate_charge",
            LedgerKind.PAYMENT_CREDIT: "credited",
        }.get(entry.kind, str(getattr(entry.kind, "value", entry.kind)))
        return PaymentHandlingResult(
            outcome, order, durable=True,
            refund_pending=refundable, refund_decision=decision,
            reason="already_recorded_for_refund", notify=False)

    @staticmethod
    def _full_refund_decision(amount_xtr: int) -> RefundDecision:
        return RefundDecision(
            scenario=RefundScenario.LATE_PAYMENT_AFTER_EXPIRY,
            kind=RefundKind.FULL, reason=RefundReason.LATE_PAYMENT_NO_SLOT,
            amount_xtr=int(amount_xtr), requires_stars_refund=True,
            requires_ledger_reversal=True,
            execution_action=ExecutionAction.STOP)

    def _record_confirmed_unmatched(self, *, order: Order | None,
                                    payment: SuccessfulPaymentData,
                                    reason: str) -> PaymentHandlingResult:
        """Persist a confirmed charge that cannot activate an order.

        Writes a ``late_payment_credit`` (known order) or
        ``unsolicited_payment`` (orphan) ledger row with the real payer and
        a durable refund-outbox row. Returns ``durable=False`` only if that
        write itself failed — the caller must then answer honestly.
        """
        charge = str(payment.telegram_payment_charge_id or "")
        amount = payment.total_amount
        if (not charge or isinstance(amount, bool)
                or not isinstance(amount, int) or amount < 0):
            return PaymentHandlingResult(
                "payment_unrecorded", order, durable=False,
                reason="invalid_confirmed_payment")
        # Defense in depth: an accepted charge is never an unmatched new
        # financial fact, even if a mismatch/integrity error escaped the
        # normal replay branch. Refuse with zero mutation instead of
        # fabricating a late credit and refunding the delivered charge.
        accepted = self._charge_already_accepted(order, charge)
        if accepted is None:
            # The charge fact could not be read (again). We cannot prove
            # this is new money, so never write an ``unsolicited_payment``
            # with a refund obligation for a possibly already accepted
            # charge. Fail closed with an honest unrecorded state.
            return self._charge_lookup_failure(order, charge)
        if accepted:
            logger.warning(
                "[shop] refused unmatched fact for accepted charge | "
                "order=%s | charge=%s | reason=%s",
                getattr(order, "order_id", "-"), charge, reason)
            return PaymentHandlingResult(
                "duplicate_replay", order, durable=True, notify=False,
                reason="accepted_charge_identity_mismatch")
        refundable = (payment.currency == shop_catalog.XTR_CURRENCY
                      and amount > 0)
        order_id = (order.order_id if order is not None
                    else f"unknown:{charge}")
        kind = (LedgerKind.LATE_PAYMENT_CREDIT if order is not None
                else LedgerKind.UNSOLICITED_PAYMENT)
        prefix = "late" if order is not None else "unsolicited"
        entry = LedgerEntry(
            entry_id=uuid.uuid4().hex, kind=kind, order_id=order_id,
            charge_id=charge, amount_xtr=amount,
            balance_effect_xtr=amount,
            idempotency_key=f"{prefix}:{order_id}:{charge}",
            created_at=self._now(payment.paid_at), requires_refund=refundable,
            note=f"confirmed payment without activation: {reason}",
            payer_user_id=int(payment.payer_user_id))
        try:
            stored, _created = self.ledger.append(entry)
        except Exception:      # noqa: BLE001 — honest unrecorded state
            logger.warning("[shop] confirmed payment could not be persisted | "
                           "order=%s | charge=%s", order_id, charge,
                           exc_info=True)
            return PaymentHandlingResult(
                "payment_unrecorded", order, durable=False,
                reason="ledger_write_failed")
        still_pending = refundable
        if refundable and hasattr(self.orders.store, "confirmed_refund_for"):
            try:
                still_pending = (
                    self.orders.store.confirmed_refund_for(charge) is None)
            except Exception:      # noqa: BLE001
                still_pending = True
        decision = self._full_refund_decision(amount) if still_pending else None
        outcome = ("late_payment" if order is not None
                   else "unsolicited_payment")
        return PaymentHandlingResult(
            outcome, order, durable=True, refund_pending=still_pending,
            refund_decision=decision, reason=reason)

    async def _enqueue_after_paid(self, order: Order, outcome: str,
                                  *, notify: bool = True) -> PaymentHandlingResult:
        if order.status not in (OrderStatus.PAID,
                                OrderStatus.AUTHORIZED_UNPAID):
            return PaymentHandlingResult(outcome, order, durable=True,
                                         reason="not_paid")
        if order.execution_ref:
            # Уже поставлено в очередь ранее (идемпотентный replay).
            return PaymentHandlingResult(outcome, order, enqueued=True,
                                         job_id=order.execution_ref,
                                         durable=True, notify=notify)
        grant_id = await self.grants.issue_for_order(order)
        if not grant_id:
            return PaymentHandlingResult(outcome, order, durable=True,
                                         reason="grant_unavailable")
        job_id = await self.execution_queue.enqueue(order, grant_id)
        if not job_id:
            return PaymentHandlingResult(outcome, order, durable=True,
                                         reason="enqueue_unavailable")
        # execution_ref — durable ссылка на задание; стадия заказа не меняется.
        try:
            order = await self._store_call(
                self.orders, "attach_execution_ref",
                order.order_id, expected_version=order.version,
                idempotency_key=f"execution:{job_id}",
                execution_ref=job_id, now=self._now())
        except Exception:      # noqa: BLE001 — job уже durable
            logger.warning("[shop] execution_ref attach failed | order=%s | "
                           "job=%s", order.order_id, job_id)
        return PaymentHandlingResult(outcome, order, enqueued=True,
                                     job_id=job_id, durable=True,
                                     notify=notify)

    # --- free/admin -----------------------------------------------------
    async def authorize_free(self, order_id: str, *, user_id: int,
                             expected_version: int, idempotency_key: str,
                             admin_mode: bool = False,
                             now: datetime | None = None) -> PaymentHandlingResult:
        """Authorize a price-0/owner-free run, releasing an unconfirmed failure.

        A free/admin run is confirmed only by the durable authorization. Any
        failure before it (payload/preflight/catalog/ACL/claim swap) must not
        leave a bare ``awaiting_payment`` order or an occupied product
        session: the same shared release boundary every entrypoint uses runs
        here, so the panel, chat, web and direct service callers cannot
        diverge. Nothing already authorized/paid is released.

        The authorization *shape* is validated before the release boundary:
        a paid order reaching this call is a caller error, not a failed free
        attempt, and must never be cancelled from here.
        """
        order = self._get(order_id)
        quote = order.quote
        if quote is None:
            raise PaymentStateError(order_id, "quote_required")
        if admin_mode:
            if quote.authorization_source is not AuthorizationSource.ADMIN_BYPASS:
                raise AdminRequired()
        elif quote.authorization_source is not AuthorizationSource.ZERO_PRICE:
            raise NoInvoiceRequired(quote.authorization_source.value)
        try:
            if admin_mode and not await self.grants.is_global_admin(
                    user_id, order.chat_id):
                raise AdminRequired()
            # Entry-point parity (F2) for the free/admin web path: no
            # execution of a schedule that can no longer deliver its promised
            # runs. A free attempt that fails here is still an unconfirmed
            # attempt, so it shares the release boundary below with the other
            # pre-authorization failures (avatar D1-2).
            _assert_task_schedule_reachable(order, now=self._now(now))
            self._require_avatar_payload(order)
            await self._run_checkout_preflight(order, None)
            # Resolve the scoped catalog BEFORE the write transaction.  Awaiting
            # inside ``atomic()`` keeps BEGIN IMMEDIATE held across an event-loop
            # suspension; the notification tick then blocks the loop for its busy
            # timeout and the panel read path sees ``database is locked``.  A
            # transaction must never span an await.
            scoped_catalog = await self.catalog_for(
                quote.commerce_chat_id if quote.commerce_chat_id is not None
                else order.chat_id or order.origin_chat_id)
            # SHOP-AUCTION-01: free/admin replacement shares the same arbiter and
            # transaction boundary as a paid one (claim swap + authorization).
            def _authorize_free():
                with self._atomic():
                    self._assert_order_claims(
                        order, now=self._now(now), catalog=scoped_catalog)
                    self._swap_claims_for_order(order, now=self._now(now),
                                                catalog=scoped_catalog)
                    return self.orders.authorize_free(
                        order_id, expected_version=expected_version,
                        idempotency_key=idempotency_key, now=self._now(now))

            authorized = await asyncio.to_thread(_authorize_free)
            return await self._enqueue_after_paid(
                authorized, "authorized_unpaid")
        except Exception:
            await self._release_unconfirmed_checkout(
                order_id, reason="free_authorization_failed", now=now,
                user_id=int(user_id))
            raise

    async def start_free_user(self, product_key: ProductKey | str, *,
                              user_id: int, chat_id: int,
                              duration_seconds: int | None = None,
                              target: Mapping[str, Any] | None = None,
                              now: datetime | None = None) -> PaymentHandlingResult:
        """Price-0 товар исполняется без invoice и без admin-режима."""
        draft = await self._store_call(
            self.orders, "create_draft",
            buyer_user_id=user_id, product_key=product_key, chat_id=chat_id,
            now=self._now(now))
        try:
            context = OfferContext(chat_id=chat_id,
                                   viewer=ViewerContext(user_id=user_id),
                                   target=target)
            catalog = await self.catalog_for(chat_id)
            quoted = await self._store_call(
                self.orders, "freeze_quote",
                draft.order_id, context=context,
                expected_version=draft.version,
                idempotency_key=f"shop-quote:{draft.order_id}",
                duration_seconds=duration_seconds, now=self._now(now),
                catalog=catalog)
            self._require_avatar_payload(quoted, context)
            await self._run_checkout_preflight(quoted, context)
            awaiting = await self._store_call(
                self.orders, "begin_checkout",
                quoted.order_id, expected_version=quoted.version,
                idempotency_key=f"shop-checkout:{draft.order_id}",
                now=self._now(now))
            return await self.authorize_free(
                awaiting.order_id, user_id=user_id,
                expected_version=awaiting.version,
                idempotency_key=f"shop-free:{draft.order_id}", now=now)
        except Exception:
            # Quote/preflight/begin/authorize: nothing is confirmed yet, so no
            # draft/quote/checkout row and no product session may survive.
            await self._release_unconfirmed_checkout(
                draft.order_id, reason="free_checkout_failed", now=now)
            raise

    async def admin_execute(self, product_key: ProductKey | str, *,
                            user_id: int, chat_id: int,
                            duration_seconds: int | None = None,
                            target: Mapping[str, Any] | None = None,
                            now: datetime | None = None) -> PaymentHandlingResult:
        """Глобальный admin: проверенный ACL → ADMIN_BYPASS quote → grant."""
        if not await self.grants.is_global_admin(user_id, chat_id):
            raise AdminRequired()
        viewer = ViewerContext(user_id=user_id, is_global_admin=True,
                               global_admin_acl=True, admin_run=True)
        draft = await self._store_call(
            self.orders, "create_draft",
            buyer_user_id=user_id, product_key=product_key, chat_id=chat_id,
            now=self._now(now))
        try:
            # SHOP-AUCTION-01: admin seizure needs the same live claim view as a
            # paid bid (holder/revision/required=0), otherwise the money guard
            # would refuse a legitimate, non-protected seizure.
            context = OfferContext(chat_id=chat_id, viewer=viewer, target=target)
            if self.context_provider is not None:
                try:
                    live_context = await self._context_for_product(
                        product_key, user_id=int(user_id), chat_id=chat_id,
                        duration_seconds=duration_seconds, target=target)
                except Exception:      # noqa: BLE001 — quote falls back to guard
                    live_context = None
                if live_context is not None:
                    from dataclasses import replace as _replace_ctx
                    context = _replace_ctx(
                        live_context, viewer=viewer,
                        target=(target if target is not None
                                else live_context.target))
            quoted = await self._store_call(
                self.orders, "freeze_quote",
                draft.order_id, context=context,
                expected_version=draft.version,
                idempotency_key=f"shop-quote:{draft.order_id}",
                duration_seconds=duration_seconds, now=self._now(now),
                catalog=await self.catalog_for(chat_id))
            self._require_avatar_payload(quoted, context)
            await self._run_checkout_preflight(quoted, context)
            awaiting = await self._store_call(
                self.orders, "begin_checkout",
                quoted.order_id, expected_version=quoted.version,
                idempotency_key=f"shop-checkout:{draft.order_id}",
                now=self._now(now))
            return await self.authorize_free(
                awaiting.order_id, user_id=user_id,
                expected_version=awaiting.version,
                idempotency_key=f"shop-admin:{draft.order_id}",
                admin_mode=True, now=now)
        except Exception:
            # An admin seizure that never authorized is not a purchase: release
            # the placeholder order and the product session/slot like every
            # other failed checkout.
            await self._release_unconfirmed_checkout(
                draft.order_id, reason="admin_checkout_failed", now=now)
            raise

    # --- support --------------------------------------------------------
    async def image_credits_summary(self, *, user_id: int,
                                    chat_id: int | None) -> dict[str, Any]:
        """UI/service-контракт: пакет + персональный free/paid баланс.

        Возвращает честное ``available=False`` при недоступном ledger/чате,
        а не выдуманные нули. Денег не двигает.
        """
        catalog = await self.catalog_for(chat_id)
        effective = catalog.effective(ProductKey.IMAGE_GENERATION)
        summary: dict[str, Any] = {
            "pack_size": effective.pack_size,
            "price_state": effective.price_state.value,
            "price_xtr": (effective.price_xtr
                          if effective.price_state is shop_catalog.PriceState
                          .CONFIGURED else None),
            "price_label": (
                "Бесплатно"
                if (effective.price_state is shop_catalog.PriceState.CONFIGURED
                    and effective.price_xtr == 0)
                else (f"{effective.price_xtr} ★"
                      if (effective.price_state
                          is shop_catalog.PriceState.CONFIGURED
                          and effective.price_xtr is not None)
                      else "Цена не задана")),
            "sales_enabled": bool(effective.enabled),
            "free_unlimited": False,
            "can_purchase": bool(
                effective.enabled and effective.price_state
                is shop_catalog.PriceState.CONFIGURED),
            "available": False,
            "reason": "ledger_unavailable",
        }
        if chat_id is None:
            summary["reason"] = "chat_required"
            return summary
        try:
            from services import image_credits, image_generation, worker_budget
            db = self._image_credits_db or image_generation.get_entitlement_db()
            if db is None:
                return summary
            day = worker_budget.image_day(int(chat_id))
            scoped_free = catalog.setting(
                "limits.image_free_per_user_per_chat_daily", 1)
            try:
                scoped_free_int = max(0, int(scoped_free))
            except (TypeError, ValueError):
                scoped_free_int = 1
            balance = await image_credits.balance(
                db, chat_id=int(chat_id), user_id=int(user_id), day=day,
                free_limit=scoped_free_int)
        except Exception:       # noqa: BLE001 — UI не должен врать нулями
            logger.warning("[shop] image credit summary unavailable | chat=%s",
                           chat_id)
            return summary
        summary.update(balance)
        summary["pack_size"] = effective.pack_size
        summary["free_unlimited"] = summary.get("free_remaining") is None
        summary["reason"] = ""
        return summary

    @property
    def payload_secret(self) -> str | bytes | None:
        """Секрет подписи (None — денежные операции fail-closed); не логируется."""
        return self._secret

    async def reconcile_star_transactions(self):
        """Read-only сверка локальных фактов с ``getStarTransactions``."""
        from services.shop_store import reconcile_star_transactions
        return await reconcile_star_transactions(
            self.orders.store, self.bot, secret=self._require_secret())

    async def request_refund(self, order_id: str, *,
                             actor_user_id: int | None = None,
                             reason: str = "admin_refund") -> Order:
        """Queue a full Stars refund through the existing refund outbox.

        This is the administrative entry point for the *same* server mechanism
        the failure flows already use: a durable ``requires_refund`` ledger row
        plus a pending ``RefundRecord``. The background worker performs the
        real ``refundStarPayment``; no client, no second payment path. Calling
        it again while a refund is pending/confirmed is idempotent and never
        queues a second refund.
        """
        del actor_user_id  # audit actor is logged by the caller/endpoint
        order = self._get(order_id)
        if order.payment is None:
            raise RefundNotAllowed(order_id, "no_payment_fact")
        if (order.financial_state is FinancialState.REFUNDED
                or (order.refund is not None
                    and order.refund.confirmed_at is not None)):
            raise RefundNotAllowed(order_id, "confirmed_refund_exists")
        if (order.financial_state is FinancialState.REFUND_PENDING
                or (order.refund is not None
                    and order.refund.status == "pending")):
            # Already queued: return the current durable state untouched.
            return order
        payment = order.payment
        amount = int(payment.amount_xtr)
        if amount <= 0:
            raise RefundNotAllowed(order_id, "no_charge")
        moment = self._now()
        entry = LedgerEntry(
            entry_id=uuid.uuid4().hex,
            kind=LedgerKind.ADJUSTMENT,
            order_id=order.order_id,
            charge_id=payment.charge_id,
            amount_xtr=amount,
            balance_effect_xtr=0,
            idempotency_key=(
                f"shop-admin-refund:{order.order_id}:{payment.charge_id}"),
            created_at=moment,
            requires_refund=True,
            note=("admin refund request: " + str(reason))[:200],
            payer_user_id=int(payment.payer_user_id),
        )
        await self._store_call(self.ledger, "append", entry)
        refund = RefundRecord(
            refund_id=f"shop-admin:{order.order_id}:{payment.charge_id}",
            amount_xtr=amount,
            reason_code=str(reason)[:64],
            status="pending",
            created_at=moment,
        )
        return await self._store_call(
            self.orders, "record_refund_pending",
            order.order_id, refund, expected_version=order.version,
            idempotency_key=f"shop-admin-refund-pending:{order.order_id}",
            now=moment)

    async def can_refund(self, order: Order) -> bool:
        """True when a full refund is possible and not already queued."""
        if order is None or order.payment is None:
            return False
        if int(order.payment.amount_xtr) <= 0:
            return False
        if (order.financial_state is FinancialState.REFUNDED
                or (order.refund is not None
                    and order.refund.confirmed_at is not None)):
            return False
        if (order.financial_state is FinancialState.REFUND_PENDING
                or (order.refund is not None
                    and order.refund.status == "pending")):
            return False
        return order.status in (OrderStatus.PAID, OrderStatus.EXECUTING,
                                OrderStatus.DELIVERED, OrderStatus.FAILED)

    async def paysupport_text(self, *, order_id: str | None = None,
                              requesting_user_id: int | None = None) -> str:
        if not order_id:
            return ("Поддержка магазина: оплата Stars подтверждается только "
                    "серверным successful_payment. Если оплата прошла, а "
                    "заказ не начался, пришлите ID заказа — проверим факт "
                    "оплаты и вернём Stars за недоставленную услугу.")
        try:
            order = self.orders.store.get(order_id)
        except Exception:      # noqa: BLE001
            order = None
        if order is None:
            return "Заказ не найден. Пришлите ID заказа из сообщения об оплате."
        entries = []
        try:
            entries = self.orders.store.entries_for_order(order.order_id)
        except Exception:      # noqa: BLE001 — support не должен падать
            entries = []
        # Order UUID is a bearer-like identifier: do not disclose amount or
        # status to anyone except the buyer, the real payer of a recorded
        # charge (payer mismatch), or a verified global admin.
        if requesting_user_id is not None:
            requester = int(requesting_user_id)
            payers = {int(entry.payer_user_id) for entry in entries
                      if entry.payer_user_id is not None}
            if order.payment is not None:
                payers.add(int(order.payment.payer_user_id))
            if requester != int(order.buyer_user_id) and requester not in payers:
                try:
                    allowed = await self.grants.is_global_admin(
                        requester, order.chat_id)
                except Exception:      # noqa: BLE001 — ACL unavailable = deny
                    allowed = False
                if not allowed:
                    return ("Заказ не найден. Пришлите ID заказа из "
                            "сообщения об оплате.")
        confirmed_refund = any(
            entry.kind is LedgerKind.REFUND_CONFIRMED for entry in entries)
        refund_attention = any(
            entry.refund_state == "attention" for entry in entries)
        awaiting_refund = [entry for entry in entries
                           if entry.requires_refund
                           and entry.refund_state in ("pending", "attention")]
        skipped_refund = [entry for entry in entries
                          if entry.requires_refund
                          and entry.refund_state == "done"]
        late_amount = next((
            entry.amount_xtr for entry in entries
            if entry.kind in (LedgerKind.LATE_PAYMENT_CREDIT,
                              LedgerKind.UNSOLICITED_PAYMENT,
                              LedgerKind.DUPLICATE_CHARGE)
            and entry.amount_xtr > 0), None)
        text = f"Заказ {order.order_id}: {order_outcome_text(order)}."
        if order.payment is not None:
            text += f" Подтверждено Stars: {order.payment.amount_xtr} ★."
        elif late_amount is not None:
            text += f" Подтверждено Stars: {late_amount} ★."
        # A recorded late/mismatched charge is confirmed money even while the
        # original order is still awaiting payment. Never print both "not
        # confirmed" and "confirmed Stars" in the same answer.
        if (order.status is OrderStatus.AWAITING_PAYMENT
                and order.payment is None and late_amount is None):
            text += " Оплата ещё не подтверждена; счёт можно оплатить по ссылке."
        if order.is_free_authorization:
            text += " Это бесплатный запуск."
        if confirmed_refund:
            text += " Возврат звёзд подтверждён."
        elif (refund_attention
              or order.financial_state is FinancialState.REFUND_ATTENTION):
            text += (" Возврат звёзд требует ручной проверки поддержки; "
                     "деньги не потеряны.")
        elif (order.financial_state is FinancialState.REFUND_PENDING
              or awaiting_refund):
            text += (" Платёж подтверждён без активного заказа; возврат "
                     "Stars ожидает выполнения.")
        elif skipped_refund:
            text += " Для этого платежа возврат Stars не требуется."
        return text


def _invoice_is_deliverable(invoice: object) -> bool:
    """True only when the buyer really received a payable invoice.

    ``create_invoice_link`` returns the URL the buyer opens; ``send_invoice``
    returns the Telegram message that carries it. Telegram (or an adapter) can
    answer without raising and still hand back nothing — a ``None``/empty
    return is not an invoice and must never be recorded as sent.
    """
    if invoice is None:
        return False
    if isinstance(invoice, str):
        return bool(invoice.strip())
    if isinstance(invoice, Mapping):
        return bool(invoice)
    return True


def _precheckout_message(exc: Exception) -> str:
    if isinstance(exc, (AmountMismatchError,)):
        return "Сумма счёта изменилась. Создайте счёт заново."
    if isinstance(exc, CurrencyMismatchError):
        return "Валюта счёта не поддерживается."
    if isinstance(exc, PayerMismatchError):
        return "Счёт выставлен другому пользователю."
    if isinstance(exc, PriceChangedError):
        return "Цена изменилась. Создайте счёт заново."
    if isinstance(exc, QuoteStaleError):
        return "Предложение устарело. Создайте счёт заново."
    if isinstance(exc, (OrderNotPayableError, OrderMismatchError)):
        return "Заказ уже не может быть оплачен."
    if isinstance(exc, PaymentConfigError):
        return "Оплата временно недоступна."
    if isinstance(exc, shop_catalog.OfferUnavailable):
        return "Товар сейчас недоступен."
    return "Не удалось проверить счёт. Попробуй позже."


__all__ = [
    "AdminRequired",
    "InvoiceCreationResult",
    "MIN_PAYLOAD_SECRET_BYTES",
    "NoInvoiceRequired",
    "PaymentHandlingResult",
    "PreCheckoutResult",
    "PurchaseResult",
    "ShopBotPort",
    "ShopPaymentService",
    "ShopProductOffer",
    "resolve_payload_secret",
]
