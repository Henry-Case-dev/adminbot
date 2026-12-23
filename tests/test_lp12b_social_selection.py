"""LP-12-B (EPIC-LIVING-PERSONALITY §12) — social selection contract tests.

Fixed plans, fake adapter/fetcher, zero network. Проверяется:
  * канон инструментов 18→19 (append-only, типизированные аргументы, no shell);
  * capability `social_sources` с per-platform truth (ready/disabled/
    temporarily_unavailable/unsupported), без проверки ключей и сети;
  * единый гейт анонса/исполнения (мастер поиска AND секция AND platform);
  * L1 fixed-plan случаи §12.1 (решение — capability set, не проза модели);
  * правка правила 4 (SC12): пять приоритетов ровно один раз, прочие байты целы;
  * серверная валидация аргументов и честный `disabled` для stale-вызова.

TEST-LIFECYCLE: CONTRACT owner=EPIC-LIVING-PERSONALITY/LP-12-B
"""
from __future__ import annotations

import inspect
import json
from unittest.mock import AsyncMock

import pytest

from services import capability_registry as caps
from services import chat_prompts as cp
from services import direct_capabilities as dc
from services import direct_l1 as l1
from services import param_catalog as pc
from services import prompt_migrations as pm
from services import tool_schemas as ts
from services.social_sources import contract as sc
from services.social_sources import dvach as dv
from services.social_sources import gates as sg
from services.tool_router import ToolContext, ToolDeps, ToolRouter

CHAT = -1001234567890
TOOL = "search_social_sources"


@pytest.fixture(autouse=True)
def _clean_caps():
    caps.reset_cache()
    yield
    caps.reset_cache()


def _flatten(text: str) -> str:
    return " ".join(str(text or "").split())


def _hit(**over):
    data = dict(platform="dvach", operation="read", backend="dvach_api",
                url="https://2ch.su/ai/res/123.html#456",
                publication_id="456", thread_id="123", text="пост")
    data.update(over)
    return sc.SocialHit(**data)


def _batch_result(status=sc.STATUS_OK, operation=sc.OP_READ):
    batch = sc.SocialBatch(platform="dvach", operation=operation,
                           backend="dvach_api", status=status,
                           hits=(_hit(),), completeness=sc.COMPLETENESS_COMPLETE)
    return sc.SocialResult.from_batch(batch)


# ── A1/A2: канон и prompt-байты ─────────────────────────────────────────────

def test_tool_canon_is_20_and_append_only():
    names = [t["function"]["name"] for t in ts.TOOL_CALLING_TOOLS]
    assert len(names) == 34
    assert names[18] == TOOL
    assert names[19] == "get_current_state"
    assert names[32:] == ["render_chart", "linked_chat"]
    assert names[:18] == [
        "query_chat_memory", "dig_into_lore", "execute_web_search",
        "summarize_video", "download_media", "get_bot_health",
        "get_recent_history", "compile_lore_story", "generate_image",
        "transcribe_video", "fetch_article", "get_user_context",
        "recognize_image", "fact_check", "edit_image",
        "read_source_code", "inspect_runtime", "prompt_readback"]


def test_social_schema_is_typed_and_has_no_shell_surface():
    fn = ts.TOOL_SEARCH_SOCIAL_SOURCES["function"]
    params = fn["parameters"]
    assert fn["name"] == TOOL
    assert params["required"] == ["platform", "operation"]
    assert params["additionalProperties"] is False
    props = params["properties"]
    assert set(props) == {"platform", "operation", "query", "url", "board",
                          "thread", "num", "source"}
    assert props["platform"]["enum"] == ["dvach"]
    assert props["operation"]["enum"] == ["search", "read", "browse"]
    assert props["source"]["enum"] == ["index", "catalog"]
    blob = json.dumps(ts.TOOL_SEARCH_SOCIAL_SOURCES).lower()
    for banned in ("subprocess", "os.system", "command", "chat_id"):
        assert banned not in blob, banned
    handler_src = inspect.getsource(ToolRouter._search_social_sources)
    assert "subprocess" not in handler_src
    assert "shell=True" not in handler_src


