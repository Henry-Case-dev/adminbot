"""EPIC-LIVING-PERSONALITY §7.1-§7.3 — семантический checkout модерации.

Пользователь описывает действие обычными словами («Ограничить участника на
день», «Удалять новые сообщения два часа», «Удали это»), а не выбирает
технический тип действия и не вводит Telegram user/message id.

Поток:

1. ``describe`` — LLM определяет намерение, адресность и параметры; сервер
   разрешает личность по реальным источникам (reply, @username, display name,
   история участников, алиасы чата, проверенная ссылка на сообщение) через
   ``services.addressee_resolution``, проверяет членство/защиту/права бота и
   считает фактическую цену. Ни reply, ни алиас не обязательны; уточняются
   только реально недостающие параметры, уже установленная цель сохраняется.
2. ``preview`` — человекочитаемый предпросмотр: действие, участник, срок,
   цена, условия и правила голосования. Платёж НЕ создаётся.
3. ``confirm`` — только после этого создаётся заказ/счёт на аутентифицированного
   покупателя; ``cancel``/``edit`` доступны только владельцу сеанса.

Сеанс durable (v55 ``shop_checkout_sessions``) и привязан к паре
``(user_id, chat_id)``; клиентские id/цены/область не принимаются.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from dataclasses import dataclass, field, replace
from types import SimpleNamespace
from typing import Any, Mapping

from services import addressee_resolution as addressees
from services import participant_directory
from services import shop_checkout_claim as checkout_claim
from services import shop_moderation_intent as moderation
from services import shop_vote_conditions as conditions
from services import shop_vote_policy as vote_policy
from services import shop_votes as votes
from services.shop_participation import ParticipationProfileService
from services.shop_commercial_display import offer_price_display
from services.shop_catalog import (
    MODERATION_ACTION_POLICIES,
    MODERATION_ACTION_TITLES,
    MODERATION_CAPABILITY_ACTION,
    OfferChanged,
    PriceState,
    PricingMode,
    ProductKey,
    UnavailableReason,
    moderation_action_key,
    moderation_pricing_action,
    nearest_finite_tier,
    owner_bypass_authorized,
)
from services.shop_panel_store import resolve_panel_tier_wait_seconds
from services.shop_orders import OrderStatus, invoice_sent
from services.shop_service import PurchaseClaimLost, StaleCheckoutMaterial
from services.stars_payments import PriceChangedError, QuoteStaleError
from services.shop_bot_rights import (
    bot_member_rights,
    member_status as _member_status,
)

logger = logging.getLogger(__name__)

INTAKE_PRODUCTS = frozenset({ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE})

#: Callers that do not supply a forum topic (edit/restart internals) keep the
#: stored scope; ``describe`` uses this sentinel to distinguish "no topic" from
#: "topic not enforced".
_THREAD_UNSPECIFIED = object()


def _session_topic_matches(thread_id: int | None, session) -> bool:
    """True when the durable session belongs to the event's forum topic."""
    expected = getattr(session, "thread_id", None)
    try:
        expected = int(expected) if expected is not None else None
    except (TypeError, ValueError):
        return False
    actual = int(thread_id) if thread_id is not None else None
    return actual == expected

#: Окно атомарного pre-claim подтверждения: пока оно активно, второй
#: конкурентный confirm не создаёт второй заказ/счёт.
PURCHASE_CLAIM_SECONDS = 120

#: Пользовательские тексты (§11/§22): без технических reason codes.
STATUS_PREVIEW = "preview"
STATUS_CLARIFICATION = "clarification"
STATUS_UNAVAILABLE = "unavailable"
STATUS_ERROR = "error"
STATUS_NOT_OWNER = "not_owner"
STATUS_EXPIRED = "expired"
STATUS_PURCHASED = "purchased"
STATUS_CANCELLED = "cancelled"
STATUS_NO_ACTION = "no_action"

#: Model/transport failures during a re-parse are not semantic corrections:
#: they must not merge this turn's fresh params into an existing open order.
_TECHNICAL_INTENT_FAILURES = frozenset({"llm_unavailable", "parse_invalid"})

_REASON_TEXT: dict[str, str] = {
    "target_required": (
        "Какой у него ник в чате? Напиши @username, имя или ID — или ответь "
        "на его сообщение."),
    "message_required": (
        "Какое сообщение удалить? Ответь на него или пришли ссылку t.me "
        "на сообщение этого чата."),
    "target_unresolved": "По этому нику не нашёл. Укажи его @username.",
    "target_ambiguous": (
        "Под это имя подходят несколько участников. Кого именно ты имеешь в "
        "виду?"),
    "target_protected": (
        "Владельца чата, администраторов и бота нельзя выбирать целью."),
    "target_admin_immutable": (
        "У этого администратора нельзя изменить права: Telegram не разрешает "
        "боту редактировать его полномочия."),
    "bot_cannot_edit_admin": (
        "У бота нет права изменять администраторов в этом чате, поэтому "
        "действие с этим администратором невозможно."),
    "target_admin_rights_unknown": (
        "Не удалось прочитать права этого администратора. Попробуй позже."),
    "admin_rights_removal_failed": (
        "Не удалось снять права администратора; действие не выполнено."),
    "admin_rights_obligation_unavailable": (
        "Не удалось сохранить обязательство восстановить права "
        "администратора; действие не выполнено."),
    "admin_periodic_not_supported": (
        "Периодическая модерация администратора сейчас недоступна: права "
        "пришлось бы снимать на весь срок повторений."),
    "target_own_bot": (
        "Это действие относится к самому боту: так нельзя. Ничего не "
        "исполнено."),
    "target_self": "Нельзя применить действие к самому себе.",
    "target_not_a_user": (
        "Это не участник-человек (бот или канал), поэтому действие к нему "
        "невозможно. Назови другого участника."),
    "target_not_member": "Этот участник сейчас не в чате.",
    "target_identity_changed": (
        "Пользователь сменил имя или @username. Уточни его текущий "
        "@username или ответь на его сообщение."),
    "target_unresolved_reply": (
        "Не удалось найти по @username. Укажи Telegram ID участника."),
    "target_source_unavailable": (
        "Сейчас не удалось проверить участника. Попробуй позже."),
    "duration_required": (
        "На какой срок? Например: «на день» или «на 2 часа»."),
    # Duration bounds are rendered from the live ProductSpec (below), never
    # from a duplicated constant: the old "1 minute / 7 days" text was false
    # after moderation moved to the platform 30 s .. 366-day window (catalog
    # minimum 60 s for a safe margin above Telegram's permanent band).
    "duration_too_short": "Слишком короткий срок.",
    "duration_too_long": "Слишком длинный срок.",
    "capability_required": (
        "Опиши, что сделать с участником: ограничить, исключить, запретить "
        "вход, удалять сообщения или снять ограничение."),
    "cadence_invalid": "Шаг удаления должен быть целым числом от 1.",
    "cadence_too_large": "Слишком большой шаг удаления. Укажи шаг поменьше.",
    "condition_invalid": (
        "Уточни, сообщения какого типа удалять: фото, видео, документы, "
        "анимации, аудио, голосовые, видеосообщения, стикеры или текст."),
    "condition_not_applicable": (
        "Это условие нельзя применить к выбранному действию. Уточни "
        "действие или условие."),
    "schedule_required": "Укажи, как часто повторять действие.",
    "schedule_invalid": "Не удалось разобрать расписание. Уточни его.",
    "schedule_not_supported": (
        "Периодическое действие поддерживается только для мута и бана."),
    "schedule_indefinite_not_supported": (
        "Периодическое действие требует конечного срока обязательства."),
    "effect_duration_required": (
        "На сколько времени действует одно ограничение при каждом запуске?"),
    "effect_duration_too_short": "Слишком короткое ограничение для одного запуска.",
    "effect_duration_too_long": (
        "Одно ограничение не может превышать нативный предел Telegram; "
        "уменьшите длительность одного эффекта."),
    "unsupported_capability": "Такое действие сейчас не продаётся.",
    "llm_unavailable": (
        "Не удалось разобрать просьбу. Опиши действие чуть иначе."),
    "proposal_empty": "Опиши действие словами.",
    "proposal_missing": "Опиши предлагаемую личность словами.",
    "chat_required": "Этот товар работает только в групповом чате.",
    "chat_not_group": "Этот товар работает только в групповом чате.",
    "chat_not_supergroup": (
        "В этом типе чата временные ограничения недоступны."),
    "bot_cannot_restrict": (
        "У бота нет права ограничивать участников в этом чате."),
    "bot_cannot_delete": "У бота нет права удалять сообщения в этом чате.",
    "bot_rights_unavailable": (
        "Не удалось проверить права бота в этом чате. Попробуй позже."),
    "bot_unavailable": "Не удалось проверить права бота. Попробуй позже.",
    "chat_unavailable": "Чат сейчас недоступен.",
    "target_unavailable": "Не удалось проверить участника. Попробуй позже.",
}

_ACTION_TARGET_QUESTIONS: dict[str, str] = {
    moderation.CAP_MUTE: "Кого замутить? Напиши ник, @username или ID — или ответь на его сообщение.",
    moderation.CAP_KICK: "Кого кикнуть? Напиши ник, @username или ID — или ответь на его сообщение.",
    moderation.CAP_BAN: "Кого забанить? Напиши ник, @username или ID — или ответь на его сообщение.",
    moderation.CAP_DELETE_NEW: "У кого удалять новые сообщения? Напиши ник, @username или ID — или ответь на его сообщение.",
    moderation.CAP_MEDIA_RESTRICT: "Кому запретить медиа? Напиши ник, @username или ID — или ответь на его сообщение.",
    moderation.CAP_MEDIA_ALLOW: "С кого снять запрет медиа? Напиши ник, @username или ID — или ответь на его сообщение.",
    moderation.CAP_UNMUTE: "Кого размутить? Напиши ник, @username или ID — или ответь на его сообщение.",
    moderation.CAP_UNBAN: "Кого разбанить? Напиши ник, @username или ID — или ответь на его сообщение.",
    moderation.CAP_WARN: "Кого предупредить? Напиши ник, @username или ID — или ответь на его сообщение.",
}

_ACTION_DURATION_QUESTIONS: dict[str, str] = {
    moderation.CAP_MUTE: "На какой срок замутить? Например: «на день» или «на 2 часа».",
    moderation.CAP_BAN: "На какой срок забанить? Например: «на день» или «на 2 часа».",
    moderation.CAP_DELETE_NEW: "На какой срок удалять новые сообщения? Например: «на день» или «на 2 часа».",
    moderation.CAP_MEDIA_RESTRICT: "На какой срок запретить медиа? Например: «на день» или «на 2 часа».",
}


def _target_question(capability: str | None = None) -> str:
    return _ACTION_TARGET_QUESTIONS.get(
        str(capability or ""), _REASON_TEXT["target_required"])


def _duration_question(capability: str | None = None) -> str:
    return _ACTION_DURATION_QUESTIONS.get(
        str(capability or ""), _REASON_TEXT["duration_required"])


_UNAVAILABLE_TEXT: dict[str, str] = {
    UnavailableReason.MODULE_DISABLED.value: "Магазин временно недоступен.",
    UnavailableReason.PRODUCT_DISABLED.value: "Услуга сейчас отключена.",
    UnavailableReason.PRICE_MISSING.value: "Цена не задана.",
    UnavailableReason.INVALID_PRICE.value: "Цена настроена некорректно.",
    UnavailableReason.ACTION_PRICE_MISSING.value: (
        "Не настроена цена разового действия."),
    UnavailableReason.INVALID_SCOPE.value: "Услуга доступна только в беседе.",
    UnavailableReason.INVALID_DURATION.value: "Этот срок недоступен.",
    UnavailableReason.INVALID_TIER.value: (
        "Этот срок не входит в доступные тарифы."),
    UnavailableReason.NOT_PERMITTED.value: "Оформление доступно только участникам этого чата.",
    UnavailableReason.SLOT_OCCUPIED.value: (
        "В этом чате уже идёт другое коллективное голосование."),
    UnavailableReason.TARGET_UNAVAILABLE.value: (
        "Не удалось подтвердить участника или действие."),
    UnavailableReason.EXECUTOR_UNAVAILABLE.value: (
        "Услуга временно недоступна."),
    UnavailableReason.VOTE_UNAVAILABLE.value: (
        "Модерация доступна только там, где я могу провести голосование."),
    UnavailableReason.CONFIG_INCOMPLETE.value: (
        "Не удалось прочитать настройки магазина. Попробуй позже."),
    UnavailableReason.CONFIG_PENDING_MIGRATION.value: (
        "Настройки магазина ещё обновляются. Попробуй позже."),
}

#: Specific, honest reasons for a vote that could not be arranged.  The old
#: single «Условия голосования сейчас недоступны» line hid whether the source,
#: the composition, the bot's rights, a real conflict or the model output was
#: the cause (§3 owner requirement: a concrete, justified reason).
_VOTE_REASON_TEXT: dict[str, str] = {
    "policy_unavailable": (
        "Не удалось получить условия голосования: сервис планирования сейчас "
        "недоступен."),
    "chat_facts_unavailable": (
        "Не удалось проверить фактический состав беседы; голосование не "
        "опубликовано. Это временная проблема Telegram — можно повторить."),
    "electorate_unverified": (
        "Не удалось достоверно определить состав беседы для голосования: "
        "источник состава сейчас недоступен."),
    "unpublishable": (
        "В этой беседе недостаточно достижимых голосующих, чтобы собрать "
        "необходимый кворум для такого действия."),
    "quorum_unreachable": (
        "Недостаточно достижимых голосующих, чтобы собрать необходимый "
        "кворум для такого действия."),
    "quorum_below_required": (
        "Предложенный кворум ниже минимального для такого действия."),
    "bot_rights_missing": (
        "У бота нет необходимых прав в этой беседе для проведения "
        "голосования."),
    "bot_rights_unavailable": (
        "Не удалось проверить права бота в этой беседе; голосование не "
        "будет оплачено без подтверждения."),
    "bot_cannot_poll": (
        "У бота нет права создавать опросы в этой беседе, поэтому "
        "голосование не будет оплачено."),
    "bot_cannot_pin": (
        "У бота нет права закреплять сообщения в этой беседе, а опрос "
        "должен быть закреплён; оплата не требуется."),
    "target_not_in_chat": (
        "Участник сейчас не в беседе, поэтому голосование невозможно."),
    "target_not_member": "Участник сейчас не в беседе.",
    "target_banned": "Участник уже заблокирован в беседе.",
    "already_indefinite": "Участник уже ограничен бессрочно.",
    "not_restricted": "Участник сейчас не ограничен; снимать нечего.",
    "message_already_deleted": "Сообщение уже отсутствует или было удалено.",
    "message_not_found": "Сообщение не найдено в беседе.",
    "message_too_old": (
        "Сообщение старше 48 часов: Telegram уже не позволяет его удалить."),
    "message_invalid": "Ссылка указывает на некорректный идентификатор сообщения.",
    "message_undeletable": "Это сообщение Telegram удалить нельзя.",
    "message_outcome_unknown": (
        "Результат удаления пока не подтверждён; повторно продавать его нельзя."),
    "thread_mismatch": "Сообщение относится к другой теме беседы.",
    "shorter_term_requires_confirmation": (
        "Новый срок короче действующего ограничения; укажи срок явно."),
    "partial_cancel_requires_confirmation": (
        "Снятие затрагивает только часть действующего ограничения; уточни "
        "действие."),
    "unsupported_action": "Такое действие сейчас не поддерживается.",
    "indefinite_not_available": (
        "Для этого действия бессрочный вариант недоступен; укажи конечный "
        "срок."),
    "indefinite_authority_required": (
        "Бессрочное ограничение недоступно без отдельного подтверждённого "
        "полномочия."),
    "protected_restriction": (
        "Это ограничение установлено не через магазин; снять его "
        "автоматически нельзя."),
    "target_other_restriction": (
        "Сейчас у участника действует другое ограничение, которое уже "
        "перекрывает это действие. Пока оно не закончится, отдельный запрет "
        "ничего не изменит и не продаётся. Можно выбрать срок, который "
        "продлится дольше действующего ограничения."),
    "duration_required": "Укажи срок действия.",
    "duration_invalid": "Срок действия некорректен.",
    "membership_unverified": (
        "Не удалось проверить участие выбранного человека в беседе."),
    "conflicting_vote": (
        "По этому участнику или действию уже идёт другое голосование."),
    "conflicting_action": (
        "Действующее ограничение уже затрагивает этого участника."),
    "already_restricted_unhandled": (
        "Участник уже ограничен не слабее; повторное действие не требуется."),
    "capability_not_executable": (
        "Такое действие сейчас нельзя провести голосованием."),
    "planner_invalid": "Не удалось определить условия голосования.",
    "input_invalid": "Не удалось подготовить данные для голосования.",
    "policy_bounds_invalid": (
        "Настройки условий голосования в этой беседе некорректны."),
    "notification_below_minimum": (
        "Для такого действия в беседе недоступен необходимый способ "
        "уведомления о голосовании."),
    "notification_unavailable": (
        "Запрошенный способ уведомления о голосовании сейчас недоступен."),
    "pin_not_permitted": (
        "Бот не может закрепить сообщение с голосованием в этой беседе."),
    "reminder_not_allowed": (
        "Напоминание о голосовании сейчас недоступно."),
    "effect_mismatch": (
        "Условия голосования не совпали с выбранным действием; повторите "
        "попытку."),
    "small_chat_mode_invalid": (
        "Не удалось выбрать способ голосования для этой беседы."),
}

#: The same rights failures, phrased for an operation whose actual price is 0.
#: A free owner/zero-price run has no payment or refund to promise.
_FREE_VOTE_REASON_TEXT: dict[str, str] = {
    "bot_rights_unavailable": (
        "Не удалось проверить права бота в этой беседе; голосование не "
        "опубликовано. Это временная проблема — можно повторить."),
    "bot_cannot_poll": (
        "У бота нет права создавать опросы в этой беседе."),
    "bot_cannot_pin": (
        "У бота нет права закреплять сообщения в этой беседе, а опрос "
        "должен быть закреплён."),
}


def _fully_covered_mute_text(disclosure: Mapping, now: float | int) -> str:
    if disclosure.get("mute_indefinite"):
        return (
            "Сейчас у участника бессрочный мут: он уже запрещает и текст, "
            "и медиа. Пока мут не снят, отдельный запрет медиа невозможен "
            "и не продаётся.")
    left = max(0, int(disclosure.get("mute_until") or 0) - int(now))
    return (
        f"Сейчас действует мут ещё {moderation.natural_duration(left)}: "
        "он уже блокирует медиа. Запрет медиа на выбранный срок полностью "
        "поглощается мутом и не продаётся. Укажи срок дольше мута или "
        "дождись его окончания.")


def _vote_reason_text(reason: str, free: bool) -> str:
    """Typed vote-unavailable text, without payment wording when free."""
    if free:
        free_text = _FREE_VOTE_REASON_TEXT.get(reason)
        if free_text:
            return free_text
    return _VOTE_REASON_TEXT.get(reason, "")

#: Failures that can change on a retry without the user re-describing the
#: request (source outage, transient model/provider error).  The typed intent
#: and parameters are kept in the durable session.
_VOTE_REASON_TRANSIENT = frozenset({
    "policy_unavailable", "chat_facts_unavailable", "electorate_unverified",
    "membership_unverified",
    "planner_invalid", "input_invalid",
    "poll_too_short_for_class", "poll_too_long", "min_open_below_class",
    "min_open_exceeds_poll", "early_completion_unprovable",
    "validity_missing_for_urgent", "validity_shorter_than_poll",
    "threshold_invalid", "approval_weaker_than_class",
    "threshold_unsatisfiable", "parameters_contradict", "rationale_missing",
    "notification_below_minimum", "notification_unavailable",
    "reminder_not_allowed", "pin_not_permitted",
})

_ESTABLISHED_KEYS = (
    "action",
    "duration_seconds",
    "indefinite",
    "match_media",
    "cadence",
    "schedule",
    "effect_duration_seconds",
    # A typed unresolved identity is part of the established answer: keeping
    # it across a clarification prevents the same @username from being looked
    # up again and keeps "source unavailable" distinct from "not found".
    "target_username",
    "target_mention",
    "target_label",
    "target_resolution",
    "long_term_mode",
    "requested_duration_seconds",
)


def _meaningful(value) -> bool:
    """A parameter is established only when it carries a real value."""
    return value not in (None, "", False, 0, [], {})


def _params_from_parsed(parsed) -> dict[str, Any]:
    values = {
        "action": getattr(parsed, "capability", ""),
        "duration_seconds": getattr(parsed, "duration_seconds", None),
        "indefinite": getattr(parsed, "indefinite", False),
        "match_media": getattr(parsed, "match_media", ""),
        "cadence": getattr(parsed, "cadence", None),
        "schedule": getattr(parsed, "schedule", None),
        "effect_duration_seconds": getattr(
            parsed, "effect_duration_seconds", None),
    }
    # Only a *failed because unavailable* identity is carried: its typed
    # status is the honest answer, and re-running the same query cannot
    # produce a different result until the source recovers.
    if str(getattr(parsed, "target_resolution", "") or "") == \
            "source_unavailable":
        values["target_username"] = getattr(parsed, "target_username", "")
        values["target_mention"] = getattr(parsed, "target_mention", "")
        values["target_resolution"] = "source_unavailable"
    return {key: value for key, value in values.items()
            if _meaningful(value)}


def _params_from_intent(intent) -> dict[str, Any]:
    values = {
        "action": getattr(intent, "capability", ""),
        "duration_seconds": getattr(intent, "duration_seconds", None),
        "indefinite": getattr(intent, "indefinite", False),
        "match_media": getattr(intent, "match_media", ""),
        "cadence": getattr(intent, "cadence", None),
        "schedule": getattr(intent, "schedule", None),
        "effect_duration_seconds": getattr(
            intent, "effect_duration_seconds", None),
        "long_term_mode": getattr(intent, "long_term_mode", ""),
        "requested_duration_seconds": getattr(
            intent, "requested_duration_seconds", None),
    }
    return {key: value for key, value in values.items()
            if _meaningful(value)}


#: Every durable/parameter key that can carry a participant identity.  One
#: list is used when the old addressee must be dropped: a rejected target must
#: not leak back through a nested ``params`` mapping or a stale plan echo.
_TARGET_IDENTITY_PARAM_KEYS = frozenset({
    "target_user_id", "target_username", "target_mention", "target_label",
    "target_message_id", "message_id", "target_ref", "target_resolution",
})


def _without_target_identity(params: Mapping | None) -> dict[str, Any]:
    """Drop stored target identity from carried parameters."""
    return {key: value for key, value in (params or {}).items()
            if key not in _TARGET_IDENTITY_PARAM_KEYS}


def _normalized_name(value) -> str:
    return " ".join(str(value or "").split()).casefold()


def _has_explicit_target(parsed, *, roster=None, reply=None) -> bool:
    """True when the message parse itself carries usable target evidence.

    A ``target_ref`` is a roster handle chosen by the model, not a verified
    identity: an invented handle must not suppress the first semantic read
    (L1) of the same message.  Live P3 (journey14) returned ``"p20"`` for a
    message that said ``@u6003``; treating that handle as evidence skipped the
    L1 fallback and lost the valid target.  Identity keys (numeric id, typed
    resolution, username, display name) are evidence in their own right.
    """
    if getattr(parsed, "target_user_id", None) is not None:
        return True
    if str(getattr(parsed, "target_resolution", "") or ""):
        return True
    if str(getattr(parsed, "target_username", "") or "").strip():
        return True
    mention = str(getattr(parsed, "target_mention", "") or "").strip()
    if mention:
        # A display name is a model paraphrase of what the user said.  It is
        # identity evidence when it matches a roster identity; an inflected
        # form («Сергея» for «Сергей») must not suppress the L1 read that
        # carries the name the model could resolve.
        if roster is None or roster.find_exact(mention):
            return True
    # A model ``target_ref`` is never identity evidence: only server-resolved
    # identity, a typed direct key or a grounded target fragment counts.
    return False


def _current_participant_id(candidate):
    if (candidate and not candidate.is_bot
            and candidate.membership_status not in ("left", "kicked")):
        return candidate.user_id
    return None


def _grounded_fresh_target(parsed, *, text: str, reply, roster, bot=None):
    """Drop a selected target the current turn does not name.

    After a rejected target the durable checkout has no addressee.  The
    specialized parser can still repeat the rejected roster ref when only the
    term changes, or choose one from the older conversation.  Only the current
    message (or the exact participant the user replied to) is fresh evidence.
    A username or display name typed by the user grounds the parser's
    selection; an unmentioned ref does not.
    """
    ref = str(getattr(parsed, "target_ref", "") or "").strip()
    user_id = getattr(parsed, "target_user_id", None)
    if user_id is None and ref in ("", "reply"):
        # Not a selected identity: an unresolved name/status is left to the
        # normal clarification path so its honest reason survives.
        return parsed
    if user_id is not None:
        # A Telegram id the user typed in this answer («6003», «ID 6003») is a
        # formal identity key from their own words, never a stale re-selection.
        typed_numbers = re.findall(r"\d+", str(text or ""))
        if any(token == str(int(user_id)) for token in typed_numbers):
            return parsed
    if reply is not None and not bool(getattr(reply, "is_bot", False)):
        if ref == "reply":
            return parsed
        reply_id = getattr(reply, "user_id", None)
        if reply_id is not None:
            if user_id is not None and int(user_id) == int(reply_id):
                return parsed
            reply_username = str(
                getattr(reply, "username", "") or "").strip().lstrip("@")
            parsed_username = str(
                getattr(parsed, "target_username", "") or "").strip().lstrip("@")
            if (reply_username and parsed_username
                    and reply_username.casefold() == parsed_username.casefold()):
                return parsed
    candidate = moderation.candidate_for_target(parsed, roster)
    if candidate is not None:
        if reply is not None and not bool(getattr(reply, "is_bot", False)):
            reply_id = getattr(reply, "user_id", None)
            if (reply_id is not None and candidate.user_id is not None
                    and int(candidate.user_id) == int(reply_id)):
                return parsed
        if moderation.candidate_named_in_text(candidate, text, bot=bot):
            return parsed
    if moderation.target_named_in_text(
            moderation.ReplyTarget(
                username=str(getattr(parsed, "target_username", "") or ""),
                name=str(getattr(parsed, "target_mention", "") or "")),
            text, roster=roster, bot=bot):
        return parsed
    return replace(parsed, target_ref="", target_username="",
                   target_mention="", target_user_id=None,
                   target_resolution="")


def _reply_matches_carried(reply, carried: Mapping | None) -> bool:
    """True only for an exact live reply to the carried identity.

    A reply to the bot's own question (or any other bot), a mismatched person
    and a display-name-only mention are not new identity evidence.
    """
    if reply is None or bool(getattr(reply, "is_bot", False)):
        return False
    data = carried if isinstance(carried, Mapping) else {}
    token = str(data.get("target_username") or "").strip().lstrip("@")
    reply_username = str(getattr(reply, "username", "") or "").strip().lstrip("@")
    if token and reply_username and token.casefold() == reply_username.casefold():
        return True
    mention = _normalized_name(data.get("target_mention"))
    return bool(mention and _normalized_name(getattr(reply, "name", "")) == mention)


def _has_new_target_evidence(parsed, *, reply, roster,
                             carried: Mapping | None,
                             identity_expected: bool = False) -> bool:
    """Does this turn carry resolver-verified identity evidence?

    Only canonical resolution, a real roster ref or an explicit live reply
    counts.  A model-supplied display-name mention and a reply to the bot's own
    question do not.  While the checkout is explicitly asking for the target,
    replying to a real participant is itself the explicit answer and must not
    be rejected because it does not string-match the previously unresolved
    name.
    """
    if getattr(parsed, "target_user_id", None) is not None:
        return True
    status = str(getattr(parsed, "target_resolution", "") or "")
    if status and status != "source_unavailable":
        return True
    ref = str(getattr(parsed, "target_ref", "") or "").strip()
    if ref and ref != "reply":
        if roster is not None and callable(getattr(roster, "get", None)) \
                and roster.get(ref) is not None:
            return True
    if reply is not None and not bool(getattr(reply, "is_bot", False)):
        if identity_expected and getattr(reply, "user_id", None) is not None:
            return True
        if _reply_matches_carried(reply, carried):
            return True
    return False


def _canonical_media_filter(value) -> str:
    """Canonical message-kind tokens for a structured L1 media filter.

    The L1 plan may join several kinds with an underscore (live P2 evidence:
    ``"photo_video"``), while the specialized intent enum uses one token or a
    comma-separated set.  This is a formal protocol normalization against the
    existing enum, not phrase matching.  A single valid kind (including
    ``video_note``) is kept unchanged; an unknown token is kept as-is so the
    intent builder still refuses it instead of silently broadening a request.
    """
    raw = str(value or "").strip().lower()
    if not raw or raw in moderation.MATCH_MEDIA_VALUES:
        return raw
    parts = tuple(part for part in raw.split("_") if part)
    if (len(parts) > 1
            and all(part in moderation.MATCH_MEDIA_VALUES for part in parts)):
        return ",".join(parts)
    return raw


def _apply_established(parsed, params: Mapping | None, *, reply=None,
                       roster=None, identity_expected: bool = False):
    """Fill *only* fields the current message left empty from established ones.

    Newly parsed values always win: a clarification answer may change a
    parameter, while an answer that addresses one question must not erase the
    others already agreed by the user.
    """
    if not isinstance(params, Mapping) or not params:
        return parsed
    action = str(params.get("capability")
                 or params.get("action") or "").strip().lower()
    action = moderation.canonical_checkout_action(action)
    if action not in moderation.MODERATION_CAPABILITIES:
        # A service label or a model-invented action is not a capability id.
        # Keep the specialized parser as the only source of the action when
        # the plan field is not a real moderation capability.
        action = ""
    duration = conditions.int_or_none(params.get("duration_seconds"))
    effect = conditions.int_or_none(params.get("effect_duration_seconds"))
    cadence = conditions.int_or_none(params.get("cadence"))
    media = _canonical_media_filter(params.get("match_media"))
    schedule = params.get("schedule")
    current_duration = getattr(parsed, "duration_seconds", None)
    current_schedule = getattr(parsed, "schedule", None)
    current_effect = getattr(parsed, "effect_duration_seconds", None)
    updates = dict(
        capability=(str(getattr(parsed, "capability", "") or "") or action),
        duration_seconds=(current_duration if current_duration is not None
                          else duration),
        indefinite=bool(getattr(parsed, "indefinite", False)
                        or params.get("indefinite")),
        match_media=_canonical_media_filter(
            str(getattr(parsed, "match_media", "") or "") or media),
        cadence=(getattr(parsed, "cadence", None) or cadence
                 or getattr(parsed, "cadence", None)),
        schedule=(current_schedule if current_schedule is not None
                  else (dict(schedule) if isinstance(schedule, Mapping)
                        else None)),
        effect_duration_seconds=(current_effect if current_effect is not None
                                 else effect),
        long_term_mode=(str(getattr(parsed, "long_term_mode", "") or "")
                        or str(params.get("long_term_mode") or "")),
        requested_duration_seconds=(
            getattr(parsed, "requested_duration_seconds", None)
            or conditions.int_or_none(
                params.get("requested_duration_seconds"))),
    )
    # A typed "identity source unavailable" answer survives a clarification
    # until the new turn supplies resolver-verified identity (canonical
    # resolution, a real roster ref or an exact matching live reply).  A
    # display-name mention or a reply to the bot's own question is not proof
    # of a new target; restoring the typed status prevents both "not found"
    # and the fabricated "owner/admin/bot cannot be the target" branch.
    restore_target = (
        str(params.get("target_resolution") or "") == "source_unavailable"
        and not str(getattr(parsed, "target_username", "") or "").strip()
        and not _has_new_target_evidence(
            parsed, reply=reply, roster=roster, carried=params,
            identity_expected=identity_expected))
    if restore_target:
        updates.update({
            "target_username": str(params.get("target_username") or ""),
            "target_mention": str(params.get("target_mention") or ""),
            "target_resolution": "source_unavailable",
        })
    return replace(parsed, **updates)


def _apply_structured_term(parsed, *, established_params: Mapping | None):
    """Apply the structured L1/panel term as the turn's canonical duration.

    The first semantic read (L1 plan) carries typed temporal values.  They
    must reach the specialized parser exactly, without a second guess from a
    paraphrased description: live P2 evidence produced
    ``duration_seconds=172800`` in L1, while the panel handoff passed only
    "запретить присылать фото и видео" and the parser asked for the term again.

    Precedence:
    * fresh explicit structured indefinite wins over any finite/stored term;
    * fresh explicit structured duration wins over a stored/parsed term;
    * an explicit duration parsed from the current user text is kept when no
      structured term was supplied (a new user term supersedes the prior one);
    * nothing is invented: an absent structured term stays absent and the
      existing parser/clarification contract still asks.

    The panel draft's display selection is deliberately *not* an authority
    here: the existing panel contract asks when the current description did
    not itself establish a term (and the L1 plan is the structured read of
    that description).
    """
    structured_indefinite = False
    structured_duration = None
    if isinstance(established_params, Mapping):
        structured_indefinite = bool(established_params.get("indefinite"))
        structured_duration = conditions.int_or_none(
            established_params.get("duration_seconds"))
    if structured_indefinite:
        return replace(parsed, indefinite=True, duration_seconds=None)
    if structured_duration is not None and int(structured_duration) > 0:
        # A fresh finite term also clears an inherited indefinite flag.
        return replace(parsed, indefinite=False,
                       duration_seconds=int(structured_duration))
    return parsed


def is_target_scoped_missing(values: Any) -> bool:
    """True for the generic ``target`` code and every typed ``target*`` code."""
    return any(
        str(item) == "target" or str(item).startswith("target")
        for item in (values or ()))


