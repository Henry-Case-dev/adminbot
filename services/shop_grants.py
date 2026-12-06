"""EPIC-SHOP-01 — мост магазина к durable grants/managed actions.

Здесь нет собственной авторизации: admin-free и платные директивы проходят
через ``services.action_grants`` (кандидат v52) и его проверку ACL. Если
grants-модуль недоступен, порт честно возвращает отказ — магазин не обходит
авторизацию и не выдаёт managed-эффект без grant.

Capability-метаданные магазина регистрируются лениво, только при создании
production-порта (bot wiring), чтобы не менять глобальный реестр в тестах
других подсистем.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping, Protocol

from services import capability_registry as caps
from services import shop_catalog
from services import shop_votes as votes

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConsumeOutcome:
    """R17-safe результат ``consume_for_action`` (без текста исключений)."""

    ok: bool
    reason_code: str = ""
    already_consumed: bool = False
    uses_count: int = 0

# directive -> (capability_id, grant auth class)
SHOP_DIRECTIVE_CAPABILITIES: dict[shop_catalog.Directive, tuple[str, str]] = {
    shop_catalog.Directive.CORE_OVERRIDE: ("shop_core_override", "paid_directive"),
    shop_catalog.Directive.BEHAVIOR: ("shop_behavior", "paid_directive"),
    shop_catalog.Directive.TASK_ACTION: ("shop_task_action", "paid_directive"),
    shop_catalog.Directive.MODERATION_ACTION: ("shop_moderation_action", "moderation"),
    shop_catalog.Directive.VOTE_PUBLISH: ("shop_vote_publish", "moderation"),
    shop_catalog.Directive.AVATAR_REPLACE: ("shop_avatar_replace",
                                            "identity_change"),
    # IMAGE-STARS-CREDITS-20261107: оплаченная генерация изображения — обычная
    # paid-directive, а не модерация/external_send; typed params не требуются.
    shop_catalog.Directive.IMAGE_GENERATE: ("shop_image_generate",
                                            "paid_directive"),
}

# Mirror of ``services.action_grants.SENSITIVE_SCOPE_KINDS`` for this branch,
# where the grants candidate (v52) is merged separately. The union test fails
# if these drift: sensitive kinds must carry typed, non-empty scope params.
SENSITIVE_GRANT_AUTH_CLASSES = frozenset({"moderation", "external_send"})

SHOP_CAPABILITY_METADATA: dict[str, dict] = {
    cap: {"output_types": ("text",), "effect": caps.EFFECT_CREATE,
          "idempotent": False, "retryable": False, "auth_class": grant_class}
    for cap, grant_class in SHOP_DIRECTIVE_CAPABILITIES.values()
}

# Image generation returns a media artifact; the handler is idempotent by
# ``action_key`` (replayed job never generates/delivers a second image).
SHOP_CAPABILITY_METADATA["shop_image_generate"] = {
    "output_types": ("media", "artifact"),
    "effect": caps.EFFECT_CREATE,
    "idempotent": True,
    "retryable": False,
    "auth_class": "paid_directive",
}


class GrantPort(Protocol):
    async def is_global_admin(self, user_id: int,
                              chat_id: int | None) -> bool: ...

    async def issue_for_order(self, order) -> str | None: ...

    async def register_managed_action(self, action_ref: str, grant_id: str,
                                      scope_key: str) -> bool: ...

    async def managed_action_gate(self, action_ref: str,
                                  scope_key: str) -> tuple[bool, str]: ...

    async def consume_for_action(self, grant_id: str,
                                 action_key: str) -> ConsumeOutcome: ...


def install_shop_capabilities() -> None:
    """Регистрирует shop-capabilities, не перетирая существующие записи."""
    for capability, meta in SHOP_CAPABILITY_METADATA.items():
        caps.CAPABILITY_METADATA.setdefault(capability, dict(meta))


def _directives_for(order) -> tuple[shop_catalog.Directive, ...]:
    """Frozen directives of the order (fallback: the product specification)."""
    quote = order.quote
    if quote is None:
        return ()
    directives = tuple(quote.directives or ())
    if directives:
        return directives
    spec = shop_catalog.PRODUCT_SPECS.get(quote.product_key)
    return tuple(spec.allowed_directives) if spec is not None else ()


def _requires_vote(order) -> bool:
    """True when the paid action is decided by a native vote before execution."""
    quote = order.quote
    if quote is None:
        return False
    spec = shop_catalog.PRODUCT_SPECS.get(quote.product_key)
    return bool(spec is not None and spec.requires_vote)


def _capabilities_for(order) -> tuple[str, ...]:
    quote = order.quote
    if quote is None:
        return ()
    directives = _directives_for(order)
    capabilities = []
    for directive in directives:
        mapping = SHOP_DIRECTIVE_CAPABILITIES.get(directive)
        if mapping:
            capabilities.append(mapping[0])
    # EPIC-LIVING-PERSONALITY §6.2: personality and task are durable managed
    # directives.  The same already-issued ``paid_directive`` grant must carry
    # the engine's authority capability; otherwise ``create_directive`` would
    # reject the order after money moved.  No second grant/class is created.
    if quote.product_key in (shop_catalog.ProductKey.PERSONALITY,
                             shop_catalog.ProductKey.TASK):
        capabilities.append("managed_directive")
    # POLICY-DEFAULT-DENY F1: both products may carry a direct ``behavior``
    # step — PERSONALITY through its BEHAVIOR directive, TASK because the task
    # planner explicitly offers ``behavior``. The engine requires the explicit
    # ``managed_behavior`` authority, and the grant is issued before the typed
    # plan exists, so it must cover the effect up front. ``shop_behavior``
    # remains the product-layer directive name for the same paid_directive
    # class; this is the single engine id used by ``create_directive``.
    if quote.product_key in (shop_catalog.ProductKey.PERSONALITY,
                             shop_catalog.ProductKey.TASK):
        capabilities.append(caps.MANAGED_BEHAVIOR_CAPABILITY)
    return tuple(sorted(set(capabilities)))


def _auth_class_for(order) -> str:
    quote = order.quote
    if quote is None:
        return ""
    directives = _directives_for(order)
    classes = {SHOP_DIRECTIVE_CAPABILITIES[d][1] for d in directives
               if d in SHOP_DIRECTIVE_CAPABILITIES}
    # Один grant имеет один auth class; продукты магазина не смешивают классы.
    if len(classes) == 1:
        return classes.pop()
    return ""


class ActionGrantsPort:
    """Production-порт: action_grants + existing ACL (global admin only)."""

    def __init__(self, db):
        install_shop_capabilities()
        self._db = db
        try:
            from services import action_grants
            self._grants = action_grants
        except Exception:      # pragma: no cover - candidate not merged
            self._grants = None

    @property
    def available(self) -> bool:
        return self._grants is not None

    async def authorize_effect(self, *, ctx, capability: str = "",
                               target=None, operation_key: str = "",
                               basis: str = "", now=None):
        """Делегировать единому ``effect_authority`` guard'у на этом же db.

        Порт не создаёт второй ACL: он передаёт durable grant/store этого
        заказа и возвращает типизированное решение. Сбой импорта/guard —
        fail-closed решение, а не allow.
        """
        try:
            from services import effect_authority
            return await effect_authority.require_effect_authority(
                ctx=ctx, capability=capability, target=target,
                operation_key=operation_key, basis=basis,
                db=self._db, now=now)
        except Exception:      # pragma: no cover - defensive fail closed
            logger.warning("[shop] effect authority unavailable; deny")
            from services import effect_authority
            return effect_authority.EffectAuthorityDecision(
                allowed=False,
                reason_code=effect_authority.REASON_STORE_UNAVAILABLE)


    async def is_global_admin(self, user_id: int,
                              chat_id: int | None) -> bool:
        try:
            # Owner-free privilege is the existing trusted bot identity:
            # ADMIN_USER_ID or the same global-admin role canon used by
            # ``roles.access_for``. It includes the R6 ADMIN_USER_ID fallback
            # that plain access_for does not, so the owner is recognized even
            # when the role cache is cold. ``access_for`` remains the source
            # for a real global-admin role and fails closed on ACL errors.
            from services import chat_access
            from services.roles import access_for
            if chat_access.is_admin(int(user_id)):
                return True
            actor = await access_for(int(user_id), chat_id)
            return bool(getattr(actor, "is_global_admin", False))
        except Exception:      # noqa: BLE001 — ACL unavailable means deny
            logger.warning("[shop] admin check unavailable; fail closed")
            return False

    async def issue_for_order(self, order) -> str | None:
        if self._grants is None:
            logger.warning("[shop] grants unavailable; managed effect denied")
            return None
        quote = order.quote
        if quote is None:
            return None
        capabilities = _capabilities_for(order)
        auth_class = _auth_class_for(order)
        if not capabilities or not auth_class:
            return None
        terms = quote.terms if isinstance(quote.terms, Mapping) else {}
        spec = shop_catalog.PRODUCT_SPECS.get(order.product_key)
        params = terms.get("params") if isinstance(terms.get("params"), Mapping) \
            else {}
        action_key = (shop_catalog.moderation_action_key(params)
                      if order.product_key is shop_catalog.ProductKey.MODERATION
                      else None)
        indefinite_without_action = (
            order.product_key is shop_catalog.ProductKey.MODERATION
            and action_key is None)
        if terms.get("indefinite") and (
                indefinite_without_action
                or not shop_catalog.action_supports_indefinite(
                    spec, action_key)):
            # A stale or crafted indefinite quote must never mint a no-expiry
            # grant. An indefinite moderation term needs a concrete executable
            # action; params without capability/action_key fail closed.
            logger.warning("[shop] indefinite grant refused | order=%s",
                           order.order_id)
            return None
        if (order.product_key is shop_catalog.ProductKey.PERSONALITY
                and not quote.duration_seconds):
            # A temporary personality always requires a finite positive term.
            logger.warning("[shop] personality grant without finite term "
                           "refused | order=%s", order.order_id)
            return None
        scope: dict = ({"global": True}
                       if quote.scope is shop_catalog.ProductScope.GLOBAL
                       else {})
        if auth_class in SENSITIVE_GRANT_AUTH_CLASSES:
            # Grants contract: moderation/external_send require non-empty
            # typed params; an empty scope must never authorize a target.
            params = quote.terms.get("params") if quote.terms else None
            if not isinstance(params, dict) or not params:
                logger.warning("[shop] sensitive grant without typed params | "
                               "order=%s | kind=%s", order.order_id, auth_class)
                return None
            scope["params"] = dict(params)
        expires_at = None
        if quote.duration_seconds:
            # v0.6 §2.2/§4.1 п.7: the paid term starts at CONFIRMED activation
            # (payment/authorization recorded on the order), never at the
            # frozen quote/invoice time.  A late invoice therefore does not
            # shorten or void the purchased term.
            activated_at = getattr(order, "updated_at", None)
            if not isinstance(activated_at, datetime):
                activated_at = datetime.now(timezone.utc)
            if activated_at.tzinfo is None:
                activated_at = activated_at.replace(tzinfo=timezone.utc)
            lifetime = int(quote.duration_seconds)
            if _requires_vote(order):
                # The action is decided by a native poll that can run for the
                # whole paid duration, so a duration-only expiry makes the
                # grant expire before finalization (paid action refunded).
                # Authorization must cover the poll and the bounded retry
                # window; the paid term itself is unchanged.  A frozen v60
                # snapshot's poll duration wins over the legacy setting.
                poll_seconds = None
                snapshot = (quote.terms or {}).get("vote_policy_snapshot") \
                    if isinstance(quote.terms, Mapping) else None
                if isinstance(snapshot, Mapping):
                    from services import shop_vote_conditions as conditions
                    poll_seconds = conditions.limits_from_policy(
                        snapshot).get("poll_seconds")
                if not isinstance(poll_seconds, int) or poll_seconds <= 0:
                    poll_seconds = votes.vote_policy().poll_seconds
                lifetime = votes.vote_grant_term_seconds(
                    lifetime, poll_seconds=int(poll_seconds))
            expires_at = activated_at.timestamp() + lifetime
        common = dict(
            kind=auth_class,
            capabilities=capabilities,
            scope=scope,
            order_id=order.order_id,
            revision=quote.revision,
            expires_at=expires_at,
            reason="shop_order",
            idempotency_key=f"shop-order:{order.order_id}:r{quote.revision}",
        )
        try:
            if quote.authorization_source is shop_catalog.AuthorizationSource.ADMIN_BYPASS:
                verified = await self.is_global_admin(
                    order.buyer_user_id, order.chat_id)
                if not verified:
                    return None
                result = await self._grants.issue_admin_free_grant(
                    self._db, admin_user_id=order.buyer_user_id,
                    chat_id=order.chat_id, admin_verified=True, **common)
            elif quote.authorization_source is shop_catalog.AuthorizationSource.ZERO_PRICE:
                result = await self._grants.issue_grant(
                    self._db, owner_user_id=order.buyer_user_id,
                    chat_id=order.chat_id,
                    source_kind=self._grants.SOURCE_ZERO_PRICE,
                    authorization_source="zero_price", **common)
            else:
                result = await self._grants.issue_grant(
                    self._db, owner_user_id=order.buyer_user_id,
                    chat_id=order.chat_id,
                    source_kind=self._grants.SOURCE_STARS_ORDER,
                    authorization_source="stars", **common)
        except Exception:      # noqa: BLE001 — issuance failure = deny
            logger.warning("[shop] grant issue failed | order=%s",
                           order.order_id, exc_info=True)
            return None
        if not result or not getattr(result, "issued", False) or result.grant is None:
            logger.info("[shop] grant not issued | order=%s | reason=%s",
                        order.order_id,
                        getattr(result, "reason_code", "unknown"))
            return None
        logger.info("[shop] grant bound | order=%s | grant=%s | kind=%s",
                    order.order_id, result.grant.grant_id, auth_class)
        return result.grant.grant_id

    async def register_managed_action(self, action_ref: str, grant_id: str,
                                      scope_key: str) -> bool:
        if self._grants is None:
            return False
        try:
            return await self._grants.register_managed_action(
                self._db, action_ref=action_ref, grant_id=grant_id,
                scope_key=scope_key)
        except Exception:      # pragma: no cover - fail closed
            logger.warning("[shop] managed action register failed | action=%s",
                           action_ref, exc_info=True)
            return False

    async def managed_action_gate(self, action_ref: str,
                                  scope_key: str) -> tuple[bool, str]:
        if self._grants is None:
            return False, "grants_unavailable"
        return await self._grants.managed_action_gate(
            self._db, action_ref=action_ref, scope_key=scope_key)

    async def consume_for_action(self, grant_id: str,
                                 action_key: str) -> ConsumeOutcome:
        """Idempotent consumption on the DatabaseService path.

        Never opens a raw connection: the grants module receives the same
        ``DatabaseService`` used by issuance and managed-action registration.
        """
        if self._grants is None:
            return ConsumeOutcome(False, "grants_unavailable")
        try:
            result = await self._grants.consume_for_action(
                self._db, grant_id, action_key)
        except Exception:      # noqa: BLE001 — consumption failure = deny
            logger.warning("[shop] grant consume failed | grant=%s",
                           grant_id, exc_info=True)
            return ConsumeOutcome(False, "consume_failed")
        return ConsumeOutcome(
            bool(getattr(result, "ok", False)),
            str(getattr(result, "reason_code", "") or ""),
            bool(getattr(result, "already_consumed", False)),
            int(getattr(result, "uses_count", 0) or 0))


__all__ = [
    "ActionGrantsPort",
    "ConsumeOutcome",
    "GrantPort",
    "SENSITIVE_GRANT_AUTH_CLASSES",
    "SHOP_CAPABILITY_METADATA",
    "SHOP_DIRECTIVE_CAPABILITIES",
    "install_shop_capabilities",
]


def authority_target_for_order(order, *, vote_id: str | None = None,
                               extra: Mapping | None = None) -> dict:
    """Собрать target для ``AuthorityContext`` из замороженного заказа."""
    quote = getattr(order, "quote", None)
    target: dict = {}
    if quote is not None and isinstance(quote.terms, Mapping):
        params = quote.terms.get("params")
        if isinstance(params, Mapping):
            target.update(dict(params))
    target["order_id"] = str(getattr(order, "order_id", "") or "")
    target["order_version"] = int(getattr(order, "version", 0) or 0)
    target["chat_id"] = getattr(order, "chat_id", None)
    if quote is not None:
        target["plan_version"] = int(getattr(quote, "revision", 0) or 0)
        target["amount_xtr"] = int(
            getattr(quote, "actual_price_xtr", 0) or 0)
        target["currency"] = str(getattr(quote, "currency", "") or "")
        if bool(getattr(quote, "indefinite", False)):
            target["indefinite"] = True
        quote_id = str(getattr(quote, "quote_id", "") or "")
        if quote_id:
            target["quote_id"] = quote_id
    charge_id = getattr(order, "payment_charge_id", None)
    if charge_id:
        target["payment_charge_id"] = str(charge_id)
    if vote_id:
        target["vote_id"] = str(vote_id)
    if extra:
        target.update(dict(extra))
    return target
