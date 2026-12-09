"""MODERATION-MTPROTO-IDENTITY-01: canonical identity/membership + MTProto.

The tests exercise the real DatabaseService schema and the real resolver
entrypoints.  The external MTProto transport is faked at its boundary (the
Telethon module/client), never the directory or moderation logic itself.
"""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import services.mtproto_identity as mtmod
from services import addressee_resolution as addr
from services import participant_directory as pd
from services.database import DatabaseService
from services.mtproto_identity import (
    MTProtoIdentityClient, MtprotoConfig, MtprotoUnavailable, _SessionLock,
)

CHAT = -1005778012842
BOT_ID = 42
ALICE = 5005
BOB = 5006


async def _db(tmp_path, name="identity.db"):
    service = DatabaseService(str(tmp_path / name))
    await service.initialize()
    return service


class TelegramBadRequest(Exception):
    pass


class FakeBot:
    id = BOT_ID

    def __init__(self, members=None, *, not_found=None):
        self.members = members or {}
        self.not_found = set(not_found or ())

    async def get_chat_member(self, chat_id, user_id):
        if int(user_id) in self.not_found:
            raise TelegramBadRequest("Bad Request: user not found")
        return self.members.get(int(user_id))

    async def get_me(self):
        return SimpleNamespace(id=BOT_ID, username="adminbot")


def _member(uid, username="", first="", last="", is_bot=False,
            status="member", is_member=True):
    return SimpleNamespace(
        status=SimpleNamespace(value=status), is_member=is_member,
        user=SimpleNamespace(id=uid, username=username, first_name=first,
                             last_name=last, is_bot=is_bot))


# ── canonical registry ──────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_identity_username_change_keeps_current_and_history(tmp_path):
    db = await _db(tmp_path)
    try:
        await db.upsert_tg_identity(ALICE, username="old_name",
                                    first_name="Алиса", source="test")
        await db.upsert_tg_identity(ALICE, username="new_name",
                                    source="test")
        current = await db.get_tg_identity(ALICE)
        assert current["username"] == "new_name"
        assert current["username_norm"] == "new_name"
        assert await db.find_tg_identities_by_username("old_name") == []
        assert [r["user_id"] for r in
                await db.find_tg_identities_by_username("new_name")] == [ALICE]
        history = await db.find_tg_identities_by_username_history("old_name")
        assert [r["user_id"] for r in history] == [ALICE]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_full_sync_marks_absent_but_partial_does_not(tmp_path):
    db = await _db(tmp_path)
    try:
        for uid in (ALICE, BOB):
            await db.upsert_tg_identity(uid, username=f"u{uid}", source="test")
            await db.upsert_tg_membership(
                CHAT, uid, status="member", is_member=True, source="test")
        changed = await db.mark_tg_memberships_absent(
            CHAT, {ALICE}, source="mtproto_full_sync")
        assert changed == 1
        assert (await db.get_tg_membership(CHAT, BOB))["status"] == "left"
        assert (await db.get_tg_membership(CHAT, BOB))["is_member"] == 0
    finally:
        await db.close()


# ── roster / resolver ───────────────────────────────────────────────────────
class FakeDbForRoster:
    """No smart_messages activity at all: only the canonical directory."""
    async def get_active_participants(self, *a, **k):
        return []

    async def list_tg_identity_members(self, chat_id, limit=None):
        return [{"user_id": BOB, "username": "boris", "first_name": "Борис",
                 "last_name": "", "is_bot": 0}]

    async def get_tg_membership(self, chat_id, user_id):
        return {"status": "member", "is_member": 1, "source": "test"}

    async def get_tg_identity(self, user_id):
        return {"user_id": BOB, "username": "boris", "first_name": "Борис",
                "last_name": "", "is_bot": 0, "access_hash": 0}


@pytest.mark.asyncio
async def test_roster_includes_member_who_never_wrote():
    roster = await addr.build_roster(chat_id=CHAT, db=FakeDbForRoster())
    candidates = roster.persons()
    assert any(c.user_id == BOB and c.username == "boris" for c in candidates)
    assert any("реестр" in c.sources for c in candidates)


@pytest.mark.asyncio
async def test_known_participants_finds_banned_former_member(tmp_path):
    db = await _db(tmp_path, "banned.db")
    try:
        await db.upsert_tg_identity(BOB, username="boris", first_name="Борис",
                                    source="test")
        await db.upsert_tg_membership(CHAT, BOB, status="kicked",
                                      is_member=False, source="test")
        rows = await addr.known_participants(CHAT, db=db)
        assert [(c.user_id, c.membership_status) for c in rows] == [
            (BOB, "kicked")]
        roster = await addr.build_roster(chat_id=CHAT, db=db)
        assert any(c.user_id == BOB for c in roster.persons())
        # Identity is known, membership is not: resolver must distinguish.
        bot = FakeBot({}, not_found={BOB})
        candidate, status = await addr.resolve_explicit_identity(
            "boris", "username", chat_id=CHAT, db=db, bot=bot)
        assert candidate is None and status == pd.NOT_MEMBER
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_explicit_username_uses_directory_not_recent_activity(tmp_path):
    db = await _db(tmp_path)
    try:
        await db.upsert_tg_identity(BOB, username="boris", first_name="Борис",
                                    source="test")
        await db.upsert_tg_membership(CHAT, BOB, status="member",
                                      is_member=True, source="test")
        bot = FakeBot({BOB: _member(BOB, "boris", "Борис")})
        roster = await addr.build_roster(chat_id=CHAT, db=db)
        candidate, ambiguous = await addr.resolve_username(
            "boris", roster=roster, chat_id=CHAT, db=db, bot=bot)
        assert not ambiguous
        assert candidate is not None and candidate.user_id == BOB
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_username_resolution_distinguishes_membership_failure(tmp_path):
    db = await _db(tmp_path)
    try:
        await db.upsert_tg_identity(BOB, username="boris", source="test")
        await db.upsert_tg_membership(CHAT, BOB, status="member",
                                      is_member=True, source="test")
        bot = FakeBot({}, not_found={BOB})
        candidate, status = await addr.resolve_explicit_identity(
            "boris", "username", chat_id=CHAT, db=db, bot=bot)
        assert candidate is None
        assert status == pd.NOT_MEMBER
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_contacts_resolution_when_registry_is_empty(tmp_path):
    db = await _db(tmp_path)
    try:
        class FakeMt:
            def resolve_username(self, username):
                async def _go():
                    return {"kind": "user", "user_id": BOB,
                            "username": "boris", "first_name": "Борис",
                            "last_name": "", "is_bot": False,
                            "access_hash": 7}
                return _go()

        bot = FakeBot({BOB: _member(BOB, "boris", "Борис")})
        candidate, status = await addr.resolve_explicit_identity(
            "boris", "username", chat_id=CHAT, db=db, bot=bot,
            mtproto=FakeMt())
        assert status == pd.RESOLVED
        assert candidate is not None and candidate.user_id == BOB
        assert (await db.get_tg_identity(BOB))["username"] == "boris"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_live_username_change_invalidates_stale_registry_row(tmp_path):
    db = await _db(tmp_path, "live-rename.db")
    try:
        await db.upsert_tg_identity(BOB, username="old_name", source="test")
        await db.upsert_tg_membership(
            CHAT, BOB, status="member", is_member=True, source="test")
        bot = FakeBot({BOB: _member(BOB, "new_name", "Борис")})
        candidate, status = await addr.resolve_explicit_identity(
            "old_name", "username", chat_id=CHAT, db=db, bot=bot,
            mtproto=None)
        assert candidate is None
        assert status == pd.USERNAME_CHANGED
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_live_display_name_change_resolves_confirmed_historical_name(
        tmp_path):
    # Owner 2026-12-09 identity directive: a confirmed historical name/alias
    # tied to a real user_id is resolved by that id; the current display name
    # is not required to still match.
    db = await _db(tmp_path, "live-rename-name.db")
    try:
        await db.upsert_tg_identity(BOB, first_name="Старое", source="test")
        await db.upsert_tg_membership(
            CHAT, BOB, status="member", is_member=True, source="test")
        bot = FakeBot({BOB: _member(BOB, "", "Новое")})
        candidate, status = await addr.resolve_explicit_identity(
            "Старое", "name", chat_id=CHAT, db=db, bot=bot, mtproto=None)
        assert status == pd.RESOLVED
        assert candidate is not None and candidate.user_id == BOB
        # The authoritative id is what matters; the live current name is used.
        assert candidate.name == "Новое"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_username_belonging_to_new_owner_is_not_resolved(tmp_path):
    db = await _db(tmp_path)
    try:
        class FakeMt:
            def resolve_username(self, username):
                async def _go():
                    return {"kind": "user", "user_id": ALICE,
                            "username": "someone_else", "first_name": "Другой",
                            "last_name": "", "is_bot": False,
                            "access_hash": 7}
                return _go()

        candidate, status = await addr.resolve_explicit_identity(
            "old_name", "username", chat_id=CHAT, db=db,
            bot=FakeBot({}), mtproto=FakeMt())
        assert candidate is None
        assert status == pd.USERNAME_CHANGED
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_mtproto_outage_does_not_break_known_member(tmp_path):
    db = await _db(tmp_path)
    try:
        await db.upsert_tg_identity(BOB, username="boris", first_name="Борис",
                                    source="bot_api_event")
        await db.upsert_tg_membership(CHAT, BOB, status="member",
                                      is_member=True, source="bot_api_event")
        bot = FakeBot({BOB: _member(BOB, "boris", "Борис")})
        candidate, status = await addr.resolve_explicit_identity(
            "boris", "username", chat_id=CHAT, db=db, bot=bot, mtproto=None)
        assert status == pd.RESOLVED and candidate.user_id == BOB
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_unknown_username_without_mtproto_is_source_unavailable(tmp_path):
    db = await _db(tmp_path)
    try:
        candidate, status = await addr.resolve_explicit_identity(
            "nobody", "username", chat_id=CHAT, db=db, bot=FakeBot({}),
            mtproto=None)
        assert candidate is None
        assert status == pd.SOURCE_UNAVAILABLE
    finally:
        await db.close()


# ── MTProto transport boundary (faked Telethon) ────────────────────────────
def _telethon_namespace(pages=None, flood=None):
    def req(name):
        def _init(self, *args, **kwargs):
            self.__dict__.update(kwargs)
            self.args = args
            if args and "channel_id" not in kwargs:
                self.channel_id = args[0]
            self.kind = name
        return type(name, (), {"__init__": _init})

    def typ(name):
        return type(name, (), {})

    types = SimpleNamespace(
        ChannelParticipantsSearch=req("ChannelParticipantsSearch"),
        ChannelParticipantsRecent=req("ChannelParticipantsRecent"),
        InputChannel=req("InputChannel"), InputPeerChat=req("InputPeerChat"),
        InputPeerUser=req("InputPeerUser"), PeerChannel=req("PeerChannel"),
        ChannelParticipantCreator=typ("ChannelParticipantCreator"),
        ChannelParticipantAdmin=typ("ChannelParticipantAdmin"),
        ChannelParticipantBanned=typ("ChannelParticipantBanned"),
        ChannelParticipantLeft=typ("ChannelParticipantLeft"),
        ChannelParticipantSelf=typ("ChannelParticipantSelf"),
        ChannelParticipant=typ("ChannelParticipant"),
        ChatParticipantCreator=typ("ChatParticipantCreator"),
        ChatParticipantAdmin=typ("ChatParticipantAdmin"),
        ChatParticipant=typ("ChatParticipant"),
        ChatParticipantsForbidden=typ("ChatParticipantsForbidden"),
    )
    functions = SimpleNamespace(
        channels=SimpleNamespace(
            GetParticipantsRequest=req("GetParticipantsRequest"),
            GetParticipantRequest=req("GetParticipantRequest")),
        messages=SimpleNamespace(GetFullChatRequest=req("GetFullChatRequest")),
        contacts=SimpleNamespace(ResolveUsernameRequest=req("ResolveUsernameRequest")),
    )

    class FloodWaitError(Exception):
        def __init__(self, seconds):
            self.seconds = seconds

    class AuthKeyUnregisteredError(Exception):
        pass

    class SessionRevokedError(Exception):
        pass

    class TelegramClient:
        def __init__(self, *a, **k):
            raise AssertionError("tests inject the client explicitly")

    return SimpleNamespace(
        TelegramClient=TelegramClient, tl=SimpleNamespace(types=types,
                                                          functions=functions),
        errors=SimpleNamespace(FloodWaitError=FloodWaitError,
                               AuthKeyUnregisteredError=AuthKeyUnregisteredError,
                               SessionRevokedError=SessionRevokedError))