def numeric_user_id_token(text: Any) -> str:
    """Return a bare formal Telegram user-id token, or ``""``.

    A whole message made of ASCII decimal digits is a formal identifier only
    when the checkout state already waits for the participant; callers own
    that state check.  Positive id within the platform bound mirrors the
    numeric identifier rule in ``shop_moderation_intent``; surrounding words,
    mixed scripts, signs and batches of several numbers are not one id.
    """
    token = " ".join(str(text or "").split())
    if not token or not token.isascii() or not token.isdigit():
        return ""
    try:
        value = int(token)
    except ValueError:      # pragma: no cover - guarded by isdigit
        return ""
    if value <= 0 or value > 2 ** 52:
        return ""
    return token


def has_source_unavailable_target(session_or_intent: Any) -> bool:
    """True when the checkout holds a typed source-unavailable pending target."""
    intent = getattr(session_or_intent, "intent", session_or_intent)
    if not isinstance(intent, Mapping):
        return False
    if str(intent.get("target_resolution") or "") == "source_unavailable":
        return True
    params = intent.get("params")
    return (isinstance(params, Mapping)
            and str(params.get("target_resolution") or "")
            == "source_unavailable")


def _missing_category(value: Any) -> str:
    """Coarse parameter category for no-progress comparison.

    ``target``/``target_protected``/``target_unresolved`` are the same missing
    parameter with different failure wording; a repeated target question is
    not progress.  ``duration``/``duration_too_long`` likewise.
    """
    token = str(value or "")
    if is_target_scoped_missing((token,)):
        return "target"
    if token.startswith("duration"):
        return "duration"
    return token


@dataclass(frozen=True)
class IntakeOutcome:
    status: str
    session_id: str = ""
    text: str = ""
    question: str = ""
    missing: tuple[str, ...] = ()
    preview: Mapping[str, Any] = field(default_factory=dict)
    order_id: str = ""
    invoice_sent: bool = False
    free_authorized: bool = False
    revision: int = 0
    reason: str = ""
    #: True when the failure can clear on a retry (source/model outage) and
    #: the durable typed intent already exists. UI stages then keep accepting
    #: the next message instead of discarding the checkout.
    retryable: bool = False
    #: Stable read-only fingerprint of the durable collecting state (params,
    #: normalized missing category, question, preview).  Handlers use it to
    #: distinguish a real clarification answer from a no-op repeat.
    progress_key: str = ""
    #: Revision the parse actually wrote to the durable session (0 when the
    #: outcome did not persist a row).  A no-progress handler uses it as the
    #: CAS guard for restoring the pre-turn snapshot without clobbering a
    #: concurrent writer.
    written_revision: int = 0


def _human(seconds: int | None) -> str:
    value = int(seconds or 0)
    if value and value % 86400 == 0:
        # A whole number of days is a day term, not an hour label.  The old
        # "N ч (сут.)" text mislabelled 1 day / 7 days as hours and was shown
        # verbatim to the user in vote previews and tariff questions.  No
        # trailing dot here: callers add the sentence punctuation themselves.
        return f"{value // 86400} сут"
    if value and value % 3600 == 0:
        return f"{value // 3600} ч"
    if value and value % 60 == 0:
        return f"{value // 60} мин"
    return f"{value} с"


def _duration_label(seconds: int | None) -> str:
    """Compact term for a user-facing range ("30 с", "1 мин", "366 дней")."""
    value = int(seconds or 0)
    if value and value % 86400 == 0:
        days = value // 86400
        tail = days % 10
        if 11 <= days % 100 <= 14:
            word = "дней"
        elif tail == 1:
            word = "день"
        elif 2 <= tail <= 4:
            word = "дня"
        else:
            word = "дней"
        return f"{days} {word}"
    if value and value % 3600 == 0:
        return f"{value // 3600} ч"
    if value and value % 60 == 0:
        return f"{value // 60} мин"
    return f"{value} с"


def duration_bounds_text(spec, code: str) -> str:
    """Honest bounds text from the configured ProductSpec, not constants."""
    if code == "duration_too_short":
        return ("Слишком короткий срок. Минимум — "
                f"{_duration_label(spec.min_duration_seconds)}.")
    if code == "duration_too_long":
        maximum = (spec.max_term_seconds
                   if getattr(spec, "max_term_seconds", None) is not None
                   else spec.max_duration_seconds)
        if maximum is None:
            return "Слишком длинный срок."
        return ("Слишком длинный срок. Максимум — "
                f"{_duration_label(maximum)}.")
    return _REASON_TEXT.get(code, "Опиши действие иначе.")


def _unresolved_target_text(parsed, reason: str = "",
                            carried: Mapping | None = None,
                            capability: str | None = None,
                            *, action_specific: bool = False) -> str:
    """Identity clarification in increasing specificity.

    The server resolves autonomously first; this text only asks for what is
    genuinely still missing, in the fixed order nickname → @username →
    Telegram id, accepting a correct reply at any step.  A typed unavailable
    source is never reported as "participant not found".
    """
    carried = carried if isinstance(carried, Mapping) else {}
    # Use only this turn's explicit identity words for the label; a carried
    # old target must not be presented as the identity the user just named
    # (for example after a hallucinated ref).
    username = str(getattr(parsed, "target_username", "") or "").strip()
    mention = " ".join(str(getattr(parsed, "target_mention", "") or "").split())
    status = (str(getattr(parsed, "target_resolution", "") or "")
              or str(carried.get("target_resolution") or ""))
    unavailable = (reason in ("target_source_unavailable", "target_unavailable")
                   or status in ("source_unavailable", "target_unavailable"))
    if reason == "target_ambiguous":
        return ("Возможны несколько участников. Кого ты имеешь в виду? "
                "Напиши @username или Telegram ID либо ответь на сообщение участника.")
    elif unavailable:
        text = _REASON_TEXT["target_source_unavailable"]
    elif reason == "target_not_member":
        text = _REASON_TEXT["target_not_member"]
    elif reason == "target_not_a_user":
        text = _REASON_TEXT["target_not_a_user"]
    elif reason == "target_identity_changed":
        text = _REASON_TEXT["target_identity_changed"]
    elif username:
        text = ("Не удалось найти по @%s. Укажи Telegram ID участника."
                % username.lstrip("@"))
    elif mention:
        text = ("По этому нику не нашёл. Напиши точный ник, как он в чате, "
                "или @username. Если и это не подойдёт, пришли Telegram ID.")
    else:
        text = (_target_question(capability) if action_specific
                else "Какой у него ник в чате?")
    label = mention or (f"@{username.lstrip('@')}" if username else "")
    if label and label.casefold() not in text.casefold():
        text += " Ты назвал: «%s»." % label
    # A correct reply to the participant's message is accepted at every step.
    if "ответь" not in text.casefold():
        text += " Или ответь на его сообщение."
    return text


def _alias_records(raw) -> dict[str, str]:
    """Normalize ``{user_id: name}``; non-numeric keys are not identities."""
    out: dict[str, str] = {}
    for uid, name in dict(raw or {}).items():
        try:
            key = str(int(uid))
        except (TypeError, ValueError):
            continue
        text = str(name or "").strip()
        if text:
            out[key] = text
    return out


def _offer_price_xtr(offer) -> int | None:
    """The actual numeric price, or None when it is missing/unknown.

    Never coerce a missing price to 0: 0 is a real free price, while a missing
    value must not become a free authorization by default.
    """
    raw = getattr(offer, "price_xtr", None)
    if raw is None or isinstance(raw, bool):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _price_text(offer) -> str:
    """The real configured/effective public price of the offer.

    Owner-free changes only the payable amount; the public price stays
    truthful and a separate compact privilege line explains the personal
    waiver (owner directive 2026-12-14 §2).  Missing/invalid configuration is
    never shown as free.
    """
    return offer_price_display(offer).public_label


def _privilege_text(offer) -> str:
    return offer_price_display(offer).privilege_label


def _owner_free(offer) -> bool:
    """Server-resolved owner-free privilege, never a client/chat-title claim."""
    return owner_bypass_authorized(offer)


def _offer_is_free(offer) -> bool:
    """The actual payable amount for this buyer is zero.

    Free is the server price (owner privilege, action free rule or a zero
    tariff), not a client/chat-title claim.
    """
    if offer is None:
        return False
    if _owner_free(offer):
        return True
    try:
        return int(getattr(offer, "price_xtr", None) or 0) <= 0
    except (TypeError, ValueError):
        return False


def _cancelled_text(free: bool) -> str:
    del free
    return "Отменено."


def _stale_text(free: bool, *, price: bool = False) -> str:
    del free
    head = ("Цена изменилась. Обнови карточку и подтверди заново"
            if price else
            "Условия изменились. Проверь карточку и подтверди ещё раз")
    return head + "."


def _conflict_material(offer) -> dict | None:
    """The material conflict facts the fingerprint hashes (no IDs/time)."""
    conflict = getattr(offer, "conflict", None)
    if conflict is None:
        return None
    state = getattr(conflict, "state", "")
    return {
        "state": str(getattr(state, "value", state) or ""),
        "revision": int(getattr(conflict, "revision", 0) or 0),
        "holder": str(getattr(conflict, "holder_order_id", "") or ""),
        "bid": int(getattr(conflict, "current_bid_xtr", 0) or 0),
    }


#: Durable-only preview keys: they drive the fingerprint/diff but must never be
#: part of an API/client response (raw params, timers, previous material).
_INTERNAL_PREVIEW_KEYS = frozenset({"material", "previous", "vote_rules"})

_MATERIAL_LABELS: tuple[tuple[str, str], ...] = (
    ("product", "условия"),
    ("proposal", "предложение"),
    ("params", "цель и условия"),
    ("duration_seconds", "срок"),
    ("offer_duration", "срок"),
    ("offer_indefinite", "срок"),
    ("offer_tier_id", "тариф"),
    ("price_xtr", "стоимость"),
    ("effective_price_xtr", "публичная стоимость"),
    ("base_price_xtr", "базовая стоимость"),
    ("free_reason", "основание бесплатности"),
    ("restriction_state", "ограничение"),
    ("restriction_revision", "ограничение"),
    ("authorization", "условия"),
    ("conflict", "конфликт"),
    ("policy_id", "условия голосования"),
)


def _material_change_note(stored_material: Mapping | None,
                          current_material: Mapping | None) -> str:
    """Concrete reason for a fingerprint change, using the exact hashed facts.

    ``preview_fingerprint`` hashes ``_material_payload``; this function diffs
    the same payload, so every field that can invalidate a card is explainable
    by construction (no second, divergent material model).  Ticking seconds,
    internal pricing revisions and price-kind labels are not part of the
    payload at all: they never demand a reconfirmation.
    """
    if not isinstance(stored_material, Mapping) or \
            not isinstance(current_material, Mapping):
        return ""
    changed: list[str] = []

    def _params_labels(old, new) -> list[str]:
        if not isinstance(old, Mapping) or not isinstance(new, Mapping):
            return ["цель и условия"] if old != new else []
        labels: list[str] = []
        for key in sorted(set(old) | set(new)):
            if old.get(key) == new.get(key):
                continue
            if key in ("duration_seconds", "indefinite"):
                labels.append("срок")
            elif key in ("target_user_id", "message_id", "capability",
                         "action"):
                labels.append("цель и условия")
            else:
                labels.append("условия")
        return labels

    for key, label in _MATERIAL_LABELS:
        if stored_material.get(key) == current_material.get(key):
            continue
        if key == "params":
            changed.extend(_params_labels(stored_material.get("params"),
                                          current_material.get("params")))
        else:
            changed.append(label)
    # Any future payload key without a label still must not produce a generic
    # stale: name the commercial conditions as the safe fallback.
    known = {key for key, _ in _MATERIAL_LABELS}
    extra = set(stored_material) | set(current_material)
    if extra - known:
        changed.append("условия")
    return ", ".join(dict.fromkeys(changed))


def _stored_session_free(session) -> bool:
    """The free state the durable card actually showed (fail closed to paid)."""
    preview = getattr(session, "preview", None)
    if not isinstance(preview, Mapping):
        return False
    if "free" in preview:
        return bool(preview.get("free"))
    value = preview.get("price_xtr")
    if value is None:
        return False
    try:
        return int(value) <= 0
    except (TypeError, ValueError):
        return False


def _fixed_action_price_text(intent) -> str:
    """Name the exact one-shot action whose own price is not configured.

    A duration tariff grid is not a compatible price for a fixed-only action.
    The admin setting is per action, so the refusal must name that action and
    the real place to fix it instead of the generic "цена настроена
    некорректно".
    """
    capability = str(getattr(intent, "capability", "") or "")
    action_key = MODERATION_CAPABILITY_ACTION.get(capability, capability)
    if MODERATION_ACTION_POLICIES.get(action_key) != "fixed_only":
        return ""
    title = MODERATION_ACTION_TITLES.get(action_key, "это действие")
    return f"Для действия «{title}» сейчас не настроена цена."


#: Formal field ids for the editable preview card. Labels are UI text; ids are
#: the stable contract used in callback data and in ``edit_field``.
EDIT_FIELD_TARGET = "target"
EDIT_FIELD_DURATION = "duration"
EDIT_FIELD_ACTION = "action"
EDIT_FIELD_PROPOSAL = "proposal"

EDIT_FIELDS: dict[ProductKey, tuple[tuple[str, str], ...]] = {
    ProductKey.MODERATION: (
        (EDIT_FIELD_TARGET, "Изменить адресата"),
        (EDIT_FIELD_DURATION, "Изменить срок"),
        (EDIT_FIELD_ACTION, "Изменить действие"),
    ),
    ProductKey.PERSONALITY_VOTE: (
        (EDIT_FIELD_PROPOSAL, "Изменить предложение"),
        (EDIT_FIELD_DURATION, "Изменить срок"),
    ),
}


def _canonical_fingerprint_params(params: Mapping[str, Any], *,
                                  indefinite: bool) -> dict[str, Any]:
    """Canonical typed params for the stable card fingerprint.

    The same proposal must hash identically across the first preview, a
    durable refresh and the confirm boundary.  Internal aliases for the same
    action (``ban``/``permanent_ban``) and the two spellings of "no finite
    term" (``None``/``0``/absent) are therefore normalized.  Only the
    semantic term is kept: raw remaining seconds are not a card condition.
    """
    clean = dict(params or {})
    raw_capability = (clean.get("capability") or clean.get("action_key")
                      or clean.get("action"))
    if raw_capability:
        canonical = MODERATION_CAPABILITY_ACTION.get(
            str(raw_capability), str(raw_capability))
        canonical = moderation_pricing_action(canonical) or canonical
        clean["capability"] = canonical
        clean.pop("action_key", None)
        clean.pop("action", None)
    if indefinite:
        clean["indefinite"] = True
        clean.pop("duration_seconds", None)
    else:
        if not clean.get("indefinite"):
            clean.pop("indefinite", None)
        try:
            raw_seconds = clean.get("duration_seconds")
            seconds = int(raw_seconds) if raw_seconds is not None else 0
        except (TypeError, ValueError):
            seconds = 0
        if seconds > 0:
            clean["duration_seconds"] = seconds
        else:
            clean.pop("duration_seconds", None)
    # Display-only identity fields are not material: the numeric target id is
    # the identity, a username/display-name rename or a storage ref does not
    # change the confirmed action.
    for key in ("target_username", "target_label", "target_mention",
                "proposal_ref", "proposal_revision", "chat_id"):
        clean.pop(key, None)
    return clean


def _restriction_state(offer) -> str:
    """Material target-restriction state, never a ticking raw countdown.

    A live remainder decreases every second; putting the raw value into the
    card hash made an unchanged proposal look stale.  Whether a restriction
    exists (and whether it is unknown) is the condition that matters; the
    actual price effect of the remaining term is already part of the
    effective price.
    """
    active = getattr(offer, "active_restriction_seconds", None)
    if active is None:
        return "unknown"
    try:
        return "active" if int(active) > 0 else "none"
    except (TypeError, ValueError):
        return "unknown"


def _vote_rules_material(policy, *, capability: str,
                        effect_seconds: int | None,
                        indefinite: bool) -> dict[str, Any]:
    """Material vote rules: the *effective selected* timer, not raw config.

    ``resolve_vote_timer_detail`` is the same resolver the checkout uses, so
    this material follows the actual action range/default (including a default
    change) and ignores global ``poll_seconds`` or other actions' timers that
    do not affect this card.  Personality votes use the scoped poll timer,
    which is their real rule.
    """
    capability = str(capability or "")
    if capability == "personality_change":
        timer = {"kind": "poll",
                 "vote_seconds": int(getattr(policy, "poll_seconds", 0) or 0)}
    else:
        detail = votes.resolve_vote_timer_detail(
            policy, capability, effect_seconds=effect_seconds,
            indefinite=bool(indefinite))
        # Only the actually selected timer is material.  The range index and
        # its boundary describe how the same timer was found, not a different
        # user condition.
        timer = {key: detail.get(key) for key in
                 ("kind", "vote_seconds", "indefinite_rule")}
    return {
        "decision_mode": "poll",
        "threshold": {"numerator": 1, "denominator": 2,
                      "comparison": "strictly_greater"},
        "timer": timer,
    }


