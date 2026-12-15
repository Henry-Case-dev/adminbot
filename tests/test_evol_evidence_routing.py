"""ASAP-EVIDENCE-ROUTING-01 v3 — контрактные тесты runtime evidence policy.

Offline: без сети, без живых провайдеров, без Telegram-публикаций. Мокаются
существующие швы (`ToolRouter.dispatch`, Writer/LLM, capability-состояния),
реальные остаются: политика (`services/evidence_policy`), merge capability
(`_l1_tool_subset`), mode-резолв и деривация шагов (`direct_execution`),
egress-guard (choke-point `direct_chat_service`).

Покрытие сценариев ТЗ (46-матрица): 1, 4, 5, 6, 7, 8, 11, 12, 14, 15, 16,
19, 23, 24, 28, 29, 30, 31, 32, 33, 41, 45 — плюс C1–C4 из §0.2 контракта.

TEST-LIFECYCLE: CONTRACT owner=ASAP-EVIDENCE-ROUTING-01
Каждый тест привязан к сценарию/поправке; investigation-only артефактов нет.
"""

from __future__ import annotations

import ast
import json
import pathlib
import time

import pytest

from services import direct_capabilities as dc
from services import direct_chat_service as dcs
from services import direct_execution as dx
from services import direct_l1 as l1
from services import evidence_policy as ep
from services import hot_config as hot
from services import mca_events
from services import source_reuse
from services.tool_router import ToolContext, ToolDeps, ToolRouter
from tests.test_asap8_v6_wc_direct_d04 import _Router

CHAT = -1001234567890


@pytest.fixture(autouse=True)
def _clean_state():
    hot.set_config_cache(None)
    ep.POLICY_ENABLED_OVERRIDE = None
    ep.EGRESS_ENABLED_OVERRIDE = None
    source_reuse.clear()
    yield
    hot.set_config_cache(None)
    ep.POLICY_ENABLED_OVERRIDE = None
    ep.EGRESS_ENABLED_OVERRIDE = None
    source_reuse.clear()


def _plan(**over) -> l1.L1Plan:
    data = {"action": "reply", "confidence": 0.9, "response_act": "answer"}
    data.update(over)
    return l1.normalize_l1_plan(data)


def _service(router=None, llm=None) -> dcs.DirectChatService:
    svc = object.__new__(dcs.DirectChatService)
    svc.tool_router = router
    svc.llm = llm
    svc.db = None
    return svc


def _ctx(query: str = "вопрос") -> ToolContext:
    return ToolContext(CHAT, query)


def _ok_ctx(**over) -> ep.EvidenceContext:
    """Разрешения, при которых read-only проверка технически возможна."""
    values = dict(
        rbac_ok=True, user_forbids_external=False,
        network_allowed={"web_search": True, "fetch_url": True},
        capabilities={"web_search": (True, ""), "fetch_url": (True, ""),
                      "fact_check": (True, "")},
        quota_ok={"web_search": True, "fetch_url": True, "fact_check": True},
        ssrf_ok={"fetch_url": True})
    values.update(over)
    return ep.EvidenceContext(**values)


async def _permissive_context(chat_id, required_caps=(), *, user_forbids=False):
    return _ok_ctx(user_forbids_external=bool(user_forbids))


# ── закрытые перечисления и привязка к существующим reason_code ─────────────


def test_enums_closed_and_mapped_to_existing_reason_codes():
    """§1.4: ровно 12 skip-причин и 8 failure-кодов; конвертация одна.

    `capability_not_ready` — существующий код Л1-слоя
    (`direct_capabilities.REASON_NOT_READY`), а не новое значение словаря
    mca_events (санкция — ровно +3 кода)."""
    assert len(list(ep.EvidenceSkipReason)) == 12
    assert len(list(ep.EvidenceFailureCode)) == 8
    for reason in ep.EvidenceSkipReason:
        assert ep.skip_reason_code(reason) in mca_events.REASON_CODES
    for code in ep.EvidenceFailureCode:
        mapped = ep.failure_reason_code(code)
        assert (mapped in mca_events.REASON_CODES
                or mapped == dc.REASON_NOT_READY), code
    assert ep.failure_reason_code(
        ep.EvidenceFailureCode.CAPABILITY_NOT_READY) == dc.REASON_NOT_READY
    assert ep.skip_reason_code(
        ep.EvidenceSkipReason.SUFFICIENT_CHAT_HISTORY_SOURCE,
        found=False) == "no_relevant_memory"
    assert ep.skip_reason_code(
        ep.EvidenceSkipReason.QUALIFIED_VERIFIED_REUSE) == "exact_match_used"


def test_evidence_reason_codes_registered_and_observation_is_active():
    """§1.4 + BGS-02: коды словаря зарегистрированы, активен — наблюдение.

    Три кода ASAP-EVIDENCE-ROUTING-01 остаются; BGS-02 добавляет код
    НАБЛЮДЕНИЯ (``..._observed``) и оставляет ``..._removed`` только
    декодером уже записанных строк истории — производителя у него нет
    (проверяется поведением guard'а в остальных тестах файла)."""
    for code in (ep.REASON_EVIDENCE_SKIPPED, ep.REASON_EVIDENCE_REUSED,
                 ep.REASON_EVIDENCE_CLAIM_OBSERVED):
        assert code in mca_events.REASON_CODES
    assert ep.REASON_EVIDENCE_SKIPPED == "evidence_skipped"
    assert ep.REASON_EVIDENCE_REUSED == "evidence_reused"
    assert ep.REASON_EVIDENCE_CLAIM_OBSERVED == \
        "evidence_unverified_claim_observed"
    assert ep.REASON_EVIDENCE_CLAIM_REMOVED == \
        "evidence_unverified_claim_removed"


# ── C1: execution_mode=none не скрывает обязательную проверку ───────────────


def test_c1_execution_mode_none_overridden_by_required_caps():
    """Сценарий 6 + C1: mode `none` из L1-плана не отменяет проверку."""
    plan = _plan(execution_mode="none", capabilities_needed=[],
                 tool_policy="none")
    schemas = [{"function": {"name": "execute_web_search"}}]
    mode, reason = dx.resolve_execution_mode(plan, schemas)
    assert mode == dx.EXECUTION_NONE                     # прежнее поведение
    mode, reason = dx.resolve_execution_mode(
        plan, schemas, required_caps=("web_search",))
    assert (mode, reason) == (dx.EXECUTION_SIMPLE,
                              dx.REASON_EVIDENCE_REQUIRED)


def test_c1_required_caps_derive_steps_with_empty_l1_plan():
    """§2.1: пустой L1-план + required → шаг web_search деривируется."""
    plan = _plan(execution_mode="none", capabilities_needed=[],
                 tool_policy="none")
    steps, limitations = dx.derive_simple_steps(
        plan, query="Radeon RX 9090 характеристики",
        announced={"execute_web_search"})
    assert steps == []
    steps, _ = dx.derive_simple_steps(
        plan, query="Radeon RX 9090 характеристики",
        announced={"execute_web_search"}, required_caps=("web_search",))
    assert [s["tool"] for s in steps] == ["execute_web_search"]


# ── Сценарий 1/5: low confidence не снимает обязательную проверку ──────────


@pytest.mark.asyncio
async def test_scenario1_explicit_search_low_confidence_still_calls_tool():
    """Сценарий 1: ЯВНАЯ поисковая команда + low confidence → Search вызван.

    P1 semantic-routing (2026-11-10, §7): поручением считается только явная
    команда реестра («Бот, погугли …»), а не голый стем в тексте."""
    query = "Бот, загугли, какая сейчас версия DeepSeek"
    plan = _plan(confidence=0.2, capabilities_needed=["web_search"],
                 execution_mode="none")
    assert plan.confidence_bucket == "low"
    explicit = dcs._evidence_explicit_request(query)
    assert explicit.search is True
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="social_chat",
        explicit=explicit,
        supplied=dcs._evidence_supplied(query, "", plan),
        runtime_state=ep.RuntimeState(), context=_ok_ctx())
    assert decision.required and decision.explicit_request
    assert decision.required_caps == ("web_search",)
    router = _Router(outputs={"execute_web_search": "DeepSeek V4.1 Flash"})
    svc = _service(router)
    schemas, rejected = await svc._l1_tool_subset(
        CHAT, "run-s1", True, False, plan, decision=decision)
    assert [t["function"]["name"] for t in schemas] == ["execute_web_search"]
    assert (("web_search", dc.REASON_LOW_CONFIDENCE) not in rejected)
    result = await svc._l1_tool_phase(
        None, _ctx(query), query=query, lore_enabled=True,
        image_enabled=False, temperature=None, chat_id=CHAT,
        correlation_id="run-s1", l1_plan=plan, response_plan=None,
        fallback_meta={}, time_line="", tool_schemas=schemas,
        required_caps=decision.required_caps)
    assert result is not None
    assert [d["tool"] for d in router.dispatched] == ["execute_web_search"]


def test_scenario1_bare_search_word_is_not_an_explicit_request():
    """P1: голое «погугли …» (без обращения к боту) — не команда и не
    поручение: ось поиска не получает `user_forced` из стема."""
    explicit = dcs._evidence_explicit_request("погугли, какая сейчас версия")
    assert explicit.search is False
    assert explicit.any is False


@pytest.mark.asyncio
async def test_scenario5_low_confidence_skip_cannot_remove_capability():
    """Сценарий 5 / C2: skip (low_confidence) — только для L1-запрошенных,
    runtime_required защищён и не помечается low_confidence."""
    plan = _plan(confidence=0.1, capabilities_needed=["health"])
    decision = ep.EvidenceDecision(required=True,
                                   evidence_class="externally_factual",
                                   required_caps=("web_search",))
    router = _Router()
    svc = _service(router)
    schemas, rejected = await svc._l1_tool_subset(
        CHAT, "run-s5", True, False, plan, decision=decision)
    names = {t["function"]["name"] for t in schemas}
    assert "execute_web_search" in names
    assert ("health", dc.REASON_LOW_CONFIDENCE) in rejected
    assert ("web_search", dc.REASON_LOW_CONFIDENCE) not in rejected


# ── Сценарий 4: технический claim без «погугли» → runtime evidence ─────────


@pytest.mark.asyncio
async def test_scenario4_technical_question_without_marker_requires_evidence():
    """Сценарий 4: capabilities=[], tool_policy=none, confidence=high,
    execution_mode=none → обязательная runtime-проверка исполняется."""
    plan = _plan(response_act="answer", capabilities_needed=[],
                 tool_policy="none", execution_mode="none")
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="direct_answer",
        supplied=ep.SuppliedSources(), runtime_state=ep.RuntimeState(),
        context=_ok_ctx())
    assert decision.required and not decision.required_unmet
    assert decision.required_caps == ("web_search",)
    router = _Router(outputs={"execute_web_search": "официально 5 ГБ"})
    svc = _service(router)
    schemas, _ = await svc._l1_tool_subset(
        CHAT, "run-s4", True, False, plan, decision=decision)
    result = await svc._l1_tool_phase(
        None, _ctx(), query="у новой карты официально 5 ГБ видеопамяти?",
        lore_enabled=True, image_enabled=False, temperature=None,
        chat_id=CHAT, correlation_id="run-s4", l1_plan=plan,
        response_plan=None, fallback_meta={}, time_line="",
        tool_schemas=schemas, required_caps=decision.required_caps)
    assert result is not None
    assert [d["tool"] for d in router.dispatched] == ["execute_web_search"]


# ── Сценарии 11/12/14: социальное и атрибуция — ноль внешних вызовов ──────


@pytest.mark.asyncio
async def test_scenario11_social_turn_makes_no_tool_calls():
    """Сценарий 11: «лол»/приветствие → 0 внешних вызовов."""
    plan = _plan(response_act="banter")
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="social_chat",
        supplied=ep.SuppliedSources(), runtime_state=ep.RuntimeState(),
        context=_ok_ctx())
    assert not decision.required
    assert decision.skip_reason is ep.EvidenceSkipReason.PURE_SOCIAL_OR_CREATIVE
    router = _Router()
    svc = _service(router)
    schemas, _ = await svc._l1_tool_subset(
        CHAT, "run-s11", True, False, plan, decision=decision)
    assert schemas == []
    result = await svc._l1_tool_phase(
        None, _ctx("лол"), query="лол", lore_enabled=True,
        image_enabled=False, temperature=None, chat_id=CHAT,
        correlation_id="run-s11", l1_plan=plan, response_plan=None,
        fallback_meta={}, time_line="", tool_schemas=schemas)
    assert result is None
    assert router.dispatched == []


@pytest.mark.asyncio
async def test_scenario12_technical_topic_with_sarcasm_makes_no_calls():
    """Сценарий 12: разговор о GPU, ответ сарказмом → веб не запускается."""
    plan = _plan(response_act="banter", capabilities_needed=[])
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="social_chat",
        explicit=ep.ExplicitRequest(search=False),
        supplied=ep.SuppliedSources(), runtime_state=ep.RuntimeState(),
        context=_ok_ctx())
    assert not decision.required
    assert decision.required_caps == ()


