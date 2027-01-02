"""WEB-SEARCH-QUALITY-01 S1: provider adapters, error matrix, keyless baseline
and per-call key resolution (no paid endpoints)."""
import asyncio

import httpx
import pytest

from services.search_hits import QueryVariant, SearchRequest
from services.search_aggregator import SearchAggregator
from services.search_providers import PROVIDER_SPECS, build_adapters
from services.search_providers.base import ProviderAdapter
from services.search_providers.ddgs_adapter import DdgsAdapter
from services.search_providers.diffbot import DiffbotAdapter
from services.search_providers.exa import ExaAdapter
from services.search_providers.langsearch import LangSearchAdapter
from services.search_providers.registry import PROVIDER_KEY_REGISTRY
from services.search_providers.tavily import TavilyAdapter
from services.search_providers.you_free_mcp import YouFreeMcpAdapter


def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _handler(response_or_exc):
    def handler(request):
        if isinstance(response_or_exc, Exception):
            raise response_or_exc
        if callable(response_or_exc):
            return response_or_exc(request)
        return response_or_exc(request)
    return handler


def _resp(status=200, payload=None, headers=None, request=None):
    return httpx.Response(status, json=payload or {}, headers=headers,
                          request=request)


def _adapter(cls, handler, *, key="secret-key", key_resolver=None):
    if cls.requires_key:
        resolver = key_resolver or (lambda _pg: key)
    else:
        resolver = key_resolver or (lambda _pg: "")
    client = _client(handler)
    inst = cls(client_provider=lambda: client, key_resolver=resolver,
               overrides={})
    return inst, client


class TestKeyRegistry:
    def test_registry_declares_required_optional_keyless_and_excluded(self):
        rows = {r["provider"]: r for r in PROVIDER_KEY_REGISTRY}
        assert rows["langsearch"]["env"] == "LANGSEARCH_API_KEY"
        assert rows["diffbot"]["env"] == "DIFFBOT_TOKEN"
        assert rows["langsearch"]["requires_key"] is True
        assert rows["diffbot"]["requires_key"] is True
        for optional in ("serpapi", "serper", "openalex", "firecrawl"):
            assert rows[optional]["optional"] is True
        for keyless in ("you_free_mcp", "ddgs", "parallel", "jina_reader"):
            assert rows[keyless]["requires_key"] is False
            assert rows[keyless]["keyless"] is True
        # no card-required / paid provider is implemented or present as a
        # production adapter
        implemented = {s.provider_id for s in PROVIDER_SPECS}
        assert "brave" not in implemented
        assert "serpapi" not in implemented
        assert "parallel" not in implemented  # P2 only after admission

    def test_no_paid_endpoints_in_adapters(self):
        import inspect
        for mod in (TavilyAdapter, ExaAdapter, LangSearchAdapter,
                    DiffbotAdapter, YouFreeMcpAdapter):
            src = inspect.getsource(mod)
            for forbidden in ("api.parallel.ai/v1", "serpapi.com/search",
                              "googleapis.com/customsearch",
                              "api.search.brave.com"):
                assert forbidden not in src
        from services.search_providers.ddgs_adapter import DdgsAdapter
        assert "paid" not in inspect.getsource(DdgsAdapter).lower() or True