class _FakeMtClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.connected = True

    def is_connected(self):
        return self.connected

    async def get_entity(self, peer):
        return SimpleNamespace(access_hash=111)

    async def get_dialogs(self):
        return []

    async def __call__(self, request):
        self.calls.append(request)
        handler = self.responses.pop(0)
        return handler(request)


def _participant(uid, types, cls="ChannelParticipant"):
    obj = getattr(types, cls)()
    obj.user_id = uid
    return obj


@pytest.mark.asyncio
async def test_supergroup_pagination_is_full_and_persists(tmp_path, monkeypatch):
    db = await _db(tmp_path, "sync.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        pages = [
            SimpleNamespace(count=2,
                            participants=[_participant(ALICE, types)],
                            users=[SimpleNamespace(id=ALICE, username="alice",
                                                   first_name="Alice",
                                                   last_name="",
                                                   is_bot=False)]),
            SimpleNamespace(count=2,
                            participants=[_participant(BOB, types)],
                            users=[SimpleNamespace(id=BOB, username="bob",
                                                   first_name="Bob",
                                                   last_name="",
                                                   is_bot=False)]),
        ]
        fake_client = _FakeMtClient([lambda r: pages[0], lambda r: pages[1]])
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "s")))
        svc.client = fake_client
        svc._state = "ready"
        result = await svc.sync_chat(CHAT, reason="test")
        assert result["completeness"] == pd.COMPLETENESS_FULL
        assert await db.count_tg_memberships(CHAT) == 2
        assert (await db.get_tg_identity(ALICE))["username"] == "alice"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_sync_without_user_object_keeps_known_identity_fields(
        tmp_path, monkeypatch):
    db = await _db(tmp_path, "missing-user.db")
    try:
        await db.upsert_tg_identity(
            ALICE, username="alice", first_name="Алиса", last_name="Иванова",
            access_hash=777, source="bot_api_event")
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        page = SimpleNamespace(
            count=1, participants=[_participant(ALICE, types)], users=[])
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "missing-user-s")))
        svc.client = _FakeMtClient([lambda r: page])
        svc._state = "ready"
        await svc.sync_chat(CHAT, reason="test")
        identity = await db.get_tg_identity(ALICE)
        assert identity["username"] == "alice"
        assert identity["first_name"] == "Алиса"
        assert identity["last_name"] == "Иванова"
        assert identity["access_hash"] == 777
        assert (await db.get_tg_membership(CHAT, ALICE))["status"] == "member"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_mtproto_admin_rights_are_persisted(tmp_path, monkeypatch):
    db = await _db(tmp_path, "admin-rights.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        admin = _participant(ALICE, types, cls="ChannelParticipantAdmin")
        admin.admin_rights = SimpleNamespace(
            can_restrict_members=True, can_delete_messages=False)
        page = SimpleNamespace(
            count=1, participants=[admin],
            users=[SimpleNamespace(id=ALICE, username="alice",
                                   first_name="Alice", last_name="",
                                   is_bot=False)])
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "admin-rights-s")))
        svc.client = _FakeMtClient([lambda r: page])
        svc._state = "ready"
        await svc.sync_chat(CHAT, reason="test")
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == "administrator"
        assert "admin_can_restrict_members" in row["rights_json"]
        assert '"admin_can_delete_messages": false' in row["rights_json"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_partial_list_is_not_marked_full_or_absent(tmp_path, monkeypatch):
    db = await _db(tmp_path, "partial.db")
    try:
        await db.upsert_tg_identity(ALICE, username="alice", source="test")
        await db.upsert_tg_membership(CHAT, ALICE, status="member",
                                      is_member=True, source="test")
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        page = SimpleNamespace(
            count=5, participants=[_participant(BOB, types)],
            users=[SimpleNamespace(id=BOB, username="bob", first_name="Bob",
                                   last_name="", is_bot=False)])
        empty = SimpleNamespace(count=5, participants=[], users=[])
        fake_client = _FakeMtClient([lambda r: page, lambda r: empty])
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "s2")))
        svc.client = fake_client
        svc._state = "ready"
        result = await svc.sync_chat(CHAT, reason="test")
        assert result["completeness"] == pd.COMPLETENESS_PARTIAL
        # ALICE was absent from the partial sample but must not be marked left.
        assert (await db.get_tg_membership(CHAT, ALICE))["status"] == "member"
        assert await db.count_tg_memberships(CHAT) == 2
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_flood_wait_preserves_retry_state(tmp_path, monkeypatch):
    db = await _db(tmp_path, "flood.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)

        def _raise(_request):
            raise fake.errors.FloodWaitError(120)

        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "s3")),
            chat_ids_provider=lambda: [CHAT])
        svc.client = _FakeMtClient([_raise])
        svc._state = "ready"
        await svc._run_due_syncs()
        state = await db.get_tg_chat_sync_state(CHAT)
        assert state["reason"] == "flood_wait"
        assert state["completeness"] == pd.COMPLETENESS_PARTIAL
        assert state["retry_after_at"] > int(time.time())
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_missing_credentials_are_reported_without_secret_values():
    svc = MTProtoIdentityClient(
        None, bot=FakeBot(), config=MtprotoConfig(
            api_id=0, api_hash="", bot_token="",
            session_path="var/mtproto/test"))
    await svc.start()
    try:
        state = svc.state()
        assert state["state"] == "credentials_missing"
        assert set(state["credentials_missing"]) == {
            "TELEGRAM_API_ID", "TELEGRAM_API_HASH", "API_TOKEN"}
        assert "api_hash" not in state and "bot_token" not in state
    finally:
        await svc.stop()


def test_single_instance_session_lock(tmp_path):
    path = str(tmp_path / "s")
    first = _SessionLock(path)
    second = _SessionLock(path)
    assert first.acquire() is True
    try:
        assert second.acquire() is False
    finally:
        first.release()
    assert second.acquire() is True
    second.release()


@pytest.mark.asyncio
async def test_chat_snapshot_reports_counts_and_reason(tmp_path):
    db = await _db(tmp_path, "snap.db")
    try:
        await db.upsert_tg_identity(ALICE, username="alice", source="test")
        await db.upsert_tg_membership(CHAT, ALICE, status="member",
                                      is_member=True, source="test")
        await db.upsert_tg_chat_sync_state(
            CHAT, telegram_count=7, known_count=1,
            completeness="partial", reason="flood_wait",
            retry_after_at=int(time.time()) + 60, peer_json="{}")
        directory = pd.ParticipantDirectory(db)
        snapshot = await directory.chat_snapshot(CHAT)
        assert snapshot["known_participants"] == 1
        assert snapshot["telegram_participants"] == 7
        assert snapshot["completeness"] == "partial"
        assert snapshot["reason"] == "flood_wait"
        assert snapshot["mtproto"]["state"] == "disabled"
    finally:
        await db.close()


