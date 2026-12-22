"""R04-04 API: LfDR check route, сброс к наследованию, права и секреты."""
import hashlib
import hmac
import json
import time
import types
import urllib.parse

import pytest
from fastapi.testclient import TestClient

from services import mca_random_source as mrs
from services.config_cache import ConfigCache
from web.api import deps as deps_mod
from web.app import create_app

TEST_TOKEN = "123456:TEST_TOKEN_FOR_R04_04"
ADMIN_ID = 5885953495
MODERATOR_ID = 1313107079
ORDER = mrs.SETTING_FALLBACK_ORDER
PRIMARY = mrs.SETTING_PRIMARY_PROVIDER
FB = mrs.SETTING_PROVIDER_FALLBACK_ENABLED

_ROLE_ROWS = [
    {"role_name": "admin", "permissions": {"wildcard": True},
     "is_custom": False},
    {"role_name": "moderator",
     "permissions": {"sections": ["limits"]}, "is_custom": False},
]
_ADMIN_ROWS = [
    {"telegram_id": ADMIN_ID, "role_name": "admin",
     "added_by": None, "created_at": "2026-08-30T00:00:00+00:00"},
    {"telegram_id": MODERATOR_ID, "role_name": "moderator",
     "added_by": ADMIN_ID, "created_at": None},
]


