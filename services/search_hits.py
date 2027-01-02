"""WEB-SEARCH-QUALITY-01 — frozen search contracts and pure canonical helpers.

This module is the ``SEARCH-TYPES-FREEZE`` artifact for the epic
(``plans/features/web-search-quality-01/architecture-2026-12-25.md`` §2.1–§2.5).
Every provider adapter, the aggregator, ranking, strategy and the reading layer
share these immutable types; no second local hit/batch shape is allowed.

Pure, deterministic, no network/DB/LLM I/O.  All timestamps are ISO-8601 UTC
strings for publication dates (empty string = unknown) and integer epoch
seconds for internal retrieval/discovery timestamps.
"""
from __future__ import annotations

import dataclasses
import hashlib
import re
from typing import Any, Literal
from urllib.parse import parse_qsl, quote, unquote_plus, urlencode, urlsplit, urlunsplit

# ── frozen literals ─────────────────────────────────────────────────────────

Route = Literal["direct", "initiative", "smartsearch", "factcheck",
                "web_read", "manual_test"]
IntentClass = Literal["general", "fresh_news", "technical", "regional_ru",
                      "claim_check", "science", "url_read", "chat_memory",
                      "unknown"]
Freshness = Literal["day", "week", "month", "year", "any"]
ReadLevel = Literal["discovered", "snippet", "fetched", "parsed", "selected",
                    "failed"]
EpistemicState = Literal["discovered", "snippet_found", "page_read",
                         "claim_established"]
EvidenceRole = Literal["candidate", "context", "supporting", "contradicting",
                       "primary", "not_evidence"]
ProviderStatus = Literal["ok", "empty", "not_configured", "unauthorized",
                         "forbidden", "rate_limited", "timeout",
                         "bad_payload", "network_error", "unavailable",
                         "skipped"]
ProbeStatus = Literal["ok", "empty", "not_configured", "unauthorized",
                      "forbidden", "rate_limited", "timeout", "bad_payload",
                      "network_error", "unavailable"]
StopReason = Literal["sufficient", "no_new_hits", "no_coverage_gain",
                     "all_candidates_read", "deadline", "capacity", "quota",
                     "retry_after", "all_unavailable", "user_forbidden",
                     "no_provider_configured", "needs_followup"]
SyndicationState = Literal["unique", "syndicated_member", "unknown"]
DeadlineSource = Literal["caller", "fc_budget", "model", "manual", "none"]
VariantPurpose = Literal["initial", "freshness", "primary_source", "locale",
                         "disambiguation", "refine"]
CoverageBasis = Literal["read", "snippet", "none"]
CapacityMode = Literal["auto", "manual"]
OverrideMode = Literal["auto", "manual"]
ExpectedSource = Literal["l1", "fc", "manual_test"]

ROUTES: tuple[str, ...] = (
    "direct", "initiative", "smartsearch", "factcheck", "web_read",
    "manual_test")
INTENT_CLASSES: tuple[str, ...] = (
    "general", "fresh_news", "technical", "regional_ru", "claim_check",
    "science", "url_read", "chat_memory", "unknown")
FRESHNESS_VALUES: tuple[str, ...] = ("day", "week", "month", "year", "any")
READ_LEVELS: tuple[str, ...] = (
    "discovered", "snippet", "fetched", "parsed", "selected", "failed")
READ_LEVEL_READ: tuple[str, ...] = ("fetched", "parsed", "selected")
EPISTEMIC_STATES: tuple[str, ...] = (
    "discovered", "snippet_found", "page_read", "claim_established")
PROVIDER_STATUSES: tuple[str, ...] = (
    "ok", "empty", "not_configured", "unauthorized", "forbidden",
    "rate_limited", "timeout", "bad_payload", "network_error", "unavailable",
    "skipped")
PROBE_STATUSES: tuple[str, ...] = (
    "ok", "empty", "not_configured", "unauthorized", "forbidden",
    "rate_limited", "timeout", "bad_payload", "network_error", "unavailable")
STOP_REASONS: tuple[str, ...] = (
    "sufficient", "no_new_hits", "no_coverage_gain", "all_candidates_read",
    "deadline", "capacity", "quota", "retry_after", "all_unavailable",
    "user_forbidden", "no_provider_configured", "needs_followup")
