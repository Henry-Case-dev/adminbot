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
  * «Мои покупки» и «Мои активные услуги» — персональные поверхности (личное
    сообщение или приватный callback-alert), в публичной панели не выводятся;
  * никаких order_id, reason codes, payload secret и внутренних имён в
    пользовательском тексте.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Mapping, Sequence

from services import schedule_calendar
from services import shop_catalog
from services.stars_payments import LedgerKind
from services import shop_moderation_intent as moderation_intent
from services.shop_commercial_display import (
    FOR_YOU_FREE,
    offer_price_display,
    order_price_display,
)
from services.shop_catalog import (
    AuthorizationSource,
    Offer,
    PriceState,
    PricingMode,
    ProductKey,
    ProductScope,
    UnavailableReason,
)
from services.shop_orders import (
    ACTIVE_SESSION_CANCELLED_REASON,
    FinancialState,
    IllegalTransition,
    Order,
    OrderStatus,
    OrderVersionConflict,
    RefundRequiredError,
    active_session_cancelled,
)
from services.shop_service import (
    AdminRequired,
    NoInvoiceRequired,
    PaymentConfigError,
    PurchaseResult,
    ShopPaymentService,
    ShopProductOffer,
    TaskScheduleUnreachable,
)
from services.shop_task_plan import TaskPlanUnavailable
from services.shop_moderation_intake import (
    STATUS_CANCELLED as INTAKE_CANCELLED,
    STATUS_NO_ACTION as INTAKE_NO_ACTION,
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
from services.shop_votes import (
    DECISION_OWNER_CONFIRMATION,
    KIND_MODERATION as VOTE_KIND_MODERATION,
    KIND_PERSONALITY as VOTE_KIND_PERSONALITY,
    VOTE_APPROVED,
    VOTE_CANCELLED,
    VOTE_EXECUTED,
    VOTE_EXECUTING,
    VOTE_EXPIRED,
    VOTE_FAILED,
    VOTE_FINALIZING,
    VOTE_OPEN,
    VOTE_PUBLISHING,
    VOTE_REJECTED,
    decision_mode_of,
)

logger = logging.getLogger(__name__)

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
        "Измени мой характер и манеру общения на выбранное время.",
        "Опиши, каким я должен стать.",
    ),
    ProductKey.TASK: (
        "📋",
        "Поручение",
        "Поручи мне что-нибудь. Я могу выполнять разовые задания, "
        "работать по расписанию или реагировать на события в чате.",
        "Расскажи, что мне нужно сделать.",
    ),
    ProductKey.MODERATION: (
        "⚖️",
        "Модерация",
        "Предложи замутить, кикнуть или забанить участника, удалить "
        "сообщения или снять ограничение.",
        "Кого и как нужно ограничить?",
    ),
    ProductKey.PERSONALITY_VOTE: (
        "🗳",
        "Личность через голосование",
        "Предложи новую личность: участники чата проголосуют, принимать "
        "ли её.",
        "Опиши, какую личность предложить голосованию.",
    ),
    ProductKey.AVATAR: (
        "👤",
        "Аватар",
        "Измени мою аватарку на выбранное время.",
        "Пришли картинку или ответь на нужное изображение.",
    ),
    ProductKey.IMAGE_GENERATION: (
        "🎨",
        "Генерации",
        "Купи генерации, чтобы просить меня создавать и редактировать "
        "изображения.",
        "Выбери пакет и оформи покупку.",
    ),
}

HOME_SERVICE_LINES: dict[ProductKey, str] = {
    ProductKey.PERSONALITY: "🧠 Личность — изменить мой характер.",
    ProductKey.TASK: "📋 Поручения — поручить мне что-нибудь.",
    ProductKey.MODERATION: "⚖️ Модерация — муты, баны и другие ограничения.",
    ProductKey.AVATAR: "👤 Аватар — изменить мою аватарку.",
    ProductKey.IMAGE_GENERATION: "🎨 Генерации — купить генерации изображений.",
}

PROMPT_UI: dict[ProductKey, str] = {
    ProductKey.PERSONALITY: "Опиши, каким я должен стать.",
    ProductKey.TASK: "Расскажи, что мне нужно сделать.",
    ProductKey.MODERATION: "Кого и как нужно ограничить?",
    ProductKey.PERSONALITY_VOTE: (
        "Опиши, какую личность предложить голосованию."
    ),
}

#: Canonical image-request instruction shared by the rendered card and the L1
#: open-checkout context (no second copy of user-facing text).
IMAGE_PROMPT_UI: str = "Пришли картинку или ответь на нужное изображение."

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
EFFECT_SESSION_PRODUCTS = frozenset({
    ProductKey.PERSONALITY, ProductKey.TASK, ProductKey.MODERATION,
})