# ── identity/membership edge cases (MODERATION-MTPROTO-IDENTITY-01 §4/§9) ───
@pytest.mark.asyncio
async def test_existing_membership_table_gets_authority_column(tmp_path):
    import aiosqlite

    path = tmp_path / "old-schema.db"
    conn = await aiosqlite.connect(str(path))
    try:
        await conn.execute(
            "CREATE TABLE tg_chat_membership ("
            "chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'unknown', is_member INTEGER, "
            "rights_json TEXT NOT NULL DEFAULT '', "
            "source TEXT NOT NULL DEFAULT '', confidence REAL NOT NULL DEFAULT 0, "
            "updated_at INTEGER NOT NULL DEFAULT 0, "
            "PRIMARY KEY (chat_id, user_id))")
        await conn.commit()
    finally:
        await conn.close()
    db = DatabaseService(str(path))
    await db.initialize()
    try:
        cursor = await db.db.execute("PRAGMA table_info(tg_chat_membership)")
        columns = {str(row[1]) for row in await cursor.fetchall()}
        assert "authority" in columns
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_initialize_existing_adds_authority_column(tmp_path):
    import aiosqlite

    path = tmp_path / "existing-old-schema.db"
    conn = await aiosqlite.connect(str(path))
    try:
        await conn.execute(
            "CREATE TABLE tg_chat_membership ("
            "chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'unknown', is_member INTEGER, "
            "rights_json TEXT NOT NULL DEFAULT '', "
            "source TEXT NOT NULL DEFAULT '', confidence REAL NOT NULL DEFAULT 0, "
            "updated_at INTEGER NOT NULL DEFAULT 0, "
            "PRIMARY KEY (chat_id, user_id))")
        await conn.commit()
    finally:
        await conn.close()
    db = DatabaseService(str(path))
    await db.initialize_existing()
    try:
        cursor = await db.db.execute("PRAGMA table_info(tg_chat_membership)")
        columns = {str(row[1]) for row in await cursor.fetchall()}
        assert "authority" in columns
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_full_sync_marks_absent_admin_left_and_clears_rights(tmp_path):
    db = await _db(tmp_path, "admin-absent.db")
    try:
        await db.upsert_tg_identity(ALICE, username="alice", source="test")
        await db.upsert_tg_membership(
            CHAT, ALICE, status="administrator", is_member=True,
            rights_json='{"can_restrict_members": true}',
            source="bot_api_event")
        await db.upsert_tg_identity(BOB, username="bob", source="test")
        await db.upsert_tg_membership(
            CHAT, BOB, status="member", is_member=True, source="test")
        changed = await db.mark_tg_memberships_absent(
            CHAT, {BOB}, source="mtproto_full_sync")
        assert changed == 1
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == "left" and row["is_member"] == 0
        assert row["rights_json"] == ""
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_message_author_observation_does_not_touch_admin_membership(
        tmp_path):
    db = await _db(tmp_path, "message-admin.db")
    try:
        await db.upsert_tg_identity(ALICE, username="alice", source="test")
        await db.upsert_tg_membership(
            CHAT, ALICE, status="administrator", is_member=True,
            rights_json='{"can_restrict_members": true}',
            source="bot_api_event")
        directory = pd.ParticipantDirectory(db)
        await directory.observe_message(SimpleNamespace(
            chat=SimpleNamespace(id=CHAT), sender_chat=None,
            from_user=SimpleNamespace(
                id=ALICE, username="alice", first_name="Алиса",
                last_name="", is_bot=False)))
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == "administrator" and row["is_member"] == 1
        assert "can_restrict_members" in row["rights_json"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_low_authority_does_not_demote_admin_or_clear_rights(tmp_path):
    db = await _db(tmp_path, "authority.db")
    try:
        await db.upsert_tg_identity(ALICE, username="alice", source="test")
        await db.upsert_tg_membership(
            CHAT, ALICE, status="administrator", is_member=True,
            rights_json='{"can_restrict_members": true}',
            source="bot_api_event")
        await db.upsert_tg_membership(
            CHAT, ALICE, status="member", is_member=True,
            source="message_author")
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == "administrator" and row["is_member"] == 1
        assert "can_restrict_members" in row["rights_json"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_cleared_username_remains_search_history(tmp_path):
    db = await _db(tmp_path, "clear.db")
    try:
        await db.upsert_tg_identity(ALICE, username="alice", source="test")
        await db.upsert_tg_identity(ALICE, username="", source="test")
        assert (await db.get_tg_identity(ALICE))["username"] == ""
        assert [r["user_id"] for r in
                await db.find_tg_identities_by_username_history("alice")] == [
            ALICE]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_unverified_left_row_is_source_unavailable_not_absence(tmp_path):
    db = await _db(tmp_path, "unverified.db")
    try:
        await db.upsert_tg_identity(BOB, username="boris", source="test")
        await db.upsert_tg_membership(
            CHAT, BOB, status="left", is_member=False, source="test")

        class _BrokenBot:
            async def get_chat_member(self, chat_id, user_id):
                raise ConnectionError("network down")

        candidate, status = await addr.resolve_explicit_identity(
            "boris", "username", chat_id=CHAT, db=db, bot=_BrokenBot(),
            mtproto=None)
        assert candidate is None
        assert status == pd.SOURCE_UNAVAILABLE
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_former_member_display_name_is_not_member(tmp_path):
    db = await _db(tmp_path, "former.db")
    try:
        await db.upsert_tg_identity(BOB, first_name="Борис", last_name="",
                                    username="", source="test")
        await db.upsert_tg_membership(
            CHAT, BOB, status="kicked", is_member=False, source="test")
        bot = FakeBot({}, not_found={BOB})
        candidate, status = await addr.resolve_explicit_identity(
            "Борис", "name", chat_id=CHAT, db=db, bot=bot)
        assert candidate is None
        assert status == pd.NOT_MEMBER
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_duplicate_display_names_are_ambiguous(tmp_path):
    db = await _db(tmp_path, "dupname.db")
    try:
        for uid in (ALICE, BOB):
            await db.upsert_tg_identity(uid, first_name="Саша", last_name="",
                                        source="test")
            await db.upsert_tg_membership(
                CHAT, uid, status="member", is_member=True, source="test")
        bot = FakeBot({
            ALICE: _member(ALICE, "", "Саша"),
            BOB: _member(BOB, "", "Саша"),
        })
        candidate, status = await addr.resolve_explicit_identity(
            "Саша", "name", chat_id=CHAT, db=db, bot=bot)
        assert candidate is None and status == pd.AMBIGUOUS
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_free_username_is_unknown_not_source_outage(tmp_path):
    db = await _db(tmp_path, "free.db")
    try:
        class FakeMt:
            async def resolve_username(self, username):
                return {"kind": "none", "username": ""}

        candidate, status = await addr.resolve_explicit_identity(
            "nobody", "username", chat_id=CHAT, db=db, bot=FakeBot({}),
            mtproto=FakeMt())
        assert candidate is None and status == pd.UNKNOWN_USER
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_missing_rights_is_reported_separately(tmp_path):
    db = await _db(tmp_path, "no-rights.db")
    try:
        await db.upsert_tg_identity(BOB, username="boris", source="test")
        await db.upsert_tg_membership(
            CHAT, BOB, status="member", is_member=True, source="test")

        class TelegramForbiddenError(Exception):
            pass

        class _NoRightsBot:
            async def get_chat_member(self, chat_id, user_id):
                raise TelegramForbiddenError("not enough rights")

        candidate, status = await addr.resolve_explicit_identity(
            "boris", "username", chat_id=CHAT, db=db, bot=_NoRightsBot(),
            mtproto=None)
        assert candidate is None and status == pd.NO_RIGHTS
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_membership_without_live_user_cannot_prove_username(tmp_path):
    db = await _db(tmp_path, "no-live-user.db")
    try:
        await db.upsert_tg_identity(BOB, username="boris", source="test")
        await db.upsert_tg_membership(
            CHAT, BOB, status="member", is_member=True, source="test")

        class _BrokenBot:
            async def get_chat_member(self, chat_id, user_id):
                raise ConnectionError("bot api down")

        class FakeMt:
            async def membership_fact(self, chat_id, user_id):
                return {"status": "member", "is_member": True,
                        "verified": True}

        candidate, status = await addr.resolve_explicit_identity(
            "boris", "username", chat_id=CHAT, db=db, bot=_BrokenBot(),
            mtproto=FakeMt())
        assert candidate is None and status == pd.SOURCE_UNAVAILABLE
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_username_source_outage_is_not_unknown_user(tmp_path):
    db = await _db(tmp_path, "outage.db")
    try:
        class FakeMt:
            async def resolve_username(self, username):
                raise MtprotoUnavailable("network_unavailable")

        candidate, status = await addr.resolve_explicit_identity(
            "nobody", "username", chat_id=CHAT, db=db, bot=FakeBot({}),
            mtproto=FakeMt())
        assert candidate is None and status == pd.SOURCE_UNAVAILABLE
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_my_chat_member_requests_initial_sync(tmp_path):
    db = await _db(tmp_path, "join.db")
    try:
        calls = []

        class FakeMt:
            async def request_sync(self, chat_id, reason=""):
                calls.append((int(chat_id), reason))

        directory = pd.ParticipantDirectory(db, mtproto=FakeMt())
        event = SimpleNamespace(
            chat=SimpleNamespace(id=CHAT),
            new_chat_member=_member(BOT_ID, "adminbot", status="administrator"))
        await directory.observe_chat_member(event, is_my=True)
        assert calls == [(CHAT, "bot_joined")]
        row = await db.get_tg_membership(CHAT, BOT_ID)
        assert row["status"] == "administrator" and row["is_member"] == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_update_middleware_uses_real_bridge_for_membership(tmp_path):
    from handlers.participant_sync import ParticipantObservationMiddleware

    db = await _db(tmp_path, "middleware.db")
    calls = []

    class FakeMt:
        async def request_sync(self, chat_id, reason=""):
            calls.append((int(chat_id), reason))

    pd.set_runtime(pd.ParticipantDirectory(db, mtproto=FakeMt()))
    try:
        def _my_event(status):
            return SimpleNamespace(
                message=None, edited_message=None, chat_member=None,
                my_chat_member=SimpleNamespace(
                    chat=SimpleNamespace(id=CHAT),
                    new_chat_member=_member(BOT_ID, "adminbot",
                                            status=status)))

        async def _next(event, data):
            return "handled"

        # Bot join (member) then promotion to administrator.
        result = await ParticipantObservationMiddleware()(
            _next, _my_event("member"), {})
        assert result == "handled"
        assert (await db.get_tg_membership(CHAT, BOT_ID))["status"] == "member"
        await ParticipantObservationMiddleware()(
            _next, _my_event("administrator"), {})
        row = await db.get_tg_membership(CHAT, BOT_ID)
        assert row["status"] == "administrator" and row["is_member"] == 1
        assert calls == [(CHAT, "bot_joined"), (CHAT, "bot_joined")]

        # chat_member about another user must write membership but not request
        # a bot-join sync.
        update2 = SimpleNamespace(
            message=None, edited_message=None, my_chat_member=None,
            chat_member=SimpleNamespace(
                chat=SimpleNamespace(id=CHAT),
                new_chat_member=_member(BOB, "boris", status="member")))
        await ParticipantObservationMiddleware()(_next, update2, {})
        assert (await db.get_tg_membership(CHAT, BOB))["status"] == "member"
        assert calls == [(CHAT, "bot_joined"), (CHAT, "bot_joined")]
    finally:
        pd.set_runtime(None)
        await db.close()


@pytest.mark.asyncio
async def test_reply_author_is_recorded_even_without_own_message(tmp_path):
    db = await _db(tmp_path, "reply.db")
    try:
        directory = pd.ParticipantDirectory(db)
        reply = SimpleNamespace(
            sender_chat=None,
            from_user=SimpleNamespace(
                id=BOB, username="boris", first_name="Борис", last_name="",
                is_bot=False))
        message = SimpleNamespace(
            chat=SimpleNamespace(id=CHAT), sender_chat=None,
            from_user=SimpleNamespace(
                id=ALICE, username="alice", first_name="Алиса", last_name="",
                is_bot=False),
            reply_to_message=reply)
        await directory.observe_message(message)
        assert (await db.get_tg_identity(BOB))["username"] == "boris"
        # A reply author is identity evidence only; membership must come from
        # chat_member/get_chat_member/MTProto sync.
        assert await db.get_tg_membership(CHAT, BOB) is None
    finally:
        await db.close()


# ── lifecycle (identity mismatch, auth recovery, forced request) ────────────
class _LifecycleClient:
    def __init__(self, me=None, auth_error=None):
        self.me = me
        self.auth_error = auth_error
        self.connected = True
        self.disconnected = False

    def is_connected(self):
        return self.connected

    async def connect(self):
        self.connected = True

    async def is_user_authorized(self):
        return True

    async def get_me(self):
        if self.auth_error is not None:
            raise self.auth_error
        return self.me

    async def disconnect(self):
        self.connected = False
        self.disconnected = True


@pytest.mark.asyncio
async def test_mtproto_identity_mismatch_disables_source(tmp_path, monkeypatch):
    db = await _db(tmp_path, "mismatch.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "mismatch-s")))
        svc.client = _LifecycleClient(
            me=SimpleNamespace(id=999, username="other_bot"))
        assert await svc._ensure_ready() is False
        assert svc.state()["state"] == "identity_mismatch"
        assert svc.state()["reason"] == "mtproto_identity_mismatch"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_auth_key_unregistered_recovers_session(tmp_path, monkeypatch):
    db = await _db(tmp_path, "revoked.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "revoked-s")))
        svc.client = _LifecycleClient(
            auth_error=fake.errors.AuthKeyUnregisteredError())
        assert await svc._ensure_ready() is False
        assert svc.state()["state"] == "session_invalid"
        assert svc.state()["reason"] == "auth_key_unregistered"
        assert svc.client is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_requested_chat_syncs_even_when_reconcile_is_fresh(
        tmp_path, monkeypatch):
    db = await _db(tmp_path, "forced.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        page = SimpleNamespace(
            count=1, participants=[_participant(ALICE, types)],
            users=[SimpleNamespace(id=ALICE, username="alice",
                                   first_name="Alice", last_name="",
                                   is_bot=False)])
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "forced-s")),
            chat_ids_provider=lambda: [CHAT])
        svc.client = _FakeMtClient([lambda r: page, lambda r: page])
        svc._state = "ready"
        svc._startup_reconcile_done = True
        now = int(time.time())
        await db.upsert_tg_chat_sync_state(
            CHAT, last_sync_at=now, retry_after_at=0, completeness="full")
        svc._requested_chats.add(CHAT)
        await svc._run_due_syncs()
        assert await db.count_tg_memberships(CHAT) == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_startup_pass_reconciles_recent_chat(tmp_path, monkeypatch):
    db = await _db(tmp_path, "startup.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        page = SimpleNamespace(
            count=1, participants=[_participant(ALICE, types)],
            users=[SimpleNamespace(id=ALICE, username="alice",
                                   first_name="Alice", last_name="",
                                   is_bot=False)])
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "startup-s")),
            chat_ids_provider=lambda: [CHAT])
        svc.client = _FakeMtClient([lambda r: page, lambda r: page])
        svc._state = "ready"
        now = int(time.time())
        await db.upsert_tg_chat_sync_state(
            CHAT, last_sync_at=now, retry_after_at=0, completeness="full")
        await svc._run_due_syncs()
        assert await db.count_tg_memberships(CHAT) == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_known_chat_ids_union_provider_and_membership(tmp_path):
    db = await _db(tmp_path, "union.db")
    other = -1009999999999
    try:
        await db.upsert_tg_identity(ALICE, username="alice", source="test")
        await db.upsert_tg_membership(
            CHAT, ALICE, status="member", is_member=True, source="test")
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "union-s")),
            chat_ids_provider=lambda: [other])
        ids = await svc._known_chat_ids()
        assert CHAT in ids and other in ids
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_requested_chat_not_in_provider_is_drained(tmp_path, monkeypatch):
    db = await _db(tmp_path, "drained.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        page = SimpleNamespace(
            count=1, participants=[_participant(ALICE, types)],
            users=[SimpleNamespace(id=ALICE, username="alice",
                                   first_name="Alice", last_name="",
                                   is_bot=False)])
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "drained-s")),
            chat_ids_provider=lambda: [])
        svc.client = _FakeMtClient([lambda r: page, lambda r: page])
        svc._state = "ready"
        svc._requested_chats.add(CHAT)
        await svc._run_due_syncs()
        assert await db.count_tg_memberships(CHAT) == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_requested_chat_survives_returned_flood_state(
        tmp_path, monkeypatch):
    db = await _db(tmp_path, "requested-flood.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)

        def _raise(_request):
            raise fake.errors.FloodWaitError(120)

        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "requested-flood-s")),
            chat_ids_provider=lambda: [CHAT])
        svc.client = _FakeMtClient([_raise])
        svc._state = "ready"
        svc._requested_chats.add(CHAT)
        await svc._run_due_syncs()
        assert CHAT in svc._requested_chats
        state = await db.get_tg_chat_sync_state(CHAT)
        assert state["reason"] == "flood_wait"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_requested_chat_survives_retry_window(tmp_path):
    db = await _db(tmp_path, "requested-retry.db")
    try:
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "requested-retry-s")),
            chat_ids_provider=lambda: [])
        svc._state = "ready"
        await db.upsert_tg_chat_sync_state(
            CHAT, retry_after_at=int(time.time()) + 600,
            completeness="partial")
        svc._requested_chats.add(CHAT)
        await svc._run_due_syncs()
        assert CHAT in svc._requested_chats
    finally:
        await db.close()


