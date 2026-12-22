"""Live 2.58.340 rev220: real aiogram Dispatcher-level reply repros.

Two production-order routers are built (Direct 0h before the shop panel), real
aiogram Message/Update objects are fed to ``Dispatcher.feed_update`` and a fake
bot only records transport calls.  The model is a controlled fake at the LLM
boundary; the handler/router/pending/delivery logic is real.
"""
from __future__ import annotations

import datetime
import html
import json
import re

import pytest
from aiogram import Dispatcher
from aiogram.types import Chat, Message, Update, User

from config.settings import Settings
from handlers import direct_chat as direct_handler
from handlers import shop_panel as panel_handler
from handlers import shop_votes as votes_handler
from services.direct_chat_service import DirectChatService, DirectChatThrottle
from services.summary_aliases import AliasResolver
from tests.test_direct_chat import FakeDB, FakeMemory
from tests.test_moderation_interaction_live_01 import _payload, _values
from tests.test_shop_natural_purchase import _effects
from tests.test_shop_panel import BUYER, CHAT, FakeBot, make_intake, make_stack

BOT_ID = 42
BOT_USERNAME = "permsoc_bot"
SELLER = 9001


def _user(user_id: int, name: str = "LightBaller") -> User:
    return User(id=user_id, is_bot=False, first_name=name,
                username=name.lower())


def _bot_user() -> User:
    return User(id=BOT_ID, is_bot=True, first_name="Бот",
                username=BOT_USERNAME)


def _message(text: str, message_id: int, *, user: User,
             reply_to: Message | None = None) -> Message:
    return Message(
        message_id=message_id,
        date=datetime.datetime.now(datetime.timezone.utc),
        chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
        from_user=user,
        text=text,
        reply_to_message=reply_to,
    )


class DirectEchoLLM:
    """Legacy Direct model boundary: answer only the current question."""

    def __init__(self, prefix: str = "Ответ: "):
        self.prefix = prefix
        self.messages = []

    async def generate(self, messages, **kwargs):
        self.messages = messages
        blob = "\n".join(str(item.get("content", "")) for item in messages)
        match = re.search(r"<Current_Question>\n(.*?)\n</Current_Question>",
                          blob, re.S)
        if not match:
            return "Не понял запрос."
        return self.prefix + html.unescape(match.group(1))


class RecordingBot(FakeBot):
    """Real bot boundary for the router; records sends/edits, never network."""

    def __init__(self, *, fail_edit: bool = False):
        super().__init__()
        self.id = BOT_ID
        self.fail_edit = fail_edit
        self.reactions = []

    async def me(self):
        return User(id=BOT_ID, is_bot=True, first_name="Бот",
                    username=BOT_USERNAME)

    async def send_message(self, chat_id=None, text=None, **kwargs):
        # aiogram's real call is positional in services.telegram_send; the
        # shared FakeBot only accepts keyword arguments.
        if chat_id is not None:
            kwargs["chat_id"] = chat_id
        if text is not None:
            kwargs["text"] = text
        return await super().send_message(**kwargs)

    async def edit_message_text(self, **kwargs):
        if self.fail_edit:
            raise RuntimeError("message is not modified")
        return await super().edit_message_text(**kwargs)

    async def set_message_reaction(self, *args, **kwargs):
        self.reactions.append((args, kwargs))
        return True


def _make_service(llm) -> DirectChatService:
    return DirectChatService(
        memory=FakeMemory(window=[]),
        db=FakeDB(),
        llm=llm,
        aliases=AliasResolver("{}"),
        throttle=DirectChatThrottle(10, 300.0),
        bot_id=BOT_ID,
        bot_username=BOT_USERNAME,
        pending_session=panel_handler.try_pending_session,
        service_request=panel_handler.execute_service_request,
    )


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    monkeypatch.setattr(Settings, "DIRECT_L1_ENABLED", False)
    monkeypatch.setattr(Settings, "DIRECT_RESPONSE_PLAN_ENABLED", False,
                        raising=False)
    direct_handler.direct_chat_router._parent_router = None
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel_handler.panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    direct_handler.setup_direct_chat(None, None, None)
    direct_handler.direct_chat_router._parent_router = None
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel_handler.panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def _dispatcher() -> Dispatcher:
    dp = Dispatcher()
    # Production order: Direct 0h before the later shop panel router.
    dp.include_router(direct_handler.direct_chat_router)
    dp.include_router(panel_handler.shop_panel_router)
    return dp


def test_direct_prefix_strips_only_the_bot_not_the_target():
    from services.direct_chat_service import _strip_direct_prefix

    assert _strip_direct_prefix(
        "@permsoc_bot, замуть", "permsoc_bot") == "замуть"
    assert _strip_direct_prefix(
        "@permsoc_bot @NoSuchUser_zzz замуть", "permsoc_bot") == \
        "@NoSuchUser_zzz замуть"
    assert _strip_direct_prefix(
        "@NoSuchUser_zzz", "permsoc_bot") == "@NoSuchUser_zzz"
    assert _strip_direct_prefix(
        "@NoSuchUser_zzz", "") == "@NoSuchUser_zzz"
    assert _strip_direct_prefix("бот, замуть", "permsoc_bot") == "замуть"


