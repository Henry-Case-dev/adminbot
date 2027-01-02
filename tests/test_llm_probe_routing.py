"""MODEL-ROUTING-UX-01 probe hotfix — canonical resolver + honest results.

Contract under test:
  * ``probe_block`` accepts the new service/answers/connection/task block ids
    through ``services.model_slots`` instead of rejecting them as unknown;
  * the saved credential of a resolved profile is used without re-entering the
    key and is never echoed back (R17);
  * supplied UI base_url/model/api_key win over resolved values (pre-save probe);
  * 2xx with empty/invalid JSON, missing chat content or embeddings vector is
    not reported as success; a different provider ``model`` is informational
    and never a connectivity error (MODEL-PROVIDER-COMPATIBILITY);
  * HTTP error bodies stay sanitized and legacy STT/search/media_share branches
    keep their contract.

No network: httpx calls are replaced by local fakes.
"""
from __future__ import annotations

import asyncio
import json

from services import llm_probe
from services import model_slots
from tests.test_webapp_api import (  # noqa: F401  (fixture re-export)
    ADMIN_ID, _hdr, client)

ANSWERS = {
    "models.llm_base_url": "https://answers.example/v1",
    "models.llm_model_name": "answers-main",
    "keys.llm_api_key": "answers-key",
    # Explicit empty fallback prevents code-default settings from leaking in.
    "models.llm_fallback_base_url": "",
    "models.llm_fallback_model": "",
    "keys.llm_fallback_api_key": "",
}
SERVICE = {
    "models.service_primary_base_url": "https://service.example/v1",
    "models.service_primary_model_name": "service-main",
    "keys.service_primary_api_key": "service-key",
    "models.service_reserve_base_url": "https://service-fb.example/v1",
    "models.service_reserve_model_name": "service-reserve",
    "keys.service_reserve_api_key": "service-fb-key",
}


def _values(overrides=None):
    values = dict(ANSWERS)
    values.update(SERVICE)
    values.update(overrides or {})
    return values


def _patch_hot(monkeypatch, values):
    monkeypatch.setattr(
        "services.hot_config.get",
        lambda key, default=None: values.get(key, default))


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
    return {"model": model, "choices": [{"message": {"content": content}}]}


def _reasoning_payload(model, *, reasoning="Думаю над запросом.",
                       finish_reason="length", reasoning_key="reasoning",
                       usage_reasoning=None, content=None):
    """Provider shape measured in 2.58.289 production verification.

    A reasoning model can spend the whole diagnostic output budget on
    reasoning and return ``content=None`` with ``finish_reason=length``.
    OpenAI-compatible providers expose the draft under different message
    fields (``reasoning``/``reasoning_content``/``thinking``) and/or as
    ``usage.completion_tokens_details.reasoning_tokens``.
    """
    message = {"content": content}
    if reasoning is not None:
        message[reasoning_key] = reasoning
    payload = {
        "model": model,
        "choices": [{"finish_reason": finish_reason, "message": message}],
    }
    if usage_reasoning is not None:
        payload["usage"] = {
            "completion_tokens": usage_reasoning,
            "completion_tokens_details": {"reasoning_tokens": usage_reasoning},
        }
    return payload


def _patch_post(monkeypatch, payload):
    seen = {}

    async def fake_post(client, url, headers, body):
        seen["url"] = url
        seen["headers"] = headers
        seen["body"] = body
        return _Resp(payload=payload)

    monkeypatch.setattr(llm_probe, "_post_json", fake_post)
    return seen


def _record_post(monkeypatch, payload=None):
    """Record every provider call; used to prove zero calls on not_configured."""
    calls = []

    async def fake_post(client, url, headers, body):
        calls.append({"url": url, "headers": headers, "body": body})
        return _Resp(payload=payload if payload is not None
                     else _chat_payload("unexpected"))

    monkeypatch.setattr(llm_probe, "_post_json", fake_post)
    return calls


def _empty_service_values(overrides=None):
    values = _values({
        "models.service_primary_base_url": "",
        "models.service_primary_model_name": "",
        "keys.service_primary_api_key": "",
        "models.service_reserve_base_url": "",
        "models.service_reserve_model_name": "",
        "keys.service_reserve_api_key": "",
    })
    values.update(overrides or {})
    return values


