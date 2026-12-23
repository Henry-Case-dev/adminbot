"""EPIC-LIVING-PERSONALITY §8.2-8.3 / SHOP-UI-UX-CONTRACT §9, §11, §22-23.

No real Telegram/network calls: the profile API and shop bot are fakes, the
durable order/shop/avatar stores and ``task_jobs`` are real SQLite in tmp.
"""
from __future__ import annotations

import asyncio
import io
import json
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services.database import DatabaseService
from services.shop_avatar import (
    AVATAR_SCHEMA_VERSION,
    AvatarAssetStore,
    AvatarSessionStatus,
    AvatarSession,
    AvatarProfileError,
    InMemoryAvatarStore,
    ProfilePhoto,
    SQLiteAvatarStore,
    TelegramAvatarProfile,
    duration_label,
    scope_warning,
    status_text,
    validate_avatar_image,
)
from services.shop_avatar_effect import (
    AvatarAdminRequired,
    AvatarBaselineUnavailable,
    AvatarConfirmResult,
    AvatarLifecycle,
    AvatarMembershipDenied,
    AvatarNotFree,
    AvatarPurchaseError,
    AvatarPurchaseService,
    AvatarSource,
    AvatarSourceMissing,
    build_avatar_effect_handler,
    source_from_message,
)
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    ProductKey,
    ProductScope,
    ShopCatalog,
    UnavailableReason,
)
from services.shop_config import MIGRATION_MARKER_KEY, ShopConfigResolver
from services.shop_context import (
    AccessSnapshot,
    MembershipResult,
    ShopContextProvider,
    SlotState,
    ViewerContext,
)
from services.shop_execution import (
    CHECKPOINT_EFFECT_PRODUCED_PREFIX,
    ShopEffectFailed,
    ShopEffectRegistry,
    ShopOrderExecuteWorker,
)
from services.shop_grants import ConsumeOutcome
from services.shop_orders import FinancialState, OrderService, OrderStatus
from services.shop_runtime import TaskJobExecutionQueue
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from services.stars_payments import encode_invoice_payload

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
CHAT = -1005778012842
BUYER = 8101
OTHER = 8102
SECRET = b"avatar-shop-secret-0123456789abcdef"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 96
BASELINE = b"\x89PNG\r\n\x1a\n" + b"\x11" * 96
OTHER_IMAGE = b"\x89PNG\r\n\x1a\n" + b"\x22" * 96


class AvatarTargetCatalog(ShopCatalog):
    """Test double for the shared quote typed-target passthrough contract."""

    injected_target: dict = {}

    def build_quote(self, product_key, context, **kwargs):
        quote = super().build_quote(product_key, context, **kwargs)
        target = getattr(context, "target", None)
        if (getattr(product_key, "value", product_key) == "avatar"
                and not target and self.injected_target):
            target = dict(self.injected_target)
        if (getattr(product_key, "value", product_key) == "avatar"
                and isinstance(target, dict) and target):
            terms = dict(quote.terms)
            terms["target"] = dict(target)
            return replace(quote, terms=terms)
        return quote


class FakeBot:
    def __init__(self, *, source: bytes = PNG):
        self.id = 4242
        self.invoices = []
        self.precheckouts = []
        self._source = source
        self.profile_photos = []
        self.set_photos = []
        self.removed = 0
        self.messages = []

    async def send_message(self, chat_id, text, **kwargs):
        self.messages.append((int(chat_id), text))
        return SimpleNamespace(message_id=len(self.messages))

    async def download(self, file_id, destination=None):
        return io.BytesIO(self._source)

    async def create_invoice_link(self, **kwargs):
        self.invoices.append({"mode": "link", **kwargs})
        return "https://t.me/invoice/test"

    async def send_invoice(self, **kwargs):
        self.invoices.append({"mode": "send", **kwargs})
        return SimpleNamespace(invoice_id="fake")

    async def answer_pre_checkout_query(self, query_id, **kwargs):
        self.precheckouts.append({"query_id": query_id, **kwargs})

    async def get_user_profile_photos(self, user_id, limit=1):
        raise AssertionError("adapter test supplies its own bot")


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
    def __init__(self):
        self.calls = 0

    async def available(self, chat_id):
        self.calls += 1
        return False


class FakeMembership:
    def __init__(self, *, verified=True, reason=""):
        self.verified = verified
        self.reason = reason
        self.calls = []

    async def verify(self, *, user_id, chat_id):
        self.calls.append((user_id, chat_id))
        return MembershipResult(self.verified, reason=self.reason)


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


class FakeProfile:
    def __init__(self, *, baseline: bytes = BASELINE,
                 unique: str = "base-unique"):
        self.baseline = baseline
        self.baseline_unique = unique
        self.content = baseline
        self.unique = unique
        self.set_calls = []
        self.fail_set = False
        self.ignore_set = False
        self.fail_verify_once = False
        self._verify_failures = 0
        self.read_calls = 0

    async def current_photo(self, *, with_bytes=True):
        self.read_calls += 1
        if self._verify_failures > 0:
            self._verify_failures -= 1
            raise AvatarProfileError("profile_read_failed")
        if self.unique is None:
            return None
        return ProfilePhoto(
            file_unique_id=self.unique, file_id=f"fid:{self.unique}",
            content=self.content if with_bytes else b"",
            mime="image/png")

    async def set_photo(self, content, mime):
        self.set_calls.append((bytes(content), mime))
        if self.fail_set:
            if self.ignore_set:
                return False
            raise AvatarProfileError("profile_update_failed")
        if self.ignore_set:
            return True
        if bytes(content) == self.baseline:
            self.content = self.baseline
            self.unique = self.baseline_unique
        else:
            self.content = bytes(content)
            self.unique = "applied-" + str(abs(hash(bytes(content))))[:12]
        if self.fail_verify_once and self._verify_failures == 0:
            self._verify_failures = 1
            self.fail_verify_once = False
        return True

    async def remove_photo(self):
        self.unique = None
        self.content = b""
        return True


def settings_values(*, price=15, enabled=True):
    return {
        "shop.products.avatar.enabled": enabled,
        "shop.products.avatar.tiers": [
            {"duration_seconds": 3600, "price_xtr": price, "label": "1 час"},
            {"duration_seconds": 86400, "price_xtr": 40, "label": "24 часа"},
        ],
    }