def _vote_rules_id(rules: Mapping[str, Any]) -> str:
    raw = json.dumps(dict(rules), sort_keys=True, default=str,
                     ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _material_payload(*, product: ProductKey, proposal_text: str,
                      params: Mapping[str, Any],
                      duration_seconds: int | None,
                      offer, policy_id: str = "",
                      indefinite: bool | None = None) -> dict[str, Any]:
    """The exact material facts a card confirms (hashed and diffable).

    Only displayed or commercially material facts are included.  Deliberately
    excluded from the material hash:

    * ``price_kind``/``pricing_revision`` — display/diagnostic labels; a
      config save with the same confirmed price/auth/restriction/conflict is
      not a new commercial condition;
    * ticking ``active/projected_restriction_seconds`` — time passing alone is
      not a condition change (``restriction_state/revision`` remains).

    The displayed public/effective tariff (``effective_price_xtr`` and frozen
    ``base_price_xtr``) IS material even when the owner's payable amount is 0:
    a paid tariff change mid-checkout must refresh the shown card and require
    fresh confirmation, and the frozen quote list price must match the card.

    Every remaining key has a human label in ``_MATERIAL_LABELS``, so the
    confirm diff and the fingerprint cannot diverge.
    """
    offer_indefinite = bool(getattr(offer, "indefinite", False))
    is_indefinite = offer_indefinite or (
        bool(indefinite) if indefinite is not None else False)
    canonical_duration = None
    if not is_indefinite:
        try:
            canonical_duration = (int(duration_seconds)
                                  if duration_seconds is not None else None)
        except (TypeError, ValueError):
            canonical_duration = None
        if canonical_duration is not None and canonical_duration <= 0:
            canonical_duration = None
    conflict = getattr(offer, "conflict", None)
    tier = getattr(offer, "tier", None)
    options = sorted(
        str(getattr(item, "value", item))
        for item in (getattr(offer, "authorization_options", ()) or ()))
    return {
        "product": product.value,
        "proposal": str(proposal_text or ""),
        "params": _canonical_fingerprint_params(
            params, indefinite=is_indefinite),
        "duration_seconds": canonical_duration,
        "offer_duration": (0 if offer_indefinite else int(
            getattr(offer, "duration_seconds", 0) or 0)),
        "offer_indefinite": offer_indefinite,
        "offer_tier_id": str(getattr(tier, "tier_id", "") or ""),
        "price_xtr": (int(offer.price_xtr)
                      if getattr(offer, "price_xtr", None) is not None
                      else None),
        "effective_price_xtr": (
            int(offer.effective_price_xtr)
            if getattr(offer, "effective_price_xtr", None) is not None
            else None),
        "base_price_xtr": (
            int(offer.base_price_xtr)
            if getattr(offer, "base_price_xtr", None) is not None
            else None),
        "free_reason": str(getattr(offer, "free_reason", "") or ""),
        "restriction_state": _restriction_state(offer),
        "restriction_revision": getattr(
            offer, "restriction_revision", None),
        "authorization": options,
        "conflict": {
            "state": str(getattr(getattr(conflict, "state", None), "value",
                                 getattr(conflict, "state", "")) or ""),
            "revision": int(getattr(conflict, "revision", 0) or 0),
            "holder": str(getattr(conflict, "holder_order_id", "") or ""),
            "bid": int(getattr(conflict, "current_bid_xtr", 0) or 0),
            # C3 reverse (owner §5): the full frozen agreement (all affected
            # contribution ids/revisions + policy/factor/tariff) is part of
            # the material consent. A late contribution/revision change must
            # invalidate the clicked card, not be charged on the old consent.
            "agreement": (
                dict(conflict.agreement)
                if isinstance(getattr(conflict, "agreement", None), Mapping)
                else None),
        },
        "policy_id": str(policy_id or ""),
    }


def preview_fingerprint(*, product: ProductKey, proposal_text: str,
                        params: Mapping[str, Any],
                        duration_seconds: int | None,
                        offer, policy_id: str = "",
                        indefinite: bool | None = None) -> str:
    """Stable fingerprint of the exact ``_material_payload`` facts.

    A confirm callback carries this value.  If a later edit changes the typed
    target/capability/term, the payable amount, the authorization basis, the
    restriction/conflict state or the vote rules, replaying the old card
    cannot confirm the new proposal unseen.  Time passing, internal pricing
    revisions and public base prices do not change the hash.
    """
    payload = _material_payload(
        product=product, proposal_text=proposal_text, params=params,
        duration_seconds=duration_seconds, offer=offer,
        policy_id=policy_id, indefinite=indefinite)
    raw = json.dumps(payload, sort_keys=True, default=str,
                     ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _canonical_duration_selection(
        preview: Mapping[str, Any], *, tier_id: str | None,
        duration_seconds: int | None, indefinite: bool
) -> tuple[str | None, int | None, bool] | None:
    """Resolve a formal duration button against the *shown* server card.

    The preview's ``duration_options`` are the only selectable set: each item
    was priced by the same scoped catalog as the card.  A valid ``tier_id`` is
    canonical, so a contradictory client duration is replaced by the tier's
    server duration instead of becoming a second authority.  Returns
    ``(tier_id, seconds, indefinite)`` or ``None`` when the shown card does not
    contain the requested option (then the route returns the current card and
    requires a new confirmation).
    """
    raw_options = preview.get("duration_options") if isinstance(
        preview, Mapping) else None
    options = raw_options if isinstance(raw_options, (list, tuple)) else []

    def _seconds(item: Mapping[str, Any]) -> int | None:
        try:
            value = item.get("seconds")
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def _is_indefinite(item: Mapping[str, Any]) -> bool:
        return bool(item.get("indefinite"))

    def _item_tier(item: Mapping[str, Any]) -> str:
        return str(item.get("tier_id") or "")

    selected: Mapping[str, Any] | None = None
    if indefinite:
        if tier_id:
            selected = next(
                (item for item in options
                 if _is_indefinite(item)
                 and _item_tier(item) == str(tier_id)), None)
        if selected is None and not tier_id:
            selected = next(
                (item for item in options if _is_indefinite(item)), None)
        if selected is None and not options:
            if preview.get("duration_seconds") is None:
                selected = {"tier_id": preview.get("tier_id"),
                            "indefinite": True}
    elif tier_id:
        selected = next(
            (item for item in options
             if not _is_indefinite(item)
             and _item_tier(item) == str(tier_id)), None)
        if selected is None and not options:
            if str(preview.get("tier_id") or "") == str(tier_id):
                selected = {"tier_id": tier_id,
                            "seconds": preview.get("duration_seconds")}
    elif duration_seconds is not None:
        try:
            requested = int(duration_seconds)
        except (TypeError, ValueError):
            requested = None
        if requested is not None:
            selected = next(
                (item for item in options
                 if not _is_indefinite(item)
                 and _seconds(item) == requested), None)
            if selected is None and not options:
                shown = preview.get("duration_seconds")
                try:
                    shown_seconds = (int(shown) if shown is not None else None)
                except (TypeError, ValueError):
                    shown_seconds = None
                if shown_seconds is not None and shown_seconds == requested:
                    selected = {"tier_id": preview.get("tier_id"),
                                "seconds": shown_seconds}
    if selected is None:
        return None
    if _is_indefinite(selected):
        return (str(selected.get("tier_id") or "") or None, None, True)
    seconds = _seconds(selected)
    if seconds is None or seconds <= 0:
        return None
    return (str(selected.get("tier_id") or "") or None, seconds, False)


def _target_label_text(target: moderation.ReplyTarget | None) -> str:
    if target is None:
        return ""
    return moderation.sanitize_target_label(target.name or target.username)


def _target_options_payload(candidates) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    seen_ids: set[int] = set()
    for record in candidates or ():
        try:
            uid, name, username = record
            uid = int(uid)
        except (TypeError, ValueError):
            continue
        if uid <= 0 or uid in seen_ids:
            continue
        seen_ids.add(uid)
        name = str(name or "").strip()
        username = str(username or "").strip().lstrip("@")
        if username and name and username.casefold() not in name.casefold():
            label = f"{name} (@{username})"
        elif username:
            label = f"@{username}"
        else:
            label = name
        if not label:
            continue
        items.append({"id": str(uid), "label": label})
    counts: dict[str, int] = {}
    for item in items:
        counts[item["label"].casefold()] = counts.get(
            item["label"].casefold(), 0) + 1
    return [item for item in items
            if counts.get(item["label"].casefold(), 0) == 1]


def _long_term_mode_question(capability: str, seconds: int, *,
                             exact_available: bool = True,
                             indefinite_available: bool = True
                             ) -> tuple[str, list[dict[str, str]]]:
    meta = moderation.MODERATION_CAPABILITIES.get(capability)
    noun = (str(getattr(meta, "title", "") or capability)).lower()
    verb = moderation.capability_action_text(capability)
    label = _duration_label(int(seconds or 0))
    options: list[dict[str, str]] = []
    if exact_available and indefinite_available:
        question = (
            f"Telegram считает {noun} дольше 366 дней бессрочным. "
            f"Оставить ровно {label} с автопродлением или "
            f"{verb} навсегда?")
        options.append({"id": "exact", "label": f"Ровно {label}"})
        options.append({"id": "indefinite", "label": "Бессрочно"})
    elif exact_available:
        question = (
            f"Telegram считает {noun} дольше 366 дней бессрочным. "
            f"Бессрочный вариант сейчас недоступен — оставить ровно "
            f"{label} с автопродлением?")
        options.append({"id": "exact", "label": f"Ровно {label}"})
    elif indefinite_available:
        question = (
            f"Точный срок {label} сейчас недоступен. "
            f"{verb.capitalize()} навсегда?")
        options.append({"id": "indefinite", "label": "Бессрочно"})
    else:
        question = (
            f"Точный срок {label} и бессрочный вариант сейчас недоступны.")
    options.append({"id": "edit", "label": "Изменить срок"})
    options.append({"id": "cancel", "label": "Отмена"})
    return question, options


class ShopModerationIntake:
    """Durable семантический сеанс покупки модерации/решения конфы."""

    #: Learned usernames are cached briefly: Telegram username is not stored
    #: in the chat DB, so it is read from live members only when the user names
    #: an @username that is not already known.  The TTL keeps a rename visible
    #: without re-reading every member on every message.
    MEMBER_CACHE_SECONDS = 300

    def __init__(self, *, store: votes.ShopVoteStore, service, llm=None,
                 now_fn=None, db=None, aliases=None) -> None:
        self._store = store
        self._service = service
        self._llm = llm
        self._now = now_fn or votes.now_ts
        self._db = db
        self._aliases = aliases
        self._member_cache: dict[tuple[int, int], tuple[int, Any]] = {}
        self._profile_service = (
            ParticipationProfileService(
                db=db, vote_store=store, now_fn=self._now)
            if db is not None else None)

    # ── helpers ────────────────────────────────────────────────────────
    @property
    def _catalog(self):
        return self._service.catalog

    async def _scoped_catalog(self, chat_id: int):
        getter = getattr(self._service, "catalog_for", None)
        if callable(getter):
            return await getter(int(chat_id))
        return self._catalog

    async def _policy(self, chat_id: int) -> votes.VotePolicy:
        resolver = getattr(self._service, "resolver", None)
        if resolver is not None:
            return await resolver.vote_policy(int(chat_id))
        catalog = await self._scoped_catalog(int(chat_id))
        try:
            return votes.vote_policy(source=catalog)
        except TypeError:
            # Test/monkeypatched legacy zero-argument provider.
            return votes.vote_policy()

    async def _checked_scoped_vote_policy(
            self, chat_id: int) -> tuple[votes.VotePolicy | None, str]:
        """Scoped vote policy that distinguishes config unavailability.

        ``ShopConfigResolver.scope`` returns ``available=False`` on a
        chat_params read failure and ``vote_policy`` then silently falls back
        to global values. An unavailable scope must be a typed refusal, not a
        global policy, so the server timer and rights basis stay authoritative.
        """
        resolver = getattr(self._service, "resolver", None)
        scope_getter = getattr(resolver, "scope", None) if resolver else None
        if callable(scope_getter):
            try:
                scope = scope_getter(int(chat_id))
                if hasattr(scope, "__await__"):
                    scope = await scope
            except Exception:      # noqa: BLE001 — no scoped proof
                logger.warning("[shop-intake] scoped policy failed | "
                               "chat=%s", chat_id, exc_info=True)
                return None, "chat_facts_unavailable"
            if scope is None or not bool(getattr(scope, "available", False)):
                return None, "chat_facts_unavailable"
            catalog_for = getattr(resolver, "catalog_for", None)
            if callable(catalog_for):
                try:
                    catalog = catalog_for(scope)
                    if hasattr(catalog, "__await__"):
                        catalog = await catalog
                    return votes.vote_policy(source=catalog), ""
                except Exception:      # noqa: BLE001
                    logger.warning("[shop-intake] scoped catalog failed | "
                                   "chat=%s", chat_id, exc_info=True)
                    return None, "chat_facts_unavailable"
        try:
            return await self._policy(int(chat_id)), ""
        except Exception:      # noqa: BLE001
            logger.warning("[shop-intake] vote policy failed | chat=%s",
                           chat_id, exc_info=True)
            return None, "chat_facts_unavailable"

    async def _offer(self, *, product_key: str, user_id: int, chat_id: int,
                     duration_seconds: int | None, target: Mapping | None,
                     indefinite: bool = False, tier_id: str | None = None):
        provider = getattr(self._service, "context_provider", None)
        if provider is None:
            return None, "context_provider_missing"
        try:
            context = provider.context_for_offer(
                product_key, user_id=int(user_id), chat_id=int(chat_id),
                duration_seconds=duration_seconds, target=target)
            if hasattr(context, "__await__"):
                context = await context
        except Exception:      # noqa: BLE001 — нет контекста = нет цены
            logger.warning("[shop-intake] offer context failed | product=%s",
                           product_key, exc_info=True)
            return None, "context_unavailable"
        try:
            catalog = await self._scoped_catalog(int(chat_id))
        except Exception:      # noqa: BLE001 — нет каталога = нет цены
            logger.warning("[shop-intake] scoped catalog failed | chat=%s",
                           chat_id, exc_info=True)
            return None, "context_unavailable"
        adjust = getattr(self._service, "reverse_adjusted_context", None)
        if callable(adjust):
            # C3 reverse moderation (owner §5): the claims-owner agreement is
            # applied by the same consumer helper as the panel/checkout. The
            # intake never builds a second policy or bypasses a protected
            # contribution; a pending/other live claim keeps the ordinary
            # blocked offer.
            context = adjust(
                context, product_key=product_key, user_id=int(user_id),
                target=target, catalog=catalog)
        try:
            offer = catalog.evaluate(
                product_key, context,
                duration_seconds=(None if indefinite else duration_seconds),
                tier_id=(str(tier_id) if tier_id else None),
                indefinite=bool(indefinite))
        except Exception:      # noqa: BLE001
            logger.warning("[shop-intake] offer evaluation failed | product=%s",
                           product_key, exc_info=True)
            return None, "offer_invalid"
        if not offer.can_purchase:
            reason = (offer.reasons[0].value if offer.reasons else
                      "executor_unavailable")
            return None, reason
        return offer, ""

    def _target_params(self, *, product_key: str, session_id: str,
                       intent: moderation.IntentDraft | None,
                       proposal_text: str, chat_id: int,
                       thread_id: int | None = None) -> dict:
        if product_key == ProductKey.MODERATION.value and intent is not None:
            params = intent.as_params()
        else:
            # Sensitive grant params are bounded metadata, not the durable
            # proposal. The full text lives in the checkout session referenced
            # by ``proposal_ref``; a short bounded proposal keeps the
            # personality/task preview available without putting an unbounded
            # user text into typed params.
            params = {"proposal": str(proposal_text or "")[:256]}
        if isinstance(params.get("schedule"), Mapping):
            # Grant/quote target params accept only JSON primitives. The typed
            # schedule remains structured in the vote intent/policy; the
            # durable grant target carries its canonical JSON string.
            params["schedule"] = json.dumps(
                dict(params["schedule"]), sort_keys=True,
                separators=(",", ":"))
        if thread_id is not None and "thread_id" not in params:
            params["thread_id"] = int(thread_id)
        params["proposal_ref"] = session_id
        params["chat_id"] = int(chat_id)
        return params

    # ── addressee sources (reuse existing member/alias data) ───────────
    @staticmethod
    def _injected_alias_records(source) -> dict[str, str]:
        mapping: Mapping | None = None
        if isinstance(source, Mapping):
            mapping = source
        elif source is not None:
            try:
                mapping = source.aliases
            except Exception:      # noqa: BLE001
                mapping = None
        return _alias_records(mapping)

    async def _alias_map_with_status(self, chat_id: int
                                     ) -> tuple[dict[str, str], bool]:
        """Current alias map and source-read status (never a stale echo).

        ``build_alias_resolver`` is the canonical source (global + chat
        override by user id).  Its report distinguishes a confirmed empty
        setting from a read failure; when it succeeds an explicitly injected
        older snapshot is not substituted after an intentional delete.
        """
        from services.summary_aliases import LiveAliasView
        try:
            from services.summary_aliases import build_alias_resolver
            resolver = await build_alias_resolver(int(chat_id))
            report = (getattr(resolver, "scope_report", None)
                      if isinstance(getattr(resolver, "scope_report", None),
                                    Mapping) else {})
            ok = bool(report.get("ok", True))
            built = _alias_records(resolver.aliases)
            if ok:
                # The confirmed canonical setting wins even when empty: an
                # older injected snapshot must not resurrect a deleted alias.
                return built, True
            logger.info("[shop-intake] alias layer degraded | chat=%s",
                        chat_id)
            return {}, False
        except Exception:      # noqa: BLE001 — source unavailable
            logger.info("[shop-intake] alias layer unavailable | chat=%s",
                        chat_id, exc_info=True)
            return {}, False

    async def _alias_map(self, chat_id: int) -> dict[str, str]:
        mapping, _ok = await self._alias_map_with_status(chat_id)
        return mapping

    async def _lookup_member(self, chat_id: int, user_id: int):
        key = (int(chat_id), int(user_id))
        cached = self._member_cache.get(key)
        now = int(self._now())
        if cached is not None and now - cached[0] <= self.MEMBER_CACHE_SECONDS:
            return cached[1]
        bot = getattr(self._service, "bot", None)
        getter = getattr(bot, "get_chat_member", None)
        if not callable(getter):
            return None
        try:
            member = await getter(chat_id=int(chat_id), user_id=int(user_id))
        except Exception:      # noqa: BLE001 — one member unavailable
            return None
        self._member_cache[key] = (now, member)
        return member

    async def _roster(self, *, chat_id: int,
                      reply: moderation.ReplyTarget | None, text: str):
        aliases, alias_ok = await self._alias_map_with_status(chat_id)
        roster = await addressees.build_roster(
            chat_id=int(chat_id), db=self._db,
            bot=getattr(self._service, "bot", None), reply=reply, text=text,
            aliases=aliases, alias_ok=alias_ok, now_ts=int(self._now()),
            full_identity=True)
        if not bool(getattr(roster, "identity_complete", False)):
            # Standard non-blocking refresh attempt; never guesses a roster.
            await self._request_registry_refresh(int(chat_id))
        return roster

    @staticmethod
    def _stored_addressee(session) -> moderation.ReplyTarget | None:
        intent = getattr(session, "intent", None)
        if not isinstance(intent, Mapping):
            return None
        return moderation.ReplyTarget.from_mapping(intent.get("addressee"))

    @staticmethod
    def _identity_expected(session) -> bool:
        """True when the open checkout is waiting for the participant identity."""
        if session is None:
            return False
        missing = tuple(getattr(session, "missing", ()) or ())
        return any(_missing_category(value) == "target" for value in missing)

    @staticmethod
    def _stored_params(session) -> dict[str, Any]:
        """Established parameters from a durable session (flat + nested).

        ``IntentDraft.as_intent`` stores flat keys while a preview also carries
        a ``params`` mapping; both are one source of truth and must be read
        together or an edit would lose the action or term.
        """
        intent = getattr(session, "intent", None)
        if not isinstance(intent, Mapping):
            return {}
        data: dict[str, Any] = {}
        nested = intent.get("params")
        if isinstance(nested, Mapping):
            for key, value in nested.items():
                if _meaningful(value):
                    data[key] = value
        flat = {
            "action": intent.get("capability") or intent.get("action"),
            "duration_seconds": intent.get("duration_seconds"),
            "indefinite": intent.get("indefinite"),
            "match_media": intent.get("match_media"),
            "cadence": intent.get("cadence"),
            "schedule": intent.get("schedule"),
            "effect_duration_seconds": intent.get("effect_duration_seconds"),
        }
        for key, value in flat.items():
            if _meaningful(value):
                data[key] = value
        action = str(data.get("action") or "").strip().lower()
        if action:
            data["action"] = action
            data["capability"] = action
        return data

    # ── describe / preview ─────────────────────────────────────────────
    async def _expired_outcome(self, session, session_id: str
                               ) -> IntakeOutcome | None:
        """Expire a stale collecting/preview session instead of reviving it."""
        if session is None or session.state not in (
                votes.SESSION_COLLECTING, votes.SESSION_PREVIEW):
            return None
        try:
            expired = int(session.expires_at) <= int(self._now())
        except (TypeError, ValueError):
            expired = False
        if not expired:
            return None
        await self._store.run_async(
            "update_session", session_id,
            state=votes.SESSION_EXPIRED,
            expected_state=session.state,
            expected_revision=int(session.revision))
        return IntakeOutcome(
            STATUS_EXPIRED, session_id=session_id,
            text="Предложение устарело. Опиши действие заново.")

    async def describe(self, *, user_id: int, chat_id: int,
                       product_key: str, text: str,
                       reply: moderation.ReplyTarget | None = None,
                       reply_is_current_card: bool = False,
                       session_id: str = "",
                       duration_seconds: int | None = None,
                       established: Mapping | None = None,
                       context_action: str = "",
                       thread_id: int | None | object = _THREAD_UNSPECIFIED,
                       replace_proposal: bool = False,
                       expected_revision: int | None = None,
                       user_text: str = "",
                       entities=None) -> IntakeOutcome:
        try:
            product = ProductKey(str(product_key))
        except ValueError:
            return IntakeOutcome(STATUS_ERROR, reason="unknown_product")
        if product not in INTAKE_PRODUCTS:
            return IntakeOutcome(STATUS_ERROR, reason="unknown_product")
        if int(chat_id) >= 0:
            return IntakeOutcome(
                STATUS_ERROR, reason="chat_required",
                text=_REASON_TEXT["chat_required"])
        body = " ".join(str(text or "").split())
        if not body:
            return IntakeOutcome(
                STATUS_CLARIFICATION, reason="proposal_empty",
                question=_REASON_TEXT["proposal_empty"],
                missing=("proposal",))
        if thread_id is _THREAD_UNSPECIFIED:
            scoped_thread = None
        else:
            scoped_thread = int(thread_id) if thread_id is not None else None
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if (thread_id is not _THREAD_UNSPECIFIED and session is not None
                and not _session_topic_matches(scoped_thread, session)):
            # A durable checkout opened in another forum topic is not this
            # turn's state.  Start a fresh session in this topic instead of
            # continuing (or overwriting) the other one.
            session = None
            session_id = ""
        if session is not None and session.state == votes.SESSION_PURCHASED:
            return IntakeOutcome(STATUS_PURCHASED, session_id=session.session_id,
                                 order_id=session.order_id)
        expired = await self._expired_outcome(session, session_id)
        if expired is not None:
            return expired
        if (session is not None and expected_revision is not None
                and int(session.revision) != int(expected_revision)):
            # The caller presented a specific durable revision.  A newer
            # writer already owns this intake; return its current state and
            # never apply the older pending goal over it.
            return self._late_state(session, session.session_id)
        if session is not None and session.state == votes.SESSION_PURCHASING:
            # Подтверждение уже выполняется: не сбрасывать claim в preview
            # параллельным описанием (иначе возможен второй заказ).
            return IntakeOutcome(
                STATUS_PURCHASED if session.order_id else STATUS_ERROR,
                session_id=session.session_id,
                order_id=session.order_id,
                text=("Заказ уже создан." if session.order_id
                      else "Подтверждение уже обрабатывается."))
        if session is None:
            session_id = uuid.uuid4().hex
        else:
            session_id = session.session_id
        proposal_text = (body if replace_proposal else
                         (f"{session.proposal_text}. {body}".strip()
                          if session is not None and session.proposal_text
                          and body != session.proposal_text else body))
        expected_state = session.state if session is not None else None
        if expected_revision is None and session is not None:
            expected_revision = int(session.revision)
        if product is ProductKey.PERSONALITY_VOTE:
            return await self._describe_personality(
                user_id=user_id, chat_id=chat_id, session_id=session_id,
                proposal_text=proposal_text, product=product,
                existing=session, duration_seconds=duration_seconds,
                expected_state=expected_state,
                expected_revision=expected_revision,
                thread_id=scoped_thread)
        return await self._describe_moderation(
            user_id=user_id, chat_id=chat_id, session_id=session_id,
            proposal_text=proposal_text, product=product, reply=reply,
            reply_is_current_card=reply_is_current_card,
            existing=session, established_params=established,
            context_action=context_action,
            body=body, user_text=user_text, entities=entities,
            expected_state=expected_state,
            expected_revision=expected_revision,
            thread_id=scoped_thread)

    async def _describe_moderation(self, *, user_id: int, chat_id: int,
                                   session_id: str, proposal_text: str,
                                   product: ProductKey,
                                   reply: moderation.ReplyTarget | None,
                                   existing,
                                   reply_is_current_card: bool = False,
                                   established_params: Mapping | None = None,
                                   context_action: str = "",
                                   body: str = "",
                                   user_text: str = "",
                                   entities=None,
                                   expected_state: str | None = None,
                                   expected_revision: int | None = None,
                                   thread_id: int | None = None
                                   ) -> IntakeOutcome:
        spec = self._catalog.get_spec(product)
        bot = getattr(self._service, "bot", None)
        # A reply to another buyer's moderation card carries that card's
        # already-established action as formal context.  It is a product fact
        # (the card the replier saw), not a second semantic read: the
        # specialized parser may still default a short parameter-only reply to
        # another capability (live S2: «на час» -> mute on a media_restrict
        # card).  The target is never inherited with it.
        context_action = moderation.canonical_checkout_action(context_action)
        if context_action not in moderation.MODERATION_CAPABILITIES:
            context_action = ""
        # ``missing`` waiting for the participant (generic ``target`` or a typed
        # ``target*`` status) means no addressee is established, whatever
        # identity an earlier preview kept for the retry editor.  A later
        # continuation must not resolve it as the answer to a different (for
        # example term-only) question.  A typed source-unavailable pending
        # answer is the exception: it is an honest pending identity retained
        # until the canonical source recovers or the user supplies a new one.
        stored_target_absent = bool(
            existing is not None
            and is_target_scoped_missing(
                getattr(existing, "missing", ()) or ())
            and not has_source_unavailable_target(existing))
        established = (None if stored_target_absent
                       else self._stored_addressee(existing))
        # The durable addressee is a fact of the *open draft*, not an L1 echo.
        # A continuation that only supplies a term may legitimately keep it
        # (S4); a fresh request must ground its target in the current words.
        stored_addressee = established
        carried: dict[str, Any] = self._stored_params(existing)
        if stored_target_absent:
            carried = _without_target_identity(carried)
        if (reply is not None and reply.is_bot
                and not reply_is_current_card):
            # A fresh reply to an ordinary (non-card) bot message is an
            # actual target choice, not a re-confirmation of the stored
            # person.  Only an exact current-card reply or no fresh reply may
            # fall back to the established addressee.  Drop the old identity
            # from every durable/carried shape so it cannot be resolved as
            # the target of this turn; an explicit target in this turn's
            # words or L1 plan is still applied below.
            established = None
            stored_addressee = None
            carried = _without_target_identity(carried)
        # The roster sample is built from what the turn actually contains:
        # the accumulated proposal plus the raw user text, which may name the
        # identity the L1 paraphrase omitted.
        roster_text = " ".join(
            part for part in (proposal_text, str(user_text or "").strip())
            if part)
        roster = await self._roster(
            chat_id=chat_id, reply=reply, text=roster_text)
        current_text = str(user_text or "").strip() or body
        if stored_target_absent and isinstance(established_params, Mapping):
            # The plan can echo a rejected selection, including its roster
            # handle, while changing only a term.  Keep its target keys only
            # when the user's own current turn actually names that identity
            # (an @username token or the person's name), not merely because a
            # whole message happens to equal a stored label.
            plan_target = moderation.ReplyTarget(
                username=str(established_params.get("target_username") or ""),
                name=str(established_params.get("target_label")
                         or established_params.get("target_mention") or ""))
            plan_ref = str(established_params.get("target_ref") or "").strip()
            plan_ref_candidate = (roster.get(plan_ref)
                                  if plan_ref and roster is not None else None)
            if (not moderation.target_named_in_text(
                    plan_target, current_text, roster=roster, bot=bot)
                    and not moderation.candidate_named_in_text(
                        plan_ref_candidate, current_text, bot=bot)):
                established_params = {
                    key: value for key, value in established_params.items()
                    if not key.startswith("target_")}
        # L1 plan target fields are model output, never identity authority:
        # carry them only as a semantic fragment for the same canonical
        # anchoring/search as the specialized parser.  The model ref is
        # ignored.
        l1_parsed = None
        l1_names_target = False
        l1_source_text = (str(user_text or "").strip()
                          or str(body or "").strip() or proposal_text)
        if isinstance(established_params, Mapping):
            for key in _ESTABLISHED_KEYS:
                value = established_params.get(key)
                if _meaningful(value):
                    carried[key] = value
            plan_username = str(
                established_params.get("target_username") or "").strip()
            plan_label = str(established_params.get("target_label") or "")
            plan_mention = str(
                established_params.get("target_mention") or "")
            plan_fragment = str(
                established_params.get("target_fragment") or "")
            plan_ref = str(established_params.get("target_ref") or "").strip()
            human_reply = bool(
                reply is not None and not bool(getattr(reply, "is_bot", False)))
            l1_names_target = bool(plan_username or plan_label or plan_mention)
            if l1_names_target or (human_reply and plan_ref == "reply"):
                l1_parsed = moderation.ParsedIntent(
                    capability=moderation.canonical_checkout_action(
                        str(established_params.get("action")
                            or established_params.get("capability") or "")),
                    duration_seconds=conditions.int_or_none(
                        established_params.get("duration_seconds")),
                    indefinite=bool(established_params.get("indefinite")),
                    cadence=conditions.int_or_none(
                        established_params.get("cadence")),
                    match_media=str(
                        established_params.get("match_media") or ""),
                    schedule=(dict(established_params["schedule"])
                              if isinstance(established_params.get("schedule"),
                                            Mapping) else None),
                    effect_duration_seconds=conditions.int_or_none(
                        established_params.get("effect_duration_seconds")),
                    target_ref=("reply" if plan_ref == "reply" else ""),
                    target_username=plan_username.lstrip("@"),
                    target_mention=plan_mention or plan_label,
                    target_fragment=plan_fragment,
                    reason=str(established_params.get("reason") or ""),
                    action_named=True)
                l1_parsed = await moderation.resolve_explicit_target(
                    l1_parsed, roster=roster,
                    lookup_member=lambda uid: self._lookup_member(chat_id, uid),
                    chat_id=int(chat_id), db=self._db, bot=bot,
                    mtproto=getattr(participant_directory.get_runtime(),
                                    "mtproto", None),
                    known_unresolved=carried, text=l1_source_text,
                    allow_banned=moderation.is_reverse_capability(
                        str(established_params.get("action")
                            or established_params.get("capability") or "")),
                    allow_absent=moderation.is_reverse_capability(
                        str(established_params.get("action")
                            or established_params.get("capability") or "")),
                    entities=entities)
                if getattr(l1_parsed, "target_user_id", None) is not None \
                        and str(getattr(l1_parsed, "target_resolution", "")) == "resolved":
                    established = moderation.ReplyTarget(
                        user_id=int(l1_parsed.target_user_id),
                        username=str(l1_parsed.target_username or ""),
                        name=str(l1_parsed.target_mention or ""),
                        ref=str(l1_parsed.target_ref or ""),
                        source="реестр")
        parsed = None
        # An explicit numeric Telegram id is a formal identifier only while
        # the checkout waits for the participant (whole message digits).
        numeric_id = numeric_user_id_token(current_text)
        carried_action = str(carried.get("capability")
                             or carried.get("action") or "").strip().lower()
        if self._identity_expected(existing) and numeric_id:
            candidate, id_status = await addressees.resolve_explicit_identity(
                numeric_id, "user_id", chat_id=int(chat_id), db=self._db,
                bot=bot,
                mtproto=getattr(participant_directory.get_runtime(),
                                "mtproto", None),
                allow_banned=moderation.is_reverse_capability(carried_action),
                allow_absent=moderation.is_reverse_capability(
                    carried_action))
            resolution = "resolved" if candidate is not None else id_status
            if (candidate is None and id_status == "not_a_user"
                    and bot is not None
                    and int(numeric_id) == int(getattr(bot, "id", 0) or 0)):
                resolution = "own_bot"
            parsed = moderation.ParsedIntent(
                capability=carried_action,
                duration_seconds=conditions.int_or_none(
                    carried.get("duration_seconds")),
                indefinite=bool(carried.get("indefinite")),
                match_media=str(carried.get("match_media") or ""),
                cadence=conditions.int_or_none(carried.get("cadence")),
                schedule=(dict(carried["schedule"])
                          if isinstance(carried.get("schedule"), Mapping)
                          else None),
                effect_duration_seconds=conditions.int_or_none(
                    carried.get("effect_duration_seconds")),
                target_user_id=(int(candidate.user_id)
                                if candidate is not None else None),
                target_username=(str(candidate.username or "").lstrip("@")
                                 if candidate is not None else ""),
                target_resolution=resolution)
        if parsed is None and isinstance(established_params, Mapping):
            plan_action = moderation.canonical_checkout_action(
                str(established_params.get("action")
                    or established_params.get("capability") or ""))
            plan_duration = conditions.int_or_none(
                established_params.get("duration_seconds"))
            plan_indefinite = bool(established_params.get("indefinite"))
            _plan_schedule = established_params.get("schedule")
            plan_schedule = (dict(_plan_schedule)
                             if isinstance(_plan_schedule, Mapping) else None)
            plan_effect = conditions.int_or_none(
                established_params.get("effect_duration_seconds"))
            _plan_meta = moderation.MODERATION_CAPABILITIES.get(plan_action)
            _has_human_reply = bool(
                reply is not None and not bool(getattr(reply, "is_bot", False)))
            # Never let a model ref/name alone suppress the canonical read;
            # a complete L1 plan may avoid a second model call only when its
            # target fragment is anchored by the same resolver above or a
            # real reply/draft already supplies the target.
            structured_target = bool(
                l1_names_target
                or _has_human_reply
                or (established is not None
                    and established.user_id is not None
                    and not stored_target_absent))
            plan_complete = bool(
                existing is None
                and not plan_schedule
                and (not _plan_meta or not _plan_meta.needs_duration
                     or plan_duration is not None or plan_indefinite
                     or _has_human_reply))
            if plan_schedule:
                plan_complete = bool(
                    existing is None and plan_effect is not None)
            if (l1_parsed is not None
                    and plan_action in moderation.MODERATION_CAPABILITIES
                    and structured_target and plan_complete):
                parsed = l1_parsed
        if parsed is None:
            try:
                parsed = await moderation.parse_intent(
                    self._llm,
                    current_text if stored_target_absent else proposal_text,
                    reply_author=({"name": reply.name,
                                   "username": reply.username}
                                  if reply is not None else None),
                    buyer_is_reply_author=bool(
                        reply is not None and reply.user_id == int(user_id)),
                    roster=roster,
                    lookup_member=lambda uid: self._lookup_member(chat_id, uid),
                    chat_id=int(chat_id), db=self._db,
                    bot=bot,
                    mtproto=getattr(participant_directory.get_runtime(),
                                    "mtproto", None),
                    known_unresolved=carried,
                    user_text=current_text,
                    entities=entities,
                    pending_action=(context_action
                                    or (carried.get("capability")
                                        or carried.get("action")
                                        if stored_target_absent else None)))
            except moderation.IntentError as exc:
                if (existing is not None
                        and exc.reason_code in _TECHNICAL_INTENT_FAILURES):
                    current = self._load_session(
                        session_id, user_id=user_id, chat_id=chat_id) or existing
                    current_preview = dict(
                        getattr(current, "preview", None) or {})
                    current_question = str(
                        getattr(current, "question", "") or "")
                    return IntakeOutcome(
                        STATUS_UNAVAILABLE, session_id=session_id,
                        text=("Не удалось применить изменение. "
                              "Изменение не применено."),
                        question=current_question,
                        missing=tuple(getattr(current, "missing", ()) or ()),
                        preview=current_preview,
                        reason=exc.reason_code, retryable=True)
                text = duration_bounds_text(spec, exc.reason_code)
                return await self._clarify(
                    session_id=session_id, user_id=user_id, chat_id=chat_id,
                    product=product, proposal_text=proposal_text,
                    question=text, missing=(exc.reason_code,),
                    established=established, params=carried,
                    expected_state=expected_state,
                    expected_revision=expected_revision,
                    thread_id=thread_id)
        # If the specialized parse left the target completely open while L1
        # anchored a concrete one, use that server resolution; if it produced
        # its own typed/ambiguous result that result stands.
        if (l1_parsed is not None
                and getattr(parsed, "target_user_id", None) is None
                and not str(getattr(parsed, "target_resolution", "") or "")):
            if getattr(l1_parsed, "target_user_id", None) is not None \
                    or str(getattr(l1_parsed, "target_resolution", "") or ""):
                parsed = replace(
                    parsed,
                    target_user_id=l1_parsed.target_user_id,
                    target_username=l1_parsed.target_username,
                    target_mention=l1_parsed.target_mention,
                    target_fragment=l1_parsed.target_fragment,
                    target_resolution=l1_parsed.target_resolution,
                    target_candidates=l1_parsed.target_candidates)
        has_parse_target = _has_explicit_target(
            parsed, roster=roster, reply=reply)
        incoming_duration = conditions.int_or_none(
            getattr(parsed, "duration_seconds", None))
        incoming_indefinite = bool(getattr(parsed, "indefinite", False))
        incoming_target_uid = getattr(parsed, "target_user_id", None)
        incoming_target_username = str(
            getattr(parsed, "target_username", "") or "").strip().lstrip("@")
        parsed = _apply_established(
            parsed, carried, reply=reply, roster=roster,
            identity_expected=self._identity_expected(existing))
        # A changed term or target resets any prior >366d mode decision.
        carried_duration = conditions.int_or_none(carried.get("duration_seconds"))
        term_changed = bool(
            (incoming_duration is not None
             and carried_duration is not None
             and int(incoming_duration) != int(carried_duration))
            or (incoming_indefinite != bool(carried.get("indefinite")))
            or (incoming_duration is not None
                and carried_duration is None))
        target_changed = False
        if stored_addressee is not None and stored_addressee.user_id is not None:
            if incoming_target_uid is not None:
                target_changed = int(incoming_target_uid) != int(
                    stored_addressee.user_id)
            elif incoming_target_username:
                stored_un = str(
                    stored_addressee.username or "").strip().lstrip("@")
                target_changed = bool(
                    stored_un and incoming_target_username.casefold()
                    != stored_un.casefold())
        if term_changed or target_changed:
            parsed = replace(parsed, long_term_mode="",
                             requested_duration_seconds=None)
        parsed = _apply_structured_term(
            parsed, established_params=established_params)
        # Only a turn that did NOT name an action may inherit the card's
        # action.  A parameter-only reply ("на час") has no action of its own;
        # the parser still fills a default capability, so the explicit
        # ``action_named`` fact decides instead of guessing from capability.
        # A turn that names an action keeps it: the caller compares it with the
        # card's and sends an explicit conflicting request down the ordinary
        # L1/Writer path.  Older/other transports without the flag keep the
        # previous conservative rule (target clarification only).
        parameter_only = (parsed.action_named is False
                          or (parsed.action_named is None
                              and bool(parsed.clarify_target)))
        named_opposite = moderation.is_reverse_action(
            context_action, parsed.capability)
        if (context_action and parsed.capability != context_action
                and parameter_only
                and (parsed.action_named is False or not named_opposite)):
            parsed = replace(parsed, capability=context_action)
        if (existing is not None
                and moderation.is_reverse_action(
                    str(carried.get("capability")
                        or carried.get("action") or ""),
                    parsed.capability)):
            # The specialized read of this turn named the opposite direction
            # while L1 left its action empty (live reverse attempt 3:
            # ``action=""``, description «поменяй запрет на разрешение»).
            # Direction is a separate purchasable capability with its own
            # price and vote, so the open order must not be rewritten: start
            # a fresh durable session from this turn's own proposal and leave
            # the old checkout exactly as it was.
            logger.info("[shop-intake] reverse specialized action starts "
                        "separate session | old=%s new=%s",
                        carried.get("capability") or carried.get("action"),
                        parsed.capability)
            session_id = uuid.uuid4().hex
            existing = None
            expected_state = None
            expected_revision = None
            proposal_text = (str(user_text or "").strip()
                             or body or proposal_text)
        keep_params = _params_from_parsed(parsed)
        # Canonical known-field decision. The semantic parser's question text
        # is never merged/reused by keyword matching.
        carried_action = moderation.canonical_checkout_action(
            str(carried.get("capability") or carried.get("action") or ""))
        if carried_action not in moderation.MODERATION_CAPABILITIES:
            carried_action = ""
        effective_capability = moderation.canonical_checkout_action(
            str(parsed.capability or carried_action or context_action or ""))
        if effective_capability not in moderation.MODERATION_CAPABILITIES:
            effective_capability = ""
        capability_missing = not effective_capability
        if (effective_capability and parsed.needs_clarification
                and parsed.action_named is False
                and not carried_action and not context_action):
            # The model defaulted an action while explicitly saying the user
            # did not name one: never impose the first capability.
            capability_missing = True
        if capability_missing:
            parsed = replace(parsed, capability="")
        else:
            parsed = replace(parsed, capability=effective_capability)
        # Persist only the confirmed action; duration/media/target already
        # entered this turn survive even while capability is still open.
        keep_params = _params_from_parsed(parsed)
        clarify_target = parsed.clarify_target
        if (clarify_target and parsed.target_user_id is not None
                and str(parsed.target_resolution or "") == "resolved"):
            clarify_target = False
        if (clarify_target is None and existing is not None
                and effective_capability and not has_parse_target
                and parsed.needs_clarification):
            meta_guess = moderation.MODERATION_CAPABILITIES.get(
                effective_capability)
            term_supplied = established_params and (
                established_params.get("duration_seconds")
                or established_params.get("indefinite"))
            clarify_target = (
                (not meta_guess or not meta_guess.needs_duration
                 or parsed.duration_seconds or parsed.indefinite)
                and not (term_supplied
                         and parsed.target_user_id is not None))
        resolved, target_reason = moderation.resolve_target(
            parsed, reply=reply, buyer_user_id=int(user_id), roster=roster,
            established=established, bot=bot)
        if (not target_reason and reply is not None
                and not bool(getattr(reply, "is_bot", False))
                and resolved.user_id is not None
                and reply.user_id is not None
                and int(resolved.user_id) != int(reply.user_id)
                and (str(parsed.target_username or "").strip()
                     or parsed.target_user_id is not None)):
            # A human reply and a different explicit account identifier are
            # conflicting identity evidence: ask instead of silently choosing.
            target_reason = "target_ambiguous"
            parsed = replace(
                parsed,
                target_candidates=(
                    (int(resolved.user_id),
                     str(resolved.name or resolved.username
                         or parsed.target_mention or ""),
                     str(resolved.username or "").lstrip("@")),
                    (int(reply.user_id), str(reply.name or ""),
                     str(reply.username or "").lstrip("@")),
                ))
        if clarify_target and not target_reason:
            target_reason = "target_required"
        if (parsed.target_resolution == "ambiguous"
                or target_reason == "target_ambiguous"):
            target_reason = "target_ambiguous"
        if target_reason == "target_own_bot":
            text = ("Это действие относится к самому боту: так нельзя. "
                    "Ничего не исполнено.")
            return await self._refuse_own_bot(
                session_id=session_id, user_id=int(user_id),
                chat_id=int(chat_id), product=product,
                proposal_text=proposal_text, question=text,
                params=keep_params, expected_state=expected_state,
                expected_revision=expected_revision)
        keep_target = (resolved if target_reason in ("", "message_required")
                       and (resolved.user_id is not None
                            or resolved.message_id is not None) else None)
        target_reasons = {
            "target", "target_required", "target_unresolved",
            "target_unresolved_reply", "target_ambiguous",
            "target_source_unavailable", "target_unavailable",
            "target_not_member", "target_not_a_user",
            "target_identity_changed", "target_protected",
            "message_required", "target_self",
        }
        if target_reason in target_reasons or (
                target_reason and target_reason.startswith("target")):
            if (target_reason in ("target_source_unavailable",
                                  "target_unavailable")
                    and effective_capability
                    and moderation.is_reverse_capability(effective_capability)):
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id,
                    text=("Не удалось проверить текущее состояние участника. "
                          "Попробуй ещё раз."),
                    reason=target_reason, retryable=True)
            if target_reason == "target_self":
                return await self._clarify(
                    session_id=session_id, user_id=int(user_id),
                    chat_id=int(chat_id), product=product,
                    proposal_text=proposal_text,
                    question=_REASON_TEXT["target_self"],
                    missing=("target_self",), params=keep_params,
                    expected_state=expected_state,
                    expected_revision=expected_revision)
            meta_now = moderation.MODERATION_CAPABILITIES.get(
                effective_capability)
            who = _target_label_text(resolved) or _target_label_text(
                established) or str(parsed.target_mention or "").strip()
            if target_reason == "target_ambiguous" or (
                    parsed.target_resolution == "ambiguous"):
                raw_candidates = tuple(
                    getattr(parsed, "target_candidates", ()) or ())
                options = _target_options_payload(raw_candidates)
                question = (
                    "Под это имя подходят несколько участников. Кого именно "
                    "ты имеешь в виду? Выбери из списка или напиши "
                    "@username.")
                if len(raw_candidates) <= 1 and len(options) == 1:
                    question = (
                        "Не удалось подтвердить, что в чате только один "
                        "такой участник. Выбери найденного или напиши "
                        "@username.")
                if not options or (len(raw_candidates) > 1
                                   and len(options) < 2):
                    question = (
                        "Под это имя подходят несколько участников. Кого "
                        "именно ты имеешь в виду? Напиши @username или "
                        "Telegram ID либо ответь на сообщение участника.")
                    preview = None
                if who:
                    question = f"{question}\n\nИмя: {who}."
                preview = {"target_options": options} if options else None
                return await self._clarify(
                    session_id=session_id, user_id=user_id, chat_id=chat_id,
                    product=product, proposal_text=proposal_text,
                    question=question, missing=("target_ambiguous",),
                    params=keep_params, preview=preview,
                    expected_state=expected_state,
                    expected_revision=expected_revision, thread_id=thread_id)
            question = _unresolved_target_text(
                parsed, reason=target_reason, carried=carried,
                capability=effective_capability, action_specific=bool(
                    effective_capability))
            missing_target = (
                ("target",)
                if target_reason in ("target_required", "message_required")
                else (target_reason,))
            duration_gap = bool(
                meta_now and meta_now.needs_duration
                and not parsed.indefinite
                and parsed.duration_seconds is None)
            preview = None
            if (target_reason in ("target_required", "message_required")
                    and duration_gap and effective_capability
                    and not capability_missing):
                question = (f"{question} "
                            f"{_duration_question(effective_capability)}")
                preview = await self._duration_clarify_preview(
                    product=product, user_id=int(user_id),
                    chat_id=int(chat_id), session_id=session_id,
                    capability=effective_capability, target=None)
                preview = preview or None
                missing_target = ("target", "duration")
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=question, missing=missing_target,
                params=keep_params, preview=preview,
                expected_state=expected_state,
                expected_revision=expected_revision, thread_id=thread_id)
        # Target resolution succeeded (or no target needed yet).
        established_resolved = keep_target or resolved
        if capability_missing:
            options = await self._action_options(
                chat_id=int(chat_id), product=product)
            who = _target_label_text(keep_target) or "этого участника"
            question = f"Что ограничить для {who}?"
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=question, missing=("capability",),
                established=keep_target, params=keep_params,
                preview=({"action_options": options} if options else None),
                expected_state=expected_state,
                expected_revision=expected_revision, thread_id=thread_id)
        return await self._finish_moderation_fields(
            session_id=session_id, user_id=user_id, chat_id=chat_id,
            product=product, proposal_text=proposal_text,
            parsed=parsed, existing=existing, target=established_resolved,
            params=keep_params, expected_state=expected_state,
            expected_revision=expected_revision, thread_id=thread_id,
            capability_missing=False)

    async def _reverse_absent_obligation(
            self, *, chat_id: int, target_user_id, capability: str) -> bool:
        """Whether reverse of an absent target has a live shop obligation."""
        if target_user_id is None:
            return False
        from services import moderation_interaction as interaction
        if capability not in interaction.REVERSE_ACTIONS:
            return False
        lifted = interaction.REVERSE_ACTIONS.get(capability, capability)
        try:
            from services import moderation_deferred
            return await moderation_deferred.active_obligation_exists(
                self._db, chat_id=int(chat_id),
                user_id=int(target_user_id), capability=str(lifted))
        except Exception:      # noqa: BLE001 — no proof = not allowed
            return False

    async def _finalize_moderation(self, *, session_id: str, user_id: int,
                                   chat_id: int, product: ProductKey,
                                   proposal_text: str,
                                   intent: moderation.IntentDraft,
                                   tier_id: str | None = None,
                                   expected_state: str | None = None,
                                   expected_revision: int | None = None,
                                   thread_id: int | None = None
                                   ) -> IntakeOutcome:
        """Re-verify the typed target through the one resolver seam, then
        price the same intent. Both the first description and every later
        field edit go through this path, so an edited addressee can never
        bypass membership/protection checks.
        """
        intent_params = _params_from_intent(intent)
        needs_restrict, needs_delete = moderation.capability_needs(
            intent.capability)
        reverse_allow_absent = await self._reverse_absent_obligation(
            chat_id=int(chat_id), target_user_id=intent.target_user_id,
            capability=intent.capability)
        facts = await moderation.verify_target(
            getattr(self._service, "bot", None) or _NullBot(),
            chat_id=int(chat_id), user_id=intent.target_user_id,
            needs_restrict=needs_restrict, needs_delete=needs_delete,
            buyer_user_id=int(user_id), capability=intent.capability,
            # An unban/unmute/media_allow legitimately targets a participant
            # whose current live status is the restriction being lifted.
            reverse=moderation.is_reverse_capability(intent.capability),
            allow_absent=reverse_allow_absent)
        if not facts.ok:
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=_REASON_TEXT.get(facts.reason,
                                          "Не удалось подтвердить участника."),
                missing=(facts.reason,), params=intent_params,
                expected_state=expected_state,
                expected_revision=expected_revision,
                thread_id=thread_id)
        if facts.admin_demotion_required and intent.schedule:
            # A periodic obligation would need the administrator rights removed
            # for its whole lifetime, while the current restoration obligation
            # is tied to one continuous restriction.  Do not sell a periodic
            # admin action whose rights lifecycle cannot be honored.
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=_REASON_TEXT["admin_periodic_not_supported"],
                missing=("admin_periodic_not_supported",), params=intent_params,
                expected_state=expected_state,
                expected_revision=expected_revision,
                thread_id=thread_id)
        if facts.admin_demotion_required:
            intent = replace(intent, admin_demotion_required=True)
        # The resolved member is the only authoritative target identity.  A
        # model/established string (for example the initiator's @username) must
        # never become the target mention of the poll/control message.  When
        # there is no member resolution (message-only delete target), the
        # user-supplied label/message id is already the target fact and must be
        # preserved.
        if intent.target_user_id is not None:
            resolved_username = str(facts.username or "").strip().lstrip("@")
            resolved_name = str(facts.name or "").strip()
            intent = replace(
                intent,
                target_username=resolved_username,
                target_label=(resolved_name or intent.target_label or ""),
            )
        # Sanitize the construction boundary for both resolved members and
        # message-only targets: no @username may survive into poll/control/
        # preview/result text.
        intent = replace(
            intent,
            target_username=str(intent.target_username or "").strip().lstrip("@"),
            target_label=moderation.sanitize_target_label(intent.target_label),
        )
        decision = await self._decision_facts(
            chat_id=chat_id, user_id=user_id)
        return await self._preview(
            session_id=session_id, user_id=user_id, chat_id=chat_id,
            product=product, proposal_text=proposal_text,
            duration_seconds=intent.duration_seconds, intent=intent,
            decision=decision, tier_id=tier_id,
            expected_state=expected_state,
            expected_revision=expected_revision, thread_id=thread_id)

    async def _decision_facts(self, *, chat_id: int, user_id: int):
        bot = getattr(self._service, "bot", None)
        if bot is None:
            return None
        try:
            return await moderation.inspect_chat_decision(
                bot, chat_id=int(chat_id), initiator_user_id=int(user_id))
        except Exception:      # noqa: BLE001 — нет данных = обычный опрос
            logger.warning("[shop-intake] decision inspection failed | "
                           "chat=%s", chat_id, exc_info=True)
            return None

    async def _request_registry_refresh(self, chat_id: int) -> None:
        """Best-effort canonical-registry refresh after a source outage.

        This never waits for the network and never fakes a composition: it only
        asks the existing MTProto synchroniser to re-read the chat so the next
        attempt has authoritative data.  When the directory/MTProto is not
        available the caller still returns an honest typed reason.
        """
        try:
            runtime = participant_directory.get_runtime()
            mtproto = getattr(runtime, "mtproto", None) if runtime else None
            if mtproto is None or not getattr(mtproto, "available", False):
                return
            requester = getattr(mtproto, "request_sync", None)
            if callable(requester):
                await requester(int(chat_id), reason="vote_electorate")
            if self._profile_service is not None:
                self._profile_service.invalidate(int(chat_id))
        except Exception:      # noqa: BLE001 — refresh is best effort
            logger.info("[shop-intake] registry refresh request failed | "
                        "chat=%s", chat_id, exc_info=True)

    async def _describe_personality(self, *, user_id: int, chat_id: int,
                                    session_id: str, proposal_text: str,
                                    product: ProductKey,
                                    existing,
                                    duration_seconds: int | None = None,
                                    tier_id: str | None = None,
                                    expected_state: str | None = None,
                                    expected_revision: int | None = None,
                                    thread_id: int | None = None
                                    ) -> IntakeOutcome:
        if len(proposal_text) < 3:
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=_REASON_TEXT["proposal_missing"],
                missing=("proposal",), expected_state=expected_state,
                expected_revision=expected_revision, thread_id=thread_id)
        spec = self._catalog.get_spec(product)
        if duration_seconds is None and existing is not None:
            stored = dict(getattr(existing, "intent", {}) or {})
            duration_seconds = stored.get("duration_seconds")
        try:
            duration = int(duration_seconds) if duration_seconds is not None \
                else int(spec.default_duration_seconds or 86400)
        except (TypeError, ValueError):
            duration = int(spec.default_duration_seconds or 86400)
        decision = await self._decision_facts(
            chat_id=chat_id, user_id=user_id)
        return await self._preview(
            session_id=session_id, user_id=user_id, chat_id=chat_id,
            product=product, proposal_text=proposal_text,
            duration_seconds=duration, intent=None, decision=decision,
            tier_id=tier_id, expected_state=expected_state,
            expected_revision=expected_revision, thread_id=thread_id)

    def _missing_question(self, missing: tuple[str, ...],
                          capability: str | None = None) -> str:
        parts: list[str] = []
        if "target" in missing:
            parts.append(_target_question(capability))
        if "duration" in missing:
            parts.append(_duration_question(capability))
        if "capability" in missing:
            parts.append(_REASON_TEXT["capability_required"])
        if "schedule" in missing:
            parts.append("Уточни расписание: например, «каждый вечер в 19:00».")
        if "effect_duration" in missing:
            parts.append("На сколько времени ограничивать при каждом запуске?")
        return " ".join(parts) or "Уточни действие."

    def _late_state(self, session, session_id: str) -> IntakeOutcome:
        """Result after another writer won the CAS (no overwrite happened)."""
        if session is None:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Оформление устарело. Открой /shop заново.",
                                 reason="missing")
        if session.state == votes.SESSION_PURCHASED:
            return IntakeOutcome(STATUS_PURCHASED, session_id=session_id,
                                 order_id=session.order_id,
                                 text="Заказ уже создан.")
        if session.state == votes.SESSION_CANCELLED:
            return IntakeOutcome(STATUS_CANCELLED, session_id=session_id,
                                 text="Оформление отменено.")
        if session.state == votes.SESSION_EXPIRED:
            return IntakeOutcome(STATUS_EXPIRED, session_id=session_id,
                                 text="Предложение устарело. Опиши действие "
                                      "заново.")
        if session.state == votes.SESSION_PURCHASING:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Подтверждение уже обрабатывается.")
        return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                             text="Предложение изменилось. Обновите карточку.",
                             reason="state_changed")

    async def _refuse_own_bot(self, *, session_id: str, user_id: int,
                              chat_id: int, product: ProductKey,
                              proposal_text: str, question: str,
                              params: Mapping[str, Any] | None = None,
                              expected_state: str | None = None,
                              expected_revision: int | None = None
                              ) -> IntakeOutcome:
        """Finish an own-bot moderation attempt without any financial effect.

        The checkout draft (if any) is cancelled cleanly: no order, invoice,
        vote or obligation is created, and independent sessions are untouched.
        The caller (panel/dialog layer) removes the open window and delivers the
        truthful reason instead of asking for a participant.
        """
        current = self._store.session(session_id) if session_id else None
        if (current is not None
                and int(getattr(current, "user_id", 0)) == int(user_id)
                and int(getattr(current, "chat_id", 0)) == int(chat_id)
                and str(getattr(current, "state", "")) in (
                    votes.SESSION_PURCHASED, votes.SESSION_PURCHASING)):
            # A concurrent confirm/purchase owns the order now.  The late
            # own-bot refusal must not bypass CAS and become terminal UI.
            return self._late_state(current, session_id)
        if (current is not None
                and int(getattr(current, "user_id", 0)) == int(user_id)
                and int(getattr(current, "chat_id", 0)) == int(chat_id)
                and str(getattr(current, "state", "")) != votes.SESSION_PURCHASED):
            expected = (expected_state if expected_state is not None
                        else current.state)
            expected_rev = (int(expected_revision)
                            if expected_revision is not None
                            else int(current.revision))
            updated = await self._store.run_async(
                "update_session", session_id,
                state=votes.SESSION_CANCELLED, question="", missing=(),
                preview={}, revision=expected_rev + 1,
                expected_state=expected, expected_revision=expected_rev)
            if not updated:
                # A concurrent legitimate writer won the presented revision.
                # Do not report an own-bot refusal that the panel would turn
                # into terminal UI effects; return the winner's current state.
                fresh = self._store.session(session_id)
                return self._late_state(fresh, session_id)
        return IntakeOutcome(STATUS_UNAVAILABLE, session_id=session_id or "",
                             text=question, reason="target_own_bot")

    async def _clarify(self, *, session_id: str, user_id: int, chat_id: int,
                       product: ProductKey, proposal_text: str,
                       question: str, missing: tuple[str, ...],
                       intent: Mapping[str, Any] | None = None,
                       established: moderation.ReplyTarget | None = None,
                       params: Mapping[str, Any] | None = None,
                       preview: Mapping[str, Any] | None = None,
                       expected_state: str | None = None,
                       expected_revision: int | None = None,
                       thread_id: int | None = None
                       ) -> IntakeOutcome:
        now = self._now()
        current = self._store.session(session_id) if session_id else None
        expired = await self._expired_outcome(current, session_id)
        if expired is not None:
            return expired
        if "target_ambiguous" in missing and "target" not in missing:
            # A conflict leaves no confirmed participant. Use the same marker
            # as a rejected target so neither panel nor store revives it.
            missing = (*missing, "target")
        stored_intent = dict(intent or {})
        if current is not None and isinstance(
                getattr(current, "intent", None), Mapping):
            stored_intent = {**dict(current.intent), **stored_intent}
        address_supplied = bool(
            established is not None
            and (established.user_id is not None
                 or established.message_id is not None))
        merged_params: dict[str, Any] = {}
        if current is not None:
            merged_params.update(self._stored_params(current))
        if isinstance(intent, Mapping) and isinstance(
                intent.get("params"), Mapping):
            merged_params.update(
                {key: value for key, value in intent["params"].items()
                 if _meaningful(value)})
        if isinstance(params, Mapping):
            # The caller passes the full effective parameter set for this
            # turn: a key it omits is genuinely not part of the request (e.g.
            # a kick has no duration, so an old one must not survive).
            for key in _ESTABLISHED_KEYS:
                if key in params and _meaningful(params[key]):
                    merged_params[key] = params[key]
                else:
                    merged_params.pop(key, None)
            # `IntentDraft.as_params()` names the action `capability`, while
            # parser-built params use `action`.  Both are the same effective
            # fact: a changed action must win over the stored one.
            new_action = str(params.get("action")
                             or params.get("capability") or "").strip().lower()
            if new_action:
                merged_params["capability"] = new_action
                merged_params["action"] = new_action
            else:
                merged_params["capability"] = str(
                    merged_params.get("capability")
                    or merged_params.get("action") or "").strip().lower()
        capability = str(merged_params.get("capability")
                         or merged_params.get("action") or "").strip().lower()
        if capability:
            merged_params["capability"] = capability
            merged_params["action"] = capability
            # Mirror the flat durable shape (`IntentDraft.as_intent`) used by
            # the edit path, so action/term are read from one source.
            stored_intent["capability"] = capability
            stored_intent["duration_seconds"] = merged_params.get(
                "duration_seconds")
            stored_intent["indefinite"] = bool(
                merged_params.get("indefinite"))
            stored_intent["match_media"] = str(
                merged_params.get("match_media") or "")
            stored_intent["cadence"] = int(merged_params.get("cadence") or 1)
        if address_supplied:
            # The effective addressee is ONE fact.  An explicit user target
            # correction must replace the old one in every durable
            # representation (flat intent, nested params, addressee) instead
            # of being ignored by setdefault/max-merge.  This is the shared
            # boundary used by describe, edit, retry and restart.
            stored_intent["addressee"] = established.as_mapping()
            if established.user_id is not None:
                target_id = int(established.user_id)
                stored_intent["target_user_id"] = target_id
                merged_params["target_user_id"] = target_id
            else:
                stored_intent.pop("target_user_id", None)
                merged_params.pop("target_user_id", None)
            if established.message_id is not None:
                message_id = int(established.message_id)
                stored_intent["target_message_id"] = message_id
                merged_params["message_id"] = message_id
            else:
                stored_intent.pop("target_message_id", None)
                merged_params.pop("message_id", None)
            if established.username:
                stored_intent["target_username"] = str(established.username)
                merged_params["target_username"] = str(established.username)
            else:
                stored_intent.pop("target_username", None)
                merged_params.pop("target_username", None)
            stored_intent["target_label"] = moderation.sanitize_target_label(
                established.name)
        if "vote_conditions" in missing:
            # A vote plan that could not be produced is obsolete for the next
            # attempt; do not keep a frozen policy for a changed target/action.
            stored_intent.pop("vote_policy", None)
        if merged_params:
            stored_intent["params"] = merged_params
        # A target-scoped clarification means the buyer rejected/left the
        # addressee without choosing a confirmed new one.  The earlier target
        # is then not an established identity: drop it from the durable
        # representations so a stale duration/action callback or a later
        # relation=continue turn cannot rebuild a confirmable proposal for
        # it.  A typed source-unavailable answer keeps only its honest pending
        # identity (username/mention/status), never the previously confirmed
        # addressee or user id.
        target_missing = is_target_scoped_missing(missing)
        if target_missing and not address_supplied:
            pending_source: dict[str, Any] = {}
            for source in (params, intent):
                if not isinstance(source, Mapping):
                    continue
                candidates = [source]
                nested_source = source.get("params")
                if isinstance(nested_source, Mapping):
                    candidates.append(nested_source)
                for candidate in candidates:
                    if str(candidate.get("target_resolution")
                           or "") != "source_unavailable":
                        continue
                    pending_source["target_resolution"] = "source_unavailable"
                    for key in ("target_username", "target_mention",
                                "target_label"):
                        value = candidate.get(key)
                        if _meaningful(value):
                            pending_source[key] = value
            for key in _TARGET_IDENTITY_PARAM_KEYS:
                stored_intent.pop(key, None)
                merged_params.pop(key, None)
            stored_intent.pop("addressee", None)
            nested = stored_intent.get("params")
            if isinstance(nested, Mapping):
                stored_intent["params"] = _without_target_identity(nested)
            if pending_source:
                for key in ("target_username", "target_mention",
                            "target_label"):
                    if key in pending_source:
                        stored_intent[key] = pending_source[key]
                merged_params.update(pending_source)
                stored_intent["params"] = merged_params
            elif merged_params:
                stored_intent["params"] = merged_params
            else:
                stored_intent.pop("params", None)
        clear_preview = (
            current is not None and preview is None
            and (address_supplied or target_missing
                 or "vote_conditions" in missing))
        fresh = self._store.session(session_id) if session_id else None
        expired = await self._expired_outcome(fresh, session_id)
        if expired is not None:
            return expired
        session = votes.CheckoutSession(
            session_id=session_id, user_id=int(user_id),
            chat_id=int(chat_id), product_key=product.value,
            state=votes.SESSION_COLLECTING,
            proposal_text=proposal_text, intent=stored_intent,
            missing=tuple(str(item) for item in missing),
            question=question, preview=dict(preview or {}),
            expires_at=now + (await self._policy(int(chat_id))).session_ttl_seconds,
            created_at=now, updated_at=now,
            thread_id=(int(thread_id) if thread_id is not None else None))
        if current is None:
            if not await self._store.run_async("create_session", session):
                return self._late_state(self._store.session(session_id),
                                        session_id)
            written_revision = int(session.revision)
        else:
            expected = (expected_state if expected_state is not None
                        else current.state)
            expected_rev = (int(expected_revision)
                            if expected_revision is not None
                            else int(current.revision))
            preview_payload = (
                None if preview is None and not clear_preview
                else ({} if clear_preview else dict(preview or {})))
            updated = await self._store.run_async("update_session",
                session_id, state=votes.SESSION_COLLECTING,
                proposal_text=proposal_text, intent=stored_intent,
                question=question, missing=missing,
                preview=preview_payload,
                expires_at=now + (await self._policy(int(chat_id))).session_ttl_seconds,
                revision=expected_rev + 1,
                thread_id=thread_id,
                expected_state=expected,
                expected_revision=expected_rev)
            if not updated:
                return self._late_state(self._store.session(session_id),
                                        session_id)
            written_revision = expected_rev + 1
        return IntakeOutcome(STATUS_CLARIFICATION, session_id=session_id,
                             question=question, missing=missing,
                             text=question, preview=dict(preview or {}),
                             revision=int(written_revision or 0),
                             written_revision=written_revision)

    async def _bot_rights(self, chat_id: int) -> dict[str, Any]:
        bot = getattr(self._service, "bot", None)
        bot_id = getattr(bot, "id", None) if bot is not None else None
        if bot is None or bot_id is None:
            return bot_member_rights(None, member_error=True)
        try:
            member = await bot.get_chat_member(
                chat_id=int(chat_id), user_id=int(bot_id))
        except Exception:      # noqa: BLE001 — no proof = unknown, not denial
            logger.warning("[shop-intake] bot rights unavailable | chat=%s",
                           chat_id, exc_info=True)
            return bot_member_rights(None, member_error=True)
        if member is None:
            return bot_member_rights(None, member_error=True)
        status = _member_status(member)
        chat_permissions = None
        permissions_known = False
        if status == "member":
            # A regular member has no per-member poll flag; the chat's default
            # ChatPermissions is the only real source.  Absence of the chat
            # object is unknown, not a denial.
            try:
                chat = await bot.get_chat(int(chat_id))
            except Exception:      # noqa: BLE001 — unknown, not "no right"
                logger.warning("[shop-intake] chat permissions unavailable | "
                               "chat=%s", chat_id, exc_info=True)
                return bot_member_rights(member, chat_permissions_known=False)
            chat_permissions = getattr(chat, "permissions", None)
            permissions_known = True
        return bot_member_rights(
            member, chat_permissions=chat_permissions,
            chat_permissions_known=permissions_known)

    @staticmethod
    def _vote_majority_against(vote) -> bool:
        from services import moderation_interaction as interaction
        if str(getattr(vote, "state", "")) != votes.VOTE_REJECTED:
            return False
        result = vote.result if isinstance(vote.result, Mapping) else {}
        if result.get("tally_verified") is False:
            return False
        if result.get("outcome_verified") is False:
            return False
        if result.get("approved") is not False:
            return False
        yes = result.get("yes")
        no = result.get("no")
        if isinstance(yes, bool) or isinstance(no, bool):
            return False
        if not isinstance(yes, int) or not isinstance(no, int):
            return False
        if yes < 0 or no < 0 or yes + no <= 0 or no <= yes:
            return False
        reason = str(result.get("reason") or vote.failure_reason or "")
        if reason not in ("", "vote_not_passed"):
            return False
        # A later decisive event on the same vote means the old rejection is
        # not the last fact of that attempt.
        return True

    def _voted_events_after_reject(self, vote) -> bool:
        try:
            events = self._store.events(vote.vote_id)
        except Exception:      # noqa: BLE001 — unreadable history = no claim
            return True
        rejected_at = 0
        for event in events or ():
            if str(event.get("action") or "") == "rejected":
                rejected_at = max(rejected_at, int(event.get("at") or 0))
        if rejected_at <= 0:
            return False
        later = {"approved", "executed", "executing", "cancelled", "expired",
                 "removed", "unmuted", "unban", "media_allow", "no_refund"}
        for event in events or ():
            if int(event.get("at") or 0) >= rejected_at and \
                    str(event.get("action") or "") in later:
                return True
        return False

    def _visible_target_votes(self, *, chat_id: int, target_user_id: int,
                              thread_id: int | None):
        try:
            records = self._store.target_votes(
                int(chat_id), int(target_user_id),
                capabilities=("mute", "unmute"))
        except Exception:      # noqa: BLE001 — history unreadable = no claim
            return []
        visible = []
        current_thread = (int(thread_id) if thread_id is not None else 0)
        for vote in records:
            intent = vote.intent if isinstance(vote.intent, Mapping) else {}
            saved = intent.get("thread_id")
            try:
                saved_thread = int(saved) if saved is not None else 0
            except (TypeError, ValueError):
                saved_thread = 0
            if saved_thread != current_thread:
                continue
            visible.append(vote)
        visible.sort(key=lambda item: (
            int(getattr(item, "created_at", 0) or 0),
            int(getattr(item, "updated_at", 0) or 0),
            int(getattr(item, "revision", 0) or 0),
            str(getattr(item, "vote_id", "") or "")))
        return visible

    async def _no_action_outcome(self, *, session_id: str, user_id: int,
                                 chat_id: int, product: ProductKey,
                                 proposal_text: str, intent,
                                 assessment, thread_id: int | None
                                 ) -> IntakeOutcome:
        state = assessment.state
        capability = str(getattr(intent, "capability", "") or "")
        username = str(getattr(intent, "target_username", "") or "").lstrip("@")
        label = str(getattr(intent, "target_label", "") or "")
        who = ("@" + username) if username else (label or "участник")
        parts: list[str] = []
        if capability == moderation.CAP_UNMUTE:
            if state is not None and bool(getattr(state, "banned", False)):
                parts.append(
                    f"У {who} сейчас бан, а не мут. Размут здесь не "
                    "применим; снять бан может отдельное действие «Разбан».")
            elif state is not None and not bool(getattr(state, "member", False)):
                parts.append(f"У {who} сейчас нет действующего мута.")
            else:
                text = f"У {who} сейчас нет мута."
                media_labels: list[str] = []
                if state is not None and bool(getattr(state, "restricted", False)):
                    from services import moderation_interaction as interaction
                    perms = moderation.permissions_mapping(
                        getattr(state, "send_permissions", None))
                    labels = {
                        "can_send_photos": "фото",
                        "can_send_videos": "видео",
                        "can_send_documents": "документов",
                        "can_send_audios": "аудио",
                        "can_send_voice_notes": "голосовых",
                        "can_send_video_notes": "видеосообщений",
                        "can_send_other_messages": "стикеров",
                    }
                    for field in interaction.MEDIA_SEND_PERMISSION_FIELDS:
                        if perms.get(field) is False and field in labels:
                            media_labels.append(labels[field])
                if media_labels:
                    if len(media_labels) == 1:
                        media_text = media_labels[0]
                    elif len(media_labels) == len(labels):
                        media_text = "медиа"
                    else:
                        media_text = ", ".join(media_labels)
                    text = (f"Мута на сообщения нет. У {who} ограничена "
                            f"отправка {media_text}.")
                parts.append(text)
            # Active shop obligation (deferred/renewal) is not absence of a
            # future restriction; show its real stage and do not promise it
            # will not appear.
            obligation = False
            try:
                from services import moderation_deferred
                obligation = await moderation_deferred.active_obligation_exists(
                    self._db, chat_id=int(chat_id),
                    user_id=getattr(intent, "target_user_id", None),
                    capability="mute")
            except Exception:      # noqa: BLE001
                obligation = False
            history_records = self._visible_target_votes(
                chat_id=int(chat_id),
                target_user_id=getattr(intent, "target_user_id", None),
                thread_id=thread_id)
            latest = history_records[-1] if history_records else None
            if obligation:
                parts.append(
                    "Оформленное ограничение ещё действует в очереди/"
                    "продлении; управляй им через соответствующее оформление.")
            elif latest is not None:
                state_name = str(getattr(latest, "state", ""))
                if state_name in (votes.VOTE_PUBLISHING, votes.VOTE_OPEN,
                                  votes.VOTE_FINALIZING):
                    parts.append("Мута пока нет. Голосование еще идет.")
                elif state_name in (votes.VOTE_APPROVED,
                                    votes.VOTE_EXECUTING):
                    parts.append(
                        "Голосование одобрено; ограничение ещё не применено.")
                elif (state_name == votes.VOTE_REJECTED
                      and self._vote_majority_against(latest)
                      and not self._voted_events_after_reject(latest)):
                    parts.append(
                        "В прошлый раз большинство проголосовало против, "
                        "поэтому по тому голосованию мут не вводили.")
        else:
            parts.append("Запрошенное действие сейчас не применимо.")
        text = " ".join(part for part in parts if part).strip()
        # Close only this related draft; no order/reserve/vote exists here.
        current = self._store.session(session_id)
        if current is not None and current.state in (
                votes.SESSION_COLLECTING, votes.SESSION_PREVIEW):
            try:
                await self._store.run_async(
                    "update_session", session_id,
                    state=votes.SESSION_CANCELLED,
                    expected_state=current.state,
                    expected_revision=int(current.revision))
            except Exception:      # noqa: BLE001 — closing draft is best effort
                logger.info("[shop-intake] no_action draft close failed",
                            exc_info=True)
        return IntakeOutcome(
            STATUS_NO_ACTION, session_id=session_id, text=text,
            reason=assessment.no_action_reason)

    async def _effect_for_timer(
            self, *, chat_id: int, intent_params: Mapping | None,
            capability: str, target_user_id: int | None,
            effect_seconds: int | None, moment: int,
            assessment=None) -> tuple[int | None, str]:
        """Projected effect used to select the vote timer (same as plan).

        An active restriction extends the effective term, so the timer range
        must be resolved from ``projected_total`` (or the purchased term when
        there is no projection), exactly as ``_plan_vote`` does.  Returning it
        lets the material rules hash the *selected* timer rather than a raw
        config or the unprojected term.
        """
        if not isinstance(intent_params, Mapping) or target_user_id is None:
            return effect_seconds, ""
        bot = getattr(self._service, "bot", None)
        if bot is None:
            return effect_seconds, ""
        if assessment is not None:
            interaction_decision = assessment.decision
            state = assessment.state
            applicability = assessment.reason or assessment.no_action_reason
        else:
            try:
                interaction_decision, state, applicability = \
                    await moderation.assess_intent(
                        bot, self._db, chat_id=int(chat_id),
                        intent=dict(intent_params), now=moment)
            except Exception:      # noqa: BLE001 — unknown projected basis
                return None, "chat_facts_unavailable"
        if applicability:
            return None, applicability
        projected_total: int | None = None
        if capability in (moderation.CAP_MUTE, moderation.CAP_BAN,
                          moderation.CAP_UNMUTE, moderation.CAP_UNBAN):
            affected = {moderation.CAP_UNMUTE: moderation.CAP_MUTE,
                        moderation.CAP_UNBAN: moderation.CAP_BAN}.get(
                            capability, capability)
            current_until = None
            if state is not None:
                current_until = (state.mute_until
                                 if affected == moderation.CAP_MUTE
                                 else state.ban_until)
            if (interaction_decision is not None
                    and interaction_decision.effective_until is not None):
                projected_total = max(
                    0, int(interaction_decision.effective_until) - moment)
        return (projected_total if projected_total is not None
                else effect_seconds), ""

    async def _plan_vote(
        self, *, chat_id: int, user_id: int, intent,
        duration_seconds: int | None, decision=None, session=None,
        scoped_policy=None, effect_for_timer: int | None = None,
        timer_sink: dict | None = None, assessment=None,
    ) -> tuple[vote_policy.VotePlan | None, dict[str, Any] | None, str]:
        """Deterministic plan for a new quorum-free vote.

        New votes do not read ``ParticipationProfileService``, an electorate
        snapshot, class bounds, reachability or notification policy.  The only
        inputs are the already resolved typed intent/target, the server timer
        configuration and the real bot rights needed for the poll + pin.  A
        roster that is partial or unreadable cannot block publication: the
        final decision uses the ballots actually cast (``_tally``).

        Returns ``(plan, policy_document, reason)``.  A real typed reason is
        still returned for genuine invariants (missing target/membership,
        bot rights, invalid timer config).  The lifecycle legacy fallback
        remains only for durable old rows, never for a new intake.
        """
        bot = getattr(self._service, "bot", None)
        if bot is None:
            return None, None, "policy_unavailable"
        chat_decision = decision
        if intent is not None:
            capability = str(getattr(intent, "capability", "") or "")
            effect_seconds = getattr(intent, "duration_seconds", None)
            cadence = int(getattr(intent, "cadence", 1) or 1)
            target_user_id = getattr(intent, "target_user_id", None)
            target_scope = ("message"
                            if capability in (moderation.CAP_DELETE_MESSAGE,
                                              moderation.CAP_DELETE_NEW)
                            else "member")
        else:
            capability = "personality_change"
            effect_seconds = duration_seconds
            cadence = 1
            target_user_id = None
            target_scope = "chat"
        rights = await self._bot_rights(chat_id)
        moment = int(self._now())
        if effect_for_timer is None:
            effect_for_timer, timer_reason = await self._effect_for_timer(
                chat_id=int(chat_id),
                intent_params=(intent.as_params()
                               if intent is not None else None),
                capability=capability, target_user_id=target_user_id,
                effect_seconds=effect_seconds, moment=moment,
                assessment=assessment)
            if timer_reason:
                return None, None, timer_reason
        if timer_sink is not None:
            timer_sink["effect"] = effect_for_timer
        indefinite = bool(getattr(intent, "indefinite", False)) \
            if intent is not None else False
        if scoped_policy is None:
            # Direct/legacy callers may not pass a snapshot; the preview path
            # always does, so its card/document/material share one read.
            scoped_policy, policy_reason = \
                await self._checked_scoped_vote_policy(int(chat_id))
            if scoped_policy is None:
                return None, None, (policy_reason or "policy_unavailable")
        # One deterministic rule for every chat size: a native poll decided by
        # «За» > «Против» after the timer. Chat size, participant count,
        # turnout and owner status never select another route.
        mode = vote_policy.DECISION_POLL
        # The mandatory poll pin is part of the published poll, so the bot's
        # real chat rights are proven BEFORE payment, not after the charge.
        # An unknown/failed rights read is a recoverable state, never a
        # permanent "cannot".
        if not rights.get("rights_known", False):
            return None, None, "bot_rights_unavailable"
        if rights.get("can_send_polls") is not True:
            return None, None, "bot_cannot_poll"
        if rights.get("can_pin_messages") is not True:
            return None, None, "bot_cannot_pin"
        if capability == "personality_change":
            # Collective personality change uses the same subsystem and has
            # no moderation-action timer row; the global configured poll
            # duration is its deterministic server timer (not a class rule).
            timer_seconds = int(scoped_policy.poll_seconds)
        else:
            try:
                timer_seconds = votes.resolve_vote_timer(
                    scoped_policy, capability,
                    effect_seconds=effect_for_timer,
                    indefinite=bool(indefinite))
            except votes.TimerConfigError:
                return None, None, "timer_config_invalid"
        if int(timer_seconds) <= 0:
            return None, None, "timer_config_invalid"
        # ``VotePlan`` is the shared container used by the legacy builders;
        # its adaptive fields are filled with fixed non-adaptive values here
        # and are deliberately NOT frozen into the new document below.
        plan = vote_policy.VotePlan(
            urgency="normal",
            impact="moderate",
            reversibility="high",
            poll_duration_seconds=int(timer_seconds),
            quorum=0,
            approval_threshold=vote_policy.ApprovalThreshold(
                1, 2, vote_policy.COMPARISON_STRICTLY_GREATER),
            minimum_open_seconds=0,
            early_completion=False,
            notification_strategy="none",
            pin_important=True,
            reminder_strategy="none",
            proposal_validity_seconds=0,
            rationale="",
        )
        document = conditions.build_deterministic_document(
            capability=capability,
            duration_seconds=(int(effect_seconds)
                              if effect_seconds is not None else None),
            cadence=cadence,
            target_scope=target_scope,
            target_user_id=target_user_id,
            target_username=(getattr(intent, "target_username", "")
                             if intent is not None else ""),
            target_label=(moderation.sanitize_target_label(
                getattr(intent, "target_label", ""))
                if intent is not None else ""),
            target_message_id=(getattr(intent, "target_message_id", None)
                               if intent is not None else None),
            initiator_user_id=int(user_id),
            # The deterministic condition hash must depend on the conditions,
            # not on how many times the card was redrawn: a stale-confirm
            # re-preview must keep the same policy_id.  The durable order/quote
            # revision is stored separately on the vote row.
            revision=1,
            decision_mode=mode,
            poll_duration_seconds=int(timer_seconds),
            indefinite=indefinite,
            match_media=(str(getattr(intent, "match_media", "") or "")
                         if intent is not None else ""),
            schedule=(dict(getattr(intent, "schedule", None) or {})
                      if intent is not None and getattr(
                          intent, "schedule", None) else None),
            effect_duration_seconds=(getattr(
                intent, "effect_duration_seconds", None)
                if intent is not None else None),
            planner_meta={
                "mode": "server_deterministic",
                "attempts": 0,
                "repaired": False,
                "fallback_used": False,
                "issues": [],
            },
        )
        return plan, document, ""

    async def _preview(self, *, session_id: str, user_id: int, chat_id: int,
                       product: ProductKey, proposal_text: str,
                       duration_seconds: int | None,
                       intent: moderation.IntentDraft | None,
                       decision=None,
                       tier_id: str | None = None,
                       expected_state: str | None = None,
                       expected_revision: int | None = None,
                       thread_id: int | None = None
                       ) -> IntakeOutcome:
        current = self._store.session(session_id)
        expired = await self._expired_outcome(current, session_id)
        if expired is not None:
            return expired
        if (current is not None and expected_state is not None
                and current.state != expected_state):
            return self._late_state(current, session_id)
        if (current is not None and expected_revision is not None
                and int(current.revision) != int(expected_revision)):
            return self._late_state(current, session_id)
        indefinite = bool(intent.indefinite) if intent is not None else False
        # §4: for a reverse action check access/rights/target applicability
        # BEFORE tariff, duration question, vote availability or order.
        assessment = None
        if (product is ProductKey.MODERATION and intent is not None
                and moderation.is_reverse_capability(intent.capability)
                and intent.target_user_id is not None):
            assessment = await moderation.assess_intent_detailed(
                getattr(self._service, "bot", None) or _NullBot(),
                self._db, chat_id=int(chat_id),
                intent=dict(intent.as_params()), now=int(self._now()))
            if assessment.no_action_reason:
                return await self._no_action_outcome(
                    session_id=session_id, user_id=int(user_id),
                    chat_id=int(chat_id), product=product,
                    proposal_text=proposal_text, intent=intent,
                    assessment=assessment, thread_id=thread_id)
            if assessment.reason == "protected_restriction":
                text = _VOTE_REASON_TEXT["protected_restriction"]
                if intent.capability == moderation.CAP_UNMUTE:
                    text = "Мут действует. " + text
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id,
                    text=text, reason="protected_restriction")
            if assessment.reason:
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id,
                    text=_vote_reason_text(assessment.reason, False)
                    or _VOTE_REASON_TEXT.get(
                        assessment.reason,
                        "Не удалось проверить текущее состояние. Попробуй "
                        "ещё раз."),
                    reason=assessment.reason,
                    retryable=assessment.reason in (
                        "membership_unverified", "permissions_unverified"))
            if (intent.capability == moderation.CAP_UNMUTE
                    and assessment.baseline):
                intent = replace(
                    intent,
                    restriction_expected_until=(
                        assessment.baseline.get(
                            "restriction_expected_until")),
                    restriction_expected_indefinite=bool(
                        assessment.baseline.get(
                            "restriction_expected_indefinite")),
                    restriction_expected_revision=(
                        assessment.baseline.get(
                            "restriction_expected_revision")),
                    restriction_expected_effect_key=str(
                        assessment.baseline.get(
                            "restriction_expected_effect_key") or ""))
        elif (product is ProductKey.MODERATION and intent is not None
                and intent.capability == moderation.CAP_MEDIA_RESTRICT
                and intent.target_user_id is not None):
            # Media restriction applicability before any tariff/vote/order:
            # fully covered term (active mute) is not sold; a longer term is
            # deferred honestly until the mute ends.
            assessment = await moderation.assess_intent_detailed(
                getattr(self._service, "bot", None) or _NullBot(),
                self._db, chat_id=int(chat_id),
                intent=dict(intent.as_params()), now=int(self._now()))
            if assessment.reason and assessment.reason not in (
                    "membership_unverified", "permissions_unverified"):
                text = ""
                disclosure = getattr(
                    getattr(assessment, "decision", None),
                    "disclosure", None)
                if (isinstance(disclosure, Mapping)
                        and disclosure.get("code") == "fully_covered_by_mute"):
                    text = _fully_covered_mute_text(
                        disclosure, self._now())
                if not text:
                    text = (_vote_reason_text(assessment.reason, False)
                            or _VOTE_REASON_TEXT.get(
                                assessment.reason,
                                "Не удалось проверить текущее состояние. "
                                "Попробуй ещё раз."))
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id, text=text,
                    reason=assessment.reason,
                    retryable=assessment.reason in (
                        "membership_unverified", "permissions_unverified"))
        if intent is not None and thread_id is not None \
                and getattr(intent, "thread_id", None) != int(thread_id):
            intent = replace(intent, thread_id=int(thread_id))
        params = self._target_params(
            product_key=product.value, session_id=session_id, intent=intent,
            proposal_text=proposal_text, chat_id=int(chat_id),
            thread_id=thread_id)
        if (not indefinite and duration_seconds is not None and not tier_id):
            catalog = await self._scoped_catalog(int(chat_id))
            action_key = (moderation_action_key(params)
                          if product is ProductKey.MODERATION else None)
            effective = catalog.effective(product, action_key=action_key)
            exact_tiers = [
                tier for tier in effective.finite_tiers
                if effective.tier_supported(tier)
                and int(getattr(tier, "duration_seconds", 0) or 0)
                == int(duration_seconds)
            ]
            if len(exact_tiers) > 1:
                # Two real tiers share the requested duration.  This is not a
                # missing term: offer the real options (each with its stable
                # tier id) and let the user choose; never silently charge the
                # first one.
                options = await self._duration_options(
                    product=product, user_id=int(user_id),
                    chat_id=int(chat_id), target=params, current=None)
                if options:
                    stored = self._store.session(session_id)
                    established = self._stored_addressee(stored)
                    pending = None
                    if intent is not None:
                        pending = dict(intent.as_intent())
                        pending["params"] = dict(intent.as_params())
                    question = (
                        f"Есть несколько тарифов на "
                        f"{_human(int(duration_seconds))}. "
                        f"Выбери подходящий.")
                    return await self._clarify(
                        session_id=session_id, user_id=user_id,
                        chat_id=chat_id, product=product,
                        proposal_text=proposal_text, question=question,
                        missing=("duration",), intent=pending,
                        established=established,
                        preview={"duration_options": options},
                        expected_state=expected_state,
                        expected_revision=expected_revision,
                        thread_id=thread_id)
        offer, reason = await self._offer(
            product_key=product.value, user_id=int(user_id),
            chat_id=int(chat_id),
            duration_seconds=(None if indefinite else duration_seconds),
            target=params, indefinite=indefinite, tier_id=tier_id)
        if offer is None:
            # §3: an absent exact term is not silently rounded, upgraded or
            # turned into an indefinite purchase.  When the live catalog has
            # real terms, ask with those actual terms so the user chooses the
            # final conditions.  No option/price is invented here: every entry
            # came from the same scoped catalog evaluation as the main card.
            if reason in (UnavailableReason.INVALID_TIER.value,
                          UnavailableReason.INVALID_DURATION.value) \
                    and product in INTAKE_PRODUCTS \
                    and duration_seconds is not None \
                    and not indefinite:
                question, duration_options, tier_wait = \
                    await self._duration_alternative_question(
                        product=product, user_id=int(user_id),
                        chat_id=int(chat_id), target=params,
                        requested=duration_seconds, indefinite=indefinite)
                if question:
                    stored = self._store.session(session_id)
                    established = self._stored_addressee(stored)
                    pending = None
                    if intent is not None:
                        # Keep every already verified typed parameter across
                        # the new-term question; only the duration is open.
                        pending = dict(intent.as_intent())
                        pending["params"] = dict(intent.as_params())
                    preview = {"duration_options": duration_options}
                    if tier_wait:
                        preview["tier_wait"] = tier_wait
                    return await self._clarify(
                        session_id=session_id, user_id=user_id,
                        chat_id=chat_id, product=product,
                        proposal_text=proposal_text, question=question,
                        missing=("duration",), intent=pending,
                        established=established, preview=preview,
                        expected_state=expected_state,
                        expected_revision=expected_revision,
                        thread_id=thread_id)
            text = _UNAVAILABLE_TEXT.get(reason, "Услуга временно недоступна.")
            if (product is ProductKey.MODERATION
                    and reason == UnavailableReason.ACTION_PRICE_MISSING.value):
                specific = _fixed_action_price_text(intent)
                if specific:
                    text = specific
            # A card that is no longer purchasable must not keep confirming
            # the previous, still-valid-looking fingerprint. Clear it while
            # keeping the session recoverable for a later re-preview.
            stored = self._store.session(session_id)
            if stored is not None and stored.state == votes.SESSION_PREVIEW:
                expected_rev = (int(expected_revision)
                                if expected_revision is not None
                                else int(stored.revision))
                updated = await self._store.run_async("update_session",
                    session_id,
                    preview={"fingerprint": "", "conditions": text,
                             "unavailable": str(reason), "price_xtr": None},
                    revision=expected_rev + 1,
                    expected_state=votes.SESSION_PREVIEW,
                    expected_revision=expected_rev)
                if not updated:
                    return self._late_state(
                        self._store.session(session_id), session_id)
            elif stored is not None:
                return self._late_state(stored, session_id)
            return IntakeOutcome(STATUS_UNAVAILABLE, session_id=session_id,
                                 text=text, reason=reason)
        # A selected stable tier id is canonical: the live catalog owns the
        # meaningful duration even when the shown client card was built before
        # an admin changed that tier.  Keep the preview text, stored intent and
        # fingerprint on the server's actual term instead of the old label.
        if intent is not None and getattr(offer, "tier", None) is not None:
            canonical_indefinite = bool(
                getattr(offer, "indefinite", False))
            canonical_seconds = (None if canonical_indefinite else
                                 int(getattr(offer, "duration_seconds", 0) or 0))
            if (bool(intent.indefinite) != canonical_indefinite
                    or (not canonical_indefinite
                        and canonical_seconds
                        and intent.duration_seconds != canonical_seconds)):
                intent = replace(
                    intent, indefinite=canonical_indefinite,
                    duration_seconds=canonical_seconds)
                if canonical_indefinite:
                    indefinite = True
                    duration_seconds = None
                else:
                    indefinite = False
                    duration_seconds = canonical_seconds
                # The typed intent and its flat/nested params are one durable
                # representation.  Rebuild params from the canonical intent so
                # the session cannot persist an old duration next to the live
                # tier term; preview/confirm/execution all read the same one.
                params = self._target_params(
                    product_key=product.value, session_id=session_id,
                    intent=intent, proposal_text=proposal_text,
                    chat_id=int(chat_id), thread_id=thread_id)
        price_display = offer_price_display(offer)
        price_text = price_display.public_label
        owner_free = _owner_free(offer)
        price_value = _offer_price_xtr(offer)
        free = bool(owner_free or (price_value is not None and price_value <= 0))
        # One scoped-policy snapshot for the plan/document, card text and
        # material rules.  A concurrent save cannot split them.
        policy, policy_reason = await self._checked_scoped_vote_policy(
            int(chat_id))
        if policy is None:
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=_VOTE_REASON_TEXT["chat_facts_unavailable"],
                reason=(policy_reason or "chat_facts_unavailable"),
                retryable=True)
        timer_sink: dict = {}
        plan, policy_document, plan_reason = await self._plan_vote(
            chat_id=int(chat_id), user_id=int(user_id), intent=intent,
            duration_seconds=duration_seconds, decision=decision,
            session=self._store.session(session_id),
            scoped_policy=policy, timer_sink=timer_sink,
            assessment=assessment)
        timer_effect = timer_sink.get("effect")
        if plan_reason:
            reason_text = _vote_reason_text(plan_reason, free)
            if not reason_text:
                reason_text = _UNAVAILABLE_TEXT.get(
                    plan_reason,
                    "Не удалось согласовать условия голосования.")
            if plan_reason in _VOTE_REASON_TRANSIENT:
                # A source/model outage can clear on its own.  Keep the typed
                # intent and every established parameter in the durable session
                # so the next attempt continues the same checkout: no repeated
                # description, no repeated offer, no payment happened yet.
                await self._request_registry_refresh(chat_id)
                stored = self._store.session(session_id)
                if (stored is not None
                        and stored.state not in (votes.SESSION_COLLECTING,
                                                 votes.SESSION_PREVIEW)):
                    return self._late_state(stored, session_id)
                established = None
                if intent is not None and (
                        intent.target_user_id is not None
                        or intent.target_message_id is not None):
                    established = moderation.ReplyTarget(
                        user_id=intent.target_user_id,
                        username=intent.target_username,
                        name=moderation.sanitize_target_label(
                            intent.target_label),
                        message_id=intent.target_message_id)
                elif stored is not None:
                    established = self._stored_addressee(stored)
                pending = (dict(intent.as_intent())
                           if intent is not None else
                           ({"duration_seconds": int(duration_seconds)}
                            if duration_seconds is not None else None))
                pending_params = (dict(intent.as_params())
                                  if intent is not None else None)
                persisted = await self._clarify(
                    session_id=session_id, user_id=int(user_id),
                    chat_id=int(chat_id), product=product,
                    proposal_text=proposal_text, question=reason_text,
                    missing=("vote_conditions",), intent=pending,
                    established=established, params=pending_params,
                    expected_state=expected_state,
                    expected_revision=expected_revision,
                    thread_id=thread_id)
                if persisted.status != STATUS_CLARIFICATION:
                    return persisted
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=persisted.session_id,
                    text=(reason_text + " Поручение и параметры сохранены — "
                          "можно повторить."),
                    reason=plan_reason, retryable=True)
            return IntakeOutcome(STATUS_UNAVAILABLE, session_id=session_id,
                                 text=reason_text, reason=plan_reason)
        if policy_document is not None:
            fixed = conditions.limits_from_policy(policy_document)
            poll_seconds = int(fixed.get("poll_seconds") or 0)
            effective_quorum = int(fixed.get("quorum") or 0)
            quorum_source = "policy"
            approval_text = conditions.threshold_text(
                dict(fixed.get("threshold") or {}))
            policy_mode = "deterministic"
        else:
            # No verified document: keep the preview honest and quorum-free.
            fixed = {}
            effective_quorum = 0
            quorum_source = "configured"
            poll_seconds = int(policy.poll_seconds)
            approval_text = "строгое большинство «За»"
            policy_mode = "legacy_fixed"
        # Every new vote is an ordinary poll; there is no owner-confirmation
        # card and no chat-size alternative.
        owner_mode = False
        if intent is not None:
            # Owner §5/§6: one human question, one actual price/vote fact.
            # No technical "Действие/Участник/Срок действия" lines.  Prefer
            # the unambiguous @username over an emoji-only display name.
            who = moderation.preview_target(intent)
            title = moderation.build_question(intent, who=who)
            if free:
                price_line = "Бесплатно. Решает голосование."
            else:
                price_line = (f"{price_text}. При отклонении "
                              "голосования — возврат.")
            lines = [title, "", price_line]
            media_disclosure = getattr(
                getattr(assessment, "decision", None), "disclosure", None)
            if (isinstance(media_disclosure, Mapping)
                    and media_disclosure.get("code") == "deferred_after_mute"):
                mute_left = max(
                    0, int(media_disclosure.get("mute_until") or 0)
                    - int(self._now()))
                if media_disclosure.get("indefinite"):
                    lines.append(
                        f"Сейчас действует мут ещё "
                        f"{moderation.natural_duration(mute_left)}. После его "
                        "окончания запрет медиа будет действовать бессрочно; "
                        "обычный текст останется разрешён.")
                else:
                    independent = max(
                        0, int(media_disclosure.get("independent_seconds") or 0))
                    lines.append(
                        f"Сейчас действует мут ещё "
                        f"{moderation.natural_duration(mute_left)}. После его "
                        f"окончания запрет медиа будет действовать ещё "
                        f"{moderation.natural_duration(independent)} — до "
                        "конца выбранного срока; обычный текст останется "
                        "разрешён.")
            lines.append(self._decision_line(
                effective_quorum, quorum_source,
                (decision.eligible_voters
                 if decision is not None else None),
                poll_seconds, approval_text))
            admin_note = moderation.admin_demotion_note(intent)
            if admin_note:
                lines.append(admin_note)
            if intent.schedule:
                lines.append(
                    "Расписание: "
                    f"{moderation.schedule_phrase(intent)}; одно "
                    f"ограничение — {_human(intent.effect_duration_seconds)}.")
            if intent.capability == moderation.CAP_DELETE_NEW:
                every = ("каждое" if intent.cadence <= 1
                         else f"каждое {intent.cadence}-е")
                media = moderation.media_phrase(intent)
                only = f" (только {media})" if media else ""
                lines.append(f"Удалять: {every} новое сообщение{only}.")
            over_free = bool(
                offer.effective.free_upto_seconds
                and offer.active_restriction_seconds is not None
                and offer.projected_restriction_seconds is not None
                and int(offer.projected_restriction_seconds)
                > int(offer.effective.free_upto_seconds)
                and int(offer.effective_price_xtr or 0) > 0
                and intent.duration_seconds)
            if over_free:
                lines.append(
                    f"Ограничение продлится ещё на "
                    f"{_human(intent.duration_seconds)}. Общий оставшийся "
                    f"срок превысит бесплатные "
                    f"{_human(int(offer.effective.free_upto_seconds))}.")
            text = "\n".join(lines)
        else:
            shown_price = "Бесплатно" if free else price_text
            lines = [
                "Предложение новой личности",
                f"Личность: {proposal_text}",
                "Область: этот чат.",
                f"Срок роли: {_human(duration_seconds)}.",
                f"Стоимость: {shown_price}.",
            ]
            lines.append(
                "Условия: изменение вступит в силу по результату голосования."
                if free else
                "Если голосование не пройдёт, оплата не возвращается "
                "по условиям товара.")
            lines.append(self._decision_line(
                effective_quorum, quorum_source,
                (decision.eligible_voters
                 if decision is not None else None),
                poll_seconds, approval_text))
            text = "\n".join(lines)
        # The button must state the same fact as the card: a free offer starts
        # the vote (there is no "Получить бесплатно" step in a poll), a paid
        # one charges the exact shown amount.
        confirm_label = ("Начать голосование" if free
                         else f"Оплатить {int(offer.price_xtr or 0)} ★")
        edit_label = "Изменить"
        fields = [{"id": field_id, "label": label}
                  for field_id, label in EDIT_FIELDS.get(product, ())]
        duration_options = await self._duration_options(
            product=product, user_id=int(user_id), chat_id=int(chat_id),
            target=params, current=offer)
        action_options = ([{"id": cap, "label": meta.title}
                           for cap, meta in
                           moderation.MODERATION_CAPABILITIES.items()]
                          if product is ProductKey.MODERATION else [])
        document_policy_id = str(
            (policy_document or {}).get("policy_id") or "")
        # The same snapshot used for the plan/document (no second read).
        scoped_policy = policy
        rules_capability = (str(getattr(intent, "capability", "") or "")
                            if intent is not None else "personality_change")
        vote_rules = _vote_rules_material(
            scoped_policy, capability=rules_capability,
            effect_seconds=timer_effect, indefinite=indefinite)
        policy_material_id = _vote_rules_id(vote_rules)
        material = _material_payload(
            product=product, proposal_text=proposal_text, params=params,
            duration_seconds=duration_seconds, offer=offer,
            policy_id=policy_material_id, indefinite=indefinite)
        fingerprint = preview_fingerprint(
            product=product, proposal_text=proposal_text, params=params,
            duration_seconds=duration_seconds, offer=offer,
            policy_id=policy_material_id, indefinite=indefinite)
        preview = {
            "action": (moderation.action_text(intent)
                       if intent is not None else "новая личность"),
            "target": (moderation.target_label(intent)
                       if intent is not None else "этот чат"),
            "duration_seconds": duration_seconds,
            "indefinite": bool(getattr(offer, "indefinite", False)),
            "tier_id": str(getattr(getattr(offer, "tier", None),
                                   "tier_id", "") or ""),
            "price_xtr": int(offer.price_xtr or 0),
            "price_text": price_text,
            "public_price_xtr": price_display.public_price_xtr,
            "payable_price_xtr": price_value,
            "payable_text": price_display.payable_label,
            "privilege_label": price_display.privilege_label,
            "price_display_state": price_display.state,
            "free": bool(free),
            "effective_price_xtr": offer.effective_price_xtr,
            "base_price_xtr": offer.base_price_xtr,
            "free_reason": offer.free_reason,
            "authorization": sorted(
                str(getattr(item, "value", item))
                for item in (offer.authorization_options or ())),
            "restriction_state": _restriction_state(offer),
            "restriction_revision": getattr(
                offer, "restriction_revision", None),
            "conflict": _conflict_material(offer),
            # The exact hashed facts; confirm diffs this same snapshot so the
            # reason can never diverge from the fingerprint.
            "material": material,
            "owner_privilege": bool(owner_free),
            "conditions": text,
            "buttons": [
                {"id": "confirm", "label": confirm_label},
                {"id": "edit", "label": edit_label},
                {"id": "cancel", "label": "Отмена"},
            ],
            "intent": dict(intent.as_intent()) if intent is not None else {},
            "decision_mode": votes.DECISION_POLL,
            "initiator_is_owner": bool(
                decision is not None and decision.initiator_is_owner),
            "owner_user_id": (int(decision.owner_user_id)
                              if decision is not None
                              and decision.owner_user_id is not None else None),
            "approval": (dict(fixed.get("threshold") or {})
                         if policy_document is not None else {
                             "numerator": 1, "denominator": 2,
                             "comparison": "strictly_greater"}),
            "poll_seconds": int(poll_seconds),
            "policy_mode": policy_mode,
            # Only opaque hashes are public; the full fixation record
            # (profile/rationale/planner output) stays in the durable session
            # intent and the admin inspector, never in the client payload.
            "policy_id": (str(policy_document.get("policy_id") or "")
                          if policy_document is not None else ""),
            "policy_material_id": policy_material_id,
            "vote_rules": vote_rules,
            "fields": fields,
            "duration_options": duration_options,
            "action_options": action_options,
            "fingerprint": fingerprint,
        }
        if (current is not None
                and current.state in (votes.SESSION_PREVIEW,
                                      votes.SESSION_COLLECTING)):
            old_preview = dict(current.preview or {})
            if (old_preview.get("fingerprint")
                    and isinstance(old_preview.get("material"), Mapping)):
                # Remember exactly the card the user clicked before an edit,
                # so a later old callback can name what changed.
                preview["previous"] = {
                    "fingerprint": str(old_preview.get("fingerprint")),
                    "material": dict(old_preview.get("material")),
                }
        if policy_document is None or effective_quorum > 0:
            # Quorum/electorate fields are a legacy frozen-row contract; new
            # deterministic votes must not leak them into client payloads.
            preview.update({
                "participant_count": (int(decision.participant_count)
                                      if decision is not None
                                      and decision.participant_count is not None
                                      else None),
                "eligible_voters": (int(decision.eligible_voters)
                                    if decision is not None
                                    and decision.eligible_voters is not None
                                    else None),
                "configured_quorum": int(
                    fixed.get("required_quorum")
                    if policy_document is not None
                    and fixed.get("required_quorum") is not None
                    else policy.quorum),
                "quorum": int(effective_quorum),
                "quorum_source": quorum_source,
            })
        now = self._now()
        stored_intent = dict(intent.as_intent()) if intent is not None else {}
        if duration_seconds is not None:
            stored_intent["duration_seconds"] = int(duration_seconds)
        if tier_id:
            stored_intent["tier_id"] = str(tier_id)
        else:
            stored_intent.pop("tier_id", None)
        if policy_document is not None:
            stored_intent["vote_policy"] = dict(policy_document)
        stored_intent["params"] = params
        if thread_id is not None:
            stored_intent["thread_id"] = int(thread_id)
        else:
            stored_intent.pop("thread_id", None)
        if intent is not None and (intent.target_user_id is not None
                                   or intent.target_message_id is not None):
            stored_intent["addressee"] = moderation.ReplyTarget(
                user_id=intent.target_user_id,
                username=intent.target_username,
                name=moderation.sanitize_target_label(intent.target_label),
                message_id=intent.target_message_id,
            ).as_mapping()
        current = self._store.session(session_id)
        expired = await self._expired_outcome(current, session_id)
        if expired is not None:
            return expired
        if current is None:
            created = await self._store.run_async(
                "create_session", votes.CheckoutSession(
                    session_id=session_id, user_id=int(user_id),
                    chat_id=int(chat_id), product_key=product.value,
                    state=votes.SESSION_PREVIEW,
                    proposal_text=proposal_text, intent=stored_intent,
                    preview=preview, question="", order_id="",
                    expires_at=now + policy.session_ttl_seconds,
                    created_at=now, updated_at=now,
                    thread_id=(int(thread_id)
                               if thread_id is not None else None)))
            if not created:
                return self._late_state(self._store.session(session_id),
                                        session_id)
        else:
            expected = (expected_state if expected_state is not None
                        else current.state)
            expected_rev = (int(expected_revision)
                            if expected_revision is not None
                            else int(current.revision))
            updated = await self._store.run_async("update_session",
                session_id, state=votes.SESSION_PREVIEW,
                proposal_text=proposal_text, intent=stored_intent,
                missing=(), preview=preview, question="",
                expires_at=now + policy.session_ttl_seconds,
                revision=expected_rev + 1,
                thread_id=thread_id,
                expected_state=expected,
                expected_revision=expected_rev)
            if not updated:
                return self._late_state(self._store.session(session_id),
                                        session_id)
        client_preview = {
            key: value for key, value in preview.items()
            if key not in _INTERNAL_PREVIEW_KEYS}
        fresh_row = self._store.session(session_id)
        row_revision = int(getattr(fresh_row, "revision", 0) or 0)
        return IntakeOutcome(STATUS_PREVIEW, session_id=session_id,
                             text=text, preview=client_preview,
                             revision=row_revision,
                             written_revision=row_revision)

    async def refresh_preview(self, *, user_id: int, chat_id: int,
                              session_id: str) -> IntakeOutcome:
        """Recompute the shown proposal from its typed intent, without an LLM.

        Used when a live price/conflict/term change invalidated the clicked
        card: the user must see the current server offer and a fresh
        fingerprint, not the stale stored text.
        """
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is None:
            return IntakeOutcome(STATUS_NOT_OWNER, session_id=session_id,
                                 text="Оформление не найдено.")
        if session.state not in (votes.SESSION_PREVIEW,
                                 votes.SESSION_COLLECTING):
            return self._late_state(session, session_id)
        if int(session.expires_at) <= self._now():
            return IntakeOutcome(STATUS_EXPIRED, session_id=session_id,
                                 text="Предложение устарело. Опиши действие "
                                      "заново.")
        product = ProductKey(session.product_key)
        if product not in INTAKE_PRODUCTS:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Это предложение нельзя обновить.")
        stored = dict(session.intent or {})
        if product is ProductKey.PERSONALITY_VOTE:
            spec = self._catalog.get_spec(product)
            duration = stored.get("duration_seconds")
            try:
                duration = (int(duration) if duration is not None
                            else int(spec.default_duration_seconds or 86400))
            except (TypeError, ValueError):
                duration = int(spec.default_duration_seconds or 86400)
            return await self._describe_personality(
                user_id=user_id, chat_id=chat_id, session_id=session_id,
                proposal_text=session.proposal_text, product=product,
                existing=session, duration_seconds=duration,
                tier_id=str(stored.get("tier_id") or "") or None,
                expected_state=session.state,
                        expected_revision=session.revision)
        try:
            intent = moderation.validate_frozen_intent(stored)
        except moderation.IntentError as exc:
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=session.proposal_text,
                question=_REASON_TEXT.get(exc.reason_code,
                                          "Опиши действие заново."),
                missing=(exc.reason_code,), expected_state=session.state,
                        expected_revision=session.revision)
        return await self._finalize_moderation(
            session_id=session_id, user_id=user_id, chat_id=chat_id,
            product=product, proposal_text=session.proposal_text,
            intent=intent, tier_id=str(stored.get("tier_id") or "") or None,
            expected_state=session.state,
                        expected_revision=session.revision)

    async def _duration_alternative_question(
            self, *, product: ProductKey, user_id: int, chat_id: int,
            target: Mapping[str, Any], requested: int | None,
            indefinite: bool = False) -> tuple[str, list[dict], dict]:
        """Explicit nearest-term warning when no exact tier matched.

        Returns ``(question, options, wait_meta)``.  The empty question means
        the catalog has no real finite purchasable term; the caller then keeps
        the existing honest unavailable answer.  The nearest finite term is
        real (same scoped catalog/price as the buy buttons), and the wait
        metadata lets the durable draft continue with it after the editable
        window.  Paid terms still require the normal Stars confirmation; a
        timeout never silently charges.
        """
        catalog = await self._scoped_catalog(int(chat_id))
        action_key = (moderation_action_key(target)
                      if product is ProductKey.MODERATION else None)
        effective = catalog.effective(product, action_key=action_key)
        nearest = nearest_finite_tier(effective, requested)
        base, _reason = await self._offer(
            product_key=product.value, user_id=int(user_id),
            chat_id=int(chat_id), duration_seconds=None, target=target)
        options = await self._duration_options(
            product=product, user_id=int(user_id), chat_id=int(chat_id),
            target=target, current=base)
        # The option list is the same server-priced set the editable preview
        # uses; indefinite is never an automatic substitute for a finite term.
        finite_options = [item for item in options
                          if int(item.get("seconds") or 0) > 0
                          and not item.get("indefinite")]
        chosen_offer = None
        if nearest is not None:
            chosen_offer, _reason = await self._offer(
                product_key=product.value, user_id=int(user_id),
                chat_id=int(chat_id),
                duration_seconds=int(nearest.duration_seconds), target=target,
                tier_id=str(getattr(nearest, "tier_id", "") or "") or None)
        if chosen_offer is None:
            return "", [], {}
        chosen_display = offer_price_display(chosen_offer)
        price_text = chosen_display.public_label
        owner_free = _owner_free(chosen_offer)
        price_value = _offer_price_xtr(chosen_offer)
        price_known = price_value is not None
        free = bool(owner_free or (price_known and price_value <= 0))
        timeout = resolve_panel_tier_wait_seconds(int(chat_id))
        chosen_term = _human(int(nearest.duration_seconds))
        name = str(getattr(nearest, "display_name", "") or "").strip()
        if name and name.lower() != chosen_term.lower():
            term_text = f"«{name}», {chosen_term}"
        else:
            term_text = chosen_term
        if indefinite:
            head = "Бессрочного тарифа сейчас нет."
        elif requested:
            head = f"Тарифа на {_duration_label(int(requested))} нет."
        else:
            head = "Такого тарифа нет."
        shown_price = "Бесплатно" if free else price_text
        lines = [
            head,
            (f"Выбери подходящий срок. Если не выберешь за {timeout} секунд, "
             f"продолжу с ближайшим тарифом — {term_text}."),
            f"Стоимость: {shown_price}",
        ]
        if free:
            lines.append("Если не выбрать другой срок, голосование начнётся "
                         "автоматически.")
        else:
            lines.append("Оплата произойдёт только после твоего подтверждения.")
        now = int(self._now())
        raw_target_id = target.get("target_user_id") if isinstance(
            target, Mapping) else None
        try:
            target_user_id = (int(raw_target_id)
                              if raw_target_id is not None else None)
        except (TypeError, ValueError):
            target_user_id = None
        wait_meta = {
            "requested_seconds": int(requested or 0),
            "chosen_tier_id": str(
                getattr(nearest, "tier_id", "") or ""),
            "chosen_duration_seconds": int(nearest.duration_seconds),
            "deadline_epoch": now + max(1, int(timeout)),
            "resolved": "",
            "warned": False,
            "free": free,
            # The displayed material basis, used by the panel timeout to
            # prove that the terms it is about to auto-confirm are the same
            # terms the user saw.  A missing price is not 0 = free.
            # The displayed material authority/basis, used by the panel
            # timeout to prove that the terms it is about to auto-confirm are
            # the same terms the user saw.  Authorization/free_reason are
            # material: public 0 vs admin bypass changes why it is free.
            "authorization": sorted(
                str(getattr(item, "value", item))
                for item in (getattr(chosen_offer, "authorization_options", ())
                             or ())),
            "free_reason": str(
                getattr(chosen_offer, "free_reason", "") or ""),
            "owner_free": bool(owner_free),
            "price_xtr": price_value,
            "price_known": price_known,
            "capability": str(
                (target.get("capability") or target.get("action") or "")
                if isinstance(target, Mapping) else ""),
            "target_user_id": target_user_id,
        }
        return "\n".join(lines), finite_options, wait_meta

    async def _duration_options(self, *, product: ProductKey, user_id: int,
                                chat_id: int, target: Mapping[str, Any],
                                current) -> list[dict]:
        """Real catalog terms for the duration editor.

        Every option is evaluated by the same server pricing/conflict path as
        the main card; unavailable tiers are simply not offered. There is no
        invented duration and no client-supplied price.
        """
        effective = getattr(current, "effective", None)
        if effective is None:
            # No valid base offer (e.g. the default tier was disabled): the
            # live scoped catalog still determines the real applicable terms.
            from services.shop_catalog import moderation_action_key
            catalog = await self._scoped_catalog(int(chat_id))
            effective = catalog.effective(
                ProductKey(product),
                action_key=moderation_action_key(target))
        if getattr(effective, "pricing_mode", None) is PricingMode.FREE:
            # Free mode ignores the saved paid tariff grid: the user names any
            # supported term (or indefinite) in the request instead.
            return []
        tiers = tuple(getattr(effective, "tiers", ()) or ())
        options: list[dict] = []
        seen: set[tuple] = set()
        for tier in tiers:
            seconds = int(getattr(tier, "duration_seconds", 0) or 0)
            if seconds <= 0 or getattr(tier, "indefinite", False):
                continue
            if not effective.tier_supported(tier):
                continue
            tier_id = str(getattr(tier, "tier_id", "") or "")
            offer, _reason = await self._offer(
                product_key=product.value, user_id=int(user_id),
                chat_id=int(chat_id), duration_seconds=seconds, target=target,
                tier_id=(tier_id or None))
            if offer is None:
                continue
            display = offer_price_display(offer)
            key = (seconds, tier_id, display.public_label)
            if key in seen:
                continue
            seen.add(key)
            options.append({
                "seconds": int(seconds),
                "tier_id": tier_id,
                "price_text": display.public_label,
                "public_price_xtr": display.public_price_xtr,
                "effective_price_xtr": offer.effective_price_xtr,
                "base_price_xtr": offer.base_price_xtr,
                "payable_price_xtr": _offer_price_xtr(offer),
                "free": display.free_for_all,
                "effective_free": display.free_for_all,
                "privilege_label": display.privilege_label,
                "label": _human(seconds)})
        if getattr(effective, "indefinite_tier", None) is not None:
            offer, _reason = await self._offer(
                product_key=product.value, user_id=int(user_id),
                chat_id=int(chat_id), duration_seconds=None, target=target,
                indefinite=True)
            if offer is not None:
                display = offer_price_display(offer)
                options.append({
                    "seconds": 0, "indefinite": True,
                    "tier_id": str(getattr(
                        getattr(offer, "tier", None),
                        "tier_id", "") or ""),
                    "price_text": display.public_label,
                    "public_price_xtr": display.public_price_xtr,
                    "effective_price_xtr": offer.effective_price_xtr,
                    "base_price_xtr": offer.base_price_xtr,
                    "payable_price_xtr": _offer_price_xtr(offer),
                    "free": display.free_for_all,
                    "effective_free": display.free_for_all,
                    "privilege_label": display.privilege_label,
                    "label": "бессрочно"})
        if not options and current is not None:
            display = offer_price_display(current)
            tier_id = str(getattr(getattr(current, "tier", None),
                                  "tier_id", "") or "")
            common = {
                "tier_id": tier_id,
                "price_text": display.public_label,
                "public_price_xtr": display.public_price_xtr,
                "effective_price_xtr": current.effective_price_xtr,
                "base_price_xtr": current.base_price_xtr,
                "payable_price_xtr": _offer_price_xtr(current),
                "free": display.free_for_all,
                "effective_free": display.free_for_all,
                "privilege_label": display.privilege_label,
            }
            if bool(getattr(current, "indefinite", False)):
                options.append({"seconds": 0, "indefinite": True,
                                "label": "бессрочно", **common})
            else:
                seconds = int(getattr(current, "duration_seconds", 0) or 0)
                options.append({"seconds": seconds,
                                "label": _human(seconds), **common})
        return options

    @staticmethod
    def _decision_line(effective_quorum: int, quorum_source: str,
                       eligible_voters: int | None,
                       poll_seconds: int,
                       approval_text: str = "строгое большинство «За»") -> str:
        # One deterministic rule for every chat size: no quorum is displayed.
        return (f"Голосование идёт {_human(poll_seconds)}. "
                "Решение: «За» больше «Против»; при равенстве или без "
                "голосов — отклонено. Одного голоса «За» при отсутствии "
                "«Против» достаточно.")

    async def _action_options(self, *, chat_id: int,
                              product: ProductKey) -> list[dict[str, str]]:
        """Available moderation action choices from the live scoped catalog."""
        if product is not ProductKey.MODERATION:
            return []
        try:
            catalog = await self._scoped_catalog(int(chat_id))
            from services.shop_commercial_display import (
                moderation_action_views,
            )
            rows = moderation_action_views(catalog)
        except Exception:      # noqa: BLE001 — no catalog = no invented options
            logger.info("[shop-intake] action options unavailable | chat=%s",
                        chat_id, exc_info=True)
            return []
        out: list[dict[str, str]] = []
        seen: set[str] = set()
        for row in rows or ():
            if not isinstance(row, Mapping):
                continue
            cap = moderation.canonical_checkout_action(row.get("key"))
            meta = moderation.MODERATION_CAPABILITIES.get(cap)
            if (meta is None or not meta.needs_target_user or cap in seen
                    or moderation.is_reverse_capability(cap)):
                continue
            seen.add(cap)
            out.append({"id": cap,
                        "label": moderation.capability_choice_label(cap)})
        return out

    async def _term_offer_available(
            self, *, product: ProductKey, user_id: int, chat_id: int,
            session_id: str, capability: str, params: Mapping[str, Any] | None,
            target: moderation.ReplyTarget | None,
            duration_seconds: int | None,
            indefinite: bool) -> bool:
        """Whether the real catalogue can sell this exact/indefinite term."""
        provisional = dict(params or {})
        provisional["capability"] = capability
        provisional["action"] = capability
        provisional["chat_id"] = int(chat_id)
        provisional["proposal_ref"] = session_id
        if target is not None:
            if target.user_id is not None:
                provisional["target_user_id"] = int(target.user_id)
            if target.username:
                provisional["target_username"] = str(
                    target.username).lstrip("@")
            if target.name:
                provisional["target_label"] = str(target.name)
            if target.message_id is not None:
                provisional["message_id"] = int(target.message_id)
            if target.ref:
                provisional["target_ref"] = str(target.ref)
        offer, _reason = await self._offer(
            product_key=product.value, user_id=int(user_id),
            chat_id=int(chat_id),
            duration_seconds=(None if indefinite
                              else (int(duration_seconds)
                                    if duration_seconds is not None else None)),
            target=provisional, indefinite=bool(indefinite))
        return offer is not None

    @staticmethod
    def _duration_question_text(capability: str, target_label: str) -> str:
        question = _duration_question(capability)
        if target_label:
            return f"{question}\n\nКому: {target_label}."
        return question

    async def _duration_clarify_preview(
            self, *, product: ProductKey, user_id: int, chat_id: int,
            session_id: str, capability: str,
            target: moderation.ReplyTarget | None) -> dict[str, Any]:
        provisional: dict[str, Any] = {
            "capability": capability, "chat_id": int(chat_id),
            "proposal_ref": session_id,
        }
        if target is not None and target.user_id is not None:
            provisional["target_user_id"] = int(target.user_id)
        if target is not None and target.username:
            provisional["target_username"] = str(
                target.username).lstrip("@")
        try:
            options = await self._duration_options(
                product=product, user_id=int(user_id),
                chat_id=int(chat_id), target=provisional, current=None)
        except Exception:      # noqa: BLE001 — text question still valid
            logger.warning("[shop-intake] duration options failed | chat=%s",
                           chat_id, exc_info=True)
            options = []
        return {"duration_options": options} if options else {}

    async def _finish_moderation_fields(
            self, *, session_id: str, user_id: int, chat_id: int,
            product: ProductKey, proposal_text: str,
            parsed, existing, target: moderation.ReplyTarget | None,
            params: Mapping[str, Any] | None,
            expected_state: str | None, expected_revision: int | None,
            thread_id: int | None,
            capability_missing: bool = False) -> IntakeOutcome:
        """Single canonical question builder / confirmation boundary."""
        spec = self._catalog.get_spec(product)
        base_params = dict(params or {})
        who = _target_label_text(target) or "этого участника"
        target = target if (target is not None and (
            target.user_id is not None or target.message_id is not None)) else None
        capability = "" if capability_missing else \
            moderation.canonical_checkout_action(
                str(getattr(parsed, "capability", "") or ""))
        meta = moderation.MODERATION_CAPABILITIES.get(capability)
        if meta is None:
            options = await self._action_options(
                chat_id=int(chat_id), product=product)
            question = f"Что ограничить для {who}?"
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=question, missing=("capability",),
                established=target, params=base_params,
                preview=({"action_options": options} if options else None),
                expected_state=expected_state,
                expected_revision=expected_revision, thread_id=thread_id)
        parsed = replace(parsed, capability=capability)
        needs_duration = bool(meta.needs_duration)
        indefinite = bool(getattr(parsed, "indefinite", False))
        duration = conditions.int_or_none(
            getattr(parsed, "duration_seconds", None))
        if needs_duration and not indefinite and duration is None:
            question = self._duration_question_text(capability, who)
            preview = await self._duration_clarify_preview(
                product=product, user_id=int(user_id), chat_id=int(chat_id),
                session_id=session_id, capability=capability, target=target)
            return await self._clarify(
                session_id=session_id, user_id=int(user_id),
                chat_id=int(chat_id), product=product,
                proposal_text=proposal_text, question=question,
                missing=("duration",), established=target,
                params=base_params, preview=preview,
                expected_state=expected_state,
                expected_revision=expected_revision, thread_id=thread_id)
        from services import moderation_interaction as interaction
        native_limit = int(moderation.MAX_RESTRICTION_SECONDS)
        long_cap = capability in interaction.FINITE_ACTIONS
        if (needs_duration and not indefinite and duration is not None
                and long_cap and int(duration) > native_limit):
            mode = str(getattr(parsed, "long_term_mode", "") or "")
            if mode == "indefinite" and not indefinite:
                mode = ""
            existing_missing = tuple(getattr(existing, "missing", ()) or ())
            pending_mode = "long_term_mode" in existing_missing
            prior_requested = None
            if existing is not None and isinstance(
                    getattr(existing, "intent", None), Mapping):
                prior_requested = conditions.int_or_none(
                    (existing.intent or {}).get("requested_duration_seconds"))
            requested = (conditions.int_or_none(
                getattr(parsed, "requested_duration_seconds", None))
                or prior_requested or int(duration))
            if not mode:
                # A repeated render/rephrase/wait is not a conscious mode
                # choice: only an explicit exact/indefinite decision (button
                # or unambiguous semantic selection) proceeds past this gate.
                from services.shop_catalog import (
                    duration_is_representable,
                )
                max_term = (spec.max_term_seconds
                            if spec.max_term_seconds is not None
                            else spec.max_duration_seconds)
                exact_ok = bool(
                    duration_is_representable(int(duration))
                    and (max_term is None
                         or int(duration) <= int(max_term)))
                if exact_ok:
                    exact_ok = await self._term_offer_available(
                        product=product, user_id=int(user_id),
                        chat_id=int(chat_id), session_id=session_id,
                        capability=capability, params=base_params,
                        target=target, duration_seconds=int(duration),
                        indefinite=False)
                indefinite_ok = bool(meta.allows_indefinite)
                if indefinite_ok:
                    indefinite_ok = await self._term_offer_available(
                        product=product, user_id=int(user_id),
                        chat_id=int(chat_id), session_id=session_id,
                        capability=capability, params=base_params,
                        target=target, duration_seconds=None,
                        indefinite=True)
                question, options = _long_term_mode_question(
                    capability, int(duration),
                    exact_available=exact_ok,
                    indefinite_available=indefinite_ok)
                if not exact_ok and not indefinite_ok:
                    return IntakeOutcome(
                        STATUS_UNAVAILABLE, session_id=session_id,
                        text=question,
                        reason="duration_mode_unavailable")
                req_params = dict(base_params)
                req_params["requested_duration_seconds"] = int(duration)
                req_params["long_term_mode"] = ""
                return await self._clarify(
                    session_id=session_id, user_id=int(user_id),
                    chat_id=int(chat_id), product=product,
                    proposal_text=proposal_text, question=question,
                    missing=("long_term_mode",), established=target,
                    params=req_params,
                    preview={"duration_mode_options": options,
                             "requested_duration_seconds": int(duration)},
                    expected_state=expected_state,
                    expected_revision=expected_revision,
                    thread_id=thread_id)
            if mode == "indefinite":
                parsed = replace(
                    parsed, indefinite=True, duration_seconds=None,
                    long_term_mode="indefinite",
                    requested_duration_seconds=int(requested))
                base_params["indefinite"] = True
                base_params.pop("duration_seconds", None)
                base_params["long_term_mode"] = "indefinite"
                base_params["requested_duration_seconds"] = int(requested)
                indefinite = True
            elif mode == "exact":
                parsed = replace(
                    parsed, indefinite=False, duration_seconds=int(requested),
                    long_term_mode="exact",
                    requested_duration_seconds=int(requested))
                base_params["indefinite"] = False
                base_params["duration_seconds"] = int(requested)
                base_params["long_term_mode"] = "exact"
                base_params["requested_duration_seconds"] = int(requested)
        if indefinite:
            parsed = replace(parsed, duration_seconds=None)
            base_params.pop("duration_seconds", None)
            base_params["indefinite"] = True
        if getattr(parsed, "schedule", None):
            resolved_schedule = await moderation.resolve_schedule(
                int(chat_id), parsed.schedule)
            if resolved_schedule is None:
                return await self._clarify(
                    session_id=session_id, user_id=int(user_id),
                    chat_id=int(chat_id), product=product,
                    proposal_text=proposal_text,
                    question="Не удалось определить часовой пояс чата для "
                             "расписания. Укажи расписание иначе.",
                    missing=("schedule",), established=target,
                    params=base_params, expected_state=expected_state,
                    expected_revision=expected_revision, thread_id=thread_id)
            parsed = replace(parsed, schedule=resolved_schedule)
            base_params["schedule"] = dict(resolved_schedule)
        if target is not None:
            parsed = replace(
                parsed,
                target_user_id=(int(target.user_id)
                                if target.user_id is not None else None),
                target_username=str(target.username or "").lstrip("@"),
                target_mention=str(target.name or target.username or ""),
                target_resolution="resolved")
        intent, reason, missing = moderation.build_intent(
            parsed, reply=None, buyer_user_id=int(user_id),
            fallback_seconds=None,
            max_seconds=int(spec.max_term_seconds
                            or spec.max_duration_seconds or 0),
            proposal_text=proposal_text, roster=None,
            established=target, target=target,
            bot=getattr(self._service, "bot", None))
        if intent is None and reason == "target_own_bot":
            text = ("Это действие относится к самому боту: так нельзя. "
                    "Ничего не исполнено.")
            return await self._refuse_own_bot(
                session_id=session_id, user_id=int(user_id),
                chat_id=int(chat_id), product=product,
                proposal_text=proposal_text, question=text,
                params=base_params, expected_state=expected_state,
                expected_revision=expected_revision)
        if intent is None:
            missing_set = set(missing or ())
            target_reasons = {
                "target", "target_required", "target_unresolved",
                "target_unresolved_reply", "target_ambiguous",
                "target_source_unavailable", "target_unavailable",
                "target_not_member", "target_not_a_user",
                "target_identity_changed",
            }
            if "target" in missing_set or reason in target_reasons:
                base = _unresolved_target_text(
                    parsed, reason=reason, carried=base_params,
                    capability=capability, action_specific=bool(capability))
                if ("duration" in missing_set
                        or reason == "duration_required"):
                    base = f"{base} {_duration_question(capability)}"
                question = base
            elif reason in ("duration_required", "duration_too_short",
                            "duration_too_long"):
                question = (duration_bounds_text(spec, reason)
                            if reason != "duration_required"
                            else self._duration_question_text(capability, who))
            elif "schedule" in missing_set or reason == "schedule_required":
                question = "Укажи, как часто повторять действие."
            elif "effect_duration" in missing_set or reason == \
                    "effect_duration_required":
                question = ("На сколько времени ограничивать при каждом "
                            "запуске?")
            elif reason == "capability_required" or "capability" in missing_set:
                question = f"Что ограничить для {who}?"
            else:
                question = _REASON_TEXT.get(
                    reason, "Уточни действие.") if reason else "Уточни действие."
            preview = None
            if "duration" in missing_set or reason in (
                    "duration_required", "duration_too_short",
                    "duration_too_long"):
                q = await self._duration_clarify_preview(
                    product=product, user_id=int(user_id),
                    chat_id=int(chat_id), session_id=session_id,
                    capability=capability, target=target)
                preview = q or None
                if reason in ("duration_too_short", "duration_too_long"):
                    question = duration_bounds_text(spec, reason)
            return await self._clarify(
                session_id=session_id, user_id=int(user_id),
                chat_id=int(chat_id), product=product,
                proposal_text=proposal_text, question=question,
                missing=tuple(missing or (reason,)), established=target,
                params=base_params, preview=preview,
                expected_state=expected_state,
                expected_revision=expected_revision, thread_id=thread_id)
        return await self._finalize_moderation(
            session_id=session_id, user_id=int(user_id), chat_id=int(chat_id),
            product=product, proposal_text=proposal_text, intent=intent,
            expected_state=expected_state,
            expected_revision=expected_revision, thread_id=thread_id)

    def _current_step_outcome(self, session) -> IntakeOutcome:
        client_preview = {
            key: value for key, value in (session.preview or {}).items()
            if key not in _INTERNAL_PREVIEW_KEYS}
        if session.state == votes.SESSION_PREVIEW:
            return IntakeOutcome(
                STATUS_PREVIEW, session_id=session.session_id,
                text=str(session.preview.get("conditions") or ""),
                question=session.question, preview=client_preview,
                missing=tuple(session.missing or ()),
                revision=int(session.revision or 0),
                written_revision=int(session.revision or 0))
        return IntakeOutcome(
            STATUS_CLARIFICATION, session_id=session.session_id,
            text=str(session.question or ""), question=session.question,
            preview=client_preview,
            missing=tuple(session.missing or ()),
            revision=int(session.revision or 0),
            written_revision=int(session.revision or 0))

    async def select_target(self, *, user_id: int, chat_id: int,
                            session_id: str, target_user_id: int,
                            expected_revision: int | None = None,
                            thread_id: int | None = None,
                            expected_question: str = ""
                            ) -> IntakeOutcome:
        """Apply an explicit choice from the ambiguous-target buttons."""
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is None:
            return IntakeOutcome(STATUS_NOT_OWNER, session_id=session_id,
                                 text="Оформление не найдено.")
        if session.state in (votes.SESSION_PURCHASED, votes.SESSION_PURCHASING):
            return self._late_state(session, session_id)
        if session.state not in (votes.SESSION_COLLECTING,
                                 votes.SESSION_PREVIEW):
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Предложение уже нельзя изменить.")
        expired = await self._expired_outcome(session, session_id)
        if expired is not None:
            return expired
        if expected_revision is not None and int(session.revision) != int(
                expected_revision):
            return self._current_step_outcome(
                self._store.session(session_id) or session)
        if thread_id is not None and not _session_topic_matches(
                int(thread_id), session):
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text="Выбор относится к другой теме оформления.",
                reason="selection_stale")
        if expected_question and str(session.question or "").strip() != \
                str(expected_question).strip():
            return self._current_step_outcome(
                self._store.session(session_id) or session)
        target_missing = any(
            str(item) == "target" or str(item).startswith("target")
            for item in (session.missing or ()))
        shown_options = [
            str(item.get("id"))
            for item in ((session.preview or {}).get("target_options") or ())
            if isinstance(item, Mapping) and item.get("id") is not None]
        if not target_missing or (
                shown_options
                and str(int(target_user_id)) not in shown_options):
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text="Этот выбор уже неактуален. Обнови карточку.",
                reason="selection_stale")
        stored = dict(session.intent or {})
        params = dict(stored.get("params") or {})
        capability = moderation.canonical_checkout_action(
            str(stored.get("capability") or params.get("capability")
                or params.get("action") or ""))
        if capability not in moderation.MODERATION_CAPABILITIES:
            capability = ""
        reverse = bool(capability
                       and moderation.is_reverse_capability(capability))
        candidate, status = await addressees.resolve_explicit_identity(
            str(int(target_user_id)), "user_id", chat_id=int(chat_id),
            db=self._db, bot=getattr(self._service, "bot", None),
            mtproto=getattr(participant_directory.get_runtime(),
                            "mtproto", None),
            allow_banned=reverse, allow_absent=reverse)
        if candidate is None or candidate.user_id is None:
            reason = moderation.resolution_reason(status)
            question = _REASON_TEXT.get(reason,
                                        "Не удалось подтвердить участника.")
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=ProductKey(session.product_key),
                proposal_text=session.proposal_text, question=question,
                missing=(reason,), params=params,
                expected_state=session.state,
                expected_revision=session.revision,
                thread_id=session.thread_id)
        target = moderation.ReplyTarget(
            user_id=int(candidate.user_id),
            username=str(candidate.username or "").lstrip("@"),
            name=str(candidate.name or ""),
            ref=str(candidate.ref or f"u{int(candidate.user_id)}"),
            source="реестр")
        duration = conditions.int_or_none(params.get("duration_seconds"))
        parsed = moderation.ParsedIntent(
            capability=capability,
            duration_seconds=duration,
            indefinite=bool(params.get("indefinite")),
            cadence=conditions.int_or_none(params.get("cadence")),
            match_media=str(params.get("match_media") or ""),
            schedule=(dict(params["schedule"])
                      if isinstance(params.get("schedule"), Mapping)
                      else None),
            effect_duration_seconds=conditions.int_or_none(
                params.get("effect_duration_seconds")),
            target_user_id=int(candidate.user_id),
            target_username=str(candidate.username or "").lstrip("@"),
            target_mention=str(candidate.name or ""),
            target_resolution="resolved",
            needs_clarification=False,
            action_named=True if capability else None,
            long_term_mode=str(stored.get("long_term_mode")
                               or params.get("long_term_mode") or ""),
            requested_duration_seconds=conditions.int_or_none(
                stored.get("requested_duration_seconds")
                or params.get("requested_duration_seconds")))
        return await self._finish_moderation_fields(
            session_id=session_id, user_id=user_id, chat_id=chat_id,
            product=ProductKey(session.product_key),
            proposal_text=session.proposal_text, parsed=parsed,
            existing=session, target=target, params=params,
            capability_missing=not capability,
            expected_state=session.state,
            expected_revision=session.revision,
            thread_id=session.thread_id)

    async def select_term_mode(self, *, user_id: int, chat_id: int,
                               session_id: str, mode: str,
                               expected_revision: int | None = None,
                               thread_id: int | None = None,
                               expected_question: str = ""
                               ) -> IntakeOutcome:
        """Apply explicit exact/indefinite/edit choice for a >366d term."""
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is None:
            return IntakeOutcome(STATUS_NOT_OWNER, session_id=session_id,
                                 text="Оформление не найдено.")
        if session.state not in (votes.SESSION_COLLECTING,
                                 votes.SESSION_PREVIEW):
            return self._late_state(session, session_id)
        expired = await self._expired_outcome(session, session_id)
        if expired is not None:
            return expired
        mode_norm = str(mode or "").strip().lower()
        if mode_norm == "cancel":
            return await self.cancel(
                user_id=int(user_id), chat_id=int(chat_id),
                session_id=session_id)
        if mode_norm not in ("exact", "indefinite", "edit"):
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Неизвестный выбор срока.")
        if expected_revision is not None and int(session.revision) != int(
                expected_revision):
            return self._current_step_outcome(
                self._store.session(session_id) or session)
        if thread_id is not None and not _session_topic_matches(
                int(thread_id), session):
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text="Выбор относится к другой теме оформления.",
                reason="selection_stale")
        if expected_question and str(session.question or "").strip() != \
                str(expected_question).strip():
            return self._current_step_outcome(
                self._store.session(session_id) or session)
        mode_missing = "long_term_mode" in tuple(session.missing or ())
        shown_modes = [
            str(item.get("id"))
            for item in ((session.preview or {}).get(
                "duration_mode_options") or ())
            if isinstance(item, Mapping) and item.get("id") is not None]
        if not mode_missing or mode_norm not in shown_modes:
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text="Этот выбор уже неактуален. Обнови карточку.",
                reason="selection_stale")
        stored = dict(session.intent or {})
        params = dict(stored.get("params") or {})
        capability = moderation.canonical_checkout_action(
            str(stored.get("capability") or params.get("capability")
                or params.get("action") or ""))
        if capability not in moderation.MODERATION_CAPABILITIES:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Предложение повреждено. Опиши действие "
                                      "заново.")
        meta = moderation.MODERATION_CAPABILITIES[capability]
        target = self._stored_addressee(session)
        if target is None:
            target_map = stored.get("addressee")
            target = moderation.ReplyTarget.from_mapping(target_map) \
                if isinstance(target_map, Mapping) else None
        stored_duration = conditions.int_or_none(
            stored.get("duration_seconds")
            or params.get("duration_seconds"))
        requested = (conditions.int_or_none(
            stored.get("requested_duration_seconds")
            or params.get("requested_duration_seconds"))
            or stored_duration)
        product = ProductKey(session.product_key)
        spec = self._catalog.get_spec(product)
        if mode_norm == "edit":
            params_edit = dict(params)
            for key in ("duration_seconds", "indefinite", "long_term_mode",
                        "requested_duration_seconds"):
                params_edit.pop(key, None)
            parsed = moderation.ParsedIntent(
                capability=capability,
                cadence=conditions.int_or_none(params.get("cadence")),
                match_media=str(params.get("match_media") or ""),
                schedule=(dict(params["schedule"])
                          if isinstance(params.get("schedule"), Mapping)
                          else None),
                effect_duration_seconds=conditions.int_or_none(
                    params.get("effect_duration_seconds")),
                needs_clarification=False, action_named=True)
            return await self._finish_moderation_fields(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=session.proposal_text,
                parsed=parsed, existing=session, target=target,
                params=params_edit, expected_state=session.state,
                expected_revision=session.revision,
                thread_id=session.thread_id)
        if mode_norm == "indefinite":
            available_indefinite = bool(meta.allows_indefinite)
            if available_indefinite:
                available_indefinite = await self._term_offer_available(
                    product=product, user_id=int(user_id),
                    chat_id=int(chat_id), session_id=session_id,
                    capability=capability, params=params, target=target,
                    duration_seconds=None, indefinite=True)
            if not available_indefinite:
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id,
                    text="Бессрочный вариант для этого действия недоступен.",
                    reason="indefinite_not_available")
            parsed = moderation.ParsedIntent(
                capability=capability, duration_seconds=None, indefinite=True,
                cadence=conditions.int_or_none(params.get("cadence")),
                match_media=str(params.get("match_media") or ""),
                schedule=(dict(params["schedule"])
                          if isinstance(params.get("schedule"), Mapping)
                          else None),
                effect_duration_seconds=conditions.int_or_none(
                    params.get("effect_duration_seconds")),
                needs_clarification=False, action_named=True,
                long_term_mode="indefinite",
                requested_duration_seconds=requested)
            params_new = dict(params)
            params_new.pop("duration_seconds", None)
            params_new["indefinite"] = True
            params_new["long_term_mode"] = "indefinite"
            if requested:
                params_new["requested_duration_seconds"] = int(requested)
            return await self._finish_moderation_fields(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=session.proposal_text,
                parsed=parsed, existing=session, target=target,
                params=params_new, expected_state=session.state,
                expected_revision=session.revision,
                thread_id=session.thread_id)
        from services.shop_catalog import duration_is_representable
        if not requested or not duration_is_representable(int(requested)):
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text="Точный срок сейчас недоступен. Измени срок.",
                reason="duration_unavailable")
        max_term = (spec.max_term_seconds
                    if spec.max_term_seconds is not None
                    else spec.max_duration_seconds)
        if max_term is not None and int(requested) > int(max_term):
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=("Такой точный срок недоступен. Выбери допустимый срок "
                      "или бессрочный вариант."),
                reason="duration_too_long")
        if not await self._term_offer_available(
                product=product, user_id=int(user_id), chat_id=int(chat_id),
                session_id=session_id, capability=capability, params=params,
                target=target, duration_seconds=int(requested),
                indefinite=False):
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text="Точный срок сейчас недоступен. Измени срок.",
                reason="duration_unavailable")
        parsed = moderation.ParsedIntent(
            capability=capability, duration_seconds=int(requested),
            indefinite=False,
            cadence=conditions.int_or_none(params.get("cadence")),
            match_media=str(params.get("match_media") or ""),
            schedule=(dict(params["schedule"])
                      if isinstance(params.get("schedule"), Mapping)
                      else None),
            effect_duration_seconds=conditions.int_or_none(
                params.get("effect_duration_seconds")),
            needs_clarification=False, action_named=True,
            long_term_mode="exact",
            requested_duration_seconds=int(requested))
        params_new = dict(params)
        params_new["duration_seconds"] = int(requested)
        params_new["indefinite"] = False
        params_new["long_term_mode"] = "exact"
        params_new["requested_duration_seconds"] = int(requested)
        return await self._finish_moderation_fields(
            session_id=session_id, user_id=user_id, chat_id=chat_id,
            product=product, proposal_text=session.proposal_text,
            parsed=parsed, existing=session, target=target,
            params=params_new, expected_state=session.state,
            expected_revision=session.revision,
            thread_id=session.thread_id)

    # ── per-field edit (editable pre-confirmation) ─────────────────────
    @staticmethod
    def _int_or_none(value: Any) -> int | None:
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def _reply_from_intent(self, stored: Mapping[str, Any]
                           ) -> moderation.ReplyTarget | None:
        params = dict(stored.get("params") or {})
        user_id = self._int_or_none(
            params.get("target_user_id") or stored.get("target_user_id"))
        message_id = self._int_or_none(
            params.get("message_id") or stored.get("target_message_id"))
        if user_id is None and message_id is None:
            return None
        return moderation.ReplyTarget(
            user_id=user_id,
            username=str(stored.get("target_username") or ""),
            name=moderation.sanitize_target_label(
                stored.get("target_label")),
            message_id=message_id)

    @staticmethod
    def _reply_satisfies(meta: moderation.ModerationCapability,
                         reply: moderation.ReplyTarget | None) -> bool:
        if reply is None or reply.is_bot:
            return False
        if meta.needs_target_user and reply.user_id is None:
            return False
        if meta.needs_reply_message and reply.message_id is None:
            return False
        return True

    async def edit_field(self, *, user_id: int, chat_id: int,
                         session_id: str, field: str, text: str = "",
                         reply: moderation.ReplyTarget | None = None,
                         reply_is_current_card: bool = False,
                         duration_seconds: int | None = None,
                         tier_id: str | None = None,
                         capability: str | None = None,
                         indefinite: bool = False,
                         expected_fingerprint: str = "",
                         expected_revision: int | None = None,
                         thread_id: int | None = None,
                         expected_question: str = "",
                         entities=None) -> IntakeOutcome:
        """Edit one field of the shown preview, keeping valid parameters.

        Meaning of a natural-language correction is produced by the same
        semantic planner (``parse_edit_intent``); identity comes from the
        explicitly named participant resolved through the canonical directory
        or, as an alternative, from the replied Telegram message, and is
        re-verified through ``verify_target``. A reply is therefore optional
        for capabilities that act on a participant; it remains required when
        the action needs one concrete message. A published proposal is
        immutable: corrections after confirmation require a new purchase/vote,
        never a silent change.

        ``reply_is_current_card`` is the caller's real transport provenance:
        true only when ``reply`` is the exact live interactive card that asked
        the edit question.  Every genuine Telegram reply carries a message id,
        so message-id presence cannot distinguish "the question being
        answered" from "an ordinary bot message selected as the target".
        """
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is None:
            return IntakeOutcome(STATUS_NOT_OWNER, session_id=session_id,
                                 text="Оформление не найдено.")
        if session.state == votes.SESSION_PURCHASED:
            return IntakeOutcome(
                STATUS_PURCHASED, session_id=session_id,
                order_id=session.order_id,
                text="Предложение уже опубликовано. Чтобы его изменить, "
                     "отмените его и создайте новое.")
        if session.state not in (votes.SESSION_PREVIEW,
                                 votes.SESSION_COLLECTING):
            # COLLECTING is allowed here only because a field editor already
            # asked the user for the missing value; confirm still refuses any
            # state other than PREVIEW, so nothing can be charged meanwhile.
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Предложение уже нельзя изменить.")
        expired = await self._expired_outcome(session, session_id)
        if expired is not None:
            return expired
        if expected_revision is not None and int(session.revision) != int(
                expected_revision):
            return self._late_state(
                self._store.session(session_id) or session, session_id)
        if thread_id is not None and not _session_topic_matches(
                int(thread_id), session):
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text="Выбор относится к другой теме оформления.",
                reason="selection_stale")
        if expected_question and str(session.question or "").strip() != \
                str(expected_question).strip():
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text="Карточка уже изменилась. Обнови её.",
                reason="selection_stale")
        if (expected_revision is not None and field == "action"
                and capability is not None):
            shown_actions = [
                str(item.get("id"))
                for item in ((session.preview or {}).get(
                    "action_options") or ())
                if isinstance(item, Mapping) and item.get("id") is not None]
            if shown_actions and str(capability) not in shown_actions:
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id,
                    text="Этот выбор уже неактуален. Обнови карточку.",
                    reason="selection_stale")
        if (expected_revision is not None and field == "duration" and (
                duration_seconds is not None or indefinite or tier_id)):
            shown_durations = (session.preview or {}).get(
                "duration_options") or ()
            if shown_durations:
                offered = False
                for item in shown_durations:
                    if not isinstance(item, Mapping):
                        continue
                    if tier_id and str(item.get("tier_id") or "") == str(tier_id):
                        offered = True
                        break
                    try:
                        sec = int(item.get("seconds") or 0)
                    except (TypeError, ValueError):
                        sec = 0
                    if indefinite and bool(item.get("indefinite")):
                        offered = True
                        break
                    if (not indefinite and duration_seconds is not None
                            and sec == int(duration_seconds)
                            and not bool(item.get("indefinite"))):
                        offered = True
                        break
                if not offered:
                    return IntakeOutcome(
                        STATUS_UNAVAILABLE, session_id=session_id,
                        text="Срок уже неактуален. Обнови карточку.",
                        reason="selection_stale")
        if expected_fingerprint:
            # The web duration button is bound to the exact opaque card the
            # user saw.  Compare it on the SAME session row this edit will use,
            # before any async planner/roster/offer work.  The final
            # ``expected_revision`` CAS in ``_preview`` then guards a writer
            # that wins between this check and the write (TOCTOU).
            shown = dict(getattr(session, "preview", None) or {})
            shown_fp = str(shown.get("fingerprint") or "")
            if not shown_fp or shown_fp != str(expected_fingerprint):
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id,
                    text=("Условия изменились. Проверь карточку и подтверди ещё раз."),
                    reason="preview_changed")
            if field == EDIT_FIELD_DURATION:
                chosen = _canonical_duration_selection(
                    shown, tier_id=tier_id,
                    duration_seconds=duration_seconds,
                    indefinite=indefinite)
                if chosen is None:
                    return IntakeOutcome(
                        STATUS_UNAVAILABLE, session_id=session_id,
                        text=("Этот тариф больше недоступен. Открой карточку заново."),
                        reason="offer_changed")
                tier_id, duration_seconds, indefinite = chosen
        product = ProductKey(session.product_key)
        if product not in INTAKE_PRODUCTS:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Это поле нельзя изменить.")
        # The durable checkout has no established participant after a target
        # rejection or typed target clarification.  Changing the term/action
        # (or the proposal) must ask for the participant first; it must never
        # rebuild a preview from the old identity kept only for the target
        # editor's retry.  A typed source-unavailable pending answer stays.
        session_target_absent = (
            is_target_scoped_missing(getattr(session, "missing", ()) or ())
            and not has_source_unavailable_target(session))
        target_absent = (session_target_absent
                         and field != EDIT_FIELD_TARGET)
        if target_absent:
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=session.proposal_text,
                question=_REASON_TEXT["target_required"],
                missing=("target",),
                expected_state=session.state,
                expected_revision=session.revision)
        if product is ProductKey.PERSONALITY_VOTE:
            stored_vote = dict(session.intent or {})
            current_vote_duration = stored_vote.get("duration_seconds")
            if field == EDIT_FIELD_PROPOSAL:
                proposal = " ".join(str(text or "").split())
                if len(proposal) < 3:
                    return await self._clarify(
                        session_id=session_id, user_id=user_id,
                        chat_id=chat_id, product=product,
                        proposal_text=session.proposal_text,
                        question=_REASON_TEXT["proposal_missing"],
                        missing=("proposal",),
                        expected_state=session.state,
                        expected_revision=session.revision)
                return await self._describe_personality(
                    user_id=user_id, chat_id=chat_id, session_id=session_id,
                    proposal_text=proposal, product=product, existing=session,
                    duration_seconds=current_vote_duration,
                    tier_id=str(stored_vote.get("tier_id") or "") or None,
                    expected_state=session.state,
                        expected_revision=session.revision)
            if field != EDIT_FIELD_DURATION:
                return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                     text="Это поле нельзя изменить.")
            if duration_seconds is not None:
                new_vote_duration = int(duration_seconds)
            else:
                try:
                    parsed_duration = await moderation.parse_edit_intent(
                        self._llm, text, field=field,
                        current={"duration_seconds": current_vote_duration,
                                 "product": product.value},
                        bot=getattr(self._service, "bot", None))
                except moderation.IntentError as exc:
                    return await self._clarify(
                        session_id=session_id, user_id=user_id,
                        chat_id=chat_id, product=product,
                        proposal_text=session.proposal_text,
                        question=_REASON_TEXT.get(exc.reason_code,
                                                  "Уточни срок."),
                        missing=(exc.reason_code,),
                        expected_state=session.state,
                        expected_revision=session.revision)
                if not parsed_duration.duration_seconds:
                    return await self._clarify(
                        session_id=session_id, user_id=user_id,
                        chat_id=chat_id, product=product,
                        proposal_text=session.proposal_text,
                        question=_REASON_TEXT["duration_required"],
                        missing=("duration",),
                        expected_state=session.state,
                        expected_revision=session.revision)
                new_vote_duration = int(parsed_duration.duration_seconds)
            return await self._describe_personality(
                user_id=user_id, chat_id=chat_id, session_id=session_id,
                proposal_text=session.proposal_text, product=product,
                existing=session, duration_seconds=new_vote_duration,
                tier_id=tier_id,
                expected_state=session.state,
                        expected_revision=session.revision)

        stored = dict(session.intent or {})
        params = dict(stored.get("params") or {})
        current_cap = str(stored.get("capability")
                          or params.get("capability") or "")
        meta = moderation.MODERATION_CAPABILITIES.get(current_cap)
        if meta is None and current_cap:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Предложение повреждено. Опиши действие заново.")
        current_duration = stored.get("duration_seconds")
        if current_duration is None:
            current_duration = params.get("duration_seconds")
        try:
            current_duration = (int(current_duration)
                                if current_duration is not None else None)
        except (TypeError, ValueError):
            current_duration = None
        cadence = int(params.get("cadence") or 1)
        match_media = str(params.get("match_media")
                          or stored.get("match_media") or "")
        current_indefinite = bool(stored.get("indefinite")
                                  or params.get("indefinite"))
        current_reply = (
            None if session_target_absent
            else self._reply_from_intent(stored))
        spec = self._catalog.get_spec(product)
        new_cap = current_cap
        new_duration = current_duration
        new_tier_id = (tier_id if tier_id is not None
                       else str(stored.get("tier_id") or "") or None)
        new_indefinite = current_indefinite
        target_mention = ""
        target_username = ""
        current_state = {
            "capability": current_cap,
            "duration_seconds": current_duration,
            "cadence": cadence,
            "target": moderation.sanitize_target_label(
                stored.get("target_label")),
            "action": (moderation.capability_action_text(current_cap)
                       if current_cap else ""),
        }

        if field == EDIT_FIELD_TARGET:
            bot = getattr(self._service, "bot", None)
            reply_is_bot = bool(
                reply is not None
                and moderation.is_bot_target(
                    bot=bot, username=reply.username,
                    user_id=reply.user_id, name=reply.name))
            # Read the correction text before judging the reply.  A named
            # participant is a complete identity on its own, and a reply to
            # the bot's own question card is only the message being answered,
            # not the addressee.  Checking the reply first used to cancel a
            # valid name-based correction of a checkout started without a
            # reply target; the text must win here.
            if str(text or "").strip():
                try:
                    parsed_edit = await moderation.parse_edit_intent(
                        self._llm, text, field=field, current=current_state,
                        reply_author=({"name": reply.name,
                                       "username": reply.username}
                                      if reply is not None
                                      and not reply_is_bot else None),
                        buyer_is_reply_author=bool(
                            reply is not None and not reply_is_bot
                            and reply.user_id == int(user_id)),
                        bot=bot)
                except moderation.IntentError as exc:
                    return await self._clarify(
                        session_id=session_id, user_id=user_id,
                        chat_id=chat_id, product=product,
                        proposal_text=session.proposal_text,
                        question=_REASON_TEXT.get(exc.reason_code,
                                                  "Уточни участника."),
                        missing=(exc.reason_code,),
                        expected_state=session.state,
                        expected_revision=session.revision)
                target_mention = parsed_edit.target_mention
                target_username = str(
                    parsed_edit.target_username or "").lstrip("@")
                if moderation.is_bot_target(
                        bot=getattr(self._service, "bot", None),
                        name=target_mention):
                    # A self/bot mention is the addressee, not the target of a
                    # correction; keep the established or clarified addressee.
                    target_mention = ""
                    target_username = ""
            if (reply_is_bot and reply is not None
                    and not reply_is_current_card
                    and not target_mention and not target_username):
                # A reply carrying the bot's own identity to any message other
                # than the live question card is an explicit target choice.
                # Refuse through the same canonical own-bot boundary and
                # cancel the draft; a human named by the edit text still wins,
                # and a reply to the current card stays the question card
                # ("ask, don't cancel").  Provenance is the actual card
                # identity supplied by the handler, never message-id presence.
                return await self._refuse_own_bot(
                    session_id=session_id, user_id=user_id, chat_id=chat_id,
                    product=product, proposal_text=session.proposal_text,
                    question=_REASON_TEXT["target_own_bot"],
                    expected_state=session.state,
                    expected_revision=session.revision)
            # The bot's own message (the live card, or a non-card reply that
            # an explicit named human overrode) is never an identity source.
            # A card reply with no named participant means "ask, don't
            # cancel"; a non-card bare own-bot reply was refused above.  An
            # explicit own identity (username/name/id) is still refused by the
            # canonical resolution below, and a resolved participant wins over
            # the replied message.
            current_reply = None if reply_is_bot else reply
        elif field == EDIT_FIELD_DURATION:
            if indefinite:
                # The existing indefinite selection route: an explicit
                # permanent term is a duration-less offer, never zero/max.
                new_indefinite = True
                new_duration = None
                new_tier_id = tier_id
            elif duration_seconds is not None:
                new_duration = int(duration_seconds)
                new_indefinite = False
                new_tier_id = tier_id
            else:
                new_tier_id = None
                try:
                    parsed_edit = await moderation.parse_edit_intent(
                        self._llm, text, field=field, current=current_state,
                        bot=getattr(self._service, "bot", None))
                except moderation.IntentError as exc:
                    return await self._clarify(
                        session_id=session_id, user_id=user_id,
                        chat_id=chat_id, product=product,
                        proposal_text=session.proposal_text,
                        question=_REASON_TEXT.get(exc.reason_code,
                                                  "Уточни срок."),
                        missing=(exc.reason_code,),
                        expected_state=session.state,
                        expected_revision=session.revision)
                if parsed_edit.indefinite:
                    if not bool(getattr(meta, "allows_indefinite", False)):
                        return await self._clarify(
                            session_id=session_id, user_id=user_id,
                            chat_id=chat_id, product=product,
                            proposal_text=session.proposal_text,
                            question=_REASON_TEXT[
                                "indefinite_not_available"],
                            missing=("indefinite",),
                            expected_state=session.state,
                            expected_revision=session.revision)
                    new_indefinite = True
                    new_duration = None
                elif not parsed_edit.duration_seconds:
                    return await self._clarify(
                        session_id=session_id, user_id=user_id,
                        chat_id=chat_id, product=product,
                        proposal_text=session.proposal_text,
                        question=_REASON_TEXT["duration_required"],
                        missing=("duration",),
                        expected_state=session.state,
                        expected_revision=session.revision)
                else:
                    new_duration = int(parsed_edit.duration_seconds)
                    new_indefinite = False
        elif field == EDIT_FIELD_ACTION:
            parsed_media = ""
            if capability is not None:
                if capability not in moderation.MODERATION_CAPABILITIES:
                    return IntakeOutcome(
                        STATUS_ERROR, session_id=session_id,
                        text="Такое действие сейчас не продаётся.")
                new_cap = capability
            else:
                try:
                    parsed_edit = await moderation.parse_edit_intent(
                        self._llm, text, field=field, current=current_state,
                        bot=getattr(self._service, "bot", None))
                except moderation.IntentError as exc:
                    return await self._clarify(
                        session_id=session_id, user_id=user_id,
                        chat_id=chat_id, product=product,
                        proposal_text=session.proposal_text,
                        question=_REASON_TEXT.get(exc.reason_code,
                                                  "Уточни действие."),
                        missing=(exc.reason_code,),
                        expected_state=session.state,
                        expected_revision=session.revision)
                if not parsed_edit.capability:
                    return await self._clarify(
                        session_id=session_id, user_id=user_id,
                        chat_id=chat_id, product=product,
                        proposal_text=session.proposal_text,
                        question=_REASON_TEXT["capability_required"],
                        missing=("capability",),
                        expected_state=session.state,
                        expected_revision=session.revision)
                new_cap = parsed_edit.capability
                parsed_media = str(parsed_edit.match_media or "")
                if parsed_edit.indefinite:
                    new_indefinite = True
                    new_duration = None
                if (new_duration is None and not new_indefinite
                        and moderation.MODERATION_CAPABILITIES[
                            new_cap].needs_duration
                        and parsed_edit.duration_seconds):
                    # The new action needs a term and the user supplied one in
                    # the same correction; this fills a genuinely missing
                    # parameter rather than overriding an existing one.
                    new_duration = int(parsed_edit.duration_seconds)
            new_meta = moderation.MODERATION_CAPABILITIES.get(new_cap)
            if new_indefinite and (new_meta is None
                                   or not new_meta.allows_indefinite):
                new_indefinite = False
            if new_cap != current_cap:
                # A different capability does not inherit an unrelated media
                # condition from the old action (for example a delete-photo
                # filter must not become a photo-only media restriction).
                match_media = parsed_media
            elif parsed_media:
                match_media = parsed_media
            if not moderation.capability_supports_media_scope(new_cap):
                match_media = ""
        else:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Это поле нельзя изменить.")
        if moderation.is_reverse_action(current_cap, new_cap):
            # The opposite direction is a separate purchasable order with its
            # own price, vote and card; it is never a value of the open order's
            # action field.  The durable intake is the authoritative boundary:
            # the pre-L1 reply-to-card path reaches this editor without passing
            # the handler's L1 reverse guard, so the refusal must happen here.
            # Nothing is written: the row, fingerprint, revision and card stay
            # exactly as they were, and the next plain message is a new turn.
            return IntakeOutcome(
                STATUS_CLARIFICATION, session_id=session_id,
                text=moderation.REVERSE_ACTION_TEXT,
                reason=moderation.REVERSE_ACTION_REASON,
                missing=(moderation.REVERSE_ACTION_REASON,))
        if new_cap != current_cap or new_indefinite:
            # A different action/tariff grid must not inherit an unrelated
            # stable tier id from the previous preview.
            new_tier_id = None
        if new_cap != current_cap:
            pending_mode = ""
            pending_requested = None
        else:
            pending_mode = str(stored.get("long_term_mode")
                               or params.get("long_term_mode") or "")
            pending_requested = conditions.int_or_none(
                stored.get("requested_duration_seconds")
                or params.get("requested_duration_seconds"))
        if (field == EDIT_FIELD_DURATION and (
                duration_seconds is not None or indefinite or text)) or \
                field == EDIT_FIELD_TARGET:
            # explicit new term/target resets any prior mode decision
            pending_mode = ""
            pending_requested = None

        # Keep the field the user just changed, whether the next step is a
        # preview or another clarification.  This pending durable shape is the
        # single source for every "ask again" branch below, so a changed
        # action/term is not silently restored from the old card.
        new_meta = moderation.MODERATION_CAPABILITIES.get(new_cap)
        pending = dict(stored)
        pending["capability"] = new_cap
        pending["duration_seconds"] = new_duration
        pending["indefinite"] = bool(new_indefinite)
        pending["cadence"] = (cadence if new_meta is not None
                              and new_meta.allows_cadence else 1)
        pending["match_media"] = (match_media if new_meta is not None
                                  and new_meta.allows_media_filter else "")
        pending_params = dict(params)
        pending_params["capability"] = new_cap
        pending_params["action"] = new_cap
        if new_meta is not None and new_meta.allows_cadence:
            pending_params["cadence"] = pending["cadence"]
        else:
            pending_params.pop("cadence", None)
        if pending["match_media"]:
            pending_params["match_media"] = pending["match_media"]
        else:
            pending_params.pop("match_media", None)
        if new_indefinite or new_duration is None:
            pending_params.pop("duration_seconds", None)
        else:
            pending_params["duration_seconds"] = int(new_duration)
        if new_indefinite:
            pending_params["indefinite"] = True
        else:
            pending_params.pop("indefinite", None)
        if pending_mode and new_meta is not None and new_meta.needs_duration:
            pending["long_term_mode"] = pending_mode
            pending_params["long_term_mode"] = pending_mode
            if pending_requested:
                pending["requested_duration_seconds"] = int(pending_requested)
                pending_params["requested_duration_seconds"] = int(
                    pending_requested)
        else:
            pending.pop("long_term_mode", None)
            pending_params.pop("long_term_mode", None)
            if field == EDIT_FIELD_DURATION:
                pending.pop("requested_duration_seconds", None)
                pending_params.pop("requested_duration_seconds", None)
        if current_reply is not None and new_meta is not None:
            if (new_meta.needs_target_user
                    and current_reply.user_id is not None):
                pending_params["target_user_id"] = int(current_reply.user_id)
                pending["target_label"] = (current_reply.name
                                           or current_reply.username
                                           or pending.get("target_label", ""))
                pending["target_username"] = current_reply.username
            if (new_meta.needs_reply_message
                    and current_reply.message_id is not None):
                pending_params["message_id"] = int(current_reply.message_id)
        pending["params"] = pending_params

        # The edit prompt reports the user's own wording as ``target_mention``;
        # it is a cross-check, not an identity key (an inflected name is not an
        # exact Telegram identity). Identity comes from the real sources: the
        # explicit name resolved through the full canonical directory, the
        # replied message, or the addressee stored on the card.  An explicitly
        # named participant always wins; a name that cannot be resolved is
        # asked about and is NEVER silently replaced by the reply/established
        # participant (that would moderate the wrong person).  ``build_intent``
        # then re-verifies the chosen target.
        roster = await self._roster(
            chat_id=chat_id, reply=current_reply,
            text=str(text or session.proposal_text))
        explicit_target: moderation.ReplyTarget | None = None
        if (new_meta is not None and new_meta.needs_target_user
                and (target_mention or target_username)):
            probed = await moderation.resolve_explicit_target(
                moderation.ParsedIntent(
                    capability=new_cap, target_username=target_username,
                    target_mention=target_mention),
                roster=roster,
                lookup_member=lambda uid: self._lookup_member(chat_id, uid),
                chat_id=int(chat_id), db=self._db,
                bot=getattr(self._service, "bot", None),
                mtproto=getattr(participant_directory.get_runtime(),
                                "mtproto", None),
                text=str(text or ""),
                allow_banned=moderation.is_reverse_capability(new_cap),
                allow_absent=moderation.is_reverse_capability(new_cap),
                entities=entities)
            status = str(probed.target_resolution or "")
            if status == "own_bot":
                return await self._refuse_own_bot(
                    session_id=session_id, user_id=user_id, chat_id=chat_id,
                    product=product, proposal_text=session.proposal_text,
                    question=_REASON_TEXT["target_own_bot"],
                    expected_state=session.state,
                    expected_revision=session.revision)
            if probed.target_user_id is not None:
                explicit_target = moderation.ReplyTarget(
                    user_id=int(probed.target_user_id),
                    username=str(probed.target_username or "").lstrip("@"),
                    name=str(probed.target_mention or ""),
                    ref=f"u{int(probed.target_user_id)}", source="реестр")
            elif status:
                reason_code = moderation.resolution_reason(status)
                preview_payload = None
                if status == "ambiguous":
                    question = _REASON_TEXT["target_ambiguous"]
                    raw_candidates = tuple(
                        getattr(probed, "target_candidates", ()) or ())
                    options = _target_options_payload(raw_candidates)
                    if len(options) >= 2:
                        question = (
                            "Под это имя подходят несколько участников. Кого "
                            "именно ты имеешь в виду? Выбери из списка или "
                            "напиши @username.")
                        preview_payload = {"target_options": options}
                    elif len(raw_candidates) <= 1 and options:
                        question = (
                            "Не удалось подтвердить, что в чате только "
                            "один такой участник. Выбери найденного или "
                            "напиши @username.")
                        preview_payload = {"target_options": options}
                    else:
                        question = (
                            "Под это имя подходят несколько участников. Кого "
                            "именно ты имеешь в виду? Напиши @username или "
                            "Telegram ID либо ответь на сообщение участника.")
                elif status in ("source_unavailable", "no_rights"):
                    reason_code = ("target_source_unavailable"
                                   if status == "source_unavailable"
                                   else "target_unavailable")
                    question = _REASON_TEXT[reason_code]
                else:
                    # A named target that is absent, unknown, a bot/channel or
                    # renamed is a concrete state: report it and ask, never
                    # fall back to another person.
                    question = _unresolved_target_text(
                        probed, reason=reason_code, carried=stored,
                        capability=new_cap)
                return await self._clarify(
                    session_id=session_id, user_id=user_id, chat_id=chat_id,
                    product=product, proposal_text=session.proposal_text,
                    question=question, missing=(reason_code,),
                    intent=pending, preview=preview_payload,
                    expected_state=session.state,
                    expected_revision=session.revision)
            # No typed canonical status (no directory evidence to compare
            # against): the real replied message stays the server-verified
            # identity, and the model's wording is a semantic cross-check.
        if explicit_target is not None and new_meta is not None:
            # The explicitly named participant is the new addressee.  Keep it
            # in the same pending shape as a reply-based correction so a later
            # clarification keeps this identity instead of restoring the old
            # card target.
            if new_meta.needs_target_user:
                pending_params["target_user_id"] = int(explicit_target.user_id)
                pending["target_label"] = (
                    explicit_target.name or explicit_target.username
                    or pending.get("target_label", ""))
                pending["target_username"] = explicit_target.username
            pending["params"] = pending_params
        if field == EDIT_FIELD_TARGET:
            # A reply is an alternative source of the addressee, not a
            # precondition.  An explicit @username/name/ID resolved through
            # the canonical directory already satisfies the target contract;
            # a concrete replied message is still mandatory for capabilities
            # that operate on one message (the message is not inferable from
            # a name).  A target edit never changes the capability, so the
            # current capability is the effective one here.
            if meta.needs_reply_message:
                target_ok = self._reply_satisfies(meta, reply)
            else:
                target_ok = (explicit_target is not None
                             or self._reply_satisfies(meta, reply))
            if not target_ok:
                return await self._clarify(
                    session_id=session_id, user_id=user_id, chat_id=chat_id,
                    product=product, proposal_text=session.proposal_text,
                    question=("Напиши, к кому теперь относится действие: "
                              "@username, имя или ID участника — или ответь "
                              "на его сообщение."),
                    missing=("target",), expected_state=session.state,
                    expected_revision=session.revision)
        # Long logical terms (> one native Telegram window) require an
        # explicit exact-vs-indefinite choice before any calculation/vote.
        from services import moderation_interaction as interaction
        native_limit = int(moderation.MAX_RESTRICTION_SECONDS)
        mode_pending = "long_term_mode" in tuple(
            getattr(session, "missing", ()) or ())
        if (new_cap in interaction.FINITE_ACTIONS
                and not new_indefinite and new_duration is not None
                and int(new_duration) > native_limit):
            if not pending_mode:
                from services.shop_catalog import duration_is_representable
                max_term = (spec.max_term_seconds
                            if spec.max_term_seconds is not None
                            else spec.max_duration_seconds)
                exact_ok = bool(
                    duration_is_representable(int(new_duration))
                    and (max_term is None
                         or int(new_duration) <= int(max_term)))
                new_meta_now = moderation.MODERATION_CAPABILITIES.get(new_cap)
                indefinite_ok = bool(
                    new_meta_now is not None
                    and new_meta_now.allows_indefinite)
                target_for_check = (
                    explicit_target if field == EDIT_FIELD_TARGET
                    else (explicit_target or self._stored_addressee(session)
                          or current_reply))
                if exact_ok:
                    exact_ok = await self._term_offer_available(
                        product=product, user_id=int(user_id),
                        chat_id=int(chat_id), session_id=session_id,
                        capability=new_cap, params=pending_params,
                        target=target_for_check,
                        duration_seconds=int(new_duration), indefinite=False)
                if indefinite_ok:
                    indefinite_ok = await self._term_offer_available(
                        product=product, user_id=int(user_id),
                        chat_id=int(chat_id), session_id=session_id,
                        capability=new_cap, params=pending_params,
                        target=target_for_check, duration_seconds=None,
                        indefinite=True)
                question, options = _long_term_mode_question(
                    new_cap, int(new_duration),
                    exact_available=exact_ok,
                    indefinite_available=indefinite_ok)
                if not exact_ok and not indefinite_ok:
                    return IntakeOutcome(
                        STATUS_UNAVAILABLE, session_id=session_id,
                        text=question, reason="duration_mode_unavailable")
                pending["requested_duration_seconds"] = int(new_duration)
                pending["long_term_mode"] = ""
                pending_params["requested_duration_seconds"] = int(
                    new_duration)
                pending_params["long_term_mode"] = ""
                pending_params["duration_seconds"] = int(new_duration)
                pending["params"] = pending_params
                target_for_opts = (explicit_target
                                   or self._stored_addressee(session)
                                   or current_reply)
                return await self._clarify(
                    session_id=session_id, user_id=user_id, chat_id=chat_id,
                    product=product, proposal_text=session.proposal_text,
                    question=question, missing=("long_term_mode",),
                    intent=pending, preview={
                        "duration_mode_options": options,
                        "requested_duration_seconds": int(new_duration)},
                    established=(target_for_opts
                                 if field != EDIT_FIELD_TARGET else None),
                    params=pending_params, expected_state=session.state,
                    expected_revision=session.revision)
            if pending_mode == "indefinite":
                new_indefinite = True
                new_duration = None
                pending["indefinite"] = True
                pending["duration_seconds"] = None
                pending["long_term_mode"] = "indefinite"
                pending_params["indefinite"] = True
                pending_params.pop("duration_seconds", None)
                pending_params["long_term_mode"] = "indefinite"
            elif pending_mode == "exact":
                new_indefinite = False
                new_duration = int(pending_requested or new_duration)
                pending["indefinite"] = False
                pending["duration_seconds"] = int(new_duration)
                pending["long_term_mode"] = "exact"
                pending["requested_duration_seconds"] = int(new_duration)
                pending_params["indefinite"] = False
                pending_params["duration_seconds"] = int(new_duration)
                pending_params["long_term_mode"] = "exact"
                pending_params["requested_duration_seconds"] = int(
                    new_duration)
            pending["params"] = pending_params
        parsed_intent = moderation.ParsedIntent(
            capability=new_cap,
            duration_seconds=(int(new_duration)
                              if new_duration is not None else None),
            indefinite=bool(new_indefinite),
            cadence=cadence,
            match_media=match_media,
            target_ref=(explicit_target.ref if explicit_target is not None
                        else ""),
            target_user_id=(explicit_target.user_id
                            if explicit_target is not None else None),
            target_username=(explicit_target.username
                             if explicit_target is not None else ""),
            needs_clarification=False,
            long_term_mode=str(pending.get("long_term_mode") or ""),
            requested_duration_seconds=conditions.int_or_none(
                pending.get("requested_duration_seconds")))
        # A target edit asks for a new addressee; the previously stored person
        # is not a confirmation of it.  Other field edits legitimately retain
        # the established human.
        established_target = (
            None if field == EDIT_FIELD_TARGET
            else self._stored_addressee(session))
        # When current preview had no action (ambiguous action flow), pass
        # capability explicitly through parsed_intent; build_intent returns
        # a canonical duration question below.
        intent, reason, missing = moderation.build_intent(
            parsed_intent, reply=current_reply, buyer_user_id=int(user_id),
            fallback_seconds=None,
            max_seconds=int(spec.max_term_seconds
                            or spec.max_duration_seconds or 0),
            proposal_text=session.proposal_text, roster=roster,
            established=established_target)
        if intent is not None and intent.schedule:
            resolved_schedule = await moderation.resolve_schedule(
                int(chat_id), intent.schedule)
            if resolved_schedule is None:
                return await self._clarify(
                    session_id=session_id, user_id=user_id, chat_id=chat_id,
                    product=product, proposal_text=session.proposal_text,
                    question="Не удалось определить часовой пояс чата для "
                             "расписания. Укажи расписание иначе.",
                    missing=("schedule",), intent=pending,
                    expected_state=session.state,
                    expected_revision=session.revision)
            intent = replace(intent, schedule=resolved_schedule)
        if intent is None:
            missing_set = set(missing or ())
            target_reasons = {
                "target", "target_required", "target_unresolved",
                "target_unresolved_reply", "target_ambiguous",
                "target_source_unavailable", "target_unavailable",
                "target_not_member", "target_not_a_user",
                "target_identity_changed",
            }
            preview = None
            if reason in target_reasons or "target" in missing_set:
                question = _unresolved_target_text(
                    parsed_intent, reason=reason, carried=pending_params,
                    capability=new_cap if new_meta else "",
                    action_specific=bool(new_meta))
                if "duration" in missing_set:
                    question = f"{question} {_duration_question(new_cap)}"
            elif ("duration" in missing_set
                  or reason in ("duration_required", "duration_too_short",
                                "duration_too_long")):
                target_for_opts = (explicit_target or established_target
                                   or current_reply)
                who = _target_label_text(target_for_opts)
                if reason in ("duration_too_short", "duration_too_long"):
                    question = duration_bounds_text(spec, reason)
                else:
                    question = self._duration_question_text(new_cap, who)
                preview = await self._duration_clarify_preview(
                    product=product, user_id=int(user_id),
                    chat_id=int(chat_id), session_id=session_id,
                    capability=new_cap, target=target_for_opts)
                preview = preview or None
            elif new_cap == moderation.CAP_MEDIA_RESTRICT or "match_media" in missing_set:
                question = _REASON_TEXT.get(
                    reason, "Уточни условие действия.")
            else:
                question = (self._missing_question(missing, new_cap)
                            if missing
                            else _REASON_TEXT.get(reason, "Уточни действие."))
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=session.proposal_text,
                question=question, missing=missing or (reason,),
                intent=pending, preview=preview,
                established=explicit_target or (
                    established_target if field != EDIT_FIELD_TARGET else None),
                params=pending_params,
                expected_state=session.state,
                expected_revision=session.revision)
        return await self._finalize_moderation(
            session_id=session_id, user_id=user_id, chat_id=chat_id,
            product=product, proposal_text=session.proposal_text,
            intent=intent, tier_id=new_tier_id,
            expected_state=session.state,
                        expected_revision=session.revision)

    # ── confirm / cancel ───────────────────────────────────────────────
    async def confirm(self, *, user_id: int, chat_id: int,
                      session_id: str, expected_fingerprint: str = ""
                      ) -> IntakeOutcome:
        """Confirm with one process-local live-executor guard.

        ``expected_fingerprint`` is the material fingerprint the user actually
        saw on the card they consent to.  The canonical caller contract is
        uniform across every user entrypoint (native card, panel card, Mini
        App): an empty or mismatching value is *unbound* and is refused, so no
        order, invoice or effect can be authorized by terms the user did not
        see.  The handler/API then re-renders the current card with its fresh
        fingerprint and requires a new confirmation.  Only an exact match with
        both the stored preview and the recomputed current material state is
        accepted.

        The durable CAS/generation is still the authority; this only prevents
        an age-only stale recovery from stealing a claim while the same
        process is still executing it.  After a restart the registry is empty,
        so the existing orphan recovery path runs.
        """
        claim_key = checkout_claim.key_intake(str(session_id))
        claim_token = checkout_claim.begin(claim_key)
        try:
            return await self._confirm_claimed(
                user_id=user_id, chat_id=chat_id,
                session_id=str(session_id),
                expected_fingerprint=expected_fingerprint,
                claim_owner=claim_token)
        finally:
            checkout_claim.end(claim_key, claim_token)

    async def _confirm_claimed(self, *, user_id: int, chat_id: int,
                               session_id: str, expected_fingerprint: str = "",
                               claim_owner: str) -> IntakeOutcome:
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is None:
            owner_mismatch = self._foreign_session(
                session_id, user_id=user_id, chat_id=chat_id)
            return IntakeOutcome(
                STATUS_NOT_OWNER, session_id=session_id,
                text=("Это предложение создал другой участник. "
                      "Подтвердить его может только автор."
                      if owner_mismatch else "Оформление не найдено."))
        if session.state == votes.SESSION_PURCHASED:
            return IntakeOutcome(STATUS_PURCHASED, session_id=session_id,
                                 order_id=session.order_id,
                                 text="Заказ уже создан.")
        if session.state == votes.SESSION_PURCHASING:
            if session.order_id:
                return IntakeOutcome(
                    STATUS_PURCHASED, session_id=session_id,
                    order_id=session.order_id,
                    text="Заказ уже создан.")
            if checkout_claim.other_active(
                    checkout_claim.key_intake(str(session_id)), claim_owner):
                # Another live same-process executor owns the purchase claim;
                # age alone must never steal it.
                return IntakeOutcome(
                    STATUS_ERROR, session_id=session_id,
                    text="Подтверждение уже обрабатывается.")
            if self._now() - int(session.updated_at) <= PURCHASE_CLAIM_SECONDS:
                return IntakeOutcome(
                    STATUS_ERROR, session_id=session_id,
                    text="Подтверждение уже обрабатывается.")
            # Orphan pre-claim (crash between CAS and order creation) may be
            # safely returned to preview: no order exists and no live executor
            # owns it.  The revision CAS keeps a newer claim untouched.
            await self._store.run_async("update_session",
                session_id, state=votes.SESSION_PREVIEW,
                expected_state=votes.SESSION_PURCHASING,
                expected_revision=int(session.revision))
            session = self._store.session(session_id) or session
            if session.state == votes.SESSION_PURCHASED:
                return IntakeOutcome(
                    STATUS_PURCHASED, session_id=session_id,
                    order_id=session.order_id, text="Заказ уже создан.")
            if session.state == votes.SESSION_PURCHASING:
                return IntakeOutcome(
                    STATUS_ERROR, session_id=session_id,
                    text="Подтверждение уже обрабатывается.")
        if session.state != votes.SESSION_PREVIEW:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Сначала опишите действие.")
        session_revision = int(session.revision)
        if int(session.expires_at) <= self._now():
            await self._store.run_async("update_session",
                session_id, state=votes.SESSION_EXPIRED,
                expected_state=votes.SESSION_PREVIEW)
            return IntakeOutcome(STATUS_EXPIRED, session_id=session_id,
                                 text="Предложение устарело. Опиши действие "
                                      "заново.")
        stored = dict(session.intent or {})
        params = stored.get("params")
        if not isinstance(params, dict) or not params:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Предложение повреждено. Опиши действие заново.")
        # Resolve the scoped chat policy before pricing/offer and before any
        # order/payment.  A chat_params failure must not be mistaken for a
        # global policy fallback inside the resolver.
        scoped_policy = None
        scoped_reason = ""
        frozen_intent = stored.get("vote_policy")
        if isinstance(frozen_intent, Mapping) and frozen_intent:
            scoped_policy, scoped_reason = \
                await self._checked_scoped_vote_policy(int(chat_id))
            if scoped_policy is None:
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id,
                    text=_VOTE_REASON_TEXT["chat_facts_unavailable"],
                    reason=(scoped_reason or "chat_facts_unavailable"),
                    retryable=True)
        product = ProductKey(session.product_key)
        checkout_action = moderation.canonical_checkout_action(
            stored.get("capability") or params.get("capability")
            or params.get("action") or product.value) or product.value
        spec = self._catalog.get_spec(product)
        duration = stored.get("duration_seconds")
        try:
            duration = int(duration) if duration is not None else None
        except (TypeError, ValueError):
            duration = None
        if product is ProductKey.PERSONALITY_VOTE and duration is None:
            duration = int(spec.default_duration_seconds or 86400)
        # An indefinite proposal is its own term; re-pricing it as the
        # default finite tariff would change the material offer and make the
        # stored card look stale forever (production 2026-12-12: «Забанить
        # @ghostsofm3 бессрочно» refreshed in a loop).  The typed intent is
        # the authority: pass the same indefinite flag the preview used.
        indefinite = bool(stored.get("indefinite")
                          or params.get("indefinite"))
        if indefinite:
            duration = None
        # Fresh applicability/access check before price or order for reverse
        # actions (reusing the same assessment mechanism as preview).
        confirm_assessment = None
        if product is ProductKey.MODERATION:
            confirm_cap = moderation.canonical_checkout_action(str(
                stored.get("capability") or params.get("capability")
                or params.get("action") or ""))
            confirm_target = params.get("target_user_id")
            if (confirm_target is not None
                    and (moderation.is_reverse_capability(confirm_cap)
                         or confirm_cap == moderation.CAP_MEDIA_RESTRICT)):
                try:
                    action_intent = moderation.validate_frozen_intent(stored)
                except Exception:      # noqa: BLE001 — minimal fallback view
                    action_intent = SimpleNamespace(
                        capability=confirm_cap,
                        target_user_id=confirm_target,
                        target_username=str(params.get("target_username") or ""),
                        target_label=str(params.get("target_label") or ""))
                confirm_assessment = await moderation.assess_intent_detailed(
                    getattr(self._service, "bot", None) or _NullBot(),
                    self._db, chat_id=int(chat_id),
                    intent=dict(params), now=int(self._now()))
                if confirm_assessment.no_action_reason:
                    return await self._no_action_outcome(
                        session_id=session_id, user_id=int(user_id),
                        chat_id=int(chat_id), product=product,
                        proposal_text=session.proposal_text,
                        intent=action_intent,
                        assessment=confirm_assessment,
                        thread_id=getattr(session, "thread_id", None))
                if confirm_assessment.reason:
                    reason_code = confirm_assessment.reason
                    if reason_code == "protected_restriction":
                        text = _VOTE_REASON_TEXT["protected_restriction"]
                        if confirm_cap == moderation.CAP_UNMUTE:
                            text = "Мут действует. " + text
                    elif reason_code == "restriction_changed":
                        text = ("Ограничение изменилось после оформления "
                                "условий. Обнови карточку и проверь заново.")
                    else:
                        disclosure = getattr(
                            getattr(confirm_assessment, "decision", None),
                            "disclosure", None)
                        if (isinstance(disclosure, Mapping)
                                and disclosure.get("code")
                                == "fully_covered_by_mute"):
                            text = _fully_covered_mute_text(
                                disclosure, self._now())
                        else:
                            text = (_vote_reason_text(reason_code, False)
                                    or _VOTE_REASON_TEXT.get(
                                        reason_code,
                                        "Не удалось проверить текущее "
                                        "состояние. Попробуй ещё раз."))
                    return IntakeOutcome(
                        STATUS_UNAVAILABLE, session_id=session_id,
                        text=text, reason=reason_code,
                        retryable=reason_code in (
                            "membership_unverified",
                            "permissions_unverified"))
        # Повторная проверка доступности/цены непосредственно перед оплатой.
        stored_tier_id = str(stored.get("tier_id") or "") or None
        offer, reason = await self._offer(
            product_key=product.value, user_id=int(user_id),
            chat_id=int(chat_id), duration_seconds=duration, target=params,
            indefinite=indefinite, tier_id=stored_tier_id)
        if offer is None:
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=_UNAVAILABLE_TEXT.get(reason,
                                           "Услуга временно недоступна."),
                reason=reason)
        free_now = _offer_is_free(offer)
        # The confirm boundary re-evaluates the same canonical offer: a valid
        # configured public price (or explicit admin run) is required, while
        # missing/invalid required pricing blocks owner and member alike.
        # The edit/describe path may have replaced the preview while this
        # confirm was pricing it. Only the exact revision that was read may
        # become an order; otherwise show the fresh card, never charge twice.
        fresh = self._store.session(session_id)
        if fresh is None or fresh.state != votes.SESSION_PREVIEW:
            return self._late_state(fresh, session_id)
        if int(fresh.revision) != session_revision:
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=_stale_text(free_now),
                reason="preview_changed")
        frozen = (dict(fresh.intent or {})).get("vote_policy")
        if isinstance(frozen, Mapping) and frozen:
            # Last pre-payment boundary: the bot's real right to pin and
            # publish the poll may have changed since preview. Chat size,
            # turnout and owner status are not part of the decision.
            rights = await self._bot_rights(int(chat_id))
            pin_reason = ""
            if not rights.get("rights_known", False):
                pin_reason = "bot_rights_unavailable"
            elif rights.get("can_send_polls") is not True:
                pin_reason = "bot_cannot_poll"
            elif rights.get("can_pin_messages") is not True:
                pin_reason = "bot_cannot_pin"
            if pin_reason:
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id,
                    text=_vote_reason_text(pin_reason, free_now)
                    or "У бота нет необходимых прав для голосования.",
                    reason=pin_reason)
        if product is ProductKey.MODERATION:
            # The target was verified at preview; verify again right before
            # payment so a member who left or changed rights cannot be hit.
            try:
                frozen = moderation.validate_frozen_intent(stored)
            except moderation.IntentError:
                return IntakeOutcome(
                    STATUS_ERROR, session_id=session_id,
                    text="Предложение повреждено. Опиши действие заново.")
            needs_restrict, needs_delete = moderation.capability_needs(
                frozen.capability)
            reverse_allow_absent = await self._reverse_absent_obligation(
                chat_id=int(chat_id), target_user_id=frozen.target_user_id,
                capability=frozen.capability)
            facts = await moderation.verify_target(
                getattr(self._service, "bot", None) or _NullBot(),
                chat_id=int(chat_id), user_id=frozen.target_user_id,
                needs_restrict=needs_restrict, needs_delete=needs_delete,
                buyer_user_id=int(user_id), capability=frozen.capability,
                # The same reverse allowance as preview: a ban is exactly the
                # state unban is purchased to lift, not a missing member.
                reverse=moderation.is_reverse_capability(frozen.capability),
                allow_absent=reverse_allow_absent)
            if not facts.ok:
                return IntakeOutcome(
                    STATUS_CLARIFICATION, session_id=session_id,
                    text=_REASON_TEXT.get(facts.reason,
                                          "Не удалось подтвердить участника."),
                    question=_REASON_TEXT.get(
                        facts.reason, "Не удалось подтвердить участника."),
                    missing=(facts.reason,))
            # A username binding changed between preview and payment: the old
            # choice is no longer current, stop before order/invoice.
            stored_un = str(stored.get("target_username")
                            or params.get("target_username") or "").lstrip("@")
            current_un = str(getattr(facts, "username", "") or "").lstrip("@")
            if stored_un and stored_un.casefold() != current_un.casefold():
                return IntakeOutcome(
                    STATUS_CLARIFICATION, session_id=session_id,
                    text=("Логин участника изменился. Уточни цель заново."),
                    question=("Логин участника изменился. Уточни цель заново."),
                    missing=("target_identity_changed",))
        preview_source = fresh.preview or {}
        # The same projected-effect path as preview: an active restriction can
        # select a different timer range, and that must be material.
        rules_capability = str(
            stored.get("capability") or params.get("capability")
            or params.get("action")
            or ("personality_change"
                if product is ProductKey.PERSONALITY_VOTE else ""))
        try:
            timer_effect, timer_reason = await self._effect_for_timer(
                chat_id=int(chat_id), intent_params=params,
                capability=rules_capability,
                target_user_id=params.get("target_user_id"),
                effect_seconds=(None if indefinite else duration),
                moment=int(self._now()),
                assessment=confirm_assessment)
        except Exception:      # noqa: BLE001 — unknown timer basis
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=_VOTE_REASON_TEXT["chat_facts_unavailable"],
                reason="chat_facts_unavailable", retryable=True)
        if timer_reason:
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=_vote_reason_text(timer_reason, free_now)
                or _VOTE_REASON_TEXT["chat_facts_unavailable"],
                reason=timer_reason)
        # Current vote rules from the same scoped authority the preview used.
        # The stored preview id is only a fallback for a legacy session with
        # no frozen vote policy; a normal preview always has one.
        current_policy_id = str(
            (preview_source.get("material") or {}).get("policy_id") or "")
        if (isinstance(frozen_intent, Mapping) and frozen_intent
                and scoped_policy is not None):
            try:
                current_rules = _vote_rules_material(
                    scoped_policy, capability=rules_capability,
                    effect_seconds=timer_effect, indefinite=indefinite)
            except votes.TimerConfigError:
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id,
                    text=_VOTE_REASON_TEXT["chat_facts_unavailable"],
                    reason="timer_config_invalid")
            current_policy_id = _vote_rules_id(current_rules)
        current_material = _material_payload(
            product=product, proposal_text=session.proposal_text,
            params=params, duration_seconds=duration,
            offer=offer, policy_id=current_policy_id,
            indefinite=indefinite)
        change_note = _material_change_note(
            preview_source.get("material"), current_material)
        change_tail = f" Изменилось: {change_note}." if change_note else ""
        preview_price = preview_source.get("price_xtr")
        if preview_price is not None and int(offer.price_xtr or 0) != int(
                preview_price):
            # Цена изменилась между предпросмотром и подтверждением: не
            # списывать другую сумму без нового предпросмотра.
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=_stale_text(free_now, price=True) + change_tail,
                reason="price_changed")
        stored_material = preview_source.get("material")
        changed_material_keys = set()
        if isinstance(stored_material, Mapping):
            changed_material_keys = {
                key for key in set(stored_material) | set(current_material)
                if stored_material.get(key) != current_material.get(key)}
        if (changed_material_keys
                and changed_material_keys <= {
                    "effective_price_xtr", "base_price_xtr"}):
            # Only the displayed public/effective tariff changed; the owner's
            # personal payable amount may stay 0.  The frozen quote list price
            # and shown card must not diverge: refresh/re-confirm.
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=_stale_text(free_now, price=True) + change_tail,
                reason="price_changed")
        preview_authorization = preview_source.get("authorization")
        current_authorization = sorted(
            str(getattr(item, "value", item))
            for item in (offer.authorization_options or ()))
        if (isinstance(preview_authorization, (list, tuple))
                and list(preview_authorization) != current_authorization):
            # A revoked/added owner-free privilege or a different zero-price
            # basis changes *why* the action is free. It is part of the
            # confirmed commercial conditions, not just the amount.
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=("Условия изменились. Проверь карточку и подтверди "
                      "ещё раз." + change_tail),
                reason="price_changed")
        # The clicked card is only valid for the exact material state it
        # showed (addressee/action/term/price/conflict holder). An edit
        # updates the session and fingerprint, so replaying the old card
        # cannot confirm an unseen proposal.  An empty value is an *unbound*
        # caller (legacy card, hand-crafted callback or an entrypoint that did
        # not submit the shown fingerprint): it proves nothing about which
        # terms were visible, so it is refused and the caller re-renders the
        # current card with its fingerprint.
        submitted_fp = str(expected_fingerprint or "")
        stored_fp = str(preview_source.get("fingerprint") or "")
        current_fp = preview_fingerprint(
            product=product, proposal_text=session.proposal_text,
            params=params, duration_seconds=duration, offer=offer,
            policy_id=current_policy_id,
            indefinite=indefinite)
        if (not submitted_fp or not stored_fp
                or submitted_fp != stored_fp
                or submitted_fp != current_fp):
            previous = preview_source.get("previous")
            previous = previous if isinstance(previous, Mapping) else {}
            previous_fp = str(previous.get("fingerprint") or "")
            if submitted_fp and previous_fp \
                    and submitted_fp == previous_fp:
                # The clicked card is the exact card an edit replaced: diff
                # that card's material against the current one.
                previous_note = _material_change_note(
                    previous.get("material"), current_material)
                text = _stale_text(free_now) + (
                    f" Изменилось: {previous_note}." if previous_note else "")
            elif submitted_fp and stored_fp \
                    and submitted_fp != stored_fp:
                text = ("Условия изменились — карточка обновлена. Проверь "
                        "новые условия и подтверди ещё раз.")
            else:
                text = _stale_text(free_now) + change_tail
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=text,
                reason="preview_changed")
        # Атомарный pre-claim: только один конкурентный confirm создаёт заказ.
        # Revision is advanced explicitly so the generation can fence the
        # stale executor at the order-creation boundary.
        claim_revision = int(session_revision) + 1
        if not await self._store.run_async("update_session",
                session_id, state=votes.SESSION_PURCHASING,
                revision=claim_revision,
                expected_state=votes.SESSION_PREVIEW,
                expected_revision=session_revision):
            fresh = self._store.session(session_id)
            if fresh is not None and fresh.state == votes.SESSION_PURCHASED:
                return IntakeOutcome(
                    STATUS_PURCHASED, session_id=session_id,
                    order_id=fresh.order_id, text="Заказ уже создан.")
            if (fresh is not None and fresh.state == votes.SESSION_PREVIEW
                    and int(fresh.revision) != session_revision):
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id,
                    text=_stale_text(free_now),
                    reason="preview_changed")
            return IntakeOutcome(
                STATUS_ERROR, session_id=session_id,
                text="Подтверждение уже обрабатывается.")

        def _claim_current() -> bool:
            fresh = self._store.session(session_id)
            return (fresh is not None
                    and fresh.state == votes.SESSION_PURCHASING
                    and int(fresh.revision) == claim_revision)

        # A stale/canceled claim must not resurrect an order.  The generation
        # fence is checked before any recovery lookup, not only before create.
        if not _claim_current():
            fresh = self._store.session(session_id)
            if fresh is not None and fresh.state == votes.SESSION_PURCHASED:
                return IntakeOutcome(
                    STATUS_PURCHASED, session_id=session_id,
                    order_id=fresh.order_id, text="Заказ уже создан.")
            if fresh is not None and fresh.state == votes.SESSION_CANCELLED:
                return IntakeOutcome(
                    STATUS_CANCELLED, session_id=session_id,
                    text=_cancelled_text(free_now))
            return IntakeOutcome(
                STATUS_ERROR, session_id=session_id,
                text="Подтверждение уже обрабатывается.")

        # The stable intake id makes order creation+recovery idempotent.  An
        # interrupted attempt that already reached checkout/payment is
        # returned/linked as the sole order; DRAFT/QUOTED is resumed by
        # start_purchase.  No second order or invoice is created.
        purchase_order_id = checkout_claim.order_id_intake(str(session_id))
        existing = self._service.orders.store.get(purchase_order_id)
        if existing is not None and (
                int(existing.buyer_user_id) != int(user_id)
                or existing.product_key != product
                or (existing.chat_id is not None
                    and int(existing.chat_id) != int(chat_id))):
            existing = None
        if existing is not None:
            if existing.status is OrderStatus.CANCELLED:
                await self._store.run_async(
                    "update_session", session_id, state=votes.SESSION_CANCELLED,
                    order_id=existing.order_id,
                    expected_state=votes.SESSION_PURCHASING,
                    expected_revision=claim_revision)
                return IntakeOutcome(
                    STATUS_CANCELLED, session_id=session_id,
                    text=_cancelled_text(free_now))
            if existing.status in (OrderStatus.FAILED, OrderStatus.REFUNDED):
                await self._store.run_async(
                    "update_session", session_id, state=votes.SESSION_CANCELLED,
                    order_id=existing.order_id,
                    expected_state=votes.SESSION_PURCHASING,
                    expected_revision=claim_revision)
                return IntakeOutcome(
                    STATUS_UNAVAILABLE, session_id=session_id,
                    text="Предыдущая попытка завершилась. Начните оформление "
                         "заново.")
            if existing.status is OrderStatus.AWAITING_PAYMENT \
                    and not invoice_sent(existing):
                # Checkout started but no invoice-accepted marker: do not
                # invent/resent a payable invoice or charge silently.
                await self._store.run_async(
                    "update_session", session_id,
                    state=votes.SESSION_CANCELLED,
                    order_id=existing.order_id,
                    expected_state=votes.SESSION_PURCHASING,
                    expected_revision=claim_revision)
                return IntakeOutcome(
                    STATUS_CANCELLED, session_id=session_id,
                    text="Не удалось подтвердить отправку счёта. Начните "
                         "оформление заново.")
            if existing.status not in (OrderStatus.DRAFT, OrderStatus.QUOTED):
                await self._store.run_async(
                    "update_session", session_id,
                    state=votes.SESSION_PURCHASED,
                    order_id=existing.order_id,
                    expected_state=votes.SESSION_PURCHASING,
                    expected_revision=claim_revision)
                return IntakeOutcome(
                    STATUS_PURCHASED, session_id=session_id,
                    order_id=existing.order_id,
                    invoice_sent=bool(
                        existing.quote is not None
                        and existing.quote.requires_stars),
                    text="Заказ уже создан.")

        try:
            frozen_policy = stored.get("vote_policy")
            # COMMERCIAL-PATH-PARITY-01 (owner 2026-12-10 §7): the price and
            # live holder the buyer confirmed are a hard condition of this
            # checkout. ``start_purchase`` resolves the offer again at the
            # final server boundary; passing the confirmed price makes any
            # material change between the card and the order a typed refusal,
            # not a silent charge of another amount (or a silent free run).
            result = await self._service.start_purchase(
                product, user_id=int(user_id), chat_id=int(chat_id),
                duration_seconds=duration, tier_id=stored_tier_id,
                target=params,
                expected_conflict=offer.conflict,
                expected_price_xtr=int(offer.price_xtr or 0),
                expected_authorization=current_authorization,
                expected_restriction_revision=offer.restriction_revision,
                indefinite=indefinite,
                vote_policy=(dict(frozen_policy)
                             if isinstance(frozen_policy, Mapping)
                             and frozen_policy else None),
                checkout_confirmation={
                    "revision": int(session_revision),
                    "action": checkout_action,
                },
                claim_guard=_claim_current,
                order_id=purchase_order_id)
        except PurchaseClaimLost:
            # Another confirm/cancel won before any order existed.
            fresh = self._store.session(session_id)
            if fresh is not None and fresh.state == votes.SESSION_PURCHASED:
                return IntakeOutcome(
                    STATUS_PURCHASED, session_id=session_id,
                    order_id=fresh.order_id, text="Заказ уже создан.")
            if fresh is not None and fresh.state == votes.SESSION_CANCELLED:
                return IntakeOutcome(
                    STATUS_CANCELLED, session_id=session_id,
                    text=_cancelled_text(free_now))
            return IntakeOutcome(
                STATUS_ERROR, session_id=session_id,
                text="Подтверждение уже обрабатывается.")
        except (OfferChanged, PriceChangedError, QuoteStaleError):
            # The confirmed price or live holder no longer matches the server
            # state. Never create/invoice a different commercial condition:
            # release the claim, recompute the actual offer and require a
            # fresh confirmation (owner 2026-12-10 §7).
            released = await self._store.run_async(
                "update_session", session_id,
                state=votes.SESSION_PREVIEW,
                expected_state=votes.SESSION_PURCHASING,
                expected_revision=claim_revision)
            fresh = self._store.session(session_id)
            if not released:
                if (fresh is not None
                        and fresh.state == votes.SESSION_PURCHASED):
                    return IntakeOutcome(
                        STATUS_PURCHASED, session_id=session_id,
                        order_id=fresh.order_id, text="Заказ уже создан.")
                if (fresh is not None
                        and fresh.state == votes.SESSION_CANCELLED):
                    return IntakeOutcome(
                        STATUS_CANCELLED, session_id=session_id,
                        text=_cancelled_text(free_now))
                return IntakeOutcome(
                    STATUS_ERROR, session_id=session_id,
                    text="Подтверждение уже обрабатывается.")
            refreshed = await self.refresh_preview(
                user_id=int(user_id), chat_id=int(chat_id),
                session_id=session_id)
            if refreshed.status != STATUS_PREVIEW:
                return refreshed
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=_stale_text(free_now, price=True),
                reason="price_changed",
                preview=dict(refreshed.preview or {}),
                revision=int(refreshed.revision or 0))
        except StaleCheckoutMaterial:
            # The frozen quote belongs to different material; it was
            # cancelled by the service and must never be invoiced.
            await self._store.run_async(
                "update_session", session_id,
                state=votes.SESSION_CANCELLED,
                expected_state=votes.SESSION_PURCHASING,
                expected_revision=claim_revision)
            return IntakeOutcome(
                STATUS_CANCELLED, session_id=session_id,
                text=("Условия предложения изменились. Начните оформление "
                      "заново." if free_now else
                      "Условия предложения изменились. Старый счёт не "
                      "используется — начните оформление заново."))
        except Exception as exc:      # noqa: BLE001 — честный отказ без кодов
            logger.info("[shop-intake] purchase rejected | product=%s | %s",
                        product.value, exc.__class__.__name__)
            await self._store.run_async("update_session",
                session_id, state=votes.SESSION_PREVIEW,
                expected_state=votes.SESSION_PURCHASING,
                expected_revision=claim_revision)
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text="Не удалось создать покупку.",
                reason=exc.__class__.__name__)
        order = result.order
        purchased = await self._store.run_async("update_session",
            session_id, state=votes.SESSION_PURCHASED,
            order_id=order.order_id, expected_state=votes.SESSION_PURCHASING,
            expected_revision=claim_revision)
        if not purchased:
            # A real order exists; the order fact wins over a stale claim
            # transition so a repeated confirm cannot create a second order.
            logger.warning(
                "[shop-intake] purchase completed after claim change | "
                "session=%s | order=%s", session_id, order.order_id)
            await self._store.run_async(
                "update_session", session_id,
                state=votes.SESSION_PURCHASED, order_id=order.order_id)
        if result.requires_stars:
            return IntakeOutcome(
                STATUS_PURCHASED, session_id=session_id,
                order_id=order.order_id, invoice_sent=True,
                text="Ожидаю оплату в личном чате с ботом.")
        # Any new order publishes a single-rule poll. A stored preview created
        # before this change may still carry the retired
        # ``decision_mode=owner_confirmation``; it must never make the buyer
        # wait for an owner confirmation that will not happen.
        return IntakeOutcome(
            STATUS_PURCHASED, session_id=session_id, order_id=order.order_id,
            free_authorized=True,
            text="Запускаю голосование.")

    async def begin_edit(self, *, user_id: int, chat_id: int,
                         session_id: str) -> IntakeOutcome | None:
        """«Изменить действие»: тот же сеанс снова собирает описание."""
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is None:
            return None
        if session.state != votes.SESSION_PREVIEW:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Предложение уже нельзя изменить.")
        expired = await self._expired_outcome(session, session_id)
        if expired is not None:
            return expired
        if not await self._store.run_async("update_session",
                session_id, state=votes.SESSION_COLLECTING,
                expected_state=votes.SESSION_PREVIEW):
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Не удалось изменить. Обновите экран.")
        return IntakeOutcome(STATUS_CLARIFICATION, session_id=session_id,
                             question="Опиши действие заново одним "
                                      "сообщением.")

    async def cancel(self, *, user_id: int, chat_id: int,
                     session_id: str) -> IntakeOutcome:
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is None:
            return IntakeOutcome(STATUS_NOT_OWNER, session_id=session_id,
                                 text="Оформление не найдено.")
        if session.state == votes.SESSION_PURCHASED:
            return IntakeOutcome(STATUS_PURCHASED, session_id=session_id,
                                 order_id=session.order_id,
                                 text="Заказ уже создан.")
        if session.state == votes.SESSION_PURCHASING:
            return IntakeOutcome(
                STATUS_PURCHASED if session.order_id else STATUS_ERROR,
                session_id=session_id, order_id=session.order_id,
                text=("Заказ уже создан." if session.order_id
                      else "Подтверждение уже обрабатывается."))
        free = _stored_session_free(session)
        updated = await self._store.run_async("update_session",
            session_id, state=votes.SESSION_CANCELLED,
            expected_state=session.state,
                        expected_revision=session.revision)
        if not updated:
            # The CAS lost to a concurrent confirm/edit.  Re-read and report
            # the state that actually owns the session instead of a generic
            # "try again": if confirm already claimed the purchase, this cancel
            # must never be described as a successful cancellation.
            fresh = self._store.session(session_id)
            if fresh is not None:
                if fresh.state == votes.SESSION_PURCHASED:
                    return IntakeOutcome(
                        STATUS_PURCHASED, session_id=session_id,
                        order_id=fresh.order_id, text="Заказ уже создан.")
                if fresh.state == votes.SESSION_PURCHASING:
                    return IntakeOutcome(
                        STATUS_PURCHASED if fresh.order_id else STATUS_ERROR,
                        session_id=session_id, order_id=fresh.order_id,
                        text=("Заказ уже создан." if fresh.order_id
                              else "Подтверждение уже обрабатывается."))
                if fresh.state == votes.SESSION_CANCELLED:
                    return IntakeOutcome(
                        STATUS_CANCELLED, session_id=session_id,
                        text=_cancelled_text(free))
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Не удалось отменить. Обновите экран.")
        return IntakeOutcome(STATUS_CANCELLED, session_id=session_id,
                             text=_cancelled_text(free))

    # ── restore (§23) ──────────────────────────────────────────────────
    def session_view(self, *, user_id: int, chat_id: int,
                     session_id: str) -> IntakeOutcome | None:
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is None:
            return None
        if session.state == votes.SESSION_PURCHASED:
            order = None
            vote = None
            try:
                order = self._service.orders.store.get(session.order_id)
                if order is not None and order.quote is not None:
                    kind = (votes.KIND_PERSONALITY
                            if session.product_key == "personality_vote"
                            else votes.KIND_MODERATION)
                    vote = self._store.find_by_order(
                        order.order_id, order.quote.revision, kind)
            except Exception:      # noqa: BLE001
                order, vote = None, None
            return IntakeOutcome(
                STATUS_PURCHASED, session_id=session.session_id,
                order_id=session.order_id,
                text=_order_status_text(order, vote))
        if session.state == votes.SESSION_CANCELLED:
            return IntakeOutcome(STATUS_CANCELLED,
                                 session_id=session.session_id,
                                 text="Отменено.")
        if session.state == votes.SESSION_PURCHASING:
            return IntakeOutcome(
                STATUS_PURCHASED if session.order_id else STATUS_ERROR,
                session_id=session.session_id,
                order_id=session.order_id,
                text=("Заказ уже создан." if session.order_id
                      else "Подтверждение обрабатывается."))
        if session.state == votes.SESSION_EXPIRED or (
                int(session.expires_at) <= self._now()):
            return IntakeOutcome(STATUS_EXPIRED,
                                 session_id=session.session_id,
                                 text="Предложение устарело.")
        client_preview = {
            key: value for key, value in (session.preview or {}).items()
            if key not in _INTERNAL_PREVIEW_KEYS}
        progress_params = dict(self._stored_params(session))
        raw_intent = session.intent if isinstance(
            getattr(session, "intent", None), Mapping) else {}
        for key in ("target_user_id", "target_message_id"):
            value = raw_intent.get(key)
            if value is not None:
                progress_params[key] = value
        addressee = raw_intent.get("addressee")
        if isinstance(addressee, Mapping) and (
                addressee.get("user_id") is not None
                or addressee.get("message_id") is not None):
            progress_params["addressee"] = {
                key: addressee.get(key)
                for key in ("user_id", "message_id", "is_bot")}
        # Resolution diagnostics are not established parameters; a failed
        # target lookup must not look like progress.
        for key in ("target_username", "target_mention", "target_resolution"):
            progress_params.pop(key, None)
        progress_key = json.dumps(
            {
                "params": progress_params,
                "missing": sorted({
                    _missing_category(item)
                    for item in (session.missing or ())}),
                "question": str(session.question or ""),
                # The progress key is a client-facing service field: never
                # embed raw material/params/timers or the previous card.
                "preview": client_preview,
                "state": str(session.state or ""),
            },
            sort_keys=True, ensure_ascii=False, default=str)
        return IntakeOutcome(
            session.state, session_id=session.session_id,
            text=str(session.preview.get("conditions")
                     if session.state == votes.SESSION_PREVIEW
                     else session.question),
            question=session.question,
            preview=client_preview,
            missing=tuple(session.missing or ()),
            revision=int(session.revision or 0),
            written_revision=int(session.revision or 0),
            progress_key=progress_key)

    def session_snapshot(self, *, user_id: int, chat_id: int,
                         session_id: str):
        """Raw durable session for a pre-turn snapshot (no derivation)."""
        return self._load_session(session_id, user_id=user_id, chat_id=chat_id)

    async def restore_session_snapshot(self, snapshot, *,
                                       written_revision: int) -> bool:
        """Restore the pre-turn durable state after a no-progress parse.

        The parse already wrote the reparsed params (a no-op card can still
        carry a different ``duration_seconds``).  Those bytes must not survive
        into the next turn, otherwise a later target-only reply previews the
        drifted term.  Restore is CAS-guarded by the exact revision this parse
        wrote: a concurrent writer that advanced the row owns it and is never
        clobbered.
        """
        if snapshot is None or not written_revision:
            return False
        current = self._store.session(snapshot.session_id)
        if current is None or int(current.revision) != int(written_revision):
            return False
        if current.state != snapshot.state:
            return False
        if current.state in (votes.SESSION_COLLECTING, votes.SESSION_PREVIEW) \
                and int(current.expires_at) <= int(self._now()):
            return False
        return bool(await self._store.run_async(
            "update_session", snapshot.session_id,
            state=snapshot.state,
            proposal_text=snapshot.proposal_text,
            intent=dict(snapshot.intent),
            missing=tuple(snapshot.missing),
            preview=dict(snapshot.preview),
            question=snapshot.question,
            order_id=snapshot.order_id,
            expires_at=int(snapshot.expires_at),
            revision=int(written_revision) + 1,
            expected_revision=int(written_revision)))

    def established_action(self, *, user_id: int, chat_id: int,
                           session_id: str) -> str:
        """Action already established by the open durable intake, if any.

        This is a formal read of the stored typed intent, used only to decide
        whether a later L1 turn continues that open order or starts an
        independent one.  The action itself still came from the model; code
        does not classify the text.
        """
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is None:
            return ""
        return str(self._stored_params(session).get("action") or "")

    def latest_open_session(self, *, user_id: int, chat_id: int,
                            product_key: str | None = None,
                            thread_id: int | None = None) -> Any:
        """Durable collecting/preview session for this buyer and product.

        ``product_key=None`` is the restart/context read: the caller already
        scopes the buyer and chat and only needs the actual open draft, not a
        second registry.  Mutating paths still pass their product.
        ``thread_id`` scopes recovery to the event's forum topic; ``None`` is
        the non-forum/General scope, so a topic-A checkout is never revived
        from topic B.
        """
        getter = getattr(self._store, "latest_open_session", None)
        if not callable(getter):
            return None
        try:
            kwargs = {"user_id": int(user_id), "chat_id": int(chat_id),
                      "thread_id": thread_id, "now": int(self._now())}
            if product_key:
                kwargs["product_key"] = str(product_key)
            return getter(**kwargs)
        except Exception:      # noqa: BLE001 — recovery is best effort
            logger.info("[shop-intake] durable session lookup failed",
                        exc_info=True)
            return None

    async def continue_reply(self, *, chat_id: int, prompt_message_id: int,
                             user_id: int, text: str,
                             reply: moderation.ReplyTarget | None = None
                             ) -> IntakeOutcome | None:
        """Продолжить сеанс ответом на уточняющий вопрос бота."""
        session = self._store.session_by_prompt(
            int(chat_id), int(prompt_message_id), now=int(self._now()))
        if session is None:
            return None
        if int(session.user_id) != int(user_id):
            return IntakeOutcome(STATUS_NOT_OWNER,
                                 session_id=session.session_id,
                                 text="Этот сеанс принадлежит другому "
                                      "покупателю.")
        return await self.describe(
            user_id=int(user_id), chat_id=int(chat_id),
            product_key=session.product_key, text=text, reply=reply,
            reply_is_current_card=True,
            session_id=session.session_id)

    async def set_prompt_message(self, session_id: str,
                                 message_id: int) -> None:
        await self._store.run_async("update_session", session_id,
                                    prompt_message_id=int(message_id))

    # ── internals ──────────────────────────────────────────────────────
    def _load_session(self, session_id: str, *, user_id: int,
                      chat_id: int):
        if not session_id:
            return None
        session = self._store.session(str(session_id))
        if session is None:
            return None
        if int(session.user_id) != int(user_id) \
                or int(session.chat_id) != int(chat_id):
            return None
        return session

    def _foreign_session(self, session_id: str, *, user_id: int,
                         chat_id: int) -> bool:
        """The session exists in this chat but belongs to another initiator.

        Distinguishing this from "not found" is a UX/authorization fact: a
        foreign button must say so, not pretend the commercial conditions
        changed.
        """
        if not session_id:
            return False
        session = self._store.session(str(session_id))
        if session is None or int(session.chat_id) != int(chat_id):
            return False
        return int(session.user_id) != int(user_id)