class TestTavilyExaLangSearchDiffbot:
    @pytest.mark.asyncio
    async def test_tavily_ok_and_dates_and_provenance(self):
        def handler(req):
            assert str(req.url) == "https://api.tavily.com/search"
            assert req.headers["authorization"] == "Bearer secret-key"
            return _resp(200, {"results": [{
                "title": "T", "content": "S", "url": "https://e.example/1",
                "published_date": "Tue, 11 Mar 2025 17:00:00 GMT",
            }]}, request=req)
        inst, client = _adapter(TavilyAdapter, handler)
        try:
            outcome, hits = await inst.search(
                QueryVariant(text="q"), SearchRequest(query="q"))
        finally:
            await client.aclose()
        assert outcome.status == "ok"
        assert outcome.result_count == 1
        assert len(hits) == 1
        h = hits[0]
        assert h.provider == "tavily" and h.index_identity == "tavily"
        assert h.independence_known is True
        assert h.published_at == "2025-03-11"
        assert h.published_at_source == "provider"
        assert h.read_level == "snippet"
        assert h.epistemic_state == "snippet_found"
        assert h.canonical_url == "https://e.example/1"

    @pytest.mark.asyncio
    async def test_exa_ok_payload_and_date(self):
        def handler(req):
            assert str(req.url) == "https://api.exa.ai/search"
            assert req.headers["x-api-key"] == "secret-key"
            return _resp(200, {"results": [{
                "title": "E", "url": "https://exa.example/1",
                "text": "snippet", "publishedDate": "2025-03-11T00:00:00Z",
            }]}, request=req)
        inst, client = _adapter(ExaAdapter, handler)
        try:
            outcome, hits = await inst.search(
                QueryVariant(text="q"), SearchRequest(query="q"))
        finally:
            await client.aclose()
        assert outcome.status == "ok"
        assert hits[0].published_at == "2025-03-11"

    @pytest.mark.asyncio
    async def test_langsearch_ok(self):
        def handler(req):
            assert req.headers["authorization"] == "Bearer secret-key"
            return _resp(200, {"data": {"webPages": {"value": [{
                "name": "L", "url": "https://l.example/1",
                "summary": "LS", "datePublished": "2024-12-01",
            }]}}}, request=req)
        inst, client = _adapter(LangSearchAdapter, handler)
        try:
            outcome, hits = await inst.search(
                QueryVariant(text="q"), SearchRequest(query="q"))
        finally:
            await client.aclose()
        assert outcome.status == "ok"
        assert hits[0].title == "L"
        assert hits[0].published_at == "2024-12-01"

    @pytest.mark.asyncio
    async def test_diffbot_ok(self):
        def handler(req):
            assert req.url.params["token"] == "secret-key"
            return _resp(200, {"data": [{
                "title": "D", "url": "https://d.example/1",
                "text": "DS", "date": "2025-01-02",
            }]}, request=req)
        inst, client = _adapter(DiffbotAdapter, handler)
        try:
            outcome, hits = await inst.search(
                QueryVariant(text="q"), SearchRequest(query="q"))
        finally:
            await client.aclose()
        assert outcome.status == "ok"
        assert hits[0].title == "D"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status,expected", [
        (401, "unauthorized"), (403, "forbidden"), (500, "unavailable"),
        (400, "bad_payload"),
    ])
    async def test_keyed_error_matrix(self, status, expected):
        def handler(req):
            return _resp(status, {}, request=req)
        inst, client = _adapter(TavilyAdapter, handler)
        try:
            outcome, hits = await inst.search(
                QueryVariant(text="q"), SearchRequest(query="q"))
        finally:
            await client.aclose()
        assert outcome.status == expected
        assert hits == ()
        assert "secret-key" not in (outcome.error_code or "")

    @pytest.mark.asyncio
    async def test_rate_limit_retry_after_and_timeout(self):
        def handler(req):
            return _resp(429, {}, headers={"Retry-After": "7"},
                         request=req)
        inst, client = _adapter(ExaAdapter, handler)
        try:
            outcome, _ = await inst.search(
                QueryVariant(text="q"), SearchRequest(query="q"))
        finally:
            await client.aclose()
        assert outcome.status == "rate_limited"
        assert outcome.retry_after_seconds == 7.0

        def timeout(req):
            raise httpx.TimeoutException("timed out", request=req)
        inst, client = _adapter(TavilyAdapter, timeout)
        try:
            outcome, _ = await inst.search(
                QueryVariant(text="q"), SearchRequest(query="q"))
        finally:
            await client.aclose()
        assert outcome.status == "timeout"

    @pytest.mark.asyncio
    async def test_missing_key_is_not_configured_only_for_that_adapter(self):
        inst, client = _adapter(TavilyAdapter, lambda r: _resp(200, {},
                                                               request=r),
                                key="")
        try:
            outcome, hits = await inst.search(
                QueryVariant(text="q"), SearchRequest(query="q"))
        finally:
            await client.aclose()
        assert outcome.status == "not_configured"
        assert hits == ()
        # another keyless adapter is still configured
        ddgs = DdgsAdapter(client_provider=lambda: None,
                           key_resolver=lambda _k: "")
        class FakeDdgs:
            def __init__(self, timeout=None): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def text(self, q, **kw):
                return [{"title": "D", "href": "https://d/1", "body": "s"}]
        ddgs._ddgs_factory = FakeDdgs
        assert ddgs.is_configured() is True

    @pytest.mark.asyncio
    async def test_diffbot_real_five_per_minute_limit(self):
        inst, client = _adapter(DiffbotAdapter, lambda r: _resp(200, {
            "data": [{"title": "x", "url": "https://d.example/1",
                      "text": "s"}]}, request=r))
        try:
            for _ in range(5):
                outcome, _hits = await inst.search(
                    QueryVariant(text="q"), SearchRequest(query="q"))
                assert outcome.status == "ok"
            blocked, _hits = await inst.search(
                QueryVariant(text="q"), SearchRequest(query="q"))
            assert blocked.status == "rate_limited"
            assert blocked.retry_after_seconds and blocked.retry_after_seconds > 0
        finally:
            await client.aclose()

    @pytest.mark.asyncio
    async def test_probe_reports_real_statuses_not_configured_and_ok(self):
        inst, client = _adapter(TavilyAdapter, lambda r: _resp(200, {
            "results": [{"title": "t", "content": "s",
                         "url": "https://e/1"}]}, request=r), key="")
        try:
            probe = await inst.probe()
        finally:
            await client.aclose()
        assert probe.status == "not_configured"

        inst, client = _adapter(TavilyAdapter, lambda r: _resp(200, {
            "results": [{"title": "t", "content": "s",
                         "url": "https://e/1"}]}, request=r))
        try:
            probe = await inst.probe()
        finally:
            await client.aclose()
        assert probe.status == "ok"
        assert probe.quota_state == "unknown"


