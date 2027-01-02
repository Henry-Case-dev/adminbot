"""MODEL-ROUTING-UX-01 / MR-COMPLETE-03 — reusable text connections.

Contract under test:
  * one non-secret registry ``models.text_connections`` plus per-connection
    credentials in the existing protected ``keys.*`` category;
  * CRUD via the routing endpoints (global admin only), the key is never
    returned and the generic ``/api/config`` never exposes the registry;
  * ``connection:<id>`` is a valid primary/reserve reference of any task and
    resolves to a real ``TextModelProfile`` with its own endpoint/model/key;
  * deleting a connection clears every referencing assignment to inherit and
    reports the affected task ids deterministically.
"""
from __future__ import annotations

import json

import pytest

from services import model_slots
from tests.test_webapp_api import (  # noqa: F401  (fixture re-export)
    ADMIN_ID, MODERATOR_ID, USER_ID, _hdr, client)


def _base_values(overrides=None):
    values = {
        "models.llm_base_url": "https://answers.example/v1",
        "models.llm_model_name": "answers-main",
        "keys.llm_api_key": "answers-key",
        "models.llm_fallback_base_url": "https://answers-fb.example/v1",
        "models.llm_fallback_model": "answers-reserve",
        "keys.llm_fallback_api_key": "answers-fb-key",
        "models.service_primary_base_url": "https://service.example/v1",
        "models.service_primary_model_name": "service-main",
        "keys.service_primary_api_key": "service-key",
    }
    values.update(overrides or {})
    return values


def _patch_hot(monkeypatch, values):
    monkeypatch.setattr(
        model_slots.hot, "get",
        lambda key, default=None: values.get(key, default))


def _apply(values, entries):
    for entry in entries:
        values[entry["key"]] = entry["value"]


def _create(monkeypatch, values, **payload):
    entries, view = model_slots.plan_connection_create(payload)
    _apply(values, entries)
    return view


def _models(chain):
    return [profile.model for profile in chain]


def test_connection_crud_round_trip_keeps_secret_out_of_views(monkeypatch):
    values = _base_values()
    _patch_hot(monkeypatch, values)

    view = _create(monkeypatch, values,
                   name="Быстрый провайдер",
                   base_url="https://fast.example/v1/",
                   model="fast-model",
                   api_key="unit-secret-9876")
    cid = view["id"]
    ref = model_slots.connection_ref(cid)
    assert {key: value for key, value in view.items() if key != "provider"} == {
        "id": cid,
        "name": "Быстрый провайдер",
        "model": "fast-model",
        "base_url": "https://fast.example/v1",
        "purpose": "chat",
        "has_key": True,
        "key_last4": "9876",
        "in_use_by": [],
    }
    assert view["provider"]
    assert "unit-secret-9876" not in repr(view)
    # Metadata registry is non-secret; the key lives in its own keys.* row.
    assert "unit-secret-9876" not in values["models.text_connections"]
    assert "api_key" not in values["models.text_connections"]
    assert values[model_slots.connection_secret_key(cid)] == "unit-secret-9876"

    listed = model_slots.collect_text_connections()
    assert [item["id"] for item in listed] == [cid]
    assert "unit-secret-9876" not in repr(listed)

    catalog = model_slots._configured_profile_catalog()
    profile = catalog[ref]
    assert profile.model == "fast-model"
    assert profile.base_url == "https://fast.example/v1"
    assert profile.api_key == "unit-secret-9876"
    assert profile.source == "connection"

    # Rename/endpoint change without api_key keeps the stored credential.
    entries, updated = model_slots.plan_connection_update(
        cid, {"name": "Новое имя", "model": "fast-model-2"})
    _apply(values, entries)
    assert updated["name"] == "Новое имя"
    assert updated["model"] == "fast-model-2"
    assert updated["has_key"] is True
    assert updated["key_last4"] == "9876"
    assert values[model_slots.connection_secret_key(cid)] == "unit-secret-9876"

    # An explicit new key replaces it.
    entries, rotated = model_slots.plan_connection_update(
        cid, {"api_key": "rotated-key-4321"})
    _apply(values, entries)
    assert rotated["key_last4"] == "4321"
    assert values[model_slots.connection_secret_key(cid)] == "rotated-key-4321"

    entries, affected, affected_roles, deleted = \
        model_slots.plan_connection_delete(cid)
    _apply(values, entries)
    assert affected == [] and affected_roles == []
    assert deleted["id"] == cid
    assert model_slots.collect_text_connections() == []
    assert values[model_slots.connection_secret_key(cid)] == ""


