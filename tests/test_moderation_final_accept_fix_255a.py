"""MODERATION-FINAL-ACCEPT-FIX-255A — regression for S2/S3/S4/S5.

The model transport is scripted (external boundary), everything else is the
real product graph on the virtual populated Telegram stand: aiogram Dispatcher,
DirectChatService/L1 routing, ShopModerationIntake, shop panel callbacks,
pricing, payments, vote lifecycle, moderation effects and SQLite order/ledger.

The L1/intent payloads below are the exact shapes captured by the independent
final acceptance on 60235b4a; they are model transport fixtures, not product
decisions.
"""
from __future__ import annotations

import json

import pytest

from handlers import shop_panel as panel_handler
from services import shop_votes as votes
from tests.support.virtual_semantic import (
    build_semantic_stack,
    session_semantics,
)
from tests.support.virtual_semantic_scenario import (
    _close_and_finalize_vote,
    _publish_vote,
    _user_state,
)
from tests.support.virtual_telegram_sim import (
    DEFAULT_CHAT,
    VirtualParticipant,
)

BUYER = 7001
OTHER = 7002
TARGET = 6003
PRICE = 75

MEDIA_RESTRICT = {
    "can_send_messages": True,
    "can_send_audios": False,
    "can_send_documents": False,
    "can_send_photos": False,
    "can_send_videos": False,
    "can_send_video_notes": False,
    "can_send_voice_notes": False,
    "can_send_polls": True,
    "can_add_web_page_previews": True,
    "can_send_other_messages": False,
}
MEDIA_ALLOWED = {name: True for name in MEDIA_RESTRICT}


def _l1(**extra):
    payload = {
        "action": "reply", "reaction": None, "delivery": "chat",
        "target_message_id": None, "target_user_id": None,
        "response_act": "answer", "extent": "compact", "tone": "neutral",
        "emotional_mirroring": "none", "structure": "answer",
        "delivery_hint": "plain", "tool_policy": "none",
        "capabilities_needed": [], "needs_clarification": False,
        "clarification_target": None, "confidence": 0.8,
        "future_intent": None, "external_claims": [], "recheck": False,
        "knowledge_origin": "conversation_only",
        "search_intent": "not_applicable", "preserve_source_facts": False,
        "memory_scope": "auto", "delivery_shape": "single",
        "reply_to_part": "first", "topic_ranking": False,
        "own_claim_relevant": False,
        "request_kind": "managed_service", "service_id": "moderation",
        "service_params": {
            "description": "", "duration_seconds": None, "action": "",
            "target_username": "", "target_label": "", "target_ref": "",
            "relation": "new", "indefinite": False, "schedule": None,
            "match_media": "", "effect_duration_seconds": None,
        },
    }
    payload.update(extra)
    return json.dumps(payload, ensure_ascii=False)


def _intent(**extra):
    payload = {
        "capability": "media_restrict", "duration_seconds": 3600,
        "indefinite": False, "cadence": None, "match_media": "",
        "effect_duration_seconds": None, "schedule": None,
        "target_ref": None, "target_username": None, "target_mention": None,
        "reason": None, "needs_clarification": False,
        "clarify_target": False, "question": None,
    }
    payload.update(extra)
    return json.dumps(payload, ensure_ascii=False)


