"""Focused checks for release 2.58.356 UI/copy/legacy-admin-debt fixes."""
from __future__ import annotations

from types import SimpleNamespace

from services import shop_commercial_display as display
from services import shop_moderation_intent as intent_mod
from services import shop_panel
from services.shop_moderation_intake import IntakeOutcome
from services.shop_catalog import ProductKey
from web.api.memory_agi import _dream_log_out


def test_star_glyph_canonical_across_shop_price_surfaces():
    assert shop_panel.price_label(10) == "10 ★"
    assert shop_panel.cta_label(10) == "Оформить — 10 ★"
    assert shop_panel.confirm_cta_label(ProductKey.MODERATION, 7) == (
        "Оплатить 7 ★")
    offer = SimpleNamespace(
        effective_price_xtr=12, base_price_xtr=12, price_xtr=12,
        price_state=None, authorization_options=(), free_reason="")
    projected = display.offer_price_display(offer)
    assert projected.public_label == "12 ★"
    assert projected.payable_label == "12 ★"
    order = SimpleNamespace(
        payment=SimpleNamespace(amount_xtr=15), quote=None, refund=None)
    assert display.order_price_display(order).display_label == "15 ★"
    assert "⭐" not in shop_panel.price_label(10)
    assert "⭐" not in shop_panel.cta_label(10)


def test_intake_renderer_normalizes_legacy_star_and_emits_canonical():
    session = SimpleNamespace(token="tok", chat_id=-100,
                              tariff_deadline_epoch=None)
    outcome = IntakeOutcome(
        status="preview", text="Цена: 50 ⭐ и снова 50 ⭐️",
        preview={"price_xtr": 50, "free": False, "fingerprint": "fp"})
    view = shop_panel.intake_view(session, outcome)
    assert "50 ★" in view.text
    assert "⭐" not in view.text
    labels = [b.text for row in view.rows for b in row]
    assert "Оплатить 50 ★" in labels
    assert all("⭐" not in label for label in labels)


def test_legacy_star_price_text_is_parsed_but_rendered_canonical():
    intent = intent_mod.IntentDraft(
        capability=intent_mod.CAP_MUTE, target_user_id=5005,
        target_label="У5005", duration_seconds=3600)
    paid = intent_mod.build_terms_text(
        intent, quorum=0, poll_seconds=600, price_text="75 ⭐",
        cleanup_guaranteed=True, free=False)
    assert "Оплачено: 75 ★" in paid
    assert "⭐" not in paid
    free = intent_mod.build_terms_text(
        intent, quorum=0, poll_seconds=600, price_text="0 ⭐",
        cleanup_guaranteed=True, free=None)
    assert "Бесплатно." in free
    owner = intent_mod.build_owner_confirmation_text(
        intent, price_text="100 ⭐", free=False, initiator_is_owner=True)
    assert "Стоимость: 100 ★." in owner
    assert "⭐" not in owner


def test_dream_log_exposes_legacy_gate_skip_origin_without_db_rewrite():
    base = {"chat_id": -100, "run_at": 1, "source_ids": None,
            "belief_id": None, "tokens": 0}
    legacy = _dream_log_out({
        **base, "id": 1, "kind": "skipped", "cluster_id": None,
        "status": "budget_skip"})
    real_budget = _dream_log_out({
        **base, "id": 2, "kind": "skipped", "cluster_id": 7,
        "status": "budget_skip"})
    gate = _dream_log_out({
        **base, "id": 3, "kind": "skipped", "cluster_id": None,
        "status": "gate_disabled"})
    deep_budget = _dream_log_out({
        **base, "id": 4, "kind": "deep_skip", "cluster_id": None,
        "status": "budget_skip"})
    assert legacy["status"] == "budget_skip"
    assert legacy["skip_origin"] == "legacy_gate_skip"
    assert real_budget["skip_origin"] == "budget"
    assert gate["skip_origin"] == "gate_disabled"
    assert deep_budget["skip_origin"] == "budget"
