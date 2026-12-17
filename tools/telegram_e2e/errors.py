"""Typed errors for the permanent Telegram E2E harness.

Messages are deliberately free of credentials, session contents and message
payloads: callers may print them safely.
"""
from __future__ import annotations


class TelegramE2EError(Exception):
    """Base class for all harness errors."""


class TelethonUnavailable(TelegramE2EError):
    """Telethon is not installed in the active interpreter."""


class CredentialsMissing(TelegramE2EError):
    """TELEGRAM_API_ID / TELEGRAM_API_HASH are not configured."""


class NotAuthorized(TelegramE2EError):
    """The MTProto session exists but is not authorized as a user."""


class SessionRevoked(TelegramE2EError):
    """The MTProto session was revoked or is no longer usable."""


class FloodWaitExceeded(TelegramE2EError):
    """Telegram FloodWait is longer than the configured retry bound."""


class SafetyError(TelegramE2EError):
    """An action was refused because it targets something other than the
    canonical test chat or would touch messages not sent by the test account."""


class CleanupRefused(SafetyError):
    """Product messages are preserved unless a separate full-wipe is approved.

    Natural test requests, bot answers, photos, attachments, polls, votes and
    execution results stay in the canonical test chat so the owner can review
    the whole interaction sequence.  Only an explicit ``full_wipe`` operation,
    issued under a separate owner instruction, may delete them.
    """


class WaitTimeout(TelegramE2EError):
    """No matching message arrived before the timeout."""


class ScenarioError(TelegramE2EError):
    """A declarative scenario is malformed or references an unknown action."""


class ChecksUnavailable(TelegramE2EError):
    """Read-only Adminbot correlation data is not available."""


class TransportUnavailable(TelegramE2EError):
    """Neither transport could be opened; the message names the reasons only."""


class BrowserUnavailable(TelegramE2EError):
    """Playwright is missing, the CDP endpoint is unusable, or the browser
    could not be launched without losing the authenticated profile."""


class BrowserLaunchConfigError(TelegramE2EError):
    """The configured browser channel/executable is unusable.

    Raised before any launch so a typo cannot silently fall back to the
    bundled Playwright build.  ``reason`` is a fixed code
    (``unknown_channel``, ``executable_not_absolute``,
    ``executable_missing``); the message never echoes a raw path.
    """

    def __init__(self, message: str, *, reason: str = "invalid_launch"):
        super().__init__(message)
        self.reason = reason


class BrowserAttachConfigError(TelegramE2EError):
    """The attach-mode configuration is unusable.

    Raised before any connection so a non-loopback CDP endpoint or an unknown
    lifecycle mode cannot silently fall back to launching a browser.
    ``reason`` is a fixed code (``invalid_browser_mode``,
    ``non_loopback_cdp``, ``invalid_cdp_endpoint``).
    """

    def __init__(self, message: str, *, reason: str = "invalid_attach_config"):
        super().__init__(message)
        self.reason = reason


class BrowserAttachError(BrowserUnavailable):
    """The already-running browser cannot be attached to or used.

    ``reason`` is ``browser_not_running`` (no loopback CDP listener or no
    Telegram Web page) or ``foreign_origin`` (the endpoint exposes only pages
    outside ``https://web.telegram.org/a|k``).  ``next_action`` names the
    prepared shortcut so the operator/agent knows what to do; neither value
    contains a credential or a profile path.
    """

    def __init__(
        self,
        message: str,
        *,
        reason: str = "browser_not_running",
        next_action: str | None = None,
    ):
        super().__init__(message)
        self.reason = reason
        self.next_action = next_action or "start_the_prepared_adminbot_e2e_chrome_shortcut"


class BrowserAuthError(TelegramE2EError):
    """The Telegram Web page is not usable by an authorized account."""


class BrowserLoginRequired(BrowserAuthError):
    """Telegram Web shows a login/QR state and needs an interactive sign-in."""


class BrowserSessionRevoked(BrowserAuthError):
    """Telegram Web reported an explicit revoked/unregistered session."""