class ScriptedModel:
    """Only the external model transport is scripted."""

    def __init__(self):
        self.l1_calls: list[dict] = []
        self.background_calls: list[dict] = []

    async def generate(self, messages, temperature=None, chat_id=None,
                       module=None, step=None, correlation_id=None,
                       **kwargs):
        if step != "l1_planner":
            return "Готово."
        text = _current_question(messages)
        self.l1_calls.append({"text": text})
        if "замуть" in text:
            # The ordinary L1 path must own the explicitly named action after
            # the foreign-card handoff declines it.
            return _l1(
                service_params={
                    "description": "замуть участника на час",
                    "duration_seconds": 3600, "action": "mute",
                    "target_username": "", "target_label": "",
                    "target_ref": "", "relation": "new",
                    "indefinite": False, "schedule": None,
                    "match_media": "", "effect_duration_seconds": None,
                })
        if "6003" in text and "фото" in text and "@u6003" not in text:
            # Bare numeric id arrived as a task plan in the live run.
            return _l1(
                request_kind="managed_service", service_id="task",
                service_params={
                    "description": "запретить 6003 присылать фото на час",
                    "duration_seconds": 3600, "action": "mute_media",
                    "target_username": None, "target_label": "6003",
                    "target_ref": None, "relation": "new",
                    "indefinite": False, "schedule": None,
                    "match_media": "photo", "effect_duration_seconds": None,
                })
        if "adminbot" in text:
            # Live run: a moderation request against the bot was labelled
            # personality.
            return _l1(
                request_kind="managed_service", service_id="personality",
                service_params={
                    "description": "запретить @adminbot присылать "
                                   "сообщения на час",
                    "duration_seconds": 3600, "action": "",
                    "target_username": "adminbot", "target_label": "",
                    "target_ref": "", "relation": "new",
                    "indefinite": False, "schedule": None,
                    "match_media": "", "effect_duration_seconds": None,
                })
        if "снова разреши" in text:
            return _l1(
                request_kind="admin_action", service_id=None,
                service_params={
                    "description": "снять запрет на отправку медиа",
                    "duration_seconds": None, "action": "unmute",
                    "target_username": "u6003", "target_label": "Сергей",
                    "target_ref": "#6003", "relation": "new",
                    "indefinite": False, "schedule": None,
                    "match_media": "", "effect_duration_seconds": None,
                })
        if "на три дня" in text:
            return _l1(
                service_params={
                    "description": "запретить медиа Сергею",
                    "duration_seconds": 259200,
                    "action": "delete_new_messages",
                    "target_username": "", "target_label": "Сергей",
                    "target_ref": "", "relation": "continue",
                    "indefinite": False, "schedule": None,
                    "match_media": "", "effect_duration_seconds": None,
                })
        if "двое суток" in text:
            return _l1(
                request_kind="admin_action", service_id=None,
                service_params={
                    "description": "запретить @u6003 присылать фото и видео "
                                   "на двое суток",
                    "duration_seconds": 172800, "action": "mute",
                    "target_username": "u6003", "target_label": "",
                    "target_ref": "", "relation": "new",
                    "indefinite": False, "schedule": None,
                    "match_media": "", "effect_duration_seconds": None,
                })
        if "фото и видео" in text and "на час" not in text:
            return _l1(
                service_params={
                    "description": "запретить @u6003 присылать фото и видео",
                    "duration_seconds": None, "action": "media_restrict",
                    "target_username": "u6003", "target_label": "",
                    "target_ref": "", "relation": "new",
                    "indefinite": False, "schedule": None,
                    "match_media": "", "effect_duration_seconds": None,
                })
        if "фото и видео" in text and "на час" in text:
            return _l1(
                service_params={
                    "description": "запретить @u6003 присылать фото и видео "
                                   "на час",
                    "duration_seconds": 3600, "action": "media_restrict",
                    "target_username": "u6003", "target_label": "",
                    "target_ref": "", "relation": "continue",
                    "indefinite": False, "schedule": None,
                    "match_media": "", "effect_duration_seconds": None,
                })
        if text.strip() == "на час":
            return _l1(
                service_params={
                    "description": "запретить @u6003 присылать фото и видео "
                                   "на час",
                    "duration_seconds": 3600, "action": "media_restrict",
                    "target_username": "u6003", "target_label": "",
                    "target_ref": "", "relation": "continue",
                    "indefinite": False, "schedule": None,
                    "match_media": "", "effect_duration_seconds": None,
                })
        return _l1(request_kind="ordinary", service_id=None,
                   service_params={})

    async def generate_background(self, messages, *, purpose,
                                  deadline=None, max_attempts=None, **kw):
        text = _request_text(messages)
        self.background_calls.append({"purpose": purpose, "text": text})
        if "спасибо" in text:
            return _intent(capability="", duration_seconds=None,
                           needs_clarification=True,
                           question="Что нужно сделать?")
        if "6003" in text and "@u6003" not in text:
            return _intent(target_username="u6003",
                           target_mention="6003",
                           duration_seconds=3600)
        if "adminbot" in text:
            return _intent(capability="mute", target_username="adminbot",
                           duration_seconds=3600)
        if "замуть" in text:
            # Explicit conflicting action on a foreign card: the user named
            # the action, so it must not be rewritten into the card's action.
            return _intent(capability="mute", duration_seconds=3600,
                           target_username=None, needs_clarification=True,
                           clarify_target=True, action_named=True,
                           question="Кому выдать мут на час?")
        if "u9010" in text:
            # Real live shape of a target-bearing reply: the specialized
            # parser keeps its default/action but says the user did not name
            # the action.  The foreign card's action must still own the draft.
            return _intent(capability="mute", duration_seconds=3600,
                           target_username="u9010", target_mention="u9010",
                           clarify_target=False, action_named=False)
        if "u9999" in text:
            return _intent(capability="mute", duration_seconds=3600,
                           target_username="u9999", target_mention="u9999",
                           clarify_target=False, action_named=False)
        if "Тони" in text:
            return _intent(capability="mute", duration_seconds=3600,
                           target_mention="Тони", clarify_target=False,
                           action_named=False)

        if "снова разреши" in text or "снять запрет" in text:
            return _intent(capability="media_allow", duration_seconds=None,
                           needs_clarification=True, clarify_target=True,
                           question="У кого снять запрет на медиа?")
        if "три дня" in text:
            return _intent(duration_seconds=259200, target_username="u6003")
        if "двое суток" in text:
            return _intent(duration_seconds=172800, target_username="u6003")
        if "на два часа" in text:
            # Live S2 shape: on a reply to another buyer's card the
            # specialized read defaulted the action to mute (the card was
            # media_restrict). The card's established action must win.
            return _intent(capability="mute", duration_seconds=7200,
                           target_username=None, action_named=False,
                           needs_clarification=True, clarify_target=True,
                           question="Кому выдать мут на два часа?")
        if "на час" in text:
            if text.strip() == "на час":
                return _intent(duration_seconds=3600, target_username=None,
                               action_named=False,
                               needs_clarification=True, clarify_target=True,
                               question="Кого ограничить на час?")

            if ". " in text:
                # Plain continuation: the live specialized read dropped the
                # term; the structured L1 duration must still reach the same
                # checkout (S4).
                return _intent(duration_seconds=None, target_username="u6003",
                               action_named=False,
                               needs_clarification=True,
                               question="На какой срок запретить медиа: на "
                                        "час или бессрочно?")
            return _intent(duration_seconds=3600, target_username="u6003")
        if "фото и видео" in text:
            return _intent(duration_seconds=None, target_username="u6003",
                           action_named=False, needs_clarification=True,
                           question="На какой срок запретить медиа?")
        return _intent(target_username="u6003")


