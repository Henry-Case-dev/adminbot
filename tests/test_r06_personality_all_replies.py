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
        assert any(layers.get("core") is True and
                   layers.get("identity") is True for layers in seen)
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
        assert any(layers.get("core") is True and
                   layers.get("identity") is True for layers in seen)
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
            assert replies[-1] != vd._cooldown_phrase(30.0)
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
            assert answers and answers[-1]["text"] == "В роли: ответ."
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
            assert answers and answers[-1]["text"] == "В роли: ответ."
            assert answers[-1]["text"] != "Скачивание отключено"
            assert w.llm.calls
            assert _recording_system(w.llm.calls[-1]).count(ROLES["A"]) == 1

            vd.media_download.module_enabled = _enabled
            vd._downloader = SimpleNamespace(llm=w.llm, busy=True)
            w.llm.reset(); answers.clear()
            await vd.cb_pick_quality(_Cb("vd:1080"),
                                     bot=SimpleNamespace(id=42))
            assert answers and answers[-1]["text"] == "В роли: ответ."
            assert answers[-1]["text"] not in vd.VD_BUSY_PHRASES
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
            assert replied and replied[-1] == "В роли: ответ."
            assert final_visible and final_visible[-1] == "В роли: ответ."
            assert all(x not in vd.VD_MULTI_LINK_PHRASES
                       for x in final_visible)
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
