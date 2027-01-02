"""P0-C (2026-12-16) — endpoint capability validation, provider error taxonomy
and route-level circuit/cooldown shared by every role of one LLM client.

The owner directive for the 15–16.12.2026 production incident requires:

* endpoints are used only for a purpose they are configured for (an endpoint
  configured as an embeddings endpoint must not receive chat completions —
  the misrouted legacy ``LLM_FALLBACK_*`` pair inherited by role chains);
* provider failures are classified by their real meaning (402 balance,
  403 quota vs real auth failure, 429 Retry-After, transient transport/5xx,
  unsupported capability/config defect) instead of collapsing into generic
  auth errors and blind retries;
* route/model-level circuits + cooldowns are shared across roles so a storm
  of background/interactive calls does not hammer an unavailable route;
  controlled half-open probes recover automatically without a restart;
* interactive dialogue/explicit actions get priority over expensive
  background work when a route is recovering.

No provider host, model name or credential is hardcoded here: the capability
rule is derived from the configured endpoint slots, and error categories are
derived from HTTP status + structured provider error codes.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import re
import threading
import time
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from config.settings import settings
from services import hot_config as hot
from services import secret_mask as _secret_mask

logger = logging.getLogger(__name__)


def _env_float_min(name: str, default: float, minimum: float) -> float:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return float(default)
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        return float(default)
    if value != value or value in (float("inf"), float("-inf")):
        return float(default)
    return max(float(minimum), value)


def _env_int_min(name: str, default: int, minimum: int) -> int:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return int(default)
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return int(default)
    return max(int(minimum), value)


# ── Endpoint capability validation ─────────────────────────────────────────

#: Effective slot specifications: every configured endpoint slot is resolved
#: to its *effective* value before purposes are derived. ``(config_key,
#: settings_attr, model_key, model_attr, credential_key, credential_attr)``.
_CHAT_SLOT_SPECS: tuple[tuple[str, str | None, str, str, str, str, str, str], ...] = (
    ("answers.primary", "models.llm_base_url", "LLM_BASE_URL",
     "models.llm_model_name", "LLM_MODEL_NAME",
     "keys.llm_api_key", "LLM_API_KEY", "chat"),
    ("answers.reserve", "models.llm_fallback_base_url", "LLM_FALLBACK_BASE_URL",
     "models.llm_fallback_model", "LLM_FALLBACK_MODEL",
     "keys.llm_fallback_api_key", "LLM_FALLBACK_API_KEY", "legacy_reserve"),
    ("service.primary", "models.service_primary_base_url", None,
     "models.service_primary_model_name", None,
     "keys.service_primary_api_key", None, "chat"),
    ("service.reserve", "models.service_reserve_base_url", None,
     "models.service_reserve_model_name", None,
     "keys.service_reserve_api_key", None, "chat"),
    ("summary.l1", "models.summary_l1_base_url", "SUMMARY_L1_BASE_URL",
     "models.summary_l1_model_name", "SUMMARY_L1_MODEL_NAME",
     "keys.summary_l1_api_key", "SUMMARY_L1_API_KEY", "chat"),
    ("summary.l2", "models.summary_l2_base_url", "SUMMARY_L2_BASE_URL",
     "models.summary_l2_model_name", "SUMMARY_L2_MODEL_NAME",
     "keys.summary_l2_api_key", "SUMMARY_L2_API_KEY", "chat"),
    ("summary.review", "models.summary_l2_reviewer_base_url",
     "SUMMARY_L2_REVIEWER_BASE_URL",
     "models.summary_l2_reviewer_model_name", "SUMMARY_L2_REVIEWER_MODEL_NAME",
     "keys.summary_l2_reviewer_api_key", "SUMMARY_L2_REVIEWER_API_KEY", "chat"),
    ("intel.history", "models.intel_history_base_url", "INTEL_HISTORY_BASE_URL",
     "models.intel_history_model_name", "INTEL_HISTORY_MODEL_NAME",
     "keys.intel_history_api_key", "INTEL_HISTORY_API_KEY", "chat"),
    ("intel.background", "models.intel_bg_base_url", "INTEL_BG_BASE_URL",
     "models.intel_bg_model_name", "INTEL_BG_MODEL_NAME",
     "keys.intel_bg_api_key", "INTEL_BG_API_KEY", "chat"),
    ("intel.reflection", "models.intel_reflection_base_url",
     "INTEL_REFLECTION_BASE_URL",
     "models.intel_reflection_model_name", "INTEL_REFLECTION_MODEL_NAME",
     "keys.intel_reflection_api_key", "INTEL_REFLECTION_API_KEY", "chat"),
    ("direct.l1", "models.direct_l1_base_url", "DIRECT_L1_BASE_URL",
     "models.direct_l1_model_name", "DIRECT_L1_MODEL_NAME",
     "keys.direct_l1_api_key", "DIRECT_L1_API_KEY", "chat"),
)

_EMBEDDING_SLOT_SPECS: tuple[tuple[str, str | None, str, str, str, str, str | None], ...] = (
    ("embeddings.primary", "models.embedding_base_url", "EMBEDDING_BASE_URL",
     "models.embedding_model_name", "EMBEDDING_MODEL_NAME",
     "keys.embedding_api_key", "EMBEDDING_API_KEY"),
    ("embeddings.fallback", "models.embedding_fallback_base_url",
     "EMBEDDING_FALLBACK_BASE_URL",
     "models.embedding_fallback_model", "EMBEDDING_FALLBACK_MODEL",
     "keys.embedding_fallback_api_key", "EMBEDDING_FALLBACK_API_KEY"),
)
_EMBEDDING_FALLBACK_SPECS = {
    "fallback_1": ("embeddings.fallback1", "models.embedding_fallback1_base_url", None,
     "models.embedding_fallback1_model", None,
     "keys.embedding_fallback_api_key", "EMBEDDING_FALLBACK_API_KEY"),
    "fallback_2": ("embeddings.fallback2", "models.embedding_fallback2_base_url", None,
     "models.embedding_fallback2_model", None,
     "keys.embedding_fallback_api_key_2", "EMBEDDING_FALLBACK_API_KEY_2"),
}
_EMBEDDING_SLOT_SPECS += tuple(_EMBEDDING_FALLBACK_SPECS.values())

_CHAT_CONNECTIONS_KEY = "models.text_connections"
_CHAT_ROUTES_KEY = "models.text_task_routes"

#: Compatibility mapping kept for callers/tests that read the old slot lists.
_CHAT_ENDPOINT_KEYS: tuple[tuple[str, str | None], ...] = tuple(
    (spec[1], spec[2]) for spec in _CHAT_SLOT_SPECS if spec[7] == "chat")
_EMBEDDING_ENDPOINT_KEYS: tuple[tuple[str, str | None], ...] = tuple(
    (spec[1], spec[2]) for spec in _EMBEDDING_SLOT_SPECS)

_MISSING = object()

#: Compatible read: text-connection records saved before the ``purpose``
#: field existed live in the text registry and are chat connections by the
#: registry's own contract (not by URL heuristics).
_CHAT_CONNECTION_DEFAULT_PURPOSE = "chat"


def endpoint_key(base_url: str) -> str:
    """Canonical endpoint identity: scheme + host + port + path (no query)."""
    raw = str(base_url or "").strip().rstrip("/")
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except Exception:  # pragma: no cover - malformed URL
        return raw.lower()
    host = (parts.hostname or "").lower()
    if not host:
        return raw.lower()
    scheme = (parts.scheme or "").lower()
    try:
        port = parts.port
    except ValueError:
        port = None
    default_port = (scheme == "http" and port == 80) or (
        scheme == "https" and port == 443)
    port_part = "" if (port is None or default_port) else f":{port}"
    path = (parts.path or "").rstrip("/").lower()
    return f"{scheme}://{host}{port_part}{path}"


def safe_endpoint_url(base_url: str) -> str:
    """Normalized credential-free endpoint URL for snapshots/UI.

    Scheme/host/port + substantial path are kept (different paths on one host
    stay distinct); userinfo, query, fragment and any embedded authorization
    are dropped.
    """
    raw = str(base_url or "").strip().rstrip("/")
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except Exception:  # pragma: no cover - malformed URL
        return ""
    host = (parts.hostname or "").lower()
    if not host:
        return ""
    scheme = (parts.scheme or "").lower()
    try:
        port = parts.port
    except ValueError:
        port = None
    default_port = (scheme == "http" and port == 80) or (
        scheme == "https" and port == 443)
    port_part = "" if (port is None or default_port) else f":{port}"
    path = (parts.path or "").rstrip("/").lower()
    return f"{scheme}://{host}{port_part}{path}"


def _hot_lookup(hot_get, key: str):
    fn = hot_get or hot.get
    try:
        return fn(key, _MISSING)
    except TypeError:
        # Narrow legacy test doubles may accept only one argument; still
        # distinguish absent key from explicitly empty value where possible.
        try:
            return fn(key)
        except Exception:
            return _MISSING
    except Exception:
        return _MISSING


def _setting_value(attr: str | None, settings_obj=None) -> str:
    if not attr:
        return ""
    try:
        st = settings if settings_obj is None else settings_obj
        return str(getattr(st, attr, "") or "").strip()
    except Exception:
        return ""


def effective_value(key: str, attr: str | None = None, *,
                    hot_get=None, settings_obj=None) -> tuple[str, str, str]:
    """Resolve the effective value of one configuration slot.

    Returns ``(value, source, shadowed_settings_value)``. A configured hot
    (PG) value always wins, including an explicit empty string that disables
    the slot; only absence of the hot key falls back to the process/settings
    layer. The inactive settings value is returned separately so it can be
    reported in diagnostics rather than silently participating in capability
    decisions.
    """
    env_value = _setting_value(attr, settings_obj)
    raw = _hot_lookup(hot_get, key)
    if raw is not _MISSING:
        if raw is None:
            return "", "config_empty", env_value
        value = str(raw).strip()
        if value:
            return value, "config", env_value
        return "", "config_empty", env_value
    if env_value:
        return env_value, "env", ""
    return "", "unset", ""


def _hot_value(key: str, *, hot_get=None) -> str:
    value, _source, _shadow = effective_value(
        key, None, hot_get=hot_get, settings_obj=None)
    return value


@dataclass(frozen=True)
class EmbeddingFallbackTarget:
    base_url: str
    model: str
    inherited: bool
    quota_group_key: str


def embedding_fallback_targets(*, hot_get=None, overrides=None,
                               legacy_base=None, legacy_model=None,
                               primary_model=None) -> dict[str, EmbeddingFallbackTarget]:
    """Resolve each field independently, before binding a slot's own key.

    Missing overrides retain the saved value. An explicit blank removes
    that field's override, including in a not-yet-committed form or batch.
    Constructor defaults are supplied by legacy LLMClient callers.
    """
    get = hot_get or hot.get

    def read(key, default=""):
        value = overrides[key] if overrides and key in overrides else get(key, default)
        return str(value or "").strip()

    base = read("models.embedding_fallback_base_url",
                settings.EMBEDDING_FALLBACK_BASE_URL if legacy_base is None else legacy_base)
    model = read("models.embedding_fallback_model",
                 settings.EMBEDDING_FALLBACK_MODEL if legacy_model is None else legacy_model)
    if not model:
        model = (read("models.embedding_model_name", settings.EMBEDDING_MODEL_NAME)
                 if primary_model is None else primary_model)
    targets = {}
    for alias, spec in _EMBEDDING_FALLBACK_SPECS.items():
        own_base, own_model = read(spec[1]), read(spec[3])
        base, model = own_base or base, own_model or model
        targets[alias] = EmbeddingFallbackTarget(
            base, model, inherited=not (own_base or own_model),
            quota_group_key=spec[1].removesuffix("base_url") + "quota_group")
    return targets


def normalize_connection_purpose(raw) -> tuple[str, str]:
    """(purpose, purpose_source) with compatible read for old records.

    Old ``models.text_connections`` entries have no purpose field; they were
    created by the text-connection editor, whose registry itself defines a
    chat/text purpose. That registry membership is the saved configuration
    evidence (never a URL heuristic). Explicit stored purposes win.
    """
    text = str(raw or "").strip().lower()
    if not text:
        return _CHAT_CONNECTION_DEFAULT_PURPOSE, "legacy_registry"
    return text, "stored"


def connection_records(*, hot_get=None) -> list[dict]:
    """Tolerant read of reusable connection metadata (never raises)."""
    raw = _hot_value(_CHAT_CONNECTIONS_KEY, hot_get=hot_get)
    if not raw:
        return []
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return []
    if isinstance(data, dict):
        data = data.get("connections")
    if not isinstance(data, list):
        return []
    out: list[dict] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        url = str(item.get("base_url") or "").strip()
        cid = str(item.get("id") or "").strip()
        if not url:
            continue
        purpose, purpose_source = normalize_connection_purpose(
            item.get("purpose"))
        out.append({
            "id": cid,
            "name": str(item.get("name") or "").strip(),
            "base_url": url,
            "model": str(item.get("model") or "").strip(),
            "purpose": purpose,
            "purpose_source": purpose_source,
        })
    return out


def _connection_base_urls(*, hot_get=None) -> list[str]:
    return [record["base_url"] for record in connection_records(hot_get=hot_get)
            if record.get("purpose") == "chat"]


def _credential_fingerprint(value: str) -> str:
    raw = str(value or "")
    if not raw:
        return ""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _slot_state(spec, *, hot_get=None, settings_obj=None) -> dict:
    if len(spec) == 8:
        slot, base_key, base_attr, model_key, model_attr, key_key, key_attr, kind = spec
        api = "chat_completions"
    else:
        slot, base_key, base_attr, model_key, model_attr, key_key, key_attr = spec
        kind = "embedding"
        api = "embeddings"
    base, base_source, base_shadow = effective_value(
        base_key, base_attr, hot_get=hot_get, settings_obj=settings_obj)
    model, model_source, model_shadow = effective_value(
        model_key, model_attr, hot_get=hot_get, settings_obj=settings_obj)
    credential, credential_source, credential_shadow = effective_value(
        key_key, key_attr, hot_get=hot_get, settings_obj=settings_obj)
    return {
        "slot": slot,
        "role": ("embeddings" if kind == "embedding"
                 else ("answers" if slot.startswith("answers.")
                       else ("service" if slot.startswith("service.")
                             else slot.split(".", 1)[0]))),
        "key": base_key,
        "base_url": base,
        "base_source": base_source,
        "base_shadow": base_shadow,
        "model": model,
        "model_key": model_key,
        "model_source": model_source,
        "model_shadow": model_shadow,
        "credential": credential,
        "credential_key": key_key,
        "credential_source": credential_source,
        "credential_shadow": credential_shadow,
        "kind": kind,
        "purpose": ("embeddings" if kind == "embedding" else "chat"),
        "api": api,
        "enabled": bool(base and model and credential),
    }


def _legacy_reserve_evidence(state: dict) -> str:
    """Provenance proof for the old-editor chat reserve pair.

    An explicitly saved reserve lives in the runtime configuration (PG):
    base AND model are saved values (not only a legacy env/default slot) and a
    credential is available. A reserve inherited solely from the legacy env
    layer is not explicit chat-purpose proof. No host/brand/model heuristic is
    used here; the model comparison against active embedding models happens
    in ``chat_capability_denial`` when the address is genuinely shared.
    """
    proof = (state.get("base_source") == "config"
             and state.get("model_source") == "config"
             and bool(str(state.get("base_url") or "").strip())
             and bool(str(state.get("model") or "").strip())
             and bool(str(state.get("credential") or "").strip()))
    return "explicit_saved_reserve" if proof else "inherited_legacy"


def legacy_reserve_purpose_evidence(*, hot_get=None, settings_obj=None) -> str:
    """Evidence label for the answers.reserve legacy-reserve slot."""
    spec = next(s for s in _CHAT_SLOT_SPECS if s[0] == "answers.reserve")
    return _legacy_reserve_evidence(
        _slot_state(spec, hot_get=hot_get, settings_obj=settings_obj))


def _resolution_context(*, hot_get=None, settings_obj=None,
                        extra_chat_urls: tuple[str, ...] = ()) -> dict:
    chat_slots: list[dict] = []
    emb_slots: list[dict] = []
    chat_explicit: set[str] = set()
    embedding: set[str] = set()
    embedding_models: dict[str, set[str]] = {}
    legacy_fallback: set[str] = set()
    legacy_fallback_explicit: dict[str, set[str]] = {}
    legacy_models: dict[str, set[str]] = {}
    inactive: list[dict] = []

    def _record_shadow(state: dict) -> None:
        shadow = str(state.get("base_shadow") or "").strip()
        if shadow and state.get("base_source") in ("config", "config_empty"):
            inactive.append({
                "slot": state["slot"],
                "key": state["key"],
                "source": "env",
                "endpoint": safe_endpoint_url(shadow),
                "model": state.get("model_shadow") or "",
                "reason": ("overridden_by_config"
                           if state.get("base_source") == "config"
                           else "disabled_by_config"),
            })

    for spec in _CHAT_SLOT_SPECS:
        state = _slot_state(spec, hot_get=hot_get, settings_obj=settings_obj)
        if spec[7] == "legacy_reserve":
            state["purpose_evidence"] = _legacy_reserve_evidence(state)
        else:
            state["purpose_evidence"] = "explicit_chat_slot"
        ep = endpoint_key(state["base_url"])
        state["endpoint"] = ep
        if ep:
            if spec[7] == "legacy_reserve":
                legacy_fallback.add(ep)
                legacy_models.setdefault(ep, set())
                if state["model"]:
                    legacy_models[ep].add(state["model"])
                if state["purpose_evidence"] == "explicit_saved_reserve":
                    legacy_fallback_explicit.setdefault(ep, set())
                    if state["model"]:
                        legacy_fallback_explicit[ep].add(state["model"])
            else:
                chat_explicit.add(ep)
        _record_shadow(state)
        chat_slots.append(state)

    # Active embedding slots mirror the runtime inheritance of embedding
    # profiles (fallback1 inherits legacy fallback; fallback2 inherits
    # fallback1). Only effective values participate; stale env defaults that
    # were overridden/disabled by PG do not mark their address as embedding.
    emb_states = {
        spec[0]: _slot_state(spec, hot_get=hot_get, settings_obj=settings_obj)
        for spec in _EMBEDDING_SLOT_SPECS
    }
    primary_state = emb_states["embeddings.primary"]
    legacy_state = emb_states["embeddings.fallback"]
    fb1_state = emb_states["embeddings.fallback1"]
    fb2_state = emb_states["embeddings.fallback2"]

    primary_model = str(primary_state.get("model") or "").strip()
    legacy_own = str(legacy_state.get("model") or "").strip()
    legacy_model = legacy_own or primary_model
    fb1_own = str(fb1_state.get("model") or "").strip()
    fb1_model = fb1_own or legacy_model
    fb2_own = str(fb2_state.get("model") or "").strip()
    fb2_model = fb2_own or fb1_model

    def _model_origin(own_model, own_state, chain):
        if own_model:
            return own_state.get("model_source", "unset"), ""
        for model, slot in chain:
            if model:
                return "inherited", slot
        return "unset", ""

    primary_model_origin = _model_origin(
        primary_model, primary_state, ())
    legacy_model_origin = _model_origin(
        legacy_own, legacy_state,
        ((primary_model, "embeddings.primary"),))
    fb1_chain = []
    if legacy_own:
        fb1_chain.append((legacy_model, "embeddings.fallback"))
    fb1_chain.append((primary_model, "embeddings.primary"))
    fb1_model_origin = _model_origin(fb1_own, fb1_state, tuple(fb1_chain))
    fb2_chain = []
    if fb1_own:
        fb2_chain.append((fb1_model, "embeddings.fallback1"))
    if legacy_own:
        fb2_chain.append((legacy_model, "embeddings.fallback"))
    fb2_chain.append((primary_model, "embeddings.primary"))
    fb2_model_origin = _model_origin(fb2_own, fb2_state, tuple(fb2_chain))

    effective_emb = [
        ("embeddings.primary", primary_state.get("base_url") or "",
         primary_model, "", False, *primary_model_origin),
        ("embeddings.fallback", legacy_state.get("base_url") or "",
         legacy_model, "", False, *legacy_model_origin),
        ("embeddings.fallback1",
         fb1_state.get("base_url") or legacy_state.get("base_url") or "",
         fb1_model,
         ("" if (fb1_state.get("base_url") or "").strip()
          else ("embeddings.fallback"
                if (legacy_state.get("base_url") or "").strip()
                else "embeddings.primary")),
         not bool((fb1_state.get("base_url") or "").strip()),
         *fb1_model_origin),
        ("embeddings.fallback2",
         fb2_state.get("base_url") or fb1_state.get("base_url")
         or legacy_state.get("base_url") or "", fb2_model,
         ("" if (fb2_state.get("base_url") or "").strip()
          else ("embeddings.fallback1"
                if (fb1_state.get("base_url") or "").strip()
                   or (legacy_state.get("base_url") or "").strip()
                else "embeddings.primary")),
         not bool((fb2_state.get("base_url") or "").strip()),
         *fb2_model_origin),
    ]
    effective_by_slot: dict[str, tuple] = {}
    for slot, base, model, parent, inherited, model_src, model_parent in effective_emb:
        ep = endpoint_key(base)
        if ep:
            embedding.add(ep)
            effective_by_slot[slot] = (
                base, model, parent, inherited, model_src, model_parent)
            if model:
                embedding_models.setdefault(ep, set()).add(model)
    for slot, state in emb_states.items():
        state["endpoint"] = endpoint_key(state.get("base_url") or "")
        if slot in effective_by_slot:
            (base, model, parent, inherited,
             model_src, model_parent) = effective_by_slot[slot]
            state["effective_base_url"] = base
            state["effective_endpoint"] = endpoint_key(base)
            state["effective_model"] = model
            state["effective_model_source"] = model_src
            state["model_inherited_from"] = model_parent
            state["effective_inherited"] = bool(inherited)
            state["inherited_from"] = parent
            state["enabled"] = bool(base and model and
                                    state.get("credential"))
        else:
            state["effective_base_url"] = ""
            state["effective_endpoint"] = ""
            state["effective_model"] = ""
            state["effective_model_source"] = "unset"
            state["model_inherited_from"] = ""
            state["effective_inherited"] = False
            state["inherited_from"] = ""
        state["purpose_evidence"] = ("embedding_inherited_slot"
                                     if state.get("effective_inherited")
                                     else "embedding_slot")
        _record_shadow(state)
        emb_slots.append(state)

    # Reusable text connections: each record is a separate connection with its
    # own purpose (compatible read for pre-purpose records). Only chat-purpose
    # connections establish chat capability.
    for record in connection_records(hot_get=hot_get):
        purpose = record.get("purpose") or _CHAT_CONNECTION_DEFAULT_PURPOSE
        ep = endpoint_key(record["base_url"])
        if ep and purpose == "chat":
            chat_explicit.add(ep)
        _ = ep

    for url in extra_chat_urls or ():
        ep = endpoint_key(url)
        if ep:
            chat_explicit.add(ep)

    # Revision covers every input that can change a candidate route/probe
    # result (effective endpoints/models/sources, connection registry, task
    # assignments and credential identity) without ever exposing secret data.
    revision_payload = {
        "chat": [
            [s["slot"], s["endpoint"], s["model"], s["base_source"],
             s["model_source"], s["purpose_evidence"],
             _credential_fingerprint(s.get("credential", ""))]
            for s in chat_slots
        ],
        "embedding": [
            [s["slot"], s.get("effective_endpoint", ""),
             s.get("effective_model", ""), s.get("base_source", ""),
             s.get("model_source", ""),
             _credential_fingerprint(s.get("credential", ""))]
            for s in emb_slots
        ],
        "connections": [
            [r["id"], r["base_url"], r["model"], r["purpose"],
             _credential_fingerprint(_hot_value(
                 f"keys.text_connection_{r['id']}_api_key",
                 hot_get=hot_get))]
            for r in connection_records(hot_get=hot_get)
        ],
        "extra_chat_urls": sorted(endpoint_key(u) for u in (extra_chat_urls or ()))
        ,
        "routes": _hot_value(_CHAT_ROUTES_KEY, hot_get=hot_get),
    }
    revision = hashlib.sha256(
        json.dumps(revision_payload, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8")).hexdigest()[:12]
    return {
        "chat_slots": chat_slots,
        "embedding_slots": emb_slots,
        "connections": connection_records(hot_get=hot_get),
        "chat_explicit": chat_explicit,
        "embedding": embedding,
        "embedding_models": embedding_models,
        "legacy_fallback": legacy_fallback,
        "legacy_fallback_explicit": legacy_fallback_explicit,
        "legacy_fallback_models": legacy_models,
        "inactive": inactive,
        "revision": revision,
    }


def config_revision(*, hot_get=None, settings_obj=None,
                    extra_chat_urls: tuple[str, ...] = ()) -> str:
    """Safe configuration revision for probe caches and snapshots."""
    return _resolution_context(
        hot_get=hot_get, settings_obj=settings_obj,
        extra_chat_urls=extra_chat_urls)["revision"]


def configured_endpoint_capabilities(*, hot_get=None,
                                     settings_obj=None,
                                     extra_chat_urls: tuple[str, ...] = ()
                                     ) -> dict[str, set[str]]:
    """Purpose sets derived from effective endpoint slots.

    Compatibility view of the richer resolution context. Only effective
    values are included; stale overridden settings/env values are reported by
    ``collect_effective_slots`` as inactive rather than marking an endpoint.
    """
    ctx = _resolution_context(
        hot_get=hot_get, settings_obj=settings_obj,
        extra_chat_urls=extra_chat_urls)
    return {"chat_explicit": set(ctx["chat_explicit"]),
            "embedding": set(ctx["embedding"]),
            "legacy_fallback": set(ctx["legacy_fallback"])}


def chat_capability_denial(base_url: str, *, hot_get=None,
                           settings_obj=None,
                           extra_chat_urls: tuple[str, ...] = (),
                           model: str = "", purpose: str = "chat",
                           slot: str = "", role: str = "", task_id: str = "",
                           inheritance: str = "", connection_id: str = "",
                           purpose_evidence: str | None = None) -> str | None:
    """Why an endpoint must not be used for chat (None = allowed).

    A genuinely embedding-purpose endpoint requires explicit chat-purpose
    evidence: an effective primary/role/task/connection chat slot, or an
    explicitly saved old-editor chat reserve whose configured chat model is
    distinct from the embedding model(s) active on that shared address. A
    legacy reserve inherited only from the environment settings layer is not
    sufficient evidence. Candidate purpose/role/task/inheritance/model travel
    with the check, so the URL alone never grants chat use.
    """
    purpose_text = str(purpose or "chat").strip().lower()
    if purpose_text != "chat":
        # A candidate explicitly carrying a non-chat purpose is not a chat
        # route even when its URL is not otherwise registered for embeddings.
        return ("embedding_only_endpoint" if purpose_text == "embeddings"
                else "purpose_not_chat")
    ep = endpoint_key(base_url)
    if not ep:
        return None
    ctx = _resolution_context(
        hot_get=hot_get, settings_obj=settings_obj,
        extra_chat_urls=extra_chat_urls)
    if ep not in ctx["embedding"]:
        return None
    if ep in ctx["chat_explicit"]:
        return None
    if ep in ctx["legacy_fallback_explicit"]:
        embedding_models = ctx["embedding_models"].get(ep, set())
        proof_models = ctx["legacy_fallback_explicit"].get(ep, set())
        candidate = str(model or "").strip()
        if candidate:
            if candidate in embedding_models:
                return "embedding_only_endpoint"
            return None
        if proof_models - embedding_models:
            return None
    return "embedding_only_endpoint"


def collect_effective_slots(*, hot_get=None, settings_obj=None,
                            extra_chat_urls: tuple[str, ...] = ()
                            ) -> dict:
    """Credential-free snapshot of effective endpoint slots and purposes.

    Every entry reports source, enabled state, purpose, API kind, normalized
    endpoint URL (substantial path kept), model, safe connection id, purpose
    evidence and the configuration revision. No token, authorization header
    or secret URL component is included.
    """
    ctx = _resolution_context(
        hot_get=hot_get, settings_obj=settings_obj,
        extra_chat_urls=extra_chat_urls)
    revision = ctx["revision"]

    def _slot_view(state: dict) -> dict:
        base = state.get("effective_base_url", state.get("base_url", ""))             if state.get("kind") == "embedding" else state.get("base_url", "")
        model = state.get("effective_model", state.get("model", ""))             if state.get("kind") == "embedding" else state.get("model", "")
        cred = state.get("credential")
        cred_configured = (bool(str(cred or "").strip())
                           if isinstance(cred, str)
                           else bool(state.get("credential_configured")))
        source = state.get("base_source", "unset")
        if state.get("effective_inherited"):
            source = "inherited"
        return {
            "slot": state["slot"],
            "role": state.get("role", ""),
            "purpose": state.get("purpose", "chat"),
            "api": state.get("api", "chat_completions"),
            "enabled": bool(state.get("enabled")),
            "source": source,
            "endpoint": safe_endpoint_url(base),
            "model": model,
            "model_source": state.get(
                "effective_model_source", state.get("model_source", "unset")),
            "model_inherited_from": state.get("model_inherited_from", ""),
            "connection_id": state.get("connection_id", ""),
            "credential_configured": cred_configured,
            "purpose_evidence": state.get("purpose_evidence", ""),
            "inherited_from": state.get("inherited_from", ""),
            "revision": revision,
        }

    slots = [_slot_view(s) for s in ctx["chat_slots"]]
    slots.extend(_slot_view(s) for s in ctx["embedding_slots"])
    for record in ctx["connections"]:
        credential = _hot_value(
            f"keys.text_connection_{record['id']}_api_key",
            hot_get=hot_get)
        slots.append({
            "slot": f"connection:{record['id']}",
            "role": "connection",
            "purpose": record.get("purpose") or _CHAT_CONNECTION_DEFAULT_PURPOSE,
            "api": "chat_completions",
            "enabled": bool(record.get("base_url") and record.get("model")
                            and credential),
            "source": "connection",
            "endpoint": safe_endpoint_url(record.get("base_url", "")),
            "model": record.get("model", ""),
            "model_source": "connection",
            "model_inherited_from": "",
            "connection_id": record.get("id", ""),
            "credential_configured": bool(credential),
            "purpose_evidence": ("connection_" + str(
                record.get("purpose_source") or "legacy_registry")),
            "revision": revision,
        })
    endpoints = {}
    for ep in sorted(set(ctx["chat_explicit"]) | set(ctx["embedding"])
                     | set(ctx["legacy_fallback"])):
        endpoints[ep] = {
            "embedding": ep in ctx["embedding"],
            "embedding_models": sorted(ctx["embedding_models"].get(ep, set())),
            "chat_explicit": ep in ctx["chat_explicit"],
            "legacy_fallback": ep in ctx["legacy_fallback"],
            "legacy_fallback_explicit": ep in ctx["legacy_fallback_explicit"],
            "legacy_fallback_models": sorted(
                ctx["legacy_fallback_models"].get(ep, set())),
        }
    return {
        "revision": revision,
        "slots": slots,
        "inactive": ctx["inactive"],
        "endpoints": endpoints,
    }


# ── Provider error taxonomy ─────────────────────────────────────────────────

CATEGORY_INSUFFICIENT_BALANCE = "insufficient_balance"
CATEGORY_INSUFFICIENT_QUOTA = "insufficient_user_quota"
CATEGORY_QUOTA = "quota_exhausted"
CATEGORY_AUTH = "auth"
CATEGORY_RATE_LIMIT = "rate_limit"
CATEGORY_SERVER_ERROR = "server_error"
CATEGORY_TIMEOUT = "timeout"
CATEGORY_TRANSPORT = "transient_transport"
CATEGORY_UNSUPPORTED = "unsupported_capability"
CATEGORY_INCOMPATIBLE = "incompatible_request"
CATEGORY_CONFIG_DEFECT = "config_defect"
CATEGORY_BAD_REQUEST = "bad_request"
CATEGORY_BAD_RESPONSE = "bad_response"
CATEGORY_CONTEXT_OVERFLOW = "context_overflow"
CATEGORY_CIRCUIT_OPEN = "circuit_open"
CATEGORY_PRIORITY_DEFERRED = "priority_deferred"
CATEGORY_CANCELLED = "cancelled"
CATEGORY_UNKNOWN = "unknown"
# P0 25.12.2026 — granular provider diagnostics. Existing categories keep their
# runtime meaning; these give the admin form a precise, honest user message.
CATEGORY_MODEL_NOT_FOUND = "model_not_found"
CATEGORY_MODEL_ACCESS = "model_access"
CATEGORY_BAD_URL = "bad_url"
CATEGORY_DNS = "dns_error"
CATEGORY_TLS = "tls_error"
CATEGORY_CONNECTION = "connection_error"
CATEGORY_BUDGET_LIMIT = "budget_limit"

#: Structured provider error codes (protocol contract, not provider hosts or
#: model names). Unknown providers with the same code are classified equally.
_BALANCE_ERROR_CODES = frozenset({
    "insufficient_balance", "insufficient_funds", "insufficient_money",
    "insufficient_credit", "credit_balance_too_low", "billing_hard_limit_reached",
})
_BUDGET_ERROR_CODES = frozenset({
    "budget_exhausted", "budget_limit_exceeded", "budget_exceeded",
    "budget_limit_reached", "spending_limit_exceeded",
    "spending_limit_reached", "monthly_spend_limit_exceeded",
    "billing_budget_exceeded",
})
_MODEL_NOT_FOUND_CODES = frozenset({
    "model_not_found", "model_does_not_exist", "model_not_exists",
    "unknown_model", "invalid_model", "no_such_model",
})
_MODEL_ACCESS_CODES = frozenset({
    "model_access_denied", "model_not_accessible", "model_not_allowed",
    "model_permission_denied", "no_model_access",
})
_AUTH_ERROR_CODES = frozenset({
    "invalid_api_key", "incorrect_api_key", "invalid_key", "api_key_invalid",
    "authentication_error", "unauthorized", "invalid_token", "token_expired",
    "no_api_key", "missing_api_key",
})
_QUOTA_ERROR_CODES = frozenset({
    "insufficient_quota", "insufficient_user_quota", "quota_exceeded",
    "quota_exhausted", "insufficient_quota_error", "monthly_quota_exceeded",
    "usage_quota_exhausted",
})
_RATE_LIMIT_ERROR_CODES = frozenset({
    "rate_limit_exceeded", "rate_limit_error", "too_many_requests",
    "requests_per_minute_exceeded", "tokens_per_minute_exceeded",
    "throttling_exception",
})
_CONTEXT_OVERFLOW_ERROR_CODES = frozenset({
    "context_length_exceeded", "context_overflow", "max_context_length_exceeded",
    "prompt_too_long", "context_window_exceeded", "too_many_tokens",
})
_QUOTA_ERROR_CODE_HINTS = ("quota", "insufficient_user_quota",
                           "quota_exceeded")
_ACCOUNT_WIDE_RATE_HINTS = ("daily", "per day", "monthly", "spend", "billing",
                            "budget", "balance", "quota", "account")
_JSON_ERROR_BODY_MAX = 2000

#: Final user-facing explanation per category (source: P0 §8 table). Only
#: reliable numeric values are interpolated; never invented.
_CATEGORY_USER_MESSAGES = {
    CATEGORY_AUTH: "Провайдер отклонил API-ключ. Проверьте правильность ключа.",
    CATEGORY_INSUFFICIENT_BALANCE:
        "На балансе провайдера недостаточно средств. Пополните баланс.",
    CATEGORY_RATE_LIMIT: "Превышен лимит запросов.",
    CATEGORY_INSUFFICIENT_QUOTA:
        "Исчерпана доступная квота использования модели.",
    CATEGORY_QUOTA: "Исчерпана доступная квота использования модели.",
    CATEGORY_BUDGET_LIMIT: "Достигнут установленный лимит расходов.",
    CATEGORY_MODEL_ACCESS: "У этого ключа нет доступа к выбранной модели.",
    CATEGORY_MODEL_NOT_FOUND:
        "Модель с указанным идентификатором не найдена.",
    CATEGORY_CONFIG_DEFECT:
        "Ошибка конфигурации подключения. Проверьте адрес, модель и ключ.",
    CATEGORY_BAD_URL: "Проверьте адрес сервера и путь API.",
    CATEGORY_DNS: "Не удалось определить адрес сервера провайдера.",
    CATEGORY_TIMEOUT: "Сервер провайдера не ответил вовремя.",
    CATEGORY_TLS: "Не удалось установить защищенное соединение с сервером.",
    CATEGORY_SERVER_ERROR:
        "На стороне провайдера произошла ошибка. Повторите попытку позже.",
    CATEGORY_UNSUPPORTED: "Выбранная модель не поддерживает эту операцию.",
    CATEGORY_BAD_REQUEST:
        "Провайдер отклонил запрос. Проверьте параметры подключения.",
    CATEGORY_INCOMPATIBLE:
        "Провайдер не принял формат запроса. Проверьте настройки.",
    CATEGORY_BAD_RESPONSE:
        "Провайдер вернул неожиданный ответ. Повторите проверку позже.",
    CATEGORY_CONTEXT_OVERFLOW: "Запрос превышает доступный контекст модели.",
    CATEGORY_CONNECTION: "Не удалось подключиться к серверу провайдера.",
    CATEGORY_TRANSPORT:
        "Временная ошибка соединения с провайдером. Повторите попытку позже.",
    CATEGORY_CIRCUIT_OPEN:
        "Подключение временно приостановлено после предыдущих ошибок.",
    CATEGORY_PRIORITY_DEFERRED:
        "Обслуживание запроса отложено из-за приоритета интерактивных задач.",
    CATEGORY_CANCELLED: "Проверка подключения отменена.",
    CATEGORY_UNKNOWN: "Не удалось достоверно определить причину ошибки.",
}

#: UI state bucket of each category (P0 §7): green/yellow/red/neutral.
_CATEGORY_UI_STATE = {
    CATEGORY_RATE_LIMIT: "warn",
    CATEGORY_SERVER_ERROR: "warn",
    CATEGORY_TIMEOUT: "warn",
    CATEGORY_TRANSPORT: "warn",
    CATEGORY_BAD_RESPONSE: "warn",
    CATEGORY_CIRCUIT_OPEN: "warn",
    CATEGORY_PRIORITY_DEFERRED: "warn",
    CATEGORY_UNSUPPORTED: "warn",
    CATEGORY_AUTH: "error",
    CATEGORY_INSUFFICIENT_BALANCE: "error",
    CATEGORY_INSUFFICIENT_QUOTA: "warn",
    CATEGORY_QUOTA: "warn",
    CATEGORY_BUDGET_LIMIT: "warn",
    CATEGORY_MODEL_NOT_FOUND: "error",
    CATEGORY_MODEL_ACCESS: "error",
    CATEGORY_CONFIG_DEFECT: "error",
    CATEGORY_BAD_URL: "error",
    CATEGORY_DNS: "error",
    CATEGORY_TLS: "error",
    CATEGORY_CONNECTION: "error",
    CATEGORY_BAD_REQUEST: "error",
    CATEGORY_INCOMPATIBLE: "error",
    CATEGORY_CONTEXT_OVERFLOW: "error",
    CATEGORY_CANCELLED: "neutral",
    CATEGORY_UNKNOWN: "neutral",
}


@dataclass(frozen=True)
class ProviderErrorInfo:
    category: str
    error_code: str = ""
    scope: str = "route"           # request | route | credential/account
    account_wide: bool = False
    retryable: bool = False
    http_status: int | None = None
    request_id: str = ""
    retry_after_seconds: float | None = None
    user_message: str = ""
    ui_state: str = "error"


def _safe_request_id(value, secrets=()) -> str:
    text = str(value or "").strip()
    if not text or len(text) > 120:
        return ""
    if not re.fullmatch(r"[A-Za-z0-9._:\-]+", text):
        return ""
    # Provider-origin id must never carry echoed credentials or generic
    # secret-like tokens.
    if _secret_mask.contains_secret_material(text, *secrets):
        return ""
    return text


def _safe_provider_code(value, secrets=()) -> str:
    """Bounded safe identifier from a provider code/type field.

    Provider bodies are untrusted data: a gateway can echo the submitted key
    into ``error.code``. Redact first, then cut any redacted suffix and keep
    only identifier characters. Standard protocol codes remain unchanged.
    """
    text = str(value or "").strip().lower()
    if not text:
        return ""
    text = _secret_mask.redact_secret_text(text, *secrets)
    if "***" in text:
        text = text.split("***", 1)[0]
    text = text.strip(" _-.:/")
    text = re.sub(r"[^a-z0-9_.:\-]", "", text)
    return text[:80]


def extract_request_id(headers, body: str | None = None, secrets=()) -> str:
    """Best-effort safe provider request id from headers or JSON body."""
    if headers is not None:
        for name in ("x-request-id", "request-id", "x-amzn-requestid",
                     "x-dashscope-request-id", "x-trace-id",
                     "openai-request-id", "x-openai-request-id", "cf-ray"):
            try:
                raw = headers.get(name)
            except Exception:
                raw = None
            rid = _safe_request_id(raw, secrets)
            if rid:
                return rid
    if body:
        try:
            data = json.loads(str(body)[:_JSON_ERROR_BODY_MAX * 4])
        except (TypeError, ValueError):
            data = None
        if isinstance(data, dict):
            rid = _safe_request_id(data.get("request_id")
                                   or data.get("requestId"), secrets)
            if rid:
                return rid
            err = data.get("error")
            if isinstance(err, dict):
                rid = _safe_request_id(err.get("request_id")
                                       or err.get("requestId"), secrets)
                if rid:
                    return rid
    return ""


def _error_fields(body: str, secrets=()) -> dict:
    """Structured provider error parts (code/type/message/request_id).

    Every field is sanitized before it leaves this boundary: provider bodies
    are untrusted and may echo the submitted key into code/type/message or
    request_id.
    """
    out = {"code": "", "type": "", "message": "", "request_id": ""}
    if not body:
        return out
    text = str(body)
    try:
        data = json.loads(text[:_JSON_ERROR_BODY_MAX * 4])
    except (TypeError, ValueError):
        data = None
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            out["code"] = str(err.get("code") or "").strip()
            out["type"] = str(err.get("type") or "").strip()
            out["message"] = str(err.get("message") or "").strip()
            out["request_id"] = _safe_request_id(
                err.get("request_id") or err.get("requestId"), secrets)
        elif isinstance(err, str):
            out["message"] = err.strip()
        if not out["code"]:
            out["code"] = str(data.get("code") or "").strip()
        if not out["type"]:
            out["type"] = str(data.get("type") or "").strip()
        if not out["message"]:
            out["message"] = str(data.get("message") or "").strip()
        if not out["request_id"]:
            out["request_id"] = _safe_request_id(
                data.get("request_id") or data.get("requestId"), secrets)
    if not out["code"]:
        match = re.search(r'["\']code["\']\s*:\s*["\']([^"\']+)["\']', text)
        if match:
            out["code"] = match.group(1).strip()
    # Non-JSON plain-text provider replies still carry a safe diagnostic
    # phrase; keep the bounded lower-cased text as the message.
    if not out["message"] and data is None:
        out["message"] = text.strip()[:400]
    out["code"] = _safe_provider_code(out["code"], secrets)
    out["type"] = _safe_provider_code(out["type"], secrets)
    out["message"] = _secret_mask.redact_secret_text(
        str(out["message"] or "").lower(), *secrets)[:400]
    out["request_id"] = _safe_request_id(out["request_id"], secrets)
    return out


def _parse_error_body(body: str) -> tuple[str, str]:
    """(code, message_lower) from a provider JSON body; never raises."""
    fields = _error_fields(body)
    code = fields["code"] or fields["type"]
    return code, fields["message"]


def _seconds_ru(seconds: int) -> str:
    """Correct Russian plural for a whole number of seconds (1 секунду,
    2 секунды, 5 секунд, 11 секунд, 21 секунду)."""
    n = abs(int(seconds))
    if 11 <= (n % 100) <= 14:
        return "секунд"
    tail = n % 10
    if tail == 1:
        return "секунду"
    if 2 <= tail <= 4:
        return "секунды"
    return "секунд"


def provider_user_message(category: str,
                          *, retry_after_seconds: float | None = None
                          ) -> str:
    """Human explanation for a provider error category (no invented data)."""
    base = _CATEGORY_USER_MESSAGES.get(
        str(category or ""),
        _CATEGORY_USER_MESSAGES[CATEGORY_UNKNOWN])
    if (category == CATEGORY_RATE_LIMIT and retry_after_seconds is not None
            and retry_after_seconds >= 0):
        seconds = max(1, int(round(float(retry_after_seconds))))
        return f"{base} Повторите попытку через {seconds} {_seconds_ru(seconds)}."
    if category == CATEGORY_RATE_LIMIT:
        return f"{base} Повторите попытку позже."
    if category in (CATEGORY_SERVER_ERROR, CATEGORY_BAD_RESPONSE):
        return base
    return base


def provider_ui_state(category: str) -> str:
    return _CATEGORY_UI_STATE.get(str(category or ""), "neutral")


def _looks_model_not_found(code: str, text: str) -> bool:
    if code in _MODEL_NOT_FOUND_CODES:
        return True
    return "model" in text and any(
        h in text for h in (
            "model not found", "unknown model", "invalid model",
            "no such model", "model does not exist", "model_not_found",
            "model_not_exist", "not found, try", "unknown model name"))


def _looks_model_access(code: str, text: str) -> bool:
    if code in _MODEL_ACCESS_CODES:
        return True
    if "model" not in text:
        return False
    return any(h in text for h in (
        "does not have access", "don't have access", "do not have access",
        "no access to model", "not have access to the model",
        "access to model", "model is not available to this key",
        "model not allowed", "not allowed to use model",
        "model access denied", "permission to access model"))


def classify_transport_error(exc: BaseException | None) -> ProviderErrorInfo:
    """Classify a client-side transport failure (DNS/TLS/timeout/connection)."""
    names: list[str] = []
    texts: list[str] = []
    cur = exc
    seen = set()
    while cur is not None and id(cur) not in seen and len(seen) < 6:
        seen.add(id(cur))
        names.append(type(cur).__name__.lower())
        texts.append(str(cur or "").lower())
        cur = cur.__cause__ or cur.__context__
    low_names = " ".join(names)
    text = " ".join(texts)
    if any(n in ("invalidurl", "unsupportedprotocol", "localprotocolerror")
           for n in names):
        category = CATEGORY_BAD_URL
    elif "timeout" in low_names or "timed out" in text or "timeout" in text:
        category = CATEGORY_TIMEOUT
    elif ("ssl" in low_names or "certificateerror" in low_names
          or "ssl" in text or "certificate" in text
          or "tls" in text or "handshake" in text):
        category = CATEGORY_TLS
    elif ("gaierror" in low_names or "getaddrinfo" in text
          or "name or service not known" in text
          or "nodename nor servname" in text
          or "temporary failure in name resolution" in text
          or "failed to resolve" in text or "dns" in text):
        category = CATEGORY_DNS
    elif ("no scheme" in text or "invalid url" in text
          or "unsupported protocol" in text):
        category = CATEGORY_BAD_URL
    else:
        category = CATEGORY_CONNECTION
    return ProviderErrorInfo(
        category, error_code="", scope="route", retryable=False,
        http_status=None, user_message=provider_user_message(category),
        ui_state=provider_ui_state(category))


def classify_provider_error(status: int | None, *, body: str | None = None,
                            headers=None,
                            request_id: str | None = None,
                            model: str | None = None,
                            api_key: str | None = None,
                            secrets=()
                            ) -> ProviderErrorInfo:
    """Classify one provider HTTP error response into a stable category.

    Uses status together with structured code/type/message, bounded body
    hints, the requested model id and rate-limit headers. Ambiguous statuses
    (400/403/404/429) are separated by structured codes or message content
    rather than by the HTTP code alone. ``body`` is only inspected as data and
    is never returned to the UI; safe fields are attached separately.
    """
    all_secrets = tuple(dict.fromkeys(
        s for s in (api_key, *(secrets or ()))
        if isinstance(s, str) and s.strip()))
    try:
        st = int(status) if status is not None else None
    except (TypeError, ValueError):
        st = None
    fields = _error_fields(body or "", all_secrets)
    code = fields["code"] or fields["type"]
    message = fields["message"]
    text = f"{code} {fields['type']} {message}".strip()
    model_hint = str(model or "").strip().lower()
    rid = (_safe_request_id(request_id, all_secrets) or fields["request_id"]
           or extract_request_id(headers, body, all_secrets))
    retry_after = parse_retry_after(headers) if headers is not None else None

    def _info(category: str, *, scope: str = "route",
              account_wide: bool = False, retryable: bool = False,
              ra: float | None = None) -> ProviderErrorInfo:
        if category == CATEGORY_RATE_LIMIT and ra is None:
            ra = retry_after
        return ProviderErrorInfo(
            category, error_code=code, scope=scope,
            account_wide=account_wide, retryable=retryable,
            http_status=st, request_id=rid, retry_after_seconds=ra,
            user_message=provider_user_message(
                category, retry_after_seconds=ra),
            ui_state=provider_ui_state(category))

    def _model_not_found_text() -> bool:
        if _looks_model_not_found(code, text):
            return True
        if (model_hint and model_hint in text
                and any(h in text for h in (
                    "not found", "does not exist", "unknown", "invalid",
                    "no such", "unavailable", "not available"))):
            return True
        return False

    def _context_overflow_text() -> bool:
        if code in _CONTEXT_OVERFLOW_ERROR_CODES:
            return True
        return any(h in text for h in (
            "context length", "context_length", "maximum context",
            "max context", "too many tokens", "prompt is too long",
            "input is too long", "token limit exceeded",
            "context window"))

    # 1) Explicit structured codes are decisive regardless of HTTP status
    #    (e.g. 400 invalid_api_key, 429 insufficient_quota, 400 model_not_found).
    if code in _BUDGET_ERROR_CODES:
        return _info(CATEGORY_BUDGET_LIMIT, scope="account",
                     account_wide=True, retryable=False)
    if code in _AUTH_ERROR_CODES:
        return _info(CATEGORY_AUTH, scope="account", account_wide=True,
                     retryable=False)
    if code in _BALANCE_ERROR_CODES or (
            "balance" in code and "quota" not in code):
        return _info(CATEGORY_INSUFFICIENT_BALANCE, scope="account",
                     account_wide=True, retryable=False)
    if code in _MODEL_NOT_FOUND_CODES:
        return _info(CATEGORY_MODEL_NOT_FOUND, scope="route",
                     retryable=False)
    if code in _MODEL_ACCESS_CODES:
        return _info(CATEGORY_MODEL_ACCESS, scope="route", retryable=False)
    if code in _RATE_LIMIT_ERROR_CODES:
        account_wide = any(h in text for h in _ACCOUNT_WIDE_RATE_HINTS)
        return _info(CATEGORY_RATE_LIMIT,
                     scope=("account" if account_wide else "route"),
                     account_wide=account_wide, retryable=True)
    if (code in _QUOTA_ERROR_CODES
            or ("quota" in code and "rate" not in code)
            or code == "insufficient_user_quota"):
        return _info(CATEGORY_INSUFFICIENT_QUOTA, scope="account",
                     account_wide=True, retryable=False)
    if _context_overflow_text():
        return _info(CATEGORY_CONTEXT_OVERFLOW, scope="request",
                     retryable=False)

    # 2) HTTP status + structured content/hints (never status alone for
    #    ambiguous cases: 400/403/404/429).
    if st == 402:
        if "quota" in code or "quota" in text:
            return _info(CATEGORY_INSUFFICIENT_QUOTA, scope="account",
                         account_wide=True, retryable=False)
        return _info(CATEGORY_INSUFFICIENT_BALANCE, scope="account",
                     account_wide=True, retryable=False)
    if st == 401:
        return _info(CATEGORY_AUTH, scope="account", account_wide=True,
                     retryable=False)
    if st == 403:
        if _looks_model_access(code, text):
            return _info(CATEGORY_MODEL_ACCESS, scope="route",
                         retryable=False)
        if _model_not_found_text():
            return _info(CATEGORY_MODEL_NOT_FOUND, scope="route",
                         retryable=False)
        if any(h in text for h in (
                "forbidden", "permission", "not allowed", "access denied",
                "api key", "api_key", "token", "credential")):
            return _info(CATEGORY_AUTH, scope="account", account_wide=True,
                         retryable=False)
        if not text:
            return _info(CATEGORY_UNKNOWN, scope="route", retryable=False)
        return _info(CATEGORY_AUTH, scope="account", account_wide=True,
                     retryable=False)
    if st == 429:
        if "quota" in text:
            return _info(CATEGORY_INSUFFICIENT_QUOTA, scope="account",
                         account_wide=True, retryable=False)
        if any(h in text for h in _ACCOUNT_WIDE_RATE_HINTS):
            return _info(CATEGORY_RATE_LIMIT, scope="account",
                         account_wide=True, retryable=True)
        return _info(CATEGORY_RATE_LIMIT, scope="route", retryable=True)
    if st is not None and 500 <= st < 600:
        return _info(CATEGORY_SERVER_ERROR, scope="route", retryable=True)
    if st in (408, 425):
        return _info(CATEGORY_TIMEOUT, scope="route", retryable=True)
    if st == 404:
        if _model_not_found_text():
            return _info(CATEGORY_MODEL_NOT_FOUND, scope="route",
                         retryable=False)
        if _looks_model_access(code, text):
            return _info(CATEGORY_MODEL_ACCESS, scope="route",
                         retryable=False)
        return _info(CATEGORY_BAD_URL, scope="request", retryable=False)
    if st in (400, 409, 415, 422):
        if _model_not_found_text():
            return _info(CATEGORY_MODEL_NOT_FOUND, scope="route",
                         retryable=False)
        if _looks_model_access(code, text):
            return _info(CATEGORY_MODEL_ACCESS, scope="route",
                         retryable=False)
        if any(h in text for h in (
                "unsupported", "not supported", "unknown parameter",
                "unrecognized", "does not support", "not allowed",
                "extra fields", "additional properties")):
            return _info(CATEGORY_UNSUPPORTED, scope="request",
                         retryable=False)
        return _info(CATEGORY_BAD_REQUEST, scope="request", retryable=False)
    if st == 405:
        return _info(CATEGORY_BAD_URL, scope="request", retryable=False)
    return _info(CATEGORY_UNKNOWN, scope="route", retryable=False)


def _parse_duration_seconds(raw) -> float | None:
    """Parse provider reset hints like '30s', '1m30s', '500ms'."""
    text = str(raw or "").strip().lower()
    if not text:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        pass
    parts = re.findall(r"(\d+(?:\.\d+)?)(ms|s|m|h)", text)
    if not parts or "".join(f"{num}{unit}" for num, unit in parts) != text:
        return None
    total = 0.0
    for num, unit in parts:
        value = float(num)
        total += value * {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}[unit]
    return total


def parse_retry_after(headers, *, max_seconds: float | None = None
                      ) -> float | None:
    """Provider Retry-After as seconds (numeric or HTTP-date), never raises.

    Also honours ``retry-after-ms`` and structured ``x-ratelimit-reset-*``
    duration hints when they are reliable numeric values.
    """
    if headers is None:
        return None
    if not hasattr(headers, "get"):
        return None
    seconds: float | None = None
    raw = None
    try:
        raw = headers.get("Retry-After")
    except Exception:
        raw = None
    if raw is not None:
        raw_text = str(raw).strip()
        try:
            seconds = float(raw_text)
        except (TypeError, ValueError):
            try:
                target = parsedate_to_datetime(raw_text)
            except Exception:
                target = None
            if target is not None:
                try:
                    seconds = target.timestamp() - time.time()
                except Exception:
                    seconds = None
    if seconds is None:
        try:
            ms_raw = headers.get("retry-after-ms")
        except Exception:
            ms_raw = None
        if ms_raw is not None:
            try:
                seconds = float(str(ms_raw).strip()) / 1000.0
            except (TypeError, ValueError):
                seconds = None
    if seconds is None:
        for name in ("x-ratelimit-reset-requests", "x-ratelimit-reset-tokens",
                     "x-ratelimit-reset"):
            try:
                hint = headers.get(name)
            except Exception:
                hint = None
            if hint is None:
                continue
            parsed = _parse_duration_seconds(hint)
            if parsed is not None:
                seconds = parsed
                break
    if seconds is None or seconds < 0:
        return None
    if max_seconds is not None and max_seconds > 0:
        seconds = min(seconds, float(max_seconds))
    return float(seconds)


# ── Route-level circuit / cooldown registry ─────────────────────────────────

ROUTE_CFG_FAILURE_THRESHOLD = _env_int_min(
    "LLM_ROUTE_CIRCUIT_FAILURE_THRESHOLD", 1, 1)
ROUTE_CFG_COOLDOWN = _env_float_min(
    "LLM_ROUTE_CIRCUIT_COOLDOWN_SECONDS", 60.0, 0.0)
ROUTE_CFG_BALANCE_COOLDOWN = _env_float_min(
    "LLM_ROUTE_BALANCE_COOLDOWN_SECONDS", 300.0, 0.0)
ROUTE_CFG_QUOTA_COOLDOWN = _env_float_min(
    "LLM_ROUTE_QUOTA_COOLDOWN_SECONDS", 300.0, 0.0)
ROUTE_CFG_AUTH_COOLDOWN = _env_float_min(
    "LLM_ROUTE_AUTH_COOLDOWN_SECONDS", 900.0, 0.0)
ROUTE_CFG_RATE_LIMIT_DEFAULT = _env_float_min(
    "LLM_ROUTE_RATE_LIMIT_DEFAULT_SECONDS", 30.0, 0.0)
ROUTE_CFG_RETRY_AFTER_MAX = _env_float_min(
    "LLM_ROUTE_RETRY_AFTER_MAX_SECONDS", 3600.0, 1.0)
ROUTE_CFG_CONFIG_DEFECT_COOLDOWN = _env_float_min(
    "LLM_ROUTE_CONFIG_DEFECT_COOLDOWN_SECONDS", 300.0, 0.0)
ROUTE_CFG_INTERACTIVE_PRIORITY_WINDOW = _env_float_min(
    "LLM_ROUTE_INTERACTIVE_PRIORITY_WINDOW_SECONDS", 5.0, 0.0)
ROUTE_CFG_JITTER_MAX = _env_float_min(
    "LLM_ROUTE_JITTER_MAX_SECONDS", 2.0, 0.0)

STATE_CLOSED = "closed"
STATE_OPEN = "open"
STATE_HALF_OPEN = "half_open"

#: Module/step prefixes belonging to background work. Interactive calls are
#: the default (direct dialogue, explicit commands, moderation).
_BACKGROUND_MODULE_PREFIXES = (
    "background", "worker", "experience", "summary", "dream", "nostalgia",
    "lore", "anticliche", "memory", "meme", "initiative", "self_model",
    "experimental", "checkup_research",
)
_BACKGROUND_STEP_PREFIXES = (
    "semantic", "dream", "nostalgia", "lore_worker", "anticliche",
    "memory_", "summary_", "extract", "consolidat",
)


def request_priority(module: str | None, step: str | None) -> str:
    """'background' for costly background work, 'interactive' otherwise."""
    mod = str(module or "").strip().lower()
    stp = str(step or "").strip().lower()
    if mod.startswith(_BACKGROUND_MODULE_PREFIXES):
        return "background"
    if stp.startswith(_BACKGROUND_STEP_PREFIXES):
        return "background"
    return "interactive"


@dataclass
class _CircuitCell:
    state: str = STATE_CLOSED
    failures: int = 0
    opened_at: float = 0.0
    next_retry_at: float = 0.0
    probe_in_flight: bool = False
    last_category: str = ""
    last_error_code: str = ""
    last_exception: BaseException | None = None
    last_message: str = ""
    last_opened_at_wall: float = 0.0


@dataclass
class RouteDecision:
    allowed: bool
    reason: str = ""               # circuit_open | priority_deferred
    retry_after_seconds: float = 0.0
    last_category: str = ""
    last_error_code: str = ""
    last_exception: BaseException | None = None
    route_key: str = ""
    account_key: str = ""


@dataclass
class RouteLease:
    registry: "RouteCircuitRegistry"
    route_key: str
    account_key: str
    claimed_keys: list[str] = field(default_factory=list)
    interactive: bool = False
    closed: bool = False

    def success(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.registry._on_success(self)
        self.registry._finish_lease(self)

    def failure(self, *, category: str, error: BaseException,
                retry_after_seconds: float | None = None,
                account_wide: bool = False, error_code: str = "") -> None:
        if self.closed:
            return
        self.closed = True
        self.registry._on_failure(
            self, category=category, error=error,
            retry_after_seconds=retry_after_seconds,
            account_wide=account_wide, error_code=error_code)
        self.registry._finish_lease(self)

    def observe_transient(self, *, category: str, error: BaseException,
                          retry_after_seconds: float | None = None,
                          account_wide: bool = False,
                          error_code: str = "") -> None:
        if self.closed:
            return
        self.registry._on_failure(
            self, category=category, error=error,
            retry_after_seconds=retry_after_seconds,
            account_wide=account_wide, error_code=error_code)

    def release(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.registry._on_release(self)
        self.registry._finish_lease(self)


class RouteCircuitRegistry:
    """In-memory per-client route/account circuit library (single loop safe).

    Keys:
      * route: ``purpose|route|endpoint|model|credential_fp`` — isolates one
        overloaded model/endpoint from other models of the same provider;
      * account: ``purpose|account|endpoint||credential_fp`` — balance/quota/
        auth failures are shared by all models using that credential.
    """

    def __init__(self, *, clock=None, rng=None) -> None:
        self._cells: dict[str, _CircuitCell] = {}
        self._clock = clock or time.monotonic
        self._rng = rng or random
        self._interactive_inflight = 0
        self._last_interactive_at = 0.0

    def reset(self) -> None:
        self._cells.clear()
        self._interactive_inflight = 0
        self._last_interactive_at = 0.0

    def _now(self) -> float:
        return float(self._clock())

    @staticmethod
    def _credential_fp(api_key: str | None) -> str:
        key = str(api_key or "")
        if not key:
            return ""
        return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]

    def _keys(self, *, purpose: str, endpoint: str, model: str,
              api_key: str | None) -> tuple[str, str]:
        ep = endpoint_key(endpoint) or str(endpoint or "").strip().lower()
        fp = self._credential_fp(api_key)
        route_key = f"{purpose}|route|{ep}|{model}|{fp}"
        account_key = f"{purpose}|account|{ep}||{fp}"
        return route_key, account_key

    def _check_cell(self, cell: _CircuitCell | None, now: float, *,
                    background: bool, block_background_probe: bool
                    ) -> tuple[bool, bool, str, float]:
        """(allowed, claim_probe, reason, retry_after) without mutation."""
        if cell is None or cell.state == STATE_CLOSED:
            return True, False, "", 0.0
        if cell.state == STATE_OPEN:
            if cell.next_retry_at > now:
                return False, False, CATEGORY_CIRCUIT_OPEN, max(
                    0.0, cell.next_retry_at - now)
            if background and block_background_probe:
                # Interactive traffic is active: let it own the recovery
                # probe instead of a costly background call holding it.
                return False, False, CATEGORY_PRIORITY_DEFERRED, 0.0
            return True, True, "", 0.0
        # HALF_OPEN: only the claimed probe may proceed.
        if cell.probe_in_flight:
            return False, False, CATEGORY_CIRCUIT_OPEN, max(
                0.0, cell.next_retry_at - now)
        if background and block_background_probe:
            return False, False, CATEGORY_PRIORITY_DEFERRED, 0.0
        return True, True, "", 0.0

    def acquire(self, *, base_url: str, model: str, api_key: str | None = None,
                purpose: str = "chat", priority: str = "interactive"
                ) -> tuple[RouteDecision, RouteLease | None]:
        now = self._now()
        background = str(priority or "").lower() == "background"
        block_bg_probe = (
            self._interactive_inflight > 0
            or (ROUTE_CFG_INTERACTIVE_PRIORITY_WINDOW > 0
                and now - self._last_interactive_at
                < ROUTE_CFG_INTERACTIVE_PRIORITY_WINDOW))
        if background and self._interactive_inflight > 0:
            return RouteDecision(
                allowed=False, reason=CATEGORY_PRIORITY_DEFERRED,
                route_key="", account_key=""), None
        route_key, account_key = self._keys(
            purpose=purpose, endpoint=base_url, model=str(model or ""),
            api_key=api_key)
        route_cell = self._cells.get(route_key)
        account_cell = self._cells.get(account_key)
        # Check both cells before claiming either probe (no stuck HALF_OPEN).
        r_ok, r_probe, r_reason, r_retry = self._check_cell(
            route_cell, now, background=background,
            block_background_probe=block_bg_probe)
        if not r_ok:
            cell = route_cell or account_cell or _CircuitCell()
            return RouteDecision(
                allowed=False, reason=r_reason,
                retry_after_seconds=r_retry,
                last_category=cell.last_category,
                last_error_code=cell.last_error_code,
                last_exception=cell.last_exception,
                route_key=route_key, account_key=account_key), None
        a_ok, a_probe, a_reason, a_retry = self._check_cell(
            account_cell, now, background=background,
            block_background_probe=block_bg_probe)
        if not a_ok:
            cell = account_cell or route_cell or _CircuitCell()
            return RouteDecision(
                allowed=False, reason=a_reason,
                retry_after_seconds=a_retry,
                last_category=cell.last_category,
                last_error_code=cell.last_error_code,
                last_exception=cell.last_exception,
                route_key=route_key, account_key=account_key), None
        claimed: list[str] = []
        for key, cell, probe in ((route_key, route_cell, r_probe),
                                 (account_key, account_cell, a_probe)):
            if probe:
                if cell is None:
                    cell = self._cells[key] = _CircuitCell()
                cell.state = STATE_HALF_OPEN
                cell.probe_in_flight = True
                claimed.append(key)
                logger.info(
                    "LLM route circuit half-open probe | scope=%s | "
                    "provider=%s | model=%s | last_category=%s",
                    # provider/model are safe; endpoint_key excludes creds
                    "route" if key == route_key else "account",
                    endpoint_key(base_url), model or "-",
                    cell.last_category or "-")
        if not background:
            self._interactive_inflight += 1
            self._last_interactive_at = now
        lease = RouteLease(
            registry=self, route_key=route_key, account_key=account_key,
            claimed_keys=claimed, interactive=not background)
        return RouteDecision(allowed=True, route_key=route_key,
                             account_key=account_key), lease

    def _on_release(self, lease: RouteLease) -> None:
        """Cancelled/abandoned lease must clear half-open probe claims.

        A probe claimed from an expired OPEN circuit enters HALF_OPEN. If the
        caller is cancelled (watchdog/cancellation) or exits via a non-provider
        exception, leaving probe_in_flight=True wedged the circuit forever.
        Returning the cell to OPEN with an already-expired next_retry_at lets
        the next single request claim a fresh probe (automatic recovery), while
        no second concurrent probe existed because HALF_OPEN blocked others.
        """
        now = self._now()
        for key in lease.claimed_keys:
            cell = self._cells.get(key)
            if cell is None or cell.state != STATE_HALF_OPEN:
                continue
            cell.probe_in_flight = False
            cell.state = STATE_OPEN
            if cell.next_retry_at > now:
                cell.next_retry_at = now
            logger.info(
                "LLM route circuit probe released | key_scope=%s | "
                "recovery=next_request_probe",
                "route" if key == lease.route_key else "account")

    def _finish_lease(self, lease: RouteLease) -> None:
        if lease.interactive and self._interactive_inflight > 0:
            self._interactive_inflight -= 1

    def _cooldown_for(self, category: str, retry_after_seconds: float | None,
                      failures: int, *, account_wide: bool = False) -> float:
        if retry_after_seconds is not None:
            try:
                ra = float(retry_after_seconds)
            except (TypeError, ValueError):
                ra = -1.0
            if ra >= 0:
                return min(ra, ROUTE_CFG_RETRY_AFTER_MAX)
        if category in (CATEGORY_INSUFFICIENT_BALANCE,
                        CATEGORY_INSUFFICIENT_QUOTA):
            base = ROUTE_CFG_BALANCE_COOLDOWN if (
                category == CATEGORY_INSUFFICIENT_BALANCE
            ) else ROUTE_CFG_QUOTA_COOLDOWN
        elif category == CATEGORY_AUTH:
            base = ROUTE_CFG_AUTH_COOLDOWN
        elif category in (CATEGORY_CONFIG_DEFECT,
                          CATEGORY_MODEL_NOT_FOUND, CATEGORY_MODEL_ACCESS,
                          CATEGORY_BAD_URL):
            base = ROUTE_CFG_CONFIG_DEFECT_COOLDOWN
        elif category in (CATEGORY_RATE_LIMIT, CATEGORY_SERVER_ERROR,
                          CATEGORY_TIMEOUT, CATEGORY_TRANSPORT):
            base = ROUTE_CFG_COOLDOWN
            if category == CATEGORY_RATE_LIMIT:
                base = max(base, ROUTE_CFG_RATE_LIMIT_DEFAULT)
            if failures > 1 and ROUTE_CFG_COOLDOWN > 0:
                base = min(ROUTE_CFG_RETRY_AFTER_MAX,
                           base * (2 ** min(failures - 1, 6)))
        else:
            base = ROUTE_CFG_COOLDOWN
        jitter = 0.0
        if ROUTE_CFG_JITTER_MAX > 0 and retry_after_seconds is None:
            try:
                jitter = self._rng.uniform(0, ROUTE_CFG_JITTER_MAX)
            except Exception:
                jitter = 0.0
        return max(0.0, float(base) + jitter)

    def _on_success(self, lease: RouteLease) -> None:
        for key in (lease.route_key, lease.account_key):
            cell = self._cells.get(key)
            if cell is None:
                continue
            cell.state = STATE_CLOSED
            cell.failures = 0
            cell.opened_at = 0.0
            cell.next_retry_at = 0.0
            cell.probe_in_flight = False
            cell.last_category = ""
            cell.last_error_code = ""
            cell.last_exception = None
            cell.last_message = ""
            cell.last_opened_at_wall = 0.0

    def _on_failure(self, lease: RouteLease, *, category: str,
                    error: BaseException,
                    retry_after_seconds: float | None,
                    account_wide: bool, error_code: str) -> None:
        now = self._now()
        keys = [lease.route_key]
        if account_wide or category in (
                CATEGORY_INSUFFICIENT_BALANCE, CATEGORY_INSUFFICIENT_QUOTA,
                CATEGORY_AUTH):
            keys.append(lease.account_key)
        for key in lease.claimed_keys:
            if key not in keys:
                keys.append(key)
        immediate = category in (
            CATEGORY_INSUFFICIENT_BALANCE, CATEGORY_INSUFFICIENT_QUOTA,
            CATEGORY_AUTH, CATEGORY_CONFIG_DEFECT,
            CATEGORY_MODEL_NOT_FOUND, CATEGORY_MODEL_ACCESS,
            CATEGORY_BAD_URL, CATEGORY_BUDGET_LIMIT)
        for key in keys:
            cell = self._cells.get(key)
            if cell is None:
                cell = self._cells[key] = _CircuitCell()
            was_probe = cell.state == STATE_HALF_OPEN or cell.probe_in_flight
            cell.failures = min(cell.failures + 1, max(
                1, ROUTE_CFG_FAILURE_THRESHOLD)) if not was_probe else max(
                    cell.failures, 1)
            threshold = max(1, ROUTE_CFG_FAILURE_THRESHOLD)
            should_open = was_probe or immediate or cell.failures >= threshold
            cell.last_category = str(category or CATEGORY_UNKNOWN)
            cell.last_error_code = str(error_code or "")
            cell.last_exception = error
            cell.last_message = type(error).__name__
            cell.probe_in_flight = False
            if should_open:
                cooldown = self._cooldown_for(
                    category, retry_after_seconds, cell.failures,
                    account_wide=account_wide)
                cell.state = STATE_OPEN
                cell.opened_at = now
                cell.next_retry_at = now + cooldown
                cell.last_opened_at_wall = time.time()
                logger.warning(
                    "LLM route circuit open | scope=%s | category=%s | "
                    "error_code=%s | retry_after=%.1fs | failures=%d | "
                    "recoverable=%s",
                    "route" if key == lease.route_key else "account",
                    cell.last_category, cell.last_error_code or "-",
                    cooldown, cell.failures,
                    "probe_after_cooldown")

    def snapshot(self) -> dict:
        """R17-safe diagnostic snapshot (no credentials/queries)."""
        now = self._now()
        out: dict[str, dict] = {}
        for key, cell in self._cells.items():
            out[key] = {
                "state": cell.state,
                "failures": cell.failures,
                "probe_in_flight": cell.probe_in_flight,
                "retry_after_seconds": max(0.0, cell.next_retry_at - now),
                "last_category": cell.last_category,
                "last_error_code": cell.last_error_code,
            }
        return out


def circuit_clock_default() -> float:
    return time.monotonic()


# ── Legacy block credential host guard ──────────────────────────────────────
#: ``(base_url_key, secret_key, base_settings_attr, secret_settings_attr)``
#: for the legacy per-block model/provider configuration (UI provider blocks).
#: Saving a new endpoint host with a saved secret but without a new key would
#: send the previous provider's credential to the new recipient. The guard
#: below makes the save fail explicitly instead; the user supplies the key for
#: the new server or clears the old one.
LEGACY_BASE_URL_CREDENTIAL_PAIRS: tuple[
    tuple[str, str, str | None, str | None], ...] = (
    ("models.llm_base_url", "keys.llm_api_key",
     "LLM_BASE_URL", "LLM_API_KEY"),
    ("models.llm_fallback_base_url", "keys.llm_fallback_api_key",
     "LLM_FALLBACK_BASE_URL", "LLM_FALLBACK_API_KEY"),
    ("models.service_primary_base_url", "keys.service_primary_api_key",
     None, None),
    ("models.service_reserve_base_url", "keys.service_reserve_api_key",
     None, None),
    *[(spec[1], spec[5], spec[2], spec[6]) for spec in _CHAT_SLOT_SPECS
      if spec[1] not in ("models.llm_base_url",
                         "models.llm_fallback_base_url",
                         "models.service_primary_base_url",
                         "models.service_reserve_base_url")],
    ("models.groq_base_url", "keys.groq_api_key", None, "GROQ_API_KEY"),
    ("models.openrouter_base_url", "keys.openrouter_api_key", None,
     "OPENROUTER_API_KEY"),
    ("models.image_base_url", "keys.image_api_key",
     "IMAGE_BASE_URL", "IMAGE_API_KEY"),
    ("models.vision_api_base_url", "keys.vision_api_key",
     "VISION_API_BASE_URL", "VISION_API_KEY"),
    *[(spec[1], spec[5], spec[2], spec[6]) for spec in _EMBEDDING_SLOT_SPECS],
)


def same_endpoint_host(left: str, right: str) -> bool:
    """True when two endpoint URLs point at the same scheme/host/port."""
    try:
        a = urlsplit(str(left or "").strip())
        b = urlsplit(str(right or "").strip())
    except ValueError:
        return False
    if not a.hostname or not b.hostname:
        return False
    sa = (a.scheme or "https").lower()
    sb = (b.scheme or "https").lower()
    try:
        pa = a.port or (443 if sa == "https" else 80)
        pb = b.port or (443 if sb == "https" else 80)
    except ValueError:
        return False
    return sa == sb and a.hostname.lower() == b.hostname.lower() and pa == pb


def _legacy_default_base(base_key: str, env_attr: str | None,
                         hot_get, depth: int = 0) -> str:
    value = _setting_value(env_attr)
    if value:
        return value
    if depth < 2:
        if base_key == "models.vision_api_base_url":
            return _legacy_effective_base(
                "models.llm_base_url", "LLM_BASE_URL", hot_get, depth + 1)
    try:
        if base_key == "models.groq_base_url":
            from SmartModule.transcriber.groq_transcriber import (
                GROQ_BASE_URL,
            )
            return str(GROQ_BASE_URL or "").strip()
        if base_key == "models.openrouter_base_url":
            from SmartModule.transcriber.openrouter_transcriber import (
                OPENROUTER_BASE_URL,
            )
            return str(OPENROUTER_BASE_URL or "").strip()
    except Exception:
        pass
    return ""


def _legacy_effective_base(base_key: str, env_attr: str | None,
                           hot_get, depth: int = 0) -> str:
    raw = _hot_lookup(hot_get, base_key)
    if raw is not _MISSING:
        value = str(raw or "").strip()
        if value:
            return value
    return _legacy_default_base(base_key, env_attr, hot_get, depth)


def _legacy_effective_secret(secret_key: str, secret_attr: str | None,
                             hot_get) -> str:
    raw = _hot_lookup(hot_get, secret_key)
    if raw is not _MISSING:
        return str(raw or "").strip()
    return _setting_value(secret_attr)


def legacy_host_change_conflicts(
        batch_values: dict[str, object], *, hot_get) -> list[dict]:
    """Blocks whose endpoint host changes while carrying a saved secret.

    ``batch_values`` maps config keys to already validated values from the
    current atomic save batch. A non-empty secret in the same batch is a new
    key for the new endpoint and satisfies the guard; clearing the secret
    (empty value) also passes because no credential remains to transmit.
    """
    out: list[dict] = []
    # The legacy address is a default, not a third recipient of key 1.
    # A change to it or to F1 can also move F2 without touching its fields.
    fallback_bases = {spec[1] for spec in _EMBEDDING_SLOT_SPECS[1:]}
    if fallback_bases.intersection(batch_values):
        before = embedding_fallback_targets(hot_get=hot_get)
        after = embedding_fallback_targets(hot_get=hot_get, overrides=batch_values)
        for alias, spec in _EMBEDDING_FALLBACK_SPECS.items():
            base_key, secret_key, secret_attr = spec[1], spec[5], spec[6]
            old_base, new_base = before[alias].base_url, after[alias].base_url
            if (not new_base or secret_key in batch_values
                    or old_base == new_base
                    or same_endpoint_host(old_base, new_base)
                    or not _legacy_effective_secret(secret_key, secret_attr, hot_get)):
                continue
            out.append({"key": base_key, "secret_key": secret_key,
                        "old_base": old_base, "new_base": new_base})
    for base_key, secret_key, base_attr, secret_attr in (
            LEGACY_BASE_URL_CREDENTIAL_PAIRS):
        if base_key not in batch_values or base_key in fallback_bases:
            continue
        if secret_key in batch_values:
            # A new key supplied atomically or an explicit clear: both safe.
            continue
        if not _legacy_effective_secret(secret_key, secret_attr, hot_get):
            continue
        new_base = str(batch_values.get(base_key) or "").strip()
        default_base = _legacy_default_base(base_key, base_attr, hot_get)
        new_effective = new_base or default_base
        if not new_effective:
            # No endpoint remains configured: the secret is not sent anywhere.
            continue
        old_base = _legacy_effective_base(base_key, base_attr, hot_get)
        if old_base and same_endpoint_host(old_base, new_effective):
            continue
        out.append({
            "key": base_key,
            "secret_key": secret_key,
            "old_base": old_base,
            "new_base": new_effective,
        })
    return out


# ── P0 25.12.2026: реальное состояние «работает резерв» ─────────────────────
# Owner §7: статус «Работает резерв» и данные о текущей резервной модели
# должны опираться на фактические рабочие вызовы, а не на конфигурацию.
# Один процесс-владелец (LLMClient/Summary supervisor) фиксирует исход
# последнего логического вызова; админка читает снимок. R17: только хосты,
# идентификаторы моделей, категория и нормализованное сообщение — без ключей,
# полных URL и содержимого запросов.
_runtime_route_lock = threading.Lock()
_runtime_route_state: dict = {}


def _safe_runtime_host(value: object) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if "://" in raw:
        try:
            parts = urlsplit(raw)
            return (parts.hostname or "").strip().lower()[:253]
        except ValueError:
            return ""
    if "@" in raw:
        raw = raw.rsplit("@", 1)[-1]
    if "/" in raw or "?" in raw or "#" in raw:
        try:
            parts = urlsplit("https://" + raw)
            return (parts.hostname or "").strip().lower()[:253]
        except ValueError:
            return ""
    return raw.strip().lower()[:253]


def record_runtime_route(*, active: str, model: str = "", provider: str = "",
                         primary_model: str = "", primary_provider: str = "",
                         reserve_model: str = "", reserve_provider: str = "",
                         reason_category: str = "", reason_message: str = "",
                         source: str = "") -> None:
    """Record the route that actually served the latest logical LLM call.

    ``active='reserve'`` means the primary leg failed and the reserve leg
    produced the working result; the primary failure category/message explains
    why. ``active='primary'`` clears the reserve reason. Unconfigured/unknown
    calls never write fabricated state.
    """
    kind = str(active or "").strip().lower()
    if kind not in ("primary", "reserve"):
        return
    category = str(reason_category or "").strip()[:64]
    message = str(reason_message or "").strip()[:400]
    if kind == "reserve" and not message and category:
        try:
            message = provider_user_message(category)[:400]
        except Exception:
            message = ""
    entry = {
        "active": kind,
        "active_reserve": kind == "reserve",
        "model": str(model or "").strip()[:200],
        "provider": _safe_runtime_host(provider),
        "primary_model": str(primary_model or "").strip()[:200],
        "primary_provider": _safe_runtime_host(primary_provider),
        "reserve_model": str(reserve_model or "").strip()[:200],
        "reserve_provider": _safe_runtime_host(reserve_provider),
        "reason_category": category if kind == "reserve" else "",
        "reason_message": message if kind == "reserve" else "",
        "at": time.time(),
        "source": str(source or "runtime_call")[:48],
    }
    with _runtime_route_lock:
        _runtime_route_state.clear()
        _runtime_route_state.update(entry)


def runtime_route_snapshot() -> dict:
    """Credential-free copy of the latest real route state (empty if none)."""
    with _runtime_route_lock:
        data = dict(_runtime_route_state)
    if not data:
        return {
            "active": "", "active_reserve": False, "model": "", "provider": "",
            "primary_model": "", "primary_provider": "",
            "reserve_model": "", "reserve_provider": "",
            "reason_category": "", "reason_message": "", "at": None,
            "source": "",
        }
    return data


def reset_runtime_route_state() -> None:
    with _runtime_route_lock:
        _runtime_route_state.clear()


__all__ = [
    "same_endpoint_host", "legacy_host_change_conflicts",
    "record_runtime_route", "runtime_route_snapshot", "reset_runtime_route_state",
    "LEGACY_BASE_URL_CREDENTIAL_PAIRS",
    "endpoint_key", "safe_endpoint_url", "effective_value",
    "configured_endpoint_capabilities", "chat_capability_denial",
    "collect_effective_slots", "config_revision", "connection_records",
    "normalize_connection_purpose", "legacy_reserve_purpose_evidence",
    "ProviderErrorInfo", "classify_provider_error", "classify_transport_error",
    "parse_retry_after", "provider_user_message", "provider_ui_state",
    "extract_request_id",
    "request_priority", "RouteCircuitRegistry", "RouteDecision", "RouteLease",
    "CATEGORY_INSUFFICIENT_BALANCE", "CATEGORY_INSUFFICIENT_QUOTA",
    "CATEGORY_QUOTA", "CATEGORY_AUTH", "CATEGORY_RATE_LIMIT",
    "CATEGORY_SERVER_ERROR", "CATEGORY_TIMEOUT", "CATEGORY_TRANSPORT",
    "CATEGORY_UNSUPPORTED", "CATEGORY_INCOMPATIBLE", "CATEGORY_CONFIG_DEFECT",
    "CATEGORY_BAD_REQUEST", "CATEGORY_BAD_RESPONSE", "CATEGORY_CONTEXT_OVERFLOW",
    "CATEGORY_CIRCUIT_OPEN", "CATEGORY_PRIORITY_DEFERRED", "CATEGORY_CANCELLED",
    "CATEGORY_UNKNOWN", "CATEGORY_MODEL_NOT_FOUND", "CATEGORY_MODEL_ACCESS",
    "CATEGORY_BAD_URL", "CATEGORY_DNS", "CATEGORY_TLS", "CATEGORY_CONNECTION",
    "CATEGORY_BUDGET_LIMIT",
    "STATE_CLOSED", "STATE_OPEN", "STATE_HALF_OPEN",
]
