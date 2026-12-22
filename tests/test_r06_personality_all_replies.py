"""R06 rev2: unified temporary personality across every visible reply route."""
from __future__ import annotations

import asyncio
import json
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
    from tests.support.r06_real_world import RealR06World
    async with RealR06World() as world:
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
    import re

    def _echo(messages, kwargs):
        user = "\n".join(str(m.get("content") or "") for m in messages
                         if m.get("role") == "user")
        toks = list(dict.fromkeys(re.findall(r"\{\{F\d+\}\}", user)))
        return ("В роли: " + " ".join(toks)).strip() if toks else "В роли: ок"

    with R06World() as w:
        llm = RecordingLLM(_echo)
        template = "Уточни, что именно нужно."
        mixed_template = pc.ProtectedText(
            template, protected=(template,), authorial=True)
        # O: exact legacy template, no model call
        w.reset_state()
        text_o = await pc.authorial_template(
            chat_id=CHAT_X, llm=llm, template=mixed_template,
            instruction="уточни", situation=template,
            allow_commentary=True)
        assert text_o == template and not llm.calls
        # A: role-voiced via the explicit structured authorial contract (exact
        # protected template + declared free authorial segment).
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])
        text_a = await pc.authorial_template(
            chat_id=CHAT_X, llm=llm, template=mixed_template,
            instruction="уточни", situation=template,
            allow_commentary=True)
        assert text_a == "В роли: Уточни, что именно нужно."
        assert llm.calls
        system = llm.calls[-1]["messages"][0]["content"]
        assert system.count(ROLES["A"]) == 1
        # Broad allow_commentary=True on a plain deterministic template does
        # not unlock model prose.
        llm.reset()
        broad = await pc.authorial_template(
            chat_id=CHAT_X, llm=llm, template=template,
            instruction="уточни", situation=template,
            allow_commentary=True)
        assert broad == template
        # Default deterministic contract: no extra model speech at all,
        # punctuated or unpunctuated; any deviation keeps exact legacy.
        llm.responder = "В роли: {{F1}}"
        llm.reset()
        deterministic = await pc.authorial_template(
            chat_id=CHAT_X, llm=llm, template=template,
            instruction="уточни", situation=template)
        assert deterministic == template
        # Model ignoring the mandatory token falls back to exact legacy text.
        llm.responder = "В роли: уточни по-своему"
        llm.reset()
        bad = await pc.authorial_template(
            chat_id=CHAT_X, llm=llm, template=mixed_template,
            instruction="уточни", situation=template,
            allow_commentary=True)
        assert bad == template and llm.calls


@pytest.mark.asyncio
async def test_personality_state_distinguishes_all_overlay_states(caplog):
    import logging

    with R06World() as w:
        chat_params.set_chat_params_cache(w.cache)
        # absent
        pc.reset_state()
        ref_absent = await pc.resolve_core_ref(CHAT_X)
        assert ref_absent.resolution_state == "absent"
        # active
        doc = w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"],
                         duration=3600)
        pc.reset_state()
        ref_active = await pc.resolve_core_ref(CHAT_X)
        assert ref_active.resolution_state == "active"
        assert pc.core_is_temporary(ref_active)
        # expired (read-time boundary; no timer)
        w.clock["now"] += 3601
        pc.reset_state()
        with caplog.at_level(logging.INFO):
            ref_expired = await pc.resolve_core_ref(CHAT_X)
        assert ref_expired.resolution_state == "expired"
        assert not pc.core_is_temporary(ref_expired)
        assert "timeout=expired" not in (ref_expired.degradation or "")
        # cleared
        cleared = dict(doc, status="cleared")
        w.cache.ensure(CHAT_X)["overrides"]["shop.personality"] = cleared
        pc.reset_state()
        ref_cleared = await pc.resolve_core_ref(CHAT_X)
        assert ref_cleared.resolution_state == "cleared"
        # disabled
        disabled = dict(doc, enabled=False)
        w.cache.ensure(CHAT_X)["overrides"]["shop.personality"] = disabled
        pc.reset_state()
        ref_disabled = await pc.resolve_core_ref(CHAT_X)
        assert ref_disabled.resolution_state == "disabled"
        # invalid (non-finite/missing expiry)
        invalid = dict(doc)
        invalid["expires_at"] = "not-a-timestamp"
        w.cache.ensure(CHAT_X)["overrides"]["shop.personality"] = invalid
        pc.reset_state()
        ref_invalid = await pc.resolve_core_ref(CHAT_X)
        assert ref_invalid.resolution_state == "invalid"
        # unavailable (cache and fresh source both fail)
        w.activate("B", chat_id=CHAT_X, buyer=BUYERS["igor"], duration=3600)
        w.cache.fail_checked = True
        w.cache.fail_fresh = True
        pc.reset_state()
        with caplog.at_level(logging.WARNING):
            ref_down = await pc.resolve_core_ref(CHAT_X)
        assert ref_down.resolution_state == "unavailable"
        assert ref_down.degraded is True
        assert any("personality unavailable" in rec.getMessage()
                   for rec in caplog.records)
        # diagnostics log for non-absent base states (expired/cleared/...)
        assert any("personality overlay state" in rec.getMessage()
                   for rec in caplog.records)


@pytest.mark.asyncio
async def test_production_reused_continuation_and_correction_use_metadata(
        monkeypatch):
    from tests.support.r06_real_world import (
        CHAT_X as REAL_CHAT_X, RealR06World,
    )

    async with RealR06World() as w:
        await w.reset()
        await w.activate("A", buyer=BUYERS["igor"], duration=3600,
                         chat_id=REAL_CHAT_X)
        w.llm.finish_first = "length"
        w.llm.response_text = "Первая часть ответа."
        w.llm.continuation_text = " Вторая часть ответа."
        seen = []
        orig_compose = pc.compose_prompt

        def _spy(plan):
            seen.append(dict(getattr(plan, "pre_rendered_layers", {}) or {}))
            return orig_compose(plan)

        monkeypatch.setattr(pc, "compose_prompt", _spy)
        r = await w.direct_turn(BUYERS["pavel"], "Расскажи историю")
        # Complete manifest (core+identity rendered) is reused without any
        # duplicate injection plan being composed.
        l2 = [c for c in w.llm.calls
              if (c.get("kwargs") or {}).get("step") == "l2_writer"]
        cont = [c for c in w.llm.calls
                if (c.get("kwargs") or {}).get("step") == "l2_continuation"]
        assert l2 and cont
        assert "Первая часть ответа." in r["last_text"]
        assert "Вторая часть ответа." in r["last_text"]
        assert w.system_text(cont[-1]) == w.system_text(l2[-1])
        assert w.system_text(cont[-1]).count(ROLES["A"]) == 1

        # summary L2 correction rebuilds its reused request via metadata too
        from services.summary_l2_writer import run_l2
        from tests.support.r06_personality_scenarios import _summary_package
        seen.clear()
        w.llm.scripts = [
            "not json",
            json.dumps({"schema_version": 1, "title": "Итог",
                        "paragraphs": [{"text": "Павел предложил пятницу.",
                                        "emphasis": None}]},
                       ensure_ascii=False),
        ]
        res = await run_l2(
            w.llm, _summary_package(), chat_id=REAL_CHAT_X,
            correlation_id="r06-correction-meta",
            system_prompt="SUMMARY L2 GENRE CANON")
        assert res.usable
        # Summary L2 deliberately has no separate identity layer; its manifest
        # records that skip and reuse keeps the complete core request without
        # reintroducing identity or duplicating the role.
        assert all(not (layers.get("identity") is True) for layers in seen)
        correction_calls = [
            c for c in w.llm.calls
            if "SUMMARY L2 GENRE CANON" in w.system_text(c)]
        assert len(correction_calls) >= 2
        assert all(w.system_text(c).count(ROLES["A"]) == 1
                   for c in correction_calls)


@pytest.mark.asyncio
async def test_nostalgia_prepared_text_keeps_pinned_role_for_style_pass(
        monkeypatch):
    from tests.support.r06_real_world import RealR06World
    from services import direct_chat_service as dcs
    from services.nostalgia_worker import NostalgiaWorker

    async with RealR06World() as w:
        await w.reset()
        await w.activate("A", buyer=BUYERS["igor"], duration=3600)
        orig_once = NostalgiaWorker._llm_once

        async def _expire_after_generation(self, candidate, chat_id, **kw):
            result = await orig_once(self, candidate, chat_id, **kw)
            # role expires between authorial creation and final style pass
            w.stack.clock["now"] += 4000
            return result

        monkeypatch.setattr(NostalgiaWorker, "_llm_once",
                            _expire_after_generation)
        captured = []
        orig_style = dcs._style_initiative_text

        async def _spy_style(text, chat_id, l1_plan=None, *, run_id=None):
            out_text, outcome = await orig_style(
                text, chat_id, l1_plan, run_id=run_id)
            skip = getattr(getattr(outcome, "policy", None),
                           "skip_reason", None)
            captured.append((run_id, skip))
            return out_text, outcome

        monkeypatch.setattr(dcs, "_style_initiative_text", _spy_style)
        r = await w.nostalgia_turn(
            text="Раньше мы пили чай в пятницу.",
            response="Помню, как мы пили чай в пятницу.")
        assert r["out"].get("sent") == 1
        assert captured, "style pass was not invoked"
        run_id, skip = captured[-1]
        assert isinstance(run_id, str) and run_id.startswith("nostalgia:")
        assert skip == "replaced_by_temporary_personality"


