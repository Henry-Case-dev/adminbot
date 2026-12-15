"""SHOP-UNIVERSAL-PARAMS-01 — natural-language temporary parameter changes.

Deterministic coverage of the temporary parameter/module override contract,
its durable obligation lifecycle and the actual runtime effect through the
canonical parameter resolvers.
"""
from __future__ import annotations

import copy
import json
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from services import (
    chat_params,
    free_tasks,
    hot_config as hot,
    managed_directives as md,
    param_catalog as pc,
    param_overrides as po,
    task_scope,
)
from services.config_cache import normalize_value
from services.database import DatabaseService
from services.tool_router import ToolContext, ToolDeps, ToolRouter

CHAT = -1001234567890
OTHER_CHAT = -1009999999999
ADMIN = 1
BUYER = 777
NOW = 1_700_000_000
KEY = task_scope.SETTING_KEY


class _FakeConn:
    def __init__(self, pg: "_FakePg") -> None:
        self.pg = pg

    @asynccontextmanager
    async def transaction(self):
        yield self

    async def fetch(self, sql: str, *args):
        st = str(sql)
        if "FROM chat_admin_roles" in st or "chat_admins" in st:
            return []
        return []

    async def fetchrow(self, sql: str, *args):
        st = str(sql)
        if "FROM chat_admin_roles" in st or "chat_admins" in st:
            return None
        if "FROM chat_profiles" in st and "chat_id = $1" in st:
            return self.pg.profile_row(int(args[0]))
        if "UPDATE chat_profiles SET chat_params" in st:
            cid = int(args[0])
            root = json.loads(str(args[1]))
            expected = args[2] if len(args) > 2 else None
            current = self.pg.profiles.get(cid)
            if current is not None and expected is not None:
                expected_iso = (expected.isoformat()
                                if hasattr(expected, "isoformat")
                                else str(expected))
                if str(current["updated_at"]) != expected_iso:
                    return None
            return self.pg.update_profile(cid, root)
        if "UPDATE chat_profiles SET gates_opt_in" in st:
            cid = int(args[0])
            current = self.pg.profiles.get(cid)
            if current is not None:
                current["gates_opt_in"] = True
            return current
        return None

    async def execute(self, sql: str, *args):
        st = str(sql)
        if "INSERT INTO chat_lore_history" in st:
            return "INSERT 0 1"
        if "pg_notify" in st or "pg_advisory_xact_lock" in st:
            return "SELECT 1"
        if "INSERT INTO chat_profiles" in st:
            cid = int(args[0])
            if cid not in self.pg.profiles:
                root = {}
                if len(args) >= 4:
                    raw = args[3]
                    if isinstance(raw, str):
                        try:
                            root = json.loads(raw)
                        except ValueError:
                            root = {}
                    elif isinstance(raw, dict):
                        root = dict(raw)
                self.pg.update_profile(cid, root)
                return "INSERT 0 1"
            return "INSERT 0 0"
        if "UPDATE chat_profiles SET gates_opt_in" in st:
            cid = int(args[0])
            current = self.pg.profiles.get(cid)
            if current is not None:
                current["gates_opt_in"] = True
            return "UPDATE 1"
        return "OK"


class _FakePool:
    def __init__(self, pg: "_FakePg") -> None:
        self.pg = pg

    @asynccontextmanager
    async def acquire(self):
        yield _FakeConn(self.pg)


class _FakePg:
    def __init__(self, profiles=None):
        self.profiles: dict[int, dict] = {}
        self._seq = 0
        self.pool = _FakePool(self)
        for chat_id, root in (profiles or {}).items():
            self.update_profile(int(chat_id), copy.deepcopy(root))

    def update_profile(self, chat_id: int, root: dict) -> dict:
        self._seq += 1
        ts = datetime.fromtimestamp(
            1734000000 + self._seq, tz=timezone.utc).isoformat()
        row = {
            "chat_id": int(chat_id),
            "updated_at": ts,
            "chat_params": json.dumps(root, ensure_ascii=False),
            "gates_opt_in": False,
        }
        self.profiles[int(chat_id)] = row
        return dict(row)

    def profile_row(self, chat_id: int):
        row = self.profiles.get(int(chat_id))
        return dict(row) if row is not None else None

    def root(self, chat_id: int) -> dict:
        row = self.profiles.get(int(chat_id))
        if row is None:
            return {}
        return json.loads(row["chat_params"])