def test_scenario14_attributed_retelling_is_not_forced_to_search():
    """Сценарий 14: «Лёха говорил, что у X 5 ГБ» — не новый claim бота."""
    query = "Лёха говорил, что у него 5 ГБ видеопамяти"
    plan = _plan(response_act="answer")
    supplied = dcs._evidence_supplied(query, "", plan)
    assert supplied.attributed_only is True
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="direct_answer", supplied=supplied,
        runtime_state=ep.RuntimeState(), context=_ok_ctx())
    assert not decision.required
    assert decision.evidence_class == "attributed"
    assert decision.skip_reason is \
        ep.EvidenceSkipReason.ATTRIBUTED_HISTORY_OR_SUMMARY


def test_scenario15_new_external_claim_requires_check_even_with_joke():
    """Сценарий 15: «У X официально 5 ГБ» как новый claim → проверка
    обязательна, даже если форма шутливая."""
    plan = _plan(
        response_act="banter",
        external_claims=[{"entity": "iphone 18", "relation": "event",
                          "date": "2027"}])
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="social_chat", supplied=ep.SuppliedSources(),
        runtime_state=ep.RuntimeState(), context=_ok_ctx())
    assert decision.required
    assert decision.evidence_class == "externally_factual"
    assert decision.claims and decision.claims[0].version == "" \
        or decision.claims[0].date == "2027"


def test_external_claims_parsed_from_single_l1_call():
    """§1.6: optional claim-аннотация в ТОМ ЖЕ L1-вызове; мусор отброшен."""
    plan = _plan(external_claims=[
        {"entity": "DeepSeek V4.1 Flash", "relation": "version",
         "version": "4.1"},
        {"relation": "exists"},
        {"entity": "x", "relation": "teleportation"},
        "не-объект",
    ])
    assert len(plan.external_claims) == 1
    claim = plan.external_claims[0]
    assert claim["entity"] == "DeepSeek V4.1 Flash"
    assert claim["relation"] == "version"
    keys = ep.classify_claims(plan)
    assert len(keys) == 1 and keys[0].version == "4.1"


# ── Сценарий 7/8/16/24 + BGS-02: egress = наблюдение, не постцензура ───────


def test_scenario7_categorical_nonexistence_is_observed_not_deleted():
    """Сценарий 7 + BGS-02: «модель X не существует» без источника —
    наблюдение (код + место) и НИ ОДНОЙ правки готового текста.

    Раньше: lookup → повторная генерация → удаление предложения. Теперь
    отсутствие подтверждения = неопределённость: текст доставляется как есть,
    а факт наблюдения едет в событие. Проверка claim↔evidence сохранена — она
    отвечает на вопрос «подтверждено ли», а не «что вырезать»."""
    decision = ep.EvidenceDecision(required=True,
                                   evidence_class="externally_factual")
    answer = "Модели GeForce RTX 9090 не существует. Ну и ладно."
    observation = ep.guard_egress(answer=answer, decision=decision,
                                  evidence_text="")
    assert observation.action == ep.GUARD_OBSERVED_UNVERIFIED
    assert observation.reason_code == ep.REASON_EVIDENCE_CLAIM_OBSERVED
    assert "не существует" in observation.sentence
    # Место указано точно и попадает в исходный текст.
    assert observation.sentence_index == 0
    assert answer[observation.char_start:observation.char_end] \
        == observation.sentence
    # Никакого «удалить» в контракте результата нет.
    assert not hasattr(observation, "drop_allowed")
    assert not hasattr(ep, "drop_claim_sentence")
    assert not hasattr(ep, "GUARD_DROP_CLAIM")


def test_scenario17_metaphor_and_mat_are_outside_guard():
    """Сценарий 17: яркая метафора без проверяемого факта не трогается."""
    decision = ep.EvidenceDecision(required=True,
                                   evidence_class="externally_factual")
    answer = "Этот движок летает как ракета, блин, чистый космос."
    assert ep.guard_egress(answer=answer, decision=decision,
                           evidence_text="").action == ep.GUARD_NONE


@pytest.mark.asyncio
async def test_scenario16_guard_hit_makes_no_second_call_and_keeps_joke():
    """Сценарий 16 + BGS-02: срабатывание guard'а не стоит ни одного вызова.

    Второго поиска нет, повторной генерации нет, шутка и сам claim остаются в
    тексте байт-в-байт: доставляется ровно то, что написал Writer."""
    decision = ep.EvidenceDecision(required=True,
                                   evidence_class="externally_factual")
    answer = "Ну и мрак. Кстати, iPhone 18 выйдет в 2027."
    delivered, stats = await dcs._run_evidence_egress_guard(
        answer=answer, decision=decision, evidence_text="")
    assert delivered == answer                       # ноль правок текста
    assert stats["observed"] == 1
    assert stats["code"] == ep.GUARD_OBSERVED_UNVERIFIED
    assert stats["reason_code"] == ep.REASON_EVIDENCE_CLAIM_OBSERVED
    # Место — именно второе предложение (шутка не в фокусе).
    assert answer[stats["char_start"]:stats["char_end"]] \
        == "Кстати, iPhone 18 выйдет в 2027."
    # У guard'а больше нет ни lookup-, ни rewrite-параметров: вызвать второй
    # поиск или повтор «ради фильтра» физически нечем.
    import inspect
    params = inspect.signature(dcs._run_evidence_egress_guard).parameters
    assert "lookup" not in params and "rewrite" not in params
    assert not hasattr(dcs.DirectChatService, "_evidence_lookup")
    assert not hasattr(dcs.DirectChatService, "_evidence_rewrite")


def test_scenario24_only_new_claim_is_observed_in_mixed_reply():
    """Сценарий 24: пересказ чужого + своя новая цена → наблюдается только
    добавка; предложение-атрибуция не считается неподтверждённым."""
    decision = ep.EvidenceDecision(required=True,
                                   evidence_class="externally_factual")
    answer = ("По словам участников, цена уже 500$. "
              "Новая цена будет 700$.")
    observation = ep.guard_egress(answer=answer, decision=decision,
                                  evidence_text="")
    assert observation.action == ep.GUARD_OBSERVED_UNVERIFIED
    assert "700" in observation.sentence
    assert "500" not in observation.sentence
    answer2 = "Участники спорили об акциях. Новая цена будет 500$."
    observation2 = ep.guard_egress(answer=answer2, decision=decision,
                                   evidence_text="")
    assert observation2.action == ep.GUARD_OBSERVED_UNVERIFIED
    assert "500" in observation2.sentence


def test_scenario8_snippet_is_not_a_read_source():
    """Сценарий 8: без доставленной выдержки число не подтверждается —
    «прочитал документацию» даёт наблюдение, а с выдержкой — нет."""
    decision = ep.EvidenceDecision(required=True,
                                   evidence_class="externally_factual")
    answer = "Я прочитал документацию: там 16 ГБ видеопамяти."
    observation = ep.guard_egress(answer=answer, decision=decision,
                                  evidence_text="")
    assert observation.action == ep.GUARD_OBSERVED_UNVERIFIED
    supported = ep.guard_egress(
        answer=answer, decision=decision,
        evidence_text="Спецификация: видеопамяти 16 ГБ, шина 256 бит.")
    assert supported.action == ep.GUARD_NONE


# ── Сценарии 19/23/26: фон и трансформация не запускают сеть ───────────────


def test_scenario19_background_services_have_no_web_imports():
    """Сценарий 19/20/22: фоновая стадия не импортирует поисковый контур."""
    root = pathlib.Path(__file__).resolve().parents[1]
    for name in ("summary_generator", "dream_worker", "summary_memory",
                 "dossier_service"):
        path = root / "services" / f"{name}.py"
        if not path.exists():
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
            elif isinstance(node, ast.Import):
                imported.update(a.name for a in node.names)
        assert "services.search_aggregator" not in imported
        assert "services.web_content_extractor" not in imported
        assert "services.tool_router" not in imported


def test_scenario23_public_summary_retelling_is_transformation():
    """Сценарий 23: пересказ Summary не «допроверяется» вебом."""
    plan = _plan(response_act="summarization", structure="summary")
    supplied = dcs._evidence_supplied(
        "перескажи кратко", "В чате обсуждали новость о ценах", plan)
    assert supplied.transformed_only is True
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="summarization", supplied=supplied,
        runtime_state=ep.RuntimeState(), context=_ok_ctx())
    assert not decision.required
    assert decision.skip_reason is \
        ep.EvidenceSkipReason.TEXT_TRANSFORM_OR_TRANSLATION


# ── Сценарии 28/29: Initiative ─────────────────────────────────────────────


def test_scenario28_silent_and_react_have_no_evidence_phase():
    """Сценарий 28: SILENT/REACT — участие решено до tool-фазы, 0 поисков."""
    for action in ("silent", "react"):
        decision = ep.evaluate_evidence_need(
            plan=_plan(action=action), task_kind="social_chat",
            runtime_state=ep.RuntimeState(), context=_ok_ctx())
        assert not decision.required
        assert decision.evidence_class == "social"
        assert decision.skip_reason is ep.EvidenceSkipReason.SILENT_OR_REACT_ONLY
        assert decision.required_caps == ()
        assert decision.skip_code() == "stage_skipped"


def test_scenario29_initiative_path_structure():
    """Сценарий 29: участиe решается ДО tool-фазы, retrieval — в Writer-методе.

    `handle_initiative` (оркестратор) сам инструментов не запускает: SILENT/
    REACT выходят раньше генерации. Сам retrieval/guard живёт в
    `generate_initiative_reply` — том же методе, что пишет инициативный текст."""
    root = pathlib.Path(__file__).resolve().parents[1]
    tree = ast.parse((root / "services" / "direct_chat_service.py")
                     .read_text(encoding="utf-8"))

    def _used(func_name: str) -> set[str]:
        target = None
        for node in ast.walk(tree):
            if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)) \
                    and node.name == func_name:
                target = node
                break
        assert target is not None, func_name
        used: set[str] = set()
        for node in ast.walk(target):
            if isinstance(node, ast.Attribute):
                used.add(node.attr)
            elif isinstance(node, ast.Name):
                used.add(node.id)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                used.add(node.value)      # getattr(self, "_name")-форма
        return used

    handle_used = _used("handle_initiative")
    for forbidden in ("_l1_tool_phase", "_l1_tool_subset", "_evidence_preflight",
                      "_evidence_lookup", "_evidence_rewrite",
                      "run_simple_tools"):
        assert forbidden not in handle_used, forbidden
    reply_used = _used("generate_initiative_reply")
    for required in ("_evidence_preflight", "_l1_tool_subset", "_l1_tool_phase",
                     "_run_evidence_egress_guard"):
        assert required in reply_used, required
    # BGS-02: ни второго поиска, ни повторной генерации после Writer'а —
    # у инициативы ровно тот же postprocess, что у Direct.
    for gone in ("_evidence_lookup", "_evidence_rewrite"):
        assert gone not in reply_used, gone


class _InitMemory:
    """Мини-окно чата для инициативного пути (без БД)."""

    async def get_window_messages(self, chat_id):
        return [{"role": "user", "content": "обсуждали релиз 1017"}]


def _init_service(router, monkeypatch, answer="Кстати, релиз 1017 вышел 1 октября."):
    svc = _service(router)
    svc.memory = _InitMemory()
    writer_calls: list[dict] = []

    async def _persona(chat_id):
        return "persona"

    async def _writer(self, chat_id, query, *, temperature=None,
                      correlation_id=None, **kw):
        writer_calls.append({"query": query,
                             "evidence": kw.get("evidence", ""),
                             "user_blocks": list(kw.get("user_blocks") or [])})
        return (answer, "reply")

    svc._initiative_persona_block = _persona
    monkeypatch.setattr(dcs.DirectChatService, "_l2_write_answer", _writer)
    return svc, writer_calls


@pytest.mark.asyncio
async def test_scenario29_initiative_uses_same_evidence_contour(monkeypatch):
    """Сценарий 29: инициатива С внешним claim'ом — тот же контур.

    Инициатива не «отдельный контур»: тот же `_evidence_preflight`, та же
    tool-фаза по `required_caps`, тот же пакет в Writer и тот же bounded
    egress-guard. Поисковый запрос — из claim-key плана, не из цели."""
    router = _Router(outputs={"execute_web_search": "Релиз 1017 вышел 1 октября"})
    svc, writer_calls = _init_service(router, monkeypatch)
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    plan = _plan(response_act="answer", external_claims=[
        {"entity": "релиз 1017", "relation": "event", "date": "1 октября"}])
    text = await svc.generate_initiative_reply(
        CHAT, {"goal": "напомнить про релиз 1017"}, l1_plan=plan,
        correlation_id="run-s29")
    assert [d["tool"] for d in router.dispatched] == ["execute_web_search"]
    assert "релиз 1017" in json.dumps(router.dispatched[0]["arguments"],
                                      ensure_ascii=False).lower()
    assert writer_calls and writer_calls[0]["evidence"]
    assert any(block.startswith("[EVIDENCE]")
               for block in writer_calls[0]["user_blocks"])
    assert text