def _auth(seen):
    return (seen.get("headers") or {}).get("Authorization")


def test_resolver_alias_table_covers_service_and_answers(monkeypatch):
    values = _values({
        "models.llm_fallback_base_url": "https://answers-fb.example/v1",
        "models.llm_fallback_model": "answers-reserve",
        "keys.llm_fallback_api_key": "answers-fb-key",
    })
    _patch_hot(monkeypatch, values)
    expected = {
        "service": "service-main",
        "service.primary": "service-main",
        "service_models": "service-main",
        "service_primary": "service-main",
        "service.reserve": "service-reserve",
        "service_reserve": "service-reserve",
        "answers": "answers-main",
        "answers.primary": "answers-main",
        "direct": "answers-main",
        "direct.primary": "answers-main",
        "direct_main": "answers-main",
        "answers.reserve": "answers-reserve",
        "direct.fallback": "answers-reserve",
        "direct_fallback": "answers-reserve",
    }
    for ref, model in expected.items():
        profile = model_slots.resolve_text_profile_reference(ref)
        assert profile is not None, ref
        assert profile.model == model, (ref, profile.model)


def test_saved_api_key_uses_canonical_resolver(monkeypatch):
    values = _values({
        "models.text_connections": json.dumps([{
            "id": "cfast1",
            "name": "Fast provider",
            "base_url": "https://fast.example/v1",
            "model": "fast-model",
        }]),
        "keys.text_connection_cfast1_api_key": "fast-key",
    })
    _patch_hot(monkeypatch, values)

    assert llm_probe._saved_api_key("service_primary") == "service-key"
    assert llm_probe._saved_api_key("service_reserve") == "service-fb-key"
    assert llm_probe._saved_api_key("connection:cfast1") == "fast-key"
    assert llm_probe._saved_api_key("llm_guard") == ""


def test_service_empty_with_ui_fields_never_borrows_answers_key(monkeypatch):
    """F1: UI base/model without a key is not a licence to use answers.key."""
    _patch_hot(monkeypatch, _empty_service_values())
    calls = _record_post(monkeypatch)

    res = asyncio.run(llm_probe.probe_block(
        "service_primary", "https://new-service.example/v1", "brand-new", ""))

    assert res["ok"] is False, res
    assert res["status"] == "not_configured", res
    assert res["error"], res
    assert calls == [], calls


def test_service_saved_endpoint_without_own_key_is_not_configured(monkeypatch):
    """F1: saved service base/model + missing own key → no provider call."""
    values = _empty_service_values({
        "models.service_primary_base_url": "https://service.example/v1",
        "models.service_primary_model_name": "service-main",
    })
    _patch_hot(monkeypatch, values)
    calls = _record_post(monkeypatch)

    res = asyncio.run(llm_probe.probe_block("service_primary"))

    assert res["ok"] is False, res
    assert res["status"] == "not_configured", res
    assert calls == [], calls


def test_service_empty_profile_is_not_answers_success(monkeypatch):
    """F1: unconfigured service card must not turn green on answers route."""
    _patch_hot(monkeypatch, _empty_service_values())
    calls = _record_post(monkeypatch)

    res = asyncio.run(llm_probe.probe_block("service"))

    assert res["ok"] is False, res
    assert res["status"] == "not_configured", res
    assert "answers-main" not in json.dumps(res)
    assert calls == [], calls


def test_ui_supplied_key_still_probes_before_save(monkeypatch):
    _patch_hot(monkeypatch, _empty_service_values())
    calls = _record_post(monkeypatch, _chat_payload("brand-new"))

    res = asyncio.run(llm_probe.probe_block(
        "service_primary", "https://new-service.example/v1", "brand-new",
        "ui-key"))

    assert res["ok"] is True, res
    assert len(calls) == 1, calls
    assert calls[0]["url"] == (
        "https://new-service.example/v1/chat/completions")
    assert calls[0]["headers"]["Authorization"] == "Bearer ui-key"
    assert "answers-key" not in json.dumps(res)


