"""SELF-DIAG source-reader live turn (2.58.292) — capability resolution.

Production turn ``60bd1829c6cd4243a5e204a23d143ae2`` (test chat, 2026-12-02):
``L1_PLAN capabilities=source_code tools=read_source_code`` at 19:58:06.341,
then 69 ms later ``L1_CAPABILITY_REJECTED capability=source_code
reason=tool_not_active`` although the same process announced ``read_source_code``
as an active tool.

Root cause covered here: ``_l1_tool_subset`` builds ``requested`` from
``plan.capabilities_needed`` PLUS ``diagnostic_research`` capabilities, so the
same capability is named twice. ``resolve_capabilities`` resolved the tool on
the first occurrence and then treated the duplicate occurrence as "no active
tool" because its tool was already in ``resolved`` (the old ``hit`` flag only
became true when appending a NEW tool name). A ready tool was therefore
reported as ``tool_not_active`` and the Writer was told the reader failed.

These tests exercise real entrypoints (``resolve_capabilities`` and
``DirectChatService._l1_tool_subset``) and observable outcomes: returned
schemas, rejected tuples, emitted events and the honest Writer note. Network,
DB and Telegram are not touched.
"""
from __future__ import annotations

import pytest

from services import direct_capabilities as caps
from services import direct_l1 as l1
from services import tool_schemas
from services.direct_chat_service import DirectChatService

# Canonical test chat id is only a fixture value; nothing here special-cases it.
CHAT_ID = -1005778012842


def _announced() -> tuple[str, ...]:
    names = tuple(t["function"]["name"] for t in
                  tool_schemas.active_tools(False, False))
    assert "read_source_code" in names, (
        "source reader must be enabled for these tests")
    return names


def _live_plan():
    """The live ordering: the same capability in both plan axes."""
    return l1.normalize_l1_plan({
        "action": "reply",
        "confidence": 0.9,
        "capabilities_needed": ["source_code"],
        "diagnostic_research": {"needed": True, "target": "self",
                                "sources": ["source_code"]},
    })


def _tool_names(schemas) -> set:
    return {s["function"]["name"] for s in schemas
            if isinstance(s, dict) and s.get("function")}


# ── capability table: duplicates do not turn readiness into refusal ──────────

def test_duplicate_capability_request_is_resolved_not_rejected():
    """Naming the same ready capability twice is one resolution, no refusal."""
    resolved, rejected = caps.resolve_capabilities(
        ["source_code", "source_code"], {"read_source_code"})
    assert resolved == ["read_source_code"]
    assert rejected == []


def test_duplicate_unknown_capability_reported_once():
    """Deduplication also keeps refusal events truthful and non-duplicated."""
    resolved, rejected = caps.resolve_capabilities(
        ["not_a_capability", "not_a_capability"], set())
    assert resolved == []
    assert rejected == [("not_a_capability", caps.REASON_UNKNOWN)]


def test_capability_satisfied_by_already_resolved_tool_is_not_rejected():
    """A capability whose tool is already resolved (shared/duplicate) is met."""
    resolved, rejected = caps.resolve_capabilities(
        ["source_code", "deep_diagnostics", "source_code"],
        {"read_source_code", "inspect_runtime"})
    assert resolved == ["read_source_code", "inspect_runtime"]
    assert rejected == []


# ── the live turn: plan + diagnostics announce the same capability ───────────

@pytest.mark.asyncio
async def test_live_turn_does_not_reject_announced_source_reader(monkeypatch):
    """Exact production ordering: plan announced source_code/read_source_code,
    the authoritative set contains it, so no ``tool_not_active`` is emitted."""
    emitted: list[tuple[str, str]] = []
    monkeypatch.setattr(
        caps, "emit_capability_rejected",
        lambda capability, reason, **kw: emitted.append((capability, reason)))

    service = DirectChatService.__new__(DirectChatService)
    schemas, rejected = await service._l1_tool_subset(
        CHAT_ID, "run-live", False, False, _live_plan(),
        announced=_announced())

    assert _tool_names(schemas) == {"read_source_code"}
    assert rejected == ()
    assert emitted == []


