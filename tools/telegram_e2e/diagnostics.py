"""Honest transport diagnosis for the permanent Telegram E2E harness.

The harness is executed in several roles with different reach:

* top-level OpenCode session — can drive the already-authenticated embedded
  Telegram Web tab through its browser MCP tooling;
* subagent (Builder/Reviewer/DevOps) — *does* receive its own ``browse``,
  Playwright and browser-use tools, but they are separate sessions:
  ``browse.status()`` reports ``connected=true`` with ``browse.tabs`` empty, and
  the Playwright MCP uses its own pipe-bound profile. The owner's authenticated
  OpenCode embedded tab is therefore not exposed to a subagent. That is a
  tab-visibility limitation, not an absence of browser tooling;
* plain tool venv — Telethon over MTProto and/or the durable Playwright
  profile.

Transport order is fixed and explicit:

1. an authorized MTProto session;
2. the durable saved browser session (CDP attach or persistent profile);
3. embedded-tab guidance for the top-level session.

An aggregate diagnosis never says ``login_required`` when the durable profile
or an existing authenticated tab might still be usable.  It reports the precise
state per transport and the correct next action.  Nothing here logs in, resets,
clears or deletes a profile/session.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tools.telegram_e2e import browser_auth

# Telethon probe states.
TELE_READY = "authorized"
TELE_NOT_AUTHORIZED = "not_authorized"
TELE_SESSION_MISSING = "session_missing"
TELE_REVOKED = "revoked"
TELE_UNAVAILABLE = "unavailable"
TELE_CREDENTIALS_MISSING = "credentials_missing"
TELE_NOT_CHECKED = "not_checked"
TELE_RETIRED = "retired"

# Browser probe states (``authenticated``/``login_required``/``server_revoked``/
# ``security_notice``/``unknown`` come from :mod:`browser_auth`).
BROWSER_READY = browser_auth.AUTHENTICATED
BROWSER_NOT_CHECKED = "not_checked"
BROWSER_UNAVAILABLE = "unavailable"

# Recommended transports / next actions.
USE_TELETHON = "use_telethon"
USE_BROWSER = "use_browser"
START_BROWSER_RUNNER = "start_browser_runner"
EMBEDDED_TAB_TOP_LEVEL_ONLY = "embedded_tab_top_level_only"
REAUTHORIZE_ACCOUNT = "reauthorize_test_account"
FIX_CREDENTIALS = "configure_telethon_credentials"
DISMISS_SECURITY_NOTICE = "dismiss_security_notice_and_verify_composer"
INTERACTIVE_LOGIN = "interactive_login_required"

EMBEDDED_TAB_GUIDANCE = (
    "An authenticated Telegram Web tab in the OpenCode embedded browser "
    "(canonical chat «Тестовая») is exposed only to the top-level session. A "
    "subagent does receive browse/Playwright/browser-use tools, but they are "
    "separate sessions: browse.status() shows connected=true while browse.tabs "
    "is empty, and the Playwright MCP uses its own pipe-bound profile, so the "
    "owner's embedded tab is top-level only. This is a tab-visibility "
    "limitation, not an absent browser tool: a subagent must still run the "
    "browser check it has. Do not reset, clear or delete any browser profile. "
    "Use one tab exclusively at a time and re-check the canonical chat before "
    "every action."
)


@dataclass(frozen=True)
class Diagnosis:
    """Compact, safe-to-log transport diagnosis."""

    recommended_transport: str
    next_action: str
    telethon_state: str
    browser_state: str
    browser_reason: str
    embedded_tab_top_level_only: bool
    message: str
    security_notice: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "recommended_transport": self.recommended_transport,
            "next_action": self.next_action,
            "telethon_state": self.telethon_state,
            "browser_state": self.browser_state,
            "browser_reason": self.browser_reason,
            "embedded_tab_top_level_only": self.embedded_tab_top_level_only,
            "security_notice": self.security_notice,
            "message": self.message,
        }


def plan_diagnosis(
    *,
    telethon_state: str,
    browser_state: str,
    browser_reason: str = "",
    security_notice: bool = False,
) -> Diagnosis:
    """Recommend the honest next transport from two independent probes.

    ``plan_diagnosis`` is a pure function so the selector is fully testable
    with fakes.  It never claims a server-side revocation that no probe
    reported, and never treats a login screen or a security notice as proof
    that every session is gone.
    """
    telethon_state = str(telethon_state)
    browser_state = str(browser_state)
    browser_reason = str(browser_reason or "")

    if telethon_state == TELE_RETIRED:
        if browser_state == BROWSER_READY:
            return Diagnosis(
                recommended_transport=USE_BROWSER,
                next_action=browser_auth.NEXT_READY,
                telethon_state=telethon_state,
                browser_state=browser_state,
                browser_reason=browser_reason,
                embedded_tab_top_level_only=False,
                security_notice=security_notice,
                message=(
                    "The durable Telegram Web runner is authenticated; use it. "
                    "Telethon is retired and is never a fallback."
                ),
            )
        if browser_state == browser_auth.SERVER_REVOKED:
            return Diagnosis(
                recommended_transport=REAUTHORIZE_ACCOUNT,
                next_action=browser_auth.NEXT_REAUTHORIZE_ACCOUNT,
                telethon_state=telethon_state,
                browser_state=browser_state,
                browser_reason=browser_reason,
                embedded_tab_top_level_only=False,
                security_notice=security_notice,
                message=(
                    "Telegram Web reported an explicit revoked session. Sign "
                    "in manually once in the visible runner. Telethon is retired."
                ),
            )
        return Diagnosis(
            recommended_transport=START_BROWSER_RUNNER,
            next_action=START_BROWSER_RUNNER,
            telethon_state=telethon_state,
            browser_state=browser_state,
            browser_reason=browser_reason,
            embedded_tab_top_level_only=False,
            security_notice=security_notice,
            message=(
                "Start the local Telegram Web runner and sign in manually once "
                "in its visible window. Telethon login is retired and is never "
                "a fallback."
            ),
        )

    if telethon_state == TELE_READY:
        return Diagnosis(
            recommended_transport=USE_TELETHON,
            next_action=browser_auth.NEXT_READY,
            telethon_state=telethon_state,
            browser_state=browser_state,
            browser_reason=browser_reason,
            embedded_tab_top_level_only=False,
            security_notice=security_notice,
            message=(
                "The MTProto session is authorized; use the telethon "
                "transport. The browser path is not needed."
            ),
        )

    if browser_state == BROWSER_READY:
        return Diagnosis(
            recommended_transport=USE_BROWSER,
            next_action=browser_auth.NEXT_READY,
            telethon_state=telethon_state,
            browser_state=browser_state,
            browser_reason=browser_reason,
            embedded_tab_top_level_only=False,
            security_notice=security_notice,
            message=(
                "An automated browser session is authenticated; use the "
                "browser transport (CDP attach or the durable profile)."
            ),
        )

    if telethon_state == TELE_REVOKED:
        return Diagnosis(
            recommended_transport=REAUTHORIZE_ACCOUNT,
            next_action=browser_auth.NEXT_REAUTHORIZE_ACCOUNT,
            telethon_state=telethon_state,
            browser_state=browser_state,
            browser_reason=browser_reason,
            embedded_tab_top_level_only=False,
            security_notice=security_notice,
            message=(
                "The Telethon session is revoked or unregistered. Re-authorize "
                "the dedicated test account (a one-time owner action) without "
                "terminating other sessions or changing security settings. This "
                "is not inferred from a browser login screen."
            ),
        )

    if telethon_state == TELE_CREDENTIALS_MISSING:
        return Diagnosis(
            recommended_transport=FIX_CREDENTIALS,
            next_action=FIX_CREDENTIALS,
            telethon_state=telethon_state,
            browser_state=browser_state,
            browser_reason=browser_reason,
            embedded_tab_top_level_only=True,
            security_notice=security_notice,
            message=(
                "Telethon credentials (TELEGRAM_API_ID/TELEGRAM_API_HASH) are "
                "not configured for the harness. Configure them in the tool or "
                "gateway environment. The authenticated embedded tab remains "
                "top-level only."
            ),
        )

    if browser_state == browser_auth.SERVER_REVOKED:
        return Diagnosis(
            recommended_transport=REAUTHORIZE_ACCOUNT,
            next_action=browser_auth.NEXT_REAUTHORIZE_ACCOUNT,
            telethon_state=telethon_state,
            browser_state=browser_state,
            browser_reason=browser_reason,
            embedded_tab_top_level_only=False,
            security_notice=security_notice,
            message=(
                "Telegram Web reported an explicit revoked/unregistered "
                "session marker. Re-authorize the dedicated test account; this "
                "is not inferred from a login screen or a security notice."
            ),
        )

    if browser_state == browser_auth.SECURITY_NOTICE:
        # A new-login notice is informational: the account can still be signed
        # in.  Ask for verification instead of declaring login_required.
        return Diagnosis(
            recommended_transport=EMBEDDED_TAB_TOP_LEVEL_ONLY,
            next_action=DISMISS_SECURITY_NOTICE,
            telethon_state=telethon_state,
            browser_state=browser_state,
            browser_reason=browser_reason,
            embedded_tab_top_level_only=True,
            security_notice=True,
            message=(
                "The page shows a Telegram security notice, not a logout. "
                "Dismiss it and verify the composer/visible chat before "
                "declaring an auth failure. " + EMBEDDED_TAB_GUIDANCE
            ),
        )

    # Neither automated transport is usable.  Detail is preserved, but the
    # aggregate recommendation is the embedded tab (top-level only) rather than
    # a misleading bare ``login_required``.
    message = EMBEDDED_TAB_GUIDANCE
    if browser_state == browser_auth.LOGIN_REQUIRED:
        if browser_reason.startswith("fresh_context_login_required"):
            message += (
                " The durable profile is a fresh, empty context: it needs an "
                "interactive sign-in, and its login screen says nothing about "
                "the embedded tab."
            )
        elif browser_reason.startswith("persisted_profile_login_required"):
            message += (
                " The durable profile lost its session; re-authorize it "
                "interactively without wiping the profile. Its login screen "
                "does not prove server-side revocation."
            )
        else:
            message += (
                " The attached/durable browser shows a login screen; verify "
                "the attached tab before attempting an interactive sign-in."
            )
    if telethon_state in {TELE_NOT_AUTHORIZED, TELE_SESSION_MISSING}:
        message += (
            " The Telethon session is not authorized; do not convert or reuse "
            "the browser profile as an MTProto session."
        )
    if telethon_state == TELE_CREDENTIALS_MISSING:
        message += (
            " Telethon credentials (TELEGRAM_API_ID/TELEGRAM_API_HASH) are not "
            "configured."
        )
    if security_notice:
        message += " A security notice is not a logout."

    return Diagnosis(
        recommended_transport=EMBEDDED_TAB_TOP_LEVEL_ONLY,
        next_action=EMBEDDED_TAB_TOP_LEVEL_ONLY,
        telethon_state=telethon_state,
        browser_state=browser_state,
        browser_reason=browser_reason,
        embedded_tab_top_level_only=True,
        security_notice=security_notice,
        message=message,
    )
