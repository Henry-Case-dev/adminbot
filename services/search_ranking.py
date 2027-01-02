"""WEB-SEARCH-QUALITY-01 — deterministic ranking, RRF fusion and ID rerank.

One ranking implementation for all routes.  Coefficients live in an explicit
``RankingConfig`` (hot/configurable), not hidden magic branches.  Ranking never
mutates source fields: URL, title, snippet, dates and provenance remain
byte-unchanged; an LLM rerank may only supply hit IDs/scores.
"""
from __future__ import annotations

import dataclasses
import datetime
import math
import time
from typing import Any, Iterable
from urllib.parse import urlsplit

from services.search_hits import SearchHit, SearchRequest, SeenVia


@dataclasses.dataclass(frozen=True)
class RankingConfig:
    """Explicit ranking coefficients (configurable; benchmark-tuned later).

    ``rrf_k`` is the standard reciprocal-rank-fusion smoothing constant.
    Weights multiply derived signals; all defaults are documented here so
    there is no hidden constant inside a branch.
    """

    rrf_k: int = 60
    rrf_weight: float = 1.0
    quality_weight: float = 0.35
    freshness_weight: float = 0.25
    coverage_weight: float = 0.25
    source_kind_weight: float = 0.20
    match_weight: float = 0.15
    health_weight: float = 0.15
    source_kind_bonus: tuple[tuple[str, float], ...] = (
        ("primary", 0.30),
        ("reference", 0.15),
        ("secondary", 0.05),
        ("unknown", 0.0),
    )
    freshness_halflife_days: float = 30.0
    freshness_fit_bonus: tuple[tuple[str, float], ...] = (
        ("day", 0.35),
        ("week", 0.25),
        ("month", 0.15),
        ("year", 0.05),
        ("any", 0.0),
    )
    #: Optional hot key; loaded only when caller asks ``load_ranking_config``.
    hot_key: str = "limits.search_ranking_config"


def _dict_tuple(mapping: dict[str, float]) -> tuple[tuple[str, float], ...]:
    return tuple(sorted((str(k), float(v)) for k, v in mapping.items()))


def load_ranking_config(hot_get=None) -> RankingConfig:
    """Load ranking config from hot config JSON, falling back to defaults.

    Unknown keys are ignored; invalid values keep the documented default.
    Never raises.
    """
    base = RankingConfig()
    if hot_get is None:
        try:
            from services import hot_config
            hot_get = hot_config.get
        except Exception:
            return base
    try:
        raw = hot_get(base.hot_key, None)
    except Exception:
        return base
    if not isinstance(raw, dict):
        return base
    known_numeric = {
        "rrf_k": int, "rrf_weight": float, "quality_weight": float,
        "freshness_weight": float, "coverage_weight": float,
        "source_kind_weight": float, "match_weight": float,
        "health_weight": float, "freshness_halflife_days": float,
    }
    updates: dict[str, Any] = {}
    for key, caster in known_numeric.items():
        if key not in raw:
            continue
        try:
            value = caster(raw[key])
        except (TypeError, ValueError):
            continue
        if key == "rrf_k":
            if value > 0:
                updates[key] = value
        elif value >= 0 and math.isfinite(float(value)):
            updates[key] = value if caster is int else float(value)
    for key in ("source_kind_bonus", "freshness_fit_bonus"):
        value = raw.get(key)
        if isinstance(value, dict):
            try:
                updates[key] = _dict_tuple(
                    {str(k): float(v) for k, v in value.items()})
            except (TypeError, ValueError):
                pass
    try:
        return dataclasses.replace(base, **updates)
    except Exception:
        return base


def _parse_iso_date(value: str) -> datetime.date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.date.fromisoformat(text[:10])
    except Exception:
        try:
            return datetime.datetime.fromisoformat(
                text.replace("Z", "+00:00")).date()
        except Exception:
            return None


def _freshness_signal(hit: SearchHit, request: SearchRequest | None,
                      config: RankingConfig, *, now: float | None) -> float:
    date = _parse_iso_date(hit.published_at)
    if date is None:
        return 0.0
    today = datetime.date.fromtimestamp(
        time.time() if now is None else float(now))
    age_days = max(0.0, (today - date).days)
    if config.freshness_halflife_days <= 0:
        decay = 1.0 if age_days == 0 else 0.0
    else:
        decay = math.pow(0.5, age_days / config.freshness_halflife_days)
    requested = str((request.freshness if request else None) or "any")
    bonus = dict(config.freshness_fit_bonus).get(requested, 0.0)
    return decay * (1.0 + bonus)


