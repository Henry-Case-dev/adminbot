"""MODERATION-ADMIN-RIGHTS-01 — moderation of administrators.

The fake Telegram below is an *independent* state machine: it enforces the real
member status transitions and reports the real ``ChatMemberAdministrator``
fields.  Product code, the durable grant/effect/directive stores, the vote
executor and the admin restoration runner are real.

Covered owner contract (2026-12-10 §19-24, §27):
* setting OFF keeps the old protection; ON needs real Telegram rights;
* chat owner / this bot are always protected;
* no cost/markup change for an admin target;
* rights stay until the approved effect, are snapshotted, and are restored
  after the restriction ends (including restart/extension/conflict/cancel);
* a technically impossible target is refused with the real reason;
* deleting an admin message does not demote the author.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
import pytest_asyncio

from aiogram.types import (
    ChatMemberAdministrator, ChatMemberBanned, ChatMemberLeft,
    ChatMemberMember, ChatMemberOwner, ChatMemberRestricted, ChatPermissions,
)

from services import action_grants as grants
from services import effect_authority
from services import managed_directives as md
from services import obligation_model as model
from services import shop_config
from services import shop_grants
from services import shop_moderation_intent as moderation
from services.database import DatabaseService
from services.shop_config import ShopConfigResolver

NOW = 1_700_000_000
HOUR = 3600
DAY = 86400
CHAT = -1001234567890
CHAT_B = -1001234567891
BUYER = 501
TARGET = 555
OWNER = 9001
BOT_ID = 42

_ADMIN_TRUE = {
    "is_anonymous": False,
    "can_manage_chat": True,
    "can_delete_messages": True,
    "can_manage_video_chats": True,
    "can_restrict_members": True,
    "can_promote_members": True,
    "can_change_info": True,
    "can_invite_users": True,
    "can_post_stories": True,
    "can_edit_stories": True,
    "can_delete_stories": True,
    "can_send_welcome_messages": True,
    "can_post_messages": False,
    "can_edit_messages": False,
    "can_pin_messages": True,
    "can_manage_topics": True,
    "can_manage_direct_messages": True,
    "can_manage_tags": True,
}
_ADMIN_FALSE = {key: False for key in _ADMIN_TRUE}


def _permission_dict(permissions) -> dict[str, bool]:
    """Read the boolean ChatPermissions fields the fake stores/returns."""
    if permissions is None:
        return {}
    if hasattr(permissions, "model_dump"):
        data = permissions.model_dump(exclude_none=True)
    elif isinstance(permissions, dict):
        data = dict(permissions)
    else:
        data = {name: getattr(permissions, name, None)
                for name in (
                    "can_send_messages", "can_send_audios",
                    "can_send_documents", "can_send_photos",
                    "can_send_videos", "can_send_video_notes",
                    "can_send_voice_notes", "can_send_polls",
                    "can_send_other_messages", "can_add_web_page_previews",
                    "can_change_info", "can_invite_users", "can_pin_messages")}
    return {str(key): bool(value) for key, value in data.items()
            if isinstance(value, bool)}


class VirtualTelegram:
    """Stateful Telegram fake: membership, admin rights and restrictions."""

    id = BOT_ID

    def __init__(self, *, now: int = NOW) -> None:
        self.now = int(now)
        self.members: dict[int, dict] = {}
        self.calls: list[tuple[str, dict]] = []
        self.deleted: set[tuple[int, int]] = set()
        self.bot_rights = dict(_ADMIN_TRUE)
        self.restrict_error: BaseException | None = None
        self.polls: list[dict] = []
        self.native_total = 0

    # scenario helpers -----------------------------------------------------
    def seed_member(self, user_id: int = TARGET) -> None:
        self.members[int(user_id)] = {"status": "member", "rights": {}}

    def seed_admin(self, user_id: int = TARGET, *, rights=None,
                   can_be_edited: bool = True) -> None:
        self.members[int(user_id)] = {
            "status": "administrator",
            "rights": dict(rights or _ADMIN_TRUE),
            "can_be_edited": bool(can_be_edited),
        }

    def seed_restricted(self, user_id: int = TARGET, *, until: int,
                        permissions=None) -> None:
        self.members[int(user_id)] = {
            "status": "restricted", "rights": {}, "until": int(until),
            "permissions": _permission_dict(permissions)}

    def seed_banned(self, user_id: int = TARGET, *, until: int) -> None:
        self.members[int(user_id)] = {
            "status": "kicked", "rights": {}, "until": int(until)}

    def set_time(self, ts: int) -> None:
        self.now = int(ts)
        for entry in self.members.values():
            if entry["status"] == "restricted" \
                    and int(entry.get("until") or 0) > 0 \
                    and int(entry["until"]) <= self.now:
                entry["status"] = "member"
            if entry["status"] == "kicked" \
                    and int(entry.get("until") or 0) > 0 \
                    and int(entry["until"]) <= self.now:
                entry["status"] = "left"

    def status(self, user_id: int = TARGET) -> str:
        return str(self.members[int(user_id)]["status"])

    # Telegram boundary ----------------------------------------------------
    async def get_chat(self, chat_id):
        return SimpleNamespace(id=int(chat_id), type="supergroup",
                               permissions=ChatPermissions(
                                   can_send_messages=True, can_send_audios=True,
                                   can_send_documents=True,
                                   can_send_photos=True, can_send_videos=True,
                                   can_send_video_notes=True,
                                   can_send_voice_notes=True,
                                   can_send_polls=True,
                                   can_send_other_messages=True,
                                   can_add_web_page_previews=True))

    def _bot_member(self):
        return ChatMemberAdministrator.model_validate({
            "status": "administrator",
            "user": {"id": BOT_ID, "is_bot": True, "first_name": "Adminbot",
                     "username": "adminbot"},
            "can_be_edited": False,
            **{**_ADMIN_FALSE, **self.bot_rights},
        })

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == BOT_ID:
            return self._bot_member()
        if uid == OWNER:
            return ChatMemberOwner.model_validate({
                "status": "creator",
                "user": {"id": OWNER, "is_bot": False, "first_name": "Owner",
                         "username": "owner"},
                "is_anonymous": False,
            })
        entry = self.members.get(uid)
        if entry is None:
            self.seed_member(uid)
            entry = self.members[uid]
        user = {"id": uid, "is_bot": False, "first_name": f"U{uid}",
                "username": f"u{uid}"}
        status = str(entry["status"])
        if status == "administrator":
            return ChatMemberAdministrator.model_validate({
                "status": "administrator", "user": user,
                "can_be_edited": bool(entry.get("can_be_edited", True)),
                **{**_ADMIN_FALSE, **entry.get("rights", {})},
            })
        if status == "restricted":
            permissions = {
                "can_send_messages": False, "can_send_audios": False,
                "can_send_documents": False, "can_send_photos": False,
                "can_send_videos": False, "can_send_video_notes": False,
                "can_send_voice_notes": False, "can_send_polls": False,
                "can_send_other_messages": False,
                "can_add_web_page_previews": False,
                "can_react_to_messages": False, "can_edit_tag": False,
                "can_change_info": False, "can_invite_users": False,
                "can_pin_messages": False, "can_manage_topics": False,
            }
            permissions.update(entry.get("permissions") or {})
            return ChatMemberRestricted.model_validate({
                "status": "restricted", "user": user, "is_member": True,
                **permissions,
                "until_date": int(entry.get("until") or 0),
            })
        if status == "kicked":
            return ChatMemberBanned.model_validate({
                "status": "kicked", "user": user,
                "until_date": int(entry.get("until") or 0)})
        if status == "left":
            return ChatMemberLeft.model_validate({"status": "left",
                                                  "user": user})
        return ChatMemberMember.model_validate({"status": "member",
                                                "user": user})

    async def promote_chat_member(self, **kwargs):
        uid = int(kwargs["user_id"])
        rights = {key: bool(value) for key, value in kwargs.items()
                  if key not in ("chat_id", "user_id", "request_timeout")
                  and isinstance(value, bool)}
        rights = {**_ADMIN_FALSE, **rights}
        self.calls.append(("promote", dict(kwargs)))
        if any(rights.values()):
            self.members[uid] = {
                "status": "administrator", "rights": rights,
                "can_be_edited": True}
        else:
            self.members[uid] = {"status": "member", "rights": {}}
        return True

    async def restrict_chat_member(self, **kwargs):
        if self.restrict_error is not None:
            raise self.restrict_error
        uid = int(kwargs["user_id"])
        self.calls.append(("restrict", dict(kwargs)))
        self.members[uid] = {
            "status": "restricted", "rights": {},
            "until": int(kwargs.get("until_date", 0) or 0),
            "permissions": _permission_dict(kwargs.get("permissions"))}
        return True

    async def ban_chat_member(self, **kwargs):
        uid = int(kwargs["user_id"])
        self.calls.append(("ban", dict(kwargs)))
        self.members[uid] = {
            "status": "kicked", "rights": {},
            "until": int(kwargs.get("until_date", 0) or 0)}
        return True

    async def unban_chat_member(self, **kwargs):
        uid = int(kwargs["user_id"])
        self.calls.append(("unban", dict(kwargs)))
        self.members[uid] = {"status": "left", "rights": {}}
        return True

    async def delete_message(self, chat_id, message_id):
        self.calls.append(("delete", {"chat_id": int(chat_id),
                                      "message_id": int(message_id)}))
        self.deleted.add((int(chat_id), int(message_id)))
        return True

    async def send_message(self, **kwargs):
        self.calls.append(("send", dict(kwargs)))
        return SimpleNamespace(message_id=1001)

    async def send_poll(self, **kwargs):
        poll_id = f"poll{len(self.polls) + 1}"
        self.polls.append({"poll_id": poll_id, **kwargs})
        self.calls.append(("poll", dict(kwargs)))
        return SimpleNamespace(
            message_id=2000 + len(self.polls),
            poll=SimpleNamespace(id=poll_id))

    async def stop_poll(self, chat_id, message_id):
        self.calls.append(("stop_poll", {"chat_id": int(chat_id),
                                        "message_id": int(message_id)}))
        return SimpleNamespace(is_closed=True,
                               total_voter_count=int(self.native_total))

    async def pin_chat_message(self, chat_id, message_id,
                               disable_notification=False):
        self.calls.append(("pin", {"chat_id": int(chat_id),
                                   "message_id": int(message_id)}))
        return True


class _Settings:
    def get(self, key, default=None):
        return default


@pytest_asyncio.fixture()
async def stack(tmp_path):
    path = str(tmp_path / "admin-rights.db")
    db = DatabaseService(path)
    await db.initialize()
    shop_grants.install_shop_capabilities()
    bot = VirtualTelegram()
    sender_calls: list[tuple[int, str]] = []

    async def sender(chat_id, text):
        sender_calls.append((int(chat_id), str(text)))
        return 1001

    runner = md.DirectiveRunner(
        db, executor=md.build_tool_executor(None, bot=bot, sender=sender,
                                            db=db),
        worker_id="admin-rights-test")
    try:
        yield SimpleNamespace(db=db, bot=bot, runner=runner,
                              sender_calls=sender_calls, path=path)
    finally:
        await db.close()


async def _grant(db, capability: str = "mute", *,
                 ttl_seconds: int | None = 30 * 24 * HOUR):
    result = await grants.issue_grant(
        db, kind=grants.KIND_MODERATION, owner_user_id=BUYER,
        chat_id=CHAT, capabilities=("shop_moderation_action",),
        scope={"params": {"capability": capability,
                          "target_user_id": TARGET, "chat_id": CHAT}},
        source_kind=grants.SOURCE_SYSTEM,
        ttl_seconds=ttl_seconds, now=NOW)
    assert result.issued and result.grant is not None
    return result.grant


def _authority(grant, *, capability: str = "mute",
               operation: str = "op-1") -> effect_authority.AuthorityContext:
    return effect_authority.AuthorityContext(
        obligation_id=model.new_obligation_id(),
        grant_id=grant.grant_id, grant_generation=grant.generation,
        scope_key=grants.scope_key_for(CHAT),
        capability="shop_moderation_action",
        target={"capability": capability, "target_user_id": TARGET,
                "chat_id": CHAT},
        operation_key=operation, actor_user_id=BUYER, basis="system")


async def _restore_directives(db):
    rows = await md.list_directives(
        db, scope_key=grants.scope_key_for(CHAT),
        states=(md.STATE_ACTIVE, md.STATE_PAUSED, md.STATE_STOPPED))
    return [row for row in rows
            if str((row.targets or {}).get("kind") or "")
            == "moderation_admin_restore"]


@pytest.fixture(autouse=True)
def _setting_on(monkeypatch):
    async def reader(chat_id):
        return {"overrides": {
            shop_config.MODERATION_ADMIN_ALLOWED_SETTING_KEY: True}}, "u", True

    resolver = ShopConfigResolver(
        settings=_Settings(), chat_params_reader=reader)
    monkeypatch.setattr(shop_config, "_resolver", resolver)
    return resolver


# ── target validation ──────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_setting_off_keeps_admin_protection(stack):
    stack.bot.seed_admin()
    facts = await moderation.verify_target(
        stack.bot, chat_id=CHAT, user_id=TARGET, needs_restrict=True,
        needs_delete=False, buyer_user_id=BUYER, capability="mute",
        allow_admin_moderation=False)
    assert not facts.ok and facts.reason == "target_protected"


@pytest.mark.asyncio
async def test_admin_on_requires_real_telegram_rights(stack):
    stack.bot.seed_admin(can_be_edited=True)
    ok = await moderation.verify_target(
        stack.bot, chat_id=CHAT, user_id=TARGET, needs_restrict=True,
        needs_delete=False, buyer_user_id=BUYER, capability="mute",
        allow_admin_moderation=True)
    assert ok.ok and ok.admin and ok.admin_demotion_required

    stack.bot.seed_admin(can_be_edited=False)
    immutable = await moderation.verify_target(
        stack.bot, chat_id=CHAT, user_id=TARGET, needs_restrict=True,
        needs_delete=False, buyer_user_id=BUYER, capability="mute",
        allow_admin_moderation=True)
    assert not immutable.ok and immutable.reason == "target_admin_immutable"

    stack.bot.seed_admin(can_be_edited=True)
    stack.bot.bot_rights = {**_ADMIN_TRUE, "can_promote_members": False}
    cannot_edit = await moderation.verify_target(
        stack.bot, chat_id=CHAT, user_id=TARGET, needs_restrict=True,
        needs_delete=False, buyer_user_id=BUYER, capability="mute",
        allow_admin_moderation=True)
    assert not cannot_edit.ok and cannot_edit.reason == "bot_cannot_edit_admin"


@pytest.mark.asyncio
async def test_chat_owner_and_bot_are_always_protected(stack):
    owner = await moderation.verify_target(
        stack.bot, chat_id=CHAT, user_id=OWNER, needs_restrict=True,
        needs_delete=False, buyer_user_id=BUYER, capability="mute",
        allow_admin_moderation=True)
    assert not owner.ok and owner.reason == "target_protected"
    own_bot = await moderation.verify_target(
        stack.bot, chat_id=CHAT, user_id=BOT_ID, needs_restrict=True,
        needs_delete=False, buyer_user_id=BUYER, capability="mute",
        allow_admin_moderation=True)
    assert not own_bot.ok and own_bot.reason == "target_own_bot"


@pytest.mark.asyncio
async def test_verify_target_reads_the_chat_setting(stack):
    stack.bot.seed_admin()
    facts = await moderation.verify_target(
        stack.bot, chat_id=CHAT, user_id=TARGET, needs_restrict=True,
        needs_delete=False, buyer_user_id=BUYER, capability="mute")
    assert facts.ok and facts.admin_demotion_required


@pytest.mark.asyncio
async def test_delete_message_does_not_need_demotion(stack):
    stack.bot.seed_admin()
    facts = await moderation.verify_target(
        stack.bot, chat_id=CHAT, user_id=TARGET, needs_restrict=False,
        needs_delete=True, buyer_user_id=BUYER, capability="delete_message",
        allow_admin_moderation=True)
    assert facts.ok and facts.admin and not facts.admin_demotion_required

    grant = await _grant(stack.db, "delete_message")
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "delete_message", "target_user_id": TARGET,
                "message_id": 77},
        until_ts=None, authority=_authority(
            grant, capability="delete_message", operation="delete-1"),
        db=stack.db, now=NOW)
    assert outcome.ok, outcome.reason
    assert not [c for c in stack.bot.calls if c[0] == "promote"]
    assert ("delete", {"chat_id": CHAT, "message_id": 77}) in stack.bot.calls
    assert stack.bot.status(TARGET) == "administrator"


# ── execution/restoration ──────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_paid_mute_demotes_after_authority_and_restores_after_end(stack):
    stack.bot.seed_admin()
    member = await stack.bot.get_chat_member(CHAT, TARGET)
    original = moderation._admin_rights_snapshot(member)
    grant = await _grant(stack.db, "mute")
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR,
        authority=_authority(grant, capability="mute", operation="mute-1"),
        db=stack.db, now=NOW)
    assert outcome.ok, outcome.reason
    assert outcome.admin_rights_snapshot == original
    calls = [c[0] for c in stack.bot.calls]
    assert calls.index("promote") < calls.index("restrict")
    assert stack.bot.status(TARGET) == "restricted"

    restores = await _restore_directives(stack.db)
    assert len(restores) == 1
    assert restores[0].targets["admin_rights"] == original

    stack.bot.set_time(NOW + HOUR + 1)
    await stack.runner.run_due(now=NOW + HOUR + 2)
    assert stack.bot.status(TARGET) == "administrator"
    restored = stack.bot.members[TARGET]["rights"]
    for key, value in original.items():
        if value:
            assert restored.get(key) is True, key
    assert any("Права администратора восстановлены" in text
               for _chat, text in stack.sender_calls)


@pytest.mark.asyncio
async def test_extension_defers_restore_until_real_end(stack):
    stack.bot.seed_admin()
    grant = await _grant(stack.db, "mute")
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR,
        authority=_authority(grant, capability="mute", operation="mute-ext"),
        db=stack.db, now=NOW)
    assert outcome.ok

    # A later purchase/extension moves the real end forward.  The original
    # restoration obligation must not promote while the target is restricted.
    stack.bot.members[TARGET]["until"] = NOW + 2 * HOUR
    stack.bot.set_time(NOW + HOUR + 1)
    await stack.runner.run_due(now=NOW + HOUR + 2)
    assert stack.bot.status(TARGET) == "restricted"
    assert len([c for c in stack.bot.calls if c[0] == "promote"]) == 1

    stack.bot.set_time(NOW + 2 * HOUR + 1)
    await stack.runner.run_due(now=NOW + 2 * HOUR + 2)
    assert stack.bot.status(TARGET) == "administrator"


@pytest.mark.asyncio
async def test_restore_survives_a_restart(stack):
    stack.bot.seed_admin()
    grant = await _grant(stack.db, "mute")
    await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR,
        authority=_authority(grant, capability="mute", operation="mute-restart"),
        db=stack.db, now=NOW)
    path = stack.path
    await stack.db.close()

    reopened = DatabaseService(path)
    await reopened.initialize()
    try:
        sender_calls: list[tuple[int, str]] = []

        async def sender(chat_id, text):
            sender_calls.append((int(chat_id), str(text)))

        runner = md.DirectiveRunner(
            reopened, executor=md.build_tool_executor(
                None, bot=stack.bot, sender=sender, db=reopened),
            worker_id="admin-rights-restart")
        stack.bot.set_time(NOW + HOUR + 1)
        await runner.run_due(now=NOW + HOUR + 2)
        assert stack.bot.status(TARGET) == "administrator"
        assert any("восстановлены" in text for _chat, text in sender_calls)
    finally:
        await reopened.close()


@pytest.mark.asyncio
async def test_external_repromotion_is_not_overwritten(stack):
    stack.bot.seed_admin()
    grant = await _grant(stack.db, "mute")
    await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR,
        authority=_authority(grant, capability="mute", operation="mute-ext2"),
        db=stack.db, now=NOW)
    promote_count = len([c for c in stack.bot.calls if c[0] == "promote"])

    # The owner promotes the participant again while the mute is active.
    stack.bot.seed_admin(rights={**_ADMIN_TRUE, "can_manage_chat": False},
                         can_be_edited=True)
    stack.bot.set_time(NOW + HOUR + 1)
    await stack.runner.run_due(now=NOW + HOUR + 2)
    assert len([c for c in stack.bot.calls if c[0] == "promote"]) \
        == promote_count
    assert stack.bot.members[TARGET]["rights"]["can_manage_chat"] is False


@pytest.mark.asyncio
async def test_owner_cancel_prevents_restoration(stack):
    stack.bot.seed_admin()
    grant = await _grant(stack.db, "mute")
    await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR,
        authority=_authority(grant, capability="mute", operation="mute-cancel"),
        db=stack.db, now=NOW)
    restores = await _restore_directives(stack.db)
    assert len(restores) == 1
    cancelled = await md.cancel_directive(
        stack.db, restores[0].directive_id,
        expected_generation=restores[0].generation,
        actor_source="admin", reason="owner_cancelled")
    assert cancelled.ok
    promote_count = len([c for c in stack.bot.calls if c[0] == "promote"])
    stack.bot.set_time(NOW + HOUR + 1)
    await stack.runner.run_due(now=NOW + HOUR + 2)
    assert len([c for c in stack.bot.calls if c[0] == "promote"]) \
        == promote_count
    assert stack.bot.status(TARGET) == "member"


@pytest.mark.asyncio
async def test_main_action_failure_after_demotion_still_restores(stack):
    stack.bot.seed_admin()
    stack.bot.restrict_error = RuntimeError("transient telegram failure")
    grant = await _grant(stack.db, "mute")
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR,
        authority=_authority(grant, capability="mute", operation="mute-fail"),
        db=stack.db, now=NOW)
    assert not outcome.ok
    assert stack.bot.status(TARGET) == "member"

    stack.bot.restrict_error = None
    stack.bot.set_time(NOW + 61)
    await stack.runner.run_due(now=NOW + 62)
    assert stack.bot.status(TARGET) == "administrator"


@pytest.mark.asyncio
async def test_bot_never_grants_a_right_it_does_not_hold(stack):
    stack.bot.seed_admin()
    # The demotion still works (all flags false); the bot simply cannot grant
    # video-chat management back.
    stack.bot.bot_rights = {**_ADMIN_TRUE, "can_manage_video_chats": False}
    grant = await _grant(stack.db, "mute")
    await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR,
        authority=_authority(grant, capability="mute", operation="mute-limit"),
        db=stack.db, now=NOW)
    stack.bot.set_time(NOW + HOUR + 1)
    await stack.runner.run_due(now=NOW + HOUR + 2)
    assert stack.bot.status(TARGET) == "administrator"
    assert stack.bot.members[TARGET]["rights"].get(
        "can_manage_video_chats") in (None, False)
    assert any("не полностью" in text for _chat, text in stack.sender_calls)


@pytest.mark.asyncio
async def test_kick_restores_only_after_the_participant_returns(stack):
    stack.bot.seed_admin()
    grant = await _grant(stack.db, "kick")
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "kick", "target_user_id": TARGET},
        until_ts=None,
        authority=_authority(grant, capability="kick", operation="kick-1"),
        db=stack.db, now=NOW)
    assert outcome.ok, outcome.reason
    assert stack.bot.status(TARGET) == "left"

    stack.bot.set_time(NOW + 61)
    await stack.runner.run_due(now=NOW + 62)
    assert stack.bot.status(TARGET) == "left"
    assert len([c for c in stack.bot.calls if c[0] == "promote"]) == 1

    # The participant rejoins; only then may the obligation restore rights.
    stack.bot.seed_member()
    stack.bot.set_time(NOW + 130)
    await stack.runner.run_due(now=NOW + 131)
    assert stack.bot.status(TARGET) == "administrator"


@pytest.mark.asyncio
async def test_ban_restores_after_ban_end_and_return(stack):
    stack.bot.seed_admin()
    grant = await _grant(stack.db, "ban")
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "ban", "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR,
        authority=_authority(grant, capability="ban", operation="ban-1"),
        db=stack.db, now=NOW)
    assert outcome.ok, outcome.reason
    assert stack.bot.status(TARGET) == "kicked"

    stack.bot.set_time(NOW + HOUR + 1)
    await stack.runner.run_due(now=NOW + HOUR + 2)
    assert stack.bot.status(TARGET) == "left"
    assert len([c for c in stack.bot.calls if c[0] == "promote"]) == 1

    stack.bot.seed_member()
    stack.bot.set_time(NOW + HOUR + 70)
    await stack.runner.run_due(now=NOW + HOUR + 71)
    assert stack.bot.status(TARGET) == "administrator"


@pytest.mark.asyncio
async def test_indefinite_mute_restores_after_confirmed_unmute(stack):
    stack.bot.seed_admin()
    grant = await _grant(stack.db, "mute", ttl_seconds=None)
    from dataclasses import replace
    authority = _authority(grant, capability="mute",
                           operation="mute-indef")
    authority = replace(authority, target={
        **authority.target, "indefinite": True})
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": TARGET,
                "indefinite": True},
        until_ts=None, authority=authority, db=stack.db, now=NOW)
    assert outcome.ok, outcome.reason
    assert stack.bot.status(TARGET) == "restricted"

    # No premature restoration while the permanent mute is active.
    stack.bot.set_time(NOW + 61)
    await stack.runner.run_due(now=NOW + 62)
    assert stack.bot.status(TARGET) == "restricted"

    # A confirmed unmute (any source) makes the participant a member again.
    stack.bot.seed_member()
    stack.bot.set_time(NOW + 130)
    await stack.runner.run_due(now=NOW + 131)
    assert stack.bot.status(TARGET) == "administrator"


@pytest.mark.asyncio
async def test_compat_execution_cannot_demote_without_durable_obligation(stack):
    stack.bot.seed_admin()
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR, authority=None, db=stack.db, now=NOW)
    assert not outcome.ok
    assert outcome.reason == "admin_rights_obligation_unavailable"
    assert not [c for c in stack.bot.calls if c[0] == "promote"]
    assert stack.bot.status(TARGET) == "administrator"


@pytest.mark.asyncio
async def test_restoration_survives_paid_grant_revocation(stack):
    """Refund/cancel/revoke of the purchase must not strand the demoted admin."""
    stack.bot.seed_admin()
    paid_grant = await _grant(stack.db, "mute")
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR,
        authority=_authority(paid_grant, capability="mute",
                             operation="mute-revoked-grant"),
        db=stack.db, now=NOW)
    assert outcome.ok, outcome.reason
    restores = await _restore_directives(stack.db)
    assert len(restores) == 1
    restore_grant_id = str(
        restores[0].targets.get("restore_grant_id") or "")
    assert restore_grant_id
    assert restore_grant_id != paid_grant.grant_id

    # The purchase is refunded/cancelled and its shared paid grant is revoked.
    assert await grants.revoke_grant(
        stack.db, paid_grant.grant_id, reason="refund") is True
    stack.bot.set_time(NOW + HOUR + 1)
    await stack.runner.run_due(now=NOW + HOUR + 2)
    assert stack.bot.status(TARGET) == "administrator"
    assert any("Права администратора восстановлены" in text
               for _chat, text in stack.sender_calls)
    settled = await grants.get_grant(stack.db, restore_grant_id)
    assert settled is not None and settled.state == "revoked"


@pytest.mark.asyncio
async def test_owner_cancel_retires_the_dedicated_restore_grant(stack):
    stack.bot.seed_admin()
    grant = await _grant(stack.db, "mute")
    await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "mute", "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR,
        authority=_authority(grant, capability="mute",
                             operation="mute-owner-cancel-grant"),
        db=stack.db, now=NOW)
    restores = await _restore_directives(stack.db)
    assert len(restores) == 1
    restore_grant_id = str(
        restores[0].targets.get("restore_grant_id") or "")
    cancelled = await md.cancel_directive(
        stack.db, restores[0].directive_id,
        expected_generation=restores[0].generation,
        actor_source="admin", reason="admin_cancel")
    assert cancelled.ok
    assert await moderation.revoke_admin_restore_grant(
        stack.db, restores[0].targets, reason="admin_cancel")
    settled = await grants.get_grant(stack.db, restore_grant_id)
    assert settled is not None and settled.state == "revoked"
    promote_count = len([c for c in stack.bot.calls if c[0] == "promote"])
    stack.bot.set_time(NOW + HOUR + 1)
    await stack.runner.run_due(now=NOW + HOUR + 2)
    assert len([c for c in stack.bot.calls if c[0] == "promote"]) \
        == promote_count


# ── per-chat setting / ACL ─────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_setting_is_per_chat_and_fails_closed(monkeypatch):
    async def reader(chat_id):
        if int(chat_id) == CHAT:
            return {"overrides": {
                shop_config.MODERATION_ADMIN_ALLOWED_SETTING_KEY: True}}, "u", True
        if int(chat_id) == CHAT_B:
            return {"overrides": {}}, "u", True
        return {}, None, False

    resolver = ShopConfigResolver(
        settings=_Settings(), chat_params_reader=reader)
    monkeypatch.setattr(shop_config, "_resolver", resolver)
    assert await shop_config.admin_moderation_allowed(CHAT) is True
    assert await shop_config.admin_moderation_allowed(CHAT_B) is False
    assert await shop_config.admin_moderation_allowed(-100777) is False


def test_admin_result_note_is_compact_and_absent_without_demotion():
    from services.shop_vote_lifecycle import ShopVoteLifecycle

    snapshot = {"can_manage_chat": True}
    note = ShopVoteLifecycle._admin_rights_result_note({
        "capability": "mute", "admin_rights_snapshot": snapshot})
    assert "Административные права сняты" in note
    assert ShopVoteLifecycle._admin_rights_result_note({
        "capability": "delete_message"}) == ""


def test_media_restrict_result_note_states_temporary_demotion():
    """A demoted administrator's media restriction reports the restore fact.

    ``media_restrict`` is in ``ADMIN_DEMOTION_CAPABILITIES``: the preview
    promises the removal and the executor stores ``admin_rights_snapshot``.
    The post-result announcement must state it like mute/ban/kick instead of
    falling through to the generic success only.  A regular member has no
    snapshot, so no demotion may be claimed.
    """
    from services.shop_vote_lifecycle import ShopVoteLifecycle

    snapshot = {"can_manage_chat": True, "can_delete_messages": False}
    note = ShopVoteLifecycle._admin_rights_result_note({
        "capability": "media_restrict", "admin_rights_snapshot": snapshot})
    assert "Административные права сняты" in note
    assert "ограничения" in note
    assert "восстановит" in note
    # Without a recorded snapshot the target was not demoted.
    assert ShopVoteLifecycle._admin_rights_result_note({
        "capability": "media_restrict"}) == ""
    assert ShopVoteLifecycle._admin_rights_result_note({
        "capability": "media_restrict", "admin_rights_snapshot": {}}) == ""


def test_admin_toggle_is_owner_or_explicitly_authorized_only():
    from services import access as access_srv

    matrix = access_srv.default_matrix(
        shop_config.MODERATION_ADMIN_ALLOWED_SETTING_KEY)
    assert matrix == {"view_roles": [], "edit_roles": []}
    override = access_srv.effective_matrix(
        shop_config.MODERATION_ADMIN_ALLOWED_SETTING_KEY,
        {"view_roles": ["local_admin"], "edit_roles": ["local_admin"]})
    assert "local_admin" in override["edit_roles"]


def test_admin_toggle_save_is_chat_only():
    from fastapi import HTTPException

    from services.shop_catalog import (
        MappingSettings, ProductKey, PRODUCT_SPECS, ShopCatalog)
    from web.api import shop as shop_api

    spec = PRODUCT_SPECS[ProductKey.MODERATION]
    catalog = ShopCatalog(settings=MappingSettings({}))
    body = shop_api.CatalogUpdateRequest(allow_admin_moderation=True,
                                         mode="set")
    items, _removed = shop_api._pricing_write_plan(
        spec, body, chat_id=CHAT, catalog=catalog)
    assert (shop_config.MODERATION_ADMIN_ALLOWED_SETTING_KEY, True) in [
        (key, value) for key, value, _cat in items]
    # The governance switch is not a commercial field: no price, tier or
    # free-mode item is written alongside it.
    assert [key for key, _value, _cat in items] == [
        shop_config.MODERATION_ADMIN_ALLOWED_SETTING_KEY]

    with pytest.raises(HTTPException) as exc:
        shop_api._pricing_write_plan(
            spec, body, chat_id=None, catalog=catalog)
    assert exc.value.status_code == 422


# ── media restriction: one real permission set, exact restoration ──────────
@pytest.mark.asyncio
async def test_media_restrict_blocks_media_keeps_text_and_allow_restores(stack):
    from services import moderation_interaction as interaction

    stack.bot.seed_member()
    grant = await _grant(stack.db, "media_restrict")
    seven_days = 7 * 24 * HOUR
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": moderation.CAP_MEDIA_RESTRICT,
                "target_user_id": TARGET,
                "duration_seconds": seven_days},
        until_ts=NOW + seven_days,
        authority=_authority(grant, capability="media_restrict",
                             operation="media-restrict-1"),
        db=stack.db, now=NOW)
    assert outcome.ok, outcome.reason
    # An ordinary member was not demoted, so the result note must not claim
    # one; no admin snapshot exists for this execution.
    from services.shop_vote_lifecycle import ShopVoteLifecycle

    assert outcome.admin_rights_snapshot is None
    assert ShopVoteLifecycle._admin_rights_result_note({
        "capability": moderation.CAP_MEDIA_RESTRICT,
        "admin_rights_snapshot": outcome.admin_rights_snapshot}) == ""
    restrict = [call for call in stack.bot.calls
                if call[0] == "restrict"][-1][1]
    permissions = restrict["permissions"]
    # Ordinary text stays allowed; every media send field is blocked.
    assert permissions.can_send_messages is True
    for name in interaction.MEDIA_SEND_PERMISSION_FIELDS:
        assert getattr(permissions, name) is False, name
    assert permissions.can_send_polls is True
    assert restrict["until_date"] == NOW + seven_days
    assert restrict["use_independent_chat_permissions"] is True

    member = await stack.bot.get_chat_member(CHAT, TARGET)
    assert member.status == "restricted"
    assert member.can_send_messages is True
    assert member.can_send_photos is False

    # The durable effect is the real journal fact for this capability.
    effect = await moderation._read_effect(
        stack.db, model.effect_key("media-restrict-1", -1, -1))
    assert effect is not None and effect["state"] == "applied"
    assert effect["expected_until"] == NOW + seven_days

    # A repeat of the exact operation is idempotent: no second native call.
    before = len([call for call in stack.bot.calls if call[0] == "restrict"])
    again = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": moderation.CAP_MEDIA_RESTRICT,
                "target_user_id": TARGET,
                "duration_seconds": seven_days},
        until_ts=NOW + seven_days,
        authority=_authority(grant, capability="media_restrict",
                             operation="media-restrict-1"),
        db=stack.db, now=NOW + 1)
    assert again.ok and again.reason == "effect_already_applied"
    assert len([call for call in stack.bot.calls
                if call[0] == "restrict"]) == before

    # The reverse restores exactly the journaled pre-restriction media rights.
    allow_grant = await _grant(stack.db, "media_allow")
    allowed = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": moderation.CAP_MEDIA_ALLOW,
                "target_user_id": TARGET},
        until_ts=None,
        authority=_authority(allow_grant, capability="media_allow",
                             operation="media-allow-1"),
        db=stack.db, now=NOW + 2)
    assert allowed.ok, allowed.reason
    restored = [call for call in stack.bot.calls
                if call[0] == "restrict"][-1][1]
    values = restored["permissions"]
    assert values.can_send_messages is True
    for name in interaction.MEDIA_SEND_PERMISSION_FIELDS:
        assert getattr(values, name) is True, name
    assert values.can_send_polls is True
    assert restored["use_independent_chat_permissions"] is True

    after = await stack.bot.get_chat_member(CHAT, TARGET)
    assert after.can_send_messages is True
    for name in interaction.MEDIA_SEND_PERMISSION_FIELDS:
        assert getattr(after, name) is True, name


@pytest.mark.asyncio
async def test_media_allow_keeps_an_independent_media_restriction(stack):
    """Only the shop's own media contribution is lifted, never more."""
    from services import moderation_interaction as interaction

    # The target already has an independent admin restriction on photos only.
    stack.bot.seed_restricted(TARGET, until=NOW + 30 * HOUR, permissions={
        "can_send_messages": True,
        "can_send_photos": False,
        "can_send_audios": True,
        "can_send_documents": True,
        "can_send_videos": True,
        "can_send_video_notes": True,
        "can_send_voice_notes": True,
        "can_send_other_messages": True,
        "can_send_polls": True,
        "can_add_web_page_previews": True,
    })
    grant = await _grant(stack.db, "media_allow")
    allowed = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": moderation.CAP_MEDIA_ALLOW,
                "target_user_id": TARGET},
        until_ts=None,
        authority=_authority(grant, capability="media_allow",
                             operation="media-allow-foreign"),
        db=stack.db, now=NOW)
    # No shop media receipt exists, so the reverse is not paid into a foreign
    # restriction; without preserved media permissions it fails closed.
    assert not allowed.ok
    assert not [call for call in stack.bot.calls if call[0] == "restrict"]


