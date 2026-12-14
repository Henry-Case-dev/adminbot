"""MODERATION-FINAL-ACCEPT-01 — L1 media plan must reach the real checkout.

Independent executor evidence ``virtual-semantic-executor-030696f`` (P2): the
real L1 planner read «запрети @u6003 присылать фото и видео на двое суток» as
``action=mute`` + ``match_media="photo,video"`` (its action vocabulary has no
media-restriction value), while the specialized intake correctly named
``media_restrict``.  The established L1 filter was then re-applied to that
capability, which has no per-kind field, and the checkout dead-ended with
``condition_not_applicable`` — no preview, no ``sp:ic``, no order/invoice/vote.

The authoritative semantics: a finite mute narrowed to media kinds is a media
restriction.  ``media_restrict`` keeps the named media subset as the actual
restriction scope (blocking only those granular permission fields), and keeps
text allowed.  A generic whole-media marker or the complete set still means
whole media.  A real standing delete (``delete_new_messages``) keeps its
formal single-kind filter, and a plain mute without a filter is unchanged.

The handler-level cases use the real panel handler, the real durable intake and
the real rendered ``sp:ic`` callback; only the model response and the Telegram
transport boundary are simulated.
"""
from __future__ import annotations

import json

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_moderation_intent as mi
from services.direct_l1 import parse_l1_plan
from tests.test_shop_natural_purchase import _effects
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    _INTAKE_STORES,
    FakeMessage,
    make_intake,
    make_stack,
)

CHAT_ID = CHAT

#: The exact structured L1 plan recorded by the independent executor for P2.
P2_L1_RAW = {
    "action": "reply",
    "request_kind": "managed_service",
    "service_id": "moderation",
    "service_params": {
        "description": "запретить @u6003 присылать фото и видео на двое суток",
        "duration_seconds": 172800,
        "action": "mute",
        "target_username": "u6003",
        "target_label": None,
        "target_ref": None,
        "relation": "new",
        "indefinite": False,
        "schedule": None,
        "match_media": "photo,video",
        "effect_duration_seconds": None,
    },
}

#: The exact deployed 2.58.345 L1 plan for P2
#: (``evidence/virtual-semantic-executor-2.58.345``: live-journey llm_raw line
#: 51 and MANIFEST P2 ``l1_raw``).  The model joined two enum kinds with an
#: underscore instead of a comma and emitted the admin_action route with no
#: service_id.  Deployed 2.58.345 kept ``photo_video`` as one unknown token and
#: dead-ended the preview with ``condition_not_applicable``.
P2_L1_RAW_UNDERSCORE = {
    "action": "reply",
    "delivery": "chat",
    "request_kind": "admin_action",
    "service_id": "",
    "service_params": {
        "description": "запрет присылать фото и видео участнику @u6003 "
                       "на двое суток",
        "duration_seconds": 172800,
        "action": "mute",
        "target_username": "u6003",
        "target_label": None,
        "target_ref": None,
        "relation": "new",
        "indefinite": False,
        "schedule": None,
        "match_media": "photo_video",
        "effect_duration_seconds": None,
    },
}

#: The specialized intake parse recorded for the same turn (already correct).
P2_INTAKE_PAYLOAD = json.dumps({
    "capability": "media_restrict",
    "duration_seconds": 172800,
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


def _values() -> dict:
    return {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 21600, "price_xtr": 25, "label": "6 часов"},
            {"duration_seconds": 86400, "price_xtr": 50, "label": "1 день"},
            {"duration_seconds": 172800, "price_xtr": 75, "label": "2 дня"},
            {"duration_seconds": 604800, "price_xtr": 100, "label": "7 дней"},
        ],
    }


def _setup(*, payload: str, usernames: dict[int, str] | None = None):
    stack = make_stack(effects=_effects(), values=_values(),
                       usernames=usernames or {6003: "u6003"})
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    make_intake(stack, payload=payload)
    return stack


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def _target_message(*, user_id: int = 6003, username: str = "u6003",
                    label: str = "Тест", message_id: int = 301) -> FakeMessage:
    reply = FakeMessage("сообщение цели", user_id=user_id,
                        message_id=message_id, chat_id=CHAT_ID)
    reply.from_user.first_name = label
    reply.from_user.username = username
    return reply


def _callbacks(markup) -> list[str]:
    if markup is None:
        return []
    keyboard = getattr(markup, "inline_keyboard", None) or []
    return [str(button.callback_data) for row in keyboard for button in row
            if getattr(button, "callback_data", None)]


def _last_callbacks(stack) -> list[str]:
    for batch in (stack.bot.sent, stack.bot.edited):
        for item in reversed(batch):
            callbacks = _callbacks(item.get("reply_markup"))
            if callbacks:
                return callbacks
    return []


