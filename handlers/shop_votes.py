"""EPIC-LIVING-PERSONALITY §7/§8.1 — Telegram-поверхность голосований.

Здесь только транспорт: команда/свободный текст → ``ShopModerationIntake``,
inline-кнопки предпросмотра, нативные ответы опроса и событийное правило
удаления новых сообщений. Никакой второй авторизации: владение сеансом и
предложением проверяет сервис, деньги и заказы — существующий магазин.

Роутер регистрируется рядом с ``shop_router`` (после него), поэтому команда
``/shop`` и остальные обработчики сохраняют приоритет; не-наши сообщения
возвращают ``UNHANDLED`` и продолжают штатную пропагацию.
"""
from __future__ import annotations

import asyncio
import time
import logging
from typing import Any

from aiogram import F, Router, types
from aiogram.dispatcher.event.bases import UNHANDLED

from services import shop_moderation_intent as moderation
from services import shop_votes as votes
from services import telegram_update_gate as update_gate
from services.shop_moderation_intake import (
    STATUS_CANCELLED,
    STATUS_CLARIFICATION,
    STATUS_ERROR,
    STATUS_EXPIRED,
    STATUS_NO_ACTION,
    STATUS_NOT_OWNER,
    STATUS_PREVIEW,
    STATUS_PURCHASED,
    STATUS_UNAVAILABLE,
)

logger = logging.getLogger(__name__)

shop_votes_router = Router(name="shop_votes")

_intake = None
_lifecycle = None

#: Reasons that mean the confirmed card no longer matches live commercial
#: state. The buyer must see the actual offer again, never a stale charge/free
#: run. Kept as the shared transport vocabulary of ``IntakeOutcome.reason``.
_MATERIAL_CHANGE_REASONS = frozenset(
    {"price_changed", "offer_changed", "preview_changed"})

#: Выбор товара — это ярлык витрины, а не классификатор намерения.
_PRODUCT_ALIASES: dict[str, str] = {
    "moderation": "moderation",
    "модерация": "moderation",
    "модерацию": "moderation",
    "personality_vote": "personality_vote",
    "решение": "personality_vote",
    "конфа": "personality_vote",
    "голосование": "personality_vote",
}


def setup_shop_votes(*, intake=None, lifecycle=None) -> None:
    global _intake, _lifecycle
    _intake = intake
    _lifecycle = lifecycle


def get_shop_intake():
    return _intake


def get_shop_lifecycle():
    return _lifecycle


def message_media_kind(message: types.Message) -> str:
    """Formal Telegram message kind for a standing delete obligation.

    The filter is a protocol property of the update, not a semantic phrase
    match: a photo is ``message.photo`` even if it also has a caption.
    """
    for attr in ("photo", "video", "document", "animation", "audio",
                 "voice", "video_note", "sticker"):
        if getattr(message, attr, None) is not None:
            return attr
    if getattr(message, "text", None) is not None:
        return "text"
    return "other"


def _reply_target(message: types.Message) -> moderation.ReplyTarget | None:
    reply = getattr(message, "reply_to_message", None)
    if reply is None:
        return None
    user = getattr(reply, "from_user", None)
    name = " ".join(filter(None, [
        str(getattr(user, "first_name", "") or ""),
        str(getattr(user, "last_name", "") or "")])).strip()
    untrusted = bool(
        getattr(reply, "sender_chat", None) is not None
        or getattr(reply, "forward_origin", None) is not None
        or getattr(reply, "forward_from", None) is not None
        or getattr(reply, "forward_from_chat", None) is not None
        or getattr(reply, "is_automatic_forward", False))
    return moderation.ReplyTarget(
        user_id=(int(user.id) if user is not None
                 and getattr(user, "id", None) and not untrusted else None),
        username=("" if untrusted else str(getattr(user, "username", "") or "")),
        name=("" if untrusted else name),
        message_id=int(getattr(reply, "message_id", 0) or 0) or None,
        message_date=(int(reply.date.timestamp())
                      if getattr(reply, "date", None) is not None
                      and callable(getattr(reply.date, "timestamp", None))
                      else None),
        thread_id=(int(getattr(reply, "message_thread_id", 0) or 0) or None),
        is_bot=bool(getattr(user, "is_bot", False)))


