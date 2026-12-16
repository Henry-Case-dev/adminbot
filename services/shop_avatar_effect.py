"""EPIC-LIVING-PERSONALITY §8.2-8.3 — avatar purchase, execution and restore.

The avatar product changes the bot profile photo globally.  This slice builds
the real user path on top of the existing shop core:

* preview captures the source image (sent / reply / allowed context), the
  current baseline photo and a frozen quote; the buyer sees the image, the
  duration, the global scope warning and the price before paying;
* confirmation uses the existing ``ShopPaymentService`` checkout (Stars
  invoice, 0 Stars or verified admin free run) and the existing Action
  Grants / managed-action queue; no second payment or grant path exists;
* the effect is registered through ``services.shop_execution.register_effect``
  for ``ProductKey.AVATAR`` and runs in the existing
  ``ShopOrderExecuteWorker``;
* the profile update is idempotent and reconciled against the actual profile
  photo, and the baseline is restored by the existing shop maintenance cycle
  after the paid window ends (no second scheduler).

Avatar is intentionally **not** a collective-vote product: §8.1 declares a
separate global slot, while the collective vote belongs to
``ProductKey.PERSONALITY_VOTE``.  The avatar contract therefore never asks for
a vote; it still requires a valid grant, executor and baseline.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Mapping

from services import action_runtime as action_refs
from services import shop_catalog
from services.shop_avatar import (
    AVATAR_BASELINE_KIND,
    AVATAR_SOURCE_KIND,
    ACTIVE_STATUSES,
    TERMINAL_STATUSES,
    AvatarAssetStore,
    AvatarImageInvalid,
    AvatarProfileError,
    AvatarProfilePort,
    AvatarSession,
    AvatarSessionConflict,
    AvatarSessionExists,
    AvatarSessionStatus,
    AvatarSessionMissing,
    AvatarStore,
    ProfilePhoto,
    duration_label,
    price_label,
    scope_warning,
    status_text,
    validate_avatar_image,
)
from services.shop_catalog import (
    AuthorizationSource,
    OfferContext,
    ProductKey,
    ViewerContext,
)
from services.shop_execution import (
    CHECKPOINT_EFFECT_PRODUCED_PREFIX,
    ShopEffectFailed,
)
from services.shop_orders import (
    Order,
    OrderService,
    OrderStatus,
    invoice_sent,
)
from services.shop_service import (
    PaymentHandlingResult,
    PurchaseResult,
    ShopPaymentService,
)

logger = logging.getLogger(__name__)

AVATAR_EFFECT_REF_PREFIX = "avatar:"
AVATAR_PREVIEW_TTL_SECONDS = 15 * 60
AVATAR_SWEEP_BATCH = 5
# Abandoned previews/checkouts release the single global avatar slot and
# delete their source/baseline files on the same maintenance cycle.
AVATAR_ASSET_RETENTION_SECONDS = AVATAR_PREVIEW_TTL_SECONDS

#: R17-safe reasons; the user-facing text never shows these codes.
SOURCE_MISSING = "source_missing"
SOURCE_INVALID = "source_invalid"
BASELINE_MISSING = "baseline_missing"
SESSION_MISSING = "session_missing"
SESSION_TERMINAL = "session_terminal"
PAYMENT_REQUIRED = "payment_required"
ORDER_NOT_EXECUTING = "order_not_executing"
PROFILE_CONFLICT = "profile_conflict"
PROFILE_UPDATE_FAILED = "profile_update_failed"
OUTCOME_UNKNOWN = "outcome_unknown"
CHECKPOINT_UNWRITABLE = "checkpoint_unwritable"
WRONG_PRODUCT = "wrong_product"
ADMIN_REQUIRED = "admin_required"
MEMBERSHIP_REQUIRED = "membership_required"
NOT_FREE = "not_free"
PREVIEW_EXPIRED = "preview_expired"


class AvatarPurchaseError(Exception):
    """Typed, user-safe purchase refusal (reason code only)."""

    def __init__(self, reason: str, *, message: str = "") -> None:
        super().__init__(reason)
        self.reason = str(reason or "avatar_purchase_failed")[:96]
        self.message = message or self.reason


class AvatarSourceMissing(AvatarPurchaseError):
    def __init__(self) -> None:
        super().__init__(SOURCE_MISSING, message="Нужна фотография для аватара.")


class AvatarMembershipDenied(AvatarPurchaseError):
    def __init__(self, reason: str = MEMBERSHIP_REQUIRED) -> None:
        super().__init__(reason, message="Покупка доступна участникам этого чата.")


class AvatarAdminRequired(AvatarPurchaseError):
    def __init__(self) -> None:
        super().__init__(ADMIN_REQUIRED,
                         message="Бесплатный запуск доступен администратору.")


class AvatarNotFree(AvatarPurchaseError):
    def __init__(self) -> None:
        super().__init__(NOT_FREE, message="Этот товар не бесплатный.")


class AvatarBaselineUnavailable(AvatarPurchaseError):
    def __init__(self) -> None:
        super().__init__(
            BASELINE_MISSING,
            message=("Сейчас не удаётся сохранить исходный аватар для "
                     "восстановления. Покупка временно недоступна."))


@dataclass(frozen=True)
class AvatarSource:
    """Image chosen for the avatar (bytes already resolved server-side)."""

    content: bytes
    mime: str = ""
    origin: str = "sent"          # sent | reply | context | generated
    message_id: int | None = None
    asset_id: str = ""

    @classmethod
    def from_asset(cls, asset_id: str, content: bytes, *, mime: str = "",
                   chat_id: int | None = None) -> "AvatarSource":
        return cls(content=bytes(content), mime=mime, origin="context",
                   asset_id=str(asset_id), message_id=None)


@dataclass(frozen=True)
class AvatarPreview:
    order: Order
    session: AvatarSession
    source_content: bytes
    source_mime: str
    source_origin: str
    duration_seconds: int
    price_text: str
    confirm_label: str
    scope_text: str = ""

    @property
    def order_id(self) -> str:
        return self.order.order_id

    def caption(self) -> str:
        term = duration_label(self.duration_seconds).rstrip(".")
        lines = [
            "👤 Сменить аватар",
            "",
            f"Срок: {term}.",
            f"Стоимость: {self.price_text}.",
            self.scope_text or scope_warning(),
            "",
            "После окончания срока вернётся прежний аватар.",
        ]
        if self.source_origin == "context":
            lines.insert(2, "Изображение взято из контекста чата.")
        return "\n".join(lines)


@dataclass(frozen=True)
class AvatarConfirmResult:
    kind: str                     # invoice | free | already_started | denied | expired
    order: Order | None
    session: AvatarSession | None
    text: str
    invoice: Any = None
    free_result: PaymentHandlingResult | None = None


def avatar_effect_ref(order_id: str) -> str:
    return f"{AVATAR_EFFECT_REF_PREFIX}{order_id}"


def _free_avatar_order(order) -> bool:
    """The accepted avatar order's real payable amount is zero."""
    quote = getattr(order, "quote", None)
    if quote is None:
        return False
    try:
        return int(getattr(quote, "actual_price_xtr", 1) or 0) == 0
    except (TypeError, ValueError):
        return False


def avatar_user_error(reason: str, *, paid: bool = True) -> str:
    """Human-facing executor error; never a raw reason code."""
    text = {
        SOURCE_MISSING: "Не удалось изменить аватар: изображение не получено.",
        SOURCE_INVALID: ("Не удалось изменить аватар: изображение не подходит. "
                         "Нужен файл PNG или JPEG."),
        BASELINE_MISSING: ("Не удалось изменить аватар: прежний аватар "
                           "недоступен для восстановления."),
        PROFILE_UPDATE_FAILED: "Не удалось изменить аватар.",
        PROFILE_CONFLICT: ("Аватар уже изменился другим способом; "
                           "я не стал его перезаписывать."),
    }.get(str(reason or ""), "Не удалось изменить аватар.")
    if paid and reason in (SOURCE_MISSING, SOURCE_INVALID, BASELINE_MISSING,
                           PROFILE_UPDATE_FAILED):
        text += " Звёзды вернутся."
    return text


def _target_map(quote) -> dict:
    """Read the shared quote typed-target payload (preferred + aliases).

    The commercial quote passthrough is expected to preserve the avatar
    image under ``terms["target"]``.  Legacy/product-specific aliases are
    accepted so a panel/reply image is never lost before the executor.
    """
    terms = getattr(quote, "terms", None)
    if not isinstance(terms, dict):
        return {}
    for key in ("target", "avatar", "payload", "params"):
        value = terms.get(key)
        if isinstance(value, dict) and value:
            # ``params`` used by grants may wrap the typed target once more.
            nested = value.get("target") if key == "params" else None
            return dict(nested) if isinstance(nested, dict) and nested \
                else dict(value)
    return {}


