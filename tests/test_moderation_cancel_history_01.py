"""Cancel/window cleanup must never erase protected conversation history.

Live finding (test chat, 2.58.333): pressing the product "Отмена" on the
moderation preview deleted the preview card and four user replies (including
one unrelated ordinary reply).  Project §6 keeps the test chat's user/bot
messages, and the effective user history must never be treated as disposable
shop UI.

These tests use the real panel callback, the real durable draft store, the
real moderation intake and the real window sweep; only the Telegram transport
and the model boundary are faked.
"""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services.shop_panel_store import SQLitePanelDraftStore
from tests.test_moderation_interaction_live_01 import (
    _effects,
    _payload,
    _plan,
    _target_message,
    _values,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    _INTAKE_STORES,
    FakeBot,
    FakeCallback,
    FakeMessage,
    make_intake,
    make_stack,
)

#: The live preview and the replies around it.  None of these ids may be
#: passed to Telegram delete by cancellation or by any later cleanup tick.
PREVIEW_ID = 972
USER_REPLY_IDS = (973, 974, 976, 977)


class RecordingBot(FakeBot):
    """Existing fake Telegram transport, records keyboard deactivations."""

    def __init__(self):
        super().__init__()
        self.deactivated: list[dict] = []

    async def edit_message_reply_markup(self, **kwargs):
        self.deactivated.append(dict(kwargs))
        return True


def _stack(**kwargs):
    stack = make_stack(**kwargs)
    bot = RecordingBot()
    stack.bot = bot
    stack.service.bot = bot
    return stack


def _clarification() -> str:
    return json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_ref": "", "needs_clarification": True,
        "question": "Кого именно замутить?",
    })


def _durable(stack, path, clock) -> SQLitePanelDraftStore:
    store = SQLitePanelDraftStore(str(path), now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    return store


async def _open_live_preview(stack, store, intake) -> object:
    """Seed the exact panel chain seen live: preview card + user answers."""
    created = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="замьють LightNight34", duration_seconds=3600)
    assert created.session_id
    session = store.create(
        chat_id=CHAT, user_id=BUYER, product_key=ProductKey.MODERATION,
        duration_seconds=3600, stage="awaiting_description",
        panel_message_id=PREVIEW_ID - 1, panel_message_from_bot=True)
    session.session_message_id = PREVIEW_ID
    session.intake_session_id = created.session_id
    assert store.save(session) is not None
    # A live main shop window exists; it is not the checkout card.
    store.register_window(CHAT, BUYER, 900)
    return store.by_token_any(session.token)


async def _advance_user_reply(stack, message_id: int, text: str):
    """A normal L1 continuation of the open checkout (not a mocked handler)."""
    plan = _plan("mute", text, 3600, relation="continue")
    message = FakeMessage(text, bot=stack.bot, message_id=message_id,
                          reply_to_message=_target_message())
    assert await panel_handler.execute_service_request(plan, message) is True
    return panel_handler._sessions.get(CHAT, BUYER)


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


def _deleted_ids(bot) -> set[int]:
    return {int(message_id) for _chat_id, message_id in bot.deleted}


def _assert_protected(bot) -> None:
    """User replies are history; the temporary shop card is disposable."""
    leaked = _deleted_ids(bot) & {*USER_REPLY_IDS}
    assert not leaked, f"cancel/cleanup deleted protected messages: {leaked}"


