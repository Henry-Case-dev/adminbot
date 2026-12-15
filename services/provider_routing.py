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
import time
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from config.settings import settings
from services import hot_config as hot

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

#: Settings/hot slots whose configured endpoint explicitly means "chat".
#: The fallback pair is represented separately on purpose: a legacy fallback
#: is still a chat request when used, but it must not override a provider's
#: embedding-only purpose just by being present in old configuration.
_CHAT_ENDPOINT_KEYS: tuple[tuple[str, str | None], ...] = (
    ("models.llm_base_url", "LLM_BASE_URL"),
    ("models.service_primary_base_url", None),
    ("models.service_reserve_base_url", None),
    ("models.summary_l1_base_url", "SUMMARY_L1_BASE_URL"),
    ("models.summary_l2_base_url", "SUMMARY_L2_BASE_URL"),
    ("models.intel_history_base_url", "INTEL_HISTORY_BASE_URL"),
    ("models.intel_bg_base_url", "INTEL_BG_BASE_URL"),
    ("models.intel_reflection_base_url", "INTEL_REFLECTION_BASE_URL"),
    ("models.direct_l1_base_url", None),
)
_EMBEDDING_ENDPOINT_KEYS: tuple[tuple[str, str | None], ...] = (
    ("models.embedding_base_url", "EMBEDDING_BASE_URL"),
    ("models.embedding_fallback_base_url", "EMBEDDING_FALLBACK_BASE_URL"),
    ("models.embedding_fallback1_base_url", None),
    ("models.embedding_fallback2_base_url", None),
)
_CHAT_CONNECTIONS_KEY = "models.text_connections"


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
    port = parts.port
    default_port = (scheme == "http" and port == 80) or (
        scheme == "https" and port == 443)
    port_part = "" if (port is None or default_port) else f":{port}"
    path = (parts.path or "").rstrip("/").lower()
    return f"{scheme}://{host}{port_part}{path}"


def _hot_value(key: str, *, hot_get=None) -> str:
    try:
        fn = hot_get or hot.get
        value = fn(key, "")
        return str(value or "").strip()
    except Exception:
        return ""


def _setting_value(attr: str, settings_obj=None) -> str:
    if not attr:
        return ""
    try:
        st = settings if settings_obj is None else settings_obj
        return str(getattr(st, attr, "") or "").strip()
    except Exception:
        return ""


def _connection_base_urls(*, hot_get=None) -> list[str]:
    raw = _hot_value(_CHAT_CONNECTIONS_KEY, hot_get=hot_get)
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if isinstance(data, dict):
        data = data.get("connections")
    if not isinstance(data, list):
        return []
    out: list[str] = []
    for item in data:
        if isinstance(item, dict):
            url = str(item.get("base_url") or "").strip()
            if url:
                out.append(url)
    return out


def configured_endpoint_capabilities(*, hot_get=None,
                                     settings_obj=None,
                                     extra_chat_urls: tuple[str, ...] = ()
                                     ) -> dict[str, set[str]]:
    """Purpose sets derived from every configured endpoint slot.

    Both hot (PG) and process/default (settings/env) values are considered for
    the embedding side: a stale environment default is still evidence that an
    endpoint belongs to the embedding provider role, while a hot override may
    already point elsewhere. For chat, explicit primary/role/task/connection
    slots are authoritative; the legacy fallback slot is recorded separately.
    """
    chat_explicit: set[str] = set()
    embedding: set[str] = set()
    legacy_fallback: set[str] = set()
    for key, attr in _CHAT_ENDPOINT_KEYS:
        for raw in (_hot_value(key, hot_get=hot_get),
                    _setting_value(attr, settings_obj)):
            ep = endpoint_key(raw)
            if ep:
                chat_explicit.add(ep)
    for url in _connection_base_urls(hot_get=hot_get):
        ep = endpoint_key(url)
        if ep:
            chat_explicit.add(ep)
    for url in extra_chat_urls or ():
        ep = endpoint_key(url)
        if ep:
            chat_explicit.add(ep)
    for key, attr in _EMBEDDING_ENDPOINT_KEYS:
        for raw in (_hot_value(key, hot_get=hot_get),
                    _setting_value(attr, settings_obj)):
            ep = endpoint_key(raw)
            if ep:
                embedding.add(ep)
    for raw in (_hot_value("models.llm_fallback_base_url",
                           hot_get=hot_get),
                _setting_value("LLM_FALLBACK_BASE_URL", settings_obj)):
        ep = endpoint_key(raw)
        if ep:
            legacy_fallback.add(ep)
    return {"chat_explicit": chat_explicit, "embedding": embedding,
            "legacy_fallback": legacy_fallback}


