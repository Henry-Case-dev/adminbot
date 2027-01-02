"""Tavily adapter (free basic web search; stored key preserved)."""
from __future__ import annotations

import time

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

TAVILY_URL = "https://api.tavily.com/search"


class TavilyAdapter(ProviderAdapter):
    provider_id = "tavily"
    index_identity = "tavily"
    requires_key = True
    free_mode = True
    capabilities = frozenset({"general", "fresh_news", "technical"})
    pg_key = "keys.tavily_api_key"
    env_name = "TAVILY_API_KEY"
    default_timeout = 5.0

    async def search(self, variant: QueryVariant, request: SearchRequest
                     ) -> tuple[ProviderOutcome, tuple[SearchHit, ...]]:
        return await self._search_internal(
            query=variant.text, request=request, variant=variant,
            round_index=0)

    async def _search_internal(self, *, query: str, request: SearchRequest,
                               variant: QueryVariant, round_index: int = 0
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
        started = time.monotonic()
        payload: dict = {"query": query, "search_depth": "basic"}
        if str(request.intent_class) == "fresh_news" or request.freshness:
            payload["topic"] = "news"
            days = {"day": 1, "week": 7, "month": 30, "year": 365}.get(
                str(request.freshness or "week"))
            if days:
                payload["days"] = days
        if request.site:
            payload["include_domains"] = [request.site]
        client = await self.get_client()
        try:
            response = await client.post(
                TAVILY_URL,
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
                timeout=httpx.Timeout(timeout),
            )
            response.raise_for_status()
            data = parse_json_response(response)
            results = data.get("results")
            if results is None:
                raise ValueError("tavily payload missing results")
            if not isinstance(results, list):
                raise ValueError("tavily results is not a list")
            if not results:
                return (self._base_outcome(
                    status="empty", latency_ms=int((time.monotonic() - started) * 1000),
                    round_index=round_index, error_code="empty_results"), ())
            hits: list[SearchHit] = []
            stamp = epoch_now()
            for idx, item in enumerate(results, start=1):
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url") or "").strip()
                if not url:
                    continue
                published = normalize_date(item.get("published_date"))
                hits.append(make_hit(
                    provider=self.provider_id,
                    upstream_index=self.index_identity,
                    index_identity=self.index_identity,
                    variant=variant,
                    request=request,
                    title=str(item.get("title") or ""),
                    url=url,
                    snippet=str(item.get("content") or "")[:2000],
                    rank=idx,
                    published_at=published,
                    published_at_source="provider" if published else "",
                    discovered_at=stamp,
                ))
            usage = _tavily_usage(data)
            latency = int((time.monotonic() - started) * 1000)
            status = "ok" if hits else "empty"
            return (ProviderOutcome(
                provider=self.provider_id,
                index_identity=self.index_identity,
                status=status,  # type: ignore[arg-type]
                latency_ms=latency,
                result_count=len(hits),
                usage=usage,
                error_code="" if hits else "empty_results",
                round_index=round_index,
            ), tuple(hits))
        except Exception as exc:  # noqa: BLE001 — classified below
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
        request = SearchRequest(query="ping", intent_class="general",
                                deadline=None)
        variant = QueryVariant(text="ping", purpose="initial")
        self._timeout = self.default_timeout
        outcome, _hits = await self._search_internal(
            query="ping", request=request, variant=variant)
        if outcome.status == "ok":
            # A probe needs a real successful call; a non-empty result is ok.
            pass
        if outcome.latency_ms == 0:
            outcome = ProviderOutcome(
                provider=outcome.provider, index_identity=outcome.index_identity,
                status=outcome.status,
                latency_ms=int((time.monotonic() - started) * 1000),
                result_count=outcome.result_count, usage=outcome.usage,
                error_code=outcome.error_code)
        return probe_outcome_from_outcome(outcome)


def _tavily_usage(data: dict) -> dict | None:
    usage: dict = {}
    for key in ("response_time", "credits", "usage", "remaining_credits"):
        value = data.get(key)
        if isinstance(value, (dict, int, float, str, bool)) and value is not None:
            if key == "usage" and isinstance(value, dict):
                # only provider-reported scalar-ish fields, no request payload
                safe = {str(k): v for k, v in value.items()
                        if isinstance(v, (int, float, str, bool)) and len(str(k)) < 64}
                if safe:
                    usage.update(safe)
            elif key != "usage":
                usage[key] = value
    if isinstance(data.get("results"), list) and not usage:
        return None
    return usage or None