async def _source_from_target(target: dict, *, bot, assets,
                              chat_id: int | None) -> AvatarSource | None:
    """Resolve a MediaRef/file_id/asset_id without asking the user for ids."""
    if not isinstance(target, dict) or not target:
        return None
    origin = str(target.get("origin") or "").strip()[:24]
    message_id = target.get("message_id")
    if not (isinstance(message_id, int) and not isinstance(message_id, bool)):
        message_id = None

    ref_raw = target.get("media_ref")
    if isinstance(ref_raw, dict) or hasattr(ref_raw, "as_dict"):
        ref = action_refs.ref_from_dict(
            ref_raw.as_dict() if hasattr(ref_raw, "as_dict") else ref_raw)
        if ref is not None and ref.ref_id:
            blob = assets.load(ref.ref_id)
            if blob is None:
                try:
                    from services import image_generation as _image
                    artifact = _image.load_artifact_bytes(
                        ref.ref_id, chat_id=chat_id)
                    blob = artifact.content if artifact is not None else None
                except Exception:      # noqa: BLE001
                    blob = None
            if blob:
                return AvatarSource(
                    content=blob, origin=origin or ref.origin or "context",
                    message_id=message_id, asset_id=ref.ref_id)

    asset_id = str(target.get("asset_id") or "").strip()
    if asset_id:
        blob = assets.load(asset_id)
        if blob is None:
            try:
                from services import image_generation as _image
                artifact = _image.load_artifact_bytes(
                    asset_id, chat_id=chat_id)
                blob = artifact.content if artifact is not None else None
            except Exception:      # noqa: BLE001
                blob = None
        if blob:
            return AvatarSource(content=blob, origin=origin or "context",
                                message_id=message_id, asset_id=asset_id)

    file_id = str(target.get("file_id") or "").strip()
    if file_id and bot is not None:
        try:
            stream = await bot.download(file_id)
            content = (stream.getvalue() if hasattr(stream, "getvalue")
                       else bytes(stream.read()))
        except Exception:      # noqa: BLE001 - transport failure is honest
            logger.warning("[avatar] target file download failed | order scope",
                           exc_info=False)
            return None
        if content:
            return AvatarSource(content=content, origin=origin or "sent",
                                message_id=message_id)
    return None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(value: datetime | None) -> float:
    moment = value or _utc_now()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return float(moment.timestamp())


def _photo_id(photo: ProfilePhoto | None) -> str:
    return str(getattr(photo, "file_unique_id", "") or "")


async def source_from_message(bot, message) -> AvatarSource:
    """Resolve a sent or reply image without asking for file_id/URL/message id."""
    reply = getattr(message, "reply_to_message", None)
    candidates: list[tuple[Any, str, Any]] = []
    for owner, origin in ((reply, "reply"), (message, "sent")):
        if owner is None:
            continue
        photo = getattr(owner, "photo", None)
        if photo:
            candidates.append((photo[-1], origin, owner))
            continue
        document = getattr(owner, "document", None)
        if document is not None:
            candidates.append((document, origin, owner))
    if not candidates:
        raise AvatarSourceMissing()
    item, origin, owner = candidates[0]
    file_id = str(getattr(item, "file_id", "") or "")
    if not file_id:
        raise AvatarSourceMissing()
    try:
        stream = await bot.download(file_id)
    except Exception as exc:      # noqa: BLE001 - transport failure is honest
        logger.warning("[avatar] source download failed | origin=%s", origin,
                       exc_info=False)
        raise AvatarSourceMissing() from exc
    content = (stream.getvalue() if hasattr(stream, "getvalue")
               else bytes(stream.read()))
    declared = str(getattr(item, "mime", "") or "")
    mime = validate_avatar_image(content, mime=declared)
    message_id = getattr(owner, "message_id", None)
    return AvatarSource(content=content, mime=mime, origin=origin,
                        message_id=(int(message_id)
                                    if isinstance(message_id, int) else None))


def _replacement_terms(quote) -> dict:
    """Frozen ``terms["replace"]`` for this quote (SHOP-AUCTION-01)."""
    terms = quote.terms if quote is not None and isinstance(
        quote.terms, Mapping) else {}
    replace = terms.get("replace")
    return dict(replace) if isinstance(replace, Mapping) else {}


def _quote_displaces_avatar(quote) -> bool:
    replace = _replacement_terms(quote)
    return str(replace.get("resource_key") or "") == "avatar.photo:global"


async def _inherited_baseline(*, store, assets, db, order, quote,
                              chat_id: int | None):
    """Copy the displaced session's *true* baseline, never the temp avatar.

    Owner §20: a displaced temporary avatar is not a new base.  If the old
    baseline bytes are gone the new session is created with an empty baseline
    and its expiry goes to ``RESTORE_ATTENTION(baseline_missing)`` — it never
    restores the displaced purchase.
    """
    replace = _replacement_terms(quote)
    displaced_order_id = str(replace.get("holder_order_id") or "")
    if not displaced_order_id:
        return None
    displaced = await store.get(displaced_order_id)
    if displaced is None or not displaced.baseline_asset_id:
        return ("missing", displaced_order_id)
    content = assets.load(displaced.baseline_asset_id)
    if not content:
        return ("missing", displaced_order_id)
    try:
        mime = validate_avatar_image(content)
    except AvatarImageInvalid:
        return ("missing", displaced_order_id)
    asset = await assets.save(
        db, chat_id=chat_id, content=content, mime=mime,
        kind=AVATAR_BASELINE_KIND, key=order.order_id)
    return ({"asset_id": asset.asset_id,
             "file_unique_id": str(displaced.baseline_file_unique_id or "")},
            displaced_order_id)


async def build_session_from_quote(*, order, quote, store, assets, profile,
                                   bot, db) -> AvatarSession:
    """Create the durable avatar session from the frozen quote target.

    Used by the shared panel/reply checkout before payment (preflight) and by
    the executor as a restart/legacy fallback.  The image is resolved only
    from server-side references; the user never pastes an id.

    SHOP-AUCTION-01: when the quote is a replacement of ``avatar.photo:global``
    the baseline is inherited from the displaced session (owner §20) and the
    session occupies a per-order slot key so the still-active displaced row is
    not terminated merely because the form was opened (owner §18).
    """
    existing = await store.get(order.order_id)
    if existing is not None:
        return existing
    target = _target_map(quote)
    source = await _source_from_target(
        target, bot=bot, assets=assets,
        chat_id=order.origin_chat_id or order.chat_id)
    paid = bool(quote.authorization_source is AuthorizationSource.STARS)
    if source is None:
        raise AvatarPurchaseError(
            SOURCE_MISSING, message=avatar_user_error(SOURCE_MISSING,
                                                      paid=paid))
    try:
        mime = validate_avatar_image(source.content, mime=source.mime)
    except AvatarImageInvalid as exc:
        raise AvatarPurchaseError(
            SOURCE_INVALID, message=avatar_user_error(SOURCE_INVALID,
                                                      paid=paid)) from exc
    replacement = _quote_displaces_avatar(quote)
    chat_id = order.origin_chat_id or order.chat_id
    baseline_asset_id = ""
    baseline_file_unique_id = ""
    if replacement:
        inherited, _old = await _inherited_baseline(
            store=store, assets=assets, db=db, order=order, quote=quote,
            chat_id=chat_id)
        if isinstance(inherited, dict):
            baseline_asset_id = str(inherited.get("asset_id") or "")
            baseline_file_unique_id = str(
                inherited.get("file_unique_id") or "")
    else:
        try:
            baseline = await profile.current_photo(with_bytes=True)
        except AvatarProfileError as exc:
            raise AvatarPurchaseError(
                BASELINE_MISSING, message=avatar_user_error(
                    BASELINE_MISSING, paid=paid)) from exc
        if baseline is None or not baseline.content:
            raise AvatarPurchaseError(
                BASELINE_MISSING, message=avatar_user_error(
                    BASELINE_MISSING, paid=paid))
        try:
            baseline_mime = validate_avatar_image(
                baseline.content, mime=baseline.mime or "image/jpeg")
        except AvatarImageInvalid as exc:
            raise AvatarPurchaseError(
                BASELINE_MISSING, message=avatar_user_error(
                    BASELINE_MISSING, paid=paid)) from exc
        baseline_asset = await assets.save(
            db, chat_id=chat_id, content=baseline.content,
            mime=baseline_mime, kind=AVATAR_BASELINE_KIND,
            key=order.order_id)
        baseline_asset_id = baseline_asset.asset_id
        baseline_file_unique_id = str(baseline.file_unique_id or "")
    source_asset = await assets.save(
        db, chat_id=chat_id, content=source.content, mime=mime,
        kind=AVATAR_SOURCE_KIND, key=order.order_id)
    ref = action_refs.MediaRef(
        ref_id=source_asset.asset_id, chat_scope=chat_id,
        origin=source.origin, producer="shop_avatar",
        sha256=source_asset.sha256)
    now_ts = _timestamp(_utc_now())
    session = AvatarSession(
        order_id=order.order_id,
        buyer_user_id=int(order.buyer_user_id),
        chat_id=chat_id,
        status=AvatarSessionStatus.PREVIEWED,
        purchase_mode="user",
        slot_key=(f"replace:{order.order_id}" if replacement else "global"),
        source_asset_id=source_asset.asset_id,
        source_sha256=source_asset.sha256,
        source_mime=mime,
        source_origin=source.origin,
        source_ref_json=json.dumps(ref.as_dict(), ensure_ascii=False,
                                   sort_keys=True),
        source_message_id=source.message_id,
        baseline_asset_id=baseline_asset_id,
        baseline_file_unique_id=baseline_file_unique_id,
        duration_seconds=int(quote.duration_seconds or 0),
        revision=1,
        created_at=now_ts, updated_at=now_ts)
    try:
        await store.create(session)
    except AvatarSessionExists as exc:
        existing = await store.get(order.order_id)
        assets.delete(source_asset.asset_id)
        if baseline_asset_id:
            assets.delete(baseline_asset_id)
        if existing is not None:
            return existing
        raise AvatarPurchaseError(
            "slot_occupied",
            message="Сначала завершится текущее изменение аватара.") from exc
    return session


