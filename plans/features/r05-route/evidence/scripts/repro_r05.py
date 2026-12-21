"""R05-ROUTE baseline reproduction (no secrets, no network).

Reproduces production effective configuration shape (sanitized):
  * active chat primary nano-gpt.com, explicit answers reserve APINet deepseek service primary OpenRouter;
  * active embeddings on NanoGPT + Google fallback;
  * stale environment EMBEDDING_BASE_URL = APINet (inactive default).
Expected after fix: reserve chat-capable, no embedding_only_endpoint local denial.
"""
from __future__ import annotations
import json
import sys
from types import SimpleNamespace

from config.settings import settings
from services import model_slots
from services import provider_routing as routing
from services import llm_probe

# Sanitized effective production-like config (no real keys/secrets).
VALUES = {
    "models.llm_base_url": "https://nano-gpt.com/api/v1",
    "models.llm_model_name": "deepseek/deepseek-v4.1-flash-1017-uncensored",
    "keys.llm_api_key": "test-main-key",
    "models.llm_fallback_base_url": "https://apinet.cloud/v1",
    "models.llm_fallback_model": "deepseek-v4.1-flash",
    "models.llm_fallback_display_name": "Deepseek Apinet",
    "keys.llm_fallback_api_key": "test-reserve-key",
    "models.service_primary_base_url": "https://openrouter.ai/api/v1",
    "models.service_primary_model_name": "nvidia/nemotron-3-ultra-550b-a55b:free",
    "keys.service_primary_api_key": "test-service-key",
    "models.embedding_base_url": "https://api.nano-gpt.com/api/v1",
    "models.embedding_model_name": "gemini-embedding-001",
    "keys.embedding_api_key": "test-embed-key",
    "models.embedding_fallback_base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
    "models.embedding_fallback_model": "gemini-embedding-001",
    "keys.embedding_fallback_api_key": "test-google-key",
    "models.embedding_fallback1_base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
    "models.embedding_fallback1_model": "gemini-embedding-001",
    "models.embedding_fallback2_base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
    "models.embedding_fallback2_model": "gemini-embedding-001",
}


def hot_get(key, default=None):
    return VALUES.get(key, default)


def main():
    settings_obj = SimpleNamespace(
        EMBEDDING_BASE_URL="https://apinet.cloud/v1",  # stale env default
        EMBEDDING_MODEL_NAME="gemini-embedding-001",
        EMBEDDING_FALLBACK_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai",
        LLM_BASE_URL="https://nano-gpt.com/api/v1",
        LLM_MODEL_NAME="deepseek/deepseek-v4.1-flash-1017-uncensored",
        LLM_FALLBACK_BASE_URL="https://api.deepseek.com",  # stale env fallback
        LLM_FALLBACK_MODEL="deepseek-v4-flash",
    )
    caps = routing.configured_endpoint_capabilities(hot_get=hot_get,
                                                    settings_obj=settings_obj)
    denial = routing.chat_capability_denial(
        "https://apinet.cloud/v1", hot_get=hot_get,
        settings_obj=settings_obj)
    profiles = model_slots.resolve_text_profiles(hot_get=hot_get,
                                                 settings_obj=settings_obj)
    probe_calls = []

    import asyncio
    async def fake_post(client, url, headers, body):
        probe_calls.append({"url": url, "model": body.get("model")})
        return SimpleNamespace(status_code=200, text="", headers={},
            json=lambda: {"choices": [{"message": {"content": "pong"},
                                       "finish_reason": "stop"}]})
    llm_probe._post_json = fake_post
    # Do not rely on actual settings cache; patch probe helper to use same values
    orig = routing.chat_capability_denial
    routing.chat_capability_denial = lambda base, **kw: orig(base, hot_get=hot_get, settings_obj=settings_obj)
    try:
        probe = asyncio.run(llm_probe.probe_block(
            "direct_fallback", "https://apinet.cloud/v1",
            "deepseek-v4.1-flash", "test-reserve-key"))
    finally:
        routing.chat_capability_denial = orig

    report = {
        "caps": {k: sorted(v) for k, v in caps.items()},
        "reserve_denial": denial,
        "answers_chain": [{"name": p.name, "model": p.model, "base_url": p.base_url}
                          for p in profiles["answers"]],
        "service_chain": [{"name": p.name, "model": p.model, "base_url": p.base_url}
                          for p in profiles["service"]],
        "probe_block_direct_fallback": probe,
        "probe_http_calls": probe_calls,
        "verdict": "FAIL_REPRODUCED" if (denial or
            probe.get("status") == "unsupported_capability") else "OK",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["verdict"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
