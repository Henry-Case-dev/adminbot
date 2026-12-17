"""LP-SEMANTIC-E2E-DEFECTS-01 — confirmed natural-path defects DEF-1/DEF-2.

DEF-1: an ordinary plain correction while the moderation target editor is open
may arrive from L1 as relation=continue; it must route to that existing editor
without resetting the durable intake (pinned also in
tests/test_moderation_target_edit_stage_panel.py).
DEF-2: a structured free_task owns its declared tool capabilities in the
durable directive executor; the immediate prompt tool phase must not execute
them outside the task-scope context, otherwise an ordinary member gets a
spurious permission_denied (or a delayed task looks failed).
"""
from __future__ import annotations

import pytest

from services import direct_chat_service as dcs
from services.direct_l1 import FreeTask, L1Plan


def _schema(name: str) -> dict:
    return {"type": "function", "function": {"name": name, "parameters": {}}}


@pytest.mark.asyncio
async def test_free_task_capabilities_are_not_run_in_immediate_tool_phase(monkeypatch):
    names = ("execute_web_search", "get_parameters", "set_parameter",
             "get_behavior_modules", "set_behavior_module")
    schemas = [_schema(name) for name in names]

    async def _active_tools(chat_id, lore, image):
        return schemas

    monkeypatch.setattr(dcs, "active_tools_for_chat", _active_tools)
    plan = L1Plan(
        action="reply",
        capabilities_needed=(
            "web_search", "parameters_write", "behavior_modules_write"),
        free_task=FreeTask(
            needed=True, kind="composite", goal="выключить саммари на два дня",
            capabilities=("parameters_write", "behavior_modules_write")),
        confidence=0.95, confidence_bucket="high",
    )
    subset, rejected = await dcs.DirectChatService._l1_tool_subset(
        None, 12345, "corr-def2", True, False, plan)
    shown = {s["function"]["name"] for s in subset}
    assert "execute_web_search" in shown
    assert "set_parameter" not in shown
    assert "set_behavior_module" not in shown
    assert "get_parameters" not in shown
    assert "get_behavior_modules" not in shown
    assert not any(cap in ("parameters_write", "behavior_modules_write")
                   for cap, _reason in rejected)


@pytest.mark.asyncio
async def test_normal_plan_still_resolves_write_capabilities_without_free_task(
        monkeypatch):
    names = ("get_parameters", "set_parameter")
    schemas = [_schema(name) for name in names]

    async def _active_tools(chat_id, lore, image):
        return schemas

    monkeypatch.setattr(dcs, "active_tools_for_chat", _active_tools)
    plan = L1Plan(
        action="reply", capabilities_needed=("parameters_write",),
        free_task=None, confidence=0.95, confidence_bucket="high")
    subset, rejected = await dcs.DirectChatService._l1_tool_subset(
        None, 12345, "corr-normal", True, False, plan)
    shown = {s["function"]["name"] for s in subset}
    assert "set_parameter" in shown
    assert "get_parameters" in shown
    assert not rejected


def test_l2_plan_block_carries_factual_deferred_free_task_state():
    from services.direct_l1 import build_l2_plan_block
    plan = L1Plan(
        action="reply", response_act="answer",
        free_task=FreeTask(needed=True, kind="composite",
                           goal="выключить саммари на два дня",
                           capabilities=("parameters_write",)),
        free_task_execution_state=(
            "поручение принято и отложено на будущее время; изменение ещё "
            "не применено — не утверждай, что оно уже выполнено"))
    block = build_l2_plan_block(plan)
    assert "состояние текущего поручения:" in block
    assert "изменение ещё не применено" in block


def test_writer_state_set_for_every_unconfirmed_free_task_result():
    from services.direct_chat_service import _free_task_writer_state
    assert _free_task_writer_state({"suppress_writer": True,
                                    "handled": True}) == ""
    deferred = _free_task_writer_state({"handled": True,
                                        "deferred": True,
                                        "suppress_writer": False})
    assert "отложено" in deferred and "не применено" in deferred
    failed_immediate = _free_task_writer_state({
        "handled": True, "immediate": True, "suppress_writer": False})
    assert "не подтверждён" in failed_immediate
    assert "не применено" in failed_immediate
    not_created = _free_task_writer_state({"handled": False})
    assert "не удалось создать" in not_created