@pytest.mark.asyncio
async def test_scenario29_initiative_answer_without_claims_makes_no_search(
        monkeypatch):
    """Инициатива `response_act=answer` без claim'ов — 0 сети, но честный unmet.

    Внутренняя цель («напомнить про релиз 1017») — служебный текст, а не
    пользовательский вопрос: адресовать запрос нечем, поэтому tool-фаза не
    запускается и Writer не получает пакета. Но акт `answer` сам по себе несёт
    внешний факт (§1.2 п.6), и по §5.2/сценарию 29 инициатива подчиняется тем
    же правилам, что Direct: проверка ОБЯЗАТЕЛЬНА, её отсутствие помечается
    `required_unmet`, и Writer получает «внешняя проверка НЕ выполнена» вместо
    молчаливого «проверять нечего»."""
    router = _Router(outputs={"execute_web_search": "что-то из сети"})
    svc, writer_calls = _init_service(router, monkeypatch,
                                      answer="Кстати, в чате тихо.")
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    text = await svc.generate_initiative_reply(
        CHAT, {"goal": "напомнить Ane про релиз 1017"},
        l1_plan=_plan(response_act="answer"), correlation_id="run-s29b")
    assert router.dispatched == []
    assert text == "Кстати, в чате тихо."
    assert writer_calls and writer_calls[0]["evidence"] == ""
    note = " ".join(writer_calls[0]["user_blocks"])
    assert "[EVIDENCE]" in note
    assert "внешняя проверка НЕ выполнена" in note



@pytest.mark.asyncio
async def test_scenario28_initiative_silent_makes_no_calls(monkeypatch):
    """Сценарий 28: SILENT/REACT доходят до Writer-метода — и не тратят ничего."""
    router = _Router()
    svc, writer_calls = _init_service(router, monkeypatch)
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    for action in ("silent", "react"):
        text = await svc.generate_initiative_reply(
            CHAT, {"goal": "x"}, l1_plan=_plan(action=action),
            correlation_id="run-s28")
        assert text == ""
    assert router.dispatched == []
    assert writer_calls == []



def test_review_decimal_number_is_not_a_version_claim():
    """Review fix 1: дробное число само по себе — не claim о версии.

    «версия 1.5» и «1.2.3» остаются высокорисковыми (наблюдаются), а
    «1.5 часа» — нет: иначе guard помечал бы обычную арифметику в болтовне."""
    factual = ep.EvidenceDecision(required=True,
                                  evidence_class="externally_factual")
    assert ep.guard_egress(
        answer="Потратил 1.5 часа на отладку этой штуки.",
        decision=factual, evidence_text="").action == ep.GUARD_NONE
    assert ep.guard_egress(
        answer="Вышла версия 1.5 этого ядра.",
        decision=factual, evidence_text="").action == \
        ep.GUARD_OBSERVED_UNVERIFIED
    assert ep.guard_egress(
        answer="Сборка 1.2.3 падает на старте.",
        decision=factual, evidence_text="").action == \
        ep.GUARD_OBSERVED_UNVERIFIED


@pytest.mark.asyncio
async def test_review_social_reply_with_decimal_makes_no_lookup():
    """Review fix 1/2 + BGS-02: социальная реплика с «1.5 часа» → тишина.

    Guard для социального класса запускается (в шутке может быть добавленный
    Writer'ом новый внешний факт), но детектор высокого риска её не трогает:
    «1.5 часа» — арифметика, а не claim о версии. Ни наблюдения, ни правки."""
    plan = _plan(response_act="banter")
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="social_chat", supplied=ep.SuppliedSources(),
        runtime_state=ep.RuntimeState(), context=_ok_ctx())
    assert not decision.required
    observation = ep.guard_egress(
        answer="Я потратил 1.5 часа на этот баг, зато выспался.",
        decision=decision, evidence_text="")
    assert observation.action == ep.GUARD_NONE
    assert observation.note != "not_externally_factual"   # guard реально проверял
    assert observation.note == ""                         # и ничего не нашёл
    answer, stats = await dcs._run_evidence_egress_guard(
        answer="Я потратил 1.5 часа на этот баг, зато выспался.",
        decision=decision, evidence_text="")
    assert answer == "Я потратил 1.5 часа на этот баг, зато выспался."
    assert stats["observed"] == 0
    assert stats["code"] == ep.GUARD_NONE


# ── Review fix 2: guard НЕ выключен для шутки и атрибутированного пересказа ─


def _banter_decision() -> "ep.EvidenceDecision":
    """Реальное решение политики для шутки: act=banter, claim'ов нет."""
    decision = ep.evaluate_evidence_need(
        plan=_plan(response_act="banter"), task_kind="social_chat",
        supplied=ep.SuppliedSources(), runtime_state=ep.RuntimeState(),
        context=_ok_ctx())
    assert decision.evidence_class == "social"
    assert decision.required is False and decision.claims == ()
    assert decision.required_caps == ()
    return decision


def _attributed_decision() -> "ep.EvidenceDecision":
    """Реальное решение политики для пересказа чужой речи (сц. 24)."""
    decision = ep.evaluate_evidence_need(
        plan=_plan(response_act="other"), task_kind="social_chat",
        supplied=ep.SuppliedSources(attributed_only=True),
        runtime_state=ep.RuntimeState(), context=_ok_ctx())
    assert decision.evidence_class == "attributed"
    assert decision.required is False and decision.claims == ()
    return decision


@pytest.mark.asyncio
async def test_review_fix2_joke_with_added_nonexistence_is_observed():
    """Сценарий 16 + BGS-02: «Кстати, модели GeForce RTX 9090 не существует»
    в шутке — наблюдение, но НЕ удаление.

    Класс `social` не глушит guard: добавленный Writer'ом новый внешний факт —
    это НАШ claim, и он должен быть виден в телеметрии. Реакции на него больше
    нет: шутка и claim доставляются байт-в-байт (раньше был lookup + повтор +
    вырезание предложения)."""
    decision = _banter_decision()
    answer = "Ну и мрак. Кстати, модели GeForce RTX 9090 не существует."
    observation = ep.guard_egress(answer=answer, decision=decision,
                                  evidence_text="")
    assert observation.action == ep.GUARD_OBSERVED_UNVERIFIED
    assert "не существует" in observation.sentence
    assert "Ну и мрак" not in observation.sentence     # шутка не в фокусе

    text, stats = await dcs._run_evidence_egress_guard(
        answer=answer, decision=decision, evidence_text="")
    assert text == answer                              # байт-в-байт
    assert stats["observed"] == 1
    assert stats["code"] == ep.GUARD_OBSERVED_UNVERIFIED
    assert answer[stats["char_start"]:stats["char_end"]] \
        == "Кстати, модели GeForce RTX 9090 не существует."


@pytest.mark.asyncio
async def test_review_fix2_attributed_retelling_observes_only_the_addition():
    """Сценарий 24: атрибуция + НОВАЯ цена → наблюдается только добавка.

    «По словам участников, цена 500$» — чужая речь (попредложенческий skip),
    «Новая цена будет 700$» — собственный claim Writer'а: он и попадает в
    наблюдение, а пересказ остаётся в тексте."""
    decision = _attributed_decision()
    answer = ("По словам участников, цена уже 500$. "
              "Новая цена будет 700$.")
    observation = ep.guard_egress(answer=answer, decision=decision,
                                  evidence_text="")
    assert observation.action == ep.GUARD_OBSERVED_UNVERIFIED
    assert "700" in observation.sentence and "500" not in observation.sentence

    text, stats = await dcs._run_evidence_egress_guard(
        answer=answer, decision=decision, evidence_text="")
    assert text == answer
    assert "700" in text
    assert stats["observed"] == 1

    # Та же реплика БЕЗ добавки — guard молчит, атрибуция не наш claim.
    clean = ep.guard_egress(
        answer="По словам участников, цена уже 500$.",
        decision=decision, evidence_text="")
    assert clean.action == ep.GUARD_NONE


def test_review_fix2_transformation_class_is_still_not_guarded():
    """Сценарий 23: пересказ Summary не «допроверяется» вебом.

    Класс-уровневый skip сужен, но не снят: `transformation` по-прежнему вне
    egress-проверки (иначе пересказ поданного текста стоил бы сети)."""
    plan = _plan(response_act="summarization", structure="summary")
    supplied = dcs._evidence_supplied(
        "перескажи кратко", "В чате обсуждали новость о ценах", plan)
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="social_chat", supplied=supplied,
        runtime_state=ep.RuntimeState(), context=_ok_ctx())
    assert decision.evidence_class == "transformation"
    verdict = ep.guard_egress(answer="Новая цена будет 700$.",
                              decision=decision, evidence_text="")
    assert verdict.action == ep.GUARD_NONE
    assert verdict.note == "not_externally_factual"


def test_review_fix2_direct_unknown_plan_still_requires_check():
    """§1.2 п.8 для Direct: неизвестно → проверка требуется.

    Правило 7b (review-fix 2) было ГЛОБАЛЬНЫМ и гасило п.8: план
    `response_act=other` + `tool_policy=none` без `external_claims` в Direct
    получал «проверка не требуется», хотя содержания мы просто не знаем.
    Теперь его законная часть живёт только на инициативном пути
    (`RuntimeState.initiative`)."""
    decision = ep.evaluate_evidence_need(
        plan=_plan(response_act="other", tool_policy="none"),
        task_kind="direct_answer", supplied=ep.SuppliedSources(),
        runtime_state=ep.RuntimeState(), context=_ok_ctx())
    assert decision.required is True
    assert decision.required_caps == ("web_search",)
    assert decision.skip_reason is None
    assert decision.note == "unknown_requires_check"


def test_review_fix2_casual_initiative_plan_without_claims_needs_no_search():
    """Инициатива/casual с response_act=other и без claim'ов → нет проверки.

    Адресного запроса у инициативного хода нет: единственный его источник —
    claim-key плана (`claims_query`)."""
    decision = ep.evaluate_evidence_need(
        plan=_plan(response_act="other"), task_kind="social_chat",
        supplied=ep.SuppliedSources(),
        runtime_state=ep.RuntimeState(initiative=True), context=_ok_ctx())
    assert decision.required is False
    assert decision.required_caps == ()
    assert decision.skip_reason is ep.EvidenceSkipReason.NO_NEW_EXTERNAL_CLAIM
    assert decision.note == "initiative_without_claim_query"
    assert ep.claims_query(decision) == ""
    claim_plan = _plan(response_act="answer", external_claims=[
        {"entity": "GeForce RTX 9090", "relation": "version", "version": "1.0"}])
    factual = ep.evaluate_evidence_need(
        plan=claim_plan, task_kind="social_chat",
        supplied=ep.SuppliedSources(),
        runtime_state=ep.RuntimeState(initiative=True), context=_ok_ctx())
    assert factual.required and factual.required_caps == ("web_search",)
    query = ep.claims_query(factual)
    assert "geforce rtx 9090" in query.lower() and "1.0" in query
    assert "напомнить" not in query


def test_review_fix4_initiative_factual_act_without_claims_requires_check():
    """§5.2/сценарий 29: инициатива с ФАКТИЧЕСКИМ актом подчиняется Direct.

    Послабление правила 6 («адресовать запрос нечем») относится только к
    нефактическим актам (`other`, social). `response_act=answer` сам по себе
    несёт внешний факт (§1.2 п.6) → проверка ОБЯЗАТЕЛЬНА и для инициативы;
    отсутствие адресного запроса даёт не «проверка не требуется», а честный
    `required_unmet` из preflight (см. сценарий-тест выше)."""
    decision = ep.evaluate_evidence_need(
        plan=_plan(response_act="answer"), task_kind="social_chat",
        supplied=ep.SuppliedSources(),
        runtime_state=ep.RuntimeState(initiative=True), context=_ok_ctx())
    assert decision.required is True
    assert decision.required_caps == ("web_search",)
    assert decision.skip_reason is None
    assert decision.note == "factual_plan_act"
    assert ep.claims_query(decision) == ""
    unmet = ep.mark_required_unmet(decision)
    assert unmet.required is True and unmet.required_unmet is True
    assert unmet.required_caps == ()
    assert "no_addressable_query" in unmet.note


@pytest.mark.asyncio
async def test_review_fix2_casual_initiative_makes_no_search(monkeypatch):
    """Инициатива с response_act=other и без claim'ов → 0 сетевых вызовов.

    Раньше §1.2 п.8 отправлял веб-поиск по внутренней формулировке цели
    («напомнить про релиз 1017»); теперь это NO_NEW_EXTERNAL_CLAIM, а запрос
    (если он вообще нужен) строится только из claim'а."""
    router = _Router()
    svc, writer_calls = _init_service(router, monkeypatch,
                                      answer="Кстати, в чате тихо.")
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    text = await svc.generate_initiative_reply(
        CHAT, {"goal": "напомнить про релиз 1017"},
        l1_plan=_plan(response_act="other"), correlation_id="run-rf2")
    assert router.dispatched == []
    assert text == "Кстати, в чате тихо."
    assert writer_calls and writer_calls[0]["evidence"] == ""