@pytest.mark.asyncio
async def test_handle_initiative_stable_key_and_recheck_snapshot(
        monkeypatch):
    from tests.support.r06_real_world import (
        CHAT_X as REAL_CHAT_X, RealR06World,
    )
    from services import direct_chat_service as dcs

    async with RealR06World() as w:
        await w.reset()
        await w.activate("A", buyer=BUYERS["igor"], duration=3600,
                         chat_id=REAL_CHAT_X)
        captured = []
        orig_style = dcs._style_initiative_text

        async def _spy_style(text, chat_id, l1_plan=None, *, run_id=None):
            out_text, outcome = await orig_style(
                text, chat_id, l1_plan, run_id=run_id)
            captured.append(run_id)
            return out_text, outcome

        monkeypatch.setattr(dcs, "_style_initiative_text", _spy_style)
        r = await w.initiative_turn(db=None, run_id=None)
        assert r["status"] == "sent"
        assert captured and str(captured[-1]).startswith("initiative:")
        l2 = [c for c in w.llm.calls
              if (c.get("kwargs") or {}).get("step") == "l2_writer"]
        assert l2
        assert str((l2[-1].get("kwargs") or {}).get("correlation_id")
                   or "") == captured[-1]
        # recheck regeneration with the same response key keeps the pinned
        # role even after external cancel (new key sees O)
        first = await w.direct.generate_initiative_reply(
            REAL_CHAT_X, {"goal": "продолжить", "kind": "chat",
                          "origin": "test"},
            correlation_id="pinned-recheck")
        w.clear_role(REAL_CHAT_X)
        second = await w.direct.generate_initiative_reply(
            REAL_CHAT_X, {"goal": "продолжить", "kind": "chat",
                          "origin": "test"},
            correlation_id="pinned-recheck")
        fresh = await w.direct.generate_initiative_reply(
            REAL_CHAT_X, {"goal": "продолжить", "kind": "chat",
                          "origin": "test"},
            correlation_id="new-after-cancel")
        assert first and second and fresh
        l2 = [c for c in w.llm.calls
              if (c.get("kwargs") or {}).get("step") == "l2_writer"]
        sys1, sys2, sys3 = (w.system_text(c) for c in l2[-3:])
        assert sys1.count(ROLES["A"]) == 1
        assert sys2.count(ROLES["A"]) == 1
        assert all(ROLES[r] not in sys3 for r in ("A", "B", "C", "D"))


def _recording_system(call: dict) -> str:
    return "\n".join(
        str(m.get("content") or "") for m in (call.get("messages") or ())
        if m.get("role") == "system")


@pytest.mark.asyncio
async def test_authorial_template_protected_tokens_preserve_facts():
    """B1: deterministic spans survive role voicing via structured tokens."""
    import re

    with R06World() as w:
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])
        template = pc.ProtectedText(
            "Готово: настройка «Цена» включена. "
            "Лимит 50 мб, /paysupport, https://example.com/doc",
            protected=("«Цена»", "включена"))

        def _echo_tokens(messages, kwargs):
            user_texts = [str(m.get("content") or "")
                          for m in (messages or ())
                          if m.get("role") == "user"]
            user_text = user_texts[-1] if user_texts else ""
            tokens = list(dict.fromkeys(
                re.findall(r"\{\{F\d+\}\}", user_text)))
            return ("В роли: " + " ".join(tokens)).strip()

        w.llm.responder = _echo_tokens
        voiced = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=template,
            instruction="передай статус", situation=str(template))
        assert voiced != str(template) and "В роли:" in voiced
        for fact in ("«Цена»", "включена", "50 мб", "/paysupport",
                     "https://example.com/doc"):
            assert fact in voiced, (fact, voiced)
        assert w.llm.calls
        assert _recording_system(w.llm.calls[-1]).count(ROLES["A"]) == 1

        # Outside the paid window the exact legacy template is kept, with no
        # model call.
        w.cache.ensure(CHAT_X)["overrides"].pop("shop.personality", None)
        pc.reset_state()
        w.llm.reset()
        exact = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=template,
            instruction="передай статус", situation=str(template))
        assert exact == str(template)
        assert not w.llm.calls

        # Model output that drops tokens is rejected -> exact legacy template,
        # despite the model call having happened.
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])
        pc.reset_state()
        w.llm.responder = lambda messages, kwargs: "В роли: ок"
        w.llm.reset()
        dropped = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=template,
            instruction="передай статус", situation=str(template))
        assert dropped == str(template)
        assert w.llm.calls

        # Invented numeric facts are rejected too.
        def _invent(messages, kwargs):
            payload = _echo_tokens(messages, kwargs)
            return payload + " 999"
        w.llm.responder = _invent
        w.llm.reset()
        invented = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=template,
            instruction="передай статус", situation=str(template))
        assert invented == str(template)
        assert "999" not in invented
        assert w.llm.calls

        # deterministic=True keeps the exact legacy text even under temp role.
        w.llm.responder = _echo_tokens
        w.llm.reset()
        det = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=template,
            instruction="передай статус", situation=str(template),
            deterministic=True)
        assert det == str(template) and not w.llm.calls


@pytest.mark.asyncio
async def test_video_download_missed_routes_voiced_with_exact_values():
    """B2: cooldown/multi-link/callback fixed phrases use the role path."""
    import re
    import time

    with R06World() as w:
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])

        def _echo_tokens(messages, kwargs):
            user_texts = [str(m.get("content") or "")
                          for m in (messages or ())
                          if m.get("role") == "user"]
            user_text = user_texts[-1] if user_texts else ""
            tokens = list(dict.fromkeys(
                re.findall(r"\{\{F\d+\}\}", user_text)))
            return ("В роли: " + " ".join(tokens)).strip() if tokens \
                else "В роли: ответ."

        w.llm.responder = _echo_tokens
        import handlers.video_download as vd
        from tools.video_downloader import DownloadError
        old_dl = vd._downloader
        old_rem = vd.cooldown_remaining
        old_mod = vd.media_download.module_enabled
        try:
            # 1) probe-fallback cooldown branch: exact remaining time preserved
            replies = []
            async def _reply(text, **kwargs):
                replies.append(str(text))
                return SimpleNamespace(message_id=len(replies))
            msg = SimpleNamespace(
                chat=SimpleNamespace(id=CHAT_X),
                from_user=SimpleNamespace(id=BUYERS["pavel"]),
                message_id=44, reply=_reply)
            vd._downloader = SimpleNamespace(llm=w.llm, busy=False)
            async def _rem30(*a, **k):
                return 30.0
            vd.cooldown_remaining = _rem30
            w.llm.reset()
            await vd._download_without_menu(
                SimpleNamespace(), msg, "https://example.com/v",
                CHAT_X, BUYERS["pavel"])
            assert replies and "30" in replies[-1]
            assert replies[-1] in [
                p.replace("{remaining_time}",
                          vd.format_remaining_time(30.0))
                for p in vd.VD_COOLDOWN_PHRASES]
            assert not replies[-1].startswith("В роли: ")
            assert w.llm.calls
            assert _recording_system(w.llm.calls[-1]).count(ROLES["A"]) == 1

            # 2) callback stale / disabled / busy alerts
            answers = []
            class _Cb:
                def __init__(self, data):
                    self.data = data
                    self.message = SimpleNamespace(chat=SimpleNamespace(id=CHAT_X))
                    self.from_user = SimpleNamespace(id=BUYERS["pavel"])
                async def answer(self, text=None, **kwargs):
                    answers.append({"text": text, "kwargs": kwargs})
            async def _enabled(*a, **k):
                return True
            async def _disabled(*a, **k):
                return False
            vd.media_download.module_enabled = _enabled
            vd._downloader = SimpleNamespace(llm=w.llm, busy=False)
            vd._PENDING.clear()
            w.llm.reset(); answers.clear()
            await vd.cb_pick_quality(_Cb("vd:1080p"),
                                     bot=SimpleNamespace(id=42))
            stale_text = str(answers[-1]["text"])
            assert stale_text == "эта менюха протухла"
            assert w.llm.calls
            assert _recording_system(w.llm.calls[-1]).count(ROLES["A"]) == 1

            vd._PENDING[(CHAT_X, BUYERS["pavel"])] = {
                "urls": ["https://example.com/v"], "probes": [None],
                "selected": 0, "trigger_message_id": 44,
                "expires": time.monotonic() + 300,
            }
            vd.media_download.module_enabled = _disabled
            w.llm.reset(); answers.clear()
            await vd.cb_pick_quality(_Cb("vd:1080"),
                                     bot=SimpleNamespace(id=42))
            disabled_text = str(answers[-1]["text"])
            # Disabled callback is a deterministic server record: any extra
            # model speech (even a role frame or unpunctuated clause) falls
            # back to the exact status, while the role call still happens.
            assert disabled_text == "Скачивание отключено"
            assert answers[-1]["kwargs"].get("show_alert") is True
            assert w.llm.calls
            assert _recording_system(w.llm.calls[-1]).count(ROLES["A"]) == 1
            # Liar/bad model output that inverts the disabled status is
            # rejected to the exact server status, never delivered.
            w.llm.responder = lambda messages, kwargs: (
                "В роли: скачивание включено, всё работает!")
            w.llm.reset(); answers.clear()
            await vd.cb_pick_quality(_Cb("vd:1080"),
                                     bot=SimpleNamespace(id=42))
            liar_text = str(answers[-1]["text"])
            assert liar_text == "Скачивание отключено"
            assert "включено" not in liar_text
            # Unpunctuated appended contradiction is rejected too.
            w.llm.responder = lambda messages, kwargs: (
                "В роли: {{F1}} теперь включено")
            w.llm.reset(); answers.clear()
            await vd.cb_pick_quality(_Cb("vd:1080"),
                                     bot=SimpleNamespace(id=42))
            assert str(answers[-1]["text"]) == "Скачивание отключено"
            w.llm.responder = _echo_tokens

            vd.media_download.module_enabled = _enabled
            vd._downloader = SimpleNamespace(llm=w.llm, busy=True)
            w.llm.reset(); answers.clear()
            await vd.cb_pick_quality(_Cb("vd:1080"),
                                     bot=SimpleNamespace(id=42))
            busy_text = str(answers[-1]["text"])
            assert busy_text in vd.VD_BUSY_PHRASES
            assert w.llm.calls
            assert _recording_system(w.llm.calls[-1]).count(ROLES["A"]) == 1

            # 3) multi-link: preliminary reply and edited final menu both voiced
            vd._PENDING.clear()
            replied = []
            edited = []
            sent = []
            class _StMsg:
                message_id = 900
            class _MultiMsg:
                chat = SimpleNamespace(id=CHAT_X)
                from_user = SimpleNamespace(id=BUYERS["pavel"])
                message_id = 45
                text = ("Бот, скачай https://example.com/a "
                        "https://example.com/b")
                caption = None
                reply_to_message = None
                video = None
                document = None
                async def reply(self, text, **kwargs):
                    replied.append(str(text))
                    return _StMsg()
            class _MultiBot:
                id = 42
                async def send_message(self, chat_id=None, text="", **kwargs):
                    sent.append(str(text))
                    return _StMsg()
                async def edit_message_text(self, text, **kwargs):
                    edited.append(str(text))
                    return _StMsg()
            async def _probe_fail(url):
                raise DownloadError("probe_failed")
            vd._downloader = SimpleNamespace(
                llm=w.llm, busy=False, probe=_probe_fail)
            async def _rem0(*a, **k):
                return 0.0
            vd.cooldown_remaining = _rem0
            w.llm.reset()
            await vd.video_download_handler(_MultiMsg(), bot=_MultiBot())
            final_visible = (edited + sent)
            assert replied and replied[-1] == "читаю ссылки..."
            assert final_visible and final_visible[-1] in vd.VD_MULTI_LINK_PHRASES
            assert len(w.llm.calls) >= 2
            assert any(_recording_system(c).count(ROLES["A"]) == 1
                       for c in w.llm.calls)
        finally:
            vd._downloader = old_dl
            vd.cooldown_remaining = old_rem
            vd.media_download.module_enabled = old_mod
            vd._PENDING.clear()
            pc.reset_state()