def test_connection_validation_and_unknown_ids(monkeypatch):
    values = _base_values()
    _patch_hot(monkeypatch, values)

    with pytest.raises(ValueError, match="название"):
        model_slots.plan_connection_create(
            {"name": "  ", "base_url": "https://x.example/v1",
             "model": "m", "api_key": "k-123456"})
    with pytest.raises(ValueError, match="модель"):
        model_slots.plan_connection_create(
            {"name": "N", "base_url": "https://x.example/v1",
             "model": "", "api_key": "k-123456"})
    for bad_url in ("ftp://x.example/v1", "not-a-url",
                    "https://user:pass@x.example/v1"):
        with pytest.raises(ValueError, match="адрес"):
            model_slots.plan_connection_create(
                {"name": "N", "base_url": bad_url, "model": "m",
                 "api_key": "k-123456"})
    with pytest.raises(ValueError, match="пробелы"):
        model_slots.plan_connection_create(
            {"name": "N", "base_url": "https://x.example/v1", "model": "m",
             "api_key": "has space"})

    first = _create(monkeypatch, values, name="Дубль",
                    base_url="https://a.example/v1", model="a",
                    api_key="key-a-1234")
    with pytest.raises(ValueError, match="уже существует"):
        model_slots.plan_connection_create(
            {"name": "дубль", "base_url": "https://b.example/v1",
             "model": "b", "api_key": "key-b-1234"})
    with pytest.raises(model_slots.ConnectionNotFound):
        model_slots.plan_connection_update("missing", {"name": "X"})
    with pytest.raises(model_slots.ConnectionNotFound):
        model_slots.plan_connection_delete("missing")
    # After delete, the same name is free again.
    entries, _affected, _roles, _deleted = model_slots.plan_connection_delete(
        first["id"])
    _apply(values, entries)
    _create(monkeypatch, values, name="Дубль",
            base_url="https://b.example/v1", model="b", api_key="key-b-1234")


def test_connection_without_key_is_listed_but_not_referenceable(monkeypatch):
    values = _base_values()
    _patch_hot(monkeypatch, values)

    view = _create(monkeypatch, values, name="Без ключа",
                   base_url="https://nokey.example/v1", model="nokey")
    assert view["has_key"] is False
    assert view["key_last4"] == ""
    assert model_slots.collect_text_connections()[0]["has_key"] is False
    assert model_slots.connection_ref(view["id"]) not in \
        model_slots._configured_profile_catalog()
    ref = model_slots.connection_ref(view["id"])
    with pytest.raises(ValueError, match="настроенное подключение"):
        model_slots.plan_text_task_assignment(
            "direct.react", {"mode": "own", "primary": ref})

    # Adding the key later makes the same connection referenceable.
    entries, with_key = model_slots.plan_connection_update(
        view["id"], {"api_key": "late-key-4321"})
    _apply(values, entries)
    assert with_key["has_key"] is True
    assert ref in model_slots._configured_profile_catalog()
    _apply(values, model_slots.plan_text_task_assignment(
        "direct.react", {"mode": "own", "primary": ref}))
    assert model_slots.resolve_task_text_profiles("direct.react")[0].model \
        == "nokey"


