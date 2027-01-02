"""Internal search provider adapters (owned by the single SearchAggregator).

An adapter returns normalized ``SearchHit`` objects and one
``ProviderOutcome``; it never decides strategy/stop or writes memory.  Keys
are resolved per call; no secret or raw query/page body appears in outcome
telemetry.
"""
from __future__ import annotations

import abc
import datetime
import logging
import time
from typing import Any, Awaitable, Callable

import httpx

from services.search_hits import (
    ProbeOutcome,
    ProviderOutcome,
    SearchHit,
    SearchRequest,
    QueryVariant,
    SeenVia,
    canonicalize_url,
)

logger = logging.getLogger(__name__)

DEFAULT_PROBE_TIMEOUT = 15.0
RETRY_AFTER_CAP_SECONDS = 24 * 3600.0


def epoch_now() -> int:
    return int(time.time())


def _retry_after_seconds(headers: Any) -> float | None:
    if not headers:
        return None
    raw = None
    try:
        raw = headers.get("Retry-After") or headers.get("retry-after")
    except Exception:
        raw = None
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        try:
            from email.utils import parsedate_to_datetime
            when = parsedate_to_datetime(text)
            if when is None:
                return None
            if when.tzinfo is None:
                when = when.replace(tzinfo=datetime.timezone.utc)
            value = (when - datetime.datetime.now(
                datetime.timezone.utc)).total_seconds()
        except Exception:
            return None
    if value < 0:
        return 0.0
    return min(float(value), RETRY_AFTER_CAP_SECONDS)


def classify_http_status(status_code: int, *, retry_after_seconds: float | None = None
                         ) -> tuple[str, str]:
    """Map an HTTP status to frozen ProviderOutcome status/error_code."""
    code = int(status_code or 0)
    if code == 401:
        return "unauthorized", "http_401"
    if code == 403:
        return "forbidden", "http_403"
    if code == 429:
        return "rate_limited", "http_429"
    if code in (400, 422):
        return "bad_payload", f"http_{code}"
    if code in (408, 504):
        return "timeout", f"http_{code}"
    if code >= 500:
        return "unavailable", f"http_{code}"
    return "unavailable", f"http_{code}" if code else "http_error"


def outcome_from_exception(
        *, provider: str, index_identity: str, exc: BaseException,
        latency_ms: int, round_index: int = 0,
        retry_after_seconds: float | None = None,
) -> ProviderOutcome:
    retry_after = retry_after_seconds
    status = "unavailable"
    error_code = type(exc).__name__[:64]
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        status, error_code = "timeout", "timeout"
    elif isinstance(exc, httpx.HTTPStatusError):
        response = exc.response
        code = int(getattr(response, "status_code", 0) or 0)
        if retry_after is None:
            retry_after = _retry_after_seconds(
                getattr(response, "headers", None))
        status, error_code = classify_http_status(
            code, retry_after_seconds=retry_after)
    elif isinstance(exc, httpx.TransportError):
        status, error_code = "network_error", "network_error"
    elif isinstance(exc, (ValueError, KeyError, TypeError)):
        status, error_code = "bad_payload", "bad_payload"
    return ProviderOutcome(
        provider=provider,
        index_identity=index_identity or "unknown",
        status=status,
        latency_ms=max(0, int(latency_ms)),
        result_count=0,
        retry_after_seconds=retry_after,
        error_code=error_code,
        round_index=round_index,
    )


def effective_timeout(request: SearchRequest | None, per_call: float) -> float:
    """``min(per_call_timeout, remaining deadline)``; never exceeds parent."""
    timeout = float(per_call)
    if request is not None and request.deadline is not None:
        remaining = request.deadline.remaining(time.time())
        if remaining is not None:
            timeout = min(timeout, max(0.0, remaining))
    return max(0.0, timeout)


def deadline_exhausted(request: SearchRequest | None) -> bool:
    return bool(request is not None and request.deadline is not None
                and request.deadline.expired(time.time()))


def make_hit(
        *, provider: str, upstream_index: str, index_identity: str,
        variant: QueryVariant, request: SearchRequest,
        title: str, url: str, snippet: str, rank: int,
        published_at: str = "", published_at_source: str = "",
        language: str = "", source_kind: str = "",
        content_pointer: str = "", extra_signals: dict[str, Any] | None = None,
        discovered_at: int | None = None,
) -> SearchHit:
    stamp = int(discovered_at if discovered_at is not None else epoch_now())
    index_known = bool(index_identity and index_identity != "unknown")
    signals: dict[str, Any] = {"provider_rank": int(rank or 0)}
    if extra_signals:
        signals.update(extra_signals)
    seen = SeenVia(
        provider=provider,
        upstream_index=upstream_index or index_identity or "unknown",
        original_url=str(url or ""),
        rank=int(rank or 0),
        query=variant.text,
        discovered_at=stamp,
    )
    return SearchHit(
        query=variant.text,
        title=str(title or "").strip(),
        url=str(url or ""),
        canonical_url=canonicalize_url(str(url or "")),
        seen_via=(seen,),
        provider=provider,
        upstream_index=upstream_index or index_identity or "unknown",
        index_identity=index_identity or "unknown",
        independence_known=index_known,
        snippet=str(snippet or ""),
        content_pointer=str(content_pointer or ""),
        language=str(language or variant.language or ""),
        source_kind=str(source_kind or ""),
        rank=int(rank or 0),
        published_at=str(published_at or ""),
        published_at_source=str(published_at_source or ""),
        retrieved_at=stamp,
        discovered_at=stamp,
        read_level="snippet" if str(snippet or "").strip() else "discovered",
        status="snippet_found" if str(snippet or "").strip() else "discovered",
        epistemic_state=("snippet_found" if str(snippet or "").strip()
                         else "discovered"),
        quality_signals=signals,
    )


