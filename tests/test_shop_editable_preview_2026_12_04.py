"""Editable pre-confirmation for shop services (owner directive §6).

The card is checked through the real panel callbacks and draft store, not
through a private helper: one message is edited in place, every field edit
re-prices on the server, and a button from the old card cannot confirm the
new addressee/term/action. A published proposal stays immutable.
"""
from __future__ import annotations

import json

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    OTHER,
    _INTAKE_STORES,
    add_effect,
    make_intake,
    make_stack,
    pending_answer,
    settings_values,
)
from tests.test_shop_natural_purchase import make_service_plan

MODERATION_TIERS = [
    {"duration_seconds": 3600, "price_xtr": 50, "label": "1 час"},
    {"duration_seconds": 7200, "price_xtr": 90, "label": "2 часа"},
]


def _effects(products=(ProductKey.MODERATION,)) -> ShopEffectRegistry:
    effects = ShopEffectRegistry()
    for product in products:
        add_effect(effects, product)
    return effects


def _stack(values=None, products=(ProductKey.MODERATION,)):
    values = values or settings_values()
    values["shop.products.moderation.tiers"] = list(MODERATION_TIERS)
    # A duration grid cannot price a one-shot action (owner 2026-12-10 §6);
    # this fixture exercises the editable card, so give the one-shot actions
    # their own explicit fixed price.
    for action in ("kick", "delete_message"):
        values[f"shop.moderation.actions.{action}.pricing_mode"] = "fixed"
        values[f"shop.moderation.actions.{action}.price_xtr"] = 10
    stack = make_stack(effects=_effects(products), values=values)
    panel_handler.setup_shop_panel(stack.service)
    panel_handler.reset_shop_panel_state()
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


def _markup(message) -> list:
    if isinstance(message, dict):
        entry = message
    else:
        entries = getattr(message, "edited", None) or message.answers
        entry = entries[-1]
    if isinstance(entry, tuple):
        _, entry = entry
    markup = entry.get("reply_markup")
    return list(markup.inline_keyboard) if markup is not None else []


def _buttons(message) -> list:
    return [button for row in _markup(message) for button in row]


def _labels(message) -> list[str]:
    return [button.text for button in _buttons(message)]


def _callbacks(message) -> list[str]:
    return [button.callback_data for button in _buttons(message)
            if button.callback_data]


def _confirm_data(message) -> str:
    for data in _callbacks(message):
        if str(data).startswith("sp:ic:"):
            return str(data)
    raise AssertionError("no intake confirm button on the card")


def _duration_data(message, seconds: int) -> str:
    for data in _callbacks(message):
        parts = str(data).split(":")
        # sp:ifd:<token>:<seconds>[:<tier_id>]
        if (str(data).startswith("sp:ifd:") and len(parts) >= 4
                and parts[3] == str(int(seconds))):
            return str(data)
    raise AssertionError(f"no duration {seconds} button on the card")


def _field_data(message, field: str) -> str:
    suffix = f":{field}"
    for data in _callbacks(message):
        if str(data).startswith("sp:if:") and str(data).endswith(suffix):
            return str(data)
    raise AssertionError(f"no field {field} button on the card")


async def _open_field(stack, field: str) -> str:
    """Owner §5: all three editors open through the single "Изменить"."""
    from tests.test_shop_panel import FakeCallback
    for data in _callbacks(stack.bot.edited[-1]):
        if str(data).startswith("sp:ie:"):
            await panel_handler.shop_panel_callback(
                FakeCallback(str(data), bot=stack.bot))
            return _field_data(stack.bot, field)
    raise AssertionError("no Изменить button on the card")


def _target_message(user_id=5005, username="u5005", name="Лёха",
                    message_id=77):
    from tests.test_shop_panel import FakeMessage
    target = FakeMessage("target", user_id=user_id, message_id=message_id)
    target.from_user = __import__("types").SimpleNamespace(
        id=int(user_id), username=username, first_name=name, last_name="",
        is_bot=False)
    return target