async def make_stack(tmp_path, *, price=15, admin=False, allowed=True,
                     membership=None, register_avatar=True,
                     grants=None, profile=None, settings=None,
                     secret=SECRET, catalog_cls=ShopCatalog,
                     bot_source=PNG):
    path = str(tmp_path / "avatar.db")
    db = DatabaseService(path)
    await db.initialize()
    store = SQLiteShopStore(path)
    catalog = catalog_cls(
        settings=settings or MappingSettings(settings_values(price=price)))
    orders = OrderService(store, catalog, reservation_ttl=timedelta(minutes=15))
    effects = ShopEffectRegistry()
    bot = FakeBot(source=bot_source)
    grants = grants or FakeGrants(admin=admin)
    profile = profile or FakeProfile()
    avatar_store = SQLiteAvatarStore(path)
    avatar_store.ensure_schema()
    assets = AvatarAssetStore(directory=tmp_path / "avatar-assets")
    if register_avatar:
        effects.register(
            ProductKey.AVATAR,
            build_avatar_effect_handler(
                store=avatar_store, assets=assets, profile=profile, db=db,
                bot=bot))
    vote = FakeVote()
    provider = ShopContextProvider(
        catalog=catalog, access_port=FakeAccess(admin=admin, allowed=allowed),
        slot_port=FakeSlot(), vote_port=vote, effects=effects,
        now_fn=lambda: NOW)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=store, bot=bot,
        execution_queue=TaskJobExecutionQueue(db, grants),
        grant_port=grants, secret=secret, now_fn=lambda: NOW,
        context_provider=provider)
    avatar = AvatarPurchaseService(
        shop=service, store=avatar_store, assets=assets, profile=profile,
        membership_port=membership, db=db, now_fn=lambda: NOW)
    service.set_checkout_preflight(avatar.preflight_order)
    service.set_checkout_abort(avatar.abandon_checkout)
    lifecycle = AvatarLifecycle(
        store=avatar_store, assets=assets, profile=profile, db=db,
        now_fn=lambda: NOW)
    worker = ShopOrderExecuteWorker(
        store=store, orders=orders, grants=grants, effects=effects, db=db,
        poll_seconds=0.05, batch=3, timeout_seconds=5, stale_seconds=1,
        now_fn=lambda: NOW)
    return SimpleNamespace(
        path=path, db=db, store=store, catalog=catalog, orders=orders,
        effects=effects, bot=bot, grants=grants, provider=provider,
        service=service, avatar=avatar, avatar_store=avatar_store,
        assets=assets, profile=profile, lifecycle=lifecycle, worker=worker,
        vote=vote)


async def close_stack(stack):
    await stack.db.close()
    stack.store.close()
    stack.avatar_store.close()


@pytest.mark.asyncio
async def test_confirm_uses_scoped_catalog_for_chat_purchase(tmp_path):
    """B3: the global scope-enforcing catalog must not reject a chat quote."""
    stack = await make_stack(tmp_path)
    try:
        values = {
            **settings_values(),
            "shop.products.avatar.pricing_mode": "tiers",
            MIGRATION_MARKER_KEY: {"state": "applied", "version": 1,
                                   "blocked_products": []},
        }

        async def reader(chat_id):
            return {}, None, True

        resolver = ShopConfigResolver(
            settings=MappingSettings(values), chat_params_reader=reader)
        global_catalog = resolver.catalog_for(resolver.scope_global())
        # Production-style wiring: ``service.catalog`` is a scoped, enforcing
        # catalog (scope.chat_id=None), while the purchase chat's catalog is
        # obtained through the resolver.
        stack.service.resolver = resolver
        stack.service.catalog = global_catalog
        stack.orders.catalog = global_catalog
        stack.catalog = global_catalog

        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        confirm = await stack.avatar.confirm(
            preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert confirm.kind == "invoice"
        order = stack.store.get(preview.order_id)
        assert order.quote.commerce_chat_id == CHAT
    finally:
        await close_stack(stack)


async def paid_avatar(stack, *, duration=3600, source=None):
    preview = await stack.avatar.prepare(
        source=source or AvatarSource(PNG, "image/png", "sent"),
        user_id=BUYER, chat_id=CHAT, duration_seconds=duration)
    confirm = await stack.avatar.confirm(
        preview.order_id, user_id=BUYER, chat_id=CHAT)
    assert confirm.kind == "invoice"
    order = stack.store.get(preview.order_id)
    quote = order.quote
    payload = encode_invoice_payload(
        order_id=order.order_id, nonce=quote.nonce,
        amount_xtr=quote.actual_price_xtr, secret=SECRET)
    paid = await stack.service.handle_successful_payment(
        payer_user_id=BUYER, chat_id=CHAT, currency="XTR",
        total_amount=quote.actual_price_xtr, invoice_payload=payload,
        charge_id=f"charge-avatar-{order.order_id}", paid_at=NOW, now=NOW)
    assert paid.enqueued is True
    return preview, order.order_id, paid.job_id


async def paid_generic_avatar(stack, *, target=None, duration=3600):
    """Generic shop checkout path (the shared panel contract)."""
    result = await stack.service.start_purchase(
        ProductKey.AVATAR, user_id=BUYER, chat_id=CHAT,
        duration_seconds=duration, target=target, now=NOW)
    order = result.order
    quote = order.quote
    payload = encode_invoice_payload(
        order_id=order.order_id, nonce=quote.nonce,
        amount_xtr=quote.actual_price_xtr, secret=SECRET)
    paid = await stack.service.handle_successful_payment(
        payer_user_id=BUYER, chat_id=CHAT, currency="XTR",
        total_amount=quote.actual_price_xtr, invoice_payload=payload,
        charge_id=f"charge-generic-avatar-{order.order_id}", paid_at=NOW,
        now=NOW)
    assert paid.enqueued is True
    return order.order_id, paid.job_id


# ---------------------------------------------------------------------------
# migration / storage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_migration_creates_avatar_tables_and_is_idempotent(tmp_path):
    path = str(tmp_path / "migration.db")
    service = DatabaseService(path)
    await service.initialize()
    try:
        cursor = await service.db.execute("PRAGMA user_version")
        row = await cursor.fetchone()
        assert int(row[0]) >= AVATAR_SCHEMA_VERSION
        cursor = await service.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('shop_avatar_sessions','shop_avatar_events') "
            "ORDER BY name")
        names = [r[0] for r in await cursor.fetchall()]
        assert names == ["shop_avatar_events", "shop_avatar_sessions"]
        # Repeat step: additive no-op, no data loss.
        await service._migrate_shop_avatar_v57()
        store = SQLiteAvatarStore(path)
        store.ensure_schema()
        with sqlite3.connect(path) as conn:
            assert conn.execute(
                "SELECT COUNT(*) FROM shop_avatar_sessions").fetchone()[0] == 0
        store.close()
    finally:
        await service.db.close()


@pytest.mark.asyncio
async def test_avatar_migration_is_additive_on_v53_copy(tmp_path):
    path = str(tmp_path / "v53-copy.db")
    service = DatabaseService(path)
    await service.initialize()
    try:
        # Simulate a real v53 shop database with an existing row, then apply
        # only the avatar step. Existing shop data must survive untouched.
        await service.db.execute("DROP TABLE IF EXISTS shop_avatar_events")
        await service.db.execute("DROP TABLE IF EXISTS shop_avatar_sessions")
        await service.db.execute(
            "INSERT INTO shop_idempotency (order_id, idempotency_key, "
            "target_status, result_version, applied_at) "
            "VALUES ('sentinel-order','k','paid',1,'2026-01-01T00:00:00')")
        await service.db.execute("PRAGMA user_version = 53")
        await service.db.commit()
        await service._run_migrations()
        cursor = await service.db.execute("PRAGMA user_version")
        assert (await cursor.fetchone())[0] >= AVATAR_SCHEMA_VERSION
        cursor = await service.db.execute(
            "SELECT COUNT(*) AS c FROM shop_idempotency "
            "WHERE order_id='sentinel-order'")
        assert (await cursor.fetchone())["c"] == 1
        cursor = await service.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('shop_avatar_sessions','shop_avatar_events')")
        assert len(await cursor.fetchall()) == 2
    finally:
        await service.db.close()


def test_validate_image_rejects_missing_and_non_image():
    with pytest.raises(Exception):
        validate_avatar_image(b"")
    with pytest.raises(Exception):
        validate_avatar_image(b"not an image", mime="image/png")
    assert validate_avatar_image(PNG, mime="image/png") == "image/png"