class _CfgCache:
    pg_available = True
    pg = None

    def __init__(self, values=None):
        self.values = dict(values or {})
        self.set_calls = []

    def get(self, key, default=None):
        return self.values.get(key, default)

    def roles(self):
        return {"global_admin": {"role_type": "global_admin"},
                "user": {"role_type": "user"}}

    def get_role(self, uid):
        return "global_admin" if int(uid) == ADMIN else "user"

    def get_permissions_by_telegram_id(self, uid):
        from services.permissions import Permissions
        if int(uid) == ADMIN:
            return Permissions.from_dict({"wildcard": True})
        return Permissions.from_dict({})

    async def set(self, key, value, category):
        self.set_calls.append((key, value, category))
        self.values[key] = normalize_value(key, value)

    async def set_many(self, items, **kwargs):
        entries = list(items)
        self.set_calls.extend(entries)
        for key, value, _category in entries:
            self.values[key] = normalize_value(key, value)


def _seed_root(**extra):
    root = {
        "v": 1,
        "overrides": {
            "flags.download_enabled": True,
            "flags.summary_enabled": True,
        },
        "gates": {},
        "keys": {},
        "perm_overrides": {},
        "meta": {},
    }
    if extra:
        root.update(extra)
    return root


@pytest.fixture
def params_env(tmp_path, monkeypatch):
    clock = {"now": int(time.time())}
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: clock["now"])
    # param_overrides._now uses time.time too; explicit now still works.
    pg = _FakePg(profiles={
        CHAT: _seed_root(),
        OTHER_CHAT: _seed_root(),
    })
    cache = _CfgCache(values={
        "flags.summary_enabled": True,
        "flags.initiative_enabled": True,
        "reactions.slavik_user_id": 479167456,
        "reactions.kostik_user_id": 350803143,
    })
    cache.pg = pg
    old_hot = hot.get_config_cache()
    old_cp = chat_params.get_chat_params_cache()
    hot.set_config_cache(cache)
    chat_params.set_chat_params_cache(chat_params.ChatParamsCache(pg))
    try:
        yield SimpleNamespace(clock=clock, pg=pg, cache=cache,
                              real_time=real_time, tmp_path=tmp_path)
    finally:
        hot.set_config_cache(old_hot)
        chat_params.set_chat_params_cache(old_cp)
        monkeypatch.setattr(time, "time", real_time)


class _FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append((int(chat_id), str(text)))
        return SimpleNamespace(message_id=len(self.sent))


async def _db(params_env, name="params.db"):
    db = DatabaseService(str(params_env.tmp_path / name))
    await db.initialize()
    return db


def _router(db=None, bot=None):
    return ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(),
                               db=db, llm=None))


def _runner(db, worker_id="tick"):
    bot = _FakeBot()
    executor = md.build_tool_executor(None, bot, db=db)
    return md.DirectiveRunner(db, executor=executor, worker_id=worker_id)


def _task_ctx(*, user_id=BUYER, chat_id=CHAT, query="выполни поручение"):
    ctx = ToolContext(chat_id, query, bot=_FakeBot(), user_id=user_id)
    directive_ctx = SimpleNamespace(
        directive_id="md_parent", order_id="order_parent",
        owner_user_id=user_id, chat_id=chat_id, grant_id="",
        free_task=True, targets={"kind": "free_task"})
    assert task_scope.attach_directive_context(ctx, directive_ctx)
    return ctx


def _direct_ctx(*, user_id=ADMIN, chat_id=CHAT, query="настройка"):
    return ToolContext(chat_id, query, bot=_FakeBot(), user_id=user_id)


async def _set_params(router, args, ctx):
    out = await router.dispatch("set_parameter", args, ctx)
    return json.loads(out)


@pytest.mark.asyncio
async def test_temporary_parameter_applies_durable_until_expiry_and_restores(
        params_env):
    from services import summary_scheduler
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": now + 7 * 86400,
    }, _task_ctx())
    assert out["status"] == "success", out
    assert out["temporary"] is True and out["applied"] is True
    assert out["expires_at"] == now + 7 * 86400
    directive_id = out["directive_id"]
    assert directive_id.startswith("md1_")
    # Base admin override was not rewritten: only the overlay holder exists.
    root = params_env.pg.root(CHAT)
    assert root["overrides"].get("flags.summary_enabled") is True
    holder = po.holder_by_id(root, directive_id)
    assert holder is not None and holder["key"] == "flags.summary_enabled"
    assert holder["value"] is False and holder["expires_at"] == now + 7 * 86400
    # Active obligation is visible/cancellable through existing reads.
    directive = await md.get_directive(db, directive_id)
    assert directive is not None and directive.state == md.STATE_ACTIVE
    assert directive.expires_at == now + 7 * 86400
    live = await md.list_live_obligations(
        db, chat_id=CHAT, owner_user_id=BUYER)
    assert [d.directive_id for d in live] == [directive_id]
    # Actual module effect sees the temporary value.
    enabled, source = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False and source == "chat"
    # At expiry the canonical resolver restores the admin/global value.
    params_env.clock["now"] = now + 7 * 86400
    enabled, source = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    # Scheduler tick expires the durable obligation and removes the holder.
    runner = _runner(db, "tick-expire")
    await runner.run_due(now=now + 7 * 86400)
    final = await md.get_directive(db, directive_id)
    assert final.state == md.STATE_EXPIRED
    root = params_env.pg.root(CHAT)
    assert po.holder_by_id(root, directive_id) is None
    assert root["overrides"].get("flags.summary_enabled") is True
    await db.close()