def _preview_keyboard(session_id: str, *, fingerprint: str = "",
                      free: bool = False, price: int = 0):
    # A new order is always a single-rule poll: the retired owner-confirmation
    # label must never be rendered, including for a stored pre-deploy preview.
    # The confirm label states the actual next action and exact charge.
    confirm = f"shopmod:ok:{session_id}"
    if fingerprint:
        confirm = f"{confirm}:{fingerprint}"
    confirm_label = ("Начать голосование" if free
                     else f"Оплатить {int(price)} ★")
    return types.InlineKeyboardMarkup(inline_keyboard=[[
        types.InlineKeyboardButton(
            text=confirm_label,
            callback_data=confirm)], [
        types.InlineKeyboardButton(
            text="Изменить",
            callback_data=f"shopmod:edit:{session_id}")], [
        types.InlineKeyboardButton(
            text="Отмена",
            callback_data=f"shopmod:no:{session_id}")]])


def _legacy_logical_suffix(session_id: str | None) -> str:
    if session_id:
        return f"moderation:{session_id}"
    return "moderation"


def _clarification_keyboard(session_id: str, preview,
                           revision: int | None = None) -> Any:
    preview = preview if isinstance(preview, dict) else {}
    sid = str(session_id or "")
    rev = int(revision or 0)
    rev_suffix = f":{rev}" if rev > 0 else ""
    rows: list[list[Any]] = []
    target_options = [item for item in (preview.get("target_options") or ())
                      if isinstance(item, dict) and item.get("id")]
    mode_options = [item for item in (preview.get("duration_mode_options") or ())
                    if isinstance(item, dict) and item.get("id")]
    action_options = [item for item in (preview.get("action_options") or ())
                      if isinstance(item, dict) and item.get("id")]
    duration_options = [item for item in (preview.get("duration_options") or ())
                        if isinstance(item, dict)
                        and (item.get("seconds") or item.get("indefinite"))]
    if target_options:
        row = []
        for item in target_options:
            row.append(types.InlineKeyboardButton(
                text=str(item.get("label") or "Участник")[:64],
                callback_data=f"shopmod:tgt:{sid}:{item['id']}{rev_suffix}"))
            if len(row) == 2:
                rows.append(row); row = []
        if row:
            rows.append(row)
    elif mode_options:
        row = []
        for item in mode_options:
            mode_id = str(item.get("id") or "")
            if mode_id == "cancel":
                data = f"shopmod:no:{sid}"
            else:
                data = f"shopmod:mode:{sid}:{mode_id}{rev_suffix}"
            row.append(types.InlineKeyboardButton(
                text=str(item.get("label") or mode_id)[:64],
                callback_data=data))
            if len(row) == 2:
                rows.append(row); row = []
        if row:
            rows.append(row)
    elif action_options:
        row = []
        for item in action_options:
            row.append(types.InlineKeyboardButton(
                text=str(item.get("label") or item["id"])[:64],
                callback_data=f"shopmod:act:{sid}:{item['id']}{rev_suffix}"))
            if len(row) == 2:
                rows.append(row); row = []
        if row:
            rows.append(row)
    elif duration_options:
        row = []
        for item in duration_options:
            seconds = int(item.get("seconds") or 0)
            tier_id = str(item.get("tier_id") or "")
            if rev > 0:
                data = (f"shopmod:dur:{sid}:{seconds}:"
                        f"{tier_id or '0'}:{rev}")
            else:
                data = f"shopmod:dur:{sid}:{seconds}"
                if tier_id:
                    data += f":{tier_id}"
            label = ("Бессрочно" if item.get("indefinite")
                     else str(item.get("label") or f"{seconds} с"))
            button_text = str(label)[:64]
            price = str(item.get("price_text") or "").strip()
            if price and price not in button_text:
                button_text = f"{button_text} — {price}"[:64]
            row.append(types.InlineKeyboardButton(
                text=button_text, callback_data=data))
            if len(row) == 2:
                rows.append(row); row = []
        if row:
            rows.append(row)
    if not rows:
        return None
    if rows[-1][-1].callback_data != f"shopmod:no:{sid}":
        rows.append([types.InlineKeyboardButton(
            text="Отмена", callback_data=f"shopmod:no:{sid}")])
    return types.InlineKeyboardMarkup(inline_keyboard=rows)