SYNDICATION_STATES: tuple[str, ...] = (
    "unique", "syndicated_member", "unknown")
DEADLINE_SOURCES: tuple[str, ...] = (
    "caller", "fc_budget", "model", "manual", "none")
VARIANT_PURPOSES: tuple[str, ...] = (
    "initial", "freshness", "primary_source", "locale", "disambiguation",
    "refine")
EVIDENCE_ROLES: tuple[str, ...] = (
    "candidate", "context", "supporting", "contradicting", "primary",
    "not_evidence")
CAPACITY_MODES: tuple[str, ...] = ("auto", "manual")
OVERRIDE_MODES: tuple[str, ...] = ("auto", "manual")
EXPECTED_ASPECT_SOURCES: tuple[str, ...] = ("l1", "fc", "manual_test")
COVERAGE_BASES: tuple[str, ...] = ("read", "snippet", "none")


# ── supporting frozen schemas (§2.5) ────────────────────────────────────────

@dataclasses.dataclass(frozen=True)
class Deadline:
    """Shared deadline.  ``deadline_at`` is epoch seconds; ``None`` means no
    caller/FC/model/manual total deadline (only per-call network hygiene and
    progress/stop policy bound the work)."""

    deadline_at: float | None = None
    source: DeadlineSource = "none"
    hard: bool = False

    def remaining(self, now: float) -> float | None:
        if self.deadline_at is None:
            return None
        return max(0.0, float(self.deadline_at) - float(now))

    def expired(self, now: float) -> bool:
        rem = self.remaining(now)
        return rem is not None and rem <= 0.0


@dataclasses.dataclass(frozen=True)
class EvidenceCapacity:
    """Model/context capacity for delivered evidence volume (not a timer)."""

    mode: CapacityMode = "auto"
    model_window_tokens: int = 0
    window_source: str = ""
    evidence_budget_chars: int | None = None
    budget_source: str = ""
    effective_search_limit_chars: int | None = None
    effective_article_limit_chars: int | None = None
    hard_ceiling_chars: int | None = None
    turn_share: float | None = None
    requested_chars: int = 0
    delivered_chars: int = 0
    truncated: bool = False
    remainder_chars: int = 0
    limits_evidence: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class StrategyOverride:
    mode: OverrideMode = "auto"
    provider_ids: tuple[str, ...] = ()
    source: Literal["owner_config", "manual_test"] = "owner_config"
    validated: bool = False


@dataclasses.dataclass(frozen=True)
class ExpectedAspect:
    aspect_id: str = ""
    description: str = ""
    claim_ids: tuple[str, ...] = ()
    required: bool = True
    source: ExpectedSource = "l1"


@dataclasses.dataclass(frozen=True)
class Coverage:
    covered_aspect_ids: tuple[str, ...] = ()
    uncovered_aspect_ids: tuple[str, ...] = ()
    covered_claim_ids: tuple[str, ...] = ()
    uncovered_claim_ids: tuple[str, ...] = ()
    coverage_ratio: float | None = None
    primary_source_read: bool = False
    independent_confirmations: int = 0
    evidence_basis: CoverageBasis = "none"


@dataclasses.dataclass(frozen=True)
class Novelty:
    new_canonical_urls: int = 0
    new_document_clusters: int = 0
    new_read_sources: int = 0
    new_covered_aspect_ids: tuple[str, ...] = ()
    new_covered_claim_ids: tuple[str, ...] = ()
    is_progress: bool = False
    reason: str = ""


@dataclasses.dataclass(frozen=True)
class ReadFailure:
    url: str = ""
    canonical_url: str = ""
    provider: str = ""
    stage: Literal["discovery", "fetch", "extract", "select"] = "fetch"
    status: str = "failed"
    error_code: str = ""
    read_level: str = "failed"
    http_status: int | None = None
    retryable: bool = False
    occurred_at: int = 0
    source_attempt: str = ""