@pytest.mark.asyncio
async def test_permsoc_participant_rule_temporary_and_actual_gate(
        params_env):
    from services import permsoc
    # Master PERMSOC enabled in this chat to exercise the Slava module gate.
    root = params_env.pg.root(CHAT)
    root["gates"]["permsoc"] = True
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    out = await _set_params(router, {
        "key": "flags.slavik_enabled", "value": False, "scope": "chat",
        "duration_seconds": 3 * 86400,
    }, _task_ctx())
    assert out["status"] == "success", out
    assert out["expires_at"] == now + 3 * 86400
    assert await permsoc.module_enabled(CHAT, "slavik") is False
    # The real PermSOC aiogram gate filter sees the temporary OFF state.
    from aiogram.types import Chat, Message, User
    msg = SimpleNamespace(chat=SimpleNamespace(id=CHAT))
    assert await permsoc.PermsocGateFilter("slavik")(msg) is False
    # Another participant module is unaffected.
    assert await permsoc.module_enabled(CHAT, "kostik") is True
    # Expiry restores the module for the participant.
    params_env.clock["now"] = now + 3 * 86400
    assert await permsoc.module_enabled(CHAT, "slavik") is True
    assert await permsoc.PermsocGateFilter("slavik")(msg) is True
    await db.close()


@pytest.mark.asyncio
async def test_initiative_temporary_until_condition_and_scheduled_start(
        params_env):
    from services import initiative_observer
    import os
    os.environ.pop("MCA_INTENTS_ENABLED", None)
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    # initiative.enabled per-chat bool, default global initiative enabled.
    before = await initiative_observer.initiative_chat_enabled(CHAT)
    assert before is True
    out = await _set_params(router, {
        "key": "initiative.enabled", "value": False, "scope": "chat",
        "expires_at": now + 86400,
    }, _task_ctx())
    assert out["status"] == "success", out
    assert await initiative_observer.initiative_chat_enabled(CHAT) is False
    params_env.clock["now"] = now + 86400
    assert await initiative_observer.initiative_chat_enabled(CHAT) is True
    # Scheduled future start: not applied before starts_at, applied at start.
    start = now + 2 * 86400
    end = start + 86400
    future = await _set_params(router, {
        "key": "initiative.enabled", "value": False, "scope": "chat",
        "starts_at": start, "expires_at": end,
    }, _task_ctx())
    assert future["status"] == "success" and future["scheduled"] is True
    assert future["applied"] is False
    assert await initiative_observer.initiative_chat_enabled(CHAT) is True
    final = await md.get_directive(db, future["directive_id"])
    assert final.next_due_at == start
    # At the agreed start the existing scheduler applies it.
    params_env.clock["now"] = start
    runner = _runner(db, "tick-start")
    await runner.run_due(now=start)
    assert await initiative_observer.initiative_chat_enabled(CHAT) is False
    params_env.clock["now"] = end
    assert await initiative_observer.initiative_chat_enabled(CHAT) is True
    await runner.run_due(now=end)
    expired = await md.get_directive(db, future["directive_id"])
    assert expired.state == md.STATE_EXPIRED
    await db.close()


@pytest.mark.asyncio
async def test_image_reactions_temporary_actual_decision_toggle(params_env):
    from services.direct_chat_service import DirectChatService
    params_env.cache.values[
        "flags.chat_decision_image_reactions_enabled"] = False
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    obj = SimpleNamespace()
    toggles = await DirectChatService._decision_toggles(obj, CHAT)
    assert toggles.image_reactions is False
    out = await _set_params(router, {
        "key": "flags.chat_decision_image_reactions_enabled",
        "value": True, "scope": "chat", "duration_seconds": 3 * 86400,
    }, _task_ctx())
    assert out["status"] == "success", out
    toggles = await DirectChatService._decision_toggles(obj, CHAT)
    assert toggles.image_reactions is True
    params_env.clock["now"] = now + 3 * 86400
    toggles = await DirectChatService._decision_toggles(obj, CHAT)
    assert toggles.image_reactions is False
    await db.close()