def test_connection_primary_and_reserve_resolve_into_task_chain(monkeypatch):
    values = _base_values()
    _patch_hot(monkeypatch, values)
    primary = _create(monkeypatch, values, name="Primary conn",
                      base_url="https://p.example/v1", model="conn-primary",
                      api_key="key-p-1234")
    reserve = _create(monkeypatch, values, name="Reserve conn",
                      base_url="https://r.example/v1", model="conn-reserve",
                      api_key="key-r-1234")
    pref = model_slots.connection_ref(primary["id"])
    rref = model_slots.connection_ref(reserve["id"])

    entries = model_slots.plan_text_task_assignment(
        "factcheck.analysis",
        {"mode": "own", "primary": pref, "reserve": rref})
    _apply(values, entries)
    assert json.loads(values["models.text_task_routes"]) == {
        "factcheck.analysis": {"mode": "own", "primary": pref,
                               "reserve": rref}}

    chain = model_slots.resolve_task_text_profiles("factcheck.analysis")
    assert _models(chain) == ["conn-primary", "conn-reserve",
                              "service-main", "answers-main",
                              "answers-reserve"]
    assert chain[0].api_key == "key-p-1234"
    assert chain[1].api_key == "key-r-1234"
    assert len({profile.identity for profile in chain}) == len(chain)
    kwargs = model_slots.task_call_kwargs("factcheck.analysis")
    assert kwargs["role"] == "service"
    assert [profile.model for profile in kwargs["profiles_override"]][:2] == \
        ["conn-primary", "conn-reserve"]

    # Unknown reference is rejected before any write.
    with pytest.raises(ValueError, match="настроенное подключение"):
        model_slots.plan_text_task_assignment(
            "direct.react", {"mode": "own", "primary": "connection:missing"})
    # L1 keeps its documented no-reserve ladder even for connections.
    with pytest.raises(ValueError, match="резерв не поддерживается"):
        model_slots.plan_text_task_assignment(
            "direct.l1", {"mode": "own", "primary": pref, "reserve": rref})


def test_role_assignment_uses_connection_and_unwinds_on_reset(monkeypatch):
    values = _base_values()
    _patch_hot(monkeypatch, values)
    conn = _create(monkeypatch, values, name="Role conn",
                   base_url="https://role.example/v1", model="role-model",
                   api_key="role-key-1234")
    ref = model_slots.connection_ref(conn["id"])

    _apply(values, model_slots.plan_text_role_assignment(
        "service", {"mode": "own", "primary": ref}))
    assert json.loads(values["models.text_task_routes"]) == {
        "service": {"mode": "own", "primary": ref}}
    routing = {item["role"]: item
               for item in model_slots.collect_text_routing()["roles"]}
    assert routing["service"]["configured"] is True
    assert routing["service"]["inherits_answers"] is False
    assert routing["service"]["profiles"][0]["model"] == "role-model"
    assert routing["service"]["chain"][0]["model"] == "role-model"
    # A task without its own assignment inherits the assigned shared chain.
    assert model_slots.resolve_task_text_profiles("direct.react")[0].model \
        == "role-model"

    _apply(values, model_slots.plan_text_role_reset("service"))
    assert "service" not in model_slots._task_routes(
        model_slots._make_reader())
    # The documented Service reset also clears its saved profiles, so the
    # group honestly inherits Answers again.
    assert model_slots.resolve_task_text_profiles("direct.react")[0].model \
        == "answers-main"

    # Answers may carry its own connection assignment and be reset too.
    _apply(values, model_slots.plan_text_role_assignment(
        "answers", {"mode": "own", "primary": ref}))
    assert model_slots.resolve_task_text_profiles("direct.writer")[0].model \
        == "role-model"
    _apply(values, model_slots.plan_text_role_reset("answers"))
    assert model_slots.resolve_task_text_profiles("direct.writer")[0].model \
        == "answers-main"

    with pytest.raises(ValueError, match="настроенное подключение"):
        model_slots.plan_text_role_assignment(
            "service", {"mode": "own", "primary": "answers.primary"})
    with pytest.raises(ValueError, match="неизвестная группа"):
        model_slots.plan_text_role_assignment(
            "other", {"mode": "own", "primary": ref})
    with pytest.raises(ValueError, match="сброс доступен"):
        model_slots.plan_text_role_reset("answers")


def test_connection_delete_clears_role_assignment_and_reports_it(monkeypatch):
    values = _base_values()
    _patch_hot(monkeypatch, values)
    conn = _create(monkeypatch, values, name="Role only",
                   base_url="https://roleonly.example/v1", model="role-only",
                   api_key="role-only-key-1")
    ref = model_slots.connection_ref(conn["id"])
    _apply(values, model_slots.plan_text_role_assignment(
        "service", {"mode": "own", "primary": ref}))

    entries, affected_tasks, affected_roles, _deleted = \
        model_slots.plan_connection_delete(conn["id"])
    _apply(values, entries)
    assert affected_tasks == []
    assert affected_roles == ["service"]
    assert model_slots._task_routes(model_slots._make_reader()) == {}
    assert model_slots.resolve_task_text_profiles("direct.react")[0].model \
        == "service-main"


