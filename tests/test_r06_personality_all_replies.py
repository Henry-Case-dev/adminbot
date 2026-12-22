"""R06 rev2: unified temporary personality across every visible reply route."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from services import chat_params, hot_config as hot
from services import prompt_composer as pc
from services import shop_personality_session as sps
from services.shop_catalog import ProductKey
from services.shop_personality_effect import PersonalityEffect
from tests.support.r06_personality_scenarios import (
    SCENARIO_IDS, run_all_scenarios, scenario_variant_matrix,
)
from tests.support.r06_personality_sim import (
    BASE_CORE, BUYERS, CHAT_X, CHAT_Y, ROLES, CacheSimulator, R06World,
    RecordingLLM, RoleStore,
)


@pytest.mark.asyncio
async def test_all_73_scenarios_variants_mechanism_matrix():
    with R06World() as world:
        results = await run_all_scenarios(
            world, variants=("O", "A", "B"), include_cd=True)
    assert len(SCENARIO_IDS) == 73
    matrix = scenario_variant_matrix(include_cd=True)
    assert len(results) == len(matrix) == 231
    bad = [r.as_dict() for r in results if not r.passed]
    assert not bad, bad[:3]
    per_id = {}
    for res in results:
        per_id.setdefault(res.scenario_id, set()).add(res.variant)
    assert len(per_id) == 73
    for sid, variants in per_id.items():
        assert {"O", "A", "B"} <= variants
    for sid in ("D03", "I01", "N01", "F01", "S01", "K01"):
        assert {"C", "D"} <= per_id[sid]


@pytest.mark.asyncio
async def test_real_shop_activation_purchase_cancel_and_idempotency(tmp_path):
    from tests.test_shop_acceptance_virtual_e2e import (
        make_stack, settings_values,
    )
    values = settings_values()
    values["shop.products.personality.pricing_mode"] = "tiers"
    values["shop.products.personality.tiers"] = [{
        "tier_id": "hour", "name": "Час", "duration_seconds": 3600,
        "price_xtr": 10, "order": 0,
    }]
    stack = await make_stack(tmp_path, values=values)
    chat_id = int(stack.session.chat_id)
    buyer = 7001
    cache = CacheSimulator()
    store = RoleStore(cache)
    effect = PersonalityEffect(db=stack.db, overrides=store,
                               now_fn=lambda: stack.now)
    stack.effects.register(ProductKey.PERSONALITY, effect.handler)
    old_hot = hot.get_config_cache()
    old_chat = chat_params.get_chat_params_cache()
    old_now = sps._now
    now_ts = stack.now.timestamp()
    sps._now = lambda: now_ts
    try:
        chat_params.set_chat_params_cache(cache)
        hot.set_config_cache(type("Hot", (), {
            "get": lambda self, key, default=None: (
                {"enabled": True, "detail_level": "full",
                 "full_text": BASE_CORE, "compact_text": BASE_CORE}
                if key == "character.core" else default),
        })())
        started = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=buyer, chat_id=chat_id,
            now=stack.now, duration_seconds=3600,
            target={"text": ROLES["A"]})
        assert started.invoice is not None
        paid = await stack.service.handle_successful_payment(
            payer_user_id=buyer, chat_id=chat_id, currency="XTR",
            total_amount=int(started.invoice.amount_xtr),
            invoice_payload=started.invoice.payload, charge_id="charge-r06",
            paid_at=stack.now, now=stack.now)
        assert paid.enqueued is True
        worker = await stack.run_shop_worker()
        assert any(r.status == "completed" for r in worker)
        doc = await store.get(chat_id)
        assert doc and doc["core_text"] == ROLES["A"]
        assert doc["source"] == "temporary"
        # repeated confirmation delivery does not duplicate or re-apply
        replay = await stack.service.handle_successful_payment(
            payer_user_id=buyer, chat_id=chat_id, currency="XTR",
            total_amount=int(started.invoice.amount_xtr),
            invoice_payload=started.invoice.payload, charge_id="charge-r06",
            paid_at=stack.now, now=stack.now)
        assert replay.enqueued is False
        assert await stack.run_shop_worker() == []
        assert (await store.get(chat_id))["core_text"] == ROLES["A"]
        ref = await pc.resolve_core_ref(chat_id)
        assert pc.core_is_temporary(ref) and ref.text == ROLES["A"]
        order = stack.orders.store.get(started.order.order_id)
        assert await effect.cancel(order, reason="buyer_cancel",
                                   actor_source="shop_panel") is True
        assert await store.get(chat_id) is None
        pc.reset_state()
        restored = await pc.resolve_core_ref(chat_id)
        assert not pc.core_is_temporary(restored)
    finally:
        sps._now = old_now
        chat_params.set_chat_params_cache(old_chat)
        hot.set_config_cache(old_hot)
        pc.reset_state()
        await stack.close()


@pytest.mark.asyncio
async def test_cache_timeout_truthful_degradation_without_foreign_role(
        monkeypatch):
    monkeypatch.setattr(pc, "_PERSONALITY_READ_TIMEOUT", 0.05)
    with R06World() as w:
        chat_params.set_chat_params_cache(w.cache)
        w.activate("B", chat_id=CHAT_X, buyer=BUYERS["igor"])
        w.cache.fail_checked = True
        w.cache.delay_fresh = 0.2
        pc.reset_state()
        ref = await pc.resolve_core_ref(CHAT_X)
        assert ref.degraded is True
        assert ref.resolution_state == "unavailable"
        assert not pc.core_is_temporary(ref)
        assert all(ROLES[r] not in (ref.text or "")
                   for r in ("A", "B", "C", "D"))
        system, manifest = await w.system_for(CHAT_X, run_id="timeout-check")
        assert manifest is not None
        assert manifest.flags.get("personality_degraded") is True
        assert ROLES["B"] not in system


@pytest.mark.asyncio
async def test_metadata_dedup_not_substring_based():
    with R06World() as w:
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])
        base = f"БАЗОВЫЙ КАНАЛ. В user-части упомянуто: {ROLES['A']}"
        # Without metadata the role layer is rendered (base text is not a
        # substitute for the formal layer).
        sys1, m1 = await w.system_for(
            CHAT_X, run_id="meta-1", base_prompt=base)
        assert sys1.count(ROLES["A"]) == 2
        assert any(t.layer == "core" and t.rendered for t in m1.layers)
        # Explicit pre-rendered metadata (reused request) suppresses the
        # duplicate role injection without scanning prompt text.
        sys2, m2 = await w.system_for(
            CHAT_X, run_id="meta-2", base_prompt=base,
            pre_rendered_layers={"core": True})
        assert sys2.count(ROLES["A"]) == 1
        core_trace = [t for t in m2.layers if t.layer == "core"][0]
        assert core_trace.rendered is False
        assert core_trace.skip_reason == "already_rendered_metadata"


@pytest.mark.asyncio
async def test_authorial_builder_exception_keeps_pinned_role(monkeypatch):
    with R06World() as w:
        w.activate("B", chat_id=CHAT_X, buyer=BUYERS["igor"])
        from services import mca_authorial_speech as au

        def _boom(plan):
            raise RuntimeError("composer build failure")

        monkeypatch.setattr(pc, "compose_prompt", _boom)
        system, manifest = await au.authorial_system(
            chat_id=CHAT_X, writer="nostalgia_writer", genre="nostalgia",
            legacy_canon="NOSTALGIA PROMPT UNCHANGED",
            core_canon="NOSTALGIA CORE CANON UNCHANGED")
        assert manifest is None
        assert system.count(ROLES["B"]) == 1
        assert "<Genre_Nostalgia>" in system
        assert "NOSTALGIA CORE CANON UNCHANGED" in system


@pytest.mark.asyncio
async def test_templates_exact_outside_temporary_and_voiced_inside():
    with R06World() as w:
        llm = RecordingLLM("В роли: уточни, что именно нужно.")
        template = "Уточни, что именно нужно."
        # O: exact legacy template, no model call
        w.reset_state()
        text_o = await pc.authorial_template(
            chat_id=CHAT_X, llm=llm, template=template,
            instruction="уточни", situation=template)
        assert text_o == template and not llm.calls
        # A: role-voiced via existing short-reply path
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])
        text_a = await pc.authorial_template(
            chat_id=CHAT_X, llm=llm, template=template,
            instruction="уточни", situation=template)
        assert text_a == "В роли: уточни, что именно нужно."
        assert llm.calls
        system = llm.calls[-1]["messages"][0]["content"]
        assert system.count(ROLES["A"]) == 1