def test_media_intent_is_typed_and_unsupported_is_rejected_before_payment():
    from services import capability_registry
    from services import moderation_interaction as interaction

    assert moderation.capability_needs(moderation.CAP_MEDIA_RESTRICT) \
        == (True, False)
    assert moderation.capability_needs(moderation.CAP_MEDIA_ALLOW) \
        == (True, False)
    assert capability_registry.effect_auth_class("media_restrict") \
        == "moderation"
    assert capability_registry.grant_capability_for("media_restrict") \
        == "shop_moderation_action"
    assert capability_registry.effect_auth_class("media_allow") \
        == "moderation"

    with pytest.raises(moderation.IntentError) as unsupported:
        moderation.validate_frozen_intent({"capability": "teleport"})
    assert unsupported.value.reason_code == "unsupported_capability"
    with pytest.raises(moderation.IntentError) as missing:
        moderation.validate_frozen_intent(
            {"capability": moderation.CAP_MEDIA_RESTRICT,
             "target_user_id": TARGET})
    assert missing.value.reason_code == "duration_required"
    with pytest.raises(moderation.IntentError) as short:
        moderation.validate_frozen_intent(
            {"capability": moderation.CAP_MEDIA_RESTRICT,
             "target_user_id": TARGET, "duration_seconds": 30})
    assert short.value.reason_code == "duration_too_short"
    # The reverse needs no duration and is a valid frozen intent.
    draft = moderation.validate_frozen_intent(
        {"capability": moderation.CAP_MEDIA_ALLOW, "target_user_id": TARGET})
    assert draft.capability == moderation.CAP_MEDIA_ALLOW
    # The catalog sells an explicit indefinite media term; the executor's
    # permanent branch must accept the same frozen intent.
    endless = moderation.validate_frozen_intent(
        {"capability": moderation.CAP_MEDIA_RESTRICT,
         "target_user_id": TARGET, "indefinite": True})
    assert endless.indefinite and endless.duration_seconds is None

    # An ordinary member has no media restriction of its own: a reverse is a
    # typed no-effect, not a paid native call.
    state = interaction.ModerationState(
        member=True, restricted=False,
        send_permissions={"can_send_messages": True,
                          "can_send_photos": True})
    decision = moderation.classify_intent(
        state, {"capability": moderation.CAP_MEDIA_ALLOW,
                "target_user_id": TARGET},
        chat_id=CHAT, user_id=TARGET, now=NOW)
    assert not decision.ok
    assert decision.reason == interaction.REASON_NOT_RESTRICTED


