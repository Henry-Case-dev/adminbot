"""Account identity for the durable Telegram Web runner.

Telegram Web does not expose the account id in the visible chat DOM, but its
own persisted global state does.  The runner reads only two local-storage
containers (Web K ``user_auth`` and Web A ``tt-global-state``) and extracts the
current user id/username; it never reads messages, login codes, passwords,
cookies or session tokens.

Identity is checked before every mutating operation.  A mismatch refuses the
action (:class:`BrowserIdentityMismatch`); an unreadable identity also refuses
it (:class:`BrowserIdentityUnverified`) instead of assuming the right account.

Reports contain fixed reason codes and booleans only.  The actual id/username
is never copied into a result, a log line or an error message.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tools.telegram_e2e.errors import (
    BrowserIdentityMismatch,
    BrowserIdentityUnverified,
)

# Canonical active test account (owner decision, final architecture).
EXPECTED_USER_ID = 9191771888
EXPECTED_USERNAME = "LightNight35"

SOURCE_USER_AUTH = "user_auth"
SOURCE_GLOBAL_STATE = "tt-global-state"
SOURCE_NONE = "none"

VERIFIED = "verified"
VERIFIED_USERNAME_SECONDARY = "verified_username_secondary"
MISMATCH = "mismatch"
UNVERIFIED = "unverified"

# Only the account containers are read; the returned object has exactly three
# scalar fields, so no storage value can leak through this probe.
IDENTITY_JS = """
() => {
  const out = {userId: null, username: null, source: 'none'};
  const asId = (value) => {
    const number = Number(value);
    return Number.isSafeInteger(number) && number > 0 ? number : null;
  };
  const asName = (value) => {
    if (typeof value !== 'string') return null;
    const text = value.trim().replace(/^@/, '');
    return text && text.length <= 64 ? text : null;
  };
  const merge = (id, name, source) => {
    if (out.userId === null && id !== null) {
      out.userId = id;
      out.source = source;
    }
    if (out.username === null && name) out.username = name;
  };
  try {
    const raw = localStorage.getItem('user_auth');
    if (raw) {
      const state = JSON.parse(raw);
      if (state && typeof state === 'object') {
        merge(asId(state.id ?? state.userId), asName(state.username), 'user_auth');
      }
    }
  } catch (error) {}
  try {
    const raw = localStorage.getItem('tt-global-state');
    if (raw) {
      const state = JSON.parse(raw);
      if (state && typeof state === 'object') {
        const id = asId(
          state.currentUserId
          ?? (state.authState && (
            state.authState.userId
            ?? (state.authState.user && state.authState.user.id)
          ))
        );
        let name = asName(state.currentUser && state.currentUser.username);
        if (!name && id !== null && state.users && state.users.byId
            && state.users.byId[id]) {
          name = asName(state.users.byId[id].username);
        }
        merge(id, name, 'tt-global-state');
      }
    }
  } catch (error) {}
  return out;
}
"""


@dataclass(frozen=True)
class WebIdentity:
    """Sanitized identity read from Telegram Web's own persisted state."""

    user_id: int | None
    username: str | None
    source: str

    @property
    def present(self) -> bool:
        return self.user_id is not None or self.username is not None


@dataclass(frozen=True)
class IdentityVerdict:
    """Comparison of the signed-in account with the canonical test account."""

    verified: bool
    reason: str
    source: str
    user_id_present: bool
    user_id_matches: bool | None
    username_present: bool
    username_matches: bool | None
    expected_user_id: int = EXPECTED_USER_ID

    def as_dict(self) -> dict[str, Any]:
        # No actual id or username: the runner's diagnostics stay free of
        # account material and can be pasted into a report.
        return {
            "verified": self.verified,
            "reason": self.reason,
            "source": self.source,
            "expected_user_id": self.expected_user_id,
            "user_id_present": self.user_id_present,
            "user_id_matches": self.user_id_matches,
            "username_present": self.username_present,
            "username_matches": self.username_matches,
        }


def _as_user_id(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value <= 0 or value > 2**63 - 1:
        return None
    return value


def _as_username(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip().lstrip("@")
    if not text or len(text) > 64 or any(char.isspace() for char in text):
        return None
    return text


def parse_identity_payload(payload: Any) -> WebIdentity:
    """Normalize a raw page probe without trusting extra fields."""
    if not isinstance(payload, dict):
        return WebIdentity(None, None, SOURCE_NONE)
    source = payload.get("source")
    if source not in {SOURCE_USER_AUTH, SOURCE_GLOBAL_STATE}:
        source = SOURCE_NONE
    return WebIdentity(
        user_id=_as_user_id(payload.get("userId")),
        username=_as_username(payload.get("username")),
        source=source,
    )


def compare_identity(
    identity: WebIdentity,
    *,
    expected_user_id: int = EXPECTED_USER_ID,
    expected_username: str | None = EXPECTED_USERNAME,
) -> IdentityVerdict:
    """Compare a read identity with the canonical test account.

    The numeric id is authoritative.  The username is a secondary consistency
    check: a contradiction is a mismatch, but a missing username is not a
    failure when the id matches.  An unknown id is never treated as verified,
    even if the username matches.
    """
    id_matches: bool | None = None
    if identity.user_id is not None:
        id_matches = identity.user_id == int(expected_user_id)
    username_matches: bool | None = None
    if identity.username is not None and expected_username:
        username_matches = (
            identity.username.casefold() == expected_username.casefold()
        )

    if id_matches is False or username_matches is False:
        return IdentityVerdict(
            verified=False,
            reason=MISMATCH,
            source=identity.source,
            user_id_present=identity.user_id is not None,
            user_id_matches=id_matches,
            username_present=identity.username is not None,
            username_matches=username_matches,
        )
    if id_matches is True:
        return IdentityVerdict(
            verified=True,
            reason=VERIFIED,
            source=identity.source,
            user_id_present=True,
            user_id_matches=True,
            username_present=identity.username is not None,
            username_matches=username_matches,
        )
    reason = (
        VERIFIED_USERNAME_SECONDARY
        if username_matches is True
        else UNVERIFIED
    )
    return IdentityVerdict(
        verified=False,
        reason=reason,
        source=identity.source,
        user_id_present=identity.user_id is not None,
        user_id_matches=id_matches,
        username_present=identity.username is not None,
        username_matches=username_matches,
    )


def require_verified(verdict: IdentityVerdict) -> None:
    """Raise a typed, secret-free error unless the account matches exactly."""
    if verdict.verified:
        return
    if verdict.reason == MISMATCH:
        raise BrowserIdentityMismatch(
            "the signed-in Telegram Web account does not match the canonical "
            "test account; sending is refused"
        )
    raise BrowserIdentityUnverified(
        "the signed-in Telegram Web account identity could not be verified "
        "(numeric id unavailable); sending is refused"
    )


__all__ = [
    "EXPECTED_USERNAME",
    "EXPECTED_USER_ID",
    "IDENTITY_JS",
    "IdentityVerdict",
    "MISMATCH",
    "SOURCE_GLOBAL_STATE",
    "SOURCE_NONE",
    "SOURCE_USER_AUTH",
    "UNVERIFIED",
    "VERIFIED",
    "VERIFIED_USERNAME_SECONDARY",
    "WebIdentity",
    "compare_identity",
    "parse_identity_payload",
    "require_verified",
]
