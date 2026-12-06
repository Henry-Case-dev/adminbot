"""EFFECT-AUTHORITY-01 — единая fail-closed граница защищённого эффекта.

Один модуль отвечает на вопрос «имеет ли этот конкретный серверный вызов
право произвести этот конкретный эффект сейчас» и не создаёт второго
ACL/политики/исполнителя. Источник полномочия — существующий durable
``services.action_grants`` (grant + generation + scope), stop-состояние —
``action_control_state``, классы capability — ``capability_registry`` и
закрытая таблица ``action_policy``.

Контракт (R3/§4.2 obligations-contract-2026-12-05):

* ``AuthorityContext`` — замороженный серверный контекст: obligation, grant,
  generation, scope, capability, target, operation, actor, basis. Модельные
  аргументы его не создают и не меняют.
* ``require_effect_authority`` — единственное решение. Обычная болтовня и
  свободные capability без capability-маркера остаются default-allow;
  защищённый класс без контекста/с несовпавшим actor/chat/capability/target/
  order/payment/plan/generation/stop — отказ с машинным кодом.
* ``authority_readiness``/``require_effect_authority`` — read-only проверка
  для UI/диагностики и pre-dispatch слоёв: не резервирует, не расходует и не
  меняет grant.
* ``consume_effect_authority`` — фактическая граница эффекта: та же проверка
  плюс атомарный расход одного operation key в существующем
  ``action_grant_usages``. Повтор/параллельный replay того же ключа
  отклоняется, поэтому второй внешний эффект не выполняется.

Границы (осознанно):

* DDL=0: переиспользуются ``action_grants``/``action_grant_usages``/
  ``action_control_state``; журнал эффектов и logical_run_key принадлежат
  DURABLE-срезу v62, этот модуль их не объявляет.
* Семантика — код: проверяются только формальные привязки (id, класс,
  scope, typed params, revision, expiry, stop, source/basis). Здесь нет
  словарей фраз, эвристик намерения или глобального anti-abuse.
* ``AuthorityContext`` не является полномочием сам по себе: без активного
  grant, совпавшего с контекстом, решение — deny.
* Read-only guard не «расходуется»: терминальные состояния (consumed/revoked/
  expired) и смена generation отвергаются здесь. Фактический эффект обязан
  вызвать ``consume_effect_authority``; дедуп operation key живёт в
  существующем ``action_grant_usages``, а кросс-эффектная уникальность
  logical run key остаётся журналом DURABLE-среза. Второго журнала нет.
"""
from __future__ import annotations

import dataclasses
import json
import logging
import time
from types import MappingProxyType
from typing import Any, Mapping

from services import capability_registry as _caps

logger = logging.getLogger(__name__)

# ── basis: чем подтверждён эффект (не текст, машинный код) ─────────────────
BASIS_VOTE = "vote"
BASIS_OWNER = "owner_confirmation"
BASIS_ADMIN = "admin"
BASIS_SYSTEM = "system"
BASIS_VALUES = frozenset({BASIS_VOTE, BASIS_OWNER, BASIS_ADMIN, BASIS_SYSTEM})

# ── reason codes (R17-safe: только коды) ───────────────────────────────────
REASON_AUTHORITY_REQUIRED = "effect_authority_required"
REASON_AUTHORITY_INVALID = "effect_authority_invalid"
REASON_STORE_UNAVAILABLE = "effect_authority_store_unavailable"
REASON_GRANT_REQUIRED = "effect_authority_grant_required"
REASON_GRANT_NOT_FOUND = "effect_authority_grant_not_found"
REASON_GRANT_INACTIVE = "effect_authority_grant_inactive"
REASON_GRANT_EXPIRED = "effect_authority_grant_expired"
REASON_REPLAYED = "effect_authority_replayed"
REASON_STALE_GENERATION = "effect_authority_stale_generation"
REASON_ACTOR_MISMATCH = "effect_authority_actor_mismatch"
REASON_CHAT_MISMATCH = "effect_authority_chat_mismatch"
REASON_CAPABILITY_MISMATCH = "effect_authority_capability_mismatch"
REASON_CLASS_MISMATCH = "effect_authority_class_mismatch"
REASON_TARGET_MISMATCH = "effect_authority_target_mismatch"
REASON_OPERATION_MISMATCH = "effect_authority_operation_mismatch"
REASON_ORDER_MISMATCH = "effect_authority_order_mismatch"
REASON_PAYMENT_MISMATCH = "effect_authority_payment_mismatch"
REASON_REPLANNED = "effect_authority_replanned"
REASON_DURATION_EXCEEDED = "effect_authority_duration_exceeded"
REASON_EFFECT_MISMATCH = "effect_authority_effect_mismatch"
REASON_STOPPED = "effect_authority_stopped"
REASON_BASIS_INVALID = "effect_authority_basis_invalid"
REASON_BASIS_MISMATCH = "effect_authority_basis_mismatch"
REASON_ADMIN_REQUIRED = "effect_authority_admin_required"
REASON_UNKNOWN_CAPABILITY = "unknown_capability"
REASON_OPERATION_REQUIRED = "effect_authority_operation_required"
REASON_VOTE_MISMATCH = "effect_authority_vote_mismatch"
REASON_OBLIGATION_MISMATCH = "effect_authority_obligation_mismatch"

#: Basis → разрешённые durable-источники. Source_kind/authorization_source
#: пишет только серверный путь выдачи; контекст не может их подменить.
_PAID_SOURCES = frozenset({
    "stars_order", "zero_price", "admin_free", "manual_admin"})
_ADMIN_SOURCES = frozenset({"admin_free", "manual_admin"})