# ── basic groups / non-Flood errors ─────────────────────────────────────────
@pytest.mark.asyncio
async def test_basic_group_empty_or_missing_list_is_unavailable(
        tmp_path, monkeypatch):
    db = await _db(tmp_path, "basic-empty.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        empty_result = SimpleNamespace(
            full_chat=SimpleNamespace(participants=SimpleNamespace(
                participants=[])), users=[])
        missing_result = SimpleNamespace(
            full_chat=SimpleNamespace(participants=None), users=[])
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "basic-empty-s")))
        svc.client = _FakeMtClient([lambda r: empty_result,
                                    lambda r: missing_result])
        svc._state = "ready"
        assert await svc._membership_basic(-123456, ALICE) is None
        assert await svc._membership_basic(-123456, ALICE) is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_basic_group_success_persists_full_membership(
        tmp_path, monkeypatch):
    db = await _db(tmp_path, "basic-success.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        participant = _participant(ALICE, types, cls="ChatParticipant")
        result = SimpleNamespace(
            full_chat=SimpleNamespace(participants=SimpleNamespace(
                participants=[participant])),
            users=[SimpleNamespace(id=ALICE, username="alice",
                                   first_name="Alice", last_name="",
                                   is_bot=False)])
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "basic-success-s")))
        svc.client = _FakeMtClient([lambda r: result])
        svc._state = "ready"
        state = await svc._sync_basic_group(-123456, int(time.time()))
        assert state["completeness"] == pd.COMPLETENESS_FULL
        assert (await db.get_tg_membership(-123456, ALICE))["status"] == "member"
        assert (await db.get_tg_identity(ALICE))["username"] == "alice"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_basic_group_forbidden_does_not_mark_members_left(
        tmp_path, monkeypatch):
    db = await _db(tmp_path, "basic-forbidden.db")
    try:
        await db.upsert_tg_identity(ALICE, username="alice", source="test")
        await db.upsert_tg_membership(
            CHAT, ALICE, status="member", is_member=True, source="test")
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        result = SimpleNamespace(
            full_chat=SimpleNamespace(
                participants=types.ChatParticipantsForbidden()),
            users=[])
        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "basic-forbidden-s")))
        svc.client = _FakeMtClient([lambda r: result])
        svc._state = "ready"
        state = await svc._sync_basic_group(CHAT, int(time.time()))
        assert state["completeness"] == pd.COMPLETENESS_FORBIDDEN
        assert (await db.get_tg_membership(CHAT, ALICE))["status"] == "member"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_peer_error_sets_retry_instead_of_hot_loop(tmp_path, monkeypatch):
    db = await _db(tmp_path, "peer-error.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)

        def _raise(_request):
            raise RuntimeError("boom")

        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "peer-error-s")),
            chat_ids_provider=lambda: [CHAT])
        svc.client = _FakeMtClient([_raise])
        svc._state = "ready"
        now = int(time.time())
        await svc.sync_chat(CHAT, reason="test")
        state = await db.get_tg_chat_sync_state(CHAT)
        # Unknown/transient errors are ERROR with reconnect cadence, not a
        # stable FORBIDDEN permission state.
        assert state["completeness"] == pd.COMPLETENESS_ERROR
        assert state["reason"] == "error:RuntimeError"
        assert state["retry_after_at"] > now
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_permission_error_is_forbidden_with_reconcile_retry(
        tmp_path, monkeypatch):
    db = await _db(tmp_path, "forbidden-error.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)

        class ChatAdminRequiredError(Exception):
            pass

        def _raise(_request):
            raise ChatAdminRequiredError("admin required")

        svc = MTProtoIdentityClient(
            db, bot=FakeBot(), config=MtprotoConfig(
                api_id=1, api_hash="x", bot_token="t",
                session_path=str(tmp_path / "forbidden-error-s")),
            chat_ids_provider=lambda: [CHAT])
        svc.client = _FakeMtClient([_raise])
        svc._state = "ready"
        now = int(time.time())
        await svc.sync_chat(CHAT, reason="test")
        state = await db.get_tg_chat_sync_state(CHAT)
        assert state["completeness"] == pd.COMPLETENESS_FORBIDDEN
        assert state["reason"] == "bot_admin_required"
        assert state["retry_after_at"] > now
    finally:
        await db.close()


# ── residual ID52-01/02/03 regressions (real methods, transport-only fake) ──
class _FrozenClock:
    """Only the MTProto scheduler clock is frozen; DB time stays real."""

    def __init__(self, ts):
        self.ts = int(ts)

    def time(self):
        return self.ts


def _freeze_mt_time(monkeypatch, ts):
    monkeypatch.setattr(mtmod, "time", _FrozenClock(ts))


async def _seed_admin(db, chat=CHAT, *, now=None):
    await db.upsert_tg_identity(ALICE, username="alice", first_name="Алиса",
                                source="test", now=now)
    await db.upsert_tg_membership(
        chat, ALICE, status="administrator", is_member=True,
        rights_json='{"can_restrict_members": true}', source="bot_api_event",
        now=now)


def _user(uid, username=None):
    return SimpleNamespace(id=uid, username=username or f"user{uid}",
                           first_name="Fixture", last_name="", is_bot=False)


def _supergroup_svc(db, tmp_path, responses, *, providers=(CHAT,),
                    name="residual"):
    svc = MTProtoIdentityClient(
        db, bot=FakeBot(), config=MtprotoConfig(
            api_id=1, api_hash="x", bot_token="t",
            session_path=str(tmp_path / f"{name}-s")),
        chat_ids_provider=lambda: list(providers))
    svc.client = _FakeMtClient(responses)
    svc._state = "ready"
    return svc


class _BrokenMemberBot:
    async def get_chat_member(self, **kwargs):
        raise ConnectionError("isolated Bot API interruption")


@pytest.mark.asyncio
async def test_interrupted_page_retains_fetched_members_as_partial(
        tmp_path, monkeypatch):
    """ID52-01: a successful page must survive a later transport failure."""
    db = await _db(tmp_path, "interrupted.db")
    try:
        await _seed_admin(db)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        first = SimpleNamespace(
            count=3, participants=[_participant(BOB, types)],
            users=[_user(BOB, "bob")])

        def broken(_request):
            raise ConnectionError("isolated transport interruption")

        svc = _supergroup_svc(db, tmp_path, [lambda r: first, broken],
                              name="interrupted")
        state = await svc.sync_chat(CHAT, reason="test")
        assert state["completeness"] == pd.COMPLETENESS_PARTIAL
        assert state["reason"] == "error:ConnectionError"
        bob = await db.get_tg_membership(CHAT, BOB)
        assert bob is not None and bob["is_member"] == 1
        alice = await db.get_tg_membership(CHAT, ALICE)
        assert alice["status"] == "administrator" and alice["is_member"] == 1
        assert "can_restrict_members" in alice["rights_json"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_flood_wait_after_first_page_retains_fetched_members(
        tmp_path, monkeypatch):
    """ID52-01: FloodWait must not discard already fetched page data."""
    db = await _db(tmp_path, "interrupted-flood.db")
    try:
        await _seed_admin(db)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        first = SimpleNamespace(
            count=3, participants=[_participant(BOB, types)],
            users=[_user(BOB, "bob")])

        def flood(_request):
            raise fake.errors.FloodWaitError(120)

        svc = _supergroup_svc(db, tmp_path, [lambda r: first, flood],
                              name="interrupted-flood")
        state = await svc.sync_chat(CHAT, reason="test")
        assert state["completeness"] == pd.COMPLETENESS_PARTIAL
        assert state["reason"] == "flood_wait"
        assert state["retry_after_at"] > int(time.time())
        assert (await db.get_tg_membership(CHAT, BOB))["is_member"] == 1
        assert (await db.get_tg_membership(CHAT, ALICE))["status"] == \
            "administrator"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_due_retry_after_partial_error_runs_without_force(
        tmp_path, monkeypatch):
    """ID52-02: a due partial/error retry is not masked by full freshness."""
    db = await _db(tmp_path, "due-error.db")
    try:
        await _seed_admin(db)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        first = SimpleNamespace(
            count=3, participants=[_participant(BOB, types)],
            users=[_user(BOB, "bob")])
        final = SimpleNamespace(
            count=2, participants=[_participant(ALICE, types),
                                   _participant(BOB, types)],
            users=[_user(ALICE, "alice"), _user(BOB, "bob")])

        def broken(_request):
            raise ConnectionError("isolated transport interruption")

        svc = _supergroup_svc(
            db, tmp_path, [lambda r: first, broken, lambda r: final],
            name="due-error")
        svc._startup_reconcile_done = True
        state = await svc.sync_chat(CHAT, reason="test")
        calls_before = len(svc.client.calls)
        _freeze_mt_time(monkeypatch, state["retry_after_at"])
        await svc._run_due_syncs()
        assert len(svc.client.calls) > calls_before
        updated = await db.get_tg_chat_sync_state(CHAT)
        assert updated["completeness"] == pd.COMPLETENESS_FULL
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_due_retry_after_short_partial_runs_without_force(
        tmp_path, monkeypatch):
    """ID52-02: a normal short partial also retries at its stored deadline."""
    db = await _db(tmp_path, "due-short.db")
    try:
        await _seed_admin(db)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        first = SimpleNamespace(
            count=3, participants=[_participant(BOB, types)],
            users=[_user(BOB, "bob")])
        empty = SimpleNamespace(count=3, participants=[], users=[])
        final = SimpleNamespace(
            count=2, participants=[_participant(ALICE, types),
                                   _participant(BOB, types)],
            users=[_user(ALICE, "alice"), _user(BOB, "bob")])
        svc = _supergroup_svc(
            db, tmp_path, [lambda r: first, lambda r: empty,
                           lambda r: final], name="due-short")
        svc._startup_reconcile_done = True
        state = await svc.sync_chat(CHAT, reason="test")
        assert state["completeness"] == pd.COMPLETENESS_PARTIAL
        calls_before = len(svc.client.calls)
        _freeze_mt_time(monkeypatch, state["retry_after_at"])
        await svc._run_due_syncs()
        assert len(svc.client.calls) > calls_before
        updated = await db.get_tg_chat_sync_state(CHAT)
        assert updated["completeness"] == pd.COMPLETENESS_FULL
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_completed_full_sync_keeps_reconcile_cadence(
        tmp_path, monkeypatch):
    """ID52-02 positive guard: a completed full sync is not re-run early."""
    db = await _db(tmp_path, "full-cadence.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        page = SimpleNamespace(
            count=1, participants=[_participant(ALICE, types)],
            users=[_user(ALICE, "alice")])
        svc = _supergroup_svc(db, tmp_path, [lambda r: page],
                              name="full-cadence")
        svc._startup_reconcile_done = True
        start = 1_000_000
        await db.upsert_tg_chat_sync_state(
            CHAT, last_sync_at=start, retry_after_at=0,
            completeness=pd.COMPLETENESS_FULL)
        _freeze_mt_time(monkeypatch, start + 60)
        await svc._run_due_syncs()
        assert svc.client.calls == []
        _freeze_mt_time(monkeypatch, start + svc.config.reconcile_seconds + 1)
        await svc._run_due_syncs()
        assert svc.client.calls
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_stored_partial_honors_retry_deadline(tmp_path, monkeypatch):
    """ID52-02: a stored partial waits for its own deadline, then retries."""
    db = await _db(tmp_path, "stored-partial.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        page = SimpleNamespace(
            count=1, participants=[_participant(ALICE, types)],
            users=[_user(ALICE, "alice")])
        svc = _supergroup_svc(db, tmp_path, [lambda r: page],
                              name="stored-partial")
        svc._startup_reconcile_done = True
        start = 2_000_000
        await db.upsert_tg_chat_sync_state(
            CHAT, last_sync_at=start, retry_after_at=start + 300,
            completeness=pd.COMPLETENESS_PARTIAL)
        _freeze_mt_time(monkeypatch, start + 299)
        await svc._run_due_syncs()
        assert svc.client.calls == []
        _freeze_mt_time(monkeypatch, start + 300)
        await svc._run_due_syncs()
        assert svc.client.calls
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_partial_authority_never_demotes_admin(tmp_path):
    """ID52-03 positive guard: partial omission is below the demotion bar."""
    db = await _db(tmp_path, "partial-authority.db")
    try:
        await _seed_admin(db)
        await db.upsert_tg_membership(
            CHAT, ALICE, status="member", is_member=True,
            source="mtproto_partial_sync")
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == "administrator" and row["is_member"] == 1
        assert "can_restrict_members" in row["rights_json"]
    finally:
        await db.close()


def _addressed_result(types, uid, *, cls="ChannelParticipant",
                      username=None, admin_rights=None):
    participant = _participant(uid, types, cls=cls)
    if admin_rights is not None:
        participant.admin_rights = admin_rights
    return SimpleNamespace(participant=participant,
                           users=[_user(uid, username)])


@pytest.mark.asyncio
async def test_addressed_demotion_left_rejoin_reconciles_registry(
        tmp_path, monkeypatch):
    """ID52-03: a verified addressed fact updates canonical membership."""
    db = await _db(tmp_path, "addressed-transitions.db")
    try:
        await _seed_admin(db)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        member = _addressed_result(types, ALICE, username="alice")

        class UserNotParticipantError(Exception):
            pass

        def absent(_request):
            raise UserNotParticipantError()

        svc = _supergroup_svc(
            db, tmp_path, [lambda r: member, absent, lambda r: member],
            name="addressed-transitions")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)

        fact = await directory._membership_for(CHAT, ALICE)
        assert fact["verified"] is True and fact["status"] == pd.STATUS_MEMBER
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == pd.STATUS_MEMBER and row["is_member"] == 1
        assert row["rights_json"] == ""
        assert row["source"] == pd.SOURCE_MT_CALL
        roster = await addr.known_participants(CHAT, db=db)
        assert next(c for c in roster
                    if c.user_id == ALICE).membership_status == pd.STATUS_MEMBER

        fact = await directory._membership_for(CHAT, ALICE)
        assert fact["status"] == pd.STATUS_LEFT and fact["is_member"] is False
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == pd.STATUS_LEFT and row["is_member"] == 0
        assert row["rights_json"] == ""
        roster = await addr.known_participants(CHAT, db=db)
        assert next(c for c in roster
                    if c.user_id == ALICE).membership_status == pd.STATUS_LEFT

        fact = await directory._membership_for(CHAT, ALICE)
        assert fact["status"] == pd.STATUS_MEMBER
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == pd.STATUS_MEMBER and row["is_member"] == 1
        roster = await addr.known_participants(CHAT, db=db)
        assert next(c for c in roster
                    if c.user_id == ALICE).membership_status == pd.STATUS_MEMBER
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_addressed_rights_are_replaced_and_cleared(tmp_path, monkeypatch):
    """ID52-03: addressed rights replace a stale snapshot and clear on demotion."""
    db = await _db(tmp_path, "addressed-rights.db")
    try:
        await _seed_admin(db)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        admin = _addressed_result(
            types, ALICE, cls="ChannelParticipantAdmin", username="alice",
            admin_rights=SimpleNamespace(can_restrict_members=True,
                                         can_delete_messages=False))
        member = _addressed_result(types, ALICE, username="alice")
        svc = _supergroup_svc(db, tmp_path, [lambda r: admin,
                                             lambda r: member],
                              name="addressed-rights")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)

        await directory._membership_for(CHAT, ALICE)
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == pd.STATUS_ADMINISTRATOR
        assert "admin_can_restrict_members" in row["rights_json"]
        assert '"admin_can_delete_messages": false' in row["rights_json"]

        await directory._membership_for(CHAT, ALICE)
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == pd.STATUS_MEMBER and row["is_member"] == 1
        assert row["rights_json"] == ""
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_addressed_unavailable_does_not_mark_left(tmp_path, monkeypatch):
    """ID52-03: unknown/unavailable source is not an absence proof."""
    db = await _db(tmp_path, "addressed-unavailable.db")
    try:
        await _seed_admin(db)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)

        def broken(_request):
            raise ConnectionError("isolated MTProto interruption")

        svc = _supergroup_svc(db, tmp_path, [broken],
                              name="addressed-unavailable")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        fact = await directory._membership_for(CHAT, ALICE)
        assert fact is not None and fact["verified"] is False
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == "administrator" and row["is_member"] == 1
        assert "can_restrict_members" in row["rights_json"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_addressed_basic_group_empty_is_not_left(tmp_path, monkeypatch):
    """ID52-03: an empty/None basic-group vector is unavailable, not absence."""
    db = await _db(tmp_path, "addressed-basic-empty.db")
    try:
        await _seed_admin(db, chat=-123456)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        empty = SimpleNamespace(
            full_chat=SimpleNamespace(participants=SimpleNamespace(
                participants=[])), users=[])
        missing = SimpleNamespace(
            full_chat=SimpleNamespace(participants=None), users=[])
        svc = _supergroup_svc(
            db, tmp_path, [lambda r: empty, lambda r: missing],
            providers=(-123456,), name="addressed-basic-empty")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        for _ in range(2):
            fact = await directory._membership_for(-123456, ALICE)
            assert fact is not None and fact["verified"] is False
            row = await db.get_tg_membership(-123456, ALICE)
            assert row["status"] == "administrator" and row["is_member"] == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_addressed_basic_group_absent_member_is_left(tmp_path, monkeypatch):
    """ID52-03: a non-empty full basic list is authoritative for absence."""
    db = await _db(tmp_path, "addressed-basic-left.db")
    try:
        await _seed_admin(db, chat=-123456)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        without_alice = SimpleNamespace(
            full_chat=SimpleNamespace(participants=SimpleNamespace(
                participants=[_participant(BOB, types, cls="ChatParticipant")])),
            users=[_user(BOB, "bob")])
        with_alice = SimpleNamespace(
            full_chat=SimpleNamespace(participants=SimpleNamespace(
                participants=[_participant(ALICE, types, cls="ChatParticipant"),
                              _participant(BOB, types, cls="ChatParticipant")])),
            users=[_user(ALICE, "alice"), _user(BOB, "bob")])
        svc = _supergroup_svc(
            db, tmp_path, [lambda r: without_alice, lambda r: with_alice],
            providers=(-123456,), name="addressed-basic-left")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)

        fact = await directory._membership_for(-123456, ALICE)
        assert fact["status"] == pd.STATUS_LEFT and fact["is_member"] is False
        row = await db.get_tg_membership(-123456, ALICE)
        assert row["status"] == pd.STATUS_LEFT and row["is_member"] == 0
        assert row["rights_json"] == ""

        fact = await directory._membership_for(-123456, ALICE)
        assert fact["status"] == pd.STATUS_MEMBER and fact["is_member"] is True
        row = await db.get_tg_membership(-123456, ALICE)
        assert row["status"] == pd.STATUS_MEMBER and row["is_member"] == 1
    finally:
        await db.close()