def test_connection_delete_clears_references_deterministically(monkeypatch):
    values = _base_values()
    _patch_hot(monkeypatch, values)
    conn = _create(monkeypatch, values, name="Shared conn",
                   base_url="https://s.example/v1", model="shared",
                   api_key="key-s-1234")
    ref = model_slots.connection_ref(conn["id"])
    for task_id in ("direct.writer", "direct.react"):
        _apply(values, model_slots.plan_text_task_assignment(
            task_id, {"mode": "own", "primary": ref}))
    # A task that only uses the connection as reserve is cleared too.
    _apply(values, model_slots.plan_text_task_assignment(
        "factcheck.analysis", {"mode": "own", "primary": "service.primary",
                               "reserve": ref}))

    used = {item["id"]: item["in_use_by"]
            for item in model_slots.collect_text_connections()}
    assert used[conn["id"]] == ["direct.react", "direct.writer",
                                "factcheck.analysis"]

    entries, affected, _roles, _deleted = model_slots.plan_connection_delete(
        conn["id"])
    _apply(values, entries)
    assert affected == ["direct.react", "direct.writer",
                        "factcheck.analysis"]
    routes = model_slots._task_routes(model_slots._make_reader())
    assert routes == {}
    assert _models(model_slots.resolve_task_text_profiles(
        "direct.writer")) == ["answers-main", "answers-reserve"]
    assert values[model_slots.connection_secret_key(conn["id"])] == ""


def test_connection_update_is_idempotent(monkeypatch):
    values = _base_values()
    _patch_hot(monkeypatch, values)
    conn = _create(monkeypatch, values, name="Stable",
                   base_url="https://stable.example/v1", model="stable",
                   api_key="key-stable-1234")

    entries, view = model_slots.plan_connection_update(
        conn["id"], {"name": "Stable", "base_url": "https://stable.example/v1",
                     "model": "stable", "api_key": ""})
    assert entries == []
    assert view["has_key"] is True
    assert view["key_last4"] == "1234"


# ── API surface ─────────────────────────────────────────────────────────────

def _seed(client, monkeypatch, values):
    response = client.post(
        "/api/config",
        json={"items": [{"key": key, "value": value}
                        for key, value in values.items()]},
        headers=_hdr(ADMIN_ID))
    assert response.status_code == 200, response.text
    cache = client.cache
    monkeypatch.setattr(
        model_slots.hot, "get",
        lambda key, default=None: cache.get(key, default))
    return cache


