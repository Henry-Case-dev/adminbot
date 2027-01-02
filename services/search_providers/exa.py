"""Exa adapter (semantic search; stored key preserved, no paid modes)."""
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

EXA_URL = "https://api.exa.ai/search"


class ExaAdapter(ProviderAdapter):
    provider_id = "exa"
    index_identity = "exa"
    requires_key = True
    free_mode = True
    capabilities = frozenset({"general", "technical", "science"})
    pg_key = "keys.exa_api_key"
    env_name = "EXA_API_KEY"
    default_timeout = 10.0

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
        payload: dict = {
            "query": query,
            "type": "auto",
            "contents": {"text": {"maxCharacters": 2000}},
        }
        if request.site:
            payload["includeDomains"] = [request.site]
        client = await self.get_client()
        try:
            response = await client.post(
                EXA_URL,
                headers={"x-api-key": key},
                json=payload,
                timeout=httpx.Timeout(timeout),
            )
            response.raise_for_status()
            data = parse_json_response(response)
            results = data.get("results")
            if results is None:
                raise ValueError("exa payload missing results")
            if not isinstance(results, list):
                raise ValueError("exa results is not a list")
            if not results:
                return (self._base_outcome(
                    status="empty",
                    latency_ms=int((time.monotonic() - started) * 1000),
                    round_index=round_index, error_code="empty_results"), ())
            hits: list[SearchHit] = []
            stamp = epoch_now()
            for idx, item in enumerate(results, start=1):
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url") or "").strip()
                if not url:
                    continue
                text = item.get("text")
                highlights = item.get("highlights")
                summary = item.get("summary")
                if text:
                    snippet = str(text)
                elif isinstance(highlights, list) and highlights:
                    snippet = str(highlights[0])
                else:
                    snippet = str(summary or "")
                published = normalize_date(item.get("publishedDate"))
                hits.append(make_hit(
                    provider=self.provider_id,
                    upstream_index=self.index_identity,
                    index_identity=self.index_identity,
                    variant=variant,
                    request=request,
                    title=str(item.get("title") or ""),
                    url=url,
                    snippet=snippet[:2000],
                    rank=idx,
                    published_at=published,
                    published_at_source="provider" if published else "",
                    discovered_at=stamp,
                ))
            usage = _exa_usage(data)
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
            query="ping", request=request, variant=variant)
        if outcome.latency_ms == 0:
            outcome = ProviderOutcome(
                provider=outcome.provider, index_identity=outcome.index_identity,
                status=outcome.status,
                latency_ms=int((time.monotonic() - started) * 1000),
                result_count=outcome.result_count, usage=outcome.usage,
                error_code=outcome.error_code)
        return probe_outcome_from_outcome(outcome)


def _exa_usage(data: dict) -> dict | None:
    usage: dict = {}
    cost = data.get("costDollars")
    if isinstance(cost, dict):
        total = cost.get("total")
        if isinstance(total, (int, float)):
            usage["cost_total_reported"] = total
    for key in ("credits", "usage"):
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