async def handle_shop_command(message: types.Message,
                              rest: list[str]) -> bool:
    """``/shop buy moderation <свободный текст>`` — legacy compatibility entry.

    Возвращает True, если сообщение относится к модерации/решению конфы и уже
    обработано здесь (ручной ввод id больше не поддерживается).

    The owner §6 editable card (per-field editing, in-place update) is the
    native panel path in ``handlers.shop_panel``. This hidden command keeps its
    whole-description flow but its confirm now carries the same material
    fingerprint, so a stale legacy card cannot confirm changed conditions.
    """
    intake = _intake
    if intake is None or not rest:
        return False
    product = _PRODUCT_ALIASES.get(str(rest[0]).strip().lower())
    if product is None:
        return False
    text = " ".join(rest[1:]).strip()
    from handlers.shop_panel import _bind_event_delivery, _source_chat_id
    await _bind_event_delivery(message)
    actor = message.from_user
    if actor is None:
        await _personal_send(message, "Не удалось определить покупателя.")
        return True
    outcome = await intake.describe(
        user_id=int(actor.id), chat_id=_source_chat_id(message),
        product_key=product, text=text, reply=_reply_target(message),
        entities=getattr(message, "entities", None))
    await _send_outcome(message, outcome)
    return True


async def _personal_send(message, text, *, reply_markup=None,
                         suffix: str = "", observer_text: str | None = None):
    from handlers.shop_panel import send_personal_message
    return await send_personal_message(
        message, text, reply_markup=reply_markup, logical_suffix=suffix,
        observer_text=observer_text)


def _prompt_message_id(sent) -> int:
    if sent is None:
        return 0
    return int(getattr(sent, "ephemeral_message_id", 0) or 0) or int(
        getattr(sent, "message_id", 0) or 0)


def _legacy_observer_summary(outcome) -> str:
    label = "Модерация"
    status = str(getattr(outcome, "status", "") or "")
    if status == STATUS_PREVIEW:
        return f"Услуга: {label}.\nУсловия выбраны. Ожидается подтверждение."
    if status == STATUS_CLARIFICATION:
        return f"Услуга: {label}.\nОжидается уточнение условий."
    if status == STATUS_PURCHASED:
        return f"Услуга: {label}.\nОформление завершено."
    if status == STATUS_CANCELLED:
        return f"Услуга: {label}.\nОформление отменено."
    if status == STATUS_EXPIRED:
        return f"Услуга: {label}.\nОформление истекло."
    if status == STATUS_NO_ACTION:
        return f"Услуга: {label}.\nДействие не требуется."
    if status == STATUS_UNAVAILABLE:
        return f"Услуга: {label}.\nОформление временно недоступно."
    return f"Услуга: {label}.\nОформление обновлено."


