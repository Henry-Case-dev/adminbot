"""Hard, code-level guards for the durable Telegram Web runner.

The owner's browser profile is a real signed-in account, so the runner must be
unable to become a general-purpose browser or an account-administration tool:

* navigation is limited to ``https://web.telegram.org/a|k`` and, at most, the
  canonical numeric chat fragment.  Account/security/device/login pages and any
  external host are rejected with :class:`ForbiddenNavigation`;
* scenario steps may only use the existing primitive whitelist.  Login, logout,
  QR/code entry, device management and security/settings navigation are
  rejected with :class:`ForbiddenAction` even if a caller invents them;
* a network/browser failure is classified as ``transport_unavailable`` and can
  never be turned into ``not_signed_in`` or a logout claim.  Only page evidence
  (a real login form/QR) plus the pre-launch profile state decides
  ``not_signed_in`` vs ``profile_missing``.

The module is pure and dependency-free so it is unit-testable without
Playwright, a browser or a Telegram account.
"""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from typing import Any, Iterable
from urllib.parse import urlsplit

from tools.telegram_e2e import browser_auth
from config.test_environment import TEST_CHAT_ID, TEST_CHAT_RAW_PEER_ID
from tools.telegram_e2e.errors import (
    ForbiddenAction,
    ForbiddenNavigation,
    SafetyError,
    ScenarioError,
)

WEB_HOST = "web.telegram.org"
ALLOWED_SCHEMES = frozenset({"https"})
ALLOWED_PATHS = frozenset({"/a", "/a/", "/k", "/k/"})
BLANK_URL = "about:blank"
ALLOWED_CHAT_ENV = "ADMINBOT_E2E_ALLOWED_CHAT_IDS"

# Account/security/device/login surfaces.  They are rejected anywhere in the
# path or fragment, so a future Telegram Web route cannot silently widen the
# runner into account administration.
FORBIDDEN_SEGMENTS: tuple[str, ...] = (
    "settings",
    "login",
    "log-in",
    "signin",
    "sign-in",
    "auth",
    "security",
    "device",
    "devices",
    "session",
    "sessions",
    "logout",
    "log-out",
    "qr",
    "phone",
    "password",
    "passcode",
    "code",
    "2fa",
    "twofa",
    "terminate",
    "revoke",
    "privacy",
)

# Message deletion is not a scenario/teardown action.  Product interactions
# are preserved; only the dedicated full-wipe command may remove them.
SCENARIO_FORBIDDEN_ACTIONS: frozenset[str] = frozenset({
    "delete_own_messages",
})

FORBIDDEN_ACTIONS: frozenset[str] = frozenset({
    "login",
    "log_in",
    "signin",
    "sign_in",
    "qr_login",
    "enter_code",
    "send_code",
    "request_code",
    "submit_password",
    "logout",
    "log_out",
    "sign_out",
    "terminate_session",
    "revoke_session",
    "device_management",
    "manage_devices",
    "security_settings",
    "privacy_settings",
    "navigate",
    "navigate_settings",
    "open_settings",
    "read_login_code",
    "delete_account",
    "change_phone",
    "change_password",
    "change_email",
    "set_passkey",
    "passkey",
    "copy_profile",
    "extract_credentials",
    "security_notice_yes",
    "security_notice_no",
    "maintenance_mode",
})

# Argument keys that would turn a primitive into navigation/administration.
FORBIDDEN_ARG_KEYS: tuple[str, ...] = (
    "url",
    "href",
    "link",
    "target",
    "navigate",
    "login",
    "logout",
    "signin",
    "sign_in",
    "qr",
    "code",
    "phone",
    "password",
    "passcode",
    "2fa",
    "twofa",
    "session",
    "device",
    "devices",
    "security",
    "settings",
    "privacy",
    "terminate",
    "revoke",
    "email",
    "passkey",
    "profile",
    "copy",
    "credentials",
    "secret",
    "maintenance",
    "security_notice",
)

# Failure reasons used in structured responses.  They are deliberately a small
# fixed vocabulary so callers branch on values, not on English prose.
NOT_SIGNED_IN = "not_signed_in"
PROFILE_MISSING = "profile_missing"
TRANSPORT_UNAVAILABLE = "transport_unavailable"
SERVER_REVOKED = "server_revoked"
SECURITY_NOTICE = "security_notice"
UNKNOWN_STATE = "unknown_state"
UI_AUTOMATION_ERROR = "ui_automation_error"