def test_sc12_keeps_five_anchors_once_and_rest_byte_identical():
    flat = _flatten(cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT)
    anchors = [
        "сначала получи доступные источники",
        "а не сочиняй по памяти",
        "не жди отдельной команды",
        "веб-поиск и социальные источники - равноправные, взаимодополняющие пути",
        "Если человек назвал конкретный источник, используй его, когда он доступен",
        "и не подменяй незаметно другим",
        "Приветствие, короткая шутка, мнение без проверяемых утверждений",
        "Явный запрет человека искать и действующие настройки важнее этого правила",
        "Если решил промолчать, поиск не запрашивай",
        "сети для несуществующего ответа не нужно",
    ]
    for anchor in anchors:
        assert flat.count(anchor) == 1, anchor
    # существующие PA5W2-якоря сохранены
    for anchor in ("Запрашивай поиск (web_search)",
                   "существенно зависит от внешних сведений",
                   "характеристики современных устройств",
                   "Общеизвестные формулы, расчёты с заданными параметрами",
                   "Если поиска нет в списке"):
        assert anchor in flat, anchor
    # одна секция ПРАВИЛА, правила 1…9, JSON-дисциплина на 9
    assert flat.count("ПРАВИЛА:") == 1
    for number in range(1, 10):
        assert f"{number}. " in flat
    assert "9. В ответе - ровно одна JSON-строка" in flat
    assert "8. В ответе - ровно одна JSON-строка" not in flat
    # дельта ровно одна: SC0 = R4, активный = SC0 с заменой правил P0GM→SC12
    assert cp.PREV_DIRECT_L1_PLANNER_SC0 == (
        cp.PREV_DIRECT_L1_PLANNER_P0GM.replace(
            cp._DIRECT_L1_PARTICIPATION_R3,
            cp._DIRECT_L1_PARTICIPATION_R4))
    assert cp.PREV_DIRECT_L1_PLANNER_SC13 == (
        cp.PREV_DIRECT_L1_PLANNER_SC0.replace(
            cp._DIRECT_L1_PLANNER_RULES_P0GM,
            cp._DIRECT_L1_PLANNER_RULES_SC12)
        .replace(' "final_goal": ""}',
                 ' "final_goal": "",\n'
                 ' "delivery_shape": "single|multi",\n'
                 ' "reply_to_part": "first|each"}', 1)
        + cp._DIRECT_L1_DELIVERY_SHAPE)
    assert cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT == \
        cp._strip_artificial_goal_caps((
            cp.PREV_DIRECT_L1_PLANNER_SC19
            + cp.PREV_DIRECT_L1_SELF_MENTION_RELATION).replace(
            cp.PREV_DIRECT_L1_SELF_MENTION_RELATION,
            cp._DIRECT_L1_ORDINARY_RELATION, 1).replace(
            cp._DIRECT_L1_INTENT_UPDATE_PA5,
            cp._DIRECT_L1_INTENT_UPDATE_PA5_JUDGMENT_01, 1))
    assert cp.PREV_DIRECT_L1_PLANNER_SC0.count(
        cp._DIRECT_L1_PLANNER_RULES_P0GM) == 1
    # прочие секции — ровно один раз
    for section in (cp._DIRECT_L1_INTENT_UPDATE_PA5_JUDGMENT_01,
                    cp._DIRECT_L1_EXTERNAL_CLAIMS_EVR1,
                    cp._DIRECT_L1_TWO_PHASE_EVR2,
                    cp._DIRECT_L1_DECISION_PROFILE_EVR3,
                    cp._DIRECT_L1_SEARCH_AXIS_EVR4,
                    cp._DIRECT_L1_SOURCE_FACTS_EVR5,
                    cp._DIRECT_L1_MEMORY_SCOPE_EVR6,
                    cp._strip_artificial_goal_caps(
                        cp._DIRECT_L1_FINAL_GOAL_P0GM),
                    cp._DIRECT_L1_MEDIA_ACTIONS_P0GM):
        assert cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT.count(section) == 1
    # второго классификатора/словаря нет: маркеры не расширены
    assert dc._SEARCH_MARKERS == (
        "поищи", "поиск", "найди", "найти", "загугли", "погугли",
        "в интернете", "в сети", "search")