async def _send_outcome(message: types.Message, outcome) -> None:
    intake = _intake
    from services import shop_panel as panel_service
    sid = str(getattr(outcome, "session_id", "") or "")
    suffix = _legacy_logical_suffix(sid)
    observer_text = _legacy_observer_summary(outcome)
    if outcome.status == STATUS_PREVIEW:
        preview = outcome.preview or {}
        known, is_free, shown_price = panel_service.preview_conditions(preview)
        if not known:
            keyboard = types.InlineKeyboardMarkup(inline_keyboard=[[
                types.InlineKeyboardButton(
                    text="Обновить",
                    callback_data=f"shopmod:refresh:{sid}")], [
                types.InlineKeyboardButton(
                    text="Отмена", callback_data=f"shopmod:no:{sid}")]])
            sent = await _personal_send(
                message, outcome.text, reply_markup=keyboard, suffix=suffix,
                observer_text=observer_text)
            if sent is not None and outcome.session_id:
                await intake.set_prompt_message(
                    outcome.session_id, _prompt_message_id(sent))
            return
        sent = await _personal_send(
            message, outcome.text,
            reply_markup=_preview_keyboard(
                outcome.session_id,
                fingerprint=str(preview.get("fingerprint") or ""),
                free=bool(is_free), price=int(shown_price or 0)),
            suffix=suffix, observer_text=observer_text)
        if sent is not None and outcome.session_id:
            await intake.set_prompt_message(
                outcome.session_id, _prompt_message_id(sent))
        return
    if outcome.status == STATUS_CLARIFICATION:
        keyboard = _clarification_keyboard(
            sid, outcome.preview or {},
            revision=int(getattr(outcome, "revision", 0) or 0))
        sent = await _personal_send(
            message, outcome.question or outcome.text,
            reply_markup=keyboard, suffix=suffix,
            observer_text=observer_text)
        if sent is not None and intake is not None and outcome.session_id:
            await intake.set_prompt_message(
                outcome.session_id, _prompt_message_id(sent))
        return
    if outcome.status == STATUS_NO_ACTION:
        keyboard = types.InlineKeyboardMarkup(inline_keyboard=[[
            types.InlineKeyboardButton(
                text="Закрыть", callback_data=f"shopmod:no:{sid}")]])
        await _personal_send(
            message, outcome.text, reply_markup=keyboard, suffix=suffix,
            observer_text=observer_text)
        return
    if outcome.status in (STATUS_UNAVAILABLE, STATUS_EXPIRED,
                          STATUS_NOT_OWNER):
        await _personal_send(message, outcome.text or "Сейчас недоступно.",
                             suffix=suffix, observer_text=observer_text)
        return
    if outcome.status == STATUS_PURCHASED:
        await _personal_send(message, outcome.text or "Заказ создан.",
                             suffix=suffix, observer_text=observer_text)
        return
    await _personal_send(message, "Опиши действие иначе.",
                         suffix=suffix, observer_text=observer_text)


