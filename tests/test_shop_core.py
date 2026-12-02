"""EPIC-LIVING-PERSONALITY v0.6 §§3–4 — каталог, заказы и Stars-контракт.

Контрактные тесты срезa storage-interface: цены 0/N, admin bypass,
недоступный товар, заморозка quote, FSM/идемпотентность, двойная оплата,
матрица возвратов, устаревшая quote, подпись payload и ledger. Всё оффлайн,
in-memory store/ledger, без Telegram API и сети.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from services.shop_catalog import (
    AuthorizationSource,
    DEFAULT_TIER_EXAMPLES,
    Directive,
    MappingSettings,
    OfferContext,
    OfferUnavailable,
    PriceState,
    PriceTier,
    ProductKey,
    ProductScope,
    ShopCatalog,
    UnavailableReason,
    ViewerContext,
)
from services.shop_orders import (
    ALLOWED_TRANSITIONS,
    FREE_CANCELLED_TEXT,
    DuplicatePaymentError,
    ExecutionAction,
    FinancialState,
    IdempotencyConflict,
    IllegalTransition,
    InMemoryOrderStore,
    Order,
    OrderService,
    OrderStatus,
    OrderVersionConflict,
    PaymentAfterExpiry,
    PaymentRecord,
    PaymentStateError,
    RefundKind,
    RefundReason,
    RefundScenario,
    RefundNotAllowed,
    RefundRecord,
    RefundRequiredError,
    decide_refund,
    order_outcome_text,
)
from services.stars_payments import (
    AmountMismatchError,
    CurrencyMismatchError,
    DuplicateRefundError,
    InMemoryPaymentLedger,
    LedgerKind,
    OrderNotPayableError,
    PayerMismatchError,
    PayloadIntegrityError,
    PaymentOutcome,
    PreCheckoutRequest,
    PriceChangedError,
    SuccessfulPaymentData,
    decode_invoice_payload,
    encode_invoice_payload,
    record_refund_result,
    validate_pre_checkout,
    verify_successful_payment,
)

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
CHAT_ID = -1005778012842
BUYER_ID = 4242
SECRET = b"test-shop-payload-secret-0123456789"
XTR = "XTR"


def price_key(product: ProductKey) -> str:
    return f"shop.products.{product.value}.price_xtr"


def tiers_key(product: ProductKey) -> str:
    return f"shop.products.{product.value}.tiers"


def personality_tiers(price_6h: int = 25) -> list[dict]:
    return [
        {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
        {"duration_seconds": 6 * 3600, "price_xtr": price_6h, "label": "6 часов"},
        {"duration_seconds": 24 * 3600, "price_xtr": 50, "label": "24 часа"},
        {"duration_seconds": 7 * 86400, "price_xtr": 150, "label": "7 дней"},
    ]


def all_prices() -> dict[str, object]:
    return {
        price_key(ProductKey.PERSONALITY): 100,
        price_key(ProductKey.TASK): 50,
        price_key(ProductKey.MODERATION): 75,
        price_key(ProductKey.PERSONALITY_VOTE): 150,
        price_key(ProductKey.AVATAR): 80,
    }


def make_service(*, values: dict | None = None,
                 ttl: timedelta = timedelta(minutes=15)):
    settings = MappingSettings(values if values is not None else all_prices())
    catalog = ShopCatalog(settings=settings)
    store = InMemoryOrderStore()
    service = OrderService(store, catalog, reservation_ttl=ttl)
    return service, catalog, store, settings


def ctx(**overrides) -> OfferContext:
    data = {"chat_id": CHAT_ID}
    data.update(overrides)
    return OfferContext(**data)


def create_quoted(service: OrderService, *,
                  product: ProductKey = ProductKey.PERSONALITY,
                  context: OfferContext | None = None,
                  duration_seconds: int | None = None,
                  directives=(),
                  key: str = "quote-1") -> Order:
    draft = service.create_draft(buyer_user_id=BUYER_ID, product_key=product,
                                 chat_id=CHAT_ID, now=NOW)
    return service.freeze_quote(
        draft.order_id,
        context=context or ctx(),
        expected_version=draft.version,
        idempotency_key=key,
        duration_seconds=duration_seconds,
        directives=directives,
        now=NOW,
    )


def create_awaiting(service: OrderService, *, key: str = "checkout-1",
                    quotes_key: str = "quote-1", **kwargs) -> Order:
    quoted = create_quoted(service, key=quotes_key, **kwargs)
    return service.begin_checkout(quoted.order_id,
                                  expected_version=quoted.version,
                                  idempotency_key=key, now=NOW)


def payment_for(order: Order, *, charge_id: str = "charge-1",
                amount: int | None = None,
                nonce: str | None = None,
                paid_at: datetime | None = None) -> PaymentRecord:
    quote = order.quote
    assert quote is not None
    return PaymentRecord(
        charge_id=charge_id,
        amount_xtr=quote.actual_price_xtr if amount is None else amount,
        currency=XTR,
        payer_user_id=order.buyer_user_id,
        payload_nonce=quote.nonce if nonce is None else nonce,
        paid_at=paid_at or NOW + timedelta(minutes=1),
    )


def make_paid(service: OrderService, *, charge_id: str = "charge-1",
              **kwargs) -> Order:
    awaiting = create_awaiting(service, **kwargs)
    return service.mark_paid(awaiting.order_id, payment_for(awaiting,
                                                            charge_id=charge_id),
                             now=NOW + timedelta(minutes=1))


def invoice_payload(order: Order, *, amount: int | None = None,
                    nonce: str | None = None) -> str:
    quote = order.quote
    assert quote is not None
    return encode_invoice_payload(
        order_id=order.order_id,
        nonce=quote.nonce if nonce is None else nonce,
        amount_xtr=quote.actual_price_xtr if amount is None else amount,
        secret=SECRET,
    )


def precheckout(order: Order, *, payload: str | None = None,
                amount: int | None = None,
                payer: int | None = None,
                currency: str = XTR) -> PreCheckoutRequest:
    quote = order.quote
    assert quote is not None
    return PreCheckoutRequest(
        pre_checkout_query_id="pcq-1",
        payer_user_id=order.buyer_user_id if payer is None else payer,
        currency=currency,
        total_amount=quote.actual_price_xtr if amount is None else amount,
        invoice_payload=payload or invoice_payload(order),
    )


def successful(order: Order, *, charge_id: str = "charge-1",
               amount: int | None = None,
               payer: int | None = None,
               currency: str = XTR,
               payload: str | None = None) -> SuccessfulPaymentData:
    quote = order.quote
    assert quote is not None
    amount = quote.actual_price_xtr if amount is None else amount
    return SuccessfulPaymentData(
        payer_user_id=order.buyer_user_id if payer is None else payer,
        currency=currency,
        total_amount=amount,
        invoice_payload=payload or invoice_payload(order, amount=amount),
        telegram_payment_charge_id=charge_id,
        paid_at=NOW + timedelta(minutes=1),
    )


# ---------------------------------------------------------------------------
# §3 — каталог, цены, доступность, admin bypass
# ---------------------------------------------------------------------------


def test_catalog_has_five_products_with_typed_metadata():
    catalog = ShopCatalog(settings=MappingSettings(all_prices()))
    products = {spec.key: spec for spec in catalog.products}

    assert set(products) == set(ProductKey)
    assert products[ProductKey.PERSONALITY].scope is ProductScope.CHAT
    assert products[ProductKey.PERSONALITY].slot.value == "chat"
    assert products[ProductKey.PERSONALITY].allowed_directives == (
        Directive.CORE_OVERRIDE, Directive.BEHAVIOR)
    assert products[ProductKey.AVATAR].scope is ProductScope.GLOBAL
    assert products[ProductKey.AVATAR].global_action is True
    assert products[ProductKey.TASK].min_duration_seconds == 0
    assert products[ProductKey.PERSONALITY_VOTE].requires_vote is True
    assert products[ProductKey.MODERATION].requires_vote is True


def test_zero_price_is_explicit_free_not_missing():
    values = all_prices()
    values[price_key(ProductKey.PERSONALITY)] = 0
    service, catalog, _, _ = make_service(values=values)

    snapshot = catalog.price_snapshot(ProductKey.PERSONALITY)
    assert snapshot.state is PriceState.CONFIGURED
    assert snapshot.price_xtr == 0

    offer = catalog.evaluate(ProductKey.PERSONALITY, ctx())
    assert offer.price_kind == "free"
    assert offer.can_purchase and offer.can_execute
    assert offer.price_xtr == 0

    quoted = create_quoted(service)
    assert quoted.quote is not None
    assert quoted.quote.list_price_xtr == 0
    assert quoted.quote.actual_price_xtr == 0
    assert quoted.quote.authorization_source is AuthorizationSource.ZERO_PRICE
    assert quoted.quote.terms["zero_price_means"] == "free"


def test_paid_price_freezes_full_amount_and_stars_authorization():
    service, _, _, _ = make_service()
    quoted = create_quoted(service)
    quote = quoted.quote
    assert quote is not None
    assert quote.list_price_xtr == 100
    assert quote.actual_price_xtr == 100
    assert quote.authorization_source is AuthorizationSource.STARS
    assert quote.requires_stars is True


def test_missing_price_means_free_not_unavailable():
    # §price-semantics (owner 2026-12-04): отсутствующая цена — бесплатное
    # использование, а не недоступный товар. Явный 0 и сохранённые ненулевые
    # цены не меняются.
    values = all_prices()
    values.pop(price_key(ProductKey.TASK))
    service, catalog, _, _ = make_service(values=values)

    offer = catalog.evaluate(ProductKey.TASK, ctx())
    assert offer.price_state is PriceState.CONFIGURED
    assert offer.price_xtr == 0
    assert offer.price_kind == "free"
    assert UnavailableReason.PRICE_MISSING not in offer.reasons
    assert offer.can_purchase is True

    quoted = create_quoted(service, product=ProductKey.TASK)
    assert quoted.quote is not None
    assert quoted.quote.actual_price_xtr == 0
    assert quoted.quote.authorization_source is AuthorizationSource.ZERO_PRICE
    assert quoted.quote.requires_stars is False


def test_factory_starter_tiers_apply_only_to_unconfigured_products():
    _, catalog, _, _ = make_service(values={})

    personality = catalog.effective(ProductKey.PERSONALITY)
    assert personality.price_state is PriceState.CONFIGURED
    assert personality.has_tiers
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 3600) == 10
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 24 * 3600) == 50
    avatar = catalog.effective(ProductKey.AVATAR)
    assert catalog.price_for_duration(ProductKey.AVATAR, 24 * 3600) == 15
    # Products without a starter ladder are free when no price is configured.
    task = catalog.effective(ProductKey.TASK)
    assert task.price_state is PriceState.CONFIGURED
    assert task.price_xtr == 0
    # An explicit zero overrides the factory ladder and remains free.
    _, free_catalog, _, _ = make_service(
        values={price_key(ProductKey.PERSONALITY): 0})
    assert free_catalog.price_for_duration(ProductKey.PERSONALITY, 3600) == 0


@pytest.mark.parametrize("bad_price", [-1, "abc", True, 3.5])
def test_invalid_price_is_unavailable_not_zero(bad_price):
    values = all_prices()
    values[price_key(ProductKey.PERSONALITY)] = bad_price
    _, catalog, _, _ = make_service(values=values)

    offer = catalog.evaluate(ProductKey.PERSONALITY, ctx())
    assert offer.price_state is PriceState.INVALID
    assert UnavailableReason.INVALID_PRICE in offer.reasons
    assert offer.can_purchase is False
    assert offer.price_xtr is None


def test_global_admin_bypass_is_free_but_not_an_availability_bypass():
    viewer = ViewerContext(user_id=1, is_global_admin=True,
                           global_admin_acl=True)
    admin_ctx = ctx(viewer=viewer)
    service, catalog, _, _ = make_service()

    offer = catalog.evaluate(ProductKey.PERSONALITY, admin_ctx)
    assert AuthorizationSource.ADMIN_BYPASS in offer.authorization_options
    quoted = create_quoted(service, context=admin_ctx)
    quote = quoted.quote
    assert quote is not None
    assert quote.list_price_xtr == 100
    assert quote.actual_price_xtr == 0
    assert quote.authorization_source is AuthorizationSource.ADMIN_BYPASS

    blocked_ctx = ctx(viewer=viewer, slot_available=False)
    with pytest.raises(OfferUnavailable) as exc:
        create_quoted(service, context=blocked_ctx, key="quote-2")
    assert UnavailableReason.SLOT_OCCUPIED in exc.value.reasons


def test_chat_admin_title_does_not_grant_global_bypass():
    chat_admin = ViewerContext(user_id=2, is_chat_admin=True)
    _, catalog, _, _ = make_service()
    offer = catalog.evaluate(ProductKey.PERSONALITY,
                             ctx(viewer=chat_admin))
    assert AuthorizationSource.ADMIN_BYPASS not in offer.authorization_options
    assert offer.authorization_options == (AuthorizationSource.STARS,)


def test_scope_duration_and_directive_validation():
    _, catalog, _, _ = make_service()

    no_chat = catalog.evaluate(ProductKey.PERSONALITY,
                               OfferContext(chat_id=None))
    assert UnavailableReason.INVALID_SCOPE in no_chat.reasons

    bad_duration = catalog.evaluate(ProductKey.PERSONALITY, ctx(),
                                    duration_seconds=0)
    assert UnavailableReason.INVALID_DURATION in bad_duration.reasons

    task_zero = catalog.evaluate(ProductKey.TASK, ctx(), duration_seconds=0)
    assert UnavailableReason.INVALID_DURATION not in task_zero.reasons

    wrong_directive = catalog.evaluate(
        ProductKey.TASK, ctx(), directives=(Directive.MODERATION_ACTION,))
    assert UnavailableReason.DIRECTIVE_NOT_ALLOWED in wrong_directive.reasons

    avatar = catalog.evaluate(ProductKey.AVATAR, ctx())
    assert avatar.scope is ProductScope.GLOBAL
    assert avatar.chat_id is None
    assert avatar.origin_chat_id == CHAT_ID


def test_invalid_enabled_setting_disables_instead_of_enabling():
    values = all_prices()
    values["shop.products.personality.enabled"] = "maybe"
    _, catalog, _, _ = make_service(values=values)
    offer = catalog.evaluate(ProductKey.PERSONALITY, ctx())
    assert UnavailableReason.PRODUCT_DISABLED in offer.reasons
    assert offer.can_purchase is False


def test_unavailable_product_is_not_purchasable_even_with_zero_price():
    values = all_prices()
    values[price_key(ProductKey.PERSONALITY)] = 0
    values[f"shop.products.personality.enabled"] = False
    service, catalog, _, _ = make_service(values=values)

    offer = catalog.evaluate(ProductKey.PERSONALITY, ctx())
    assert UnavailableReason.PRODUCT_DISABLED in offer.reasons
    assert offer.can_purchase is False
    with pytest.raises(OfferUnavailable):
        create_quoted(service)


def test_duration_tiers_select_price_and_freeze_tier_in_quote():
    """S4: тарифная лестница по сроку, цена 0 допустима на тарифе."""
    values = all_prices()
    values[tiers_key(ProductKey.PERSONALITY)] = personality_tiers()
    service, catalog, _, _ = make_service(values=values)

    effective = catalog.effective(ProductKey.PERSONALITY)
    assert effective.price_state is PriceState.CONFIGURED
    assert effective.has_tiers is True
    assert effective.price_xtr is None
    assert [t.duration_seconds for t in effective.tiers] == [
        3600, 6 * 3600, 24 * 3600, 7 * 86400]

    six_hours = catalog.evaluate(ProductKey.PERSONALITY, ctx(),
                                 duration_seconds=6 * 3600)
    assert six_hours.price_xtr == 25
    assert six_hours.tier is not None and six_hours.tier.label == "6 часов"

    quoted = create_quoted(service, duration_seconds=6 * 3600)
    quote = quoted.quote
    assert quote is not None
    assert quote.duration_seconds == 6 * 3600
    assert quote.list_price_xtr == 25
    assert quote.actual_price_xtr == 25
    assert quote.tier_label == "6 часов"
    assert quote.terms["tier_duration_seconds"] == 6 * 3600

    # Без явного срока выбирается тариф по умолчанию (24 часа).
    default_quote = create_quoted(service, key="quote-default")
    assert default_quote.quote.list_price_xtr == 50
    assert default_quote.quote.duration_seconds == 24 * 3600

    # Срок, которого нет в таблице, — недоступен, а не «любая цена».
    missing = catalog.evaluate(ProductKey.PERSONALITY, ctx(),
                               duration_seconds=2 * 3600)
    assert UnavailableReason.INVALID_TIER in missing.reasons
    assert missing.can_purchase is False
    with pytest.raises(OfferUnavailable):
        create_quoted(service, duration_seconds=2 * 3600, key="quote-2h")

    # Цена 0 на конкретном тарифе — честный бесплатный запуск.
    values[tiers_key(ProductKey.PERSONALITY)] = [
        {"duration_seconds": 3600, "price_xtr": 0, "label": "1 час"},
        {"duration_seconds": 24 * 3600, "price_xtr": 50, "label": "24 часа"},
    ]
    free_quote = create_quoted(service, duration_seconds=3600,
                               key="quote-free-tier")
    assert free_quote.quote.list_price_xtr == 0
    assert free_quote.quote.actual_price_xtr == 0
    assert free_quote.quote.authorization_source is AuthorizationSource.ZERO_PRICE

    # Примеры §16 — только метаданные, не effective-цены.
    assert DEFAULT_TIER_EXAMPLES[ProductKey.PERSONALITY][0] == \
        PriceTier(3600, 10, "1 час")


def test_tier_price_change_invalidates_only_the_frozen_quote():
    values = all_prices()
    values[tiers_key(ProductKey.PERSONALITY)] = personality_tiers()
    service, catalog, _, _ = make_service(values=values)
    awaiting = create_awaiting(service, duration_seconds=6 * 3600)
    quote = awaiting.quote
    assert quote is not None and quote.list_price_xtr == 25

    values[tiers_key(ProductKey.PERSONALITY)] = personality_tiers(price_6h=30)
    fresh = catalog.quote_freshness(quote)
    assert fresh.is_current is False
    assert fresh.price_matches is False

    with pytest.raises(PriceChangedError) as exc:
        validate_pre_checkout(
            precheckout(awaiting), order=awaiting, catalog=catalog,
            secret=SECRET, context=ctx(), now=NOW + timedelta(minutes=1))
    assert exc.value.quoted_price == 25
    assert exc.value.current_price == 30


def test_invalid_tier_table_is_unavailable_not_single_price():
    values = all_prices()
    values[tiers_key(ProductKey.PERSONALITY)] = [
        {"duration_seconds": 3600, "price_xtr": 10},
        {"duration_seconds": 6 * 3600},  # цена отсутствует
    ]
    _, catalog, _, _ = make_service(values=values)
    offer = catalog.evaluate(ProductKey.PERSONALITY, ctx())
    assert offer.price_state is PriceState.INVALID
    assert UnavailableReason.INVALID_PRICE in offer.reasons
    assert offer.can_purchase is False


def test_quote_freezing_preserves_snapshot_when_catalog_changes():
    values = all_prices()
    service, catalog, _, _ = make_service(values=values)
    quoted = create_quoted(service)
    old_quote = quoted.quote
    assert old_quote is not None

    values[price_key(ProductKey.PERSONALITY)] = 250
    fresh = catalog.quote_freshness(old_quote)
    assert fresh.is_current is False
    assert fresh.price_matches is False

    # Сама замороженная ревизия не мутировала.
    assert old_quote.list_price_xtr == 100
    assert old_quote.actual_price_xtr == 100
    assert old_quote.duration_seconds == 86400
    assert old_quote.scope is ProductScope.CHAT
    assert old_quote.chat_id == CHAT_ID


def test_list_by_user_filters_product_and_status():
    service, _, store, _ = make_service()
    first = create_quoted(service)
    second = create_quoted(service, product=ProductKey.TASK, key="quote-2")

    all_orders = service.list_by_user(BUYER_ID)
    assert {o.order_id for o in all_orders} == {first.order_id, second.order_id}
    only_task = service.list_by_user(BUYER_ID, product_key=ProductKey.TASK)
    assert [o.order_id for o in only_task] == [second.order_id]
    only_quoted = service.list_by_user(BUYER_ID, statuses=[OrderStatus.QUOTED])
    assert len(only_quoted) == 2
    assert store.get(first.order_id) is not None


# ---------------------------------------------------------------------------
# §4.2 — FSM, CAS, idempotency, expiry, payment facts
# ---------------------------------------------------------------------------


def test_fsm_happy_path_and_separate_financial_state():
    service, _, _, _ = make_service()
    draft = service.create_draft(buyer_user_id=BUYER_ID,
                                 product_key=ProductKey.PERSONALITY,
                                 chat_id=CHAT_ID, now=NOW)
    assert draft.status is OrderStatus.DRAFT
    assert draft.version == 0

    quoted = service.freeze_quote(draft.order_id, context=ctx(),
                                  expected_version=draft.version,
                                  idempotency_key="q", now=NOW)
    assert quoted.status is OrderStatus.QUOTED
    assert quoted.version == 1

    awaiting = service.begin_checkout(quoted.order_id,
                                      expected_version=quoted.version,
                                      idempotency_key="c", now=NOW)
    assert awaiting.status is OrderStatus.AWAITING_PAYMENT
    assert awaiting.reservation_until == NOW + timedelta(minutes=15)

    paid = service.mark_paid(awaiting.order_id, payment_for(awaiting),
                             now=NOW + timedelta(minutes=1))
    assert paid.status is OrderStatus.PAID
    assert paid.financial_state is FinancialState.STARS_PAID
    assert paid.payment is not None

    executing = service.start_execution(paid.order_id,
                                        expected_version=paid.version,
                                        idempotency_key="x",
                                        now=NOW + timedelta(minutes=2))
    assert executing.status is OrderStatus.EXECUTING

    delivered = service.mark_delivered(
        executing.order_id, expected_version=executing.version,
        idempotency_key="d", execution_ref="session:1",
        now=NOW + timedelta(minutes=3))
    assert delivered.status is OrderStatus.DELIVERED
    assert delivered.is_terminal
    assert delivered.execution_ref == "session:1"
    assert [e.to_status for e in delivered.history] == [
        OrderStatus.DRAFT, OrderStatus.QUOTED, OrderStatus.AWAITING_PAYMENT,
        OrderStatus.PAID, OrderStatus.EXECUTING, OrderStatus.DELIVERED,
    ]


def test_illegal_transition_and_terminal_state_are_rejected():
    service, _, _, _ = make_service()
    draft = service.create_draft(buyer_user_id=BUYER_ID,
                                 product_key=ProductKey.PERSONALITY,
                                 chat_id=CHAT_ID, now=NOW)
    with pytest.raises(IllegalTransition):
        service.start_execution(draft.order_id, expected_version=0,
                                idempotency_key="x", now=NOW)
    with pytest.raises(IllegalTransition):
        service.mark_failed(draft.order_id, expected_version=0,
                            idempotency_key="f", failure_reason="boom",
                            now=NOW)


def test_compare_and_set_version_conflict_leaves_order_unchanged():
    service, _, store, _ = make_service()
    quoted = create_quoted(service)
    with pytest.raises(OrderVersionConflict):
        service.begin_checkout(quoted.order_id, expected_version=0,
                               idempotency_key="c", now=NOW)
    unchanged = store.get(quoted.order_id)
    assert unchanged is not None
    assert unchanged.version == quoted.version
    assert unchanged.status is OrderStatus.QUOTED


def test_concurrent_transitions_only_one_wins():
    service, _, store, _ = make_service()
    quoted = create_quoted(service)
    barrier = threading.Barrier(2)

    def worker(key: str):
        barrier.wait()
        try:
            return service.begin_checkout(
                quoted.order_id, expected_version=quoted.version,
                idempotency_key=key, now=NOW)
        except OrderVersionConflict as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, ["concurrent-a", "concurrent-b"]))

    successes = [r for r in results if isinstance(r, Order)]
    conflicts = [r for r in results if isinstance(r, OrderVersionConflict)]
    assert len(successes) == 1
    assert len(conflicts) == 1
    stored = store.get(quoted.order_id)
    assert stored is not None
    assert stored.status is OrderStatus.AWAITING_PAYMENT
    assert stored.version == quoted.version + 1


def test_transition_idempotency_replay_and_conflicting_key():
    service, _, store, _ = make_service()
    quoted = create_quoted(service)
    first = service.begin_checkout(quoted.order_id,
                                   expected_version=quoted.version,
                                   idempotency_key="checkout", now=NOW)
    replay = service.begin_checkout(quoted.order_id,
                                    expected_version=quoted.version,
                                    idempotency_key="checkout", now=NOW)
    assert replay.version == first.version
    assert replay.status is OrderStatus.AWAITING_PAYMENT

    with pytest.raises(IdempotencyConflict):
        service.cancel(first.order_id, expected_version=first.version,
                       idempotency_key="checkout", reason="user_cancel", now=NOW)
    stored = store.get(first.order_id)
    assert stored is not None and stored.status is OrderStatus.AWAITING_PAYMENT


def test_double_payment_is_rejected_and_same_charge_replays():
    service, _, store, _ = make_service()
    awaiting = create_awaiting(service)
    paid = service.mark_paid(awaiting.order_id, payment_for(awaiting),
                             now=NOW + timedelta(minutes=1))

    replay = service.mark_paid(awaiting.order_id,
                               payment_for(awaiting, charge_id="charge-1"),
                               now=NOW + timedelta(minutes=2))
    assert replay.payment is not None
    assert replay.payment.charge_id == "charge-1"

    with pytest.raises(DuplicatePaymentError):
        service.mark_paid(awaiting.order_id,
                          payment_for(awaiting, charge_id="charge-2"),
                          now=NOW + timedelta(minutes=3))
    stored = store.get(paid.order_id)
    assert stored is not None
    assert stored.payment is not None
    assert stored.payment.charge_id == "charge-1"
    assert len([
        e for e in stored.history if e.to_status is OrderStatus.PAID
    ]) == 1


def test_expiry_cancels_reservation_and_late_payment_is_blocked():
    service, _, _, _ = make_service(ttl=timedelta(minutes=1))
    awaiting = create_awaiting(service)
    expired = service.expire_if_due(awaiting.order_id,
                                    now=NOW + timedelta(minutes=2))
    assert expired.status is OrderStatus.CANCELLED
    assert expired.financial_state is FinancialState.NONE
    assert expired.failure_reason == "reservation_expired"

    replay = service.expire_if_due(awaiting.order_id,
                                   now=NOW + timedelta(minutes=3))
    assert replay.version == expired.version

    with pytest.raises(PaymentAfterExpiry):
        service.mark_paid(awaiting.order_id, payment_for(awaiting),
                          now=NOW + timedelta(minutes=4))


def test_mark_paid_rejects_payment_after_reservation_even_before_sweep():
    """S1: статус ещё awaiting_payment, но резерв истёк — не активируем."""
    service, _, store, _ = make_service(ttl=timedelta(minutes=1))
    awaiting = create_awaiting(service)
    assert awaiting.reservation_until == NOW + timedelta(minutes=1)

    with pytest.raises(PaymentAfterExpiry) as exc:
        service.mark_paid(
            awaiting.order_id,
            payment_for(awaiting, paid_at=NOW + timedelta(minutes=2)),
            now=NOW + timedelta(minutes=2))
    assert exc.value.reason == "reservation_expired"

    stored = store.get(awaiting.order_id)
    assert stored is not None
    assert stored.status is OrderStatus.AWAITING_PAYMENT
    assert stored.payment is None
    assert stored.financial_state is FinancialState.AWAITING_PAYMENT

    # Ровно на границе резерва платёж уже не принимается.
    with pytest.raises(PaymentAfterExpiry):
        service.mark_paid(
            awaiting.order_id, payment_for(awaiting),
            now=NOW + timedelta(minutes=1))


def test_zero_and_admin_authorization_create_no_payment_fact():
    values = all_prices()
    values[price_key(ProductKey.PERSONALITY)] = 0
    service, _, _, _ = make_service(values=values)
    zero = create_awaiting(service)
    authorized = service.authorize_free(zero.order_id,
                                        expected_version=zero.version,
                                        idempotency_key="free-1",
                                        now=NOW)
    assert authorized.status is OrderStatus.AUTHORIZED_UNPAID
    assert authorized.payment is None
    assert authorized.financial_state is FinancialState.ZERO_PRICE
    assert authorized.authorization_ref.startswith("zero_price:")
    assert authorized.is_free_authorization is True
    replay = service.authorize_free(zero.order_id,
                                    expected_version=zero.version,
                                    idempotency_key="free-1", now=NOW)
    assert replay.version == authorized.version

    viewer = ViewerContext(user_id=1, is_global_admin=True,
                           global_admin_acl=True)
    admin_ctx = ctx(viewer=viewer)
    admin = create_awaiting(service, context=admin_ctx, key="checkout-2",
                            quotes_key="quote-2")
    admin_authorized = service.authorize_free(
        admin.order_id, expected_version=admin.version,
        idempotency_key="free-admin", now=NOW)
    assert admin_authorized.payment is None
    assert admin_authorized.status is OrderStatus.AUTHORIZED_UNPAID
    assert admin_authorized.financial_state is FinancialState.ADMIN_BYPASS
    admin_exec = service.start_execution(
        admin_authorized.order_id, expected_version=admin_authorized.version,
        idempotency_key="admin-exec", now=NOW + timedelta(minutes=1))
    admin_done = service.mark_delivered(
        admin_exec.order_id, expected_version=admin_exec.version,
        idempotency_key="admin-done", execution_ref="session:admin",
        now=NOW + timedelta(minutes=2))
    assert admin_done.status is OrderStatus.DELIVERED
    assert admin_done.payment is None

    with pytest.raises(PaymentStateError):
        paid_awaiting = create_awaiting(
            service, product=ProductKey.AVATAR, key="checkout-3",
            quotes_key="quote-3")
        service.authorize_free(paid_awaiting.order_id,
                               expected_version=paid_awaiting.version,
                               idempotency_key="free-paid", now=NOW)


def test_free_authorization_delivers_or_cancels_without_refund_semantics():
    """S3: бесплатный/admin заказ не становится paid и не даёт «возврат»."""
    values = all_prices()
    values[price_key(ProductKey.PERSONALITY)] = 0
    service, _, store, _ = make_service(values=values)
    awaiting = create_awaiting(service)
    authorized = service.authorize_free(
        awaiting.order_id, expected_version=awaiting.version,
        idempotency_key="free-ok", now=NOW)
    assert authorized.status is OrderStatus.AUTHORIZED_UNPAID
    assert authorized.financial_state is FinancialState.ZERO_PRICE
    assert authorized.payment is None

    executing = service.start_execution(
        authorized.order_id, expected_version=authorized.version,
        idempotency_key="free-exec", now=NOW + timedelta(minutes=1))
    delivered = service.mark_delivered(
        executing.order_id, expected_version=executing.version,
        idempotency_key="free-done", execution_ref="session:free",
        now=NOW + timedelta(minutes=2))
    assert delivered.status is OrderStatus.DELIVERED
    assert delivered.payment is None

    # Отмена бесплатного запуска — cancelled, без refund-записи.
    again = create_awaiting(service, key="checkout-free-2",
                            quotes_key="quote-free-2")
    free = service.authorize_free(
        again.order_id, expected_version=again.version,
        idempotency_key="free-2", now=NOW)
    executing2 = service.start_execution(
        free.order_id, expected_version=free.version,
        idempotency_key="free-exec-2", now=NOW + timedelta(minutes=1))
    cancelled = service.cancel(
        executing2.order_id, expected_version=executing2.version,
        idempotency_key="free-cancel", reason="free_launch_failed",
        now=NOW + timedelta(minutes=2))
    assert cancelled.status is OrderStatus.CANCELLED
    assert cancelled.payment is None
    assert cancelled.refund is None
    assert cancelled.financial_state is FinancialState.ZERO_PRICE
    assert order_outcome_text(cancelled) == FREE_CANCELLED_TEXT
    assert "Возвращено" not in order_outcome_text(cancelled)

    # Отмена до исполнения тоже разрешена и не требует refund.
    third = create_awaiting(service, key="checkout-free-3",
                            quotes_key="quote-free-3")
    free3 = service.authorize_free(
        third.order_id, expected_version=third.version,
        idempotency_key="free-3", now=NOW)
    cancelled3 = service.cancel(
        free3.order_id, expected_version=free3.version,
        idempotency_key="free-cancel-3", reason="user_cancel", now=NOW)
    assert cancelled3.status is OrderStatus.CANCELLED
    assert order_outcome_text(cancelled3) == FREE_CANCELLED_TEXT

    # Бесплатный заказ нельзя провести через Stars-refund.
    with pytest.raises(RefundNotAllowed):
        service.mark_refunded(
            free3.order_id,
            RefundRecord(refund_id="free-refund", amount_xtr=0,
                         reason_code="no_charge", status="confirmed",
                         created_at=NOW, confirmed_at=NOW),
            expected_version=cancelled3.version,
            idempotency_key="free-refund", now=NOW)
    stored = store.get(free3.order_id)
    assert stored is not None and stored.status is OrderStatus.CANCELLED


def test_cancel_requires_refund_after_payment_fact():
    service, _, _, _ = make_service()
    paid = make_paid(service)
    with pytest.raises(RefundRequiredError):
        service.cancel(paid.order_id, expected_version=paid.version,
                       idempotency_key="cancel-paid", reason="user_cancel",
                       now=NOW + timedelta(minutes=2))


# ---------------------------------------------------------------------------
# §4.3 — матрица возвратов
# ---------------------------------------------------------------------------


def test_refund_matrix_full_partial_none_and_reason_codes():
    service, _, _, _ = make_service()
    paid = make_paid(service)
    assert paid.payment is not None
    amount = paid.payment.amount_xtr

    full_cases = {
        RefundScenario.ACTIVATION_FAILED: RefundReason.SERVICE_NOT_DELIVERED,
        RefundScenario.BUYER_CANCELLED_BEFORE_EXECUTION:
            RefundReason.BUYER_CANCELLED_BEFORE_EXECUTION,
        RefundScenario.MODERATION_VOTE_NOT_PASSED:
            RefundReason.MODERATION_VOTE_NOT_PASSED,
        RefundScenario.MODERATION_TARGET_UNAVAILABLE:
            RefundReason.TARGET_UNAVAILABLE,
        RefundScenario.SYSTEM_DELIVERY_FAILURE:
            RefundReason.SYSTEM_FAILURE_CONTRACT_UNMET,
    }
    for scenario, reason in full_cases.items():
        decision = decide_refund(scenario, paid)
        assert decision.kind is RefundKind.FULL, scenario
        assert decision.reason is reason, scenario
        assert decision.amount_xtr == amount
        assert decision.requires_stars_refund is True
        assert decision.should_call_refund_api is True

    late = decide_refund(RefundScenario.LATE_PAYMENT_AFTER_EXPIRY, paid,
                         payment_amount_xtr=amount)
    assert late.kind is RefundKind.FULL
    assert late.reason is RefundReason.LATE_PAYMENT_NO_SLOT
    assert late.amount_xtr == amount

    none_cases = {
        RefundScenario.CHECKOUT_CLOSED_UNPAID:
            RefundReason.CHECKOUT_CLOSED_UNPAID,
        RefundScenario.FREE_OR_ADMIN_FAILED: RefundReason.NO_CHARGE,
        RefundScenario.BUYER_VOLUNTARY_CANCEL:
            RefundReason.VOLUNTARY_CANCEL_AFTER_START,
        RefundScenario.COLLECTIVE_VOTE_LOST: RefundReason.VOTE_LOST_NO_REFUND,
        RefundScenario.SANCTION_COMPLETED: RefundReason.DELIVERED_FINAL,
        RefundScenario.DUPLICATE_OR_REPLAY:
            RefundReason.REPLAY_ALREADY_HANDLED,
    }
    for scenario, reason in none_cases.items():
        decision = decide_refund(scenario, paid)
        assert decision.kind is RefundKind.NONE, scenario
        assert decision.reason is reason, scenario
        assert decision.amount_xtr == 0
        assert decision.should_call_refund_api is False

    partial = decide_refund(RefundScenario.CREDIT_PACK_PARTIAL_USE, paid,
                            credit_amount_xtr=40)
    assert partial.kind is RefundKind.PARTIAL
    assert partial.reason is RefundReason.PARTIAL_CREDITS_REVOKED
    assert partial.amount_xtr == 40
    assert partial.requires_stars_refund is False
    assert partial.requires_ledger_reversal is True

    unknown_partial = decide_refund(RefundScenario.CREDIT_PACK_PARTIAL_USE, paid)
    assert unknown_partial.kind is RefundKind.NONE
    assert unknown_partial.manual_review is True

    admin_stop = decide_refund(RefundScenario.ADMIN_EMERGENCY_STOP, paid)
    assert admin_stop.kind is RefundKind.NONE
    assert admin_stop.reason is RefundReason.ADMIN_STOP_MANUAL_REVIEW
    assert admin_stop.manual_review is True


def test_refund_matrix_full_scenario_on_zero_charge_never_calls_api():
    values = all_prices()
    values[price_key(ProductKey.PERSONALITY)] = 0
    service, _, _, _ = make_service(values=values)
    awaiting = create_awaiting(service)
    free = service.authorize_free(awaiting.order_id,
                                  expected_version=awaiting.version,
                                  idempotency_key="free", now=NOW)
    decision = decide_refund(RefundScenario.ACTIVATION_FAILED, free)
    assert decision.kind is RefundKind.NONE
    assert decision.reason is RefundReason.NO_CHARGE
    assert decision.should_call_refund_api is False


def test_mark_refunded_requires_confirmed_refund_and_updates_financial_state():
    service, _, _, _ = make_service()
    paid = make_paid(service)
    pending = RefundRecord(refund_id="refund-1", amount_xtr=100,
                           reason_code="service_not_delivered",
                           status="pending", created_at=NOW)
    pending_order = service.record_refund_pending(
        paid.order_id, pending, expected_version=paid.version,
        idempotency_key="refund-pending", now=NOW + timedelta(minutes=2))
    assert pending_order.financial_state is FinancialState.REFUND_PENDING
    assert pending_order.status is OrderStatus.PAID

    with pytest.raises(RefundNotAllowed):
        service.mark_refunded(pending_order.order_id, pending,
                              expected_version=pending_order.version,
                              idempotency_key="refund-bad", now=NOW)

    confirmed = RefundRecord(refund_id="refund-1", amount_xtr=100,
                             reason_code="service_not_delivered",
                             status="confirmed", created_at=NOW,
                             confirmed_at=NOW + timedelta(minutes=3))
    refunded = service.mark_refunded(
        pending_order.order_id, confirmed,
        expected_version=pending_order.version,
        idempotency_key="refund-confirmed", now=NOW + timedelta(minutes=3))
    assert refunded.status is OrderStatus.REFUNDED
    assert refunded.financial_state is FinancialState.REFUNDED
    assert refunded.is_terminal


def test_mark_refunded_rejects_zero_and_partial_stars_refund():
    service, _, store, _ = make_service()
    paid = make_paid(service)
    zero = RefundRecord(refund_id="refund-zero", amount_xtr=0,
                        reason_code="service_not_delivered",
                        status="confirmed", created_at=NOW,
                        confirmed_at=NOW + timedelta(minutes=3))
    with pytest.raises(RefundNotAllowed):
        service.mark_refunded(paid.order_id, zero, expected_version=paid.version,
                              idempotency_key="refund-zero", now=NOW)
    partial = RefundRecord(refund_id="refund-partial", amount_xtr=50,
                           reason_code="service_not_delivered",
                           status="confirmed", created_at=NOW,
                           confirmed_at=NOW + timedelta(minutes=3))
    with pytest.raises(RefundNotAllowed):
        service.mark_refunded(paid.order_id, partial,
                              expected_version=paid.version,
                              idempotency_key="refund-partial", now=NOW)
    stored = store.get(paid.order_id)
    assert stored is not None and stored.payment is not None
    assert stored.status is OrderStatus.PAID
    assert stored.financial_state is FinancialState.STARS_PAID


def test_moderation_and_vote_require_typed_target_before_payment():
    service, catalog, _, _ = make_service()
    blocked = catalog.evaluate(ProductKey.MODERATION, ctx())
    assert blocked.can_purchase is False
    assert UnavailableReason.TARGET_UNAVAILABLE in blocked.reasons
    blocked_vote = catalog.evaluate(ProductKey.PERSONALITY_VOTE, ctx())
    assert blocked_vote.can_purchase is False
    assert UnavailableReason.TARGET_UNAVAILABLE in blocked_vote.reasons

    target = {"chat_id": CHAT_ID, "message_id": 55, "action": "delete"}
    quoted = create_quoted(
        service, product=ProductKey.MODERATION,
        context=ctx(target=target), key="quote-moderation")
    assert quoted.quote.terms["params"] == target
    # A target claiming another chat is not accepted.
    foreign = catalog.evaluate(
        ProductKey.MODERATION,
        ctx(target={"chat_id": CHAT_ID + 1, "message_id": 55}))
    assert foreign.can_purchase is False
    assert UnavailableReason.TARGET_UNAVAILABLE in foreign.reasons


def test_image_generation_requires_prompt_and_minimum_meaningful_length():
    """F2: без prompt товар не продаётся; пустой/слишком короткий — отказ.

    Сервер остаётся авторитетным (evaluate/build_quote), prompt не обрезается
    искусственной квотой: только пустой/пробельный/1-2-символьный ввод
    считается недоступной целью.
    """
    values = dict(all_prices())
    values[price_key(ProductKey.IMAGE_GENERATION)] = 10
    _, catalog, _, _ = make_service(values=values)

    missing = catalog.evaluate(ProductKey.IMAGE_GENERATION, ctx())
    assert missing.can_purchase is False
    assert UnavailableReason.TARGET_UNAVAILABLE in missing.reasons

    for bad in ("", "   ", "a", "ab"):
        offer = catalog.evaluate(
            ProductKey.IMAGE_GENERATION, ctx(target={"prompt": bad}))
        assert offer.can_purchase is False, repr(bad)
        assert UnavailableReason.TARGET_UNAVAILABLE in offer.reasons, repr(bad)

    # Минимум осмысленности пройден; длинный текст не обрезается.
    long_prompt = "кот" + " в космосе" * 80
    ready = catalog.evaluate(
        ProductKey.IMAGE_GENERATION, ctx(target={"prompt": long_prompt}))
    assert ready.can_purchase is True
    assert ready.price_xtr == 10
    quote = catalog.build_quote(
        ProductKey.IMAGE_GENERATION,
        ctx(target={"prompt": long_prompt}), buyer_user_id=BUYER_ID)
    assert quote.terms["prompt"] == long_prompt
    assert quote.list_price_xtr == 10


def test_refund_attention_guards_terminal_and_confirmed_refunds():
    """S2: attention не трогает терминальные/неоплаченные заказы."""
    service, _, store, _ = make_service()
    paid = make_paid(service)
    confirmed = RefundRecord(
        refund_id="rf-final", amount_xtr=100,
        reason_code="service_not_delivered", status="confirmed",
        created_at=NOW, confirmed_at=NOW + timedelta(minutes=3))
    refunded = service.mark_refunded(
        paid.order_id, confirmed, expected_version=paid.version,
        idempotency_key="refund-final", now=NOW + timedelta(minutes=3))
    assert refunded.status is OrderStatus.REFUNDED

    stale = RefundRecord(
        refund_id="rf-stale", amount_xtr=100,
        reason_code="service_not_delivered", status="attention",
        created_at=NOW)
    with pytest.raises(RefundNotAllowed):
        service.mark_refund_attention(
            refunded.order_id, stale, expected_version=refunded.version,
            idempotency_key="rf-stale", now=NOW + timedelta(minutes=4))
    stored = store.get(refunded.order_id)
    assert stored is not None
    assert stored.status is OrderStatus.REFUNDED
    assert stored.financial_state is FinancialState.REFUNDED
    assert stored.refund is not None
    assert stored.refund.refund_id == "rf-final"
    assert stored.refund.confirmed_at == NOW + timedelta(minutes=3)

    # Неоплаченные draft/cancelled заказы не получают финансовый «attention».
    draft = service.create_draft(buyer_user_id=BUYER_ID,
                                 product_key=ProductKey.PERSONALITY,
                                 chat_id=CHAT_ID, now=NOW)
    with pytest.raises(RefundNotAllowed):
        service.mark_refund_attention(
            draft.order_id, stale, expected_version=draft.version,
            idempotency_key="rf-draft", now=NOW)

    awaiting = create_awaiting(service, key="checkout-cancel",
                               quotes_key="quote-cancel")
    cancelled = service.cancel(
        awaiting.order_id, expected_version=awaiting.version,
        idempotency_key="cancel", reason="user_cancel", now=NOW)
    with pytest.raises(RefundNotAllowed):
        service.mark_refund_attention(
            cancelled.order_id, stale, expected_version=cancelled.version,
            idempotency_key="rf-cancelled", now=NOW)

    # Оплаченный заказ с незавершённым возвратом — допустимый attention.
    paid2 = make_paid(service, charge_id="charge-2")
    pending = RefundRecord(
        refund_id="rf-pending", amount_xtr=100,
        reason_code="service_not_delivered", status="pending",
        created_at=NOW)
    pending_order = service.record_refund_pending(
        paid2.order_id, pending, expected_version=paid2.version,
        idempotency_key="rf-pending", now=NOW + timedelta(minutes=2))
    attention = RefundRecord(
        refund_id="rf-pending", amount_xtr=100,
        reason_code="service_not_delivered", status="attention",
        created_at=NOW)
    marked = service.mark_refund_attention(
        pending_order.order_id, attention,
        expected_version=pending_order.version,
        idempotency_key="rf-attention", now=NOW + timedelta(minutes=3))
    assert marked.status is OrderStatus.PAID
    assert marked.financial_state is FinancialState.REFUND_ATTENTION
    assert marked.payment is not None


# ---------------------------------------------------------------------------
# §4.1 — payload, pre-checkout, successful_payment, ledger
# ---------------------------------------------------------------------------


def test_payload_roundtrip_and_integrity_checks():
    payload = encode_invoice_payload(order_id="order-1", nonce="nonce-1",
                                     amount_xtr=77, secret=SECRET)
    decoded = decode_invoice_payload(payload, secret=SECRET)
    assert decoded.order_id == "order-1"
    assert decoded.nonce == "nonce-1"
    assert decoded.amount_xtr == 77
    assert len(payload.encode("utf-8")) <= 128

    tampered = payload.replace("|77|", "|78|")
    with pytest.raises(PayloadIntegrityError):
        decode_invoice_payload(tampered, secret=SECRET)
    with pytest.raises(PayloadIntegrityError):
        decode_invoice_payload(payload, secret=b"another-secret-0123456789")
    with pytest.raises(Exception):
        decode_invoice_payload("garbage", secret=SECRET)


def test_precheckout_approves_matching_request():
    service, catalog, _, _ = make_service()
    awaiting = create_awaiting(service)
    approval = validate_pre_checkout(precheckout(awaiting), order=awaiting,
                                     catalog=catalog, secret=SECRET,
                                     context=ctx(), now=NOW)
    assert approval.order_id == awaiting.order_id
    assert approval.amount_xtr == 100
    assert approval.quote_revision == 1
    assert approval.nonce == awaiting.quote.nonce


@pytest.mark.parametrize("mutate,error", [
    (lambda req: PreCheckoutRequest(
        req.pre_checkout_query_id, req.payer_user_id, req.currency,
        req.total_amount + 1, req.invoice_payload), AmountMismatchError),
    (lambda req: PreCheckoutRequest(
        req.pre_checkout_query_id, req.payer_user_id, "USD",
        req.total_amount, req.invoice_payload), CurrencyMismatchError),
    (lambda req: PreCheckoutRequest(
        req.pre_checkout_query_id, req.payer_user_id + 1, req.currency,
        req.total_amount, req.invoice_payload), PayerMismatchError),
])
def test_precheckout_rejects_amount_currency_and_payer(mutate, error):
    service, catalog, _, _ = make_service()
    awaiting = create_awaiting(service)
    with pytest.raises(error):
        validate_pre_checkout(mutate(precheckout(awaiting)), order=awaiting,
                              catalog=catalog, secret=SECRET, now=NOW)


def test_precheckout_rejects_tampered_payload_and_nonce():
    service, catalog, _, _ = make_service()
    awaiting = create_awaiting(service)
    bad_payload = invoice_payload(awaiting).replace("|100|", "|99|")
    with pytest.raises(PayloadIntegrityError):
        validate_pre_checkout(precheckout(awaiting, payload=bad_payload),
                              order=awaiting, catalog=catalog, secret=SECRET,
                              now=NOW)

    wrong_nonce_payload = invoice_payload(awaiting, nonce="other-nonce")
    with pytest.raises(PayloadIntegrityError):
        validate_pre_checkout(
            precheckout(awaiting, payload=wrong_nonce_payload), order=awaiting,
            catalog=catalog, secret=SECRET, now=NOW)


def test_precheckout_rejects_stale_quote_after_price_change():
    values = all_prices()
    service, catalog, _, _ = make_service(values=values)
    awaiting = create_awaiting(service)
    values[price_key(ProductKey.PERSONALITY)] = 120

    with pytest.raises(PriceChangedError) as exc:
        validate_pre_checkout(precheckout(awaiting), order=awaiting,
                              catalog=catalog, secret=SECRET, now=NOW)
    assert exc.value.quoted_price == 100
    assert exc.value.current_price == 120

    requoted = service.freeze_quote(awaiting.order_id, context=ctx(),
                                    expected_version=awaiting.version,
                                    idempotency_key="requote", now=NOW)
    assert requoted.status is OrderStatus.QUOTED
    assert requoted.quote is not None
    assert requoted.quote.revision == 2
    assert requoted.quote.list_price_xtr == 120
    assert requoted.quote.nonce != awaiting.quote.nonce


def test_precheckout_rejects_expired_reservation_and_non_awaiting_order():
    service, catalog, _, _ = make_service(ttl=timedelta(minutes=1))
    awaiting = create_awaiting(service)
    with pytest.raises(OrderNotPayableError):
        validate_pre_checkout(precheckout(awaiting), order=awaiting,
                              catalog=catalog, secret=SECRET,
                              now=NOW + timedelta(minutes=2))

    quoted = create_quoted(service, key="quote-2")
    with pytest.raises(OrderNotPayableError):
        validate_pre_checkout(precheckout(quoted), order=quoted,
                              catalog=catalog, secret=SECRET, now=NOW)


def test_successful_payment_credits_once_and_replays():
    service, _, store, _ = make_service()
    awaiting = create_awaiting(service)
    ledger = InMemoryPaymentLedger()

    first = verify_successful_payment(successful(awaiting), order=awaiting,
                                      secret=SECRET, ledger=ledger, now=NOW)
    assert first.outcome is PaymentOutcome.CREDITED
    assert first.accepted is True
    assert ledger.balance_xtr() == 100

    paid = service.mark_paid(awaiting.order_id, payment_for(awaiting),
                             now=NOW + timedelta(minutes=1))
    replay = verify_successful_payment(successful(awaiting), order=paid,
                                       secret=SECRET, ledger=ledger,
                                       now=NOW + timedelta(minutes=2))
    assert replay.outcome is PaymentOutcome.REPLAYED
    assert replay.accepted is True
    assert ledger.balance_xtr() == 100
    assert len([e for e in ledger.entries_for_order(awaiting.order_id)
                if e.kind is LedgerKind.PAYMENT_CREDIT]) == 1

    with pytest.raises(AmountMismatchError):
        verify_successful_payment(successful(paid, amount=99), order=paid,
                                  secret=SECRET, ledger=ledger, now=NOW)


def test_duplicate_charge_creates_no_second_effect_and_refund_decision():
    service, _, _, _ = make_service()
    paid = make_paid(service)
    ledger = InMemoryPaymentLedger()
    first = verify_successful_payment(successful(paid, charge_id="charge-1"),
                                      order=paid, secret=SECRET, ledger=ledger,
                                      now=NOW)
    assert first.outcome is PaymentOutcome.REPLAYED
    assert ledger.balance_xtr() == 100

    duplicate = verify_successful_payment(
        successful(paid, charge_id="charge-2"), order=paid, secret=SECRET,
        ledger=ledger, now=NOW + timedelta(minutes=1))
    assert duplicate.outcome is PaymentOutcome.DUPLICATE_CHARGE
    assert duplicate.accepted is False
    assert ledger.balance_xtr() == 100  # второй эффект не создан
    assert duplicate.ledger_entry is not None
    assert duplicate.ledger_entry.kind is LedgerKind.DUPLICATE_CHARGE
    assert duplicate.refund_decision is not None
    assert duplicate.refund_decision.kind is RefundKind.FULL
    assert duplicate.refund_decision.reason is RefundReason.DUPLICATE_CHARGE_REFUND
    assert duplicate.refund_decision.amount_xtr == 100


def test_late_payment_after_expiry_is_recorded_and_fully_refunded():
    service, _, _, _ = make_service(ttl=timedelta(minutes=1))
    awaiting = create_awaiting(service)
    cancelled = service.expire_if_due(awaiting.order_id,
                                      now=NOW + timedelta(minutes=2))
    assert cancelled.status is OrderStatus.CANCELLED
    ledger = InMemoryPaymentLedger()

    late = verify_successful_payment(successful(awaiting), order=cancelled,
                                     secret=SECRET, ledger=ledger,
                                     now=NOW + timedelta(minutes=3))
    assert late.outcome is PaymentOutcome.LATE_PAYMENT
    assert late.accepted is False
    assert ledger.balance_xtr() == 100  # финансовый факт сохранён
    assert late.ledger_entry is not None
    assert late.ledger_entry.kind is LedgerKind.LATE_PAYMENT_CREDIT
    assert late.refund_decision is not None
    assert late.refund_decision.kind is RefundKind.FULL
    assert late.refund_decision.reason is RefundReason.LATE_PAYMENT_NO_SLOT


def test_successful_payment_uses_frozen_quote_not_current_catalog_price():
    values = all_prices()
    service, _, _, _ = make_service(values=values)
    awaiting = create_awaiting(service)
    values[price_key(ProductKey.PERSONALITY)] = 500
    ledger = InMemoryPaymentLedger()

    # Pre-checkout отклонил бы новую цену, но уже подтверждённый платёж
    # сверяется с замороженной quote и не теряет финансовый факт.
    verified = verify_successful_payment(successful(awaiting), order=awaiting,
                                         secret=SECRET, ledger=ledger, now=NOW)
    assert verified.outcome is PaymentOutcome.CREDITED
    assert verified.amount_xtr == 100
    assert ledger.balance_xtr() == 100


def test_unsolicited_payment_for_zero_price_order_is_refunded():
    values = all_prices()
    values[price_key(ProductKey.PERSONALITY)] = 0
    service, _, _, _ = make_service(values=values)
    awaiting = create_awaiting(service)
    ledger = InMemoryPaymentLedger()

    result = verify_successful_payment(successful(awaiting, amount=50),
                                       order=awaiting, secret=SECRET,
                                       ledger=ledger, now=NOW)
    assert result.outcome is PaymentOutcome.UNSOLICITED_PAYMENT
    assert result.accepted is False
    assert ledger.balance_xtr() == 50
    assert result.refund_decision is not None
    assert result.refund_decision.kind is RefundKind.FULL
    assert result.refund_decision.reason is RefundReason.UNSOLICITED_PAYMENT_REFUND


def test_refund_ledger_is_idempotent_and_rejects_second_confirmed_refund():
    ledger = InMemoryPaymentLedger()
    first = record_refund_result(order_id="o1", refund_id="r1",
                                 charge_id="charge-1", amount_xtr=100,
                                 confirmed=True, ledger=ledger, now=NOW)
    assert first.kind is LedgerKind.REFUND_CONFIRMED
    assert ledger.balance_xtr() == -100

    again = record_refund_result(order_id="o1", refund_id="r1",
                                 charge_id="charge-1", amount_xtr=100,
                                 confirmed=True, ledger=ledger, now=NOW)
    assert again.entry_id == first.entry_id
    assert ledger.balance_xtr() == -100

    with pytest.raises(DuplicateRefundError):
        record_refund_result(order_id="o1", refund_id="r2",
                             charge_id="charge-1", amount_xtr=100,
                             confirmed=True, ledger=ledger, now=NOW)

    attention = record_refund_result(order_id="o1", refund_id="r3",
                                     charge_id="charge-1", amount_xtr=100,
                                     confirmed=False, ledger=ledger, now=NOW)
    assert attention.kind is LedgerKind.REFUND_ATTENTION
    assert attention.requires_refund is True
    assert ledger.balance_xtr() == -100


def test_ledger_balance_after_payment_and_confirmed_refund():
    service, _, _, _ = make_service()
    awaiting = create_awaiting(service)
    ledger = InMemoryPaymentLedger()
    verify_successful_payment(successful(awaiting), order=awaiting,
                              secret=SECRET, ledger=ledger, now=NOW)
    assert ledger.balance_xtr() == 100

    record_refund_result(order_id=awaiting.order_id, refund_id="r1",
                         charge_id="charge-1", amount_xtr=100, confirmed=True,
                         ledger=ledger, now=NOW + timedelta(minutes=2))
    assert ledger.balance_xtr() == 0


def test_transition_table_is_explicit_and_terminal_states_have_no_exits():
    assert ALLOWED_TRANSITIONS[OrderStatus.DRAFT] == {
        OrderStatus.QUOTED, OrderStatus.CANCELLED}
    assert ALLOWED_TRANSITIONS[OrderStatus.REFUNDED] == frozenset()
    assert ALLOWED_TRANSITIONS[OrderStatus.CANCELLED] == frozenset()
    assert OrderStatus.DELIVERED in ALLOWED_TRANSITIONS[OrderStatus.EXECUTING]
