"""Search read orchestration helpers: candidate selection and evidence source
construction from the existing ``fetch_article`` / WebContentExtractor payload.

No second fetcher/SafeFetcher: reads always run through the existing
``ToolRouter._fetch_article`` path; this module only chooses promising
candidates and maps the existing structured payload to frozen
``EvidenceSource``/``ReadFailure`` records with honest read levels and dates.
"""
from __future__ import annotations

import time
from typing import Any, Iterable

from services.search_hits import (
    EvidenceSource,
    ReadFailure,
    SearchBatch,
    SearchHit,
    SearchRequest,
    canonicalize_url,
    epistemic_for_read_level,
    read_level_is_read,
)


def _hit_aspect_ids(hit: SearchHit) -> tuple[str, ...]:
    sig = hit.quality_signals or {}
    raw = sig.get("aspect_ids") or ()
    if isinstance(raw, str):
        values = [raw]
    else:
        try:
            values = [str(v) for v in raw]
        except TypeError:
            values = []
    single = sig.get("aspect_id")
    if isinstance(single, str) and single:
        values.append(single)
    return tuple(dict.fromkeys(v for v in values if v))


def _hit_claim_ids(hit: SearchHit) -> tuple[str, ...]:
    sig = hit.quality_signals or {}
    raw = sig.get("claim_ids") or ()
    if isinstance(raw, str):
        values = [raw]
    else:
        try:
            values = [str(v) for v in raw]
        except TypeError:
            values = []
    single = sig.get("claim_id")
    if isinstance(single, str) and single:
        values.append(single)
    return tuple(dict.fromkeys(v for v in values if v))


def select_promising_hits(
        batch: SearchBatch,
        request: SearchRequest,
        *,
        already_delivered: Iterable[str] = (),
) -> tuple[SearchHit, ...]:
    """Select promising hits in existing ranked order without a hidden cap.

    Candidates are ordered by the shared deterministic ranking; duplicates by
    canonical URL and already-delivered URLs are skipped.  For URL-read
    requests direct URLs are tried first (existing address-URL entry rule).
    """
    delivered = {canonicalize_url(u) for u in already_delivered
                 if canonicalize_url(u)}
    ordered: list[SearchHit] = []
    seen: set[str] = set()
    if request.route == "web_read" and request.direct_urls:
        by_url = {}
        for hit in batch.ranked_hits or batch.merged_hits or batch.hits:
            key = hit.canonical_url or canonicalize_url(hit.url) or hit.url
            by_url.setdefault(key, hit)
        for raw_url in request.direct_urls:
            key = canonicalize_url(raw_url) or raw_url
            hit = by_url.get(key)
            if hit is not None and key not in seen and key not in delivered:
                seen.add(key)
                ordered.append(hit)
    for hit in batch.ranked_hits or batch.merged_hits or batch.hits:
        key = hit.canonical_url or canonicalize_url(hit.url) or hit.url
        if not key or key in seen or key in delivered:
            continue
        seen.add(key)
        ordered.append(hit)
    return tuple(ordered)


def evidence_source_from_payload(
        hit: SearchHit,
        payload: dict[str, Any],
        *,
        source_attempt: str = "search_read",
) -> EvidenceSource:
    """Map existing ``_fetch_article`` JSON payload to frozen EvidenceSource."""
    read_level = str(payload.get("read_level") or "")
    if not read_level:
        read_level = "parsed" if payload.get("status") == "ok" else "failed"
    if read_level == "snippet_only":
        read_level = "snippet"
    epistemic = epistemic_for_read_level(read_level)
    pointer = dict(payload.get("full_source_pointer") or {})
    provider = str(hit.provider or "")
    index_identity = str(hit.index_identity or "unknown")
    cluster_id = str((hit.full_source_pointer or {}).get("cluster_id")
                     or hit.document_cluster_id or "")
    status = str(payload.get("status") or "ok")
    url = str(payload.get("url") or hit.url or "")
    return EvidenceSource(
        source_id=str(payload.get("source_id") or hit.hit_id),
        tool="fetch_article",
        url=url,
        title=str(hit.title or payload.get("title") or ""),
        published_at=str(payload.get("published_at") or hit.published_at
                         or ""),
        snippet=str(payload.get("markdown") or ""),
        content=str(payload.get("markdown") or ""),
        content_ref=str(payload.get("content_ref") or ""),
        truncated=bool(payload.get("truncated")),
        status=status,
        canonical_url=str(hit.canonical_url or canonicalize_url(url) or ""),
        provider=provider,
        index_identity=index_identity,
        cluster_id=cluster_id,
        read_level=read_level,
        epistemic_state=epistemic,
        evidence_role="primary" if str(
            payload.get("source_kind") or hit.source_kind) == "primary"
        else "supporting",
        published_at_source=str(payload.get("published_at_source")
                                or hit.published_at_source or ""),
        event_at=str(hit.event_at or ""),
        index_updated_at=str(hit.index_updated_at or ""),
        retrieved_at=int(time.time()),
        discovered_at=int(hit.discovered_at or 0),
        full_source_pointer=pointer,
        sections=tuple(str(s) for s in (payload.get("sections") or ())),
        delivered_chars=int(payload.get("chars")
                            or len(str(payload.get("markdown") or ""))),
        remainder_chars=int(payload.get("remainder_chars") or 0),
        claim_ids=_hit_claim_ids(hit),
        aspect_ids=_hit_aspect_ids(hit),
    )


def read_failure_from_payload(
        hit: SearchHit,
        payload: dict[str, Any],
        *,
        source_attempt: str = "search_read",
) -> ReadFailure:
    code = str(payload.get("error") or payload.get("reason")
               or payload.get("status") or "failed")
    stage = "fetch"
    if code in ("extract_failed", "empty", "no_relevant_results"):
        stage = "extract"
    elif code in ("destination_blocked", "metadata_endpoint_blocked",
                  "redirect_blocked"):
        stage = "fetch"
    return ReadFailure(
        url=str(payload.get("url") or hit.url or ""),
        canonical_url=str(hit.canonical_url or ""),
        provider=str(hit.provider or ""),
        stage=stage,  # type: ignore[arg-type]
        status="failed",
        error_code=code,
        read_level="failed",
        http_status=(int(payload.get("http_status"))
                     if isinstance(payload.get("http_status"), int) else None),
        retryable=bool(payload.get("retryable")),
        occurred_at=int(time.time()),
        source_attempt=source_attempt,
    )


def evidence_basis_for_sources(sources: tuple[EvidenceSource, ...] | list
                               ) -> str:
    if any(read_level_is_read(s.read_level) for s in sources or ()):
        return "read"
    if any(str(s.read_level) == "snippet" for s in sources or ()):
        return "snippet"
    return "none"
