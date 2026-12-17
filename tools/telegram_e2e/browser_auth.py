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
SECURITY_NOTICE = "security_notice"
UNKNOWN = "unknown"

# Browser lifecycle states.  They are deliberately distinct from the auth
# state: a tab conflict, a loading SPA, a lost CDP attachment and a genuine
# login screen are different facts and must never be flattened into "logout".
BROWSER_STARTING = "browser_starting"
PAGE_LOADING = "page_loading"
CONNECTION_LOST = "connection_lost"
TAB_CONFLICT = "tab_conflict"
ATTACHMENT_LOST = "attachment_lost"
AUTH_REQUIRED = "auth_required"
AUTHENTICATED_LIFECYCLE = AUTHENTICATED

LIFECYCLE_STATES: tuple[str, ...] = (
    BROWSER_STARTING,
    PAGE_LOADING,
    CONNECTION_LOST,
    TAB_CONFLICT,
    ATTACHMENT_LOST,
    AUTH_REQUIRED,
    AUTHENTICATED_LIFECYCLE,
)

NEXT_CLOSE_EXTRA_TABS = "close_extra_telegram_web_tabs"
NEXT_REATTACH = "start_or_reconnect_the_existing_browser"
NEXT_WAIT_PAGE = "wait_for_telegram_web_to_load"

AUTH_STATES: tuple[str, ...] = (
    AUTHENTICATED,
    LOGIN_REQUIRED,
    SERVER_REVOKED,
    SECURITY_NOTICE,
    UNKNOWN,
)

# Fixed next-action codes.  A report never invents free text that could carry
# page content, and callers can branch on a stable value.
NEXT_READY = "ready"
NEXT_INTERACTIVE_LOGIN = "interactive_login_required"
NEXT_REAUTHORIZE_PERSISTED = "reauthorize_persisted_profile_without_wipe"
NEXT_VERIFY_TAB = "verify_attached_tab_or_interactive_login"
NEXT_REAUTHORIZE_ACCOUNT = "reauthorize_test_account"
NEXT_DISMISS_SECURITY_NOTICE = "dismiss_security_notice_and_verify_composer"
NEXT_INSPECT = "inspect_page"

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

# Telegram's "new login" security notice is informational: the account is still
# signed in.  It must never be interpreted as a logout or an auth failure.
SECURITY_NOTICE_MARKERS: tuple[str, ...] = (
    "someone just got access to your messages",
    "someone got access to your messages",
    "new login",
    "new device logged in",
    "someone logged in",
    "получил доступ к вашим сообщениям",
    "кто-то получил доступ",
    "новое устройство",
    "выполнен вход с нового устройства",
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
    # Numeric Telegram Web peer id parsed from a valid ``#<digits>`` fragment.
    # Other fragment/query content is never copied here.
    peer_id: int | None = None
    # The page itself says another login/tab owns the session
    # ("Many logins. So conflict.", "[Inactive]").  This is a tab conflict,
    # never proof that the account was logged out.
    tab_conflict: bool = False


@dataclass(frozen=True)
class BrowserAuthReport:
    state: str
    reason: str
    ui_variant: str
    profile_persistence: str
    storage_present: bool | None
    chat_title_present: bool
    security_notice: bool = False
    next_action: str = NEXT_INSPECT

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
            "security_notice": self.security_notice,
            "next_action": self.next_action,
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
    """Map a sanitized page snapshot to an honest auth state.

    ``login_required`` is only reported for a real QR code or login form, never
    for page emptiness.  A visible chat header or composer is positive evidence
    of an authenticated session.  A Telegram security notice is informational
    and never treated as a logout.
    """
    combined = tuple(state.notices) + tuple(state.console_lines)
    security_notice = _contains_notice(combined, SECURITY_NOTICE_MARKERS)
    logout_notice = _contains_notice(combined, LOGOUT_NOTICE_MARKERS)

    marker = _contains_any(combined, REVOCATION_MARKERS)
    if marker is not None:
        return BrowserAuthReport(
            state=SERVER_REVOKED,
            reason=f"explicit_{marker.lower()}",
            ui_variant=state.ui_variant,
            profile_persistence=state.profile_persistence,
            storage_present=state.storage_present,
            chat_title_present=bool(state.chat_title),
            security_notice=security_notice,
            next_action=NEXT_REAUTHORIZE_ACCOUNT,
        )

    if state.has_composer or (
        state.chat_title
        and not (state.has_qr or state.has_login_form)
        # A "you have logged out" notice contradicts a merely-visible chat
        # header (e.g. a stale frame); do not call that authenticated.  A
        # visible composer is stronger positive evidence and is kept above.
        and not logout_notice
    ):
        # Positive page evidence: the composer is loaded or a real chat header
        # is visible.  A missing composer on its own is not a login screen.
        reason = "composer_visible" if state.has_composer else "chat_visible"
        if security_notice:
            reason += "+security_notice"
        return BrowserAuthReport(
            state=AUTHENTICATED,
            reason=reason,
            ui_variant=state.ui_variant,
            profile_persistence=state.profile_persistence,
            storage_present=state.storage_present,
            chat_title_present=bool(state.chat_title),
            security_notice=security_notice,
            next_action=NEXT_READY,
        )

    if state.has_qr or state.has_login_form:
        # The durable-profile signal decides the reason.  Storage emptiness is
        # not evidence: a populated profile can lose its session and share
        # storage; treating that as "fresh" is the misattribution we must
        # avoid.
        if state.profile_persistence == FRESH_CONTEXT:
            reason = "fresh_context_login_required"
            next_action = NEXT_INTERACTIVE_LOGIN
        elif state.profile_persistence == PERSISTED_PROFILE:
            # A populated profile that lost its session is suspicious, but the
            # page alone cannot prove a server-side revocation.
            reason = "persisted_profile_login_required"
            next_action = NEXT_REAUTHORIZE_PERSISTED
        else:
            # CDP attach: the profile is not ours, so neither claim is safe.
            reason = "login_required"
            next_action = NEXT_VERIFY_TAB
        if logout_notice:
            reason += "+logged_out_notice"
        if security_notice:
            reason += "+security_notice"
        return BrowserAuthReport(
            state=LOGIN_REQUIRED,
            reason=reason,
            ui_variant=state.ui_variant,
            profile_persistence=state.profile_persistence,
            storage_present=state.storage_present,
            chat_title_present=bool(state.chat_title),
            security_notice=security_notice,
            next_action=next_action,
        )

    if security_notice:
        # The page shows only a security notice: not a login screen, not proof
        # of revocation.  Ask the caller to dismiss it and re-verify the
        # composer instead of declaring the session logged out.
        return BrowserAuthReport(
            state=SECURITY_NOTICE,
            reason="security_notice_not_logout",
            ui_variant=state.ui_variant,
            profile_persistence=state.profile_persistence,
            storage_present=state.storage_present,
            chat_title_present=bool(state.chat_title),
            security_notice=True,
            next_action=NEXT_DISMISS_SECURITY_NOTICE,
        )

    return BrowserAuthReport(
        state=UNKNOWN,
        reason="unrecognized_page",
        ui_variant=state.ui_variant,
        profile_persistence=state.profile_persistence,
        storage_present=state.storage_present,
        chat_title_present=bool(state.chat_title),
        security_notice=False,
        next_action=NEXT_INSPECT,
    )
