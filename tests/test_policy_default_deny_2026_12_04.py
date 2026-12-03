"""POLICY-DEFAULT-DENY (owner directive 2026-12-04 §10) — fail-closed classes.

Contract (behaviour, not implementation):

* an unknown/unmapped tool or capability is denied by the single policy seam;
* a capability whose declared auth class is missing or not a real registered
  class is denied (a new sensitive capability cannot inherit broad rights just
  because nobody classified it);
* explicitly registered ordinary tools (memory/external read, paid media,
  the existing admin diagnostic gate) keep working;
* a protected effect requested inside an ordinary/composite managed plan hits
  its own authorization: a free task grant never silently authorizes a
  personality change or a protected tool step;
* a genuinely granted protected effect still works.

The permissive baseline (2.58.305) passes the "should be denied" cases, hence
the RED/GREEN evidence in the delivery report.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from services import action_grants as grants
from services import action_policy as policy
from services import capability_registry as caps
from services import direct_capabilities as direct
from services import managed_directives as md
from services.database import DatabaseService
from services.shop_catalog import (
    MappingSettings, OfferContext, ProductKey, ShopCatalog,
)
from services.shop_grants import ActionGrantsPort
from services.shop_orders import OrderService
from services.shop_store import SQLiteShopStore
from services.tool_router import ToolContext

CHAT = -1001234567890
USER = 501
NOW = 1_700_000_000

# Contract strings kept local so the baseline run fails on behaviour, not on a
# missing import; the exported constants are pinned separately below.
REASON_UNKNOWN_CAPABILITY = "unknown_capability"
REASON_UNKNOWN_AUTH_CLASS = "unknown_auth_class"
REASON_DIRECTIVE_TOOL_UNCLASSIFIED = "directive_tool_unclassified"
REASON_DIRECTIVE_EFFECT_UNAUTHORIZED = "directive_effect_unauthorized"
MANAGED_BEHAVIOR_CAPABILITY = "managed_behavior"


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "policy-default-deny.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


def _ctx(query="обычный запрос"):
    return ToolContext(CHAT, query, user_id=USER)


async def _issue(db, capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,)):
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=USER,
        chat_id=CHAT, capabilities=capabilities,
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        ttl_seconds=3600, now=NOW)
    assert result.issued and result.grant is not None, result.reason_code
    return result.grant


async def _create(db, grant, steps):
    return await md.create_directive(
        db, owner_user_id=USER, chat_id=CHAT, steps=steps,
        trigger={"kind": "at", "at": NOW - 10},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        expires_at=NOW + 600, now=NOW)


# ── exported contract codes ────────────────────────────────────────────────

def test_exported_policy_contract_codes():
    assert policy.REASON_UNKNOWN_CAPABILITY == REASON_UNKNOWN_CAPABILITY
    assert policy.REASON_UNKNOWN_AUTH_CLASS == REASON_UNKNOWN_AUTH_CLASS
    assert md.REASON_DIRECTIVE_TOOL_UNCLASSIFIED == \
        REASON_DIRECTIVE_TOOL_UNCLASSIFIED
    assert md.REASON_DIRECTIVE_EFFECT_UNAUTHORIZED == \
        REASON_DIRECTIVE_EFFECT_UNAUTHORIZED
    assert caps.MANAGED_BEHAVIOR_CAPABILITY == MANAGED_BEHAVIOR_CAPABILITY
    assert md.MANAGED_BEHAVIOR_CAPABILITY == MANAGED_BEHAVIOR_CAPABILITY
    assert policy.auth_class_of(MANAGED_BEHAVIOR_CAPABILITY) == \
        caps.AUTH_PAID_DIRECTIVE


# ── classification: unknown vs known ordinary vs known sensitive ──────────

def test_unknown_tool_is_denied_not_default_allowed():
    decision = policy.decide(_ctx(), "execute_arbitrary_code")
    assert decision.allowed is False
    assert decision.reason_code == REASON_UNKNOWN_CAPABILITY
    assert decision.policy == policy.POLICY_DENY


def test_unclassified_mapped_capability_is_denied(monkeypatch):
    """A newly mapped capability with no metadata must not default to allow."""
    monkeypatch.setitem(direct.TOOL_CAPABILITY, "query_chat_memory",
                        "future_sensitive_capability")
    decision = policy.decide(_ctx(), "query_chat_memory")
    assert decision.allowed is False
    assert decision.reason_code == REASON_UNKNOWN_AUTH_CLASS


def test_capability_with_unregistered_auth_class_is_denied(monkeypatch):
    """A misclassified sensitive capability (unknown class) fails closed."""
    monkeypatch.setitem(direct.TOOL_CAPABILITY, "query_chat_memory",
                        "future_sensitive_capability")
    monkeypatch.setitem(
        caps.CAPABILITY_METADATA, "future_sensitive_capability",
        {"output_types": ("text",), "effect": caps.EFFECT_READ,
         "idempotent": True, "retryable": True,
         "auth_class": "future_grant_class_not_registered"})
    decision = policy.decide(_ctx(), "query_chat_memory")
    assert decision.allowed is False
    assert decision.reason_code == REASON_UNKNOWN_AUTH_CLASS


def test_capability_marked_default_is_not_known_ordinary(monkeypatch):
    """`default` was the old fallback, not a real authorization class."""
    monkeypatch.setitem(direct.TOOL_CAPABILITY, "query_chat_memory",
                        "future_sensitive_capability")
    monkeypatch.setitem(
        caps.CAPABILITY_METADATA, "future_sensitive_capability",
        {"output_types": ("text",), "effect": caps.EFFECT_READ,
         "idempotent": True, "retryable": True,
         "auth_class": "default"})
    decision = policy.decide(_ctx(), "query_chat_memory")
    assert decision.allowed is False
    assert decision.reason_code == REASON_UNKNOWN_AUTH_CLASS


def test_known_ordinary_and_existing_gate_tools_still_allowed():
    for name in ("execute_web_search", "get_recent_history", "generate_image",
                 "prompt_readback"):
        decision = policy.decide(_ctx("найди факт"), name)
        assert decision.allowed is True, (name, decision.reason_code)
    # The protected prompt readback keeps its existing admin gate class.
    assert policy.decide(_ctx(), "prompt_readback").auth_class == \
        caps.AUTH_ADMIN


def test_unknown_loop_tool_is_refused():
    assert md.is_safe_loop_tool("execute_web_search") is True
    assert md.is_safe_loop_tool("execute_arbitrary_code") is False


# ── composite plans cannot launder a protected effect ─────────────────────

@pytest.mark.asyncio
async def test_behavior_in_ordinary_composite_plan_is_denied(db):
    grant = await _issue(db)          # ordinary task grant: managed_directive
    result = await _create(db, grant, [{
        "action": "behavior", "mode": "set", "text": "пират",
        "expires_at": NOW + 600}])
    assert result.ok is False
    assert result.reason_code == REASON_DIRECTIVE_EFFECT_UNAUTHORIZED


@pytest.mark.asyncio
async def test_behavior_with_its_own_grant_is_allowed(db):
    grant = await _issue(
        db, capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,
                          MANAGED_BEHAVIOR_CAPABILITY))
    result = await _create(db, grant, [{
        "action": "behavior", "mode": "set", "text": "пират",
        "expires_at": NOW + 600}])
    assert result.ok is True, result.reason_code


@pytest.mark.asyncio
async def test_behavior_added_by_edit_is_denied(db):
    """An edit cannot add a protected effect the durable grant does not name."""
    grant = await _issue(db)
    created = await _create(db, grant, [{"action": "noop"}])
    assert created.ok is True, created.reason_code
    updated = await md.update_directive(
        db, created.directive.directive_id,
        expected_revision=created.directive.revision,
        steps=[{"action": "behavior", "mode": "set", "text": "пират",
                "expires_at": NOW + 600}],
        expires_at=NOW + 600, now=NOW)
    assert updated.ok is False
    assert updated.reason_code == REASON_DIRECTIVE_EFFECT_UNAUTHORIZED


@pytest.mark.asyncio
async def test_unknown_tool_step_in_composite_plan_is_denied(db):
    grant = await _issue(db)
    result = await _create(db, grant, [{
        "action": "tool", "tool": "execute_arbitrary_code",
        "arguments": {}}])
    assert result.ok is False
    assert result.reason_code == REASON_DIRECTIVE_TOOL_UNCLASSIFIED


@pytest.mark.asyncio
@pytest.mark.parametrize("product", [ProductKey.TASK, ProductKey.PERSONALITY])
async def test_real_product_grant_covers_behavior_step(tmp_path, product):
    """F1: production grant composition → create_directive, real DB/order."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    ts = int(now.timestamp())
    path = str(tmp_path / "shop-policy-e2e.db")
    db = DatabaseService(path)
    await db.initialize()
    store = SQLiteShopStore(path)
    try:
        catalog = ShopCatalog(settings=MappingSettings({}))
        orders = OrderService(store, catalog,
                              reservation_ttl=timedelta(minutes=15))
        port = ActionGrantsPort(db)
        assert port.available is True
        draft = orders.create_draft(
            buyer_user_id=USER, product_key=product, chat_id=CHAT, now=now)
        order = orders.freeze_quote(
            draft.order_id,
            context=OfferContext(chat_id=CHAT, target={"text": "стиль"}),
            expected_version=draft.version,
            idempotency_key="q:" + draft.order_id,
            duration_seconds=3600, now=now)
        grant_id = await port.issue_for_order(order)
        assert grant_id is not None
        grant = await grants.get_grant(db, grant_id)
        assert grant is not None
        assert MANAGED_BEHAVIOR_CAPABILITY in grant.capabilities
        created = await md.create_directive(
            db, owner_user_id=USER, chat_id=CHAT,
            steps=[{"action": "behavior", "mode": "set", "text": "стиль",
                    "expires_at": ts + 600}],
            trigger={"kind": "at", "at": ts - 10},
            grant_id=grant_id, expires_at=ts + 600, now=ts)
        assert created.ok is True, created.reason_code
    finally:
        await db.close()
        store.close()