@pytest.mark.asyncio
async def test_review_fix3_initiative_search_marker_is_not_a_request(monkeypatch):
    """P1 semantic-routing (2026-11-10, §7): маркер поиска во ВНУТРЕННЕЙ
    формулировке инициативной цели не делает проверку обязательной.

    Раньше «погугли …» в goal включал `required` и давал unmet-пометку — то
    есть стем бота запускал сетевую проверку. Теперь служебная цель не
    отправляется в поисковик и не создаёт обязательства: 0 сетевых вызовов,
    Writer получает обычный контекст. Честный `required_unmet` при реально
    обязательной проверке проверяется unit-тестом `mark_required_unmet`
    (см. `test_review_fix4_…`)."""
    router = _Router(outputs={"execute_web_search": "что-то из сети"})
    svc, writer_calls = _init_service(router, monkeypatch,
                                      answer="Кстати, в чате тихо.")
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    text = await svc.generate_initiative_reply(
        CHAT, {"goal": "погугли про релиз 1017"},
        l1_plan=_plan(response_act="other"), correlation_id="run-rf3")
    assert router.dispatched == []
    assert text == "Кстати, в чате тихо."
    assert writer_calls and writer_calls[0]["evidence"] == ""
    note = " ".join(writer_calls[0]["user_blocks"])
    assert "внешняя проверка НЕ выполнена" not in note


@pytest.mark.asyncio
async def test_egress_observation_never_calls_the_network():
    """BGS-02: у egress-проверки нет сетевого пути вовсе.

    Раньше адресный lookup после Writer'а перепроверял `allowed()` (RBAC →
    запрет сети → провайдер → квота). Теперь второго поиска нет по построению:
    сборка из одного tool-шага даёт НОЛЬ вызовов даже при полностью
    разрешённом контексте — рубильник/RBAC/SSRF охраняют единственный
    pre-Writer путь (`_evidence_preflight` → `_l1_tool_subset`/`_l1_tool_phase`),
    их собственные коды проверяются отдельно
    (`test_rbac_quota_ssrf_codes_are_specific`, `test_c3_*`)."""
    router = _Router(outputs={"execute_web_search": "DeepSeek 4.1"})
    svc = _service(router)
    decision = ep.EvidenceDecision(required=True,
                                   evidence_class="externally_factual",
                                   required_caps=("web_search",))
    # Контекст полностью разрешающий: если бы у guard'а оставался сетевой
    # путь, он бы им воспользовался.
    assert ep.allowed("web_search", _ok_ctx())[0] is True
    _ = svc

    answer = "Вышла версия 1.5 этого ядра."
    delivered, stats = await dcs._run_evidence_egress_guard(
        answer=answer, decision=decision, evidence_text="")
    assert router.dispatched == []          # 0 сетевых вызовов
    assert delivered == answer
    assert stats["observed"] == 1
    assert stats["code"] == ep.GUARD_OBSERVED_UNVERIFIED
    # Ни «адресного запроса», ни повторной генерации в статистике нет.
    assert "lookup_used" not in stats and "retry_used" not in stats


def test_review_user_forbidden_is_valid_skip_not_failure():
    """Review fix: запрет сети — законный skip (`disabled`), не сбой проверки."""
    decision = ep.evaluate_evidence_need(
        plan=_plan(response_act="answer"), task_kind="direct_answer",
        supplied=ep.SuppliedSources(),
        runtime_state=ep.RuntimeState(user_forbids_external=True),
        context=_ok_ctx())
    assert not decision.required
    assert decision.required_unmet is False
    assert decision.failure_code is None
    assert decision.skip_reason is ep.EvidenceSkipReason.USER_FORBIDS_EXTERNAL
    assert decision.skip_code() == "disabled"
    assert decision.required_caps == ()
    assert decision.blocked == (("web_search", ep.BLOCK_EXTERNAL_DISABLED),)


def test_review_scenario13_hardware_question_is_runtime_source():
    """Сценарий 13: «на каком железе ты это запускал?» — runtime, не веб.

    Вопрос о собственной машине/запуске отвечается фактическим runtime-источником,
    а не внешним поиском; класс не `externally_factual`."""
    query = "на каком железе ты это запускал?"
    assert ep.is_runtime_self_question(query)
    plan = _plan(response_act="answer")
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="direct_answer",
        supplied=dcs._evidence_supplied(query, "", plan),
        runtime_state=ep.RuntimeState(
            self_status_question=ep.is_runtime_self_question(query)),
        context=_ok_ctx())
    assert not decision.required
    assert decision.evidence_class == "runtime"
    assert decision.skip_reason is ep.EvidenceSkipReason.SUFFICIENT_RUNTIME_SOURCE


# ── Сценарии 30/31: qualified reuse по claim-key ───────────────────────────


def _reuse_plan(version="4.1") -> l1.L1Plan:
    return _plan(external_claims=[{"entity": "deepseek v4.1 flash",
                                   "relation": "version",
                                   "version": version}])


def test_scenario30_same_claim_with_fresh_source_is_verified_reuse():
    """Сценарий 30: тот же claim + свежий источник → verified_reuse, 0 поиска."""
    plan = _reuse_plan("4.1")
    keys = ep.classify_claims(plan)
    supplied = ep.SuppliedSources(verified_reuse=frozenset({keys[0].key()}))
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="direct_answer", supplied=supplied,
        runtime_state=ep.RuntimeState(), context=_ok_ctx())
    assert not decision.required
    assert decision.skip_reason is ep.EvidenceSkipReason.QUALIFIED_VERIFIED_REUSE
    assert decision.skip_code() == "exact_match_used"
    assert decision.claims and decision.claims[0].key() == keys[0].key()


def test_scenario31_changed_version_invalidates_reuse():
    """Сценарий 31: другая версия → другой claim-key, reuse не засчитан."""
    old = _reuse_plan("4.1")
    keys = ep.classify_claims(old)
    supplied = ep.SuppliedSources(verified_reuse=frozenset({keys[0].key()}))
    decision = ep.evaluate_evidence_need(
        plan=_reuse_plan("4.2"), task_kind="direct_answer", supplied=supplied,
        runtime_state=ep.RuntimeState(), context=_ok_ctx())
    assert decision.required and not decision.required_unmet


def test_claim_key_canon_distinguishes_metric_and_date():
    """§3.2: «тема та же» недостаточно — метрика/дата меняют ключ."""
    base = ep.ClaimKey("X", "spec", metric="5 гб")
    other_metric = ep.ClaimKey("X", "spec", metric="8 гб")
    other_date = ep.ClaimKey("X", "spec", date="2027")
    assert base.key() != other_metric.key()
    assert base.key() != other_date.key()
    assert base.key() == ep.ClaimKey("  X ", "SPEC", metric="5  ГБ").key()


# ── Сценарии 32/33: история чата и собственный runtime ─────────────────────


def test_scenario32_chat_history_answer_needs_no_network():
    """Сценарий 32: «что было в чате» → исторический источник, 0 веба."""
    decision = ep.evaluate_evidence_need(
        plan=_plan(response_act="historical_recall"),
        task_kind="historical_recall",
        supplied=ep.SuppliedSources(history_answer=True),
        runtime_state=ep.RuntimeState(), context=_ok_ctx())
    assert not decision.required
    assert decision.evidence_class == "historical"
    assert decision.skip_reason is \
        ep.EvidenceSkipReason.SUFFICIENT_CHAT_HISTORY_SOURCE


def test_scenario33_own_model_question_is_runtime_source():
    """Сценарий 33: «на какой модели работаешь?» → runtime, не веб; Writer
    получает фактический маршрут вызова, а не догадку из промпта."""
    query = "на какой модели ты работаешь?"
    plan = _plan(response_act="answer")
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="direct_answer",
        supplied=dcs._evidence_supplied(query, "", plan),
        runtime_state=ep.RuntimeState(self_status_question=True,
                                      effective_route="deepseek-v4.1-flash"),
        context=_ok_ctx())
    assert not decision.required
    assert decision.evidence_class == "runtime"
    assert decision.skip_reason is ep.EvidenceSkipReason.SUFFICIENT_RUNTIME_SOURCE
    note = ep.runtime_source_note("deepseek-v4.1-flash", provider="opencode-go")
    assert "opencode-go/deepseek-v4.1-flash" in note
    svc = _service()
    writer_note = svc._evidence_writer_note(
        decision, "", route="deepseek-v4.1-flash")
    assert "deepseek-v4.1-flash" in writer_note


def test_runtime_self_question_detector_is_narrow():
    """Детектор «о себе» не срабатывает на технический вопрос о моделях."""
    assert ep.is_runtime_self_question("бот, на какой модели ты работаешь?")
    assert ep.is_runtime_self_question("на каком железе ты это запускал?")
    assert not ep.is_runtime_self_question(
        "какая модель лучше для игр в 2026?")
    assert not ep.is_runtime_self_question("какое железо взять для игр?")


# ── Сценарий 41: запрет сети/RBAC/квота/SSRF ───────────────────────────────


def test_c3_search_switch_off_blocks_network_and_reason_is_honest():
    """C3/сценарий 41: выключенный «Модуль Поиск» = 0 сетевых вызовов.

    Выключенный рубильник — законный skip (`disabled`, `USER_FORBIDS_EXTERNAL`),
    а не «проверка сорвалась»: сеть просто не разрешена (§1.4)."""
    plan = _plan(capabilities_needed=["web_search"])
    ctx = _ok_ctx(network_allowed={"web_search": False, "fetch_url": True})
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="direct_answer",
        supplied=ep.SuppliedSources(), runtime_state=ep.RuntimeState(),
        context=ctx)
    assert not decision.required
    assert decision.skip_reason is ep.EvidenceSkipReason.USER_FORBIDS_EXTERNAL
    assert decision.skip_code() == "disabled"
    assert decision.blocked == (("web_search", ep.BLOCK_EXTERNAL_DISABLED),)
    effective, blocked = ep.effective_capabilities(
        ("web_search",), ("web_search",), ctx)
    assert effective == () and blocked


@pytest.mark.asyncio
async def test_c3_subset_hides_web_tools_when_module_off(monkeypatch):
    """C3: рубильник действует в Direct tool-пути (не только в хендлерах)."""

    class _Cfg:
        def get(self, key, default=None):
            return False if key == "flags.search_enabled" else default

    hot.set_config_cache(_Cfg())
    plan = _plan(capabilities_needed=["web_search"])
    svc = _service(_Router())
    schemas, rejected = await svc._l1_tool_subset(
        CHAT, "run-c3", True, False, plan)
    assert "execute_web_search" not in {
        t["function"]["name"] for t in schemas}
    assert ("web_search", "disabled") in rejected


def test_user_forbids_external_is_recorded_skip():
    """§1.5 п.2/§1.4: явный запрет пользователя → skip `disabled`, не сбой."""
    decision = ep.evaluate_evidence_need(
        plan=_plan(response_act="answer"), task_kind="direct_answer",
        supplied=ep.SuppliedSources(),
        runtime_state=ep.RuntimeState(user_forbids_external=True),
        context=_ok_ctx())
    assert not decision.required
    assert decision.skip_reason is ep.EvidenceSkipReason.USER_FORBIDS_EXTERNAL
    assert decision.required_caps == ()
    assert ep.is_external_forbidden("без интернета, просто скажи")
    assert not ep.is_external_forbidden("найди в интернете, что это")


def test_rbac_quota_ssrf_codes_are_specific():
    """§1.5: RBAC/квота/SSRF — конкретные коды, не «неизвестно»."""
    assert ep.allowed("web_search", _ok_ctx(rbac_ok=False)) == \
        (False, ep.BLOCK_RBAC)
    assert ep.allowed("web_search", _ok_ctx(quota_ok={"web_search": False})) \
        == (False, ep.BLOCK_QUOTA)
    assert ep.allowed("fetch_url", _ok_ctx(ssrf_ok={"fetch_url": False})) \
        == (False, ep.BLOCK_SSRF)
    assert ep.allowed("source_read", _ok_ctx()) == \
        (False, ep.BLOCK_CAPABILITY_NOT_READY)


# ── C4: один резерв вывода и один измеритель ───────────────────────────────


def test_c4_no_double_output_reserve():
    """C4: композер уже вычел резерв вывода — второй раз не вычитаем."""
    tight = dx.l2_evidence_budget_chars(400, other_chars=1200)
    double = dx.l2_evidence_budget_chars(400, other_chars=1200,
                                         output_reserve_tokens=512)
    assert tight is not None and tight > dx.EVIDENCE_FLOOR_CHARS
    assert double == dx.EVIDENCE_FLOOR_CHARS
    # Явный резерв вызывающего по-прежнему работает (совместимость).
    assert dx.l2_evidence_budget_chars(8000, 4000,
                                       output_reserve_tokens=0) > 0


def test_c4_measure_includes_plan_block_and_system_base():
    """C4/§4.2: «прочее» считается одним измерителем по всему payload."""
    only_users = dx.measure_nonevidence_chars(user_blocks=["x" * 100])
    full = dx.measure_nonevidence_chars(
        system_base="s" * 1000, plan_block="p" * 500,
        time_line="t" * 50, user_blocks=["x" * 100],
        lessons="l" * 10, speech="c" * 10, character="h" * 10)
    assert full > only_users
    assert full == 1000 + 500 + 50 + 100 + 10 + 10 + 10


# ── Сценарий 45: размеченный corpus — нет необоснованных skip/вызовов ──────