def test_service_reserve_only_does_not_borrow_primary_or_answers(monkeypatch):
    values = _values({
        "models.service_reserve_base_url": "https://reserve-only.example/v1",
        "models.service_reserve_model_name": "reserve-only",
        "keys.service_reserve_api_key": "",
    })
    _patch_hot(monkeypatch, values)
    calls = _record_post(monkeypatch)

    res = asyncio.run(llm_probe.probe_block("service_reserve"))

    assert res["ok"] is False, res
    assert res["status"] == "not_configured", res
    assert res["model"] == "reserve-only", res
    assert calls == [], calls


def test_runtime_service_inheritance_still_resolves_answers(monkeypatch):
    """Probe isolation must not change runtime Service → Answers inheritance."""
    _patch_hot(monkeypatch, _empty_service_values())

    profiles = model_slots.resolve_text_profiles()

    assert profiles["service_profiles"][0].configured is False
    assert [profile.model for profile in profiles["service"]] == [
        "answers-main"]


def test_service_reserve_only_with_own_key_works(monkeypatch):
    values = _empty_service_values({
        "models.service_reserve_base_url": "https://reserve-only.example/v1",
        "models.service_reserve_model_name": "reserve-only",
        "keys.service_reserve_api_key": "reserve-key",
    })
    _patch_hot(monkeypatch, values)
    seen = _patch_post(monkeypatch, _chat_payload("reserve-only"))

    res = asyncio.run(llm_probe.probe_block("service_reserve"))

    assert res["ok"] is True, res
    assert seen["url"] == "https://reserve-only.example/v1/chat/completions"
    assert _auth(seen) == "Bearer reserve-key"
    assert "reserve-key" not in json.dumps(res)


def test_service_primary_uses_saved_profile_and_key(monkeypatch):
    _patch_hot(monkeypatch, _values())
    seen = _patch_post(monkeypatch, _chat_payload("service-main"))

    res = asyncio.run(llm_probe.probe_block("service_primary"))

    assert res["ok"] is True, res
    assert res["status"] == "ok"
    assert res["model"] == "service-main"
    assert seen["url"] == "https://service.example/v1/chat/completions"
    assert seen["body"]["model"] == "service-main"
    assert _auth(seen) == "Bearer service-key"
    assert "service-key" not in json.dumps(res)


def test_service_reserve_uses_saved_profile_and_key(monkeypatch):
    _patch_hot(monkeypatch, _values())
    seen = _patch_post(monkeypatch, _chat_payload("service-reserve"))

    res = asyncio.run(llm_probe.probe_block("service_reserve"))

    assert res["ok"] is True, res
    assert seen["url"] == "https://service-fb.example/v1/chat/completions"
    assert seen["body"]["model"] == "service-reserve"
    assert _auth(seen) == "Bearer service-fb-key"
    assert "service-fb-key" not in json.dumps(res)


def test_service_without_dedicated_profile_is_not_configured(monkeypatch):
    """Runtime Service inherits Answers, but the Service probe must not."""
    _patch_hot(monkeypatch, _empty_service_values())
    calls = _record_post(monkeypatch)

    res = asyncio.run(llm_probe.probe_block("service_primary"))

    assert res["ok"] is False, res
    assert res["status"] == "not_configured", res
    assert calls == [], calls


def test_direct_and_answers_aliases_resolve_answers_profiles(monkeypatch):
    _patch_hot(monkeypatch, _values())
    seen = _patch_post(monkeypatch, _chat_payload("answers-main"))

    res = asyncio.run(llm_probe.probe_block("answers"))

    assert res["ok"] is True, res
    assert seen["url"] == "https://answers.example/v1/chat/completions"
    assert seen["body"]["model"] == "answers-main"
    assert _auth(seen) == "Bearer answers-key"


