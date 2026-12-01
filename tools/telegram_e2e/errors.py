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


class WaitTimeout(TelegramE2EError):
    """No matching message arrived before the timeout."""


class ScenarioError(TelegramE2EError):
    """A declarative scenario is malformed or references an unknown action."""


class ChecksUnavailable(TelegramE2EError):
    """Read-only Adminbot correlation data is not available."""