CORPUS = [
    # (label, class, required, plan-overrides, supplied, explicit)
    ("social", "social", False, {"response_act": "banter"}, {}, {}),
    ("joke", "social", False, {"response_act": "tease"}, {}, {}),
    ("attributed", "attributed", False, {"response_act": "answer"},
     {"attributed_only": True}, {}),
    ("transform", "transformation", False,
     {"response_act": "summarization", "structure": "summary"},
     {"transformed_only": True}, {}),
    ("history", "historical", False, {"response_act": "historical_recall"},
     {"history_answer": True}, {}),
    ("runtime", "runtime", False, {"response_act": "answer"},
     {"self_question": True}, {}),
    ("fact", "externally_factual", True, {"response_act": "answer"}, {}, {}),
    ("explicit", "externally_factual", True, {"response_act": "banter"}, {},
     {"search": True}),
]


@pytest.mark.parametrize("label,klass,required,over,supplied_over,explicit_over",
                         CORPUS)
def test_scenario45_corpus_zero_invalid_skip_zero_extra_search(
        label, klass, required, over, supplied_over, explicit_over):
    """Сценарий 45: класс/обязательность по размеченному корпусу.

    Контрактные метрики: `invalid_skip == 0` (ни одна обязательная проверка
    не потеряна) и `unnecessary_search == 0` (на исключённых классах нет
    вызовов)."""
    supplied_over = dict(supplied_over)
    self_question = bool(supplied_over.pop("self_question", False))
    plan = _plan(**over)
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="direct_answer",
        explicit=ep.ExplicitRequest(**{'search': bool(
            dict(explicit_over).get("search", False))}),
        supplied=ep.SuppliedSources(**supplied_over),
        runtime_state=ep.RuntimeState(self_status_question=self_question),
        context=_ok_ctx())
    assert decision.evidence_class == klass, label
    assert decision.required is required, label
    invalid_skip = (not decision.required) and required
    unnecessary_search = decision.required and klass in (
        "social", "attributed", "transformation", "historical", "runtime")
    assert invalid_skip is False, label
    assert unnecessary_search is False, label


# ── Интеграция: preflight политики на реальном шве сервиса ─────────────────


@pytest.mark.asyncio
async def test_preflight_wires_decision_and_emits_event(monkeypatch):
    """§2.1: preflight ДО tool-фазы возвращает required-решение и событие."""
    events: list = []
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    monkeypatch.setattr(dcs, "_EVIDENCE_EVENT_POLICY",
                        "EVIDENCE_POLICY_DECIDED")
    original = dcs.emit_agentic_event
    monkeypatch.setattr(dcs, "emit_agentic_event",
                        lambda name, **kw: events.append((name, kw)))
    try:
        svc = _service()
        plan = _plan(response_act="answer")
        decision = await svc._evidence_preflight(
            CHAT, "run-pre", query="у новой карты 5 ГБ памяти?",
            reply_text="", l1_plan=plan, response_plan=plan.to_response_plan())
        assert decision.required and decision.required_caps == ("web_search",)
        assert decision.network_calls == 0
        assert any(name == "EVIDENCE_POLICY_DECIDED" for name, _ in events)
        fields = dict(events[0][1])
        assert fields.get("network_calls") == 0
        assert fields.get("evidence_class") == "externally_factual"
    finally:
        monkeypatch.setattr(dcs, "emit_agentic_event", original)


@pytest.mark.asyncio
async def test_preflight_is_fail_open(monkeypatch):
    """Сбой политики не роняет ход (честная пометка, обычный ход)."""
    async def boom(*a, **kw):
        raise RuntimeError("policy boom")

    monkeypatch.setattr(dcs, "_evidence_context", boom)
    svc = _service()
    plan = _plan(response_act="answer")
    decision = await svc._evidence_preflight(
        CHAT, "run-fail", query="вопрос", reply_text="", l1_plan=plan,
        response_plan=plan.to_response_plan())
    assert decision.required is False
    assert decision.note == "preflight_error"


# ── kill-switch: OFF → прежнее поведение (без обязательной проверки) ───────


def test_policy_gate_off_returns_previous_behaviour():
    """§8.2: EVIDENCE_ROUTING_POLICY_ENABLED OFF → проверка не требуется."""
    ep.POLICY_ENABLED_OVERRIDE = False
    decision = ep.evaluate_evidence_need(
        plan=_plan(response_act="answer"), task_kind="direct_answer",
        runtime_state=ep.RuntimeState(enabled=ep.policy_enabled()),
        context=_ok_ctx())
    assert not decision.required and decision.note == "policy_disabled"


@pytest.mark.asyncio
async def test_egress_gate_off_keeps_answer_byte_identical():
    """§8.2 + BGS-02: EVIDENCE_EGRESS_GUARD_ENABLED OFF → ни наблюдения, ни
    правок (ответ байт-в-байт даже без guard'а)."""
    ep.EGRESS_ENABLED_OVERRIDE = False
    decision = ep.EvidenceDecision(required=True,
                                   evidence_class="externally_factual")
    answer, stats = await dcs._run_evidence_egress_guard(
        answer="Модели X не существует.", decision=decision,
        evidence_text="")
    assert answer == "Модели X не существует."
    assert stats["observed"] == 0
    assert stats["code"] == ep.GUARD_NONE


@pytest.mark.asyncio
async def test_egress_event_keeps_zero_based_location(monkeypatch):
    """BGS-02.9: место срабатывания «0» — это НАЙДЕНО, а не «нет места».

    Наблюдение на первом предложении даёт ``sentence_index=0`` и
    ``char_start=0``. Событие обязано передать именно нули: иначе inspector
    показывает «место не найдено», хотя текст и доставка совпадают
    байт-в-байт (``or -1`` в эмиттере превращал валидный 0 в -1).
    """
    decision = ep.EvidenceDecision(required=True,
                                   evidence_class="externally_factual")
    answer = "Модели GeForce RTX 9090 не существует."
    observation = ep.guard_egress(answer=answer, decision=decision,
                                  evidence_text="")
    assert observation.action == ep.GUARD_OBSERVED_UNVERIFIED
    stats = observation.event_fields()
    assert stats["sentence_index"] == 0
    assert stats["char_start"] == 0
    assert stats["char_end"] == len(answer)

    agentic: list = []
    mca: list = []
    monkeypatch.setattr(dcs, "emit_agentic_event",
                        lambda name, **kw: agentic.append((name, kw)))
    monkeypatch.setattr(dcs._mca_events, "emit_mca_event",
                        lambda name, **kw: mca.append((name, kw)))
    _service()._emit_evidence_egress_event(CHAT, "run-loc", stats)

    assert agentic, "событие EVIDENCE_EGRESS_CHECK не отправлено"
    fields = dict(agentic[0][1])
    assert fields["observed"] == 1
    assert fields["sentence_index"] == 0
    assert fields["char_start"] == 0
    assert fields["char_end"] == len(answer)
    assert mca, "MCA-событие не отправлено"
    usage = dict(mca[0][1]["usage_json"])
    assert usage["sentence_index"] == 0 and usage["char_start"] == 0
    assert usage["char_end"] == len(answer)


# ── Волна 3: reuse подключён к реальному пути Direct (§1.6/§3.2/§3.4/§4.3) ──


async def _reuse_turn(svc, plan, *, run_id: str = "run-w3"):
    """Один ход preflight'а на реальном шве сервиса (без сети/LLM)."""
    return await svc._evidence_preflight(
        CHAT, run_id, query="что нового в deepseek v4.1 flash",
        reply_text="", l1_plan=plan, response_plan=None)


def _seed_reuse(claim, *, snippet="deepseek v4.1 flash: релиз 1 октября",
                delivered: int = 120):
    source_reuse.store(claim, url="https://a.example/v41", source_id="s41",
                       snippet=snippet, read_level="selected")
    assert source_reuse.record_delivery(claim, delivered) is True


class _NetSearchSpy:
    """Сетевой поиск — РЕАЛЬНАЯ граница сети: любой вызов ломает reuse-ход."""

    def __init__(self):
        self.calls: list = []

    async def search(self, query, **kw):
        self.calls.append((query, kw))
        return "СЕТЬ: на reuse-ходе вызовов быть не должно"


class _NetExtractorSpy:
    """Извлечение статьи — вторая сетевая граница того же класса."""

    def __init__(self):
        self.calls: list = []

    async def extract(self, url, **kw):
        self.calls.append((url, kw))
        return "СЕТЬ: извлечение страницы на reuse-ходе невозможно"


class _HistoryMemory:
    """Память чата: FTS-выборка для `get_recent_history` (путь B)."""

    def __init__(self, rows):
        self.rows = list(rows)
        self.long_term_calls: list = []

    async def search_long_term(self, chat_id, words, limit=50):
        self.long_term_calls.append((chat_id, tuple(words), limit))
        return list(self.rows)


def _history_row(text: str, *, ts=None, user_id=10, author="Вася"):
    return {"user_id": user_id, "author_name": author, "text": text,
            "timestamp": int(ts if ts is not None else time.time()),
            "media_type": "text", "reply_to_message_id": None}


def _spy_router(router):
    """Обёртка dispatch реального роутера: вызванные tools."""
    called: list = []
    original = router.dispatch

    async def _dispatch(name, arguments, ctx):
        called.append(name)
        return await original(name, arguments, ctx)

    router.dispatch = _dispatch
    return called


@pytest.mark.asyncio
async def test_wave3_direct_reuse_two_turns_second_is_network_free(monkeypatch):
    """Сценарий 30 на живом шве: 2-й ход того же claim — reuse, 0 сети.

    Review-fix 5 (reviewer): прежняя проверка «`router.dispatched` пуст» была
    тавтологией — тест не доходил до tool-фазы. Теперь ход доводится до неё:
    реальный `ToolRouter`, а сеть считается НА ГРАНИЦЕ сети (агрегатор и
    extractor). На reuse-ходе обязаны быть нули по обоим счётчикам.
    """
    search = _NetSearchSpy()
    extractor = _NetExtractorSpy()
    memory = _HistoryMemory([_history_row("обсуждали релиз 1017")])
    router = ToolRouter(ToolDeps(search=search, memory=memory,
                                 extractor=extractor))
    svc = _service(router)
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    plan = _reuse_plan("4.1")
    claim = ep.classify_claims(plan)[0]

    first = await _reuse_turn(svc, plan, run_id="run-w3a")
    assert first.required, "первый ход обязан проверить claim"

    _seed_reuse(claim)
    second = await _reuse_turn(svc, plan, run_id="run-w3b")
    assert not second.required
    assert second.skip_reason is ep.EvidenceSkipReason.QUALIFIED_VERIFIED_REUSE

    pack = svc._evidence_reuse_pack(second, l1_plan=plan,
                                     response_plan=None, chat_id=CHAT,
                                     capacity_chars=4000)
    assert pack is not None
    assert "deepseek v4.1 flash" in pack.text
    assert "reuse: " in pack.text
    assert any(src.delivered_chars > 0 for src in pack.sources)

    called = _spy_router(router)
    ctx = ToolContext(CHAT, "что нового в deepseek v4.1 flash")
    ctx.claim_keys = list(second.claims)
    ctx.evidence_budget_chars = 4000
    schemas, _rejected = await svc._l1_tool_subset(
        CHAT, "run-w3b", False, False, plan, decision=second)
    names = {t["function"]["name"] for t in schemas}
    assert "execute_web_search" not in names
    assert "fetch_article" not in names
    await svc._l1_tool_phase(
        None, ctx, query=ctx.query, lore_enabled=False, image_enabled=False,
        temperature=0.5, chat_id=CHAT, correlation_id="run-w3b",
        l1_plan=plan, response_plan=None, fallback_meta={}, time_line="",
        tool_schemas=schemas, required_caps=())
    # Сеть: ни одного вызова на обеих реальных границах.
    assert search.calls == []
    assert extractor.calls == []
    assert not (set(called) & {"execute_web_search", "fetch_article"})

    before = source_reuse.stats()["delivered"]
    svc._record_evidence_delivery(second, pack, chat_id=CHAT)
    assert source_reuse.stats()["delivered"] > before


