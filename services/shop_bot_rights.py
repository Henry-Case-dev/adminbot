"""Canonical projection of an aiogram ``ChatMember`` into bot-right facts.

The Telegram Bot API does not expose every permission on every member type:
``ChatMemberAdministrator`` has no ``can_send_polls`` field at all, while
``ChatMemberRestricted`` and ``ChatPermissions`` do.  Reading an absent field
with ``getattr(..., False)`` therefore invents a denial.  This module is the
single place that maps a real member object to the rights contract used by
the intake, preview/confirm, availability and policy paths.
"""
from __future__ import annotations

from typing import Any


def member_status(member: Any) -> str:
    """Normalised aiogram/TDLib status value (``administrator``, ...)."""
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status) or "").strip().lower()


def is_full_admin(member: Any) -> bool:
    """Owner/creator has full admin rights even without admin fields."""
    from aiogram.types import ChatMemberOwner

    return (isinstance(member, ChatMemberOwner)
            or member_status(member) in ("creator", "owner"))


def _unknown_rights(status: str, reason: str) -> dict[str, Any]:
    return {
        "member_status": status,
        "rights_known": False,
        "unknown_reason": reason,
        "can_restrict_members": None,
        "can_delete_messages": None,
        "can_send_polls": None,
        "can_pin_messages": None,
    }


def _denied_rights(status: str) -> dict[str, Any]:
    return {
        "member_status": status,
        "rights_known": True,
        "unknown_reason": "",
        "can_restrict_members": False,
        "can_delete_messages": False,
        "can_send_polls": False,
        "can_pin_messages": False,
    }


def bot_member_rights(
    member: Any,
    *,
    chat_permissions: Any = None,
    chat_permissions_known: bool = False,
    member_error: bool = False,
) -> dict[str, Any]:
    """Project real aiogram member fields into the shared rights contract.

    ``ChatMemberAdministrator`` has no ``can_send_polls`` field; polls are
    allowed for an administrator.  A regular member's poll right comes from
    the chat's default ``ChatPermissions``; a failed read is unknown, never a
    denial.  Owner/creator is full admin.  Restricted uses its own real poll
    flag.  Banned/left is a real denial.  Unknown/error stays recoverable.
    """
    from aiogram.types import (
        ChatMemberAdministrator,
        ChatMemberBanned,
        ChatMemberLeft,
        ChatMemberMember,
        ChatMemberOwner,
        ChatMemberRestricted,
    )

    status = member_status(member)
    if member_error or member is None:
        return _unknown_rights(status, "get_chat_member_failed")
    if isinstance(member, ChatMemberOwner) or status in ("creator", "owner"):
        return {
            "member_status": status or "creator",
            "rights_known": True,
            "unknown_reason": "",
            "can_restrict_members": True,
            "can_delete_messages": True,
            "can_send_polls": True,
            "can_pin_messages": True,
        }
    if isinstance(member, ChatMemberAdministrator) or status == "administrator":
        return {
            "member_status": status or "administrator",
            "rights_known": True,
            "unknown_reason": "",
            "can_restrict_members": bool(
                getattr(member, "can_restrict_members", False)),
            "can_delete_messages": bool(
                getattr(member, "can_delete_messages", False)),
            # Sending polls is not an administrator field.  An admin is not a
            # restricted member, so poll creation is allowed.
            "can_send_polls": True,
            "can_pin_messages": bool(
                getattr(member, "can_pin_messages", False)),
        }
    if isinstance(member, ChatMemberRestricted) or status == "restricted":
        if not bool(getattr(member, "is_member", True)):
            return _denied_rights(status or "restricted")
        return {
            "member_status": status or "restricted",
            "rights_known": True,
            "unknown_reason": "",
            "can_restrict_members": False,
            "can_delete_messages": False,
            "can_send_polls": bool(
                getattr(member, "can_send_polls", False)),
            "can_pin_messages": bool(
                getattr(member, "can_pin_messages", False)),
        }
    if isinstance(member, ChatMemberMember) or status == "member":
        if not chat_permissions_known:
            return _unknown_rights(status or "member",
                                   "chat_permissions_unavailable")
        # ``permissions is None`` means Telegram did not restrict the default
        # member permissions.  An omitted/None individual flag has the same
        # meaning: no explicit restriction.
        raw_poll = (None if chat_permissions is None
                    else getattr(chat_permissions, "can_send_polls", None))
        can_poll = True if raw_poll is None else bool(raw_poll)
        return {
            "member_status": status or "member",
            "rights_known": True,
            "unknown_reason": "",
            "can_restrict_members": False,
            "can_delete_messages": False,
            "can_send_polls": can_poll,
            "can_pin_messages": False,
        }
    if isinstance(member, ChatMemberBanned) or status in ("kicked", "banned"):
        return _denied_rights(status or "kicked")
    if isinstance(member, ChatMemberLeft) or status == "left":
        return _denied_rights(status or "left")
    return _unknown_rights(status, "unknown_member_status")


__all__ = [
    "bot_member_rights",
    "is_full_admin",
    "member_status",
]
