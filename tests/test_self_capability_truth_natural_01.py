"""SELF-CAPABILITY-TRUTH-NATURAL-01 — runtime capability self-awareness.

The single projection ``services.self_capability_truth`` is verified as a
machine-readable, live-registry-derived contract for Planner, Writer, the
existing SelfModel, the existing ``get_current_state`` read-only tool and the
natural Dispatcher/shop path.  No authorial prompt, Personality Core or
static second capability table is introduced.
"""
from __future__ import annotations

import dataclasses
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
    sct.invalidate_static_cache()
    yield
    caps.reset_cache()
    sct.invalidate_static_cache()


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

    analytics = truth.view("chat_analytics")
    assert analytics is not None and analytics.status == "ready"
    assert analytics.handler["registered"] is True
    assert any("universal_capabilities:get_chat_analytics" in ref
               for ref in analytics.handler["references"])
    # Legacy no-tool statistics row is removed; the canonical declaration
    # with its real gate/handler is the single analytics contract.
    assert truth.view("statistics") is None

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
        transcript = sorted(
            list(sem.stack.session.messages)
            + list(sem.stack.session.ephemeral_messages),
            key=lambda item: int(item.get("seq") or 0))
        outcome_text = "\n".join(
            str(m.get("text") or "") for m in transcript[-4:])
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
    # «Лёха» and alias «Леха» are the same written name after ё→е folding,
    # so both present accounts are competing identity evidence.
    assert mention_ids == {5005, 7002}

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
        transcript = sorted(
            list(sem.stack.session.messages)
            + list(sem.stack.session.ephemeral_messages),
            key=lambda item: int(item.get("seq") or 0))
        text = "\n".join(
            str(m.get("text") or "") for m in transcript[-4:])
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


@pytest.mark.asyncio
async def test_paid_media_projection_never_claims_ready_from_announcement(
        monkeypatch):
    from services import image_capabilities as icap
    from services import image_generation as ig

    cat = _catalog()
    _patch_service(monkeypatch, cat)

    async def _module_on(chat_id):
        return True

    async def _chat_value(chat_id, key, default=None):
        vals = {
            caps.IMAGE_MODEL_KEY: "test-model",
            caps.IMAGE_KEY: "test-key",
            caps.IMAGE_BASE_URL_KEY: "https://provider.example/v1",
        }
        return vals.get(key, default)

    async def _must_not_probe(chat_id):
        raise AssertionError("image quota consulted on ordinary turn")

    monkeypatch.setattr(ig, "resolve_module_enabled", _module_on)
    monkeypatch.setattr(caps, "_chat_value", _chat_value)
    monkeypatch.setattr(caps, "_image_quota", _must_not_probe)

    def _unknown_edit(*args, **kwargs):
        return icap.conservative_unknown()

    monkeypatch.setattr(icap, "cached_capabilities", _unknown_edit)
    caps.reset_cache()
    truth = await _truth(monkeypatch, cat)
    gen = truth.view("image_generation")
    assert gen is not None and not gen.available
    assert gen.status == "unknown"
    assert gen.reason_code == "quota_not_checked"
    assert gen.detail == "checked_at_execution"
    edit = truth.view("image_edit")
    assert edit is not None and not edit.available
    assert edit.status == "unknown"
    assert edit.reason_code == "edit_capability_unknown"
    assert "image_generation" in truth.render_planner()
    assert "нужна проверка" in truth.render_writer().lower()

    def _edit_no(*args, **kwargs):
        out = icap.conservative_unknown()
        out.image_edit = icap.FALSE
        return out

    monkeypatch.setattr(icap, "cached_capabilities", _edit_no)
    truth_no_edit = await _truth(monkeypatch, cat)
    edit_no = truth_no_edit.view("image_edit")
    assert edit_no.status == "unsupported"
    assert edit_no.reason_code == "edit_unsupported"
    assert not edit_no.available

    async def _no_key(chat_id, key, default=None):
        if key == caps.IMAGE_KEY:
            return ""
        return await _chat_value(chat_id, key, default)

    monkeypatch.setattr(caps, "_chat_value", _no_key)
    truth_no_key = await _truth(monkeypatch, cat)
    gen_nc = truth_no_key.view("image_generation")
    assert gen_nc.status == "not_configured"
    assert gen_nc.reason_code == "image_provider_unconfigured"

    monkeypatch.setattr(caps, "_chat_value", _chat_value)
    caps.reset_cache()
    caps.record_outcome("image_generation", chat_id=CHAT, ok=False,
                        code="timeout")
    truth_fail = await _truth(monkeypatch, cat)
    gen_fail = truth_fail.view("image_generation")
    assert gen_fail.status == "temporarily_unavailable"
    assert gen_fail.reason_code == "provider_unavailable"

    async def _quota_ok(chat_id):
        return "", "quota_ok"

    monkeypatch.setattr(caps, "_image_quota", _quota_ok)
    caps.reset_cache()
    full = await caps.resolve("image_generation", CHAT, use_cache=True)
    assert full.status == "ready"
    monkeypatch.setattr(caps, "_image_quota", _must_not_probe)
    truth_cached = await _truth(monkeypatch, cat)
    gen_cached = truth_cached.view("image_generation")
    assert gen_cached.available and gen_cached.status == "ready"
    assert gen_cached.active_facts["registry_state"]["source"] == "cache"