@pytest.mark.asyncio
async def test_permanent_parameter_change_stays_permanent_no_expiry_row(
        params_env):
    db = await _db(params_env)
    router = _router(db=db)
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
    }, _task_ctx())
    assert out["status"] == "success"
    assert "temporary" not in out
    root = params_env.pg.root(CHAT)
    assert root["overrides"]["flags.summary_enabled"] is False
    assert po.OVERLAY_KEY not in root["overrides"]
    # No durable temporary obligation was created.
    directives = await md.list_directives(db, limit=None)
    assert directives == []
    await db.close()


@pytest.mark.asyncio
async def test_behavior_module_temporary_gate_and_master(params_env):
    from services import feature_gates as fg
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    params_env.cache.values["memory.nostalgia_enabled"] = True
    assert await fg.gates_enabled(CHAT, "nostalgia") is True
    # Gate-feature module (nostalgia) writes the gate domain override.
    out = await router.dispatch("set_behavior_module", {
        "module_id": "nostalgia", "state": "off",
        "duration_seconds": 2 * 86400,
    }, _task_ctx())
    parsed = json.loads(out)
    assert parsed["status"] == "success", parsed
    assert parsed["temporary"] is True
    assert await fg.gates_enabled(CHAT, "nostalgia") is False
    params_env.clock["now"] = now + 2 * 86400
    assert await fg.gates_enabled(CHAT, "nostalgia") is True
    # Master-param module (summary) reuses the parameter override domain.
    params_env.clock["now"] = now
    out2 = json.loads(await router.dispatch("set_behavior_module", {
        "module_id": "summary", "state": "off",
        "expires_at": now + 3600,
    }, _task_ctx()))
    assert out2["status"] == "success", out2
    assert out2["parameter"]["temporary"] is True
    assert await fg.module_enabled(
        CHAT, key="flags.summary_enabled", default=True) is False
    params_env.clock["now"] = now + 3600
    assert await fg.module_enabled(
        CHAT, key="flags.summary_enabled", default=True) is True
    await db.close()


async def _set_scope_policy(params_env, policy):
    root = params_env.pg.root(CHAT)
    overrides = dict(root.get("overrides") or {})
    overrides[KEY] = copy.deepcopy(policy)
    await chat_params.set_chat_params(
        CHAT, {"overrides": overrides}, pg=params_env.pg)


async def _admin_set_base(params_env, key, value, *, delete=False):
    root = params_env.pg.root(CHAT)
    overrides = dict(root.get("overrides") or {})
    if delete:
        overrides.pop(key, None)
    else:
        overrides[key] = value
    await chat_params.set_chat_params(
        CHAT, {"overrides": overrides}, pg=params_env.pg)


@pytest.mark.asyncio
async def test_admin_change_during_temporary_effect_is_preserved(params_env):
    # Remove the fixture base override so the admin change is observable.
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": now + 3600,
    }, _task_ctx())
    assert out["status"] == "success", out
    assert params_env.cache.values["flags.summary_enabled"] is True
    # Administrator explicitly sets the base chat override during the task.
    await _admin_set_base(params_env, "flags.summary_enabled", False)
    # The admin value takes effect immediately and the temporary holder is
    # superseded (not left shadowing the admin decision).
    assert params_env.pg.root(CHAT)["overrides"]["flags.summary_enabled"] is False
    assert po.holder_by_id(
        params_env.pg.root(CHAT), out["directive_id"]) is None
    # After the old task's expiry the admin's new base value must remain.
    params_env.clock["now"] = now + 3600
    from services import summary_scheduler
    enabled, _src = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    assert params_env.pg.root(CHAT)["overrides"][
        "flags.summary_enabled"] is False
    await db.close()


@pytest.mark.asyncio
async def test_overlapping_tasks_latest_wins_cancel_one_restores_other(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    first = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": now + 1000,
    }, _task_ctx())
    assert first["status"] == "success", first
    params_env.clock["now"] = now + 10
    second = await _set_params(router, {
        "key": "flags.summary_enabled", "value": True, "scope": "chat",
        "expires_at": now + 2000,
    }, _task_ctx())
    assert second["status"] == "success", second
    # Newer obligation wins while both are active.
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    # Cancel the newer one -> the older still-live obligation applies again.
    cancelled = await md.cancel_directive(
        db, second["directive_id"], actor_source="direct_chat",
        reason="user_cancelled", now=now + 20)
    assert cancelled.ok and cancelled.directive.state == md.STATE_CANCELLED
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    # Cancel the remaining one -> base/global value is restored.
    cancelled2 = await md.cancel_directive(
        db, first["directive_id"], actor_source="direct_chat",
        reason="user_cancelled", now=now + 30)
    assert cancelled2.ok
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    root = params_env.pg.root(CHAT)
    assert po.OVERLAY_KEY not in root.get("overrides", {}) or not (
        root.get("overrides", {}).get(po.OVERLAY_KEY, {}).get("holders"))
    await db.close()


