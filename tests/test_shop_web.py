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
from services.shop_catalog import (
    AuthorizationSource,
    MappingSettings,
    OfferContext,
    OfferUnavailable,
    PRODUCT_SPECS,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
    ViewerContext,
)
from services.shop_config import ShopScope
from services.shop_orders import (
    FinancialState,
    InMemoryOrderStore,
    OrderService,
    OrderStatus,
    RefundRecord,
    invoice_sent,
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

    async def set_many(self, items, **kwargs) -> None:
        entries = list(items)
        self.written.extend(entries)
        for item in entries:
            try:
                key, value = item[0], item[1]
            except (TypeError, IndexError):
                continue
            self.values[key] = value
        for key in (kwargs.get("removed") or ()):
            self.values.pop(key, None)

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


#: Deterministic valid task plan for web pre-payment compile tests.
WEB_TASK_PLAN = {
    "steps": [{"action": "deliver", "text": "готово"}],
    "trigger": {"kind": "at", "at": 4102444800},
    "limits": {"max_runs": 1},
}


class _TaskPlannerStub:
    """Controlled planner output for the web TASK pre-payment seam."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls: list[dict] = []

    async def __call__(self, *, order, text):
        self.calls.append({
            "chat_id": getattr(order, "chat_id", None),
            "buyer_user_id": getattr(order, "buyer_user_id", None),
            "duration_seconds": getattr(
                getattr(order, "quote", None), "duration_seconds", None),
            "text": str(text or ""),
        })
        if not self.answers:
            raise AssertionError("web task planner called more than scripted")
        item = self.answers.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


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


def test_compact_shop_serves_shared_checkout_without_admin_shell(harness):
    page = harness.get('/web/shop')
    assert page.status_code == 200
    assert 'Content-Security-Policy' in page.headers
    assert 'data-shop-products' in page.text and 'data-shop-confirm' in page.text
    assert 'data-shop-admin-editor' not in page.text
    assert 'data-shop-admin-finance' not in page.text
    assert 'cognitive-map.js' not in page.text and '__APP_VERSION__' not in page.text
    assert harness.get('/api/shop/catalog').status_code == 401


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
    assert task["price_state"] == "configured"
    assert task["price_xtr"] == 0
    # §5.3 admin label; the storefront field remains the customer label.
    assert task["price_label"] == "0 ★ — бесплатно"
    assert task["storefront_price_label"] == "Бесплатно"
    assert task["availability"]["state"] == "available"
    assert task["availability"]["reasons"] == []
    # IMAGE-STARS-CREDITS + SHOP-PRICE-FREE-SEMANTICS-01: NULL price = free;
    # package sells without prompt. requires_prompt is explicit product
    # metadata, not a product-key special case; the package needs no prompt.
    image = products["image_generation"]
    assert image["price_state"] == "configured"
    assert image["price_xtr"] == 0
    assert image["availability"]["state"] == "available"
    assert image["price_semantics"] == "free_zero"
    assert image["requires_target"] is False
    assert image["requires_prompt"] is False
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
    # §5.3 admin-table label is an explicit range, not a generic prompt.
    assert products["personality"]["price_label"] == "10–50 ★ · 3 тарифа"
    assert products["personality"]["storefront_price_label"] == "от 10 ★"
    assert products["personality"]["tiers_supported"] is True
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
    assert order["status_label"] == "Ожидаю оплату"
    assert order["amount_xtr"] == 25
    assert order["currency"] == "XTR"
    assert "/paysupport " in order["support"]["command"]


def test_missing_price_product_is_free_and_creates_free_order(harness):
    # SHOP-PRICE-FREE-SEMANTICS-01: NULL price is free, not an unavailable
    # product. The order still goes through the real authorized_unpaid path.
    # PREPAY-F1: a web TASK now needs a server-compiled plan before the quote;
    # the free-price semantics are unchanged, the plan is simply frozen too.
    harness.harness.service.set_task_planner(_TaskPlannerStub([WEB_TASK_PLAN]))
    before = len(harness.harness.service.orders.store.list_by_user(USER_ID))
    resp = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                        json={"product_key": "task",
                              "target": {"text": "Считай до десяти"}})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "authorized_unpaid", body
    after = len(harness.harness.service.orders.store.list_by_user(USER_ID))
    assert after == before + 1
    order = harness.harness.service.orders.store.get(body["order_id"])
    assert order.quote.authorization_source is AuthorizationSource.ZERO_PRICE
    assert order.quote.actual_price_xtr == 0
    assert order.quote.terms["target"]["plan"] == WEB_TASK_PLAN
    assert harness.harness.bot.invoices == []
    # A free order is reported by execution state, never as a public
    # "Без оплаты Stars"/"Бесплатный запуск" label.
    orders = harness.get("/api/shop/orders", headers=headers(USER_ID)).json()
    view = {row["order_id"]: row for row in orders["orders"]}[body["order_id"]]
    assert view["display_status"] == "authorized_unpaid"
    assert view["status_label"] == "Запущено"
    assert "Stars" not in view["status_label"]
    assert "Бесплатный" not in view["status_label"]


def test_target_scoped_manual_form_is_replaced_by_semantic_intake(harness):
    # §7.2: ручная форма с mute/kick/delete_message и числовыми id больше не
    # принимается; заказ здесь не создаётся.
    for payload in ({"product_key": "moderation"},
                    {"product_key": "moderation",
                     "target": {"action": "mute", "target_user_id": 42}}):
        resp = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                            json=payload)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "semantic_intake_required", body
        assert "/api/shop/describe" in body["endpoints"]
    assert harness.harness.service.orders.store.list_by_user(USER_ID) == []


def test_provider_target_unavailable_blocks_sale_before_payment(monkeypatch):
    # §7.2: модерация больше не продаётся через ручной /checkout — форма
    # заменена семантическим вводом, который и проверяет доступность цели.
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
    assert body["status"] == "semantic_intake_required"
    assert h.bot.invoices == []
    # Никакого заказа/счёта до семантического предпросмотра.
    assert h.store.list_by_user(USER_ID) == []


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
    # A paid checkout that failed before any invoice still states the real
    # no-debit fact.
    assert "не спис" not in body["message"].lower()
    assert h.bot.invoices == []
    assert h.store.list_by_user(USER_ID) == []


def test_free_checkout_without_provider_has_no_stars_warning(monkeypatch):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    h = _Harness(with_provider=False)
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app()) as client:
        resp = client.post("/api/shop/checkout", headers=headers(USER_ID),
                           json={"product_key": "image_generation"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "closed"
    assert body["reason"] == "context_provider_missing"
    # Actually free (zero price): no paid/financial wording at all.
    message = body["message"]
    for forbidden in ("Платная", "оплат", "счёт", "возврат", "Stars", "звёзд"):
        assert forbidden not in message, message
    assert h.bot.invoices == []
    assert h.store.list_by_user(USER_ID) == []


def test_service_unavailable_messages_paid_and_owner_free(monkeypatch):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    monkeypatch.setattr(handlers_shop, "_shop_service", None)
    with TestClient(create_app(_Cache())) as client:
        paid = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality", "duration_seconds": 3600})
        owner = client.post(
            "/api/shop/checkout", headers=headers(ADMIN_ID),
            json={"product_key": "personality", "duration_seconds": 3600})
    paid_body = paid.json()
    owner_body = owner.json()
    assert paid_body["status"] == "unavailable"
    assert "Магазин временно недоступен" in paid_body["message"]
    assert "не спис" not in paid_body["message"].lower()
    assert owner_body["status"] == "unavailable"
    assert "Stars" not in owner_body["message"]
    assert "звёзд" not in owner_body["message"].lower()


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
    assert order["status_label"] == "Возвращаю звёзды"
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
    assert order["status_label"] == "Звёзды возвращены"
    assert order["refund"]["state"] == "confirmed"
    assert order["refund"]["amount_xtr"] == 10


def test_paid_execution_status_is_not_paid_forever(harness):
    h = harness.harness
    resp = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                        json={"product_key": "personality",
                              "duration_seconds": 3600})
    order_id = resp.json()["order_id"]
    _pay(h, order_id, "charge-exec")
    order = h.service.orders.store.get(order_id)
    h.service.orders.start_execution(
        order_id, expected_version=order.version,
        idempotency_key="paid-exec-start")
    row = harness.get("/api/shop/orders",
                      headers=headers(USER_ID)).json()["orders"][0]
    assert row["display_status"] == "executing"
    assert row["status_label"] == "Выполняется"

    current = h.service.orders.store.get(order_id)
    h.service.orders.mark_delivered(
        order_id, expected_version=current.version,
        idempotency_key="paid-exec-delivered",
        execution_ref="paid-exec-1")
    row = harness.get("/api/shop/orders",
                      headers=headers(USER_ID)).json()["orders"][0]
    assert row["display_status"] == "delivered"
    assert row["status_label"] == "Выполнено"


def test_attention_status_is_explicit(harness):
    h = harness.harness
    resp = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                        json={"product_key": "personality",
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
    assert products["task"]["price_state"] == "configured"
    assert products["task"]["price_xtr"] == 0
    assert products["personality"]["tiers"][1]["price_xtr"] == 25


def test_owner_normal_purchase_is_free_with_public_price(harness):
    # Owner contract §7/§9: the normal (not explicitly "admin") checkout of the
    # bot owner is free, keeps the real public price in the quote, creates no
    # invoice and records an explicit owner authorization rather than a fake
    # Stars payment.
    resp = harness.post(
        "/api/shop/checkout", headers=headers(ADMIN_ID),
        json={"product_key": "personality", "duration_seconds": 3600,
              "kind": "user"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "authorized_unpaid", body
    assert body["amount_xtr"] is None
    assert body["authorization_source"] == "admin_bypass"
    assert body["list_price_xtr"] == 10
    assert harness.harness.bot.invoices == []
    order = harness.harness.service.orders.store.get(body["order_id"])
    assert order.quote.authorization_source.value == "admin_bypass"
    assert order.quote.list_price_xtr == 10
    assert order.quote.actual_price_xtr == 0
    assert order.financial_state.value == "admin_bypass"
    assert order.payment is None
    # No revenue fact was written for the owner-free run.
    assert harness.harness.service.ledger.entries_for_order(order.order_id) == []


def test_client_owner_privilege_fields_are_ignored(harness):
    # A member cannot grant themselves the owner privilege by adding fields to
    # the request; only the server-side trusted identity is consulted.
    resp = harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "personality", "duration_seconds": 3600,
              "owner_privilege": True, "admin_bypass": True,
              "authorization_source": "admin_bypass"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "invoice_created", body
    assert body["amount_xtr"] == 10
    order = harness.harness.service.orders.store.get(body["order_id"])
    assert order.quote.authorization_source.value == "stars"
    assert order.financial_state.value != "admin_bypass"


def test_owner_repeat_purchases_remain_free_without_revenue(harness):
    # Repeat purchases inherit the same privilege; each is a real free
    # authorization with no fake charge and no revenue ledger fact.
    order_ids = []
    for _ in range(2):
        body = harness.post(
            "/api/shop/checkout", headers=headers(ADMIN_ID),
            json={"product_key": "personality", "duration_seconds": 3600,
                  "kind": "user"}).json()
        assert body["status"] == "authorized_unpaid", body
        order_ids.append(body["order_id"])
    assert len(set(order_ids)) == 2
    assert harness.harness.bot.invoices == []
    for order_id in order_ids:
        order = harness.harness.service.orders.store.get(order_id)
        assert order.financial_state.value == "admin_bypass"
        assert order.payment is None
    assert harness.harness.ledger.balance_xtr() == 0


def test_catalog_exposes_owner_privilege_per_viewer(harness):
    owner = harness.get("/api/shop/catalog", headers=headers(ADMIN_ID)).json()
    member = harness.get("/api/shop/catalog", headers=headers(USER_ID)).json()
    assert owner["owner_privilege"] is True
    assert member["owner_privilege"] is False
    assert member["is_global_admin"] is False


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
    assert body["message"] == (
        "Административный запуск подтверждён: для вас бесплатно.")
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


def test_image_package_checkout_without_prompt_and_resume_link(monkeypatch):
    h = _Harness(catalog=_image_catalog(price=10))
    with _client_for(monkeypatch, h) as client:
        # Пакет покупается без prompt: сервер выставляет счёт.
        resp = client.post("/api/shop/checkout", headers=headers(USER_ID),
                           json={"product_key": "image_generation"})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "invoice_created", body
        assert body["amount_xtr"] == 10
        order = h.service.orders.store.get(body["order_id"])
        assert order is not None and order.quote is not None
        assert order.quote.terms["pack_size"] == 3
        assert "resume_prompt" not in order.quote.terms

        # Покупка из заблокированного запроса сохраняет связь с ним.
        resp = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "image_generation",
                  "target": {"prompt": "a cat in space"}})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "invoice_created", body
        order = h.service.orders.store.get(body["order_id"])
        assert order is not None and order.quote is not None
        assert order.quote.terms["resume_prompt"] == "a cat in space"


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


def test_free_order_execution_status_is_not_collapsed_to_launched(monkeypatch):
    """A free order must show Выполняется/Выполнено, not forever Запущено."""
    values = {
        "shop.products.personality.price_xtr": 0,
        "shop.products.personality.enabled": True,
    }
    h = _Harness(catalog=ShopCatalog(settings=MappingSettings(values)))
    with _client_for(monkeypatch, h) as client:
        body = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality",
                  "duration_seconds": 3600}).json()
        order = h.orders.store.get(body["order_id"])
        h.orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key="free-status-start")
        row = client.get("/api/shop/orders",
                         headers=headers(USER_ID)).json()["orders"][0]
        assert row["display_status"] == "executing"
        assert row["status_label"] == "Выполняется"

        current = h.orders.store.get(order.order_id)
        h.orders.mark_delivered(
            order.order_id, expected_version=current.version,
            idempotency_key="free-status-delivered",
            execution_ref="free-exec-1")
        row = client.get("/api/shop/orders",
                         headers=headers(USER_ID)).json()["orders"][0]
        assert row["display_status"] == "delivered"
        assert row["status_label"] == "Выполнено"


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
    """F2: web legacy and commercial shared payload keys both work.

    A file name is a description, never an image reference. The avatar
    product accepts only a real ``asset_id``/``file_id``/``media_ref``; a
    name-only payload is refused before a draft/quote exists.
    """
    # task is free in the test catalog; socket must not return target_invalid.
    harness.harness.service.set_task_planner(_TaskPlannerStub([WEB_TASK_PLAN]))
    resp = harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "task", "target": {"request": "напомни о встрече"}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "authorized_unpaid", resp.text
    order = harness.harness.service.orders.store.get(body["order_id"])
    assert order.quote.terms["target"]["plan"] == WEB_TASK_PLAN
    # avatar shared media/description form: a non-empty but unresolved
    # ``asset_id`` is not an image reference and opens no checkout (D2).
    before = len(harness.harness.service.orders.store.list_by_user(USER_ID))
    resp = harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "avatar", "duration_seconds": 3600,
              "target": {"description": "avatar.png", "mime_type": "image/png",
                        "asset_id": "asset-avatar-1"}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "offer_unavailable", body
    assert body.get("reason") == "avatar_unavailable", body
    assert len(harness.harness.service.orders.store.list_by_user(USER_ID)) \
        == before
    assert harness.harness.bot.invoices == []
    # A legacy file name without a real media reference is not a purchase.
    before = len(harness.harness.service.orders.store.list_by_user(USER_ID))
    resp = harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "avatar", "duration_seconds": 3600,
              "target": {"avatar_name": "avatar.png"}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "target_required", body
    assert body.get("reason") == "avatar_image_required", body
    assert "фотографию" in body["message"], body
    after = len(harness.harness.service.orders.store.list_by_user(USER_ID))
    assert after == before, "неудачная попытка не создаёт заказ"
    rows = harness.get("/api/shop/orders", headers=headers(USER_ID)).json()
    assert all(row["product_key"] != "avatar" or row["status"] != "quoted"
               for row in rows["orders"])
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
    harness.harness.service.set_task_planner(_TaskPlannerStub([WEB_TASK_PLAN]))
    resp = harness.post(
        "/api/shop/checkout", headers=headers(ADMIN_ID),
        json={"product_key": "task", "kind": "admin",
              "target": {"text": "Считай до десяти"}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "authorized_unpaid", body
    assert body["amount_xtr"] is None
    assert body["authorization_source"] == "admin_bypass"
    assert body["message"] == (
        "Административный запуск подтверждён: для вас бесплатно.")
    assert harness.harness.bot.invoices == []
    orders = harness.harness.service.orders.store.list_by_user(ADMIN_ID)
    assert orders and orders[-1].quote.authorization_source.value == "admin_bypass"
    assert orders[-1].quote.terms["target"]["plan"] == WEB_TASK_PLAN


def test_admin_overview_disabled_product_has_no_active_test_run(monkeypatch):
    """A disabled product must not advertise an actionable admin test run."""
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.task.enabled": False,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 25,
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 10,
    }))
    h = _Harness(catalog=catalog)
    with _admin_client(monkeypatch, h) as client:
        resp = client.get("/api/shop/admin/overview",
                          headers=headers(ADMIN_ID, chat_id=CHAT_ID))
        assert resp.status_code == 200, resp.text
        products = {p["key"]: p for p in resp.json()["products"]}
    task = products["task"]
    assert task["enabled"] is False
    assert task["availability"]["state"] == "unavailable"
    assert task["purchasable"] is False
    assert task["admin_run_available"] is False
    # Enabled product keeps the admin test flow available.
    personality = products["personality"]
    assert personality["enabled"] is True
    assert personality["admin_run_available"] is True


def test_admin_overview_is_global_admin_only_and_honest(harness):
    assert harness.get("/api/shop/admin/overview",
                       headers=headers(USER_ID)).status_code == 403
    resp = harness.get("/api/shop/admin/overview", headers=headers(ADMIN_ID))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["scope"]["label"].startswith("Чат")
    products = {p["key"]: p for p in body["products"]}
    assert products["task"]["price_semantics"] == "free_zero"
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
            headers=headers(ADMIN_ID, chat_id=None),
            json={"price_xtr": 0, "enabled": True, "tiers": None})
        assert resp.status_code == 200, resp.text
        assert ("shop.products.personality.price_xtr", 0,
                "limits") in cache.written
        assert ("shop.products.personality.tiers", None,
                "limits") in cache.written
        # Reset = explicit global free layer; saved config is preserved.
        cache.written.clear()
        resp = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"reset": True})
        assert resp.status_code == 200, resp.text
        assert ("shop.products.personality.payment_mode", "free",
                "limits") in cache.written
        assert ("shop.products.personality.price_xtr", 0,
                "limits") not in cache.written
        # Invalid tier is rejected, not silently coerced.
        resp = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"tiers": [{"duration_seconds": 0, "price_xtr": 0}]})
        assert resp.status_code == 422
        # Unknown product is 404.
        assert client.post(
            "/api/shop/admin/catalog/nope",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"price_xtr": 0}).status_code == 404


def test_admin_catalog_edit_fails_closed_without_pg(harness):
    resp = harness.post(
        "/api/shop/admin/catalog/personality", headers=headers(ADMIN_ID, chat_id=None),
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


# ---------------------------------------------------------------------------
# SHOP-ADMIN-CONTROL-01 — administrative order journal, refund, settings,
# credits and avatar reference.
# ---------------------------------------------------------------------------


def _admin_client(monkeypatch, h: _Harness, cache=None) -> TestClient:
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    return TestClient(h.app(cache or _Cache()))


def test_admin_orders_journal_filters_and_detail(monkeypatch):
    async def _names(ids):
        return {int(USER_ID): "@buyer"}
    monkeypatch.setattr("web.api.shop._identity_labels", _names)
    h = _Harness()
    h.service.set_task_planner(_TaskPlannerStub([WEB_TASK_PLAN]))
    with _admin_client(monkeypatch, h) as client:
        client.post("/api/shop/checkout", headers=headers(USER_ID),
                    json={"product_key": "personality",
                          "duration_seconds": 3600})
        client.post("/api/shop/checkout", headers=headers(USER_ID),
                    json={"product_key": "task",
                          "target": {"text": "Считай до десяти"}})
        resp = client.get("/api/shop/admin/orders", headers=headers(ADMIN_ID))
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["ok"] is True
        assert body["total"] == 2
        assert {o["product_key"] for o in body["orders"]} == {
            "personality", "task"}
        for order in body["orders"]:
            assert order["scope_label"].startswith("Чат")
            assert order["buyer_user_id"] == USER_ID
            assert order["buyer_label"] == "@buyer"

        by_product = client.get(
            "/api/shop/admin/orders?product=task",
            headers=headers(ADMIN_ID)).json()
        assert by_product["count"] == 1
        assert by_product["orders"][0]["product_key"] == "task"

        by_status = client.get(
            "/api/shop/admin/orders?status=authorized_unpaid",
            headers=headers(ADMIN_ID)).json()
        assert by_status["count"] == 1
        assert by_status["orders"][0]["display_status"] == "authorized_unpaid"

        global_only = client.get(
            "/api/shop/admin/orders?scope=global",
            headers=headers(ADMIN_ID)).json()
        assert global_only["count"] == 0
        chat_scope = client.get(
            "/api/shop/admin/orders?scope=chat",
            headers=headers(ADMIN_ID)).json()
        assert chat_scope["count"] == 2

        free_id = by_status["orders"][0]["order_id"]
        detail = client.get(
            f"/api/shop/admin/orders/{free_id}",
            headers=headers(ADMIN_ID))
        assert detail.status_code == 200, detail.text
        order = detail.json()["order"]
        assert order["buyer_label"] == "@buyer"
        assert order["has_payment"] is False
        assert order["can_refund"] is False
        assert order["history"]
        assert order["quote"] is not None
        assert isinstance(order["ledger"], list)

        # Non-admins never see the journal.
        assert client.get(
            "/api/shop/admin/orders",
            headers=headers(USER_ID)).status_code == 403
        assert client.get(
            f"/api/shop/admin/orders/{free_id}",
            headers=headers(USER_ID)).status_code == 403


def test_admin_orders_unavailable_is_honest(monkeypatch):
    h = _Harness()
    monkeypatch.setattr(h.store, "list_all", lambda **kw: (_ for _ in ()).throw(
        RuntimeError("store down")), raising=False)
    with _admin_client(monkeypatch, h) as client:
        resp = client.get("/api/shop/admin/orders", headers=headers(ADMIN_ID))
    assert resp.status_code == 503
    body = resp.json()
    assert body["ok"] is False
    assert body["orders"] == []
    assert body["error"] == "orders_unavailable"


def test_admin_refund_queues_existing_outbox_and_is_idempotent(monkeypatch):
    h = _Harness()
    h.service.set_task_planner(_TaskPlannerStub([WEB_TASK_PLAN]))
    with _admin_client(monkeypatch, h) as client:
        resp = client.post("/api/shop/checkout", headers=headers(USER_ID),
                           json={"product_key": "personality",
                                 "duration_seconds": 3600})
        order_id = resp.json()["order_id"]
        _pay(h, order_id, "charge-admin-refund")

        # Non-admin cannot trigger money movement.
        assert client.post(
            f"/api/shop/admin/orders/{order_id}/refund",
            headers=headers(USER_ID)).status_code == 403

        resp = client.post(
            f"/api/shop/admin/orders/{order_id}/refund",
            headers=headers(ADMIN_ID), json={"reason": "admin_refund"})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["ok"] is True
        assert body["refund"]["state"] == "pending"
        current = h.service.orders.store.get(order_id)
        assert current.financial_state.value == "refund_pending"
        assert current.refund is not None
        assert current.refund.status == "pending"

        outbox = [e for e in h.service.ledger.entries_for_order(order_id)
                  if e.requires_refund]
        assert len(outbox) == 1
        assert outbox[0].amount_xtr == 10

        # A second click must not queue a second refund.
        resp = client.post(
            f"/api/shop/admin/orders/{order_id}/refund",
            headers=headers(ADMIN_ID), json={})
        assert resp.status_code == 200, resp.text
        outbox = [e for e in h.service.ledger.entries_for_order(order_id)
                  if e.requires_refund]
        assert len(outbox) == 1

        # A free order has no Stars charge to return.
        free = client.post("/api/shop/checkout", headers=headers(USER_ID),
                           json={"product_key": "task",
                                 "target": {"text": "Считай до десяти"}}).json()
        assert free["status"] == "authorized_unpaid", free
        resp = client.post(
            f"/api/shop/admin/orders/{free['order_id']}/refund",
            headers=headers(ADMIN_ID))
        assert resp.status_code == 400
        assert "нет оплаты" in resp.text.lower()

        # Unknown order is a mask-404, not a 500.
        assert client.post(
            "/api/shop/admin/orders/nope/refund",
            headers=headers(ADMIN_ID)).status_code == 404


def test_admin_image_pack_fields_and_canonical_price(monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/image_generation",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"price_xtr": 0, "pack_size": 5, "free_daily": 2,
                  "stars_enabled": False, "resume_pending": False})
        assert resp.status_code == 200, resp.text
        written = set(cache.written)
        assert ("billing.image_pack_price_xtr", 0, "limits") in written
        assert ("shop.products.image_generation.price_xtr", 0,
                "limits") in written
        assert ("billing.image_paid_pack_size", 5, "limits") in written
        assert ("limits.image_free_per_user_per_chat_daily", 2,
                "limits") in written
        assert ("billing.image_stars_enabled", False, "limits") in written
        assert ("billing.image_resume_pending_request", False,
                "limits") in written
        product = resp.json()["product"]
        assert product["price_state_raw"] == "zero"

        cache.written.clear()
        resp = client.post(
            "/api/shop/admin/catalog/image_generation",
            headers=headers(ADMIN_ID, chat_id=None), json={"reset": True})
        assert resp.status_code == 200, resp.text
        written = set(cache.written)
        # SHOP-CONFIG-SIMPLIFICATION-01: global reset toggles the free layer
        # without rewriting/deleting saved prices or tariffs.
        assert ("shop.products.image_generation.payment_mode", "free",
                "limits") in written
        assert ("billing.image_pack_price_xtr", 0, "limits") not in written
        assert ("shop.products.image_generation.price_xtr", 0,
                "limits") not in written


def test_admin_image_chat_scope_save_contract_and_reload(monkeypatch):
    """SHOP-PRICE-DISPLAY-349-01: chat-scope image save is valid without the
    global-only resume flag; explicit free/0 persists and global stays intact."""
    from services.shop_catalog import ProductKey
    from services.shop_config import ShopConfigResolver

    cache = _Cache()
    cache.pg_available = True
    cache.pg = None
    global_values = {
        "shop.pricing.migration_2026_12_05": {
            "state": "applied", "version": 1, "blocked_products": []},
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.price_xtr": 50,
        "billing.image_pack_price_xtr": 50,
        "billing.image_paid_pack_size": 5,
        "limits.image_free_per_user_per_chat_daily": 2,
        "billing.image_stars_enabled": True,
        "billing.image_resume_pending_request": True,
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 25,
    }
    overrides_store: dict[int, dict] = {}

    async def reader(chat_id):
        row = overrides_store.get(int(chat_id))
        if row is None:
            return {"overrides": {}}, None, True
        return {"overrides": dict(row["overrides"])}, row["updated_at"], True

    class _ParamsCache:
        async def get_chat_params(self, chat_id):
            row = overrides_store.get(int(chat_id))
            return {"overrides": dict(row["overrides"])} if row else {
                "overrides": {}}

        async def invalidate_chat(self, chat_id):
            return True

        def peek_chat_params(self, chat_id):
            row = overrides_store.get(int(chat_id))
            return {"overrides": dict(row["overrides"])} if row else None

    params_cache = _ParamsCache()

    async def set_chat_params(chat_id, params, **kwargs):
        overrides = dict((params or {}).get("overrides") or {})
        overrides_store[int(chat_id)] = {
            "overrides": overrides, "updated_at": "chat-rev-1"}
        return {"overrides": overrides, "updated_at": "chat-rev-1"}

    monkeypatch.setattr("services.chat_params.get_chat_params_cache",
                        lambda: params_cache)
    monkeypatch.setattr("services.chat_params.set_chat_params",
                        set_chat_params)
    monkeypatch.setattr("services.image_credits.resume_pending_request",
                        lambda: bool(global_values[
                            "billing.image_resume_pending_request"]))
    resolver = ShopConfigResolver(
        settings=MappingSettings(global_values), chat_params_reader=reader)
    h = _Harness(catalog=resolver.catalog_for(resolver.scope_global()))
    h.service.resolver = resolver

    with _admin_client(monkeypatch, h, cache) as client:
        # Global overview renders the canonical scoped image billing block
        # (both price and inherited package fields), not null/defaults.
        global_before = client.get(
            "/api/shop/admin/overview",
            headers=headers(ADMIN_ID, chat_id=None)).json()
        global_image = {p["key"]: p for p in global_before["products"]}[
            "image_generation"]
        assert global_image["price_xtr"] == 50
        assert global_image["image_billing"]["price_xtr"] == 50
        assert global_image["image_billing"]["pack_size"] == 5
        assert global_image["image_billing"]["free_daily"] == 2
        assert global_image["image_billing"]["stars_enabled"] is True
        assert global_image["image_billing"]["resume_pending"] is True

        # Chat starts inherited and resolves the same effective image view.
        inherited = client.get(
            "/api/shop/admin/overview",
            headers=headers(ADMIN_ID, chat_id=CHAT_ID)).json()
        inherited_image = {p["key"]: p for p in inherited["products"]}[
            "image_generation"]
        assert inherited_image["price_xtr"] == 50
        assert inherited_image["image_billing"]["price_xtr"] == 50
        assert inherited_image["image_billing"]["pack_size"] == 5

        # Backend still rejects any chat-scope resume flag by contract
        # (both true and false; the field is global-only, not value-based).
        for flag in (True, False):
            bad = client.post(
                "/api/shop/admin/catalog/image_generation",
                headers=headers(ADMIN_ID, chat_id=CHAT_ID),
                json={"mode": "set", "enabled": True,
                      "pricing": {"mode": "fixed", "price_xtr": 0},
                      "resume_pending": flag})
            assert bad.status_code == 422, bad.text
            assert "resume" in bad.text
            assert overrides_store == {}

        # Frontend chat-scope contract: price 0 with no resume field succeeds;
        # inherited image-billing fields stay inherited (not written locally).
        ok = client.post(
            "/api/shop/admin/catalog/image_generation",
            headers=headers(ADMIN_ID, chat_id=CHAT_ID),
            json={"mode": "set", "enabled": True,
                  "pricing": {"mode": "fixed", "price_xtr": 0}})
        assert ok.status_code == 200, ok.text
        overrides = overrides_store[CHAT_ID]["overrides"]
        assert "billing.image_resume_pending_request" not in overrides
        assert "billing.image_paid_pack_size" not in overrides
        assert "limits.image_free_per_user_per_chat_daily" not in overrides
        assert "billing.image_stars_enabled" not in overrides
        assert overrides.get("billing.image_pack_price_xtr") == 0
        assert overrides.get("shop.products.image_generation.price_xtr") == 0
        saved_image = ok.json()["product"]
        assert saved_image["image_billing"]["pack_size"] == 5
        assert saved_image["image_billing"]["free_daily"] == 2
        assert saved_image["image_billing"]["stars_enabled"] is True
        assert saved_image["image_billing"]["resume_pending"] is True

        # Reopen/reload the chat editor: explicit 0/free is effective, while
        # global billing/resume values still show through unchanged.
        overview = client.get(
            "/api/shop/admin/overview",
            headers=headers(ADMIN_ID, chat_id=CHAT_ID)).json()
        image = {p["key"]: p for p in overview["products"]}[
            "image_generation"]
        assert image["price_state_raw"] == "zero", image
        assert image["price_state"] == "configured"
        assert image["price_xtr"] == 0
        assert image["storefront_price_label"] == "Бесплатно"
        assert image["image_billing"]["price_xtr"] == 0
        assert image["image_billing"]["price_label"] == "Бесплатно"
        assert image["image_billing"]["pack_size"] == 5
        assert image["image_billing"]["free_daily"] == 2
        assert image["image_billing"]["stars_enabled"] is True
        assert image["image_billing"]["resume_pending"] is True

        # Global catalog itself was not mutated by the chat override.
        global_catalog = resolver.catalog_for(resolver.scope_global())
        assert global_catalog.effective(
            ProductKey.IMAGE_GENERATION).price_xtr == 50
        assert global_catalog.setting(
            "billing.image_resume_pending_request") is True
        assert cache.written == []

        # Global image save still writes all fields incl. resume flag.
        glob = client.post(
            "/api/shop/admin/catalog/image_generation",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"price_xtr": 0, "pack_size": 5, "free_daily": 2,
                  "stars_enabled": False, "resume_pending": False})
        assert glob.status_code == 200, glob.text
        assert ("billing.image_resume_pending_request", False,
                "limits") in set(cache.written)
        assert overrides_store[CHAT_ID]["overrides"].get(
            "billing.image_pack_price_xtr") == 0

        # Same chat-scope mechanism: explicit free task override persists and
        # leaves the global task setting (and settings store) unchanged.
        written_before_task = list(cache.written)
        task = client.post(
            "/api/shop/admin/catalog/task",
            headers=headers(ADMIN_ID, chat_id=CHAT_ID),
            json={"mode": "set", "enabled": True,
                  "pricing": {"mode": "fixed", "price_xtr": 0}})
        assert task.status_code == 200, task.text
        assert cache.written == written_before_task
        task_overrides = overrides_store[CHAT_ID]["overrides"]
        assert task_overrides.get("shop.products.task.price_xtr") == 0
        assert global_catalog.effective(ProductKey.TASK).price_xtr == 25
        task_overview = client.get(
            "/api/shop/admin/overview",
            headers=headers(ADMIN_ID, chat_id=CHAT_ID)).json()
        task_row = {p["key"]: p for p in task_overview["products"]}["task"]
        assert task_row["price_xtr"] == 0
        assert task_row["price_state_raw"] == "zero"


LOCAL_ADMIN_ID = 555000111
FOREIGN_CHAT_ID = -1000000001


class _AccessTxn:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _AccessConn:
    def __init__(self, grants):
        self._grants = grants

    async def fetchrow(self, sql, *args):
        if "FROM chat_admins" in sql:
            role = self._grants.get((int(args[0]), int(args[1])))
            return {"role_name": role} if role else None
        return None

    async def fetch(self, sql, *args):
        return []

    async def execute(self, sql, *args):
        return "OK"

    def transaction(self):
        return _AccessTxn()


class _AccessPool:
    def __init__(self, grants):
        self._grants = grants

    def acquire(self):
        return _AccessTxnConn(self._grants)


class _AccessTxnConn(_AccessTxn):
    def __init__(self, grants):
        self._conn = _AccessConn(grants)

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *exc):
        return False


class _ChatAdminCache(_Cache):
    """ConfigCache with real ``chat_admins`` grants for scope auth tests."""

    def __init__(self, grants):
        super().__init__()
        self.pg_available = True
        self.pg = types.SimpleNamespace(pool=_AccessPool(grants))


class _ActionCursor:
    def __init__(self, rows):
        self._rows = rows

    async def fetchall(self):
        return self._rows


class _ActionConn:
    """Minimal control DB: filters grant rows by the SQL scope clause."""

    def __init__(self):
        scope = f"chat:{CHAT_ID}"
        self.rows = [
            {"grant_id": "global-grant", "kind": "moderation",
             "owner_user_id": 1, "chat_id": None, "scope_key": "global",
             "capabilities": "[]", "source_kind": "order", "order_id": "g-1",
             "expires_at": 999, "issued_at": 1, "state": "active"},
            {"grant_id": "chat-grant", "kind": "moderation",
             "owner_user_id": 2, "chat_id": CHAT_ID, "scope_key": scope,
             "capabilities": "[]", "source_kind": "order", "order_id": "c-1",
             "expires_at": 999, "issued_at": 2, "state": "active"},
        ]

    async def execute(self, sql, *args):
        if "action_grants" in sql:
            rows = list(self.rows)
            if "scope_key='global'" not in sql.replace(" ", ""):
                raw = args[0]
                if isinstance(raw, tuple):
                    raw = raw[0]
                rows = [row for row in rows
                        if row["scope_key"] == str(raw)]
            return _ActionCursor(rows)
        return _ActionCursor([])


class _ActionDb:
    def __init__(self):
        self.db = _ActionConn()


def _make_order(h: _Harness, product: ProductKey, *, chat_id: int,
                duration: int = 3600, target=None):
    draft = h.orders.create_draft(
        buyer_user_id=USER_ID, product_key=product, chat_id=chat_id)
    quoted = h.orders.freeze_quote(
        draft.order_id,
        context=OfferContext(chat_id=chat_id,
                             viewer=ViewerContext(user_id=USER_ID),
                             target=target),
        expected_version=draft.version,
        idempotency_key=f"quote:{draft.order_id}",
        duration_seconds=duration)
    return h.store.get(quoted.order_id)


def test_local_admin_overview_hides_foreign_global_orders_and_actions(
        monkeypatch):
    h = _Harness()
    foreign_avatar = _make_order(
        h, ProductKey.AVATAR, chat_id=FOREIGN_CHAT_ID)
    own_avatar = _make_order(h, ProductKey.AVATAR, chat_id=CHAT_ID)
    own_personality = _make_order(h, ProductKey.PERSONALITY, chat_id=CHAT_ID)

    # Both avatar orders are GLOBAL products: chat_id=None, origin_chat_id is
    # the commerce chat.
    assert foreign_avatar.chat_id is None
    assert foreign_avatar.origin_chat_id == FOREIGN_CHAT_ID
    assert own_avatar.origin_chat_id == CHAT_ID

    monkeypatch.setattr(
        h.store, "active_slot_orders",
        lambda: [foreign_avatar, own_avatar, own_personality], raising=False)
    monkeypatch.setattr("web.api.shop.grants.get_control_db",
                        lambda: _ActionDb())

    async def _no_directives(*_args, **_kwargs):
        return []

    monkeypatch.setattr(
        "services.managed_directives.list_directives", _no_directives)
    monkeypatch.setattr(
        "services.managed_directives.list_for_chat", _no_directives)
    monkeypatch.setattr(
        "handlers.shop_votes.get_shop_lifecycle", lambda: None)

    cache = _ChatAdminCache({(CHAT_ID, LOCAL_ADMIN_ID): "local_admin"})
    with _admin_client(monkeypatch, h, cache) as client:
        body = client.get("/api/shop/admin/overview",
                          headers=headers(LOCAL_ADMIN_ID)).json()

    # Foreign-chat global order is not exposed at all.
    order_ids = {row["order_id"] for row in body["orders"]}
    assert foreign_avatar.order_id not in order_ids
    assert own_avatar.order_id in order_ids
    assert own_personality.order_id in order_ids

    by_id = {row["order_id"]: row for row in body["orders"]}
    # GLOBAL product in the authorized chat is not marked admin-visible.
    assert by_id[own_avatar.order_id]["amount_xtr"] is None
    assert by_id[own_avatar.order_id]["can_view_amount"] is False
    # CHAT product in the authorized chat may show the amount.
    assert by_id[own_personality.order_id]["amount_xtr"] is not None
    assert by_id[own_personality.order_id]["can_view_amount"] is True

    # Global grants are not in a chat-scoped admin's action list.
    assert body["actions"], body.get("actions_note")
    assert all(action["scope_key"] != "global" for action in body["actions"])


def test_admin_overview_labels_action_initiator_by_user_not_chat(
        monkeypatch):
    h = _Harness()
    monkeypatch.setattr("web.api.shop.grants.get_control_db",
                        lambda: _ActionDb())

    async def _no_directives(*_args, **_kwargs):
        return []

    monkeypatch.setattr(
        "services.managed_directives.list_directives", _no_directives)
    monkeypatch.setattr(
        "services.managed_directives.list_for_chat", _no_directives)
    monkeypatch.setattr(
        "handlers.shop_votes.get_shop_lifecycle", lambda: None)

    async def _names(ids):
        return {1: "@global_owner", 2: "@chat_owner"}

    monkeypatch.setattr("web.api.shop._identity_labels", _names)
    with _admin_client(monkeypatch, h) as client:
        body = client.get("/api/shop/admin/overview",
                          headers=headers(ADMIN_ID)).json()

    by_id = {action["id"]: action for action in body["actions"]}
    assert by_id["global-grant"]["owner_label"] == "@global_owner"
    assert by_id["chat-grant"]["owner_label"] == "@chat_owner"
    # The owner is a user id; a chat title must never become the initiator.
    for action in body["actions"]:
        assert action["owner_label"] != action.get("chat_id")


def test_admin_overview_allows_local_chat_admin_and_denies_foreign_or_global(
        monkeypatch):
    h = _Harness()
    cache = _ChatAdminCache({(CHAT_ID, LOCAL_ADMIN_ID): "local_admin"})
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.get("/api/shop/admin/overview",
                          headers=headers(LOCAL_ADMIN_ID))
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["scope"]["kind"] == "chat"
        assert body["scope"]["can_access_chat"] is True
        assert body["scope"]["can_edit"] is True
        assert all(product["can_edit"] for product in body["products"])
        assert body["settings"]["voting"]["can_edit_param"] is True

        # The write path accepts the local admin and reaches the canonical
        # chat_params write seam (the fake PG cannot persist the profile; the
        # real set_chat_params path is covered by chat_params tests and
        # production integration).
        written: list[dict] = []

        async def _capture_write(request, user, chat_id, items, **kwargs):
            written.append({"chat_id": chat_id,
                            "keys": [key for key, _v, _c in items]})

        monkeypatch.setattr("web.api.shop._write_scope_items",
                            _capture_write)
        resp = client.post(
            "/api/shop/admin/settings/voting",
            headers=headers(LOCAL_ADMIN_ID),
            json={"poll_seconds": 60})
        assert resp.status_code == 200, resp.text
        assert written == [{
            "chat_id": CHAT_ID, "keys": ["shop.votes.poll_seconds"]}]

        # Foreign chat and the global scope stay forbidden.
        assert client.get(
            "/api/shop/admin/overview",
            headers=headers(LOCAL_ADMIN_ID, chat_id=FOREIGN_CHAT_ID)
        ).status_code == 403
        assert client.get(
            "/api/shop/admin/overview",
            headers=headers(LOCAL_ADMIN_ID, chat_id=None)
        ).status_code == 403

        # Global admin is unchanged.
        assert client.get(
            "/api/shop/admin/overview",
            headers=headers(ADMIN_ID)).status_code == 200


def test_admin_overview_web_contract_fields(monkeypatch):
    h = _Harness()
    with _admin_client(monkeypatch, h) as client:
        body = client.get("/api/shop/admin/overview",
                          headers=headers(ADMIN_ID)).json()
    products = {p["key"]: p for p in body["products"]}
    personality = products["personality"]
    assert personality["enabled_mode"] == "inherit"
    assert personality["tiers_supported"] is True
    assert personality["tier_count"] == 3
    assert personality["tier_min_xtr"] == 10
    assert personality["tier_max_xtr"] == 50
    assert personality["storefront_price_label"] == "от 10 ★"
    assert personality["price_label"] == "10–50 ★ · 3 тарифа"

    actions = {row["key"]: row
               for row in products["moderation"]["actions"]}
    assert "ban" not in actions  # no duplicate temp_ban UI row
    mute = actions["mute"]
    assert mute["duration_policy"] == "tiers"
    assert mute["tiers_supported"] is True
    assert "price_label" in mute and "inherits" in mute
    assert "availability" in mute
    kick = actions["kick"]
    assert kick["duration_policy"] == "fixed_only"
    assert kick["tiers_supported"] is False

    voting = body["settings"]["voting"]
    assert voting["scope"] == "chat"
    assert voting["chat_id"] == CHAT_ID
    assert voting["can_access_chat"] is True
    assert voting["can_edit_param"] is True


def test_admin_voting_update_writes_hot_keys_and_rejects_empty(monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        assert client.post(
            "/api/shop/admin/settings/voting",
            headers=headers(USER_ID),
            json={"poll_seconds": 60}).status_code == 403
        resp = client.post(
            "/api/shop/admin/settings/voting", headers=headers(ADMIN_ID, chat_id=None),
            json={"poll_seconds": 120, "session_ttl_seconds": 900})
        assert resp.status_code == 200, resp.text
        assert "quorum" not in resp.json()["voting"]
        assert "quorum" not in resp.json()["voting"].get("defaults", {})
        assert "quorum_min" not in resp.json()["voting"].get("limits", {})
        written = set(cache.written)
        assert ("shop.votes.poll_seconds", 120, "limits") in written
        assert ("shop.votes.session_ttl_seconds", 900, "limits") in written
        assert not any(key == "shop.votes.quorum" for key, _v, _c in written)
        assert client.post(
            "/api/shop/admin/settings/voting", headers=headers(ADMIN_ID, chat_id=None),
            json={}).status_code == 422
        # A removed quorum knob is rejected, not silently accepted.
        assert client.post(
            "/api/shop/admin/settings/voting", headers=headers(ADMIN_ID, chat_id=None),
            json={"quorum": 2}).status_code == 422

    no_pg = _Harness()
    with _admin_client(monkeypatch, no_pg, _Cache()) as client:
        assert client.post(
            "/api/shop/admin/settings/voting", headers=headers(ADMIN_ID, chat_id=None),
            json={"poll_seconds": 60}).status_code == 503


def test_admin_menu_behavior_defaults_and_scoped_save(monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        body = client.get("/api/shop/admin/menu-behavior",
                          headers=headers(ADMIN_ID, chat_id=None)).json()
        assert body["ok"] is True and body["available"] is True
        assert body["scope"] == "global" and body["chat_id"] is None
        assert body["tier_wait_seconds"] == 30
        assert body["idle_ttl_seconds"] == 120
        assert body["defaults"] == {
            "shop.panel.tier_wait_seconds": 30,
            "shop.panel.idle_ttl_seconds": 120,
        }

        assert client.post(
            "/api/shop/admin/menu-behavior",
            headers=headers(USER_ID), json={"tier_wait_seconds": 20}
        ).status_code == 403
        resp = client.post(
            "/api/shop/admin/menu-behavior",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"tier_wait_seconds": 45, "idle_ttl_seconds": 300})
        assert resp.status_code == 200, resp.text
        assert resp.json()["tier_wait_seconds"] == 45
        assert resp.json()["idle_ttl_seconds"] == 300
        written = set(cache.written)
        assert ("shop.panel.tier_wait_seconds", 45, "limits") in written
        assert ("shop.panel.idle_ttl_seconds", 300, "limits") in written
        assert client.post(
            "/api/shop/admin/menu-behavior",
            headers=headers(ADMIN_ID, chat_id=None),
            json={}).status_code == 422

        # Chat scope may inherit the global values again; the write seam is
        # the same canonical chat_params path as every other shop setting.
        removed: list[frozenset] = []

        async def _capture_write(request, user, chat_id, items, **kwargs):
            assert [key for key, _v, _c in items] == []
            removed.append(kwargs.get("removed"))

        monkeypatch.setattr("web.api.shop._write_scope_items",
                            _capture_write)
        inherit = client.post(
            "/api/shop/admin/menu-behavior", headers=headers(ADMIN_ID),
            json={"mode": "inherit"})
        assert inherit.status_code == 200, inherit.text
        assert removed == [frozenset({
            "shop.panel.tier_wait_seconds",
            "shop.panel.idle_ttl_seconds",
        })]


def test_admin_menu_behavior_chat_scope_isolated(monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    chat_a, chat_b = -100111, -100222
    scoped = {
        chat_a: {"shop.panel.tier_wait_seconds": 31,
                 "shop.panel.idle_ttl_seconds": 91},
        chat_b: {"shop.panel.tier_wait_seconds": 32,
                 "shop.panel.idle_ttl_seconds": 92},
    }

    async def _chat_params(chat_id, **kwargs):
        return {"overrides": dict(scoped.get(int(chat_id), {}))}

    monkeypatch.setattr("services.chat_params.get_all_chat_params",
                        _chat_params)
    with _admin_client(monkeypatch, h, cache) as client:
        body_a = client.get(
            "/api/shop/admin/menu-behavior",
            headers=headers(ADMIN_ID, chat_id=chat_a)).json()
        body_b = client.get(
            "/api/shop/admin/menu-behavior",
            headers=headers(ADMIN_ID, chat_id=chat_b)).json()
        assert (body_a["chat_id"], body_a["tier_wait_seconds"],
                body_a["idle_ttl_seconds"]) == (chat_a, 31, 91)
        assert (body_b["chat_id"], body_b["tier_wait_seconds"],
                body_b["idle_ttl_seconds"]) == (chat_b, 32, 92)

        written: list[dict] = []

        async def _capture_write(request, user, chat_id, items, **kwargs):
            written.append({"chat_id": chat_id,
                            "keys": [key for key, _v, _c in items]})

        monkeypatch.setattr("web.api.shop._write_scope_items",
                            _capture_write)
        resp = client.post(
            "/api/shop/admin/menu-behavior",
            headers=headers(ADMIN_ID, chat_id=chat_b),
            json={"tier_wait_seconds": 44, "idle_ttl_seconds": 144})
        assert resp.status_code == 200, resp.text
        assert written == [{
            "chat_id": chat_b,
            "keys": ["shop.panel.tier_wait_seconds",
                     "shop.panel.idle_ttl_seconds"],
        }]


def test_admin_overview_exposes_real_voting_and_native_panel(harness):
    body = harness.get("/api/shop/admin/overview",
                       headers=headers(ADMIN_ID)).json()
    voting = body["settings"]["voting"]
    assert voting["available"] is True
    assert voting["poll_seconds"] >= 5
    # NEW voting config no longer exposes quorum/threshold/turnout knobs.
    assert "quorum" not in voting
    assert "quorum" not in voting.get("defaults", {})
    assert "quorum_min" not in voting.get("limits", {})
    assert "adaptive_quorum" not in voting
    assert "shop.votes.timers" in voting["note"]
    assert "legacy" in voting["note"].lower()
    assert "native_panel" in body["settings"]
    assert "available" in body["settings"]["native_panel"]
    assert body["settings"]["inheritance"]["catalog_scope"] == "chat"
    # No control DB in this harness: actions stay honestly unavailable.
    assert body["actions_available"] is False


def test_balance_reports_real_credits_and_requires_chat(monkeypatch):
    h = _Harness()

    async def fake_summary(*, user_id, chat_id):
        return {
            "available": True, "paid_available": 4, "free_limit": 2,
            "free_used": 1, "free_remaining": 1, "pack_size": 3,
            "price_state": "configured", "price_xtr": 25,
            "price_label": "25 ★", "sales_enabled": True,
            "can_purchase": True,
        }

    monkeypatch.setattr(h.service, "image_credits_summary", fake_summary)
    with _admin_client(monkeypatch, h) as client:
        resp = client.get("/api/shop/balance", headers=headers(USER_ID))
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["credits"] == 4
        assert body["credits_available"] is True
        assert body["free"]["status"] == "available"
        assert body["free"]["remaining"] == 1
        assert body["packages"]["size"] == 3
        assert body["packages"]["price_xtr"] == 25

        no_chat = client.get("/api/shop/balance",
                             headers=headers(USER_ID, chat_id=None)).json()
        assert no_chat["free"]["status"] == "chat_required"
        assert no_chat["credits_available"] is False


def test_balance_without_ledger_is_honest_not_zero(monkeypatch):
    h = _Harness()

    async def unavailable_summary(*, user_id, chat_id):
        return {"available": False}

    monkeypatch.setattr(h.service, "image_credits_summary",
                        unavailable_summary)
    with _admin_client(monkeypatch, h) as client:
        body = client.get("/api/shop/balance", headers=headers(USER_ID)).json()
    assert body["credits"] is None
    assert body["credits_available"] is False
    assert body["note"]


_TINY_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII=")


def test_admin_avatar_upload_validation_and_reference(monkeypatch, tmp_path):
    from services import shop_avatar

    monkeypatch.setattr(shop_avatar, "avatar_asset_dir", lambda: tmp_path)
    h = _Harness()
    with _admin_client(monkeypatch, h) as client:
        assert client.post(
            "/api/shop/admin/avatar/upload", headers=headers(USER_ID),
            json={"filename": "a.png", "mime": "image/png",
                  "data_base64": _TINY_PNG_B64}).status_code == 403
        resp = client.post(
            "/api/shop/admin/avatar/upload", headers=headers(ADMIN_ID),
            json={"filename": "a.png", "mime": "image/png",
                  "data_base64": _TINY_PNG_B64})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["asset_id"].startswith("avat_")
        assert body["target"]["asset_id"] == body["asset_id"]
        assert body["target"]["description"] == "a.png"
        assert body["note"] == ("Изображение сохранено. Его можно использовать "
                                "при запуске смены аватара.")
        assert "asset_id" not in body["note"]
        assert (tmp_path / (body["asset_id"] + ".png")).exists()

        bad = client.post(
            "/api/shop/admin/avatar/upload", headers=headers(ADMIN_ID),
            json={"filename": "a.png", "mime": "image/png",
                  "data_base64": "bm90LWFuLWltYWdl"})
        assert bad.status_code == 422
        assert "JPEG" in bad.text or "PNG" in bad.text or "изображ" in bad.text.lower()

def test_admin_directive_and_vote_cancel_dispatch(monkeypatch):
    """Admin cancel wiring: auth, dispatch and 404/409 mapping."""
    from services import action_grants as grants_mod
    import handlers.shop_votes as shop_votes_handler

    h = _Harness()
    sentinel = object()
    calls = {}

    async def fake_cancel_directive(db, directive_id, **kwargs):
        calls["directive"] = (db, directive_id, kwargs)
        return types.SimpleNamespace(ok=True, reason_code="")

    async def task_directive(db, directive_id):
        # The cancel path reads the row first to pick the owning effect; a
        # generic task directive still goes through the directive engine.
        return types.SimpleNamespace(
            directive_id=directive_id, chat_id=None, order_id=None,
            state="active", targets={"kind": "task"})

    monkeypatch.setattr("services.managed_directives.cancel_directive",
                        fake_cancel_directive)
    monkeypatch.setattr("services.managed_directives.get_directive",
                        task_directive)
    monkeypatch.setattr(grants_mod, "get_control_db", lambda: sentinel)

    class Lifecycle:
        async def cancel(self, vote_id, *, actor_user_id, admin=False,
                         reason=""):
            calls["vote"] = (vote_id, actor_user_id, admin, reason)
            return types.SimpleNamespace(ok=True, refunded=False)

    monkeypatch.setattr(shop_votes_handler, "get_shop_lifecycle",
                        lambda: Lifecycle())

    with _admin_client(monkeypatch, h) as client:
        assert client.post(
            "/api/shop/admin/directives/d1/cancel",
            headers=headers(USER_ID)).status_code == 403
        resp = client.post(
            "/api/shop/admin/directives/d1/cancel",
            headers=headers(ADMIN_ID))
        assert resp.status_code == 200, resp.text
        db, directive_id, kwargs = calls["directive"]
        assert db is sentinel
        assert directive_id == "d1"
        assert kwargs["actor_user_id"] == ADMIN_ID
        assert kwargs["actor_source"] == "admin"

        assert client.post(
            "/api/shop/admin/votes/v1/cancel",
            headers=headers(USER_ID)).status_code == 403
        resp = client.post(
            "/api/shop/admin/votes/v1/cancel", headers=headers(ADMIN_ID))
        assert resp.status_code == 200, resp.text
        vote_id, actor, admin, reason = calls["vote"]
        assert (vote_id, actor, admin) == ("v1", ADMIN_ID, True)
        assert reason == "admin_cancel"

    # Not-found mapping reaches the client as 404, not a 500.
    async def missing_directive(*_args, **_kwargs):
        return None

    class MissingLifecycle:
        async def cancel(self, *args, **kwargs):
            return types.SimpleNamespace(ok=False, reason="not_found")

    monkeypatch.setattr("services.managed_directives.get_directive",
                        missing_directive)
    monkeypatch.setattr(shop_votes_handler, "get_shop_lifecycle",
                        lambda: MissingLifecycle())
    with _admin_client(monkeypatch, h) as client:
        assert client.post(
            "/api/shop/admin/directives/nope/cancel",
            headers=headers(ADMIN_ID)).status_code == 404
        assert client.post(
            "/api/shop/admin/votes/nope/cancel",
            headers=headers(ADMIN_ID)).status_code == 404

# ---------------------------------------------------------------------------
# SHOP-DYNAMIC-CATALOG-CORE-01 (owner P0 2026-12-05)
# ---------------------------------------------------------------------------

class _VoteProvider:
    """Controllable real-service vote readiness (not a static payload flag)."""

    def __init__(self, ready: bool) -> None:
        self.ready = ready

    def __call__(self, order):
        return _provider(order)

    async def vote_ready(self, chat_id):
        return self.ready


def _dynamic_catalog_values() -> dict:
    return {
        "shop.products.personality.tiers": [
            {"tier_id": "tier-hour", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 10, "order": 0},
            {"tier_id": "tier-six", "name": "Шесть часов", "duration_seconds": 21600,
             "price_xtr": 25, "order": 1},
            {"tier_id": "tier-forever", "name": "Навсегда", "indefinite": True,
             "price_xtr": 100, "order": 2},
        ],
        "shop.products.avatar.tiers": [
            {"tier_id": "avatar-hour", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 5, "order": 0},
        ],
        "shop.products.moderation.tiers": [
            {"tier_id": "mod-hour", "name": "Перевести дух", "duration_seconds": 3600,
             "price_xtr": 250, "order": 0},
            {"tier_id": "mod-forever", "name": "Навсегда", "indefinite": True,
             "price_xtr": 0, "order": 1},
        ],
        "shop.products.personality_vote.price_xtr": 4,
    }


def test_catalog_payload_has_canonical_tiers_and_consistent_vote_availability(
        monkeypatch):
    values = _dynamic_catalog_values()
    h = _Harness(provider=_VoteProvider(False),
                 catalog=ShopCatalog(settings=MappingSettings(values)))
    with _admin_client(monkeypatch, h) as client:
        body = client.get("/api/shop/catalog", headers=headers(USER_ID)).json()
        assert body["catalog_version"]
        products = {p["key"]: p for p in body["products"]}
        personality = products["personality"]
        assert [t["tier_id"] for t in personality["tiers"]] == [
            "tier-hour", "tier-six", "tier-forever"]
        assert [t["name"] for t in personality["tiers"]] == [
            "Час", "Шесть часов", "Навсегда"]
        assert personality["tiers"][2]["indefinite"] is True
        assert personality["tiers"][2]["duration_seconds"] is None
        assert personality["tiers"][2]["available"] is False
        assert personality["tiers"][2]["unavailable_reason"] == (
            "indefinite_unsupported")
        assert personality["tiers"][0]["available"] is True
        assert personality["tiers"][1]["price_xtr"] == 25
        # Product-level and action-level availability share the real vote
        # readiness and expose the typed reason, not a static phrase.
        moderation = products["moderation"]
        assert moderation["availability"]["vote_ready"] is False
        assert "vote_unavailable" in moderation["availability"]["reasons"]
        admin_body = client.get("/api/shop/admin/overview",
                                headers=headers(ADMIN_ID)).json()
        admin_moderation = {p["key"]: p for p in admin_body["products"]}[
            "moderation"]
        assert admin_moderation["availability"]["vote_ready"] is False
        for action in admin_moderation["actions"]:
            assert action["availability"]["voting"]["required"] is True
            assert action["availability"]["vote_ready"] is False
            assert "vote_unavailable" in action["availability"]["reasons"]


def test_catalog_payload_reports_vote_ready_when_capability_present(monkeypatch):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    h = _Harness(provider=_VoteProvider(True))
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app()) as client:
        body = client.get("/api/shop/catalog", headers=headers(USER_ID)).json()
        products = {p["key"]: p for p in body["products"]}
        assert products["moderation"]["availability"]["vote_ready"] is True
        assert "vote_unavailable" not in products["moderation"][
            "availability"]["reasons"]


def test_checkout_cas_rejects_stale_and_forged_requests_without_charge(
        monkeypatch):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    values = _dynamic_catalog_values()
    catalog = ShopCatalog(settings=MappingSettings(values))
    h = _Harness(catalog=catalog)
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    store = h.service.orders.store
    with TestClient(h.app()) as client:
        snapshot = client.get("/api/shop/catalog",
                              headers=headers(USER_ID)).json()
        version = snapshot["catalog_version"]
        personality = {p["key"]: p for p in snapshot["products"]}[
            "personality"]
        before = len(store.list_by_user(USER_ID))
        target = {"text": "временная личность"}

        stale = client.post("/api/shop/checkout", headers=headers(USER_ID),
                            json={"product_key": "personality",
                                  "tier_id": "tier-hour",
                                  "target": target,
                                  "catalog_version": "stale-version"})
        assert stale.status_code == 409, stale.text
        assert stale.json()["detail"]["code"] == "catalog_version_conflict"
        assert len(store.list_by_user(USER_ID)) == before

        forged = client.post("/api/shop/checkout", headers=headers(USER_ID),
                             json={"product_key": "personality",
                                   "tier_id": "tier-does-not-exist",
                                   "target": target,
                                   "catalog_version": version})
        assert forged.status_code == 409, forged.text
        assert forged.json()["detail"]["code"] == "tier_not_found"
        assert len(store.list_by_user(USER_ID)) == before

        good = client.post("/api/shop/checkout", headers=headers(USER_ID),
                           json={"product_key": "personality",
                                 "tier_id": "tier-six",
                                 "target": target,
                                 "catalog_version": version})
        # The tier price is frozen from the same snapshot the CAS checked.
        assert good.status_code == 200, good.text
        good_body = good.json()
        assert good_body["status"] == "invoice_created", good_body
        assert good_body["amount_xtr"] == 25
        after_good = len(store.list_by_user(USER_ID))
        assert after_good == before + 1

        # A commercial edit bumps catalog_version; replaying the confirmed
        # request now fails closed and creates no second order/charge.
        values["shop.products.personality.tiers"][1]["price_xtr"] = 999
        replay = client.post("/api/shop/checkout", headers=headers(USER_ID),
                             json={"product_key": "personality",
                                   "tier_id": "tier-six",
                                   "target": target,
                                   "catalog_version": version})
        assert replay.status_code == 409, replay.text
        assert replay.json()["detail"]["code"] == "catalog_version_conflict"
        assert len(store.list_by_user(USER_ID)) == after_good


def test_checkout_cas_enforces_expected_updated_at_and_revision(monkeypatch):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    values = _dynamic_catalog_values()
    catalog = ShopCatalog(settings=MappingSettings(values))
    h = _Harness(catalog=catalog)
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app()) as client:
        snapshot = client.get("/api/shop/catalog",
                              headers=headers(USER_ID)).json()
        version = snapshot["catalog_version"]
        personality = {p["key"]: p for p in snapshot["products"]}[
            "personality"]
        target = {"text": "временная личность"}
        bad_updated = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality", "tier_id": "tier-hour",
                  "target": target, "catalog_version": version,
                  "expected_updated_at": "2026-01-01T00:00:00"})
        assert bad_updated.status_code == 409
        assert bad_updated.json()["detail"]["code"] == "config_conflict"
        bad_rev = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality", "tier_id": "tier-hour",
                  "target": target, "catalog_version": version,
                  "expected_config_revision": "not-the-revision"})
        assert bad_rev.status_code == 409
        assert bad_rev.json()["detail"]["code"] == "config_revision_conflict"
        # Sanity: the payload revision actually matches the catalog.
        effective = catalog.effective(ProductKey.PERSONALITY)
        ok = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality", "tier_id": "tier-hour",
                  "target": target, "catalog_version": version,
                  "expected_config_revision": effective.revision})
        assert ok.status_code == 200, ok.text
        assert ok.json()["amount_xtr"] == 10


def test_catalog_payload_exposes_r9_cas_tokens_and_enforces_them(monkeypatch):
    values = _dynamic_catalog_values()
    scope = ShopScope(
        chat_id=CHAT_ID, root={"overrides": dict(values)},
        updated_at="2026-12-05T05:05:05Z", available=True, source="chat")
    catalog = ShopCatalog(scope=scope, settings=MappingSettings(values))
    h = _Harness(catalog=catalog)
    with _admin_client(monkeypatch, h) as client:
        snapshot = client.get(
            "/api/shop/catalog", headers=headers(USER_ID)).json()
        personality = {p["key"]: p for p in snapshot["products"]}["personality"]
        effective = catalog.effective(ProductKey.PERSONALITY)
        # The r9 client sends these two CAS tokens; both must be visible and
        # match what the checkout endpoint compares.
        assert personality["revision"] == effective.revision
        assert personality["config_revision"] == effective.revision
        assert personality["updated_at"] == scope.updated_at
        assert snapshot["updated_at"] == scope.updated_at
        overview = client.get(
            "/api/shop/admin/overview", headers=headers(ADMIN_ID)).json()
        assert overview["scope"]["updated_at"] == scope.updated_at
        assert overview["catalog_version"] == snapshot["catalog_version"]

        target = {"text": "временная личность"}
        good = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality", "tier_id": "tier-hour",
                  "target": target,
                  "catalog_version": snapshot["catalog_version"],
                  "expected_config_revision": personality["revision"],
                  "expected_updated_at": personality["updated_at"]})
        assert good.status_code == 200, good.text
        body = good.json()
        assert body["amount_xtr"] == 10
        # Checkout also emits the selected stable id in both spellings.
        assert body["tier_id"] == "tier-hour"
        assert body["tier"]["id"] == body["tier"]["tier_id"] == "tier-hour"

        stale = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality", "tier_id": "tier-hour",
                  "target": target,
                  "catalog_version": snapshot["catalog_version"],
                  "expected_config_revision": personality["revision"],
                  "expected_updated_at": "2020-01-01T00:00:00Z"})
        assert stale.status_code == 409, stale.text
        assert stale.json()["detail"]["code"] == "config_conflict"
        forged = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality", "tier_id": "tier-hour",
                  "target": target,
                  "catalog_version": snapshot["catalog_version"],
                  "expected_config_revision": "not-the-revision"})
        assert forged.status_code == 409, forged.text
        assert forged.json()["detail"]["code"] == "config_revision_conflict"


def test_r9_shaped_tier_payload_round_trips_stable_ids(monkeypatch):
    # Exact write shape of the accepted r9 editor (web/app.js b79d2da7,
    # shopAdminCanonicalTiers): rows carry ``id`` (not tier_id), plus
    # name/label/description/indefinite/inherit/price/free/enabled/order.
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    r9_tiers = [
        {"id": "r9-a", "name": "Первый", "label": "Первый",
         "description": "", "duration_seconds": 3600, "indefinite": False,
         "inherit": False, "price_xtr": 10, "free": False,
         "enabled": True, "order": 0},
        {"id": "r9-b", "name": "Второй", "label": "Второй",
         "description": "", "duration_seconds": 7200, "indefinite": False,
         "inherit": False, "price_xtr": 0, "free": True,
         "enabled": True, "order": 1},
    ]
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"mode": "set", "pricing": {"mode": "tiers"},
                  "tiers": r9_tiers})
        assert resp.status_code == 200, resp.text
        written = [value for (key, value, _cat) in cache.written
                   if key == "shop.products.personality.tiers"][-1]
        assert [row["tier_id"] for row in written] == ["r9-a", "r9-b"]
        assert [row["id"] for row in written] == ["r9-a", "r9-b"]
        assert [row["name"] for row in written] == ["Первый", "Второй"]
        # Reload exactly what was saved: the ids must be byte-identical to the
        # r9 payload, not regenerated from duration/order.
        reloaded = ShopCatalog(settings=MappingSettings({
            "shop.products.personality.pricing_mode": "tiers",
            "shop.products.personality.tiers": written,
        })).effective(ProductKey.PERSONALITY)
        assert [tier.tier_id for tier in reloaded.tiers] == ["r9-a", "r9-b"]
        assert [tier.as_payload()["id"] for tier in reloaded.tiers] == [
            "r9-a", "r9-b"]

        # The read shape the r9 client consumes exposes both spellings with the
        # same value, so its serverId is populated and checkout can send it.
        body = client.get("/api/shop/catalog",
                          headers=headers(USER_ID, chat_id=None)).json()
        personality = {p["key"]: p for p in body["products"]}["personality"]
        for row in personality["tiers"]:
            assert row["id"] == row["tier_id"]


def test_inherit_tier_rows_are_inherit_in_chat_and_invalid_global():
    from fastapi import HTTPException
    from web.api.shop import CatalogUpdateRequest, _pricing_write_plan

    spec = PRODUCT_SPECS[ProductKey.PERSONALITY]
    inherit_row = {"id": "x", "inherit": True, "price_xtr": None,
                   "duration_seconds": None, "indefinite": False,
                   "enabled": True, "order": 0}
    body = CatalogUpdateRequest(mode="set", pricing={"mode": "tiers"},
                                tiers=[inherit_row])
    # A chat-scope unchanged inherited list means "keep inheriting": remove the
    # local pricing unit instead of rejecting it with 422.
    items, removed = _pricing_write_plan(spec, body, chat_id=-100)
    written_keys = [key for key, _value, _cat in items]
    assert "shop.products.personality.pricing_mode" not in written_keys
    assert "shop.products.personality.tiers" not in written_keys
    assert "shop.products.personality.pricing_mode" in removed
    assert "shop.products.personality.tiers" in removed
    # The global scope has no parent, so an inherited row is invalid there.
    with pytest.raises(HTTPException) as global_exc:
        _pricing_write_plan(spec, body, chat_id=None)
    assert global_exc.value.status_code == 422
    # Mixed inherited + concrete rows are ambiguous and fail closed.
    mixed = CatalogUpdateRequest(
        mode="set", pricing={"mode": "tiers"},
        tiers=[inherit_row,
               {"id": "y", "name": "Y", "duration_seconds": 3600,
                "price_xtr": 5, "order": 1}])
    with pytest.raises(HTTPException) as mixed_exc:
        _pricing_write_plan(spec, mixed, chat_id=-100)
    assert mixed_exc.value.status_code == 422


def test_configured_price_is_paid_uses_the_selected_tier():
    from web.api.shop import _configured_price_is_paid

    values = {
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "free-hour", "duration_seconds": 3600,
             "price_xtr": 0, "order": 0},
            {"tier_id": "paid-two", "duration_seconds": 7200,
             "price_xtr": 10, "order": 1},
            {"tier_id": "forever-free", "indefinite": True,
             "price_xtr": 0, "order": 2},
        ],
    }
    catalog = ShopCatalog(settings=MappingSettings(values))
    # A free finite tier is not "paid" just because another tier is paid.
    assert _configured_price_is_paid(
        catalog, "personality", 3600, "free-hour") is False
    assert _configured_price_is_paid(
        catalog, "personality", 7200, "paid-two") is True
    # A free indefinite tier is not closed as paid by the paid default.
    assert _configured_price_is_paid(
        catalog, "personality", None, "forever-free") is False


def test_admin_dynamic_tier_add_edit_disable_delete_reorder_persists(monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        def written_tiers():
            values = [value for (key, value, _cat) in cache.written
                      if key == "shop.products.personality.tiers"]
            return values[-1]

        add = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing_mode": "tiers", "tiers": [
                {"tier_id": "a", "name": "Первый", "duration_seconds": 3600,
                 "price_xtr": 10, "order": 0},
                {"tier_id": "b", "name": "Второй", "duration_seconds": 7200,
                 "price_xtr": 0, "order": 1},
            ]})
        assert add.status_code == 200, add.text
        rows = written_tiers()
        assert [row["tier_id"] for row in rows] == ["a", "b"]
        assert [row["order"] for row in rows] == [0, 1]
        assert [row["name"] for row in rows] == ["Первый", "Второй"]
        assert rows[1]["free"] is True

        cache.written.clear()
        edit = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing_mode": "tiers", "tiers": [
                {"tier_id": "b", "name": "Второй плюс",
                 "duration_seconds": 7200, "price_xtr": 5, "order": 0},
                {"tier_id": "a", "name": "Первый", "duration_seconds": 3600,
                 "price_xtr": 10, "order": 1, "enabled": False},
            ]})
        assert edit.status_code == 200, edit.text
        rows = written_tiers()
        assert [row["tier_id"] for row in rows] == ["b", "a"]
        assert rows[0]["name"] == "Второй плюс"
        assert rows[0]["price_xtr"] == 5
        assert rows[1]["enabled"] is False

        cache.written.clear()
        delete = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing_mode": "tiers", "tiers": [
                {"tier_id": "a", "name": "Первый", "duration_seconds": 3600,
                 "price_xtr": 10, "order": 0},
            ]})
        assert delete.status_code == 200, delete.text
        rows = written_tiers()
        assert [row["tier_id"] for row in rows] == ["a"]


def test_admin_tier_rejects_duplicate_stable_id(monkeypatch):
    cache = _Cache()
    cache.pg_available = True
    h = _Harness()
    with _admin_client(monkeypatch, h, cache) as client:
        resp = client.post(
            "/api/shop/admin/catalog/personality",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"pricing_mode": "tiers", "tiers": [
                {"tier_id": "a", "duration_seconds": 3600, "price_xtr": 10},
                {"tier_id": "a", "duration_seconds": 7200, "price_xtr": 20},
            ]})
        assert resp.status_code == 422, resp.text


# ── VOTING-TIMERS-ADMIN-UI-01: canonical timers/admin vote endpoints ──────
CHAT_TIMERS = {
    "mute": {"ranges": [[7200, 480], [None, 900]], "indefinite": 1200},
    "one_off": {"kick": 123},
}


def test_admin_vote_timers_read_is_canonical_and_has_no_quorum(monkeypatch):
    from services import shop_votes as vote_svc
    h = _Harness()
    with _admin_client(monkeypatch, h) as client:
        async def _raw(request, chat_id):
            return None, None, None
        async def _titles(ids):
            return {CHAT_ID: "Тестовая"}
        monkeypatch.setattr("web.api.shop._vote_timer_raw", _raw)
        monkeypatch.setattr("web.api.shop._chat_titles", _titles)
        resp = client.get("/api/shop/admin/vote-timers", headers=headers(ADMIN_ID))
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["ok"] is True and body["available"] is True
        assert body["scope"] == "chat" and body["chat_id"] == CHAT_ID
        assert body["inherited"] is True
        assert body["can_edit"] is True
        actions = {a["action"]: a for a in body["actions"]}
        assert set(vote_svc.TIMER_LONG_ACTIONS) <= set(actions)
        assert set(vote_svc.TIMER_ONE_OFF_ACTIONS) <= set(actions)
        assert set(vote_svc.TIMER_REVERSE_ACTIONS) <= set(actions)
        mute = actions["mute"]
        assert mute["kind"] == "long"
        assert mute["inherited"] is True
        assert mute["ranges"] == vote_svc.DEFAULT_TIMER_RANGES["mute"]["ranges"]
        assert mute["indefinite"] == vote_svc.DEFAULT_TIMER_RANGES[
            "mute"]["indefinite"]
        assert mute["label"] == "Мут"
        assert actions["kick"]["kind"] == "one_off"
        assert actions["kick"]["vote_seconds"] == vote_svc.DEFAULT_ONE_OFF_TIMERS[
            "kick"]
        assert actions["unban"]["kind"] == "reverse"
        # The removed policy entities are never part of the timers payload.
        flattened = json.dumps(body, ensure_ascii=False).lower()
        for forbidden in ("quorum", "threshold", "turnout", "adaptive"):
            assert forbidden not in flattened
        assert body["preview"], "preview samples use the real resolver"
        assert body["raw"] == {"global": None, "chat": None}


def test_admin_vote_timers_chat_override_is_distinct(monkeypatch):
    h = _Harness()
    with _admin_client(monkeypatch, h) as client:
        async def _raw(request, chat_id):
            return None, CHAT_TIMERS, "rev1"
        async def _titles(ids):
            return {CHAT_ID: "Тестовая"}
        monkeypatch.setattr("web.api.shop._vote_timer_raw", _raw)
        monkeypatch.setattr("web.api.shop._chat_titles", _titles)
        body = client.get("/api/shop/admin/vote-timers",
                          headers=headers(ADMIN_ID)).json()
        assert body["inherited"] is False
        assert body["updated_at"] == "rev1"
        actions = {a["action"]: a for a in body["actions"]}
        assert actions["mute"]["ranges"] == CHAT_TIMERS["mute"]["ranges"]
        assert actions["mute"]["inherited"] is False
        assert actions["kick"]["vote_seconds"] == 123
        assert actions["kick"]["inherited"] is False
        assert actions["ban"]["inherited"] is True


def test_admin_vote_timers_save_validates_and_writes_only_header_scope(
        monkeypatch):
    h = _Harness()
    cache = _Cache()
    cache.pg_available = True
    with _admin_client(monkeypatch, h, cache) as client:
        async def _raw(request, chat_id):
            return None, None, None
        async def _titles(ids):
            return {CHAT_ID: "Тестовая"}
        writes = []

        async def _write(request, user, chat_id, items, **kwargs):
            writes.append({"chat_id": chat_id,
                           "items": [(k, v, c) for k, v, c in items],
                           "removed": kwargs.get("removed")})

        monkeypatch.setattr("web.api.shop._vote_timer_raw", _raw)
        monkeypatch.setattr("web.api.shop._chat_titles", _titles)
        monkeypatch.setattr("web.api.shop._write_scope_items", _write)

        # Gap/duplicate/indefinite rules are rejected by the canonical
        # validator with a typed, Russian field-level message.
        bad = client.post("/api/shop/admin/vote-timers",
                          headers=headers(ADMIN_ID),
                          json={"timers": {
                              "mute": {"ranges": [[3600, 600], [3600, 900],
                                                  [None, 1200]],
                                       "indefinite": 1200},
                          }})
        assert bad.status_code == 422, bad.text
        detail = bad.json()["detail"]
        assert detail["code"] == "timer_invalid"
        assert "возрастать" in detail["message"]
        assert not writes

        # Whole-table save lands in the header chat, with every canonical key.
        ok = client.post("/api/shop/admin/vote-timers",
                         headers=headers(ADMIN_ID),
                         json={"timers": CHAT_TIMERS,
                               "expected_updated_at": "rev1"})
        assert ok.status_code == 200, ok.text
        assert len(writes) == 1
        assert writes[0]["chat_id"] == CHAT_ID
        key, value, category = writes[0]["items"][0]
        assert key == "shop.votes.timers"
        assert category == "limits"
        assert value["mute"]["ranges"] == [[7200, 480], [None, 900]]
        assert value["one_off"] == {"kick": 123}
        assert ok.json()["saved_action"] == ""

        # Restore-inheritance is a delete of the chat override, not a write
        # of defaults into the chat.
        writes.clear()
        inherit = client.post("/api/shop/admin/vote-timers",
                              headers=headers(ADMIN_ID),
                              json={"mode": "inherit"})
        assert inherit.status_code == 200, inherit.text
        assert writes and writes[0]["items"] == []
        assert writes[0]["removed"] == frozenset({"shop.votes.timers"})
        # Global scope has no parent and cannot inherit.
        assert client.post(
            "/api/shop/admin/vote-timers",
            headers=headers(ADMIN_ID, chat_id=None),
            json={"mode": "inherit"}).status_code == 422


def test_admin_vote_timer_preview_uses_server_resolver(monkeypatch):
    h = _Harness()
    with _admin_client(monkeypatch, h) as client:
        async def _raw(request, chat_id):
            return None, CHAT_TIMERS, None
        monkeypatch.setattr("web.api.shop._vote_timer_raw", _raw)
        resp = client.post("/api/shop/admin/vote-timers/preview",
                           headers=headers(ADMIN_ID),
                           json={"action": "mute", "effect_seconds": 7201,
                                 "ranges": CHAT_TIMERS["mute"]["ranges"],
                                 "indefinite_seconds": 1200})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        from services import shop_votes as vote_svc
        expected = vote_svc.preview_vote_timer(
            "mute", effect_seconds=7201, chat_timers=CHAT_TIMERS)
        assert body["vote_seconds"] == expected == 900
        assert body["vote_label"] == "15 мин"
        assert body["source"] == "chat"
        assert body["matched_range"]["max_effect_seconds"] is None
        assert body["matched_range"]["index"] == 1
        assert body["used_draft"] is True
        assert "quorum" not in body


def test_admin_votes_and_history_use_durable_store(monkeypatch, tmp_path):
    from services import shop_votes as vote_svc
    import handlers.shop_votes as handlers_votes

    store = vote_svc.ShopVoteStore(str(tmp_path / "votes.db"))
    try:
        now = int(time.time())
        open_vote = vote_svc.VoteRecord(
            vote_id="v-open", kind="moderation", order_id="o-open",
            grant_id="", chat_id=CHAT_ID, scope_key=f"chat:{CHAT_ID}",
            buyer_user_id=USER_ID, revision=1, state=vote_svc.VOTE_OPEN,
            intent={"capability": "mute", "target_user_id": OTHER_ID,
                    "target_label": "@target", "duration_seconds": 3600},
            question="Замутить @target?", proposal_text="Замутить @target на час",
            poll_id="poll-1", message_id=555, closes_at=now + 600,
            created_at=now - 60, updated_at=now - 60)
        assert store.create(open_vote)
        assert store.record_ballot("v-open", USER_ID, (0,))
        assert store.record_ballot("v-open", OTHER_ID, (1,))
        done_vote = vote_svc.VoteRecord(
            vote_id="v-done", kind="moderation", order_id="o-done",
            grant_id="", chat_id=CHAT_ID, scope_key=f"chat:{CHAT_ID}",
            buyer_user_id=OTHER_ID, revision=1, state=vote_svc.VOTE_REJECTED,
            intent={"capability": "ban", "target_label": "@done",
                    "indefinite": True},
            question="Забанить?", proposal_text="Забанить навсегда",
            poll_id="poll-2", message_id=556, closes_at=now - 120,
            created_at=now - 3600, updated_at=now - 120,
            result={"yes": 1, "no": 3, "reason": "tie"})
        assert store.create(done_vote)
        lifecycle = types.SimpleNamespace(store=store)

        monkeypatch.setattr(handlers_votes, "get_shop_lifecycle", lambda: lifecycle)

        async def _names(ids):
            return {int(USER_ID): "@buyer", int(OTHER_ID): "@target"}
        async def _titles(ids):
            return {CHAT_ID: "Тестовая"}
        monkeypatch.setattr("web.api.shop._identity_labels", _names)
        monkeypatch.setattr("web.api.shop._chat_titles", _titles)
        h = _Harness()
        with _admin_client(monkeypatch, h) as client:
            active = client.get("/api/shop/admin/votes",
                                headers=headers(ADMIN_ID))
            assert active.status_code == 200, active.text
            payload = active.json()
            assert payload["available"] is True
            assert [i["vote_id"] for i in payload["items"]] == ["v-open"]
            item = payload["items"][0]
            assert item["votes_for"] == 1 and item["votes_against"] == 1
            assert item["action_label"] == "Мут"
            assert item["target_label"] == "target"
            assert item["initiator_label"] == "buyer"
            assert item["duration_label"] == "1 ч"
            assert item["chat_title"] == "Тестовая"
            assert item["poll_link"].endswith("/555")
            assert "quorum" not in json.dumps(item).lower()

            page = client.get(
                "/api/shop/admin/votes/history?limit=1&offset=0",
                headers=headers(ADMIN_ID)).json()
            assert page["available"] is True
            assert page["total"] == 2 and page["has_more"] is True
            assert page["items"][0]["vote_id"] == "v-open"
            assert page["items"][0]["outcome"] == "open"
            second = client.get(
                "/api/shop/admin/votes/history?limit=1&offset=1",
                headers=headers(ADMIN_ID)).json()
            assert second["items"][0]["vote_id"] == "v-done"
            assert second["items"][0]["outcome"] == "tie"
            assert second["has_more"] is False

            by_action = client.get(
                "/api/shop/admin/votes/history?action=ban",
                headers=headers(ADMIN_ID)).json()
            assert by_action["total"] == 1
            assert by_action["items"][0]["vote_id"] == "v-done"
            by_member = client.get(
                "/api/shop/admin/votes/history?member=" + str(OTHER_ID),
                headers=headers(ADMIN_ID)).json()
            assert by_member["total"] == 2
            by_text = client.get(
                "/api/shop/admin/votes/history?q=навсегда",
                headers=headers(ADMIN_ID)).json()
            assert by_text["total"] == 1
            assert by_text["items"][0]["vote_id"] == "v-done"
    finally:
        store.close()


def _avatar_web_harness(tmp_path, monkeypatch, *,
                        valid_file_id: str = "fid-valid"):
    """Real web harness with the real avatar owner installed.

    Only Telegram (create_invoice/download) and the profile port are faked;
    orders, catalog, invoice and the avatar asset/session stores are real.
    """
    import base64
    import io

    from services import shop_avatar
    from services.shop_avatar import (
        AvatarAssetStore,
        ProfilePhoto,
        SQLiteAvatarStore,
    )
    from services.shop_avatar_effect import AvatarPurchaseService

    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    png = base64.b64decode(_TINY_PNG_B64)
    h = _Harness()
    avatar_store = SQLiteAvatarStore(str(tmp_path / "avatar-web.db"))
    avatar_store.ensure_schema()
    assets = AvatarAssetStore(directory=tmp_path / "avatar-web-assets")

    class _Profile:
        async def current_photo(self, *, with_bytes=True):
            return ProfilePhoto(
                file_unique_id="web-base", file_id="fid-base",
                content=(png if with_bytes else b""), mime="image/png")

    avatar = AvatarPurchaseService(
        shop=h.service, store=avatar_store, assets=assets,
        profile=_Profile())
    h.service.set_checkout_preflight(avatar.preflight_order)
    h.service.set_checkout_abort(avatar.abandon_checkout)
    h.service.set_checkout_target_validator(avatar.validate_target)

    async def _download(file_id):
        if str(file_id) == valid_file_id:
            return io.BytesIO(png)
        raise RuntimeError("unknown file_id")

    h.bot.download = _download
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    monkeypatch.setattr(shop_avatar, "avatar_asset_dir",
                        lambda: assets.directory)
    return h, avatar_store, assets, png


def test_avatar_web_arbitrary_media_refused_before_order(tmp_path, monkeypatch):
    """D2: a non-empty id is not a resolved image; no order/invoice exists."""
    h, avatar_store, _assets, _png = _avatar_web_harness(tmp_path, monkeypatch)
    try:
        with TestClient(h.app()) as client:
            before = len(h.store.list_by_user(USER_ID))
            for name, target in [
                ("arbitrary file_id", {"file_id": "arbitrary-not-resolved"}),
                ("arbitrary asset_id", {"asset_id": "avat_missing"}),
                ("arbitrary media_ref", {"media_ref": {"ref_id": "missing"}}),
                ("description only", {"description": "avatar.png"}),
                ("avatar_name only", {"avatar_name": "avatar.png"}),
                ("avatar_name+mime", {"avatar_name": "avatar.png",
                                      "mime_type": "image/png"}),
            ]:
                resp = client.post(
                    "/api/shop/checkout", headers=headers(USER_ID),
                    json={"product_key": "avatar", "duration_seconds": 3600,
                          "target": target})
                assert resp.status_code == 200, (name, resp.text)
                body = resp.json()
                assert body.get("reason") == "avatar_image_required", (
                    name, body)
                assert "фотографию" in body["message"], (name, body)
                assert len(h.store.list_by_user(USER_ID)) == before, name
                assert h.bot.invoices == [], name
            rows = client.get("/api/shop/orders",
                              headers=headers(USER_ID)).json()
            assert rows["orders"] == []
    finally:
        avatar_store.close()


def test_avatar_web_without_preflight_refuses_before_invoice(harness):
    """D2: no installed preflight/validator means no invoice, not a fake one."""
    h = harness.harness
    resp = harness.post(
        "/api/shop/checkout", headers=headers(USER_ID),
        json={"product_key": "avatar", "duration_seconds": 3600,
              "target": {"file_id": "arbitrary-not-resolved"}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "offer_unavailable", body
    assert body.get("reason") == "avatar_unavailable", body
    assert h.service.orders.store.list_by_user(USER_ID) == []
    assert h.bot.invoices == []


def test_avatar_web_resolved_chat_media_creates_invoice(tmp_path, monkeypatch):
    """Valid chat media: the server resolves file_id before draft/quote."""
    h, avatar_store, _assets, _png = _avatar_web_harness(tmp_path, monkeypatch)
    try:
        with TestClient(h.app()) as client:
            resp = client.post(
                "/api/shop/checkout", headers=headers(USER_ID),
                json={"product_key": "avatar", "duration_seconds": 3600,
                      "target": {"file_id": "fid-valid", "origin": "sent"}})
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["status"] == "invoice_created", body
            assert body["amount_xtr"] == 5
            assert body["invoice_link"] == "https://t.me/$test-invoice"
            orders = h.store.list_by_user(USER_ID)
            assert len(orders) == 1
            assert orders[0].status is OrderStatus.AWAITING_PAYMENT
            assert len(h.bot.invoices) == 1
    finally:
        avatar_store.close()


def test_avatar_web_resolved_asset_creates_invoice(tmp_path, monkeypatch):
    """A server-stored asset (same rule as chat media) opens a real invoice."""
    h, avatar_store, assets, png = _avatar_web_harness(tmp_path, monkeypatch)
    try:
        import asyncio
        asset = asyncio.run(assets.save(
            None, chat_id=CHAT_ID, content=png, mime="image/png",
            kind="source", key="web-member"))
        with TestClient(h.app()) as client:
            resp = client.post(
                "/api/shop/checkout", headers=headers(USER_ID),
                json={"product_key": "avatar", "duration_seconds": 3600,
                      "target": {"asset_id": asset.asset_id}})
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["status"] == "invoice_created", body
            assert len(h.store.list_by_user(USER_ID)) == 1
            assert len(h.bot.invoices) == 1
    finally:
        avatar_store.close()


def test_avatar_web_admin_uploaded_asset_allows_checkout(tmp_path, monkeypatch):
    """Valid admin upload path: server asset_id -> admin free run, no invoice."""
    h, avatar_store, _assets, _png = _avatar_web_harness(tmp_path, monkeypatch)
    try:
        with TestClient(h.app()) as client:
            up = client.post(
                "/api/shop/admin/avatar/upload", headers=headers(ADMIN_ID),
                json={"filename": "a.png", "mime": "image/png",
                      "data_base64": _TINY_PNG_B64})
            assert up.status_code == 200, up.text
            asset_id = up.json()["asset_id"]
            resp = client.post(
                "/api/shop/checkout", headers=headers(ADMIN_ID),
                json={"product_key": "avatar", "duration_seconds": 3600,
                      "kind": "admin",
                      "target": {"asset_id": asset_id,
                                 "description": "a.png"}})
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["status"] == "authorized_unpaid", body
            assert body["authorization_source"] == "admin_bypass"
            orders = h.store.list_by_user(ADMIN_ID)
            assert len(orders) == 1
            assert orders[0].status is OrderStatus.AUTHORIZED_UNPAID
            assert h.bot.invoices == []
    finally:
        avatar_store.close()


def test_avatar_invoice_transport_failure_leaves_no_false_awaiting_payment(
        tmp_path, monkeypatch):
    """D1: a failed create_invoice_link cannot leave «Ожидаю оплату»."""
    h, avatar_store, assets, png = _avatar_web_harness(tmp_path, monkeypatch)
    try:
        import asyncio
        asset = asyncio.run(assets.save(
            None, chat_id=CHAT_ID, content=png, mime="image/png",
            kind="source", key="web-invoice-fail"))

        async def _boom(**kwargs):
            raise RuntimeError("invoice transport down")

        h.bot.create_invoice_link = _boom
        with TestClient(h.app()) as client:
            resp = client.post(
                "/api/shop/checkout", headers=headers(USER_ID),
                json={"product_key": "avatar", "duration_seconds": 3600,
                      "target": {"asset_id": asset.asset_id}})
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["status"] == "offer_unavailable", body
            assert "Не удалось создать счёт" in body["message"], body
            assert "товар сейчас недоступен" not in body["message"], body
            assert ".." not in body["message"], body
            assert "invoice transport" not in body["message"], body
            order = h.store.get(body["order_id"])
            assert order.status is OrderStatus.CANCELLED
            assert order.financial_state is FinancialState.NONE
            assert order.payment is None
            rows = client.get("/api/shop/orders",
                              headers=headers(USER_ID)).json()
            assert [r for r in rows["orders"]
                    if r["display_status"] == "awaiting_payment"] == []
            assert all(r["status_label"] != "Ожидаю оплату"
                       for r in rows["orders"])
            assert h.bot.invoices == []
    finally:
        avatar_store.close()


def _web_session_asset_files(assets, session) -> list:
    files = []
    for asset_id in (session.source_asset_id, session.baseline_asset_id):
        if asset_id:
            files.extend(list(assets.directory.glob(f"{asset_id}.*")))
    return files


def test_avatar_invoice_link_none_is_not_reported_as_created(
        tmp_path, monkeypatch):
    """D1: a non-raising empty link is not an invoice and leaks no slot."""
    import asyncio

    h, avatar_store, assets, png = _avatar_web_harness(tmp_path, monkeypatch)
    try:
        from services.shop_avatar import AvatarSessionStatus

        asset = asyncio.run(assets.save(
            None, chat_id=CHAT_ID, content=png, mime="image/png",
            kind="source", key="web-link-none"))

        async def _none(**kwargs):
            return None

        h.bot.create_invoice_link = _none
        with TestClient(h.app()) as client:
            resp = client.post(
                "/api/shop/checkout", headers=headers(USER_ID),
                json={"product_key": "avatar", "duration_seconds": 3600,
                      "target": {"asset_id": asset.asset_id}})
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["status"] == "offer_unavailable", body
            assert "invoice_link" not in body, body
            assert "Не удалось создать счёт" in body["message"], body
            order = h.store.get(body["order_id"])
            assert order.status is OrderStatus.CANCELLED
            assert order.financial_state is FinancialState.NONE
            assert order.payment is None
            assert invoice_sent(order) is False
            assert h.bot.invoices == []
            session = asyncio.run(avatar_store.get(order.order_id))
            assert session.status == AvatarSessionStatus.CANCELLED
            assert _web_session_asset_files(assets, session) == []
            rows = client.get("/api/shop/orders",
                              headers=headers(USER_ID)).json()["orders"]
            assert all(r["status_label"] != "Ожидаю оплату" for r in rows)

            # Immediate retry: the global slot was released, the real link is
            # returned and the buyer can pay.
            del h.bot.create_invoice_link
            retry = client.post(
                "/api/shop/checkout", headers=headers(USER_ID),
                json={"product_key": "avatar", "duration_seconds": 3600,
                      "target": {"file_id": "fid-valid", "origin": "sent"}})
            rbody = retry.json()
            assert rbody["status"] == "invoice_created", rbody
            assert isinstance(rbody["invoice_link"], str)
            assert rbody["invoice_link"].strip()
    finally:
        avatar_store.close()


def test_avatar_free_authorization_failure_releases_session(
        tmp_path, monkeypatch):
    """D1: a failed free/admin run releases the avatar slot for a retry."""
    import asyncio

    h, avatar_store, assets, png = _avatar_web_harness(tmp_path, monkeypatch)
    try:
        from services.shop_avatar import AvatarSessionStatus

        asset = asyncio.run(assets.save(
            None, chat_id=CHAT_ID, content=png, mime="image/png",
            kind="source", key="web-free-fail"))

        def _boom(*args, **kwargs):
            raise RuntimeError("authorize down")

        h.service.orders.authorize_free = _boom
        with TestClient(h.app()) as client:
            resp = client.post(
                "/api/shop/checkout", headers=headers(ADMIN_ID),
                json={"product_key": "avatar", "duration_seconds": 3600,
                      "kind": "admin",
                      "target": {"asset_id": asset.asset_id,
                                 "description": "a.png"}})
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["status"] == "offer_unavailable", body
            assert "Не удалось подтвердить запуск" in body["message"], body
            assert "authorize down" not in body["message"], body
            order = h.store.get(body["order_id"])
            assert order.status is OrderStatus.CANCELLED
            assert order.payment is None
            assert h.bot.invoices == []
            session = asyncio.run(avatar_store.get(order.order_id))
            assert session.status == AvatarSessionStatus.CANCELLED
            assert _web_session_asset_files(assets, session) == []

            del h.service.orders.authorize_free
            retry = client.post(
                "/api/shop/checkout", headers=headers(ADMIN_ID),
                json={"product_key": "avatar", "duration_seconds": 3600,
                      "kind": "admin",
                      "target": {"file_id": "fid-valid", "origin": "sent"}})
            rbody = retry.json()
            assert rbody["status"] == "authorized_unpaid", rbody
            assert rbody["authorization_source"] == "admin_bypass"
    finally:
        avatar_store.close()


def test_avatar_invoice_preflight_failure_leaves_no_quoted_order(
        tmp_path, monkeypatch):
    """F2/F3: a real AvatarPurchaseError routes to the chat-photo instruction."""
    from services.shop_avatar_effect import AvatarPurchaseError

    h, avatar_store, _assets, _png = _avatar_web_harness(tmp_path, monkeypatch)

    async def _deny(order, context):
        raise AvatarPurchaseError("source_missing")

    h.service.set_checkout_preflight(_deny)
    try:
        with TestClient(h.app()) as client:
            resp = client.post(
                "/api/shop/checkout", headers=headers(USER_ID),
                json={"product_key": "avatar", "duration_seconds": 3600,
                      "target": {"file_id": "fid-valid", "origin": "sent"}})
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["status"] == "offer_unavailable", body
            assert "фотографию" in body["message"], body
            assert ".." not in body["message"], body
            order = h.store.get(body["order_id"])
            assert order.status is OrderStatus.CANCELLED
            assert order.payment is None
            quoted = [o for o in h.store.list_by_user(USER_ID)
                      if o.status is OrderStatus.QUOTED]
            assert quoted == []
            rows = client.get("/api/shop/orders",
                              headers=headers(USER_ID)).json()
            assert [r for r in rows["orders"] if r["status"] == "quoted"] == []
    finally:
        avatar_store.close()


def test_avatar_free_run_failure_never_leaves_false_awaiting_payment(
        tmp_path, monkeypatch):
    """D3: admin failure after begin_checkout is human and never «Ожидаю оплату»."""
    h, avatar_store, assets, png = _avatar_web_harness(tmp_path, monkeypatch)
    try:
        import asyncio
        asset = asyncio.run(assets.save(
            None, chat_id=CHAT_ID, content=png, mime="image/png",
            kind="source", key="web-free-fail"))

        async def _boom(*args, **kwargs):
            raise RuntimeError("authorize down")

        h.service.authorize_free = _boom
        with TestClient(h.app()) as client:
            resp = client.post(
                "/api/shop/checkout", headers=headers(ADMIN_ID),
                json={"product_key": "avatar", "duration_seconds": 3600,
                      "kind": "admin",
                      "target": {"asset_id": asset.asset_id}})
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["status"] == "offer_unavailable", body
            assert "authorize down" not in body["message"], body
            assert ".." not in body["message"], body
            assert "Повторите попытку" in body["message"], body
            order = h.store.get(body["order_id"])
            assert order.status is OrderStatus.CANCELLED
            assert order.status is not OrderStatus.AWAITING_PAYMENT
            rows = client.get("/api/shop/orders",
                              headers=headers(ADMIN_ID)).json()
            assert [r for r in rows["orders"]
                    if r["display_status"] == "awaiting_payment"] == []
    finally:
        avatar_store.close()


def test_unfinished_quote_is_hidden_from_purchases_with_human_label(harness):
    """F3: a leftover quote is not a purchase and never prints a raw status."""
    order = _make_order(harness.harness, ProductKey.AVATAR, chat_id=CHAT_ID)
    rows = harness.get("/api/shop/orders", headers=headers(USER_ID)).json()
    assert rows["orders"] == []
    detail = harness.get(f"/api/shop/orders/{order.order_id}",
                         headers=headers(USER_ID))
    assert detail.status_code == 200, detail.text
    row = detail.json()["order"]
    assert row["status"] == "quoted"
    assert row["status_label"] == "Предложение не завершено"
    assert row["status_tone"] == "muted"


def _unreachable_task_plan() -> dict:
    """A recurring plan whose first slot is already consumed at checkout.

    ``until`` bounds the grid to three 2-minute slots; the request runs about
    200 s after ``base``, so only two of the three promised runs still fit.
    """
    base = int(time.time()) - 260
    return {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": 120,
                    "until": base + 360, "misfire": "merge"},
        "limits": {"max_runs": 3},
        "starts_at": base + 120,
        "expires_at": base + 360,
        "preview": {"what": "напоминание"},
    }


def test_web_paid_checkout_refuses_an_unreachable_schedule_before_any_invoice(
        monkeypatch):
    """Calendar F2-M1/F2-M2 at the web entry point.

    The quote was frozen while its plan still fit; by the checkout instant one
    slot is gone. The invoice must not be created and the order must keep its
    status/version so the buyer re-confirms an updated schedule. The response
    names the real gap instead of the generic "товар недоступен".
    """
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.task.price_xtr": 7,
    }))
    h = _Harness(catalog=catalog)
    h.service.set_task_planner(_TaskPlannerStub([_unreachable_task_plan()]))
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app()) as client:
        client.harness = h
        resp = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "task",
                  "target": {"text": "напоминай каждые 2 минуты, 3 раза"}})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "offer_unavailable", body
        assert body["reason"] == "schedule_unreachable", body
        message = body["message"]
        assert "успевает 1 из 3" in message, message
        assert "Подтверди обновлённое расписание" in message, message
        assert "не списаны" not in message.lower()
        # No invoice was created and nothing was marked as sent.
        assert h.bot.invoices == []
        order = h.store.get(body["order_id"])
        assert order.status is OrderStatus.QUOTED
        assert not invoice_sent(order)
        assert order.payment is None
        version = order.version
        assert h.store.get(body["order_id"]).version == version


def test_web_free_checkout_refuses_an_unreachable_schedule_without_invoice(
        monkeypatch):
    """The free web path gets the same concrete schedule refusal."""
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.task.price_xtr": 0,
    }))
    h = _Harness(catalog=catalog)
    h.service.set_task_planner(_TaskPlannerStub([_unreachable_task_plan()]))
    monkeypatch.setattr(handlers_shop, "_shop_service", h.service)
    with TestClient(h.app()) as client:
        client.harness = h
        resp = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "task",
                  "target": {"text": "напоминай каждые 2 минуты, 3 раза"}})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "offer_unavailable", body
        assert body["reason"] == "schedule_unreachable", body
        message = body["message"]
        assert "успевает 1 из 3" in message, message
        assert "Подтверди обновлённое расписание" in message, message
        # A free run has no invoice; the unconfirmed attempt is released.
        assert h.bot.invoices == []
        order = h.store.get(body["order_id"])
        assert order.status is OrderStatus.CANCELLED
        assert order.payment is None
        assert not invoice_sent(order)


def test_conflict_price_label_uses_canonical_star_glyph():
    """EPIC-LP-UX-CONSISTENCY-01 F-STAR: one price glyph on the server too.

    The conflict label is part of the same catalog payload as the preview and
    CTA. It must use the canonical U+2605 (★), never U+2B50 (⭐), so the web
    surface has one numeric price + one glyph everywhere.
    """
    from web.api.shop import _conflict_payload

    conflict = types.SimpleNamespace(
        state=types.SimpleNamespace(value="active"),
        resource_key="personality",
        holder_user_id=OTHER_ID,
        holder_label="участник",
        active_until=None,
        current_bid_xtr=100,
        required_xtr=200,
        factor_millis=1500,
        tier_price_xtr=100,
        biddable=True,
        protected=False,
        protected_reason="",
        revision=7,
    )
    payload = _conflict_payload(types.SimpleNamespace(conflict=conflict))
    assert payload is not None
    assert payload["price_label"] == "200 ★"
    assert "\u2b50" not in payload["price_label"]


def test_prompt_required_metadata_controls_web_validation(monkeypatch):
    """The explicit requires_prompt metadata drives UI + server validation."""
    from dataclasses import replace
    import services.shop_catalog as catalog_mod

    spec = replace(PRODUCT_SPECS[ProductKey.IMAGE_GENERATION],
                   requires_prompt=True)
    monkeypatch.setitem(catalog_mod.PRODUCT_SPECS,
                        ProductKey.IMAGE_GENERATION, spec)
    h = _Harness(catalog=_image_catalog(price=10))
    with _client_for(monkeypatch, h) as client:
        data = _catalog_of(client)
        image = next(p for p in data["products"]
                     if p["key"] == "image_generation")
        assert image["requires_prompt"] is True
        missing = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "image_generation"})
        assert missing.status_code == 200, missing.text
        body = missing.json()
        assert body["status"] == "target_required", body
        assert body["reason"] == "prompt_required", body
        short = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "image_generation",
                  "target": {"prompt": "ab"}})
        assert short.status_code == 200, short.text
        assert short.json()["status"] == "target_invalid", short.json()
        assert short.json()["reason"] == "prompt_invalid"
        ok = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "image_generation",
                  "target": {"prompt": "кот в космосе"}})
        assert ok.status_code == 200, ok.text
        assert ok.json()["status"] == "invoice_created", ok.json()
    assert h.bot.invoices


def test_active_effect_status_and_stop_endpoint_are_truthful(monkeypatch):
    from services import shop_personality_effect as pe
    from services.shop_orders import ACTIVE_SESSION_CANCELLED_REASON
    from tests.test_shop_panel import FakeEffect

    values = {
        "shop.products.personality.price_xtr": 0,
        "shop.products.personality.enabled": True,
    }
    h = _Harness(catalog=ShopCatalog(settings=MappingSettings(values)))
    with _client_for(monkeypatch, h) as client:
        body = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality",
                  "duration_seconds": 3600}).json()
        order_id = body["order_id"]
        order = h.orders.store.get(order_id)
        order = h.orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key="active-exec")
        h.orders.mark_delivered(
            order.order_id, expected_version=order.version,
            idempotency_key="active-deliver",
            execution_ref="directive:active")
        fake = FakeEffect(live=True)
        pe.set_default_effect(fake)
        try:
            row = client.get("/api/shop/orders",
                             headers=headers(USER_ID)).json()["orders"][0]
            assert row["active"] is True
            assert row["status_label"] != "Выполнено"
            assert row["status_label"].startswith(("Действует до", "Действует"))
            assert row["can_cancel"] is True
            assert row["cancel_kind"] == "stop"
            assert row["cancel_label"] == "Остановить"

            foreign = client.post(
                f"/api/shop/orders/{order_id}/cancel",
                headers=headers(OTHER_ID))
            assert foreign.status_code == 404
            assert fake.calls == []

            stopped = client.post(
                f"/api/shop/orders/{order_id}/cancel",
                headers=headers(USER_ID))
            assert stopped.status_code == 200, stopped.text
            result = stopped.json()
            assert result["ok"] is True
            assert result["action"] == "stopped"
            assert result["message"] == "Действие остановлено."
            assert len(fake.calls) == 1
            _called, kwargs = fake.calls[0]
            assert kwargs["actor_source"] == "shop_web"
            assert kwargs["reason"] == ACTIVE_SESSION_CANCELLED_REASON
            stored = h.orders.store.get(order_id)
            assert stored.failure_reason == ACTIVE_SESSION_CANCELLED_REASON
            row = client.get("/api/shop/orders",
                             headers=headers(USER_ID)).json()["orders"][0]
            assert row["active"] is False
            assert row["status_label"] == "Отменено"
            assert row["can_cancel"] is False
            # Idempotent second stop: already stopped, no second effect call.
            again = client.post(
                f"/api/shop/orders/{order_id}/cancel",
                headers=headers(USER_ID))
            assert again.status_code == 200, again.text
            assert again.json()["action"] == "already_stopped"
            assert len(fake.calls) == 1
        finally:
            pe.set_default_effect(None)


def test_active_executing_cancel_endpoint_and_paid_refusal(monkeypatch):
    values = {
        "shop.products.personality.price_xtr": 0,
        "shop.products.personality.enabled": True,
    }
    h = _Harness(catalog=ShopCatalog(settings=MappingSettings(values)))
    with _client_for(monkeypatch, h) as client:
        body = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality",
                  "duration_seconds": 3600}).json()
        order = h.orders.store.get(body["order_id"])
        h.orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key="cancel-exec")
        row = client.get("/api/shop/orders",
                         headers=headers(USER_ID)).json()["orders"][0]
        assert row["active"] is True
        assert row["status_label"] != "Выполнено"
        assert row["can_cancel"] is True
        assert row["cancel_kind"] == "cancel"
        assert row["cancel_label"] == "Отменить"
        resp = client.post(
            f"/api/shop/orders/{order.order_id}/cancel",
            headers=headers(USER_ID))
        assert resp.status_code == 200, resp.text
        assert resp.json()["action"] == "cancelled"
        stored = h.orders.store.get(order.order_id)
        assert stored.status is OrderStatus.CANCELLED
        row = client.get("/api/shop/orders",
                         headers=headers(USER_ID)).json()["orders"][0]
        assert row["active"] is False
        assert row["status_label"] == "Отменено"
        assert row["can_cancel"] is False

    # A paid order is not cancelled by the buyer button (refund path instead).
    h2 = _Harness()
    with _client_for(monkeypatch, h2) as client:
        body = client.post(
            "/api/shop/checkout", headers=headers(USER_ID),
            json={"product_key": "personality",
                  "duration_seconds": 3600}).json()
        _pay(h2, body["order_id"], "paid-cancel-charge")
        row = client.get("/api/shop/orders",
                         headers=headers(USER_ID)).json()["orders"][0]
        assert row["can_cancel"] is False
        refused = client.post(
            f"/api/shop/orders/{body['order_id']}/cancel",
            headers=headers(USER_ID))
        assert refused.status_code == 409, refused.text
        assert "Оплаченный заказ нельзя отменить" in refused.json()["detail"]


def test_purchases_label_replaced_service_truthfully(monkeypatch):
    h = _Harness()
    order = _make_order(h, ProductKey.PERSONALITY, chat_id=CHAT_ID)
    h.store.replacements_for_replaced = lambda order_id: (
        types.SimpleNamespace(state="applied",
                              created_at=int(time.time())),)
    with _client_for(monkeypatch, h) as client:
        response = client.get(f"/api/shop/orders/{order.order_id}",
                              headers=headers(USER_ID))
        assert response.status_code == 200, response.text
        row = response.json()["order"]
        assert row["status_label"].startswith("Заменена новой услугой")
        assert row["active"] is False


def test_vote_active_until_uses_real_vote_closes_at(monkeypatch):
    h = _Harness()
    order = _make_order(
        h, ProductKey.PERSONALITY_VOTE, chat_id=CHAT_ID, duration=86400,
        target={"proposal": "Мудрый библиотекарь"})
    vote_created = int(time.time()) - 60
    vote_closes = vote_created + 600
    lifecycle = types.SimpleNamespace(
        vote_status_for_order=lambda order_id: "vote_open",
        store=types.SimpleNamespace(list_for_order=lambda order_id: [
            types.SimpleNamespace(created_at=vote_created,
                                  closes_at=vote_closes, state="open")]),
    )
    monkeypatch.setattr("handlers.shop_votes.get_shop_lifecycle",
                        lambda: lifecycle)
    with _client_for(monkeypatch, h) as client:
        response = client.get(f"/api/shop/orders/{order.order_id}",
                              headers=headers(USER_ID))
        assert response.status_code == 200, response.text
        row = response.json()["order"]
        assert row["display_status"] == "vote_open"
        assert row["active"] is True
        assert row["active_until"] == datetime.fromtimestamp(
            vote_closes, tz=timezone.utc).isoformat()
        # Not the role quote TTL (86400 s) from the order.
        assert row["duration_seconds"] == 86400
        assert row["active_until"] != order.quote.frozen_at.isoformat()


def test_paid_checkout_retry_reopens_same_order_invoice_and_orders_link(
        harness):
    h = harness.harness
    payload = {"product_key": "personality", "duration_seconds": 21600}
    first = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                         json=payload).json()
    assert first["status"] == "invoice_created", first
    assert first["invoice_link"] == "https://t.me/$test-invoice"
    assert len(h.bot.invoices) == 1
    order = h.store.get(first["order_id"])
    assert order is not None
    assert order.invoice_link == "https://t.me/$test-invoice"
    assert not invoice_sent(order)

    second = harness.post("/api/shop/checkout", headers=headers(USER_ID),
                          json=payload).json()
    assert second["status"] == "invoice_created", second
    assert second["order_id"] == first["order_id"]
    assert second["invoice_link"] == first["invoice_link"]
    assert len(h.store.list_by_user(USER_ID)) == 1
    assert len(h.bot.invoices) == 1

    orders = harness.get("/api/shop/orders",
                         headers=headers(USER_ID)).json()["orders"]
    assert orders and orders[0]["invoice_link"] == first["invoice_link"]
    assert orders[0]["invoice_reopenable"] is True
    detail = harness.get(f"/api/shop/orders/{first['order_id']}",
                         headers=headers(USER_ID)).json()
    assert detail["order"]["invoice_link"] == first["invoice_link"]
    # Another participant cannot see or reopen the invoice link.
    foreign = harness.get("/api/shop/orders",
                          headers=headers(OTHER_ID)).json()["orders"]
    assert foreign == []
    # The global admin journal may inspect the order but never receives the
    # buyer's payable invoice URL.
    admin_rows = harness.get("/api/shop/admin/orders",
                             headers=headers(ADMIN_ID)).json()["orders"]
    admin_row = next(row for row in admin_rows
                     if row["order_id"] == first["order_id"])
    assert admin_row["invoice_link"] is None
    assert admin_row["invoice_reopenable"] is False
    admin_detail = harness.get(
        f"/api/shop/admin/orders/{first['order_id']}",
        headers=headers(ADMIN_ID)).json()
    assert admin_detail["order"]["invoice_link"] is None
    assert admin_detail["order"]["invoice_reopenable"] is False


def test_fixed_price_moderation_catalog_has_no_tier_grid_flag(monkeypatch):
    from services.shop_catalog import MappingSettings, ShopCatalog
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "fixed",
        "shop.products.moderation.price_xtr": 75,
    }))
    h = _Harness(catalog=catalog)
    with _client_for(monkeypatch, h) as client:
        data = _catalog_of(client)
    product = next(item for item in data["products"]
                   if item["key"] == "moderation")
    assert product["pricing_mode"] == "fixed", product
    assert product["price_xtr"] == 75, product
    assert product["price_label"].startswith("75"), product["price_label"]
    assert product["moderation"]["has_shared_tier_grid"] is False
    assert product["moderation"]["shared_tiers"] == []


def test_tiered_moderation_catalog_exposes_real_shared_grid_flag(monkeypatch):
    from services.shop_catalog import MappingSettings, ShopCatalog
    values = _dynamic_catalog_values()
    values["shop.products.moderation.enabled"] = True
    catalog = ShopCatalog(settings=MappingSettings(values))
    h = _Harness(catalog=catalog, provider=_VoteProvider(True))
    with _client_for(monkeypatch, h) as client:
        data = _catalog_of(client)
    product = next(item for item in data["products"]
                   if item["key"] == "moderation")
    moderation = product["moderation"]
    assert moderation["has_shared_tier_grid"] is True, moderation
    assert moderation["shared_tiers"], moderation
    assert moderation["shared_tiers"][0]["price_xtr"] == 250