@pytest.mark.asyncio
async def test_canonical_analytics_and_command_contracts(monkeypatch):
    from dataclasses import replace
    from handlers import info as info_h
    from handlers import menu as menu_h
    from handlers import summary as summary_h
    from services import mca_gates

    cat = _catalog()
    service = _patch_service(monkeypatch, cat)
    monkeypatch.setattr(mca_gates, "chat_statistics_enabled", lambda: True)
    monkeypatch.setattr(mca_gates, "stats_intent_enabled", lambda: False)
    caps.reset_cache()
    truth = await _truth(monkeypatch, cat)
    analytics = truth.view("chat_analytics")
    assert analytics is not None and analytics.available
    assert analytics.handler["registered"] is True
    assert any("universal_capabilities:get_chat_analytics" in ref
               for ref in analytics.handler["references"])
    assert truth.view("statistics") is None

    monkeypatch.setattr(mca_gates, "chat_statistics_enabled", lambda: False)
    monkeypatch.setattr(mca_gates, "stats_intent_enabled", lambda: True)
    caps.reset_cache()
    truth_off = await _truth(monkeypatch, cat)
    assert truth_off.view("chat_analytics").status == "disabled"

    async def _summary_ok(chat_id):
        return True

    monkeypatch.setattr(summary_h, "_summary_allowed_for_chat", _summary_ok)
    monkeypatch.setattr(summary_h, "_summary_user_denial",
                        lambda user_id: "")
    monkeypatch.setattr(summary_h, "_generator", object())
    monkeypatch.setattr(info_h, "_service", object())
    monkeypatch.setattr(menu_h, "settings",
                        replace(menu_h.settings,
                                WEBAPP_URL="https://example.com/app"))
    truth_ready = await _truth(monkeypatch, cat)
    expected_handlers = {
        "summary": "handlers.summary:cmd_summary",
        "info": "handlers.info:cmd_info",
        "menu": "handlers.menu:menu_command",
        "shop": "handlers.shop_panel:shop_panel_command",
    }
    for cmd, ref in expected_handlers.items():
        view = truth_ready.view(f"command.{cmd}")
        assert view is not None and view.status == "ready", (cmd, view)
        assert view.available is True
        assert view.handler["registered"] is True
        assert view.handler["references"] == (ref,)
    # Menu commands stay standalone; no forced tool-capability command mapping.
    assert "/summary" not in (
        truth_ready.view("chat_summary").invocation["entrypoints"]
        .get("commands") or ())
    assert "/shop" not in (
        truth_ready.view("shop_service_request").invocation["entrypoints"]
        .get("commands") or ())
    assert truth_ready.view("command.shop").handler["references"] == (
        "handlers.shop_panel:shop_panel_command",)
    assert truth_ready.view("command.shop").limits["gate"] == (
        "handlers.shop_panel:command_available")

    async def _summary_off(chat_id):
        return False

    monkeypatch.setattr(summary_h, "_summary_allowed_for_chat", _summary_off)
    monkeypatch.setattr(summary_h, "_summary_user_denial",
                        lambda user_id: "admin_only")
    monkeypatch.setattr(info_h, "_service", None)
    monkeypatch.setattr(menu_h, "settings",
                        replace(menu_h.settings, WEBAPP_URL=""))
    monkeypatch.setattr(panel_handler, "get_shop_panel_service",
                        lambda: None)
    truth_off2 = await sct.build_truth(
        chat_id=CHAT, viewer_user_id=BUYER, active_votes=(),
        votes_source="ok", catalog=cat)
    expected = {
        "summary": "summary_disabled",
        "info": "info_service_unavailable",
        "menu": "webapp_unconfigured",
        "shop": "shop_service_unavailable",
    }
    for cmd, reason in expected.items():
        view = truth_off2.view(f"command.{cmd}")
        assert view is not None and view.status == "disabled", (cmd, view)
        assert view.available is False
        assert view.reason_code == reason
    # Allowed chat/viewer but missing DI generator must also be unavailable,
    # matching the real cmd_summary refusal (_UX_NOT_READY).
    monkeypatch.setattr(summary_h, "_summary_allowed_for_chat", _summary_ok)
    monkeypatch.setattr(summary_h, "_summary_user_denial",
                        lambda user_id: "")
    monkeypatch.setattr(summary_h, "_generator", None)
    truth_no_gen = await _truth(monkeypatch, cat)
    no_gen = truth_no_gen.view("command.summary")
    assert no_gen is not None and no_gen.status == "disabled"
    assert no_gen.available is False
    assert no_gen.reason_code == "summary_generator_unavailable"
    assert "generator_not_initialized" in no_gen.detail
    assert service is not None


