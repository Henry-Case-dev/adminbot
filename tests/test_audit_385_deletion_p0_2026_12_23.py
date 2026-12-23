"""Audit 2.58.385 P0: deletion timing, crash-safe intent and D5 publication conflict."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import pytest_asyncio

from services import action_grants as grants
from services import event_ingress
from services import managed_directives as md
from services import shop_grants
from services.database import DatabaseService
from services.shop_vote_lifecycle import (
    ActionGrantsVotePort, ShopVoteLifecycle,
)
from services.shop_votes import (
    ModerationRule, RULE_ACTIVE, ShopVoteStore,
)
from tests.test_managed_directives import _issue
from tests.test_moderation_production_fix import (
    BOT_ID, CHAT, NOW, TARGET, OrdersAdapter, StatefulBot, _make_vote,
)


@pytest_asyncio.fixture()
async def stack(tmp_path):
    path = str(tmp_path / "p0-delete.db")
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
    yield SimpleNamespace(db=db, store=store, vote_store=vote_store,
                          bot=bot, lifecycle=lifecycle, path=path)
    vote_store.close()
    store.close()
    await db.close()


@pytest.mark.asyncio
async def test_delayed_event_before_activation_is_not_counted_or_deleted(stack):
    stack.vote_store.create_rule(ModerationRule(
        rule_id="before-act", vote_id="v-before", order_id="o-before",
        grant_id="g-before", chat_id=CHAT, target_user_id=TARGET,
        cadence=1, state=RULE_ACTIVE, activated_at=NOW - 30,
        expires_at=NOW + 600))
    deleted = await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=701,
        event_time=NOW - 120)
    assert deleted is False
    assert [c for c in stack.bot.calls if c[0] == "delete"] == []
    rule = stack.vote_store.rule("before-act")
    assert rule.seen_count == 0 and rule.matched_count == 0
    assert stack.vote_store.rule_event("before-act", 701) is None
    assert stack.vote_store.message_deletion(CHAT, 701) is None
    # A publication inside the active window still works normally.
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=702,
        event_time=NOW - 10) is True
    assert [c for c in stack.bot.calls if c[0] == "delete"] == [
        ("delete", {"chat_id": CHAT, "message_id": 702})]


@pytest.mark.asyncio
async def test_rule_expiry_is_checked_at_actual_delete_attempt(stack):
    stack.vote_store.create_rule(ModerationRule(
        rule_id="expire-attempt", vote_id="v-exp", order_id="o-exp",
        grant_id="g-exp", chat_id=CHAT, target_user_id=TARGET,
        cadence=1, state=RULE_ACTIVE, activated_at=NOW - 30,
        expires_at=NOW + 60))
    # Publication was inside the window, but actual attempt happens after end.
    stack.lifecycle._now = lambda: NOW + 61
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=711,
        event_time=NOW) is False
    assert [c for c in stack.bot.calls if c[0] == "delete"] == []
    assert stack.vote_store.rule_event("expire-attempt", 711) is None
    assert stack.vote_store.rule("expire-attempt").state == "completed"


@pytest.mark.asyncio
async def test_crash_after_match_recovers_deletion_once_after_reopen(stack):
    stack.vote_store.create_rule(ModerationRule(
        rule_id="crash-rule", vote_id="v-crash", order_id="o-crash",
        grant_id="g-crash", chat_id=CHAT, target_user_id=TARGET,
        cadence=1, state=RULE_ACTIVE, activated_at=NOW,
        expires_at=NOW + 3600))
    # Record matching event, then simulate process death before preparation.
    outcome = stack.vote_store.record_rule_message(
        "crash-rule", chat_id=CHAT, target_user_id=TARGET, message_id=721,
        event_time=NOW, now=NOW)
    assert outcome["inserted"] and outcome["matched"]
    assert stack.vote_store.rule_event("crash-rule", 721)["state"] == "matched"
    # Durable intent exists atomically with the match.
    assert stack.vote_store.message_deletion(CHAT, 721)["state"] == "pending"
    stack.vote_store.close()
    store = ShopVoteStore(stack.path)
    db = DatabaseService(stack.path)
    await db.initialize()
    bot = StatefulBot()
    from services.shop_store import SQLiteShopStore
    other_store = SQLiteShopStore(stack.path)
    lifecycle = ShopVoteLifecycle(
        store=store, orders=OrdersAdapter(other_store), bot=bot,
        grants=ActionGrantsVotePort(db), db=db, now_fn=lambda: NOW)
    try:
        # Duplicate re-submission does not duplicate the match, then recovery
        # executes the already-registered deletion exactly once.
        assert await lifecycle.handle_message(
            chat_id=CHAT, user_id=TARGET, message_id=721,
            event_time=NOW) is False
        assert await lifecycle.retry_rule_deletions() == 1
        assert await lifecycle.retry_rule_deletions() == 0
        assert [c for c in bot.calls if c[0] == "delete"] == [
            ("delete", {"chat_id": CHAT, "message_id": 721})]
        assert store.message_deletion(CHAT, 721)["state"] == "applied"
        assert store.rule_event("crash-rule", 721)["state"] == "deleted"
    finally:
        store.close()
        other_store.close()
        await db.close()


@pytest.mark.asyncio
async def test_in_flight_deletion_is_not_blindly_repeated(stack):
    stack.vote_store.create_rule(ModerationRule(
        rule_id="unknown-rule", vote_id="v-unk", order_id="o-unk",
        grant_id="g-unk", chat_id=CHAT, target_user_id=TARGET,
        cadence=1, state=RULE_ACTIVE, activated_at=NOW,
        expires_at=NOW + 3600))
    outcome = stack.vote_store.record_rule_message(
        "unknown-rule", chat_id=CHAT, target_user_id=TARGET, message_id=731,
        event_time=NOW, now=NOW)
    assert outcome["matched"]
    # Simulate crash after the deletion was claimed/sent (state in_flight).
    with stack.vote_store.atomic():
        stack.vote_store._conn.execute(
            "UPDATE shop_message_deletions SET state='in_flight', "
            "attempts=1 WHERE chat_id=? AND message_id=?", (CHAT, 731))
    assert await stack.lifecycle.retry_rule_deletions() == 0
    assert [c for c in stack.bot.calls if c[0] == "delete"] == []
    assert stack.vote_store.rule_event("unknown-rule", 731)["state"] == "unknown"
    # Retrying again still never repeats the ambiguous external effect.
    assert await stack.lifecycle.retry_rule_deletions() == 0
    assert [c for c in stack.bot.calls if c[0] == "delete"] == []


def _msg_update(update_id, message_id, ts):
    msg = SimpleNamespace(
        message_id=message_id, chat=SimpleNamespace(id=CHAT),
        from_user=SimpleNamespace(id=TARGET, is_bot=False, username="u555",
                                  first_name="U", last_name=""),
        sender_chat=None, date=SimpleNamespace(timestamp=lambda: ts),
        message_thread_id=None, media_group_id=None, photo=None,
        video=None, animation=None, voice=None, audio=None,
        video_note=None, document=None, sticker=None,
        text="hello", caption=None, new_chat_members=None,
        left_chat_member=None, reply_to_message=None)
    return SimpleNamespace(
        update_id=update_id, event_type="message", message=msg,
        chat_member=None, chat_join_request=None)


@pytest.mark.asyncio
async def test_d5_ingress_deletion_skips_publication_and_counter_continues(
        stack, monkeypatch):
    monkeypatch.setattr("handlers.shop_votes.get_shop_lifecycle",
                        lambda: stack.lifecycle)
    grant = await _issue(stack.db, chat=CHAT, owner=501, now=NOW)
    made = await md.create_directive(
        stack.db, owner_user_id=501, chat_id=CHAT,
        steps=[{"action": "deliver", "text": "photo reply",
                "reply_to": {"$ref": "event.message_id"}}],
        trigger={"kind": "event", "event": "message",
                 "user_id": TARGET, "every_n": 5},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        indefinite=True, idempotency_key="d5-every-5", now=NOW - 100)
    assert made.ok, made.reason_code
    stack.vote_store.create_rule(ModerationRule(
        rule_id="d5-delete", vote_id="v-d5", order_id="o-d5",
        grant_id="g-d5", chat_id=CHAT, target_user_id=TARGET,
        cadence=5, state=RULE_ACTIVE, activated_at=NOW - 100,
        expires_at=0))
    sent = []

    async def sender(chat_id, text, reply_to=None, **kwargs):
        sent.append((chat_id, text, reply_to))
        return SimpleNamespace(message_id=9000 + len(sent))

    event_ingress.configure(db=stack.db, bot=stack.bot,
                            bot_user_id=BOT_ID)
    try:
        for index, message_id in enumerate(range(1, 6)):
            update = _msg_update(8000 + index, message_id, NOW + index)
            assert await event_ingress.register_update(
                stack.db, update, now=NOW + index)
            assert await event_ingress.drain_pending(
                stack.db, now=NOW + index) == 1
        deletes = [c for c in stack.bot.calls if c[0] == "delete"]
        assert deletes == [("delete", {"chat_id": CHAT, "message_id": 5})]
        # No pending publication remains for the deleted fifth message.
        cur = await stack.db.db.execute(
            "SELECT event_key, state, message_id FROM action_directive_events "
            "WHERE directive_id=?", (made.directive.directive_id,))
        rows = [dict(row) for row in await cur.fetchall()]
        assert rows and rows[-1]["message_id"] == 5
        assert rows[-1]["state"] == "skipped"
        assert all(row["state"] != "pending" for row in rows)
        runner = md.DirectiveRunner(
            stack.db, executor=md.build_tool_executor(
                object(), stack.bot, sender=sender),
            worker_id="d5-runner")
        await runner.run_once(now=NOW + 10)
        assert sent == []
        directive = await md.get_directive(
            stack.db, made.directive.directive_id)
        assert directive.state == md.STATE_ACTIVE
        assert directive.event_counter == 5
        # The photo/directive rule continues counting and stays active; once
        # the independent deletion rule stops, the tenth message is delivered.
        assert stack.vote_store.finish_rule(
            "d5-delete", state="cancelled", failure_reason="test_stop")
        for index, message_id in enumerate(range(6, 11), start=5):
            update = _msg_update(8000 + index, message_id, NOW + index)
            assert await event_ingress.register_update(
                stack.db, update, now=NOW + index)
            assert await event_ingress.drain_pending(
                stack.db, now=NOW + index) == 1
        directive = await md.get_directive(
            stack.db, made.directive.directive_id)
        assert directive.event_counter == 10
        runs = []
        for _ in range(3):
            result = await runner.run_once(now=NOW + 20)
            runs.append(result.reason_code)
            if sent:
                break
        assert sent == [(CHAT, "photo reply", 10)]
    finally:
        event_ingress._RUNTIME["configured"] = False
        event_ingress._RUNTIME["bot"] = None


@pytest.mark.asyncio
async def test_d5_runner_race_skips_pending_occurrence_without_reply_too(
        stack, monkeypatch):
    # Directive with no reply target also must not publish for deleted source.
    grant = await _issue(stack.db, chat=CHAT, owner=501, now=NOW)
    made = await md.create_directive(
        stack.db, owner_user_id=501, chat_id=CHAT,
        steps=[{"action": "deliver", "text": "derived reply"}],
        trigger={"kind": "event", "event": "message",
                 "user_id": TARGET, "every_n": 1},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        indefinite=True, idempotency_key="d5-no-reply", now=NOW - 10)
    assert made.ok, made.reason_code
    stack.vote_store.create_rule(ModerationRule(
        rule_id="d5-race-rule", vote_id="v-race", order_id="o-race",
        grant_id="g-race", chat_id=CHAT, target_user_id=TARGET,
        cadence=1, state=RULE_ACTIVE, activated_at=NOW - 10,
        expires_at=0))
    # Event is scheduled first (old race/interleaving), deletion then wins,
    # and the executor must skip it before publishing.
    notified = await md.notify_event(
        stack.db, {"kind": "message", "kinds": ["message"], "chat_id": CHAT,
                   "user_id": TARGET, "message_id": 41,
                   "event_key": "msg:41"}, now=NOW)
    assert notified.scheduled == (made.directive.directive_id,)
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=41,
        event_time=NOW) is True
    sent = []

    async def sender(chat_id, text, reply_to=None, **kwargs):
        sent.append(text)
        return SimpleNamespace(message_id=9500)

    runner = md.DirectiveRunner(
        stack.db, executor=md.build_tool_executor(
            object(), stack.bot, sender=sender), worker_id="race-runner")
    result = await runner.run_once(now=NOW + 1)
    assert sent == []
    assert result.reason_code == "source_message_deleted"
    cur = await stack.db.db.execute(
        "SELECT state FROM action_directive_events WHERE directive_id=? "
        "AND event_key='msg:41'", (made.directive.directive_id,))
    assert [dict(r)["state"] for r in await cur.fetchall()] == ["skipped"]
    cur = await stack.db.db.execute(
        "SELECT state, reason FROM action_directive_steps "
        "WHERE directive_id=?", (made.directive.directive_id,))
    steps = [dict(r) for r in await cur.fetchall()]
    assert steps and all(
        row["state"] == md.STEP_SKIPPED
        and row["reason"] == "source_message_deleted" for row in steps)
    directive = await md.get_directive(stack.db, made.directive.directive_id)
    assert directive.state == md.STATE_ACTIVE


@pytest.mark.asyncio
async def test_d5_executor_race_inside_running_step_blocks_send(
        stack, monkeypatch):
    grant = await _issue(stack.db, chat=CHAT, owner=501, now=NOW)
    made = await md.create_directive(
        stack.db, owner_user_id=501, chat_id=CHAT,
        steps=[{"action": "deliver", "text": "photo race",
                "reply_to": {"$ref": "event.message_id"}}],
        trigger={"kind": "event", "event": "message",
                 "user_id": TARGET, "every_n": 1},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        indefinite=True, idempotency_key="d5-race-inflight", now=NOW - 10)
    assert made.ok, made.reason_code
    stack.vote_store.create_rule(ModerationRule(
        rule_id="d5-inflight-rule", vote_id="v-inflight",
        order_id="o-inflight", grant_id="g-inflight", chat_id=CHAT,
        target_user_id=TARGET, cadence=1, state=RULE_ACTIVE,
        activated_at=NOW - 10, expires_at=0))
    notified = await md.notify_event(
        stack.db, {"kind": "message", "kinds": ["message"], "chat_id": CHAT,
                   "user_id": TARGET, "message_id": 51,
                   "event_key": "msg:51"}, now=NOW)
    assert notified.scheduled == (made.directive.directive_id,)
    sent = []

    async def sender(chat_id, text, reply_to=None, **kwargs):
        sent.append(text)
        return SimpleNamespace(message_id=9600)

    original_marker = md._mark_step_attempt
    fired = {"done": False}

    async def delete_during_marker(db_, **kwargs):
        if not fired["done"]:
            fired["done"] = True
            await stack.lifecycle.handle_message(
                chat_id=CHAT, user_id=TARGET, message_id=51,
                event_time=NOW)
        return await original_marker(db_, **kwargs)

    monkeypatch.setattr(md, "_mark_step_attempt", delete_during_marker)
    runner = md.DirectiveRunner(
        stack.db, executor=md.build_tool_executor(
            object(), stack.bot, sender=sender, db=stack.db),
        worker_id="race2-runner")
    await runner.run_once(now=NOW + 1)
    assert sent == []
    cur = await stack.db.db.execute(
        "SELECT state, reason FROM action_directive_steps "
        "WHERE directive_id=?", (made.directive.directive_id,))
    steps = [dict(r) for r in await cur.fetchall()]
    assert steps and any(
        row["state"] == md.STEP_SKIPPED
        and row["reason"] == "source_message_deleted" for row in steps)
    directive = await md.get_directive(stack.db, made.directive.directive_id)
    assert directive.state == md.STATE_ACTIVE
