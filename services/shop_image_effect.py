"""IMAGE-STARS-CREDITS-20261107 — real shop effect: one image generation.

This is the first real handler registered through
``services.shop_execution.register_effect``. It does not add a second
scheduler, provider pipeline or payment path:

* the durable ``shop_order_execute`` worker already ran
  ``managed_action_gate`` + ``consume_for_action`` and moved the order to
  ``executing`` before calling here;
* the provider call reuses ``image_generation.produce_artifact`` (same
  provider, model, retries and artifact identity);
* delivery reuses ``image_generation.deliver_artifact`` — exactly one
  Telegram send, a durable ``mca_bot_outputs`` receipt with
  ``content_ref="artifact:<asset_id>"`` and the real ``tg_message_id``;
* idempotency is by ``action_key``: an existing delivery receipt is
  returned as-is, and a produced artifact is re-delivered from its durable
  checkpoint instead of being generated again.

The free/admin ``authorized_unpaid`` path uses the same handler without
Stars; a paid ``stars`` order must carry a verified payment fact, else the
effect refuses and the worker records ``failed`` + refund.
"""
from __future__ import annotations

import logging
import time

from config.settings import settings
from services import image_credits, image_generation
from services.shop_catalog import AuthorizationSource, ProductKey
from services.shop_execution import (
    CHECKPOINT_EFFECT_DELIVERING_PREFIX,
    CHECKPOINT_EFFECT_PRODUCED_PREFIX,
    ShopEffectFailed,
)
from services.shop_orders import OrderStatus

logger = logging.getLogger(__name__)

ARTIFACT_REF_PREFIX = "artifact:"
CREDIT_REF_PREFIX = "image-credits:"
EFFECT_KEY_PREFIX = "shop-image"
ARTIFACT_MISSING = "artifact_missing"
PROMPT_MISSING = "prompt_missing"
CHAT_REQUIRED = "chat_required"
PAYMENT_REQUIRED = "payment_required"
PROVIDER_FAILED = "provider_failed"
DELIVERY_FAILED = "delivery_failed"
DELIVERY_UNKNOWN = "delivery_unknown"
CHECKPOINT_UNWRITABLE = "checkpoint_unwritable"
RESUME_MISSING = "resume_cursor_missing"
CREDITS_GRANT_FAILED = "credits_grant_failed"
PACK_SIZE_INVALID = "pack_size_invalid"


def effect_key_for(order_id: str, action_key: str) -> str:
    """Durable identity of one shop effect (stable across replays)."""
    return f"{EFFECT_KEY_PREFIX}:{order_id}:{action_key}"


def _artifact_ref(asset_id: str) -> str:
    return f"{ARTIFACT_REF_PREFIX}{asset_id}"


def _prompt_from_order(order) -> tuple[str, int | None]:
    quote = order.quote
    if quote is None or not isinstance(quote.terms, dict):
        raise ShopEffectFailed(PROMPT_MISSING)
    prompt = quote.terms.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ShopEffectFailed(PROMPT_MISSING)
    reply_to = quote.terms.get("reply_to_message_id")
    if isinstance(reply_to, int) and not isinstance(reply_to, bool) and reply_to > 0:
        reply_to_message_id = int(reply_to)
    else:
        reply_to_message_id = None
    return prompt.strip(), reply_to_message_id


def _pack_size_from_order(order) -> int | None:
    """Размер пакета из immutable snapshot; None — legacy one-image заказ."""
    quote = order.quote
    if quote is None or not isinstance(quote.terms, dict):
        return None
    if "pack_size" not in quote.terms:
        return None
    raw = quote.terms.get("pack_size")
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        raise ShopEffectFailed(PACK_SIZE_INVALID)
    return int(raw)


def _credit_ref(order_id: str) -> str:
    return f"{CREDIT_REF_PREFIX}{order_id}"