@dataclasses.dataclass(frozen=True)
class EvidenceSource:
    """Canonical read/delivered evidence source (extends SourceRecord fields).

    All existing ``direct_execution.SourceRecord`` fields stay compatible via
    ``as_legacy_fields``; the frozen additions carry identity, dates, read
    level and epistemic state.
    """

    # legacy SourceRecord-compatible fields
    source_id: str = ""
    tool: str = ""
    url: str = ""
    title: str = ""
    published_at: str = ""
    snippet: str = ""
    content: str = ""
    content_ref: str = ""
    truncated: bool = False
    status: str = ""
    # frozen additions
    canonical_url: str = ""
    provider: str = ""
    index_identity: str = "unknown"
    cluster_id: str = ""
    read_level: str = "discovered"
    epistemic_state: str = "discovered"
    evidence_role: EvidenceRole = "candidate"
    published_at_source: str = ""
    event_at: str = ""
    index_updated_at: str = ""
    retrieved_at: int = 0
    discovered_at: int = 0
    full_source_pointer: dict[str, Any] = dataclasses.field(default_factory=dict)
    sections: tuple[str, ...] = ()
    delivered_chars: int = 0
    remainder_chars: int = 0
    claim_ids: tuple[str, ...] = ()
    aspect_ids: tuple[str, ...] = ()

    def as_legacy_fields(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "tool": self.tool,
            "url": self.url,
            "title": self.title,
            "published_at": self.published_at,
            "snippet": self.snippet,
            "content": self.content,
            "content_ref": self.content_ref,
            "truncated": self.truncated,
            "status": self.status,
        }


@dataclasses.dataclass(frozen=True)
class ProbeOutcome:
    provider: str = ""
    index_identity: str = "unknown"
    status: ProbeStatus = "unavailable"
    latency_ms: int = 0
    checked_at: int = 0
    retry_after_seconds: float | None = None
    usage: dict[str, Any] | None = None
    quota_state: Literal["reported", "exhausted", "unknown"] = "unknown"
    error_code: str = ""


# ── request/hit/outcome/round/batch schemas (§2.1–§2.4) ────────────────────

@dataclasses.dataclass(frozen=True)
class ExpectedAspectRef:
    """Convenience alias kept out of the frozen contract (see ExpectedAspect)."""

    aspect_id: str = ""
    description: str = ""


@dataclasses.dataclass(frozen=True)
class SearchRequest:
    request_id: str = ""
    route: Route = "direct"
    query: str = ""
    intent_class: IntentClass = "general"
    language: str | None = None
    region: str | None = None
    freshness: Freshness | None = None
    site: str | None = None
    claim_ids: tuple[str, ...] = ()
    direct_urls: tuple[str, ...] = ()
    user_forbidden: bool = False
    deadline: Deadline | None = None
    evidence_capacity: EvidenceCapacity | None = None
    strategy_override: StrategyOverride | None = None
    expected_aspects: tuple[ExpectedAspect, ...] = ()


@dataclasses.dataclass(frozen=True)
class SeenVia:
    provider: str = ""
    upstream_index: str = "unknown"
    original_url: str = ""
    rank: int = 0
    query: str = ""
    discovered_at: int = 0


@dataclasses.dataclass(frozen=True)
class SearchHit:
    # identity/provenance
    hit_id: str = ""
    query: str = ""
    title: str = ""
    url: str = ""
    canonical_url: str = ""
    seen_via: tuple[SeenVia, ...] = ()
    provider: str = ""
    upstream_index: str = "unknown"
    index_identity: str = "unknown"
    independence_known: bool = False
    document_cluster_id: str = ""
    syndication_state: SyndicationState = "unknown"
    # content
    snippet: str = ""
    content_pointer: str = ""
    full_source_pointer: dict[str, Any] = dataclasses.field(default_factory=dict)
    language: str = ""
    source_kind: str = ""
    rank: int = 0
    # dates (never collapsed)
    published_at: str = ""
    published_at_source: str = ""
    event_at: str = ""
    index_updated_at: str = ""
    retrieved_at: int = 0
    discovered_at: int = 0
    # state/signals
    read_level: ReadLevel = "discovered"
    status: str = ""
    epistemic_state: EpistemicState = "discovered"
    cost_usage: dict[str, Any] | None = None
    quality_signals: dict[str, float | int | str] = dataclasses.field(
        default_factory=dict)
    error_code: str = ""

    def __post_init__(self) -> None:
        if not self.canonical_url and self.url:
            object.__setattr__(self, "canonical_url", canonicalize_url(self.url))
        if not self.hit_id:
            object.__setattr__(self, "hit_id", compute_hit_id(
                canonical_url=self.canonical_url, provider=self.provider,
                original_url=self.url, rank=self.rank, query=self.query))
        if not self.document_cluster_id:
            object.__setattr__(
                self, "document_cluster_id",
                document_cluster_key(self.canonical_url or self.url,
                                     self.hit_id))
        if not self.index_identity or self.index_identity == "unknown":
            ident = self.upstream_index or "unknown"
            object.__setattr__(self, "index_identity", ident)