# Precise diagnostic causes.  Callers branch on these codes; no English prose
# is used as a machine decision.
RUNNER_STOPPED = "runner_stopped"
RUNNER_UNREACHABLE = "runner_unreachable"
CHROMIUM_MISSING = "chromium_missing"
PAGE_CLOSED = "page_closed"
WEB_LOADING = "web_loading"
TRANSIENT_NETWORK = "transient_network"
DOM_CHANGED = "dom_changed"
CHAT_UNAVAILABLE = "chat_unavailable"
WRONG_ACCOUNT = "wrong_account"
SECURITY_NOTICE_PRESENT = "security_notice_present"
LOGIN_REQUIRED = "login_required"
PROFILE_CORRUPTED = "profile_corrupted"
# Lifecycle-level diagnostic reasons (distinct from auth state).
TAB_CONFLICT = "tab_conflict"
ATTACHMENT_LOST = "attachment_lost"
CONNECTION_LOST = "connection_lost"
PAGE_LOADING = "page_loading"
AUTH_REQUIRED = "auth_required"
CLOSE_EXTRA_TABS = "close_extra_telegram_web_tabs"
REATTACH_BROWSER = "start_or_reconnect_the_existing_browser"
WAIT_PAGE_READY = "wait_for_telegram_web_to_load"


@dataclass(frozen=True)
class BrowserFailure:
    """Why the browser runner cannot act, with a fixed reason code."""

    reason: str
    detail: str
    state: str
    profile_persistence: str
    next_action: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "reason": self.reason,
            "detail": self.detail,
            "state": self.state,
            "profile_persistence": self.profile_persistence,
            "next_action": self.next_action,
        }


def _normalized_segments(text: str) -> Iterable[str]:
    value = (text or "").lower().replace("_", "-")
    for part in value.replace("#", "/").replace("?", "/").split("/"):
        if part:
            yield part


def _contains_forbidden_segment(text: str) -> str | None:
    lowered = (text or "").lower().replace("_", "-")
    for segment in FORBIDDEN_SEGMENTS:
        if segment in lowered:
            return segment
    return None


def _fragment_allowed(fragment: str) -> bool:
    if not fragment:
        return True
    # Telegram Web deep links are ``#<signed chat id>``.  Anything else
    # (``#/settings``, ``#?tgaddr=...``) is not a chat navigation.
    body = fragment[1:] if fragment.startswith("#") else fragment
    if not body:
        return True
    if body.startswith("-"):
        body = body[1:]
    return body.isdigit()


def allowed_chat_ids() -> frozenset[int]:
    """Canonical chat plus explicitly configured test dialogs.

    Extra dialogs must be numeric Bot API ids in
    ``ADMINBOT_E2E_ALLOWED_CHAT_IDS`` (comma-separated).  The raw MTProto peer
    id is never accepted, and a malformed value is ignored rather than widening
    the allowlist silently.
    """
    values: set[int] = {int(TEST_CHAT_ID)}
    raw = os.getenv(ALLOWED_CHAT_ENV, "")
    for part in raw.split(","):
        text = part.strip()
        if not text:
            continue
        try:
            value = int(text)
        except ValueError:
            continue
        if value == int(TEST_CHAT_RAW_PEER_ID):
            continue
        values.add(value)
    return frozenset(values)


def assert_allowed_chat(chat_id: int | str | None) -> int:
    """Return the numeric chat id only when it is on the explicit allowlist."""
    if chat_id is None:
        raise SafetyError("chat id is required")
    try:
        value = int(chat_id)
    except (TypeError, ValueError) as exc:
        raise SafetyError("chat id must be a numeric Bot API id") from exc
    if value == int(TEST_CHAT_RAW_PEER_ID):
        raise SafetyError(
            "raw MTProto peer id is not a Bot API chat id"
        )
    if value not in allowed_chat_ids():
        raise SafetyError("refusing to act outside the allowed test dialogs")
    return value


