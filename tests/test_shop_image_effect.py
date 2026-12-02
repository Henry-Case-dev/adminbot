"""IMAGE-STARS-CREDITS-20261107 — real shop effect for image generation.

No real network/provider/Telegram calls: the provider is faked at its
existing seam ``services.image_generation.generate`` and the Telegram photo
send at ``services.telegram_send.send_photo_with_id``. Durable store,
``task_jobs`` and ``mca_bot_outputs`` are real SQLite (tmp).
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services import image_generation
from services import worker_budget
from services.database import DatabaseService
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
)
from services.shop_context import (
    AccessSnapshot,
    ShopContextProvider,
    SlotState,
    ViewerContext,
)
from services.shop_execution import (
    CHECKPOINT_EFFECT_DELIVERING_PREFIX,
    CHECKPOINT_EFFECT_DONE_PREFIX,
    CHECKPOINT_EFFECT_PRODUCED_PREFIX,
    ShopEffectFailed,
    ShopEffectRegistry,
    ShopOrderExecuteWorker,
    register_effect,
    default_effect_registry,
)
from services.shop_grants import ConsumeOutcome
from services.shop_image_effect import (
    build_image_generation_handler,
    effect_key_for,
)
from services.shop_orders import (
    FinancialState,
    OrderService,
    OrderStatus,
)
from services.shop_runtime import TaskJobExecutionQueue
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from services.stars_payments import LedgerKind, encode_invoice_payload

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
CHAT = -1005778012842
BUYER = 7001
SECRET = b"image-shop-secret-0123456789abcdef"
PROMPT = "нарисуй кота-космонавта в стиле ретро-футуризма"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
#: Durable, non-cancellable pre-send hold identity (design contract).
DELIVERY_HOLD_KEY_PREFIX = "shop-delivery-hold:"


class FakeBot:
    def __init__(self):
        self.invoices = []
        self.precheckout = []

    async def create_invoice_link(self, **kwargs):
        self.invoices.append({"mode": "link", **kwargs})
        return "https://t.me/invoice/test"

    async def send_invoice(self, **kwargs):
        self.invoices.append({"mode": "send", **kwargs})
        return {"invoice_id": "fake"}

    async def answer_pre_checkout_query(self, query_id, **kwargs):
        self.precheckout.append({"query_id": query_id, **kwargs})


class FakeAccess:
    def __init__(self, *, admin=False, allowed=True):
        self.admin = admin
        self.allowed = allowed

    async def snapshot(self, user_id, chat_id):
        viewer = ViewerContext(
            user_id=user_id, is_global_admin=self.admin,
            global_admin_acl=self.admin)
        return AccessSnapshot(self.allowed, viewer)


class FakeSlot:
    async def slot_state(self, **_kwargs):
        return SlotState(True)


class FakeVote:
    async def available(self, chat_id):
        return True


class FakeGrants:
    def __init__(self, *, admin=False, gate=True, consume=True, issue=True):
        self.admin = admin
        self.gate = gate
        self.consume = consume
        self.issue = issue
        self.issued = []
        self.registered = []
        self.consumed = []

    async def is_global_admin(self, user_id, chat_id):
        return self.admin

    async def issue_for_order(self, order):
        if not self.issue:
            return None
        grant_id = f"grant:{order.order_id}"
        self.issued.append((order.order_id, grant_id))
        return grant_id

    async def register_managed_action(self, action_ref, grant_id, scope_key):
        self.registered.append((action_ref, grant_id, scope_key))
        return True

    async def managed_action_gate(self, action_ref, scope_key):
        return (self.gate, "" if self.gate else "emergency_stop")

    async def consume_for_action(self, grant_id, action_key):
        if not self.consume:
            return ConsumeOutcome(False, "grant_revoked")
        self.consumed.append((grant_id, action_key))
        return ConsumeOutcome(True, "", True, 1)


def settings_values(*, image_price=30, image_enabled=True):
    return {
        "shop.products.image_generation.price_xtr": image_price,
        "shop.products.image_generation.enabled": image_enabled,
        "shop.products.personality.price_xtr": 100,
    }


class LegacyImageCatalog(ShopCatalog):
    """Fixture: quotes shaped like pre-credit-pack orders.

    The production catalog now sells generation *packages*; the execution
    safety suite below intentionally keeps exercising the legacy one-image
    fulfilment branch (in-flight old orders). New package behaviour is covered
    by ``test_shop_image_credits.py`` with the real catalog.
    """

    def build_quote(self, *args, **kwargs):
        quote = super().build_quote(*args, **kwargs)
        if quote.product_key is not ProductKey.IMAGE_GENERATION:
            return quote
        terms = dict(quote.terms)
        resume_prompt = terms.pop("resume_prompt", PROMPT)
        terms.pop("pack_size", None)
        terms.pop("unit", None)
        terms.pop("pricing_key", None)
        terms["prompt"] = resume_prompt
        return dataclasses.replace(quote, terms=terms)


async def make_stack(tmp_path, monkeypatch, *, image_price=30,
                     provider_ok=True, grants=None, admin=False,
                     handler_factory=None, bot_user_id=None):
    path = str(tmp_path / "shop.db")
    db = DatabaseService(path)
    await db.initialize()
    store = SQLiteShopStore(path)
    catalog = LegacyImageCatalog(settings=MappingSettings(
        settings_values(image_price=image_price)))
    orders = OrderService(store, catalog, reservation_ttl=timedelta(minutes=15))
    effects = ShopEffectRegistry()
    bot = FakeBot()
    sends: list = []
    generate_calls: list = []
    budget_calls: list = []
    release_calls: list = []
    budget_state = {"used": 0}

    async def fake_send_photo_with_id(bot_arg, chat_id, photo,
                                      reply_to_message_id=None):
        sends.append({"chat_id": int(chat_id),
                      "filename": getattr(photo, "filename", ""),
                      "reply_to": reply_to_message_id})
        return 9000 + len(sends)

    async def fake_generate(prompt, *, chat_id=None, correlation_id=None,
                            timeout=None, consume_budget=True, retry=True):
        generate_calls.append({"prompt": prompt, "chat_id": chat_id,
                               "correlation_id": correlation_id})
        if not provider_ok:
            return image_generation.GenerationResult(
                ok=False, reason="provider_unavailable")
        return image_generation.GenerationResult(
            ok=True, content=PNG, filename="fake.png")

    async def fake_budget_consume(pg, scope, metric, amount=1):
        budget_calls.append({"scope": scope, "metric": metric,
                             "amount": amount})
        budget_state["used"] += int(amount)
        return True

    async def fake_budget_release(pg, scope, metric):
        release_calls.append({"scope": scope, "metric": metric})
        budget_state["used"] = max(0, budget_state["used"] - 1)
        return True

    monkeypatch.setattr("services.telegram_send.send_photo_with_id",
                        fake_send_photo_with_id)
    monkeypatch.setattr(image_generation, "generate", fake_generate)
    monkeypatch.setattr(worker_budget, "consume", fake_budget_consume)
    monkeypatch.setattr(worker_budget, "release_consumption",
                        fake_budget_release)
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))

    grants = grants or FakeGrants(admin=admin)
    if handler_factory is None:
        handler = build_image_generation_handler(
            bot=bot, db=db, bot_user_id=bot_user_id)
    else:
        handler = handler_factory(bot=bot, db=db)
    effects.register(ProductKey.IMAGE_GENERATION, handler)
    provider = ShopContextProvider(
        catalog=catalog, access_port=FakeAccess(admin=admin),
        slot_port=FakeSlot(), vote_port=FakeVote(), effects=effects,
        now_fn=lambda: NOW)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=store, bot=bot,
        execution_queue=TaskJobExecutionQueue(db, grants),
        grant_port=grants, secret=SECRET, now_fn=lambda: NOW,
        context_provider=provider)
    worker = ShopOrderExecuteWorker(
        store=store, orders=orders, grants=grants, effects=effects, db=db,
        poll_seconds=0.05, batch=3, timeout_seconds=5, stale_seconds=1,
        now_fn=lambda: NOW)
    return SimpleNamespace(
        path=path, db=db, store=store, catalog=catalog, orders=orders,
        effects=effects, bot=bot, grants=grants, provider=provider,
        service=service, worker=worker, sends=sends,
        generate_calls=generate_calls, budget_calls=budget_calls,
        release_calls=release_calls, budget_state=budget_state,
        handler=handler)


async def close_stack(stack):
    await stack.db.close()
    stack.store.close()


async def paid_order(stack, *, charge="charge-image-1"):
    result = await stack.service.start_purchase(
        ProductKey.IMAGE_GENERATION, user_id=BUYER, chat_id=CHAT,
        target={"prompt": PROMPT, "reply_to_message_id": 55}, now=NOW)
    order = result.order
    quote = order.quote
    payload = encode_invoice_payload(
        order_id=order.order_id, nonce=quote.nonce,
        amount_xtr=quote.actual_price_xtr, secret=SECRET)
    paid = await stack.service.handle_successful_payment(
        payer_user_id=BUYER, chat_id=CHAT, currency="XTR",
        total_amount=quote.actual_price_xtr, invoice_payload=payload,
        charge_id=charge, paid_at=NOW, now=NOW)
    assert paid.enqueued is True
    return order.order_id, paid.job_id


# ---------------------------------------------------------------------------
# availability
# ---------------------------------------------------------------------------


def test_availability_reflects_only_registered_handlers():
    effects = ShopEffectRegistry()
    assert effects.available(ProductKey.IMAGE_GENERATION) is False
    effects.register(ProductKey.IMAGE_GENERATION, lambda *a, **k: None)
    assert effects.available(ProductKey.IMAGE_GENERATION) is True
    # No handler registered for the other catalogue products.
    for key in (ProductKey.PERSONALITY, ProductKey.TASK,
                ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE,
                ProductKey.AVATAR):
        assert effects.available(key) is False


def test_register_effect_uses_the_existing_registry():
    handler = lambda *a, **k: None  # noqa: E731
    register_effect(ProductKey.IMAGE_GENERATION, handler)
    assert default_effect_registry().available(ProductKey.IMAGE_GENERATION)
    assert default_effect_registry().handler_for(
        ProductKey.IMAGE_GENERATION) is handler


def test_image_product_is_unavailable_without_executor():
    catalog = ShopCatalog(settings=MappingSettings(settings_values()))
    no_handler = catalog.evaluate(
        ProductKey.IMAGE_GENERATION,
        OfferContext(chat_id=CHAT, executor_available=False))
    assert UnavailableReason.EXECUTOR_UNAVAILABLE in no_handler.reasons
    with_handler = catalog.evaluate(
        ProductKey.IMAGE_GENERATION,
        OfferContext(chat_id=CHAT, executor_available=True))
    assert UnavailableReason.EXECUTOR_UNAVAILABLE not in with_handler.reasons


def test_build_quote_freezes_resume_prompt_and_pack_size():
    catalog = ShopCatalog(settings=MappingSettings(settings_values()))
    quote = catalog.build_quote(
        ProductKey.IMAGE_GENERATION,
        OfferContext(chat_id=CHAT, executor_available=True,
                     target={"prompt": PROMPT, "reply_to_message_id": 55}),
        buyer_user_id=BUYER)
    # Пакет покупается без обязательного промпта; prompt исходного запроса
    # сохраняется как связь для автоматического продолжения.
    assert quote.terms["resume_prompt"] == PROMPT
    assert quote.terms["reply_to_message_id"] == 55
    assert quote.terms["pack_size"] == 3


def test_image_quote_without_prompt_sells_package():
    catalog = ShopCatalog(settings=MappingSettings(settings_values()))
    quote = catalog.build_quote(
        ProductKey.IMAGE_GENERATION,
        OfferContext(chat_id=CHAT, executor_available=True),
        buyer_user_id=BUYER)
    assert quote.terms["pack_size"] == 3
    assert "resume_prompt" not in quote.terms
    assert quote.list_price_xtr == 30


def test_image_evaluate_without_prompt_is_available():
    catalog = ShopCatalog(settings=MappingSettings(settings_values()))
    offer = catalog.evaluate(
        ProductKey.IMAGE_GENERATION,
        OfferContext(chat_id=CHAT, executor_available=True))
    assert offer.can_purchase is True
    assert UnavailableReason.TARGET_UNAVAILABLE not in offer.reasons


# ---------------------------------------------------------------------------
# end-to-end effect + delivery receipt
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_paid_order_generates_delivers_and_records_receipt(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, job_id = await paid_order(stack)
        results = await stack.worker.tick()
        assert results and results[0].status == "completed"
        assert results[0].executed is True
        assert len(stack.generate_calls) == 1
        assert len(stack.sends) == 1
        assert stack.sends[0]["chat_id"] == CHAT
        assert stack.sends[0]["reply_to"] == 55

        order = stack.store.get(order_id)
        assert order.status is OrderStatus.DELIVERED
        assert order.execution_ref.startswith("artifact:")
        assert order.financial_state is FinancialState.STARS_PAID

        payload = json.loads(
            (await stack.worker._jobs.get(job_id))["payload"])
        action_key = f"shop:{order_id}:{payload['grant_id']}"
        receipt = await stack.db.get_bot_output_by_correlation(
            CHAT, action_key)
        assert receipt is not None
        assert receipt["content_ref"] == order.execution_ref
        assert receipt["tg_message_id"] == 9001
        assert receipt["output_kind"] == "media_caption"
        assert receipt["source_feature"] == "shop"

        asset_id = order.execution_ref.split(":", 1)[1]
        cursor = await stack.db.db.execute(
            "SELECT asset_id, message_key, asset_kind, chat_id "
            "FROM mca_media_assets WHERE asset_id=?", (asset_id,))
        row = await cursor.fetchone()
        assert row is not None
        assert row["asset_kind"] == "generated"
        assert row["chat_id"] == CHAT
        assert row["message_key"] == effect_key_for(order_id, action_key)
        # F3: the terminal cursor keeps the artifact ref, not the job id.
        job = await stack.worker._jobs.get(job_id)
        assert json.loads(job["payload"])["cursor"] == (
            CHECKPOINT_EFFECT_DONE_PREFIX + asset_id)
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_zero_price_path_generates_without_stars(tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch, image_price=0)
    try:
        result = await stack.service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=BUYER, chat_id=CHAT,
            target={"prompt": PROMPT}, now=NOW)
        assert result.invoice is None
        assert stack.bot.invoices == []
        assert result.order.status is OrderStatus.AUTHORIZED_UNPAID
        results = await stack.worker.tick()
        assert results[0].status == "completed"
        assert len(stack.generate_calls) == 1
        assert len(stack.sends) == 1
        assert stack.store.get(result.order.order_id).status is \
            OrderStatus.DELIVERED
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_admin_bypass_generates_without_stars(tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch, image_price=30,
                             admin=True)
    try:
        result = await stack.service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=BUYER, chat_id=CHAT,
            target={"prompt": PROMPT}, now=NOW)
        assert result.invoice is None
        assert stack.bot.invoices == []
        assert result.order.quote.authorization_source.value == "admin_bypass"
        results = await stack.worker.tick()
        assert results[0].status == "completed"
        assert len(stack.generate_calls) == 1
        assert len(stack.sends) == 1
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_admin_execute_convenience_path_uses_prompt(tmp_path,
                                                          monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch, admin=True)
    try:
        result = await stack.service.admin_execute(
            ProductKey.IMAGE_GENERATION, user_id=BUYER, chat_id=CHAT,
            target={"prompt": PROMPT}, now=NOW)
        assert result.enqueued is True
        results = await stack.worker.tick()
        assert results[0].status == "completed"
        assert len(stack.generate_calls) == 1
        assert stack.store.get(result.order.order_id).status is \
            OrderStatus.DELIVERED
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_start_free_user_convenience_path_uses_prompt(tmp_path,
                                                            monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch, image_price=0)
    try:
        result = await stack.service.start_free_user(
            ProductKey.IMAGE_GENERATION, user_id=BUYER, chat_id=CHAT,
            target={"prompt": PROMPT}, now=NOW)
        assert result.enqueued is True
        results = await stack.worker.tick()
        assert results[0].status == "completed"
        assert len(stack.generate_calls) == 1
        assert stack.store.get(result.order.order_id).status is \
            OrderStatus.DELIVERED
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_paid_order_without_charge_does_not_generate(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        result = await stack.service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=BUYER, chat_id=CHAT,
            target={"prompt": PROMPT}, now=NOW)
        order = result.order
        assert order.status is OrderStatus.AWAITING_PAYMENT
        # Enqueue directly, bypassing the missing successful_payment.
        grant_id = await stack.grants.issue_for_order(order)
        job_id = await TaskJobExecutionQueue(
            stack.db, stack.grants).enqueue(order, grant_id)
        assert job_id is not None
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason == "order_not_authorized"
        assert stack.generate_calls == []
        assert stack.sends == []
        assert stack.store.get(order.order_id).status is \
            OrderStatus.AWAITING_PAYMENT
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_handler_refuses_stars_quote_without_payment(tmp_path,
                                                           monkeypatch):
    import dataclasses

    from services.shop_execution import ShopEffectFailed

    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, _job_id = await paid_order(stack)
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.PAID and order.payment is not None
        # Defence in depth: the worker only starts paid orders, but a direct
        # caller must not turn a STARS quote without a payment fact into a
        # free generation.
        unpaid = dataclasses.replace(
            order, status=OrderStatus.EXECUTING, payment=None)
        with pytest.raises(ShopEffectFailed) as exc:
            await stack.handler(
                unpaid, grant_id="g", job_id="j",
                action_key="shop:test:g")
        assert exc.value.reason_code == "payment_required"
        assert stack.generate_calls == []
        assert stack.sends == []
    finally:
        await close_stack(stack)


# ---------------------------------------------------------------------------
# idempotency / restart
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_handler_replay_by_action_key_does_not_regenerate(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, job_id = await paid_order(stack)
        order = stack.store.get(order_id)
        executing = stack.orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key="manual-start", now=NOW)
        payload = json.loads(
            (await stack.worker._jobs.get(job_id))["payload"])
        action_key = f"shop:{order_id}:{payload['grant_id']}"
        saved = []

        async def checkpoint(cursor):
            saved.append(cursor)
            return True

        first = await stack.handler(
            executing, grant_id=payload["grant_id"], job_id=job_id,
            action_key=action_key, checkpoint=checkpoint)
        second = await stack.handler(
            executing, grant_id=payload["grant_id"], job_id=job_id,
            action_key=action_key, checkpoint=checkpoint)
        assert first == second
        assert first.startswith("artifact:")
        assert len(stack.generate_calls) == 1
        assert len(stack.sends) == 1
        assert saved and saved[0].startswith(CHECKPOINT_EFFECT_PRODUCED_PREFIX)
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_restart_between_effect_and_delivery_redelivers_same_artifact(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, job_id = await paid_order(stack)
        payload = json.loads(
            (await stack.worker._jobs.get(job_id))["payload"])
        action_key = f"shop:{order_id}:{payload['grant_id']}"
        # Simulate the crash point: provider already produced the artifact and
        # the durable checkpoint was written; delivery did not happen.
        production = await image_generation.produce_artifact(
            stack.bot, CHAT, PROMPT, reply_to_message_id=55,
            correlation_id=action_key, source="tool",
            user_id=BUYER, db=stack.db, run_id=action_key,
            action_id="shop", payment_entitlement=True,
            effect_key=effect_key_for(order_id, action_key))
        assert production.artifact is not None
        assert len(stack.generate_calls) == 1
        saved = await stack.worker._jobs.save_checkpoint(
            job_id,
            cursor_token=(CHECKPOINT_EFFECT_PRODUCED_PREFIX
                          + production.artifact.asset_id),
            processed=0)
        assert saved is True

        results = await stack.worker.tick()
        assert results[0].status == "completed"
        # No second provider call: only the seeded production exists.
        assert len(stack.generate_calls) == 1
        assert len(stack.sends) == 1
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.DELIVERED
        assert order.execution_ref == f"artifact:{production.artifact.asset_id}"
    finally:
        await close_stack(stack)


# ---------------------------------------------------------------------------
# failure / grants
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_provider_failure_fails_paid_order_and_refunds(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch, provider_ok=False)
    try:
        order_id, _job_id = await paid_order(stack)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_PENDING
        assert order.refund is not None and order.refund.status == "pending"
        assert "effect:provider_failed" in (order.failure_reason or "")
        assert stack.sends == []
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_zero_price_failure_cancels_without_stars_refund(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch, image_price=0,
                             provider_ok=False)
    try:
        result = await stack.service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=BUYER, chat_id=CHAT,
            target={"prompt": PROMPT}, now=NOW)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        order = stack.store.get(result.order.order_id)
        assert order.status is OrderStatus.CANCELLED
        assert order.refund is None
        assert order.financial_state is FinancialState.ZERO_PRICE
        assert stack.sends == []
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_gate_denial_blocks_effect_and_refunds(tmp_path, monkeypatch):
    grants = FakeGrants(gate=False)
    stack = await make_stack(tmp_path, monkeypatch, grants=grants)
    try:
        order_id, _job_id = await paid_order(stack)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert stack.generate_calls == []
        assert stack.sends == []
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_PENDING
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_revoked_grant_blocks_effect_and_refunds(tmp_path, monkeypatch):
    grants = FakeGrants(consume=False)
    stack = await make_stack(tmp_path, monkeypatch, grants=grants)
    try:
        order_id, _job_id = await paid_order(stack)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason == "grant:grant_revoked"
        assert stack.generate_calls == []
        assert stack.sends == []
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_PENDING
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_unknown_checkpoint_fails_with_refund_attention(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, job_id = await paid_order(stack)
        # An unknown durable cursor cannot prove whether the external effect
        # ran: it must not be treated as "no effect" and must not generate a
        # second image.
        job = await stack.worker._jobs.get(job_id)
        payload = json.loads(job["payload"])
        payload["cursor"] = "alien-checkpoint"
        await stack.db.db.execute(
            "UPDATE task_jobs SET payload=? WHERE job_id=?",
            (json.dumps(payload), job_id))
        await stack.db.db.commit()
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason == "checkpoint_unreadable"
        assert stack.generate_calls == []
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_ATTENTION
    finally:
        await close_stack(stack)


# ---------------------------------------------------------------------------
# F1 — durable pre-send marker, no duplicate image on unknown outcome
# ---------------------------------------------------------------------------


async def _executing_order(stack):
    """Paid order moved to ``executing`` + its durable job/action key."""
    order_id, job_id = await paid_order(stack)
    order = stack.store.get(order_id)
    executing = stack.orders.start_execution(
        order.order_id, expected_version=order.version,
        idempotency_key="manual-start", now=NOW)
    payload = json.loads((await stack.worker._jobs.get(job_id))["payload"])
    action_key = f"shop:{order_id}:{payload['grant_id']}"
    return order_id, job_id, executing, payload["grant_id"], action_key


@pytest.mark.asyncio
async def test_restart_with_receipt_returns_recorded_ref_without_send(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, job_id, executing, grant_id, action_key = \
            await _executing_order(stack)
        saved: list[str] = []

        async def checkpoint(cursor):
            saved.append(cursor)
            return True

        first = await stack.handler(
            executing, grant_id=grant_id, job_id=job_id,
            action_key=action_key, checkpoint=checkpoint)
        assert first.startswith("artifact:")
        assert saved[-1] == (
            CHECKPOINT_EFFECT_DELIVERING_PREFIX
            + first.split(":", 1)[1])
        assert len(stack.sends) == 1

        # Restart finds the durable delivering marker AND the receipt.
        second = await stack.handler(
            executing, grant_id=grant_id, job_id=job_id,
            action_key=action_key, resume_cursor=saved[-1],
            checkpoint=checkpoint)
        assert second == first
        assert len(stack.sends) == 1
        assert len(stack.generate_calls) == 1
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_receipt_write_failure_then_restart_sends_only_once(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, job_id, executing, grant_id, action_key = \
            await _executing_order(stack)
        saved: list[str] = []

        async def checkpoint(cursor):
            saved.append(cursor)
            return True

        async def lost_receipt(**_kwargs):
            return None

        # The ledger write fails after the successful send.
        monkeypatch.setattr(
            "services.bot_output_ledger.record_delivered_output",
            lost_receipt)

        first = await stack.handler(
            executing, grant_id=grant_id, job_id=job_id,
            action_key=action_key, checkpoint=checkpoint)
        assert first.startswith("artifact:")
        assert len(stack.sends) == 1
        assert saved[-1].startswith(CHECKPOINT_EFFECT_DELIVERING_PREFIX)

        # The process died between the successful send and the receipt write.
        with pytest.raises(ShopEffectFailed) as exc:
            await stack.handler(
                executing, grant_id=grant_id, job_id=job_id,
                action_key=action_key, resume_cursor=saved[-1],
                checkpoint=checkpoint)
        assert exc.value.reason_code == "delivery_unknown"
        # One send total: a second copy is never sent on a restart.
        assert len(stack.sends) == 1
        assert len(stack.generate_calls) == 1
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_delivering_marker_without_receipt_ends_in_attention(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, job_id = await paid_order(stack)
        # Paid order is already executing (crash happened after the send).
        order = stack.store.get(order_id)
        stack.orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key="manual-start", now=NOW)
        await stack.worker._jobs.save_checkpoint(
            job_id,
            cursor_token=(CHECKPOINT_EFFECT_DELIVERING_PREFIX
                          + "art_pending_delivery"),
            processed=0)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason == "effect:delivery_unknown"
        assert stack.sends == []
        assert stack.generate_calls == []
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_ATTENTION
        assert order.refund is not None and order.refund.status == "attention"
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_restart_before_send_delivers_same_artifact_once(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, job_id, executing, grant_id, action_key = \
            await _executing_order(stack)
        # Crash point: production + effect_produced exist, send did not happen.
        production = await image_generation.produce_artifact(
            stack.bot, CHAT, PROMPT, reply_to_message_id=55,
            correlation_id=action_key, source="tool", user_id=BUYER,
            db=stack.db, run_id=action_key, action_id="shop",
            payment_entitlement=True,
            effect_key=effect_key_for(order_id, action_key))
        assert production.artifact is not None
        seeded_calls = len(stack.generate_calls)
        saved: list[str] = []

        async def checkpoint(cursor):
            saved.append(cursor)
            return True

        ref = await stack.handler(
            executing, grant_id=grant_id, job_id=job_id,
            action_key=action_key,
            resume_cursor=(CHECKPOINT_EFFECT_PRODUCED_PREFIX
                           + production.artifact.asset_id),
            checkpoint=checkpoint)
        assert ref == f"artifact:{production.artifact.asset_id}"
        assert len(stack.generate_calls) == seeded_calls  # no regeneration
        assert len(stack.sends) == 1
        receipt = await stack.db.get_bot_output_by_correlation(
            CHAT, action_key)
        assert receipt is not None
        # F7: reply target restored on resume → same parent ref as a fresh send.
        assert receipt["parent_message_ref"] == "tg:55"
    finally:
        await close_stack(stack)


# ---------------------------------------------------------------------------
# F2 — no refund after a confirmed delivery
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delivery_record_failure_recovers_without_refund(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, _job_id = await paid_order(stack)
        original = stack.orders.mark_delivered
        calls = {"n": 0}

        def flaky_mark_delivered(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("local delivery transition failed")
            return original(*args, **kwargs)

        monkeypatch.setattr(stack.orders, "mark_delivered",
                            flaky_mark_delivered)
        results = await stack.worker.tick()
        assert results[0].status == "completed"
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.DELIVERED
        assert order.refund is None
        assert order.financial_state is FinancialState.STARS_PAID
        assert len(stack.sends) == 1
        assert len(stack.generate_calls) == 1
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_unrecoverable_delivery_record_failure_is_attention_not_refund(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, _job_id = await paid_order(stack)

        def broken_mark_delivered(*_args, **_kwargs):
            raise RuntimeError("store broken")

        monkeypatch.setattr(stack.orders, "mark_delivered",
                            broken_mark_delivered)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason == "delivery_record_failed"
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_ATTENTION
        assert order.refund is not None and order.refund.status == "attention"
        # The image was really delivered once; no automatic refund decision.
        assert len(stack.sends) == 1
        assert len(stack.generate_calls) == 1
    finally:
        await close_stack(stack)


class _RecordingRefundAPI:
    def __init__(self):
        self.calls: list[tuple[str, int]] = []

    async def refund(self, charge_id, amount_xtr):
        self.calls.append((charge_id, amount_xtr))
        return "rf-live"


def _hold_entries(stack, order_id):
    return [entry for entry in stack.store.entries_for_order(order_id)
            if entry.kind is LedgerKind.REFUND_ATTENTION
            and entry.idempotency_key.startswith(DELIVERY_HOLD_KEY_PREFIX)]


def _attention_entries(stack, order_id):
    return [entry for entry in stack.store.entries_for_order(order_id)
            if entry.kind is LedgerKind.REFUND_ATTENTION]


async def _assert_attention_not_processable(stack, order_id, *, charge_id):
    """Attention must not be reachable by the automatic refund outbox."""
    from services.shop_store import reconcile_refunds_async

    order = stack.store.get(order_id)
    assert order.status is OrderStatus.FAILED
    assert order.financial_state is FinancialState.REFUND_ATTENTION
    assert order.refund is not None and order.refund.status == "attention"
    # The outbox selects only requires_refund=1 rows; neither the fresh
    # attention row nor any converted pending row may be selected.
    assert [entry for entry in stack.store.outbox_entries()
            if entry.charge_id == charge_id] == []
    attention = [entry for entry in stack.store.entries_for_order(order_id)
                 if entry.kind is LedgerKind.REFUND_ATTENTION]
    assert attention and attention[0].requires_refund is False
    assert attention[0].refund_state == "attention"

    refund_api = _RecordingRefundAPI()
    results = await reconcile_refunds_async(
        stack.store, stack.orders, refund_api, now=NOW)
    assert refund_api.calls == []
    assert results == []
    # The delivered order never becomes "refunded" by a reconcile cycle.
    assert stack.store.get(order_id).status is OrderStatus.FAILED
    text = await stack.service.paysupport_text(
        order_id=order_id, requesting_user_id=BUYER)
    assert "ручной проверки" in text


@pytest.mark.asyncio
async def test_attention_after_delivered_mark_failure_is_not_refunded(
        tmp_path, monkeypatch):
    """F2: local mark_delivered failure after a real send is attention only."""
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, _job_id = await paid_order(stack)

        def broken_mark_delivered(*_args, **_kwargs):
            raise RuntimeError("store broken")

        monkeypatch.setattr(stack.orders, "mark_delivered",
                            broken_mark_delivered)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason == "delivery_record_failed"
        assert len(stack.sends) == 1
        assert len(stack.generate_calls) == 1
        await _assert_attention_not_processable(
            stack, order_id, charge_id="charge-image-1")
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_attention_write_failure_leaves_no_processable_pending_row(
        tmp_path, monkeypatch):
    """F2: even if the attention ledger append fails, no pending row survives.

    The pre-send hold is durable, so the immediate attention write failure and
    a later orphan sweep can never turn the delivered image into an automatic
    ``refundStarPayment``. The append failure is persistent for every
    non-hold ``REFUND_ATTENTION`` row; the succeeding sweep reuses the durable
    hold as the non-processable ledger fact.
    """
    from services.shop_store import reconcile_refunds_async

    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, _job_id = await paid_order(stack)

        def broken(*_args, **_kwargs):
            raise RuntimeError("store broken")

        original_append = stack.store.append

        def failing_append(entry):
            if (entry.kind is LedgerKind.REFUND_ATTENTION
                    and not entry.idempotency_key.startswith(
                        DELIVERY_HOLD_KEY_PREFIX)):
                raise RuntimeError("ledger broken")
            return original_append(entry)

        monkeypatch.setattr(stack.orders, "mark_delivered", broken)
        monkeypatch.setattr(stack.store, "append", failing_append)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason == "delivery_record_failed"
        assert len(stack.sends) == 1
        assert len(stack.generate_calls) == 1
        # The attention write rolled back, but the pre-send hold is durable.
        assert stack.store.get(order_id).status is OrderStatus.EXECUTING
        assert [entry for entry in stack.store.outbox_entries()
                if entry.charge_id == "charge-image-1"] == []
        assert _hold_entries(stack, order_id)
        refund_api = _RecordingRefundAPI()
        await reconcile_refunds_async(
            stack.store, stack.orders, refund_api, now=NOW)
        assert refund_api.calls == []

        sweeper = ShopOrderExecuteWorker(
            store=stack.store, orders=stack.orders, grants=stack.grants,
            effects=stack.effects, db=stack.db, poll_seconds=0.05, batch=3,
            timeout_seconds=5, stale_seconds=1,
            now_fn=lambda: NOW + timedelta(hours=1))
        assert await sweeper.sweep_executing() == [order_id]
        fresh = stack.store.get(order_id)
        assert fresh.status is OrderStatus.FAILED
        assert fresh.financial_state is FinancialState.REFUND_ATTENTION
        assert [entry for entry in stack.store.outbox_entries()
                if entry.charge_id == "charge-image-1"] == []
        attention = _hold_entries(stack, order_id)
        assert attention and attention[0].requires_refund is False
        assert attention[0].refund_state == "attention"
        all_attention = _attention_entries(stack, order_id)
        assert 1 <= len(all_attention) <= 2
        assert all(entry.requires_refund is False for entry in all_attention)
        # A repeated sweep cannot multiply refund rows nor refund the order.
        assert await sweeper.sweep_executing() == []
        assert len(_attention_entries(stack, order_id)) == len(all_attention)
        await reconcile_refunds_async(
            stack.store, stack.orders, refund_api, now=NOW)
        assert refund_api.calls == []
        assert stack.store.get(order_id).status is not OrderStatus.REFUNDED
        assert len(stack.sends) == 1
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_delivery_hold_exists_before_send_and_closes_after_delivery(
        tmp_path, monkeypatch):
    """The hold is durable before the external send and clean after delivery."""
    from services import telegram_send

    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, _job_id = await paid_order(stack)
        seen: list[list] = []
        original_send = telegram_send.send_photo_with_id

        async def checking_send(bot_arg, chat_id, photo,
                                reply_to_message_id=None):
            seen.append(_hold_entries(stack, order_id))
            return await original_send(
                bot_arg, chat_id, photo,
                reply_to_message_id=reply_to_message_id)

        monkeypatch.setattr(telegram_send, "send_photo_with_id",
                            checking_send)
        results = await stack.worker.tick()
        assert results[0].status == "completed"
        assert len(stack.sends) == 1
        assert len(seen) == 1 and len(seen[0]) == 1
        hold = seen[0][0]
        assert hold.requires_refund is False
        assert hold.refund_state == "attention"
        assert hold.note == "delivery attempted: automatic refund requires review"

        # Delivered: the hold is closed, the outbox is empty, and the buyer
        # no longer sees the manual-review text.
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.DELIVERED
        holds = _hold_entries(stack, order_id)
        assert len(holds) == 1 and holds[0].refund_state == "done"
        assert stack.store.outbox_entries() == []
        text = await stack.service.paysupport_text(
            order_id=order_id, requesting_user_id=BUYER)
        assert "ручной проверки" not in text
        assert await stack.worker.sweep_executing() == []
        assert stack.store.get(order_id).status is OrderStatus.DELIVERED
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_delivery_hold_write_failure_blocks_send_and_keeps_refund(
        tmp_path, monkeypatch):
    """A non-durable hold means no send; the automatic refund stays valid."""
    from services.shop_store import reconcile_refunds_async

    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, _job_id = await paid_order(stack)
        original_append = stack.store.append

        def failing_hold_append(entry):
            if (entry.kind is LedgerKind.REFUND_ATTENTION
                    and entry.idempotency_key.startswith(
                        DELIVERY_HOLD_KEY_PREFIX)):
                raise RuntimeError("ledger broken")
            return original_append(entry)

        monkeypatch.setattr(stack.store, "append", failing_hold_append)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason == "effect:checkpoint_unwritable"
        assert stack.sends == []
        assert _hold_entries(stack, order_id) == []
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_PENDING
        pending = [entry for entry in stack.store.outbox_entries()
                   if entry.charge_id == "charge-image-1"]
        assert pending and pending[0].requires_refund is True
        assert pending[0].refund_state == "pending"
        refund_api = _RecordingRefundAPI()
        await reconcile_refunds_async(
            stack.store, stack.orders, refund_api, now=NOW)
        assert refund_api.calls == [("charge-image-1", 30)]
        assert stack.store.get(order_id).status is OrderStatus.REFUNDED
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_delivery_hold_write_failure_stops_external_effect(
        tmp_path, monkeypatch):
    """The worker's checkpoint choke point is before any external work."""
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, _job_id = await paid_order(stack)
        external: list[str] = []

        async def handler(order, *, grant_id, job_id, action_key,
                          resume_cursor="", checkpoint=None):
            del grant_id, job_id, action_key, resume_cursor
            if checkpoint is None or not await checkpoint(
                    f"{CHECKPOINT_EFFECT_DELIVERING_PREFIX}asset-hold"):
                raise ShopEffectFailed("checkpoint_unwritable")
            external.append("provider")
            return "artifact:asset-hold"

        stack.effects.register(ProductKey.IMAGE_GENERATION, handler)
        original_append = stack.store.append

        def failing_hold_append(entry):
            if (entry.kind is LedgerKind.REFUND_ATTENTION
                    and entry.idempotency_key.startswith(
                        DELIVERY_HOLD_KEY_PREFIX)):
                raise RuntimeError("ledger broken")
            return original_append(entry)

        monkeypatch.setattr(stack.store, "append", failing_hold_append)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason == "effect:checkpoint_unwritable"
        assert external == []
        assert stack.sends == []
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_PENDING
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_job_timeout_with_delivery_hold_is_attention_not_refund(
        tmp_path, monkeypatch):
    """A timeout after the pre-send hold must use attention, never a refund."""
    from services.shop_store import reconcile_refunds_async

    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, _job_id = await paid_order(stack)

        async def slow_handler(order, *, grant_id, job_id, action_key,
                               resume_cursor="", checkpoint=None):
            del grant_id, job_id, action_key, resume_cursor
            assert checkpoint is not None
            saved = await checkpoint(
                f"{CHECKPOINT_EFFECT_DELIVERING_PREFIX}asset-timeout")
            assert saved is True
            await asyncio.sleep(1.0)
            return "artifact:asset-timeout"

        stack.effects.register(ProductKey.IMAGE_GENERATION, slow_handler)
        worker = ShopOrderExecuteWorker(
            store=stack.store, orders=stack.orders, grants=stack.grants,
            effects=stack.effects, db=stack.db, poll_seconds=0.05, batch=3,
            timeout_seconds=0.05, stale_seconds=1, now_fn=lambda: NOW)
        results = await worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason == "execution_timeout"
        assert stack.sends == []
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_ATTENTION
        assert _hold_entries(stack, order_id)
        assert [entry for entry in stack.store.outbox_entries()
                if entry.charge_id == "charge-image-1"] == []
        refund_api = _RecordingRefundAPI()
        await reconcile_refunds_async(
            stack.store, stack.orders, refund_api, now=NOW)
        assert refund_api.calls == []
        assert stack.store.get(order_id).status is not OrderStatus.REFUNDED
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_sweep_without_send_keeps_automatic_refund(
        tmp_path, monkeypatch):
    """An orphan with no attempted send still gets the normal pending refund."""
    from services.shop_store import reconcile_refunds_async

    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, job_id = await paid_order(stack)
        await stack.worker._jobs.finish(
            job_id, status="failed", reason_code="crashed")
        sweeper = ShopOrderExecuteWorker(
            store=stack.store, orders=stack.orders, grants=stack.grants,
            effects=stack.effects, db=stack.db, poll_seconds=0.05, batch=3,
            timeout_seconds=5, stale_seconds=1,
            now_fn=lambda: NOW + timedelta(hours=1))
        assert await sweeper.sweep_executing() == [order_id]
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_PENDING
        pending = [entry for entry in stack.store.outbox_entries()
                   if entry.charge_id == "charge-image-1"]
        assert pending and pending[0].requires_refund is True
        assert pending[0].refund_state == "pending"
        refund_api = _RecordingRefundAPI()
        await reconcile_refunds_async(
            stack.store, stack.orders, refund_api, now=NOW)
        assert refund_api.calls == [("charge-image-1", 30)]
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_attention_on_unknown_delivery_outcome_is_not_refunded(
        tmp_path, monkeypatch):
    """F1: lost receipt after a real send is attention only, never a refund."""
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, job_id, executing, grant_id, action_key = \
            await _executing_order(stack)
        saved: list[str] = []

        async def checkpoint(cursor):
            saved.append(cursor)
            return True

        async def lost_receipt(**_kwargs):
            return None

        monkeypatch.setattr(
            "services.bot_output_ledger.record_delivered_output",
            lost_receipt)
        first = await stack.handler(
            executing, grant_id=grant_id, job_id=job_id,
            action_key=action_key, checkpoint=checkpoint)
        assert first.startswith("artifact:")
        assert len(stack.sends) == 1
        assert saved[-1].startswith(CHECKPOINT_EFFECT_DELIVERING_PREFIX)
        await stack.worker._jobs.save_checkpoint(
            job_id, cursor_token=saved[-1], processed=0)

        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason == "effect:delivery_unknown"
        # No second send and no second provider call on the unknown outcome.
        assert len(stack.sends) == 1
        assert len(stack.generate_calls) == 1
        await _assert_attention_not_processable(
            stack, order_id, charge_id="charge-image-1")
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_provider_failure_before_send_still_refunds_automatically(
        tmp_path, monkeypatch):
    """The legitimate refund path stays automatic and processable."""
    from services.shop_store import reconcile_refunds_async

    stack = await make_stack(tmp_path, monkeypatch, provider_ok=False)
    try:
        order_id, _job_id = await paid_order(stack)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert stack.sends == []
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_PENDING
        pending = [entry for entry in stack.store.outbox_entries()
                   if entry.charge_id == "charge-image-1"]
        assert pending and pending[0].requires_refund is True
        assert pending[0].refund_state == "pending"

        refund_api = _RecordingRefundAPI()
        results = await reconcile_refunds_async(
            stack.store, stack.orders, refund_api, now=NOW)
        assert refund_api.calls == [("charge-image-1", 30)]
        assert results[0]["outcome"] == "confirmed"
        assert stack.store.get(order_id).status is OrderStatus.REFUNDED
    finally:
        await close_stack(stack)


