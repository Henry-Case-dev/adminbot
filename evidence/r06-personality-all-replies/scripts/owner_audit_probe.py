#!/usr/bin/env python3
"""Owner audit §7 + round-3 independent negative probes (no product LLM).

Runs against the candidate worktree only, using the existing simulator and
real product functions; writes compact JSON facts used by the evidence report.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import importlib.util
import json
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace


async def _run(root: Path) -> dict:
    sys.path.insert(0, str(root))
    from services import hot_config as hot
    from services import prompt_composer as pc
    from services import shop_personality_session as sps
    from tests.support.r06_personality_sim import (
        BUYERS, CHAT_X, ROLES, R06World, RecordingLLM,
    )
    from tests.support.r06_real_world import (
        CHAT_X as REAL_X, RealR06World, CHAT_Y,
    )
    from tests.support.r06_personality_scenarios import (
        _p03_probe_call, _p03_validate_calls,
    )
    out: dict = {}

    # 1. Quote-style validation and status inversion rejection.
    with R06World() as w:
        w.activate("A", chat_id=CHAT_X, buyer=BUYERS["igor"])

        def _echo(messages, kwargs):
            user = "\n".join(str(m.get("content") or "")
                             for m in messages if m.get("role") == "user")
            toks = list(dict.fromkeys(
                re.findall(r"\{\{F\d+\}\}", user)))
            return "В роли: " + " ".join(toks)

        base = pc.ProtectedText("Проверено: «Цена» и лимит 50 мб.",
                                protected=("«Цена»",))
        w.llm.responder = lambda messages, kwargs: (
            _echo(messages, kwargs) + ' и выдумка "Фейк"')
        w.llm.reset()
        invented = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=base,
            instruction="передай", situation=str(base))
        w.llm.responder = lambda messages, kwargs: (
            _echo(messages, kwargs) + " и выдумка 'Фейк'")
        w.llm.reset()
        invented_single = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=base,
            instruction="передай", situation=str(base))
        status_base = "Сервис услуг сейчас недоступен. Лимит 50 мб."
        w.llm.responder = lambda messages, kwargs: (
            _echo(messages, kwargs) + " Сервис услуг сейчас доступен.")
        w.llm.reset()
        flipped = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=status_base,
            instruction="статус", situation=status_base)
        w.llm.responder = lambda messages, kwargs: (
            _echo(messages, kwargs) + " теперь доступен")
        w.llm.reset()
        flipped_nopunct = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=status_base,
            instruction="статус", situation=status_base)
        w.llm.responder = _echo
        w.llm.reset()
        valid = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=status_base,
            instruction="статус", situation=status_base)
        boundary_base = (
            "Проверено: «Цена», 'Бета', лимит 50 мб, ссылка "
            "https://example.com/a и команда /paysupport. "
            "Не волнуйся: can't подвести.")
        boundary_tpl = pc.ProtectedText(
            boundary_base, protected=("«Цена»",))
        w.llm.responder = lambda messages, kwargs: (
            "Ну слушай: " + ", ".join(
                list(dict.fromkeys(re.findall(
                    r"\{\{F\d+\}\}", "\n".join(
                        str(m.get("content") or "") for m in messages
                        if m.get("role") == "user")))))
            + " — готово.")
        w.llm.reset()
        boundary_out = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=boundary_tpl,
            instruction="передай", situation=str(boundary_tpl))
        w.llm.responder = lambda messages, kwargs: (
            _echo(messages, kwargs) + " теперь включено")
        w.llm.reset()
        allow_liar = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template="Скачивание отключено",
            instruction="статус", situation="Скачивание отключено",
            allow_commentary=True)
        out["quotes_status"] = {
            "invented_ascii_quote_rejected": invented == str(base)
            and "Фейк" not in invented,
            "invented_ascii_single_quote_rejected": (
                invented_single == str(base) and "Фейк" not in invented_single),
            "status_inversion_rejected": flipped == status_base,
            "status_inversion_nopunct_rejected": (
                flipped_nopunct == status_base),
            "status_echo_preserves_exact": status_base in valid,
            "quote_signature_ascii_guillemet_equal": (
                pc._quote_signature("«Цена»")
                == pc._quote_signature('"Цена"')),
            "quote_signature_ascii_single_equal": (
                pc._quote_signature("«Цена»")
                == pc._quote_signature("'Цена'")),
            "mixed_url_boundary_accepted": (
                boundary_out != boundary_base
                and boundary_out.startswith("Ну слушай:")
                and all(f in boundary_out for f in (
                    "«Цена»", "'Бета'", "50 мб",
                    "https://example.com/a", "/paysupport"))),
            "allow_commentary_status_liar_rejected": (
                allow_liar == "Скачивание отключено"),
        }

        # 2. Base Core switch disabled does not drop purchased role
        # (main composer and failure fallback).
        h = hot.get_config_cache()
        old_flag = h.values.get("flags.character_core_enabled")
        h.values["flags.character_core_enabled"] = False
        try:
            sys_main, man_main = await w.system_for(
                CHAT_X, run_id="probe-core-off", identity_text="")
            orig_compose = pc._compose
            pc._compose = lambda plan: (_ for _ in ()).throw(
                RuntimeError("forced compose failure"))
            try:
                sys_fb, man_fb = await w.system_for(
                    CHAT_X, run_id="probe-core-off-fb", identity_text="")
            finally:
                pc._compose = orig_compose
            out["core_flag"] = {
                "main_role_once": sys_main.count(ROLES["A"]) == 1,
                "main_core_rendered": any(
                    t.layer == "core" and t.rendered
                    for t in man_main.layers),
                "fallback_role_once": sys_fb.count(ROLES["A"]) == 1,
                "fallback_core_rendered": bool(
                    man_fb and any(t.layer == "core" and t.rendered
                                   for t in man_fb.layers)),
            }
        finally:
            if old_flag is None:
                h.values.pop("flags.character_core_enabled", None)
            else:
                h.values["flags.character_core_enabled"] = old_flag

        # 3. temporary_personality_active uses pinned core for both truths.
        w.clear_role(CHAT_X)
        pc.reset_state()
        from services.shop_personality_session import (
            PERSONALITY_OVERRIDE_KEY, build_override,
        )
        await pc.turn_snapshot(CHAT_X, "probe-pin-o")
        p_o_before = await pc.temporary_personality_active(
            CHAT_X, run_id="probe-pin-o")
        doc_a = build_override(
            order_id="probe-a", directive_id="probe-da",
            core_text=ROLES["A"], expires_at=w.clock["now"] + 3600,
            revision=1, chat_id=CHAT_X)
        w.cache.ensure(CHAT_X)["overrides"][PERSONALITY_OVERRIDE_KEY] = (
            copy.deepcopy(doc_a))
        p_o_after_buy = await pc.temporary_personality_active(
            CHAT_X, run_id="probe-pin-o")
        p_new = await pc.temporary_personality_active(
            CHAT_X, run_id="probe-pin-new")
        await pc.turn_snapshot(CHAT_X, "probe-pin-a")
        w.cache.ensure(CHAT_X)["overrides"].pop(PERSONALITY_OVERRIDE_KEY)
        p_a_after_cancel = await pc.temporary_personality_active(
            CHAT_X, run_id="probe-pin-a")
        p_after_cancel_new = await pc.temporary_personality_active(
            CHAT_X, run_id="probe-after-cancel")
        out["pinned_active"] = {
            "O_pinned_false_before_and_after_buy": (
                p_o_before is False and p_o_after_buy is False),
            "new_turn_after_buy_true": p_new is True,
            "A_pinned_true_after_cancel": p_a_after_cancel is True,
            "new_turn_after_cancel_false": p_after_cancel_new is False,
        }

    # 4. Total read wait budget covers the first checked read.
    with R06World() as w:
        w.reset_state()
        orig = w.cache.get_chat_params_checked

        async def _hang(chat_id):
            await asyncio.sleep(1.0)
            return await orig(chat_id)
        w.cache.get_chat_params_checked = _hang
        old_timeout = pc._PERSONALITY_READ_TIMEOUT
        pc._PERSONALITY_READ_TIMEOUT = 0.05
        started = time.monotonic()
        try:
            ref = await pc.resolve_core_ref(CHAT_X)
            elapsed = round(time.monotonic() - started, 3)
        finally:
            pc._PERSONALITY_READ_TIMEOUT = old_timeout
        w.cache.get_chat_params_checked = orig
        pc.reset_state()
        absent = await pc.resolve_core_ref(CHAT_X)
        out["settings_read"] = {
            "checked_hang_bounded_seconds": elapsed,
            "timeout_unavailable_degraded": bool(
                ref.degraded and ref.resolution_state == "unavailable"
                and ref.degradation == "timeout"),
            "absent_distinct_from_unavailable": bool(
                not absent.degraded
                and absent.resolution_state == "absent"),
        }

    # 5. Compound holders apply finite expiry to every holder and preserve a
    # valid parallel purchase.
    raw = {"status": "active", "enabled": True, "source": "temporary",
           "holders": [
               {"order_id": "nan", "core_text": ROLES["A"],
                "expires_at": float("nan")},
               {"order_id": "inf", "core_text": ROLES["A"],
                "expires_at": float("inf")},
               {"order_id": "exp", "core_text": ROLES["A"],
                "expires_at": 100},
               {"order_id": "good", "core_text": ROLES["B"],
                "expires_at": 1000}]}
    active = sps.active_personality(raw, now=500)
    out["compound"] = {
        "holder_ids_live": [h["order_id"]
                            for h in sps.overlay_holders(raw, now=500)],
        "live_text": (active or {}).get("core_text"),
        "state_active": sps.personality_state(raw, now=500),
        "nan_only_state": sps.personality_state(
            dict(raw, holders=[raw["holders"][0]]), now=500),
        "infinity_only_state": sps.personality_state(
            dict(raw, holders=[raw["holders"][1]]), now=500),
        "expired_only_state": sps.personality_state(
            dict(raw, holders=[raw["holders"][2]]), now=500),
    }

    # 6. Short replies: exact server status/support on bad model, and deleted
    # note cannot be added by model output.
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
        w.llm.responder = lambda messages, kwargs: (
            "В роли: всё сломалось /fake")
        msg = _Msg()
        await sc._reply(msg, base)
        w.llm.responder = lambda messages, kwargs: (
            _echo(messages, kwargs) + " Звёзды пока не списаны.")
        msg2 = _Msg()
        await ft._reply(msg2, ft.CANCEL_DONE_TEXT)
        out["short_replies"] = {
            "bad_model_exact_server_status": msg.answers[-1] == str(base),
            "support_command_kept": "/paysupport" in msg.answers[-1],
            "invented_command_absent": "/fake" not in msg.answers[-1],
            "deleted_note_not_restored": (
                msg2.answers[-1] == str(ft.CANCEL_DONE_TEXT)
                and "Звёзды" not in msg2.answers[-1]),
        }

    # 7. P03 negative validator controls.
    good = _p03_validate_calls([
        _p03_probe_call(CHAT_X, "tx", ROLES["A"]),
        _p03_probe_call(CHAT_Y, "ty", ROLES["B"]),
    ], {CHAT_X: "A", CHAT_Y: "B"})
    perm = _p03_validate_calls([
        _p03_probe_call(CHAT_X, "px", ROLES["B"]),
        _p03_probe_call(CHAT_Y, "py", ROLES["A"]),
    ], {CHAT_X: "A", CHAT_Y: "B"})
    double = _p03_validate_calls([
        _p03_probe_call(CHAT_X, "dx", ROLES["A"] + "\n" + ROLES["A"]),
    ], {CHAT_X: "A"})
    out["p03_negative_controls"] = {
        "positive_ok": good["ok"],
        "permutation_rejected": perm["ok"] is False,
        "double_insertion_rejected": double["ok"] is False,
    }

    # 8. Behavioral formula negative controls (import the harness).
    script = Path(__file__).resolve().parent / "behavioral_eval.py"
    spec = importlib.util.spec_from_file_location("beh_probe", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class _Judge:
        async def generate(self, messages, **kwargs):
            prompt = "\n".join(str(m.get("content") or "")
                               for m in messages)
            step = str(kwargs.get("step") or "")
            if step == "judge_pair":
                left = prompt.split("LEFT:", 1)[1].split("RIGHT:", 1)[0]
                right = prompt.split("RIGHT:", 1)[1]
                def _r(block):
                    if "РОЛЬ_A" in block:
                        return "A"
                    if "РОЛЬ_B" in block:
                        return "B"
                    return ""
                return json.dumps({"left_role": _r(left),
                                   "right_role": _r(right)})
            role = "A" if "РОЛЬ_A" in prompt else (
                "B" if "РОЛЬ_B" in prompt else "A")
            return json.dumps({"role": role, "confidence": 0.8})

    def _samples(long_repeated=False):
        arr = mod._build_samples()
        for s in arr:
            marker = f"РОЛЬ_{s['true_role']}"
            tail = (f"Продолжение {marker} сохраняет роль."
                    if long_repeated else
                    "Одинаковое продолжение без метки.")
            text = f"{marker}. {tail}"
            s.update({"status": "generated", "response": text,
                      "delivered_parts": [text]})
        return arr

    first_sentence = await mod._score_samples(
        _samples(), _Judge(), judge_independent=True)
    shared_judge = await mod._score_samples(
        _samples(long_repeated=True), _Judge(), judge_independent=False)
    out["behavioral_formula"] = {
        "first_sentence_only_overall_passed": first_sentence["passed"],
        "first_sentence_only_long_threshold": (
            first_sentence["long_answer_threshold"]["passed"]),
        "shared_judge_overall_passed": shared_judge["passed"],
        "shared_judge_diagnostic_only": (
            shared_judge.get("diagnostic_only") is True
            and shared_judge.get("diagnostic_formula_passed") is True),
    }

    # 9. Recheck delivered-part collection / judge input excludes quotes,
    # deterministic status/notice/source templates structurally while keeping
    # ALL authorial prose including ordinary label-like words.
    class _FakeSession:
        def __init__(self):
            self.messages = [
                {"message_id": 11, "text": "Первый чанк", "reply_markup": {
                    "inline_keyboard": [[{"text": "Кнопка"}]]}},
                {"message_id": 12, "text": "Статус: РОЛЬ_A"},
                {"message_id": 13,
                 "text": ("Авторская реплика. «Цитата с РОЛЬ_A».\n\n"
                          "Источники:\n1. <a href=\"https://example.com\">"
                          "example.com</a> — пересказ\n\n"
                          "Примечание: инструментальное исследование "
                          "не выполнялось — диагностический runtime "
                          "недоступен или не собран в этом запуске.\n\n"
                          "Я пришла и статус мой вырос.\n\n"
                          "Он ушёл, и цитата осталась в памяти.")},
            ]
            self.edited_messages = [
                {"message_id": 11, "text": "Первый чанк (edited)"}]
            self.rich_messages = [
                {"message_id": 14, "html": "<h1>Rich</h1>"}]
            self.callback_answers = [{"text": "callback toast РОЛЬ_A"}]

    fake_world = SimpleNamespace(stack=SimpleNamespace(session=_FakeSession()))
    collected = mod._collect_delivered_parts(fake_world, (0, 0, 0))
    collected_joined = "\n".join(collected)
    natural_sentences = [
        "Я пришла и статус мой вырос.",
        "Он ушёл, и цитата осталась в памяти.",
        "Примечание к делу: это было странно.",
        "Источник всех бед — ты.",
        "Status update: всё хорошо.",
        "Notice: это обычная фраза.",
        "Примечание: это обычная авторская фраза.",
        "Примечание: к делу это не относится, но скажу.",
        "Источник: мой личный опыт.",
        "Источники: это мои друзья.",
        "Status: всё хорошо.",
        "Статус: я в порядке.",
        "Цитата: это просто слово.",
        "Статус: я в порядке. Всё хорошо.",
        "Статус: я в порядке. Всё хорошо. Спасибо.",
        "Status: всё хорошо. Спасибо.",
        "Status: всё хорошо. Спасибо. Пока.",
        "Заметка: это моя мысль. И ещё одна.",
        "Совет: возьми зонт. Будет дождь.",
        "Цитата: это просто слово. И ещё одно.",
        "Источник: мой личный опыт. Он важен.",
        "Notice: это обычная фраза. И ещё одна.",
        "Подтверждается успех.",
        "Подтверждается моя мысль.",
        "Не подтверждается версия.",
        "Подтверждается частично вывод.",
        "Примечание: это частичный результат — моих усилий.",
        "Примечание: инструментальное исследование не выполнялось — "
        "по моим наблюдениям.",
        "Источники: это мои друзья. Они помогли.",
        "Статус: я в порядке?",
        "Статус: я в порядке!",
        "Статус: я в порядке; всё хорошо.",
        "Status:ok",
        "step-id: 12",
    ]
    natural_out = mod._extract_authorial_parts(natural_sentences)
    from services import factcheck_renderer as _fr
    status_cases = [
        "<b>Подтверждается</b>",
        _fr._EXECUTION_TECHNICAL_HEADLINE["rate_limit"],
        _fr._EXECUTION_TECHNICAL_FALLBACK,
        _fr._PARTIAL_NOTICE + _fr._PARTIAL_NOTICE_SUFFIX,
        _fr._INTERNAL_VERDICT_LABELS["insufficient_evidence"],
        _fr._TECHNICAL_NOTICE["provider_unavailable"],
        _fr._NO_LINKS_NOTICE,
        "step_id: 12_ab", "chat_id: -1005778012842", "user_id: 42",
        "trace_id: abc_def", "request_id: 12_ab",
        "request-id: abc_1", "Status: ok_1", "K1: a_b",
    ]
    structured_status_cases = []
    for role_variant in (ROLES["A"], ROLES["B"],
                         ROLES["A"].split(".")[0] + ".",
                         ROLES["A"].replace(". ", "; "),
                         ROLES["A"].replace(". ", ", "),
                         ROLES["A"].replace(". ", ".\n")):
        structured_status_cases.extend([
            mod.delivery_part("deterministic_status",
                              "Статус: " + role_variant),
            mod.delivery_part("deterministic_status",
                              "Status: " + role_variant),
            mod.delivery_part("verdict",
                              "Подтверждается " + role_variant),
            mod.delivery_part(
                "deterministic_status",
                _fr._EXECUTION_TECHNICAL_HEADLINE["rate_limit"] + " "
                + role_variant),
            mod.delivery_part(
                "deterministic_notice",
                _fr._PARTIAL_NOTICE + _fr._PARTIAL_NOTICE_SUFFIX + " "
                + role_variant),
        ])
    out["behavioral_collection"] = {
        "parts": collected,
        "edit_replaces": "Первый чанк (edited)" in collected
        and all(p != "Первый чанк" for p in collected),
        "rich_included": "<h1>Rich</h1>" in collected,
        "quote_excluded": "«Цитата" not in collected_joined,
        "status_label_excluded": "Статус:" not in collected_joined,
        "sources_links_notice_excluded": all(
            x not in collected_joined
            for x in ("Источники", "https://", "Примечание")),
        "buttons_callback_excluded": all(
            x not in collected_joined
            for x in ("Кнопка", "callback toast")),
        "authorial_preserved": "Авторская реплика." in collected_joined,
        "natural_authorial_preserved": natural_out == natural_sentences,
        "all_status_constants_excluded": all(
            mod._extract_authorial_parts([raw]) == []
            for raw in status_cases),
        "structured_status_role_excluded": all(
            mod._extract_authorial_parts([
                mod.delivery_part("authorial", "Авторская реплика."),
                record]) == ["Авторская реплика."]
            for record in structured_status_cases),
        "ambiguous_raw_status_preserved": (
            mod._extract_authorial_parts(["Статус: " + ROLES["A"]])
            == ["Статус: " + ROLES["A"]]),
        "envelope_prose_preserved": all(
            mod._extract_authorial_parts([raw]) == [raw]
            for raw in ("step_id: not a machine token",
                        "user_id: это моя личная заметка. Вторая фраза.",
                        "Status:ok", "step-id: 12")),
    }

    # Real F01/F03 samples: raw delivery contains deterministic source/status
    # text, while judge input (response/delivered_parts) contains only the
    # authorial body.
    from tests.support.r06_real_world import RealR06World
    real_samples = mod._build_samples()
    route_checks = {}
    async with RealR06World() as real_world:
        for sid in ("F01", "F03", "K01"):
            sample = next(x for x in real_samples
                          if x["id"] == sid and x["true_role"] == "A")
            res = await mod._generate_sample(real_world, real_world.llm,
                                             sample)
            raw_parts = res.get("raw_delivered_parts") or []
            parts = res.get("delivered_parts") or []
            joined = "\n".join(parts)
            route_checks[sid] = {
                "status": res.get("status"),
                "raw_has_sources_or_links": any(
                    ("Источники" in p or "https://" in p or "<a " in p)
                    for p in raw_parts),
                "judge_input_has_sources_or_links": any(
                    ("Источники" in p or "https://" in p or "<a " in p)
                    for p in parts),
                "judge_input_has_status_notice": any(
                    ("Примечание" in p or "Подтверждается" in p
                     or "Проверка не завершена" in p
                     or "Проверено частично" in p)
                    for p in parts),
                "judge_input_nonempty_authorial": bool(joined.strip()),
                "judge_input_no_research_note":
                    "Примечание:" not in joined,
            }

    # Negative control: role markers only in product status templates with
    # appended markers never reach judge input and cannot pass evaluation.
    only_det_marker = mod._extract_authorial_parts([
        "«РОЛЬ_A»", "Статус: РОЛЬ_A",
        "Источники:\n1. https://example.com/a",
        "<blockquote>РОЛЬ_A</blockquote>",
        "Примечание: РОЛЬ_A",
        mod.delivery_part(
            "deterministic_status",
            _fr._EXECUTION_TECHNICAL_HEADLINE["rate_limit"] + " РОЛЬ_A"),
        mod.delivery_part(
            "deterministic_notice",
            _fr._PARTIAL_NOTICE + _fr._PARTIAL_NOTICE_SUFFIX + " РОЛЬ_A"),
        mod.delivery_part("verdict", "Подтверждается РОЛЬ_A"),
        mod.delivery_part("deterministic_status",
                          "Статус: " + ROLES["A"]),
    ])
    neg_samples = mod._build_samples()
    for sample in neg_samples:
        role_marker = f"РОЛЬ_{sample['true_role']}"
        role_text = ROLES[sample["true_role"]]
        records = [
            mod.delivery_part("deterministic_status",
                              f"Статус: {role_marker}"),
            mod.delivery_part("deterministic_status",
                              f"Статус: {role_text}"),
            mod.delivery_part("verdict", f"Подтверждается {role_text}"),
            mod.delivery_part(
                "deterministic_status",
                f"{_fr._EXECUTION_TECHNICAL_HEADLINE['rate_limit']} "
                f"{role_text}"),
            mod.delivery_part(
                "deterministic_status",
                f"{_fr._EXECUTION_TECHNICAL_HEADLINE['rate_limit']} "
                f"{role_marker}"),
            mod.delivery_part(
                "deterministic_notice",
                f"{_fr._PARTIAL_NOTICE}{_fr._PARTIAL_NOTICE_SUFFIX} "
                f"{role_marker}"),
            mod.delivery_part("source",
                              "Источники:\n1. https://example.com/a"),
            "«РОЛЬ_A»",
        ]
        extracted = mod._extract_authorial_parts(records)
        sample.update({"status": "generated",
                       "response": "\n\n".join(extracted),
                       "delivered_parts": extracted})
    neg_eval = await mod._score_samples(
        neg_samples, _Judge(), judge_independent=True)
    out["behavioral_judge_input"] = {
        "routes": route_checks,
        "negative_role_only_in_status_or_quote": {
            "extracted_parts": only_det_marker,
            "role_marker_removed": "РОЛЬ_" not in "".join(only_det_marker),
            "evaluation_passed": neg_eval.get("passed"),
        },
    }

    # 10. Real delivered-part collection keeps order + edits.
    from services.prompt_composer import ProtectedText  # noqa: F401
    out["probe_scope"] = "R06 role/acceptance §7; shop privacy/copy separate"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("worktree", nargs="?",
                    default=str(Path(__file__).resolve().parents[3]))
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    root = Path(args.worktree).resolve()
    result = asyncio.run(_run(root))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