@pytest.mark.asyncio
async def test_wave3_reuse_turn_still_runs_nonnetwork_tools(monkeypatch):
    """Review-fix 5 (BLOCKER-1): reuse отменяет СЕТЬ, а не tool-фазу.

    Сценарий владельца: «правда ли X, и что мы про это говорили». Claim X уже
    прочитан и доставлен (reuse), но план просит и историю чата. Раньше ход
    ставил `raw = None` — история не исполнялась, и Writer выдумывал разговор.
    Здесь тот же порядок шагов, что в `_handle_turn`: preflight → claim-keys и
    бюджет в `ToolContext` → subset схем → tool-фаза → пакет.
    """
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    search = _NetSearchSpy()
    extractor = _NetExtractorSpy()
    memory = _HistoryMemory([_history_row("говорили про deepseek v4.1 flash")])
    router = ToolRouter(ToolDeps(search=search, memory=memory,
                                 extractor=extractor))
    svc = _service(router)
    plan = _plan(response_act="answer",
                 capabilities_needed=["web_search", "chat_history"],
                 external_claims=[{"entity": "deepseek v4.1 flash",
                                   "relation": "version", "version": "4.1"}])
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)

    decision = await svc._evidence_preflight(
        CHAT, "run-w3f",
        query="что нового в deepseek v4.1 flash и что мы про это говорили",
        reply_text="", l1_plan=plan, response_plan=None)
    assert decision.skip_reason is \
        ep.EvidenceSkipReason.QUALIFIED_VERIFIED_REUSE

    ctx = ToolContext(
        CHAT, "что нового в deepseek v4.1 flash и что мы про это говорили")
    # Те же два присваивания, что в _handle_turn ДО tool-фазы.
    ctx.claim_keys = list(decision.claims)
    ctx.evidence_budget_chars = 4000
    reuse_pack = svc._evidence_reuse_pack(
        decision, l1_plan=plan, response_plan=None, chat_id=CHAT,
        capacity_chars=ctx.evidence_budget_chars)
    assert reuse_pack is not None

    called = _spy_router(router)
    schemas, _rejected = await svc._l1_tool_subset(
        CHAT, "run-w3f", False, False, plan, decision=decision)
    raw = await svc._l1_tool_phase(
        None, ctx, query=ctx.query, lore_enabled=False, image_enabled=False,
        temperature=0.5, chat_id=CHAT, correlation_id="run-w3f",
        l1_plan=plan, response_plan=None, fallback_meta={}, time_line="",
        tool_schemas=schemas,
        required_caps=tuple(decision.required_caps or ()))

    # Не-сетевой инструмент РЕАЛЬНО исполнен (это и было сломано).
    assert "get_recent_history" in called
    assert isinstance(raw, dx.ToolLoopResult)
    assert memory.long_term_calls, "история чата обязана быть прочитана"
    # Сеть — ноль на обеих реальных границах.
    assert search.calls == []
    assert extractor.calls == []
    assert not (set(called) & {"execute_web_search", "fetch_article"})

    pack = dx.build_evidence_pack(
        raw, None, capacity_chars=4000,
        prepend_sources=list(reuse_pack.sources))
    tools_in_pack = [src.tool for src in pack.sources]
    assert "get_recent_history" in tools_in_pack
    assert "reuse: " in pack.text, "внешняя выдержка обязана остаться в пакете"
    assert "говорили про deepseek v4.1 flash" in pack.text

    # Доставка засчитывается по внешнему источнику; история чата — не proof.
    before = source_reuse.stats()["delivered"]
    svc._record_evidence_delivery(decision, pack, chat_id=CHAT)
    assert source_reuse.stats()["delivered"] > before


def test_wave3_chat_history_is_not_proof_for_external_claim():
    """Review-fix 5: пересказ чата не продлевает «проверенность» claim'а.

    Пакет merge'ит reuse-выдержку и историю чата. Если зачёт считать по любому
    источнику, фраза «мы говорили про deepseek v4.1 flash» (та же сущность и
    версия) подтверждала бы внешний факт без источника — reuse жил бы вечно.
    """
    plan = _reuse_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    external = dx.EvidenceSource(
        tool="fetch_article", status="ok",
        content="deepseek v4.1 flash: релиз 1 октября", delivered_chars=40)
    history = dx.EvidenceSource(
        tool="get_recent_history", status="ok",
        content="Вася: говорили про deepseek v4.1 flash вчера",
        delivered_chars=50)
    pack = dx.EvidencePack(sources=[external, history])
    assert dx.delivered_chars_by_claim(pack, [claim]) == {claim.key(): 40}
    # Только история без внешнего источника — вообще никакого зачёта.
    assert dx.delivered_chars_by_claim(
        dx.EvidencePack(sources=[history]), [claim]) == {}


def test_wave3_delivered_chars_no_false_credit_on_version_prefix():
    """Review-fix 5 (reviewer п.10): «4.1» не подтверждается «4.10».

    Подстрочный матч засчитывал доставку по чужой версии/дате (4.1 ← 4.10,
    «1 октября» ← «11 октября») — это ложный verified_reuse. Каждый кейс ниже
    на прежнем коде давал зачёт (наблюдено на мутации), на новом — пусто.
    """
    version_claim = ep.ClaimKey(entity="deepseek flash", relation="version",
                                version="4.1")
    pack_410 = dx.EvidencePack(sources=[dx.EvidenceSource(
        tool="fetch_article", status="ok",
        content="deepseek flash 4.10: релиз 11 октября", delivered_chars=40)])
    assert dx.delivered_chars_by_claim(pack_410, [version_claim]) == {}

    metric_claim = ep.ClaimKey(entity="rtx 5090", relation="spec",
                               metric="32 гб")
    pack_50900 = dx.EvidencePack(sources=[dx.EvidenceSource(
        tool="fetch_article", status="ok",
        content="rtx 50900: 132 гб памяти", delivered_chars=40)])
    assert dx.delivered_chars_by_claim(pack_50900, [metric_claim]) == {}

    dated = ep.classify_claims(_plan(external_claims=[{
        "entity": "deepseek v4.1 flash", "relation": "event",
        "date": "1 октября"}]))
    pack_11 = dx.EvidencePack(sources=[dx.EvidenceSource(
        tool="fetch_article", status="ok",
        content="deepseek v4.1 flash: релиз 11 октября", delivered_chars=40)])
    assert dx.delivered_chars_by_claim(pack_11, dated) == {}
    # Своя версия/дата по-прежнему засчитываются (проверка не стала слепой).
    pack_ok = dx.EvidencePack(sources=[dx.EvidenceSource(
        tool="fetch_article", status="ok",
        content="deepseek v4.1 flash: релиз 1 октября", delivered_chars=40)])
    assert dx.delivered_chars_by_claim(pack_ok, dated) == {dated[0].key(): 40}
    pack_v41 = dx.EvidencePack(sources=[dx.EvidenceSource(
        tool="fetch_article", status="ok",
        content="deepseek flash 4.1 вышел", delivered_chars=40)])
    assert dx.delivered_chars_by_claim(pack_v41, [version_claim]) == {
        version_claim.key(): 40}


@pytest.mark.asyncio
async def test_wave3_initiative_reuse_still_runs_nonnetwork_tools(monkeypatch):
    """Review-fix 5: инициатива — не отдельный контур (та же семантика).

    На reuse-ходе инициативный Writer тоже обязан получить историю чата, а не
    только кешированную выдержку; сеть при этом не вызывается.
    """
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    search = _NetSearchSpy()
    extractor = _NetExtractorSpy()
    memory = _HistoryMemory([_history_row("говорили про deepseek v4.1 flash")])
    router = ToolRouter(ToolDeps(search=search, memory=memory,
                                 extractor=extractor))
    svc, writer_calls = _init_service(router, monkeypatch)
    plan = _plan(response_act="answer",
                 capabilities_needed=["web_search", "chat_history"],
                 external_claims=[{"entity": "deepseek v4.1 flash",
                                   "relation": "version", "version": "4.1"}])
    _seed_reuse(ep.classify_claims(plan)[0])

    called = _spy_router(router)
    text = await svc.generate_initiative_reply(
        CHAT, {"goal": "напомнить про deepseek v4.1 flash"},
        l1_plan=plan, correlation_id="run-w3i")
    assert text
    assert "get_recent_history" in called
    assert "reuse: " in writer_calls[0]["evidence"]
    assert "говорили про deepseek v4.1 flash" in writer_calls[0]["evidence"]
    assert search.calls == []
    assert extractor.calls == []
    assert not (set(called) & {"execute_web_search", "fetch_article"})


@pytest.mark.parametrize("query", [
    "правда ли, что deepseek v4.1 flash вышел",
    "проверь факт: deepseek v4.1 flash вышел",
    "это правда?",
    "проверь это",
    "фактчек: deepseek v4.1 flash вышел",
])
@pytest.mark.asyncio
async def test_wave3_explicit_factcheck_phrases_cancel_reuse(monkeypatch,
                                                             query):
    """Review-fix 5 (BLOCKER-2): явная перепроверка отменяет reuse.

    Сигнал берётся из СУЩЕСТВУЮЩЕГО детектора `detect_action_intent`
    (`INTENT_FACT_CHECK`), а не из нового словаря фраз (§1.3). На свежей
    доставленной записи preflight обязан дать required=True, не дать пакета и
    удалить запись (bypass), иначе источник не перечитывается.
    """
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    svc = _service(_Router())
    plan = _reuse_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)
    assert claim.key() in dcs._evidence_reuse_claims(plan, chat_id=CHAT)

    decision = await svc._evidence_preflight(
        CHAT, "run-w3x", query=query, reply_text="", l1_plan=plan,
        response_plan=None)
    assert decision.required is True, query
    assert decision.skip_reason is None, query
    assert decision.note == "explicit_verify", query
    assert "web_search" in decision.required_caps, query
    assert svc._evidence_reuse_pack(
        decision, l1_plan=plan, response_plan=None, chat_id=CHAT) is None
    # bypass реально удалил запись: следующий ход тоже не переиспользует.
    assert claim.key() not in dcs._evidence_reuse_claims(plan, chat_id=CHAT)


@pytest.mark.asyncio
async def test_wave3_changed_version_still_does_new_fetch(monkeypatch):
    """Сценарий 31 на живом шве: 4.2 не переиспользует источник про 4.1."""
    svc = _service(_Router())
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    old_plan = _reuse_plan("4.1")
    _seed_reuse(ep.classify_claims(old_plan)[0])
    decision = await _reuse_turn(svc, _reuse_plan("4.2"), run_id="run-w3c")
    assert decision.required
    assert decision.skip_reason is None
    assert svc._evidence_reuse_pack(decision, l1_plan=_reuse_plan("4.2"),
                                    response_plan=None, chat_id=CHAT) is None


def test_wave3_reuse_requires_delivered_excerpt():
    """§3.4: `source_fetched ≠ verified_reuse` — без доставки reuse не зачёт."""
    plan = _reuse_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    source_reuse.store(claim, url="https://a.example/v41", source_id="s41",
                       snippet="deepseek v4.1 flash", read_level="selected")
    assert dcs._evidence_reuse_claims(plan, chat_id=CHAT) == frozenset()
    source_reuse.record_delivery(claim, 200)
    assert claim.key() in dcs._evidence_reuse_claims(plan, chat_id=CHAT)


def test_wave3_explicit_recheck_bypasses_reuse():
    """§3.3: «проверь заново» → bypass, даже при свежей записи."""
    plan = _reuse_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)
    assert claim.key() in dcs._evidence_reuse_claims(plan, chat_id=CHAT)
    assert dcs._evidence_reuse_claims(plan, chat_id=CHAT, bypass=True) \
        == frozenset()


def test_wave3_reuse_turn_has_no_raw_none_shortcut_in_handle_turn():
    """Review-fix 5 (BLOCKER-1) как инвариант кода хода, а не только теста.

    Динамический тест ходит по тому же порядку шагов, но `_handle_turn`
    (~2000 строк с БД/Telegram/LLM) целиком не исполняется ни одним тестом.
    Здесь фиксируется именно место дефекта: в `_handle_turn` не должно быть
    `raw = None` и вызов `_l1_tool_phase` не должен стоять под условием
    «reuse-пакет найден» — иначе история чата снова перестанет исполняться.
    """
    tree = ast.parse(pathlib.Path(
        dcs.__file__).read_text(encoding="utf-8"))
    target = next(node for node in ast.walk(tree)
                  if isinstance(node, ast.AsyncFunctionDef)
                  and node.name == "_handle_turn")
    for node in ast.walk(target):
        if isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if "raw" in names:
                assert not (isinstance(node.value, ast.Constant)
                            and node.value.value is None), \
                    "raw = None снова отключает tool-фазу на reuse-ходе"
    guarded = []
    for node in ast.walk(target):
        if not isinstance(node, ast.If):
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call) and isinstance(sub.func,
                                                       ast.Attribute) \
                    and sub.func.attr == "_l1_tool_phase":
                guarded.append(node)
    assert guarded, "_l1_tool_phase обязан вызываться в _handle_turn"
    for node in guarded:
        cond = ast.dump(node.test)
        assert "_ev_reuse_pack" not in cond, \
            "tool-фаза не должна зависеть от reuse-пакета"


def test_wave3_direct_sets_claim_keys_and_budget_before_tools():
    """§1.6/§4.3: claim-key и per-call бюджет уезжают в ToolContext ДО tools.

    Структурный инвариант (AST): присваивания `claim_keys` /
    `evidence_budget_chars` стоят в `_handle_direct` раньше вызова
    `_l1_tool_phase` — иначе reuse и окно инструментов на живом пути мертвы."""
    tree = ast.parse(pathlib.Path(
        dcs.__file__).read_text(encoding="utf-8"))
    target = None
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "_handle_turn":
            target = node
            break
    assert target is not None
    lines: dict[str, int] = {}
    tool_phase_line = None
    for node in ast.walk(target):
        if isinstance(node, ast.Assign):
            for sub in node.targets:
                if isinstance(sub, ast.Attribute) and sub.attr in (
                        "claim_keys", "evidence_budget_chars"):
                    lines[sub.attr] = node.lineno
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "_l1_tool_phase":
            tool_phase_line = node.lineno if tool_phase_line is None \
                else min(tool_phase_line, node.lineno)
    assert tool_phase_line is not None
    assert lines.get("claim_keys", 10 ** 9) < tool_phase_line
    assert lines.get("evidence_budget_chars", 10 ** 9) < tool_phase_line