def make_init_data(user_id):
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHr0404",
        "user": json.dumps({"id": user_id, "first_name": "A",
                            "username": "u"}, separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TEST_TOKEN.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + f"&hash={calc}"


def _hdr(user_id=ADMIN_ID):
    return {"X-Telegram-Init-Data": make_init_data(user_id)}


class _FakeConn:
    def __init__(self, settings_rows=()):
        self._settings_rows = list(settings_rows)

    async def execute(self, sql, *args):
        return "INSERT 0 1"

    async def fetchrow(self, sql, *args):
        return None

    async def fetch(self, sql, *args):
        if "bot_settings" in sql:
            return self._settings_rows
        if "bot_roles" in sql:
            return _ROLE_ROWS
        if "bot_admins" in sql:
            return _ADMIN_ROWS
        return []

    def transaction(self):
        class _Tx:
            async def __aenter__(self_inner):
                return self

            async def __aexit__(self_inner, *exc):
                return False

        return _Tx()


class _FakePool:
    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        class _CM:
            async def __aenter__(self_inner):
                return self._conn

            async def __aexit__(self_inner, *exc):
                return False

        return _CM()

    async def close(self):
        pass


class _FakePg:
    def __init__(self, conn):
        self._pool = _FakePool(conn)

    @property
    def pool(self):
        return self._pool

    async def connect(self):
        pass

    async def init(self, seed_settings=True):
        pass


@pytest.fixture
def api_env(monkeypatch, tmp_path):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    monkeypatch.setattr(
        "services.info_service.settings",
        types.SimpleNamespace(INFO_TEXT_FILE=str(tmp_path / "info.md"),
                              ADMIN_USER_ID=ADMIN_ID))
    conn = _FakeConn(settings_rows=[
        {"key": ORDER, "value": "[]", "category": "memory",
         "updated_at": None},
        {"key": "keys.random_ibm_api_key",
         "value": "super-secret-ibm-key-123456", "category": "keys",
         "updated_at": None},
    ])
    cache = ConfigCache(pg=_FakePg(conn), retry_attempts=1, retry_delay=0)
    app = create_app(cache)
    with TestClient(app) as client:
        client.cache = cache
        yield client


class FakeLfdrHttp:
    def __init__(self, response=None):
        self.calls = []
        self.response = response or (
            200, {}, json.dumps({"length": 1, "qrn": "5e"}))

    async def __call__(self, url, headers, params, timeout):
        self.calls.append((url, headers, params))
        status, hdrs, text = self.response
        return mrs._HttpResponse(status=status, headers=hdrs, text=text)


def test_lfdr_check_route_rbac_and_valid_sample(api_env, monkeypatch):
    http = FakeLfdrHttp()
    svc = mrs.RandomSourceService(None, auto_refill=False)
    svc.set_lfdr_client(mrs.LfdrClient(http_get=http, min_interval=0.0,
                                       clock=lambda: time.monotonic()))
    monkeypatch.setattr(mrs, "_service", svc)
    resp = api_env.post("/api/random/test", headers=_hdr(MODERATOR_ID),
                        json={"provider": "lfdr"})
    assert resp.status_code == 403
    resp = api_env.post("/api/random/test", headers=_hdr(),
                        json={"provider": "lfdr"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["healthy"] is True
    assert body["provider"] == "lfdr"
    assert body["requires_key"] is False
    assert body["deposited"] is False
    assert body["length"] == 1
    assert body["latency_ms"] is not None
    assert http.calls and http.calls[0][0] == mrs.LFDR_ENDPOINT
    assert http.calls[0][1] == {}       # без заголовков авторизации
    assert "qrn" not in resp.text


def test_lfdr_check_empty_body_is_error_and_retry_works(api_env, monkeypatch):
    http = FakeLfdrHttp(response=(200, {}, ""))
    svc = mrs.RandomSourceService(None, auto_refill=False)
    svc.set_lfdr_client(mrs.LfdrClient(http_get=http, min_interval=0.0,
                                       clock=lambda: time.monotonic()))
    monkeypatch.setattr(mrs, "_service", svc)
    resp = api_env.post("/api/random/test", headers=_hdr(),
                        json={"provider": "lfdr"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["healthy"] is False
    assert body["blocker"] == "validation_failed"
    # Повтор после успешного ответа работает (клиент подменён в адаптере).
    svc.set_lfdr_client(mrs.LfdrClient(
        http_get=FakeLfdrHttp(), min_interval=0.0,
        clock=lambda: time.monotonic()))
    svc._lfdr_check_recent.clear()
    resp2 = api_env.post("/api/random/test", headers=_hdr(),
                         json={"provider": "lfdr"})
    assert resp2.status_code == 200 and resp2.json()["healthy"] is True


def test_global_reset_to_inheritance_and_unrelated_save(api_env):
    c = api_env.cache
    assert c.get(ORDER, None) == []           # явный пустой список сохранён
    # Сброс к наследованию (удаление строки → заводской порядок).
    resp = api_env.post("/api/config", headers=_hdr(),
                        json={"items": [{"key": ORDER, "value": None,
                                         "mode": "inherit"}]})
    assert resp.status_code == 200, resp.text
    assert ORDER in resp.json().get("inherit", [])
    assert c.get(ORDER, None) is None
    # Явный порядок сохраняется и не теряется при записи посторонней настройки.
    resp = api_env.post("/api/config", headers=_hdr(),
                        json={"items": [{"key": ORDER,
                                         "value": ["lfdr", "anu"]}]})
    assert resp.status_code == 200, resp.text
    assert c.get(ORDER, None) == ["lfdr", "anu"]
    resp = api_env.post(
        "/api/config", headers=_hdr(),
        json={"items": [{"key": "memory.random_exploration_probability",
                         "value": 0.05, "per_chat": False}]})
    assert resp.status_code == 200, resp.text
    assert c.get(ORDER, None) == ["lfdr", "anu"]
    # Сброс primary/тумблера — тот же путь; чужой ключ с inherit → 422.
    resp = api_env.post(
        "/api/config", headers=_hdr(),
        json={"items": [{"key": PRIMARY, "value": "lfdr"}]})
    assert resp.status_code == 422   # primary внутри сохранённого резерва
    resp = api_env.post(
        "/api/config", headers=_hdr(),
        json={"items": [{"key": ORDER, "value": ["lfdr"]},
                        {"key": PRIMARY, "value": "anu"}]})
    assert resp.status_code == 200, resp.text
    resp = api_env.post("/api/config", headers=_hdr(),
                        json={"items": [{"key": PRIMARY, "value": None,
                                         "mode": "inherit"}]})
    assert resp.status_code == 200, resp.text
    assert c.get(PRIMARY, None) is None
    resp = api_env.post(
        "/api/config", headers=_hdr(),
        json={"items": [{"key": "memory.random_exploration_probability",
                         "value": None, "mode": "inherit"}]})
    assert resp.status_code == 422


def test_reset_requires_permission_and_secrets_not_exposed(api_env):
    resp = api_env.post("/api/config", headers=_hdr(MODERATOR_ID),
                        json={"items": [{"key": ORDER, "value": None,
                                         "mode": "inherit"}]})
    assert resp.status_code in (403, 422)
    if resp.status_code == 422:
        # Права проверяются до/вместе с ключом; для глобального админа ок.
        assert "наследован" in resp.text or "права" in resp.text
    # Секрет не возвращается сырым ни админу, ни другому пользователю.
    cfg = api_env.get("/api/config", headers=_hdr())
    assert cfg.status_code == 200
    assert "super-secret-ibm-key-123456" not in cfg.text
    item = next((i for i in cfg.json()["items"]
                 if i["key"] == "keys.random_ibm_api_key"), None)
    if item is not None:
        assert isinstance(item["value"], dict)
        assert item["value"].get("configured") is True


def test_q10_fallback_empty_semantics_off_preservation_and_permissions(
        api_env):
    """R05B §3.2/Q10: пустой сохранённый список принимается как автоматический
    порядок при включённом резерве; явный OFF сохраняет порядок; ручной
    невалидный ввод отклоняется; права на изменение сохранены."""
    c = api_env.cache
    # Сервер принимает [] (это не «без резерва», а автоматический порядок).
    resp = api_env.post("/api/config", headers=_hdr(),
                        json={"items": [{"key": ORDER, "value": []}]})
    assert resp.status_code == 200, resp.text
    assert c.get(ORDER, None) == []
    # OFF + ручной порядок пишутся одним батчем; порядок не теряется.
    resp = api_env.post(
        "/api/config", headers=_hdr(),
        json={"items": [
            {"key": FB, "value": False},
            {"key": ORDER, "value": ["lfdr", "anu"]},
        ]})
    assert resp.status_code == 200, resp.text
    assert c.get(FB, None) is False
    assert c.get(ORDER, None) == ["lfdr", "anu"]
    # Повреждённые/недопустимые списки отклоняются без изменения сохранённого.
    for bad in (["anu", "anu"], ["lizaonair"], "not-json"):
        resp = api_env.post("/api/config", headers=_hdr(),
                            json={"items": [{"key": ORDER, "value": bad}]})
        assert resp.status_code == 422, (bad, resp.text)
    assert c.get(ORDER, None) == ["lfdr", "anu"]
    # Сброс к наследованию — только глобальный администратор.
    resp = api_env.post("/api/config", headers=_hdr(MODERATOR_ID),
                        json={"items": [{"key": ORDER, "value": None,
                                         "mode": "inherit"}]})
    assert resp.status_code in (403, 422)
    assert c.get(ORDER, None) == ["lfdr", "anu"]


def test_status_summary_includes_random_without_heavy_snapshots(api_env):
    """Random settings cold-start path: /api/status/summary carries the
    lightweight random snapshot; heavy snapshots/probes are skipped."""
    from services.status_service import status as status_svc

    async def fake_random_snapshot(**kwargs):
        return {"enabled": True, "available": True,
                "selected_source": "quantum", "marker": "summary-random",
                "captured_kwargs": {"chat_id": kwargs.get("chat_id"),
                                    "lightweight": kwargs.get("lightweight")}}

    async def boom(*a, **k):
        raise AssertionError("heavy/probe path must not run in summary")

    saved = {name: getattr(status_svc, name) for name in (
        "llm_registry", "random_source_snapshot", "_quantum_snapshot",
        "experience_snapshot", "intent_snapshot", "permsoc_telemetry")}
    status_svc.llm_registry = lambda: []
    status_svc.random_source_snapshot = fake_random_snapshot
    status_svc._quantum_snapshot = boom
    status_svc.experience_snapshot = boom
    status_svc.intent_snapshot = boom
    status_svc.permsoc_telemetry = boom
    try:
        resp = api_env.get("/api/status/summary", headers=_hdr())
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["projection"] == "summary"
        assert body["random"]["marker"] == "summary-random"
        assert body["random"]["captured_kwargs"]["chat_id"] is None
        assert body["random"]["captured_kwargs"]["lightweight"] is True
        for key in ("quantum", "experience", "intents"):
            assert body[key] is None
        assert body["permsoc"]["pending"] is True
        assert body["uptime"]["buckets"] == []
    finally:
        for name, value in saved.items():
            setattr(status_svc, name, value)
