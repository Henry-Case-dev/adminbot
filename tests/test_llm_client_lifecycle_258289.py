"""LLM transport lifecycle + OpenRouter capability discovery (HOTFIX 2.58.289).

No network.  These tests exercise the real LLMClient transport entrypoints
(`_post`, `generate`, `close`) with an in-process httpx transport, so they
reproduce the production failure mode: a shared `httpx.AsyncClient` being
closed by a concurrent connection while a retry still holds it.
"""
from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace

import httpx
import pytest

from services import hot_config as hot
from services.llm_client import (
    LLMClient,
    LLMError,
    LLMTransportError,
)
from services.model_slots import TextModelProfile


class _AsyncTransport(httpx.AsyncBaseTransport):
    """Async transport with a caller-supplied async handler."""

    def __init__(self, handler):
        self._handler = handler

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self._handler(request)


def _client_with_transport(handler, monkeypatch, **kwargs):
    """LLMClient backed by an async in-process transport; records clients."""
    hot.set_config_cache(None)
    original = httpx.AsyncClient
    created: list[httpx.AsyncClient] = []
    transport = _AsyncTransport(handler)

    def factory(**kw):
        client = original(transport=transport, **kw)
        created.append(client)
        return client

    monkeypatch.setattr("services.llm_client.httpx.AsyncClient", factory)
    kwargs.setdefault("max_retries", 1)
    client = LLMClient(
        "https://api.test/v1", "init-key", "chat-model", "embed-model",
        **kwargs)
    client.backoff_base = 0
    client._jitter_max = 0
    return client, created


def _auth_key(request: httpx.Request) -> str:
    header = request.headers.get("authorization", "")
    return header[len("Bearer "):] if header.startswith("Bearer ") else header


def _chat_ok(request: httpx.Request, text: str = "ok") -> httpx.Response:
    return httpx.Response(
        200, json={"choices": [{"message": {"content": text}}]},
        request=request)


class TestClientLifecycle:
    @pytest.mark.asyncio
    async def test_concurrent_different_keys_do_not_close_inflight_client(
            self, monkeypatch):
        """RED on 2.58.288: a key switch closed the client used by a retry."""
        started = asyncio.Event()
        fail_now = asyncio.Event()
        attempts = {"key-a": 0}

        async def handler(request):
            key = _auth_key(request)
            if key == "key-a":
                attempts["key-a"] += 1
                if attempts["key-a"] == 1:
                    started.set()
                    await fail_now.wait()
                    raise httpx.ReadError("simulated read failure",
                                          request=request)
            return _chat_ok(request)

        client, created = _client_with_transport(handler, monkeypatch,
                                                 max_retries=1)
        payload = {"model": "chat-model",
                   "messages": [{"role": "user", "content": "hi"}]}
        task = asyncio.create_task(
            client._post("/chat/completions", payload, api_key="key-a",
                         max_retries=1))
        await started.wait()
        # A different connection (service/answers/task) uses another key while
        # the first request is still in flight.
        other = await client._post("/chat/completions", payload,
                                   api_key="key-b", max_retries=0)
        assert other.status_code == 200
        await asyncio.sleep(0)          # let any fire-and-forget close run
        fail_now.set()
        response = await task
        assert response.status_code == 200
        assert attempts["key-a"] == 2   # ReadError then successful retry
        assert len(created) >= 2        # retry used a fresh client
        await client.close()

    @pytest.mark.asyncio
    async def test_close_drains_inflight_request(self, monkeypatch):
        started = asyncio.Event()
        release = asyncio.Event()

        async def handler(request):
            started.set()
            await release.wait()
            return _chat_ok(request)

        client, created = _client_with_transport(handler, monkeypatch,
                                                 max_retries=0)
        payload = {"model": "chat-model",
                   "messages": [{"role": "user", "content": "hi"}]}
        request_task = asyncio.create_task(
            client._post("/chat/completions", payload, api_key="key-a"))
        await started.wait()
        close_task = asyncio.create_task(client.close())
        await asyncio.sleep(0.05)
        assert not close_task.done(), "close() closed a client in use"
        release.set()
        response = await request_task
        assert response.status_code == 200
        await asyncio.wait_for(close_task, timeout=2)
        assert created and all(c.is_closed for c in created)

    @pytest.mark.asyncio
    async def test_closed_pool_is_recreated_after_close(self, monkeypatch):
        async def handler(request):
            return _chat_ok(request)

        client, created = _client_with_transport(handler, monkeypatch,
                                                 max_retries=0)
        payload = {"model": "chat-model",
                   "messages": [{"role": "user", "content": "hi"}]}
        first = await client._post("/chat/completions", payload,
                                   api_key="key-a")
        assert first.status_code == 200
        await client.close()
        assert all(c.is_closed for c in created)
        second = await client._post("/chat/completions", payload,
                                    api_key="key-a")
        assert second.status_code == 200
        assert len(created) >= 2
        assert not created[-1].is_closed
        await client.close()

    @pytest.mark.asyncio
    async def test_transport_retry_uses_fresh_client(self, monkeypatch):
        attempts = 0

        async def handler(request):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise httpx.ReadError("simulated", request=request)
            return _chat_ok(request)

        client, created = _client_with_transport(handler, monkeypatch,
                                                 max_retries=1)
        response = await client._post(
            "/chat/completions",
            {"model": "chat-model",
             "messages": [{"role": "user", "content": "hi"}]},
            api_key="key-a", max_retries=1)
        assert response.status_code == 200
        assert attempts == 2
        assert len(created) == 2, "retry reused the failed client"
        await client.close()

    @pytest.mark.asyncio
    async def test_closed_client_error_is_typed_not_raw_runtime_error(
            self, monkeypatch):
        started = asyncio.Event()
        fail_now = asyncio.Event()
        attempts = 0

        async def handler(request):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                started.set()
                await fail_now.wait()
                raise httpx.ReadError("simulated", request=request)
            return _chat_ok(request)

        client, _created = _client_with_transport(handler, monkeypatch,
                                                  max_retries=0)
        payload = {"model": "chat-model",
                   "messages": [{"role": "user", "content": "hi"}]}
        task = asyncio.create_task(
            client._post("/chat/completions", payload, api_key="key-a",
                         max_retries=0))
        await started.wait()
        await client._post("/chat/completions", payload, api_key="key-b",
                           max_retries=0)
        await asyncio.sleep(0)
        fail_now.set()
        with pytest.raises(LLMTransportError) as exc_info:
            await task
        assert "key-a" not in str(exc_info.value)
        await client.close()