@dataclasses.dataclass(frozen=True)
class AuthorityContext:
    """Замороженный серверный контекст одного защищённого эффекта.

    ``target`` копируется в неизменяемое представление; значения не логируются
    и не сериализуются в модель. ``grant_generation`` — fencing-токен из
    durable grant на момент сборки контекста; стale-значение отвергается.
    """

    obligation_id: str
    grant_id: str
    grant_generation: int
    scope_key: str
    capability: str
    target: Mapping[str, Any]
    operation_key: str
    actor_user_id: int | None
    basis: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "obligation_id",
                           _clean(self.obligation_id))
        object.__setattr__(self, "grant_id", _clean(self.grant_id))
        object.__setattr__(self, "scope_key", _clean(self.scope_key))
        object.__setattr__(self, "capability", _clean(self.capability))
        object.__setattr__(self, "operation_key",
                           _clean(self.operation_key))
        object.__setattr__(self, "basis", _clean(self.basis))
        try:
            generation = int(self.grant_generation)
        except (TypeError, ValueError):
            generation = -1
        object.__setattr__(self, "grant_generation", generation)
        actor = self.actor_user_id
        if isinstance(actor, bool):
            actor = None
        else:
            try:
                actor = int(actor)
            except (TypeError, ValueError):
                actor = None
        object.__setattr__(self, "actor_user_id", actor)
        target = self.target if isinstance(self.target, Mapping) else {}
        object.__setattr__(self, "target", MappingProxyType(dict(target)))


@dataclasses.dataclass(frozen=True)
class EffectAuthorityDecision:
    """R17-safe решение границы: ids/коды, без текста и значений target."""

    allowed: bool = False
    reason_code: str = ""
    capability: str = ""
    auth_class: str = ""
    protected: bool = False
    basis: str = ""
    grant_id: str = ""
    generation: int = 0
    scope_key: str = ""
    operation_key: str = ""
    obligation_id: str = ""
    state: str = ""
    expires_at: int | None = None
    detail: str = ""

    def __bool__(self) -> bool:
        return bool(self.allowed)

    def as_dict(self) -> dict:
        return {
            "allowed": bool(self.allowed),
            "reason_code": self.reason_code,
            "capability": self.capability,
            "auth_class": self.auth_class,
            "protected": bool(self.protected),
            "basis": self.basis,
            "grant_id": self.grant_id,
            "generation": int(self.generation),
            "scope_key": self.scope_key,
            "operation_key": self.operation_key,
            "obligation_id": self.obligation_id,
            "state": self.state,
            "expires_at": self.expires_at,
            "detail": self.detail,
        }


class EffectAuthorityDenied(PermissionError):
    """Fail-closed отказ низкоуровневой отправки защищённого эффекта.

    Несёт машинное решение; вызывающий не должен превращать это исключение
    в «отправлено» и не должен повторять эффект без нового authority.
    """

    def __init__(self, decision: EffectAuthorityDecision):
        self.decision = decision
        super().__init__(decision.reason_code or "effect_authority_denied")


def _clean(value, limit: int = 256) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def _int_or_none(value) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _now(now: float | int | None = None) -> int:
    return int(now if now is not None else time.time())


