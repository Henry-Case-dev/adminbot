"""Adaptive search strategy, query variants and continuation/stop policy.

Deterministic over ``SearchRequest``, available provider health and
structured expected aspects/claims from the existing L1/FC layer.  There is no
regex topic dictionary, no second LLM planner and **no fixed provider/wave
cap**: provider selection is driven by required capability and distinct-index
coverage, and refinement continues while a new canonical query variant,
concrete gap and real progress exist under real deadline/capacity/quota/
Retry-After limits.
"""
from __future__ import annotations

import dataclasses
import math
import time
from typing import Any, Iterable

from services.search_hits import (
    Coverage,
    ExpectedAspect,
    Novelty,
    QueryVariant,
    SearchBatch,
    SearchHit,
    SearchRequest,
)

# Capability names are the frozen intent taxonomy declared by adapters/requests.
CAP_GENERAL = "general"
CAP_FRESH_NEWS = "fresh_news"
CAP_TECHNICAL = "technical"
CAP_REGIONAL_RU = "regional_ru"
CAP_SCIENCE = "science"

_INTENT_CAPABILITY = {
    "general": CAP_GENERAL,
    "unknown": CAP_GENERAL,
    "fresh_news": CAP_FRESH_NEWS,
    "technical": CAP_TECHNICAL,
    "regional_ru": CAP_REGIONAL_RU,
    "science": CAP_SCIENCE,
    "claim_check": CAP_GENERAL,
    "url_read": CAP_GENERAL,
    "chat_memory": CAP_GENERAL,
}


@dataclasses.dataclass(frozen=True)
class StrategyConfig:
    """Explicit configurable policy (no hidden provider/wave cap).

    ``base_index_groups`` is a *need* for distinct known index identities in
    a simple discovery question; structured aspects/claims and fresh/news
    needs raise the need dynamically.  There is no upper cap: selection stops
    when the need is met or no further available provider adds a new known
    index/capability.
    """

    base_index_groups: int = 1
    structured_index_groups_base: int = 2
    aspects_per_index_group: int = 2
    freshness_index_groups: int = 2
    capability_weight: float = 1.0
    quality_weight: float = 1.0
    provider_quality: tuple[tuple[str, float], ...] = (
        ("tavily", 1.05), ("exa", 1.0), ("langsearch", 1.0),
        ("diffbot", 1.0), ("you_free_mcp", 1.0), ("ddgs", 0.9),
    )
    hot_key: str = "limits.search_strategy_config"


def load_strategy_config(hot_get=None) -> StrategyConfig:
    base = StrategyConfig()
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
    updates: dict[str, Any] = {}
    for key in ("base_index_groups", "structured_index_groups_base",
                "freshness_index_groups"):
        if key in raw:
            try:
                val = int(raw[key])
            except (TypeError, ValueError):
                continue
            if val >= 1:
                updates[key] = val
    for key in ("aspects_per_index_group",):
        if key in raw:
            try:
                val = int(raw[key])
            except (TypeError, ValueError):
                continue
            if val >= 1:
                updates[key] = val
    for key in ("capability_weight", "quality_weight"):
        if key in raw:
            try:
                val = float(raw[key])
            except (TypeError, ValueError):
                continue
            if math.isfinite(val) and val >= 0:
                updates[key] = val
    pq = raw.get("provider_quality")
    if isinstance(pq, dict):
        try:
            updates["provider_quality"] = tuple(sorted(
                (str(k), float(v)) for k, v in pq.items()))
        except (TypeError, ValueError):
            pass
    try:
        return dataclasses.replace(base, **updates)
    except Exception:
        return base


@dataclasses.dataclass(frozen=True)
class ProviderRuntime:
    """Per-call provider availability/health snapshot."""

    provider_id: str
    index_identity: str = "unknown"
    capabilities: frozenset[str] = frozenset({"general"})
    requires_key: bool = False
    configured: bool = True
    available: bool = True
    quota_exhausted: bool = False
    retry_after_seconds: float | None = None
    free_mode: bool = True


@dataclasses.dataclass(frozen=True)
class WavePlan:
    round_index: int
    variants: tuple[QueryVariant, ...]
    provider_ids: tuple[str, ...]
    reason: str = ""
    gaps: tuple[str, ...] = ()


def provider_runtime_for(adapter: Any, *, blocked_retry_after: float | None = None,
                         quota_exhausted: bool = False) -> ProviderRuntime:
    configured = bool(adapter.is_configured())
    available = bool(configured and not quota_exhausted
                     and not (blocked_retry_after and blocked_retry_after > 0))
    return ProviderRuntime(
        provider_id=str(adapter.provider_id),
        index_identity=str(adapter.index_identity or "unknown"),
        capabilities=frozenset(getattr(adapter, "capabilities", ()) or
                               ("general",)),
        requires_key=bool(getattr(adapter, "requires_key", False)),
        configured=configured,
        available=available,
        quota_exhausted=bool(quota_exhausted),
        retry_after_seconds=blocked_retry_after,
        free_mode=bool(getattr(adapter, "free_mode", True)),
    )


