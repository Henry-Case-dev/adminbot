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


async def _live_parameter_directives(db):
    return await md.list_directives(
        db, states=tuple(md.LIVE_STATES), step_action="parameter",
        limit=None)


async def _latest_live_directive(db):
    rows = await _live_parameter_directives(db)
    assert rows, "no live parameter directive"
    return rows[-1]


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
    confirmation = out["confirmation"]
    assert confirmation["target_title"] == "Модуль саммари включён"
    assert confirmation["temporary"] is True
    assert confirmation["end_label"].startswith("до ")
    assert "вторник" in confirmation["end_label"].lower() or \
        any(day in confirmation["end_label"].lower() for day in (
            "понедельник", "вторник", "среда", "четверг", "пятница",
            "суббота", "воскресенье"))
    assert confirmation["restore_label"]
    assert "604800" not in str(out)
    assert "flags.summary_enabled" not in str(out)
    directive = await _latest_live_directive(db)
    directive_id = directive.directive_id
    assert directive_id.startswith("md1_")
    # Base admin override was not rewritten: only the overlay holder exists.
    root = params_env.pg.root(CHAT)
    assert root["overrides"].get("flags.summary_enabled") is True
    holder = po.holder_by_id(root, directive_id)
    assert holder is not None and holder["key"] == "flags.summary_enabled"
    assert holder["value"] is False and holder["expires_at"] == now + 7 * 86400
    # Active obligation is visible/cancellable through existing reads.
    assert directive.state == md.STATE_ACTIVE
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
    directive = await _latest_live_directive(db)
    assert directive.expires_at == now + 3 * 86400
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
    future_directive = await _latest_live_directive(db)
    final = await md.get_directive(db, future_directive.directive_id)
    assert final.next_due_at == start
    # At the agreed start the existing scheduler applies it.
    params_env.clock["now"] = start
    runner = _runner(db, "tick-start")
    await runner.run_due(now=start)
    assert await initiative_observer.initiative_chat_enabled(CHAT) is False
    params_env.clock["now"] = end
    assert await initiative_observer.initiative_chat_enabled(CHAT) is True
    await runner.run_due(now=end)
    expired = await md.get_directive(db, future_directive.directive_id)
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
    assert parsed["confirmation"]["target_title"] == "Ностальгия"
    assert parsed["confirmation"]["temporary"] is True
    assert "снова включится" in parsed["confirmation"]["restore_label"]
    assert "module_id" not in parsed and "key" not in parsed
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
    assert out2["temporary"] is True
    assert out2["confirmation"]["target_title"] == "Модуль саммари включён"
    assert "flag" not in str(out2)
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
    out_directive = await _latest_live_directive(db)
    assert params_env.cache.values["flags.summary_enabled"] is True
    # Administrator explicitly sets the base chat override during the task.
    await _admin_set_base(params_env, "flags.summary_enabled", False)
    # The admin value takes effect immediately and the temporary holder is
    # superseded (not left shadowing the admin decision).
    assert params_env.pg.root(CHAT)["overrides"]["flags.summary_enabled"] is False
    assert po.holder_by_id(
        params_env.pg.root(CHAT), out_directive.directive_id) is None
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
    first_id = (await _latest_live_directive(db)).directive_id
    params_env.clock["now"] = now + 10
    second = await _set_params(router, {
        "key": "flags.summary_enabled", "value": True, "scope": "chat",
        "expires_at": now + 2000,
    }, _task_ctx())
    assert second["status"] == "success", second
    second_id = (await _latest_live_directive(db)).directive_id
    # Newer obligation wins while both are active.
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    # Cancel the newer one -> the older still-live obligation applies again.
    cancelled = await md.cancel_directive(
        db, second_id, actor_source="direct_chat",
        reason="user_cancelled", now=now + 20)
    assert cancelled.ok and cancelled.directive.state == md.STATE_CANCELLED
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    # Cancel the remaining one -> base/global value is restored.
    cancelled2 = await md.cancel_directive(
        db, first_id, actor_source="direct_chat",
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
    first_doc = await _latest_live_directive(db)
    first_id = first_doc.directive_id
    params_env.clock["now"] = now + 500
    extended = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 5000,
        "obligation_id": first_doc.obligation_id or first_id,
    }, _task_ctx())
    assert extended["status"] == "success", extended
    assert extended["confirmation"]["duration_label"] == "1 час 23 минуты"
    extended_doc = await _latest_live_directive(db)
    assert extended_doc.directive_id == first_id
    assert extended_doc.expires_at == now + 500 + 5000
    holder = po.holder_by_id(params_env.pg.root(CHAT), first_id)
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
    active_id = (await _latest_live_directive(db)).directive_id
    # Revoke the parameter write capability for this chat.
    await _set_scope_policy(params_env, {
        "params_write": {"flags.summary_enabled": "deny"}})
    runner = _runner(db, "reconcile-scope")
    await runner.run_due(now=now + 1)
    final = await md.get_directive(db, active_id)
    assert final.state in md.TERMINAL_STATES
    assert po.holder_by_id(
        params_env.pg.root(CHAT), active_id) is None
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    # A already-scheduled future obligation also must not apply after revoke.
    await _set_scope_policy(params_env, {})
    scheduled = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "starts_at": now + 200, "expires_at": now + 500,
    }, _task_ctx())
    assert scheduled["status"] == "success" and scheduled["scheduled"] is True
    scheduled_id = (await _latest_live_directive(db)).directive_id
    await _set_scope_policy(params_env, {
        "params_write": {"flags.summary_enabled": "deny"}})
    await runner.run_due(now=now + 200)
    scheduled_final = await md.get_directive(db, scheduled_id)
    assert scheduled_final.state in md.TERMINAL_STATES
    assert po.holder_by_id(
        params_env.pg.root(CHAT), scheduled_id) is None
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
    forged_id = (await _latest_live_directive(db)).directive_id
    assert po.holder_by_id(
        params_env.pg.root(CHAT), forged_id) is not None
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
    out_id = (await _latest_live_directive(db)).directive_id
    assert await fg.gates_enabled(CHAT, "nostalgia") is False
    # Admin flips the chat gate on while the temporary task is active.
    await fg.set_feature_gate(CHAT, "nostalgia", True, changed_by=ADMIN,
                              pg=params_env.pg)
    assert await fg.gates_enabled(CHAT, "nostalgia") is True
    root = params_env.pg.root(CHAT)
    assert root["gates"]["nostalgia"] is True
    assert po.holder_by_id(root, out_id) is None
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
    assert (await _latest_live_directive(db)).expires_at == now + 3600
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
    out_id = (await _latest_live_directive(db)).directive_id
    assert await summary_scheduler.summary_effective_enabled(CHAT) == (False, "chat")
    # A later permanent change supersedes the temporary holder and remains.
    perm = await _set_params(router, {
        "key": "flags.summary_enabled", "value": True, "scope": "chat",
    }, _direct_ctx())
    assert perm["status"] == "success"
    assert po.holder_by_id(params_env.pg.root(CHAT), out_id) is None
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
    # Write capability alone also announces its paired read-only discovery
    # tool in the free loop, so the model can resolve the canonical key.
    task_only = SimpleNamespace(
        kind="composite", goal="изменить настройку", text="", parts=(),
        capabilities=("parameters_write",))
    steps_only = await free_tasks.build_steps(
        task_only, plan, chat_id=CHAT, goal="изменить настройку")
    assert "set_parameter" in steps_only[0]["tools"]
    assert "get_parameters" in steps_only[0]["tools"]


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
    out_id = (await _latest_live_directive(db)).directive_id
    entries, note = await obligations_admin.list_obligations(
        db, chat_id=CHAT, owner_user_id=BUYER, now=now + 1)
    assert note == ""
    ids = {e.directive_id for e in entries}
    assert out_id in ids
    entry = next(e for e in entries if e.directive_id == out_id)
    assert entry.live is True and entry.end_ts == now + 1000
    assert entry.source_text == "выполни поручение"
    # Canonical cancel path on the existing admin/obligation surface clears
    # the temporary holder.
    result = await obligations_admin.cancel_obligation(
        db, directive_id=out_id, actor_user_id=BUYER,
        actor_source="direct_chat", owner_user_id=BUYER, chat_id=CHAT,
        now=now + 2)
    assert result.ok, result.reason
    assert po.holder_by_id(params_env.pg.root(CHAT), out_id) is None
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
    out_id = (await _latest_live_directive(db)).directive_id
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    paused = await md.pause_directive(
        db, out_id, actor_source="user", reason="user_paused",
        now=now + 5)
    assert paused.ok
    assert po.holder_by_id(params_env.pg.root(CHAT), out_id) is None
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    params_env.clock["now"] = now + 10
    resumed = await md.resume_directive(
        db, out_id, actor_source="user", reason="user_resumed",
        now=now + 10)
    assert resumed.ok
    runner = _runner(db, "resume-tick")
    await runner.run_due(now=now + 10)
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    assert po.holder_by_id(params_env.pg.root(CHAT), out_id) is not None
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