def _mute_json(duration=3600):
    # Structured reply handle: the resolved target comes from the replied
    # message (ADDRESSEE-RESOLUTION-01), not from a display-name mention.
    return json.dumps({"capability": "mute",
                       "duration_seconds": int(duration),
                       "target_ref": "reply",
                       "needs_clarification": False})


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", [
    "awaiting_edit_target", "awaiting_edit_duration", "awaiting_edit_action"])
async def test_ordinary_chat_in_edit_stage_is_not_pre_l1_intercepted(stage):
    """Owner §40 / acceptance N: an open edit prompt is not a text mode.

    Ordinary chat in a one-field edit stage must reach L1/Writer, not be
    consumed as an edit and repeat the order question.
    """
    stack = _stack()
    make_intake(stack, payload=_mute_json())
    from tests.test_shop_panel import FakeMessage

    session = panel_handler._sessions.create(
        chat_id=CHAT, user_id=BUYER, product_key=ProductKey.MODERATION,
        duration_seconds=3600, stage=stage, panel_message_id=700)
    session.session_message_id = 701
    session.intake_session_id = "intake-regression"
    edited_before = list(stack.bot.edited)

    ordinary = FakeMessage("расскажи анекдот", bot=stack.bot, message_id=702)
    assert panel_handler._pending_session_accepts_text(ordinary, session) is False
    assert await panel_handler._shop_panel_pending_input(ordinary) is False
    assert session.stage == stage
    assert list(stack.bot.edited) == edited_before, (
        "ordinary chat repeated the order question")

    # An explicit reply to the live checkout question is still an answer.
    answer = FakeMessage("на час", bot=stack.bot, message_id=703,
                         reply_to_message=__import__("types").SimpleNamespace(
                             message_id=701))
    assert panel_handler._pending_session_accepts_text(answer, session) is True


@pytest.mark.asyncio
async def test_preview_card_offers_confirm_per_field_edit_and_cancel():
    stack = _stack()
    make_intake(stack, payload=_mute_json())
    from tests.test_shop_panel import FakeCallback, FakeMessage
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    reply = FakeMessage("Заткнуть Лёху на час", bot=stack.bot,
                        reply_to_message=_target_message())
    await panel_handler.shop_panel_pending_input(reply)
    card = stack.bot.edited[-1]
    assert card["text"].startswith("Замутить @u5005 на 1 час?")
    assert "Действие:" not in card["text"]
    assert "50 ★. При отклонении голосования — возврат." in card["text"]
    assert _labels(stack.bot) == ["Оплатить 50 ★", "Изменить", "Отмена"]
    # The confirm callback pins both the shown price and the material state.
    data = _confirm_data(stack.bot)
    assert len(data.split(":")) == 4
    assert len(data.split(":")[3]) >= 8


@pytest.mark.asyncio
async def test_edit_duration_updates_same_card_and_rejects_stale_confirm():
    stack = _stack()
    make_intake(stack, payload=_mute_json())
    from tests.test_shop_panel import FakeCallback, FakeMessage
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    reply = FakeMessage("Заткнуть Лёху на час", bot=stack.bot,
                        reply_to_message=_target_message())
    await panel_handler.shop_panel_pending_input(reply)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview"
    card_message_id = session.session_message_id
    old_confirm = _confirm_data(stack.bot)

    field = FakeCallback(await _open_field(stack, "duration"), bot=stack.bot)
    await panel_handler.shop_panel_callback(field)
    assert session.stage == "intake_fields"
    assert "Выбери новый срок" in stack.bot.edited[-1]["text"]

    choose = FakeCallback(_duration_data(stack.bot, 7200), bot=stack.bot)
    await panel_handler.shop_panel_callback(choose)
    assert session.session_message_id == card_message_id
    latest = stack.bot.edited[-1]
    assert latest["text"].startswith("Замутить @u5005 на 2 часа?")
    assert "90 ★" in latest["text"]
    new_confirm = _confirm_data(stack.bot)
    assert new_confirm != old_confirm

    stale = FakeCallback(old_confirm, bot=stack.bot)
    await panel_handler.shop_panel_callback(stale)
    assert stale.answers[-1]["show_alert"] is True
    assert "изменились" in stale.answers[-1]["text"]
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []

    fresh = FakeCallback(new_confirm, bot=stack.bot)
    await panel_handler.shop_panel_callback(fresh)
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 90