def _requested_capability(request: SearchRequest) -> str:
    return _INTENT_CAPABILITY.get(str(request.intent_class or "general"),
                                  CAP_GENERAL)


def _expected_aspects(request: SearchRequest) -> tuple[ExpectedAspect, ...]:
    return tuple(request.expected_aspects or ())


def _need_distinct_index_groups(request: SearchRequest,
                                config: StrategyConfig) -> int:
    aspects = _expected_aspects(request)
    claims = tuple(request.claim_ids or ())
    if aspects or claims:
        items = len(aspects) + len(claims)
        per = max(1, int(config.aspects_per_index_group or 1))
        need = max(int(config.structured_index_groups_base),
                   int(math.ceil(items / float(per))))
    else:
        need = int(config.base_index_groups or 1)
    if request.freshness and str(request.freshness) != "any":
        need = max(need, int(config.freshness_index_groups or 2))
    if str(request.intent_class) in ("fresh_news", "science", "claim_check"):
        need = max(need, int(config.structured_index_groups_base or 2))
    return max(1, need)


def _provider_score(provider: ProviderRuntime, capability: str,
                    config: StrategyConfig) -> float:
    caps = provider.capabilities or frozenset()
    if capability in caps:
        cap_match = 1.0
    elif CAP_GENERAL in caps:
        cap_match = 0.35
    else:
        cap_match = 0.0
    quality = dict(config.provider_quality).get(provider.provider_id, 0.5)
    score = config.capability_weight * cap_match + config.quality_weight * quality
    if provider.free_mode:
        score += 0.01
    return score


def select_providers(
        request: SearchRequest,
        providers: Iterable[ProviderRuntime],
        config: StrategyConfig | None = None,
) -> tuple[tuple[str, ...], dict[str, Any]]:
    """Choose providers adaptively.  Returns (provider_ids, trace)."""
    cfg = config or load_strategy_config()
    trace: dict[str, Any] = {"reason": "", "override": None, "gaps": []}
    if request.user_forbidden or str(request.intent_class) == "chat_memory" \
            or not str(request.query or "").strip():
        trace["reason"] = "search_forbidden_or_empty"
        return (), trace
    pool = [p for p in providers if p.configured and p.free_mode]
    override = request.strategy_override
    if override is not None and override.mode == "manual":
        wanted = tuple(str(x) for x in override.provider_ids or ())
        by_id = {p.provider_id: p for p in pool}
        chosen: list[str] = []
        rejected: list[str] = []
        for pid in wanted:
            prov = by_id.get(pid)
            if prov is None or not prov.available or prov.quota_exhausted:
                rejected.append(pid)
                continue
            chosen.append(pid)
        trace["override"] = {
            "mode": "manual",
            "requested": list(wanted),
            "validated": bool(chosen) and not rejected,
            "selected": list(chosen),
            "rejected": rejected,
        }
        if chosen:
            trace["reason"] = "manual_override_validated"
            return tuple(chosen), trace
        trace["reason"] = "manual_override_empty"
        # invalid override never enables unavailable/paid providers; continue
        # with adaptive selection from validated available free providers.
    available = [p for p in pool if p.available and not p.quota_exhausted]
    if not available:
        trace["reason"] = "no_available_provider"
        return (), trace
    capability = _requested_capability(request)
    need = _need_distinct_index_groups(request, cfg)
    # Sort deterministically by score desc then id.
    ranked = sorted(
        available,
        key=lambda p: (-round(_provider_score(p, capability, cfg), 12),
                       p.provider_id))
    chosen_ids: list[str] = []
    known_indexes: set[str] = set()
    covered_caps: set[str] = set()
    # First select providers matching the requested capability / structured
    # needs until the distinct known-index need is met.
    for prov in ranked:
        if not chosen_ids:
            chosen_ids.append(prov.provider_id)
            if prov.index_identity not in ("", "unknown"):
                known_indexes.add(prov.index_identity)
            if capability in prov.capabilities:
                covered_caps.add(capability)
            continue
        adds_known_index = prov.index_identity not in ("", "unknown") \
            and prov.index_identity not in known_indexes
        adds_capability = capability in prov.capabilities \
            and capability not in covered_caps
        needs_known_index = len(known_indexes) < need and adds_known_index
        # If we still need known indexes and this provider has an unknown
        # index, skip it only while there exists a remaining known-index
        # candidate; otherwise keep recall from the unknown provider later.
        if needs_known_index or adds_capability:
            chosen_ids.append(prov.provider_id)
            if prov.index_identity not in ("", "unknown"):
                known_indexes.add(prov.index_identity)
            if capability in prov.capabilities:
                covered_caps.add(capability)
            continue
        # Do not call all providers blindly: remaining providers add neither a
        # required new known index nor a needed capability.
        continue
    trace.update({
        "reason": "adaptive_capability_and_index_need",
        "capability": capability,
        "needed_index_groups": need,
        "selected": list(chosen_ids),
        "known_indexes": sorted(known_indexes),
        "provider_scores": {
            p.provider_id: round(_provider_score(p, capability, cfg), 4)
            for p in ranked
        },
    })
    return tuple(chosen_ids), trace