def test_api_connection_crud_acl_and_config_non_leak(client, monkeypatch):
    values = _base_values()
    cache = _seed(client, monkeypatch, values)

    created = client.post(
        "/api/model-routing/connections",
        json={"name": "API conn", "base_url": "https://api-conn.example/v1",
              "model": "api-model", "api_key": "api-secret-7788"},
        headers=_hdr(ADMIN_ID))
    assert created.status_code == 201, created.text
    view = created.json()
    cid = view["id"]
    secret_key = model_slots.connection_secret_key(cid)
    assert view["has_key"] is True and view["key_last4"] == "7788"
    assert "api-secret-7788" not in created.text
    assert "api_key" not in created.text
    assert cache.get(secret_key) == "api-secret-7788"
    assert "api-secret-7788" not in cache.get("models.text_connections")

    listed = client.get("/api/model-routing", headers=_hdr(ADMIN_ID))
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()["connections"]] == [cid]
    assert "api-secret-7788" not in listed.text

    # Generic config never returns the routing-only registry or credentials.
    config = client.get("/api/config", headers=_hdr(ADMIN_ID))
    items = {item["key"]: item for item in config.json()["items"]}
    assert "models.text_connections" not in items
    assert not any(key.startswith("keys.text_connection_") for key in items)
    assert "api-secret-7788" not in config.text

    updated = client.put(
        f"/api/model-routing/connections/{cid}",
        json={"name": "API conn renamed"},
        headers=_hdr(ADMIN_ID))
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "API conn renamed"
    assert updated.json()["has_key"] is True
    assert cache.get(secret_key) == "api-secret-7788"

    assigned = client.put(
        "/api/model-routing/tasks/direct.writer",
        json={"mode": "own", "primary": model_slots.connection_ref(cid)},
        headers=_hdr(ADMIN_ID))
    assert assigned.status_code == 200, assigned.text
    tasks = {task["id"]: task for task in assigned.json()["text_tasks"]}
    assert tasks["direct.writer"]["source"] == "own"
    assert tasks["direct.writer"]["chain"][0]["model"] == "api-model"
    assert "api-secret-7788" not in assigned.text
    conn = next(item for item in assigned.json()["connections"]
                if item["id"] == cid)
    assert conn["in_use_by"] == ["direct.writer"]

    role = client.put(
        "/api/model-routing/roles/service",
        json={"mode": "own", "primary": model_slots.connection_ref(cid)},
        headers=_hdr(ADMIN_ID))
    assert role.status_code == 200, role.text
    service = next(item for item in role.json()["text_routing"]["roles"]
                   if item["role"] == "service")
    assert service["configured"] is True
    assert service["chain"][0]["model"] == "api-model"
    assert "api-secret-7788" not in role.text

    for user_id in (MODERATOR_ID, USER_ID):
        assert client.post(
            "/api/model-routing/connections",
            json={"name": "x", "base_url": "https://x.example/v1",
                  "model": "x", "api_key": "x-123456"},
            headers=_hdr(user_id)).status_code == 403
        assert client.put(
            f"/api/model-routing/connections/{cid}", json={"name": "x"},
            headers=_hdr(user_id)).status_code == 403
        assert client.delete(
            f"/api/model-routing/connections/{cid}",
            headers=_hdr(user_id)).status_code == 403
        assert client.put(
            "/api/model-routing/roles/service",
            json={"mode": "own",
                  "primary": model_slots.connection_ref(cid)},
            headers=_hdr(user_id)).status_code == 403

    deleted = client.delete(
        f"/api/model-routing/connections/{cid}", headers=_hdr(ADMIN_ID))
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["deleted"]["id"] == cid
    assert body["affected_tasks"] == ["direct.writer"]
    assert body["affected_roles"] == ["service"]
    assert body["connections"] == []
    tasks = {task["id"]: task for task in body["text_tasks"]}
    assert tasks["direct.writer"]["source"] == "inherited"
    service = next(item for item in body["text_routing"]["roles"]
                   if item["role"] == "service")
    assert service["chain"][0]["model"] == "service-main"
    assert cache.get(secret_key) in (None, "")
    assert "api-secret-7788" not in deleted.text

    missing = client.delete("/api/model-routing/connections/missing",
                            headers=_hdr(ADMIN_ID))
    assert missing.status_code == 404


def test_api_connection_validation_and_unknown_assignment(client, monkeypatch):
    cache = _seed(client, monkeypatch, _base_values())
    bad = client.post(
        "/api/model-routing/connections",
        json={"name": "", "base_url": "ftp://bad", "model": "",
              "api_key": "k-123456"},
        headers=_hdr(ADMIN_ID))
    assert bad.status_code == 422
    unknown = client.put(
        "/api/model-routing/tasks/direct.react",
        json={"mode": "own", "primary": "connection:missing"},
        headers=_hdr(ADMIN_ID))
    assert unknown.status_code == 422
    # No connection rows were persisted by the rejected requests.
    assert cache.get("models.text_connections") in (None, "")