def _site_matches(request: SearchRequest | None, hit: SearchHit) -> float:
    if request is None or not request.site:
        return 0.0
    wanted = str(request.site).strip().lower()
    if not wanted:
        return 0.0
    wanted = wanted.removeprefix("site:")
    try:
        host = (urlsplit(hit.canonical_url or hit.url).hostname or "").lower()
    except Exception:
        host = ""
    if not host:
        return 0.0
    return 1.0 if host == wanted or host.endswith("." + wanted) else 0.0


def _language_matches(request: SearchRequest | None, hit: SearchHit) -> float:
    if request is None or not request.language or not hit.language:
        return 0.0
    return 1.0 if str(request.language).lower() == str(
        hit.language).lower() else 0.0


def _coverage_signal(request: SearchRequest | None, hit: SearchHit) -> float:
    if request is None:
        return 0.0
    aspects = {a.aspect_id for a in request.expected_aspects if a.aspect_id}
    claims = set(request.claim_ids or ())
    if not aspects and not claims:
        return 0.0
    sig = hit.quality_signals or {}
    hit_aspects = sig.get("aspect_ids") or ()
    if isinstance(hit_aspects, str):
        hit_aspects = (hit_aspects,)
    single_aspect = sig.get("aspect_id")
    if isinstance(single_aspect, str) and single_aspect:
        hit_aspects = tuple(hit_aspects) + (single_aspect,)
    hit_claims = sig.get("claim_ids") or ()
    if isinstance(hit_claims, str):
        hit_claims = (hit_claims,)
    single_claim = sig.get("claim_id")
    if isinstance(single_claim, str) and single_claim:
        hit_claims = tuple(hit_claims) + (single_claim,)
    matched = len(set(map(str, hit_aspects)) & aspects) + len(
        set(map(str, hit_claims)) & claims)
    total = len(aspects) + len(claims)
    return (matched / float(total)) if total else 0.0


def _rrf_score(hit: SearchHit, config: RankingConfig) -> float:
    sources: tuple[SeenVia, ...] = hit.seen_via
    if not sources:
        sources = (SeenVia(
            provider=hit.provider,
            upstream_index=hit.upstream_index or hit.index_identity,
            original_url=hit.url,
            rank=hit.rank,
            query=hit.query,
            discovered_at=hit.discovered_at,
        ),)
    k = max(1, int(config.rrf_k))
    total = 0.0
    for seen in sources:
        rank = int(seen.rank or 0)
        total += 1.0 / float(k + max(1, rank))
    return total


def _provider_health(hit: SearchHit, signals: dict[str, Any] | None) -> float:
    if signals and hit.provider in signals:
        try:
            return max(0.0, min(1.0, float(signals[hit.provider])))
        except (TypeError, ValueError):
            return 0.0
    sig = hit.quality_signals or {}
    try:
        raw = sig.get("provider_health")
        if raw is not None:
            return max(0.0, min(1.0, float(raw)))
    except (TypeError, ValueError):
        pass
    return 0.0


def score_hits(
        hits: Iterable[SearchHit],
        *,
        request: SearchRequest | None = None,
        config: RankingConfig | None = None,
        provider_health: dict[str, Any] | None = None,
        now: float | None = None,
) -> list[tuple[SearchHit, float]]:
    """Return ``[(hit, score)]`` pairs without modifying any hit fields."""
    cfg = config or load_ranking_config()
    kind_bonus = dict(cfg.source_kind_bonus)
    scored: list[tuple[SearchHit, float]] = []
    for hit in hits or ():
        base = _rrf_score(hit, cfg) * cfg.rrf_weight
        sig = hit.quality_signals or {}
        try:
            quality = float(sig.get("quality", 0.0) or 0.0)
        except (TypeError, ValueError):
            quality = 0.0
        quality = max(0.0, min(1.0, quality))
        freshness = _freshness_signal(hit, request, cfg, now=now)
        coverage = _coverage_signal(request, hit)
        kind = float(kind_bonus.get(str(hit.source_kind or "unknown"),
                                    0.0))
        match = max(_site_matches(request, hit),
                    _language_matches(request, hit))
        health = _provider_health(hit, provider_health)
        score = (base
                 + cfg.quality_weight * quality
                 + cfg.freshness_weight * freshness
                 + cfg.coverage_weight * coverage
                 + cfg.source_kind_weight * kind
                 + cfg.match_weight * match
                 + cfg.health_weight * health)
        scored.append((hit, score))
    return scored


def fuse_and_rank(
        hits: Iterable[SearchHit],
        *,
        request: SearchRequest | None = None,
        config: RankingConfig | None = None,
        provider_health: dict[str, Any] | None = None,
        now: float | None = None,
) -> tuple[SearchHit, ...]:
    """Deterministic fusion/ranking of merged hits (stable tie-break by ID)."""
    scored = score_hits(
        hits, request=request, config=config,
        provider_health=provider_health, now=now)
    original_index = {hit.hit_id: idx for idx, (hit, _score) in
                      enumerate(scored)}
    ordered = sorted(
        scored,
        key=lambda item: (-round(item[1], 12), original_index[item[0].hit_id],
                          item[0].hit_id))
    return tuple(hit for hit, _score in ordered)


