"""Attach-mode configuration for the Telegram Web runner.

The browser must sometimes outlive the gateway process tree.  A browser started
by ``explorer.exe`` (the prepared shortcut) or by Task Scheduler inherits the
interactive user's VPN/tunnelling profile, while the same executable started by
Python/PowerShell may inherit the agent's routing instead.  The runner therefore
supports two lifecycle modes:

``launch`` (default)
    The gateway starts the durable profile itself, exactly as before.

``attach``
    The gateway never starts a browser.  It connects to an already-running
    Chrome over a **loopback-only** Chrome DevTools Protocol endpoint
    (``ADMINBOT_E2E_CDP``, default ``http://127.0.0.1:9222``), selects the
    Telegram Web page and keeps using its normal allowlisted IPC.

This module is pure: no Playwright import, no network, no filesystem writes.  It
raises typed errors so a bad mode/endpoint fails at startup instead of silently
falling back to a launch.
"""
from __future__ import annotations

import os
from urllib.parse import urlsplit

from tools.telegram_e2e.errors import BrowserAttachConfigError

MODE_ENV = "ADMINBOT_E2E_BROWSER_MODE"
CDP_ENV = "ADMINBOT_E2E_CDP"
MODE_LAUNCH = "launch"
MODE_ATTACH = "attach"
BROWSER_MODES: tuple[str, ...] = (MODE_LAUNCH, MODE_ATTACH)
DEFAULT_ATTACH_CDP = "http://127.0.0.1:9222"
LOOPBACK_CDP_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
ALLOWED_CDP_SCHEMES = frozenset({"http", "https", "ws", "wss"})
WEB_HOST = "web.telegram.org"

# Typed reason codes (stable vocabulary; callers branch on values, not prose).
BROWSER_NOT_RUNNING = "browser_not_running"
FOREIGN_ORIGIN = "foreign_origin"
INVALID_BROWSER_MODE = "invalid_browser_mode"
NON_LOOPBACK_CDP = "non_loopback_cdp"
INVALID_CDP_ENDPOINT = "invalid_cdp_endpoint"

# Fixed next-action codes.  They name the exact prepared mechanism without
# echoing a profile path or a credential.
NEXT_START_SHORTCUT = "start_the_prepared_adminbot_e2e_chrome_shortcut"
SHORTCUT_HINT = (
    r"start %LOCALAPPDATA%\AdminbotE2E\config\Adminbot E2E Chrome.lnk "
    "(or the matching Task Scheduler job) and retry"
)


def resolve_browser_mode(raw: str | None = None) -> str:
    """Return ``launch`` (default) or ``attach``; anything else is typed."""
    value = raw if raw is not None else os.getenv(MODE_ENV, "")
    text = str(value).strip().lower() if value is not None else ""
    if not text:
        return MODE_LAUNCH
    if text not in BROWSER_MODES:
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_BROWSER_MODE must be 'launch' or 'attach'",
            reason=INVALID_BROWSER_MODE,
        )
    return text


def validate_attach_cdp(raw: str | None = None) -> str:
    """Validate and normalize a loopback-only CDP endpoint.

    A non-loopback host, credentials, a query/fragment or a non-root path is a
    typed :class:`BrowserAttachConfigError`: CDP must never be exposed beyond
    the local machine, and the gateway never proxies it.
    """
    value = raw if raw is not None else os.getenv(CDP_ENV, "")
    text = str(value).strip() if value is not None else ""
    if not text:
        text = DEFAULT_ATTACH_CDP
    if "://" not in text:
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_CDP must be a CDP URL such as "
            f"{DEFAULT_ATTACH_CDP}",
            reason=INVALID_CDP_ENDPOINT,
        )
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        # A malformed IPv6 literal (for example ``http://[::1:9222``) raises a
        # raw ValueError inside urllib; it must stay a typed startup error.
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_CDP is not a valid URL",
            reason=INVALID_CDP_ENDPOINT,
        ) from exc
    scheme = (parts.scheme or "").lower()
    if scheme not in ALLOWED_CDP_SCHEMES:
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_CDP must use http(s) or ws(s)",
            reason=INVALID_CDP_ENDPOINT,
        )
    host = (parts.hostname or "").lower()
    if not host:
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_CDP needs a loopback host",
            reason=INVALID_CDP_ENDPOINT,
        )
    if host not in LOOPBACK_CDP_HOSTS:
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_CDP must be a loopback endpoint "
            "(127.0.0.1, ::1 or localhost); CDP is never exposed to the "
            "network",
            reason=NON_LOOPBACK_CDP,
        )
    if parts.username or parts.password:
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_CDP must not carry credentials",
            reason=INVALID_CDP_ENDPOINT,
        )
    if parts.query or parts.fragment:
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_CDP must not carry a query or fragment",
            reason=INVALID_CDP_ENDPOINT,
        )
    if (parts.path or "/") not in {"", "/"}:
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_CDP must point at the DevTools root",
            reason=INVALID_CDP_ENDPOINT,
        )
    try:
        port = parts.port
    except ValueError as exc:
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_CDP must include a numeric port in 1..65535",
            reason=INVALID_CDP_ENDPOINT,
        ) from exc
    if port is None:
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_CDP must include an explicit port such as "
            f"{DEFAULT_ATTACH_CDP}",
            reason=INVALID_CDP_ENDPOINT,
        )
    if not 1 <= port <= 65535:
        raise BrowserAttachConfigError(
            "ADMINBOT_E2E_CDP port must be in 1..65535",
            reason=INVALID_CDP_ENDPOINT,
        )
    return text


def is_telegram_web_surface(url: str | None) -> bool:
    """True only for a Telegram Web ``/a`` or ``/k`` page.

    A numeric chat fragment (the canonical deep link) is accepted; any other
    host, scheme, path or fragment is not.  Used when selecting the attached
    page so an unrelated tab is never mistaken for Telegram Web.
    """
    if not url:
        return False
    try:
        parts = urlsplit(str(url).strip())
    except ValueError:
        return False
    if (parts.scheme or "").lower() != "https":
        return False
    if (parts.hostname or "").lower() != WEB_HOST:
        return False
    if parts.username or parts.password or parts.port:
        return False
    if (parts.path or "/").rstrip("/") not in {"/a", "/k"}:
        return False
    body = (parts.fragment or "").lstrip("#")
    if body.startswith("-"):
        body = body[1:]
    return not body or body.isdigit()


__all__ = [
    "BROWSER_MODES",
    "BROWSER_NOT_RUNNING",
    "CDP_ENV",
    "DEFAULT_ATTACH_CDP",
    "FOREIGN_ORIGIN",
    "INVALID_BROWSER_MODE",
    "INVALID_CDP_ENDPOINT",
    "LOOPBACK_CDP_HOSTS",
    "MODE_ATTACH",
    "MODE_ENV",
    "MODE_LAUNCH",
    "NEXT_START_SHORTCUT",
    "NON_LOOPBACK_CDP",
    "SHORTCUT_HINT",
    "is_telegram_web_surface",
    "resolve_browser_mode",
    "validate_attach_cdp",
]
