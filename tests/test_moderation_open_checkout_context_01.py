"""MODERATION-INDEPENDENT-REQUEST-01 — L1 sees the real open checkout.

The tests cover the focused contract, not the whole shop:
* ``build_l1_context`` carries a protected factual open-checkout section;
* the scoped read-only summary is built from the real panel draft and durable
  intake ``session_view`` for both collecting and preview states;
* the restart path reads the same durable session when the panel draft is gone;
* another viewer/chat and a terminal draft are not exposed.
"""
from __future__ import annotations

import json

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services.shop_panel_store import SQLitePanelDraftStore
from services.direct_chat_service import _open_checkout_summary
from services.direct_l1 import OPEN_CHECKOUT_SECTION, build_l1_context, parse_l1_plan
from tests.test_shop_natural_purchase import _effects
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    OTHER,
    _INTAKE_STORES,
    FakeCallback,
    FakeMessage,
    make_intake,
    make_stack,
)

TARGET = 6003
TARGET_USERNAME = "u6003"
P2_TEXT = "Бот, запрети @u6003 присылать фото и видео на двое суток"
P2_L1_RAW = {
    "action": "reply",
    "request_kind": "managed_service",
    "service_id": "moderation",
    "service_params": {
        "description": "запретить @u6003 присылать фото и видео на двое суток",
        "duration_seconds": 172800,
        "action": "mute",
        "target_username": TARGET_USERNAME,
        "target_label": None,
        "target_ref": None,
        "relation": "new",
        "indefinite": False,
        "schedule": None,
        "match_media": "photo,video",
        "effect_duration_seconds": None,
    },
}
P2_INTAKE = json.dumps({
    "capability": "media_restrict", "duration_seconds": 172800,
    "indefinite": False, "cadence": None, "match_media": None,
    "effect_duration_seconds": None, "schedule": None,
    "target_ref": "reply", "target_username": TARGET_USERNAME,
    "target_mention": None, "reason": None,
    "needs_clarification": False, "question": None,
})
COLLECTING_INTAKE = json.dumps({
    "capability": "mute", "duration_seconds": None,
    "indefinite": False, "cadence": None, "match_media": None,
    "effect_duration_seconds": None, "schedule": None,
    "target_ref": "reply", "target_username": TARGET_USERNAME,
    "target_mention": None, "reason": None,
    "needs_clarification": False, "question": None,
})


def _values() -> dict:
    return {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 172800, "price_xtr": 75, "label": "2 дня"},
        ],
    }


def _target(user_id: int = TARGET,
            username: str = TARGET_USERNAME) -> FakeMessage:
    reply = FakeMessage("сообщение цели", user_id=user_id, message_id=301,
                        chat_id=CHAT)
    reply.from_user.first_name = "Сергей"
    reply.from_user.username = username
    return reply


def _stack(payload: str):
    stack = make_stack(effects=_effects(), values=_values(),
                       usernames={TARGET: TARGET_USERNAME,
                                  OTHER: "other"})
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    make_intake(stack, payload=payload)
    return stack


async def _open_p2(stack):
    plan = parse_l1_plan(json.dumps(P2_L1_RAW))
    assert plan is not None
    message = FakeMessage(P2_TEXT, bot=stack.bot, message_id=1000,
                          reply_to_message=_target())
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    return session


def _last_view(stack):
    for batch in (stack.bot.edited, stack.bot.sent):
        for item in reversed(batch):
            if item.get("reply_markup") is not None:
                return item
    return {}


def _callbacks(item) -> list[str]:
    markup = item.get("reply_markup") if item else None
    keyboard = getattr(markup, "inline_keyboard", None) or ()
    return [str(button.callback_data) for row in keyboard for button in row
            if getattr(button, "callback_data", None)]


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def test_build_l1_context_protects_open_checkout_section():
    summary = ("Фактическое состояние открытого оформления.\n"
               "Стадия: intake_preview (оформление: preview)\n"
               "Услуга: moderation\n"
               "Действие: запретить отправку медиа\n"
               "Участник: @u6003 (Сергей)\n"
               "Срок: 172800 с")
    text = build_l1_context(
        query="удаляй только новые фото @u6003",
        current_question="удаляй только новые фото @u6003",
        open_checkout=summary, budget_tokens=200)
    assert f"[{OPEN_CHECKOUT_SECTION}]" in text
    assert "запретить отправку медиа" in text
    assert "@u6003" in text
    # Existing callers keep the byte-identical payload when the section is empty.
    plain = build_l1_context(query="привет")
    assert "ОТКРЫТОЕ ОФОРМЛЕНИЕ" not in plain


@pytest.mark.asyncio
async def test_summary_reads_real_preview_and_is_scoped():
    stack = _stack(P2_INTAKE)
    await _open_p2(stack)

    summary = panel_handler.open_checkout_summary(CHAT, BUYER)
    assert "intake_preview" in summary
    assert "moderation" in summary
    assert "запретить только фото и видео" in summary
    assert "6003" in summary
    assert "172800" in summary
    assert "Текущий вопрос:" not in summary

    # Async bridge used by Direct L1 returns the same factual state.
    assert await _open_checkout_summary(CHAT, BUYER) == summary

    # Another buyer or chat never sees this draft.
    assert panel_handler.open_checkout_summary(CHAT, OTHER) == ""
    assert panel_handler.open_checkout_summary(CHAT - 1, BUYER) == ""


