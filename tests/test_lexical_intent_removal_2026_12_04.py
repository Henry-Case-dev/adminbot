"""Owner directive §3 / LP-ARCH A.5 — удаление остаточных лексических
детекторов намерения из ``services/response_extent``.

Проверяем не реализацию, а контракт:

* форма/полнота ответа задаётся ТОЛЬКО структурным полем ``extent`` плана
  L1; слова запроса не перекраивают план в коде;
* форма мульти-инструментального хода задаётся структурными полями
  ``capabilities_needed``/``execution_mode`` плана L1, а не фразами
  «сравни/проверь в интернете»;
* удалённые словарные символы отсутствуют в production-модулях.

RED на базе до удаления: ``explicit_form_override``/``build_tool_plan``
существовали и меняли план по тексту, поэтому ``hasattr``-проверки и
negative plan-shaped тесты падали бы.
"""
from __future__ import annotations

import inspect

import pytest

from services import direct_capabilities as _caps
from services import direct_l1 as _l1
from services import response_extent as _extent


def _plan(**over):
    payload = {
        "action": "reply", "response_act": "answer", "extent": "auto",
        "tone": "inherit", "emotional_mirroring": "none", "structure": "chat",
        "delivery_hint": "plain", "tool_policy": "none",
        "capabilities_needed": [], "needs_clarification": False,
        "clarification_target": None, "confidence": 0.9,
    }
    payload.update(over)
    return _l1.normalize_l1_plan(payload)


# ── Форма ответа: структурный extent вместо словарного override ─────────────

@pytest.mark.parametrize("extent,marker", [
    ("one_word", "РОВНО ОДНО СЛОВО"),
    ("compact", "КОМПАКТНО"),
    ("longform", "РАЗВЁРНУТЫЙ ТЕКСТ"),
    ("exhaustive", "ИСЧЕРПЫВАЮЩЕ"),
])
def test_explicit_form_is_plan_extent(extent, marker):
    plan = _plan(extent=extent)
    assert plan is not None
    response_plan = plan.to_response_plan()
    assert response_plan.extent == extent
    assert marker in _extent.render_extent_block(response_plan)


def test_longform_plan_gets_cap_scrub_and_output_block():
    plan = _plan(extent="longform", response_act="research")
    assert plan.is_longform() is True
    response_plan = plan.to_response_plan()
    cleaned, removed = _extent.scrub_for_plan(
        "Ты должен отвечать ОЧЕНЬ коротко.\n\nПиши по делу.", response_plan)
    assert removed == 1
    assert "ОЧЕНЬ коротко" not in cleaned
    assert "РАЗВЁРНУТЫЙ ТЕКСТ" in _extent.render_extent_block(response_plan)


def test_structured_one_word_extent_drives_validator():
    """Явная форма «одним словом» доезжает до исполнителя как extent плана:
    validator честно фиксирует нарушение, не обрезая текст."""
    plan = _plan(extent="one_word")
    check = _extent.check_extent("да, конечно", plan.to_response_plan())
    assert check.extent == "one_word"
    assert check.status == "failed"
    assert check.reason == "one_word_multiple_words"


def test_user_words_do_not_change_structured_extent():
    """Negative: код не читает текст запроса. План с extent=detailed остаётся
    detailed независимо от формулировки — решение принимает модель."""
    plan = _plan(extent="detailed")
    assert plan.to_response_plan().extent == "detailed"
    assert not hasattr(plan, "apply_form_override")
    assert not hasattr(_extent, "explicit_form_override")


# ── Мульти-инструменты: структурные поля вместо фразовых маркеров ───────────

def test_multi_capability_plan_is_structural():
    plan = _plan(capabilities_needed=["web_search", "fetch_url"],
                 execution_mode="adaptive_tool_chain")
    assert plan is not None
    assert plan.capabilities_needed == ("web_search", "fetch_url")
    assert plan.execution_mode == "adaptive_tool_chain"
    assert plan.execution_mode_source == "llm"
    resolved, rejected = _caps.resolve_capabilities(
        list(plan.capabilities_needed),
        {"execute_web_search", "fetch_article"})
    assert resolved == ["execute_web_search", "fetch_article"]
    assert rejected == []


def test_capabilities_are_not_collapsed_to_one_tool():
    """Прежний лексический план строил N fetch-шагов; структурный план
    обязан сохранять весь набор возможностей без обрезки до одного действия."""
    caps = [f"cap_{i}" for i in range(6)]
    plan = _plan(capabilities_needed=caps)
    assert plan is not None
    assert plan.capabilities_needed == tuple(caps)


# ── Удалённая словарная машинерия отсутствует в production-модулях ──────────

_REMOVED = (
    "explicit_form_override", "build_tool_plan", "resolve_tool_name",
    "tool_plan_enabled", "_EXPLICIT_LONG_RE", "_EXPLICIT_SHORT_RE",
    "_EXPLICIT_ONE_WORD_RE", "_TOOL_HINT_RE", "_MULTI_READ_RE",
    "_URL_STRIP_RE", "CAPABILITY_TOOLS",
)


def test_removed_symbols_absent_from_response_extent():
    for name in _REMOVED:
        assert not hasattr(_extent, name), name


def test_canon_names_explicit_short_and_one_word_form():
    """LEXR-1: since the lexical form detector is gone, the active L1 canon
    itself must name the explicit compact/one-word form (one bounded sentence)."""
    from services.chat_prompts import DIRECT_L1_PLANNER_SYSTEM_PROMPT as canon
    assert "явная просьба короткого ответа - compact или micro" in canon
    assert "одного слова - one_word" in canon


def test_production_callers_do_not_reference_removed_symbols():
    # ``CAPABILITY_TOOLS`` — законный реестр services/direct_capabilities,
    # поэтому здесь проверяем только удалённые из response_extent имена.
    import importlib
    removed_from_callers = tuple(
        name for name in _REMOVED if name != "CAPABILITY_TOOLS")
    modules = (importlib.import_module("services.direct_chat_service"), _l1,
               _caps)
    for module in modules:
        source = inspect.getsource(module)
        for name in removed_from_callers:
            assert name not in source, f"{module.__name__}: {name}"