def test_prompt_migration_first_step_and_rollback():
    key = "prompts.direct_l1_planner_system_prompt"
    assert pm.PROMPT_MIGRATIONS[key][0] == (
        cp.PREV_DIRECT_L1_PLANNER_SC19, cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT)
    assert pm.PROMPT_MIGRATIONS[key][1] == (
        cp.PREV_DIRECT_L1_PLANNER_SC18, cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT)
    assert pm.PROMPT_MIGRATIONS[key][2] == (
        cp.PREV_DIRECT_L1_PLANNER_SC17, cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT)
    assert pm.PROMPT_MIGRATIONS[key][3] == (
        cp.PREV_DIRECT_L1_PLANNER_SC16, cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT)
    assert pm.PROMPT_MIGRATIONS[key][4] == (
        cp.PREV_DIRECT_L1_PLANNER_SC15, cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT)
    assert (cp.PREV_DIRECT_L1_PLANNER_JUDGMENT_01,
            cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) in pm.PROMPT_MIGRATIONS[key]
    assert pm.ROLLBACK_MIGRATIONS[key][0] == (
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT,
        cp.PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01)
    assert pm.ROLLBACK_MIGRATIONS[key][1] == (
        cp.PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01,
        cp.PREV_DIRECT_L1_PLANNER_SC19)
    assert pm.ROLLBACK_MIGRATIONS[key][2] == (
        cp.PREV_DIRECT_L1_PLANNER_SC19,
        cp.PREV_DIRECT_L1_PLANNER_SC18)
    assert pm.ROLLBACK_MIGRATIONS[key][3] == (
        cp.PREV_DIRECT_L1_PLANNER_SC18,
        cp.PREV_DIRECT_L1_PLANNER_SC17)
    assert pm.ROLLBACK_MIGRATIONS[key][4] == (
        cp.PREV_DIRECT_L1_PLANNER_SC17,
        cp.PREV_DIRECT_L1_PLANNER_SC16)
    assert pm.ROLLBACK_MIGRATIONS[key][5] == (
        cp.PREV_DIRECT_L1_PLANNER_SC16,
        cp.PREV_DIRECT_L1_PLANNER_SC15)


# ── A4: capability truth table ──────────────────────────────────────────────

def _patch_gates(monkeypatch, *, master=True, section=True, dvach=True):
    async def _master(_chat_id):
        return master

    async def _section(_chat_id):
        return section

    async def _platform(_chat_id, platform):
        return dvach if platform == "dvach" else False

    monkeypatch.setattr(sg, "search_master_enabled", _master)
    monkeypatch.setattr(sg, "section_enabled", _section)
    monkeypatch.setattr(sg, "platform_enabled", _platform)


@pytest.mark.asyncio
async def test_capability_truth_table(monkeypatch):
    _patch_gates(monkeypatch)
    state = await caps.resolve("social_sources", CHAT, use_cache=False)
    assert state.status == caps.STATUS_READY
    assert {s.capability_id for s in state.substates} == {
        f"social_sources:{p}" for p in sg.SOCIAL_PLATFORMS}
    by_id = {s.capability_id: s for s in state.substates}
    assert by_id["social_sources:dvach"].status == caps.STATUS_READY
    for platform in sg.SOCIAL_PLATFORMS[:-1]:
        substate = by_id[f"social_sources:{platform}"]
        assert substate.status == caps.STATUS_UNSUPPORTED
        assert substate.reason_code == "no_backend"

    _patch_gates(monkeypatch, master=False)
    state = await caps.resolve("social_sources", CHAT, use_cache=False)
    assert state.status == caps.STATUS_DISABLED
    assert state.reason_code == "master_disabled"

    _patch_gates(monkeypatch, section=False)
    state = await caps.resolve("social_sources", CHAT, use_cache=False)
    assert state.status == caps.STATUS_DISABLED
    assert state.reason_code == "section_disabled"

    _patch_gates(monkeypatch, dvach=False)
    state = await caps.resolve("social_sources", CHAT, use_cache=False)
    by_id = {s.capability_id: s for s in state.substates}
    assert by_id["social_sources:dvach"].status == caps.STATUS_DISABLED
    assert by_id["social_sources:dvach"].reason_code == "platform_disabled"
    assert state.status == caps.STATUS_UNSUPPORTED
    assert state.reason_code == "no_active_platform"


