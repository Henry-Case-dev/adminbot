# -*- coding: utf-8 -*-
"""LVS-L1-07/08/10 read-only probe (no network, no prod, no DB/LLM calls).

Deterministic catalog fixtures patch ``services.model_capacity._http_get_json``.
Prints one JSON document to stdout: capability/route/context-budget payloads
with provenance fields exactly as deployed SHA returns them.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import services.model_capacity as mc          # noqa: E402
from services import direct_l1 as l1          # noqa: E402


def _sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def _reset() -> None:
    mc.invalidate_capacity_cache()
    mc._WINDOW_CACHE.clear()
    mc._WARNED_UNKNOWN.clear()
    mc.clear_proven_limits()


def _catalog(payload, calls=None):
    async def _get(url, *, headers=None):
        if calls is not None:
            calls.append(str(url))
        return payload
    return _get


def _cap_fields(cap) -> dict:
    row = cap.as_event_fields()
    row.update({
        "max_output": cap.max_output,
        "context_window": cap.context_window,
        "source": cap.source,
        "confidence": cap.confidence,
        "window_verified": cap.window_verified,
        "estimated": cap.estimated,
        "output_field_source": cap.output_field_source,
        "max_output_source": getattr(cap, "max_output_source", None),
    })
    return row


async def _probe_capability(base_url: str, model: str, payload) -> dict:
    _reset()
    calls: list[str] = []
    original = mc._http_get_json
    mc._http_get_json = _catalog(payload, calls)
    try:
        cap = await mc.resolve_model_capability(base_url, model)
    finally:
        mc._http_get_json = original
    out = _cap_fields(cap)
    out["catalog_requests"] = len(calls)
    out["requested_model"] = model
    out["requested_base_url"] = base_url
    return out


async def _probe_route(base_url: str, model: str, payload) -> dict:
    _reset()
    original = mc._http_get_json
    mc._http_get_json = _catalog(payload)
    try:
        slot = l1.L1ModelSlot(base_url=base_url, model=model,
                              api_key="test-key", dedicated=True)
        route = await l1.resolve_l1_route(slot)
    finally:
        mc._http_get_json = original
    return {
        "route": route.as_event_fields(),
        "usable": route.usable,
        "budget_vs_512": route.max_output_tokens,
        "timeout_seconds": route.timeout_seconds,
        "deadline_seconds": route.deadline_seconds,
        "model_substituted": route.model != model,
    }


async def _probe_context_budget(base_url: str, model: str, payload) -> dict:
    _reset()
    original = mc._http_get_json
    mc._http_get_json = _catalog(payload)
    try:
        budget, meta = await l1.resolve_l1_context_budget(
            base_url=base_url, model=model, mandatory_tokens=0)
    finally:
        mc._http_get_json = original
    return {"budget": budget, "meta": meta}


async def _probe_proven() -> dict:
    base_url = "https://example.invalid/v1"
    model = "unknown-model-xyz"
    before = await _probe_capability(base_url, model, {"data": []})
    _reset()
    mc.record_proven_limit(base_url, model, 200_000,
                           reason="context_length_exceeded")
    original = mc._http_get_json
    mc._http_get_json = _catalog({"data": []})
    try:
        cap = await mc.resolve_model_capability(base_url, model)
        route = await l1.resolve_l1_route(l1.L1ModelSlot(
            base_url=base_url, model=model, api_key="test-key",
            dedicated=True))
    finally:
        mc._http_get_json = original
    after = _cap_fields(cap)
    after["route"] = route.as_event_fields()
    after["proven_limit"] = cap.proven_limit
    return {"before_unknown": before, "after_proven_200k": after}


async def main() -> dict:
    nano = "https://nano-gpt.com/api/v1"
    openrouter = "https://openrouter.ai/api/v1"

    return {
        "deployed_sha": _sha(),
        "app_version": getattr(__import__("config.settings", fromlist=["settings"]), "APP_VERSION", ""),
        "flags": {
            "capacity_resolver_enabled": mc.capacity_resolver_enabled(),
            "live_precedence_enabled": mc.live_precedence_enabled(),
            "developer_override": mc._developer_override_window(),
        },
        "capabilities": {
            "nanogpt_unknown_no_card": await _probe_capability(
                nano, "vendor/new-unknown-model", {"data": []}),
            "nanogpt_partial_window_only": await _probe_capability(
                nano, "vendor/partial-window",
                {"data": [{"id": "vendor/partial-window",
                           "context_length": 131072,
                           "capabilities": ["reasoning", "tools"]}]}),
            "nanogpt_partial_output_only": await _probe_capability(
                nano, "vendor/partial-output",
                {"data": [{"id": "vendor/partial-output",
                           "max_output_tokens": 4096,
                           "capabilities": ["reasoning"]}]}),
            "nanogpt_partial_caps_only": await _probe_capability(
                nano, "vendor/partial-caps",
                {"data": [{"id": "vendor/partial-caps",
                           "capabilities": {"reasoning": True,
                                            "tools": True},
                           "max_output_tokens": 2048}]}),
            "nanogpt_card_no_machine_fields": await _probe_capability(
                nano, "vendor/no-fields",
                {"data": [{"id": "vendor/no-fields", "name": "No Fields"}]}),
            "nanogpt_card_null_window": await _probe_capability(
                nano, "vendor/null-window",
                {"data": [{"id": "vendor/null-window",
                           "context_length": None,
                           "max_output_tokens": 4096}]}),
            "openrouter_public_context": await _probe_capability(
                openrouter, "vendor/public-model",
                {"data": [{"id": "vendor/public-model",
                           "context_length": 200000,
                           "top_provider": {"max_completion_tokens": 8192}}]}),
            "openrouter_public_context_no_output": await _probe_capability(
                openrouter, "vendor/public-model",
                {"data": [{"id": "vendor/public-model",
                           "context_length": 200000}]}),
        },
        "l1_route": {
            "unknown_no_card": await _probe_route(
                nano, "vendor/new-unknown-model", {"data": []}),
            "partial_output_only": await _probe_route(
                nano, "vendor/partial-output",
                {"data": [{"id": "vendor/partial-output",
                           "max_output_tokens": 4096,
                           "capabilities": ["reasoning"]}]}),
            "card_no_machine_fields": await _probe_route(
                nano, "vendor/no-fields",
                {"data": [{"id": "vendor/no-fields", "name": "No Fields"}]}),
            "openrouter_public_context": await _probe_route(
                openrouter, "vendor/public-model",
                {"data": [{"id": "vendor/public-model",
                           "context_length": 200000,
                           "top_provider": {"max_completion_tokens": 8192}}]}),
        },
        "l1_context_budget": {
            "unknown_no_card": await _probe_context_budget(
                nano, "vendor/new-unknown-model", {"data": []}),
        },
        "proven_limit": await _probe_proven(),
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main()), ensure_ascii=False, indent=2))
