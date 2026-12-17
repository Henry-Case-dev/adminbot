"""EPIC-LIVING-PERSONALITY §7/§8.1 — реальные исполнители товаров магазина.

Два обработчика, зарегистрированные через существующий
``services.shop_execution.register_effect``:

* ``moderation`` — собирает проверенное намерение из замороженного заказа,
  повторно проверяет цель/права бота и публикует нативный опрос через
  ``services.shop_vote_lifecycle``;
* ``personality_vote`` — публикует отдельный нативный опрос за коллективную
  смену личности; применение происходит только после положительного
  результата в том же жизненном цикле.

Исполнитель НЕ исполняет модерацию и не меняет личность сразу: оплата даёт
право на публикацию предложения, а эффект — только после голосования и
повторной проверки grant. Никакого второго планировщика/очереди здесь нет:
durable ``shop_order_execute`` worker уже проверил gate и списал grant, а
дальнейшая жизнь опроса идёт durable-строками v55.
"""
from __future__ import annotations

import logging
from dataclasses import replace

from services import shop_moderation_intent as moderation
from services import shop_vote_conditions as conditions
from services import shop_votes as votes
from services.shop_catalog import (
    AuthorizationSource,
    MODERATION_MAX_LOGICAL_TERM_SECONDS,
    ProductKey,
)
from services.shop_execution import (
    CHECKPOINT_EFFECT_PENDING_PREFIX,
    ShopEffectFailed,
)
from services.shop_orders import OrderStatus
from services.shop_outcome_reaction import OUTCOME_STARTED
from services.shop_vote_lifecycle import ShopVoteLifecycle

logger = logging.getLogger(__name__)

PAYMENT_REQUIRED = "payment_required"
CHAT_REQUIRED = "chat_required"
INTENT_MISSING = "intent_missing"
TARGET_INVALID = "target_invalid"
DELIVERY_UNKNOWN = "delivery_unknown"
PUBLISH_FAILED = "publish_failed"


def _assert_authorized(order) -> None:
    """Заказ уже оплачен/авторизован и находится в исполнении."""
    quote = order.quote
    if quote is None:
        raise ShopEffectFailed(PAYMENT_REQUIRED)
    if quote.authorization_source is AuthorizationSource.STARS:
        if order.payment is None:
            raise ShopEffectFailed(PAYMENT_REQUIRED)
    if order.status is not OrderStatus.EXECUTING:
        raise ShopEffectFailed("order_not_executing")


def _checkpoint_cb(checkpoint):
    async def _before(vote_id: str) -> bool:
        if checkpoint is None:
            return False
        return bool(await checkpoint(
            f"{CHECKPOINT_EFFECT_PENDING_PREFIX}{vote_id}"))

    return _before


def _resume_pending(resume_cursor: str, existing) -> str:
    """Резюме ``effect_pending``: доставка уже принята, а не потеряна.

    ``pending`` cursor пишется ДО sendPoll. Если после рестарта строка
    голосования уже опубликована (open) или терминальна, повторный send
    запрещён, но и ``delivery_unknown`` неверен: worker должен оставить заказ
    в ``executing`` и передать расчёт vote lifecycle. ``delivery_unknown``
    остаётся только для незавершённой строки ``publishing`` или отсутствия
    доказательства.
    """
    cursor = str(resume_cursor or "")
    if cursor.startswith(CHECKPOINT_EFFECT_PENDING_PREFIX):
        pending_id = cursor[len(CHECKPOINT_EFFECT_PENDING_PREFIX):]
        if (existing is not None
                and str(existing.vote_id) == pending_id
                and existing.state != votes.VOTE_PUBLISHING):
            return f"pending:{existing.vote_id}"
    raise ShopEffectFailed(DELIVERY_UNKNOWN)


def _vote_policy_snapshot(order) -> dict | None:
    """Verified fixation record frozen in the quote, or None for legacy."""
    quote = getattr(order, "quote", None)
    if quote is None or not isinstance(quote.terms, dict):
        return None
    raw = quote.terms.get("vote_policy_snapshot")
    if raw is None:
        return None
    if not conditions.verify_policy(raw):
        raise ShopEffectFailed("policy_unavailable")
    return dict(raw)


def _frozen_params(order) -> dict:
    quote = order.quote
    if quote is None or not isinstance(quote.terms, dict):
        return {}
    params = quote.terms.get("params")
    return dict(params) if isinstance(params, dict) else {}


def _full_proposal(store: votes.ShopVoteStore, params: dict) -> str:
    """Полный текст предложения: durable-сеанс, затем короткий params."""
    ref = str(params.get("proposal_ref") or "")
    if ref and store is not None:
        session = store.session(ref)
        if session is not None and session.proposal_text:
            return str(session.proposal_text)
    return str(params.get("proposal") or "")