def test_real_backend_snapshot_matches_ui_contract_and_mixed_assignment(
        client, monkeypatch):
    """End-to-end over the REAL routing endpoints (no routing-snapshot mock).

    The page reads ``connections`` / ``text_tasks[].choices`` / ``chain`` from
    ``GET /api/model-routing`` and writes CRUD + assignments through the same
    endpoints. This test drives exactly that flow and proves a mixed
    assignment (role profile primary, arbitrary connection reserve) is accepted
    by the backend, so the UI may keep offering both groups together.
    """
    cache = _seed(client, monkeypatch, _base_values())

    def _post(name, url, model, key):
        response = client.post(
            "/api/model-routing/connections",
            json={"name": name, "base_url": url, "model": model,
                  "api_key": key},
            headers=_hdr(ADMIN_ID))
        assert response.status_code == 201, response.text
        return response.json()

    primary = _post("UI primary", "https://ui-p.example/v1", "ui-primary-model",
                    "ui-secret-1111")
    reserve = _post("UI reserve", "https://ui-r.example/v1", "ui-reserve-model",
                    "ui-secret-2222")
    pref = model_slots.connection_ref(primary["id"])
    rref = model_slots.connection_ref(reserve["id"])

    # The create view is exactly what the connection card renders.
    for field in ("id", "name", "provider", "model", "base_url",
                  "has_key", "key_last4", "in_use_by"):
        assert field in primary, field
    assert primary["has_key"] is True and primary["key_last4"] == "1111"

    snapshot = client.get("/api/model-routing", headers=_hdr(ADMIN_ID))
    assert snapshot.status_code == 200, snapshot.text
    body = snapshot.json()
    assert set(body) >= {"text_routing", "text_tasks", "connections"}
    assert sorted(item["id"] for item in body["connections"]) == \
        sorted([primary["id"], reserve["id"]])
    assert "ui-secret-1111" not in snapshot.text
    tasks = {task["id"]: task for task in body["text_tasks"]}
    factcheck = tasks["factcheck.analysis"]
    choice_ids = {choice["id"] for choice in factcheck["choices"]}
    # The editor offers both groups in one list, which is the studied mixing.
    assert pref in choice_ids and rref in choice_ids
    assert "service.primary" in choice_ids
    assert factcheck["supports_reserve"] is True

    # Mixed assignment: role profile as primary, arbitrary connection reserve.
    mixed = client.put(
        "/api/model-routing/tasks/factcheck.analysis",
        json={"mode": "own", "primary": "service.primary", "reserve": rref},
        headers=_hdr(ADMIN_ID))
    assert mixed.status_code == 200, mixed.text     # backend accepts mixing
    mixed_tasks = {task["id"]: task for task in mixed.json()["text_tasks"]}
    factcheck = mixed_tasks["factcheck.analysis"]
    assert factcheck["source"] == "own"
    assert factcheck["assignment"] == {"mode": "own", "primary": "service.primary",
                                       "reserve": rref}
    models = [profile["model"] for profile in factcheck["chain"]]
    assert models[0] == "service-main"
    assert models[1] == "ui-reserve-model"

    # Pure connection assignment on another task still resolves first.
    own = client.put(
        "/api/model-routing/tasks/direct.writer",
        json={"mode": "own", "primary": pref},
        headers=_hdr(ADMIN_ID))
    assert own.status_code == 200, own.text
    own_body = own.json()
    writer = next(task for task in own_body["text_tasks"]
                  if task["id"] == "direct.writer")
    assert writer["chain"][0]["model"] == "ui-primary-model"
    used = {item["id"]: item["in_use_by"] for item in own_body["connections"]}
    assert used[primary["id"]] == ["direct.writer"]
    assert used[reserve["id"]] == ["factcheck.analysis"]

    # The stored token is exactly what the UI select sends (`'connection:' +
    # conn.id`), so the snapshot and the assignment share one contract.
    stored = model_slots._task_routes(model_slots._make_reader())
    assert stored["direct.writer"]["primary"] == "connection:" + primary["id"]
    assert stored["factcheck.analysis"]["reserve"] == \
        "connection:" + reserve["id"]

    # Delete: full snapshot plus deterministic affected ids, tasks inherit.
    deleted = client.delete(
        f"/api/model-routing/connections/{primary['id']}",
        headers=_hdr(ADMIN_ID))
    assert deleted.status_code == 200, deleted.text
    deleted_body = deleted.json()
    assert deleted_body["deleted"]["id"] == primary["id"]
    assert deleted_body["affected_tasks"] == ["direct.writer"]
    assert deleted_body["affected_roles"] == []
    assert [item["id"] for item in deleted_body["connections"]] == \
        [reserve["id"]]
    tasks = {task["id"]: task for task in deleted_body["text_tasks"]}
    assert tasks["direct.writer"]["source"] == "inherited"
    # The other, still-referenced connection keeps its assignment.
    assert tasks["factcheck.analysis"]["assignment"]["reserve"] == rref
    assert tasks["factcheck.analysis"]["chain"][1]["model"] == \
        "ui-reserve-model"
    assert "ui-secret-1111" not in deleted.text
    assert cache.get(model_slots.connection_secret_key(primary["id"])) in \
        (None, "")


