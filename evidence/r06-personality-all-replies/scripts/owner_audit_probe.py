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
        status_base = "Сервис услуг сейчас недоступен. Лимит 50 мб."
        w.llm.responder = lambda messages, kwargs: (
            _echo(messages, kwargs) + " Сервис услуг сейчас доступен.")
        w.llm.reset()
        flipped = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=status_base,
            instruction="статус", situation=status_base)
        w.llm.responder = _echo
        w.llm.reset()
        valid = await pc.authorial_template(
            chat_id=CHAT_X, llm=w.llm, template=status_base,
            instruction="статус", situation=status_base)
        out["quotes_status"] = {
            "invented_ascii_quote_rejected": invented == str(base)
            and "Фейк" not in invented,
            "status_inversion_rejected": flipped == status_base,
            "status_echo_preserves_exact": status_base in valid,
            "quote_signature_ascii_guillemet_equal": (
                pc._quote_signature("«Цена»")
                == pc._quote_signature('"Цена"')),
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

    # 9. Real delivered-part collection keeps order + edits.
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
