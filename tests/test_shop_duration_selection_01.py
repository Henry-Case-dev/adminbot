"""COMPOSITION-F1-r3 — formal Mini App duration/tier selection contract.

The rendered tariff buttons must not be a client-side price copy or a no-op.
They submit a formal ``(session_id, fingerprint, tier_id, duration_seconds,
indefinite)`` to ``/api/shop/duration``; the canonical intake compares the
opaque fingerprint on the same loaded session, resolves the live server tier,
and returns a new preview/fingerprint.  No order/invoice/effect is created
until the normal explicit ``/api/shop/confirm``.
"""
from __future__ import annotations

import json
import types

import pytest
from fastapi.testclient import TestClient

from handlers import shop as handlers_shop
from handlers import shop_votes as handlers_shop_votes
from services import shop_moderation_intake as intake_mod
from services.shop_moderation_intake import (
    STATUS_ERROR,
    STATUS_NOT_OWNER,
    STATUS_PREVIEW,
    STATUS_PURCHASED,
    STATUS_UNAVAILABLE,
)
from web.api import deps as deps_mod
from web.app import create_app

from tests.test_shop_moderation_intake import (
    BUYER,
    CHAT,
    OTHER,
    TARGET,
    TEST_TOKEN,
    _Cache,
    _close,
    _headers,
    _reply,
    _stack,
    _tier,
)


def _web(tmp_path, monkeypatch, *, tiers, payload=None, aliases=None):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    stack = _stack(
        tmp_path, llm_payload=payload or (lambda messages: json.dumps({
            "capability": "mute", "duration_seconds": 86400,
            "target_ref": "p1", "needs_clarification": False})),
        tiers=tiers, aliases=aliases or {str(TARGET): "Лёха"})
    handlers_shop.setup_shop(stack.service)
    handlers_shop_votes.setup_shop_votes(intake=stack.intake, lifecycle=None)
    client = TestClient(create_app(_Cache()))
    client.stack = stack
    return client, stack


def _close_web(client):
    handlers_shop.setup_shop(None)
    handlers_shop_votes.setup_shop_votes(intake=None, lifecycle=None)
    _close(client.stack)
    client.close()


def _preview(client, text: str = "первого на день") -> dict:
    resp = client.post("/api/shop/describe", headers=_headers(BUYER),
                       json={"product_key": "moderation", "text": text})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == STATUS_PREVIEW, body
    return body


def _select(client, preview: dict, *, tier_id=None, seconds=None,
            indefinite=False, fingerprint=None, user=BUYER):
    body = {
        "session_id": preview["session_id"],
        "fingerprint": (preview["preview"]["fingerprint"]
                        if fingerprint is None else fingerprint),
        "tier_id": tier_id,
        "duration_seconds": seconds,
        "indefinite": bool(indefinite),
    }
    return client.post("/api/shop/duration", headers=_headers(user),
                       json=body)


def _confirm(client, session_id: str, fingerprint: str, *, user=BUYER):
    return client.post("/api/shop/confirm", headers=_headers(user),
                       json={"session_id": session_id,
                             "fingerprint": fingerprint})


def _orders(stack):
    return stack.orders.store.list_by_user(BUYER)


@pytest.fixture
def web(tmp_path, monkeypatch):
    client, stack = _web(
        tmp_path, monkeypatch,
        tiers=[_tier(86400, 50, "1 день"), _tier(172800, 90, "2 дня")])
    try:
        yield client
    finally:
        _close_web(client)