def test_real_backend_keyless_connection_shape_for_render(client, monkeypatch):
    """A keyless connection is a legal backend state the card must render."""
    _seed(client, monkeypatch, _base_values())
    created = client.post(
        "/api/model-routing/connections",
        json={"name": "Keyless UI", "base_url": "https://kl.example/v1",
              "model": "kl-model"},
        headers=_hdr(ADMIN_ID))
    assert created.status_code == 201, created.text
    view = created.json()
    assert view["has_key"] is False
    # The real backend sends "" (never a key); the UI helper tolerates both
    # "" and null without throwing.
    assert view["key_last4"] == ""
    assert "api_key" not in created.text


def test_keyless_connection_never_assignable_but_configured_is(
        client, monkeypatch):
    """F-1: the UI must not offer a keyless connection as primary/reserve.

    The real backend is the source of truth: a keyless connection is absent
    from the task ``choices`` and a forced assignment is rejected with 422,
    while complete connections stay assignable as primary and reserve.
    """
    _seed(client, monkeypatch, _base_values())

    def _post(name, url, model, key):
        response = client.post(
            "/api/model-routing/connections",
            json={"name": name, "base_url": url, "model": model,
                  "api_key": key},
            headers=_hdr(ADMIN_ID))
        assert response.status_code == 201, response.text
        return response.json()

    keyless = _post("Keyless", "https://kl.example/v1", "kl-model", None)
    first = _post("Configured A", "https://ca.example/v1", "ca-model",
                  "ca-key-1111")
    second = _post("Configured B", "https://cb.example/v1", "cb-model",
                   "cb-key-2222")
    keyless_ref = model_slots.connection_ref(keyless["id"])
    first_ref = model_slots.connection_ref(first["id"])
    second_ref = model_slots.connection_ref(second["id"])

    snapshot = client.get("/api/model-routing", headers=_hdr(ADMIN_ID))
    assert snapshot.status_code == 200, snapshot.text
    tasks = {task["id"]: task for task in snapshot.json()["text_tasks"]}
    choice_ids = {choice["id"] for choice in tasks["factcheck.analysis"]["choices"]}
    # The backend itself excludes the keyless connection from selectable ids.
    assert keyless_ref not in choice_ids
    assert first_ref in choice_ids and second_ref in choice_ids

    # Forcing the keyless reference through the API is rejected before any write.
    forced = client.put(
        "/api/model-routing/tasks/direct.react",
        json={"mode": "own", "primary": keyless_ref},
        headers=_hdr(ADMIN_ID))
    assert forced.status_code == 422, forced.text
    assert "настроенное подключение" in forced.json()["detail"]

    # Complete connections stay assignable as primary and as reserve.
    as_primary = client.put(
        "/api/model-routing/tasks/direct.writer",
        json={"mode": "own", "primary": first_ref},
        headers=_hdr(ADMIN_ID))
    assert as_primary.status_code == 200, as_primary.text
    as_pair = client.put(
        "/api/model-routing/tasks/factcheck.analysis",
        json={"mode": "own", "primary": first_ref, "reserve": second_ref},
        headers=_hdr(ADMIN_ID))
    assert as_pair.status_code == 200, as_pair.text
    pair = next(task for task in as_pair.json()["text_tasks"]
                if task["id"] == "factcheck.analysis")
    assert pair["assignment"]["reserve"] == second_ref
    assert [profile["model"] for profile in pair["chain"]][:2] == [
        "ca-model", "cb-model"]
    # The keyless connection is still listed for the card, just not assignable.
    assert any(item["id"] == keyless["id"]
               for item in as_pair.json()["connections"])