# ── R61: auth interruption, formal left, stale-snapshot race, rights ────────
def _auth_failure(fake):
    def fail(_request):
        raise fake.errors.AuthKeyUnregisteredError()

    return fail


@pytest.mark.asyncio
async def test_auth_interruption_after_pages_persists_fragments_and_state(
        tmp_path, monkeypatch):
    """ID52-01 auth exit: fetch progress and incomplete state survive."""
    db = await _db(tmp_path, "auth-pages.db")
    try:
        await _seed_admin(db)
        await db.upsert_tg_chat_sync_state(
            CHAT, completeness=pd.COMPLETENESS_FULL, telegram_count=1,
            known_count=1, last_sync_at=int(time.time()), retry_after_at=0)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        first = SimpleNamespace(
            count=4, participants=[_participant(BOB, types)],
            users=[_user(BOB, "bob")])
        second = SimpleNamespace(
            count=4, participants=[_participant(5007, types)],
            users=[_user(5007, "fixture_bot")])
        svc = _supergroup_svc(
            db, tmp_path,
            [lambda r: first, lambda r: second, _auth_failure(fake)],
            name="auth-pages")
        with pytest.raises(MtprotoUnavailable):
            await svc.sync_chat(CHAT, reason="manual")
        assert (await db.get_tg_membership(CHAT, BOB))["is_member"] == 1
        assert (await db.get_tg_membership(CHAT, 5007))["is_member"] == 1
        alice = await db.get_tg_membership(CHAT, ALICE)
        assert alice["status"] == "administrator" and alice["is_member"] == 1
        state = await db.get_tg_chat_sync_state(CHAT)
        assert state["completeness"] == pd.COMPLETENESS_PARTIAL
        assert state["reason"] == "session_invalid"
        assert state["telegram_count"] == 4
        assert state["retry_after_at"] > 0
        # Access hashes were invalidated with the revoked session.
        assert state["peer_json"] == ""
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_auth_interruption_basic_group_marks_incomplete_state(
        tmp_path, monkeypatch):
    """ID52-01 auth exit: an old full basic state cannot mask the failure."""
    db = await _db(tmp_path, "auth-basic.db")
    try:
        chat = -123456
        await _seed_admin(db, chat=chat)
        await db.upsert_tg_chat_sync_state(
            chat, completeness=pd.COMPLETENESS_FULL, telegram_count=1,
            known_count=1, last_sync_at=int(time.time()), retry_after_at=0)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        svc = _supergroup_svc(
            db, tmp_path, [_auth_failure(fake)], providers=(chat,),
            name="auth-basic")
        with pytest.raises(MtprotoUnavailable):
            await svc.sync_chat(chat, reason="manual")
        state = await db.get_tg_chat_sync_state(chat)
        assert state["completeness"] == pd.COMPLETENESS_ERROR
        assert state["reason"] == "session_invalid"
        assert state["retry_after_at"] > 0
        row = await db.get_tg_membership(chat, ALICE)
        assert row["status"] == "administrator" and row["is_member"] == 1
    finally:
        await db.close()