def _plan(raw: dict):
    plan = parse_l1_plan(json.dumps(raw))
    assert plan is not None
    return plan


@pytest.mark.parametrize("l1_raw", [P2_L1_RAW, P2_L1_RAW_UNDERSCORE],
                         ids=["comma-managed-service",
                              "underscore-admin-action"])
@pytest.mark.asyncio
async def test_l1_media_filter_reaches_media_restrict_preview(l1_raw):
    """P2: the frozen L1 plan must produce a real media_restrict checkout."""
    stack = _setup(payload=P2_INTAKE_PAYLOAD)
    plan = _plan(l1_raw)
    message = FakeMessage(
        "Бот, запрети @u6003 присылать фото и видео на двое суток",
        bot=stack.bot, message_id=1008, reply_to_message=_target_message())

    assert await panel_handler.execute_service_request(plan, message) is True

    session = panel_handler._sessions.get(CHAT_ID, BUYER)
    assert session is not None
    assert session.stage == "intake_preview"
    stored = stack.intake_store.session(session.intake_session_id)
    assert stored is not None
    assert stored.state == "preview"
    assert not stored.missing
    intent = dict(stored.intent or {})
    assert intent.get("capability") == "media_restrict"
    # The named photo/video subset is preserved as the actual restriction
    # scope (not widened to every media kind).
    assert intent.get("match_media") == "photo,video"
    params = dict(intent.get("params") or {})
    assert params.get("capability") == "media_restrict"
    assert params.get("match_media") == "photo,video"
    assert int(params.get("duration_seconds")) == 172800
    assert int(params.get("target_user_id")) == 6003
    assert "condition_not_applicable" not in stored.missing

    preview = dict(stored.preview or {})
    assert preview.get("intent", {}).get("capability") == "media_restrict"
    assert int(preview.get("duration_seconds")) == 172800
    assert int(preview.get("price_xtr")) == 75
    action = str(preview.get("action") or "").lower()
    assert action == "запретить только фото и видео"
    assert "только фото и видео" in str(
        preview.get("conditions") or "")

    callbacks = _last_callbacks(stack)
    assert any(callback.startswith(f"sp:ic:{session.token}")
               for callback in callbacks), callbacks
    # Nothing was charged or executed by the preview itself.
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_real_delayed_delete_keeps_its_formal_media_filter():
    """Negative: a standing delete rule keeps its per-kind condition."""
    payload = json.dumps({
        "capability": "delete_new_messages", "duration_seconds": 3600,
        "cadence": 1, "match_media": "photo", "target_ref": "reply",
        "needs_clarification": False})
    stack = _setup(payload=payload)
    plan = _plan({
        "action": "reply",
        "request_kind": "managed_service",
        "service_id": "moderation",
        "service_params": {
            "description": "удаляй его фото час",
            "duration_seconds": 3600,
            "action": "delete_new_messages",
            "target_username": "u6003",
            "relation": "new",
            "match_media": "photo",
        },
    })
    message = FakeMessage("удаляй его фото час", bot=stack.bot,
                          message_id=1010,
                          reply_to_message=_target_message())

    assert await panel_handler.execute_service_request(plan, message) is True

    session = panel_handler._sessions.get(CHAT_ID, BUYER)
    stored = stack.intake_store.session(session.intake_session_id)
    assert stored.state == "preview"
    intent = dict(stored.intent or {})
    assert intent.get("capability") == "delete_new_messages"
    assert intent.get("match_media") == "photo"
    assert "только фото" in str(stored.preview.get("conditions") or "")


@pytest.mark.asyncio
async def test_real_delayed_delete_rejects_compound_media_filter():
    """Negative: a joined filter is not widened into a standing delete rule."""
    payload = json.dumps({
        "capability": "delete_new_messages", "duration_seconds": 3600,
        "cadence": 1, "match_media": None, "target_ref": "reply",
        "needs_clarification": False})
    stack = _setup(payload=payload)
    plan = _plan({
        "action": "reply",
        "request_kind": "managed_service",
        "service_id": "moderation",
        "service_params": {
            "description": "удаляй его фото и видео час",
            "duration_seconds": 3600,
            "action": "delete_new_messages",
            "target_username": "u6003",
            "relation": "new",
            "match_media": "photo_video",
        },
    })
    message = FakeMessage("удаляй его фото и видео час", bot=stack.bot,
                          message_id=1012,
                          reply_to_message=_target_message())

    assert await panel_handler.execute_service_request(plan, message) is True

    session = panel_handler._sessions.get(CHAT_ID, BUYER)
    stored = stack.intake_store.session(session.intake_session_id)
    assert stored.state == "collecting"
    assert "condition_invalid" in stored.missing
    assert not stored.preview
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_plain_mute_without_filter_is_unchanged():
    """Negative: an ordinary mute is not turned into a media restriction."""
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_ref": "reply", "needs_clarification": False})
    stack = _setup(payload=payload)
    plan = _plan({
        "action": "reply",
        "request_kind": "managed_service",
        "service_id": "moderation",
        "service_params": {
            "description": "замьютить его на час",
            "duration_seconds": 3600,
            "action": "mute",
            "target_username": "u6003",
            "relation": "new",
            "match_media": "",
        },
    })
    message = FakeMessage("замьютить его на час", bot=stack.bot,
                          message_id=1011,
                          reply_to_message=_target_message())

    assert await panel_handler.execute_service_request(plan, message) is True

    session = panel_handler._sessions.get(CHAT_ID, BUYER)
    stored = stack.intake_store.session(session.intake_session_id)
    assert stored.state == "preview"
    intent = dict(stored.intent or {})
    assert intent.get("capability") == "mute"
    assert intent.get("match_media") in (None, "")


