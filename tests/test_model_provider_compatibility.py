"""MODEL-PROVIDER-COMPATIBILITY (owner P0, 2026-12-05).

Provider model identifiers are opaque API parameters. The `model` field in a
provider response is informational: equal, versioned, alias-like, arbitrary or
absent — none of it changes connectivity, runtime routing or fallback.

These are contract tests with synthetic ids (no DeepSeek/Apinet specifics):
  * functional success is valid JSON + choices/content (chat) or a numeric
    embedding vector (embeddings);
  * provider errors (401/402/429/unknown model) and invalid/empty responses
    still fail honestly;
  * no catalog/`/models` request is made to prove identifier equivalence;
  * primary works with an arbitrary returned id without false fallback and
    fallback works on a real provider failure.
"""
from __future__ import annotations

import asyncio

import pytest

from services import llm_probe
from services.llm_client import LLMClient, LLMError

PROVIDER = "https://provider.example/v1"


class _Resp:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _chat_payload(model, content="pong"):
    payload = {"choices": [{"message": {"content": content}}]}
    if model is not None:
        payload["model"] = model
    return payload


def _probe(monkeypatch, payload, *, requested="alpha-1", kind="chat",
           status_code=200, text=""):
    calls = []

    async def fake_post(client, url, headers, body):
        calls.append({"url": url, "body": body})
        return _Resp(status_code=status_code, payload=payload, text=text)

    monkeypatch.setattr(llm_probe, "_post_json", fake_post)
    result = asyncio.run(llm_probe.probe_openai(
        PROVIDER, "test-key", requested, kind=kind))
    return result, calls


def test_exact_model_id_is_functional_success(monkeypatch):
    res, calls = _probe(monkeypatch, _chat_payload("alpha-1"))

    assert res["ok"] is True, res
    assert res["requested_model"] == "alpha-1"
    assert res["returned_model"] == "alpha-1"
    assert len(calls) == 1
    assert calls[0]["url"] == PROVIDER + "/chat/completions"
    assert calls[0]["body"]["model"] == "alpha-1"


def test_versioned_model_id_is_functional_success(monkeypatch):
    res, _calls = _probe(monkeypatch, _chat_payload("alpha-1-1017"))

    assert res["ok"] is True, res
    assert res["status"] == "ok"
    assert res["returned_model"] == "alpha-1-1017"
    assert "error" not in res


def test_arbitrary_model_id_without_common_prefix_is_success(monkeypatch):
    res, _calls = _probe(monkeypatch, _chat_payload("zeta-runtime-internal"))

    assert res["ok"] is True, res
    assert res["status"] == "ok"
    assert res["returned_model"] == "zeta-runtime-internal"
    assert "error" not in res


def test_missing_provider_model_field_is_success(monkeypatch):
    res, _calls = _probe(monkeypatch, _chat_payload(None))

    assert res["ok"] is True, res
    assert res["status"] == "ok"
    assert "returned_model" not in res
    assert "error" not in res


def test_unknown_model_is_not_validated_against_any_catalog(monkeypatch):
    """A model absent from every local/remote catalog must work if the provider
    accepts it. No extra `/models` request may be made for equivalence."""
    calls = []

    async def fake_post(client, url, headers, body):
        calls.append({"url": url, "body": body})
        return _Resp(payload=_chat_payload("provider-private-build"))

    async def forbidden_get(*_args, **_kwargs):
        raise AssertionError("model catalog request is forbidden")

    monkeypatch.setattr(llm_probe, "_post_json", fake_post)
    monkeypatch.setattr("httpx.AsyncClient.get", forbidden_get)

    res = asyncio.run(llm_probe.probe_openai(
        PROVIDER, "test-key", "owner-private-model"))

    assert res["ok"] is True, res
    assert len(calls) == 1
    assert calls[0]["url"] == PROVIDER + "/chat/completions"
    assert calls[0]["body"]["model"] == "owner-private-model"


def test_provider_rejects_unknown_model(monkeypatch):
    res, calls = _probe(
        monkeypatch, None, requested="owner-private-model",
        status_code=400, text='{"error":{"message":"model not found"}}')

    assert res["ok"] is False, res
    assert res["status"] == "error"
    assert res["http_status"] == 400
    assert "model not found" in res["error"]
    assert calls[0]["body"]["model"] == "owner-private-model"


