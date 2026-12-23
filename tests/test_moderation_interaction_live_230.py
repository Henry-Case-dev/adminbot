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
import os
import re

import pytest
from aiogram import Dispatcher
from aiogram.types import Chat, Message, Update, User

from config.settings import Settings
from handlers import direct_chat as direct_handler
from handlers import shop_panel as panel_handler
from handlers import shop_votes as votes_handler
from services import chat_params
from services import chat_prompts as cp
from services import hot_config as hot
from services import prompt_composer as pc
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


class _CaptureLLM:
    """Captures the real Writer system/user payload; returns fixed text."""

    def __init__(self):
        self.captured = []

    async def generate(self, messages, **kwargs):
        self.captured.append({
            "step": kwargs.get("step"),
            "messages": [dict(item) for item in messages],
        })
        return "ответ"

    def _pg(self):
        return None


class _StubMemory:
    async def get_window_messages(self, chat_id):
        return []


def _writer_stub(llm):
    D = DirectChatService

    class Stub:
        _render_current_question = D._render_current_question
        _l1_reply_block = staticmethod(D._l1_reply_block)
        _l1_speech_hints = D._l1_speech_hints
        _build_speech_understanding = D._build_speech_understanding
        _attach_l1_plan_meta = D._attach_l1_plan_meta
        _compose_speech_system = D._compose_speech_system

        async def _history_partial(self, chat_id, window):
            return False

        def __init__(self, llm):
            self.llm = llm
            self.memory = _StubMemory()
            self.db = None
            self.bot_id = 999
            self.aliases = None

    return Stub(llm)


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


@pytest.fixture(autouse=True)
def _pg_off():
    """Offline code-canon/prompt-composer state for the Writer seam."""
    hot.set_config_cache(None)
    chat_params.set_chat_params_cache(None)
    pc.reset_state()
    prev = os.environ.pop("UNIFIED_COMPOSER_ENABLED", None)
    yield
    hot.set_config_cache(None)
    chat_params.set_chat_params_cache(None)
    pc.reset_state()
    if prev is not None:
        os.environ["UNIFIED_COMPOSER_ENABLED"] = prev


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
async def test_no_progress_restores_durable_params_for_next_preview():
    """msg889→894: the failed reparse must not corrupt the durable draft.

    The no-op reply returns to Direct, but the reparsed duration (7200) was
    already written.  The durable intake row must be restored to 3600, and a
    later target-only reply must preview the original 1-hour term, not
    "На 2 ч тарифа нет".
    """
    stack = make_stack(effects=_effects(), values=_values())
    panel_handler.setup_shop_panel(stack.service)
    intake = make_intake(stack, payload=[
        _clarification(),
        _clarification(duration_seconds=7200),
        _payload("mute", None),
    ])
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
    dp = _dispatcher()
    await dp.feed_update(bot, Update(update_id=20, message=reply))

    # Durable intake store, not the in-memory panel session.
    stored = stack.intake_store.session(created.session_id)
    assert stored is not None
    assert int(stored.intent["params"]["duration_seconds"]) == 3600
    # The shared in-memory panel object keeps its pre-turn fields too.
    still = panel_handler._sessions.get(CHAT, BUYER)
    assert still is not None and still.token == session.token
    assert still.stage == "awaiting_description"
    assert still.description == ""
    assert still.reply_target is None

    # The next target-only reply must preview the original term.
    bot2 = RecordingBot()
    target = _message("сообщение цели", 301,
                      user=_user(SELLER, "LightNight34"))
    target_reply = _message("LightNight34", 894, user=_user(BUYER),
                            reply_to=target)
    await dp.feed_update(bot2, Update(update_id=21, message=target_reply))

    ephemeral = [item for item in bot2.sent
                 if item.get("ephemeral_message_parameters") is not None]
    assert ephemeral, "target-only reply did not render a personal panel"
    text = " ".join(str(item.get("text") or "") for item in ephemeral)
    assert "1 ч" in text
    assert "2 ч" not in text
    assert "тарифа нет" not in text
    assert all(item.get("ephemeral_message_parameters") is not None
               for item in bot2.sent), "personal panel leaked publicly"
    stored2 = stack.intake_store.session(created.session_id)
    assert stored2 is not None
    assert int(stored2.intent["params"]["duration_seconds"]) == 3600


