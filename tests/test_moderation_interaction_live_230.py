"""Live 2.58.329 rev230: real prompt registry + pending/clarification chain.

The live failures on deployed ``ec2dcffd`` were:

* msg889: a repeated panel clarification whose re-parsed parameters drifted
  (duration changed) but whose rendered question stayed identical was treated
  as delivered ("message is not modified") and swallowed the turn.
* msg891: a reply to an old bot message repeated the quoted text instead of
  using the new message as the request.
* msg893: a plain answer mentioned the open moderation action (panel bleed).
* msg894: a valid target reply did not edit the panel (same no-op class).

These tests use the real aiogram routers, the real pending/panel chain and the
real prompt registry.  Only the external model response is faked.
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
from services import chat_prompts as cp
from services import direct_chat_service as dcs
from services import hot_config as hot
from services import prompt_registry as pr
from services import prompt_style_blocks
from services.direct_chat_service import DirectChatService, DirectChatThrottle
from services.summary_aliases import AliasResolver
from tests.test_direct_chat import FakeDB, FakeMemory
from tests.test_moderation_interaction_live_01 import _payload, _values
from tests.test_shop_natural_purchase import _effects
from tests.test_shop_panel import BUYER, CHAT, FakeBot, make_intake, make_stack

BOT_ID = 42
BOT_USERNAME = "permsoc_bot"
SELLER = 9001
QUESTION = "Кого именно замутить на 1 час?"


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


def _clarification(**overrides) -> str:
    payload = {
        "capability": "mute", "duration_seconds": 3600,
        "target_ref": "", "needs_clarification": True,
        "question": QUESTION,
    }
    payload.update(overrides)
    return json.dumps(payload)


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
    """Real transport seam: records sends/edits, never calls the network."""

    def __init__(self, *, fail_edit: bool = False):
        super().__init__()
        self.id = BOT_ID
        self.fail_edit = fail_edit
        self.reactions = []

    async def me(self):
        return User(id=BOT_ID, is_bot=True, first_name="Бот",
                    username=BOT_USERNAME)

    async def send_message(self, chat_id=None, text=None, **kwargs):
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
    dp.include_router(direct_handler.direct_chat_router)
    dp.include_router(panel_handler.shop_panel_router)
    return dp


async def _open_panel(intake, created) -> object:
    session = panel_handler._sessions.create(
        chat_id=CHAT, user_id=BUYER,
        product_key=panel_handler.ProductKey.MODERATION,
        duration_seconds=3600, stage="awaiting_description",
        panel_message_id=877)
    session.session_message_id = 877
    session.intake_session_id = created.session_id
    return session


@pytest.mark.asyncio
async def test_param_drift_with_same_panel_falls_to_direct():
    """msg889/894: a re-parse may change a parameter, the card may not.

    The parser returns the same question but a different duration.  The
    rendered clarification is byte-identical, so the panel edit is a
    "message is not modified" no-op and the turn must reach Direct, not be
    swallowed as delivered.
    """
    stack = make_stack(effects=_effects(), values=_values())
    panel_handler.setup_shop_panel(stack.service)
    intake = make_intake(stack, payload=[_clarification(),
                                         _clarification(duration_seconds=7200)])
    created = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="замуть на час")
    assert created.session_id
    session = await _open_panel(intake, created)

    llm = DirectEchoLLM()
    direct_handler.setup_direct_chat(
        _make_service(llm), BOT_ID, BOT_USERNAME)
    bot = RecordingBot(fail_edit=True)
    prompt = _message(QUESTION, 877, user=_bot_user())
    reply = _message("как сам?", 889, user=_user(BUYER), reply_to=prompt)

    await _dispatcher().feed_update(bot, Update(update_id=10, message=reply))

    sent = [item["text"] for item in bot.sent]
    assert any("Ответ: как сам?" in text for text in sent), (
        "same-question clarification with param drift swallowed the turn")
    still = panel_handler._sessions.get(CHAT, BUYER)
    assert still is not None and still.token == session.token
    assert still.stage == "awaiting_description"
    assert not bot.edited


@pytest.mark.asyncio
async def test_valid_target_still_edits_real_panel():
    """msg894 class: a genuine target renders the preview, not a Direct answer."""
    stack = make_stack(effects=_effects(), values=_values())
    panel_handler.setup_shop_panel(stack.service)
    intake = make_intake(stack, payload=[_clarification(),
                                         _payload("mute", 3600)])
    created = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="замуть на час")
    session = await _open_panel(intake, created)

    llm = DirectEchoLLM()
    direct_handler.setup_direct_chat(
        _make_service(llm), BOT_ID, BOT_USERNAME)
    bot = RecordingBot()
    target = _message("сообщение цели", 301,
                      user=_user(SELLER, "LightNight34"))
    reply = _message("LightNight34", 894, user=_user(BUYER), reply_to=target)

    await _dispatcher().feed_update(bot, Update(update_id=11, message=reply))

    assert bot.edited, "valid target did not update the panel"
    still = panel_handler._sessions.get(CHAT, BUYER)
    assert still is not None and still.token == session.token
    assert still.stage == "intake_preview"
    assert not bot.sent, "valid clarification must not also send a Direct reply"


def test_new_text_is_the_request_not_the_quote():
    """msg891: the replied-to bot text is context; the new text is the request."""
    old_answer = _message("как сам? Живой, хули мне сделается", 882,
                          user=_bot_user())
    new_text = _message("@NoSuchUser_zzz", 890,
                        user=_user(BUYER), reply_to=old_answer)
    text, markers = DirectChatService._current_question_source(
        new_text, bot_username=BOT_USERNAME)
    assert text == "@NoSuchUser_zzz"
    assert "Живой" not in text
    assert markers == ()


def test_effective_writer_prompt_keeps_service_boundary(monkeypatch):
    """msg893: the panel/service boundary must survive any resolved base.

    The real hot-layer resolver can return an older persisted canon or the
    legacy-mode canon; both predate the boundary.  The production resolver
    must add the functional rule without touching the owner bytes.
    """
    old_base = cp.PREV_DIRECT_VERBALIZER_REV191
    assert cp._SERVICE_CONTEXT_BOUNDARY_MARKER not in old_base

    def fake_get(key, default=None):
        if key == "prompts.direct_chat_verbalizer_system_prompt":
            return old_base
        return default

    monkeypatch.setattr(hot, "get", fake_get)
    # Release policy active makes the persisted text effective, which is the
    # production shape that dropped the boundary.
    monkeypatch.setattr(pr, "release_policy_active", lambda: True)

    for modes_on in (True, False):
        resolved = dcs.resolve_verbalizer_template(modes_on)
        assert cp._SERVICE_CONTEXT_BOUNDARY_MARKER in resolved
        assert "не упоминай" in resolved
        # The resolver only appends the missing rule; it does not rewrite the
        # base bytes.
        assert resolved.startswith(
            prompt_style_blocks.resolve_prompt(
                "prompts.direct_chat_verbalizer_system_prompt", old_base)
            if modes_on else cp.PREV_CHAT_VERBALIZER_R1023)


def test_service_boundary_is_not_duplicated():
    base = cp.PREV_DIRECT_VERBALIZER_REV191
    once = cp.ensure_service_context_boundary(base)
    twice = cp.ensure_service_context_boundary(once)
    assert once == twice
    assert once.count(cp._SERVICE_CONTEXT_BOUNDARY_MARKER) == 1


def test_referenced_prompt_keys_resolve():
    """The real registry resolves the writer base; the removed vote planner stays gone."""
    assert pr.block("direct.base.l2_writer") is not None
    assert pr.by_pg_key("prompts.direct_chat_verbalizer_system_prompt") is not None
    assert pr.block("shop.vote_policy") is None
    assert "shop.vote_policy" not in pr.FACTORY_REVISION_SEALS
    assert "shop.vote_policy" not in pr.FACTORY_REVISION_LABELS
    assert pr.seal_integrity() == {}
    # The Writer base resolves to real bytes through the production seam.
    base = prompt_style_blocks.resolve_prompt(
        "prompts.direct_chat_verbalizer_system_prompt",
        cp.DIRECT_VERBALIZER_SYSTEM_PROMPT)
    assert base.strip()
    # Every declared speech block has a real factory text.
    for spec in pr.speech_blocks():
        assert pr.factory_default(spec.block_id).strip()

