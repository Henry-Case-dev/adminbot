"""IMAGE-STARS-CREDITS-20261107 + ADMIN-BYPASS-FIX-01 acceptance tests.

Covers the package/credit contract (free daily per user/chat, cumulative
packages, atomic reservations, commit-after-delivery/release-on-failure,
restart persistence), the admin bypass with missing/zero/positive price, the
negative non-admin case, and the service surface the UI consumes.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone

import pytest

from services import image_credits, image_generation, worker_budget
from services.database import DatabaseService
from services.shop_catalog import (
    AuthorizationSource,
    Directive,
    MappingSettings,
    OfferContext,
    OfferUnavailable,
    PriceState,
    ProductKey,
    ProductScope,
    ShopCatalog,
    UnavailableReason,
    ViewerContext,
)
from services.shop_image_effect import build_image_generation_handler
from services.shop_context import ShopContextProvider
from services.shop_execution import ShopEffectRegistry, ShopOrderExecuteWorker
from services.shop_runtime import TaskJobExecutionQueue
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from services.shop_orders import (
    FinancialState,
    InMemoryOrderStore,
    Order,
    OrderService,
    OrderStatus,
)
from services.shop_catalog import Quote

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
CHAT = -1005778012842
USER = 7001
OTHER_USER = 7002
OTHER_CHAT = -1005778012843


async def _db(tmp_path) -> DatabaseService:
    db = DatabaseService(str(tmp_path / "credits.db"))
    await db.initialize()
    return db


def _admin() -> ViewerContext:
    return ViewerContext(user_id=USER, is_global_admin=True,
                         global_admin_acl=True)


# ---------------------------------------------------------------------------
# migration v56
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_migration_v56_is_additive_and_idempotent(tmp_path):
    # Assembly 2.58.297: v56 is followed by avatar v57; the step under test is
    # still exactly once and the fresh head is the assembled head (57).
    db = await _db(tmp_path)
    try:
        cur = await db.db.execute("PRAGMA user_version")
        assert (await cur.fetchone())[0] == 57
        for table in (image_credits.LOTS_TABLE,
                      image_credits.RESERVATIONS_TABLE,
                      image_credits.FREE_USAGE_TABLE):
            cur = await db.db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table,))
            assert await cur.fetchone() is not None
        steps = DatabaseService.migration_steps()
        versions = [step.version for step in steps]
        assert versions == sorted(versions)
        assert versions.count(56) == 1
        assert 53 in versions  # shop v53 still present, v56 after it
        await db.initialize()               # repeat — no-op, no duplicates
        cur = await db.db.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version=56")
        assert (await cur.fetchone())[0] == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_v53_copy_upgrades_to_v57_additively(tmp_path):
    path = str(tmp_path / "v53copy.db")
    db = DatabaseService(path)
    await db.initialize()
    # Simulate a production v53 copy: shop tables exist, credit ledger absent.
    for table in (image_credits.FREE_USAGE_TABLE,
                  image_credits.RESERVATIONS_TABLE,
                  image_credits.LOTS_TABLE):
        await db.db.execute(f"DROP TABLE IF EXISTS {table}")
    await db.db.execute(
        "DELETE FROM schema_migrations WHERE version=?",
        (image_credits.IMAGE_CREDITS_SCHEMA_VERSION,))
    await db.db.execute("PRAGMA user_version = 53")
    await db.db.commit()
    await db.close()

    upgraded = DatabaseService(path)
    await upgraded.initialize()
    try:
        cur = await upgraded.db.execute("PRAGMA user_version")
        assert (await cur.fetchone())[0] == 57
        cur = await upgraded.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "(?, ?, ?, 'shop_orders')",
            (image_credits.LOTS_TABLE, image_credits.RESERVATIONS_TABLE,
             image_credits.FREE_USAGE_TABLE))
        names = {row["name"] for row in await cur.fetchall()}
        assert image_credits.LOTS_TABLE in names
        assert "shop_orders" in names
        cur = await upgraded.db.execute(
            "SELECT COUNT(*) AS c FROM schema_migrations WHERE version=56")
        assert (await cur.fetchone())["c"] == 1
        balance = await image_credits.balance(
            upgraded, chat_id=CHAT, user_id=USER, day=date(2026, 12, 3))
        assert balance["paid_available"] == 0
    finally:
        await upgraded.close()


# ---------------------------------------------------------------------------
# ADMIN-BYPASS-FIX-01
# ---------------------------------------------------------------------------

def _product_catalog(values: dict | None = None) -> ShopCatalog:
    return ShopCatalog(settings=MappingSettings(values or {}))


def test_admin_bypass_runs_task_with_missing_price():
    catalog = _product_catalog()
    context = OfferContext(chat_id=CHAT, viewer=_admin(),
                           executor_available=True)
    offer = catalog.evaluate(ProductKey.TASK, context)
    assert offer.can_purchase is True
    assert UnavailableReason.PRICE_MISSING not in offer.reasons
    quote = catalog.build_quote(
        ProductKey.TASK, context, buyer_user_id=USER)
    assert quote.authorization_source is AuthorizationSource.ADMIN_BYPASS
    assert quote.actual_price_xtr == 0


def test_non_admin_missing_price_is_free():
    catalog = _product_catalog()
    context = OfferContext(chat_id=CHAT, executor_available=True)
    offer = catalog.evaluate(ProductKey.TASK, context)
    assert offer.can_purchase is True
    assert offer.price_xtr == 0
    assert UnavailableReason.PRICE_MISSING not in offer.reasons


def test_admin_bypass_zero_and_positive_image_price():
    zero = _product_catalog({image_credits.PACK_PRICE_KEY: 0})
    offer = zero.evaluate(ProductKey.IMAGE_GENERATION,
                          OfferContext(chat_id=CHAT, viewer=_admin(),
                                       executor_available=True))
    assert offer.can_purchase is True and offer.price_xtr == 0
    quote = zero.build_quote(ProductKey.IMAGE_GENERATION,
                             OfferContext(chat_id=CHAT, viewer=_admin(),
                                          executor_available=True),
                             buyer_user_id=USER)
    assert quote.authorization_source is AuthorizationSource.ADMIN_BYPASS
    assert quote.actual_price_xtr == 0

    paid = _product_catalog({image_credits.PACK_PRICE_KEY: 30})
    quote = paid.build_quote(ProductKey.IMAGE_GENERATION,
                             OfferContext(chat_id=CHAT, viewer=_admin(),
                                          executor_available=True),
                             buyer_user_id=USER)
    assert quote.authorization_source is AuthorizationSource.ADMIN_BYPASS
    assert quote.list_price_xtr == 30
    assert quote.actual_price_xtr == 0


def test_admin_bypass_does_not_override_execution_safety():
    catalog = _product_catalog()
    unavailable = catalog.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, viewer=_admin(),
                     executor_available=False))
    assert unavailable.can_purchase is False
    assert UnavailableReason.EXECUTOR_UNAVAILABLE in unavailable.reasons

    disabled = _product_catalog({"shop.products.task.enabled": False})
    offer = disabled.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, viewer=_admin(),
                     executor_available=True))
    assert offer.can_purchase is False
    assert UnavailableReason.PRODUCT_DISABLED in offer.reasons


# ---------------------------------------------------------------------------
# package/credit ledger
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_package_grant_is_idempotent_and_accumulates(tmp_path):
    db = await _db(tmp_path)
    try:
        lot1 = await image_credits.grant_pack(
            db, order_id="o-1", chat_id=CHAT, user_id=USER, quantity=3)
        lot2 = await image_credits.grant_pack(
            db, order_id="o-1", chat_id=CHAT, user_id=USER, quantity=3)
        assert lot1["lot_id"] == lot2["lot_id"]
        await image_credits.grant_pack(
            db, order_id="o-2", chat_id=CHAT, user_id=USER, quantity=3,
            charge_id="charge-2")
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=date(2026, 12, 3))
        assert balance["paid_available"] == 6
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_free_daily_is_per_user_and_per_chat(tmp_path):
    db = await _db(tmp_path)
    try:
        day = date(2026, 12, 3)
        first = await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="u1", day=day,
            free_limit=1)
        assert first["source"] == image_credits.SOURCE_FREE
        second = await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="u2", day=day,
            free_limit=1)
        assert second["action"] == "deny"
        # Другой участник той же конфы — своя квота.
        other = await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=OTHER_USER, idem_key="u3", day=day,
            free_limit=1)
        assert other["source"] == image_credits.SOURCE_FREE
        # Тот же участник в другом чате — независимая квота.
        elsewhere = await image_credits.reserve_credit(
            db, chat_id=OTHER_CHAT, user_id=USER, idem_key="u4", day=day,
            free_limit=1)
        assert elsewhere["source"] == image_credits.SOURCE_FREE
        # Новый календарный день — новая бесплатная попытка.
        next_day = await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="u5",
            day=date(2026, 12, 4), free_limit=1)
        assert next_day["source"] == image_credits.SOURCE_FREE
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_zero_free_limit_is_unlimited_and_never_spends_credits(tmp_path):
    db = await _db(tmp_path)
    try:
        await image_credits.grant_pack(
            db, order_id="o-1", chat_id=CHAT, user_id=USER, quantity=2)
        for index in range(3):
            result = await image_credits.reserve_credit(
                db, chat_id=CHAT, user_id=USER, idem_key=f"k{index}",
                day=date(2026, 12, 3), free_limit=0)
            assert result["source"] == image_credits.SOURCE_FREE_UNLIMITED
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=date(2026, 12, 3),
            free_limit=0)
        assert balance["free_remaining"] is None
        assert balance["paid_available"] == 2
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_concurrent_reservations_cannot_overspend(tmp_path):
    db = await _db(tmp_path)
    try:
        day = date(2026, 12, 3)
        await image_credits.grant_pack(
            db, order_id="o-1", chat_id=CHAT, user_id=USER, quantity=1)
        # Исчерпать бесплатную квоту заранее, чтобы конкурировать за кредит.
        await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="free", day=day,
            free_limit=1)

        async def attempt(index: int):
            return await image_credits.reserve_credit(
                db, chat_id=CHAT, user_id=USER, idem_key=f"race-{index}",
                day=day, free_limit=1)

        results = await asyncio.gather(*(attempt(i) for i in range(6)))
        reserved = [r for r in results if r["action"] == "reserve"]
        denied = [r for r in results if r["action"] == "deny"]
        assert len(reserved) == 1
        assert len(denied) == 5
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert balance["paid_available"] == 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_commit_charges_once_and_release_restores(tmp_path):
    db = await _db(tmp_path)
    try:
        day = date(2026, 12, 3)
        await image_credits.grant_pack(
            db, order_id="o-1", chat_id=CHAT, user_id=USER, quantity=2)
        await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="free", day=day,
            free_limit=1)
        reservation = await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="paid-1", day=day,
            free_limit=1)
        assert reservation["source"] == image_credits.SOURCE_PAID
        before = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert before["paid_available"] == 1
        assert await image_credits.commit_credit(
            db, reservation["reservation_id"]) is True
        assert await image_credits.commit_credit(
            db, reservation["reservation_id"]) is True   # повтор — no-op
        after = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert after["paid_available"] == 1

        second = await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="paid-2", day=day,
            free_limit=1)
        assert await image_credits.release_credit(
            db, second["reservation_id"]) is True
        assert await image_credits.release_credit(
            db, second["reservation_id"]) is False      # повтор — no-op
        restored = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert restored["paid_available"] == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_restart_preserves_balance(tmp_path):
    db = await _db(tmp_path)
    await image_credits.grant_pack(
        db, order_id="o-1", chat_id=CHAT, user_id=USER, quantity=3)
    await db.close()
    reopened = DatabaseService(str(tmp_path / "credits.db"))
    await reopened.initialize()
    try:
        balance = await image_credits.balance(
            reopened, chat_id=CHAT, user_id=USER, day=date(2026, 12, 3))
        assert balance["paid_available"] == 3
    finally:
        await reopened.close()


# ---------------------------------------------------------------------------
# generation path: reserve before call, commit on delivery, release on failure
# ---------------------------------------------------------------------------

class _FakeBot:
    id = 999


def _production_stack(tmp_path, monkeypatch, *, send_ok=True,
                      generate_ok=True):
    calls = {"generate": 0, "send": 0}

    async def fake_generate(prompt, *, chat_id=None, correlation_id=None,
                            timeout=None, consume_budget=True, retry=True):
        calls["generate"] += 1
        if not generate_ok:
            return image_generation.GenerationResult(
                ok=False, reason="provider_unavailable")
        return image_generation.GenerationResult(
            ok=True, content=b"\x89PNG\r\n\x1a\n" + b"0" * 32,
            filename="x.png")

    async def fake_send(bot, chat_id, photo, reply_to_message_id=None):
        calls["send"] += 1
        if not send_ok:
            raise RuntimeError("send failed")
        return 100 + calls["send"]

    async def no_freq(chat_id, user_id):
        return image_generation.ImageFreqDecision(
            applied=False, allowed=True, limits=None, remaining_seconds=0)

    async def reserve_mode(chat_id):
        return "reserve", "ok"

    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(image_generation, "generate", fake_generate)
    monkeypatch.setattr(image_generation, "image_freq_state", no_freq)
    monkeypatch.setattr(image_generation, "image_reserve_mode", reserve_mode)
    monkeypatch.setattr("services.telegram_send.send_photo_with_id", fake_send)
    return calls


@pytest.mark.asyncio
async def test_delivered_generation_charges_credit_once(tmp_path, monkeypatch):
    db = await _db(tmp_path)
    calls = _production_stack(tmp_path, monkeypatch)
    image_generation.set_entitlement_db(db)
    try:
        day = worker_budget.image_day(CHAT)
        await image_credits.grant_pack(
            db, order_id="o-1", chat_id=CHAT, user_id=USER, quantity=2)
        # Бесплатная квота уже израсходована → платный кредит.
        await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="free", day=day,
            free_limit=1)
        production = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "кот", user_id=USER, db=db,
            correlation_id="req-1", source="tool")
        assert production.deliverable is True
        result = await image_generation.deliver_artifact(
            _FakeBot(), production, db=db)
        assert result.ok is True
        assert calls["generate"] == 1 and calls["send"] == 1
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert balance["paid_available"] == 1
        # Повторная доставка того же production не списывает второй кредит.
        await image_generation.deliver_artifact(_FakeBot(), production, db=db)
        again = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert again["paid_available"] == 1
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


@pytest.mark.asyncio
async def test_failed_generation_releases_reservation(tmp_path, monkeypatch):
    db = await _db(tmp_path)
    _production_stack(tmp_path, monkeypatch, generate_ok=False)
    image_generation.set_entitlement_db(db)
    try:
        day = worker_budget.image_day(CHAT)
        await image_credits.grant_pack(
            db, order_id="o-1", chat_id=CHAT, user_id=USER, quantity=2)
        await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="free", day=day,
            free_limit=1)
        production = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "кот", user_id=USER, db=db,
            correlation_id="req-2", source="tool")
        assert production.deliverable is False
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert balance["paid_available"] == 2
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


@pytest.mark.asyncio
async def test_failed_delivery_releases_reservation(tmp_path, monkeypatch):
    db = await _db(tmp_path)
    _production_stack(tmp_path, monkeypatch, send_ok=False)
    image_generation.set_entitlement_db(db)
    try:
        day = worker_budget.image_day(CHAT)
        await image_credits.grant_pack(
            db, order_id="o-1", chat_id=CHAT, user_id=USER, quantity=2)
        await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="free", day=day,
            free_limit=1)
        production = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "кот", user_id=USER, db=db,
            correlation_id="req-3", source="tool")
        result = await image_generation.deliver_artifact(
            _FakeBot(), production, db=db)
        assert result.ok is False
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert balance["paid_available"] == 2
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


# ---------------------------------------------------------------------------
# shop effect: package grant (zero/admin/stars), replay, pack size snapshot
# ---------------------------------------------------------------------------

def _quote(*, pack_size=3, source=AuthorizationSource.ZERO_PRICE,
           actual=0, list_price=0) -> Quote:
    return Quote(
        quote_id="q1", revision=1, product_key=ProductKey.IMAGE_GENERATION,
        scope=ProductScope.CHAT, chat_id=CHAT, origin_chat_id=CHAT,
        duration_seconds=0, directives=(Directive.IMAGE_GENERATE,),
        list_price_xtr=list_price, actual_price_xtr=actual,
        currency="XTR", authorization_source=source, pricing_revision="rev",
        nonce="nonce", terms={"pack_size": pack_size}, frozen_at=NOW)


def _order(*, quote: Quote, status=OrderStatus.EXECUTING,
           payment=None) -> Order:
    return Order(
        order_id="order-1", product_key=ProductKey.IMAGE_GENERATION,
        buyer_user_id=USER, chat_id=CHAT, origin_chat_id=CHAT,
        status=status, quote=quote, draft_revision=1, created_at=NOW,
        updated_at=NOW, version=1,
        financial_state=FinancialState.ZERO_PRICE, payment=payment)


@pytest.mark.asyncio
async def test_pack_effect_grants_credits_without_provider_call(tmp_path):
    db = await _db(tmp_path)
    try:
        handler = build_image_generation_handler(bot=_FakeBot(), db=db)
        order = _order(quote=_quote(pack_size=5))
        ref = await handler(order, grant_id="g", job_id="j", action_key="a")
        assert ref.startswith("image-credits:")
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=date(2026, 12, 3))
        assert balance["paid_available"] == 5
        # Replay returns the same durable grant without a second lot.
        ref2 = await handler(order, grant_id="g", job_id="j", action_key="a")
        assert ref2 == ref
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=date(2026, 12, 3))
        assert balance["paid_available"] == 5
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_pack_effect_refuses_unpaid_stars_order(tmp_path):
    from services.shop_execution import ShopEffectFailed

    db = await _db(tmp_path)
    try:
        handler = build_image_generation_handler(bot=_FakeBot(), db=db)
        order = _order(quote=_quote(source=AuthorizationSource.STARS,
                                    actual=25, list_price=25), payment=None)
        with pytest.raises(ShopEffectFailed):
            await handler(order, grant_id="g", job_id="j", action_key="a")
    finally:
        await db.close()


# ---------------------------------------------------------------------------
# configurable package params + service surface
# ---------------------------------------------------------------------------

def test_pack_size_and_price_are_configurable():
    catalog = ShopCatalog(settings=MappingSettings({
        image_credits.PACK_SIZE_KEY: 5,
        image_credits.PACK_PRICE_KEY: 40,
    }))
    effective = catalog.effective(ProductKey.IMAGE_GENERATION)
    assert effective.pack_size == 5
    assert effective.price_xtr == 40
    assert effective.price_state is PriceState.CONFIGURED


def test_zero_price_package_is_explicit_free():
    catalog = ShopCatalog(settings=MappingSettings({
        image_credits.PACK_PRICE_KEY: 0,
    }))
    effective = catalog.effective(ProductKey.IMAGE_GENERATION)
    assert effective.price_xtr == 0
    quote = catalog.build_quote(
        ProductKey.IMAGE_GENERATION,
        OfferContext(chat_id=CHAT, executor_available=True),
        buyer_user_id=USER)
    assert quote.authorization_source is AuthorizationSource.ZERO_PRICE
    assert quote.actual_price_xtr == 0


def test_positive_price_package_uses_stars_authorization():
    catalog = ShopCatalog(settings=MappingSettings({
        image_credits.PACK_PRICE_KEY: 40,
    }))
    quote = catalog.build_quote(
        ProductKey.IMAGE_GENERATION,
        OfferContext(chat_id=CHAT, executor_available=True),
        buyer_user_id=USER)
    assert quote.authorization_source is AuthorizationSource.STARS
    assert quote.list_price_xtr == 40
    assert quote.actual_price_xtr == 40


def test_invalid_pack_price_is_not_zero():
    catalog = ShopCatalog(settings=MappingSettings({
        image_credits.PACK_PRICE_KEY: "not-a-number",
    }))
    effective = catalog.effective(ProductKey.IMAGE_GENERATION)
    assert effective.price_state is PriceState.INVALID
    assert effective.price_xtr is None


def test_image_billing_keys_are_registered():
    from services.param_catalog import REGISTRY
    keys = {spec.pg_key for spec in REGISTRY.values()}
    for expected in (
            image_credits.PACK_SIZE_KEY,
            image_credits.PACK_PRICE_KEY,
            image_credits.FREE_DAILY_KEY,
            image_credits.STARS_ENABLED_KEY,
            image_credits.RESUME_KEY):
        assert expected in keys
    assert worker_budget.journal_consumption_type(
        "user_image_per_user:tool") == worker_budget.CONSUMPTION_USER_PER_USER


@pytest.mark.asyncio
async def test_service_image_credits_summary_surface(tmp_path):
    from services.shop_service import ShopPaymentService
    from tests.test_shop_web import _FakeBot, _FakeQueue, _FakeGrants

    db = await _db(tmp_path)
    image_generation.set_entitlement_db(db)
    try:
        catalog = ShopCatalog(settings=MappingSettings({
            image_credits.PACK_SIZE_KEY: 4,
            image_credits.PACK_PRICE_KEY: 12,
        }))
        store = InMemoryOrderStore()
        service = ShopPaymentService(
            order_service=OrderService(store, catalog), catalog=catalog,
            ledger=store, bot=_FakeBot(), execution_queue=_FakeQueue(),
            grant_port=_FakeGrants(), secret=b"0" * 16)
        summary = await service.image_credits_summary(
            user_id=USER, chat_id=CHAT)
        assert summary["available"] is True
        assert summary["pack_size"] == 4
        assert summary["price_xtr"] == 12
        assert summary["price_label"] == "12 ⭐"
        assert summary["free_remaining"] == 1
        assert summary["paid_available"] == 0
        assert summary["free_unlimited"] is False
        assert summary["can_purchase"] is True
        missing = await service.image_credits_summary(
            user_id=USER, chat_id=None)
        assert missing["available"] is False
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


# ---------------------------------------------------------------------------
# SHOP-PRICE-FREE-SEMANTICS-01: NULL price free order through real executor
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_null_price_free_order_runs_real_executor_without_secret(tmp_path):
    from tests.test_shop_image_effect import (
        FakeAccess, FakeBot, FakeGrants, FakeSlot, FakeVote,
    )

    db = await _db(tmp_path)
    store = SQLiteShopStore(str(tmp_path / "credits.db"))
    catalog = ShopCatalog(settings=MappingSettings({}))   # no price at all
    effective = catalog.effective(ProductKey.IMAGE_GENERATION)
    assert effective.price_state is PriceState.CONFIGURED
    assert effective.price_xtr == 0
    orders = OrderService(store, catalog)
    effects = ShopEffectRegistry()
    bot = FakeBot()
    effects.register(ProductKey.IMAGE_GENERATION,
                     build_image_generation_handler(bot=bot, db=db))
    provider = ShopContextProvider(
        catalog=catalog, access_port=FakeAccess(), slot_port=FakeSlot(),
        vote_port=FakeVote(), effects=effects)
    grants = FakeGrants()
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=store, bot=bot,
        execution_queue=TaskJobExecutionQueue(db, grants),
        grant_port=grants, secret=None, context_provider=provider,
        now_fn=lambda: NOW)
    try:
        result = await service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=USER, chat_id=CHAT)
        assert result.invoice is None
        order = result.order
        assert order.status is OrderStatus.AUTHORIZED_UNPAID
        assert order.quote.authorization_source is AuthorizationSource.ZERO_PRICE
        assert order.quote.actual_price_xtr == 0
        # No fake revenue/ledger entry for a free order.
        assert store.entries_for_order(order.order_id) == []
        job_id = order.execution_ref
        assert job_id

        worker = ShopOrderExecuteWorker(
            store=store, orders=orders, grants=grants, effects=effects,
            db=db, poll_seconds=0.01, batch=1, timeout_seconds=5,
            stale_seconds=1, now_fn=lambda: NOW)
        await worker.tick()
        delivered = store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER,
            day=worker_budget.image_day(CHAT))
        assert balance["paid_available"] == 3
        assert store.outbox_entries() == []
        # Replay: a second worker tick / restart does not grant twice.
        await worker.tick()
        again = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER,
            day=worker_budget.image_day(CHAT))
        assert again["paid_available"] == 3
    finally:
        store.close()
        await db.close()


@pytest.mark.asyncio
async def test_quota_exhaustion_offer_purchase_and_resume(tmp_path, monkeypatch):
    from services import capability_registry as caps
    from services.image_generation import image_denial_details
    from tests.test_shop_image_effect import (
        FakeAccess, FakeBot, FakeGrants, FakeSlot, FakeVote,
    )

    # B1: quota exhaustion is a clear non-error state with a purchase offer,
    # not "unknown".
    class _Denied:
        reason = "quota_exhausted"
        retry_after_seconds = None

    assert caps.failure_code_for_reason("quota_exhausted") == "quota_exhausted"
    text, block, _source = caps.failure_message_for_reason("quota_exhausted")
    assert block == "message.image_failure.quota_exhausted"
    assert text and "неизвест" not in text.lower()
    note = await image_denial_details(
        _Denied(), CHAT, daily_already_shown=True)
    assert "/shop buy image_generation" in note

    db = await _db(tmp_path)
    calls = _production_stack(tmp_path, monkeypatch)
    store = SQLiteShopStore(str(tmp_path / "credits.db"))
    catalog = ShopCatalog(settings=MappingSettings({}))
    orders = OrderService(store, catalog)
    effects = ShopEffectRegistry()
    bot = FakeBot()
    effects.register(ProductKey.IMAGE_GENERATION,
                     build_image_generation_handler(bot=bot, db=db))
    provider = ShopContextProvider(
        catalog=catalog, access_port=FakeAccess(), slot_port=FakeSlot(),
        vote_port=FakeVote(), effects=effects)
    grants = FakeGrants()
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=store, bot=bot,
        execution_queue=TaskJobExecutionQueue(db, grants),
        grant_port=grants, secret=None, context_provider=provider,
        now_fn=lambda: NOW)
    image_generation.set_entitlement_db(db)
    try:
        day = worker_budget.image_day(CHAT)
        # Free personal quota is already spent → the next request must offer.
        await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="blocked-free",
            day=day, free_limit=1)
        result = await service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=USER, chat_id=CHAT,
            target={"prompt": "нарисуй кота после покупки"})
        assert result.invoice is None
        order = result.order
        assert order.quote.authorization_source is AuthorizationSource.ZERO_PRICE
        assert order.quote.terms["pack_size"] == 3
        assert order.quote.terms["resume_prompt"] == "нарисуй кота после покупки"
        worker = ShopOrderExecuteWorker(
            store=store, orders=orders, grants=grants, effects=effects,
            db=db, poll_seconds=0.01, batch=1, timeout_seconds=5,
            stale_seconds=1, now_fn=lambda: NOW)
        await worker.tick()
        delivered = store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        # Grant 3 then resume consumes exactly one paid credit.
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert balance["paid_available"] == 2
        assert calls["generate"] == 1 and calls["send"] == 1
    finally:
        image_generation.set_entitlement_db(None)
        store.close()
        await db.close()


@pytest.mark.asyncio
async def test_stale_reserved_is_reconciled_without_double_charge(tmp_path):
    db = await _db(tmp_path)
    try:
        day = date(2026, 12, 3)
        await image_credits.grant_pack(
            db, order_id="o-1", chat_id=CHAT, user_id=USER, quantity=2)
        reservation = await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="stale",
            day=day, free_limit=0)
        assert reservation["source"] == image_credits.SOURCE_FREE_UNLIMITED
        paid = await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="stale-paid",
            day=day, free_limit=1)
        # Free limit 1 with no usage → this is free, so force a paid one by
        # exhausting the day first.
        if paid["source"] != image_credits.SOURCE_PAID:
            await image_credits.reserve_credit(
                db, chat_id=CHAT, user_id=USER, idem_key="fill-free",
                day=day, free_limit=1)
            paid = await image_credits.reserve_credit(
                db, chat_id=CHAT, user_id=USER, idem_key="stale-paid-2",
                day=day, free_limit=1)
        assert paid["source"] == image_credits.SOURCE_PAID
        released = await image_credits.reconcile_stale_reservations(
            db, older_than_seconds=1,
            now=NOW.replace(year=2027))
        assert released >= 1
        assert await image_credits.commit_credit(
            db, paid["reservation_id"]) is False
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert balance["paid_available"] == 2
        assert await image_credits.reconcile_stale_reservations(
            db, older_than_seconds=1, now=NOW.replace(year=2027)) == 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_refund_revoke_freezes_available_and_inflight(tmp_path):
    db = await _db(tmp_path)
    try:
        day = date(2026, 12, 3)
        await image_credits.grant_pack(
            db, order_id="refund-order", chat_id=CHAT, user_id=USER,
            quantity=3)
        reserved = await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="inflight",
            day=day, free_limit=1)
        # consume free first, then reserve a paid unit
        if reserved["source"] != image_credits.SOURCE_PAID:
            paid = await image_credits.reserve_credit(
                db, chat_id=CHAT, user_id=USER, idem_key="inflight-paid",
                day=day, free_limit=1)
        else:
            paid = reserved
        assert paid["source"] == image_credits.SOURCE_PAID
        store = SQLiteShopStore(str(tmp_path / "credits.db"))
        try:
            frozen = image_credits.revoke_order_credits_sync(
                store._conn, "refund-order", reason="test")
            assert frozen == 3                    # all not-consumed units
            balance = await image_credits.balance(
                db, chat_id=CHAT, user_id=USER, day=day)
            assert balance["paid_available"] == 0
            await image_credits.release_credit(
                db, paid["reservation_id"])
            after_release = await image_credits.balance(
                db, chat_id=CHAT, user_id=USER, day=day)
            assert after_release["paid_available"] == 0
        finally:
            store.close()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_cover_generation_does_not_touch_personal_credits(
        tmp_path, monkeypatch):
    calls = {"generate": 0}

    async def fake_generate(prompt, *, chat_id=None, correlation_id=None,
                            timeout=None, consume_budget=True, retry=True):
        calls["generate"] += 1
        return image_generation.GenerationResult(
            ok=True, content=b"\x89PNG\r\n\x1a\n" + b"0" * 16,
            filename="cover.png")

    async def boom(*args, **kwargs):
        raise AssertionError("cover path touched personal credits")

    async def cover_none(chat_id, *, stage, correlation_id):
        return "none", "", "ok"

    monkeypatch.setattr(image_generation, "generate", fake_generate)
    monkeypatch.setattr(image_generation, "_cover_charge", cover_none)
    monkeypatch.setattr("services.image_credits.reserve_credit", boom)
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    path, reason = await image_generation.generate_image_verbose(
        "обложка", chat_id=CHAT,
        consumption_type=image_generation.CONSUMPTION_COVER)
    assert path and reason == "ok"
    assert calls["generate"] == 1


@pytest.mark.asyncio
async def test_long_payload_survives_start_purchase(tmp_path):
    from tests.test_shop_image_effect import (
        FakeAccess, FakeBot, FakeGrants, FakeSlot, FakeVote,
    )
    db = await _db(tmp_path)
    store = SQLiteShopStore(str(tmp_path / "credits.db"))
    catalog = ShopCatalog(settings=MappingSettings({}))
    orders = OrderService(store, catalog)
    effects = ShopEffectRegistry()
    effects.register(ProductKey.TASK, lambda *args, **kwargs: None)
    provider = ShopContextProvider(
        catalog=catalog, access_port=FakeAccess(admin=True),
        slot_port=FakeSlot(), vote_port=FakeVote(), effects=effects)
    grants = FakeGrants(admin=True)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=store,
        bot=FakeBot(), execution_queue=TaskJobExecutionQueue(db, grants),
        grant_port=grants, secret=None, context_provider=provider,
        now_fn=lambda: NOW)
    long_text = "поручение " * 200
    assert len(long_text) > 1700
    try:
        result = await service.start_purchase(
            ProductKey.TASK, user_id=USER, chat_id=CHAT,
            target={"text": long_text})
        assert result.order.quote.terms["payload"]["text"] == long_text
        assert result.order.status is OrderStatus.AUTHORIZED_UNPAID
    finally:
        store.close()
        await db.close()


@pytest.mark.asyncio
async def test_worker_maintenance_releases_stale_credit_reservations(tmp_path):
    from tests.test_shop_image_effect import FakeGrants

    db = await _db(tmp_path)
    store = SQLiteShopStore(str(tmp_path / "credits.db"))
    catalog = ShopCatalog(settings=MappingSettings({}))
    orders = OrderService(store, catalog)
    try:
        day = worker_budget.image_day(CHAT)
        reserved = await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="stale-maintenance",
            day=day, free_limit=1)
        assert reserved["action"] == "reserve"
        old = (datetime.now(timezone.utc) - __import__("datetime").timedelta(
            hours=2)).isoformat()
        await db.db.execute(
            f"UPDATE {image_credits.RESERVATIONS_TABLE} SET created_at=? "
            "WHERE reservation_id=?",
            (old, reserved["reservation_id"]))
        await db.db.commit()
        worker = ShopOrderExecuteWorker(
            store=store, orders=orders, grants=FakeGrants(),
            effects=ShopEffectRegistry(), db=db, poll_seconds=0.01,
            batch=1, timeout_seconds=2, stale_seconds=1, now_fn=lambda: NOW)
        outcome = await worker.maintain()
        assert outcome["credits_released"] == 1
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert balance["free_remaining"] == 1
    finally:
        store.close()
        await db.close()


def test_existing_nonzero_prices_are_unchanged():
    # Saved owner values are preserved exactly; they are not factory defaults.
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 21600, "price_xtr": 25, "label": "6 часов"},
            {"duration_seconds": 86400, "price_xtr": 50, "label": "24 часа"},
            {"duration_seconds": 604800, "price_xtr": 150, "label": "7 дней"},
        ],
        "shop.products.avatar.tiers": [
            {"duration_seconds": 3600, "price_xtr": 5, "label": "1 час"},
            {"duration_seconds": 86400, "price_xtr": 15, "label": "24 часа"},
        ],
    }))
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 3600) == 10
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 6 * 3600) == 25
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 24 * 3600) == 50
    assert catalog.price_for_duration(ProductKey.PERSONALITY, 7 * 86400) == 150
    assert catalog.price_for_duration(ProductKey.AVATAR, 3600) == 5
    assert catalog.price_for_duration(ProductKey.AVATAR, 24 * 3600) == 15


def test_availability_is_independent_from_price():
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.task.enabled": False,
    }))
    offer = catalog.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, executor_available=True))
    assert offer.price_xtr == 0
    assert offer.can_purchase is False
    assert UnavailableReason.PRODUCT_DISABLED in offer.reasons


def test_invalid_price_is_explicit_error_not_free():
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.task.price_xtr": "garbage",
    }))
    offer = catalog.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, executor_available=True))
    assert offer.price_state is PriceState.INVALID
    assert offer.can_purchase is False
    assert UnavailableReason.INVALID_PRICE in offer.reasons


@pytest.mark.parametrize("product", [
    ProductKey.PERSONALITY, ProductKey.TASK, ProductKey.AVATAR,
])
def test_quote_preserves_typed_payload_for_all_payload_products(product):
    catalog = ShopCatalog(settings=MappingSettings({}))
    long_text = "подробное описание " * 400
    target = {
        "text": long_text,
        "file_id": "file-123",
        "asset_id": "asset-456",
        "media_ref": "telegram:file-123",
        "mime_type": "image/png",
        "reply_to_message_id": 55,
    }
    offer = catalog.evaluate(
        product, OfferContext(chat_id=CHAT, executor_available=True,
                              target=target))
    assert offer.can_purchase is True
    quote = catalog.build_quote(
        product, OfferContext(chat_id=CHAT, executor_available=True,
                              target=target),
        buyer_user_id=USER)
    assert quote.terms["payload"]["text"] == long_text   # no truncation
    assert quote.terms["payload"]["file_id"] == "file-123"
    assert quote.terms["payload"]["asset_id"] == "asset-456"
    assert quote.terms["payload"]["media_ref"] == "telegram:file-123"
    assert quote.terms["payload"]["mime_type"] == "image/png"
    assert quote.terms["payload"]["reply_to_message_id"] == 55


def test_invalid_payload_is_explicitly_unavailable():
    catalog = ShopCatalog(settings=MappingSettings({}))
    bad = OfferContext(chat_id=CHAT, executor_available=True,
                       target={"text": 123})
    offer = catalog.evaluate(ProductKey.TASK, bad)
    assert offer.can_purchase is False
    assert UnavailableReason.TARGET_UNAVAILABLE in offer.reasons
    with pytest.raises(OfferUnavailable):
        catalog.build_quote(ProductKey.TASK, bad, buyer_user_id=USER)


def test_payload_chat_mismatch_is_rejected():
    from services.shop_catalog import normalize_product_payload
    assert normalize_product_payload(
        {"text": "x", "chat_id": CHAT + 1}, chat_id=CHAT) is None
    assert normalize_product_payload(
        {"text": "x", "chat_id": CHAT}, chat_id=CHAT)["text"] == "x"


@pytest.mark.asyncio
async def test_long_payload_survives_context_for_order():
    from tests.test_shop_image_effect import (
        FakeAccess, FakeSlot, FakeVote,
    )
    catalog = ShopCatalog(settings=MappingSettings({}))
    long_text = "очень длинное описание " * 90
    assert len(long_text) > 1700
    quote = catalog.build_quote(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, executor_available=True,
                     target={"text": long_text}),
        buyer_user_id=USER)
    order = Order(
        order_id="payload-order", product_key=ProductKey.TASK,
        buyer_user_id=USER, chat_id=CHAT, origin_chat_id=CHAT,
        status=OrderStatus.AUTHORIZED_UNPAID, quote=quote,
        draft_revision=1, created_at=NOW, updated_at=NOW, version=1,
        financial_state=FinancialState.ZERO_PRICE)
    provider = ShopContextProvider(
        catalog=catalog, access_port=FakeAccess(), slot_port=FakeSlot(),
        vote_port=FakeVote(), effects=ShopEffectRegistry())
    context = await provider.context_for_order(order)
    assert context.target["text"] == long_text
    assert len(context.target["text"]) == len(long_text)
