"""SHOP-ENABLEMENT-01 — настройки цены и membership-гейт магазина.

Покрывает ровно те швы, которых не хватало для реальной продажи:
  * `shop.products.image_generation.*` читаются/пишутся штатным
    `POST /api/config` (каталог, а не отдельный admin-эндпоинт);
  * отсутствие цены — `missing`, а не 0; `enabled` по умолчанию True;
  * членство покупателя в запрошенном чате проверяется серверно
    (`TelegramMembershipPort`) и fail-closed (`RolesAccessPort`);
  * глобальный admin ACL и ЛС не ослаблены membership-проверкой.

Все внешние системы (Telegram Bot API, PG) — фейки; каталог, ConfigCache,
маршрутизация FastAPI и redaction-контракт — настоящие.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import types
import urllib.parse

import pytest
from fastapi.testclient import TestClient

from services import hot_config as hot
from services import output_projection
from services.config_cache import ConfigCache
from services.permissions import Permissions
from services.shop_catalog import (
    MappingSettings,
    PriceState,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
)
from services.shop_context import (
    RolesAccessPort,
    ShopContextProvider,
    SlotState,
    TelegramMembershipPort,
)
from web.api import deps as deps_mod
from web.app import create_app

TEST_TOKEN = "123456:TEST_TOKEN_FOR_SHOP_ENABLEMENT"
ADMIN_ID = 5885953495
USER_ID = 999999999
CHAT_ID = -1005778012842

IMAGE_PRICE_KEY = "shop.products.image_generation.price_xtr"
IMAGE_ENABLED_KEY = "shop.products.image_generation.enabled"
IMAGE_TIERS_KEY = "shop.products.image_generation.tiers"


# ── Канонический initData (тот же формат, что у web/api/deps) ───────────────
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


def _headers(user_id: int = ADMIN_ID) -> dict:
    return {"X-Telegram-Init-Data": make_init_data(user_id)}


# ── Минимальный PG/ConfigCache стенд для реального POST /api/config ─────────
class _Conn:
    def __init__(self) -> None:
        self.executed: list[tuple] = []

    async def execute(self, sql, *args):
        self.executed.append((sql, args))
        return "INSERT 0 1"

    async def fetchrow(self, sql, *args):
        return None

    async def fetch(self, sql, *args):
        if "bot_settings" in sql:
            return []
        if "bot_roles" in sql:
            return [
                {"role_name": "admin", "permissions": {"wildcard": True},
                 "is_custom": False, "role_type": "global_admin"},
                {"role_name": "user", "permissions": {},
                 "is_custom": False, "role_type": "user"},
            ]
        if "bot_admins" in sql:
            return [{"telegram_id": ADMIN_ID, "role_name": "admin",
                     "added_by": None, "created_at": None}]
        return []

    def transaction(self):
        class _Tx:
            async def __aenter__(self):
                return self._conn

            async def __aexit__(self, *exc):
                return False

        tx = _Tx()
        tx._conn = self
        return tx


class _Pool:
    def __init__(self, conn: _Conn) -> None:
        self._conn = conn

    def acquire(self):
        class _CM:
            async def __aenter__(self):
                return self._pool._conn

            async def __aexit__(self, *exc):
                return False

        cm = _CM()
        cm._pool = self
        return cm


class _Pg:
    def __init__(self, conn: _Conn) -> None:
        self._pool = _Pool(conn)

    @property
    def pool(self):
        return self._pool


def _cache() -> ConfigCache:
    cache = ConfigCache(pg=_Pg(_Conn()), retry_attempts=1, retry_delay=0)
    cache._pg_available = True
    cache._initialized = True
    cache._settings = {}
    cache._settings_updated_at = {}
    cache._permissions = {"admin": Permissions(wildcard=True),
                          "user": Permissions()}
    cache._roles = {
        "admin": {"permissions": {"wildcard": True}, "is_custom": False,
                  "role_type": "global_admin"},
        "user": {"permissions": {}, "is_custom": False, "role_type": "user"},
    }
    cache._admins = {ADMIN_ID: "admin"}
    return cache


@pytest.fixture
def config_client(monkeypatch):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    cache = _cache()
    with TestClient(create_app(cache)) as client:
        client.cache = cache
        yield client


# ── 1. Каталог настроек: image_generation цена/enabled/tiers ───────────────
def test_image_generation_price_can_be_set_and_read_through_config_api(
        config_client, monkeypatch):
    # Отсутствие цены — честное «не задано», не 0.
    resp = config_client.get("/api/config", headers=_headers())
    assert resp.status_code == 200, resp.text
    items = {item["key"]: item for item in resp.json()["items"]}
    assert items[IMAGE_ENABLED_KEY]["value"] is True
    # IMAGE-STARS-CREDITS: заводская цена пакета 25 XTR (не «не задано»).
    assert items[IMAGE_PRICE_KEY]["value"] is None
    assert items[IMAGE_TIERS_KEY]["value"] is None

    # Реальный admin-запрос: цена задаётся штатной поверхностью.
    resp = config_client.post(
        "/api/config", headers=_headers(),
        json={"items": [{"key": IMAGE_PRICE_KEY, "value": 42},
                        {"key": IMAGE_ENABLED_KEY, "value": True}]})
    assert resp.status_code == 200, resp.text
    assert IMAGE_PRICE_KEY in resp.json()["updated"]

    # Каталог рантайма видит цену через тот же ConfigCache/hot-слой.
    monkeypatch.setattr(hot, "_cache", config_client.cache)
    catalog = ShopCatalog()
    effective = catalog.effective(ProductKey.IMAGE_GENERATION)
    assert effective.price_state is PriceState.CONFIGURED
    assert effective.price_xtr == 42

    # Тарифы — тот же штатный путь (JSON): запись и чтение каталогом.
    tiers_key = "shop.products.personality.tiers"
    tiers = [{"duration_seconds": 3600, "price_xtr": 7, "label": "1 ч"}]
    resp = config_client.post(
        "/api/config", headers=_headers(),
        json={"items": [{"key": tiers_key, "value": tiers}]})
    assert resp.status_code == 200, resp.text
    personality = ShopCatalog().effective(ProductKey.PERSONALITY)
    assert personality.has_tiers is True
    assert personality.tier_for(3600).price_xtr == 7

    # Возврат к «не задано»: это бесплатное использование (§price-semantics),
    # а не недоступный товар и не изменение сохранённой ненулевой цены.
    config_client.cache._settings.pop(IMAGE_PRICE_KEY, None)
    config_client.cache._settings.pop(IMAGE_ENABLED_KEY, None)
    config_client.cache._settings.pop(tiers_key, None)
    hot._cache = config_client.cache
    reverted = ShopCatalog().effective(ProductKey.IMAGE_GENERATION)
    assert reverted.price_state is PriceState.CONFIGURED
    assert reverted.price_xtr == 0
    assert reverted.pack_size == 3


def test_unknown_shop_setting_is_rejected(config_client):
    resp = config_client.post(
        "/api/config", headers=_headers(),
        json={"items": [{"key": "shop.products.image_generation.unknown",
                         "value": 1}]})
    assert resp.status_code == 422
    assert "неизвестный ключ" in resp.text


class _FakeSettings:
    """Все прочие credential-поля пусты; нужен только shop-секрет."""

    SHOP_PAYLOAD_SECRET = ""

    def __init__(self, secret: str) -> None:
        self.SHOP_PAYLOAD_SECRET = secret

    def __getattr__(self, name: str) -> str:
        return ""


def test_shop_payload_secret_is_a_registered_and_redacted_credential(
        monkeypatch):
    fields = {f.settings_field for f in output_projection.CREDENTIAL_FIELDS}
    assert "SHOP_PAYLOAD_SECRET" in fields
    secret = "shop-payload-secret-value-123456"
    monkeypatch.setattr("config.settings.settings", _FakeSettings(secret))
    monkeypatch.setattr(output_projection, "_secret_cache", None)
    snapshot = output_projection.known_secret_values(use_cache=False)
    # Значение участвует в наборе известных секретов (значит, будет вычищено
    # из любого диагностического вывода) и не раскрывается через результат.
    assert secret in snapshot.values
    result = output_projection.sanitize(f"dump: {secret}",
                                        secrets=snapshot.values)
    assert secret not in result.text
    assert "«скрыто:" in result.text


# ── 2. Membership: реальная проверка членства в запрошенном чате ────────────
class _FakeBot:
    def __init__(self, *, status: str = "member", error: Exception | None = None,
                 is_member: bool = True):
        self.status = status
        self.error = error
        self.is_member = is_member
        self.calls: list[tuple[int, int]] = []

    async def get_chat_member(self, chat_id, user_id):
        self.calls.append((int(chat_id), int(user_id)))
        if self.error is not None:
            raise self.error
        return types.SimpleNamespace(status=self.status,
                                     is_member=self.is_member)


class _NoMemberBot:
    pass


def _access_ctx(*, admin: bool = False, local: bool = False):
    return types.SimpleNamespace(is_global_admin=admin,
                                 is_local_admin=local)


def test_telegram_membership_positive_negative_unavailable():
    async def run():
        port = TelegramMembershipPort(_FakeBot(status="member"))
        assert (await port.verify(user_id=USER_ID, chat_id=CHAT_ID)).verified
        admin = TelegramMembershipPort(_FakeBot(status="administrator"))
        assert (await admin.verify(user_id=USER_ID, chat_id=CHAT_ID)).verified
        restricted = TelegramMembershipPort(
            _FakeBot(status="restricted", is_member=True))
        assert (await restricted.verify(
            user_id=USER_ID, chat_id=CHAT_ID)).verified

        left = TelegramMembershipPort(_FakeBot(status="left"))
        result = await left.verify(user_id=USER_ID, chat_id=CHAT_ID)
        assert result.verified is False
        assert result.reason == "membership_not_member"

        unavailable = TelegramMembershipPort(
            _FakeBot(error=RuntimeError("telegram down")))
        result = await unavailable.verify(user_id=USER_ID, chat_id=CHAT_ID)
        assert result.verified is False
        assert result.reason == "membership_unavailable"

        missing_api = TelegramMembershipPort(_NoMemberBot())
        result = await missing_api.verify(user_id=USER_ID, chat_id=CHAT_ID)
        assert result.verified is False
        assert result.reason == "membership_unavailable"

        dm = TelegramMembershipPort(_FakeBot(error=RuntimeError("no dm")))
        result = await dm.verify(user_id=USER_ID, chat_id=USER_ID)
        assert result.verified is False
        assert result.reason == "membership_not_group"

    import asyncio
    asyncio.run(run())


def test_roles_access_port_fails_closed_on_unverified_membership(monkeypatch):
    import asyncio

    async def fake_access_for(user_id, chat_id=None, cache=None, *, strict=False):
        return _access_ctx()

    monkeypatch.setattr("services.roles.access_for", fake_access_for)
    membership = TelegramMembershipPort(_FakeBot(status="left"))
    port = RolesAccessPort(membership)

    async def run():
        denied = await port.snapshot(USER_ID, CHAT_ID)
        assert denied.allowed is False
        assert denied.reason == "membership_not_member"

        member_port = RolesAccessPort(
            TelegramMembershipPort(_FakeBot(status="member")))
        allowed = await member_port.snapshot(USER_ID, CHAT_ID)
        assert allowed.allowed is True
        assert allowed.viewer is not None

        # Нет membership-порта → отказ, а не доверие клиентскому X-Chat-Id.
        no_port = await RolesAccessPort().snapshot(USER_ID, CHAT_ID)
        assert no_port.allowed is False
        assert no_port.reason == "membership_unavailable"

    asyncio.run(run())


def test_roles_access_port_keeps_global_admin_and_dm_semantics(monkeypatch):
    import asyncio

    async def admin_access_for(user_id, chat_id=None, cache=None, *,
                               strict=False):
        return _access_ctx(admin=True)

    monkeypatch.setattr("services.roles.access_for", admin_access_for)
    called: list[tuple[int, int]] = []

    class _BoomMembership:
        async def verify(self, *, user_id, chat_id):
            called.append((user_id, chat_id))
            raise AssertionError("admin membership must not be required")

    async def run():
        admin = await RolesAccessPort(_BoomMembership()).snapshot(
            USER_ID, CHAT_ID)
        assert admin.allowed is True
        assert admin.viewer is not None and admin.viewer.is_global_admin

        async def plain_access_for(user_id, chat_id=None, cache=None, *,
                                   strict=False):
            return _access_ctx()

        monkeypatch.setattr("services.roles.access_for", plain_access_for)
        dm = await RolesAccessPort(_BoomMembership()).snapshot(
            USER_ID, USER_ID)
        assert dm.allowed is True

    asyncio.run(run())
    assert called == []


def test_shop_context_marks_non_member_unavailable(monkeypatch):
    import asyncio

    async def fake_access_for(user_id, chat_id=None, cache=None, *, strict=False):
        return _access_ctx()

    monkeypatch.setattr("services.roles.access_for", fake_access_for)

    class _Slot:
        async def slot_state(self, **_kwargs):
            return SlotState(True)

    class _Vote:
        async def available(self, chat_id):
            return True

    class _Effects:
        def available(self, product_key):
            return True

    catalog = ShopCatalog(settings=MappingSettings({IMAGE_PRICE_KEY: 10}))
    provider = ShopContextProvider(
        catalog=catalog,
        access_port=RolesAccessPort(
            TelegramMembershipPort(_FakeBot(status="left"))),
        slot_port=_Slot(), vote_port=_Vote(), effects=_Effects())

    async def run():
        context = await provider.context_for_offer(
            ProductKey.IMAGE_GENERATION, user_id=USER_ID, chat_id=CHAT_ID,
            target={"prompt": "a cat"})
        assert context.user_allowed is False
        offer = catalog.evaluate(ProductKey.IMAGE_GENERATION, context)
        assert offer.can_purchase is False
        assert UnavailableReason.NOT_PERMITTED in offer.reasons

    asyncio.run(run())


def test_shop_context_allows_member(monkeypatch):
    import asyncio

    async def fake_access_for(user_id, chat_id=None, cache=None, *, strict=False):
        return _access_ctx()

    monkeypatch.setattr("services.roles.access_for", fake_access_for)

    class _Slot:
        async def slot_state(self, **_kwargs):
            return SlotState(True)

    class _Vote:
        async def available(self, chat_id):
            return True

    class _Effects:
        def available(self, product_key):
            return True

    catalog = ShopCatalog(settings=MappingSettings({IMAGE_PRICE_KEY: 10}))
    provider = ShopContextProvider(
        catalog=catalog,
        access_port=RolesAccessPort(
            TelegramMembershipPort(_FakeBot(status="member"))),
        slot_port=_Slot(), vote_port=_Vote(), effects=_Effects())

    async def run():
        context = await provider.context_for_offer(
            ProductKey.IMAGE_GENERATION, user_id=USER_ID, chat_id=CHAT_ID,
            target={"prompt": "a cat"})
        assert context.user_allowed is True
        offer = catalog.evaluate(ProductKey.IMAGE_GENERATION, context)
        assert offer.can_purchase is True
        assert offer.price_xtr == 10

    asyncio.run(run())