# ── reviewer follow-up: condition completion, same-value admin, labels ──────

SLAVIK_UID = 55001


def _event(*, user_id=BUYER, message_id=1, text="сообщение", chat_id=CHAT):
    return {
        "event_key": f"msg:{chat_id}:{message_id}:message",
        "kind": "message",
        "kinds": ["message"],
        "chat_id": chat_id,
        "user_id": user_id,
        "message_id": message_id,
        "has_media": False,
        "media_kind": "",
        "reply_to_bot": False,
        "text": text,
    }


class _ConditionLLM:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    async def generate_background(self, messages, *, purpose, **kwargs):
        self.calls.append({"messages": messages, "purpose": purpose,
                           "kwargs": kwargs})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.mark.asyncio
async def test_condition_temporary_parameter_restores_on_matching_event(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "condition.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "ends_when": {"event": "message", "user_id": SLAVIK_UID},
    }, _task_ctx())
    assert out["status"] == "success", out
    assert out["temporary"] is True
    assert out["confirmation"]["condition_label"] == \
        "до первого сообщения"
    assert out["confirmation"]["end_label"] == "до выполнения условия"
    assert "flags.summary_enabled" not in str(out)
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    directive = await _latest_live_directive(db)
    assert directive.state == md.STATE_ACTIVE
    assert directive.expires_at is None
    assert directive.next_due_at is None
    assert directive.trigger["condition"]["user_id"] == SLAVIK_UID
    holder = po.holder_by_id(params_env.pg.root(CHAT), directive.directive_id)
    assert holder is not None
    assert holder["expires_at"] is None
    assert holder["condition"]["user_id"] == SLAVIK_UID

    other = await md.notify_event(
        db, _event(user_id=BUYER, message_id=10), now=now + 1)
    assert directive.directive_id not in other.completed
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")

    matched = await md.notify_event(
        db, _event(user_id=SLAVIK_UID, message_id=11), now=now + 2)
    assert matched.completed == (directive.directive_id,)
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED
    assert final.reason == "condition_met"
    assert po.holder_by_id(
        params_env.pg.root(CHAT), directive.directive_id) is None
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (True, "global")
    # A duplicate/concurrent event after completion changes nothing.
    again = await md.notify_event(
        db, _event(user_id=SLAVIK_UID, message_id=12), now=now + 3)
    assert again.completed == ()
    await db.close()


@pytest.mark.asyncio
async def test_condition_participant_me_semantic_and_false_match(params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "condition_me_sem.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "ends_when": {"participant": "me", "semantic": "сообщение про дождь"},
    }, _task_ctx())
    assert out["status"] == "success", out
    directive = await _latest_live_directive(db)
    assert directive.trigger["condition"]["user_id"] == BUYER
    assert directive.trigger["condition"]["semantic"] == "сообщение про дождь"
    assert "вашего первого" in out["confirmation"]["condition_label"]
    llm = _ConditionLLM(['{"match": false}', '{"match": true}'])
    first = await md.notify_event(
        db, _event(user_id=BUYER, message_id=20, text="поставь чайник"),
        now=now + 1, semantic_llm=llm)
    assert first.completed == ()
    assert len(llm.calls) == 1
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    second = await md.notify_event(
        db, _event(user_id=BUYER, message_id=21, text="льёт дождь"),
        now=now + 2, semantic_llm=llm)
    assert second.completed == (directive.directive_id,)
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (True, "global")
    await db.close()