def chat_capability_denial(base_url: str, *, hot_get=None,
                           settings_obj=None,
                           extra_chat_urls: tuple[str, ...] = ()) -> str | None:
    """Why an endpoint must not be used for chat (None = allowed).

    Rule: an endpoint configured as an embedding endpoint has an embedding
    purpose. It may also serve chat only when it is *explicitly* configured
    as a primary/role/task/connection chat endpoint. A legacy fallback slot
    alone does not make it chat-capable — this is exactly how an old
    embeddings-only provider was inherited by role chains and fallback.
    """
    ep = endpoint_key(base_url)
    if not ep:
        return None
    caps = configured_endpoint_capabilities(
        hot_get=hot_get, settings_obj=settings_obj,
        extra_chat_urls=extra_chat_urls)
    if ep in caps["embedding"] and ep not in caps["chat_explicit"]:
        return "embedding_only_endpoint"
    return None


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

#: Structured provider error codes (protocol contract, not provider hosts or
#: model names). Unknown providers with the same code are classified equally.
_BALANCE_ERROR_CODES = frozenset({
    "insufficient_balance", "insufficient_funds", "insufficient_money",
    "insufficient_credit", "credit_balance_too_low", "billing_hard_limit_reached",
})
_QUOTA_ERROR_CODE_HINTS = ("quota", "insufficient_user_quota",
                           "quota_exceeded")
_ACCOUNT_WIDE_RATE_HINTS = ("daily", "per day", "monthly", "spend", "billing",
                            "budget", "balance", "quota", "account")
_JSON_ERROR_BODY_MAX = 2000


@dataclass(frozen=True)
class ProviderErrorInfo:
    category: str
    error_code: str = ""
    scope: str = "route"           # request | route | credential/account
    account_wide: bool = False
    retryable: bool = False


def _parse_error_body(body: str) -> tuple[str, str]:
    """(code, message_lower) from a provider JSON body; never raises."""
    if not body:
        return "", ""
    text = str(body)
    try:
        data = json.loads(text[:_JSON_ERROR_BODY_MAX * 4])
    except (TypeError, ValueError):
        data = None
    code = ""
    message = ""
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            code = str(err.get("code") or err.get("type") or "").strip()
            message = str(err.get("message") or "").strip()
        elif isinstance(err, str):
            message = err.strip()
        if not code:
            code = str(data.get("code") or data.get("type") or "").strip()
        if not message:
            message = str(data.get("message") or "").strip()
    if not code:
        match = re.search(r'["\']code["\']\s*:\s*["\']([^"\']+)["\']', text)
        if match:
            code = match.group(1).strip()
    return code.lower()[:80], message.lower()[:400]


