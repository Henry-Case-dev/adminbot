"""Account identity for the durable Telegram Web runner.

Telegram Web does not expose the account id in the visible chat DOM, but its
own persisted state does.  The runner reads only the account containers:
localStorage ``user_auth`` and ``tt-global-state`` and, on Telegram Web A, the
``tt-global-state`` key inside IndexedDB database ``tt-data``.  It extracts the
current user id/username and the canonical bot's numeric id/username; it never
reads messages, login codes, passwords, cookies or session tokens.

Identity is checked before every mutating operation.  A mismatch refuses the
action (:class:`BrowserIdentityMismatch`); an unreadable identity also refuses
it (:class:`BrowserIdentityUnverified`) instead of assuming the right account.

Reports contain fixed reason codes and booleans only.  The actual id/username
is never copied into a result, a log line or an error message.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from config.test_environment import TEST_BOT_ID, TEST_BOT_USERNAME
from tools.telegram_e2e.errors import (
    BrowserBotIdentityMismatch,
    BrowserBotIdentityUnverified,
    BrowserIdentityMismatch,
    BrowserIdentityUnverified,
)

# Canonical active test account (owner decision, final architecture).
EXPECTED_USER_ID = 9191771888
EXPECTED_USERNAME = "LightNight35"

# Canonical Adminbot bot: numeric id is authoritative, username is a
# secondary consistency check.  A display name is never identity evidence.
EXPECTED_BOT_ID = TEST_BOT_ID
EXPECTED_BOT_USERNAME = TEST_BOT_USERNAME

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

# Locate the canonical bot in Telegram Web's own persisted user map.  Web K
# keeps ``tt-global-state`` in localStorage; Web A keeps the same container in
# IndexedDB (database ``tt-data``, object store ``store``) and stores the
# username under ``usernames[].username``.  The username only finds the
# candidate row; the returned numeric id is what the guard compares.  No
# message text, cookie or token is read.
BOT_IDENTITY_JS = """
async () => {
  const target = 'permsoc_bot';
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
  const userUsername = (user) => {
    if (!user || typeof user !== 'object') return null;
    const direct = asName(user.username);
    if (direct) return direct;
    if (Array.isArray(user.usernames)) {
      const active = user.usernames.find(
        (item) => item && item.isActive !== false && asName(item.username)
      );
      const chosen = active || user.usernames.find(
        (item) => item && asName(item.username)
      );
      return chosen ? asName(chosen.username) : null;
    }
    return null;
  };
  const inspectState = (state) => {
    const byId = state && state.users && state.users.byId;
    if (!byId || typeof byId !== 'object') return false;
    for (const key of Object.keys(byId)) {
      const user = byId[key];
      const name = userUsername(user);
      if (name && name.toLowerCase() === target) {
        const id = asId(key) ?? asId(user && user.id);
        if (id !== null) {
          out.userId = id;
          out.username = name;
          out.source = 'tt-global-state';
          return true;
        }
      }
    }
    return false;
  };
  try {
    const raw = localStorage.getItem('tt-global-state');
    if (raw && inspectState(JSON.parse(raw))) return out;
  } catch (error) {}
  try {
    if (window.indexedDB && typeof indexedDB.databases === 'function') {
      const databases = await indexedDB.databases();
      if (Array.isArray(databases) && databases.some(
        (entry) => entry && entry.name === 'tt-data'
      )) {
        const state = await new Promise((resolve) => {
          let settled = false;
          const finish = (value) => {
            if (!settled) {
              settled = true;
              resolve(value);
            }
          };
          let request;
          try {
            request = indexedDB.open('tt-data');
          } catch (error) {
            finish(null);
            return;
          }
          request.onerror = () => finish(null);
          request.onblocked = () => finish(null);
          request.onsuccess = () => {
            const db = request.result;
            try {
              const tx = db.transaction('store', 'readonly');
              const get = tx.objectStore('store').get('tt-global-state');
              get.onerror = () => {
                db.close();
                finish(null);
              };
              get.onsuccess = () => {
                const value = get.result;
                db.close();
                finish(value);
              };
            } catch (error) {
              try { db.close(); } catch (closeError) {}
              finish(null);
            }
          };
        });
        if (inspectState(state)) return out;
      }
    }
  } catch (error) {}
  if (out.userId === null) {
    // Visible message avatars carry data-peer-id in both Telegram Web
    // generations.  Read only that attribute, never the message body.
    try {
      const links = document.querySelectorAll(
        'a[href^="https://t.me/"], a[href^="/"]'
      );
      for (const link of links) {
        const href = (link.getAttribute('href') || '').toLowerCase();
        if (!href.endsWith('/' + target) && href !== target) continue;
        const holder = link.closest('[data-peer-id]')
          || link.querySelector('[data-peer-id]');
        const id = holder && asId(holder.getAttribute('data-peer-id'));
        if (id !== null) {
          out.userId = id;
          out.username = asName(target);
          out.source = 'dom-peer-id';
          break;
        }
      }
    } catch (error) {}
  }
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
class BotIdentity:
    """Sanitized identity of the canonical Adminbot bot."""

    bot_id: int | None
    username: str | None
    source: str


@dataclass(frozen=True)
class BotIdentityVerdict:
    """Strict comparison of a candidate bot with the canonical bot.

    The numeric id is authoritative; a username-only match never verifies the
    target, and a contradictory username is a mismatch even if the id matches.
    """

    verified: bool
    reason: str
    source: str
    bot_id_present: bool
    bot_id_matches: bool | None
    username_present: bool
    username_matches: bool | None
    expected_bot_id: int = EXPECTED_BOT_ID

    def as_dict(self) -> dict[str, Any]:
        return {
            "verified": self.verified,
            "reason": self.reason,
            "source": self.source,
            "expected_bot_id": self.expected_bot_id,
            "bot_id_present": self.bot_id_present,
            "bot_id_matches": self.bot_id_matches,
            "username_present": self.username_present,
            "username_matches": self.username_matches,
        }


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


def parse_bot_identity_payload(payload: Any) -> BotIdentity:
    """Normalize a raw bot probe without trusting extra fields."""
    if not isinstance(payload, dict):
        return BotIdentity(None, None, SOURCE_NONE)
    source = payload.get("source")
    if source not in {SOURCE_GLOBAL_STATE, "dom-peer-id"}:
        source = SOURCE_NONE
    return BotIdentity(
        bot_id=_as_user_id(payload.get("userId")),
        username=_as_username(payload.get("username")),
        source=source,
    )


def compare_bot_identity(
    identity: BotIdentity,
    *,
    expected_bot_id: int = EXPECTED_BOT_ID,
    expected_username: str | None = EXPECTED_BOT_USERNAME,
) -> BotIdentityVerdict:
    """Compare the target bot with the canonical bot.

    The numeric id is authoritative.  A username-only match is never verified;
    a contradictory username is a mismatch even when the id happens to match.
    """
    id_matches: bool | None = None
    if identity.bot_id is not None:
        id_matches = identity.bot_id == int(expected_bot_id)
    username_matches: bool | None = None
    if identity.username is not None and expected_username:
        username_matches = (
            identity.username.casefold() == expected_username.casefold()
        )
    if id_matches is False or username_matches is False:
        return BotIdentityVerdict(
            verified=False,
            reason=MISMATCH,
            source=identity.source,
            bot_id_present=identity.bot_id is not None,
            bot_id_matches=id_matches,
            username_present=identity.username is not None,
            username_matches=username_matches,
        )
    if id_matches is True and username_matches is True:
        return BotIdentityVerdict(
            verified=True,
            reason=VERIFIED,
            source=identity.source,
            bot_id_present=True,
            bot_id_matches=True,
            username_present=True,
            username_matches=True,
        )
    return BotIdentityVerdict(
        verified=False,
        reason=UNVERIFIED,
        source=identity.source,
        bot_id_present=identity.bot_id is not None,
        bot_id_matches=id_matches,
        username_present=identity.username is not None,
        username_matches=username_matches,
    )


def require_bot_verified(verdict: BotIdentityVerdict) -> None:
    """Raise a typed error unless the target bot's numeric id matches."""
    if verdict.verified:
        return
    if verdict.reason == MISMATCH:
        raise BrowserBotIdentityMismatch(
            "the target Telegram bot does not match the canonical Adminbot "
            "numeric id; the action is refused"
        )
    raise BrowserBotIdentityUnverified(
        "the target Telegram bot numeric id could not be verified; the action "
        "is refused"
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
    "BOT_IDENTITY_JS",
    "BotIdentity",
    "BotIdentityVerdict",
    "EXPECTED_BOT_ID",
    "EXPECTED_BOT_USERNAME",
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
    "compare_bot_identity",
    "compare_identity",
    "parse_bot_identity_payload",
    "parse_identity_payload",
    "require_bot_verified",
    "require_verified",
]
