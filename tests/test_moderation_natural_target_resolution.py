"""F1 — natural moderation target resolution (OWN-BOT-TARGET-01).

Live defect (2.58.340, «Тестовая»): «Бот, замуть LightWorker на 2 минуты»
answered «Этот участник сейчас не в чате» although the participant was in the
chat; only a reply or the explicit numeric id resolved him.

Root cause in this contract: the model may put a *display name* into the
``target_username`` slot.  The canonical username resolver then followed the
global Telegram/registry owner of that token (a different account that is not
in this chat) and reported confirmed absence, although the chat's full
identity directory knows a present member by exactly that name.  A compact
prompt sample is not the directory and must not decide absence.

These tests use the real shop services; only the Telegram transport is fake.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services import shop_moderation_intent as mi
from services import shop_votes as votes
from services import participant_directory as pd
from tests.test_shop_moderation_intake import (
    BOT_ID,
    BUYER,
    CHAT,
    FakeBot,
    OTHER,
    TARGET,
    _close,
    _reply,
    _stack,
)

MEMBER_ID = 9051401257
MEMBER_NAME = "LightWorker"
GLOBAL_ID = 700700
UNKNOWN_USERNAME = "ZzzUnknownUser"


class LightWorkerDb:
    """Chat identity directory with a compact sample smaller than the chat.

    ``list_tg_identity_chat_rows`` honors the caller's limit (the compact
    prompt sample).  ``find_tg_chat_identities_by_name`` scans the full chat
    directory, like the real canonical read.
    """

    def __init__(self, rows, *, global_users=None, sample_limit=None,
                 name_lookup_error=None):
        self.rows = [dict(row) for row in rows]
        self.global_users = [dict(row) for row in (global_users or [])]
        self.sample_limit = sample_limit
        self.name_lookup_error = name_lookup_error

    async def get_active_participants(self, chat_id, since_ts, cap):
        return []

    async def list_tg_identity_chat_rows(self, chat_id, limit=None):
        if self.name_lookup_error is not None and limit is None:
            raise self.name_lookup_error
        rows = list(self.rows)
        if limit is not None:
            return rows[:int(limit)]
        return rows

    async def get_users_meta(self, chat_id, user_ids=None, limit=None):
        return []

    async def get_tg_chat_sync_state(self, chat_id):
        return {"completeness": "full", "known_count": len(self.rows),
                "telegram_count": len(self.rows), "last_sync_at": 1,
                "reason": "", "retry_after_at": 0}

    async def find_tg_chat_identities_by_name(self, chat_id, name):
        if self.name_lookup_error is not None:
            raise self.name_lookup_error
        norm = " ".join(str(name or "").split()).casefold()
        out = []
        for row in self.rows:
            full = " ".join((str(row.get("first_name") or "") + " "
                             + str(row.get("last_name") or "")).split())
            if full.casefold() == norm:
                out.append(dict(row))
        return out

    async def find_tg_identities_by_username(self, username):
        norm = str(username or "").lstrip("@").casefold()
        out = []
        for row in list(self.global_users) + list(self.rows):
            if str(row.get("username") or "").casefold() == norm \
                    and norm:
                out.append(dict(row))
        return out

    async def find_tg_identities_by_username_history(self, username):
        return []

    async def get_tg_membership(self, chat_id, user_id):
        for row in list(self.rows) + list(self.global_users):
            if int(row["user_id"]) == int(user_id):
                return {"chat_id": int(chat_id), "user_id": int(user_id),
                        "status": row.get("membership_status", "member"),
                        "is_member": row.get("membership_status", "member")
                        not in ("left", "kicked"),
                        "source": "test", "generation": 0, "updated_at": 0}
        return None

    async def get_tg_identity(self, user_id):
        for row in list(self.rows) + list(self.global_users):
            if int(row["user_id"]) == int(user_id):
                return dict(row)
        return None

    async def upsert_tg_identity(self, *args, **kwargs):
        return None

    async def upsert_tg_membership(self, *args, **kwargs):
        return True


def _member_row():
    return {"user_id": MEMBER_ID, "first_name": MEMBER_NAME, "last_name": "",
            "username": "", "membership_status": "member"}


def _global_lightworker_row():
    # The same token is a real Telegram username of a *different* account
    # which is not a member of this chat.
    return {"user_id": GLOBAL_ID, "first_name": "Other", "last_name": "",
            "username": MEMBER_NAME, "membership_status": "left"}


def _filler_rows(count=160):
    return [{"user_id": 800000 + index, "first_name": f"A{index:03d}",
             "last_name": "Filler", "membership_status": "member"}
            for index in range(count)]


def _payload(capability, **extra):
    body = {"capability": capability, "needs_clarification": False}
    body.update(extra)
    return json.dumps(body)


class _MemberBot(FakeBot):
    """FakeBot that reports a real restricted member for the target id."""

    def __init__(self, *, statuses, usernames, names, member_status):
        super().__init__(statuses=statuses, usernames=usernames, names=names)
        self.member_status = member_status

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == BOT_ID:
            return await super().get_chat_member(chat_id, user_id)
        base = await super().get_chat_member(chat_id, user_id)
        if uid != MEMBER_ID or self.member_status != "restricted":
            return base
        # A real send mute: restricted + present + can_send_messages=False.
        return SimpleNamespace(
            status="restricted", is_member=True,
            until_date=int(_time_now()) + 3600,
            can_send_messages=False, can_send_audios=False,
            can_send_documents=False, can_send_photos=False,
            can_send_videos=False, can_send_video_notes=False,
            can_send_voice_notes=False, can_send_polls=False,
            can_send_other_messages=False, can_add_web_page_previews=False,
            user=base.user)


def _time_now():
    import time as _time
    return _time.time()


def _bot_for_member(*, member_status="member"):
    return _MemberBot(
        statuses={GLOBAL_ID: "left"},
        usernames={GLOBAL_ID: MEMBER_NAME, MEMBER_ID: ""},
        names={GLOBAL_ID: "Other", MEMBER_ID: MEMBER_NAME},
        member_status=member_status)


class TelegramForbiddenError(Exception):
    """Same class name the directory classifies as a permission failure."""


class _NoneMemberBot(_MemberBot):
    """getChatMember returns None for the named member: not a proof of absence."""

    async def get_chat_member(self, chat_id, user_id):
        if int(user_id) == MEMBER_ID:
            return None
        return await super().get_chat_member(chat_id, user_id)


class _ForbiddenMemberBot(_MemberBot):
    """getChatMember is Forbidden: the directory cannot verify membership."""

    async def get_chat_member(self, chat_id, user_id):
        if int(user_id) == MEMBER_ID:
            raise TelegramForbiddenError("Forbidden: bot is not a member")
        return await super().get_chat_member(chat_id, user_id)


class _FreeUsernameMtproto:
    """Telegram says the requested username is currently free (kind=none)."""

    available = True

    def __init__(self):
        self.calls = []

    async def resolve_username(self, token):
        self.calls.append(token)
        return {"kind": "none"}

    async def membership_fact(self, chat_id, user_id):
        return None


def _edit_payload(mention, *, initial_mention="Лёха",
                  initial_ref="reply", duration=3600):
    """One LLM stand-in for the initial description and the target edit."""

    def factory(messages):
        text = str(messages[-1].get("content") or "")
        if "Изменяемое поле: target" in text:
            return _payload("mute", duration_seconds=duration,
                            target_mention=mention)
        return _payload("mute", duration_seconds=duration,
                        target_ref=initial_ref,
                        target_mention=initial_mention)

    return factory


def _edit_target_payload(*, mention=None, username=None, duration=3600,
                         initial_mention="Лёха", initial_ref="reply"):
    """Target edit that names a participant in the slot the model chose.

    The initial description still uses the replied message, so the target
    editor is reached through a real preview and the correction carries no
    reply unless the test supplies one.
    """

    def factory(messages):
        text = str(messages[-1].get("content") or "")
        if "Изменяемое поле: target" in text:
            body = {"capability": "mute", "duration_seconds": duration,
                    "needs_clarification": False}
            if mention is not None:
                body["target_mention"] = mention
            if username is not None:
                body["target_username"] = username
            return json.dumps(body)
        return _payload("mute", duration_seconds=duration,
                        target_ref=initial_ref,
                        target_mention=initial_mention)

    return factory


def _member_row_with_username(username):
    return {"user_id": MEMBER_ID, "first_name": MEMBER_NAME, "last_name": "",
            "username": username, "membership_status": "member"}


@pytest.mark.asyncio
async def test_natural_display_name_resolves_outside_compact_sample(tmp_path):
    # The member exists in the full directory but is cut from the 150-row
    # compact sample; the model reported his name in target_username.
    db = LightWorkerDb(
        _filler_rows() + [_member_row()],
        global_users=[_global_lightworker_row()])
    stack = _stack(
        tmp_path, db=db, bot=_bot_for_member(),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_username=MEMBER_NAME))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker на 2 минуты", reply=None)
        assert outcome.status == "preview", outcome
        assert outcome.preview["intent"]["target_user_id"] == MEMBER_ID
        assert "не в чате" not in outcome.text
        assert "не в чате" not in (outcome.question or "")
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_natural_unmute_display_name_resolves(tmp_path, monkeypatch):
    db = LightWorkerDb(
        [_member_row()], global_users=[_global_lightworker_row()])
    stack = _stack(
        tmp_path, db=db, bot=_bot_for_member(member_status="restricted"),
        llm_payload=_payload("unmute", target_username=MEMBER_NAME))
    try:
        # The shop-origin journal gate (a separate contract already covered by
        # its own tests) is unrelated to identity resolution; render the card
        # from the resolved typed intent, exactly as the existing reverse
        # preview test does.
        async def _no_plan(**_kwargs):
            return None, None, ""
        monkeypatch.setattr(stack.intake, "_plan_vote", _no_plan)

        async def _shop_origin(*_args, **_kwargs):
            return True
        monkeypatch.setattr(mi, "reverse_has_shop_origin", _shop_origin)
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, размуть LightWorker", reply=None)
        assert outcome.status == "preview", outcome
        assert outcome.preview["intent"]["target_user_id"] == MEMBER_ID
        assert "не в чате" not in outcome.text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_stale_directory_membership_uses_live_get_chat_member(tmp_path):
    # A stale local row says "left"; the live getChatMember fact says the
    # member is present.  The stale row must not produce a false absence.
    stale = _member_row()
    stale["membership_status"] = "left"
    db = LightWorkerDb([stale])
    stack = _stack(tmp_path, db=db, bot=_bot_for_member(),
                   llm_payload=_payload("mute", duration_seconds=120,
                                        target_username=MEMBER_NAME))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker на 2 минуты", reply=None)
        # A stale row makes the directory incomplete: the name resolves to
        # the real candidate but asks for confirmation instead of promising
        # absence or silently choosing.
        assert outcome.status == "clarification", outcome
        assert "не в чате" not in (outcome.question or outcome.text)
        options = (outcome.preview or {}).get("target_options") or []
        assert any(str(item.get("id")) == str(MEMBER_ID) for item in options)
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_genuinely_unknown_name_is_unresolved_not_absent(tmp_path):
    # A syntactically valid Telegram username that exists nowhere: the honest
    # answer is an unresolved clarification, not "not in chat".
    db = LightWorkerDb([_member_row()])
    bot = _bot_for_member()
    previous = pd.get_runtime()
    pd.set_runtime(pd.ParticipantDirectory(
        db, bot=bot, mtproto=_FreeUsernameMtproto()))
    stack = _stack(
        tmp_path, db=db, bot=bot,
        llm_payload=_payload("kick", target_username=UNKNOWN_USERNAME))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=f"Бот, кикни @{UNKNOWN_USERNAME}", reply=None)
        assert outcome.status == "clarification", outcome
        text = (outcome.question or outcome.text)
        assert "не в чате" not in text
        assert "не удалось найти по @" in text.lower()
    finally:
        _close(stack)
        pd.set_runtime(previous)


@pytest.mark.asyncio
async def test_confirmed_non_member_keeps_honest_absence(tmp_path):
    # A real Telegram username that belongs to an account outside this chat
    # and matches no chat member: absence is a verified fact.
    ghost = {"user_id": 700701, "first_name": "Ghost", "last_name": "",
             "username": "GhostUser", "membership_status": "left"}
    db = LightWorkerDb([_member_row()], global_users=[ghost])
    bot = FakeBot(statuses={700701: "left"},
                  usernames={700701: "GhostUser"})
    stack = _stack(
        tmp_path, db=db, bot=bot,
        llm_payload=_payload("kick", target_username="GhostUser"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, кикни @GhostUser", reply=None)
        assert outcome.status == "clarification", outcome
        text = (outcome.question or outcome.text)
        assert "не в чате" in text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_reply_target_still_resolves_after_fix(tmp_path):
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_bot_for_member(),
        llm_payload=_payload("mute", duration_seconds=120, target_ref="reply",
                             target_mention=MEMBER_NAME))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть его на 2 минуты",
            reply=_reply(user_id=MEMBER_ID, username="", name=MEMBER_NAME))
        assert outcome.status == "preview", outcome
        assert outcome.preview["intent"]["target_user_id"] == MEMBER_ID
    finally:
        _close(stack)


# ── blocking 1: identity check unavailable is not confirmed absence ────────
@pytest.mark.asyncio
async def test_unread_directory_is_unavailable_not_absent(tmp_path):
    # The formal username owner is a verified non-member, but the chat-scoped
    # name lookup cannot complete.  The bot must not claim absence.
    db = LightWorkerDb(
        _filler_rows() + [_member_row()],
        global_users=[_global_lightworker_row()],
        name_lookup_error=RuntimeError("catalog unread"))
    stack = _stack(
        tmp_path, db=db, bot=_bot_for_member(),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_username=MEMBER_NAME))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker на 2 минуты", reply=None)
        assert outcome.status == "clarification", outcome
        text = (outcome.question or outcome.text)
        assert "не в чате" not in text
        assert "попробуй позже" in text.lower()
        assert any(code in ("target_source_unavailable", "target_unavailable")
                   for code in (outcome.missing or ()))
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_unproven_membership_is_unavailable_not_absent(tmp_path):
    # getChatMember returns None (not an absence proof) and the stored row is
    # not live-verified: the result must be an honest "unavailable".
    bot = _NoneMemberBot(
        statuses={GLOBAL_ID: "left"},
        usernames={GLOBAL_ID: MEMBER_NAME, MEMBER_ID: ""},
        names={GLOBAL_ID: "Other", MEMBER_ID: MEMBER_NAME},
        member_status="member")
    db = LightWorkerDb(
        _filler_rows() + [_member_row()],
        global_users=[_global_lightworker_row()])
    stack = _stack(
        tmp_path, db=db, bot=bot,
        llm_payload=_payload("mute", duration_seconds=120,
                             target_username=MEMBER_NAME))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker на 2 минуты", reply=None)
        assert outcome.status == "clarification", outcome
        text = (outcome.question or outcome.text)
        assert "не в чате" not in text
        assert "попробуй позже" in text.lower()
        assert any(code in ("target_source_unavailable", "target_unavailable")
                   for code in (outcome.missing or ()))
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_forbidden_membership_check_is_unavailable_not_absent(tmp_path):
    # Forbidden from getChatMember is NO_RIGHTS, never "not in chat".
    bot = _ForbiddenMemberBot(
        statuses={GLOBAL_ID: "left"},
        usernames={GLOBAL_ID: MEMBER_NAME, MEMBER_ID: ""},
        names={GLOBAL_ID: "Other", MEMBER_ID: MEMBER_NAME},
        member_status="member")
    db = LightWorkerDb(
        _filler_rows() + [_member_row()],
        global_users=[_global_lightworker_row()])
    stack = _stack(
        tmp_path, db=db, bot=bot,
        llm_payload=_payload("mute", duration_seconds=120,
                             target_username=MEMBER_NAME))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker на 2 минуты", reply=None)
        assert outcome.status == "clarification", outcome
        text = (outcome.question or outcome.text)
        assert "не в чате" not in text
        assert "попробуй позже" in text.lower()
        assert "target_unavailable" in (outcome.missing or ())
    finally:
        _close(stack)


# ── blocking 2: the target edit resolves the explicit new name ─────────────
@pytest.mark.asyncio
async def test_edit_target_present_name_beats_reply_target(tmp_path):
    # Preview on 5005 (the saved reply target); the correction names a present
    # participant who is outside the compact sample.  The named member must
    # win, not be silently replaced by 5005.
    db = LightWorkerDb(
        _filler_rows() + [_member_row()],
        global_users=[_global_lightworker_row()])
    stack = _stack(
        tmp_path, db=db, bot=_bot_for_member(),
        llm_payload=_edit_payload(MEMBER_NAME))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        assert preview.preview["intent"]["target_user_id"] == TARGET
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="нет, LightWorker", reply=_reply())
        # The explicit name and the real replied author are different people:
        # new canonical conflict rule asks instead of silently choosing.
        assert edited.status == "clarification", edited
        assert "target_ambiguous" in (edited.missing or ())
        options = (edited.preview or {}).get("target_options") or []
        assert any(str(item.get("id")) == str(MEMBER_ID) for item in options)
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_unknown_name_asks_not_substitutes_reply(tmp_path):
    # Owner input 09.12: a reply to a participant is an alternative source of
    # identity, but it must never override an explicitly named *different*
    # target.  The old fallback silently previewed the reply author, which
    # would moderate the wrong person.
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_bot_for_member(),
        llm_payload=_edit_payload(UNKNOWN_USERNAME))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text=f"нет, {UNKNOWN_USERNAME}", reply=_reply())
        assert edited.status == "clarification", edited
        text = (edited.question or edited.text)
        assert "не нашёл" in text.lower()
        assert "не в чате" not in text
        # No card for the old reply target was produced by this turn.
        session = stack.vote_store.session(preview.session_id)
        assert session.state != "preview"
        # The action/term the user keeps in this session are not lost.
        stored = dict(session.intent or {})
        assert stored.get("capability") == "mute"
        assert stored.get("duration_seconds") == 3600
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_ambiguous_name_asks_not_substitutes(tmp_path):
    rows = [
        {"user_id": 5101, "first_name": "Тёзка", "last_name": "",
         "membership_status": "member"},
        {"user_id": 5102, "first_name": "Тёзка", "last_name": "",
         "membership_status": "member"},
    ]
    stack = _stack(
        tmp_path, db=LightWorkerDb(rows), bot=_bot_for_member(),
        llm_payload=_edit_payload("Тёзка"))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="нет, Тёзка", reply=_reply())
        assert edited.status == "clarification", edited
        assert "несколько участников" in (edited.question or "").lower()
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_unread_directory_is_not_silent_reply(tmp_path):
    db = LightWorkerDb(
        _filler_rows() + [_member_row()],
        global_users=[_global_lightworker_row()],
        name_lookup_error=RuntimeError("catalog unread"))
    stack = _stack(
        tmp_path, db=db, bot=_bot_for_member(),
        llm_payload=_edit_payload(MEMBER_NAME))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="нет, LightWorker", reply=_reply())
        assert edited.status == "clarification", edited
        text = (edited.question or edited.text)
        assert "не в чате" not in text
        assert "попробуй позже" in text.lower()
    finally:
        _close(stack)


# ── moderation target resolution: canonical user id, honest states ─────────
def _member_named(*, user_id=MEMBER_ID, first=MEMBER_NAME, last="",
                  username="", status="member", is_bot=False):
    return {"user_id": user_id, "first_name": first, "last_name": last,
            "username": username, "membership_status": status,
            "is_bot": is_bot}


def _identical_name_rows():
    return [
        {"user_id": 5101, "first_name": "Тёзка", "last_name": "",
         "membership_status": "member"},
        {"user_id": 5102, "first_name": "Тёзка", "last_name": "",
         "membership_status": "member"},
    ]


def _directory_bot(*, member_status="member", usernames=None, names=None):
    return _MemberBot(
        statuses={GLOBAL_ID: "left"},
        usernames={GLOBAL_ID: MEMBER_NAME, MEMBER_ID: "",
                   **(usernames or {})},
        names={GLOBAL_ID: "Other", MEMBER_ID: MEMBER_NAME, **(names or {})},
        member_status=member_status)


@pytest.mark.asyncio
@pytest.mark.parametrize("slot", ["target_username", "target_mention"])
async def test_numeric_telegram_id_resolves_in_initial_request(tmp_path, slot):
    # Owner input 09.12: the canonical Telegram user_id is a valid identity
    # source, not only a reply.  The model may keep the number in either
    # explicit identity slot; the server verifies it against live membership.
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path / slot, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120, **{
            slot: str(MEMBER_ID)}))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=f"Бот, замуть {MEMBER_ID} на 2 минуты", reply=None)
        assert outcome.status == "preview", outcome
        assert outcome.preview["intent"]["target_user_id"] == MEMBER_ID
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_numeric_id_answers_target_clarification(tmp_path):
    # The clarification scale ends with the Telegram id; a natural "ID ..."
    # answer is read by the model and verified by the same canonical resolver.
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_mention="несуществующий"))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть несуществующего на 2 минуты", reply=None)
        assert first.status == "clarification", first
        assert first.preview == {}
        # Next turn: the user sends the numeric id (no reply to a participant).
        stack.llm.payload = _payload(
            "mute", duration_seconds=120, target_mention=str(MEMBER_ID))
        second = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=f"ID {MEMBER_ID}", reply=None,
            session_id=first.session_id)
        assert second.status == "preview", second
        assert second.session_id == first.session_id
        assert second.preview["intent"]["target_user_id"] == MEMBER_ID
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_ambiguous_initial_name_asks_and_creates_no_order(tmp_path):
    db = LightWorkerDb(_identical_name_rows())
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_mention="Тёзка"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть Тёзку на 2 минуты", reply=None)
        assert outcome.status == "clarification", outcome
        assert "несколько участников" in (outcome.question or "").lower()
        assert outcome.preview == {}
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_self_target_is_refused(tmp_path):
    db = LightWorkerDb([_member_named(user_id=BUYER, first="Покупатель")])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_mention="Покупатель", target_self=True))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть меня на 2 минуты", reply=None)
        assert outcome.status == "clarification", outcome
        assert "самому себе" in (outcome.question or "").lower()
        assert outcome.preview == {}
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_mass_request_is_clarified_not_executed(tmp_path):
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("ban", duration_seconds=86400,
                             target_mention="всех"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, забанить всех на день", reply=None)
        # A mass request is not silently turned into one random participant.
        assert outcome.status == "clarification", outcome
        assert outcome.preview == {}
        assert stack.orders.store.list_by_user(BUYER) == []
        text = (outcome.question or outcome.text).lower()
        assert "ник" in text or "@username" in text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_bot_or_channel_target_is_honest_not_not_found(tmp_path):
    # A token that resolves to a bot/channel is an impossible target, not an
    # unknown name: the reason must say so instead of asking the same name.
    bot_row = _member_named(user_id=700702, first="HelperBot",
                            username="helperbot", is_bot=True)
    db = LightWorkerDb([_member_row(), bot_row])
    stack = _stack(
        tmp_path, db=db,
        bot=_directory_bot(usernames={700702: "helperbot"}),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_username="helperbot"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть @helperbot на 2 минуты", reply=None)
        assert outcome.status == "clarification", outcome
        text = (outcome.question or outcome.text).lower()
        assert "бот" in text or "канал" in text
        assert "невозможно" in text
        assert "не нашёл" not in text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_explicit_name_beats_reply_author(tmp_path):
    petya = _member_named(user_id=5006, first="Петя")
    db = LightWorkerDb([_member_row(), petya])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_mention="Петя"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть Петю на 2 минуты",
            reply=_reply(user_id=MEMBER_ID, username="", name=MEMBER_NAME))
        assert outcome.status == "clarification", outcome
        assert "target_ambiguous" in (outcome.missing or ())
        assert {item["id"] for item in outcome.preview["target_options"]} \
            == {str(MEMBER_ID), "5006"}
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_reply_alone_resolves_its_author(tmp_path):
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120, target_ref="reply"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть его на 2 минуты",
            reply=_reply(user_id=MEMBER_ID, username="", name=MEMBER_NAME))
        assert outcome.status == "preview", outcome
        assert outcome.preview["intent"]["target_user_id"] == MEMBER_ID
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_reply_to_bot_question_is_not_a_target(tmp_path):
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120))
    bot_reply = mi.ReplyTarget(user_id=BOT_ID, username="adminbot",
                               name="Adminbot", message_id=77, is_bot=True)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть его на 2 минуты", reply=bot_reply)
        assert outcome.status == "clarification", outcome
        assert outcome.preview == {}
        assert "самому боту" not in (outcome.question or "").lower()
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_other_participant_reply_does_not_steal_checkout(tmp_path):
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=None,
                             target_mention=MEMBER_NAME))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker", reply=None)
        assert first.status == "clarification", first
        await stack.intake.set_prompt_message(first.session_id, 900)
        stolen = await stack.intake.continue_reply(
            chat_id=CHAT, prompt_message_id=900, user_id=OTHER,
            text="на час", reply=None)
        assert stolen is not None
        assert stolen.status == "not_owner", stolen
        # The buyer's session still holds the original target and term.
        session = stack.vote_store.session(first.session_id)
        assert session.intent["params"]["target_user_id"] == MEMBER_ID
        assert int(session.user_id) == BUYER
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_buyer_continuation_without_reply_keeps_target(tmp_path):
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=None,
                             target_mention=MEMBER_NAME))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker", reply=None)
        assert first.status == "clarification", first
        assert "duration" in tuple(first.missing or ())
        # A natural continuation without a Telegram reply: the same durable
        # session and the established target are reused.
        stack.llm.payload = _payload("mute", duration_seconds=3600)
        second = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="на час", reply=None, session_id=first.session_id)
        assert second.status == "preview", second
        assert second.session_id == first.session_id
        assert second.preview["intent"]["target_user_id"] == MEMBER_ID
        assert second.preview["intent"]["duration_seconds"] == 3600
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_duration_edit_keeps_target_and_advances_revision(tmp_path):
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=7200,
                             target_mention=MEMBER_NAME))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker на 2 часа", reply=None)
        assert preview.status == "preview", preview
        before = stack.vote_store.session(preview.session_id).revision
        stack.llm.payload = _payload("mute", duration_seconds=10800)
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="duration", text="на 3 часа")
        assert edited.status == "preview", edited
        assert edited.preview["intent"]["target_user_id"] == MEMBER_ID
        assert edited.preview["intent"]["duration_seconds"] == 10800
        after = stack.vote_store.session(preview.session_id)
        assert after.revision > before
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_two_parallel_checkouts_keep_their_targets(tmp_path):
    petya = _member_named(user_id=5006, first="Петя", username="petya")
    db = LightWorkerDb([_member_row(), petya])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(usernames={5006: "petya"}),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_mention=MEMBER_NAME))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker на 2 минуты", reply=None)
        stack.llm.payload = _payload("mute", duration_seconds=3600,
                                     target_username="petya")
        second = await stack.intake.describe(
            user_id=OTHER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть @petya на час", reply=None)
        assert first.status == "preview" and second.status == "preview"
        assert first.session_id != second.session_id
        assert first.preview["intent"]["target_user_id"] == MEMBER_ID
        assert second.preview["intent"]["target_user_id"] == 5006
        # Each durable session keeps its own target and buyer.
        first_session = stack.vote_store.session(first.session_id)
        second_session = stack.vote_store.session(second.session_id)
        assert first_session.intent["params"]["target_user_id"] == MEMBER_ID
        assert second_session.intent["params"]["target_user_id"] == 5006
        assert int(first_session.user_id) == BUYER
        assert int(second_session.user_id) == OTHER
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_l1_established_target_survives_missing_intent_target(tmp_path):
    # The first (L1) turn already named the participant; the specialized
    # message parse may omit it. The server must resolve the L1 name through
    # the canonical directory instead of asking for the target again.
    db = LightWorkerDb(_filler_rows() + [_member_row()],
                       global_users=[_global_lightworker_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker на 2 минуты", reply=None,
            established={"action": "mute",
                         "target_username": MEMBER_NAME,
                         "target_label": MEMBER_NAME})
        assert outcome.status == "preview", outcome
        assert outcome.preview["intent"]["target_user_id"] == MEMBER_ID
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_misspelled_model_ref_is_not_identity(tmp_path):
    # A model-selected roster ref does not select a person when the user's
    # own text does not match that identity.
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120, target_ref="p1"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть Леху на 2 минуты", reply=None)
        assert outcome.status == "clarification", outcome
        assert not (outcome.preview or {}).get("intent")
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_alias_outside_activity_window_resolves(tmp_path, monkeypatch):
    from services.summary_aliases import AliasResolver

    async def _alias_resolver(chat_id):
        return AliasResolver({str(MEMBER_ID): "Лёха"})

    monkeypatch.setattr("services.summary_aliases.build_alias_resolver",
                        _alias_resolver)
    db = LightWorkerDb(_filler_rows() + [_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_mention="Лёха"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть Лёху на 2 минуты", reply=None)
        # Alias outside the compact activity window is found in the canonical
        # directory; an inflected form asks for confirmation of that real ID.
        assert outcome.status == "clarification", outcome
        options = (outcome.preview or {}).get("target_options") or []
        assert any(str(item.get("id")) == str(MEMBER_ID) for item in options)
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_numeric_id_of_non_member_is_honest_absence(tmp_path):
    absent_id = 900900900
    db = LightWorkerDb([_member_row()])
    bot = _MemberBot(
        statuses={GLOBAL_ID: "left", absent_id: "left"},
        usernames={GLOBAL_ID: MEMBER_NAME, MEMBER_ID: ""},
        names={GLOBAL_ID: "Other", MEMBER_ID: MEMBER_NAME},
        member_status="member")
    stack = _stack(
        tmp_path, db=db, bot=bot,
        llm_payload=_payload("kick", target_username=str(absent_id)))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=f"Бот, кикни {absent_id}", reply=None)
        assert outcome.status == "clarification", outcome
        text = (outcome.question or outcome.text).lower()
        assert "не в чате" in text
        assert "не нашёл" not in text
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_foreign_session_callbacks_are_rejected(tmp_path):
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_mention=MEMBER_NAME))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker на 2 минуты", reply=None)
        assert preview.status == "preview", preview
        assert await stack.intake.begin_edit(
            user_id=OTHER, chat_id=CHAT,
            session_id=preview.session_id) is None
        cancelled = await stack.intake.cancel(
            user_id=OTHER, chat_id=CHAT, session_id=preview.session_id)
        assert cancelled.status == "not_owner", cancelled
        confirmed = await stack.intake.confirm(
            user_id=OTHER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == "not_owner", confirmed
        session = stack.vote_store.session(preview.session_id)
        assert session.state == "preview"
        assert session.intent["params"]["target_user_id"] == MEMBER_ID
        assert stack.orders.store.list_by_user(OTHER) == []
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_numeric_id_of_the_bot_is_refused(tmp_path):
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_username=str(BOT_ID)))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=f"Бот, замуть {BOT_ID} на 2 минуты", reply=None)
        assert outcome.status == "unavailable", outcome
        assert outcome.reason == "target_own_bot"
        assert "самому боту" in outcome.text.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_short_number_in_mention_is_not_read_as_a_user_id(tmp_path):
    # A year/quantity in free text is not a Telegram id: the target slot must
    # not be silently turned into "participant <number> not in chat".
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_mention="2026"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть кого-нибудь в 2026 на 2 минуты", reply=None)
        assert outcome.status == "clarification", outcome
        text = (outcome.question or outcome.text).lower()
        assert "не в чате" not in text
        assert "2026" in text
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_named_participant_wins_over_a_conflicting_reply_ref(tmp_path):
    # The model chose ref="reply" but the user explicitly named a different
    # present participant.  A directory-verified name must not be overridden
    # by the replied message's author.
    petya = _member_named(user_id=5006, first="Петя")
    db = LightWorkerDb([_member_row(), petya])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120, target_ref="reply",
                             target_mention="Петя"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть Петю на 2 минуты",
            reply=_reply(user_id=MEMBER_ID, username="", name=MEMBER_NAME))
        assert outcome.status == "clarification", outcome
        assert "target_ambiguous" in (outcome.missing or ())
        assert {item["id"] for item in outcome.preview["target_options"]} \
            == {str(MEMBER_ID), "5006"}
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_same_buyer_second_checkout_does_not_rewrite_the_first(tmp_path):
    petya = _member_named(user_id=5006, first="Петя", username="petya")
    db = LightWorkerDb([_member_row(), petya])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(usernames={5006: "petya"}),
        llm_payload=_payload("mute", duration_seconds=120,
                             target_mention=MEMBER_NAME))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть LightWorker на 2 минуты", reply=None)
        stack.llm.payload = _payload("mute", duration_seconds=3600,
                                     target_username="petya")
        second = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть @petya на час", reply=None)
        assert first.status == "preview" and second.status == "preview"
        assert first.session_id != second.session_id
        first_session = stack.vote_store.session(first.session_id)
        second_session = stack.vote_store.session(second.session_id)
        assert first_session.intent["params"]["target_user_id"] == MEMBER_ID
        assert second_session.intent["params"]["target_user_id"] == 5006
        # Each session keeps its own target; a later checkout never rewrites
        # the earlier one.
        assert int(first_session.user_id) == BUYER
        assert int(second_session.user_id) == BUYER
    finally:
        _close(stack)


# ── target edit: a reply is an alternative, not a prerequisite ─────────────
USERNAME_MEMBER = "light_worker"


@pytest.mark.asyncio
async def test_edit_target_of_name_only_checkout_without_reply(tmp_path):
    # The reported journey: the checkout was started by naming a participant
    # (no reply), then the buyer corrects the target by naming another one,
    # again without replying to anybody.
    petya = _member_named(user_id=5006, first="Петя")
    db = LightWorkerDb([_member_row(), petya])
    mentions = [MEMBER_NAME, "Петя"]

    def payload(messages):
        mention = mentions.pop(0) if mentions else ""
        return _payload("mute", duration_seconds=3600,
                        target_mention=mention)

    stack = _stack(tmp_path, db=db, bot=_directory_bot(),
                   llm_payload=payload)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть LightWorker на час", reply=None)
        assert preview.status == "preview", preview
        assert preview.preview["intent"]["target_user_id"] == MEMBER_ID
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="нет, Петя", reply=None)
        assert edited.status == "preview", edited
        assert edited.preview["intent"]["target_user_id"] == 5006
        assert edited.preview["intent"]["duration_seconds"] == 3600
    finally:
        _close(stack)


def _bot_card_reply(message_id=77):
    """A reply to the bot's own edit-question card, not to a participant."""
    return mi.ReplyTarget(user_id=BOT_ID, username="adminbot",
                          name="Adminbot", message_id=message_id,
                          is_bot=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("slot", ["target_mention", "target_username"])
async def test_name_started_target_edit_replying_to_bot_card_uses_text(
        tmp_path, slot):
    # Live review defect: a checkout started by naming a participant stores no
    # reply target.  Correcting the target by replying to the bot's own
    # question card and typing the new name cancelled the checkout as an
    # own-bot attempt.  The reply to the question is not an identity; the
    # explicitly named participant must win.
    petya = _member_named(user_id=5006, first="Петя",
                          username="petya")
    db = LightWorkerDb([_member_row(), petya])
    bot = _directory_bot(usernames={5006: "petya"})
    edit_value = "petya" if slot == "target_username" else "Петя"
    stack = _stack(
        tmp_path, db=db, bot=bot,
        llm_payload=_edit_target_payload(
            **({"username": edit_value} if slot == "target_username"
               else {"mention": edit_value}),
            initial_ref="", initial_mention="petya"))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть @petya на час", reply=None)
        assert preview.status == "preview", preview
        assert preview.preview["intent"]["target_user_id"] == 5006
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text=f"нет, {edit_value}",
            reply=_bot_card_reply(), reply_is_current_card=True)
        assert edited.status == "preview", edited
        assert edited.preview["intent"]["target_user_id"] == 5006
        assert edited.preview["intent"]["target_user_id"] != BOT_ID
        assert edited.preview["intent"]["duration_seconds"] == 3600
        session = stack.vote_store.session(preview.session_id)
        assert session.state != votes.SESSION_CANCELLED
        assert int(session.intent["params"]["target_user_id"]) == 5006
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_name_started_target_edit_replying_to_bot_card_without_name(
        tmp_path):
    # No participant is named and the only identity source is the replied bot
    # question card: ask for a participant, never cancel the checkout.
    db = LightWorkerDb([_member_named(user_id=5006, first="Петя",
                                      username="petya")])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(usernames={5006: "petya"}),
        llm_payload=_edit_target_payload(
            mention="", initial_ref="", initial_mention="petya"))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть @petya на час", reply=None)
        assert preview.status == "preview", preview
        assert preview.preview["intent"]["target_user_id"] == 5006
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="не его", reply=_bot_card_reply(),
            reply_is_current_card=True)
        assert edited.status == "clarification", edited
        assert "target" in tuple(edited.missing or ())
        assert "самому боту" not in (edited.question or "").lower()
        session = stack.vote_store.session(preview.session_id)
        assert session.state != votes.SESSION_CANCELLED
        # The buyer rejected the addressee without choosing a new one: it is
        # no longer established, so no stale identity may survive.  The action
        # and term are still the already agreed parameters.
        assert "target" in set(session.missing or ())
        assert session.intent.get("target_user_id") is None
        assert "target_user_id" not in (session.intent.get("params") or {})
        assert session.intent.get("capability") == "mute"
        assert int(session.intent["duration_seconds"]) == 3600
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_username_without_reply(tmp_path):
    # The preview was started with a reply; the buyer then corrects the target
    # by @username without replying to anybody.  The explicit name must be
    # resolved and used instead of asking for a reply.
    db = LightWorkerDb([_member_row_with_username(USERNAME_MEMBER)])
    bot = _directory_bot(usernames={MEMBER_ID: USERNAME_MEMBER})
    stack = _stack(
        tmp_path, db=db, bot=bot,
        llm_payload=_edit_target_payload(username=USERNAME_MEMBER))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        assert preview.preview["intent"]["target_user_id"] == TARGET
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text=f"нет, @{USERNAME_MEMBER}", reply=None)
        assert edited.status == "preview", edited
        assert edited.preview["intent"]["target_user_id"] == MEMBER_ID
        assert edited.preview["intent"]["capability"] == "mute"
        assert edited.preview["intent"]["duration_seconds"] == 3600
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_display_name_without_reply(tmp_path):
    db = LightWorkerDb(_filler_rows() + [_member_row()],
                       global_users=[_global_lightworker_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_edit_target_payload(mention=MEMBER_NAME))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="нет, LightWorker", reply=None)
        assert edited.status == "preview", edited
        assert edited.preview["intent"]["target_user_id"] == MEMBER_ID
        assert "LightWorker" in edited.text
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_numeric_id_without_reply(tmp_path):
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_edit_target_payload(mention=str(MEMBER_ID)))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text=f"нет, {MEMBER_ID}", reply=None)
        assert edited.status == "preview", edited
        assert edited.preview["intent"]["target_user_id"] == MEMBER_ID
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_without_reply_keeps_action_term_and_revision(
        tmp_path):
    db = LightWorkerDb([_member_row_with_username(USERNAME_MEMBER)])
    bot = _directory_bot(usernames={MEMBER_ID: USERNAME_MEMBER})
    stack = _stack(
        tmp_path, db=db, bot=bot,
        llm_payload=_edit_target_payload(username=USERNAME_MEMBER))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на 3 часа", reply=_reply())
        assert preview.status == "preview", preview
        before = stack.vote_store.session(preview.session_id).revision
        duration_before = preview.preview["intent"]["duration_seconds"]
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text=f"нет, @{USERNAME_MEMBER}", reply=None)
        assert edited.status == "preview", edited
        stored = stack.vote_store.session(preview.session_id)
        assert stored.revision > before
        assert stored.intent["params"]["target_user_id"] == MEMBER_ID
        assert stored.intent["capability"] == "mute"
        assert stored.intent["duration_seconds"] == duration_before
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_typo_without_reply_asks_not_reply_required(
        tmp_path):
    # A misspelled name must be reported as an unresolved participant, not
    # silently replaced by the old reply target or by a generic "reply
    # required" question now that a reply is optional.
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_edit_target_payload(mention="Лёхаа"))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="нет, Лёхаа", reply=None)
        assert edited.status == "clarification", edited
        text = (edited.question or edited.text).lower()
        assert "не нашёл" in text
        assert "ответь на" in text
        assert "target_unresolved" in tuple(edited.missing or ())
        session = stack.vote_store.session(preview.session_id)
        assert session.state != "preview"
        # The known action and term are not lost while the name is clarified.
        assert session.intent["capability"] == "mute"
        assert session.intent["duration_seconds"] == 3600
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_ambiguous_without_reply_asks_not_reply_required(
        tmp_path):
    stack = _stack(
        tmp_path, db=LightWorkerDb(_identical_name_rows()),
        bot=_directory_bot(),
        llm_payload=_edit_target_payload(mention="Тёзка"))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="нет, Тёзка", reply=None)
        assert edited.status == "clarification", edited
        assert "несколько участников" in (edited.question or "").lower()
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_delete_message_target_still_needs_the_replied_message(
        tmp_path):
    # A name cannot identify one concrete message: capabilities that act on a
    # single message keep requiring a reply even when the text names someone.
    db = LightWorkerDb([_member_row()])

    def payload(messages):
        text = str(messages[-1].get("content") or "")
        if "Изменяемое поле: target" in text:
            return json.dumps({"capability": "delete_message",
                               "target_mention": MEMBER_NAME,
                               "needs_clarification": False})
        return json.dumps({"capability": "delete_message",
                           "target_ref": "reply",
                           "needs_clarification": False})

    stack = _stack(tmp_path, db=db, bot=_directory_bot(),
                   llm_payload=payload)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="удали это сообщение", reply=_reply())
        assert preview.status == "preview", preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="нет, LightWorker", reply=None)
        assert edited.status == "clarification", edited
        assert "target" in tuple(edited.missing or ())
        assert stack.vote_store.session(preview.session_id).state != "preview"
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_without_explicit_name_uses_reply(tmp_path):
    # Reply stays a valid fallback: the correction names nobody and the buyer
    # replies to the intended participant.
    stack = _stack(
        tmp_path,
        llm_payload=_edit_target_payload(mention=""))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="не его, а вот этого",
            reply=_reply(user_id=6006, message_id=88, username="alina",
                         name="Алина"))
        assert edited.status == "preview", edited
        assert edited.preview["intent"]["target_user_id"] == 6006
        assert edited.preview["intent"]["duration_seconds"] == 3600
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_without_target_or_reply_keeps_target_required(
        tmp_path):
    # Nothing identifies a new participant: the established clarification is
    # still the honest answer.
    stack = _stack(tmp_path, llm_payload=_edit_target_payload(mention=""))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="не его", reply=None)
        assert edited.status == "clarification", edited
        assert "target" in tuple(edited.missing or ())
        text = (edited.question or edited.text).lower()
        assert "ник" in text and "ответь" in text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_own_bot_username_without_reply_is_refused(tmp_path):
    bot = _directory_bot()
    bot.username = "permsoc_bot"
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=bot,
        llm_payload=_edit_target_payload(username="permsoc_bot"))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="нет, @permsoc_bot", reply=None)
        assert edited.status == "unavailable", edited
        assert edited.reason == "target_own_bot"
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.vote_store.session(preview.session_id).state \
            == votes.SESSION_CANCELLED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_foreign_session_cannot_edit_target_without_reply(tmp_path):
    db = LightWorkerDb([_member_row_with_username(USERNAME_MEMBER)])
    bot = _directory_bot(usernames={MEMBER_ID: USERNAME_MEMBER})
    stack = _stack(
        tmp_path, db=db, bot=bot,
        llm_payload=_edit_target_payload(username=USERNAME_MEMBER))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == "preview", preview
        foreign = await stack.intake.edit_field(
            user_id=OTHER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text=f"нет, @{USERNAME_MEMBER}", reply=None)
        assert foreign.status == "not_owner", foreign
        session = stack.vote_store.session(preview.session_id)
        assert session.state == "preview"
        assert session.intent["params"]["target_user_id"] == TARGET
        assert int(session.user_id) == BUYER
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_two_parallel_target_edits_without_reply_keep_their_targets(
        tmp_path):
    petya = _member_named(user_id=5006, first="Петя")
    db = LightWorkerDb([_member_row(), petya])
    mentions = [MEMBER_NAME, "Петя"]

    def payload(messages):
        text = str(messages[-1].get("content") or "")
        if "Изменяемое поле: target" in text:
            mention = mentions.pop(0) if mentions else ""
            return _payload("mute", duration_seconds=3600,
                            target_mention=mention)
        return _payload("mute", duration_seconds=3600, target_ref="reply")

    stack = _stack(tmp_path, db=db, bot=_directory_bot(),
                   llm_payload=payload)
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        second = await stack.intake.describe(
            user_id=OTHER, chat_id=CHAT, product_key="moderation",
            text="замуть Бориса на час",
            reply=_reply(user_id=6006, message_id=89, username="b",
                         name="Борис"))
        assert first.status == "preview" and second.status == "preview"
        first_edit = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=first.session_id,
            field="target", text="нет, LightWorker", reply=None)
        second_edit = await stack.intake.edit_field(
            user_id=OTHER, chat_id=CHAT, session_id=second.session_id,
            field="target", text="нет, Петя", reply=None)
        assert first_edit.status == "preview", first_edit
        assert second_edit.status == "preview", second_edit
        assert first_edit.preview["intent"]["target_user_id"] == MEMBER_ID
        assert second_edit.preview["intent"]["target_user_id"] == 5006
        assert stack.vote_store.session(first.session_id).intent[
            "params"]["target_user_id"] == MEMBER_ID
        assert stack.vote_store.session(second.session_id).intent[
            "params"]["target_user_id"] == 5006
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_l1_structured_reply_skips_specialized_parser(tmp_path):
    """P0 2026-12-16: reply + L1 action/target opens checkout without a 2nd model.

    The L1 plan already names the moderation action and the reply target; the
    canonical server asks only the missing term (or shows the preview) and
    does not call the specialized moderation parser again.
    """
    db = LightWorkerDb([_member_row()])
    stack = _stack(
        tmp_path, db=db, bot=_directory_bot(),
        llm_payload=_payload("mute", duration_seconds=120))
    try:
        reply = mi.ReplyTarget(
            user_id=MEMBER_ID, username="", name=MEMBER_NAME,
            message_id=301, is_bot=False, ref="reply", source="ответ")
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="бот забань его", reply=reply,
            established={"action": "ban", "target_ref": "reply",
                         "description": "забанить"})
        assert stack.llm.calls == []
        assert outcome.status == "clarification", outcome
        assert outcome.session_id
        assert "срок" in (outcome.question or outcome.text).lower()
        stored = stack.vote_store.session(outcome.session_id)
        assert stored is not None
        assert stored.intent["capability"] == "ban"
        assert stored.intent["params"].get("target_user_id") == MEMBER_ID
        assert stack.orders.store.list_by_user(BUYER) == []

        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="бот забань его на час", reply=reply,
            established={"action": "ban", "target_ref": "reply",
                         "duration_seconds": 3600,
                         "description": "забанить на час"})
        assert stack.llm.calls == []
        assert preview.status == "preview", preview
        assert preview.preview["intent"]["capability"] == "ban"
        assert preview.preview["intent"]["target_user_id"] == MEMBER_ID
        assert preview.preview["intent"]["duration_seconds"] == 3600
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)