def rank_with_scores(
        hits: Iterable[SearchHit],
        *,
        request: SearchRequest | None = None,
        config: RankingConfig | None = None,
        provider_health: dict[str, Any] | None = None,
        now: float | None = None,
) -> tuple[tuple[SearchHit, ...], dict[str, float]]:
    scored = score_hits(
        hits, request=request, config=config,
        provider_health=provider_health, now=now)
    index = {hit.hit_id: idx for idx, (hit, _s) in enumerate(scored)}
    ordered = sorted(
        scored,
        key=lambda item: (-round(item[1], 12), index[item[0].hit_id],
                          item[0].hit_id))
    return tuple(hit for hit, _s in ordered), {
        hit.hit_id: float(score) for hit, score in scored}


@dataclasses.dataclass(frozen=True)
class RerankResult:
    hits: tuple[SearchHit, ...]
    applied: bool
    method: str
    reason: str = ""
    rejected_ids: tuple[str, ...] = ()
    missing_ids: tuple[str, ...] = ()
    scores: tuple[tuple[str, float], ...] = ()

    def trace(self) -> dict[str, Any]:
        return {
            "applied": self.applied,
            "method": self.method,
            "reason": self.reason,
            "rejected_ids": list(self.rejected_ids),
            "missing_ids": list(self.missing_ids),
            "scores": [{"hit_id": hid, "score": score}
                       for hid, score in self.scores],
        }


def apply_id_rerank(
        hits: Iterable[SearchHit],
        id_scores: Any,
        *,
        fallback_trace_reason: str = "invalid_scores",
) -> RerankResult:
    """Rerank strictly by hit IDs/scores; never touch hit content/provenance.

    Accepts ``[{"hit_id": ..., "score": ...}, ...]`` or a mapping
    ``{hit_id: score}``.  Unknown/invalid IDs are rejected; an empty/invalid
    result falls back to the deterministic input order with an honest trace.
    """
    original = tuple(hits or ())
    by_id = {hit.hit_id: hit for hit in original}
    original_pos = {hit.hit_id: idx for idx, hit in enumerate(original)}
    parsed: list[tuple[str, float]] = []
    rejected: list[str] = []
    items: list[tuple[Any, Any]] = []
    if isinstance(id_scores, dict):
        items = list(id_scores.items())
        for hid, score in items:
            hid_s = str(hid or "")
            if hid_s not in by_id:
                rejected.append(hid_s)
                continue
            try:
                value = float(score)
            except (TypeError, ValueError):
                rejected.append(hid_s)
                continue
            if not math.isfinite(value):
                rejected.append(hid_s)
                continue
            parsed.append((hid_s, value))
    elif isinstance(id_scores, (list, tuple)):
        for entry in id_scores:
            if isinstance(entry, dict):
                hid = entry.get("hit_id", entry.get("id"))
                score = entry.get("score")
            elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
                hid, score = entry[0], entry[1]
            else:
                continue
            hid_s = str(hid or "")
            if hid_s not in by_id:
                rejected.append(hid_s)
                continue
            try:
                value = float(score)
            except (TypeError, ValueError):
                rejected.append(hid_s)
                continue
            if not math.isfinite(value):
                rejected.append(hid_s)
                continue
            parsed.append((hid_s, value))
    elif id_scores is not None:
        return RerankResult(
            hits=original, applied=False,
            method="deterministic", reason=fallback_trace_reason,
            rejected_ids=(), missing_ids=tuple(by_id), scores=())
    if not parsed:
        return RerankResult(
            hits=original, applied=False,
            method="deterministic", reason=fallback_trace_reason,
            rejected_ids=tuple(dict.fromkeys(i for i in rejected if i)),
            missing_ids=tuple(by_id), scores=())
    # Deduplicate IDs: keep the strongest score seen for the same id.
    best: dict[str, float] = {}
    for hid, score in parsed:
        if hid not in best or score > best[hid]:
            best[hid] = score
    ordered_ids = sorted(
        best, key=lambda hid: (-best[hid], original_pos[hid], hid))
    ordered = [by_id[hid] for hid in ordered_ids]
    included = set(ordered_ids)
    ordered.extend(hit for hit in original if hit.hit_id not in included)
    missing = tuple(hid for hid in by_id if hid not in best)
    return RerankResult(
        hits=tuple(ordered),
        applied=True,
        method="id_scores",
        reason="",
        rejected_ids=tuple(dict.fromkeys(i for i in rejected if i)),
        missing_ids=missing,
        scores=tuple((hid, best[hid]) for hid in ordered_ids),
    )
