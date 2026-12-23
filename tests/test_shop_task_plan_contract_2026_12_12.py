"""SHOP-CONFLICT-MODEL-01 / SHOP-SCHEDULE-CALENDAR-01 planner contract.

Separable owning-planner tests consumed by the calendar author:

* G2 — a whole-chat behavior rule gets a canonical server resource identity
  (``behavior.rule:chat:<chat>:<dimension>``), opposite values conflict before
  payment, identical values stay compatible;
* the model may mark a truly open-ended interval/calendar plan ``indefinite``
  (no fabricated far-future date), contradictory finite bounds are refused,
  and a finite ``max_runs`` keeps working.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from services import shop_claims as claims
from services.shop_catalog import (
    MappingSettings,
    OfferUnavailable,
    ProductKey,
    ShopCatalog,
    ViewerContext,
)
from services.shop_context import (
    BotVotePort,
    ClaimContextPort,
    ShopContextProvider,
    StoreSlotPort,
)
from services import shop_task_plan as stp
from services.shop_task_plan import REASON_INDEFINITE_INVALID, validate_plan
from tests.support.vote_simulation import (
    DEFAULT_CHAT,
    DEFAULT_TARGET,
    build_stack,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
CHAT = DEFAULT_CHAT
BUYER = 7001
OTHER = 7002
TARGET = DEFAULT_TARGET
FUTURE = int(NOW.timestamp()) + 3600
HOUR = 3600


def _catalog() -> ShopCatalog:
    return ShopCatalog(settings=MappingSettings({
        "shop.products.task.price_xtr": 0,
    }))


class _Access:
    async def snapshot(self, user_id, chat_id):
        from services.shop_context import AccessSnapshot
        return AccessSnapshot(True, ViewerContext(user_id=int(user_id)))


def _register_task_effect(stack):
    from services.shop_task_effect import TaskEffect
    stack.effects.register(
        ProductKey.TASK,
        TaskEffect(db=stack.db, now_fn=lambda: stack.now))


def _claim_aware_provider(stack):
    port = ClaimContextPort(
        stack.shop_store, legacy=StoreSlotPort(stack.shop_store),
        allow_replacement=True, catalog=stack.catalog,
        now_fn=lambda: stack.now)
    stack.service.context_provider = ShopContextProvider(
        catalog=stack.catalog, access_port=_Access(),
        slot_port=port, vote_port=BotVotePort(stack.bot),
        effects=stack.effects, claim_port=port,
        now_fn=lambda: stack.now)
    return port


# ---------------------------------------------------------------------------
# G2 — chat-wide behavior claims
# ---------------------------------------------------------------------------


def _chatwide_plan(value: str) -> dict:
    return {
        "steps": [{"action": "behavior", "mode": "set", "text": value,
                   "expires_at": FUTURE}],
        "trigger": {"kind": "at", "at": FUTURE},
        "expires_at": FUTURE,
        "claims": [{"resource": "behavior", "scope": "chat",
                    "dimension": "answer_language", "value": value}],
    }


def test_chatwide_plan_claim_is_preserved_and_mapped_to_global_resource():
    validated = validate_plan(
        _chatwide_plan("latin"), allowed_tools=set(),
        now=int(NOW.timestamp()), timezone="Europe/Moscow")
    assert validated.ok and validated.plan is not None
    assert validated.plan["claims"] == [{
        "resource": "behavior", "scope": "chat",
        "dimension": "answer_language", "value": {"value": "latin"}}]
    specs = claims.static_claims(
        "task", chat_id=CHAT, target={"plan": validated.plan})
    assert len(specs) == 1
    assert specs[0].resource_key == claims.behavior_chat_key(
        CHAT, "answer_language")
    assert claims.is_valid_resource_key(specs[0].resource_key)
    assert specs[0].mode is claims.ClaimMode.SHARED


def test_omitted_scope_follows_the_behavior_step_shape():
    # No explicit scope: a chat-wide step (no target) maps to the chat
    # resource, an addressed step keeps the user resource. Server
    # normalization only; the model never chooses the chat/participant.
    chat_plan = _chatwide_plan("latin")
    chat_plan["claims"] = [{"resource": "behavior",
                            "dimension": "answer_language", "value": "latin"}]
    chat_valid = validate_plan(
        chat_plan, allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow")
    assert chat_valid.ok
    assert chat_valid.plan["claims"][0].get("scope") == "chat"
    chat_specs = claims.static_claims(
        "task", chat_id=CHAT, target={"plan": chat_valid.plan})
    assert chat_specs[0].resource_key == claims.behavior_chat_key(
        CHAT, "answer_language")

    user_plan = {
        "steps": [{"action": "behavior", "mode": "set", "text": "latin",
                   "expires_at": FUTURE,
                   "target_user_id": {"$ref": "targets.addressed_user_id"}}],
        "trigger": {"kind": "at", "at": FUTURE},
        "expires_at": FUTURE,
        "targets": {"addressed_user_id": TARGET},
        "claims": [{"resource": "behavior",
                    "dimension": "answer_language", "value": "latin"}],
    }
    user_valid = validate_plan(
        user_plan, allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow", selected_addressee_user_id=TARGET)
    assert user_valid.ok
    assert "scope" not in user_valid.plan["claims"][0]
    user_specs = claims.static_claims(
        "task", chat_id=CHAT, target={"plan": user_valid.plan})
    assert user_specs[0].resource_key == claims.behavior_key(
        CHAT, TARGET, "answer_language")


def test_chatwide_opposite_rules_are_exclusive_same_is_compatible():
    key = claims.behavior_chat_key(CHAT, "answer_language")
    latin = claims.ClaimSpec(key, mode=claims.ClaimMode.SHARED,
                             value={"value": "latin"})

    def held(value):
        return claims.Claim(
            resource_key=key, holder_order_id="a", holder_user_id=OTHER,
            mode=claims.ClaimMode.SHARED, state=claims.ClaimState.HELD,
            protected=False, value={"value": value}, revision=1,
            active_until=FUTURE, bid_source="zero")

    assert claims.classify(latin, held("latin")) \
        is claims.ConflictState.COMPATIBLE
    assert claims.classify(latin, held("russian")) \
        is claims.ConflictState.EXCLUSIVE
    user_key = claims.behavior_key(CHAT, TARGET, "answer_language")
    user_claim = claims.Claim(
        resource_key=user_key, holder_order_id="a", holder_user_id=OTHER,
        mode=claims.ClaimMode.SHARED, state=claims.ClaimState.HELD,
        protected=False, value={"value": "russian"}, revision=1,
        active_until=FUTURE, bid_source="zero")
    assert claims.classify(latin, user_claim) is claims.ConflictState.INDEPENDENT


@pytest.mark.asyncio
async def test_opposite_chatwide_task_purchase_is_refused(tmp_path):
    stack = await build_stack(tmp_path, catalog=_catalog(), now=NOW)
    try:
        _register_task_effect(stack)
        _claim_aware_provider(stack)
        first = await stack.service.start_purchase(
            ProductKey.TASK, user_id=BUYER, chat_id=CHAT,
            duration_seconds=HOUR,
            target={"text": "стиль", "plan": _chatwide_plan("latin")},
            now=stack.now)
        assert first.order.status.value == "authorized_unpaid"
        with pytest.raises(OfferUnavailable):
            await stack.service.start_purchase(
                ProductKey.TASK, user_id=OTHER, chat_id=CHAT,
                duration_seconds=HOUR,
                target={"text": "стиль", "plan": _chatwide_plan("russian")},
                now=stack.now)
        same = await stack.service.start_purchase(
            ProductKey.TASK, user_id=OTHER, chat_id=CHAT,
            duration_seconds=HOUR,
            target={"text": "стиль", "plan": _chatwide_plan("latin")},
            now=stack.now)
        assert same.order.status.value == "authorized_unpaid"
        key = claims.behavior_chat_key(CHAT, "answer_language")
        held = [c for c in stack.shop_store.live_claims(
                    (key,), now=int(stack.now.timestamp()))
                if c.state is claims.ClaimState.HELD]
        assert {c.holder_order_id for c in held} == {
            first.order.order_id, same.order.order_id}
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# SHOP-SCHEDULE-CALENDAR-01 indefinite marker
# ---------------------------------------------------------------------------


def _indefinite_interval(**extra) -> dict:
    return {
        "steps": [{"action": "deliver", "text": "сводка"}],
        "trigger": {"kind": "interval", "every": 3600},
        "indefinite": True,
        **extra,
    }


def test_indefinite_interval_accepted_and_coexists_with_claims():
    plan = _indefinite_interval(claims=[{
        "resource": "behavior", "scope": "chat",
        "dimension": "answer_language", "value": "latin"}])
    validated = validate_plan(
        plan, allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow")
    assert validated.ok and validated.plan is not None
    assert validated.plan["indefinite"] is True
    assert validated.plan["expires_at"] is None
    assert validated.plan["claims"] == [{
        "resource": "behavior", "scope": "chat",
        "dimension": "answer_language", "value": {"value": "latin"}}]
    specs = claims.static_claims(
        "task", chat_id=CHAT, target={"plan": validated.plan})
    assert specs and specs[0].resource_key == claims.behavior_chat_key(
        CHAT, "answer_language")


def test_indefinite_calendar_accepted():
    plan = {
        "steps": [{"action": "deliver", "text": "доброе утро"}],
        "trigger": {"kind": "calendar", "freq": "daily", "at": "09:00"},
        "indefinite": True,
    }
    validated = validate_plan(
        plan, allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow")
    assert validated.ok, validated
    assert validated.plan["indefinite"] is True
    assert validated.plan["expires_at"] is None
    assert validated.plan["trigger"]["tz"] == "Europe/Moscow"


@pytest.mark.parametrize("extra", [
    {"trigger": {"kind": "interval", "every": 3600, "until": FUTURE}},
    {"expires_at": FUTURE},
    {"limits": {"max_runs": 5}},
])
def test_indefinite_rejects_contradictory_finite_bounds(extra):
    validated = validate_plan(
        _indefinite_interval(**extra), allowed_tools=set(),
        now=int(NOW.timestamp()), timezone="Europe/Moscow")
    assert not validated.ok
    assert validated.reason == REASON_INDEFINITE_INVALID


def test_indefinite_rejected_for_one_time_trigger():
    validated = validate_plan(
        {"steps": [{"action": "deliver", "text": "один раз"}],
         "trigger": {"kind": "at", "at": FUTURE}, "indefinite": True},
        allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow")
    assert not validated.ok
    assert validated.reason == REASON_INDEFINITE_INVALID


def test_finite_max_runs_without_date_still_allowed_without_indefinite():
    validated = validate_plan(
        {"steps": [{"action": "deliver", "text": "пять раз"}],
         "trigger": {"kind": "interval", "every": 3600},
         "limits": {"max_runs": 5}},
        allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow")
    assert validated.ok
    assert "indefinite" not in validated.plan
    assert validated.plan["limits"]["max_runs"] == 5


# ---------------------------------------------------------------------------
# OWNER-LIMITS-REMOVAL-01 — repairs are limited by progress, not by a count
# ---------------------------------------------------------------------------


class _PlanLLM:
    async def generate(self, messages, **kwargs):
        return "{}"


def _validation_factory(validations):
    queue = list(validations)

    def _validate(*args, **kwargs):
        return queue.pop(0)
    return _validate


@pytest.mark.asyncio
async def test_distinct_repairs_are_not_cut_by_a_fixed_count(monkeypatch):
    """Три РАЗНЫЕ детерминированные ошибки валидации не обрываются счётчиком;
    четвёртый ответ принимается как план."""
    validations = [
        stp.PlanValidation(reason="r1", detail="d1", repairable=True),
        stp.PlanValidation(reason="r1", detail="d2", repairable=True),
        stp.PlanValidation(reason="r2", detail="d3", repairable=True),
        stp.PlanValidation(plan={"steps": [{"action": "noop"}],
                                 "trigger": {"kind": "at", "at": FUTURE}}),
    ]
    monkeypatch.setattr(stp, "validate_plan", _validation_factory(validations))
    monkeypatch.setattr(
        stp, "_repair_messages",
        lambda messages, raw, detail: list(messages) + [
            {"role": "user", "content": f"repair:{detail}"}])
    order = SimpleNamespace(chat_id=CHAT, buyer_user_id=BUYER, quote=None)
    outcome = await stp.compile_plan_outcome(
        llm=_PlanLLM(), order=order, text="поручение", tools=[],
        now=int(NOW.timestamp()), timezone="Europe/Moscow")
    assert outcome.ok and outcome.attempts == 4
    assert outcome.repaired is True


@pytest.mark.asyncio
async def test_equivalent_validation_failure_stops_without_progress(monkeypatch):
    """Одинаковая ошибка (тот же reason+detail) — отсутствие прогресса, а не
    бесконечный ремонт."""
    validations = [
        stp.PlanValidation(reason="r", detail="same", repairable=True),
        stp.PlanValidation(reason="r", detail="same", repairable=True),
    ]
    monkeypatch.setattr(stp, "validate_plan", _validation_factory(validations))
    monkeypatch.setattr(
        stp, "_repair_messages",
        lambda messages, raw, detail: list(messages) + [
            {"role": "user", "content": "repair"}])
    order = SimpleNamespace(chat_id=CHAT, buyer_user_id=BUYER, quote=None)
    outcome = await stp.compile_plan_outcome(
        llm=_PlanLLM(), order=order, text="поручение", tools=[],
        now=int(NOW.timestamp()), timezone="Europe/Moscow")
    assert outcome.ok is False
    assert outcome.no_progress is True
    assert outcome.attempts == 2