@pytest.mark.asyncio
async def test_condition_cancel_restart_scope_revocation_and_admin_conflict(
        params_env, monkeypatch):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db_path = params_env.tmp_path / "condition_life.db"
    db = DatabaseService(str(db_path))
    await db.initialize()
    router = _router(db=db)
    now = params_env.clock["now"]

    # Cancel completes the obligation and restores immediately.
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "ends_when": {"user_id": SLAVIK_UID},
    }, _task_ctx())
    assert out["status"] == "success", out
    out_id = (await _latest_live_directive(db)).directive_id
    cancelled = await md.cancel_directive(
        db, out_id, actor_source="user",
        reason="user_cancelled", now=now + 1)
    assert cancelled.ok and cancelled.directive.state == md.STATE_CANCELLED
    assert po.holder_by_id(
        params_env.pg.root(CHAT), out_id) is None
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (True, "global")

    # Durable condition obligation survives a process/DB restart.
    restarted_out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "ends_when": {"user_id": SLAVIK_UID},
    }, _task_ctx())
    assert restarted_out["status"] == "success", restarted_out
    restarted_id = (await _latest_live_directive(db)).directive_id
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    await db.close()
    db2 = DatabaseService(str(db_path))
    await db2.initialize()
    router2 = _router(db=db2)
    completed = await md.notify_event(
        db2, _event(user_id=SLAVIK_UID, message_id=31), now=now + 5)
    assert restarted_id in completed.completed
    assert po.holder_by_id(
        params_env.pg.root(CHAT), restarted_id) is None
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (True, "global")

    # Scope revocation cancels an active condition obligation and clears it.
    revoked_out = await _set_params(router2, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "ends_when": {"user_id": SLAVIK_UID},
    }, _task_ctx())
    assert revoked_out["status"] == "success", revoked_out
    revoked_id = (await _latest_live_directive(db2)).directive_id
    await _set_scope_policy(params_env, {
        "params_write": {"flags.summary_enabled": "deny"}})
    runner = _runner(db2, "condition-revoke")
    await runner.run_due(now=now + 10)
    revoked_final = await md.get_directive(db2, revoked_id)
    assert revoked_final.state in md.TERMINAL_STATES
    assert po.holder_by_id(
        params_env.pg.root(CHAT), revoked_id) is None
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (True, "global")
    await _set_scope_policy(params_env, {})

    # Admin re-asserting the same base value (true) supersedes the holder.
    admin_case = await _set_params(router2, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "ends_when": {"user_id": SLAVIK_UID},
    }, _task_ctx())
    assert admin_case["status"] == "success", admin_case
    admin_case_id = (await _latest_live_directive(db2)).directive_id
    # Base override is absent; admin writes true permanently (same effective
    # value as before the task). Even if base already true, explicit write
    # must clear the active false holder.
    root2 = params_env.pg.root(CHAT)
    root2["overrides"]["flags.summary_enabled"] = True
    params_env.pg.update_profile(CHAT, root2)
    admin = await _set_params(router2, {
        "key": "flags.summary_enabled", "value": True, "scope": "chat",
    }, _direct_ctx())
    assert admin["status"] == "success", admin
    assert po.holder_by_id(
        params_env.pg.root(CHAT), admin_case_id) is None
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (True, "chat")
    late = await md.notify_event(
        db2, _event(user_id=SLAVIK_UID, message_id=32), now=now + 20)
    assert admin_case_id in late.completed
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (True, "chat")
    await db2.close()


@pytest.mark.asyncio
async def test_condition_with_future_start_and_invalid_condition_negatives(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "condition_sched.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    invalid = [
        ({"key": "flags.summary_enabled", "value": False, "scope": "chat",
          "ends_when": {}}, "invalid_condition"),
        ({"key": "flags.summary_enabled", "value": False, "scope": "chat",
          "ends_when": {"semantic": "   "}}, "invalid_condition"),
        ({"key": "flags.summary_enabled", "value": False, "scope": "chat",
          "ends_when": {"user_id": "abc"}}, "invalid_condition"),
        ({"key": "flags.summary_enabled", "value": False, "scope": "chat",
          "ends_when": {"nonsense": True}}, "invalid_condition"),
        ({"key": "flags.summary_enabled", "value": False,
          "scope": "global", "ends_when": {"user_id": SLAVIK_UID}},
         "temporary_scope_unsupported"),
    ]
    for args, reason in invalid:
        out = await _set_params(router, args, _task_ctx())
        assert out["status"] in ("error", "denied"), (args, out)
        assert out["reason"] == reason, (args, out)
    assert await md.list_directives(db, limit=None) == []

    start = now + 100
    scheduled = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "starts_at": start,
        "ends_when": {"user_id": SLAVIK_UID},
    }, _task_ctx())
    assert scheduled["status"] == "success" and scheduled["scheduled"]
    scheduled_id = (await _latest_live_directive(db)).directive_id
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (True, "global")
    # Early event before the agreed start does not complete/apply anything.
    early = await md.notify_event(
        db, _event(user_id=SLAVIK_UID, message_id=40), now=now + 10)
    assert early.completed == ()
    params_env.clock["now"] = start
    runner = _runner(db, "condition-start")
    await runner.run_due(now=start)
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    final = await md.get_directive(db, scheduled_id)
    assert final.state == md.STATE_ACTIVE and final.next_due_at is None
    done = await md.notify_event(
        db, _event(user_id=SLAVIK_UID, message_id=41), now=start + 1)
    assert done.completed == (scheduled_id,)
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (True, "global")
    await db.close()


@pytest.mark.asyncio
async def test_admin_same_value_gate_write_supersedes_gate_holder(params_env):
    from services import feature_gates as fg
    params_env.cache.values["memory.nostalgia_enabled"] = True
    db = await _db(params_env, "same_gate.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    await fg.set_feature_gate(CHAT, "nostalgia", True, changed_by=ADMIN,
                              pg=params_env.pg)
    out = json.loads(await router.dispatch("set_behavior_module", {
        "module_id": "nostalgia", "state": "off",
        "expires_at": now + 1000,
    }, _task_ctx()))
    assert out["status"] == "success", out
    out_id = (await _latest_live_directive(db)).directive_id
    assert await fg.gates_enabled(CHAT, "nostalgia") is False
    # Re-assert the same base gate value (true) via the canonical writer.
    admin = json.loads(await router.dispatch("set_behavior_module", {
        "module_id": "nostalgia", "state": "on",
    }, _direct_ctx()))
    assert admin["status"] == "success", admin
    assert po.holder_by_id(
        params_env.pg.root(CHAT), out_id) is None
    assert await fg.gates_enabled(CHAT, "nostalgia") is True
    params_env.clock["now"] = now + 1000
    assert await fg.gates_enabled(CHAT, "nostalgia") is True
    await db.close()