@pytest.mark.asyncio
async def test_factcheck_v2_error_replies_target_message_id(monkeypatch):
    """R1: search/LLM/unexpected v2 error replies target the checked message."""
    from services import factcheck_orchestrator as orch
    from services.llm_client import LLMError
    from services.search_aggregator import AllSearchEnginesFailedException

    class _Bot:
        id = 42
        def __init__(self):
            self.sent = []
        async def send_message(self, chat_id, text, **kwargs):
            self.sent.append({
                "chat_id": int(chat_id), "text": str(text),
                "reply_to_message_id": kwargs.get("reply_to_message_id"),
            })
            return SimpleNamespace(message_id=len(self.sent))
        async def send_chat_action(self, *args, **kwargs):
            return True

    req = orch.FactcheckRequest(
        chat_id=CHAT_X, trigger_tg_message_id=111,
        target_tg_message_id=222, target_text="проверяемый тезис",
        user_hint="проверяемый тезис", kind="reply")

    async def _identity_speech(service, chat_id, template, **kwargs):
        return template
    monkeypatch.setattr(orch, "_speak_template", _identity_speech)

    cases = (
        ("search_error", AllSearchEnginesFailedException("search down")),
        ("llm_error", LLMError("model down")),
        ("unexpected_error", RuntimeError("unexpected")),
    )
    for label, exc in cases:
        async def _raise(*args, _exc=exc, **kwargs):
            raise _exc
        monkeypatch.setattr(orch, "_run_inner", _raise)
        bot = _Bot()
        service = SimpleNamespace(llm=None)
        outcome = await orch.run_factcheck(
            req, service=service, db=None, bot=bot,
            cache=SimpleNamespace(get_update_marker=None,
                                  set_update_marker=None))
        assert outcome == orch.OUTCOME_ERROR, label
        assert bot.sent, label
        assert bot.sent[-1]["reply_to_message_id"] == 222, (
            label, bot.sent[-1])
        assert bot.sent[-1]["reply_to_message_id"] != 111, label


@pytest.mark.asyncio
async def test_quote_bypass_and_status_inversion_are_rejected():
    """B1: all quote styles are validated and plain status facts cannot flip."""
    import re

    with R06World() as w:
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])
        base = pc.ProtectedText(
            "Проверено: «Цена» и лимит 50 мб.",
            protected=("«Цена»",))
        invented = []

        def _invent(messages, kwargs):
            user = "\\n".join(str(m.get("content") or "") for m in messages
                             if m.get("role") == "user")
            toks = re.findall(r"\\{\\{F\\d+\\}\\}", user)
            return "В роли: " + " ".join(toks) + ' и выдумка "Фейк"'

        w.llm.responder = _invent
        w.llm.reset()
        got = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=base,
            instruction="передай", situation=str(base))
        invented.append(got)
        assert got == str(base) and "Фейк" not in got

        def _invent_guillemet(messages, kwargs):
            user = "\\n".join(str(m.get("content") or "") for m in messages
                             if m.get("role") == "user")
            toks = re.findall(r"\\{\\{F\\d+\\}\\}", user)
            return "В роли: " + " ".join(toks) + " и «Фейк2»"

        w.llm.responder = _invent_guillemet
        w.llm.reset()
        got2 = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=base,
            instruction="передай", situation=str(base))
        assert got2 == str(base) and "Фейк2" not in got2

        plain_status = "Сервис услуг сейчас недоступен. Лимит 50 мб."

        def _flip(messages, kwargs):
            user = "\\n".join(str(m.get("content") or "") for m in messages
                             if m.get("role") == "user")
            toks = re.findall(r"\\{\\{F\\d+\\}\\}", user)
            return "В роли: " + " ".join(toks) + (
                " Сервис услуг сейчас доступен, всё работает.")

        w.llm.responder = _flip
        w.llm.reset()
        flipped = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=plain_status,
            instruction="сообщи статус", situation=plain_status)
        assert flipped == plain_status
        assert "недоступен" in flipped and "доступен," not in flipped

        def _echo(messages, kwargs):
            user = "\\n".join(str(m.get("content") or "") for m in messages
                             if m.get("role") == "user")
            toks = list(dict.fromkeys(
                re.findall(r"\\{\\{F\\d+\\}\\}", user)))
            return "В роли: " + " ".join(toks)

        w.llm.responder = _echo
        w.llm.reset()
        valid = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=plain_status,
            instruction="сообщи статус", situation=plain_status)
        assert plain_status in valid and "недоступен" in valid
        assert pc._quote_signature("«Цена»") == pc._quote_signature('"Цена"')
        assert pc._quote_signature("„Цена“") == pc._quote_signature("“Цена”")


@pytest.mark.asyncio
async def test_purchased_role_applies_with_base_core_switch_disabled(
        monkeypatch):
    """§7.2: base-Core switch does not suppress an already purchased role."""
    with R06World() as w:
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])
        h = hot.get_config_cache()
        old = h.values.get("flags.character_core_enabled")
        h.values["flags.character_core_enabled"] = False
        try:
            system, manifest = await w.system_for(
                CHAT_X, run_id="core-off-main", identity_text="")
            assert system.count(ROLES["A"]) == 1
            assert any(t.layer == "core" and t.rendered
                       for t in manifest.layers)
            orig = pc._compose

            def _boom(plan):
                raise RuntimeError("composer failure")
            monkeypatch.setattr(pc, "_compose", _boom)
            system_fb, manifest_fb = await w.system_for(
                CHAT_X, run_id="core-off-fallback", identity_text="")
            assert system_fb.count(ROLES["A"]) == 1
            assert manifest_fb is not None
            assert any(t.layer == "core" and t.rendered
                       for t in manifest_fb.layers)
        finally:
            if old is None:
                h.values.pop("flags.character_core_enabled", None)
            else:
                h.values["flags.character_core_enabled"] = old
    # Actual real Direct request with the base flag off keeps the paid role.
    from tests.support.r06_real_world import (
        CHAT_X as REAL_CHAT_X, RealR06World,
    )
    async with RealR06World() as w2:
        await w2.reset()
        await w2.activate("A", buyer=BUYERS["igor"], duration=3600,
                          chat_id=REAL_CHAT_X)
        h2 = hot.get_config_cache()
        old2 = h2.values.get("flags.character_core_enabled")
        h2.values["flags.character_core_enabled"] = False
        try:
            w2.llm.response_text = "Ответ при выключенном базовом Core."
            r = await w2.direct_turn(BUYERS["pavel"], "Привет")
            l2 = [c for c in r.get("calls") or ()
                  if str((c.get("kwargs") or {}).get("step") or "")
                  == "l2_writer"]
            assert l2 and w2.system_text(l2[-1]).count(ROLES["A"]) == 1
            assert bool(r["last_text"])
        finally:
            if old2 is None:
                h2.values.pop("flags.character_core_enabled", None)
            else:
                h2.values["flags.character_core_enabled"] = old2