@pytest.mark.asyncio
async def test_capability_transient_outcome_cooldown_and_recovery(monkeypatch):
    _patch_gates(monkeypatch)
    caps.record_outcome(caps.SOCIAL_DVACH_OUTCOME, chat_id=CHAT, ok=False,
                        code="timeout", now=1000.0)
    caps.record_outcome("social_sources", chat_id=CHAT, ok=False,
                        code="timeout", now=1000.0)
    state = await caps.resolve("social_sources", CHAT, use_cache=False,
                               now=1001.0)
    assert state.status == caps.STATUS_TEMPORARILY_UNAVAILABLE
    by_id = {s.capability_id: s for s in state.substates}
    assert by_id["social_sources:dvach"].status == \
        caps.STATUS_TEMPORARILY_UNAVAILABLE
    after = 1000.0 + caps.OUTCOME_COOLDOWN_SECONDS + 1
    state = await caps.resolve("social_sources", CHAT, use_cache=False,
                               now=after)
    assert state.status == caps.STATUS_READY


def test_capability_unknown_platforms_are_not_ready_claims():
    assert dc.CAPABILITY_TOOLS["social_sources"] == (TOOL,)
    assert dc.CAPABILITY_LABELS["social_sources"]
    assert "social_sources" in caps._DEFAULT_VIEW_IDS


# ── A5: announcement/gate parity + stale call ──────────────────────────────

@pytest.mark.asyncio
async def test_announcement_gate_on_off(monkeypatch):
    monkeypatch.setattr(ts, "fact_check_tool_enabled_for_chat",
                        AsyncMock(return_value=True))

    async def _on(_chat_id, _platform="dvach"):
        return True

    async def _off(_chat_id, _platform="dvach"):
        return False

    monkeypatch.setattr(sg, "social_sources_enabled_for_chat", _on)
    names = [t["function"]["name"]
             for t in await ts.active_tools_for_chat(CHAT)]
    assert TOOL in names
    assert "social_sources" in dc.available_capabilities(names)

    monkeypatch.setattr(sg, "social_sources_enabled_for_chat", _off)
    names = [t["function"]["name"]
             for t in await ts.active_tools_for_chat(CHAT)]
    assert TOOL not in names
    assert "social_sources" not in dc.available_capabilities(names)


@pytest.mark.asyncio
async def test_stale_call_when_off_is_disabled_and_does_not_touch_network(
        monkeypatch):
    monkeypatch.setattr(sg, "social_sources_enabled_for_chat",
                        AsyncMock(return_value=False))

    class _NoAdapter:
        def __init__(self, *a, **kw):
            raise AssertionError("adapter must not be constructed when OFF")

    created = {"fetchers": 0}

    class _NoFetcher:
        def __init__(self, *a, **kw):
            created["fetchers"] += 1
            raise AssertionError("network fetcher must not be constructed")

    monkeypatch.setattr(dv, "DvachAdapter", _NoAdapter)
    monkeypatch.setattr(dv.safe_fetch, "SafeFetcher", _NoFetcher)
    router = ToolRouter(ToolDeps(search=AsyncMock(), memory=object()))
    out = json.loads(await router.dispatch(
        TOOL, {"platform": "dvach", "operation": "read",
               "board": "ai", "thread": "123"}, ToolContext(CHAT, "q")))
    assert out == {"status": "disabled", "error": "disabled",
                   "reason": "disabled", "retryable": False,
                   "stage": "retrieve"}
    assert created["fetchers"] == 0


