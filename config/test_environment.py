"""Single source of truth for the dedicated Adminbot test chat «Тестовая».

Verified read-only against the Bot API on 2026-12-01; see
``TEST_CHAT_EVIDENCE_PATH``. The raw MTProto peer id is NOT a Bot API chat id:
only ``TEST_CHAT_ID`` (a signed 64-bit integer) may be used with the Bot API.

Do not duplicate these values in handlers/services; import this module.
This registry is data only: it does not enable features, bypass ACL/payment
checks, or change production runtime behaviour.
"""

# Confirmed canonical Bot API chat id (supergroup, signed 64-bit integer).
TEST_CHAT_ID: int = -1005778012842
TEST_CHAT_TYPE: str = "supergroup"
TEST_CHAT_TITLE: str = "Тестовая"
TEST_CHAT_VERIFIED_AT: str = "2026-12-01"

# Raw MTProto peer id (DC 2). Not accepted by the Bot API: getChat -> chat not found.
TEST_CHAT_RAW_PEER_ID: int = 5778012842

# Telegram Web deep-link peer id for this chat. Telegram Web supergroup links
# use the raw peer id with a minus sign (``#-5778012842``); the Bot API
# supergroup id (``-1005778012842``) does not open the chat in the web client.
# This is the single explicit mapping; handlers must use TEST_CHAT_ID for Bot
# API calls and TEST_CHAT_WEB_PEER_ID only when building a web URL.
TEST_CHAT_WEB_PEER_ID: int = -TEST_CHAT_RAW_PEER_ID

# Repo-relative identity evidence.
TEST_CHAT_EVIDENCE_PATH: str = (
    "plans/features/epic-living-personality/evidence/"
    "test-chat-identity-2026-12-01.md"
)