@pytest.mark.asyncio
async def test_vote_lifecycle_executes_media_with_the_effect_authority(
        stack, monkeypatch):
    """The vote path treats media as an external, journaled effect."""
    from services.shop_vote_lifecycle import ShopVoteLifecycle

    stack.bot.seed_member()
    grant = await _grant(stack.db, "media_restrict")
    lifecycle = ShopVoteLifecycle(
        store=None, orders=None, bot=stack.bot,
        grants=SimpleNamespace(), db=stack.db, now_fn=lambda: NOW)

    async def authority(*_args, **_kwargs):
        return _authority(grant, capability="media_restrict",
                          operation="vote:media-vote:moderation")

    async def finish(vote, result, outcome, exec_intent, until_ts, now):
        return True

    lifecycle._moderation_authority = authority
    lifecycle._finish_moderation = finish
    captured = {}
    original = moderation.execute_capability

    async def spy(*args, **kwargs):
        captured["authority"] = kwargs.get("authority")
        captured["resource_key"] = kwargs.get("resource_key")
        return await original(*args, **kwargs)

    monkeypatch.setattr(moderation, "execute_capability", spy)
    intent = moderation.IntentDraft(
        capability=moderation.CAP_MEDIA_RESTRICT, target_user_id=TARGET,
        duration_seconds=HOUR, revision="sha256:media")
    vote = SimpleNamespace(chat_id=CHAT, buyer_user_id=BUYER, order_id="",
                           vote_id="media-vote", grant_id=grant.grant_id,
                           intent=intent.as_intent())
    executed = await lifecycle._apply_moderation_locked(
        vote, {"ok": True}, intent=intent,
        execution_intent=intent.as_intent(), needs_restrict=True,
        needs_delete=False)
    assert executed is True
    assert captured["authority"] is not None
    assert captured["resource_key"] == \
        f"moderation:{CHAT}:{TARGET}:media_restrict"
    restrict = [call for call in stack.bot.calls
                if call[0] == "restrict"][-1][1]
    assert restrict["permissions"].can_send_messages is True
    assert restrict["permissions"].can_send_photos is False
    assert restrict["until_date"] == NOW + HOUR