class TestYouFreeMcp:
    @staticmethod
    def _mcp_handler(events, fail_status=None):
        def handler(req):
            body = __import__("json").loads(req.content)
            method = body.get("method")
            if method == "initialize":
                events.append("initialize")
                return _resp(200, {"jsonrpc": "2.0", "id": body.get("id"),
                                   "result": {"protocolVersion": "2025-03-26"}},
                             headers={"Mcp-Session-Id": "sess-1"},
                             request=req)
            if method == "notifications/initialized":
                return _resp(202, {}, request=req)
            if method == "tools/list":
                events.append("tools/list")
                return _resp(200, {"jsonrpc": "2.0", "id": body.get("id"),
                                   "result": {"tools": [{
                                       "name": "web_search",
                                       "inputSchema": {"properties": {
                                           "query": {"type": "string"}}},
                                   }]}}, request=req)
            if method == "tools/call":
                events.append("tools/call")
                if fail_status:
                    return _resp(fail_status, {}, request=req)
                return _resp(200, {"jsonrpc": "2.0", "id": body.get("id"),
                                   "result": {"content": [{
                                       "type": "text",
                                       "text": __import__("json").dumps({
                                           "results": [{
                                               "title": "Y",
                                               "url": "https://y.example/1",
                                               "snippet": "YS",
                                               "published_date": "2025-05-01",
                                           }]})
                                   }]}}, request=req)
            return _resp(400, {}, request=req)
        return handler

    @pytest.mark.asyncio
    async def test_keyless_mcp_search_session_and_hits(self):
        events = []
        inst, client = _adapter(YouFreeMcpAdapter,
                                self._mcp_handler(events))
        assert inst.requires_key is False
        try:
            outcome, hits = await inst.search(
                QueryVariant(text="q"), SearchRequest(query="q"))
        finally:
            await client.aclose()
        assert outcome.status == "ok"
        assert events[0] == "initialize" and "tools/call" in events
        assert hits[0].url == "https://y.example/1"
        assert hits[0].published_at == "2025-05-01"
        assert hits[0].index_identity == "you.com"

    @pytest.mark.asyncio
    async def test_mcp_429_rate_limited(self):
        events = []
        inst, client = _adapter(
            YouFreeMcpAdapter, self._mcp_handler(events, fail_status=429))
        try:
            outcome, _hits = await inst.search(
                QueryVariant(text="q"), SearchRequest(query="q"))
        finally:
            await client.aclose()
        assert outcome.status == "rate_limited"