def test_wave3_call_budget_matches_pack_formula(monkeypatch):
    """§4.3/§4.2: per-call бюджет РАВЕН бюджету пакета Writer'а (C4).

    Проверяется равенство с формулой, а не «больше нуля»: тот же измеритель,
    тот же план-блок, ровно один резерв вывода. Иначе окно инструментов и
    пакет Writer'а живут в двух разных бюджетах."""
    svc = _service()
    plan = _reuse_plan("4.1")
    kwargs = dict(l1_plan=plan, l1_meta={},
                  fallback_meta={"l2_input_budget": 6000},
                  system_base="system", time_line="12:00",
                  user_blocks=["q"], lessons="", speech="", character="")
    budget = svc._evidence_call_budget_chars(**kwargs)

    plan_block = l1.build_l2_plan_block(
        plan, clarification=False, low_confidence=False,
        include_analysis=l1.analysis_directive_needed(plan, modes_on=True),
        include_delta=l1.delta_instruction_needed(plan), modes_on=True,
        social_hint="")
    others = dx.measure_nonevidence_chars(
        system_base="system", plan_block=plan_block, time_line="12:00",
        user_blocks=["q"], lessons="", speech="", character="")
    expected = dx.l2_evidence_budget_chars(6000, other_chars=others)
    assert budget == expected
    # SXR-C3-02: весь остаток реального бюджета (40%-потолок удалён);
    # floor 300 — защитный минимум, не потолок.
    assert dx.l2_evidence_budget_chars(6000, other_chars=0) == 24000
    assert dx.l2_evidence_budget_chars(6000, other_chars=10 ** 6) == 300
    # Без бюджета композера (None) — 0 → инструмент берёт реальное окно.
    assert svc._evidence_call_budget_chars(
        l1_plan=plan, l1_meta={}, fallback_meta={}) == 0


def test_wave3_delivered_chars_by_claim_are_per_claim():
    """§3.4: доставка считается по claim'у, а не «пакет целиком»."""
    pack = dx.EvidencePack(sources=[
        dx.EvidenceSource(tool="fetch_article", status="ok",
                          content="deepseek v4.1 flash: релиз 1 октября",
                          delivered_chars=40)])
    claims = ep.classify_claims(_reuse_plan("4.1"))
    other = ep.classify_claims(_reuse_plan("4.2"))
    assert dx.delivered_chars_by_claim(pack, claims) == {claims[0].key(): 40}
    assert dx.delivered_chars_by_claim(pack, other) == {}


# ── Волна 5: канон промптов (§5 контракта) ──────────────────────────────────


def _prompt_text(prompt_id: str) -> str:
    from services import chat_prompts as cp
    return {"prompts.direct_l1_planner_system_prompt":
            cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT,
            "prompts.direct_chat_verbalizer_system_prompt":
            cp.DIRECT_VERBALIZER_SYSTEM_PROMPT,
            "prompts.direct_chat_system_prompt": cp.CHAT_SYSTEM_PROMPT,
            }[prompt_id]


def test_wave5_l1_planner_informs_model_about_external_claims():
    """§5: планер узнаёт optional-поле и что проверку решает runtime.

    Без этого optional-поле парсилось, но почти не заполнялось, и claim-key
    оставался пустым (reuse/адресный запрос не работали)."""
    text = _prompt_text("prompts.direct_l1_planner_system_prompt")
    assert '"external_claims": []' in text
    assert "ВНЕШНИЕ УТВЕРЖДЕНИЯ" in text
    assert "исполняет runtime независимо от твоего мнения" in text
    assert "не отменяют" in text
    # Правила/контракты владельца не переписаны.
    assert "capabilities_needed перечисляй только из доступных" in text
    # Проверяется сам блок внешних утверждений, а не хвост канона: после него
    # добавлены другие семантические секции (P10/P06 corrective).
    from services import chat_prompts as cp
    section = cp._DIRECT_L1_EXTERNAL_CLAIMS_EVR1
    assert "«" not in section and "»" not in section
    assert "—" not in section


def test_wave5_writer_has_factual_discipline():
    """§5: Writer — единственный источник неподтверждённых добавок."""
    text = _prompt_text("prompts.direct_chat_verbalizer_system_prompt")
    assert "ДОСТАВЛЕННЫЕ ДОКАЗАТЕЛЬСТВА" in text
    for anchor in ("не добавляй проверяемых фактов",
                   "если проверки не было",
                   "Отсутствие результата не означает",
                   "Не превращай короткую реплику"):
        assert anchor in text, anchor
    assert "Ты превращаешь подготовленный контекст" in text


def test_wave5_tool_phase_says_runtime_decides_not_tool_availability():
    """§5: одна фраза — иначе «когда он доступен» читается как обход policy."""
    text = _prompt_text("prompts.direct_chat_system_prompt")
    assert "Обязательность внешней проверки решает runtime" in text
    assert "ПОИСК И НЕПОДТВЕРЖДЁННЫЕ ХАРАКТЕРИСТИКИ" in text
    assert text.count("Обязательность внешней проверки решает runtime") == 1


def test_wave5_background_prompts_have_no_search_directive():
    """§5: фоновая стадия не получает обязательный поиск (не менялась)."""
    from services import dream_prompts, dossier_prompts, summary_prompts
    for module in (summary_prompts, dream_prompts, dossier_prompts):
        for name in dir(module):
            if not name.isupper():
                continue
            value = getattr(module, name)
            if not isinstance(value, str) or len(value) < 40:
                continue
            low = value.lower()
            for needle in ("execute_web_search", "web_search", "погугли",
                           "гугли в интернете"):
                assert needle not in low, (module.__name__, name, needle)


# ── Волна 6: ФОРМА явной проверки + поле плана recheck (решение Architect «г») ─


async def _query_turn(svc, plan, query, *, run_id="run-w6",
                      reply_text="", initiative=False):
    """Один ход preflight'а с произвольной репликой (сеть/LLM не нужны)."""
    return await svc._evidence_preflight(
        CHAT, run_id, query=query, reply_text=reply_text, l1_plan=plan,
        response_plan=None, initiative=initiative)


def _recheck_plan(version="4.1", **over) -> l1.L1Plan:
    """Тот же claim, что `_reuse_plan`, + optional-поле плана `recheck`."""
    data = {"external_claims": [{"entity": "deepseek v4.1 flash",
                                "relation": "version", "version": version}],
            "recheck": True}
    data.update(over)
    return _plan(**data)


def _net_router():
    """Реальные границы сети: агрегатор поиска и extractor статьи."""
    search = _NetSearchSpy()
    extractor = _NetExtractorSpy()
    router = ToolRouter(ToolDeps(search=search, memory=_HistoryMemory([]),
                                 extractor=extractor))
    return router, search, extractor


@pytest.mark.parametrize("query", [
    "вот это правда круто",
    "спасибо, всё правда, как ты и сказал",
    "неправда ли, сегодня отличная погода?",
    'он сказал "правда ли это", и мы посмеялись',
    "это правда было смешно, кстати",
])
@pytest.mark.asyncio
async def test_wave6_conversational_phrase_does_not_force_network(monkeypatch,
                                                                 query):
    """Review §9.5 (BLOCKER): обычная речь не запускает сетевую проверку.

    Тот же набор маркеров, но без ФОРМЫ запроса: `explicit.any` ложно,
    решение политики — «проверка не требуется», и на РЕАЛЬНЫХ границах сети
    (агрегатор + extractor) ноль вызовов. Тест ловит возврат подстрочного
    матча: тогда ход объявил бы `execute_web_search` и пошёл в сеть.
    """
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    router, search, extractor = _net_router()
    svc = _service(router)
    plan = _plan(response_act="banter")       # разговор: внешнего claim нет
    assert dcs._evidence_explicit_request(query).any is False

    decision = await _query_turn(svc, plan, query, run_id="run-w6n")
    assert decision.required is False
    assert decision.note != "explicit_verify"

    schemas, _rejected = await svc._l1_tool_subset(
        CHAT, "run-w6n", False, False, plan, decision=decision)
    names = {t["function"]["name"] for t in schemas}
    assert "execute_web_search" not in names
    assert "fetch_article" not in names
    await svc._l1_tool_phase(
        None, _ctx(query), query=query, lore_enabled=False, image_enabled=False,
        temperature=0.5, chat_id=CHAT, correlation_id="run-w6n", l1_plan=plan,
        response_plan=None, fallback_meta={}, time_line="",
        tool_schemas=schemas, required_caps=())
    assert search.calls == []
    assert extractor.calls == []


@pytest.mark.parametrize("query", [
    "спасибо, всё правда, как ты и сказал",
    "вот это правда круто",
    "неправда ли, сегодня отличная погода?",
])
@pytest.mark.asyncio
async def test_wave6_conversational_phrase_keeps_reuse(monkeypatch, query):
    """Сценарий 30: повторная разговорная реплика — reuse, а не сеть.

    «Повторная реплика о том же проверенном claim ... без нового сетевого
    вызова» (ER-29/ER-S30) ломалась именно на таких фразах: сигнал считался
    явной проверкой, запись удалялась (bypass) и шёл поиск.
    """
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    router, search, extractor = _net_router()
    svc = _service(router)
    plan = _reuse_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)

    decision = await _query_turn(svc, plan, query, run_id="run-w6c")
    assert decision.required is False
    assert decision.skip_reason is ep.EvidenceSkipReason.QUALIFIED_VERIFIED_REUSE
    assert decision.note == "verified_reuse"
    pack = svc._evidence_reuse_pack(decision, l1_plan=plan,
                                    response_plan=None, chat_id=CHAT,
                                    capacity_chars=4000)
    assert pack is not None and "deepseek v4.1 flash" in pack.text
    # Запись НЕ удалена: переиспользование осталось возможным.
    assert claim.key() in dcs._evidence_reuse_claims(plan, chat_id=CHAT)

    schemas, _rejected = await svc._l1_tool_subset(
        CHAT, "run-w6c", False, False, plan, decision=decision)
    ctx = ToolContext(CHAT, query)
    ctx.claim_keys = list(decision.claims)
    ctx.evidence_budget_chars = 4000
    await svc._l1_tool_phase(
        None, ctx, query=query, lore_enabled=False, image_enabled=False,
        temperature=0.5, chat_id=CHAT, correlation_id="run-w6c", l1_plan=plan,
        response_plan=None, fallback_meta={}, time_line="",
        tool_schemas=schemas, required_caps=())
    assert search.calls == []
    assert extractor.calls == []


@pytest.mark.parametrize("query", [
    "бот, проверь факт: deepseek v4.1 flash вышел",
    "бот, это правда?",
    "бот, не врёт?",
    "проверь его слова",
    "скажи, правда ли, что deepseek v4.1 flash вышел",
])
@pytest.mark.asyncio
async def test_wave6_factcheck_request_forms_still_cancel_reuse(monkeypatch,
                                                                query):
    """Форма запроса сохранена: просьба по форме по-прежнему снимает reuse.

    Противоположная сторона анти-шторма: адресная/референтная форма
    («бот, …», «проверь его слова», «не врёт?») обязана остаться сигналом.
    """
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    svc = _service(_Router())
    plan = _reuse_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)

    decision = await _query_turn(svc, plan, query, run_id="run-w6f")
    assert decision.required is True, query
    assert decision.note == "explicit_verify", query
    assert "web_search" in decision.required_caps, query
    assert svc._evidence_reuse_pack(
        decision, l1_plan=plan, response_plan=None, chat_id=CHAT) is None
    assert claim.key() not in dcs._evidence_reuse_claims(plan, chat_id=CHAT)


def test_wave6_marker_sets_are_unchanged_and_partitioned():
    """§1.3: новых словарей нет — те же восемь маркеров, только по форме.

    Побайтовое равенство сторожевой константы + разбиение по форме без
    потерь: ни один маркер не выпал и не продублирован.
    """
    assert dc._FACTCHECK_MARKERS == (
        "фактчек", "факт-чек", "проверь факт", "проверить факт",
        "правда ли", "это правда", "проверь это", "fact check")
    assert dc._SEARCH_MARKERS == (
        "поищи", "поиск", "найди", "найти", "загугли", "погугли",
        "в интернете", "в сети", "search")
    request = set(dc._FACTCHECK_REQUEST_MARKERS)
    question = set(dc._FACTCHECK_QUESTION_START_MARKERS)
    statement = set(dc._FACTCHECK_STATEMENT_MARKERS)
    assert request | question | statement == set(dc._FACTCHECK_MARKERS)
    assert not (request & question) and not (request & statement)
    assert not (question & statement)


@pytest.mark.asyncio
async def test_wave6_plan_recheck_cancels_reuse(monkeypatch):
    """Решение Architect «г»: `recheck` плана — reuse снят, проверка есть."""
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    svc = _service(_Router())
    plan = _recheck_plan("4.1")
    assert plan.recheck is True
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)
    assert claim.key() in dcs._evidence_reuse_claims(plan, chat_id=CHAT)

    decision = await _reuse_turn(svc, plan, run_id="run-w6r")
    assert decision.required is True
    assert decision.skip_reason is None
    assert decision.note == "plan_recheck"
    assert "web_search" in decision.required_caps
    assert svc._evidence_reuse_pack(
        decision, l1_plan=plan, response_plan=None, chat_id=CHAT) is None
    assert claim.key() not in dcs._evidence_reuse_claims(plan, chat_id=CHAT)