def test_api_connection_purpose_save_reopen_snapshot_and_cache_invalidation(
        client, monkeypatch):
    from services import provider_routing
    from services.status_service import status as status_singleton
    _seed(client, monkeypatch, _base_values())
    status_singleton._health_cache.clear()
    status_singleton._health_cache["llm_main|x"] = (
        1.0, {"ok": True})
    created = client.post(
        "/api/model-routing/connections",
        json={"name": "R05 conn", "base_url": "https://conn.example/v1",
              "model": "conn-model", "api_key": "conn-secret-9876",
              "purpose": "chat"},
        headers=_hdr(ADMIN_ID))
    assert created.status_code == 201, created.text
    assert status_singleton._health_cache == {}
    cid = created.json()["id"]
    got = client.get("/api/model-routing", headers=_hdr(ADMIN_ID))
    assert got.status_code == 200, got.text
    body = got.json()
    snap = body["effective_slots"]
    assert snap["revision"]
    assert body["connections"][0]["purpose"] == "chat"
    slot = next(s for s in snap["slots"]
                if s.get("connection_id") == cid)
    assert slot["source"] == "connection"
    assert slot["purpose"] == "chat"
    assert slot["enabled"] is True
    assert slot["endpoint"] == "https://conn.example/v1"
    assert slot["model"] == "conn-model"
    assert slot["revision"] == snap["revision"]
    assert "conn-secret-9876" not in got.text
    assert "Authorization" not in got.text
    assert "api_key" not in got.text

    status_singleton._health_cache["conn|x"] = (1.0, {"ok": True})
    upd = client.put(
        f"/api/model-routing/connections/{cid}",
        json={"purpose": "embeddings"},
        headers=_hdr(ADMIN_ID))
    assert upd.status_code == 200, upd.text
    assert status_singleton._health_cache == {}
    reopened = client.get("/api/model-routing", headers=_hdr(ADMIN_ID)).json()
    snap2 = reopened["effective_slots"]
    assert snap2["revision"] != snap["revision"]
    assert reopened["connections"][0]["purpose"] == "embeddings"
    slot2 = next(s for s in snap2["slots"]
                 if s.get("connection_id") == cid)
    assert slot2["purpose"] == "embeddings"
    assert slot2["endpoint"] == "https://conn.example/v1"
    status_singleton._health_cache.clear()


def test_connection_host_change_requires_new_key_and_supports_revoke(monkeypatch):
    """P0 25.12.2026: сохранённый секрет не уезжает новому хосту; отзыв —
    отдельное подтверждаемое действие; произвольный провайдер сохраняется."""
    values = _base_values()
    _patch_hot(monkeypatch, values)
    view = _create(monkeypatch, values,
                   name="Свой провайдер", provider="acme",
                   base_url="https://old.example/v1", model="m1",
                   api_key="secret-1234")
    assert view["provider"] == "acme"
    assert view["key_last4"] == "1234"
    cid = view["id"]

    with pytest.raises(ValueError, match="новый API-ключ"):
        model_slots.plan_connection_update(
            cid, {"base_url": "https://new.example/v1"})
    # Same host with another path keeps the stored credential.
    entries, updated = model_slots.plan_connection_update(
        cid, {"base_url": "https://old.example/v2"})
    _apply(values, entries)
    assert updated["base_url"] == "https://old.example/v2"
    assert updated["has_key"] is True

    # Moving to a new host with a new key in the same plan is explicit/allowed.
    entries, moved = model_slots.plan_connection_update(
        cid, {"base_url": "https://new.example/v1",
              "api_key": "newkey-9999"})
    _apply(values, entries)
    assert moved["base_url"] == "https://new.example/v1"
    assert moved["key_last4"] == "9999"
    assert values[model_slots.connection_secret_key(cid)] == "newkey-9999"

    with pytest.raises(ValueError, match="одновременно"):
        model_slots.plan_connection_update(
            cid, {"api_key": "x", "revoke_api_key": True})
    entries, revoked = model_slots.plan_connection_update(
        cid, {"revoke_api_key": True})
    _apply(values, entries)
    assert revoked["has_key"] is False
    assert values[model_slots.connection_secret_key(cid)] == ""