# ---------------------------------------------------------------------------
# F3 / F4 / F7 / F8 / F9
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_effect_done_recovery_uses_artifact_execution_ref(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, job_id = await paid_order(stack)
        order = stack.store.get(order_id)
        stack.orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key="manual-start", now=NOW)
        await stack.worker._jobs.save_checkpoint(
            job_id,
            cursor_token=(CHECKPOINT_EFFECT_DONE_PREFIX + "art_recovered"),
            processed=0)
        results = await stack.worker.tick()
        assert results[0].status == "completed"
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.DELIVERED
        assert order.execution_ref == "artifact:art_recovered"
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_paid_generation_counts_shared_provider_budget_only(
        tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        await paid_order(stack)
        results = await stack.worker.tick()
        assert results[0].status == "completed"
        assert len(stack.generate_calls) == 1
        assert stack.budget_calls == [{
            "scope": "global",
            "metric": worker_budget.METRIC_IMAGE_CALLS,
            "amount": 1,
        }]
        assert all(
            not str(call["scope"]).startswith("chat:")
            for call in stack.budget_calls)
        # A successful generation keeps the shared increment.
        assert stack.release_calls == []
        assert stack.budget_state["used"] == 1
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_failed_paid_generation_releases_shared_budget(
        tmp_path, monkeypatch):
    """F4: a provider failure after the shared increment releases it again."""
    stack = await make_stack(tmp_path, monkeypatch, provider_ok=False)
    try:
        await paid_order(stack)
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert stack.budget_calls == [{
            "scope": "global",
            "metric": worker_budget.METRIC_IMAGE_CALLS,
            "amount": 1,
        }]
        assert stack.release_calls == [{
            "scope": "global",
            "metric": worker_budget.METRIC_IMAGE_CALLS,
        }]
        # Net provider budget of the failed attempt is zero.
        assert stack.budget_state["used"] == 0
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_receipt_records_bot_user_id(tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch, bot_user_id=4242)
    try:
        order_id, job_id = await paid_order(stack)
        results = await stack.worker.tick()
        assert results[0].status == "completed"
        payload = json.loads((await stack.worker._jobs.get(job_id))["payload"])
        action_key = f"shop:{order_id}:{payload['grant_id']}"
        receipt = await stack.db.get_bot_output_by_correlation(
            CHAT, action_key)
        assert receipt is not None
        assert receipt["bot_user_id"] == 4242
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_image_availability_respects_module_flag(tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        async def disabled(_chat_id=None):
            return False

        async def enabled(_chat_id=None):
            return True

        monkeypatch.setattr(image_generation, "resolve_module_enabled",
                            disabled)
        context = await stack.provider.context_for_offer(
            ProductKey.IMAGE_GENERATION, user_id=BUYER, chat_id=CHAT,
            target={"prompt": PROMPT})
        offer = stack.catalog.evaluate(ProductKey.IMAGE_GENERATION, context)
        assert UnavailableReason.MODULE_DISABLED in offer.reasons
        assert offer.can_purchase is False

        monkeypatch.setattr(image_generation, "resolve_module_enabled",
                            enabled)
        context = await stack.provider.context_for_offer(
            ProductKey.IMAGE_GENERATION, user_id=BUYER, chat_id=CHAT,
            target={"prompt": PROMPT})
        offer = stack.catalog.evaluate(ProductKey.IMAGE_GENERATION, context)
        assert UnavailableReason.MODULE_DISABLED not in offer.reasons
        assert offer.can_purchase is True

        # The product's own switch remains authoritative as well.
        disabled_catalog = ShopCatalog(settings=MappingSettings(
            settings_values(image_enabled=False)))
        disabled_provider = ShopContextProvider(
            catalog=disabled_catalog, access_port=FakeAccess(),
            slot_port=FakeSlot(), vote_port=FakeVote(),
            effects=stack.effects, now_fn=lambda: NOW)
        context = await disabled_provider.context_for_offer(
            ProductKey.IMAGE_GENERATION, user_id=BUYER, chat_id=CHAT,
            target={"prompt": PROMPT})
        offer = disabled_catalog.evaluate(
            ProductKey.IMAGE_GENERATION, context)
        assert UnavailableReason.PRODUCT_DISABLED in offer.reasons
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_context_for_order_restores_image_prompt(tmp_path, monkeypatch):
    stack = await make_stack(tmp_path, monkeypatch)
    try:
        order_id, _job_id = await paid_order(stack)
        order = stack.store.get(order_id)
        context = await stack.provider.context_for_order(order)
        assert context.target["prompt"] == PROMPT
        offer = stack.catalog.evaluate(ProductKey.IMAGE_GENERATION, context)
        assert UnavailableReason.TARGET_UNAVAILABLE not in offer.reasons
        assert offer.can_purchase is True
    finally:
        await close_stack(stack)


def test_evaluate_does_not_require_prompt_for_package():
    catalog = ShopCatalog(settings=MappingSettings(settings_values()))
    missing = catalog.evaluate(
        ProductKey.IMAGE_GENERATION,
        OfferContext(chat_id=CHAT, executor_available=True))
    assert UnavailableReason.TARGET_UNAVAILABLE not in missing.reasons
    assert missing.can_purchase is True

    ready = catalog.evaluate(
        ProductKey.IMAGE_GENERATION,
        OfferContext(chat_id=CHAT, executor_available=True,
                     target={"prompt": PROMPT}))
    assert UnavailableReason.TARGET_UNAVAILABLE not in ready.reasons
    assert ready.can_purchase is True


def test_parse_shop_args_accepts_multi_word_prompt():
    from handlers.shop import _parse_shop_args

    product, hours, target, error = _parse_shop_args([
        "image_generation", "prompt=нарисуй", "кота", "космонавта"])
    assert error is None
    assert product == "image_generation"
    assert hours is None
    assert target == {"prompt": "нарисуй кота космонавта"}

    # Existing key=value pairs keep working unchanged.
    product, hours, target, error = _parse_shop_args([
        "moderation", "2", "user_id=5", "action=ban"])
    assert error is None and hours == 2
    assert target == {"user_id": 5, "action": "ban"}