def initial_variants(request: SearchRequest) -> tuple[QueryVariant, ...]:
    query = str(request.query or "").strip()
    if not query:
        return ()
    return (QueryVariant(
        text=query,
        purpose="initial",
        expected_gap="",
        language=request.language,
        region=request.region,
        site=request.site,
        freshness=request.freshness,
        claim_ids=tuple(request.claim_ids or ()),
        aspect_ids=(),
    ),)


def canonical_variant_key(variant: QueryVariant) -> tuple:
    """Identity of a query variant (prevents repeated equivalent queries)."""
    return (
        " ".join(str(variant.text or "").lower().split()),
        str(variant.language or ""),
        str(variant.region or ""),
        str(variant.site or ""),
        str(variant.freshness or ""),
        tuple(sorted(variant.claim_ids or ())),
        tuple(sorted(variant.aspect_ids or ())),
    )


def build_refinement_variants(
        request: SearchRequest,
        coverage: Coverage | None,
        attempted_keys: set[tuple],
        *,
        limit_gaps: int | None = None,
) -> tuple[QueryVariant, ...]:
    """Construct new canonical refinement variants for concrete gaps.

    Gaps come from structured expected aspects/claims (L1/FC), not from code
    topic dictionaries.  A variant already attempted (same canonical key) is
    never repeated.
    """
    base_query = str(request.query or "").strip()
    if not base_query:
        return ()
    coverage = coverage or Coverage()
    uncovered_aspects = list(coverage.uncovered_aspect_ids or ())
    aspects_by_id = {a.aspect_id: a for a in _expected_aspects(request)
                     if a.aspect_id}
    uncovered_claims = list(coverage.uncovered_claim_ids or ())
    out: list[QueryVariant] = []
    for aid in uncovered_aspects:
        aspect = aspects_by_id.get(aid)
        description = str(aspect.description if aspect else "").strip()
        if not description:
            continue
        claimant_ids = tuple(aspect.claim_ids if aspect else ())
        variant = QueryVariant(
            text=f"{base_query} {description}".strip(),
            purpose="refine",
            expected_gap=f"aspect:{aid}",
            language=request.language,
            region=request.region,
            site=request.site,
            freshness=request.freshness,
            claim_ids=claimant_ids or tuple(request.claim_ids or ()),
            aspect_ids=(aid,),
        )
        key = canonical_variant_key(variant)
        if key in attempted_keys:
            continue
        attempted_keys.add(key)
        out.append(variant)
        if limit_gaps is not None and len(out) >= int(limit_gaps):
            break
    if not out:
        for cid in uncovered_claims:
            variant = QueryVariant(
                text=f"{base_query} {cid}".strip(),
                purpose="refine",
                expected_gap=f"claim:{cid}",
                language=request.language,
                region=request.region,
                site=request.site,
                freshness=request.freshness,
                claim_ids=(cid,),
                aspect_ids=(),
            )
            key = canonical_variant_key(variant)
            if key in attempted_keys:
                continue
            attempted_keys.add(key)
            out.append(variant)
            if limit_gaps is not None and len(out) >= int(limit_gaps):
                break
    return tuple(out)


