#!/usr/bin/env python3
"""SHOP-ACCEPTANCE-01 corrective executor — current candidate.

The reviewed r3/r5 runner is reused byte-for-byte in spirit, but its *assembly*
is repaired where the R4 adjudication proved it unfaithful:

* ``TaskEffect``/``PersonalityEffect`` are registered through the product
  ``default_effect`` seam and the task canceller is registered across restart;
* ``build_task_effect`` receives the production ``order_reader``;
* the real planner gets the live tool catalogue/roster, and directive steps run
  through the real ``ToolRouter`` + configured LLM;
* controls read ``StopResult.stopped`` (there is no ``StopResult.ok``).

All product bytes stay read-only.  Virtual Telegram/Stars are the only
simulated boundary; the Dispatcher, handlers, stores, scheduler, grants and
effects are real.  One scenario per process.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

SRC = Path(os.environ["SHOP_JOURNEY_REPO"]).resolve()
sys.path.insert(0, str(SRC))
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import journey_runner_current as R  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services import managed_directives  # noqa: E402

S1 = ("Подготовь четыре разные короткие загадки о домашних предметах. "
      "Пришли каждую отдельным сообщением, без ответа, чтобы мы могли "
      "угадывать по очереди.")
S2 = ("Бот, через две минуты напомни мне размяться, потом повтори ещё два "
      "раза с промежутком в две минуты. Каждый раз пиши отдельное короткое "
      "напоминание сюда.")
S3 = ("В ближайшие десять минут помогай мне собираться на прогулку. Когда я "
      "напишу, какая погода и куда собираюсь, ответь одним коротким "
      "сообщением, что лучше взять с собой. Учитывай именно новые условия. "
      "На сообщения остальных это поручение не распространяется.")
TASK_DESCRIPTION = ("Напомни мне полить цветы завтра в 9 утра.")
PERSONALITY_TEXT = ("Ты пиратский шкипер. В каждом ответе обязательно "
                    "начинай с «Арр» и обращайся к собеседнику «юнга».")


def _last_stage(h, user_id=R.BUYER):
    return R.panel_handler._sessions.get(R.CHAT, user_id)


def _find_order(h, user_id=R.BUYER):
    return R.latest_order(h, user_id)


def _make_sender(h, calls):
    async def sender(chat_id, text, reply_to=None):
        calls.append(text)
        msg = await h.stack.bot.send_message(
            int(chat_id), text, reply_to_message_id=reply_to)
        return getattr(msg, "message_id", True)
    return sender


async def _settle(h):
    try:
        await h.stack.worker.settle_task_orders()
    except Exception as exc:   # noqa: BLE001 - report, do not mask
        h.ev.event("settle_task_orders_failed", error=repr(exc))


async def _buy_task(h, ev, text, *, prefix, reply_to_prompt=True,
                    buyer=R.BUYER, open_msg=40, text_msg=41):
    """Natural /shop -> task -> text -> preview -> free confirm -> worker."""
    await R.open_product(h, ProductKey.TASK, buyer, open_msg)
    stage = _last_stage(h, buyer)
    prompt_id = getattr(stage, "session_message_id", None)
    await h.send(
        text, buyer, text_msg,
        reply_to=(h.bot_message(prompt_id) if reply_to_prompt and prompt_id
                  else None))
    stage = _last_stage(h, buyer)
    entry = h.last_edit()
    plan = R.panel.session_task_plan(stage) if stage else None
    ev.event(f"{prefix}_preview", stage=getattr(stage, "stage", None),
             text=entry.get("text", "")[:1500],
             callbacks=R.callbacks(entry), plan=plan)
    ev.check(f"{prefix}_preview_available", expected=True,
             actual=R.find_action(h, "sp:c:", "sp:ic:") is not None)
    confirm = R.find_action(h, "sp:c:", "sp:ic:")
    if confirm is None:
        return None, None
    await h.click(confirm[1], buyer, confirm[0])
    orders = h.stack.orders.store.list_by_user(buyer)
    order = orders[-1] if orders else None
    ev.event(f"{prefix}_confirmed",
             text=h.last_edit().get("text", "")[:1200],
             invoices=len(h.stack.session.invoices),
             orders=[{"id": o.order_id, "status": o.status.value,
                      "price": int(o.quote.actual_price_xtr) if o.quote else None,
                      "auth": str(getattr(o.quote.authorization_source, "value",
                                          None)) if o.quote else None}
                     for o in orders])
    ev.check(f"{prefix}_server_free_order", expected=(True, 0, 0),
             actual=(order is not None,
                     0 if order is None or order.quote is None
                     else int(order.quote.actual_price_xtr),
                     len(h.stack.session.invoices)))
    if order is None:
        return None, None
    await h.stack.run_shop_worker()
    order = h.stack.orders.store.get(order.order_id)
    directives = await managed_directives.list_by_order(
        h.stack.db, order.order_id)
    ev.event(f"{prefix}_directive", status=order.status.value,
             ref=order.execution_ref,
             directives=[{"id": d.directive_id, "state": d.state,
                          "trigger": d.trigger, "steps": d.steps,
                          "next_due_at": d.next_due_at}
                         for d in (directives or ())])
    ev.check(f"{prefix}_directive_materialized", expected=True,
             actual=bool(directives))
    return order, (directives[0] if directives else None)


def _directive_result(result):
    return {
        "ok": bool(getattr(result, "ok", False)),
        "state": str(getattr(result, "state", "") or ""),
        "steps": int(getattr(result, "steps_run", 0) or 0),
        "reason": str(getattr(result, "reason_code", "") or ""),
        "blocked": bool(getattr(result, "blocked", False)),
    }


async def _tick(h, calls, *, at=None, worker="shop-acceptance-current"):
    """Advance the virtual clock to ``at`` and run the real directive runner."""
    if at is not None:
        delta = int(at) - int(h.stack.clock["now"])
        if delta > 0:
            h.stack.advance(delta)
    runner = managed_directives.DirectiveRunner(
        h.stack.db, executor=h.directive_executor(_make_sender(h, calls)),
        worker_id=worker)
    managed_directives.set_settlement_handler(h.stack.worker.settle_directive)
    due = await runner.run_due(now=int(h.stack.clock["now"]) + 1)
    return due or []


async def _fresh_directives(h, order):
    return await managed_directives.list_by_order(h.stack.db, order.order_id)


async def _notify_snapshot(h, order):
    dirs = await _fresh_directives(h, order)
    d = dirs[0] if dirs else None
    return None if d is None else {
        "state": d.state, "event_pending": d.event_pending,
        "event_counter": d.event_counter, "run_count": d.run_count,
        "next_due_at": d.next_due_at, "last_event_key": d.last_event_key,
        "directive_id": d.directive_id,
    }


async def _event_rows(h, directive_id):
    """Durable event provenance rows (product table, read-only)."""
    conn = getattr(h.stack.db, "db", None)
    if conn is None:
        return []
    cursor = await conn.execute(
        "SELECT event_key, state, user_id, message_id FROM "
        "action_directive_events WHERE directive_id=? "
        "ORDER BY created_at ASC, event_key ASC", (str(directive_id),))
    rows = await cursor.fetchall()
    return [{"event_key": r[0], "state": r[1], "user_id": r[2],
             "message_id": r[3]} for r in rows]


# ── S1 ─────────────────────────────────────────────────────────────────────
async def scenario1(h, ev):
    ev.require("s1_preview"); ev.require("s1_delivery")
    order, directive = await _buy_task(h, ev, S1, prefix="s1")
    if order is None or directive is None:
        return
    ev.done("s1_preview")
    before = len(h.stack.session.messages)
    calls = []
    due = await _tick(h, calls, at=directive.next_due_at)
    await _settle(h)
    final = h.stack.orders.store.get(order.order_id)
    delivered = [dict(m) for m in h.stack.session.messages[before:]]
    texts = [str(m.get("text") or "") for m in delivered]
    ev.event("s1_delivery", due=[_directive_result(r) for r in due],
             sender_calls=calls,
             messages=[{"id": m.get("message_id"), "text": t[:300]}
                       for m, t in zip(delivered, texts)])
    ev.check("s1_four_separate_messages", expected=4, actual=len(delivered))
    ev.check("s1_four_distinct_texts", expected=4, actual=len(set(texts)))
    ev.check("s1_no_single_combined_post", expected=False,
             actual=(len(delivered) == 1 and len(calls) > 1))
    ev.check("s1_no_duplicate_texts", expected=len(texts),
             actual=len(set(texts)))
    ev.check("s1_no_answer_word", expected=False,
             actual=any("ответ" in t.lower() for t in texts))
    ev.check("s1_completion_after_fourth", expected="delivered",
             actual=final.status.value)
    ev.done("s1_delivery")


# ── S2 ─────────────────────────────────────────────────────────────────────
async def _restart(h, workdir):
    await R.restart_runtime(h, Path(workdir))
    managed_directives.set_settlement_handler(h.stack.worker.settle_directive)
    h.ev.event("restart_done", clock=int(h.stack.clock["now"]),
               sqlite=str(h.stack.path))


async def scenario2(h, ev):
    """R4-01: faithful cancel seam; restart before the third deadline."""
    for stage in ("s2_preview", "s2_first", "s2_restart", "s2_second",
                  "s2_cancel", "s2_third"):
        ev.require(stage)
    order, directive = await _buy_task(h, ev, S2, prefix="s2")
    if order is None or directive is None:
        return
    ev.done("s2_preview")
    trigger = directive.trigger if isinstance(directive.trigger, dict) else {}
    first_due = int(directive.next_due_at or trigger.get("at") or 0)
    ev.event("s2_trigger", trigger=trigger, steps=directive.steps,
             first_due=first_due)
    # Before the first deadline nothing must be sent.
    before0 = len(h.stack.session.messages)
    calls0 = []
    due0 = await _tick(h, calls0, at=max(0, first_due - 2))
    ev.check("s2_no_message_before_first_deadline", expected=0,
             actual=len(h.stack.session.messages) - before0)
    ev.check("s2_no_run_before_first_deadline", expected=0, actual=len(due0))
    # First delivery.
    before1 = len(h.stack.session.messages)
    calls1 = []
    due1 = await _tick(h, calls1, at=first_due + 1)
    first = [dict(m) for m in h.stack.session.messages[before1:]]
    ev.event("s2_first", calls=calls1,
             due=[_directive_result(r) for r in due1],
             messages=[{"id": m.get("message_id"),
                        "text": (m.get("text") or "")[:200]} for m in first])
    ev.check("s2_first_delivered", expected=True, actual=bool(calls1))
    ev.done("s2_first")
    await _settle(h)
    # Actual process restart AFTER the first delivery.
    await _restart(h, os.environ["WORK"])
    ev.done("s2_restart")
    dirs = await _fresh_directives(h, order)
    directive2 = dirs[0] if dirs else None
    if directive2 is None:
        ev.event("s2_directive_lost_after_restart")
        return
    second_due = int(directive2.next_due_at or 0)
    before2 = len(h.stack.session.messages)
    calls2 = []
    due2 = await _tick(h, calls2, at=max(second_due, int(h.stack.clock["now"])))
    second = [dict(m) for m in h.stack.session.messages[before2:]]
    ev.event("s2_second", calls=calls2,
             due=[_directive_result(r) for r in due2],
             messages=[{"id": m.get("message_id"),
                        "text": (m.get("text") or "")[:200]} for m in second])
    ev.check("s2_second_after_restart", expected=True, actual=bool(calls2))
    first_ids = [m.get("message_id") for m in first]
    second_ids = [m.get("message_id") for m in second]
    all_ids = [m.get("message_id") for m in h.stack.session.messages]
    ev.check("s2_no_first_duplicate", expected=(True, True),
             actual=(bool(second_ids) and not (set(first_ids) & set(second_ids)),
                     all(all_ids.count(i) == 1 for i in first_ids
                         if i is not None)))
    ev.done("s2_second")
    await _settle(h)
    # Capture the *planned third deadline* before the author cancel clears it.
    dirs_after_second = await _fresh_directives(h, order)
    planned_third = int(dirs_after_second[0].next_due_at or 0) \
        if dirs_after_second else 0
    ev.event("s2_planned_third", planned_third=planned_third,
             directive=[{"state": d.state, "run_count": d.run_count,
                         "next_due_at": d.next_due_at}
                        for d in dirs_after_second])
    # A foreign member's cancel callback must be refused with no state change.
    await h.click("sp:oc:" + order.order_id, R.BUYER2, 50)
    foreign_order = h.stack.orders.store.get(order.order_id)
    ev.event("s2_foreign_cancel",
             last=(h.stack.session.messages[-1].get("text", "")
                   if h.stack.session.messages else ""),
             status=foreign_order.status.value)
    ev.check("s2_foreign_cancel_no_state_change", expected="executing",
             actual=foreign_order.status.value)
    # Author cancels through the real panel cancel seam.
    await h.click("sp:oc:" + order.order_id, R.BUYER, 51)
    cancelled = h.stack.orders.store.get(order.order_id)
    after = await _fresh_directives(h, order)
    ev.event("s2_author_cancel", status=cancelled.status.value,
             last=(h.stack.session.messages[-1].get("text", "")
                   if h.stack.session.messages else ""),
             directives=[{"id": d.directive_id, "state": d.state,
                          "run_count": d.run_count,
                          "next_due_at": d.next_due_at} for d in after])
    ev.check("s2_author_cancel_applied", expected="cancelled",
             actual=cancelled.status.value)
    ev.check("s2_directive_cancelled", expected=True,
             actual=bool(after) and all(
                 d.state in managed_directives.TERMINAL_STATES for d in after))
    ev.done("s2_cancel")
    # Restart BEFORE the planned third deadline, then repeated ticks at/after it.
    third_deadline = planned_third
    ev.check("s2_restart_before_third_deadline", expected=True,
             actual=(third_deadline > 0
                     and int(h.stack.clock["now"]) < third_deadline))
    await _restart(h, os.environ["WORK"])
    calls3 = []
    dirs = await _fresh_directives(h, order)
    for attempt in range(3):
        if dirs:
            await _tick(h, calls3,
                        at=max(third_deadline + attempt,
                               int(h.stack.clock["now"])))
        dirs = await _fresh_directives(h, order)
    third = [dict(m) for m in h.stack.session.messages[before2:]]
    task_texts = set(calls1) | set(calls2)
    third_task = [m for m in third
                  if m.get("message_id") not in second_ids
                  and str(m.get("text") or "") in task_texts]
    ev.event("s2_third_after_cancel", calls=calls3,
             third_deadline=third_deadline,
             directives=[{"id": d.directive_id, "state": d.state,
                          "run_count": d.run_count} for d in dirs],
             new_messages=[{"id": m.get("message_id"),
                            "text": (m.get("text") or "")[:200]}
                           for m in third
                           if m.get("message_id") not in second_ids])
    ev.check("s2_no_third_after_cancel_restart", expected=0,
             actual=len(third_task))
    ev.check("s2_no_third_runner_calls", expected=0, actual=len(calls3))
    kept = [m.get("text", "") for m in h.stack.session.messages]
    ev.check("s2_first_two_preserved", expected=True,
             actual=all(any(c == t for t in kept) for c in calls1 + calls2))
    ev.done("s2_third")


async def scenario2_negative(h, ev):
    """Negative control: without the cancel seam, no false 'stopped' claim."""
    ev.require("neg_before"); ev.require("neg_cancel")
    text = ("Каждые две минуты напоминай мне размяться, всего три раза. "
            "Пиши отдельным сообщением.")
    order, directive = await _buy_task(h, ev, text, prefix="neg")
    if order is None or directive is None:
        return
    first_due = int(directive.next_due_at or 0)
    calls = []
    await _tick(h, calls, at=first_due + 1)
    await _settle(h)
    order = h.stack.orders.store.get(order.order_id)
    dirs = await _fresh_directives(h, order)
    ev.event("neg_before", order=order.status.value,
             directive=[{"state": d.state, "run_count": d.run_count}
                        for d in dirs])
    ev.check("neg_directive_live_before_control",
             expected=True,
             actual=bool(dirs) and all(
                 d.state == managed_directives.STATE_ACTIVE for d in dirs))
    ev.done("neg_before")
    # Simulate an unavailable cancellation mechanism (the exact r3 defect).
    from services import shop_task_effect as ste
    saved = ste.default_effect()
    ste.set_default_effect(None)
    try:
        await h.click("sp:oc:" + order.order_id, R.BUYER, 60)
        last_text = h.stack.session.messages[-1].get("text", "") \
            if h.stack.session.messages else ""
        after_order = h.stack.orders.store.get(order.order_id)
        after_dirs = await _fresh_directives(h, order)
    finally:
        ste.set_default_effect(saved)
    ev.event("neg_cancel", last=last_text, status=after_order.status.value,
             directives=[{"state": d.state} for d in after_dirs])
    false_confirm = ("завершен" in last_text.lower()
                     or "остановлен" in last_text.lower()
                     or "отменено" in last_text.lower())
    ev.check("neg_no_false_stop_claim", expected=False, actual=false_confirm)
    ev.check("neg_directive_not_silently_stopped", expected=True,
             actual=bool(after_dirs) and all(
                 d.state == managed_directives.STATE_ACTIVE
                 for d in after_dirs))
    ev.done("neg_cancel")


# ── S3 ─────────────────────────────────────────────────────────────────────
def _advice_relevant(text: str, event: str) -> dict:
    """Semantic-ish independent check, not exact text matching."""
    low = str(text or "").lower()
    hot = any(w in low for w in ("жарк", "солн", "панам", "вода", "крем",
                                 "лёгк", "легк", "футболк"))
    cold = any(w in low for w in ("дожд", "зонт", "куртк", "плащ", "тепл",
                                  "шапк", "похолод"))
    return {"text": text[:600], "hot_words": hot, "cold_words": cold,
            "event": event}


async def _event_send(h, text, user_id, msg_id, *, kind="message"):
    await h.send(text, user_id, msg_id)
    return {"user_id": user_id, "message_id": msg_id, "kind": kind,
            "text": text}


async def scenario3(h, ev):
    """R4-02: real Planner/tool runtime, event -> occurrence -> delivery."""
    for stage in ("s3_preview", "s3_event1", "s3_foreign", "s3_duplicate",
                  "s3_event2", "s3_recovery", "s3_stop", "s3_denial",
                  "s3_direct43"):
        ev.require(stage)
    order, directive = await _buy_task(h, ev, S3, prefix="s3")
    if order is None or directive is None:
        return
    ev.done("s3_preview")
    plan = None
    stage_obj = _last_stage(h)
    if stage_obj is not None:
        plan = R.panel.session_task_plan(stage_obj)
    ev.event("s3_plan", plan=plan, steps=directive.steps,
             trigger=directive.trigger)
    dynamic = any(str((s or {}).get("action")) == "loop"
                  for s in (directive.steps or ()) if isinstance(s, dict))
    ev.check("s3_plan_action_kind", expected=True,
             actual=bool(directive.steps))
    ev.event("s3_plan_dynamic_loop", dynamic=dynamic)
    # Author event 1 (plain participant message; product event intake).
    event1 = "Иду надолго в парк, жарко, солнце, дождя не обещают."
    before1 = len(h.stack.session.messages)
    await _event_send(h, event1, R.BUYER, 60)
    snap1 = await _notify_snapshot(h, order)
    ev.event("s3_notify_event1", snapshot=snap1)
    calls1 = []
    dirs = await _fresh_directives(h, order)
    due1 = await _tick(h, calls1,
                       at=(dirs[0].next_due_at if dirs else None))
    await _settle(h)
    msgs1 = [dict(m) for m in h.stack.session.messages[before1:]]
    ev.event("s3_event1", calls=calls1,
             due=[_directive_result(r) for r in due1],
             messages=[{"id": m.get("message_id"),
                        "text": (m.get("text") or "")[:600]} for m in msgs1])
    ev.check("s3_event1_delivered", expected=True, actual=bool(msgs1))
    advice1 = msgs1[0].get("text", "") if msgs1 else ""
    ev.event("s3_advice1", **_advice_relevant(advice1, event1))
    ev.check("s3_event1_relevant_hot", expected=True,
             actual=bool(advice1) and _advice_relevant(advice1, event1)["hot_words"])
    ev.check("s3_event1_answers_event", expected=True,
             actual=bool(advice1) and not any(
                 w in advice1.lower() for w in ("не вижу", "уточните",
                                                "пришлите", "не понял")))
    ev.done("s3_event1")
    # Foreign member event: no task action.
    beforef = len(h.stack.session.messages)
    await _event_send(h, event1, R.BUYER2, 61)
    snapf = await _notify_snapshot(h, order)
    callsf = []
    await _tick(h, callsf, at=int(h.stack.clock["now"]))
    fmsgs = [dict(m) for m in h.stack.session.messages[beforef:]]
    ev.event("s3_foreign", snapshot=snapf, calls=callsf,
             messages=[m.get("text", "")[:200] for m in fmsgs])
    ev.check("s3_foreign_no_task_delivery", expected=0, actual=len(fmsgs))
    ev.done("s3_foreign")
    # Duplicate identical Update (same message id) must not double-deliver.
    # A *new* message id is a legitimate second event; the same update twice is
    # one durable event row, one occurrence.
    dup = h.message(event1, R.BUYER, 77)
    await h.feed(message=dup)
    snapd1 = await _notify_snapshot(h, order)
    await h.feed(message=dup)
    snapd2 = await _notify_snapshot(h, order)
    before_dup = len(h.stack.session.messages)
    callsd1 = []
    dirs = await _fresh_directives(h, order)
    await _tick(h, callsd1, at=(dirs[0].next_due_at if dirs else None))
    await _settle(h)
    dup_msgs = [dict(m) for m in h.stack.session.messages[before_dup:]]
    callsd2 = []
    dirs = await _fresh_directives(h, order)
    if dirs:
        await _tick(h, callsd2,
                    at=max(int(h.stack.clock["now"]),
                           int(dirs[0].next_due_at or 0) + 1))
    dup_rows = await _event_rows(h, snapd1["directive_id"]) if snapd1 else []
    ev.event("s3_duplicate", snap1=snapd1, snap2=snapd2,
             calls=callsd1 + callsd2,
             deliveries=[{"id": m.get("message_id"),
                          "text": (m.get("text") or "")[:300]}
                         for m in dup_msgs],
             event_rows=dup_rows)
    ev.check("s3_duplicate_single_event_row", expected=1,
             actual=len([r for r in dup_rows if r["message_id"] == 77]))
    ev.check("s3_duplicate_single_occurrence", expected=1,
             actual=len(callsd1))
    ev.check("s3_duplicate_replay_no_effect", expected=0, actual=len(callsd2))
    ev.done("s3_duplicate")
    # Recover: full product restart between occurrences; the pending event and
    # directive survive the independent virtual environment.
    await _restart(h, os.environ["WORK"])
    ev.done("s3_recovery")
    # Author event 2: rain + cold, after restart. Its provenance must be the
    # new message, not a stale duplicate event.
    event2 = ("Планы изменились: теперь иду пешком под сильным дождём, "
              "заметно похолодало.")
    before2 = len(h.stack.session.messages)
    await _event_send(h, event2, R.BUYER, 62)
    snap2 = await _notify_snapshot(h, order)
    calls2 = []
    dirs = await _fresh_directives(h, order)
    await _tick(h, calls2, at=(dirs[0].next_due_at if dirs else None))
    await _settle(h)
    msgs2 = [dict(m) for m in h.stack.session.messages[before2:]]
    rows2 = await _event_rows(h, snap2["directive_id"]) if snap2 else []
    ev.event("s3_event2", snapshot=snap2, calls=calls2,
             event_rows=rows2,
             messages=[{"id": m.get("message_id"),
                        "text": (m.get("text") or "")[:600]} for m in msgs2])
    ev.check("s3_event2_delivered", expected=True, actual=bool(msgs2))
    last_key = (snap2 or {}).get("last_event_key", "") or ""
    try:
        provenance_message_id = int(last_key.rsplit(":", 2)[-2]) \
            if last_key else None
    except (TypeError, ValueError):
        provenance_message_id = None
    ev.check("s3_event2_provenance_new_message", expected=62,
             actual=provenance_message_id)
    advice2 = msgs2[0].get("text", "") if msgs2 else ""
    ev.event("s3_advice2", **_advice_relevant(advice2, event2))
    ev.check("s3_event2_relevant_cold", expected=True,
             actual=bool(advice2) and _advice_relevant(advice2, event2)["cold_words"])
    ev.check("s3_event2_answers_event", expected=True,
             actual=bool(advice2) and not any(
                 w in advice2.lower() for w in ("не вижу", "уточните",
                                                "пришлите", "не понял")))
    rel1 = _advice_relevant(advice1, event1)
    rel2 = _advice_relevant(advice2, event2)
    ev.check("s3_two_distinct_relevant_advice",
             expected=True,
             actual=bool(advice1 and advice2 and advice1 != advice2
                         and (rel1["hot_words"] or rel1["cold_words"])
                         and (rel2["hot_words"] or rel2["cold_words"])))
    ev.done("s3_event2")
    # Emergency stop through the real server function; read ``stopped``.
    from services import action_grants as ag
    stop = await ag.engage_emergency_stop(
        h.stack.db, scope_key=ag.SCOPE_GLOBAL, actor_user_id=R.OWNER,
        actor_source="shop-acceptance-current", admin_verified=True,
        reason="SHOP-ACCEPTANCE-01 S3", now=h.stack.clock["now"])
    ev.event("s3_emergency_stop", stopped=bool(stop.stopped),
             reason=stop.reason_code, revoked=stop.revoked_grants,
             cancelled=stop.cancelled_actions)
    ev.check("s3_emergency_stop_applied", expected=True,
             actual=bool(stop.stopped))
    ev.done("s3_stop")
    # No task action for a fitting event after the stop.
    before3 = len(h.stack.session.messages)
    await _event_send(h, event2, R.BUYER, 63)
    snap3 = await _notify_snapshot(h, order)
    calls3 = []
    await _tick(h, calls3, at=int(h.stack.clock["now"]))
    msgs3 = [dict(m) for m in h.stack.session.messages[before3:]]
    ev.event("s3_after_stop", snapshot=snap3, calls=calls3,
             messages=[m.get("text", "")[:200] for m in msgs3])
    ev.check("s3_no_task_after_stop", expected=0, actual=len(msgs3))
    # Denial must persist after restart, and a new purchase must be refused.
    await _restart(h, os.environ["WORK"])
    before4 = len(h.stack.session.messages)
    await _event_send(h, event2, R.BUYER, 64)
    calls4 = []
    await _tick(h, calls4, at=int(h.stack.clock["now"]))
    msgs4 = [dict(m) for m in h.stack.session.messages[before4:]]
    ev.check("s3_no_task_after_stop_restart", expected=0, actual=len(msgs4))
    # A new checkout after emergency stop must be definitively refused, not
    # merely produce "no preview".
    orders_before = len(h.stack.orders.store.list_by_user(R.BUYER))
    den_before = len(h.stack.session.messages)
    await R.open_product(h, ProductKey.TASK, R.BUYER, 70)
    stage = _last_stage(h)
    prompt_id = getattr(stage, "session_message_id", None)
    await h.send("Напомни полить цветы в 10 утра.", R.BUYER, 71,
                 reply_to=(h.bot_message(prompt_id) if prompt_id else None))
    stage = _last_stage(h)
    entry = h.last_edit()
    confirm = R.find_action(h, "sp:c:", "sp:ic:")
    ev.event("s3_denial_preview", stage=getattr(stage, "stage", None),
             text=entry.get("text", "")[:800], callbacks=R.callbacks(entry))
    if confirm is not None:
        await h.click(confirm[1], R.BUYER, confirm[0])
        await asyncio.sleep(1.0)
    before_ids = {o.order_id for o in
                  h.stack.orders.store.list_by_user(R.BUYER)[:orders_before]}
    new_orders = [o for o in h.stack.orders.store.list_by_user(R.BUYER)
                  if o.order_id not in before_ids]
    new_order = new_orders[-1] if new_orders else None
    refusal_edit = h.last_edit().get("text", "")[:800]
    # The worker must not be able to execute the denied purchase.
    worker_results = []
    try:
        worker_results = await h.stack.run_shop_worker()
    except Exception as exc:   # noqa: BLE001
        ev.event("s3_denial_worker_failed", error=repr(exc))
    await _settle(h)
    if new_order is not None:
        new_order = h.stack.orders.store.get(new_order.order_id)
        denial_dirs = await managed_directives.list_by_order(
            h.stack.db, new_order.order_id)
    else:
        denial_dirs = []
    den_msgs = [dict(m) for m in h.stack.session.messages[den_before:]]
    denied = [m for m in den_msgs
              if any(w in str(m.get("text") or "").lower()
                     for w in ("останов", "недоступ", "запрещ", "попроб",
                               "не удалось", "ошибк", "невозможно"))]
    denied_text = "\n".join([refusal_edit] + [
        str(m.get("text") or "") for m in den_msgs])
    denied_words = [w for w in ("останов", "недоступ", "запрещ", "попроб",
                                "не удалось", "ошибк", "невозможно")
                    if w in denied_text.lower()]
    ev.event("s3_denial", orders_before=orders_before,
             orders_after=len(h.stack.orders.store.list_by_user(R.BUYER)),
             new_order=None if new_order is None else {
                 "id": new_order.order_id, "status": new_order.status.value,
                 "ref": new_order.execution_ref},
             directives=[{"state": d.state} for d in denial_dirs],
             worker=[{"status": r.status, "ref": getattr(r, "ref", ""),
                      "reason": getattr(r, "reason", "")}
                     for r in (worker_results or ())],
             refusal_edit=refusal_edit,
             messages=[{"id": m.get("message_id"),
                        "text": (m.get("text") or "")[:400]} for m in den_msgs])
    # Not merely "no preview": the purchase must not be enqueued/executed.
    executed = (new_order is not None
                and new_order.status.value in ("executing", "delivered"))
    ev.check("s3_new_purchase_not_executed", expected=False, actual=executed)
    ev.check("s3_new_purchase_no_live_directive", expected=0,
             actual=len([d for d in denial_dirs
                         if d.state == managed_directives.STATE_ACTIVE]))
    ev.check("s3_denial_visible", expected=True, actual=bool(denied_words))
    ev.done("s3_denial")
    # Ordinary direct question still answered: 17 + 26 -> 43, no shop barrier.
    before_q = len(h.stack.session.messages)
    await h.send("@PERMsoc_bot сколько будет 17 плюс 26?", R.BUYER, 90)
    deadline = time.monotonic() + 40
    answer = ""
    while time.monotonic() < deadline:
        msgs = [dict(m) for m in h.stack.session.messages[before_q:]]
        answer = "\n".join(str(m.get("text") or "") for m in msgs)
        if "43" in answer:
            break
        await asyncio.sleep(0.3)
    ev.event("s3_direct43", answer=answer[:800])
    ev.check("s3_direct_question_43", expected=True,
             actual=("43" in answer or "сорок три" in answer.lower()))
    ev.done("s3_direct43")


# ── pending-input parity ───────────────────────────────────────────────────
async def _wait_stage(h, stage_name, user_id=R.BUYER, timeout=40.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        stage = _last_stage(h, user_id)
        if stage is not None and getattr(stage, "stage", None) == stage_name:
            return stage
        await asyncio.sleep(0.2)
    return _last_stage(h, user_id)


async def scenario_pending_task(h, ev):
    """Ordinary no-reply/no-mention answer continues the open task draft."""
    for stage in ("p_open", "p_answer", "p_unrelated", "p_foreign"):
        ev.require(stage)
    await R.open_product(h, ProductKey.TASK, R.BUYER, 40)
    stage = _last_stage(h)
    ev.event("p_open", stage=getattr(stage, "stage", None),
             prompt=(h.last_edit().get("text", "")[:600]))
    ev.check("p_open_awaits_description",
             expected="awaiting_description", actual=getattr(stage, "stage", None))
    ev.check("p_prompt_exists", expected=True,
             actual=getattr(stage, "session_message_id", None) is not None)
    ev.done("p_open")
    # Ordinary Telegram update: same buyer, no reply_to, no mention.
    before = len(h.stack.session.messages)
    await h.send(TASK_DESCRIPTION, R.BUYER, 41)
    stage = await _wait_stage(h, "preview")
    entry = h.last_edit()
    hook_calls = list(h.pending_calls)
    ev.event("p_answer", stage=getattr(stage, "stage", None),
             text=entry.get("text", "")[:1200],
             callbacks=R.callbacks(entry),
             plan=R.panel.session_task_plan(stage) if stage else None,
             new_messages=len(h.stack.session.messages) - before,
             pending_hook=hook_calls[-1:] if hook_calls else [],
             llm_errors=list(h.llm.errors[-3:]) if h.llm else [])
    ev.check("p_answer_hook_reached", expected=True,
             actual=bool(hook_calls)
             and hook_calls[-1]["text"] == TASK_DESCRIPTION
             and hook_calls[-1]["reply_to"] is None)
    ev.check("p_answer_continues_draft", expected="preview",
             actual=getattr(stage, "stage", None))
    ev.check("p_answer_description_kept", expected=True,
             actual=TASK_DESCRIPTION in str(getattr(stage, "description", "")))
    store = R.panel_handler._sessions
    drafts = [s for s in getattr(store, "_items", {}).values()
              if int(getattr(s, "user_id", 0)) == R.BUYER]
    ev.check("p_answer_exactly_one_draft", expected=1, actual=len(drafts))
    ev.done("p_answer")
    # Unrelated phrase from the SAME buyer while the preview/draft is open.
    before_un = len(h.stack.session.messages)
    await h.send("Кстати, какая сегодня погода в Москве?", R.BUYER, 42)
    await asyncio.sleep(1.0)
    stage_after_un = _last_stage(h)
    un_msgs = [dict(m) for m in h.stack.session.messages[before_un:]]
    ev.event("p_unrelated", stage=getattr(stage_after_un, "stage", None),
             description=getattr(stage_after_un, "description", ""),
             pending_hook=list(h.pending_calls[-2:]),
             llm_errors=list(h.llm.errors[-3:]) if h.llm else [],
             messages=[m.get("text", "")[:300] for m in un_msgs])
    ev.check("p_unrelated_not_captured_as_description",
             expected=False,
             actual=("погода" in str(
                 getattr(stage_after_un, "description", "")).lower()))
    ev.check("p_unrelated_no_extra_order", expected=0,
             actual=len(h.stack.orders.store.list_by_user(R.BUYER)))
    ev.done("p_unrelated")
    # Another participant must not be captured by the buyer's open draft.
    before_foreign = len(h.stack.session.messages)
    await h.send("Полить цветы завтра в 9 утра.", R.BUYER2, 43)
    await asyncio.sleep(1.0)
    foreign_stage = _last_stage(h, R.BUYER2)
    buyer_stage = _last_stage(h)
    foreign_msgs = [dict(m) for m in h.stack.session.messages[before_foreign:]]
    ev.event("p_foreign", foreign_stage=getattr(foreign_stage, "stage", None),
             buyer_stage=getattr(buyer_stage, "stage", None),
             buyer_description=getattr(buyer_stage, "description", ""),
             pending_hook=list(h.pending_calls[-2:]),
             messages=[m.get("text", "")[:300] for m in foreign_msgs])
    ev.check("p_foreign_no_session", expected=None,
             actual=getattr(foreign_stage, "stage", None))
    ev.check("p_foreign_no_order", expected=0,
             actual=len(h.stack.orders.store.list_by_user(R.BUYER2)))
    ev.check("p_buyer_draft_not_foreign",
             expected=False,
             actual=("полить цветы" in str(
                 getattr(buyer_stage, "description", "")).lower()
                 and int(getattr(buyer_stage, "user_id", 0)) != R.BUYER2))
    ev.done("p_foreign")


async def scenario_pending_personality(h, ev):
    """Reply-free personality draft + real Core in Writer payload/restart."""
    for stage in ("pp_open", "pp_answer", "pp_core", "pp_restart"):
        ev.require(stage)
    await R.open_product(h, ProductKey.PERSONALITY, R.BUYER, 40)
    stage = _last_stage(h)
    ev.check("pp_open_awaits_description",
             expected="awaiting_description", actual=getattr(stage, "stage", None))
    ev.check("pp_content_required", expected=True,
             actual=bool(getattr(stage, "content_required", False)))
    ev.done("pp_open")
    # Ordinary update: no reply_to, no mention.
    await h.send(PERSONALITY_TEXT, R.BUYER, 41)
    stage = await _wait_stage(h, "awaiting_content_confirm")
    entry = h.last_edit()
    ev.event("pp_answer", stage=getattr(stage, "stage", None),
             text=entry.get("text", "")[:800], callbacks=R.callbacks(entry),
             pending_hook=list(h.pending_calls[-1:]),
             llm_errors=list(h.llm.errors[-3:]) if h.llm else [])
    ev.check("pp_answer_hook_reached", expected=True,
             actual=bool(h.pending_calls)
             and h.pending_calls[-1]["text"] == PERSONALITY_TEXT
             and h.pending_calls[-1]["reply_to"] is None)
    ev.check("pp_answer_continues_draft",
             expected="awaiting_content_confirm",
             actual=getattr(stage, "stage", None))
    content_confirm = next((d for d in R.callbacks(entry)
                            if d.startswith("sp:cc:")), None)
    ev.check("pp_content_confirm_button", expected=True,
             actual=content_confirm is not None)
    if content_confirm is None:
        return
    await h.click(content_confirm, R.BUYER, entry["message_id"])
    stage = _last_stage(h)
    tariff_entry = h.last_edit()
    ev.event("pp_tariff", stage=getattr(stage, "stage", None),
             text=tariff_entry.get("text", "")[:600],
             callbacks=R.callbacks(tariff_entry))
    ev.check("pp_tariff_stage", expected="awaiting_duration",
             actual=getattr(stage, "stage", None))
    tariff = next((d for d in R.callbacks(tariff_entry)
                   if d.startswith("sp:nd:")), None)
    if tariff is None:
        ev.event("pp_no_tariff", callbacks=R.callbacks(tariff_entry))
        return
    await h.click(tariff, R.BUYER, tariff_entry["message_id"])
    preview_entry = h.last_edit()
    confirm = next((d for d in R.callbacks(preview_entry)
                    if d.startswith("sp:c:") or d.startswith("sp:ic:")), None)
    ev.event("pp_preview", text=preview_entry.get("text", "")[:700],
             callbacks=R.callbacks(preview_entry))
    if confirm is None:
        return
    await h.click(confirm, R.BUYER, preview_entry["message_id"])
    invoice = h.stack.session.invoices[-1] if h.stack.session.invoices else None
    order = _find_order(h)
    ev.event("pp_confirm", invoice=invoice, order=order.order_id if order else None)
    if invoice is None or order is None:
        return
    payment = await R.pay_virtual(h, invoice, R.BUYER, 42)
    ev.check("pp_paid", expected=True, actual=payment.paid)
    await h.stack.run_shop_worker()
    delivered = h.stack.orders.store.get(order.order_id)
    ev.check("pp_order_delivered", expected="delivered",
             actual=delivered.status.value)
    from services import prompt_composer
    core = await prompt_composer.resolve_core_ref(R.CHAT)
    ev.event("pp_core_ref", source=core.source, origin=core.origin,
             text=core.text[:300])
    ev.check("pp_core_is_purchase",
             expected=(True, "shop_purchase", PERSONALITY_TEXT),
             actual=(core.source == "temporary", core.origin, core.text))
    # Real configured Writer receives the purchased Core.
    reply = await R.reply_with_provenance(h, R.BUYER2, 43)
    ev.event("pp_reply", text=reply.text[:400],
             writer_steps=[c.get("step") for c in reply.writer_calls],
             writer_has_purchase=reply.writer_prompt_has_purchase())
    ev.check("pp_reply_writer_has_core", expected=True,
             actual=reply.writer_prompt_has_purchase())
    ev.done("pp_core")
    await _restart(h, os.environ["WORK"])
    core2 = await prompt_composer.resolve_core_ref(R.CHAT)
    ev.check("pp_core_survives_restart",
             expected=(True, "shop_purchase"),
             actual=(core2.source == "temporary", core2.origin))
    ev.done("pp_restart")


SCENARIOS = {
    "s1": scenario1,
    "s2": scenario2,
    "s2neg": scenario2_negative,
    "s3": scenario3,
    "pending-task": scenario_pending_task,
    "pending-personality": scenario_pending_personality,
}


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    os.environ["WORK"] = str(work)
    # Server price 0 is the explicit free TASK tariff used by the accepted
    # bounded scenario; personality keeps its real tier price.
    R.PRICES[ProductKey.TASK] = 0
    ev = R.Evidence(out / f"{args.scenario}.json", args.scenario)
    h = None
    payload = {"workdir": str(work)}
    try:
        h = await R.build_harness(ev, work)
        payload["model"] = (f"{h.model_cfg['model']}@apinet.cloud (real configured)"
                            if h.model_cfg else "unavailable")
        await SCENARIOS[args.scenario](h, ev)
    except Exception as exc:   # noqa: BLE001 - fail-closed evidence
        ev.runtime_error = f"{exc.__class__.__name__}: {exc}"
        payload["traceback"] = __import__("traceback").format_exc()
        ev.event("runtime_error", error=str(exc))
    finally:
        if h:
            payload["session_counts"] = {
                "messages": len(h.stack.session.messages),
                "edited": len(h.stack.session.edited_messages),
                "invoices": len(h.stack.session.invoices)}
            try:
                await h.close()
            except Exception:
                pass
        ev.write(payload)
        if h:
            try:
                await h.cache.pg.close()
            except Exception:
                pass
            try:
                h.pg.cleanup()
            except Exception:
                pass
    print(f"verdict={ev.verdict()} checks={len(ev.checks)} "
          f"failed={[c['name'] for c in ev.checks if not c['ok']]} "
          f"missing={ev.missing()} runtime={bool(ev.runtime_error)}")
    print(f"evidence={out}")
    return 0 if ev.verdict() == "PASS" else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
