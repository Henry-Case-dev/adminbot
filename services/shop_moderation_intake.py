"""EPIC-LIVING-PERSONALITY §7.1-§7.3 — семантический checkout модерации.

Пользователь описывает действие обычными словами («Заткнуть Лёху на день»,
«Удаляй каждое третье сообщение Алины два часа», «Удали это»), а не выбирает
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

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Mapping

from services import addressee_resolution as addressees
from services import shop_moderation_intent as moderation
from services import shop_votes as votes
from services.shop_catalog import (
    ProductKey,
    UnavailableReason,
)
from services.shop_orders import OrderStatus

logger = logging.getLogger(__name__)

INTAKE_PRODUCTS = frozenset({ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE})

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

_REASON_TEXT: dict[str, str] = {
    "target_required": (
        "Кого именно? Назовите @username участника или ответьте на его "
        "сообщение."),
    "message_required": (
        "Какое сообщение удалить? Ответьте на него или пришлите ссылку t.me "
        "на сообщение этого чата."),
    "target_unresolved": (
        "Не нашёл такого участника в этом чате. Назовите его @username или "
        "ответьте на его сообщение."),
    "target_ambiguous": (
        "Под это имя подходят несколько участников. Уточните @username или "
        "ответьте на сообщение нужного участника."),
    "target_protected": (
        "Владельца чата, администраторов и бота нельзя выбирать целью."),
    "target_self": "Нельзя применить действие к самому себе.",
    "target_not_member": "Этот участник сейчас не в чате.",
    "duration_required": (
        "На какой срок? Например: «на день» или «на 2 часа»."),
    # Duration bounds are rendered from the live ProductSpec (below), never
    # from a duplicated constant: the old "1 minute / 7 days" text was false
    # after moderation moved to the platform 30 s .. 366-day window (catalog
    # minimum 60 s for a safe margin above Telegram's permanent band).
    "duration_too_short": "Слишком короткий срок.",
    "duration_too_long": "Слишком длинный срок.",
    "capability_required": (
        "Опишите, что именно сделать с участником: ограничить, исключить, "
        "запретить вход или удалять сообщения."),
    "cadence_invalid": "Шаг удаления должен быть целым числом от 1.",
    "cadence_too_large": "Слишком большой шаг удаления. Укажите шаг поменьше.",
    "unsupported_capability": "Такое действие сейчас не продаётся.",
    "llm_unavailable": (
        "Не удалось разобрать просьбу. Опишите действие чуть иначе."),
    "proposal_empty": "Опишите действие словами.",
    "proposal_missing": "Опишите предлагаемую личность словами.",
    "chat_required": "Этот товар работает только в групповом чате.",
    "chat_not_group": "Этот товар работает только в групповом чате.",
    "chat_not_supergroup": (
        "В этом типе чата временные ограничения недоступны."),
    "bot_cannot_restrict": (
        "У бота нет права ограничивать участников в этом чате."),
    "bot_cannot_delete": "У бота нет права удалять сообщения в этом чате.",
    "bot_rights_unavailable": (
        "Не удалось проверить права бота в этом чате. Попробуйте позже."),
    "bot_unavailable": "Не удалось проверить права бота. Попробуйте позже.",
    "chat_unavailable": "Чат сейчас недоступен.",
    "target_unavailable": "Не удалось проверить участника. Попробуйте позже.",
}

_UNAVAILABLE_TEXT: dict[str, str] = {
    UnavailableReason.MODULE_DISABLED.value: "Магазин временно недоступен.",
    UnavailableReason.PRODUCT_DISABLED.value: "Этот товар сейчас выключен.",
    UnavailableReason.PRICE_MISSING.value: "Цена не задана.",
    UnavailableReason.INVALID_PRICE.value: "Цена настроена некорректно.",
    UnavailableReason.INVALID_SCOPE.value: "Нужен групповой чат.",
    UnavailableReason.INVALID_DURATION.value: "Этот срок недоступен.",
    UnavailableReason.INVALID_TIER.value: (
        "Этот срок не входит в доступные тарифы."),
    UnavailableReason.NOT_PERMITTED.value: "Нет прав на этот товар.",
    UnavailableReason.SLOT_OCCUPIED.value: (
        "В этом чате уже идёт другое коллективное голосование."),
    UnavailableReason.TARGET_UNAVAILABLE.value: (
        "Не удалось подтвердить участника или действие."),
    UnavailableReason.EXECUTOR_UNAVAILABLE.value: (
        "Услуга временно недоступна."),
    UnavailableReason.VOTE_UNAVAILABLE.value: (
        "Голосование сейчас недоступно в этом чате."),
}

_ACTION_TEXT: dict[str, str] = {
    moderation.CAP_MUTE: "ограничить отправку сообщений",
    moderation.CAP_KICK: "исключить из чата с возможностью вернуться",
    moderation.CAP_BAN: "запретить вход в чат",
    moderation.CAP_DELETE_MESSAGE: "удалить сообщение",
    moderation.CAP_DELETE_NEW: "удалять новые сообщения",
}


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


def _human(seconds: int | None) -> str:
    value = int(seconds or 0)
    if value and value % 86400 == 0:
        return f"{value // 86400} ч (сут.)"
    if value and value % 3600 == 0:
        return f"{value // 3600} ч"
    if value and value % 60 == 0:
        return f"{value // 60} мин"
    return f"{value} с"


def _duration_label(seconds: int | None) -> str:
    """Compact term for a user-facing range ("30 с", "1 мин", "366 дн.")."""
    value = int(seconds or 0)
    if value and value % 86400 == 0:
        return f"{value // 86400} дн."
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
        if spec.max_duration_seconds is None:
            return "Слишком длинный срок."
        return ("Слишком длинный срок. Максимум — "
                f"{_duration_label(spec.max_duration_seconds)}.")
    return _REASON_TEXT.get(code, "Опишите действие иначе.")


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


def _price_text(offer) -> str:
    try:
        price = int(offer.price_xtr or 0)
    except (TypeError, ValueError):
        price = 0
    return "Бесплатно" if price <= 0 else f"{price} ★"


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

    # ── helpers ────────────────────────────────────────────────────────
    @property
    def _catalog(self):
        return self._service.catalog

    def _policy(self) -> votes.VotePolicy:
        return votes.vote_policy()

    async def _offer(self, *, product_key: str, user_id: int, chat_id: int,
                     duration_seconds: int | None, target: Mapping | None):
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
            offer = self._catalog.evaluate(
                product_key, context, duration_seconds=duration_seconds)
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
                       proposal_text: str, chat_id: int) -> dict:
        if product_key == ProductKey.MODERATION.value and intent is not None:
            params = intent.as_params()
        else:
            params = {"proposal": str(proposal_text or "")[:256]}
        # Полный текст предложения хранится в durable-сеансе; в замороженный
        # quote идёт короткая ссылка, чтобы не обрезать пользовательский текст.
        params["proposal_ref"] = session_id
        params["chat_id"] = int(chat_id)
        return params

    # ── addressee sources (reuse existing member/alias data) ───────────
    async def _alias_map(self, chat_id: int) -> dict[str, str]:
        """Alias map from the existing ``AliasResolver`` owner (no copy).

        The per-chat resolver (global + chat override) is the canonical layer;
        the injected ``AliasResolver``/``LiveAliasView`` is the fallback when
        the config cache is not available (e.g. isolated tests).
        """
        try:
            from services.summary_aliases import build_alias_resolver
            resolver = await build_alias_resolver(int(chat_id))
            built = _alias_records(resolver.aliases)
            if built:
                return built
        except Exception:      # noqa: BLE001 — no aliases is not an error
            logger.info("[shop-intake] alias layer unavailable | chat=%s",
                        chat_id, exc_info=True)
        mapping: Mapping | None = None
        source = self._aliases
        if isinstance(source, Mapping):
            mapping = source
        elif source is not None:
            try:
                mapping = source.aliases
            except Exception:      # noqa: BLE001
                mapping = None
        return _alias_records(mapping)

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
        return await addressees.build_roster(
            chat_id=int(chat_id), db=self._db,
            bot=getattr(self._service, "bot", None), reply=reply, text=text,
            aliases=await self._alias_map(chat_id), now_ts=int(self._now()))

    @staticmethod
    def _stored_addressee(session) -> moderation.ReplyTarget | None:
        intent = getattr(session, "intent", None)
        if not isinstance(intent, Mapping):
            return None
        return moderation.ReplyTarget.from_mapping(intent.get("addressee"))

    # ── describe / preview ─────────────────────────────────────────────
    async def describe(self, *, user_id: int, chat_id: int,
                       product_key: str, text: str,
                       reply: moderation.ReplyTarget | None = None,
                       session_id: str = "") -> IntakeOutcome:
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
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is not None and session.state == votes.SESSION_PURCHASED:
            return IntakeOutcome(STATUS_PURCHASED, session_id=session.session_id,
                                 order_id=session.order_id)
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
        proposal_text = (f"{session.proposal_text}. {body}".strip()
                         if session is not None and session.proposal_text
                         and body != session.proposal_text else body)
        if product is ProductKey.PERSONALITY_VOTE:
            return await self._describe_personality(
                user_id=user_id, chat_id=chat_id, session_id=session_id,
                proposal_text=proposal_text, product=product,
                existing=session)
        return await self._describe_moderation(
            user_id=user_id, chat_id=chat_id, session_id=session_id,
            proposal_text=proposal_text, product=product, reply=reply,
            existing=session)

    async def _describe_moderation(self, *, user_id: int, chat_id: int,
                                   session_id: str, proposal_text: str,
                                   product: ProductKey,
                                   reply: moderation.ReplyTarget | None,
                                   existing) -> IntakeOutcome:
        spec = self._catalog.get_spec(product)
        established = self._stored_addressee(existing)
        roster = await self._roster(
            chat_id=chat_id, reply=reply, text=proposal_text)
        try:
            parsed = await moderation.parse_intent(
                self._llm, proposal_text,
                reply_author=({"name": reply.name,
                               "username": reply.username}
                              if reply is not None else None),
                buyer_is_reply_author=bool(
                    reply is not None and reply.user_id == int(user_id)),
                roster=roster,
                lookup_member=lambda uid: self._lookup_member(chat_id, uid))
        except moderation.IntentError as exc:
            text = duration_bounds_text(spec, exc.reason_code)
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=text, missing=(exc.reason_code,),
                established=established)
        if parsed.needs_clarification and not parsed.capability:
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=parsed.question or _REASON_TEXT["capability_required"],
                missing=("capability",), established=established)
        # Resolve once so a target established before a clarification is kept
        # (no re-asking), while every new message can still change it.
        resolved, target_reason = moderation.resolve_target(
            parsed, reply=reply, buyer_user_id=int(user_id), roster=roster,
            established=established)
        # Keep a target across a clarification only when it is still valid or
        # when just the message reference is missing.  A failed new name must
        # not silently fall back to the previously established participant.
        keep = (resolved if not target_reason
                or target_reason == "message_required" else None)
        intent, reason, missing = moderation.build_intent(
            parsed, reply=reply, buyer_user_id=int(user_id),
            fallback_seconds=None,
            max_seconds=int(spec.max_duration_seconds or 0),
            proposal_text=proposal_text, roster=roster,
            established=established)
        if intent is None:
            question = parsed.question if parsed.needs_clarification else ""
            if reason in ("missing_parameters", "duration_required"):
                question = question or self._missing_question(missing)
            if not question:
                question = duration_bounds_text(spec, reason)
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=question, missing=missing or (reason,),
                established=keep)
        if (intent.duration_seconds is not None
                and intent.duration_seconds < spec.min_duration_seconds):
            # build_intent still knows Telegram's absolute 30 s floor, while
            # the catalog now requires 60 s for a safe permanent-vs-timed
            # outcome. Reject the unsafe band here with the configured range.
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=duration_bounds_text(spec, "duration_too_short"),
                missing=("duration",), established=keep)
        needs_restrict, needs_delete = moderation.capability_needs(
            intent.capability)
        facts = await moderation.verify_target(
            getattr(self._service, "bot", None) or _NullBot(),
            chat_id=int(chat_id), user_id=intent.target_user_id,
            needs_restrict=needs_restrict, needs_delete=needs_delete,
            buyer_user_id=int(user_id))
        if not facts.ok:
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=_REASON_TEXT.get(facts.reason,
                                          "Не удалось подтвердить участника."),
                missing=(facts.reason,))
        if facts.username and not intent.target_username:
            intent = moderation.IntentDraft(
                capability=intent.capability,
                target_user_id=intent.target_user_id,
                target_label=intent.target_label or facts.name,
                target_username=facts.username,
                target_message_id=intent.target_message_id,
                duration_seconds=intent.duration_seconds,
                cadence=intent.cadence, reason=intent.reason,
                proposal_text=intent.proposal_text,
                revision=intent.revision)
        decision = await self._decision_facts(
            chat_id=chat_id, user_id=user_id)
        return await self._preview(
            session_id=session_id, user_id=user_id, chat_id=chat_id,
            product=product, proposal_text=proposal_text,
            duration_seconds=intent.duration_seconds, intent=intent,
            decision=decision)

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

    async def _describe_personality(self, *, user_id: int, chat_id: int,
                                    session_id: str, proposal_text: str,
                                    product: ProductKey,
                                    existing) -> IntakeOutcome:
        if len(proposal_text) < 3:
            return await self._clarify(
                session_id=session_id, user_id=user_id, chat_id=chat_id,
                product=product, proposal_text=proposal_text,
                question=_REASON_TEXT["proposal_missing"],
                missing=("proposal",))
        spec = self._catalog.get_spec(product)
        duration = int(spec.default_duration_seconds or 86400)
        decision = await self._decision_facts(
            chat_id=chat_id, user_id=user_id)
        return await self._preview(
            session_id=session_id, user_id=user_id, chat_id=chat_id,
            product=product, proposal_text=proposal_text,
            duration_seconds=duration, intent=None, decision=decision)

    def _missing_question(self, missing: tuple[str, ...]) -> str:
        if "duration" in missing:
            return _REASON_TEXT["duration_required"]
        if "target" in missing:
            return _REASON_TEXT["target_required"]
        if "capability" in missing:
            return _REASON_TEXT["capability_required"]
        return "Уточните действие."

    async def _clarify(self, *, session_id: str, user_id: int, chat_id: int,
                       product: ProductKey, proposal_text: str,
                       question: str, missing: tuple[str, ...],
                       established: moderation.ReplyTarget | None = None
                       ) -> IntakeOutcome:
        now = self._now()
        stored_intent = ({"addressee": established.as_mapping()}
                         if established is not None
                         and (established.user_id is not None
                              or established.message_id is not None) else {})
        session = votes.CheckoutSession(
            session_id=session_id, user_id=int(user_id),
            chat_id=int(chat_id), product_key=product.value,
            state=votes.SESSION_COLLECTING,
            proposal_text=proposal_text, intent=stored_intent,
            missing=tuple(str(item) for item in missing),
            question=question, expires_at=now + self._policy().session_ttl_seconds,
            created_at=now, updated_at=now)
        if self._store.session(session_id) is None:
            self._store.create_session(session)
        else:
            self._store.update_session(
                session_id, state=votes.SESSION_COLLECTING,
                proposal_text=proposal_text, question=question,
                missing=missing, intent=stored_intent,
                expires_at=now + self._policy().session_ttl_seconds)
        return IntakeOutcome(STATUS_CLARIFICATION, session_id=session_id,
                             question=question, missing=missing,
                             text=question)

    async def _preview(self, *, session_id: str, user_id: int, chat_id: int,
                       product: ProductKey, proposal_text: str,
                       duration_seconds: int | None,
                       intent: moderation.IntentDraft | None,
                       decision=None) -> IntakeOutcome:
        params = self._target_params(
            product_key=product.value, session_id=session_id, intent=intent,
            proposal_text=proposal_text, chat_id=int(chat_id))
        offer, reason = await self._offer(
            product_key=product.value, user_id=int(user_id),
            chat_id=int(chat_id), duration_seconds=duration_seconds,
            target=params)
        if offer is None:
            text = _UNAVAILABLE_TEXT.get(reason, "Услуга временно недоступна.")
            return IntakeOutcome(STATUS_UNAVAILABLE, session_id=session_id,
                                 text=text, reason=reason)
        policy = self._policy()
        price_text = _price_text(offer)
        free = int(offer.price_xtr or 0) <= 0
        owner_mode = bool(
            policy.microgroup_owner_confirmation and decision is not None
            and decision.microgroup and decision.owner_known)
        effective_quorum, quorum_source = votes.resolve_quorum(
            policy.quorum,
            (decision.eligible_voters if decision is not None else None),
            adaptive=policy.adaptive_quorum)
        if intent is not None:
            who = moderation.target_label(intent)
            action = _ACTION_TEXT.get(intent.capability,
                                     "модерационное действие")
            if owner_mode:
                text = moderation.build_owner_confirmation_text(
                    intent, price_text=price_text, free=free,
                    initiator_is_owner=bool(decision.initiator_is_owner))
            else:
                lines = [
                    "Предложение на голосование",
                    f"Действие: {action}.",
                    f"Участник: {who}.",
                ]
                if intent.duration_seconds:
                    lines.append(
                        f"Срок действия: {_human(intent.duration_seconds)}.")
                if intent.capability == moderation.CAP_DELETE_NEW:
                    every = ("каждое" if intent.cadence <= 1
                             else f"каждое {intent.cadence}-е")
                    lines.append(f"Удалять: {every} новое сообщение.")
                lines.append(f"Стоимость: {price_text}.")
                lines.append(
                    "Условия: оплата не списывалась; возврат Stars не "
                    "требуется." if free else
                    "Условия: действие будет выполнено только при "
                    "положительном результате голосования; при отклонении "
                    "применяется возврат оплаты.")
                lines.append(self._decision_line(
                    effective_quorum, quorum_source,
                    (decision.eligible_voters
                     if decision is not None else None),
                    int(policy.poll_seconds)))
                text = "\n".join(lines)
        else:
            if owner_mode:
                text = moderation.build_personality_owner_confirmation_text(
                    proposal_text=proposal_text,
                    duration_seconds=duration_seconds, price_text=price_text,
                    free=free,
                    initiator_is_owner=bool(decision.initiator_is_owner))
            else:
                lines = [
                    "Предложение новой личности",
                    f"Личность: {proposal_text}",
                    "Область: этот чат.",
                    f"Срок роли: {_human(duration_seconds)}.",
                    f"Стоимость: {price_text}.",
                ]
                lines.append(
                    "Оплата не списывалась: возврат Stars не требуется."
                    if free else
                    "Если голосование не пройдёт, оплата не возвращается "
                    "по условиям товара.")
                lines.append(self._decision_line(
                    effective_quorum, quorum_source,
                    (decision.eligible_voters
                     if decision is not None else None),
                    int(policy.poll_seconds)))
                text = "\n".join(lines)
        confirm_label = ("Подтвердить действие" if owner_mode
                         else "Подтвердить и оплатить")
        edit_label = "Изменить" if owner_mode else "Изменить действие"
        preview = {
            "action": (_ACTION_TEXT.get(intent.capability, "")
                       if intent is not None else "новая личность"),
            "target": (moderation.target_label(intent)
                       if intent is not None else "этот чат"),
            "duration_seconds": duration_seconds,
            "price_xtr": int(offer.price_xtr or 0),
            "price_text": price_text,
            "free": bool(free),
            "conditions": text,
            "buttons": [
                {"id": "confirm", "label": confirm_label},
                {"id": "edit", "label": edit_label},
                {"id": "cancel", "label": "Отмена"},
            ],
            "intent": dict(intent.as_intent()) if intent is not None else {},
            "decision_mode": (votes.DECISION_OWNER_CONFIRMATION
                              if owner_mode else votes.DECISION_POLL),
            "initiator_is_owner": bool(
                decision is not None and decision.initiator_is_owner),
            "owner_user_id": (int(decision.owner_user_id)
                              if decision is not None
                              and decision.owner_user_id is not None else None),
            "participant_count": (int(decision.participant_count)
                                  if decision is not None
                                  and decision.participant_count is not None
                                  else None),
            "eligible_voters": (int(decision.eligible_voters)
                                if decision is not None
                                and decision.eligible_voters is not None
                                else None),
            "configured_quorum": int(policy.quorum),
            "quorum": int(effective_quorum),
            "quorum_source": quorum_source,
            "poll_seconds": int(policy.poll_seconds),
        }
        now = self._now()
        stored_intent = dict(intent.as_intent()) if intent is not None else {}
        stored_intent["params"] = params
        if intent is not None and (intent.target_user_id is not None
                                   or intent.target_message_id is not None):
            stored_intent["addressee"] = moderation.ReplyTarget(
                user_id=intent.target_user_id,
                username=intent.target_username,
                name=intent.target_label,
                message_id=intent.target_message_id,
            ).as_mapping()
        if self._store.session(session_id) is None:
            self._store.create_session(votes.CheckoutSession(
                session_id=session_id, user_id=int(user_id),
                chat_id=int(chat_id), product_key=product.value,
                state=votes.SESSION_PREVIEW,
                proposal_text=proposal_text, intent=stored_intent,
                preview=preview, question="", order_id="",
                expires_at=now + policy.session_ttl_seconds,
                created_at=now, updated_at=now))
        else:
            self._store.update_session(
                session_id, state=votes.SESSION_PREVIEW,
                proposal_text=proposal_text, intent=stored_intent,
                missing=(), preview=preview, question="",
                expires_at=now + policy.session_ttl_seconds,
                revision=(self._store.session(session_id).revision + 1
                          if self._store.session(session_id) else 1))
        return IntakeOutcome(STATUS_PREVIEW, session_id=session_id,
                             text=text, preview=preview)

    @staticmethod
    def _decision_line(effective_quorum: int, quorum_source: str,
                       eligible_voters: int | None,
                       poll_seconds: int) -> str:
        if eligible_voters is None:
            quorum = (f"кворум {int(effective_quorum)} действительных "
                      "голосов")
        else:
            quorum = (f"кворум {int(effective_quorum)} из "
                      f"{int(eligible_voters)} участников с правом голоса")
        source = (" (настроенный)" if quorum_source == "configured" else "")
        return (f"Решение: голосование, {quorum}{source}, строгое "
                f"большинство «За»; длительность голосования "
                f"{_human(poll_seconds)}.")

    # ── confirm / cancel ───────────────────────────────────────────────
    async def confirm(self, *, user_id: int, chat_id: int,
                      session_id: str) -> IntakeOutcome:
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is None:
            return IntakeOutcome(STATUS_NOT_OWNER, session_id=session_id,
                                 text="Сеанс не найден.")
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
            if self._now() - int(session.updated_at) <= PURCHASE_CLAIM_SECONDS:
                return IntakeOutcome(
                    STATUS_ERROR, session_id=session_id,
                    text="Подтверждение уже обрабатывается.")
            # Зависший pre-claim (сбой между CAS и созданием заказа) можно
            # безопасно вернуть в preview: заказ не создавался.
            self._store.update_session(
                session_id, state=votes.SESSION_PREVIEW,
                expected_state=votes.SESSION_PURCHASING)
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
        if int(session.expires_at) <= self._now():
            self._store.update_session(
                session_id, state=votes.SESSION_EXPIRED,
                expected_state=votes.SESSION_PREVIEW)
            return IntakeOutcome(STATUS_EXPIRED, session_id=session_id,
                                 text="Предложение устарело. Опишите действие "
                                      "заново.")
        stored = dict(session.intent or {})
        params = stored.get("params")
        if not isinstance(params, dict) or not params:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Предложение повреждено. Опишите "
                                      "действие заново.")
        product = ProductKey(session.product_key)
        spec = self._catalog.get_spec(product)
        duration = stored.get("duration_seconds")
        try:
            duration = int(duration) if duration is not None else None
        except (TypeError, ValueError):
            duration = None
        if product is ProductKey.PERSONALITY_VOTE and duration is None:
            duration = int(spec.default_duration_seconds or 86400)
        # Повторная проверка доступности/цены непосредственно перед оплатой.
        offer, reason = await self._offer(
            product_key=product.value, user_id=int(user_id),
            chat_id=int(chat_id), duration_seconds=duration, target=params)
        if offer is None:
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text=_UNAVAILABLE_TEXT.get(reason,
                                           "Услуга временно недоступна."),
                reason=reason)
        if product is ProductKey.MODERATION:
            # The target was verified at preview; verify again right before
            # payment so a member who left or changed rights cannot be hit.
            try:
                frozen = moderation.validate_frozen_intent(stored)
            except moderation.IntentError:
                return IntakeOutcome(
                    STATUS_ERROR, session_id=session_id,
                    text="Предложение повреждено. Опишите действие заново.")
            needs_restrict, needs_delete = moderation.capability_needs(
                frozen.capability)
            facts = await moderation.verify_target(
                getattr(self._service, "bot", None) or _NullBot(),
                chat_id=int(chat_id), user_id=frozen.target_user_id,
                needs_restrict=needs_restrict, needs_delete=needs_delete,
                buyer_user_id=int(user_id))
            if not facts.ok:
                return IntakeOutcome(
                    STATUS_CLARIFICATION, session_id=session_id,
                    text=_REASON_TEXT.get(facts.reason,
                                          "Не удалось подтвердить участника."),
                    question=_REASON_TEXT.get(
                        facts.reason, "Не удалось подтвердить участника."),
                    missing=(facts.reason,))
        preview_price = (session.preview or {}).get("price_xtr")
        if preview_price is not None and int(offer.price_xtr or 0) != int(
                preview_price):
            # Цена изменилась между предпросмотром и подтверждением: не
            # списывать другую сумму без нового предпросмотра.
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text="Цена изменилась. Обновите предпросмотр и подтвердите "
                     "заново — звёзды не списаны.",
                reason="price_changed")
        # Атомарный pre-claim: только один конкурентный confirm создаёт заказ.
        if not self._store.update_session(
                session_id, state=votes.SESSION_PURCHASING,
                expected_state=votes.SESSION_PREVIEW):
            fresh = self._store.session(session_id)
            if fresh is not None and fresh.state == votes.SESSION_PURCHASED:
                return IntakeOutcome(
                    STATUS_PURCHASED, session_id=session_id,
                    order_id=fresh.order_id, text="Заказ уже создан.")
            return IntakeOutcome(
                STATUS_ERROR, session_id=session_id,
                text="Подтверждение уже обрабатывается.")
        try:
            result = await self._service.start_purchase(
                product, user_id=int(user_id), chat_id=int(chat_id),
                duration_seconds=duration, target=params)
        except Exception as exc:      # noqa: BLE001 — честный отказ без кодов
            logger.info("[shop-intake] purchase rejected | product=%s | %s",
                        product.value, exc.__class__.__name__)
            self._store.update_session(
                session_id, state=votes.SESSION_PREVIEW,
                expected_state=votes.SESSION_PURCHASING)
            return IntakeOutcome(
                STATUS_UNAVAILABLE, session_id=session_id,
                text="Не удалось создать покупку. Звёзды не списаны.",
                reason=exc.__class__.__name__)
        order = result.order
        self._store.update_session(
            session_id, state=votes.SESSION_PURCHASED,
            order_id=order.order_id, expected_state=votes.SESSION_PURCHASING)
        if result.requires_stars:
            return IntakeOutcome(
                STATUS_PURCHASED, session_id=session_id,
                order_id=order.order_id, invoice_sent=True,
                text="Ожидаю оплату. Счёт отправлен в чат.")
        preview = dict(session.preview or {})
        owner_mode = (str(preview.get("decision_mode") or "")
                      == votes.DECISION_OWNER_CONFIRMATION)
        if owner_mode and not preview.get("initiator_is_owner"):
            text = ("Заказ создан. Ожидаю подтверждения владельца группы.")
        elif owner_mode:
            text = "Подтверждено. Выполняю действие."
        else:
            text = "Бесплатный запуск подтверждён. Публикую голосование."
        return IntakeOutcome(
            STATUS_PURCHASED, session_id=session_id, order_id=order.order_id,
            free_authorized=True, text=text)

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
        if not self._store.update_session(
                session_id, state=votes.SESSION_COLLECTING,
                expected_state=votes.SESSION_PREVIEW):
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Не удалось изменить. Обновите экран.")
        return IntakeOutcome(STATUS_CLARIFICATION, session_id=session_id,
                             question="Опишите действие заново одним "
                                      "сообщением.")

    async def cancel(self, *, user_id: int, chat_id: int,
                     session_id: str) -> IntakeOutcome:
        session = self._load_session(session_id, user_id=user_id,
                                     chat_id=chat_id)
        if session is None:
            return IntakeOutcome(STATUS_NOT_OWNER, session_id=session_id,
                                 text="Сеанс не найден.")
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
        updated = self._store.update_session(
            session_id, state=votes.SESSION_CANCELLED,
            expected_state=session.state)
        if not updated:
            return IntakeOutcome(STATUS_ERROR, session_id=session_id,
                                 text="Не удалось отменить. Обновите экран.")
        return IntakeOutcome(STATUS_CANCELLED, session_id=session_id,
                             text="Отменено. Звёзды не списаны.")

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
        return IntakeOutcome(
            session.state, session_id=session.session_id,
            text=str(session.preview.get("conditions")
                     if session.state == votes.SESSION_PREVIEW
                     else session.question),
            question=session.question,
            preview=dict(session.preview or {}),
            missing=tuple(session.missing or ()))

    async def continue_reply(self, *, chat_id: int, prompt_message_id: int,
                             user_id: int, text: str,
                             reply: moderation.ReplyTarget | None = None
                             ) -> IntakeOutcome | None:
        """Продолжить сеанс ответом на уточняющий вопрос бота."""
        session = self._store.session_by_prompt(int(chat_id),
                                                int(prompt_message_id))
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
            session_id=session.session_id)

    def set_prompt_message(self, session_id: str, message_id: int) -> None:
        self._store.update_session(session_id,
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
        return "Бесплатный запуск подтверждён."
    if status is OrderStatus.EXECUTING:
        return "Идёт голосование."
    if status is OrderStatus.DELIVERED:
        return "Выполнено."
    if status is OrderStatus.CANCELLED:
        return "Отменено."
    if status is OrderStatus.REFUNDED:
        return "Звёзды возвращены."
    if status is OrderStatus.FAILED:
        return "Не получилось. Звёзды не списаны."
    return "Проверяю состояние."


class _NullBot:
    """Заглушка для случая, когда сервис не передал bot (preview без прав)."""

    async def get_chat(self, **_kwargs):
        raise RuntimeError("bot_unavailable")

    async def get_chat_member(self, **_kwargs):
        raise RuntimeError("bot_unavailable")


__all__ = [
    "INTAKE_PRODUCTS", "IntakeOutcome", "ShopModerationIntake",
    "STATUS_CANCELLED", "STATUS_CLARIFICATION", "STATUS_ERROR",
    "STATUS_EXPIRED", "STATUS_NOT_OWNER", "STATUS_PREVIEW",
    "STATUS_PURCHASED", "STATUS_UNAVAILABLE",
]
