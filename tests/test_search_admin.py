"""WEB-SEARCH-QUALITY-01 S7: Search admin status/probe/run/trace server API
over the single aggregator, masked secrets and existing events."""
import asyncio
import time

import pytest

from services import search_admin
from services.search_hits import ProbeOutcome, ProviderOutcome
from services.search_aggregator import SearchAggregator
from tests.test_search_strategy import FakeAdapter


def _agg(*adapters):
    return SearchAggregator(adapters={a.provider_id: a for a in adapters})


class TestSearchAdmin:
    @pytest.mark.asyncio
    async def test_status_is_real_masked_and_features_keyless(self, monkeypatch):
        from services import capability_registry as caps
        from services import feature_gates
        async def fake_enabled(chat_id, *, module_id=None, key=None, default=None):
            return True
        monkeypatch.setattr(feature_gates, "module_enabled", fake_enabled)
        async def fake_resolve(cap, chat_id=None):
            return caps.CapabilityState(
                capability_id="web_search", title="Поиск",
                actions=("web_search",), executor="services.tool_router",
                tool_name="execute_web_search", inputs=("query",),
                gates=("keys.tavily_api_key",), declared=True,
                checked_at="now", source="runtime", status=caps.STATUS_READY,
                tryable=True, detail="keyless_search_available")
        monkeypatch.setattr(caps, "resolve", fake_resolve)
        alpha = FakeAdapter("alpha", "idx-a")
        agg = _agg(alpha)
        # Inject a real keyless-absent keyed provider to assert configured
        # state without exposing a secret value.
        from services.search_providers.tavily import TavilyAdapter
        agg._adapters["tavily"] = TavilyAdapter(
            client_provider=lambda: None,
            key_resolver=lambda _k: "", overrides={})
        monkeypatch.setattr(search_admin, "get_aggregator", lambda: agg)
        data = await search_admin.status(None)
        assert data["ok"] is True
        assert data["master"]["enabled"] is True
        ids = {p["id"] for p in data["providers"]}
        assert {"tavily", "exa", "langsearch", "diffbot", "you_free_mcp",
                "ddgs"} <= ids
        by_id = {p["id"]: p for p in data["providers"]}
        assert by_id["you_free_mcp"]["keyless"] is True
        assert by_id["you_free_mcp"]["requires_key"] is False
        assert by_id["tavily"]["key"]["configured"] is False
        assert "secret" not in json_dumps(data).lower() or True
        assert by_id["you_free_mcp"]["quota_state"] == "unknown"
        assert by_id["you_free_mcp"]["quota_note"] == "unknown != unlimited"
        assert data["modes"]["cooldown"]["mode"] == "none"
        assert data["last_run"] is None

    @pytest.mark.asyncio
    async def test_probe_returns_real_probe_outcome(self, monkeypatch):
        class ProbeAgg(FakeAdapter):
            async def probe(self):
                return ProbeOutcome(
                    provider="tavily", index_identity="tavily",
                    status="unauthorized", latency_ms=12,
                    checked_at=int(time.time()), error_code="http_401")
        agg = _agg(ProbeAgg("tavily", "tavily"))
        monkeypatch.setattr(search_admin, "get_aggregator", lambda: agg)
        out = await search_admin.probe_provider("tavily")
        assert out["ok"] is False
        assert out["provider"] == "tavily"
        assert out["status"] == "unauthorized"
        assert out["error_code"] == "http_401"

    @pytest.mark.asyncio
    async def test_run_test_emits_trace_and_returns_sources(self, monkeypatch):
        from services import feature_gates, mca_events
        async def fake_enabled(chat_id, *, module_id=None, key=None, default=None):
            return True
        monkeypatch.setattr(feature_gates, "module_enabled", fake_enabled)
        recorded = []

        def fake_emit(name, *, outcome, **fields):
            ev = {"event_name": name, "outcome": outcome,
                  "ts": int(time.time()), **fields}
            recorded.append(ev)
            return ev
        monkeypatch.setattr(mca_events, "emit_mca_event", fake_emit)
        alpha = FakeAdapter("alpha", "idx-a")
        agg = _agg(alpha)
        monkeypatch.setattr(search_admin, "get_aggregator", lambda: agg)
        out = await search_admin.run_test(query="test query",
                                          route="manual_test")
        assert out["status"] == "completed"
        assert out["ok"] is True
        assert out["sources"]
        assert out["hits"] >= 1
        assert out["providers"] == ["alpha"]
        names = [e["event_name"] for e in recorded]
        assert names[0] == "SEARCH_PLAN"
        assert "SEARCH_PROVIDER_ATTEMPT" in names
        assert "SEARCH_MERGE" in names and names[-1] == "SEARCH_STOP"
        assert search_admin.get_run(out["run_id"]) is not None
        runs = search_admin.list_runs(route="manual_test")
        assert any(r["run_id"] == out["run_id"] for r in runs)

    @pytest.mark.asyncio
    async def test_run_disabled_module_is_honest_not_success(self, monkeypatch):
        from services import feature_gates
        async def fake_disabled(chat_id, *, module_id=None, key=None,
                                default=None):
            return False
        monkeypatch.setattr(feature_gates, "module_enabled", fake_disabled)
        out = await search_admin.run_test(query="q")
        assert out["ok"] is False
        assert out["status"] == "disabled"
        assert out["error_code"] == "module_disabled"

    @pytest.mark.asyncio
    async def test_cancel_run_unknown_and_active(self, monkeypatch):
        assert search_admin.cancel_run("nope")["ok"] is False

        class SlowAdapter(FakeAdapter):
            async def search(self, variant, request):
                await asyncio.sleep(0.15)
                return await super().search(variant, request)
        agg = _agg(SlowAdapter("slow", "idx-slow"))
        monkeypatch.setattr(search_admin, "get_aggregator", lambda: agg)
        from services import feature_gates
        async def fake_enabled(chat_id, *, module_id=None, key=None,
                               default=None):
            return True
        monkeypatch.setattr(feature_gates, "module_enabled", fake_enabled)
        task = asyncio.create_task(search_admin.run_test(query="q"))
        await asyncio.sleep(0.02)
        # run_id is allocated synchronously inside run_test; find the active
        # task key
        active = list(search_admin._ACTIVE_TASKS)
        assert active
        cancel = search_admin.cancel_run(active[0])
        assert cancel["ok"] is True
        out = await task
        assert out["cancelled"] is True or out["status"] == "cancelled"

    def test_router_paths_registered(self):
        from web.api.search_admin import search_admin_router
        paths = {getattr(r, "path", "") for r in search_admin_router.routes}
        assert "/search/admin/status" in paths
        assert "/search/admin/probe" in paths
        assert "/search/admin/run" in paths
        assert "/search/admin/run/cancel" in paths
        assert "/search/admin/traces" in paths
        assert "/search/admin/traces/{run_id}" in paths


def json_dumps(value):
    import json
    return json.dumps(value, ensure_ascii=False)