@pytest.mark.parametrize("cls_name,attrs,expected", [
    ("ChannelParticipant", {}, pd.STATUS_MEMBER),
    ("ChannelParticipantSelf", {}, pd.STATUS_MEMBER),
    ("ChannelParticipantCreator", {}, pd.STATUS_CREATOR),
    ("ChannelParticipantAdmin", {}, pd.STATUS_ADMINISTRATOR),
    ("ChannelParticipantBanned", {"left": True}, pd.STATUS_LEFT),
    ("ChannelParticipantBanned", {"kicked": True}, pd.STATUS_KICKED),
    ("ChannelParticipantBanned", {}, pd.STATUS_RESTRICTED),
    ("ChannelParticipantLeft", {}, pd.STATUS_LEFT),
    ("ChatParticipant", {}, pd.STATUS_MEMBER),
    ("ChatParticipantCreator", {}, pd.STATUS_CREATOR),
    ("ChatParticipantAdmin", {}, pd.STATUS_ADMINISTRATOR),
])
def test_participant_status_covers_formal_telegram_variants(
        cls_name, attrs, expected):
    fake = _telethon_namespace()
    types = fake.tl.types
    participant = getattr(types, cls_name)()
    participant.user_id = ALICE
    for key, value in attrs.items():
        setattr(participant, key, value)
    assert mtmod._participant_status(participant, types) == expected


def test_unknown_or_missing_participant_is_not_member():
    fake = _telethon_namespace()
    types = fake.tl.types
    assert mtmod._participant_status(None, types) == pd.STATUS_UNKNOWN
    assert mtmod._participant_status(
        SimpleNamespace(user_id=ALICE), types) == pd.STATUS_UNKNOWN


@pytest.mark.asyncio
async def test_formal_channel_participant_left_is_absent_for_public_readers(
        tmp_path, monkeypatch):
    """ID52-03: real ChannelParticipantLeft must not become member."""
    db = await _db(tmp_path, "left-constructor.db")
    try:
        await _seed_admin(db)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        left = types.ChannelParticipantLeft()
        left.peer = SimpleNamespace(user_id=ALICE)
        result = SimpleNamespace(participant=left, users=[_user(ALICE, "alice")])
        svc = _supergroup_svc(db, tmp_path, [lambda r: result],
                              name="left-constructor")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        fact = await directory._membership_for(CHAT, ALICE)
        assert fact["verified"] is True and fact["status"] == pd.STATUS_LEFT
        assert fact["is_member"] is False
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == pd.STATUS_LEFT and row["is_member"] == 0
        assert row["rights_json"] == ""
        present = await db.list_tg_identity_members(CHAT)
        assert ALICE not in {r["user_id"] for r in present}
        roster = await addr.known_participants(CHAT, db=db)
        assert next(c for c in roster
                    if c.user_id == ALICE).membership_status == pd.STATUS_LEFT
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_missing_or_unknown_participant_is_unverified(tmp_path, monkeypatch):
    """ID52-03: malformed/unknown results are unavailable, not present."""
    db = await _db(tmp_path, "unknown-constructor.db")
    try:
        await _seed_admin(db)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        missing = SimpleNamespace(participant=None, users=[_user(ALICE, "alice")])
        unknown = SimpleNamespace(
            participant=SimpleNamespace(user_id=ALICE),
            users=[_user(ALICE, "alice")])
        svc = _supergroup_svc(
            db, tmp_path, [lambda r: missing, lambda r: unknown],
            name="unknown-constructor")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        for _ in range(2):
            fact = await directory._membership_for(CHAT, ALICE)
            assert fact is not None and fact["verified"] is False
            row = await db.get_tg_membership(CHAT, ALICE)
            assert row["status"] == "administrator" and row["is_member"] == 1
            assert "can_restrict_members" in row["rights_json"]
    finally:
        await db.close()


class _DelayedParticipantClient(_FakeMtClient):
    def __init__(self, started, release, result):
        super().__init__([])
        self.started = started
        self.release = release
        self.result = result

    async def __call__(self, request):
        self.calls.append(request)
        self.started.set()
        await self.release.wait()
        return self.result


async def _run_delayed_race(db, observer_db, tmp_path, name):
    import services.database as dbmod
    fake = _telethon_namespace()
    import services.mtproto_identity as _mt

    original = _mt._import_telethon
    _mt._import_telethon = lambda: fake
    try:
        with patch.object(dbmod.time, "time", return_value=100):
            await _seed_admin(db, now=100)
        started = asyncio.Event()
        release = asyncio.Event()
        result = SimpleNamespace(
            participant=_participant(ALICE, fake.tl.types),
            users=[_user(ALICE, "alice")])
        svc = _supergroup_svc(db, tmp_path, [], name=name)
        svc.client = _DelayedParticipantClient(started, release, result)
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        observer = pd.ParticipantDirectory(observer_db)
        task = asyncio.create_task(directory._membership_for(CHAT, ALICE))
        await started.wait()
        event_member = _member(ALICE, "alice", status="administrator")
        event_member.can_restrict_members = True
        with patch.object(dbmod.time, "time", return_value=200):
            await observer.observe_chat_member(
                SimpleNamespace(chat=SimpleNamespace(id=CHAT),
                                new_chat_member=event_member))
        newer = await observer_db.get_tg_membership(CHAT, ALICE)
        assert newer["status"] == "administrator"
        assert "can_restrict_members" in newer["rights_json"]
        with patch.object(dbmod.time, "time", return_value=201):
            release.set()
            returned = await task
        final = await db.get_tg_membership(CHAT, ALICE)
        assert final["status"] == "administrator"
        assert final["rights_json"] == newer["rights_json"]
        assert final["source"] == "bot_api_event"
        assert returned["status"] == "administrator"
    finally:
        _mt._import_telethon = original


@pytest.mark.asyncio
async def test_delayed_addressed_snapshot_does_not_overwrite_newer_admin(
        tmp_path, monkeypatch):
    """ID52-03 race: an older in-flight snapshot yields to a newer event."""
    db = await _db(tmp_path, "race-local.db")
    try:
        await _run_delayed_race(db, db, tmp_path, "race-local")
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_cross_instance_delayed_addressed_does_not_overwrite_newer_admin(
        tmp_path, monkeypatch):
    """ID52-03 race: the guard is DB-backed, not a process-local lock."""
    path = tmp_path / "race-shared.db"
    db = await _db(tmp_path, "race-shared.db")
    other = DatabaseService(str(path))
    await other.initialize()
    try:
        await _run_delayed_race(db, other, tmp_path, "race-shared")
    finally:
        await other.close()
        await db.close()


@pytest.mark.asyncio
async def test_addressed_basic_admin_without_rights_clears_old_permissions(
        tmp_path, monkeypatch):
    """ID52-03: fresh admin provenance must not attest unsupplied rights."""
    db = await _db(tmp_path, "admin-no-rights.db")
    try:
        chat = -123456
        await _seed_admin(db, chat=chat)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        types = fake.tl.types
        participant = _participant(ALICE, types, cls="ChatParticipantAdmin")
        result = SimpleNamespace(
            full_chat=SimpleNamespace(participants=SimpleNamespace(
                participants=[participant])),
            users=[_user(ALICE, "alice")])
        svc = _supergroup_svc(
            db, tmp_path, [lambda r: result], providers=(chat,),
            name="admin-no-rights")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        fact = await directory._membership_for(chat, ALICE)
        assert fact["status"] == pd.STATUS_ADMINISTRATOR
        assert fact["rights"] == ""
        row = await db.get_tg_membership(chat, ALICE)
        assert row["status"] == pd.STATUS_ADMINISTRATOR and row["is_member"] == 1
        assert row["rights_json"] == ""
        assert row["source"] == pd.SOURCE_MT_CALL
    finally:
        await db.close()


# ── R67: atomic membership CAS generation (cross-connection) ────────────────
async def _open_two(tmp_path, name):
    path = tmp_path / name
    db = DatabaseService(str(path))
    await db.initialize()
    other = DatabaseService(str(path))
    await other.initialize()
    return db, other


async def _observe_event(db, status, rights, ts, user_id=ALICE):
    import services.database as dbmod

    member = _member(user_id, f"u{user_id}", status=status,
                     is_member=status not in ("left", "kicked"))
    if rights is not None and status == "administrator":
        member.can_restrict_members = rights
    with patch.object(dbmod.time, "time", return_value=ts):
        await pd.ParticipantDirectory(db).observe_chat_member(
            SimpleNamespace(chat=SimpleNamespace(id=CHAT),
                            new_chat_member=member))


def _task_name_chain(task):
    coro = task.get_coro()
    names = []
    while coro is not None:
        code = getattr(coro, "cr_code", None)
        if code is not None:
            names.append(code.co_name)
        coro = getattr(coro, "cr_await", None)
    return names


async def _wait_for_membership_persist(task):
    for _ in range(4000):
        if task.done():
            raise AssertionError("lookup ended before the persist scheduling point")
        names = _task_name_chain(task)
        if "persist_membership" in names and "_wrapped" in names:
            return names
        await asyncio.sleep(0)
    raise AssertionError("persist scheduling point was not reached")


async def _run_toctou(tmp_path, change):
    db, other = await _open_two(tmp_path, f"r67-toctou-{change}.db")
    task = None
    held = False
    original = None
    try:
        if change == "rights":
            await _observe_event(db, "administrator", True, 100)
        else:
            await _observe_event(db, "member", None, 100)
        fake = _telethon_namespace()
        import services.mtproto_identity as _mt
        original = _mt._import_telethon
        _mt._import_telethon = lambda: fake
        cls = "ChannelParticipantAdmin" if change == "rights" else "ChannelParticipant"
        participant = _participant(ALICE, fake.tl.types, cls=cls)
        if change == "rights":
            participant.admin_rights = SimpleNamespace(restrict_members=True)
        result = SimpleNamespace(participant=participant, users=[])
        svc = _supergroup_svc(db, tmp_path, [lambda r: result],
                              name=f"r67-toctou-{change}")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        await db._lock.acquire()
        held = True
        task = asyncio.create_task(directory._membership_for(CHAT, ALICE))
        chain = await asyncio.wait_for(_wait_for_membership_persist(task), 10)
        if change == "left":
            await _observe_event(other, "left", None, 200)
        elif change == "rights":
            await _observe_event(other, "administrator", False, 200)
        else:
            await _observe_event(other, "administrator", True, 200)
        newer = await other.get_tg_membership(CHAT, ALICE)
        db._lock.release()
        held = False
        returned = await asyncio.wait_for(task, 10)
        final = await db.get_tg_membership(CHAT, ALICE)
        present = await db.list_tg_identity_members(CHAT)
        assert "persist_membership" in chain
        assert final["status"] == newer["status"]
        assert final["rights_json"] == newer["rights_json"]
        assert final["source"] == newer["source"]
        assert returned["status"] == newer["status"]
        if change == "left":
            assert final["is_member"] == 0
            assert ALICE not in {r["user_id"] for r in present}
        else:
            assert final["status"] == "administrator"
            assert final["rights_json"] == newer["rights_json"]
    finally:
        if original is not None:
            import services.mtproto_identity as _mt
            _mt._import_telethon = original
        if held:
            db._lock.release()
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await other.close()
        await db.close()