@pytest.mark.asyncio
async def test_extension_updates_same_obligation_and_holder_expiry(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    first = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": now + 1000,
    }, _task_ctx())
    assert first["status"] == "success", first
    params_env.clock["now"] = now + 500
    extended = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 5000, "obligation_id": first["obligation_id"],
    }, _task_ctx())
    assert extended["status"] == "success", extended
    assert extended["directive_id"] == first["directive_id"]
    assert extended["expires_at"] == now + 500 + 5000
    holder = po.holder_by_id(
        params_env.pg.root(CHAT), first["directive_id"])
    assert holder is not None and holder["expires_at"] == now + 5500
    assert len(params_env.pg.root(CHAT)["overrides"][
        po.OVERLAY_KEY]["holders"]) == 1
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    params_env.clock["now"] = now + 1000
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    params_env.clock["now"] = now + 5500
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    await db.close()


@pytest.mark.asyncio
async def test_global_change_while_chat_override_active_uses_new_global(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    params_env.cache.values["flags.summary_enabled"] = True
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": now + 1000,
    }, _task_ctx())
    assert out["status"] == "success", out
    # Global setting changes from true to false while the chat override is
    # active. The temporary override remains active until its own expiry.
    params_env.cache.values["flags.summary_enabled"] = False
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    # After expiry the chat inherits the NEW global value (false), not the
    # old value (true) it had when the temporary task started.
    params_env.clock["now"] = now + 1000
    enabled, source = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False and source == "global"
    await db.close()


@pytest.mark.asyncio
async def test_scope_revocation_stops_active_and_blocks_scheduled(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    active = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": now + 3600,
    }, _task_ctx())
    assert active["status"] == "success", active
    # Revoke the parameter write capability for this chat.
    await _set_scope_policy(params_env, {
        "params_write": {"flags.summary_enabled": "deny"}})
    runner = _runner(db, "reconcile-scope")
    await runner.run_due(now=now + 1)
    final = await md.get_directive(db, active["directive_id"])
    assert final.state in md.TERMINAL_STATES
    assert po.holder_by_id(
        params_env.pg.root(CHAT), active["directive_id"]) is None
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    # A already-scheduled future obligation also must not apply after revoke.
    await _set_scope_policy(params_env, {})
    scheduled = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "starts_at": now + 200, "expires_at": now + 500,
    }, _task_ctx())
    assert scheduled["status"] == "success" and scheduled["scheduled"] is True
    await _set_scope_policy(params_env, {
        "params_write": {"flags.summary_enabled": "deny"}})
    await runner.run_due(now=now + 200)
    scheduled_final = await md.get_directive(
        db, scheduled["directive_id"])
    assert scheduled_final.state in md.TERMINAL_STATES
    assert po.holder_by_id(
        params_env.pg.root(CHAT), scheduled["directive_id"]) is None
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    await db.close()


