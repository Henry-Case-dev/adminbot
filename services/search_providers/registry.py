"""Provider registry, metadata and adapter construction.

P1 baseline adapters are implemented here; P2/optional/specialized entries
are declared in the key registry without production adapters until their
admission benchmark / configuration requires them.  No paid endpoint or
card-required provider is present.
"""
from __future__ import annotations

import dataclasses
from typing import Any, Callable

from services.search_providers.base import ProviderAdapter
from services.search_providers.ddgs_adapter import DdgsAdapter
from services.search_providers.diffbot import DiffbotAdapter
from services.search_providers.exa import ExaAdapter
from services.search_providers.langsearch import LangSearchAdapter
from services.search_providers.tavily import TavilyAdapter
from services.search_providers.you_free_mcp import YouFreeMcpAdapter


@dataclasses.dataclass(frozen=True)
class ProviderSpec:
    provider_id: str
    index_identity: str
    adapter_cls: type[ProviderAdapter] | None
    requires_key: bool
    free_mode: bool
    capabilities: tuple[str, ...]
    pg_key: str = ""
    env_name: str = ""
    default_timeout: float = 10.0
    tier: str = "P1"
    implemented: bool = True
    notes: str = ""


PROVIDER_SPECS: tuple[ProviderSpec, ...] = (
    ProviderSpec(
        provider_id="tavily", index_identity="tavily",
        adapter_cls=TavilyAdapter, requires_key=True, free_mode=True,
        capabilities=("general", "fresh_news", "technical"),
        pg_key="keys.tavily_api_key", env_name="TAVILY_API_KEY",
        default_timeout=5.0, tier="P1",
        notes="Preserved existing provider; basic free search only, no paid "
              "advanced mode."),
    ProviderSpec(
        provider_id="exa", index_identity="exa",
        adapter_cls=ExaAdapter, requires_key=True, free_mode=True,
        capabilities=("general", "technical", "science"),
        pg_key="keys.exa_api_key", env_name="EXA_API_KEY",
        default_timeout=10.0, tier="P1",
        notes="Preserved existing provider; no automatic paid switch."),
    ProviderSpec(
        provider_id="langsearch", index_identity="langsearch",
        adapter_cls=LangSearchAdapter, requires_key=True, free_mode=True,
        capabilities=("general", "fresh_news", "technical", "regional_ru"),
        pg_key="keys.langsearch_api_key", env_name="LANGSEARCH_API_KEY",
        default_timeout=10.0, tier="P1",
        notes="Free plan; quota is token-based and reported by actual usage, "
              "never a fixed query cap."),
    ProviderSpec(
        provider_id="diffbot", index_identity="diffbot",
        adapter_cls=DiffbotAdapter, requires_key=True, free_mode=True,
        capabilities=("general", "technical", "fresh_news"),
        pg_key="keys.diffbot_token", env_name="DIFFBOT_TOKEN",
        default_timeout=10.0, tier="P1",
        notes="Free web search credits; real 5 req/min limit respected."),
    ProviderSpec(
        provider_id="you_free_mcp", index_identity="you.com",
        adapter_cls=YouFreeMcpAdapter, requires_key=False, free_mode=True,
        capabilities=("general", "fresh_news", "technical"),
        default_timeout=12.0, tier="P1",
        notes="Keyless free-profile MCP endpoint (no paid profile/tools)."),
    ProviderSpec(
        provider_id="ddgs", index_identity="unknown",
        adapter_cls=DdgsAdapter, requires_key=False, free_mode=True,
        capabilities=("general", "fresh_news", "technical", "regional_ru"),
        default_timeout=15.0, tier="P1",
        notes="Keyless maintained ddgs meta-search; upstream engine recorded "
              "only when provider metadata supplies it."),
)

IMPLEMENTED_PROVIDER_IDS: tuple[str, ...] = tuple(
    spec.provider_id for spec in PROVIDER_SPECS if spec.implemented)


