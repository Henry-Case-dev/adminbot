"""SELF-CAPABILITY-TRUTH-NATURAL-01 — runtime capability self-awareness.

The single projection ``services.self_capability_truth`` is verified as a
machine-readable, live-registry-derived contract for Planner, Writer, the
existing SelfModel, the existing ``get_current_state`` read-only tool and the
natural Dispatcher/shop path.  No authorial prompt, Personality Core or
static second capability table is introduced.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from config.settings import settings
from handlers import shop_panel as panel_handler
from services import addressee_resolution as addressees
from services import capability_catalog as catalog
from services import capability_registry as caps
from services import chat_access
from services import direct_capabilities as dc
from services import mca_self_model as self_model
from services import self_capability_truth as sct
from services import shop_catalog
from services import shop_moderation_intent as moderation
from services.shop_catalog import ProductKey
from services.shop_vote_integrity import VOTE_OPTIONS
from tests.support.shop_catalog_factory import test_catalog


CHAT = -1001234567890
BUYER = 7001
OWNER_ID = int(settings.ADMIN_USER_ID)


@pytest.fixture(autouse=True)
def _clean_registry_cache():
    caps.reset_cache()
    yield
    caps.reset_cache()


def _catalog_values(**overrides):
    values = {
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.enabled": True,
        "shop.products.personality.price_xtr": 40,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.enabled": True,
        "shop.products.task.price_xtr": 0,
        "shop.products.moderation.enabled": True,
        "shop.moderation.actions.mute.pricing_mode": "free",
        "shop.moderation.actions.kick.pricing_mode": "fixed",
        "shop.moderation.actions.kick.price_xtr": 75,
        "shop.moderation.actions.temp_ban.pricing_mode": "free",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "free",
        "shop.moderation.actions.media_restrict.pricing_mode": "free",
        "shop.moderation.actions.unmute.pricing_mode": "fixed",
        "shop.moderation.actions.unmute.price_xtr": 75,
        "shop.moderation.actions.unban.pricing_mode": "fixed",
        "shop.moderation.actions.unban.price_xtr": 75,
        "shop.moderation.actions.delete_message.pricing_mode": "fixed",
        "shop.moderation.actions.delete_message.price_xtr": 75,
        "shop.moderation.actions.media_allow.pricing_mode": "fixed",
        "shop.moderation.actions.media_allow.price_xtr": 75,
        "shop.products.avatar.pricing_mode": "fixed",
        "shop.products.avatar.enabled": False,
        "shop.products.avatar.price_xtr": 80,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.enabled": False,
        "shop.products.personality_vote.price_xtr": 150,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.price_xtr": 20,
        "shop.products.image_generation.pack_size": 3,
    }
    values.update(overrides)
    return values


def _catalog(**overrides):
    return test_catalog(_catalog_values(**overrides), chat_id=CHAT,
                        migration_state="applied")


class _Provider:
    def __init__(self, *, executors=None, cancels=None):
        self.executors = dict(executors or {})
        self.cancels = dict(cancels or {})

    def executor_registered(self, product_key):
        return bool(self.executors.get(str(getattr(product_key, "value",
                                                     product_key)), True))

    def cancel_registered(self, product_key):
        return bool(self.cancels.get(str(getattr(product_key, "value",
                                                   product_key)), False))


class _Service:
    def __init__(self, cat, *, provider=None):
        self.catalog = cat
        self.context_provider = provider or _Provider()

    async def catalog_for(self, chat_id):
        return self.catalog

    async def vote_ready(self, chat_id):
        return True


def _patch_service(monkeypatch, cat, *, provider=None):
    service = _Service(cat, provider=provider)
    monkeypatch.setattr(panel_handler, "get_shop_panel_service",
                        lambda: service)
    return service


async def _truth(monkeypatch, cat=None, *, viewer=BUYER, **kwargs):
    cat = cat or _catalog()
    _patch_service(monkeypatch, cat, provider=kwargs.pop("provider", None))
    return await sct.build_truth(
        chat_id=CHAT, viewer_user_id=viewer,
        active_votes=kwargs.pop("active_votes", ()),
        votes_source=kwargs.pop("votes_source", "ok"),
        catalog=cat, **kwargs)


@pytest.mark.asyncio
async def test_projection_has_machine_readable_canonical_contracts(monkeypatch):
    truth = await _truth(monkeypatch)
    # A declared tool carries schema/params/handler/effect/auth/result.
    send = truth.view("send_message")
    assert send is not None and send.available and send.status == "ready"
    assert send.handler["registered"] is True
    assert send.invocation["tools"][0]["name"] == "send_message"
    params = send.invocation["tools"][0]["parameters"]
    assert "text" in params["properties"] and params["required"] == ["text"]
    assert params["properties"]["text"]["required"] is True
    assert send.result["kinds"] or send.result["semantics"]
    assert send.authorization["auth_class"] == "chat_write"

    # Legacy tool contract is derived from the actual schema + dispatch map.
    recognize = truth.view("image_understanding")
    assert recognize is not None
    assert recognize.handler["registered"] is True
    assert "reply" in recognize.input_forms and "media" in recognize.input_forms
    assert any(t["name"] == "recognize_image"
               for t in recognize.invocation["tools"])

    # Product + moderation action truth: prices, vote, execution, lifecycle.
    kick = truth.view("moderation.kick")
    assert kick is not None and kick.kind == "moderation_action"
    assert kick.status == "ready" and kick.available
    assert kick.payment["mode"] == "paid"
    assert kick.payment["public_label"] == "75 ★"
    assert kick.payment["payable_xtr"] == 75
    assert kick.vote["required"] is True
    assert kick.execution_kinds == ("one_shot",)
    assert kick.confirmation["required"] is True
    assert kick.lifecycle["restore"] is False
    mute = truth.view("moderation.mute")
    assert mute.payment["mode"] == "free"
    assert "indefinite" in mute.execution_kinds
    assert mute.lifecycle["restore"] is True
    assert "moderation.unmute" in mute.lifecycle["restore_actions"]
    assert truth.view("moderation.ban").payment["mode"] == "free"

    personality = truth.view("personality")
    assert personality is not None and personality.available
    assert personality.payment["public_label"] == "40 ★"
    assert personality.payment["mode"] == "paid"
    assert personality.invocation["how_to"]
    assert personality.lifecycle["restore"] is True
    assert personality.invocation["input_forms"] == (
        "natural_message", "text_description")

    task = truth.view("task")
    assert task is not None and task.available
    assert task.payment["mode"] == "free"
    assert "deferred" in task.execution_kinds
    assert "periodic" in task.execution_kinds
    assert "composite" in task.execution_kinds
    assert task.composability["in_task"] is True

    generation = truth.view("image_generation")
    assert generation is not None
    assert any(t["name"] == "generate_image"
               for t in generation.invocation["tools"])
    assert generation.payment["public_label"] == "20 ★"
    assert "product" in generation.details
    assert generation.invocation["how_to"]

    disabled_vote = truth.view("personality_vote")
    assert disabled_vote is not None and not disabled_vote.available
    assert disabled_vote.status == "disabled"
    assert disabled_vote.reason_code == "product_disabled"

    statistics = truth.view("statistics")
    assert statistics is not None and statistics.status == "ready"
    assert statistics.execution["mode"] == "deterministic_intent"

    # General machine-readable shape for every visible view.
    for view in truth.views:
        data = view.as_dict()
        assert data["id"] and data["title"] and data["source"]
        assert data["status"] in {
            "ready", "disabled", "unsupported", "unknown",
            "not_configured", "unavailable", "temporarily_unavailable",
            "quota_exhausted",
        }
        assert isinstance(data["invocation"], dict)
        assert isinstance(data["execution"], dict)
        assert isinstance(data["authorization"], dict)
        assert isinstance(data["payment"], dict)
        assert isinstance(data["result"], dict)


@pytest.mark.asyncio
async def test_new_capability_is_automatically_known_without_prompt_edits(
        monkeypatch):
    from services.tool_router import ToolContext, ToolDeps, ToolRouter
    calls = []

    async def handler(router, arguments, ctx):
        calls.append(dict(arguments or {}))
        return json.dumps({"status": "ok", "echo": (arguments or {}).get("text")},
                          ensure_ascii=False)

    schema = {
        "type": "function",
        "function": {
            "name": "probe_echo_tool",
            "description": "Return the user's probe text unchanged.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string",
                             "description": "Text to echo."},
                },
                "required": ["text"],
                "additionalProperties": False,
            },
        },
    }
    decl = catalog.CapabilityDeclaration(
        capability_id="probe_echo", tool_name="probe_echo_tool",
        title="Проверочное эхо", label="проверочное эхо", schema=schema,
        auth_class="external_read", effect="read",
        output_types=("text",), idempotent=True, retryable=True,
        category="external_read", handler=handler,
        input_forms=("natural_message", "text_description"),
        execution_kinds=("one_shot",), purpose="Вернуть проверочный текст.")
    catalog.register_capability(decl)
    try:
        # New view is present/ready from the same registration.
        truth = await _truth(monkeypatch)
        view = truth.view("probe_echo")
        assert view is not None and view.available
        assert view.handler["registered"] is True
        assert view.purpose == "Вернуть проверочный текст."
        assert truth.view("probe_echo").as_dict()["execution"]["kinds"] == [
            "one_shot"]
        planner = truth.render_planner()
        writer = truth.render_writer()
        assert "probe_echo" in planner and "Проверочное эхо" in planner
        assert "probe_echo" in writer and "Проверочное эхо" in writer
        plan = SimpleNamespace(
            capabilities_needed=("probe_echo",), capability_arguments={},
            free_task=None, diagnostic_research=None, service_id="",
            service_params=None)
        detailed = truth.render_writer(plan=plan)
        assert "Параметры: text (string, обяз.): Text to echo." in detailed
        assert truth.availability_summary()["available"].count("probe_echo") == 1
        # Handler is genuinely registered in the canonical dispatch path.
        router = ToolRouter(ToolDeps(search=None, memory=None))
        ctx = ToolContext(CHAT, "q", user_id=BUYER)
        output = await router.dispatch("probe_echo_tool", {"text": "ok"}, ctx)
        assert json.loads(output)["echo"] == "ok"
        assert calls == [{"text": "ok"}]
    finally:
        catalog.unregister_capability("probe_echo")

    truth_after = await _truth(monkeypatch)
    assert truth_after.view("probe_echo") is None
    assert "probe_echo" not in truth_after.render_planner()
    assert "probe_echo" not in truth_after.render_writer()
    assert "probe_echo" not in truth_after.availability_summary()["available"]


@pytest.mark.asyncio
async def test_price_truth_under_payment_modes_and_owner_privilege(
        monkeypatch):
    cat = _catalog()
    ordinary = await _truth(monkeypatch, cat, viewer=BUYER)
    kick = ordinary.view("moderation.kick")
    assert kick.payment["mode"] == "paid"
    assert kick.payment["public_label"] == "75 ★"
    assert kick.payment["payable_xtr"] == 75
    assert kick.payment["privilege_label"] == ""
    personality = ordinary.view("personality")
    assert personality.payment["mode"] == "paid"
    assert personality.payment["payable_label"] == "40 ★"

    owner = await _truth(monkeypatch, cat, viewer=OWNER_ID)
    kick_owner = owner.view("moderation.kick")
    assert kick_owner.payment["mode"] == "privilege_free"
    assert kick_owner.payment["public_label"] == "75 ★"
    assert kick_owner.payment["payable_label"] == "Бесплатно"
    assert kick_owner.payment["payable_xtr"] == 0
    assert kick_owner.payment["privilege_label"]
    assert "бесплатно" in owner.render_planner().lower()
    personality_owner = owner.view("personality")
    assert personality_owner.payment["mode"] == "privilege_free"
    assert personality_owner.payment["payable_xtr"] == 0

    free_cat = _catalog(**{"shop.payment_mode": "free"})
    free_ordinary = await _truth(monkeypatch, free_cat, viewer=BUYER)
    free_owner = await _truth(monkeypatch, free_cat, viewer=OWNER_ID)
    for truth in (free_ordinary, free_owner):
        kick_free = truth.view("moderation.kick")
        assert kick_free.payment["mode"] == "free"
        assert kick_free.payment["public_label"] == "Бесплатно"
        assert kick_free.payment["privilege_label"] == ""
        assert truth.view("personality").payment["mode"] == "free"
        assert truth.view("personality").payment["privilege_label"] == ""
    assert "цена: 75 ★" not in free_ordinary.render_planner()


@pytest.mark.asyncio
async def test_disabled_and_changed_mechanisms_are_honest(monkeypatch):
    values = _catalog_values()
    values["shop.products.task.enabled"] = False
    values["shop.moderation.actions.kick.enabled"] = False
    truth = await _truth(monkeypatch, _catalog(**values))
    task = truth.view("task")
    assert task is not None and not task.available
    assert task.status == "disabled" and task.reason_code == "product_disabled"
    assert task.payment["mode"] == "unavailable"
    kick = truth.view("moderation.kick")
    assert kick is not None and not kick.available
    assert kick.reason_code == "action_unavailable"
    assert kick.payment["mode"] == "unavailable"
    assert "kick" not in truth.render_writer().lower() or \
        "сейчас отключено" in truth.render_planner().lower()

    # Product executor absence is exposed as an actual availability fact.
    provider = _Provider(executors={"personality": False})
    truth_no_exec = await _truth(
        monkeypatch, _catalog(), provider=provider)
    personality = truth_no_exec.view("personality")
    assert not personality.available
    assert personality.reason_code == "executor_missing"

    # Module gate change is reflected without editing any prompt/catalog list.
    async def _off(chat_id):
        return False
    monkeypatch.setattr("services.image_generation.resolve_module_enabled",
                        _off)
    caps.reset_cache()
    truth_off = await _truth(monkeypatch, _catalog())
    gen = truth_off.view("image_generation")
    assert gen is not None and not gen.available
    assert gen.status == "disabled"
    assert "image_generation" in truth_off.render_planner()


@pytest.mark.asyncio
async def test_active_vote_vs_new_vote_uses_specific_actual_vote(monkeypatch):
    vote = SimpleNamespace(
        vote_id="v1", kind="moderation", state="open",
        question="Кикнуть @leha?", closes_at=10_000,
        end={"end_label": "до 12:00", "remaining_label": "10 мин"})
    existing = await _truth(monkeypatch, active_votes=(vote,),
                            votes_source="ok")
    vote_view = existing.view("vote")
    assert vote_view is not None
    assert "Кикнуть @leha?" in vote_view.purpose
    assert "Активных голосований сейчас нет" not in vote_view.purpose
    assert " / ".join(VOTE_OPTIONS) not in vote_view.purpose
    assert all(opt in vote_view.vote["options"] for opt in VOTE_OPTIONS)
    active_facts = vote_view.active_facts["active_votes"]
    assert active_facts[0]["question"] == "Кикнуть @leha?"
    writer = existing.render_writer()
    planner = existing.render_planner()
    assert "«Кикнуть @leha?»" in writer and "«Кикнуть @leha?»" in planner
    assert "сейчас идёт" in planner

    none = await _truth(monkeypatch, active_votes=(), votes_source="ok")
    assert "Активных голосований сейчас нет" in none.view("vote").purpose
    assert "активных голосований сейчас нет" in none.render_planner().lower()
    assert "новое голосование запускается" in none.view("vote").purpose.lower()

    unknown = await _truth(monkeypatch, active_votes=None,
                           votes_source="unavailable")
    assert unknown.view("vote").status == "unknown"
    assert "недоступно" in unknown.view("vote").purpose.lower()
    assert "недоступно" in unknown.render_planner().lower()


@pytest.mark.asyncio
async def test_projection_is_canonical_over_mutated_registries(monkeypatch):
    original = moderation.MODERATION_CAPABILITIES[moderation.CAP_KICK]
    changed = moderation.ModerationCapability(
        key=original.key, title="Проверочный кик",
        description="Проверочное описание действия.",
        needs_target_user=original.needs_target_user,
        needs_duration=original.needs_duration,
        needs_reply_message=original.needs_reply_message,
        allows_indefinite=original.allows_indefinite)
    monkeypatch.setitem(moderation.MODERATION_CAPABILITIES,
                        moderation.CAP_KICK, changed)
    monkeypatch.setitem(dc.CAPABILITY_LABELS, "web_search",
                        "проверочный поиск")
    monkeypatch.setitem(self_model.__dict__, "IMAGE_ANALYSIS_TOOL_NAMES",
                        frozenset())
    truth = await _truth(monkeypatch)
    assert truth.view("moderation.kick").title == "Проверочный кик"
    assert "Проверочное описание действия." in truth.view(
        "moderation.kick").purpose
    assert truth.view("web_search").title == "проверочный поиск"
    assert "Проверочный кик" in truth.render_writer()


@pytest.mark.asyncio
async def test_direct_chat_ordinary_turn_sends_same_truth_to_l1_and_writer(
        monkeypatch, tmp_path):
    from tests.support import virtual_semantic as vs
    from tests.test_asap7_direct_l1 import _FakeLLM, _plan_json

    llm = _FakeLLM(l1=_plan_json(request_kind="ordinary"), l2="ответ L2")
    sem = await vs.build_semantic_stack(
        tmp_path, participants=_participants(), llm=llm, price=0, seed=77)
    try:
        cat = _catalog()
        sem.stack.catalog = cat
        sem.stack.service.catalog = cat
        panel_handler._panel_service = sem.stack.service
        # Product executor/cancel facts are from the real semantic stack's
        # registered effects; truth sees them via the panel service.
        truth_service = sem.stack.service
        assert truth_service.context_provider.executor_registered(
            ProductKey.PERSONALITY) is True
        before = len(sem.stack.session.messages)
        await sem.send_text(BUYER, "Бот, как сгенерировать картинку?",
                            message_id=5001)
        assert len(sem.stack.session.messages) > before
        l1_text = "".join(str(m.get("content"))
                          for m in llm.last_messages("l1_planner"))
        assert '<Self_Capability_Truth mode="planner">' in l1_text
        assert 'request_kind="ordinary"' in l1_text
        assert "Информационный или гипотетический вопрос" in l1_text
        assert "image_generation" in l1_text
        assert "20 ★" in l1_text
        writer_messages = llm.last_messages("l2_writer")
        writer_text = "\n".join(
            str(m.get("content")) for m in writer_messages)
        truth_parts = [m for m in writer_messages
                       if "<Self_Capability_Truth>" in str(m.get("content"))]
        assert len(truth_parts) == 1
        assert truth_parts[0].get("role") == "user"
        assert "image_generation" in writer_text
        assert "20 ★" in writer_text
        assert "Как:" in writer_text
        assert panel_handler._sessions.get(sem.chat_id, BUYER) is None
    finally:
        await sem.close()


def _participants():
    from tests.support import virtual_semantic as vs
    return (
        vs.VirtualParticipant(9001, "owner", first_name="Владелец",
                              username="owner"),
        vs.VirtualParticipant(BUYER, "member", first_name="Ирина",
                              username="irina"),
        vs.VirtualParticipant(7002, "member", first_name="Олег",
                              username="oleg"),
        vs.VirtualParticipant(5005, "member", first_name="Лёха",
                              username="leha"),
        vs.VirtualParticipant(5006, "member", first_name="Марина",
                              username="marina"),
        vs.VirtualParticipant(30000, "bot", first_name="Adminbot",
                              username=vs.BOT_USERNAME),
    )


@pytest.mark.asyncio
async def test_nonmember_global_alias_does_not_block_explicit_username(
        monkeypatch, tmp_path):
    from services.summary_aliases import AliasResolver
    from tests.support import virtual_semantic as vs
    from tests.test_asap7_direct_l1 import _FakeLLM, _plan_json

    # A global alias "Леха" belongs to an absent person 8888; the actual chat
    # member is @leha (5005, display name Лёха).  The model labels its target
    # "Леха" while naming the formal @username.  The absent alias must not
    # create target_ambiguous.
    async def _alias_resolver(chat_id):
        return AliasResolver({str(8888): "Леха"})

    monkeypatch.setattr("services.summary_aliases.build_alias_resolver",
                        _alias_resolver)
    plan = _plan_json(
        request_kind="managed_service", service_id="moderation",
        capabilities_needed=["shop_service_request"],
        service_params={
            "description": "кик @leha", "duration_seconds": None,
            "action": "kick", "target_username": "leha",
            "target_label": "Леха", "target_ref": None,
            "relation": "new", "indefinite": False, "schedule": None,
            "match_media": "", "effect_duration_seconds": None,
        })
    llm = _FakeLLM(l1=plan, l2="ответ")
    sem = await vs.build_semantic_stack(
        tmp_path, participants=_participants(), llm=llm, price=0, seed=77)
    try:
        chat_id = int(sem.stack.session.chat_id)
        cat = _catalog()
        sem.stack.catalog = cat
        sem.stack.service.catalog = cat
        panel_handler._panel_service = sem.stack.service
        await sem.send_text(BUYER, "Бот, кикни @leha", message_id=5009)
        panel = panel_handler._sessions.get(chat_id, BUYER)
        assert panel is not None, sem.stack.session.messages[-3:]
        assert panel.stage in ("intake_preview", "awaiting_description")
        outcome_text = "\n".join(
            str(m.get("text") or "") for m in sem.stack.session.messages[-4:])
        assert panel.stage == "intake_preview", outcome_text
        assert "Кикнуть @leha?" in outcome_text
        assert "75 ★" in outcome_text
        stored = sem.intake.latest_open_session(
            user_id=BUYER, chat_id=chat_id, product_key="moderation")
        if stored is not None:
            intent = stored.intent or {}
            assert (intent.get("target_user_id")
                    or (intent.get("params") or {}).get("target_user_id")
                    ) == 5005
        assert sem.stack.orders.store.list_by_user(BUYER) == []
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_present_alias_owner_still_creates_real_ambiguity(
        monkeypatch, tmp_path):
    from services.summary_aliases import AliasResolver
    from tests.support import virtual_semantic as vs
    from tests.test_asap7_direct_l1 import _FakeLLM, _plan_json

    # Direct helper check: a present member aliased "Леха" (7002) competes
    # with the explicit @leha (5005), so conflict detection keeps both.
    roster = addressees.AddresseeRoster((
        addressees.AddresseeCandidate(
            ref="p1", user_id=5005, username="leha", name="Лёха",
            membership_status="member"),
        addressees.AddresseeCandidate(
            ref="p2", user_id=7002, username="oleg", name="Олег",
            membership_status="member", aliases=("Леха",)),
    ))
    mention_ids = await moderation._mention_conflict_ids("Леха", roster)
    assert mention_ids == {7002}

    async def _alias_resolver(chat_id):
        return AliasResolver({str(7002): "Леха"})
    monkeypatch.setattr("services.summary_aliases.build_alias_resolver",
                        _alias_resolver)
    plan = _plan_json(
        request_kind="managed_service", service_id="moderation",
        capabilities_needed=["shop_service_request"],
        service_params={
            "description": "кик @leha", "duration_seconds": None,
            "action": "kick", "target_username": "leha",
            "target_label": "Леха", "target_ref": None,
            "relation": "new", "indefinite": False, "schedule": None,
            "match_media": "", "effect_duration_seconds": None,
        })
    llm = _FakeLLM(l1=plan, l2="ответ")
    sem = await vs.build_semantic_stack(
        tmp_path, participants=_participants(), llm=llm, price=0, seed=77)
    try:
        chat_id = int(sem.stack.session.chat_id)
        cat = _catalog()
        sem.stack.catalog = cat
        sem.stack.service.catalog = cat
        panel_handler._panel_service = sem.stack.service
        await sem.send_text(BUYER, "Бот, кикни @leha", message_id=5009)
        panel = panel_handler._sessions.get(chat_id, BUYER)
        assert panel is not None
        assert panel.stage != "intake_preview"
        text = "\n".join(
            str(m.get("text") or "") for m in sem.stack.session.messages[-4:])
        assert "несколько участников" in text.lower() or \
            "уточн" in text.lower(), text
        assert sem.stack.orders.store.list_by_user(BUYER) == []
        stored = sem.intake.latest_open_session(
            user_id=BUYER, chat_id=chat_id, product_key="moderation")
        if stored is not None:
            assert "target_ambiguous" in tuple(stored.missing or ())
    finally:
        await sem.close()


async def _async(value):
    return value


@pytest.mark.asyncio
async def test_on_demand_detail_lookup_uses_existing_current_state_tool(
        monkeypatch):
    from services.tool_router import ToolContext, ToolDeps, ToolRouter

    cat = _catalog()
    _patch_service(monkeypatch, cat)
    router = ToolRouter(ToolDeps(search=None, memory=None, db=None))
    ctx = ToolContext(CHAT, "q", user_id=BUYER)
    one = json.loads(await router._get_current_state(
        {"scope": "capabilities", "capability_id": "moderation.kick"}, ctx))
    assert one["status"] == "ok" and one["scope"] == "capabilities"
    assert one["capability"]["id"] == "moderation.kick"
    assert one["capability"]["payment"]["public_label"] == "75 ★"
    assert one["capability"]["vote"]["required"] is True
    many = json.loads(await router._get_current_state(
        {"scope": "capabilities"}, ctx))
    assert many["status"] == "ok"
    ids = {item["id"] for item in many["capabilities"]}
    assert {"moderation.kick", "personality", "image_generation",
            "vote"} <= ids
    # Private prompt readback is not exposed to an ordinary member.
    assert "prompts" not in ids


@pytest.mark.asyncio
async def test_self_model_uses_same_runtime_capability_projection(monkeypatch):
    cat = _catalog()
    _patch_service(monkeypatch, cat)
    caps_summary = await sct.availability_summary(
        chat_id=CHAT, viewer_user_id=BUYER, catalog=cat)
    assert "send_message" in caps_summary["available"]
    assert "moderation.kick" in caps_summary["available"]
    assert "personality_vote" in caps_summary["unavailable"]

    async def _no_vision(chat_id):
        return False
    monkeypatch.setattr(self_model, "can_analyze_images_effective", _no_vision)
    built = await self_model._build_self_model_capabilities(CHAT)
    assert "send_message" in built.available_capabilities
    assert "moderation.kick" in built.available_capabilities
    assert "personality_vote" in built.unavailable_capabilities
    assert built.tool_names