# ── media: full purchase path, renewal safety, admin demotion ──────────────
@pytest.mark.asyncio
async def test_media_allow_intake_timer_quote_poll_and_execution(stack):
    """media_allow goes through the real timer, order, poll and executor.

    The regression was ``timer_config_invalid`` in intake planning: the
    capability id ``media_allow`` had no timer row even though
    ``media_unrestrict`` existed.  This test walks the same production pieces
    (timer resolver -> frozen order quote -> native poll -> approved effect)
    instead of asserting a synthetic price or fake effect.
    """
    from datetime import datetime, timedelta, timezone

    from services import shop_votes as votes_mod
    from services.shop_catalog import (
        MappingSettings,
        OfferContext,
        ProductKey,
        ShopCatalog,
        ViewerContext,
    )
    from services.shop_orders import OrderService
    from services.shop_store import SQLiteShopStore
    from services.shop_vote_lifecycle import (
        ActionGrantsVotePort,
        ShopVoteLifecycle,
    )
    from services.shop_votes import ShopVoteStore

    clock = {"now": NOW}

    def now_fn() -> int:
        return int(clock["now"])

    stack.bot.seed_member()
    restrict_grant = await _grant(stack.db, "media_restrict")
    origin = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": moderation.CAP_MEDIA_RESTRICT,
                "target_user_id": TARGET,
                "duration_seconds": DAY},
        until_ts=NOW + DAY,
        authority=_authority(restrict_grant, capability="media_restrict",
                             operation="media-origin"),
        db=stack.db, now=NOW)
    assert origin.ok, origin.reason

    # This is exactly the resolution used by ``ShopModerationIntake._plan_vote``
    # for a media_allow intent.  Before the mapping it raised
    # TimerConfigError -> timer_config_invalid before any payment.
    policy = votes_mod.vote_policy(None)
    assert votes_mod.resolve_vote_timer(
        policy, moderation.CAP_MEDIA_ALLOW, effect_seconds=None) == 600
    assert votes_mod.timer_action_kind(
        moderation.CAP_MEDIA_ALLOW) == "reverse"

    shop_store = SQLiteShopStore(stack.path)
    vote_store = ShopVoteStore(stack.path, now_fn=now_fn)
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.moderation.actions.media_allow.price_xtr": 0,
    }))
    orders = OrderService(shop_store, catalog,
                          reservation_ttl=timedelta(minutes=15))
    try:
        intent = moderation.IntentDraft(
            capability=moderation.CAP_MEDIA_ALLOW,
            target_user_id=TARGET, target_username="u5005",
            target_label="U555", proposal_text="снять запрет медиа")
        # The real intake planner is the regression point: it used to return
        # ``timer_config_invalid`` because media_allow had no timer row.
        from services.shop_moderation_intake import ShopModerationIntake
        intake = ShopModerationIntake(
            store=vote_store,
            service=SimpleNamespace(bot=stack.bot, catalog=catalog,
                                    resolver=None),
            llm=None, now_fn=now_fn, db=stack.db)
        plan, document, plan_reason = await intake._plan_vote(
            chat_id=CHAT, user_id=BUYER, intent=intent,
            duration_seconds=None)
        assert plan_reason == ""
        assert plan is not None and plan.poll_duration_seconds == 600
        assert document is not None

        params = {"capability": moderation.CAP_MEDIA_ALLOW,
                  "target_user_id": TARGET, "chat_id": CHAT}
        draft = orders.create_draft(
            buyer_user_id=BUYER, product_key=ProductKey.MODERATION,
            chat_id=CHAT, now=datetime.fromtimestamp(NOW, tz=timezone.utc))
        quoted = orders.freeze_quote(
            draft.order_id,
            context=OfferContext(
                chat_id=CHAT, viewer=ViewerContext(user_id=BUYER),
                target=params, executor_available=True,
                vote_available=True, slot_available=True),
            expected_version=draft.version, idempotency_key="q:media-allow",
            duration_seconds=0,
            now=datetime.fromtimestamp(NOW, tz=timezone.utc))
        checkout = orders.begin_checkout(
            quoted.order_id, expected_version=quoted.version,
            idempotency_key="c:media-allow",
            now=datetime.fromtimestamp(NOW, tz=timezone.utc))
        authorized = orders.authorize_free(
            checkout.order_id, expected_version=checkout.version,
            idempotency_key="free:media-allow",
            now=datetime.fromtimestamp(NOW, tz=timezone.utc))
        executing = orders.start_execution(
            authorized.order_id, expected_version=authorized.version,
            idempotency_key="exec:media-allow",
            now=datetime.fromtimestamp(NOW, tz=timezone.utc))
        assert executing.quote is not None
        assert executing.quote.terms["params"]["capability"] == "media_allow"

        allow_grant = (await grants.issue_grant(
            stack.db, kind=grants.KIND_MODERATION, owner_user_id=BUYER,
            chat_id=CHAT, capabilities=("shop_moderation_action",),
            scope={"params": dict(params)},
            source_kind=grants.SOURCE_ZERO_PRICE,
            order_id=executing.order_id,
            revision=int(executing.quote.revision),
            ttl_seconds=10 * 365 * DAY, now=NOW)).grant
        assert allow_grant is not None
        lifecycle = ShopVoteLifecycle(
            store=vote_store, orders=orders, bot=stack.bot,
            grants=ActionGrantsVotePort(stack.db), db=stack.db,
            now_fn=now_fn)
        published = await lifecycle.publish_moderation(
            order=executing, grant_id=allow_grant.grant_id,
            intent=intent, target_facts=SimpleNamespace(ok=True))
        assert published.ok, published.reason
        assert stack.bot.polls[-1]["question"] == \
            "Снять запрет медиа с U555?"

        for voter in (BUYER, 7002):
            assert lifecycle.record_ballot(
                "poll1", user_id=voter,
                option_ids=[votes_mod.OPTION_YES],
                update_order=int(clock["now"]))
        stack.bot.native_total = 2
        clock["now"] = NOW + 601
        stack.bot.set_time(NOW + 601)
        finalized = await lifecycle.finalize_due()
        assert published.vote_id in finalized
        fresh = shop_store.get(executing.order_id)
        assert fresh is not None and fresh.status.value == "delivered"

        restored = [call for call in stack.bot.calls
                    if call[0] == "restrict"][-1][1]
        assert restored["permissions"].can_send_photos is True
        assert restored["permissions"].can_send_messages is True
    finally:
        vote_store.close()
        shop_store.close()