@pytest.mark.asyncio
async def test_supports_temporary_change_honors_forbidden_and_task_scope(
        params_env):
    db = await _db(params_env, "supports_temp.db")
    router = _router(db=db)
    read = json.loads(await router.dispatch(
        "get_parameters", {"keys": ["shop.auction.enabled"]}, _direct_ctx()))
    entry = read["params"][0]
    assert entry["supports_temporary_change"] is False
    # The same key cannot be written temporarily through the tool.
    now = params_env.clock["now"]
    denied = await _set_params(router, {
        "key": "shop.auction.enabled", "value": False, "scope": "chat",
        "duration_seconds": 60,
    }, _task_ctx())
    assert denied["status"] == "denied"
    assert denied["reason"] == "forbidden_key"
    await db.close()


@pytest.mark.asyncio
async def test_ordinary_member_task_path_allowed_direct_strict_acl_denied(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "member_path.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    # Direct non-task call keeps the strict canonical ACL.
    denied_perm = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
    }, _direct_ctx(user_id=BUYER))
    assert denied_perm["status"] == "denied"
    assert denied_perm["reason"] == "permission_denied"
    denied_temp = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 60,
    }, _direct_ctx(user_id=BUYER))
    assert denied_temp["status"] == "denied"
    assert denied_temp["reason"] == "permission_denied"
    # Inside a durable free task the same noncritical chat parameter is
    # allowed by the delegated task scope (ordinary buyer journey).
    permanent = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
    }, _task_ctx(user_id=BUYER))
    assert permanent["status"] == "success", permanent
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    temporary = await _set_params(router, {
        "key": "flags.summary_enabled", "value": True, "scope": "chat",
        "duration_seconds": 60,
    }, _task_ctx(user_id=BUYER))
    assert temporary["status"] == "success", temporary
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (True, "chat")
    temporary_id = (await _latest_live_directive(db)).directive_id
    assert po.holder_by_id(
        params_env.pg.root(CHAT), temporary_id) is not None
    await db.close()


@pytest.mark.asyncio
async def test_obligation_admin_and_current_state_human_labels(params_env):
    from services import current_state, obligations_admin
    db = await _db(params_env, "labels.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "ends_when": {"user_id": SLAVIK_UID},
    }, _task_ctx())
    assert out["status"] == "success", out
    out_id = (await _latest_live_directive(db)).directive_id
    entries, note = await obligations_admin.list_obligations(
        db, chat_id=CHAT, owner_user_id=BUYER, now=now + 1)
    assert note == ""
    entry = next(e for e in entries
                 if e.directive_id == out_id)
    assert "parameter_override" not in entry.target_label
    assert "настройка" in entry.target_label
    assert "Модуль саммари" in entry.target_label
    assert entry.recurrence_label == "по условию"
    assert entry.end_label == "до выполнения условия"
    assert entry.indefinite is False
    active, src = await current_state.read_active_obligations(
        db, chat_id=CHAT, now=now + 1)
    assert src == current_state.SOURCE_OK
    item = next(o for o in active if o.directive_id == out_id)
    assert "parameter_override" not in item.target_label
    assert item.end["end_label"] == "до выполнения условия"
    block = current_state.render_block(await current_state.read_summary(
        db, chat_id=CHAT, now=now + 1))
    assert "до выполнения условия" in block
    assert "настройка" in block
    assert "parameter_override" not in block
    # Chat-local timezone is propagated to obligation timestamps and context.
    from services import chat_clock
    timed = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 3600,
    }, _task_ctx())
    assert timed["status"] == "success", timed
    tz = (await chat_clock.resolve_chat_timezone(CHAT))[0]
    active_tz, src_tz = await current_state.read_active_obligations(
        db, chat_id=CHAT, now=now + 1, tz_name=tz)
    assert src_tz == current_state.SOURCE_OK
    timed_item = next(
        o for o in active_tz
        if o.directive_id != out_id and o.end.get("expires_at") is not None)
    expected_local = datetime.fromtimestamp(
        timed_item.end["expires_at"], tz=timezone.utc).astimezone(
        __import__("zoneinfo").ZoneInfo(tz or "UTC")).strftime("%H:%M")
    assert expected_local in timed_item.end["end_label"], timed_item.end
    block_tz = current_state.render_block(await current_state.read_summary(
        db, chat_id=CHAT, now=now + 1, tz_name=tz))
    assert expected_local in block_tz, block_tz
    await db.close()


