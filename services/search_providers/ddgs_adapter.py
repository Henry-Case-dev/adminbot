"""DDGS keyless adapter (maintained ``ddgs`` library, sync call in executor)."""
from __future__ import annotations

import asyncio
import dataclasses
import inspect
import time
from typing import Any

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
    probe_outcome_from_outcome,
)

try:  # maintained package first
    from ddgs import DDGS as _DDGS_IMPL  # type: ignore
except ImportError:  # pragma: no cover — older env may still expose legacy name
    try:
        from duckduckgo_search import DDGS as _DDGS_IMPL  # type: ignore
    except ImportError:
        _DDGS_IMPL = None

DDGS = _DDGS_IMPL

_TIMELIMIT = {"day": "d", "week": "w", "month": "m", "year": "y"}


def _supported_kwargs(fn, candidate: dict[str, Any]) -> dict[str, Any]:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return dict(candidate)
    params = sig.parameters
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return dict(candidate)
    return {k: v for k, v in candidate.items() if k in params}


class DdgsAdapter(ProviderAdapter):
    provider_id = "ddgs"
    index_identity = "unknown"
    requires_key = False
    free_mode = True
    capabilities = frozenset({"general", "fresh_news", "technical",
                              "regional_ru"})
    pg_key = ""
    env_name = ""
    default_timeout = 15.0

    def __init__(self, *args, ddgs_factory=None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._ddgs_factory = ddgs_factory

    def _resolve_ddgs_cls(self):
        if self._ddgs_factory is not None:
            return (self._ddgs_factory() if callable(self._ddgs_factory)
                    and not isinstance(self._ddgs_factory, type)
                    else self._ddgs_factory)
        return DDGS

    def is_configured(self) -> bool:
        # Keyless, but honestly unavailable when the ddgs dependency is absent.
        return self._resolve_ddgs_cls() is not None

    def _run_sync(self, *, query: str, request: SearchRequest,
                  timeout: float, probe: bool = False) -> list[dict[str, Any]]:
        ddgs_cls = self._resolve_ddgs_cls()
        if ddgs_cls is None:
            raise RuntimeError("ddgs is not installed")
        int_timeout = int(max(1.0, min(float(timeout), 60.0)))
        instance = ddgs_cls(timeout=int_timeout)
        entered = False
        try:
            if hasattr(instance, "__enter__"):
                instance.__enter__()
                entered = True
            region = request.region or None
            timelimit = _TIMELIMIT.get(str(request.freshness or ""))
            use_news = (
                not probe
                and str(request.intent_class) == "fresh_news"
                and hasattr(instance, "news")
            )
            if probe:
                kwargs = _supported_kwargs(instance.text, {
                    "region": region, "timelimit": timelimit,
                    "max_results": 1,
                })
                kwargs = {k: v for k, v in kwargs.items() if v is not None}
                return list(instance.text(query, **kwargs) or [])
            if use_news:
                kwargs = _supported_kwargs(instance.news, {
                    "region": region, "timelimit": timelimit,
                })
                kwargs = {k: v for k, v in kwargs.items() if v is not None}
                return list(instance.news(query, **kwargs) or [])
            kwargs = _supported_kwargs(instance.text, {
                "region": region, "timelimit": timelimit,
            })
            kwargs = {k: v for k, v in kwargs.items() if v is not None}
            return list(instance.text(query, **kwargs) or [])
        finally:
            if entered:
                try:
                    instance.__exit__(None, None, None)
                except Exception:
                    pass
            else:
                close = getattr(instance, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:
                        pass

    @staticmethod
    def _classify_exception(exc: BaseException) -> tuple[str, str]:
        text = str(exc or "").lower()
        name = type(exc).__name__.lower()
        if "timeout" in name or "timeout" in text or "timed out" in text:
            return "timeout", "timeout"
        if "429" in text or "rate" in text or "too many" in text or \
                "quota" in text or "captcha" in text or "anomaly" in text:
            return "rate_limited", "rate_limit"
        if "no results" in text or "empty" in text:
            return "empty", "empty_results"
        return "network_error", "ddg_error"

    async def _search_internal(self, *, query: str, request: SearchRequest,
                               variant: QueryVariant, round_index: int = 0,
                               probe: bool = False
                               ) -> tuple[ProviderOutcome, tuple[SearchHit, ...]]:
        if deadline_exhausted(request):
            return (self._base_outcome(
                status="timeout", error_code="deadline",
                round_index=round_index), ())
        timeout = self.timeout_for(request)
        if timeout <= 0.0:
            return (self._base_outcome(
                status="timeout", error_code="deadline",
                round_index=round_index), ())
        started = time.monotonic()
        try:
            results = await asyncio.to_thread(
                self._run_sync, query=query, request=request,
                timeout=timeout, probe=probe)
        except Exception as exc:  # noqa: BLE001
            status, error_code = self._classify_exception(exc)
            latency = int((time.monotonic() - started) * 1000)
            return (self._base_outcome(
                status=status, latency_ms=latency,
                round_index=round_index, error_code=error_code), ())
        latency = int((time.monotonic() - started) * 1000)
        if not results:
            return (self._base_outcome(
                status="empty", latency_ms=latency,
                round_index=round_index, error_code="empty_results"), ())
        hits: list[SearchHit] = []
        stamp = epoch_now()
        for idx, item in enumerate(results, start=1):
            if not isinstance(item, dict):
                continue
            url = str(item.get("href") or item.get("url")
                      or item.get("link") or "").strip()
            if not url:
                continue
            title = str(item.get("title") or "")
            snippet = str(item.get("body") or item.get("snippet")
                          or item.get("text") or "")
            # DDG text() has no publication date; news may report one.
            raw_date = item.get("date") or item.get("published")
            published = normalize_date(raw_date)
            engine = str(item.get("engine") or item.get("source") or "").strip()
            upstream = engine or "unknown"
            index_identity = engine or "unknown"
            hit = make_hit(
                provider=self.provider_id,
                upstream_index=upstream,
                index_identity=index_identity,
                variant=variant,
                request=request,
                title=title,
                url=url,
                snippet=snippet[:2000],
                rank=idx,
                published_at=published,
                published_at_source="provider" if published else "",
                discovered_at=stamp,
            )
            if not engine:
                hit = dataclasses.replace(
                    hit, independence_known=False, index_identity="unknown",
                    upstream_index="unknown")
            hits.append(hit)
        return (ProviderOutcome(
            provider=self.provider_id,
            index_identity=self.index_identity,
            status="ok" if hits else "empty",  # type: ignore[arg-type]
            latency_ms=latency,
            result_count=len(hits),
            error_code="" if hits else "empty_results",
            round_index=round_index,
        ), tuple(hits))

    async def search(self, variant: QueryVariant, request: SearchRequest
                     ) -> tuple[ProviderOutcome, tuple[SearchHit, ...]]:
        return await self._search_internal(
            query=variant.text, request=request, variant=variant)

    async def probe(self) -> ProbeOutcome:
        request = SearchRequest(query="ping", intent_class="general")
        variant = QueryVariant(text="ping", purpose="initial")
        outcome, _hits = await self._search_internal(
            query="ping", request=request, variant=variant, probe=True)
        return probe_outcome_from_outcome(outcome)