class AvatarPurchaseService:
    """Preview + confirmation over the existing ``ShopPaymentService``."""

    def __init__(self, *, shop: ShopPaymentService, store: AvatarStore,
                 assets: AvatarAssetStore, profile: AvatarProfilePort,
                 membership_port=None, db=None,
                 preview_ttl_seconds: float = AVATAR_PREVIEW_TTL_SECONDS,
                 now_fn=None) -> None:
        self.shop = shop
        self.store = store
        self.assets = assets
        self.profile = profile
        self.membership_port = membership_port
        self.db = db
        self.preview_ttl_seconds = max(60.0, float(preview_ttl_seconds))
        self._now_fn = now_fn or _utc_now

    # --- helpers --------------------------------------------------------
    def _now(self, value: datetime | None = None) -> datetime:
        moment = value or self._now_fn()
        return (moment.replace(tzinfo=timezone.utc)
                if moment.tzinfo is None else moment)

    async def _membership(self, user_id: int, chat_id: int | None) -> None:
        if chat_id is None or int(chat_id) >= 0:
            return
        port = self.membership_port
        if port is None:
            return
        try:
            result = await port.verify(user_id=int(user_id), chat_id=int(chat_id))
        except Exception as exc:      # noqa: BLE001 - fail closed
            raise AvatarMembershipDenied("membership_unavailable") from exc
        if not getattr(result, "verified", False):
            raise AvatarMembershipDenied(
                str(getattr(result, "reason", "") or MEMBERSHIP_REQUIRED))

    async def _context(self, *, user_id: int, chat_id: int | None,
                       duration_seconds: int | None,
                       mode: str) -> OfferContext:
        provider = self.shop.context_provider
        if provider is None or not hasattr(provider, "context_for_offer"):
            from services.shop_service import PaymentConfigError
            raise PaymentConfigError(
                "real offer context is not configured; avatar checkout is closed")
        context = await provider.context_for_offer(
            ProductKey.AVATAR, user_id=int(user_id), chat_id=chat_id,
            duration_seconds=duration_seconds)
        if mode == "admin":
            context = replace(
                context,
                viewer=ViewerContext(user_id=int(user_id),
                                     is_global_admin=True,
                                     global_admin_acl=True,
                                     admin_run=True),
                executor_available=bool(
                    getattr(context, "executor_available", True)))
        return context

    async def _save_assets(self, *, source: AvatarSource, baseline: ProfilePhoto,
                           order_key: str, chat_id: int | None) -> tuple:
        source_asset = await self.assets.save(
            self.db, chat_id=chat_id, content=source.content,
            mime=source.mime, kind=AVATAR_SOURCE_KIND, key=order_key)
        try:
            baseline_asset = await self.assets.save(
                self.db, chat_id=chat_id, content=baseline.content,
                mime=baseline.mime or "image/jpeg",
                kind=AVATAR_BASELINE_KIND, key=order_key)
        except Exception:
            self.assets.delete(source_asset.asset_id)
            raise
        return source_asset, baseline_asset

    async def _cleanup_assets(self, session: AvatarSession) -> None:
        self.assets.delete(session.source_asset_id)
        self.assets.delete(session.baseline_asset_id)

    async def validate_target(self, *, product_key=None, target=None,
                              chat_id: int | None = None) -> None:
        """Resolve an avatar target before a draft/quote exists.

        The web boundary has no trusted client media. Apply the exact same
        server-side resolution rule as ``preflight_order`` (chat file_id via
        the bot, uploaded asset_id/media_ref via the asset store) so an
        arbitrary id cannot open a checkout. No baseline/session is created
        here; the post-quote preflight still does the full availability work.
        """
        if product_key is not None:
            key_value = getattr(product_key, "value", product_key)
            if key_value != ProductKey.AVATAR.value:
                return
        payload = dict(target) if isinstance(target, Mapping) else {}
        source = await _source_from_target(
            payload, bot=self.shop.bot, assets=self.assets, chat_id=chat_id)
        if source is None:
            raise AvatarSourceMissing()
        try:
            validate_avatar_image(source.content, mime=source.mime)
        except AvatarImageInvalid as exc:
            raise AvatarPurchaseError(
                SOURCE_INVALID,
                message=avatar_user_error(SOURCE_INVALID, paid=True)) from exc

    async def preflight_order(self, order, context=None) -> None:
        """Server-side image + baseline check before any payment.

        Called by ``ShopPaymentService`` for avatar checkout (generic panel /
        web path).  A missing/invalid image or baseline aborts before an
        invoice is created; the direct ``AvatarPurchaseService`` path already
        has a session and this is idempotent.
        """
        if order.product_key is not ProductKey.AVATAR:
            return
        quote = order.quote
        if quote is None:
            raise AvatarPurchaseError(
                "quote_required",
                message="Не удалось подготовить аватар: нет предложения.")
        existing = await self.store.get(order.order_id)
        if existing is not None:
            if existing.status in (AvatarSessionStatus.CANCELLED,
                                   AvatarSessionStatus.FAILED,
                                   AvatarSessionStatus.RESTORED,
                                   AvatarSessionStatus.RESTORE_CONFLICT,
                                   AvatarSessionStatus.SUPERSEDED):
                raise AvatarPurchaseError(
                    "session_terminal",
                    message="Оформление аватара больше недействительно.")
            return
        await build_session_from_quote(
            order=order, quote=quote, store=self.store, assets=self.assets,
            profile=self.profile, bot=self.shop.bot, db=self.db)

    async def abandon_checkout(self, order_id: str, *,
                               reason: str = "checkout_failed") -> bool:
        """Release the avatar slot after an unconfirmed checkout failure.

        A preview that never produced a payable invoice or a confirmed free
        authorization must not keep the single global avatar slot occupied:
        the unique open-session index would answer ``slot_occupied`` for up to
        the retention window and the buyer's retry would look like «аватар
        уже меняется». The source/baseline files go with the session.

        A real payment, the durable invoice-sent marker or an already
        authorized/applied session is never abandoned here. Returns True when
        this call actually cancelled the session: the attempt then can never
        be resumed on the same order id.
        """
        session = await self.store.get(str(order_id))
        if session is None:
            return False
        if session.status in TERMINAL_STATUSES \
                or session.status in ACTIVE_STATUSES:
            return False
        if session.status not in (AvatarSessionStatus.PREVIEWED,
                                  AvatarSessionStatus.CHECKOUT):
            return False
        try:
            order = self.shop.orders.store.get(str(order_id))
        except Exception:      # noqa: BLE001 - cleanup is best-effort
            order = None
        if order is not None and (
                order.payment is not None or invoice_sent(order)
                or order.status in (
                    OrderStatus.AUTHORIZED_UNPAID, OrderStatus.PAID,
                    OrderStatus.EXECUTING, OrderStatus.DELIVERED,
                    OrderStatus.REFUNDED)):
            return False
        fresh = await self._mark(
            session, status=AvatarSessionStatus.CANCELLED,
            detail=reason, last_error=reason)
        await self._cleanup_assets(fresh)
        return True

    async def _mark(self, session: AvatarSession, *, status: str,
                    detail: str = "", **fields) -> AvatarSession:
        changes = {"status": status, "updated_at": time.time()}
        changes.update(fields)
        try:
            fresh = await self.store.update(
                session.order_id, expected_revision=session.revision,
                changes=changes)
        except (AvatarSessionConflict, AvatarSessionMissing):
            fresh = await self.store.get(session.order_id) or session
        try:
            await self.store.append_event(session.order_id, status, detail)
        except Exception:      # noqa: BLE001 - audit must not block state
            logger.warning("[avatar] event write failed | order=%s | event=%s",
                           session.order_id, status)
        return fresh

    # --- preview --------------------------------------------------------
    async def prepare(self, *, source: AvatarSource, user_id: int,
                      chat_id: int | None,
                      duration_seconds: int | None = None,
                      mode: str = "user",
                      now: datetime | None = None) -> AvatarPreview:
        """Validate image + baseline and freeze a quote. No money moves yet."""
        moment = self._now(now)
        mode = str(mode or "user").strip().lower()
        if mode not in ("user", "admin", "free"):
            raise AvatarPurchaseError("invalid_purchase_mode")
        spec = self.shop.catalog.get_spec(ProductKey.AVATAR)
        orders = self.shop.orders
        catalog = await self.shop.catalog_for(chat_id)
        if mode == "admin":
            if not await self.shop.grants.is_global_admin(int(user_id), chat_id):
                raise AvatarAdminRequired()
        await self._membership(int(user_id), chat_id)
        source_mime = validate_avatar_image(source.content, mime=source.mime)
        context = await self._context(
            user_id=int(user_id), chat_id=chat_id,
            duration_seconds=duration_seconds, mode=mode)
        offer = catalog.evaluate(
            spec.key, context, duration_seconds=duration_seconds)
        if not offer.can_purchase:
            raise shop_catalog.OfferUnavailable(spec.key.value, offer.reasons)
        if mode == "free" and int(offer.price_xtr or 0) > 0:
            raise AvatarNotFree()
        if mode == "admin" and (context.viewer is None
                                or not context.viewer.has_global_bypass):
            raise AvatarAdminRequired()

        from services import shop_claims as _claims
        conflict = getattr(context, "conflict", None)
        replacing = bool(
            conflict is not None
            and conflict.state is _claims.ConflictState.EXCLUSIVE
            and conflict.biddable and conflict.resource_key == "avatar.photo:global"
            and conflict.holder_order_id)
        baseline = None
        inherited: dict | None = None
        if replacing:
            import types as _types
            inherited, _old = await _inherited_baseline(
                store=self.store, assets=self.assets, db=self.db,
                order=_types.SimpleNamespace(order_id="pending"),
                quote=_types.SimpleNamespace(terms={
                    "replace": _claims.replacement_terms(conflict)}),
                chat_id=chat_id)
            if not isinstance(inherited, dict):
                inherited = {"asset_id": "", "file_unique_id": ""}
        else:
            baseline = await self.profile.current_photo(with_bytes=True)
            if baseline is None or not baseline.content:
                raise AvatarBaselineUnavailable()
            baseline_mime = validate_avatar_image(
                baseline.content, mime=baseline.mime or "image/jpeg")

        draft = await asyncio.to_thread(
            orders.create_draft,
            buyer_user_id=int(user_id), product_key=spec.key,
            chat_id=chat_id, now=moment)
        source_asset = baseline_asset = None
        created_session = None
        try:
            source_asset = await self.assets.save(
                self.db, chat_id=chat_id, content=source.content,
                mime=source_mime, kind=AVATAR_SOURCE_KIND,
                key=draft.order_id)
            if replacing:
                inherited, _old = await _inherited_baseline(
                    store=self.store, assets=self.assets, db=self.db,
                    order=_types.SimpleNamespace(order_id=draft.order_id),
                    quote=_types.SimpleNamespace(terms={
                        "replace": _claims.replacement_terms(conflict)}),
                    chat_id=chat_id)
                baseline_asset_id = (str(inherited.get("asset_id") or "")
                                     if isinstance(inherited, dict) else "")
                baseline_file_unique_id = (
                    str(inherited.get("file_unique_id") or "")
                    if isinstance(inherited, dict) else "")
            else:
                baseline_asset = await self.assets.save(
                    self.db, chat_id=chat_id, content=baseline.content,
                    mime=baseline_mime, kind=AVATAR_BASELINE_KIND,
                    key=draft.order_id)
                baseline_asset_id = baseline_asset.asset_id
                baseline_file_unique_id = str(baseline.file_unique_id or "")
            quoted = await asyncio.to_thread(
                orders.freeze_quote,
                draft.order_id, context=context,
                expected_version=draft.version,
                idempotency_key=f"shop-quote:{draft.order_id}",
                duration_seconds=duration_seconds, now=moment,
                catalog=catalog)
            quote = quoted.quote
            if quote is None:
                raise AvatarPurchaseError("quote_missing")
            source_ref = action_refs.MediaRef(
                ref_id=source_asset.asset_id, chat_scope=chat_id,
                origin=source.origin, producer="shop_avatar",
                sha256=source_asset.sha256)
            session = AvatarSession(
                order_id=quoted.order_id,
                buyer_user_id=int(user_id),
                chat_id=chat_id,
                status=AvatarSessionStatus.PREVIEWED,
                purchase_mode=mode,
                # A replacement keeps its own slot so opening the form does not
                # terminate the still-active displaced purchase (owner §18).
                slot_key=(f"replace:{quoted.order_id}" if replacing
                          else "global"),
                source_asset_id=source_asset.asset_id,
                source_sha256=source_asset.sha256,
                source_mime=source_mime,
                source_origin=source.origin,
                source_ref_json=json.dumps(source_ref.as_dict(),
                                           ensure_ascii=False,
                                           sort_keys=True),
                source_message_id=source.message_id,
                baseline_asset_id=baseline_asset_id,
                baseline_file_unique_id=baseline_file_unique_id,
                preview_expires_at=_timestamp(moment)
                + self.preview_ttl_seconds,
                duration_seconds=int(quote.duration_seconds or 0),
                revision=1,
                created_at=_timestamp(moment),
                updated_at=_timestamp(moment),
            )
            await self.store.create(session)
            created_session = session
            try:
                await self.store.append_event(session.order_id, "previewed",
                                              source.origin)
            except Exception:      # noqa: BLE001
                logger.warning("[avatar] preview event failed | order=%s",
                               session.order_id)
            return AvatarPreview(
                order=quoted, session=session,
                source_content=source.content, source_mime=source_mime,
                source_origin=source.origin,
                duration_seconds=int(quote.duration_seconds or 0),
                price_text=price_label(quote, admin_mode=(mode == "admin")),
                confirm_label=("Запустить бесплатно"
                               if mode in ("admin", "free")
                               or int(quote.actual_price_xtr or 0) <= 0
                               else f"Купить за {int(quote.actual_price_xtr)} ★"))
        except AvatarSessionExists as exc:
            try:
                current = orders.store.get(draft.order_id)
                if current is not None and not current.is_terminal:
                    await asyncio.to_thread(
                        orders.cancel,
                        draft.order_id, expected_version=current.version,
                        idempotency_key=(
                            f"shop-avatar-preview-fail:{draft.order_id}"),
                        reason="slot_occupied", now=moment)
            except Exception as cancel_exc:      # noqa: BLE001
                logger.warning("[avatar] slot cleanup cancel failed | order=%s "
                               "| %s", draft.order_id, cancel_exc)
            if source_asset is not None:
                self.assets.delete(source_asset.asset_id)
            if baseline_asset is not None:
                self.assets.delete(baseline_asset.asset_id)
            elif baseline_asset_id:
                self.assets.delete(baseline_asset_id)
            raise AvatarPurchaseError(
                "slot_occupied",
                message="Сначала завершится текущее изменение аватара.") from exc
        except Exception:
            if created_session is not None:
                try:
                    await self._mark(
                        created_session,
                        status=AvatarSessionStatus.CANCELLED,
                        detail="preview_failed")
                except Exception:      # noqa: BLE001
                    pass
            try:
                current = orders.store.get(draft.order_id)
                if current is not None and not current.is_terminal:
                    await asyncio.to_thread(
                        orders.cancel,
                        draft.order_id, expected_version=current.version,
                        idempotency_key=(
                            f"shop-avatar-preview-fail:{draft.order_id}"),
                        reason="avatar_preview_failed", now=moment)
            except Exception:      # noqa: BLE001 - best effort cleanup
                pass
            if source_asset is not None:
                self.assets.delete(source_asset.asset_id)
            if baseline_asset is not None:
                self.assets.delete(baseline_asset.asset_id)
            elif baseline_asset_id:
                self.assets.delete(baseline_asset_id)
            raise

    async def prepare_from_message(self, message, *, user_id: int,
                                   chat_id: int | None,
                                   duration_seconds: int | None = None,
                                   mode: str = "user",
                                   now: datetime | None = None) -> AvatarPreview:
        source = await source_from_message(self.shop.bot, message)
        return await self.prepare(
            source=source, user_id=int(user_id), chat_id=chat_id,
            duration_seconds=duration_seconds, mode=mode, now=now)

    # --- confirmation/checkout -----------------------------------------
    async def confirm(self, order_id: str, *, user_id: int,
                      chat_id: int | None = None,
                      now: datetime | None = None) -> AvatarConfirmResult:
        moment = self._now(now)
        order = self.shop.orders.store.get(str(order_id))
        session = await self.store.get(str(order_id))
        if order is None or session is None:
            raise AvatarSessionMissing(order_id)
        if int(order.buyer_user_id) != int(user_id):
            raise AvatarPurchaseError("not_order_owner",
                                      message="Это оформление принадлежит "
                                              "другому участнику.")
        if chat_id is not None and session.chat_id is not None \
                and int(chat_id) != int(session.chat_id):
            raise AvatarPurchaseError("wrong_chat",
                                      message="Оформление относится к другому чату.")
        if order.status in (OrderStatus.AWAITING_PAYMENT, OrderStatus.PAID,
                            OrderStatus.AUTHORIZED_UNPAID,
                            OrderStatus.EXECUTING, OrderStatus.DELIVERED):
            return AvatarConfirmResult(
                kind="already_started", order=order, session=session,
                text=status_text(order.status.value, session=session,
                                 financial_state=order.financial_state.value,
                                 free=_free_avatar_order(order), now=moment))
        if order.status is not OrderStatus.QUOTED or order.quote is None:
            return AvatarConfirmResult(
                kind="already_started", order=order, session=session,
                text=status_text(order.status.value, session=session,
                                 financial_state=order.financial_state.value,
                                 free=_free_avatar_order(order), now=moment))
        if session.status not in (AvatarSessionStatus.PREVIEWED,
                                  AvatarSessionStatus.CHECKOUT):
            return AvatarConfirmResult(
                kind="denied", order=order, session=session,
                text=status_text(order.status.value, session=session,
                                 financial_state=order.financial_state.value,
                                 free=_free_avatar_order(order), now=moment))
        if session.preview_expires_at is not None \
                and _timestamp(moment) > float(session.preview_expires_at):
            try:
                await asyncio.to_thread(
                    self.shop.orders.cancel,
                    order.order_id, expected_version=order.version,
                    idempotency_key=f"shop-avatar-expire:{order.order_id}",
                    reason=PREVIEW_EXPIRED, now=moment)
            except Exception:      # noqa: BLE001 - best effort
                pass
            session = await self._mark(
                session, status=AvatarSessionStatus.CANCELLED,
                detail=PREVIEW_EXPIRED, last_error=PREVIEW_EXPIRED)
            return AvatarConfirmResult(
                kind="expired", order=order, session=session,
                text="Предложение истекло. Начни оформление заново.")

        # Do not overwrite a profile that changed after the preview.
        try:
            current = await self.profile.current_photo(with_bytes=False)
        except AvatarProfileError:
            raise AvatarPurchaseError("profile_unavailable",
                                      message="Не удалось проверить профиль. "
                                              "Попробуй позже.")
        current_id = _photo_id(current)
        baseline_id = str(session.baseline_file_unique_id or "")
        expected_current = {baseline_id} if baseline_id else set()
        if isinstance(order.quote.terms, Mapping) and isinstance(
                order.quote.terms.get("replace"), Mapping):
            displaced_id = str(order.quote.terms["replace"].get(
                "holder_order_id") or "")
            displaced = await self.store.get(displaced_id) \
                if displaced_id else None
            if displaced is not None and displaced.applied_file_unique_id:
                expected_current.add(str(displaced.applied_file_unique_id))
        if current_id and expected_current and current_id not in expected_current:
            session = await self._mark(
                session, status=AvatarSessionStatus.FAILED,
                detail=PROFILE_CONFLICT, last_error=PROFILE_CONFLICT)
            try:
                await asyncio.to_thread(
                    self.shop.orders.cancel,
                    order.order_id, expected_version=order.version,
                    idempotency_key=f"shop-avatar-conflict:{order.order_id}",
                    reason=PROFILE_CONFLICT, now=moment)
            except Exception:      # noqa: BLE001
                pass
            return AvatarConfirmResult(
                kind="denied", order=order, session=session,
                text=("Аватар уже изменился. Оформление отменено."
                      if _free_avatar_order(order) else
                      "Аватар уже изменился. Оформление отменено, звёзды "
                      "не списаны."))

        quote = order.quote
        context = await self._context(
            user_id=int(order.buyer_user_id), chat_id=session.chat_id,
            duration_seconds=quote.duration_seconds,
            mode=session.purchase_mode)
        # The quote was frozen by the scoped catalog for the purchase chat.
        # The global ``self.shop.catalog`` has scope.chat_id=None and rejects
        # every group purchase with ScopeMismatch (avatar is a GLOBAL product
        # but its commerce chat is the origin chat). Use the same scoped
        # authority path that created the quote.
        scoped_catalog = await self.shop.catalog_for(session.chat_id)
        scoped_catalog.assert_quote_scope(quote, context)
        # ADMIN_BYPASS waives payment only; the frozen quote remains valid for
        # a verified owner even if the public price is missing/invalid. The
        # normal paid path still re-validates price freshness before charging.
        try:
            checkout = await asyncio.to_thread(
                self.shop.orders.begin_checkout,
                order.order_id, expected_version=order.version,
                idempotency_key=f"shop-checkout:{order.order_id}",
                now=moment)
        except Exception as exc:      # noqa: BLE001 - do not take money
            # The preview already created the durable session and its slot;
            # a checkout that never started must release both, otherwise the
            # buyer's retry meets «аватар уже меняется» until the TTL.
            await self.shop.abandon_checkout(
                order.order_id, reason="checkout_failed", now=moment)
            raise AvatarPurchaseError(
                "checkout_failed",
                message=("Не удалось начать оформление."
                         if _free_avatar_order(order) else
                         "Не удалось начать оформление. Звёзды не списаны.")) \
                from exc
        session = await self._mark(
            session, status=AvatarSessionStatus.CHECKOUT,
            detail="checkout_started")
        if quote.requires_stars:
            try:
                invoice = await self.shop.create_invoice(
                    order.order_id, context=context,
                    expected_version=checkout.version,
                    idempotency_key=f"shop-invoice:{order.order_id}",
                    title="Сменить аватар",
                    description=(f"{duration_label(quote.duration_seconds)}. "
                                 f"{scope_warning()}"),
                    send=True, now=moment)
            except Exception as exc:      # noqa: BLE001 - no confirmation
                logger.info("[avatar] invoice failed | order=%s | reason=%s",
                            order.order_id, exc.__class__.__name__)
                # Release the slot/assets of the unconfirmed checkout: the
                # buyer's retry must not look like «аватар уже меняется».
                # create_invoice already does this for transport failures;
                # this also covers refusals raised before its own try.
                await self.shop.abandon_checkout(
                    order.order_id, reason="invoice_failed", now=moment)
                raise AvatarPurchaseError(
                    "invoice_failed",
                    message="Не удалось выставить счёт. Звёзды не списаны.") \
                    from exc
            if getattr(invoice, "invoice", None) is None:
                # The chat answer itself promises «Ожидаю оплату»: never do
                # that without a real invoice behind it.
                await self.shop.abandon_checkout(
                    order.order_id, reason="invoice_failed", now=moment)
                raise AvatarPurchaseError(
                    "invoice_failed",
                    message="Не удалось выставить счёт. Звёзды не списаны.")
            return AvatarConfirmResult(
                kind="invoice", order=invoice.order, session=session,
                invoice=invoice,
                text=(f"Ожидаю оплату: {price_label(quote)}. После "
                      "подтверждения аватар изменится во всех чатах."))
        admin_mode = (quote.authorization_source
                      is AuthorizationSource.ADMIN_BYPASS)
        try:
            free_result = await self.shop.authorize_free(
                order.order_id, user_id=int(order.buyer_user_id),
                expected_version=checkout.version,
                idempotency_key=f"shop-{session.purchase_mode}:{order.order_id}",
                admin_mode=admin_mode, now=moment)
        except Exception as exc:      # noqa: BLE001 - no silent execution
            await self.shop.abandon_checkout(
                order.order_id, reason="free_authorization_failed",
                now=moment)
            raise AvatarPurchaseError(
                "free_authorization_failed",
                message="Не удалось запустить.") from exc
        session = await self._mark(
            session, status=AvatarSessionStatus.AUTHORIZED,
            detail="authorized")
        return AvatarConfirmResult(
            kind="free", order=free_result.order, session=session,
            free_result=free_result,
            text=("Меняю аватар во всех чатах."
                  if free_result.enqueued else
                  "Запуск авторизован, но исполнение не "
                  "поставлено в очередь. Напиши /paysupport."))

    async def purchase(self, *, source: AvatarSource, user_id: int,
                       chat_id: int | None,
                       duration_seconds: int | None = None,
                       mode: str = "user",
                       now: datetime | None = None) -> AvatarConfirmResult:
        preview = await self.prepare(
            source=source, user_id=user_id, chat_id=chat_id,
            duration_seconds=duration_seconds, mode=mode, now=now)
        return await self.confirm(preview.order_id, user_id=user_id,
                                  chat_id=chat_id, now=now)

    async def cancel(self, order_id: str, *, user_id: int,
                     chat_id: int | None = None,
                     now: datetime | None = None) -> AvatarConfirmResult:
        moment = self._now(now)
        order = self.shop.orders.store.get(str(order_id))
        session = await self.store.get(str(order_id))
        if order is None or session is None:
            raise AvatarSessionMissing(order_id)
        if int(order.buyer_user_id) != int(user_id):
            raise AvatarPurchaseError("not_order_owner",
                                      message="Это оформление принадлежит "
                                              "другому участнику.")
        if chat_id is not None and session.chat_id is not None \
                and int(chat_id) != int(session.chat_id):
            raise AvatarPurchaseError("wrong_chat",
                                      message="Оформление относится к другому чату.")
        if order.status in (OrderStatus.PAID, OrderStatus.EXECUTING,
                            OrderStatus.DELIVERED):
            return AvatarConfirmResult(
                kind="denied", order=order, session=session,
                text=("Заказ уже оплачен. Отмена после начала исполнения — "
                      "через /paysupport."))
        if order.status not in (OrderStatus.DRAFT, OrderStatus.QUOTED,
                                OrderStatus.AWAITING_PAYMENT):
            return AvatarConfirmResult(
                kind="already_started", order=order, session=session,
                text=status_text(order.status.value, session=session,
                                 financial_state=order.financial_state.value,
                                 free=_free_avatar_order(order), now=moment))
        try:
            await asyncio.to_thread(
                self.shop.orders.cancel,
                order.order_id, expected_version=order.version,
                idempotency_key=f"shop-avatar-cancel:{order.order_id}",
                reason="buyer_cancelled", now=moment)
        except Exception as exc:      # noqa: BLE001
            raise AvatarPurchaseError("cancel_failed",
                                      message="Не удалось отменить оформление.") \
                from exc
        await self._mark(session, status=AvatarSessionStatus.CANCELLED,
                         detail="buyer_cancelled")
        await self._cleanup_assets(session)
        return AvatarConfirmResult(
            kind="cancelled", order=order, session=session,
            text=("Отменено." if _free_avatar_order(order) else
                  "Отменено. Звёзды не списаны."))

    async def status(self, order_id: str, *, user_id: int | None = None,
                     now: datetime | None = None) -> str:
        order = self.shop.orders.store.get(str(order_id))
        session = await self.store.get(str(order_id))
        if order is None:
            return "Заказ не найден."
        if user_id is not None and int(order.buyer_user_id) != int(user_id):
            return "Это оформление принадлежит другому участнику."
        return status_text(order.status.value, session=session,
                           financial_state=order.financial_state.value,
                           free=_free_avatar_order(order),
                           now=self._now(now))


