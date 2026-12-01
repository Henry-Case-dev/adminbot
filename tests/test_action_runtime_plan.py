"""AR-C2 (ACTION-RUNTIME-01 / COMPOSITION-01) — PLAN-BINDING.

Контракт (план slices §AR-C2, owner input §Required architecture):
* шаг получает optional ``bind: {arg_path: {from_step, output, type?}}``;
* зависимости связываются с ФАКТИЧЕСКИМИ типизированными выходами предка;
* ``required``-провал снимает ТОЛЬКО транзитивных зависимых, независимые
  ветки сохраняют результаты;
* unknown dep / wrong type / cycle / missing output → зависимый шаг НЕ
  диспетчится (router stub: ноль вызовов) и получает явный reason-код;
  пустой аргумент не подставляется;
* unknown tool по-прежнему выбрасывается (как сегодня);
* нет шагового cap (25-шаговый план исполняется целиком);
* ``tool_plan=None`` — байт-паритет (нет нового LLM-вызова).

Тесты написаны от контракта: реальный ``chat_with_tools`` + стаб-router,
который публикует ``TypedOutputs`` через AR-C1-контракт и записывает вызовы.
"""
import copy
import json

import pytest

from services import action_runtime as ar
from services.llm_client import LLMChatResult
from services.tool_loop import (
    _topo_order,
    chat_with_tools,
    normalize_tool_plan,
)
from services.tool_router import ToolContext

CHAT = 555
PRODUCER = "stub"
TOOLS = (
    "execute_web_search", "fetch_article", "generate_image", "edit_image",
)
_SCHEMAS = [{"type": "function", "function": {"name": name}}
            for name in TOOLS]


class FakeLLM:
    """generate_chat возвращает заранее заданные ответы; kwargs запоминает."""

    def __init__(self, answers=None):
        self._answers = list(answers or [_text("готово")])
        self.chat_kwargs = []
        self.all_messages = []
        self.generated_plain = 0

    async def generate_chat(self, messages, *, temperature=None, tools=None,
                            tool_choice="auto", chat_id=None, **kwargs):
        self.chat_kwargs.append(dict(kwargs))
        self.all_messages.append(copy.deepcopy(messages))
        if not self._answers:
            raise AssertionError("не хватило запланированных ответов")
        return self._answers.pop(0)

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        self.generated_plain += 1
        return "plain"


def _text(text):
    return LLMChatResult(content=text, tool_calls=None, finish_reason="stop")


class TypedRouter:
    """Стаб-роутер: публикует типизированные выходы шага и пишет вызовы.

    id шага берётся из ``ctx.current_plan_step`` — исполнитель (tool_loop)
    кладёт его перед dispatch. Провал — JSON ``status:"error"`` (обе
    классификации ``tool_result`` его распознают).
    """

    def __init__(self):
        self.calls = []
        self.outputs = {}        # step_id -> TypedOutputs
        self.failures = set()    # step_id
        self._answers = {}       # step_id -> str

    def publish(self, step_id, outputs):
        self.outputs[step_id] = outputs
        return self

    def fail(self, step_id):
        self.failures.add(step_id)
        return self

    async def dispatch(self, name, arguments, ctx):
        step_id = str(getattr(ctx, "current_plan_step", "") or "")
        self.calls.append({"step": step_id, "tool": name,
                           "arguments": copy.deepcopy(arguments)})
        if step_id in self.outputs:
            ar.publish_outputs(ctx, step_id, self.outputs[step_id])
        if step_id in self.failures:
            return json.dumps({"status": "error", "error": "timeout"})
        return self._answers.get(step_id, f"ok:{step_id}")

    def called_steps(self):
        return [call["step"] for call in self.calls]


def _ctx():
    return ToolContext(CHAT, "вопрос")


def _media(step_id="", ref_id="asset-1", chat_scope=CHAT):
    return ar.TypedOutputs(step_id=step_id, media=(
        ar.MediaRef(ref_id=ref_id, chat_scope=chat_scope,
                    producer=PRODUCER),))


def _payload_text(llm):
    first = llm.all_messages[0]
    return [m.get("content") for m in first if m.get("role") == "user"][-1]


# ── §AR-C2: нормализация bind ───────────────────────────────────────────────

