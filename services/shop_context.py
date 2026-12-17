"""EPIC-SHOP-01 — реальный ``OfferContext`` для платного checkout.

Денежный путь не имеет права подтверждать оплату по «всё доступно»:
каждый флаг ``OfferContext`` выводится из фактического состояния.

* слот/сессия — из durable-заказов магазина (активная сессия/исполнение
  занимает chat/global слот до конца оплаченного срока);
* права/авторизация покупателя — из существующего ACL
  (``services.roles.access_for``); недоступность ACL = отказ;
* голосование — только если продукт его требует и нативный опрос реально
  возможен в этом чате (групповой чат + ``send_poll`` и фактическое право
  бота ``can_send_polls``);
* типизированная цель moderation/vote — из замороженного
  ``quote.terms["params"]`` (или переданной цели до quote);
* исполнитель — зарегистрированный обработчик эффекта продукта. Нет
  обработчика — продукт не продаётся, а не «продаётся и падает».

Без явного провайдера ``ShopPaymentService`` остаётся fail-closed (это уже
закреплено в денежном ядре). Здесь нет ни одного default-true поля
доступности: отсутствие источника — недоступность.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Protocol

from services import shop_catalog
from services import shop_claims
from services import moderation_interaction
from services.shop_catalog import (
    OfferContext,
    PAYLOAD_PASSTHROUGH_PRODUCTS,
    ProductKey,
    SlotKind,
    TARGET_SCOPED_PRODUCTS,
    ViewerContext,
    normalize_image_target,
    normalize_product_payload,
    normalize_target_params,
)
from services.shop_orders import active_session_cancelled
from services.shop_bot_rights import bot_member_rights, member_status

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AccessSnapshot:
    """Разрешён ли покупатель и его серверная роль для этого чата."""

    allowed: bool
    viewer: ViewerContext | None = None
    reason: str = ""


@dataclass(frozen=True)
class SlotState:
    """Свободен ли продуктовый слот и когда он освободится."""

    available: bool
    free_at: datetime | None = None
    reason: str = ""


class AccessPort(Protocol):
    async def snapshot(self, user_id: int, chat_id: int | None) -> AccessSnapshot: ...


class SlotPort(Protocol):
    async def slot_state(self, *, product_key: ProductKey, chat_id: int | None,
                         now: datetime,
                         exclude_order_id: str | None = None) -> SlotState: ...


class VotePort(Protocol):
    async def available(self, chat_id: int | None) -> bool | None: ...


@dataclass(frozen=True)
class MembershipResult:
    """Server-side membership fact for a buyer in the requested chat.

    ``verified=False`` is always fail-closed: the checkout/purchase path must
    not proceed on a client-supplied ``X-Chat-Id`` alone. ``reason`` is a
    typed, value-free diagnostic (never a Telegram payload).
    """

    verified: bool
    status: str = ""
    reason: str = ""


class MembershipPort(Protocol):
    async def verify(self, *, user_id: int, chat_id: int) -> MembershipResult: ...


class EffectAvailabilityPort(Protocol):
    def available(self, product_key: ProductKey | str) -> bool: ...


class ModuleGatePort(Protocol):
    async def enabled(self, chat_id: int | None) -> bool: ...


@dataclass(frozen=True)
class RestrictionState:
    """Actual continuous restriction of a moderation target (owner §12)."""

    indefinite: bool = False
    remaining_seconds: int = 0
    revision: int = 0


#: Per-user send permissions that distinguish a media restriction from a full
#: mute.  One source of truth: the executor/state-machine contract in
#: ``moderation_interaction``.  A mute also blocks these, but it is a
#: different action and its term is never reused for ``media_restrict``
#: (owner 2026-12-10 §12/§13).
MEDIA_SEND_PERMISSION_FIELDS = (
    moderation_interaction.MEDIA_SEND_PERMISSION_FIELDS)


class ModerationStatePort(Protocol):
    async def remaining(self, *, chat_id: int, user_id: int,
                        capability: str, now: float,
                        exclude_order_id: str | None = None
                        ) -> RestrictionState | None: ...


class ShopContextProvider:
    """Единственный источник реальной доступности для магазина.

    ``context_for_order`` — провайдер для ``ShopPaymentService``
    (pre-checkout после рестарта не имеет пользовательского контекста).
    ``context_for_offer`` — тот же расчёт до создания заказа, для витрины и
    явного checkout.
    """

    def __init__(self, *, catalog: shop_catalog.ShopCatalog, access_port: AccessPort,
                 slot_port: SlotPort, vote_port: VotePort,
                 effects: EffectAvailabilityPort,
                 module_gate: ModuleGatePort | None = None,
                 claim_port: "ClaimContextPort | None" = None,
                 moderation_state_port: ModerationStatePort | None = None,
                 now_fn=None) -> None:
        self._catalog = catalog
        self._access = access_port
        self._slots = slot_port
        self._votes = vote_port
        self._effects = effects
        self._module_gate = module_gate
        self._claim_port = claim_port
        self._moderation_state_port = moderation_state_port
        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))

    # --- helpers --------------------------------------------------------
    def _now(self, value: datetime | None = None) -> datetime:
        moment = value or self._now_fn()
        return (moment.replace(tzinfo=timezone.utc)
                if moment.tzinfo is None else moment)

    async def _module_enabled(self, chat_id: int | None) -> bool:
        if self._module_gate is None:
            # Отдельного module-registry тумблера у магазина нет: товарные
            # ``shop.products.<key>.enabled`` остаются авторитетными, а
            # исполнитель и ACL проверяются отдельными полями ниже.
            return True
        try:
            return bool(await self._module_gate.enabled(chat_id))
        except Exception:      # noqa: BLE001 — источник недоступен = отказ
            logger.warning("[shop] module availability failed — closed",
                           exc_info=True)
            return False

    async def _image_module_enabled(self, chat_id: int | None) -> bool:
        """Глобальный флаг модуля изображений для товара ``image_generation``.

        ``shop.products.image_generation.enabled`` — это отдельный товарный
        тумблер. Готовый товар обязан уважать и master-флаг функции
        (``flags.image_generation_module_enabled``), иначе продажа остаётся
        доступной при выключенном модуле. Сбой резолва закрывает доступность
        платного товара (fail-closed).
        """
        try:
            from services import image_generation
            return bool(await image_generation.resolve_module_enabled(chat_id))
        except Exception:      # noqa: BLE001 — нет флага = отказ
            logger.warning("[shop] image module availability failed — closed",
                           exc_info=True)
            return False

    async def _access_snapshot(self, user_id: int,
                               chat_id: int | None) -> AccessSnapshot:
        try:
            return await self._access.snapshot(int(user_id), chat_id)
        except Exception:      # noqa: BLE001 — ACL недоступен = отказ
            logger.warning("[shop] access snapshot failed — closed",
                           exc_info=True)
            return AccessSnapshot(False, None, "access_unavailable")

    async def _slot_state(self, *, product_key: ProductKey,
                          chat_id: int | None, now: datetime,
                          exclude_order_id: str | None) -> SlotState:
        try:
            return await self._slots.slot_state(
                product_key=product_key, chat_id=chat_id, now=now,
                exclude_order_id=exclude_order_id)
        except Exception:      # noqa: BLE001 — неизвестный слот = занят
            logger.warning("[shop] slot state failed — closed", exc_info=True)
            return SlotState(False, None, "slot_unavailable")

    async def _vote_available(self, chat_id: int | None) -> bool | None:
        try:
            return await self._votes.available(chat_id)
        except Exception:      # noqa: BLE001 — права неизвестны = unknown
            logger.warning("[shop] vote availability failed — unknown",
                           exc_info=True)
            return None

    async def vote_ready(self, chat_id: int | None) -> bool | None:
        """Реальная готовность голосования для availability payload.

        ``None`` — права/источник неизвестны; это не подтверждённый отказ.
        Источник — тот же ``VotePort`` (права бота), что и у checkout.
        """
        return await self._vote_available(chat_id)

    def _executor_available(self, product_key: ProductKey) -> bool:
        try:
            return bool(self._effects.available(product_key))
        except Exception:      # noqa: BLE001 — нет исполнителя = недоступно
            logger.warning("[shop] executor availability failed — closed",
                           exc_info=True)
            return False

    # SELF-CAPABILITY-TRUTH-NATURAL-01: read-only introspection of the
    # already registered product executors for the capability self-view.  It
    # reuses the same registry as checkout availability and never mutates it.
    def executor_registered(self, product_key: ProductKey | str) -> bool:
        return self._executor_available(product_key)

    def cancel_registered(self, product_key: ProductKey | str) -> bool:
        try:
            getter = getattr(self._effects, "cancel_handler_for", None)
            if not callable(getter):
                return False
            return getter(product_key) is not None
        except Exception:      # noqa: BLE001 — no handler = honest False
            return False

    def _typed_target(self, product_key: ProductKey, *,
                      chat_id: int | None,
                      target: Mapping[str, Any] | None) -> tuple[
                          Mapping[str, Any] | None, bool]:
        if product_key is ProductKey.IMAGE_GENERATION:
            # Prompt — пользовательский текст, а не 256-символьный typed
            # param модерации: реальные лимиты провайдера применяет
            # существующий image_generation, каталог текст не обрезает.
            params = normalize_image_target(target, chat_id=chat_id)
            return params, params is not None
        if product_key in PAYLOAD_PASSTHROUGH_PRODUCTS:
            # B3: описание/MediaRef не обрезаются 256-символьным лимитом
            # чувствительных grant-params; payload сохраняется целиком.
            params = normalize_product_payload(target, chat_id=chat_id)
            return params, True
        params = normalize_target_params(target, chat_id=chat_id)
        if product_key in TARGET_SCOPED_PRODUCTS:
            # Sensitive grant kinds требуют непустой типизированный target;
            # пустая цель не должна авторизовать произвольное действие.
            return params, params is not None
        return params, True

    async def _moderation_remaining(
            self, *, chat_id: int | None,
            target: Mapping[str, Any] | None, now: datetime,
            exclude_order_id: str | None = None
    ) -> tuple[int | None, bool, int | None]:
        """Actual remaining continuous restriction for a free-upto boundary."""
        if self._moderation_state_port is None or chat_id is None:
            return None, False, None
        params = target if isinstance(target, Mapping) else {}
        action = shop_catalog.moderation_pricing_action(
            shop_catalog.moderation_action_key(params))
        if shop_catalog.moderation_action_kind(action) != "duration":
            return None, False, None
        try:
            user_id = int(params.get("target_user_id") or 0)
        except (TypeError, ValueError):
            return None, False, None
        if not user_id:
            return None, False, None
        # Each duration action reads its OWN live state.  Media and standing
        # delete-new must never be answered from the mute/ban fields.
        capability = {
            "mute": "mute",
            "temp_ban": "ban",
            "delete_new_messages": "delete_new_messages",
            "media_restrict": "media_restrict",
        }.get(action)
        if capability is None:
            return None, False, None
        try:
            state = await self._moderation_state_port.remaining(
                chat_id=int(chat_id), user_id=user_id, capability=capability,
                now=int(now.timestamp()), exclude_order_id=exclude_order_id)
        except Exception:      # noqa: BLE001 — unknown = never assume free
            logger.warning("[shop] moderation state read failed — unknown | "
                           "chat=%s", chat_id, exc_info=True)
            return None, False, None
        if state is None:
            return None, False, None
        return (int(state.remaining_seconds), bool(state.indefinite),
                int(state.revision))

    # --- availability ---------------------------------------------------
    async def context_for_offer(self, product_key: ProductKey | str, *,
                                user_id: int, chat_id: int | None,
                                duration_seconds: int | None = None,
                                target: Mapping[str, Any] | None = None,
                                exclude_order_id: str | None = None,
                                now: datetime | None = None) -> OfferContext:
        spec = self._catalog.get_spec(product_key)
        moment = self._now(now)
        module_enabled = await self._module_enabled(chat_id)
        if (spec.key is ProductKey.IMAGE_GENERATION
                and module_enabled):
            # F8: готовый товар уважает и master-флаг модуля изображений,
            # а не только собственный ``shop.products.*.enabled``.
            module_enabled = await self._image_module_enabled(chat_id)
        access = await self._access_snapshot(user_id, chat_id)
        params, target_available = self._typed_target(
            spec.key, chat_id=chat_id, target=target)
        slots = await self._slot_state(
            product_key=spec.key, chat_id=chat_id, now=moment,
            exclude_order_id=exclude_order_id)
        vote_available = True
        if spec.requires_vote:
            vote_available = await self._vote_available(chat_id)
        conflict = None
        if self._claim_port is not None:
            conflict = await self._claim_port.conflict_for(
                product_key=spec.key, chat_id=chat_id, target=params,
                user_id=int(user_id), now=moment,
                duration_seconds=duration_seconds,
                admin=bool(access.viewer and access.viewer.has_global_bypass))
        remaining, restriction_indefinite, restriction_revision = (0, False, 0)
        if spec.key is ProductKey.MODERATION:
            remaining, restriction_indefinite, restriction_revision = \
                await self._moderation_remaining(
                    chat_id=chat_id, target=params, now=moment,
                    exclude_order_id=exclude_order_id)
        return OfferContext(
            chat_id=chat_id,
            viewer=access.viewer,
            module_enabled=module_enabled,
            user_allowed=access.allowed,
            slot_available=slots.available,
            slot_free_at=slots.free_at,
            target_available=target_available,
            executor_available=self._executor_available(spec.key),
            vote_available=vote_available,
            target=params,
            conflict=conflict,
            moderation_remaining_seconds=remaining,
            moderation_restriction_indefinite=restriction_indefinite,
            moderation_restriction_revision=restriction_revision,
        )

    async def context_for_order(self, order) -> OfferContext:
        quote = order.quote
        spec = self._catalog.get_spec(order.product_key)
        params = None
        duration = None
        if quote is not None:
            duration = quote.duration_seconds
            if isinstance(quote.terms, Mapping):
                if spec.key is ProductKey.IMAGE_GENERATION:
                    # F9: prompt живёт в `terms["prompt"]`, а не в
                    # `terms["params"]`; без восстановления pre-checkout/оплата
                    # видели бы товар без цели и отклоняли бы оплаченный заказ.
                    prompt = quote.terms.get("prompt")
                    reply = quote.terms.get("reply_to_message_id")
                    if isinstance(prompt, str) and prompt.strip():
                        params = {"prompt": prompt.strip()}
                        if (isinstance(reply, int)
                                and not isinstance(reply, bool) and reply > 0):
                            params["reply_to_message_id"] = int(reply)
                else:
                    raw = quote.terms.get("params")
                    if not isinstance(raw, Mapping):
                        raw = quote.terms.get("payload")
                    if isinstance(raw, Mapping):
                        params = dict(raw)
                    plan = quote.terms.get("plan")
                    if isinstance(plan, Mapping):
                        params = dict(params or {})
                        params.setdefault("plan", dict(plan))
        origin_chat = order.origin_chat_id
        if origin_chat is None:
            origin_chat = order.chat_id
        return await self.context_for_offer(
            spec.key, user_id=order.buyer_user_id, chat_id=origin_chat,
            duration_seconds=duration, target=params,
            exclude_order_id=order.order_id)

    async def __call__(self, order) -> OfferContext:
        return await self.context_for_order(order)


# ---------------------------------------------------------------------------
# production ports
# ---------------------------------------------------------------------------
class TelegramMembershipPort:
    """Membership/rights fact from the existing Telegram Bot API path.

    Uses ``bot.get_chat_member`` (the same source ``BotVotePort`` already
    relies on). Only a real positive member state authorizes a group-chat
    purchase; any error, missing API or non-member state is fail-closed.
    Private chats (``chat_id >= 0``) are not checked here: the requester is
    already authenticated by signed initData and the chat id equals the user.
    """

    _MEMBER_STATES = frozenset({"creator", "administrator", "member"})

    def __init__(self, bot) -> None:
        self._bot = bot

    async def verify(self, *, user_id: int,
                     chat_id: int) -> MembershipResult:
        try:
            chat = int(chat_id)
            uid = int(user_id)
        except (TypeError, ValueError):
            return MembershipResult(False, reason="membership_invalid")
        if chat >= 0:
            return MembershipResult(False, reason="membership_not_group")
        getter = getattr(self._bot, "get_chat_member", None)
        if not callable(getter):
            return MembershipResult(False, reason="membership_unavailable")
        try:
            member = await getter(chat_id=chat, user_id=uid)
        except Exception:      # noqa: BLE001 — API недоступен = отказ
            logger.warning("[shop] membership check failed — closed | chat=%s",
                           chat, exc_info=True)
            return MembershipResult(False, reason="membership_unavailable")
        raw_status = getattr(member, "status", "")
        status = str(getattr(raw_status, "value", raw_status) or "")
        if status in self._MEMBER_STATES:
            return MembershipResult(True, status=status)
        if status == "restricted" and bool(getattr(member, "is_member", False)):
            return MembershipResult(True, status=status)
        return MembershipResult(False, status=status,
                                reason="membership_not_member")


class RolesAccessPort:
    """Существующий ACL + server-side membership проверка группы.

    ACL (``services.roles.access_for``, strict) остаётся авторитетным для
    ролей; он НЕ заменяется и не ослабляется. Но ``X-Chat-Id`` приходит от
    клиента, поэтому для группового чата дополнительно проверяется реальное
    членство покупателя через Telegram Bot API. Без проверяемого членства
    покупка закрывается (fail-closed). Глобальный админ с действующим ACL
    сохраняет свой admin-bypass без membership-требования; ЛС не проверяется
    (идентичность уже подтверждена подписью initData).
    """

    def __init__(self, membership: MembershipPort | None = None) -> None:
        self._membership = membership

    async def snapshot(self, user_id: int,
                       chat_id: int | None) -> AccessSnapshot:
        from services import chat_access
        from services import hot_config as hot
        from services.roles import access_for

        cache = hot.get_config_cache()
        ctx = await access_for(int(user_id), chat_id, cache=cache,
                               strict=True)
        # Owner-free privilege uses the existing trusted bot identity
        # (``chat_access.is_admin``: ADMIN_USER_ID or the same global-admin
        # canon), not a Telegram chat-admin title or client data. It is
        # deliberately merged into ViewerContext so *every* product and entry
        # point that already builds its offer context here inherits it.
        owner = chat_access.is_admin_with_cache(int(user_id), cache)
        is_admin = bool(getattr(ctx, "is_global_admin", False)) or owner
        viewer = ViewerContext(
            user_id=int(user_id),
            is_global_admin=is_admin,
            global_admin_acl=is_admin,
            is_chat_admin=bool(getattr(ctx, "is_local_admin", False)),
        )
        if (chat_id is not None and int(chat_id) < 0
                and not viewer.is_global_admin):
            if self._membership is None:
                logger.warning("[shop] membership port missing — closed | "
                               "chat=%s", chat_id)
                return AccessSnapshot(False, viewer, "membership_unavailable")
            result = await self._membership.verify(
                user_id=int(user_id), chat_id=int(chat_id))
            if not result.verified:
                return AccessSnapshot(False, viewer,
                                      result.reason or "membership_unverified")
        return AccessSnapshot(True, viewer)


class ClaimContextPort:
    """Claim-backed slot/conflict port (SHOP-CONFLICT-MODEL-01).

    Implements the existing ``SlotPort`` contract: a live claim for a
    slot-bearing product is occupied; otherwise the legacy order-derived slot
    port remains authoritative.  Also exposes ``conflict_for`` so the offer
    carries the typed holder/replacement view.  Reads use the same
    ``SQLiteShopStore`` connection as the payment transaction; a read failure
    for a product with real claims is fail-closed.
    """

    def __init__(self, store, *, legacy: SlotPort | None = None,
                 allow_replacement: bool = False, catalog: Any = None,
                 resolver: Any = None,
                 now_fn=None) -> None:
        self._store = store
        self._legacy = legacy
        # The auction lane flips this on only when a real replacement executor
        # exists; until then a held claim blocks exactly like the legacy slot.
        self._allow_replacement = bool(allow_replacement)
        self._catalog = catalog
        self._resolver = resolver
        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))

    def _now(self, value: datetime | None = None) -> datetime:
        moment = value or self._now_fn()
        return (moment.replace(tzinfo=timezone.utc)
                if moment.tzinfo is None else moment)

    def _live(self, keys, now: datetime):
        reader = getattr(self._store, "live_claims", None)
        if not callable(reader):
            return ()
        return tuple(reader(tuple(keys), now=int(now.timestamp())))

    async def slot_state(self, *, product_key: ProductKey,
                         chat_id: int | None, now: datetime,
                         exclude_order_id: str | None = None) -> SlotState:
        moment = self._now(now)
        keys = shop_claims.slot_resource_keys(product_key, chat_id)
        if keys:
            try:
                live = [claim for claim in self._live(keys, moment)
                        if claim.holder_order_id != exclude_order_id]
            except Exception:      # noqa: BLE001 — claim read = fail closed
                logger.warning("[shop] claim slot read failed — closed",
                               exc_info=True)
                return SlotState(False, None, "claim_store_unavailable")
            if live:
                if any(int(claim.active_until) <= 0 for claim in live):
                    # A no-expiry (indefinite) holder: occupied with no end.
                    return SlotState(False, None, "claim_held")
                until = max(int(claim.active_until) for claim in live)
                return SlotState(
                    False,
                    datetime.fromtimestamp(until, tz=timezone.utc),
                    "claim_held")
        if self._legacy is not None:
            return await self._legacy.slot_state(
                product_key=product_key, chat_id=chat_id, now=now,
                exclude_order_id=exclude_order_id)
        return SlotState(True, None, "")

    async def conflict_for(self, *, product_key: ProductKey,
                           chat_id: int | None,
                           target: Mapping[str, Any] | None,
                           user_id: int, now: datetime,
                           duration_seconds: int | None = None,
                           admin: bool = False) -> (
                               shop_claims.ConflictView | None):
        moment = self._now(now)
        try:
            specs = shop_claims.static_claims(
                product_key, chat_id=chat_id, target=target,
                now=int(moment.timestamp()))
        except shop_claims.ShopClaimError:
            logger.warning("[shop] claim mapping failed — closed | product=%s",
                           getattr(product_key, "value", product_key),
                           exc_info=True)
            return shop_claims.ConflictView(
                state=shop_claims.ConflictState.BLOCKED,
                protected=True,
                protected_reason=shop_claims.REASON_PROTECTED_CLAIM)
        if not specs:
            return None
        keys = tuple(dict.fromkeys(spec.resource_key for spec in specs))
        try:
            live = self._live(keys, moment)
        except Exception:      # noqa: BLE001 — claim read = fail closed
            logger.warning("[shop] claim conflict read failed — closed",
                           exc_info=True)
            return shop_claims.ConflictView(
                state=shop_claims.ConflictState.BLOCKED,
                resource_key=keys[0] if keys else "",
                protected=True,
                protected_reason="claim_store_unavailable")
        # SHOP-AUCTION-01: the view carries the server-computed replacement
        # price so the offer/panel never invent or trust a client price.
        from services import shop_auction
        catalog = self._catalog
        if self._resolver is not None:
            try:
                catalog = await self._resolver.catalog(chat_id)
            except Exception:      # noqa: BLE001 — unreadable scope = no bid
                catalog = None
        action_key = shop_catalog.moderation_action_key(target)
        settings = shop_auction.auction_settings(catalog) \
            if catalog is not None else shop_auction.AuctionSettings(
                enabled=True,
                factor_millis=shop_auction.DEFAULT_FACTOR_MILLIS,
                products=shop_auction.DEFAULT_AUCTION_PRODUCTS)
        product = str(getattr(product_key, "value", product_key) or "")
        tier_price = None
        if catalog is not None:
            try:
                tier_price = catalog.tier_price(
                    product_key, duration_seconds, action_key=action_key)
            except Exception:      # noqa: BLE001 — unknown price: refuse bids
                tier_price = None
        eligible = bool(self._allow_replacement and (
            admin or (settings.enabled and (
                settings.applies_to(product)
                or (action_key and settings.applies_to_action(action_key))))))
        holder = next((claim for claim in live), None)
        required = None
        if eligible and holder is not None:
            required = shop_auction.required_price(
                tier_price_xtr=tier_price,
                active_bid_xtr=int(holder.bid_xtr),
                factor_millis=settings.factor_millis,
                holder_is_buyer=int(holder.holder_user_id) == int(user_id),
                admin=admin)
        return shop_claims.build_conflict_view(
            specs, live, biddable=eligible,
            required_xtr=required,
            factor_millis=(0 if admin or required == tier_price
                           else settings.factor_millis),
            tier_price_xtr=tier_price,
            now=int(moment.timestamp()))


def _order_indefinite(order) -> bool:
    """Whether this order bought a genuine no-expiry term (sold indefinite)."""
    quote = getattr(order, "quote", None)
    terms = getattr(quote, "terms", None) if quote is not None else None
    return bool(isinstance(terms, Mapping) and terms.get("indefinite"))


class StoreSlotPort:
    """Слот из durable shop_orders: активный срок = занятый слот."""

    def __init__(self, store) -> None:
        self._store = store

    async def slot_state(self, *, product_key: ProductKey,
                         chat_id: int | None, now: datetime,
                         exclude_order_id: str | None = None) -> SlotState:
        reader = getattr(self._store, "active_slot_orders", None)
        if reader is None:
            return SlotState(False, None, "slot_store_unavailable")
        # Targeted read-only projection without event/idempotency hydration;
        # off the event loop so a large shop history cannot stall intake.
        try:
            try:
                orders = await asyncio.to_thread(reader, hydrate_meta=False)
            except TypeError:
                orders = await asyncio.to_thread(reader)
        except Exception:      # noqa: BLE001 — read failure is not free slot
            return SlotState(False, None, "slot_store_unavailable")
        occupied_until: datetime | None = None
        for order in orders:
            if order.order_id == exclude_order_id or order.quote is None:
                continue
            spec = shop_catalog.PRODUCT_SPECS.get(order.product_key)
            if spec is None or spec.slot is SlotKind.NONE:
                continue
            if spec.slot is SlotKind.CHAT and order.chat_id != chat_id:
                continue
            if active_session_cancelled(order):
                # A buyer-stopped delivered session keeps its truthful
                # delivered/financial record, but its exclusive window is over:
                # cancel_active_session already released the live claims, so it
                # must not keep the chat slot occupied (especially not forever
                # for an indefinite term).
                continue
            frozen_at = order.quote.frozen_at
            if frozen_at is None:
                continue
            if frozen_at.tzinfo is None:
                frozen_at = frozen_at.replace(tzinfo=timezone.utc)
            anchor = frozen_at
            # A purchased personality term starts at confirmed activation
            # (v0.6 §2.2/§4.1 п.7), not at quote freeze; the slot must cover
            # the same real window, otherwise a second purchase could overlap
            # an active session.  `updated_at` is the payment/execution/
            # delivery transition fact for durable slot orders.
            if order.product_key is ProductKey.PERSONALITY:
                activated_at = getattr(order, "updated_at", None)
                if isinstance(activated_at, datetime):
                    if activated_at.tzinfo is None:
                        activated_at = activated_at.replace(tzinfo=timezone.utc)
                    if activated_at > anchor:
                        anchor = activated_at
            if _order_indefinite(order):
                # A live indefinite session occupies the slot with no end.  A
                # buyer-stopped session was already skipped above, so reaching
                # here means the no-expiry term is still running.
                return SlotState(False, None, "slot_occupied")
            expires_at = anchor + timedelta(
                seconds=int(order.quote.duration_seconds))
            if expires_at <= now:
                continue
            if occupied_until is None or expires_at < occupied_until:
                occupied_until = expires_at
        if occupied_until is not None:
            return SlotState(False, occupied_until, "slot_occupied")
        return SlotState(True, None, "")


class TelegramModerationStatePort:
    """Live moderation state through the existing assess_intent seam.

    It performs the same native read + durable-term folding the executor and
    pre-invoice applicability check already use; no second state source and no
    local guess.  Unknown membership/API state returns ``None`` so a
    ``free_upto`` term is never made free on uncertainty.
    """

    def __init__(self, bot, db, store=None, rule_store=None) -> None:
        self._bot = bot
        self._db = db
        self._store = store
        # Existing durable vote/rule store.  ``SQLiteShopStore`` only owns the
        # order/ledger tables and has no ``active_rules`` reader; production
        # therefore passes the same ``ShopVoteStore`` the lifecycle already
        # uses.  Tests may omit it and use the read-only DB fallback below.
        self._rule_store = rule_store

    async def remaining(self, *, chat_id: int, user_id: int,
                        capability: str, now: float,
                        exclude_order_id: str | None = None
                        ) -> RestrictionState | None:
        """Live remaining term for ONE concrete duration action.

        The state is capability-specific: a standing delete-new or a media
        restriction is never answered from the mute/ban fields (owner
        2026-12-10 §12/§13).  ``None`` always means "not established" (never
        free); an absent effect is an explicit finite ``0``.
        """
        action = str(capability or "").strip().lower()
        if action == "ban":
            action = "temp_ban"
        if action in ("mute", "temp_ban"):
            return await self._native_restriction_remaining(
                action=action, chat_id=chat_id, user_id=user_id, now=now,
                exclude_order_id=exclude_order_id)
        if action == "delete_new_messages":
            return await self._durable_restriction_remaining(
                action=action, chat_id=chat_id, user_id=user_id, now=now,
                exclude_order_id=exclude_order_id)
        if action == "media_restrict":
            return await self._media_restriction_remaining(
                action=action, chat_id=chat_id, user_id=user_id, now=now,
                exclude_order_id=exclude_order_id)
        # An unknown capability is not a ban and not "no restriction".
        return None

    async def _native_restriction_remaining(
            self, *, action: str, chat_id: int, user_id: int, now: float,
            exclude_order_id: str | None) -> RestrictionState | None:
        from services import shop_catalog as catalog
        from services import shop_moderation_intent as moderation

        native_capability = "mute" if action == "mute" else "ban"
        try:
            _decision, state, _reason = await moderation.assess_intent(
                self._bot, self._db, chat_id=int(chat_id),
                intent={"capability": native_capability,
                        "target_user_id": int(user_id)},
                now=int(now))
        except Exception:      # noqa: BLE001 — unknown is not free
            logger.warning("[shop] moderation restriction read failed | "
                           "chat=%s", chat_id, exc_info=True)
            return None
        if state is None:
            return None
        if action == "mute":
            indefinite = bool(getattr(state, "mute_indefinite", False))
            until = getattr(state, "mute_until", None)
            evidenced = bool(getattr(state, "muted", False))
        else:
            indefinite = bool(getattr(state, "ban_indefinite", False))
            until = getattr(state, "ban_until", None)
            evidenced = bool(getattr(state, "banned", False))
        if indefinite:
            return RestrictionState(indefinite=True, remaining_seconds=0,
                                    revision=-1)
        native_end = int(until) if until is not None else 0
        if not evidenced:
            native_end = 0
        reserved_end = self._reserved_end(
            action=action, chat_id=chat_id, user_id=user_id, now=now,
            exclude_order_id=exclude_order_id)
        if reserved_end is None:
            return None
        end = max(native_end, reserved_end)
        return RestrictionState(
            indefinite=False,
            remaining_seconds=max(0, end - int(now)),
            revision=int(end))

    async def _media_restriction_remaining(
            self, *, action: str, chat_id: int, user_id: int, now: float,
            exclude_order_id: str | None) -> RestrictionState | None:
        """Actual media restriction: Telegram permissions + own durable term.

        A full mute/ban already blocks media but is a *different* action; its
        term is never borrowed here.  An ordinary member's chat-default media
        permissions are not a per-user restriction.
        """
        from services import shop_moderation_intent as moderation

        try:
            state = await moderation.read_moderation_state(
                self._bot, chat_id=int(chat_id), user_id=int(user_id),
                db=self._db, now=now)
        except Exception:      # noqa: BLE001 — unknown is not free
            logger.warning("[shop] media moderation state read failed | "
                           "chat=%s", chat_id, exc_info=True)
            return None
        if state is None:
            return None
        if bool(getattr(state, "muted", False)) \
                or bool(getattr(state, "banned", False)):
            # The target is under another action's restriction; the media
            # action has no independently observable term of its own.
            return None
        permissions = dict(getattr(state, "send_permissions", {}) or {})
        if not permissions:
            return None
        native_end = 0
        native_indefinite = False
        if bool(getattr(state, "restricted", False)) and any(
                permissions.get(name) is False
                for name in MEDIA_SEND_PERMISSION_FIELDS
                if name in permissions):
            if bool(getattr(state, "restriction_indefinite", False)):
                native_indefinite = True
            else:
                native_end = int(getattr(state, "restriction_until", 0) or 0)
                if native_end <= 0:
                    # A restricted member with no provable media term is not
                    # the same as an absent restriction.
                    return None
        durable = await self._durable_restriction_remaining(
            action=action, chat_id=chat_id, user_id=user_id, now=now,
            exclude_order_id=exclude_order_id)
        if durable is None:
            # Do not invent an absence when the durable source is unknown; a
            # proven native term may still answer.
            if native_indefinite:
                return RestrictionState(True, 0, -1)
            if native_end > 0:
                return RestrictionState(
                    False, max(0, native_end - int(now)), native_end)
            return None
        if native_indefinite or durable.indefinite:
            return RestrictionState(True, 0, -1)
        end = max(native_end, int(durable.revision or 0))
        return RestrictionState(
            indefinite=False,
            remaining_seconds=max(0, end - int(now)),
            revision=int(end))

    async def _durable_restriction_remaining(
            self, *, action: str, chat_id: int, user_id: int, now: float,
            exclude_order_id: str | None) -> RestrictionState | None:
        """Active long directive / standing rule / applied effect.

        The production ``delete_new`` effect is a durable
        ``shop_moderation_rules`` row (created by the vote lifecycle), not an
        obligation effect.  A rule is therefore read from the existing store
        (``active_rules``) and the applied-effect/directive rows remain the
        source for media and for legacy/finite extensions.  ``None`` = a
        required source could not be read; no row = explicit absence (0).
        """
        import json

        from services import action_grants as grants
        from services import managed_directives as directives
        from services import moderation_interaction as interaction
        from services import obligation_effects as effects
        from services import obligation_model as obligations

        conn = self._journal_conn()
        if conn is None:
            return None
        try:
            journal_available = await effects.journal_available(conn)
        except Exception:      # noqa: BLE001 — unknown is not free
            journal_available = False
        rule_end: int | None = None
        rule_known = False
        if action == "delete_new_messages":
            rule_end, rule_known = await self._standing_rule_end(
                conn, chat_id=int(chat_id), user_id=int(user_id))
            if not rule_known:
                return None
        if not journal_available and action != "delete_new_messages":
            # A standing delete-new rule is a complete durable fact even on a
            # connection without the optional effect journal.  Any other
            # capability has no other source here.
            return None
        indefinite = False
        end = int(rule_end or 0)
        if journal_available:
            try:
                row = await effects.latest_effect(
                    conn,
                    resource_key=interaction.resource_key(
                        int(chat_id), int(user_id), action),
                    effect_kind=action,
                    states=(obligations.EFFECT_APPLIED,
                            obligations.EFFECT_UNKNOWN))
            except Exception:      # noqa: BLE001 — unknown is not free
                logger.warning("[shop] moderation journal read failed | "
                               "chat=%s | action=%s", chat_id, action,
                               exc_info=True)
                return None
            if row is not None:
                desired: Mapping[str, Any] = {}
                raw_desired = row.get("desired_json")
                if isinstance(raw_desired, str) and raw_desired.strip():
                    try:
                        parsed = json.loads(raw_desired)
                    except (TypeError, ValueError):
                        parsed = None
                    if isinstance(parsed, Mapping):
                        desired = parsed
                elif isinstance(raw_desired, Mapping):
                    desired = raw_desired
                indefinite = bool(desired.get("indefinite"))
                expected = row.get("expected_until")
                if expected is None:
                    expected = desired.get("expected_until")
                if expected is None:
                    expected = desired.get("logical_end")
                if expected is not None:
                    try:
                        end = max(end, int(expected))
                    except (TypeError, ValueError):
                        return None
                elif not indefinite:
                    # An applied effect without any end cannot prove absence.
                    return None
        if self._db is not None:
            try:
                rows = await directives.list_directives(
                    self._db,
                    scope_key=grants.scope_key_for(int(chat_id)),
                    states=(directives.STATE_ACTIVE,))
            except Exception:      # noqa: BLE001 — no proof = keep effect
                rows = ()
            for directive in rows or ():
                targets = (directive.targets
                           if isinstance(directive.targets, Mapping) else {})
                if str(targets.get("capability") or "") != action:
                    continue
                try:
                    target_user = int(targets.get("target_user_id") or 0)
                except (TypeError, ValueError):
                    continue
                if target_user != int(user_id):
                    continue
                if bool(getattr(directive, "indefinite", False)):
                    indefinite = True
                directive_end = getattr(directive, "expires_at", None)
                if directive_end is None:
                    directive_end = targets.get("logical_end")
                if directive_end is not None:
                    try:
                        end = max(end, int(directive_end))
                    except (TypeError, ValueError):
                        return None
        if indefinite:
            return RestrictionState(indefinite=True, remaining_seconds=0,
                                    revision=-1)
        reserved_end = self._reserved_end(
            action=action, chat_id=chat_id, user_id=user_id, now=now,
            exclude_order_id=exclude_order_id)
        if reserved_end is None:
            return None
        end = max(end, reserved_end)
        return RestrictionState(
            indefinite=False,
            remaining_seconds=max(0, end - int(now)),
            revision=int(end))

    async def _standing_rule_end(self, conn, *, chat_id: int,
                                 user_id: int) -> tuple[int, bool]:
        """(active rule end, source-known) for one standing delete-new rule.

        Uses the existing ``ShopVoteStore.active_rules`` reader when wired;
        the read-only fallback queries the same canonical table on the
        already-open connection (no second store/registry).  ``False`` means
        the source could not be read, never "no rule".
        """
        reader = getattr(self._rule_store, "active_rules", None)
        rules = None
        if callable(reader):
            try:
                rules = reader(int(chat_id), int(user_id))
            except Exception:      # noqa: BLE001 — unknown is not free
                logger.warning("[shop] moderation rule read failed | "
                               "chat=%s | target=%s", chat_id, user_id,
                               exc_info=True)
                return 0, False
        else:
            try:
                from services import shop_votes as shop_votes_mod
                cursor = await conn.execute(
                    "SELECT expires_at FROM shop_moderation_rules "
                    "WHERE chat_id=? AND target_user_id=? AND state=?",
                    (int(chat_id), int(user_id),
                     shop_votes_mod.RULE_ACTIVE))
                rows = await cursor.fetchall()
            except Exception:      # noqa: BLE001 — unknown is not free
                logger.warning("[shop] moderation rule read failed | "
                               "chat=%s | target=%s", chat_id, user_id,
                               exc_info=True)
                return 0, False
            ends: list[int] = []
            for row in rows or ():
                try:
                    value = row["expires_at"] if hasattr(row, "keys") \
                        else row[0]
                    ends.append(int(value or 0))
                except (TypeError, ValueError, KeyError, IndexError):
                    return 0, False
            return (max(ends) if ends else 0), True
        ends = []
        for rule in rules or ():
            try:
                ends.append(int(getattr(rule, "expires_at", 0) or 0))
            except (TypeError, ValueError):
                return 0, False
        return (max(ends) if ends else 0), True

    def _journal_conn(self):
        db = self._db
        if db is None:
            return None
        conn = getattr(db, "db", None)
        if conn is None and hasattr(db, "execute"):
            conn = db
        return conn if hasattr(conn, "execute") else None

    def _reserved_end(self, *, action: str, chat_id: int, user_id: int,
                      now: float, exclude_order_id: str | None) -> int | None:
        if self._store is None:
            return 0
        from services import shop_catalog as catalog

        try:
            return int(self._store.moderation_reserved_until(
                catalog.moderation_pricing_resource_key(
                    int(chat_id), int(user_id), action),
                now=int(now),
                exclude_order_id=exclude_order_id) or 0)
        except Exception:      # noqa: BLE001 — unknown is not free
            logger.warning("[shop] moderation reservation read failed | "
                           "chat=%s", chat_id, exc_info=True)
            return None


class BotVotePort:
    """Нативный опрос возможен только при реальном праве ``can_send_polls``.

    Это проверка фактической возможности транспорта, а не «в группе всегда
    можно»: групповой чат без ``send_poll``/без права бота на опросы даёт
    ``vote_unavailable``. Права и допустимость конкретного опроса по-прежнему
    проверяет исполнитель moderation/vote. Любая ошибка Telegram API —
    fail-closed.
    """

    def __init__(self, bot) -> None:
        self._bot = bot
        self._bot_id: int | None = None

    async def _ensure_bot_id(self) -> int | None:
        if self._bot_id:
            return self._bot_id
        user = getattr(self._bot, "user", None)
        try:
            value = int(getattr(user, "id", 0) or 0)
        except (TypeError, ValueError):
            value = 0
        if not value:
            try:
                me = await self._bot.get_me()
                value = int(getattr(me, "id", 0) or 0)
            except Exception:      # noqa: BLE001 — неизвестный бот = отказ
                logger.warning("[shop] vote port cannot resolve bot id",
                               exc_info=True)
                return None
        self._bot_id = value or None
        return self._bot_id

    async def available(self, chat_id: int | None) -> bool | None:
        if chat_id is None or int(chat_id) >= 0:
            return False
        if not callable(getattr(self._bot, "send_poll", None)):
            return False
        try:
            bot_id = await self._ensure_bot_id()
            if not bot_id:
                return None
            member = await self._bot.get_chat_member(
                chat_id=int(chat_id), user_id=bot_id)
        except Exception:      # noqa: BLE001 — неизвестно, не «нет права»
            logger.warning("[shop] vote availability check failed - unknown",
                           exc_info=True)
            return None
        if member is None:
            return None
        status = member_status(member)
        chat_permissions = None
        permissions_known = False
        if status == "member":
            # A regular member has no per-member poll flag; the chat default
            # ChatPermissions is the only real source.  A failed read is
            # unknown, never a denial.
            try:
                chat = await self._bot.get_chat(chat_id=int(chat_id))
            except Exception:      # noqa: BLE001 — unknown, not "denied"
                logger.warning("[shop] vote chat permissions unavailable",
                               exc_info=True)
                return None
            chat_permissions = getattr(chat, "permissions", None)
            permissions_known = True
        rights = bot_member_rights(
            member, chat_permissions=chat_permissions,
            chat_permissions_known=permissions_known)
        if not rights.get("rights_known", False):
            return None
        return bool(rights.get("can_send_polls"))


class GrantsModuleGate:
    """Модуль магазина работает только при доступном grants-контуре."""

    def __init__(self, grants) -> None:
        self._grants = grants

    async def enabled(self, chat_id: int | None) -> bool:
        del chat_id
        return bool(getattr(self._grants, "available", False))


__all__ = [
    "AccessPort",
    "AccessSnapshot",
    "BotVotePort",
    "ClaimContextPort",
    "EffectAvailabilityPort",
    "GrantsModuleGate",
    "MembershipPort",
    "MembershipResult",
    "ModerationStatePort",
    "ModuleGatePort",
    "RolesAccessPort",
    "ShopContextProvider",
    "TelegramMembershipPort",
    "SlotPort",
    "SlotState",
    "StoreSlotPort",
    "VotePort",
]