def classify_provider_error(status: int | None, *, body: str | None = None
                            ) -> ProviderErrorInfo:
    """Classify one provider HTTP error response into a stable category."""
    try:
        st = int(status) if status is not None else None
    except (TypeError, ValueError):
        st = None
    code, message = _parse_error_body(body or "")
    text = f"{code} {message}".strip()
    if st == 402:
        category = (CATEGORY_INSUFFICIENT_BALANCE
                    if ("quota" not in code) else CATEGORY_INSUFFICIENT_QUOTA)
        return ProviderErrorInfo(category, error_code=code,
                                 scope="account", account_wide=True,
                                 retryable=False)
    if st == 401:
        return ProviderErrorInfo(CATEGORY_AUTH, error_code=code,
                                 scope="account", account_wide=True,
                                 retryable=False)
    if st == 403:
        if code in _BALANCE_ERROR_CODES or (
                "balance" in code and "quota" not in code):
            return ProviderErrorInfo(CATEGORY_INSUFFICIENT_BALANCE,
                                     error_code=code, scope="account",
                                     account_wide=True, retryable=False)
        if code and (any(h in code for h in _QUOTA_ERROR_CODE_HINTS)
                     or code == "insufficient_user_quota"):
            return ProviderErrorInfo(CATEGORY_INSUFFICIENT_QUOTA,
                                     error_code=code, scope="account",
                                     account_wide=True, retryable=False)
        return ProviderErrorInfo(CATEGORY_AUTH, error_code=code,
                                 scope="account", account_wide=True,
                                 retryable=False)
    if st == 429:
        account_wide = any(h in text for h in _ACCOUNT_WIDE_RATE_HINTS)
        return ProviderErrorInfo(CATEGORY_RATE_LIMIT, error_code=code,
                                 scope=("account" if account_wide else "route"),
                                 account_wide=account_wide, retryable=True)
    if st is not None and 500 <= st < 600:
        return ProviderErrorInfo(CATEGORY_SERVER_ERROR, error_code=code,
                                 scope="route", retryable=True)
    if st in (408, 425):
        return ProviderErrorInfo(CATEGORY_TIMEOUT, error_code=code,
                                 scope="route", retryable=True)
    if st in (400, 404, 409, 415, 422):
        if any(h in text for h in (
                "unsupported", "not supported", "unknown parameter",
                "unrecognized", "does not support", "not allowed",
                "extra fields", "additional properties")):
            return ProviderErrorInfo(CATEGORY_UNSUPPORTED,
                                     error_code=code, scope="request",
                                     retryable=False)
        if st == 404 or any(h in text for h in (
                "model not found", "unknown model", "invalid model",
                "no such model")):
            return ProviderErrorInfo(CATEGORY_CONFIG_DEFECT,
                                     error_code=code, scope="route",
                                     retryable=False)
        return ProviderErrorInfo(CATEGORY_BAD_REQUEST, error_code=code,
                                 scope="request", retryable=False)
    return ProviderErrorInfo(CATEGORY_UNKNOWN, error_code=code,
                             scope="route", retryable=False)


def parse_retry_after(headers, *, max_seconds: float | None = None
                      ) -> float | None:
    """Provider Retry-After as seconds (numeric or HTTP-date), never raises."""
    if headers is None:
        return None
    raw = None
    try:
        raw = headers.get("Retry-After")
    except Exception:
        raw = None
    if raw is None:
        return None
    raw_text = str(raw).strip()
    seconds: float | None = None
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
        elif category == CATEGORY_CONFIG_DEFECT:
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
            CATEGORY_AUTH, CATEGORY_CONFIG_DEFECT)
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


__all__ = [
    "endpoint_key", "configured_endpoint_capabilities",
    "chat_capability_denial",
    "ProviderErrorInfo", "classify_provider_error", "parse_retry_after",
    "request_priority", "RouteCircuitRegistry", "RouteDecision", "RouteLease",
    "CATEGORY_INSUFFICIENT_BALANCE", "CATEGORY_INSUFFICIENT_QUOTA",
    "CATEGORY_QUOTA", "CATEGORY_AUTH", "CATEGORY_RATE_LIMIT",
    "CATEGORY_SERVER_ERROR", "CATEGORY_TIMEOUT", "CATEGORY_TRANSPORT",
    "CATEGORY_UNSUPPORTED", "CATEGORY_INCOMPATIBLE", "CATEGORY_CONFIG_DEFECT",
    "CATEGORY_BAD_REQUEST", "CATEGORY_BAD_RESPONSE", "CATEGORY_CONTEXT_OVERFLOW",
    "CATEGORY_CIRCUIT_OPEN", "CATEGORY_PRIORITY_DEFERRED", "CATEGORY_CANCELLED",
    "CATEGORY_UNKNOWN",
    "STATE_CLOSED", "STATE_OPEN", "STATE_HALF_OPEN",
]
