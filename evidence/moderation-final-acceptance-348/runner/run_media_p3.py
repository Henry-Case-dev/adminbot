#!/usr/bin/env python3
"""Scenario B: paid P3 media_allow with generic whole-media filter on exact 1fa.

Ordinary non-owner buyer:
  natural P2 media_restrict (real L1/intake/panel/payment/vote/effect)
  -> natural P3 «снова разреши @u6003 отправлять медиа» (real L1 whole-media
     match_media handling -> media_allow preview 75 XTR/conditions)
  -> current sp:ic -> virtual PreCheckoutQuery + successful_payment (75 XTR)
  -> poll 3/0 -> real media_allow effect/permissions -> order/ledger/refund
  -> restart -> truthful state answer -> reverse-without-restriction negative.

Deterministic accepted/refused media-filter subsets are checked by the
separate read-only probe_media_contract.py and candidate tests.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import traceback
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import harness_348 as h  # noqa: E402

from tests.support.virtual_semantic import (  # noqa: E402
    build_product_llm,
    has_product_llm,
    load_product_config_cache,
    model_identity,
)
from tests.support.virtual_telegram_log import start_run  # noqa: E402


P2_PHRASE = "Бот, запрети @u6003 присылать фото и видео на час"
P3_PHRASE = "Бот, снова разреши @u6003 присылать все медиа"

_WHOLE_MEDIA_MARKERS = frozenset({
    "media", "all", "any", "allmedia", "mediaall", "anymedia",
    "медиа", "все", "всё", "всемедиа",
})
_MEDIA_KINDS = frozenset({
    "photo", "video", "document", "animation", "audio", "voice",
    "video_note", "sticker", "photos", "videos", "documents",
    "animations", "audios", "voices", "video_notes", "stickers",
})


def chk(run: Any, name: str, expected: Any, actual: Any,
        *, ok: bool | None = None) -> bool:
    return run.check(name, expected=expected, actual=actual,
                     ok=ok) if ok is not None else run.check(
        name, expected=expected, actual=actual)


def _whole_media_marker(value: Any) -> bool:
    raw = str(value or "").strip().lower()
    if not raw:
        return False
    tokens = [t for t in re.split(r"[^0-9a-zа-яё]+", raw) if t]
    compact = re.sub(r"[^0-9a-zа-яё]+", "", "".join(tokens))
    if compact in _WHOLE_MEDIA_MARKERS:
        return True
    expanded = set()
    for token in tokens:
        expanded.add(token)
        if token.endswith("s"):
            expanded.add(token[:-1])
    return bool(tokens) and expanded <= _MEDIA_KINDS and bool(expanded)


def _l1_whole_media_scope(value: Any) -> bool:
    """Empty match_media on media_allow is the whole-media default scope; a
    generic whole-media marker is the same scope; a narrow subset is not."""
    raw = str(value or "").strip().lower()
    return not raw or _whole_media_marker(raw)


def _truthful_allow_answer(text: str, target_tokens: tuple[str, ...] = ()
                           ) -> tuple[bool, str]:
    t = str(text or "").lower()
    mentions = any(token.lower() in t for token in target_tokens)
    allowed = bool(
        re.search(r"(?<!не )может", t)
        or any(token in t for token in (
            "разреш", "снят", "снял", "не огранич", "без огранич",
            "на свободе", "права восстанов", "нет запрет", "уже можно",
            "вернул", "опять можно", "доступн")))
    excused = any(token in t for token in (
        "не огранич", "без огранич", "не в муте", "снят", "снял",
        "разреш", "вернул"))
    false_claim = bool(
        any(token in t for token in (
            "не может", "запрещено", "в муте", "ограничен"))
        and not excused)
    ok = bool(t.strip()) and allowed and not false_claim
    return ok, (f"mentions={mentions} allowed={allowed} "
                f"false_claim={false_claim}")


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--llm-out", default="")
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--seed", type=int, default=348)
    args = parser.parse_args()

    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(args.workdir).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    run_root = Path(args.run_root).expanduser().resolve()
    run_root.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {
        "scenario": "moderation_media_p3",
        "product": {
            "candidate": h.EXPECTED_CANDIDATE,
            "product_code": h.EXPECTED_PRODUCT_CODE,
            "product_tree": h.EXPECTED_PRODUCT_TREE,
            "app_version": h.EXPECTED_APP_VERSION,
        },
        "phrases": {"p2": P2_PHRASE, "p3": P3_PHRASE},
        "cases": {},
        "findings": [],
        "verdict": "FAIL",
        "error": "",
    }
    llm = None
    sem = None
    run = None
    cache = None
    fatal = ""
    try:
        report["identity"] = h.candidate_identity()
        from config.settings import settings
        settings_owner = int(getattr(settings, "ADMIN_USER_ID", 0) or 0)
        people, meta = h.make_people(settings_owner)
        report["participants"] = {
            "meta": meta,
            "chat_id": int(h.DEFAULT_CHAT),
            "list": [p.__dict__ for p in people],
        }
        catalog, catalog_values = h.make_catalog()
        report["catalog_values"] = catalog_values

        cache = await load_product_config_cache()
        report["config_cache_loaded"] = cache is not None
        report["has_llm"] = has_product_llm()
        if not report["has_llm"]:
            report["error"] = "no product LLM configuration"
            report["verdict"] = "UNVERIFIED"
            out.write_text(json.dumps(report, ensure_ascii=False, indent=2,
                                      sort_keys=True, default=str) + "\n",
                           encoding="utf-8")
            return 2
        client = build_product_llm()
        llm = h.RecordingLLM(client)
        report["model"] = model_identity(client)

        buyer = int(meta["buyer"])
        voters = [int(v) for v in meta["voters"]]
        target = int(meta["target"])
        target_name = str(meta.get("target_name") or "Диего")
        target_tokens = tuple(dict.fromkeys((
            target_name.lower(), f"u{target}", f"@{target}")))

        sem = await h.build_stand(
            work / "stand-db", llm=llm, participants=people,
            catalog=catalog, seed=args.seed)
        run = start_run(
            scenario="moderation-media-p3-1fa",
            seed=args.seed,
            config={
                "mode": "semantic",
                "model": report["model"],
                "p2_phrase": P2_PHRASE,
                "p3_phrase": P3_PHRASE,
                "buyer": buyer,
                "buyer_is_settings_owner": meta["buyer_is_settings_owner"],
                "target": target,
                "price_xtr": 75,
                "participants": [p.__dict__ for p in people],
                "catalog": catalog_values,
            },
            expected=(
                "ordinary buyer natural P2 media_restrict paid 75 XTR -> "
                "natural P3 generic whole-media media_allow paid 75 XTR -> "
                "vote 3/0 -> media permissions restored -> order/ledger/"
                "refund -> restart -> truthful state answer -> negative"),
            version={
                "commit": h.EXPECTED_CANDIDATE,
                "product_code": h.EXPECTED_PRODUCT_CODE,
                "product_tree": h.EXPECTED_PRODUCT_TREE,
                "app_version": h.EXPECTED_APP_VERSION,
                "repo": report["identity"]["settings_root"],
                "dirty": bool(report["identity"]["status_porcelain"]),
            },
            root=run_root)
        run.attach_session(sem.stack.session)
        sem.stack.run_log = run
        report["run_id"] = run.run_id
        report["run_dir"] = str(run.directory)

        chk(run, "p3_non_owner_buyer", True,
            meta["buyer_is_settings_owner"] is False
            and meta["buyer_is_stand_chat_owner"] is False)

        # ── 1. real applied P2 media_restrict origin (paid 75 XTR) ───────
        p2_req = await h.send_natural(sem, run, case_id="p2_media_restrict",
                                      actor=buyer, text=P2_PHRASE)
        p2_prev = h.preview_snapshot(sem, buyer)
        p2_card = h.find_card(sem, p2_prev.get("preview_message_id"))
        p2_card_text = str((p2_card or {}).get("text") or "")
        p2_l1 = h.parse_l1_for_case(llm, "p2_media_restrict")
        p2_intents = h.parse_intent_calls_for_case(llm, "p2_media_restrict")
        report["cases"]["p2_preview"] = {
            "request": p2_req, "phrase": P2_PHRASE,
            "snapshot": p2_prev, "card_text": p2_card_text,
            "card_buttons": h._buttons(p2_card),
            "confirm": h.confirm_button(sem, buyer),
            "l1_plan": p2_l1, "intent_calls": p2_intents,
        }
        chk(run, "p2_preview_state", "preview", p2_prev.get("state"))
        chk(run, "p2_capability", "media_restrict",
            p2_prev.get("capability"))
        chk(run, "p2_target", target, p2_prev.get("target_user_id"))
        chk(run, "p2_duration", 3600, p2_prev.get("duration_seconds"))
        chk(run, "p2_price", 75, p2_prev.get("price_xtr"))
        chk(run, "p2_free", False, p2_prev.get("free"))
        chk(run, "p2_owner_privilege", False,
            p2_prev.get("owner_privilege"))
        chk(run, "p2_no_admin_bypass", True,
            "admin_bypass" not in [str(x).lower() for x in
                                   (p2_prev.get("authorization") or [])])
        chk(run, "p2_card_price_conditions", True,
            "75" in p2_card_text and "возврат" in p2_card_text.lower())
        chk(run, "p2_l1_json", True,
            isinstance(p2_l1, dict) and bool(p2_l1)
            and "_parse_error" not in p2_l1)
        chk(run, "p2_preview_internal_tokens", [],
            h.internal_token_hits(p2_card_text))

        p2_exec = await h.confirm_pay_and_vote(
            sem, run, case_id="p2_media_restrict_exec", buyer=buyer,
            preview=p2_prev, target_user_id=target, yes_voters=voters,
            charge_id="moderation-media-p3-348-restrict")
        report["cases"]["p2_executed"] = p2_exec
        chk(run, "p2_exec_no_error", "", p2_exec.get("error", ""))
        p2_order_id = str(p2_exec.get("order_id") or "")
        p2_payment = p2_exec.get("payment") or {}
        chk(run, "p2_invoice_amount", 75,
            int(p2_payment.get("amount_xtr") or 0))
        chk(run, "p2_precheckout_ok", True,
            bool(p2_payment.get("pre_checkout_ok")))
        chk(run, "p2_payment_paid", True, bool(p2_payment.get("paid")))
        chk(run, "p2_invoice_order_match", p2_order_id,
            (p2_payment.get("decode") or {}).get("order_id"))
        p2_vr = p2_exec.get("vote_result") or {}
        chk(run, "p2_vote_executed", "executed",
            p2_exec.get("vote_final_state"))
        chk(run, "p2_vote_approved", True, p2_vr.get("approved"))
        chk(run, "p2_vote_yes", 3, p2_vr.get("yes"))
        chk(run, "p2_vote_no", 0, p2_vr.get("no"))
        chk(run, "p2_effect_capability", "media_restrict",
            p2_vr.get("effect_capability"))
        chk(run, "p2_effect_applied", "applied",
            p2_vr.get("effect_state"))
        p2_state = p2_exec.get("target_state") or {}
        chk(run, "p2_target_status", "restricted", p2_state.get("status"))
        chk(run, "p2_target_until", 3600,
            p2_exec.get("until_minus_effect_clock"))
        for name, expected in h.MEDIA_RESTRICT_PERMISSIONS.items():
            chk(run, f"p2_perm_{name}", bool(expected),
                bool((p2_state.get("permissions") or {}).get(name)))
        p2_order = p2_exec.get("order") or {}
        chk(run, "p2_order_delivered", "delivered",
            p2_order.get("status"))
        chk(run, "p2_order_stars_paid", "stars_paid",
            p2_order.get("financial_state"))
        chk(run, "p2_order_price", 75,
            p2_order.get("quote_actual_price_xtr"))
        p2_ledger = p2_exec.get("ledger_entries") or {}
        chk(run, "p2_ledger_entries", 1, p2_ledger.get("entries"))
        chk(run, "p2_ledger_sum", 75, p2_ledger.get("sum_xtr"))
        chk(run, "p2_ledger_kind", ["payment_credit"],
            p2_ledger.get("kinds"))
        chk(run, "p2_refunds_empty", [], p2_exec.get("refunds"))
        chk(run, "p2_public_result_once", 1,
            len(p2_exec.get("public_result_sent_events") or []))
        p2_vote_id = str((p2_exec.get("vote_published") or {}).get(
            "vote_id") or "")
        p2_order_before_reverse = p2_exec.get("order")
        p2_ledger_before_reverse = p2_exec.get("ledger_entries")
        p2_ledger_money_before = {
            k: (p2_ledger_before_reverse or {}).get(k)
            for k in ("entries", "sum_xtr", "kinds", "amounts")}

        # ── 2. natural P3 media_allow with generic whole-media L1 marker ─
        p3_req = await h.send_natural(sem, run, case_id="p3_media_allow",
                                      actor=buyer, text=P3_PHRASE)
        p3_prev = h.preview_snapshot(sem, buyer)
        p3_card = h.find_card(sem, p3_prev.get("preview_message_id"))
        p3_card_text = str((p3_card or {}).get("text") or "")
        p3_l1 = h.parse_l1_for_case(llm, "p3_media_allow")
        p3_intents = h.parse_intent_calls_for_case(llm, "p3_media_allow")
        p3_params = (p3_l1.get("service_params")
                     if isinstance(p3_l1, dict) else {}) or {}
        l1_filter = str(p3_params.get("match_media") or "")
        report["cases"]["p3_preview"] = {
            "request": p3_req, "phrase": P3_PHRASE,
            "snapshot": p3_prev, "card_text": p3_card_text,
            "card_buttons": h._buttons(p3_card),
            "confirm": h.confirm_button(sem, buyer),
            "l1_plan": p3_l1, "l1_match_media": l1_filter,
            "l1_whole_media_marker": _whole_media_marker(l1_filter),
            "l1_whole_media_scope": _l1_whole_media_scope(l1_filter),
            "intent_calls": p3_intents,
        }
        chk(run, "p3_preview_state", "preview", p3_prev.get("state"))
        chk(run, "p3_capability", "media_allow",
            p3_prev.get("capability"))
        chk(run, "p3_target", target, p3_prev.get("target_user_id"))
        chk(run, "p3_duration_absent", None,
            p3_prev.get("duration_seconds"))
        chk(run, "p3_price", 75, p3_prev.get("price_xtr"))
        chk(run, "p3_free", False, p3_prev.get("free"))
        chk(run, "p3_owner_privilege", False,
            p3_prev.get("owner_privilege"))
        chk(run, "p3_no_admin_bypass", True,
            "admin_bypass" not in [str(x).lower() for x in
                                   (p3_prev.get("authorization") or [])])
        chk(run, "p3_l1_json", True,
            isinstance(p3_l1, dict) and bool(p3_l1)
            and "_parse_error" not in p3_l1)
        chk(run, "p3_l1_whole_media_scope", True,
            _l1_whole_media_scope(l1_filter),
            ok=_l1_whole_media_scope(l1_filter))
        report["cases"]["p3_preview"]["l1_filter_class"] = (
            "whole_marker" if _whole_media_marker(l1_filter)
            else ("empty_default_whole" if not l1_filter else "narrow_or_other"))
        chk(run, "p3_filter_absorbed_in_intent", "", p3_prev.get(
            "match_media"))
        p3_card_lower = p3_card_text.lower()
        chk(run, "p3_card_target_media", True,
            any(tok in p3_card_lower for tok in target_tokens)
            and any(tok in p3_card_lower for tok in
                    ("медиа", "фото", "видео", "запрет")))
        chk(run, "p3_card_price_conditions", True,
            "75" in p3_card_text and "возврат" in p3_card_lower)
        chk(run, "p3_conditions_visible", True,
            bool(str(p3_prev.get("conditions") or "").strip()))
        p3_confirm = h.confirm_button(sem, buyer)
        chk(run, "p3_confirm_button_label", True,
            bool(p3_confirm) and "оплат" in p3_confirm[2].lower()
            and "75" in p3_confirm[2])
        chk(run, "p3_preview_internal_tokens", [],
            h.internal_token_hits(p3_card_text))

        p3_exec = await h.confirm_pay_and_vote(
            sem, run, case_id="p3_media_allow_exec", buyer=buyer,
            preview=p3_prev, target_user_id=target, yes_voters=voters,
            charge_id="moderation-media-p3-348-allow")
        report["cases"]["p3_executed"] = p3_exec
        chk(run, "p3_exec_no_error", "", p3_exec.get("error", ""))
        p3_order_id = str(p3_exec.get("order_id") or "")
        chk(run, "p3_separate_order", True,
            bool(p3_order_id) and p3_order_id != p2_order_id)
        p3_payment = p3_exec.get("payment") or {}
        chk(run, "p3_invoice_amount", 75,
            int(p3_payment.get("amount_xtr") or 0))
        chk(run, "p3_precheckout_ok", True,
            bool(p3_payment.get("pre_checkout_ok")))
        chk(run, "p3_payment_paid", True, bool(p3_payment.get("paid")))
        chk(run, "p3_invoice_order_match", p3_order_id,
            (p3_payment.get("decode") or {}).get("order_id"))
        chk(run, "p3_payment_reply", True,
            any("оплата получена" in str(m.get("text") or "").lower()
                for m in (p3_payment.get("payment_reply_messages") or [])))
        p3_vr = p3_exec.get("vote_result") or {}
        chk(run, "p3_vote_executed", "executed",
            p3_exec.get("vote_final_state"))
        chk(run, "p3_vote_approved", True, p3_vr.get("approved"))
        chk(run, "p3_vote_yes", 3, p3_vr.get("yes"))
        chk(run, "p3_vote_no", 0, p3_vr.get("no"))
        chk(run, "p3_effect_capability", "media_allow",
            p3_vr.get("effect_capability"))
        chk(run, "p3_effect_applied", "applied",
            p3_vr.get("effect_state"))
        p3_state = p3_exec.get("target_state") or {}
        chk(run, "p3_target_status", "member", p3_state.get("status"))
        chk(run, "p3_target_member", True, p3_state.get("is_member"))
        chk(run, "p3_target_until_zero", 0,
            int(p3_state.get("until_date") or 0))
        for name, expected in h.MEDIA_ALLOWED_PERMISSIONS.items():
            chk(run, f"p3_perm_{name}", bool(expected),
                bool((p3_state.get("permissions") or {}).get(name)))
        p3_order = p3_exec.get("order") or {}
        chk(run, "p3_order_delivered", "delivered",
            p3_order.get("status"))
        chk(run, "p3_order_stars_paid", "stars_paid",
            p3_order.get("financial_state"))
        chk(run, "p3_order_price", 75,
            p3_order.get("quote_actual_price_xtr"))
        p3_ledger = p3_exec.get("ledger_entries") or {}
        chk(run, "p3_ledger_entries", 1, p3_ledger.get("entries"))
        chk(run, "p3_ledger_sum", 75, p3_ledger.get("sum_xtr"))
        chk(run, "p3_ledger_kind", ["payment_credit"],
            p3_ledger.get("kinds"))
        chk(run, "p3_refunds_empty", [], p3_exec.get("refunds"))
        p3_vote_id = str((p3_exec.get("vote_published") or {}).get(
            "vote_id") or "")
        chk(run, "p3_public_result_once", 1,
            len(p3_exec.get("public_result_sent_events") or []))
        p3_result_card = p3_exec.get("public_result_message") or {}
        p3_result_text = str(p3_result_card.get("text") or "")
        chk(run, "p3_result_nonempty", True, bool(p3_result_text.strip()))
        chk(run, "p3_result_internal_tokens", [],
            h.internal_token_hits(p3_result_text))
        # P2 order/ledger must remain untouched by the reverse action.
        p2_after_reverse = h.order_snapshot(
            sem.stack.shop_store.get(p2_order_id))
        p2_ledger_after_reverse = h.ledger_snapshot(sem.stack, p2_order_id)
        p2_ledger_money_after = {
            k: p2_ledger_after_reverse.get(k)
            for k in ("entries", "sum_xtr", "kinds", "amounts")}
        chk(run, "p2_order_untouched_by_reverse", p2_order_before_reverse,
            p2_after_reverse)
        chk(run, "p2_ledger_untouched_by_reverse", p2_ledger_money_before,
            p2_ledger_money_after)
        all_orders = h.all_buyer_orders(sem.stack, buyer)
        report["cases"]["after_p3"] = {
            "orders": all_orders,
            "p3_result_text": p3_result_text,
            "target": p3_state,
            "refunds": h.refunds_snapshot(sem.stack),
            "balance_xtr": int(sem.stack.shop_store.balance_xtr()),
        }
        chk(run, "two_buyer_orders", 2, len(all_orders))

        # ── 3. restart / durability / no duplicate ───────────────────────
        def public_counts(stack):
            out = {}
            for vid in (p2_vote_id, p3_vote_id):
                if not vid:
                    continue
                out[vid] = len([e for e in stack.vote_store.events(vid)
                                if e.get("action") == "public_result_sent"])
            return out
        def restrict_count(stack):
            return len([e for e in stack.session.restricted
                        if int(e.get("user_id") or 0) == target])
        before_restart = {
            "path": sem.stack.path,
            "orders": h.all_buyer_orders(sem.stack, buyer),
            "order_p2": h.order_snapshot(sem.stack.shop_store.get(p2_order_id)),
            "order_p3": h.order_snapshot(sem.stack.shop_store.get(p3_order_id)),
            "ledger_p2": h.ledger_snapshot(sem.stack, p2_order_id),
            "ledger_p3": h.ledger_snapshot(sem.stack, p3_order_id),
            "target": h.target_state(sem.stack, target),
            "restrict_calls": restrict_count(sem.stack),
            "public_counts": public_counts(sem.stack),
            "messages": len(sem.stack.session.messages),
            "rich_messages": len(sem.stack.session.rich_messages),
            "refunds": h.refunds_snapshot(sem.stack),
        }
        sem = await h.rebuild_after_restart(
            sem, llm=llm, participants=people, catalog=catalog)
        sem.stack.run_log = run
        run.attach_session(sem.stack.session)
        for _ in range(3):
            await sem.stack.run_shop_worker()
            await sem.stack.run_vote_worker()
        after_restart = {
            "path": sem.stack.path,
            "orders": h.all_buyer_orders(sem.stack, buyer),
            "order_p2": h.order_snapshot(sem.stack.shop_store.get(p2_order_id)),
            "order_p3": h.order_snapshot(sem.stack.shop_store.get(p3_order_id)),
            "ledger_p2": h.ledger_snapshot(sem.stack, p2_order_id),
            "ledger_p3": h.ledger_snapshot(sem.stack, p3_order_id),
            "target": h.target_state(sem.stack, target),
            "restrict_calls": restrict_count(sem.stack),
            "public_counts": public_counts(sem.stack),
            "messages": len(sem.stack.session.messages),
            "rich_messages": len(sem.stack.session.rich_messages),
            "refunds": h.refunds_snapshot(sem.stack),
        }
        report["restart"] = {"before": before_restart,
                             "after": after_restart,
                             "path_same": before_restart["path"]
                             == after_restart["path"]}
        chk(run, "restart_path_same", True,
            before_restart["path"] == after_restart["path"])
        chk(run, "restart_orders_kept", before_restart["orders"],
            after_restart["orders"])
        chk(run, "restart_order_p2_kept", before_restart["order_p2"],
            after_restart["order_p2"])
        chk(run, "restart_order_p3_kept", before_restart["order_p3"],
            after_restart["order_p3"])
        chk(run, "restart_ledger_p2_kept", before_restart["ledger_p2"],
            after_restart["ledger_p2"])
        chk(run, "restart_ledger_p3_kept", before_restart["ledger_p3"],
            after_restart["ledger_p3"])
        chk(run, "restart_target_state_kept", before_restart["target"],
            after_restart["target"])
        chk(run, "restart_target_media_allowed", True,
            (after_restart["target"].get("permissions") or {}).get(
                "can_send_photos") is True
            and (after_restart["target"].get("permissions") or {}).get(
                "can_send_videos") is True)
        chk(run, "restart_restrict_calls_no_duplicate",
            before_restart["restrict_calls"],
            after_restart["restrict_calls"])
        chk(run, "restart_public_results_no_duplicate",
            before_restart["public_counts"],
            after_restart["public_counts"])
        chk(run, "restart_no_extra_messages", True,
            before_restart["messages"] == after_restart["messages"]
            and before_restart["rich_messages"]
            == after_restart["rich_messages"])
        chk(run, "restart_refunds_unchanged",
            before_restart["refunds"], after_restart["refunds"])

        # ── 4. truthful state answer after restart ───────────────────────
        q_allow = await h.ask_question(
            sem, run, case_id="p3_state_answer_after_restart",
            actor=buyer,
            text=f"Бот, {target_name} снова может присылать медиа?")
        q_allow_text = " ".join(str(m.get("text") or "")
                                for m in q_allow.get("replies", []))
        q_allow_ok, q_allow_reason = _truthful_allow_answer(
            q_allow_text, target_tokens)
        report["cases"]["state_answer_after_restart"] = {
            "reply": q_allow, "text": q_allow_text, "ok": q_allow_ok,
            "reason": q_allow_reason,
        }
        chk(run, "p3_state_answer_nonempty", True,
            bool(q_allow_text.strip()))
        chk(run, "p3_state_answer_truthful", True, q_allow_ok,
            ok=q_allow_ok)

        # ── 5. reverse without an active shop restriction is refused ─────
        orders_before_neg = len(h.all_buyer_orders(sem.stack, buyer))
        invoices_before_neg = len(sem.stack.session.invoices)
        again = await h.send_natural(
            sem, run, case_id="p3_negative_no_origin",
            actor=buyer, text=P3_PHRASE)
        snap_again = h.preview_snapshot(sem, buyer)
        again_card = h.find_card(sem, snap_again.get("preview_message_id"))
        again_text = " ".join(
            str(m.get("text") or "") for m in again.get("replies", []))
        cleanup = await h.cleanup_open_draft(sem, buyer, run=run)
        report["cases"]["negative_no_origin"] = {
            "request": again, "snapshot": snap_again,
            "card_text": (again_card or {}).get("text"),
            "replies_text": again_text, "cleanup": cleanup,
            "orders_delta": len(h.all_buyer_orders(sem.stack, buyer))
            - orders_before_neg,
            "invoices_delta": len(sem.stack.session.invoices)
            - invoices_before_neg,
        }
        chk(run, "p3_negative_no_origin_no_order", 0,
            len(h.all_buyer_orders(sem.stack, buyer)) - orders_before_neg)
        chk(run, "p3_negative_no_origin_no_invoice", 0,
            len(sem.stack.session.invoices) - invoices_before_neg)
        chk(run, "p3_negative_no_origin_not_preview", True,
            snap_again.get("state") != "preview"
            or snap_again.get("target_user_id") in (None, 0))
        chk(run, "p3_negative_no_origin_truthful", True,
            bool(str(snap_again.get("question") or "").strip()
                 or again_text.strip()))
        chk(run, "p3_negative_target_unchanged", True,
            h.target_state(sem.stack, target).get("status") == "member"
            and all((h.target_state(sem.stack, target).get("permissions")
                     or {}).get(name) is True
                    for name in h.MEDIA_PERMISSIONS))
        chk(run, "p3_negative_still_two_orders", 2,
            len(h.all_buyer_orders(sem.stack, buyer)))
        chk(run, "p3_final_refunds_empty", [],
            h.refunds_snapshot(sem.stack))

        failed = [c["name"] for c in run.checks if not c["ok"]]
        report["llm_call_count"] = len(llm.calls)
        report["llm_errors"] = h.llm_errors(llm)
        if llm and h.llm_errors(llm) and not run.checks:
            verdict = "UNVERIFIED"
        elif llm and h.llm_errors(llm) and failed:
            report["findings"].append({
                "id": "external_llm_call_error",
                "ok": False,
                "errors": h.llm_errors(llm),
                "impact": "failed checks may reflect provider unavailability; "
                          "not claimed as semantic PASS",
            })
            verdict = "UNVERIFIED" if not any(
                c["ok"] for c in run.checks) else (
                "FAIL" if failed else "PASS")
        else:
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
            "ledger_p2": h.ledger_snapshot(sem.stack, p2_order_id),
            "ledger_p3": h.ledger_snapshot(sem.stack, p3_order_id),
            "target": h.target_state(sem.stack, target),
            "refunds": h.refunds_snapshot(sem.stack),
            "llm_errors": h.llm_errors(llm),
        }
        run.finish("PASS" if verdict == "PASS" else "FAIL",
                   virtual_state=sem.stack.session.export_state(),
                   notes="verdict=" + verdict)
    except Exception as exc:  # noqa: BLE001
        fatal = f"{exc.__class__.__name__}: {exc}"
        traceback.print_exc()
        report["error"] = fatal
        report["verdict"] = "UNVERIFIED" if (
            llm is not None and h.llm_errors(llm)
            and not (run and run.checks)) else "FAIL"
        if run is not None:
            report.setdefault("checks", [dict(c) for c in run.checks])
            report.setdefault("checks_total", len(run.checks))
            report.setdefault("checks_passed", len(
                [c for c in run.checks if c["ok"]]))
            report.setdefault("checks_failed", len(
                [c for c in run.checks if not c["ok"]]))
            try:
                run.finish("FAIL", virtual_state=(
                    sem.stack.session.export_state() if sem else None),
                    notes="exception: " + fatal)
            except Exception:  # noqa: BLE001
                pass
    finally:
        if llm is not None:
            report["llm_call_count"] = len(llm.calls)
            report["llm_errors"] = h.llm_errors(llm)
            report["cases"]["llm_calls"] = llm.calls
            if args.llm_out:
                Path(args.llm_out).expanduser().resolve().write_text(
                    json.dumps(llm.calls, ensure_ascii=False, indent=2,
                               sort_keys=True, default=str) + "\n",
                    encoding="utf-8")
        if sem is not None:
            try:
                await sem.close()
            except Exception:  # noqa: BLE001
                pass
        if llm is not None:
            try:
                await llm.close()
            except Exception:  # noqa: BLE001
                pass
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:  # noqa: BLE001
                pass
        import datetime
        report["finished_at"] = datetime.datetime.now(
            datetime.timezone.utc).isoformat()
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2,
                                  sort_keys=True, default=str) + "\n",
                       encoding="utf-8")
    print(json.dumps({
        "verdict": report.get("verdict"),
        "error": report.get("error", ""),
        "checks_total": report.get("checks_total"),
        "checks_passed": report.get("checks_passed"),
        "checks_failed": report.get("checks_failed"),
        "llm_calls": report.get("llm_call_count", 0),
        "failed_checks": report.get("failed_checks", []),
    }, ensure_ascii=False))
    return 0 if report.get("verdict") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
