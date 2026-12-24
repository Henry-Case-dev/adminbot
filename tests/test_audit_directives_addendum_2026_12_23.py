"""Audit 2026-12-23: addressees, directives/events and cooperative moderation."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
import pytest_asyncio

from services import action_grants as grants
from services import action_runtime as ar
from services import addressee_resolution as addrs
from services import chart_renderer as charts
from services import chat_links
from services import capability_catalog
from services import event_ingress
from services import managed_directives as md
from services import moderation_interaction as interaction
from services import shop_grants
from services import shop_moderation_intent as moderation
from services import shop_task_plan as stp
from services.database import DatabaseService
from services.shop_vote_lifecycle import (
    ActionGrantsVotePort, ShopVoteLifecycle,
)
from services.shop_votes import (
    KIND_MODERATION, RULE_ACTIVE, VOTE_EXECUTING, ShopVoteStore, VoteRecord,
)
from tests.test_moderation_production_fix import (
    BUYER, CHAT, NOW, TARGET, OrdersAdapter, StatefulBot, _make_vote,
)
from tests.test_managed_directives import _issue


def test_task_author_requires_grounded_identity_not_model_ref_order_or_all():
    roster = addrs.AddresseeRoster((
        addrs.AddresseeCandidate(ref="p1", user_id=101, name="Леха",
                                 username="alex_one", membership_status="member"),
        addrs.AddresseeCandidate(ref="p2", user_id=102, name="Леха",
                                 username="alex_two", membership_status="member"),
    ), identity_complete=True)
    now = int(NOW) + 3600
    base = {
        "steps": [{"action": "deliver", "text": "фото"}],
        "trigger": {"kind": "event", "event": "message", "every_n": 5},
        "expires_at": now,
        "targets": {"addressed_ref": "p1"},
    }
    request = "Бот отправляй эту картинку на каждое 5ое сообщение Лехи"
    for author in ("p1", "p2", "all"):
        plan = json.loads(json.dumps(base))
        plan["trigger"]["author"] = author
        result = stp.validate_plan(
            plan, allowed_tools=set(), now=int(NOW), roster=roster,
            request_text=request)
        assert result.plan is None
        assert result.clarification is not None
    # Direct current @username is authoritative regardless of swapped ref.
    plan = json.loads(json.dumps(base))
    plan["trigger"].update({"author": "p1", "author_mention": "@alex_two"})
    result = stp.validate_plan(
        plan, allowed_tools=set(), now=int(NOW), roster=roster,
        request_text="Бот @alex_two пишет — на каждое сообщение @alex_two")
    assert result.ok, result
    assert result.plan["trigger"]["user_id"] == 102
    # Shared name/alias and login component across different IDs stay all.
    shared = addrs.AddresseeRoster((
        addrs.AddresseeCandidate(ref="p1", user_id=201, name="Алина",
                                 username="x201", membership_status="member"),
        addrs.AddresseeCandidate(ref="p2", user_id=202, name="Ирина",
                                 username="Alina_789", membership_status="member"),
    ), identity_complete=True)
    result = stp.validate_plan(
        plan, allowed_tools=set(), now=int(NOW), roster=shared,
        request_text="Бот @x201 — на сообщения Алины")
    assert result.plan is None and result.clarification is not None
    assert len(result.clarification.options) == 2


def test_task_target_numeric_without_typed_request_is_not_trusted():
    now = int(NOW) + 3600
    plan = {"steps": [{"action": "deliver", "text": "ok"}],
            "trigger": {"kind": "at", "at": now}, "expires_at": now,
            "targets": {"addressed_user_id": 997}}
    result = stp.validate_plan(
        plan, allowed_tools=set(), now=int(NOW), roster=None,
        request_text="Передай отчёт через час")
    assert result.plan is None and result.clarification is not None


def test_indefinite_event_plan_survives_validation_and_persistence():
    now = int(NOW)
    plan = {
        "steps": [{"action": "deliver", "media": {"asset_id": "med_" + "a" * 32},
                   "reply_to": {"$ref": "event.message_id"}}],
        "trigger": {"kind": "event", "event": "message", "every_n": 5,
                    "source": "message", "user_id": TARGET},
        "indefinite": True,
    }
    result = stp.validate_plan(
        plan, allowed_tools=set(), now=now, roster=None,
        request_text="отвечай этим фото до отмены")
    assert result.ok, result
    assert result.plan["indefinite"] is True
    assert result.plan["expires_at"] is None


def _recording_executor():
    async def _exec(step, ctx):
        return {"ok": True, "result": {"ok": True, "text": "done"}}
    return _exec


@pytest.mark.asyncio
async def test_event_targeted_query_boundaries_and_registered_order(tmp_path):
    db = DatabaseService(str(tmp_path / "events.db"))
    await db.initialize()
    try:
        grant = await _issue(db, chat=CHAT)
        # 201 unrelated active directives before the one target row.
        for index in range(201):
            made = await md.create_directive(
                db, owner_user_id=501, chat_id=CHAT,
                steps=[{"action": "noop"}],
                trigger={"kind": "event", "event": "message",
                         "user_id": 10_000 + index},
                grant_id=grant.grant_id, grant_generation=grant.generation,
                expires_at=NOW + 10**6,
                idempotency_key=f"unrelated-{index}", now=NOW)
            assert made.ok, made.reason_code
        made = await md.create_directive(
            db, owner_user_id=501, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "x"}],
            trigger={"kind": "event", "event": "message",
                     "user_id": TARGET, "every_n": 1},
            grant_id=grant.grant_id, grant_generation=grant.generation,
            indefinite=True, idempotency_key="target-event", now=NOW)
        assert made.ok, made.reason_code
        assert made.directive.indefinite is True
        assert made.directive.expires_at is None
        # Event before activation boundary is ignored; events after expiry too.
        early = await md.notify_event(
            db, {"kind": "message", "chat_id": CHAT, "user_id": TARGET,
                 "message_id": 1, "event_at": NOW - 1,
                 "event_key": "m1"}, now=NOW)
        assert made.directive.directive_id not in early.scheduled
        ok1 = await md.notify_event(
            db, {"kind": "message", "chat_id": CHAT, "user_id": TARGET,
                 "message_id": 2, "event_at": NOW + 1,
                 "event_key": "m2"}, now=NOW + 1)
        assert ok1.scheduled == (made.directive.directive_id,)
        dup = await md.notify_event(
            db, {"kind": "message", "chat_id": CHAT, "user_id": TARGET,
                 "message_id": 2, "event_at": NOW + 2,
                 "event_key": "m2"}, now=NOW + 2)
        assert dup.scheduled == () and dup.duplicates
        ok2 = await md.notify_event(
            db, {"kind": "message", "chat_id": CHAT, "user_id": TARGET,
                 "message_id": 3, "event_at": NOW + 3,
                 "event_key": "m3"}, now=NOW + 3)
        assert ok2.scheduled == (made.directive.directive_id,)
        # m2 is the first pending occurrence for the indefinite rule.
        from services import managed_directives as mdm
        pending = await mdm._next_pending_event(
            db, made.directive.directive_id, revision=1)
        assert pending["event_key"] == "m2"
        # Same timestamp but event keys lexicographically reversed: real
        # registration order (rowid) wins, not the string key.
        ok_b = await md.notify_event(
            db, {"kind": "message", "chat_id": CHAT, "user_id": TARGET,
                 "message_id": 4, "event_at": NOW + 4,
                 "event_key": "z-event"}, now=NOW + 4)
        ok_a = await md.notify_event(
            db, {"kind": "message", "chat_id": CHAT, "user_id": TARGET,
                 "message_id": 5, "event_at": NOW + 4,
                 "event_key": "a-event"}, now=NOW + 4)
        # First pending is still m2; execute it to make the pair next.
        assert ok_b.scheduled and ok_a.scheduled
        runner = md.DirectiveRunner(
            db, executor=_recording_executor(), worker_id="test")
        await runner.run_directive(made.directive.directive_id, now=NOW + 5)
        await runner.run_directive(made.directive.directive_id, now=NOW + 6)
        pending2 = await mdm._next_pending_event(
            db, made.directive.directive_id, revision=1)
        assert pending2["event_key"] == "z-event"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_event_ingress_registers_minimal_fact_and_drains_once(tmp_path):
    db = DatabaseService(str(tmp_path / "ingress.db"))
    await db.initialize()
    try:
        event_ingress.configure(db=db)
        msg = SimpleNamespace(
            message_id=77, chat=SimpleNamespace(id=CHAT),
            from_user=SimpleNamespace(id=TARGET, is_bot=False),
            sender_chat=None, date=SimpleNamespace(timestamp=lambda: NOW),
            message_thread_id=9, media_group_id=None, photo=None,
            video=None, animation=None, voice=None, audio=None,
            video_note=None, document=None, sticker=None,
            text="hello", caption=None, new_chat_members=None,
            left_chat_member=None, reply_to_message=None)
        update = SimpleNamespace(
            update_id=7001, event_type="message", message=msg,
            chat_member=None, chat_join_request=None)
        assert event_ingress.is_gate_critical(update) is True
        assert await event_ingress.register_update(db, update, now=NOW)
        assert await event_ingress.pending_count(db) == 1
        # Duplicate update_id is idempotent.
        await event_ingress.register_update(db, update, now=NOW)
        assert await event_ingress.pending_count(db) == 1
        processed = await event_ingress.drain_pending(db, now=NOW)
        assert processed == 1
        assert await event_ingress.pending_count(db) == 0
    finally:
        event_ingress._RUNTIME["configured"] = False
        await db.close()


@pytest_asyncio.fixture()
async def rule_stack(tmp_path):
    path = str(tmp_path / "rules.db")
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
                          bot=bot, lifecycle=lifecycle)
    vote_store.close()
    store.close()
    await db.close()


@pytest.mark.asyncio
async def test_delete_new_indefinite_rule_and_dedup_cadence(rule_stack):
    stack = rule_stack
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="indef-rule", capability="delete_new_messages",
        indefinite=True)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    rule = stack.vote_store.active_rules(CHAT, TARGET)[0]
    assert rule.expires_at == 0
    # N=2: 10,11,10,12 -> 3 unique, only 11 deleted.
    stack.store  # keep fixture
    # Change cadence atomically through DB to N=2 for this existing rule.
    with stack.vote_store.atomic():
        stack.vote_store._conn.execute(
            "UPDATE shop_moderation_rules SET cadence=2, seen_count=0, "
            "matched_count=0 WHERE rule_id=?", (rule.rule_id,))
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=10) is False
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=11) is True
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=10) is False
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=12) is False
    stored = stack.vote_store.rule(rule.rule_id)
    assert stored.state == RULE_ACTIVE
    assert stored.seen_count == 3
    assert [c for c in stack.bot.calls if c[0] == "delete"] == [
        ("delete", {"chat_id": CHAT, "message_id": 11})]


@pytest.mark.asyncio
async def test_rule_429_keeps_series_and_retry_after_respected(rule_stack):
    stack = rule_stack
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="rule-429", capability="delete_new_messages",
        duration=3600)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    rule = stack.vote_store.active_rules(CHAT, TARGET)[0]
    calls = []

    class RetryAfter(Exception):
        def __init__(self, seconds):
            self.retry_after = seconds

    original_delete = stack.bot.delete_message

    async def flaky_delete(chat_id, message_id):
        calls.append(message_id)
        if len(calls) == 1:
            raise RetryAfter(15)
        return await original_delete(chat_id, message_id)

    stack.bot.delete_message = flaky_delete
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=41) is False
    # Not failed; next event before retry window does not call Telegram.
    assert stack.vote_store.rule(rule.rule_id).state == RULE_ACTIVE
    # A different object is still a fresh event; the failed object keeps its
    # Retry-After and is not retried before the provider delay.
    await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=42)
    assert calls == [41, 42]
    assert await stack.lifecycle.retry_rule_deletions() == 0
    assert calls == [41, 42]
    stack.lifecycle._now = lambda: NOW + 16
    retried = await stack.lifecycle.retry_rule_deletions()
    assert retried == 1
    assert calls == [41, 42, 41]


@pytest.mark.asyncio
async def test_two_rules_same_message_one_physical_delete(rule_stack):
    from services.shop_votes import ModerationRule
    stack = rule_stack
    stack.bot.seed_member()
    for index in (1, 2):
        stack.vote_store.create_rule(ModerationRule(
            rule_id=f"r{index}", vote_id=f"v{index}", order_id=f"o{index}",
            grant_id=f"g{index}", chat_id=CHAT, target_user_id=TARGET,
            cadence=1, state=RULE_ACTIVE, activated_at=NOW,
            expires_at=NOW + 3600))
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=31) is True
    deletes = [c for c in stack.bot.calls if c[0] == "delete"]
    assert deletes == [("delete", {"chat_id": CHAT, "message_id": 31})]
    assert stack.vote_store.rule("r1").seen_count == 1
    assert stack.vote_store.rule("r2").seen_count == 1
    assert stack.vote_store.message_deletion(CHAT, 31)["state"] == "applied"


@pytest.mark.asyncio
async def test_delete_error_classification_is_distinct_and_rule_continues(
        rule_stack):
    stack = rule_stack
    stack.bot.seed_member()
    _, vote = await _make_vote(
        stack, vote_id="rule-error", capability="delete_new_messages",
        duration=3600)
    assert await stack.lifecycle._apply_moderation(vote, {}, NOW) is True
    rule = stack.vote_store.active_rules(CHAT, TARGET)[0]

    async def errors(chat_id, message_id):
        raise RuntimeError("Bad Request: message can't be deleted")

    stack.bot.delete_message = errors
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=51) is False
    assert stack.vote_store.rule(rule.rule_id).state == RULE_ACTIVE
    assert stack.vote_store.message_deletion(CHAT, 51)["state"] in (
        "failed", "unknown")
    # A local undeletable message does not consume the next N-th event.
    async def delete_ok(chat_id, message_id):
        stack.bot.deleted.add((chat_id, message_id))
        stack.bot.calls.append(("delete", {"chat_id": chat_id,
                                            "message_id": message_id}))
    stack.bot.delete_message = delete_ok
    assert await stack.lifecycle.handle_message(
        chat_id=CHAT, user_id=TARGET, message_id=52) is True
    assert stack.vote_store.rule(rule.rule_id).seen_count == 2


def test_delete_failure_reasons_are_distinct():
    from aiogram.exceptions import TelegramBadRequest
    for text, expected in (
            ("Bad Request: message to delete not found", "message_not_found"),
            ("Bad Request: message can't be deleted", "message_undeletable"),
            ("Bad Request: MESSAGE_ID_INVALID", "message_id_invalid"),
            ("Bad Request: message is too old", "message_too_old")):
        assert moderation.classify_telegram_failure(
            TelegramBadRequest(method=None, message=text),
            moderation.CAP_DELETE_MESSAGE) == expected


@pytest.mark.asyncio
async def test_join_trigger_publishes_once_per_obligation(rule_stack):
    from services import moderation_deferred
    stack = rule_stack
    stack.bot.seed_member()
    # Two prepared deferred obligations for one target/chat.
    for cap in ("mute", "media_restrict"):
        grant = await grants.issue_grant(
            stack.db, kind=grants.KIND_MODERATION, owner_user_id=BUYER,
            chat_id=CHAT, capabilities=("shop_moderation_action",),
            scope={"params": {"capability": cap}},
            source_kind=grants.SOURCE_SYSTEM, ttl_seconds=800 * 86400,
            now=NOW)
        from services import effect_authority
        authority = effect_authority.AuthorityContext(
            obligation_id=f"ob-{cap}", grant_id=grant.grant.grant_id,
            grant_generation=grant.grant.generation,
            scope_key=grants.scope_key_for(CHAT),
            capability="shop_moderation_action",
            target={"capability": cap, "target_user_id": TARGET,
                    "chat_id": CHAT},
            operation_key=f"op-{cap}", actor_user_id=BUYER, basis="system")
        directive_id, reason = await moderation_deferred.create_deferred_directive(
            stack.db, authority=authority, order_id=f"o-{cap}",
            vote_id=f"v-{cap}", chat_id=CHAT, owner_user_id=BUYER,
            execution_intent={"capability": cap, "target_user_id": TARGET,
                              "indefinite": True},
            until_ts=None, reason="target_absent", now=NOW,
            idempotency_key=f"defer-{cap}")
        assert directive_id, reason
    await moderation_deferred.trigger_deferred_for_target(
        stack.db, stack.bot, chat_id=CHAT, user_id=TARGET,
        event_key="presence:one", now=NOW + 5)
    cursor = await stack.db.db.execute(
        "SELECT COUNT(*) FROM action_directive_events")
    row = await cursor.fetchone()
    assert int(row[0]) == 2


def test_typed_outputs_addresses_explicit_result_and_set_order():
    from services import action_runtime as arx
    chat = CHAT
    a = arx.ArtifactRef(ref_id="asset-a", chat_scope=chat,
                        producer="media_store", origin="photo")
    b = arx.ArtifactRef(ref_id="asset-b", chat_scope=chat,
                        producer="media_store", origin="photo")
    outs = arx.TypedOutputs(step_id="s", artifacts=(a, b))
    reason, value = arx.resolve_output(
        outs, arx.OUTPUT_ARTIFACT, chat_id=chat, index=1)
    assert reason == "" and value.ref_id == "asset-b"
    reason, value = arx.resolve_output(
        outs, arx.OUTPUT_ARTIFACT, chat_id=chat, ref_id="asset-a")
    assert reason == "" and value.ref_id == "asset-a"
    reason, _ = arx.resolve_output(
        outs, arx.OUTPUT_ARTIFACT, chat_id=chat)
    assert reason == arx.REASON_INVALID_DEPENDENCY
    reason, values = arx.resolve_outputs(
        outs, arx.OUTPUT_ARTIFACT, chat_id=chat)
    assert reason == "" and [v.ref_id for v in values] == [
        "asset-a", "asset-b"]


def test_chart_renderer_is_typed_and_changes_with_data(tmp_path, monkeypatch):
    assert capability_catalog.declaration_for_tool("render_chart") is not None
    spec1, reason = charts.normalize_spec({
        "chart_type": "bar", "title": "Test", "unit": "%",
        "series": [{"label": "A", "points": [
            {"x": "2023", "y": 10}, {"x": "2024", "y": 20}]}]})
    spec2, reason2 = charts.normalize_spec({
        "chart_type": "bar", "title": "Test", "unit": "%",
        "series": [{"label": "A", "points": [
            {"x": "2023", "y": 10}, {"x": "2024", "y": 90}]}]})
    assert reason == "" and reason2 == ""
    png1 = charts.render_png(spec1)
    png2 = charts.render_png(spec2)
    assert png1.startswith(b"\x89PNG\r\n\x1a\n")
    assert png1 != png2


@pytest.mark.asyncio
async def test_new_chart_capability_combines_with_send_media_for_a_novel_goal(
        tmp_path, monkeypatch):
    """One added typed tool works inside a novel data->chart->delivery chain."""
    from services import universal_capabilities as uc
    from services.tool_router import ToolContext
    from tests.test_shop_universal_media_events_01 import _virtual_bot

    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    db = DatabaseService(str(tmp_path / "combo.db"))
    await db.initialize()
    try:
        bot, session = _virtual_bot()
        ctx = ToolContext(CHAT, "сравни числа и пришли график", bot=bot,
                          user_id=BUYER)
        ctx.current_plan_step = "chart"

        class Router:
            deps = SimpleNamespace(db=db)

            async def dispatch(self, name, arguments, context):
                if name == "render_chart":
                    return await uc.render_chart(self, arguments, context)
                if name == "send_media":
                    return await uc.send_media(self, arguments, context)
                return json.dumps({"status": "error", "reason": "unsupported"})

        router = Router()
        chart1 = json.loads(await router.dispatch(
            "render_chart", {"chart_type": "line", "title": "Rates",
                             "series": [{"label": "A", "points": [
                                 {"x": "Q1", "y": 2.0},
                                 {"x": "Q2", "y": 4.0}]}]}, ctx))
        assert chart1["status"] == "ok", chart1
        first_asset = chart1["artifact"]["asset_id"]
        sent = json.loads(await router.dispatch(
            "send_media", {"media": chart1["artifact_ref"]}, ctx))
        assert sent["status"] == "success", sent
        assert len(session.media_sent) == 1
        assert session.media_sent[0]["data"].startswith(b"\x89PNG")
        # Changing a data point changes the artifact/file (source -> file).
        chart2 = json.loads(await router.dispatch(
            "render_chart", {"chart_type": "line", "title": "Rates",
                             "series": [{"label": "A", "points": [
                                 {"x": "Q1", "y": 2.0},
                                 {"x": "Q2", "y": 9.0}]}]}, ctx))
        assert chart2["artifact"]["asset_id"] != first_asset
        # No paid image generation was involved: tool is declared free/read.
        decl = capability_catalog.declaration_for_tool("render_chart")
        assert decl is not None and decl.payment == "none"
        assert decl.composable is True
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_goal_continuation_resumes_remaining_steps_after_confirmed_action(
        tmp_path):
    from services import action_continuations as ac
    db = DatabaseService(str(tmp_path / "cont.db"))
    await db.initialize()
    try:
        cid = await ac.register_continuation(
            db, chat_id=CHAT, user_id=BUYER, goal_text="сделай действие и пришли",
            pending_tool="shop_service_request", service_id="moderation",
            remaining_steps=[{"step_id": "after", "tool": "send_message",
                              "arguments": {"text": "готово"}}],
            checkout_kind="intake", checkout_id="sess-cont",
            order_intent_id="order-cont", checkout_chat_id=CHAT,
            checkout_revision=1, checkout_action="mute",
            now=NOW)
        assert cid
        from services.shop_store import SHOP_ORDERS_DDL
        await db.db.execute(SHOP_ORDERS_DDL)
        await db.db.execute(
            "INSERT OR REPLACE INTO shop_orders (order_id, product_key, "
            "buyer_user_id, chat_id, origin_chat_id, status, financial_state, "
            "draft_revision, version, quote_json, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("order-cont", "moderation", BUYER, CHAT, CHAT, "completed",
             "zero_price", 0, 1,
             json.dumps({"terms": {"checkout_confirmation": {
                 "revision": 1, "action": "mute"}}}),
             "2026-12-23T00:00:00+00:00", "2026-12-23T00:00:00+00:00"))
        await db.db.commit()
        calls = []

        class Router:
            async def dispatch(self, name, arguments, context):
                calls.append((name, dict(arguments), context.user_id))
                return json.dumps({"status": "success",
                                   "message_id": 77, "chat_id": CHAT})

        outcomes = await ac.resume_for_target(
            db, chat_id=CHAT, user_id=BUYER, router=Router(),
            order_id="order-cont",
            action_result={"status": "success", "ref": "action:done"},
            now=NOW + 1)
        assert outcomes and outcomes[0]["state"] == "done"
        assert calls == [("send_message", {"text": "готово"}, BUYER)]
        assert await ac.list_waiting(
            db, chat_id=CHAT, user_id=BUYER, order_id="order-cont") == []
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_delete_message_precheck_rejects_old_object_before_sale():
    old_message_date = NOW - 48 * 3600 - 1
    bot = StatefulBot()
    bot.seed_member()
    from services.database import DatabaseService
    import tempfile
    from pathlib import Path as _Path
    with tempfile.TemporaryDirectory() as tmp:
        db = DatabaseService(str(_Path(tmp) / "assess.db"))
        await db.initialize()
        try:
            assessment = await moderation.assess_intent_detailed(
                bot, db, chat_id=CHAT,
                intent={"capability": "delete_message", "message_id": 88,
                        "message_date": old_message_date}, now=NOW)
            assert assessment.applicable is False
            assert assessment.reason == "message_too_old"
        finally:
            await db.close()
    with tempfile.TemporaryDirectory() as tmp:
        db = DatabaseService(str(_Path(tmp) / "assess2.db"))
        await db.initialize()
        try:
            assessment = await moderation.assess_intent_detailed(
                bot, db, chat_id=CHAT,
                intent={"capability": "delete_message", "message_id": 89,
                        "message_date": NOW - 10,
                        "message_thread_id": 7, "thread_id": 8}, now=NOW)
            assert assessment.applicable is False
            assert assessment.reason == "thread_mismatch"
        finally:
            await db.close()


@pytest.mark.asyncio
async def test_directional_chat_links_revocation_and_expiry(tmp_path):
    db = DatabaseService(str(tmp_path / "links.db"))
    await db.initialize()
    try:
        class Bot:
            async def get_chat_member(self, chat_id, user_id):
                return SimpleNamespace(status="administrator")
        bot = Bot()
        link, reason = await chat_links.create_link(
            db, actor_user_id=9, source_chat_id=-1001,
            target_chat_id=-1002, permissions={"read": True, "transfer": True},
            topics=[5], initiators=[7], data_classes=["text"], bot=bot,
            now=NOW)
        assert link is not None, reason
        ok, reason, _ = await chat_links.authorize(
            db, source_chat_id=-1001, target_chat_id=-1002,
            action="read", user_id=7, topic_id=5, data_class="text", now=NOW)
        assert ok, reason
        # Reverse and transitive directions are not implied.
        for src, dst in ((-1002, -1001), (-1001, -1003)):
            ok, reason, _ = await chat_links.authorize(
                db, source_chat_id=src, target_chat_id=dst,
                action="read", user_id=7, topic_id=5,
                data_class="text", now=NOW)
            assert not ok and reason == "no_link"
        # Inaccessible chat list does not leak its name/id.
        visible = await chat_links.list_links(
            db, chat_id=-1001, accessible_chat_ids={-1001})
        assert visible == []
        assert await chat_links.revoke_link(
            db, link["link_id"], actor_user_id=9, reason="stop", now=NOW + 1)
        ok, reason, _ = await chat_links.authorize(
            db, source_chat_id=-1001, target_chat_id=-1002,
            action="read", user_id=7, topic_id=5, data_class="text",
            now=NOW + 2)
        assert not ok
    finally:
        await db.close()


def test_search_handler_has_full_goal_delegation_hook():
    from handlers import search
    assert callable(search._delegate_full_goal_to_direct)


def test_simple_search_plan_keeps_fast_path_while_composite_stays_direct():
    from services import direct_chat_service as dcs
    from services import direct_l1 as l1
    ordinary = l1.REQUEST_KIND_ORDINARY
    simple = l1.L1Plan(action="reply", request_kind=ordinary, source="llm")
    assert dcs._is_simple_explicit_search_plan(
        "Бот, найди расписание встречи", simple, "reply", ordinary)
    with_web = l1.L1Plan(action="reply", request_kind=ordinary,
                         capabilities_needed=("web_search",), source="llm")
    assert dcs._is_simple_explicit_search_plan(
        "Бот, найди расписание встречи", with_web, "reply", ordinary)
    composite = l1.L1Plan(
        action="reply", request_kind=ordinary,
        capabilities_needed=("web_search", "render_chart"), source="llm")
    assert not dcs._is_simple_explicit_search_plan(
        "Бот, найди числа и построй график", composite, "reply", ordinary)
    clarify = l1.L1Plan(action="reply", request_kind=ordinary,
                        needs_clarification=True, source="llm")
    assert not dcs._is_simple_explicit_search_plan(
        "Бот, найди что-нибудь", clarify, "reply", ordinary)
    assert not dcs._is_simple_explicit_search_plan(
        "Бот, проверь новости", simple, "reply", ordinary)