@pytest.mark.asyncio
async def test_slavik_catchall_phrase_toggle_only_affects_fallback(
        params_env, make_message, monkeypatch):
    from unittest.mock import AsyncMock
    from handlers import slavik as slavik_handler
    from services import summary_scheduler
    db = await _db(params_env, "slavik_toggle.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    params_env.cache.values["flags.slavik_enabled"] = True
    out = await _set_params(router, {
        "key": "flags.slavik_catchall_enabled", "value": False,
        "scope": "chat", "duration_seconds": 3600,
    }, _task_ctx())
    assert out["status"] == "success", out
    # Whole-persona switches stay untouched: only the phrase toggle changed.
    assert await chat_params.get_chat_param(
        CHAT, "flags.slavik_enabled", True) is True
    # Ensure the fallback branch is actually reached in the handler while its
    # other branches (mimic/photo) are absent.
    class _Hot:
        @staticmethod
        def get(key, default=None):
            return default
    class _Settings:
        SLAVIK_CATCHALL_ENABLED = True
        SLAVIK_MIMIC_MIN_WORDS = 999
        SLAVIK_MIMIC_COOLDOWN = 0
        MIMIC_FORWARDS_ENABLED = False
        DEAD_PAGE_SOURCE_CHANNEL_USERNAME = ""
        DEAD_PAGE_SOURCE_CHANNEL_ID = 0
        SLAVIC_PHOTO_INTERVAL = 0
        SLAVIC_PHOTO_PATH = ""
        SLAVIK_USER_ID = 479167456
    monkeypatch.setattr(slavik_handler, "hot", _Hot)
    monkeypatch.setattr(slavik_handler, "settings", _Settings)
    monkeypatch.setattr(slavik_handler, "_db", None)
    msg = make_message(479167456, text="обычное сообщение", chat_id=CHAT,
                       message_id=7001)
    result = await slavik_handler.slavik_catchall_handler(msg)
    assert result is None
    msg.reply.assert_not_called()
    params_env.clock["now"] = now + 3600
    msg2 = make_message(479167456, text="обычное сообщение", chat_id=CHAT,
                        message_id=7002)
    await slavik_handler.slavik_catchall_handler(msg2)
    msg2.reply.assert_called_once_with("пошёл нахуй")
    await db.close()


@pytest.mark.asyncio
async def test_free_task_loop_temporary_parameter_allowed_for_buyer(
        params_env):
    from services import free_tasks
    from services import summary_scheduler
    from services.llm_client import LLMChatResult, LLMToolCall
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "free_loop_param.db")
    bot = _FakeBot()
    router = _router(db=db, bot=bot)
    now = params_env.clock["now"]

    class _LoopLLM:
        def __init__(self):
            self.round = 0

        async def generate_chat(self, messages, **kwargs):
            if self.round == 0:
                self.round = 1
                return LLMChatResult(
                    content=None, tool_calls=[LLMToolCall(
                        id="call-param", name="set_parameter",
                        arguments=json.dumps({
                            "key": "flags.summary_enabled", "value": False,
                            "scope": "chat",
                            "duration_seconds": 3600}))],
                    finish_reason="tool_calls")
            return LLMChatResult(content="готово", tool_calls=None,
                                 finish_reason="stop")

        async def generate(self, messages, **kwargs):
            return "готово"

    sent = []

    async def sender(chat_id, text, reply_to=None):
        sent.append((chat_id, text, reply_to))
        return 1

    executor = md.build_tool_executor(
        router, bot, sender=sender, db=db, llm=_LoopLLM())
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (
                         "get_parameters", "set_parameter"),
                     clock=lambda: now)
    try:
        created = await md.create_free_directive(
            db, owner_user_id=BUYER, chat_id=CHAT,
            steps=[{"action": "loop", "goal": "выключи саммари на час",
                    "tools": ["get_parameters", "set_parameter"]}],
            trigger={"kind": "at", "at": now},
            source_text="Бот, выключи саммари на час",
            now=now)
        assert created.ok, created.reason_code
        runner = md.DirectiveRunner(
            db, executor=executor, worker_id="free-loop-param",
            clock=lambda: now)
        ran = await runner.run_due(now=now)
        assert ran and ran[0].ok, ran
        params = await md.list_directives(
            db, states=tuple(md.LIVE_STATES), step_action="parameter",
            limit=None)
        assert len(params) == 1
        assert params[0].owner_user_id == BUYER
        assert po.holder_by_id(
            params_env.pg.root(CHAT), params[0].directive_id) is not None
        assert await summary_scheduler.summary_effective_enabled(CHAT) \
            == (False, "chat")
        # The inner durable temporary change still restores on expiry.
        params_env.clock["now"] = now + 3600
        await runner.run_due(now=now + 3600)
        assert await summary_scheduler.summary_effective_enabled(CHAT) \
            == (True, "global")
    finally:
        free_tasks.reset()
        await db.close()


@pytest.mark.asyncio
async def test_confirmation_has_human_labels_dates_and_no_internal_ids(
        params_env):
    from services import chat_clock
    db = await _db(params_env, "human_confirmation.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    raw = await router.dispatch("set_parameter", {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 2 * 86400,
    }, _task_ctx())
    out = json.loads(raw)
    assert out["status"] == "success", out
    # Raw internal identifiers/timestamps are not in the model-visible result.
    for forbidden in ("key", "directive_id", "obligation_id", "expires_at",
                      "starts_at", "condition", "scope", "domain"):
        assert forbidden not in out, (forbidden, out)
    assert "flags.summary_enabled" not in raw
    conf = out["confirmation"]
    assert conf["target_title"] == "Модуль саммари включён"
    assert conf["target_label"] == "настройка «Модуль саммари включён»"
    assert conf["scope_label"] == "в этом чате"
    assert conf["recurrence_label"] == "однократно"
    assert conf["duration_label"] == "2 дня"
    assert conf["restore_label"].startswith("после окончания срока")
    assert "снова включится" in conf["restore_label"]
    directive = await _latest_live_directive(db)
    expected_end = await chat_clock.local_timestamp_label(
        CHAT, directive.expires_at)
    assert conf["ends_at_label"] == expected_end
    assert conf["end_label"] == "до " + expected_end
    assert expected_end in conf["human_message"]
    assert "604800" not in raw and "172800" not in raw
    # Permanent confirmation is human too and has no temporary obligation.
    perm_raw = await router.dispatch("set_parameter", {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
    }, _direct_ctx())
    perm = json.loads(perm_raw)
    assert perm["status"] == "success", perm
    assert "temporary" not in perm
    assert perm["confirmation"]["target_title"] == "Модуль саммари включён"
    assert perm["confirmation"]["temporary"] is False
    assert "flags.summary_enabled" not in perm_raw
    assert "выключена в этом чате" in perm["confirmation"]["human_message"]
    await db.close()


@pytest.mark.asyncio
async def test_structured_local_end_resolves_weekday_without_model_math(
        params_env):
    from services import chat_clock
    db = await _db(params_env, "local_end.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "ends_at_local": {"weekday": "monday", "boundary": "end_of_day"},
    }, _task_ctx())
    assert out["status"] == "success", out
    directive = await _latest_live_directive(db)
    spec = po.normalize_local_end_spec({
        "weekday": "monday", "boundary": "end_of_day"})
    expected = await chat_clock.resolve_local_end_timestamp(
        CHAT, spec, now=now)
    assert directive.expires_at == expected
    local_label = await chat_clock.local_timestamp_label(CHAT, expected)
    assert "понедельник" in local_label
    assert out["confirmation"]["ends_at_label"] == local_label
    assert out["confirmation"]["recurrence_label"] == "однократно"
    assert "понедельник" in out["confirmation"]["human_message"]
    # Model-supplied conflicting raw expiry is refused, not silently preferred.
    conflict = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "expires_at": now + 3600,
        "ends_at_local": {"weekday": "monday"},
    }, _task_ctx())
    assert conflict["status"] == "error"
    assert conflict["reason"] == "conflicting_expiry"
    for bad in (
            {"weekday": "funday"},
            {"weekday": "monday", "date": "2026-12-21"},
            {"weekday": "monday", "boundary": "end_of_day", "hour": 12},
            {"boundary": "end_of_day"},
            {"day_offset": True},
            {}):
        rejected = await _set_params(router, {
            "key": "flags.summary_enabled", "value": False, "scope": "chat",
            "ends_at_local": bad,
        }, _task_ctx())
        assert rejected["status"] == "error", (bad, rejected)
        assert rejected["reason"] == "invalid_schedule", (bad, rejected)
    await db.close()


