"""EPIC-GRANT-01 §9.1 — admin emergency-stop control path (F3/F6).

The route is real: signed WebApp initData -> existing `requires_global_admin`
dependency -> durable `action_grants` stop/clear. No request field can supply
`admin_verified` or an actor id; a non-admin extra field is ignored.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
import urllib.parse
import types

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from services import action_grants as grants
from services.config_cache import ConfigCache
from services.database import DatabaseService
from services.permissions import Permissions
from web.api import deps as deps_mod
from web.api.action_control import action_control_router

TOKEN = "123456:TEST_ACTION_CONTROL_TOKEN"
ADMIN_ID = 910000111
USER_ID = 910000222


def make_init_data(user_id: int) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHkFg",
        "user": json.dumps({"id": user_id, "first_name": "A"},
                           separators=(",", ":")),
    }
    data_check = "\n".join("%s=%s" % item for item in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + "&hash=" + calc


def _hdr(user_id: int) -> dict:
    return {"X-Telegram-Init-Data": make_init_data(user_id)}


def _cache() -> ConfigCache:
    cache = ConfigCache(pg=None, retry_attempts=1, retry_delay=0)
    cache._roles = {
        "admin": {"permissions": {"wildcard": True}, "is_custom": False,
                  "role_type": "global_admin"},
        "user": {"permissions": {}, "is_custom": False, "role_type": "user"},
    }
    cache._permissions = {
        "admin": Permissions.from_dict({"wildcard": True}),
        "user": Permissions.from_dict({}),
    }
    cache._admins = {ADMIN_ID: "admin", USER_ID: "user"}
    cache._pg_available = False
    cache._initialized = True
    return cache


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "action-control.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


@pytest_asyncio.fixture()
async def client(monkeypatch, db):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TOKEN))
    grants.set_control_db(db)
    app = FastAPI()
    app.state.cache = _cache()
    app.include_router(action_control_router, prefix="/api")
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport,
                                     base_url="http://test") as http:
            yield http
    finally:
        grants.reset_control_db()


@pytest.mark.asyncio
async def test_stop_requires_global_admin_and_ignores_body_admin_flag(
        client, db):
    response = await client.post(
        "/api/action-control/stop",
        headers=_hdr(USER_ID),
        json={"scope": "global", "confirm": True, "admin_verified": True})
    assert response.status_code == 403
    assert not await grants.is_stopped(db)


def test_create_app_registers_the_control_path():
    """The endpoint is reachable from the real application, not test-only."""
    from web.app import create_app

    app = create_app(_cache())
    paths = set(app.openapi().get("paths", {}))
    assert "/api/action-control/stop" in paths
    assert "/api/action-control/clear" in paths


@pytest.mark.asyncio
async def test_stop_requires_explicit_confirmation(client, db):
    response = await client.post(
        "/api/action-control/stop", headers=_hdr(ADMIN_ID),
        json={"scope": "global", "confirm": False})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "confirmation_required"
    assert not await grants.is_stopped(db)


@pytest.mark.asyncio
async def test_clear_requires_expected_generation(client, db):
    response = await client.post(
        "/api/action-control/clear", headers=_hdr(ADMIN_ID),
        json={"scope": "global", "confirm": True})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "expected_generation_required"


@pytest.mark.asyncio
async def test_clear_is_admin_only(client, db):
    response = await client.post(
        "/api/action-control/clear", headers=_hdr(USER_ID),
        json={"scope": "global", "confirm": True, "expected_generation": 0})
    assert response.status_code == 403
    assert not await grants.is_stopped(db)


@pytest.mark.asyncio
async def test_stop_with_stale_generation_is_rejected(client, db):
    response = await client.post(
        "/api/action-control/stop", headers=_hdr(ADMIN_ID),
        json={"scope": "global", "confirm": True, "expected_generation": 5})
    assert response.status_code == 409
    assert response.json()["reason_code"] == \
        grants.REASON_STALE_CONTROL_GENERATION
    assert not await grants.is_stopped(db)


@pytest.mark.asyncio
async def test_invalid_ambiguous_scope_is_rejected(client, db):
    response = await client.post(
        "/api/action-control/stop", headers=_hdr(ADMIN_ID),
        json={"scope": 123, "chat_id": 456, "confirm": True})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "ambiguous_scope"
    response = await client.post(
        "/api/action-control/stop", headers=_hdr(ADMIN_ID),
        json={"scope": "some-group", "confirm": True})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_scope"
    assert not await grants.is_stopped(db)


@pytest.mark.asyncio
async def test_stop_and_clear_are_scoped_audited_and_replay_safe(client, db):
    stopped = await client.post(
        "/api/action-control/stop", headers=_hdr(ADMIN_ID),
        json={"chat_id": -1001234567890, "confirm": True,
              "reason": "operator stop", "request_id": "req-stop-1",
              # Request data cannot set the operator or the admin proof.
              "actor_user_id": 1, "admin_verified": False})
    assert stopped.status_code == 200, stopped.text
    body = stopped.json()
    assert body["ok"] is True and body["action"] == "stop"
    assert body["scope"] == "chat:-1001234567890"
    assert body["stopped"] is True
    assert body["actor_user_id"] == ADMIN_ID
    generation = body["generation"]
    assert await grants.is_stopped(db, "chat:-1001234567890")

    cursor = await db.db.execute(
        "SELECT action, actor_user_id, request_id FROM %s "
        "WHERE scope_key=?" % grants.ACTION_CONTROL_AUDIT_TABLE,
        ("chat:-1001234567890",))
    audit = await cursor.fetchone()
    assert audit["action"] == "stop"
    assert audit["actor_user_id"] == ADMIN_ID
    assert audit["request_id"] == "req-stop-1"

    cleared = await client.post(
        "/api/action-control/clear", headers=_hdr(ADMIN_ID),
        json={"chat_id": -1001234567890, "confirm": True,
              "expected_generation": generation, "request_id": "req-clear-1"})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["stopped"] is False
    assert not await grants.is_stopped(db, "chat:-1001234567890")
    cursor = await db.db.execute(
        "SELECT action FROM %s WHERE scope_key=? ORDER BY audit_id" % (
            grants.ACTION_CONTROL_AUDIT_TABLE),
        ("chat:-1001234567890",))
    assert [row["action"] for row in await cursor.fetchall()] == [
        "stop", "clear"]

    # Replaying the old clear after a new stop is rejected by generation CAS.
    resumed = await client.post(
        "/api/action-control/stop", headers=_hdr(ADMIN_ID),
        json={"chat_id": -1001234567890, "confirm": True,
              "reason": "stop again"})
    assert resumed.status_code == 200
    replay = await client.post(
        "/api/action-control/clear", headers=_hdr(ADMIN_ID),
        json={"chat_id": -1001234567890, "confirm": True,
              "expected_generation": generation})
    assert replay.status_code == 409
    assert replay.json()["reason_code"] == \
        grants.REASON_STALE_CONTROL_GENERATION
    assert await grants.is_stopped(db, "chat:-1001234567890")


@pytest.mark.asyncio
async def test_concurrent_stops_are_atomic_and_audited(client, db):
    """Two operators clicking stop at once must leave one durable stop."""
    first, second = await asyncio.gather(
        client.post("/api/action-control/stop", headers=_hdr(ADMIN_ID),
                    json={"scope": "global", "confirm": True,
                          "reason": "stop-a", "request_id": "req-cc-1"}),
        client.post("/api/action-control/stop", headers=_hdr(ADMIN_ID),
                    json={"scope": "global", "confirm": True,
                          "reason": "stop-b", "request_id": "req-cc-2"}))
    assert sorted(r.status_code for r in (first, second)) == [200, 200]
    cursor = await db.db.execute(
        "SELECT stopped, generation FROM %s WHERE scope_key=?" % (
            grants.ACTION_CONTROL_TABLE),
        (grants.SCOPE_GLOBAL,))
    rows = await cursor.fetchall()
    assert len(rows) == 1 and int(rows[0]["stopped"]) == 1
    generations = sorted(int(r.json()["generation"]) for r in (first, second))
    assert generations == [1, 2]
    assert int(rows[0]["generation"]) == 2
    assert await grants.is_stopped(db) is True
    cursor = await db.db.execute(
        "SELECT COUNT(*) AS c FROM %s WHERE scope_key=? AND action='stop'" % (
            grants.ACTION_CONTROL_AUDIT_TABLE),
        (grants.SCOPE_GLOBAL,))
    assert int((await cursor.fetchone())["c"]) == 2


@pytest.mark.asyncio
async def test_concurrent_clears_apply_one_effect(client, db):
    stopped = await client.post(
        "/api/action-control/stop", headers=_hdr(ADMIN_ID),
        json={"scope": "global", "confirm": True, "reason": "stop"})
    assert stopped.status_code == 200
    generation = stopped.json()["generation"]
    first, second = await asyncio.gather(
        client.post("/api/action-control/clear", headers=_hdr(ADMIN_ID),
                    json={"scope": "global", "confirm": True,
                          "expected_generation": generation,
                          "request_id": "req-cc-clear-1"}),
        client.post("/api/action-control/clear", headers=_hdr(ADMIN_ID),
                    json={"scope": "global", "confirm": True,
                          "expected_generation": generation,
                          "request_id": "req-cc-clear-2"}))
    assert sorted(r.status_code for r in (first, second)) == [200, 409]
    assert await grants.is_stopped(db) is False
    cursor = await db.db.execute(
        "SELECT stopped FROM %s WHERE scope_key=?" % (
            grants.ACTION_CONTROL_TABLE),
        (grants.SCOPE_GLOBAL,))
    row = await cursor.fetchone()
    assert row is not None and int(row["stopped"]) == 0
    cursor = await db.db.execute(
        "SELECT COUNT(*) AS c FROM %s WHERE scope_key=? AND action='clear'" % (
            grants.ACTION_CONTROL_AUDIT_TABLE),
        (grants.SCOPE_GLOBAL,))
    assert int((await cursor.fetchone())["c"]) == 1


@pytest.mark.asyncio
async def test_control_route_fails_closed_when_db_dependency_unbound(
        client, db, monkeypatch):
    """F8: no fail-open fallback to lore_runtime; unbound => 503, no writes."""
    monkeypatch.setattr(grants, "_control_db", None, raising=False)
    response = await client.post(
        "/api/action-control/stop", headers=_hdr(ADMIN_ID),
        json={"scope": "global", "confirm": True})
    assert response.status_code == 503
    assert response.json()["reason_code"] == \
        grants.REASON_GRANT_STORE_UNAVAILABLE
    cursor = await db.db.execute(
        "SELECT COUNT(*) AS c FROM %s" % grants.ACTION_CONTROL_TABLE)
    assert int((await cursor.fetchone())["c"]) == 0


def test_control_db_dependency_is_typed_and_fail_closed():
    grants.reset_control_db()
    with pytest.raises(grants.ControlDatabaseUnavailable):
        grants.get_control_db()


def test_bot_binds_control_db_directly_after_initialize():
    """The binding is a direct startup statement, not inside a fail-open try."""
    import ast
    import pathlib

    tree = ast.parse(pathlib.Path("bot.py").read_text(encoding="utf-8"))
    startup = next(
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "on_startup")

    def _call_stmt(node, name):
        value = node.value if isinstance(node, ast.Expr) else None
        if isinstance(value, ast.Await):
            value = value.value
        return (isinstance(value, ast.Call)
                and isinstance(value.func, ast.Attribute)
                and value.func.attr == name)

    initialize_idx = next(
        i for i, node in enumerate(startup.body)
        if _call_stmt(node, "initialize"))
    bind_idx = next(
        i for i, node in enumerate(startup.body)
        if _call_stmt(node, "set_control_db"))
    assert 0 < bind_idx - initialize_idx <= 2


@pytest.mark.asyncio
async def test_concurrent_stop_and_clear_survive_store_reopen(
        tmp_path, monkeypatch):
    """Durable state + audit rows of concurrent controls survive a reopen."""
    path = str(tmp_path / "control-reopen.db")
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TOKEN))
    service = DatabaseService(path)
    await service.initialize()
    grants.set_control_db(service)
    app = FastAPI()
    app.state.cache = _cache()
    app.include_router(action_control_router, prefix="/api")
    transport = httpx.ASGITransport(app=app)
    service_closed = False
    try:
        async with httpx.AsyncClient(transport=transport,
                                     base_url="http://test") as http:
            stops = await asyncio.gather(
                http.post("/api/action-control/stop", headers=_hdr(ADMIN_ID),
                          json={"scope": "global", "confirm": True,
                                "request_id": "reopen-stop-1"}),
                http.post("/api/action-control/stop", headers=_hdr(ADMIN_ID),
                          json={"scope": "global", "confirm": True,
                                "request_id": "reopen-stop-2"}))
            assert sorted(r.status_code for r in stops) == [200, 200]
            assert sorted(r.json()["generation"] for r in stops) == [1, 2]
            assert all(r.json()["stopped"] is True for r in stops)

            await service.close()
            service_closed = True

            reopened = DatabaseService(path)
            await reopened.initialize()
            grants.set_control_db(reopened)
            try:
                cursor = await reopened.db.execute(
                    "SELECT stopped, generation FROM %s WHERE scope_key=?" % (
                        grants.ACTION_CONTROL_TABLE),
                    (grants.SCOPE_GLOBAL,))
                row = await cursor.fetchone()
                assert row is not None
                assert int(row["stopped"]) == 1
                assert int(row["generation"]) == 2
                assert await grants.is_stopped(reopened) is True
                cursor = await reopened.db.execute(
                    "SELECT COUNT(*) AS c FROM %s WHERE scope_key=? "
                    "AND action='stop'" % grants.ACTION_CONTROL_AUDIT_TABLE,
                    (grants.SCOPE_GLOBAL,))
                assert int((await cursor.fetchone())["c"]) == 2

                clears = await asyncio.gather(
                    http.post("/api/action-control/clear",
                              headers=_hdr(ADMIN_ID),
                              json={"scope": "global", "confirm": True,
                                    "expected_generation": 2,
                                    "request_id": "reopen-clear-1"}),
                    http.post("/api/action-control/clear",
                              headers=_hdr(ADMIN_ID),
                              json={"scope": "global", "confirm": True,
                                    "expected_generation": 2,
                                    "request_id": "reopen-clear-2"}))
                assert sorted(r.status_code for r in clears) == [200, 409]
                applied = next(r for r in clears if r.status_code == 200)
                assert applied.json()["stopped"] is False
                assert applied.json()["generation"] == 3
            finally:
                await reopened.close()

            final = DatabaseService(path)
            await final.initialize()
            grants.set_control_db(final)
            try:
                cursor = await final.db.execute(
                    "SELECT stopped, generation FROM %s WHERE scope_key=?" % (
                        grants.ACTION_CONTROL_TABLE),
                    (grants.SCOPE_GLOBAL,))
                row = await cursor.fetchone()
                assert row is not None
                assert int(row["stopped"]) == 0
                assert int(row["generation"]) == 3
                assert await grants.is_stopped(final) is False
                cursor = await final.db.execute(
                    "SELECT COUNT(*) AS c FROM %s WHERE scope_key=? "
                    "AND action='clear'" % grants.ACTION_CONTROL_AUDIT_TABLE,
                    (grants.SCOPE_GLOBAL,))
                assert int((await cursor.fetchone())["c"]) == 1
            finally:
                await final.close()
    finally:
        grants.reset_control_db()
        if not service_closed:
            await service.close()