@pytest.mark.asyncio
async def test_summary_reads_collecting_question_and_missing():
    stack = _stack(COLLECTING_INTAKE)
    plan = parse_l1_plan(json.dumps({
        **P2_L1_RAW,
        "service_params": {
            **P2_L1_RAW["service_params"],
            "description": "заткни @u6003",
            "duration_seconds": None,
            "match_media": "",
        },
    }))
    assert plan is not None
    message = FakeMessage("заткни @u6003", bot=stack.bot, message_id=1001,
                          reply_to_message=_target())
    assert await panel_handler.execute_service_request(plan, message) is True

    summary = panel_handler.open_checkout_summary(CHAT, BUYER)
    assert "Текущий вопрос:" in summary
    assert "Не хватает: duration" in summary
    assert "6003" in summary


@pytest.mark.asyncio
async def test_summary_reads_durable_session_after_panel_restart():
    stack = _stack(P2_INTAKE)
    await _open_p2(stack)
    intake_id = panel_handler._sessions.get(
        CHAT, BUYER).intake_session_id
    # Simulate a process restart: the in-memory panel draft is gone, the
    # durable intake remains the same order.
    panel_handler._sessions = panel.SessionStore()

    summary = panel_handler.open_checkout_summary(CHAT, BUYER)
    assert "preview" in summary
    assert "запретить только фото и видео" in summary
    assert "6003" in summary
    assert "172800" in summary
    # No second session/registry was created by the context read.
    assert stack.intake_store.session(intake_id) is not None


@pytest.mark.asyncio
async def test_summary_ignores_terminal_panel_draft():
    stack = _stack(P2_INTAKE)
    session = await _open_p2(stack)
    session.stage = "cancelled"
    assert await panel_handler._sessions.run_async("save", session) is not None
    await stack.intake.cancel(
        user_id=BUYER, chat_id=CHAT, session_id=session.intake_session_id)
    assert panel_handler.open_checkout_summary(CHAT, BUYER) == ""


P3_EDIT_DELETE = {
    "action": "reply",
    "request_kind": "managed_service",
    "service_id": "moderation",
    "service_action": "start",
    "service_params": {
        "description": "удалять только новые фото участника @u6003 в течение двух суток",
        "duration_seconds": 172800,
        "action": "delete_new_messages",
        "target_username": TARGET_USERNAME,
        "target_label": "@u6003",
        "target_ref": "",
        "relation": "edit",
        "indefinite": False,
        "schedule": None,
        "match_media": "photo",
        "effect_duration_seconds": None,
    },
}
DELETE_INTAKE = json.dumps({
    "capability": "delete_new_messages", "duration_seconds": 172800,
    "indefinite": False, "cadence": 1, "match_media": "photo",
    "effect_duration_seconds": None, "schedule": None,
    "target_ref": "reply", "target_username": TARGET_USERNAME,
    "target_mention": None, "reason": None,
    "needs_clarification": False, "question": None,
})


async def _present_choice(stack, plan, *, message_id=1100,
                          text="Бот, удаляй только новые фото @u6003 "
                               "в течение двух суток"):
    message = FakeMessage(text, bot=stack.bot, message_id=message_id,
                          reply_to_message=_target())
    assert await panel_handler.execute_service_request(plan, message) is True
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    assert current.stage == panel_handler._CHECKOUT_CHOICE_STAGE
    view = _last_view(stack)
    callbacks = _callbacks(view)
    assert any(item.startswith("sp:ire:") for item in callbacks), callbacks
    assert any(item.startswith("sp:irn:") for item in callbacks), callbacks
    assert not any(item.startswith("sp:ic:") for item in callbacks), callbacks
    assert "исправление" in str(view.get("text") or "").lower()
    return current, callbacks


@pytest.mark.asyncio
async def test_current_preview_edit_choice_starts_new_without_repurpose():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before = stack.intake_store.session(p2_id)
    before_cap = before.intent["capability"]
    before_fingerprint = before.preview.get("fingerprint")
    stack.intake._llm.payload = DELETE_INTAKE
    plan = parse_l1_plan(json.dumps(P3_EDIT_DELETE))
    assert plan is not None
    current, callbacks = await _present_choice(stack, plan)
    new_cb = next(item for item in callbacks if item.startswith("sp:irn:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(new_cb, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1200,
            reply_to_message=_target())))

    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == before_cap == "media_restrict"
    assert after.preview.get("fingerprint") == before_fingerprint
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.intake_session_id != p2_id
    p3_saved = stack.intake_store.session(current.intake_session_id)
    assert p3_saved is not None and p3_saved.intent["capability"] == \
        "delete_new_messages"
    assert current.stage == "intake_preview"