BLOCKING_REASONS = frozenset({
    UnavailableReason.MODULE_DISABLED,
    UnavailableReason.PRODUCT_DISABLED,
    # PRICE_MISSING не блокирует: отсутствие цены означает бесплатную услугу.
    # INVALID_PRICE остаётся ошибкой конфигурации и не подменяется нулём.
    UnavailableReason.INVALID_PRICE,
    UnavailableReason.ACTION_PRICE_MISSING,
    UnavailableReason.CONFIG_INCOMPLETE,
    UnavailableReason.CONFIG_PENDING_MIGRATION,
    UnavailableReason.INVALID_SCOPE,
    UnavailableReason.INVALID_DURATION,
    UnavailableReason.INVALID_TIER,
    UnavailableReason.TIER_DISABLED,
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
    #: SHOP-DYNAMIC-PANEL-01: history page index (0-based).
    page: int | None = None
    #: Editable-preconfirmation: which formal field the user chose to edit.
    field: str | None = None
    #: Formal moderation capability id chosen in the action editor.
    capability: str | None = None
    #: Material-state fingerprint shown on the card that was clicked.
    fingerprint: str | None = None
    #: SHOP-DYNAMIC-CATALOG-CORE-01: canonical tier id (stable across rename/
    #: reorder/price edit; required to buy an indefinite tier).
    tier_id: str | None = None
    #: Ambiguous-target button choice (verified Telegram user id).
    target_user_id: int | None = None
    #: Long-term (>366d) mode button choice: exact/indefinite/edit.
    term_mode: str | None = None
    #: Durable session revision shown on the clicked card (optional legacy).
    revision: int | None = None


# ---------------------------------------------------------------------------
# live-state read model (SHOP-DYNAMIC-PANEL-01)
# ---------------------------------------------------------------------------
#: Main panel shows a compact sample and keeps the count/«История» navigation;
#: this is presentation only and never limits execution or purchase counts.
RECENT_SAMPLE_LIMIT = 5
HISTORY_PAGE_SIZE = 8
#: ``Недавно завершено`` is a short "what just happened" line, not history.
#: The full terminal set stays reachable through «История».
RECENT_COMPLETION_WINDOW = timedelta(days=1)

#: Products whose live claim decides the active holder (claim view), not the
#: order term alone.  Mirrors the closed claim grammar; never a per-example list.
SLOT_PANEL_PRODUCTS = frozenset({
    ProductKey.PERSONALITY,
    ProductKey.PERSONALITY_VOTE,
    ProductKey.AVATAR,
})

#: Public history never exposes a personal generation pack purchase.
PRIVATE_HISTORY_PRODUCTS = frozenset({ProductKey.IMAGE_GENERATION})

#: Distinct public history status for a displaced (outbid/admin-seized)
#: service.  Never rendered as "Выполнено".
REPLACED_STATUS = "Заменена новой услугой"


@dataclass(frozen=True)
class ServiceEntry:
    """One currently active service on the main panel."""

    product_key: ProductKey
    user_id: int | None = None
    initiator: str = ""
    detail: str = ""
    scope: ProductScope | None = None
    active_until: datetime | None = None
    chat_id: int | None = None
    chat_label: str = ""
    indefinite: bool = False


@dataclass(frozen=True)
class ProcessEntry:
    """One order/vote that is being processed right now."""

    product_key: ProductKey
    status: str
    user_id: int | None = None
    initiator: str = ""
    until: datetime | None = None
    quorum: int | None = None
    eligible_voters: int | None = None
    detail: str = ""
    chat_id: int | None = None
    chat_label: str = ""


@dataclass(frozen=True)
class CompletionEntry:
    """One terminal order shown in «Недавно завершено» / «История»."""

    product_key: ProductKey
    status: str
    user_id: int | None = None
    initiator: str = ""
    at: datetime | None = None
    detail: str = ""


@dataclass(frozen=True)
class PanelLive:
    """Typed live state assembled by the handler from durable stores."""

    active: tuple[ServiceEntry, ...] = ()
    in_process: tuple[ProcessEntry, ...] = ()
    recent: tuple[CompletionEntry, ...] = ()
    total_active: int = 0
    total_in_process: int = 0
    total_recent: int = 0

    @property
    def empty(self) -> bool:
        return not (self.active or self.in_process or self.recent)



def escape(value: object) -> str:
    return html.escape(str(value), quote=False)


def short(value: object, limit: int = 30) -> str:
    text = str(value).strip()
    return text if len(text) <= limit else text[: max(1, limit - 1)].rstrip() + "…"


def _compact_middle(value: object, limit: int) -> str:
    """Truncate a long scope label while preserving its distinguishing tail."""
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    if limit <= 1:
        return "…"
    if limit <= 4:
        return text[:limit - 1] + "…"
    available = limit - 1
    left = available // 2
    right = available - left
    return (text[:left].rstrip() + "…" + text[-right:].lstrip())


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
    return f"{amount} ★"


def _owner_bypass_raw(offer: Offer | None) -> bool:
    """Server resolved an owner/admin bypass for this offer (any price state)."""
    if offer is None:
        return False
    options = getattr(offer, "authorization_options", ()) or ()
    return AuthorizationSource.ADMIN_BYPASS in tuple(options)


def owner_price_error(offer: Offer | None) -> bool:
    """True when an owner/admin-bypass offer lacks a displayable public price.

    Normal owner offers with missing/invalid required pricing no longer carry
    ADMIN_BYPASS (evaluate blocks them like a member); only an explicit
    administrative run keeps that separate bypass.
    """
    if not _owner_bypass_raw(offer):
        return False
    return (offer.price_state is not PriceState.CONFIGURED
            or offer.effective_price_xtr is None)


def owner_bypass(offer: Offer | None) -> bool:
    """One server-resolved owner-free contract (see shop_catalog).

    Payment is waived for a verified global owner/authorized role regardless
    of the public price state; execution/vote/target checks are separate.
    """
    return _owner_bypass_raw(offer)


def is_free_offer(offer: Offer | None) -> bool:
    """The actual payable amount for this buyer is zero.

    Free is the server price (owner privilege, action free rule or a zero
    tariff), not a client/chat-title claim.  A free operation has no payment
    to describe anywhere in its user path.
    """
    if offer is None:
        return False
    if owner_bypass(offer):
        return True
    if offer.price_xtr is None:
        return False
    try:
        return int(offer.price_xtr) <= 0
    except (TypeError, ValueError):
        return False


def is_free_order(order: Order | None) -> bool:
    """The accepted order's real payable amount is zero."""
    quote = getattr(order, "quote", None)
    if quote is None:
        return False
    try:
        return int(getattr(quote, "actual_price_xtr", 1) or 0) == 0
    except (TypeError, ValueError):
        return False


def display_price(offer: Offer | None) -> str:
    """The real price of this checkout for the current buyer.

    A verified owner/admin waiver is the actual free checkout and must not
    look like an ordinary paid price (owner 2026-12-16): show «Бесплатно» once
    instead of a public price plus a duplicate privilege line.  Invalid price
    configuration is never displayed as free.
    """
    if offer is None:
        return "Недоступно"
    if owner_price_error(offer):
        return "Недоступно"
    if owner_bypass(offer):
        return "Бесплатно"
    return offer_price_display(offer).public_label


def offer_privilege_label(offer: Offer | None) -> str:
    return offer_price_display(offer).privilege_label


def _offers_privilege_label(offers: Sequence[Offer]) -> str:
    if any(offer_privilege_label(offer) for offer in offers):
        return FOR_YOU_FREE
    return ""


def cta_label(amount: int | None,
              product_key: ProductKey | None = None) -> str:
    if product_key is ProductKey.TASK:
        return "Дать поручение"
    if amount is None or amount == 0:
        return "Получить бесплатно"
    return f"Оформить — {amount} ★"


def confirm_cta_label(product_key: ProductKey, amount: int | None) -> str:
    if product_key is ProductKey.TASK:
        return "Дать поручение" if not amount else "Подтвердить и оплатить"
    if amount is None or amount == 0:
        if product_key in (ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE):
            # A free proposal starts the poll; there is no "Получить
            # бесплатно" step in a vote.
            return "Начать голосование"
        return "Получить бесплатно"
    if product_key in (ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE):
        return f"Оплатить {int(amount)} ★"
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


def offer_term_label(offer: Offer) -> str:
    """Фактический срок выбранного тарифа или «бессрочно».

    Использует канонический флаг тарифа, а не догадку по нулевому сроку:
    бессрочность не превращается в дальнюю дату.
    """
    tier = getattr(offer, "tier", None)
    if getattr(offer, "indefinite", False) or getattr(
            tier, "indefinite", False):
        return "бессрочно"
    return duration_label(getattr(offer, "duration_seconds", None))


def offer_name(offer: Offer) -> str:
    tier = getattr(offer, "tier", None)
    return str(getattr(tier, "display_name", "") or "")


def _start_callback(product_key: ProductKey, offer: Offer) -> str:
    """Start callback; carries the stable tier id when duration is ambiguous.

    A single finite tier keeps the historical ``...:duration`` form so old
    buttons/tests remain valid. An indefinite or repeated-duration tier must
    carry its id, otherwise selecting by duration is ambiguous.
    """
    base = (f"{PANEL_CALLBACK_PREFIX}:start:{product_key.value}:"
            f"{int(offer.duration_seconds or 0)}")
    tier = getattr(offer, "tier", None)
    tier_id = str(getattr(tier, "tier_id", "") or "")
    if not tier_id:
        return base
    shared = False
    if not getattr(tier, "indefinite", False):
        duration = getattr(tier, "duration_seconds", None)
        effective = getattr(offer, "effective", None)
        shared = sum(
            1 for item in getattr(effective, "tiers", ())
            if not item.indefinite and item.duration_seconds == duration) > 1
    if getattr(offer, "indefinite", False) or getattr(
            tier, "indefinite", False) or shared:
        return f"{base}:{tier_id}"
    return base


def _plural(value: int, one: str, few: str, many: str) -> str:
    if value % 10 == 1 and value % 100 != 11:
        return one
    if 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
        return few
    return many


#: SHOP-PREVIEW-TERM-01 — the preview's "term" line is shown from the compiled
#: plan, not from a task tariff's zero duration.  These helpers read only
#: structured plan fields; they never parse the user's natural-language text.
def _plan_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _now() -> datetime:
    """Single clock seam for the preview/confirmation time checks."""
    return datetime.now(timezone.utc)


def _cadence_label(seconds: int) -> str:
    if seconds % 86400 == 0:
        count = seconds // 86400
        if count == 1:
            return "каждый день"
        return f"каждые {count} {_plural(count, 'день', 'дня', 'дней')}"
    if seconds % 3600 == 0:
        count = seconds // 3600
        if count == 1:
            return "каждый час"
        return f"каждые {count} {_plural(count, 'час', 'часа', 'часов')}"
    if seconds % 60 == 0:
        count = seconds // 60
        if count == 1:
            return "каждую минуту"
        return f"каждые {count} {_plural(count, 'минуту', 'минуты', 'минут')}"
    return f"каждые {seconds} {_plural(seconds, 'секунду', 'секунды', 'секунд')}"


def _runs_label(count: int) -> str:
    return f"{count} {_plural(count, 'раз', 'раза', 'раз')}"


def _until_label(moment: int) -> str:
    stamp = datetime.fromtimestamp(int(moment), tz=timezone.utc)
    return f"до {stamp:%d.%m %H:%M} UTC"


def _plan_bound_label(plan: Mapping, trigger: Mapping) -> str:
    if bool(plan.get("indefinite")):
        # A truly open-ended plan is durable (no sentinel far-future date).
        # Kept forward-compatible with the planner contract; the panel only
        # renders what the validated plan carries.
        return "бессрочно до отмены"
    limits = plan.get("limits")
    max_runs = _plan_int(limits.get("max_runs")) \
        if isinstance(limits, Mapping) else None
    if max_runs is not None:
        return _runs_label(max_runs)
    until = _plan_int(trigger.get("until")) \
        or _plan_int(plan.get("expires_at"))
    return _until_label(until) if until is not None else ""


def _scheduled_end_label(plan: Mapping, trigger: Mapping, *,
                         now: datetime | None = None) -> str:
    """The actual end of the shown schedule, not just its nominal bound.

    A count-bounded plan can finish long before an unrelated term bound (the
    F3 defect: a three-run plan showed no end at all while its stored term was
    much later).  The instant comes from the same canonical grid the durable
    runner executes: ``trigger.until`` is the only hard truncation; a
    count-only plan is anchored at activation, so its end is honestly marked
    "около" (it moves with the payment moment).

    This is the last *scheduled occurrence*, not the wall-clock send instant:
    a genuinely late run is still executed by the misfire policy within its
    bounded grace, so the actual delivery can be later than this slot.  The
    label therefore says "по расписанию" instead of promising an exact
    delivery time.
    """
    kind = str(trigger.get("kind") or "")
    if kind not in ("interval", "calendar") or bool(plan.get("indefinite")):
        return ""
    limits = plan.get("limits") if isinstance(plan.get("limits"),
                                               Mapping) else {}
    max_runs = _plan_int(limits.get("max_runs"))
    until = _plan_int(trigger.get("until"))
    if max_runs is None and until is None:
        return ""
    moment = int((now or _now()).timestamp())
    starts = _plan_int(plan.get("starts_at"))
    try:
        last = schedule_calendar.last_scheduled_run(
            trigger, starts_at=starts, now=moment,
            until=until, max_runs=max_runs)
    except Exception:      # noqa: BLE001 — never block the card on a label
        logger.info("[shop-panel] schedule end unavailable", exc_info=True)
        return ""
    if last is None:
        return ""
    approx = starts is None or starts <= moment
    stamp = datetime.fromtimestamp(int(last), tz=timezone.utc)
    return "последний запуск по расписанию %s%02d.%02d %02d:%02d UTC" % (
        "около " if approx else "", stamp.day, stamp.month,
        stamp.hour, stamp.minute)


def _task_scale_text(offer: Offer, plan, *,
                     now: datetime | None = None) -> str | None:
    """Pre-purchase scale estimate (§7), computed by the canonical calendar.

    Presentation only: it never caps a purchase/run, never changes a price and
    is derived from the same frozen plan the buyer is confirming.  The count is
    the canonical runtime-grid count for the shown term (``starts_at`` ahead
    includes its own first slot, exactly as the durable runner will); the
    leading ``≈`` is honest because a count-only plan is anchored at activation
    (payment), not at the preview instant.  A one-off or an indefinite plan has
    no finite count, so neither invents one.
    """
    if not isinstance(plan, Mapping) or not plan:
        return None
    trigger = plan.get("trigger")
    if not isinstance(trigger, Mapping):
        return None
    if bool(plan.get("indefinite")):
        return None
    moment = int((now or _now()).timestamp())
    starts = _plan_int(plan.get("starts_at"))
    limits = plan.get("limits") if isinstance(plan.get("limits"),
                                               Mapping) else {}
    max_runs = _plan_int(limits.get("max_runs"))
    expires = _plan_int(trigger.get("until"))
    clock = moment
    if expires is None and max_runs is None:
        # Estimate the full tariff period only for term-only plans.
        clock = starts or moment
        expires = _plan_int(plan.get("expires_at"))
        duration = int(getattr(offer, "duration_seconds", 0) or 0)
        if expires is None and duration > 0:
            expires = clock + duration
    try:
        estimate = schedule_calendar.estimate_runs(
            trigger, starts_at=starts, expires_at=expires,
            max_runs=max_runs, now=clock)
    except Exception:      # noqa: BLE001 — never block the card on a label
        logger.info("[shop-panel] scale estimate unavailable", exc_info=True)
        return None
    count = int(estimate.get("count") or 0)
    if count <= 1:
        return None
    runs = f"{count} {_plural(count, 'запуск', 'запуска', 'запусков')}"
    if str(trigger.get("kind") or "") == "calendar":
        basis = "по календарю чата"
    else:
        basis = "по расписанию"
    return (f"≈ {runs} {basis}; точное число зависит от момента запуска")


def task_plan_term(plan, *, now: datetime | None = None) -> str | None:
    """Human term for a periodic plan; ``None`` for a one-off/unknown plan.

    Only validated structured fields are used (trigger kind/every/freq/at,
    limits.max_runs, until/expires_at).  A task's natural-language description
    is never inspected here.
    """
    if not isinstance(plan, Mapping):
        return None
    trigger = plan.get("trigger")
    if not isinstance(trigger, Mapping):
        return None
    kind = str(trigger.get("kind") or "")
    bound = _plan_bound_label(plan, trigger)
    if kind == "interval":
        every = _plan_int(trigger.get("every"))
        if every is None:
            return None
        base = _cadence_label(every)
    elif kind == "calendar":
        freq = str(trigger.get("freq") or "")
        at = str(trigger.get("at") or "").strip()
        if freq == "daily":
            base = f"ежедневно в {at}" if at else "ежедневно"
        elif freq == "weekly":
            raw_weekday = trigger.get("weekday")
            weekdays = ("понедельникам", "вторникам", "средам",
                        "четвергам", "пятницам", "субботам",
                        "воскресеньям")
            weekday = (raw_weekday if isinstance(raw_weekday, int)
                       and not isinstance(raw_weekday, bool)
                       and 0 <= raw_weekday <= 6 else None)
            if weekday is not None:
                base = (f"по {weekdays[weekday]} в {at}" if at
                        else f"по {weekdays[weekday]}")
            else:
                base = "еженедельно"
        elif freq == "monthly":
            monthday = _plan_int(trigger.get("monthday"))
            base = (f"ежемесячно {monthday} числа в {at}" if monthday and at
                    else "ежемесячно")
        elif freq == "yearly":
            base = f"ежегодно в {at}" if at else "ежегодно"
        else:
            base = "по расписанию"
    elif kind == "event":
        # The trigger's formal event id (``message``/``photo``/…) is an
        # execution protocol value, not a user-facing term.
        base = "по событию"
    else:
        return None
    term = f"{base}, {bound}" if bound else base
    end = _scheduled_end_label(plan, trigger, now=now)
    return f"{term}, {end}" if end else term


def task_plan_is_current(plan, *, now: int | None = None) -> bool:
    """A cached plan is reusable only while its exact schedule still holds.

    The preview can live for a while (panel TTL) while a one-off ``at``, a
    count-bounded schedule or an ``until``/``expires_at`` bound can already
    have passed.  Such a plan must be recompiled at confirmation, not frozen
    as a stale schedule and certainly not charged (F2).  Reachability uses the
    same canonical run count as the card and the runtime: a plan that can no
    longer deliver its promised ``max_runs`` before its own ``until`` is
    stale, so the buyer is asked to confirm the updated schedule before any
    invoice exists.
    """
    if not isinstance(plan, Mapping):
        return False
    trigger = plan.get("trigger")
    if not isinstance(trigger, Mapping):
        return False
    moment = int(now if now is not None else _now().timestamp())
    if str(trigger.get("kind") or "") == "at":
        at = _plan_int(trigger.get("at"))
        return at is not None and at > moment
    until = _plan_int(trigger.get("until")) or _plan_int(plan.get("expires_at"))
    if until is not None and until < moment:
        return False
    limits = plan.get("limits") if isinstance(plan.get("limits"),
                                               Mapping) else {}
    max_runs = _plan_int(limits.get("max_runs"))
    hard_until = _plan_int(trigger.get("until"))
    if hard_until is not None \
            and str(trigger.get("kind") or "") in ("interval", "calendar"):
        # A deadline-only order must still have at least one occurrence.
        required = max_runs or 1
        try:
            reachable = schedule_calendar.scheduled_runs(
                trigger, starts_at=_plan_int(plan.get("starts_at")),
                now=moment, until=hard_until, max_runs=required)
        except Exception:      # noqa: BLE001 — unreadable = reconfirm
            logger.info("[shop-panel] schedule reachability unavailable",
                        exc_info=True)
            return False
        return int(reachable) >= required
    return until is None or until > moment


def clear_session_task_plan(session: "PanelSession") -> None:
    session.task_plan_state = None


def _task_term_text(offer: Offer, plan, *,
                    now: datetime | None = None) -> str:
    """Task term from the plan; honest fallback when no plan is known.

    * periodic plan -> its interval/periodic label (with the actual end);
    * one-off plan -> previous ``разово``;
    * no plan, but a real paid term was chosen -> that term (unchanged);
    * no plan at all -> an explicit "defined by the task plan" state instead
      of falsely claiming the order is one-off.
    """
    term = task_plan_term(plan, now=now)
    if term:
        return term
    duration = int(getattr(offer, "duration_seconds", 0) or 0)
    if duration > 0:
        return duration_label(duration)
    if isinstance(plan, Mapping) and plan:
        return "разово"
    return "по плану поручения"


def session_task_plan_key(session: "PanelSession", *,
                          duration_seconds: int | None = None) -> str:
    duration = (int(session.duration_seconds or 0)
                if duration_seconds is None else int(duration_seconds or 0))
    payload = {"text": str(session.description or ""),
               "duration_seconds": duration}
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                     separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def session_task_plan(session: "PanelSession", *,
                      duration_seconds: int | None = None) -> dict | None:
    """Cached plan only when it belongs to the current text/term."""
    state = session.task_plan_state
    if not isinstance(state, Mapping):
        return None
    if state.get("key") != session_task_plan_key(
            session, duration_seconds=duration_seconds):
        return None
    plan = state.get("plan")
    return dict(plan) if isinstance(plan, Mapping) else None


def session_task_plan_error(session: "PanelSession", *,
                            duration_seconds: int | None = None) -> dict | None:
    state = session.task_plan_state
    if not isinstance(state, Mapping):
        return None
    if state.get("key") != session_task_plan_key(
            session, duration_seconds=duration_seconds):
        return None
    error = state.get("error")
    return dict(error) if isinstance(error, Mapping) else None


def clarification_parameter(session: "PanelSession") -> str:
    """The planner-named missing parameter of an open clarification state."""
    error = session_task_plan_error(session)
    if error is None:
        state = getattr(session, "task_plan_state", None)
        if isinstance(state, Mapping) and isinstance(
                state.get("error"), Mapping):
            error = dict(state.get("error"))
    if isinstance(error, Mapping) \
            and str(error.get("kind") or "") == "clarification":
        return str(error.get("parameter") or "").strip().lower()
    return ""


def set_session_task_plan(session: "PanelSession", plan: Mapping) -> None:
    session.task_plan_state = {
        "key": session_task_plan_key(session),
        "plan": dict(plan),
    }


def set_session_task_plan_error(session: "PanelSession", *, kind: str,
                                parameter: str = "", question: str = "",
                                reason: str = "",
                                options=()) -> None:
    error = {"kind": str(kind or "unavailable")}
    if parameter:
        error["parameter"] = str(parameter)
    if question:
        error["question"] = str(question)
    if reason:
        error["reason"] = str(reason)
    option_list = [
        {"id": str(item.get("id") or ""),
         "label": str(item.get("label") or "")}
        for item in (options or ())
        if isinstance(item, Mapping) and item.get("id")]
    if option_list:
        error["options"] = option_list
    session.task_plan_state = {
        "key": session_task_plan_key(session),
        "error": error,
    }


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


def _order_quote_scope(order: Order) -> ProductScope | None:
    quote = getattr(order, "quote", None)
    scope = getattr(quote, "scope", None)
    if isinstance(scope, ProductScope):
        return scope
    spec = shop_catalog.PRODUCT_SPECS.get(getattr(order, "product_key", None))
    return getattr(spec, "scope", None)


def _order_time_chat_id(order: Order, fallback: int | None = None) -> int | None:
    """Chat whose timezone renders this obligation's moment.

    A chat obligation always uses its own chat; a global one falls back to
    the origin chat and then the viewing surface chat, if known.
    """
    for candidate in (getattr(order, "chat_id", None),
                      getattr(order, "origin_chat_id", None)):
        if candidate is not None:
            try:
                return int(candidate)
            except (TypeError, ValueError):
                continue
    if fallback is None:
        return None
    try:
        return int(fallback)
    except (TypeError, ValueError):
        return None


def _scope_fact(scope: ProductScope | None, chat_label: str = "", *,
                fallback_chat_id: int | None = None,
                chat_id: int | None = None,
                limit: int | None = 28) -> str:
    """Compact human chat/scope fact for Telegram rows and buttons."""
    if scope is ProductScope.GLOBAL:
        return "во всех чатах"
    if scope is None:
        return ""
    label = str(chat_label or "").strip()
    if label:
        shown = _compact_middle(label, limit) if limit else label
        return f"чат: {shown}"
    if (chat_id is not None and fallback_chat_id is not None
            and int(chat_id) == int(fallback_chat_id)):
        return "этот чат"
    return "в чате"


def _order_scope_fact(order: Order, chat_labels: Mapping[int, str] | None = None,
                      *, fallback_chat_id: int | None = None,
                      limit: int | None = 28) -> str:
    scope = _order_quote_scope(order)
    if scope is ProductScope.GLOBAL:
        return "во всех чатах"
    cid = _order_time_chat_id(order, fallback_chat_id)
    label = (chat_labels or {}).get(cid, "") if cid is not None else ""
    return _scope_fact(scope, label, fallback_chat_id=fallback_chat_id,
                       chat_id=cid, limit=limit)


def _chat_label_for(chat_id: int | None,
                    chat_labels: Mapping[int, str] | None) -> str:
    if chat_id is None or not chat_labels:
        return ""
    try:
        return str(chat_labels.get(int(chat_id), "") or "").strip()
    except (TypeError, ValueError):
        return ""


def _range_label(offers: Sequence[Offer]) -> str:
    if not offers:
        return "Бесплатно"
    if all(owner_bypass(offer) and not owner_price_error(offer)
           for offer in offers):
        return "Бесплатно"
    prices = [offer_price_display(offer).public_price_xtr for offer in offers]
    prices = [int(value) for value in prices if value is not None]
    if not prices:
        return "Недоступно" if offers else "Бесплатно"
    if len(set(prices)) > 1:
        minimum = min(prices)
        return "Бесплатно" if minimum == 0 else f"от {minimum} ★"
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
    return _compact_duration(seconds)


def _compact_duration(seconds: int) -> str:
    """«11 ч 42 мин» / «42 мин» / «2 дн» — a live remaining-time label."""
    total_minutes = max(1, int(seconds) // 60)
    days, rest = divmod(total_minutes, 1440)
    hours, minutes = divmod(rest, 60)
    if days:
        return f"{days} дн {hours} ч" if hours else f"{days} дн"
    if hours:
        return f"{hours} ч {minutes} мин" if minutes else f"{hours} ч"
    return f"{minutes} мин"


def _relative_label(moment: datetime | None, *,
                    now: datetime | None = None) -> str:
    value = _as_utc(moment)
    if value is None:
        return ""
    current = now or datetime.now(timezone.utc)
    seconds = int((current - value).total_seconds())
    if seconds < 60:
        return "только что"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} мин назад"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} ч назад"
    days = hours // 24
    return f"{days} дн назад"


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return (value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None else value)


def _initiator_name(user_id: int | None, names: Mapping[int, str] | None,
                    viewer_user_id: int | None) -> str:
    if user_id is None:
        return ""
    if viewer_user_id is not None and int(user_id) == int(viewer_user_id):
        return "Вы"
    name = (names or {}).get(int(user_id)) or ""
    return str(name).strip() or "участник беседы"


def order_detail(order: Order) -> str:
    """Compact human identity of one obligation (content/scope, no IDs).

    The same detail is used by active services, recent completions, history
    and the Web/Mini App list so two obligations of one category are
    distinguishable by their actual content.
    """
    quote = order.quote
    terms = quote.terms if quote is not None and isinstance(
        quote.terms, Mapping) else {}
    payload = terms.get("target") or terms.get("payload")
    if not isinstance(payload, Mapping):
        payload = {}
    params = terms.get("params")
    if not isinstance(params, Mapping):
        params = {}
    key = order.product_key
    if key is ProductKey.PERSONALITY:
        text = (payload.get("text") or payload.get("personality")
                or params.get("text") or params.get("description") or "")
        return short(text, 60) if str(text).strip() else ""
    if key is ProductKey.TASK:
        text = (payload.get("text") or payload.get("request")
                or payload.get("description") or params.get("text")
                or params.get("description") or "")
        if not str(text).strip():
            plan = payload.get("plan") or terms.get("plan")
            if isinstance(plan, Mapping):
                text = plan.get("title") or plan.get("goal") or ""
        return short(text, 60) if str(text).strip() else ""
    if key is ProductKey.MODERATION:
        action_key = str(params.get("action") or params.get("capability")
                         or payload.get("action")
                         or payload.get("capability") or "").strip().lower()
        title = ""
        if action_key:
            try:
                from services.shop_moderation_intent import (
                    MODERATION_CAPABILITIES)
                meta = MODERATION_CAPABILITIES.get(action_key)
                title = str(getattr(meta, "title", "") or "").strip()
            except Exception:      # noqa: BLE001 — generic human fallback
                title = ""
            if title:
                title = title[:1].lower() + title[1:]
            else:
                title = "модерация"
        target = str(params.get("target_label")
                     or params.get("target_username")
                     or payload.get("target_label") or "").strip().lstrip("@")
        if target:
            # Avoid inventing a declension for an arbitrary display name
            # (name after a preposition): the dash keeps the name grammatical for
            # every Russian/custom name while preserving the action identity.
            detail = f"{title} — {target}" if title else f"цель — {target}"
        else:
            detail = title
        return short(detail, 60) if detail else ""
    if key is ProductKey.AVATAR:
        text = (payload.get("description") or payload.get("avatar_name")
                or payload.get("text") or "")
        return short(text, 60) if str(text).strip() else ""
    if key is ProductKey.PERSONALITY_VOTE:
        text = (payload.get("text") or params.get("proposal")
                or params.get("description") or "")
        return short(text, 60) if str(text).strip() else ""
    return ""


#: Backward-compatible presentation alias (existing internal callers/tests).
_order_detail = order_detail



def _conflict_lines(offer: Offer, *,
                    now: datetime | None = None,
                    viewer_user_id: int | None = None) -> list[str]:
    """Current holder / bid / replacement price (SHOP-AUCTION-01 §16)."""
    conflict = getattr(offer, "conflict", None)
    if conflict is None:
        return []
    agreement = getattr(conflict, "agreement", None)
    if isinstance(agreement, Mapping) \
            and str(agreement.get("kind") or "") == "moderation_reverse":
        affected = (agreement.get("affected")
                    or agreement.get("moderation_contributions") or ())
        amount = (conflict.required_xtr
                  if conflict.required_xtr is not None
                  else offer_price_display(offer).public_price_xtr)
        lines = [""]
        known_rows = (isinstance(affected, (list, tuple)) and bool(affected)
                      and all(isinstance(item, Mapping) for item in affected))
        if known_rows:
            lines.append(f"Вкладов в ограничение: {len(affected)}.")
        lines += [
            f"Стоимость снятия: {escape(price_label(amount))}.",
            "Для снятия ограничения нужны твоё подтверждение и одобрение на голосовании.",
        ]
        if known_rows and all(item.get("bid_xtr") == 0 for item in affected):
            lines.append("За бесплатные вклады возврата нет.")
        else:
            lines.append("Если ограничение снимут досрочно, полный возврат "
                         "звёзд оформят только за вклады с подтверждённой "
                         "оплатой.")
        return lines
    if conflict.state.value == "blocked" or conflict.protected:
        reason = conflict.protected_reason or "protected_claim"
        text = ("Сейчас услуга защищена: " + (
            "идёт голосование, перебить её нельзя."
            if reason == "vote_in_progress"
            else "перебить её нельзя."))
        return ["", escape(text)]
    if conflict.state.value != "exclusive":
        return []
    if (conflict.holder_user_id is not None and viewer_user_id is not None
            and int(conflict.holder_user_id) == int(viewer_user_id)):
        holder = "ты"
    else:
        holder = (str(conflict.holder_label or "").strip()
                  or "другой участник")
    lines = ["", f"Сейчас действует: {escape(holder)}."]
    if conflict.value:
        dimension = conflict.value.get("dimension")
        if dimension:
            labels = {
                "answer_language": "язык ответа",
                "reply_length": "длина ответа",
                "formality": "формальность",
                "topic_filter": "тема",
                "address_style": "обращение",
                "core": "характер",
            }
            lines.append(
                f"Правило: {escape(labels.get(str(dimension), 'личность'))}.")
    left = _remaining_label(conflict.active_until, now=now)
    if left:
        lines.append(f"Осталось: {escape(left)}.")
    if conflict.current_bid_xtr:
        lines.append(
            f"Текущая ставка: {escape(price_label(conflict.current_bid_xtr))}.")
    if conflict.biddable:
        amount = (conflict.required_xtr
                  if conflict.required_xtr is not None
                  else offer_price_display(offer).public_price_xtr)
        lines.append(
            f"Стоимость перебития: {escape(price_label(amount))}.")
        # A bid alone does not prove payment. Settlement checks the displaced
        # order only when the replacement actually takes effect.
        lines.append("Действующая услуга прекратится, когда запустится новая.")
        if conflict.current_bid_xtr == 0:
            lines.append("За бесплатный запуск возврата нет.")
        else:
            lines.append("Если оплата прежней услуги подтверждена, при досрочной "
                         "замене её покупателю оформят полный возврат звёзд.")
    else:
        lines.append("Перебить её сейчас нельзя: услуга не участвует "
                     "в аукционе.")
    return lines


def _offer_line(offer: Offer, *, hide_target: bool = False) -> str:
    term = offer_term_label(offer)
    name = offer_name(offer)
    pack = getattr(offer.effective, "pack_size", None)
    if offer.product.key is ProductKey.IMAGE_GENERATION and pack:
        term = f"{int(pack)} " + _plural(int(pack), "генерация", "генерации",
                                         "генераций")
    if (offer.price_xtr is None
            and UnavailableReason.INDEFINITE_UNSUPPORTED in offer.reasons
            and getattr(offer, "tier", None) is not None):
        # The offer has no sellable price, but this is a capability refusal,
        # not a free tariff: show the configured price the admin actually set.
        price = price_label(offer.tier.price_xtr)
    else:
        price = display_price(offer)
    reasons = [reason for reason in offer.reasons
               if not (hide_target
                       and reason is UnavailableReason.TARGET_UNAVAILABLE)]
    reason_text = _reasons_text(reasons)
    head = (f"{name} · {term}"
            if name and name.strip().lower() != term.strip().lower()
            else term)
    if offer.can_purchase or (hide_target and not reasons):
        return f"{head} — {price}"
    return (f"{head} — {price} (недоступно: {reason_text})"
            if reason_text else f"{head} — {price} (недоступно)")


def _reasons_text(reasons: Iterable[UnavailableReason]) -> str:
    mapping = {
        UnavailableReason.MODULE_DISABLED: "магазин сейчас временно недоступен",
        UnavailableReason.PRODUCT_DISABLED: "услуга сейчас отключена",
        UnavailableReason.INVALID_PRICE: "цена настроена некорректно",
        UnavailableReason.ACTION_PRICE_MISSING:
            "не настроена цена разового действия",
        UnavailableReason.INVALID_SCOPE: "услуга доступна только в беседе",
        UnavailableReason.INVALID_DURATION: "такой срок недоступен",
        UnavailableReason.INVALID_TIER: "этот тариф больше недоступен",
        UnavailableReason.TIER_DISABLED: "этот тариф отключён",
        UnavailableReason.INDEFINITE_UNSUPPORTED:
            "бессрочный срок пока не поддерживается",
        UnavailableReason.DIRECTIVE_NOT_ALLOWED: "действие сейчас не разрешено",
        UnavailableReason.NOT_PERMITTED: "нужно быть участником этой беседы",
        UnavailableReason.SLOT_OCCUPIED: "сейчас уже идёт другая платная сессия",
        UnavailableReason.TARGET_UNAVAILABLE: "не хватает описания",
        UnavailableReason.EXECUTOR_UNAVAILABLE:
            "сейчас не удаётся выполнить действие",
        UnavailableReason.VOTE_UNAVAILABLE: "модерация доступна только там, "
                                             "где я могу провести голосование",
        UnavailableReason.CONFIG_INCOMPLETE:
            "не удалось прочитать настройки магазина",
        UnavailableReason.CONFIG_PENDING_MIGRATION:
            "настройки магазина ещё обновляются",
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


_WHOLE_PRODUCT_BLOCKERS = frozenset({
    UnavailableReason.MODULE_DISABLED,
    UnavailableReason.PRODUCT_DISABLED,
    UnavailableReason.INVALID_PRICE,
    UnavailableReason.ACTION_PRICE_MISSING,
    UnavailableReason.CONFIG_INCOMPLETE,
    UnavailableReason.CONFIG_PENDING_MIGRATION,
    UnavailableReason.INVALID_SCOPE,
    UnavailableReason.NOT_PERMITTED,
    UnavailableReason.VOTE_UNAVAILABLE,
    UnavailableReason.DIRECTIVE_NOT_ALLOWED,
    UnavailableReason.EXECUTOR_UNAVAILABLE,
})


def _whole_product_blockers(view: ShopProductOffer
                            ) -> tuple[UnavailableReason, ...]:
    return tuple(reason for reason in _blocking_reasons(view)
                 if reason in _WHOLE_PRODUCT_BLOCKERS)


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
    key = view.product.key
    if _whole_product_blockers(view):
        chosen = _priority_reason(_whole_product_blockers(view))
        text = _reasons_text((chosen,)) if chosen is not None else ""
        if text:
            return text
    if key is ProductKey.MODERATION and isinstance(view.moderation, Mapping):
        if _moderation_action_rows(view):
            return None
    hide_target = key in SEMANTIC_PRODUCTS
    if any(_offer_usable(offer, hide_target=hide_target)
           for offer in view.offers):
        return None
    reasons = _blocking_reasons(view)
    chosen = _priority_reason(reasons)
    if chosen is not None:
        text = _reasons_text((chosen,))
        if text:
            return text
    if key is ProductKey.MODERATION and isinstance(view.moderation, Mapping):
        return "нет доступных действий модерации"
    if key is ProductKey.IMAGE_GENERATION:
        target_missing = any(
            UnavailableReason.TARGET_UNAVAILABLE in offer.reasons
            for offer in view.offers)
        if target_missing:
            return "покупка генераций сейчас недоступна"
    return None


def _tariff_selectable(session: "PanelSession", offer: Offer) -> bool:
    """A vote tariff is selectable once its description is confirmed.

    Before the intake parses the description, vote offers carry
    ``TARGET_UNAVAILABLE``; that reason is resolved by the content confirmation,
    so it must not hide the real tariff buttons.  All other blockers still do.
    """
    price_ok = (owner_bypass(offer)
                or (not owner_price_error(offer)
                    and offer.price_state is not PriceState.INVALID))
    if offer.can_purchase:
        return price_ok
    if (session.product_key is ProductKey.PERSONALITY_VOTE
            and getattr(session, "content_confirmed", False)):
        blocking = {reason for reason in offer.reasons
                    if reason is not UnavailableReason.TARGET_UNAVAILABLE}
        return not blocking and price_ok
    return False


def action_possible(view: ShopProductOffer) -> bool:
    if unavailable_reason(view) is not None:
        return False
    key = view.product.key
    if _whole_product_blockers(view):
        return False
    if key is ProductKey.MODERATION and isinstance(view.moderation, Mapping):
        return bool(_moderation_action_rows(view))
    if key in SEMANTIC_PRODUCTS:
        return bool(view.offers)
    if _missing_price_only(view.offers):
        # Отсутствие цены — бесплатная услуга, а не недоступность. Сам
        # checkout остаётся за каноническим Shop Catalog/Service; если они
        # ещё не исправлены, ниже это честно сообщается.
        return True
    hide_target = key in SEMANTIC_PRODUCTS
    return any(_offer_usable(offer, hide_target=hide_target)
               for offer in view.offers)


# ---------------------------------------------------------------------------
# live-state read model (SHOP-DYNAMIC-PANEL-01)
# ---------------------------------------------------------------------------
def _vote_product(record: object) -> ProductKey | None:
    kind = str(getattr(record, "kind", "") or "")
    if kind == VOTE_KIND_MODERATION:
        return ProductKey.MODERATION
    if kind == VOTE_KIND_PERSONALITY:
        return ProductKey.PERSONALITY_VOTE
    return None


#: Vote states whose ``closes_at`` is the live voting deadline.
_VOTE_DEADLINE_STATES = frozenset({
    VOTE_PUBLISHING, VOTE_OPEN, VOTE_FINALIZING,
    VOTE_APPROVED, VOTE_EXECUTING,
})


def vote_status_text(record: object) -> str:
    """Canonical human vote status from one durable ``shop_votes`` row.

    Returns an empty string for an unknown/absent state so callers fall back
    to the order-level status instead of inventing a vote phase.
    """
    state = str(getattr(record, "state", "") or "")
    if state == VOTE_PUBLISHING:
        return "публикуется"
    if state == VOTE_FINALIZING:
        return "завершается"
    if state in (VOTE_APPROVED, VOTE_EXECUTING):
        return "исполняется"
    if state == VOTE_OPEN:
        if decision_mode_of(getattr(record, "intent", None) or {}) \
                == DECISION_OWNER_CONFIRMATION:
            return "ожидает подтверждения владельца"
        return "идёт голосование"
    if state == VOTE_REJECTED:
        return "голосование отклонено"
    if state == VOTE_CANCELLED:
        return "отменено"
    if state == VOTE_FAILED:
        return "ошибка исполнения"
    if state == VOTE_EXECUTED:
        return "выполнено"
    if state == VOTE_EXPIRED:
        return "срок роли истёк"
    return ""


def vote_deadline(record: object) -> datetime | None:
    """Canonical vote deadline from durable ``closes_at`` (never quote TTL).

    A terminal/closed vote has no live voting deadline; a missing/zero
    ``closes_at`` returns ``None`` so the caller does not invent one.
    """
    state = str(getattr(record, "state", "") or "")
    if state not in _VOTE_DEADLINE_STATES:
        return None
    try:
        closes_at = int(getattr(record, "closes_at", 0) or 0)
    except (TypeError, ValueError):
        return None
    if closes_at <= 0:
        return None
    return datetime.fromtimestamp(closes_at, tz=timezone.utc)


def _votes_by_order(votes: object) -> dict[str, object]:
    """Latest vote record per order from a mapping or record sequence."""
    if not votes:
        return {}
    records = votes.values() if isinstance(votes, Mapping) else votes
    out: dict[str, object] = {}
    revisions: dict[str, int] = {}
    for record in records:
        order_id = str(getattr(record, "order_id", "") or "")
        if not order_id:
            continue
        try:
            revision = int(getattr(record, "revision", 0) or 0)
        except (TypeError, ValueError):
            revision = 0
        if order_id in out and revision < revisions.get(order_id, 0):
            continue
        out[order_id] = record
        revisions[order_id] = revision
    return out


def _vote_quorum(record: object) -> tuple[int | None, int | None]:
    intent = getattr(record, "intent", None)
    if not isinstance(intent, Mapping):
        return None, None
    quorum = intent.get("effective_quorum", intent.get("configured_quorum"))
    eligible = intent.get("eligible_voters")
    try:
        quorum_value = int(quorum) if quorum is not None else None
    except (TypeError, ValueError):
        quorum_value = None
    if quorum_value is not None and quorum_value <= 0:
        # New deterministic votes have no quorum; the active-vote card must
        # not render a zero quorum even for rows created before this cleanup.
        return None, None
    try:
        eligible_value = int(eligible) if eligible is not None else None
    except (TypeError, ValueError):
        eligible_value = None
    return quorum_value, eligible_value


def _terminal_status(order: Order, *, now: datetime | None = None,
                     live_order_ids: Iterable[str] = ()) -> bool:
    if order.status in (OrderStatus.CANCELLED, OrderStatus.FAILED,
                        OrderStatus.REFUNDED):
        return True
    if order.status is not OrderStatus.DELIVERED:
        return False
    if active_session_cancelled(order):
        return True
    if str(order.order_id) in {str(value) for value in live_order_ids}:
        return False
    if order.product_key in EFFECT_SESSION_PRODUCTS:
        # Delivered effect session with no confirmed live directive/overlay is
        # terminal now.  The original quote term is not evidence of a live
        # effect (owner §6): a stopped/replaced effect must not linger as
        # "Действует до …" until that term elapses.
        return True
    return not is_active(order, now=now)


#: Financial outcomes that must be composed with a formally proven
#: replacement. They come from the canonical ``status_text`` renderer, never
#: from a second money source or label table.
_REFUND_CHECK = "Возврат звёзд требует проверки"
_REPLACEMENT_FINANCIAL_LABELS = frozenset({
    _REFUND_CHECK,
    "Возвращаю звёзды",
    "Проверяю состояние платежа",
    "Звёзды возвращены",
})


def _replacement_status(order: Order, *,
                        late_refund_state: str | None,
                        now: datetime | None,
                        chat_id: int | None = None) -> str:
    """Compose the formally proven replacement with the canonical financial
    status. ``status_text`` owns precedence for the order and its ledger.
    """
    financial = status_text(
        order, now=now, late_refund_state=late_refund_state, chat_id=chat_id)
    if financial in _REPLACEMENT_FINANCIAL_LABELS:
        return f"{REPLACED_STATUS} · {financial}"
    return REPLACED_STATUS


def _completion_status(order: Order, *, is_live: bool = False,
                       now: datetime | None = None,
                       late_refund_state: str | None = None,
                       chat_id: int | None = None) -> str:
    """Honest terminal label for delivered effect sessions.

    A delivered personality/task whose confirmed effect is gone has actually
    completed its run; it is never rendered as an ongoing "Действует до …"
    service just because the purchased quote term is still in the future.

    Financial/refund state keeps ``status_text`` priority: a delivered order
    with ``REFUND_PENDING``/``REFUND_ATTENTION`` or ``REFUNDED`` must report the
    refund, not "Выполнено" (the admin refund path keeps it DELIVERED while the
    refund is pending).
    """
    if order.financial_state in (FinancialState.REFUND_ATTENTION,
                                 FinancialState.REFUND_PENDING):
        return status_text(order, now=now,
                           late_refund_state=late_refund_state,
                           chat_id=chat_id)
    if (order.status is OrderStatus.REFUNDED
            or order.financial_state is FinancialState.REFUNDED):
        return "Звёзды возвращены"
    if active_session_cancelled(order):
        return "Отменено"
    if order.status is OrderStatus.DELIVERED \
            and order.product_key in EFFECT_SESSION_PRODUCTS and not is_live:
        return "Выполнено"
    return status_text(order, now=now, late_refund_state=late_refund_state,
                       chat_id=chat_id)


def _replaced_moment(value: datetime | None,
                     order: Order) -> datetime | None:
    """Replacement timestamp with the order's own update time as fallback."""
    return _as_utc(value) or _as_utc(order.updated_at)


def _is_recent(moment: datetime | None, *, now: datetime) -> bool:
    value = _as_utc(moment)
    return bool(value is not None
                and now - value <= RECENT_COMPLETION_WINDOW)


def live_state(orders: Sequence[Order], *,
               live_order_ids: Iterable[str] = (),
               votes: Sequence[object] = (),
               names: Mapping[int, str] | None = None,
               viewer_user_id: int | None = None,
               slot_holders: Mapping[str, str] | None = None,
               replaced_at: Mapping[str, datetime | None] | None = None,
               late_refund_states: Mapping[str, str] | None = None,
               chat_labels: Mapping[int, str] | None = None,
               now: datetime | None = None,
               limit: int = 8,
               recent_limit: int = RECENT_SAMPLE_LIMIT) -> PanelLive:
    """Split durable orders/votes into active, in-process and recent views.

    Pure and typed: it only reads order status/quote facts, the confirmed live
    effect ids supplied by the caller, the replacement rows (old order id →
    displacement moment), the vote lifecycle records and the current claim
    holders from ``Offer.conflict``.  It never decides money, availability or
    cancellation.
    """
    moment = _as_utc(now) or datetime.now(timezone.utc)
    live_ids = {str(value) for value in (live_order_ids or ())}
    holders = {str(key): str(value)
               for key, value in (slot_holders or {}).items() if value}
    replaced = {str(key): value
                for key, value in (replaced_at or {}).items()}
    late_refunds = {str(key): str(value)
                    for key, value in (late_refund_states or {}).items()}
    vote_products = {_vote_product(record) for record in votes}
    vote_order_ids = {str(getattr(record, "order_id", "") or "")
                      for record in votes}

    active_all: list[ServiceEntry] = []
    process_all: list[ProcessEntry] = []
    recent_all: list[CompletionEntry] = []

    for order in orders:
        key = order.product_key
        order_id = str(order.order_id)
        if key is ProductKey.IMAGE_GENERATION:
            # A personal generation pack is never a chat-visible service.
            continue
        if order_id in replaced:
            # A durable replacement row is the authoritative displacement
            # signal, independent of whether the new holder's claim is still
            # alive or the old quote term has already passed.
            recent_all.append(CompletionEntry(
                product_key=key,
                status=_replacement_status(
                    order, late_refund_state=late_refunds.get(order_id),
                    now=moment),
                user_id=order.buyer_user_id,
                initiator=_initiator_name(
                    order.buyer_user_id, names, viewer_user_id),
                at=_replaced_moment(replaced[order_id], order),
                detail=order_detail(order)))
            continue
        if key in SLOT_PANEL_PRODUCTS:
            holder = holders.get(key.value)
            if holder and order_id != holder:
                # Another holder proves only that the slot is occupied; it does
                # NOT prove this order was executed or replaced. Show the
                # canonical financial/lifecycle fact, not a fictional
                # replacement. A formal ``replaced_at`` row is handled above
                # and may compose the real replacement with a real refund.
                late_state = late_refunds.get(order_id)
                if late_state:
                    status = status_text(
                        order, now=moment, late_refund_state=late_state)
                elif order.status is OrderStatus.DELIVERED:
                    status = _completion_status(
                        order, is_live=False, now=moment,
                        late_refund_state=None)
                elif _terminal_status(order, now=moment):
                    status = status_text(order, now=moment)
                else:
                    continue
                recent_all.append(CompletionEntry(
                    product_key=key,
                    status=status,
                    user_id=order.buyer_user_id,
                    initiator=_initiator_name(
                        order.buyer_user_id, names, viewer_user_id),
                    at=_as_utc(order.updated_at),
                    detail=order_detail(order)))
                continue
        if order.status is OrderStatus.DELIVERED:
            if active_session_cancelled(order):
                recent_all.append(CompletionEntry(
                    product_key=key, status="Отменено",
                    user_id=order.buyer_user_id,
                    initiator=_initiator_name(
                        order.buyer_user_id, names, viewer_user_id),
                    at=_as_utc(order.updated_at),
                    detail=order_detail(order)))
                continue
            if key in EFFECT_SESSION_PRODUCTS:
                is_live = order.order_id in live_ids
            else:
                is_live = is_active(order, now=moment)
            if is_live:
                active_chat_id = _order_time_chat_id(order)
                active_all.append(ServiceEntry(
                    product_key=key,
                    user_id=order.buyer_user_id,
                    initiator=_initiator_name(
                        order.buyer_user_id, names, viewer_user_id),
                    detail=order_detail(order),
                    scope=_order_quote_scope(order),
                    active_until=_active_until(order, now=moment),
                    chat_id=active_chat_id,
                    chat_label=_chat_label_for(active_chat_id, chat_labels),
                    indefinite=_order_indefinite(order)))
            else:
                recent_all.append(CompletionEntry(
                    product_key=key,
                    status=_completion_status(
                        order, is_live=False, now=moment,
                        late_refund_state=late_refunds.get(order_id)),
                    user_id=order.buyer_user_id,
                    initiator=_initiator_name(
                        order.buyer_user_id, names, viewer_user_id),
                    at=_as_utc(order.updated_at),
                    detail=order_detail(order)))
            continue
        if order.status in (OrderStatus.PAID, OrderStatus.AUTHORIZED_UNPAID,
                           OrderStatus.EXECUTING):
            if order.order_id in vote_order_ids and key in vote_products:
                continue
            process_chat_id = _order_time_chat_id(order)
            process_all.append(ProcessEntry(
                product_key=key, status=status_text(
                    order, now=moment,
                    late_refund_state=late_refunds.get(order_id),
                    chat_id=process_chat_id),
                user_id=order.buyer_user_id,
                initiator=_initiator_name(
                    order.buyer_user_id, names, viewer_user_id),
                until=_active_until(order, now=moment),
                detail=order_detail(order),
                chat_id=process_chat_id,
                chat_label=_chat_label_for(process_chat_id, chat_labels)))
            continue
        if order.status is OrderStatus.AWAITING_PAYMENT:
            if viewer_user_id is not None \
                    and int(order.buyer_user_id) == int(viewer_user_id):
                process_chat_id = _order_time_chat_id(order)
                process_all.append(ProcessEntry(
                    product_key=key, status=status_text(
                        order, now=moment,
                        late_refund_state=late_refunds.get(order_id),
                        chat_id=process_chat_id),
                    user_id=order.buyer_user_id,
                    initiator="Вы", detail=order_detail(order),
                    chat_id=process_chat_id,
                    chat_label=_chat_label_for(process_chat_id, chat_labels)))
            continue
        if _terminal_status(order, now=moment, live_order_ids=live_ids):
            recent_all.append(CompletionEntry(
                product_key=key, status=status_text(
                    order, now=moment,
                    late_refund_state=late_refunds.get(order_id)),
                user_id=order.buyer_user_id,
                initiator=_initiator_name(
                    order.buyer_user_id, names, viewer_user_id),
                at=_as_utc(order.updated_at),
                detail=order_detail(order)))

    process_votes: list[ProcessEntry] = []
    for record in votes:
        key = _vote_product(record)
        if key is None:
            continue
        quorum, eligible = _vote_quorum(record)
        closes_at = int(getattr(record, "closes_at", 0) or 0)
        buyer = getattr(record, "buyer_user_id", None)
        vote_text = str(getattr(record, "proposal_text", "") or "").strip()
        if not vote_text:
            intent = getattr(record, "intent", None)
            if isinstance(intent, Mapping):
                action_key = str(intent.get("capability")
                                 or intent.get("action") or "").strip()
                if action_key:
                    try:
                        vote_text = moderation_intent.capability_action_text(
                            action_key)
                    except Exception:      # noqa: BLE001 — human fallback
                        vote_text = "модерация"
        vote_chat = getattr(record, "chat_id", None)
        vote_chat_id = int(vote_chat) if vote_chat is not None else None
        process_votes.append(ProcessEntry(
            product_key=key,
            status=vote_status_text(record) or "идёт голосование",
            user_id=int(buyer) if buyer is not None else None,
            initiator=_initiator_name(
                int(buyer) if buyer is not None else None,
                names, viewer_user_id),
            until=(datetime.fromtimestamp(closes_at, tz=timezone.utc)
                   if closes_at > 0 else None),
            quorum=quorum, eligible_voters=eligible,
            detail=short(vote_text, 60) if vote_text else "",
            chat_id=vote_chat_id,
            chat_label=_chat_label_for(vote_chat_id, chat_labels)))

    active_all.sort(key=lambda entry: (
        entry.active_until is None,
        _as_utc(entry.active_until) or moment))
    process_all.sort(key=lambda entry: (
        entry.until is None, _as_utc(entry.until) or moment))
    recent_all = [entry for entry in recent_all
                  if _is_recent(entry.at, now=moment)]
    recent_all.sort(key=lambda entry: _as_utc(entry.at) or moment,
                    reverse=True)
    in_process = [*process_votes, *process_all]
    return PanelLive(
        active=tuple(active_all[:max(0, int(limit))]),
        in_process=tuple(in_process[:max(0, int(limit))]),
        recent=tuple(recent_all[:max(0, int(recent_limit))]),
        total_active=len(active_all),
        total_in_process=len(in_process),
        total_recent=len(recent_all))


def history_entries(orders: Sequence[Order], *,
                    live_order_ids: Iterable[str] = (),
                    names: Mapping[int, str] | None = None,
                    viewer_user_id: int | None = None,
                    replaced_at: Mapping[str, datetime | None] | None = None,
                    late_refund_states: Mapping[str, str] | None = None,
                    now: datetime | None = None) -> tuple[CompletionEntry, ...]:
    """Public-safe terminal history (no prices, no task text, no prompts)."""
    moment = _as_utc(now) or datetime.now(timezone.utc)
    live_ids = {str(value) for value in (live_order_ids or ())}
    replaced = {str(key): value
                for key, value in (replaced_at or {}).items()}
    late_refunds = {str(key): str(value)
                    for key, value in (late_refund_states or {}).items()}
    entries: list[CompletionEntry] = []
    for order in orders:
        if order.product_key in PRIVATE_HISTORY_PRODUCTS:
            continue
        order_id = str(order.order_id)
        if order_id in replaced:
            entries.append(CompletionEntry(
                product_key=order.product_key,
                status=_replacement_status(
                    order, late_refund_state=late_refunds.get(order_id),
                    now=moment),
                user_id=order.buyer_user_id,
                initiator=_initiator_name(
                    order.buyer_user_id, names, viewer_user_id),
                at=_replaced_moment(replaced[order_id], order),
                detail=order_detail(order)))
            continue
        if not _terminal_status(order, now=moment,
                                live_order_ids=live_ids):
            continue
        entries.append(CompletionEntry(
            product_key=order.product_key,
            status=_completion_status(order,
                                      is_live=order_id in live_ids,
                                      now=moment,
                                      late_refund_state=late_refunds.get(
                                          order_id)),
            user_id=order.buyer_user_id,
            initiator=_initiator_name(
                order.buyer_user_id, names, viewer_user_id),
            at=_as_utc(order.updated_at),
            detail=order_detail(order)))
    entries.sort(key=lambda entry: _as_utc(entry.at) or moment, reverse=True)
    return tuple(entries)


def _active_line(entry: ServiceEntry, *, now: datetime,
                 chat_id: int | None = None) -> str:
    emoji = product_emoji(entry.product_key)
    label = product_label(entry.product_key)
    title = f"{emoji} <b>{escape(label)}</b>"
    if entry.detail:
        title += f" — {escape(entry.detail)}"
    facts: list[str] = []
    if entry.initiator:
        facts.append(escape(entry.initiator))
    scope_fact = _scope_fact(
        entry.scope, entry.chat_label,
        fallback_chat_id=chat_id, chat_id=entry.chat_id, limit=28)
    if scope_fact:
        facts.append(escape(scope_fact))
    if entry.active_until is not None:
        moment_chat = entry.chat_id if entry.chat_id is not None else chat_id
        end = _format_moment(entry.active_until, chat_id=moment_chat)
        left = _remaining_label(int(entry.active_until.timestamp()), now=now)
        if end:
            facts.append(f"действует до {end}")
        if left:
            facts.append(f"осталось {left}")
    elif entry.indefinite:
        facts.append("бессрочно")
    return title + ("\n" + " · ".join(facts) if facts else "")


def _process_line(entry: ProcessEntry, *, now: datetime,
                  chat_id: int | None = None) -> str:
    emoji = product_emoji(entry.product_key)
    label = product_label(entry.product_key)
    title = f"{emoji} <b>{escape(label)}</b>"
    if entry.detail:
        title += f" — {escape(entry.detail)}"
    title += f" — {escape(entry.status)}"
    facts: list[str] = []
    if entry.initiator:
        facts.append(escape(entry.initiator))
    if entry.chat_id is not None or entry.chat_label:
        scope_fact = _scope_fact(
            ProductScope.CHAT, entry.chat_label,
            fallback_chat_id=chat_id, chat_id=entry.chat_id, limit=28)
        if scope_fact:
            facts.append(escape(scope_fact))
    if entry.quorum is not None:
        if entry.eligible_voters is not None:
            facts.append(f"кворум {entry.quorum} из {entry.eligible_voters}")
        else:
            facts.append(f"кворум {entry.quorum}")
    if entry.until is not None:
        moment_chat = entry.chat_id if entry.chat_id is not None else chat_id
        end = _format_moment(entry.until, chat_id=moment_chat)
        left = _remaining_label(int(entry.until.timestamp()), now=now)
        if end:
            facts.append(f"до {end}")
        if left:
            facts.append(f"осталось {left}")
    return title + ("\n" + " · ".join(facts) if facts else "")


def _completion_symbol(status: str) -> str:
    text = str(status or "").lower()
    if text.startswith("проверяю"):
        return "…"
    if text.startswith("отмен") or text.startswith("не получилось"):
        return "✗"
    if "возвращ" in text:
        return "↩"
    if "заменен" in text:
        return "↺"
    return "✓"


def _completion_line(entry: CompletionEntry, *, now: datetime,
                     chat_id: int | None = None) -> str:
    del chat_id
    emoji = product_emoji(entry.product_key)
    label = product_label(entry.product_key)
    title = f"{emoji} <b>{escape(label)}</b>"
    if entry.detail:
        title += f" — {escape(entry.detail)}"
    facts = [escape(entry.status)]
    if entry.initiator:
        facts.insert(0, escape(entry.initiator))
    when = _relative_label(entry.at, now=now)
    if when:
        facts.append(when)
    return f"{_completion_symbol(entry.status)} {title} — " + " · ".join(facts)


def _product_state_lines(key: ProductKey, live: PanelLive | None, *,
                         now: datetime, chat_id: int | None = None) -> list[str]:
    if live is None:
        return []
    active = next((entry for entry in live.active
                   if entry.product_key is key), None)
    if active is not None:
        title = "Сейчас: активно"
        if active.detail:
            title += f" — {escape(active.detail)}"
        facts: list[str] = []
        if active.initiator:
            facts.append(escape(active.initiator))
        if active.scope is ProductScope.GLOBAL:
            facts.append("во всех чатах")
        if active.active_until is not None:
            end = _format_moment(active.active_until, chat_id=chat_id)
            left = _remaining_label(int(active.active_until.timestamp()),
                                   now=now)
            if end:
                facts.append(f"до {end}")
            if left:
                facts.append(f"осталось {left}")
        elif active.indefinite:
            facts.append("бессрочно")
        return [title + (" · " + " · ".join(facts) if facts else "")]
    process = next((entry for entry in live.in_process
                    if entry.product_key is key), None)
    if process is not None:
        facts = []
        if process.initiator:
            facts.append(escape(process.initiator))
        if process.until is not None:
            end = _format_moment(process.until, chat_id=chat_id)
            left = _remaining_label(int(process.until.timestamp()), now=now)
            if end:
                facts.append(f"до {end}")
            if left:
                facts.append(f"осталось {left}")
        return [f"Сейчас: {escape(process.status)}"
                + (" · " + " · ".join(facts) if facts else "")]
    recent = next((entry for entry in live.recent
                   if entry.product_key is key), None)
    if recent is not None:
        when = _relative_label(recent.at, now=now)
        tail = f" · {when}" if when else ""
        return [f"Недавно завершено: {_completion_symbol(recent.status)} "
                f"{escape(recent.status)}{tail}"]
    return []


def _possessive_name(name: str) -> str | None:
    """Best-effort possessive form for the shop title.

    The product keeps one canonical character source: the bot's Telegram
    profile name (``Bot.me().first_name``). A dedicated genitive/possessive
    field does not exist; only the safe Russian pattern -ок/-ёк → -ка is
    declined (Базовичок → Базовичка). Everything else keeps the nominative
    name after a dash instead of inventing a broken word form.
    """
    cleaned = str(name or "").strip()
    lowered = cleaned.lower()
    if len(cleaned) > 2 and (lowered.endswith("ок") or lowered.endswith("ёк")):
        return cleaned[:-2] + "ка"
    return None


def shop_title(bot_name: str | None) -> str:
    """Заголовок магазина из имени характера, без захардкоженного бренда."""
    cleaned = str(bot_name or "").strip()
    if not cleaned:
        return "🛒 <b>Магазин</b>"
    possessive = _possessive_name(cleaned)
    if possessive is not None:
        return f"🛒 <b>Магазин {escape(possessive)}</b>"
    return f"🛒 <b>Магазин</b> — {escape(cleaned)}"


def _home_active_line(entry: ServiceEntry, *, now: datetime,
                      chat_id: int | None = None) -> str:
    """One compact chat-service line for the main menu (no technical ids)."""
    emoji = product_emoji(entry.product_key)
    label = product_label(entry.product_key)
    head = f"• {emoji} <b>{escape(label)}</b>"
    if entry.detail:
        head += f" — {escape(entry.detail)}"
    facts: list[str] = []
    if entry.initiator:
        facts.append(escape(entry.initiator))
    scope_fact = _scope_fact(
        entry.scope, entry.chat_label,
        fallback_chat_id=chat_id, chat_id=entry.chat_id, limit=24)
    if scope_fact == "во всех чатах":
        facts.append(escape(scope_fact))
    if entry.active_until is not None:
        moment_chat = entry.chat_id if entry.chat_id is not None else chat_id
        end = _format_moment(entry.active_until, chat_id=moment_chat)
        left = _remaining_label(int(entry.active_until.timestamp()), now=now)
        if end:
            facts.append(f"до {end}")
        if left:
            facts.append(f"осталось {left}")
    elif entry.indefinite:
        facts.append("бессрочно")
    return head + (" · " + " · ".join(facts) if facts else "")


def _home_process_line(entry: ProcessEntry, *, now: datetime,
                       chat_id: int | None = None) -> str:
    """One compact in-process vote/order line for the main menu."""
    emoji = product_emoji(entry.product_key)
    label = product_label(entry.product_key)
    head = f"• {emoji} <b>{escape(label)}</b>"
    if entry.detail:
        head += f" — {escape(entry.detail)}"
    facts: list[str] = []
    if entry.status:
        facts.append(escape(entry.status))
    if entry.initiator:
        facts.append(escape(entry.initiator))
    if entry.until is not None:
        moment_chat = entry.chat_id if entry.chat_id is not None else chat_id
        end = _format_moment(entry.until, chat_id=moment_chat)
        left = _remaining_label(int(entry.until.timestamp()), now=now)
        if end:
            facts.append(f"до {end}")
        if left:
            facts.append(f"осталось {left}")
    return head + (" · " + " · ".join(facts) if facts else "")


def home_view(views: Sequence[ShopProductOffer], *,
              showcase_url: str | None = None,
              live: PanelLive | None = None,
              now: datetime | None = None,
              bot_name: str | None = None,
              chat_id: int | None = None) -> PanelView:
    by_key = {view.product.key: view for view in views}

    def enabled(key: ProductKey) -> bool:
        view = by_key.get(key)
        if view is None:
            return False
        effective = getattr(view, "effective", None)
        return bool(getattr(effective, "enabled", True))

    moment = _as_utc(now) or datetime.now(timezone.utc)
    state = live or PanelLive()
    personality_keys = [key for key in (ProductKey.PERSONALITY,
                                        ProductKey.PERSONALITY_VOTE)
                        if enabled(key)]
    items: list[tuple[str, str]] = []
    if personality_keys:
        items.append((
            HOME_SERVICE_LINES[ProductKey.PERSONALITY],
            f"{PANEL_CALLBACK_PREFIX}:per"))
    for key, data in (
            (ProductKey.TASK,
             f"{PANEL_CALLBACK_PREFIX}:p:{ProductKey.TASK.value}"),
            (ProductKey.MODERATION,
             f"{PANEL_CALLBACK_PREFIX}:p:{ProductKey.MODERATION.value}"),
            (ProductKey.AVATAR,
             f"{PANEL_CALLBACK_PREFIX}:p:{ProductKey.AVATAR.value}"),
            (ProductKey.IMAGE_GENERATION,
             f"{PANEL_CALLBACK_PREFIX}:p:"
             f"{ProductKey.IMAGE_GENERATION.value}")):
        if enabled(key):
            items.append((HOME_SERVICE_LINES[key], data))

    lines = [shop_title(bot_name)]
    if items:
        lines.extend(text for text, _data in items)
        lines.append("")
        lines.append("Выбери услугу, с оформлением я помогу.")
    if state.active or state.in_process:
        lines.append("")
        lines.append("⚡ <b>Активные услуги чата</b>")
        lines.extend(_home_active_line(entry, now=moment, chat_id=chat_id)
                     for entry in state.active)
        lines.extend(_home_process_line(entry, now=moment, chat_id=chat_id)
                     for entry in state.in_process)
        shown = len(state.active) + len(state.in_process)
        total = int(state.total_active) + int(state.total_in_process)
        if total > shown:
            lines.append(f"…и ещё {total - shown}")

    rows: list[tuple[PanelButton, ...]] = []
    pair: list[PanelButton] = []
    for _text, data in items:
        label = {
            "sp:per": "🧠 Личность",
            "sp:p:task": "📋 Поручения",
            "sp:p:moderation": "⚖️ Модерация",
            "sp:p:avatar": "👤 Аватар",
            "sp:p:image_generation": "🎨 Генерации",
        }[data]
        pair.append(PanelButton(label, data))
        if len(pair) == 2:
            rows.append(tuple(pair))
            pair = []
    if pair:
        rows.append(tuple(pair))
    rows.append((
        PanelButton("Мои покупки", f"{PANEL_CALLBACK_PREFIX}:mine"),
        PanelButton("История услуг", f"{PANEL_CALLBACK_PREFIX}:hist"),
    ))
    rows.append((
        PanelButton("Мои активные услуги",
                    f"{PANEL_CALLBACK_PREFIX}:active"),
        PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close"),
    ))
    if showcase_url:
        rows.append((PanelButton("Открыть витрину ↗", url=showcase_url),))
    return PanelView("\n".join(lines), tuple(rows))


def personality_choice_view(*, immediate: bool, vote: bool,
                            vote_cheaper: bool = False) -> PanelView:
    """One «Личность» section: two independent ways, no third product."""
    lines = [
        "🧠 <b>Личность</b>",
        "",
        "Измени мой характер и манеру общения на выбранное время.",
    ]
    if immediate and vote:
        if vote_cheaper:
            lines += [
                "",
                "Можно изменить личность сразу или дешевле, через голосование "
                "в чате.",
            ]
        else:
            lines += [
                "",
                "Можно изменить личность сразу или через голосование в чате.",
            ]
    elif immediate:
        lines += [
            "",
            "Можно изменить личность сразу.",
        ]
    elif vote:
        lines += [
            "",
            "Можно изменить личность через голосование в чате.",
        ]
    lines += [
        "",
        "Например: сделай меня параноиком, заставь общаться как старый дед "
        "или отвечать исключительно стихами.",
    ]
    rows: list[tuple[PanelButton, ...]] = []
    if immediate:
        rows.append((PanelButton(
            "Изменить личность",
            f"{PANEL_CALLBACK_PREFIX}:start:"
            f"{ProductKey.PERSONALITY.value}:0"),))
    if vote:
        rows.append((PanelButton(
            "Предложить через голосование",
            f"{PANEL_CALLBACK_PREFIX}:start:"
            f"{ProductKey.PERSONALITY_VOTE.value}:0"),))
    rows.append((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:home"),
        PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close"),
    ))
    return PanelView("\n".join(lines), tuple(rows))


def with_resume(view: PanelView, token: str) -> PanelView:
    """Add the single «continue saved checkout» entry to the current panel.

    The old checkout message may have been cleaned up as an idle/inactive
    window; the durable draft survives and is resumed from the live shop
    surface instead of a chain of old messages.
    """
    rows: list[tuple[PanelButton, ...]] = [
        (PanelButton("Продолжить оформление",
                     f"{PANEL_CALLBACK_PREFIX}:r:{token}"),),
        *view.rows,
    ]
    return PanelView(view.text, tuple(rows))


PRODUCT_CTA_LABELS: dict[ProductKey, str] = {
    ProductKey.PERSONALITY: "Изменить личность",
    ProductKey.PERSONALITY_VOTE: "Предложить через голосование",
    ProductKey.TASK: "Дать поручение",
    ProductKey.MODERATION: "Предложить модерацию",
    ProductKey.AVATAR: "Изменить аватар",
    ProductKey.IMAGE_GENERATION: "Купить генерации",
}

PRODUCT_HEADINGS: dict[ProductKey, str] = {
    ProductKey.PERSONALITY: "🧠 <b>Личность</b>",
    ProductKey.PERSONALITY_VOTE: "🗳 <b>Личность через голосование</b>",
    ProductKey.TASK: "📋 <b>Поручения</b>",
    ProductKey.MODERATION: "⚖️ <b>Модерация</b>",
    ProductKey.AVATAR: "👤 <b>Аватар</b>",
    ProductKey.IMAGE_GENERATION: "🎨 <b>Генерации</b>",
}


def _offer_reasons(offer: Offer, *,
                   hide_target: bool = False) -> list[UnavailableReason]:
    return [reason for reason in offer.reasons
            if not (hide_target
                    and reason is UnavailableReason.TARGET_UNAVAILABLE)]


def _offer_usable(offer: Offer, *, hide_target: bool = False) -> bool:
    if owner_price_error(offer) or offer.price_state is PriceState.INVALID:
        return False
    reasons = _offer_reasons(offer, hide_target=hide_target)
    if any(reason in BLOCKING_REASONS for reason in reasons):
        return False
    if UnavailableReason.INDEFINITE_UNSUPPORTED in reasons:
        return False
    if offer.can_purchase or (hide_target and not reasons):
        return True
    return _missing_price_only((offer,))


def _displayable_offers(view: ShopProductOffer) -> list[Offer]:
    hide_target = view.product.key in SEMANTIC_PRODUCTS
    return [offer for offer in view.offers
            if _offer_usable(offer, hide_target=hide_target)]


def _moderation_action_rows(view: ShopProductOffer) -> list[Mapping]:
    if not isinstance(view.moderation, Mapping):
        return []
    actions = view.moderation.get("actions")
    if not isinstance(actions, Sequence) or isinstance(
            actions, (str, bytes)):
        return []
    rows: list[Mapping] = []
    for row in actions:
        if not isinstance(row, Mapping) or row.get("available") is False:
            continue
        title = str(row.get("title") or "").strip()
        condition = str(row.get("condition_label") or "").strip()
        if not title or not condition or condition in ("Недоступно",
                                                       "Отключено"):
            continue
        rows.append(row)
    return rows


def _offer_payable_price(offer: Offer | None) -> int | None:
    """Actual payable amount for this buyer, or None when unknown/invalid."""
    if offer is None:
        return None
    if owner_price_error(offer):
        return None
    if owner_bypass(offer):
        return 0
    display = offer_price_display(offer)
    if display.payable_price_xtr is not None:
        try:
            return int(display.payable_price_xtr)
        except (TypeError, ValueError):
            return None
    raw = getattr(offer, "price_xtr", None)
    if raw is None:
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def _product_min_checkout_price(view: ShopProductOffer | None) -> int | None:
    if view is None:
        return None
    prices = [price for price in (
        _offer_payable_price(offer) for offer in _displayable_offers(view))
        if price is not None]
    if not prices:
        for offer in view.offers:
            price = _offer_payable_price(offer)
            if price is not None:
                prices.append(price)
    return min(prices) if prices else None


def personality_vote_cheaper(views: Sequence[ShopProductOffer]) -> bool:
    """True only when the vote way actually costs less than immediate change."""
    by_key = {view.product.key: view for view in views}
    immediate = _product_min_checkout_price(by_key.get(ProductKey.PERSONALITY))
    vote = _product_min_checkout_price(
        by_key.get(ProductKey.PERSONALITY_VOTE))
    if immediate is None or vote is None:
        return False
    return vote < immediate


def _contextual_tariff_head(product_key: ProductKey, offer: Offer) -> str:
    term = offer_term_label(offer)
    name = offer_name(offer)
    if product_key in (ProductKey.PERSONALITY, ProductKey.PERSONALITY_VOTE):
        base = "Личность бессрочно" if term == "бессрочно" \
            else f"Личность на {term}"
        if name and name.strip().lower() != term.strip().lower():
            return f"{name} · {base}"
        return base
    if product_key is ProductKey.MODERATION:
        base = "Ограничение бессрочно" if term == "бессрочно" \
            else f"Ограничение на {term}"
        if name and name.strip().lower() != term.strip().lower():
            return f"{name} · {base}"
        return base
    if product_key is ProductKey.AVATAR:
        base = "Аватар бессрочно" if term == "бессрочно" \
            else f"Аватар на {term}"
        if name and name.strip().lower() != term.strip().lower():
            return f"{name} · {base}"
        return base
    if product_key is ProductKey.TASK:
        if name and name.strip().lower() != term.strip().lower():
            return f"{name} · Поручение"
        return "Поручение"
    if product_key is ProductKey.IMAGE_GENERATION:
        pack = getattr(offer.effective, "pack_size", None)
        count = int(pack) if pack else 1
        return (f"{count} "
                f"{_plural(count, 'генерация', 'генерации', 'генераций')}")
    return offer_term_label(offer)


def _tariff_line(product_key: ProductKey, offer: Offer) -> str:
    head = _contextual_tariff_head(product_key, offer)
    return f"• {escape(head)} — {escape(display_price(offer))}"


def _offer_display_lines(view: ShopProductOffer
                         ) -> tuple[list[Offer], list[str]]:
    key = view.product.key
    hide_target = key in SEMANTIC_PRODUCTS
    usable: list[Offer] = []
    lines: list[str] = []
    for offer in view.offers:
        reasons = _offer_reasons(offer, hide_target=hide_target)
        if _offer_usable(offer, hide_target=hide_target):
            usable.append(offer)
            lines.append(_tariff_line(key, offer))
            continue
        if (UnavailableReason.INDEFINITE_UNSUPPORTED in reasons
                and getattr(offer, "tier", None) is not None
                and not owner_price_error(offer)):
            head = _contextual_tariff_head(key, offer)
            price = display_price(offer)
            if price == "Недоступно" and not owner_bypass(offer):
                tier = getattr(offer, "tier", None)
                price = price_label(getattr(tier, "price_xtr", None))
            lines.append(
                f"• {escape(head)} — {escape(price)} — недоступно: "
                "бессрочный срок пока не поддерживается")
    return usable, lines


def _moderation_tier_summary(row: Mapping, *, paid_only: bool = False) -> str:
    tiers = row.get("tiers")
    if not isinstance(tiers, Sequence) or isinstance(tiers, (str, bytes)):
        return ""
    parts: list[str] = []
    for tier in tiers:
        if not isinstance(tier, Mapping):
            continue
        if tier.get("enabled") is False or tier.get("available") is False:
            continue
        if tier.get("indefinite"):
            term = "бессрочно"
        else:
            term = duration_label(int(tier.get("duration_seconds") or 0))
        price = str(tier.get("price_label") or "").strip()
        if not price:
            value = tier.get("effective_price_xtr")
            if value is None:
                continue
            price = "Бесплатно" if int(value) == 0 else f"{int(value)} ★"
        if paid_only and price == "Бесплатно":
            continue
        parts.append(f"{term} — {price}")
    return "; ".join(parts)


def _moderation_tariff_lines(view: ShopProductOffer) -> list[str]:
    lines: list[str] = []
    for row in _moderation_action_rows(view):
        title = str(row.get("title") or "").strip()
        condition = str(row.get("condition_label") or "").strip()
        tiers = row.get("tiers")
        tier_prices = [
            int(tier.get("effective_price_xtr") or 0)
            for tier in (tiers if isinstance(tiers, Sequence)
                         and not isinstance(tiers, (str, bytes)) else ())
            if isinstance(tier, Mapping)
            and tier.get("enabled") is not False
            and tier.get("available") is not False
            and tier.get("effective_price_xtr") is not None
        ]
        all_tiers_free = bool(tier_prices) and all(
            value == 0 for value in tier_prices)
        if row.get("privilege_label") or all_tiers_free:
            lines.append(f"• {escape(title)} — Бесплатно")
            continue
        if condition.casefold() == "бесплатно":
            lines.append(f"• {escape(title)} — Бесплатно")
            continue
        condition_low = condition.casefold()
        if condition_low == "по тарифам":
            summary = _moderation_tier_summary(row)
            if summary:
                condition = f"По тарифам ({summary})"
        elif condition_low.startswith("бесплатно до") \
                and "по тарифам" in condition_low:
            summary = _moderation_tier_summary(row, paid_only=True)
            if summary:
                condition = f"{condition} ({summary})"
        lines.append(f"• {escape(title)} — {escape(condition)}")
    if lines:
        return lines
    if isinstance(view.moderation, Mapping):
        # Live moderation projection exists and exposes no purchasable action:
        # never fall back to generic product tariffs.
        return []
    return [_tariff_line(view.product.key, offer)
            for offer in _displayable_offers(view)]


def _sentence(text: str) -> str:
    value = str(text or "").strip()
    if not value:
        return ""
    value = value[:1].upper() + value[1:]
    return value if value.endswith((".", "!", "?")) else value + "."


_REASON_PRIORITY: tuple[UnavailableReason, ...] = (
    UnavailableReason.MODULE_DISABLED,
    UnavailableReason.PRODUCT_DISABLED,
    UnavailableReason.INVALID_SCOPE,
    UnavailableReason.NOT_PERMITTED,
    UnavailableReason.VOTE_UNAVAILABLE,
    UnavailableReason.SLOT_OCCUPIED,
    UnavailableReason.INVALID_PRICE,
    UnavailableReason.ACTION_PRICE_MISSING,
    UnavailableReason.CONFIG_INCOMPLETE,
    UnavailableReason.CONFIG_PENDING_MIGRATION,
    UnavailableReason.DIRECTIVE_NOT_ALLOWED,
    UnavailableReason.EXECUTOR_UNAVAILABLE,
    UnavailableReason.INVALID_TIER,
    UnavailableReason.TIER_DISABLED,
    UnavailableReason.INVALID_DURATION,
)


def _priority_reason(reasons: Iterable[UnavailableReason]
                     ) -> UnavailableReason | None:
    values = tuple(dict.fromkeys(reasons))
    for reason in _REASON_PRIORITY:
        if reason in values:
            return reason
    return values[0] if values else None


def _single_unavailable_reason(view: ShopProductOffer) -> str:
    key = view.product.key
    if view.error:
        return "Не удалось проверить доступность. Попробуй позже."
    reasons = _blocking_reasons(view)
    if key is ProductKey.MODERATION \
            and UnavailableReason.VOTE_UNAVAILABLE in reasons:
        return "Модерация доступна только там, где я могу провести голосование."
    chosen = _priority_reason(reasons)
    if chosen is not None:
        text = _reasons_text((chosen,))
        if text:
            if chosen in (UnavailableReason.INVALID_PRICE,
                          UnavailableReason.ACTION_PRICE_MISSING):
                return _sentence(f"Недоступно: {text}")
            return _sentence(text)
    if key is ProductKey.MODERATION and isinstance(view.moderation, Mapping):
        return "Сейчас нет доступных действий модерации."
    if key is ProductKey.IMAGE_GENERATION:
        if any(UnavailableReason.TARGET_UNAVAILABLE in offer.reasons
               for offer in view.offers):
            return "Покупка генераций сейчас недоступна."
    return "Услуга временно недоступна."


def _product_intro_lines(key: ProductKey) -> list[str]:
    if key is ProductKey.TASK:
        return [
            "Поручи мне что-нибудь. Я могу выполнять разовые задания, "
            "работать по расписанию или реагировать на события в чате.",
            "",
            "Например:",
            "- Напомни завтра о встрече.",
            "- Каждое утро присылай новости.",
            "- Когда Вася напишет, отправь ему эту картинку.",
        ]
    if key is ProductKey.MODERATION:
        return [
            "Предложи замутить, кикнуть или забанить участника, удалить "
            "сообщения или снять ограничение.",
            "",
            "Решение принимается голосованием. Если голосов за больше, чем "
            "против, я выполню действие.",
        ]
    if key is ProductKey.AVATAR:
        return [
            "Измени мою аватарку на выбранное время.",
            "",
            "Отправь картинку или ответь на изображение, которое хочешь "
            "поставить.",
        ]
    if key is ProductKey.IMAGE_GENERATION:
        return [
            "Купи генерации, чтобы просить меня создавать и редактировать "
            "изображения.",
            "",
            "Купленные генерации не сгорают.",
        ]
    if key is ProductKey.PERSONALITY:
        return [
            "Измени мой характер и манеру общения на выбранное время.",
        ]
    if key is ProductKey.PERSONALITY_VOTE:
        return [
            "Предложи новую личность: участники чата проголосуют, принимать "
            "ли её.",
            "",
            "Решение принимается голосованием: «За» должно быть больше "
            "«Против»; при равенстве или без голосов предложение "
            "отклоняется. Одного голоса «За» при отсутствии «Против» "
            "достаточно.",
        ]
    return [PRODUCT_UI.get(key, ("", "", "", ""))[2]]


def _product_cta_callback(key: ProductKey, offers: Sequence[Offer]) -> str:
    if key in (ProductKey.TASK, ProductKey.MODERATION):
        return f"{PANEL_CALLBACK_PREFIX}:start:{key.value}:0"
    if key in SEMANTIC_PRODUCTS:
        return f"{PANEL_CALLBACK_PREFIX}:start:{key.value}:0"
    if len(offers) == 1:
        return _start_callback(key, offers[0])
    return f"{PANEL_CALLBACK_PREFIX}:start:{key.value}:0"


def product_view(view: ShopProductOffer, *,
                 live: PanelLive | None = None,
                 viewer_user_id: int | None = None,
                 now: datetime | None = None,
                 chat_id: int | None = None,
                 balance_text: str | None = None) -> PanelView:
    spec = view.product
    key = spec.key
    heading = PRODUCT_HEADINGS.get(
        key, f"{PRODUCT_UI.get(key, ('🛒', '', '', ''))[0]} "
             f"<b>{escape(PRODUCT_UI.get(key, ('', '', '', ''))[1])}</b>")
    intro = _product_intro_lines(key)
    moment = _as_utc(now) or datetime.now(timezone.utc)
    holder_offer = next((offer for offer in view.offers
                         if getattr(offer, "conflict", None) is not None), None)
    conflict_lines = (
        _conflict_lines(holder_offer, now=moment,
                        viewer_user_id=viewer_user_id)
        if holder_offer is not None else [])
    free_effective = (
        getattr(view.effective, "pricing_mode", None) is PricingMode.FREE)

    if key is ProductKey.MODERATION:
        usable_offers: list[Offer] = []
        wholes = _whole_product_blockers(view)
        tariff_lines = [] if (wholes or free_effective) else _moderation_tariff_lines(view)
        operable = (not wholes
                    and (bool(_moderation_action_rows(view)) or (
                        not isinstance(view.moderation, Mapping)
                        and bool(tariff_lines))))
    else:
        usable_offers, tariff_lines = _offer_display_lines(view)
        if free_effective:
            tariff_lines = []
        operable = (bool(usable_offers)
                    or (key in SEMANTIC_PRODUCTS and action_possible(view))
                    or _missing_price_only(view.offers))

    back_rows: tuple[tuple[PanelButton, ...], ...] = ((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:home"),
        PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close"),
    ),)

    def balance_line() -> list[str]:
        if key is not ProductKey.IMAGE_GENERATION:
            return []
        value = str(balance_text or "").strip() or "сейчас недоступен"
        return ["", f"<b>Твой баланс:</b> {escape(value)}"]

    def unavailable_view() -> PanelView:
        lines = [heading, "", *intro, *balance_line()]
        lines += ["", escape(_single_unavailable_reason(view))]
        return PanelView("\n".join(lines), back_rows)

    needs_tariffs = key not in (ProductKey.PERSONALITY,
                                ProductKey.PERSONALITY_VOTE)
    if not operable or (needs_tariffs and not tariff_lines
                        and not free_effective):
        if conflict_lines:
            # An auction holder/protected state is an actual condition of
            # this service, not a generic outage: show the holder terms
            # without inventing purchase buttons.
            conflict_view = [heading, "", *intro, *balance_line()]
            conflict_view += conflict_lines
            return PanelView("\n".join(conflict_view), back_rows)
        return unavailable_view()

    lines = [heading, "", *intro, *balance_line()]
    if conflict_lines:
        lines += conflict_lines
    else:
        state_lines = _product_state_lines(key, live, now=moment,
                                           chat_id=chat_id)
        if state_lines:
            lines += ["", *state_lines]
    if free_effective:
        # Free mode ignores saved tariff grids (they stay preserved in admin)
        # and presents one simple actual price.
        lines += ["", "Стоимость: Бесплатно"]
    elif tariff_lines:
        lines += ["", "<b>Тарифы:</b>"]
        lines.extend(tariff_lines)
    rows: list[tuple[PanelButton, ...]] = []
    if operable:
        label_text = PRODUCT_CTA_LABELS.get(key)
        if label_text is None:
            label_text = cta_label(
                0 if any(owner_bypass(offer) for offer in usable_offers)
                else int(getattr(usable_offers[0], "price_xtr", 0) or 0)
                if usable_offers else 0, key)
        rows.append((PanelButton(
            label_text, _product_cta_callback(key, usable_offers)),))
    rows.extend(back_rows)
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
        if session.product_key is ProductKey.TASK:
            # Preserve the trusted source topic for the order/quote so a
            # fallback plan compilation or restart sees the same context.
            thread_id = getattr(session, "thread_id", None)
            if isinstance(thread_id, int) and not isinstance(thread_id, bool) \
                    and thread_id > 0:
                target["thread_id"] = int(thread_id)
            # The shown preview and the confirmed order use the same compiled
            # plan; it is never re-derived from the natural-language text.
            plan = session_task_plan(session)
            if plan:
                target["plan"] = plan
            refs = getattr(session, "media_refs", None)
            if isinstance(refs, list) and refs:
                target["media_refs"] = [dict(item) for item in refs
                                        if isinstance(item, Mapping)]
    elif session.product_key in (ProductKey.MODERATION,
                                 ProductKey.PERSONALITY_VOTE):
        if session.description:
            target["action"] = session.description
    elif session.product_key is ProductKey.IMAGE_GENERATION:
        if session.description:
            target["prompt"] = session.description
    return target


def apply_offer_selection(session: PanelSession, offer: Offer) -> None:
    """Persist the resolved tariff term on the draft before rendering it.

    A start callback may select a finite term only by duration, leaving
    ``session.tier_id`` empty until the catalog resolves the priced tier.
    The displayed card and its confirmation fingerprint must be built from
    that same resolved tier, not from the pre-resolution request.
    """
    session.duration_seconds = int(offer.duration_seconds or 0)
    tier = getattr(offer, "tier", None)
    session.tier_id = str(getattr(tier, "tier_id", "") or "") or None


def confirmation_fingerprint(session: PanelSession, offer: Offer) -> str:
    """Fingerprint of the exact preview the buyer is confirming.

    Includes the typed target/description, the real tariff term, the server
    price, the catalog pricing revision and the live conflict holder/bid.
    Editing any of them changes the fingerprint, so an old card cannot confirm
    the updated proposal at an unshown price or against another addressee.
    """
    conflict = getattr(offer, "conflict", None)
    tier = getattr(offer, "tier", None)
    payload = {
        "product": session.product_key.value,
        "target": session_target(session),
        "offer_duration": int(getattr(offer, "duration_seconds", 0) or 0),
        # The offer's resolved tier is the tariff actually quoted; the draft's
        # pre-resolution tier_id may still be empty on the first preview.
        "tier_id": str(getattr(tier, "tier_id", "") or ""),
        "indefinite": bool(getattr(offer, "indefinite", False)),
        "price_xtr": (int(offer.price_xtr)
                      if getattr(offer, "price_xtr", None) is not None
                      else None),
        "scope": str(getattr(getattr(offer, "scope", None), "value",
                             getattr(offer, "scope", "")) or ""),
        "pricing_revision": str(
            getattr(getattr(offer, "effective", None), "revision", "") or ""),
        "conflict": {
            "state": str(getattr(getattr(conflict, "state", None), "value",
                                 getattr(conflict, "state", "")) or ""),
            "revision": int(getattr(conflict, "revision", 0) or 0),
            "holder": str(getattr(conflict, "holder_order_id", "") or ""),
            "bid": int(getattr(conflict, "current_bid_xtr", 0) or 0),
            "required": getattr(conflict, "required_xtr", None),
            "agreement": (
                dict(conflict.agreement)
                if isinstance(getattr(conflict, "agreement", None), Mapping)
                else None),
        },
    }
    raw = json.dumps(payload, sort_keys=True, default=str,
                     ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def prompt_view(session: PanelSession) -> PanelView:
    key = session.product_key
    emoji, label, _, requirement = PRODUCT_UI.get(
        key, ("🛒", "Товар", "", ""))
    heading = PRODUCT_HEADINGS.get(
        key, f"{emoji} <b>{escape(label)}</b>")
    if session.stage == "awaiting_image":
        text = f"{heading}\n\n{escape(IMAGE_PROMPT_UI)}"
    else:
        prompt = PROMPT_UI.get(
            key, requirement or "Опиши, что нужно сделать.")
        text = f"{heading}\n\n{escape(prompt)}"
        if session.description:
            text += ("\n\n<b>Текущее описание:</b> "
                     f"{escape(display_excerpt(session.description))}")
    if session.image_file_id:
        text += "\n\n<b>Текущее изображение:</b> выбрано"
    label = getattr(session, "target_chat_label", None)
    if label and key in (ProductKey.PERSONALITY, ProductKey.PERSONALITY_VOTE):
        text += f"\nЛичность для {escape(label)}."
    return PanelView(text, ((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
        PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),
    ),))


def content_confirm_view(session: PanelSession) -> PanelView:
    """Content confirmation before any tariff/commerce (owner §8)."""
    key = session.product_key
    content = escape(session.description or "")
    if key is ProductKey.PERSONALITY:
        text = f"Меняем мою личность на:\n\n{content}\n\nВсе верно?"
        confirm_label = "Да, изменить"
    elif key is ProductKey.PERSONALITY_VOTE:
        text = f"Предлагаем новую личность:\n\n{content}\n\nВсе верно?"
        confirm_label = "Да, предложить"
    else:
        text = f"Все верно?\n\n{content}"
        confirm_label = "Да"
    return PanelView(text, (
        (PanelButton(confirm_label,
                     f"{PANEL_CALLBACK_PREFIX}:cc:{session.token}"),),
        (PanelButton("Изменить", f"{PANEL_CALLBACK_PREFIX}:ce:{session.token}"),
         PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:cx:{session.token}")),
    ))


def _content_label(key: ProductKey) -> str:
    if key is ProductKey.TASK:
        return "Поручение"
    if key in (ProductKey.PERSONALITY, ProductKey.PERSONALITY_VOTE):
        return "Личность"
    if key is ProductKey.MODERATION:
        return "Действие"
    if key is ProductKey.AVATAR:
        return "Изображение"
    if key is ProductKey.IMAGE_GENERATION:
        return "Пакет"
    return "Описание"


def preview_view(session: PanelSession, offer: Offer, *,
                 viewer_user_id: int | None = None,
                 notice: str | None = None,
                 allow_confirm: bool = True,
                 task_plan: Mapping | None = None,
                 now: datetime | None = None) -> PanelView:
    key = session.product_key
    emoji, label, _, _ = PRODUCT_UI.get(key, ("🛒", "Товар", "", ""))
    heading = PRODUCT_HEADINGS.get(
        key, f"{emoji} <b>{escape(label)}</b>")
    lines = [heading]
    full_text = session.description or ""
    excerpt = (full_text if key in (ProductKey.PERSONALITY,
                                    ProductKey.PERSONALITY_VOTE)
               else display_excerpt(full_text))
    if key is ProductKey.PERSONALITY:
        lines.append(f"Личность: {escape(excerpt)}")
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
    if excerpt != full_text:
        lines.append("<i>Показано начало описания.</i>")

    target_label = getattr(session, "target_chat_label", None)
    if target_label and key in (ProductKey.PERSONALITY,
                                ProductKey.PERSONALITY_VOTE):
        lines.append(f"Личность для {escape(target_label)}")
    lines.append(f"Область действия: {_scope_text(offer.scope)}")
    task_scale: str | None = None
    if key is not ProductKey.IMAGE_GENERATION:
        term = offer_term_label(offer)
        name = offer_name(offer)
        term_text = (f"{name} · {term}"
                     if name and name.strip().lower() != term.strip().lower()
                     else term)
        if key is ProductKey.MODERATION:
            lines.append(f"Срок ограничения: {escape(term_text)}")
        elif key is ProductKey.TASK:
            term_line = _task_term_text(offer, task_plan, now=now)
            lines.append(f"Срок поручения: {escape(term_line)}")
            task_scale = _task_scale_text(offer, task_plan, now=now)
            if task_scale:
                lines.append(f"Объём: {escape(task_scale)}")
        elif key is ProductKey.AVATAR:
            lines.append(f"Срок аватара: {escape(term_text)}")
        elif key is ProductKey.PERSONALITY:
            lines.append(f"Срок личности: {escape(term_text)}")
        else:
            lines.append(f"Срок личности: {escape(term_text)}")
    amount = offer.price_xtr
    owner = owner_bypass(offer)
    price_display = offer_price_display(offer)
    price_error = bool(
        owner_price_error(offer)
        or ((not owner)
            and (price_display.public_price_xtr is None
                 or offer.price_state is not PriceState.CONFIGURED)))
    free = (not price_error) and (owner or amount is None or amount == 0)
    lines.append(
        f"Стоимость: {escape(display_price(offer) if not price_error else 'Недоступно')}")
    if price_error:
        lines += [
            "",
            "Цена настроена некорректно. Нужна настройка администратора.",
        ]
        allow_confirm = False
    elif key is ProductKey.PERSONALITY_VOTE:
        if free:
            lines += [
                "",
                "После подтверждения начнётся голосование. Решение — «За» "
                "больше «Против»; при равенстве или без голосов предложение "
                "отклоняется. Одного голоса «За» без «Против» достаточно.",
            ]
        else:
            lines += [
                "",
                "После оплаты начнётся голосование. Решение — «За» больше "
                "«Против»; при равенстве или без голосов предложение "
                "отклоняется. При отклонении — возврат.",
            ]
    elif key is ProductKey.PERSONALITY:
        lines += [
            "",
            ("После подтверждения личность изменится."
             if free else
             "После подтверждения личность изменится. Оплата звёздами "
             "Telegram."),
        ]
    elif key is ProductKey.MODERATION:
        if free:
            lines += [
                "",
                "Бесплатно. Решает голосование: если голосов за больше, чем "
                "против, действие выполнят.",
            ]
        else:
            lines += [
                "",
                "Решение принимается голосованием: если голосов за больше, "
                "чем против, действие выполнят; при отклонении — возврат "
                "оплаты.",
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
        indefinite = bool(isinstance(task_plan, Mapping)
                          and task_plan.get("indefinite"))
        lines += [
            "",
            ("Поручение запустится сразу после подтверждения и работает "
             "бессрочно — до твоей отмены или аварийной остановки."
             if indefinite else
             "Поручение запустится сразу после подтверждения и работает "
             "до указанного момента."),
        ]
        if task_scale:
            lines.append("Подтвердите запуск: оценка объёма выше относится "
                         "к этому плану.")
    elif free:
        lines += [
            "",
            "Остановить действие можно в «Мои активные услуги».",
        ]
    elif key is ProductKey.TASK:
        lines += [
            "",
            "Оплата звёздами Telegram. Если поручение выполнится не "
            "полностью, напишите /paysupport.",
        ]
    else:
        lines += [
            "",
            "Оплата звёздами Telegram.",
        ]

    conflict = getattr(offer, "conflict", None)
    if conflict is not None and conflict.state.value == "exclusive" \
            and conflict.biddable:
        lines += _conflict_lines(offer, viewer_user_id=viewer_user_id)

    confirm = confirm_cta_label(key, 0 if free else amount)
    shown_price = int(amount) if amount is not None else -1
    confirm_data = (f"{PANEL_CALLBACK_PREFIX}:c:{session.token}:"
                    f"{shown_price}:{confirmation_fingerprint(session, offer)}")
    if notice:
        lines += ["", f"❓ {escape(notice)}"]
    if key in (ProductKey.PERSONALITY, ProductKey.PERSONALITY_VOTE):
        back_rows = ((
            PanelButton("Изменить",
                        f"{PANEL_CALLBACK_PREFIX}:e:{session.token}"),
            PanelButton("Отмена",
                        f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),
        ),)
    else:
        back_rows = (
            (PanelButton("← Назад",
                         f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
             PanelButton("Изменить",
                         f"{PANEL_CALLBACK_PREFIX}:e:{session.token}")),
            (PanelButton("Отмена",
                         f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),),
        )
    if not allow_confirm:
        return PanelView("\n".join(lines), tuple(back_rows))
    rows = (
        (PanelButton(confirm, confirm_data),),
        *back_rows,
    )
    return PanelView("\n".join(lines), rows)


def clarification_view(session: PanelSession, offer: Offer | None,
                       question: str | None,
                       free: bool | None = None) -> PanelView:
    """Ask exactly the parameter the planner named, keeping the proposal.

    The same card shows the product, the user's own text, the real price/term
    when the catalog can evaluate it, and the model's question. It carries no
    confirm button: money is only committed after an answer recompiles.
    """
    prompt = (question or "").strip() or (
        "Уточни недостающую деталь поручения.")
    if free is None and offer is not None:
        free = is_free_offer(offer)
    media_answer = (session.product_key is ProductKey.TASK
                    and clarification_parameter(session) == "media")
    if media_answer:
        hint = "Пришли картинку или напиши, какое медиа нужно."
    else:
        hint = "Ответь обычным сообщением."
    error = session_task_plan_error(session) or {}
    parameter = clarification_parameter(session)
    task_options = [
        item for item in (error.get("options") or ())
        if isinstance(item, Mapping) and item.get("id")] \
        if parameter in ("addressee", "target", "event_author") else []
    task_rows: tuple[tuple[PanelButton, ...], ...] = ()
    if task_options:
        if parameter == "event_author":
            hint = "Выбери автора события из списка или напиши @username."
        else:
            hint = "Выбери из списка или напиши @username."
        rows: list[tuple[PanelButton, ...]] = []
        row: list[PanelButton] = []
        for item in task_options:
            row.append(PanelButton(
                str(item.get("label") or "Участник"),
                f"{PANEL_CALLBACK_PREFIX}:tst:{session.token}:"
                f"{str(item['id'])}"))
            if len(row) == 2:
                rows.append(tuple(row))
                row = []
        if row:
            rows.append(tuple(row))
        rows.append((
            PanelButton("← Назад",
                        f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
            PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),
        ))
        task_rows = tuple(rows)
    if offer is not None:
        view = preview_view(session, offer,
                            viewer_user_id=session.user_id,
                            notice=prompt, allow_confirm=False,
                            task_plan=session_task_plan(session))
        text = f"{view.text}\n\n{hint}"
        return PanelView(text, task_rows or view.rows)
    emoji, label, _, _ = PRODUCT_UI.get(session.product_key,
                                        ("🛒", "Товар", "", ""))
    heading = PRODUCT_HEADINGS.get(
        session.product_key, f"{emoji} <b>{escape(label)}</b>")
    excerpt = display_excerpt(session.description)
    lines = [heading]
    if excerpt:
        lines.append(f"{_content_label(session.product_key)}: {escape(excerpt)}")
    lines += [
        "",
        f"❓ {escape(prompt)}",
        "",
        f"{hint}",
    ]
    return PanelView("\n".join(lines), task_rows or ((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
        PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),
    ),))


def duration_choice_view(session: PanelSession,
                         offers: Sequence[Offer]) -> PanelView:
    """Единственный недостающий параметр — срок: тарифы из каталога.

    Используется, когда просьба пришла обычным сообщением и понятна, но срок
    не назван. Никакой цены/тарифа здесь не выдумывается: только реальные
    предложения каталога.
    """
    emoji, label, _, _ = PRODUCT_UI.get(session.product_key,
                                        ("🛒", "Товар", "", ""))
    heading = PRODUCT_HEADINGS.get(
        session.product_key, f"{emoji} <b>{escape(label)}</b>")
    usable = [offer for offer in offers
              if _tariff_selectable(session, offer)]
    if not usable:
        reasons = tuple(dict.fromkeys(
            reason for offer in offers for reason in offer.reasons))
        chosen = _priority_reason(reasons)
        reason_text = _reasons_text((chosen,)) if chosen else ""
        return unavailable_session_view(session, reason_text or None)
    lines = [heading, "", "Выбери срок:"]
    deadline_epoch = getattr(session, "tariff_deadline_epoch", None)
    if deadline_epoch:
        moment = datetime.fromtimestamp(int(deadline_epoch), tz=timezone.utc)
        formatted = _format_moment(moment, chat_id=session.chat_id)
        if formatted:
            lines.insert(2, f"Выбери тариф до {formatted}")
    excerpt = display_excerpt(session.description)
    if excerpt:
        lines.append("")
        lines.append(f"{_content_label(session.product_key)}: {escape(excerpt)}")
    elif session.product_key is ProductKey.AVATAR and session.image_file_id:
        lines += ["", "Изображение выбрано."]
    lines.append("")
    rows: list[tuple[PanelButton, ...]] = []
    row: list[PanelButton] = []
    for offer in usable:
        term = offer_term_label(offer)
        price = display_price(offer)
        tier = getattr(offer, "tier", None)
        tier_id = str(getattr(tier, "tier_id", "") or "")
        callback_data = (f"{PANEL_CALLBACK_PREFIX}:nd:{session.token}:"
                         f"{int(offer.duration_seconds or 0)}")
        # Always carry the stable id when known: repeated equal durations and
        # indefinite tariffs are otherwise indistinguishable by duration alone
        # and would resolve to the first offer. The parser accepts both the
        # legacy 4-part form and this id-bearing form.
        if tier_id:
            callback_data += f":{tier_id}"
        row.append(PanelButton(f"{term} — {price}", callback_data))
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


def tier_wait_view(session: PanelSession, offers: Sequence[Offer], *,
                   requested_seconds: int | None,
                   chosen_tier_id: str | None = None,
                   chosen_duration_seconds: int | None = None,
                   timeout_seconds: int = 30,
                   vote: bool = False) -> PanelView:
    """Explicit nearest-term warning with an editable waiting window.

    The user sees the requested term, the real nearest served term, its single
    real price, and every real alternate button.  Nothing is rounded silently
    and no technical/quorum/owner-privilege wording is shown here.
    """
    emoji, label, _, _ = PRODUCT_UI.get(session.product_key,
                                        ("🛒", "Товар", "", ""))
    usable = [
        offer for offer in offers
        if offer.can_purchase
        and not getattr(offer, "indefinite", False)
        and int(getattr(offer, "duration_seconds", 0) or 0) > 0
    ]
    chosen = None
    for offer in usable:
        tier = getattr(offer, "tier", None)
        tier_id = str(getattr(tier, "tier_id", "") or "")
        if chosen_tier_id and tier_id == str(chosen_tier_id):
            chosen = offer
            break
        if chosen is None and chosen_duration_seconds is not None \
                and int(offer.duration_seconds or 0) \
                == int(chosen_duration_seconds):
            chosen = offer
    if chosen is None and usable:
        chosen = min(usable, key=lambda item: (
            abs(int(item.duration_seconds or 0) - int(requested_seconds or 0)),
            int(item.duration_seconds or 0)))
    if chosen is None:
        return unavailable_session_view(
            session, "Тарифы сейчас недоступны. Попробуй позже.")
    chosen_tier = getattr(chosen, "tier", None)
    chosen_name = str(getattr(chosen_tier, "display_name", "") or "")
    chosen_term = offer_term_label(chosen)
    term_text = chosen_term
    if chosen_name and chosen_name.strip().lower() != chosen_term.lower():
        term_text = f"«{chosen_name}», {chosen_term}"
    wait_text = max(1, int(timeout_seconds))
    heading = PRODUCT_HEADINGS.get(
        session.product_key, f"{emoji} <b>{escape(label)}</b>")
    lines = [
        heading,
        "",
        f"Тарифа на {duration_label(requested_seconds)} нет.",
        (f"Выбери подходящий срок. Если не выберешь за {wait_text} секунд, "
         f"продолжу с ближайшим тарифом — {term_text}."),
        f"Стоимость: {display_price(chosen)}",
    ]
    if vote:
        if int(chosen.price_xtr or 0) <= 0 or owner_bypass(chosen):
            lines.append("Если не выбрать другой срок, голосование начнётся "
                         "автоматически.")
        else:
            lines.append("Оплата произойдёт только после твоего подтверждения.")
    rows: list[tuple[PanelButton, ...]] = []
    row: list[PanelButton] = []
    for offer in usable:
        tier = getattr(offer, "tier", None)
        tier_id = str(getattr(tier, "tier_id", "") or "")
        callback_data = (f"{PANEL_CALLBACK_PREFIX}:tw:{session.token}:"
                         f"{int(offer.duration_seconds or 0)}")
        if tier_id:
            callback_data += f":{tier_id}"
        prefix = "✓ " if offer is chosen else ""
        row.append(PanelButton(
            f"{prefix}{offer_term_label(offer)} — {display_price(offer)}",
            callback_data))
        if len(row) == 2:
            rows.append(tuple(row))
            row = []
    if row:
        rows.append(tuple(row))
    rows.append((
        PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),
    ))
    return PanelView("\n".join(lines), tuple(rows))


def preview_free_state(preview) -> tuple[bool, int | None]:
    """Whether a preview is a free vote, and its actual price.

    A missing/unknown price is never coerced to 0 = free.  ``owner_privilege``
    is an explicit server authorization; otherwise a numeric price must be
    present and <= 0.  A server ``free=false`` is never overridden.
    """
    preview = preview if isinstance(preview, Mapping) else {}
    raw = preview.get("price_xtr")
    price = None
    if raw is not None and not isinstance(raw, bool):
        try:
            price = int(raw)
        except (TypeError, ValueError):
            price = None
    owner_free = bool(preview.get("owner_privilege"))
    if preview.get("free") is False:
        return False, price
    return bool(owner_free or (price is not None and price <= 0)), price


def tier_wait_displayed_terms_match(wait, preview) -> bool:
    """True only when the fresh preview is the warning the user actually saw.

    The timeout continuation may auto-start a FREE vote only for unchanged,
    displayed terms (owner 2026-12-08).  The warning records its displayed
    material basis; a fresh preview is compared against it before its
    fingerprint is used.  A paid warning that became free, a changed
    tariff/term/target/action, a changed authorization/free basis (for
    example public 0 vs admin bypass at the same amount), a missing/unknown
    price, or a legacy warning without recorded provenance requires a new
    explicit confirmation.
    """
    if not isinstance(wait, Mapping) or wait.get("warned") is not True:
        return False
    if wait.get("free") is not True:
        return False
    # Provenance must be present and typed; a missing field is not "false".
    required = ("owner_free", "authorization", "free_reason")
    if any(key not in wait for key in required):
        return False
    shown_owner = wait.get("owner_free")
    shown_auth = wait.get("authorization")
    if not isinstance(shown_owner, bool):
        return False
    if not isinstance(shown_auth, (list, tuple)):
        return False
    if not isinstance(wait.get("free_reason"), str):
        return False
    shown_price = wait.get("price_xtr")
    owner_free = shown_owner
    if shown_price is None:
        if not owner_free:
            return False
    else:
        if isinstance(shown_price, bool):
            return False
        try:
            shown_price = int(shown_price)
        except (TypeError, ValueError):
            return False
    fresh = preview if isinstance(preview, Mapping) else {}
    fresh_free, fresh_price = preview_free_state(fresh)
    if not fresh_free:
        return False
    if bool(fresh.get("owner_privilege")) != shown_owner:
        return False
    fresh_auth = fresh.get("authorization")
    if not isinstance(fresh_auth, (list, tuple)):
        return False
    if [str(item) for item in shown_auth] != [str(item) for item in fresh_auth]:
        return False
    if str(wait.get("free_reason") or "") != str(
            fresh.get("free_reason") or ""):
        return False
    if shown_price is not None:
        if fresh_price is None or int(fresh_price) != int(shown_price):
            return False
    if str(wait.get("chosen_tier_id") or "") != str(
            fresh.get("tier_id") or ""):
        return False
    try:
        shown_duration = int(wait.get("chosen_duration_seconds") or 0)
        fresh_duration = int(fresh.get("duration_seconds") or 0)
    except (TypeError, ValueError):
        return False
    if shown_duration <= 0 or fresh_duration != shown_duration:
        return False
    intent = fresh.get("intent")
    intent = intent if isinstance(intent, Mapping) else {}
    shown_action = str(wait.get("capability") or "")
    fresh_action = str(intent.get("capability") or "")
    if not shown_action or not fresh_action or shown_action != fresh_action:
        return False
    shown_target = wait.get("target_user_id")
    fresh_target = intent.get("target_user_id")
    if (shown_target is None) != (fresh_target is None):
        return False
    if shown_target is not None:
        try:
            if int(shown_target) != int(fresh_target):
                return False
        except (TypeError, ValueError):
            return False
    return True


async def tier_wait_is_free_vote(outcome) -> bool:
    free, _price = preview_free_state(
        getattr(outcome, "preview", None) or {})
    return free


def _option_price_label(item: Mapping) -> str:
    price = str(item.get("price_text") or "").strip()
    if item.get("privilege_label") or "для вас бесплатно" in price.lower():
        return "Бесплатно"
    if price:
        return price
    payable = item.get("payable_price_xtr")
    if payable is not None:
        try:
            value = int(payable)
        except (TypeError, ValueError):
            value = None
        if value is not None:
            return "Бесплатно" if value == 0 else f"{value} ★"
    return "Недоступно"


def preview_conditions(preview) -> tuple[bool, bool, int | None]:
    """Server conditions as (known, free, payable price).

    Missing, non-numeric, negative or contradictory price facts are unknown:
    the product cannot be presented as free or payable until recalculated.
    """
    data = preview if isinstance(preview, Mapping) else {}
    raw = data.get("price_xtr")
    price = None
    if raw is not None and not isinstance(raw, bool):
        try:
            price = int(raw)
        except (TypeError, ValueError):
            price = None
    declared_free = data.get("free")
    if declared_free is True:
        return True, True, price
    if price is None or price < 0:
        return False, False, None
    if declared_free is False:
        # paid fact with zero/non-positive price is contradictory
        if price <= 0:
            return False, False, None
        return True, False, price
    return True, price <= 0, price


def intake_view(session: PanelSession, outcome: IntakeOutcome) -> PanelView:
    """Отрисовать ответ общего semantic intake без второго парсера."""
    text = (outcome.text or outcome.question or "Опиши действие чуть иначе.")
    # Canonical star glyph is U+2605; legacy/stored U+2B50 variants are
    # normalized only at the rendering boundary.
    text = text.replace("\u2b50\ufe0f", "★").replace("\u2b50", "★")
    status = outcome.status
    if status == INTAKE_PREVIEW:
        preview = outcome.preview or {}
        known, free, price = preview_conditions(preview)
        if not known:
            # No reliable server price yet: never offer a free start or a
            # payment button; ask the server to recalculate the same draft.
            text += "\n\nПроверяю условия. Обнови предложение."
            return PanelView(text, (
                (PanelButton("Обновить",
                             f"{PANEL_CALLBACK_PREFIX}:rf:{session.token}"),),
                (PanelButton("Отмена",
                             f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),),
            ))
        # The next real action of a free proposal is starting the vote, not
        # "receiving" a product; the paid label states the exact charge.
        confirm = ("Начать голосование" if free
                   else f"Оплатить {int(price)} ★")
        fingerprint = str(preview.get("fingerprint") or "")
        confirm_data = f"{PANEL_CALLBACK_PREFIX}:ic:{session.token}"
        if fingerprint:
            confirm_data = f"{confirm_data}:{fingerprint}"
        # Owner §5: target, action and term are edited through the one
        # "Изменить" chooser, not three duplicate buttons on the card.
        rows: list[tuple[PanelButton, ...]] = [
            (PanelButton(confirm, confirm_data),),
            (PanelButton("Изменить",
                         f"{PANEL_CALLBACK_PREFIX}:ie:{session.token}"),),
            (PanelButton("Отмена",
                         f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),),
        ]
        deadline_epoch = getattr(session, "tariff_deadline_epoch", None)
        if deadline_epoch:
            formatted = _format_moment(datetime.fromtimestamp(
                int(deadline_epoch), tz=timezone.utc),
                chat_id=session.chat_id)
            if formatted:
                text += f"\n\nВыбери тариф до {formatted}"
        return PanelView(text, tuple(rows))
    if status == INTAKE_CLARIFICATION:
        preview = outcome.preview or {}
        target_options = [item for item in (preview.get("target_options") or ())
                          if isinstance(item, Mapping) and item.get("id")]
        if target_options:
            rows: list[tuple[PanelButton, ...]] = []
            row: list[PanelButton] = []
            rev = int(getattr(outcome, "revision", 0)
                      or getattr(session, "revision", 0) or 1)
            for item in target_options:
                row.append(PanelButton(
                    str(item.get("label") or "Участник"),
                    f"{PANEL_CALLBACK_PREFIX}:ift:{session.token}:"
                    f"{item['id']}:{rev}"))
                if len(row) == 2:
                    rows.append(tuple(row))
                    row = []
            if row:
                rows.append(tuple(row))
            rows.append((
                PanelButton("← Назад",
                            f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
                PanelButton("Отмена",
                            f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),
            ))
            return PanelView(text, tuple(rows))
        mode_options = [item for item in
                        (preview.get("duration_mode_options") or ())
                        if isinstance(item, Mapping) and item.get("id")]
        if mode_options:
            rows = []
            row = []
            rev = int(getattr(outcome, "revision", 0)
                      or getattr(session, "revision", 0) or 1)
            for item in mode_options:
                mode_id = str(item.get("id") or "")
                if mode_id == "cancel":
                    data = f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"
                else:
                    data = (f"{PANEL_CALLBACK_PREFIX}:itm:{session.token}:"
                            f"{mode_id}:{rev}")
                row.append(PanelButton(
                    str(item.get("label") or mode_id), data))
                if len(row) == 2:
                    rows.append(tuple(row))
                    row = []
            if row:
                rows.append(tuple(row))
            return PanelView(text, tuple(rows))
        action_options = [item for item in (preview.get("action_options") or ())
                          if isinstance(item, Mapping) and item.get("id")]
        if action_options:
            rows: list[tuple[PanelButton, ...]] = []
            row: list[PanelButton] = []
            rev = int(getattr(outcome, "revision", 0)
                      or getattr(session, "revision", 0) or 1)
            for item in action_options:
                row.append(PanelButton(
                    str(item.get("label") or item["id"]),
                    f"{PANEL_CALLBACK_PREFIX}:ifa:{session.token}:{item['id']}:{rev}"))
                if len(row) == 2:
                    rows.append(tuple(row))
                    row = []
            if row:
                rows.append(tuple(row))
            rows.append((
                PanelButton("← Назад",
                            f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
                PanelButton("Отмена",
                            f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),
            ))
            return PanelView(text, tuple(rows))
        options = [item for item in (preview.get("duration_options") or ())
                   if isinstance(item, Mapping)
                   and (item.get("seconds") or item.get("indefinite"))]
        if options:
            # A "no exact tariff" question must offer the same real, server
            # priced terms as the editable preview, not text-only alternatives.
            # The callback is the existing `intake_edit_duration` path, so a
            # chosen term is re-priced on the server and keeps the action,
            # target and goal of the open order.
            lines = [text, "", "Выбери срок кнопкой." ]
            rows: list[tuple[PanelButton, ...]] = []
            row: list[PanelButton] = []
            rev = int(getattr(outcome, "revision", 0)
                      or getattr(session, "revision", 0) or 1)
            for item in options:
                seconds = int(item.get("seconds") or 0)
                is_indefinite = bool(item.get("indefinite"))
                if seconds <= 0 and not is_indefinite:
                    continue
                price = _option_price_label(item)
                tier_id = str(item.get("tier_id") or "")
                data = (f"{PANEL_CALLBACK_PREFIX}:ifd:{session.token}:{seconds}:"
                        f"{tier_id}:{rev}")
                label = ("бессрочно" if is_indefinite
                         else duration_label(seconds))
                row.append(PanelButton(f"{label} — {price}", data))
                if len(row) == 2:
                    rows.append(tuple(row))
                    row = []
            if row:
                rows.append(tuple(row))
            rows.append((
                PanelButton("← Назад",
                            f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
                PanelButton("Отмена",
                            f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),
            ))
            return PanelView("\n".join(lines), tuple(rows))
        text += "\n\nОтветь обычным сообщением."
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
    if status == INTAKE_NO_ACTION:
        return PanelView(text, ((
            PanelButton("Закрыть",
                        f"{PANEL_CALLBACK_PREFIX}:close"),
        ),))
    if status == INTAKE_CANCELLED:
        # Same rule as cancelled_session_view: no leftover keyboard.
        return PanelView(text)
    return PanelView(text, ((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:bk:{session.token}"),
        PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),
    ),))


def intake_fields_view(session: PanelSession,
                       outcome: IntakeOutcome) -> PanelView:
    """Choose which field of the shown proposal to edit.

    The card is the same personal checkout message, edited in place: no second
    preview, no second order draft.
    """
    preview = outcome.preview or {}
    fields = [item for item in (preview.get("fields") or ())
              if isinstance(item, Mapping) and item.get("id")]
    text = (outcome.text or "Проверь предложение.")
    if fields:
        text += "\n\nЧто изменить?"
    rows: list[tuple[PanelButton, ...]] = []
    row: list[PanelButton] = []
    for item in fields:
        row.append(PanelButton(
            str(item.get("label") or "Изменить"),
            f"{PANEL_CALLBACK_PREFIX}:if:{session.token}:{item['id']}"))
        if len(row) == 2:
            rows.append(tuple(row))
            row = []
    if row:
        rows.append(tuple(row))
    rows.append((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:r:{session.token}"),
        PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),
    ))
    return PanelView(text, tuple(rows))


def intake_duration_view(session: PanelSession,
                         outcome: IntakeOutcome) -> PanelView:
    """Real catalog terms only; each button re-prices on the server."""
    preview = outcome.preview or {}
    options = [item for item in (preview.get("duration_options") or ())
               if isinstance(item, Mapping)
               and (item.get("seconds") or item.get("indefinite"))]
    text = (outcome.text or "Выбери срок.")
    if options:
        text += "\n\nВыбери новый срок:"
    rows: list[tuple[PanelButton, ...]] = []
    row: list[PanelButton] = []
    rev = int(getattr(outcome, "revision", 0)
              or getattr(session, "revision", 0) or 1)
    for item in options:
        seconds = int(item.get("seconds") or 0)
        is_indefinite = bool(item.get("indefinite"))
        if seconds <= 0 and not is_indefinite:
            continue
        price = _option_price_label(item)
        tier_id = str(item.get("tier_id") or "")
        data = (f"{PANEL_CALLBACK_PREFIX}:ifd:{session.token}:{seconds}:"
                f"{tier_id}:{rev}")
        label = "бессрочно" if is_indefinite else duration_label(seconds)
        row.append(PanelButton(f"{label} — {price}", data))
        if len(row) == 2:
            rows.append(tuple(row))
            row = []
    if row:
        rows.append(tuple(row))
    rows.append((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:ie:{session.token}"),
        PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),
    ))
    return PanelView(text, tuple(rows))


#: Why the opposite direction cannot be chosen as a value of the open order's
#: action field.  A separate order is the only truthful next step, and the
#: user knows the open checkout did not change.  One formal source: the
#: durable intake refuses the same capability with this exact text.
REVERSE_EDIT_ACTION_TEXT = moderation_intent.REVERSE_ACTION_TEXT


def intake_action_view(session: PanelSession,
                       outcome: IntakeOutcome,
                       *, excluded_actions: Iterable[str] = ()) -> PanelView:
    """Formal moderation capability ids from the existing registry.

    ``excluded_actions`` removes the opposite direction of the open checkout:
    that direction is a separate order, not another value of this order's
    action field.
    """
    preview = outcome.preview or {}
    excluded = {str(item) for item in excluded_actions}
    options = [item for item in (preview.get("action_options") or ())
               if isinstance(item, Mapping) and item.get("id")
               and str(item["id"]) not in excluded]
    text = (outcome.text or "Выбери действие.")
    if options:
        text += "\n\nВыбери новое действие:"
    rows: list[tuple[PanelButton, ...]] = []
    row: list[PanelButton] = []
    rev = int(getattr(outcome, "revision", 0)
              or getattr(session, "revision", 0) or 1)
    for item in options:
        row.append(PanelButton(
            str(item.get("label") or item["id"]),
            f"{PANEL_CALLBACK_PREFIX}:ifa:{session.token}:{item['id']}:{rev}"))
        if len(row) == 2:
            rows.append(tuple(row))
            row = []
    if row:
        rows.append(tuple(row))
    rows.append((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:ie:{session.token}"),
        PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),
    ))
    return PanelView(text, tuple(rows))


def intake_edit_prompt_view(session: PanelSession, field: str) -> PanelView:
    prompts = {
        "target": ("Напиши, к кому теперь относится действие: @username, "
                   "имя или ID участника — или ответь на его сообщение."),
        "duration": "На какой новый срок? Напиши обычными словами.",
        "action": ("Опиши новое действие обычными словами — я проверю "
                   "остальные параметры."),
        "proposal": "Опиши новое предложение одним сообщением.",
    }
    text = prompts.get(str(field), "Опиши изменение одним сообщением.")
    return PanelView(text, ((
        PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:ie:{session.token}"),
        PanelButton("Отмена", f"{PANEL_CALLBACK_PREFIX}:ix:{session.token}"),
    ),))


def unavailable_session_view(session: PanelSession,
                             reason: str | None = None) -> PanelView:
    emoji, label, _, _ = PRODUCT_UI.get(session.product_key,
                                        ("🛒", "Товар", "", ""))
    heading = PRODUCT_HEADINGS.get(
        session.product_key, f"{emoji} <b>{escape(label)}</b>")
    message = _sentence(reason) if reason else "Услуга временно недоступна."
    text = f"{heading}\n\n{escape(message)}"
    return PanelView(text, (
        (PanelButton("← Назад", f"{PANEL_CALLBACK_PREFIX}:home"),
         PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close")),
    ))


def with_notice(view: PanelView, notice: str) -> PanelView:
    return PanelView(f"{view.text}\n\n⚠️ {escape(notice)}", view.rows)


async def preview_for_session(
        service: ShopPaymentService, session: PanelSession, *,
        task_plan: Mapping | None = None,
) -> tuple[PanelView | None, Offer | None, str | None]:
    """Пересчитать карточку по актуальному каталогу и typed target сессии."""
    provider = getattr(service, "context_provider", None)
    builder = getattr(provider, "context_for_offer", None)
    if builder is None:
        return None, None, "Не удалось проверить условия. Попробуй позже."
    target = session_target(session)
    plan = task_plan if isinstance(task_plan, Mapping) \
        else session_task_plan(session)
    indefinite = bool(isinstance(plan, Mapping) and plan.get("indefinite"))
    try:
        context = builder(
            session.product_key, user_id=session.user_id,
            chat_id=session.chat_id,
            duration_seconds=session.duration_seconds,
            target=target)
        if hasattr(context, "__await__"):
            context = await context
        if context is None:
            return None, None, "Не удалось проверить условия. Попробуй позже."
        getter = getattr(service, "catalog_for", None)
        catalog = (await getter(session.chat_id)
                   if callable(getter) else service.catalog)
        adjust = getattr(service, "reverse_adjusted_context", None)
        if callable(adjust):
            context = adjust(
                context, product_key=session.product_key,
                user_id=session.user_id, target=target, catalog=catalog)
        offer = catalog.evaluate(
            session.product_key, context,
            duration_seconds=session.duration_seconds,
            tier_id=session.tier_id,
            indefinite=indefinite)
    except Exception:      # noqa: BLE001 — честный отказ без stack trace
        logger.warning("[shop-panel] preview context failed", exc_info=True)
        return None, None, "Не удалось проверить условия. Попробуй позже."
    if not offer.can_purchase:
        reason = _reasons_text(offer.reasons)
        return unavailable_session_view(session, reason or None), None, None
    # Synchronize the draft with the resolved offer *before* rendering, so the
    # card's confirm callback, the saved draft and the later confirm all use
    # the exact same tier/term.
    apply_offer_selection(session, offer)
    clock = None
    reader = getattr(service, "now", None)
    if callable(reader):
        try:
            clock = reader()
        except Exception:      # noqa: BLE001 — presentation falls back
            logger.info("[shop-panel] checkout clock unavailable", exc_info=True)
    return preview_view(session, offer,
                        viewer_user_id=session.user_id,
                        task_plan=task_plan, now=clock), offer, None


# ---------------------------------------------------------------------------
# status / personal lists
# ---------------------------------------------------------------------------
def _order_indefinite(order: Order) -> bool:
    quote = order.quote
    terms = quote.terms if quote is not None else None
    return bool(isinstance(terms, Mapping) and terms.get("indefinite"))


#: Public canonical end-time helper shared with Web/Mini App and history.
def order_active_until(order: Order,
                       now: datetime | None = None) -> datetime | None:
    return _active_until(order, now=now)


def order_indefinite(order: Order) -> bool:
    return _order_indefinite(order)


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


def _format_moment(value: datetime | None, *,
                   chat_id: int | None = None) -> str:
    """Absolute moment in the canonical chat timezone (never guessed UTC).

    The timezone comes from the existing ``chat_clock`` chain (chat setting,
    then global, then factory); a genuine UTC fallback is explicitly labelled
    so the user can tell it is not an inferred local timezone.
    """
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    zone_name = "UTC"
    source = "utc_fallback"
    if chat_id is not None:
        try:
            from services import chat_clock
            zone_name, source, _cv = chat_clock.resolve_chat_timezone_sync(
                int(chat_id))
        except Exception:      # noqa: BLE001 — honest UTC fallback
            zone_name, source = "UTC", "utc_fallback"
    try:
        import zoneinfo
        zone = zoneinfo.ZoneInfo(str(zone_name))
        local = value.astimezone(zone)
        rendered = local.strftime("%d.%m %H:%M")
        return rendered if source != "utc_fallback" else f"{rendered} UTC"
    except Exception:      # noqa: BLE001
        rendered = value.astimezone(timezone.utc).strftime("%d.%m %H:%M")
        return f"{rendered} UTC"


def _format_day(value: datetime | None, *,
                chat_id: int | None = None) -> str:
    """Calendar day in the same canonical chat timezone as ``_format_moment``."""
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    zone_name = "UTC"
    if chat_id is not None:
        try:
            from services import chat_clock
            zone_name, _source, _cv = chat_clock.resolve_chat_timezone_sync(
                int(chat_id))
        except Exception:      # noqa: BLE001 — honest UTC fallback
            zone_name = "UTC"
    try:
        import zoneinfo
        return value.astimezone(zoneinfo.ZoneInfo(str(zone_name))).strftime(
            "%d.%m")
    except Exception:      # noqa: BLE001
        return value.astimezone(timezone.utc).strftime("%d.%m")


def _task_scheduled(order: Order) -> bool:
    """A task order whose plan exists but whose first execution is ahead."""
    if order.product_key is not ProductKey.TASK:
        return False
    ref = str(order.execution_ref or "")
    return ref.startswith("directive:") or ref.startswith("pending:directive:")


def _outbid_refund_state(store: object, order: Order) -> str | None:
    """Resolve only the original charge. Attention audits survive success."""
    rows = [row for row in store.entries_for_order(order.order_id)
            if row.charge_id == order.payment.charge_id
            and row.amount_xtr == order.payment.amount_xtr]
    if any(row.kind is LedgerKind.REFUND_CONFIRMED for row in rows):
        return "outbid_confirmed"
    outbox = {row.refund_state for row in rows if row.requires_refund}
    if outbox == {"pending"}:
        return None  # the order already represents the queued refund
    return "outbid_attention"


def late_refund_states_for(store: object,
                           orders: Sequence[Order]) -> dict[str, str]:
    """Ledger overrides for uncredited payments and pending outbid refunds.

    Paid orders never use a late charge. An outbid refund can remain pending
    on the order after a provider timeout, so consult its own charge instead.
    """
    reader = getattr(store, "late_payment_refund_state", None)
    states: dict[str, str] = {}
    for order in orders:
        if getattr(order, "payment", None) is not None:
            if (order.financial_state is FinancialState.REFUND_PENDING
                    and order.refund and order.refund.reason_code == "superseded_by_bid"):
                try:
                    state = _outbid_refund_state(store, order)
                except Exception:  # unreadable ledger cannot prove active processing
                    state = "outbid_attention"
                if state:
                    states[str(order.order_id)] = state
            continue
        if not callable(reader):
            continue
        try:
            state = reader(order.order_id)
        except Exception:      # noqa: BLE001 — presentation must not crash
            states[str(order.order_id)] = "unknown"
            continue
        if state in ("pending", "attention", "confirmed"):
            states[str(order.order_id)] = str(state)
    return states


#: Replacement states that prove the old service was really displaced.
REPLACED_STATES = frozenset({"swapped", "applied"})


def replacement_moments_for(store: object,
                            orders: Sequence[Order]) -> dict[str, datetime]:
    """Old order id → confirmed displacement moment (durable rows).

    The owning reader is the single source for both Telegram and Web; a
    missing/failed store read keeps history readable without inventing a
    replacement.
    """
    reader = getattr(store, "replacements_for_replaced", None)
    if not callable(reader):
        return {}
    replaced: dict[str, datetime] = {}
    for order in orders:
        order_id = str(getattr(order, "order_id", "") or "")
        if not order_id:
            continue
        try:
            records = tuple(reader(order_id))
        except Exception:      # noqa: BLE001 — history stays readable
            logger.info("[shop-panel] replacement read failed", exc_info=True)
            continue
        moments: list[datetime] = []
        for record in records:
            if str(getattr(record, "state", "")) not in REPLACED_STATES:
                continue
            raw = getattr(record, "created_at", None)
            try:
                seconds = int(raw)
            except (TypeError, ValueError):
                seconds = 0
            moment = (datetime.fromtimestamp(seconds, tz=timezone.utc)
                      if seconds > 0 else None)
            if moment is None:
                moment = getattr(order, "updated_at", None)
            if moment is None:
                continue
            moment = _as_utc(moment)
            if moment is not None:
                moments.append(moment)
        if moments:
            replaced[order_id] = min(moments)
    return replaced


def _order_requires_vote(order: Order) -> bool:
    spec = shop_catalog.PRODUCT_SPECS.get(order.product_key)
    return bool(spec and spec.requires_vote)


def status_text(order: Order, *, now: datetime | None = None,
                late_refund_state: str | None = None,
                chat_id: int | None = None) -> str:
    """Понятный пользовательский статус из контракта §11.

    ``late_refund_state`` carries separate ledger projections for uncredited
    late charges and the original paid charge of a displaced order.
    """
    if (late_refund_state in ("pending", "attention", "confirmed")
            and order.payment is None):
        # The ledger/outbox is the canonical money fact. It stays visible
        # after a real expiry/cancel; a valid paid order is excluded by the
        # payment fact above and keeps its ordinary precedence.
        if late_refund_state == "confirmed":
            return "Звёзды возвращены"
        if late_refund_state == "attention":
            return "Проверяю состояние платежа"
        return "Возвращаю звёзды"
    moment = now or datetime.now(timezone.utc)
    quote = order.quote
    requires_vote = _order_requires_vote(order)
    if order.financial_state is FinancialState.REFUND_ATTENTION:
        return "Проверяю состояние платежа"
    if order.financial_state is FinancialState.REFUND_PENDING:
        if late_refund_state == "outbid_attention":
            return _REFUND_CHECK
        if late_refund_state == "outbid_confirmed":
            return "Звёзды возвращены"
        return "Возвращаю звёзды"
    if order.status is OrderStatus.REFUNDED:
        return "Звёзды возвращены"
    if late_refund_state == "unknown" and order.payment is None:
        # The ledger read failed: never present this as "unpaid, pay again"
        # and never coerce it to a confirmed refund. The real money state is
        # unknown until the canonical store answers.
        return "Проверяю состояние платежа"
    if order.status is OrderStatus.CANCELLED:
        return "Отменено"
    if order.status is OrderStatus.FAILED:
        if order.has_payment_fact:
            return "Проверяю состояние платежа"
        return "Не получилось."
    if order.status is OrderStatus.DELIVERED:
        if active_session_cancelled(order):
            return "Отменено"
        if _order_indefinite(order):
            return "Действует бессрочно"
        active = _active_until(order, moment)
        if active is not None:
            moment_chat = (chat_id if chat_id is not None
                           else _order_time_chat_id(order))
            return f"Действует до {_format_moment(active, chat_id=moment_chat)}"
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
        # A free/admin authorization is a lifecycle state, not a price and not
        # a role label: real queued/executing/completed stages stay visible
        # and the actual price is rendered separately by order_price_text.
        return "Запущено"
    if order.status in (OrderStatus.DRAFT, OrderStatus.QUOTED):
        return "Ожидаю подтверждение"
    return "Проверяю состояние заказа"


def replacement_aware_status(order: Order, *,
                             replaced_at: datetime | None = None,
                             late_refund_state: str | None = None,
                             now: datetime | None = None,
                             chat_id: int | None = None) -> str:
    """Personal read status: a proven formal replacement never hides money.

    ``replaced_at`` is the exact displacement moment of the durable
    ``shop_replacements`` row supplied by the owning reader (never inferred
    from the current slot holder, the payment or the refund alone).  When it
    is present the service is shown as ended by the replacement together with
    the canonical financial truth; otherwise this is exactly ``status_text``,
    the single order/payment/refund precedence rule.
    """
    if replaced_at is not None:
        return _replacement_status(
            order, late_refund_state=late_refund_state, now=now,
            chat_id=chat_id)
    return status_text(order, now=now, late_refund_state=late_refund_state,
                       chat_id=chat_id)


def financial_status(order: Order, *, late_refund_state: str | None = None,
                     now: datetime | None = None,
                     replaced_at: datetime | None = None,
                     chat_id: int | None = None) -> str:
    """Canonical presentation renderer: order status + ledger refund truth."""
    return replacement_aware_status(
        order, replaced_at=replaced_at,
        late_refund_state=late_refund_state, now=now, chat_id=chat_id)


def presentation_status(order: Order, *, live: bool | None = None,
                        replaced_at: datetime | None = None,
                        late_refund_state: str | None = None,
                        now: datetime | None = None,
                        chat_id: int | None = None) -> str:
    """Canonical user-facing lifecycle label shared by Web and Telegram.

    ``live`` carries the confirmed effect state for delivered effect sessions
    (personality/task/moderation) so an actually live service is never shown
    as «Выполнено» and a stopped one is never shown as active. Other products
    keep the order/quote term rule from ``status_text``.
    """
    moment = now or datetime.now(timezone.utc)
    moment_chat = chat_id if chat_id is not None else _order_time_chat_id(order)
    if replaced_at is not None:
        return _replacement_status(
            order, late_refund_state=late_refund_state, now=moment,
            chat_id=moment_chat)
    if order.status is OrderStatus.DELIVERED:
        if active_session_cancelled(order):
            return "Отменено"
        if (live is not None
                and order.product_key in EFFECT_SESSION_PRODUCTS):
            if live:
                if _order_indefinite(order):
                    return "Действует бессрочно"
                until = _active_until(order, moment)
                if until is not None:
                    return (f"Действует до "
                            f"{_format_moment(until, chat_id=moment_chat)}")
                return "Действует"
            return _completion_status(
                order, is_live=False, now=moment,
                late_refund_state=late_refund_state, chat_id=moment_chat)
    return status_text(order, now=moment,
                       late_refund_state=late_refund_state,
                       chat_id=moment_chat)


def order_price_text(order: Order) -> str:
    display = order_price_display(order)
    if display.state == "privilege_free":
        return "Бесплатно"
    return display.display_label


def is_active(order: Order, *, now: datetime | None = None) -> bool:
    if order.status in (OrderStatus.PAID, OrderStatus.AUTHORIZED_UNPAID,
                        OrderStatus.EXECUTING):
        return True
    if order.status is OrderStatus.DELIVERED:
        if active_session_cancelled(order):
            return False
        if _order_indefinite(order):
            return True
        return _active_until(order, now) is not None
    return False


def is_cancelled_session(order: Order) -> bool:
    """Заказ доставлен, но его активная сессия остановлена покупателем."""
    return active_session_cancelled(order)


async def order_effect(order: Order):
    """Resolve the owning live-effect seam for one order (shared by surfaces)."""
    module = None
    if order.product_key is ProductKey.PERSONALITY:
        from services import shop_personality_effect as module
    elif order.product_key is ProductKey.TASK:
        from services import shop_task_effect as module
    elif order.product_key is ProductKey.MODERATION:
        from services import shop_moderation_effect as module
    if module is None:
        return None
    try:
        return module.default_effect()
    except Exception:      # noqa: BLE001 — effect not wired
        logger.info("[shop-panel] effect lookup failed")
        return None


async def order_effect_live(order: Order) -> bool:
    """Confirmed live directive/overlay, not a guess from the quote term."""
    effect = await order_effect(order)
    checker = getattr(effect, "session_live", None)
    if not callable(checker):
        return False
    try:
        return bool(await checker(order))
    except Exception:      # noqa: BLE001 — unknown is not live
        logger.info("[shop-panel] effect live check failed", exc_info=True)
        return False


async def cancel_effect_for_order(order: Order, *, user_id: int,
                                  actor_source: str = "shop_web") -> bool:
    """Stop the owning live effect via the same seam used by the panel."""
    effect = await order_effect(order)
    if effect is None:
        return False
    try:
        return bool(await effect.cancel(
            order, actor_user_id=int(user_id),
            actor_source=str(actor_source),
            reason=ACTIVE_SESSION_CANCELLED_REASON))
    except Exception:      # noqa: BLE001 — no stack trace to chat
        logger.warning("[shop-panel] effect cancel failed | order=%s | "
                       "product=%s", getattr(order, "order_id", "?"),
                       getattr(getattr(order, "product_key", None),
                               "value", "?"), exc_info=True)
        return False


@dataclass(frozen=True)
class BuyerOrderActionOutcome:
    ok: bool
    action: str
    message: str
    alert: bool = False


async def buyer_cancel_or_stop(service, order: Order, *, user_id: int,
                               actor_source: str = "shop_web",
                               chat_id: int | None = None
                               ) -> BuyerOrderActionOutcome:
    """Canonical buyer stop/cancel operation shared by Telegram and Web.

    Ownership must be checked by the caller. A delivered live personality/
    task/moderation session is stopped through the effect seam and recorded
    with ``cancel_active_session``; other unpaid/unstarted orders use the
    ordinary order cancel with the same state/refund guards as the panel.
    """
    if (order.product_key in EFFECT_SESSION_PRODUCTS
            and order.status is OrderStatus.DELIVERED):
        if is_cancelled_session(order):
            return BuyerOrderActionOutcome(
                True, "already_stopped", "Действие уже остановлено.")
        was_live = await order_effect_live(order)
        if not was_live:
            if not await cancel_effect_for_order(
                    order, user_id=user_id, actor_source=actor_source):
                return BuyerOrderActionOutcome(
                    False, "effect_failed",
                    "Не удалось подтвердить завершение действия. "
                    "Попробуй позже.", alert=True)
            return BuyerOrderActionOutcome(
                True, "already_completed", "Действие уже завершено.")
        if not await cancel_effect_for_order(
                order, user_id=user_id, actor_source=actor_source):
            return BuyerOrderActionOutcome(
                False, "effect_failed",
                "Не удалось остановить действие. Попробуй позже.",
                alert=True)
        current = order
        try:
            latest = await asyncio.to_thread(
                service.orders.store.get, order.order_id)
            if latest is not None:
                current = latest
            if not is_cancelled_session(current):
                await asyncio.to_thread(
                    service.orders.cancel_active_session,
                    current.order_id, expected_version=current.version,
                    idempotency_key=(
                        f"panel-stop:{current.order_id}:{current.version}"),
                    reason=ACTIVE_SESSION_CANCELLED_REASON)
        except (IllegalTransition, OrderVersionConflict):
            return BuyerOrderActionOutcome(
                False, "conflict",
                "Действие остановлено, состояние заказа уже изменилось. "
                "Открой «Мои активные услуги» заново.", alert=True)
        except Exception:      # noqa: BLE001
            logger.warning("[shop-panel] active session record failed | "
                           "order=%s", getattr(order, "order_id", "?"),
                           exc_info=True)
            return BuyerOrderActionOutcome(
                False, "record_failed",
                "Действие остановлено, но заказ не удалось обновить. "
                "Напиши /paysupport.", alert=True)
        return BuyerOrderActionOutcome(
            True, "stopped", "Действие остановлено.")
    if not cancellable(order):
        if order.has_payment_fact:
            message = ("Оплаченный заказ нельзя отменить кнопкой. "
                       "Напиши /paysupport — проверим возврат.")
        else:
            store = getattr(getattr(service, "orders", None), "store", None)
            late = (await asyncio.to_thread(
                late_refund_states_for, store, [order])).get(
                str(order.order_id))
            replaced = (await asyncio.to_thread(
                replacement_moments_for, store, [order])).get(
                str(order.order_id))
            message = financial_status(
                order, late_refund_state=late, replaced_at=replaced,
                chat_id=chat_id)
        return BuyerOrderActionOutcome(
            False, "not_cancellable", message, alert=True)
    if (order.product_key in EFFECT_SESSION_PRODUCTS
            and order.status is OrderStatus.EXECUTING
            and await order_effect_live(order)):
        if not await cancel_effect_for_order(
                order, user_id=user_id, actor_source=actor_source):
            return BuyerOrderActionOutcome(
                False, "effect_failed",
                "Не удалось остановить действие. Попробуй позже.",
                alert=True)
    try:
        await asyncio.to_thread(
            service.orders.cancel,
            order.order_id, expected_version=order.version,
            idempotency_key=(
                f"panel-cancel:{order.order_id}:{order.version}"),
            reason="buyer_cancelled_from_panel")
    except RefundRequiredError:
        return BuyerOrderActionOutcome(
            False, "not_cancellable",
            "Оплаченный заказ нельзя отменить кнопкой. Напиши "
            "/paysupport — проверим возврат.", alert=True)
    except (IllegalTransition, OrderVersionConflict):
        return BuyerOrderActionOutcome(
            False, "conflict",
            "Заказ уже изменился. Открой «Мои активные услуги» заново.",
            alert=True)
    except Exception as exc:      # noqa: BLE001
        logger.info("[shop-panel] cancel failed", exc_info=True)
        return BuyerOrderActionOutcome(
            False, "error", checkout_error_text(
                exc, free=is_free_order(order)), alert=True)
    return BuyerOrderActionOutcome(True, "cancelled", "Отменено.")


async def live_effect_order_ids(orders: Sequence[Order]) -> set[str]:
    """Delivered effect orders whose durable runtime effect is actually live."""
    live: set[str] = set()
    for order in orders:
        if order.order_id in live:
            continue
        if is_cancelled_session(order):
            continue
        if order.status is not OrderStatus.DELIVERED:
            continue
        if (order.product_key not in EFFECT_SESSION_PRODUCTS
                and order.product_key is not ProductKey.MODERATION):
            continue
        if await order_effect_live(order):
            live.add(order.order_id)
    return live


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


def purchases_text(orders: Sequence[Order], *, limit: int = 8,
                   late_refund_states: Mapping[str, str] | None = None,
                   replaced_at: Mapping[str, datetime | None] | None = None,
                   live_order_ids: Iterable[str] | None = None,
                   chat_id: int | None = None,
                   chat_labels: Mapping[int, str] | None = None,
                   now: datetime | None = None
                   ) -> str:
    late_refunds = {str(key): str(value)
                    for key, value in (late_refund_states or {}).items()}
    replaced = {str(key): value
                for key, value in (replaced_at or {}).items()}
    live_ids = ({str(value) for value in live_order_ids}
                if live_order_ids is not None else None)
    lines = ["🧾 <b>Мои покупки</b>"]
    if not orders:
        lines.append("Покупок пока нет.")
        return "\n".join(lines)
    ordered = sorted(orders, key=lambda item: item.created_at, reverse=True)
    for order in ordered[:limit]:
        label = product_label(order.product_key)
        detail = order_detail(order)
        scope_fact = _order_scope_fact(
            order, chat_labels, fallback_chat_id=chat_id, limit=28)
        order_id = str(order.order_id)
        moment_chat = _order_time_chat_id(order, chat_id)
        date = _format_day(order.created_at, chat_id=moment_chat)
        replaced_moment = replaced.get(order_id)
        if replaced_moment is not None:
            # A formal replacement is the decisive lifecycle fact even when
            # the old live effect is already gone and the order is delivered.
            status = replacement_aware_status(
                order, replaced_at=replaced_moment,
                late_refund_state=late_refunds.get(order_id),
                now=now, chat_id=moment_chat)
        elif (live_ids is not None
                and order.product_key in EFFECT_SESSION_PRODUCTS
                and order.status is OrderStatus.DELIVERED
                and not active_session_cancelled(order)
                and order_id not in live_ids):
            status = _completion_status(
                order, is_live=False, now=now,
                late_refund_state=late_refunds.get(order_id),
                chat_id=moment_chat)
        else:
            status = replacement_aware_status(
                order, replaced_at=replaced_moment,
                late_refund_state=late_refunds.get(order_id),
                now=now, chat_id=moment_chat)
        head = f"• <b>{escape(label)}</b>"
        if detail:
            head += f" — {escape(detail)}"
        if scope_fact:
            head += f" · {escape(scope_fact)}"
        lines.append(
            f"{head} — {escape(status)} — "
            f"{escape(order_price_text(order))} — {date}")
    if len(ordered) > limit:
        lines.append(f"…и ещё {len(ordered) - limit}")
    return "\n".join(lines)


def active_orders(orders: Sequence[Order], *,
                  now: datetime | None = None) -> list[Order]:
    moment = now or datetime.now(timezone.utc)
    return [order for order in orders if is_active(order, now=moment)]


def _button_detail(detail: str, *, limit: int = 26) -> str:
    text = " ".join(str(detail or "").split())
    return text if len(text) <= limit else text[: max(1, limit - 1)].rstrip() + "…"


def _button_suffix(text: str, suffix: str, *, limit: int = 64) -> str:
    tail = f" · {suffix}" if suffix else ""
    if not tail:
        return short(text, limit)
    room = max(1, limit - len(tail))
    head = text if len(text) <= room else (
        text[:max(1, room - 1)].rstrip() + "…")
    return head + tail


def _compose_action_button(action: str, label: str, detail: str,
                           scope: str, *, limit: int = 64) -> str:
    """Compact action button that still names detail + chat scope."""
    head = f"{action}: {label}"
    detail_text = " ".join(str(detail or "").split())
    scope_text = " ".join(str(scope or "").split())
    if not detail_text and not scope_text:
        return short(head, limit)
    if detail_text and scope_text:
        scope_budget = min(18, max(8, (limit - len(head) - 8) // 2))
        scope_text = _compact_middle(scope_text, scope_budget)
        detail_budget = max(4, limit - len(head) - len(scope_text) - 6)
        detail_text = _compact_middle(detail_text, detail_budget)
        return f"{head} — {detail_text} · {scope_text}"
    if detail_text:
        budget = max(4, limit - len(head) - 3)
        return f"{head} — {short(detail_text, budget)}"
    return f"{head} · {short(scope_text, max(4, limit - len(head) - 3))}"


def active_view(orders: Sequence[Order], *, now: datetime | None = None,
                limit: int = 8,
                stoppable_order_ids: set[str] | None = None,
                late_refund_states: Mapping[str, str] | None = None,
                replaced_at: Mapping[str, datetime | None] | None = None,
                chat_id: int | None = None,
                chat_labels: Mapping[int, str] | None = None,
                votes: Mapping[str, object] | Sequence[object] = ()
                ) -> PanelView:
    """Мои активные услуги: one canonical end time per obligation.

    ``stoppable_order_ids`` — заказы с подтверждённой живой directive/effect
    (источник истины для доставленных сессий). Без него сохраняется прежняя
    эвристика по сроку заказа для чистых/тестовых вызовов.  ``votes`` — durable
    ``shop_votes`` rows: an order in voting state shows the poll's actual
    ``closes_at``/status instead of the bought role quote TTL.
    """
    lines = ["⏳ <b>Мои активные услуги</b>"]
    if not orders:
        lines.append("Активных услуг пока нет.")
        return PanelView("\n".join(lines))
    moment = _as_utc(now) or datetime.now(timezone.utc)
    late_refunds = {str(key): str(value)
                    for key, value in (late_refund_states or {}).items()}
    replaced = {str(key) for key in (replaced_at or {})}
    ordered = [order for order in sorted(
        orders, key=lambda item: item.updated_at, reverse=True)
        if str(order.order_id) not in replaced]
    if not ordered:
        lines.append("Активных услуг пока нет.")
        return PanelView("\n".join(lines))
    entries: list[tuple[Order, PanelButton | None, str]] = []
    label_counts: dict[str, int] = {}
    votes_by_order = _votes_by_order(votes)
    effective_ends: dict[str, datetime | None] = {}
    for index, order in enumerate(ordered[:limit]):
        label = product_label(order.product_key)
        detail = order_detail(order)
        live = (order.order_id in stoppable_order_ids
                if stoppable_order_ids is not None else False)
        moment_chat = _order_time_chat_id(order, chat_id)
        vote_record = votes_by_order.get(str(order.order_id))
        vote_status = (vote_status_text(vote_record)
                       if vote_record is not None else "")
        status = status_text(
            order, now=moment,
            late_refund_state=late_refunds.get(str(order.order_id)),
            chat_id=moment_chat)
        active = _active_until(order, now=moment)
        if order.status is not OrderStatus.DELIVERED:
            if vote_record is not None and vote_status:
                status = vote_status[0].upper() + vote_status[1:]
                active = vote_deadline(vote_record)
            elif (order.status is OrderStatus.EXECUTING
                  and _order_requires_vote(order)):
                # The poll row is absent/unreadable or has no known phase:
                # the role quote TTL is not the voting deadline.
                active = None
        effective_ends[str(order.order_id)] = active
        scope_fact = _order_scope_fact(
            order, chat_labels, fallback_chat_id=chat_id, limit=30)
        head = f"• <b>{escape(label)}</b>"
        if detail:
            head += f" — {escape(detail)}"
        facts: list[str] = []
        if order.status is OrderStatus.DELIVERED:
            if active is not None:
                end_text = _format_moment(active, chat_id=moment_chat)
                left = _remaining_label(int(active.timestamp()), now=moment)
                facts.append("действует" + (f" до {end_text}" if end_text else ""))
                if left:
                    facts.append(f"осталось {left}")
            elif _order_indefinite(order):
                facts.append("действует бессрочно")
            elif live or status == "Выполнено":
                facts.append("Активно" if live else status)
            else:
                facts.append(status)
        else:
            facts.append(status)
            if active is not None:
                end_text = _format_moment(active, chat_id=moment_chat)
                left = _remaining_label(int(active.timestamp()), now=moment)
                if end_text:
                    facts.append(f"до {end_text}")
                if left:
                    facts.append(f"осталось {left}")
        if scope_fact:
            facts.append(scope_fact)
        lines.append(head + (" — " + " · ".join(facts) if facts else ""))
        button: PanelButton | None = None
        action = "Отменить" if cancellable(order) else None
        if action is None and (live or (stoppable_order_ids is None
                                        and stoppable_session(order,
                                                              now=moment))):
            action = "Остановить"
        if action is not None:
            short_detail = _button_detail(detail, limit=30)
            button_scope = _order_scope_fact(
                order, chat_labels, fallback_chat_id=chat_id, limit=30)
            base = _compose_action_button(
                action, label, detail, button_scope)
            key = action + short_detail + button_scope
            label_counts[key] = label_counts.get(key, 0) + 1
            if label_counts[key] > 1:
                suffix = _format_moment(active or order.updated_at,
                                        chat_id=moment_chat)
                if suffix:
                    base = _button_suffix(base, suffix)
            button = PanelButton(
                base, f"{PANEL_CALLBACK_PREFIX}:oc:{order.order_id}")
        entries.append((order, button, label))
    # Ensure duplicate human labels (same category/detail/chat) still map to
    # their own exact obligation by appending a short absolute end (and a small
    # ordinal only if even those are identical).
    seen_labels: dict[str, int] = {}
    buttons: list[PanelButton] = []
    for order, button, label in entries:
        if button is None:
            continue
        text = button.text
        if text in seen_labels:
            seen_labels[text] += 1
            order_key = str(order.order_id)
            active = (effective_ends.get(order_key)
                      if order_key in effective_ends
                      else _active_until(order, now=moment))
            moment_chat = _order_time_chat_id(order, chat_id)
            suffix = _format_moment(active or order.updated_at,
                                    chat_id=moment_chat)
            candidate = _button_suffix(text, suffix)
            if candidate in seen_labels:
                seen_labels[candidate] += 1
                candidate = _button_suffix(
                    candidate, str(seen_labels[candidate]))
            else:
                seen_labels[candidate] = 1
            text = candidate
        else:
            seen_labels[text] = 1
        buttons.append(PanelButton(text, button.data))
    rows: list[tuple[PanelButton, ...]] = [
        (button,) for button in buttons]
    if len(ordered) > limit:
        lines.append(f"…и ещё {len(ordered) - limit}")
    return PanelView("\n".join(lines), tuple(rows))


def history_page(entries: Sequence[CompletionEntry], page: int,
                 *, page_size: int = HISTORY_PAGE_SIZE
                 ) -> tuple[tuple[CompletionEntry, ...], int, int]:
    """Return (page items, clamped page, total pages); navigation only."""
    size = max(1, int(page_size))
    total_pages = max(1, (len(entries) + size - 1) // size)
    index = min(max(0, int(page)), total_pages - 1)
    start = index * size
    return tuple(entries[start:start + size]), index, total_pages


def history_view(items: Sequence[CompletionEntry], *, page: int = 0,
                 pages: int = 1, names: Mapping[int, str] | None = None,
                 viewer_user_id: int | None = None,
                 now: datetime | None = None) -> PanelView:
    moment = _as_utc(now) or datetime.now(timezone.utc)
    lines = ["📜 <b>История услуг</b>"]
    if not items:
        lines.append("Завершённых услуг пока нет.")
    else:
        for entry in items:
            initiator = _initiator_name(
                entry.user_id, names, viewer_user_id) or entry.initiator
            label = product_label(entry.product_key)
            when = _relative_label(entry.at, now=moment)
            facts = [escape(initiator)] if initiator else []
            facts.append(escape(entry.status))
            if when:
                facts.append(when)
            head = (f"{_completion_symbol(entry.status)} "
                    f"{product_emoji(entry.product_key)} "
                    f"<b>{escape(label)}</b>")
            if entry.detail:
                head += f" — {escape(entry.detail)}"
            lines.append(head + " — " + " · ".join(facts))
    rows: list[tuple[PanelButton, ...]] = []
    nav: list[PanelButton] = []
    if page > 0:
        nav.append(PanelButton(
            "← Предыдущая", f"{PANEL_CALLBACK_PREFIX}:hist:{page - 1}"))
    if page + 1 < pages:
        nav.append(PanelButton(
            "Следующая →", f"{PANEL_CALLBACK_PREFIX}:hist:{page + 1}"))
    if nav:
        rows.append(tuple(nav))
    rows.append((
        PanelButton("← В магазин", f"{PANEL_CALLBACK_PREFIX}:home"),
        PanelButton("Закрыть", f"{PANEL_CALLBACK_PREFIX}:close"),
    ))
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


def purchase_view(result: PurchaseResult, *,
                  late_refund_state: str | None = None) -> PanelView:
    key = result.order.product_key
    emoji, label, _, _ = PRODUCT_UI.get(key, ("🛒", "Товар", "", ""))
    lines = [f"{emoji} <b>{escape(label)}</b>"]
    if result.invoice is not None:
        lines += [
            "Ожидаю оплату.",
            "Оплата звёздами Telegram. После оплаты заказ запустится "
            "автоматически.",
        ]
    elif result.free_result is not None:
        if result.free_result.enqueued:
            note = _task_accepted_note(result.order)
            if note:
                lines.append(escape(note))
            lines.append(escape(status_text(
                result.order, late_refund_state=late_refund_state)))
        else:
            lines.append("Не получилось запустить исполнение. "
                         "Попробуй ещё раз.")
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


def order_card_view(order: Order, *,
                    late_refund_state: str | None = None,
                    replaced_at: datetime | None = None,
                    chat_id: int | None = None,
                    now: datetime | None = None) -> PanelView:
    """Read-only same-message status card; never creates or mutates an order."""
    key = order.product_key
    emoji, label, _, _ = PRODUCT_UI.get(key, ("🛒", "Товар", "", ""))
    lines = [f"{emoji} <b>{escape(label)}</b>"]
    note = _task_accepted_note(order)
    if note:
        lines.append(escape(note))
    lines.append(escape(replacement_aware_status(
        order, replaced_at=replaced_at,
        late_refund_state=late_refund_state,
        now=now,
        chat_id=chat_id if chat_id is not None
        else _order_time_chat_id(order))))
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
    heading = PRODUCT_HEADINGS.get(
        session.product_key, f"{emoji} <b>{escape(label)}</b>")
    text = (f"{heading}\n\n"
            "Открыто другое оформление. Это сохранено — можно продолжить "
            "позже."
            f"{_draft_excerpt(session)}")
    return PanelView(text, (
        (PanelButton("Продолжить",
                     f"{PANEL_CALLBACK_PREFIX}:r:{session.token}"),),
        (PanelButton("Отмена",
                     f"{PANEL_CALLBACK_PREFIX}:x:{session.token}"),),
    ))


def expired_view(session: PanelSession) -> PanelView:
    """Terminal expired-checkout card: abandoned checkout never resumes.

    No interactive keyboard: old confirmation/refresh buttons are invalid and
    a later ordinary message cannot revive this checkout.  Starting the
    service explicitly (for example via /shop) begins a new checkout.
    """
    emoji, label, _, _ = PRODUCT_UI.get(session.product_key,
                                        ("🛒", "Товар", "", ""))
    heading = PRODUCT_HEADINGS.get(
        session.product_key, f"{emoji} <b>{escape(label)}</b>")
    text = (f"{heading}\n\n"
            "Оформление отменено: не было ответа. Начни заново через /shop.")
    return PanelView(text)


def cancelled_session_view() -> PanelView:
    """Terminal cancelled text; the caller deletes/deactivates its window.

    No navigation buttons here: an abandoned checkout must not leave another
    interactive surface behind. The live shop is reached with ``/shop``.
    """
    # A cancelled checkout has not charged anything, free or paid, so the
    # terminal text stays neutral: no payment promise for a free operation.
    return PanelView("Оформление отменено.")


def close_view() -> PanelView:
    return PanelView("Магазин закрыт.")


def task_failure_notice_text(*, paid: bool, attention: bool,
                             partial: bool = False) -> str:
    """Buyer notice for a task order closed without full delivery.

    The money sentence follows the real financial state instead of assuming
    one: an unpaid/free task had nothing charged; an automatic refund is only
    promised once its outbox row exists (``refund_pending``); a paid order
    awaiting manual review (``attention``) is reported as under review with
    the support entry point, never as a refund that was never queued.
    ``partial`` marks a task that ran only part of the promised occurrences,
    so it is not described as never executed.
    """
    if not paid:
        tail = ""
    elif attention:
        tail = (" Оплата проверяется — если нужен возврат, "
                "напиши /paysupport.")
    else:
        tail = " Возврат звёзд оформляется."
    head = ("Поручение выполнено не полностью."
            if partial else "Поручение не выполнено.")
    return f"{head}{tail}"


def plain_text(value: str) -> str:
    text = re.sub(r"<[^>]+>", "", value)
    return html.unescape(text)


def alert_text(value: str, limit: int = 190) -> str:
    text = plain_text(value).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _checkout_error_text_impl(exc: Exception, *, free: bool = False) -> str:
    from services.stars_payments import (
        PriceChangedError,
        QuoteStaleError,
    )
    if isinstance(exc, shop_catalog.OfferUnavailable):
        reasons = set(exc.reasons)
        if UnavailableReason.EXECUTOR_UNAVAILABLE in reasons:
            return "Сейчас не удаётся выполнить действие. Попробуй позже."
        if UnavailableReason.NOT_PERMITTED in reasons:
            return "Оформление доступно только участникам этого чата."
        if UnavailableReason.SLOT_OCCUPIED in reasons:
            if free:
                return ("Сейчас уже идёт другая сессия по этому товару. "
                        "Попробуй позже.")
            return "Сейчас уже идёт другая платная сессия. Попробуй позже."
        if UnavailableReason.VOTE_UNAVAILABLE in reasons:
            text = _reasons_text((UnavailableReason.VOTE_UNAVAILABLE,))
            return _sentence(text or "Голосование недоступно")
        if UnavailableReason.TARGET_UNAVAILABLE in reasons:
            return ("Не хватает описания. Вернись и опиши действие "
                    "обычным сообщением.")
        if reasons & {UnavailableReason.INVALID_TIER,
                      UnavailableReason.TIER_DISABLED,
                      UnavailableReason.INVALID_DURATION}:
            return "Этот тариф больше недоступен. Открой карточку заново."
        if UnavailableReason.ACTION_PRICE_MISSING in reasons:
            return "Не настроена цена разового действия."
        if UnavailableReason.INVALID_PRICE in reasons:
            return "Цена настроена некорректно."
        return "Услуга временно недоступна. Попробуй позже."
    if isinstance(exc, TaskScheduleUnreachable):
        return ("Срок расписания уже не совпадает с планом: успевает "
                f"{int(exc.available)} из {int(exc.promised)} запусков. "
                "Подтверди обновлённое расписание.")
    if isinstance(exc, (PriceChangedError, QuoteStaleError)) \
            or isinstance(exc, shop_catalog.OfferChanged):
        if free:
            return ("Условия изменились. Проверь обновлённые условия и "
                    "попробуй снова.")
        return "Цена изменилась. Проверь новые условия и попробуй снова."
    if isinstance(exc, PaymentConfigError):
        if free:
            return "Сейчас не удаётся открыть оформление. Попробуй позже."
        return "Оплата сейчас недоступна. Попробуй позже."
    if isinstance(exc, TaskPlanUnavailable):
        return ("Не удалось собрать поручение по описанию. Измени "
                "формулировку и попробуй снова.")
    if isinstance(exc, AdminRequired):
        return "Бесплатный запуск доступен администратору."
    if isinstance(exc, NoInvoiceRequired):
        if free:
            return "Для этого товара оформление не требуется."
        return "Для этого товара счёт не нужен."
    from services.shop_orders import (
        IllegalTransition,
        OrderVersionConflict,
        RefundRequiredError,
    )
    if isinstance(exc, RefundRequiredError):
        return ("Оплаченный заказ нельзя отменить кнопкой. Напиши "
                "/paysupport — проверим возврат.")
    if isinstance(exc, (IllegalTransition, OrderVersionConflict)):
        return "Заказ уже изменился. Открой «Мои покупки»."
    return "Не получилось. Попробуй ещё раз."


def stale_material_text(free: bool) -> str:
    """The frozen quote belongs to other material; ask for a fresh checkout.

    A free operation has no invoice to warn about, only the changed terms.
    """
    if free:
        return "Условия предложения изменились. Начни оформление заново."
    return ("Условия предложения изменились. Старый счёт не используется — "
            "начни оформление заново.")


def checkout_error_text(exc: Exception, *, free: bool = False) -> str:
    """Standalone user-facing refusal text (no repeated no-debit suffix)."""
    return _checkout_error_text_impl(exc, free=free)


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
    if kind == "per":
        return PanelAction("personality") if len(parts) == 2 else None
    if kind in ("home", "close", "mine", "active", "bal"):
        return (PanelAction("balance" if kind == "bal" else kind)
                if len(parts) == 2 else None)
    if kind == "hist":
        if len(parts) == 2:
            return PanelAction("history", page=0)
        if len(parts) != 3:
            return None
        try:
            page = int(parts[2])
        except (TypeError, ValueError):
            return None
        if page < 0:
            return None
        return PanelAction("history", page=page)
    if kind == "p" and len(parts) == 3:
        key = _parse_product(parts[2])
        return PanelAction("product", product_key=key) if key else None
    if kind == "start" and len(parts) in (3, 4, 5):
        key = _parse_product(parts[2])
        if key is None:
            return None
        duration = None
        if len(parts) >= 4:
            try:
                duration = int(parts[3])
            except (TypeError, ValueError):
                return None
            # No duplicated term cap here: the handler re-checks the duration
            # against the live catalog offers; a >90-day owner tier must remain
            # selectable. Only a malformed negative value is rejected.
            if duration < 0:
                return None
        tier_id = None
        if len(parts) == 5:
            tier_id = parts[4]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tier_id):
                return None
        return PanelAction("start", product_key=key,
                           duration_seconds=duration, tier_id=tier_id)
    if kind == "c" and len(parts) in (3, 4, 5):
        token = parts[2]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        price = None
        fingerprint = None
        if len(parts) >= 4:
            try:
                raw_price = int(parts[3])
            except (TypeError, ValueError):
                return None
            if raw_price < -1:
                return None
            price = None if raw_price == -1 else raw_price
        if len(parts) == 5:
            fingerprint = parts[4]
            if not re.fullmatch(r"[0-9a-f]{8,32}", fingerprint):
                return None
        return PanelAction("confirm", token=token, price_xtr=price,
                           fingerprint=fingerprint)
    if kind in ("e", "x", "bk", "ic", "ie", "ix", "r", "rf",
                "cc", "ce", "cx") and len(parts) in (3, 4):
        token = parts[2]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        fingerprint = None
        if len(parts) == 4:
            if kind != "ic":
                return None
            fingerprint = parts[3]
            if not re.fullmatch(r"[0-9a-f]{8,32}", fingerprint):
                return None
        return PanelAction({
            "e": "edit", "x": "cancel_session",
            "bk": "back", "ic": "intake_confirm", "ie": "intake_edit",
            "ix": "intake_cancel", "r": "resume", "rf": "refresh",
            "cc": "content_confirm", "ce": "content_edit",
            "cx": "content_cancel",
        }[kind], token=token, fingerprint=fingerprint)
    if kind == "if" and len(parts) == 4:
        token, field = parts[2], parts[3]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        if field not in ("target", "duration", "action", "proposal"):
            return None
        return PanelAction("intake_edit_field", token=token, field=field)
    if kind == "ifd" and len(parts) in (4, 5, 6):
        token, raw_duration = parts[2], parts[3]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        try:
            seconds = int(raw_duration)
        except (TypeError, ValueError):
            return None
        if seconds < 0:
            return None
        if seconds == 0 and len(parts) < 5:
            return None
        tier_id = None
        revision = None
        if len(parts) == 5:
            tier_id = parts[4] or None
            if tier_id is not None and not re.fullmatch(
                    r"[A-Za-z0-9_-]{1,64}", tier_id):
                return None
        elif len(parts) == 6:
            tier_id = parts[4] or None
            if tier_id is not None and not re.fullmatch(
                    r"[A-Za-z0-9_-]{1,64}", tier_id):
                return None
            if not re.fullmatch(r"[0-9]{1,12}", parts[5]):
                return None
            revision = int(parts[5])
        return PanelAction("intake_edit_duration", token=token,
                           duration_seconds=seconds, tier_id=tier_id,
                           revision=revision)
    if kind == "ift" and len(parts) in (4, 5):
        token, raw_uid = parts[2], parts[3]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        if not re.fullmatch(r"[0-9]{1,20}", raw_uid):
            return None
        revision = None
        if len(parts) == 5:
            if not re.fullmatch(r"[0-9]{1,12}", parts[4]):
                return None
            revision = int(parts[4])
        return PanelAction("intake_select_target", token=token,
                           target_user_id=int(raw_uid), revision=revision)
    if kind == "tst" and len(parts) == 4:
        token, raw_uid = parts[2], parts[3]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        if not re.fullmatch(r"[0-9]{1,20}", raw_uid):
            return None
        return PanelAction("task_select_target", token=token,
                           target_user_id=int(raw_uid))
    if kind == "pk" and len(parts) == 3:
        token = parts[2]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        return PanelAction("pick", token=token)
    if kind == "itm" and len(parts) in (4, 5):
        token, mode = parts[2], parts[3]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        if mode not in ("exact", "indefinite", "edit"):
            return None
        revision = None
        if len(parts) == 5:
            if not re.fullmatch(r"[0-9]{1,12}", parts[4]):
                return None
            revision = int(parts[4])
        return PanelAction("intake_term_mode", token=token, term_mode=mode,
                           revision=revision)
    if kind == "ifa" and len(parts) in (4, 5):
        token, capability = parts[2], parts[3]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        if not re.fullmatch(r"[a-z_]{1,32}", capability):
            return None
        revision = None
        if len(parts) == 5:
            if not re.fullmatch(r"[0-9]{1,12}", parts[4]):
                return None
            revision = int(parts[4])
        return PanelAction("intake_edit_action", token=token,
                           capability=capability, revision=revision)
    if kind == "tw" and len(parts) in (4, 5):
        # SHOP-INTERFACE-LIFECYCLE-01 rev8: manual choice inside the explicit
        # nearest-term warning.  The handler re-validates the real scoped tier.
        token, raw_duration = parts[2], parts[3]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        try:
            duration = int(raw_duration)
        except (TypeError, ValueError):
            return None
        tier_id = None
        if len(parts) == 5:
            tier_id = parts[4]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tier_id):
                return None
        if duration <= 0:
            return None
        return PanelAction("tier_wait", token=token,
                           duration_seconds=duration, tier_id=tier_id)
    if kind == "nd" and len(parts) in (4, 5):
        # SHOP-NATURAL-PURCHASE-01: срок выбран для уже распознанной просьбы;
        # описание сохраняется в той же персональной сессии.
        token, raw_duration = parts[2], parts[3]
        if not re.fullmatch(r"[0-9a-f]{8,32}", token):
            return None
        try:
            duration = int(raw_duration)
        except (TypeError, ValueError):
            return None
        tier_id = None
        if len(parts) == 5:
            tier_id = parts[4]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tier_id):
                return None
        # The target product is not in this callback; the handler validates the
        # selected term against the session's real catalog offers. Keep only
        # the positive-integer shape here, without the old 90-day cap. An
        # indefinite tier is selected by its stable id and may carry 0 here.
        if duration <= 0 and tier_id is None:
            return None
        return PanelAction("duration", token=token,
                           duration_seconds=duration, tier_id=tier_id)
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
    "HISTORY_PAGE_SIZE",
    "PANEL_CALLBACK_PREFIX",
    "PRODUCT_ORDER",
    "REVERSE_EDIT_ACTION_TEXT",
    "PanelAction",
    "PanelButton",
    "PanelLive",
    "PanelSession",
    "PanelView",
    "CompletionEntry",
    "ProcessEntry",
    "ServiceEntry",
    "SessionStore",
    "active_orders",
    "active_view",
    "live_effect_order_ids",
    "order_detail",
    "order_active_until",
    "order_indefinite",
    "order_effect",
    "order_effect_live",
    "alert_text",
    "cancellable",
    "checkout_error_text",
    "close_view",
    "confirm_cta_label",
    "confirmation_fingerprint",
    "apply_offer_selection",
    "cta_label",
    "cancelled_session_view",
    "clear_session_task_plan",
    "duration_choice_view",
    "expired_view",
    "duration_label",
    "offer_name",
    "offer_term_label",
    "history_entries",
    "history_page",
    "history_view",
    "home_view",
    "intake_action_view",
    "intake_duration_view",
    "intake_edit_prompt_view",
    "intake_fields_view",
    "intake_view",
    "tier_wait_displayed_terms_match",
    "tier_wait_is_free_vote",
    "tier_wait_view",
    "is_active",
    "is_bare_shop_command",
    "is_cancelled_session",
    "is_free_offer",
    "is_free_order",
    "stale_material_text",
    "live_state",
    "needs_description",
    "needs_image",
    "order_card_view",
    "parse_callback",
    "plain_text",
    "preview_for_session",
    "preview_free_state",
    "preview_conditions",
    "preview_view",
    "price_label",
    "product_emoji",
    "product_label",
    "product_view",
    "prompt_view",
    "purchase_view",
    "purchases_text",
    "replacement_aware_status",
    "session_target",
    "session_task_plan",
    "session_task_plan_error",
    "session_task_plan_key",
    "set_session_task_plan",
    "set_session_task_plan_error",
    "shop_title",
    "status_text",
    "task_plan_is_current",
    "task_plan_term",
    "stoppable_session",
    "superseded_view",
    "unavailable_session_view",
    "vote_deadline",
    "vote_status_text",
    "with_notice",
]