def test_connection_ref_resolves_endpoint_model_and_key(monkeypatch):
    values = _values({
        "models.text_connections": json.dumps([{
            "id": "cfast1",
            "name": "Fast provider",
            "base_url": "https://fast.example/v1",
            "model": "fast-model",
        }]),
        "keys.text_connection_cfast1_api_key": "fast-key",
    })
    _patch_hot(monkeypatch, values)
    seen = _patch_post(monkeypatch, _chat_payload("fast-model"))

    res = asyncio.run(llm_probe.probe_block("connection:cfast1"))

    assert res["ok"] is True, res
    assert seen["url"] == "https://fast.example/v1/chat/completions"
    assert seen["body"]["model"] == "fast-model"
    assert _auth(seen) == "Bearer fast-key"
    assert "fast-key" not in json.dumps(res)


def test_unknown_connection_ref_is_not_configured_not_unknown(monkeypatch):
    _patch_hot(monkeypatch, _values())

    res = asyncio.run(llm_probe.probe_block("connection:missing1"))

    assert res["ok"] is False
    assert res["status"] == "not_configured"
    assert res["error"] != "неизвестный блок"


def test_task_primary_and_reserve_use_assignment_refs(monkeypatch):
    values = _values({
        "models.text_task_routes": json.dumps({
            "direct.react": {
                "mode": "own",
                "primary": "service.primary",
                "reserve": "answers.primary",
            },
        }),
    })
    _patch_hot(monkeypatch, values)
    primary_seen = _patch_post(monkeypatch, _chat_payload("service-main"))

    primary = asyncio.run(llm_probe.probe_block("task:direct.react"))

    assert primary["ok"] is True, primary
    assert primary_seen["body"]["model"] == "service-main"
    assert _auth(primary_seen) == "Bearer service-key"

    reserve_seen = _patch_post(monkeypatch, _chat_payload("answers-main"))
    reserve = asyncio.run(llm_probe.probe_block("task:direct.react:reserve"))

    assert reserve["ok"] is True, reserve
    assert reserve_seen["body"]["model"] == "answers-main"
    assert _auth(reserve_seen) == "Bearer answers-key"


def test_task_connection_ref_resolves_connection_profile(monkeypatch):
    values = _values({
        "models.text_connections": json.dumps([{
            "id": "cfast1",
            "name": "Fast provider",
            "base_url": "https://fast.example/v1",
            "model": "fast-model",
        }]),
        "keys.text_connection_cfast1_api_key": "fast-key",
        "models.text_task_routes": json.dumps({
            "direct.writer": {"mode": "own", "primary": "connection:cfast1"},
        }),
    })
    _patch_hot(monkeypatch, values)
    seen = _patch_post(monkeypatch, _chat_payload("fast-model"))

    res = asyncio.run(llm_probe.probe_block("direct.writer"))

    assert res["ok"] is True, res
    assert seen["url"] == "https://fast.example/v1/chat/completions"
    assert seen["body"]["model"] == "fast-model"
    assert _auth(seen) == "Bearer fast-key"


def test_explicit_ui_values_win_over_resolved_profile(monkeypatch):
    _patch_hot(monkeypatch, _values())
    seen = _patch_post(monkeypatch, _chat_payload("typed-model"))

    res = asyncio.run(llm_probe.probe_block(
        "service_primary", "https://typed.example/v1", "typed-model",
        "typed-key"))

    assert res["ok"] is True, res
    assert seen["url"] == "https://typed.example/v1/chat/completions"
    assert seen["body"]["model"] == "typed-model"
    assert _auth(seen) == "Bearer typed-key"


def test_unknown_block_still_unknown(monkeypatch):
    _patch_hot(monkeypatch, _values())
    for block in ("llm_guard", "service_typo", "task:not.a.task"):
        res = asyncio.run(llm_probe.probe_block(block, "https://x/v1", "m", "k"))
        assert res["ok"] is False, (block, res)
        assert res["error"] == "неизвестный блок", (block, res)


def test_chat_missing_choices_is_invalid_response(monkeypatch):
    _patch_hot(monkeypatch, _values())
    _patch_post(monkeypatch, {})

    res = asyncio.run(llm_probe.probe_block("service_primary"))

    assert res["ok"] is False, res
    assert res["status"] == "invalid_response"