@pytest.mark.asyncio
async def test_current_preview_explicit_edit_same_order_new_consent():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before_fingerprint = stack.intake_store.session(
        p2_id).preview.get("fingerprint")
    stack.intake._llm.payload = DELETE_INTAKE
    plan = parse_l1_plan(json.dumps(P3_EDIT_DELETE))
    assert plan is not None
    _current, callbacks = await _present_choice(stack, plan)
    edit_cb = next(item for item in callbacks if item.startswith("sp:ire:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(edit_cb, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1201,
            reply_to_message=_target())))

    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "delete_new_messages"
    assert after.preview.get("fingerprint") != before_fingerprint
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.intake_session_id == p2_id
    assert current.stage == "intake_preview"
    assert any(item.startswith("sp:ic:")
               for item in _callbacks(_last_view(stack)))


@pytest.mark.asyncio
async def test_current_preview_same_action_edit_is_direct():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before_fingerprint = stack.intake_store.session(
        p2_id).preview.get("fingerprint")
    stack.intake._llm.payload = json.dumps({
        **json.loads(P2_INTAKE), "duration_seconds": 3600})
    plan = parse_l1_plan(json.dumps({
        **P3_EDIT_DELETE,
        "service_params": {
            **P3_EDIT_DELETE["service_params"],
            "description": "измени срок: лучше на час",
            "duration_seconds": 3600,
            "action": "media_restrict",
            "match_media": "",
        },
    }))
    assert plan is not None
    message = FakeMessage("Бот, измени срок: лучше на час", bot=stack.bot,
                          message_id=1110, reply_to_message=_target())
    assert await panel_handler.execute_service_request(plan, message) is True
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    assert current.stage == "intake_preview"
    assert current.intake_session_id == p2_id
    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "media_restrict"
    assert after.preview["duration_seconds"] == 3600
    assert after.preview["fingerprint"] != before_fingerprint


@pytest.mark.asyncio
async def test_checkout_choice_keep_old_restores_preview():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before_fingerprint = stack.intake_store.session(
        p2_id).preview.get("fingerprint")
    stack.intake._llm.payload = DELETE_INTAKE
    plan = parse_l1_plan(json.dumps(P3_EDIT_DELETE))
    assert plan is not None
    _current, callbacks = await _present_choice(stack, plan)
    keep_cb = next(item for item in callbacks if item.startswith("sp:r:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(keep_cb, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1204,
            reply_to_message=_target())))

    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "media_restrict"
    assert after.preview["fingerprint"] == before_fingerprint
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.stage == "intake_preview"
    assert any(item.startswith("sp:ic:")
               for item in _callbacks(_last_view(stack)))


@pytest.mark.asyncio
async def test_restart_independent_edit_choice_keeps_p2_then_new():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before = stack.intake_store.session(p2_id)
    before_cap = before.intent["capability"]
    # Process restart: panel draft gone, durable P2 preview remains.
    panel_handler._sessions = panel.SessionStore()
    stack.intake._llm.payload = DELETE_INTAKE
    plan = parse_l1_plan(json.dumps(P3_EDIT_DELETE))
    assert plan is not None
    current, callbacks = await _present_choice(stack, plan, message_id=1101)
    assert current.intake_session_id == p2_id
    new_cb = next(item for item in callbacks if item.startswith("sp:irn:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(new_cb, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1202,
            reply_to_message=_target())))

    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == before_cap == "media_restrict"
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.intake_session_id != p2_id
    p3_saved = stack.intake_store.session(current.intake_session_id)
    assert p3_saved is not None and p3_saved.intent["capability"] == \
        "delete_new_messages"


@pytest.mark.asyncio
async def test_restart_explicit_edit_choice_updates_p2():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    panel_handler._sessions = panel.SessionStore()
    stack.intake._llm.payload = DELETE_INTAKE
    plan = parse_l1_plan(json.dumps(P3_EDIT_DELETE))
    assert plan is not None
    _current, callbacks = await _present_choice(stack, plan, message_id=1103)
    edit_cb = next(item for item in callbacks if item.startswith("sp:ire:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(edit_cb, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1203,
            reply_to_message=_target())))

    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "delete_new_messages"
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.intake_session_id == p2_id


@pytest.mark.asyncio
async def test_restart_continue_same_action_reattaches_same_intake():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    panel_handler._sessions = panel.SessionStore()
    plan = parse_l1_plan(json.dumps({
        **P3_EDIT_DELETE,
        "service_params": {
            **P3_EDIT_DELETE["service_params"],
            "relation": "continue",
            "action": "media_restrict",
            "match_media": "",
            "description": "на двое суток",
        },
    }))
    assert plan is not None
    message = FakeMessage("на двое суток", bot=stack.bot, message_id=1102,
                          reply_to_message=_target())
    assert await panel_handler.execute_service_request(plan, message) is True

    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.intake_session_id == p2_id
    after = stack.intake_store.session(p2_id)
    assert after.intent["capability"] == "media_restrict"