def _same_value(actual, expected) -> bool:
    """Strict typed comparison; no string→int coercion."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual is expected
    if isinstance(actual, int) and isinstance(expected, int):
        return actual == expected
    if actual is None or expected is None:
        return actual is expected
    if isinstance(actual, str) and isinstance(expected, str):
        return actual == expected
    try:
        return json.dumps(actual, sort_keys=True, ensure_ascii=False,
                          separators=(",", ":")) == json.dumps(
            expected, sort_keys=True, ensure_ascii=False,
            separators=(",", ":"))
    except (TypeError, ValueError):      # pragma: no cover - exotic target
        return False


def _target_value(target: Mapping[str, Any], *keys: str):
    for key in keys:
        if key in target:
            return target.get(key)
    return None


#: Authoritative vote states that already express an approval. ``approved`` is
#: the durable decision, ``executing`` is the same approval during effect
#: delivery, ``executed`` is its terminal successful state.
_VOTE_APPROVED_STATES = frozenset({"approved", "executing", "executed"})


def _conn_of(db):
    """aiosqlite connection behind DatabaseService (or a raw connection)."""
    if db is None:
        return None
    conn = getattr(db, "db", None)
    if conn is None and hasattr(db, "execute"):
        conn = db
    return conn if hasattr(conn, "execute") else None


def _row_value(row, key, default=None):
    """Defensive Row/dict access; missing columns are not an exception."""
    if row is None:
        return default
    try:
        keys = row.keys()
    except AttributeError:
        keys = ()
    if keys and key not in keys:
        return default
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


async def _load_order_state(db, order_id) -> dict | None:
    """Authoritative order row (version/quote/payment) or ``None``.

    Read-only. Missing table/row is an explicit fail-closed value: a grant
    bound to an order must not be authorized by a caller-supplied target alone.
    """
    conn = _conn_of(db)
    order_id = _clean(order_id)
    if conn is None or not order_id:
        return None
    try:
        cursor = await conn.execute(
            "SELECT order_id, product_key, buyer_user_id, chat_id, version, "
            "quote_json, payment_json, payment_charge_id, financial_state "
            "FROM shop_orders WHERE order_id=?", (order_id,))
        row = await cursor.fetchone()
    except Exception:      # noqa: BLE001 — store unavailable = deny
        return None
    if row is None:
        return None
    quote = {}
    raw_quote = _row_value(row, "quote_json")
    if raw_quote:
        try:
            parsed = json.loads(raw_quote)
            if isinstance(parsed, dict):
                quote = parsed
        except (TypeError, ValueError):
            quote = {}
    return {
        "order_id": str(_row_value(row, "order_id") or ""),
        "product_key": str(_row_value(row, "product_key") or ""),
        "buyer_user_id": _int_or_none(_row_value(row, "buyer_user_id")),
        "chat_id": _int_or_none(_row_value(row, "chat_id")),
        "version": _int_or_none(_row_value(row, "version")),
        "payment_charge_id": str(
            _row_value(row, "payment_charge_id") or ""),
        "financial_state": str(_row_value(row, "financial_state") or ""),
        "quote": quote,
    }


async def _load_vote_state(db, vote_id) -> dict | None:
    """Authoritative durable vote row (approval fact) or ``None``."""
    conn = _conn_of(db)
    vote_id = _clean(vote_id)
    if conn is None or not vote_id:
        return None
    try:
        cursor = await conn.execute(
            "SELECT vote_id, kind, order_id, grant_id, chat_id, scope_key, "
            "state, intent_json FROM shop_votes WHERE vote_id=?",
            (vote_id,))
        row = await cursor.fetchone()
    except Exception:      # noqa: BLE001 — no durable vote store = deny
        return None
    if row is None:
        return None
    intent = {}
    raw_intent = _row_value(row, "intent_json")
    if raw_intent:
        try:
            parsed = json.loads(raw_intent)
            if isinstance(parsed, dict):
                intent = parsed
        except (TypeError, ValueError):
            intent = {}
    return {
        "vote_id": str(_row_value(row, "vote_id") or ""),
        "kind": str(_row_value(row, "kind") or ""),
        "order_id": str(_row_value(row, "order_id") or ""),
        "grant_id": str(_row_value(row, "grant_id") or ""),
        "chat_id": _int_or_none(_row_value(row, "chat_id")),
        "scope_key": str(_row_value(row, "scope_key") or ""),
        "state": str(_row_value(row, "state") or ""),
        "intent": intent,
    }


def _normalize_scope(scope_key) -> str:
    text = _clean(scope_key)
    if not text:
        return ""
    if text == "global":
        return text
    if text.startswith("chat:"):
        chat = _int_or_none(text[5:])
        return "chat:%d" % chat if chat is not None else ""
    chat = _int_or_none(text)
    return "chat:%d" % chat if chat is not None else ""


def _decision(allowed: bool, reason: str = "", *, protected: bool,
              capability: str = "", auth_class: str = "", basis: str = "",
              ctx: AuthorityContext | None = None,
              state: str = "", expires_at: int | None = None,
              detail: str = "") -> EffectAuthorityDecision:
    return EffectAuthorityDecision(
        allowed=bool(allowed), reason_code=str(reason or ""),
        capability=capability, auth_class=auth_class, protected=protected,
        basis=basis,
        grant_id=(ctx.grant_id if ctx is not None else ""),
        generation=(ctx.grant_generation if ctx is not None else 0),
        scope_key=(ctx.scope_key if ctx is not None else ""),
        operation_key=(ctx.operation_key if ctx is not None else ""),
        obligation_id=(ctx.obligation_id if ctx is not None else ""),
        state=state, expires_at=expires_at, detail=detail)


def _auth_class(capability: str) -> str:
    try:
        from services import action_policy as policy
        return policy.effect_auth_class(capability)
    except Exception:      # pragma: no cover - registry unavailable = fail closed
        return ""


def _grant_capability(capability: str) -> str:
    try:
        return _caps.grant_capability_for(capability)
    except Exception:      # pragma: no cover - defensive
        return str(capability or "")


def _is_grant_class(auth_class: str) -> bool:
    try:
        from services import action_policy as policy
        return auth_class in policy.GRANT_AUTH_CLASSES
    except Exception:      # pragma: no cover - policy unavailable = fail closed
        return True


def _resolve(explicit_capability, ctx) -> tuple[str, str, str, str]:
    """(concrete, authority_cap, grant_cap, auth_class) без доверия к тексту."""
    concrete = _clean(explicit_capability)
    ctx_cap = _clean(getattr(ctx, "capability", "")) if ctx is not None else ""
    if not concrete:
        concrete = ctx_cap
    authority_cap = ctx_cap or concrete
    grant_cap = _grant_capability(concrete) if concrete else ""
    concrete_class = _auth_class(concrete) if concrete else ""
    ctx_class = _auth_class(authority_cap) if authority_cap else ""
    if concrete_class and ctx_class and concrete_class != ctx_class:
        return concrete, authority_cap, grant_cap, ""
    if authority_cap and authority_cap not in (concrete, grant_cap):
        # A server context may name the grant-facing capability while the
        # concrete executor names the native effect. Only the registered
        # binding is accepted; no ad-hoc alias is invented here.
        if _grant_capability(concrete) != authority_cap:
            return concrete, authority_cap, grant_cap, ""
    return (concrete, authority_cap, grant_cap,
            concrete_class or ctx_class)


async def _is_global_admin(actor_user_id, chat_id) -> bool:
    actor = _int_or_none(actor_user_id)
    if actor is None:
        return False
    try:
        from services.roles import access_for
        actor_obj = await access_for(actor, chat_id)
        return bool(getattr(actor_obj, "is_global_admin", False))
    except Exception:      # pragma: no cover - ACL unavailable = deny
        return False


def _grant_state_reason(view: Mapping[str, Any], now: int) -> str:
    state = str(view.get("state") or "")
    if state == "consumed":
        return REASON_REPLAYED
    if state == "expired":
        return REASON_GRANT_EXPIRED
    if state == "revoked":
        return REASON_GRANT_INACTIVE
    if state != "active":
        return REASON_GRANT_INACTIVE
    expires = view.get("expires_at")
    if expires is not None and int(now) >= int(expires):
        return REASON_GRANT_EXPIRED
    return ""


def _check_chat(view: Mapping[str, Any], scope_key: str,
                target: Mapping[str, Any]) -> str:
    grant_scope = str(view.get("scope_key") or "")
    if _normalize_scope(grant_scope) not in (scope_key, "global"):
        return REASON_CHAT_MISMATCH
    target_scope = _normalize_scope(target.get("scope_key")) \
        if target.get("scope_key") is not None else ""
    if target_scope and target_scope != scope_key:
        return REASON_CHAT_MISMATCH
    chat_id = _int_or_none(view.get("chat_id"))
    claimed_chat = _int_or_none(_target_value(target, "chat_id", "chat"))
    if chat_id is None:
        if claimed_chat is not None:
            return REASON_CHAT_MISMATCH
        if scope_key != "global":
            return REASON_CHAT_MISMATCH
        if view.get("global") is not True:
            return REASON_CHAT_MISMATCH
    else:
        if scope_key != "chat:%d" % int(chat_id):
            return REASON_CHAT_MISMATCH
        if claimed_chat is not None and claimed_chat != int(chat_id):
            return REASON_CHAT_MISMATCH
    return ""


def _check_params(view: Mapping[str, Any],
                  target: Mapping[str, Any]) -> str:
    params = view.get("params")
    if not isinstance(params, Mapping):
        params = {}
    kind = str(view.get("kind") or "")
    if kind in ("moderation", "external_send") and not params:
        return REASON_TARGET_MISMATCH
    for key, expected in params.items():
        actual = _target_value(target, str(key))
        if actual is None or not _same_value(actual, expected):
            return REASON_TARGET_MISMATCH
    return ""


_BINDING_ALIASES = {
    "order_id": ("order_id", "order"),
    "order_version": ("order_version", "version"),
    "plan_version": ("plan_version", "revision"),
    "terms_version": ("terms_version",),
    "payment_charge_id": ("payment_charge_id", "charge_id"),
    "amount_xtr": ("amount_xtr", "amount"),
    "currency": ("currency",),
    "quote_id": ("quote_id",),
    "callback_data": ("callback_data", "callback"),
    "resource_key": ("resource_key", "resource"),
}

#: Grant ``source_kind`` -> frozen quote ``authorization_source``. A grant is
#: never allowed to claim a payment class the authoritative order does not have.
_ORDER_AUTH_SOURCES = {
    "stars_order": "stars",
    "zero_price": "zero_price",
    "admin_free": "admin_bypass",
    "manual_admin": "admin_bypass",
}


def _binding_reason(key: str) -> str:
    if key == "order_id":
        return REASON_ORDER_MISMATCH
    if key in ("payment_charge_id", "amount_xtr", "currency"):
        return REASON_PAYMENT_MISMATCH
    if key in ("plan_version", "terms_version", "order_version"):
        return REASON_REPLANNED
    return REASON_TARGET_MISMATCH


def _check_embedded_binding(binding, target: Mapping[str, Any]) -> str:
    if not isinstance(binding, Mapping):
        return ""
    for key, expected in binding.items():
        actual = _target_value(target, *_BINDING_ALIASES.get(str(key),
                                                             (str(key),)))
        if actual is None or not _same_value(actual, expected):
            return _binding_reason(str(key))
    return ""


def _check_authoritative_order(view: Mapping[str, Any],
                               target: Mapping[str, Any],
                               order: Mapping[str, Any]) -> str:
    """Enforce amount/version/charge/actor against the durable order row."""
    order_id = view.get("order_id")
    if order_id is not None and str(order_id) != str(order.get("order_id")):
        return REASON_ORDER_MISMATCH
    claimed_order = _target_value(target, "order_id", "order")
    if claimed_order is None or str(claimed_order) != str(order.get("order_id")):
        return REASON_ORDER_MISMATCH
    if order.get("buyer_user_id") is not None and view.get(
            "owner_user_id") is not None and int(order["buyer_user_id"]) != int(
                view["owner_user_id"]):
        return REASON_ACTOR_MISMATCH
    if order.get("chat_id") is not None and view.get("chat_id") is not None \
            and int(order["chat_id"]) != int(view["chat_id"]):
        return REASON_CHAT_MISMATCH
    quote = order.get("quote") if isinstance(order.get("quote"), Mapping) \
        else {}
    terms = quote.get("terms") if isinstance(quote.get("terms"), Mapping) else {}
    quote_indefinite = bool(terms.get("indefinite"))
    if bool(target.get("indefinite")) != quote_indefinite:
        # A finite purchase must never authorize a permanent call, and an
        # indefinite purchase must never be executed as a finite one.
        return REASON_EFFECT_MISMATCH
    if quote_indefinite and _int_or_none(quote.get("duration_seconds")) \
            not in (None, 0):
        return REASON_EFFECT_MISMATCH

    # Order version: a replanned/rolled-back order row is a different order
    # revision. The target must carry the authoritative version it claims.
    claimed_order_version = _int_or_none(
        _target_value(target, "order_version", "version"))
    if claimed_order_version is None \
            or claimed_order_version != _int_or_none(order.get("version")):
        return REASON_ORDER_MISMATCH

    # Frozen plan revision (quote revision == grant revision).
    revision = _int_or_none(view.get("revision")) or 0
    quote_revision = _int_or_none(quote.get("revision"))
    claimed_plan = _int_or_none(
        _target_value(target, "plan_version", "revision"))
    if claimed_plan is None or claimed_plan != revision \
            or (quote_revision is not None and quote_revision != revision):
        return REASON_REPLANNED

    # Price/currency are the frozen commercial fact, not a target assertion.
    claimed_amount = _int_or_none(
        _target_value(target, "amount_xtr", "amount"))
    quote_amount = _int_or_none(quote.get("actual_price_xtr"))
    if claimed_amount is None or quote_amount is None \
            or claimed_amount != quote_amount:
        return REASON_PAYMENT_MISMATCH
    quote_currency = str(quote.get("currency") or "")
    claimed_currency = _target_value(target, "currency")
    if claimed_currency is not None and str(claimed_currency) != quote_currency:
        return REASON_PAYMENT_MISMATCH

    quote_id = str(quote.get("quote_id") or "")
    claimed_quote = _target_value(target, "quote_id")
    if claimed_quote is not None and str(claimed_quote) != quote_id:
        return REASON_ORDER_MISMATCH

    # Charge identity and payment class come from the order/quote pair.
    source_kind = str(view.get("source_kind") or "")
    expected_auth = _ORDER_AUTH_SOURCES.get(source_kind)
    if expected_auth is not None:
        if str(quote.get("authorization_source") or "") != expected_auth:
            return REASON_PAYMENT_MISMATCH
    durable_charge = str(order.get("payment_charge_id") or "")
    claimed_charge = str(_target_value(target, "payment_charge_id",
                                       "charge_id") or "")
    if source_kind == "stars_order":
        if not durable_charge or not claimed_charge \
                or claimed_charge != durable_charge:
            return REASON_PAYMENT_MISMATCH
    elif source_kind in ("zero_price", "admin_free", "manual_admin"):
        if durable_charge or claimed_charge:
            return REASON_PAYMENT_MISMATCH
    elif source_kind in ("moderation_vote", "system"):
        # No payment fact is asserted by these sources; if one exists it must
        # still match, never be freely invented.
        if claimed_charge and (not durable_charge
                               or claimed_charge != durable_charge):
            return REASON_PAYMENT_MISMATCH
    return ""


async def _check_binding(view: Mapping[str, Any],
                         target: Mapping[str, Any], db) -> str:
    reason = _check_embedded_binding(view.get("binding"), target)
    if reason:
        return reason
    # Direct durable anchors: order/session/intent/revision. If the grant is
    # bound to one order, a foreign/missing order claim is never accepted.
    order_id = view.get("order_id")
    claimed_order = _target_value(target, "order_id", "order")
    if order_id is not None:
        if claimed_order is None or str(claimed_order) != str(order_id):
            return REASON_ORDER_MISMATCH
        order = await _load_order_state(db, order_id)
        if order is None:
            # A production grant bound to an order without an authoritative
            # row is not provable: fail closed instead of trusting the target.
            return REASON_ORDER_MISMATCH
        reason = _check_authoritative_order(view, target, order)
        if reason:
            return reason
    elif claimed_order is not None:
        return REASON_ORDER_MISMATCH
    for anchor, aliases2 in (
            ("session_id", ("session_id", "session")),
            ("intent_id", ("intent_id", "intent"))):
        bound = view.get(anchor)
        claimed = _target_value(target, *aliases2)
        if bound is not None:
            if claimed is None or str(claimed) != str(bound):
                return REASON_TARGET_MISMATCH
        elif claimed is not None:
            return REASON_TARGET_MISMATCH
    try:
        revision = int(view.get("revision") or 0)
    except (TypeError, ValueError):
        revision = 0
    claimed_plan = _target_value(target, "plan_version", "revision")
    if claimed_plan is not None:
        if _int_or_none(claimed_plan) != revision:
            return REASON_REPLANNED
    elif revision > 1:
        return REASON_REPLANNED
    return ""


def _check_time(view: Mapping[str, Any], target: Mapping[str, Any],
                now: int) -> str:
    expiry = view.get("expires_at")
    if bool(target.get("indefinite")):
        # An indefinite effect is proven by an explicit indefinite term, not
        # by a far-future/grant expiry and not by a finite duration.
        if expiry is not None:
            return REASON_DURATION_EXCEEDED
        if _int_or_none(target.get("duration_seconds")) not in (None, 0):
            return REASON_EFFECT_MISMATCH
    claimed_until = _int_or_none(
        _target_value(target, "expires_at", "valid_until"))
    if claimed_until is not None:
        if claimed_until <= now:
            return REASON_DURATION_EXCEEDED
        if expiry is not None and claimed_until > int(expiry):
            return REASON_DURATION_EXCEEDED
    scheduled = _int_or_none(
        _target_value(target, "scheduled_at", "at"))
    if scheduled is not None:
        if expiry is not None and scheduled >= int(expiry):
            return REASON_DURATION_EXCEEDED
        if claimed_until is not None and scheduled >= claimed_until:
            return REASON_DURATION_EXCEEDED
    duration = _int_or_none(target.get("duration_seconds"))
    # A renewable long term is applied as ordered sub-intervals. On a renewal
    # the still-frozen ``duration_seconds`` is the whole logical term, so the
    # formal bound for THIS call is the remaining sub-interval, not the whole
    # term applied again from the current instant. This is a structured
    # continuation fact (bounded by the frozen logical end and the grant), not
    # a free-text duration claim.
    renewal_remaining = _int_or_none(target.get("renewal_remaining_seconds"))
    logical_end = _int_or_none(target.get("logical_end"))
    if renewal_remaining is not None:
        if renewal_remaining <= 0:
            return REASON_DURATION_EXCEEDED
        if logical_end is not None and now + renewal_remaining > logical_end:
            return REASON_DURATION_EXCEEDED
        if expiry is not None and now + renewal_remaining > int(expiry):
            return REASON_DURATION_EXCEEDED
        duration = None
    if duration is not None:
        if duration <= 0:
            return REASON_DURATION_EXCEEDED
        if expiry is not None and now + duration > int(expiry):
            return REASON_DURATION_EXCEEDED
    return ""


def _check_effect(concrete: str, authority_cap: str, grant_cap: str,
                  view: Mapping[str, Any],
                  target: Mapping[str, Any]) -> str:
    effect = _target_value(target, "effect")
    if effect is None or str(effect) == "":
        return ""
    allowed = {str(effect).strip(), concrete, authority_cap, grant_cap}
    allowed.update(str(cap) for cap in view.get("capabilities") or ())
    if str(effect).strip() not in allowed:
        return REASON_EFFECT_MISMATCH
    return ""


async def _check_vote_basis(view: Mapping[str, Any],
                            target: Mapping[str, Any], db,
                            capabilities: set[str]) -> str:
    """Vote basis is proven by the durable vote row, not by a grant label.

    A production moderation/personality order is paid (Stars) or zero-price
    and is issued by ``shop_grants.issue_for_order``; the only durable vote
    authorization is the ``shop_votes`` row. The caller cannot assert the vote
    fact, and a synthetic ``moderation_vote`` source without that row is not
    enough either.
    """
    source_kind = str(view.get("source_kind") or "")
    if source_kind not in _PAID_SOURCES and source_kind != "moderation_vote":
        return REASON_PAYMENT_MISMATCH
    vote_id = _clean(_target_value(target, "vote_id", "vote"))
    if not vote_id:
        return REASON_VOTE_MISMATCH
    vote = await _load_vote_state(db, vote_id)
    if vote is None:
        return REASON_VOTE_MISMATCH
    order_id = str(view.get("order_id") or "")
    if not order_id or str(vote.get("order_id") or "") != order_id:
        return REASON_VOTE_MISMATCH
    if str(vote.get("grant_id") or "") != str(view.get("grant_id") or ""):
        return REASON_VOTE_MISMATCH
    if str(vote.get("state") or "") not in _VOTE_APPROVED_STATES:
        return REASON_VOTE_MISMATCH
    vote_chat = _int_or_none(vote.get("chat_id"))
    grant_chat = _int_or_none(view.get("chat_id"))
    if vote_chat is not None and grant_chat is not None \
            and vote_chat != grant_chat:
        return REASON_VOTE_MISMATCH
    intent = vote.get("intent") if isinstance(vote.get("intent"), Mapping) \
        else {}
    vote_cap = str(intent.get("capability") or "")
    if vote_cap:
        bound_cap = _grant_capability(vote_cap)
        if bound_cap and bound_cap not in capabilities:
            return REASON_VOTE_MISMATCH
    elif str(vote.get("kind") or "") == "personality_vote":
        # Personality votes carry no native capability; their grant is the
        # published-vote authority. This is a static class check, not text.
        if "shop_vote_publish" not in capabilities:
            return REASON_VOTE_MISMATCH
    else:
        return REASON_VOTE_MISMATCH
    return ""


async def _check_basis(view: Mapping[str, Any], basis: str, actor_user_id,
                       chat_id, *, db=None, target=None,
                       capabilities: set[str] | None = None) -> str:
    source_kind = str(view.get("source_kind") or "")
    auth_source = str(view.get("authorization_source") or "")
    capabilities = capabilities or {
        str(cap) for cap in (view.get("capabilities") or ())}
    if basis == BASIS_VOTE:
        return await _check_vote_basis(view, target or {}, db, capabilities)
    if basis == BASIS_OWNER:
        return "" if source_kind in _PAID_SOURCES else REASON_PAYMENT_MISMATCH
    if basis == BASIS_ADMIN:
        if not await _is_global_admin(actor_user_id, chat_id):
            return REASON_ADMIN_REQUIRED
        if source_kind in _ADMIN_SOURCES or auth_source == "admin_bypass":
            return ""
        return REASON_BASIS_MISMATCH
    if basis == BASIS_SYSTEM:
        if source_kind == "system" or auth_source == "system":
            return ""
        return REASON_BASIS_MISMATCH
    return REASON_BASIS_INVALID


async def _evaluate(*, ctx: AuthorityContext | None, capability,
                    target, operation_key, basis, db,
                    now: float | int | None = None
                    ) -> EffectAuthorityDecision:
    concrete, authority_cap, grant_cap, auth_class = _resolve(capability, ctx)
    basis_value = _clean(basis or (ctx.basis if ctx is not None else ""))
    op_key = _clean(operation_key or
                    (ctx.operation_key if ctx is not None else ""))
    if not concrete and not authority_cap:
        # No effect marker: ordinary chatter/free path. Default allow, no DB.
        # A supplied context with an empty capability is malformed, not
        # "ordinary": never let it bypass the protected path by omission.
        if ctx is not None:
            return _decision(False, REASON_AUTHORITY_INVALID, protected=True,
                             basis=basis_value, ctx=(ctx if isinstance(
                                 ctx, AuthorityContext) else None))
        return _decision(True, "", protected=False, basis=basis_value)
    if concrete and not _auth_class(concrete) and concrete != authority_cap:
        # A concrete effect id the static registry does not know is never
        # authorized by a different context capability.
        return _decision(False, REASON_UNKNOWN_CAPABILITY, protected=True,
                         capability=concrete, basis=basis_value, ctx=ctx)
    if not auth_class:
        return _decision(False, REASON_UNKNOWN_CAPABILITY, protected=True,
                         capability=concrete, basis=basis_value, ctx=ctx)
    protected = _is_grant_class(auth_class)
    if not protected:
        # Existing free/paid-media/tool classes keep their own gates.
        return _decision(True, "", protected=False, capability=concrete,
                         auth_class=auth_class, basis=basis_value, ctx=ctx)
    if ctx is None:
        return _decision(False, REASON_AUTHORITY_REQUIRED, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value)
    if not isinstance(ctx, AuthorityContext):
        return _decision(False, REASON_AUTHORITY_INVALID, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value)
    if not ctx.grant_id:
        return _decision(False, REASON_GRANT_REQUIRED, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx)
    if not op_key:
        return _decision(False, REASON_OPERATION_REQUIRED, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx)
    if basis_value not in BASIS_VALUES:
        return _decision(False, REASON_BASIS_INVALID, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx)
    scope_key = _normalize_scope(ctx.scope_key)
    if not scope_key:
        return _decision(False, REASON_AUTHORITY_INVALID, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx)
    target_map = dict(ctx.target)
    if target is not None and dict(target) != target_map:
        # A caller may pass the same mapping, never a different one.
        return _decision(False, REASON_TARGET_MISMATCH, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx)
    if operation_key and _clean(operation_key) != ctx.operation_key:
        return _decision(False, REASON_OPERATION_MISMATCH, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx)
    if basis and _clean(basis) != ctx.basis:
        return _decision(False, REASON_BASIS_MISMATCH, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx)

    from services import action_grants as grants
    if db is None:
        try:
            db = grants.get_control_db()
        except Exception:
            return _decision(False, REASON_STORE_UNAVAILABLE,
                             protected=True, capability=concrete,
                             auth_class=auth_class, basis=basis_value,
                             ctx=ctx)
    grant = await grants.get_grant(db, ctx.grant_id)
    if grant is None:
        return _decision(False, REASON_GRANT_NOT_FOUND, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx)
    view = grants.grant_authority_view(grant)
    ts = _now(now)
    state_reason = _grant_state_reason(view, ts)
    if state_reason:
        return _decision(False, state_reason, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx,
                         state=str(view.get("state") or ""),
                         expires_at=view.get("expires_at"))
    if int(view.get("generation") or 0) != int(ctx.grant_generation):
        return _decision(False, REASON_STALE_GENERATION, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx,
                         state=str(view.get("state") or ""))
    obligation_id = str(view.get("obligation_id") or "")
    if obligation_id and str(ctx.obligation_id or "") != obligation_id:
        return _decision(False, REASON_OBLIGATION_MISMATCH, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx,
                         state=str(view.get("state") or ""))
    if str(view.get("kind") or "") != auth_class:
        return _decision(False, REASON_CLASS_MISMATCH, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx)
    try:
        stopped = await grants.is_stopped(db, scope_key)
    except Exception:      # pragma: no cover - is_stopped already fails closed
        stopped = True
    if stopped:
        return _decision(False, REASON_STOPPED, protected=True,
                         capability=concrete, auth_class=auth_class,
                         basis=basis_value, ctx=ctx)
    capabilities = set(str(cap) for cap in
                       view.get("capabilities") or ())
    reason = _check_chat(view, scope_key, target_map)
    if not reason:
        reason = _check_params(view, target_map)
    if not reason:
        reason = await _check_binding(view, target_map, db)
    if not reason:
        reason = _check_time(view, target_map, ts)
    if not reason:
        reason = _check_effect(concrete, authority_cap, grant_cap,
                               view, target_map)
    if not reason:
        reason = await _check_basis(view, basis_value, ctx.actor_user_id,
                                    view.get("chat_id"), db=db,
                                    target=target_map,
                                    capabilities=capabilities)
    if not ({concrete, authority_cap, grant_cap} & capabilities):
        reason = REASON_CAPABILITY_MISMATCH
    if not reason and basis_value != BASIS_SYSTEM:
        owner = _int_or_none(view.get("owner_user_id"))
        actor = _int_or_none(ctx.actor_user_id)
        if owner is None or actor is None or owner != actor:
            reason = REASON_ACTOR_MISMATCH
    if reason:
        logger.info(
            "[effect-authority] denied | capability=%s | class=%s | "
            "grant=%s | basis=%s | reason=%s",
            concrete or "-", auth_class or "-", ctx.grant_id or "-",
            basis_value or "-", reason)
        return _decision(False, reason, protected=True, capability=concrete,
                         auth_class=auth_class, basis=basis_value, ctx=ctx,
                         state=str(view.get("state") or ""),
                         expires_at=view.get("expires_at"))
    return _decision(True, "", protected=True, capability=concrete,
                     auth_class=auth_class, basis=basis_value, ctx=ctx,
                     state=str(view.get("state") or ""),
                     expires_at=view.get("expires_at"),
                     detail=str(view.get("obligation_id") or ""))


async def require_effect_authority(
        *, ctx: AuthorityContext | None, capability: str,
        target: Mapping[str, Any] | None = None,
        operation_key: str = "", basis: str = "", db=None,
        now: float | int | None = None) -> EffectAuthorityDecision:
    """Единственное fail-closed решение для защищённого эффекта.

    ``capability`` — конкретная исполняемая capability (например, ``mute``);
    ``ctx.capability`` — capability, на которую выдан grant (например,
    ``shop_moderation_action``). Связь между ними задаётся статической
    таблицей ``capability_registry``, а не угадывается по тексту.

    ``target``/``operation_key``/``basis`` можно не передавать — тогда берутся
    из ``ctx``. Если переданы, они обязаны совпадать с контекстом: это
    защищает от повторного использования authority с чужим target/шагом.
    """
    return await _evaluate(ctx=ctx, capability=capability, target=target,
                           operation_key=operation_key, basis=basis, db=db,
                           now=now)


async def consume_effect_authority(
        *, ctx: AuthorityContext | None, capability: str,
        target: Mapping[str, Any] | None = None,
        operation_key: str = "", basis: str = "", db=None,
        now: float | int | None = None) -> EffectAuthorityDecision:
    """Verify AND atomically consume one protected effect operation.

    Actual effects use this function; ``authority_readiness``/
    ``require_effect_authority`` stay read-only. Consumption reuses the
    existing durable ``action_grant_usages`` idempotency: the operation key is
    the logical run key of the effect, so an exact replay is refused instead of
    producing a second external effect. No second journal or registry is added;
    the v62 ``obligation_effects`` journal remains the cross-grant effect log.

    A duplicate operation is a replay (``already_consumed``): this function
    returns a deny so the caller does not perform the effect again. A crash
    after consumption therefore yields at-most-once, never a silent duplicate.
    """
    decision = await _evaluate(ctx=ctx, capability=capability, target=target,
                               operation_key=operation_key, basis=basis,
                               db=db, now=now)
    if not decision.allowed:
        return decision
    if not isinstance(ctx, AuthorityContext):
        return _decision(False, REASON_AUTHORITY_INVALID, protected=True,
                         capability=capability, basis=basis)
    op_key = _clean(operation_key or ctx.operation_key)
    if not op_key:
        return _decision(False, REASON_OPERATION_REQUIRED, protected=True,
                         capability=capability, basis=basis, ctx=ctx)
    from services import action_grants as grants
    if db is None:
        try:
            db = grants.get_control_db()
        except Exception:
            return _decision(False, REASON_STORE_UNAVAILABLE, protected=True,
                             capability=capability, basis=basis, ctx=ctx)
    try:
        consumed = await grants.consume_for_action(db, ctx.grant_id, op_key,
                                                   now=now)
    except Exception:      # noqa: BLE001 — consumption unknown = deny effect
        return _decision(False, REASON_STORE_UNAVAILABLE, protected=True,
                         capability=capability, basis=basis, ctx=ctx)
    if getattr(consumed, "already_consumed", False):
        return _decision(False, REASON_REPLAYED, protected=True,
                         capability=capability, basis=basis, ctx=ctx,
                         state="consumed")
    if not getattr(consumed, "ok", False):
        reason = str(getattr(consumed, "reason_code", "") or "")
        mapped = {
            grants.REASON_GRANT_EXPIRED: REASON_GRANT_EXPIRED,
            grants.REASON_GRANT_REVOKED: REASON_GRANT_INACTIVE,
            grants.REASON_GRANT_CONSUMED: REASON_REPLAYED,
            grants.REASON_GRANT_EMERGENCY_STOP: REASON_STOPPED,
            grants.REASON_GRANT_NOT_FOUND: REASON_GRANT_NOT_FOUND,
        }.get(reason, REASON_GRANT_INACTIVE)
        return _decision(False, mapped, protected=True,
                         capability=capability, basis=basis, ctx=ctx)
    return decision


async def authority_readiness(
        *, ctx: AuthorityContext | None = None, capability: str = "",
        target: Mapping[str, Any] | None = None,
        operation_key: str = "", basis: str = "", db=None,
        now: float | int | None = None) -> EffectAuthorityDecision:
    """Read-only проекция решения для UI/диагностики.

    Не резервирует и не расходует grant; использует тот же verifier, поэтому
    UI не может показать «готово» там, где боевой путь отказал бы.
    """
    return await _evaluate(ctx=ctx, capability=capability, target=target,
                           operation_key=operation_key, basis=basis, db=db,
                           now=now)


__all__ = [
    "AuthorityContext", "EffectAuthorityDecision", "EffectAuthorityDenied",
    "BASIS_VOTE", "BASIS_OWNER", "BASIS_ADMIN", "BASIS_SYSTEM",
    "BASIS_VALUES",
    "REASON_AUTHORITY_REQUIRED", "REASON_AUTHORITY_INVALID",
    "REASON_STORE_UNAVAILABLE", "REASON_GRANT_REQUIRED",
    "REASON_GRANT_NOT_FOUND", "REASON_GRANT_INACTIVE",
    "REASON_GRANT_EXPIRED", "REASON_REPLAYED", "REASON_STALE_GENERATION",
    "REASON_ACTOR_MISMATCH", "REASON_CHAT_MISMATCH",
    "REASON_CAPABILITY_MISMATCH", "REASON_CLASS_MISMATCH",
    "REASON_TARGET_MISMATCH", "REASON_ORDER_MISMATCH",
    "REASON_PAYMENT_MISMATCH", "REASON_REPLANNED",
    "REASON_DURATION_EXCEEDED", "REASON_EFFECT_MISMATCH", "REASON_STOPPED",
    "REASON_BASIS_INVALID", "REASON_BASIS_MISMATCH",
    "REASON_ADMIN_REQUIRED", "REASON_UNKNOWN_CAPABILITY",
    "REASON_OPERATION_REQUIRED", "REASON_OPERATION_MISMATCH",
    "REASON_VOTE_MISMATCH", "REASON_OBLIGATION_MISMATCH",
    "require_effect_authority", "consume_effect_authority",
    "authority_readiness",
]