def test_normalize_keeps_bind_specs_and_never_drops_step():
    steps = normalize_tool_plan([
        {"step_id": "s", "tool": "execute_web_search",
         "arguments": {"query": "q"},
         "bind": {"query": {"from_step": "p", "output": "text"},
                  "extra": "not-a-map"}},
    ], announced={"execute_web_search"})
    assert len(steps) == 1
    bind = steps[0]["bind"]
    assert bind["query"] == {"from_step": "p", "output": "text", "type": ""}
    assert bind["extra"] == {"from_step": "", "output": "", "type": ""}


def test_topo_order_uses_bind_edges():
    steps = normalize_tool_plan([
        {"step_id": "child", "tool": "fetch_article",
         "arguments": {"url": "x"},
         "bind": {"url": {"from_step": "parent", "output": "text"}}},
        {"step_id": "parent", "tool": "execute_web_search",
         "arguments": {"query": "q"}},
    ], announced=TOOLS)
    assert [s["step_id"] for s in _topo_order(steps)] == ["parent", "child"]


# ── §AR-C2: связывание текстовых и медиа-выходов ───────────────────────────

@pytest.mark.asyncio
async def test_bind_text_and_media_outputs_with_independent_branch():
    plan = [
        {"step_id": "use_text", "tool": "fetch_article",
         "arguments": {"url": "placeholder"},
         "bind": {"url": {"from_step": "search", "output": "text"}}},
        {"step_id": "search", "tool": "execute_web_search",
         "arguments": {"query": "a"}},
        {"step_id": "use_media", "tool": "edit_image",
         "arguments": {"source_image": "placeholder", "prompt": "p"},
         "bind": {"source_image": {"from_step": "img", "output": "media",
                                   "type": "media"}}},
        {"step_id": "img", "tool": "generate_image",
         "arguments": {"prompt": "cat"}},
        {"step_id": "solo", "tool": "execute_web_search",
         "arguments": {"query": "solo"}},
    ]
    llm = FakeLLM()
    router = TypedRouter()
    router.publish("search", ar.TypedOutputs(text="находка A"))
    router.publish("img", _media(ref_id="asset-77"))
    out = await chat_with_tools(llm, [{"role": "user", "content": "вопрос"}],
                                tools=_SCHEMAS, router=router, ctx=_ctx(),
                                tool_plan=plan)
    # bind-рёбра упорядочивают предков раньше детей (план объявлен иначе)
    assert router.called_steps() == [
        "search", "img", "solo", "use_text", "use_media"]
    calls = {call["step"]: call for call in router.calls}
    # текст связан как строка
    assert calls["use_text"]["arguments"]["url"] == "находка A"
    # медиа связана непрозрачным токеном, декодируемым в исходный MediaRef
    token = calls["use_media"]["arguments"]["source_image"]
    ref = ar.decode_ref_token(token)
    assert isinstance(ref, ar.MediaRef)
    assert ref.kind == ar.KIND_MEDIA and ref.ref_id == "asset-77"
    # независимая ветка сохранена
    assert calls["solo"]["arguments"] == {"query": "solo"}
    # нет нового LLM-вызова: план + один Stage-1
    assert len(llm.chat_kwargs) == 1
    assert out.reason == "ok" and not out.degraded
    payload = _payload_text(llm)
    assert "<tool_plan_results>" in payload
    assert "ok:search" in payload and "ok:solo" in payload


@pytest.mark.asyncio
async def test_ordering_only_plan_keeps_today_behavior():
    plan = [
        {"step_id": "a", "tool": "execute_web_search",
         "arguments": {"query": "a"}},
        {"step_id": "b", "tool": "fetch_article",
         "arguments": {"url": "https://b.example/"}},
    ]
    llm = FakeLLM()
    router = TypedRouter()
    out = await chat_with_tools(llm, [{"role": "user", "content": "вопрос"}],
                                tools=_SCHEMAS, router=router, ctx=_ctx(),
                                tool_plan=plan)
    assert router.called_steps() == ["a", "b"]
    assert all(call["arguments"] in ({"query": "a"},
                                     {"url": "https://b.example/"})
               for call in router.calls)
    assert "ОГРАНИЧЕНИЯ" not in _payload_text(llm)
    assert out.reason == "ok" and not out.degraded


# ── §AR-C2: required блокирует только подграф ──────────────────────────────