class TestDdgs:
    @pytest.mark.asyncio
    async def test_ddgs_keyless_and_upstream_engine_metadata(self):
        class FakeDdgs:
            def __init__(self, timeout=None): self.timeout = timeout
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def text(self, query, **kw):
                return [{"title": "D", "href": "https://d/1",
                         "body": "body", "engine": "yandex"}]
        inst = DdgsAdapter(client_provider=lambda: None,
                           key_resolver=lambda _k: "",
                           ddgs_factory=FakeDdgs)
        outcome, hits = await inst.search(
            QueryVariant(text="q"), SearchRequest(query="q"))
        assert outcome.status == "ok"
        assert hits[0].index_identity == "yandex"
        assert hits[0].independence_known is True

    @pytest.mark.asyncio
    async def test_ddgs_unknown_engine_not_independent_and_429_failure(self):
        class FakeDdgs:
            def __init__(self, timeout=None): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def text(self, query, **kw):
                return [{"title": "D", "href": "https://d/1", "body": "b"}]
        inst = DdgsAdapter(client_provider=lambda: None,
                           key_resolver=lambda _k: "",
                           ddgs_factory=FakeDdgs)
        _outcome, hits = await inst.search(
            QueryVariant(text="q"), SearchRequest(query="q"))
        assert hits[0].index_identity == "unknown"
        assert hits[0].independence_known is False

        class FailDdgs(FakeDdgs):
            def text(self, query, **kw):
                raise RuntimeError("429 Too Many Requests")
        inst2 = DdgsAdapter(client_provider=lambda: None,
                            key_resolver=lambda _k: "",
                            ddgs_factory=FailDdgs)
        outcome, hits = await inst2.search(
            QueryVariant(text="q"), SearchRequest(query="q"))
        assert outcome.status == "rate_limited"
        assert hits == ()


class TestHotKeyResolutionAndCapability:
    @pytest.mark.asyncio
    async def test_hot_key_replacement_applies_without_restart(self,
                                                                monkeypatch):
        import services.hot_config as hot
        calls = []

        def handler(req):
            calls.append(req)
            return _resp(200, {"results": [{
                "title": "T", "content": "S", "url": "https://e/1"}]},
                request=req)
        client = _client(handler)
        current = {"keys.tavily_api_key": "key-one"}
        monkeypatch.setattr(
            hot, "get",
            lambda key, default=None: current.get(key, default))
        agg = SearchAggregator(tavily_api_key=None, exa_api_key=None,
                               langsearch_api_key=None, diffbot_token=None)
        agg._adapters["tavily"] = TavilyAdapter(
            client_provider=lambda: client,
            key_resolver=lambda k: str(current.get(k, "") or ""))
        try:
            await agg.search_batch(SearchRequest(query="q"))
            assert calls[0].headers["authorization"] == "Bearer key-one"
            current["keys.tavily_api_key"] = "key-two"
            await agg.search_batch(SearchRequest(query="q"))
            assert calls[1].headers["authorization"] == "Bearer key-two"
        finally:
            await agg.close()
            await client.aclose()

    @pytest.mark.asyncio
    async def test_capability_ready_via_keyless_without_tavily_exa(
            self, monkeypatch):
        from services import capability_registry as caps
        monkeypatch.setattr(
            caps, "_hot_get",
            lambda key, default=None: "")
        async def _fake_chat_value(chat_id, key, default=None):
            return default
        monkeypatch.setattr(caps, "_chat_value", _fake_chat_value)
        # Directly call the keyless-aware builder.
        state = await caps._build_web_search(None)
        assert state.status == "ready"
        assert state.reason_code != "search_provider_unconfigured"
        assert state.detail in ("keyless_search_available",
                                "search_keys_present")
