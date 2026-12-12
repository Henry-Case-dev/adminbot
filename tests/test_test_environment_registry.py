"""POST-DEPLOY-TEST-CHAT-01: contract for the dedicated test-chat registry.

The canonical ``chat.id`` is verified against the Bot API (read-only probe,
2026-12-01). Runtime modules must import ``config.test_environment`` instead of
hardcoding the id, so the guard below scans the production source trees and
names every offending file.
"""
from pathlib import Path

from config import test_environment as env

ROOT = Path(__file__).resolve().parents[1]

# Production modules that must never carry their own copy of the test-chat id.
SCAN_DIRS = ("services", "handlers", "web")


def test_test_chat_id_is_signed_64_bit_int():
    assert type(env.TEST_CHAT_ID) is int
    assert -(2 ** 63) <= env.TEST_CHAT_ID <= 2 ** 63 - 1


def test_test_chat_identity_matches_verified_probe():
    assert env.TEST_CHAT_ID == -1005778012842
    # Bot API supergroup ids are prefixed with -100.
    assert str(env.TEST_CHAT_ID).startswith("-100")
    assert env.TEST_CHAT_TYPE == "supergroup"
    assert env.TEST_CHAT_TITLE == "Тестовая"
    assert env.TEST_CHAT_VERIFIED_AT == "2026-12-01"
    # The raw peer id is retained only as provenance and is not a Bot API id.
    assert type(env.TEST_CHAT_RAW_PEER_ID) is int
    assert env.TEST_CHAT_RAW_PEER_ID == 5778012842
    assert env.TEST_CHAT_RAW_PEER_ID != env.TEST_CHAT_ID
    assert env.TEST_CHAT_EVIDENCE_PATH == (
        "plans/features/epic-living-personality/evidence/"
        "test-chat-identity-2026-12-01.md"
    )


def test_web_url_mapping_is_explicit_and_variant_aware():
    # Telegram Web A was verified live on 2026-12-12 with the Bot API-style
    # -100 hash.  The mapping must be explicit, never arithmetic.
    assert env.TEST_CHAT_WEB_URL_IDS["a"] == env.TEST_CHAT_ID
    assert env.TEST_CHAT_WEB_URL_IDS["k"] == env.TEST_CHAT_WEB_PEER_ID
    assert env.TEST_CHAT_WEB_URL_CANDIDATES["a"][0] == env.TEST_CHAT_ID
    assert env.TEST_CHAT_WEB_URL_CANDIDATES["k"][0] == env.TEST_CHAT_WEB_PEER_ID
    # Both generations attempt the other explicit id as a compatibility
    # fallback; no value is derived by adding/removing -100.
    for variant, candidates in env.TEST_CHAT_WEB_URL_CANDIDATES.items():
        assert candidates[0] == env.TEST_CHAT_WEB_URL_IDS[variant]
        assert set(candidates) == {
            env.TEST_CHAT_ID, env.TEST_CHAT_WEB_PEER_ID,
        }


def test_canonical_bot_identity_is_numeric_and_explicit():
    assert type(env.TEST_BOT_ID) is int
    assert env.TEST_BOT_ID > 0
    assert env.TEST_BOT_ID != env.TEST_CHAT_ID
    assert env.TEST_BOT_USERNAME == "PERMsoc_bot"
    assert env.TEST_BOT_USERNAME.isascii()
    assert env.TEST_BOT_EVIDENCE_PATH


def test_test_chat_ids_are_not_hardcoded_in_production_modules():
    needles = (
        str(env.TEST_CHAT_ID),
        str(env.TEST_CHAT_RAW_PEER_ID),
        str(env.TEST_BOT_ID),
    )
    offenders = []
    for sub in SCAN_DIRS:
        base = ROOT / sub
        assert base.is_dir(), f"missing scan directory: {sub}"
        for path in sorted(base.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for needle in needles:
                if needle in text:
                    rel = path.relative_to(ROOT).as_posix()
                    offenders.append(f"{rel} (contains {needle})")
                    break
    assert not offenders, (
        "test-chat id must live only in config/test_environment.py; "
        "offending files: " + ", ".join(offenders)
    )