@pytest.mark.asyncio
async def test_avatar_assets_are_isolated_per_order(tmp_path):
    assets = AvatarAssetStore(directory=tmp_path / "assets")
    first = await assets.save(None, chat_id=CHAT, content=PNG,
                              mime="image/png", kind="avatar_source",
                              key="order-a")
    second = await assets.save(None, chat_id=CHAT, content=PNG,
                               mime="image/png", kind="avatar_source",
                               key="order-b")
    assert first.asset_id != second.asset_id
    assets.delete(first.asset_id)
    assert assets.load(first.asset_id) is None
    assert assets.load(second.asset_id) == PNG


# ---------------------------------------------------------------------------
# image sources + preview text
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_source_from_sent_photo_and_reply_photo():
    bot = FakeBot(source=PNG)
    sent = SimpleNamespace(
        photo=[SimpleNamespace(file_id="photo-1")],
        reply_to_message=None, message_id=11)
    source = await source_from_message(bot, sent)
    assert source.origin == "sent"
    assert source.content == PNG
    assert source.message_id == 11

    reply = SimpleNamespace(
        photo=None,
        reply_to_message=SimpleNamespace(
            photo=[SimpleNamespace(file_id="photo-2")], message_id=12),
        message_id=13)
    source = await source_from_message(bot, reply)
    assert source.origin == "reply"
    assert source.message_id == 12


@pytest.mark.asyncio
async def test_source_missing_is_user_safe():
    with pytest.raises(AvatarSourceMissing):
        await source_from_message(FakeBot(), SimpleNamespace(
            photo=None, reply_to_message=None, message_id=1))


