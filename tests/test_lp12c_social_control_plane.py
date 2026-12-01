"""LP-12-C (EPIC-LIVING-PERSONALITY §12.6) — social control plane tests.

Fixed fixtures, zero network. Проверяется:
  * управление разрешёнными досками: разбор/валидация по живому каталогу,
    пустой список = без ограничения, отклонение не перезаписывает
    сохранённое значение;
  * effective-статус из существующего capability-реестра (мастер/секция/
    platform, chat override через канонический feature_gates);
  * «Проверить» реально пробует публичные операции, ограничено по времени
    и НЕ выключает capability (`record_outcome` не вызывается);
  * исходы вызова идут в существующий `mca_events` (нет второго журнала);
  * инструмент блокирует доску вне списка без сети;
  * API: RBAC, типизированная валидация, «always 200» для известной площадки,
    422/503 без записи.

TEST-LIFECYCLE: CONTRACT owner=EPIC-LIVING-PERSONALITY/LP-12-C
"""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services import capability_registry as caps
from services import mca_events as me
from services.social_sources import boards as sb
from services.social_sources import contract as sc
from services.social_sources import control_plane as cp
from services.social_sources import dvach as dv
from services.social_sources import gates as sg
from services.tool_router import ToolContext, ToolDeps, ToolRouter

CHAT = -1001234567890
TOOL = "search_social_sources"


@pytest.fixture(autouse=True)
def _clean_caps():
    caps.reset_cache()
    yield
    caps.reset_cache()


def _hit(**over):
    data = dict(platform="dvach", operation="read", backend="dvach_api",
                url="https://2ch.su/ai/res/123.html#456",
                publication_id="456", thread_id="123", text="пост")
    data.update(over)
    return sc.SocialHit(**data)


def _result(status=sc.STATUS_OK, operation=sc.OP_READ, hits=None):
    batch = sc.SocialBatch(
        platform="dvach", operation=operation, backend="dvach_api",
        status=status, hits=tuple(hits if hits is not None else (_hit(),)),
        completeness=sc.COMPLETENESS_COMPLETE)
    return sc.SocialResult.from_batch(batch)


def _board_hit(bid, title=None):
    return sc.SocialHit(platform="dvach", operation=sc.OP_BROWSE,
                        backend="dvach_api",
                        url=f"https://2ch.su/{bid}/", publication_id=bid,
                        title=title or bid.title(), text="")


# ── Boards: pure helpers ────────────────────────────────────────────────────

class TestBoardsValue:
    def test_list_dict_json_and_csv_forms(self):
        assert sb.boards_from_value(["ai", "b", "AI"]) == ("ai", "b")
        assert sb.boards_from_value({"boards": ["pr", "ai"]}) == ("pr", "ai")
        assert sb.boards_from_value('{"boards": ["ai", "b"]}') == ("ai", "b")
        assert sb.boards_from_value("ai, b  pr") == ("ai", "b", "pr")
        assert sb.boards_from_value(None) == ()
        assert sb.boards_from_value("") == ()

    def test_invalid_ids_are_dropped_not_guessed(self):
        assert sb.boards_from_value(["ai", "../etc", "", "b", "a b"]) == (
            "ai", "b")

    def test_empty_list_means_no_restriction(self):
        assert sb.is_board_allowed("any", ()) is True
        assert sb.is_board_allowed("any", ("ai",)) is False
        assert sb.is_board_allowed("AI", ("ai",)) is True
        assert sb.is_board_allowed("", ("ai",)) is False

    def test_validate_against_live_catalog(self):
        accepted, rejected = sb.validate_boards(
            ["ai", "b", "unknown", "../x"], ["ai", "b", "pr"])
        assert accepted == ("ai", "b")
        reasons = {r["id"]: r["reason"] for r in rejected}
        assert reasons["unknown"] == "unknown_board"
        assert reasons["../x"] == "invalid_format"


# ── Probe/status fixtures ───────────────────────────────────────────────────