def next_wave(
        request: SearchRequest,
        batch: SearchBatch,
        *,
        attempted_keys: set[tuple],
        round_index: int,
        coverage: Coverage | None = None,
        providers: Iterable[ProviderRuntime] | None = None,
        config: StrategyConfig | None = None,
) -> WavePlan | None:
    """Return the next useful refinement wave or ``None`` when none exists."""
    if request.user_forbidden:
        return None
    current_coverage = coverage or batch.coverage or Coverage()
    uncovered = ((current_coverage.uncovered_aspect_ids or ())
                 + (current_coverage.uncovered_claim_ids or ()))
    if not uncovered:
        return None
    # One concrete gap per wave: each wave records its own variant and
    # progress; there is no cap on the total number of waves (a new gap
    # continues the next wave while progress and real resources permit).
    variants = build_refinement_variants(
        request, current_coverage, attempted_keys, limit_gaps=1)
    if not variants:
        return None
    provider_ids: tuple[str, ...]
    if providers is not None:
        provider_ids, _trace = select_providers(
            request, providers, config or load_strategy_config())
    else:
        provider_ids = tuple(dict.fromkeys(
            outcome.provider for outcome in batch.outcomes
            if outcome.provider))
    if not provider_ids:
        return None
    return WavePlan(
        round_index=round_index,
        variants=variants,
        provider_ids=provider_ids,
        reason="uncovered_structured_gaps",
        gaps=tuple(v.expected_gap for v in variants),
    )


@dataclasses.dataclass(frozen=True)
class StopDecision:
    reason: str
    detail: str = ""
    limitations: tuple[str, ...] = ()


def is_quota_outcome(outcome: Any) -> bool:
    status = str(getattr(outcome, "status", "") or "")
    error_code = str(getattr(outcome, "error_code", "") or "").lower()
    usage = getattr(outcome, "usage", None) or {}
    if status not in ("rate_limited", "unavailable"):
        return False
    if "quota" in error_code or "exhaust" in error_code:
        return True
    if isinstance(usage, dict):
        if usage.get("quota_exhausted") or \
                str(usage.get("quota_state") or "") == "exhausted":
            return True
    return False


def round_outcome_decision(
        outcomes: tuple[Any, ...],
        *,
        total_hits: int,
        total_raw_hits_this_round: int,
        novelty: Novelty | None = None,
        had_previous_hits: bool = False,
        deadline_remaining: float | None = None,
) -> StopDecision | None:
    """Evaluate honest technical/resource stops from actual outcomes."""
    if not outcomes:
        return StopDecision("no_provider_configured",
                            "no provider was invoked")
    statuses = [str(getattr(o, "status", "") or "") for o in outcomes]
    if all(s == "not_configured" for s in statuses):
        return StopDecision("no_provider_configured",
                            "all selected providers lack configuration")
    if all(s == "skipped" for s in statuses):
        return StopDecision("all_unavailable", "all providers skipped")
    technical = {
        "not_configured", "unauthorized", "forbidden", "timeout",
        "bad_payload", "network_error", "unavailable", "skipped",
    }
    if all(s in technical or s == "rate_limited" for s in statuses):
        quota = [o for o in outcomes if is_quota_outcome(o)]
        rate = [o for o in outcomes if str(getattr(o, "status", "")) ==
                "rate_limited"]
        if quota and len(quota) == len(outcomes):
            return StopDecision("quota", "all providers report quota exhausted")
        if rate:
            retry_values = [
                float(getattr(o, "retry_after_seconds", 0) or 0.0)
                for o in rate]
            retry_after = max(retry_values) if retry_values else 0.0
            if deadline_remaining is not None and retry_after > \
                    deadline_remaining:
                return StopDecision(
                    "deadline",
                    f"retry_after={retry_after:.1f}s exceeds remaining "
                    f"deadline={deadline_remaining:.1f}s")
            return StopDecision(
                "retry_after",
                f"providers rate limited; retry_after={retry_after:.1f}s")
        if all(s not in ("ok", "empty") for s in statuses):
            return StopDecision("all_unavailable",
                                "all providers failed or are unavailable")
    if total_raw_hits_this_round == 0 and total_hits == 0:
        if all(s == "empty" for s in statuses):
            return StopDecision("no_new_hits", "all providers returned empty")
        # Mixed ok/empty with zero hits = honest no hits.
        return StopDecision("no_new_hits", "no hits returned")
    if total_raw_hits_this_round > 0 and not (novelty and novelty.is_progress):
        return StopDecision(
            "no_new_hits",
            "provider hits added no new canonical URL/cluster/coverage")
    return None


def novelty_gaps(
        previous: Novelty | None,
        current: Novelty | None) -> bool:
    return bool(current and current.is_progress)


def deadline_remaining(deadline: Any, *, now: float | None = None
                       ) -> float | None:
    if deadline is None:
        return None
    moment = time.time() if now is None else float(now)
    return deadline.remaining(moment)


def capacity_exhausted(request: SearchRequest, observed_chars: int) -> bool:
    cap = request.evidence_capacity
    if cap is None:
        return False
    limits = [v for v in (cap.effective_search_limit_chars,
                          cap.evidence_budget_chars, cap.hard_ceiling_chars)
              if v is not None and int(v) > 0]
    if not limits:
        return False
    return int(observed_chars) >= min(int(v) for v in limits)
