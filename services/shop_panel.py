"""SHOP-NATIVE-PANEL — компактная нативная поверхность магазина в Telegram.

Модуль не знает про aiogram: он собирает тексты, inline-кнопки (callback data
и, при наличии, URL) и персональные сессии оформления. Коммерческие цены,
тарифы, доступность и заголовки товаров читаются из ``ShopCatalog`` через
``ShopPaymentService.list_offers``; здесь нет собственных прайсов.

Границы:
  * общая панель (главная и карточки товаров) редактируется на месте и не
    превращается в персональную форму конкретного участника;
  * персональное оформление живёт в отдельной сессии, привязанной к
    фактическим ``chat_id``/``user_id`` и токену нажатия;
  * «Мои покупки» и «Активные действия» — персональные поверхности (личное
    сообщение или приватный callback-alert), в публичной панели не выводятся;
  * никаких order_id, reason codes, payload secret и внутренних имён в
    пользовательском тексте.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Mapping, Sequence

from services import shop_catalog
from services.shop_catalog import (
    Offer,
    ProductKey,
    ProductScope,
    UnavailableReason,
)
from services.shop_orders import (
    FinancialState,
    Order,
    OrderStatus,
    active_session_cancelled,
)
from services.shop_service import (
    AdminRequired,
    NoInvoiceRequired,
    PaymentConfigError,
    PurchaseResult,
    ShopPaymentService,
    ShopProductOffer,
)
from services.shop_moderation_intake import (
    STATUS_CANCELLED as INTAKE_CANCELLED,
    STATUS_CLARIFICATION as INTAKE_CLARIFICATION,
    STATUS_EXPIRED as INTAKE_EXPIRED,
    STATUS_NOT_OWNER as INTAKE_NOT_OWNER,
    STATUS_PREVIEW as INTAKE_PREVIEW,
    STATUS_PURCHASED as INTAKE_PURCHASED,
    STATUS_UNAVAILABLE as INTAKE_UNAVAILABLE,
    IntakeOutcome,
)
from services.shop_panel_store import (
    PANEL_SESSION_TTL,
    PanelSession,
    SessionStore,
)

PANEL_CALLBACK_PREFIX = "sp"
#: Kept as a public alias; the durable store owns the actual value.
SESSION_TTL = PANEL_SESSION_TTL

# Порядок и короткие подписи главной панели. Тексты товаров берутся из
# канонического каталога; эти подписи — навигация, а не коммерческие данные.
PRODUCT_ORDER: tuple[ProductKey, ...] = (
    ProductKey.PERSONALITY,
    ProductKey.TASK,
    ProductKey.MODERATION,
    ProductKey.PERSONALITY_VOTE,
    ProductKey.AVATAR,
    ProductKey.IMAGE_GENERATION,
)

PRODUCT_UI: dict[ProductKey, tuple[str, str, str, str]] = {
    # key: (emoji, короткая подпись, человеческое описание, что нужно сделать)
    ProductKey.PERSONALITY: (
        "🧠",
        "Личность",
        "Временно изменю характер в этой беседе. Когда срок закончится, "
        "вернусь к обычной личности.",
        "После выбора срока опишите желаемую личность обычным сообщением.",
    ),
    ProductKey.TASK: (
        "📋",
        "Поручение",
        "Могу выполнить разовое, продолжительное или отложенное действие.",
        "Опишите поручение обычным сообщением: что сделать, когда и до "
        "какого момента.",
    ),
    ProductKey.MODERATION: (
        "⚖️",
        "Модерация",
        "Предложи административное действие в отношении участника. Конфа "
        "проголосует, выполнять его или нет.",
        "Ответьте на сообщение участника и опишите действие своими словами "
        "— я уточню детали.",
    ),
    ProductKey.PERSONALITY_VOTE: (
        "🗳",
        "Решение конфы",
        "Предложи новую личность. Участники беседы решат, принимать ли её.",
        "Опишите предлагаемую личность обычным сообщением.",
    ),
    ProductKey.AVATAR: (
        "👤",
        "Аватар",
        "Изменю фотографию профиля на выбранное время. ⚠️ Затронет все "
        "чаты, не только эту беседу.",
        "После выбора срока пришлите изображение или ответьте на сообщение "
        "с картинкой.",
    ),
    ProductKey.IMAGE_GENERATION: (
        "🎨",
        "Генерации",
        "Пополните баланс генераций. Купленные генерации не сгорают.",
        "Промпт не нужен: пакет добавляется к балансу.",
    ),
}

HOME_LINES: dict[ProductKey, str] = {
    ProductKey.PERSONALITY: "🧠 <b>Личность</b> — временно изменить "
                            "характер бота.",
    ProductKey.TASK: "📋 <b>Поручение</b> — дать боту задание.",
    ProductKey.MODERATION: "⚖️ <b>Модерация</b> — предложить действие "
                           "в отношении участника.",
    ProductKey.PERSONALITY_VOTE: "🗳 <b>Решение конфы</b> — коллективно "
                                 "изменить личность.",
    ProductKey.AVATAR: "👤 <b>Аватар</b> — изменить изображение профиля.",
    ProductKey.IMAGE_GENERATION: "🎨 <b>Генерации</b> — купить "
                                 "дополнительные генерации изображений.",
}

PROMPT_UI: dict[ProductKey, str] = {
    ProductKey.PERSONALITY: (
        "Опишите, каким я должен стать. Одно сообщение — и я покажу условия "
        "покупки."
    ),
    ProductKey.TASK: (
        "Опишите поручение: что сделать, когда и до какого момента."
    ),
    ProductKey.MODERATION: (
        "Ответьте на сообщение участника и опишите действие своими словами "
        "— я уточню детали."
    ),
    ProductKey.PERSONALITY_VOTE: (
        "Опишите предлагаемую личность. Одно сообщение — и я покажу условия "
        "голосования."
    ),
}

SEMANTIC_PRODUCTS = frozenset({
    ProductKey.PERSONALITY,
    ProductKey.TASK,
    ProductKey.MODERATION,
    ProductKey.PERSONALITY_VOTE,
})

#: Товары, активная сессия которых живёт в durable-directive/overlay слое и
#: останавливается через seam эффекта, а не обычным ``orders.cancel``. Для них
#: generic-отмена обязана сначала снять директиву и overlay, иначе
#: личность/поручение продолжают действовать.
EFFECT_SESSION_PRODUCTS = frozenset({ProductKey.PERSONALITY, ProductKey.TASK})

BLOCKING_REASONS = frozenset({
    UnavailableReason.MODULE_DISABLED,
    UnavailableReason.PRODUCT_DISABLED,
    # PRICE_MISSING не блокирует: отсутствие цены означает бесплатную услугу.
    # INVALID_PRICE остаётся ошибкой конфигурации и не подменяется нулём.
    UnavailableReason.INVALID_PRICE,
    UnavailableReason.INVALID_SCOPE,
    UnavailableReason.INVALID_DURATION,
    UnavailableReason.INVALID_TIER,
    UnavailableReason.DIRECTIVE_NOT_ALLOWED,
    UnavailableReason.NOT_PERMITTED,
    UnavailableReason.SLOT_OCCUPIED,
    UnavailableReason.VOTE_UNAVAILABLE,
    UnavailableReason.EXECUTOR_UNAVAILABLE,
})


# ---------------------------------------------------------------------------
# presentation primitives
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PanelButton:
    text: str
    data: str | None = None
    url: str | None = None


@dataclass(frozen=True)
class PanelView:
    text: str
    rows: tuple[tuple[PanelButton, ...], ...] = ()


@dataclass(frozen=True)
class PanelAction:
    kind: str
    product_key: ProductKey | None = None
    duration_seconds: int | None = None
    token: str | None = None
    order_id: str | None = None
    #: SHOP-AUCTION-01: the exact price shown on the confirm button.  A
    #: callback may only be honoured while live state still produces it.
    price_xtr: int | None = None


def escape(value: object) -> str:
    return html.escape(str(value), quote=False)


def short(value: object, limit: int = 30) -> str:
    text = str(value).strip()
    return text if len(text) <= limit else text[: max(1, limit - 1)].rstrip() + "…"


def display_excerpt(value: object, limit: int = 1200) -> str:
    """Безопасный экранный фрагмент; сохранённый payload не обрезается."""
    text = str(value or "")
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "…"


def price_label(amount: int | None) -> str:
    # Контракт цен: NULL/unset и 0 Stars — бесплатно, а не «цена не задана».
    if amount is None or amount == 0:
        return "Бесплатно"
    return f"{amount} ⭐"


def cta_label(amount: int | None,
              product_key: ProductKey | None = None) -> str:
    if amount is None or amount == 0:
        # A free task is an action the user launches, not a giveaway purchase.
        if product_key is ProductKey.TASK:
            return "Запустить поручение"
        return "Получить бесплатно"
    return f"Оформить — {amount} ⭐"


def confirm_cta_label(product_key: ProductKey, amount: int | None) -> str:
    if amount is None or amount == 0:
        if product_key is ProductKey.TASK:
            return "Запустить поручение"
        return "Получить бесплатно"
    return "Подтвердить и оплатить"


def duration_label(seconds: int | None) -> str:
    if not seconds or seconds <= 0:
        return "разово"
    if seconds % 86400 == 0:
        days = seconds // 86400
        return f"{days} {_plural(days, 'день', 'дня', 'дней')}"
    if seconds % 3600 == 0:
        hours = seconds // 3600
        return f"{hours} {_plural(hours, 'час', 'часа', 'часов')}"
    minutes = max(1, seconds // 60)
    return f"{minutes} {_plural(minutes, 'минута', 'минуты', 'минут')}"


def _plural(value: int, one: str, few: str, many: str) -> str:
    if value % 10 == 1 and value % 100 != 11:
        return one
    if 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
        return few
    return many


def product_label(key: ProductKey | str) -> str:
    try:
        parsed = key if isinstance(key, ProductKey) else ProductKey(str(key))
    except ValueError:
        return "Товар"
    return PRODUCT_UI[parsed][1]


def product_emoji(key: ProductKey | str) -> str:
    try:
        parsed = key if isinstance(key, ProductKey) else ProductKey(str(key))
    except ValueError:
        return "🛒"
    return PRODUCT_UI[parsed][0]


def _scope_text(scope: ProductScope) -> str:
    return "во всех чатах" if scope is ProductScope.GLOBAL else "эта беседа"


def _range_label(offers: Sequence[Offer]) -> str:
    if not offers:
        return "Бесплатно"
    prices = [offer.price_xtr for offer in offers
              if offer.price_xtr is not None]
    if not prices:
        return "Бесплатно"
    if len(set(prices)) > 1:
        minimum = min(prices)
        return "Бесплатно" if minimum == 0 else f"от {minimum} ⭐"
    return price_label(prices[0])


def _missing_price_only(offers: Sequence[Offer]) -> bool:
    return bool(offers) and all(
        offer.price_xtr is None
        and set(offer.reasons) == {UnavailableReason.PRICE_MISSING}
        for offer in offers)


def _remaining_label(active_until: int | None, *,
                     now: datetime | None = None) -> str:
    if not active_until:
        return ""
    moment = now or datetime.now(timezone.utc)
    try:
        end = datetime.fromtimestamp(int(active_until), tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return ""
    seconds = int((end - moment).total_seconds())
    if seconds <= 0:
        return ""
    return duration_label(seconds)


def _conflict_lines(offer: Offer, *,
                    now: datetime | None = None) -> list[str]:
    """Current holder / bid / replacement price (SHOP-AUCTION-01 §16)."""
    conflict = getattr(offer, "conflict", None)
    if conflict is None:
        return []
    if conflict.state.value == "blocked" or conflict.protected:
        reason = conflict.protected_reason or "protected_claim"
        text = ("Сейчас услуга защищена: " + (
            "идёт голосование, перебить её нельзя."
            if reason == "vote_in_progress"
            else "перебить её нельзя."))
        return ["", escape(text)]
    if conflict.state.value != "exclusive":
        return []
    holder = (f"участник {int(conflict.holder_user_id)}"
              if conflict.holder_user_id is not None else "другой участник")
    lines = ["", f"Сейчас действует: {escape(holder)}."]
    if conflict.value:
        dimension = conflict.value.get("dimension")
        if dimension:
            lines.append(f"Правило: {escape(str(dimension))}.")
    left = _remaining_label(conflict.active_until, now=now)
    if left:
        lines.append(f"Осталось: {escape(left)}.")
    if conflict.current_bid_xtr:
        lines.append(
            f"Текущая ставка: {escape(price_label(conflict.current_bid_xtr))}.")
    if conflict.biddable:
        amount = (conflict.required_xtr
                  if conflict.required_xtr is not None else offer.price_xtr)
        lines.append(
            f"Стоимость перебития: {escape(price_label(amount))}.")
        lines.append("Ты можешь заменить действующую услугу своей; прежнему "
                     "покупателю вернутся Stars.")
    else:
        lines.append("Перебить её сейчас нельзя.")
    return lines


def _offer_line(offer: Offer, *, hide_target: bool = False) -> str:
    term = duration_label(offer.duration_seconds)
    pack = getattr(offer.effective, "pack_size", None)
    if offer.product.key is ProductKey.IMAGE_GENERATION and pack:
        term = f"{int(pack)} " + _plural(int(pack), "генерация", "генерации",
                                         "генераций")
    free_missing = (offer.price_xtr is None
                    and set(offer.reasons) == {
                        UnavailableReason.PRICE_MISSING})
    price = "Бесплатно" if free_missing else price_label(offer.price_xtr)
    reasons = [reason for reason in offer.reasons
               if not (hide_target
                       and reason is UnavailableReason.TARGET_UNAVAILABLE)]
    reason_text = _reasons_text(reasons)
    if offer.can_purchase or free_missing or (hide_target and not reasons):
        return f"{term} — {price}"
    return (f"{term} — {price} (недоступно: {reason_text})"
            if reason_text else f"{term} — {price} (недоступно)")


def _reasons_text(reasons: Iterable[UnavailableReason]) -> str:
    mapping = {
        UnavailableReason.MODULE_DISABLED: "функция временно отключена",
        UnavailableReason.PRODUCT_DISABLED: "товар временно отключён",
        UnavailableReason.INVALID_PRICE: "цена настроена неверно",
        UnavailableReason.INVALID_SCOPE: "нужна беседа",
        UnavailableReason.INVALID_DURATION: "недопустимый срок",
        UnavailableReason.INVALID_TIER: "этот тариф больше недоступен",
        UnavailableReason.DIRECTIVE_NOT_ALLOWED: "действие не разрешено",
        UnavailableReason.NOT_PERMITTED: "нужно быть участником этой беседы",
        UnavailableReason.SLOT_OCCUPIED: "сейчас уже идёт другая платная сессия",
        UnavailableReason.TARGET_UNAVAILABLE: "не хватает описания",
        UnavailableReason.EXECUTOR_UNAVAILABLE: "исполнитель пока не подключён",
        UnavailableReason.VOTE_UNAVAILABLE: "в этой беседе сейчас нельзя "
                                              "провести голосование",
    }
    seen: list[str] = []
    for reason in reasons:
        if reason is UnavailableReason.PRICE_MISSING:
            # Отсутствие цены — бесплатно, а не причина недоступности.
            continue
        text = mapping.get(reason, "услуга временно недоступна")
        if text not in seen:
            seen.append(text)
    return ", ".join(seen)


def _blocking_reasons(view: ShopProductOffer) -> tuple[UnavailableReason, ...]:
    if view.error:
        return (UnavailableReason.EXECUTOR_UNAVAILABLE,)
    reasons: list[UnavailableReason] = []
    for offer in view.offers:
        reasons.extend(reason for reason in offer.reasons
                       if reason in BLOCKING_REASONS)
    return tuple(dict.fromkeys(reasons))


def blocking_reasons(view: ShopProductOffer) -> tuple[UnavailableReason, ...]:
    """Причины, которые нельзя устранить вводом параметров в оформлении."""
    return _blocking_reasons(view)


def unavailable_reason(view: ShopProductOffer) -> str | None:
    """Человеческая причина недоступности или None, если карточка рабочая."""
    if view.error:
        return "не удалось проверить доступность"
    reasons = _blocking_reasons(view)
    if reasons:
        return _reasons_text(reasons)
    if view.product.key is ProductKey.IMAGE_GENERATION:
        target_missing = any(
            UnavailableReason.TARGET_UNAVAILABLE in offer.reasons
            for offer in view.offers)
        if target_missing:
            # Базовый каталог пока требует промпт для одиночной генерации;
            # контракт пакетов генераций реализуется отдельным исполнителем.
            return "покупка генераций пока не настроена"
    return None


def action_possible(view: ShopProductOffer) -> bool:
    if unavailable_reason(view) is not None:
        return False
    if not view.offers:
        return False
    if view.product.key in SEMANTIC_PRODUCTS:
        return True
    if _missing_price_only(view.offers):
        # Отсутствие цены — бесплатная услуга, а не недоступность. Сам
        # checkout остаётся за каноническим Shop Catalog/Service; если они
        # ещё не исправлены, ниже это честно сообщается.
        return True
    return any(offer.can_purchase for offer in view.offers)


# ---------------------------------------------------------------------------
# shared panel views
# ---------------------------------------------------------------------------
def home_view(views: Sequence[ShopProductOffer], *,
              showcase_url: str | None = None) -> PanelView:
    by_key = {view.product.key: view for view in views}
    lines = [
        "🛒 <b>Магазин Adminbot</b>",
        "Покупки и поручения — прямо в этой беседе.",
        "",
    ]
    for key in PRODUCT_ORDER:
        lines.append(HOME_LINES[key])
    lines.append("")
    lines.append("<i>Цены, тарифы и доступность обновляются автоматически."
                 "</i>")

    rows: list[tuple[PanelButton, ...]] = []
    product_row: list[PanelButton] = []
    for key in PRODUCT_ORDER:
        if key not in by_key:
            continue
        label = PRODUCT_UI[key][1]
        product_row.append(PanelButton(
            f"{PRODUCT_UI[key][0]} {label}",
            f"{PANEL_CALLBACK_PREFIX}:p:{key.value}"))
        if len(product_row) == 2:
            rows.append(tuple(product_row))
            product_row = []
    if product_row:
        rows.append(tuple(product_row))
    rows.append((
        PanelButton("Мои покупки", f"{PANEL_CALLBACK_PREFIX}:mine"),
        PanelButton("Активные действия", f"{PANEL_CALLBACK_PREFIX}:active"),
    ))
    if showcase_url:
        rows.append((PanelButton("Открыть витрину ↗", url=showcase_url),))
    rows.append((PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close"),))
    return PanelView("\n".join(lines), tuple(rows))


def product_view(view: ShopProductOffer) -> PanelView:
    spec = view.product
    emoji, label, description, requirement = PRODUCT_UI.get(
        spec.key, ("🛒", spec.title, spec.summary, ""))
    title = spec.title or label
    reason = unavailable_reason(view)
    can_act = action_possible(view)
    hide_target = spec.key in SEMANTIC_PRODUCTS

    lines = [
        f"{emoji} <b>{escape(title)}</b>",
        escape(description),
        "",
    ]
    if spec.key is ProductKey.IMAGE_GENERATION:
        pack = getattr(view.effective, "pack_size", None)
        if pack:
            lines += [f"<b>Пакет:</b> {int(pack)} "
                      f"{_plural(int(pack), 'генерация', 'генерации', 'генераций')}",
                      ""]
    if not can_act:
        detail = f": {escape(reason)}" if reason else ""
        lines.append(f"Услуга временно недоступна{detail}.")
        lines.append("")

    if view.offers:
        tariff_heading = (
            "Выбери срок:" if len(view.offers) > 1
            and spec.key in (ProductKey.PERSONALITY, ProductKey.AVATAR)
            else "Тарифы:")
        lines.append(f"<b>{tariff_heading}</b>")
        for offer in view.offers:
            lines.append(
                f"• {escape(_offer_line(offer, hide_target=hide_target))}")
        if len(view.offers) > 1:
            lines.append(f"Цена: {escape(_range_label(view.offers))}")
        else:
            lines.append(f"Цена: {escape(price_label(view.offers[0].price_xtr))}")
    else:
        lines.append("Тарифы: временно недоступны.")

    # SHOP-AUCTION-01: show the live holder/price instead of a bare
    # "already occupied" refusal (owner §16).  Per-term replacement prices are
    # already in each tariff line; this block explains who holds it.
    holder_offer = next((offer for offer in view.offers
                         if getattr(offer, "conflict", None) is not None), None)
    if holder_offer is not None:
        lines += _conflict_lines(holder_offer)

    if requirement:
        lines += ["", f"<b>Что нужно:</b> {escape(requirement)}"]
    if spec.requires_vote:
        lines += [
            "",
            "<b>Решение:</b> принимается в этой беседе — голосованием "
            "или подтверждением владельца группы. Точный способ, кворум, "
            "срок действия и условия показаны до подтверждения.",
        ]
    if spec.scope is ProductScope.GLOBAL:
        lines += [
            "",
            "⚠️ <b>Область:</b> изменение затронет все чаты.",
        ]

    rows: list[tuple[PanelButton, ...]] = []
    if can_act and view.offers:
        if len(view.offers) > 1:
            tariff_row: list[PanelButton] = []
            for offer in view.offers:
                term = duration_label(offer.duration_seconds)
                price = ("Бесплатно" if offer.price_xtr in (0, None)
                         else f"{offer.price_xtr} ⭐")
                tariff_row.append(PanelButton(
                    f"{term} — {price}",
                    f"{PANEL_CALLBACK_PREFIX}:start:{spec.key.value}:"
                    f"{offer.duration_seconds}"))
                if len(tariff_row) == 2:
                    rows.append(tuple(tariff_row))
                    tariff_row = []
            if tariff_row:
                rows.append(tuple(tariff_row))
        else:
            offer = view.offers[0]
            label_text = cta_label(offer.price_xtr, spec.key)
            rows.append((PanelButton(
                label_text,
                f"{PANEL_CALLBACK_PREFIX}:start:{spec.key.value}:"
                f"{offer.duration_seconds}"),))
    if spec.key is ProductKey.IMAGE_GENERATION and can_act:
        rows.append((PanelButton("Мой баланс",
                                 f"{PANEL_CALLBACK_PREFIX}:bal"),))
    rows.append((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:home"),
        PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close"),
    ))
    return PanelView("\n".join(lines), tuple(rows))


# ---------------------------------------------------------------------------
# personal checkout sessions (durable draft data model lives in
# services.shop_panel_store; imported above and re-exported for compatibility)
# ---------------------------------------------------------------------------
def needs_description(key: ProductKey) -> bool:
    return key in SEMANTIC_PRODUCTS


def needs_image(key: ProductKey) -> bool:
    return key is ProductKey.AVATAR


def session_target(session: PanelSession) -> dict:
    target: dict = {"chat_id": session.chat_id}
    if session.product_key is ProductKey.AVATAR:
        if session.image_file_id:
            target["file_id"] = session.image_file_id
    elif session.product_key in (ProductKey.PERSONALITY, ProductKey.TASK):
        if session.description:
            target["text"] = session.description
    elif session.product_key in (ProductKey.MODERATION,
                                 ProductKey.PERSONALITY_VOTE):
        if session.description:
            target["action"] = session.description
    elif session.product_key is ProductKey.IMAGE_GENERATION:
        if session.description:
            target["prompt"] = session.description
    return target


def prompt_view(session: PanelSession) -> PanelView:
    emoji, label, _, requirement = PRODUCT_UI.get(
        session.product_key, ("🛒", "Товар", "", ""))
    if session.stage == "awaiting_image":
        text = (f"{emoji} <b>{escape(label)}</b>\n"
                "Пришлите изображение или ответьте на сообщение с картинкой. "
                "Одно изображение — и я покажу условия покупки.")
    else:
        prompt = PROMPT_UI.get(
            session.product_key,
            requirement or "Опишите задачу обычным сообщением.")
        text = f"{emoji} <b>{escape(label)}</b>\n{escape(prompt)}"
        if session.description:
            text += ("\n\n<b>Текущее описание:</b> "
                     f"{escape(display_excerpt(session.description))}")
    if session.image_file_id:
        text += "\n\n<b>Текущее изображение:</b> выбрано"
    return PanelView(text, ((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
        PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),
    ),))


def preview_view(session: PanelSession, offer: Offer) -> PanelView:
    key = session.product_key
    emoji, label, _, _ = PRODUCT_UI.get(key, ("🛒", "Товар", "", ""))
    lines = [f"{emoji} <b>{escape(label)}</b>"]
    excerpt = display_excerpt(session.description)
    if key is ProductKey.PERSONALITY:
        lines.append(f"Характер: {escape(excerpt)}")
    elif key is ProductKey.TASK:
        lines.append(f"Поручение: {escape(excerpt)}")
    elif key is ProductKey.MODERATION:
        lines.append(f"Действие: {escape(excerpt)}")
    elif key is ProductKey.PERSONALITY_VOTE:
        lines.append(f"Предложение: {escape(excerpt)}")
    elif key is ProductKey.AVATAR:
        lines.append("Изображение: выбрано" if session.image_file_id
                     else "Изображение: не выбрано")
    elif key is ProductKey.IMAGE_GENERATION:
        pack = getattr(offer.effective, "pack_size", None)
        lines.append(
            f"Пакет: {int(pack)} "
            f"{_plural(int(pack), 'генерация', 'генерации', 'генераций')}"
            if pack else "Пакет: 1 генерация")
    if excerpt != (session.description or ""):
        lines.append("<i>Показано начало описания; полный текст сохранён.</i>")

    lines.append(f"Область действия: {_scope_text(offer.scope)}")
    if key is not ProductKey.IMAGE_GENERATION:
        # Для модерации это тариф, а не запрошенный срок действия: точный
        # срок действия показывается в предпросмотре после описания.
        if key is ProductKey.MODERATION:
            lines.append("Тариф услуги: "
                         f"{escape(duration_label(offer.duration_seconds))}")
        else:
            lines.append(
                f"Срок: {escape(duration_label(offer.duration_seconds))}")
    lines.append(f"Стоимость: {escape(price_label(offer.price_xtr))}")
    amount = offer.price_xtr
    free = amount is None or amount == 0
    if key in (ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE):
        if offer.price_xtr in (0, None):
            lines += [
                "",
                "Условия: оплата не списывалась; возврат Stars не "
                "требуется. Решение принимается в этой беседе.",
            ]
        else:
            lines += [
                "",
                "Условия: действие выполнится только при положительном "
                "результате голосования. При отклонении применяется "
                "предусмотренный возврат.",
            ]
    elif key is ProductKey.IMAGE_GENERATION:
        lines += [
            "",
            "Купленные генерации добавляются к балансу и не сгорают.",
        ]
    elif key is ProductKey.AVATAR:
        lines += [
            "",
            "⚠️ Изменение затронет все чаты, а не только эту беседу.",
        ]
    elif free and key is ProductKey.TASK:
        lines += [
            "",
            "Поручение запустится сразу после подтверждения и работает "
            "до указанного момента.",
        ]
    elif free:
        lines += ["", "Оплата не требуется."]
    else:
        lines += [
            "",
            "Оплата звёздами Telegram. При ошибке или отмене звёзды не "
            "списываются.",
        ]

    # SHOP-AUCTION-01: explicit pre-payment replacement terms (owner §16).
    conflict = getattr(offer, "conflict", None)
    if conflict is not None and conflict.state.value == "exclusive" \
            and conflict.biddable:
        lines += _conflict_lines(offer)
        lines += [
            "Условия завершения предыдущей покупки: она прекращается после "
            "запуска новой услуги, прежнему покупателю оформляется полный "
            "возврат Stars.",
        ]

    confirm = confirm_cta_label(key, amount)
    confirm_data = f"{PANEL_CALLBACK_PREFIX}:c:{session.token}"
    if amount is not None:
        # The clicked price is serialized so a changed bid is re-confirmed,
        # never silently charged.
        confirm_data = f"{confirm_data}:{int(amount)}"
    rows = (
        (PanelButton(confirm, confirm_data),),
        (
            PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
            PanelButton("Изменить", f"{PANEL_CALLBACK_PREFIX}:e:{session.token}"),
            PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),
        ),
    )
    return PanelView("\n".join(lines), rows)


def duration_choice_view(session: PanelSession,
                         offers: Sequence[Offer]) -> PanelView:
    """Единственный недостающий параметр — срок: тарифы из каталога.

    Используется, когда просьба пришла обычным сообщением и понятна, но срок
    не назван. Никакой цены/тарифа здесь не выдумывается: только реальные
    предложения каталога.
    """
    emoji, label, _, _ = PRODUCT_UI.get(session.product_key,
                                        ("🛒", "Товар", "", ""))
    usable = [offer for offer in offers if offer.can_purchase]
    if not usable:
        reasons = tuple(dict.fromkeys(
            reason for offer in offers for reason in offer.reasons))
        return unavailable_session_view(session, _reasons_text(reasons) or None)
    lines = [f"{emoji} <b>{escape(label)}</b>", "Выбери срок:", ""]
    excerpt = display_excerpt(session.description)
    if excerpt:
        lines.append(f"Суть: {escape(excerpt)}")
        lines.append("")
    rows: list[tuple[PanelButton, ...]] = []
    row: list[PanelButton] = []
    for offer in usable:
        term = duration_label(offer.duration_seconds)
        price = price_label(offer.price_xtr)
        row.append(PanelButton(
            f"{term} — {price}",
            f"{PANEL_CALLBACK_PREFIX}:nd:{session.token}:"
            f"{offer.duration_seconds}"))
        if len(row) == 2:
            rows.append(tuple(row))
            row = []
    if row:
        rows.append(tuple(row))
    rows.append((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
        PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),
    ))
    return PanelView("\n".join(lines), tuple(rows))


def intake_view(session: PanelSession, outcome: IntakeOutcome) -> PanelView:
    """Отрисовать ответ общего semantic intake без второго парсера."""
    text = (outcome.text or outcome.question or "Опишите действие иначе.")
    text = text.replace("★", "⭐")
    status = outcome.status
    if status == INTAKE_PREVIEW:
        price = 0
        try:
            price = int((outcome.preview or {}).get("price_xtr") or 0)
        except (TypeError, ValueError):
            price = 0
        owner_mode = (
            str((outcome.preview or {}).get("decision_mode") or "")
            == "owner_confirmation")
        if owner_mode:
            confirm = "Подтвердить действие"
        else:
            confirm = ("Получить бесплатно" if price <= 0
                       else "Подтвердить и оплатить")
        return PanelView(text, (
            (PanelButton(confirm,
                         f"{PANEL_CALLBACK_PREFIX}:ic:{session.token}"),),
            (
                PanelButton("← Назад",
                            f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
                PanelButton("Изменить" if owner_mode else "Изменить действие",
                            f"{PANEL_CALLBACK_PREFIX}:ie:{session.token}"),
                PanelButton("Отмена",
                            f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),
            ),
        ))
    if status == INTAKE_CLARIFICATION:
        return PanelView(text, ((
            PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
            PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),
        ),))
    if status == INTAKE_PURCHASED:
        rows: list[tuple[PanelButton, ...]] = []
        if outcome.order_id:
            rows.append((PanelButton(
                "Проверить статус",
                f"{PANEL_CALLBACK_PREFIX}:st:{outcome.order_id}"),))
        rows.append((
            PanelButton("Мои покупки", f"{PANEL_CALLBACK_PREFIX}:mine"),
            PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close"),
        ))
        return PanelView(text, tuple(rows))
    if status == INTAKE_CANCELLED:
        return PanelView(text, ((
            PanelButton("Мои покупки", f"{PANEL_CALLBACK_PREFIX}:mine"),
            PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close"),
        ),))
    return PanelView(text, ((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
        PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),
    ),))


def unavailable_session_view(session: PanelSession,
                             reason: str | None = None) -> PanelView:
    emoji, label, _, _ = PRODUCT_UI.get(session.product_key,
                                        ("🛒", "Товар", "", ""))
    text = (f"{emoji} <b>{escape(label)}</b>\n"
            "Услуга временно недоступна")
    if reason:
        text += f": {escape(reason)}"
    text += "."
    return PanelView(text, (
        (PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:home"),
         PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close")),
    ))


def with_notice(view: PanelView, notice: str) -> PanelView:
    return PanelView(f"{view.text}\n\n⚠️ {escape(notice)}", view.rows)


async def preview_for_session(
        service: ShopPaymentService, session: PanelSession
) -> tuple[PanelView | None, Offer | None, str | None]:
    """Пересчитать карточку по актуальному каталогу и typed target сессии."""
    provider = getattr(service, "context_provider", None)
    builder = getattr(provider, "context_for_offer", None)
    if builder is None:
        return None, None, "Не удалось проверить условия. Попробуйте позже."
    target = session_target(session)
    try:
        context = builder(
            session.product_key, user_id=session.user_id,
            chat_id=session.chat_id,
            duration_seconds=session.duration_seconds,
            target=target)
        if hasattr(context, "__await__"):
            context = await context
        if context is None:
            return None, None, "Не удалось проверить условия. Попробуйте позже."
        offer = service.catalog.evaluate(
            session.product_key, context,
            duration_seconds=session.duration_seconds)
    except Exception:      # noqa: BLE001 — честный отказ без stack trace
        logger.warning("[shop-panel] preview context failed", exc_info=True)
        return None, None, "Не удалось проверить условия. Попробуйте позже."
    if not offer.can_purchase:
        reason = _reasons_text(offer.reasons)
        return unavailable_session_view(session, reason or None), None, None
    return preview_view(session, offer), offer, None


# ---------------------------------------------------------------------------
# status / personal lists
# ---------------------------------------------------------------------------
def _active_until(order: Order, now: datetime | None = None) -> datetime | None:
    if active_session_cancelled(order):
        return None
    quote = order.quote
    if quote is None or quote.duration_seconds <= 0 or quote.frozen_at is None:
        return None
    frozen = quote.frozen_at
    if frozen.tzinfo is None:
        frozen = frozen.replace(tzinfo=timezone.utc)
    end = frozen + timedelta(seconds=int(quote.duration_seconds))
    moment = now or datetime.now(timezone.utc)
    return end if end > moment else None


def _format_moment(value: datetime | None) -> str:
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%d.%m %H:%M")


def _task_scheduled(order: Order) -> bool:
    """A task order whose plan exists but whose first execution is ahead."""
    if order.product_key is not ProductKey.TASK:
        return False
    ref = str(order.execution_ref or "")
    return ref.startswith("directive:") or ref.startswith("pending:directive:")


def status_text(order: Order, *, now: datetime | None = None) -> str:
    """Понятный пользовательский статус из контракта §11."""
    moment = now or datetime.now(timezone.utc)
    quote = order.quote
    spec = shop_catalog.PRODUCT_SPECS.get(order.product_key)
    requires_vote = bool(spec and spec.requires_vote)
    if order.financial_state is FinancialState.REFUND_ATTENTION:
        return "Проверяю состояние платежа"
    if order.financial_state is FinancialState.REFUND_PENDING:
        return "Возвращаю звёзды"
    if order.status is OrderStatus.REFUNDED:
        return "Звёзды возвращены"
    if order.status is OrderStatus.CANCELLED:
        return "Отменено"
    if order.status is OrderStatus.FAILED:
        if order.has_payment_fact:
            return "Проверяю состояние платежа"
        return "Не получилось. Звёзды не списаны"
    if order.status is OrderStatus.DELIVERED:
        if active_session_cancelled(order):
            return "Отменено"
        active = _active_until(order, moment)
        if active is not None:
            return f"Действует до {_format_moment(active)}"
        return "Выполнено"
    if order.status is OrderStatus.EXECUTING:
        if _task_scheduled(order):
            return "Запланировано"
        return "Идёт голосование" if requires_vote else "Выполняю поручение"
    if order.status is OrderStatus.PAID:
        return "Оплачено"
    if order.status is OrderStatus.AWAITING_PAYMENT:
        return "Ожидаю оплату"
    if order.status is OrderStatus.AUTHORIZED_UNPAID:
        if order.financial_state is FinancialState.ADMIN_BYPASS:
            return "Бесплатный запуск администратора"
        return "Бесплатный запуск"
    if order.status in (OrderStatus.DRAFT, OrderStatus.QUOTED):
        return "Ожидаю подтверждение"
    return "Проверяю состояние заказа"


def order_price_text(order: Order) -> str:
    if order.payment is not None:
        return price_label(order.payment.amount_xtr)
    quote = order.quote
    if quote is not None:
        if quote.actual_price_xtr == 0:
            return "Бесплатно"
        return price_label(quote.actual_price_xtr)
    return "—"


def is_active(order: Order, *, now: datetime | None = None) -> bool:
    if order.status in (OrderStatus.PAID, OrderStatus.AUTHORIZED_UNPAID,
                        OrderStatus.EXECUTING):
        return True
    if order.status is OrderStatus.DELIVERED:
        return _active_until(order, now) is not None
    return False


def is_cancelled_session(order: Order) -> bool:
    """Заказ доставлен, но его активная сессия остановлена покупателем."""
    return active_session_cancelled(order)


def stoppable_session(order: Order, *, now: datetime | None = None) -> bool:
    """Доставленная, но ещё действующая личность/поручение.

    Такая сессия не отменяется обычным ``orders.cancel``: заказ уже
    терминален, а живое действие нужно снять через effect-seam. Пользователь
    вправе остановить свою сессию досрочно; оплата при этом не меняется.
    """
    return (order.product_key in EFFECT_SESSION_PRODUCTS
            and order.status is OrderStatus.DELIVERED
            and is_active(order, now=now))


def cancellable(order: Order) -> bool:
    if order.has_payment_fact:
        return False
    if order.financial_state in (FinancialState.STARS_PAID,
                                 FinancialState.REFUND_PENDING,
                                 FinancialState.REFUND_ATTENTION,
                                 FinancialState.REFUNDED):
        return False
    return order.status in (
        OrderStatus.DRAFT,
        OrderStatus.QUOTED,
        OrderStatus.AWAITING_PAYMENT,
        OrderStatus.AUTHORIZED_UNPAID,
        OrderStatus.EXECUTING,
        OrderStatus.FAILED,
    )


def purchases_text(orders: Sequence[Order], *, limit: int = 8) -> str:
    lines = ["🧾 <b>Мои покупки</b>"]
    if not orders:
        lines.append("Покупок пока нет. Все оформленные заказы появятся здесь.")
        return "\n".join(lines)
    ordered = sorted(orders, key=lambda item: item.created_at, reverse=True)
    for order in ordered[:limit]:
        label = product_label(order.product_key)
        date = order.created_at.strftime("%d.%m")
        lines.append(
            f"• {escape(label)} — {escape(status_text(order))} — "
            f"{escape(order_price_text(order))} — {date}")
    if len(ordered) > limit:
        lines.append(f"…и ещё {len(ordered) - limit}")
    return "\n".join(lines)


def active_orders(orders: Sequence[Order], *,
                  now: datetime | None = None) -> list[Order]:
    moment = now or datetime.now(timezone.utc)
    return [order for order in orders if is_active(order, now=moment)]


def active_view(orders: Sequence[Order], *, now: datetime | None = None,
                limit: int = 8,
                stoppable_order_ids: set[str] | None = None) -> PanelView:
    """Активные действия.

    ``stoppable_order_ids`` — заказы с подтверждённой живой directive/effect
    (источник истины для доставленных сессий). Без него сохраняется прежняя
    эвристика по сроку заказа для чистых/тестовых вызовов.
    """
    lines = ["⏳ <b>Активные действия</b>"]
    if not orders:
        lines.append("Активных действий пока нет.")
        return PanelView("\n".join(lines))
    ordered = sorted(orders, key=lambda item: item.updated_at, reverse=True)
    rows: list[tuple[PanelButton, ...]] = []
    for order in ordered[:limit]:
        label = product_label(order.product_key)
        live = (order.order_id in stoppable_order_ids
                if stoppable_order_ids is not None else False)
        status = status_text(order, now=now)
        active = _active_until(order, now)
        if live and order.status is OrderStatus.DELIVERED and active is None \
                and status == "Выполнено":
            # Разовое/отложенное поручение: срок заказа 0, но directive жива.
            status = "Активно"
        suffix = f" — до {_format_moment(active)}" if active else ""
        lines.append(f"• {escape(label)} — {escape(status)}{suffix}")
        if cancellable(order):
            rows.append((PanelButton(
                f"Отменить: {label}",
                f"{PANEL_CALLBACK_PREFIX}:oc:{order.order_id}"),))
        elif live or (stoppable_order_ids is None
                      and stoppable_session(order, now=now)):
            rows.append((PanelButton(
                f"Остановить: {label}",
                f"{PANEL_CALLBACK_PREFIX}:oc:{order.order_id}"),))
    if len(ordered) > limit:
        lines.append(f"…и ещё {len(ordered) - limit}")
    return PanelView("\n".join(lines), tuple(rows))


def _task_accepted_note(order: Order) -> str | None:
    """UI note only; the order status semantics stay in the existing service."""
    if order.product_key is not ProductKey.TASK:
        return None
    if order.status in (OrderStatus.AUTHORIZED_UNPAID, OrderStatus.PAID):
        return "Поручение принято."
    if order.status is OrderStatus.EXECUTING:
        return "Поручение выполняется."
    return None


def purchase_view(result: PurchaseResult) -> PanelView:
    key = result.order.product_key
    emoji, label, _, _ = PRODUCT_UI.get(key, ("🛒", "Товар", "", ""))
    lines = [f"{emoji} <b>{escape(label)}</b>"]
    if result.invoice is not None:
        lines += [
            "Ожидаю оплату.",
            "Счёт отправлен в этот чат — оплатите его звёздами Telegram. "
            "После подтверждения оплаты заказ запустится автоматически.",
        ]
    elif result.free_result is not None:
        if result.free_result.enqueued:
            note = _task_accepted_note(result.order)
            if note:
                lines.append(escape(note))
            lines.append(escape(status_text(result.order)))
        else:
            lines.append("Не получилось запустить исполнение. "
                         "Звёзды не списаны.")
    else:
        lines.append("Проверяю состояние платежа.")
    rows = (
        (PanelButton("Обновить",
                     f"{PANEL_CALLBACK_PREFIX}:o:{result.order.order_id}"),),
        (
            PanelButton("Мои покупки", f"{PANEL_CALLBACK_PREFIX}:mine"),
            PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close"),
        ),
    )
    return PanelView("\n".join(lines), rows)


def order_card_view(order: Order) -> PanelView:
    """Read-only same-message status card; never creates or mutates an order."""
    key = order.product_key
    emoji, label, _, _ = PRODUCT_UI.get(key, ("🛒", "Товар", "", ""))
    lines = [f"{emoji} <b>{escape(label)}</b>"]
    note = _task_accepted_note(order)
    if note:
        lines.append(escape(note))
    lines.append(escape(status_text(order)))
    rows = (
        (PanelButton("Обновить",
                     f"{PANEL_CALLBACK_PREFIX}:o:{order.order_id}"),),
        (
            PanelButton("Мои покупки", f"{PANEL_CALLBACK_PREFIX}:mine"),
            PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close"),
        ),
    )
    return PanelView("\n".join(lines), rows)


def _draft_excerpt(session: PanelSession) -> str:
    if session.description:
        return f"\nОписание: {escape(display_excerpt(session.description))}"
    if session.image_file_id:
        return "\nИзображение: выбрано"
    return ""


def superseded_view(session: PanelSession) -> PanelView:
    emoji, label, _, _ = PRODUCT_UI.get(session.product_key,
                                        ("🛒", "Товар", "", ""))
    text = (f"{emoji} <b>{escape(label)}</b>\n"
            "Это оформление сохранено, но сейчас открыто более новое."
            f"{_draft_excerpt(session)}\n"
            "Можно вернуться к нему — введённый текст не потерян.")
    return PanelView(text, (
        (PanelButton("Продолжить",
                     f"{PANEL_CALLBACK_PREFIX}:r:{session.token}"),),
        (PanelButton("Отмена",
                     f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),),
    ))


def expired_view(session: PanelSession) -> PanelView:
    emoji, label, _, _ = PRODUCT_UI.get(session.product_key,
                                        ("🛒", "Товар", "", ""))
    text = (f"{emoji} <b>{escape(label)}</b>\n"
            "Оформление устарело, но введённые данные сохранены."
            f"{_draft_excerpt(session)}\n"
            "Нажмите «Обновить», чтобы проверить условия заново.")
    return PanelView(text, (
        (PanelButton("Обновить",
                     f"{PANEL_CALLBACK_PREFIX}:rf:{session.token}"),),
        (PanelButton("Отмена",
                     f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),),
    ))


def cancelled_session_view() -> PanelView:
    return PanelView(
        "Оформление отменено. Звёзды не списаны.",
        ((PanelButton("Мои покупки", f"{PANEL_CALLBACK_PREFIX}:mine"),
          PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close")),),
    )


def close_view() -> PanelView:
    return PanelView("Магазин закрыт.")


def plain_text(value: str) -> str:
    text = re.sub(r"<[^>]+>", "", value)
    return html.unescape(text)


def alert_text(value: str, limit: int = 190) -> str:
    text = plain_text(value).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def checkout_error_text(exc: Exception) -> str:
    from services.stars_payments import (
        PriceChangedError,
        QuoteStaleError,
    )
    if isinstance(exc, shop_catalog.OfferUnavailable):
        reasons = set(exc.reasons)
        if UnavailableReason.EXECUTOR_UNAVAILABLE in reasons:
            return ("Услуга временно недоступна: исполнитель пока не "
                    "подключён. Звёзды не списаны.")
        if UnavailableReason.NOT_PERMITTED in reasons:
            return "Покупка недоступна: нужно быть участником этой беседы."
        if UnavailableReason.SLOT_OCCUPIED in reasons:
            return ("Сейчас уже идёт другая платная сессия. Попробуйте "
                    "позже. Звёзды не списаны.")
        if UnavailableReason.VOTE_UNAVAILABLE in reasons:
            return ("В этой беседе сейчас нельзя провести голосование. "
                    "Звёзды не списаны.")
        if UnavailableReason.TARGET_UNAVAILABLE in reasons:
            return ("Не хватает описания. Вернитесь и опишите действие "
                    "обычным сообщением. Звёзды не списаны.")
        if reasons & {UnavailableReason.INVALID_TIER,
                      UnavailableReason.INVALID_DURATION}:
            return "Этот тариф больше недоступен. Обновите панель."
        if UnavailableReason.INVALID_PRICE in reasons:
            return "Цена настроена неверно. Звёзды не списаны."
        # PRICE_MISSING не должен превращаться в «цена не задана — покупка
        # невозможна». Пока канонический каталог ещё требует цену, честно
        # сообщаем о временной недоступности без технической причины.
        return "Услуга временно недоступна. Попробуйте позже. Звёзды не списаны."
    if isinstance(exc, (PriceChangedError, QuoteStaleError)) \
            or isinstance(exc, shop_catalog.OfferChanged):
        return ("Условия изменились. Проверьте новую цену и попробуйте "
                "снова. Звёзды не списаны.")
    if isinstance(exc, PaymentConfigError):
        return "Платёжная система не настроена. Звёзды не списаны."
    if isinstance(exc, AdminRequired):
        return "Бесплатный запуск администратора недоступен."
    if isinstance(exc, NoInvoiceRequired):
        return "Для этого товара счёт не нужен."
    from services.shop_orders import (
        IllegalTransition,
        OrderVersionConflict,
        RefundRequiredError,
    )
    if isinstance(exc, RefundRequiredError):
        return ("Оплаченный заказ нельзя отменить кнопкой. Напишите "
                "/paysupport — проверим возврат.")
    if isinstance(exc, (IllegalTransition, OrderVersionConflict)):
        return "Заказ уже изменился. Откройте «Мои покупки»."
    return "Не получилось. Звёзды не списаны."


# ---------------------------------------------------------------------------
# callback parsing
# ---------------------------------------------------------------------------
def is_bare_shop_command(text: str | None) -> bool:
    parts = (text or "").strip().split()
    if not parts:
        return False
    head = parts[0].split("@", 1)[0].lower()
    return head == "/shop" and len(parts) == 1


def parse_callback(data: str | None) -> PanelAction | None:
    if not data or not data.startswith(PANEL_CALLBACK_PREFIX + ":"):
        return None
    parts = data.split(":")
    if len(parts) < 2:
        return None
    kind = parts[1]
    if kind in ("home", "close", "mine", "active", "bal"):
        return (PanelAction("balance" if kind == "bal" else kind)
                if len(parts) == 2 else None)
    if kind == "p" and len(parts) == 3:
        key = _parse_product(parts[2])
        return PanelAction("product", product_key=key) if key else None
    if kind == "start" and len(parts) in (3, 4):
        key = _parse_product(parts[2])
        if key is None:
            return None
        duration = None
        if len(parts) == 4:
            try:
                duration = int(parts[3])
            except (TypeError, ValueError):
                return None
            if duration < 0 or duration > 90 * 86400:
                return None
        return PanelAction("start", product_key=key,
                           duration_seconds=duration)
    if kind in ("c", "e", "x", "bk", "ic", "ie", "ix", "r", "rf") \
            and len(parts) in (3, 4):
        token = parts[2]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        price = None
        if len(parts) == 4:
            if kind != "c":
                return None
            try:
                price = int(parts[3])
            except (TypeError, ValueError):
                return None
            if price < 0:
                return None
        return PanelAction({
            "c": "confirm", "e": "edit", "x": "cancel_session",
            "bk": "back", "ic": "intake_confirm", "ie": "intake_edit",
            "ix": "intake_cancel", "r": "resume", "rf": "refresh",
        }[kind], token=token, price_xtr=price)
    if kind == "nd" and len(parts) == 4:
        # SHOP-NATURAL-PURCHASE-01: срок выбран для уже распознанной просьбы;
        # описание сохраняется в той же персональной сессии.
        token, raw_duration = parts[2], parts[3]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        try:
            duration = int(raw_duration)
        except (TypeError, ValueError):
            return None
        if duration <= 0 or duration > 90 * 86400:
            return None
        return PanelAction("duration", token=token,
                           duration_seconds=duration)
    if kind in ("st", "oc", "o") and len(parts) == 3:
        order_id = parts[2]
        if not re.fullmatch(r"[0-9a-zA-Z_]{1,64}", order_id):
            return None
        return PanelAction(
            {"st": "status", "oc": "cancel_order",
             "o": "order_refresh"}[kind], order_id=order_id)
    return None


def _parse_product(value: str) -> ProductKey | None:
    try:
        return ProductKey(value)
    except ValueError:
        return None


__all__ = [
    "EFFECT_SESSION_PRODUCTS",
    "PANEL_CALLBACK_PREFIX",
    "PRODUCT_ORDER",
    "PanelAction",
    "PanelButton",
    "PanelSession",
    "PanelView",
    "SessionStore",
    "active_orders",
    "active_view",
    "alert_text",
    "cancellable",
    "checkout_error_text",
    "close_view",
    "confirm_cta_label",
    "cta_label",
    "cancelled_session_view",
    "duration_choice_view",
    "expired_view",
    "duration_label",
    "home_view",
    "intake_view",
    "is_active",
    "is_bare_shop_command",
    "is_cancelled_session",
    "needs_description",
    "needs_image",
    "order_card_view",
    "parse_callback",
    "plain_text",
    "preview_for_session",
    "preview_view",
    "price_label",
    "product_emoji",
    "product_label",
    "product_view",
    "prompt_view",
    "purchase_view",
    "purchases_text",
    "session_target",
    "status_text",
    "stoppable_session",
    "superseded_view",
    "unavailable_session_view",
    "with_notice",
]