@pytest.mark.asyncio
async def test_technical_intake_failure_preserves_existing_preview():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before = stack.intake_store.session(p2_id)
    before_cap = before.intent["capability"]
    before_state = before.state
    before_fingerprint = before.preview.get("fingerprint")

    def _llm_down(messages):
        raise RuntimeError("forced technical failure")

    stack.intake._llm.payload = _llm_down
    outcome = await stack.intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="удаляй только новые фото @u6003 в течение двух суток",
        session_id=p2_id,
        established={"action": "delete_new_messages",
                     "target_username": TARGET_USERNAME,
                     "match_media": "photo"})
    assert outcome.reason == "llm_unavailable"
    assert outcome.status == "unavailable" and outcome.retryable is True
    after = stack.intake_store.session(p2_id)
    assert after.state == before_state == "preview"
    assert after.intent["capability"] == before_cap == "media_restrict"
    assert after.preview.get("fingerprint") == before_fingerprint


@pytest.mark.asyncio
async def test_panel_reports_failed_correction_and_retry_applies_once():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before = stack.intake_store.session(p2_id)
    before_fingerprint = before.preview.get("fingerprint")

    def _llm_down(messages):
        raise RuntimeError("forced technical failure")

    stack.intake._llm.payload = _llm_down
    message = FakeMessage(
        "Бот, удаляй только новые фото @u6003 в течение двух суток",
        bot=stack.bot, message_id=1300, reply_to_message=_target())
    await panel_handler._handle_intake_describe(
        message, p2,
        "удаляй только новые фото @u6003 в течение двух суток",
        established={"action": "delete_new_messages",
                     "target_username": TARGET_USERNAME,
                     "match_media": "photo"})

    assert p2.stage == "awaiting_description"
    view = _last_view(stack)
    text = str(view.get("text") or "")
    assert "Не удалось применить изменение" in text
    assert "Сохранено прежнее оформление" in text
    assert not any(item.startswith("sp:ic:")
                   for item in _callbacks(view)), _callbacks(view)
    after_failure = stack.intake_store.session(p2_id)
    assert after_failure.state == "preview"
    assert after_failure.intent["capability"] == "media_restrict"
    assert after_failure.preview.get("fingerprint") == before_fingerprint

    # The user retries the same correction; it applies once and produces the
    # new material preview/fingerprint that needs fresh consent.
    stack.intake._llm.payload = DELETE_INTAKE
    retry = FakeMessage(
        "Бот, удаляй только новые фото @u6003 в течение двух суток",
        bot=stack.bot, message_id=1301, reply_to_message=_target())
    await panel_handler._handle_intake_describe(
        retry, p2,
        "удаляй только новые фото @u6003 в течение двух суток",
        established={"action": "delete_new_messages",
                     "target_username": TARGET_USERNAME,
                     "match_media": "photo"})
    after_retry = stack.intake_store.session(p2_id)
    assert after_retry.state == "preview"
    assert after_retry.intent["capability"] == "delete_new_messages"
    assert after_retry.preview.get("fingerprint") != before_fingerprint
    assert p2.stage == "intake_preview"
    assert any(item.startswith("sp:ic:")
               for item in _callbacks(_last_view(stack)))


@pytest.mark.asyncio
async def test_stale_choice_after_newer_panel_does_not_mutate():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    before = stack.intake_store.session(p2_id)
    stack.intake._llm.payload = DELETE_INTAKE
    plan = parse_l1_plan(json.dumps(P3_EDIT_DELETE))
    assert plan is not None
    _choice, callbacks = await _present_choice(stack, plan)
    stale_irn = next(item for item in callbacks if item.startswith("sp:irn:"))
    stale_ire = next(item for item in callbacks if item.startswith("sp:ire:"))

    # A newer legitimate panel now owns the checkout surface.
    newer_plan = parse_l1_plan(json.dumps({
        **P2_L1_RAW, "service_params": {
            **P2_L1_RAW["service_params"], "duration_seconds": 3600}}))
    assert newer_plan is not None
    stack.intake._llm.payload = json.dumps({
        **json.loads(P2_INTAKE), "duration_seconds": 3600})
    newer_msg = FakeMessage(
        "Бот, запрети @u6003 присылать фото и видео на час",
        bot=stack.bot, message_id=1120, reply_to_message=_target())
    assert await panel_handler.execute_service_request(
        newer_plan, newer_msg) is True
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    newer_token = current.token
    newer_intake = current.intake_session_id

    await panel_handler.shop_panel_callback(
        FakeCallback(stale_irn, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1210,
            reply_to_message=_target())))
    await panel_handler.shop_panel_callback(
        FakeCallback(stale_ire, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1211,
            reply_to_message=_target())))

    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.token == newer_token
    assert current.intake_session_id == newer_intake
    after = stack.intake_store.session(p2_id)
    assert after.state == before.state == "preview"
    assert after.intent["capability"] == before.intent["capability"]
    assert after.preview["fingerprint"] == before.preview["fingerprint"]


@pytest.mark.asyncio
async def test_choice_replay_applies_exactly_once():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    stack.intake._llm.payload = DELETE_INTAKE
    plan = parse_l1_plan(json.dumps(P3_EDIT_DELETE))
    assert plan is not None
    _choice, callbacks = await _present_choice(stack, plan)
    irn = next(item for item in callbacks if item.startswith("sp:irn:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(irn, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1212,
            reply_to_message=_target())))
    first = panel_handler._sessions.get(CHAT, BUYER)
    assert first is not None
    first_token = first.token
    first_intake = first.intake_session_id

    await panel_handler.shop_panel_callback(
        FakeCallback(irn, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1213,
            reply_to_message=_target())))
    second = panel_handler._sessions.get(CHAT, BUYER)
    assert second is not None
    assert second.token == first_token
    assert second.intake_session_id == first_intake
    assert stack.intake_store.session(p2_id).intent["capability"] == \
        "media_restrict"


