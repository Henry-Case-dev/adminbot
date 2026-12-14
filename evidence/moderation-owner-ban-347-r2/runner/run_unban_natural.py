#!/usr/bin/env python3
"""Focused natural-unban acceptance for MODERATION-OWNER-BAN-ACCEPT-01 r2.

Fresh isolated stand: real Dispatcher/Direct L1 -> real moderation intake ->
real preview card -> real confirm -> real poll/ballots -> real effect.  The
target is a genuinely known participant under an indefinite ban, so the
reverse action meets a live restriction (a finite 1-hour ban would have ended
by the product's own vote timer, as it would in reality).  Telegram/Stars are
virtual; the product LLM is the real configured model.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import traceback
from pathlib import Path
from typing import Any, Mapping

sys.path.insert(0, "/tmp/opencode")
import run_owner_ban as base  # noqa: E402

from services import shop_votes as votes  # noqa: E402
from services.shop_catalog import MappingSettings, ShopCatalog  # noqa: E402
from tests.support.virtual_semantic import (  # noqa: E402
    session_semantics,
)
from tests.support.virtual_telegram_log import start_run  # noqa: E402


async def send_observe(sem, run, *, case_id: str, actor: int,
                       text: str) -> dict[str, Any]:
    sem.llm.case = case_id
    before = sem.bot_messages_count()
    before_rich = len(sem.stack.session.rich_messages)
    await sem.send_text(actor, text, run_log=run)
    replies = base._messages_between(sem, before, before_rich)
    panel = sem.panel_session(actor)
    session_id = str(getattr(panel, "intake_session_id", "") or "")
    snapshot = (sem.session_snapshot_by_id(actor, session_id)
                if session_id else sem.session_snapshot(actor))
    observed = session_semantics(snapshot)
    panel_preview = dict(getattr(snapshot, "preview", None) or {})
    for key in ("owner_privilege", "effective_price_xtr", "base_price_xtr",
                "price_text", "authorization"):
        observed[key] = panel_preview.get(key)
    observed["indefinite"] = bool(
        dict(getattr(snapshot, "intent", None) or {}).get("indefinite"))
    message_id = sem.preview_message_id(actor)
    card = base._find_card(sem, message_id)
    confirm = sem.confirm_button(actor)
    cancel = sem.cancel_button(actor)
    return {"case_id": case_id, "actor": actor, "text": text,
            "observed": observed, "preview_message_id": message_id,
            "card_text": (card or {}).get("text"),
            "card_buttons": base._buttons(card),
            "confirm": confirm[1] if confirm else "",
            "cancel": cancel[1] if cancel else "",
            "replies": [{"message_id": m.get("message_id"),
                         "text": m.get("text"),
                         "buttons": base._buttons(m)} for m in replies]}


async def cleanup(sem, run, case: Mapping[str, Any], actor: int) -> None:
    if case.get("cancel") and case.get("preview_message_id"):
        await sem.click(actor, str(case["cancel"]),
                        message_id=int(case["preview_message_id"]),
                        run_log=run)
        return
    panel = sem.panel_session(actor)
    session_id = str(getattr(panel, "intake_session_id", "") or "")
    if session_id:
        try:
            await sem.intake.cancel(user_id=int(actor),
                                    chat_id=int(sem.chat_id),
                                    session_id=session_id)
        except Exception:  # noqa: BLE001 - cleanup only
            pass


def orders(sem, user_id):
    return list(sem.stack.shop_store.list_by_user(int(user_id)))


def check(checks, name, expected, actual):
    checks.append({"name": name, "expected": expected, "actual": actual,
                   "ok": bool(expected == actual)})


async def run(args) -> dict[str, Any]:
    from config.settings import settings

    owner = int(settings.ADMIN_USER_ID)
    report: dict[str, Any] = {
        "scenario": "owner-natural-unban-focused",
        "commit": args.commit,
        "product_root": args.product_root,
        "owner_identity": "settings.ADMIN_USER_ID",
        "owner_id_sha256": hashlib.sha256(str(owner).encode()).hexdigest(),
        "checks": [],
        "cases": [],
    }
    cache = await base.load_product_config_cache()
    report["config_cache"] = cache is not None
    report["has_llm"] = base.has_product_llm()
    if not report["has_llm"]:
        report["verdict"] = "FAIL"
        report["error"] = "no product LLM configuration"
        return report
    client = base.build_product_llm()
    llm = base.RecordingLLM(client)
    report["model"] = base.model_identity(client)
    tier_price = 75
    tiers = [
        {"duration_seconds": 600, "price_xtr": tier_price, "label": "10 минут"},
        {"duration_seconds": 1800, "price_xtr": tier_price, "label": "30 минут"},
        {"duration_seconds": 2400, "price_xtr": tier_price, "label": "40 минут"},
        {"duration_seconds": 3600, "price_xtr": tier_price, "label": "1 час"},
        {"duration_seconds": 7200, "price_xtr": tier_price, "label": "2 часа"},
        {"indefinite": True, "price_xtr": tier_price, "label": "Бессрочно"},
    ]
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": tier_price,
        "shop.products.moderation.tiers": tiers,
        "shop.moderation.actions.unban.price_xtr": tier_price,
    }))
    report["catalog"] = {"price_xtr": tier_price, "tiers": tiers,
                         "unban_price_xtr": tier_price}
    work = Path(args.workdir).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    sem = await base.build_stand(
        work, owner, llm, catalog=catalog,
        initial_star_balances={7301: 10000, 7302: 10000})
    run_root = Path(args.run_root).expanduser().resolve()
    run_root.mkdir(parents=True, exist_ok=True)
    run = start_run(
        scenario="owner-natural-unban-focused", seed=args.seed,
        config={"mode": "semantic", "model": report["model"],
                "price_xtr": tier_price, "owner": "settings.ADMIN_USER_ID",
                "participants": [p.__dict__ for p in sem.participants]},
        expected=("known U11 banned indefinitely -> forward mute still refused "
                  "-> natural 'разбань U11' preview/vote/effect -> member"),
        version={"commit": args.commit, "product_root": args.product_root},
        root=run_root)
    run.attach_session(sem.stack.session)
    sem.stack.run_log = run
    report["run_dir"] = str(run.directory)
    report["run_id"] = run.run_id
    try:
        base.set_vote_policy()

        # 1. A genuinely live ban of the known participant U11.
        p_ban = await base.run_preview_case(
            sem, run, case_id="focus_ban_indefinite", actor=owner,
            text="Бот, забань U11 навсегда",
            expected={"state": "preview", "capability": "ban",
                      "target_user_id": 7001, "indefinite": True})
        report["cases"].append({"ban_preview": p_ban})
        ban_obs = p_ban.get("observed") or {}
        check(report["checks"], "ban_state", "preview", ban_obs.get("state"))
        check(report["checks"], "ban_capability", "ban",
              ban_obs.get("capability"))
        check(report["checks"], "ban_target", 7001,
              ban_obs.get("target_user_id"))
        check(report["checks"], "ban_price", 0, ban_obs.get("price_xtr"))
        check(report["checks"], "ban_free", True, ban_obs.get("free"))
        check(report["checks"], "ban_owner_privilege", True,
              ban_obs.get("owner_privilege"))
        check(report["checks"], "ban_card_target", True,
              "u11" in str(p_ban.get("card_text") or "").lower())
        e_ban = await base.confirm_and_execute(
            sem, run, case_id="focus_ban_indefinite", actor=owner,
            preview=p_ban, target_user_id=7001,
            yes_voters=(7401, 7402, 7403))
        report["ban_executed"] = e_ban
        check(report["checks"], "ban_vote_state", votes.VOTE_EXECUTED,
              e_ban.get("vote_state"))
        check(report["checks"], "ban_effect_applied", "applied",
              (e_ban.get("vote_result") or {}).get("effect_state"))
        check(report["checks"], "ban_target_kicked", "kicked",
              (e_ban.get("target_state") or {}).get("status"))
        check(report["checks"], "ban_until_zero", 0,
              int((e_ban.get("target_state") or {}).get("until_date") or 0))
        check(report["checks"], "ban_order_delivered", "delivered",
              (e_ban.get("order") or {}).get("status"))
        check(report["checks"], "ban_financial_admin_bypass", "admin_bypass",
              (e_ban.get("order") or {}).get("financial_state"))
        check(report["checks"], "ban_no_ledger", [],
              e_ban.get("ledger_entries"))
        check(report["checks"], "ban_one_call", 1,
              len(e_ban.get("ban_calls") or []))

        # 2. A forward action on that live banned target is still refused.
        orders_before_forward = len(orders(sem, owner))
        p_forward = await send_observe(
            sem, run, case_id="focus_forward_banned", actor=owner,
            text="Бот, замуть U11 на 10 минут")
        report["cases"].append({"forward": p_forward})
        f_obs = p_forward.get("observed") or {}
        check(report["checks"], "forward_not_preview", True,
              f_obs.get("state") != "preview")
        check(report["checks"], "forward_no_new_order", 0,
              len(orders(sem, owner)) - orders_before_forward)
        check(report["checks"], "forward_target_still_kicked", "kicked",
              base._member_state(sem, 7001).get("status"))
        await cleanup(sem, run, p_forward, owner)

        # 3. Natural unban of the known banned U11.
        orders_before_unban = len(orders(sem, owner))
        invoices_before_unban = len(sem.stack.session.star_invoices)
        p_unban = await base.run_preview_case(
            sem, run, case_id="focus_unban", actor=owner,
            text="Бот, разбань U11",
            expected={"state": "preview", "capability": "unban",
                      "target_user_id": 7001})
        report["cases"].append({"unban_preview": p_unban})
        report["unban_preview"] = p_unban
        u_obs = p_unban.get("observed") or {}
        check(report["checks"], "unban_state", "preview", u_obs.get("state"))
        check(report["checks"], "unban_capability", "unban",
              u_obs.get("capability"))
        check(report["checks"], "unban_target", 7001,
              u_obs.get("target_user_id"))
        check(report["checks"], "unban_no_target_not_member", True,
              "target_not_member" not in tuple(u_obs.get("missing") or ()))
        check(report["checks"], "unban_price", 0, u_obs.get("price_xtr"))
        check(report["checks"], "unban_free", True, u_obs.get("free"))
        check(report["checks"], "unban_owner_privilege", True,
              u_obs.get("owner_privilege"))
        check(report["checks"], "unban_public_base_tariff", 75,
              u_obs.get("base_price_xtr"))
        check(report["checks"], "unban_card_text", True,
              "разбан" in str(p_unban.get("card_text") or "").lower()
              and "u11" in str(p_unban.get("card_text") or "").lower())
        check(report["checks"], "unban_confirm_button", True,
              bool(p_unban.get("confirm")))
        check(report["checks"], "unban_no_order_before_confirm", 0,
              len(orders(sem, owner)) - orders_before_unban)
        check(report["checks"], "unban_no_invoice_before_confirm", 0,
              len(sem.stack.session.star_invoices) - invoices_before_unban)

        e_unban = await base.confirm_and_execute(
            sem, run, case_id="focus_unban", actor=owner, preview=p_unban,
            target_user_id=7001, yes_voters=(7401, 7402, 7403))
        report["unban_executed"] = e_unban
        u_res = e_unban.get("vote_result") or {}
        check(report["checks"], "unban_order", True,
              bool(e_unban.get("order_id")))
        check(report["checks"], "unban_vote_state", votes.VOTE_EXECUTED,
              e_unban.get("vote_state"))
        check(report["checks"], "unban_vote_yes", 3, u_res.get("yes"))
        check(report["checks"], "unban_vote_no", 0, u_res.get("no"))
        check(report["checks"], "unban_approved", True,
              bool(u_res.get("approved")))
        check(report["checks"], "unban_effect_capability", "unban",
              u_res.get("effect_capability"))
        check(report["checks"], "unban_effect_applied", "applied",
              u_res.get("effect_state"))
        check(report["checks"], "unban_target_member", "member",
              (e_unban.get("target_state") or {}).get("status"))
        check(report["checks"], "unban_until_zero", 0,
              int((e_unban.get("target_state") or {}).get("until_date") or 0))
        check(report["checks"], "unban_one_call", 1,
              len(e_unban.get("unban_calls") or []))
        check(report["checks"], "unban_order_delivered", "delivered",
              (e_unban.get("order") or {}).get("status"))
        check(report["checks"], "unban_financial_admin_bypass", "admin_bypass",
              (e_unban.get("order") or {}).get("financial_state"))
        check(report["checks"], "unban_no_ledger", [],
              e_unban.get("ledger_entries"))
        check(report["checks"], "unban_no_refunds", [], e_unban.get("refunds"))
        check(report["checks"], "unban_public_result_once", 1,
              len(e_unban.get("public_result_sent_events") or []))
        result_text = str((e_unban.get("public_result_message") or {}).get(
            "text") or "")
        report["unban_result_text"] = result_text
        check(report["checks"], "unban_result_says_applied", True,
              bool(result_text.strip())
              and "не примен" not in result_text.lower())

        # The ordinary state answer after the effect must not report a ban.
        q = await base.ask(sem, run, case_id="focus_unban_followup",
                           actor=owner, text="Бот, что с U11?")
        report["cases"].append({"followup": q})
        report["unban_followup"] = q
        follow_text = " ".join(str(m.get("text") or "")
                                for m in q.get("messages", []))
        report["unban_followup_text"] = follow_text
        check(report["checks"], "unban_followup_answered", True,
              bool(follow_text.strip()))
        lowered = follow_text.lower()
        check(report["checks"], "unban_followup_not_positive_ban", True,
              not any(phrase in lowered for phrase in
                      ("сидит в бане", "забанен", "в бане до")))

        failed = [c["name"] for c in report["checks"] if not c["ok"]]
        report["failed_checks"] = failed
        report["verdict"] = "PASS" if not failed else "FAIL"
        run.finish(report["verdict"],
                   virtual_state=sem.stack.session.export_state())
        return report
    except Exception as exc:  # noqa: BLE001 - honest crash evidence
        report["error"] = f"{exc.__class__.__name__}: {exc}"
        report["traceback"] = traceback.format_exc()
        report["verdict"] = "FAIL"
        return report
    finally:
        report["calls"] = llm.calls
        try:
            await asyncio.sleep(0.4)
        except Exception:
            pass
        try:
            await sem.close()
        except Exception:
            pass
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:
                pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--product-root", required=True)
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--seed", type=int, default=89)
    args = parser.parse_args()
    try:
        report = asyncio.run(run(args))
    except Exception as exc:  # noqa: BLE001
        report = {"verdict": "FAIL",
                  "error": f"{exc.__class__.__name__}: {exc}",
                  "traceback": traceback.format_exc()}
    Path(args.out).write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8")
    print(json.dumps({
        "verdict": report.get("verdict"),
        "error": report.get("error", ""),
        "failed": report.get("failed_checks"),
        "calls": len(report.get("calls", [])),
        "run": report.get("run_dir"),
    }, ensure_ascii=False))
    return 0 if report.get("verdict") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
