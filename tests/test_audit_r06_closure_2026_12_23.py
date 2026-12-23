"""P0 audit 2026-12-23 §7: R06 closure acceptance E1–E3."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.support.r06_personality_scenarios import run_all_scenarios
from tests.support.r06_personality_sim import (
    ACTIVE_ROLE_IDS, BUYERS, ROLES,
)
from tests.support.r06_real_world import CHAT_X, CHAT_Y, RealR06World


def _behavioral_eval_module():
    script = (Path(__file__).resolve().parents[1] /
              "evidence/r06-personality-all-replies/scripts/"
              "behavioral_eval.py")
    spec = importlib.util.spec_from_file_location(
        "r06_beh_audit_closure", script)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["r06_beh_audit_closure"] = mod
    spec.loader.exec_module(mod)
    return mod


def _clear_summary_throttle() -> None:
    from handlers import summary as summary_h
    for attr in ("outer_middleware", "middleware"):
        mgr = getattr(summary_h.summary_router.message, attr, None)
        for mw in list(getattr(mgr, "_middlewares", ()) or ()):
            if hasattr(mw, "_last"):
                mw._last.clear()


async def _seed_summary(w) -> None:
    now = int(w.stack.clock["now"])
    for i, (uid, text, author) in enumerate((
            (BUYERS["pavel"], "Павел предложил пятницу", "Павел"),
            (BUYERS["marina"], "Марина перенесла на субботу", "Марина"),
            (BUYERS["pavel"], "Время пока не выбрано", "Павел"))):
        await w.seed_smart_message(
            uid, text, timestamp=now - 300 + i * 30,
            author_name=author, message_id=300 + i)


@pytest.mark.asyncio
async def test_e1_group_role_short_authorial_and_protected_status_no_waste():
    """E1: active role via shop; non-buyer asks summary; first free phrase and
    full send carry the role; protected status exact with zero generation;
    cancel and repeat restores ordinary behavior."""
    from handlers import summary as summary_h

    async with RealR06World() as w:
        await w.reset()
        doc = await w.activate(
            "A", buyer=BUYERS["igor"], duration=3600, chat_id=CHAT_X)
        assert doc and doc.get("core_text") == ROLES["A"]
        await _seed_summary(w)
        w.llm.summary_doc = {
            "schema_version": 1, "title": "Итог",
            "paragraphs": [{
                "text": "Павел предложил пятницу, Марина перенесла на субботу.",
                "emphasis": None}],
        }

        # Protected status (generator missing): exact, no short-reply call.
        old_generator = summary_h._generator
        summary_h._generator = None
        before = len(w._llm_calls())
        r_status = await w.summary_turn(
            manual=True, user_id=BUYERS["pavel"])
        status_calls = w._llm_calls()[before:]
        assert r_status["delivered"] == ["не смог сделать саммари"]
        assert not [c for c in status_calls
                    if (c.get("kwargs") or {}).get("step") == "short_reply"]
        summary_h._generator = old_generator
        _clear_summary_throttle()

        # First free phrase (requester is NOT the buyer) + full summary send.
        w.llm.short_reply_text = "Ща гляну, что вы там понаписали."
        w.llm.summary_doc = {
            "schema_version": 1, "title": "Итог",
            "paragraphs": [{
                "text": "Павел предложил пятницу, Марина перенесла на субботу.",
                "emphasis": None}],
        }
        before = len(w._llm_calls())
        r = await w.summary_turn(manual=True, user_id=BUYERS["pavel"])
        calls = w._llm_calls()[before:]
        short = [c for c in calls
                 if (c.get("kwargs") or {}).get("step") == "short_reply"]
        assert len(short) == 1
        assert (short[0].get("kwargs") or {}).get("task_id") == "summary.l2"
        system = w.system_text(short[0])
        assert system.count(ROLES["A"]) == 1
        assert all(ROLES[r] not in system
                   for r in ACTIVE_ROLE_IDS if r != "A")
        user_text = "".join(
            str(m.get("content") or "")
            for m in short[0]["messages"] if m.get("role") == "user")
        assert "{{F1}}" not in user_text
        assert any(variant in user_text
                   for variant in summary_h._UX_ACK_VARIANTS)
        assert r["delivered"] and r["delivered"][0] == w.llm.short_reply_text
        assert any("Павел предложил пятницу" in text
                   for text in r["delivered"])
        writers = [c for c in calls
                   if (c.get("kwargs") or {}).get("step") == "l2_writer"
                   and "семантический проверяющий"
                   not in w.system_text(c).lower()
                   and "l2 reviewer" not in w.system_text(c).lower()]
        assert writers
        assert w.system_text(writers[-1]).count(ROLES["A"]) == 1
        assert all(ROLES[r] not in w.system_text(writers[-1])
                   for r in ACTIVE_ROLE_IDS if r != "A")

        # Cancel the role, repeat: ordinary exact ack and no active role.
        await w.activate("O", buyer=BUYERS["igor"], duration=3600,
                         chat_id=CHAT_X)
        assert w.role_of() == "O"
        _clear_summary_throttle()
        w.llm.reset()
        w.llm.summary_doc = {
            "schema_version": 1, "title": "Итог",
            "paragraphs": [{
                "text": "Павел предложил пятницу, Марина перенесла на субботу.",
                "emphasis": None}],
        }
        before = len(w._llm_calls())
        r2 = await w.summary_turn(manual=True, user_id=BUYERS["pavel"])
        calls2 = w._llm_calls()[before:]
        assert not [c for c in calls2
                    if (c.get("kwargs") or {}).get("step") == "short_reply"]
        assert r2["delivered"] and r2["delivered"][0] in \
            summary_h._UX_ACK_VARIANTS
        writers2 = [c for c in calls2
                    if (c.get("kwargs") or {}).get("step") == "l2_writer"
                    and "семантический проверяющий"
                    not in w.system_text(c).lower()
                    and "l2 reviewer" not in w.system_text(c).lower()]
        assert writers2
        assert all(ROLES[r] not in w.system_text(writers2[-1])
                   for r in ACTIVE_ROLE_IDS)


@pytest.mark.asyncio
async def test_r06_short_contract_task_route_and_status_exactness():
    """§7.1: authorial source contract, actual channel task, protected status
    no call, mixed numeric protection, truthful error fallback, free_tasks old
    strings without metadata."""
    from services import prompt_composer as pc
    from services import free_tasks as ft
    from tests.support.r06_personality_sim import (
        CHAT_X as SIM_CHAT_X, R06World,
    )

    with R06World() as w:
        w.activate("A", chat_id=SIM_CHAT_X, buyer=BUYERS["igor"])
        # Authorial free phrase: model sees the real text (not {{F1}}),
        # actual channel task travels in the provider request.
        w.llm.responder = "Ща гляну, что там у вас."
        w.llm.reset()
        out = await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm,
            template=pc.ProtectedText("ща гляну, подожди", authorial=True),
            instruction="short acknowledgement",
            task_id="summary.l2")
        assert out == "Ща гляну, что там у вас."
        call = w.llm.calls[-1]
        assert (call.get("kwargs") or {}).get("task_id") == "summary.l2"
        user_text = "".join(str(m.get("content") or "")
                            for m in call["messages"]
                            if m.get("role") == "user")
        assert "ща гляну, подожди" in user_text
        assert "{{F1}}" not in user_text

        # Provider trace carries the actual channel task (no secrets).
        trace = pc.record_provider_call(
            payload={"model": "test", "messages": [{"role": "user", "content": "x"}]},
            messages=[{"role": "user", "content": "x"}],
            model="test", provider="example.test", module="factcheck",
            step="short_reply", chat_id=-1, task_id="summary.l2")
        assert trace.get("task_id") == "summary.l2"
        pc.reset_provider_calls()

        # Plain / fully protected status: exact, zero model calls.
        w.llm.reset()
        exact = await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm,
            template="Действие остановлено, но заказ не удалось обновить. "
                     "Напиши /paysupport.",
            instruction="status", task_id="direct.writer")
        assert exact == ("Действие остановлено, но заказ не удалось обновить. "
                         "Напиши /paysupport.")
        assert not w.llm.calls

        # Mixed authorial speech + amount/time: numeric fact protected, role
        # voicing allowed, invented status/amount fallback exact.
        w.llm.responder = lambda messages, kwargs: (
            "В роли: подожди 999 секунд")
        w.llm.reset()
        mixed_tpl = pc.ProtectedText(
            "подожди 30 сек", authorial=True)
        bad = await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm, template=mixed_tpl,
            instruction="short wait", task_id="summary.l2")
        assert bad == "подожди 30 сек"

        w.llm.responder = lambda messages, kwargs: (
            "В роли: {{F1}}")
        w.llm.reset()
        mixed = await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm, template=mixed_tpl,
            instruction="short wait", task_id="summary.l2")
        assert mixed == "В роли: 30 сек"
        assert w.llm.calls

        # Model failure keeps exact truthful status text, never a false claim.
        def _boom(messages, kwargs):
            raise RuntimeError("model down")

        w.llm.responder = _boom
        w.llm.reset()
        fail = await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm,
            template=pc.ProtectedText("ща гляну, подожди", authorial=True),
            instruction="short")
        assert fail == "ща гляну, подожди"

        # free_tasks: structured metadata from producer and old plain strings
        # without metadata stay exact with no wasted generation.
        class _Msg:
            chat = SimpleNamespace(id=SIM_CHAT_X)

            def __init__(self):
                self.answers = []

            async def answer(self, text, **kwargs):
                self.answers.append(str(text))

        assert isinstance(ft.CANCEL_DONE_TEXT, pc.ProtectedText)
        assert ft.CANCEL_DONE_TEXT.protected == (
            str(ft.CANCEL_DONE_TEXT),)
        assert ft.CANCEL_DONE_TEXT.authorial is False
        old_without_metadata = ("Готово: настройка «Модуль» снова включена "
                                "в этом чате.")
        w.llm.reset()
        msg = _Msg()
        await ft._reply(msg, old_without_metadata)
        assert msg.answers == [old_without_metadata]
        assert not w.llm.calls
        msg2 = _Msg()
        await ft._reply(msg2, ft.CANCEL_DONE_TEXT)
        assert msg2.answers == [str(ft.CANCEL_DONE_TEXT)]
        assert not w.llm.calls


@pytest.mark.asyncio
async def test_audit_r06_review_round1_b1_b2_source_dates_and_status_seal():
    """Independent-review round1 B1/B2: non-authorial partial ProtectedText
    exact/no call; dates/times/grouped amounts exact; contradictory action
    claims around protected status/negation rejected; valid mixed preserved."""
    from services import prompt_composer as pc
    from services.direct_chat_service import SERVICE_REQUEST_CLARIFY_PHRASE
    from tests.support.r06_personality_sim import (
        CHAT_X as SIM_CHAT_X, R06World,
    )

    with R06World() as w:
        w.activate("A", chat_id=SIM_CHAT_X, buyer=BUYERS["igor"])
        plain = "Сервис услуг сейчас недоступен. Лимит 50 мб."
        w.llm.responder = "В роли: сервис доступен, всё работает {{F1}}"
        w.llm.reset()
        partial = pc.ProtectedText(plain, protected=("Лимит 50 мб.",))
        got = await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm, template=partial,
            instruction="x", situation=str(partial))
        assert got == plain
        assert not w.llm.calls

        # Non-authorial partial lexical protection is also exact, no call.
        w.llm.reset()
        non_auth_date = pc.ProtectedText(
            "Срок 2026-12-23", protected=("2026-12-23",))
        assert await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm, template=non_auth_date,
            instruction="x") == "Срок 2026-12-23"
        assert not w.llm.calls

        # Date is one protected unit: spaced/reordered/changed date rejected.
        date_tpl = pc.ProtectedText("Срок 2026-12-23", authorial=True)
        for bad_model in (
                "Напоминаю: срок {{F1}} {{F2}} {{F3}}.",
                "Напоминаю: срок 2026 12 23.",
                "Напоминаю: срок 12 23 2026.",
                "Напоминаю: срок 2027-01-01.",
                "Напоминаю: срок {{F1}} и 2027-01-01."):
            w.llm.responder = lambda m, k, _s=bad_model: _s
            w.llm.reset()
            assert await pc.authorial_template(
                chat_id=SIM_CHAT_X, llm=w.llm, template=date_tpl,
                instruction="x") == "Срок 2026-12-23", bad_model
            assert w.llm.calls

        w.llm.responder = lambda m, k: "Напоминаю: срок {{F1}}."
        w.llm.reset()
        valid_date = await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm, template=date_tpl,
            instruction="x")
        assert valid_date == "Напоминаю: срок 2026-12-23."
        assert w.llm.calls

        # Time/grouped amount are exact units; valid mixed commentary stays.
        time_tpl = pc.ProtectedText("Встреча 18:30", authorial=True)
        for bad_model in ("Встреча 19:30", "Встреча {{F1}} {{F2}}",
                          "Встреча в 19:30, {{F1}}"):
            w.llm.responder = lambda m, k, _s=bad_model: _s
            w.llm.reset()
            assert await pc.authorial_template(
                chat_id=SIM_CHAT_X, llm=w.llm, template=time_tpl,
                instruction="x") == "Встреча 18:30", bad_model
        w.llm.responder = lambda m, k: "Встреча ровно в {{F1}}."
        w.llm.reset()
        assert await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm, template=time_tpl,
            instruction="x") == "Встреча ровно в 18:30."

        amount_tpl = pc.ProtectedText("Цена 1 500", authorial=True)
        w.llm.responder = lambda m, k: "Цена {{F1}} {{F2}}."
        w.llm.reset()
        assert await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm, template=amount_tpl,
            instruction="x") == "Цена 1 500"
        w.llm.responder = lambda m, k: "К оплате {{F1}}."
        w.llm.reset()
        assert await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm, template=amount_tpl,
            instruction="x") == "К оплате 1 500."

        # Protected negation/status prose in a partial mixed template is
        # sealed: contradictory action claims are never delivered.
        clarify = pc.ProtectedText(
            SERVICE_REQUEST_CLARIFY_PHRASE,
            protected=("Без понятной категории я ничего не запускаю.",),
            authorial=True)
        w.llm.responder = (
            lambda m, k: "Я уже всё размутил и запустил. {{F1}}")
        w.llm.reset()
        got_clarify = await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm, template=clarify,
            instruction="clarify")
        assert got_clarify == str(clarify)
        assert not w.llm.calls
        assert "размутил" not in got_clarify.lower()

        # Valid mixed authorial speech around formal facts remains allowed.
        mixed_text = "Срок 2026-12-23, «Цитата», /help, 50 мб"
        mixed = pc.ProtectedText(mixed_text, authorial=True)
        w.llm.responder = lambda m, k: (
            "В роли: всё готово — {{F1}}, {{F2}}, {{F3}}, {{F4}}.")
        w.llm.reset()
        got_mixed = await pc.authorial_template(
            chat_id=SIM_CHAT_X, llm=w.llm, template=mixed,
            instruction="x")
        assert got_mixed.startswith("В роли: всё готово")
        for fact in ("2026-12-23", "«Цитата»", "/help", "50 мб"):
            assert fact in got_mixed
        assert w.llm.calls


@pytest.mark.asyncio
async def test_e2_affected_real_routes_roles_and_long_authorial_part():
    """E2: long Direct, initiative, nostalgia, factcheck quote and checkup on
    real routes with A/B and neighbor-group isolation; delivered long authorial
    speech is evaluated at start/middle/end."""
    async with RealR06World() as w:
        results = await run_all_scenarios(
            w, variants=("A", "B"), include_cd=False,
            only={"P03", "D03", "D10", "I02", "I03", "N01", "F01", "F06",
                  "K01"})
        assert len(results) == 18
        bad = [r.as_dict() for r in results if not r.passed]
        assert not bad, bad[:2]

        # Delivered long authorial part: start/middle/end all present and the
        # behavioral extractor keeps the whole delivered text (no second pass).
        await w.reset()
        await w.activate("A", buyer=BUYERS["igor"], duration=3600,
                         chat_id=CHAT_X)
        long_text = (
            "Начало ответа в роли: первая мысль. "
            "Середина ответа в роли: разбираю детали. "
            "Конец ответа в роли: короткий вывод.")
        w.llm.response_text = long_text
        r = await w.feed_message(BUYERS["pavel"], "@adminbot Расскажи подробно")
        delivered = "".join(r["delivered"])
        assert delivered == long_text
        beh = _behavioral_eval_module()
        parts = beh._extract_authorial_parts(r["messages"])
        assert parts and long_text in " ".join(parts)
        segments = beh._long_segments(parts, delivered)
        assert segments["start"] and segments["middle"] and segments["end"]
        assert segments["start"] + segments["middle"] + segments["end"] == \
            delivered
        assert segments["start"].startswith("Начало")
        assert segments["end"].endswith("вывод.")
        assert "разбираю" in delivered and segments["middle"].strip()


@pytest.mark.asyncio
async def test_e3_behavioral_eval_judge_independence_identity_controls():
    """E3: same model/different client settings, matching fallback, provider
    alias and unknown identity are diagnostic only; a distinct known pair is
    independent."""
    beh = _behavioral_eval_module()

    class _Client:
        def __init__(self, model, *, base_url="https://api.example/v1",
                     fallback_model="", fallback_base_url=""):
            self._base_url = base_url
            self._chat_model = model
            if fallback_model:
                self._fallback_base_url = fallback_base_url or base_url
                self._fallback_model = fallback_model

    # Same model under different settings/client/key config -> not independent.
    same = beh._judge_independence(
        _Client("gpt-4o", base_url="https://a.example/v1"),
        _Client("gpt-4o", base_url="https://b.example/v1"))
    assert same["independent"] is False
    assert same["reason"] == "matching_model_identity"
    assert "key" not in str(same).lower()
    assert "https://" not in str(same)

    # Known provider/model-name aliases compare to the same model.
    alias = beh._judge_independence(
        _Client("openai/gpt-4o"),
        _Client("gpt-4o-2024-08-06"))
    assert alias["independent"] is False
    assert alias["reason"] == "matching_model_identity"

    # Matching fallback route is enough to invalidate independence.
    fallback = beh._judge_independence(
        _Client("gpt-4o", fallback_model="deepseek-chat"),
        _Client("claude-3-5-sonnet", fallback_model="deepseek-chat"))
    assert fallback["independent"] is False
    assert "deepseek-chat" in fallback.get("matching_models", [])

    # Unknown model identity is diagnostic only, never assumed independent.
    unknown = beh._judge_independence(_Client(""), _Client("gpt-4o"))
    assert unknown["independent"] is False
    assert unknown["reason"] == "unknown_model_identity"
    for gen, judge in (
            ("mystery-alpha", "mystery-beta"),
            ("customproxy/gpt-4o", "gpt-4o"),
            ("gpt-4o", "customproxy/claude-3-5-sonnet")):
        unrecognized = beh._judge_independence(
            _Client(gen), _Client(judge))
        assert unrecognized["independent"] is False, (gen, judge)
        assert unrecognized["reason"] == "unknown_model_identity"
    assert beh._canonical_model_name("mystery-alpha") == ""
    assert beh._canonical_model_name("customproxy/gpt-4o") == ""
    # Only exact recognized provider aliases are stripped; arbitrary
    # vertex-prefixed/custom tokens remain unknown identity.
    for exact_alias, expected in (
            ("vertex/gpt-4o", "gpt-4o"),
            ("vertex-ai/gpt-4o", "gpt-4o"),
            ("vertex_ai/llama-3.1-70b-instruct",
             "llama-3-1-70b-instruct")):
        assert beh._canonical_model_name(exact_alias) == expected
        matched = beh._judge_independence(
            _Client(exact_alias), _Client(expected))
        assert matched["independent"] is False
        assert matched["reason"] == "matching_model_identity"
    for bad_alias in (
            "vertexevil/llama-3.1-70b-instruct",
            "vertexevil/gpt-4o",
            "vertex-malicious/claude-3-5-sonnet",
            "vertex_proxy/gpt-4o",
            "vertex2/gpt-4o",
            "myvertex/gpt-4o",
            "vertex-ai-custom/gpt-4o"):
        assert beh._canonical_model_name(bad_alias) == "", bad_alias
    for gen, judge in (
            ("vertexevil/llama-3.1-70b-instruct", "gpt-4o"),
            ("vertex-malicious/claude-3-5-sonnet", "gpt-4o"),
            ("vertexevil/gpt-4o", "gpt-4o"),
            ("vertex_proxy/gpt-4o", "claude-3-5-sonnet")):
        bad_prefix = beh._judge_independence(
            _Client(gen), _Client(judge))
        assert bad_prefix["independent"] is False, (gen, judge)
        assert bad_prefix["reason"] == "unknown_model_identity"
    # Unknown fallback route also prevents an independent verdict.
    unknown_fb = beh._judge_independence(
        _Client("gpt-4o", fallback_model="mystery-reserve"),
        _Client("claude-3-5-sonnet"))
    assert unknown_fb["independent"] is False
    assert unknown_fb["reason"] == "unknown_model_identity"

    # Real public model notation (org prefixes/slashes, dotted versions,
    # hyphenated variants, Amazon Nova family) is recognized generally.
    canonical_known = {
        "meta-llama/llama-3.1-70b-instruct": "llama-3-1-70b-instruct",
        "llama-3.3-70b-versatile": "llama-3-3-70b-versatile",
        "llama3-70b": "llama3-70b",
        "qwen-max": "qwen-max",
        "qwen-plus": "qwen-plus",
        "qwq-32b": "qwq-32b",
        "qwen2.5-72b-instruct": "qwen2-5-72b-instruct",
        "amazon.nova-pro-v1": "amazon-nova-pro-v1",
        "amazon.nova-lite-v1": "amazon-nova-lite-v1",
        "amazon/nova-pro": "amazon-nova-pro",
        "o1-preview": "o1-preview",
        "o3-mini": "o3-mini",
        "models/gemini-1.5-pro-latest": "gemini-1-5-pro",
        "anthropic/claude-3-5-sonnet-20241022": "claude-3-5-sonnet",
    }
    for name, expected in canonical_known.items():
        assert beh._canonical_model_name(name) == expected, name
    assert beh._canonical_model_name("some-future-model-9") == ""
    assert beh._canonical_model_name("customproxy/gpt-4o") == ""

    # Provider/org-prefixed alias of the same known family stays matching.
    for left, right in (
            ("meta-llama/llama-3.1-70b-instruct",
             "llama-3.1-70b-instruct"),
            ("amazon.nova-pro-v1", "amazon/nova-pro-v1"),
            ("qwen-max", "qwen/qwen-max"),
            ("anthropic/claude-3-5-sonnet-20241022",
             "claude-3-5-sonnet-latest")):
        assert beh._canonical_model_name(left) == \
            beh._canonical_model_name(right), (left, right)
        matching = beh._judge_independence(_Client(left), _Client(right))
        assert matching["independent"] is False, (left, right)
        assert matching["reason"] == "matching_model_identity"

    # Distinct verified known model families are independent.
    for gen, judge in (
            ("gpt-4o", "meta-llama/llama-3.1-70b-instruct"),
            ("gpt-4o", "amazon.nova-pro-v1"),
            ("gpt-4o", "qwen-max"),
            ("meta-llama/llama-3.1-70b-instruct", "claude-3-5-sonnet"),
            ("llama-3.3-70b-versatile", "qwq-32b"),
            ("mistral-large-latest", "command-r-plus")):
        distinct_known = beh._judge_independence(
            _Client(gen), _Client(judge))
        assert distinct_known["independent"] is True, (gen, judge)
        assert distinct_known["reason"] == "distinct_known_models"

    # Distinct known models (including disjoint fallbacks) are independent.
    independent = beh._judge_independence(
        _Client("gpt-4o", fallback_model="deepseek-chat"),
        _Client("claude-3-5-sonnet"))
    assert independent["independent"] is True
    assert independent["reason"] == "distinct_known_models"

    # Scoring still treats non-independent judgement as diagnostic only.
    samples = beh._build_samples()
    for sample in samples:
        marker = f"РОЛЬ_{sample['true_role']}"
        sample.update({
            "status": "generated",
            "response": f"{marker}. Продолжение {marker}.",
            "delivered_parts": [f"{marker}. Продолжение {marker}."],
        })

    class _Judge:
        async def generate(self, messages, **kwargs):
            import json
            prompt = "\n".join(str(m.get("content") or "")
                               for m in messages)
            if str(kwargs.get("step") or "") == "judge_pair":
                left = prompt.split("LEFT:", 1)[1].split("RIGHT:", 1)[0]
                right = prompt.split("RIGHT:", 1)[1]
                role = lambda b: ("A" if "РОЛЬ_A" in b else
                                  "B" if "РОЛЬ_B" in b else "")
                return json.dumps({"left_role": role(left),
                                   "right_role": role(right)})
            role = "A" if "РОЛЬ_A" in prompt else "B"
            return json.dumps({"role": role, "confidence": 0.9})

    scored = await beh._score_samples(
        samples, _Judge(), judge_independent=False,
        judge_independence=same)
    assert scored["passed"] is False
    assert scored["diagnostic_only"] is True
    assert scored["judge_independence"]["reason"] == \
        "matching_model_identity"