@shop_votes_router.callback_query(F.data.startswith("shopmod:"))
async def shopmod_callback(callback: types.CallbackQuery) -> None:
    parts = str(callback.data or "").split(":")
    action = parts[1] if len(parts) >= 3 else ""
    selection_actions = {"tgt", "mode", "act", "dur", "refresh"}
    if action in selection_actions:
        if (action == "tgt" and len(parts) not in (4, 5)) \
                or (action in ("mode", "act") and len(parts) not in (4, 5)) \
                or (action == "refresh" and len(parts) != 3) \
                or (action == "dur" and len(parts) not in (4, 5, 6)):
            await callback.answer("Не удалось распознать действие.")
            return
    elif len(parts) not in (3, 4):
        await callback.answer("Не удалось распознать действие.")
        return
    target_id = parts[2] if len(parts) >= 3 else ""
    fingerprint = parts[3] if len(parts) == 4 and action not in (
        selection_actions - {"refresh"}) else ""
    selection_revision = None
    if action in ("tgt", "mode", "act") and len(parts) == 5:
        if not str(parts[4]).isdigit():
            await callback.answer("Не удалось распознать действие.")
            return
        selection_revision = int(parts[4])
    elif action == "dur" and len(parts) == 6:
        if not str(parts[5]).isdigit():
            await callback.answer("Не удалось распознать действие.")
            return
        selection_revision = int(parts[5])
    actor = callback.from_user
    from handlers.shop_panel import (
        _bind_event_delivery, _source_chat_id, callback_delivery_rejection,
    )
    if actor is None:
        await callback.answer("Не удалось определить пользователя.")
        return
    rejected = await callback_delivery_rejection(callback, int(actor.id))
    if rejected:
        await callback.answer(rejected, show_alert=True)
        return
    event_delivery = await _bind_event_delivery(callback)
    if event_delivery is not None and event_delivery.recipient_role != "buyer":
        await callback.answer("Это копия для администратора.", show_alert=True)
        return
    chat_id = _source_chat_id(callback)
    intake = _intake
    lifecycle = _lifecycle
    if action in ("tgt", "mode", "act", "dur", "refresh"):
        if intake is None:
            await callback.answer("Магазин временно недоступен.")
            return
        try:
            if action == "tgt":
                outcome = await intake.select_target(
                    user_id=int(actor.id), chat_id=chat_id,
                    session_id=target_id, target_user_id=int(parts[3]),
                    expected_revision=selection_revision)
            elif action == "mode":
                outcome = await intake.select_term_mode(
                    user_id=int(actor.id), chat_id=chat_id,
                    session_id=target_id, mode=str(parts[3]),
                    expected_revision=selection_revision)
            elif action == "act":
                outcome = await intake.edit_field(
                    user_id=int(actor.id), chat_id=chat_id,
                    session_id=target_id, field="action",
                    capability=str(parts[3]),
                    expected_revision=selection_revision)
            elif action == "dur":
                seconds = int(parts[3])
                if len(parts) == 5:
                    tier_id = parts[4] or None
                elif len(parts) == 6:
                    tier_id = None if parts[4] in ("", "0") else parts[4]
                else:
                    tier_id = None
                outcome = await intake.edit_field(
                    user_id=int(actor.id), chat_id=chat_id,
                    session_id=target_id, field="duration",
                    duration_seconds=(None if seconds == 0 else seconds),
                    indefinite=(seconds == 0), tier_id=tier_id,
                    expected_revision=selection_revision)
            else:
                outcome = await intake.refresh_preview(
                    user_id=int(actor.id), chat_id=chat_id,
                    session_id=target_id)
        except Exception:      # noqa: BLE001 — honest retry, no false success
            logger.warning("[shop-votes] legacy selection failed",
                           exc_info=True)
            await callback.answer("Не удалось применить выбор. Попробуй ещё "
                                  "раз.", show_alert=True)
            return
        if outcome.status == STATUS_NOT_OWNER:
            await callback.answer(
                outcome.text[:180] or "Оформление принадлежит другому "
                                      "покупателю.", show_alert=True)
            return
        await _send_outcome(callback, outcome)
        if outcome.status in (STATUS_UNAVAILABLE, STATUS_ERROR):
            await callback.answer(outcome.text[:180], show_alert=True)
        else:
            await callback.answer()
        return
    if action == "cancel":
        if lifecycle is None:
            await callback.answer("Отмена сейчас недоступна.")
            return
        result = await lifecycle.cancel(target_id,
                                        actor_user_id=int(actor.id))
        if result.ok:
            await callback.answer("Предложение отменено.")
            await _strip_buttons(callback)
            await _revoke_legacy_window(callback, target_id)
        elif result.reason == "not_owner":
            await callback.answer(
                "Отменить может только покупатель, создавший предложение.",
                show_alert=True)
        else:
            await callback.answer(
                "Предложение уже нельзя отменить — оно завершено.",
                show_alert=True)
        return
    if action in ("ownerok", "ownerno"):
        if lifecycle is None:
            await callback.answer("Подтверждение сейчас недоступно.")
            return
        result = await lifecycle.owner_decision(
            target_id, actor_user_id=int(actor.id), chat_id=chat_id,
            approve=(action == "ownerok"))
        if result.ok:
            if action == "ownerok" and not result.executed:
                await callback.answer(
                    "Подтверждено, но действие не выполнено. Проверь "
                    "статус заказа.", show_alert=True)
            else:
                await callback.answer(
                    "Действие подтверждено." if action == "ownerok"
                    else "Действие отклонено.")
            await _strip_buttons(callback)
        elif result.reason == "not_owner":
            await callback.answer(
                "Подтвердить или отклонить действие может только владелец "
                "группы.", show_alert=True)
        elif result.reason == "owner_unverified":
            await callback.answer(
                "Не удалось проверить владельца группы. Попробуй позже.",
                show_alert=True)
        elif result.reason in ("not_pending", "expired"):
            await callback.answer(
                "Предложение уже завершено или срок подтверждения истёк.",
                show_alert=True)
        elif result.reason == "wrong_chat":
            await callback.answer(
                "Это предложение относится к другому чату.", show_alert=True)
        else:
            await callback.answer("Подтверждение сейчас недоступно.",
                                  show_alert=True)
        return
    if intake is None:
        await callback.answer("Магазин временно недоступен.")
        return
    if action == "ok":
        outcome = await intake.confirm(
            user_id=int(actor.id), chat_id=chat_id, session_id=target_id,
            expected_fingerprint=fingerprint)
        if outcome.status == STATUS_NOT_OWNER:
            # A foreign click must not alter the initiator's card: removing its
            # keyboard would let any participant block the real buyer.  Refuse
            # with an alert and leave the shared card exactly as it was.
            await callback.answer(
                outcome.text[:180] or "Подтвердить может только автор "
                                      "предложения.", show_alert=True)
            return
        if (outcome.status == STATUS_UNAVAILABLE
                and outcome.reason in _MATERIAL_CHANGE_REASONS):
            # The clicked card no longer matches the server offer (or was an
            # unbound legacy button with no fingerprint). Do not confirm/charge
            # it: show the actual current offer with a fresh fingerprint and
            # require a new confirmation.
            fresh = await intake.refresh_preview(
                user_id=int(actor.id), chat_id=chat_id, session_id=target_id)
            if fresh.status == STATUS_NOT_OWNER:
                await callback.answer(
                    fresh.text[:180] or "Подтвердить может только автор "
                                        "предложения.", show_alert=True)
                return
            await _strip_buttons(callback)
            await _send_outcome(callback.message, fresh)
            await callback.answer(outcome.text[:180] or "Условия изменились.",
                                  show_alert=True)
            return
        await callback.answer(outcome.text[:180] or "Обрабатываю.")
        if outcome.status in (STATUS_PURCHASED, STATUS_UNAVAILABLE,
                              STATUS_EXPIRED):
            await _strip_buttons(callback)
        return
    if action == "no":
        outcome = await intake.cancel(
            user_id=int(actor.id), chat_id=chat_id, session_id=target_id)
        if outcome.status == STATUS_NOT_OWNER:
            # Same ownership boundary for cancel: keep the author's card.
            await callback.answer(
                outcome.text[:180] or "Отменить может только автор "
                                      "предложения.", show_alert=True)
            return
        await callback.answer(outcome.text[:180] or "Отменено.")
        if outcome.status in (STATUS_CANCELLED, STATUS_PURCHASED):
            await _strip_buttons(callback)
        if outcome.status == STATUS_CANCELLED:
            await _revoke_legacy_window(callback, target_id)
        return
    if action == "edit":
        outcome = await intake.begin_edit(
            user_id=int(actor.id), chat_id=chat_id, session_id=target_id)
        if outcome is None:
            await callback.answer("Это предложение принадлежит другому "
                                  "покупателю.", show_alert=True)
            return
        from handlers.shop_panel import send_personal_message
        sent = await send_personal_message(
            callback, "Опиши действие заново одним сообщением ответом на это.",
            logical_suffix=_legacy_logical_suffix(target_id),
            observer_text="Услуга: Модерация.\nОформление обновлено.")
        if sent is not None:
            await intake.set_prompt_message(
                target_id, _prompt_message_id(sent))
        await callback.answer("Опиши действие заново.")
        return
    await callback.answer("Неизвестное действие.")