@dataclasses.dataclass(frozen=True)
class ProviderOutcome:
    provider: str = ""
    index_identity: str = "unknown"
    status: ProviderStatus = "unavailable"
    latency_ms: int = 0
    result_count: int = 0
    retry_after_seconds: float | None = None
    usage: dict[str, Any] | None = None
    error_code: str = ""
    round_index: int = 0


@dataclasses.dataclass(frozen=True)
class QueryVariant:
    text: str = ""
    purpose: VariantPurpose = "initial"
    expected_gap: str = ""
    language: str | None = None
    region: str | None = None
    site: str | None = None
    freshness: Freshness | None = None
    claim_ids: tuple[str, ...] = ()
    aspect_ids: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class SearchRound:
    round_index: int = 0
    variants: tuple[QueryVariant, ...] = ()
    outcomes: tuple[ProviderOutcome, ...] = ()
    progress: Novelty = dataclasses.field(default_factory=Novelty)
    started_at: int = 0
    finished_at: int = 0


@dataclasses.dataclass(frozen=True)
class SourceCluster:
    cluster_id: str = ""
    document_cluster_id: str = ""
    hit_ids: tuple[str, ...] = ()
    syndication_state: SyndicationState = "unknown"
    independent_confirmation_eligible: bool = False


@dataclasses.dataclass(frozen=True)
class SearchBatch:
    batch_id: str = ""
    request_id: str = ""
    route: Route = "direct"
    intent_class: IntentClass = "general"
    queried_at: int = 0
    rounds: tuple[SearchRound, ...] = ()
    outcomes: tuple[ProviderOutcome, ...] = ()
    hits: tuple[SearchHit, ...] = ()
    merged_hits: tuple[SearchHit, ...] = ()
    ranked_hits: tuple[SearchHit, ...] = ()
    clusters: tuple[SourceCluster, ...] = ()
    coverage: Coverage = dataclasses.field(default_factory=Coverage)
    novelty: Novelty = dataclasses.field(default_factory=Novelty)
    stop_reason: StopReason = "needs_followup"
    limitations: tuple[str, ...] = ()
    usage: dict[str, Any] = dataclasses.field(default_factory=dict)

    def hit_by_id(self, hit_id: str) -> SearchHit | None:
        for hit in self.ranked_hits or self.merged_hits or self.hits:
            if hit.hit_id == hit_id:
                return hit
        return None


@dataclasses.dataclass(frozen=True)
class WebResearchResult:
    batch: SearchBatch = dataclasses.field(default_factory=SearchBatch)
    sources: tuple[EvidenceSource, ...] = ()
    read_failures: tuple[ReadFailure, ...] = ()
    limitations: tuple[str, ...] = ()
    delivered_chars: int = 0
    truncated: bool = False
    remainder_chars: int = 0
    trace_id: str = ""
    route: Route = "direct"

    def as_legacy_source_records(self) -> list[dict[str, Any]]:
        return [src.as_legacy_fields() for src in self.sources]


# ── deterministic canonical URL (§4.1) ──────────────────────────────────────

#: Explicit maintained list of known tracking parameters (not page semantics).
TRACKING_PARAMS: frozenset[str] = frozenset({
    "fbclid", "gclid", "dclid", "gbraid", "wbraid", "yclid", "ysclid",
    "igshid", "mc_cid", "mc_eid", "mkt_tok", "msclkid", "twclid", "ttclid",
    "li_fat_id", "_ga", "_gl", "ref", "ref_src", "ref_url", "spm",
    "vero_id", "oly_enc_id", "oly_anon_id", "rb_clickid", "s_cid",
    "hmb_campaign", "hmb_medium", "hmb_source",
})
_TRACKING_PREFIXES = ("utm_",)
_HEX_ESCAPE_RE = re.compile(r"%[0-9a-fA-F]{2}")
_UNRESERVED = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _normalize_percent_encoding(value: str) -> str:
    """Uppercase hex escapes and decode unreserved percent-encoded chars.

    Encoded reserved characters (``%2F``) stay encoded: decoding them could
    change path/query semantics and merge distinct documents.
    """
    def _repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        char = chr(int(raw[1:], 16))
        if char in _UNRESERVED:
            return char
        return "%" + raw[1:].upper()

    return _HEX_ESCAPE_RE.sub(_repl, str(value or ""))