# ---------------------------------------------------------------------------
# Effect handler (registered through services.shop_execution.register_effect)
# ---------------------------------------------------------------------------

def build_avatar_effect_handler(*, store: AvatarStore,
                                assets: AvatarAssetStore,
                                profile: AvatarProfilePort,
                                db=None, now_fn=None, bot=None,
                                shop_store=None):
    """Build the registered ``ProductKey.AVATAR`` effect handler.

    ``shop_store`` (the v59 claim store) is optional: it lets a replacement
    recognise the displaced session as the expected current photo and accept
    an intentionally missing inherited baseline (owner §20).
    """

    def _now() -> datetime:
        return (now_fn or _utc_now)()

    async def _replacement_for(order):
        if shop_store is None:
            return None
        getter = getattr(shop_store, "replacement_for_new", None)
        if not callable(getter):
            return None
        try:
            return getter(order.order_id, resource_key="avatar.photo:global")
        except Exception:      # noqa: BLE001 — legacy/no v59 rows
            return None

    async def _notify_failure(order, reason: str) -> None:
        if bot is None:
            return
        paid = bool(order.quote is not None and
                    order.quote.authorization_source is AuthorizationSource.STARS)
        chat_id = order.origin_chat_id or order.buyer_user_id
        try:
            await bot.send_message(chat_id, avatar_user_error(reason, paid=paid))
        except Exception:      # noqa: BLE001 - notice never changes outcome
            logger.warning("[avatar] failure notice failed | order=%s",
                           order.order_id, exc_info=False)

    async def _session_from_order(order, quote) -> AvatarSession:
        """Bridge the shared quote typed-target payload into a session."""
        try:
            return await build_session_from_quote(
                order=order, quote=quote, store=store, assets=assets,
                profile=profile, bot=bot, db=db)
        except AvatarPurchaseError as exc:
            await _notify_failure(order, exc.reason)
            raise ShopEffectFailed(exc.reason) from exc

    async def _mark(session: AvatarSession, *, status: str,
                    detail: str = "", **fields) -> AvatarSession:
        changes = {"status": status, "updated_at": time.time()}
        changes.update(fields)
        try:
            return await store.update(session.order_id,
                                      expected_revision=session.revision,
                                      changes=changes)
        except (AvatarSessionConflict, AvatarSessionMissing):
            return await store.get(session.order_id) or session
        finally:
            try:
                await store.append_event(session.order_id, status, detail)
            except Exception:      # noqa: BLE001 - audit must not block effect
                logger.warning("[avatar] event write failed | order=%s | "
                               "event=%s", session.order_id, status)

    async def _fail(session: AvatarSession, reason: str) -> None:
        await _mark(session, status=AvatarSessionStatus.FAILED,
                    detail=reason, last_error=reason)

    async def _attention(session: AvatarSession, reason: str) -> None:
        await _mark(session, status=AvatarSessionStatus.RESTORE_ATTENTION,
                    detail=reason, last_error=reason)

    async def handler(order, *, grant_id, job_id, action_key,
                      resume_cursor: str = "", checkpoint=None):
        del grant_id, job_id, action_key
        if order.product_key is not ProductKey.AVATAR:
            raise ShopEffectFailed(WRONG_PRODUCT)
        quote = order.quote
        if quote is None:
            raise ShopEffectFailed(PAYMENT_REQUIRED)
        if (quote.authorization_source is AuthorizationSource.STARS
                and order.payment is None):
            raise ShopEffectFailed(PAYMENT_REQUIRED)
        if order.status is not OrderStatus.EXECUTING:
            raise ShopEffectFailed(ORDER_NOT_EXECUTING)
        session = await store.get(order.order_id)
        if session is None:
            # Shared panel/reply path: the image is in the frozen quote.
            session = await _session_from_order(order, quote)
        if session.status in (AvatarSessionStatus.CANCELLED,
                              AvatarSessionStatus.RESTORED,
                              AvatarSessionStatus.RESTORE_CONFLICT,
                              AvatarSessionStatus.SUPERSEDED):
            raise ShopEffectFailed(SESSION_TERMINAL)

        # Replay after a confirmed application: never apply twice.
        try:
            current = await profile.current_photo(with_bytes=False)
        except AvatarProfileError as exc:
            logger.warning("[avatar] current profile read failed | order=%s",
                           order.order_id, exc_info=False)
            raise ShopEffectFailed("profile_unavailable") from exc
        current_id = _photo_id(current)
        applied_id = str(session.applied_file_unique_id or "")
        baseline_id = str(session.baseline_file_unique_id or "")
        replacement = await _replacement_for(order)
        expected_current = {baseline_id} if baseline_id else set()
        if replacement is not None:
            displaced = await store.get(replacement.replaced_order_id)
            displaced_applied = (str(displaced.applied_file_unique_id or "")
                                 if displaced is not None else "")
            if displaced_applied:
                # A replacement starts from the displaced temporary avatar,
                # not from the true baseline.
                expected_current.add(displaced_applied)
        resuming = bool(resume_cursor) or session.status == AvatarSessionStatus.APPLYING
        if applied_id and current_id == applied_id:
            await _mark(session, status=AvatarSessionStatus.APPLIED,
                        applied_file_unique_id=applied_id,
                        applied_at=session.applied_at or _timestamp(_now()),
                        expires_at=session.expires_at or (
                            _timestamp(_now()) + int(session.duration_seconds)))
            return avatar_effect_ref(order.order_id)
        if not baseline_id and replacement is None:
            await _fail(session, BASELINE_MISSING)
            raise ShopEffectFailed(BASELINE_MISSING)
        if current_id and expected_current and current_id not in expected_current:
            if resuming:
                # The process died between setMyProfilePhoto and the durable
                # confirmation.  The visible profile changed while this exact
                # session was applying; reconcile it as our applied photo
                # instead of overwriting or refunding blindly.
                now_ts = _timestamp(_now())
                await _mark(session, status=AvatarSessionStatus.APPLIED,
                            applied_file_unique_id=current_id,
                            applied_at=now_ts,
                            expires_at=now_ts
                            + int(session.duration_seconds))
                return avatar_effect_ref(order.order_id)
            # Someone else changed the profile after the preview. Do not
            # overwrite a newer operation; report honestly.
            await _fail(session, PROFILE_CONFLICT)
            raise ShopEffectFailed(PROFILE_CONFLICT)

        source = assets.load(session.source_asset_id)
        if not source:
            await _fail(session, SOURCE_MISSING)
            raise ShopEffectFailed(SOURCE_MISSING)
        baseline = assets.load(session.baseline_asset_id) \
            if session.baseline_asset_id else None
        if not baseline and replacement is None:
            await _fail(session, BASELINE_MISSING)
            raise ShopEffectFailed(BASELINE_MISSING)
        try:
            source_mime = validate_avatar_image(source,
                                                mime=session.source_mime)
            if baseline:
                validate_avatar_image(baseline)
        except AvatarImageInvalid as exc:
            await _fail(session, SOURCE_INVALID)
            raise ShopEffectFailed(SOURCE_INVALID) from exc

        session = await _mark(session, status=AvatarSessionStatus.APPLYING,
                              detail="applying")
        if checkpoint is None:
            await _fail(session, CHECKPOINT_UNWRITABLE)
            raise ShopEffectFailed(CHECKPOINT_UNWRITABLE)
        if not await checkpoint(
                f"{CHECKPOINT_EFFECT_PRODUCED_PREFIX}{session.source_asset_id}"):
            await _fail(session, CHECKPOINT_UNWRITABLE)
            raise ShopEffectFailed(CHECKPOINT_UNWRITABLE)

        ok = False
        update_error = False
        try:
            ok = bool(await profile.set_photo(source, source_mime))
        except AvatarProfileError:
            update_error = True
        except Exception:      # noqa: BLE001 - transport ambiguity
            update_error = True

        # Reconcile the actual profile before deciding success/failure.
        try:
            after = await profile.current_photo(with_bytes=False)
            after_error = False
        except AvatarProfileError:
            after = None
            after_error = True
        after_id = _photo_id(after)
        if after_id and after_id != current_id and after_id != baseline_id:
            now_ts = _timestamp(_now())
            await _mark(session, status=AvatarSessionStatus.APPLIED,
                        applied_file_unique_id=after_id,
                        applied_at=now_ts,
                        expires_at=now_ts + int(session.duration_seconds))
            return avatar_effect_ref(order.order_id)
        if after_id and after_id == applied_id:
            return avatar_effect_ref(order.order_id)
        if after_error:
            await _attention(session, OUTCOME_UNKNOWN)
            raise ShopEffectFailed(OUTCOME_UNKNOWN)
        if ok and after_id == current_id:
            # API claimed success but the visible profile did not change.
            await _attention(session, OUTCOME_UNKNOWN)
            raise ShopEffectFailed(OUTCOME_UNKNOWN)
        if update_error:
            await _attention(session, OUTCOME_UNKNOWN)
            raise ShopEffectFailed(OUTCOME_UNKNOWN)
        # Confirmed unchanged profile: no half-applied state exists.
        await _fail(session, PROFILE_UPDATE_FAILED)
        assets.delete(session.source_asset_id)
        assets.delete(session.baseline_asset_id)
        raise ShopEffectFailed(PROFILE_UPDATE_FAILED)

    handler.timeout_seconds = 30.0
    return handler


