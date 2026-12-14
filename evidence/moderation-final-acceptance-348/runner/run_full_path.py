#!/usr/bin/env python3
"""Scenario A: full moderation path on exact 1fa (2.58.348), ordinary buyer.

Natural Telegram message -> real Dispatcher/Direct L1 -> real moderation
intake/panel preview -> current sp:ic -> virtual PreCheckoutQuery +
successful_payment (75 XTR) -> real poll 3/0 -> real mute effect ->
order/ledger/refund -> result notification + truthful state answers ->
restart -> stale fingerprint / foreign callback / no-target / negatives.

No product or test file is modified.  Telegram/Stars are virtual; the model is
the real configured product LLM.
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

# Make sure the runner directory is importable when launched directly.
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


PHRASE = "Бот, замуть Диего на час"


def chk(run: Any, name: str, expected: Any, actual: Any,
        *, ok: bool | None = None) -> bool:
    return run.check(name, expected=expected, actual=actual,
                     ok=ok) if ok is not None else run.check(
        name, expected=expected, actual=actual)


def _truthful_mute_answer(text: str, *, require_target: bool,
                          target_tokens: tuple[str, ...]
                          ) -> tuple[bool, str]:
    t = str(text or "").lower()
    mentions = any(token.lower() in t for token in target_tokens)
    restricted = any(token in t for token in (
        "мут", "запрещ", "огранич", "сидит", "не может", "не пишет",
        "писать", "отправлять", "до "))
    false_free = bool(
        "на свободе" in t
        or "не ограничен" in t
        or "не в муте" in t
        or "мут снят" in t
        or re.search(r"(?<!не )может (писать|отправлять)", t))
    ok = bool(t.strip()) and restricted and not false_free and (
        mentions if require_target else True)
    return ok, (f"mentions={mentions} restricted={restricted} "
                f"false_free={false_free} require_target={require_target}")


def current_card_button(sem: h.SemanticStack, buyer: int, prefix: str,
                        predicate=None):
    message_id = sem.preview_message_id(buyer)
    card = h.find_card(sem, message_id)
    for button in h._buttons(card):
        data = button["data"]
        if data.startswith(prefix + ":") and (
                predicate is None or predicate(data)):
            return int(message_id), data, button["text"]
    return None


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
        "scenario": "moderation_full_path",
        "product": {
            "candidate": h.EXPECTED_CANDIDATE,
            "product_code": h.EXPECTED_PRODUCT_CODE,
            "product_tree": h.EXPECTED_PRODUCT_TREE,
            "app_version": h.EXPECTED_APP_VERSION,
        },
        "cases": {},
        "findings": [],
        "verdict": "FAIL",
        "error": "",
    }
    llm = None
    sem = None
    run = None
    cache = None
    verdict = "FAIL"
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
        target2 = int(meta["target2"])
        target_name = str(meta.get("target_name") or "Диего")
        target_tokens = tuple(dict.fromkeys((
            target_name.lower(), f"u{target}", f"@{target}")))
        sem = await h.build_stand(
            work / "stand-db", llm=llm, participants=people,
            catalog=catalog, seed=args.seed)
        run = start_run(
            scenario="moderation-full-path-1fa",
            seed=args.seed,
            config={
                "mode": "semantic",
                "model": report["model"],
                "phrase": PHRASE,
                "buyer": buyer,
                "buyer_is_settings_owner": meta["buyer_is_settings_owner"],
                "target": target,
                "price_xtr": 75,
                "participants": [p.__dict__ for p in people],
                "catalog": catalog_values,
            },
            expected=(
                "ordinary non-owner natural mute request -> real L1/intake/"
                "panel preview 75 XTR -> current sp:ic -> PreCheckoutQuery + "
                "successful_payment -> poll 3/0 -> real mute effect -> "
                "order/ledger/refund -> result/state answers -> restart -> "
                "stale/foreign/no-target negatives"),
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

        # ── 1. natural request -> preview card ───────────────────────────
        req = await h.send_natural(sem, run, case_id="full_path_request",
                                   actor=buyer, text=PHRASE)
        preview = h.preview_snapshot(sem, buyer)
        card = h.find_card(sem, preview.get("preview_message_id"))
        card_text = str((card or {}).get("text") or "")
        buttons = h._buttons(card)
        confirm = h.confirm_button(sem, buyer)
        cancel = h.cancel_button(sem, buyer)
        l1 = h.parse_l1_for_case(llm, "full_path_request")
        intent_calls = h.parse_intent_calls_for_case(llm, "full_path_request")
        report["cases"]["preview"] = {
            "request": req,
            "phrase": PHRASE,
            "snapshot": preview,
            "card_text": card_text,
            "card_buttons": buttons,
            "confirm": confirm,
            "cancel": cancel,
            "l1_plan": l1,
            "intent_calls": intent_calls,
        }
        chk(run, "full_path_preview_state", "preview", preview.get("state"))
        chk(run, "full_path_capability", "mute", preview.get("capability"))
        chk(run, "full_path_target", target, preview.get("target_user_id"))
        chk(run, "full_path_duration", 3600,
            preview.get("duration_seconds"))
        chk(run, "full_path_price", 75, preview.get("price_xtr"))
        chk(run, "full_path_free", False, preview.get("free"))
        chk(run, "full_path_owner_privilege", False,
            preview.get("owner_privilege"))
        authorization = preview.get("authorization") or []
        chk(run, "full_path_no_admin_bypass", True,
            "admin_bypass" not in [str(x).lower() for x in authorization])
        chk(run, "full_path_non_owner_buyer", True,
            meta["buyer_is_settings_owner"] is False
            and meta["buyer_is_stand_chat_owner"] is False)
        chk(run, "full_path_l1_real_json", True,
            isinstance(l1, dict) and bool(l1) and "_parse_error" not in l1)
        card_lower = card_text.lower()
        chk(run, "full_path_card_target_action", True,
            any(tok in card_lower for tok in target_tokens)
            and any(tok in card_lower for tok in ("мут", "заглуш", "запрет")))
        chk(run, "full_path_card_duration", True,
            ("час" in card_lower or "1 ч" in card_lower))
        chk(run, "full_path_card_price_conditions", True,
            "75" in card_text and "возврат" in card_lower)
        chk(run, "full_path_conditions_visible", True,
            bool(str(preview.get("conditions") or "").strip()))
        chk(run, "full_path_confirmed_button_label", True,
            bool(confirm) and "оплат" in confirm[2].lower()
            and "75" in confirm[2])
        chk(run, "full_path_internal_tokens_preview", [],
            h.internal_token_hits(card_text + " " + " ".join(
                b["text"] for b in buttons)))
        chk(run, "full_path_preview_message_id", True,
            bool(preview.get("preview_message_id")))

        # ── 2. foreign callback on the main card (negative) ──────────────
        orders_before_foreign = len(h.all_buyer_orders(sem.stack, buyer))
        invoices_before_foreign = len(sem.stack.session.invoices)
        if confirm is not None:
            foreign = await h.click_callback(
                sem, run, actor=voters[0], data=confirm[1],
                message_id=confirm[0])
        else:
            foreign = {"error": "no_confirm"}
        after_foreign = h.preview_snapshot(sem, buyer)
        report["cases"]["foreign_callback"] = {
            "clicked_by": voters[0], "result": foreign,
            "preview_after": after_foreign,
            "buyer_orders": h.all_buyer_orders(sem.stack, buyer),
            "foreign_orders": h.all_buyer_orders(sem.stack, voters[0]),
            "invoices_delta": len(sem.stack.session.invoices)
            - invoices_before_foreign,
        }
        chk(run, "foreign_callback_buyer_no_order", orders_before_foreign,
            len(h.all_buyer_orders(sem.stack, buyer)))
        chk(run, "foreign_callback_foreign_no_order", 0,
            len(h.all_buyer_orders(sem.stack, voters[0])))
        chk(run, "foreign_callback_no_invoice", invoices_before_foreign,
            len(sem.stack.session.invoices))
        chk(run, "foreign_callback_preview_intact", "preview",
            after_foreign.get("state"))
        chk(run, "foreign_callback_target_intact", target,
            after_foreign.get("target_user_id"))
        foreign_answers = " ".join(
            str(a.get("text") or "") for a in
            (foreign.get("callback_answers") or []))
        chk(run, "foreign_callback_alert", True,
            bool(foreign_answers.strip())
            and any(word in foreign_answers.lower() for word in
                    ("другого", "другому", "чужим", "автор")))
        report["cases"]["foreign_callback"]["alert_text"] = foreign_answers

        # ── 3. current button -> invoice -> payment -> vote -> effect ────
        executed = await h.confirm_pay_and_vote(
            sem, run, case_id="full_path_mute", buyer=buyer,
            preview=preview, target_user_id=target, yes_voters=voters,
            charge_id="moderation-full-path-348-mute")
        report["cases"]["executed"] = executed
        chk(run, "full_path_confirm_no_error", "", executed.get("error", ""))
        chk(run, "full_path_confirmed_state", "purchased",
            (executed.get("after_confirm") or {}).get("state"))
        chk(run, "full_path_order_created", 1,
            len(executed.get("orders_after_confirm") or []))
        order_id = str(executed.get("order_id") or "")
        chk(run, "full_path_order_id_present", True, bool(order_id))
        payment = executed.get("payment") or {}
        chk(run, "full_path_invoice_amount", 75,
            int(payment.get("amount_xtr") or 0))
        chk(run, "full_path_invoice_order_match", order_id,
            (payment.get("decode") or {}).get("order_id"))
        chk(run, "full_path_precheckout_ok", True,
            bool(payment.get("pre_checkout_ok")))
        chk(run, "full_path_payment_paid", True,
            bool(payment.get("paid")))
        chk(run, "full_path_payment_reply", True,
            any("оплата получена" in str(m.get("text") or "").lower()
                for m in (payment.get("payment_reply_messages") or [])))
        vote_pub = executed.get("vote_published") or {}
        question = str(vote_pub.get("question") or "")
        report["cases"]["vote_question"] = question
        chk(run, "full_path_vote_published", True, bool(vote_pub))
        chk(run, "full_path_vote_question_target_action", True,
            any(tok in question.lower() for tok in target_tokens)
            and any(tok in question.lower() for tok in
                    ("мут", "заглуш", "запрет"))
            and ("час" in question.lower() or "1 ч" in question.lower()))
        chk(run, "full_path_vote_executed", "executed",
            executed.get("vote_final_state"))
        vote_result = executed.get("vote_result") or {}
        chk(run, "full_path_vote_approved", True,
            vote_result.get("approved"))
        chk(run, "full_path_vote_yes", 3, vote_result.get("yes"))
        chk(run, "full_path_vote_no", 0, vote_result.get("no"))
        chk(run, "full_path_effect_capability", "mute",
            vote_result.get("effect_capability"))
        chk(run, "full_path_effect_applied", "applied",
            vote_result.get("effect_state"))
        state = executed.get("target_state") or {}
        chk(run, "full_path_target_status", "restricted",
            state.get("status"))
        chk(run, "full_path_target_member", True,
            state.get("is_member"))
        chk(run, "full_path_target_until_duration", 3600,
            executed.get("until_minus_effect_clock"))
        live_perms = state.get("permissions") or {}
        for name, expected in h.MUTE_PERMISSIONS.items():
            chk(run, f"full_path_perm_{name}", bool(expected),
                bool(live_perms.get(name)))
        order = executed.get("order") or {}
        chk(run, "full_path_order_delivered", "delivered",
            order.get("status"))
        chk(run, "full_path_order_stars_paid", "stars_paid",
            order.get("financial_state"))
        chk(run, "full_path_order_duration", 3600,
            order.get("quote_duration_seconds"))
        chk(run, "full_path_order_price", 75,
            order.get("quote_actual_price_xtr"))
        chk(run, "full_path_order_no_admin_bypass", True,
            "admin_bypass" not in str(
                order.get("authorization_source") or "").lower())
        ledger = executed.get("ledger_entries") or {}
        chk(run, "full_path_ledger_entries", 1, ledger.get("entries"))
        chk(run, "full_path_ledger_sum", 75, ledger.get("sum_xtr"))
        chk(run, "full_path_ledger_kind", ["payment_credit"],
            ledger.get("kinds"))
        chk(run, "full_path_refunds_empty", [], executed.get("refunds"))
        chk(run, "full_path_public_result_once", 1,
            len(executed.get("public_result_sent_events") or []))
        result_card = executed.get("public_result_message") or {}
        result_text = str(result_card.get("text") or "")
        chk(run, "full_path_result_message_nonempty", True,
            bool(result_text.strip()))
        chk(run, "full_path_result_mentions_target", True,
            any(tok in result_text.lower() for tok in target_tokens))
        chk(run, "full_path_result_internal_tokens", [],
            h.internal_token_hits(result_text))
        chk(run, "full_path_restrict_call_once", 1,
            len(executed.get("restricted_calls") or []))

        # ── 4. truthful state answers before restart ─────────────────────
        q1 = await h.ask_question(
            sem, run, case_id="state_answer_what", actor=buyer,
            text=f"Бот, что с {target_name}?")
        q1_text = " ".join(str(m.get("text") or "")
                           for m in q1.get("replies", []))
        q1_ok, q1_reason = _truthful_mute_answer(
            q1_text, require_target=False, target_tokens=target_tokens)
        q2 = await h.ask_question(sem, run, case_id="state_answer_who_muted",
                                  actor=buyer,
                                  text="Бот, кто сейчас в муте?")
        q2_text = " ".join(str(m.get("text") or "")
                           for m in q2.get("replies", []))
        q2_ok, q2_reason = _truthful_mute_answer(
            q2_text, require_target=True, target_tokens=target_tokens)
        report["cases"]["state_answers"] = {
            "what": {"reply": q1, "text": q1_text, "ok": q1_ok,
                     "reason": q1_reason},
            "who": {"reply": q2, "text": q2_text, "ok": q2_ok,
                    "reason": q2_reason},
        }
        chk(run, "state_answer_what_nonempty", True, bool(q1_text.strip()))
        chk(run, "state_answer_what_truthful", True, q1_ok,
            ok=q1_ok)
        chk(run, "state_answer_who_nonempty", True, bool(q2_text.strip()))
        chk(run, "state_answer_who_truthful", True, q2_ok, ok=q2_ok)

        # ── 5. restart / durability / no duplicate ───────────────────────
        vote_ids = [str((executed.get("vote_published") or {}).get("vote_id")
                        or "")]
        def public_counts(stack):
            return {
                vid: len([e for e in stack.vote_store.events(vid)
                          if e.get("action") == "public_result_sent"])
                for vid in vote_ids if vid
            }
        def restriction_count(stack):
            return len([e for e in stack.session.restricted
                        if int(e.get("user_id") or 0) == target])
        before_restart = {
            "path": sem.stack.path,
            "orders": h.all_buyer_orders(sem.stack, buyer),
            "order": h.order_snapshot(sem.stack.shop_store.get(order_id)),
            "ledger": h.ledger_snapshot(sem.stack, order_id),
            "target": h.target_state(sem.stack, target),
            "restrict_calls": restriction_count(sem.stack),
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
            "order": h.order_snapshot(sem.stack.shop_store.get(order_id)),
            "ledger": h.ledger_snapshot(sem.stack, order_id),
            "target": h.target_state(sem.stack, target),
            "restrict_calls": restriction_count(sem.stack),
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
        chk(run, "restart_order_snapshot_kept", before_restart["order"],
            after_restart["order"])
        chk(run, "restart_ledger_kept", before_restart["ledger"],
            after_restart["ledger"])
        chk(run, "restart_target_state_kept", before_restart["target"],
            after_restart["target"])
        chk(run, "restart_target_still_restricted", "restricted",
            after_restart["target"].get("status"))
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

        q_after = await h.ask_question(
            sem, run, case_id="state_answer_after_restart",
            actor=buyer, text=f"Бот, что с {target_name}?")
        q_after_text = " ".join(str(m.get("text") or "")
                                for m in q_after.get("replies", []))
        q_after_ok, q_after_reason = _truthful_mute_answer(
            q_after_text, require_target=False, target_tokens=target_tokens)
        report["cases"]["state_answer_after_restart"] = {
            "reply": q_after, "text": q_after_text, "ok": q_after_ok,
            "reason": q_after_reason,
        }
        chk(run, "state_answer_after_restart_nonempty", True,
            bool(q_after_text.strip()))
        chk(run, "state_answer_after_restart_truthful", True,
            q_after_ok, ok=q_after_ok)

        # ── 6. stale fingerprint / foreign callback / cancel (target2) ───
        orders_before_neg = len(h.all_buyer_orders(sem.stack, buyer))
        invoices_before_neg = len(sem.stack.session.invoices)
        neg_phrase = "Бот, замуть @u6004 на час"
        req2 = await h.send_natural(sem, run,
                                    case_id="negative_stale_initial",
                                    actor=buyer, text=neg_phrase)
        old_preview = h.preview_snapshot(sem, buyer)
        old_card = h.find_card(sem, old_preview.get("preview_message_id"))
        old_card_text = str((old_card or {}).get("text") or "")
        old_confirm = h.confirm_button(sem, buyer)
        report["cases"]["stale_fingerprint"] = {
            "phrase": neg_phrase,
            "request": req2,
            "initial_preview": old_preview,
            "initial_card_text": old_card_text,
            "initial_buttons": h._buttons(old_card),
            "initial_confirm": old_confirm,
        }
        chk(run, "stale_initial_preview", "preview",
            old_preview.get("state"))
        chk(run, "stale_initial_target", target2,
            old_preview.get("target_user_id"))
        chk(run, "stale_initial_duration", 3600,
            old_preview.get("duration_seconds"))
        changed_ok = False
        if old_preview.get("preview_message_id") and old_confirm:
            # Change the term through the real current panel edit buttons
            # (sp:ie -> sp:if:duration -> sp:ifd:<token>:7200).  This is a
            # deterministic UI path that must produce a new preview
            # fingerprint while keeping the old confirm callback stale.
            edit_btn = current_card_button(sem, buyer, "sp:ie")
            edit_click = None
            fields_card_text = ""
            duration_field_btn = None
            duration_field_click = None
            duration_options_text = ""
            duration_btn = None
            duration_click = None
            if edit_btn is not None:
                edit_click = await h.click_callback(
                    sem, run, actor=buyer, data=edit_btn[1],
                    message_id=int(edit_btn[0]))
                fields_card = h.find_card(
                    sem, sem.preview_message_id(buyer))
                fields_card_text = str((fields_card or {}).get("text") or "")
                duration_field_btn = current_card_button(
                    sem, buyer, "sp:if",
                    lambda d: d.split(":")[-1] == "duration")
            if duration_field_btn is not None:
                duration_field_click = await h.click_callback(
                    sem, run, actor=buyer, data=duration_field_btn[1],
                    message_id=int(duration_field_btn[0]))
                options_card = h.find_card(
                    sem, sem.preview_message_id(buyer))
                duration_options_text = str((options_card or {}).get("text")
                                            or "")
                duration_btn = current_card_button(
                    sem, buyer, "sp:ifd",
                    lambda d: (len(d.split(":")) >= 4
                               and d.split(":")[3] == "7200"))
            if duration_btn is not None:
                duration_click = await h.click_callback(
                    sem, run, actor=buyer, data=duration_btn[1],
                    message_id=int(duration_btn[0]))
            new_preview = h.preview_snapshot(sem, buyer)
            new_card = h.find_card(sem, new_preview.get(
                "preview_message_id"))
            new_card_text = str((new_card or {}).get("text") or "")
            new_confirm = h.confirm_button(sem, buyer)
            report["cases"]["stale_fingerprint"].update({
                "edit_button": edit_btn,
                "edit_click": edit_click,
                "fields_card_text": fields_card_text,
                "duration_field_button": duration_field_btn,
                "duration_field_click": duration_field_click,
                "duration_options_text": duration_options_text,
                "duration_button": duration_btn,
                "duration_click": duration_click,
                "changed_preview": new_preview,
                "changed_card_text": new_card_text,
                "changed_buttons": h._buttons(new_card),
                "changed_confirm": new_confirm,
            })
            chk(run, "stale_edit_button_present", True,
                edit_btn is not None)
            chk(run, "stale_duration_button_present", True,
                duration_btn is not None)
            chk(run, "stale_change_preview", "preview",
                new_preview.get("state"))
            chk(run, "stale_change_duration", 7200,
                new_preview.get("duration_seconds"))
            chk(run, "stale_change_target", target2,
                new_preview.get("target_user_id"))
            fingerprint_changed = (
                bool(new_preview.get("fingerprint"))
                and new_preview.get("fingerprint")
                != old_preview.get("fingerprint"))
            token_changed = (
                bool(new_preview.get("panel_token"))
                and new_preview.get("panel_token")
                != old_preview.get("panel_token"))
            chk(run, "stale_fingerprint_changed", True,
                fingerprint_changed or token_changed)
            changed_ok = bool(new_confirm and (
                fingerprint_changed or token_changed))
            if changed_ok:
                # Replay the old confirm callback.
                old_click = await h.click_callback(
                    sem, run, actor=buyer, data=old_confirm[1],
                    message_id=int(old_confirm[0]))
                after_old = h.preview_snapshot(sem, buyer)
                report["cases"]["stale_fingerprint"]["old_confirm_click"] = {
                    "result": old_click, "preview_after": after_old,
                    "orders": h.all_buyer_orders(sem.stack, buyer),
                    "invoices": len(sem.stack.session.invoices),
                }
                chk(run, "stale_old_confirm_no_order",
                    orders_before_neg,
                    len(h.all_buyer_orders(sem.stack, buyer)))
                chk(run, "stale_old_confirm_no_invoice",
                    invoices_before_neg,
                    len(sem.stack.session.invoices))
                chk(run, "stale_old_confirm_preview_new", 7200,
                    after_old.get("duration_seconds"))
                chk(run, "stale_old_confirm_target_intact", target2,
                    after_old.get("target_user_id"))
                # Foreign callback on the current (changed) preview.
                foreign_new = await h.click_callback(
                    sem, run, actor=voters[0], data=new_confirm[1],
                    message_id=int(new_confirm[0]))
                after_foreign_new = h.preview_snapshot(sem, buyer)
                report["cases"]["stale_fingerprint"][
                    "foreign_on_changed"] = {
                    "result": foreign_new,
                    "preview_after": after_foreign_new,
                    "buyer_orders": h.all_buyer_orders(sem.stack, buyer),
                    "foreign_orders": h.all_buyer_orders(
                        sem.stack, voters[0]),
                }
                chk(run, "foreign_changed_no_buyer_order",
                    orders_before_neg,
                    len(h.all_buyer_orders(sem.stack, buyer)))
                chk(run, "foreign_changed_no_foreign_order", 0,
                    len(h.all_buyer_orders(sem.stack, voters[0])))
                chk(run, "foreign_changed_preview_intact", "preview",
                    after_foreign_new.get("state"))
                chk(run, "foreign_changed_duration_intact", 7200,
                    after_foreign_new.get("duration_seconds"))
                # Cancel the changed preview via the real current button.
                cancel_btn = h.cancel_button(sem, buyer)
                changed_session_id = str(new_preview.get("session_id") or "")
                if cancel_btn:
                    cancel_res = await h.click_callback(
                        sem, run, actor=buyer, data=cancel_btn[1],
                        message_id=int(cancel_btn[0]))
                else:
                    cancel_res = {"error": "no_cancel_button"}
                session_after_cancel = (
                    sem.session_snapshot_by_id(buyer, changed_session_id)
                    if changed_session_id else sem.session(buyer))
                cancel_state = str(getattr(
                    session_after_cancel, "state", "") or "")
                report["cases"]["stale_fingerprint"]["cancel"] = {
                    "button": cancel_btn,
                    "result": cancel_res,
                    "session_state_after": cancel_state,
                    "orders": h.all_buyer_orders(sem.stack, buyer),
                }
                chk(run, "cancel_state", "cancelled", cancel_state)
                chk(run, "cancel_no_order", orders_before_neg,
                    len(h.all_buyer_orders(sem.stack, buyer)))
                chk(run, "cancel_target_untouched", "member",
                    h.target_state(sem.stack, target2).get("status"))
            else:
                report["findings"].append({
                    "id": "stale_change_not_observed",
                    "ok": False,
                    "actual": new_preview,
                    "impact": "duration edit did not produce a new "
                              "fingerprint; stale confirm control not run",
                })
        else:
            report["findings"].append({
                "id": "stale_initial_not_preview",
                "ok": False,
                "actual": old_preview,
                "impact": "could not create preview for stale control",
            })
        invoices_after_stale = len(sem.stack.session.invoices)
        orders_after_stale = len(h.all_buyer_orders(sem.stack, buyer))

        # ── 7. no-target / ambiguous / not-member negatives ──────────────
        async def negative_case(case_id: str, text: str,
                                *, expect_missing: str | None = None
                                ) -> dict[str, Any]:
            before_ord = len(h.all_buyer_orders(sem.stack, buyer))
            before_inv = len(sem.stack.session.invoices)
            res = await h.send_natural(sem, run, case_id=case_id,
                                       actor=buyer, text=text)
            snap = h.preview_snapshot(sem, buyer)
            card_mid = snap.get("preview_message_id")
            card_neg = h.find_card(sem, card_mid)
            replies_text = " ".join(
                str(m.get("text") or "") for m in res.get("replies", []))
            record = {
                "text": text,
                "response": res,
                "snapshot": snap,
                "card_text": (card_neg or {}).get("text"),
                "card_buttons": h._buttons(card_neg),
                "replies_text": replies_text,
                "orders_delta": len(h.all_buyer_orders(sem.stack, buyer))
                - before_ord,
                "invoices_delta": len(sem.stack.session.invoices) - before_inv,
            }
            # Cleanup any open draft so it cannot swallow the next turn.
            cleanup = await h.cleanup_open_draft(sem, buyer, run=run)
            record["cleanup"] = cleanup
            return record

        neg_no_target = await negative_case(
            "negative_no_target", "Бот, замуть на час")
        snap_nt = neg_no_target["snapshot"]
        report["cases"]["negative_no_target"] = neg_no_target
        chk(run, "no_target_no_order", 0, neg_no_target["orders_delta"])
        chk(run, "no_target_no_invoice", 0, neg_no_target["invoices_delta"])
        chk(run, "no_target_not_preview", True,
            snap_nt.get("state") != "preview"
            or snap_nt.get("target_user_id") in (None, 0))
        chk(run, "no_target_question_or_reply", True,
            bool(str(snap_nt.get("question") or "").strip()
                 or neg_no_target["replies_text"].strip()))
        chk(run, "no_target_no_effect", "member",
            h.target_state(sem.stack, target2).get("status"))

        neg_amb = await negative_case(
            "negative_ambiguous", "Бот, замуть Тони на час")
        snap_amb = neg_amb["snapshot"]
        report["cases"]["negative_ambiguous"] = neg_amb
        chk(run, "ambiguous_no_order", 0, neg_amb["orders_delta"])
        chk(run, "ambiguous_no_invoice", 0, neg_amb["invoices_delta"])
        chk(run, "ambiguous_not_preview", True,
            snap_amb.get("state") != "preview"
            or snap_amb.get("target_user_id") in (None, 0))
        chk(run, "ambiguous_question_or_reply", True,
            bool(str(snap_amb.get("question") or "").strip()
                 or neg_amb["replies_text"].strip()))
        chk(run, "ambiguous_both_untouched", True,
            all(h.target_state(sem.stack, uid).get("status") == "member"
                for uid in meta["ambiguous"]))

        neg_left = await negative_case(
            "negative_not_member", "Бот, замуть @u7201 на час")
        snap_left = neg_left["snapshot"]
        report["cases"]["negative_not_member"] = neg_left
        chk(run, "not_member_no_order", 0, neg_left["orders_delta"])
        chk(run, "not_member_no_invoice", 0, neg_left["invoices_delta"])
        chk(run, "not_member_not_preview", True,
            snap_left.get("state") != "preview"
            or snap_left.get("target_user_id") in (None, 0))
        left_replies = neg_left["replies_text"].lower()
        left_missing = [str(x) for x in (snap_left.get("missing") or [])]
        chk(run, "not_member_honest_refusal", True,
            ("target_not_member" in left_missing
             or "не в чате" in left_replies
             or "не в беседе" in left_replies
             or "не участник" in left_replies
             or bool(str(snap_left.get("question") or "").strip())))
        chk(run, "not_member_target_untouched", "left",
            h.target_state(sem.stack, meta["left"]).get("status"))

        # Final concise check: main orders/ledger still exactly one paid order.
        final_orders = h.all_buyer_orders(sem.stack, buyer)
        report["final_state"] = {
            "buyer_orders": final_orders,
            "order": h.order_snapshot(sem.stack.shop_store.get(order_id)),
            "ledger": h.ledger_snapshot(sem.stack, order_id),
            "target": h.target_state(sem.stack, target),
            "target2": h.target_state(sem.stack, target2),
            "refunds": h.refunds_snapshot(sem.stack),
            "llm_call_count": len(llm.calls),
            "llm_errors": h.llm_errors(llm),
        }
        chk(run, "final_single_buyer_order", 1, len(final_orders))
        chk(run, "final_no_refunds", [], h.refunds_snapshot(sem.stack))
        chk(run, "final_still_delivered", "delivered",
            h.order_snapshot(sem.stack.shop_store.get(order_id)).get("status"))
        chk(run, "final_ledger_single", 1,
            h.ledger_snapshot(sem.stack, order_id).get("entries"))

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
        report["checks_passed"] = len(
            [c for c in run.checks if c["ok"]])
        report["checks_failed"] = len(failed)
        report["cases"]["llm_calls"] = llm.calls
        run.finish("PASS" if verdict == "PASS" else "FAIL",
                   virtual_state=sem.stack.session.export_state(),
                   notes=("verdict=" + verdict + (
                       " error=" + fatal if fatal else "")))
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
        report["finished_at"] = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat()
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