@pytest.mark.asyncio
async def test_restore_does_not_clobber_concurrent_update():
    """CAS: a writer that advanced past the parse revision owns the row."""
    stack = make_stack(effects=_effects(), values=_values())
    panel_handler.setup_shop_panel(stack.service)
    intake = make_intake(stack, payload=[_clarification()])
    created = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="замуть на час")
    snapshot = intake.session_snapshot(
        user_id=BUYER, chat_id=CHAT, session_id=created.session_id)
    assert snapshot is not None
    r = int(snapshot.revision)
    store = stack.intake_store
    intent = dict(snapshot.intent)
    params = dict(intent.get("params") or {})
    params["duration_seconds"] = 7200
    intent["params"] = params
    assert await store.run_async(
        "update_session", created.session_id, intent=intent,
        question=snapshot.question, revision=r + 1, expected_revision=r)
    # A concurrent writer advanced the same row past our parse revision.
    intent2 = dict(intent)
    params2 = dict(params)
    params2["duration_seconds"] = 21600
    intent2["params"] = params2
    assert await store.run_async(
        "update_session", created.session_id, intent=intent2,
        revision=r + 2, expected_revision=r + 1)

    restored = await intake.restore_session_snapshot(
        snapshot, written_revision=r + 1)
    assert restored is False
    current = store.session(created.session_id)
    assert current is not None
    assert int(current.intent["params"]["duration_seconds"]) == 21600
    assert int(current.revision) == r + 2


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

    ephemeral = [item for item in bot.sent
                 if item.get("ephemeral_message_parameters") is not None]
    assert len(ephemeral) == 1, "valid target did not render a personal panel"
    assert ephemeral[0]["ephemeral_message_parameters"].receiver_user_id \
        == BUYER
    assert all(item.get("ephemeral_message_parameters") is not None
               for item in bot.sent), "personal panel leaked publicly"
    still = panel_handler._sessions.get(CHAT, BUYER)
    assert still is not None and still.token == session.token
    assert still.stage == "intake_preview"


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


@pytest.mark.asyncio
@pytest.mark.parametrize("modes_on", [True, False])
async def test_writer_final_system_has_service_boundary(monkeypatch, modes_on):
    """msg893: the final Writer system carries the service/panel boundary.

    Exercises the real ``_l2_write_answer`` seam and the real prompt registry.
    A persisted pre-boundary base (release policy active) and the legacy-mode
    canon both reproduce the production bleed: without the fix the final system
    has no boundary, so an ordinary answer can resume the open checkout.
    """
    old_base = cp.PREV_DIRECT_VERBALIZER_REV191
    marker = "СЛУЖЕБНЫЕ СООБЩЕНИЯ И ОТКРЫТОЕ ОФОРМЛЕНИЕ"
    assert marker not in old_base

    def fake_get(key, default=None):
        if key == "prompts.direct_chat_verbalizer_system_prompt":
            return old_base
        return default

    monkeypatch.setattr(hot, "get", fake_get)
    monkeypatch.setattr(pr, "release_policy_active", lambda: True)
    monkeypatch.setattr(Settings, "SMART_VERBALIZER_MODES_ENABLED", modes_on)

    llm = _CaptureLLM()
    await DirectChatService._l2_write_answer(
        _writer_stub(llm), CHAT, "как сам?", temperature=0.7,
        character_block="<Persona>\nИмя: Бот.\n</Persona>",
        style_directives="<Style_Requests>\nПиши коротко.\n</Style_Requests>")
    system = llm.captured[-1]["messages"][0]["content"]
    assert marker in system, "Writer system lost the service/panel boundary"
    assert "не упоминай" in system
    assert system.count(marker) == 1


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