#: Complete key policy registry (including optional/P2/keyless/forbidden
#: entries) for capability/probe/admin metadata.  ``implemented`` marks
#: whether a production adapter exists in this slice.
PROVIDER_KEY_REGISTRY: tuple[dict[str, Any], ...] = (
    {"provider": "tavily", "env": "TAVILY_API_KEY",
     "pg_key": "keys.tavily_api_key", "requires_key": True,
     "optional": False, "keyless": False, "tier": "P1", "implemented": True,
     "role": "general"},
    {"provider": "exa", "env": "EXA_API_KEY",
     "pg_key": "keys.exa_api_key", "requires_key": True,
     "optional": False, "keyless": False, "tier": "P1", "implemented": True,
     "role": "semantic/technical"},
    {"provider": "langsearch", "env": "LANGSEARCH_API_KEY",
     "pg_key": "keys.langsearch_api_key", "requires_key": True,
     "optional": False, "keyless": False, "tier": "P1", "implemented": True,
     "role": "general/regional"},
    {"provider": "diffbot", "env": "DIFFBOT_TOKEN",
     "pg_key": "keys.diffbot_token", "requires_key": True,
     "optional": False, "keyless": False, "tier": "P1", "implemented": True,
     "role": "independent index"},
    {"provider": "you_free_mcp", "env": "", "pg_key": "",
     "requires_key": False, "optional": False, "keyless": True,
     "tier": "P1", "implemented": True,
     "endpoint": "https://api.you.com/mcp?profile=free", "role": "general/news"},
    {"provider": "ddgs", "env": "", "pg_key": "",
     "requires_key": False, "optional": False, "keyless": True,
     "tier": "P1", "implemented": True, "role": "general/regional"},
    {"provider": "serpapi", "env": "SERPAPI_API_KEY",
     "pg_key": "keys.serpapi_api_key", "requires_key": True,
     "optional": True, "keyless": False, "tier": "optional-reserve",
     "implemented": False, "role": "rare independent reserve"},
    {"provider": "serper", "env": "SERPER_API_KEY",
     "pg_key": "keys.serper_api_key", "requires_key": True,
     "optional": True, "keyless": False, "tier": "optional-trial",
     "implemented": False, "role": "one-time trial only"},
    {"provider": "openalex", "env": "OPENALEX_API_KEY",
     "pg_key": "keys.openalex_api_key", "requires_key": True,
     "optional": True, "keyless": False, "tier": "optional-science",
     "implemented": False, "role": "science only"},
    {"provider": "firecrawl", "env": "FIRECRAWL_API_KEY",
     "pg_key": "keys.firecrawl_api_key", "requires_key": False,
     "optional": True, "keyless": True, "tier": "P2", "implemented": False,
     "role": "keyless read fallback / search after benchmark"},
    {"provider": "parallel", "env": "", "pg_key": "",
     "requires_key": False, "optional": True, "keyless": True,
     "tier": "P2", "implemented": False,
     "endpoint": "https://mcp.parallel.ai/mcp",
     "role": "keyless MCP after benchmark (no paid credits)"},
    {"provider": "jina_reader", "env": "", "pg_key": "",
     "requires_key": False, "optional": True, "keyless": True,
     "tier": "P2-reader", "implemented": False, "role": "fallback extractor"},
    {"provider": "searxng", "env": "", "pg_key": "",
     "requires_key": False, "optional": True, "keyless": True,
     "tier": "excluded-default", "implemented": False,
     "role": "self-hosted not installed by default"},
)

#: Providers explicitly excluded by the owner's $0/card rules.
EXCLUDED_PROVIDERS: tuple[str, ...] = (
    "brave_card_required", "parallel_paid_credits", "bing_web_search",
    "google_cse", "any_card_required_or_captcha_bypass",
)


def get_spec(provider_id: str) -> ProviderSpec | None:
    for spec in PROVIDER_SPECS:
        if spec.provider_id == provider_id:
            return spec
    return None


def implemented_specs() -> tuple[ProviderSpec, ...]:
    return tuple(s for s in PROVIDER_SPECS if s.implemented and s.adapter_cls)


def provider_key_registry() -> tuple[dict[str, Any], ...]:
    return tuple(dict(row) for row in PROVIDER_KEY_REGISTRY)


def build_adapters(
        *,
        client_provider: Callable[[], Any],
        key_resolver: Callable[[str], str] | None = None,
        overrides: dict[str, str] | None = None,
        timeout_overrides: dict[str, float] | None = None,
        ddgs_factory: Any = None,
        only: tuple[str, ...] | None = None,
) -> dict[str, ProviderAdapter]:
    """Construct the implemented P1 adapters (all keyless/keyed metadata)."""
    adapters: dict[str, ProviderAdapter] = {}
    for spec in implemented_specs():
        if only is not None and spec.provider_id not in only:
            continue
        if spec.adapter_cls is None:
            continue
        timeout = spec.default_timeout
        if timeout_overrides and spec.provider_id in timeout_overrides:
            try:
                timeout = float(timeout_overrides[spec.provider_id])
            except (TypeError, ValueError):
                timeout = spec.default_timeout
        kwargs: dict[str, Any] = {
            "client_provider": client_provider,
            "key_resolver": key_resolver,
            "overrides": overrides or {},
            "timeout": timeout,
        }
        if spec.provider_id == "ddgs":
            kwargs["ddgs_factory"] = ddgs_factory
        adapters[spec.provider_id] = spec.adapter_cls(**kwargs)
    return adapters