@pytest.mark.asyncio
async def test_duplicate_plus_second_snapshot_drift_is_reconciled(monkeypatch):
    """Both failure ingredients at once: duplicate request AND a second
    snapshot that lost the tool. The turn announcement still wins: the tool is
    executed and no refusal event is fabricated."""
    from services import direct_chat_service as dcs

    announced = _announced()

    async def drifted(_chat_id, lore=False, image=False):
        return [row for row in tool_schemas.active_tools(lore, image)
                if row["function"]["name"] != "read_source_code"]

    monkeypatch.setattr(dcs, "active_tools_for_chat", drifted)
    emitted: list[tuple[str, str]] = []
    monkeypatch.setattr(
        caps, "emit_capability_rejected",
        lambda capability, reason, **kw: emitted.append((capability, reason)))

    service = DirectChatService.__new__(DirectChatService)
    schemas, rejected = await service._l1_tool_subset(
        CHAT_ID, "run-live-drift", False, False, _live_plan(),
        announced=announced)

    assert "read_source_code" in _tool_names(schemas)
    assert rejected == ()
    assert emitted == []


# ── negative: a genuinely unavailable tool still refuses truthfully ─────────

@pytest.mark.asyncio
async def test_truly_absent_tool_is_rejected_with_truthful_reason(monkeypatch):
    """When neither snapshot nor the announcement carries the tool, the turn
    must refuse it — once, with the real reason, and expose no schema."""
    from services import direct_chat_service as dcs

    async def empty(_chat_id, lore=False, image=False):
        return []

    monkeypatch.setattr(dcs, "active_tools_for_chat", empty)
    monkeypatch.setattr(dcs, "active_tools", lambda *a, **kw: [])
    emitted: list[tuple[str, str]] = []
    monkeypatch.setattr(
        caps, "emit_capability_rejected",
        lambda capability, reason, **kw: emitted.append((capability, reason)))

    service = DirectChatService.__new__(DirectChatService)
    schemas, rejected = await service._l1_tool_subset(
        CHAT_ID, "run-absent", False, False, _live_plan(), announced=())

    assert schemas == []
    assert rejected == (("source_code", caps.REASON_NOT_ACTIVE),)
    assert emitted == [("source_code", caps.REASON_NOT_ACTIVE)]


@pytest.mark.asyncio
async def test_env_gated_tool_cannot_be_revived_by_stale_announcement(
        monkeypatch):
    """A real gate that switched off after planning is not bypassed by the
    turn announcement: the tool is refused and the Writer gets the existing
    honest limitation, not a fabricated inspection."""
    from config.settings import settings

    announced = _announced()          # captured while the gate was still ON
    monkeypatch.setattr(type(settings), "SOURCE_READ_ENABLED", False)
    emitted: list[tuple[str, str]] = []
    monkeypatch.setattr(
        caps, "emit_capability_rejected",
        lambda capability, reason, **kw: emitted.append((capability, reason)))

    service = DirectChatService.__new__(DirectChatService)
    schemas, rejected = await service._l1_tool_subset(
        CHAT_ID, "run-gated", False, False, _live_plan(), announced=announced)

    assert schemas == []
    assert ("source_code", caps.REASON_NOT_ACTIVE) in rejected
    assert ("source_code", caps.REASON_NOT_ACTIVE) in emitted
    note = caps.rejected_note(rejected)
    assert "чтение исходного кода" in note
    assert "tool_not_active" not in note
    assert "source_code" not in note


# ── the two snapshots can never disagree silently ───────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("fetched_has_tool", [True, False])
async def test_snapshots_never_disagree_silently(monkeypatch, fetched_has_tool):
    """Contract: for a tool present in the turn announcement, the second
    snapshot either keeps it (ready) or the tool is recovered when the current
    gates still allow it. In both cases the turn must not emit a refusal."""
    from services import direct_chat_service as dcs

    announced = _announced()

    async def snapshot(_chat_id, lore=False, image=False):
        rows = tool_schemas.active_tools(lore, image)
        if not fetched_has_tool:
            rows = [row for row in rows
                    if row["function"]["name"] != "read_source_code"]
        return rows

    monkeypatch.setattr(dcs, "active_tools_for_chat", snapshot)
    emitted: list[tuple[str, str]] = []
    monkeypatch.setattr(
        caps, "emit_capability_rejected",
        lambda capability, reason, **kw: emitted.append((capability, reason)))

    service = DirectChatService.__new__(DirectChatService)
    schemas, rejected = await service._l1_tool_subset(
        CHAT_ID, f"run-snapshot-{fetched_has_tool}", False, False,
        _live_plan(), announced=announced)

    assert "read_source_code" in _tool_names(schemas)
    assert rejected == ()
    assert emitted == []