class _FakeAdapter:
    instances: list = []

    def __init__(self, *, fetcher=None, **kw):
        self.fetcher = fetcher
        self.calls = []
        self.closed = False
        self.raise_on = kw.get("raise_on")
        _FakeAdapter.instances.append(self)

    async def list_boards(self, **_kw):
        self.calls.append(("list_boards",))
        if self.raise_on == "list_boards":
            raise RuntimeError("upstream down")
        return _result(operation=sc.OP_BROWSE,
                       hits=(_board_hit("ai", "Искусственный интеллект"),
                             _board_hit("b", "Бред")))

    async def read_board(self, board, **_kw):
        self.calls.append(("read_board", board))
        if self.raise_on == "read_board":
            raise RuntimeError("board down")
        return _result(operation=sc.OP_BROWSE, hits=(_hit(),))

    async def read_thread(self, board, thread, **_kw):
        self.calls.append(("read_thread", board, thread))
        if self.raise_on == "read_thread":
            raise RuntimeError("thread down")
        return _result(operation=sc.OP_READ)

    async def aclose(self):
        self.closed = True


def _substate(pid, status, reason="", detail=""):
    return caps.CapabilityState(
        capability_id=f"social_sources:{pid}", title=pid,
        actions=("search_social_sources",) if pid == "dvach" else (),
        tool_name="search_social_sources" if pid == "dvach" else "",
        status=status, reason_code=reason, detail=detail,
        declared=pid == "dvach")


def _cap(master=True, section=True, dvach="ready", dvach_reason=""):
    subs = []
    for pid in sg.SOCIAL_PLATFORMS:
        if pid == "dvach":
            subs.append(_substate("dvach", dvach, dvach_reason))
        else:
            subs.append(_substate(pid, caps.STATUS_UNSUPPORTED, "no_backend"))
    if not master:
        status, reason = caps.STATUS_DISABLED, "master_disabled"
    elif not section:
        status, reason = caps.STATUS_DISABLED, "section_disabled"
    elif dvach == "ready":
        status, reason = caps.STATUS_READY, ""
    else:
        status, reason = dvach, dvach_reason
    return caps.CapabilityState(
        capability_id="social_sources", title="Социальные источники",
        status=status, reason_code=reason, substates=tuple(subs))


@pytest.fixture
def gate_on(monkeypatch):
    async def _true(*_a, **_kw):
        return True
    monkeypatch.setattr(sg, "search_master_enabled", _true)
    monkeypatch.setattr(sg, "section_enabled", _true)


# ── Status ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_status_reports_per_platform_truth(gate_on, monkeypatch):
    monkeypatch.setattr(sb, "get_allowed_boards", lambda cache=None: ("ai",))
    monkeypatch.setattr(me, "query_events", AsyncMock(return_value=[]))
    status = await cp.control_plane_status(
        CHAT, db=object(), capability=_cap())
    assert status["ok"] is True
    assert status["master"] is True and status["section"] is True
    assert status["effective"]["status"] == caps.STATUS_READY
    by_id = {p["id"]: p for p in status["platforms"]}
    assert by_id["dvach"]["status"] == "ready"
    dvach_ops = {o["operation"]: o for o in by_id["dvach"]["operations"]}
    assert dvach_ops["browse"]["state"] == "ready"
    assert dvach_ops["read"]["state"] == "ready"
    assert dvach_ops["search"]["state"] == "unsupported"
    assert dvach_ops["search"]["reason"] == "no_native_search"
    assert dvach_ops["archive"]["reason"] == "no_native_archive"
    assert by_id["x"]["status"] == "unsupported"
    assert all(o["state"] == "unsupported"
               for o in by_id["x"]["operations"])
    assert status["dvach_boards"] == {
        "boards": ["ai"], "count": 1, "all_boards_allowed": False}
    # секретов/ключей в ответе нет
    assert "key" not in json.dumps(status).lower()


@pytest.mark.asyncio
async def test_status_master_off_is_disabled_not_ready(gate_on, monkeypatch):
    monkeypatch.setattr(sb, "get_allowed_boards", lambda cache=None: ())
    cap = _cap(master=False, dvach="disabled", dvach_reason="master_disabled")
    status = await cp.control_plane_status(CHAT, capability=cap)
    by_id = {p["id"]: p for p in status["platforms"]}
    assert by_id["dvach"]["status"] == "disabled"
    dvach_ops = {o["operation"]: o for o in by_id["dvach"]["operations"]}
    assert dvach_ops["browse"]["state"] == "disabled"
    assert dvach_ops["read"]["state"] == "disabled"


