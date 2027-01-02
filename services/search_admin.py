"""Server-side Search module admin data (status, real probe, real test run,
trace) over the single existing SearchAggregator and existing events layer.

No new database/DDL/secret store: secret values are never returned (only
``configured``/masked ``last4`` where permitted); traces reuse existing
``mca_events`` plus the run result returned to the caller.
"""
from __future__ import annotations

import asyncio
import dataclasses
import datetime
import os
import time
import uuid
from typing import Any

from config.settings import settings
from services import hot_config as hot
from services.search_hits import (
    Deadline,
    SearchRequest,
    StrategyOverride,
)
from services.search_providers.registry import (
    implemented_specs,
    provider_key_registry,
)

_active_aggregator: Any = None
_RUN_HISTORY: dict[str, dict[str, Any]] = {}
_ACTIVE_TASKS: dict[str, asyncio.Event] = {}


def register_aggregator(aggregator) -> None:
    global _active_aggregator
    _active_aggregator = aggregator


def get_aggregator():
    global _active_aggregator
    if _active_aggregator is None:
        from services.search_aggregator import SearchAggregator
        _active_aggregator = SearchAggregator()
    return _active_aggregator


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(
        timespec="seconds")


def _masked_key_info(aggregator, pg_key: str) -> dict[str, Any]:
    if not pg_key:
        return {"configured": False, "last4": None}
    try:
        value = str(aggregator._resolve_key(pg_key) or "")
    except Exception:
        value = ""
    configured = bool(value.strip())
    last4 = value[-4:] if len(value) > 4 else None
    return {"configured": configured, "last4": last4}


async def _master_state(chat_id: int | None) -> dict[str, Any]:
    from services import feature_gates
    from services import chat_params
    try:
        enabled = await feature_gates.module_enabled(
            chat_id, module_id="search")
    except Exception:
        enabled = False
    source = "factory"
    try:
        value, src = await chat_params.get_chat_param_sourced(
            chat_id, "flags.search_enabled", settings.SEARCH_ENABLED)
        if src == "chat":
            source = "chat"
        elif src == "global":
            source = "global"
        elif os.getenv("SEARCH_ENABLED") not in (None, ""):
            source = "env"
        else:
            source = "factory"
    except Exception:
        pass
    return {
        "enabled": bool(enabled),
        "scope": "chat" if chat_id is not None else "global",
        "source": source,
        "catalog_link": "#/modules",
    }


async def status(chat_id: int | None = None) -> dict[str, Any]:
    from services import capability_registry as caps
    from services import search_limits
    aggregator = get_aggregator()
    master = await _master_state(chat_id)
    capability = await caps.resolve("web_search", chat_id=chat_id)
    providers: list[dict[str, Any]] = []
    for spec in implemented_specs():
        adapter = aggregator._adapters.get(spec.provider_id)
        configured = bool(adapter.is_configured()) if adapter else False
        blocked = aggregator._blocked_seconds(spec.provider_id, time.time())
        state = aggregator._provider_state.get(spec.provider_id) or {}
        if not configured:
            provider_status = "unconfigured"
            reason = "key_absent" if spec.requires_key else "unavailable"
        elif blocked > 0:
            provider_status = "temporarily_unavailable"
            reason = "retry_after" if state.get("retry_after_until", 0) > \
                time.time() else "circuit_open"
        else:
            provider_status = "ready"
            reason = ""
        row: dict[str, Any] = {
            "id": spec.provider_id,
            "title": spec.provider_id,
            "index_identity": spec.index_identity,
            "requires_key": bool(spec.requires_key),
            "keyless": not bool(spec.requires_key),
            "free_mode": bool(spec.free_mode),
            "capabilities": list(spec.capabilities),
            "status": provider_status,
            "reason": reason,
            "retry_after_seconds": (round(blocked, 1)
                                    if blocked > 0 else None),
            "failures": int(state.get("consecutive_failures", 0) or 0),
            "quota_state": "unknown",
            "quota_note": "unknown != unlimited",
        }
        if spec.requires_key and spec.pg_key:
            row["key"] = _masked_key_info(aggregator, spec.pg_key)
        providers.append(row)
    counts = {
        "ready": sum(1 for p in providers if p["status"] == "ready"),
        "without_key": sum(1 for p in providers
                           if p["status"] == "unconfigured"
                           and p["requires_key"]),
        "unavailable": sum(1 for p in providers
                           if p["status"] == "temporarily_unavailable"),
        "quota_exhausted": 0,
    }
    route_applicability = [
        {"route": "direct", "applies": "web discovery/read via ToolRouter"},
        {"route": "initiative", "applies": "shared ToolRouter"},
        {"route": "smartsearch",
         "applies": "SearchService digest; SmartSearch-only limits"},
        {"route": "factcheck", "applies": "canonical FC retrieval"},
        {"route": "web_read", "applies": "address URL via fetch_article"},
        {"route": "manual_test", "applies": "explicit diagnostics only"},
    ]
    last_runs = list(_RUN_HISTORY.values())[-5:]
    last_brief = None
    if last_runs:
        run = last_runs[-1]
        last_brief = {
            "run_id": run.get("run_id"),
            "route": run.get("route"),
            "stop_reason": run.get("stop_reason"),
            "providers": run.get("providers", []),
            "hits": run.get("hits", 0),
            "unique": run.get("unique", 0),
            "read": run.get("read", 0),
            "created_at": run.get("created_at"),
        }
    mode_info = {}
    for name, resolver in (
        ("response", search_limits.resolve_response_mode),
        ("cooldown", search_limits.resolve_cooldown_mode),
        ("context", search_limits.resolve_context_mode),
        ("candidates", search_limits.resolve_candidates_mode),
        ("capacity", search_limits.resolve_capacity_mode),
        ("deadline", search_limits.resolve_deadline_mode),
    ):
        try:
            res = await resolver(chat_id)
            mode_info[name] = res.as_dict()
        except Exception:
            mode_info[name] = {"mode": "unknown"}
    return {
        "ok": True,
        "checked_at": _now_iso(),
        "chat_id": chat_id,
        "master": master,
        "capability": {
            "status": str(getattr(capability, "status", "") or ""),
            "reason_code": str(getattr(capability, "reason_code", "") or ""),
            "detail": str(getattr(capability, "detail", "") or ""),
            "tool_name": str(getattr(capability, "tool_name", "") or ""),
            "tryable": bool(getattr(capability, "tryable", False)),
        },
        "providers": providers,
        "provider_counts": counts,
        "route_applicability": route_applicability,
        "last_run": last_brief,
        "modes": mode_info,
        "key_registry": [dict(row) for row in provider_key_registry()],
        "quota_note": "Провайдер не сообщил квоту — состояние unknown, "
                      "не безлимит.",
    }


