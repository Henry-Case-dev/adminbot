"""Cross-area probe for integrated audit-2.58.385 corrective branches.

Run from any repository root (or set AUDIT_PROBE_ROOT to a base checkout) with
the project Python; uses real SQLite stores/services, controlled clock and
stateful transport fake.  No network/production/LLM calls.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

_ROOT = Path(os.environ.get("AUDIT_PROBE_ROOT")
             or Path(__file__).resolve().parents[3])
sys.path.insert(0, str(_ROOT))

from services import action_continuations as ac
from services import action_grants as grants
from services import addressee_resolution as addrs
from services import chart_renderer as charts
from services import event_ingress
from services import managed_directives as md
from services import moderation_interaction as interaction
from services import shop_grants
from services import shop_task_plan as stp
from services.database import DatabaseService
from services.shop_vote_lifecycle import (
    ActionGrantsVotePort, ShopVoteLifecycle,
)
from services.shop_votes import ModerationRule, RULE_ACTIVE, ShopVoteStore
from tests.test_moderation_production_fix import (
    BOT_ID, CHAT, NOW, TARGET, OrdersAdapter, StatefulBot,
)


def _attribution():
    roster = addrs.AddresseeRoster((
        addrs.AddresseeCandidate(
            ref="u101", user_id=101, name="Иван", username="member_1",
            membership_status="member"),
        addrs.AddresseeCandidate(
            ref="u102", user_id=102, name="Пётр", username="member_2",
            membership_status="member"),
    ), identity_complete=True)
    request = ("Бот, на каждое пятое сообщение @member_1 в этой теме "
               "отвечай этим фото до отмены")
    base = {
        "steps": [{"action": "deliver", "text": "фото",
                   "reply_to": {"$ref": "event.message_id"}}],
        "trigger": {"kind": "event", "event": "message",
                    "source": "message", "every_n": 5, "thread_id": 10},
        "indefinite": True,
    }
    omitted = stp.validate_plan(
        base, allowed_tools=set(), now=1000, roster=roster,
        request_text=request)
    conflict_plan = json.loads(json.dumps(base))
    conflict_plan["trigger"]["user_id"] = 102
    conflict = stp.validate_plan(
        conflict_plan, allowed_tools=set(), now=1000, roster=roster,
        request_text=request)
    effective = omitted.plan["trigger"] if omitted.plan else {}
    match_trigger = (omitted.plan["trigger"] if omitted.plan
                     else {"kind": "event", "event": "message",
                           "user_id": 101})
    match_77 = md.event_matches(
        match_trigger,
        {"kind": "message", "chat_id": CHAT, "user_id": 101,
         "message_id": 1, "thread_id": 77})
    return {
        "omitted_author_user_id": effective.get("user_id"),
        "omitted_thread_id": effective.get("thread_id"),
        "every_n": effective.get("every_n"),
        "indefinite": bool(
            omitted.plan.get("indefinite")) if omitted.plan else None,
        "conflict_102_accepted": bool(conflict.ok),
        "conflict_clarification_parameter": (
            getattr(conflict.clarification, "parameter", "")
            if conflict.clarification else ""),
        "match_foreign_thread_77": bool(match_77),
    }


class _Router:
    def __init__(self):
        self.calls = []

    async def dispatch(self, name, arguments, context):
        text = str((arguments or {}).get("text") or "")
        self.calls.append({"tool": name, "text": text})
        if text.startswith("ERR"):
            return json.dumps({"status": "error",
                               "reason": "delivery_failed"})
        return json.dumps({"status": "success",
                           "message_id": 500 + len(self.calls)})


async def _seed_confirmation(db, order_id, *, revision=1, action="mute"):
    from services.shop_store import SHOP_ORDERS_DDL
    await db.db.execute(SHOP_ORDERS_DDL)
    quote = json.dumps({
        "terms": {"checkout_confirmation": {
            "revision": int(revision), "action": str(action)}}})
    stamp = "2026-12-23T00:00:00+00:00"
    await db.db.execute(
        "INSERT OR REPLACE INTO shop_orders (order_id, product_key, "
        "buyer_user_id, chat_id, origin_chat_id, status, financial_state, "
        "draft_revision, version, quote_json, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (str(order_id), "moderation", 7, CHAT, CHAT, "completed",
         "zero_price", 0, 1, quote, stamp, stamp))
    await db.db.commit()


async def _run_continuations():
    with tempfile.TemporaryDirectory() as td:
        db = DatabaseService(str(Path(td) / "cont.db"))
        await db.initialize()
        try:
            new_api = "checkout_id" in inspect.signature(
                ac.register_continuation).parameters
            common = dict(chat_id=CHAT, user_id=7, now=100)
            if new_api:
                a = await ac.register_continuation(
                    db, remaining_steps=[{
                        "step_id": "after", "tool": "send_message",
                        "arguments": {"text": "A-after"}}],
                    checkout_kind="intake", checkout_id="sess-A",
                    order_intent_id="order-A", checkout_chat_id=CHAT,
                    checkout_revision=1, checkout_action="mute", **common)
                b = await ac.register_continuation(
                    db, remaining_steps=[{
                        "step_id": "after", "tool": "send_message",
                        "arguments": {"text": "B-after"}}],
                    checkout_kind="intake", checkout_id="sess-B",
                    order_intent_id="order-B", checkout_chat_id=CHAT,
                    checkout_revision=1, checkout_action="mute",
                    **{**common, "now": 101})
                orphan = await ac.register_continuation(
                    db, remaining_steps=[{
                        "step_id": "after", "tool": "send_message",
                        "arguments": {"text": "orphan"}}],
                    **{**common, "now": 102})
                await _seed_confirmation(db, "order-A")
                await _seed_confirmation(db, "order-B")
            else:
                a = await ac.register_continuation(
                    db, remaining_steps=[{
                        "step_id": "after", "tool": "send_message",
                        "arguments": {"text": "A-after"}}], **common)
                b = await ac.register_continuation(
                    db, remaining_steps=[{
                        "step_id": "after", "tool": "send_message",
                        "arguments": {"text": "B-after"}}],
                    **{**common, "now": 101})
                orphan = ""
            router = _Router()
            outcomes = await ac.resume_for_target(
                db, chat_id=CHAT, user_id=7, router=router,
                order_id="order-A",
                action_result={"status": "success", "order_id": "order-A"},
                now=110)
            states = {o["continuation_id"]: o["state"] for o in outcomes}
            if new_api:
                err = await ac.register_continuation(
                    db, remaining_steps=[{
                        "step_id": "after", "tool": "send_message",
                        "arguments": {"text": "ERR-after"}}],
                    checkout_kind="intake", checkout_id="sess-E",
                    order_intent_id="order-E", checkout_chat_id=CHAT,
                    checkout_revision=1, checkout_action="mute",
                    **{**common, "now": 120})
                await _seed_confirmation(db, "order-E")
            else:
                err = await ac.register_continuation(
                    db, remaining_steps=[{
                        "step_id": "after", "tool": "send_message",
                        "arguments": {"text": "ERR-after"}}],
                    order_id="order-E", **{**common, "now": 120})
            err_router = _Router()
            err_out = await ac.resume_for_target(
                db, chat_id=CHAT, user_id=7, router=err_router,
                order_id="order-E",
                action_result={"status": "success", "order_id": "order-E"},
                now=130)
            return {
                "two_rows_dispatched": [c["text"] for c in router.calls],
                "order_a_state": states.get(a),
                "order_b_matched": b in states,
                "orphan_matched": bool(orphan and orphan in states),
                "json_error_state": (err_out[0]["state"] if err_out else ""),
                "json_error_step_ok": (err_out[0]["executed"][0].get("ok")
                                       if err_out and err_out[0].get(
                                           "executed") else None),
            }
        finally:
            await db.close()


async def _lifecycle(path):
    db = DatabaseService(path)
    await db.initialize()
    shop_grants.install_shop_capabilities()
    from services.shop_store import SQLiteShopStore
    store = SQLiteShopStore(path)
    vote_store = ShopVoteStore(path)
    bot = StatefulBot()
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=OrdersAdapter(store), bot=bot,
        grants=ActionGrantsVotePort(db), db=db, now_fn=lambda: NOW)
    return SimpleNamespace(db=db, store=store, vote_store=vote_store,
                           bot=bot, lifecycle=lifecycle)


async def _close(stack):
    stack.vote_store.close()
    stack.store.close()
    await stack.db.close()


def _rule(rule_id, *, cadence=1, activated=NOW, expires=NOW + 3600):
    return ModerationRule(
        rule_id=rule_id, vote_id=f"v-{rule_id}", order_id=f"o-{rule_id}",
        grant_id=f"g-{rule_id}", chat_id=CHAT, target_user_id=TARGET,
        cadence=cadence, state=RULE_ACTIVE, activated_at=activated,
        expires_at=expires)


def _update(update_id, message_id, ts, *, thread_id=10):
    msg = SimpleNamespace(
        message_id=message_id, chat=SimpleNamespace(id=CHAT),
        from_user=SimpleNamespace(id=TARGET, is_bot=False, username="u555",
                                  first_name="U", last_name=""),
        sender_chat=None, date=SimpleNamespace(timestamp=lambda: ts),
        message_thread_id=thread_id, media_group_id=None, photo=None,
        video=None, animation=None, voice=None, audio=None, video_note=None,
        document=None, sticker=None, text="hello", caption=None,
        new_chat_members=None, left_chat_member=None, reply_to_message=None)
    return SimpleNamespace(update_id=update_id, event_type="message",
                           message=msg, chat_member=None,
                           chat_join_request=None)


def _deletion_safe(stack, chat_id, message_id):
    getter = getattr(stack.vote_store, "message_deletion", None)
    return getter(chat_id, message_id) if callable(getter) else None


async def _run_deletion():
    out = {}
    with tempfile.TemporaryDirectory() as td:
        # delayed event before activation boundary
        stack = await _lifecycle(str(Path(td) / "delayed.db"))
        try:
            stack.vote_store.create_rule(_rule(
                "r-before", activated=NOW - 30, expires=NOW + 600))
            handled = await stack.lifecycle.handle_message(
                chat_id=CHAT, user_id=TARGET, message_id=701,
                event_time=NOW - 120)
            rule = stack.vote_store.rule("r-before")
            out["delayed_before_activation"] = {
                "handled": bool(handled),
                "delete_calls": [c for c in stack.bot.calls
                                 if c[0] == "delete"],
                "seen_count": rule.seen_count,
                "matched_count": rule.matched_count,
            }
        finally:
            await _close(stack)

        # crash after matched, reopen SQLite, retry recovery
        path = str(Path(td) / "crash.db")
        stack = await _lifecycle(path)
        stack.vote_store.create_rule(_rule("r-crash"))
        stack.vote_store.record_rule_message(
            "r-crash", chat_id=CHAT, target_user_id=TARGET, message_id=721,
            event_time=NOW, now=NOW)
        deletion_at_match = _deletion_safe(stack, CHAT, 721)
        stack.vote_store.close()
        stack.store.close()
        await stack.db.close()
        stack = await _lifecycle(path)
        try:
            await stack.lifecycle.handle_message(
                chat_id=CHAT, user_id=TARGET, message_id=721,
                event_time=NOW)
            retried = await stack.lifecycle.retry_rule_deletions()
            out["crash_recovery"] = {
                "deletion_at_match": bool(deletion_at_match),
                "retried": int(retried),
                "delete_calls": [c for c in stack.bot.calls
                                 if c[0] == "delete"],
            }
        finally:
            await _close(stack)

        # D5 with attribution thread scope on the same 5th event
        stack = await _lifecycle(str(Path(td) / "d5.db"))
        import handlers.shop_votes as shop_votes_handler
        shop_votes_handler.get_shop_lifecycle = lambda: stack.lifecycle
        try:
            granted = await grants.issue_grant(
                stack.db, kind=grants.KIND_PAID_DIRECTIVE,
                owner_user_id=501, chat_id=CHAT,
                capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
                scope={"params": {"directive": True}},
                source_kind=grants.SOURCE_MANUAL_ADMIN,
                order_id="order-d5", ttl_seconds=3600, now=NOW)
            grant = granted.grant
            made = await md.create_directive(
                stack.db, owner_user_id=501, chat_id=CHAT,
                steps=[{"action": "deliver", "text": "photo reply",
                        "reply_to": {"$ref": "event.message_id"}}],
                trigger={"kind": "event", "event": "message",
                         "user_id": TARGET, "every_n": 5, "thread_id": 10},
                grant_id=grant.grant_id, grant_generation=grant.generation,
                indefinite=True, idempotency_key="probe-d5", now=NOW - 100)
            stack.vote_store.create_rule(_rule(
                "r-d5", cadence=5, activated=NOW - 100, expires=0))
            sent = []

            async def sender(chat_id, text, reply_to=None, **kwargs):
                sent.append({"chat_id": chat_id, "text": text,
                             "reply_to": reply_to})
                return SimpleNamespace(message_id=9000 + len(sent))

            event_ingress.configure(db=stack.db, bot=stack.bot,
                                    bot_user_id=BOT_ID)
            for index, message_id in enumerate(range(1, 6)):
                upd = _update(8000 + index, message_id, NOW + index)
                await event_ingress.register_update(
                    stack.db, upd, now=NOW + index)
                await event_ingress.drain_pending(stack.db, now=NOW + index)
            cur = await stack.db.db.execute(
                "SELECT state, message_id FROM action_directive_events "
                "WHERE directive_id=? ORDER BY message_id",
                (made.directive.directive_id,))
            rows = [dict(r) for r in await cur.fetchall()]
            runner = md.DirectiveRunner(
                stack.db, executor=md.build_tool_executor(
                    object(), stack.bot, sender=sender, db=stack.db),
                worker_id="probe-d5-runner")
            await runner.run_once(now=NOW + 10)
            directive = await md.get_directive(
                stack.db, made.directive.directive_id)
            out["d5_thread_conflict"] = {
                "trigger_thread_id": directive.trigger.get("thread_id"),
                "delete_calls": [c for c in stack.bot.calls
                                 if c[0] == "delete"],
                "event_states": [r["state"] for r in rows],
                "published": sent,
                "directive_state": directive.state,
                "event_counter": directive.event_counter,
            }
        finally:
            event_ingress._RUNTIME["configured"] = False
            event_ingress._RUNTIME["bot"] = None
            await _close(stack)
    return out


def _m3_chart():
    now = 1_700_000_000
    hour = 3600
    perms = {name: False for name in (
        "can_send_messages", *interaction.MEDIA_SEND_PERMISSION_FIELDS)}
    muted = interaction.ModerationState(
        member=True, muted=True, mute_until=now + hour,
        restricted=True, restriction_until=now + hour,
        member_status="restricted", send_permissions=perms)
    short = interaction.classify(
        state=muted,
        request=interaction.ModerationRequest(
            action=interaction.ACTION_MEDIA_RESTRICT,
            duration_seconds=hour // 2),
        chat_id=CHAT, user_id=TARGET, now=now)
    longer = interaction.classify(
        state=muted,
        request=interaction.ModerationRequest(
            action=interaction.ACTION_MEDIA_RESTRICT,
            duration_seconds=2 * hour),
        chat_id=CHAT, user_id=TARGET, now=now)
    media_state = interaction.ModerationState(
        member=True, restricted=True, restriction_until=now + 2 * hour,
        member_status="restricted",
        send_permissions={name: name == "can_send_messages" for name in (
            "can_send_messages", *interaction.MEDIA_SEND_PERMISSION_FIELDS)})
    mute_over_media = interaction.classify(
        state=media_state,
        request=interaction.ModerationRequest(
            action=interaction.ACTION_MUTE, duration_seconds=hour),
        chat_id=CHAT, user_id=TARGET, now=now)
    mixed, mixed_reason = charts.normalize_spec({
        "chart_type": "line",
        "series": [
            {"label": "budget", "unit": "RUB",
             "points": [{"x": "2024", "y": 100}]},
            {"label": "mass", "unit": "kg",
             "points": [{"x": "2024", "y": 2}]},
        ],
    })
    gap, gap_reason = charts.normalize_spec({
        "chart_type": "line", "unit": "%",
        "series": [{"label": "A", "points": [
            {"x": "2021", "y": 10}, {"x": "2022", "y": None},
            {"x": "2023", "y": 30}]}],
    })
    gap_points = (gap["series"][0]["points"] if gap else [])
    return {
        "media_shorter_than_mute_ok": bool(short.ok),
        "media_shorter_reason": short.reason,
        "media_shorter_disclosure": (
            (getattr(short, "disclosure", None) or {}).get("code", "")),
        "media_longer_than_mute_ok": bool(longer.ok),
        "media_longer_defer_until": getattr(longer, "defer_until", None),
        "media_longer_effective_until": getattr(
            longer, "effective_until", None),
        "media_longer_disclosure": (
            (getattr(longer, "disclosure", None) or {}).get("code", "")),
        "mute_shorter_than_existing_media_ok": bool(mute_over_media.ok),
        "mute_over_media_disclosure": (
            (getattr(mute_over_media, "disclosure", None) or {}).get(
                "code", "")),
        "mute_over_media_effective_until": getattr(
            mute_over_media, "effective_until", None),
        "chart_mixed_unit_reason": mixed_reason or "",
        "chart_mixed_rendered": bool(mixed),
        "chart_gap_reason": gap_reason or "",
        "chart_gap_x": [p.get("x") for p in gap_points],
        "chart_gap_missing_flags": [
            bool(p.get("missing")) for p in gap_points],
    }


async def main():
    out = {
        "attribution": _attribution(),
        "continuations": await _run_continuations(),
        "deletion_d5": await _run_deletion(),
        "m3_chart": _m3_chart(),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main())