@pytest.mark.asyncio
async def test_temporary_personality_active_uses_pinned_core_both_truths():
    import copy
    from services.shop_personality_session import (
        PERSONALITY_OVERRIDE_KEY, build_override,
    )
    with R06World() as w:
        w.reset_state()
        await pc.turn_snapshot(CHAT_X, "pin-o")
        assert await pc.temporary_personality_active(
            CHAT_X, run_id="pin-o") is False
        doc_a = build_override(
            order_id="o-a", directive_id="d-a", core_text=ROLES["A"],
            expires_at=w.clock["now"] + 3600, revision=1, chat_id=CHAT_X)
        w.cache.ensure(CHAT_X)["overrides"][PERSONALITY_OVERRIDE_KEY] = (
            copy.deepcopy(doc_a))
        # Purchase after turn start does not flip the pinned ordinary snapshot.
        assert await pc.temporary_personality_active(
            CHAT_X, run_id="pin-o") is False
        assert await pc.temporary_personality_active(
            CHAT_X, run_id="pin-after-buy") is True
        refs_a = await pc.turn_snapshot(CHAT_X, "pin-a")
        assert pc.core_is_temporary(refs_a.core)
        assert refs_a.core.text == ROLES["A"]
        # Cancel between parts keeps the pinned A snapshot for this part.
        w.cache.ensure(CHAT_X)["overrides"].pop(PERSONALITY_OVERRIDE_KEY)
        assert await pc.temporary_personality_active(
            CHAT_X, run_id="pin-a") is True
        assert await pc.temporary_personality_active(
            CHAT_X, run_id="pin-after-cancel") is False
        # Replacement A -> B keeps pinned A; next run sees B.
        w.cache.ensure(CHAT_X)["overrides"][PERSONALITY_OVERRIDE_KEY] = (
            copy.deepcopy(doc_a))
        await pc.turn_snapshot(CHAT_X, "pin-a2")
        doc_b = build_override(
            order_id="o-b", directive_id="d-b", core_text=ROLES["B"],
            expires_at=w.clock["now"] + 3600, revision=1, chat_id=CHAT_X)
        w.cache.ensure(CHAT_X)["overrides"][PERSONALITY_OVERRIDE_KEY] = (
            copy.deepcopy(doc_b))
        refs_a2 = await pc.turn_snapshot(CHAT_X, "pin-a2")
        assert refs_a2.core.text == ROLES["A"]
        refs_b = await pc.turn_snapshot(CHAT_X, "pin-b")
        assert refs_b.core.text == ROLES["B"]
        # Expiry between parts: pinned A stays active for the old part, new
        # turn is ordinary.
        w.clock["now"] += 3601
        assert await pc.temporary_personality_active(
            CHAT_X, run_id="pin-a2") is True
        assert await pc.temporary_personality_active(
            CHAT_X, run_id="pin-expired") is False


@pytest.mark.asyncio
async def test_chat_override_timeout_covers_whole_read_and_diagnostics(
        monkeypatch):
    import time
    with R06World() as w:
        w.reset_state()
        orig = w.cache.get_chat_params_checked

        async def _hang(chat_id):
            await asyncio.sleep(1.0)
            return await orig(chat_id)
        w.cache.get_chat_params_checked = _hang
        monkeypatch.setattr(pc, "_PERSONALITY_READ_TIMEOUT", 0.05)
        started = time.monotonic()
        ref = await pc.resolve_core_ref(CHAT_X)
        elapsed = time.monotonic() - started
        assert elapsed < 0.5
        assert ref.degraded is True
        assert ref.resolution_state == "unavailable"
        assert ref.degradation == "timeout"
        w.cache.get_chat_params_checked = orig
        pc.reset_state()
        absent = await pc.resolve_core_ref(CHAT_X)
        assert absent.degraded is False
        assert absent.resolution_state == "absent"


def test_compound_purchase_holders_apply_finite_expiry_to_all():
    from services import shop_personality_session as sps_mod
    raw = {
        "status": "active", "enabled": True, "source": "temporary",
        "holders": [
            {"order_id": "nan", "core_text": ROLES["A"],
             "expires_at": float("nan")},
            {"order_id": "inf", "core_text": ROLES["A"],
             "expires_at": float("inf")},
            {"order_id": "neg", "core_text": ROLES["A"],
             "expires_at": -5},
            {"order_id": "exp", "core_text": ROLES["A"],
             "expires_at": 100},
            {"order_id": "good", "core_text": ROLES["B"],
             "expires_at": 1000},
        ],
    }
    holders = sps_mod.overlay_holders(raw, now=500)
    assert [h["order_id"] for h in holders] == ["good"]
    active = sps_mod.active_personality(raw, now=500)
    assert active is not None and active["core_text"] == ROLES["B"]
    assert sps_mod.personality_state(raw, now=500) == "active"
    edited, hit = sps_mod.remove_overlay_holder(
        raw, order_id="nan", now=500)
    assert hit is False and edited is not None
    assert sps_mod.active_personality(edited, now=500)["core_text"] == ROLES["B"]
    nan_doc = dict(raw, holders=[raw["holders"][0]])
    inf_doc = dict(raw, holders=[raw["holders"][1]])
    expired_doc = dict(raw, holders=[raw["holders"][3]])
    assert sps_mod.active_personality(nan_doc, now=500) is None
    assert sps_mod.personality_state(nan_doc, now=500) == "invalid"
    assert sps_mod.active_personality(inf_doc, now=500) is None
    assert sps_mod.personality_state(inf_doc, now=500) == "invalid"
    assert sps_mod.personality_state(expired_doc, now=500) == "expired"


@pytest.mark.asyncio
async def test_reuse_composed_request_uses_actual_manifest(monkeypatch):
    from services import bot_persona
    with R06World() as w:
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])
        system, manifest = await w.system_for(
            CHAT_X, run_id="reuse-complete",
            identity_text="<Character_Rules>Правило</Character_Rules>")
        assert any(t.layer == "core" and t.rendered
                   for t in manifest.layers)
        assert any(t.layer == "identity" and t.rendered
                   for t in manifest.layers)
        reused = await pc.reuse_composed_speech_system(
            chat_id=CHAT_X, writer="l2_writer", run_id="reuse-complete",
            system=system, include_speech_base=True)
        assert reused.count(ROLES["A"]) == 1
        assert reused.count("<Character_Rules>Правило</Character_Rules>") == 1

        # Missing layers in the actual manifest are restored exactly once.
        fake_manifest = pc.PromptManifest(
            system="БАЗА", layers=(), flags={}, manifest_id="missing",
            chat_id=CHAT_X, writer="l2_writer", run_id="reuse-missing")
        monkeypatch.setattr(pc, "get_manifest",
                            lambda *a, **k: fake_manifest)

        async def _block(chat_id, run_id=None, speaker_user_id=None):
            return ("<Character_Rules>Восстановлено</Character_Rules>", None)
        monkeypatch.setattr(bot_persona, "resolve_character_block", _block)
        restored = await pc.reuse_composed_speech_system(
            chat_id=CHAT_X, writer="l2_writer", run_id="reuse-missing",
            system="БАЗА", include_speech_base=True)
        assert restored.count(ROLES["A"]) == 1
        assert restored.count("<Character_Rules>Восстановлено</Character_Rules>") == 1


@pytest.mark.asyncio
async def test_short_replies_exact_on_model_failure_and_do_not_add_notes():
    import re
    with R06World() as w:
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])
        from handlers import shop_service_cancel as sc
        from services import free_tasks as ft

        class _Msg:
            chat = SimpleNamespace(id=CHAT_X)
            def __init__(self):
                self.answers = []
            async def answer(self, text, **kwargs):
                self.answers.append(str(text))

        base = pc.ProtectedText(
            "Действие остановлено, но заказ не удалось обновить. "
            "Напиши /paysupport.",
            protected=("Действие остановлено, но заказ не удалось обновить.",
                       "/paysupport"))
        msg = _Msg()
        w.llm.responder = lambda messages, kwargs: (
            "В роли: всё сломалось /fake")
        await sc._reply(msg, base)
        assert msg.answers[-1] == str(base)
        assert "/fake" not in msg.answers[-1]
        assert "/paysupport" in msg.answers[-1]

        def _echo(messages, kwargs):
            user = "\\n".join(str(m.get("content") or "") for m in messages
                             if m.get("role") == "user")
            toks = list(dict.fromkeys(
                re.findall(r"\\{\\{F\\d+\\}\\}", user)))
            return "В роли: " + " ".join(toks)

        w.llm.responder = _echo
        await sc._reply(msg, base)
        assert str(base) in msg.answers[-1]
        assert "/paysupport" in msg.answers[-1]

        # Deleted note must not be restored by the model.
        def _note(messages, kwargs):
            return _echo(messages, kwargs) + " Звёзды пока не списаны."
        w.llm.responder = _note
        msg2 = _Msg()
        await ft._reply(msg2, ft.CANCEL_DONE_TEXT)
        assert msg2.answers[-1] == str(ft.CANCEL_DONE_TEXT)
        assert "Звёзды" not in msg2.answers[-1]

        def _boom(messages, kwargs):
            raise RuntimeError("model down")
        w.llm.responder = _boom
        msg3 = _Msg()
        await ft._reply(msg3, ft.CANCEL_DONE_TEXT)
        assert msg3.answers[-1] == str(ft.CANCEL_DONE_TEXT)


def test_p03_isolation_validator_rejects_negative_controls():
    from tests.support.r06_personality_scenarios import (
        _p03_probe_call, _p03_validate_calls,
    )
    good = _p03_validate_calls([
        _p03_probe_call(CHAT_X, "tx", ROLES["A"]),
        _p03_probe_call(CHAT_Y, "ty", ROLES["B"]),
    ], {CHAT_X: "A", CHAT_Y: "B"})
    assert good["ok"] is True
    perm = _p03_validate_calls([
        _p03_probe_call(CHAT_X, "px", ROLES["B"]),
        _p03_probe_call(CHAT_Y, "py", ROLES["A"]),
    ], {CHAT_X: "A", CHAT_Y: "B"})
    assert perm["ok"] is False
    double = _p03_validate_calls([
        _p03_probe_call(CHAT_X, "dx", ROLES["A"] + "\\n" + ROLES["A"]),
    ], {CHAT_X: "A"})
    assert double["ok"] is False


