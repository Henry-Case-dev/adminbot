"""SELF-DIAG source-reader, next layer: evidence policy must not replace a
planned ``source_code``/``read_source_code`` capability with ``web_search``.

Production turn ``e295d6a1725a4d358b924d2ad192c26a`` (chat ``-1005778012842``,
2026-12-02 02:46:08–02:47:22 UTC):

* ``L1_PLAN capabilities=source_code tools=read_source_code`` (real LLM plan);
* 113 ms later ``EVIDENCE_POLICY_DECIDED`` with ``evidence_class=
  externally_factual``, ``source_kind=web``, ``required_caps=web_search``,
  ``note=factual_plan_act``;
* the only tool call was ``execute_web_search`` — ``read_source_code`` never
  ran (no ``TOOL_CALL_START``), and the Writer answered with a generic web
  stack instead of the bot's own code.

Root cause: ``evidence_policy._required_caps_for`` derived capabilities only
from ``ExplicitRequest``/claims/supplied sources and never consulted
``plan.capabilities_needed``. For a factual act it therefore returned
``("web_search",)`` and discarded the planned source read. Additionally
``direct_execution.derive_simple_steps`` had no ``source_code`` branch, so even
when the capability reached the tool phase it became an ``unsupported`` step.

These tests exercise real entrypoints (``evaluate_evidence_need``,
``DirectChatService._l1_tool_subset``, ``derive_simple_steps``,
``run_tool_phase``) and observable outcomes (required_caps, resolved schemas,
dispatched tools, mode/demote reason, Writer note). No network, DB or Telegram.
"""
from __future__ import annotations

import json

import pytest

from services import direct_capabilities as dc
from services import direct_chat_service as dcs
from services import direct_execution as dx
from services import direct_l1 as l1
from services import evidence_policy as ep
from services import tool_schemas
from services.direct_chat_service import DirectChatService

CHAT = -1009876543210


def _plan(**over):
    data = {"action": "reply", "confidence": 0.9, "response_act": "explanation"}
    data.update(over)
    return l1.normalize_l1_plan(data)


def _ctx(*, source_ready=True, web_ready=True):
    return ep.EvidenceContext(
        rbac_ok=True,
        network_allowed={"web_search": web_ready, "fetch_url": web_ready},
        capabilities={
            "source_read": (bool(source_ready), "" if source_ready
                            else ep.BLOCK_PROVIDER_UNCONFIGURED),
            "web_search": (bool(web_ready), ""),
            "fetch_url": (bool(web_ready), ""),
        },
        quota_ok={"web_search": bool(web_ready), "fetch_url": bool(web_ready)},
        ssrf_ok={"fetch_url": bool(web_ready)},
    )


def _decide(plan, *, ctx=None, explicit=None):
    return ep.evaluate_evidence_need(
        plan=plan, task_kind="explanation", explicit=explicit,
        supplied=ep.SuppliedSources(), runtime_state=ep.RuntimeState(),
        context=ctx if ctx is not None else _ctx())


def _announced():
    names = tuple(t["function"]["name"] for t in
                  tool_schemas.active_tools(False, False))
    assert "read_source_code" in names, "source reader must be enabled"
    return names


def _names(schemas):
    return {s["function"]["name"] for s in schemas
            if isinstance(s, dict) and s.get("function")}


class _Router:
    def __init__(self):
        self.dispatched = []

    async def dispatch(self, name, arguments, ctx):
        self.dispatched.append({"tool": name,
                                "arguments": dict(arguments or {})})
        if name == "read_source_code":
            return json.dumps({"status": "ok", "verified": True,
                               "repo": "adminbot",
                               "path": "services/tool_loop.py",
                               "snippet": "SOURCE_READ_OK",
                               "line_range": "1-2",
                               "verified_url": "repo://adminbot#L1"})
        return "external web snippet"


class _OrchLLM:
    """Free-form orchestrator; by default finishes without the source tool."""

    def __init__(self, decisions=None):
        self.decisions = list(decisions or [])
        self.calls = 0

    async def generate(self, messages, **kw):
        self.calls += 1
        item = self.decisions.pop(0) if self.decisions else {
            "action": "finish", "reason": "web_was_enough"}
        return json.dumps(item)


# ── 1. The exact live ordering: plan announces source, policy keeps it ───────

def test_planned_source_capability_is_not_replaced_by_web_search():
    """Plan ``source_code`` + factual act → required_caps source, not web."""
    decision = _decide(_plan(capabilities_needed=["source_code"]))
    assert decision.required is True
    assert decision.required_caps == ("source_code",)
    assert "web_search" not in decision.required_caps
    assert decision.source_kind == "source_code"
    # The event projection is what production journal shows.
    assert decision.event_fields()["required_caps"] == "source_code"


def test_read_source_tool_name_is_normalised_to_capability():
    """A plan that names the tool (``read_source_code``) still yields source."""
    decision = _decide(_plan(capabilities_needed=["read_source_code"]))
    assert decision.required_caps == (ep.CAPABILITY_SOURCE_CODE,)


