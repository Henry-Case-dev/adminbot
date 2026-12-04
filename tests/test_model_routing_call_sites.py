"""MODEL-ROUTING-UX-01 §0.2/§0.6: роли реальных вызывающих путей.

Проверяется наблюдаемое поведение, а не только подписи:
  * `chat_with_tools` передаёт вызывающему выбранную роль в каждый раунд и
    пробрасывает индивидуальную цепочку профилей через существующий
    transport (без нового клиента);
  * финальный Writer Direct и финальная сводка идут группой «Ответы»;
    L1, ReAct, историческая память и tool-планирование — служебной группой;
  * успешный раунд без tool-calls возвращается как есть и не вызывает
    второй Writer-запрос.
"""
from __future__ import annotations

import pathlib

import pytest

from services.llm_client import LLMChatResult, LLMToolCall
from services.model_slots import TextModelProfile
from services.tool_loop import chat_with_tools

ROOT = pathlib.Path(__file__).resolve().parents[1]


class _CapturingLLM:
    def __init__(self, chat_answers, text_answer="final"):
        self._chat_answers = list(chat_answers)
        self._text_answer = text_answer
        self.chat_calls = []
        self.text_calls = []

    async def generate_chat(self, messages, *, temperature=None, tools=None,
                            tool_choice="auto", chat_id=None, **kwargs):
        self.chat_calls.append(kwargs)
        return self._chat_answers.pop(0)

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        self.text_calls.append(kwargs)
        return self._text_answer


def _text(value):
    return LLMChatResult(content=value, tool_calls=None, finish_reason="stop")


def _tool_call():
    return LLMChatResult(
        content=None,
        tool_calls=[LLMToolCall(id="c", name="execute_web_search",
                                arguments='{"query": "x"}')],
        finish_reason="tool_calls")


class _Router:
    async def dispatch(self, name, arguments, ctx):
        return "данные"


@pytest.mark.asyncio
async def test_tool_loop_uses_caller_role_for_the_final_answer():
    llm = _CapturingLLM([_text("ответ пользователю")])
    out = await chat_with_tools(
        llm, [{"role": "user", "content": "q"}], tools=[], router=_Router(),
        ctx=object(), role="answers")
    assert str(out) == "ответ пользователю"
    assert llm.chat_calls[0]["role"] == "answers"
    # Успешный раунд уже содержит финальный текст: второго вызова нет.
    assert llm.text_calls == []


@pytest.mark.asyncio
async def test_tool_loop_without_role_defaults_internal_stage_to_service():
    llm = _CapturingLLM([_text("ok")])
    await chat_with_tools(llm, [{"role": "user", "content": "q"}], tools=[],
                          router=_Router(), ctx=object())
    assert llm.chat_calls[0]["role"] == "service"


@pytest.mark.asyncio
async def test_tool_loop_propagates_individual_chain_override():
    override = (
        TextModelProfile("answers.reserve", "https://reserve/v1",
                         "reserve-model", "reserve-key", "answers"),
        TextModelProfile("answers.primary", "https://answers/v1",
                         "answers-model", "answers-key", "answers"),
    )
    llm = _CapturingLLM([_text("ok")])
    await chat_with_tools(llm, [{"role": "user", "content": "q"}], tools=[],
                          router=_Router(), ctx=object(), role="answers",
                          profiles_override=override)
    assert llm.chat_calls[0]["profiles_override"] == override


@pytest.mark.asyncio
async def test_finalize_phase_keeps_role_and_override_for_evidence_writer():
    """Финальная фаза по накопленным данным — Writer: та же роль и цепочка."""
    override = (
        TextModelProfile("answers.reserve", "https://reserve/v1",
                         "reserve-model", "reserve-key", "answers"),
    )
    llm = _CapturingLLM([_tool_call(), _text("итог по evidence")])
    out = await chat_with_tools(
        llm, [{"role": "user", "content": "q"}], tools=[], router=_Router(),
        ctx=object(), role="answers", profiles_override=override)
    assert str(out) == "итог по evidence"
    assert all(call["role"] == "answers" for call in llm.chat_calls)
    assert all(call["profiles_override"] == override
               for call in llm.chat_calls)


@pytest.mark.asyncio
async def test_finalize_accepts_narrow_double_without_new_kwargs():
    """Узкие тест-двойники/адаптеры без kwarg не ломаются (совместимость)."""
    class _Narrow(_CapturingLLM):
        async def generate(self, messages, temperature=None, chat_id=None, *,
                           module=None, step=None, correlation_id=None,
                           fallback_payload_adapter=None,
                           max_output_tokens=None, role=None):
            # Двойник со старым узким контрактом: расширение не должно ломать
            # существующие Writer-пути (kwarg передаётся только при поддержке).
            self.text_calls.append({"role": role, "step": step})
            return "narrow"

    llm = _Narrow([_tool_call(), _tool_call(), _tool_call()])
    out = await chat_with_tools(
        llm, [{"role": "user", "content": "q"}], tools=[], router=_Router(),
        ctx=object(), role="answers",
        profiles_override=(TextModelProfile(
            "answers.primary", "https://a/v1", "m", "k", "answers"),))
    assert str(out) == "narrow"


def _source(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_direct_call_sites_use_the_documented_roles():
    src = _source("services/direct_chat_service.py")
    # Legacy Direct tool-loop — это финальный Writer, а не служебная стадия.
    tool_loop = src.index("raw = await chat_with_tools(")
    # Границы вызова берём по парным скобкам, а не по фиксированному окну:
    # форматирование/комментарии вокруг вызова не должны ломать проверку,
    # что сам tool-loop получает writer-kwargs.
    depth = 0
    call_end = len(src)
    for pos in range(tool_loop + len("raw = await chat_with_tools(") - 1,
                     len(src)):
        char = src[pos]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                call_end = pos + 1
                break
    snippet = src[tool_loop:call_end]
    assert '_writer_kwargs = task_call_kwargs("direct.writer")' in src
    assert "_tool_loop_kwargs = dict(_writer_kwargs)" in src
    assert "**_tool_loop_kwargs" in snippet
    # L2 Writer (финальная вербализация) — группа ответов.
    assert "_call_kwargs.update(task_call_kwargs(\"direct.writer\"))" in src
    # L1 planner, ReAct-решение и сегментатор истории — служебная группа.
    assert 'task_call_kwargs("direct.l1")' in src
    assert 'task_call_kwargs("direct.history")' in src
    assert '_seg_kwargs = task_call_kwargs("direct.history")' in src
    # Планер L1 передаёт фактическую цепочку, а не только название роли.
    assert '"profiles_override": tuple(' in src


def test_reasoning_tags_are_stripped_once_before_return():
    from services.tool_loop import strip_reasoning_tags
    src = _source("services/tool_loop.py")
    idx = src.index("The tool-capable round is the stage-1 synthesizer")
    tail = src[idx:idx + 400]
    assert "text = strip_reasoning_tags(text)" in tail
    assert "return _wrap(text," in tail
    assert strip_reasoning_tags("<analysis>x</analysis>ok") == "ok"