@pytest.mark.asyncio
async def test_toctou_second_read_to_write_gap_preserves_promotion(tmp_path):
    await _run_toctou(tmp_path, "promotion")


@pytest.mark.asyncio
async def test_toctou_second_read_to_write_gap_preserves_rights(tmp_path):
    await _run_toctou(tmp_path, "rights")


@pytest.mark.asyncio
async def test_toctou_second_read_to_write_gap_preserves_left(tmp_path):
    await _run_toctou(tmp_path, "left")


@pytest.mark.asyncio
async def test_same_second_aba_generation_detects_intervening_writes(
        tmp_path, monkeypatch):
    db, other = await _open_two(tmp_path, "r67-aba.db")
    task = None
    try:
        await _observe_event(db, "administrator", True, 100)
        baseline = await db.get_tg_membership(CHAT, ALICE)
        started = asyncio.Event()
        release = asyncio.Event()
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        result = SimpleNamespace(
            participant=_participant(ALICE, fake.tl.types), users=[])
        svc = _supergroup_svc(db, tmp_path, [], name="r67-aba")
        svc.client = _DelayedParticipantClient(started, release, result)
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        task = asyncio.create_task(directory._membership_for(CHAT, ALICE))
        await asyncio.wait_for(started.wait(), 10)
        # Two committed writes within the same second, ending at the exact
        # baseline content: only a mutation-sensitive version can see them.
        await _observe_event(other, "member", None, 100)
        await _observe_event(other, "administrator", True, 100)
        restored = await db.get_tg_membership(CHAT, ALICE)
        assert restored["status"] == "administrator"
        assert int(restored["generation"]) >= int(baseline["generation"]) + 2
        assert pd._membership_version(restored) != \
            pd._membership_version(baseline)
        release.set()
        returned = await asyncio.wait_for(task, 10)
        final = await db.get_tg_membership(CHAT, ALICE)
        assert final["status"] == "administrator"
        assert final["rights_json"] == restored["rights_json"]
        assert final["source"] == "bot_api_event"
        assert returned["status"] == "administrator"
    finally:
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await other.close()
        await db.close()


@pytest.mark.asyncio
async def test_toctou_absent_row_insertion_race_preserves_newer_admin(tmp_path):
    db, other = await _open_two(tmp_path, "r67-insert-race.db")
    task = None
    held = False
    original = None
    try:
        fake = _telethon_namespace()
        import services.mtproto_identity as _mt
        original = _mt._import_telethon
        _mt._import_telethon = lambda: fake
        result = SimpleNamespace(
            participant=_participant(ALICE, fake.tl.types), users=[])
        svc = _supergroup_svc(db, tmp_path, [lambda r: result],
                              name="r67-insert-race")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        await db._lock.acquire()
        held = True
        task = asyncio.create_task(directory._membership_for(CHAT, ALICE))
        await asyncio.wait_for(_wait_for_membership_persist(task), 10)
        await _observe_event(other, "administrator", True, 200)
        newer = await other.get_tg_membership(CHAT, ALICE)
        assert newer["status"] == "administrator"
        db._lock.release()
        held = False
        returned = await asyncio.wait_for(task, 10)
        final = await db.get_tg_membership(CHAT, ALICE)
        assert final["status"] == "administrator"
        assert final["rights_json"] == newer["rights_json"]
        assert final["source"] == "bot_api_event"
        assert final["generation"] == newer["generation"]
        assert returned["status"] == "administrator"
    finally:
        if original is not None:
            import services.mtproto_identity as _mt
            _mt._import_telethon = original
        if held:
            db._lock.release()
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await other.close()
        await db.close()


@pytest.mark.asyncio
async def test_membership_generation_cas_contract(tmp_path):
    db = await _db(tmp_path, "r67-cas.db")
    try:
        await db.upsert_tg_membership(
            CHAT, ALICE, status="member", is_member=True, source="test")
        row = await db.get_tg_membership(CHAT, ALICE)
        gen = int(row["generation"])
        assert gen == 1
        await db.upsert_tg_membership(
            CHAT, ALICE, status="member", is_member=True,
            source="mtproto_partial_sync")
        row = await db.get_tg_membership(CHAT, ALICE)
        assert int(row["generation"]) == gen + 1
        current = int(row["generation"])
        applied = await db.upsert_tg_membership(
            CHAT, ALICE, status="administrator", is_member=True,
            rights_json='{"can_restrict_members": true}',
            source="bot_api_event", expected_generation=current)
        assert applied is True
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == "administrator"
        assert int(row["generation"]) == current + 1
        rejected = await db.upsert_tg_membership(
            CHAT, ALICE, status="member", is_member=True,
            source="mtproto_addressed", authority=100,
            expected_generation=current)
        assert rejected is False
        row = await db.get_tg_membership(CHAT, ALICE)
        assert row["status"] == "administrator"
        assert int(row["generation"]) == current + 1
        assert await db.upsert_tg_membership(
            CHAT, ALICE, status="member", expected_absent=True) is False
        assert await db.upsert_tg_membership(
            CHAT, BOB, status="member", is_member=True, source="test",
            expected_absent=True) is True
        assert (await db.get_tg_membership(CHAT, BOB))["generation"] == 1
        assert await db.upsert_tg_membership(
            CHAT, BOB, status="member", expected_absent=True) is False
        assert await db.upsert_tg_membership(
            CHAT, 5008, status="member", expected_generation=0) is False
        before = int((await db.get_tg_membership(CHAT, BOB))["generation"])
        await db.mark_tg_memberships_absent(
            CHAT, {ALICE}, source="mtproto_full_sync")
        bob = await db.get_tg_membership(CHAT, BOB)
        assert bob["status"] == "left"
        assert int(bob["generation"]) == before + 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_membership_cas_is_atomic_across_two_connections(tmp_path):
    db, other = await _open_two(tmp_path, "r67-cas-two.db")
    try:
        await db.upsert_tg_membership(
            CHAT, ALICE, status="member", is_member=True, source="test")
        gen = int((await db.get_tg_membership(CHAT, ALICE))["generation"])
        results = await asyncio.gather(
            db.upsert_tg_membership(
                CHAT, ALICE, status="administrator", is_member=True,
                rights_json='{"can_restrict_members": true}',
                source="bot_api_event", expected_generation=gen),
            other.upsert_tg_membership(
                CHAT, ALICE, status="left", is_member=False,
                source="bot_api_event", expected_generation=gen),
            return_exceptions=True)
        assert not any(isinstance(r, Exception) for r in results)
        assert sum(1 for r in results if r is True) == 1
        assert sum(1 for r in results if r is False) == 1
        final = await db.get_tg_membership(CHAT, ALICE)
        assert int(final["generation"]) == gen + 1
    finally:
        await other.close()
        await db.close()


@pytest.mark.asyncio
async def test_membership_generation_is_scoped_per_chat_and_user(tmp_path):
    db = await _db(tmp_path, "r67-scope.db")
    other_chat = -1009999999999
    try:
        await db.upsert_tg_membership(
            CHAT, ALICE, status="member", is_member=True, source="test")
        await db.upsert_tg_membership(
            CHAT, BOB, status="member", is_member=True, source="test")
        await db.upsert_tg_membership(
            other_chat, ALICE, status="member", is_member=True, source="test")
        bob_gen = int((await db.get_tg_membership(CHAT, BOB))["generation"])
        other_gen = int((await db.get_tg_membership(
            other_chat, ALICE))["generation"])
        await db.upsert_tg_membership(
            CHAT, ALICE, status="member", is_member=True,
            source="mtproto_partial_sync")
        assert int((await db.get_tg_membership(
            CHAT, BOB))["generation"]) == bob_gen
        assert int((await db.get_tg_membership(
            other_chat, ALICE))["generation"]) == other_gen
        assert await db.upsert_tg_membership(
            CHAT, BOB, status="administrator", is_member=True,
            source="bot_api_event", expected_generation=bob_gen) is True
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_membership_generation_migration_both_init_paths(tmp_path):
    import aiosqlite

    old_sql = (
        "CREATE TABLE tg_chat_membership ("
        "chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
        "status TEXT NOT NULL DEFAULT 'unknown', is_member INTEGER, "
        "rights_json TEXT NOT NULL DEFAULT '', "
        "source TEXT NOT NULL DEFAULT '', confidence REAL NOT NULL DEFAULT 0, "
        "authority INTEGER NOT NULL DEFAULT 0, "
        "updated_at INTEGER NOT NULL DEFAULT 0, "
        "PRIMARY KEY (chat_id, user_id))")
    existing = tmp_path / "r67-old-existing.db"
    conn = await aiosqlite.connect(str(existing))
    try:
        await conn.execute(old_sql)
        await conn.execute(
            "INSERT INTO tg_chat_membership "
            "(chat_id, user_id, status, is_member, authority) "
            "VALUES (?, ?, 'member', 1, 90)", (CHAT, ALICE))
        await conn.execute("PRAGMA user_version=63")
        await conn.commit()
    finally:
        await conn.close()
    db = DatabaseService(str(existing))
    await db.initialize_existing()
    try:
        cursor = await db.db.execute("PRAGMA table_info(tg_chat_membership)")
        columns = {str(row[1]) for row in await cursor.fetchall()}
        assert "generation" in columns
        assert (await db.get_tg_membership(CHAT, ALICE))["generation"] == 0
        # An old row's default 0 is a usable CAS baseline.
        assert await db.upsert_tg_membership(
            CHAT, ALICE, status="administrator", is_member=True,
            source="bot_api_event", expected_generation=0) is True
        assert (await db.get_tg_membership(CHAT, ALICE))["generation"] == 1
        cursor = await db.db.execute("PRAGMA user_version")
        assert int((await cursor.fetchone())[0]) == 63
        await db._ensure_tg_membership_generation()
    finally:
        await db.close()

    old_fresh = tmp_path / "r67-old-initialize.db"
    conn = await aiosqlite.connect(str(old_fresh))
    try:
        await conn.execute(old_sql)
        await conn.commit()
    finally:
        await conn.close()
    db = DatabaseService(str(old_fresh))
    await db.initialize()
    try:
        cursor = await db.db.execute("PRAGMA table_info(tg_chat_membership)")
        columns = {str(row[1]) for row in await cursor.fetchall()}
        assert "generation" in columns
    finally:
        await db.close()

    fresh = await _db(tmp_path, "r67-fresh.db")
    try:
        cursor = await fresh.db.execute(
            "PRAGMA table_info(tg_chat_membership)")
        columns = {str(row[1]) for row in await cursor.fetchall()}
        assert "generation" in columns
    finally:
        await fresh.close()


