"""EPIC-LIVING-PERSONALITY v0.6 §3/§5.4/§6/§7/§9 — durable action grants.

Contract under test (not implementation):

* grant issuance is durable, atomic and idempotent by an explicit
  idempotency key / order-session-intent reference;
* a grant is bound to actor, chat scope, capability and typed params;
  model arguments can never select or forge a grant;
* REQUIRE_GRANT classes consult the durable store via the existing
  ``authorize_action`` hook, not an unconditional deny;
* expiry, revocation, consumption and emergency stop are checked at
  dispatch time, and a generation token fences stale in-flight actions;
* the emergency stop path is server-side (no LLM), denies new issuance,
  revokes active grants and cancels queued/in-flight managed actions;
* admin free-use is an explicit, verified and logged grant with the same
  scope checks, never a silent bypass;
* the schema change is one additive migration version bump.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import aiosqlite
import pytest
import pytest_asyncio

from services import action_grants as grants
from services import action_policy as policy
from services import capability_registry as caps
from services import direct_capabilities as direct
from services.database import DatabaseService
from services.tool_router import ToolContext, ToolDeps, ToolRouter

CHAT = -1001234567890
OTHER_CHAT = -1009999999999
USER = 501
OTHER_USER = 502
CAP = "moderation"


def _enable_grant_tool(monkeypatch, tool: str = "execute_web_search",
                       kind: str = grants.KIND_MODERATION) -> None:
    """Map an existing canonical tool to a grant auth class for the test."""
    monkeypatch.setitem(direct.TOOL_CAPABILITY, tool, CAP)
    monkeypatch.setitem(caps.CAPABILITY_METADATA, CAP, {
        "output_types": (), "effect": caps.EFFECT_CREATE,
        "idempotent": False, "retryable": False, "auth_class": kind})


def _ctx(*, ref=None, chat_id=CHAT, user_id=USER, query="Бот, накажи"):
    return ToolContext(chat_id, query, bot=object(), user_id=user_id,
                       authorization_ref=ref)


def _scope(target=777):
    return {"params": {"target_user_id": target}}


async def _issue(db, *, kind=grants.KIND_MODERATION, owner=USER, chat=CHAT,
                 capabilities=(CAP,), scope=None, order_id="order-1",
                 revision=3, ttl_seconds=600, **kwargs):
    return await grants.issue_grant(
        db, kind=kind, owner_user_id=owner, chat_id=chat,
        capabilities=capabilities, scope=scope if scope is not None else _scope(),
        source_kind=kwargs.pop("source_kind", grants.SOURCE_MODERATION_VOTE),
        order_id=order_id, revision=revision, ttl_seconds=ttl_seconds,
        **kwargs)


async def _evaluate(db, ctx, tool, arguments):
    """Run the real dispatch hook path: verify → bind → policy.decide."""
    decision = await grants.verify_dispatch(db, ctx, tool, arguments)
    token = grants.bind_dispatch_decision(decision)
    try:
        return policy.decide(ctx, tool, arguments)
    finally:
        grants.reset_dispatch_decision(token)


@pytest_asyncio.fixture()
async def raw_db(tmp_path):
    conn = await aiosqlite.connect(str(tmp_path / "grants.db"))
    conn.row_factory = aiosqlite.Row
    await grants.init_schema(conn)
    wrapper = SimpleNamespace(db=conn)
    try:
        yield wrapper
    finally:
        await conn.close()


@pytest_asyncio.fixture(params=["raw", "service"])
async def any_db(request, tmp_path):
    """Both documented backing modes: raw aiosqlite and DatabaseService."""
    if request.param == "raw":
        conn = await aiosqlite.connect(str(tmp_path / "any-raw.db"))
        conn.row_factory = aiosqlite.Row
        await grants.init_schema(conn)
        try:
            yield SimpleNamespace(db=conn)
        finally:
            await conn.close()
        return
    service = DatabaseService(str(tmp_path / "any-service.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


@pytest_asyncio.fixture()
async def service_db(tmp_path):
    service = DatabaseService(str(tmp_path / "service-grants.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


async def _grant_state(db, grant_id) -> str:
    conn = db.db if hasattr(db, "db") else db
    cursor = await conn.execute(
        "SELECT state FROM %s WHERE grant_id=?" % grants.ACTION_GRANTS_TABLE,
        (grant_id,))
    row = await cursor.fetchone()
    assert row is not None
    return str(row["state"] if hasattr(row, "keys") else row[0])


class _GrantRouter(ToolRouter):
    def __init__(self, db):
        super().__init__(ToolDeps(search=object(), memory=object(), db=db))
        self.handled: list = []

    async def _diagnostic_guard(self, name, ctx):
        return None

    async def _diagnostic_output(self, name, ctx, result):
        return result

    def _emit_tool_outcome(self, *args, **kwargs):
        return None

    def _emit_diag_tool_event(self, *args, **kwargs):
        return None

    async def _execute_web_search(self, arguments, ctx):
        self.handled.append(dict(arguments or {}))
        return "OK"


@pytest.mark.asyncio
async def test_dispatch_denies_without_grant_and_allows_scoped_grant(
        raw_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    router = _GrantRouter(raw_db)
    arguments = {"query": "x", "target_user_id": 777}

    denied = await router.dispatch("execute_web_search", arguments, _ctx())
    assert "действие отклонено" in denied
    assert policy.REASON_GRANT_REQUIRED in denied
    assert router.handled == []

    issued = await _issue(raw_db)
    assert issued.issued and issued.grant is not None
    allowed = await router.dispatch(
        "execute_web_search", arguments, _ctx(ref=issued.grant.grant_id))
    assert allowed == "OK"
    assert router.handled == [arguments]


@pytest.mark.asyncio
async def test_grant_is_bound_to_actor_chat_capability_and_params(
        raw_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    issued = await _issue(raw_db)
    gid = issued.grant.grant_id

    for ctx, args, reason in (
            (_ctx(ref=gid, user_id=OTHER_USER),
             {"target_user_id": 777}, grants.REASON_GRANT_ACTOR_MISMATCH),
            (_ctx(ref=gid, chat_id=OTHER_CHAT),
             {"target_user_id": 777}, grants.REASON_GRANT_CHAT_MISMATCH),
            (_ctx(ref=gid), {"target_user_id": 888},
             grants.REASON_GRANT_PARAM_MISMATCH)):
        decision = await grants.verify_dispatch(
            raw_db, ctx, "execute_web_search", args)
        assert decision.allowed is False
        assert decision.reason_code == reason

    # Capability mismatch: the grant is for moderation, not another
    # grant-class capability.
    monkeypatch.setitem(direct.TOOL_CAPABILITY, "moderate_other",
                        "moderation_other")
    monkeypatch.setitem(caps.CAPABILITY_METADATA, "moderation_other", {
        "output_types": (), "effect": caps.EFFECT_CREATE,
        "idempotent": False, "retryable": False,
        "auth_class": grants.KIND_MODERATION})
    other = await grants.issue_grant(
        raw_db, kind=grants.KIND_MODERATION, owner_user_id=USER,
        chat_id=CHAT, capabilities=(CAP,), scope=_scope(), order_id="order-2",
        ttl_seconds=600)
    decision = await grants.verify_dispatch(
        raw_db, _ctx(ref=other.grant.grant_id), "moderate_other",
        {"target_user_id": 777})
    assert decision.allowed is False
    assert decision.reason_code == grants.REASON_GRANT_CAPABILITY_MISMATCH

    # A valid grant still does not authorize a foreign chat claim in args.
    foreign = await _evaluate(
        raw_db, _ctx(ref=issued.grant.grant_id), "execute_web_search",
        {"target_user_id": 777, "target": {"chat_id": OTHER_CHAT}})
    assert foreign.allowed is False
    assert foreign.reason_code == policy.REASON_CROSS_CHAT_TARGET


@pytest.mark.asyncio
async def test_expiry_and_revocation_are_checked_at_dispatch(
        raw_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    expired = await _issue(raw_db, ttl_seconds=-1)
    decision = await grants.verify_dispatch(
        raw_db, _ctx(ref=expired.grant.grant_id), "execute_web_search",
        {"target_user_id": 777})
    assert decision.allowed is False
    assert decision.reason_code == grants.REASON_GRANT_EXPIRED

    active = await _issue(raw_db, order_id="order-revoke")
    gid = active.grant.grant_id
    assert await grants.revoke_grant(
        raw_db, gid, reason="buyer_cancelled", actor_user_id=USER)
    decision = await grants.verify_dispatch(
        raw_db, _ctx(ref=gid), "execute_web_search", {"target_user_id": 777})
    assert decision.allowed is False
    assert decision.reason_code == grants.REASON_GRANT_REVOKED

    # The generation changed: an in-flight action with the old token is fenced.
    ok, reason = await grants.check_generation(
        raw_db, gid, active.grant.generation)
    assert ok is False
    assert reason == grants.REASON_GRANT_REVOKED


@pytest.mark.asyncio
async def test_forged_fields_in_arguments_never_authorize(raw_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    issued = await _issue(raw_db)
    gid = issued.grant.grant_id

    # No trusted ctx reference: forged grant fields in model args do nothing.
    forged = {
        "target_user_id": 777, "grant_id": gid, "authorization_ref": gid,
        "authorized": True, "permission": CAP, "grant": "all",
        "owner_user_id": USER, "chat_id": CHAT,
    }
    decision = await grants.verify_dispatch(
        raw_db, _ctx(), "execute_web_search", forged)
    assert decision.allowed is False
    assert decision.reason_code == policy.REASON_GRANT_REQUIRED

    # With the real trusted reference, forged actor/chat claims are ignored:
    # the decision still comes from ctx + the stored grant.
    allowed = await grants.verify_dispatch(
        raw_db, _ctx(ref=gid), "execute_web_search",
        dict(forged, chat_id=OTHER_CHAT, owner_user_id=OTHER_USER))
    assert allowed.allowed is True


@pytest.mark.asyncio
async def test_policy_uses_grant_decision_and_keeps_existing_reason(
        raw_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    issued = await _issue(raw_db)

    no_grant = await _evaluate(raw_db, _ctx(), "execute_web_search",
                               {"target_user_id": 777})
    assert no_grant.allowed is False
    assert no_grant.reason_code == policy.REASON_GRANT_REQUIRED

    allowed = await _evaluate(raw_db, _ctx(ref=issued.grant.grant_id),
                              "execute_web_search", {"target_user_id": 777})
    assert allowed.allowed is True
    assert allowed.policy == policy.POLICY_GRANT
    assert allowed.reason_code == ""

    # A verified grant also authorizes a scheduled/autonomous managed step:
    # the grant is the authority, not a present user turn.
    autonomous = ToolContext(CHAT, "", bot=object(), user_id=USER,
                             authorization_ref=issued.grant.grant_id)
    scheduled = await _evaluate(raw_db, autonomous, "execute_web_search",
                                {"target_user_id": 777})
    assert scheduled.allowed is True
    assert scheduled.origin == policy.ORIGIN_AUTONOMOUS
    assert scheduled.policy == policy.POLICY_GRANT


@pytest.mark.asyncio
async def test_emergency_stop_is_server_side_and_cancels_managed_actions(
        raw_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    active = await _issue(raw_db)
    gid = active.grant.grant_id
    assert await grants.register_managed_action(
        raw_db, action_ref="run-1", grant_id=gid, scope_key="chat:%d" % CHAT)
    assert await grants.mark_managed_action_running(raw_db, "run-1")
    assert await grants.register_managed_action(
        raw_db, action_ref="run-other", grant_id="", scope_key="chat:%d"
        % OTHER_CHAT)
    ok, _ = await grants.managed_action_gate(
        raw_db, action_ref="run-1", scope_key="chat:%d" % CHAT)
    assert ok is True
    # A queued (not yet running) action in its own scope also passes.
    ok, _ = await grants.managed_action_gate(
        raw_db, action_ref="run-other", scope_key="chat:%d" % OTHER_CHAT)
    assert ok is True

    denied = await grants.engage_emergency_stop(
        raw_db, scope_key="chat:%d" % CHAT, reason="operator_stop",
        actor_user_id=1, admin_verified=False)
    assert denied.stopped is False
    assert denied.reason_code == grants.REASON_ADMIN_REQUIRED

    stopped = await grants.engage_emergency_stop(
        raw_db, scope_key="chat:%d" % CHAT, reason="operator_stop",
        actor_user_id=1, admin_verified=True)
    assert stopped.stopped is True
    assert stopped.revoked_grants == 1
    assert stopped.cancelled_actions == 1
    assert await grants.is_stopped(raw_db, "chat:%d" % CHAT)
    assert not await grants.is_stopped(raw_db, "chat:%d" % OTHER_CHAT)
    assert await grants.managed_action_cancelled(raw_db, "run-1")
    assert not await grants.managed_action_cancelled(raw_db, "run-other")
    ok, reason = await grants.managed_action_gate(
        raw_db, action_ref="run-1", scope_key="chat:%d" % CHAT)
    assert ok is False
    assert reason == grants.REASON_GRANT_EMERGENCY_STOP

    # Existing grant is revoked and cannot be used; new ones are not issued.
    decision = await grants.verify_dispatch(
        raw_db, _ctx(ref=gid), "execute_web_search", {"target_user_id": 777})
    assert decision.allowed is False
    assert decision.reason_code == grants.REASON_GRANT_EMERGENCY_STOP
    blocked = await _issue(raw_db, order_id="order-new")
    assert blocked.issued is False
    assert blocked.reason_code == grants.REASON_GRANT_EMERGENCY_STOP

    # Global stop covers every chat; clearing it does not revive revoked grants.
    global_stop = await grants.engage_emergency_stop(
        raw_db, scope_key=grants.SCOPE_GLOBAL, reason="global_stop",
        actor_user_id=1, admin_verified=True)
    assert global_stop.stopped is True
    assert await grants.is_stopped(raw_db, "chat:%d" % OTHER_CHAT)
    assert await grants.clear_emergency_stop(
        raw_db, scope_key=grants.SCOPE_GLOBAL, actor_user_id=1,
        admin_verified=True, expected_generation=global_stop.generation)
    assert not await grants.is_stopped(raw_db, "chat:%d" % OTHER_CHAT)
    assert await grants.clear_emergency_stop(
        raw_db, scope_key="chat:%d" % CHAT, actor_user_id=1,
        admin_verified=True, expected_generation=stopped.generation)
    assert not await grants.is_stopped(raw_db, "chat:%d" % CHAT)
    # A cancelled action stays blocked after the operator clears the stop.
    ok, reason = await grants.managed_action_gate(
        raw_db, action_ref="run-1", scope_key="chat:%d" % CHAT)
    assert ok is False
    assert reason == grants.REASON_MANAGED_ACTION_CANCELLED
    # Unknown/missing ref and wrong scope are denied after the stop is gone.
    ok, reason = await grants.managed_action_gate(
        raw_db, action_ref="unknown-run", scope_key="chat:%d" % CHAT)
    assert ok is False
    assert reason == grants.REASON_MANAGED_ACTION_UNKNOWN
    ok, reason = await grants.managed_action_gate(
        raw_db, action_ref="run-1", scope_key=grants.SCOPE_GLOBAL)
    assert ok is False
    assert reason == grants.REASON_MANAGED_ACTION_SCOPE_MISMATCH
    ok, reason = await grants.managed_action_gate(
        raw_db, action_ref="", scope_key="chat:%d" % CHAT)
    assert ok is False
    assert reason == grants.REASON_MANAGED_ACTION_INVALID
    decision = await grants.verify_dispatch(
        raw_db, _ctx(ref=gid), "execute_web_search", {"target_user_id": 777})
    assert decision.allowed is False
    assert decision.reason_code == grants.REASON_GRANT_REVOKED


@pytest.mark.asyncio
async def test_admin_free_grant_is_explicit_verified_and_logged(
        raw_db, monkeypatch, caplog):
    _enable_grant_tool(monkeypatch)
    denied = await grants.issue_admin_free_grant(
        raw_db, admin_user_id=USER, chat_id=CHAT, kind=grants.KIND_MODERATION,
        capabilities=(CAP,), scope=_scope(), order_id="admin-order",
        admin_verified=False)
    assert denied.issued is False
    assert denied.reason_code == grants.REASON_ADMIN_REQUIRED
    # The low-level API cannot be used as a silent admin bypass either.
    low_level = await grants.issue_grant(
        raw_db, kind=grants.KIND_MODERATION, owner_user_id=USER,
        chat_id=CHAT, capabilities=(CAP,), scope=_scope(),
        source_kind=grants.SOURCE_ADMIN_FREE, order_id="admin-low")
    assert low_level.issued is False
    assert low_level.reason_code == grants.REASON_ADMIN_REQUIRED

    with caplog.at_level("INFO", logger="services.action_grants"):
        issued = await grants.issue_admin_free_grant(
            raw_db, admin_user_id=USER, chat_id=CHAT,
            kind=grants.KIND_MODERATION, capabilities=(CAP,), scope=_scope(),
            order_id="admin-order", admin_verified=True)
    assert issued.issued is True
    assert issued.grant.source_kind == grants.SOURCE_ADMIN_FREE
    assert issued.grant.authorization_source == grants.AUTHORIZATION_ADMIN_BYPASS
    assert "admin_free" in caplog.text

    # The same scope checks still apply; admin free is not a capability license.
    decision = await grants.verify_dispatch(
        raw_db, _ctx(ref=issued.grant.grant_id), "execute_web_search",
        {"target_user_id": 888})
    assert decision.allowed is False
    assert decision.reason_code == grants.REASON_GRANT_PARAM_MISMATCH


@pytest.mark.asyncio
async def test_global_grant_scope_and_admin_stop_bypass_are_explicit(
        raw_db, monkeypatch, caplog):
    _enable_grant_tool(monkeypatch)
    monkeypatch.setitem(direct.TOOL_CAPABILITY, "set_bot_avatar",
                        "avatar_change")
    monkeypatch.setitem(caps.CAPABILITY_METADATA, "avatar_change", {
        "output_types": (), "effect": caps.EFFECT_CREATE,
        "idempotent": False, "retryable": False,
        "auth_class": grants.KIND_IDENTITY_CHANGE})
    wrong = await grants.issue_grant(
        raw_db, kind=grants.KIND_IDENTITY_CHANGE, owner_user_id=USER,
        chat_id=None, capabilities=("avatar_change",), scope={},
        source_kind=grants.SOURCE_STARS_ORDER, order_id="avatar-1")
    assert wrong.issued is False
    assert wrong.reason_code == grants.REASON_GRANT_INVALID_SCOPE
    # A malformed global grant can never be stored/verified.
    denied = await grants.verify_dispatch(
        raw_db, _ctx(ref="avatar-1", query="Бот, смени аватар"),
        "set_bot_avatar", {})
    assert denied.allowed is False
    assert denied.reason_code == grants.REASON_GRANT_NOT_FOUND

    good = await grants.issue_grant(
        raw_db, kind=grants.KIND_IDENTITY_CHANGE, owner_user_id=USER,
        chat_id=None, capabilities=("avatar_change",),
        scope={"global": True}, source_kind=grants.SOURCE_STARS_ORDER,
        order_id="avatar-2")
    # A chat-level stop does not stop the separate global avatar slot.
    await grants.engage_emergency_stop(
        raw_db, scope_key="chat:%d" % CHAT, reason="chat_stop",
        actor_user_id=1, admin_verified=True)
    allowed = await grants.verify_dispatch(
        raw_db, _ctx(ref=good.grant.grant_id, query="Бот, смени аватар"),
        "set_bot_avatar", {})
    assert allowed.allowed is True

    # Debugging/operations may explicitly bypass a stop as a verified admin;
    # it is logged, never a silent default.
    with caplog.at_level("WARNING", logger="services.action_grants"):
        bypass = await _issue(raw_db, order_id="bypass-order",
                              bypass_emergency_stop=True,
                              admin_verified=True)
    assert bypass.issued is True
    assert "emergency-stop bypass" in caplog.text


@pytest.mark.asyncio
async def test_concurrent_issuance_is_idempotent(raw_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    results = await asyncio.gather(*[
        _issue(raw_db, order_id="same-order") for _ in range(12)])
    ids = {result.grant.grant_id for result in results}
    assert len(ids) == 1
    assert all(result.issued for result in results)
    cursor = await raw_db.db.execute(
        "SELECT COUNT(*) AS c FROM %s" % grants.ACTION_GRANTS_TABLE)
    row = await cursor.fetchone()
    assert int(row["c"]) == 1

    # Reusing the same order reference for a different target is a conflict,
    # not a second grant under the first payment.
    conflict = await _issue(
        raw_db, order_id="same-order",
        scope={"params": {"target_user_id": 888}})
    assert conflict.issued is False
    assert conflict.reason_code == grants.REASON_GRANT_IDEMPOTENCY_CONFLICT


@pytest.mark.asyncio
async def test_consumption_is_atomic_and_cannot_double_spend(
        raw_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    issued = await _issue(raw_db, max_uses=1)
    gid = issued.grant.grant_id

    first = await grants.consume_for_action(raw_db, gid, "action-1")
    assert first.ok is True
    assert first.already_consumed is False
    again = await grants.consume_for_action(raw_db, gid, "action-1")
    assert again.ok is True
    assert again.already_consumed is True
    assert again.uses_count == 1

    second = await grants.consume_for_action(raw_db, gid, "action-2")
    assert second.ok is False
    assert second.reason_code == grants.REASON_GRANT_CONSUMED
    assert second.uses_count == 1
    decision = await grants.verify_dispatch(
        raw_db, _ctx(ref=gid), "execute_web_search", {"target_user_id": 777})
    assert decision.allowed is False
    assert decision.reason_code == grants.REASON_GRANT_CONSUMED


# ── F9: nested expiry marking must not deadlock or lose its commit ────────
# ``consume_for_action`` already holds the write scope. Re-entering the
# decorated ``_mark_expired`` used to self-deadlock on the non-reentrant
# raw-connection lock and to commit mid-transaction on DatabaseService.


@pytest.mark.asyncio
async def test_consume_expired_grant_on_raw_connection_returns_without_hang(
        raw_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    issued = await _issue(raw_db, ttl_seconds=-1)
    gid = issued.grant.grant_id

    # Bounded timeout: a regression must fail fast instead of hanging CI.
    result = await asyncio.wait_for(
        grants.consume_for_action(raw_db, gid, "action-expired"),
        timeout=5)
    assert result.ok is False
    assert result.reason_code == grants.REASON_GRANT_EXPIRED
    # The outer unit of work committed the expiry marking on the raw path.
    assert await _grant_state(raw_db, gid) == grants.STATE_EXPIRED
    # The write scope is released: the next mutation on this connection runs.
    again = await asyncio.wait_for(
        grants.consume_for_action(raw_db, gid, "action-expired"), timeout=5)
    assert again.reason_code == grants.REASON_GRANT_EXPIRED


@pytest.mark.asyncio
async def test_consume_expired_grant_on_service_connection_wrapper_no_hang(
        service_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    wrapper = SimpleNamespace(db=service_db.db)
    issued = await _issue(wrapper, ttl_seconds=-1)
    gid = issued.grant.grant_id

    result = await asyncio.wait_for(
        grants.consume_for_action(wrapper, gid, "action-expired"),
        timeout=5)
    assert result.ok is False
    assert result.reason_code == grants.REASON_GRANT_EXPIRED
    assert await _grant_state(wrapper, gid) == grants.STATE_EXPIRED


@pytest.mark.asyncio
async def test_consume_expired_grant_on_database_service_is_durable(
        tmp_path, monkeypatch):
    _enable_grant_tool(monkeypatch)
    path = str(tmp_path / "service-expired.db")
    service = DatabaseService(path)
    await service.initialize()
    closed = False
    try:
        issued = await _issue(service, ttl_seconds=-1)
        gid = issued.grant.grant_id
        result = await asyncio.wait_for(
            grants.consume_for_action(service, gid, "action-expired"),
            timeout=5)
        assert result.ok is False
        assert result.reason_code == grants.REASON_GRANT_EXPIRED
        await service.close()
        closed = True
    finally:
        if not closed:
            await service.close()

    # Reopen the durable store: the expiry marking survived the commit.
    conn = await aiosqlite.connect(path)
    conn.row_factory = aiosqlite.Row
    try:
        cursor = await conn.execute(
            "SELECT state, reason FROM %s WHERE grant_id=?" % (
                grants.ACTION_GRANTS_TABLE), (gid,))
        row = await cursor.fetchone()
        assert row is not None
        assert str(row["state"]) == grants.STATE_EXPIRED
        assert str(row["reason"]) == grants.REASON_GRANT_EXPIRED
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_expiry_marking_rolls_back_when_consume_aborts(
        any_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    issued = await _issue(any_db, ttl_seconds=-1)
    gid = issued.grant.grant_id
    original_core = grants._mark_expired_core

    async def aborting_core(db, grant):
        # Perform the real state write, then abort before the outer commit.
        await original_core(db, grant)
        raise RuntimeError("aborted after expiry write")

    monkeypatch.setattr(grants, "_mark_expired_core", aborting_core)
    with pytest.raises(RuntimeError):
        await asyncio.wait_for(
            grants.consume_for_action(any_db, gid, "action-expired"),
            timeout=5)

    # No half-finished expiry write may survive the aborted transaction.
    assert await _grant_state(any_db, gid) == grants.STATE_ACTIVE
    # And the connection is usable again (the wrapper rolled back, not locked).
    monkeypatch.setattr(grants, "_mark_expired_core", original_core)
    unpatched = await asyncio.wait_for(
        grants.consume_for_action(any_db, gid, "action-expired"), timeout=5)
    assert unpatched.reason_code == grants.REASON_GRANT_EXPIRED


@pytest.mark.asyncio
async def test_active_grant_on_raw_connection_still_consumes(raw_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    issued = await _issue(raw_db, max_uses=2)
    gid = issued.grant.grant_id
    result = await asyncio.wait_for(
        grants.consume_for_action(raw_db, gid, "action-live"), timeout=5)
    assert result.ok is True
    assert result.uses_count == 1


@pytest.mark.asyncio
async def test_concurrent_stop_stop_on_both_backing_modes(any_db):
    """Two concurrent stops serialize to generations 1/2 with two audits."""
    scope = "chat:%d" % CHAT
    stops = await asyncio.gather(*[
        grants.engage_emergency_stop(
            any_db, scope_key=scope, reason="race",
            actor_user_id=1, admin_verified=True)
        for _ in range(2)])
    assert [r.stopped for r in stops] == [True, True]
    assert [r.generation for r in stops] == [1, 2]
    conn = any_db.db if hasattr(any_db, "db") else any_db
    cursor = await conn.execute(
        "SELECT COUNT(*) AS c FROM %s WHERE scope_key=? AND action='stop'" % (
            grants.ACTION_CONTROL_AUDIT_TABLE), (scope,))
    assert int((await cursor.fetchone())["c"]) == 2


@pytest.mark.asyncio
async def test_migration_adds_grants_schema_at_next_free_version(tmp_path):
    service = DatabaseService(str(tmp_path / "migration.db"))
    await service.initialize()
    try:
        cursor = await service.db.execute("PRAGMA user_version")
        row = await cursor.fetchone()
        assert int(row[0]) >= grants.ACTION_GRANTS_SCHEMA_VERSION
        latest = max(step.version for step in service.migration_steps())
        # Later additive migrations may follow v52; the contract under test is
        # that grants are present at their own version, not that no feature
        # was added afterwards.
        assert latest >= grants.ACTION_GRANTS_SCHEMA_VERSION
        cursor = await service.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")
        names = {str(r["name"]) for r in await cursor.fetchall()}
        assert {grants.ACTION_GRANTS_TABLE, grants.ACTION_GRANT_USAGES_TABLE,
                grants.ACTION_CONTROL_TABLE,
                grants.ACTION_CONTROL_AUDIT_TABLE,
                grants.ACTION_MANAGED_ACTIONS_TABLE} <= names
        cursor = await service.db.execute(
            "SELECT version, name FROM schema_migrations WHERE version=?",
            (grants.ACTION_GRANTS_SCHEMA_VERSION,))
        applied = await cursor.fetchone()
        assert applied is not None
        assert applied["name"] == grants.ACTION_GRANTS_MIGRATION_STEP_NAME
    finally:
        await service.close()


@pytest.mark.asyncio
async def test_sensitive_kinds_require_explicit_scope_params(raw_db, monkeypatch):
    _enable_grant_tool(monkeypatch)
    for scope in ({}, {"params": {}}, {"params": None}):
        denied = await grants.issue_grant(
            raw_db, kind=grants.KIND_MODERATION, owner_user_id=USER,
            chat_id=CHAT, capabilities=(CAP,), scope=scope,
            source_kind=grants.SOURCE_MODERATION_VOTE,
            order_id="mod-empty-%s" % id(scope))
        assert denied.issued is False
        assert denied.reason_code == grants.REASON_GRANT_INVALID_SCOPE

    # Verification is the second line of defence: even a legacy row inserted
    # without params cannot authorize an arbitrary moderation target.
    issued = await _issue(raw_db)
    assert issued.issued is True
    gid = issued.grant.grant_id
    await raw_db.db.execute(
        "UPDATE action_grants SET scope_json='{}' WHERE grant_id=?", (gid,))
    await raw_db.db.commit()
    decision = await grants.verify_dispatch(
        raw_db, _ctx(ref=gid), "execute_web_search", {"target_user_id": 777})
    assert decision.allowed is False
    assert decision.reason_code == grants.REASON_GRANT_PARAM_MISMATCH


class _BrokenConn:
    async def execute(self, *args, **kwargs):
        raise RuntimeError("store down")


@pytest.mark.asyncio
async def test_is_stopped_and_managed_gate_fail_closed_on_store_error():
    broken = SimpleNamespace(db=_BrokenConn())
    assert await grants.is_stopped(broken) is True
    ok, reason = await grants.managed_action_gate(
        broken, action_ref="run-1", scope_key="chat:1")
    assert ok is False
    assert reason == grants.REASON_GRANT_STORE_UNAVAILABLE


@pytest.mark.asyncio
async def test_clear_requires_fresh_generation(raw_db):
    stopped = await grants.engage_emergency_stop(
        raw_db, scope_key=grants.SCOPE_GLOBAL, reason="stop",
        actor_user_id=1, admin_verified=True)
    assert stopped.stopped is True
    stale = await grants.clear_emergency_stop(
        raw_db, scope_key=grants.SCOPE_GLOBAL, actor_user_id=1,
        admin_verified=True, expected_generation=stopped.generation - 1)
    assert stale.reason_code == grants.REASON_STALE_CONTROL_GENERATION
    assert await grants.is_stopped(raw_db, grants.SCOPE_GLOBAL) is True
    cleared = await grants.clear_emergency_stop(
        raw_db, scope_key=grants.SCOPE_GLOBAL, actor_user_id=1,
        admin_verified=True, expected_generation=stopped.generation)
    assert cleared.reason_code == ""
    assert cleared.stopped is False
    assert await grants.is_stopped(raw_db, grants.SCOPE_GLOBAL) is False


@pytest.mark.asyncio
async def test_concurrent_control_mutations_do_not_interleave(raw_db):
    """stop/clear on the shared connection must run as whole transactions."""
    scope = "chat:%d" % CHAT
    stops = await asyncio.gather(*[
        grants.engage_emergency_stop(
            raw_db, scope_key=scope, reason="race",
            actor_user_id=1, admin_verified=True)
        for _ in range(2)])
    assert [r.stopped for r in stops] == [True, True]
    assert [r.generation for r in stops] == [1, 2]
    cursor = await raw_db.db.execute(
        "SELECT stopped, generation FROM %s WHERE scope_key=?" % (
            grants.ACTION_CONTROL_TABLE), (scope,))
    rows = await cursor.fetchall()
    assert len(rows) == 1
    assert int(rows[0]["stopped"]) == 1
    assert int(rows[0]["generation"]) == 2
    cursor = await raw_db.db.execute(
        "SELECT COUNT(*) AS c FROM %s WHERE scope_key=? AND action='stop'" % (
            grants.ACTION_CONTROL_AUDIT_TABLE), (scope,))
    assert int((await cursor.fetchone())["c"]) == 2

    clears = await asyncio.gather(*[
        grants.clear_emergency_stop(
            raw_db, scope_key=scope, actor_user_id=1, admin_verified=True,
            expected_generation=2)
        for _ in range(2)])
    assert [c.reason_code for c in clears].count("") == 1
    assert [c.reason_code for c in clears].count(
        grants.REASON_STALE_CONTROL_GENERATION) == 1
    assert await grants.is_stopped(raw_db, scope) is False
    cursor = await raw_db.db.execute(
        "SELECT COUNT(*) AS c FROM %s WHERE scope_key=? AND action='clear'" % (
            grants.ACTION_CONTROL_AUDIT_TABLE), (scope,))
    assert int((await cursor.fetchone())["c"]) == 1


@pytest.mark.asyncio
async def test_control_results_match_durable_state_under_concurrency(raw_db):
    """Returned stop/clear values are re-read from durable state, not memory."""
    scope = "chat:%d" % CHAT
    stops = await asyncio.gather(*[
        grants.engage_emergency_stop(
            raw_db, scope_key=scope, reason="race",
            actor_user_id=1, admin_verified=True)
        for _ in range(2)])
    assert [r.stopped for r in stops] == [True, True]
    returned_generations = [r.generation for r in stops]
    assert returned_generations == [1, 2]
    durable_generation = await grants.control_generation(raw_db, scope)
    assert durable_generation == max(returned_generations)
    assert await grants.is_stopped(raw_db, scope) is True

    clears = await asyncio.gather(*[
        grants.clear_emergency_stop(
            raw_db, scope_key=scope, actor_user_id=1, admin_verified=True,
            expected_generation=2)
        for _ in range(2)])
    applied = [c for c in clears if not c.reason_code]
    assert len(applied) == 1
    assert applied[0].stopped is False
    durable_generation = await grants.control_generation(raw_db, scope)
    assert applied[0].generation == durable_generation == 3
    # The losing clear also reports the durable generation it observed.
    assert all(c.generation == durable_generation for c in clears)
    assert await grants.is_stopped(raw_db, scope) is False


@pytest.mark.asyncio
async def test_cancelled_mutation_rolls_back_before_next_writer(
        raw_db, monkeypatch):
    """A cancelled mutation must not leave an open transaction for the next."""
    original_audit = grants._audit_control
    calls = {"n": 0}

    async def flaky_audit(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise asyncio.CancelledError()
        return await original_audit(*args, **kwargs)

    monkeypatch.setattr(grants, "_audit_control", flaky_audit)
    with pytest.raises(asyncio.CancelledError):
        await grants.engage_emergency_stop(
            raw_db, scope_key=grants.SCOPE_GLOBAL, reason="cancelled",
            actor_user_id=1, admin_verified=True)

    # Nothing from the aborted transaction may be visible or later committed.
    cursor = await raw_db.db.execute(
        "SELECT COUNT(*) AS c FROM %s" % grants.ACTION_CONTROL_TABLE)
    assert int((await cursor.fetchone())["c"]) == 0

    result = await grants.engage_emergency_stop(
        raw_db, scope_key=grants.SCOPE_GLOBAL, reason="clean",
        actor_user_id=1, admin_verified=True)
    assert result.stopped is True
    assert result.generation == 1
    assert await grants.control_generation(raw_db) == 1
    cursor = await raw_db.db.execute(
        "SELECT stopped, generation FROM %s WHERE scope_key=?" % (
            grants.ACTION_CONTROL_TABLE),
        (grants.SCOPE_GLOBAL,))
    row = await cursor.fetchone()
    assert int(row["stopped"]) == 1 and int(row["generation"]) == 1
    cursor = await raw_db.db.execute(
        "SELECT COUNT(*) AS c FROM %s WHERE scope_key=? AND action='stop'" % (
            grants.ACTION_CONTROL_AUDIT_TABLE),
        (grants.SCOPE_GLOBAL,))
    assert int((await cursor.fetchone())["c"]) == 1


@pytest.mark.asyncio
async def test_control_result_is_re_read_from_durable_state(raw_db, monkeypatch):
    """Return values follow ``action_control_state`` after commit, not memory."""
    original_audit = grants._audit_control

    async def drifting_audit(conn, **kwargs):
        await original_audit(conn, **kwargs)
        # Model a durable adjustment (e.g. trigger/peer) that happens after
        # the in-memory generation was computed but before commit.
        await conn.execute(
            "UPDATE %s SET generation=generation+10 WHERE scope_key=?" % (
                grants.ACTION_CONTROL_TABLE),
            (kwargs["scope_key"],))

    monkeypatch.setattr(grants, "_audit_control", drifting_audit)
    scope = "chat:%d" % CHAT
    stopped = await grants.engage_emergency_stop(
        raw_db, scope_key=scope, reason="drift", actor_user_id=1,
        admin_verified=True)
    durable_generation = await grants.control_generation(raw_db, scope)
    assert stopped.stopped is True
    assert stopped.generation == durable_generation == 11

    cleared = await grants.clear_emergency_stop(
        raw_db, scope_key=scope, actor_user_id=1, admin_verified=True,
        expected_generation=durable_generation)
    durable_generation = await grants.control_generation(raw_db, scope)
    assert cleared.stopped is False
    assert cleared.generation == durable_generation == 22


@pytest.mark.asyncio
async def test_ordinary_non_grant_tools_are_unaffected(raw_db, monkeypatch):
    assert await grants.verify_dispatch(
        raw_db, _ctx(ref="bogus"), "execute_web_search", {}) is None
    assert policy.decide(_ctx(ref="bogus"), "execute_web_search",
                         {}).allowed is True
    assert policy.decide(_ctx(), "generate_image",
                         {"prompt": "кот"}).allowed is True

@pytest.mark.asyncio
async def test_cancel_managed_action_targets_one_live_action(raw_db):
    """Per-action admin cancel: one action stops, peers/scope keep working."""
    scope = "chat:%d" % CHAT
    assert await grants.register_managed_action(
        raw_db, action_ref="run-1", scope_key=scope)
    assert await grants.mark_managed_action_running(raw_db, "run-1")
    assert await grants.register_managed_action(
        raw_db, action_ref="run-2", scope_key=scope)

    assert await grants.cancel_managed_action(
        raw_db, "run-1", reason="admin_cancel", actor_user_id=1) is True
    ok, reason = await grants.managed_action_gate(
        raw_db, action_ref="run-1", scope_key=scope)
    assert ok is False
    assert reason == grants.REASON_MANAGED_ACTION_CANCELLED
    # The peer action in the same scope is untouched.
    ok, reason = await grants.managed_action_gate(
        raw_db, action_ref="run-2", scope_key=scope)
    assert ok is True and reason == ""

    # Idempotent: a second cancel reports success, not a fake new change.
    assert await grants.cancel_managed_action(
        raw_db, "run-1", actor_user_id=1) is True
    # A finished/cancelled row is not silently overwritten by finish().
    assert await grants.finish_managed_action(
        raw_db, "run-1", state="completed") is False
    assert await grants.managed_action_cancelled(raw_db, "run-1")
    # Unknown is not a fake success.
    assert await grants.cancel_managed_action(
        raw_db, "missing-action", actor_user_id=1) is False


@pytest.mark.asyncio
async def test_managed_action_registration_is_idempotent_for_same_identity(
        raw_db):
    """VOTE-REC-01: a durable retry resumes the same action, not a failure.

    A crash between registration and the effect must let recovery call
    ``register_managed_action`` again. The existing row is exactly the state
    the retry needs, so the same (ref, grant, scope) is an idempotent success;
    a *different* grant or scope under the same ref is a real conflict and
    stays fail-closed.
    """
    scope = "chat:%d" % CHAT
    assert await grants.register_managed_action(
        raw_db, action_ref="vote:v1:execute", grant_id="grant-1",
        scope_key=scope) is True
    # Identical retry (the crash-recovery path) reports success, one row.
    assert await grants.register_managed_action(
        raw_db, action_ref="vote:v1:execute", grant_id="grant-1",
        scope_key=scope) is True
    conn = raw_db.db
    cursor = await conn.execute(
        "SELECT COUNT(*) FROM action_managed_actions WHERE action_ref=?",
        ("vote:v1:execute",))
    assert (await cursor.fetchone())[0] == 1
    ok, reason = await grants.managed_action_gate(
        raw_db, "vote:v1:execute", scope_key=scope)
    assert ok is True and reason == ""
    # Hijacking the ref with a different grant or scope must not register.
    assert await grants.register_managed_action(
        raw_db, action_ref="vote:v1:execute", grant_id="grant-2",
        scope_key=scope) is False
    assert await grants.register_managed_action(
        raw_db, action_ref="vote:v1:execute", grant_id="grant-1",
        scope_key="chat:%d" % OTHER_CHAT) is False
    # Empty grant id (per-action admin cancel case) is also identity-checked.
    assert await grants.register_managed_action(
        raw_db, action_ref="run-1", scope_key=scope) is True
    assert await grants.register_managed_action(
        raw_db, action_ref="run-1", grant_id="grant-1",
        scope_key=scope) is False


@pytest.mark.asyncio
async def test_idempotent_registration_never_resurrects_a_cancelled_action(
        raw_db):
    """The executor gate, not registration, stays the authority on stop."""
    scope = "chat:%d" % CHAT
    assert await grants.register_managed_action(
        raw_db, action_ref="vote:v2:execute", scope_key=scope) is True
    assert await grants.cancel_managed_action(
        raw_db, "vote:v2:execute", actor_user_id=1) is True
    # Registration is satisfied by the durable row...
    assert await grants.register_managed_action(
        raw_db, action_ref="vote:v2:execute", scope_key=scope) is True
    # ...but the stopped action still cannot run.
    ok, reason = await grants.managed_action_gate(
        raw_db, "vote:v2:execute", scope_key=scope)
    assert ok is False
    assert reason == grants.REASON_MANAGED_ACTION_CANCELLED