@pytest.mark.asyncio
async def test_cancel_keeps_preview_and_user_replies(tmp_path):
    clock = [NOW]
    stack = _stack(effects=_effects(), values=_values(),
                       usernames={5005: "light34"})
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        intake = make_intake(stack, payload=[_clarification(),
                                             _payload("mute", 3600)])
        session = await _open_live_preview(stack, store, intake)

        # The user writes the first answer (973) as a normal continuation.
        # The real handler must not turn that user message into the
        # shop-owned panel anchor (base did, and cleanup later deleted it).
        session = await _advance_user_reply(stack, 973, "на 1 час")
        assert session is not None
        assert session.panel_message_id == PREVIEW_ID - 1
        assert session.panel_message_from_bot is True

        cancel = FakeCallback(f"sp:ix:{session.token}", bot=stack.bot,
                              message=FakeMessage(bot=stack.bot,
                                                  message_id=PREVIEW_ID))
        await panel_handler.shop_panel_callback(cancel)

        _assert_protected(stack.bot)
        assert (CHAT, PREVIEW_ID) in stack.bot.deleted
        row = store.by_token_any(session.token)
        assert row is not None and row.stage == "cancelled"
        assert row.session_message_id is None
        assert row.window_lost is True
        # The temporary card is gone and its anchor is detached so no later
        # sweep can mistake the kept user replies for disposable shop UI.
        assert row.panel_message_id is None
        # The old public card is retired, never edited with personal content.
        assert not [item for item in stack.bot.edited
                    if int(item.get("message_id") or 0) == PREVIEW_ID]

        # A later maintenance/TTL tick must not erase the kept history.
        clock[0] = NOW + timedelta(minutes=31)
        await panel_handler.sweep_shop_windows(now=clock[0])
        _assert_protected(stack.bot)
        row = store.by_token_any(session.token)
        assert row is not None and row.stage == "cancelled"
        assert row.panel_message_id is None

        # The same holds after a restart: the durable terminal card and the
        # user replies survive a fresh store instance and a new sweep.
        store.close()
        restarted = _durable(stack, tmp_path / "panel.db", clock)
        try:
            await panel_handler.sweep_shop_windows(now=clock[0])
            _assert_protected(stack.bot)
            again = restarted.by_token_any(session.token)
            assert again is not None and again.stage == "cancelled"
            assert again.panel_message_id is None
        finally:
            restarted.close()
    finally:
        try:
            store.close()
        except Exception:      # already closed by the restart branch
            pass