class BrowserChatMismatch(SafetyError):
    """The open Telegram Web chat is not the canonical test chat."""


class BrowserUiError(TelegramE2EError):
    """The expected Telegram Web control was absent (fail-closed, no guessing)."""


class PollRevoteNotAllowed(BrowserUiError):
    """The poll does not offer retracting or changing the current vote.

    Telegram Web only renders ``Retract Vote`` in the poll context menu when
    the poll allows revoting; a closed poll or a no-revote poll has no such
    control.  The runner reports a typed refusal instead of clicking a
    disabled option area and claiming a change.
    """

    reason = "revote_not_allowed"


class BrowserProfileMissing(BrowserAuthError):
    """No durable browser profile exists yet; the one-time sign-in is not done.

    This is deliberately distinct from :class:`BrowserNotSignedIn`: a fresh
    empty context is not a logged-out account, and it is never evidence of a
    server-side revocation.
    """


class BrowserNotSignedIn(BrowserAuthError):
    """The durable profile exists but Telegram Web shows a login screen."""


class BrowserTransportUnavailable(TelegramE2EError):
    """Playwright/browser/navigation is unavailable; this is not a logout."""


class BrowserIdentityMismatch(SafetyError):
    """The signed-in Telegram Web account is not the canonical test account.

    Only fixed reason codes and booleans are attached; the actual account id
    and username are never copied into the error message.
    """


class BrowserIdentityUnverified(BrowserAuthError):
    """The account identity could not be verified; sending is refused."""


class BrowserBotIdentityMismatch(SafetyError):
    """The target bot's numeric id contradicts the canonical Adminbot bot."""


class BrowserBotIdentityUnverified(BrowserAuthError):
    """The target bot's numeric id could not be verified; acting is refused."""


class BrowserTabConflict(TelegramE2EError):
    """More than one Telegram Web tab exists in the durable profile.

    This is a tab-state conflict, not a logout.  The runner reuses/deduplicates
    the canonical tab where possible and never starts a parallel login.
    """

    reason = "tab_conflict"
    next_action = "close_extra_telegram_web_tabs"


class BrowserProfileInUse(TelegramE2EError):
    """Another live process (viewer or gateway) owns the durable profile."""


class BrowserUnknownEffect(TelegramE2EError):
    """A mutating call ended with an unknown result.

    The caller must reconcile the visible/durable state before repeating it;
    the gateway does not automatically replay the side effect.
    """


class ForbiddenAction(SafetyError):
    """A scenario step would automate login/logout/device/security actions."""


class ForbiddenNavigation(SafetyError):
    """A navigation target is not the canonical Telegram Web chat."""


class ProtocolError(TelegramE2EError):
    """A gateway request is malformed or references an unknown operation.

    The message is safe to return to the caller: it names the offending field,
    never a credential or a path.
    """


class TransportRetired(TelegramE2EError):
    """A retired transport/login capability was requested.

    Telethon login is retired permanently in favour of the local Telegram Web
    runner.  The error is typed so a future agent cannot mistake it for a
    transient auth failure.
    """


class GatewayBusy(TelegramE2EError):
    """An exclusive scenario is already owned by another caller.

    ``details`` carries the holder label and remaining TTL, never the lock
    token of the current owner.
    """

    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message)
        self.details = dict(details or {})


class NetworkUnavailable(TelegramE2EError):
    """The Telegram transport could not be reached within the retry bound."""


class GatewayUnavailable(TelegramE2EError):
    """The local command could not reach the gateway process at all.

    ``reason`` is a fixed code (never a credential or path): ``endpoint_stale``
    means the published runner endpoint has no listener, while the default is
    ``runner_unreachable``.
    """

    def __init__(self, message: str, *, reason: str = "runner_unreachable"):
        super().__init__(message)
        self.reason = reason


class EmbeddedTabUnavailable(TelegramE2EError):
    """A UI-only operation needs the gateway browser, which is unavailable.

    The OpenCode embedded tab is usable only by the top-level session; a
    subagent must not pretend it can drive it.
    """