@pytest.mark.asyncio
async def test_choice_uses_new_structured_duration_for_edit_and_new():
    # Edit keeps the same order but takes the new 3600 s term.
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    stack.intake._llm.payload = json.dumps({
        **json.loads(DELETE_INTAKE), "duration_seconds": 3600})
    short_plan = parse_l1_plan(json.dumps({
        **P3_EDIT_DELETE,
        "service_params": {
            **P3_EDIT_DELETE["service_params"],
            "description": "удаляй новые фото @u6003",
            "duration_seconds": 3600,
            "match_media": "photo",
        },
    }))
    assert short_plan is not None
    _choice, callbacks = await _present_choice(stack, short_plan)
    ire = next(item for item in callbacks if item.startswith("sp:ire:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(ire, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1214,
            reply_to_message=_target())))
    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "delete_new_messages"
    assert after.preview["duration_seconds"] == 3600
    assert not after.missing

    # New order also takes the new 3600 s term, not the old 172800.
    stack = _stack(P2_INTAKE)
    await _open_p2(stack)
    stack.intake._llm.payload = json.dumps({
        **json.loads(DELETE_INTAKE), "duration_seconds": 3600})
    short_plan = parse_l1_plan(json.dumps({
        **P3_EDIT_DELETE,
        "service_params": {
            **P3_EDIT_DELETE["service_params"],
            "description": "удаляй новые фото @u6003",
            "duration_seconds": 3600,
            "match_media": "photo",
        },
    }))
    _choice, callbacks = await _present_choice(stack, short_plan)
    irn = next(item for item in callbacks if item.startswith("sp:irn:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(irn, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1215,
            reply_to_message=_target())))
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    new_saved = stack.intake_store.session(current.intake_session_id)
    assert new_saved.preview["duration_seconds"] == 3600


@pytest.mark.asyncio
async def test_choice_keep_old_preserves_old_duration():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    stack.intake._llm.payload = json.dumps({
        **json.loads(DELETE_INTAKE), "duration_seconds": 3600})
    plan = parse_l1_plan(json.dumps({
        **P3_EDIT_DELETE,
        "service_params": {
            **P3_EDIT_DELETE["service_params"],
            "description": "удаляй новые фото @u6003",
            "duration_seconds": 3600,
        },
    }))
    assert plan is not None
    _choice, callbacks = await _present_choice(stack, plan)
    keep = next(item for item in callbacks if item.startswith("sp:r:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(keep, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1216,
            reply_to_message=_target())))
    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.preview["duration_seconds"] == 172800
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.stage == "intake_preview"


@pytest.mark.asyncio
async def test_failed_choice_return_opens_saved_terms_for_both_faults():
    def _raise(messages):
        raise RuntimeError("forced llm_unavailable")

    for fault in (_raise, "not-json"):
        stack = _stack(P2_INTAKE)
        p2 = await _open_p2(stack)
        p2_id = p2.intake_session_id
        before = stack.intake_store.session(p2_id)
        stack.intake._llm.payload = fault
        message = FakeMessage(
            "Бот, измени срок: лучше на час", bot=stack.bot,
            message_id=1220, reply_to_message=_target())
        await panel_handler._handle_intake_describe(
            message, p2, "измени срок: лучше на час",
            established={"action": "media_restrict",
                         "target_username": TARGET_USERNAME,
                         "duration_seconds": 3600})
        failure_view = _last_view(stack)
        assert "Не удалось применить изменение" in str(
            failure_view.get("text") or "")
        assert not any(item.startswith("sp:ic:")
                       for item in _callbacks(failure_view))
        return_cb = next(item for item in _callbacks(failure_view)
                         if item.startswith("sp:r:"))
        await panel_handler.shop_panel_callback(
            FakeCallback(return_cb, bot=stack.bot, message=FakeMessage(
                "вернуться", bot=stack.bot, message_id=1221,
                reply_to_message=_target())))
        after = stack.intake_store.session(p2_id)
        assert after.state == "preview"
        assert after.preview["fingerprint"] == before.preview["fingerprint"]
        assert p2.stage == "intake_preview"
        assert any(item.startswith("sp:ic:")
                   for item in _callbacks(_last_view(stack)))


@pytest.mark.asyncio
async def test_choice_after_old_intake_terminal_is_stale():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    stack.intake._llm.payload = DELETE_INTAKE
    plan = parse_l1_plan(json.dumps(P3_EDIT_DELETE))
    assert plan is not None
    _choice, callbacks = await _present_choice(stack, plan)
    irn = next(item for item in callbacks if item.startswith("sp:irn:"))
    ire = next(item for item in callbacks if item.startswith("sp:ire:"))
    await stack.intake.cancel(
        user_id=BUYER, chat_id=CHAT, session_id=p2_id)
    before_token = panel_handler._sessions.get(CHAT, BUYER).token
    for cb in (irn, ire):
        await panel_handler.shop_panel_callback(
            FakeCallback(cb, bot=stack.bot, message=FakeMessage(
                "выбор", bot=stack.bot, message_id=1230,
                reply_to_message=_target())))
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.token == before_token
    after = stack.intake_store.session(p2_id)
    assert after.state == "cancelled"


