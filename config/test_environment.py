"""Single source of truth for the dedicated Adminbot test chat «Тестовая» and
the canonical Adminbot bot used by the Telegram E2E harness.

Verified read-only against the Bot API on 2026-12-01; see
``TEST_CHAT_EVIDENCE_PATH``. The raw MTProto peer id is NOT a Bot API chat id:
only ``TEST_CHAT_ID`` (a signed 64-bit integer) may be used with the Bot API.

Do not duplicate these values in handlers/services; import this module.
This registry is data only: it does not enable features, bypass ACL/payment
checks, or change production runtime behaviour.
"""

from __future__ import annotations

from types import MappingProxyType

# Confirmed canonical Bot API chat id (supergroup, signed 64-bit integer).
TEST_CHAT_ID: int = -1005778012842
TEST_CHAT_TYPE: str = "supergroup"
TEST_CHAT_TITLE: str = "Тестовая"
TEST_CHAT_VERIFIED_AT: str = "2026-12-01"

# Raw MTProto peer id (DC 2). Not accepted by the Bot API: getChat -> chat not found.
TEST_CHAT_RAW_PEER_ID: int = 5778012842

# Telegram Web deep-link ids are protocol-specific and are NOT derived from
# the Bot API id by arithmetic.  A real Telegram Web A tab in the canonical
# chat was verified on 2026-12-12 at
# ``https://web.telegram.org/a/#-1005778012842`` (title «Тестовая», composer
# present).  The historical Web K mapping (``#-5778012842``) is retained as an
# explicit value; the Gateway resolves the actual working id by trying the
# explicit candidates in order and reports the resolved peer id.  Handlers
# must use TEST_CHAT_ID for Bot API calls and the mapping below for web URLs.
TEST_CHAT_WEB_PEER_ID: int = -TEST_CHAT_RAW_PEER_ID
TEST_CHAT_WEB_URL_IDS: "MappingProxyType[str, int]" = MappingProxyType({
    "a": TEST_CHAT_ID,
    "k": TEST_CHAT_WEB_PEER_ID,
})
# Ordered explicit candidates.  The first entry is the verified/historical
# value; the second is a compatibility fallback for the other Telegram Web
# generation.  Never add an arithmetic conversion.
TEST_CHAT_WEB_URL_CANDIDATES: "MappingProxyType[str, tuple[int, ...]]" = (
    MappingProxyType({
        "a": (TEST_CHAT_ID, TEST_CHAT_WEB_PEER_ID),
        "k": (TEST_CHAT_WEB_PEER_ID, TEST_CHAT_ID),
    })
)

# Canonical Adminbot bot.  The numeric id is authoritative; usernames and
# display names are not identity.  Trusted evidence: plans/project.md,
# plans/ARCHITECTURE.md and archived read-only getMe/deploy logs record
# ``@PERMsoc_bot`` = 8802473181; the 2026-12-12 visible profile also shows
# message avatars with data-peer-id=8802473181.  No secret is retained here.
TEST_BOT_USERNAME: str = "PERMsoc_bot"
TEST_BOT_ID: int = 8802473181
TEST_BOT_EVIDENCE_PATH: str = "plans/project.md"

# Repo-relative identity evidence.
TEST_CHAT_EVIDENCE_PATH: str = (
    "plans/features/epic-living-personality/evidence/"
    "test-chat-identity-2026-12-01.md"
)
