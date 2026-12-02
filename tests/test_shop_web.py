"""EPIC-LIVING-PERSONALITY v0.6 §3 — контракт веб-витрины магазина.

Тесты поведенческие: реальный FastAPI app + реальный ``OrderService``/
``ShopPaymentService`` на in-memory store/ledger. Подменены только Telegram
bot/queue/grants и источник доступности (это внешние системы); каталог,
цены, quote, invoice payload и статусы — настоящие.

Проверяется:
  * missing price ≠ 0 и отдельное состояние «не настроено»;
  * Stars-инвойс создаётся существующим create_invoice, сумма/тариф серверные;
  * target-товар без цели не продаётся, с целью — продаётся;
  * без context_provider платный путь закрыт и объясняет причину;
  * список/деталь заказа не отдают чужую сумму; не-покупатель получает 404;
  * статусы paid / authorized_unpaid / refund_pending / refund_confirmed /
    attention отображаются из реального состояния заказа;
  * admin-срез только global admin; «как обычный пользователь» не включает
    bypass, admin-запуск не двигает Stars.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import types
import urllib.parse
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from handlers import shop as handlers_shop
from services.permissions import Permissions
from services.shop_catalog import MappingSettings, OfferContext, ShopCatalog, ViewerContext
from services.shop_orders import (
    InMemoryOrderStore,
    OrderService,
    OrderStatus,
    RefundRecord,
)
from services.shop_service import ShopPaymentService
from services.stars_payments import InMemoryPaymentLedger, encode_invoice_payload
from web.api import deps as deps_mod
from web.app import create_app

TEST_TOKEN = "123456:TEST_TOKEN_FOR_SHOP_WEB"
ADMIN_ID = 5885953495
USER_ID = 999999999
OTHER_ID = 777777777
CHAT_ID = -1005778012842

SECRET = "x" * 32


def make_init_data(user_id: int) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHkFg",
        "user": json.dumps({"id": user_id, "first_name": "U",
                            "username": "u"}, separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TEST_TOKEN.encode(), hashlib.sha256).digest()
    calc_hash = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + f"&hash={calc_hash}"


def headers(user_id: int, chat_id: int | None = CHAT_ID) -> dict:
    out = {"X-Telegram-Init-Data": make_init_data(user_id)}
    if chat_id is not None:
        out["X-Chat-Id"] = str(chat_id)
    return out


class _Cache:
    """Минимальный ConfigCache-совместимый RBAC-источник для теста."""

    is_initialized = True
    pg_available = False

    def __init__(self) -> None:
        self._admins = {ADMIN_ID: "admin"}
        self._roles = {
            "admin": Permissions(wildcard=True),
            "user": Permissions(),
        }
        self.written: list = []
        self.values: dict = {}

    def get(self, key, default=None):
        return self.values.get(key, default)

    async def set_many(self, items) -> None:
        self.written.extend(list(items))

    def get_role(self, telegram_id: int):
        return self._admins.get(int(telegram_id), "user")

    def get_permissions(self, role_name: str):
        return self._roles.get(role_name, Permissions())

    def get_permissions_by_telegram_id(self, telegram_id: int):
        return self._roles.get(self.get_role(telegram_id), Permissions())

    def roles(self):
        return {
            "admin": {"role_type": "global_admin"},
            "user": {"role_type": "user"},
        }


class _FakeBot:
    def __init__(self) -> None:
        self.invoices = []

    async def create_invoice_link(self, **kwargs):
        self.invoices.append(kwargs)
        return "https://t.me/$test-invoice"

    async def send_invoice(self, **kwargs):
        self.invoices.append(kwargs)
        return None

    async def answer_pre_checkout_query(self, *args, **kwargs):
        return True


class _FakeQueue:
    def __init__(self) -> None:
        self.jobs = []

    async def enqueue(self, order, grant_id):
        self.jobs.append((order.order_id, grant_id))
        return "job-1"


class _FakeGrants:
    available = True

    def __init__(self) -> None:
        self.issued = []

    async def issue_for_order(self, order):
        self.issued.append(order.order_id)
        return "grant-1"

    async def is_global_admin(self, user_id, chat_id=None):
        return int(user_id) == ADMIN_ID


def _catalog() -> ShopCatalog:
    values = {
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 21600, "price_xtr": 25, "label": "6 часов"},
            {"duration_seconds": 86400, "price_xtr": 50, "label": "24 часа"},
        ],
        "shop.products.avatar.tiers": [
            {"duration_seconds": 3600, "price_xtr": 5, "label": "1 час"},
            {"duration_seconds": 86400, "price_xtr": 15, "label": "24 часа"},
        ],
        "shop.products.moderation.price_xtr": 3,
        "shop.products.personality_vote.price_xtr": 4,
        # task намеренно без цены: missing ≠ 0.
    }
    return ShopCatalog(settings=MappingSettings(values))


def _provider(order):
    return OfferContext(
        chat_id=order.chat_id,
        viewer=ViewerContext(user_id=int(order.buyer_user_id)),
        slot_available=True,
        target_available=True,
        executor_available=True,
        vote_available=True,
    )


def _image_catalog(*, price: int = 10, enabled: bool = True) -> ShopCatalog:
    values = {
        "shop.products.personality.price_xtr": 100,
        "shop.products.image_generation.price_xtr": price,
        "shop.products.image_generation.enabled": enabled,
    }
    return ShopCatalog(settings=MappingSettings(values))


class _Harness:
    def __init__(self, *, with_provider: bool = True,
                 with_secret: bool = True, provider=None,
                 catalog: ShopCatalog | None = None) -> None:
        self.catalog = catalog or _catalog()
        self.store = InMemoryOrderStore()
        self.orders = OrderService(self.store, self.catalog)
        self.ledger = InMemoryPaymentLedger()
        self.bot = _FakeBot()
        self.queue = _FakeQueue()
        self.grants = _FakeGrants()
        self.service = ShopPaymentService(
            order_service=self.orders,
            catalog=self.catalog,
            ledger=self.ledger,
            bot=self.bot,
            execution_queue=self.queue,
            grant_port=self.grants,
            secret=(SECRET if with_secret else None),
            context_provider=((provider or _provider) if with_provider else None),
        )

    def app(self, cache=None):
        return create_app(cache or _Cache())


@pytest.fixture
def harness(monkeypatch):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    h = _Harness()
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app()) as client:
        client.harness = h
        yield client


def _catalog_of(client) -> dict:
    resp = client.get("/api/shop/catalog", headers=headers(USER_ID))
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_catalog_missing_price_is_not_zero_and_checkout_is_closed_without_provider(
        monkeypatch):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    h = _Harness(with_provider=False)
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app()) as client:
        data = _catalog_of(client)
    assert data["currency"] == "XTR"
    assert data["checkout"]["state"] == "closed"
    assert data["checkout"]["reason"] == "context_provider_missing"
    products = {p["key"]: p for p in data["products"]}
    assert set(products) == {"personality", "task", "moderation",
                             "personality_vote", "avatar", "image_generation"}
    task = products["task"]
    assert task["price_state"] == "missing"
    assert task["price_xtr"] is None
    # Owner correction 2026-12-04: NULL/unset price means free, not blocked.
    assert task["price_label"] == "Бесплатно"
    assert task["price_semantics"] == "free_unset"
    assert task["availability"]["state"] == "available"
    assert task["availability"]["reasons"] == []
    # Image generation is also free when no price is configured.
    image = products["image_generation"]
    assert image["price_state"] == "missing"
    assert image["price_xtr"] is None
    assert image["price_semantics"] == "free_unset"
    assert image["availability"]["state"] == "available"
    assert image["availability"]["reasons"] == []
    # F2: витрина обязана знать, что товару нужен prompt (target), иначе
    # checkout корректно упирается в TARGET_UNAVAILABLE без поля ввода.
    assert image["requires_target"] is True
    assert image["requires_prompt"] is True
    personality = products["personality"]
    assert personality["price_state"] == "configured"
    assert [t["price_xtr"] for t in personality["tiers"]] == [10, 25, 50]
    assert personality["availability"]["state"] == "available"
    assert personality["availability"]["runtime_checked"] is False


def test_catalog_with_provider_opens_checkout_and_keeps_server_prices(harness):
    data = _catalog_of(harness)
    assert data["checkout"]["state"] == "open"
    assert data["checkout"]["paid"] is True
    products = {p["key"]: p for p in data["products"]}
    assert products["personality"]["price_label"] == "Выберите тариф"
    assert products["avatar"]["default_tier_duration"] == 86400


def test_paid_checkout_creates_existing_invoice_and_reports_awaiting_payment(harness):
    resp = harness.post("/api/shop/checkout",
                        headers=headers(USER_ID),
                        json={"product_key": "personality",
                              "duration_seconds": 21600})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "invoice_created", body
    assert body["amount_xtr"] == 25
    assert body["currency"] == "XTR"
    assert body["invoice_link"] == "https://t.me/$test-invoice"
    assert body["tier_label"] == "6 часов"
    order_id = body["order_id"]
    assert harness.harness.service.orders.store.get(order_id) is not None
    # цена в счёте — серверная, не клиентская
    assert harness.harness.bot.invoices[-1]["prices"][0].amount == 25

    orders = harness.get("/api/shop/orders", headers=headers(USER_ID)).json()
    assert len(orders["orders"]) == 1
    order = orders["orders"][0]
    assert order["order_id"] == order_id
    assert order["display_status"] == "awaiting_payment"
    assert order["amount_xtr"] == 25
    assert order["currency"] == "XTR"
    assert "/paysupport " in order["support"]["command"]


def test_missing_price_product_is_free_and_creates_free_order(harness):
    """NULL/unset price = free: real execution path, no invoice, no Stars."""
    before = len(harness.harness.service.orders.store.list_by_user(USER_ID))
    resp = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                        json={"product_key": "task"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "authorized_unpaid", body
    assert body["amount_xtr"] is None
    assert body["authorization_source"] == "zero_price"
    assert "Бесплатный запуск" in body["message"]
    assert harness.harness.bot.invoices == [], "free checkout must not invoice"
    after = harness.harness.service.orders.store.list_by_user(USER_ID)
    assert len(after) == before + 1
    order = after[-1]
    assert order.quote.authorization_source.value == "zero_price"
    assert order.quote.actual_price_xtr == 0


def test_target_scoped_product_requires_explicit_target(harness):
    resp = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                        json={"product_key": "moderation"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "target_required"

    resp = harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "moderation",
              "target": {"action": "mute", "target_user_id": 42}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "invoice_created", body
    assert body["amount_xtr"] == 3
    order = harness.harness.service.orders.store.get(body["order_id"])
    params = order.quote.terms["params"]
    assert params["action"] == "mute"
    assert params["target_user_id"] == 42
    assert params["chat_id"] == CHAT_ID


def test_provider_target_unavailable_blocks_sale_before_payment(monkeypatch):
    def unavailable(order):
        return OfferContext(
            chat_id=order.chat_id,
            viewer=ViewerContext(user_id=int(order.buyer_user_id)),
            slot_available=True, target_available=False,
            executor_available=True, vote_available=True)

    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    h = _Harness(provider=unavailable)
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app()) as client:
        resp = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "moderation",
                  "target": {"action": "mute", "target_user_id": 42}})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "offer_unavailable"
    assert "target_unavailable" in body.get("reasons", [])
    assert h.bot.invoices == []
    # неудачный provider/quote не оставляет мусорный draft: заказ отменён
    orders = h.store.list_by_user(USER_ID)
    assert orders, 'draft был создан до проверки provider'
    assert all(o.status is OrderStatus.CANCELLED for o in orders), [
        (o.order_id, o.status) for o in orders]


def test_checkout_without_provider_is_closed_and_never_invoices(monkeypatch):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    h = _Harness(with_provider=False)
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app()) as client:
        resp = client.post("/api/shop/checkout", headers=headers(USER_ID),
                           json={"product_key": "personality",
                                 "duration_seconds": 3600})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "closed"
    assert body["reason"] == "context_provider_missing"
    assert "Stars не списывались" in body["message"]
    assert h.bot.invoices == []
    assert h.store.list_by_user(USER_ID) == []


def test_orders_are_private_to_buyer_and_amount_hidden_from_others(harness):
    resp = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                        json={"product_key": "personality",
                              "duration_seconds": 3600})
    order_id = resp.json()["order_id"]
    own = harness.get("/api/shop/orders", headers=headers(USER_ID)).json()
    assert own["orders"][0]["amount_xtr"] == 10

    other_list = harness.get("/api/shop/orders",
                             headers=headers(OTHER_ID)).json()
    assert other_list["orders"] == []

    other_detail = harness.get(f"/api/shop/orders/{order_id}",
                               headers=headers(OTHER_ID))
    assert other_detail.status_code == 404
    assert "10" not in other_detail.text
    assert "Заказ не найден" in other_detail.text

    buyer_detail = harness.get(f"/api/shop/orders/{order_id}",
                               headers=headers(USER_ID))
    assert buyer_detail.status_code == 200
    assert buyer_detail.json()["order"]["amount_xtr"] == 10


def _pay(h: _Harness, order_id: str, charge: str) -> None:
    order = h.service.orders.store.get(order_id)
    payload = encode_invoice_payload(
        order_id=order_id, nonce=order.quote.nonce,
        amount_xtr=order.quote.actual_price_xtr, secret=SECRET)
    import asyncio

    result = asyncio.run(h.service.handle_successful_payment(
        payer_user_id=USER_ID, chat_id=CHAT_ID, currency="XTR",
        total_amount=order.quote.actual_price_xtr,
        invoice_payload=payload, charge_id=charge))
    assert result.outcome in ("credited", "replayed"), result


def test_paid_and_refund_statuses_come_from_real_order_state(harness):
    h = harness.harness
    resp = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                        json={"product_key": "personality",
                              "duration_seconds": 3600})
    order_id = resp.json()["order_id"]
    _pay(h, order_id, "charge-1")

    orders = harness.get("/api/shop/orders", headers=headers(USER_ID)).json()
    order = orders["orders"][0]
    assert order["display_status"] == "paid"
    assert order["status_label"] == "Оплачено"
    assert order["amount_xtr"] == 10

    now = datetime.now(timezone.utc)
    current = h.service.orders.store.get(order_id)
    pending = RefundRecord(refund_id="refund-1", amount_xtr=10,
                           reason_code="late", status="pending",
                           created_at=now)
    h.service.orders.record_refund_pending(
        order_id, pending, expected_version=current.version,
        idempotency_key="refund-1")
    order = harness.get("/api/shop/orders", headers=headers(USER_ID)).json()[
        "orders"][0]
    assert order["display_status"] == "refund_pending"
    assert order["refund"]["state"] == "pending"

    current = h.service.orders.store.get(order_id)
    confirmed = RefundRecord(refund_id="refund-2", amount_xtr=10,
                             reason_code="late", status="confirmed",
                             created_at=now, confirmed_at=now)
    h.service.orders.mark_refunded(
        order_id, confirmed, expected_version=current.version,
        idempotency_key="refund-2")
    order = harness.get("/api/shop/orders", headers=headers(USER_ID)).json()[
        "orders"][0]
    assert order["display_status"] == "refund_confirmed"
    assert order["status_label"] == "Возврат Stars подтверждён"
    assert order["refund"]["state"] == "confirmed"
    assert order["refund"]["amount_xtr"] == 10


def test_attention_status_is_explicit(harness):
    h = harness.harness
    resp = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                        json={"product_key": "avatar",
                              "duration_seconds": 3600})
    order_id = resp.json()["order_id"]
    _pay(h, order_id, "charge-attention")
    current = h.service.orders.store.get(order_id)
    attention = RefundRecord(
        refund_id="refund-att", amount_xtr=5, reason_code="unknown",
        status="attention", created_at=datetime.now(timezone.utc))
    h.service.orders.mark_refund_attention(
        order_id, attention, expected_version=current.version,
        idempotency_key="refund-att")
    order = harness.get("/api/shop/orders", headers=headers(USER_ID)).json()[
        "orders"][0]
    assert order["display_status"] == "attention"
    assert order["status_label"] == "Требует внимания поддержки"
    assert order["refund"]["state"] == "attention"


def test_admin_view_is_global_admin_only(harness):
    assert harness.get("/api/shop/admin",
                       headers=headers(USER_ID)).status_code == 403
    resp = harness.get("/api/shop/admin", headers=headers(ADMIN_ID))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["currency"] == "XTR"
    assert "Stars" in body["note"]
    assert "admin bypass" in body["note"]
    products = {p["key"]: p for p in body["products"]}
    assert products["task"]["price_state"] == "missing"
    assert products["personality"]["tiers"][1]["price_xtr"] == 25


def test_admin_purchase_as_normal_user_does_not_enable_bypass(harness):
    resp = harness.post(
        "/api/shop/checkout", headers=headers(ADMIN_ID),
        json={"product_key": "personality", "duration_seconds": 3600,
              "kind": "user"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "invoice_created", body
    assert body["amount_xtr"] == 10
    order = harness.harness.service.orders.store.get(body["order_id"])
    assert order.quote.authorization_source.value == "stars"


def test_admin_bypass_moves_no_stars(harness):
    # обычный пользователь не может запросить admin bypass
    assert harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "personality", "duration_seconds": 3600,
              "kind": "admin"}).status_code == 403

    resp = harness.post(
        "/api/shop/checkout", headers=headers(ADMIN_ID),
        json={"product_key": "personality", "duration_seconds": 3600,
              "kind": "admin"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "authorized_unpaid", body
    assert body["amount_xtr"] is None
    assert body["authorization_source"] == "admin_bypass"
    assert "Stars не списаны" in body["message"]
    assert harness.harness.bot.invoices == []

    orders = harness.get("/api/shop/orders", headers=headers(ADMIN_ID)).json()
    order = orders["orders"][0]
    assert order["display_status"] == "authorized_unpaid"
    assert order["amount_xtr"] is None
    assert order["is_free_authorization"] is True


def test_can_view_amount_is_derived_from_buyer_relationship(harness):
    resp = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                        json={"product_key": "personality",
                              "duration_seconds": 3600})
    order_id = resp.json()["order_id"]
    own = harness.get("/api/shop/orders", headers=headers(USER_ID)).json()
    order = own["orders"][0]
    assert order["viewer_is_buyer"] is True
    assert order["viewer_is_payer"] is False
    assert order["can_view_amount"] is True, order
    # Не-покупатель получает не объект с can_view_amount=false, а маску-404.
    other = harness.get(f"/api/shop/orders/{order_id}", headers=headers(OTHER_ID))
    assert other.status_code == 404


def test_orders_store_failure_is_honest_error_not_empty_success(
        harness, monkeypatch):
    h = harness.harness

    def boom(*args, **kwargs):
        raise RuntimeError("store down")

    # InMemoryOrderStore не имеет собственного __slots__: instance-подмена
    # воспроизводит реальный сбой durable-store на этом же пути.
    monkeypatch.setattr(h.store, "list_by_user", boom)
    resp = harness.get("/api/shop/orders", headers=headers(USER_ID))
    assert resp.status_code == 503, resp.text
    body = resp.json()
    assert body["ok"] is False
    assert body["orders"] == []
    assert body["shop_available"] is False
    assert body["error"] == "orders_unavailable"
    assert "неизвестен" in body["detail"]


def test_orders_ledger_failure_is_honest_error_not_paid_status(
        harness, monkeypatch):
    h = harness.harness
    resp = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                        json={"product_key": "personality",
                              "duration_seconds": 3600})
    assert resp.status_code == 200, resp.text

    def boom(order_id):
        raise RuntimeError("ledger down")

    monkeypatch.setattr(h.store, "entries_for_order", boom, raising=False)
    listing = harness.get("/api/shop/orders", headers=headers(USER_ID))
    assert listing.status_code == 503, listing.text
    body = listing.json()
    assert body["ok"] is False
    assert body["orders"] == []
    assert body["error"] == "orders_unavailable"
    assert "возврат" in body["detail"]


def _client_for(monkeypatch, h: _Harness) -> TestClient:
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    return TestClient(h.app())


def test_image_generation_requires_prompt_and_reaches_invoice(monkeypatch):
    h = _Harness(catalog=_image_catalog(price=10))
    with _client_for(monkeypatch, h) as client:
        # Пустой target: сервер обязан вернуть prompt-требование, а не счёт.
        resp = client.post("/api/shop/checkout", headers=headers(USER_ID),
                           json={"product_key": "image_generation"})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "target_required", body
        assert body["reason"] == "prompt_required"
        assert h.bot.invoices == []

        # Слишком короткий/пустой prompt — отказ до оплаты.
        resp = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "image_generation",
                  "target": {"prompt": "  ab  "}})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "target_invalid", body
        assert body["reason"] == "prompt_invalid"
        assert h.bot.invoices == []

        # Валидный prompt: серверный счёт, prompt заморожен в quote.
        resp = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "image_generation",
                  "target": {"prompt": "a cat in space"}})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "invoice_created", body
        assert body["amount_xtr"] == 10
        order = h.service.orders.store.get(body["order_id"])
        assert order is not None and order.quote is not None
        assert order.quote.terms["prompt"] == "a cat in space"
        assert h.bot.invoices[-1]["prices"][0].amount == 10


def test_image_generation_secret_missing_leaves_no_order_rows(monkeypatch):
    monkeypatch.setattr("services.shop_service.settings",
                        types.SimpleNamespace(SHOP_PAYLOAD_SECRET=""))
    h = _Harness(with_secret=False, catalog=_image_catalog(price=10))
    with _client_for(monkeypatch, h) as client:
        resp = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "image_generation",
                  "target": {"prompt": "a cat in space"}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "closed", body
    assert body["reason"] == "secret_missing"
    assert h.bot.invoices == []
    # Fail-fast: отсутствие секрета не оставляет draft/quote-строк.
    assert h.store.list_by_user(USER_ID) == []


def test_zero_price_image_without_secret_keeps_authorized_unpaid(monkeypatch):
    monkeypatch.setattr("services.shop_service.settings",
                        types.SimpleNamespace(SHOP_PAYLOAD_SECRET=""))
    h = _Harness(with_secret=False, catalog=_image_catalog(price=0))
    with _client_for(monkeypatch, h) as client:
        resp = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "image_generation",
                  "target": {"prompt": "a cat in space"}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "authorized_unpaid", body
    assert body["amount_xtr"] is None
    assert body["authorization_source"] == "zero_price"
    assert h.bot.invoices == []
    orders = h.store.list_by_user(USER_ID)
    assert len(orders) == 1
    assert orders[0].status is OrderStatus.AUTHORIZED_UNPAID


def test_zero_price_product_is_free_without_invoice(monkeypatch):
    """Explicit 0 Stars is free and never creates a Telegram invoice."""
    values = {
        "shop.products.personality.price_xtr": 0,
        "shop.products.personality.enabled": True,
    }
    h = _Harness(catalog=ShopCatalog(settings=MappingSettings(values)))
    with _client_for(monkeypatch, h) as client:
        resp = client.post("/api/shop/checkout", headers=headers(USER_ID),
                           json={"product_key": "personality",
                                 "duration_seconds": 3600})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "authorized_unpaid", body
    assert body["authorization_source"] == "zero_price"
    assert h.bot.invoices == []
    orders = h.store.list_by_user(USER_ID)
    assert len(orders) == 1
    assert orders[0].quote.authorization_source.value == "zero_price"


def test_personality_long_payload_257_and_1700_is_not_rejected(harness):
    """F1: free-text payload is not the 256-char typed-grant contract."""
    for length in (257, 1700):
        resp = harness.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality", "duration_seconds": 3600,
                  "target": {"core_text": "x" * length}})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "invoice_created", (length, body)
        assert body.get("reason") != "target_invalid"
    # Shared commercial key is accepted too.
    resp = harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "personality", "duration_seconds": 3600,
              "target": {"text": "y" * 1700}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "invoice_created", resp.text


def test_payload_keys_accept_shared_and_legacy_forms(harness):
    """F2: web legacy and commercial shared payload keys both work."""
    # task is free in the test catalog; socket must not return target_invalid.
    resp = harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "task", "target": {"request": "напомни о встрече"}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "authorized_unpaid", resp.text
    # avatar shared media/description form.
    resp = harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "avatar", "duration_seconds": 3600,
              "target": {"description": "avatar.png", "mime_type": "image/png"}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "invoice_created", resp.text
    # avatar legacy file name form.
    resp = harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "avatar", "duration_seconds": 3600,
              "target": {"avatar_name": "avatar.png"}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "invoice_created", resp.text
    # Non-string payload is a real validation error, not a 256-char rejection.
    resp = harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "personality", "duration_seconds": 3600,
              "target": {"text": 123}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "target_invalid", body
    assert body.get("reason") == "payload_invalid", body


def test_admin_overview_raw_null_vs_zero(monkeypatch):
    """F3: raw config distinguishes NULL from explicit 0 for the editor."""
    cache = _Cache()
    cache.pg_available = True
    cache.values = {
        "shop.products.task.price_xtr": None,
        "shop.products.personality.price_xtr": 0,
        "shop.products.personality.tiers": None,
    }
    h = _Harness()
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app(cache)) as client:
        resp = client.get("/api/shop/admin/overview",
                          headers=headers(ADMIN_ID))
        assert resp.status_code == 200, resp.text
        products = {p["key"]: p for p in resp.json()["products"]}
        assert products["task"]["price_state_raw"] == "null"
        assert products["task"]["price_xtr_raw"] is None
        assert products["personality"]["price_state_raw"] == "zero"
        assert products["personality"]["price_xtr_raw"] == 0
        assert products["avatar"]["price_state_raw"] == "unset"
        # A no-op save must not write anything (and never 0 over NULL).
        before = list(cache.written)
        resp = client.post("/api/shop/admin/catalog/task",
                           headers=headers(ADMIN_ID), json={})
        assert resp.status_code == 422
        assert cache.written == before


def test_admin_overview_canonical_image_billing_price(monkeypatch):
    """F3: image package canonical billing price is not shown as NULL."""
    cache = _Cache()
    cache.pg_available = True
    cache.values = {
        "billing.image_pack_price_xtr": 25,
        "shop.products.image_generation.price_xtr": None,
    }
    h = _Harness()
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app(cache)) as client:
        resp = client.get("/api/shop/admin/overview",
                          headers=headers(ADMIN_ID))
        assert resp.status_code == 200, resp.text
        image = {p["key"]: p for p in resp.json()["products"]}[
            "image_generation"]
        assert image["price_state_raw"] == "paid", image
        assert image["price_xtr_raw"] == 25, image


def test_admin_bypass_missing_price_is_free_admin_run(harness):
    """Owner correction §5: missing price must not block admin free run."""
    resp = harness.post(
        "/api/shop/checkout", headers=headers(ADMIN_ID),
        json={"product_key": "task", "kind": "admin"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "authorized_unpaid", body
    assert body["amount_xtr"] is None
    assert body["authorization_source"] == "admin_bypass"
    assert "Stars не списаны" in body["message"]
    assert harness.harness.bot.invoices == []
    orders = harness.harness.service.orders.store.list_by_user(ADMIN_ID)
    assert orders and orders[-1].quote.authorization_source.value == "admin_bypass"


def test_admin_overview_is_global_admin_only_and_honest(harness):
    assert harness.get("/api/shop/admin/overview",
                       headers=headers(USER_ID)).status_code == 403
    resp = harness.get("/api/shop/admin/overview", headers=headers(ADMIN_ID))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["scope"]["label"].startswith("Чат")
    products = {p["key"]: p for p in body["products"]}
    assert products["task"]["price_semantics"] == "free_unset"
    assert products["personality"]["price_semantics"] == "paid"
    # Fake provider has no effect registry: unknown, not a fake success.
    assert products["task"]["executor_available"] is None
    assert "orders_note" in body
    # No control DB bound in this test: actions are honestly unavailable.
    assert body["actions_available"] is False
    assert body["actions_note"]
    # In-memory order store has no ledger API: finance is unavailable, not 0.
    assert body["finance"]["available"] is False
    assert body["kpi"]["revenue_xtr"] is None
    assert body["emergency"]["global"]["available"] is False


def test_admin_catalog_editor_distinguishes_null_zero_and_paid(monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app(cache)) as client:
        # Non-admin cannot edit.
        assert client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(USER_ID),
            json={"price_xtr": 0}).status_code == 403
        # Admin can set explicit 0 Stars.
        resp = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID),
            json={"price_xtr": 0, "enabled": True, "tiers": None})
        assert resp.status_code == 200, resp.text
        assert ("shop.products.personality.price_xtr", 0,
                "limits") in cache.written
        assert ("shop.products.personality.tiers", None,
                "limits") in cache.written
        # Reset clears the explicit price (NULL = free).
        resp = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID),
            json={"reset": True})
        assert resp.status_code == 200, resp.text
        assert ("shop.products.personality.price_xtr", None,
                "limits") in cache.written
        # Invalid tier is rejected, not silently coerced.
        resp = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID),
            json={"tiers": [{"duration_seconds": 0, "price_xtr": 0}]})
        assert resp.status_code == 422
        # Unknown product is 404.
        assert client.post(
            "/api/shop/admin/catalog/nope",
            headers=headers(ADMIN_ID),
            json={"price_xtr": 0}).status_code == 404


def test_admin_catalog_edit_fails_closed_without_pg(harness):
    resp = harness.post(
        "/api/shop/admin/catalog/personality", headers=headers(ADMIN_ID),
        json={"price_xtr": 0})
    assert resp.status_code == 503
    assert "базе" in resp.text


def test_balance_reports_free_quota_and_no_fake_credits(harness):
    resp = harness.get("/api/shop/balance", headers=headers(USER_ID))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["credits"] is None
    assert body["credits_available"] is False
    assert "free" in body
    assert body["note"]


def test_provider_failure_cancels_draft(monkeypatch):
    def broken(order):
        raise RuntimeError("provider down")

    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    h = _Harness(provider=broken)
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app()) as client:
        resp = client.post("/api/shop/checkout", headers=headers(USER_ID),
                           json={"product_key": "personality",
                                 "duration_seconds": 3600})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "closed"
    assert body["reason"] == "context_provider_missing"
    orders = h.store.list_by_user(USER_ID)
    assert len(orders) == 1, 'draft создан до обращения к provider'
    assert orders[0].status is OrderStatus.CANCELLED
