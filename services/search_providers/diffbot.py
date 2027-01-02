"""Diffbot Web Search adapter (``DIFFBOT_TOKEN``; free credits, 5 req/min)."""
from __future__ import annotations

import time
from typing import Any

import httpx

from services.search_hits import (
    ProbeOutcome,
    ProviderOutcome,
    QueryVariant,
    SearchHit,
    SearchRequest,
)
from services.search_providers.base import (
    ProviderAdapter,
    deadline_exhausted,
    epoch_now,
    make_hit,
    normalize_date,
    outcome_from_exception,
    parse_json_response,
    probe_outcome_from_outcome,
)

DIFFBOT_URL = "https://api.diffbot.com/v3/search"
DIFFBOT_MAX_PER_WINDOW = 5
DIFFBOT_WINDOW_SECONDS = 60.0


class DiffbotAdapter(ProviderAdapter):
    provider_id = "diffbot"
    index_identity = "diffbot"
    requires_key = True
    free_mode = True
    capabilities = frozenset({"general", "technical", "fresh_news"})
    pg_key = "keys.diffbot_token"
    env_name = "DIFFBOT_TOKEN"
    default_timeout = 10.0

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._request_times: list[float] = []

    def _rate_gate(self) -> float:
        now = time.monotonic()
        cutoff = now - DIFFBOT_WINDOW_SECONDS
        self._request_times = [t for t in self._request_times if t > cutoff]
        if len(self._request_times) >= DIFFBOT_MAX_PER_WINDOW:
            oldest = min(self._request_times)
            return max(0.1, DIFFBOT_WINDOW_SECONDS - (now - oldest))
        return 0.0

    async def search(self, variant: QueryVariant, request: SearchRequest
                     ) -> tuple[ProviderOutcome, tuple[SearchHit, ...]]:
        return await self._search_internal(
            query=variant.text, request=request, variant=variant,
            round_index=0, probe_size=None)

    async def _search_internal(self, *, query: str, request: SearchRequest,
                               variant: QueryVariant, round_index: int = 0,
                               probe_size: int | None = None
                               ) -> tuple[ProviderOutcome, tuple[SearchHit, ...]]:
        key = self.resolve_key()
        if not key:
            return (self._base_outcome(
                status="not_configured", error_code="key_absent",
                round_index=round_index), ())
        if deadline_exhausted(request):
            return (self._base_outcome(
                status="timeout", error_code="deadline", round_index=round_index),
                ())
        timeout = self.timeout_for(request)
        if timeout <= 0.0:
            return (self._base_outcome(
                status="timeout", error_code="deadline", round_index=round_index),
                ())
        wait = self._rate_gate()
        if wait > 0.0:
            return (self._base_outcome(
                status="rate_limited", retry_after_seconds=wait,
                error_code="rate_limit_local_5_per_min",
                round_index=round_index), ())
        started = time.monotonic()
        self._request_times.append(started)
        params: dict[str, Any] = {"token": key, "query": query}
        if probe_size is not None:
            params["size"] = int(probe_size)
        if request.site:
            params["site"] = request.site
        client = await self.get_client()
        try:
            response = await client.get(
                DIFFBOT_URL, params=params,
                timeout=httpx.Timeout(timeout),
            )
            response.raise_for_status()
            data = parse_json_response(response)
            items = _extract_results(data)
            if items is None:
                raise ValueError("diffbot payload missing results")
            if not items:
                return (self._base_outcome(
                    status="empty",
                    latency_ms=int((time.monotonic() - started) * 1000),
                    round_index=round_index, error_code="empty_results"), ())
            hits: list[SearchHit] = []
            stamp = epoch_now()
            for idx, item in enumerate(items, start=1):
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url") or item.get("link") or "").strip()
                if not url:
                    continue
                title = str(item.get("title") or item.get("name") or "")
                snippet = (item.get("text") or item.get("snippet")
                           or item.get("description") or item.get("summary")
                           or "")
                published = normalize_date(
                    _normalize_diffbot_date(
                        item.get("date") or item.get("datePublished")
                        or item.get("publishedAt")))
                hits.append(make_hit(
                    provider=self.provider_id,
                    upstream_index=self.index_identity,
                    index_identity=self.index_identity,
                    variant=variant,
                    request=request,
                    title=title,
                    url=url,
                    snippet=str(snippet)[:2000],
                    rank=idx,
                    published_at=published,
                    published_at_source="provider" if published else "",
                    discovered_at=stamp,
                ))
            usage = _safe_usage(data)
            latency = int((time.monotonic() - started) * 1000)
            return (ProviderOutcome(
                provider=self.provider_id,
                index_identity=self.index_identity,
                status="ok" if hits else "empty",  # type: ignore[arg-type]
                latency_ms=latency,
                result_count=len(hits),
                usage=usage,
                error_code="" if hits else "empty_results",
                round_index=round_index,
            ), tuple(hits))
        except Exception as exc:  # noqa: BLE001
            latency = int((time.monotonic() - started) * 1000)
            return (outcome_from_exception(
                provider=self.provider_id,
                index_identity=self.index_identity,
                exc=exc, latency_ms=latency, round_index=round_index,
            ), ())

    async def probe(self) -> ProbeOutcome:
        started = time.monotonic()
        if not self.resolve_key():
            return self._probe_outcome(
                status="not_configured", latency_ms=0,
                error_code="key_absent")
        request = SearchRequest(query="ping", intent_class="general")
        variant = QueryVariant(text="ping", purpose="initial")
        outcome, _hits = await self._search_internal(
            query="ping", request=request, variant=variant, probe_size=1)
        if outcome.latency_ms == 0:
            outcome = ProviderOutcome(
                provider=outcome.provider, index_identity=outcome.index_identity,
                status=outcome.status,
                latency_ms=int((time.monotonic() - started) * 1000),
                result_count=outcome.result_count, usage=outcome.usage,
                error_code=outcome.error_code,
                retry_after_seconds=outcome.retry_after_seconds)
        return probe_outcome_from_outcome(outcome)


def _extract_results(data: dict) -> list | None:
    for key in ("data", "results", "objects", "items"):
        value = data.get(key)
        if isinstance(value, list):
            return value
    return None


def _normalize_diffbot_date(value: Any) -> Any:
    if isinstance(value, (int, float)) and float(value) > 10_000_000_000:
        return float(value) / 1000.0
    if isinstance(value, str) and value.strip().isdigit():
        num = float(value.strip())
        if num > 10_000_000_000:
            num /= 1000.0
        return num
    return value


def _safe_usage(data: dict) -> dict | None:
    usage: dict = {}
    for key in ("usage", "credits", "quota", "remaining"):
        value = data.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            usage[key] = value
        elif isinstance(value, dict):
            safe = {str(k): v for k, v in value.items()
                    if isinstance(v, (int, float, str, bool))
                    and len(str(k)) < 64}
            if safe:
                usage.update(safe)
    return usage or None