@pytest.mark.asyncio
async def test_preview_shows_scope_duration_price_and_no_ids(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        caption = preview.caption()
        assert "Сменить аватар" in caption
        assert "1 ч." in caption
        assert "15 ★" in caption
        assert "во всех чатах" in caption
        assert "не только" in caption
        assert "прежний аватар" in caption
        assert preview.order_id not in caption
        assert "payload" not in caption.lower()
        assert preview.session.source_ref is not None
        assert preview.session.source_ref.kind == "media"
        assert preview.session.source_ref.origin == "sent"
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_context_image_is_represented_as_media_ref(tmp_path):
    stack = await make_stack(tmp_path)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource.from_asset(
                "ctx-asset", PNG, mime="image/png", chat_id=CHAT),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        assert preview.session.source_origin == "context"
        ref = preview.session.source_ref
        assert ref is not None and ref.kind == "media"
        assert ref.origin == "context"
        assert "Изображение взято из контекста чата." in preview.caption()
    finally:
        await close_stack(stack)


# ---------------------------------------------------------------------------
# purchase paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_paid_avatar_applies_globally_and_records_audit(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        preview, order_id, job_id = await paid_avatar(stack)
        assert len(stack.bot.invoices) == 1
        assert stack.bot.invoices[0]["currency"] == "XTR"
        assert stack.bot.invoices[0]["prices"][0].amount == 15
        results = await stack.worker.tick()
        assert results and results[0].status == "completed"
        assert results[0].executed is True
        assert len(stack.profile.set_calls) == 1
        assert stack.profile.set_calls[0][0] == PNG
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.DELIVERED
        assert order.financial_state is FinancialState.STARS_PAID
        assert order.execution_ref == f"avatar:{order_id}"
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.APPLIED
        assert session.applied_file_unique_id == stack.profile.unique
        assert session.expires_at == session.applied_at + 3600
        events = [e["event"] for e in await stack.avatar_store.list_events(order_id)]
        assert "previewed" in events and "applied" in events
        # Real ledger fact exists for the fake Stars payment; no provider call.
        cursor = await stack.db.db.execute(
            "SELECT COUNT(*) FROM shop_ledger WHERE kind='payment_credit'")
        assert (await cursor.fetchone())[0] == 1
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_quote_target_file_id_survives_to_executor(tmp_path):
    # Shared panel contract: the frozen quote keeps the image reference and
    # the executor resolves it without the user pasting a file_id.
    stack = await make_stack(tmp_path, price=15,
                             catalog_cls=AvatarTargetCatalog)
    try:
        order_id, _job_id = await paid_generic_avatar(
            stack, target={"file_id": "photo-target-1", "origin": "reply",
                           "message_id": 77})
        order = stack.store.get(order_id)
        assert order.quote.terms["target"]["file_id"] == "photo-target-1"
        assert order.quote.terms["target"]["origin"] == "reply"
        tick = await stack.worker.tick()
        assert tick and tick[0].status == "completed"
        assert len(stack.profile.set_calls) == 1
        assert stack.profile.set_calls[0][0] == PNG
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.APPLIED
        assert session.source_origin == "reply"
        assert session.source_ref is not None
        assert session.source_ref.kind == "media"
        assert session.source_ref.origin == "reply"
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_quote_target_media_ref_survives_to_executor(tmp_path):
    from services import action_runtime as action_refs

    stack = await make_stack(tmp_path, price=15,
                             catalog_cls=AvatarTargetCatalog)
    try:
        asset = await stack.assets.save(
            None, chat_id=CHAT, content=PNG, mime="image/png",
            kind="avatar_source", key="context-source")
        ref = action_refs.MediaRef(
            ref_id=asset.asset_id, chat_scope=CHAT, origin="context",
            producer="context")
        AvatarTargetCatalog.injected_target = {
            "media_ref": ref.as_dict(), "origin": "context"}
        order_id, _job_id = await paid_generic_avatar(stack, target=None)
        order = stack.store.get(order_id)
        assert order.quote.terms["target"]["media_ref"]["ref_id"] == (
            asset.asset_id)
        tick = await stack.worker.tick()
        assert tick and tick[0].status == "completed"
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.APPLIED
        assert session.source_origin == "context"
        assert session.source_ref is not None
        assert session.source_ref.origin == "context"
    finally:
        AvatarTargetCatalog.injected_target = {}
        await close_stack(stack)


@pytest.mark.asyncio
async def test_generic_avatar_without_image_is_refused_before_payment(tmp_path):
    stack = await make_stack(tmp_path, price=15,
                             catalog_cls=AvatarTargetCatalog)
    try:
        with pytest.raises(AvatarPurchaseError) as exc:
            await stack.service.start_purchase(
                ProductKey.AVATAR, user_id=BUYER, chat_id=CHAT,
                duration_seconds=3600, target=None, now=NOW)
        assert exc.value.reason == "source_missing"
        assert "изображение не получено" in exc.value.message
        assert len(stack.bot.invoices) == 0
        orders = stack.store.list_by_user(BUYER)
        assert all(order.payment is None for order in orders)
        assert all(order.status is not OrderStatus.PAID for order in orders)
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_generic_avatar_invalid_image_is_refused_before_payment(tmp_path):
    stack = await make_stack(tmp_path, price=15,
                             catalog_cls=AvatarTargetCatalog,
                             bot_source=b"not an image")
    try:
        with pytest.raises(AvatarPurchaseError) as exc:
            await stack.service.start_purchase(
                ProductKey.AVATAR, user_id=BUYER, chat_id=CHAT,
                duration_seconds=3600,
                target={"file_id": "photo-bad", "origin": "sent"}, now=NOW)
        assert exc.value.reason == "source_invalid"
        assert "PNG или JPEG" in exc.value.message
        assert len(stack.bot.invoices) == 0
        orders = stack.store.list_by_user(BUYER)
        assert all(order.payment is None for order in orders)
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_admin_free_run_does_not_take_stars(tmp_path):
    stack = await make_stack(tmp_path, price=15, admin=True)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600,
            mode="admin")
        assert preview.price_text == "Бесплатно"
        caption = preview.caption()
        assert "Стоимость: Бесплатно." in caption
        assert "15 ★" not in caption
        assert "Для вас бесплатно" not in caption
        result = await stack.avatar.confirm(
            preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert result.kind == "free"
        assert len(stack.bot.invoices) == 0
        order = stack.store.get(preview.order_id)
        assert order.payment is None
        assert order.quote.authorization_source.value == "admin_bypass"
        assert order.financial_state is FinancialState.ADMIN_BYPASS
        results = await stack.worker.tick()
        assert results and results[0].status == "completed"
        assert stack.profile.unique != "base-unique"
        cursor = await stack.db.db.execute(
            "SELECT COUNT(*) FROM shop_ledger WHERE kind='payment_credit'")
        assert (await cursor.fetchone())[0] == 0
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_zero_stars_avatar_runs_without_invoice(tmp_path):
    stack = await make_stack(tmp_path, price=0)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        assert preview.price_text == "Бесплатно"
        result = await stack.avatar.confirm(
            preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert result.kind == "free"
        assert len(stack.bot.invoices) == 0
        order = stack.store.get(preview.order_id)
        assert order.payment is None
        assert order.quote.authorization_source.value == "zero_price"
        results = await stack.worker.tick()
        assert results and results[0].status == "completed"
        cursor = await stack.db.db.execute(
            "SELECT COUNT(*) FROM shop_ledger WHERE kind='payment_credit'")
        assert (await cursor.fetchone())[0] == 0
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_avatar_does_not_require_collective_vote(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        # Avatar §8.1 is a separate global slot; the vote product is separate.
        assert preview.order.quote is not None
        assert preview.order.quote.product_key is ProductKey.AVATAR
        assert stack.vote.calls == 0
        assert UnavailableReason.VOTE_UNAVAILABLE not in (
            stack.catalog.evaluate(
                ProductKey.AVATAR,
                OfferContext(chat_id=CHAT, vote_available=False,
                             executor_available=True)).reasons)
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_double_confirm_does_not_create_second_invoice(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        first = await stack.avatar.confirm(
            preview.order_id, user_id=BUYER, chat_id=CHAT)
        second = await stack.avatar.confirm(
            preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert first.kind == "invoice"
        assert second.kind == "already_started"
        assert len(stack.bot.invoices) == 1
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_confirm_invoice_transport_failure_cancels_checkout(tmp_path):
    """D1: failed send_invoice must not leave a false awaiting-payment order."""
    stack = await make_stack(tmp_path, price=15)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)

        async def _boom(**kwargs):
            raise RuntimeError("invoice transport down")

        stack.bot.send_invoice = _boom
        with pytest.raises(AvatarPurchaseError) as exc:
            await stack.avatar.confirm(
                preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert exc.value.reason == "invoice_failed"
        order = stack.store.get(preview.order_id)
        assert order.status is OrderStatus.CANCELLED
        assert order.financial_state is FinancialState.NONE
        assert order.payment is None
        assert stack.bot.invoices == []
    finally:
        await close_stack(stack)


def _asset_files(stack, session) -> list:
    """Existing files for a session's source/baseline assets."""
    files = []
    for asset_id in (session.source_asset_id, session.baseline_asset_id):
        if asset_id:
            files.extend(list(stack.assets.directory.glob(f"{asset_id}.*")))
    return files


@pytest.mark.asyncio
async def test_create_invoice_without_returned_invoice_is_not_recorded(tmp_path):
    """D1: a non-raising empty transport result is not an invoice.

    ``send_invoice`` answering ``None`` must not record ``invoice_sent`` or
    leave the order ``awaiting_payment``; the avatar slot is released too.
    """
    from services.shop_orders import PaymentStateError, invoice_sent

    stack = await make_stack(tmp_path, price=15)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)

        async def _none(**kwargs):
            return None

        stack.bot.send_invoice = _none
        order = stack.store.get(preview.order_id)
        context = await stack.avatar._context(
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600, mode="user")
        with pytest.raises(PaymentStateError):
            await stack.service.create_invoice(
                order.order_id, context=context,
                expected_version=order.version,
                idempotency_key=f"direct-invoice:{order.order_id}",
                send=True)
        order = stack.store.get(order.order_id)
        assert order.status is OrderStatus.CANCELLED
        assert order.financial_state is FinancialState.NONE
        assert order.payment is None
        assert invoice_sent(order) is False
        session = await stack.avatar_store.get(preview.order_id)
        assert session.status == AvatarSessionStatus.CANCELLED
        assert _asset_files(stack, preview.session) == []
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_confirm_invoice_none_return_releases_slot_and_retry_works(
        tmp_path):
    """D1: no false «Ожидаю оплату» and an immediate retry after no invoice."""
    stack = await make_stack(tmp_path, price=15)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)

        async def _none(**kwargs):
            return None

        stack.bot.send_invoice = _none
        with pytest.raises(AvatarPurchaseError) as exc:
            await stack.avatar.confirm(
                preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert exc.value.reason == "invoice_failed"
        assert "Ожидаю оплату" not in str(exc.value)
        session = await stack.avatar_store.get(preview.order_id)
        assert session.status == AvatarSessionStatus.CANCELLED
        assert _asset_files(stack, preview.session) == []
        assert stack.bot.invoices == []

        # The retry must not be told «Сначала завершится текущее изменение».
        del stack.bot.send_invoice
        retry = await stack.avatar.prepare(
            source=AvatarSource(OTHER_IMAGE, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        assert retry.order_id != preview.order_id
        result = await stack.avatar.confirm(
            retry.order_id, user_id=BUYER, chat_id=CHAT)
        assert result.kind == "invoice"
        assert result.invoice.invoice is not None
        assert "Ожидаю оплату" in result.text
        assert len(stack.bot.invoices) == 1
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_confirm_free_failure_releases_slot_and_retry_works(tmp_path):
    """D1: a failed free authorization releases the slot for an immediate retry."""
    stack = await make_stack(tmp_path, price=0)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)

        async def _boom(*args, **kwargs):
            raise RuntimeError("authorize down")

        stack.service.authorize_free = _boom
        with pytest.raises(AvatarPurchaseError) as exc:
            await stack.avatar.confirm(
                preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert exc.value.reason == "free_authorization_failed"
        order = stack.store.get(preview.order_id)
        assert order.status is OrderStatus.CANCELLED
        assert order.payment is None
        session = await stack.avatar_store.get(preview.order_id)
        assert session.status == AvatarSessionStatus.CANCELLED
        assert _asset_files(stack, preview.session) == []
        assert stack.bot.invoices == []

        del stack.service.authorize_free
        retry = await stack.avatar.prepare(
            source=AvatarSource(OTHER_IMAGE, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        result = await stack.avatar.confirm(
            retry.order_id, user_id=BUYER, chat_id=CHAT)
        assert result.kind == "free"
        assert stack.store.get(retry.order_id).status is \
            OrderStatus.AUTHORIZED_UNPAID
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_confirm_begin_checkout_failure_releases_slot_and_retry_works(tmp_path):
    """D1-2: ``begin_checkout`` failure releases the previewed session/slot."""
    from services.shop_orders import invoice_sent

    stack = await make_stack(tmp_path, price=15)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        assert preview.session.status is AvatarSessionStatus.PREVIEWED
        assert _asset_files(stack, preview.session) != []

        def _boom(*args, **kwargs):
            raise RuntimeError("checkout boundary down")

        stack.service.orders.begin_checkout = _boom
        with pytest.raises(AvatarPurchaseError) as exc:
            await stack.avatar.confirm(
                preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert exc.value.reason == "checkout_failed"
        order = stack.store.get(preview.order_id)
        assert order.status is OrderStatus.CANCELLED
        assert order.payment is None
        assert invoice_sent(order) is False
        session = await stack.avatar_store.get(preview.order_id)
        assert session.status == AvatarSessionStatus.CANCELLED
        assert _asset_files(stack, session) == []
        assert stack.bot.invoices == []

        # Immediate retry: the failed attempt must not answer slot_occupied.
        del stack.service.orders.begin_checkout
        retry = await stack.avatar.prepare(
            source=AvatarSource(OTHER_IMAGE, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        result = await stack.avatar.confirm(
            retry.order_id, user_id=BUYER, chat_id=CHAT)
        assert result.kind == "invoice"
        assert len(stack.bot.invoices) == 1
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_authorize_free_keeps_a_durable_authorization(tmp_path):
    """Negative control: a failure after the authorization fact is not a cancel."""
    stack = await make_stack(tmp_path, price=0)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)

        async def _boom(order, grant_id):
            raise RuntimeError("queue down")

        stack.service.execution_queue.enqueue = _boom
        with pytest.raises(AvatarPurchaseError) as exc:
            await stack.avatar.confirm(
                preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert exc.value.reason == "free_authorization_failed"
        order = stack.store.get(preview.order_id)
        assert order.status is OrderStatus.AUTHORIZED_UNPAID
        assert order.payment is None
        session = await stack.avatar_store.get(preview.order_id)
        assert session.status == AvatarSessionStatus.CHECKOUT
        assert _asset_files(stack, session) != []
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_abandon_checkout_preserves_confirmed_payment(tmp_path):
    """D1 negative control: a real payment is never abandoned."""
    stack = await make_stack(tmp_path, price=15)
    try:
        _preview, order_id, _job = await paid_avatar(stack)
        order = stack.store.get(order_id)
        assert order.payment is not None
        await stack.avatar.abandon_checkout(order_id, reason="probe")
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.PAID
        assert order.payment is not None
        session = await stack.avatar_store.get(order_id)
        assert session.status != AvatarSessionStatus.CANCELLED
        assert _asset_files(stack, session) != []
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_abandon_checkout_preserves_sent_invoice(tmp_path):
    """D1 negative control: an already sent payable invoice keeps its slot."""
    from services.shop_orders import invoice_sent

    stack = await make_stack(tmp_path, price=15)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        result = await stack.avatar.confirm(
            preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert result.kind == "invoice"
        order = stack.store.get(preview.order_id)
        assert invoice_sent(order) is True
        await stack.avatar.abandon_checkout(
            preview.order_id, reason="probe")
        order = stack.store.get(preview.order_id)
        assert order.status is OrderStatus.AWAITING_PAYMENT
        assert invoice_sent(order) is True
        session = await stack.avatar_store.get(preview.order_id)
        assert session.status == AvatarSessionStatus.CHECKOUT
        assert _asset_files(stack, session) != []
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_one_global_avatar_slot_blocks_second_preview(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        first = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        with pytest.raises(AvatarPurchaseError) as exc:
            await stack.avatar.prepare(
                source=AvatarSource(OTHER_IMAGE, "image/png", "sent"),
                user_id=OTHER, chat_id=CHAT, duration_seconds=3600)
        assert exc.value.reason == "slot_occupied"
        assert len(stack.bot.invoices) == 0
        assert len(await stack.avatar_store.list_attention()) == 0
        # Only the first preview remains open; the second draft was cancelled.
        orders = stack.store.list_by_user(OTHER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.CANCELLED
        assert (await stack.avatar_store.get(first.order_id)).status == (
            AvatarSessionStatus.PREVIEWED)
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_unauthorized_and_missing_membership_are_refused_before_money(
        tmp_path):
    stack = await make_stack(tmp_path, allowed=False)
    try:
        with pytest.raises(Exception) as exc:
            await stack.avatar.prepare(
                source=AvatarSource(PNG, "image/png", "sent"),
                user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        assert UnavailableReason.NOT_PERMITTED.value in str(exc.value.reasons)
        assert len(stack.bot.invoices) == 0
    finally:
        await close_stack(stack)
    membership_dir = tmp_path / "membership"
    membership_dir.mkdir(parents=True, exist_ok=True)
    stack = await make_stack(
        membership_dir, membership=FakeMembership(verified=False))
    try:
        with pytest.raises(AvatarMembershipDenied):
            await stack.avatar.prepare(
                source=AvatarSource(PNG, "image/png", "sent"),
                user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        assert len(stack.bot.invoices) == 0
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_unavailable_executor_blocks_checkout(tmp_path):
    stack = await make_stack(tmp_path, register_avatar=False)
    try:
        with pytest.raises(Exception) as exc:
            await stack.avatar.prepare(
                source=AvatarSource(PNG, "image/png", "sent"),
                user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        assert UnavailableReason.EXECUTOR_UNAVAILABLE.value in str(exc.value.reasons)
        assert len(stack.bot.invoices) == 0
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_admin_mode_requires_global_admin(tmp_path):
    stack = await make_stack(tmp_path, admin=False)
    try:
        with pytest.raises(AvatarAdminRequired):
            await stack.avatar.prepare(
                source=AvatarSource(PNG, "image/png", "sent"),
                user_id=BUYER, chat_id=CHAT, duration_seconds=3600,
                mode="admin")
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_missing_price_is_free_without_invoice_and_restores(tmp_path):
    # Owner price semantics: NULL/unset = free.  The avatar product must not
    # be blocked by a missing price and must not require an invoice/secret.
    stack = await make_stack(
        tmp_path,
        settings=MappingSettings({"shop.products.avatar.enabled": True}))
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        assert preview.price_text == "Бесплатно"
        result = await stack.avatar.confirm(
            preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert result.kind == "free"
        assert len(stack.bot.invoices) == 0
        order = stack.store.get(preview.order_id)
        assert order.payment is None
        assert order.quote.actual_price_xtr == 0
        assert order.quote.authorization_source.value == "zero_price"
        tick = await stack.worker.tick()
        assert tick and tick[0].status == "completed"
        assert stack.profile.unique != "base-unique"
        session = await stack.avatar_store.get(preview.order_id)
        assert session.status == AvatarSessionStatus.APPLIED
        later = datetime.fromtimestamp(session.expires_at + 1, timezone.utc)
        swept = await stack.lifecycle.sweep(now=later)
        assert swept and swept[0]["status"] == AvatarSessionStatus.RESTORED
        assert stack.profile.unique == "base-unique"
        cursor = await stack.db.db.execute(
            "SELECT COUNT(*) FROM shop_ledger WHERE kind='payment_credit'")
        assert (await cursor.fetchone())[0] == 0
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_explicit_zero_price_without_tiers_is_free(tmp_path):
    stack = await make_stack(
        tmp_path,
        settings=MappingSettings({
            "shop.products.avatar.enabled": True,
            "shop.products.avatar.price_xtr": 0,
        }))
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        assert preview.price_text == "Бесплатно"
        result = await stack.avatar.confirm(
            preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert result.kind == "free"
        assert len(stack.bot.invoices) == 0
        tick = await stack.worker.tick()
        assert tick and tick[0].status == "completed"
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_free_avatar_does_not_require_payload_secret(tmp_path):
    # Free avatar: no invoice, no Stars, no payload secret/provider.
    stack = await make_stack(tmp_path, price=0, secret=b"")
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(PNG, "image/png", "sent"),
            user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        result = await stack.avatar.confirm(
            preview.order_id, user_id=BUYER, chat_id=CHAT)
        assert result.kind == "free"
        assert len(stack.bot.invoices) == 0
        tick = await stack.worker.tick()
        assert tick and tick[0].status == "completed"
        assert stack.profile.unique != "base-unique"
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_shop_command_avatar_without_image_asks_for_one():
    from handlers import shop as shop_handler
    from handlers import shop_avatar as avatar_handler

    class _Bot:
        id = 4242
        sent = []

        async def send_message(self, **kwargs):
            self.sent.append(kwargs)
            return SimpleNamespace(message_id=len(self.sent))

        async def get_chat_member(self, chat_id, user_id):
            return SimpleNamespace(status="member", is_member=True)

    class Message:
        text = "/shop buy avatar"
        caption = None
        photo = None
        reply_to_message = None
        from_user = SimpleNamespace(id=BUYER, username="buyer")
        chat = SimpleNamespace(id=CHAT, type="supergroup")
        message_id = 700
        bot = _Bot()

        def __init__(self):
            self.answers = []

        async def answer(self, text, **kwargs):
            self.answers.append(text)

    class Avatar:
        async def prepare_from_message(self, *_args, **_kwargs):
            raise AvatarSourceMissing()

    message = Message()
    from handlers import shop_panel as panel_handler
    from services import shop_panel as panel
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    shop_handler.setup_shop(object())
    avatar_handler.setup_avatar_shop(Avatar())
    try:
        await shop_handler.shop_command(message)
        assert message.answers == []
        assert message.bot.sent
        assert message.bot.sent[-1]["chat_id"] == BUYER
        assert "Пришли изображение" in message.bot.sent[-1]["text"]
    finally:
        shop_handler.setup_shop(None)
        avatar_handler.setup_avatar_shop(None)


@pytest.mark.asyncio
async def test_free_mode_rejects_paid_product(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        with pytest.raises(AvatarNotFree):
            await stack.avatar.prepare(
                source=AvatarSource(PNG, "image/png", "sent"),
                user_id=BUYER, chat_id=CHAT, duration_seconds=3600,
                mode="free")
    finally:
        await close_stack(stack)


# ---------------------------------------------------------------------------
# failure / reconciliation / restart
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_failed_profile_update_refunds_and_leaves_no_half_apply(
        tmp_path):
    profile = FakeProfile()
    profile.fail_set = True
    profile.ignore_set = True
    stack = await make_stack(tmp_path, profile=profile)
    try:
        preview, order_id, _job_id = await paid_avatar(stack)
        results = await stack.worker.tick()
        assert results and results[0].status == "failed"
        order = stack.store.get(order_id)
        assert order.status is OrderStatus.FAILED
        assert order.financial_state is FinancialState.REFUND_PENDING
        assert profile.unique == "base-unique"
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.FAILED
        assert session.last_error == "profile_update_failed"
        assert stack.assets.load(session.source_asset_id) is None
        assert stack.assets.load(session.baseline_asset_id) is None
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_unknown_profile_outcome_uses_attention_not_auto_refund(
        tmp_path):
    profile = FakeProfile()
    profile.fail_verify_once = True
    stack = await make_stack(tmp_path, profile=profile)
    try:
        _preview, order_id, _job_id = await paid_avatar(stack)
        results = await stack.worker.tick()
        assert results and results[0].status == "failed"
        order = stack.store.get(order_id)
        assert order.financial_state is FinancialState.REFUND_ATTENTION
        assert order.refund is not None and order.refund.status == "attention"
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.RESTORE_ATTENTION
        assert session.last_error == "outcome_unknown"
        # The profile may already be applied; baseline stays for recovery.
        assert stack.assets.load(session.baseline_asset_id) == BASELINE
        assert stack.assets.load(session.source_asset_id) == PNG
        applied_calls = len(stack.profile.set_calls)
        # The maintenance cycle retries attention, but with an unknown applied
        # id it must not blindly restore/overwrite the profile.
        swept = await stack.lifecycle.sweep(now=NOW)
        assert any(item["order_id"] == order_id for item in swept)
        assert len(stack.profile.set_calls) == applied_calls
        assert stack.profile.unique != "base-unique"
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.RESTORE_ATTENTION
        assert session.last_error == "unknown_profile"
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_restart_reconciles_applied_profile_without_second_apply(
        tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        preview, order_id, _job_id = await paid_avatar(stack)
        # Simulate crash: order executing, session applying, profile already
        # changed by the first setMyProfilePhoto call.
        order = stack.store.get(order_id)
        started = stack.orders.start_execution(
            order_id, expected_version=order.version,
            idempotency_key=f"test-start:{order_id}", now=NOW)
        session = await stack.avatar_store.get(order_id)
        # The first setMyProfilePhoto already changed the visible profile.
        await stack.profile.set_photo(PNG, "image/png")
        applied = stack.profile.unique
        await stack.avatar_store.update(
            order_id, expected_revision=session.revision,
            changes={"status": AvatarSessionStatus.APPLYING})
        handler = stack.effects.handler_for(ProductKey.AVATAR)
        ref = await handler(
            started, grant_id="g", job_id="j", action_key="a",
            resume_cursor=f"{CHECKPOINT_EFFECT_PRODUCED_PREFIX}"
                          f"{session.source_asset_id}",
            checkpoint=lambda _cursor: _truthy())
        assert ref == f"avatar:{order_id}"
        assert len(stack.profile.set_calls) == 1
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.APPLIED
        assert session.applied_file_unique_id == applied
    finally:
        await close_stack(stack)


async def _truthy():
    return True


@pytest.mark.asyncio
async def test_restart_after_applying_without_profile_change_releases_slot(
        tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        _preview, order_id, _job_id = await paid_avatar(stack)
        order = stack.store.get(order_id)
        stack.orders.start_execution(
            order_id, expected_version=order.version,
            idempotency_key=f"test-start:{order_id}", now=NOW)
        session = await stack.avatar_store.get(order_id)
        await stack.avatar_store.update(
            order_id, expected_revision=session.revision,
            changes={"status": AvatarSessionStatus.APPLYING})
        calls = len(stack.profile.set_calls)
        results = await stack.lifecycle.sweep(now=NOW)
        assert any(item["order_id"] == order_id for item in results)
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.CANCELLED
        assert session.last_error == ""
        assert len(stack.profile.set_calls) == calls
        assert stack.profile.unique == "base-unique"
        assert stack.assets.load(session.source_asset_id) is None
        assert stack.assets.load(session.baseline_asset_id) is None
        assert await stack.avatar_store.list_in_progress() == []
        # Release the shop slot too and prove a new preview can start.
        fresh = stack.store.get(order_id)
        stack.orders.mark_failed(
            order_id, expected_version=fresh.version,
            idempotency_key=f"test-fail:{order_id}",
            failure_reason="test_abort", now=NOW)
        new = await stack.avatar.prepare(
            source=AvatarSource(OTHER_IMAGE, "image/png", "sent"),
            user_id=OTHER, chat_id=CHAT, duration_seconds=3600)
        assert new.session.status == AvatarSessionStatus.PREVIEWED
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_restart_inside_restore_completes_baseline_restoration(
        tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        _preview, order_id, _job_id = await paid_avatar(stack)
        await stack.worker.tick()
        session = await stack.avatar_store.get(order_id)
        assert stack.profile.unique == session.applied_file_unique_id
        await stack.avatar_store.update(
            order_id, expected_revision=session.revision,
            changes={"status": AvatarSessionStatus.RESTORING})
        results = await stack.lifecycle.sweep(now=NOW)
        assert any(item["order_id"] == order_id for item in results)
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.RESTORED
        assert stack.profile.unique == "base-unique"
        assert stack.assets.load(session.source_asset_id) is None
        assert stack.assets.load(session.baseline_asset_id) is None
        assert await stack.avatar_store.list_in_progress() == []
        # Idempotent restart: a second sweep does not restore again.
        calls = len(stack.profile.set_calls)
        await stack.lifecycle.sweep(now=NOW)
        assert len(stack.profile.set_calls) == calls
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_restart_after_unknown_apply_does_not_double_apply(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        _preview, order_id, _job_id = await paid_avatar(stack)
        order = stack.store.get(order_id)
        stack.orders.start_execution(
            order_id, expected_version=order.version,
            idempotency_key=f"test-start:{order_id}", now=NOW)
        # Simulate setMyProfilePhoto succeeded but the applied id was not
        # persisted, then the process died.
        await stack.profile.set_photo(PNG, "image/png")
        session = await stack.avatar_store.get(order_id)
        await stack.avatar_store.update(
            order_id, expected_revision=session.revision,
            changes={"status": AvatarSessionStatus.APPLYING})
        assert len(stack.profile.set_calls) == 1
        results = await stack.lifecycle.sweep(now=NOW)
        assert any(item["order_id"] == order_id for item in results)
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.RESTORE_ATTENTION
        assert session.last_error == "apply_outcome_unknown"
        # No second avatar apply; the profile is left for admin resolution.
        assert len(stack.profile.set_calls) == 1
        assert stack.profile.unique != "base-unique"
        assert await stack.avatar_store.list_in_progress() == []
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_attention_retry_never_overwrites_unknown_profile(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        source = await stack.assets.save(
            None, chat_id=CHAT, content=PNG, mime="image/png",
            kind="avatar_source", key="attn")
        baseline = await stack.assets.save(
            None, chat_id=CHAT, content=BASELINE, mime="image/png",
            kind="avatar_baseline", key="attn")
        await stack.avatar_store.create(AvatarSession(
            order_id="attn", buyer_user_id=BUYER, chat_id=CHAT,
            status=AvatarSessionStatus.APPLYING,
            source_asset_id=source.asset_id,
            baseline_asset_id=baseline.asset_id,
            baseline_file_unique_id="base-unique",
            applied_file_unique_id="",
            duration_seconds=3600, created_at=100.0, updated_at=100.0))
        stack.profile.unique = "external-new"
        stack.profile.content = OTHER_IMAGE
        # First sweep: applying with unknown profile -> attention (no set).
        first = await stack.lifecycle.sweep(now=NOW)
        assert first and first[0]["status"] == (
            AvatarSessionStatus.RESTORE_ATTENTION)
        assert len(stack.profile.set_calls) == 0
        assert stack.profile.unique == "external-new"
        # Second sweep: attention retry must not blindly restore the baseline.
        second = await stack.lifecycle.sweep(now=NOW)
        assert second and second[0]["status"] == (
            AvatarSessionStatus.RESTORE_ATTENTION)
        session = await stack.avatar_store.get("attn")
        assert session.status == AvatarSessionStatus.RESTORE_ATTENTION
        assert session.last_error == "unknown_profile"
        assert len(stack.profile.set_calls) == 0
        assert stack.profile.unique == "external-new"
        assert stack.profile.content == OTHER_IMAGE
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_attention_retry_defers_when_new_avatar_owns_slot(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        old_source = await stack.assets.save(
            None, chat_id=CHAT, content=PNG, mime="image/png",
            kind="avatar_source", key="old")
        old_baseline = await stack.assets.save(
            None, chat_id=CHAT, content=BASELINE, mime="image/png",
            kind="avatar_baseline", key="old")
        new_source = await stack.assets.save(
            None, chat_id=CHAT, content=PNG, mime="image/png",
            kind="avatar_source", key="new")
        new_baseline = await stack.assets.save(
            None, chat_id=CHAT, content=BASELINE, mime="image/png",
            kind="avatar_baseline", key="new")
        await stack.avatar_store.create(AvatarSession(
            order_id="old-attention", buyer_user_id=BUYER, chat_id=CHAT,
            status=AvatarSessionStatus.RESTORE_ATTENTION,
            source_asset_id=old_source.asset_id,
            baseline_asset_id=old_baseline.asset_id,
            baseline_file_unique_id="base-unique",
            applied_file_unique_id="", duration_seconds=3600,
            created_at=100.0, updated_at=100.0))
        await stack.avatar_store.create(AvatarSession(
            order_id="new-applied", buyer_user_id=OTHER, chat_id=CHAT,
            status=AvatarSessionStatus.APPLIED,
            source_asset_id=new_source.asset_id,
            baseline_asset_id=new_baseline.asset_id,
            baseline_file_unique_id="new-base",
            applied_file_unique_id="new-applied-id",
            applied_at=200.0, expires_at=300.0, duration_seconds=100,
            created_at=200.0, updated_at=200.0))
        stack.profile.unique = "new-applied-id"
        stack.profile.content = OTHER_IMAGE
        later = datetime.fromtimestamp(301.0, timezone.utc)
        results = await stack.lifecycle.sweep(now=later)
        # Old attention was deferred (slot held by new-applied); the new
        # applied session still expired and restored in the same sweep.
        assert any(item["order_id"] == "new-applied"
                   and item["status"] == AvatarSessionStatus.RESTORED
                   for item in results)
        old = await stack.avatar_store.get("old-attention")
        assert old.status == AvatarSessionStatus.RESTORE_ATTENTION
        new = await stack.avatar_store.get("new-applied")
        assert new.status == AvatarSessionStatus.RESTORED
        assert stack.profile.unique == "base-unique"
        assert len(stack.profile.set_calls) == 1
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_second_worker_tick_after_delivery_does_not_reapply(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        _preview, order_id, _job_id = await paid_avatar(stack)
        first = await stack.worker.tick()
        assert first and first[0].status == "completed"
        calls = len(stack.profile.set_calls)
        second = await stack.worker.tick()
        assert second == [] or second[0].status in ("completed", "skipped")
        assert len(stack.profile.set_calls) == calls
        assert stack.profile.unique != "base-unique"
    finally:
        await close_stack(stack)


# ---------------------------------------------------------------------------
# restore lifecycle
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_expiry_restores_baseline_and_cleans_assets(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        _preview, order_id, _job_id = await paid_avatar(stack)
        await stack.worker.tick()
        session = await stack.avatar_store.get(order_id)
        applied = stack.profile.unique
        later = datetime.fromtimestamp(
            session.expires_at + 1, timezone.utc)
        results = await stack.lifecycle.sweep(now=later)
        assert results and results[0]["status"] == AvatarSessionStatus.RESTORED
        assert stack.profile.unique == "base-unique"
        assert stack.profile.content == BASELINE
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.RESTORED
        assert session.applied_file_unique_id == applied
        assert stack.assets.load(session.source_asset_id) is None
        assert stack.assets.load(session.baseline_asset_id) is None
        events = [e["event"] for e in await stack.avatar_store.list_events(order_id)]
        assert "restored" in events
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_external_profile_change_is_reported_not_overwritten(tmp_path):
    stack = await make_stack(tmp_path, price=15)
    try:
        _preview, order_id, _job_id = await paid_avatar(stack)
        await stack.worker.tick()
        # Someone changes the profile outside the paid session.
        stack.profile.unique = "external-new"
        stack.profile.content = OTHER_IMAGE
        session = await stack.avatar_store.get(order_id)
        later = datetime.fromtimestamp(
            session.expires_at + 1, timezone.utc)
        calls = len(stack.profile.set_calls)
        results = await stack.lifecycle.sweep(now=later)
        assert results and results[0]["status"] == (
            AvatarSessionStatus.RESTORE_CONFLICT)
        assert len(stack.profile.set_calls) == calls
        assert stack.profile.unique == "external-new"
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.RESTORE_CONFLICT
        assert session.last_error == "profile_changed_externally"
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_restore_failure_keeps_baseline_for_attention(tmp_path):
    profile = FakeProfile()
    stack = await make_stack(tmp_path, price=15, profile=profile)
    try:
        _preview, order_id, _job_id = await paid_avatar(stack)
        await stack.worker.tick()
        profile.fail_set = True
        profile.ignore_set = True
        session = await stack.avatar_store.get(order_id)
        later = datetime.fromtimestamp(
            session.expires_at + 1, timezone.utc)
        results = await stack.lifecycle.sweep(now=later)
        assert results and results[0]["status"] == (
            AvatarSessionStatus.RESTORE_ATTENTION)
        session = await stack.avatar_store.get(order_id)
        assert session.status == AvatarSessionStatus.RESTORE_ATTENTION
        assert stack.assets.load(session.baseline_asset_id) == BASELINE
    finally:
        await close_stack(stack)


@pytest.mark.asyncio
async def test_newer_active_avatar_supersedes_expired_session(tmp_path):
    store = InMemoryAvatarStore()
    assets = AvatarAssetStore(directory=tmp_path / "assets")
    profile = FakeProfile()
    lifecycle = AvatarLifecycle(store=store, assets=assets, profile=profile,
                                now_fn=lambda: NOW)
    old = AvatarSession(
        order_id="old", buyer_user_id=BUYER, chat_id=CHAT,
        status=AvatarSessionStatus.APPLIED, source_asset_id="a",
        baseline_asset_id="b", baseline_file_unique_id="base-unique",
        applied_file_unique_id="old-applied", applied_at=100.0,
        expires_at=200.0, duration_seconds=100, created_at=90.0)
    new = AvatarSession(
        order_id="new", buyer_user_id=BUYER, chat_id=CHAT,
        status=AvatarSessionStatus.APPLIED, source_asset_id="c",
        baseline_asset_id="d", baseline_file_unique_id="base-unique",
        applied_file_unique_id="new-applied", applied_at=300.0,
        expires_at=900.0, duration_seconds=600, created_at=300.0)
    await store.create(old)
    await store.create(new)
    results = await lifecycle.sweep(
        now=datetime.fromtimestamp(250.0, timezone.utc))
    assert results and results[0]["order_id"] == "old"
    assert results[0]["status"] == AvatarSessionStatus.SUPERSEDED
    assert (await store.get("new")).status == AvatarSessionStatus.APPLIED


@pytest.mark.asyncio
async def test_stale_preview_assets_are_cleaned(tmp_path):
    store = InMemoryAvatarStore()
    assets = AvatarAssetStore(directory=tmp_path / "assets")
    lifecycle = AvatarLifecycle(store=store, assets=assets,
                                profile=FakeProfile(), now_fn=lambda: NOW)
    source = await assets.save(
        None, chat_id=CHAT, content=PNG, mime="image/png",
        kind="avatar_source", key="order")
    baseline = await assets.save(
        None, chat_id=CHAT, content=BASELINE, mime="image/png",
        kind="avatar_baseline", key="order")
    await store.create(AvatarSession(
        order_id="stale", buyer_user_id=BUYER, chat_id=CHAT,
        status=AvatarSessionStatus.PREVIEWED,
        source_asset_id=source.asset_id,
        baseline_asset_id=baseline.asset_id,
        baseline_file_unique_id="base-unique",
        created_at=100.0, duration_seconds=3600))
    later = datetime.fromtimestamp(
        100.0 + 24 * 3600 + 1, timezone.utc)
    results = await lifecycle.sweep(now=later)
    assert results and results[0]["status"] == AvatarSessionStatus.CANCELLED
    assert assets.load(source.asset_id) is None
    assert assets.load(baseline.asset_id) is None


# ---------------------------------------------------------------------------
# statuses / adapter
# ---------------------------------------------------------------------------


def test_status_texts_have_no_technical_codes():
    assert status_text("awaiting_payment") == "Ожидаю оплату"
    assert status_text("paid") == "Оплачено"
    assert status_text("executing") == "Выполняю"
    assert status_text("delivered") == "Выполнено"
    assert status_text("cancelled") == "Отменено"
    assert status_text("refunded") == "Звёзды возвращены"
    assert status_text("failed") == "Не получилось."
    assert status_text("failed", financial_state="refund_pending") == (
        "Возвращаю звёзды")
    assert status_text("failed", financial_state="refund_attention") == (
        "Проверяю состояние платежа")
    assert "refund_pending" not in status_text("refund_pending")
    session = AvatarSession(
        order_id="o", buyer_user_id=BUYER, chat_id=CHAT,
        status=AvatarSessionStatus.APPLIED, expires_at=1000.0)
    text = status_text("delivered", session=session,
                       now=datetime.fromtimestamp(900.0, timezone.utc))
    assert text.startswith("Действует до")


def test_duration_and_scope_labels_are_russian():
    assert duration_label(3600) == "1 ч."
    assert duration_label(86400) == "1 дн."
    assert "всех чатах" in scope_warning()


@pytest.mark.asyncio
async def test_telegram_profile_adapter_uses_set_my_profile_photo():
    from aiogram.types import PhotoSize, UserProfilePhotos

    class Bot:
        id = 77

        def __init__(self):
            self.calls = []

        async def get_user_profile_photos(self, user_id, limit=1):
            self.calls.append(("photos", user_id, limit))
            return UserProfilePhotos(total_count=1, photos=[[
                PhotoSize(file_id="small", file_unique_id="u-small",
                          width=10, height=10),
                PhotoSize(file_id="big", file_unique_id="u-big",
                          width=640, height=640),
            ]])

        async def get_file(self, file_id):
            self.calls.append(("get_file", file_id))
            return SimpleNamespace(file_path="photos/file.png")

        async def download_file(self, file_path):
            self.calls.append(("download_file", file_path))
            return io.BytesIO(PNG)

        async def set_my_profile_photo(self, photo):
            self.calls.append(("set", photo))
            return True

        async def remove_my_profile_photo(self):
            self.calls.append(("remove",))
            return True

    bot = Bot()
    adapter = TelegramAvatarProfile(bot)
    photo = await adapter.current_photo(with_bytes=True)
    assert photo.file_unique_id == "u-big"
    assert photo.content == PNG
    assert ("get_file", "big") in bot.calls
    assert await adapter.set_photo(PNG, "image/png") is True
    set_call = [c for c in bot.calls if c[0] == "set"][0]
    static = set_call[1]
    assert static.photo.data == PNG
    assert static.photo.filename == "avatar.png"
    assert await adapter.remove_photo() is True


@pytest.mark.asyncio
async def test_baseline_unavailable_blocks_purchase(tmp_path):
    profile = FakeProfile()
    profile.unique = None
    stack = await make_stack(tmp_path, profile=profile)
    try:
        with pytest.raises(AvatarBaselineUnavailable):
            await stack.avatar.prepare(
                source=AvatarSource(PNG, "image/png", "sent"),
                user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
        assert len(stack.bot.invoices) == 0
    finally:
        await close_stack(stack)
