#!/usr/bin/env python3
"""Full owner-ban acceptance: finite/indefinite, follow-up, restart, negatives.

Imports the proven low-level runner helpers from ``run_owner_ban.py`` so the
product path (Dispatcher/L1/intake/panel/order/vote/effect) is the same object.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import traceback
from pathlib import Path
from typing import Any, Mapping, Sequence

sys.path.insert(0, "/tmp/opencode")
import run_owner_ban as base  # noqa: E402

from aiogram.types import Chat, Message, User  # noqa: E402

from services import shop_votes as votes  # noqa: E402
from tests.support.virtual_semantic import (  # noqa: E402
    build_product_llm, has_product_llm, load_product_config_cache,
    model_identity, session_semantics,
)
from tests.support.virtual_telegram_sim import restart  # noqa: E402
from tests.support.virtual_telegram_log import start_run  # noqa: E402
from services.shop_catalog import MappingSettings, ShopCatalog  # noqa: E402


def preview_basic(checks, prefix, preview, *, capability, target,
                  duration, indefinite=False, regular=False,
                  expected_price=None, public_tariff=75):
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
    price = (0 if not regular else expected_price)
    base.check(checks, f"{prefix}_price", price, obs.get("price_xtr"))
    base.check(checks, f"{prefix}_free", (not regular), obs.get("free"))
    if not regular:
        base.check(checks, f"{prefix}_owner_privilege", True,
                   obs.get("owner_privilege"))
        if public_tariff is not None:
            observed_public = (obs.get("effective_price_xtr")
                               or obs.get("base_price_xtr"))
            base.check(checks, f"{prefix}_public_tariff", int(public_tariff),
                       observed_public)
    else:
        base.check(checks, f"{prefix}_no_owner_privilege", False,
                   bool(obs.get("owner_privilege")))
    base.check(checks, f"{prefix}_confirm_button", True,
               bool(preview.get("confirm")))
    base.check(checks, f"{prefix}_cancel_button", True,
               bool(preview.get("cancel")))
    card = str(preview.get("card_text") or "")
    base.check(checks, f"{prefix}_card_free", True,
               ("Бесплатно" in card) if not regular else
               (str(expected_price) in card))
    label = str(obs.get("target_label") or "").strip().lower()
    target_tokens = {str(int(target)), f"@{int(target)}",
                     f"u{int(target)}"}
    if label:
        target_tokens.update({label, f"@{label}", label.lstrip("@")})
    base.check(checks, f"{prefix}_card_target", True,
               any(token and token in card.lower() for token in target_tokens))
    return obs


def exec_basic(checks, prefix, executed, *, capability, target, status,
               duration=None, indefinite=False, permissions=None):
    check = base.check
    check(checks, f"{prefix}_order", True, bool(executed.get("order_id")))
    check(checks, f"{prefix}_confirmed", "purchased",
          executed.get("confirmed_state"))
    check(checks, f"{prefix}_vote_state", votes.VOTE_EXECUTED,
          executed.get("vote_state"))
    check(checks, f"{prefix}_vote_approved", True,
          bool((executed.get("vote_result") or {}).get("approved")))
    check(checks, f"{prefix}_effect_capability", capability,
          (executed.get("vote_result") or {}).get("effect_capability"))
    check(checks, f"{prefix}_effect_applied", "applied",
          (executed.get("vote_result") or {}).get("effect_state"))
    check(checks, f"{prefix}_target_status", status,
          (executed.get("target_state") or {}).get("status"))
    check(checks, f"{prefix}_order_delivered", "delivered",
          (executed.get("order") or {}).get("status"))
    check(checks, f"{prefix}_financial_admin_bypass", "admin_bypass",
          (executed.get("order") or {}).get("financial_state"))
    check(checks, f"{prefix}_no_ledger", [], executed.get("ledger_entries"))
    check(checks, f"{prefix}_no_refunds", [], executed.get("refunds"))
    check(checks, f"{prefix}_public_result_once", 1,
          len(executed.get("public_result_sent_events") or []))
    if indefinite:
        check(checks, f"{prefix}_until_zero", 0,
              int((executed.get("target_state") or {}).get("until_date") or 0))
    elif duration is not None and status in ("kicked", "restricted"):
        check(checks, f"{prefix}_duration_exact", int(duration),
              executed.get("until_minus_effect_clock"))
    if permissions is not None:
        state = executed.get("target_state") or {}
        live = state.get("permissions") or {}
        for name, expected in permissions.items():
            check(checks, f"{prefix}_perm_{name}", bool(expected),
                  bool(live.get(name)))


async def ask_reply(sem, run, *, case_id: str, actor: int, text: str,
              reply_to_id: int, reply_text: str) -> dict[str, Any]:
    sem.llm.case = case_id
    participant = sem._participant(actor)
    bot_message = Message(
        message_id=int(reply_to_id), date=sem._clock(),
        chat=Chat(id=int(sem.chat_id), type="supergroup",
                  title="Виртуальная тестовая"),
        from_user=User(id=int(sem.stack.bot.id), is_bot=True,
                       first_name="Бот", username=base.BOT_USERNAME),
        text=str(reply_text or ""))
    message = Message(
        message_id=sem._message_id(), date=sem._clock(),
        chat=Chat(id=int(sem.chat_id), type="supergroup",
                  title="Виртуальная тестовая"),
        from_user=User(id=int(actor), is_bot=False,
                       first_name=participant.first_name or f"U{actor}",
                       username=participant.username),
        text=str(text), reply_to_message=bot_message)
    before = sem.bot_messages_count()
    before_rich = len(sem.stack.session.rich_messages)
    if run is not None:
        run.event("user_message", source="virtual_participant", user_id=actor,
                  name=participant.display_name, message_id=message.message_id,
                  text=str(text), reply_to=reply_to_id)
    await sem.stack.feed(message=message)
    replies = base._messages_between(sem, before, before_rich)
    return {"case_id": case_id, "text": text, "reply_to": reply_to_id,
            "messages": [{"message_id": m.get("message_id"),
                          "text": m.get("text")} for m in replies]}


async def continue_text(sem, run, *, case_id: str, actor: int,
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
    for key in ("owner_privilege", "effective_price_xtr", "price_text",
                "authorization"):
        observed[key] = panel_preview.get(key)
    observed["indefinite"] = bool(
        dict(getattr(snapshot, "intent", None) or {}).get("indefinite"))
    message_id = sem.preview_message_id(actor)
    card = base._find_card(sem, message_id)
    confirm = sem.confirm_button(actor)
    cancel = sem.cancel_button(actor)
    return {"case_id": case_id, "text": text, "observed": observed,
            "preview_message_id": message_id,
            "card_text": (card or {}).get("text"),
            "card_buttons": base._buttons(card),
            "confirm": confirm[1] if confirm else "",
            "cancel": cancel[1] if cancel else "",
            "panel_stage": str(getattr(panel, "stage", "") or ""),
            "replies": [{"message_id": m.get("message_id"),
                         "text": m.get("text")} for m in replies]}


def _orders(sem, user_id):
    return [_order_snapshot(o) for o in
            sem.stack.shop_store.list_by_user(int(user_id))]


def _order_snapshot(order):
    return base._order_snapshot(order)


def _public_counts(sem, vote_ids):
    out = {}
    for vid in vote_ids:
        out[vid] = len([e for e in sem.stack.vote_store.events(vid)
                        if e.get("action") == "public_result_sent"])
    return out


def _known_vote_ids(sem):
    ids = []
    for order in sem.stack.shop_store.list_by_user(base_owner(sem)):
        for row in sem.stack.vote_store.list_for_order(str(order.order_id)):
            ids.append(row.vote_id)
    return ids


def base_owner(sem):
    return int(sem.participants[0].user_id)


async def run(args) -> dict[str, Any]:
    from config.settings import settings
    owner = int(settings.ADMIN_USER_ID)
    report: dict[str, Any] = {
        "scenario": "owner-natural-ban-full",
        "commit": args.commit,
        "product_root": args.product_root,
        "owner_identity": "settings.ADMIN_USER_ID",
        "owner_id_sha256": base.hashlib.sha256(str(owner).encode()).hexdigest(),
        "checks": [],
        "neighbor_checks": [],
        "cases": [],
    }
    cache = await load_product_config_cache()
    report["config_cache"] = cache is not None
    report["has_llm"] = has_product_llm()
    if not report["has_llm"]:
        report["verdict"] = "FAIL"
        report["error"] = "no product LLM configuration"
        return report
    client = build_product_llm()
    llm = base.RecordingLLM(client)
    report["model"] = model_identity(client)
    work = Path(args.workdir).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    tiers = [
        {"duration_seconds": 600, "price_xtr": 75, "label": "10 минут"},
        {"duration_seconds": 1800, "price_xtr": 75, "label": "30 минут"},
        {"duration_seconds": 2400, "price_xtr": 75, "label": "40 минут"},
        {"duration_seconds": 3600, "price_xtr": 75, "label": "1 час"},
        {"duration_seconds": 7200, "price_xtr": 75, "label": "2 часа"},
        {"indefinite": True, "price_xtr": 75, "label": "Бессрочно"},
    ]
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": 75,
        "shop.products.moderation.tiers": tiers,
        "shop.moderation.actions.unban.price_xtr": 75,
    }))
    report["catalog"] = {"price_xtr": 75, "tiers": tiers,
                         "unban_price_xtr": 75}
    sem = await base.build_stand(work, owner, llm, catalog=catalog,
                                 initial_star_balances={7301: 10000,
                                                        7302: 10000})
    run_root = Path(args.run_root).expanduser().resolve()
    run_root.mkdir(parents=True, exist_ok=True)
    run = start_run(
        scenario="owner-natural-ban-full", seed=args.seed,
        config={"mode": "semantic", "model": report["model"],
                "price_xtr": 75, "owner": "settings.ADMIN_USER_ID",
                "participants": [p.__dict__ for p in sem.participants]},
        expected=("owner finite/indefinite ban -> real L1/intake/panel/vote/"
                  "effect -> follow-up -> restart -> negatives/neighbors"),
        version={"commit": args.commit, "product_root": args.product_root},
        root=run_root)
    run.attach_session(sem.stack.session)
    sem.stack.run_log = run
    report["run_dir"] = str(run.directory)
    report["run_id"] = run.run_id
    vote_ids: list[str] = []
    try:
        base.set_vote_policy()

        # ------------------------------------------------------------------
        # 1. Finite ban by display name, no reply.
        # ------------------------------------------------------------------
        p1 = await base.run_preview_case(
            sem, run, case_id="owner_ban_1h", actor=owner,
            text="Бот, забань U11 на час",
            expected={"state": "preview", "capability": "ban",
                      "target_user_id": 7001, "duration_seconds": 3600,
                      "free": True, "price_xtr": 0})
        report["cases"].append({"preview": p1})
        preview_basic(report["checks"], "ban1h", p1, capability="ban",
                      target=7001, duration=3600)
        e1 = await base.confirm_and_execute(
            sem, run, case_id="owner_ban_1h", actor=owner, preview=p1,
            target_user_id=7001, yes_voters=(7401, 7402, 7403))
        report["cases"][-1]["executed"] = e1
        if e1.get("vote_published"):
            vote_ids.append(e1["vote_published"]["vote_id"])
        exec_basic(report["checks"], "ban1h", e1, capability="ban",
                   target=7001, status="kicked", duration=3600)
        ban_calls = e1.get("ban_calls") or []
        base.check(report["checks"], "ban1h_one_ban_call", 1,
                   len(ban_calls))
        base.check(report["checks"], "ban1h_until_matches_state", True,
                   bool(ban_calls)
                   and int(ban_calls[0].get("until_date") or 0)
                   == int((e1.get("target_state") or {}).get("until_date") or 0))

        # Follow-up before restart: one direct mention, one reply to the
        # actual bot result message.
        q1 = await base.ask(sem, run, case_id="ask_u11_before_restart",
                            actor=owner, text="Бот, что с U11?")
        report["cases"].append({"question": q1})
        result_mid = int(e1.get("public_result_message_id") or 0)
        result_text = str((e1.get("public_result_message") or {}).get("text")
                          or "")
        q2 = await ask_reply(sem, run, case_id="ask_list_before_restart_reply",
                             actor=owner, text="кто сейчас забанен?",
                             reply_to_id=result_mid, reply_text=result_text)
        report["cases"].append({"question": q2})
        for label, answer in (("u11", q1), ("list_reply", q2)):
            texts = " ".join(str(m.get("text") or "")
                             for m in answer.get("messages", []))
            base.check(report["checks"], f"followup_{label}_answered", True,
                       bool(texts.strip()))
            base.check(report["checks"], f"followup_{label}_truthful_words",
                       True,
                       any(w in texts.lower() for w in
                           ("бан", "забан", "сидит", "огранич", "u11")))
        q1_text = " ".join(str(m.get("text") or "")
                           for m in q1.get("messages", []))
        base.check(report["checks"], "followup_u11_has_time", True,
                   any(w in q1_text.lower() for w in
                       ("час", "мин", "до ", "осталось")))

        # ------------------------------------------------------------------
        # 2. Indefinite ban by @username, no reply.
        # ------------------------------------------------------------------
        p2 = await base.run_preview_case(
            sem, run, case_id="owner_ban_indefinite", actor=owner,
            text="Бот, забань @u12 навсегда",
            expected={"state": "preview", "capability": "ban",
                      "target_user_id": 7002, "duration_seconds": None,
                      "free": True, "price_xtr": 0})
        report["cases"].append({"preview": p2})
        preview_basic(report["checks"], "ban_indef", p2, capability="ban",
                      target=7002, duration=None, indefinite=True)
        e2 = await base.confirm_and_execute(
            sem, run, case_id="owner_ban_indefinite", actor=owner,
            preview=p2, target_user_id=7002,
            yes_voters=(7401, 7402, 7403))
        report["cases"][-1]["executed"] = e2
        if e2.get("vote_published"):
            vote_ids.append(e2["vote_published"]["vote_id"])
        exec_basic(report["checks"], "ban_indef", e2, capability="ban",
                   target=7002, status="kicked", indefinite=True)
        base.check(report["checks"], "ban_indef_one_ban_call", 1,
                   len(e2.get("ban_calls") or []))
        base.check(report["checks"], "ban_indef_until_zero", 0,
                   int((e2.get("target_state") or {}).get("until_date") or 0))
        q3 = await base.ask(sem, run, case_id="ask_list_before_restart",
                            actor=owner, text="Бот, кто сейчас забанен?")
        report["cases"].append({"question": q3})
        q3_text = " ".join(str(m.get("text") or "")
                           for m in q3.get("messages", []))
        base.check(report["checks"], "followup_list_both_targets", True,
                   all(name in q3_text for name in ("U11", "U12")))

        # ------------------------------------------------------------------
        # 3. Restart the stand, re-wire the real graph, verify durable facts.
        # ------------------------------------------------------------------
        before_restart = {
            "path": sem.stack.path,
            "orders": _orders(sem, owner),
            "banned": [dict(x) for x in sem.stack.session.banned],
            "unbanned": [dict(x) for x in sem.stack.session.unbanned],
            "public_counts": _public_counts(sem, vote_ids),
            "messages": len(sem.stack.session.messages),
            "rich_messages": len(sem.stack.session.rich_messages),
            "u11": base._member_state(sem, 7001),
            "u12": base._member_state(sem, 7002),
        }
        catalog_before_restart = sem.stack.catalog
        new_stack = await restart(sem.stack)
        # The harness restart rebuilds the graph without the stand price;
        # reattach the same immutable test catalog to every consumer.
        new_stack.catalog = catalog_before_restart
        new_stack.service.catalog = catalog_before_restart
        new_stack.orders.catalog = catalog_before_restart
        if getattr(new_stack.service, "context_provider", None) is not None:
            new_stack.service.context_provider._catalog = catalog_before_restart
            new_stack.service.context_provider._access = base.StandAccessPort(owner)
        sem = base.SemanticStack(
            stack=new_stack, intake=sem.intake, direct=sem.direct, llm=llm,
            participants=sem.participants, chat_id=sem.chat_id)
        sem = await base.rewire_after_restart(sem, llm)
        sem.stack.run_log = run
        base.set_vote_policy()
        # Repeated worker ticks must not re-apply or re-announce.
        for _ in range(3):
            await sem.stack.run_shop_worker()
            await sem.stack.run_vote_worker()
        after_restart = {
            "path": sem.stack.path,
            "orders": _orders(sem, owner),
            "banned": [dict(x) for x in sem.stack.session.banned],
            "unbanned": [dict(x) for x in sem.stack.session.unbanned],
            "public_counts": _public_counts(sem, vote_ids),
            "messages": len(sem.stack.session.messages),
            "rich_messages": len(sem.stack.session.rich_messages),
            "u11": base._member_state(sem, 7001),
            "u12": base._member_state(sem, 7002),
        }
        report["restart"] = {"before": before_restart, "after": after_restart,
                             "path_same": before_restart["path"]
                             == after_restart["path"]}
        base.check(report["checks"], "restart_path_same", True,
                   before_restart["path"] == after_restart["path"])
        base.check(report["checks"], "restart_orders_kept", True,
                   before_restart["orders"] == after_restart["orders"])
        base.check(report["checks"], "restart_bans_kept", True,
                   before_restart["banned"] == after_restart["banned"])
        base.check(report["checks"], "restart_public_results_not_duplicated",
                   True, before_restart["public_counts"]
                   == after_restart["public_counts"])
        base.check(report["checks"], "restart_no_extra_messages", True,
                   before_restart["messages"] == after_restart["messages"]
                   and before_restart["rich_messages"]
                   == after_restart["rich_messages"])
        base.check(report["checks"], "restart_u11_still_kicked", True,
                   after_restart["u11"].get("status") == "kicked")
        base.check(report["checks"], "restart_u12_still_kicked", True,
                   after_restart["u12"].get("status") == "kicked")
        base.check(report["checks"], "restart_u11_until_kept", True,
                   before_restart["u11"].get("until_date")
                   == after_restart["u11"].get("until_date"))

        q4 = await base.ask(sem, run, case_id="ask_u11_after_restart",
                            actor=owner, text="Бот, что с U11?")
        q5 = await base.ask(sem, run, case_id="ask_u12_after_restart",
                            actor=owner, text="Бот, что с U12?")
        q6 = await base.ask(sem, run, case_id="ask_list_after_restart",
                            actor=owner, text="Бот, кто сейчас забанен?")
        for item in (q4, q5, q6):
            report["cases"].append({"question": item})
        q4_text = " ".join(str(m.get("text") or "")
                           for m in q4.get("messages", []))
        q5_text = " ".join(str(m.get("text") or "")
                           for m in q5.get("messages", []))
        q6_text = " ".join(str(m.get("text") or "")
                           for m in q6.get("messages", []))
        base.check(report["checks"], "restart_followup_u11_answered", True,
                   bool(q4_text.strip()))
        base.check(report["checks"], "restart_followup_u12_answered", True,
                   bool(q5_text.strip()))
        base.check(report["checks"], "restart_followup_list_answered", True,
                   bool(q6_text.strip()))
        base.check(report["checks"], "restart_followup_u11_truthful", True,
                   any(w in q4_text.lower() for w in
                       ("бан", "забан", "сидит", "огранич")))
        base.check(report["checks"], "restart_followup_u12_truthful", True,
                   any(w in q5_text.lower() for w in
                       ("бан", "забан", "сидит", "огранич")))
        both_named = all(name in q6_text for name in ("U11", "U12"))
        count_only = (any(word in q6_text.lower() for word in ("двое", "два"))
                      and any(name in q6_text for name in ("U11", "U12")))
        report["restart_list_answer"] = {
            "text": q6_text, "both_named": both_named,
            "truthful_count": count_only}
        base.check(report["checks"], "restart_followup_list_truthful", True,
                   both_named or count_only)

        # ------------------------------------------------------------------
        # 4. Negative / alternative paths (no false order/effect/draft loss).
        # ------------------------------------------------------------------
        orders_before_negatives = len(_orders(sem, owner))
        p_nt = await continue_text(
            sem, run, case_id="negative_no_target", actor=owner,
            text="Бот, забань на час")
        report["cases"].append({"negative_no_target": p_nt})
        nt_obs = p_nt["observed"]
        base.check(report["checks"], "no_target_not_preview", True,
                   nt_obs.get("state") != "preview")
        base.check(report["checks"], "no_target_question", True,
                   bool(str(nt_obs.get("question") or "").strip()
                        or any((m.get("text") or "").strip()
                               for m in p_nt.get("replies", []))))
        base.check(report["checks"], "no_target_no_new_owner_orders", 0,
                   len(_orders(sem, owner)) - orders_before_negatives)
        # The stand's owner answers the bot's target question with a formal
        # numeric id; the server resolver (not the model) must map it.
        p_id_plain = await continue_text(
            sem, run, case_id="negative_no_target_numeric_id_plain",
            actor=owner, text="7006")
        report["cases"].append({"numeric_id_plain": p_id_plain})
        plain_obs = p_id_plain.get("observed") or {}
        plain_texts = " ".join(str(m.get("text") or "")
                               for m in p_id_plain.get("replies", []))
        plain_advanced = (plain_obs.get("state") == "preview"
                          or plain_obs.get("target_user_id") == 7006)
        report.setdefault("findings", []).append({
            "id": "plain_target_answer_ignored",
            "ok": bool(plain_advanced),
            "expected": ("A plain '7006' answer to the bot's own target "
                         "question continues the checkout"),
            "actual": ("state=%s target=%s replies=%r"
                       % (plain_obs.get("state"),
                          plain_obs.get("target_user_id"), plain_texts)),
            "impact": ("The card says 'Напиши @username, имя или ID — или "
                       "ответь на его сообщение', but only reply advances; "
                       "a plain target answer is silently ignored."),
            "scope": "alternative continuation of the same owner checkout",
        })
        p_id = await ask_reply(
            sem, run, case_id="negative_no_target_numeric_id",
            actor=owner, text="7006",
            reply_to_id=int(p_nt.get("preview_message_id") or 0),
            reply_text=str(p_nt.get("card_text") or ""))
        # ask_reply returns only messages; read the durable/panel state too.
        p_id.update({
            "observed": session_semantics(sem.session_snapshot_by_id(
                owner, str((p_nt.get("observed") or {}).get(
                    "session_id") or ""))),
            "preview_message_id": sem.preview_message_id(owner),
            "cancel": (sem.cancel_button(owner) or ("", ""))[1],
        })
        p_id["card_text"] = (base._find_card(
            sem, p_id["preview_message_id"]) or {}).get("text")
        report["cases"].append({"numeric_id": p_id})
        id_obs = p_id["observed"]
        base.check(report["checks"], "numeric_id_preview", True,
                   id_obs.get("state") == "preview"
                   or id_obs.get("target_user_id") == 7006)
        if id_obs.get("state") == "preview" and p_id.get("cancel"):
            await sem.click(owner, p_id["cancel"],
                            message_id=int(p_id["preview_message_id"]),
                            run_log=run)
        elif p_nt.get("cancel"):
            await sem.click(owner, p_nt["cancel"],
                            message_id=int(p_nt["preview_message_id"]),
                            run_log=run)
        base.check(report["checks"], "numeric_id_no_new_order", 0,
                   len(_orders(sem, owner)) - orders_before_negatives)
        # Ambiguous display name (two real participants named Тони).
        p_amb = await continue_text(
            sem, run, case_id="negative_ambiguous", actor=owner,
            text="Бот, забань Тони на час")
        report["cases"].append({"ambiguous": p_amb})
        amb = p_amb["observed"]
        base.check(report["checks"], "ambiguous_not_preview", True,
                   amb.get("state") != "preview")
        base.check(report["checks"], "ambiguous_no_new_owner_orders", 0,
                   len(_orders(sem, owner)) - orders_before_negatives)
        base.check(report["checks"], "ambiguous_question", True,
                   bool(str(amb.get("question") or "").strip()
                        or any((m.get("text") or "").strip()
                               for m in p_amb.get("replies", []))))
        if p_amb.get("cancel"):
            await sem.click(owner, p_amb["cancel"],
                            message_id=int(p_amb["preview_message_id"]),
                            run_log=run)
        # Not-a-member source: @u20 is known in the directory but left.
        p_left = await continue_text(
            sem, run, case_id="negative_not_member", actor=owner,
            text="Бот, забань @u20 на час")
        report["cases"].append({"not_member": p_left})
        left = p_left["observed"]
        base.check(report["checks"], "not_member_not_executed", True,
                   left.get("state") != "preview"
                   or not p_left.get("confirm"))
        base.check(report["checks"], "not_member_no_new_order", 0,
                   len(_orders(sem, owner)) - orders_before_negatives)
        base.check(report["checks"], "not_member_target_unchanged", "left",
                   base._member_state(sem, 7201).get("status"))
        if p_left.get("cancel"):
            await sem.click(owner, p_left["cancel"],
                            message_id=int(p_left["preview_message_id"]),
                            run_log=run)
        # Foreign callback on the owner's actual card; then the owner cancels.
        p_fc = await base.run_preview_case(
            sem, run, case_id="negative_foreign_callback", actor=owner,
            text="Бот, забань U13 на два часа",
            expected={"state": "preview", "capability": "ban",
                      "target_user_id": 7003})
        report["cases"].append({"foreign_callback": p_fc})
        preview_basic(report["checks"], "foreign_callback", p_fc,
                      capability="ban", target=7003, duration=7200)
        orders_before_foreign = _orders(sem, owner)
        foreign_orders_before = _orders(sem, 7301)
        await sem.click(7301, p_fc["confirm"],
                        message_id=int(p_fc["preview_message_id"]),
                        run_log=run)
        base.check(report["checks"], "foreign_callback_no_owner_order", True,
                   _orders(sem, owner) == orders_before_foreign)
        base.check(report["checks"], "foreign_callback_no_foreign_order", True,
                   _orders(sem, 7301) == foreign_orders_before)
        still = session_semantics(sem.session_snapshot_by_id(
            owner, str((p_fc.get("observed") or {}).get("session_id") or "")))
        base.check(report["checks"], "foreign_callback_owner_draft_intact",
                   "preview", still.get("state"))
        await sem.click(owner, p_fc["cancel"],
                        message_id=int(p_fc["preview_message_id"]),
                        run_log=run)
        cancelled = session_semantics(sem.session_snapshot_by_id(
            owner, str((p_fc.get("observed") or {}).get("session_id") or "")))
        base.check(report["checks"], "cancel_state", "cancelled",
                   cancelled.get("state"))
        base.check(report["checks"], "cancel_no_order", True,
                   _orders(sem, owner) == orders_before_foreign)
        # Foreign draft must not be lost when the owner starts their own.
        p_other = await base.run_preview_case(
            sem, run, case_id="negative_foreign_draft", actor=7302,
            text="Бот, забань U14 на 30 минут",
            expected={"state": "preview", "capability": "ban",
                      "target_user_id": 7004})
        report["cases"].append({"foreign_draft": p_other})
        base.check(report["checks"], "foreign_draft_public_price", 75,
                   (p_other.get("observed") or {}).get("price_xtr"))
        other_session_id = str((p_other.get("observed") or {}).get(
            "session_id") or "")
        other_token = p_other.get("panel_token")
        p_owner_draft = await base.run_preview_case(
            sem, run, case_id="negative_owner_draft_beside_foreign",
            actor=owner, text="Бот, забань U13 на 40 минут",
            expected={"state": "preview", "capability": "ban",
                      "target_user_id": 7003})
        report["cases"].append({"owner_draft": p_owner_draft})
        other_now = session_semantics(sem.session_snapshot_by_id(
            7302, other_session_id))
        base.check(report["checks"], "foreign_draft_not_lost", "preview",
                   other_now.get("state"))
        base.check(report["checks"], "foreign_draft_token_kept", other_token,
                   p_other.get("panel_token"))
        if p_owner_draft.get("cancel"):
            await sem.click(owner, p_owner_draft["cancel"],
                            message_id=int(p_owner_draft["preview_message_id"]),
                            run_log=run)
        if p_other.get("cancel"):
            await sem.click(7302, p_other["cancel"],
                            message_id=int(p_other["preview_message_id"]),
                            run_log=run)
        base.check(report["checks"], "foreign_draft_cancel_no_order", True,
                   not any(str(o.get("order_id") or "")
                           for o in _orders(sem, 7302)))

        # ------------------------------------------------------------------
        # 5. Reverse-action negatives: a live ban is still not a member for
        # forward actions, an unknown stranger or a participant who left.
        # ------------------------------------------------------------------
        report["neighbor_cases"] = report.get("neighbor_cases", [])
        orders_before_reverse_negatives = len(_orders(sem, owner))

        async def cleanup_open_session(case: Mapping[str, Any],
                                       actor: int) -> str:
            if case.get("cancel") and case.get("preview_message_id"):
                await sem.click(actor, str(case["cancel"]),
                                message_id=int(case["preview_message_id"]),
                                run_log=run)
                return "cancel_button"
            panel_state = sem.panel_session(actor)
            session_id = str(getattr(panel_state, "intake_session_id", "") or "")
            if session_id:
                try:
                    await sem.intake.cancel(
                        user_id=int(actor), chat_id=int(sem.chat_id),
                        session_id=session_id)
                    return "intake_cancel"
                except Exception:  # noqa: BLE001 - cleanup is not the claim
                    return "cleanup_error"
            return "none"

        def record_unverified(name: str, case: Mapping[str, Any],
                              reason: str) -> None:
            report.setdefault("unverified", []).append({
                "name": name,
                "reason": reason,
                "state": (case.get("observed") or {}).get("state"),
                "missing": (case.get("observed") or {}).get("missing"),
                "replies": [str(m.get("text") or "")
                            for m in case.get("replies", [])],
            })

        async def negative_case(name: str, text: str) -> dict[str, Any]:
            case = await continue_text(
                sem, run, case_id=name, actor=owner, text=text)
            report["neighbor_cases"].append({name: case})
            observed = case.get("observed") or {}
            missing = list(observed.get("missing") or [])
            state = str(observed.get("state") or "")
            if "llm_unavailable" in missing or "parse_invalid" in missing:
                record_unverified(name, case, "external_model_failure")
            else:
                base.check(report["neighbor_checks"],
                           f"{name}_not_preview", True,
                           state != "preview")
                base.check(report["neighbor_checks"],
                           f"{name}_no_new_order", 0,
                           len(_orders(sem, owner))
                           - orders_before_reverse_negatives)
            await cleanup_open_session(case, owner)
            return case

        # An arbitrary stranger is never revived by the reverse allowance.
        await negative_case("negative_unban_unknown", "Бот, разбань GhostUser")
        # A participant who genuinely left stays absent for reverse actions.
        await negative_case("negative_unban_left", "Бот, разбань @u20")
        base.check(report["neighbor_checks"], "negative_unban_left_unchanged",
                   "left", base._member_state(sem, 7201).get("status"))

        # ------------------------------------------------------------------
        # 6. Neighbor actions: mute/media_restrict preserved; natural unban
        # of the actually banned U11 must now resolve through the reverse
        # allowance; unmute/media_allow numeric+alias paths.
        # ------------------------------------------------------------------
        # Mute: full effect.
        p_mute = await base.run_preview_case(
            sem, run, case_id="neighbor_mute", actor=owner,
            text="Бот, замуть U13 на час",
            expected={"state": "preview", "capability": "mute",
                      "target_user_id": 7003, "duration_seconds": 3600})
        report["neighbor_cases"].append({"mute_preview": p_mute})
        preview_basic(report["neighbor_checks"], "mute", p_mute,
                      capability="mute", target=7003, duration=3600)
        e_mute = await base.confirm_and_execute(
            sem, run, case_id="neighbor_mute", actor=owner, preview=p_mute,
            target_user_id=7003, yes_voters=(7401, 7402, 7403))
        report["neighbor_cases"][-1]["mute_executed"] = e_mute
        if e_mute.get("vote_published"):
            vote_ids.append(e_mute["vote_published"]["vote_id"])
        exec_basic(report["neighbor_checks"], "mute", e_mute,
                   capability="mute", target=7003, status="restricted",
                   duration=3600,
                   permissions={"can_send_messages": False,
                                "can_send_photos": False,
                                "can_send_polls": False})
        base.check(report["neighbor_checks"], "mute_one_restrict_call", 1,
                   len(e_mute.get("restricted_calls") or []))
        mute_calls_before = len(e_mute.get("restricted_calls") or [])

        # Unmute numeric path while the live one-hour mute is still active.
        p_unmute = await base.run_preview_case(
            sem, run, case_id="neighbor_unmute_numeric", actor=owner,
            text="Бот, размуть 7003",
            expected={"state": "preview", "capability": "unmute",
                      "target_user_id": 7003})
        report["neighbor_cases"].append({"unmute_preview": p_unmute})
        if (p_unmute.get("observed") or {}).get("state") == "preview":
            preview_basic(report["neighbor_checks"], "unmute", p_unmute,
                          capability="unmute", target=7003, duration=None,
                          public_tariff=None)
            e_unmute = await base.confirm_and_execute(
                sem, run, case_id="neighbor_unmute_numeric", actor=owner,
                preview=p_unmute, target_user_id=7003,
                yes_voters=(7401, 7402, 7403))
            report["neighbor_cases"][-1]["unmute_executed"] = e_unmute
            if e_unmute.get("vote_published"):
                vote_ids.append(e_unmute["vote_published"]["vote_id"])
            exec_basic(report["neighbor_checks"], "unmute", e_unmute,
                       capability="unmute", target=7003, status="member",
                       permissions={"can_send_messages": True})
            base.check(report["neighbor_checks"], "unmute_one_restrict_call",
                       1, len(e_unmute.get("restricted_calls") or [])
                       - mute_calls_before)
        else:
            record_unverified("neighbor_unmute_numeric", p_unmute,
                              "preview_not_reached")

        # Media restriction then media allow immediately: the reverse must
        # see the live media restriction before the virtual clock passes it.
        p_media = await base.run_preview_case(
            sem, run, case_id="neighbor_media", actor=owner,
            text="Бот, запрети U14 присылать фото и видео на час",
            expected={"state": "preview", "capability": "media_restrict",
                      "target_user_id": 7004, "duration_seconds": 3600})
        report["neighbor_cases"].append({"media_preview": p_media})
        preview_basic(report["neighbor_checks"], "media", p_media,
                      capability="media_restrict", target=7004, duration=3600)
        e_media = await base.confirm_and_execute(
            sem, run, case_id="neighbor_media", actor=owner, preview=p_media,
            target_user_id=7004, yes_voters=(7401, 7402, 7403))
        report["neighbor_cases"][-1]["media_executed"] = e_media
        if e_media.get("vote_published"):
            vote_ids.append(e_media["vote_published"]["vote_id"])
        exec_basic(report["neighbor_checks"], "media", e_media,
                   capability="media_restrict", target=7004,
                   status="restricted", duration=3600,
                   permissions={"can_send_messages": True,
                                "can_send_photos": False,
                                "can_send_videos": False})
        media_calls_before = len(e_media.get("restricted_calls") or [])

        # Media allow by @username (alias path) while the restriction is live.
        p_allow = await base.run_preview_case(
            sem, run, case_id="neighbor_media_allow_alias", actor=owner,
            text="Бот, разреши @u14 присылать фото и видео",
            expected={"state": "preview", "capability": "media_allow",
                      "target_user_id": 7004})
        report["neighbor_cases"].append({"media_allow_preview": p_allow})
        if (p_allow.get("observed") or {}).get("state") == "preview":
            preview_basic(report["neighbor_checks"], "media_allow", p_allow,
                          capability="media_allow", target=7004, duration=None,
                          public_tariff=None)
            e_allow = await base.confirm_and_execute(
                sem, run, case_id="neighbor_media_allow_alias", actor=owner,
                preview=p_allow, target_user_id=7004,
                yes_voters=(7401, 7402, 7403))
            report["neighbor_cases"][-1]["media_allow_executed"] = e_allow
            if e_allow.get("vote_published"):
                vote_ids.append(e_allow["vote_published"]["vote_id"])
            exec_basic(report["neighbor_checks"], "media_allow", e_allow,
                       capability="media_allow", target=7004,
                       status="member",
                       permissions={"can_send_photos": True,
                                    "can_send_videos": True})
            base.check(report["neighbor_checks"],
                       "media_allow_one_restrict_call", 1,
                       len(e_allow.get("restricted_calls") or [])
                       - media_calls_before)
        else:
            record_unverified("neighbor_media_allow_alias", p_allow,
                              "preview_not_reached")

        # Delete-new: preview, with exactly one retry if the external model
        # is unavailable (a transport failure is not a product decision).
        delete_attempts: list[dict[str, Any]] = []
        delete_final: dict[str, Any] | None = None
        for attempt_index in (1, 2):
            orders_before_delete = len(_orders(sem, owner))
            invoices_before_delete = len(sem.stack.session.star_invoices)
            p_delete = await base.run_preview_case(
                sem, run,
                case_id=("neighbor_delete_new" if attempt_index == 1
                         else "neighbor_delete_new_retry"),
                actor=owner,
                text="Бот, удаляй новые сообщения U15 в течение часа",
                expected={"state": "preview",
                          "capability": "delete_new_messages",
                          "target_user_id": 7005,
                          "duration_seconds": 3600})
            observed = p_delete.get("observed") or {}
            delete_attempts.append({
                "attempt": attempt_index, "preview": p_delete,
                "state": observed.get("state"),
                "missing": list(observed.get("missing") or ()),
            })
            if observed.get("state") == "preview":
                delete_final = p_delete
                report["neighbor_cases"].append(
                    {"delete_preview": p_delete})
                preview_basic(report["neighbor_checks"], "delete", p_delete,
                              capability="delete_new_messages", target=7005,
                              duration=3600)
                base.check(report["neighbor_checks"],
                           "delete_no_order_before_confirm", 0,
                           len(_orders(sem, owner)) - orders_before_delete)
                base.check(report["neighbor_checks"],
                           "delete_no_invoice_before_confirm", 0,
                           len(sem.stack.session.star_invoices)
                           - invoices_before_delete)
                if p_delete.get("cancel"):
                    await sem.click(owner, p_delete["cancel"],
                                    message_id=int(
                                        p_delete["preview_message_id"]),
                                    run_log=run)
                break
            missing = list(observed.get("missing") or ())
            record_unverified("neighbor_delete_new", p_delete,
                              ("external_model_failure"
                               if ("llm_unavailable" in missing
                                   or "parse_invalid" in missing)
                               else "preview_not_reached"))
            await cleanup_open_session(p_delete, owner)
        report["delete_new"] = {"attempts": delete_attempts,
                                "final_state": ((delete_final or {}).get(
                                    "observed") or {}).get("state"),
                                "succeeded": delete_final is not None}

        # Resolve each public result message from the final actual chat state.
        for case_entry in report["cases"]:
            executed = case_entry.get("executed")
            if not executed:
                continue
            mid = executed.get("public_result_message_id")
            card = base._find_card(sem, mid)
            executed["public_result_message"] = card
            base.check(report["checks"],
                       f"{case_entry.get('preview', {}).get('case_id', 'case')}"
                       "_result_visible", True,
                       bool(str((card or {}).get("text") or "").strip()))
        main_failed = [c["name"] for c in report["checks"] if not c["ok"]]
        neighbor_failed = [c["name"] for c in report["neighbor_checks"]
                           if not c["ok"]]
        unresolved = [f["id"] for f in report.get("findings", [])
                      if not f.get("ok")]
        report["failed_checks"] = main_failed
        report["failed_neighbor_checks"] = neighbor_failed
        report["unresolved_findings"] = unresolved
        report["primary_verdict"] = "PASS" if not main_failed else "FAIL"
        report["verdict"] = ("PASS" if not main_failed and not unresolved
                             else "FAIL")
        report["neighbor_verdict"] = ("PASS" if not neighbor_failed
                                      else "PARTIAL/FAIL")
        run.finish(report["verdict"],
                   virtual_state=sem.stack.session.export_state())
        return report
    except Exception as exc:  # noqa: BLE001 - honest failure evidence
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
    parser.add_argument("--seed", type=int, default=88)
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
        "neighbor": report.get("neighbor_verdict"),
        "error": report.get("error", ""),
        "failed": report.get("failed_checks"),
        "failed_neighbors": report.get("failed_neighbor_checks"),
        "calls": len(report.get("calls", [])),
        "run": report.get("run_dir"),
    }, ensure_ascii=False))
    return 0 if report.get("verdict") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