@pytest.mark.asyncio
async def test_directive_actions_api_exposes_human_obligation_labels(
        params_env):
    from web.api.shop import _directive_actions
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "directive_actions_labels.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    timed = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 3600,
    }, _task_ctx())
    assert timed["status"] == "success", timed
    timed_doc = await _latest_live_directive(db)
    params_env.clock["now"] = now + 10
    condition = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "ends_when": {"user_id": SLAVIK_UID},
    }, _task_ctx())
    assert condition["status"] == "success", condition
    cond_doc = (await _live_parameter_directives(db))[-1]
    rows, note = await _directive_actions(CHAT, db)
    assert note == ""
    by_id = {row["id"]: row for row in rows}
    timed_row = by_id[timed_doc.directive_id]
    cond_row = by_id[cond_doc.directive_id]
    assert timed_row["title"] == "Изменение настройки"
    assert timed_row["target_label"] == "настройка «Модуль саммари включён»"
    assert timed_row["human_target_label"] == timed_row["target_label"]
    assert timed_row["recurrence_label"] == "однократно"
    expected_date = datetime.fromtimestamp(
        timed_doc.expires_at, tz=timezone.utc).strftime("%d.%m.%Y")
    assert timed_row["end_label"].startswith(expected_date)
    assert "parameter_override" not in timed_row["target_label"]
    assert "parameter_override" not in timed_row["human_target_label"]
    assert cond_row["target_label"] == "настройка «Модуль саммари включён»"
    assert cond_row["recurrence_label"] == "по условию"
    assert cond_row["end_label"] == "до выполнения условия"
    assert "parameter_override" not in cond_row["target_label"]
    await db.close()


@pytest.mark.asyncio
async def test_cancel_parameter_obligation_reply_names_setting_and_restore(
        params_env):
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "cancel_param_reply.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    out = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 3600,
    }, _task_ctx())
    assert out["status"] == "success", out
    target_id = (await _latest_live_directive(db)).directive_id

    class _Msg:
        message_id = 1
        text = "отмени"
        caption = None
        from_user = SimpleNamespace(id=BUYER)

        def __init__(self):
            self.answers = []

        async def answer(self, text):
            self.answers.append(str(text))

    async def _sender(chat_id, text, reply_to=None):
        return 1

    executor = md.build_tool_executor(router, _FakeBot(), sender=_sender,
                                      db=db)
    free_tasks.setup(db, executor=executor, sender=_sender,
                     active_tools=lambda chat_id: (), clock=lambda: now)
    try:
        plan = SimpleNamespace(
            action="reply", request_kind="ordinary", source="llm",
            free_task=None, cancel_target=SimpleNamespace(
                kind="free_task", order_id="", obligation_id=target_id),
            wants_free_task_cancel=lambda: True)
        msg = _Msg()
        result = await free_tasks.submit_plan(
            plan, msg, chat_id=CHAT, now=now + 1)
        assert result[free_tasks.REASON] == "cancelled", result
        assert result[free_tasks.SUPPRESS_WRITER] is True
        reply = " ".join(msg.answers)
        assert "настройка «Модуль саммари включён»" in reply
        assert "снова включена" in reply
        assert free_tasks.CANCEL_DONE_TEXT not in msg.answers
        assert "flags.summary_enabled" not in reply
        assert po.holder_by_id(
            params_env.pg.root(CHAT), target_id) is None
    finally:
        free_tasks.reset()
        await db.close()

def test_permsoc_frontend_uses_catalog_owner_and_accessible_empty_search():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    js = (root / "web" / "app.js").read_text(encoding="utf-8")
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    routes = (root / "web" / "api" / "routes.py").read_text(
        encoding="utf-8")
    spec = pc.get_by_pg_key("flags.slavik_catchall_enabled")
    assert spec is not None and spec.permsoc_owner == "slavik"
    assert '"permsoc_owner"' in routes
    assert "permsoc_owner" in js
    assert "isPermsocCatalogItem" in js
    assert "Прочие настройки PERMsoc" in js
    assert 'role="status"' in html
    assert "data-empty-search" in html
    assert "currentTabGroups.length === 0" in html


async def _live_param_map(db):
    return {d.directive_id: d for d in await _live_parameter_directives(db)}


@pytest.mark.asyncio
async def test_overlap_restore_wording_accounts_remaining_shorter_holder(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "overlap_restore_short.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    first = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 2 * 86400,
    }, _task_ctx())
    assert first["status"] == "success", first
    assert "снова включится" in first["confirmation"]["restore_label"]
    a_doc = next(iter((await _live_param_map(db)).values()))
    params_env.clock["now"] = now + 10
    second = await _set_params(router, {
        "key": "flags.summary_enabled", "value": True, "scope": "chat",
        "duration_seconds": 3600,
    }, _task_ctx())
    assert second["status"] == "success", second
    b_doc = next(
        d for did, d in (await _live_param_map(db)).items()
        if did != a_doc.directive_id)
    conf = second["confirmation"]
    assert "снова включится" not in conf["restore_label"]
    assert "снова выключится" in conf["restore_label"]
    assert "снова включится" not in conf["human_message"]
    assert "снова выключится" in conf["human_message"]
    # Actual canonical state after the shorter change ends: the longer
    # disable holder still governs -> disabled.
    params_env.clock["now"] = int(b_doc.expires_at) + 1
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    # Once the remaining holder expires, base/global true is restored.
    params_env.clock["now"] = int(a_doc.expires_at) + 1
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    await db.close()


@pytest.mark.asyncio
async def test_overlap_same_value_shorter_holder_uses_stay_wording(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "overlap_same_value.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    first = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 2 * 86400,
    }, _task_ctx())
    assert first["status"] == "success", first
    a_doc = next(iter((await _live_param_map(db)).values()))
    params_env.clock["now"] = now + 10
    second = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 3600,
    }, _task_ctx())
    assert second["status"] == "success", second
    b_doc = next(
        d for did, d in (await _live_param_map(db)).items()
        if did != a_doc.directive_id)
    conf = second["confirmation"]
    assert "останется выключена" in conf["restore_label"]
    assert "снова выключится" not in conf["restore_label"]
    assert "снова включится" not in conf["human_message"]
    params_env.clock["now"] = int(b_doc.expires_at) + 1
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    params_env.clock["now"] = int(a_doc.expires_at) + 1
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    await db.close()