@pytest.mark.asyncio
async def test_media_renewal_does_not_lift_a_newer_mute(stack):
    """A renewal continuation must not overwrite a newer long mute/ban."""
    stack.bot.seed_member()
    grant = await _grant(stack.db, "media_restrict")
    two_windows = 2 * 366 * DAY
    first = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": moderation.CAP_MEDIA_RESTRICT,
                "target_user_id": TARGET,
                "duration_seconds": two_windows},
        until_ts=NOW + two_windows,
        authority=_authority(grant, capability="media_restrict",
                             operation="media-renewal"),
        db=stack.db, now=NOW, schedule_renewal=True)
    assert first.ok, first.reason
    first_until = NOW + 366 * DAY
    renewals = [
        directive for directive in await md.list_directives(
            stack.db, scope_key=grants.scope_key_for(CHAT),
            states=(md.STATE_ACTIVE,))
        if str((directive.targets or {}).get("kind") or "")
        == "moderation_renewal"]
    assert len(renewals) == 1
    restrict_calls = len([call for call in stack.bot.calls
                          if call[0] == "restrict"])

    # The first media window ends naturally; a newer long mute now owns the
    # text permission.  The scheduled media continuation is due at the same
    # boundary but must not replace the newer restriction.
    stack.bot.set_time(first_until + 1)
    stack.bot.seed_restricted(TARGET, until=first_until + 30 * DAY, permissions={
        "can_send_messages": False,
        "can_send_photos": False,
        "can_send_videos": False,
        "can_send_documents": False,
        "can_send_audios": False,
        "can_send_video_notes": False,
        "can_send_voice_notes": False,
        "can_send_other_messages": False,
        "can_send_polls": True,
    })
    await stack.runner.run_due(now=first_until + 2)
    assert len([call for call in stack.bot.calls
                if call[0] == "restrict"]) == restrict_calls
    member = await stack.bot.get_chat_member(CHAT, TARGET)
    assert member.can_send_messages is False