class TestFallbackChain:
    @pytest.mark.asyncio
    async def test_service_then_reserve_then_answers_is_reported(
            self, monkeypatch, caplog):
        """Service -> service reserve -> answers, never a silent switch."""
        seen: list[tuple[str, str, str]] = []

        async def handler(request):
            key = _auth_key(request)
            body = json_body(request)
            seen.append((key, body.get("model"), str(request.url)))
            if len(seen) < 3:
                return httpx.Response(500, json={"error": "down"},
                                      request=request)
            return _chat_ok(request, "final answer")

        profiles = (
            TextModelProfile(name="service.primary",
                             base_url="https://svc.test/v1",
                             model="service-model", api_key="svc-key"),
            TextModelProfile(name="service.reserve",
                             base_url="https://svc-reserve.test/v1",
                             model="service-reserve-model",
                             api_key="svc-reserve-key"),
            TextModelProfile(name="answers.primary",
                             base_url="https://answers.test/v1",
                             model="answers-model", api_key="answers-key"),
        )
        client, _created = _client_with_transport(handler, monkeypatch,
                                                  max_retries=0)
        with caplog.at_level(logging.WARNING):
            completion = await client.generate_with_metadata(
                [{"role": "user", "content": "hi"}], role="service",
                profiles_override=profiles)
        assert completion.text == "final answer"
        assert completion.model == "answers-model"
        assert [item[0] for item in seen] == [
            "svc-key", "svc-reserve-key", "answers-key"]
        assert [item[1] for item in seen] == [
            "service-model", "service-reserve-model", "answers-model"]
        assert completion.fallback_used is True
        assert [leg.channel for leg in completion.fallback_chain] == [
            "service.primary", "service.reserve"]
        await client.close()

    @pytest.mark.asyncio
    async def test_transport_errors_advance_service_reserve_answers(
            self, monkeypatch):
        """A ReadError on service/reserve must not abort the role chain."""
        seen: list[str] = []

        async def handler(request):
            key = _auth_key(request)
            seen.append(key)
            if key in ("svc-key", "svc-reserve-key"):
                raise httpx.ReadError("simulated provider reset",
                                      request=request)
            return _chat_ok(request, "answers survived")

        profiles = (
            TextModelProfile(name="service.primary",
                             base_url="https://svc.test/v1",
                             model="service-model", api_key="svc-key"),
            TextModelProfile(name="service.reserve",
                             base_url="https://svc-reserve.test/v1",
                             model="service-reserve-model",
                             api_key="svc-reserve-key"),
            TextModelProfile(name="answers.primary",
                             base_url="https://answers.test/v1",
                             model="answers-model", api_key="answers-key"),
        )
        client, created = _client_with_transport(handler, monkeypatch,
                                                 max_retries=0)
        completion = await client.generate_with_metadata(
            [{"role": "user", "content": "hi"}], role="service",
            profiles_override=profiles)
        assert completion.text == "answers survived"
        assert completion.model == "answers-model"
        assert seen == ["svc-key", "svc-reserve-key", "answers-key"]
        assert [leg.error_type for leg in completion.fallback_chain] == [
            "LLMTransportError", "LLMTransportError"]
        assert all(leg.error for leg in completion.fallback_chain)
        assert len(created) >= 2   # broken primary was not reused
        await client.close()

    @pytest.mark.asyncio
    async def test_all_profiles_failing_raises_last_error(self, monkeypatch):
        async def handler(request):
            return httpx.Response(500, json={"error": "down"},
                                  request=request)

        profiles = (
            TextModelProfile(name="service.primary",
                             base_url="https://svc.test/v1",
                             model="service-model", api_key="svc-key"),
            TextModelProfile(name="answers.primary",
                             base_url="https://answers.test/v1",
                             model="answers-model", api_key="answers-key"),
        )
        client, _created = _client_with_transport(handler, monkeypatch,
                                                  max_retries=0)
        with pytest.raises(LLMError):
            await client.generate([{"role": "user", "content": "hi"}],
                                  role="service", profiles_override=profiles)
        await client.close()