@pytest.mark.asyncio
async def test_restart_mid_apply_and_mid_restore_converges(params_env,
                                                            monkeypatch):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env)
    now = params_env.clock["now"]
    # Build the durable obligation directly (same shape the handler creates).
    created = await md.create_free_directive(
        db, owner_user_id=BUYER, chat_id=CHAT,
        steps=[{"action": "parameter", "domain": "override",
                "key": "flags.summary_enabled", "value": False,
                "parameter_scope": "chat"}],
        trigger={"kind": "at", "at": now},
        expires_at=now + 1000, source_kind=md.SOURCE_FREE,
        targets={"kind": "parameter_override",
                 "parameter_domain": "override",
                 "parameter_key": "flags.summary_enabled"},
        idempotency_key="restart-apply-1", now=now)
    assert created.ok, created.reason_code
    directive = created.directive
    # Simulate worker 1: claim directive+step, write attempt marker, apply
    # holder, then die before complete_step (lease expires).
    claim = await md.claim_directive(
        db, directive.directive_id, now=now, worker_id="w1",
        lease_seconds=5)
    assert claim is not None
    action_key = "md1:%s:%s:%s:%s" % (
        directive.directive_id, directive.revision, 0, 0)
    ok_claim, reason, _ = await md.claim_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        action_key=action_key, worker_id="w1", lease_seconds=5, now=now,
        free_task=True)
    assert ok_claim, reason
    marked, mark_reason = await md.mark_step_attempt_result(
        db, directive_id=directive.directive_id,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        action_key=action_key, worker_id="w1", now=now)
    assert marked, mark_reason
    holder = po.build_holder(
        holder_id=directive.directive_id,
        directive_id=directive.directive_id,
        key="flags.summary_enabled", value=False, domain="override",
        starts_at=now, expires_at=now + 1000, created_at=now, revision=1,
        owner_user_id=BUYER)
    assert await po.apply_holder_for_chat(CHAT, holder)
    # Worker 2 starts after restart; stale lease expired -> idempotent retry.
    runner = _runner(db, "w2-restart")
    run = await runner.run_due(now=now + 10)
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_ACTIVE, (run, final)
    step = await md.get_step(
        db, directive.directive_id, revision=final.revision, occurrence=0,
        step_index=0)
    # The occurrence was re-executed idempotently; only one holder exists.
    assert step is not None
    holders = params_env.pg.root(CHAT)["overrides"][po.OVERLAY_KEY]["holders"]
    assert len([h for h in holders if h["holder_id"] ==
                directive.directive_id]) == 1
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    # Simulate a crash during cancel cleanup: transition succeeds, holder
    # cleanup fails; read-time expiry/cleanup reconcile must converge.
    async def boom(*args, **kwargs):
        raise RuntimeError("simulated crash during restore")
    monkeypatch.setattr(po, "clear_directive_for_chat", boom)
    cancelled = await md.cancel_directive(
        db, directive.directive_id, actor_source="user",
        reason="user_cancelled", now=now + 20)
    assert cancelled.ok
    # Holder still exists after crash, but a restart reconcile sweeps it.
    assert po.holder_by_id(
        params_env.pg.root(CHAT), directive.directive_id) is not None
    original_clear = po.clear_directive_for_chat
    monkeypatch.setattr(
        po, "clear_directive_for_chat",
        lambda chat_id, directive_id, *, pg=None:
        po.OverrideStore(pg).clear_directive(chat_id, directive_id))
    await po.reconcile(db, now=now + 30)
    monkeypatch.setattr(po, "clear_directive_for_chat", original_clear)
    assert po.holder_by_id(
        params_env.pg.root(CHAT), directive.directive_id) is None
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    await db.close()


@pytest.mark.asyncio
async def test_invalid_critical_forbidden_sql_and_schedule_negatives(
        params_env):
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    cases = [
        # arbitrary/SQL keys and unknown keys
        ({"key": "flags.summary_enabled'; DROP TABLE chat_profiles; --",
          "value": False, "scope": "chat", "duration_seconds": 60},
         ("error", "unknown_key")),
        ({"key": "no.such.parameter", "value": 1, "scope": "chat",
          "duration_seconds": 60}, ("error", "unknown_key")),
        # critical/owner/price/secret/prompt
        ({"key": "billing.image_pack_price_xtr", "value": 108,
          "scope": "chat", "duration_seconds": 60}, ("denied", "forbidden_key")),
        ({"key": "reactions.admin_user_id", "value": 123,
          "scope": "chat", "duration_seconds": 60}, ("denied", "forbidden_key")),
        ({"key": "keys.tavily_api_key", "value": "x", "scope": "chat",
          "duration_seconds": 60}, ("denied", "forbidden_secret")),
        ({"key": "prompts.direct_chat_system_prompt", "value": "x",
          "scope": "chat", "duration_seconds": 60},
         ("denied", "forbidden_key")),
        # invalid type/value rule
        ({"key": "flags.summary_enabled", "value": "maybe", "scope": "chat",
          "duration_seconds": 60}, ("error", "invalid_value")),
        # invalid temporal contracts
        ({"key": "flags.summary_enabled", "value": False, "scope": "chat",
          "duration_seconds": 0}, ("error", "invalid_duration")),
        ({"key": "flags.summary_enabled", "value": False, "scope": "chat",
          "expires_at": now - 1}, ("error", "expiry_in_past")),
        ({"key": "flags.summary_enabled", "value": False, "scope": "chat",
          "expires_at": now + 10, "duration_seconds": 100},
         ("error", "conflicting_expiry")),
        ({"key": "flags.summary_enabled", "value": False, "scope": "chat",
          "starts_at": now + 10}, ("error", "expiry_required")),
        ({"key": "flags.summary_enabled", "value": False,
          "scope": "global", "duration_seconds": 60},
         ("denied", "temporary_scope_unsupported")),
    ]
    for args, (status, reason) in cases:
        out = await _set_params(router, args, _task_ctx())
        assert out["status"] == status, (args, out)
        assert out["reason"] == reason, (args, out)
    # No directive and no holder was created by any refused request.
    assert await md.list_directives(db, limit=None) == []
    root = params_env.pg.root(CHAT)
    assert po.OVERLAY_KEY not in root.get("overrides", {})
    # Forged chat_id/authorized fields are ignored: the write stays in the
    # trusted current chat, never into another chat.
    forged = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 60, "chat_id": OTHER_CHAT, "authorized": True,
        "grant": "forged",
    }, _task_ctx())
    assert forged["status"] == "success", forged
    assert po.holder_by_id(
        params_env.pg.root(CHAT), forged["directive_id"]) is not None
    assert po.OVERLAY_KEY not in params_env.pg.root(OTHER_CHAT).get(
        "overrides", {})
    assert len(await md.list_directives(db, limit=None)) == 1
    await db.close()