@pytest.mark.asyncio
async def test_preflight_keeps_planned_source_through_context(monkeypatch):
    """Exact ordering step 2: preflight derives the class, then keeps source.

    ``_evidence_context`` is asked for the planned capability (canonicalised to
    the registry state) and the second pass keeps ``source_code`` instead of
    substituting ``web_search``; no LLM/network/DB is touched.
    """
    seen = {}

    async def fake_context(chat_id, required_caps=(), *, user_forbids=False):
        seen["caps"] = tuple(required_caps)
        return _ctx()

    monkeypatch.setattr(dcs, "_evidence_context", fake_context)
    service = DirectChatService.__new__(DirectChatService)
    service.llm = None

    decision = await service._evidence_preflight(
        CHAT, "run-pre", query="прочитай свой код и расскажи про стек",
        reply_text="", l1_plan=_plan(capabilities_needed=["source_code"]),
        response_plan=None, task_kind="explanation")

    # The preflight asked the registry for the planned source capability...
    assert seen.get("caps") == ("source_code",)
    # ...and the final decision still requires it, not a web search.
    assert decision.required_caps == ("source_code",)
    assert decision.source_kind == "source_code"


@pytest.mark.asyncio
async def test_planned_source_tool_actually_executes_in_tool_phase(monkeypatch):
    """Exact ordering: adaptive plan + required source → read_source_code runs.

    This is the production shape: the plan asked adaptive and a free-form
    orchestrator would ``finish`` after the web answer. The required source
    capability runs as a deterministic first step, so the source reader is
    really dispatched and no web search replaces it.
    """
    plan = _plan(capabilities_needed=["source_code"],
                 execution_mode="adaptive_tool_chain")
    decision = _decide(plan)
    assert decision.required_caps == ("source_code",)

    service = DirectChatService.__new__(DirectChatService)
    schemas, rejected = await service._l1_tool_subset(
        CHAT, "run-live", False, False, plan,
        decision=decision, announced=_announced())
    assert "read_source_code" in _names(schemas)
    assert rejected == ()

    router = _Router()
    orch = _OrchLLM()
    result = await dx.run_tool_phase(
        plan=plan, router=router, ctx=object(),
        query="прочитай свой исходный код и скажи, как ты отвечаешь",
        chat_id=CHAT, correlation_id="run-live", tool_schemas=schemas,
        llm=orch, required_caps=decision.required_caps,
        announced=_names(schemas))

    assert result.mode == dx.EXECUTION_ADAPTIVE
    assert result.demote_reason == ""
    assert [d["tool"] for d in router.dispatched] == ["read_source_code"]
    assert orch.calls == 0, "the source read must not depend on a model choice"
    # The step carries the question so the reader can locate the right code.
    assert router.dispatched[0]["arguments"]["operation"] == "read"


@pytest.mark.asyncio
async def test_diagnostic_adaptive_turn_still_gets_inspect_runtime():
    """No regression for chekap: source-first does not demote the adaptive chain.

    A diagnostic turn requires both ``source_code`` and ``deep_diagnostics``.
    The source read runs deterministically, while ``inspect_runtime`` remains
    available to the orchestrator (it is not dropped by a mode demotion).
    """
    plan = _plan(capabilities_needed=["source_code", "deep_diagnostics"],
                 execution_mode="adaptive_tool_chain",
                 diagnostic_research={"needed": True, "target": "self",
                                      "sources": ["runtime", "source_code"]})
    decision = _decide(plan)
    assert decision.required_caps == ("source_code",)

    service = DirectChatService.__new__(DirectChatService)
    schemas, rejected = await service._l1_tool_subset(
        CHAT, "run-chekap", False, False, plan,
        decision=decision, announced=_announced())
    assert {"read_source_code", "inspect_runtime"} <= _names(schemas)
    assert rejected == ()

    router = _Router()
    orch = _OrchLLM([
        {"action": "call_tool", "tool": "inspect_runtime",
         "arguments": {}, "reason": "runtime_state"},
        {"action": "finish", "reason": "done"},
    ])
    result = await dx.run_tool_phase(
        plan=plan, router=router, ctx=object(), query="чекап и исходники",
        chat_id=CHAT, correlation_id="run-chekap", tool_schemas=schemas,
        llm=orch, required_caps=("source_code", "deep_diagnostics"),
        announced=_names(schemas))

    assert result.mode == dx.EXECUTION_ADAPTIVE
    assert "read_source_code" in [d["tool"] for d in router.dispatched]
    assert "inspect_runtime" in [d["tool"] for d in router.dispatched]


# ── 2. If web search is additionally legitimate, source stays primary ────────

def test_policy_may_add_web_but_never_drops_planned_source():
    """Plan declares both → both required; source stays first."""
    decision = _decide(_plan(capabilities_needed=["source_code", "web_search"]))
    assert decision.required_caps == ("source_code", "web_search")
    assert decision.source_kind == "source_code"


