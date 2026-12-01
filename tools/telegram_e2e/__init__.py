"""Permanent Telegram E2E harness for Adminbot's canonical test chat.

This package is tooling, not product runtime: Telethon is listed only in
``tools/telegram_e2e/requirements.txt`` and imported lazily.
"""
from tools.telegram_e2e.client import (
    UserInfo,
    build_client,
    connect_client,
    load_api_credentials,
    resolve_session_path,
    retry_flood_wait,
    whoami,
)
from tools.telegram_e2e.errors import (
    ChecksUnavailable,
    CredentialsMissing,
    FloodWaitExceeded,
    NotAuthorized,
    SafetyError,
    ScenarioError,
    SessionRevoked,
    TelegramE2EError,
    TelethonUnavailable,
    WaitTimeout,
)
from tools.telegram_e2e.runner import (
    MessageRecord,
    Scenario,
    ScenarioResult,
    Step,
    StepResult,
    TelegramRunner,
    run_scenario_spec,
)
from tools.telegram_e2e.safety import TEST_CHAT_ID, assert_test_chat

__all__ = [
    "ChecksUnavailable",
    "CredentialsMissing",
    "FloodWaitExceeded",
    "MessageRecord",
    "NotAuthorized",
    "SafetyError",
    "Scenario",
    "ScenarioError",
    "ScenarioResult",
    "SessionRevoked",
    "Step",
    "StepResult",
    "TEST_CHAT_ID",
    "TelegramE2EError",
    "TelegramRunner",
    "TelethonUnavailable",
    "UserInfo",
    "WaitTimeout",
    "assert_test_chat",
    "build_client",
    "connect_client",
    "load_api_credentials",
    "resolve_session_path",
    "retry_flood_wait",
    "run_scenario_spec",
    "whoami",
]
