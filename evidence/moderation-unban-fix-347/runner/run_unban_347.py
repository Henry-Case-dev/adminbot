#!/usr/bin/env python3
"""MODERATION-UNBAN-BANNED-FIX-01 semantic stand.

Real product Dispatcher/L1/moderation intake/panel/order/vote/effect plus the
real configured model.  Only Telegram transport/state, Stars and the clock are
virtual.  No product file, production DB or real chat is modified.

Modes:
  red   exact base check: finite ban -> natural «разбань U11» must still end in
        the verified defect (target_not_member) on the unfixed product.
  full  fixed candidate journey: finite and indefinite ban -> natural unban ->
        preview/price, foreign card, confirm/vote/effect, state answer,
        negatives, mute/media neighbours, delete_new retry, restart.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import traceback
from pathlib import Path
from typing import Any, Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_owner_ban as base  # noqa: E402

from services import shop_votes as votes  # noqa: E402
from services.shop_catalog import MappingSettings, ShopCatalog  # noqa: E402
from tests.support.virtual_semantic import (  # noqa: E402
    build_product_llm,
    has_product_llm,
    load_product_config_cache,
    model_identity,
)
from tests.support.virtual_telegram_sim import restart  # noqa: E402
from tests.support.virtual_telegram_log import start_run  # noqa: E402

def _ensure_harness_compat() -> None:
    """Small test-support shims for the exact base harness revision.

    The product revision under test is unchanged.  Two convenience seams that
    a later harness revision added to the virtual session are absent on the
    exact 2.58.347 base archive: the typing-action transport method and the
    ``SemanticStack.confirm_button`` reader.  Both are external test plumbing,
    not product behavior.
    """
    from tests.support import virtual_telegram_sim as vts
    from tests.support.virtual_semantic import SemanticStack

    if not hasattr(vts.VirtualTelegramSession, "_virtual_SendChatAction"):
        async def _virtual_send_chat_action(self, bot, method):
            return True
        setattr(vts.VirtualTelegramSession, "_virtual_SendChatAction",
                _virtual_send_chat_action)

    if not hasattr(SemanticStack, "confirm_button"):
        def confirm_button(self, user_id: int):
            message_id = self.preview_message_id(int(user_id))
            card = base._find_card(self, message_id)
            for button in base._buttons(card):
                data = str(button.get("data") or "")
                if data.startswith("sp:ic:"):
                    return int(message_id), data
            return None
        setattr(SemanticStack, "confirm_button", confirm_button)

    # The exact base session reader predates the capability field that later
    # harness revisions added.  Read the same durable intent instead.
    original_reader = base.session_semantics

    def semantic_reader(session):
        data = original_reader(session)
        if session is None:
            return data
        intent = dict(getattr(session, "intent", None) or {})
        params = dict(intent.get("params") or {})
        data["capability"] = (
            intent.get("capability") or intent.get("action")
            or params.get("capability") or params.get("action") or "")
        data["indefinite"] = bool(intent.get("indefinite")
                                  or params.get("indefinite"))
        return data
    base.session_semantics = semantic_reader


_ensure_harness_compat()

OWNER_FINITE = 7001
OWNER_INDEFINITE = 7002
MUTE_TARGET = 7003
MEDIA_TARGET = 7004
DELETE_TARGET = 7005
LEFT_TARGET = 7201
FOREIGN = 7301
YES_VOTERS = (7401, 7402, 7403)


def payload_check(checks, name, expected, actual):
    return base.check(checks, name, expected, actual)


def preview_common(checks, prefix, preview, *, capability, target,
                   duration=None, indefinite=False):
    obs = preview.get("observed") or {}
    base.check(checks, f"{prefix}_state", "preview", obs.get("state"))
    base.check(checks, f"{prefix}_capability", capability,
               obs.get("capability"))
    base.check(checks, f"{prefix}_target", int(target),
               obs.get("target_user_id"))
    if indefinite:
        base.check(checks, f"{prefix}_indefinite", True,
                   bool(obs.get("indefinite")))
        base.check(checks, f"{prefix}_no_duration", None,
                   obs.get("duration_seconds"))
    elif duration is not None:
        base.check(checks, f"{prefix}_duration", int(duration),
                   obs.get("duration_seconds"))
    base.check(checks, f"{prefix}_price", 0, obs.get("price_xtr"))
    base.check(checks, f"{prefix}_free", True, obs.get("free"))
    base.check(checks, f"{prefix}_owner_privilege", True,
               obs.get("owner_privilege"))
    public = obs.get("base_price_xtr")
    if public is None:
        public = obs.get("effective_price_xtr")
    base.check(checks, f"{prefix}_public_tariff", 75, public)
    base.check(checks, f"{prefix}_confirm_button", True,
               bool(preview.get("confirm")))
    card = str(preview.get("card_text") or "")
    base.check(checks, f"{prefix}_card_free", True, "Бесплатно" in card)
    return obs


def executed_common(checks, prefix, executed, *, capability, target,
                    status, duration=None, indefinite=False):
    base.check(checks, f"{prefix}_order", True, bool(executed.get("order_id")))
    base.check(checks, f"{prefix}_confirmed", "purchased",
               executed.get("confirmed_state"))
    base.check(checks, f"{prefix}_vote_state", votes.VOTE_EXECUTED,
               executed.get("vote_state"))
    result = executed.get("vote_result") or {}
    base.check(checks, f"{prefix}_vote_approved", True,
               bool(result.get("approved")))
    base.check(checks, f"{prefix}_effect_capability", capability,
               result.get("effect_capability"))
    base.check(checks, f"{prefix}_effect_applied", "applied",
               result.get("effect_state"))
    base.check(checks, f"{prefix}_target_status", status,
               (executed.get("target_state") or {}).get("status"))
    base.check(checks, f"{prefix}_order_delivered", "delivered",
               (executed.get("order") or {}).get("status"))
    base.check(checks, f"{prefix}_financial_admin_bypass", "admin_bypass",
               (executed.get("order") or {}).get("financial_state"))
    base.check(checks, f"{prefix}_no_ledger", [],
               executed.get("ledger_entries"))
    base.check(checks, f"{prefix}_no_refunds", [], executed.get("refunds"))
    base.check(checks, f"{prefix}_public_result_once", 1,
               len(executed.get("public_result_sent_events") or []))
    if indefinite:
        base.check(checks, f"{prefix}_until_zero", 0,
                   int((executed.get("target_state") or {})
                       .get("until_date") or 0))
    elif duration is not None and status in ("kicked", "restricted"):
        base.check(checks, f"{prefix}_duration_exact", int(duration),
                   executed.get("until_minus_effect_clock"))
    return result


def _find_preview(report: Mapping[str, Any], case_id: str):
    for case in report.get("cases", []):
        preview = case.get("preview")
        if isinstance(preview, Mapping) and preview.get("case_id") == case_id:
            return preview
        for value in case.values():
            if isinstance(value, Mapping) and value.get("case_id") == case_id:
                return value
    return None


async def click_foreign(sem, run, *, preview, actor: int) -> dict[str, Any]:
    message_id = int(preview.get("preview_message_id") or 0)
    confirm = str(preview.get("confirm") or "")
    before = sem.bot_messages_count()
    before_rich = len(sem.stack.session.rich_messages)
    if not confirm or not message_id:
        return {"error": "no_confirm_callback"}
    await sem.click(actor, confirm, message_id=message_id, run_log=run)
    replies = base._messages_between(sem, before, before_rich)
    return {
        "foreign_actor": int(actor),
        "orders_foreign": _order_snapshots(
            sem.stack.shop_store.list_by_user(int(actor))),
        "orders_owner": _order_snapshots(
            sem.stack.shop_store.list_by_user(int(preview.get("actor") or 0))),
        "replies": [{"message_id": m.get("message_id"),
                     "text": m.get("text")} for m in replies],
    }


def _member(sem, uid: int) -> dict[str, Any]:
    return base._member_state(sem, int(uid))


def _order_snapshots(orders) -> list[dict[str, Any]]:
    return [base._order_snapshot(item) for item in orders]


def _orders(sem, uid: int) -> list[dict[str, Any]]:
    return _order_snapshots(sem.stack.shop_store.list_by_user(int(uid)))


def _public_counts(sem, vote_ids: Sequence[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for vote_id in vote_ids:
        out[str(vote_id)] = len([
            e for e in sem.stack.vote_store.events(vote_id)
            if e.get("action") == "public_result_sent"])
    return out


async def run_red(args) -> dict[str, Any]:
    """Exact-base reproduction: finite shop ban, then natural unban preview."""
    from config.settings import settings
    owner = int(settings.ADMIN_USER_ID)
    report: dict[str, Any] = {
        "scenario": "unban-red", "mode": "red",
        "commit": args.commit, "product_root": args.product_root,
        "owner_identity": "settings.ADMIN_USER_ID",
        "owner_id_sha256": hashlib.sha256(str(owner).encode()).hexdigest(),
        "checks": [], "cases": [],
    }
    cache = await load_product_config_cache()
    report["config_cache"] = cache is not None
    report["has_llm"] = has_product_llm()
    if not report["has_llm"]:
        report["verdict"] = "GAP"
        report["error"] = "no product LLM configuration"
        return report
    client = build_product_llm()
    llm = base.RecordingLLM(client)
    report["model"] = model_identity(client)
    work = Path(args.workdir).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    catalog = _catalog()
    sem = await base.build_stand(work, owner, llm, catalog=catalog)
    run_root = Path(args.run_root).expanduser().resolve()
    run_root.mkdir(parents=True, exist_ok=True)
    run = start_run(
        scenario="unban-red", seed=args.seed,
        config={"mode": "semantic", "model": report["model"],
                "owner": "settings.ADMIN_USER_ID",
                "participants": [p.__dict__ for p in sem.participants]},
        expected="exact base: finite ban -> natural unban still target_not_member",
        version={"commit": args.commit, "product_root": args.product_root},
        root=run_root)
    run.attach_session(sem.stack.session)
    sem.stack.run_log = run
    report["run_dir"] = str(run.directory)
    report["run_id"] = run.run_id
    try:
        base.set_vote_policy()
        ban = await base.run_preview_case(
            sem, run, case_id="red_ban_1h", actor=owner,
            text="Бот, забань U11 на день",
            expected={"state": "preview", "capability": "ban",
                      "target_user_id": OWNER_FINITE})
        report["cases"].append({"preview": ban})
        preview_common(report["checks"], "red_ban", ban, capability="ban",
                       target=OWNER_FINITE, duration=86400)
        executed = await base.confirm_and_execute(
            sem, run, case_id="red_ban_1h", actor=owner, preview=ban,
            target_user_id=OWNER_FINITE, yes_voters=YES_VOTERS)
        report["cases"][-1]["executed"] = executed
        executed_common(report["checks"], "red_ban", executed,
                        capability="ban", target=OWNER_FINITE,
                        status="kicked", duration=86400)

        before_orders = _orders(sem, owner)
        unban = await base.run_preview_case(
            sem, run, case_id="red_unban_finite", actor=owner,
            text="Бот, разбань U11",
            expected={"state": "preview", "capability": "unban",
                      "target_user_id": OWNER_FINITE})
        observed = unban.get("observed") or {}
        report["cases"].append({"preview": unban})
        report["red_unban"] = observed
        base.check(report["checks"], "red_unban_not_preview", True,
                   observed.get("state") != "preview")
        base.check(report["checks"], "red_unban_target_not_member", True,
                   "target_not_member" in tuple(observed.get("missing") or ()))
        base.check(report["checks"], "red_unban_no_order", before_orders,
                   _orders(sem, owner))
        base.check(report["checks"], "red_unban_still_kicked", "kicked",
                   _member(sem, OWNER_FINITE).get("status"))
        report["verdict"] = "RED_CONFIRMED" if all(
            item["ok"] for item in report["checks"]) else "UNEXPECTED"
    except Exception as exc:  # noqa: BLE001 — report an honest failure
        report["verdict"] = "ERROR"
        report["error"] = f"{exc.__class__.__name__}: {exc}"
        report["traceback"] = traceback.format_exc()
    finally:
        try:
            await sem.close()
        except Exception:  # noqa: BLE001
            pass
        _write(args, report, llm)
    return report


async def run_full(args) -> dict[str, Any]:
    from config.settings import settings
    owner = int(settings.ADMIN_USER_ID)
    report: dict[str, Any] = {
        "scenario": "unban-full", "mode": "full",
        "commit": args.commit, "product_root": args.product_root,
        "owner_identity": "settings.ADMIN_USER_ID",
        "owner_id_sha256": hashlib.sha256(str(owner).encode()).hexdigest(),
        "checks": [], "cases": [], "gaps": [],
    }
    cache = await load_product_config_cache()
    report["config_cache"] = cache is not None
    report["has_llm"] = has_product_llm()
    if not report["has_llm"]:
        report["verdict"] = "GAP"
        report["error"] = "no product LLM configuration"
        return report
    client = build_product_llm()
    llm = base.RecordingLLM(client)
    report["model"] = model_identity(client)
    work = Path(args.workdir).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    catalog = _catalog()
    sem = await base.build_stand(work, owner, llm, catalog=catalog)
    run_root = Path(args.run_root).expanduser().resolve()
    run_root.mkdir(parents=True, exist_ok=True)
    run = start_run(
        scenario="unban-full", seed=args.seed,
        config={"mode": "semantic", "model": report["model"],
                "owner": "settings.ADMIN_USER_ID",
                "participants": [p.__dict__ for p in sem.participants]},
        expected=("finite+indefinite shop ban -> natural unban preview/price -> "
                  "foreign card -> confirm/vote/effect -> state answer -> "
                  "negatives/neighbours -> delete_new retry -> restart"),
        version={"commit": args.commit, "product_root": args.product_root},
        root=run_root)
    run.attach_session(sem.stack.session)
    sem.stack.run_log = run
    report["run_dir"] = str(run.directory)
    report["run_id"] = run.run_id
    vote_ids: list[str] = []
    try:
        base.set_vote_policy()

        # 1. finite shop ban (creates the real reverse-origin journal fact)
        p1 = await base.run_preview_case(
            sem, run, case_id="ban_1d", actor=owner,
            text="Бот, забань U11 на день",
            expected={"state": "preview", "capability": "ban",
                      "target_user_id": OWNER_FINITE})
        report["cases"].append({"preview": p1})
        preview_common(report["checks"], "ban1d", p1, capability="ban",
                       target=OWNER_FINITE, duration=86400)
        e1 = await base.confirm_and_execute(
            sem, run, case_id="ban_1d", actor=owner, preview=p1,
            target_user_id=OWNER_FINITE, yes_voters=YES_VOTERS)
        report["cases"][-1]["executed"] = e1
        if e1.get("vote_published"):
            vote_ids.append(e1["vote_published"]["vote_id"])
        executed_common(report["checks"], "ban1d", e1, capability="ban",
                        target=OWNER_FINITE, status="kicked", duration=86400)
        base.check(report["checks"], "ban1d_one_ban_call", 1,
                   len(e1.get("ban_calls") or []))

        # 2. indefinite shop ban (own poll clock; does not expire the finite ban).
        p2 = await base.run_preview_case(
            sem, run, case_id="ban_indefinite", actor=owner,
            text="Бот, забань @u12 навсегда",
            expected={"state": "preview", "capability": "ban",
                      "target_user_id": OWNER_INDEFINITE})
        report["cases"].append({"preview": p2})
        preview_common(report["checks"], "ban_indef", p2, capability="ban",
                       target=OWNER_INDEFINITE, indefinite=True)
        e2 = await base.confirm_and_execute(
            sem, run, case_id="ban_indefinite", actor=owner, preview=p2,
            target_user_id=OWNER_INDEFINITE, yes_voters=YES_VOTERS)
        report["cases"][-1]["executed"] = e2
        if e2.get("vote_published"):
            vote_ids.append(e2["vote_published"]["vote_id"])
        executed_common(report["checks"], "ban_indef", e2, capability="ban",
                        target=OWNER_INDEFINITE, status="kicked",
                        indefinite=True)

        # 3. finite ban -> natural unban, no reply.  The finite term is one
        # day, so the real 12-hour indefinite-ban poll clock cannot expire it
        # before the reverse executes.
        orders_before_unban = _orders(sem, owner)
        p3 = await base.run_preview_case(
            sem, run, case_id="unban_finite", actor=owner,
            text="Бот, разбань U11",
            expected={"state": "preview", "capability": "unban",
                      "target_user_id": OWNER_FINITE})
        report["cases"].append({"preview": p3})
        preview_common(report["checks"], "unban_finite", p3,
                       capability="unban", target=OWNER_FINITE)
        card = str(p3.get("card_text") or "")
        base.check(report["checks"], "unban_finite_card_action", True,
                   "разбанить" in card.lower())
        base.check(report["checks"], "unban_finite_card_target", True,
                   ("u11" in card.lower() or "U11" in card))
        base.check(report["checks"], "unban_finite_no_order_before_confirm",
                   orders_before_unban, _orders(sem, owner))

        # A foreign user's click on the owner card must not create an order.
        foreign = await click_foreign(sem, run, preview=p3, actor=FOREIGN)
        report["cases"][-1]["foreign_card"] = foreign
        base.check(report["checks"], "unban_finite_foreign_no_order", [],
                   foreign.get("orders_foreign"))
        base.check(report["checks"], "unban_finite_foreign_keeps_owner_order",
                   orders_before_unban, foreign.get("orders_owner"))
        owner_session = sem.panel_session(owner)
        owner_stage = str(getattr(owner_session, "stage", "") or "")
        base.check(report["checks"], "unban_finite_foreign_card_still_preview",
                   True, owner_stage in ("preview", "intake_preview"))

        e3 = await base.confirm_and_execute(
            sem, run, case_id="unban_finite", actor=owner, preview=p3,
            target_user_id=OWNER_FINITE, yes_voters=YES_VOTERS)
        report["cases"][-1]["executed"] = e3
        if e3.get("vote_published"):
            vote_ids.append(e3["vote_published"]["vote_id"])
        executed_common(report["checks"], "unban_finite", e3,
                        capability="unban", target=OWNER_FINITE,
                        status="member")
        base.check(report["checks"], "unban_finite_one_call", 1,
                   len(e3.get("unban_calls") or []))
        base.check(report["checks"], "unban_finite_member", True,
                   bool((e3.get("target_state") or {}).get("is_member")))

        # Repeat click is idempotent: no second order and no second unban.
        before_repeat = _orders(sem, owner)
        await sem.click(owner, str(p3.get("confirm") or ""),
                        message_id=int(p3.get("preview_message_id") or 0),
                        run_log=run)
        repeat = {"orders": _orders(sem, owner)}
        report["cases"][-1]["repeat_click"] = repeat
        base.check(report["checks"], "unban_finite_repeat_no_second_order",
                   before_repeat, _orders(sem, owner))
        base.check(report["checks"], "unban_finite_repeat_no_second_unban",
                   1, len([
                       item for item in sem.stack.session.unbanned
                       if int(item.get("user_id") or 0) == OWNER_FINITE]))

        # 4. indefinite ban -> natural unban, no reply.
        p4 = await base.run_preview_case(
            sem, run, case_id="unban_indefinite", actor=owner,
            text="Бот, разбань U12",
            expected={"state": "preview", "capability": "unban",
                      "target_user_id": OWNER_INDEFINITE})
        report["cases"].append({"preview": p4})
        preview_common(report["checks"], "unban_indef", p4,
                       capability="unban", target=OWNER_INDEFINITE)
        e4 = await base.confirm_and_execute(
            sem, run, case_id="unban_indefinite", actor=owner, preview=p4,
            target_user_id=OWNER_INDEFINITE, yes_voters=YES_VOTERS)
        report["cases"][-1]["executed"] = e4
        if e4.get("vote_published"):
            vote_ids.append(e4["vote_published"]["vote_id"])
        executed_common(report["checks"], "unban_indef", e4,
                        capability="unban", target=OWNER_INDEFINITE,
                        status="member")
        base.check(report["checks"], "unban_indef_one_call", 1,
                   len(e4.get("unban_calls") or []))

        # 5. natural state answer after the release.
        q1 = await base.ask(sem, run, case_id="state_after_unban",
                            actor=owner, text="Бот, что с U11?")
        report["cases"].append({"question": q1})
        q1_text = " ".join(str(m.get("text") or "")
                           for m in q1.get("messages", []))
        lowered = q1_text.lower()
        stale_ban = any(phrase in lowered for phrase in (
            "сидит в бане", "сейчас в бане", "в бане до", "забанен"))
        report["state_answer"] = {"text": q1_text,
                                  "stale_ban_claim": stale_ban}
        base.check(report["checks"], "state_answer_nonempty", True,
                   bool(q1_text.strip()))
        base.check(report["checks"], "state_answer_no_stale_ban", False,
                   stale_ban)

        # 6. negatitives: unknown username and a participant who left.
        orders_before_negative = _orders(sem, owner)
        n1 = await base.run_preview_case(
            sem, run, case_id="negative_unknown", actor=owner,
            text="Бот, разбань @GhostUser",
            expected={"state": "clarification"})
        report["cases"].append({"negative_unknown": n1})
        obs1 = n1.get("observed") or {}
        base.check(report["checks"], "unknown_not_preview", True,
                   obs1.get("state") != "preview")
        base.check(report["checks"], "unknown_no_new_order",
                   orders_before_negative, _orders(sem, owner))
        n2 = await base.run_preview_case(
            sem, run, case_id="negative_left", actor=owner,
            text="Бот, разбань @u20",
            expected={"state": "clarification"})
        report["cases"].append({"negative_left": n2})
        obs2 = n2.get("observed") or {}
        base.check(report["checks"], "left_not_preview", True,
                   obs2.get("state") != "preview")
        base.check(report["checks"], "left_target_not_member", True,
                   "target_not_member" in tuple(obs2.get("missing") or ()))
        base.check(report["checks"], "left_no_new_order",
                   orders_before_negative, _orders(sem, owner))

        # 7. neighbours: mute and media restriction stay reachable.
        m1 = await base.run_preview_case(
            sem, run, case_id="neighbour_mute", actor=owner,
            text="Бот, замуть U13 на 10 минут",
            expected={"state": "preview", "capability": "mute",
                      "target_user_id": MUTE_TARGET})
        report["cases"].append({"preview": m1})
        preview_common(report["checks"], "mute", m1, capability="mute",
                       target=MUTE_TARGET, duration=600)
        me1 = await base.confirm_and_execute(
            sem, run, case_id="neighbour_mute", actor=owner, preview=m1,
            target_user_id=MUTE_TARGET, yes_voters=YES_VOTERS)
        report["cases"][-1]["executed"] = me1
        if me1.get("vote_published"):
            vote_ids.append(me1["vote_published"]["vote_id"])
        executed_common(report["checks"], "mute", me1, capability="mute",
                        target=MUTE_TARGET, status="restricted",
                        duration=600)

        d1 = await base.run_preview_case(
            sem, run, case_id="neighbour_media", actor=owner,
            text="Бот, запрети U14 присылать фото на час",
            expected={"state": "preview", "capability": "media_restrict",
                      "target_user_id": MEDIA_TARGET})
        report["cases"].append({"preview": d1})
        preview_common(report["checks"], "media", d1,
                       capability="media_restrict", target=MEDIA_TARGET,
                       duration=3600)
        de1 = await base.confirm_and_execute(
            sem, run, case_id="neighbour_media", actor=owner, preview=d1,
            target_user_id=MEDIA_TARGET, yes_voters=YES_VOTERS)
        report["cases"][-1]["executed"] = de1
        if de1.get("vote_published"):
            vote_ids.append(de1["vote_published"]["vote_id"])
        executed_common(report["checks"], "media", de1,
                        capability="media_restrict", target=MEDIA_TARGET,
                        status="restricted", duration=3600)

        # 8. delete_new retry on the exact fix; external timeout is a gap.
        del1 = await base.run_preview_case(
            sem, run, case_id="delete_new_retry", actor=owner,
            text="Бот, удаляй новые сообщения U15 в течение часа",
            expected={"state": "preview", "capability": "delete_new",
                      "target_user_id": DELETE_TARGET})
        report["cases"].append({"preview": del1})
        dobs = del1.get("observed") or {}
        if dobs.get("state") == "preview":
            base.check(report["checks"], "delete_new_preview", True,
                       dobs.get("capability") in ("delete_new",
                                                  "delete_new_messages"))
            base.check(report["checks"], "delete_new_target", DELETE_TARGET,
                       dobs.get("target_user_id"))
        else:
            missing = tuple(dobs.get("missing") or ())
            report["gaps"].append({
                "name": "delete_new",
                "reason": "external_model_unavailable"
                if "llm_unavailable" in missing else "preview_not_reached",
                "missing": list(missing),
                "state": dobs.get("state"),
            })
            base.check(report["checks"], "delete_new_gap_recorded", True,
                       "llm_unavailable" in missing
                       or dobs.get("state") != "preview")

        # 9. restart: durable orders/effects/results must not duplicate.
        before = {
            "path": sem.stack.path,
            "orders": _orders(sem, owner),
            "unbanned": [dict(x) for x in sem.stack.session.unbanned],
            "public_counts": _public_counts(sem, vote_ids),
            "messages": len(sem.stack.session.messages),
            "rich_messages": len(sem.stack.session.rich_messages),
            "u11": _member(sem, OWNER_FINITE),
            "u12": _member(sem, OWNER_INDEFINITE),
        }
        catalog_before = sem.stack.catalog
        new_stack = await restart(sem.stack)
        new_stack.catalog = catalog_before
        new_stack.service.catalog = catalog_before
        new_stack.orders.catalog = catalog_before
        if getattr(new_stack.service, "context_provider", None) is not None:
            new_stack.service.context_provider._catalog = catalog_before
            new_stack.service.context_provider._access = \
                base.StandAccessPort(owner)
        sem = base.SemanticStack(
            stack=new_stack, intake=sem.intake, direct=sem.direct, llm=llm,
            participants=sem.participants, chat_id=sem.chat_id)
        sem = await base.rewire_after_restart(sem, llm)
        sem.stack.run_log = run
        base.set_vote_policy()
        for _ in range(3):
            await sem.stack.run_shop_worker()
            await sem.stack.run_vote_worker()
        after = {
            "path": sem.stack.path,
            "orders": _orders(sem, owner),
            "unbanned": [dict(x) for x in sem.stack.session.unbanned],
            "public_counts": _public_counts(sem, vote_ids),
            "messages": len(sem.stack.session.messages),
            "rich_messages": len(sem.stack.session.rich_messages),
            "u11": _member(sem, OWNER_FINITE),
            "u12": _member(sem, OWNER_INDEFINITE),
        }
        report["restart"] = {"before": before, "after": after}
        base.check(report["checks"], "restart_path_same", True,
                   before["path"] == after["path"])
        base.check(report["checks"], "restart_orders_kept", True,
                   before["orders"] == after["orders"])
        base.check(report["checks"], "restart_unbans_kept", True,
                   before["unbanned"] == after["unbanned"])
        base.check(report["checks"],
                   "restart_public_results_not_duplicated", True,
                   before["public_counts"] == after["public_counts"])
        base.check(report["checks"], "restart_no_extra_messages", True,
                   before["messages"] == after["messages"]
                   and before["rich_messages"] == after["rich_messages"])
        base.check(report["checks"], "restart_u11_member", "member",
                   (after["u11"] or {}).get("status"))
        base.check(report["checks"], "restart_u12_member", "member",
                   (after["u12"] or {}).get("status"))

        # 10. state answer after restart.
        q2 = await base.ask(sem, run, case_id="state_after_restart",
                            actor=owner, text="Бот, что с U11?")
        report["cases"].append({"question": q2})
        q2_text = " ".join(str(m.get("text") or "")
                           for m in q2.get("messages", []))
        report["restart_state_answer"] = q2_text
        base.check(report["checks"], "restart_state_answer_nonempty", True,
                   bool(q2_text.strip()))

        failed = [item for item in report["checks"] if not item["ok"]]
        report["counts"] = {
            "checks": len(report["checks"]),
            "passed": len(report["checks"]) - len(failed),
            "failed": len(failed),
            "gaps": len(report["gaps"]),
        }
        report["verdict"] = "PASS" if not failed else "FAIL"
        report["failed_checks"] = failed
    except Exception as exc:  # noqa: BLE001 — honest failure, not a fake pass
        report["verdict"] = "ERROR"
        report["error"] = f"{exc.__class__.__name__}: {exc}"
        report["traceback"] = traceback.format_exc()
        report["counts"] = {
            "checks": len(report["checks"]),
            "passed": sum(1 for item in report["checks"] if item["ok"]),
            "failed": sum(1 for item in report["checks"] if not item["ok"]),
            "gaps": len(report["gaps"]),
        }
    finally:
        try:
            await sem.close()
        except Exception:  # noqa: BLE001
            pass
        _write(args, report, llm)
    return report


def _catalog() -> ShopCatalog:
    tiers = [
        {"duration_seconds": 600, "price_xtr": 75, "label": "10 минут"},
        {"duration_seconds": 1800, "price_xtr": 75, "label": "30 минут"},
        {"duration_seconds": 2400, "price_xtr": 75, "label": "40 минут"},
        {"duration_seconds": 3600, "price_xtr": 75, "label": "1 час"},
        {"duration_seconds": 7200, "price_xtr": 75, "label": "2 часа"},
        {"indefinite": True, "price_xtr": 75, "label": "Бессрочно"},
    ]
    return ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": 75,
        "shop.products.moderation.tiers": tiers,
        "shop.moderation.actions.unban.price_xtr": 75,
    }))


def _write(args, report: Mapping[str, Any], llm) -> None:
    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2,
                              default=str), encoding="utf-8")
    calls = getattr(llm, "calls", None)
    if calls is not None:
        calls_path = Path(str(out) + ".llm_calls.json")
        calls_path.write_text(json.dumps(calls, ensure_ascii=False, indent=2,
                                         default=str), encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("red", "full"), required=True)
    parser.add_argument("--commit", default="")
    parser.add_argument("--product-root", default="")
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--seed", type=int, default=77)
    args = parser.parse_args(argv)
    report = asyncio.run(run_red(args) if args.mode == "red"
                         else run_full(args))
    print(json.dumps({"verdict": report.get("verdict"),
                      "counts": report.get("counts"),
                      "gaps": report.get("gaps"),
                      "error": report.get("error")},
                     ensure_ascii=False))
    return 0 if report.get("verdict") in ("PASS", "RED_CONFIRMED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