@pytest.mark.asyncio
async def test_choice_new_missing_duration_clarifies_not_old_term():
    stack = _stack(P2_INTAKE)
    await _open_p2(stack)
    stack.intake._llm.payload = json.dumps({
        **json.loads(DELETE_INTAKE), "duration_seconds": None})
    plan = parse_l1_plan(json.dumps({
        **P3_EDIT_DELETE,
        "service_params": {
            **P3_EDIT_DELETE["service_params"],
            "description": "удаляй новые фото @u6003",
            "duration_seconds": None,
        },
    }))
    assert plan is not None
    _choice, callbacks = await _present_choice(stack, plan)
    irn = next(item for item in callbacks if item.startswith("sp:irn:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(irn, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1240,
            reply_to_message=_target())))
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None
    new_saved = stack.intake_store.session(current.intake_session_id)
    assert new_saved.state == "collecting"
    assert "duration" in set(new_saved.missing or ())
    assert new_saved.preview.get("duration_seconds") is None


@pytest.mark.asyncio
async def test_choice_edit_without_new_term_keeps_existing_term():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    stack.intake._llm.payload = json.dumps({
        **json.loads(DELETE_INTAKE), "duration_seconds": 172800})
    plan = parse_l1_plan(json.dumps({
        **P3_EDIT_DELETE,
        "service_params": {
            **P3_EDIT_DELETE["service_params"],
            "description": "удаляй новые фото @u6003",
            "duration_seconds": None,
        },
    }))
    assert plan is not None
    _choice, callbacks = await _present_choice(stack, plan)
    ire = next(item for item in callbacks if item.startswith("sp:ire:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(ire, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1241,
            reply_to_message=_target())))
    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "delete_new_messages"
    assert after.preview["duration_seconds"] == 172800


@pytest.mark.asyncio
async def test_choice_ire_expected_revision_never_overwrites_concurrent_update():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    old_revision = stack.intake_store.session(p2_id).revision
    old_fingerprint = stack.intake_store.session(p2_id).preview["fingerprint"]
    stack.intake._llm.payload = DELETE_INTAKE
    plan = parse_l1_plan(json.dumps(P3_EDIT_DELETE))
    assert plan is not None
    _choice, callbacks = await _present_choice(stack, plan)
    choice_session = panel_handler._sessions.get(CHAT, BUYER)
    pending = dict(choice_session.reply_target[panel_handler._CHECKOUT_CHOICE_KEY])
    ire = next(item for item in callbacks if item.startswith("sp:ire:"))

    # Step 1: the callback claims the panel choice, then is paused before
    # describe (the exact executor barrier).
    choice_session.stage = "awaiting_description"
    choice_session.intake_session_id = p2_id
    choice_session.reply_target = None
    assert await panel_handler._sessions.run_async("save", choice_session) is not None

    # Step 2: a concurrent real intake updates the SAME order to 3600 s with a
    # new fingerprint while the old pending goal is paused.
    concurrent = await stack.intake.edit_field(
        user_id=BUYER, chat_id=CHAT, session_id=p2_id,
        field="duration", duration_seconds=3600)
    assert concurrent.status == "preview"
    concurrent_snapshot = stack.intake_store.session(p2_id)
    concurrent_fp = concurrent_snapshot.preview["fingerprint"]
    assert concurrent_fp != old_fingerprint

    # Step 3: resume the old pending delete_new/172800 correction.  It must
    # see the exact presented revision and refuse to overwrite the winner.
    message = FakeMessage(
        "Бот, удаляй только новые фото @u6003 в течение двух суток",
        bot=stack.bot, message_id=1250, reply_to_message=_target())
    await panel_handler._handle_intake_describe(
        message, choice_session, str(pending.get("description") or ""),
        established=panel_handler._checkout_choice_established(pending),
        replace_proposal=True, expected_revision=old_revision)

    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "media_restrict"
    assert after.preview["duration_seconds"] == 3600
    assert after.preview["fingerprint"] == concurrent_fp
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.intake_session_id == p2_id