async def _intent_for_order(order, *, store, llm, bot) -> moderation.IntentDraft:
    params = _frozen_params(order)
    capability = str(params.get("capability") or "").strip().lower()
    if capability:
        # Замороженное typed-намерение уже подтверждено до оплаты: повторно
        # проверяем только форму и границы.
        try:
            intent = moderation.validate_frozen_intent(params)
        except moderation.IntentError as exc:
            raise ShopEffectFailed(exc.reason_code) from exc
        if not intent.proposal_text:
            # The full proposal lives in the durable checkout session (or the
            # legacy short params). Grant params are bounded metadata, so the
            # text is restored here instead of being truncated into the quote.
            proposal = _full_proposal(store, params)
            if proposal:
                intent = replace(intent, proposal_text=proposal)
        return intent
    proposal = _full_proposal(store, params)
    if not proposal:
        raise ShopEffectFailed(INTENT_MISSING)
    # Свободный текст без предварительного разбора: LLM выбирает
    # зарегистрированную возможность; личность берётся только из reply,
    # который фиксируется в params до оплаты.
    #
    # Политика явная: воркер использует тот же интерактивный предел разбора
    # (`SHOP_MODERATION_INTENT_DEADLINE_SECONDS`, 20 с), что и путь до оплаты.
    # Это не продуктовый лимит: основной маршрут морозит typed-capability до
    # оплаты, а зависший провайдер не выигрывает от шести минут ожидания.
    # Отдельный длинный бюджет здесь не нужен; при реальной необходимости
    # вызывающий передаст собственный deadline.
    parsed = await moderation.parse_intent(llm, proposal)
    reply = moderation.ReplyTarget(
        user_id=(params.get("target_user_id")
                 if isinstance(params.get("target_user_id"), int) else None),
        username=str(params.get("target_username") or ""),
        name=str(params.get("target_label") or ""),
        message_id=(params.get("message_id")
                    if isinstance(params.get("message_id"), int) else None))
    indefinite = bool(params.get("indefinite")
                      or bool(getattr(order.quote, "indefinite", False)))
    parsed = moderation.ParsedIntent(
        capability=parsed.capability, duration_seconds=parsed.duration_seconds,
        indefinite=indefinite, cadence=parsed.cadence,
        match_media=parsed.match_media,
        schedule=parsed.schedule,
        effect_duration_seconds=parsed.effect_duration_seconds,
        target_ref=parsed.target_ref, target_username=parsed.target_username,
        target_mention=parsed.target_mention, reason=parsed.reason,
        needs_clarification=parsed.needs_clarification,
        question=parsed.question)
    intent, reason, _missing = moderation.build_intent(
        parsed, reply=reply, buyer_user_id=int(order.buyer_user_id),
        fallback_seconds=(None if indefinite else int(
            order.quote.duration_seconds)
            if order.quote and order.quote.duration_seconds else None),
        # The frozen quote may carry a logical term longer than one Telegram
        # sub-interval; validate against the representable logical ceiling, not
        # the per-sub-interval 366-day window.
        max_seconds=MODERATION_MAX_LOGICAL_TERM_SECONDS,
        proposal_text=proposal)
    if intent is None:
        raise ShopEffectFailed(reason or INTENT_MISSING)
    return intent


def _publication_announcer(on_published):
    """Adapt the shop notifier (order, kind) to the lifecycle (order) seam.

    It must be a synchronous scheduler: the notifier schedules the optional
    generation as a background task, so a slow model never extends the effect
    transaction or its lease.
    """
    if on_published is None:
        return None

    def _announce(order) -> None:
        on_published(order, OUTCOME_STARTED)

    return _announce