async def _strip_buttons(callback: types.CallbackQuery) -> None:
    try:
        from handlers.shop_panel import clear_personal_buttons
        await clear_personal_buttons(callback)
    except Exception:      # noqa: BLE001 — сообщение могло быть удалено
        pass


async def _revoke_legacy_window(target, session_id: str) -> None:
    try:
        from handlers import shop_panel as ph
        from services import shop_window_delivery as wd
        bot = ph._bot_of(target)
        user = getattr(target, "from_user", None)
        if bot is None or user is None:
            return
        chat_id = ph._source_chat_id(target) or int(user.id)
        logical = (f"legacy:{int(chat_id)}:{int(user.id)}:"
                   f"{_legacy_logical_suffix(session_id)}")
        await wd.revoke_logical_window(
            ph._sessions, bot, logical, delete_now=True)
    except Exception:      # noqa: BLE001 — cleanup is best effort
        logger.info("[shop-votes] legacy window revoke failed", exc_info=True)


@shop_votes_router.poll_answer()
async def shop_vote_answer(answer: types.PollAnswer,
                           event_update: types.Update | None = None) -> None:
    update_id = (int(event_update.update_id)
                 if event_update is not None else None)
    committed = False
    try:
        lifecycle = _lifecycle
        if lifecycle is None:
            committed = True
            return
        if getattr(answer, "voter_chat", None) is not None:
            # Голос от имени чата/канала не даёт проверяемой user identity.
            committed = True
            return
        user = getattr(answer, "user", None)
        if user is None or getattr(user, "id", None) is None:
            committed = True
            return
        poll_id = str(answer.poll_id)
        user_id = int(user.id)
        option_ids = tuple(int(item) for item in (answer.option_ids or ()))
        # Offload the atomic SQLite ballot transaction off the event loop so a
        # shop write/reconciliation cannot delay callback intake. Monotonic
        # nanoseconds preserve arrival order for stale duplicate detection.
        update_order = time.time_ns()
        runner = getattr(lifecycle, "run_async", None)
        if callable(runner):
            await runner(
                "record_ballot", poll_id, user_id=user_id,
                option_ids=option_ids, update_order=update_order)
        else:
            await asyncio.to_thread(
                lifecycle.record_ballot, poll_id, user_id=user_id,
                option_ids=option_ids, update_order=update_order)
        committed = True
    finally:
        update_gate.confirm(update_id, ok=committed)