@pytest.mark.asyncio
async def test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer():
    """B7: a panel prompt reply that resolves nothing must reach Direct."""
    stack = make_stack(effects=_effects(), values=_values())
    panel_handler.setup_shop_panel(stack.service)
    clarification = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_ref": "", "needs_clarification": True,
        "question": "Кого именно замутить на 1 час?",
    })
    # The panel hook and a later Direct turn use the same intake parser; both
    # answers are the same clarification, which is exactly the no-progress
    # case.
    intake = make_intake(stack, payload=lambda _messages: clarification)
    created = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="замуть на час")
    assert created.session_id
    session = panel_handler._sessions.create(
        chat_id=CHAT, user_id=BUYER,
        product_key=panel_handler.ProductKey.MODERATION,
        duration_seconds=3600, stage="awaiting_description",
        panel_message_id=877)
    session.session_message_id = 877
    session.intake_session_id = created.session_id

    llm = DirectEchoLLM()
    direct_handler.setup_direct_chat(
        _make_service(llm), BOT_ID, BOT_USERNAME)
    bot = RecordingBot(fail_edit=True)
    prompt = _message("Кого именно замутить на 1 час?", 877,
                      user=_bot_user())
    reply = _message("как сам?", 878,
                     user=_user(BUYER), reply_to=prompt)

    await _dispatcher().feed_update(bot, Update(update_id=1, message=reply))

    sent = [item["text"] for item in bot.sent]
    assert any("Ответ: как сам?" in text for text in sent)
    still = panel_handler._sessions.get(CHAT, BUYER)
    assert still is not None and still.token == session.token
    assert still.stage == "awaiting_description"
    # The no-progress clarification must not be treated as a panel delivery.
    assert not bot.edited


@pytest.mark.asyncio
async def test_real_dispatcher_valid_target_still_edits_panel():
    """A genuine target answer still edits the same panel and keeps the draft."""
    stack = make_stack(effects=_effects(), values=_values())
    panel_handler.setup_shop_panel(stack.service)
    clarification = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_ref": "", "needs_clarification": True,
        "question": "Кого именно замутить на 1 час?",
    })
    intake = make_intake(stack, payload=[clarification,
                                         _payload("mute", 3600)])
    created = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="замуть на час")
    assert created.session_id
    session = panel_handler._sessions.create(
        chat_id=CHAT, user_id=BUYER,
        product_key=panel_handler.ProductKey.MODERATION,
        duration_seconds=3600, stage="awaiting_description",
        panel_message_id=877)
    session.session_message_id = 877
    session.intake_session_id = created.session_id

    llm = DirectEchoLLM()
    direct_handler.setup_direct_chat(
        _make_service(llm), BOT_ID, BOT_USERNAME)
    bot = RecordingBot()
    prompt = _message("Кого именно замутить на 1 час?", 877,
                      user=_bot_user())
    target = _message("сообщение цели", 301,
                      user=_user(SELLER, "LightNight34"))
    reply = _message("LightNight34", 879,
                     user=_user(BUYER), reply_to=target)

    await _dispatcher().feed_update(bot, Update(update_id=3, message=reply))

    # The valid target was resolved: the legacy public card is retired and the
    # preview is delivered as a personal ephemeral window; Direct did not
    # produce a second conversational answer.
    assert (CHAT, 877) in bot.deleted, "legacy public card was not retired"
    ephemeral = [item for item in bot.sent
                 if item.get("ephemeral_message_parameters") is not None]
    assert len(ephemeral) == 1, "valid target did not render a personal panel"
    assert ephemeral[0]["ephemeral_message_parameters"].receiver_user_id \
        == BUYER
    assert "Замутить" in ephemeral[0]["text"]
    assert "10 ★" in ephemeral[0]["text"]
    assert all(item.get("ephemeral_message_parameters") is not None
               for item in bot.sent), "personal panel leaked publicly"
    assert not bot.edited
    still = panel_handler._sessions.get(CHAT, BUYER)
    assert still is not None and still.token == session.token
    assert still.stage == "intake_preview"


@pytest.mark.asyncio
async def test_real_dispatcher_reply_to_old_bot_uses_new_message_text():
    """B8: new text @NoSuchUser must be the request, not the quoted answer."""
    llm = DirectEchoLLM(prefix="Не нашёл участника ")
    direct_handler.setup_direct_chat(
        _make_service(llm), BOT_ID, BOT_USERNAME)
    bot = RecordingBot()
    old_answer = _message("как сам? Живой, хули мне сделается", 875,
                          user=_bot_user())
    new_text = _message("@NoSuchUser_zzz", 881,
                        user=_user(BUYER), reply_to=old_answer)

    await _dispatcher().feed_update(bot, Update(update_id=2, message=new_text))

    sent = [item["text"] for item in bot.sent]
    assert sent, "Direct did not answer the reply-to-bot turn"
    answer = sent[-1]
    assert "@NoSuchUser_zzz" in answer
    assert "как сам?" not in answer
    assert "Живой" not in answer
    # The real L1/Writer input carried the new message, not the quote.
    blob = "\n".join(str(item.get("content", "")) for item in llm.messages)
    assert "@NoSuchUser_zzz" in blob