@pytest.mark.asyncio
async def test_overlap_new_longer_holder_restores_base_truthfully(params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "overlap_longer_new.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    first = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 3600,
    }, _task_ctx())
    assert first["status"] == "success", first
    params_env.clock["now"] = now + 10
    second = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 2 * 86400,
    }, _task_ctx())
    assert second["status"] == "success", second
    b_doc = next(
        d for did, d in (await _live_param_map(db)).items()
        if int(d.expires_at) == now + 10 + 2 * 86400)
    conf = second["confirmation"]
    assert "снова включится" in conf["restore_label"]
    assert "снова выключится" not in conf["restore_label"]
    params_env.clock["now"] = int(b_doc.expires_at) + 1
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    await db.close()


@pytest.mark.asyncio
async def test_three_holders_and_extension_confirmation_truthful(params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "overlap_three.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    first = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 10 * 86400,
    }, _task_ctx())
    assert first["status"] == "success", first
    a_doc = next(iter((await _live_param_map(db)).values()))
    params_env.clock["now"] = now + 10
    second = await _set_params(router, {
        "key": "flags.summary_enabled", "value": True, "scope": "chat",
        "duration_seconds": 3600,
    }, _task_ctx())
    assert second["status"] == "success", second
    b_doc = next(
        d for did, d in (await _live_param_map(db)).items()
        if did != a_doc.directive_id)
    assert "снова выключится" in second["confirmation"]["restore_label"]
    params_env.clock["now"] = now + 20
    third = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 2 * 86400,
    }, _task_ctx())
    assert third["status"] == "success", third
    c_doc = next(
        d for did, d in (await _live_param_map(db)).items()
        if did not in {a_doc.directive_id, b_doc.directive_id})
    conf3 = third["confirmation"]
    assert "останется выключена" in conf3["restore_label"]
    assert "снова включится" not in conf3["human_message"]
    # Extend B past C expiry (still before A expiry): after extension ends A
    # still governs false, so wording must say "снова выключится", not on.
    params_env.clock["now"] = now + 30
    extended = await _set_params(router, {
        "key": "flags.summary_enabled", "value": True, "scope": "chat",
        "duration_seconds": 4 * 86400,
        "obligation_id": b_doc.obligation_id or b_doc.directive_id,
    }, _task_ctx())
    assert extended["status"] == "success", extended
    assert c_doc.expires_at < a_doc.expires_at
    ext_doc = await md.get_directive(db, b_doc.directive_id)
    assert ext_doc is not None and ext_doc.expires_at > c_doc.expires_at
    conf_ext = extended["confirmation"]
    assert "снова включится" not in conf_ext["restore_label"]
    assert "снова выключится" in conf_ext["restore_label"]
    params_env.clock["now"] = int(ext_doc.expires_at) + 1
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    params_env.clock["now"] = int(a_doc.expires_at) + 1
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    await db.close()


@pytest.mark.asyncio
async def test_overlap_gate_module_confirmation_truthful(params_env):
    from services import feature_gates as fg
    params_env.cache.values["memory.nostalgia_enabled"] = True
    db = await _db(params_env, "overlap_gate.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    first = json.loads(await router.dispatch("set_behavior_module", {
        "module_id": "nostalgia", "state": "off",
        "duration_seconds": 2 * 86400,
    }, _task_ctx()))
    assert first["status"] == "success", first
    assert "снова включится" in first["confirmation"]["restore_label"]
    a_doc = next(iter((await _live_param_map(db)).values()))
    params_env.clock["now"] = now + 10
    second = json.loads(await router.dispatch("set_behavior_module", {
        "module_id": "nostalgia", "state": "on",
        "duration_seconds": 3600,
    }, _task_ctx()))
    assert second["status"] == "success", second
    b_doc = next(
        d for did, d in (await _live_param_map(db)).items()
        if did != a_doc.directive_id)
    conf = second["confirmation"]
    assert "снова включится" not in conf["restore_label"]
    assert "снова выключится" in conf["restore_label"]
    assert "снова включится" not in conf["human_message"]
    assert await fg.gates_enabled(CHAT, "nostalgia") is True
    params_env.clock["now"] = int(b_doc.expires_at) + 1
    assert await fg.gates_enabled(CHAT, "nostalgia") is False
    params_env.clock["now"] = int(a_doc.expires_at) + 1
    assert await fg.gates_enabled(CHAT, "nostalgia") is True
    await db.close()


@pytest.mark.asyncio
async def test_condition_confirmation_with_other_holder_is_neutral(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "overlap_condition.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    timed = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 2 * 86400,
    }, _task_ctx())
    assert timed["status"] == "success", timed
    timed_doc = next(iter((await _live_param_map(db)).values()))
    params_env.clock["now"] = now + 10
    condition = await _set_params(router, {
        "key": "flags.summary_enabled", "value": True, "scope": "chat",
        "ends_when": {"user_id": SLAVIK_UID},
    }, _task_ctx())
    assert condition["status"] == "success", condition
    cond_doc = next(
        d for did, d in (await _live_param_map(db)).items()
        if did != timed_doc.directive_id)
    conf = condition["confirmation"]
    assert "действие этого временного изменения прекратится" \
        in conf["restore_label"]
    assert "снова включится" not in conf["human_message"]
    assert "снова выключится" not in conf["human_message"]
    matched = await md.notify_event(
        db, _event(user_id=SLAVIK_UID, message_id=31), now=now + 20)
    assert matched.completed == (cond_doc.directive_id,)
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    params_env.clock["now"] = int(timed_doc.expires_at) + 1
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is True
    await db.close()


@pytest.mark.asyncio
async def test_admin_change_during_holder_has_no_restore_promise(params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "admin_during_holder.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    temp = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 2 * 86400,
    }, _task_ctx())
    assert temp["status"] == "success", temp
    assert "снова включится" in temp["confirmation"]["restore_label"]
    admin = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
    }, _direct_ctx())
    assert admin["status"] == "success", admin
    conf = admin["confirmation"]
    assert conf["temporary"] is False
    assert conf["restore_label"] == ""
    assert "снова" not in conf["human_message"]
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    params_env.clock["now"] = now + 2 * 86400 + 1
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    assert params_env.pg.root(CHAT)["overrides"][
        "flags.summary_enabled"] is False
    await db.close()


