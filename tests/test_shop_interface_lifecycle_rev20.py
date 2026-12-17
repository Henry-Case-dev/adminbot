"""SHOP-INTERFACE-LIFECYCLE-01 rev20 — intake ambiguity + forum resend.

Two re-review blockers on 202ddd16d:

* intake preview must not preselect the first of several exact-duration tiers
  for moderation or personality vote;
* a checkout re-sent after an edit failure must keep its forum topic
  (``message_thread_id``) and topic window.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_moderation_intent import ReplyTarget
from tests.test_moderation_interaction_live_01 import _payload
from tests.test_shop_interface_lifecycle_rev8 import (
    _durable,
    _plan,
    _stack,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    FakeCallback,
    FakeMessage,
    add_effect,
    make_intake,
    make_stack,
    settings_values,
)
from tests.test_shop_window_lifecycle_02 import ControlledBot


def _vote_stack(values):
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY_VOTE)
    stack = make_stack(effects=effects, values=values)
    bot = ControlledBot()
    stack.bot = bot
    stack.service.bot = bot
    panel_handler.setup_shop_panel(stack.service)
    return stack


def _reply():
    return ReplyTarget(user_id=5005, username="u5005", name="Лёха",
                       message_id=77)


def _duplicate_values():
    values = settings_values()
    values["shop.products.moderation.pricing_mode"] = "tiers"
    values["shop.products.moderation.tiers"] = [
        {"tier_id": "m70", "name": "Час 70", "duration_seconds": 3600,
         "price_xtr": 70, "order": 0},
        {"tier_id": "m90", "name": "Час 90", "duration_seconds": 3600,
         "price_xtr": 90, "order": 1},
    ]
    values["shop.products.personality_vote.pricing_mode"] = "tiers"
    values["shop.products.personality_vote.tiers"] = [
        {"tier_id": "v150", "name": "Час 150", "duration_seconds": 3600,
         "price_xtr": 150, "order": 0},
        {"tier_id": "v180", "name": "Час 180", "duration_seconds": 3600,
         "price_xtr": 180, "order": 1},
    ]
    return values


def _options_by_tier(outcome):
    options = (outcome.preview or {}).get("duration_options") or []
    return {str(item.get("tier_id") or ""): item for item in options}


@pytest.mark.asyncio
async def test_intake_moderation_duplicate_exact_uses_chooser(tmp_path):
    stack = _stack(_duplicate_values())
    store = _durable(stack, tmp_path, [NOW])
    intake = make_intake(stack, payload=_payload("mute", 3600))
    try:
        outcome = await intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на час", reply=_reply(),
            duration_seconds=3600)
        assert outcome.status == "clarification", outcome
        assert "Есть несколько тарифов" in outcome.question
        options = _options_by_tier(outcome)
        assert set(options) >= {"m70", "m90"}
        assert "70" in options["m70"]["price_text"]
        assert "90" in options["m90"]["price_text"]
        assert "Стоимость: 70" not in outcome.text
        assert stack.store.list_by_user(BUYER) == []

        chosen = await intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=outcome.session_id,
            field="duration", duration_seconds=3600, tier_id="m90")
        assert chosen.status == "preview", chosen
        assert int(chosen.preview.get("price_xtr") or 0) == 90
        assert "90 ★. При отклонении голосования — возврат." in chosen.text
        # Merged seam: a new vote is quorum-free, so neither the duplicate
        # chooser nor the resulting preview may reintroduce quorum wording.
        assert "кворум" not in (outcome.text + outcome.question).lower()
        assert "кворум" not in chosen.text.lower()
        stored_session = stack.intake._store.session(chosen.session_id)
        assert stored_session.intent.get("tier_id") == "m90", \
            stored_session.intent
        confirmed = await intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=chosen.session_id,
            expected_fingerprint=str(
                (chosen.preview or {}).get("fingerprint") or ""))
        assert confirmed.status == "purchased", confirmed
        assert len(stack.bot.invoices) == 1
        assert stack.bot.invoices[0]["prices"][0].amount == 90
        order = stack.orders.store.get(confirmed.order_id)
        assert order is not None
        assert order.quote is not None
    finally:
        store.close()
        if getattr(stack, "intake_store", None) is not None:
            stack.intake_store.close()


@pytest.mark.asyncio
async def test_intake_personality_duplicate_exact_uses_chooser(tmp_path):
    stack = _vote_stack(_duplicate_values())
    store = _durable(stack, tmp_path, [NOW])
    intake = make_intake(stack)
    try:
        outcome = await intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="personality_vote",
            text="Сделай бота спокойным", duration_seconds=3600)
        assert outcome.status == "clarification", outcome
        assert "Есть несколько тарифов" in outcome.question
        options = _options_by_tier(outcome)
        assert set(options) >= {"v150", "v180"}
        assert [b for b in (outcome.preview or {}).get("duration_options", [])
                if b.get("tier_id") == "v180"]

        chosen = await intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=outcome.session_id,
            field="duration", duration_seconds=3600, tier_id="v180")
        assert chosen.status == "preview", chosen
        assert int(chosen.preview.get("price_xtr") or 0) == 180
        assert "Стоимость: 180 ★." in chosen.text
        assert "кворум" not in (outcome.text + outcome.question).lower()
        assert "кворум" not in chosen.text.lower()
        confirmed = await intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=chosen.session_id,
            expected_fingerprint=str(
                (chosen.preview or {}).get("fingerprint") or ""))
        assert confirmed.status == "purchased", confirmed
        assert stack.bot.invoices[0]["prices"][0].amount == 180
        assert stack.store.list_by_user(BUYER)
    finally:
        store.close()
        if getattr(stack, "intake_store", None) is not None:
            stack.intake_store.close()


@pytest.mark.asyncio
async def test_handler_ifd_callback_carries_duplicate_tier_id(tmp_path):
    stack = _stack(_duplicate_values())
    store = _durable(stack, tmp_path, [NOW])
    intake = make_intake(stack, payload=_payload("mute", 3600))
    try:
        message = FakeMessage("Заткнуть Лёху на час", bot=stack.bot,
                              message_id=921)
        message.reply_to_message = SimpleNamespace(
            message_id=77, text="сообщение",
            from_user=SimpleNamespace(
                id=5005, username="u5005", first_name="Лёха",
                last_name="", is_bot=False))
        await panel_handler.execute_service_request(
            _plan("moderation", description="Заткнуть Лёху",
                  duration_seconds=3600), message)
        session = store.get(CHAT, BUYER)
        assert session is not None
        assert session.stage == "awaiting_edit_duration"
        sent = stack.bot.sent[-1]
        callbacks = [button.callback_data
                     for row in sent["reply_markup"].inline_keyboard
                     for button in row if button.callback_data]
        assert any(item.endswith(":m90") for item in callbacks)
        chosen = next(item for item in callbacks if item.endswith(":m90"))
        await panel_handler.shop_panel_callback(
            FakeCallback(chosen, bot=stack.bot))
        current = store.get(CHAT, BUYER)
        assert current is not None and current.stage == "intake_preview"
        assert "90 ★. При отклонении голосования — возврат." in stack.bot.edited[-1]["text"], \
            stack.bot.edited[-1]["text"]
        assert stack.store.list_by_user(BUYER) == []
    finally:
        store.close()
        if getattr(stack, "intake_store", None) is not None:
            stack.intake_store.close()


@pytest.mark.asyncio
async def test_forum_topic_survives_session_resend_after_edit_failure(
        tmp_path):
    stack = _stack()
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    try:
        store.register_window(CHAT, BUYER, 501, thread_id=11)
        store.register_window(CHAT, BUYER, 502, thread_id=22)
        session = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview", panel_message_id=500,
            thread_id=11)
        session.description = "Будь дерзким"
        session.session_message_id = 700
        assert store.save(session) is not None
        stack.bot.fail_edit_ids.add(700)
        callback_message = FakeMessage("", bot=stack.bot, message_id=700)
        callback_message.message_thread_id = 11
        callback_message.is_topic_message = True
        callback_message.chat.is_forum = True
        callback = FakeCallback(
            f"sp:e:{session.token}", bot=stack.bot, message=callback_message)
        await panel_handler.shop_panel_callback(callback)

        resent = [sent for sent in stack.bot.sent
                  if sent.get("chat_id") == CHAT]
        assert resent, "the failed edit must produce a replacement message"
        assert resent[-1].get("message_thread_id") == 11
        refreshed = store.by_token_any(session.token)
        assert refreshed is not None
        assert refreshed.session_message_id not in (None, 700)
        # The replacement stays in topic 11; topic 22's window is untouched.
        assert store.window(CHAT, BUYER, thread_id=11).message_id == 501
        assert store.window(CHAT, BUYER, thread_id=22).message_id == 502
    finally:
        store.close()
