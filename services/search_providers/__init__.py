"""Internal search provider adapters (single owner: SearchAggregator)."""
from services.search_providers.base import (
    ProviderAdapter,
    classify_http_status,
    deadline_exhausted,
    effective_timeout,
    epoch_now,
    make_hit,
    normalize_date,
    outcome_from_exception,
    probe_outcome_from_outcome,
)
from services.search_providers.registry import (
    IMPLEMENTED_PROVIDER_IDS,
    PROVIDER_KEY_REGISTRY,
    PROVIDER_SPECS,
    ProviderSpec,
    build_adapters,
    get_spec,
    implemented_specs,
    provider_key_registry,
)

__all__ = [
    "ProviderAdapter",
    "ProviderSpec",
    "classify_http_status",
    "deadline_exhausted",
    "effective_timeout",
    "epoch_now",
    "make_hit",
    "normalize_date",
    "outcome_from_exception",
    "probe_outcome_from_outcome",
    "IMPLEMENTED_PROVIDER_IDS",
    "PROVIDER_KEY_REGISTRY",
    "PROVIDER_SPECS",
    "build_adapters",
    "get_spec",
    "implemented_specs",
    "provider_key_registry",
]
