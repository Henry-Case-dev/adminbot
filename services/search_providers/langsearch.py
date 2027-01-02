"""LangSearch free web-search adapter (``LANGSEARCH_API_KEY``)."""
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

LANGSEARCH_URL = "https://api.langsearch.com/v1/web-search"

_FRESHNESS_MAP = {
    "day": "oneDay",
    "week": "oneWeek",
    "month": "oneMonth",
    "year": "oneYear",
}


class LangSearchAdapter(ProviderAdapter):
    provider_id = "langsearch"
    index_identity = "langsearch"
    requires_key = True
    free_mode = True
    capabilities = frozenset({"general", "fresh_news", "technical",
                              "regional_ru"})
    pg_key = "keys.langsearch_api_key"
    env_name = "LANGSEARCH_API_KEY"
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
        payload: dict[str, Any] = {
            "query": query,
            "summary": True,
        }
        fresh = _FRESHNESS_MAP.get(str(request.freshness or ""))
        if fresh:
            payload["freshness"] = fresh
        client = await self.get_client()
        try:
            response = await client.post(
                LANGSEARCH_URL,
                headers={"Authorization": f"Bearer {key}",
                         "Content-Type": "application/json"},
                json=payload,
                timeout=httpx.Timeout(timeout),
            )
            response.raise_for_status()
            data = parse_json_response(response)
            items = _extract_results(data)
            if items is None:
                raise ValueError("langsearch payload missing results")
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
                snippet = (item.get("summary") or item.get("snippet")
                           or item.get("content") or item.get("description")
                           or "")
                published = normalize_date(
                    item.get("datePublished") or item.get("date")
                    or item.get("publishedDate") or item.get("published_date"))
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
            query="ping", request=request, variant=variant)
        if outcome.latency_ms == 0:
            outcome = ProviderOutcome(
                provider=outcome.provider, index_identity=outcome.index_identity,
                status=outcome.status,
                latency_ms=int((time.monotonic() - started) * 1000),
                result_count=outcome.result_count, usage=outcome.usage,
                error_code=outcome.error_code)
        return probe_outcome_from_outcome(outcome)


def _extract_results(data: dict) -> list | None:
    for candidate in (
        data.get("data", {}).get("webPages", {}).get("value")
        if isinstance(data.get("data"), dict) else None,
        data.get("webPages", {}).get("value")
        if isinstance(data.get("webPages"), dict) else None,
        data.get("results"),
        data.get("items"),
        data.get("data") if isinstance(data.get("data"), list) else None,
    ):
        if isinstance(candidate, list):
            return candidate
    return None


def _safe_usage(data: dict) -> dict | None:
    usage: dict = {}
    for key in ("usage", "tokens", "quota", "remaining_tokens"):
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
