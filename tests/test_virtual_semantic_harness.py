"""Deterministic structural test for the virtual semantic acceptance harness.

The external *model* is the only scripted dependency here: the direct chat L1
planner and the moderation intake parser are driven by a fake OpenAI-shaped
client that returns structured JSON.  Everything else is real product code on
the isolated virtual stand: aiogram Dispatcher/routers, DirectChatService,
``ShopModerationIntake``, the shop panel, durable SQLite stores and the
virtual Telegram state.

The live semantic run with the real configured model lives in
``tests/test_virtual_semantic_live.py`` and is skipped when no product LLM
configuration is present.  It is never replaced by this deterministic test.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import run_virtual_semantic as driver
from tests.support import virtual_semantic as vs


class ScriptedModel:
    """Structured model double: external boundary only.

    It returns the same JSON shapes a real model returns.  It does not decide
    anything in product code; the product parser, validation, target/price
    resolution and checkout are real.
    """

    def __init__(self) -> None:
        self.generate_calls: list[dict] = []
        self.background_calls: list[dict] = []
        self.ordinary = False

    # -- L1 planner --------------------------------------------------------
    async def generate(self, messages, temperature=None, chat_id=None,
                       module=None, step=None, correlation_id=None,
                       **kwargs):
        self.generate_calls.append({"step": step, "messages": messages})
        if step != "l1_planner":
            return "Готово."
        text = _last_user_content(messages)
        if self.ordinary:
            return json.dumps({
                "action": "reply", "response_act": "answer",
                "extent": "auto", "structure": "chat",
                "capabilities_needed": [], "needs_clarification": False,
                "confidence": 0.9, "request_kind": "ordinary",
            })
        duration = 120 if "u5005" in text else (
            600 if "u6003" in text else 300)
        return json.dumps({
            "action": "reply", "reaction": None, "response_act": "answer",
            "extent": "auto", "tone": "inherit",
            "emotional_mirroring": "none", "structure": "chat",
            "delivery_hint": "plain", "tool_policy": "none",
            "capabilities_needed": [], "needs_clarification": False,
            "clarification_target": None, "confidence": 0.9,
            "request_kind": "managed_service",
            "service_id": "moderation",
            "service_params": {"description": "", "duration_seconds": duration},
        })

    # -- intake parser -----------------------------------------------------
    async def generate_background(self, messages, *, purpose,
                                  deadline=None, max_attempts=None, **kw):
        self.background_calls.append({"purpose": purpose,
                                      "messages": messages})
        text = _request_text(messages)
        if "Тони" in text or "тони" in text:
            payload = {"capability": "mute", "duration_seconds": 300,
                       "target_mention": "Тони",
                       "needs_clarification": False}
        elif "u6003" in text:
            payload = {"capability": "mute", "duration_seconds": 600,
                       "target_username": "u6003",
                       "needs_clarification": False}
        else:
            payload = {"capability": "mute", "duration_seconds": 120,
                       "target_username": "u5005",
                       "needs_clarification": False}
        return json.dumps(payload, ensure_ascii=False)


def _last_user_content(messages) -> str:
    for item in reversed(messages):
        if isinstance(item, dict) and item.get("role") == "user":
            return str(item.get("content") or "")
    return ""


def _request_text(messages) -> str:
    """The user's actual request, not the participant roster in the prompt."""
    content = _last_user_content(messages)
    marker = "Просьба пользователя:"
    if marker in content:
        return content.split(marker, 1)[1]
    return content


def _args(tmp_path: Path, *extra: str):
    argv = [
        "--evidence-dir", str(tmp_path / "evidence"),
        "--commit", "test-candidate",
        "--price", "75",
        "--seed", "5",
        *extra,
    ]
    return driver._parser().parse_args(argv)


@pytest.mark.asyncio
async def test_scripted_semantic_scenario_reaches_real_product_state(tmp_path):
    model = ScriptedModel()
    args = _args(tmp_path)
    outcome = await driver.run_scenario(args, model)

    assert outcome.verdict == "PASS", outcome.transcript["failed_checks"]
    checks = {item["name"]: item for item in outcome.checks}

    assert checks["primary_preview"]["actual"] == "preview"
    assert checks["primary_target"]["actual"] == driver.DEFAULT_PRIMARY_TARGET
    assert checks["primary_duration"]["actual"] == 120
    assert checks["primary_price"]["actual"] == 75
    assert checks["primary_free"]["actual"] is False

    assert checks["alternative_preview"]["actual"] == "preview"
    assert (checks["alternative_target"]["actual"]
            == driver.DEFAULT_ALTERNATIVE_TARGET)
    assert checks["alternative_duration"]["actual"] == 600

    assert checks["ambiguous_not_preview"]["actual"] is True
    assert checks["ambiguous_clarification_missing"]["actual"] is True
    assert checks["ambiguous_no_orders"]["actual"] == 0

    assert checks["cancel_state"]["actual"] == vs.SESSION_CANCELLED
    assert checks["cancel_no_orders"]["actual"] == 0
    assert checks["cancel_no_invoices"]["actual"] == 0
    assert checks["cancel_no_charge"]["actual"] == 0

    # The real product stages were exercised, not a direct intake shortcut.
    assert any(call["step"] == "l1_planner"
               for call in model.generate_calls)
    assert any(call["purpose"] == "shop_moderation_intent"
               for call in model.background_calls)

    # Durable replay in the existing viewer format, plus the compact report.
    report = (tmp_path / "evidence" / "REPORT.md").read_text(encoding="utf-8")
    transcript = json.loads((tmp_path / "evidence"
                             / "transcript.json").read_text(encoding="utf-8"))
    assert "PASS" in report
    assert transcript["verdict"] == "PASS"
    replay_dir = Path(transcript["run_log"]["directory"])
    assert (replay_dir / "events.jsonl").exists()
    assert (replay_dir / "final_state.json").exists()
    event_types = {json.loads(line)["type"]
                   for line in (replay_dir / "events.jsonl")
                   .read_text(encoding="utf-8").splitlines() if line}
    assert "user_message" in event_types
    assert "ephemeral_message_sent" in event_types


@pytest.mark.asyncio
async def test_free_price_keeps_zero_charge_and_cancel(tmp_path):
    model = ScriptedModel()
    args = _args(tmp_path, "--price", "0", "--case", "primary",
                 "--case", "cancel")
    outcome = await driver.run_scenario(args, model)
    assert outcome.verdict == "PASS", outcome.transcript["failed_checks"]
    checks = {item["name"]: item for item in outcome.checks}
    assert checks["primary_price"]["actual"] == 0
    assert checks["primary_free"]["actual"] is True
    assert checks["cancel_no_charge"]["actual"] == 0
    assert checks["cancel_no_invoices"]["actual"] == 0


@pytest.mark.asyncio
async def test_harness_detects_missing_preview_instead_of_passing(tmp_path):
    # Negative control: the model returns an ordinary plan, so the product
    # must not create a moderation preview.  The same checks must FAIL.
    model = ScriptedModel()
    model.ordinary = True
    args = _args(tmp_path, "--case", "primary")
    outcome = await driver.run_scenario(args, model)
    assert outcome.verdict == "FAIL"
    failed = {item["name"] for item in outcome.checks if not item["ok"]}
    assert "primary_preview" in failed
    assert "primary_target" in failed