def _is_tracking_param(key: str) -> bool:
    low = str(key or "").strip().lower()
    if not low:
        return False
    if low in TRACKING_PARAMS:
        return True
    return any(low.startswith(prefix) for prefix in _TRACKING_PREFIXES)


def canonicalize_url(url: str) -> str:
    """Deterministic canonical URL for identity/dedupe.

    Parses only ``http``/``https``.  Preserves the original URL untouched
    (caller keeps ``url``); never follows network redirects.  Lowercases
    scheme/host, IDNA-normalizes host, removes default ports and fragment,
    normalizes an empty path to ``/``, drops only known tracking parameters,
    sorts remaining query parameters and normalizes safe percent-encoding.
    Trailing path semantics are preserved.  Returns ``""`` for non-http(s)
    or unparsable URLs.
    """
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except Exception:
        return ""
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        return ""
    host = parts.hostname
    if not host:
        return ""
    try:
        host = host.encode("idna").decode("ascii").lower()
    except Exception:
        host = host.lower()
    try:
        port = parts.port
    except ValueError:
        return ""
    if port is not None and not ((scheme == "http" and port == 80)
                                 or (scheme == "https" and port == 443)):
        hostport = f"{host}:{port}"
    else:
        hostport = host
    if parts.username:
        userinfo = parts.username
        if parts.password is not None:
            userinfo = f"{userinfo}:{parts.password}"
        hostport = f"{userinfo}@{hostport}"
    path = _normalize_percent_encoding(parts.path or "/")
    if not path:
        path = "/"
    query_pairs: list[tuple[str, str]] = []
    if parts.query:
        try:
            parsed = parse_qsl(parts.query, keep_blank_values=True)
        except Exception:
            parsed = []
        for key, value in parsed:
            if _is_tracking_param(key):
                continue
            query_pairs.append((
                _normalize_percent_encoding(key),
                _normalize_percent_encoding(value),
            ))
    query_pairs.sort(key=lambda item: (item[0], item[1]))
    query = urlencode(query_pairs, doseq=True) if query_pairs else ""
    return urlunsplit((scheme, hostport, path, query, ""))


# ── immutable identity/date helpers ─────────────────────────────────────────

def _stable_hash(text: str, length: int = 16) -> str:
    return hashlib.sha256(str(text).encode("utf-8", "replace")).hexdigest()[:length]


def compute_hit_id(*, canonical_url: str = "", provider: str = "",
                   original_url: str = "", rank: int = 0,
                   query: str = "") -> str:
    """Deterministic stable hit id.

    Canonical URL when present; otherwise provider + original URL + rank
    fallback.  Never random.
    """
    key = str(canonical_url or "").strip()
    if key:
        return "h_" + _stable_hash("url:" + key)
    fallback = f"{provider}|{original_url}|{int(rank)}"
    if not original_url:
        fallback += "|" + str(query or "")
    return "h_" + _stable_hash("fallback:" + fallback)


def document_cluster_key(canonical_url: str, hit_id: str = "") -> str:
    base = str(canonical_url or "").strip() or str(hit_id or "")
    return "d_" + _stable_hash("doc:" + base) if base else ""


def seen_via_from_hit(hit: SearchHit) -> SeenVia:
    return SeenVia(
        provider=hit.provider,
        upstream_index=hit.upstream_index or hit.index_identity or "unknown",
        original_url=hit.url,
        rank=hit.rank,
        query=hit.query,
        discovered_at=hit.discovered_at,
    )


def _seen_via_key(item: SeenVia) -> tuple:
    return (item.provider, item.upstream_index, item.original_url,
            int(item.rank or 0))


