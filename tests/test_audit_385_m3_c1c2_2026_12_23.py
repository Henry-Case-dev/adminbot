"""Audit 2.58.385 corrective: M3 mixed mute/media + C1-C2 chart data integrity.

Focused regressions for:
* media restriction under an active full mute (both expiry orders),
  independent remainder after mute, ban/indefinite refusal, preview-before-sale;
* chart unit compatibility, preserved missing-point gaps, render contract.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import pytest_asyncio

from services import managed_directives as md
from services import moderation_deferred
from services import moderation_interaction as interaction
from services import shop_config
from services import shop_grants
from services import shop_moderation_intent as mi
from services.database import DatabaseService
from services.shop_store import SQLiteShopStore
from services.shop_vote_lifecycle import ActionGrantsVotePort, ShopVoteLifecycle
from services.shop_votes import (
    KIND_MODERATION,
    VOTE_EXECUTED,
    ShopVoteStore,
    VoteRecord,
)
from tests.test_moderation_production_fix import (
    OrdersAdapter,
    StatefulBot,
    _make_vote,
)

NOW = 1_700_000_000
HOUR = 3600
TARGET = 555
CHAT = -1001234567890
BUYER = 501


@pytest_asyncio.fixture()
async def media_stack(tmp_path):
    path = str(tmp_path / "audit-385-media.db")
    db = DatabaseService(path)
    await db.initialize()
    shop_grants.install_shop_capabilities()
    clock = {"now": NOW}
    store = SQLiteShopStore(path)
    vote_store = ShopVoteStore(path, now_fn=lambda: int(clock["now"]))
    bot = StatefulBot()
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=OrdersAdapter(store), bot=bot,
        grants=ActionGrantsVotePort(db), db=db,
        now_fn=lambda: int(clock["now"]))
    stack = SimpleNamespace(
        path=path, db=db, store=store, vote_store=vote_store, bot=bot,
        lifecycle=lifecycle, clock=clock)
    try:
        yield stack
    finally:
        vote_store.close()
        store.close()
        await db.close()


async def _apply(stack, vote_id: str, capability: str, *,
                 duration: int | None = HOUR,
                 indefinite: bool = False,
                 match_media: str | None = None):
    _order, vote = await _make_vote(
        stack, vote_id=vote_id, capability=capability,
        duration=duration, indefinite=indefinite, match_media=match_media)
    ok = await stack.lifecycle._apply_moderation(
        vote, {}, int(stack.clock["now"]))
    return vote, ok


def _restrict_calls(stack) -> list[dict]:
    return [dict(call[1]) for call in stack.bot.calls
            if call[0] == "restrict"]


def _permission(call: dict, name: str) -> bool:
    value = call["permissions"]
    if hasattr(value, "model_dump"):
        data = value.model_dump(exclude_none=True)
        return bool(data.get(name))
    return bool(getattr(value, name))


def _muted_state(now: int, until: int | None, *, indefinite: bool = False):
    perms = {name: False for name in (
        "can_send_messages", *interaction.MEDIA_SEND_PERMISSION_FIELDS)}
    return interaction.ModerationState(
        member=True, muted=True, mute_until=until, mute_indefinite=indefinite,
        restricted=True, restriction_until=until,
        restriction_indefinite=indefinite, member_status="restricted",
        send_permissions=perms)


# ── M3 classifier / decision contract ──────────────────────────────────────
def test_classifier_media_shorter_than_mute_is_refused_as_absorbed():
    now = NOW
    state = _muted_state(now, now + HOUR)
    decision = interaction.classify(
        state=state,
        request=interaction.ModerationRequest(
            action=interaction.ACTION_MEDIA_RESTRICT,
            duration_seconds=HOUR // 2),
        chat_id=CHAT, user_id=TARGET, now=now)
    assert not decision.ok
    assert decision.reason == interaction.REASON_TARGET_OTHER_RESTRICTION
    assert decision.disclosure["code"] == "fully_covered_by_mute"


def test_classifier_media_longer_than_mute_has_independent_remainder():
    now = NOW
    state = _muted_state(now, now + HOUR)
    decision = interaction.classify(
        state=state,
        request=interaction.ModerationRequest(
            action=interaction.ACTION_MEDIA_RESTRICT,
            duration_seconds=2 * HOUR),
        chat_id=CHAT, user_id=TARGET, now=now)
    assert decision.ok
    assert decision.defer_until == now + HOUR
    assert decision.effective_until == now + 2 * HOUR
    assert decision.reapply is False
    assert decision.disclosure["code"] == "deferred_after_mute"
    assert decision.disclosure["independent_seconds"] == HOUR


def test_classifier_media_under_indefinite_mute_or_ban_refused():
    now = NOW
    for state in (
            _muted_state(now, None, indefinite=True),
            interaction.ModerationState(
                member=False, banned=True, ban_until=None,
                ban_indefinite=True, member_status="kicked")):
        decision = interaction.classify(
            state=state,
            request=interaction.ModerationRequest(
                action=interaction.ACTION_MEDIA_RESTRICT,
                duration_seconds=2 * HOUR),
            chat_id=CHAT, user_id=TARGET, now=now)
        assert not decision.ok
        assert decision.reapply is False


# ── M3 lifecycle: both expiry orders and real permissions ──────────────────
@pytest.mark.asyncio
async def test_media_longer_than_mute_applies_after_mute_expiry(media_stack):
    stack = media_stack
    stack.bot.seed_member(muted=True, until=NOW + HOUR)
    vote, ok = await _apply(
        stack, "mute-then-media", "media_restrict",
        duration=2 * HOUR, match_media="photo")
    assert ok
    stored = stack.vote_store.get(vote.vote_id)
    assert stored.state == VOTE_EXECUTED
    assert stored.result.get("effect_state") == "deferred"
    assert stored.result.get("deferred_reason") == "deferred_after_mute"
    # No premature media call: the full mute still blocks text.
    assert _restrict_calls(stack) == []
    assert stack.bot.members[TARGET]["permissions"]["can_send_messages"] \
        is False

    # Telegram expires the mute at NOW+HOUR; the independent media remainder
    # is applied by the existing reconciliation/guard runner.
    stack.clock["now"] = NOW + HOUR
    stack.bot.members[TARGET] = {
        "status": "member", "is_member": True, "until": 0,
        "permissions": {name: True for name in (
            "can_send_messages", *mi.SEND_PERMISSION_FIELDS)},
    }
    await stack.lifecycle.recover_stale(limit=10)
    calls = _restrict_calls(stack)
    assert len(calls) == 1, calls
    assert int(calls[0]["until_date"]) == NOW + 2 * HOUR
    assert _permission(calls[0], "can_send_messages") is True
    assert _permission(calls[0], "can_send_photos") is False
    assert _permission(calls[0], "can_send_videos") is True
    member = stack.bot.members[TARGET]
    assert member["permissions"]["can_send_messages"] is True
    assert member["permissions"]["can_send_photos"] is False
    assert member["until"] == NOW + 2 * HOUR

    # Later media_allow restores the refreshed post-mute baseline truthfully.
    stack.clock["now"] = NOW + HOUR + 60
    allow_vote, ok = await _apply(
        stack, "mute-then-media-allow", "media_allow", duration=None)
    assert ok
    allow_call = _restrict_calls(stack)[-1]
    assert _permission(allow_call, "can_send_photos") is True
    assert _permission(allow_call, "can_send_messages") is True


@pytest.mark.asyncio
async def test_rejoin_during_mute_then_apply_refreshes_baseline_for_media_allow(
        media_stack):
    """Join/rejoin while the deferring mute is still active is a no-op wait.

    It must not mark the obligation applied (which previously suppressed the
    baseline refresh); after mute expiry the real media restriction applies
    with the live post-mute permissions, and media_allow restores them
    without restriction_provenance_missing.
    """
    stack = media_stack
    stack.bot.seed_member(muted=True, until=NOW + HOUR)
    vote, ok = await _apply(
        stack, "rejoin-mute-media", "media_restrict",
        duration=2 * HOUR, match_media="photo")
    assert ok
    assert stack.vote_store.get(vote.vote_id).result.get("effect_state") \
        == "deferred"
    assert _restrict_calls(stack) == []

    # The target returns/rejoins while still muted: the deferred guard runs
    # and answers target_other_restriction (no actual media restriction).
    await moderation_deferred.trigger_deferred_for_target(
        stack.db, stack.bot, chat_id=CHAT, user_id=TARGET,
        event_key="join-during-mute", now=NOW + 60)
    assert _restrict_calls(stack) == []
    active = [
        directive for directive in await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        if str((directive.targets or {}).get("capability") or "")
        == "media_restrict"]
    assert active, "no-op holdoff must keep the deferred obligation active"

    # Mute expires; Telegram restores all send permissions. The real media
    # application must capture that truthful baseline and succeed.
    stack.clock["now"] = NOW + HOUR
    stack.bot.members[TARGET] = {
        "status": "member", "is_member": True, "until": 0,
        "permissions": {name: True for name in (
            "can_send_messages", *mi.SEND_PERMISSION_FIELDS)},
    }
    await stack.lifecycle.recover_stale(limit=10)
    calls = _restrict_calls(stack)
    assert len(calls) == 1, calls
    assert int(calls[0]["until_date"]) == NOW + 2 * HOUR
    assert _permission(calls[0], "can_send_messages") is True
    assert _permission(calls[0], "can_send_photos") is False
    assert _permission(calls[0], "can_send_videos") is True

    # Reverse purchase restores the refreshed baseline instead of failing
    # with restriction_provenance_missing (which an empty/wrong baseline did).
    stack.clock["now"] = NOW + HOUR + 60
    allow_vote, ok = await _apply(
        stack, "rejoin-mute-media-allow", "media_allow", duration=None)
    assert ok
    stored_allow = stack.vote_store.get(allow_vote.vote_id)
    assert stored_allow.state == VOTE_EXECUTED
    assert stored_allow.result.get("effect_state") == "applied"
    assert "restriction_provenance_missing" not in json.dumps(
        stored_allow.result, ensure_ascii=False)
    allow_call = _restrict_calls(stack)[-1]
    assert _permission(allow_call, "can_send_messages") is True
    assert _permission(allow_call, "can_send_photos") is True
    assert _permission(allow_call, "can_send_videos") is True
    assert stack.bot.members[TARGET]["permissions"]["can_send_photos"] \
        is True


@pytest.mark.asyncio
async def test_priority_off_holdoff_noop_before_first_apply_is_not_cancelled(
        media_stack, monkeypatch):
    """Priority OFF must not treat a deferred no-op completion as an applied
    restriction and cancel the never-applied obligation as external_admin_change.
    """
    async def _off(_chat_id):
        return False

    monkeypatch.setattr(shop_config, "admin_authority_priority", _off)
    stack = media_stack
    stack.bot.seed_member(muted=True, until=NOW + HOUR)
    vote, ok = await _apply(
        stack, "off-holdoff-media", "media_restrict",
        duration=2 * HOUR, match_media="photo")
    assert ok
    assert stack.vote_store.get(vote.vote_id).result.get("effect_state") \
        == "deferred"

    # No-op holdoff while the blocking mute still covers the target.
    await moderation_deferred.trigger_deferred_for_target(
        stack.db, stack.bot, chat_id=CHAT, user_id=TARGET,
        event_key="off-join-during-mute", now=NOW + 60)
    assert _restrict_calls(stack) == []
    active = [
        directive for directive in await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        if str((directive.targets or {}).get("capability") or "")
        == "media_restrict"]
    assert active

    # Mute expires; reconciliation under priority OFF must apply the still
    # unapplied obligation instead of cancelling it as external_admin_change.
    stack.clock["now"] = NOW + HOUR
    stack.bot.members[TARGET] = {
        "status": "member", "is_member": True, "until": 0,
        "permissions": {name: True for name in (
            "can_send_messages", *mi.SEND_PERMISSION_FIELDS)},
    }
    await stack.lifecycle.recover_stale(limit=10)
    calls = _restrict_calls(stack)
    assert len(calls) == 1, calls
    assert int(calls[0]["until_date"]) == NOW + 2 * HOUR
    assert _permission(calls[0], "can_send_messages") is True
    assert _permission(calls[0], "can_send_photos") is False
    assert stack.bot.members[TARGET]["permissions"]["can_send_photos"] \
        is False
    stored = stack.vote_store.get(vote.vote_id)
    assert stored.result.get("effect_state") == "applied"
    directives = [
        directive for directive in await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE, md.STATE_CANCELLED),
            limit=None)
        if str((directive.targets or {}).get("capability") or "")
        == "media_restrict"]
    assert directives
    assert all(directive.reason != "external_admin_change"
               for directive in directives)


@pytest.mark.asyncio
async def test_mute_shorter_than_existing_media_restores_media_remainder(
        media_stack):
    stack = media_stack
    stack.bot.seed_member()
    _media_vote, ok = await _apply(
        stack, "media-first", "media_restrict",
        duration=2 * HOUR, match_media="photo")
    assert ok
    assert stack.bot.members[TARGET]["permissions"]["can_send_photos"] \
        is False

    # Full mute for 1h over an existing 2h photo restriction: must not open
    # text early; at 1h the remaining photo window is restored.
    _mute_vote, ok = await _apply(
        stack, "mute-over-media", "mute", duration=HOUR)
    assert ok
    last = _restrict_calls(stack)[-1]
    assert int(last["until_date"]) == NOW + HOUR
    assert _permission(last, "can_send_messages") is False
    assert stack.bot.members[TARGET]["permissions"]["can_send_messages"] \
        is False

    stack.clock["now"] = NOW + HOUR
    stack.bot.members[TARGET] = {
        "status": "member", "is_member": True, "until": 0,
        "permissions": {name: True for name in (
            "can_send_messages", *mi.SEND_PERMISSION_FIELDS)},
    }
    await stack.lifecycle.recover_stale(limit=10)
    calls = _restrict_calls(stack)
    assert len(calls) == 3, calls
    restored = calls[-1]
    assert int(restored["until_date"]) == NOW + 2 * HOUR
    assert _permission(restored, "can_send_messages") is True
    assert _permission(restored, "can_send_photos") is False
    assert stack.bot.members[TARGET]["permissions"]["can_send_messages"] \
        is True


@pytest.mark.asyncio
async def test_media_expiring_before_mute_does_not_reappear_after_mute(
        media_stack):
    stack = media_stack
    stack.bot.seed_member()
    _media_vote, ok = await _apply(
        stack, "media-short", "media_restrict",
        duration=HOUR, match_media="photo")
    assert ok
    _mute_vote, ok = await _apply(
        stack, "mute-long", "mute", duration=2 * HOUR)
    assert ok
    calls_before = len(_restrict_calls(stack))

    # The photo term ends while the mute continues. No photo restore after it.
    stack.clock["now"] = NOW + HOUR + 1
    await stack.lifecycle.recover_stale(limit=10)
    assert len(_restrict_calls(stack)) == calls_before

    stack.clock["now"] = NOW + 2 * HOUR + 1
    stack.bot.members[TARGET] = {
        "status": "member", "is_member": True, "until": 0,
        "permissions": {name: True for name in (
            "can_send_messages", *mi.SEND_PERMISSION_FIELDS)},
    }
    await stack.lifecycle.recover_stale(limit=10)
    assert len(_restrict_calls(stack)) == calls_before
    assert stack.bot.members[TARGET]["permissions"]["can_send_photos"] \
        is True


# ── C1-C2 chart correctness ────────────────────────────────────────────────
def test_chart_rejects_incompatible_units_before_render():
    from services import chart_renderer as charts

    mixed = {
        "chart_type": "line",
        "series": [
            {"label": "budget", "unit": "RUB",
             "points": [{"x": "2024", "y": 100}]},
            {"label": "mass", "unit": "kg",
             "points": [{"x": "2024", "y": 2}]},
        ],
    }
    spec, reason = charts.normalize_spec(mixed)
    assert spec is None and reason == "chart_unit_conflict"
    # Legacy/top-level unit conflicting with a series unit is also refused.
    assert charts.normalize_spec({
        "chart_type": "bar", "unit": "RUB",
        "series": [{"label": "mass", "unit": "kg",
                    "points": [{"x": "2024", "y": 2}]}]}) == (
        None, "chart_unit_conflict")
    # A labelled series beside an unlabelled one is not proven same scale.
    assert charts.normalize_spec({
        "chart_type": "bar",
        "series": [
            {"label": "budget", "unit": "RUB",
             "points": [{"x": "2024", "y": 100}]},
            {"label": "other", "points": [{"x": "2024", "y": 5}]},
        ]}) == (None, "chart_unit_conflict")
    # A manually built mixed spec never reaches a combined scale either.
    with pytest.raises(ValueError, match="chart_unit_conflict"):
        charts.render_png({
            "chart_type": "line", "title": "", "x_label": "",
            "y_label": "", "unit": "",
            "series": [
                {"label": "a", "unit": "RUB",
                 "points": [{"x": "2024", "y": 10.0}]},
                {"label": "b", "unit": "kg",
                 "points": [{"x": "2024", "y": 2.0}]},
            ]})
    ok_spec, reason = charts.normalize_spec({
        "chart_type": "line", "unit": "RUB",
        "series": [
            {"label": "one", "points": [{"x": "2024", "y": 10}]},
            {"label": "two", "unit": "rub",
             "points": [{"x": "2024", "y": 5}]},
        ]})
    assert reason == "" and ok_spec["series"][0]["unit"] == "RUB"
    assert ok_spec["series"][1]["unit"] == "rub"


@pytest.mark.asyncio
async def test_render_chart_refuses_mixed_units_tool_contract():
    from services import universal_capabilities as uc
    from services.tool_router import ToolContext

    ctx = ToolContext(-1001, "график", bot=SimpleNamespace(),
                      user_id=1)

    class Router:
        deps = SimpleNamespace(db=None)

    result = json.loads(await uc.render_chart(
        Router(),
        {"chart_type": "line", "unit": "RUB",
         "series": [{"label": "mass", "unit": "kg",
                     "points": [{"x": "2024", "y": 2}]}]},
        ctx))
    assert result["status"] == "error"
    assert result["reason"] == "chart_unit_conflict"


def test_chart_preserves_missing_point_as_gap_without_connecting(monkeypatch):
    from services import chart_renderer as charts

    spec, reason = charts.normalize_spec({
        "chart_type": "line", "unit": "%",
        "series": [{"label": "A", "points": [
            {"x": "2021", "y": 10},
            {"x": "2022", "y": None},
            {"x": "2023", "y": 30},
        ]}],
    })
    assert reason == ""
    points = spec["series"][0]["points"]
    assert [p["x"] for p in points] == ["2021", "2022", "2023"]
    assert points[1]["y"] is None and points[1].get("missing") is True

    lines: list[tuple] = []

    class RecordingCanvas(charts._Canvas):
        def line(self, x0, y0, x1, y1, color):
            lines.append((x0, y0, x1, y1, color))
            return super().line(x0, y0, x1, y1, color)

    monkeypatch.setattr(charts, "_Canvas", RecordingCanvas)
    png = charts.render_png(spec)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    series_color = charts._PALETTE[0]
    # Only dots, no line across the missing 2022 point.
    assert [item for item in lines if item[4] == series_color] == []

    # Without the gap the same series does connect adjacent known points.
    spec2, reason2 = charts.normalize_spec({
        "chart_type": "line", "unit": "%",
        "series": [{"label": "A", "points": [
            {"x": "2021", "y": 10}, {"x": "2022", "y": 20},
            {"x": "2023", "y": 30}]}],
    })
    assert reason2 == ""
    lines.clear()
    charts.render_png(spec2)
    assert len([item for item in lines if item[4] == series_color]) == 2
    # An all-missing series is refused instead of silently emitting nothing.
    assert charts.normalize_spec({
        "chart_type": "line",
        "series": [{"label": "A",
                    "points": [{"x": "2021", "y": None}]}]}) == (
        None, "chart_points_required")


@pytest.mark.asyncio
async def test_indefinite_media_after_finite_mute_and_ban_refusal(media_stack):
    stack = media_stack
    stack.bot.seed_member(muted=True, until=NOW + HOUR)
    vote, ok = await _apply(
        stack, "mute-then-indef-media", "media_restrict",
        duration=None, indefinite=True, match_media="photo")
    assert ok
    assert stack.vote_store.get(vote.vote_id).result.get("effect_state") \
        == "deferred"
    assert _restrict_calls(stack) == []

    stack.clock["now"] = NOW + HOUR
    stack.bot.members[TARGET] = {
        "status": "member", "is_member": True, "until": 0,
        "permissions": {name: True for name in (
            "can_send_messages", *mi.SEND_PERMISSION_FIELDS)},
    }
    await stack.lifecycle.recover_stale(limit=10)
    calls = _restrict_calls(stack)
    assert len(calls) == 1, calls
    assert int(calls[0].get("until_date") or 0) == 0
    assert _permission(calls[0], "can_send_messages") is True
    assert _permission(calls[0], "can_send_photos") is False

    # A banned target never receives a partial media overwrite.
    stack.bot.seed_member(banned=True)
    stack.clock["now"] = NOW + 2 * HOUR
    before = len(_restrict_calls(stack))
    _ban_media_vote, ok = await _apply(
        stack, "banned-media", "media_restrict",
        duration=2 * HOUR, match_media="photo")
    assert not ok
    assert len(_restrict_calls(stack)) == before
