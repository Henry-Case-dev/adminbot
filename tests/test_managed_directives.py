"""EPIC-LIVING-PERSONALITY v0.6 §6 — durable managed directives.

Contract under test (not implementation):

* a directive is durable and bound to owner, chat scope, revision, trigger,
  typed steps and an existing real grant;
* lifecycle changes are compare-and-set; cancelled/expired directives never
  execute their deferred work;
* every executed step goes through the grant gate, managed-action gate and
  per-step consumption, and records audit;
* composite chains resume after the last confirmed step, a failing middle
  step skips the remainder truthfully, and two schedulers never run one step
  twice;
* event-triggered directives use the existing event path, dedup by source
  event key, and execute in the triggering chat;
* a stopped scope blocks execution; stop/expiry/cancel/plan/start/step/
  delivered events are structured logs.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid

import pytest
import pytest_asyncio

from services import action_grants as grants
from services import managed_directives as md
from services.database import DatabaseService

NOW = 1_700_000_000
CHAT = -1001234567890
OTHER_CHAT = -1009999999999
USER = 501
OTHER_USER = 502


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "directives.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


async def _issue(db, *, chat=CHAT, owner=USER, scope=None,
                 order=None, now=NOW):
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=owner,
        chat_id=chat,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope=scope if scope is not None
        else {"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id=order or ("order-" + uuid.uuid4().hex),
        ttl_seconds=3600, now=now)
    assert result.issued and result.grant is not None
    return result.grant


async def _create(db, grant, *, steps=None, trigger=None, chat=CHAT,
                  owner=USER, limits=None, expires_at=None,
                  admin_verified=None, source_text="", now=NOW,
                  starts_at=None):
    return await md.create_directive(
        db, owner_user_id=owner, chat_id=chat,
        steps=steps or [{"action": "noop"}],
        trigger=trigger or {"kind": "at", "at": now - 10},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        limits=limits, expires_at=expires_at,
        admin_verified=(chat is None if admin_verified is None
                        else admin_verified),
        source_text=source_text, now=now, starts_at=starts_at)


class Recorder:
    def __init__(self, outcomes=None):
        self.calls = []
        self.outcomes = outcomes or {}

    async def __call__(self, step, ctx):
        self.calls.append((ctx.step_index, ctx.chat_id, step))
        outcome = self.outcomes.get(ctx.step_index, {"ok": True})
        return dict(outcome)


async def _step_states(db, directive_id):
    cursor = await db.db.execute(
        "SELECT occurrence, step_index, state FROM %s WHERE directive_id=?"
        % md.ACTION_DIRECTIVE_STEPS_TABLE, (directive_id,))
    return {(int(row["occurrence"]), int(row["step_index"])): row["state"]
            for row in await cursor.fetchall()}


async def _step_state(db, directive, index):
    row = await md.get_step(db, directive.directive_id,
                            revision=directive.revision,
                            occurrence=directive.run_count,
                            step_index=index)
    return None if row is None else row["state"]


async def _audit_actions(db, directive_id):
    cursor = await db.db.execute(
        "SELECT action, state, reason, step_index FROM %s "
        "WHERE directive_id=? ORDER BY audit_id" % (
            md.ACTION_DIRECTIVE_AUDIT_TABLE), (directive_id,))
    return [dict(row) for row in await cursor.fetchall()]


@pytest.mark.asyncio
async def test_migration_adds_directives_schema_v54(tmp_path):
    service = DatabaseService(str(tmp_path / "migration.db"))
    await service.initialize()
    try:
        cursor = await service.db.execute("PRAGMA user_version")
        row = await cursor.fetchone()
        # Assembly 2.58.297: v54 is followed by v55/v56/v57; the directives
        # step itself is still applied exactly once at its own version.
        head = max(step.version for step in DatabaseService.migration_steps())
        assert int(row[0]) == head
        assert md.DIRECTIVES_SCHEMA_VERSION == 54
        cursor = await service.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")
        names = {str(r["name"]) for r in await cursor.fetchall()}
        assert {md.ACTION_DIRECTIVES_TABLE, md.ACTION_DIRECTIVE_STEPS_TABLE,
                md.ACTION_DIRECTIVE_EVENTS_TABLE,
                md.ACTION_DIRECTIVE_AUDIT_TABLE} <= names
        cursor = await service.db.execute(
            "SELECT name FROM schema_migrations WHERE version=?",
            (md.DIRECTIVES_SCHEMA_VERSION,))
        applied = await cursor.fetchone()
        assert applied is not None
        assert applied["name"] == md.DIRECTIVES_MIGRATION_STEP_NAME
    finally:
        await service.close()


@pytest.mark.asyncio
async def test_create_binds_grant_and_records_plan_audit(db, caplog):
    grant = await _issue(db)
    caplog.set_level(logging.INFO, logger="services.managed_directives")
    result = await _create(db, grant, source_text="напомни")
    assert result.ok and result.created
    directive = result.directive
    assert directive.scope_key == "chat:%d" % CHAT
    assert directive.state == md.STATE_ACTIVE
    assert directive.revision == 1 and directive.generation == 1
    assert directive.grant_id == grant.grant_id
    assert directive.steps == ({"action": "noop"},)
    audit = await _audit_actions(db, directive.directive_id)
    assert any(row["action"] == "create" for row in audit)
    assert "directive.planned" in caplog.text


@pytest.mark.asyncio
async def test_global_scope_requires_admin_proof_and_role_matching_grant(db):
    chat_grant = await _issue(db)
    denied = await _create(db, chat_grant, chat=None, admin_verified=False)
    assert not denied.ok
    assert denied.reason_code == md.REASON_DIRECTIVE_SCOPE_DENIED

    mismatch = await _create(db, chat_grant, chat=None, admin_verified=True)
    assert not mismatch.ok
    assert mismatch.reason_code == md.REASON_DIRECTIVE_GRANT_MISMATCH

    global_grant = await _issue(db, chat=None, scope={"global": True})
    created = await _create(db, global_grant, chat=None, admin_verified=True)
    assert created.ok
    assert created.directive.scope_key == grants.SCOPE_GLOBAL
    listed = await md.list_for_chat(db, OTHER_CHAT)
    assert created.directive.directive_id in {
        item.directive_id for item in listed}


@pytest.mark.asyncio
async def test_update_and_lifecycle_use_compare_and_set(db):
    grant = await _issue(db)
    created = (await _create(db, grant)).directive

    updated = await md.update_directive(
        db, created.directive_id, expected_revision=1,
        steps=[{"action": "noop"}, {"action": "noop"}], now=NOW)
    assert updated.ok
    assert updated.directive.revision == 2
    assert updated.directive.generation == 2

    stale = await md.update_directive(
        db, created.directive_id, expected_revision=1,
        steps=[{"action": "noop"}], now=NOW)
    assert not stale.ok
    assert stale.reason_code == md.REASON_DIRECTIVE_CAS_CONFLICT

    wrong_gen = await md.pause_directive(
        db, created.directive_id, expected_generation=1, now=NOW)
    assert not wrong_gen.ok
    assert wrong_gen.reason_code == md.REASON_DIRECTIVE_CAS_CONFLICT

    paused = await md.pause_directive(
        db, created.directive_id, expected_generation=2, now=NOW)
    assert paused.ok and paused.directive.state == md.STATE_PAUSED
    resumed = await md.resume_directive(
        db, created.directive_id,
        expected_generation=paused.directive.generation, now=NOW)
    assert resumed.ok and resumed.directive.state == md.STATE_ACTIVE
    cancelled = await md.cancel_directive(
        db, created.directive_id,
        expected_generation=resumed.directive.generation, now=NOW)
    assert cancelled.ok and cancelled.directive.state == md.STATE_CANCELLED
    again = await md.cancel_directive(db, created.directive_id, now=NOW)
    assert again.ok and again.directive.state == md.STATE_CANCELLED
    invalid_resume = await md.resume_directive(
        db, created.directive_id, now=NOW)
    assert not invalid_resume.ok
    assert invalid_resume.reason_code == md.REASON_DIRECTIVE_STATE_INVALID

    actions = {row["action"] for row in await _audit_actions(
        db, created.directive_id)}
    assert {"create", "update", "pause", "resume", "cancel"} <= actions


@pytest.mark.asyncio
async def test_scope_isolation_global_and_chat_event_directives(db):
    global_grant = await _issue(db, chat=None, scope={"global": True})
    global_directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 3}, expires_at=NOW + 3600)).directive
    chat_grant = await _issue(db)
    chat_directive = (await _create(
        db, chat_grant, trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 3}, expires_at=NOW + 3600)).directive

    event = {"kind": "photo", "kinds": ["message", "photo"],
             "chat_id": CHAT, "user_id": USER, "message_id": 10,
             "event_key": "msg:10", "has_media": True,
             "media_kind": "photo"}
    first = await md.notify_event(db, event, now=NOW)
    assert set(first.scheduled) == {global_directive.directive_id,
                                    chat_directive.directive_id}

    other = dict(event, chat_id=OTHER_CHAT, message_id=11,
                 event_key="msg:11")
    second = await md.notify_event(db, other, now=NOW)
    assert set(second.scheduled) == {global_directive.directive_id}

    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    await runner.run_due(now=NOW, limit=10)
    # Global rule executed in the triggering chat, not chat-less.
    assert (0, CHAT, {"action": "noop"}) in recorder.calls
    assert (0, OTHER_CHAT, {"action": "noop"}) in recorder.calls
    assert (0, CHAT, {"action": "noop"}) in recorder.calls
    assert len(recorder.calls) == 3


@pytest.mark.asyncio
async def test_stop_blocks_scheduled_step_and_logs_stopped(db, caplog):
    grant = await _issue(db)
    directive = (await _create(db, grant)).directive
    stop = await grants.engage_emergency_stop(
        db, scope_key=grants.scope_key_for(CHAT), reason="test",
        admin_verified=True, actor_user_id=USER, now=NOW)
    assert stop.stopped
    caplog.set_level(logging.INFO, logger="services.managed_directives")
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    result = await runner.run_once(now=NOW)
    assert result.blocked
    assert recorder.calls == []
    after = await md.get_directive(db, directive.directive_id)
    assert after.state == md.STATE_STOPPED
    assert after.reason == "emergency_stop"
    assert "directive.stopped" in caplog.text
    audit = await _audit_actions(db, directive.directive_id)
    assert any(row["action"] == "stop" and row["reason"] == "emergency_stop"
               for row in audit)


@pytest.mark.asyncio
async def test_cancel_drops_deferred_work(db, caplog):
    grant = await _issue(db)
    directive = (await _create(
        db, grant, trigger={"kind": "at", "at": NOW + 600})).directive
    caplog.set_level(logging.INFO, logger="services.managed_directives")
    cancelled = await md.cancel_directive(
        db, directive.directive_id, now=NOW)
    assert cancelled.ok and cancelled.directive.state == md.STATE_CANCELLED
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    result = await runner.run_once(now=NOW + 700)
    assert result.reason_code == md.REASON_DIRECTIVE_NO_DUE
    assert recorder.calls == []
    assert await _step_state(db, cancelled.directive, 0) == md.STEP_SKIPPED
    assert "directive.cancelled" in caplog.text


@pytest.mark.asyncio
async def test_restart_resumption_reads_durable_state(tmp_path):
    path = str(tmp_path / "restart.db")
    service = DatabaseService(path)
    await service.initialize()
    try:
        grant = await _issue(service)
        directive = (await _create(
            service, grant,
            steps=[{"action": "noop"}, {"action": "noop"}])).directive
    finally:
        await service.close()

    reopened = DatabaseService(path)
    await reopened.initialize()
    try:
        recorder = Recorder()
        runner = md.DirectiveRunner(reopened, executor=recorder,
                                    worker_id="after-restart")
        result = await runner.run_once(now=NOW)
        assert result.ok and result.steps_run == 2
        assert [call[0] for call in recorder.calls] == [0, 1]
        final = await md.get_directive(reopened, directive.directive_id)
        assert final.state == md.STATE_COMPLETED
        assert final.run_count == 1
    finally:
        await reopened.close()


@pytest.mark.asyncio
async def test_composite_chain_failing_middle_step_skips_remainder(db):
    grant = await _issue(db)
    directive = (await _create(
        db, grant,
        steps=[{"action": "noop"}, {"action": "noop"},
               {"action": "noop"}])).directive
    recorder = Recorder(outcomes={1: {"ok": False, "reason": "boom"}})
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    result = await runner.run_once(now=NOW)
    assert result.ok
    assert [call[0] for call in recorder.calls] == [0, 1]
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_FAILED
    assert final.last_error == "boom"
    assert await _step_state(db, final, 0) == md.STEP_DONE
    assert await _step_state(db, final, 1) == md.STEP_FAILED
    assert await _step_state(db, final, 2) == md.STEP_SKIPPED
    second = await runner.run_once(now=NOW + 1)
    assert second.reason_code == md.REASON_DIRECTIVE_NO_DUE
    assert [call[0] for call in recorder.calls] == [0, 1]


@pytest.mark.asyncio
async def test_event_trigger_dedup_counter_and_pending_chat(db):
    grant = await _issue(db, chat=None, scope={"global": True})
    directive = (await _create(
        db, grant, chat=None, admin_verified=True,
        trigger={"kind": "event", "event": "photo", "user_id": USER},
        limits={"max_runs": 5}, expires_at=NOW + 3600)).directive
    event = {"kind": "photo", "kinds": ["message", "photo"],
             "chat_id": CHAT, "user_id": USER, "message_id": 20,
             "event_key": "evt-20", "has_media": True,
             "media_kind": "photo"}

    wrong_user = dict(event, user_id=OTHER_USER, message_id=21,
                      event_key="evt-21")
    assert (await md.notify_event(db, wrong_user, now=NOW)).scheduled == ()

    scheduled = await md.notify_event(db, event, now=NOW)
    assert scheduled.scheduled == (directive.directive_id,)
    duplicate = await md.notify_event(db, event, now=NOW)
    assert duplicate.duplicates == (directive.directive_id,)

    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    await runner.run_once(now=NOW)
    after = await md.get_directive(db, directive.directive_id)
    assert after.event_counter == 1
    assert after.event_pending == 0
    assert recorder.calls[0][1] == CHAT
    audit = await _audit_actions(db, directive.directive_id)
    assert any(row["action"] == "event" for row in audit)


@pytest.mark.asyncio
async def test_recover_orphan_jobs_closes_previous_process_rows(db):
    from services.task_supervisor import TaskJobStore

    store = TaskJobStore(db)
    job_id = await store.enqueue(owner="managed_directives",
                                 kind="important",
                                 coalesce_key="md1-old:1:1")
    await store.mark_running(job_id)
    assert await md.recover_orphan_jobs(db) == 1
    row = await store.get(job_id)
    assert row is not None
    assert row["status"] == "cancelled"
    assert row["reason_code"] == "directive_restart"


@pytest.mark.asyncio
async def test_run_due_uses_existing_task_job_machinery(db):
    from services.task_supervisor import TaskJobStore, TaskSupervisor

    grant = await _issue(db)
    directive = (await _create(
        db, grant, steps=[{"action": "noop"}])).directive
    recorder = Recorder()
    runner = md.DirectiveRunner(
        db, executor=recorder, worker_id="supervised",
        supervisor=TaskSupervisor(), job_store=TaskJobStore(db))
    results = await runner.run_due(now=NOW)
    assert any(result.steps_run == 1 for result in results)
    cursor = await db.db.execute(
        "SELECT status, owner, kind, coalesce_key FROM task_jobs "
        "WHERE owner='managed_directives'")
    rows = [dict(row) for row in await cursor.fetchall()]
    assert len(rows) == 1
    assert rows[0]["status"] == "completed"
    assert rows[0]["kind"] == "important"
    assert directive.directive_id in rows[0]["coalesce_key"]


@pytest.mark.asyncio
async def test_two_concurrent_schedulers_do_not_run_a_step_twice(db):
    grant = await _issue(db)
    directive = (await _create(
        db, grant,
        steps=[{"action": "noop"}, {"action": "noop"},
               {"action": "noop"}])).directive
    recorder = Recorder()
    first = md.DirectiveRunner(db, executor=recorder, worker_id="a")
    second = md.DirectiveRunner(db, executor=recorder, worker_id="b")
    results = await asyncio.gather(
        first.run_once(now=NOW), second.run_once(now=NOW))
    assert sum(result.steps_run for result in results) == 3
    assert [call[0] for call in recorder.calls] == [0, 1, 2]
    assert len({call[0] for call in recorder.calls}) == 3
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED
    # Both used the same grant; every step consumed exactly one action key.
    cursor = await db.db.execute(
        "SELECT COUNT(*) AS c FROM %s WHERE grant_id=?" % (
            grants.ACTION_GRANT_USAGES_TABLE), (grant.grant_id,))
    assert int((await cursor.fetchone())["c"]) == 3


@pytest.mark.asyncio
async def test_emergency_stop_during_chain_blocks_remaining_steps(db):
    grant = await _issue(db)
    directive = (await _create(
        db, grant,
        steps=[{"action": "noop"}, {"action": "noop"},
               {"action": "noop"}])).directive
    generation = await grants.control_generation(
        db, grants.scope_key_for(CHAT))
    calls = []

    async def executor(step, ctx):
        calls.append(ctx.step_index)
        if ctx.step_index == 0:
            result = await grants.engage_emergency_stop(
                db, scope_key=grants.scope_key_for(CHAT),
                reason="mid-chain", admin_verified=True,
                actor_user_id=USER, expected_generation=generation, now=NOW)
            assert result.stopped
        return {"ok": True}

    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    result = await runner.run_once(now=NOW)
    assert result.blocked
    assert calls == [0]
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_STOPPED
    assert final.reason == "emergency_stop"
    assert await _step_state(db, final, 1) == md.STEP_SKIPPED


@pytest.mark.asyncio
async def test_stop_committed_during_attempt_marker_blocks_delivery(
        db, monkeypatch):
    """F3: a stop committed during the awaited marker must win.

    The marker is an awaited durable write between the final CAS and the
    executor. A stop that commits while it runs must leave no side effect:
    the deliver step must not reach the sender, the step must not be 'done',
    and the directive must settle 'stopped', not 'completed'.
    """
    grant = await _issue(db)
    directive = (await _create(
        db, grant, steps=[{"action": "deliver", "text": "hello"}])).directive
    generation = await grants.control_generation(
        db, grants.scope_key_for(CHAT))
    original_marker = md._mark_step_attempt
    sent = []

    async def stop_during_marker(db_, **kwargs):
        stop = await grants.engage_emergency_stop(
            db_, scope_key=grants.scope_key_for(CHAT),
            reason="during-marker", admin_verified=True,
            actor_user_id=USER, expected_generation=generation, now=NOW)
        assert stop.stopped
        return await original_marker(db_, **kwargs)

    async def sender(chat_id, text, reply_to):
        sent.append((chat_id, text, reply_to))
        return True

    monkeypatch.setattr(md, "_mark_step_attempt", stop_during_marker)
    executor = md.build_tool_executor(object(), None, sender=sender)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    result = await runner.run_once(now=NOW)

    assert sent == []
    assert result.steps_run == 0
    assert result.blocked
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_STOPPED
    assert final.reason == "emergency_stop"
    step = await md.get_step(db, directive.directive_id,
                             revision=final.revision, occurrence=0,
                             step_index=0)
    assert step["state"] == md.STEP_SKIPPED
    assert step["state"] != md.STEP_DONE


@pytest.mark.asyncio
async def test_attempt_marker_without_stop_still_delivers(db):
    """The pre-effect re-check must not block a legitimate run."""
    grant = await _issue(db)
    directive = (await _create(
        db, grant, steps=[{"action": "deliver", "text": "hello"}])).directive
    sent = []

    async def sender(chat_id, text, reply_to):
        sent.append((chat_id, text, reply_to))
        return True

    executor = md.build_tool_executor(object(), None, sender=sender)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    result = await runner.run_once(now=NOW)

    assert sent == [(CHAT, "hello", None)]
    assert result.steps_run == 1
    assert not result.blocked
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED
    step = await md.get_step(db, directive.directive_id,
                             revision=final.revision, occurrence=0,
                             step_index=0)
    assert step["state"] == md.STEP_DONE


@pytest.mark.asyncio
async def test_revoked_grant_blocks_execution(db):
    grant = await _issue(db)
    directive = (await _create(db, grant)).directive
    revoked = await grants.revoke_grant(
        db, grant.grant_id, reason="test-revoke", now=NOW)
    assert revoked
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    result = await runner.run_once(now=NOW)
    assert result.ok
    assert recorder.calls == []
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_FAILED
    assert final.last_error == grants.REASON_GRANT_REVOKED
    assert await _step_state(db, final, 0) == md.STEP_FAILED


@pytest.mark.asyncio
async def test_delivery_step_uses_server_sender_and_logs_delivered(
        db, caplog):
    grant = await _issue(db)
    directive = (await _create(
        db, grant, steps=[{"action": "deliver", "text": "привет"}])).directive
    sent = []

    async def sender(chat_id, text, reply_to):
        sent.append((chat_id, text, reply_to))
        return True

    executor = md.build_tool_executor(object(), None, sender=sender)
    caplog.set_level(logging.INFO, logger="services.managed_directives")
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    result = await runner.run_once(now=NOW)
    assert result.ok and result.steps_run == 1
    assert sent == [(CHAT, "привет", None)]
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED
    assert "directive.delivered" in caplog.text


@pytest.mark.asyncio
async def test_tool_executor_passes_server_grant_reference(db, monkeypatch):
    grant = await _issue(db)
    directive = (await _create(
        db, grant,
        steps=[{"action": "tool", "tool": "execute_web_search",
                "arguments": {"query": "x"}}])).directive
    seen = []

    class Router:
        async def dispatch(self, name, arguments, ctx):
            seen.append((name, arguments, ctx))
            return "OK"

    executor = md.build_tool_executor(Router(), None)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    await runner.run_once(now=NOW)
    assert seen
    name, arguments, ctx = seen[0]
    assert name == "execute_web_search"
    assert arguments == {"query": "x"}
    assert ctx.authorization_ref == grant.grant_id
    assert ctx.chat_id == CHAT
    assert ctx.user_id == USER


@pytest.mark.asyncio
async def test_step_arguments_cannot_bind_authority_or_chat_scope(db):
    grant = await _issue(db)
    result = await _create(
        db, grant,
        steps=[{"action": "tool", "tool": "execute_web_search",
                "arguments": {"query": "x", "chat_id": OTHER_CHAT}}])
    assert not result.ok
    assert result.reason_code == md.REASON_DIRECTIVE_STEP_INVALID


@pytest.mark.asyncio
async def test_unbounded_interval_is_rejected(db):
    grant = await _issue(db)
    result = await _create(
        db, grant, trigger={"kind": "interval", "every": 60})
    assert not result.ok
    assert result.reason_code == md.REASON_DIRECTIVE_UNBOUNDED


@pytest.mark.asyncio
async def test_crash_after_consume_does_not_replay_side_effect(tmp_path):
    """A step whose grant was consumed before the crash must not run twice."""
    path = str(tmp_path / "crash.db")
    service = DatabaseService(path)
    await service.initialize()
    try:
        grant = await _issue(service)
        directive = (await _create(
            service, grant,
            steps=[{"action": "noop"}, {"action": "noop"}])).directive
        action_key = "md1:%s:%s:%s:%s" % (
            directive.directive_id, directive.revision, 0, 0)
        claimed, _, _ = await md.claim_step(
            service, directive_id=directive.directive_id,
            expected_generation=directive.generation,
            expected_revision=directive.revision, occurrence=0,
            step_index=0, action_key=action_key, worker_id="crashed",
            lease_seconds=30, now=NOW)
        assert claimed
        consume = await grants.consume_for_action(
            service, grant.grant_id, action_key, now=NOW)
        assert consume.ok and not consume.already_consumed
    finally:
        await service.close()

    # Process restart: only the durable rows survive.
    reopened = DatabaseService(path)
    await reopened.initialize()
    try:
        recorder = Recorder()
        runner = md.DirectiveRunner(reopened, executor=recorder,
                                    worker_id="after-restart")
        result = await runner.run_once(now=NOW + 600)   # lease long expired
        assert result.ok
        assert recorder.calls == []
        final = await md.get_directive(reopened, directive.directive_id)
        assert final.state == md.STATE_FAILED
        assert final.last_error == md.REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN
        assert await _step_state(db=reopened, directive=final,
                                 index=0) == md.STEP_UNKNOWN
        assert await _step_state(db=reopened, directive=final,
                                 index=1) == md.STEP_SKIPPED
    finally:
        await reopened.close()


@pytest.mark.asyncio
async def test_crash_after_consume_respects_continue_policy(db):
    """With stop_on_failure=False the chain continues, but never re-runs."""
    grant = await _issue(db)
    directive = (await _create(
        db, grant, steps=[{"action": "noop"}, {"action": "noop"}],
        limits={"stop_on_failure": False})).directive
    action_key = "md1:%s:%s:%s:%s" % (
        directive.directive_id, directive.revision, 0, 0)
    claimed, _, _ = await md.claim_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        action_key=action_key, worker_id="crashed", lease_seconds=30, now=NOW)
    assert claimed
    assert (await grants.consume_for_action(
        db, grant.grant_id, action_key, now=NOW)).ok

    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="restarted")
    await runner.run_once(now=NOW + 600)
    assert [call[0] for call in recorder.calls] == [1]
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED
    assert (await md.get_step(
        db, directive.directive_id, revision=directive.revision,
        occurrence=0, step_index=0))["state"] == md.STEP_UNKNOWN
    assert (await md.get_step(
        db, directive.directive_id, revision=directive.revision,
        occurrence=0, step_index=1))["state"] == md.STEP_DONE


@pytest.mark.asyncio
async def test_update_limits_preserves_unknown_outcome_marker(db):
    """NB-03: an explicit limits edit must not erase an unknown step fact."""
    grant = await _issue(db)
    directive = (await _create(
        db, grant, steps=[{"action": "noop"}, {"action": "noop"}],
        limits={"stop_on_failure": False})).directive
    action_key = "md1:%s:%s:%s:%s" % (
        directive.directive_id, directive.revision, 0, 0)
    claimed, _, _ = await md.claim_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        action_key=action_key, worker_id="t", lease_seconds=30, now=NOW)
    assert claimed
    done = await md.complete_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        step_state=md.STEP_UNKNOWN,
        reason=md.REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN, now=NOW)
    assert done.ok and done.directive is not None
    assert md.outcome_unknown(done.directive)

    updated = await md.update_directive(
        db, directive.directive_id,
        expected_revision=done.directive.revision,
        expected_generation=done.directive.generation,
        limits={"max_runs": 5, "stop_on_failure": False}, now=NOW + 1)
    assert updated.ok and updated.directive is not None
    assert md.outcome_unknown(updated.directive)
    assert "_outcome_unknown" not in updated.directive.limits


@pytest.mark.asyncio
async def test_lease_expiry_while_step_runs_does_not_duplicate_effect(db):
    """A second worker must not re-run a step that is still executing."""
    grant = await _issue(db)
    directive = (await _create(
        db, grant,
        steps=[{"action": "noop"}, {"action": "noop"}])).directive
    entered = asyncio.Event()
    release = asyncio.Event()
    first_calls: list[int] = []
    second_calls: list[int] = []

    async def slow_executor(step, ctx):
        first_calls.append(ctx.step_index)
        if ctx.step_index == 0:
            entered.set()
            await release.wait()
        return {"ok": True}

    async def other_executor(step, ctx):
        second_calls.append(ctx.step_index)
        return {"ok": True}

    slow = md.DirectiveRunner(db, executor=slow_executor, worker_id="slow",
                              lease_seconds=1)
    task = asyncio.create_task(slow.run_once(now=NOW))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)

        second = md.DirectiveRunner(db, executor=other_executor,
                                    worker_id="other", lease_seconds=1)
        await second.run_once(now=NOW + 10)   # slow lease (NOW+1) is expired

        release.set()
        await asyncio.wait_for(task, timeout=5)
    finally:
        release.set()
        if not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

    final = await md.get_directive(db, directive.directive_id)
    assert first_calls == [0]
    assert second_calls == []
    step0 = await md.get_step(db, directive.directive_id,
                              revision=final.revision, occurrence=0,
                              step_index=0)
    assert step0["state"] == md.STEP_UNKNOWN
    assert final.state == md.STATE_FAILED
    assert final.last_error == md.REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN


@pytest.mark.asyncio
async def test_stop_scheduler_mid_step_does_not_replay_effect(db):
    """Cancelling the scheduler loop after the effect leaves no replay path."""
    import time

    real_now = int(time.time())
    grant = await _issue(db, now=real_now)
    directive = (await _create(
        db, grant, trigger={"kind": "at", "at": real_now - 60},
        now=real_now)).directive
    effects: list[int] = []
    finish_entered = asyncio.Event()
    original_finish = grants.finish_managed_action
    first_finish = {"seen": False}

    async def executor(step, ctx):
        effects.append(ctx.step_index)
        return {"ok": True}

    async def blocking_finish(db_, action_ref, *, state="completed",
                              reason="", now=None):
        if not first_finish["seen"]:
            first_finish["seen"] = True
            finish_entered.set()
            await asyncio.Event().wait()      # cancelled by stop_scheduler()
        return await original_finish(
            db_, action_ref, state=state, reason=reason, now=now)

    grants.finish_managed_action = blocking_finish
    try:
        assert md.start_scheduler(db, executor=executor,
                                  interval_seconds=0.01,
                                  lease_seconds=30)
        await asyncio.wait_for(finish_entered.wait(), timeout=10)
        await md.stop_scheduler()
    finally:
        await md.stop_scheduler()
        grants.finish_managed_action = original_finish
    assert effects == [0]
    assert not md.scheduler_running()

    # A later worker must not replay the already produced effect.
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="after-stop")
    await runner.run_once(now=real_now + 600)
    assert recorder.calls == []
    final = await md.get_directive(db, directive.directive_id)
    step0 = await md.get_step(db, directive.directive_id,
                              revision=final.revision, occurrence=0,
                              step_index=0)
    assert step0["state"] == md.STEP_UNKNOWN
    assert final.state == md.STATE_FAILED


@pytest.mark.asyncio
async def test_global_event_chat_local_stop_drops_only_that_occurrence(
        db, monkeypatch):
    """F4: a chat-local stop must not stop a global event rule for all chats.

    The stop lands while the attempt marker is awaited (after the grant was
    consumed). Expected scope semantics: no effect in the triggering chat,
    that event is dropped, the global rule stays 'active', and a later event
    in another chat is still scheduled and executed exactly once.
    """
    global_grant = await _issue(db, chat=None, scope={"global": True})
    directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "deliver", "text": "hello"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 5}, expires_at=NOW + 3600)).directive
    first_event = {"kind": "photo", "kinds": ["message", "photo"],
                   "chat_id": CHAT, "user_id": USER, "message_id": 40,
                   "event_key": "evt-40"}
    scheduled = await md.notify_event(db, first_event, now=NOW)
    assert scheduled.scheduled == (directive.directive_id,)

    generation = await grants.control_generation(
        db, grants.scope_key_for(CHAT))
    original_marker = md._mark_step_attempt
    stopped = {"done": False}
    sent = []

    async def stop_during_marker(db_, **kwargs):
        if not stopped["done"]:
            stopped["done"] = True
            stop = await grants.engage_emergency_stop(
                db_, scope_key=grants.scope_key_for(CHAT),
                reason="during-marker", admin_verified=True,
                actor_user_id=USER, expected_generation=generation, now=NOW)
            assert stop.stopped
        return await original_marker(db_, **kwargs)

    async def sender(chat_id, text, reply_to):
        sent.append((chat_id, text, reply_to))
        return True

    monkeypatch.setattr(md, "_mark_step_attempt", stop_during_marker)
    executor = md.build_tool_executor(object(), None, sender=sender)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    first_run = await runner.run_once(now=NOW)

    # The chat-local stop wins for this occurrence only.
    assert sent == []
    assert first_run.steps_run == 0
    assert not first_run.blocked
    after_stop = await md.get_directive(db, directive.directive_id)
    assert after_stop.state == md.STATE_ACTIVE
    assert after_stop.reason == ""
    cursor = await db.db.execute(
        "SELECT event_key, state FROM %s WHERE directive_id=?" % (
            md.ACTION_DIRECTIVE_EVENTS_TABLE), (directive.directive_id,))
    assert {row["event_key"]: row["state"] for row in await cursor.fetchall()} \
        == {"evt-40": "dropped"}

    # The same global rule still serves the other chat, exactly once.
    other_event = dict(first_event, chat_id=OTHER_CHAT, message_id=41,
                       event_key="evt-41")
    second = await md.notify_event(db, other_event, now=NOW + 1)
    assert second.scheduled == (directive.directive_id,)
    second_run = await runner.run_once(now=NOW + 1)
    assert sent == [(OTHER_CHAT, "hello", None)]
    assert second_run.steps_run == 1
    cursor = await db.db.execute(
        "SELECT event_key, state FROM %s WHERE directive_id=?" % (
            md.ACTION_DIRECTIVE_EVENTS_TABLE), (directive.directive_id,))
    assert {row["event_key"]: row["state"] for row in await cursor.fetchall()} \
        == {"evt-40": "dropped", "evt-41": "processed"}
    after_other = await md.get_directive(db, directive.directive_id)
    assert after_other.state == md.STATE_ACTIVE
    assert after_other.run_count == 2

    idle = await runner.run_once(now=NOW + 2)
    assert idle.reason_code == md.REASON_DIRECTIVE_NO_DUE
    assert sent == [(OTHER_CHAT, "hello", None)]


@pytest.mark.asyncio
async def test_chat_local_stop_before_first_step_drops_pending_occurrence(
        db):
    """F5: a pre-claim chat-local stop also closes the whole occurrence.

    Both events are already pending when the chat is stopped. The refused
    event must not leave a half-run chain that the other chat could continue:
    it is dropped as a whole and the other chat starts at step 0.
    """
    global_grant = await _issue(db, chat=None, scope={"global": True})
    directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "deliver", "text": "first"},
               {"action": "deliver", "text": "second"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 5}, expires_at=NOW + 3600)).directive
    base_event = {"kind": "photo", "kinds": ["message", "photo"],
                  "user_id": USER}
    first_event = dict(base_event, chat_id=CHAT, message_id=100,
                       event_key="evt-100")
    other_event = dict(base_event, chat_id=OTHER_CHAT, message_id=101,
                       event_key="evt-101")
    await md.notify_event(db, first_event, now=NOW)
    await md.notify_event(db, other_event, now=NOW)
    stopped = await grants.engage_emergency_stop(
        db, scope_key=grants.scope_key_for(CHAT), reason="before-claim",
        admin_verified=True, actor_user_id=USER, now=NOW)
    assert stopped.stopped

    sent = []

    async def sender(chat_id, text, reply_to):
        sent.append((chat_id, text))
        return True

    executor = md.build_tool_executor(object(), None, sender=sender)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    refused = await runner.run_once(now=NOW)

    assert sent == []
    assert refused.state == md.STATE_ACTIVE
    assert refused.blocked
    after_stop = await md.get_directive(db, directive.directive_id)
    assert after_stop.state == md.STATE_ACTIVE
    assert after_stop.run_count == 1
    steps = await _step_states(db, directive.directive_id)
    assert steps == {(0, 0): md.STEP_SKIPPED, (0, 1): md.STEP_SKIPPED}

    served = await runner.run_once(now=NOW + 1)
    assert sent == [(OTHER_CHAT, "first"), (OTHER_CHAT, "second")]
    assert served.steps_run == 2
    final = await md.get_directive(db, directive.directive_id)
    assert final.run_count == 2
    steps = await _step_states(db, directive.directive_id)
    assert [steps[(1, index)] for index in (0, 1)] == [md.STEP_DONE] * 2


@pytest.mark.asyncio
async def test_global_event_chat_local_stop_drops_whole_multi_step_occurrence(
        db, monkeypatch):
    """F5: a chat-local stop drops the WHOLE multi-step occurrence.

    The stop lands inside the attempt marker of step 0. No step of occurrence
    0 may survive: the next event in another chat must start a fresh chain at
    step 0 and deliver both steps exactly once, in order.
    """
    global_grant = await _issue(db, chat=None, scope={"global": True})
    directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "deliver", "text": "first"},
               {"action": "deliver", "text": "second"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 5}, expires_at=NOW + 3600)).directive
    first_event = {"kind": "photo", "kinds": ["message", "photo"],
                   "chat_id": CHAT, "user_id": USER, "message_id": 60,
                   "event_key": "evt-60"}
    assert (await md.notify_event(db, first_event, now=NOW)).scheduled \
        == (directive.directive_id,)

    generation = await grants.control_generation(
        db, grants.scope_key_for(CHAT))
    original_marker = md._mark_step_attempt
    stopped = {"done": False}
    sent = []

    async def stop_during_marker(db_, **kwargs):
        if not stopped["done"]:
            stopped["done"] = True
            stop = await grants.engage_emergency_stop(
                db_, scope_key=grants.scope_key_for(CHAT),
                reason="during-marker", admin_verified=True,
                actor_user_id=USER, expected_generation=generation, now=NOW)
            assert stop.stopped
        return await original_marker(db_, **kwargs)

    async def sender(chat_id, text, reply_to):
        sent.append((chat_id, text))
        return True

    monkeypatch.setattr(md, "_mark_step_attempt", stop_during_marker)
    executor = md.build_tool_executor(object(), None, sender=sender)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    first_run = await runner.run_once(now=NOW)

    # Nothing ran in the stopped chat; the refused occurrence is closed once.
    assert sent == []
    assert first_run.steps_run == 0
    assert not first_run.blocked
    after_stop = await md.get_directive(db, directive.directive_id)
    assert after_stop.state == md.STATE_ACTIVE
    assert after_stop.run_count == 1
    steps = await _step_states(db, directive.directive_id)
    assert steps == {(0, 0): md.STEP_SKIPPED, (0, 1): md.STEP_SKIPPED}

    # The next event is a new occurrence and runs the chain from step 0.
    other_event = dict(first_event, chat_id=OTHER_CHAT, message_id=61,
                       event_key="evt-61")
    assert (await md.notify_event(db, other_event, now=NOW + 1)).scheduled \
        == (directive.directive_id,)
    second_run = await runner.run_once(now=NOW + 1)
    assert sent == [(OTHER_CHAT, "first"), (OTHER_CHAT, "second")]
    assert second_run.steps_run == 2
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_ACTIVE
    assert final.run_count == 2
    steps = await _step_states(db, directive.directive_id)
    assert steps[(1, 0)] == md.STEP_DONE
    assert steps[(1, 1)] == md.STEP_DONE
    cursor = await db.db.execute(
        "SELECT event_key, state FROM %s WHERE directive_id=? ORDER BY "
        "event_key" % md.ACTION_DIRECTIVE_EVENTS_TABLE,
        (directive.directive_id,))
    assert {row["event_key"]: row["state"] for row in await cursor.fetchall()} \
        == {"evt-60": "dropped", "evt-61": "processed"}

    idle = await runner.run_once(now=NOW + 2)
    assert idle.reason_code == md.REASON_DIRECTIVE_NO_DUE
    assert sent == [(OTHER_CHAT, "first"), (OTHER_CHAT, "second")]


@pytest.mark.asyncio
async def test_dropped_global_occurrence_steps_are_never_done_anywhere(
        db, monkeypatch):
    """F5: no remaining step of a dropped occurrence ever becomes 'done'.

    Three steps, the chat-local stop lands on step 0, then a later event in
    another chat completes a fresh occurrence. Occurrence 0 must stay entirely
    `skipped`: its remaining steps may never be executed as leftovers.
    """
    global_grant = await _issue(db, chat=None, scope={"global": True})
    directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "noop"}, {"action": "noop"},
               {"action": "noop"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 5}, expires_at=NOW + 3600)).directive
    first_event = {"kind": "photo", "kinds": ["message", "photo"],
                   "chat_id": CHAT, "user_id": USER, "message_id": 70,
                   "event_key": "evt-70"}
    assert (await md.notify_event(db, first_event, now=NOW)).scheduled \
        == (directive.directive_id,)

    generation = await grants.control_generation(
        db, grants.scope_key_for(CHAT))
    original_marker = md._mark_step_attempt
    recorder = Recorder()

    async def stop_during_marker(db_, **kwargs):
        if kwargs.get("step_index") == 0:
            await grants.engage_emergency_stop(
                db_, scope_key=grants.scope_key_for(CHAT),
                reason="during-marker", admin_verified=True,
                actor_user_id=USER, expected_generation=generation, now=NOW)
        return await original_marker(db_, **kwargs)

    monkeypatch.setattr(md, "_mark_step_attempt", stop_during_marker)
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    await runner.run_once(now=NOW)

    assert recorder.calls == []
    steps = await _step_states(db, directive.directive_id)
    assert steps == {(0, 0): md.STEP_SKIPPED, (0, 1): md.STEP_SKIPPED,
                     (0, 2): md.STEP_SKIPPED}

    other_event = dict(first_event, chat_id=OTHER_CHAT, message_id=71,
                       event_key="evt-71")
    await md.notify_event(db, other_event, now=NOW + 1)
    await runner.run_once(now=NOW + 1)
    assert [call[0] for call in recorder.calls] == [0, 1, 2]
    assert {call[1] for call in recorder.calls} == {OTHER_CHAT}
    steps = await _step_states(db, directive.directive_id)
    assert [steps[(0, index)] for index in range(3)] == [md.STEP_SKIPPED] * 3
    assert [steps[(1, index)] for index in range(3)] == [md.STEP_DONE] * 3
    assert md.STEP_DONE not in [
        state for (occurrence, _), state in steps.items() if occurrence == 0]


@pytest.mark.asyncio
async def test_chat_local_stop_mid_chain_drops_only_the_rest_of_the_occurrence(
        db, monkeypatch):
    """F5: a stop on a later step settles the rest and restarts at step 0.

    Step 0 legitimately ran before the stop; steps 1-2 of that occurrence must
    be skipped, never resumed, and the next event must not inherit them.
    """
    global_grant = await _issue(db, chat=None, scope={"global": True})
    directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "noop"}, {"action": "noop"},
               {"action": "noop"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 5}, expires_at=NOW + 3600)).directive
    first_event = {"kind": "photo", "kinds": ["message", "photo"],
                   "chat_id": CHAT, "user_id": USER, "message_id": 80,
                   "event_key": "evt-80"}
    await md.notify_event(db, first_event, now=NOW)

    generation = await grants.control_generation(
        db, grants.scope_key_for(CHAT))
    original_marker = md._mark_step_attempt
    recorder = Recorder()

    async def stop_during_marker(db_, **kwargs):
        if kwargs.get("step_index") == 1:
            await grants.engage_emergency_stop(
                db_, scope_key=grants.scope_key_for(CHAT),
                reason="during-marker", admin_verified=True,
                actor_user_id=USER, expected_generation=generation, now=NOW)
        return await original_marker(db_, **kwargs)

    monkeypatch.setattr(md, "_mark_step_attempt", stop_during_marker)
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    await runner.run_once(now=NOW)

    assert [call[0] for call in recorder.calls] == [0]
    steps = await _step_states(db, directive.directive_id)
    assert steps[(0, 0)] == md.STEP_DONE
    assert steps[(0, 1)] == md.STEP_SKIPPED
    assert steps[(0, 2)] == md.STEP_SKIPPED

    other_event = dict(first_event, chat_id=OTHER_CHAT, message_id=81,
                       event_key="evt-81")
    await md.notify_event(db, other_event, now=NOW + 1)
    await runner.run_once(now=NOW + 1)
    assert [(call[0], call[1]) for call in recorder.calls] == [
        (0, CHAT), (0, OTHER_CHAT), (1, OTHER_CHAT), (2, OTHER_CHAT)]
    steps = await _step_states(db, directive.directive_id)
    assert [steps[(0, index)] for index in (1, 2)] == [md.STEP_SKIPPED] * 2
    assert [steps[(1, index)] for index in range(3)] == [md.STEP_DONE] * 3


@pytest.mark.asyncio
async def test_event_conflict_store_error_is_not_reported_as_deleted(
        db, monkeypatch, caplog):
    """N-r3-1: a failed re-read is a store error, not a deletion."""
    caplog.set_level(logging.INFO, logger="services.managed_directives")
    grant = await _issue(db)
    directive = (await _create(
        db, grant, trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 5}, expires_at=NOW + 3600)).directive
    event = {"kind": "photo", "kinds": ["message", "photo"],
             "chat_id": CHAT, "user_id": USER, "message_id": 50,
             "event_key": "evt-50"}
    original_write = md._write

    async def conflicting_write(db_, fn, *, op_name):
        if op_name == "directive_event":
            raise md._EventCasConflict()
        return await original_write(db_, fn, op_name=op_name)

    async def unavailable_read(db_, directive_id):
        raise RuntimeError("store unavailable")

    monkeypatch.setattr(md, "_write", conflicting_write)
    monkeypatch.setattr(md, "get_directive", unavailable_read)
    result = await md.notify_event(db, event, now=NOW)

    assert result.conflicts == (directive.directive_id,)
    conflict_lines = [
        record.getMessage() for record in caplog.records
        if "directive.event_conflict" in record.getMessage()]
    assert conflict_lines and "state=unknown" in conflict_lines[0]
    assert "state=deleted" not in conflict_lines[0]


@pytest.mark.asyncio
async def test_event_cas_conflict_rolls_back_and_preserves_other_occurrence(
        db, monkeypatch, caplog):
    """A paused revision must not strand a pending event or lose the peer."""
    caplog.set_level(logging.INFO, logger="services.managed_directives")
    grant_a = await _issue(db)
    grant_b = await _issue(db)
    paused_target = (await _create(
        db, grant_a, trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 5}, expires_at=NOW + 3600)).directive
    other = (await _create(
        db, grant_b, trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 5}, expires_at=NOW + 3600)).directive
    event = {"kind": "photo", "kinds": ["message", "photo"],
             "chat_id": CHAT, "user_id": USER, "message_id": 30,
             "event_key": "evt-30", "has_media": True,
             "media_kind": "photo"}

    original_write = md._write
    raced = {"paused": False}

    async def racing_write(db_, fn, *, op_name):
        if not raced["paused"]:
            raced["paused"] = True
            paused = await md.pause_directive(
                db_, paused_target.directive_id,
                expected_generation=paused_target.generation, now=NOW)
            assert paused.ok
            assert paused.directive.state == md.STATE_PAUSED
        return await original_write(db_, fn, op_name=op_name)

    monkeypatch.setattr(md, "_write", racing_write)
    result = await md.notify_event(db, event, now=NOW)
    assert result.scheduled == (other.directive_id,)
    assert result.conflicts == (paused_target.directive_id,)
    assert result.duplicates == ()
    conflict_lines = [
        record.getMessage() for record in caplog.records
        if "directive.event_conflict" in record.getMessage()]
    assert conflict_lines and "state=paused" in conflict_lines[0]
    assert "state=active" not in conflict_lines[0]

    cursor = await db.db.execute(
        "SELECT state FROM %s WHERE directive_id=?" % (
            md.ACTION_DIRECTIVE_EVENTS_TABLE),
        (paused_target.directive_id,))
    assert await cursor.fetchall() == []
    paused = await md.get_directive(db, paused_target.directive_id)
    assert paused.state == md.STATE_PAUSED
    assert paused.event_counter == 0 and paused.event_pending == 0
    assert paused.next_due_at is None
    scheduled = await md.get_directive(db, other.directive_id)
    assert scheduled.event_counter == 1 and scheduled.event_pending == 1

    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    await runner.run_due(now=NOW, limit=10)
    assert len(recorder.calls) == 1
    assert recorder.calls[0][1] == CHAT

    resumed = await md.resume_directive(
        db, paused_target.directive_id,
        expected_generation=paused.generation, now=NOW + 1)
    assert resumed.ok
    replay = await md.notify_event(db, event, now=NOW + 1)
    assert replay.scheduled == (paused_target.directive_id,)
    assert replay.duplicates == (other.directive_id,)
    await runner.run_due(now=NOW + 1, limit=10)
    assert len(recorder.calls) == 2


@pytest.mark.asyncio
async def test_expiry_before_due_is_audited_and_blocks_execution(db, caplog):
    grant = await _issue(db)
    directive = (await _create(
        db, grant, trigger={"kind": "at", "at": NOW + 600})).directive
    caplog.set_level(logging.INFO, logger="services.managed_directives")
    recorder = Recorder()
    runner = md.DirectiveRunner(db, executor=recorder, worker_id="r1")
    # Move the durable deadline into the past without touching the trigger.
    await db.db.execute(
        "UPDATE %s SET expires_at=? WHERE directive_id=?" % (
            md.ACTION_DIRECTIVES_TABLE), (NOW - 1, directive.directive_id))
    await db.db.commit()
    # The row still has a future next_due; make it due so the runner sees it.
    await db.db.execute(
        "UPDATE %s SET next_due_at=? WHERE directive_id=?" % (
            md.ACTION_DIRECTIVES_TABLE), (NOW - 10, directive.directive_id))
    await db.db.commit()
    result = await runner.run_once(now=NOW)
    assert result.state == md.STATE_EXPIRED
    assert recorder.calls == []
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_EXPIRED
    assert "directive.expired" in caplog.text


def _photo_event(chat_id, index):
    return {"kind": "photo", "kinds": ["message", "photo"],
            "chat_id": chat_id, "user_id": USER,
            "message_id": 900 + index, "event_key": "evt-f6-%s" % index}


async def _deliver_runner(db, sent):
    async def sender(chat_id, text, reply_to):
        sent.append((chat_id, text))
        return True

    executor = md.build_tool_executor(object(), None, sender=sender)
    return md.DirectiveRunner(db, executor=executor, worker_id="r1")


@pytest.mark.asyncio
async def test_max_runs_without_drop_executes_exactly_max_runs(db):
    """F6: max_runs counts real runs, not one extra completion step.

    Three allowed runs must produce three deliveries; the old double ``+1``
    stopped the directive after the second delivery.
    """
    global_grant = await _issue(db, chat=None, scope={"global": True})
    directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "deliver", "text": "tick"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 3}, expires_at=NOW + 3600)).directive
    sent = []
    runner = await _deliver_runner(db, sent)

    for index in range(3):
        event = _photo_event(OTHER_CHAT, index)
        assert (await md.notify_event(
            db, event, now=NOW + index)).scheduled == (directive.directive_id,)
        result = await runner.run_once(now=NOW + index)
        assert result.steps_run == 1, index

    assert sent == [(OTHER_CHAT, "tick")] * 3
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED

    extra = _photo_event(OTHER_CHAT, 9)
    assert (await md.notify_event(db, extra, now=NOW + 4)).scheduled == ()
    idle = await runner.run_once(now=NOW + 4)
    assert idle.reason_code == md.REASON_DIRECTIVE_NO_DUE
    assert sent == [(OTHER_CHAT, "tick")] * 3


@pytest.mark.asyncio
async def test_max_runs_dropped_occurrence_does_not_consume_a_run(db):
    """F6: a chat-local dropped occurrence is not a completed run.

    One occurrence is dropped for CHAT, then three events in OTHER must still
    deliver: the drop advanced the occurrence index but not the run budget.
    """
    global_grant = await _issue(db, chat=None, scope={"global": True})
    directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "deliver", "text": "tick"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 3}, expires_at=NOW + 3600)).directive
    sent = []
    runner = await _deliver_runner(db, sent)

    assert (await md.notify_event(
        db, _photo_event(CHAT, 0), now=NOW)).scheduled \
        == (directive.directive_id,)
    stopped = await grants.engage_emergency_stop(
        db, scope_key=grants.scope_key_for(CHAT), reason="drop-occurrence",
        admin_verified=True, actor_user_id=USER, now=NOW)
    assert stopped.stopped
    dropped = await runner.run_once(now=NOW)

    assert sent == []
    assert dropped.state == md.STATE_ACTIVE
    after_drop = await md.get_directive(db, directive.directive_id)
    assert after_drop.state == md.STATE_ACTIVE
    assert after_drop.run_count == 1

    for index in range(1, 4):
        event = _photo_event(OTHER_CHAT, index)
        assert (await md.notify_event(
            db, event, now=NOW + index)).scheduled == (directive.directive_id,)
        result = await runner.run_once(now=NOW + index)
        assert result.steps_run == 1, index

    assert sent == [(OTHER_CHAT, "tick")] * 3
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED

    extra = _photo_event(OTHER_CHAT, 9)
    assert (await md.notify_event(db, extra, now=NOW + 5)).scheduled == ()
    assert sent == [(OTHER_CHAT, "tick")] * 3


@pytest.mark.asyncio
async def test_max_runs_one_dropped_occurrence_still_runs_next_event(db):
    """F6: with max_runs=1 the next event after a drop gets a fresh step 0.

    The drop must not exhaust the single allowed run; the next occurrence
    executes step 0 in its own chat and completes the directive.
    """
    global_grant = await _issue(db, chat=None, scope={"global": True})
    directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "deliver", "text": "tick"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 1}, expires_at=NOW + 3600)).directive
    sent = []
    runner = await _deliver_runner(db, sent)

    assert (await md.notify_event(
        db, _photo_event(CHAT, 0), now=NOW)).scheduled \
        == (directive.directive_id,)
    await grants.engage_emergency_stop(
        db, scope_key=grants.scope_key_for(CHAT), reason="drop-occurrence",
        admin_verified=True, actor_user_id=USER, now=NOW)
    await runner.run_once(now=NOW)
    assert sent == []
    after_drop = await md.get_directive(db, directive.directive_id)
    assert after_drop.state == md.STATE_ACTIVE
    assert after_drop.run_count == 1

    assert (await md.notify_event(
        db, _photo_event(OTHER_CHAT, 1), now=NOW + 1)).scheduled \
        == (directive.directive_id,)
    result = await runner.run_once(now=NOW + 1)

    assert result.steps_run == 1
    assert sent == [(OTHER_CHAT, "tick")]
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED
    steps = await _step_states(db, directive.directive_id)
    assert steps[(1, 0)] == md.STEP_DONE


async def _raw_limits(db, directive_id):
    cursor = await db.db.execute(
        "SELECT limits_json FROM %s WHERE directive_id=?" % (
            md.ACTION_DIRECTIVES_TABLE), (directive_id,))
    row = await cursor.fetchone()
    return json.loads(row["limits_json"])


@pytest.mark.asyncio
async def test_update_steps_only_does_not_reset_completed_run_budget(db):
    """F7: a steps-only edit keeps the spent part of ``max_runs``.

    One of three allowed runs executed, then the steps were re-edited with
    ``limits=None``. The directive must still deliver exactly two more times
    and complete: editing must never hand out a fresh budget.
    """
    global_grant = await _issue(db, chat=None, scope={"global": True})
    directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "deliver", "text": "tick"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 3}, expires_at=NOW + 3600)).directive
    sent = []
    runner = await _deliver_runner(db, sent)

    assert (await md.notify_event(
        db, _photo_event(OTHER_CHAT, 0), now=NOW)).scheduled \
        == (directive.directive_id,)
    assert (await runner.run_once(now=NOW)).steps_run == 1
    after_run = await md.get_directive(db, directive.directive_id)
    assert after_run.state == md.STATE_ACTIVE
    assert sent == [(OTHER_CHAT, "tick")]

    updated = await md.update_directive(
        db, directive.directive_id, expected_revision=after_run.revision,
        steps=[{"action": "deliver", "text": "tick"}], now=NOW + 1)
    assert updated.ok and updated.directive is not None
    assert updated.directive.limits == {"max_runs": 3}
    assert updated.directive.state == md.STATE_ACTIVE

    for index in (1, 2):
        assert (await md.notify_event(
            db, _photo_event(OTHER_CHAT, index),
            now=NOW + 1 + index)).scheduled == (directive.directive_id,)
        assert (await runner.run_once(
            now=NOW + 1 + index)).steps_run == 1, index

    assert sent == [(OTHER_CHAT, "tick")] * 3
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED

    extra = _photo_event(OTHER_CHAT, 9)
    assert (await md.notify_event(db, extra, now=NOW + 9)).scheduled == ()
    assert sent == [(OTHER_CHAT, "tick")] * 3


@pytest.mark.asyncio
async def test_update_max_runs_change_uses_the_preserved_counter(db):
    """F7: an explicit ``max_runs`` edit spends from the counter already used.

    Lowering ``max_runs`` to 2 after one completed run allows exactly one more
    run; lowering it to 1 settles the directive immediately instead of
    leaving an exhausted budget active.
    """
    global_grant = await _issue(db, chat=None, scope={"global": True})
    directive = (await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "deliver", "text": "tick"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 3}, expires_at=NOW + 3600)).directive
    sent = []
    runner = await _deliver_runner(db, sent)

    assert (await md.notify_event(
        db, _photo_event(OTHER_CHAT, 0), now=NOW)).scheduled \
        == (directive.directive_id,)
    assert (await runner.run_once(now=NOW)).steps_run == 1
    after_run = await md.get_directive(db, directive.directive_id)

    lowered = await md.update_directive(
        db, directive.directive_id, expected_revision=after_run.revision,
        limits={"max_runs": 2}, now=NOW + 1)
    assert lowered.ok and lowered.directive is not None
    assert lowered.directive.limits == {"max_runs": 2}
    assert lowered.directive.state == md.STATE_ACTIVE

    assert (await md.notify_event(
        db, _photo_event(OTHER_CHAT, 1), now=NOW + 2)).scheduled \
        == (directive.directive_id,)
    assert (await runner.run_once(now=NOW + 2)).steps_run == 1
    assert sent == [(OTHER_CHAT, "tick")] * 2
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED

    # A second directive: one of three runs used, then max_runs lowered to 1.
    other_grant = await _issue(db, chat=None, scope={"global": True})
    spent = (await _create(
        db, other_grant, chat=None, admin_verified=True,
        steps=[{"action": "deliver", "text": "tock"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 3}, expires_at=NOW + 3600)).directive
    other_sent = []
    other_runner = await _deliver_runner(db, other_sent)
    assert (await md.notify_event(
        db, _photo_event(OTHER_CHAT, 3), now=NOW + 3)).scheduled \
        == (spent.directive_id,)
    assert (await other_runner.run_once(now=NOW + 3)).steps_run == 1
    spent_row = await md.get_directive(db, spent.directive_id)

    exhausted = await md.update_directive(
        db, spent.directive_id, expected_revision=spent_row.revision,
        limits={"max_runs": 1}, now=NOW + 4)
    assert exhausted.ok and exhausted.directive is not None
    assert exhausted.directive.state == md.STATE_COMPLETED
    assert exhausted.directive.next_due_at is None

    assert (await md.notify_event(
        db, _photo_event(OTHER_CHAT, 4), now=NOW + 5)).scheduled == ()
    assert other_sent == [(OTHER_CHAT, "tock")]


@pytest.mark.asyncio
async def test_public_limits_never_expose_the_internal_run_counter(db):
    """F8: no public ``limits`` surface (dataclass or ``as_dict``) leaks the
    internal completed-run key, while the counter stays durable and enforced.
    """
    global_grant = await _issue(db, chat=None, scope={"global": True})
    created = await _create(
        db, global_grant, chat=None, admin_verified=True,
        steps=[{"action": "deliver", "text": "tick"}],
        trigger={"kind": "event", "event": "photo"},
        limits={"max_runs": 3, "stop_on_failure": False},
        expires_at=NOW + 3600)
    directive = created.directive
    assert directive is not None
    assert directive.limits == {"max_runs": 3, "stop_on_failure": False}
    assert "_runs_completed" not in directive.as_dict()["limits"]

    sent = []
    runner = await _deliver_runner(db, sent)
    assert (await md.notify_event(
        db, _photo_event(OTHER_CHAT, 0), now=NOW)).scheduled \
        == (directive.directive_id,)
    assert (await runner.run_once(now=NOW)).steps_run == 1

    after_run = await md.get_directive(db, directive.directive_id)
    assert after_run is not None
    assert after_run.limits == {"max_runs": 3, "stop_on_failure": False}
    assert "_runs_completed" not in after_run.as_dict()["limits"]

    updated = await md.update_directive(
        db, directive.directive_id, expected_revision=after_run.revision,
        steps=[{"action": "deliver", "text": "tick"}], now=NOW + 1)
    assert updated.ok and updated.directive is not None
    assert updated.directive.limits == {
        "max_runs": 3, "stop_on_failure": False}
    assert "_runs_completed" not in updated.directive.as_dict()["limits"]

    # The counter is still stored durably and still spends the budget.
    raw = await _raw_limits(db, directive.directive_id)
    assert raw["_runs_completed"] == 1
    assert raw["max_runs"] == 3

    for index in (1, 2):
        assert (await md.notify_event(
            db, _photo_event(OTHER_CHAT, index),
            now=NOW + 1 + index)).scheduled == (directive.directive_id,)
        assert (await runner.run_once(
            now=NOW + 1 + index)).steps_run == 1, index
    assert sent == [(OTHER_CHAT, "tick")] * 3
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED


@pytest.mark.asyncio
async def test_list_by_order_is_newest_first_beyond_chat_window(db):
    """BLK-R4-01 store contract: order lookup is not a bounded chat window."""
    conn = db.db
    old_ts = NOW - 100_000
    for index in range(205):
        await conn.execute(
            "INSERT INTO action_directives "
            "(directive_id, chat_id, scope_key, order_id, state, "
            " created_at, updated_at, idempotency_key) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (f"history-{index}", CHAT, "chat:%d" % CHAT, None,
             md.STATE_COMPLETED, old_ts + index, old_ts + index,
             f"history-{index}"))
    for offset in (1, 2):
        await conn.execute(
            "INSERT INTO action_directives "
            "(directive_id, chat_id, scope_key, order_id, state, "
            " created_at, updated_at, idempotency_key) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (f"target-{offset}", CHAT, "chat:%d" % CHAT, "order-target",
             md.STATE_ACTIVE, NOW + offset, NOW + offset,
             f"target-{offset}"))
    await conn.commit()

    # The 200-oldest chat window cannot contain the rows created last.
    window = await md.list_for_chat(db, CHAT)
    assert len(window) == 200
    assert not {item.directive_id for item in window} & {
        "target-1", "target-2"}

    rows = await md.list_by_order(db, "order-target")
    assert [item.directive_id for item in rows] == ["target-2", "target-1"]
    assert rows[0].order_id == "order-target"
    assert [item.directive_id for item in await md.list_by_order(
        db, "order-target", limit=1)] == ["target-2"]
    assert await md.list_by_order(db, "") == []