async def probe_provider(provider_id: str) -> dict[str, Any]:
    aggregator = get_aggregator()
    pid = str(provider_id or "").strip()
    outcome = await aggregator.probe_provider(pid)
    return {"ok": outcome.status == "ok",
            "checked_at": _now_iso(),
            **dataclasses.asdict(outcome)}


async def run_test(
    *,
    query: str,
    route: str = "manual_test",
    intent_class: str = "general",
    provider: str | None = None,
    site: str | None = None,
    region: str | None = None,
    language: str | None = None,
    freshness: str | None = None,
    chat_id: int | None = None,
) -> dict[str, Any]:
    from services import feature_gates
    from services import mca_events
    from services import search_limits
    run_id = "srch_" + uuid.uuid4().hex[:16]
    gated = await feature_gates.module_enabled(chat_id, module_id="search")
    if not gated:
        result = {
            "ok": False, "run_id": run_id, "status": "disabled",
            "error_code": "module_disabled",
            "events": [], "sources": [], "created_at": _now_iso(),
        }
        _RUN_HISTORY[run_id] = result
        return result
    aggregator = get_aggregator()
    override = None
    if provider:
        override = StrategyOverride(
            mode="manual", provider_ids=(str(provider),),
            source="manual_test", validated=True)
    deadline_res = await search_limits.resolve_search_deadline(chat_id)
    deadline = search_limits.deadline_from_mode_resolution(deadline_res)
    request = SearchRequest(
        request_id=run_id,
        route=route if route in (
            "direct", "initiative", "smartsearch", "factcheck", "web_read",
            "manual_test") else "manual_test",
        query=str(query or ""),
        intent_class=intent_class if intent_class in (
            "general", "fresh_news", "technical", "regional_ru",
            "claim_check", "science", "url_read", "chat_memory", "unknown")
        else "general",
        language=language,
        region=region,
        freshness=freshness if freshness in (
            "day", "week", "month", "year", "any") else None,
        site=site,
        strategy_override=override,
        deadline=deadline,
    )
    cancel_event = asyncio.Event()
    _ACTIVE_TASKS[run_id] = cancel_event
    trace: dict[str, Any] = {}
    events: list[dict[str, Any]] = []

    def _emit(name: str, outcome: str, **fields) -> None:
        event = mca_events.emit_mca_event(
            name, outcome=outcome, component="search", trace_id=run_id,
            pipeline_run_id=run_id, **fields)
        if event:
            events.append({
                "event": name, "outcome": outcome, "ts": event.get("ts"),
                "fields": {k: v for k, v in fields.items()
                           if k in ("provider", "duration_ms", "stage",
                                    "reason_code", "usage_json")},
            })

    _emit("SEARCH_PLAN", "start", stage="plan",
          entity_ids={"route": request.route, "intent": request.intent_class})
    started = time.monotonic()
    try:
        batch = await aggregator.search_batch(
            request, trace=trace,
            cancel_check=cancel_event.is_set)
    except TypeError:
        # Aggregator doubles without cancel_check keyword.
        batch = await aggregator.search_batch(request, trace=trace)
    finally:
        _ACTIVE_TASKS.pop(run_id, None)
    cancelled = cancel_event.is_set()
    duration_ms = int((time.monotonic() - started) * 1000)
    providers_seen: list[str] = []
    for outcome in batch.outcomes or ():
        providers_seen.append(outcome.provider)
        _emit("SEARCH_PROVIDER_ATTEMPT",
              "success" if outcome.status == "ok" else
              "skipped" if outcome.status in ("skipped", "empty") else "failed",
              stage="provider", provider=outcome.provider,
              duration_ms=outcome.latency_ms,
              reason_code=("rate_limit"
                           if outcome.status == "rate_limited"
                           else "timeout" if outcome.status == "timeout"
                           else "provider_error"
                           if outcome.status not in ("ok", "empty")
                           else ""))
    _emit("SEARCH_MERGE", "success" if batch.merged_hits else "skipped",
          stage="merge", entity_ids={
              "hits": len(batch.hits or ()),
              "merged": len(batch.merged_hits or ()),
              "ranked": len(batch.ranked_hits or ()),
          })
    _emit("SEARCH_STOP",
          "cancelled" if cancelled else
          "success" if batch.stop_reason in ("sufficient", "needs_followup")
          else "skipped",
          stage="stop", reason_code="",
          entity_ids={"stop_reason": str(batch.stop_reason or "")})
    sources = [{
        "hit_id": h.hit_id,
        "title": h.title,
        "url": h.url,
        "canonical_url": h.canonical_url,
        "provider": h.provider,
        "upstream_index": h.upstream_index,
        "index_identity": h.index_identity,
        "independence_known": h.independence_known,
        "snippet": h.snippet,
        "published_at": h.published_at,
        "published_at_source": h.published_at_source,
        "retrieved_at": h.retrieved_at,
        "discovered_at": h.discovered_at,
        "read_level": h.read_level,
        "epistemic_state": h.epistemic_state,
        "status": h.status,
        "cluster_id": str((h.full_source_pointer or {}).get("cluster_id", "")),
    } for h in (batch.ranked_hits or ())]
    result = {
        "ok": not cancelled and bool(sources),
        "run_id": run_id,
        "status": "cancelled" if cancelled else "completed",
        "route": request.route,
        "query": request.query,
        "created_at": _now_iso(),
        "duration_ms": duration_ms,
        "stop_reason": str(batch.stop_reason or ""),
        "cancelled": cancelled,
        "providers": list(dict.fromkeys(providers_seen)),
        "selected_indexes": list(trace.get("selected_indexes") or ()),
        "hits": len(batch.hits or ()),
        "unique": len(batch.merged_hits or ()),
        "read": sum(1 for s in sources if s["read_level"] in (
            "fetched", "parsed", "selected")),
        "events": events,
        "sources": sources,
        "coverage": dataclasses.asdict(batch.coverage),
        "novelty": dataclasses.asdict(batch.novelty),
        "outcomes": [dataclasses.asdict(o) for o in batch.outcomes],
        "limitations": list(batch.limitations or ()),
        "usage": dict(batch.usage or {}),
        "real_quota_notice": ("Тестовый запуск реально обращается к "
                              "выбранным провайдерам и расходует их квоту."),
    }
    _RUN_HISTORY[run_id] = result
    return result