# ── Probe ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_probe_attempts_public_ops_and_does_not_disable(monkeypatch):
    _FakeAdapter.instances = []
    monkeypatch.setattr(dv, "DvachAdapter", _FakeAdapter)
    calls = {"n": 0}

    def _record(*_a, **_kw):
        calls["n"] += 1

    monkeypatch.setattr(caps, "record_outcome", _record)
    result = await cp.probe_platform("dvach", board="ai")
    assert result["ok"] is True
    ops = {o["operation"]: o for o in result["operations"]}
    assert ops["boards"]["status"] == "ok"
    assert ops["browse"]["status"] == "ok"
    assert ops["read"]["status"] == "ok"
    assert ops["search"]["status"] == "unsupported"
    assert ops["archive"]["status"] == "unsupported"
    adapter = _FakeAdapter.instances[-1]
    assert ("list_boards",) in adapter.calls
    assert adapter.calls[-1] == ("read_thread", "ai", "456")
    assert adapter.closed is True
    # Проба НЕ отключает источник: record_outcome не вызывается.
    assert calls["n"] == 0


@pytest.mark.asyncio
async def test_probe_failure_is_honest_and_keeps_state(monkeypatch):
    class _Broken(_FakeAdapter):
        async def list_boards(self, **_kw):
            raise RuntimeError("down")

    monkeypatch.setattr(dv, "DvachAdapter", _Broken)
    monkeypatch.setattr(caps, "record_outcome",
                        lambda *a, **k: pytest.fail("probe must not disable"))
    result = await cp.probe_platform("dvach")
    ops = {o["operation"]: o for o in result["operations"]}
    assert ops["boards"]["status"] == "error"
    assert result["ok"] is False
    assert result["status"] == "unavailable"


@pytest.mark.asyncio
async def test_probe_is_bounded_by_timeout(monkeypatch):
    monkeypatch.setattr(cp, "PROBE_BOARDS_TIMEOUT", 0.01)

    class _Slow(_FakeAdapter):
        async def list_boards(self, **_kw):
            await asyncio.sleep(0.2)
            return _result(operation=sc.OP_BROWSE)

    monkeypatch.setattr(dv, "DvachAdapter", _Slow)
    result = await cp.probe_platform("dvach")
    boards = next(o for o in result["operations"]
                  if o["operation"] == "boards")
    assert boards["status"] == "error"
    assert boards["error"]["code"] == "probe_timeout"


@pytest.mark.asyncio
async def test_probe_unknown_platform_is_unsupported_no_network(monkeypatch):
    def _no(*_a, **_kw):
        raise AssertionError("adapter must not be built")

    monkeypatch.setattr(dv, "DvachAdapter", _no)
    result = await cp.probe_platform("x")
    assert result["status"] == "unsupported"
    assert result["reason_code"] == "no_backend"
    assert result["operations"] == []


# ── Catalog / save ──────────────────────────────────────────────────────────

class _FakeCache:
    def __init__(self):
        self.value = None
        self.writes = []

    def get(self, key, default=None):
        return self.value if self.value is not None else default

    async def set(self, key, value, category):
        self.writes.append((key, value, category))
        self.value = value


@pytest.mark.asyncio
async def test_catalog_marks_allowed(monkeypatch):
    monkeypatch.setattr(dv, "DvachAdapter", _FakeAdapter)
    cache = _FakeCache()
    cache.value = {"boards": ["ai"]}
    catalog = await cp.board_catalog(cache=cache)
    assert catalog["ok"] is True
    by_id = {b["id"]: b for b in catalog["boards"]}
    assert by_id["ai"]["allowed"] is True
    assert by_id["b"]["allowed"] is False


@pytest.mark.asyncio
async def test_save_rejects_unknown_without_overwriting(monkeypatch):
    monkeypatch.setattr(dv, "DvachAdapter", _FakeAdapter)
    cache = _FakeCache()
    cache.value = {"boards": ["ai"]}
    result = await cp.save_boards(cache, ["ai", "nope"])
    assert result["ok"] is False
    assert result["boards"] == ["ai"]
    assert result["rejected"][0]["id"] == "nope"
    assert cache.writes == []      # прежнее значение не тронуто


@pytest.mark.asyncio
async def test_save_accepts_and_persists(monkeypatch):
    monkeypatch.setattr(dv, "DvachAdapter", _FakeAdapter)
    cache = _FakeCache()
    result = await cp.save_boards(cache, ["AI", "b", "ai"])
    assert result["ok"] is True
    assert result["boards"] == ["ai", "b"]
    assert result["all_boards_allowed"] is False
    assert cache.writes and cache.writes[0][0] == sb.DVACH_BOARDS_KEY