@pytest.mark.asyncio
async def test_photo_only_long_media_term_renews_the_same_scope(stack):
    """A long photo-only media term keeps only photo blocked after renewal."""
    stack.bot.seed_member()
    grant = await _grant(stack.db, "media_restrict",
                         ttl_seconds=800 * DAY)
    two_windows = 2 * 366 * DAY
    first = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": moderation.CAP_MEDIA_RESTRICT,
                "target_user_id": TARGET,
                "duration_seconds": two_windows,
                "match_media": "photo"},
        until_ts=NOW + two_windows,
        authority=_authority(grant, capability="media_restrict",
                             operation="media-photo-renewal"),
        db=stack.db, now=NOW, schedule_renewal=True)
    assert first.ok, first.reason
    first_until = NOW + 366 * DAY
    first_restrict = [call for call in stack.bot.calls
                      if call[0] == "restrict"][-1][1]
    assert first_restrict["permissions"].can_send_photos is False
    assert first_restrict["permissions"].can_send_videos is True
    renewals = [
        directive for directive in await md.list_directives(
            stack.db, scope_key=grants.scope_key_for(CHAT),
            states=(md.STATE_ACTIVE,))
        if str((directive.targets or {}).get("kind") or "")
        == "moderation_renewal"]
    assert len(renewals) == 1
    assert renewals[0].targets["match_media"] == "photo"
    assert renewals[0].targets["restricted_fields"] == ["can_send_photos"]

    stack.bot.set_time(first_until + 1)
    await stack.runner.run_due(now=first_until + 2)
    restricts = [call for call in stack.bot.calls
                 if call[0] == "restrict"]
    assert len(restricts) == 2
    renewed = restricts[-1][1]["permissions"]
    assert renewed.can_send_photos is False
    assert renewed.can_send_videos is True
    assert renewed.can_send_documents is True
    assert renewed.can_send_messages is True


