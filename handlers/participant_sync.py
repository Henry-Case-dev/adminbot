"""Bot API observation bridge for the canonical participant directory.

MODERATION-MTPROTO-IDENTITY-01.  This is **not** a second dispatcher or a
parallel moderation path: one outer middleware on the existing aiogram update
stream only records real Telegram facts before the normal handlers run.

* message authors (``message``/``edited_message``) including reply authors;
* ``chat_member`` / ``my_chat_member`` membership updates.

The middleware always calls the next handler, so existing routers keep their
behaviour.  MTProto stays a read source.
"""
from __future__ import annotations

import logging

from aiogram import BaseMiddleware

from services import participant_directory

logger = logging.getLogger(__name__)


def _message_of(update):
    return (getattr(update, "message", None)
            or getattr(update, "edited_message", None))


def _note_shop_window_message(message) -> None:
    """Feed the shop's chat-bottom cursor from the existing update stream.

    The shop only needs the latest message id per chat/topic to keep its
    interactive window at the true bottom; this reuses the same observation
    middleware that already records identity.  Fail-open: it can never break
    the update pipeline.
    """
    try:
        from handlers import shop_panel
        shop_panel.note_incoming_message(message)
    except Exception:      # noqa: BLE001 — observation is best effort
        logger.debug("[shop-panel] bottom cursor note skipped", exc_info=True)


class ParticipantObservationMiddleware(BaseMiddleware):
    """Record Telegram facts before the update reaches its routers."""

    async def __call__(self, handler, event, data):
        try:
            message = _message_of(event)
            if message is not None:
                await participant_directory.observe_message(message)
                _note_shop_window_message(message)
            else:
                chat_member = getattr(event, "chat_member", None)
                my_chat_member = getattr(event, "my_chat_member", None)
                if chat_member is not None:
                    await participant_directory.observe_chat_member(
                        chat_member, is_my=False)
                elif my_chat_member is not None:
                    await participant_directory.observe_chat_member(
                        my_chat_member, is_my=True)
        except Exception:      # noqa: BLE001 — observation never breaks chat
            logger.debug("[identity] update observation failed", exc_info=True)
        return await handler(event, data)


__all__ = ["ParticipantObservationMiddleware"]