def assert_allowed_navigation(url: str | None) -> str:
    """Return ``url`` only if it is the canonical Telegram Web chat surface.

    An empty URL and the initial ``about:blank`` are allowed because a newly
    launched persistent context starts blank.  Every other host, scheme, query,
    fragment and account/security route is rejected before Playwright navigates.
    """
    if url is None or not str(url).strip():
        return ""
    text = str(url).strip()
    if text == BLANK_URL:
        return text
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise ForbiddenNavigation("navigation URL is not parseable") from exc

    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        raise ForbiddenNavigation("only https navigation is allowed")
    if (parts.hostname or "").lower() != WEB_HOST:
        raise ForbiddenNavigation(
            "navigation is limited to the canonical Telegram Web origin"
        )
    if parts.username or parts.password or parts.port:
        raise ForbiddenNavigation(
            "navigation must not carry credentials or a custom port"
        )
    if parts.query:
        raise ForbiddenNavigation("Telegram Web navigation must not carry a query")
    if (parts.path or "/").rstrip("/") not in {
        item.rstrip("/") for item in ALLOWED_PATHS
    }:
        raise ForbiddenNavigation(
            "navigation is limited to the /a or /k Telegram Web surface"
        )
    if not _fragment_allowed(parts.fragment):
        raise ForbiddenNavigation(
            "the only navigation fragment allowed is a numeric chat id"
        )
    marker = _contains_forbidden_segment(parts.path) or _contains_forbidden_segment(
        parts.fragment
    )
    if marker is not None:
        raise ForbiddenNavigation(
            "navigation to an account/security/device/login page is forbidden"
        )
    return text


def _normalized_key(key: Any) -> str:
    return str(key).strip().lower().replace("-", "_")


def _assert_args_allowed(args: dict[str, Any], *, step: str) -> None:
    for key, value in args.items():
        normalized = _normalized_key(key)
        compact = normalized.replace("_", "")
        for forbidden in FORBIDDEN_ARG_KEYS:
            forbidden_compact = forbidden.replace("_", "")
            if normalized == forbidden or compact == forbidden_compact:
                raise ForbiddenAction(
                    f"scenario step {step!r} may not carry the "
                    f"{forbidden!r} argument"
                )
        if isinstance(value, dict):
            _assert_args_allowed(value, step=step)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    _assert_args_allowed(item, step=step)


def assert_action_allowed(action: str, args: dict[str, Any] | None = None) -> None:
    """Reject account/administration capabilities in one primitive call."""
    name = str(action or "").strip().lower().replace("-", "_")
    if name in FORBIDDEN_ACTIONS:
        raise ForbiddenAction(
            f"action {name!r} is forbidden: the runner never automates login, "
            "logout, device management or security settings"
        )
    if args:
        _assert_args_allowed(dict(args), step=name or "call")


def assert_scenario_allowed(spec: Any) -> None:
    """Validate a declarative scenario against the hard action/argument guards."""
    if not isinstance(spec, dict):
        raise ScenarioError("scenario spec must be an object")
    steps = spec.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ScenarioError("scenario needs a non-empty steps list")
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ScenarioError(f"scenario step {index} must be an object")
        action = step.get("action")
        if not isinstance(action, str) or not action:
            raise ScenarioError(f"scenario step {index} has no action")
        if action in SCENARIO_FORBIDDEN_ACTIONS:
            raise ForbiddenAction(
                "scenarios never delete product messages; use the dedicated "
                "full-wipe cleanup only under a separate owner instruction"
            )
        args = step.get("args") or {}
        if isinstance(args, dict) and action in {
            "click_inline_button",
        }:
            for key in ("button_text", "button_index"):
                value = args.get(key)
                if isinstance(value, str) and value.strip().startswith("$"):
                    raise ScenarioError(
                        "an inline-button selector may not be data-driven by a "
                        "scenario $ref; use a literal label"
                    )
        assert_action_allowed(action, args)


def classify_auth_failure(
    report: browser_auth.BrowserAuthReport,
    *,
    profile_was_persisted: bool,
) -> BrowserFailure | None:
    """Map a page auth report to the required failure taxonomy.

    ``profile_was_persisted`` is captured *before* the browser launches; it is
    the only signal that separates a never-set-up profile from a profile that
    lost its session.  Storage emptiness is never used for that decision.
    """
    if report.state == browser_auth.AUTHENTICATED:
        return None
    if report.state == browser_auth.SERVER_REVOKED:
        return BrowserFailure(
            reason=NOT_SIGNED_IN,
            detail=SERVER_REVOKED,
            state=report.state,
            profile_persistence=report.profile_persistence,
            next_action=browser_auth.NEXT_REAUTHORIZE_ACCOUNT,
        )
    if report.state == browser_auth.LOGIN_REQUIRED:
        reason = NOT_SIGNED_IN if profile_was_persisted else PROFILE_MISSING
        return BrowserFailure(
            reason=reason,
            detail=report.reason,
            state=report.state,
            profile_persistence=report.profile_persistence,
            next_action=report.next_action,
        )
    if report.state == browser_auth.SECURITY_NOTICE:
        return BrowserFailure(
            reason=SECURITY_NOTICE,
            detail="security_notice_not_logout",
            state=report.state,
            profile_persistence=report.profile_persistence,
            next_action=report.next_action,
        )
    return BrowserFailure(
        reason=UNKNOWN_STATE,
        detail=report.reason,
        state=report.state,
        profile_persistence=report.profile_persistence,
        next_action=report.next_action,
    )