@pytest.mark.asyncio
async def test_static_registration_metadata_cached_until_registration_changes(
        monkeypatch):
    cat = _catalog()
    _patch_service(monkeypatch, cat)
    calls: list[str] = []
    original = sct._extract_tool_contract

    def _spy(name, schema):
        calls.append(str(name))
        return original(name, schema)

    monkeypatch.setattr(sct, "_extract_tool_contract", _spy)
    sct.invalidate_static_cache()
    await _truth(monkeypatch, cat)
    first_count = len(calls)
    assert first_count > 0
    await _truth(monkeypatch, cat)
    assert len(calls) == first_count

    async def handler(router, arguments, ctx):
        return "{}"

    decl = catalog.CapabilityDeclaration(
        capability_id="probe_cache", tool_name="probe_cache_tool",
        title="Проверочный кэш", label="проверочный кэш",
        schema={
            "type": "function",
            "function": {
                "name": "probe_cache_tool",
                "description": "Cache invalidation probe.",
                "parameters": {"type": "object", "properties": {},
                               "required": [], "additionalProperties": False},
            },
        },
        handler=handler, purpose="Проверка инвалидации статического кэша.")
    catalog.register_capability(decl)
    try:
        truth_new = await _truth(monkeypatch, cat)
        assert truth_new.view("probe_cache") is not None
        assert len(calls) > first_count
    finally:
        catalog.unregister_capability("probe_cache")
        caps.reset_cache()
        sct.invalidate_static_cache()