def test_chat_empty_choices_and_content_are_empty_response(monkeypatch):
    _patch_hot(monkeypatch, _values())
    for payload in ({"choices": []},
                    {"choices": [{"message": {"content": "   "}}]}):
        _patch_post(monkeypatch, payload)
        res = asyncio.run(llm_probe.probe_block("service_primary"))
        assert res["ok"] is False, (payload, res)
        assert res["status"] == "empty_response", (payload, res)


def test_reasoning_only_completion_is_honest_nonfatal_success(monkeypatch):
    """RED on 2.58.289: nemotron returned content=None + finish_reason=length
    after spending the 32-token budget on reasoning. The endpoint/model/key
    demonstrably work, so this must not be reported as ``empty_response``.
    """
    _patch_hot(monkeypatch, _values())
    _patch_post(monkeypatch, _reasoning_payload("service-main"))

    res = asyncio.run(llm_probe.probe_block("service_primary"))

    assert res["ok"] is True, res
    assert res["status"] == "reasoning_only", res
    assert res["http_status"] == 200, res
    assert "reasoning" in res.get("note", "").lower(), res
    assert res["requested_model"] == "service-main"
    assert res["model"] == "service-main"


def test_reasoning_only_accepts_provider_aliases_and_usage(monkeypatch):
    """Reasoning draft lives under different provider fields / usage counters."""
    _patch_hot(monkeypatch, _values())
    payloads = (
        _reasoning_payload("service-main", reasoning="thought",
                           reasoning_key="reasoning_content"),
        _reasoning_payload("service-main", reasoning="thought",
                           reasoning_key="thinking"),
        # Some providers strip the draft but still report reasoning tokens.
        _reasoning_payload("service-main", reasoning=None,
                           usage_reasoning=31),
    )
    for payload in payloads:
        _patch_post(monkeypatch, payload)
        res = asyncio.run(llm_probe.probe_block("service_primary"))
        assert res["ok"] is True, (payload, res)
        assert res["status"] == "reasoning_only", (payload, res)


def test_reasoning_only_accepts_any_provider_model_id(monkeypatch):
    """MODEL-PROVIDER-COMPATIBILITY: a reasoning-only answer is functional
    success even when the provider reports an alias/version/internal id."""
    _patch_hot(monkeypatch, _values())
    _patch_post(monkeypatch, _reasoning_payload("provider-runtime-xyz"))

    res = asyncio.run(llm_probe.probe_block("service_primary"))

    assert res["ok"] is True, res
    assert res["status"] == "reasoning_only", res
    assert res["requested_model"] == "service-main"
    assert res["returned_model"] == "provider-runtime-xyz"


def test_empty_answer_without_reasoning_stays_empty_response(monkeypatch):
    """Honesty guard: length-truncated but no reasoning evidence is empty."""
    _patch_hot(monkeypatch, _values())
    payloads = (
        {
            "model": "service-main",
            "choices": [{"finish_reason": "length",
                         "message": {"content": None}}],
        },
        # Usage counters alone with no message object is not a legitimate
        # completion shape — do not turn malformed payloads into success.
        {
            "model": "service-main",
            "choices": [{"finish_reason": "length"}],
            "usage": {"completion_tokens_details": {"reasoning_tokens": 31}},
        },
    )
    for payload in payloads:
        _patch_post(monkeypatch, payload)
        res = asyncio.run(llm_probe.probe_block("service_primary"))
        assert res["ok"] is False, (payload, res)
        assert res["status"] == "empty_response", (payload, res)
        assert "note" not in res, (payload, res)


def test_invalid_json_is_not_ok(monkeypatch):
    _patch_hot(monkeypatch, _values())
    _patch_post(monkeypatch, ValueError("not json"))

    res = asyncio.run(llm_probe.probe_block("service_primary"))

    assert res["ok"] is False, res
    assert res["status"] == "invalid_response"


def test_embeddings_missing_vector_is_not_ok(monkeypatch):
    class _RespEmb:
        status_code = 200
        text = ""

        def json(self):
            return {"model": "emb", "data": [{"embedding": []}]}

    async def fake_post(client, url, headers, body):
        return _RespEmb()

    monkeypatch.setattr(llm_probe, "_post_json", fake_post)
    res = asyncio.run(llm_probe.probe_openai(
        "https://x/v1", "k", "emb", kind="embeddings"))

    assert res["ok"] is False, res
    assert res["status"] == "empty_response"