def merge_seen_via(*groups: tuple[SeenVia, ...]) -> tuple[SeenVia, ...]:
    out: list[SeenVia] = []
    seen: set[tuple] = set()
    for group in groups:
        for item in group or ():
            key = _seen_via_key(item)
            if key in seen:
                continue
            seen.add(key)
            out.append(item)
    return tuple(out)


def merge_hits(hits: tuple[SearchHit, ...] | list[SearchHit],
               *, query: str = "") -> tuple[SearchHit, ...]:
    """Stage-1 hard merge: exactly equal canonical URL only.

    Preserves all original URLs/providers/ranks/dates via ``seen_via`` and
    ``full_source_pointer`` and keeps the best snippet; never merges by title
    or snippet alone.
    """
    groups: dict[str, list[SearchHit]] = {}
    order: list[str] = []
    for hit in hits or ():
        key = hit.canonical_url or f"hit:{hit.hit_id}"
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(hit)
    merged: list[SearchHit] = []
    for key in order:
        group = groups[key]
        if len(group) == 1:
            only = group[0]
            if not only.seen_via:
                only = dataclasses.replace(
                    only, seen_via=(seen_via_from_hit(only),))
            merged.append(only)
            continue
        # primary = first hit, but choose the richest snippet without losing
        # provider/date identity.
        primary = group[0]
        best_snippet = primary.snippet
        best_snippet_len = len(best_snippet or "")
        published = primary.published_at
        published_source = primary.published_at_source
        all_seen: list[SeenVia] = []
        all_original_urls: list[str] = []
        all_published: list[dict[str, str]] = []
        for hit in group:
            all_seen.extend(hit.seen_via or (seen_via_from_hit(hit),))
            if hit.url and hit.url not in all_original_urls:
                all_original_urls.append(hit.url)
            if hit.published_at:
                all_published.append({
                    "url": hit.url,
                    "published_at": hit.published_at,
                    "source": hit.published_at_source,
                })
                if not published:
                    published = hit.published_at
                    published_source = hit.published_at_source
            if len(hit.snippet or "") > best_snippet_len:
                best_snippet = hit.snippet
                best_snippet_len = len(best_snippet or "")
        merged_seen = merge_seen_via(tuple(all_seen))
        pointer = dict(primary.full_source_pointer or {})
        pointer["seen_urls"] = all_original_urls
        if all_published:
            pointer["seen_published_at"] = all_published
        index_known = all(
            item.upstream_index not in ("", "unknown") for item in merged_seen
        ) and bool(merged_seen)
        merged.append(dataclasses.replace(
            primary,
            query=primary.query or query,
            seen_via=merged_seen,
            snippet=best_snippet,
            published_at=published,
            published_at_source=published_source,
            independence_known=bool(primary.independence_known or index_known),
            full_source_pointer=pointer,
        ))
    return tuple(merged)


def soft_cluster_hits(
        hits: tuple[SearchHit, ...] | list[SearchHit],
        *, content_keys: dict[str, str] | None = None,
) -> tuple[tuple[SearchHit, ...], tuple[SourceCluster, ...]]:
    """Stage-2 soft clustering after reading.

    ``content_keys`` maps ``hit_id -> normalized content identity`` produced
    by the read stage (normalized content hash/simhash/metadata).  Hits with
    equal non-empty content key are mirrors/syndication of one document and
    are marked ``syndicated_member``; no title-only clustering is performed.
    """
    content_keys = content_keys or {}
    groups: dict[str, list[SearchHit]] = {}
    order: list[str] = []
    for hit in hits or ():
        content_key = str(content_keys.get(hit.hit_id, "") or "").strip()
        if content_key:
            key = "content:" + content_key
        else:
            key = hit.document_cluster_id or ("url:" + hit.canonical_url) \
                if hit.canonical_url else "hit:" + hit.hit_id
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(hit)
    cluster_hits_out: list[SearchHit] = []
    clusters: list[SourceCluster] = []
    for key in order:
        group = groups[key]
        doc_cluster = group[0].document_cluster_id or document_cluster_key(
            group[0].canonical_url, group[0].hit_id)
        has_content_dup = key.startswith("content:") and len(group) > 1
        docs = {h.document_cluster_id for h in group if h.document_cluster_id}
        syndicated = has_content_dup or len(docs) > 1
        state: SyndicationState
        if syndicated:
            state = "syndicated_member"
        elif all(h.syndication_state == "unique" for h in group):
            state = "unique"
        elif all(h.syndication_state == "unknown" for h in group):
            state = "unknown"
        else:
            state = "unique"
        known_index = any(
            h.independence_known
            and h.index_identity not in ("", "unknown")
            for h in group)
        cluster_id = "c_" + _stable_hash("cluster:" + doc_cluster)
        clusters.append(SourceCluster(
            cluster_id=cluster_id,
            document_cluster_id=doc_cluster,
            hit_ids=tuple(h.hit_id for h in group),
            syndication_state=state,
            independent_confirmation_eligible=bool(known_index and not syndicated),
        ))
        for hit in group:
            new = hit
            if state == "syndicated_member" and hit.syndication_state != state:
                new = dataclasses.replace(hit, syndication_state=state)
            pointer = dict(new.full_source_pointer or {})
            pointer.setdefault("cluster_id", cluster_id)
            if pointer != new.full_source_pointer:
                new = dataclasses.replace(new, full_source_pointer=pointer)
            cluster_hits_out.append(new)
    return tuple(cluster_hits_out), tuple(clusters)