@pytest.mark.asyncio
async def test_required_failure_stops_only_its_subgraph():
    plan = [
        {"step_id": "root", "tool": "execute_web_search",
         "arguments": {"query": "root"}, "failure_policy": "required"},
        {"step_id": "child", "tool": "fetch_article",
         "arguments": {"url": "https://child.example/"},
         "depends_on": ["root"], "failure_policy": "optional"},
        {"step_id": "other", "tool": "execute_web_search",
         "arguments": {"query": "other"}},
        {"step_id": "sib", "tool": "fetch_article",
         "arguments": {"url": "https://sib.example/"}},
    ]
    llm = FakeLLM([_text("частичный ответ")])
    router = TypedRouter().fail("root")
    out = await chat_with_tools(llm, [{"role": "user", "content": "вопрос"}],
                                tools=_SCHEMAS, router=router, ctx=_ctx(),
                                tool_plan=plan)
    # root исполнен (и провалился); child снят; независимые other/sib живы
    assert router.called_steps() == ["root", "other", "sib"]
    payload = _payload_text(llm)
    assert "обязательный шаг root" in payload
    assert "required_dependency: root" in payload
    assert "ok:other" in payload and "ok:sib" in payload
    assert not out.degraded


# ── §AR-C2: explicit reason codes, зависимый не диспетчится ────────────────

@pytest.mark.asyncio
async def test_unknown_dependency_is_not_dispatched():
    plan = [
        {"step_id": "bad", "tool": "fetch_article",
         "arguments": {"url": "x"},
         "bind": {"url": {"from_step": "ghost", "output": "text"}}},
    ]
    llm = FakeLLM([_text("без данных")])
    router = TypedRouter()
    out = await chat_with_tools(llm, [{"role": "user", "content": "вопрос"}],
                                tools=_SCHEMAS, router=router, ctx=_ctx(),
                                tool_plan=plan)
    assert router.calls == []
    assert "invalid_dependency" in _payload_text(llm)
    assert out.reason == "ok"  # partial не рушит run (§19)


@pytest.mark.asyncio
async def test_wrong_type_is_not_dispatched():
    plan = [
        {"step_id": "txt", "tool": "execute_web_search",
         "arguments": {"query": "q"}},
        {"step_id": "want_media", "tool": "edit_image",
         "arguments": {"source_image": "original", "prompt": "p"},
         "bind": {"source_image": {"from_step": "txt", "output": "media",
                                   "type": "media"}}},
    ]
    llm = FakeLLM([_text("готово")])
    router = TypedRouter()
    router.publish("txt", ar.TypedOutputs(text="только текст"))
    out = await chat_with_tools(llm, [{"role": "user", "content": "вопрос"}],
                                tools=_SCHEMAS, router=router, ctx=_ctx(),
                                tool_plan=plan)
    assert router.called_steps() == ["txt"]           # want_media не вызван
    assert "type_mismatch" in _payload_text(llm)
    assert out.reason == "ok"


@pytest.mark.asyncio
async def test_bind_cycle_is_not_dispatched():
    plan = [
        {"step_id": "a", "tool": "execute_web_search",
         "arguments": {"query": "a"},
         "bind": {"query": {"from_step": "b", "output": "text"}}},
        {"step_id": "b", "tool": "fetch_article",
         "arguments": {"url": "b"},
         "bind": {"url": {"from_step": "a", "output": "text"}}},
    ]
    llm = FakeLLM([_text("без данных")])
    router = TypedRouter()
    out = await chat_with_tools(llm, [{"role": "user", "content": "вопрос"}],
                                tools=_SCHEMAS, router=router, ctx=_ctx(),
                                tool_plan=plan)
    assert router.calls == []
    assert "cycle" in _payload_text(llm)
    assert out.reason == "ok"


@pytest.mark.asyncio
async def test_missing_and_empty_output_never_become_empty_argument():
    plan = [
        {"step_id": "fail", "tool": "execute_web_search",
         "arguments": {"query": "q"}, "failure_policy": "optional"},
        {"step_id": "use_failed", "tool": "fetch_article",
         "arguments": {"url": "original-url"},
         "bind": {"url": {"from_step": "fail", "output": "text"}}},
        {"step_id": "empty", "tool": "execute_web_search",
         "arguments": {"query": "e"}},
        {"step_id": "use_empty", "tool": "fetch_article",
         "arguments": {"url": "second-original"},
         "bind": {"url": {"from_step": "empty", "output": "text"}}},
    ]
    llm = FakeLLM([_text("готово")])
    router = TypedRouter().fail("fail")
    router.publish("empty", ar.TypedOutputs(text=""))
    out = await chat_with_tools(llm, [{"role": "user", "content": "вопрос"}],
                                tools=_SCHEMAS, router=router, ctx=_ctx(),
                                tool_plan=plan)
    # провалившийся и пустой предки исполнены; потребители — НЕТ
    assert router.called_steps() == ["fail", "empty"]
    payload = _payload_text(llm)
    assert "missing_output" in payload
    # пустой аргумент никуда не подставлен: потребители не диспетчились,
    # а план не мутирован подстановкой
    assert "use_failed" not in router.called_steps()
    assert "use_empty" not in router.called_steps()
    assert not any(value in ("", None)
                   for call in router.calls
                   for value in call["arguments"].values())
    assert plan[1]["arguments"]["url"] == "original-url"
    assert plan[3]["arguments"]["url"] == "second-original"
    assert out.reason == "ok"