@pytest.mark.asyncio
async def test_choice_ire_barrier_after_claim_keeps_concurrent_winner(monkeypatch):
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    old_revision = stack.intake_store.session(p2_id).revision
    old_fingerprint = stack.intake_store.session(p2_id).preview["fingerprint"]
    stack.intake._llm.payload = DELETE_INTAKE
    plan = parse_l1_plan(json.dumps(P3_EDIT_DELETE))
    assert plan is not None
    _choice, callbacks = await _present_choice(stack, plan)
    ire = next(item for item in callbacks if item.startswith("sp:ire:"))
    observed = {}
    real_describe = panel_handler._handle_intake_describe

    async def paused_describe(message, session, text, **kwargs):
        observed["expected_revision"] = kwargs.get("expected_revision")
        # Concurrent real intake wins while the callback is paused after its
        # panel claim and before describe.
        concurrent = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=p2_id,
            field="duration", duration_seconds=3600)
        assert concurrent.status == "preview"
        concurrent_snap = stack.intake_store.session(p2_id)
        observed["concurrent_fp"] = concurrent_snap.preview["fingerprint"]
        return await real_describe(message, session, text, **kwargs)

    monkeypatch.setattr(panel_handler, "_handle_intake_describe",
                        paused_describe)
    await panel_handler.shop_panel_callback(
        FakeCallback(ire, bot=stack.bot, message=FakeMessage(
            "выбор", bot=stack.bot, message_id=1260,
            reply_to_message=_target())))

    assert observed["expected_revision"] == old_revision
    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "media_restrict"
    assert after.preview["duration_seconds"] == 3600
    assert after.preview["fingerprint"] == observed["concurrent_fp"]
    assert after.preview["fingerprint"] != old_fingerprint
    current = panel_handler._sessions.get(CHAT, BUYER)
    assert current is not None and current.intake_session_id == p2_id


@pytest.mark.asyncio
async def test_own_bot_refusal_cas_losing_returns_current_winner():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    old_revision = stack.intake_store.session(p2_id).revision
    concurrent = await stack.intake.edit_field(
        user_id=BUYER, chat_id=CHAT, session_id=p2_id,
        field="duration", duration_seconds=3600)
    assert concurrent.status == "preview"
    winner_fp = stack.intake_store.session(p2_id).preview["fingerprint"]

    outcome = await stack.intake._refuse_own_bot(
        session_id=p2_id, user_id=BUYER, chat_id=CHAT,
        product=ProductKey.MODERATION, proposal_text="own bot",
        question="Это действие относится к самому боту: так нельзя.",
        expected_state="preview", expected_revision=old_revision)

    assert outcome.reason != "target_own_bot"
    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "media_restrict"
    assert after.preview["duration_seconds"] == 3600
    assert after.preview["fingerprint"] == winner_fp


@pytest.mark.asyncio
async def test_own_bot_refusal_winning_still_cancels():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    current = stack.intake_store.session(p2_id)
    outcome = await stack.intake._refuse_own_bot(
        session_id=p2_id, user_id=BUYER, chat_id=CHAT,
        product=ProductKey.MODERATION, proposal_text="own bot",
        question="Это действие относится к самому боту: так нельзя.",
        expected_state=current.state, expected_revision=current.revision)
    assert outcome.reason == "target_own_bot"
    assert stack.intake_store.session(p2_id).state == "cancelled"


@pytest.mark.asyncio
async def test_retry_marker_keeps_known_revision_after_read_failure_and_db_reload(
        tmp_path, monkeypatch):
    stack = _stack(P2_INTAKE)
    panel_path = tmp_path / "panel.db"
    panel_handler._sessions = SQLitePanelDraftStore(str(panel_path))
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    old_revision = stack.intake_store.session(p2_id).revision
    old_fp = stack.intake_store.session(p2_id).preview["fingerprint"]

    def _raise(messages):
        raise RuntimeError("forced llm_unavailable")

    real_snapshot = stack.intake.session_snapshot

    def _snapshot_read_failure(**kwargs):
        raise RuntimeError("forced snapshot read failure")

    monkeypatch.setattr(stack.intake, "session_snapshot",
                        _snapshot_read_failure)
    stack.intake._llm.payload = _raise
    message = FakeMessage(
        "Бот, измени срок: лучше на час", bot=stack.bot,
        message_id=1270, reply_to_message=_target())
    await panel_handler._handle_intake_describe(
        message, p2, "измени срок: лучше на час",
        established={"action": "media_restrict",
                     "target_username": TARGET_USERNAME,
                     "duration_seconds": 3600},
        replace_proposal=True, expected_revision=old_revision)

    marker = p2.reply_target[panel_handler._INTAKE_RETRY_KEY]
    assert marker["expected_revision"] == old_revision

    # Actual panel DB persistence: reload from the same SQLite path.
    panel_handler._sessions.close()
    panel_handler._sessions = SQLitePanelDraftStore(str(panel_path))
    reloaded = panel_handler._sessions.get(CHAT, BUYER)
    assert reloaded is not None
    assert reloaded.token == p2.token
    assert reloaded.reply_target[panel_handler._INTAKE_RETRY_KEY][
        "expected_revision"] == old_revision

    monkeypatch.undo()
    assert stack.intake.session_snapshot == real_snapshot
    concurrent = await stack.intake.edit_field(
        user_id=BUYER, chat_id=CHAT, session_id=p2_id,
        field="duration", duration_seconds=3600)
    assert concurrent.status == "preview"
    winner_fp = stack.intake_store.session(p2_id).preview["fingerprint"]
    assert winner_fp != old_fp

    stack.intake._llm.payload = json.dumps({
        **json.loads(P2_INTAKE), "duration_seconds": 3600})
    retry = FakeMessage(
        "Бот, измени срок: лучше на час", bot=stack.bot,
        message_id=1271, reply_to_message=_target())
    await panel_handler._handle_intake_describe(
        retry, reloaded, "измени срок: лучше на час")

    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.intent["capability"] == "media_restrict"
    assert after.preview["duration_seconds"] == 3600
    assert after.preview["fingerprint"] == winner_fp


