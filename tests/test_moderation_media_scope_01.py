"""MODERATION-MEDIA-SCOPE-01 — subset media restriction keeps its scope.

A media restriction request that names a subset of formal media kinds must
block only those kinds using Telegram's real granular ``ChatPermissions``
fields; a generic whole-media request keeps blocking the complete media set
while text stays allowed.  The reverse ``media_allow`` restores only the
permission fields the shop removed (from the pre-restriction snapshot), never
widening other media fields.  Text/unknown filters and partial ``media_allow``
filters stay fail-closed.

The tests use the real intent builder, real lifecycle/executor, real effect
journal and SQLite stores.  The Telegram fake is the external boundary; model
transport is frozen only where a panel preview is rendered.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import pytest_asyncio

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import obligation_effects as effects
from services import obligation_model as model
from services import shop_grants
from services import shop_moderation_intent as mi
from services.database import DatabaseService
from services.direct_l1 import parse_l1_plan
from services.shop_moderation_intake import (
    EDIT_FIELD_DURATION,
    STATUS_PREVIEW,
)
from services.shop_store import SQLiteShopStore
from services.shop_vote_lifecycle import ActionGrantsVotePort, ShopVoteLifecycle
from services.shop_votes import (
    KIND_MODERATION,
    VOTE_EXECUTED,
    VOTE_FAILED,
    ShopVoteStore,
    VoteRecord,
)
from tests.test_moderation_production_fix import (
    OrdersAdapter,
    StatefulBot,
    _make_vote,
)
from tests.test_shop_natural_purchase import _effects
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    _INTAKE_STORES,
    FakeMessage,
    make_intake,
    make_stack,
)

NOW = 1_700_000_000
HOUR = 3600
DAY = 86400
TARGET = 555
ALL_SEND = {name: True for name in mi.SEND_PERMISSION_FIELDS}
MEDIA_KIND_FIELD = {
    "photo": "can_send_photos",
    "video": "can_send_videos",
    "document": "can_send_documents",
    "audio": "can_send_audios",
    "voice": "can_send_voice_notes",
    "video_note": "can_send_video_notes",
    "animation": "can_send_other_messages",
    "sticker": "can_send_other_messages",
}


@pytest_asyncio.fixture()
async def media_stack(tmp_path):
    path = str(tmp_path / "media-scope.db")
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
                 match_media: str | None = None):
    _order, vote = await _make_vote(
        stack, vote_id=vote_id, capability=capability,
        duration=duration, match_media=match_media)
    ok = await stack.lifecycle._apply_moderation(
        vote, {}, int(stack.clock["now"]))
    return vote, ok


def _restrict_calls(stack) -> list[dict]:
    return [dict(call[1]) for call in stack.bot.calls if call[0] == "restrict"]


def _permission(call: dict, name: str) -> bool:
    value = call["permissions"]
    if hasattr(value, "model_dump"):
        data = value.model_dump(exclude_none=True)
        return bool(data.get(name))
    return bool(getattr(value, name))


# ── intent / formal scope boundary ─────────────────────────────────────────
def _target():
    return mi.ReplyTarget(user_id=6003, username="u6003")


def _build(capability: str, *, match_media: str = "",
           duration: int | None = HOUR):
    return mi.build_intent(
        mi.ParsedIntent(capability=capability, duration_seconds=duration,
                        match_media=match_media),
        reply=None, buyer_user_id=1, fallback_seconds=None,
        max_seconds=366 * DAY, proposal_text="test", target=_target())


def test_photo_only_scope_is_preserved_and_rendered():
    intent, reason, missing = _build("media_restrict", match_media="photo")
    assert reason == "" and missing == ()
    assert intent is not None
    assert intent.capability == mi.CAP_MEDIA_RESTRICT
    assert intent.match_media == "photo"
    assert intent.as_params()["match_media"] == "photo"
    assert mi.build_question(intent) == (
        "Запретить u6003 отправлять только фото на 1 час?")
    assert mi.action_text(intent) == "запретить только фото"
    frozen = mi.validate_frozen_intent(intent.as_params())
    assert frozen.match_media == "photo"


@pytest.mark.parametrize("raw", ["photo_video", "photo,video",
                                 "video,photo", "видео и фото"])
def test_compound_scope_is_canonical_and_preserved(raw):
    intent, reason, _missing = _build("media_restrict", match_media=raw)
    assert reason == ""
    assert intent is not None
    assert intent.match_media == "photo,video"
    assert intent.as_params()["match_media"] == "photo,video"
    assert "только фото и видео" in mi.build_question(intent)
    assert mi.action_text(intent) == "запретить только фото и видео"
    assert mi.validate_frozen_intent(intent.as_params()).match_media == \
        "photo,video"


@pytest.mark.parametrize("raw", [
    "media", "медиа", "all", "все медиа", "",
    "photo,video,document,animation,audio,voice,video_note,sticker",
])
def test_generic_whole_media_scope_is_unchanged(raw):
    intent, reason, _missing = _build("media_restrict", match_media=raw)
    assert reason == ""
    assert intent is not None
    assert intent.match_media == ""
    assert intent.as_params().get("match_media") is None
    assert mi.build_question(intent) == (
        "Запретить u6003 отправлять медиа на 1 час?")
    assert mi.action_text(intent) == "запретить медиа"


@pytest.mark.parametrize("raw", [
    "text", "photo,text", "photo,poll", "photos-with-cats", "unknown_kind",
    "media,photo",
])
@pytest.mark.parametrize("capability", ["media_restrict", "mute"])
def test_text_and_unknown_filters_fail_closed(capability, raw):
    intent, reason, missing = _build(capability, match_media=raw)
    assert intent is None
    assert reason == "condition_not_applicable"
    assert missing == ()


@pytest.mark.parametrize("raw", ["photo", "video", "photo,video",
                                 "video_note"])
def test_partial_media_allow_filter_never_widens(raw):
    intent, reason, _missing = _build("media_allow", match_media=raw,
                                      duration=None)
    assert intent is None
    assert reason == "condition_not_applicable"


def test_parse_llm_intent_accepts_formal_compound_media_scope():
    parsed = mi.parse_llm_intent(json.dumps({
        "capability": mi.CAP_MEDIA_RESTRICT,
        "duration_seconds": 3600,
        "match_media": "photo,video",
        "target_username": "u6003",
        "needs_clarification": False,
    }))
    assert parsed.match_media == "photo,video"


def test_vote_conditions_render_scoped_media_with_shared_field():
    from web.api.shop import _vote_conditions
    assert _vote_conditions({
        "capability": "media_restrict", "match_media": "photo,video",
    }) == ["только фото и видео"]
    assert _vote_conditions({
        "capability": "media_restrict", "match_media": "sticker",
    }) == ["только анимации и стикеры"]
    assert _vote_conditions({
        "capability": "delete_new_messages", "match_media": "sticker",
    }) == ["только стикеры"]


# ── executor / lifecycle granular permissions ──────────────────────────────
@pytest.mark.asyncio
@pytest.mark.parametrize("kind,field", sorted(MEDIA_KIND_FIELD.items()))
async def test_subset_restriction_blocks_only_mapped_granular_field(
        media_stack, kind, field):
    stack = media_stack
    stack.bot.seed_member()
    vote, ok = await _apply(
        stack, f"kind-{kind}", "media_restrict", match_media=kind)
    assert ok
    assert stack.vote_store.get(vote.vote_id).state == VOTE_EXECUTED
    calls = _restrict_calls(stack)
    assert len(calls) == 1
    for name in mi.SEND_PERMISSION_FIELDS:
        expected = False if name == field else True
        assert _permission(calls[0], name) is expected, (
            kind, name, _permission(calls[0], name))
    assert stack.bot.members[TARGET]["permissions"][field] is False
    assert stack.bot.members[TARGET]["permissions"]["can_send_messages"] is True


@pytest.mark.asyncio
async def test_photo_video_restriction_blocks_exactly_two_fields(media_stack):
    stack = media_stack
    stack.bot.seed_member()
    vote, ok = await _apply(
        stack, "photo-video", "media_restrict", match_media="photo,video")
    assert ok
    assert stack.vote_store.get(vote.vote_id).state == VOTE_EXECUTED
    call = _restrict_calls(stack)[0]
    blocked = {name for name in mi.SEND_PERMISSION_FIELDS
               if _permission(call, name) is False}
    assert blocked == {"can_send_photos", "can_send_videos"}
    assert _permission(call, "can_send_messages") is True
    assert _permission(call, "can_send_polls") is True
    effect = await effects.get_effect(
        stack.db.db, model.effect_key("vote:photo-video:moderation", -1, -1))
    assert effect is not None and effect["state"] == model.EFFECT_APPLIED
    desired = json.loads(effect["desired_json"])
    assert desired["match_media"] == "photo,video"
    assert desired["restricted_fields"] == [
        "can_send_photos", "can_send_videos"]


@pytest.mark.asyncio
async def test_cumulative_shop_media_restrictions_union_scope(media_stack):
    stack = media_stack
    stack.bot.seed_member()
    _photo_vote, ok = await _apply(
        stack, "union-photo", "media_restrict", match_media="photo")
    assert ok
    _video_vote, ok = await _apply(
        stack, "union-video", "media_restrict", match_media="video")
    assert ok
    calls = _restrict_calls(stack)
    assert len(calls) == 2
    blocked = {name for name in mi.SEND_PERMISSION_FIELDS
               if _permission(calls[-1], name) is False}
    assert blocked == {"can_send_photos", "can_send_videos"}
    effect = await effects.get_effect(
        stack.db.db,
        model.effect_key("vote:union-video:moderation", -1, -1))
    assert effect is not None and effect["state"] == model.EFFECT_APPLIED
    desired = json.loads(effect["desired_json"])
    assert desired["restricted_fields"] == [
        "can_send_photos", "can_send_videos"]

    allow_vote, ok = await _apply(
        stack, "union-allow", "media_allow", duration=None)
    assert ok
    assert stack.vote_store.get(allow_vote.vote_id).state == VOTE_EXECUTED
    allow_call = _restrict_calls(stack)[-1]
    for name in mi.SEND_PERMISSION_FIELDS:
        assert _permission(allow_call, name) is True, name
    assert _permission(allow_call, "can_send_messages") is True


@pytest.mark.asyncio
async def test_generic_whole_media_restriction_blocks_all_media_keeps_text(
        media_stack):
    stack = media_stack
    stack.bot.seed_member()
    vote, ok = await _apply(
        stack, "whole-media", "media_restrict", match_media=None)
    assert ok
    assert stack.vote_store.get(vote.vote_id).state == VOTE_EXECUTED
    call = _restrict_calls(stack)[0]
    for name in mi.SEND_PERMISSION_FIELDS:
        expected = name in ("can_send_messages", "can_send_polls",
                            "can_add_web_page_previews")
        assert _permission(call, name) is expected, name
    assert _permission(call, "can_send_polls") is True


@pytest.mark.asyncio
async def test_media_allow_restores_only_restricted_kinds_keeps_independent(
        media_stack):
    stack = media_stack
    stack.bot.seed_member()
    origin_vote, ok = await _apply(
        stack, "photo-origin", "media_restrict", match_media="photo")
    assert ok
    assert stack.vote_store.get(origin_vote.vote_id).state == VOTE_EXECUTED

    # A later independent admin restriction on video must survive the shop's
    # reverse; the shop only owns the photo field it removed.
    stack.bot.members[TARGET]["permissions"]["can_send_videos"] = False

    allow_vote, ok = await _apply(
        stack, "photo-allow", "media_allow", duration=None)
    assert ok
    assert stack.vote_store.get(allow_vote.vote_id).state == VOTE_EXECUTED
    calls = _restrict_calls(stack)
    assert len(calls) == 2
    allow_call = calls[-1]
    assert _permission(allow_call, "can_send_photos") is True
    assert _permission(allow_call, "can_send_videos") is False
    assert _permission(allow_call, "can_send_documents") is True
    assert _permission(allow_call, "can_send_audios") is True
    assert _permission(allow_call, "can_send_voice_notes") is True
    assert _permission(allow_call, "can_send_video_notes") is True
    assert _permission(allow_call, "can_send_other_messages") is True
    assert _permission(allow_call, "can_send_messages") is True
    origin = await effects.get_effect(
        stack.db.db,
        model.effect_key("vote:photo-origin:moderation", -1, -1))
    assert origin is not None and origin["state"] == model.EFFECT_REVERTED


@pytest.mark.asyncio
async def test_accumulated_subset_does_not_restore_independent_admin_video(
        media_stack):
    stack = media_stack
    stack.bot.seed_member()
    _photo_vote, ok = await _apply(
        stack, "acc-photo", "media_restrict", match_media="photo")
    assert ok
    assert _permission(_restrict_calls(stack)[-1], "can_send_photos") is False

    # An administrator independently blocks video after the first shop action.
    stack.bot.members[TARGET]["permissions"]["can_send_videos"] = False

    _video_vote, ok = await _apply(
        stack, "acc-video", "media_restrict", match_media="video")
    assert ok
    effect = await effects.get_effect(
        stack.db.db,
        model.effect_key("vote:acc-video:moderation", -1, -1))
    assert effect is not None and effect["state"] == model.EFFECT_APPLIED
    desired = json.loads(effect["desired_json"])
    assert desired["restricted_fields"] == [
        "can_send_photos", "can_send_videos"]
    assert desired["preserved_permissions"]["can_send_photos"] is True
    assert desired["preserved_permissions"]["can_send_videos"] is False

    allow_vote, ok = await _apply(
        stack, "acc-allow", "media_allow", duration=None)
    assert ok
    assert stack.vote_store.get(allow_vote.vote_id).state == VOTE_EXECUTED
    allow_call = _restrict_calls(stack)[-1]
    assert _permission(allow_call, "can_send_photos") is True
    assert _permission(allow_call, "can_send_videos") is False
    assert _permission(allow_call, "can_send_documents") is True
    assert _permission(allow_call, "can_send_messages") is True
    assert stack.bot.members[TARGET]["permissions"]["can_send_videos"] \
        is False


@pytest.mark.asyncio
async def test_accumulated_whole_media_does_not_restore_admin_video(
        media_stack):
    stack = media_stack
    stack.bot.seed_member()
    _photo_vote, ok = await _apply(
        stack, "whole-acc-photo", "media_restrict", match_media="photo")
    assert ok
    stack.bot.members[TARGET]["permissions"]["can_send_videos"] = False

    _whole_vote, ok = await _apply(
        stack, "whole-acc-all", "media_restrict", match_media=None)
    assert ok
    effect = await effects.get_effect(
        stack.db.db,
        model.effect_key("vote:whole-acc-all:moderation", -1, -1))
    assert effect is not None and effect["state"] == model.EFFECT_APPLIED
    desired = json.loads(effect["desired_json"])
    assert set(desired["restricted_fields"]) == {
        "can_send_audios", "can_send_documents", "can_send_photos",
        "can_send_videos", "can_send_video_notes", "can_send_voice_notes",
        "can_send_other_messages"}
    assert desired["preserved_permissions"]["can_send_photos"] is True
    assert desired["preserved_permissions"]["can_send_videos"] is False

    _allow_vote, ok = await _apply(
        stack, "whole-acc-allow", "media_allow", duration=None)
    assert ok
    allow_call = _restrict_calls(stack)[-1]
    assert _permission(allow_call, "can_send_photos") is True
    assert _permission(allow_call, "can_send_videos") is False
    assert _permission(allow_call, "can_send_documents") is True
    assert _permission(allow_call, "can_send_audios") is True
    assert _permission(allow_call, "can_send_voice_notes") is True
    assert _permission(allow_call, "can_send_video_notes") is True
    assert _permission(allow_call, "can_send_other_messages") is True
    assert _permission(allow_call, "can_send_messages") is True


@pytest.mark.asyncio
async def test_accumulated_scope_snapshot_survives_restart(media_stack):
    stack = media_stack
    stack.bot.seed_member()
    _photo_vote, ok = await _apply(
        stack, "restart-acc-photo", "media_restrict", match_media="photo")
    assert ok

    new_db = DatabaseService(stack.path)
    await new_db.initialize()
    shop_grants.install_shop_capabilities()
    new_store = SQLiteShopStore(stack.path)
    new_vote_store = ShopVoteStore(
        stack.path, now_fn=lambda: int(stack.clock["now"]))
    new_lifecycle = ShopVoteLifecycle(
        store=new_vote_store, orders=OrdersAdapter(new_store),
        bot=stack.bot, grants=ActionGrantsVotePort(new_db), db=new_db,
        now_fn=lambda: int(stack.clock["now"]))
    restarted = SimpleNamespace(
        path=stack.path, db=new_db, store=new_store,
        vote_store=new_vote_store, bot=stack.bot,
        lifecycle=new_lifecycle, clock=stack.clock)
    try:
        stack.bot.members[TARGET]["permissions"]["can_send_videos"] = False
        _video_vote, ok = await _apply(
            restarted, "restart-acc-video", "media_restrict",
            match_media="video")
        assert ok
        _allow_vote, ok = await _apply(
            restarted, "restart-acc-allow", "media_allow", duration=None)
        assert ok
        allow_call = _restrict_calls(stack)[-1]
        assert _permission(allow_call, "can_send_photos") is True
        assert _permission(allow_call, "can_send_videos") is False
        assert _permission(allow_call, "can_send_documents") is True
        effect = await effects.get_effect(
            new_db.db,
            model.effect_key("vote:restart-acc-video:moderation", -1, -1))
        assert effect is not None and effect["state"] == model.EFFECT_REVERTED
    finally:
        new_vote_store.close()
        new_store.close()
        await new_db.close()


@pytest.mark.asyncio
async def test_expired_origin_uses_fresh_snapshot_for_admin_video(
        media_stack):
    stack = media_stack
    stack.bot.seed_member()
    _photo_vote, ok = await _apply(
        stack, "expiry-snap-photo", "media_restrict", match_media="photo")
    assert ok
    stack.clock["now"] = NOW + HOUR + 1
    # The shop photo restriction expired, but an independent admin video
    # restriction remains on the member with its own future term.
    stack.bot.members[TARGET] = {
        "status": "restricted", "is_member": True, "until": NOW + 2 * HOUR,
        "permissions": {**ALL_SEND, "can_send_videos": False},
    }

    _video_vote, ok = await _apply(
        stack, "expiry-snap-video", "media_restrict", match_media="video")
    assert ok
    effect = await effects.get_effect(
        stack.db.db,
        model.effect_key("vote:expiry-snap-video:moderation", -1, -1))
    assert effect is not None and effect["state"] == model.EFFECT_APPLIED
    desired = json.loads(effect["desired_json"])
    assert desired["restricted_fields"] == ["can_send_videos"]
    assert desired["preserved_permissions"]["can_send_videos"] is False

    _allow_vote, ok = await _apply(
        stack, "expiry-snap-allow", "media_allow", duration=None)
    assert ok
    allow_call = _restrict_calls(stack)[-1]
    assert _permission(allow_call, "can_send_photos") is True
    assert _permission(allow_call, "can_send_videos") is False
    assert _permission(allow_call, "can_send_messages") is True


@pytest.mark.asyncio
async def test_subset_scope_survives_product_restart(media_stack):
    stack = media_stack
    stack.bot.seed_member()
    _vote, ok = await _apply(
        stack, "restart-origin", "media_restrict", match_media="photo")
    assert ok

    # Reopen the durable stores and construct a fresh lifecycle, as after a
    # process restart; the Telegram member state remains external truth.
    new_db = DatabaseService(stack.path)
    await new_db.initialize()
    shop_grants.install_shop_capabilities()
    new_store = SQLiteShopStore(stack.path)
    new_vote_store = ShopVoteStore(
        stack.path, now_fn=lambda: int(stack.clock["now"]))
    new_lifecycle = ShopVoteLifecycle(
        store=new_vote_store, orders=OrdersAdapter(new_store),
        bot=stack.bot, grants=ActionGrantsVotePort(new_db), db=new_db,
        now_fn=lambda: int(stack.clock["now"]))
    restarted = SimpleNamespace(
        path=stack.path, db=new_db, store=new_store,
        vote_store=new_vote_store, bot=stack.bot,
        lifecycle=new_lifecycle, clock=stack.clock)
    try:
        _allow_vote, ok = await _apply(
            restarted, "restart-allow", "media_allow", duration=None)
        assert ok
        calls = _restrict_calls(stack)
        assert len(calls) == 2
        allow_call = calls[-1]
        assert _permission(allow_call, "can_send_photos") is True
        assert _permission(allow_call, "can_send_videos") is True
        assert _permission(allow_call, "can_send_messages") is True
        origin = await effects.get_effect(
            new_db.db,
            model.effect_key("vote:restart-origin:moderation", -1, -1))
        assert origin is not None and origin["state"] == \
            model.EFFECT_REVERTED
    finally:
        new_vote_store.close()
        new_store.close()
        await new_db.close()


@pytest.mark.asyncio
async def test_expired_subset_restriction_is_not_lifted_or_inherited(
        media_stack):
    stack = media_stack
    stack.bot.seed_member()
    _vote, ok = await _apply(
        stack, "expiry-origin", "media_restrict", match_media="photo")
    assert ok
    restrict_count = len(_restrict_calls(stack))

    # Controlled clock passes the finite term; Telegram expires the restriction.
    stack.clock["now"] = NOW + HOUR + 1
    stack.bot.members[TARGET] = {
        "status": "member", "is_member": True, "until": 0,
        "permissions": dict(ALL_SEND)}

    allow_vote, ok = await _apply(
        stack, "expiry-allow", "media_allow", duration=None)
    assert not ok
    assert stack.vote_store.get(allow_vote.vote_id).state == VOTE_FAILED
    assert len(_restrict_calls(stack)) == restrict_count

    # A later restriction is built from fresh state, not the expired scope.
    _video_vote, ok = await _apply(
        stack, "after-expiry-video", "media_restrict",
        match_media="video")
    assert ok
    calls = _restrict_calls(stack)
    assert len(calls) == restrict_count + 1
    latest = calls[-1]
    assert _permission(latest, "can_send_photos") is True
    assert _permission(latest, "can_send_videos") is False
    assert _permission(latest, "can_send_documents") is True
    assert _permission(latest, "can_send_messages") is True
    effect = await effects.get_effect(
        stack.db.db,
        model.effect_key("vote:after-expiry-video:moderation", -1, -1))
    assert effect is not None
    desired = json.loads(effect["desired_json"])
    assert desired["restricted_fields"] == ["can_send_videos"]


@pytest.mark.asyncio
async def test_subset_restriction_never_overwrites_a_mute(media_stack):
    stack = media_stack
    stack.bot.seed_member(muted=True, until=NOW + HOUR)
    _vote, ok = await _apply(
        stack, "muted-photo", "media_restrict", match_media="photo")
    assert not ok
    assert _restrict_calls(stack) == []
    assert stack.bot.members[TARGET]["permissions"]["can_send_messages"] \
        is False


# ── panel preview / fail-closed handler path ───────────────────────────────
def _panel_values() -> dict:
    return {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 21600, "price_xtr": 25, "label": "6 часов"},
        ],
    }


def _intake_payload(capability: str = "media_restrict") -> str:
    return json.dumps({
        "capability": capability,
        "duration_seconds": 3600,
        "indefinite": False,
        "cadence": None,
        "match_media": None,
        "effect_duration_seconds": None,
        "schedule": None,
        "target_ref": "reply",
        "target_username": "u6003",
        "target_mention": None,
        "reason": None,
        "needs_clarification": False,
        "question": None,
    })


def _panel_plan(match_media: str) -> dict:
    return {
        "action": "reply",
        "request_kind": "managed_service",
        "service_id": "moderation",
        "service_params": {
            "description": "запретить @u6003 присылать медиа на час",
            "duration_seconds": 3600,
            "action": "mute",
            "target_username": "u6003",
            "target_label": None,
            "target_ref": None,
            "relation": "new",
            "indefinite": False,
            "schedule": None,
            "match_media": match_media,
            "effect_duration_seconds": None,
        },
    }


def _panel_stack():
    stack = make_stack(effects=_effects(), values=_panel_values(),
                       usernames={6003: "u6003"})
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    make_intake(stack, payload=_intake_payload())
    return stack


def _reply_message(stack):
    reply = FakeMessage("сообщение цели", user_id=6003, message_id=301,
                        chat_id=CHAT)
    reply.from_user.first_name = "Сергей"
    reply.from_user.username = "u6003"
    return FakeMessage("запретить @u6003 присылать медиа на час",
                       bot=stack.bot, message_id=1008,
                       reply_to_message=reply)


@pytest.fixture(autouse=True)
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


@pytest.mark.asyncio
async def test_panel_photo_only_preview_states_kinds_and_edit_keeps_scope():
    stack = _panel_stack()
    plan = parse_l1_plan(json.dumps(_panel_plan("photo")))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _reply_message(stack)) is True

    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview"
    stored = stack.intake_store.session(session.intake_session_id)
    assert stored is not None and stored.state == "preview"
    intent = dict(stored.intent or {})
    assert intent["match_media"] == "photo"
    assert intent["params"]["match_media"] == "photo"
    preview = dict(stored.preview or {})
    assert preview["action"] == "запретить только фото"
    conditions = str(preview.get("conditions") or "")
    assert "Запретить @u6003 отправлять только фото на 1 час?" in conditions
    assert "медиа" not in conditions
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    # Editing the term keeps the established media subset.
    edited = await stack.intake.edit_field(
        user_id=BUYER, chat_id=CHAT, session_id=session.intake_session_id,
        field=EDIT_FIELD_DURATION, duration_seconds=21600)
    assert edited.status == STATUS_PREVIEW, edited
    assert edited.preview["intent"]["match_media"] == "photo"
    assert edited.preview["action"] == "запретить только фото"
    assert "только фото" in str(edited.preview.get("conditions") or "")


@pytest.mark.asyncio
async def test_panel_generic_media_preview_stays_whole_media():
    stack = _panel_stack()
    plan = parse_l1_plan(json.dumps(_panel_plan("")))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _reply_message(stack)) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    stored = stack.intake_store.session(session.intake_session_id)
    assert stored.state == "preview"
    assert stored.intent.get("match_media") in (None, "")
    assert stored.preview["action"] == "запретить медиа"
    assert "отправлять медиа на 1 час?" in str(
        stored.preview.get("conditions") or "")


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", ["photo,text", "poll"])
async def test_panel_text_or_unknown_filter_fails_closed(raw):
    stack = _panel_stack()
    plan = parse_l1_plan(json.dumps(_panel_plan(raw)))
    assert plan is not None
    assert await panel_handler.execute_service_request(
        plan, _reply_message(stack)) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    stored = stack.intake_store.session(session.intake_session_id)
    assert stored.state == "collecting"
    assert "condition_not_applicable" in stored.missing
    assert not stored.preview
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


def _seed_panel_muted_target(stack, *, until: int):
    """Make the panel test bot expose a real restricted target state."""
    original = stack.bot.get_chat_member

    async def get_chat_member(chat_id, user_id):
        uid = int(user_id)
        if uid == 6003:
            perms = {name: False for name in mi.SEND_PERMISSION_FIELDS}
            return SimpleNamespace(
                status="restricted", is_member=True, until_date=int(until),
                user=SimpleNamespace(id=uid, username="u6003",
                                     first_name="Сергей", last_name="",
                                     is_bot=False),
                **perms)
        return await original(chat_id, user_id)

    stack.bot.get_chat_member = get_chat_member


@pytest.mark.asyncio
async def test_panel_media_preview_refuses_term_absorbed_by_active_mute():
    stack = _panel_stack()
    now_ts = int(stack.intake._now())
    _seed_panel_muted_target(stack, until=now_ts + 2 * HOUR)
    plan = parse_l1_plan(json.dumps(_panel_plan("photo")))
    assert plan is not None
    message = _reply_message(stack)
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    stored = stack.intake_store.session(session.intake_session_id) \
        if session is not None else None
    assert stored is None or stored.state != "preview"
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []
    texts = [str(item[0]) for item in message.answers]
    texts += [str(item[0]) for item in message.edited]
    assert any("полностью поглощается мутом" in text for text in texts), texts


@pytest.mark.asyncio
async def test_panel_media_preview_shows_independent_remainder_after_mute():
    stack = _panel_stack()
    now_ts = int(stack.intake._now())
    _seed_panel_muted_target(stack, until=now_ts + HOUR)
    plan_data = _panel_plan("photo")
    plan_data["service_params"]["duration_seconds"] = 21600
    plan_data["service_params"]["description"] = (
        "запретить @u6003 присылать фото на 6 часов")
    plan = parse_l1_plan(json.dumps(plan_data))
    assert plan is not None
    message = _reply_message(stack)
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    stored = stack.intake_store.session(session.intake_session_id)
    assert stored.state == "preview"
    conditions = str((stored.preview or {}).get("conditions") or "")
    assert "действует мут ещё 1 ч" in conditions, conditions
    assert "действовать ещё 5 ч" in conditions, conditions
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    # If the mute grows so it absorbs the whole term before payment, confirm
    # refuses before creating an order/invoice.
    _seed_panel_muted_target(stack, until=now_ts + 7 * HOUR)
    result = await stack.intake.confirm(
        user_id=BUYER, chat_id=CHAT,
        session_id=session.intake_session_id,
        expected_fingerprint=str(stored.preview.get("fingerprint") or ""))
    assert result.status == "unavailable", result
    assert result.reason == "target_other_restriction"
    assert "полностью поглощается мутом" in result.text
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []
