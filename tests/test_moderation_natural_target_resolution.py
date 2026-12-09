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
from services import participant_directory as pd
from tests.test_shop_moderation_intake import (
    BOT_ID,
    BUYER,
    CHAT,
    FakeBot,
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
        rows = list(self.rows)
        if limit is not None:
            return rows[:int(limit)]
        return rows

    async def get_users_meta(self, chat_id, user_ids=None, limit=None):
        return []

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
        assert outcome.status == "preview", outcome
        assert outcome.preview["intent"]["target_user_id"] == MEMBER_ID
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
        assert "target_source_unavailable" in (outcome.missing or ())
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
        assert "target_source_unavailable" in (outcome.missing or ())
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
        assert edited.status == "preview", edited
        assert edited.preview["intent"]["target_user_id"] == MEMBER_ID
        assert "LightWorker" in edited.text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_target_absent_name_keeps_reply_target(tmp_path):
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
        assert edited.status == "preview", edited
        assert edited.preview["intent"]["target_user_id"] == TARGET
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