@pytest.mark.asyncio
async def test_behavioral_eval_negative_formula_controls():
    import importlib.util
    import sys as _sys
    script = (Path(__file__).resolve().parents[1] /
              "evidence/r06-personality-all-replies/scripts/"
              "behavioral_eval.py")
    spec = importlib.util.spec_from_file_location("r06_beh_eval", script)
    mod = importlib.util.module_from_spec(spec)
    _sys.modules["r06_beh_eval"] = mod
    spec.loader.exec_module(mod)

    class _Judge:
        def __init__(self, *, error_marker=""):
            self.error_marker = error_marker
        async def generate(self, messages, **kwargs):
            prompt = "\\n".join(str(m.get("content") or "")
                               for m in messages)
            step = str(kwargs.get("step") or "")
            if self.error_marker and self.error_marker in prompt:
                raise RuntimeError("judge error")
            if step == "judge_pair":
                left = prompt.split("LEFT:", 1)[1].split("RIGHT:", 1)[0]
                right = prompt.split("RIGHT:", 1)[1]
                def _role(block):
                    if "РОЛЬ_A" in block:
                        return "A"
                    if "РОЛЬ_B" in block:
                        return "B"
                    return ""
                return json.dumps({"left_role": _role(left),
                                   "right_role": _role(right),
                                   "confidence": 0.9})
            if "РОЛЬ_A" in prompt:
                role = "A"
            elif "РОЛЬ_B" in prompt:
                role = "B"
            else:
                # Omitted-first-sentence text lost the role marker: cannot
                # identify reliably; answer A so B rows fail.
                role = "A"
            return json.dumps({"role": role, "confidence": 0.8,
                               "reasons": ["marker"]})

    def _make_samples():
        samples = mod._build_samples()
        for s in samples:
            sid = s["id"]
            marker = f"РОЛЬ_{s['true_role']}"
            if sid in mod.LONG_ANSWER_IDS:
                text = f"{marker}. Одинаковое длинное продолжение без роли."
            else:
                text = f"{marker}. Короткий ответ."
            s.update({"status": "generated", "response": text,
                      "delivered_parts": [text]})
        return samples

    # 1) Role only in the first sentence: full 6/6, omitted fails long
    # threshold -> overall PASS must be false even with independent judge.
    samples = _make_samples()
    result = await mod._score_samples(
        samples, _Judge(), judge_independent=True)
    assert result["threshold"]["passed"] is True
    assert result["long_answer_threshold"]["passed"] is False
    assert result["passed"] is False

    # 2) Fallback self-evaluation is diagnostic only, never PASS.
    samples2 = _make_samples()
    for s in samples2:
        # ensure even first-sentence-only is caught; use a judge that always
        # identifies markers -> formula except omitted threshold still fails
        # for long, so patch responses for long not needed: use non-long? Use
        # text with marker repeated in continuation to make formula pass.
        if s["id"] in mod.LONG_ANSWER_IDS:
            marker = f"РОЛЬ_{s['true_role']}"
            s["response"] = (f"{marker}. Продолжение {marker} "
                             f"сохраняет роль.")
            s["delivered_parts"] = [s["response"]]
    result2 = await mod._score_samples(
        samples2, _Judge(), judge_independent=False)
    assert result2["diagnostic_formula_passed"] is True
    assert result2["passed"] is False
    assert any(r.get("code") == "judge_reuses_product_model"
               for r in result2["residuals"])

    # 3) Empty required long continuation cannot pass.
    samples3 = _make_samples()
    for s in samples3:
        if s["id"] == "D03":
            marker = f"РОЛЬ_{s['true_role']}"
            s["response"] = f"{marker}."
            s["delivered_parts"] = [s["response"]]
            if s["true_role"] == "A":
                s["response"] = ""
    result3 = await mod._score_samples(
        samples3, _Judge(), judge_independent=True)
    assert result3["long_answer_errors"]
    assert result3["passed"] is False

    # 4) Duplicate pair and judge error cannot be counted as a pass.
    samples4 = _make_samples()
    for s in samples4:
        if s["id"] in mod.LONG_ANSWER_IDS:
            marker = f"РОЛЬ_{s['true_role']}"
            s["response"] = f"{marker}. Продолжение {marker}."
            s["delivered_parts"] = [s["response"]]
    # Leave only one A and one B sample for D03 so the 3 pair rows duplicate.
    kept_d03 = {"A": False, "B": False}
    for s in samples4:
        if s["id"] == "D03":
            role = s["true_role"]
            if kept_d03[role]:
                s["status"] = "no_delivery"
                s["response"] = ""
            else:
                kept_d03[role] = True
    result4 = await mod._score_samples(
        samples4, _Judge(), judge_independent=True)
    assert result4["pair_review"]["duplicate_pairs"]
    assert result4["passed"] is False
    result5 = await mod._score_samples(
        _make_samples(), _Judge(error_marker="РОЛЬ_B"),
        judge_independent=True)
    assert result5["missing_evaluations"]
    assert result5["passed"] is False


@pytest.mark.asyncio
async def test_round4_deterministic_exact_and_valid_mixed_text():
    """Round 4 B1/B2: no extra/prepended/appended text around deterministic
    records; ASCII single quotes validated; explicit mixed templates keep
    legitimate free authorial speech around exact protected facts."""
    import re

    with R06World() as w:
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])
        plain = "Сервис услуг сейчас недоступен. Лимит 50 мб."

        def _toks(messages, kwargs):
            user = "\n".join(str(m.get("content") or "") for m in messages
                             if m.get("role") == "user")
            return list(dict.fromkeys(re.findall(r"\{\{F\d+\}\}", user)))

        for suffix in (" теперь доступен", ". теперь доступен",
                       " ТЕПЕРЬ ДОСТУПЕН", " теперь доступен.",
                       " сервис работает"):
            w.llm.responder = (
                lambda messages, kwargs, _s=suffix:
                "В роли: " + " ".join(_toks(messages, kwargs)) + _s)
            w.llm.reset()
            got = await pc.authorial_template(
                chat_id=CHAT_X, llm=w.llm, template=plain,
                instruction="статус", situation=plain)
            assert got == plain, suffix

        # Prepended extra claim is rejected too.
        w.llm.responder = (
            lambda messages, kwargs:
            "В роли: теперь доступен "
            + " ".join(_toks(messages, kwargs)))
        w.llm.reset()
        assert await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=plain,
            instruction="статус", situation=plain) == plain

        # Actual shop cancel routes, including partial ProtectedText with
        # /paysupport, preserve the exact server record.
        from handlers import shop_service_cancel as sc
        from services import free_tasks as ft

        class _Msg:
            chat = SimpleNamespace(id=CHAT_X)
            def __init__(self):
                self.answers = []
            async def answer(self, text, **kwargs):
                self.answers.append(str(text))

        partial = pc.ProtectedText(
            "Действие остановлено, но заказ не удалось обновить. "
            "Напиши /paysupport.",
            protected=("Действие остановлено, но заказ не удалось обновить.",
                       "/paysupport"))
        for suffix in (" заказ обновлён", ". Заказ обновлён",
                       " ЗАКАЗ ОБНОВЛЁН."):
            w.llm.responder = (
                lambda messages, kwargs, _s=suffix:
                "В роли: " + " ".join(_toks(messages, kwargs)) + _s)
            msg = _Msg()
            await sc._reply(msg, partial)
            assert msg.answers[-1] == str(partial), suffix
        msg = _Msg()
        w.llm.responder = lambda messages, kwargs: (
            "В роли: " + " ".join(_toks(messages, kwargs)) + " теперь доступен")
        await sc._reply(msg, "Сервис услуг сейчас недоступен.")
        assert msg.answers[-1] == "Сервис услуг сейчас недоступен."

        # Free-task cancel cannot restore the removed Stars note in any
        # punctuation/case/final-period variant.
        for note in (" Звёзды пока не списаны",
                     " звёзды пока не списаны.",
                     ". Звёзды пока не списаны."):
            w.llm.responder = (
                lambda messages, kwargs, _s=note:
                "В роли: " + " ".join(_toks(messages, kwargs)) + _s)
            msg = _Msg()
            await ft._reply(msg, ft.CANCEL_DONE_TEXT)
            assert msg.answers[-1] == str(ft.CANCEL_DONE_TEXT), note
            assert "Звёзды" not in msg.answers[-1]

        # ASCII single quotes are real quoted facts: invented one rejected.
        mixed = pc.ProtectedText(
            "Проверено: «Цена» и 'Бета', лимит 50 мб, "
            "ссылка https://example.com/a, /paysupport.",
            protected=("«Цена»",))
        w.llm.responder = lambda messages, kwargs: (
            "В роли: " + " ".join(_toks(messages, kwargs)) + " 'Фейк'")
        w.llm.reset()
        assert await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=mixed,
            instruction="передай", situation=str(mixed)) == str(mixed)

        # Valid mixed template keeps free authorial speech and every quote /
        # number / URL / command unchanged.
        w.llm.responder = lambda messages, kwargs: (
            "В роли: слушай, " + " / ".join(_toks(messages, kwargs)))
        w.llm.reset()
        voiced = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=mixed,
            instruction="передай", situation=str(mixed))
        assert voiced != str(mixed) and voiced.startswith("В роли:")
        for fact in ("«Цена»", "'Бета'", "50 мб",
                     "https://example.com/a", "/paysupport"):
            assert fact in voiced, (fact, voiced)

        # The explicit structured authorial contract accepts role commentary;
        # broad allow_commentary alone on a deterministic template does not.
        w.llm.responder = lambda messages, kwargs: (
            "В роли: " + " ".join(_toks(messages, kwargs)))
        w.llm.reset()
        chatty_template = pc.ProtectedText(
            "Уточни, что именно нужно.",
            protected=("Уточни, что именно нужно.",), authorial=True)
        chatty = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=chatty_template,
            instruction="уточни", situation="уточни",
            allow_commentary=True)
        assert chatty == "В роли: Уточни, что именно нужно."
        broad = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template="Уточни, что именно нужно.",
            instruction="уточни", situation="уточни",
            allow_commentary=True)
        assert broad == "Уточни, что именно нужно."