def _current_question(messages) -> str:
    content = _last_user(messages)
    if "<Current_Question>" in content:
        return content.split("<Current_Question>", 1)[1].split(
            "</Current_Question>", 1)[0].strip()
    return content


def _last_user(messages) -> str:
    for item in reversed(messages or []):
        if isinstance(item, dict) and item.get("role") == "user":
            return str(item.get("content") or "")
    return ""


def _request_text(messages) -> str:
    content = _last_user(messages)
    marker = "Просьба пользователя:"
    return content.split(marker, 1)[-1].strip() if marker in content else content


def _people():
    return (
        VirtualParticipant(7001, "member", first_name="Ирина",
                           username="u7001"),
        VirtualParticipant(7002, "member", first_name="Олег",
                           username="u7002"),
        VirtualParticipant(TARGET, "member", first_name="Сергей",
                           username="u6003"),
    )


def _preview_button(sem, user_id: int, prefix: str):
    panel_session = sem.panel_session(user_id)
    if panel_session is None:
        return None
    message_id = panel_session.session_message_id
    token = str(panel_session.token or "")
    if message_id is None or not token:
        return None
    logical = panel_handler._session_logical(panel_session)
    owner = panel_handler._owner_delivery_for(logical)
    ephemeral_id = (owner.ephemeral_message_id
                    if owner is not None and owner.transport == "ephemeral"
                    else None)
    private_id = (owner.telegram_message_id
                  if owner is not None and owner.transport == "private"
                  else None)
    for item in reversed(sem.stack.session.ephemeral_messages):
        if ephemeral_id is not None and int(
                item.get("ephemeral_message_id") or 0) != int(ephemeral_id):
            continue
        if ephemeral_id is None and int(
                item.get("receiver_user_id") or 0) != int(user_id):
            continue
        rows = getattr(item.get("reply_markup"), "inline_keyboard", None)
        for row in rows or ():
            for button in row:
                data = str(getattr(button, "callback_data", "") or "")
                parts = data.split(":")
                if (data.startswith(prefix + ":") and len(parts) >= 3
                        and parts[2] == token):
                    ident = int(private_id or 0)
                    return ident, data
    for source in (sem.stack.session.messages, sem.stack.session.rich_messages):
        for item in reversed(source):
            if int(item.get("message_id") or 0) != int(message_id):
                continue
            rows = getattr(item.get("reply_markup"), "inline_keyboard", None)
            for row in rows or ():
                for button in row:
                    data = str(getattr(button, "callback_data", "") or "")
                    parts = data.split(":")
                    if (data.startswith(prefix + ":") and len(parts) >= 3
                            and parts[2] == token):
                        return int(message_id), data
    return None