# ---------------------------------------------------------------------------
# SHOP-AUCTION-01 — supersede a displaced avatar session
# ---------------------------------------------------------------------------


async def supersede_avatar_session(*, store: AvatarStore, assets: AvatarAssetStore,
                                  replaced_order_id: str, new_order_id: str,
                                  now: float | None = None) -> bool:
    """Mark the displaced session ``SUPERSEDED`` and free its assets.

    Idempotent: an already-superseded session is accepted.  The old baseline
    is removed only when the new session exists with its own baseline copy,
    so no restore point is lost by accident.
    """
    session = await store.get(str(replaced_order_id))
    if session is None:
        return False
    if session.status != AvatarSessionStatus.SUPERSEDED:
        try:
            await store.update(
                session.order_id, expected_revision=session.revision,
                changes={"status": AvatarSessionStatus.SUPERSEDED,
                         "updated_at": float(now or time.time())})
            await store.append_event(session.order_id,
                                     AvatarSessionStatus.SUPERSEDED,
                                     f"replaced_by:{new_order_id}")
        except (AvatarSessionConflict, AvatarSessionMissing):
            pass
        except Exception:      # noqa: BLE001 — audit/status retried by caller
            logger.warning("[avatar] supersede failed | order=%s",
                           session.order_id, exc_info=True)
            return False
    assets.delete(session.source_asset_id)
    new_session = await store.get(str(new_order_id))
    if new_session is not None:
        assets.delete(session.baseline_asset_id)
    logger.info("[avatar] session superseded | old=%s | new=%s",
                session.order_id, new_order_id)
    return True