@pytest.mark.asyncio
async def test_media_restrict_admin_is_demoted_and_restored(stack):
    """media_restrict is in the same admin demotion/restore contour as mute."""
    assert moderation.CAP_MEDIA_RESTRICT in \
        moderation.ADMIN_DEMOTION_CAPABILITIES
    stack.bot.seed_admin()
    facts = await moderation.verify_target(
        stack.bot, chat_id=CHAT, user_id=TARGET, needs_restrict=True,
        needs_delete=False, buyer_user_id=BUYER,
        capability=moderation.CAP_MEDIA_RESTRICT)
    assert facts.ok and facts.admin and facts.admin_demotion_required

    original = moderation._admin_rights_snapshot(
        await stack.bot.get_chat_member(CHAT, TARGET))
    grant = await _grant(stack.db, "media_restrict")
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": moderation.CAP_MEDIA_RESTRICT,
                "target_user_id": TARGET,
                "duration_seconds": HOUR},
        until_ts=NOW + HOUR,
        authority=_authority(grant, capability="media_restrict",
                             operation="media-admin"),
        db=stack.db, now=NOW)
    assert outcome.ok, outcome.reason
    assert outcome.admin_rights_snapshot == original

    # The real execution snapshot is what the lifecycle puts into the
    # post-result announcement, so the demotion fact must be present there.
    from services.shop_vote_lifecycle import ShopVoteLifecycle

    result_note = ShopVoteLifecycle._admin_rights_result_note({
        "capability": moderation.CAP_MEDIA_RESTRICT,
        "admin_rights_snapshot": outcome.admin_rights_snapshot})
    assert "Административные права сняты" in result_note
    assert "восстановит" in result_note
    calls = [call[0] for call in stack.bot.calls]
    assert calls.index("promote") < calls.index("restrict")
    restrict = [call for call in stack.bot.calls
                if call[0] == "restrict"][-1][1]
    assert restrict["permissions"].can_send_messages is True
    assert restrict["permissions"].can_send_photos is False
    assert stack.bot.status(TARGET) == "restricted"
    restores = await _restore_directives(stack.db)
    assert len(restores) == 1
    assert restores[0].targets["admin_rights"] == original

    stack.bot.set_time(NOW + HOUR + 1)
    await stack.runner.run_due(now=NOW + HOUR + 2)
    assert stack.bot.status(TARGET) == "administrator"


