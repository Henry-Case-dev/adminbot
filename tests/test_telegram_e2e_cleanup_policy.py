"""Cleanup policy for the Telegram E2E harness.

The canonical test chat preserves the full interaction sequence: natural test
requests, bot answers, photos, attachments, polls, votes and execution results
are product evidence, not garbage.  A successful run never triggers deletion.
Only service infrastructure artifacts (files/logs, the separate
``artifacts_cleanup`` operation) and an explicit, separately-requested full wipe
may remove anything.  Shop-window auto-cleanup is a different product operation
and must not be reused for test-history cleanup.
"""
from __future__ import annotations

import argparse

import pytest

from tools.telegram_e2e import gateway_cli
from tools.telegram_e2e import __main__ as direct_cli
from tools.telegram_e2e.browser_guards import assert_scenario_allowed
from tools.telegram_e2e.errors import ForbiddenAction, ProtocolError, ScenarioError
from tools.telegram_e2e.protocol import (
    ARTIFACTS_CLEANUP,
    CLEANUP,
    validate_args,
)
from tools.telegram_e2e.runner import Scenario


def _cli_args(argv: list[str]) -> argparse.Namespace:
    return gateway_cli._build_parser().parse_args(argv)


def test_cleanup_defaults_to_preserving_product_messages():
    normalized = validate_args(CLEANUP, {"ids": [1, 2]})
    assert normalized == {"ids": [1, 2], "full_wipe": False}

    normalized = validate_args(CLEANUP, {"last": 5})
    assert normalized == {"last": 5, "full_wipe": False}


def test_full_wipe_is_explicit_and_boolean():
    normalized = validate_args(CLEANUP, {"ids": [1], "full_wipe": True})
    assert normalized == {"ids": [1], "full_wipe": True}

    with pytest.raises(ProtocolError):
        validate_args(CLEANUP, {"ids": [1], "full_wipe": "yes"})
    with pytest.raises(ProtocolError):
        validate_args(CLEANUP, {"ids": [1], "mode": "full-wipe"})


def test_gateway_cli_requires_the_dedicated_full_wipe_flag():
    op, args = gateway_cli.build_operation(_cli_args(["cleanup", "--last", "5"]))
    assert op == CLEANUP
    assert args == {"last": 5, "full_wipe": False}

    op, args = gateway_cli.build_operation(
        _cli_args(["cleanup", "--message-id", "7", "--full-wipe"])
    )
    assert op == CLEANUP
    assert args == {"ids": [7], "full_wipe": True}


def test_direct_cli_full_wipe_flag_defaults_off():
    parser = direct_cli._build_parser()
    assert parser.parse_args(["cleanup", "--last", "5"]).full_wipe is False
    assert parser.parse_args(
        ["cleanup", "--last", "5", "--full-wipe"]
    ).full_wipe is True


def test_scenarios_never_delete_product_messages():
    spec = {
        "steps": [
            {
                "action": "delete_own_messages",
                "args": {"message_ids": [1]},
            }
        ]
    }
    with pytest.raises(ForbiddenAction):
        assert_scenario_allowed(spec)
    # Even if a path skipped the browser guard, the action is not registered.
    with pytest.raises(ScenarioError):
        Scenario.from_spec(spec)


def test_service_artifacts_cleanup_stays_a_separate_operation():
    assert ARTIFACTS_CLEANUP != CLEANUP
    assert validate_args(
        ARTIFACTS_CLEANUP, {"older_than_hours": 1}
    ) == {"older_than_hours": 1}
    with pytest.raises(ProtocolError):
        validate_args(
            ARTIFACTS_CLEANUP, {"older_than_hours": 1, "full_wipe": True}
        )