# ── A6: handler validation + dispatch shapes (fake adapter) ────────────────

class _FakeAdapter:
    instances = []

    def __init__(self, *, fetcher=None):
        self.fetcher = fetcher
        self.calls = []
        self.closed = False
        _FakeAdapter.instances.append(self)

    async def read_thread(self, board, thread, **_kw):
        self.calls.append(("read_thread", board, thread))
        return _batch_result(sc.STATUS_OK, sc.OP_READ)

    async def read_post(self, board, num, **_kw):
        self.calls.append(("read_post", board, num))
        return _batch_result(sc.STATUS_OK, sc.OP_READ)

    async def read_board(self, board, **_kw):
        self.calls.append(("read_board", board))
        return _batch_result(sc.STATUS_OK, sc.OP_BROWSE)

    async def list_boards(self, **_kw):
        self.calls.append(("list_boards",))
        return _batch_result(sc.STATUS_OK, sc.OP_BROWSE)

    async def aclose(self):
        self.closed = True


@pytest.fixture
def fake_adapter(monkeypatch):
    _FakeAdapter.instances = []
    monkeypatch.setattr(dv, "DvachAdapter", _FakeAdapter)

    async def _on(_chat_id, _platform="dvach"):
        return True

    monkeypatch.setattr(sg, "social_sources_enabled_for_chat", _on)
    return _FakeAdapter


def _router():
    return ToolRouter(ToolDeps(search=AsyncMock(), memory=object()))


async def _call(arguments):
    return json.loads(await _router().dispatch(
        TOOL, arguments, ToolContext(CHAT, "q")))


@pytest.mark.asyncio
async def test_validation_rejects_unknown_and_incomplete_arguments(fake_adapter):
    cases = [
        ({"platform": "x", "operation": "read"}, "invalid_platform"),
        ({"platform": "dvach", "operation": "archive"}, "invalid_operation"),
        ({"platform": "dvach", "operation": "read", "command": "ls"},
         "unknown_field"),
        ({"platform": "dvach", "operation": "read"}, "board_required"),
        ({"platform": "dvach", "operation": "read", "board": "ai"},
         "thread_required"),
        ({"platform": "dvach", "operation": "read", "board": "ai",
          "num": "5"}, "thread_required_for_post"),
        ({"platform": "dvach", "operation": "read",
          "url": "file:///etc/passwd"}, "invalid_url"),
        ({"platform": "dvach", "operation": "read",
          "url": "https://example.com/ai/res/1.html"}, "invalid_url"),
        ({"platform": "dvach", "operation": "browse", "board": "ai",
          "thread": "1"}, "browse_does_not_accept_thread"),
        ({"platform": "dvach", "operation": "browse", "board": "ai",
          "source": "all"}, "invalid_source"),
    ]
    for arguments, reason in cases:
        out = await _call(arguments)
        assert out["status"] == "error", arguments
        assert out["error"] == "invalid_arguments", arguments
        assert out["reason"] == reason, arguments
    assert _FakeAdapter.instances == []


@pytest.mark.asyncio
async def test_search_is_typed_unsupported_without_network(fake_adapter):
    out = await _call({"platform": "dvach", "operation": "search",
                       "query": "торт"})
    assert out == {"status": "unsupported", "error": "unsupported",
                   "reason": "no_native_search", "retryable": False,
                   "stage": "retrieve"}
    assert _FakeAdapter.instances == []


@pytest.mark.asyncio
async def test_read_dispatch_and_payload_shape(fake_adapter):
    out = await _call({"platform": "dvach", "operation": "read",
                       "board": "ai", "thread": "123"})
    assert out["status"] == "ok"
    assert out["result"]["platform"] == "dvach"
    assert out["result"]["batch"]["hits"][0]["publication_id"] == "456"
    adapter = _FakeAdapter.instances[-1]
    assert adapter.calls == [("read_thread", "ai", "123")]
    assert adapter.closed is True