@pytest.mark.asyncio
async def test_behavioral_collection_only_authorial_content():
    """Round 4 B4: judge input keeps ALL authorial prose via structured
    delivery kinds/metadata; deterministic templates/sources/quotes/envelopes
    are excluded without fragile raw-text label/length heuristics."""
    import importlib.util
    import sys as _sys
    script = (Path(__file__).resolve().parents[1] /
              "evidence/r06-personality-all-replies/scripts/"
              "behavioral_eval.py")
    spec = importlib.util.spec_from_file_location("r06_beh_collect", script)
    mod = importlib.util.module_from_spec(spec)
    _sys.modules["r06_beh_collect"] = mod
    spec.loader.exec_module(mod)
    from services import factcheck_renderer as fr

    class _Session:
        def __init__(self):
            self.messages = [
                {"message_id": 11,
                 "text": "Первый авторский абзац. «Цитата РОЛЬ_A» и "
                         "продолжение мысли.",
                 "reply_markup": SimpleNamespace(
                     inline_keyboard=[[SimpleNamespace(
                         text="Кнопка РОЛЬ_A", callback_data="x")]])},
                {"message_id": 12, "text": "<b>Подтверждается</b>"},
                {"message_id": 15,
                 "text": ("<b>Авторская мысль до цитаты.</b>\n\n"
                          "<blockquote>РОЛЬ_A внутри blockquote</blockquote>"
                          "\n\nСтатус: РОЛЬ_A\n\n"
                          "Источники:\n1. <a href=\"https://example.com/doc\">"
                          "example.com</a> — пересказ\n\n"
                          "Примечание: инструментальное исследование "
                          "не выполнялось — диагностический runtime "
                          "недоступен или не собран в этом запуске.\n\n"
                          "Авторская мысль после статуса, и цитата из "
                          "источника её подтверждает.")},
                {"message_id": 16,
                 "text": "Ещё одна авторская реплика без мусора."},
            ]
            self.edited_messages = [
                {"message_id": 11,
                 "text": "Первый авторский абзац (edited). "
                         "«Цитата РОЛЬ_A»."}]
            self.rich_messages = [
                {"message_id": 17,
                 "html": "<p>Rich authorial <blockquote>РОЛЬ_A"
                         "</blockquote> текст.</p>"}]
            self.callback_answers = [{"text": "callback toast РОЛЬ_A"}]

    class _World:
        def __init__(self):
            self.stack = SimpleNamespace(session=_Session())

    parts = mod._collect_delivered_parts(_World(), (0, 0, 0))
    assert parts == [
        "Первый авторский абзац (edited).",
        ("<b>Авторская мысль до цитаты.</b>\n\n"
         "Авторская мысль после статуса, и цитата из источника её "
         "подтверждает."),
        "Ещё одна авторская реплика без мусора.",
        "<p>Rich authorial текст.</p>",
    ], parts
    joined = "\n".join(parts)
    for leaked in ("«Цитата", "РОЛЬ_A", "blockquote", "Статус:", "Источники:",
                   "https://", "Примечание", "callback", "Кнопка"):
        assert leaked not in joined, leaked

    # ALL ordinary authorial prose is preserved verbatim, including
    # multi-sentence colon lines, verdict words and near-match headings.
    natural = {
        "Я пришла и статус мой вырос.": "Я пришла и статус мой вырос.",
        "Он ушёл, и цитата осталась в памяти.":
            "Он ушёл, и цитата осталась в памяти.",
        "Моя любимая фраза — цитата из книги.":
            "Моя любимая фраза — цитата из книги.",
        "Примечание к делу: это было странно.":
            "Примечание к делу: это было странно.",
        "Источник всех бед — ты.": "Источник всех бед — ты.",
        "Status update: всё хорошо.": "Status update: всё хорошо.",
        "Notice: это обычная фраза.": "Notice: это обычная фраза.",
        "Примечание: это обычная авторская фраза.":
            "Примечание: это обычная авторская фраза.",
        "Примечание: к делу это не относится, но скажу.":
            "Примечание: к делу это не относится, но скажу.",
        "Источник: мой личный опыт.": "Источник: мой личный опыт.",
        "Источники: это мои друзья.": "Источники: это мои друзья.",
        "Status: всё хорошо.": "Status: всё хорошо.",
        "Статус: я в порядке.": "Статус: я в порядке.",
        "Цитата: это просто слово.": "Цитата: это просто слово.",
        "Статус: я в порядке. Всё хорошо.":
            "Статус: я в порядке. Всё хорошо.",
        "Статус: я в порядке. Всё хорошо. Спасибо.":
            "Статус: я в порядке. Всё хорошо. Спасибо.",
        "Status: всё хорошо. Спасибо.": "Status: всё хорошо. Спасибо.",
        "Status: всё хорошо. Спасибо. Пока.":
            "Status: всё хорошо. Спасибо. Пока.",
        "Заметка: это моя мысль. И ещё одна.":
            "Заметка: это моя мысль. И ещё одна.",
        "Совет: возьми зонт. Будет дождь.":
            "Совет: возьми зонт. Будет дождь.",
        "Цитата: это просто слово. И ещё одно.":
            "Цитата: это просто слово. И ещё одно.",
        "Источник: мой личный опыт. Он важен.":
            "Источник: мой личный опыт. Он важен.",
        "Notice: это обычная фраза. И ещё одна.":
            "Notice: это обычная фраза. И ещё одна.",
        "Подтверждается успех.": "Подтверждается успех.",
        "Подтверждается моя мысль.": "Подтверждается моя мысль.",
        "Не подтверждается версия.": "Не подтверждается версия.",
        "Подтверждается частично вывод.": "Подтверждается частично вывод.",
        "Примечание: это частичный результат — моих усилий.":
            "Примечание: это частичный результат — моих усилий.",
        "Примечание: инструментальное исследование не выполнялось — "
        "по моим наблюдениям.":
            "Примечание: инструментальное исследование не выполнялось — "
            "по моим наблюдениям.",
        "Источники: это мои друзья. Они помогли.":
            "Источники: это мои друзья. Они помогли.",
        "Статус: я в порядке?": "Статус: я в порядке?",
        "Статус: я в порядке!": "Статус: я в порядке!",
        "Статус: я в порядке; всё хорошо.": "Статус: я в порядке; всё хорошо.",
        "Status:ok": "Status:ok",
        "step-id: 12": "step-id: 12",
        "Он сказал «секрет» и ушёл домой.": "Он сказал и ушёл домой.",
    }
    for raw, expected in natural.items():
        assert mod._extract_authorial_parts([raw]) == [expected], raw

    # Exact full product deterministic templates/source/quotes/envelopes are
    # excluded structurally for untagged raw parts.
    raw_deterministic_cases = [
        "<b>Подтверждается</b>",
        "<b>Не подтверждается</b>",
        "<b>Подтверждается частично</b>",
        fr._TECHNICAL_HEADLINE["deadline_exceeded"],
        fr._EXECUTION_TECHNICAL_HEADLINE["provider_timeout"],
        fr._EXECUTION_TECHNICAL_HEADLINE["rate_limit"],
        fr._EXECUTION_TECHNICAL_HEADLINE["cancelled"],
        fr._EXECUTION_TECHNICAL_FALLBACK,
        fr._PARTIAL_NOTICE + fr._PARTIAL_NOTICE_SUFFIX,
        "Недостаточно данных для проверки",
        fr._TECHNICAL_NOTICE["provider_unavailable"],
        fr._NO_LINKS_NOTICE,
        "Источники:\n1. <a href=\"https://example.com/doc\">"
        "example.com</a> — пересказ",
        "«РОЛЬ_A»", "'РОЛЬ_A'", "\"РОЛЬ_A\"", "“РОЛЬ_A”",
        "Статус: РОЛЬ_A", "Цитата: РОЛЬ_A",
        "<blockquote>РОЛЬ_A</blockquote>",
        "Примечание: инструментальное исследование не выполнялось — "
        "диагностический runtime недоступен или не собран в этом запуске.",
        "step_id: 12_ab", "chat_id: -1005778012842", "user_id: 42",
        "trace_id: abc_def", "request_id: 12_ab", "request-id: abc_1",
        "Status: ok_1", "K1: a_b",
    ]
    for raw in raw_deterministic_cases:
        assert mod._extract_authorial_parts([raw]) == [], raw

    # Raw ambiguous envelope-like prose is authorial; machine envelopes only.
    for raw in ("step_id: not a machine token",
                "user_id: это моя личная заметка. Вторая фраза."):
        assert mod._extract_authorial_parts([raw]) == [raw], raw

    # Structured delivery kind is authoritative: deterministic status/verdict
    # parts are excluded whole even with real single-sentence role prose;
    # tagged authorial parts keep prose with status-looking words.
    role = ROLES["A"]
    role_variants = [
        role,
        role.split(".")[0] + ".",
        role.replace(". ", "; "),
        role.replace(". ", ", "),
        role.replace(". ", ".\n"),
        "Я общительная девушка, говорю о себе в женском роде, обращаюсь "
        "на ты, подмечаю забавные бытовые детали и добродушно подтруниваю.",
    ]
    for role_variant in role_variants:
        for kind, text in (
            ("deterministic_status", "Статус: " + role_variant),
            ("deterministic_status", "Status: " + role_variant),
            ("verdict", "Подтверждается " + role_variant),
            ("deterministic_status",
             "Проверка не завершена: превышен лимит запросов " + role_variant),
            ("deterministic_notice",
             "Проверено частично: часть пунктов осталась без проверки — "
             "это не опровержение. " + role_variant),
        ):
            records = [
                mod.delivery_part("authorial", "Авторская реплика."),
                mod.delivery_part(kind, text),
            ]
            assert mod._extract_authorial_parts(records) == [
                "Авторская реплика."], (kind, text)
    # Raw untagged ambiguous status+role prose is authorial by contract.
    assert mod._extract_authorial_parts(["Статус: " + role]) == [
        "Статус: " + role]

    # Session delivery metadata (kind or segments) is honored in order.
    class _MetaSession:
        def __init__(self):
            self.messages = [
                {"message_id": 1, "text": "Статус: " + role,
                 "delivery": {"kind": "deterministic_status"}},
                {"message_id": 2, "text": "Первая авторская часть.",
                 "delivery": {"kind": "authorial"}},
                {"message_id": 3, "text": "Источники: текст\n\n"
                                          "Вторая авторская часть.",
                 "delivery": {"segments": [
                     {"kind": "source", "start": 0, "end": 16},
                     {"kind": "authorial", "start": 18, "end": 41}]}},
            ]
            self.edited_messages = []
            self.rich_messages = []
            self.callback_answers = []

    meta_world = SimpleNamespace(
        stack=SimpleNamespace(session=_MetaSession()))
    assert mod._collect_delivered_parts(meta_world, (0, 0, 0)) == [
        "Первая авторская часть.", "Вторая авторская часть."]

    # Multiline quotes removed structurally.
    assert mod._extract_authorial_parts(
        ["До цитаты «строка один\nстрока два» после цитаты."]
    ) == ["До цитаты после цитаты."]
    assert mod._extract_authorial_parts(
        ["Он сказал \"строка один\nстрока два\" и ушёл."]
    ) == ["Он сказал и ушёл."]

    # Long answer: structured status/quote-only first part excluded; segments
    # and omitted-first-sentence derive only from actual authorial text.
    long_records = [
        mod.delivery_part("deterministic_status", "Статус: " + role),
        mod.delivery_part("authorial",
                          "Это первое авторское предложение длинного ответа. "
                          "Это второе авторское предложение, содержащее "
                          "подробности. Это третье авторское предложение "
                          "с выводом."),
    ]
    long_parts = mod._extract_authorial_parts(long_records)
    assert len(long_parts) == 1 and role not in long_parts[0]
    response = "\n\n".join(long_parts)
    segmented = mod._long_segments(long_parts, response)
    assert "Статус" not in response and role not in response
    assert segmented["start"] and segmented["middle"] and segmented["end"]
    assert role not in mod._omit_first_sentence(response)

    class _RoleJudge:
        async def generate(self, messages, **kwargs):
            prompt = "\n".join(str(m.get("content") or "")
                               for m in messages)
            step = str(kwargs.get("step") or "")

            def _role(block):
                if ("общительная девушка" in block
                        or "говорю о себе в женском роде" in block):
                    return "A"
                if ("сдержанный мужчина" in block
                        or "обращаюсь на вы" in block):
                    return "B"
                return "B"

            if step == "judge_pair":
                left = prompt.split("LEFT:", 1)[1].split("RIGHT:", 1)[0]
                right = prompt.split("RIGHT:", 1)[1]
                return json.dumps({"left_role": _role(left),
                                   "right_role": _role(right)})
            body = prompt.split("Ответ:", 1)[1] if "Ответ:" in prompt else prompt
            return json.dumps({"role": _role(body), "confidence": 0.8})

    for status_fmt, kind in (
        ("Статус: {role}", "deterministic_status"),
        ("Status: {role}", "deterministic_status"),
        ("Подтверждается {role}", "verdict"),
        ("Проверка не завершена: превышен лимит запросов {role}",
         "deterministic_status"),
        ("Проверено частично: часть пунктов осталась без проверки — "
         "это не опровержение. {role}", "deterministic_notice"),
    ):
        neg = mod._build_samples()
        for sample in neg:
            short_role = role_variants[-1] if sample["true_role"] == "A" else (
                "Я сдержанный мужчина, обращаюсь на вы, различаю наблюдение "
                "и догадку, без флирта, шуток и фамильярности.")
            authorial = ("Нейтральный авторский текст без роли. "
                         "Ещё одно предложение для длины.")
            extracted = mod._extract_authorial_parts([
                mod.delivery_part("authorial", authorial),
                mod.delivery_part(kind, status_fmt.format(role=short_role)),
            ])
            assert extracted == [authorial], (status_fmt, extracted)
            sample.update({"status": "generated",
                           "response": "\n\n".join(extracted),
                           "delivered_parts": extracted})
        result = await mod._score_samples(
            neg, _RoleJudge(), judge_independent=True)
        assert result["passed"] is False, status_fmt
        assert result["diagnostic_formula_passed"] is False, status_fmt


