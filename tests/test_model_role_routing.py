from __future__ import annotations

import httpx
import pytest

from services import model_slots
from services.llm_client import LLMClient
from services.llm_client import LLMTransportError


def _settings(values):
    return model_slots.resolve_text_profiles(
        hot_get=lambda key, default=None: values.get(key, default),
        settings_obj=object())


def test_service_inherits_answers_and_reserve_requires_primary():
    inherited = _settings({
        "models.llm_base_url": "https://answers/v1",
        "models.llm_model_name": "answers-main",
        "keys.llm_api_key": "answers-key",
        "models.llm_fallback_base_url": "https://answers-fallback/v1",
        "models.llm_fallback_model": "answers-reserve",
        "keys.llm_fallback_api_key": "answers-fallback-key",
        "models.service_reserve_base_url": "https://unused/v1",
        "models.service_reserve_model_name": "unused-reserve",
        "keys.service_reserve_api_key": "unused-key",
    })
    assert [p.name for p in inherited["service"]] == [
        "answers.primary", "answers.reserve"]
    assert inherited["service_profiles"][1].configured


def test_service_order_deduplicates_complete_profiles():
    routes = _settings({
        "models.llm_base_url": "https://answers/v1/",
        "models.llm_model_name": "shared",
        "keys.llm_api_key": "shared-key",
        "models.llm_fallback_base_url": "https://answers-fallback/v1",
        "models.llm_fallback_model": "answers-reserve",
        "keys.llm_fallback_api_key": "answers-fallback-key",
        "models.service_primary_base_url": "https://service/v1",
        "models.service_primary_model_name": "service-main",
        "keys.service_primary_api_key": "service-key",
        "keys.service_primary_api_key": "service-key",
        "models.service_reserve_base_url": "https://answers/v1/",
        "models.service_reserve_model_name": "shared",
        "keys.service_reserve_api_key": "shared-key",
    })
    assert [p.name for p in routes["service"]] == [
        "service.primary", "service.reserve", "answers.reserve"]
    assert [p.name for p in routes["answers"]] == [
        "answers.primary", "answers.reserve"]


def test_partial_service_override_does_not_activate_reserve_only_route():
    routes = _settings({
        "models.llm_base_url": "https://answers/v1",
        "models.llm_model_name": "answers-main",
        "keys.llm_api_key": "answers-key",
        "models.service_primary_base_url": "https://service/v1",
        "models.service_primary_model_name": "service-main",
        "keys.service_primary_api_key": "service-key",
        # The service reserve is intentionally incomplete: it remains visible
        # in profiles, but cannot become an active chain leg.
        "models.service_reserve_base_url": "https://service-reserve/v1",
        "models.service_reserve_model_name": "service-reserve",
    })
    assert [p.name for p in routes["service"]] == [
        "service.primary", "answers.primary"]
    assert routes["service_profiles"][1].configured is False


def test_role_routing_profile_views_never_include_credentials(monkeypatch):
    values = {
        "models.llm_base_url": "https://answers/v1",
        "models.llm_model_name": "answers-main",
        "keys.llm_api_key": "answers-secret",
        "models.service_primary_base_url": "https://service/v1",
        "models.service_primary_model_name": "service-main",
        "keys.service_primary_api_key": "service-secret",
    }
    monkeypatch.setattr(model_slots.hot, "get",
                        lambda key, default=None: values.get(key, default))
    routing = model_slots.collect_text_routing()
    assert routing["enabled"] is True
    serialized = repr(routing)
    assert "answers-secret" not in serialized
    assert "service-secret" not in serialized
    assert all("api_key" not in profile
               for role in routing["roles"]
               for profile in role["chain"] + role["profiles"])


def test_service_reserve_without_primary_is_shown_as_inherited(monkeypatch):
    values = {
        "models.llm_base_url": "https://answers/v1",
        "models.llm_model_name": "answers-main",
        "keys.llm_api_key": "answers-key",
        "models.service_reserve_base_url": "https://unused/v1",
        "models.service_reserve_model_name": "unused-reserve",
        "keys.service_reserve_api_key": "unused-key",
    }
    monkeypatch.setattr(model_slots.hot, "get",
                        lambda key, default=None: values.get(key, default))

    routing = model_slots.collect_text_routing()
    service = next(role for role in routing["roles"]
                   if role["role"] == "service")

    assert service["configured"] is False
    assert service["inherits_answers"] is True
    assert [profile["model"] for profile in service["chain"]] == [
        "answers-main"]
    assert service["profiles"][1]["configured"] is True