@shop_votes_router.poll()
async def shop_vote_closed(poll: types.Poll,
                           event_update: types.Update | None = None) -> None:
    """Достоверный closed update: сохранить итог до возможного stopPoll."""
    update_id = (int(event_update.update_id)
                 if event_update is not None else None)
    committed = False
    try:
        lifecycle = _lifecycle
        if lifecycle is None or not bool(getattr(poll, "is_closed", False)):
            committed = True
            return
        poll_id = str(getattr(poll, "id", "") or "")
        native_options = None
        raw_options = getattr(poll, "options", None)
        if raw_options is not None:
            try:
                values = [int(getattr(item, "voter_count", 0) or 0)
                          for item in raw_options]
                if len(values) == 2 and all(value >= 0 for value in values):
                    native_options = values
            except (TypeError, ValueError):
                native_options = None
        kwargs: dict = {
            "native_total": int(getattr(poll, "total_voter_count", 0) or 0),
        }
        if native_options is not None:
            kwargs["native_options"] = native_options
        # Offload lookup + durable closed snapshot (with its own lock
        # spool/retry) off the event loop, matching poll_answer intake.
        runner = getattr(lifecycle, "run_async", None)
        if callable(runner):
            await runner("record_poll_closed", poll_id, **kwargs)
        else:
            await asyncio.to_thread(
                lifecycle.record_poll_closed, poll_id, **kwargs)
        committed = True
    finally:
        update_gate.confirm(update_id, ok=committed)


@shop_votes_router.message()
async def shop_vote_message(message: types.Message) -> Any:
    intake = _intake
    lifecycle = _lifecycle
    reply = getattr(message, "reply_to_message", None)
    if (intake is not None and reply is not None and message.from_user
            and message.text):
        prompt_message_id = int(
            getattr(reply, "ephemeral_message_id", 0) or 0) \
            or int(getattr(reply, "message_id", 0) or 0)
        outcome = await intake.continue_reply(
            chat_id=int(message.chat.id),
            prompt_message_id=prompt_message_id,
            user_id=int(message.from_user.id), text=message.text,
            reply=_reply_target(message))
        if outcome is not None:
            await _send_outcome(message, outcome)
            return None
    _ingress_active = False
    try:
        from services import event_ingress as _event_ingress
        _ingress_active = bool(_event_ingress.configured())
    except Exception:
        _ingress_active = False
    if (not _ingress_active and lifecycle is not None
            and message.from_user is not None
            and int(message.chat.id) < 0):
        event_time = None
        date = getattr(message, "date", None)
        stamp = getattr(date, "timestamp", None)
        if callable(stamp):
            try:
                event_time = int(stamp())
            except (TypeError, ValueError, OSError):
                event_time = None
        kwargs = {
            "chat_id": int(message.chat.id),
            "user_id": int(message.from_user.id),
            "message_id": int(message.message_id),
            "media_kind": message_media_kind(message),
        }
        if event_time is not None:
            kwargs["event_time"] = event_time
        try:
            await lifecycle.handle_message(**kwargs)
        except Exception:      # noqa: BLE001 — правило не ломает обработку
            logger.warning("[shop-vote] rule handling failed", exc_info=True)
    return UNHANDLED


__all__ = [
    "get_shop_intake", "get_shop_lifecycle", "handle_shop_command",
    "setup_shop_votes", "shop_votes_router",
]
