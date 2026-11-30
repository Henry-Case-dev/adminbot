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

# Repo-relative identity evidence.
TEST_CHAT_EVIDENCE_PATH: str = (
    "plans/features/epic-living-personality/evidence/"
    "test-chat-identity-2026-12-01.md"
)