@pytest.mark.asyncio
async def test_role_generation_fails_over_in_order_and_reports_actual_route(
        monkeypatch):
    profiles = (
        model_slots.TextModelProfile(
            "service.primary", "https://service/v1", "service-main",
            "service-key", "service"),
        model_slots.TextModelProfile(
            "answers.primary", "https://answers/v1", "answers-main",
            "answers-key", "answers"),
    )
    monkeypatch.setattr(model_slots, "resolve_text_profiles",
                        lambda: {"service": profiles})
    client = LLMClient("https://legacy/v1", "legacy-key", "legacy-model",
                       "embed-model", fallback_base_url="",
                       fallback_model="", fallback_api_key="")
    calls = []

    async def post(path, payload, **kwargs):
        calls.append((kwargs["base_url"], payload["model"], kwargs["api_key"]))
        if len(calls) == 1:
            raise LLMTransportError("service unavailable")
        request = httpx.Request("POST", kwargs["base_url"] + path)
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {"content": "answer"},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 4, "completion_tokens": 2},
        })

    monkeypatch.setattr(client, "_post", post)
    completion = await client.generate_with_metadata(
        [{"role": "user", "content": "q"}], role="service", chat_id=None)
    assert calls == [
        ("https://service/v1", "service-main", "service-key"),
        ("https://answers/v1", "answers-main", "answers-key"),
    ]
    assert completion.text == "answer"
    assert completion.model == "answers-main"
    assert completion.provider == "answers"
    assert len(completion.fallback_chain) == 1


@pytest.mark.asyncio
async def test_service_fallback_uses_chat_key_only_on_answers_primary(monkeypatch):
    profiles = (
        model_slots.TextModelProfile(
            "service.primary", "https://service/v1", "service-main",
            "service-global-key", "service"),
        model_slots.TextModelProfile(
            "service.reserve", "https://service-reserve/v1",
            "service-reserve", "service-reserve-key", "service"),
        model_slots.TextModelProfile(
            "answers.primary", "https://answers/v1", "answers-main",
            "global-main-key", "answers"),
        model_slots.TextModelProfile(
            "answers.reserve", "https://reserve/v1", "answers-reserve",
            "global-reserve-key", "answers"),
    )
    monkeypatch.setattr(model_slots, "resolve_text_profiles",
                        lambda: {"service": profiles})
    client = LLMClient("https://legacy/v1", "legacy-key", "legacy-model",
                       "embed-model", fallback_base_url="",
                       fallback_model="", fallback_api_key="")
    calls = []

    async def post(path, payload, **kwargs):
        calls.append((payload["model"], kwargs["api_key"]))
        if len(calls) <= 3:
            raise LLMTransportError("primary unavailable")
        request = httpx.Request("POST", kwargs["base_url"] + path)
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {"content": "ok"},
                         "finish_reason": "stop"}],
        })

    async def resolve_chat_key(chat_id):
        assert chat_id == 42
        return "chat-owned-key", "chat"

    monkeypatch.setattr(client, "_resolve_api_key_and_source", resolve_chat_key)
    monkeypatch.setattr(client, "_post", post)
    completion = await client.generate_with_metadata(
        [{"role": "user", "content": "q"}],
        role="service", chat_id=42)

    assert calls == [
        ("service-main", "service-global-key"),
        ("service-reserve", "service-reserve-key"),
        ("answers-main", "chat-owned-key"),
        ("answers-reserve", "global-reserve-key"),
    ]
    assert completion.text == "ok"
    assert completion.model == "answers-reserve"


@pytest.mark.asyncio
async def test_supervised_role_call_leaves_fallback_to_supervisor(monkeypatch):
    profiles = (
        model_slots.TextModelProfile(
            "service.primary", "https://service/v1", "service-main",
            "service-key", "service"),
        model_slots.TextModelProfile(
            "service.reserve", "https://reserve/v1", "service-reserve",
            "reserve-key", "service"),
    )
    monkeypatch.setattr(model_slots, "resolve_text_profiles",
                        lambda: {"service": profiles})
    client = LLMClient("https://legacy/v1", "legacy-key", "legacy-model",
                       "embed-model", fallback_base_url="https://legacy-fb/v1",
                       fallback_model="legacy-fallback",
                       fallback_api_key="legacy-fallback-key")
    calls = []

    async def post(path, payload, **kwargs):
        calls.append((kwargs["base_url"], payload["model"],
                      kwargs["max_retries"], kwargs["retry_statuses"]))
        raise LLMTransportError("primary unavailable")

    monkeypatch.setattr(client, "_post", post)
    with pytest.raises(LLMTransportError):
        await client.generate(
            [{"role": "user", "content": "summary"}], role="service",
            supervised_transport={"max_retries": 1,
                                  "retry_statuses": (),
                                  "budget": 60,
                                  "timeout": 60})

    assert calls == [("https://service/v1", "service-main", 1, ())]