def test_web_duration_selects_own_server_tier_and_requires_fresh_confirm(web):
    stack = web.stack
    first = _preview(web)
    assert first["preview"]["duration_seconds"] == 86400
    assert first["preview"]["price_xtr"] == 50
    options = first["preview"]["duration_options"]
    other = next(item for item in options
                 if int(item.get("seconds") or 0) == 172800)
    assert other["price_text"] == "90 ⭐"

    selected = _select(web, first, tier_id=other["tier_id"],
                       seconds=other["seconds"])
    assert selected.status_code == 200, selected.text
    body = selected.json()
    assert body["status"] == STATUS_PREVIEW, body
    assert body["preview"]["duration_seconds"] == 172800
    assert body["preview"]["price_xtr"] == 90
    assert body["preview"]["tier_id"] == other["tier_id"]
    assert body["preview"]["fingerprint"] != first["preview"]["fingerprint"]
    # Selection is not consent/payment.
    assert _orders(stack) == []
    assert stack.bot.invoices == []

    # The old 50 ⭐ card cannot confirm the selected 90 ⭐ offer.
    stale = _confirm(web, first["session_id"],
                     first["preview"]["fingerprint"])
    assert stale.json()["status"] == STATUS_PREVIEW, stale.json()
    assert stale.json()["refreshed"] is True
    assert stale.json()["preview"]["price_xtr"] == 90
    assert _orders(stack) == []
    assert stack.bot.invoices == []

    fresh = _confirm(web, first["session_id"],
                     body["preview"]["fingerprint"])
    assert fresh.json()["status"] == STATUS_PURCHASED, fresh.json()
    orders = _orders(stack)
    assert len(orders) == 1
    assert orders[0].quote.duration_seconds == 172800
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 90


def test_web_duration_canonical_duration_is_durable_one_representation(
        tmp_path, monkeypatch):
    """F3 durability: when the same stable tier id changes its live duration,
    the preview, flat session intent and nested params must all carry the live
    term — never the old shown/client duration next to the new one."""
    # The shown card still says d1 = 1 day (50).  The live catalog changes the
    # SAME id d1 to 3 days (120) before the formal button click.
    client, stack = _web(
        tmp_path, monkeypatch,
        tiers=[{"tier_id": "d1", "duration_seconds": 86400,
                "price_xtr": 50, "name": "1 день"},
               {"tier_id": "d2", "duration_seconds": 172800,
                "price_xtr": 90, "name": "2 дня"}])
    try:
        from tests.test_shop_moderation_intake import _catalog
        first = _preview(client)
        assert first["preview"]["tier_id"] == "d1"
        stack.service.catalog = _catalog(tiers=[
            {"tier_id": "d1", "duration_seconds": 259200,
             "price_xtr": 120, "name": "3 дня"},
            {"tier_id": "d2", "duration_seconds": 172800,
             "price_xtr": 90, "name": "2 дня"},
        ])
        selected = _select(client, first, tier_id="d1", seconds=86400)
        body = selected.json()
        assert body["status"] == STATUS_PREVIEW, body
        assert body["preview"]["duration_seconds"] == 259200
        assert body["preview"]["price_xtr"] == 120
        session = stack.vote_store.session(first["session_id"])
        intent = session.intent
        assert intent["duration_seconds"] == 259200
        assert intent["tier_id"] == "d1"
        # The nested params are the durable quote/execution representation;
        # they must not keep the contradictory old 86400.
        assert int(intent["params"]["duration_seconds"]) == 259200
    finally:
        _close_web(client)


def test_web_duration_contradictory_client_duration_uses_server_tier(web):
    stack = web.stack
    first = _preview(web)
    other = next(item for item in first["preview"]["duration_options"]
                 if int(item.get("seconds") or 0) == 172800)
    # Contradictory: the stable tier id is canonical; the server duration wins.
    selected = _select(web, first, tier_id=other["tier_id"], seconds=86400)
    body = selected.json()
    assert body["status"] == STATUS_PREVIEW, body
    assert body["preview"]["duration_seconds"] == 172800
    assert body["preview"]["price_xtr"] == 90
    assert body["preview"]["tier_id"] == other["tier_id"]
    assert _orders(stack) == []