@pytest.mark.asyncio
async def test_single_turn_projection_reused_by_self_model(
        monkeypatch, tmp_path):
    from services import bot_persona
    from services import mca_gates
    from tests.support import virtual_semantic as vs
    from tests.test_asap7_direct_l1 import _FakeLLM, _plan_json

    cat = _catalog()
    _patch_service(monkeypatch, cat)
    calls: list[object] = []
    original = sct.build_truth

    async def _counting(*args, **kwargs):
        calls.append(kwargs.get("chat_id"))
        return await original(*args, **kwargs)

    monkeypatch.setattr(sct, "build_truth", _counting)

    async def _cpg(chat_id, key, default=None):
        if key == "flags.persona_enabled":
            return True
        return default

    monkeypatch.setattr("services.chat_params.get_chat_param", _cpg)
    monkeypatch.setattr(mca_gates, "character_layers_enabled", lambda: True)
    seen: list[dict] = []

    async def _character(chat_id):
        seen.append(await sct.availability_summary(chat_id=chat_id))
        return bot_persona.CharacterReadContext(
            persona=bot_persona.BotPersona.empty(), traits=())

    monkeypatch.setattr(bot_persona, "resolve_character_context", _character)
    llm = _FakeLLM(l1=_plan_json(), l2="ответ")
    sem = await vs.build_semantic_stack(
        tmp_path, participants=_participants(), llm=llm, price=0, seed=77)
    try:
        sem.stack.catalog = cat
        sem.stack.service.catalog = cat
        panel_handler._panel_service = sem.stack.service
        await sem.send_text(BUYER, "Бот, что ты умеешь?", message_id=5301)
        assert len(calls) == 1
        assert seen and "send_message" in seen[0]["available"]
        # Outside a bound turn availability_summary builds normally.
        await sct.availability_summary(chat_id=int(sem.chat_id))
        assert len(calls) == 2
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_writer_extras_accounting_and_fallback_protection_for_truth_block(
        monkeypatch):
    from services import direct_chat_service as dcs
    from services import direct_execution as dx
    from services.token_counter import count_tokens
    from tests.test_direct_chat import FakeLLM, FakeMemory, _make_service

    svc = _make_service(memory=FakeMemory(), llm=FakeLLM(text="answer"))
    calls: list[dict] = []

    def _factory(time_line=None, **kwargs):
        calls.append(dict(kwargs, time_line=time_line))

        def _adapt(incoming):
            prepared = dcs.PreparedTurnPayload(
                chat_id=-100777, correlation_id="c", blocks=(),
                event_blocks=(), available_item_ids=frozenset(),
                window_messages=0,
                budget={"slot": "direct.primary", "budget": 90,
                        "policy_mode": "fallback_recompose",
                        "degraded": False},
                dropped=(), self_outputs=(), policy_version="p")
            return {
                "messages": [
                    {"role": "system", "content": "SYS"},
                    {"role": "user", "content": "FIT"},
                ]}, prepared
        return _adapt

    block = "<Self_Capability_Truth>\n" + ("T" * 400) + "\n</Self_Capability_Truth>"

    async def _run(block_text: str):
        calls.clear()
        out: dict = {}
        result = await svc._l2_write_answer(
            -100777, "q", temperature=0.1,
            selection_texts=("<Current_Question>C</Current_Question>",),
            user_blocks=["<Current_Question>C</Current_Question>"],
            primary_budget_tokens=100, primary_payload_tokens=95,
            selection_budget_tokens=90, fallback_budget_tokens=None,
            fallback_selection_factory=_factory,
            capability_truth_block=block_text,
            plan_block="PLAN", out_prepared=out)
        return result, list(calls), out

    result0, calls0, _ = await _run("")
    result1, calls1, _ = await _run(block)
    assert result0 is not None and result1 is not None
    assert len(calls0) == 1 and len(calls1) == 1
    assert (calls1[0]["extra_reserve"] - calls0[0]["extra_reserve"]
            == count_tokens(block))
    assert any(block in str(part)
               for part in (calls1[0].get("extra_suffix") or ()))

    reasons: list[str] = []
    adapter = dx.build_l2_fallback_adapter(
        system="S", parts=["P" * 4000, block], evidence="", query="q",
        fallback_budget_tokens=300,
        on_capacity_reason=reasons.append)
    out = adapter({"messages": [
        {"role": "system", "content": "S"},
        {"role": "user", "content": "old"}]})
    body = out["messages"][-1]["content"]
    assert block in body
    assert "fallback_window_exceeded" in reasons


class _ScriptedLLM:
    """Deterministic stage LLM for real Dispatcher/ToolRouter scenarios."""

    def __init__(self, *, l1, orchestrator=(), l2="готовый ответ"):
        self.l1 = list(l1) if isinstance(l1, list) else [l1]
        self.orchestrator = list(orchestrator)
        self.l2 = l2
        self.calls: list[dict] = []

    async def generate(self, messages, temperature=None, chat_id=None,
                       module=None, step=None, correlation_id=None,
                       **kwargs):
        self.calls.append({"step": step, "messages": messages})
        if step == "l1_planner":
            return self.l1.pop(0) if self.l1 else "{}"
        if step == "orchestrator":
            item = (self.orchestrator.pop(0) if self.orchestrator
                    else {"action": "finish", "tool": None,
                          "arguments": {}, "reason": "done"})
            return (item if isinstance(item, str)
                    else json.dumps(item, ensure_ascii=False))
        return self.l2

    def last_messages(self, step):
        found = [c for c in self.calls if c["step"] == step]
        return found[-1]["messages"] if found else []


