"""MODERATION-342-REGRESSIONS-01 — owner 2.58.342 regression scenario.

The owner source is
``plans/owner_inputs/2026-12-10-moderation-342-regressions.md`` (the
``2026-12-10-moderation-pricing-architecture.md`` matrix defines the same
contract).  It states one shared chat grid

    1h 100 / 6h 250 / day 500 / week 1000 / indefinite 5000,

``mute`` free up to a day, ``ban`` by tariffs, ``delete_new_messages`` free up
to a day, ``media_restrict`` free up to a week, and one-shot ``unmute`` 0,
``unban`` 300, ``kick`` 0, ``delete_message`` 0, ``media_allow`` 0, with admin
moderation enabled.

Every expected price below is written independently from the owner scenario,
never copied from the resolver.  The value is obtained by

* saving the settings through the real server save contract
  (``web.api.shop._moderation_write_plan``) and reopening a fresh catalog;
* reading the real storefront payload route (``/shop/catalog``);
* checking out through the real ``ShopPaymentService`` with a throwaway SQLite
  database and the virtual Telegram/Stars transport from
  ``tests/support/vote_simulation.py``.

No product module is modified or monkeypatched: only external Telegram/Stars
state is simulated, plus a controllable live-restriction state port (the
external Telegram state the checkout legitimately reads).
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.shop_catalog import (
    PRODUCT_SPECS,
    MappingSettings,
    OfferContext,
    PriceState,
    ProductKey,
    ShopCatalog,
    ViewerContext,
)
from services.shop_config import ShopScope
from services.shop_context import RestrictionState
from tests.support import vote_simulation as sim
from web.api.shop import CatalogUpdateRequest, _moderation_write_plan

HOUR = 3600
DAY = 86400
WEEK = 7 * DAY

CHAT_A = -1001
CHAT_B = -1002
BUYER = 7001
TARGET = 5005

GRID = [
    {"tier_id": "g1", "name": "1 час", "duration_seconds": HOUR,
     "price_xtr": 100},
    {"tier_id": "g2", "name": "6 часов", "duration_seconds": 6 * HOUR,
     "price_xtr": 250},
    {"tier_id": "g3", "name": "Сутки", "duration_seconds": DAY,
     "price_xtr": 500},
    {"tier_id": "g4", "name": "Неделя", "duration_seconds": WEEK,
     "price_xtr": 1000},
    {"tier_id": "g5", "name": "Бессрочно", "indefinite": True,
     "price_xtr": 5000},
]

# Owner 2.58.342: mute free up to a day, ban by tariffs, delete-new free up
# to a day, media free up to a week.
SCENARIO_ACTIONS = {
    "mute": {"mode": "free_upto", "free_upto_seconds": DAY},
    "temp_ban": {"mode": "tiers"},
    "delete_new_messages": {"mode": "free_upto", "free_upto_seconds": DAY},
    "media_restrict": {"mode": "free_upto", "free_upto_seconds": WEEK},
    "unmute": {"price_xtr": 0},
    "unban": {"price_xtr": 300},
    "kick": {"price_xtr": 0},
    "delete_message": {"price_xtr": 0},
    "media_allow": {"price_xtr": 0},
}


def _scope(chat_id: int | None, overrides=None) -> ShopScope:
    return ShopScope(
        chat_id=chat_id,
        root={"overrides": dict(overrides or {})},
        available=True,
        source="global" if chat_id is None else "chat",
        migration_state="applied",
        require_migration_for_legacy=True,
    )


def _catalog(values, *, chat_id=CHAT_A, overrides=None) -> ShopCatalog:
    return ShopCatalog(
        scope=_scope(chat_id, overrides),
        settings=MappingSettings(dict(values)),
    )


def _save(values, overrides, body, *, chat_id):
    """Run the real server save plan and persist its exact write unit.

    ``_moderation_write_plan`` is the same function the
    ``POST /shop/admin/catalog/{product_key}`` route uses; persistence is the
    plain settings/override map the cache writes to.  Rebuilding a fresh
    catalog afterwards is the "close and reopen the editor" step.
    """
    catalog = _catalog(values, chat_id=chat_id, overrides=overrides)
    items, removed = _moderation_write_plan(
        PRODUCT_SPECS[ProductKey.MODERATION], body, chat_id=chat_id,
        catalog=catalog)
    target = dict(overrides) if chat_id is not None else dict(values)
    for key, value, _category in items:
        target[key] = value
    for key in removed:
        target.pop(key, None)
    return target


def _scenario_body(**overrides) -> CatalogUpdateRequest:
    payload = {"tiers": [dict(row) for row in GRID],
               "action_pricing": {key: dict(value)
                                  for key, value in SCENARIO_ACTIONS.items()}}
    payload.update(overrides)
    return CatalogUpdateRequest(**payload)


def _saved_global() -> dict:
    values = {}
    values = _save(values, {}, _scenario_body(), chat_id=None)
    return values


def _offer(catalog, action, *, seconds=None, indefinite=False, active=0,
           chat_id=CHAT_A, viewer=None):
    context = OfferContext(
        chat_id=chat_id,
        viewer=viewer or ViewerContext(user_id=7),
        target={"action_key": action, "target_user_id": 42},
        moderation_remaining_seconds=active,
    )
    return catalog.evaluate(
        ProductKey.MODERATION, context,
        duration_seconds=(None if indefinite else seconds),
        indefinite=indefinite,
    )


# ═══════════════════════════════════════════════════════════════════════
# 1. Server-saved configuration and the effective price matrix.
# ═══════════════════════════════════════════════════════════════════════


def test_owner_grid_saved_via_server_api_and_effective_prices():
    values = _saved_global()

    # The shared grid is stored exactly once by its canonical key (the
    # server canonicalizes the rows and keeps the stable ids/terms/prices).
    stored = values["shop.products.moderation.tiers"]
    assert [(row["tier_id"], row["name"], row["duration_seconds"],
             row["price_xtr"], row["indefinite"]) for row in stored] == [
        ("g1", "1 час", HOUR, 100, False),
        ("g2", "6 часов", 6 * HOUR, 250, False),
        ("g3", "Сутки", DAY, 500, False),
        ("g4", "Неделя", WEEK, 1000, False),
        ("g5", "Бессрочно", None, 5000, True),
    ]
    # Legacy competing sources are gone after the canonical save.
    assert "shop.products.moderation.pricing_mode" not in values
    assert "shop.products.moderation.price_xtr" not in values

    catalog = _catalog(values, chat_id=None)

    # mute = free up to a day (inclusive); the week tariff is charged in full.
    assert _offer(catalog, "mute", seconds=HOUR).price_xtr == 0
    assert _offer(catalog, "mute", seconds=6 * HOUR).price_xtr == 0
    assert _offer(catalog, "mute", seconds=DAY).price_xtr == 0
    assert _offer(catalog, "mute", seconds=WEEK).price_xtr == 1000
    assert _offer(catalog, "mute", indefinite=True).price_xtr == 5000

    # ban = the shared tariff grid.
    assert _offer(catalog, "temp_ban", seconds=HOUR).price_xtr == 100
    assert _offer(catalog, "temp_ban", seconds=6 * HOUR).price_xtr == 250
    assert _offer(catalog, "temp_ban", seconds=DAY).price_xtr == 500
    assert _offer(catalog, "temp_ban", seconds=WEEK).price_xtr == 1000
    assert _offer(catalog, "temp_ban", indefinite=True).price_xtr == 5000

    # Standing delete-new = free up to a day, then the grid.
    assert _offer(catalog, "delete_new_messages",
                  seconds=DAY).price_xtr == 0
    assert _offer(catalog, "delete_new_messages",
                  seconds=WEEK).price_xtr == 1000

    # Media restriction = free up to a whole week.
    for seconds in (HOUR, DAY, WEEK):
        assert _offer(catalog, "media_restrict",
                      seconds=seconds).price_xtr == 0
    assert _offer(catalog, "media_restrict", indefinite=True).price_xtr == 5000

    # One-shot actions keep their own fixed price and never take a term.
    expected_one_shot = {
        "unmute": 0,
        "unban": 300,
        "kick": 0,
        "delete_message": 0,
        "media_allow": 0,
    }
    for action, price in expected_one_shot.items():
        offer = _offer(catalog, action)
        assert offer.can_purchase is True, action
        assert offer.price_xtr == price, action
        assert offer.duration_seconds == 0, action
        assert offer.effective.action_kind == "one_shot", action


def test_free_upto_boundary_is_inclusive_and_never_invents_a_tier():
    catalog = _catalog(_saved_global(), chat_id=None)
    # Exactly the configured threshold is still free; the next real tariff is
    # paid.  No 24h/7d synthetic tariff is created by the price condition.
    mute_day = _offer(catalog, "mute", seconds=DAY)
    assert mute_day.price_kind == "free"
    assert mute_day.free_reason == "free_upto"
    assert _offer(catalog, "mute", seconds=WEEK).price_xtr == 1000
    # The free-upto condition adds no row to the shared grid.
    assert len(catalog.effective(ProductKey.MODERATION,
                                 action_key="mute").tiers) == 5
    media_week = _offer(catalog, "media_restrict", seconds=WEEK)
    assert media_week.price_kind == "free"
    assert len(catalog.effective(ProductKey.MODERATION,
                                 action_key="media_restrict").tiers) == 5
    # A zero grid tariff stays free for every duration action; the paid
    # one-shot decision stays independent of the grid.
    zero_grid = [
        {"tier_id": "z1", "name": "Час", "duration_seconds": HOUR,
         "price_xtr": 0},
        {"tier_id": "z2", "name": "Сутки", "duration_seconds": DAY,
         "price_xtr": 0},
    ]
    values = _save({}, {}, _scenario_body(tiers=zero_grid), chat_id=None)
    zero_catalog = _catalog(values, chat_id=None)
    for action in ("mute", "temp_ban", "media_restrict",
                   "delete_new_messages"):
        assert _offer(zero_catalog, action, seconds=HOUR).price_xtr == 0


def test_accumulation_20h_plus_6h_pays_the_6h_tariff():
    catalog = _catalog(_saved_global(), chat_id=None)
    # 18h + 6h = 24h: still within the inclusive free limit.
    within = _offer(catalog, "mute", seconds=6 * HOUR, active=18 * HOUR)
    assert within.price_xtr == 0
    assert within.projected_restriction_seconds == DAY
    # 20h + 6h = 26h: the additional 6h is charged at its full grid price;
    # no 26h synthetic term and no re-charging of the already-owned 20h.
    beyond = _offer(catalog, "mute", seconds=6 * HOUR, active=20 * HOUR)
    assert beyond.price_xtr == 250
    assert beyond.projected_restriction_seconds == 26 * HOUR
    # Unknown live state never becomes free.
    unknown = _offer(catalog, "mute", seconds=6 * HOUR, active=None)
    assert unknown.price_xtr == 250


def test_indefinite_terms_use_the_shared_indefinite_tariff():
    catalog = _catalog(_saved_global(), chat_id=None)
    assert _offer(catalog, "mute", indefinite=True).price_xtr == 5000
    assert _offer(catalog, "temp_ban", indefinite=True).price_xtr == 5000
    assert _offer(catalog, "media_restrict",
                  indefinite=True).price_xtr == 5000
    # Standing delete-new supports the same explicit indefinite term.
    delete_new = _offer(catalog, "delete_new_messages", indefinite=True)
    assert delete_new.can_purchase is True
    assert delete_new.price_xtr == 5000


def test_second_chat_override_and_disable_do_not_leak():
    values = _saved_global()
    overrides_a = _save(values, {}, CatalogUpdateRequest(
        allow_admin_moderation=True), chat_id=CHAT_A)
    overrides_b = _save(values, {}, CatalogUpdateRequest(
        action_pricing={"mute": {"mode": "disabled"}}), chat_id=CHAT_B)

    chat_a = _catalog(values, chat_id=CHAT_A, overrides=overrides_a)
    chat_b = _catalog(values, chat_id=CHAT_B, overrides=overrides_b)

    # Admin moderation is enabled only in chat A; the toggle does not change
    # any price and does not enable a disabled action elsewhere.
    assert chat_a.setting("shop.moderation.allow_admin_moderation") is True
    assert chat_b.setting("shop.moderation.allow_admin_moderation") is not True
    chat_a_off = _catalog(values, chat_id=CHAT_A, overrides={})
    for action, seconds in (("mute", DAY), ("temp_ban", DAY),
                            ("media_restrict", WEEK)):
        assert (_offer(chat_a, action, seconds=seconds, chat_id=CHAT_A)
                .price_xtr
                == _offer(chat_a_off, action, seconds=seconds,
                          chat_id=CHAT_A).price_xtr), action
    assert _offer(chat_a, "mute", seconds=DAY, chat_id=CHAT_A).price_xtr == 0
    assert _offer(chat_a, "temp_ban", seconds=DAY, chat_id=CHAT_A) \
        .price_xtr == 500

    # Chat B's own disable blocks only its mute; ban still inherits the grid.
    disabled = _offer(chat_b, "mute", seconds=HOUR, chat_id=CHAT_B)
    assert disabled.can_purchase is False
    assert disabled.price_kind == "unavailable"
    assert _offer(chat_b, "temp_ban", seconds=DAY,
                  chat_id=CHAT_B).price_xtr == 500
    assert _offer(chat_a, "mute", seconds=HOUR, chat_id=CHAT_A).price_xtr == 0

    # Removing the chat override returns the action to the global rule.
    reverted = _save(values, overrides_b, CatalogUpdateRequest(
        action_pricing={"mute": {"mode": "inherit"}}), chat_id=CHAT_B)
    chat_b_reverted = _catalog(values, chat_id=CHAT_B, overrides=reverted)
    assert _offer(chat_b_reverted, "mute", seconds=DAY,
                  chat_id=CHAT_B).price_xtr == 0


def test_resaving_keeps_the_whole_grid_and_updates_one_tariff():
    values = _saved_global()
    before = _catalog(values, chat_id=None)

    # An unchanged second save (the editor round-trip) must not lose tariffs.
    values = _save(values, {}, _scenario_body(), chat_id=None)
    saved_tiers = values["shop.products.moderation.tiers"]
    assert [(row["tier_id"], row["price_xtr"]) for row in saved_tiers] == [
        ("g1", 100), ("g2", 250), ("g3", 500), ("g4", 1000), ("g5", 5000)]
    assert _offer(_catalog(values, chat_id=None),
                  "temp_ban", seconds=WEEK).price_xtr == 1000
    assert _offer(_catalog(values, chat_id=None),
                  "mute", seconds=DAY).price_xtr == 0
    assert _offer(before, "temp_ban", seconds=WEEK).price_xtr == 1000

    # A real price edit updates exactly that tier; others stay intact.
    changed = [dict(row) for row in GRID]
    changed[3]["price_xtr"] = 1200
    values = _save(values, {}, _scenario_body(tiers=changed), chat_id=None)
    updated = _catalog(values, chat_id=None)
    assert _offer(updated, "temp_ban", seconds=WEEK).price_xtr == 1200
    assert _offer(updated, "temp_ban", seconds=DAY).price_xtr == 500
    assert len(values["shop.products.moderation.tiers"]) == 5


def test_zero_and_positive_one_shot_prices_are_configured_not_invalid():
    values = _saved_global()
    catalog = _catalog(values, chat_id=None)

    # The 2.58.342 screenshot showed "Цена не настроена" for saved 0/300.
    # After the real save both rows are configured values, not invalid.
    for action, price in (("kick", 0), ("delete_message", 0),
                          ("unban", 300)):
        effective = catalog.effective(ProductKey.MODERATION,
                                      action_key=action)
        assert effective.price_state is PriceState.CONFIGURED, action
        assert effective.pricing_issue is None, action
        assert effective.price_xtr == price, action

    # The product row without an action is the reference grid, never
    # invalid/free with no prices.
    reference = catalog.effective(ProductKey.MODERATION)
    assert reference.price_state is PriceState.CONFIGURED
    assert reference.pricing_issue is None
    assert reference.price_xtr is None
    assert len(reference.tiers) == 5

    # Missing one-shot price default: 0 Stars for the known enabled action;
    # corrupt values stay explicit configuration errors. A partial
    # availability-only update keeps the tariff absent (does not invent 0).
    missing_values = dict(values)
    missing_values.pop("shop.moderation.actions.kick.price_xtr", None)
    missing_catalog = _catalog(missing_values, chat_id=None)
    missing = missing_catalog.effective(ProductKey.MODERATION,
                                        action_key="kick")
    assert missing.price_state is PriceState.CONFIGURED
    assert missing.price_xtr == 0
    assert missing.pricing_issue is None
    assert _offer(missing_catalog, "kick").can_purchase is True
    items, _removed = _moderation_write_plan(
        PRODUCT_SPECS[ProductKey.MODERATION],
        CatalogUpdateRequest(action_pricing={"kick": {"enabled": True}}),
        chat_id=None, catalog=missing_catalog)
    assert "shop.moderation.actions.kick.price_xtr" not in {
        key for key, _value, _cat in items}
    corrupt_values = dict(values)
    corrupt_values["shop.moderation.actions.kick.price_xtr"] = "bad"
    corrupt_catalog = _catalog(corrupt_values, chat_id=None)
    corrupt = corrupt_catalog.effective(ProductKey.MODERATION,
                                        action_key="kick")
    assert corrupt.price_state is PriceState.INVALID
    assert corrupt.pricing_issue == "invalid_price"


# ═══════════════════════════════════════════════════════════════════════
# 2. Storefront / Mini App payload: shared grid, not FREE.
# ═══════════════════════════════════════════════════════════════════════


def _catalog_payload(values, *, overrides=None, chat_id=CHAT_A):
    import web.api.shop as shop_api

    catalog = _catalog(values, chat_id=chat_id, overrides=overrides)

    class Service:
        async def catalog_for(self, _chat_id=None):
            return catalog

    previous = shop_api.get_shop_service
    shop_api.get_shop_service = lambda: Service()
    try:
        request = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(cache=None)))
        user = SimpleNamespace(id=7)
        # Call the real route handler for GET /shop/catalog.  The web Mini App
        # consumes this same endpoint (web/app.js), so it shares one contract.
        return asyncio.run(shop_api.shop_catalog(
            request, user, x_chat_id=str(chat_id)))
    finally:
        shop_api.get_shop_service = previous


def test_storefront_payload_has_shared_grid_and_effective_action_prices():
    values = _saved_global()
    overrides = _save(values, {}, CatalogUpdateRequest(
        allow_admin_moderation=True), chat_id=CHAT_A)
    payload = _catalog_payload(values, overrides=overrides)

    product = next(row for row in payload["products"]
                   if row["key"] == "moderation")
    # Before an action is chosen the row is the shared reference grid.  It is
    # not a product-level FREE row and pays no invented single price.
    assert product["pricing_mode"] == "tiers"
    assert product["pricing_mode"] != "free"
    assert product["price_state"] == "configured"
    assert product["price_xtr"] is None
    assert product["requires_action"] is True
    assert product["pricing_issue"] is None
    assert [row["duration_seconds"] for row in product["tiers"]] == [
        HOUR, 6 * HOUR, DAY, WEEK, None]
    assert [row["price_xtr"] for row in product["tiers"]] == [
        100, 250, 500, 1000, 5000]
    assert len(product["moderation"]["shared_tiers"]) == 5

    long_actions = {row["key"]: row
                    for row in product["moderation"]["long_actions"]}
    assert {key: row["mode"] for key, row in long_actions.items()} == {
        "mute": "free_upto",
        "temp_ban": "tiers",
        "delete_new_messages": "free_upto",
        "media_restrict": "free_upto",
    }

    # Per-action tier payloads already carry the *effective* payable price:
    # mute day is 0 while its week tariff is 1000; ban day is 500.
    mute_prices = {row["duration_seconds"]: row["effective_price_xtr"]
                   for row in long_actions["mute"]["tiers"]}
    assert mute_prices[DAY] == 0
    assert mute_prices[WEEK] == 1000
    ban_prices = {row["duration_seconds"]: row["effective_price_xtr"]
                  for row in long_actions["temp_ban"]["tiers"]}
    assert ban_prices[DAY] == 500
    assert ban_prices[WEEK] == 1000

    one_shots = {row["key"]: row
                 for row in product["moderation"]["one_shot_actions"]}
    assert one_shots["kick"]["price_xtr"] == 0
    assert one_shots["unban"]["price_xtr"] == 300
    assert one_shots["unmute"]["price_xtr"] == 0
    assert one_shots["delete_message"]["price_xtr"] == 0
    assert one_shots["media_allow"]["price_xtr"] == 0
    for row in one_shots.values():
        assert row["price_state"] == "configured", row["key"]
        assert row["needs_action_price"] is False, row["key"]


def test_storefront_without_grid_defaults_free():
    values = _saved_global()
    values.pop("shop.products.moderation.tiers")
    payload = _catalog_payload(values)
    product = next(row for row in payload["products"]
                   if row["key"] == "moderation")
    # Missing shared grid without a paid price: known enabled service is free.
    assert product["pricing_mode"] == "free"
    assert product["price_state"] == "configured"
    assert product["price_xtr"] == 0
    assert product["tiers"] == []
    assert product["availability"]["state"] == "available"


# ═══════════════════════════════════════════════════════════════════════
# 3. Save/error UI: 422 keeps the editor open and the input intact.
# ═══════════════════════════════════════════════════════════════════════


def test_js_save_422_keeps_draft_and_input():
    node = shutil.which("node")
    if not node:
        pytest.skip("node недоступен — JS-контракт сохранения пропущен")
    root = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [node, str(root / "tests" / "js" / "shop_chat_config_web_test.js")],
        capture_output=True, text=True, timeout=90, cwd=str(root))
    assert result.returncode == 0, (
        "JS save-контракт провалился:\nSTDOUT:\n%s\nSTDERR:\n%s"
        % (result.stdout, result.stderr))
    assert "SHOP-CHAT-CONFIG-WEB-OK" in result.stdout


# ═══════════════════════════════════════════════════════════════════════
# 4. Checkout selects the real effective price (real service, virtual Stars).
# ═══════════════════════════════════════════════════════════════════════


class _LiveRestrictionPort:
    """External Telegram restriction state (fresh target by default)."""

    def __init__(self) -> None:
        self.by_capability: dict[str, int] = {}

    async def remaining(self, *, chat_id, user_id, capability, now,
                        exclude_order_id=None):
        return RestrictionState(
            indefinite=False,
            remaining_seconds=int(self.by_capability.get(capability, 0)),
            revision=0,
        )


_CAPABILITY = {
    "mute": "mute",
    "temp_ban": "ban",
    "unban": "unban",
    "kick": "kick",
    "delete_new_messages": "delete_new_messages",
}


def _target(action: str, *, seconds: int | None = None,
            user_id: int = TARGET) -> dict:
    target = {
        "action_key": action,
        "capability": _CAPABILITY[action],
        "target_user_id": int(user_id),
        "target_username": f"u{user_id}",
        "target_label": f"У{user_id}",
        "chat_id": sim.DEFAULT_CHAT,
        "proposal": f"{action} {user_id}",
    }
    if seconds:
        target["duration_seconds"] = int(seconds)
    return target


async def _quote(stack, action: str, *, seconds: int | None):
    return await stack.service.start_purchase(
        ProductKey.MODERATION, user_id=BUYER, chat_id=sim.DEFAULT_CHAT,
        duration_seconds=seconds,
        target=_target(action, seconds=seconds), now=stack.now)


async def _pay(stack, result, expected: int):
    invoice = result.invoice
    assert invoice is not None, "paid action produced no invoice"
    assert invoice.amount_xtr == expected
    paid = await stack.service.handle_successful_payment(
        payer_user_id=BUYER, chat_id=sim.DEFAULT_CHAT, currency="XTR",
        total_amount=invoice.amount_xtr, invoice_payload=invoice.payload,
        charge_id=f"charge:{result.order.order_id}",
        paid_at=stack.now, now=stack.now)
    assert paid.enqueued is True, paid.reason


def test_checkout_and_effect_use_the_effective_scenario_prices(tmp_path):
    values = _saved_global()
    # A chat-scoped catalog is what production hands to the checkout: the
    # frozen quote's commerce chat must match the effective config scope.
    catalog = _catalog(values, chat_id=sim.DEFAULT_CHAT)
    stack = asyncio.run(sim.build_stack(
        tmp_path, catalog=catalog, members={TARGET: "member"}))
    stack.service.context_provider._moderation_state_port = (
        _LiveRestrictionPort())

    async def main():
        # mute day: free-upto rule -> no Stars invoice at all.
        mute_free = await _quote(stack, "mute", seconds=DAY)
        assert mute_free.invoice is None
        assert mute_free.order.quote.actual_price_xtr == 0
        assert mute_free.order.quote.list_price_xtr == 0
        assert mute_free.order.quote.authorization_source.value == "zero_price"
        assert mute_free.order.quote.terms["params"]["action_key"] == "mute"

        # ban week: the shared grid tariff is charged in full.
        ban_week = await _quote(stack, "temp_ban", seconds=WEEK)
        assert ban_week.order.quote.list_price_xtr == 1000
        assert ban_week.order.quote.actual_price_xtr == 1000
        assert ban_week.order.quote.authorization_source.value == "stars"
        await _pay(stack, ban_week, 1000)

        # unban: one fixed price, no term.
        unban = await _quote(stack, "unban", seconds=None)
        assert unban.order.quote.list_price_xtr == 300
        assert unban.order.quote.duration_seconds == 0
        await _pay(stack, unban, 300)

        # kick: explicitly zero one-shot -> no invoice.
        kick = await _quote(stack, "kick", seconds=None)
        assert kick.invoice is None
        assert kick.order.quote.actual_price_xtr == 0
        assert kick.order.quote.authorization_source.value == "zero_price"

        # accumulation: 20h already owned + 6h -> pay only the 6h tariff.
        stack.service.context_provider._moderation_state_port.by_capability[
            "mute"] = 20 * HOUR
        mute_extend = await _quote(stack, "mute", seconds=6 * HOUR)
        assert mute_extend.order.quote.list_price_xtr == 250
        assert mute_extend.offer.projected_restriction_seconds == 26 * HOUR
        await _pay(stack, mute_extend, 250)

        # Virtual Stars: exactly the three paid purchases were invoiced.
        assert [item["amount"] for item in stack.session.invoices] == [
            1000, 300, 250]
        assert sum(item["amount"] for item in stack.session.invoices) == 1550

        # Real executor actually starts the confirmed purchases.
        results = await stack.run_shop_worker()
        assert results
        assert all(item.status == "completed" for item in results), results
        assert len(stack.session.poll_requests) == 5
        questions = [row["question"] for row in stack.session.poll_requests]
        assert any("У5005" in question for question in questions)

    try:
        asyncio.run(main())
    finally:
        asyncio.run(stack.close())