# ── §AR-C2: нет шагового cap / unknown tool ───────────────────────────────

@pytest.mark.asyncio
async def test_twenty_five_step_plan_executes_fully():
    plan = [{"step_id": f"s{i}", "tool": "execute_web_search",
             "arguments": {"query": f"q{i}"}} for i in range(25)]
    llm = FakeLLM([_text("итог")])
    router = TypedRouter()
    out = await chat_with_tools(llm, [{"role": "user", "content": "вопрос"}],
                                tools=_SCHEMAS, router=router, ctx=_ctx(),
                                tool_plan=plan)
    assert len(router.calls) == 25
    assert router.called_steps() == [f"s{i}" for i in range(25)]
    assert len(llm.chat_kwargs) == 1          # без нового LLM-вызова
    assert out.reason == "ok" and not out.degraded


@pytest.mark.asyncio
async def test_unknown_tool_still_discarded():
    llm = FakeLLM([_text("без данных")])
    router = TypedRouter()
    out = await chat_with_tools(
        llm, [{"role": "user", "content": "вопрос"}], tools=_SCHEMAS,
        router=router, ctx=_ctx(),
        tool_plan=[{"step_id": "x", "tool": "secret_tool",
                    "arguments": {}}])
    assert router.calls == []
    assert out == "без данных"


# ── §AR-C2: tool_plan=None — байт-паритет (unit + direct-chat smoke) ───────

@pytest.mark.asyncio
async def test_none_plan_fast_path_byte_parity():
    llm_plan = FakeLLM([_text("финал")])
    llm_plain = FakeLLM([_text("финал")])
    router = TypedRouter()
    msg = [{"role": "user", "content": "вопрос"}]
    await chat_with_tools(llm_plan, msg, tools=_SCHEMAS, router=router,
                          ctx=_ctx(),
                          tool_plan=[{"step_id": "a",
                                      "tool": "execute_web_search",
                                      "arguments": {"query": "a"}}])
    await chat_with_tools(llm_plain, msg, tools=_SCHEMAS, router=router,
                          ctx=_ctx())
    assert "<tool_plan_results>" not in _payload_text(llm_plain)
    assert _payload_text(llm_plain) == "вопрос"
    assert "ok:a" in _payload_text(llm_plan)
    assert len(llm_plain.chat_kwargs) == 1


@pytest.mark.asyncio
async def test_direct_chat_plain_turn_passes_tool_plan_none(monkeypatch):
    """Direct-chat smoke: обычный ход идёт в legacy tool-путь с tool_plan=None."""
    from tests.test_direct_chat import (
        _bot,
        _make_service,
        _message,
        _user,
    )
    from services import hot_config as hot

    captured = {}

    async def _fake_chat_with_tools(llm, payload, *, tools, router, ctx,
                                    temperature, chat_id=None, **kwargs):
        captured["tool_plan"] = kwargs.get("tool_plan")
        captured["has_kwarg"] = "tool_plan" in kwargs
        captured["payload"] = copy.deepcopy(payload)
        return "готовый ответ"

    real_get = hot.get

    def _fake_get(key, default=None):
        # L1 выключен: проверяем именно legacy chat_with_tools fast path.
        if key == "flags.direct_l1_enabled":
            return False
        return real_get(key, default)

    monkeypatch.setattr(hot, "get", _fake_get)
    monkeypatch.setattr("services.direct_chat_service.chat_with_tools",
                        _fake_chat_with_tools)

    class _Router:
        async def dispatch(self, name, arguments, ctx):
            return "ok"

    service = _make_service(tool_router=_Router())
    bot = _bot()
    user = _user()
    await service.handle(bot, _message(text="просто расскажи что-нибудь",
                                       message_id=1, user=user), user)
    assert captured.get("has_kwarg") is True
    assert captured.get("tool_plan") is None
    assert "<tool_plan_results>" not in str(captured.get("payload"))