def _target():
    return mi.ReplyTarget(user_id=6003, name="Тест", username="u6003")


def _build(capability: str, *, match_media: str = "",
           duration: int | None = 172800, schedule=None):
    return mi.build_intent(
        mi.ParsedIntent(capability=capability, duration_seconds=duration,
                        match_media=match_media, schedule=schedule),
        reply=None, buyer_user_id=1, fallback_seconds=None,
        max_seconds=366 * 86400, proposal_text="test", target=_target())


def test_intent_builder_preserves_media_filter_on_media_restrict():
    intent, reason, _missing = _build("media_restrict",
                                      match_media="photo,video")
    assert reason == ""
    assert intent is not None
    assert intent.capability == "media_restrict"
    assert intent.match_media == "photo,video"


def test_intent_builder_treats_media_limited_mute_as_media_restrict():
    intent, reason, _missing = _build("mute", match_media="photo,video")
    assert reason == ""
    assert intent is not None
    assert intent.capability == "media_restrict"
    assert intent.match_media == "photo,video"


def test_intent_builder_does_not_widen_a_text_only_filter():
    intent, reason, missing = _build("media_restrict", match_media="text")
    assert intent is None
    assert reason == "condition_not_applicable"
    assert missing == ()


#: Real L1 output joins kinds into one token; the closed enum vocabulary also
#: names the kinds in Russian in the specialized prompt.  Both spellings and
#: the common separators must resolve to the same canonical media set.
JOINED_MEDIA_FILTERS = (
    "photo,video", "photo video", "photo_video", "video_photo",
    "photo-video", "photo/video", "photo - video", "photo _ video",
    "фото_видео", "фото и видео", "фото - видео", "фото _ видео",
    "photo+video", "photo;video", "photo|video", "photo&video",
    "photo\\video", "video_note_photo", "video_note - photo",
)


@pytest.mark.parametrize("raw", JOINED_MEDIA_FILTERS)
def test_intent_builder_recognizes_joined_media_kinds(raw):
    expected = ("photo,video_note" if "video_note" in raw
                else "photo,video")
    intent, reason, _missing = _build("media_restrict", match_media=raw)
    assert reason == ""
    assert intent is not None
    assert intent.capability == "media_restrict"
    assert intent.match_media == expected

    intent, reason, _missing = _build("mute", match_media=raw)
    assert reason == ""
    assert intent is not None
    assert intent.capability == "media_restrict"
    assert intent.match_media == expected


@pytest.mark.parametrize("raw,expected", [
    ("video_note", "video_note"),
    ("photo_video_note", "photo,video_note"),
])
def test_intent_builder_keeps_real_underscore_media_kinds(raw, expected):
    """``video_note`` is one enum member, not a joined ``video`` + ``note``."""
    intent, reason, _missing = _build("media_restrict", match_media=raw)
    assert reason == ""
    assert intent is not None
    assert intent.capability == "media_restrict"
    assert intent.match_media == expected


@pytest.mark.parametrize("raw", ["photos-with-cats", "photo_video_cats",
                                 "photo;text", "poll", "photo,poll",
                                 "unknown_kind"])
def test_intent_builder_rejects_unknown_media_filter(raw):
    intent, reason, missing = _build("media_restrict", match_media=raw)
    assert intent is None
    assert reason == "condition_not_applicable"
    assert missing == ()

    intent, reason, _missing = _build("mute", match_media=raw)
    assert intent is None
    assert reason == "condition_not_applicable"


def test_delete_new_messages_rejects_joined_media_filter():
    """A standing delete rule accepts exactly one formal kind, not a join."""
    intent, reason, _missing = _build("delete_new_messages",
                                      match_media="photo_video")
    assert intent is None
    assert reason == "condition_invalid"

    intent, reason, _missing = _build("delete_new_messages",
                                      match_media="photo")
    assert reason == ""
    assert intent is not None
    assert intent.match_media == "photo"