@pytest.mark.asyncio
async def test_save_preserves_existing_board_absent_from_catalog(monkeypatch):
    monkeypatch.setattr(dv, "DvachAdapter", _FakeAdapter)
    cache = _FakeCache()
    cache.value = {"boards": ["ai", "gone"]}
    result = await cp.save_boards(cache, ["ai", "gone"])
    assert result["ok"] is True
    assert result["boards"] == ["ai", "gone"]
    assert cache.writes


@pytest.mark.asyncio
async def test_save_empty_clears_restriction(monkeypatch):
    monkeypatch.setattr(dv, "DvachAdapter", _FakeAdapter)
    cache = _FakeCache()
    cache.value = {"boards": ["ai"]}
    result = await cp.save_boards(cache, [])
    assert result["ok"] is True
    assert result["all_boards_allowed"] is True
    assert cache.value == {"boards": []}


# ── Tool handler: allowed boards + mca_events ───────────────────────────────

@pytest.fixture
def tool_on(monkeypatch):
    _FakeAdapter.instances = []
    monkeypatch.setattr(dv, "DvachAdapter", _FakeAdapter)

    async def _true(*_a, **_kw):
        return True

    monkeypatch.setattr(sg, "social_sources_enabled_for_chat", _true)
    return _FakeAdapter


def _tool_context():
    return ToolContext(CHAT, "q")


async def _dispatch(arguments):
    router = ToolRouter(ToolDeps(search=AsyncMock(), memory=object()))
    return json.loads(await router.dispatch(TOOL, arguments, _tool_context()))


@pytest.mark.asyncio
async def test_tool_blocks_board_outside_allowlist_without_network(
        tool_on, monkeypatch):
    monkeypatch.setattr(sb, "get_allowed_boards", lambda cache=None: ("b",))
    out = await _dispatch({"platform": "dvach", "operation": "read",
                          "board": "ai", "thread": "123"})
    assert out["status"] == "unsupported"
    assert out["reason"] == "board_not_allowed"
    assert _FakeAdapter.instances == []      # сети/адаптера не было


@pytest.mark.asyncio
async def test_tool_allows_when_allowlist_empty(tool_on, monkeypatch):
    monkeypatch.setattr(sb, "get_allowed_boards", lambda cache=None: ())
    out = await _dispatch({"platform": "dvach", "operation": "read",
                          "board": "ai", "thread": "123"})
    assert out["status"] == "ok"
    assert _FakeAdapter.instances[-1].calls == [("read_thread", "ai", "123")]


@pytest.mark.asyncio
async def test_tool_emits_outcome_into_existing_mca_events(tool_on, monkeypatch):
    captured = []

    def _emit(event_name, **fields):
        captured.append((event_name, fields))
        return None

    monkeypatch.setattr(me, "emit_mca_event", _emit)
    out = await _dispatch({"platform": "dvach", "operation": "read",
                          "board": "ai", "thread": "123"})
    assert out["status"] == "ok"
    social = [item for item in captured
              if item[0] == "social_source_outcome"]
    assert social, captured
    name, fields = social[-1]
    assert fields["component"] == "social_sources"
    assert fields["status"] == "ok"
    assert fields["outcome"] == "success"
    refs = fields["source_ref_json"]
    assert refs == {"platform": "dvach", "operation": "read"}
    # никаких текстов/URL/секретов в событии
    assert "пост" not in json.dumps(fields, ensure_ascii=False)


def test_outcome_fields_mapping():
    assert cp.outcome_fields({"status": "ok"})["outcome"] == "success"
    disabled = cp.outcome_fields({"status": "disabled", "reason": "disabled"})
    assert disabled["outcome"] == "skipped"
    assert disabled["reason_code"] == "module_off"
    unsupported = cp.outcome_fields({"status": "unsupported",
                                     "reason": "no_native_search"})
    assert unsupported["outcome"] == "skipped"
    assert unsupported["reason_code"] == "no_native_search"
    invalid = cp.outcome_fields({"status": "error",
                                 "reason": "invalid_arguments"})
    assert invalid["outcome"] == "skipped"
    failed = cp.outcome_fields({"status": "error", "reason": "not_found"})
    assert failed["outcome"] == "failed"
    assert failed["reason_code"] == "provider_unavailable"