@pytest.mark.asyncio
async def test_role_tool_chat_fails_over_and_preserves_tool_calls(monkeypatch):
    profiles = (
        model_slots.TextModelProfile(
            "service.primary", "https://service/v1", "service-main",
            "service-key", "service"),
        model_slots.TextModelProfile(
            "answers.primary", "https://answers/v1", "answers-main",
            "answers-key", "answers"),
    )
    monkeypatch.setattr(model_slots, "resolve_text_profiles",
                        lambda: {"service": profiles})
    client = LLMClient("https://legacy/v1", "legacy-key", "legacy-model",
                       "embed-model", fallback_base_url="",
                       fallback_model="", fallback_api_key="")
    calls = []

    async def post(path, payload, **kwargs):
        calls.append((kwargs["base_url"], payload))
        if len(calls) == 1:
            raise LLMTransportError("primary unavailable")
        request = httpx.Request("POST", kwargs["base_url"] + path)
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {
                "tool_calls": [{"id": "call-1", "type": "function",
                                "function": {"name": "search",
                                              "arguments": "{}"}}]},
                "finish_reason": "tool_calls"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 1},
        })

    monkeypatch.setattr(client, "_post", post)
    result = await client.generate_chat(
        [{"role": "user", "content": "q"}],
        tools=[{"type": "function", "function": {"name": "search"}}],
        role="service", chat_id=None)
    assert [base for base, _ in calls] == [
        "https://service/v1", "https://answers/v1"]
    assert calls[1][1]["tools"]
    assert result.tool_calls[0].name == "search"
    assert result.fallback_chain[0].channel == "service.primary"


@pytest.mark.asyncio
async def test_role_tool_chat_fails_over_after_bad_response(
        monkeypatch):
    profiles = (
        model_slots.TextModelProfile(
            "service.primary", "https://service/v1", "service-main",
            "service-key", "service"),
        model_slots.TextModelProfile(
            "answers.primary", "https://answers/v1", "answers-main",
            "answers-key", "answers"),
    )
    monkeypatch.setattr(model_slots, "resolve_text_profiles",
                        lambda: {"service": profiles})
    client = LLMClient("https://legacy/v1", "legacy-key", "legacy-model",
                       "embed-model", fallback_base_url="",
                       fallback_model="", fallback_api_key="")
    calls = []

    async def post(path, payload, **kwargs):
        calls.append(kwargs["base_url"])
        request = httpx.Request("POST", kwargs["base_url"] + path)
        if len(calls) == 1:
            return httpx.Response(200, request=request, json={"choices": []})
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {"content": "fallback"},
                         "finish_reason": "stop"}],
        })

    monkeypatch.setattr(client, "_post", post)
    result = await client.generate_chat(
        [{"role": "user", "content": "q"}], role="service")
    assert calls == ["https://service/v1", "https://answers/v1"]
    assert result.content == "fallback"
    assert result.fallback_chain[0].error_type == "LLMBadResponseError"


@pytest.mark.asyncio
async def test_role_text_fails_over_after_invalid_json(monkeypatch):
    profiles = (
        model_slots.TextModelProfile(
            "service.primary", "https://service/v1", "service-main",
            "service-key", "service"),
        model_slots.TextModelProfile(
            "answers.primary", "https://answers/v1", "answers-main",
            "answers-key", "answers"),
    )
    monkeypatch.setattr(model_slots, "resolve_text_profiles",
                        lambda: {"service": profiles})
    client = LLMClient("https://legacy/v1", "legacy-key", "legacy-model",
                       "embed-model", fallback_base_url="",
                       fallback_model="", fallback_api_key="")
    calls = []

    async def post(path, payload, **kwargs):
        calls.append(kwargs["base_url"])
        request = httpx.Request("POST", kwargs["base_url"] + path)
        if len(calls) == 1:
            return httpx.Response(200, request=request, content=b"not-json")
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {"content": "silent"},
                         "finish_reason": "stop"}],
        })

    monkeypatch.setattr(client, "_post", post)
    completion = await client.generate_with_metadata(
        [{"role": "user", "content": "q"}], role="service")
    assert calls == ["https://service/v1", "https://answers/v1"]
    assert completion.text == "silent"
    assert completion.fallback_chain[0].error_type == "LLMBadResponseError"


def test_service_settings_are_registered_in_existing_models_surface():
    from services import param_catalog as catalog

    service_group = catalog.get_group("models_service")
    assert service_group is not None
    for key in ("models.service_primary_base_url",
                "models.service_primary_model_name",
                "models.service_reserve_base_url",
                "models.service_reserve_model_name",
                "keys.service_primary_api_key",
                "keys.service_reserve_api_key"):
        assert catalog.get_by_pg_key(key) is not None
    assert catalog.get_by_pg_key(
        "keys.service_primary_api_key").is_secret_value