@pytest.mark.asyncio
async def test_media_restrict_photo_only_admin_is_demoted_and_restored(stack):
    """A photo-only admin restriction demotes/restores without blocking video."""
    stack.bot.seed_admin()
    original = moderation._admin_rights_snapshot(
        await stack.bot.get_chat_member(CHAT, TARGET))
    grant = await _grant(stack.db, "media_restrict")
    outcome = await moderation.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": moderation.CAP_MEDIA_RESTRICT,
                "target_user_id": TARGET,
                "duration_seconds": HOUR,
                "match_media": "photo"},
        until_ts=NOW + HOUR,
        authority=_authority(grant, capability="media_restrict",
                             operation="media-admin-photo"),
        db=stack.db, now=NOW)
    assert outcome.ok, outcome.reason
    assert outcome.admin_rights_snapshot == original
    restrict = [call for call in stack.bot.calls
                if call[0] == "restrict"][-1][1]
    assert restrict["permissions"].can_send_messages is True
    assert restrict["permissions"].can_send_photos is False
    assert restrict["permissions"].can_send_videos is True
    assert restrict["permissions"].can_send_documents is True
    assert stack.bot.status(TARGET) == "restricted"

    stack.bot.set_time(NOW + HOUR + 1)
    await stack.runner.run_due(now=NOW + HOUR + 2)
    assert stack.bot.status(TARGET) == "administrator"


@pytest.mark.asyncio
async def test_media_restrict_admin_preview_states_temporary_demotion(monkeypatch):
    """The pre-purchase preview tells the buyer the rights will be removed.

    A media restriction is a native ``restrictChatMember`` call, so an
    administrator target must be demoted.  The fact comes from the real
    ``verify_target`` and the rendered vote proposal must state it before any
    payment/order is created.
    """
    import json

    from handlers import shop_panel as panel_handler
    from tests.test_shop_natural_purchase import (
        _effects, _setup, make_service_plan)
    from tests.test_shop_panel import (
        FakeMessage, _INTAKE_STORES, make_intake, make_stack, settings_values)

    effects = _effects()
    stack = make_stack(effects=effects, values=settings_values())
    make_intake(stack, payload=json.dumps({
        "capability": moderation.CAP_MEDIA_RESTRICT,
        "duration_seconds": HOUR,
        "target_ref": "reply",
        "target_mention": "Лёху",
        "needs_clarification": False,
    }))
    _setup(stack)

    async def _member(chat_id, user_id):
        uid = int(user_id)
        if uid == stack.bot.id:
            return SimpleNamespace(
                status="administrator", can_restrict_members=True,
                can_delete_messages=True, can_pin_messages=True,
                can_promote_members=True)
        return SimpleNamespace(
            status="administrator", can_be_edited=True,
            can_promote_members=False,
            user=SimpleNamespace(id=uid, username="u5005", first_name="Лёха",
                                 last_name="", is_bot=False))

    monkeypatch.setattr(stack.bot, "get_chat_member", _member)
    try:
        reply = FakeMessage("сообщение Лёхи", user_id=5005, message_id=301,
                            chat_id=CHAT)
        reply.from_user.first_name = "Лёха"
        reply.from_user.username = "u5005"
        message = FakeMessage("бот, запрети Лёхе медиа на час", bot=stack.bot,
                              message_id=786, reply_to_message=reply)
        plan = make_service_plan("moderation",
                                 description="запретить Лёхе медиа на час",
                                 duration_seconds=HOUR)
        assert await panel_handler.execute_service_request(plan, message) is True

        preview = stack.bot.sent[0]["text"]
        assert "Запретить" in preview and "медиа" in preview
        assert "На время ограничения административные права будут сняты" \
            in preview
        # The note is part of the pre-purchase preview, not the execution:
        # no order/invoice exists yet.
        assert stack.store.list_by_user(7001) == []
        assert stack.bot.invoices == []
    finally:
        while _INTAKE_STORES:
            _INTAKE_STORES.pop().close()
        panel_handler.reset_shop_panel_state()
