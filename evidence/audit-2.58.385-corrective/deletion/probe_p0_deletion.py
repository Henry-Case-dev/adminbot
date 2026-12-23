"""Audit 2.58.385 P0 deletion probes (D2-D4 + adjacent D5).

Run from a repository root: python evidence/audit-2.58.385-corrective/deletion/probe_p0_deletion.py
Uses real stores/lifecycle/event ingress/directive runner with SQLite, test clock
and a stateful Telegram transport fake; no network/production.
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from services import action_grants as grants
from services import event_ingress
from services import managed_directives as md
from services import shop_grants
from services.database import DatabaseService
from services.shop_vote_lifecycle import (
    ActionGrantsVotePort, ShopVoteLifecycle,
)
from services.shop_votes import ModerationRule, RULE_ACTIVE, ShopVoteStore
from tests.test_moderation_production_fix import (
    BOT_ID, CHAT, NOW, TARGET, OrdersAdapter, StatefulBot,
)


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
                           bot=bot, lifecycle=lifecycle, path=path)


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


def _update(update_id, message_id, ts):
    msg = SimpleNamespace(
        message_id=message_id, chat=SimpleNamespace(id=CHAT),
        from_user=SimpleNamespace(id=TARGET, is_bot=False, username="u555",
                                  first_name="U", last_name=""),
        sender_chat=None, date=SimpleNamespace(timestamp=lambda: ts),
        message_thread_id=None, media_group_id=None, photo=None,
        video=None, animation=None, voice=None, audio=None, video_note=None,
        document=None, sticker=None, text="hello", caption=None,
        new_chat_members=None, left_chat_member=None, reply_to_message=None)
    return SimpleNamespace(update_id=update_id, event_type="message",
                           message=msg, chat_member=None,
                           chat_join_request=None)


async def main():
    out = {}
    with tempfile.TemporaryDirectory() as td:
        # 1. Delayed event published before rule activation.
        stack = await _lifecycle(str(Path(td) / "t.db"))
        try:
            stack.vote_store.create_rule(_rule(
                "r-before", activated=NOW - 30, expires=NOW + 600))
            handled = await stack.lifecycle.handle_message(
                chat_id=CHAT, user_id=TARGET, message_id=701,
                event_time=NOW - 120)
            out["before_activation"] = {
                "handled": handled,
                "delete_calls": [c for c in stack.bot.calls if c[0] == "delete"],
                "seen_count": stack.vote_store.rule("r-before").seen_count,
                "matched_count": stack.vote_store.rule("r-before").matched_count,
                "event": stack.vote_store.rule_event("r-before", 701),
                "deletion": stack.vote_store.message_deletion(CHAT, 701),
            }
        finally:
            await _close(stack)

        # 2. Crash after matched event and before deletion preparation.
        path = str(Path(td) / "crash.db")
        stack = await _lifecycle(path)
        stack.vote_store.create_rule(_rule("r-crash"))
        outcome = stack.vote_store.record_rule_message(
            "r-crash", chat_id=CHAT, target_user_id=TARGET, message_id=721,
            event_time=NOW, now=NOW)
        deletion_before = stack.vote_store.message_deletion(CHAT, 721)
        stack.vote_store.close()
        stack.store.close()
        await stack.db.close()
        stack = await _lifecycle(path)
        try:
            # Re-open SQLite, re-submit event, then run recovery.
            await stack.lifecycle.handle_message(
                chat_id=CHAT, user_id=TARGET, message_id=721,
                event_time=NOW)
            retried = await stack.lifecycle.retry_rule_deletions()
            out["crash_recovery"] = {
                "record": outcome,
                "deletion_at_match": deletion_before,
                "retried": retried,
                "delete_calls": [c for c in stack.bot.calls if c[0] == "delete"],
                "event": stack.vote_store.rule_event("r-crash", 721),
                "deletion_after": stack.vote_store.message_deletion(CHAT, 721),
            }
        finally:
            await _close(stack)

        # 3. D5: same fifth message is both reply source and deletion target.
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
            assert granted.issued and granted.grant is not None
            grant = granted.grant
            made = await md.create_directive(
                stack.db, owner_user_id=501, chat_id=CHAT,
                steps=[{"action": "deliver", "text": "photo reply",
                        "reply_to": {"$ref": "event.message_id"}}],
                trigger={"kind": "event", "event": "message",
                         "user_id": TARGET, "every_n": 5},
                grant_id=grant.grant_id, grant_generation=grant.generation,
                indefinite=True, idempotency_key="probe-d5", now=NOW - 100)
            assert made.ok, made.reason_code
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
                "SELECT event_key, state, message_id FROM action_directive_events "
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
            out["d5_conflict"] = {
                "delete_calls": [c for c in stack.bot.calls if c[0] == "delete"],
                "event_rows": rows,
                "published": sent,
                "directive_state": directive.state,
                "directive_counter": directive.event_counter,
            }
        finally:
            event_ingress._RUNTIME["configured"] = False
            event_ingress._RUNTIME["bot"] = None
            await _close(stack)
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main())