async def _open_deterministic_stack(tmp_path, monkeypatch, llm):
    from services import hot_config as hot
    from tests.support import virtual_semantic as vs

    cat = _catalog()
    sem = await vs.build_semantic_stack(
        tmp_path, participants=_participants(), llm=llm, price=0, seed=77,
        enable_tool_router=True)
    sem.stack.catalog = cat
    sem.stack.service.catalog = cat
    panel_handler._panel_service = sem.stack.service
    return sem, cat


@pytest.mark.asyncio
async def test_deterministic_composite_uses_real_handlers_and_delivery(
        monkeypatch, tmp_path):
    from tests.test_asap7_direct_l1 import _plan_json

    plan = _plan_json(
        capabilities_needed=["participants", "send_message"],
        execution_mode="adaptive_tool_chain")
    llm = _ScriptedLLM(
        l1=plan,
        orchestrator=[
            {"action": "call_tool", "tool": "resolve_participants",
             "arguments": {}, "reason": "find participants"},
            {"action": "call_tool", "tool": "send_message",
             "arguments": {"text": "Проверка связи"},
             "reason": "send message"},
            {"action": "finish", "tool": None, "arguments": {},
             "reason": "done"},
        ],
        l2="Сообщение отправлено.")
    sem, _cat = await _open_deterministic_stack(tmp_path, monkeypatch, llm)
    try:
        router = sem.direct.tool_router
        assert router is not None
        original = router.dispatch
        dispatched: list[dict] = []

        async def _spy(name, arguments, ctx):
            result = await original(name, arguments, ctx)
            dispatched.append({
                "tool": str(name),
                "arguments": dict(arguments or {}),
                "result": result,
            })
            return result

        router.dispatch = _spy
        await sem.send_text(
            BUYER,
            "Бот, проверь, кто есть в чате, и отправь в чат сообщение "
            "«Проверка связи»",
            message_id=5401)
        assert [d["tool"] for d in dispatched] == [
            "resolve_participants", "send_message"]
        assert dispatched[0]["result"]
        send_payload = json.loads(dispatched[1]["result"])
        assert send_payload["status"] == "success"
        assert send_payload["message_id"]
        texts = [str(m.get("text") or "")
                 for m in sem.stack.session.messages]
        assert "Проверка связи" in texts
        assert panel_handler._sessions.get(int(sem.chat_id), BUYER) is None
    finally:
        await sem.close()


@pytest.mark.asyncio
async def test_deterministic_unavailable_capability_not_executed(
        monkeypatch, tmp_path):
    from tests.test_asap7_direct_l1 import _plan_json

    calls: list[dict] = []

    async def disabled_handler(router, arguments, ctx):
        calls.append(dict(arguments or {}))
        return json.dumps({"status": "ok", "result": "should_not_run"})

    schema = {
        "type": "function",
        "function": {
            "name": "probe_disabled_tool",
            "description": "Disabled probe tool.",
            "parameters": {"type": "object", "properties": {},
                           "required": [], "additionalProperties": False},
        },
    }
    decl = catalog.CapabilityDeclaration(
        capability_id="probe_disabled", tool_name="probe_disabled_tool",
        title="Проверочное отключённое действие",
        schema=schema, handler=disabled_handler, enabled=lambda: False,
        purpose="Отключённая проверочная возможность.")
    catalog.register_capability(decl)
    try:
        plan = _plan_json(capabilities_needed=["probe_disabled"],
                          execution_mode="simple_tools")
        llm = _ScriptedLLM(l1=plan, l2="Сейчас недоступно.")
        sem, _cat = await _open_deterministic_stack(tmp_path, monkeypatch,
                                                    llm)
        try:
            router = sem.direct.tool_router
            original = router.dispatch
            dispatched: list[str] = []

            async def _spy(name, arguments, ctx):
                dispatched.append(str(name))
                return await original(name, arguments, ctx)

            router.dispatch = _spy
            await sem.send_text(
                BUYER, "Бот, выполни проверочное отключённое действие.",
                message_id=5402)
            assert calls == []
            assert "probe_disabled_tool" not in dispatched
            l1_text = "\n".join(
                str(m.get("content") or "")
                for m in llm.last_messages("l1_planner"))
            assert "probe_disabled" in l1_text
            assert "disabled" in l1_text.lower()
            assert panel_handler._sessions.get(int(sem.chat_id), BUYER) is None
        finally:
            await sem.close()
    finally:
        catalog.unregister_capability("probe_disabled")
        caps.reset_cache()