@pytest.mark.parametrize("query", [
    "проверь заново, что нового в deepseek v4.1 flash",
    "обнови данные про deepseek v4.1 flash",
    "перепроверь: deepseek v4.1 flash вышел",
    "проверь ещё раз про deepseek v4.1 flash",
    "актуальна ли инфа про deepseek v4.1 flash",
    "свежие данные про deepseek v4.1 flash",
])
@pytest.mark.asyncio
async def test_wave6_recheck_field_covers_phrases_without_detector(monkeypatch,
                                                                  query):
    """Формулировки без существующего детектора закрыты ПОЛЕМ плана, не словарём.

    Тот же ход без `recheck` остаётся reuse (негатив в конце теста), с
    `recheck` — required=True и `plan_recheck`. Ни одна фраза не добавлена в
    маркеры: сигнал приходит из единственного L1-вызова.
    """
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    svc = _service(_Router())
    plan = _recheck_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)
    assert dcs._evidence_explicit_request(query).verify is False, query

    decision = await _query_turn(svc, plan, query, run_id="run-w6p")
    assert decision.required is True, query
    assert decision.note == "plan_recheck", query

    # Без поля плана та же фраза — reuse (запись снова свежая: ход с `recheck`
    # снял её по контракту, поэтому состояние восстанавливаем явно).
    _seed_reuse(claim)
    plain = await _query_turn(svc, _reuse_plan("4.1"), query, run_id="run-w6q")
    assert plain.required is False, query
    assert plain.skip_reason is \
        ep.EvidenceSkipReason.QUALIFIED_VERIFIED_REUSE, query


@pytest.mark.asyncio
async def test_wave6_recheck_keeps_evidence_tools_announced(monkeypatch):
    """`recheck` не отменяет проверку: инструменты обязаны быть анонсированы.

    Доказательство на tool-шве: `_l1_tool_subset` с решением политики реально
    отдаёт сетевые evidence-схемы (иначе «проверка требуется» без исполнителя).
    """
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    svc = _service(_Router())
    plan = _recheck_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)
    decision = await _reuse_turn(svc, plan, run_id="run-w6t")
    schemas, rejected = await svc._l1_tool_subset(
        CHAT, "run-w6t", False, False, plan, decision=decision)
    names = {t["function"]["name"] for t in schemas}
    assert "execute_web_search" in names
    assert ("web_search", dc.REASON_LOW_CONFIDENCE) not in rejected


@pytest.mark.asyncio
async def test_wave6_recheck_not_downgraded_by_confidence_or_mode(monkeypatch):
    """§1.2 п.2: уверенность/режим/пустые capabilities не снимают проверку."""
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    svc = _service(_Router())
    plan = _recheck_plan("4.1", confidence=0.0, execution_mode="none",
                         capabilities_needed=[], tool_policy="none")
    assert plan.confidence_bucket == "low"
    _seed_reuse(ep.classify_claims(plan)[0])
    decision = await _reuse_turn(svc, plan, run_id="run-w6d")
    assert decision.required is True
    assert decision.explicit_request is True
    assert decision.note == "plan_recheck"


@pytest.mark.asyncio
async def test_wave6_plain_question_still_reuses(monkeypatch):
    """Негатив анти-шторм: тот же ход БЕЗ `recheck` — обычный reuse."""
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    svc = _service(_Router())
    plan = _reuse_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)
    decision = await _reuse_turn(svc, plan, run_id="run-w6u")
    assert decision.required is False
    assert decision.note == "verified_reuse"
    assert claim.key() in dcs._evidence_reuse_claims(plan, chat_id=CHAT)


@pytest.mark.asyncio
async def test_wave6_joke_mentioning_check_does_not_refetch(monkeypatch):
    """Шутка со словом проверки не заставляет перечитывать источник."""
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    svc = _service(_Router())
    plan = _reuse_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)
    query = "проверь, как я тебя дразню, это было смешно"
    assert dcs._evidence_explicit_request(query).any is False
    decision = await _query_turn(svc, plan, query, run_id="run-w6j")
    assert decision.required is False
    assert decision.note != "plan_recheck"
    assert claim.key() in dcs._evidence_reuse_claims(plan, chat_id=CHAT)


def test_wave6_recheck_parse_is_strict_boolean():
    """Прецедент `needs_clarification`: только реальный `true` → True."""
    assert _plan(recheck=True).recheck is True
    for value in ("true", 1, None, [], {}, 0, False):
        assert _plan(recheck=value).recheck is False, value
    assert l1.L1Plan().recheck is False


@pytest.mark.asyncio
async def test_wave6_initiative_ignores_recheck(monkeypatch):
    """Инициативный ход (нет входящей реплики) не несёт просьбы человека."""
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    svc = _service(_Router())
    plan = _recheck_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)
    decision = await _query_turn(svc, plan, "что нового в deepseek v4.1 flash",
                                 run_id="run-w6i", initiative=True)
    assert decision.required is False
    assert decision.skip_reason is ep.EvidenceSkipReason.QUALIFIED_VERIFIED_REUSE


@pytest.mark.asyncio
async def test_wave6_pasted_url_forces_read_of_that_url(monkeypatch):
    """Решение Architect «г» §4: явная ссылка читается, а не подменяется.

    Запись под `https://a.example/v41` при присланной `https://b.example/other`
    не переиспользуется: ответ по другому адресу был бы подменой
    доказательства. `fetch_url` попадает в обязательные capabilities.
    """
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    svc = _service(_Router())
    plan = _reuse_plan("4.1")
    _seed_reuse(ep.classify_claims(plan)[0])
    query = "что нового в deepseek v4.1 flash https://b.example/other"
    decision = await _query_turn(svc, plan, query, run_id="run-w6v")
    assert decision.required is True
    assert "fetch_url" in decision.required_caps
    assert svc._evidence_reuse_pack(
        decision, l1_plan=plan, response_plan=None, chat_id=CHAT) is None


@pytest.mark.asyncio
async def test_wave6_pasted_url_same_as_record_reuses(monkeypatch):
    """Тот же адрес + свежо + доставлено → это буквально тот же документ."""
    monkeypatch.setattr(dcs, "_evidence_context", _permissive_context)
    svc = _service(_Router())
    plan = _reuse_plan("4.1")
    claim = ep.classify_claims(plan)[0]
    _seed_reuse(claim)          # url записи: https://a.example/v41
    query = "что нового в deepseek v4.1 flash https://a.example/v41"
    decision = await _query_turn(svc, plan, query, run_id="run-w6s")
    assert decision.required is False
    assert decision.skip_reason is ep.EvidenceSkipReason.QUALIFIED_VERIFIED_REUSE
    pack = svc._evidence_reuse_pack(decision, l1_plan=plan,
                                    response_plan=None, chat_id=CHAT,
                                    capacity_chars=4000)
    assert pack is not None and "deepseek v4.1 flash" in pack.text


def test_wave6_prompt_canon_has_recheck_field():
    """§5: планер узнаёт поле `recheck` и его границу (не отменяет проверку)."""
    text = _prompt_text("prompts.direct_l1_planner_system_prompt")
    assert '"recheck": false' in text
    assert "ПОВТОРНАЯ ПРОВЕРКА" in text
    assert "не отменяет обязательную проверку" in text
    assert "не заменяет external_claims" in text
    # Правила/контракты владельца не переписаны.
    assert "ВНЕШНИЕ УТВЕРЖДЕНИЯ" in text
    from services import chat_prompts as cp
    section = cp._DIRECT_L1_EXTERNAL_CLAIMS_EVR1
    assert "«" not in section and "»" not in section
    assert "—" not in section


def test_wave6_canon_revision_seal_and_rollback_target():
    """Ревизия EVR2/EVR3: метка/печать/откат сходятся.

    Цель отката активного канона — непосредственный прежний прод-канон:
    ASAP-FC-VOICE-01 / B откатывает EVR3 → EVR2 (прод 2.58.148,
    ``09f3d533d173``), прежняя ступень EVR2 → EVR1 (прод 2.58.147,
    sha12 eb496e938c49) остаётся в стеке; следующая — 2.58.146
    (``PREV_DIRECT_L1_PLANNER_EVR0``, 14743d288ea3).
    """
    from services import chat_prompts as cp
    from services import prompt_migrations as pm
    from services import prompt_registry as pr

    block = "direct.base.l1_planner"
    label, seal = pr.FACTORY_REVISION_SEALS[block]
    assert pr.FACTORY_REVISION_LABELS[block] == label
    # Метка ревизии P0GM (P0-GOAL-MEDIA, 25.11.2026): правило 7 «конечный
    # результат vs материал» + поле final_goal + абзацы цели/медиа; прежняя
    # метка l1-planner-memory-scope осталась в слепке EVR6.
    # P0T-REPLY-01 (28.11.2026): метка ревизии R4 — секция участия больше не
    # ограничена инициативой и называет источник цели «окно или сообщение
    # текущего хода»; прежняя метка l1-planner-final-goal — в слепке P0GM.
    # DIRECT-CHAT-SPEECH-01 (06.12.2026): метка — пересказ/время/предмет;
    # прежняя метка l1-planner-request-kind осталась в слепке SC15.
    assert label == "l1-planner-residual-limits-01"
    assert pr.sha12(pr.factory_text(block)) == seal
    assert pr.seal_integrity() == {}
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_EVR6) == "619290834387"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_P0GM) == "ce6931304b24"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_SC12) == "8e6536a6226d"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_SC13) == "6e4dab7eb3b5"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_SC14) == "1d3fac099fb2"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_SC15) == "9c0468a30fd4"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_SC17) == "cf262e9d6386"
    assert pr.sha12(cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) == "5c9dee8a084a"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_JUDGMENT_01) == "c94bc771c346"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_EVR5) == "2354a5cc57c4"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_EVR4) == "8d172f40241d"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_EVR3) == "ef61a9dd6798"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_EVR2) == "09f3d533d173"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_EVR1) == "eb496e938c49"
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_EVR0) == "14743d288ea3"
    steps = pm.PROMPT_MIGRATIONS["prompts.direct_l1_planner_system_prompt"]
    assert (cp.PREV_DIRECT_L1_PLANNER_EVR4,
            cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) in steps
    assert (cp.PREV_DIRECT_L1_PLANNER_EVR3,
            cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) in steps
    assert (cp.PREV_DIRECT_L1_PLANNER_EVR2,
            cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) in steps
    assert (cp.PREV_DIRECT_L1_PLANNER_EVR1,
            cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) in steps
    rollback = pm.ROLLBACK_MIGRATIONS[
        "prompts.direct_l1_planner_system_prompt"]
    assert (cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT,
            cp.PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01,
            cp.PREV_DIRECT_L1_PLANNER_SC19) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_SC19,
            cp.PREV_DIRECT_L1_PLANNER_SC18) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_SC18,
            cp.PREV_DIRECT_L1_PLANNER_SC17) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_SC17,
            cp.PREV_DIRECT_L1_PLANNER_SC16) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_SC15,
            cp.PREV_DIRECT_L1_PLANNER_SC14) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_SC14,
            cp.PREV_DIRECT_L1_PLANNER_SC13) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_SC13,
            cp.PREV_DIRECT_L1_PLANNER_SC12) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_SC12,
            cp.PREV_DIRECT_L1_PLANNER_SC0) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_SC0,
            cp.PREV_DIRECT_L1_PLANNER_P0GM) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_P0GM,
            cp.PREV_DIRECT_L1_PLANNER_EVR6) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_EVR6,
            cp.PREV_DIRECT_L1_PLANNER_EVR5) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_EVR5,
            cp.PREV_DIRECT_L1_PLANNER_EVR4) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_EVR4,
            cp.PREV_DIRECT_L1_PLANNER_EVR3) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_EVR3,
            cp.PREV_DIRECT_L1_PLANNER_EVR2) in rollback
    assert (cp.PREV_DIRECT_L1_PLANNER_EVR2,
            cp.PREV_DIRECT_L1_PLANNER_EVR1) in rollback


def test_wave6_canon_step_applies_only_to_prev_bytes_and_keeps_owner_edits():
    """Правка канона не перетирает ручную редакцию владельца.

    Механика EVOL-016: решение по МЕТКЕ. Новая метка → активация заводских
    байт (прежние байты остаются неизменяемой ревизией); та же метка → no-op,
    ручная правка владельца остаётся активной.
    """
    from services import prompt_registry as pr

    block = "direct.base.l1_planner"
    label, seal = pr.FACTORY_REVISION_SEALS[block]
    code_revision = pr.FACTORY_PREFIX + pr.sha12(label)
    factory_sha = pr.sha12(pr.factory_text(block))

    fresh = pr.activation_plan(
        code_label=label, sealed_sha=seal, text_sha12=factory_sha,
        applied_factory_revision="fac:000000000000", has_import=True)
    assert fresh.action == pr.PLAN_ACTIVATE

    owner_edited = pr.activation_plan(
        code_label=label, sealed_sha=seal, text_sha12=factory_sha,
        applied_factory_revision=code_revision, has_import=True)
    assert owner_edited.action == pr.PLAN_NOOP