async def _grant_pack(db, order, pack_size: int, *, bot=None,
                      bot_user_id: int | None = None) -> str:
    """Idempotent grant of a generation package (one lot per order)."""
    quote = order.quote
    source = (quote.authorization_source.value
              if quote is not None else "stars")
    try:
        lot = await image_credits.grant_pack(
            db, order_id=order.order_id, chat_id=int(order.chat_id),
            user_id=int(order.buyer_user_id), quantity=pack_size,
            charge_id=order.payment_charge_id, source=source)
    except image_credits.ImageCreditError:
        logger.warning("[shop-image] credit grant failed | order=%s",
                       order.order_id)
        raise ShopEffectFailed(CREDITS_GRANT_FAILED) from None
    logger.info("[shop-image] pack granted | order=%s | lot=%s | qty=%s",
                order.order_id, lot.get("lot_id"), pack_size)
    await _resume_original_request(
        bot, db, order, bot_user_id=bot_user_id)
    return _credit_ref(order.order_id)


async def _resume_original_request(bot, db, order, *,
                                   bot_user_id: int | None = None) -> None:
    """Continue the blocked generation request once, after credits land.

    The package is already durably granted; a generation failure here must
    NOT fail/refund the purchase. The normal image path (idempotent by the
    origin request key) does free-first/paid entitlement and confirmed
    delivery, so no second pipeline is introduced.
    """
    quote = order.quote
    if quote is None or not isinstance(quote.terms, dict):
        return
    prompt = quote.terms.get("resume_prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return
    try:
        if not image_credits.resume_pending_request():
            return
    except Exception:       # pragma: no cover — config must not block grant
        pass
    if bot is None:
        return
    correlation = str(quote.terms.get("origin_request_id") or
                      f"shop-resume:{order.order_id}")
    reply_to = quote.terms.get("reply_to_message_id")
    reply_to_message_id = (int(reply_to)
                           if isinstance(reply_to, int)
                           and not isinstance(reply_to, bool)
                           and reply_to > 0 else None)
    try:
        production = await image_generation.produce_artifact(
            bot, int(order.chat_id), prompt.strip(),
            reply_to_message_id=reply_to_message_id,
            correlation_id=correlation, source="shop_resume",
            user_id=int(order.buyer_user_id), db=db,
            run_id=correlation, action_id="shop_resume")
        if not production.deliverable:
            logger.info("[shop-image] resume produced nothing | order=%s | "
                        "reason=%s", order.order_id,
                        production.result.reason)
            return
        delivery = await image_generation.deliver_artifact(
            bot, production, reply_to_message_id=reply_to_message_id,
            db=db, bot_user_id=bot_user_id, source_feature="shop")
        if not delivery.ok:
            logger.warning("[shop-image] resume delivery failed | order=%s | "
                           "reason=%s", order.order_id, delivery.reason)
    except Exception:       # noqa: BLE001 — purchase fulfilment stays valid
        logger.warning("[shop-image] resume of original request failed | "
                       "order=%s", order.order_id, exc_info=True)


def _assert_authorized(order) -> None:
    """The order must already be paid or zero/admin-authorized.

    The worker only starts execution for those states; this is a second,
    fail-closed check so a direct/tool caller cannot generate for an unpaid
    Stars order.
    """
    quote = order.quote
    if quote is None:
        raise ShopEffectFailed(PAYMENT_REQUIRED)
    if quote.authorization_source is AuthorizationSource.STARS:
        if order.payment is None:
            raise ShopEffectFailed(PAYMENT_REQUIRED)
    if order.status is not OrderStatus.EXECUTING:
        raise ShopEffectFailed("order_not_executing")


async def _delivered_ref(db, chat_id: int, action_key: str) -> str:
    """Existing confirmed delivery receipt for this action, if any."""
    reader = getattr(db, "get_bot_output_by_correlation", None)
    if not callable(reader):
        return ""
    try:
        record = await reader(int(chat_id), str(action_key))
    except Exception:      # noqa: BLE001 — absent ledger must not fake delivery
        logger.warning("[shop-image] receipt lookup failed | chat=%s", chat_id)
        return ""
    if not isinstance(record, dict):
        return ""
    if str(record.get("delivery_status") or "") != "delivered":
        return ""
    ref = str(record.get("content_ref") or "")
    return ref if ref.startswith(ARTIFACT_REF_PREFIX) else ""


async def _delivered_artifact_ref(db, chat_id: int, asset_id: str) -> str:
    """Confirmed delivery receipt by the immutable ``artifact:<asset_id>`` ref.

    Used when a restart finds ``effect_delivering``: the mutation key lookup
    may be unavailable, but the artifact ref written into the receipt is a
    stable fallback. Read-only; absence only ever means "not confirmed".
    """
    reader = getattr(db, "get_bot_output_by_content_ref", None)
    if not callable(reader):
        return ""
    try:
        record = await reader(int(chat_id), _artifact_ref(asset_id))
    except Exception:      # noqa: BLE001 — absent ledger must not fake delivery
        logger.warning("[shop-image] artifact receipt lookup failed | chat=%s",
                       chat_id)
        return ""
    if not isinstance(record, dict):
        return ""
    if str(record.get("delivery_status") or "") != "delivered":
        return ""
    ref = str(record.get("content_ref") or "")
    return ref if ref.startswith(ARTIFACT_REF_PREFIX) else ""


def _cursor_asset_id(cursor: str, prefix: str) -> str:
    raw = str(cursor or "")
    return raw[len(prefix):].strip() if raw.startswith(prefix) else ""


def _resume_production(order, asset_id: str, action_key: str, *,
                       reply_to_message_id: int | None = None):
    artifact = image_generation.load_artifact_bytes(
        asset_id, chat_id=int(order.chat_id or 0))
    if artifact is None:
        raise ShopEffectFailed(RESUME_MISSING)
    # F7: restore the reply target on resume so the receipt keeps the same
    # ``parent_message_ref`` as the first (crashed) delivery attempt.
    if reply_to_message_id is not None:
        artifact.source_message_id = int(reply_to_message_id)
    artifact.message_key = effect_key_for(order.order_id, action_key)
    result = image_generation.GenerationResult(
        ok=True, content=artifact.content, filename=artifact.filename)
    result.media_artifact = artifact
    return image_generation.ArtifactProduction(
        result=result, artifact=artifact, chat_id=order.chat_id,
        idem_key="", source="tool", correlation_id=action_key,
        started_at=time.monotonic(), deliverable=True)


def _timeout_hint() -> float:
    """Provider call bound; the worker extends its liveness timeout by this."""
    try:
        base = float(getattr(settings, "IMAGE_REQUEST_TIMEOUT_SECONDS", 90.0))
    except (TypeError, ValueError):
        base = 90.0
    return max(60.0, base + 30.0)


def build_image_generation_handler(*, bot, db, bot_user_id: int | None = None):
    """Build an ``EffectHandler`` bound to the live bot + durable database."""

    async def handler(order, *, grant_id, job_id, action_key,
                      resume_cursor: str = "", checkpoint=None):
        del grant_id, job_id
        if order.product_key is not ProductKey.IMAGE_GENERATION:
            raise ShopEffectFailed("wrong_product")
        if order.chat_id is None:
            raise ShopEffectFailed(CHAT_REQUIRED)
        chat_id = int(order.chat_id)

        # 1) Replay after confirmed delivery: return the recorded receipt
        #    without a second provider call or Telegram send. Checked before
        #    authorization/prompt so an already delivered order replays even
        #    if it is no longer EXECUTING.
        existing = await _delivered_ref(db, chat_id, action_key)
        if existing:
            logger.info("[shop-image] replay already delivered | order=%s",
                        order.order_id)
            return existing

        _assert_authorized(order)

        # IMAGE-STARS-CREDITS-20261107: new orders buy a N-generation
        # PACKAGE. Fulfillment is the durable credit grant (idempotent by
        # order id); the user's later request consumes free/paid entitlement
        # through the normal image path. No provider call happens here.
        pack_size = _pack_size_from_order(order)
        if pack_size is not None:
            existing_lot = await image_credits.lot_for_order(
                db, order.order_id)
            if existing_lot is not None:
                logger.info("[shop-image] pack replay | order=%s",
                            order.order_id)
                return _credit_ref(order.order_id)
            return await _grant_pack(
                db, order, pack_size, bot=bot, bot_user_id=bot_user_id)

        prompt, reply_to_message_id = _prompt_from_order(order)

        asset_id = ""
        if resume_cursor:
            if resume_cursor.startswith(CHECKPOINT_EFFECT_PRODUCED_PREFIX):
                # Restart between production and delivery: re-deliver the SAME
                # durable artifact; never regenerate.
                asset_id = _cursor_asset_id(
                    resume_cursor, CHECKPOINT_EFFECT_PRODUCED_PREFIX)
                if not asset_id:
                    raise ShopEffectFailed(RESUME_MISSING)
            elif resume_cursor.startswith(
                    CHECKPOINT_EFFECT_DELIVERING_PREFIX):
                # Durable pre-send marker: the send may already have happened
                # and its receipt may be missing. A second send is forbidden
                # until the delivery is confirmed; otherwise end honestly with
                # refund_attention/support (never a blind duplicate image).
                asset_id = _cursor_asset_id(
                    resume_cursor, CHECKPOINT_EFFECT_DELIVERING_PREFIX)
                if not asset_id:
                    raise ShopEffectFailed(RESUME_MISSING)
                confirmed = await _delivered_artifact_ref(
                    db, chat_id, asset_id)
                if confirmed:
                    logger.info("[shop-image] delivery confirmed by artifact "
                                "receipt | order=%s | asset=%s",
                                order.order_id, asset_id)
                    return confirmed
                logger.warning("[shop-image] delivery outcome unknown — no "
                               "second send | order=%s | asset=%s",
                               order.order_id, asset_id)
                raise ShopEffectFailed(DELIVERY_UNKNOWN)
            else:
                raise ShopEffectFailed(RESUME_MISSING)

        if asset_id:
            production = _resume_production(
                order, asset_id, action_key,
                reply_to_message_id=reply_to_message_id)
        else:
            # Fresh paid provider call through the existing image service.
            production = await image_generation.produce_artifact(
                bot, chat_id, prompt,
                reply_to_message_id=reply_to_message_id,
                correlation_id=action_key, source="tool",
                user_id=order.buyer_user_id, db=db,
                run_id=action_key, action_id="shop",
                payment_entitlement=True,
                effect_key=effect_key_for(order.order_id, action_key))
            if (not production.deliverable or production.artifact is None
                    or not production.result.ok):
                logger.warning("[shop-image] provider did not produce | "
                               "order=%s | reason=%s", order.order_id,
                               production.result.reason)
                raise ShopEffectFailed(PROVIDER_FAILED)
            asset_id = production.artifact.asset_id
            # Durable progress before delivery: a crash here resumes delivery
            # of this artifact instead of a refund or a second image.
            if checkpoint is not None:
                saved = await checkpoint(
                    f"{CHECKPOINT_EFFECT_PRODUCED_PREFIX}{asset_id}")
                if not saved:
                    raise ShopEffectFailed(CHECKPOINT_UNWRITABLE)

        # F1: durable marker IMMEDIATELY before the external send. If the
        # process dies during/after the send and the receipt write is lost, a
        # restart sees this marker and must not resend the same artifact.
        if checkpoint is None:
            raise ShopEffectFailed(CHECKPOINT_UNWRITABLE)
        if not await checkpoint(
                f"{CHECKPOINT_EFFECT_DELIVERING_PREFIX}{asset_id}"):
            raise ShopEffectFailed(CHECKPOINT_UNWRITABLE)

        owner_id = (bot_user_id if bot_user_id is not None
                    else getattr(bot, "id", None))
        delivery = await image_generation.deliver_artifact(
            bot, production, reply_to_message_id=reply_to_message_id,
            db=db, bot_user_id=owner_id, source_feature="shop")
        if not delivery.ok:
            logger.warning("[shop-image] delivery failed | order=%s | "
                           "reason=%s", order.order_id, delivery.reason)
            raise ShopEffectFailed(DELIVERY_FAILED)
        artifact = delivery.media_artifact or production.artifact
        if artifact is None:
            raise ShopEffectFailed(DELIVERY_FAILED)
        logger.info("[shop-image] delivered | order=%s | asset=%s | "
                    "message=%s", order.order_id, artifact.asset_id,
                    delivery.tg_message_id)
        return _artifact_ref(artifact.asset_id)

    handler.timeout_seconds = _timeout_hint()
    return handler


__all__ = [
    "ARTIFACT_REF_PREFIX",
    "build_image_generation_handler",
    "effect_key_for",
]