@pytest.mark.asyncio
async def test_deterministic_failed_tool_surfaces_honest_error(
        monkeypatch, tmp_path):
    from tests.test_asap7_direct_l1 import _plan_json

    calls: list[dict] = []

    async def fail_handler(router, arguments, ctx):
        calls.append(dict(arguments or {}))
        raise RuntimeError("provider_unavailable")

    schema = {
        "type": "function",
        "function": {
            "name": "probe_fail_tool",
            "description": "Failing probe tool.",
            "parameters": {"type": "object", "properties": {},
                           "required": [], "additionalProperties": False},
        },
    }
    decl = catalog.CapabilityDeclaration(
        capability_id="probe_fail", tool_name="probe_fail_tool",
        title="Проверочное сбойное действие", schema=schema,
        handler=fail_handler, purpose="Проверочная возможность с отказом.")
    catalog.register_capability(decl)
    try:
        plan = _plan_json(capabilities_needed=["probe_fail"],
                          execution_mode="adaptive_tool_chain")
        llm = _ScriptedLLM(
            l1=plan,
            orchestrator=[
                {"action": "call_tool", "tool": "probe_fail_tool",
                 "arguments": {}, "reason": "run failing probe"},
                {"action": "finish", "tool": None, "arguments": {},
                 "reason": "done"},
            ],
            l2="Не удалось выполнить: ошибка исполнителя.")
        sem, _cat = await _open_deterministic_stack(tmp_path, monkeypatch,
                                                    llm)
        try:
            router = sem.direct.tool_router
            original = router.dispatch
            dispatched: list[dict] = []

            async def _spy(name, arguments, ctx):
                result = await original(name, arguments, ctx)
                dispatched.append({"tool": str(name), "result": result})
                return result

            router.dispatch = _spy
            await sem.send_text(
                BUYER, "Бот, запусти проверочное сбойное действие.",
                message_id=5403)
            assert calls == [{}]
            assert dispatched and dispatched[0]["tool"] == "probe_fail_tool"
            assert "ОШИБКА" in dispatched[0]["result"]
            assert "RuntimeError" in dispatched[0]["result"]
            writer_text = "\n".join(
                str(m.get("content") or "")
                for m in llm.last_messages("l2_writer"))
            assert "RuntimeError" in writer_text
            assert panel_handler._sessions.get(int(sem.chat_id), BUYER) is None
        finally:
            await sem.close()
    finally:
        catalog.unregister_capability("probe_fail")
        caps.reset_cache()


@pytest.mark.asyncio
async def test_populated_history_seam_feeds_l1_and_writer(tmp_path):
    from tests.support import virtual_semantic as vs
    from tests.test_asap7_direct_l1 import _FakeLLM, _plan_json

    llm = _FakeLLM(l1=_plan_json(), l2="ответ")
    sem = await vs.build_semantic_stack(
        tmp_path, participants=_participants(), llm=llm, price=0, seed=77,
        populated_history=True)
    try:
        chat_id = int(sem.chat_id)
        now = int(sem.stack.clock["now"])
        await sem.stack.db.db.executemany(
            "INSERT INTO smart_messages (user_id, chat_id, text, timestamp, "
            "media_type, author_name, is_forward, forward_source, "
            "tg_message_id) VALUES (?,?,?,?,?,?,?,?,?)",
            [(7002, chat_id, "Леха опять в чате чудит", now - 300, "text",
              "Олег", 0, "", 9001),
             (5005, chat_id, "да я ничего не делал", now - 240, "text",
              "Лёха", 0, "", 9002)])
        await sem.stack.db.db.commit()
        rows = await sem.direct.memory.get_window_messages(chat_id)
        assert any(str(dict(row).get("text") or "") ==
                   "Леха опять в чате чудит" for row in rows)
        await sem.send_text(BUYER, "Бот, что было в чате?",
                            message_id=5501)
        l1_text = "\n".join(
            str(m.get("content") or "")
            for m in llm.last_messages("l1_planner"))
        assert "Леха опять в чате чудит" in l1_text
        writer_text = "\n".join(
            str(m.get("content") or "")
            for m in llm.last_messages("l2_writer"))
        assert "Леха опять в чате чудит" in writer_text
    finally:
        await sem.close()
