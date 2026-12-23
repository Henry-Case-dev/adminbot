"""LP-REQUEST-KIND-01 — plan-level request category routes free vs managed.

Contract (plans/reports/lp-arch-contracts-2026-12-04.md, B.1/B.2/B.5/D):

* the model emits ``request_kind`` inside the single L1 plan;
* code validates the closed enum and routes: only ``managed_service`` reaches
  the existing shop executor, ``ordinary``/``deferred_self`` stay free;
* unknown/absent category fails closed: absent -> ``ordinary`` (backward
  compatible, nothing managed starts), explicitly invalid -> deterministic
  clarification (no Writer guess, no charge);
* both directions and replan/restart are covered deterministically.

The legacy pre-L1 semantic classifier is removed (P6d); there is no second
semantic contour and no phrase list here.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services.direct_l1 import (
    L1Plan,
    REQUEST_KIND_ADMIN_ACTION,
    REQUEST_KIND_DEFERRED_SELF,
    REQUEST_KIND_DISALLOWED,
    REQUEST_KIND_MANAGED_SERVICE,
    REQUEST_KIND_ORDINARY,
    REQUEST_KIND_SOURCE_DEGRADED,
    REQUEST_KIND_SOURCE_LLM,
    ServiceParams,
    normalize_service_params,
    confidence_bucket,
    normalize_l1_plan,
    parse_l1_plan,
)
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from tests.test_direct_chat import (
    FakeLLM as DirectFakeLLM,
    _bot as direct_bot,
    _make_service as make_direct_service,
    _message as direct_message,
    _user as direct_user,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    MUTE_JSON,
    OTHER,
    FakeCallback,
    FakeMessage,
    _INTAKE_STORES,
    add_effect,
    make_intake,
    make_stack,
    settings_values,
)

CHAT_ID = CHAT


# ---------------------------------------------------------------------------
# helpers: structural plan (no semantic detector)
# ---------------------------------------------------------------------------
def make_service_plan(service_id="task", *, description="",
                      duration_seconds=None,
                      request_kind=REQUEST_KIND_MANAGED_SERVICE,
                      relation="") -> L1Plan:
    return L1Plan(
        action="reply",
        request_kind=request_kind,
        request_kind_source=REQUEST_KIND_SOURCE_LLM,
        service_id=service_id,
        service_params=ServiceParams(description=description,
                                     duration_seconds=duration_seconds,
                                     relation=relation),
    )


def _effects() -> ShopEffectRegistry:
    effects = ShopEffectRegistry()
    for key in (ProductKey.PERSONALITY, ProductKey.TASK,
                ProductKey.MODERATION, ProductKey.IMAGE_GENERATION):
        add_effect(effects, key)
    return effects


def _setup(stack):
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    return stack


def _session_reply_anchor(session, bot):
    owner = panel_handler._owner_delivery_for(
        panel_handler._session_logical(session))
    eph = (int(owner.ephemeral_message_id)
           if owner is not None and owner.ephemeral_message_id else None)
    mid = (int(owner.telegram_message_id)
           if owner is not None and owner.transport == "private"
           and owner.telegram_message_id else 0)
    return SimpleNamespace(
        message_id=mid, ephemeral_message_id=eph,
        from_user=SimpleNamespace(
            id=int(getattr(bot, "id", 0) or 0), username="adminbot",
            first_name="Adminbot", last_name="", is_bot=True))


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    # A test may have swapped in (and closed) a SQLite store; restore an
    # in-memory store before the shared reset touches it.
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def _sent_data(sent: dict) -> list[str]:
    markup = sent.get("reply_markup")
    if markup is None:
        return []
    return [button.callback_data for row in markup.inline_keyboard
            for button in row if button.callback_data]


# ---------------------------------------------------------------------------
# P1: the plan carries and validates the category (replan-stable)
# ---------------------------------------------------------------------------
def test_plan_managed_service_requires_known_service_id():
    plan = parse_l1_plan(json.dumps({
        "action": "reply",
        "request_kind": "managed_service",
        "service_id": "task",
        "service_params": {"description": "каждый день присылай сводку",
                           "duration_seconds": 86400,
                           # Forbidden fields are ignored by the normalizer.
                           "price": 999, "chat_id": 7, "order_id": "x"},
    }))
    assert plan is not None
    assert plan.request_kind == REQUEST_KIND_MANAGED_SERVICE
    assert plan.request_kind_source == REQUEST_KIND_SOURCE_LLM
    assert plan.service_id == "task"
    assert plan.service_params.description == "каждый день присылай сводку"
    assert plan.service_params.duration_seconds == 86400


def test_absent_category_defaults_to_ordinary_for_backward_compat():
    plan = normalize_l1_plan({"action": "reply"})
    assert plan.request_kind == REQUEST_KIND_ORDINARY
    assert plan.request_kind_source != REQUEST_KIND_SOURCE_DEGRADED
    assert plan.service_id == ""
    assert plan.service_params is None


def test_explicitly_invalid_category_degrades_with_honest_marker():
    plan = normalize_l1_plan({"action": "reply", "request_kind": "mystery"})
    assert plan.request_kind == REQUEST_KIND_ORDINARY
    assert plan.request_kind_source == REQUEST_KIND_SOURCE_DEGRADED
    assert plan.request_kind_is_degraded() is True


def test_unknown_service_id_degrades_instead_of_charging():
    plan = normalize_l1_plan({
        "action": "reply", "request_kind": "managed_service",
        "service_id": "free_money", "service_params": {"description": "x"}})
    assert plan.request_kind == REQUEST_KIND_ORDINARY
    assert plan.request_kind_source == REQUEST_KIND_SOURCE_DEGRADED
    assert plan.service_id == ""


def test_natural_products_include_avatar_and_personality_vote():
    from services.shop_catalog import NATURAL_PRODUCT_VALUES
    assert {"avatar", "personality_vote"} <= NATURAL_PRODUCT_VALUES
    for service_id in ("avatar", "personality_vote"):
        plan = normalize_l1_plan({
            "action": "reply", "request_kind": "managed_service",
            "service_id": service_id,
            "service_params": {"description": "смени аватар"}})
        assert plan.request_kind == REQUEST_KIND_MANAGED_SERVICE
        assert plan.service_id == service_id
        assert plan.service_params is not None
        assert plan.service_params.description == "смени аватар"


def test_service_fields_without_category_are_ambiguous_not_silent():
    # A purchase-like plan that forgot request_kind must not silently become a
    # free Writer answer: structural ambiguity -> honest clarification marker.
    plan = normalize_l1_plan({
        "action": "reply", "service_id": "task",
        "service_params": {"description": "x", "duration_seconds": 60}})
    assert plan.request_kind == REQUEST_KIND_ORDINARY
    assert plan.request_kind_source == REQUEST_KIND_SOURCE_DEGRADED
    assert plan.request_kind_is_degraded() is True


def test_ordinary_and_deferred_self_never_keep_service_fields():
    for kind in (REQUEST_KIND_ORDINARY, REQUEST_KIND_DEFERRED_SELF):
        plan = normalize_l1_plan({
            "action": "reply", "request_kind": kind,
            "service_id": "task",
            "service_params": {"description": "x", "duration_seconds": 60}})
        assert plan.request_kind == kind
        assert plan.service_id == ""
        assert plan.service_params is None


def test_admin_action_carries_only_request_dimensions_not_authority():
    # Contract B.1/B.4 + MODERATION-STRUCTURED-PARAMS-01: admin_action may
    # carry the typed dimensions of the request (action/target/term/conditions)
    # so the intake does not guess them again, but never price/grant/chat/user
    # ids: authority and identity stay server-side.
    plan = normalize_l1_plan({
        "action": "reply", "request_kind": "admin_action",
        "service_id": "moderation",
        "service_params": {"description": "бан", "duration_seconds": 60,
                           "action": "ban", "target_username": "leha",
                           "grant": "fake", "price_xtr": 0,
                           "chat_id": 1, "user_id": 2,
                           "target_user_id": 5005}})
    assert plan.request_kind == REQUEST_KIND_ADMIN_ACTION
    assert plan.service_id == ""
    params = plan.service_params
    assert params is not None
    assert params.action == "ban"
    assert params.target_username == "leha"
    assert params.duration_seconds == 60
    for key in ("grant", "price_xtr", "chat_id", "user_id",
                "target_user_id"):
        assert not hasattr(params, key)


def test_replan_is_stable_for_a_free_reminder():
    raw = {"action": "reply", "request_kind": "deferred_self"}
    first = normalize_l1_plan(raw)
    second = normalize_l1_plan(raw)          # replan / retry re-normalizes
    assert first.request_kind == second.request_kind == REQUEST_KIND_DEFERRED_SELF
    assert first.service_id == second.service_id == ""
    assert not second.request_kind_is_degraded()


# ---------------------------------------------------------------------------
# managed_service: existing paid checkout, order only after confirm
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_managed_task_offer_creates_order_only_on_confirm():
    stack = _setup(make_stack(effects=_effects()))
    message = FakeMessage("бот, весь день отвечай Лёхе на латинском",
                          bot=stack.bot, message_id=777)
    plan = make_service_plan(
        "task", description="весь день отвечай Лёхе на латинском",
        duration_seconds=86400)
    assert await panel_handler.execute_service_request(plan, message) is True

    assert len(stack.bot.sent) == 1
    sent = stack.bot.sent[0]
    eph = sent.get("ephemeral_message_parameters")
    assert getattr(eph, "receiver_user_id", None) == BUYER
    assert "Поручение: весь день отвечай Лёхе на латинском" in sent["text"]
    assert "Срок поручения: 1 день" in sent["text"]
    assert "Стоимость: 50 ★" in sent["text"]
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "preview"
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 50
    order = stack.store.list_by_user(BUYER)[0]
    assert order.product_key is ProductKey.TASK

    again = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(again)
    assert len(stack.bot.invoices) == 1
    assert len(stack.store.list_by_user(BUYER)) == 1


@pytest.mark.asyncio
async def test_managed_personality_missing_duration_offers_real_tariffs():
    stack = _setup(make_stack(effects=_effects(), values=settings_values()))
    message = FakeMessage("бот, стань злым", bot=stack.bot, message_id=778)
    plan = make_service_plan("personality", description="злым",
                             duration_seconds=None)
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_duration"
    assert "Выбери срок" in stack.bot.sent[0]["text"]
    data = _sent_data(stack.bot.sent[0])
    assert any(item.startswith(f"sp:nd:{session.token}:3600") for item in data)
    assert any(item.startswith(f"sp:nd:{session.token}:21600") for item in data)
    assert stack.store.list_by_user(BUYER) == []

    choose = FakeCallback(f"sp:nd:{session.token}:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(choose)
    assert session.stage == "preview"
    assert session.duration_seconds == 3600
    preview = stack.bot.edited[-1]
    assert "Личность: злым" in preview["text"]
    assert "Срок личности: 1 час" in preview["text"]
    assert "Стоимость: 10 ★" in preview["text"]
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_natural_repeated_duration_chooses_exact_tier_by_id():
    values = {
        "shop.products.personality.tiers": [
            {"tier_id": "dup-a", "name": "Час A", "duration_seconds": 3600,
             "price_xtr": 10, "order": 0},
            {"tier_id": "dup-b", "name": "Час B", "duration_seconds": 3600,
             "price_xtr": 20, "order": 1},
        ],
    }
    stack = _setup(make_stack(effects=_effects(), values=values))
    message = FakeMessage("бот, стань злым", bot=stack.bot, message_id=790)
    plan = make_service_plan("personality", description="злым",
                             duration_seconds=None)
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_duration"
    data = _sent_data(stack.bot.sent[0])
    choices = [item for item in data
               if item.startswith(f"sp:nd:{session.token}:")]
    assert len(choices) == 2
    assert {panel.parse_callback(item).tier_id for item in choices} == {
        "dup-a", "dup-b"}
    selected = next(item for item in choices if item.endswith("dup-b"))
    await panel_handler.shop_panel_callback(
        FakeCallback(selected, bot=stack.bot))
    assert session.stage == "preview"
    assert session.tier_id == "dup-b"
    # The preview/quote uses the clicked tier (20), never the first match (10).
    assert "Стоимость: 20 ★" in stack.bot.edited[-1]["text"]
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_natural_indefinite_tier_is_not_offered():
    values = {
        "shop.products.personality.tiers": [
            {"tier_id": "forever", "name": "Навсегда", "indefinite": True,
             "price_xtr": 100, "order": 0},
        ],
    }
    stack = _setup(make_stack(effects=_effects(), values=values))
    message = FakeMessage("бот, стань злым", bot=stack.bot, message_id=791)
    plan = make_service_plan("personality", description="злым",
                             duration_seconds=None)
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_duration"
    text = stack.bot.sent[0]["text"]
    # A temporary personality has no indefinite executor: the configured tier
    # is shown as unavailable, never offered as a purchasable choice.
    assert "бессрочный срок пока не поддерживается" in text.lower()
    data = _sent_data(stack.bot.sent[0])
    assert not any("forever" in item for item in data)
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_managed_personality_missing_description_asks_one_question():
    stack = _setup(make_stack(effects=_effects(), values=settings_values()))
    message = FakeMessage("бот, измени характер на час", bot=stack.bot,
                          message_id=779)
    plan = make_service_plan("personality", description="",
                             duration_seconds=3600)
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_description"
    assert "каким я должен стать" in stack.bot.sent[0]["text"]

    follow = FakeMessage(
        "как старый пират", bot=stack.bot, message_id=780,
        reply_to_message=_session_reply_anchor(session, stack.bot))
    assert await panel_handler.try_pending_session(
        stack.bot, follow, follow.text) is True
    assert session.stage == "preview"
    assert "Личность: как старый пират" in stack.bot.edited[-1]["text"]
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_edit_and_cancel_do_not_create_order():
    stack = _setup(make_stack(effects=_effects()))
    message = FakeMessage("бот, первое поручение", bot=stack.bot,
                          message_id=781)
    plan = make_service_plan("task", description="первое поручение",
                             duration_seconds=0)
    await panel_handler.execute_service_request(plan, message)
    session = panel_handler._sessions.get(CHAT, BUYER)
    edit = FakeCallback(f"sp:e:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(edit)
    assert session.stage == "awaiting_description"

    follow = FakeMessage(
        "второе поручение", bot=stack.bot, message_id=782,
        reply_to_message=_session_reply_anchor(session, stack.bot))
    assert await panel_handler.try_pending_session(
        stack.bot, follow, follow.text) is True
    assert session.stage == "preview"
    assert "Поручение: второе поручение" in stack.bot.edited[-1]["text"]
    assert stack.store.list_by_user(BUYER) == []

    cancel = FakeCallback(f"sp:x:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(cancel)
    assert panel_handler._sessions.get(CHAT, BUYER) is None
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_confirmation_is_bound_to_real_user_and_chat():
    stack = _setup(make_stack(effects=_effects()))
    message = FakeMessage("бот, поручение", bot=stack.bot, message_id=783)
    await panel_handler.execute_service_request(
        make_service_plan("task", description="поручение",
                          duration_seconds=0), message)
    session = panel_handler._sessions.get(CHAT, BUYER)
    other = FakeCallback(f"sp:c:{session.token}", user_id=OTHER,
                         bot=stack.bot)
    await panel_handler.shop_panel_callback(other)
    assert other.answers[-1]["show_alert"] is True
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []


# ---------------------------------------------------------------------------
# existing price semantics: free (NULL / 0) and admin bypass
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize("values", [{"shop.products.task.price_xtr": None},
                                    {},
                                    {"shop.products.task.price_xtr": 0}])
async def test_free_task_runs_without_invoice(values):
    # Owner audit §3: NULL/unset price on an implemented available service is a
    # free launch, not "no executor / cannot order". The free order runs through
    # the SAME durable executor queue as a paid one (zero_price authorization).
    stack = _setup(make_stack(effects=_effects(), values=values))
    message = FakeMessage("бот, бесплатное поручение", bot=stack.bot,
                          message_id=784)
    await panel_handler.execute_service_request(
        make_service_plan("task", description="бесплатное поручение",
                          duration_seconds=0), message)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert "Бесплатно" in stack.bot.sent[0]["text"]
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.quote.authorization_source.value == "zero_price"
    assert stack.queue.orders


@pytest.mark.asyncio
async def test_admin_bypass_runs_paid_product_without_charge():
    from tests.test_shop_panel import FakeAccess

    stack = _setup(make_stack(effects=_effects(), values=settings_values(),
                              access=FakeAccess(admin=True)))
    message = FakeMessage("бот, админ проверка", bot=stack.bot,
                          message_id=785)
    await panel_handler.execute_service_request(
        make_service_plan("task", description="админ проверка",
                          duration_seconds=0), message)
    session = panel_handler._sessions.get(CHAT, BUYER)
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.quote.authorization_source.value == "admin_bypass"
    assert stack.queue.orders
    assert stack.grants.issued


@pytest.mark.asyncio
async def test_image_pack_purchase_uses_existing_catalog_and_invoice():
    stack = _setup(make_stack(effects=_effects(), values=settings_values()))
    message = FakeMessage("бот, купи ещё генераций", bot=stack.bot,
                          message_id=787)
    plan = make_service_plan("image_generation", description="")
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "preview"
    preview = stack.bot.sent[0]
    assert "Пакет" in preview["text"]
    assert "20 ★" in preview["text"]
    assert stack.store.list_by_user(BUYER) == []

    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    order = stack.store.list_by_user(BUYER)[0]
    assert order.product_key is ProductKey.IMAGE_GENERATION


@pytest.mark.asyncio
async def test_moderation_request_uses_existing_semantic_intake():
    effects = _effects()
    stack = make_stack(effects=effects)
    intake = make_intake(stack, payload=MUTE_JSON)
    _setup(stack)
    reply = FakeMessage("сообщение Лёхи", user_id=5005, message_id=301,
                        chat_id=CHAT)
    reply.from_user.first_name = "Лёха"
    reply.from_user.username = "u5005"
    message = FakeMessage("бот, заткни Лёху на день", bot=stack.bot,
                          message_id=786, reply_to_message=reply)
    plan = make_service_plan("moderation",
                             description="заткнуть Лёху на день",
                             duration_seconds=86400)
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview"
    assert session.intake_session_id
    preview = stack.bot.sent[0]
    assert preview["text"].startswith("Замутить @u5005 на 1 день?")
    assert "Действие:" not in preview["text"]
    assert stack.store.list_by_user(BUYER) == []

    fingerprint = str((intake._store.session(
        session.intake_session_id).preview or {}).get("fingerprint") or "")
    confirm = FakeCallback(f"sp:ic:{session.token}:{fingerprint}", bot=stack.bot)
    await panel_handler.shop_panel_callback(confirm)
    assert session.stage == "done"
    assert len(stack.bot.invoices) == 1
    order = stack.store.list_by_user(BUYER)[0]
    assert order.product_key is ProductKey.MODERATION
    assert intake._store.session(session.intake_session_id).state == "purchased"


# ---------------------------------------------------------------------------
# Direct routing: plan category decides the path (P6b), both directions
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_direct_managed_service_plan_short_circuits_writer(monkeypatch):
    service = make_direct_service()
    seen = []

    async def fake_plan(*args, **kwargs):
        return make_service_plan("personality", description="злым",
                                 duration_seconds=3600), {}

    async def executor(plan, message):
        seen.append(plan.service_id)
        return True

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.service_request = executor
    await service.handle(direct_bot(), direct_message(
        text="бот, стань злым на час"), direct_user())
    assert seen == ["personality"]
    assert service.llm.call_count == 0          # Writer not called


@pytest.mark.asyncio
async def test_direct_ordinary_plan_never_calls_service_request(monkeypatch):
    service = make_direct_service()
    seen = []

    async def fake_plan(*args, **kwargs):
        return L1Plan(action="reply",
                      request_kind=REQUEST_KIND_ORDINARY), {}

    async def executor(plan, message):
        seen.append(plan.service_id)
        return True

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.service_request = executor
    await service.handle(direct_bot(), direct_message(text="бот, привет"),
                         direct_user())
    assert seen == []
    assert service.llm.call_count >= 1          # ordinary Writer path ran


@pytest.mark.asyncio
async def test_direct_degraded_category_asks_without_writer(monkeypatch):
    service = make_direct_service()
    plan = normalize_l1_plan({"action": "reply", "request_kind": "mystery"})
    bot = direct_bot()

    async def fake_plan(*args, **kwargs):
        return plan, {}

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    await service.handle(bot, direct_message(text="бот, сделай что-то"),
                         direct_user())
    assert service.llm.call_count == 0          # no free Writer guess
    assert bot.send_message.await_count >= 1
    sent_text = str(bot.send_message.await_args.args[-1])
    assert "Уточни" in sent_text


# ---------------------------------------------------------------------------
# admin_action (contract B.2/B.4): only the existing moderation vote/grant
# path executes; the plan text is not an authority and never a free answer.
# ---------------------------------------------------------------------------
def _admin_plan(*, source="llm") -> L1Plan:
    plan = L1Plan(action="reply",
                  request_kind=REQUEST_KIND_ADMIN_ACTION,
                  request_kind_source=REQUEST_KIND_SOURCE_LLM)
    plan.source = source
    return plan


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["llm", "repair"])
async def test_direct_admin_action_plan_uses_server_path_not_writer(
        monkeypatch, source):
    service = make_direct_service()
    seen = []

    async def fake_plan(*args, **kwargs):
        return _admin_plan(source=source), {}

    async def executor(plan, message):
        seen.append((plan.request_kind, plan.source))
        return True

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.service_request = executor
    await service.handle(direct_bot(),
                         direct_message(text="бот, ограничь Петю"),
                         direct_user())
    assert seen == [(REQUEST_KIND_ADMIN_ACTION, source)]
    assert service.llm.call_count == 0          # Writer not called


@pytest.mark.asyncio
@pytest.mark.parametrize("available", [None, False])
async def test_direct_admin_action_without_server_path_refuses_not_writer(
        monkeypatch, available):
    service = make_direct_service()
    bot = direct_bot()
    plan = _admin_plan()

    async def fake_plan(*args, **kwargs):
        return plan, {}

    async def unavailable(plan, message):
        return False                            # existing path unavailable

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.service_request = None if available is None else unavailable
    await service.handle(bot, direct_message(text="бот, забань Петю"),
                         direct_user())
    assert service.llm.call_count == 0          # no free Writer answer
    assert bot.send_message.await_count >= 1
    sent_text = str(bot.send_message.await_args.args[-1])
    assert "не удалось" in sent_text.lower()
    assert "не списан" not in sent_text.lower()
    assert "голосованием" in sent_text          # names the real server path


@pytest.mark.asyncio
async def test_direct_admin_action_from_untrusted_source_refuses_not_writer(
        monkeypatch):
    service = make_direct_service()
    bot = direct_bot()
    seen = []
    plan = _admin_plan(source="fallback")

    async def fake_plan(*args, **kwargs):
        return plan, {}

    async def executor(pl, message):
        seen.append(pl.request_kind)
        return True

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.service_request = executor
    await service.handle(bot, direct_message(text="бот, забань Петю"),
                         direct_user())
    assert seen == []                           # never reaches the executor
    assert service.llm.call_count == 0
    sent_text = str(bot.send_message.await_args.args[-1])
    assert "голосованием" in sent_text


@pytest.mark.asyncio
async def test_direct_admin_action_starts_moderation_checkout_not_free_order(
        monkeypatch):
    stack = _setup(make_stack(effects=_effects()))
    make_intake(stack, payload=MUTE_JSON)
    service = make_direct_service()
    service.service_request = panel_handler.execute_service_request

    async def fake_plan(*args, **kwargs):
        return _admin_plan(), {}

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    target = FakeMessage("сообщение Лёхи", user_id=5005, message_id=301,
                         chat_id=CHAT)
    target.from_user.first_name = "Лёха"
    target.from_user.username = "u5005"
    message = FakeMessage("бот, ограничь Лёху на день", bot=stack.bot,
                          user_id=BUYER, chat_id=CHAT, message_id=786,
                          reply_to_message=target)
    await service.handle(stack.bot, message, message.from_user)

    assert service.llm.call_count == 0          # Writer not called
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview"
    assert stack.store.list_by_user(BUYER) == []   # nothing charged/executed
    assert not stack.grants.issued                  # vote/grant still required
    assert stack.bot.sent[0]["text"].startswith(
        "Замутить @u5005 на 1 день?")
    assert "Действие:" not in stack.bot.sent[0]["text"]


@pytest.mark.asyncio
async def test_direct_disallowed_plan_refuses_without_writer(monkeypatch):
    service = make_direct_service()
    bot = direct_bot()
    plan = L1Plan(action="reply",
                  request_kind=REQUEST_KIND_DISALLOWED,
                  request_kind_source=REQUEST_KIND_SOURCE_LLM)

    async def fake_plan(*args, **kwargs):
        return plan, {}

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    await service.handle(bot, direct_message(text="бот, сделай запрещённое"),
                         direct_user())
    assert service.llm.call_count == 0          # no Writer narration
    sent_text = str(bot.send_message.await_args.args[-1])
    assert "не выполняю" in sent_text


@pytest.mark.asyncio
async def test_direct_managed_service_failure_refuses_not_writer(monkeypatch):
    service = make_direct_service()
    bot = direct_bot()

    async def fake_plan(*args, **kwargs):
        return make_service_plan("personality", description="злым",
                                 duration_seconds=3600), {}

    async def executor(plan, message):
        return False

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.service_request = executor
    await service.handle(bot, direct_message(text="бот, стань злым на час"),
                         direct_user())
    assert service.llm.call_count == 0
    sent_text = str(bot.send_message.await_args.args[-1])
    assert "не могу" in sent_text.lower()


# ---------------------------------------------------------------------------
# R3-B1: the request category/source is classified before the action matrix.
# A low-confidence `silent` on a paid/admin request is demoted to `reply` and
# executed; any other action ends in a deterministic server refusal. A
# `disallowed` plan never executes or narrates an effect for any action.
# ---------------------------------------------------------------------------
def _action_plan(kind, *, action, confidence, source="llm") -> L1Plan:
    return L1Plan(
        action=action,
        request_kind=kind,
        request_kind_source=REQUEST_KIND_SOURCE_LLM,
        confidence=confidence,
        confidence_bucket=confidence_bucket(confidence),
        source=source,
    )


_SERVICE_KINDS = [REQUEST_KIND_ADMIN_ACTION, REQUEST_KIND_MANAGED_SERVICE]
_SERVICE_REFUSAL_MARKERS = {
    REQUEST_KIND_ADMIN_ACTION: "голосованием",
    REQUEST_KIND_MANAGED_SERVICE: "не могу запустить",
}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", _SERVICE_KINDS)
@pytest.mark.parametrize("source", ["llm", "repair"])
async def test_direct_service_silent_low_confidence_demotes_to_executor(
        monkeypatch, kind, source):
    service = make_direct_service()
    seen = []
    plan = _action_plan(kind, action="silent", confidence=0.0, source=source)

    async def fake_plan(*args, **kwargs):
        return plan, {}

    async def executor(pl, message):
        seen.append((pl.request_kind, pl.action))
        return True

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.service_request = executor
    # Not a structural direct request: `silent` is not force-demoted earlier.
    await service.handle(direct_bot(), direct_message(text="забань Петю"),
                         direct_user())
    assert seen == [(kind, "reply")]
    assert service.llm.call_count == 0          # Writer not called


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", _SERVICE_KINDS)
@pytest.mark.parametrize("source", ["llm", "repair"])
@pytest.mark.parametrize("action,confidence", [
    ("silent", 1.0), ("react", 0.0), ("react", 1.0)])
async def test_direct_service_non_reply_action_refuses_not_writer(
        monkeypatch, kind, source, action, confidence):
    service = make_direct_service()
    bot = direct_bot()
    seen = []
    plan = _action_plan(kind, action=action, confidence=confidence,
                        source=source)

    async def fake_plan(*args, **kwargs):
        return plan, {}

    async def executor(pl, message):
        seen.append(pl.request_kind)
        return True

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.service_request = executor
    await service.handle(bot, direct_message(text="забань Петю"),
                         direct_user())
    assert seen == []                           # executor not called
    assert service.llm.call_count == 0          # Writer not called
    sent_text = str(bot.send_message.await_args.args[-1])
    assert _SERVICE_REFUSAL_MARKERS[kind] in sent_text


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", _SERVICE_KINDS)
@pytest.mark.parametrize("action,confidence", [
    ("reply", 0.0), ("reply", 1.0)])
async def test_direct_service_untrusted_source_refuses_not_writer(
        monkeypatch, kind, action, confidence):
    service = make_direct_service()
    bot = direct_bot()
    seen = []
    plan = _action_plan(kind, action=action, confidence=confidence,
                        source="fallback")

    async def fake_plan(*args, **kwargs):
        return plan, {}

    async def executor(pl, message):
        seen.append(pl.request_kind)
        return True

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.service_request = executor
    await service.handle(bot, direct_message(text="забань Петю"),
                         direct_user())
    assert seen == []
    assert service.llm.call_count == 0
    sent_text = str(bot.send_message.await_args.args[-1])
    assert _SERVICE_REFUSAL_MARKERS[kind] in sent_text


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["llm", "repair"])
@pytest.mark.parametrize("action,confidence", [
    ("reply", 0.0), ("silent", 0.0), ("silent", 1.0),
    ("react", 0.0), ("react", 1.0)])
async def test_direct_disallowed_any_action_refuses_without_writer(
        monkeypatch, source, action, confidence):
    service = make_direct_service()
    bot = direct_bot()
    seen = []
    plan = _action_plan(REQUEST_KIND_DISALLOWED, action=action,
                        confidence=confidence, source=source)

    async def fake_plan(*args, **kwargs):
        return plan, {}

    async def executor(pl, message):
        seen.append(pl.request_kind)
        return True

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.service_request = executor
    await service.handle(bot, direct_message(text="забань Петю"),
                         direct_user())
    assert seen == []
    assert service.llm.call_count == 0          # no Writer narration
    sent_text = str(bot.send_message.await_args.args[-1])
    assert "не выполняю" in sent_text


# ---------------------------------------------------------------------------
# restart: the managed draft (and its category-derived stage) survives
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_managed_duration_draft_survives_restart(tmp_path):
    from services.shop_panel_store import SQLitePanelDraftStore
    from tests.test_shop_panel import NOW

    stack = make_stack(effects=_effects(), values=settings_values())
    store = SQLitePanelDraftStore(str(tmp_path / "drafts.db"),
                                  now_fn=lambda: NOW)
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        message = FakeMessage("бот, стань злым", bot=stack.bot, message_id=801)
        plan = make_service_plan("personality", description="злым",
                                 duration_seconds=None)
        assert await panel_handler.execute_service_request(plan, message) is True
        first = store.peek(CHAT, BUYER)
        assert first is not None and first.stage == "awaiting_duration"
        token = first.token
    finally:
        store.close()

    second = SQLitePanelDraftStore(str(tmp_path / "drafts.db"),
                                   now_fn=lambda: NOW)
    panel_handler.setup_shop_panel(stack.service, store=second)
    try:
        resumed = second.peek(CHAT, BUYER)
        assert resumed is not None and resumed.token == token
        assert resumed.stage == "awaiting_duration"
        assert resumed.description == "злым"
        choose = FakeCallback(f"sp:nd:{token}:3600", bot=stack.bot)
        await panel_handler.shop_panel_callback(choose)
        assert second.by_token(token, CHAT, BUYER).stage == "preview"
        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].product_key is ProductKey.PERSONALITY
    finally:
        second.close()


# ---------------------------------------------------------------------------
# initiative never starts a shop service (contract F10)
# ---------------------------------------------------------------------------
def test_autonomous_managed_service_plan_is_ignored():
    from services.direct_chat_service import _ignore_autonomous_service_plan

    plan = make_service_plan("task", description="x", duration_seconds=60)
    returned = _ignore_autonomous_service_plan(plan, CHAT)
    assert returned is plan
    assert plan.request_kind == REQUEST_KIND_ORDINARY
    assert plan.service_id == ""


def test_autonomous_admin_action_plan_is_ignored():
    from services.direct_chat_service import _ignore_autonomous_service_plan

    plan = _admin_plan()
    returned = _ignore_autonomous_service_plan(plan, CHAT)
    assert returned is plan
    assert plan.request_kind == REQUEST_KIND_ORDINARY
    assert plan.request_kind_is_degraded() is True

@pytest.mark.asyncio
async def test_composite_admin_action_runs_free_and_protected_parts(monkeypatch):
    """M29: both the free and the protected parts execute; no free bypass."""
    service = make_direct_service()
    calls = []

    async def fake_plan(*args, **kwargs):
        return normalize_l1_plan({
            "action": "reply",
            "request_kind": "admin_action",
            "free_task": {"needed": True, "kind": "message",
                          "text": "Сейчас ограничу."},
        }), {}

    async def free_task(plan, message, *, chat_id, snapshot=None):
        calls.append(("free", chat_id))
        return {"handled": True, "suppress_writer": True,
                "reason": "delivered"}

    async def service_request(plan, message):
        calls.append(("protected", plan.request_kind))
        return True

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.free_task = free_task
    service.service_request = service_request
    await service.handle(direct_bot(),
                         direct_message(text="ограничь Петю и скажи об этом"),
                         direct_user())
    assert calls == [("free", -1001234567890), ("protected", REQUEST_KIND_ADMIN_ACTION)]
    assert service.llm.call_count == 0


@pytest.mark.asyncio
async def test_composite_free_part_does_not_mask_failed_protected_part(monkeypatch):
    """M29 negative: free success must not make a failed admin part look done."""
    service = make_direct_service()
    bot = direct_bot()

    async def fake_plan(*args, **kwargs):
        return normalize_l1_plan({
            "action": "reply",
            "request_kind": "admin_action",
            "free_task": {"needed": True, "kind": "message", "text": "Готово."},
        }), {}

    async def free_task(plan, message, *, chat_id, snapshot=None):
        return {"handled": True, "suppress_writer": True}

    async def service_request(plan, message):
        return False

    monkeypatch.setattr(service, "_plan_direct_l1", fake_plan)
    service.free_task = free_task
    service.service_request = service_request
    await service.handle(bot, direct_message(text="ограничь и скажи"),
                         direct_user())
    sent = " ".join(str(call.kwargs.get("text") or (call.args[-1] if call.args else "")) for call in bot.send_message.await_args_list)
    assert "Свободная часть выполнена" in sent
    assert "ничего не исполнено" not in sent

@pytest.mark.asyncio
async def test_composite_free_and_moderation_uses_real_adapters(tmp_path):
    """M29 e2e: real free_tasks adapter + real moderation checkout/invoice."""
    from services import free_tasks, managed_directives
    from services.database import DatabaseService
    from tests.test_shop_panel import (
        FakeCallback, NOW, make_intake, make_stack,
    )

    db = DatabaseService(str(tmp_path / "composite.db"))
    await db.initialize()
    effects = _effects()
    stack = _setup(make_stack(effects=effects))
    make_intake(stack)
    try:
        async def _sender(chat_id, text, reply_to=None):
            return await stack.bot.send_message(
                chat_id=chat_id, text=text,
                reply_to_message_id=reply_to)

        free_tasks.setup(
            db,
            executor=managed_directives.build_tool_executor(
                None, stack.bot, db=db, sender=_sender,
                now_fn=lambda: int(NOW.timestamp())),
            sender=_sender, clock=lambda: NOW.timestamp())
        service = make_direct_service()
        service.free_task = free_tasks.submit_plan
        service.service_request = panel_handler.execute_service_request

        async def fake_plan(*args, **kwargs):
            return normalize_l1_plan({
                "action": "reply",
                "request_kind": "admin_action",
                "free_task": {"needed": True, "kind": "message",
                              "text": "Сейчас ограничу."},
            }), {}

        service._plan_direct_l1 = fake_plan
        reply = SimpleNamespace(
            message_id=301, text="сообщение Лёхи",
            from_user=SimpleNamespace(
                id=5005, username="u5005", first_name="Лёха"))
        message = direct_message(text="ограничь Лёху и скажи об этом",
                                 user=direct_user(10))
        message.reply_to_message = reply
        message.bot = stack.bot
        message.send_message = None
        message.edit_message_text = None

        async def _answer(text, **kwargs):
            return None

        message.answer = _answer
        await service.handle(stack.bot, message, direct_user(10))

        # Free part really sent through the existing free-task directive
        # runner; it has no invoice/payment.
        free_texts = [str(item.get("text") or "")
                      for item in stack.bot.sent]
        assert any("Сейчас ограничу" in text for text in free_texts)
        session = panel_handler._sessions.get(int(message.chat.id), 10)
        assert session is not None and session.stage == "intake_preview"
        assert stack.bot.invoices == []

        # Protected part goes through the existing moderation checkout and
        # creates the standard invoice/order only after confirmation.
        fingerprint = str((stack.intake._store.session(
            session.intake_session_id).preview or {}).get("fingerprint") or "")
        confirm = FakeCallback(
            f"sp:ic:{session.token}:{fingerprint}", user_id=10,
            chat_id=int(message.chat.id), bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        assert session.stage == "done"
        assert len(stack.bot.invoices) == 1
        order = stack.store.list_by_user(10)[0]
        assert order.product_key is ProductKey.MODERATION
        assert any(str(item.get("chat_id")) == "10"
                   for item in stack.bot.invoices)
    finally:
        free_tasks.reset()
        await db.close()


@pytest.mark.asyncio
async def test_open_session_does_not_swallow_unrelated_text():
    """An open checkout is state, not a global text mode."""
    stack = _setup(make_stack(effects=_effects()))
    message = FakeMessage("бот, измени характер на час", bot=stack.bot,
                          message_id=783)
    plan = make_service_plan("personality", description="",
                             duration_seconds=3600)
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_description"

    unrelated = FakeMessage("что нового в мире?", bot=stack.bot,
                            message_id=784)
    assert await panel_handler.try_pending_session(
        stack.bot, unrelated, unrelated.text) is False
    assert session.stage == "awaiting_description"
    assert panel_handler._sessions.get(CHAT, BUYER) is session


def test_l1_service_params_preserve_action_target_and_term():
    """L1-established moderation params survive into the specialized intake."""
    params = normalize_service_params({
        "description": "замьютить Лёху на час",
        "duration_seconds": 3600,
        "action": "mute",
        "target_username": "Leha",
        "target_label": "Лёха",
        "target_ref": "p3",
        "match_media": "video",
        "effect_duration_seconds": 600,
    })
    assert params is not None
    assert params.action == "mute"
    assert params.target_username == "Leha"
    assert params.target_label == "Лёха"
    assert params.target_ref == "p3"
    assert params.duration_seconds == 3600
    assert params.match_media == "video"
    assert params.effect_duration_seconds == 600


def test_kick_is_not_converted_to_a_timed_mute():
    from services import shop_moderation_intent as moderation

    target = moderation.ReplyTarget(user_id=777, name="Target")
    intent, reason, _missing = moderation.build_intent(
        moderation.ParsedIntent(capability=moderation.CAP_KICK),
        reply=None, buyer_user_id=1, fallback_seconds=None,
        max_seconds=366 * 86400, proposal_text="кикни его", target=target)
    assert reason == ""
    assert intent is not None
    assert intent.capability == moderation.CAP_KICK
    assert intent.duration_seconds is None


@pytest.mark.asyncio
async def test_open_moderation_draft_continues_same_durable_intake():
    """A later L1 turn of the same product continues the open draft.

    Recreating the panel session on every turn would discard
    ``intake_session_id`` and the parameters already established, producing
    the cyclic "what action?" clarification. A genuinely different product
    still supersedes (see ``_continuable_session``).
    """
    effects = _effects()
    stack = make_stack(effects=effects)
    make_intake(stack, payload=json.dumps({
        "capability": "mute", "duration_seconds": None,
        "target_ref": "reply", "needs_clarification": False}))
    _setup(stack)
    reply = FakeMessage("сообщение Лёхи", user_id=5005, message_id=301,
                        chat_id=CHAT)
    reply.from_user.first_name = "Лёха"
    reply.from_user.username = "u5005"
    message = FakeMessage("бот, заткни Лёху", bot=stack.bot,
                          message_id=788, reply_to_message=reply)
    plan = make_service_plan("moderation", description="заткнуть Лёху")
    assert await panel_handler.execute_service_request(plan, message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_description"
    first_intake_id = session.intake_session_id
    assert first_intake_id

    second = FakeMessage("на час", bot=stack.bot, message_id=789)
    plan2 = make_service_plan("moderation", description="на час",
                              duration_seconds=3600, relation="continue")
    assert await panel_handler.execute_service_request(plan2, second) is True
    same = panel_handler._sessions.get(CHAT, BUYER)
    assert same is session
    # Same durable intake: the established action/target were not discarded.
    assert same.intake_session_id == first_intake_id
    stored = same.intake_session_id
    assert stored and same.stage in ("awaiting_description", "intake_preview")


@pytest.mark.asyncio
async def test_open_personality_draft_continues_without_a_telegram_reply():
    """An L1 `managed_service` turn answers the open draft; reply is optional."""
    stack = make_stack(effects=_effects())
    _setup(stack)
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_description"

    message = FakeMessage("Будь дерзким", bot=stack.bot, message_id=791)
    plan = make_service_plan("personality", description="Будь дерзким",
                             duration_seconds=3600, relation="continue")
    assert await panel_handler.execute_service_request(plan, message) is True
    same = panel_handler._sessions.get(CHAT, BUYER)
    assert same is session
    assert same.stage == "preview"
    assert same.description == "Будь дерзким"


def test_admin_action_plan_carries_structured_moderation_params():
    """L1 -> Action Router: admin_action keeps the typed moderation request.

    The values are dimensions of the request, not authority or price: numeric
    user_id is never accepted from the model, and the server resolver remains
    the only identity source.
    """
    from services.direct_l1 import (
        REQUEST_KIND_ADMIN_ACTION,
        normalize_l1_plan,
        normalize_service_params,
    )

    plan = normalize_l1_plan({
        "action": "reply",
        "request_kind": "admin_action",
        "service_params": {
            "description": "забань @leha на час",
            "duration_seconds": 3600,
            "action": "ban",
            "target_username": "leha",
            "target_label": "Лёха",
            "indefinite": False,
        },
    })
    assert plan is not None
    assert plan.request_kind == REQUEST_KIND_ADMIN_ACTION
    assert plan.service_id == ""
    assert plan.service_params is not None
    assert plan.service_params.action == "ban"
    assert plan.service_params.target_username == "leha"
    assert plan.service_params.target_label == "Лёха"
    assert plan.service_params.duration_seconds == 3600
    assert not hasattr(plan.service_params, "target_user_id")

    # A numeric identity supplied by the model is dropped, never trusted.
    params = normalize_service_params({
        "description": "забань его",
        "action": "ban",
        "target_user_id": 5005,
    })
    assert params is not None
    assert params.action == "ban"
    assert not hasattr(params, "target_user_id")