@pytest.mark.asyncio
async def test_overlap_cancel_reply_reports_remaining_holder_state(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "overlap_cancel.db")
    router = _router(db=db)
    now = params_env.clock["now"]
    first = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "duration_seconds": 2 * 86400,
    }, _task_ctx())
    assert first["status"] == "success", first
    a_doc = next(iter((await _live_param_map(db)).values()))
    params_env.clock["now"] = now + 10
    second = await _set_params(router, {
        "key": "flags.summary_enabled", "value": True, "scope": "chat",
        "duration_seconds": 3600,
    }, _task_ctx())
    assert second["status"] == "success", second
    b_doc = next(
        d for did, d in (await _live_param_map(db)).items()
        if did != a_doc.directive_id)
    cancelled = await md.cancel_directive(
        db, b_doc.directive_id, actor_source="direct_chat",
        reason="user_cancelled", now=now + 20)
    assert cancelled.ok and cancelled.directive is not None
    text = await free_tasks._cancel_done_text(
        cancelled.directive, chat_id=CHAT)
    assert "настройка «Модуль саммари включён»" in text
    assert "сейчас выключена" in text
    assert "другое временное изменение" in text
    assert "снова включена" not in text
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    assert enabled is False
    await db.close()


@pytest.mark.asyncio
async def test_free_task_near_future_due_defers_and_cancel_before_and_after(
        params_env):
    """LP-SEMANTIC-E2E DEF-2: a natural free_task with near-future due is
    durably scheduled (not applied immediately), can be cancelled before due,
    and when it runs at due applies the temporary parameter through the real
    task-scope executor; cancellation after execution restores the setting."""
    from services import chat_clock
    from services import direct_l1 as l1
    from services.llm_client import LLMChatResult, LLMToolCall
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "free_due.db")
    bot = _FakeBot()
    router = _router(db=db, bot=bot)
    now = params_env.clock["now"]
    sent = []

    class _LoopLLM:
        def __init__(self):
            self.round = 0

        async def generate_chat(self, messages, **kwargs):
            if self.round == 0:
                self.round = 1
                return LLMChatResult(
                    content=None, tool_calls=[LLMToolCall(
                        id="call-param-due", name="set_parameter",
                        arguments=json.dumps({
                            "key": "flags.summary_enabled", "value": False,
                            "scope": "chat",
                            "duration_seconds": 2 * 86400}))],
                    finish_reason="tool_calls")
            return LLMChatResult(content="готово", tool_calls=None,
                                 finish_reason="stop")

        async def generate(self, messages, **kwargs):
            return "готово"

    async def sender(chat_id, text, reply_to=None):
        sent.append((chat_id, text, reply_to))
        return len(sent)

    executor = md.build_tool_executor(
        router, bot, sender=sender, db=db, llm=_LoopLLM())
    active = ("get_parameters", "set_parameter",
              "get_behavior_modules", "set_behavior_module")
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: active,
                     clock=lambda: params_env.clock["now"])
    try:
        moment = datetime.fromtimestamp(now, tz=timezone.utc)
        snapshot = chat_clock.TimeSnapshot(
            as_of_utc=moment, local_datetime=moment, weekday="среда",
            timezone="UTC", utc_offset="+00:00",
            timezone_source="chat", config_version="")
        due_ts = ((now // 60) + 2) * 60
        due_dt = datetime.fromtimestamp(due_ts, tz=timezone.utc)
        day_offset = (due_dt.date() - moment.date()).days

        def _task():
            return l1.FreeTask(
                needed=True, kind="composite",
                goal="выключить саммари в этом чате на два дня",
                due_day_offset=day_offset, due_hour=due_dt.hour,
                due_minute=due_dt.minute,
                capabilities=("parameters_write",))

        def _plan(task, *, cancel_id=""):
            lp = l1.L1Plan(
                action="reply", source="llm", request_kind="ordinary",
                free_task=task, capabilities_needed=("parameters_write",),
                confidence_bucket="high")
            if cancel_id:
                lp.free_task = None
                lp.service_action = "cancel"
                lp.cancel_target = l1.CancelTarget(
                    kind=l1.CANCEL_TARGET_FREE, obligation_id=cancel_id)
            return lp

        def _msg(message_id):
            async def _answer(text):
                return None
            return SimpleNamespace(
                text="Бот, отключи саммари в этом чате на два дня",
                caption=None, message_id=message_id,
                from_user=SimpleNamespace(id=BUYER),
                chat=SimpleNamespace(id=CHAT), answer=_answer)

        first = await free_tasks.submit_plan(
            _plan(_task()), _msg(775), chat_id=CHAT,
            snapshot=snapshot, now=now)
        assert first[free_tasks.HANDLED] and first[free_tasks.DEFERRED]
        assert await _live_parameter_directives(db) == []
        from services import summary_scheduler
        assert await summary_scheduler.summary_effective_enabled(CHAT) \
            == (True, "global")

        cancelled = await free_tasks.submit_plan(
            _plan(None, cancel_id=first[free_tasks.DIRECTIVE_ID]),
            _msg(776), chat_id=CHAT, snapshot=snapshot, now=now + 10)
        assert cancelled[free_tasks.HANDLED]
        assert (await md.get_directive(
            db, first[free_tasks.DIRECTIVE_ID])).state == md.STATE_CANCELLED
        assert await summary_scheduler.summary_effective_enabled(CHAT) \
            == (True, "global")

        second = await free_tasks.submit_plan(
            _plan(_task()), _msg(777), chat_id=CHAT,
            snapshot=snapshot, now=now)
        assert second[free_tasks.DEFERRED]
        runner = md.DirectiveRunner(
            db, executor=executor, worker_id="free-due-test",
            clock=lambda: params_env.clock["now"])
        ran = await runner.run_due(now=due_ts)
        assert ran and ran[0].ok, ran
        live = await _live_parameter_directives(db)
        assert len(live) == 1
        assert await summary_scheduler.summary_effective_enabled(CHAT) \
            == (False, "chat")

        cancelled_after = await free_tasks.submit_plan(
            _plan(None, cancel_id=live[0].directive_id), _msg(778),
            chat_id=CHAT, snapshot=snapshot, now=due_ts + 1)
        assert cancelled_after[free_tasks.HANDLED]
        assert await summary_scheduler.summary_effective_enabled(CHAT) \
            == (True, "global")
    finally:
        free_tasks.reset()
        await db.close()
