"""Focused contracts for the Telegram E2E browser resilience amendment.

These tests are dependency-light: they validate the authoritative registry,
the variant-aware web URL mapping, strict bot identity, the deterministic
lifecycle vocabulary and the loopback viewer launch arguments.  They do not
start Chromium or touch Telegram.
"""
from pathlib import Path

import pytest

from config import test_environment as env
from tools.telegram_e2e import browser_auth
from tools.telegram_e2e.browser_identity import (
    BotIdentity,
    BotIdentityVerdict,
    MISMATCH,
    UNVERIFIED,
    compare_bot_identity,
    require_bot_verified,
)
from tools.telegram_e2e.errors import (
    BrowserBotIdentityMismatch,
    BrowserBotIdentityUnverified,
    BrowserTabConflict,
)
from tools.telegram_e2e.live_viewer import _chromium_command
from tools.telegram_e2e.telegram_web import (
    chat_url,
    chat_url_candidates,
    is_canonical_chat_url,
    parse_dom_messages,
    web_peer_id,
)


def test_variant_aware_web_mapping_is_explicit_and_verified_for_a():
    assert env.TEST_CHAT_WEB_URL_IDS["a"] == env.TEST_CHAT_ID
    assert env.TEST_CHAT_WEB_URL_IDS["k"] == env.TEST_CHAT_WEB_PEER_ID
    assert web_peer_id(env.TEST_CHAT_ID, "a") == env.TEST_CHAT_ID
    assert web_peer_id(env.TEST_CHAT_ID, "k") == env.TEST_CHAT_WEB_PEER_ID
    assert chat_url(env.TEST_CHAT_ID, "a") == (
        f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}"
    )
    candidates = chat_url_candidates(env.TEST_CHAT_ID, "k")
    assert len(candidates) == 2
    assert candidates[0].endswith(f"#{env.TEST_CHAT_WEB_PEER_ID}")
    assert candidates[1].endswith(f"#{env.TEST_CHAT_ID}")


def test_only_explicit_canonical_hashes_are_accepted():
    assert is_canonical_chat_url(
        f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}"
    )
    assert is_canonical_chat_url(
        f"https://web.telegram.org/k/#{env.TEST_CHAT_WEB_PEER_ID}"
    )
    assert not is_canonical_chat_url("https://web.telegram.org/a/#999")
    assert not is_canonical_chat_url("https://example.com/a/#1")


def test_bot_identity_requires_numeric_id_and_username():
    ok = compare_bot_identity(
        BotIdentity(env.TEST_BOT_ID, env.TEST_BOT_USERNAME, "tt-global-state")
    )
    assert ok.verified is True
    assert ok.reason == "verified"
    require_bot_verified(ok)

    username_only = compare_bot_identity(
        BotIdentity(None, env.TEST_BOT_USERNAME, "dom-peer-id")
    )
    assert username_only.verified is False
    assert username_only.reason == UNVERIFIED

    wrong_id = compare_bot_identity(
        BotIdentity(env.TEST_BOT_ID + 1, env.TEST_BOT_USERNAME, "dom-peer-id")
    )
    assert wrong_id.verified is False
    assert wrong_id.reason == MISMATCH

    wrong_name = compare_bot_identity(
        BotIdentity(env.TEST_BOT_ID, "rudenko_math", "dom-peer-id")
    )
    assert wrong_name.verified is False
    assert wrong_name.reason == MISMATCH

    with pytest.raises(BrowserBotIdentityUnverified):
        require_bot_verified(username_only)
    with pytest.raises(BrowserBotIdentityMismatch):
        require_bot_verified(wrong_id)


def test_lifecycle_vocabulary_is_distinct_and_tab_conflict_is_not_logout():
    states = {
        browser_auth.BROWSER_STARTING,
        browser_auth.PAGE_LOADING,
        browser_auth.CONNECTION_LOST,
        browser_auth.TAB_CONFLICT,
        browser_auth.ATTACHMENT_LOST,
        browser_auth.AUTH_REQUIRED,
        browser_auth.AUTHENTICATED_LIFECYCLE,
    }
    assert len(states) == 7
    assert browser_auth.TAB_CONFLICT != browser_auth.AUTH_REQUIRED
    assert BrowserTabConflict.reason == "tab_conflict"
    assert BrowserTabConflict.next_action == "close_extra_telegram_web_tabs"


def test_dom_message_sender_id_is_kept_for_bot_checks():
    records = parse_dom_messages([
        {"id": 10, "own": False, "text": "/shop@PERMsoc_bot",
         "buttons": 2, "senderId": env.TEST_BOT_ID},
        {"id": 11, "own": True, "text": "ok", "buttons": 0,
         "senderId": None},
    ])
    assert records[0]["senderId"] == env.TEST_BOT_ID
    assert records[1]["senderId"] is None


def test_viewer_launch_is_headless_loopback_and_profile_bound(tmp_path):
    profile = tmp_path / "profile"
    args = _chromium_command(
        executable="/usr/bin/chromium",
        profile=profile,
        cdp_port=9222,
        viewer_port=8791,
    )
    assert "--headless=new" in args
    assert "--no-sandbox" in args
    assert f"--user-data-dir={profile}" in args
    assert "--remote-debugging-address=127.0.0.1" in args
    assert "--remote-debugging-port=9222" in args
    assert "--remote-allow-origins=http://127.0.0.1:8791" in args
    assert f"https://web.telegram.org/a/#{env.TEST_CHAT_ID}" in args
