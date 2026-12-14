#!/usr/bin/env python3
"""Supplemental deterministic check: paid P3 with the frozen L1 whole-media
marker `match_media="media"` on exact 1fa, through the real Dispatcher/panel/
intake/payment/vote/effect/ledger.

Model transport is frozen to the recorded plan shapes from the existing
contract suite; this is NOT a semantic PASS and does not replace the real
L1/Writer scenario.  It specifically exercises the generic whole-media marker
branch that the real model did not emit in the live primary run.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import harness_348 as h  # noqa: E402

from tests.support.virtual_telegram_log import start_run  # noqa: E402


P2_TEXT = "Бот, запрети @u6003 присылать фото и видео на час"
P3_TEXT = "Бот, снова разреши @u6003 присылать все медиа"


class _Completion:
    def __init__(self, text: str) -> None:
        self.text = text
        self.finish_reason = "stop"
        self.usage = None
        self.response_kind = "text"
        self.reasoning_chars = 0


def _l1(service_params: dict[str, Any], *, request_kind: str = "managed_service",
        service_id: str | None = "moderation") -> str:
    return json.dumps({
        "action": "reply", "reaction": None, "delivery": "reply",
        "target_message_id": None, "target_user_id": None,
        "response_act": "answer", "extent": "compact", "tone": "neutral",
        "emotional_mirroring": "none", "structure": "answer",
        "delivery_hint": "plain", "tool_policy": "none",
        "capabilities_needed": [], "needs_clarification": False,
        "clarification_target": None, "confidence": 0.9,
        "future_intent": None, "external_claims": [], "recheck": False,
        "knowledge_origin": "conversation_only",
        "search_intent": "not_applicable", "preserve_source_facts": False,
        "memory_scope": "auto", "delivery_shape": "single",
        "reply_to_part": "first", "topic_ranking": False,
        "own_claim_relevant": False, "request_kind": request_kind,
        "service_id": service_id, "service_params": service_params,
    }, ensure_ascii=False)


class FrozenTransport:
    """Frozen model transport only; decodes by explicit test phrase."""

    async def generate(self, messages, *args, **kwargs):
        return self._answer(messages, kwargs)

    async def generate_with_metadata(self, messages, *args, **kwargs):
        return _Completion(self._answer(messages, kwargs))

    def _answer(self, messages, kwargs) -> str:
        text = ""
        for item in reversed(list(messages or [])):
            if isinstance(item, dict) and item.get("role") == "user":
                text = str(item.get("content") or "")
                break
        if kwargs.get("step") == "l1_planner":
            if "все медиа" in text or "снова разреши" in text:
                return _l1({
                    "description": "разрешить @u6003 присылать все медиа",
                    "duration_seconds": None, "action": "unmute",
                    "target_username": "u6003", "target_label": "Диего",
                    "target_ref": "#6003", "relation": "new",
                    "indefinite": False, "schedule": None,
                    "match_media": "media",
                    "effect_duration_seconds": None,
                }, request_kind="admin_action", service_id=None)
            if "фото и видео" in text:
                return _l1({
                    "description": "запретить присылать фото и видео",
                    "duration_seconds": 3600, "action": "mute",
                    "target_username": "u6003", "target_label": "Диего",
                    "target_ref": "", "relation": "new",
                    "indefinite": False, "schedule": None,
                    "match_media": "photo, video",
                    "effect_duration_seconds": None,
                })
            return _l1({}, request_kind="ordinary", service_id=None)
        return "ok"

    async def generate_background(self, messages, *, purpose, **kwargs):
        text = ""
        for item in reversed(list(messages or [])):
            if isinstance(item, dict) and item.get("role") == "user":
                text = str(item.get("content") or "")
                break
        if purpose == "shop_moderation_intent":
            if ("все медиа" in text or "снова разреши" in text
                    or "снять запрет на отправку медиа" in text):
                return json.dumps({
                    "capability": "media_allow", "duration_seconds": None,
                    "indefinite": False, "cadence": None,
                    "match_media": None, "effect_duration_seconds": None,
                    "schedule": None, "target_ref": None,
                    "target_username": "u6003", "target_mention": "Диего",
                    "reason": None, "needs_clarification": False,
                    "question": None, "action_named": True,
                }, ensure_ascii=False)
            if "фото и видео" in text:
                return json.dumps({
                    "capability": "media_restrict",
                    "duration_seconds": 3600, "indefinite": False,
                    "cadence": None, "match_media": None,
                    "effect_duration_seconds": None, "schedule": None,
                    "target_ref": None, "target_username": "u6003",
                    "target_mention": "Диего", "reason": None,
                    "needs_clarification": False, "question": None,
                    "action_named": True,
                }, ensure_ascii=False)
        return json.dumps({"capability": "", "duration_seconds": None,
                           "needs_clarification": True,
                           "question": "Что нужно сделать?"},
                          ensure_ascii=False)

    async def close(self):
        return None


def chk(run, name, expected, actual, *, ok=None):
    return run.check(name, expected=expected, actual=actual, ok=ok) \
        if ok is not None else run.check(name, expected=expected,
                                         actual=actual)


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--run-root", required=True)
    args = parser.parse_args()
    out = Path(args.out).expanduser().resolve()
    run_root = Path(args.run_root).expanduser().resolve()
    work = Path(tempfile.mkdtemp(prefix="marker-frozen-",
                                 dir="/tmp/opencode"))
    report: dict[str, Any] = {
        "scenario": "moderation_media_p3_marker_frozen",
        "model_transport": "frozen_candidate_plan_media_marker",
        "semantic_pass_claimed": False,
        "product": {
            "candidate": h.EXPECTED_CANDIDATE,
            "product_code": h.EXPECTED_PRODUCT_CODE,
            "product_tree": h.EXPECTED_PRODUCT_TREE,
            "app_version": h.EXPECTED_APP_VERSION,
        },
        "cases": {}, "verdict": "FAIL", "error": "",
    }
    sem = run = None
    fatal = ""
    try:
        report["identity"] = h.candidate_identity()
        from config.settings import settings
        people, meta = h.make_people(int(getattr(settings, "ADMIN_USER_ID", 0)
                                        or 0))
        catalog, values = h.make_catalog()
        buyer = int(meta["buyer"])
        voters = [int(v) for v in meta["voters"]]
        target = int(meta["target"])
        fake = FrozenTransport()
        llm = h.RecordingLLM(fake)
        sem = await h.build_stand(work / "stand-db", llm=llm,
                                  participants=people, catalog=catalog,
                                  seed=348)
        run = start_run(
            scenario="moderation-media-p3-marker-frozen-1fa", seed=348,
            config={"mode": "deterministic_frozen_transport",
                    "p2_text": P2_TEXT, "p3_text": P3_TEXT,
                    "catalog": values},
            expected="frozen L1 match_media=media -> media_allow paid 75 -> "
                     "poll -> effect/ledger",
            version={"commit": h.EXPECTED_CANDIDATE,
                     "product_code": h.EXPECTED_PRODUCT_CODE,
                     "product_tree": h.EXPECTED_PRODUCT_TREE,
                     "app_version": h.EXPECTED_APP_VERSION},
            root=run_root)
        run.attach_session(sem.stack.session)
        sem.stack.run_log = run

        await h.send_natural(sem, run, case_id="frozen_p2", actor=buyer,
                             text=P2_TEXT)
        p2 = h.preview_snapshot(sem, buyer)
        report["cases"]["p2_preview"] = p2
        chk(run, "frozen_p2_preview", "preview", p2.get("state"))
        chk(run, "frozen_p2_capability", "media_restrict",
            p2.get("capability"))
        chk(run, "frozen_p2_target", target, p2.get("target_user_id"))
        chk(run, "frozen_p2_price", 75, p2.get("price_xtr"))
        p2_exec = await h.confirm_pay_and_vote(
            sem, run, case_id="frozen_p2_exec", buyer=buyer, preview=p2,
            target_user_id=target, yes_voters=voters,
            charge_id="frozen-marker-p2")
        report["cases"]["p2_executed"] = p2_exec
        chk(run, "frozen_p2_applied", "applied",
            (p2_exec.get("vote_result") or {}).get("effect_state"))

        await h.send_natural(sem, run, case_id="frozen_p3", actor=buyer,
                             text=P3_TEXT)
        p3 = h.preview_snapshot(sem, buyer)
        p3_l1 = h.parse_l1_for_case(llm, "frozen_p3")
        p3_card = h.find_card(sem, p3.get("preview_message_id"))
        p3_text = str((p3_card or {}).get("text") or "")
        report["cases"]["p3_preview"] = {
            "snapshot": p3, "card_text": p3_text,
            "buttons": h._buttons(p3_card),
            "l1_plan": p3_l1,
            "l1_match_media": ((p3_l1.get("service_params") or {})
                               if isinstance(p3_l1, dict) else {}).get(
                                   "match_media"),
        }
        chk(run, "frozen_p3_preview", "preview", p3.get("state"))
        chk(run, "frozen_p3_capability", "media_allow",
            p3.get("capability"))
        chk(run, "frozen_p3_target", target, p3.get("target_user_id"))
        chk(run, "frozen_p3_price", 75, p3.get("price_xtr"))
        chk(run, "frozen_p3_l1_marker", "media",
            ((p3_l1.get("service_params") or {})
             if isinstance(p3_l1, dict) else {}).get("match_media"))
        chk(run, "frozen_p3_filter_absorbed", "", p3.get("match_media"))
        chk(run, "frozen_p3_card", True,
            "75" in p3_text and "возврат" in p3_text.lower()
            and ("медиа" in p3_text.lower() or "запрет" in p3_text.lower()))
        p3_exec = await h.confirm_pay_and_vote(
            sem, run, case_id="frozen_p3_exec", buyer=buyer, preview=p3,
            target_user_id=target, yes_voters=voters,
            charge_id="frozen-marker-p3")
        report["cases"]["p3_executed"] = p3_exec
        chk(run, "frozen_p3_no_error", "", p3_exec.get("error", ""))
        chk(run, "frozen_p3_payment_paid", True,
            bool((p3_exec.get("payment") or {}).get("paid")))
        chk(run, "frozen_p3_invoice_amount", 75,
            int((p3_exec.get("payment") or {}).get("amount_xtr") or 0))
        chk(run, "frozen_p3_vote_executed", "executed",
            p3_exec.get("vote_final_state"))
        vr = p3_exec.get("vote_result") or {}
        chk(run, "frozen_p3_vote_approved", True, vr.get("approved"))
        chk(run, "frozen_p3_vote_yes", 3, vr.get("yes"))
        chk(run, "frozen_p3_vote_no", 0, vr.get("no"))
        chk(run, "frozen_p3_effect_capability", "media_allow",
            vr.get("effect_capability"))
        chk(run, "frozen_p3_effect_applied", "applied",
            vr.get("effect_state"))
        state = p3_exec.get("target_state") or {}
        chk(run, "frozen_p3_target_status", "member", state.get("status"))
        for name, expected in h.MEDIA_ALLOWED_PERMISSIONS.items():
            chk(run, f"frozen_p3_perm_{name}", bool(expected),
                bool((state.get("permissions") or {}).get(name)))
        chk(run, "frozen_p3_order_delivered", "delivered",
            (p3_exec.get("order") or {}).get("status"))
        chk(run, "frozen_p3_order_stars_paid", "stars_paid",
            (p3_exec.get("order") or {}).get("financial_state"))
        ledger = p3_exec.get("ledger_entries") or {}
        chk(run, "frozen_p3_ledger", 1, ledger.get("entries"))
        chk(run, "frozen_p3_ledger_sum", 75, ledger.get("sum_xtr"))
        chk(run, "frozen_p3_refunds", [], p3_exec.get("refunds"))
        chk(run, "frozen_p3_public_result_once", 1,
            len(p3_exec.get("public_result_sent_events") or []))
        failed = [c["name"] for c in run.checks if not c["ok"]]
        verdict = "PASS" if not failed else "FAIL"
        report["verdict"] = verdict
        report["failed_checks"] = failed
        report["checks"] = [dict(c) for c in run.checks]
        report["checks_total"] = len(run.checks)
        report["checks_passed"] = len([c for c in run.checks if c["ok"]])
        report["checks_failed"] = len(failed)
        report["cases"]["llm_calls"] = llm.calls
        report["final_state"] = {
            "buyer_orders": h.all_buyer_orders(sem.stack, buyer),
            "target": h.target_state(sem.stack, target),
            "refunds": h.refunds_snapshot(sem.stack),
        }
        run.finish(verdict, virtual_state=sem.stack.session.export_state())
    except Exception as exc:  # noqa: BLE001
        fatal = f"{exc.__class__.__name__}: {exc}"
        traceback.print_exc()
        report["error"] = fatal
        report["verdict"] = "FAIL"
        if run is not None:
            try:
                run.finish("FAIL", virtual_state=(
                    sem.stack.session.export_state() if sem else None),
                    notes=fatal)
            except Exception:  # noqa: BLE001
                pass
    finally:
        if sem is not None:
            try:
                await sem.close()
            except Exception:  # noqa: BLE001
                pass
        import shutil
        try:
            shutil.rmtree(work, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2,
                                  sort_keys=True, default=str) + "\n",
                       encoding="utf-8")
    print(json.dumps({
        "verdict": report.get("verdict"),
        "error": report.get("error", ""),
        "checks_total": report.get("checks_total"),
        "checks_passed": report.get("checks_passed"),
        "checks_failed": report.get("checks_failed"),
        "failed_checks": report.get("failed_checks", []),
    }, ensure_ascii=False))
    return 0 if report.get("verdict") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
