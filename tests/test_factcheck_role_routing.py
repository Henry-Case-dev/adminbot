"""MODEL-ROUTING-UX-01: роли реальных стадий фактчека (R2-FC-01).

Контракт §0.2/§0.6: внутренние стадии фактчека (stage2-анализ, tool-раунды,
plain-вызов аналитика) идут служебной цепочкой, а финальная пользовательская
вербализация — цепочкой ответов. Проверяется и статическая структура вызова
(AST: у каждого из четырёх мест есть нужный `role=`), и фактическая передача
роли через существующий kwargs-транспорт `llm_client`.
"""
from __future__ import annotations

import ast
import json
import pathlib

import pytest

from services import factcheck_service as fs
from services import temporal_factcheck as tf

SRC = pathlib.Path(fs.__file__).read_text(encoding="utf-8")
TREE = ast.parse(SRC)


# ── AST-контракт: четыре места обязаны передавать роль ─────────────────────

def _method(name: str):
    for node in ast.walk(TREE):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return node
    raise AssertionError(f"метод {name} не найден")


def _call_name(call: ast.Call) -> str:
    func = call.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _kwarg(call: ast.Call, name: str):
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


def _const(node):
    return node.value if isinstance(node, ast.Constant) else None


def _task_kwarg(call: ast.Call):
    for kw in call.keywords:
        if kw.arg is not None:
            continue
        value = kw.value
        if isinstance(value, ast.Call) and \
                getattr(value.func, "id", "") == "task_call_kwargs" and \
                value.args:
            return _const(value.args[0])
    return None


def _calls(method: str, callee: str) -> list:
    return [node for node in ast.walk(_method(method))
            if isinstance(node, ast.Call) and _call_name(node) == callee]


def test_four_factcheck_call_sites_pass_required_role():
    # Stage-2 (внутренний анализ) → служебная группа.
    stage2 = [call for call in _calls("_check_claim_two_call", "generate")
              if _const(_kwarg(call, "step")) == "stage2"]
    assert len(stage2) == 1, "stage2-вызов фактчека не найден"
    assert _const(_kwarg(stage2[0], "role")) == "service" or \
        _task_kwarg(stage2[0]) == "factcheck.analysis"

    # Tool-раунды анализа → служебная группа.
    tool_calls = _calls("_invoke_llm", "chat_with_tools")
    assert len(tool_calls) == 1, "tool-вызов фактчека не найден"
    assert _const(_kwarg(tool_calls[0], "role")) == "service" or \
        _task_kwarg(tool_calls[0]) == "factcheck.analysis"

    # Внутренний plain-вызов аналитика → служебная группа.
    plain = [call for call in _calls("_invoke_llm", "generate")
             if isinstance(_kwarg(call, "step"), ast.Name)
             and _kwarg(call, "step").id == "step"]
    assert len(plain) == 1, "plain-вызов аналитика не найден"
    assert _const(_kwarg(plain[0], "role")) == "service" or \
        _task_kwarg(plain[0]) == "factcheck.analysis"

    # Финальная пользовательская вербализация → основная группа.
    temporal = [call for call in _calls("_temporal_verbalize", "generate")
                if _const(_kwarg(call, "step")) == "temporal_verbalize"]
    assert len(temporal) == 1, "temporal_verbalize-вызов не найден"
    assert _const(_kwarg(temporal[0], "role")) == "answers" or \
        _task_kwarg(temporal[0]) == "factcheck.verbalize"


# ── Функциональное подтверждение: роль реально уходит в транспорт ──────────

class _FakeLLM:
    def __init__(self, replies=None):
        self.replies = list(replies or [])
        self.calls: list[dict] = []

    async def generate(self, messages, **kwargs):
        self.calls.append(kwargs)
        if self.replies:
            return self.replies.pop(0)
        return "готово"


def _service(llm, *, tool_router=None):
    return fs.FactCheckService(aggregator=object(), llm=llm,
                               memory=None, tool_router=tool_router)