@pytest.mark.asyncio
async def test_read_url_and_single_post_dispatch(fake_adapter):
    out = await _call({"platform": "dvach", "operation": "read",
                       "url": "https://2ch.su/ai/res/123.html#456"})
    assert out["status"] == "ok"
    assert _FakeAdapter.instances[-1].calls == [("read_thread", "ai", "123")]
    out = await _call({"platform": "dvach", "operation": "read",
                       "board": "ai", "thread": "123", "num": "456"})
    assert out["status"] == "ok"
    assert _FakeAdapter.instances[-1].calls == [("read_post", "ai", "456")]


@pytest.mark.asyncio
async def test_browse_dispatch_catalog_and_boards(fake_adapter):
    out = await _call({"platform": "dvach", "operation": "browse",
                       "board": "ai", "source": "catalog"})
    assert out["status"] == "ok"
    assert _FakeAdapter.instances[-1].calls == [("read_board", "ai")]
    out = await _call({"platform": "dvach", "operation": "browse"})
    assert out["status"] == "ok"
    assert _FakeAdapter.instances[-1].calls == [("list_boards",)]


# ── A3: five §12.1 fixed-plan cases on produced capability sets ────────────

ACTIVE = {"execute_web_search", TOOL}


def test_five_l1_cases_resolve_to_expected_capability_sets():
    cases = [
        # 1. проверяемое внешнее утверждение → источники
        (["web_search"], ["execute_web_search"]),
        (["web_search", "social_sources"],
         ["execute_web_search", TOOL]),
        # 2. мнение/опыт/происхождение мема → социальный источник
        (["social_sources"], [TOOL]),
        # 3. приветствие/короткая шутка/локальная реакция → без сети
        ([], []),
        # 4. явный запрет: план не просит сеть
        ([], []),
        # 5. молчание: план не просит инструменты
        ([], []),
    ]
    for requested, expected in cases:
        resolved, rejected = dc.resolve_capabilities(requested, ACTIVE)
        assert resolved == expected, requested
        assert rejected == []


def test_silent_and_prohibition_plans_do_not_enter_tool_mode():
    silent = l1.normalize_l1_plan({"action": "silent"})
    assert silent.action == "silent"
    assert l1.derive_execution_mode(silent.capabilities_needed) == "none"
    prohibited = l1.normalize_l1_plan({
        "action": "reply", "knowledge_origin": "chat",
        "search_intent": "not_applicable", "capabilities_needed": []})
    assert prohibited.capabilities_needed == ()
    axis = l1.resolve_search_axis(prohibited)
    assert axis.search_expected is False


def test_social_capability_is_hidden_from_planner_when_off():
    active = {"execute_web_search"}
    assert "social_sources" not in dc.available_capabilities(active)
    resolved, rejected = dc.resolve_capabilities(["social_sources"], active)
    assert resolved == []
    assert rejected == [("social_sources", dc.REASON_NOT_ACTIVE)]


# ── A7: settings — one catalog source, factory ON, ACL inheritance ────────

def test_social_settings_are_in_existing_search_tab_only():
    group = pc.get_group("flags_social_sources")
    assert group is not None and group.category == "flags"
    keys = {"flags.social_sources_enabled",
            "flags.social_source_dvach_enabled"}
    assert keys <= set(pc.REGISTRY)
    for key in keys:
        spec = pc.REGISTRY[key]
        assert spec.group == "flags_social_sources"
        assert spec.type == "bool"
        assert spec.per_chat is True
        assert spec.secret is False
    assert any(
        tab == pc.TAB_MOD_SEARCH and category == pc.CATEGORY_FLAGS
        and "flags_social_sources" in groups
        for tab, rules in pc.TAB_RULES
        for category, groups in rules)
    # нет нового мастера: только существующий flags.search_enabled
    assert "flags.social_sources_master" not in pc.REGISTRY