# ---------------------------------------------------------------------------
# Expiry restoration (driven by the existing shop maintenance loop)
# ---------------------------------------------------------------------------

class AvatarLifecycle:
    def __init__(self, *, store: AvatarStore, assets: AvatarAssetStore,
                 profile: AvatarProfilePort, db=None, orders=None,
                 now_fn=None,
                 batch: int = AVATAR_SWEEP_BATCH) -> None:
        self.store = store
        self.assets = assets
        self.profile = profile
        self.db = db
        self.orders = orders
        self._now_fn = now_fn or _utc_now
        self.batch = max(1, int(batch))

    def _now(self) -> datetime:
        return self._now_fn()

    async def _mark(self, session: AvatarSession, *, status: str,
                    detail: str = "", **fields) -> AvatarSession:
        changes = {"status": status, "updated_at": time.time()}
        changes.update(fields)
        try:
            return await self.store.update(session.order_id,
                                           expected_revision=session.revision,
                                           changes=changes)
        except (AvatarSessionConflict, AvatarSessionMissing):
            return await self.store.get(session.order_id) or session
        finally:
            try:
                await self.store.append_event(session.order_id, status, detail)
            except Exception:      # noqa: BLE001 - audit must not block restore
                logger.warning("[avatar] restore event write failed | "
                               "order=%s | event=%s", session.order_id, status)

    async def _cleanup(self, session: AvatarSession) -> None:
        self.assets.delete(session.source_asset_id)
        self.assets.delete(session.baseline_asset_id)

    async def _recover_applying(self, session: AvatarSession, *,
                                now: datetime) -> dict:
        """Reconcile a crash after ``_mark(APPLYING)``.

        The worker checkpoint is already ``effect_started`` in this state, so
        a restart never calls the effect handler.  We must decide here:
        abort if the profile is still the baseline, accept an already applied
        target if its id is known, otherwise restore the baseline instead of
        applying a second time.
        """
        try:
            current = await self.profile.current_photo(with_bytes=False)
        except AvatarProfileError:
            fresh = await self._mark(
                session, status=AvatarSessionStatus.RESTORE_ATTENTION,
                detail="apply_read_failed", last_error="apply_read_failed")
            return {"order_id": session.order_id, "status": fresh.status}
        current_id = _photo_id(current)
        baseline_id = str(session.baseline_file_unique_id or "")
        applied_id = str(session.applied_file_unique_id or "")
        if ((baseline_id and current_id == baseline_id)
                or (not baseline_id and not current_id)):
            # No profile change.  The order will be failed/refunded by the
            # worker/sweep; release the slot and remove the unused bytes.
            fresh = await self._mark(
                session, status=AvatarSessionStatus.CANCELLED,
                detail="apply_aborted", last_error="")
            await self._cleanup(session)
            return {"order_id": session.order_id, "status": fresh.status}
        if applied_id and current_id == applied_id:
            now_ts = _timestamp(now)
            applied_at = float(session.applied_at or now_ts)
            expires_at = session.expires_at or (
                applied_at + int(session.duration_seconds))
            fresh = await self._mark(
                session, status=AvatarSessionStatus.APPLIED,
                detail="restart_applied", applied_at=applied_at,
                expires_at=expires_at)
            return {"order_id": session.order_id, "status": fresh.status}
        if applied_id:
            # The known target is not visible.  _restore distinguishes an
            # already-restored baseline from an external change (conflict).
            try:
                fresh = await self.store.update(
                    session.order_id, expected_revision=session.revision,
                    changes={"status": AvatarSessionStatus.RESTORING,
                             "updated_at": time.time()})
            except (AvatarSessionConflict, AvatarSessionMissing):
                fresh = await self.store.get(session.order_id) or session
            return await self._restore(
                fresh, now=now, reason="apply_restart_reconcile")
        # The visible profile changed but the target id was never persisted.
        # We cannot prove whether it is ours or an external change; restoring
        # blindly could overwrite a newer profile.  Record attention and
        # release the slot for the admin lane (F4) instead of double-applying.
        fresh = await self._mark(
            session, status=AvatarSessionStatus.RESTORE_ATTENTION,
            detail="apply_outcome_unknown",
            last_error="apply_outcome_unknown")
        return {"order_id": session.order_id, "status": fresh.status}

    async def _restore(self, session: AvatarSession, *,
                       now: datetime, reason: str) -> dict:
        try:
            current = await self.profile.current_photo(with_bytes=False)
        except AvatarProfileError:
            fresh = await self._mark(
                session, status=AvatarSessionStatus.RESTORE_ATTENTION,
                detail="restore_read_failed",
                last_error="restore_read_failed")
            return {"order_id": session.order_id, "status": fresh.status}
        current_id = _photo_id(current)
        baseline_id = str(session.baseline_file_unique_id or "")
        if baseline_id and current_id == baseline_id:
            fresh = await self._mark(
                session, status=AvatarSessionStatus.RESTORED,
                detail=reason)
            await self._cleanup(session)
            return {"order_id": session.order_id, "status": fresh.status}
        applied_id = str(session.applied_file_unique_id or "")
        if not applied_id and current_id != baseline_id:
            # We do not know whether this is our applied photo or an external
            # change.  Restoring the captured baseline could overwrite a newer
            # profile, so keep attention and never call set_photo.
            fresh = await self._mark(
                session, status=AvatarSessionStatus.RESTORE_ATTENTION,
                detail="unknown_profile", last_error="unknown_profile")
            return {"order_id": session.order_id, "status": fresh.status}
        if applied_id and current_id and current_id != applied_id:
            fresh = await self._mark(
                session, status=AvatarSessionStatus.RESTORE_CONFLICT,
                detail="profile_changed_externally",
                last_error="profile_changed_externally")
            return {"order_id": session.order_id, "status": fresh.status}
        baseline = self.assets.load(session.baseline_asset_id)
        if not baseline:
            fresh = await self._mark(
                session, status=AvatarSessionStatus.RESTORE_ATTENTION,
                detail="baseline_missing", last_error="baseline_missing")
            return {"order_id": session.order_id, "status": fresh.status}
        try:
            baseline_mime = validate_avatar_image(baseline)
        except AvatarImageInvalid:
            fresh = await self._mark(
                session, status=AvatarSessionStatus.RESTORE_ATTENTION,
                detail="baseline_invalid", last_error="baseline_invalid")
            return {"order_id": session.order_id, "status": fresh.status}
        try:
            ok = bool(await self.profile.set_photo(baseline, baseline_mime))
        except AvatarProfileError:
            ok = False
        try:
            after = await self.profile.current_photo(with_bytes=False)
        except AvatarProfileError:
            after = None
        after_id = _photo_id(after)
        if after_id and after_id == baseline_id:
            fresh = await self._mark(
                session, status=AvatarSessionStatus.RESTORED,
                detail=reason)
            await self._cleanup(session)
            return {"order_id": session.order_id, "status": fresh.status}
        if ok and after_id and after_id != applied_id:
            # Telegram accepted the baseline photo; trust the verified change.
            fresh = await self._mark(
                session, status=AvatarSessionStatus.RESTORED,
                detail=reason)
            await self._cleanup(session)
            return {"order_id": session.order_id, "status": fresh.status}
        fresh = await self._mark(
            session, status=AvatarSessionStatus.RESTORE_ATTENTION,
            detail="restore_failed", last_error="restore_failed")
        return {"order_id": session.order_id, "status": fresh.status}

    async def _safe_restore(self, session: AvatarSession, *,
                            now: datetime, reason: str) -> dict:
        try:
            return await self._restore(session, now=now, reason=reason)
        except Exception as exc:      # noqa: BLE001 - one row must not stop sweep
            logger.warning("[avatar] restore deferred | order=%s | %s",
                           session.order_id, exc)
            return {"order_id": session.order_id, "status": "deferred"}

    async def sweep(self, *, now: datetime | None = None) -> list[dict]:
        moment = now or self._now()
        now_ts = _timestamp(moment)
        results: list[dict] = []
        # Abandoned previews are not paid services; clean their assets and
        # close any still-open draft/quote so the disk does not accumulate
        # source images (project production-disk rule).
        try:
            stale = await self.store.list_stale_previews(
                before=now_ts - AVATAR_ASSET_RETENTION_SECONDS)
        except Exception:      # noqa: BLE001
            stale = []
        for session in stale[:self.batch]:
            order = None
            if self.orders is not None:
                try:
                    order = self.orders.store.get(session.order_id)
                except Exception:      # noqa: BLE001
                    order = None
            if order is not None and order.status in (
                    OrderStatus.DRAFT, OrderStatus.QUOTED,
                    OrderStatus.AWAITING_PAYMENT):
                try:
                    await asyncio.to_thread(
                        self.orders.cancel,
                        order.order_id, expected_version=order.version,
                        idempotency_key=f"shop-avatar-stale:{order.order_id}",
                        reason="preview_expired", now=moment)
                except Exception:      # noqa: BLE001
                    logger.warning("[avatar] stale order cancel failed | "
                                   "order=%s", session.order_id)
            fresh = await self._mark(
                session, status=AvatarSessionStatus.CANCELLED,
                detail="preview_expired", last_error="preview_expired")
            await self._cleanup(session)
            results.append({"order_id": session.order_id,
                            "status": fresh.status})
        # Retry sessions whose previous profile update outcome was uncertain.
        try:
            attention = await self.store.list_attention()
        except Exception:      # noqa: BLE001
            attention = []
        for session in attention[:self.batch]:
            try:
                fresh = await self.store.update(
                    session.order_id, expected_revision=session.revision,
                    changes={"status": AvatarSessionStatus.RESTORING,
                             "updated_at": time.time()})
            except (AvatarSessionConflict, AvatarSessionMissing):
                continue
            except Exception as exc:      # noqa: BLE001 - slot may be occupied
                logger.warning("[avatar] attention retry deferred | order=%s "
                               "| %s", session.order_id, exc)
                continue
            results.append(await self._safe_restore(
                fresh, now=moment, reason="attention_retry"))
        # Crash recovery for in-flight apply/restore.  These states are never
        # revisited by the worker (checkpoint is already STARTED/DONE), so the
        # maintenance cycle must reconcile them or the global slot stays held.
        try:
            in_progress = await self.store.list_in_progress()
        except Exception:      # noqa: BLE001
            in_progress = []
        for session in in_progress[:self.batch]:
            if session.status == AvatarSessionStatus.APPLYING:
                try:
                    results.append(await self._recover_applying(
                        session, now=moment))
                except Exception as exc:      # noqa: BLE001 - keep sweep alive
                    logger.warning("[avatar] apply recovery deferred | "
                                   "order=%s | %s", session.order_id, exc)
            else:
                results.append(await self._safe_restore(
                    session, now=moment, reason="restart_restore"))
        try:
            expired = await self.store.list_expired(now=now_ts)
            active = await self.store.list_active(now=now_ts)
        except Exception:      # noqa: BLE001 - maintenance must not kill loop
            logger.warning("[avatar] expiry read failed", exc_info=True)
            return results
        active_others = [s for s in active]
        for session in expired[:self.batch]:
            newer = [s for s in active_others
                     if s.order_id != session.order_id
                     and (float(s.created_at or 0)
                          > float(session.created_at or 0)
                          or float(s.expires_at or 0)
                          > float(session.expires_at or 0))]
            if newer:
                fresh = await self._mark(
                    session, status=AvatarSessionStatus.SUPERSEDED,
                    detail="newer_avatar_active")
                await self._cleanup(session)
                results.append({"order_id": session.order_id,
                                "status": fresh.status})
                continue
            try:
                fresh = await self.store.update(
                    session.order_id, expected_revision=session.revision,
                    changes={"status": AvatarSessionStatus.RESTORING,
                             "updated_at": time.time()})
            except (AvatarSessionConflict, AvatarSessionMissing):
                continue
            except Exception as exc:      # noqa: BLE001 - concurrency/slot
                logger.warning("[avatar] expiry retry deferred | order=%s | "
                               "%s", session.order_id, exc)
                continue
            results.append(await self._safe_restore(
                fresh, now=moment, reason="expired"))
        return results

    async def restore_now(self, order_id: str, *, reason: str = "admin_stop",
                          now: datetime | None = None) -> dict:
        session = await self.store.get(str(order_id))
        if session is None:
            return {"order_id": order_id, "status": "missing"}
        if session.status != AvatarSessionStatus.APPLIED:
            return {"order_id": order_id, "status": session.status}
        try:
            fresh = await self.store.update(
                session.order_id, expected_revision=session.revision,
                changes={"status": AvatarSessionStatus.RESTORING,
                         "updated_at": time.time()})
        except (AvatarSessionConflict, AvatarSessionMissing):
            return {"order_id": order_id, "status": "conflict"}
        return await self._restore(fresh, now=now or self._now(),
                                   reason=reason)


__all__ = [
    "ADMIN_REQUIRED", "AVATAR_EFFECT_REF_PREFIX", "AVATAR_PREVIEW_TTL_SECONDS",
    "AvatarAdminRequired", "AvatarBaselineUnavailable", "AvatarConfirmResult",
    "AvatarLifecycle", "AvatarMembershipDenied", "AvatarNotFree",
    "AvatarPreview", "AvatarPurchaseError", "AvatarPurchaseService",
    "AvatarSource", "AvatarSourceMissing", "avatar_effect_ref",
    "avatar_user_error", "build_avatar_effect_handler",
    "source_from_message",
]