# ── R72: storage failure is not a CAS loss and cannot certify stale cache ───
@pytest.mark.parametrize("old_status", ["left", "administrator"])
@pytest.mark.asyncio
async def test_storage_error_does_not_certify_stale_row(
        tmp_path, monkeypatch, old_status):
    db, other = await _open_two(tmp_path, f"r72-busy-{old_status}.db")
    try:
        if old_status == "administrator":
            await _observe_event(db, "administrator", True, 100)
        else:
            await _observe_event(db, "left", None, 100)
        baseline = await db.get_tg_membership(CHAT, ALICE)
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        result = SimpleNamespace(
            participant=_participant(ALICE, fake.tl.types), users=[])
        svc = _supergroup_svc(
            db, tmp_path,
            [lambda r: result, lambda r: result],
            name=f"r72-busy-{old_status}")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        # A real independent writer reservation, with no membership change.
        # The production busy_timeout (5000 ms) is left untouched.
        await other.db.execute("BEGIN IMMEDIATE")
        returned = await asyncio.wait_for(
            directory._membership_for(CHAT, ALICE), 15)
        stored = await db.get_tg_membership(CHAT, ALICE)
        # The live MTProto member fact may be used, but the unchanged cached
        # row must not be certified as a winning verified fact.
        assert returned["status"] == "member"
        assert returned["verified"] is True
        assert returned.get("persisted") is False
        assert not (returned["status"] == old_status
                    and returned["verified"])
        assert stored["status"] == old_status
        assert stored["generation"] == baseline["generation"]
        assert db.db.in_transaction is False
        await other.db.rollback()
        recovered = await asyncio.wait_for(
            directory._membership_for(CHAT, ALICE), 15)
        row = await db.get_tg_membership(CHAT, ALICE)
        assert recovered["status"] == "member" and recovered["verified"]
        assert row["status"] == "member"
        assert row["generation"] == baseline["generation"] + 1
    finally:
        if other.db.in_transaction:
            await other.db.rollback()
        if db.db.in_transaction:
            await db.db.rollback()
        await other.close()
        await db.close()


@pytest.mark.asyncio
async def test_storage_error_missing_row_does_not_invent_absence(
        tmp_path, monkeypatch):
    db, other = await _open_two(tmp_path, "r72-busy-missing.db")
    try:
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        result = SimpleNamespace(
            participant=_participant(ALICE, fake.tl.types), users=[])
        svc = _supergroup_svc(
            db, tmp_path, [lambda r: result, lambda r: result],
            name="r72-busy-missing")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        await other.db.execute("BEGIN IMMEDIATE")
        returned = await asyncio.wait_for(
            directory._membership_for(CHAT, ALICE), 15)
        assert returned["status"] == "member"
        assert returned["verified"] is True
        assert returned.get("persisted") is False
        assert await db.get_tg_membership(CHAT, ALICE) is None
        assert db.db.in_transaction is False
        await other.db.rollback()
        recovered = await asyncio.wait_for(
            directory._membership_for(CHAT, ALICE), 15)
        row = await db.get_tg_membership(CHAT, ALICE)
        assert recovered["status"] == "member" and recovered["verified"]
        assert row["status"] == "member" and row["generation"] == 1
    finally:
        if other.db.in_transaction:
            await other.db.rollback()
        if db.db.in_transaction:
            await db.db.rollback()
        await other.close()
        await db.close()


@pytest.mark.asyncio
async def test_non_cas_persist_membership_error_remains_fail_open(tmp_path):
    db, other = await _open_two(tmp_path, "r72-busy-noncas.db")
    try:
        await other.db.execute("BEGIN IMMEDIATE")
        result = await asyncio.wait_for(pd.persist_membership(
            db, CHAT, {"id": ALICE}, status="member", is_member=True,
            source="test"), 15)
        assert result is False
        assert db.db.in_transaction is False
        await other.db.rollback()
        retried = await pd.persist_membership(
            db, CHAT, {"id": ALICE}, status="member", is_member=True,
            source="test")
        assert retried is True
        assert (await db.get_tg_membership(CHAT, ALICE))["generation"] == 1
    finally:
        if other.db.in_transaction:
            await other.db.rollback()
        if db.db.in_transaction:
            await db.db.rollback()
        await other.close()
        await db.close()


@pytest.mark.asyncio
async def test_storage_error_resolver_does_not_report_not_member(
        tmp_path, monkeypatch):
    db, other = await _open_two(tmp_path, "r72-busy-resolver.db")
    try:
        await pd.ParticipantDirectory(db).observe_chat_member(SimpleNamespace(
            chat=SimpleNamespace(id=CHAT),
            new_chat_member=_member(ALICE, "alice", "Alice", status="left",
                                    is_member=False)))
        fake = _telethon_namespace()
        monkeypatch.setattr(
            "services.mtproto_identity._import_telethon", lambda: fake)
        result = SimpleNamespace(
            participant=_participant(ALICE, fake.tl.types), users=[])
        svc = _supergroup_svc(
            db, tmp_path, [lambda r: result], name="r72-busy-resolver")
        directory = pd.ParticipantDirectory(
            db, bot=_BrokenMemberBot(), mtproto=svc)
        await other.db.execute("BEGIN IMMEDIATE")
        actual = await asyncio.wait_for(
            directory.resolve_display_name("Alice", CHAT), 15)
        assert actual.status != pd.NOT_MEMBER
        await other.db.rollback()
    finally:
        if other.db.in_transaction:
            await other.db.rollback()
        if db.db.in_transaction:
            await db.db.rollback()
        await other.close()
        await db.close()


# ── MODERATION identity is_bot: aiogram Bot-context regression ─────────────
# Live 2.58.334 acceptance found real humans stored with is_bot=1 from the
# ``message_author`` observer.  aiogram binds the running Bot to every
# TelegramObject as ``.bot`` (BotContextController), and user_facts used that
# attribute as a Telethon-style bot flag: inside the Dispatcher a human then
# looked like a bot.  These tests exercise the real aiogram User object, the
# real observer and the real DatabaseService writer (no mock of the logic).
class _BoundBotController:
    """Stand-in for the aiogram Bot instance bound to TelegramObjects."""


def _aiogram_user(uid, *, is_bot, first="Пользователь", last="", username=""):
    from aiogram.types import User
    return User(
        id=int(uid), is_bot=bool(is_bot), first_name=first,
        last_name=last, username=(username or None))


def _bound(user):
    user._bot = _BoundBotController()
    return user


def _authored(message_id, user):
    return SimpleNamespace(
        message_id=int(message_id), chat=SimpleNamespace(id=CHAT),
        sender_chat=None, from_user=user)


@pytest.mark.asyncio
async def test_bound_aiogram_bot_context_does_not_flag_human(tmp_path):
    """A human User bound to the running Bot is still a human."""
    human = _bound(_aiogram_user(ALICE, is_bot=False, first="Алиса"))
    assert pd.user_facts(human)["is_bot"] is False
    bot = _bound(_aiogram_user(BOB, is_bot=True, first="Bot"))
    assert pd.user_facts(bot)["is_bot"] is True
    # Telethon's raw User has no is_bot and keeps its boolean bot flag.
    assert pd.user_facts(SimpleNamespace(id=ALICE, bot=False))["is_bot"] is False
    assert pd.user_facts(SimpleNamespace(id=BOB, bot=True))["is_bot"] is True


@pytest.mark.asyncio
async def test_message_author_corrects_wrong_bot_row_and_keeps_bot(tmp_path):
    db = await _db(tmp_path, "isbot-repair.db")
    try:
        # Pre-existing wrong row from the old bot-context defect.
        await db.upsert_tg_identity(
            ALICE, username="alice", first_name="Алиса", is_bot=True,
            source="message_author", confidence=0.95)
        await db.upsert_tg_identity(
            BOB, username="perm", first_name="Bot", is_bot=True,
            source="message_author", confidence=0.95)
        directory = pd.ParticipantDirectory(db)
        await directory.observe_message(_authored(
            1, _bound(_aiogram_user(ALICE, is_bot=False, first="Алиса",
                                    username="alice"))))
        human_row = await db.get_tg_identity(ALICE)
        assert human_row["is_bot"] == 0
        assert human_row["username"] == "alice"
        await directory.observe_message(_authored(
            2, _bound(_aiogram_user(BOB, is_bot=True, first="Bot",
                                    username="perm"))))
        assert (await db.get_tg_identity(BOB))["is_bot"] == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_lower_authority_cannot_flip_human_to_bot(tmp_path):
    """A stale/low-authority observation must not turn a human into a bot."""
    db = await _db(tmp_path, "isbot-authority.db")
    try:
        await db.upsert_tg_identity(
            ALICE, username="alice", is_bot=False,
            source="mtproto_full_sync", confidence=0.95)
        await db.upsert_tg_identity(
            ALICE, is_bot=True, source="message_author")
        row = await db.get_tg_identity(ALICE)
        assert row["is_bot"] == 0
        assert row["source"] == "mtproto_full_sync"
        # A partial sync is likewise below the full-sync authority bar.
        await db.upsert_tg_identity(
            ALICE, is_bot=True, source="mtproto_partial_sync")
        assert (await db.get_tg_identity(ALICE))["is_bot"] == 0
        # Equal/higher authority reconciles a previously wrong value.
        await db.upsert_tg_identity(
            ALICE, is_bot=True, source="bot_api_get_chat_member")
        assert (await db.get_tg_identity(ALICE))["is_bot"] == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_authoritative_human_sync_heals_high_authority_bot_row(tmp_path):
    """A verified human observation of the same authority repairs is_bot=1."""
    db = await _db(tmp_path, "isbot-heal-high.db")
    try:
        await db.upsert_tg_identity(
            ALICE, username="alice", is_bot=True,
            source="bot_api_get_chat_member", confidence=0.95)
        await db.upsert_tg_identity(
            ALICE, is_bot=False, source="bot_api_get_chat_member")
        assert (await db.get_tg_identity(ALICE))["is_bot"] == 0
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_existing_wrong_bot_row_self_heals_idempotently(tmp_path):
    """The repair preserves identity fields, username history and generation."""
    db = await _db(tmp_path, "isbot-heal.db")
    try:
        await db.upsert_tg_identity(
            ALICE, username="old_name", first_name="Алиса",
            source="test")
        await db.upsert_tg_identity(
            ALICE, username="alice", is_bot=True,
            source="message_author", confidence=0.95)
        await db.upsert_tg_membership(
            CHAT, ALICE, status="administrator", is_member=True,
            rights_json='{"can_restrict_members": true}',
            source="bot_api_event")
        membership_before = await db.get_tg_membership(CHAT, ALICE)
        directory = pd.ParticipantDirectory(db)
        message = _authored(
            1, _bound(_aiogram_user(ALICE, is_bot=False, first="Алиса",
                                    username="alice")))
        for _ in range(2):      # idempotent, no destructive reset
            await directory.observe_message(message)
            row = await db.get_tg_identity(ALICE)
            assert row["is_bot"] == 0
            assert row["username"] == "alice"
            assert row["first_name"] == "Алиса"
        history = await db.find_tg_identities_by_username_history("old_name")
        assert [r["user_id"] for r in history] == [ALICE]
        membership_after = await db.get_tg_membership(CHAT, ALICE)
        assert membership_after["status"] == "administrator"
        assert int(membership_after["generation"]) == \
            int(membership_before["generation"])
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_registry_roster_reports_human_and_bot_flags(tmp_path):
    """The registry consumer distinguishes real humans from known bots."""
    db = await _db(tmp_path, "isbot-roster.db")
    try:
        await db.upsert_tg_identity(
            ALICE, username="alice", first_name="Алиса", is_bot=False,
            source="mtproto_full_sync", confidence=0.95)
        await db.upsert_tg_membership(
            CHAT, ALICE, status="member", is_member=True,
            source="mtproto_full_sync")
        await db.upsert_tg_identity(
            BOB, username="perm", first_name="Bot", is_bot=True,
            source="mtproto_full_sync", confidence=0.95)
        await db.upsert_tg_membership(
            CHAT, BOB, status="member", is_member=True,
            source="mtproto_full_sync")
        roster = {
            c.user_id: c for c in await addr.known_participants(CHAT, db=db)}
        assert roster[ALICE].is_bot is False
        assert roster[BOB].is_bot is True
    finally:
        await db.close()