def cancel_run(run_id: str) -> dict[str, Any]:
    event = _ACTIVE_TASKS.get(str(run_id or ""))
    if event is None:
        return {"ok": False, "run_id": run_id,
                "status": "not_running"}
    event.set()
    return {"ok": True, "run_id": run_id, "status": "cancel_requested"}


def get_run(run_id: str) -> dict[str, Any] | None:
    return _RUN_HISTORY.get(str(run_id or ""))


def list_runs(*, route: str | None = None, since: int | None = None,
              limit: int = 50) -> list[dict[str, Any]]:
    rows = list(_RUN_HISTORY.values())
    if route:
        rows = [r for r in rows if r.get("route") == route]
    if since:
        rows = [r for r in rows if _created_epoch(r) >= int(since)]
    rows = sorted(rows, key=lambda r: _created_epoch(r), reverse=True)
    return rows[:max(1, min(200, int(limit)))]


def _created_epoch(run: dict[str, Any]) -> int:
    try:
        return int(datetime.datetime.fromisoformat(
            str(run.get("created_at"))).timestamp())
    except Exception:
        return 0


def reset_runtime_for_tests() -> None:
    global _active_aggregator
    _active_aggregator = None
    _RUN_HISTORY.clear()
    _ACTIVE_TASKS.clear()
