"""LP-VOTING-ENGINE-01 — canonical vote-timer read/write contract.

The admin UI is not implemented here.  These tests pin the server contract it
will consume: canonical action kinds, global/chat inherit-override, strict
validation, and a preview that uses the exact ``resolve_vote_timer`` path as
real checkout.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services import param_catalog as pc
from services import shop_votes as votes
from tests.test_shop_moderation_intake import (
    BUYER,
    CHAT,
    _close,
    _reply,
    _stack,
)

CHAT_TIMERS = {
    "mute": {"ranges": [[7200, 480], [None, 900]], "indefinite": 1200},
    "one_off": {"kick": 123},
}


class _Profile:
    async def profile(self, bot, *, chat_id, initiator_user_id,
                      target_user_id=None):
        return SimpleNamespace(
            eligible_voters=3, participant_count=4, confirmed_people=3,
            known_bots=1, voter_upper_bound=3, eligible_source="registry",
            data_quality="confirmed", confidence="high", unknown_reasons=(),
            active_votes=(), computed_at=0, window_days=30)


def _by_action(view):
    return {entry["action"]: entry for entry in view["actions"]}


def test_canonical_actions_and_kinds():
    assert set(votes.canonical_timer_actions()) == set(
        votes.TIMER_ACTION_KINDS)
    assert votes.timer_action_kind("delete_new_messages") == "long"
    assert votes.timer_action_kind("media_ban") == "long"
    assert votes.timer_action_kind("kick") == "one_off"
    assert votes.timer_action_kind("unban") == "reverse"
    assert votes.timer_action_kind("unknown") == ""


def test_global_view_uses_owner_defaults_and_inherit():
    view = votes.timer_settings_view()
    assert view["schema"] == "vote_timers/v1"
    assert view["scope"] == "global"
    actions = _by_action(view)
    assert actions["mute"]["kind"] == "long"
    assert actions["mute"]["ranges"] == votes.DEFAULT_TIMER_RANGES["mute"][
        "ranges"]
    assert actions["mute"]["indefinite"] == votes.DEFAULT_TIMER_RANGES[
        "mute"]["indefinite"]
    assert actions["mute"]["inherited"] is True
    assert actions["kick"]["kind"] == "one_off"
    assert actions["kick"]["vote_seconds"] == votes.DEFAULT_ONE_OFF_TIMERS[
        "kick"]
    assert actions["kick"]["inherited"] is True
    assert actions["unban"]["kind"] == "reverse"


def test_chat_override_and_inherit_are_distinct():
    view = votes.timer_settings_view(chat_timers=CHAT_TIMERS)
    assert view["scope"] == "chat"
    actions = _by_action(view)
    assert actions["mute"]["inherited"] is False
    assert actions["mute"]["ranges"] == CHAT_TIMERS["mute"]["ranges"]
    assert actions["mute"]["indefinite"] == 1200
    assert actions["kick"]["inherited"] is False
    assert actions["kick"]["vote_seconds"] == 123
    # Actions omitted by the chat override inherit the global value.
    assert actions["ban"]["inherited"] is True
    assert actions["ban"]["ranges"] == votes.DEFAULT_TIMER_RANGES["ban"][
        "ranges"]
    assert actions["unmute"]["inherited"] is True
    assert actions["unmute"]["vote_seconds"] == votes.DEFAULT_ONE_OFF_TIMERS[
        "unmute"]


def test_preview_uses_the_real_resolver_with_chat_override():
    assert votes.preview_vote_timer(
        "mute", effect_seconds=60, chat_timers=CHAT_TIMERS) == 480
    assert votes.preview_vote_timer(
        "mute", effect_seconds=7200, chat_timers=CHAT_TIMERS) == 480
    assert votes.preview_vote_timer(
        "mute", effect_seconds=7201, chat_timers=CHAT_TIMERS) == 900
    assert votes.preview_vote_timer(
        "mute", effect_seconds=None, indefinite=True,
        chat_timers=CHAT_TIMERS) == 1200
    assert votes.preview_vote_timer(
        "kick", effect_seconds=None, chat_timers=CHAT_TIMERS) == 123
    # The same values come from the canonical resolver directly.
    policy = votes.VotePolicy(timers=CHAT_TIMERS)
    assert votes.resolve_vote_timer(
        policy, "mute", effect_seconds=7201) == 900
    assert votes.resolve_vote_timer(
        policy, "mute", effect_seconds=None, indefinite=True) == 1200


@pytest.mark.parametrize("bad", [
    {"mute": {"ranges": [[3600, 600]], "indefinite": 900}},
    {"mute": {"ranges": [[3600, 600], [3600, 900], [None, 1200]],
              "indefinite": 1500}},
    {"mute": {"ranges": [[3600, 600], [None, 900]], "indefinite": 600}},
    {"mute": {"ranges": [[3600, 600], [None, 900]], "indefinite": "x"}},
    {"mute": {"ranges": [[3600, "600"], [None, 900]], "indefinite": 1200}},
    {"mute": {"ranges": [[3600, 600], [None, 900]], "indefinite": True}},
    {"nope": {"ranges": [[3600, 600], [None, 900]], "indefinite": 1200}},
    {"one_off": {"kick": 0}},
    {"one_off": {"kick": True}},
    {"one_off": {"mute": 600}},
])
def test_invalid_timer_payloads_are_rejected(bad):
    with pytest.raises(votes.TimerConfigError):
        votes.validate_timers_config(bad)


def test_valid_payload_round_trips_normalised():
    raw = votes.validate_timers_config(CHAT_TIMERS)
    assert raw["mute"]["ranges"] == [[7200, 480], [None, 900]]
    assert raw["mute"]["indefinite"] == 1200
    assert raw["one_off"] == {"kick": 123}


def test_preview_view_covers_long_one_off_and_indefinite():
    preview = votes.preview_timers_view(chat_timers=CHAT_TIMERS)
    by = {entry["action"]: entry for entry in preview["preview"]}
    assert by["mute"]["kind"] == "long"
    assert by["mute"]["samples"][-1]["indefinite"] is True
    assert by["mute"]["samples"][-1]["vote_seconds"] == 1200
    assert by["kick"]["kind"] == "one_off"
    assert by["kick"]["vote_seconds"] == 123


def test_config_write_helper_rejects_invalid_timer_table():
    from web.api.routes import _validate_canonical_config_value

    assert _validate_canonical_config_value(
        "shop.votes.timers", CHAT_TIMERS)["one_off"] == {"kick": 123}
    with pytest.raises(ValueError):
        _validate_canonical_config_value(
            "shop.votes.timers",
            {"mute": {"ranges": [[3600, 600]], "indefinite": 900}})


def test_scoped_setting_is_registered_for_ui():
    spec = pc.get_by_pg_key("shop.votes.timers")
    assert spec is not None
    assert spec.type == "json"
    assert spec.global_only is False


@pytest.mark.asyncio
async def test_real_preview_uses_the_same_timer_as_checkout(tmp_path):
    stack = _stack(tmp_path)
    try:
        stack.intake._profile_service = _Profile()
        # A legacy poll_seconds value must never override the per-chat timer
        # table: the next poll takes the timer from shop.votes.timers.
        scoped = votes.VotePolicy(poll_seconds=60, timers=CHAT_TIMERS)

        async def policy_for(_chat_id):
            return scoped

        stack.intake._policy = policy_for
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert outcome.status == "preview", outcome.reason
        expected = votes.preview_vote_timer(
            "mute", effect_seconds=86400, chat_timers=CHAT_TIMERS)
        assert outcome.preview["poll_seconds"] == expected == 900
        assert outcome.preview["poll_seconds"] != 60
    finally:
        _close(stack)


def test_resolver_detail_is_the_single_timer_source():
    detail = votes.resolve_vote_timer_detail(
        votes.VotePolicy(timers=CHAT_TIMERS), "mute", effect_seconds=7201)
    assert detail["vote_seconds"] == votes.resolve_vote_timer(
        votes.VotePolicy(timers=CHAT_TIMERS), "mute", effect_seconds=7201)
    assert detail["range_index"] == 1
    assert detail["max_effect_seconds"] is None
    assert detail["indefinite_rule"] is False
    unlimited = votes.resolve_vote_timer_detail(
        votes.VotePolicy(timers=CHAT_TIMERS), "mute", effect_seconds=None,
        indefinite=True)
    assert unlimited["vote_seconds"] == 1200
    assert unlimited["indefinite_rule"] is True
    one_off = votes.resolve_vote_timer_detail(
        votes.VotePolicy(timers=CHAT_TIMERS), "kick", effect_seconds=None)
    assert one_off["vote_seconds"] == 123
    assert one_off["kind"] == "one_off"