def test_different_provider_model_id_is_plain_success(monkeypatch):
    """Returned id is diagnostic metadata, not a connectivity gate."""
    _patch_hot(monkeypatch, _values())
    _patch_post(monkeypatch, _chat_payload("other-model"))

    res = asyncio.run(llm_probe.probe_block("service_primary"))

    assert res["ok"] is True, res
    assert res["status"] == "ok"
    assert res["requested_model"] == "service-main"
    assert res["returned_model"] == "other-model"
    assert "error" not in res


def test_long_provider_model_id_is_informational(monkeypatch):
    long_model = "x" * 1000
    _patch_hot(monkeypatch, _values())
    _patch_post(monkeypatch, _chat_payload(long_model))

    res = asyncio.run(llm_probe.probe_block("service_primary"))

    assert res["ok"] is True, res
    assert res["status"] == "ok"
    assert res["returned_model"] == long_model
    assert "error" not in res


def test_http_error_body_is_preserved_and_sanitized(monkeypatch):
    secret = "sk-super-secret"

    async def fake_post(client, url, headers, body):
        return _Resp(status_code=401, text=f"bad key {secret}")

    monkeypatch.setattr(llm_probe, "_post_json", fake_post)
    res = asyncio.run(llm_probe.probe_openai(
        "https://x/v1", secret, "m", kind="chat"))

    assert res["ok"] is False
    assert res["status"] == "error"
    assert res["http_status"] == 401
    assert "***" in res["error"]
    assert secret not in json.dumps(res)


def test_chat_probe_uses_reasoning_safe_token_cap(monkeypatch):
    """max_tokens=1/32 made OpenRouter reasoning models return empty content."""
    _patch_hot(monkeypatch, _values())
    seen = _patch_post(monkeypatch, _chat_payload("service-main"))

    asyncio.run(llm_probe.probe_block("service_primary"))

    # Diagnostic output budget, large enough for a reasoning model to also
    # emit final content. Not a product quota.
    assert seen["body"]["max_tokens"] == 256


def test_stt_accepts_empty_transcript_not_missing_response(monkeypatch):
    payload = {"text": ""}
    async def fake_multipart(client, url, headers, data, files):
        return _Resp(status_code=200, payload=payload)

    monkeypatch.setattr(llm_probe, "_post_multipart", fake_multipart)
    res = asyncio.run(llm_probe.probe_openai(
        "https://api.groq.com/openai/v1", "gsk", "whisper-large-v3",
        kind="stt"))

    assert res["ok"] is True, res
    assert res["status"] == "ok"
    payload.clear()
    bad = asyncio.run(llm_probe.probe_openai('https://provider.example', 'test', 'speech', kind='stt'))
    assert not bad['ok'] and bad['status'] == 'invalid_response'


def test_api_llm_test_accepts_service_blocks_with_saved_key(client, monkeypatch):
    """The exact UI call: POST /api/llm/test with the card block id only."""
    from web.api import routes

    _patch_hot(monkeypatch, _values())
    routes.reset_llm_test_rate_limit()

    cases = (
        ("service_primary", "service-main", "https://service.example/v1",
         "service-key"),
        ("service_reserve", "service-reserve", "https://service-fb.example/v1",
         "service-fb-key"),
    )
    for block, expected_model, expected_base, secret in cases:
        seen = _patch_post(monkeypatch, _chat_payload(expected_model))
        resp = client.post(
            "/api/llm/test",
            json={"block": block, "base_url": "", "model": "", "api_key": ""},
            headers=_hdr(ADMIN_ID),
        )
        assert resp.status_code == 200, (block, resp.text)
        body = resp.json()
        assert body["ok"] is True, (block, body)
        assert body["status"] == "ok", (block, body)
        assert body["model"] == expected_model, (block, body)
        assert seen["url"] == expected_base + "/chat/completions", block
        assert _auth(seen) == "Bearer " + secret, block
        assert secret not in resp.text, block