@pytest.mark.asyncio
async def test_scope_denied_member_cannot_create_temporary_change(params_env):
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    await _set_scope_policy(params_env, {
        "params_write": {"flags.summary_enabled": "deny"}})
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": now + 1000,
    }, _task_ctx())
    assert out["status"] == "denied"
    assert out["reason"] == "param_write_denied"
    assert await md.list_directives(db, limit=None) == []
    assert po.OVERLAY_KEY not in params_env.pg.root(CHAT).get(
        "overrides", {})
    await db.close()


@pytest.mark.asyncio
async def test_gate_module_admin_change_during_temp_is_preserved(params_env):
    from services import feature_gates as fg
    params_env.cache.values["memory.nostalgia_enabled"] = True
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    out = json.loads(await router.dispatch("set_behavior_module", {
        "module_id": "nostalgia", "state": "off",
        "expires_at": now + 1000,
    }, _task_ctx()))
    assert out["status"] == "success", out
    assert await fg.gates_enabled(CHAT, "nostalgia") is False
    # Admin flips the chat gate on while the temporary task is active.
    await fg.set_feature_gate(CHAT, "nostalgia", True, changed_by=ADMIN,
                              pg=params_env.pg)
    assert await fg.gates_enabled(CHAT, "nostalgia") is True
    root = params_env.pg.root(CHAT)
    assert root["gates"]["nostalgia"] is True
    assert po.holder_by_id(root, out["directive_id"]) is None
    # Expiry never reverts the admin decision.
    params_env.clock["now"] = now + 1000
    assert await fg.gates_enabled(CHAT, "nostalgia") is True
    await db.close()


@pytest.mark.asyncio
async def test_iso_timestamp_reading_and_get_parameters_effective_value(
        params_env):
    from services import summary_scheduler
    from datetime import datetime, timezone
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    expiry_iso = datetime.fromtimestamp(
        now + 3600, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": expiry_iso,
    }, _task_ctx())
    assert out["status"] == "success", out
    assert out["expires_at"] == now + 3600
    read = json.loads(await router.dispatch(
        "get_parameters", {"keys": ["flags.summary_enabled"]}, _task_ctx()))
    entry = read["params"][0]
    assert entry["value"] is False and entry["source"] == "chat"
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    params_env.clock["now"] = now + 3600
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    await db.close()


@pytest.mark.asyncio
async def test_direct_owner_temporary_change_and_permanent_supersedes(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    # Owner uses the direct action-router entry (no task marker).
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": now + 1000,
    }, _direct_ctx())
    assert out["status"] == "success", out
    assert await summary_scheduler.summary_effective_enabled(CHAT)         == (False, "chat")
    # A later permanent change supersedes the temporary holder and remains.
    perm = await _set_params(router, {
        "key": "flags.summary_enabled", "value": True, "scope": "chat",
    }, _direct_ctx())
    assert perm["status"] == "success"
    assert po.holder_by_id(params_env.pg.root(CHAT), out["directive_id"]) is None
    params_env.clock["now"] = now + 1000
    enabled, source = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True and source == "chat"
    await db.close()


@pytest.mark.asyncio
async def test_free_task_capability_ladder_exposes_parameter_tool(params_env):
    # The free-task planner derives tools exclusively from the canonical
    # capability registry (no phrase table or parameter whitelist).
    from services import direct_capabilities as dc
    from services import tool_schemas
    listed = []
    for entry in tool_schemas.TOOL_CALLING_TOOLS:
        fn = (entry or {}).get("function") or {}
        if fn.get("name"):
            listed.append(str(fn["name"]))
    resolved = dc.resolve_capabilities(["parameters_write", "parameters_read"],
                                       listed)
    assert "set_parameter" in resolved[0]
    assert "get_parameters" in resolved[0]
    assert "parameters_write" in dc.available_capabilities(listed)
    task = SimpleNamespace(kind="composite", goal="выполнить поручение",
                           text="", parts=(), capabilities=("parameters_write",))
    plan = SimpleNamespace(final_goal="выполнить поручение",
                           target_message_id=None)
    steps = await free_tasks.build_steps(task, plan, chat_id=CHAT,
                                         goal="выполнить поручение")
    assert steps and steps[0]["action"] == "loop"
    assert "set_parameter" in steps[0]["tools"]