@pytest.mark.parametrize("status,marker", [
    (401, "invalid api key"),
    (402, "insufficient balance"),
    (429, "rate limit exceeded"),
])
def test_provider_auth_balance_and_rate_limit_errors(
        monkeypatch, status, marker):
    res, _calls = _probe(
        monkeypatch, None, status_code=status, text=marker)

    assert res["ok"] is False, res
    assert res["status"] == "error"
    assert res["http_status"] == status
    assert marker in res["error"]
    assert "test-key" not in res["error"]


def test_invalid_json_is_not_success(monkeypatch):
    res, _calls = _probe(monkeypatch, ValueError("not json"))

    assert res["ok"] is False, res
    assert res["status"] == "invalid_response"


def test_invalid_chat_shape_is_not_success(monkeypatch):
    res, _calls = _probe(monkeypatch, {})

    assert res["ok"] is False, res
    assert res["status"] == "invalid_response"


def test_empty_chat_content_is_not_success(monkeypatch):
    res, _calls = _probe(
        monkeypatch, {"model": "arbitrary", "choices": [
            {"message": {"content": "   "}}]})

    assert res["ok"] is False, res
    assert res["status"] == "empty_response"


def test_embeddings_arbitrary_model_id_keeps_dimension_contract(monkeypatch):
    payload = {"model": "vector-runtime-9",
               "data": [{"embedding": [0.1, 0.2, 0.3]}]}
    res, calls = _probe(
        monkeypatch, payload, requested="alpha-embed", kind="embeddings")

    assert res["ok"] is True, res
    assert res["status"] == "ok"
    assert res["dims"] == 3
    assert res["returned_model"] == "vector-runtime-9"
    assert calls[0]["url"] == PROVIDER + "/embeddings"


def test_embeddings_missing_vector_still_fails(monkeypatch):
    payload = {"model": "vector-runtime-9", "data": [{"embedding": []}]}
    res, _calls = _probe(
        monkeypatch, payload, requested="alpha-embed", kind="embeddings")

    assert res["ok"] is False, res
    assert res["status"] == "empty_response"


class _RuntimeResponse:
    def __init__(self, content, model):
        self.status_code = 200
        self._payload = {"model": model,
                         "choices": [{"message": {"content": content},
                                      "finish_reason": "stop"}],
                         "usage": {"prompt_tokens": 2}}

    def json(self):
        return self._payload


def _runtime_client():
    client = LLMClient(
        base_url="https://primary.example/v1",
        api_key="k-primary",
        chat_model="alpha-1",
        embed_model="e",
        fallback_base_url="https://fallback.example/v1",
        fallback_api_key="k-fb",
        fallback_model="reserve-1")
    assert client._fallback_active is True
    return client


@pytest.mark.asyncio
async def test_primary_arbitrary_response_model_does_not_trigger_fallback():
    client = _runtime_client()
    calls = []

    async def primary(path, payload, **_kwargs):
        calls.append("primary")
        return _RuntimeResponse("primary answer", "provider-private-build")

    async def fallback(_payload):
        raise AssertionError("fallback must not run on a valid primary answer")

    client._post_with_key = primary
    client._fallback_with_retries = fallback

    result = await client.generate_with_metadata(
        [{"role": "user", "content": "ping"}])

    assert result.text == "primary answer"
    assert result.fallback_used is False
    assert calls == ["primary"]


@pytest.mark.asyncio
async def test_fallback_runs_on_real_failure_with_arbitrary_response_model():
    client = _runtime_client()

    async def primary(_path, _payload, **_kwargs):
        raise LLMError("primary provider down")

    async def fallback(_payload, sent=None):
        return _RuntimeResponse("fallback answer", "reserve-runtime-build")

    client._post_with_key = primary
    client._fallback_with_retries = fallback

    result = await client.generate_with_metadata(
        [{"role": "user", "content": "ping"}])

    assert result.text == "fallback answer"
    assert result.fallback_used is True