def _order_status_text(order, vote=None) -> str:
    if order is None:
        return "Заказ создан."
    financial = ""
    state = getattr(order, "financial_state", None)
    financial_value = str(getattr(state, "value", state or ""))
    if financial_value == "refund_pending":
        financial = " Возвращаю звёзды."
    elif financial_value == "refunded":
        financial = " Звёзды возвращены."
    elif financial_value == "refund_attention":
        financial = " Проверяю состояние платежа."
    if vote is not None:
        vote_state = str(getattr(vote, "state", "") or "")
        owner_mode = (votes.decision_mode_of(getattr(vote, "intent", None))
                      == votes.DECISION_OWNER_CONFIRMATION)
        if vote_state in (votes.VOTE_OPEN, votes.VOTE_FINALIZING):
            if owner_mode:
                return "Ожидает подтверждения владельца группы." + financial
            return "Идёт голосование." + financial
        if vote_state in (votes.VOTE_APPROVED, votes.VOTE_EXECUTING):
            if owner_mode:
                return "Подтверждено владельцем, выполняю действие." + financial
            return "Голосование прошло, выполняю действие." + financial
        if vote_state == votes.VOTE_EXECUTED:
            if vote.kind == votes.KIND_PERSONALITY:
                return ("Владелец подтвердил. Новая личность применена."
                        if owner_mode else
                        "Голосование прошло. Новая личность применена.")
            return "Выполнено." + financial
        if vote_state == votes.VOTE_REJECTED:
            return ("Отклонено владельцем группы." if owner_mode
                    else "Голосование отклонено.") + financial
        if vote_state == votes.VOTE_FAILED:
            return "Голосование прошло, но действие не выполнено." + financial
        if vote_state == votes.VOTE_CANCELLED:
            return "Отменено." + financial
        if vote_state == votes.VOTE_EXPIRED:
            return "Срок роли истёк."
    status = order.status
    if status in (OrderStatus.AWAITING_PAYMENT, OrderStatus.PAID):
        return "Ожидаю оплату."
    if status is OrderStatus.AUTHORIZED_UNPAID:
        return "Запущено."
    if status is OrderStatus.EXECUTING:
        return "Идёт голосование."
    if status is OrderStatus.DELIVERED:
        return "Выполнено."
    if status is OrderStatus.CANCELLED:
        return "Отменено."
    if status is OrderStatus.REFUNDED:
        return "Звёзды возвращены."
    if status is OrderStatus.FAILED:
        quote = getattr(order, "quote", None)
        free = (quote is not None
                and int(getattr(quote, "actual_price_xtr", 1) or 0) == 0)
        return "Не получилось."
    return "Проверяю состояние."


class _NullBot:
    """Заглушка для случая, когда сервис не передал bot (preview без прав)."""

    async def get_chat(self, **_kwargs):
        raise RuntimeError("bot_unavailable")

    async def get_chat_member(self, **_kwargs):
        raise RuntimeError("bot_unavailable")


__all__ = [
    "EDIT_FIELD_ACTION", "EDIT_FIELD_DURATION", "EDIT_FIELD_PROPOSAL",
    "EDIT_FIELD_TARGET", "EDIT_FIELDS",
    "INTAKE_PRODUCTS", "IntakeOutcome", "ShopModerationIntake",
    "preview_fingerprint",
    "STATUS_CANCELLED", "STATUS_CLARIFICATION", "STATUS_ERROR",
    "STATUS_EXPIRED", "STATUS_NO_ACTION", "STATUS_NOT_OWNER",
    "STATUS_PREVIEW", "STATUS_PURCHASED", "STATUS_UNAVAILABLE",
]