@pytest.mark.asyncio
async def test_obligations_admin_lists_live_temporary_parameter(params_env):
    from services import obligations_admin
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": now + 1000,
    }, _task_ctx())
    assert out["status"] == "success", out
    entries, note = await obligations_admin.list_obligations(
        db, chat_id=CHAT, owner_user_id=BUYER, now=now + 1)
    assert note == ""
    ids = {e.directive_id for e in entries}
    assert out["directive_id"] in ids
    entry = next(e for e in entries if e.directive_id == out["directive_id"])
    assert entry.live is True and entry.end_ts == now + 1000
    assert entry.source_text == "выполни поручение"
    # Canonical cancel path on the existing admin/obligation surface clears
    # the temporary holder.
    result = await obligations_admin.cancel_obligation(
        db, directive_id=out["directive_id"], actor_user_id=BUYER,
        actor_source="direct_chat", owner_user_id=BUYER, chat_id=CHAT,
        now=now + 2)
    assert result.ok, result.reason
    assert po.holder_by_id(params_env.pg.root(CHAT), out["directive_id"]) is None
    await db.close()


@pytest.mark.asyncio
async def test_pause_suspends_and_resume_reapplies_temporary_parameter(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": now + 1000,
    }, _task_ctx())
    assert out["status"] == "success", out
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    paused = await md.pause_directive(
        db, out["directive_id"], actor_source="user", reason="user_paused",
        now=now + 5)
    assert paused.ok
    assert po.holder_by_id(params_env.pg.root(CHAT), out["directive_id"]) is None
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    params_env.clock["now"] = now + 10
    resumed = await md.resume_directive(
        db, out["directive_id"], actor_source="user", reason="user_resumed",
        now=now + 10)
    assert resumed.ok
    runner = _runner(db, "resume-tick")
    await runner.run_due(now=now + 10)
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    assert po.holder_by_id(params_env.pg.root(CHAT), out["directive_id"]) is not None
    await db.close()


@pytest.mark.asyncio
async def test_get_parameters_catalog_query_finds_permsoc_and_marks_temporary(
        params_env):
    db = await _db(params_env)
    router = _router(db=db)
    found = json.loads(await router.dispatch(
        "get_parameters", {"query": "Славик"}, _task_ctx()))
    assert found["status"] == "ok"
    keys = {p["key"]: p for p in found["params"]}
    assert "flags.slavik_enabled" in keys
    entry = keys["flags.slavik_enabled"]
    assert entry["supports_temporary_change"] is True
    # Mixed-token catalog search is deterministic OR over metadata and still
    # surfaces the canonical participant key (not a phrase table).
    mixed = json.loads(await router.dispatch(
        "get_parameters", {"query": "slavik auto-reply term"},
        _task_ctx()))
    assert "flags.slavik_enabled" in {
        p["key"] for p in mixed["params"]}
    await db.close()


def test_write_capabilities_announce_paired_discovery_tool():
    from services import direct_capabilities as dc
    active = ["set_parameter", "get_parameters",
              "set_behavior_module", "get_behavior_modules"]
    resolved, _rejected = dc.resolve_capabilities(
        ["parameters_write"], active)
    assert resolved == ["set_parameter", "get_parameters"]
    resolved2, _ = dc.resolve_capabilities(
        ["behavior_modules_write"], active)
    assert resolved2 == ["set_behavior_module", "get_behavior_modules"]


@pytest.mark.asyncio
async def test_behavior_module_initiative_temporary_affects_real_gate(
        params_env):
    from services import initiative_observer
    db = await _db(params_env)
    router = _router(db=db)
    now = params_env.clock["now"]
    assert await initiative_observer.initiative_chat_enabled(CHAT) is True
    out = json.loads(await router.dispatch("set_behavior_module", {
        "module_id": "initiative", "state": "off",
        "expires_at": now + 3600,
    }, _task_ctx()))
    assert out["status"] == "success", out
    assert await initiative_observer.initiative_chat_enabled(CHAT) is False
    params_env.clock["now"] = now + 3600
    assert await initiative_observer.initiative_chat_enabled(CHAT) is True
    await db.close()