def build_moderation_handler(*, bot, store: votes.ShopVoteStore,
                             lifecycle: ShopVoteLifecycle, llm=None,
                             on_published=None):
    """Handler ``ProductKey.MODERATION`` (нативная публикация предложения)."""
    announce = _publication_announcer(on_published)

    async def handler(order, *, grant_id, job_id, action_key,
                      resume_cursor: str = "", checkpoint=None):
        del job_id, action_key
        if order.product_key is not ProductKey.MODERATION:
            raise ShopEffectFailed("wrong_product")
        if order.chat_id is None or int(order.chat_id) >= 0:
            raise ShopEffectFailed(CHAT_REQUIRED)
        quote = order.quote
        if quote is None:
            raise ShopEffectFailed(PAYMENT_REQUIRED)
        existing = store.find_by_order(
            order.order_id, int(quote.revision), votes.KIND_MODERATION)
        if resume_cursor:
            return _resume_pending(resume_cursor, existing)
        if existing is not None:
            if existing.state == votes.VOTE_PUBLISHING:
                raise ShopEffectFailed(DELIVERY_UNKNOWN)
            return f"pending:{existing.vote_id}"
        _assert_authorized(order)
        intent = await _intent_for_order(order, store=store, llm=llm,
                                         bot=bot)
        needs_restrict, needs_delete = moderation.capability_needs(
            intent.capability)
        facts = await moderation.verify_target(
            bot, chat_id=int(order.chat_id),
            user_id=intent.target_user_id, needs_restrict=needs_restrict,
            needs_delete=needs_delete,
            buyer_user_id=int(order.buyer_user_id),
            reverse=moderation.is_reverse_capability(intent.capability),
            allow_banned=intent.capability == moderation.CAP_BAN,
            capability=intent.capability,
            # The target may leave between payment and publication; an approved
            # moderation decision is not cancelled by membership lifecycle.
            allow_absent=True)
        if not facts.ok:
            raise ShopEffectFailed(f"target:{facts.reason}")
        if facts.username and not intent.target_username:
            intent = moderation.IntentDraft(
                capability=intent.capability,
                target_user_id=intent.target_user_id,
                target_label=intent.target_label or facts.name,
                target_username=facts.username,
                target_message_id=intent.target_message_id,
                duration_seconds=intent.duration_seconds,
                indefinite=intent.indefinite,
                cadence=intent.cadence,
                match_media=intent.match_media,
                schedule=intent.schedule,
                effect_duration_seconds=intent.effect_duration_seconds,
                reason=intent.reason,
                proposal_text=intent.proposal_text,
                revision=intent.revision)
        document = _vote_policy_snapshot(order)
        result = await lifecycle.publish_moderation(
            order=order, grant_id=str(grant_id), intent=intent,
            target_facts=facts,
            policy_document=document,
            before_send=_checkpoint_cb(checkpoint),
            on_published=announce)
        if not result.ok:
            raise ShopEffectFailed(result.reason or PUBLISH_FAILED)
        logger.info("[shop-vote] moderation published | order=%s | "
                    "vote=%s | executed=%s", order.order_id, result.vote_id,
                    result.executed)
        # Микрогруппа с владельцем-инициатором исполняется сразу: это уже
        # доставка, а не ожидание опроса. Иначе — durable pending.
        return result.ref if result.executed else result.pending_ref

    handler.timeout_seconds = 60.0
    return handler


def build_personality_vote_handler(*, bot, store: votes.ShopVoteStore,
                                   lifecycle: ShopVoteLifecycle,
                                   on_published=None):
    """Handler ``ProductKey.PERSONALITY_VOTE`` (коллективная смена личности)."""
    announce = _publication_announcer(on_published)

    async def handler(order, *, grant_id, job_id, action_key,
                      resume_cursor: str = "", checkpoint=None):
        del job_id, action_key
        if order.product_key is not ProductKey.PERSONALITY_VOTE:
            raise ShopEffectFailed("wrong_product")
        if order.chat_id is None or int(order.chat_id) >= 0:
            raise ShopEffectFailed(CHAT_REQUIRED)
        quote = order.quote
        if quote is None:
            raise ShopEffectFailed(PAYMENT_REQUIRED)
        existing = store.find_by_order(
            order.order_id, int(quote.revision), votes.KIND_PERSONALITY)
        if resume_cursor:
            return _resume_pending(resume_cursor, existing)
        if existing is not None:
            if existing.state == votes.VOTE_PUBLISHING:
                raise ShopEffectFailed(DELIVERY_UNKNOWN)
            return f"pending:{existing.vote_id}"
        _assert_authorized(order)
        params = _frozen_params(order)
        proposal = _full_proposal(store, params)
        if not proposal.strip():
            raise ShopEffectFailed("proposal_missing")
        document = _vote_policy_snapshot(order)
        result = await lifecycle.publish_personality(
            order=order, grant_id=str(grant_id), proposal_text=proposal,
            policy_document=document,
            before_send=_checkpoint_cb(checkpoint),
            on_published=announce)
        if not result.ok:
            raise ShopEffectFailed(result.reason or PUBLISH_FAILED)
        logger.info("[shop-vote] personality published | order=%s | "
                    "vote=%s | executed=%s", order.order_id, result.vote_id,
                    result.executed)
        return result.ref if result.executed else result.pending_ref

    handler.timeout_seconds = 60.0
    return handler


__all__ = [
    "build_moderation_handler", "build_personality_vote_handler",
]
