"""Telegram Web authentication diagnostics.

The browser transport must never claim more than the page shows:

* ``authenticated`` — the message composer is visible, so a user session is
  loaded.
* ``login_required`` — a QR code or login form is visible.  This is not proof
  of server-side revocation: a brand-new empty browser context shows exactly
  the same screen.  ``profile_persistence`` records whether the context looked
  fresh or already contained data, and ``reason`` keeps the two apart.
* ``server_revoked`` — only when the page/console explicitly reports a
  revoked or unregistered session marker.

Reports contain booleans and fixed reason codes only.  Cookies, storage
values, tokens, phone numbers and session paths are never read into a report,
so the diagnostic is safe to print in a log or an LLM context.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

AUTHENTICATED = "authenticated"
LOGIN_REQUIRED = "login_required"
SERVER_REVOKED = "server_revoked"
UNKNOWN = "unknown"

AUTH_STATES: tuple[str, ...] = (
    AUTHENTICATED,
    LOGIN_REQUIRED,
    SERVER_REVOKED,
    UNKNOWN,
)

# Explicit server-side session markers.  Matched case-sensitively because
# Telegram/MTProto error codes are upper-case and a normal chat message could
# otherwise produce a false positive.
REVOCATION_MARKERS: tuple[str, ...] = (
    "AUTH_KEY_UNREGISTERED",
    "AUTH_KEY_DUPLICATED",
    "SESSION_REVOKED",
    "SESSION_EXPIRED",
    "USER_DEACTIVATED_BAN",
    "USER_DEACTIVATED",
)

# Logout notices are localized; they are a heuristic and are reported as
# ``logged_out_notice`` rather than claimed as proof of revocation alone.
LOGOUT_NOTICE_MARKERS: tuple[str, ...] = (
    "you have logged out",
    "you were logged out",
    "session was terminated",
    "вы вышли из аккаунта",
    "выполнен выход из аккаунта",
    "сессия завершена",
)

FRESH_CONTEXT = "fresh"
PERSISTED_PROFILE = "persisted"
PROFILE_UNKNOWN = "unknown"


@dataclass(frozen=True)
class PageState:
    """Sanitized snapshot of the Telegram Web page.

    ``notices`` and ``console_lines`` are raw page text used locally for the
    classification only; they are never copied into :class:`BrowserAuthReport`.
    """

    url: str = ""
    has_composer: bool = False
    has_qr: bool = False
    has_login_form: bool = False
    chat_title: str | None = None
    ui_variant: str = PROFILE_UNKNOWN
    notices: tuple[str, ...] = ()
    console_lines: tuple[str, ...] = ()
    storage_present: bool | None = None
    profile_persistence: str = PROFILE_UNKNOWN


@dataclass(frozen=True)
class BrowserAuthReport:
    state: str
    reason: str
    ui_variant: str
    profile_persistence: str
    storage_present: bool | None
    chat_title_present: bool

    @property
    def authenticated(self) -> bool:
        return self.state == AUTHENTICATED

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "reason": self.reason,
            "ui_variant": self.ui_variant,
            "profile_persistence": self.profile_persistence,
            "storage_present": self.storage_present,
            "chat_title_present": self.chat_title_present,
        }


def _contains_any(lines: Iterable[str], markers: Iterable[str]) -> str | None:
    for line in lines:
        if not isinstance(line, str):
            continue
        for marker in markers:
            if marker in line:
                return marker
    return None


def _contains_notice(lines: Iterable[str], markers: Iterable[str]) -> bool:
    lowered = [line.casefold() for line in lines if isinstance(line, str)]
    return any(marker in line for line in lowered for marker in markers)


def classify_auth(state: PageState) -> BrowserAuthReport:
    """Map a sanitized page snapshot to one of the three honest states."""
    combined = tuple(state.notices) + tuple(state.console_lines)

    marker = _contains_any(combined, REVOCATION_MARKERS)
    if marker is not None:
        return BrowserAuthReport(
            state=SERVER_REVOKED,
            reason=f"explicit_{marker.lower()}",
            ui_variant=state.ui_variant,
            profile_persistence=state.profile_persistence,
            storage_present=state.storage_present,
            chat_title_present=bool(state.chat_title),
        )

    if state.has_composer:
        return BrowserAuthReport(
            state=AUTHENTICATED,
            reason="composer_visible",
            ui_variant=state.ui_variant,
            profile_persistence=state.profile_persistence,
            storage_present=state.storage_present,
            chat_title_present=bool(state.chat_title),
        )

    if state.has_qr or state.has_login_form:
        # The durable-profile signal decides the reason.  Storage emptiness is
        # not evidence: a populated profile can lose its session and share
        # storage; treating that as "fresh" is the misattribution we must
        # avoid.
        if state.profile_persistence == FRESH_CONTEXT:
            reason = "fresh_context_login_required"
        elif state.profile_persistence == PERSISTED_PROFILE:
            # A populated profile that lost its session is suspicious, but the
            # page alone cannot prove a server-side revocation.
            reason = "persisted_profile_login_required"
        else:
            # CDP attach: the profile is not ours, so neither claim is safe.
            reason = "login_required"
        if _contains_notice(combined, LOGOUT_NOTICE_MARKERS):
            reason += "+logged_out_notice"
        return BrowserAuthReport(
            state=LOGIN_REQUIRED,
            reason=reason,
            ui_variant=state.ui_variant,
            profile_persistence=state.profile_persistence,
            storage_present=state.storage_present,
            chat_title_present=bool(state.chat_title),
        )

    return BrowserAuthReport(
        state=UNKNOWN,
        reason="unrecognized_page",
        ui_variant=state.ui_variant,
        profile_persistence=state.profile_persistence,
        storage_present=state.storage_present,
        chat_title_present=bool(state.chat_title),
    )