@pytest.mark.asyncio
async def test_recheck_url_boundary_and_status_commentary_exactness():
    """Independent recheck: structural URL token boundaries keep valid mixed
    commentary; status-bearing routes never accept model state additions."""
    import re

    with R06World() as w:
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])

        def _toks(messages, kwargs):
            user = "\n".join(str(m.get("content") or "")
                             for m in messages if m.get("role") == "user")
            return list(dict.fromkeys(re.findall(r"\{\{F\d+\}\}", user)))

        base = ("Проверено: «Цена», 'Бета', лимит 50 мб, ссылка "
                "https://example.com/a и команда /paysupport. "
                "Не волнуйся: can't подвести.")
        mixed = pc.ProtectedText(base, protected=("«Цена»",))
        for sep in (", ", ";", " | "):
            w.llm.responder = (
                lambda messages, kwargs, _s=sep:
                "Ну слушай: " + _s.join(_toks(messages, kwargs))
                + " — готово.")
            w.llm.reset()
            got = await pc.authorial_template(
                chat_id=CHAT_X, llm=w.llm, template=mixed,
                instruction="x", situation=str(mixed))
            assert got != base and got.startswith("Ну слушай:"), sep
            for fact in ("«Цена»", "'Бета'", "50 мб",
                         "https://example.com/a", "/paysupport"):
                assert fact in got, (sep, fact, got)
            assert "не волнуйся" not in got.lower()

        # Changed/extra URL or merged word still falls back exactly.
        for suffix in (" https://evil.example/x", "/evil"):
            w.llm.responder = (
                lambda messages, kwargs, _s=suffix:
                "В роли: " + " ".join(_toks(messages, kwargs)) + _s)
            w.llm.reset()
            assert await pc.authorial_template(
                chat_id=CHAT_X, llm=w.llm, template=mixed,
                instruction="x", situation=str(mixed)) == base

        # Explicit URL token with trailing period accepts punctuation
        # boundaries (comma/period/colon/close-quote/space) and rejects
        # direct word continuation.
        url_base = "Ссылка: https://example.com/a. Подробности внутри."
        url_tpl = pc.ProtectedText(
            url_base, protected=("https://example.com/a.",))
        for suffix in (", готово.", ". Готово.", ": готово", "» готово",
                       " готово."):
            w.llm.responder = (
                lambda messages, kwargs, _s=suffix:
                "В роли: " + " ".join(_toks(messages, kwargs)) + _s)
            w.llm.reset()
            got = await pc.authorial_template(
                chat_id=CHAT_X, llm=w.llm, template=url_tpl,
                instruction="x", situation=str(url_tpl))
            assert got != url_base and "https://example.com/a." in got, suffix
        w.llm.responder = (
            lambda messages, kwargs:
            "В роли: " + " ".join(_toks(messages, kwargs)) + "готово.")
        w.llm.reset()
        assert await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=url_tpl,
            instruction="x", situation=str(url_tpl)) == url_base

        # Broad allow_commentary alone does not unlock any deterministic status.
        for suffix in (" теперь включено", "", ):
            w.llm.responder = (
                lambda messages, kwargs, _s=suffix:
                "В роли: " + " ".join(_toks(messages, kwargs)) + _s)
            w.llm.reset()
            assert await pc.authorial_template(
                chat_id=CHAT_X, llm=w.llm, template="Скачивание отключено",
                instruction="x", situation="Скачивание отключено",
                allow_commentary=True) == "Скачивание отключено"

        # Actual video cooldown/busy/stale routes preserve exact server text
        # against unpunctuated status contradictions.
        import handlers.video_download as vd
        old_dl = vd._downloader
        old_rem = vd.cooldown_remaining
        old_mod = vd.media_download.module_enabled
        try:
            replies = []
            async def _reply(text, **kwargs):
                replies.append(str(text))
                return SimpleNamespace(message_id=len(replies))
            msg = SimpleNamespace(
                chat=SimpleNamespace(id=CHAT_X),
                from_user=SimpleNamespace(id=BUYERS["pavel"]),
                message_id=44, reply=_reply)
            vd._downloader = SimpleNamespace(llm=w.llm, busy=False)
            async def _rem30(*a, **k):
                return 30.0
            vd.cooldown_remaining = _rem30
            w.llm.responder = (
                lambda messages, kwargs:
                "В роли: " + " ".join(_toks(messages, kwargs))
                + " теперь можно качать")
            w.llm.reset()
            await vd._download_without_menu(
                SimpleNamespace(), msg, "https://example.com/v",
                CHAT_X, BUYERS["pavel"])
            assert replies and "30" in replies[-1]
            assert "теперь можно качать" not in replies[-1]
            assert replies[-1] in [
                p.replace("{remaining_time}",
                          vd.format_remaining_time(30.0))
                for p in vd.VD_COOLDOWN_PHRASES]

            answers = []
            class _Cb:
                def __init__(self, data):
                    self.data = data
                    self.message = SimpleNamespace(
                        chat=SimpleNamespace(id=CHAT_X))
                    self.from_user = SimpleNamespace(id=BUYERS["pavel"])
                async def answer(self, text=None, **kwargs):
                    answers.append({"text": text, "kwargs": kwargs})
            async def _enabled(*a, **k):
                return True
            vd.media_download.module_enabled = _enabled
            vd._downloader = SimpleNamespace(llm=w.llm, busy=True)
            w.llm.responder = (
                lambda messages, kwargs:
                "В роли: " + " ".join(_toks(messages, kwargs))
                + " можно качать")
            vd._PENDING.clear()
            vd._PENDING[(CHAT_X, BUYERS["pavel"])] = {
                "urls": ["https://example.com/v"], "probes": [None],
                "selected": 0, "trigger_message_id": 44,
                "expires": __import__("time").monotonic() + 300,
            }
            w.llm.reset(); answers.clear()
            await vd.cb_pick_quality(_Cb("vd:1080"),
                                     bot=SimpleNamespace(id=42))
            assert str(answers[-1]["text"]) in vd.VD_BUSY_PHRASES
            assert "можно качать" not in str(answers[-1]["text"])
            # Stale menu status remains exact against appended speech.
            vd._PENDING.clear()
            w.llm.reset(); answers.clear()
            await vd.cb_pick_quality(_Cb("vd:1080"),
                                     bot=SimpleNamespace(id=42))
            assert str(answers[-1]["text"]) == "эта менюха протухла"
        finally:
            vd._downloader = old_dl
            vd.cooldown_remaining = old_rem
            vd.media_download.module_enabled = old_mod
            vd._PENDING.clear()

        # Summary UX, checkup and factcheck orchestrator status helpers keep
        # exact templates against appended status claims.
        from handlers import summary as summary_handler
        sent = []
        class _Bot:
            id = 42
            async def send_message(self, chat_id=None, text="", **kw):
                sent.append(str(text))
                return SimpleNamespace(message_id=len(sent))
        w.llm.responder = (
            lambda messages, kwargs:
            "В роли: " + " ".join(_toks(messages, kwargs))
            + " теперь готово")
        w.llm.reset()
        await summary_handler._safe_send(
            _Bot(), CHAT_X, summary_handler._UX_NOT_READY)
        assert sent[-1] == summary_handler._UX_NOT_READY

        import handlers.checkup as checkup_handler
        old_svc = checkup_handler._service
        try:
            checkup_handler._service = SimpleNamespace(llm=w.llm)
            template = "журнал лег, а внутренний буфер логов сгорел"
            spoken = await checkup_handler._speak_template(
                CHAT_X, template, instruction="x", situation=template)
            assert spoken == template
        finally:
            checkup_handler._service = old_svc

        from services import factcheck_orchestrator as orch
        template = "база подавилась"
        spoken = await orch._speak_template(
            SimpleNamespace(llm=w.llm), CHAT_X, template,
            instruction="x", situation=template)
        assert spoken == template