def json_body(request: httpx.Request) -> dict:
    import json
    try:
        return json.loads(request.content.decode("utf-8"))
    except Exception:
        return {}


class TestSemanticReporting:
    @pytest.mark.asyncio
    async def test_semantic_call_reports_real_model_switch(self, caplog):
        """The experience path must not switch models silently."""
        import services.mca_experience_jobs as mj

        completion = SimpleNamespace(
            text="[]", model="answers-model", fallback_used=True,
            fallback_chain=(SimpleNamespace(
                channel="service.primary", model="service-model",
                error_type="LLMTransportError"),))

        class _FakeLLM:
            async def generate_with_metadata(self, messages, **kwargs):
                return completion

        runner = object.__new__(mj.ExperienceReviewRunner)
        runner._llm = _FakeLLM()
        with caplog.at_level(logging.WARNING,
                             logger="services.mca_experience_jobs"):
            call = await runner._semantic_llm_call(
                [{"id": 1, "chat_id": 2, "user_id": 3,
                  "author_name": "A", "text": "hi"}])
        assert call["state"] == "ok"
        assert call["raw"] == "[]"
        assert "semantic model fallback" in caplog.text
        assert "answers-model" in caplog.text
        assert "service.primary:service-model:LLMTransportError" in caplog.text


class TestCapabilityDiscovery:
    def test_full_id_beats_routing_suffix_candidates(self):
        from services import model_capacity as mc
        items = [
            {"id": "nvidia/nemotron-3-ultra-550b-a55b",
             "context_length": 262144},
            {"id": "nvidia/nemotron-3-ultra-550b-a55b:free",
             "context_length": 1000000},
        ]
        free = mc.catalog_item_for_model(
            items, "nvidia/nemotron-3-ultra-550b-a55b:free")
        paid = mc.catalog_item_for_model(
            items, "nvidia/nemotron-3-ultra-550b-a55b")
        # RED on 2.58.288: both ids match the normalised candidates, the
        # resolver refuses the ambiguity and the 1M estimate is used instead.
        assert free is not None and free["id"].endswith(":free")
        assert paid is not None and paid["id"].endswith("a55b")
        assert free is not paid

    @pytest.mark.asyncio
    async def test_openrouter_catalog_supplies_real_window(self, monkeypatch):
        from services import model_capacity as mc
        mc._CACHE.clear()
        mc._WARNED_UNKNOWN.clear()
        catalog = {"data": [
            {"id": "nvidia/nemotron-3-ultra-550b-a55b",
             "context_length": 262144,
             "top_provider": {"max_completion_tokens": 235929}},
            {"id": "nvidia/nemotron-3-ultra-550b-a55b:free",
             "context_length": 1000000,
             "top_provider": {"max_completion_tokens": 65536}},
        ]}

        async def fake_get(url, *, headers=None):
            return catalog

        monkeypatch.setattr(mc, "_http_get_json", fake_get)
        result = await mc.resolve_capacity(
            "https://openrouter.ai/api/v1",
            "nvidia/nemotron-3-ultra-550b-a55b:free",
            slot="test")
        assert result.source == mc.SOURCE_PROVIDER_CATALOG
        assert result.effective_context_window == 1000000
        assert result.max_output_tokens == 65536
        assert result.confidence == mc.CONFIDENCE_VERIFIED

    @pytest.mark.asyncio
    async def test_absent_model_is_honest_unknown_not_invented_verified(
            self, monkeypatch):
        from services import model_capacity as mc
        mc._CACHE.clear()
        mc._WARNED_UNKNOWN.clear()
        catalog = {"data": [
            {"id": "nvidia/nemotron-3-ultra-550b-a55b:free",
             "context_length": 1000000},
        ]}

        async def fake_get(url, *, headers=None):
            return catalog

        monkeypatch.setattr(mc, "_http_get_json", fake_get)
        result = await mc.resolve_capacity(
            "https://openrouter.ai/api/v1",
            "z-ai/glm-5.3-flash-uncensored", slot="test")
        # The model is absent from the live catalog: report an estimate, not
        # a provider-verified window.
        assert result.source == mc.SOURCE_ESTIMATED_UNKNOWN
        assert result.confidence == mc.CONFIDENCE_ESTIMATED
        assert result.window_verified is False
        assert result.estimated is True