def _exception_chain(exc: BaseException) -> list[BaseException]:
    """Return the exception plus explicit/implicit causes (bounded, acyclic)."""
    chain: list[BaseException] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen and len(chain) < 8:
        chain.append(current)
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return chain


def is_transport_exception(exc: BaseException) -> bool:
    """True for network/browser failures that are *not* a logout.

    The exception type and its cause chain (never its text) are inspected.
    Playwright raises its own ``Error``/``TimeoutError`` classes; a wrapper
    such as ``BrowserUnavailable`` must not hide the real cause.
    """
    for item in _exception_chain(exc):
        if isinstance(
            item,
            (asyncio.TimeoutError, TimeoutError, ConnectionError, OSError),
        ):
            return True
        module = type(item).__module__ or ""
        if module.startswith("playwright"):
            return True
    return False


def classify_transport_exception(
    exc: BaseException,
    *,
    phase: str,
    playwright_available: bool = True,
) -> BrowserFailure:
    """Map a transport exception to a precise, cause-honest reason code.

    The wrapper and its ``__cause__``/``__context__`` chain are inspected; only
    exception types and a bounded executable-missing signature are used.  A
    launch failure caused by a missing Chromium executable is
    ``chromium_missing`` even when ``BrowserSession`` wrapped it in a generic
    ``BrowserUnavailable``.  A genuine corrupt/locked profile remains
    ``profile_corrupted``.
    """
    chain = _exception_chain(exc)
    names = [type(item).__name__ for item in chain]
    texts = [str(item).lower() for item in chain]
    missing_executable = any(
        "executable" in text
        and (
            "doesn't exist" in text
            or "does not exist" in text
            or "not found" in text
            or "install" in text
        )
        for text in texts
    )
    if (
        not playwright_available
        or any(isinstance(item, ImportError) for item in chain)
        or missing_executable
    ):
        reason = CHROMIUM_MISSING
    elif any("TargetClosed" in name or "BrowserClosed" in name for name in names):
        reason = PAGE_CLOSED
    elif any(
        isinstance(item, (asyncio.TimeoutError, TimeoutError))
        for item in chain
    ) or any("Timeout" in name for name in names):
        reason = WEB_LOADING if phase == "navigate" else TRANSIENT_NETWORK
    elif any(isinstance(item, OSError) for item in chain):
        reason = TRANSIENT_NETWORK
    elif phase == "launch":
        reason = PROFILE_CORRUPTED
    else:
        reason = TRANSPORT_UNAVAILABLE
    return BrowserFailure(
        reason=reason,
        detail=names[0] if names else type(exc).__name__,
        state=TRANSPORT_UNAVAILABLE,
        profile_persistence="unknown",
        next_action=(
            "install_or_repair_playwright"
            if reason == CHROMIUM_MISSING
            else "retry_after_browser_recovers"
        ),
    )


__all__ = [
    "BrowserFailure",
    "CHAT_UNAVAILABLE",
    "CHROMIUM_MISSING",
    "DOM_CHANGED",
    "FORBIDDEN_ACTIONS",
    "FORBIDDEN_ARG_KEYS",
    "LOGIN_REQUIRED",
    "NOT_SIGNED_IN",
    "PAGE_CLOSED",
    "PROFILE_CORRUPTED",
    "PROFILE_MISSING",
    "RUNNER_STOPPED",
    "RUNNER_UNREACHABLE",
    "SCENARIO_FORBIDDEN_ACTIONS",
    "SECURITY_NOTICE",
    "SECURITY_NOTICE_PRESENT",
    "SERVER_REVOKED",
    "TRANSIENT_NETWORK",
    "TRANSPORT_UNAVAILABLE",
    "UNKNOWN_STATE",
    "UI_AUTOMATION_ERROR",
    "WEB_LOADING",
    "WRONG_ACCOUNT",
    "assert_action_allowed",
    "assert_allowed_chat",
    "assert_allowed_navigation",
    "assert_scenario_allowed",
    "classify_auth_failure",
    "classify_transport_exception",
    "allowed_chat_ids",
    "is_transport_exception",
]
