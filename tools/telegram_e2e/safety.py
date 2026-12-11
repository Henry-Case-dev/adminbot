"""Chat safety for the Telegram E2E harness.

The only allowed destination is the canonical test group «Тестовая» from
``config/test_environment.py``.  The raw MTProto peer id is intentionally not
accepted: it is not a Bot API chat id and using it would hide a misconfigured
target.
"""
from __future__ import annotations

from config.test_environment import (
    TEST_CHAT_ID,
    TEST_CHAT_RAW_PEER_ID,
    TEST_CHAT_TITLE,
    TEST_CHAT_TYPE,
)

from tools.telegram_e2e.errors import SafetyError

__all__ = [
    "TEST_CHAT_ID",
    "TEST_CHAT_RAW_PEER_ID",
    "TEST_CHAT_TITLE",
    "TEST_CHAT_TYPE",
    "assert_test_chat",
]


def assert_test_chat(chat_id: int | str | None) -> int:
    """Return ``chat_id`` only if it is the canonical test chat.

    Raises :class:`SafetyError` before any network action otherwise.  No raw
    peer id, username, invite link or arbitrary chat id is accepted.
    """
    if chat_id is None:
        raise SafetyError(
            "chat id is required; only the canonical test chat is allowed"
        )
    try:
        value = int(chat_id)
    except (TypeError, ValueError) as exc:
        raise SafetyError(
            "chat id must be the numeric Bot API id of the canonical test chat"
        ) from exc

    if value == int(TEST_CHAT_RAW_PEER_ID):
        raise SafetyError(
            "raw MTProto peer id is not a Bot API chat id; use TEST_CHAT_ID"
        )
    if value != int(TEST_CHAT_ID):
        raise SafetyError(
            "refusing to act outside the canonical test chat"
        )
    return value