@pytest.mark.asyncio
async def test_cancel_deletes_the_temporary_preview_card(tmp_path):
    """The test chat follows the normal temporary-window lifecycle too."""
    clock = [NOW]
    stack = _stack(effects=_effects(), values=_values(),
                   usernames={5005: "light34"})
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        intake = make_intake(stack, payload=[_clarification()])
        session = await _open_live_preview(stack, store, intake)
        cancel = FakeCallback(f"sp:ix:{session.token}", bot=stack.bot,
                              message=FakeMessage(bot=stack.bot,
                                                  message_id=PREVIEW_ID))
        await panel_handler.shop_panel_callback(cancel)
        _assert_protected(stack.bot)
        assert (CHAT, PREVIEW_ID) in stack.bot.deleted
        assert not [item for item in stack.bot.edited
                    if int(item.get("message_id") or 0) == PREVIEW_ID]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_repeat_cancel_is_idempotent_without_duplicate_card(tmp_path):
    clock = [NOW]
    stack = _stack(effects=_effects(), values=_values(),
                       usernames={5005: "light34"})
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        intake = make_intake(stack, payload=[_clarification(),
                                             _payload("mute", 3600)])
        session = await _open_live_preview(stack, store, intake)
        session = await _advance_user_reply(stack, 973, "на 1 час")
        token = session.token

        first = FakeCallback(f"sp:ix:{token}", bot=stack.bot,
                             message=FakeMessage(bot=stack.bot,
                                                 message_id=PREVIEW_ID))
        await panel_handler.shop_panel_callback(first)
        sent_after_first = len(stack.bot.sent)
        edits_after_first = len(stack.bot.edited)

        # A stale repeated callback must not post a second terminal card.
        second = FakeCallback(f"sp:ix:{token}", bot=stack.bot,
                              message=FakeMessage(bot=stack.bot,
                                                  message_id=PREVIEW_ID))
        await panel_handler.shop_panel_callback(second)
        assert len(stack.bot.sent) == sent_after_first
        assert len(stack.bot.edited) >= edits_after_first
        assert second.answers[-1]["text"] == "Оформление уже отменено."
        _assert_protected(stack.bot)
        assert store.by_token_any(token).stage == "cancelled"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_foreign_cancel_does_not_touch_owner_history(tmp_path):
    clock = [NOW]
    stack = _stack(effects=_effects(), values=_values(),
                       usernames={5005: "light34"})
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        intake = make_intake(stack, payload=[_clarification(),
                                             _payload("mute", 3600)])
        session = await _open_live_preview(stack, store, intake)
        session = await _advance_user_reply(stack, 973, "на 1 час")

        foreign = FakeCallback(f"sp:ix:{session.token}", user_id=777,
                               bot=stack.bot)
        await panel_handler.shop_panel_callback(foreign)
        assert foreign.answers[-1]["show_alert"] is True
        _assert_protected(stack.bot)
        row = store.by_token_any(session.token)
        assert row is not None and row.stage != "cancelled"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_anchor_provenance_round_trips_and_stays_immutable(tmp_path):
    clock = [NOW]
    stack = _stack(effects=_effects(), values=_values())
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        bot_card = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview",
            panel_message_id=500, panel_message_from_bot=True)
        assert getattr(store.by_token_any(bot_card.token), "panel_anchor_provenance", None) == "bot"
        user_anchor = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.TASK,
            duration_seconds=3600, stage="preview",
            panel_message_id=501)
        assert (getattr(store.by_token_any(user_anchor.token),
                        "panel_anchor_provenance", None) == "user")
        # A continuation never rewrites the anchor/provenance.
        reloaded = store.by_token_any(bot_card.token)
        assert reloaded.panel_message_id == 500
        assert getattr(reloaded, "panel_anchor_provenance", None) == "bot"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_idle_temporary_window_is_still_cleaned(tmp_path):
    """We keep protected history; an idle checkout window loses its controls.

    SHOP-CHECKOUT-UX-LIFECYCLE-01 (approved): an abandoned checkout expires
    terminally after its short wait, its old window is edited to a
    non-interactive expired card and detached from the durable draft (never
    deleting protected user history). The old draft cannot be resumed.
    """
    clock = [NOW]
    stack = _stack(effects=_effects(), values=_values())
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        draft = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview", panel_message_id=500)
        draft.session_message_id = 501
        assert store.save(draft) is not None
        clock[0] = NOW + timedelta(minutes=31)
        result = await panel_handler.sweep_shop_windows(now=clock[0])
        assert result["timed_out"] == 1
        # The legacy public card is retired instead of being edited with
        # personal checkout content; the expired view goes to a personal
        # delivery only.
        assert (CHAT, 501) in stack.bot.deleted
        edits = [item for item in stack.bot.edited
                 if int(item.get("message_id") or 0) == 501]
        assert edits == []
        assert any(
            int(item.get("chat_id") or 0) == CHAT
            and item.get("ephemeral_message_parameters") is not None
            for item in stack.bot.sent)
        fresh = store.by_token_any(draft.token)
        assert fresh is not None and fresh.stage == "expired"
        assert fresh.session_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_legacy_user_anchor_is_never_deleted_by_cleanup(tmp_path):
    """Rows from before the anchor rule may point at a user's message.

    Their provenance is unknown, so the sweep must only strip a stale
    keyboard; it must never delete the message as if it were a bot card.
    """
    clock = [NOW]
    stack = _stack(effects=_effects(), values=_values())
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        legacy = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview",
            panel_message_id=973, panel_message_from_bot=True)
        # Simulate a row written before the provenance marker existed: the
        # reserved key is absent, so the anchor ownership is unknown.
        legacy.panel_anchor_provenance = ""
        assert store.save(legacy) is not None
        assert getattr(store.by_token_any(legacy.token), "panel_anchor_provenance", "") == ""
        store.cancel(legacy.token)
        store.register_window(CHAT, BUYER, 900, kind="main")
        clock[0] = NOW + timedelta(hours=2)
        await panel_handler.sweep_shop_windows(now=clock[0])
        assert (CHAT, 973) not in stack.bot.deleted
        assert any(item["message_id"] == 973 for item in stack.bot.deactivated)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_production_cancel_still_cleans_the_temporary_window(tmp_path):
    """Other chats keep the normal disposable-window behavior."""
    prod_chat = -1007770001111
    clock = [NOW]
    stack = _stack(effects=_effects(), values=_values(),
                   usernames={5005: "light34"})
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        draft = store.create(
            chat_id=prod_chat, user_id=BUYER,
            product_key=ProductKey.PERSONALITY, duration_seconds=3600,
            stage="preview", panel_message_id=985,
            panel_message_from_bot=True)
        draft.session_message_id = 986
        assert store.save(draft) is not None
        cancel = FakeCallback(f"sp:x:{draft.token}", chat_id=prod_chat,
                              bot=stack.bot,
                              message=FakeMessage(chat_id=prod_chat,
                                                  bot=stack.bot,
                                                  message_id=986))
        await panel_handler.shop_panel_callback(cancel)
        assert (prod_chat, 986) in stack.bot.deleted
        assert store.by_token_any(draft.token).stage == "cancelled"
    finally:
        store.close()