class ProviderAdapter(abc.ABC):
    """Common contract for all internal search adapters."""

    provider_id: str = ""
    index_identity: str = "unknown"
    requires_key: bool = False
    free_mode: bool = True
    capabilities: frozenset[str] = frozenset({"general"})
    pg_key: str = ""
    env_name: str = ""
    default_timeout: float = 10.0

    def __init__(self, *, client_provider: Callable[[], Any],
                 key_resolver: Callable[[str], str] | None = None,
                 overrides: dict[str, str] | None = None,
                 timeout: float | None = None) -> None:
        self._client_provider = client_provider
        self._key_resolver = key_resolver or (lambda _key: "")
        self._overrides = dict(overrides or {})
        self._timeout = float(timeout if timeout is not None
                              else self.default_timeout)

    def resolve_key(self) -> str:
        if not self.requires_key:
            return ""
        if self.pg_key and self.pg_key in self._overrides:
            explicit = self._overrides.get(self.pg_key)
            if explicit is not None:
                # Explicit test/injected override still yields to hot config
                # when a live value exists; aggregator builds overrides only
                # from constructor parameters absent in hot config.
                pass
        value = ""
        if self.pg_key:
            try:
                value = str(self._key_resolver(self.pg_key) or "").strip()
            except Exception:
                value = ""
        if not value and self.pg_key in self._overrides:
            value = str(self._overrides.get(self.pg_key) or "").strip()
        return value

    def is_configured(self) -> bool:
        if not self.requires_key:
            return True
        return bool(self.resolve_key())

    async def get_client(self) -> Any:
        return self._client_provider()

    def timeout_for(self, request: SearchRequest | None) -> float:
        base = self._timeout
        try:
            from services import search_limits
            override = search_limits.provider_timeout_override(self.provider_id)
            if override is not None:
                base = float(override)
        except Exception:
            pass
        return effective_timeout(request, base)

    @abc.abstractmethod
    async def search(self, variant: QueryVariant, request: SearchRequest
                     ) -> tuple[ProviderOutcome, tuple[SearchHit, ...]]:
        ...

    @abc.abstractmethod
    async def probe(self) -> ProbeOutcome:
        ...

    async def close(self) -> None:
        return None

    def _base_outcome(self, *, status: str = "unavailable",
                      result_count: int = 0, latency_ms: int = 0,
                      round_index: int = 0, retry_after_seconds: float | None = None,
                      usage: dict | None = None, error_code: str = ""
                      ) -> ProviderOutcome:
        return ProviderOutcome(
            provider=self.provider_id,
            index_identity=self.index_identity,
            status=status,  # type: ignore[arg-type]
            latency_ms=int(latency_ms),
            result_count=int(result_count),
            retry_after_seconds=retry_after_seconds,
            usage=usage,
            error_code=error_code,
            round_index=int(round_index),
        )

    def _probe_outcome(self, *, status: str, latency_ms: int,
                       retry_after_seconds: float | None = None,
                       usage: dict | None = None, error_code: str = "",
                       quota_state: str = "unknown") -> ProbeOutcome:
        return ProbeOutcome(
            provider=self.provider_id,
            index_identity=self.index_identity,
            status=status,  # type: ignore[arg-type]
            latency_ms=int(latency_ms),
            checked_at=epoch_now(),
            retry_after_seconds=retry_after_seconds,
            usage=usage,
            quota_state=quota_state,  # type: ignore[arg-type]
            error_code=error_code,
        )


def normalize_date(value: Any) -> str:
    """Normalize provider date to ``YYYY-MM-DD`` (empty if unparsable)."""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        try:
            return datetime.datetime.fromtimestamp(
                float(value), datetime.timezone.utc).strftime("%Y-%m-%d")
        except Exception:
            return ""
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        from services.search_aggregator import normalise_publication_date
        return normalise_publication_date(text)
    except Exception:
        return ""


def probe_outcome_from_outcome(outcome: ProviderOutcome) -> ProbeOutcome:
    status = outcome.status if outcome.status != "skipped" else "unavailable"
    quota_state = "unknown"
    usage = outcome.usage or None
    if isinstance(usage, dict):
        raw_quota = usage.get("quota_state")
        if raw_quota in ("reported", "exhausted", "unknown"):
            quota_state = raw_quota
        if outcome.status == "rate_limited" or usage.get("quota_exhausted"):
            quota_state = "exhausted"
    return ProbeOutcome(
        provider=outcome.provider,
        index_identity=outcome.index_identity,
        status=status,  # type: ignore[arg-type]
        latency_ms=outcome.latency_ms,
        checked_at=epoch_now(),
        retry_after_seconds=outcome.retry_after_seconds,
        usage=usage,
        quota_state=quota_state,  # type: ignore[arg-type]
        error_code=outcome.error_code,
    )


def parse_json_response(response: Any) -> dict:
    try:
        data = response.json()
    except Exception as exc:
        raise ValueError("bad json payload") from exc
    if not isinstance(data, dict):
        raise ValueError("payload is not an object")
    return data