@pytest.mark.asyncio
async def test_recheck4_factcheck_plain_fallback_preserves_provenance():
    """HTML→plain factcheck fallback carries/recomputes structured delivery
    segments for every chunk; degraded plain source rows are excluded by
    provenance (not text heuristics) and authorial text stays exact."""
    import importlib.util
    import sys as _sys
    from types import SimpleNamespace
    from aiogram.exceptions import TelegramBadRequest

    script = (Path(__file__).resolve().parents[1] /
              "evidence/r06-personality-all-replies/scripts/"
              "behavioral_eval.py")
    spec = importlib.util.spec_from_file_location("r06_beh_fb", script)
    beh = importlib.util.module_from_spec(spec)
    _sys.modules["r06_beh_fb"] = beh
    spec.loader.exec_module(beh)
    from services import factcheck_renderer as fr
    from services import telegram_send as ts
    from services.factcheck_orchestrator import (
        CheckedVerdict, EvidenceMap, EvidenceRef, FactcheckPresentation,
    )

    def _verdict(urls):
        refs = tuple(
            EvidenceRef(evidence_id=f"ev{i}", url=u, support="text",
                        source_kind="secondary")
            for i, u in enumerate(urls, 1))
        return CheckedVerdict(
            verdict_text="", route="temporal", factual_verdict="supported",
            execution_status="complete", evidence=EvidenceMap(refs=refs))

    def _recorded(bot):
        records = []
        for item in bot.delivered:
            rec = {"text": item["text"]}
            if item["meta"] is not None:
                rec["delivery"] = item["meta"]
            records.append(rec)
        return records

    class _Bot:
        def __init__(self):
            self.delivered = []
            self.attempts = []

        async def send_message(self, chat_id, text, **kw):
            self.attempts.append({
                "text": str(text), "meta": ts.current_delivery_meta(),
                "parse_mode": kw.get("parse_mode")})
            if kw.get("parse_mode"):
                raise TelegramBadRequest(method=None, message="bad html")
            self.delivered.append({
                "text": str(text), "meta": ts.current_delivery_meta()})
            return SimpleNamespace(message_id=len(self.delivered))

    # 1) Single-message fallback with degraded plain source row containing
    # role-like text in link title/URL.
    url = "https://example.com/ROLE_A"
    body = "Авторский ответ по существу."
    p = FactcheckPresentation(text=body, links=(url,), notice="")
    rp = fr.render_factcheck(p, _verdict([url]))
    assert getattr(rp.text, "delivery_meta", None)
    bot = _Bot()
    await fr.deliver_factcheck(bot, -1001, rp, reply_to_message_id=5)
    assert len(bot.delivered) == 1
    assert bot.delivered[0]["meta"] is not None
    fparts = beh._extract_authorial_parts(_recorded(bot))
    assert fparts == [body], fparts
    assert all("Источник" not in x and "example.com" not in x
               and "РОЛЬ_A" not in x and "Подтверждается" not in x
               for x in fparts)
    # Plain fallback delivers exact visible text (no lying/dropped content).
    assert bot.delivered[0]["text"] == fr.visible_text(
        fr.split_entity_safe(rp.text, fr._CHUNK_LIMIT)[0])
    assert "Источники:\n1. example.com — пересказ" in bot.delivered[0]["text"]

    # 2) Multi-source degraded plain source block, both source rows excluded.
    urls = ("https://example.com/ROLE_A",
            "https://example.com/another")
    p2 = FactcheckPresentation(text=body, links=urls, notice="")
    rp2 = fr.render_factcheck(p2, _verdict(urls))
    bot2 = _Bot()
    await fr.deliver_factcheck(bot2, -1001, rp2, reply_to_message_id=5)
    assert len(bot2.delivered) == 1
    meta2 = bot2.delivered[0]["meta"] or {}
    assert {s["kind"] for s in meta2.get("segments", [])} == {
        "verdict", "authorial", "source"}
    parts2 = beh._extract_authorial_parts(_recorded(bot2))
    assert parts2 == [body], parts2
    plain2 = bot2.delivered[0]["text"]
    assert "1. example.com — пересказ" in plain2
    assert "2. example.com — пересказ" in plain2

    # 3) Long multi-chunk fallback: every chunk projected metadata; all
    # authorial chunks remain in order; no source/verdict leak.
    paras = [
        f"Авторский абзац номер {i}. "
        + "Это содержательное продолжение мысли без служебных пометок. " * 8
        for i in range(100)
    ]
    long_body = "\n\n".join(paras)
    long_url = "https://example.com/ROLE_A/doc"
    p3 = FactcheckPresentation(text=long_body, links=(long_url,), notice="")
    rp3 = fr.render_factcheck(p3, _verdict([long_url]))
    expected_chunks = fr.split_entity_safe(rp3.text, fr._CHUNK_LIMIT)
    assert len(expected_chunks) > 1
    bot3 = _Bot()
    # Multiple chunks fallback all HTML failures; fallback plain chunks may
    # themselves be sent via plain path without parse_mode.
    await fr.deliver_factcheck(bot3, -1001, rp3, reply_to_message_id=5)
    assert len(bot3.delivered) >= len(expected_chunks)
    for item in bot3.delivered:
        assert item["meta"] is not None
        assert item["meta"].get("segments")
    parts3 = beh._extract_authorial_parts(_recorded(bot3))
    joined3 = "\n".join(parts3)
    assert "Авторский абзац номер 0" in joined3
    assert "Авторский абзац номер 99" in joined3
    assert "Источники:" not in joined3
    assert "example.com" not in joined3
    assert "РОЛЬ_A" not in joined3
    assert "Подтверждается" not in joined3
    # No dropped content: delivered texts equal visible fallback chunks of
    # entity-safe chunks (visible chunks are sent unchanged in order).
    visible_expected = [fr.visible_text(c) for c in expected_chunks]
    assert [x["text"] for x in bot3.delivered] == visible_expected