@pytest.mark.asyncio
async def test_source_and_web_run_with_source_first():
    plan = _plan(capabilities_needed=["source_code", "web_search"],
                 execution_mode="adaptive_tool_chain")
    decision = _decide(plan)
    service = DirectChatService.__new__(DirectChatService)
    schemas, rejected = await service._l1_tool_subset(
        CHAT, "run-both", False, False, plan,
        decision=decision, announced=_announced())
    assert {"read_source_code", "execute_web_search"} <= _names(schemas)
    assert rejected == ()

    router = _Router()
    await dx.run_tool_phase(
        plan=plan, router=router, ctx=object(), query="как устроен твой ответ?",
        chat_id=CHAT, correlation_id="run-both", tool_schemas=schemas,
        llm=_OrchLLM(), required_caps=decision.required_caps,
        announced=_names(schemas))
    assert [d["tool"] for d in router.dispatched] == \
        ["read_source_code", "execute_web_search"]


# ── 3. Negative: source genuinely unavailable → honest, no web substitute ───

def test_unavailable_source_is_required_unmet_not_web_fallback():
    decision = _decide(_plan(capabilities_needed=["source_code"]),
                       ctx=_ctx(source_ready=False))
    assert decision.required is True
    assert decision.required_unmet is True
    # No capability is silently replaced by web_search.
    assert decision.required_caps == ()
    assert decision.source_kind == "source_code"

    note = DirectChatService._evidence_writer_note(
        DirectChatService.__new__(DirectChatService), decision, "")
    assert "внешняя проверка НЕ выполнена" in note
    assert "не утверждай, что проверил" in note


def test_unavailable_source_derivation_is_an_explicit_unsupported_step():
    plan = _plan(capabilities_needed=["source_code"])
    steps, limitations = dx.derive_simple_steps(
        plan, query="прочитай свой код", announced=set())
    # No web substitution and no silent drop: an honest machine entry.
    assert steps == []
    assert any("source_code" in line for line in limitations)
    unsupported = tuple(getattr(limitations, "unsupported", ()) or ())
    assert unsupported
    assert unsupported[0]["reason"] == "tool_absent"
    assert unsupported[0]["tool"] == "read_source_code"


# ── 4. Regression guards: no planned source keeps the old derivation ────────

def test_plan_without_source_keeps_existing_web_derivation():
    decision = _decide(_plan(response_act="answer"))
    assert decision.required_caps == ("web_search",)
    assert decision.source_kind == "web"
    steps, _ = dx.derive_simple_steps(
        _plan(response_act="answer"), query="что нового",
        announced={"execute_web_search"},
        required_caps=decision.required_caps)
    assert [s["tool"] for s in steps] == ["execute_web_search"]


def test_explicit_web_request_adds_web_alongside_planned_source():
    decision = _decide(_plan(capabilities_needed=["source_code"]),
                       explicit=ep.ExplicitRequest(verify=True))
    assert decision.required_caps == ("source_code", "web_search")


def test_canonical_capability_bridges_tool_and_registry_names():
    assert ep.canonical_capability("source_code") == ep.CAPABILITY_SOURCE_READ
    assert ep.canonical_capability("read_source_code") == \
        ep.CAPABILITY_SOURCE_READ
    assert ep.canonical_capability("web_search") == "web_search"
    assert ep.allowed("source_code", _ctx()) == (True, "")


@pytest.mark.asyncio
async def test_low_confidence_cannot_skip_required_source_capability(
        monkeypatch):
    """Required source uses the same name as the plan, so low confidence does
    not skip it (the previous mismatch would have skipped ``source_code``)."""
    emitted = []
    monkeypatch.setattr(
        dc, "emit_capability_rejected",
        lambda capability, reason, **kw: emitted.append((capability, reason)))

    plan = _plan(capabilities_needed=["source_code"], confidence=0.2)
    decision = _decide(plan)
    assert decision.required_caps == ("source_code",)

    service = DirectChatService.__new__(DirectChatService)
    schemas, rejected = await service._l1_tool_subset(
        CHAT, "run-low", False, False, plan,
        decision=decision, announced=_announced())
    assert "read_source_code" in _names(schemas)
    assert ("source_code", dc.REASON_LOW_CONFIDENCE) not in rejected
    assert all(reason != dc.REASON_LOW_CONFIDENCE for _cap, reason in rejected)


def test_planned_source_survives_verified_reuse():
    """A fresh claim-bound reuse must not skip a plan that chose to read code."""
    plan = _plan(capabilities_needed=["source_code"],
                 external_claims=[{"entity": "tool loop",
                                   "relation": "exists"}])
    claims = ep.classify_claims(plan)
    key = claims[0].key()
    supplied = ep.SuppliedSources(verified_reuse=frozenset({key}))
    decision = ep.evaluate_evidence_need(
        plan=plan, task_kind="explanation", supplied=supplied,
        runtime_state=ep.RuntimeState(reuse_enabled=True), context=_ctx())
    assert decision.required_caps == ("source_code",)
    assert decision.skip_reason is None