def _snapshot(sem, user_id: int) -> dict:
    panel_session = sem.panel_session(user_id)
    session_id = str(getattr(panel_session, "intake_session_id", "") or "")
    snapshot = (sem.session_snapshot_by_id(user_id, session_id)
                if session_id else None)
    observed = session_semantics(snapshot)
    intent = dict(getattr(snapshot, "intent", None) or {})
    params = intent.get("params")
    observed["capability"] = str(
        intent.get("capability")
        or (params.get("capability") if isinstance(params, dict) else "")
        or (params.get("action") if isinstance(params, dict) else "") or "")
    observed["panel_stage"] = str(
        getattr(panel_session, "stage", "") or "")
    return observed


async def _pay_and_finish(sem, actor: int, order_id: str, voters):
    invoice = list(sem.stack.session.invoices)[-1]
    payment = await sem.stack.service.handle_successful_payment(
        payer_user_id=actor, chat_id=int(sem.chat_id), currency="XTR",
        total_amount=int(invoice.get("amount") or 0),
        invoice_payload=str(invoice.get("payload") or ""),
        charge_id=f"charge:{order_id}", paid_at=sem.stack.now,
        now=sem.stack.now)
    assert payment.enqueued, payment.reason
    vote = await _publish_vote(sem.stack, order_id)
    for voter in voters:
        await sem.stack.cast(vote.vote_id, int(voter), votes.OPTION_YES)
    await _close_and_finalize_vote(sem.stack, vote)
    return vote


def _participant(sem, user_id: int):
    for participant in sem.participants:
        if int(participant.user_id) == int(user_id):
            return participant
    raise AssertionError(f"unknown virtual participant {user_id}")


def _reply_to_card(sem, actor: int, owner_message_id: int, text: str):
    """A real Message replying to the bot's card, from another participant."""
    from aiogram.types import Chat, Message, User
    participant = _participant(sem, actor)
    ephemeral_id = None
    for item in sem.stack.session.ephemeral_messages:
        if int(item.get("ephemeral_message_id") or 0) == int(owner_message_id):
            ephemeral_id = int(owner_message_id)
            break
    reply_kwargs = {
        "message_id": 0 if ephemeral_id else int(owner_message_id),
        "date": sem._clock(),
        "chat": Chat(id=int(sem.chat_id), type="supergroup"),
        "from_user": User(id=int(sem.stack.bot.id), is_bot=True,
                          first_name="Бот"),
    }
    if ephemeral_id:
        reply_kwargs["ephemeral_message_id"] = ephemeral_id
    return Message(
        message_id=sem._message_id(), date=sem._clock(),
        chat=Chat(id=int(sem.chat_id), type="supergroup"),
        from_user=User(id=int(actor), is_bot=False,
                       first_name=participant.first_name or f"U{actor}",
                       username=participant.username),
        text=text,
        reply_to_message=Message(**reply_kwargs))


@pytest.fixture(autouse=True)
def _clean_globals():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    yield
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()


def _bot_me(sem):
    """Production startup caches getMe; the virtual Bot has no GetMe method."""
    from types import SimpleNamespace
    sem.stack.bot._me = SimpleNamespace(
        username="adminbot", first_name="Бот", id=int(sem.stack.bot.id))
    return sem


def test_own_bot_identity_reads_cached_getme():
    from types import SimpleNamespace
    from services.shop_moderation_intent import _bot_identity
    bot = SimpleNamespace(
        id=42, _me=SimpleNamespace(username="adminbot", first_name="Бот"))
    assert _bot_identity(bot) == ("adminbot", 42, "бот")


