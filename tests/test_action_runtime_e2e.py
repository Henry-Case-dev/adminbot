"""AR-C6 (ACTION-RUNTIME-COMPOSITION-01) — OBSERVABILITY + E2E CLOSURE.

Что доказывает этот файл (реальные entrypoints, не mock целевого поведения):

* COMP-07: голос → ``transcribe_video`` → внешняя проверка ``fact_check``,
  где ``claim`` связан из ФАКТИЧЕСКОГО текста расшифровки (bind C2), затем
  короткий ответ с evidence. Исполняет реальный ``chat_with_tools``.
* COMP-06: новая комбинация существующих примитивов
  (memory → search → fetch → fact_check) без scenario-handler: исполняет
  тот же executor, порядок/биндинги проверяются по реальным вызовам.
* COMP-24: native tool calls и fallback/structured-путь проходят ОДНУ
  валидацию/исполнитель: одинаковые вызовы/статусы, кривой JSON одинаково
  отвергается.
* COMP-08/COMP-25: архив (durable ``mca_media_assets``) → выбор → реальный
  ``edit_image`` (produce) → ровно одна отправка → durable receipt
  (``mca_bot_outputs``), после чего inspector read-model показывает
  artifact origin/kind/hash, delivery receipt и Telegram message id —
  без приватных байтов, промптов и полной истории.

Живой Telegram в «Тестовой» недоступен (MTProto/Web-сессия), поэтому здесь
детерминированный fixture-level E2E настоящего runtime; live-остаток
зафиксирован в evidence `action-runtime-composition-c6.md`.
"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import textwrap
import types
from pathlib import Path

import pytest

from services import action_runtime as ar
from services import agentic_events as ae
from services import capability_registry as caps
from services import execution_graph_source as egs
from services import hot_config as hot
from services import image_generation as ig
from services import telegram_send
from services import tool_result
from services.database import DatabaseService
from services.llm_client import LLMChatResult, LLMToolCall
from services.tool_loop import chat_with_tools
from services.tool_router import ToolContext
from web.api import analytics

CHAT = -1009876543210
PRODUCER = "stub"
VOICE_TEXT = "Земля вращается вокруг Солнца"
EVIDENCE_ID = "ev-c6-1"
EDIT_BYTES = b"\x89PNG\r\n\x1a\nAR-C6-EDITED-RESULT"
SENT_ID = 4321
RUN = "ar-c6-e2e-run"
PROMPT_SENTINEL = "СЕКРЕТНЫЙ-ПРОМПТ-AR-C6"


# ── контролируемый LLM (не мокает целевой executor) ───────────────────────


class FakeLLM:
    """``generate_chat`` отдаёт заданные ответы; запоминает kwargs/adapter."""

    def __init__(self, answers=None):
        self._answers = list(answers or [_text("готово")])
        self.chat_kwargs = []
        self.adapted_payloads = []

    async def generate_chat(self, messages, *, temperature=None, tools=None,
                            tool_choice="auto", chat_id=None,
                            fallback_payload_adapter=None, **kwargs):
        self.chat_kwargs.append(dict(kwargs))
        if fallback_payload_adapter is not None:
            adapted = fallback_payload_adapter(
                {"messages": copy.deepcopy(messages), "tools": tools})
            self.adapted_payloads.append(adapted)
        if not self._answers:
            raise AssertionError("не хватило запланированных ответов")
        return self._answers.pop(0)

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        return "plain"


def _text(text):
    return LLMChatResult(content=text, tool_calls=None, finish_reason="stop")


def _tools(*names):
    return [{"type": "function", "function": {"name": name}}
            for name in names]


class TypedRouter:
    """Реальный контракт dispatch: пишет вызовы, публикует typed outputs.

    ``signal`` — out-of-band ToolResult-сигнал (status/evidence/usage), как у
    реальных handlers; ``outputs`` — AR-C1 ``TypedOutputs`` шага.
    """

    def __init__(self):
        self.calls = []
        self.outputs = {}
        self.texts = {}
        self.signals = {}
        self.failures = set()

    def publish(self, step_id, outputs):
        self.outputs[step_id] = outputs
        return self

    def say(self, step_id, text):
        self.texts[step_id] = text
        return self

    def signal(self, step_id, payload):
        self.signals[step_id] = dict(payload)
        return self

    def fail(self, step_id):
        self.failures.add(step_id)
        return self

    async def dispatch(self, name, arguments, ctx):
        step_id = str(getattr(ctx, "current_plan_step", "") or "")
        self.calls.append({"step": step_id, "tool": name,
                           "arguments": copy.deepcopy(arguments)})
        if step_id in self.signals:
            tool_result.set_signal(ctx, dict(self.signals[step_id]))
        if step_id in self.outputs:
            ar.publish_outputs(ctx, step_id, self.outputs[step_id])
        if step_id in self.failures:
            return json.dumps({"status": "error", "error": "timeout"})
        return self.texts.get(step_id, f"ok:{step_id}")


def _ctx(**kwargs):
    return ToolContext(CHAT, "вопрос", **kwargs)


# ── реальные computed-функции web/app.js (без mock) ────────────────────────


def _extract_js_property(source: str, name: str) -> str:
    """Вырезать `name: function (...) { ... }` из app.js по балансу скобок."""
    marker = f"{name}: function ("
    start = source.find(marker)
    if start < 0:
        raise AssertionError(f"computed не найден: {name}")
    brace = source.find("{", start)
    depth = 0
    index = brace
    quote = ""
    escaped = False
    while index < len(source):
        char = source[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
        elif char in ("'", '"'):
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start:index + 1]
        index += 1
    raise AssertionError(f"незакрытая функция: {name}")


def _run_inspector_computed(payload: dict, tmp_path) -> dict:
    """Исполнить реальные computed `responsePlan*` из web/app.js в node."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node недоступен: inspector-computed не исполнить")
    source = Path("web/app.js").read_text(encoding="utf-8")
    names = ("responsePlan", "responseActionNodes", "responseGoalNode",
             "responseModelsNode", "responseDeliveryNode", "responsePlanNodes",
             "responsePlanComparison", "responsePlanSummary")
    defs = ",\n".join(_extract_js_property(source, name) for name in names)
    payload_path = tmp_path / "inspector_payload.json"
    payload_path.write_text(json.dumps(payload, ensure_ascii=False),
                            encoding="utf-8")
    script_path = tmp_path / "inspector_harness.js"
    script_path.write_text(textwrap.dedent("""
        const fs = require('fs');
        const payload = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
        const defs = { %s };
        const ctx = { responsePipeline: payload };
        Object.keys(defs).forEach(function (key) {
          Object.defineProperty(ctx, key, {
            get: function () { return defs[key].call(ctx); }
          });
        });
        console.log(JSON.stringify({
          goal: ctx.responseGoalNode,
          models: ctx.responseModelsNode,
          nodes: ctx.responsePlanNodes,
          comparison: ctx.responsePlanComparison,
          summary: ctx.responsePlanSummary
        }));
    """) % defs, encoding="utf-8")
    proc = subprocess.run([node, str(script_path), str(payload_path)],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_inspector_renders_models_providers_and_placeholder(tmp_path):
    egs.reset()
    run_id = "ar-c6-models"
    ae.emit_agentic_event(
        ae.L1_PLAN, run_id=run_id, action="tool", response_act="answer",
        extent="compact", model="l1-mini", provider="prov-a", source="l1")
    graph = egs.build_graph(
        run_id, egs.get_run(run_id),
        [{"step": "stage2", "model": "gpt-4o-mini", "provider": "prov-b",
          "tool_name": "", "module": "direct_chat"}])
    payload = {"planned": None, "actions": graph["actions"],
               "action_comparison": graph["action_comparison"],
               "goal": graph["goal"], "models": graph["models"],
               "delivery": graph["delivery"]}
    out = _run_inspector_computed(payload, tmp_path)
    goal = next(node for node in out["nodes"] if node["key"] == "goal")
    models = next(node for node in out["nodes"] if node["key"] == "models")
    assert goal["axes"]["model"] == "l1-mini"
    assert goal["axes"]["provider"] == "prov-a"
    assert "модель: l1-mini" in goal["expected"]
    assert "провайдер: prov-a" in goal["expected"]
    assert "gpt-4o-mini / prov-b" in models["expected"]
    assert models["axes"]["provider:stage2"] == "prov-b"

    # honest placeholder: provider не записан → «—», не выдуманное значение
    graph2 = egs.build_graph(
        "ar-c6-models-empty", {},
        [{"step": "stage2", "model": "gpt-4o-mini", "tool_name": ""}])
    payload2 = {"planned": None, "actions": [], "action_comparison": [],
                "goal": None, "models": graph2["models"],
                "delivery": None}
    out2 = _run_inspector_computed(payload2, tmp_path)
    models2 = next(node for node in out2["nodes"] if node["key"] == "models")
    assert "gpt-4o-mini / —" in models2["expected"]
    assert models2["axes"]["provider:stage2"] == "—"

    # read-model проецирует provider шага (nullable) из plan_meta/SQL-строки
    step_row = analytics._step_row({
        "ts": 0, "module": "direct_chat", "step": "stage2",
        "tool_name": "", "source": "global", "model": "gpt-4o-mini",
        "input_tokens": 1, "output_tokens": 1, "tokens_estimated": False,
        "cost_usd": 0, "price_known": True, "latency_ms": None,
        "l1_failure_mode": None, "l1_finish_reason": None,
        "provider": "prov-b"})
    assert step_row["provider"] == "prov-b"


def test_inspector_delivery_only_shows_delivery_row(tmp_path):
    payload = {
        "planned": None, "actions": [], "action_comparison": [],
        "goal": None, "models": [],
        "delivery": {"outcome": "success", "channel": "text",
                     "tg_message_ids": [777],
                     "receipts": [{"tg_message_id": 777,
                                   "content_ref": "artifact:art_x"}]},
    }
    out = _run_inspector_computed(payload, tmp_path)
    assert [node["key"] for node in out["nodes"]] == ["delivery"]
    assert out["nodes"][0]["label"] == "Доставка"
    assert "tg:777" in out["nodes"][0]["expected"]


# ══════════════════════════════════════════════════════════════════════════
# COMP-07: voice → transcription → external claim check → short reply
# ══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_comp07_voice_transcription_binds_claim_to_factcheck():
    run_id = "ar-c6-comp07"
    plan = [
        {"step_id": "stt", "tool": "transcribe_video",
         "arguments": {"url": "https://youtu.be/voice"}},
        {"step_id": "check", "tool": "fact_check",
         "arguments": {"claim": "placeholder"},
         "bind": {"claim": {"from_step": "stt", "output": "text"}},
         "depends_on": ["stt"], "failure_policy": "required"},
    ]
    llm = FakeLLM([_text("Коротко: подтверждено источником.")])
    router = TypedRouter()
    router.publish("stt", ar.TypedOutputs(text=VOICE_TEXT))
    router.signal("check", {"evidence_refs": [EVIDENCE_ID]})
    out = await chat_with_tools(
        llm, [{"role": "user", "content": "проверь голосовое"}],
        tools=_tools("transcribe_video", "fact_check"), router=router,
        ctx=_ctx(), chat_id=CHAT, correlation_id=run_id, tool_plan=plan)

    # реальный bind: claim — фактическая расшифровка, не placeholder
    calls = {call["step"]: call for call in router.calls}
    assert calls["check"]["arguments"]["claim"] == VOICE_TEXT
    assert [call["step"] for call in router.calls] == ["stt", "check"]
    # один LLM-вызов: никакого дополнительного «планировщика»
    assert len(llm.chat_kwargs) == 1
    # evidence доехало до envelope (не выдумано прозой)
    assert router.signals["check"]["evidence_refs"] == [EVIDENCE_ID]
    assert isinstance(out, str) and out.strip() == "Коротко: подтверждено источником."
    assert len(out) < 200
    # bind-переменная резолвилась, а не подставилась пустой
    assert "placeholder" not in json.dumps(router.calls)
    # AR-C6: inspector видит resolved input-тип/источник
    graph = egs.build_graph(run_id, egs.get_run(run_id), [])
    by_id = {row["action_id"]: row for row in graph["actions"]}
    assert "claim:stt.text:text" in by_id["check"]["bound_inputs"]


# ══════════════════════════════════════════════════════════════════════════
# COMP-06: новая комбинация существующих примитивов, без scenario-handler
# ══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_comp06_novel_primitive_order_needs_no_scenario_handler():
    run_id = "ar-c6-comp06"
    plan = [
        {"step_id": "memory", "tool": "query_chat_memory",
         "arguments": {"query": "проект"}},
        {"step_id": "search", "tool": "execute_web_search",
         "arguments": {"query": "placeholder"},
         "bind": {"query": {"from_step": "memory", "output": "text"}}},
        {"step_id": "fetch", "tool": "fetch_article",
         "arguments": {"url": "placeholder"},
         "bind": {"url": {"from_step": "search", "output": "text"}},
         "depends_on": ["search"]},
        {"step_id": "check", "tool": "fact_check",
         "arguments": {"claim": "placeholder"},
         "bind": {"claim": {"from_step": "fetch", "output": "text"}},
         "depends_on": ["fetch"]},
    ]
    llm = FakeLLM([_text("Готово: источники согласуются.")])
    router = TypedRouter()
    router.publish("memory", ar.TypedOutputs(text="контекст проекта"))
    router.publish("search", ar.TypedOutputs(text="https://example.org/a"))
    router.publish("fetch", ar.TypedOutputs(text="текст источника"))
    out = await chat_with_tools(
        llm, [{"role": "user", "content": "собери и проверь"}],
        tools=_tools("query_chat_memory", "execute_web_search",
                     "fetch_article", "fact_check"),
        router=router, ctx=_ctx(), chat_id=CHAT, correlation_id=run_id,
        tool_plan=plan)

    assert [call["step"] for call in router.calls] == [
        "memory", "search", "fetch", "check"]
    calls = {call["step"]: call for call in router.calls}
    assert calls["search"]["arguments"]["query"] == "контекст проекта"
    assert calls["fetch"]["arguments"]["url"] == "https://example.org/a"
    assert calls["check"]["arguments"]["claim"] == "текст источника"
    assert len(llm.chat_kwargs) == 1
    assert isinstance(out, str) and "источники" in out
    graph = egs.build_graph(run_id, egs.get_run(run_id), [])
    by_id = {row["action_id"]: row for row in graph["actions"]}
    assert "query:memory.text:text" in by_id["search"]["bound_inputs"]
    assert "url:search.text:text" in by_id["fetch"]["bound_inputs"]
    assert "claim:fetch.text:text" in by_id["check"]["bound_inputs"]
    assert [by_id[step]["status"] for step in
            ("memory", "search", "fetch", "check")] == ["ok"] * 4


# ══════════════════════════════════════════════════════════════════════════
# Bind-skip / block reason (required / missing output) — inspector
# ══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_required_failure_blocks_downstream_with_visible_reason():
    run_id = "ar-c6-required"
    egs.reset()
    plan = [
        {"step_id": "root", "tool": "execute_web_search",
         "arguments": {"query": "root"}, "failure_policy": "required"},
        {"step_id": "child", "tool": "fetch_article",
         "arguments": {"url": "placeholder"},
         "bind": {"url": {"from_step": "root", "output": "text"}},
         "depends_on": ["root"]},
        {"step_id": "other", "tool": "execute_web_search",
         "arguments": {"query": "other"}},
    ]
    llm = FakeLLM([_text("частичный ответ")])
    router = TypedRouter().fail("root")
    await chat_with_tools(
        llm, [{"role": "user", "content": "q"}],
        tools=_tools("execute_web_search", "fetch_article"),
        router=router, ctx=_ctx(), chat_id=CHAT, correlation_id=run_id,
        tool_plan=plan)
    graph = egs.build_graph(run_id, egs.get_run(run_id), [])
    by_id = {row["action_id"]: row for row in graph["actions"]}
    assert by_id["root"]["status"] == "failed"
    assert by_id["child"]["status"] == "skipped"
    assert by_id["child"]["reason"] == "required_dependency"
    assert "root" in by_id["child"]["bound_from"]
    assert by_id["other"]["status"] == "ok"
    assert any(row["title"].endswith("fetch_article")
               and row["status"] == "missing"
               for row in graph["action_comparison"])


@pytest.mark.asyncio
async def test_missing_output_skip_is_visible_not_silent():
    run_id = "ar-c6-missing"
    egs.reset()
    plan = [
        {"step_id": "producer", "tool": "execute_web_search",
         "arguments": {"query": "p"}},
        {"step_id": "consumer", "tool": "fetch_article",
         "arguments": {"url": "placeholder"},
         "bind": {"url": {"from_step": "producer", "output": "text"}}},
    ]
    llm = FakeLLM([_text("без данных")])
    router = TypedRouter()
    router.publish("producer", ar.TypedOutputs(text=""))
    await chat_with_tools(
        llm, [{"role": "user", "content": "q"}],
        tools=_tools("execute_web_search", "fetch_article"),
        router=router, ctx=_ctx(), chat_id=CHAT, correlation_id=run_id,
        tool_plan=plan)
    graph = egs.build_graph(run_id, egs.get_run(run_id), [])
    by_id = {row["action_id"]: row for row in graph["actions"]}
    assert [call["step"] for call in router.calls] == ["producer"]
    assert by_id["consumer"]["status"] == "skipped"
    assert by_id["consumer"]["reason"] == "missing_output"
    assert "producer" in by_id["consumer"]["bound_from"]


# ══════════════════════════════════════════════════════════════════════════
# Per-call policy decision (deny) through the real ToolRouter.dispatch
# ══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_per_call_policy_deny_is_visible_for_dispatched_action():
    import types

    from services.tool_router import ToolRouter

    run_id = "ar-c6-policy-deny"
    egs.reset()
    router = object.__new__(ToolRouter)
    router.deps = types.SimpleNamespace(db=None, aliases=None, memory=None)
    # пустой query → autonomous: paid_media требует user_turn → deny
    ctx = ToolContext(CHAT, "", bot=object(), user_id=42,
                      correlation_id=run_id)
    out = await router.dispatch("generate_image", {"prompt": "x"}, ctx)
    assert "отклонено" in out
    graph = egs.build_graph(run_id, egs.get_run(run_id), [])
    action = next(row for row in graph["actions"]
                  if row["tool"] == "generate_image")
    assert action["status"] == "denied"
    assert action["policy_decision"] == "deny"
    assert action["policy_reason"] == "no_user_turn"
    assert action["auth_class"] == "paid_media"
    policy = next(row for row in graph["policies"]
                  if row["tool"] == "generate_image")
    assert policy["decision"] == "deny"
    assert policy["origin"] == "autonomous"
    assert any(row["status"] == "missing"
               for row in graph["action_comparison"])


# ══════════════════════════════════════════════════════════════════════════
# No behaviour change: emissions are additive only
# ══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_emissions_do_not_change_executor_results(monkeypatch):
    from services import tool_loop

    plan = [
        {"step_id": "a", "tool": "execute_web_search",
         "arguments": {"query": "q"}},
        {"step_id": "b", "tool": "fetch_article",
         "arguments": {"url": "placeholder"},
         "bind": {"url": {"from_step": "a", "output": "text"}}},
    ]

    async def _run():
        llm = FakeLLM([_text("ответ")])
        router = TypedRouter()
        router.publish("a", ar.TypedOutputs(text="https://example.org/x"))
        raw = await chat_with_tools(
            llm, [{"role": "user", "content": "q"}],
            tools=_tools("execute_web_search", "fetch_article"),
            router=router, ctx=_ctx(), chat_id=CHAT,
            correlation_id="ar-c6-parity", tool_plan=plan)
        return raw, router

    baseline_raw, baseline_router = await _run()
    monkeypatch.setattr(tool_loop, "emit_agentic_event",
                        lambda *args, **kwargs: None)
    silent_raw, silent_router = await _run()
    assert silent_router.calls == baseline_router.calls
    assert str(silent_raw) == str(baseline_raw)
    assert ([(e["tool"], e["status"], e["out_chars"])
             for e in silent_raw.tool_results]
            == [(e["tool"], e["status"], e["out_chars"])
                for e in baseline_raw.tool_results])


# ══════════════════════════════════════════════════════════════════════════
# COMP-24: native и fallback/structured путь → одна валидация/исполнитель
# ══════════════════════════════════════════════════════════════════════════


def _tool_call(name, arguments, call_id="c1"):
    return LLMToolCall(id=call_id, name=name, arguments=arguments)


def _adapter(payload):
    out = copy.deepcopy(payload)
    out["messages"] = [{"role": "system", "content": "fallback-recomposed"}]
    return out


@pytest.mark.asyncio
async def test_comp24_native_and_fallback_share_validation_and_executor():
    native = FakeLLM([
        LLMChatResult(content=None, finish_reason="tool_calls",
                      tool_calls=[_tool_call(
                          "execute_web_search", '{"query":"q"}')]),
        _text("ответ"),
    ])
    fallback = FakeLLM([
        LLMChatResult(content=None, finish_reason="tool_calls",
                      tool_calls=[_tool_call(
                          "execute_web_search", '{"query":"q"}')]),
        _text("ответ"),
    ])
    native_router, fallback_router = TypedRouter(), TypedRouter()
    base = [{"role": "user", "content": "найди"}]
    await chat_with_tools(
        native, base, tools=_tools("execute_web_search"),
        router=native_router, ctx=_ctx(), chat_id=CHAT,
        correlation_id="ar-c6-c24-native")
    await chat_with_tools(
        fallback, base, tools=_tools("execute_web_search"),
        router=fallback_router, ctx=_ctx(), chat_id=CHAT,
        correlation_id="ar-c6-c24-fallback",
        fallback_payload_adapter=_adapter)

    assert fallback.adapted_payloads, "fallback-payload adapter не вызван"
    assert native_router.calls == fallback_router.calls
    assert len(native_router.calls) == 1
    assert native_router.calls[0]["arguments"] == {"query": "q"}


@pytest.mark.asyncio
async def test_comp24_malformed_tool_call_fails_identically_in_both_paths():
    bad_native = FakeLLM([
        LLMChatResult(content=None, finish_reason="tool_calls",
                      tool_calls=[_tool_call(
                          "execute_web_search", "{not-json")]),
        _text("не выполнено"),
    ])
    bad_fallback = FakeLLM([
        LLMChatResult(content=None, finish_reason="tool_calls",
                      tool_calls=[_tool_call(
                          "execute_web_search", "{not-json")]),
        _text("не выполнено"),
    ])
    native_router, fallback_router = TypedRouter(), TypedRouter()
    base = [{"role": "user", "content": "найди"}]
    native_raw = await chat_with_tools(
        bad_native, base, tools=_tools("execute_web_search"),
        router=native_router, ctx=_ctx(), chat_id=CHAT,
        correlation_id="ar-c6-c24-bad-native")
    fallback_raw = await chat_with_tools(
        bad_fallback, base, tools=_tools("execute_web_search"),
        router=fallback_router, ctx=_ctx(), chat_id=CHAT,
        correlation_id="ar-c6-c24-bad-fallback",
        fallback_payload_adapter=_adapter)

    # обе ветки отвергли кривой JSON ДО dispatch, одинаковым исходом
    assert native_router.calls == [] and fallback_router.calls == []
    assert native_raw.tool_results[0]["status"] == "error"
    assert fallback_raw.tool_results[0]["status"] == "error"
    assert (native_raw.tool_results[0]["error_code"]
            == fallback_raw.tool_results[0]["error_code"])
    assert str(native_raw) == str(fallback_raw)


# ══════════════════════════════════════════════════════════════════════════
# COMP-08 + COMP-25: archive → select → real edit → deliver → receipt →
# inspector action layer (durable SQLite, без приватных байтов)
# ══════════════════════════════════════════════════════════════════════════


async def _e2e_db(tmp_path, name="ar_c6_e2e.db") -> DatabaseService:
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


@pytest.fixture(autouse=True)
def _clean_media_state(tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    caps.reset_cache()
    hot.set_config_cache(None)
    yield
    caps.reset_cache()
    hot.set_config_cache(None)


@pytest.mark.asyncio
async def test_comp08_archive_select_edit_deliver_and_receipt(monkeypatch,
                                                              tmp_path):
    from tests.test_action_runtime_media import (
        _CaptureAdapter, _asset, _fake_download, _fake_send,
        _patch_edit_sources, _router as _media_router)

    _patch_edit_sources(monkeypatch, max_input_images=2)
    _fake_download(monkeypatch, data=b"\x89PNG\r\n\x1a\nARCHIVE")
    adapter = _CaptureAdapter(content=EDIT_BYTES)
    import services.media_execution as me
    monkeypatch.setattr(me, "detect_adapter", lambda _base: adapter)
    sends = _fake_send(monkeypatch, message_id=SENT_ID)

    db = await _e2e_db(tmp_path)
    egs.reset()
    archive_asset = _asset("art_archive_1", 701)
    archive_asset["chat_id"] = CHAT
    await db.upsert_media_asset(archive_asset)

    # «поиск по архиву → выбор»: реальный durable-каталог, свой чат
    selected = await db.get_media_assets_for_message(CHAT, 701)
    assert [row["asset_id"] for row in selected] == ["art_archive_1"]

    router = _media_router(db)
    ctx = ToolContext(CHAT, "отредактируй выбранное", bot=object(),
                      reply_to_message_id=701, user_id=42,
                      correlation_id=RUN, run_id=RUN)
    out = await router.dispatch(
        "edit_image", {"prompt": PROMPT_SENTINEL}, ctx)
    payload = json.loads(out)
    assert payload["status"] == "success", out
    assert payload["message_id"] == SENT_ID
    assert len(adapter.calls) == 1
    assert len(sends) == 1

    # durable receipt: content_ref=artifact:<id> + реальный tg_message_id
    receipt = await db.get_bot_output_by_correlation(CHAT, RUN)
    assert receipt is not None
    assert receipt["tg_message_id"] == SENT_ID
    assert receipt["content_ref"].startswith("artifact:art_")
    assert receipt["delivery_status"] == "delivered"
    assert receipt["parent_message_ref"] == "tg:701"

    # тот же SQL, что использует analytics read-model
    prefix = f"artifact:{RUN}:"
    artifacts = await analytics._sqlite_rows(
        db, analytics._SELECT_RUN_ARTIFACTS_SQL, (len(prefix), prefix))
    assert len(artifacts) == 1
    artifact = artifacts[0]
    assert artifact["asset_kind"] == "edited"
    assert len(str(artifact["content_hash"])) == 64
    assert artifact["mime"] == "image/png"
    assert artifact["byte_size"] == len(EDIT_BYTES)
    receipts = await analytics._sqlite_rows(
        db, analytics._SELECT_RUN_RECEIPTS_SQL, (RUN,))
    assert [row["tg_message_id"] for row in receipts] == [SENT_ID]

    # inspector read-model: artifact origin → receipt → delivered + policy
    snapshot = egs.get_run(RUN) or {}
    graph = egs.build_graph(RUN, snapshot, [], receipts=receipts,
                            artifacts=artifacts)
    actions = graph["actions"]
    assert len(actions) == 1
    action = actions[0]
    assert action["tool"] in ("edit_image", "image_edit")
    assert action["kind"] == "produce"
    assert action["asset_kind"] == "edited"
    assert action["asset_id"] == artifact["asset_id"]
    assert action["receipt_message_id"] == SENT_ID
    assert action["delivery_status"] == "delivered"
    assert action["sha256"] == artifact["content_hash"]
    assert action["source_message_id"] == 701
    assert action["policy_decision"] == "allow"
    assert action["auth_class"] == "paid_media"
    assert graph["delivery"]["receipts"][0]["content_ref"] == (
        f"artifact:{artifact['asset_id']}")
    assert graph["delivery"]["receipts"][0]["source_message_ref"] == "tg:701"
    row = graph["action_comparison"][0]
    assert row["status"] == "match"
    assert "tg:%d" % SENT_ID in row["actual"]
    assert "источник tg:701" in row["reason_ru"]

    # per-call policy decision + declared metadata видны read-model'ом
    response = analytics._execution_response(
        RUN, snapshot, [], receipts=receipts, artifacts=artifacts)
    policies = {item["tool"]: item for item in response["policies"]}
    assert policies["edit_image"]["auth_class"] == "paid_media"
    assert policies["edit_image"]["effect"] == "transform"
    assert policies["edit_image"]["decision"] == "allow"
    assert policies["edit_image"]["origin"] == "ordinary"

    # R17: ни приватных байтов, ни промпта, ни текста ответа
    blob = json.dumps(graph, ensure_ascii=False, default=str)
    assert EDIT_BYTES.decode("latin-1") not in blob
    assert PROMPT_SENTINEL not in blob
    assert "AR-C6-EDITED-RESULT" not in blob
    await db.close()


# ══════════════════════════════════════════════════════════════════════════
# O1: ACTION_DELIVERED emission is a live oracle (disable → assertion fails)
# ══════════════════════════════════════════════════════════════════════════


async def _deliver_once(monkeypatch, tmp_path, *, name, drop_delivered=False):
    db = await _e2e_db(tmp_path, name)
    artifact = ig.make_artifact(
        CHAT, EDIT_BYTES, kind=ig.ARTIFACT_KIND_EDITED,
        run_id=RUN, action_id="edit", message_id=701)
    await ig.persist_artifact(db, artifact)

    async def _send(bot, chat_id, photo, **kwargs):
        return types.SimpleNamespace(message_id=SENT_ID)

    monkeypatch.setattr(telegram_send, "send_photo", _send)
    if drop_delivered:
        real_emit = ae.emit_agentic_event

        def _without_delivered(event, **fields):
            if event == ae.ACTION_DELIVERED:
                return None
            return real_emit(event, **fields)

        monkeypatch.setattr(ae, "emit_agentic_event", _without_delivered)
    production = ig.ArtifactProduction(
        result=ig.GenerationResult(
            ok=True, reason="ok", content=EDIT_BYTES, filename="x.png"),
        artifact=artifact, chat_id=CHAT, correlation_id=RUN, idem_key="")
    result = await ig.deliver_artifact(
        object(), production, db=db, source_feature="ar_c6_oracle")
    await db.close()
    return result, artifact


@pytest.mark.asyncio
async def test_action_delivered_emission_is_a_real_oracle(monkeypatch,
                                                          tmp_path):
    egs.reset()
    result, artifact = await _deliver_once(
        monkeypatch, tmp_path, name="oracle_on.db")
    assert result.tg_message_id == SENT_ID
    events = (egs.get_run(RUN) or {}).get("agentic_events") or []
    delivered = [event for event in events
                 if event.get("event") == ae.ACTION_DELIVERED]
    assert len(delivered) == 1
    assert delivered[0]["message_id"] == SENT_ID
    assert delivered[0]["asset_id"] == artifact.asset_id

    # Тот же путь с отключённой эмиссией: оракул обязан это заметить,
    # доставка и durable receipt при этом не зависят от наблюдаемости.
    egs.reset()
    result2, _ = await _deliver_once(
        monkeypatch, tmp_path, name="oracle_off.db", drop_delivered=True)
    assert result2.tg_message_id == SENT_ID
    events2 = (egs.get_run(RUN) or {}).get("agentic_events") or []
    assert not [event for event in events2
                if event.get("event") == ae.ACTION_DELIVERED]


# ══════════════════════════════════════════════════════════════════════════
# Action-слой: реальные события executor'а → inspector (без фейковых данных)
# ══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_executor_events_become_action_layer_without_extra_emitters():
    run_id = "ar-c6-graph"
    egs.reset()
    plan = [
        {"step_id": "a", "tool": "execute_web_search",
         "arguments": {"query": "a"}},
        {"step_id": "b", "tool": "fact_check",
         "arguments": {"claim": "placeholder"},
         "bind": {"claim": {"from_step": "a", "output": "text"}}},
    ]
    llm = FakeLLM([_text("ответ")])
    router = TypedRouter()
    router.publish("a", ar.TypedOutputs(text="факт"))
    await chat_with_tools(
        llm, [{"role": "user", "content": "q"}],
        tools=_tools("execute_web_search", "fact_check"), router=router,
        ctx=_ctx(), chat_id=CHAT, correlation_id=run_id, tool_plan=plan)

    graph = egs.build_graph(run_id, egs.get_run(run_id), [])
    actions = graph["actions"]
    assert [a["tool"] for a in actions] == ["execute_web_search", "fact_check"]
    assert [a["status"] for a in actions] == ["ok", "ok"]
    assert all(a["out_chars"] >= 0 for a in actions)
    assert len(graph["action_comparison"]) == 2
    # пустые источники честно пусты, а не выдуманы
    assert graph["goal"] is None
    assert graph["delivery"] is None


# ══════════════════════════════════════════════════════════════════════════
# Контракт recording-API C6 (R17-safe, bounded) — для существующих швов
# ══════════════════════════════════════════════════════════════════════════


def test_action_events_are_consumed_by_inspector():
    """ACTION_* имена реально читаются графом (не мёртвый enum)."""
    from services import agentic_events as ae

    egs.reset()
    run_id = "ar-c6-action-events"
    asset = "art_" + "a" * 32
    ae.emit_agentic_event(
        ae.ACTION_BIND_SKIPPED, run_id=run_id, step="s2",
        tool="fetch_article", reason="missing_output", round=0)
    ae.emit_agentic_event(
        ae.ACTION_PRODUCED, run_id=run_id, step="s3", tool="image_edit",
        status="ok", output_types=["artifact"], asset_id=asset,
        asset_kind="edited", sha256="b" * 64, refs=1)
    ae.emit_agentic_event(
        ae.ACTION_DELIVERED, run_id=run_id, step="s3", tool="image_edit",
        status="ok", asset_id=asset, message_id=777,
        output_kind="media_caption")

    ae.emit_agentic_event(
        ae.ACTION_BOUND, run_id=run_id, step="s3", tool="image_edit",
        arg="source_image", from_step="s2", output="media", type="media",
        ref_kind="media", ref_id=asset, producer="telegram", origin="photo")
    ae.emit_agentic_event(
        ae.ACTION_POLICY, run_id=run_id, step="s3", tool="image_edit",
        status="allowed", allowed=True, auth_class="paid_media",
        policy="allow", origin="ordinary", capability="image_edit")

    graph = egs.build_graph(run_id, egs.get_run(run_id), [])
    by_id = {row["action_id"]: row for row in graph["actions"]}
    assert by_id["s2"]["status"] == "skipped"
    assert by_id["s2"]["reason"] == "missing_output"
    assert by_id["s3"]["asset_id"] == asset
    assert by_id["s3"]["receipt_message_id"] == 777
    assert by_id["s3"]["delivery_status"] == "delivered"
    assert by_id["s3"]["sha256"] == "b" * 64
    assert any(tok.startswith("source_image:s2.media")
               for tok in by_id["s3"]["bound_inputs"])
    assert by_id["s3"]["policy_decision"] == "allow"
    assert by_id["s3"]["auth_class"] == "paid_media"
    assert any(row.get("decision") == "allow"
               for row in graph["policies"])
    assert any(row["status"] == "missing"
               for row in graph["action_comparison"])


def test_action_recording_api_is_r17_safe_and_bounded():
    egs.reset()
    egs.record_action_step(
        "r", tool="edit_image", kind="produce", status="ok",
        asset_id="art_1", asset_kind="edited", sha256="a" * 64,
        receipt_message_id=7, output_types=["artifact"], bound_from=["s1"],
        model="img-model", provider="img-provider",
        auth_class="paid_media", policy="default_allow", refs=2)
    rows = egs.get_action_steps("r")
    assert len(rows) == 1
    assert rows[0]["asset_id"] == "art_1"
    assert rows[0]["sha256"] == "a" * 64
    assert rows[0]["output_types"] == ["artifact"]
    assert rows[0]["receipt_message_id"] == 7
    # произвольный текст/промпт/плохой hash не сохраняются
    egs.record_action_step("r", tool="t", sha256="not-a-hash",
                           prompt="СЕКРЕТ", reason="free text with spaces")
    row = egs.get_action_steps("r")[-1]
    assert "sha256" not in row
    assert "prompt" not in row
    assert "reason" not in row
    # bounded: не раздуваем снапшот
    for index in range(30):
        egs.record_action_step("r", tool=f"t{index}", status="ok")
    assert len(egs.get_action_steps("r")) == egs.ACTION_MAX_STEPS


# ══════════════════════════════════════════════════════════════════════════
# Census/parity guard: один executor, канон инструментов не расширен
# ══════════════════════════════════════════════════════════════════════════


def test_census_single_executor_and_canon_tool_count_unchanged():
    from services import tool_schemas

    root = Path(__file__).resolve().parents[1]
    assert not (root / "services" / "execution_graph.py").exists()
    source = (root / "services" / "tool_router.py").read_text(
        encoding="utf-8")
    assert source.count("async def dispatch(") == 1
    assert len(tool_schemas.TOOL_CALLING_TOOLS) == 19
    # C6 не вводит DDL: action-слой живёт в существующих таблицах/памяти
    graph_source = (root / "services" / "execution_graph_source.py").read_text(
        encoding="utf-8")
    assert "CREATE TABLE" not in graph_source