@pytest.mark.asyncio
async def test_legacy_behavior_directive_is_fenced_at_execution(db):
    """A row created before the capability existed still cannot mutate."""
    grant = await _issue(
        db, capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,
                          MANAGED_BEHAVIOR_CAPABILITY))
    created = await _create(db, grant, [{
        "action": "behavior", "mode": "set", "text": "стиль",
        "expires_at": NOW + 600}])
    assert created.ok is True, created.reason_code
    # Simulate the durable grant of a legacy directive: only the old
    # managed_directive authority, no managed_behavior.
    await db.db.execute(
        "UPDATE %s SET capabilities=? WHERE grant_id=?"
        % grants.ACTION_GRANTS_TABLE,
        (json.dumps([md.MANAGED_DIRECTIVE_CAPABILITY]), grant.grant_id))
    await db.db.commit()
    executor = md.build_tool_executor(object(), None, db=db)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert result.state == md.STATE_FAILED
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.last_error == REASON_DIRECTIVE_EFFECT_UNAUTHORIZED


@pytest.mark.asyncio
async def test_task_grant_without_behavior_capability_is_denied(tmp_path):
    """The old TASK grant shape (managed_directive + shop_task_action) denies."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    ts = int(now.timestamp())
    path = str(tmp_path / "shop-policy-negative.db")
    db = DatabaseService(path)
    await db.initialize()
    try:
        ActionGrantsPort(db)          # installs the real shop capabilities
        issued = await grants.issue_grant(
            db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=USER,
            chat_id=CHAT,
            capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,
                          "shop_task_action"),
            scope={"params": {"directive": True}},
            source_kind=grants.SOURCE_ZERO_PRICE, order_id="legacy-task",
            ttl_seconds=3600, now=ts)
        assert issued.issued and issued.grant is not None
        denied = await md.create_directive(
            db, owner_user_id=USER, chat_id=CHAT,
            steps=[{"action": "behavior", "mode": "set", "text": "стиль",
                    "expires_at": ts + 600}],
            trigger={"kind": "at", "at": ts - 10},
            grant_id=issued.grant.grant_id, expires_at=ts + 600, now=ts)
        assert denied.ok is False
        assert denied.reason_code == REASON_DIRECTIVE_EFFECT_UNAUTHORIZED
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_protected_tool_step_cannot_ride_the_composite_grant(
        db, monkeypatch):
    """A moderation-class tool inside a task plan needs its own authority."""
    monkeypatch.setitem(direct.TOOL_CAPABILITY, "query_chat_memory",
                        "future_moderation_capability")
    monkeypatch.setitem(
        caps.CAPABILITY_METADATA, "future_moderation_capability",
        {"output_types": ("text",), "effect": caps.EFFECT_CREATE,
         "idempotent": False, "retryable": False,
         "auth_class": "moderation"})
    grant = await _issue(db)
    result = await _create(db, grant, [{
        "action": "tool", "tool": "query_chat_memory", "arguments": {}}])
    assert result.ok is False
    assert result.reason_code == REASON_DIRECTIVE_EFFECT_UNAUTHORIZED
