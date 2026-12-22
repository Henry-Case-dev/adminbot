"""F1 r3 — panel-level target-edit clarification keeps the target editor.

Live integration defect (Law 13 state transition): after a target-edit
clarification with a typed reason (``target_ambiguous`` /
``target_source_unavailable`` / ``target_unavailable``) the panel stored
``awaiting_edit_action``.  The next natural answer was then parsed as an
*action* change, and «Назад» cancels the draft — the clarification could only
be answered by cancelling and starting over.

These tests drive the real panel callbacks, the real draft store and the real
intake/handler session path (``shop_panel_callback`` /
``shop_panel_pending_input``); they do not call ``edit_field`` directly.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_votes as votes
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_votes import ShopVoteStore
from tests.test_shop_editable_preview_2026_12_04 import (
    _callbacks,
    _duration_data,
    _field_data,
    _stack,
    _target_message,
)
from tests.test_shop_moderation_intake import BOT_ID, _FakeProfileService
from tests.test_moderation_natural_target_resolution import (
    MEMBER_ID,
    LightWorkerDb,
    _filler_rows,
    _member_named,
    _member_row,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    FakeBot,
    FakeCallback,
    FakeLLM,
    FakeMessage,
    _INTAKE_STORES,
)

PRIOR = 5005
OTHER = 6006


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


class TelegramForbiddenError(Exception):
    """Same class name the directory classifies as a permission failure."""


class _ForbiddenPanelBot(FakeBot):
    """Panel bot whose getChatMember is Forbidden for one participant."""

    def __init__(self, member_id):
        super().__init__()
        self.member_id = int(member_id)

    async def get_chat_member(self, chat_id, user_id):
        if int(user_id) == self.member_id:
            raise TelegramForbiddenError("Forbidden: bot is not a member")
        return await super().get_chat_member(chat_id, user_id)


def _wire(stack, *, edit_mention, db=None, aliases=None):
    """Replace the panel intake with a real one carrying directory seams."""

    def payload(messages):
        text = str(messages[-1].get("content") or "")
        if "Изменяемое поле: target" in text:
            if "это она" in text:
                # The second answer relies on the real replied participant.
                return json.dumps({"target_mention": "",
                                   "needs_clarification": False})
            return json.dumps({"target_mention": edit_mention,
                               "needs_clarification": False})
        return json.dumps({"capability": "mute", "duration_seconds": 3600,
                           "target_ref": "reply",
                           "needs_clarification": False})

    store = ShopVoteStore(":memory:")
    _INTAKE_STORES.append(store)
    intake = ShopModerationIntake(
        store=store, service=stack.service, llm=FakeLLM(payload),
        now_fn=lambda: int(NOW.timestamp()), db=db, aliases=aliases)
    if db is not None:
        intake._profile_service = _FakeProfileService()
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    stack.intake = intake
    return intake


def _wire_name_started(stack, *, initial_mention, edit_mention,
                       edit_username="", db):
    """Real intake whose checkout is started by naming a participant."""

    def payload(messages):
        text = str(messages[-1].get("content") or "")
        if "Изменяемое поле: target" in text:
            body = {"capability": "mute", "duration_seconds": 3600,
                    "needs_clarification": False}
            if edit_mention:
                body["target_mention"] = edit_mention
            if edit_username:
                body["target_username"] = edit_username
            return json.dumps(body)
        return json.dumps({"capability": "mute", "duration_seconds": 3600,
                           "target_mention": initial_mention,
                           "needs_clarification": False})

    store = ShopVoteStore(":memory:")
    _INTAKE_STORES.append(store)
    intake = ShopModerationIntake(
        store=store, service=stack.service, llm=FakeLLM(payload),
        now_fn=lambda: int(NOW.timestamp()), db=db)
    intake._profile_service = _FakeProfileService()
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    stack.intake = intake
    return intake


def _bot_question_card(message_id_or_session):
    from types import SimpleNamespace
    ephemeral_id = None
    if hasattr(message_id_or_session, "token"):
        session = message_id_or_session
        owner = panel_handler._owner_delivery_for(
            panel_handler._session_logical(session))
        if owner is not None and owner.transport == "ephemeral" \
                and owner.ephemeral_message_id:
            ephemeral_id = int(owner.ephemeral_message_id)
        message_id = int(session.session_message_id
                         or session.panel_message_id or 0)
    else:
        message_id = int(message_id_or_session)
    card = SimpleNamespace(
        message_id=message_id,
        from_user=SimpleNamespace(id=int(BOT_ID), username="adminbot",
                                  first_name="Adminbot", last_name="",
                                  is_bot=True))
    if ephemeral_id:
        card.ephemeral_message_id = ephemeral_id
    return card


def _last_card(stack):
    return stack.bot.edited[-1] if stack.bot.edited else stack.bot.sent[-1]


async def _choose_edit_field(stack, field: str) -> None:
    """Owner §5: the card has one "Изменить" entry, then the field chooser."""
    for data in _callbacks(_last_card(stack)):
        if str(data).startswith("sp:ie:"):
            await panel_handler.shop_panel_callback(
                FakeCallback(str(data), bot=stack.bot))
            break
    else:
        raise AssertionError("no Изменить button on the card")
    choose = FakeCallback(_field_data(_last_card(stack), field), bot=stack.bot)
    await panel_handler.shop_panel_callback(choose)


async def _start_name_checkout(stack, *, text="замуть Петю на час"):
    from tests.test_shop_natural_purchase import make_service_plan
    message = FakeMessage(text, bot=stack.bot, message_id=730)
    plan = make_service_plan("moderation", description=text,
                             duration_seconds=3600)
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview", session
    assert session.reply_target is None, session.reply_target
    await _choose_edit_field(stack, "target")
    assert session.stage == "awaiting_edit_target", session.stage
    return session


async def _answer_replying_to_bot_card(stack, session, text):
    card = _bot_question_card(session)
    message = FakeMessage(text, bot=stack.bot, message_id=740,
                          reply_to_message=card)
    await panel_handler.shop_panel_pending_input(message)


@pytest.mark.asyncio
async def test_name_started_target_edit_replying_to_bot_card_keeps_checkout():
    petya = _member_named(user_id=5006, first="Петя")
    db = LightWorkerDb(_filler_rows() + [_member_row(), petya])
    stack = _stack()
    _wire_name_started(stack, initial_mention="LightWorker",
                       edit_mention="Петя", db=db)
    session = await _start_name_checkout(stack)

    await _answer_replying_to_bot_card(stack, session, "нет, Петя")

    assert session.stage == "intake_preview", session.stage
    card = _last_card(stack)["text"]
    # The resolved participant (id 5006) is rendered on the preview, not the
    # bot that asked the question.
    assert "@u5006" in card
    assert "самому боту" not in card.lower()


@pytest.mark.asyncio
async def test_name_started_target_edit_replying_to_bot_card_without_name_asks():
    petya = _member_named(user_id=5006, first="Петя")
    db = LightWorkerDb(_filler_rows() + [_member_row(), petya])
    stack = _stack()
    _wire_name_started(stack, initial_mention="LightWorker",
                       edit_mention="", db=db)
    session = await _start_name_checkout(stack)

    await _answer_replying_to_bot_card(stack, session, "не его")

    assert session.stage == "awaiting_edit_target", session.stage
    card = _last_card(stack)["text"].lower()
    assert "ник" in card or "имя" in card or "username" in card
    assert "самому боту" not in card


async def _open_target_editor(stack):
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    reply = FakeMessage("Заткнуть Лёху на час", bot=stack.bot,
                        reply_to_message=_target_message())
    await panel_handler.shop_panel_pending_input(reply)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview", session

    await _choose_edit_field(stack, "target")
    assert session.stage == "awaiting_edit_target", session.stage
    return session


async def _send_edit(stack, text: str, *, user_id: int = OTHER,
                     name: str = "Алина", message_id: int = 88):
    message = FakeMessage(
        text, bot=stack.bot,
        reply_to_message=_target_message(
            user_id=user_id, username=f"u{user_id}", name=name,
            message_id=message_id))
    await panel_handler.shop_panel_pending_input(message)


async def _answer_with_reply_and_expect_preview(stack, session):
    await _send_edit(stack, "это она")
    assert session.stage == "intake_preview", session.stage
    assert f"@u{OTHER}" in stack.bot.edited[-1]["text"]


@pytest.mark.asyncio
async def test_ambiguous_target_edit_keeps_target_editor_and_continues():
    stack = _stack()
    _wire(stack, edit_mention="Тёзка",
          aliases={str(PRIOR): "Тёзка", str(OTHER): "Тёзка"})
    session = await _open_target_editor(stack)

    await _send_edit(stack, "нет, Тёзка")
    assert session.stage == "awaiting_edit_target", session.stage
    card = stack.bot.edited[-1]["text"].lower()
    assert "несколько участников" in card

    # The next natural answer (a reply to the intended participant) reaches
    # the target editor and produces a real preview, not an action change.
    await _answer_with_reply_and_expect_preview(stack, session)


@pytest.mark.asyncio
async def test_unread_catalog_target_edit_keeps_target_editor_and_continues():
    db = LightWorkerDb(
        _filler_rows() + [_member_row()],
        name_lookup_error=RuntimeError("catalog unread"))
    stack = _stack()
    _wire(stack, edit_mention="LightWorker", db=db)
    session = await _open_target_editor(stack)

    await _send_edit(stack, "нет, LightWorker")
    assert session.stage == "awaiting_edit_target", session.stage
    card = stack.bot.edited[-1]["text"].lower()
    assert "попробуй позже" in card
    assert "не в чате" not in card

    await _answer_with_reply_and_expect_preview(stack, session)


@pytest.mark.asyncio
async def test_forbidden_membership_target_edit_keeps_target_editor_and_continues():
    db = LightWorkerDb(_filler_rows() + [_member_row()])
    stack = _stack()
    _wire(stack, edit_mention="LightWorker", db=db)
    session = await _open_target_editor(stack)

    original_bot = stack.service.bot
    stack.service.bot = _ForbiddenPanelBot(MEMBER_ID)
    try:
        await _send_edit(stack, "нет, LightWorker")
    finally:
        stack.service.bot = original_bot

    assert session.stage == "awaiting_edit_target", session.stage
    card = stack.bot.edited[-1]["text"].lower()
    assert "попробуй позже" in card
    assert "не в чате" not in card

    await _answer_with_reply_and_expect_preview(stack, session)


@pytest.mark.asyncio
async def test_target_editor_prompt_allows_naming_without_reply():
    # Owner requirement: a reply is an alternative way to identify the new
    # participant, not the only one.  The visible prompt must say that a
    # nickname/@username/ID is equally accepted.
    stack = _stack()
    _wire(stack, edit_mention="LightWorker")
    await _open_target_editor(stack)
    card = stack.bot.edited[-1]["text"].lower()
    assert "@username" in card
    assert "id" in card
    assert "ответьте" in card


# ── OWN-BOT-01: real message provenance, not message_id presence ───────────
# A genuine Telegram reply always carries a message_id.  Only a reply to the
# exact live checkout card is "the question being answered"; a reply to any
# other message is an explicit target choice.  These tests drive the real
# L1 edit route (`execute_service_request` -> `_handle_intake_edit_text` ->
# real intake), never `edit_field` directly.

def _ordinary_own_bot_message(message_id=9911):
    return SimpleNamespace(
        message_id=int(message_id),
        from_user=SimpleNamespace(id=int(BOT_ID), username="permsoc_bot",
                                  first_name="Adminbot", last_name="",
                                  is_bot=True))


def _foreign_bot_message(message_id=9912):
    return SimpleNamespace(
        message_id=int(message_id),
        from_user=SimpleNamespace(id=777001, username="otherbot",
                                  first_name="OtherBot", last_name="",
                                  is_bot=True))


def _human_message(message_id=9913, *, user_id=5006, username="petya",
                   name="Петя"):
    return SimpleNamespace(
        message_id=int(message_id),
        from_user=SimpleNamespace(id=int(user_id), username=username,
                                  first_name=name, last_name="",
                                  is_bot=False))


async def _l1_edit(stack, session, text, *, reply_to_message, relation="edit",
                   target_username=""):
    from dataclasses import replace
    from tests.test_shop_natural_purchase import make_service_plan
    message = FakeMessage(text, bot=stack.bot, message_id=9920,
                          reply_to_message=reply_to_message)
    plan = make_service_plan("moderation", description=text, relation=relation)
    if target_username and plan.service_params is not None:
        plan.service_params = replace(
            plan.service_params, target_username=target_username)
    await panel_handler.execute_service_request(plan, message)
    return message


def _stored_session(stack, session):
    return stack.intake._store.session(session.intake_session_id)


def _assert_no_financial_effect(stack):
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []
    assert stack.grants.issued == []
    assert stack.queue.orders == []


@pytest.mark.asyncio
async def test_ordinary_own_bot_reply_without_human_target_is_refused():
    # Review r4 OWN-BOT-01: a real message_id must not turn an ordinary bot
    # message into the live question card.  No stored human exists, so the
    # explicit bot target must be refused, not answered with "whose nick?".
    petya = _member_named(user_id=5006, first="Петя")
    db = LightWorkerDb(_filler_rows() + [_member_row(), petya])
    stack = _stack()
    _wire_name_started(stack, initial_mention="LightWorker", edit_mention="",
                       db=db)
    session = await _start_name_checkout(stack)
    assert session.reply_target is None
    ordinary = _ordinary_own_bot_message()
    logical = panel_handler._session_logical(session)
    owner = panel_handler._owner_delivery_for(logical)
    assert owner is not None and owner.transport == "ephemeral"
    ephemeral_id = int(owner.ephemeral_message_id or 0)
    assert ephemeral_id and int(ordinary.message_id) != ephemeral_id

    message = await _l1_edit(stack, session, "не его",
                             reply_to_message=ordinary)

    stored = _stored_session(stack, session)
    assert stored.state == votes.SESSION_CANCELLED, stored.state
    assert stored.preview == {}
    # The truthful refusal is delivered as a reply to this turn, not as an
    # edited card for a draft that no longer exists.
    assert message.answers, "no visible refusal was sent"
    assert "бот" in str(message.answers[-1][0]).lower()
    # The stale interactive personal card is retired and detached from the
    # session (never deleted as an ordinary public message).
    assert session.stage == "cancelled"
    assert session.session_message_id is None
    assert not panel_handler._sessions.active_deliveries(logical)
    assert any(int(item.get("ephemeral_message_id") or 0) == ephemeral_id
               for item in stack.bot.deleted_ephemeral)
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_ordinary_own_bot_reply_with_stored_human_is_refused_not_restored():
    # The fresh reply to an ordinary own-bot message is an explicit target.
    # The handler must not replace it with the previously stored human.
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire(stack, edit_mention="", db=db)
    session = await _open_target_editor(stack)
    assert session.reply_target is not None
    ordinary = _ordinary_own_bot_message()

    await _l1_edit(stack, session, "не его", reply_to_message=ordinary)

    stored = _stored_session(stack, session)
    assert stored.state == votes.SESSION_CANCELLED, stored.state
    assert not (stored.preview or {}).get("intent")
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_reply_to_exact_current_card_still_asks():
    # "Ask, don't cancel": replying to the question card is not an identity.
    db = LightWorkerDb(_filler_rows() + [_member_row()])
    stack = _stack()
    _wire_name_started(stack, initial_mention="LightWorker", edit_mention="",
                       db=db)
    session = await _start_name_checkout(stack)
    card = _bot_question_card(session)
    message = FakeMessage("не его", bot=stack.bot, message_id=740,
                          reply_to_message=card)

    await panel_handler.shop_panel_pending_input(message)

    stored = _stored_session(stack, session)
    assert stored.state != votes.SESSION_CANCELLED
    assert session.stage == "awaiting_edit_target", session.stage
    assert "самому боту" not in _last_card(stack)["text"].lower()
    # "Ask, don't cancel": the live card stays, nothing is retired.
    assert session.session_message_id is not None
    assert stack.bot.deleted == []
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_named_human_text_wins_over_ordinary_bot_reply():
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire_name_started(stack, initial_mention="LightWorker", edit_mention="Петя",
                       db=db)
    session = await _start_name_checkout(stack)

    await _l1_edit(stack, session, "нет, Петя",
                   reply_to_message=_ordinary_own_bot_message())

    stored = _stored_session(stack, session)
    assert stored.state != votes.SESSION_CANCELLED
    assert session.stage == "intake_preview", session.stage
    intent = (stored.preview or {}).get("intent") or {}
    assert int(intent.get("target_user_id") or 0) == 5006
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_explicit_own_bot_username_in_edit_is_refused():
    db = LightWorkerDb(_filler_rows() + [_member_row()])
    stack = _stack()
    stack.bot.username = "permsoc_bot"
    _wire_name_started(stack, initial_mention="LightWorker", edit_mention="",
                       edit_username="permsoc_bot", db=db)
    session = await _start_name_checkout(stack)

    await _l1_edit(stack, session, "нет, @permsoc_bot",
                   reply_to_message=_ordinary_own_bot_message())

    stored = _stored_session(stack, session)
    assert stored.state == votes.SESSION_CANCELLED, stored.state
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_foreign_bot_reply_asks_instead_of_own_bot_refusal():
    db = LightWorkerDb(_filler_rows() + [_member_row()])
    stack = _stack()
    _wire_name_started(stack, initial_mention="LightWorker", edit_mention="",
                       db=db)
    session = await _start_name_checkout(stack)

    await _l1_edit(stack, session, "не его",
                   reply_to_message=_foreign_bot_message())

    stored = _stored_session(stack, session)
    assert stored.state != votes.SESSION_CANCELLED
    assert session.stage == "awaiting_edit_target", session.stage
    assert "самому боту" not in _last_card(stack)["text"].lower()
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_reply_to_real_human_previews_that_human():
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire_name_started(stack, initial_mention="LightWorker", edit_mention="",
                       db=db)
    session = await _start_name_checkout(stack)

    await _l1_edit(stack, session, "это он",
                   reply_to_message=_human_message())

    stored = _stored_session(stack, session)
    assert stored.state != votes.SESSION_CANCELLED
    assert session.stage == "intake_preview", session.stage
    intent = (stored.preview or {}).get("intent") or {}
    assert int(intent.get("target_user_id") or 0) == 5006
    _assert_no_financial_effect(stack)


# ── r6: current card vs established person vs actual reply ─────────────────
# A genuine reply to an ordinary (non-card) bot message is an explicit target
# source, never a re-confirmation of the stored human.  The intended
# addressee survives only for an exact current-card reply or no fresh reply.

async def _open_reply_preview(stack):
    start = FakeCallback("sp:start:moderation:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    reply = FakeMessage("Заткнуть Лёху на час", bot=stack.bot,
                        reply_to_message=_target_message())
    await panel_handler.shop_panel_pending_input(reply)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview", session
    return session


async def _l1_continue(stack, session, text, *, reply_to_message):
    from tests.test_shop_natural_purchase import make_service_plan
    message = FakeMessage(text, bot=stack.bot, message_id=9930,
                          reply_to_message=reply_to_message)
    plan = make_service_plan("moderation", description=text,
                             duration_seconds=3600, relation="continue")
    await panel_handler.execute_service_request(plan, message)
    return message


@pytest.mark.asyncio
async def test_current_card_target_edit_with_saved_human_clarifies():
    # OWN-BOT-02: answering the target editor card with "не его" while a
    # human is stored must not re-preview that rejected person.  The old
    # confirm must not create an order, and another buyer stays isolated.
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire(stack, edit_mention="", db=db)
    session = await _open_reply_preview(stack)
    old_confirm = next(cb for cb in _callbacks(_last_card(stack))
                       if cb.startswith("sp:ic:"))
    await _choose_edit_field(stack, "target")
    assert session.stage == "awaiting_edit_target", session.stage
    assert session.reply_target and int(session.reply_target["user_id"]) == 5005

    card = _bot_question_card(session)
    await panel_handler.shop_panel_pending_input(
        FakeMessage("не его", bot=stack.bot, message_id=740,
                    reply_to_message=card))

    stored = _stored_session(stack, session)
    assert session.stage == "awaiting_edit_target", session.stage
    assert stored.state != votes.SESSION_CANCELLED, stored.state
    assert not (stored.preview or {}).get("intent"), stored.preview
    assert not int(((stored.preview or {}).get("intent") or {}
                    ).get("target_user_id") or 0), stored.preview
    _assert_no_financial_effect(stack)

    # The retained old confirm from the pre-clarification card is stale.
    cb = FakeCallback(old_confirm, bot=stack.bot)
    await panel_handler.shop_panel_callback(cb)
    assert cb.answers, "stale confirm was not answered"
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    # A parallel buyer's checkout is independent.
    start = FakeCallback("sp:start:moderation:3600", user_id=OTHER,
                         bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    other = panel_handler._sessions.get(CHAT, OTHER)
    await panel_handler.shop_panel_pending_input(
        FakeMessage("Заткнуть Другого на час", user_id=OTHER, bot=stack.bot,
                    message_id=731,
                    reply_to_message=_target_message(
                        user_id=OTHER, username="another", name="Другой",
                        message_id=302)))
    other_after = panel_handler._sessions.get(CHAT, OTHER)
    assert other_after is not None
    assert other_after.stage == other.stage
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_describe_continuation_ordinary_bot_with_saved_human_not_restored():
    # OWN-BOT-01: a fresh reply to an ordinary own-bot message in a describe
    # continuation must not be replaced by the stored human 5005.
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire(stack, edit_mention="", db=db)
    session = await _open_target_editor(stack)
    assert session.reply_target and int(session.reply_target["user_id"]) == 5005

    await _l1_continue(stack, session, "не его",
                       reply_to_message=_ordinary_own_bot_message())

    stored = _stored_session(stack, session)
    intent = (stored.preview or {}).get("intent") or {}
    assert int(intent.get("target_user_id") or 0) != 5005, stored.preview
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_describe_continuation_current_card_keeps_actual_established_target():
    # 03_CTRL: the exact card is the question, not an identity; the
    # established human stays (assert the ACTUAL target, not just "not
    # cancelled").
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire(stack, edit_mention="", db=db)
    session = await _open_target_editor(stack)
    card = _bot_question_card(session)

    await _l1_continue(stack, session, "на час", reply_to_message=card)

    stored = _stored_session(stack, session)
    intent = (stored.preview or {}).get("intent") or {}
    assert int(intent.get("target_user_id") or 0) == 5005, stored.preview
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_duration_edit_on_current_card_keeps_actual_established_target():
    # A term edit is not a target choice: the established human survives.
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire(stack, edit_mention="", db=db)
    session = await _open_reply_preview(stack)

    await _choose_edit_field(stack, "duration")
    await panel_handler.shop_panel_callback(
        FakeCallback(_duration_data(_last_card(stack), 7200), bot=stack.bot))

    stored = _stored_session(stack, session)
    intent = (stored.preview or {}).get("intent") or {}
    assert int(intent.get("target_user_id") or 0) == 5005, stored.preview
    assert int(intent.get("duration_seconds") or 0) == 7200, stored.preview
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_new_request_ordinary_bot_without_human_clarifies_not_refuses():
    # 04: a new request replying to an ordinary own-bot message without an
    # explicit human is an honest clarification, not a forced refusal.
    from tests.test_shop_natural_purchase import make_service_plan
    db = LightWorkerDb(_filler_rows() + [_member_row()])
    stack = _stack()
    _wire(stack, edit_mention="", db=db)
    message = FakeMessage("замуть его на час", bot=stack.bot, message_id=9921,
                          reply_to_message=_ordinary_own_bot_message())
    await panel_handler.execute_service_request(
        make_service_plan("moderation", description="замуть его на час",
                          duration_seconds=3600), message)

    session = panel_handler._sessions.get(CHAT, BUYER)
    stored = _stored_session(stack, session)
    intent = (stored.preview or {}).get("intent") or {}
    assert not int(intent.get("target_user_id") or 0), stored.preview
    assert stored.state != votes.SESSION_CANCELLED, stored.state
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_relation_continue_ordinary_bot_does_not_revive_saved_human():
    # Review r5 residual: an ordinary own-bot reply in a relation=continue
    # turn must not be replaced by PanelSession.reply_target and preview the
    # removed/previous participant again.
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire(stack, edit_mention="", db=db)
    session = await _open_target_editor(stack)
    assert session.reply_target and int(session.reply_target["user_id"]) == 5005

    await _l1_continue(stack, session, "на час",
                       reply_to_message=_ordinary_own_bot_message())

    stored = _stored_session(stack, session)
    intent = (stored.preview or {}).get("intent") or {}
    assert int(intent.get("target_user_id") or 0) != 5005, stored.preview
    assert "@u5005" not in _last_card(stack)["text"]
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_rejected_target_does_not_revive_on_later_continue():
    # After the live card rejects the saved human, the panel pointer is not a
    # hidden identity for a later term-only continuation.
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire(stack, edit_mention="", db=db)
    session = await _open_target_editor(stack)
    card = _bot_question_card(session)
    await panel_handler.shop_panel_pending_input(
        FakeMessage("не его", bot=stack.bot, message_id=741,
                    reply_to_message=card))
    assert session.reply_target is None
    assert session.stage == "awaiting_edit_target", session.stage

    await _l1_continue(stack, session, "на час",
                       reply_to_message=_bot_question_card(session))

    stored = _stored_session(stack, session)
    intent = (stored.preview or {}).get("intent") or {}
    assert int(intent.get("target_user_id") or 0) != 5005, stored.preview
    assert stored.state != votes.SESSION_CANCELLED, stored.state
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_old_confirm_after_own_bot_refusal_is_stale_and_other_buyer_isolated():
    # After a real own-bot refusal retires the card, its retained confirm
    # cannot create an order; a parallel buyer is untouched.
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire(stack, edit_mention="", db=db)
    session = await _open_reply_preview(stack)
    old_confirm = next(cb for cb in _callbacks(_last_card(stack))
                       if cb.startswith("sp:ic:"))
    await _choose_edit_field(stack, "target")
    assert session.stage == "awaiting_edit_target", session.stage

    await _l1_edit(stack, session, "не его",
                   reply_to_message=_ordinary_own_bot_message())

    stored = _stored_session(stack, session)
    assert stored.state == votes.SESSION_CANCELLED, stored.state
    assert session.stage == "cancelled"

    cb = FakeCallback(old_confirm, bot=stack.bot)
    await panel_handler.shop_panel_callback(cb)
    assert cb.answers, "stale confirm was not answered"
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    start = FakeCallback("sp:start:moderation:3600", user_id=OTHER,
                         bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    assert panel_handler._sessions.get(CHAT, OTHER) is not None
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_typed_target_clarification_clears_panel_pointer_and_does_not_revive():
    # A typed unresolved target (not only the generic "target" code) leaves
    # the durable checkout without an addressee.  The panel pointer must not
    # keep the old human for a later term-only relation=continue turn.
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire(stack, edit_mention="Несуществующий", db=db)
    session = await _open_target_editor(stack)
    assert session.reply_target and int(session.reply_target["user_id"]) == 5005
    card = _bot_question_card(session)

    await _l1_edit(stack, session, "нет, Несуществующий",
                   reply_to_message=card)

    stored = _stored_session(stack, session)
    assert stored.state != votes.SESSION_CANCELLED, stored.state
    assert session.stage == "awaiting_edit_target", session.stage
    assert session.reply_target is None
    assert stored.missing and any(
        str(item).startswith("target") for item in stored.missing), stored.missing
    intent = dict(stored.intent or {})
    assert not int(intent.get("target_user_id") or 0), intent
    params = dict(intent.get("params") or {})
    assert not int(params.get("target_user_id") or 0), params

    # A later plain term turn must ask for the participant, not preview 5005.
    await _l1_continue(stack, session, "на час", reply_to_message=None)

    stored = _stored_session(stack, session)
    intent = (stored.preview or {}).get("intent") or {}
    assert int(intent.get("target_user_id") or 0) != 5005, stored.preview
    assert "@u5005" not in _last_card(stack)["text"]
    _assert_no_financial_effect(stack)


def _wire_typed_describe(stack, *, db, username="", mention=""):
    """Real intake whose describe read names a typed target once."""
    needle = username or mention

    def payload(messages):
        text = str(messages[-1].get("content") or "")
        if needle and needle in text:
            body = {"capability": "mute", "duration_seconds": 3600,
                    "needs_clarification": False}
            if username:
                body["target_username"] = username
            if mention:
                body["target_mention"] = mention
            return json.dumps(body)
        return json.dumps({"capability": "mute", "duration_seconds": 3600,
                           "target_ref": "reply",
                           "needs_clarification": False})

    store = ShopVoteStore(":memory:")
    _INTAKE_STORES.append(store)
    intake = ShopModerationIntake(
        store=store, service=stack.service, llm=FakeLLM(payload),
        now_fn=lambda: int(NOW.timestamp()), db=db)
    intake._profile_service = _FakeProfileService()
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    stack.intake = intake
    return intake


@pytest.mark.asyncio
async def test_describe_typed_target_clarification_clears_panel_pointer():
    # Reviewer r6 follow-up: a typed target clarification reached through the
    # describe/relation=continue path must clear the stale panel pointer and
    # must not let a later no-reply continuation revive the old human 5005.
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire_typed_describe(stack, db=db, username="net_takogo")
    session = await _open_target_editor(stack)
    assert session.reply_target and int(session.reply_target["user_id"]) == 5005
    assert session.stage == "awaiting_edit_target", session.stage

    await _l1_continue(stack, session, "нет, @net_takogo на час",
                       reply_to_message=None)

    stored = _stored_session(stack, session)
    assert stored.state != votes.SESSION_CANCELLED, stored.state
    assert stored.missing and any(
        str(item).startswith("target") for item in stored.missing), stored.missing
    assert session.reply_target is None
    intent = dict(stored.intent or {})
    params = dict(intent.get("params") or {})
    assert not int(intent.get("target_user_id") or 0), intent
    assert not int(params.get("target_user_id") or 0), intent
    # The honest typed source-unavailable pending identity is preserved.
    assert params.get("target_resolution") == "source_unavailable", params
    assert params.get("target_username") == "net_takogo", params

    await _l1_continue(stack, session, "на час", reply_to_message=None)

    stored = _stored_session(stack, session)
    intent = (stored.preview or {}).get("intent") or {}
    assert int(intent.get("target_user_id") or 0) != 5005, stored.preview
    assert "@u5005" not in _last_card(stack)["text"]
    # The pending source-unavailable identity is still the honest wait state.
    assert "target_source_unavailable" in tuple(stored.missing or ()), (
        stored.missing)
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_describe_target_unresolved_clarification_clears_panel_pointer():
    # The generic typed unresolved code (not only source_unavailable) reached
    # through describe must also clear the panel pointer and never revive the
    # old human on a no-reply continuation.
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire_typed_describe(stack, db=db, mention="Несуществующий")
    session = await _open_target_editor(stack)
    assert session.reply_target and int(session.reply_target["user_id"]) == 5005

    await _l1_continue(stack, session, "нет, Несуществующий на час",
                       reply_to_message=None)

    stored = _stored_session(stack, session)
    assert stored.state != votes.SESSION_CANCELLED, stored.state
    assert "target_unresolved" in tuple(stored.missing or ()), stored.missing
    assert session.reply_target is None
    intent = dict(stored.intent or {})
    params = dict(intent.get("params") or {})
    assert not int(intent.get("target_user_id") or 0), intent
    assert not int(params.get("target_user_id") or 0), intent
    assert not (intent.get("addressee") or {}), intent

    await _l1_continue(stack, session, "на час", reply_to_message=None)

    stored = _stored_session(stack, session)
    intent = (stored.preview or {}).get("intent") or {}
    assert int(intent.get("target_user_id") or 0) != 5005, stored.preview
    assert "@u5005" not in _last_card(stack)["text"]
    _assert_no_financial_effect(stack)


@pytest.mark.asyncio
async def test_plain_target_correction_with_relation_continue_keeps_intake():
    """LP-SEMANTIC-E2E DEF-1: a plain correction in awaiting_edit_target may
    arrive from L1 as relation=continue; it must still route to the existing
    target editor and preserve the intake instead of resetting it."""
    db = LightWorkerDb(_filler_rows() + [_member_row(),
                                         _member_named(user_id=5006,
                                                       first="Петя")])
    stack = _stack()
    _wire_name_started(stack, initial_mention="LightWorker", edit_mention="Петя",
                       db=db)
    session = await _start_name_checkout(stack)
    intake_id = session.intake_session_id
    assert session.stage in ("intake_preview", "awaiting_edit_target")
    session.stage = "awaiting_edit_target"
    panel_handler._sessions.save(session)

    await _l1_edit(stack, session, "это Петя", relation="continue",
                   target_username="Петя",
                   reply_to_message=_ordinary_own_bot_message())

    stored = _stored_session(stack, session)
    assert stored.state != votes.SESSION_CANCELLED
    assert stored.session_id == intake_id
    assert session.stage == "intake_preview", session.stage
    intent = (stored.preview or {}).get("intent") or {}
    assert int(intent.get("target_user_id") or 0) == 5006
    _assert_no_financial_effect(stack)
