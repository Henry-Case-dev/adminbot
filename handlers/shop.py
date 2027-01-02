"""EPIC-SHOP-01 — Telegram-адаптер магазина.

Тонкий слой: только извлечение полей update и один ответ. Вся проверка,
идемпотентность и durable-запись — в ``services.shop_service``. Сетевые
ошибки Telegram не превращаются в «оплачено»: успех — только подтверждённый
``successful_payment``; ``invoiceClosed`` здесь не обрабатывается вообще.

Регистрация: ``setup_shop(service)`` в bot wiring + ``shop_router``.
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import F, Router, types
from aiogram.filters import Command

from handlers.shop_avatar import (
    get_avatar_shop,
    send_avatar_preview,
)
from services.shop_avatar_effect import (
    AvatarAdminRequired,
    AvatarBaselineUnavailable,
    AvatarMembershipDenied,
    AvatarNotFree,
    AvatarPurchaseError,
    AvatarSourceMissing,
)
from services import shop_outcome_reaction as outcome_reaction
from services.shop_orders import OrderStatus
from services.shop_service import (
    AdminRequired,
    NoInvoiceRequired,
    PaymentHandlingResult,
    PurchaseResult,
    ShopPaymentService,
)
from services.shop_task_plan import (
    PlanClarificationRequired,
    TaskPlanUnavailable,
)
from services.stars_payments import PaymentConfigError

logger = logging.getLogger(__name__)

shop_router = Router(name="shop")
_shop_service: ShopPaymentService | None = None
_reaction_llm = None


def setup_shop(service: ShopPaymentService, *, llm=None) -> None:
    global _shop_service, _reaction_llm
    _shop_service = service
    _reaction_llm = llm


async def _react_to_purchase(message, order) -> None:
    """Optional in-character line after a confirmed purchase.

    The deterministic payment text was already sent; this only adds the
    personality line.  Invoice-only checkouts are skipped by
    ``purchase_confirmed``; a replayed payment update never triggers a second
    line because the caller checks ``notify``.
    """
    if order is None or _reaction_llm is None \
            or not outcome_reaction.purchase_reaction_allowed(order) \
            or not outcome_reaction.purchase_confirmed(order):
        return
    bot = getattr(message, "bot", None)
    if bot is None:
        return
    try:
        await outcome_reaction.react_to_outcome(
            bot, order, outcome_reaction.OUTCOME_PURCHASED,
            llm=_reaction_llm)
    except Exception:      # noqa: BLE001 — reaction is optional
        logger.info("[shop] outcome reaction skipped", exc_info=True)


def get_shop_service() -> ShopPaymentService | None:
    return _shop_service


@shop_router.pre_checkout_query()
async def shop_pre_checkout(query: types.PreCheckoutQuery) -> None:
    service = _shop_service
    if service is None:
        await query.answer(ok=False,
                           error_message="Магазин временно недоступен")
        return
    try:
        # Telegram требует ответ ≤10 с. Внутри только локальные чтения и
        # криптография; ограничиваем ожидание, чтобы зависший store не
        # оставил pre-checkout без ответа.
        await asyncio.wait_for(
            service.handle_pre_checkout(
                query_id=str(query.id),
                payer_user_id=int(query.from_user.id),
                currency=str(query.currency),
                total_amount=int(query.total_amount),
                invoice_payload=str(query.invoice_payload)),
            timeout=8.0)
    except asyncio.TimeoutError:
        logger.warning("[shop] pre-checkout store timeout")
        try:
            await query.answer(ok=False,
                               error_message="Не удалось проверить счёт")
        except Exception:      # noqa: BLE001
            logger.warning("[shop] pre-checkout answer failed", exc_info=True)
    except Exception:      # noqa: BLE001 — Telegram обязан получить ответ
        logger.warning("[shop] pre-checkout handler error", exc_info=True)
        try:
            await query.answer(ok=False,
                               error_message="Не удалось проверить счёт")
        except Exception:      # noqa: BLE001
            logger.warning("[shop] pre-checkout answer failed", exc_info=True)


@shop_router.message(F.successful_payment)
async def shop_successful_payment(message: types.Message) -> None:
    service = _shop_service
    payment = message.successful_payment
    if service is None or payment is None:
        return
    payer = message.from_user.id if message.from_user else 0
    try:
        result = await service.handle_successful_payment(
            payer_user_id=int(payer), chat_id=message.chat.id,
            currency=str(payment.currency),
            total_amount=int(payment.total_amount),
            invoice_payload=str(payment.invoice_payload),
            charge_id=str(payment.telegram_payment_charge_id),
            provider_charge_id=payment.provider_payment_charge_id,
            paid_at=message.date)
    except Exception:      # noqa: BLE001 — не теряем факт оплаты молча
        logger.warning("[shop] successful_payment handler error",
                       exc_info=True)
        await _reply(message, "Оплата получена, но подтверждение не "
                              "завершилось. Напиши /paysupport.")
        return
    if result.notify:
        await _reply(message, _payment_user_text(result))
        if result.outcome in ("credited", "replayed") and result.enqueued:
            await _react_to_purchase(message, result.order)


@shop_router.message(Command("shop"))
async def shop_command(message: types.Message) -> None:
    """Legacy alias. `/shop`/`/shop list` → нативная панель.

    Панель — основная поверхность; технический `/shop buy ...` сохранён
    только как скрытый совместимый путь и не является основным UX.
    """
    service = _shop_service
    if service is None:
        await _reply(message, "Магазин временно недоступен.")
        return
    actor = message.from_user
    if actor is None:
        await _reply(message, "Не удалось определить покупателя.")
        return
    args = (message.text or message.caption or "").split()
    rest = args[1:]
    if not rest or rest[0].lower() in ("list", "список"):
        from handlers.shop_panel import open_shop_panel
        await open_shop_panel(message)
        return
    if rest[0].lower() in ("buy", "купить"):
        rest = rest[1:]
    if not rest:
        from handlers.shop_panel import open_shop_panel
        await open_shop_panel(message)
        return
    # §7.2: модерация и решение конфы — только свободный текст (reply +
    # описание), без ручного ввода типа действия и числовых id.
    from handlers.shop_votes import handle_shop_command
    if await handle_shop_command(message, rest):
        return
    product, hours, target, error = _parse_shop_args(rest)
    if error is not None:
        await _reply(message, error)
        return
    if product == "task":
        # Topic scope is trusted server context from the source message, not
        # a command argument; carry it for the pre-payment plan compiler.
        from handlers import shop_panel as _panel_handler
        thread_id = _panel_handler.thread_scope_of(message)
        if thread_id is not None:
            target = {**(target or {}), "thread_id": int(thread_id)}
    if product in ("avatar", "аватар"):
        # SHOP-AVATAR-SLICE: the avatar needs a real chosen image before a
        # quote/invoice; /shop buy avatar without one asks for it instead of
        # creating an unexecutable paid order.
        await _avatar_checkout(message, hours=hours, mode="user")
        return
    free = await _request_is_free(
        service, product, user_id=int(actor.id),
        chat_id=int(message.chat.id))
    try:
        result = await service.start_purchase(
            product, user_id=int(actor.id), chat_id=message.chat.id,
            duration_seconds=(hours * 3600 if hours else None),
            target=target)
    except PaymentConfigError:
        await _reply(message, "Запуск временно недоступен." if free else
                     "Платная покупка временно недоступна.")
        return
    except AdminRequired:
        await _reply(message, "Для бесплатного админ-запуска нужен "
                              "глобальный администратор.")
        return
    except NoInvoiceRequired:
        # The product is free by definition here: no invoice/settlement.
        await _reply(message, "Для этого товара оформление не требуется.")
        return
    except PlanClarificationRequired as exc:
        # SHOP-PREPAY-CLARIFY-01: the pre-payment planner needs a user-known
        # parameter. Resume in the same durable panel card; nothing is
        # charged and no order exists yet.
        from handlers.shop_panel import open_task_clarification
        data = target if isinstance(target, dict) else {}
        text = ""
        for key in ("text", "source_text", "core_text", "description",
                    "request", "prompt"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                text = value.strip()
                break
        opened = await open_task_clarification(
            message, text=text,
            duration_seconds=(hours * 3600 if hours else 0),
            question=exc.question, parameter=exc.parameter,
            options=getattr(exc, "options", ()) or ())
        if not opened:
            await _reply(
                message, exc.question or
                "Уточни недостающую деталь поручения.")
        return
    except TaskPlanUnavailable:
        await _reply(message, "Не удалось собрать поручение по описанию. "
                              "Измени формулировку.")
        return
    except Exception as exc:      # noqa: BLE001 — no stack trace to chat
        logger.info("[shop] checkout rejected | product=%s | reason=%s",
                    product, exc.__class__.__name__)
        await _reply(message, _checkout_rejection_text(exc, free=free))
        return
    await _reply(message, _purchase_text(result))
    if result.free_result is not None and result.free_result.enqueued:
        await _react_to_purchase(message, result.free_result.order)


async def _avatar_checkout(message: types.Message, *, hours: int | None,
                           mode: str) -> None:
    """SHOP-AVATAR-SLICE: preview before any invoice/charge."""
    avatar = get_avatar_shop()
    if avatar is None:
        await _reply(message, "Смена аватара временно недоступна.")
        return
    actor = message.from_user
    if actor is None:
        await _reply(message, "Не удалось определить покупателя.")
        return
    try:
        preview = await avatar.prepare_from_message(
            message, user_id=int(actor.id), chat_id=message.chat.id,
            duration_seconds=(hours * 3600 if hours else None), mode=mode)
    except AvatarSourceMissing:
        await _reply(message, "Пришли изображение для аватара: отправь "
                              "фото или ответь им на команду.")
        return
    except AvatarBaselineUnavailable as exc:
        await _reply(message, exc.message)
        return
    except AvatarMembershipDenied as exc:
        await _reply(message, exc.message)
        return
    except AvatarAdminRequired as exc:
        await _reply(message, exc.message)
        return
    except AvatarNotFree as exc:
        await _reply(message, exc.message)
        return
    except AvatarPurchaseError as exc:
        await _reply(message, exc.message)
        return
    except Exception as exc:      # noqa: BLE001 — no technical ids to chat
        logger.info("[avatar] preview rejected | mode=%s | reason=%s",
                    mode, exc.__class__.__name__)
        await _reply(message, _checkout_rejection_text(exc))
        return
    delivered = await send_avatar_preview(message, preview)
    if not delivered:
        await _reply(message, "Не удалось открыть предпросмотр. "
                              "Открой /shop, чтобы продолжить.")


def _parse_shop_args(rest: list[str]) -> tuple[str, int | None, dict | None,
                                              str | None]:
    product = rest[0].strip().lower()
    hours: int | None = None
    target: dict = {}
    tokens = list(rest[1:])
    index = 0
    while index < len(tokens):
        value = tokens[index].strip()
        index += 1
        if not value:
            continue
        if hours is None and value.isdigit():
            hours = int(value)
            if hours <= 0:
                return product, None, None, "Срок задаётся целым числом часов."
            continue
        if "=" not in value:
            return product, None, None, (
                "Цель задаётся парами key=value, например user_id=123.")
        key, raw = value.split("=", 1)
        key = key.strip()
        raw = raw.strip()
        if not key:
            return product, None, None, "Пустое значение цели."
        if key == "prompt":
            # Prompt — свободный пользовательский текст: всё оставшееся после
            # `prompt=` относится к запросу, а не требует key=value на слово.
            tail = [token.strip() for token in tokens[index:]
                    if token.strip()]
            combined = " ".join([raw] + tail).strip()
            if not combined:
                return product, None, None, "Пустое значение цели."
            target[key] = combined
            break
        if not raw:
            return product, None, None, "Пустое значение цели."
        if key in ("user_id", "message_id"):
            if not raw.lstrip("-").isdigit():
                return product, None, None, f"{key} должен быть числом."
            target[key] = int(raw)
        elif key == "action":
            target[key] = raw
        elif key in ("chat_id", "thread_id"):
            # Клиент не назначает область/тему: они берутся из update.
            continue
        else:
            target[key] = raw
    return product, hours, (target or None), None


def _purchase_text(result: PurchaseResult) -> str:
    if result.invoice is not None:
        return (f"Счёт на {result.invoice.amount_xtr} ★ выставлен. "
                "После оплаты заказ запустится автоматически.")
    if result.free_result is not None:
        return _free_user_text(result.free_result)
    return "Заказ создан, но запуск не подтверждён. Напиши /paysupport."


async def _request_is_free(service, product, *, user_id: int,
                           chat_id: int) -> bool:
    """Best-effort actual free basis for a legacy checkout refusal text.

    A valid configured zero price is free for everyone and a verified owner
    privilege waives a valid paid price; missing/invalid required pricing is
    a configuration error, not free, and unknown stays not-free.
    """
    try:
        catalog = await service.catalog_for(chat_id)
        effective = catalog.effective(product)
    except Exception:      # noqa: BLE001 — unknown is not free
        return False
    try:
        configured = effective.price_state.value == "configured"
    except Exception:      # noqa: BLE001 — unknown state is not free
        return False
    if not configured:
        return False
    try:
        if int(effective.price_xtr or 0) == 0:
            return True
    except (TypeError, ValueError):
        return False
    try:
        if await service.grants.is_global_admin(user_id, chat_id):
            return True
    except Exception:      # noqa: BLE001 — no grants read means "not proven"
        pass
    return False


def _checkout_rejection_text(exc: Exception, *, free: bool = False) -> str:
    from services import shop_catalog
    if isinstance(exc, shop_catalog.OfferUnavailable):
        reasons = {r.value for r in exc.reasons}
        if "slot_occupied" in reasons:
            if free:
                return ("Слот занят: сначала завершится текущая сессия.")
            return "Слот занят: сначала завершится текущая платная сессия."
        if "vote_unavailable" in reasons:
            return "Голосование сейчас недоступно в этом чате."
        if "target_unavailable" in reasons:
            return "Нужно описать действие обычным сообщением."
        if "invalid_duration" in reasons:
            return "Такой срок для этого товара недоступен. Назовите другой."
        if "not_permitted" in reasons:
            return "Покупка недоступна: нужно быть участником этой беседы."
        if "invalid_price" in reasons or "price_missing" in reasons:
            return ("Цена настроена некорректно. Нужна настройка "
                    "администратора.")
        if "action_price_missing" in reasons:
            return ("Не настроена цена разового действия. Нужна настройка "
                    "администратора.")
        if "executor_unavailable" in reasons:
            return ("Услуга временно недоступна: исполнитель пока не "
                    "подключён.")
        return "Товар сейчас недоступен для покупки."
    return "Не удалось начать покупку."


@shop_router.message(Command("paysupport"))
async def shop_paysupport(message: types.Message) -> None:
    service = _shop_service
    args = (message.text or message.caption or "").split(maxsplit=1)
    order_id = args[1].strip() if len(args) > 1 else None
    if service is None:
        await _reply(message, "Поддержка магазина временно недоступна.")
        return
    actor = getattr(message, "from_user", None)
    await _reply(message, await service.paysupport_text(
        order_id=order_id,
        requesting_user_id=(int(actor.id) if actor is not None else None)))


@shop_router.message(Command("shop_admin"))
async def shop_admin_free(message: types.Message) -> None:
    service = _shop_service
    if service is None:
        await _reply(message, "Магазин временно недоступен.")
        return
    args = (message.text or message.caption or "").split()
    if len(args) < 2:
        await _reply(message, "Использование: /shop_admin <товар> [часы]")
        return
    product, hours = args[1], None
    if len(args) > 2:
        try:
            hours = max(1, int(args[2]))
        except ValueError:
            await _reply(message, "Срок задаётся целым числом часов.")
            return
    if product in ("avatar", "аватар"):
        await _avatar_checkout(message, hours=hours, mode="admin")
        return
    try:
        result = await service.admin_execute(
            product, user_id=message.from_user.id,
            chat_id=message.chat.id,
            duration_seconds=(hours * 3600 if hours else None))
    except AdminRequired:
        await _reply(message, "Недоступно: нужен глобальный администратор.")
        return
    except Exception:      # noqa: BLE001 — no stack trace to chat
        logger.info("[shop] admin free path rejected", exc_info=True)
        await _reply(message, "Не удалось запустить.")
        return
    await _reply(message, _free_user_text(result))


@shop_router.message(Command("shop_free"))
async def shop_free(message: types.Message) -> None:
    service = _shop_service
    if service is None:
        await _reply(message, "Магазин временно недоступен.")
        return
    args = (message.text or message.caption or "").split()
    if len(args) < 2:
        await _reply(message, "Использование: /shop_free <товар> [часы]")
        return
    product, hours = args[1], None
    if len(args) > 2:
        try:
            hours = max(1, int(args[2]))
        except ValueError:
            await _reply(message, "Срок задаётся целым числом часов.")
            return
    if product in ("avatar", "аватар"):
        await _avatar_checkout(message, hours=hours, mode="free")
        return
    try:
        result = await service.start_free_user(
            product, user_id=message.from_user.id,
            chat_id=message.chat.id,
            duration_seconds=(hours * 3600 if hours else None))
    except NoInvoiceRequired:
        await _reply(message, "Этот товар не бесплатный. Создайте счёт.")
        return
    except Exception:      # noqa: BLE001
        logger.info("[shop] free path rejected", exc_info=True)
        await _reply(message, "Не удалось запустить.")
        return
    await _reply(message, _free_user_text(result))


@shop_router.message(Command("shop_reconcile"))
async def shop_reconcile(message: types.Message) -> None:
    """Admin-only read-only сверка с getStarTransactions (без мутаций)."""
    service = _shop_service
    if service is None:
        await _reply(message, "Магазин временно недоступен.")
        return
    actor = message.from_user
    try:
        allowed = bool(actor is not None and await service.grants.is_global_admin(
            int(actor.id), message.chat.id))
    except Exception:      # noqa: BLE001 — ACL unavailable means deny
        allowed = False
    if not allowed:
        await _reply(message, "Недоступно: нужен глобальный администратор.")
        return
    try:
        report = await service.reconcile_star_transactions()
    except Exception:      # noqa: BLE001 — no stack trace / no secret in chat
        logger.warning("[shop] star reconciliation failed", exc_info=True)
        await _reply(message, "Сверка не удалась. Секрет/доступ Telegram "
                              "проверь в логах.")
        return
    await _reply(message, report.summary_text())


def _payment_user_text(result: PaymentHandlingResult) -> str:
    outcome = result.outcome
    if outcome in ("credited", "replayed") and result.enqueued:
        return "Оплата получена. Запускаю заказ."
    if outcome in ("late_payment", "duplicate_charge", "unsolicited_payment"):
        if result.refund_pending:
            # The outbox row is already durable; only now may we promise a
            # refund. The worker performs the actual refundStarPayment.
            return ("Оплата получена и сохранена, но заказ не активен. "
                    "Возврат звёзд поставлен в очередь; статус — /paysupport.")
        if result.durable:
            return ("Оплата сохранена, но заказ не активен. Автоматический "
                    "возврат не создан; напиши /paysupport.")
        return ("Оплата получена, но подтверждение не удалось сохранить. "
                "Напиши /paysupport — платёж нужно проверить вручную.")
    if outcome == "duplicate_replay":
        return ("Этот платёж уже привязан к другому заказу. Напиши "
                "/paysupport с ID заказа.")
    if outcome == "payment_unrecorded":
        return ("Оплата получена, но подтверждение не удалось сохранить. "
                "Напиши /paysupport — платёж нужно проверить вручную.")
    if outcome == "invalid_payload":
        return ("Не удалось подтвердить оплату. Напиши /paysupport с ID "
                "заказа.")
    if (result.order is not None
            and result.order.status is OrderStatus.AUTHORIZED_UNPAID):
        return "Запущено."
    if result.durable:
        return ("Платёж подтверждён и записан, но запуск не начался. "
                "Напиши /paysupport.")
    return ("Платёж не подтверждён. Напиши /paysupport с ID заказа.")


def _free_user_text(result: PaymentHandlingResult) -> str:
    if result.enqueued:
        return "Запущено."
    return ("Запуск авторизован, но исполнение не поставлено в "
            "очередь. Напиши /paysupport.")


async def _reply(message: types.Message, text: str) -> None:
    try:
        from handlers.shop_panel import _reply as _personal_reply
        await _personal_reply(message, text)
    except Exception:      # noqa: BLE001
        logger.warning("[shop] reply failed", exc_info=True)


__all__ = ["get_shop_service", "setup_shop", "shop_router"]