# ── API (router only; RBAC enforced by _require_global_admin) ──────────────

class _ApiCache:
    def __init__(self):
        self.pg_available = True
        self.value = {"boards": []}

    def get(self, key, default=None):
        return self.value if self.value is not None else default

    async def set(self, key, value, category):
        self.value = value


@pytest.fixture
def api(monkeypatch):
    from aiogram.utils.web_app import WebAppUser
    from web.api import social_sources as module
    from web.api.deps import get_tma_user

    monkeypatch.setattr("web.api.memory_agi.user_is_global_admin",
                        lambda cache, tid: True)
    app = FastAPI()
    app.state.cache = _ApiCache()
    app.include_router(module.social_sources_router, prefix="/api")
    app.dependency_overrides[get_tma_user] = lambda: WebAppUser(
        id=5885953495, first_name="A")
    module.reset_social_probe_rate_limit()
    with TestClient(app) as client:
        client.app_ = app
        yield client
    module.reset_social_probe_rate_limit()


def test_api_status_requires_global_admin(api, monkeypatch):
    monkeypatch.setattr("web.api.memory_agi.user_is_global_admin",
                        lambda cache, tid: False)
    monkeypatch.setattr("web.api.memory_agi.settings",
                        type("S", (), {"ADMIN_USER_ID": -1})())
    resp = api.get("/api/search/social")
    assert resp.status_code == 403


def test_api_status_shape(api, monkeypatch):
    async def _status(*_a, **_kw):
        return {"ok": True, "platforms": [], "outcomes": []}

    monkeypatch.setattr(cp, "control_plane_status", _status)
    resp = api.get("/api/search/social")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_api_probe_unknown_platform_422(api):
    resp = api.post("/api/search/social/probe", json={"platform": "x"})
    assert resp.status_code == 422


def test_api_probe_rejects_unknown_field(api):
    resp = api.post("/api/search/social/probe",
                    json={"platform": "dvach", "command": "ls"})
    assert resp.status_code == 422


def test_api_save_boards_rejects_unknown_field(api):
    resp = api.put("/api/search/social/dvach/boards",
                   json={"boards": ["ai"], "evil": 1})
    assert resp.status_code == 422


def test_api_probe_always_200_and_rate_limited(api, monkeypatch):
    async def _probe(platform, **_kw):
        return {"ok": True, "platform": platform, "operations": []}

    monkeypatch.setattr(cp, "probe_platform", _probe)
    first = api.post("/api/search/social/probe", json={"platform": "dvach"})
    assert first.status_code == 200
    assert first.json()["platform"] == "dvach"
    second = api.post("/api/search/social/probe", json={"platform": "dvach"})
    assert second.status_code == 429


def test_api_boards_get(api, monkeypatch):
    async def _catalog(**_kw):
        return {"ok": True, "count": 1, "boards": [{"id": "ai"}],
                "allowed": [], "all_boards_allowed": True}

    monkeypatch.setattr(cp, "board_catalog", _catalog)
    resp = api.get("/api/search/social/boards")
    assert resp.status_code == 200
    assert resp.json()["boards"][0]["id"] == "ai"


def test_api_save_boards_success_and_reject(api, monkeypatch):
    async def _ok(cache, ids, **_kw):
        return {"ok": True, "boards": list(ids), "rejected": [],
                "all_boards_allowed": not ids}

    monkeypatch.setattr(cp, "save_boards", _ok)
    resp = api.put("/api/search/social/dvach/boards",
                   json={"boards": ["ai"]})
    assert resp.status_code == 200
    assert resp.json()["boards"] == ["ai"]

    async def _reject(cache, ids, **_kw):
        return {"ok": False, "boards": [], "rejected": [
            {"id": "nope", "reason": "unknown_board"}]}

    monkeypatch.setattr(cp, "save_boards", _reject)
    resp = api.put("/api/search/social/dvach/boards",
                   json={"boards": ["nope"]})
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "invalid_boards"


def test_api_save_boards_catalog_unavailable_503(api, monkeypatch):
    async def _fail(cache, ids, **_kw):
        raise cp.CatalogUnavailable("down")

    monkeypatch.setattr(cp, "save_boards", _fail)
    resp = api.put("/api/search/social/dvach/boards", json={"boards": ["ai"]})
    assert resp.status_code == 503