@pytest.mark.asyncio
async def test_invoke_llm_plain_branch_passes_service_role():
    llm = _FakeLLM(["сырой анализ"])
    raw, used_tools = await _service(llm)._invoke_llm(
        [{"role": "user", "content": "x"}], "target", None,
        correlation_id="c1", step="stage1")
    assert raw == "сырой анализ"
    assert used_tools is False
    assert llm.calls[0]["role"] == "service"


@pytest.mark.asyncio
async def test_invoke_llm_tool_branch_passes_service_role(monkeypatch):
    seen: dict = {}

    async def fake_chat_with_tools(llm, messages, **kwargs):
        seen.update(kwargs)
        return "сырой анализ"

    async def fake_lore(chat_id):
        return False

    monkeypatch.setattr(fs, "chat_with_tools", fake_chat_with_tools)
    monkeypatch.setattr(fs, "resolve_lore_compiler_flag", fake_lore)
    llm = _FakeLLM()
    raw, used_tools = await _service(llm, tool_router=object())._invoke_llm(
        [{"role": "user", "content": "x"}], "target", 42,
        correlation_id="c2", step="stage1")
    assert raw == "сырой анализ"
    assert used_tools is True
    assert seen["role"] == "service"


@pytest.mark.asyncio
async def test_stage2_analysis_passes_service_role(monkeypatch):
    analyst = {
        "claim": "тезис",
        "verdict": "unverifiable",
        "findings": [{"assertion": "a", "status": "unverifiable",
                      "evidence": "e", "human_time": "без даты"}],
    }
    llm = _FakeLLM([json.dumps(analyst, ensure_ascii=False), "ответ"])

    async def fake_verbalize(generate, messages, **kwargs):
        return await generate(messages), {
            "attempts": 1, "retries": 0, "hits": [], "fallback": False}

    async def fake_critique(chat_id, policy):
        return ""

    async def fake_speech(chat_id, writer, base_prompt):
        return base_prompt

    monkeypatch.setattr(fs, "verbalize_validated", fake_verbalize)
    monkeypatch.setattr(fs, "_critique_section_block", fake_critique)
    monkeypatch.setattr(fs, "_compose_genre_speech", fake_speech)
    try:
        await _service(llm)._check_claim_two_call(
            "тезис", "user", "rag", "results", None, 500,
            correlation_id="c3")
    except Exception:      # noqa: BLE001 - важен только факт передачи роли
        pass
    stage2 = [call for call in llm.calls if call.get("step") == "stage2"]
    assert len(stage2) == 1
    assert stage2[0]["role"] == "service"


@pytest.mark.asyncio
async def test_temporal_verbalize_passes_answers_role(monkeypatch):
    llm = _FakeLLM(["проверка фактов"])

    async def fake_verbalize(generate, messages, **kwargs):
        return await generate(messages), {
            "attempts": 1, "retries": 0, "hits": [], "fallback": False}

    async def fake_critique(chat_id, policy):
        return ""

    async def fake_speech(chat_id, writer, base_prompt):
        return base_prompt

    monkeypatch.setattr(fs, "verbalize_validated", fake_verbalize)
    monkeypatch.setattr(fs, "_critique_section_block", fake_critique)
    monkeypatch.setattr(fs, "_compose_genre_speech", fake_speech)

    env = tf.TemporalClaimEnvelope(
        claim_id="c-role", chat_id=1, target_tg_message_id=1,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=1, claim_text="тезис", claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1792200000)
    verdict = tf.TemporalVerdict(
        factual_verdict="insufficient_evidence", temporal_status="unknown",
        evaluated_period={"from": None, "to": None, "precision": "unknown"},
        assessment_mode="contextual", as_of=1792200000)
    try:
        await _service(llm)._temporal_verbalize(
            env, verdict, False, "c4")
    except Exception:      # noqa: BLE001 - важен только факт передачи роли
        pass
    verbalize = [call for call in llm.calls
                 if call.get("step") == "temporal_verbalize"]
    assert len(verbalize) == 1
    assert verbalize[0]["role"] == "answers"