def count_independent_confirmations(
        clusters: tuple[SourceCluster, ...] | list[SourceCluster],
        hits: tuple[SearchHit, ...] | list[SearchHit]) -> int:
    """Distinct known upstream indexes over distinct eligible clusters.

    One cluster = at most one vote; the same upstream index reached through
    two providers/wrappers is still one source; unknown index is never
    independent confirmation.
    """
    by_id = {hit.hit_id: hit for hit in hits or ()}
    seen_indexes: dict[str, str] = {}
    for cluster in clusters or ():
        if not cluster.independent_confirmation_eligible:
            continue
        if cluster.syndication_state == "syndicated_member":
            continue
        indexes = {
            by_id[hid].index_identity
            for hid in cluster.hit_ids
            if hid in by_id
            and by_id[hid].index_identity not in ("", "unknown")
            and by_id[hid].independence_known
        }
        if not indexes:
            continue
        index = sorted(indexes)[0]
        seen_indexes.setdefault(index, cluster.cluster_id)
    return len(seen_indexes)


def compute_coverage(
        request: SearchRequest,
        hits: tuple[SearchHit, ...] | list[SearchHit],
        *,
        evidence_basis: CoverageBasis = "none",
        primary_source_read: bool = False,
        independent_confirmations: int = 0,
        covered_aspect_ids: tuple[str, ...] | None = None,
        covered_claim_ids: tuple[str, ...] | None = None,
) -> Coverage:
    """Honest coverage of structured expected aspects/claims.

    Coverage is never inferred from lexical overlap alone.  Callers may pass
    structured coverage signals from the semantic/evidence layer; otherwise
    explicit signals carried by ``quality_signals`` (``aspect_ids`` /
    ``claim_ids``) are respected.  Unstructured requests have no aspect/claim
    coverage ratio and report ``None``.
    """
    expected_aspects = tuple(request.expected_aspects or ())
    expected_aspect_ids = tuple(a.aspect_id for a in expected_aspects
                                if a.aspect_id)
    expected_claim_ids = tuple(dict.fromkeys(
        cid for cid in (request.claim_ids or ()) if cid))
    if covered_aspect_ids is None:
        found: list[str] = []
        for hit in hits or ():
            sig = hit.quality_signals or {}
            raw = sig.get("aspect_ids")
            if isinstance(raw, str):
                vals = [raw]
            elif isinstance(raw, (tuple, list, set, frozenset)):
                vals = [str(v) for v in raw]
            else:
                vals = []
            single = sig.get("aspect_id")
            if isinstance(single, str) and single:
                vals.append(single)
            for val in vals:
                if val and val not in found:
                    found.append(val)
        covered_aspect_ids = tuple(found)
    if covered_claim_ids is None:
        found_claims: list[str] = []
        for hit in hits or ():
            sig = hit.quality_signals or {}
            raw = sig.get("claim_ids")
            if isinstance(raw, str):
                vals = [raw]
            elif isinstance(raw, (tuple, list, set, frozenset)):
                vals = [str(v) for v in raw]
            else:
                vals = []
            single = sig.get("claim_id")
            if isinstance(single, str) and single:
                vals.append(single)
            for val in vals:
                if val and val not in found_claims:
                    found_claims.append(val)
        covered_claim_ids = tuple(found_claims)
    covered_aspects = tuple(
        aid for aid in expected_aspect_ids if aid in set(covered_aspect_ids))
    uncovered_aspects = tuple(
        aid for aid in expected_aspect_ids if aid not in set(covered_aspects))
    covered_claims = tuple(
        cid for cid in expected_claim_ids if cid in set(covered_claim_ids))
    uncovered_claims = tuple(
        cid for cid in expected_claim_ids if cid not in set(covered_claims))
    total = len(expected_aspect_ids) + len(expected_claim_ids)
    if total:
        ratio = (len(covered_aspects) + len(covered_claims)) / float(total)
    else:
        ratio = None
    return Coverage(
        covered_aspect_ids=covered_aspects,
        uncovered_aspect_ids=uncovered_aspects,
        covered_claim_ids=covered_claims,
        uncovered_claim_ids=uncovered_claims,
        coverage_ratio=ratio,
        primary_source_read=bool(primary_source_read),
        independent_confirmations=int(independent_confirmations or 0),
        evidence_basis=evidence_basis,
    )


