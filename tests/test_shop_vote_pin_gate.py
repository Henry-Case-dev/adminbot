"""LP-VOTING-ENGINE-01 rev9 — pin right is proven BEFORE payment.

The poll is pinned as part of the published proposal, so a bot that cannot
pin must not charge the initiator.  The execution-side gate itself lives in
``test_shop_vote_result_delivery.py``.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.shop_moderation_intake import (
    STATUS_PREVIEW,
    STATUS_PURCHASED,
    STATUS_UNAVAILABLE,
)
from tests.test_shop_moderation_intake import (
    BOT_ID,
    BUYER,
    CHAT,
    _close,
    _reply,
    _stack,
)


class _Profile:
    """Minimal participation profile: enough to select the v60 poll path."""

    async def profile(self, bot, *, chat_id, initiator_user_id,
                      target_user_id=None):
        return SimpleNamespace(
            eligible_voters=3, participant_count=4, confirmed_people=3,
            known_bots=1, voter_upper_bound=3, eligible_source="registry",
            data_quality="confirmed", confidence="high", unknown_reasons=(),
            active_votes=(), computed_at=0, window_days=30)


def _use_v60_profile(stack) -> None:
    stack.intake._profile_service = _Profile()


def _deny_right(bot, attribute: str) -> None:
    original = bot.get_chat_member

    async def denied(chat_id, user_id):
        member = await original(chat_id, user_id)
        if int(user_id) == int(bot.id):
            # Real aiogram models are frozen; replace with a real copy that
            # carries the denied field.
            return member.model_copy(update={attribute: False})
        return member

    bot.get_chat_member = denied


@pytest.mark.asyncio
async def test_prepay_refuses_when_bot_cannot_pin(tmp_path):
    stack = _stack(tmp_path)
    try:
        _use_v60_profile(stack)
        _deny_right(stack.bot, "can_pin_messages")
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert outcome.status == STATUS_UNAVAILABLE
        assert outcome.reason == "bot_cannot_pin"
        # No order, invoice or payment was created before the proof.
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_admin_without_invented_poll_field_is_not_denied(tmp_path):
    stack = _stack(tmp_path)
    try:
        _use_v60_profile(stack)
        # The real administrator object has no ``can_send_polls`` at all.
        admin = await stack.bot.get_chat_member(
            chat_id=CHAT, user_id=BOT_ID)
        assert not hasattr(admin, "can_send_polls")
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert outcome.status == STATUS_PREVIEW, (outcome.reason, outcome.text)
        assert outcome.reason != "bot_cannot_poll"
        # The confirmation recheck must use the same corrected rights.
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=outcome.session_id,
            expected_fingerprint=outcome.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        assert confirmed.order_id
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_confirm_rechecks_pin_right_before_creating_the_order(tmp_path):
    stack = _stack(tmp_path)
    try:
        _use_v60_profile(stack)
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert preview.status == "preview"
        # Rights are revoked between preview and the payment confirmation.
        _deny_right(stack.bot, "can_pin_messages")
        outcome = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert outcome.status == STATUS_UNAVAILABLE
        assert outcome.reason == "bot_cannot_pin"
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_prepay_refuses_when_rights_are_unverifiable(tmp_path):
    stack = _stack(tmp_path)
    try:
        _use_v60_profile(stack)

        async def unavailable(chat_id, user_id):
            raise RuntimeError("telegram unavailable")

        stack.bot.get_chat_member = unavailable
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        # A failed rights read is never proof of the right: no preview, no
        # invoice and no order are produced.
        assert outcome.status != "preview"
        assert outcome.status != "purchased"
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)