@pytest.mark.asyncio
async def test_return_clears_retry_marker_and_fresh_edit_uses_current_revision():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    old_revision = stack.intake_store.session(p2_id).revision

    def _raise(messages):
        raise RuntimeError("forced llm_unavailable")

    stack.intake._llm.payload = _raise
    failure = FakeMessage(
        "Бот, измени срок: лучше на час", bot=stack.bot,
        message_id=1280, reply_to_message=_target())
    await panel_handler._handle_intake_describe(
        failure, p2, "измени срок: лучше на час",
        established={"action": "media_restrict",
                     "target_username": TARGET_USERNAME,
                     "duration_seconds": 3600},
        replace_proposal=True, expected_revision=old_revision)
    assert panel_handler._INTAKE_RETRY_KEY in p2.reply_target

    # A concurrent winner moves the order to 3600 before the user returns.
    concurrent = await stack.intake.edit_field(
        user_id=BUYER, chat_id=CHAT, session_id=p2_id,
        field="duration", duration_seconds=3600)
    assert concurrent.status == "preview"
    winner_fp = stack.intake_store.session(p2_id).preview["fingerprint"]
    return_cb = next(item for item in _callbacks(_last_view(stack))
                     if item.startswith("sp:r:"))
    await panel_handler.shop_panel_callback(
        FakeCallback(return_cb, bot=stack.bot, message=FakeMessage(
            "вернуться", bot=stack.bot, message_id=1281,
            reply_to_message=_target())))
    assert panel_handler._INTAKE_RETRY_KEY not in (p2.reply_target or {})
    assert p2.stage == "intake_preview"

    # A fresh edit against the returned current preview must succeed with the
    # current revision, not be rejected by the abandoned failure marker.
    stack.intake._llm.payload = json.dumps({
        **json.loads(P2_INTAKE), "duration_seconds": 172800})
    fresh_plan = parse_l1_plan(json.dumps({
        **P3_EDIT_DELETE,
        "service_params": {
            **P3_EDIT_DELETE["service_params"],
            "description": "измени срок на двое суток",
            "duration_seconds": 172800,
            "action": "media_restrict",
            "match_media": "",
        },
    }))
    assert fresh_plan is not None
    fresh = FakeMessage(
        "Бот, измени срок на двое суток", bot=stack.bot,
        message_id=1282, reply_to_message=_target())
    assert await panel_handler.execute_service_request(
        fresh_plan, fresh) is True
    after = stack.intake_store.session(p2_id)
    assert after.state == "preview"
    assert after.preview["duration_seconds"] == 172800
    assert after.preview["fingerprint"] != winner_fp


@pytest.mark.asyncio
async def test_own_bot_refusal_on_purchased_preserves_terminal_order():
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    old = stack.intake_store.session(p2_id)
    updated = await stack.intake_store.run_async(
        "update_session", p2_id, state="purchased",
        order_id="order-terminal-1", revision=old.revision + 1,
        expected_state=old.state, expected_revision=old.revision)
    assert updated
    outcome = await stack.intake._refuse_own_bot(
        session_id=p2_id, user_id=BUYER, chat_id=CHAT,
        product=ProductKey.MODERATION, proposal_text="own bot",
        question="Это действие относится к самому боту: так нельзя.",
        expected_state=old.state, expected_revision=old.revision)
    assert outcome.reason != "target_own_bot"
    after = stack.intake_store.session(p2_id)
    assert after.state == "purchased"
    assert after.order_id == "order-terminal-1"


@pytest.mark.asyncio
async def test_late_ownbot_purchased_renders_terminal_card_not_cancel(monkeypatch):
    stack = _stack(P2_INTAKE)
    p2 = await _open_p2(stack)
    p2_id = p2.intake_session_id
    old = stack.intake_store.session(p2_id)
    updated = await stack.intake_store.run_async(
        "update_session", p2_id, state="purchased",
        order_id="order-terminal-2", revision=old.revision + 1,
        expected_state=old.state, expected_revision=old.revision)
    assert updated
    late = await stack.intake._refuse_own_bot(
        session_id=p2_id, user_id=BUYER, chat_id=CHAT,
        product=ProductKey.MODERATION, proposal_text="own bot",
        question="Это действие относится к самому боту: так нельзя.",
        expected_state=old.state, expected_revision=old.revision)

    async def _describe(**_kwargs):
        return late

    monkeypatch.setattr(stack.intake, "describe", _describe)
    message = FakeMessage("поздний отказ", bot=stack.bot, message_id=1290,
                          reply_to_message=_target())
    await panel_handler._handle_intake_describe(message, p2, "поздний отказ")
    assert p2.stage == "done"
    assert p2.order_id == "order-terminal-2"
    assert p2.stage != "cancelled"
    assert stack.intake_store.session(p2_id).state == "purchased"