def test_web_duration_stale_missing_foreign_and_unsupported_zero_effects(web):
    stack = web.stack
    first = _preview(web)
    old_fp = first["preview"]["fingerprint"]

    # Stale opaque FP: current honest preview, no mutation, no order.
    stale = _select(web, first, fingerprint="deadbeef1234",
                    tier_id=None, seconds=172800)
    stale_body = stale.json()
    assert stale_body["status"] == STATUS_PREVIEW, stale_body
    assert stale_body["refreshed"] is True
    assert stale_body["preview"]["fingerprint"] != "deadbeef1234"
    assert stale_body["preview"]["duration_seconds"] == 86400
    assert stale_body["preview"]["price_xtr"] == 50
    assert _orders(stack) == []
    assert stack.bot.invoices == []

    # The new route requires the opaque card version.
    missing = _select(web, first, fingerprint="")
    assert missing.status_code == 422, missing.text
    assert _orders(stack) == []

    # Foreign session: fail closed, never mutate the buyer's card.
    foreign = _select(web, first, user=OTHER, seconds=172800)
    assert foreign.json()["status"] in (STATUS_NOT_OWNER, "not_found"), \
        foreign.json()
    assert _orders(stack) == []

    # Unsupported/unknown option: current card, no fake selection.
    unsupported = _select(web, first, tier_id="no-such-tier",
                          seconds=172800)
    unsupported_body = unsupported.json()
    assert unsupported_body["status"] == STATUS_PREVIEW, unsupported_body
    assert unsupported_body["preview"]["duration_seconds"] == 86400
    assert unsupported_body["preview"]["price_xtr"] == 50
    assert _orders(stack) == []
    assert stack.bot.invoices == []

    # The original card still confirms normally exactly once.
    confirmed = _confirm(web, first["session_id"], old_fp)
    assert confirmed.json()["status"] == STATUS_PURCHASED, confirmed.json()
    assert len(_orders(stack)) == 1


def test_web_duration_indefinite_is_actual_indefinite_not_zero(
        tmp_path, monkeypatch):
    client, stack = _web(
        tmp_path / "indef", monkeypatch,
        tiers=[_tier(86400, 50, "1 день"),
               {"tier_id": "inf", "name": "Бессрочно",
                "indefinite": True, "price_xtr": 120}])
    try:
        preview = _preview(client)
        infinite = next(item for item in preview["preview"]["duration_options"]
                        if item.get("indefinite") is True)
        selected = _select(client, preview, tier_id=infinite["tier_id"],
                           seconds=None, indefinite=True)
        body = selected.json()
        assert body["status"] == STATUS_PREVIEW, body
        assert body["preview"]["intent"]["indefinite"] is True
        assert body["preview"]["duration_seconds"] is None
        assert body["preview"]["price_xtr"] == 120
        assert _orders(stack) == []
        confirmed = _confirm(client, preview["session_id"],
                             body["preview"]["fingerprint"])
        assert confirmed.json()["status"] == STATUS_PURCHASED, confirmed.json()
        assert len(_orders(stack)) == 1
    finally:
        _close_web(client)


def test_expected_fingerprint_guard_and_final_revision_cas(tmp_path,
                                                          monkeypatch):
    client, stack = _web(
        tmp_path, monkeypatch,
        tiers=[_tier(86400, 50, "1 день"), _tier(172800, 90, "2 дня")])
    try:
        first = _preview(client)
        other = next(item for item in first["preview"]["duration_options"]
                     if int(item.get("seconds") or 0) == 172800)
        store = stack.vote_store
        original_verify = intake_mod.moderation.verify_target

        async def racing_verify(*args, **kwargs):
            facts = await original_verify(*args, **kwargs)
            # Another writer advances the session after the FP check but
            # before the final expected_revision CAS.
            session = store.session(first["session_id"])
            if session is not None and session.state == "preview":
                await store.run_async(
                    "update_session", first["session_id"],
                    revision=int(session.revision) + 1,
                    expected_revision=int(session.revision))
            return facts

        monkeypatch.setattr(intake_mod.moderation, "verify_target",
                            racing_verify)
        raced = _select(client, first, tier_id=other["tier_id"],
                        seconds=other["seconds"])
        body = raced.json()
        # The CAS lost: the current card is returned, the requested term did
        # not overwrite it, and nothing was ordered.
        assert body["status"] == STATUS_PREVIEW, body
        assert body["refreshed"] is True
        assert body["preview"]["duration_seconds"] == 86400
        assert body["preview"]["price_xtr"] == 50
        assert _orders(stack) == []
        assert stack.bot.invoices == []
    finally:
        _close_web(client)


@pytest.mark.asyncio
async def test_edit_field_without_expected_fingerprint_keeps_legacy_cas(
        tmp_path):
    """Telegram/legacy edit_field callers keep their existing contract."""
    stack = _stack(
        tmp_path, tiers=[_tier(86400, 50, "1 день"),
                         _tier(172800, 90, "2 дня")])
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert preview.status == STATUS_PREVIEW, preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="duration", duration_seconds=172800)
        assert edited.status == STATUS_PREVIEW, edited
        assert edited.preview["price_xtr"] == 90
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)