@pytest.mark.asyncio
async def test_s2_bare_numeric_target_reaches_canonical_participant(tmp_path):
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=_people(), llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(OTHER, "Бот, запрети 6003 присылать фото на час")
        observed = _snapshot(sem, OTHER)
        assert observed["state"] == "preview", observed
        assert observed["target_user_id"] == TARGET
        assert observed["duration_seconds"] == 3600
        assert sem.panel_session(OTHER).product_key.value == "moderation"
        assert not sem.stack.shop_store.list_by_user(OTHER)
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s2_own_bot_target_is_explicitly_refused(tmp_path):
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=_people(), llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(
            OTHER, "Бот, запрети @adminbot присылать сообщения на час")
        transcript = sorted(
            list(sem.stack.session.messages)
            + list(sem.stack.session.ephemeral_messages),
            key=lambda item: int(item.get("seq") or 0))
        replies = " ".join(
            str(item.get("text") or "")
            for item in transcript[-3:])
        assert "самому боту" in replies, replies
        assert "исполнитель" not in replies.lower()
        assert not sem.stack.shop_store.list_by_user(OTHER)
        assert not list(sem.stack.session.invoices)
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s2_reply_to_foreign_card_asks_target_without_inheriting(tmp_path):
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=_people(), llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(
            BUYER, "Бот, запрети @u6003 присылать фото и видео на час")
        owner = _snapshot(sem, BUYER)
        assert owner["state"] == "preview"
        owner_message_id = int(sem.preview_message_id(BUYER) or 0)

        # Another participant replies to the owner's live card with only a
        # term.  The card is context, not permission to use its target.  The
        # scripted specialized read returns the live shape (capability=mute),
        # so the card's media_restrict action must still own the draft.
        await sem.stack.feed(message=_reply_to_card(
            sem, OTHER, owner_message_id, "на два часа"))

        outsider = _snapshot(sem, OTHER)
        assert outsider["state"] == "collecting", outsider
        assert "target" in outsider["missing"]
        assert outsider["target_user_id"] is None
        assert outsider["capability"] == "media_restrict", outsider
        assert outsider["duration_seconds"] == 7200, outsider
        assert not sem.stack.shop_store.list_by_user(OTHER)
        # The owner's preview and target are untouched.
        assert _snapshot(sem, BUYER) == owner
        transcript = sorted(
            list(sem.stack.session.messages)
            + list(sem.stack.session.ephemeral_messages),
            key=lambda item: int(item.get("seq") or 0))
        replies = " ".join(
            str(item.get("text") or "")
            for item in transcript[-3:])
        assert "ник" in replies or "Кого" in replies, replies
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s2_foreign_card_explicit_other_action_uses_ordinary_path(tmp_path):
    """An explicitly named other action must not become the card's action.

    Live shape: ``capability=mute``, ``clarify_target=true`` and the explicit
    ``action_named=true``.  The disposable foreign-card draft is cancelled and
    the ordinary L1 path owns the named action; the owner's card is untouched.
    """
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=_people(), llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(
            BUYER, "Бот, запрети @u6003 присылать фото и видео на час")
        owner = _snapshot(sem, BUYER)
        assert owner["state"] == "preview"
        owner_message_id = int(sem.preview_message_id(BUYER) or 0)

        await sem.stack.feed(message=_reply_to_card(
            sem, OTHER, owner_message_id, "замуть на час"))

        outsider = _snapshot(sem, OTHER)
        # The ordinary L1 path produced a mute draft: the explicit action was
        # honored instead of being rewritten into the card's media_restrict.
        assert outsider["state"] == "collecting", outsider
        assert outsider["capability"] == "mute", outsider
        assert "target" in outsider["missing"], outsider
        assert outsider["duration_seconds"] == 3600, outsider
        assert not sem.stack.shop_store.list_by_user(OTHER)
        # The disposable card-action draft is cancelled, not left durable.
        rows = sem.intake._store._conn.execute(
            "SELECT state, intent_json FROM shop_checkout_sessions "
            "WHERE user_id=?", (OTHER,)).fetchall()
        cancelled = [json.loads(row[1] or "{}") for row in rows
                     if str(row[0]) == "cancelled"]
        assert cancelled, [tuple(row) for row in rows]
        cancelled_actions = []
        for intent in cancelled:
            params = intent.get("params") or {}
            cancelled_actions.append(
                intent.get("capability") or params.get("capability")
                or params.get("action") or "")
        # The disposable draft carried the explicitly named action and was
        # cancelled; the card's media_restrict was never written into it.
        assert "mute" in cancelled_actions, cancelled_actions
        assert "media_restrict" not in cancelled_actions, cancelled_actions
        # The owner's preview, target and action are untouched.
        assert _snapshot(sem, BUYER) == owner
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s2_foreign_card_ambiguous_target_keeps_target_question(tmp_path):
    people = _people() + (
        VirtualParticipant(6101, "member", first_name="Тони",
                           username="u6101"),
        VirtualParticipant(6102, "member", first_name="Тони",
                           username="u6102"),
    )
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=people, llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(
            BUYER, "Бот, запрети @u6003 присылать фото и видео на час")
        owner_message_id = int(sem.preview_message_id(BUYER) or 0)
        await sem.stack.feed(message=_reply_to_card(
            sem, OTHER, owner_message_id, "на час Тони"))
        outsider = _snapshot(sem, OTHER)
        assert outsider["state"] == "collecting", outsider
        assert "target_ambiguous" in outsider["missing"], outsider
        assert outsider["target_user_id"] is None
        assert outsider["capability"] == "media_restrict", outsider
        assert not sem.stack.shop_store.list_by_user(OTHER)
        transcript = sorted(
            list(sem.stack.session.messages)
            + list(sem.stack.session.ephemeral_messages),
            key=lambda item: int(item.get("seq") or 0))
        replies = " ".join(
            str(item.get("text") or "")
            for item in transcript[-3:])
        assert "несколько участников" in replies, replies
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s2_foreign_card_unknown_target_keeps_target_question(tmp_path):
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=_people(), llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(
            BUYER, "Бот, запрети @u6003 присылать фото и видео на час")
        owner_message_id = int(sem.preview_message_id(BUYER) or 0)
        await sem.stack.feed(message=_reply_to_card(
            sem, OTHER, owner_message_id, "на час u9999"))
        outsider = _snapshot(sem, OTHER)
        assert outsider["state"] == "collecting", outsider
        assert "target_source_unavailable" in outsider["missing"], outsider
        assert outsider["target_user_id"] is None
        assert outsider["capability"] == "media_restrict", outsider
        assert not sem.stack.shop_store.list_by_user(OTHER)
        transcript = sorted(
            list(sem.stack.session.messages)
            + list(sem.stack.session.ephemeral_messages),
            key=lambda item: int(item.get("seq") or 0))
        replies = " ".join(
            str(item.get("text") or "")
            for item in transcript[-3:])
        assert "не удалось проверить" in replies.lower(), replies
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s2_foreign_card_not_member_keeps_target_question(tmp_path):
    people = _people() + (
        VirtualParticipant(9010, "left", first_name="Лев", username="u9010"),
    )
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=people, llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(
            BUYER, "Бот, запрети @u6003 присылать фото и видео на час")
        owner_message_id = int(sem.preview_message_id(BUYER) or 0)
        await sem.stack.feed(message=_reply_to_card(
            sem, OTHER, owner_message_id, "на час u9010"))
        outsider = _snapshot(sem, OTHER)
        assert outsider["state"] == "collecting", outsider
        assert "target_not_member" in outsider["missing"], outsider
        assert outsider["target_user_id"] is None
        assert outsider["capability"] == "media_restrict", outsider
        assert not sem.stack.shop_store.list_by_user(OTHER)
        transcript = sorted(
            list(sem.stack.session.messages)
            + list(sem.stack.session.ephemeral_messages),
            key=lambda item: int(item.get("seq") or 0))
        replies = " ".join(
            str(item.get("text") or "")
            for item in transcript[-3:])
        assert "не в чате" in replies or "не в беседе" in replies, replies
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s2_foreign_card_failed_panel_delivery_falls_through(
        tmp_path, monkeypatch):
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=_people(), llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(
            BUYER, "Бот, запрети @u6003 присылать фото и видео на час")
        owner_message_id = int(sem.preview_message_id(BUYER) or 0)
        reply = _reply_to_card(sem, OTHER, owner_message_id, "на час")

        async def _failed_delivery(*_args, **_kwargs):
            return False

        monkeypatch.setattr(panel_handler, "_edit_session_message",
                            _failed_delivery)
        handled = await panel_handler.try_pending_session(
            sem.stack.bot, reply, "на час")
        # A failed panel edit/send must not report the turn as consumed.
        assert handled is False
        # ... and it must not leave a durable draft without its visible card:
        # the next unrelated reply would otherwise answer an invisible
        # question.  Both halves are cancelled in the store.
        assert sem.panel_session(OTHER) is None
        rows = sem.intake._store._conn.execute(
            "SELECT state FROM shop_checkout_sessions WHERE user_id=?",
            (OTHER,)).fetchall()
        states = [str(row[0]) for row in rows]
        assert states and set(states) == {"cancelled"}, states
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s2_foreign_card_ordinary_reply_is_not_hijacked(tmp_path):
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=_people(), llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(
            BUYER, "Бот, запрети @u6003 присылать фото и видео на час")
        owner_message_id = int(sem.preview_message_id(BUYER) or 0)
        from aiogram.types import Chat, Message, User
        reply = Message(
            message_id=sem._message_id(), date=sem._clock(),
            chat=Chat(id=int(sem.chat_id), type="supergroup"),
            from_user=User(id=OTHER, is_bot=False, first_name="Олег",
                           username="u7002"),
            text="спасибо",
            reply_to_message=Message(
                message_id=owner_message_id, date=sem._clock(),
                chat=Chat(id=int(sem.chat_id), type="supergroup"),
                from_user=User(id=int(sem.stack.bot.id), is_bot=True,
                               first_name="Бот")))
        await sem.stack.feed(message=reply)
        assert sem.panel_session(OTHER) is None
        assert not sem.stack.shop_store.list_by_user(OTHER)
        # The owner's card is untouched.
        assert _snapshot(sem, BUYER)["state"] == "preview"
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s4_plain_term_continuation_fills_open_draft(tmp_path):
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=_people(), llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(
            BUYER, "Бот, запрети @u6003 присылать фото и видео")
        first = _snapshot(sem, BUYER)
        print("FIRST", first)
        print("L1", sem.llm.l1_calls)
        print("BG", sem.llm.background_calls)
        assert first["state"] == "collecting"
        assert "duration" in first["missing"]

        # No reply, no @: the same buyer answers the open question.
        await sem.send_text(BUYER, "на час")
        after = _snapshot(sem, BUYER)
        assert after["state"] == "preview", after
        assert after["duration_seconds"] == 3600
        assert after["target_user_id"] == TARGET
        assert not sem.stack.shop_store.list_by_user(BUYER)
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s3_changed_term_new_confirm_completes_with_new_term(tmp_path):
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=_people(), llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(
            BUYER, "Бот, запрети @u6003 присылать фото и видео на час")
        old = _snapshot(sem, BUYER)
        assert old["duration_seconds"] == 3600
        old_button = _preview_button(sem, BUYER, "sp:ic")
        old_message_id = int(sem.preview_message_id(BUYER) or 0)
        assert old_button is not None

        # Deliver the term as a real reply to the live card (the live probe).
        from aiogram.types import Chat, Message, User
        reply = Message(
            message_id=sem._message_id(), date=sem._clock(),
            chat=Chat(id=int(sem.chat_id), type="supergroup"),
            from_user=User(id=BUYER, is_bot=False, first_name="Ирина",
                           username="u7001"),
            text="на три дня",
            reply_to_message=Message(
                message_id=old_message_id, date=sem._clock(),
                chat=Chat(id=int(sem.chat_id), type="supergroup"),
                from_user=User(id=int(sem.stack.bot.id), is_bot=True,
                               first_name="Бот")))
        await sem.stack.feed(message=reply)

        changed = _snapshot(sem, BUYER)
        assert changed["state"] == "preview", changed
        assert changed["duration_seconds"] == 259200
        new_button = _preview_button(sem, BUYER, "sp:ic")
        assert new_button is not None
        new_message_id = int(sem.preview_message_id(BUYER) or 0)
        assert new_message_id != old_message_id

        invoices_before = len(sem.stack.session.invoices)
        await sem.click(BUYER, old_button[1], message_id=old_message_id)
        assert not sem.stack.shop_store.list_by_user(BUYER)
        # The stale confirm of the old 3600 s preview created no order, no
        # invoice and no ledger entry.
        assert len(sem.stack.session.invoices) == invoices_before

        await sem.click(BUYER, new_button[1], message_id=new_message_id)
        orders = sem.stack.shop_store.list_by_user(BUYER)
        assert len(orders) == 1
        assert int(orders[0].quote.duration_seconds) == 259200
        assert len(sem.stack.session.invoices) == invoices_before + 1

        await _pay_and_finish(sem, BUYER, orders[0].order_id,
                              (BUYER, OTHER, 7201))
        state = _user_state(sem.stack, TARGET)
        assert state["status"] == "restricted"
        expected_until = int(sem.stack.clock["now"]) + 259200
        # The effect must actually last the new 3-day term, not the old hour.
        assert abs(int(state["until_date"]) - expected_until) <= 5, state
        for permission, allowed in MEDIA_RESTRICT.items():
            assert bool((state.get("permissions") or {}).get(permission)) \
                is bool(allowed)
        delivered = sem.stack.orders.store.get(orders[0].order_id)
        assert delivered.status.value == "delivered"
        # Only the new order owns money for this checkout.
        entries = list(sem.stack.shop_store.entries_for_order(
            orders[0].order_id))
        assert sum(int(entry.amount_xtr) for entry in entries) == PRICE
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s5_reverse_completes_separate_media_allow_order(tmp_path):
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=_people(), llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        # Setup: a real, applied P2 media restriction (external state).
        await sem.send_text(
            BUYER, "Бот, запрети @u6003 присылать фото и видео на двое суток")
        p2 = _snapshot(sem, BUYER)
        assert p2["state"] == "preview", p2
        p2_button = _preview_button(sem, BUYER, "sp:ic")
        p2_message_id = int(sem.preview_message_id(BUYER) or 0)
        await sem.click(BUYER, p2_button[1], message_id=p2_message_id)
        p2_orders = sem.stack.shop_store.list_by_user(BUYER)
        assert len(p2_orders) == 1
        p2_order = p2_orders[0]
        await _pay_and_finish(sem, BUYER, p2_order.order_id,
                              (BUYER, OTHER, 7201))
        p2_ledger_before = sum(
            int(entry.amount_xtr)
            for entry in sem.stack.shop_store.entries_for_order(
                p2_order.order_id))
        assert p2_ledger_before == PRICE
        assert _user_state(sem.stack, TARGET)["status"] == "restricted"
        p2_status_before = sem.stack.orders.store.get(
            p2_order.order_id).status.value

        await sem.send_text(
            BUYER, "Бот, снова разреши @u6003 присылать медиа")
        reverse = _snapshot(sem, BUYER)
        assert reverse["state"] == "preview", reverse
        assert reverse["target_user_id"] == TARGET
        reverse_session = sem.intake._store.session(reverse["session_id"])
        assert reverse_session.intent["capability"] == "media_allow"
        assert reverse["panel_stage"] == "intake_preview"
        assert len(sem.stack.shop_store.list_by_user(BUYER)) == 1

        # The old applied order and its ledger are untouched.
        assert sem.stack.shop_store.list_by_user(BUYER)[0].order_id \
            == p2_order.order_id
        assert sum(int(entry.amount_xtr)
                   for entry in sem.stack.shop_store.entries_for_order(
                       p2_order.order_id)) == p2_ledger_before
        assert sem.stack.orders.store.get(p2_order.order_id).status.value \
            == p2_status_before

        button = _preview_button(sem, BUYER, "sp:ic")
        message_id = int(sem.preview_message_id(BUYER) or 0)
        await sem.click(BUYER, button[1], message_id=message_id)
        orders = sem.stack.shop_store.list_by_user(BUYER)
        assert len(orders) == 2
        new_order = next(order for order in orders
                         if order.order_id != p2_order.order_id)
        assert new_order.quote.duration_seconds in (None, 0)
        await _pay_and_finish(sem, BUYER, new_order.order_id,
                              (BUYER, OTHER, 7201))
        state = _user_state(sem.stack, TARGET)
        assert state["status"] == "member"
        for permission, allowed in MEDIA_ALLOWED.items():
            assert bool((state.get("permissions") or {}).get(permission)) \
                is bool(allowed)
        assert sem.stack.orders.store.get(new_order.order_id).status.value \
            == "delivered"
        # The original P2 order/ledger remain unchanged after the reverse.
        assert sem.stack.orders.store.get(p2_order.order_id).status.value \
            == p2_status_before
        assert sum(int(entry.amount_xtr)
                   for entry in sem.stack.shop_store.entries_for_order(
                       p2_order.order_id)) == p2_ledger_before
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_s5_reverse_without_named_target_asks_instead_of_echo(
        tmp_path):
    """Negative control: an inherited/echoed target must not skip the question."""
    sem = _bot_me(await build_semantic_stack(
        tmp_path, participants=_people(), llm=ScriptedModel(),
        price=PRICE, seed=255))
    try:
        await sem.send_text(
            BUYER, "Бот, запрети @u6003 присылать фото и видео на двое суток")
        p2 = _snapshot(sem, BUYER)
        assert p2["state"] == "preview", p2
        p2_button = _preview_button(sem, BUYER, "sp:ic")
        p2_message_id = int(sem.preview_message_id(BUYER) or 0)
        await sem.click(BUYER, p2_button[1], message_id=p2_message_id)
        p2_order = sem.stack.shop_store.list_by_user(BUYER)[0]
        await _pay_and_finish(sem, BUYER, p2_order.order_id,
                              (BUYER, OTHER, 7201))
        assert _user_state(sem.stack, TARGET)["status"] == "restricted"
        invoices_before = len(sem.stack.session.invoices)
        orders_before = len(sem.stack.shop_store.list_by_user(BUYER))

        # No participant is named in the current words.  The scripted L1
        # echoes the old target (the live S4 shape); that is not evidence for
        # the current turn and must not suppress the participant question.
        before = sem.bot_messages_count()
        await sem.send_text(BUYER, "Бот, снова разреши присылать медиа")
        reverse = _snapshot(sem, BUYER)
        assert reverse["state"] == "collecting", reverse
        assert "target" in reverse["missing"], reverse
        assert reverse["target_user_id"] is None
        assert len(sem.stack.shop_store.list_by_user(BUYER)) == orders_before
        assert len(sem.stack.session.invoices) == invoices_before
        replies = " ".join(
            str(item.get("text") or "")
            for item in sem.replies_since(before))
        assert "ник" in replies, replies
    finally:
        await sem.close()