def compute_novelty(
        *,
        previous_canonical_urls: set[str] | frozenset[str] = frozenset(),
        previous_clusters: set[str] | frozenset[str] = frozenset(),
        previous_read_sources: set[str] | frozenset[str] = frozenset(),
        previous_aspects: set[str] | frozenset[str] = frozenset(),
        previous_claims: set[str] | frozenset[str] = frozenset(),
        new_hits: tuple[SearchHit, ...] | list[SearchHit] = (),
        new_read_sources: tuple[str, ...] | list[str] = (),
        new_aspects: tuple[str, ...] | list[str] = (),
        new_claims: tuple[str, ...] | list[str] = (),
) -> Novelty:
    canonical = {
        h.canonical_url for h in new_hits or ()
        if h.canonical_url and h.canonical_url not in previous_canonical_urls
    }
    clusters = {
        (h.document_cluster_id or h.canonical_url or h.hit_id)
        for h in new_hits or ()
        if (h.document_cluster_id or h.canonical_url or h.hit_id)
        not in previous_clusters
    }
    reads = {
        str(s) for s in new_read_sources or ()
        if str(s) and str(s) not in previous_read_sources
    }
    aspects = tuple(
        dict.fromkeys(a for a in new_aspects or ()
                      if a and a not in previous_aspects))
    claims = tuple(
        dict.fromkeys(c for c in new_claims or ()
                      if c and c not in previous_claims))
    is_progress = bool(canonical or clusters or reads or aspects or claims)
    if is_progress:
        parts = []
        if canonical:
            parts.append(f"new_urls={len(canonical)}")
        if clusters:
            parts.append(f"new_clusters={len(clusters)}")
        if reads:
            parts.append(f"new_read_sources={len(reads)}")
        if aspects:
            parts.append(f"new_aspects={len(aspects)}")
        if claims:
            parts.append(f"new_claims={len(claims)}")
        reason = ",".join(parts)
    else:
        reason = "no_new_canonical_hits_or_coverage"
    return Novelty(
        new_canonical_urls=len(canonical),
        new_document_clusters=len(clusters),
        new_read_sources=len(reads),
        new_covered_aspect_ids=aspects,
        new_covered_claim_ids=claims,
        is_progress=is_progress,
        reason=reason,
    )


def read_level_is_read(read_level: str) -> bool:
    return str(read_level or "") in READ_LEVEL_READ


def epistemic_for_read_level(read_level: str) -> EpistemicState:
    if str(read_level or "") in READ_LEVEL_READ:
        return "page_read"
    if str(read_level or "") == "snippet":
        return "snippet_found"
    if str(read_level or "") == "failed":
        return "discovered"
    return "discovered"


def hit_to_dict(hit: SearchHit) -> dict[str, Any]:
    """Serializable snapshot (used by trace/telemetry; no raw secrets)."""
    return dataclasses.asdict(hit)


def outcome_to_dict(outcome: ProviderOutcome) -> dict[str, Any]:
    return dataclasses.asdict(outcome)


def probe_to_dict(outcome: ProbeOutcome) -> dict[str, Any]:
    return dataclasses.asdict(outcome)