@pytest.mark.asyncio
async def test_edit_addressee_button_uses_reply_identity_and_edits_in_place():
    def dynamic(messages):
        text = str(messages[-1].get("content") or "")
        if "Изменяемое поле: target" in text:
            # The corrected addressee is the replied message's author; the
            # inflected wording is understood semantically by the model.
            return json.dumps({"target_mention": "Алину",
                               "needs_clarification": False})
        return json.dumps({"capability": "mute", "duration_seconds": 3600,
                           "target_ref": "reply",
                           "needs_clarification": False})

    stack = _stack()
    make_intake(stack, payload=dynamic)
    from tests.test_shop_panel import FakeCallback, FakeMessage
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    reply = FakeMessage("Заткнуть Лёху на час", bot=stack.bot,
                        reply_to_message=_target_message())
    await panel_handler.shop_panel_pending_input(reply)
    session = panel_handler._sessions.get(CHAT, BUYER)
    card_message_id = session.session_message_id

    choose_field = FakeCallback(await _open_field(stack, "target"),
                                bot=stack.bot)
    await panel_handler.shop_panel_callback(choose_field)
    assert session.stage == "awaiting_edit_target"
    prompt = stack.bot.edited[-1]["text"]
    # A reply is an alternative, not the only way: the prompt must offer the
    # explicit @username/name/ID answer too.
    assert "@username" in prompt and "ID" in prompt
    assert "ответь на его сообщение" in prompt

    alina = _target_message(user_id=6006, username="alina", name="Алина",
                            message_id=88)
    edit = FakeMessage("нет, Алину", bot=stack.bot, reply_to_message=alina)
    await panel_handler.shop_panel_pending_input(edit)
    assert session.stage == "intake_preview"
    assert session.session_message_id == card_message_id
    latest = stack.bot.edited[-1]
    assert latest["text"].startswith("Замутить @u6006 на 1 час?")
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_edit_action_button_keeps_choice_and_asks_only_missing_fields():
    def dynamic(messages):
        text = str(messages[-1].get("content") or "")
        if "Изменяемое поле: duration" in text:
            return json.dumps({"capability": "mute",
                               "duration_seconds": 3600,
                               "target_mention": "",
                               "needs_clarification": False})
        return json.dumps({"capability": "delete_message",
                           "needs_clarification": False})

    stack = _stack()
    make_intake(stack, payload=dynamic)
    from tests.test_shop_panel import FakeCallback, FakeMessage
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    reply = FakeMessage("Удали это сообщение", bot=stack.bot,
                        reply_to_message=_target_message())
    await panel_handler.shop_panel_pending_input(reply)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert "Удалить сообщение" in stack.bot.edited[-1]["text"]

    # Formal capability button, not a phrase matcher.
    action = FakeCallback(f"sp:ifa:{session.token}:mute", bot=stack.bot)
    await panel_handler.shop_panel_callback(action)
    assert session.stage == "awaiting_edit_target"
    # Switching delete_message -> mute loses the person (a message id is not a
    # participant) and the term; the card asks both genuinely missing fields
    # instead of inventing identity or silently dropping the change.
    asked = stack.bot.edited[-1]["text"].lower()
    assert "ответь на его сообщение" in asked
    assert "на какой срок" in asked
    assert "какое действие" not in asked

    target_message = _target_message()
    edit_target = FakeMessage("этот участник", bot=stack.bot,
                              reply_to_message=target_message)
    await panel_handler.shop_panel_pending_input(edit_target)
    assert session.stage == "awaiting_edit_duration"
    assert "На какой срок" in stack.bot.edited[-1]["text"]

    edit_duration = FakeMessage("на час", bot=stack.bot)
    # A non-reply edit text is ambiguous pre-L1: it now reaches the shop only
    # through the L1 `relation=edit` route, which calls the same editor.
    assert await panel_handler.execute_service_request(
        make_service_plan("moderation", description="на час",
                          duration_seconds=3600, relation="edit"),
        edit_duration) is True
    assert session.stage == "intake_preview"
    latest = stack.bot.edited[-1]
    assert latest["text"].startswith("Замутить @u5005 на 1 час?")
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_cancel_after_edits_creates_no_order_or_invoice():
    stack = _stack()
    make_intake(stack, payload=_mute_json())
    from tests.test_shop_panel import FakeCallback, FakeMessage
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    reply = FakeMessage("Заткнуть Лёху на час", bot=stack.bot,
                        reply_to_message=_target_message())
    await panel_handler.shop_panel_pending_input(reply)
    session = panel_handler._sessions.get(CHAT, BUYER)

    field = FakeCallback(await _open_field(stack, "duration"), bot=stack.bot)
    await panel_handler.shop_panel_callback(field)
    choose = FakeCallback(_duration_data(stack.bot, 7200), bot=stack.bot)
    await panel_handler.shop_panel_callback(choose)
    cancel = FakeCallback(f"sp:ix:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(cancel)
    assert session.stage == "cancelled"
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.deleted_ephemeral, "cancelled private window is removed"


@pytest.mark.asyncio
async def test_published_proposal_cannot_be_edited():
    stack = _stack()
    make_intake(stack, payload=_mute_json())
    from tests.test_shop_panel import FakeCallback, FakeMessage
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    reply = FakeMessage("Заткнуть Лёху на час", bot=stack.bot,
                        reply_to_message=_target_message())
    await panel_handler.shop_panel_pending_input(reply)
    session = panel_handler._sessions.get(CHAT, BUYER)
    confirm_data = _confirm_data(stack.bot)
    confirm = FakeCallback(confirm_data, bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    order = stack.store.list_by_user(BUYER)[0]

    # Even a crafted field callback must not reopen a published proposal.
    edit = FakeCallback(f"sp:if:{session.token}:target", bot=stack.bot)
    await panel_handler.shop_panel_callback(edit)
    assert edit.answers[-1]["show_alert"] is True
    assert "нельзя изменить" in edit.answers[-1]["text"]
    assert len(stack.store.list_by_user(BUYER)) == 1
    assert stack.store.list_by_user(BUYER)[0].order_id == order.order_id
    assert len(stack.bot.invoices) == 1


@pytest.mark.asyncio
async def test_other_participant_cannot_drive_someone_elses_edit():
    stack = _stack()
    make_intake(stack, payload=_mute_json())
    from tests.test_shop_panel import FakeCallback, FakeMessage
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    reply = FakeMessage("Заткнуть Лёху на час", bot=stack.bot,
                        reply_to_message=_target_message())
    await panel_handler.shop_panel_pending_input(reply)
    session = panel_handler._sessions.get(CHAT, BUYER)

    foreign = FakeCallback(f"sp:if:{session.token}:target", user_id=OTHER,
                           bot=stack.bot)
    await panel_handler.shop_panel_callback(foreign)
    assert foreign.answers[-1]["show_alert"] is True
    assert "другого участника" in foreign.answers[-1]["text"]
    assert session.stage == "intake_preview"


@pytest.mark.asyncio
async def test_preview_changed_reoffers_fresh_card_not_the_stale_one():
    stack = _stack()
    make_intake(stack, payload=_mute_json())
    from tests.test_shop_panel import FakeCallback, FakeMessage
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    reply = FakeMessage("Заткнуть Лёху на час", bot=stack.bot,
                        reply_to_message=_target_message())
    await panel_handler.shop_panel_pending_input(reply)
    panel_session = panel_handler._sessions.get(CHAT, BUYER)
    intake_session = stack.intake._store.session(
        panel_session.intake_session_id)
    stale_fp = "deadbeef1234"
    stale_preview = dict(intake_session.preview)
    stale_preview["fingerprint"] = stale_fp
    stack.intake._store.update_session(
        intake_session.session_id, preview=stale_preview,
        revision=intake_session.revision + 1,
        expected_revision=intake_session.revision)

    stale = FakeCallback(f"sp:ic:{panel_session.token}:{stale_fp}",
                         bot=stack.bot)
    await panel_handler.shop_panel_callback(stale)
    assert stale.answers[-1]["show_alert"] is True
    assert "изменились" in stale.answers[-1]["text"].lower()
    fresh_confirm = _confirm_data(stack.bot)
    assert fresh_confirm != f"sp:ic:{panel_session.token}:{stale_fp}"
    assert "Замутить @u5005 на 1 час?" in stack.bot.edited[-1]["text"]

    confirm = FakeCallback(fresh_confirm, bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    assert len(stack.store.list_by_user(BUYER)) == 1


@pytest.mark.asyncio
async def test_personality_vote_card_uses_selected_term_and_offers_edit():
    values = settings_values()
    values.pop("shop.products.personality_vote.price_xtr", None)
    values["shop.products.personality_vote.tiers"] = [
        {"duration_seconds": 3600, "price_xtr": 50, "label": "1 час"},
        {"duration_seconds": 604800, "price_xtr": 300, "label": "7 дней"},
    ]
    stack = _stack(values, products=(ProductKey.MODERATION,
                                     ProductKey.PERSONALITY_VOTE))
    make_intake(stack, payload=_mute_json())
    from tests.test_shop_panel import FakeCallback, FakeMessage
    start = FakeCallback("sp:start:personality_vote:604800", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Сделай бота пиратом", bot=stack.bot))
    latest = stack.bot.edited[-1]
    # 604800 s is a 7-day term: the approved label contract renders it as
    # "7 сут" (not "7 дн" or the stale "7 ч (сут.)" hour label).
    assert "7 сут" in latest["text"]
    assert "7 ч (сут.)" not in latest["text"]
    assert "300 ★" in latest["text"]
    assert "Изменить" in _labels(stack.bot)


def test_editable_callback_formats_are_parsed_strictly():
    token = "a" * 32
    fingerprint = "b" * 12
    assert panel.parse_callback(
        f"sp:ic:{token}:{fingerprint}") == panel.PanelAction(
            "intake_confirm", token=token, fingerprint=fingerprint)
    assert panel.parse_callback(f"sp:if:{token}:target") == panel.PanelAction(
        "intake_edit_field", token=token, field="target")
    assert panel.parse_callback(f"sp:ifd:{token}:7200") == panel.PanelAction(
        "intake_edit_duration", token=token, duration_seconds=7200)
    assert panel.parse_callback(f"sp:ifa:{token}:mute") == panel.PanelAction(
        "intake_edit_action", token=token, capability="mute")
    assert panel.parse_callback(f"sp:c:{token}:90:{fingerprint}") \
        == panel.PanelAction("confirm", token=token, price_xtr=90,
                             fingerprint=fingerprint)
    # Unknown/injected values never reach a handler.
    assert panel.parse_callback(f"sp:if:{token}:../../x") is None
    assert panel.parse_callback(f"sp:ic:{token}:zz") is None
    assert panel.parse_callback(f"sp:ifd:{token}:0") is None
