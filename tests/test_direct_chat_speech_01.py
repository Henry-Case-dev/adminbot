# -*- coding: utf-8 -*-
"""DIRECT-CHAT-SPEECH-01 — семантика пересказа, времени, предмета и адресата.

Источник: ``plans/owner_inputs/2026-12-06-direct-chat-corrective.md``
§§6, §7, §9 (приёмка §10 п. 9-11, 15).

Проверяется фактическое поведение существующих конвейеров, а не наличие
строк в промпте:

* L1 JSON → ``normalize_l1_plan`` → ``build_l2_plan_block`` / extent-блок:
  обычный пересказ не становится исследованием/отчётом, а запрошенная
  подробная хронология сохраняет research/report/detailed без усечения;
* объём извлечённого материала и глубина разбора не превращают ответ в
  формальный отчёт и не задают длину;
* временная граница запроса — существующий структурный путь: точные
  since/until/last_seconds из LLM-инструмента и локальные сутки/диапазон;
  «с утра» не подменяется произвольной фиксированной границей, а остаётся
  для структурного решения модели;
* предмет, автор, адресат и reply-родитель сохраняются; гипотеза/шутка не
  получают принудительный analysis-блок и не отменяют характер;
* заводская ревизия L1, печать и лестница миграций обновлены существующим
  механизмом (ADR-1013-3), а не скрыты.

TEST-LIFECYCLE: CONTRACT owner=DIRECT-CHAT-SPEECH-01
"""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from services import chat_prompts as cp  # noqa: E402
from services import direct_l1 as l1  # noqa: E402
from services import evidence_policy as ep  # noqa: E402
from services import prompt_migrations as pm  # noqa: E402
from services import prompt_registry as pr  # noqa: E402
from services import response_extent as rext  # noqa: E402
from services.tool_router import (  # noqa: E402
    _history_parse_time_window,
    extract_history_window,
    resolve_history_window_at,
)

TS = 1704067200  # 2024-01-01 00:00 UTC (Monday)


def _plan(**kwargs) -> l1.L1Plan:
    base = dict(action="reply", extent="normal", structure="answer",
                delivery_hint="plain")
    base.update(kwargs)
    plan = l1.normalize_l1_plan(base)
    assert plan is not None
    return plan


def _flat(text: str) -> str:
    return " ".join(str(text).split())


# ── §6: пересказ ≠ исследование; подробная хронология сохраняется ────────────

def test_ordinary_recap_is_natural_summary_not_research():
    plan = _plan(response_act="summarization", structure="summary",
                 extent="compact",
                 final_goal="пересказать, что было в чате")
    assert plan.response_act == "summarization"
    assert plan.structure == "summary"
    assert plan.extent == "compact"
    # Это не исследование и не обязательный отчёт.
    assert l1.analysis_directive_needed(plan) is False
    assert l1.delta_instruction_needed(plan) is False
    assert plan.is_longform() is False
    assert l1.plan_response_mode(plan) != "deep_research"

    extent = rext.render_extent_block(plan.to_response_plan())
    assert "КОМПАКТНО" in extent
    assert "выжимка" in extent
    assert "ПОДРОБНО" not in extent and "отчёт" not in extent

    block = l1.build_l2_plan_block(plan)
    flat = _flat(block)
    assert "смысловой акт ответа: summarization" in flat
    assert "цель хода: пересказать, что было в чате" in flat
    # Пересказу не подкладывается analysis-директива.
    assert "как разбирать:" not in flat
    # Время подаётся понятно; UTC/служебные метки без необходимости не нужны.
    assert "время в ответе:" in flat
    assert "не вставляй UTC" in flat


def test_requested_detailed_chronology_keeps_research_report_without_caps():
    plan = _plan(response_act="research", structure="report",
                 extent="detailed",
                 final_goal="подробная хронология событий за период")
    assert plan.response_act == "research"
    assert plan.structure == "report"
    assert plan.extent == "detailed"
    assert plan.is_longform() is True
    assert l1.analysis_directive_needed(plan) is True
    assert l1.delta_instruction_needed(plan) is True
    assert l1.plan_response_mode(plan) == "deep_research"

    extent = rext.render_extent_block(plan.to_response_plan())
    assert "ПОДРОБНО" in extent
    assert "отчёт" in extent
    # Никаких заранее заданных потолков событий/абзацев/символов.
    flat = _flat(extent)
    for cap in ("максимум", "не более", "не менее", "лимит"):
        assert cap not in flat

    block = l1.build_l2_plan_block(plan, include_analysis=True,
                                   include_delta=True)
    flat_block = _flat(block)
    assert "смысловой акт ответа: research" in flat_block
    assert "цель хода: подробная хронология событий за период" in flat_block
    assert "как разбирать:" in flat_block and "как подать разбор:" in flat_block
    # Точная хронология сохраняет точность и атрибуцию.
    assert "при точной хронологии сохраняй точность времени" in flat_block


def test_retrieval_volume_does_not_turn_recap_into_report():
    """Объём нужного материала — вход, а не форма ответа."""
    plan = _plan(response_act="summarization", structure="summary",
                 extent="compact",
                 capabilities_needed=("get_recent_history",),
                 final_goal="кратко пересказать события")
    assert plan.response_act == "summarization"
    assert plan.structure == "summary"
    assert plan.extent == "compact"
    assert l1.analysis_directive_needed(plan) is False
    assert l1.plan_response_mode(plan) != "deep_research"
    assert "ПОДРОБНО" not in rext.render_extent_block(plan.to_response_plan())


def test_recap_plus_factcheck_keeps_two_distinguishable_phases():
    mixed = _plan(response_act="summarization", structure="summary",
                  extent="detailed", final_goal="пересказ и проверка",
                  external_claims=[{"entity": "модель X", "relation": "spec",
                                    "metric": "частота"}])
    assert mixed.response_act == "summarization"
    assert mixed.structure == "summary"
    assert len(mixed.external_claims) == 1
    decision = ep.evaluate_evidence_need(
        plan=mixed, task_kind="summarization",
        explicit=ep.ExplicitRequest(),
        supplied=ep.SuppliedSources(text="Иван: 5 ГГц.",
                                    transformed_only=True),
        runtime_state=ep.RuntimeState())
    assert decision.required is True
    assert decision.note == "external_claims"

    pure = _plan(response_act="summarization", structure="summary",
                 extent="compact", final_goal="только пересказ")
    quiet = ep.evaluate_evidence_need(
        plan=pure, task_kind="summarization",
        explicit=ep.ExplicitRequest(),
        supplied=ep.SuppliedSources(text="Иван: 5 ГГц.",
                                    transformed_only=True),
        runtime_state=ep.RuntimeState())
    assert quiet.required is False


# ── §7: границы времени — существующий структурный путь ─────────────────────

def test_structured_time_window_uses_exact_request_bounds():
    bounds, reason = _history_parse_time_window(
        {"since": "2023-12-31T12:00:00Z",
         "until": "2024-01-01T00:00:00Z"}, now=TS)
    assert reason == ""
    assert bounds == (1704024000, TS)

    last, reason = _history_parse_time_window({"last_seconds": 7200}, now=TS)
    assert reason == ""
    assert last == (TS - 7200, TS)

    # Кривое окно — явный отказ, а не произвольная подстановка.
    bad, reason = _history_parse_time_window({}, now=TS)
    assert bad is None and reason == "invalid_time_window"


def test_history_tool_teaches_exact_local_period_not_fixed_morning():
    """LLM-структурный путь получает границы из локального времени чата."""
    from services.tool_schemas import TOOL_GET_RECENT_HISTORY
    desc = TOOL_GET_RECENT_HISTORY["function"]["description"].casefold()
    assert "actual local period" in desc
    assert "chat_time_context" in desc
    assert "fixed morning boundary" in desc
    assert "since/until" in desc and "last_seconds" in desc


def test_natural_morning_is_not_replaced_by_arbitrary_fixed_range():
    # «с утра»/«утром» не разбираются закрытой грамматикой на фиксированную
    # границу: решение остаётся за существующим LLM-структурным путём.
    assert extract_history_window("что было с утра") is None
    assert extract_history_window("утром") is None
    # В каноне нет универсальной фиксированной границы утра.
    low = cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT.casefold()
    for marker in ("06:00", "09:00", "6 утра", "9 утра", "с утра"):
        assert marker not in low, marker


def test_local_day_and_period_bounds_follow_chat_timezone():
    spec = extract_history_window("вчера")
    assert spec is not None and spec.kind == "local_day"
    berlin = resolve_history_window_at(spec, as_of=TS,
                                       timezone="Europe/Berlin")
    tokyo = resolve_history_window_at(spec, as_of=TS, timezone="Asia/Tokyo")
    # 2024-01-01 00:00 UTC = 01:00 Berlin = 09:00 Tokyo; «вчера» — локальные
    # сутки до этой даты, разные в разных зонах.
    assert (berlin["from"], berlin["to"]) == (1703977200, 1704063599)
    assert (tokyo["from"], tokyo["to"]) == (1703948400, 1704034799)

    # Явный локальный интервал сохраняется как запрошен.
    spec = extract_history_window("вчера с 9 до 12")
    assert spec is not None
    assert spec.from_hm == (9, 0) and spec.to_hm == (12, 0)
    resolved = resolve_history_window_at(spec, as_of=TS,
                                        timezone="Europe/Berlin")
    assert resolved["from"] < resolved["to"] < TS


def test_requested_period_is_not_shortened_to_a_shorter_answer():
    spec = extract_history_window("за 3 дня")
    assert spec is not None and spec.kind == "duration"
    resolved = resolve_history_window_at(spec, as_of=TS, timezone="UTC")
    assert resolved["to"] - resolved["from"] == 3 * 86400

    spec = extract_history_window("последние 2 часа")
    assert spec is not None and spec.kind == "duration"
    resolved = resolve_history_window_at(spec, as_of=TS, timezone="UTC")
    assert resolved["to"] - resolved["from"] == 2 * 3600


# ── §9: предмет, автор, адресат, reply-родитель; шутка/гипотеза ─────────────

def test_reply_subject_and_target_reach_writer_plan():
    plan = _plan(response_act="answer", structure="answer", extent="compact",
                 delivery="reply", target_message_id=42, target_user_id=7,
                 final_goal="ответить Кириллу на его сообщение")
    assert l1.reply_binding_requested(plan) is True
    block = l1.build_l2_plan_block(plan, include_delivery=True)
    flat = _flat(block)
    assert "Telegram-reply на сообщение [msg:42]" in flat
    assert "прямым ответом именно на это сообщение" in flat
    assert "цель хода: ответить Кириллу" in flat

    addressed = _plan(response_act="answer", structure="answer",
                      extent="compact", target_user_id=7,
                      final_goal="ответить Кириллу без reply-привязки")
    block = l1.build_l2_plan_block(addressed, include_delivery=True)
    flat = _flat(block)
    assert "смысловой адресат: [user:7]" in flat
    assert "технической reply-привязки у реплики нет" in flat


def test_third_party_and_joke_are_not_forced_into_analysis():
    # Обсуждение третьего лица: разбор остаётся разбором, а не рассуждением
    # о боте; ответ не получает принудительный «серьёзный» шаблон сверх плана.
    plan = _plan(response_act="research", structure="answer", extent="normal",
                 final_goal="разобрать слова третьего участника")
    assert plan.response_act == "research"
    assert l1.analysis_directive_needed(plan) is True

    joke = _plan(response_act="banter", structure="chat", extent="compact",
                 tone="playful", comic_strategy="literalism",
                 final_goal="пошутить над ситуацией")
    assert l1.analysis_directive_needed(joke) is False
    flat = _flat(l1.build_l2_plan_block(joke))
    assert "приём юмора: literalism" in flat
    assert "как разбирать:" not in flat
    assert "тон: playful" in flat


def test_subject_semantics_is_in_canon_and_core_is_unchanged():
    canon = cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert cp._DIRECT_L1_SUBJECT_SC15 in canon
    flat = _flat(cp._DIRECT_L1_SUBJECT_SC15)
    assert "автора высказывания, адресата" in flat
    assert "не приписывай их боту или собеседнику" in flat
    assert "не автоматически о боте или собеседнике" in flat
    assert "шутка не становится запретной темой" in flat.casefold()
    # Авторская личность не менялась: печать Core прежняя.
    assert pr.FACTORY_REVISION_SEALS["core.personality"] == (
        "asap-core-full-v4", "5597c09dd5f8")
    assert pr.FACTORY_REVISION_SEALS["core.personality.compact"] == (
        "asap-core-compact-v4", "8dbb8c10ddc6")


# ── Реестр/лестница: правка не «висит» мимо заводской ревизии ────────────────

def test_factory_revision_seal_and_migration_ladder_updated():
    label, seal = pr.FACTORY_REVISION_SEALS["direct.base.l1_planner"]
    assert label == "l1-planner-residual-limits-01"
    assert seal == pr.sha12(cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT)
    assert pr.FACTORY_REVISION_LABELS["direct.base.l1_planner"] == label
    assert pr.seal_integrity() == {}
    assert pr.factory_set_fingerprint() == pr.FACTORY_SET_SHA256_12

    key = "prompts.direct_l1_planner_system_prompt"
    steps = pm.PROMPT_MIGRATIONS[key]
    assert steps[0] == (cp.PREV_DIRECT_L1_PLANNER_SC19,
                        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT)
    assert (cp.PREV_DIRECT_L1_PLANNER_JUDGMENT_01,
            cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) in steps
    rollback = pm.ROLLBACK_MIGRATIONS[key]
    assert rollback[0] == (
        cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT,
        cp.PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01)
    assert rollback[1] == (
        cp.PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01,
        cp.PREV_DIRECT_L1_PLANNER_SC19)
    assert rollback[2] == (cp.PREV_DIRECT_L1_PLANNER_SC19,
                           cp.PREV_DIRECT_L1_PLANNER_SC18)
    assert rollback[3] == (cp.PREV_DIRECT_L1_PLANNER_SC18,
                           cp.PREV_DIRECT_L1_PLANNER_SC17)
    assert rollback[4] == (cp.PREV_DIRECT_L1_PLANNER_SC17,
                           cp.PREV_DIRECT_L1_PLANNER_SC16)
    # Прежние ступени целы: правка не переписала историю.
    assert (cp.PREV_DIRECT_L1_PLANNER_SC14,
            cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) in steps
    assert (cp.PREV_DIRECT_L1_PLANNER_EVR6,
            cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) in steps
    # Сломанная печать должна падать, а не молча пропускаться.
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_SC16) != seal


# ── DCS-F1: стартовая активация сохраняет авторскую редакцию ────────────────

def test_activation_plan_preserves_manual_and_upgrades_known_factory():
    """Провенанс-граница: manual сохраняется, известный заводской апгрейдится."""
    preserved = pr.activation_plan(
        code_label="new-label", sealed_sha="seal", text_sha12="seal",
        applied_factory_revision="fac:old", has_import=True,
        active_manual=True)
    assert preserved.action == pr.PLAN_PRESERVE_ACTIVE
    assert (preserved.kind, preserved.outcome, preserved.reason) == (
        "deploy_activate", "skipped_same", "factory_superseded_manual")

    upgraded = pr.activation_plan(
        code_label="new-label", sealed_sha="seal", text_sha12="seal",
        applied_factory_revision="fac:old", has_import=True,
        active_manual=False)
    assert upgraded.action == pr.PLAN_ACTIVATE
    assert (upgraded.kind, upgraded.outcome, upgraded.reason) == (
        "deploy_activate", "applied", "new_factory_revision")


@pytest.mark.asyncio
async def test_startup_new_label_preserves_authored_global_l1(monkeypatch):
    """bot.py:2069 → migrate_prompt_canons: authored global L1 не перетирается.

    Реальный стартовый путь: сначала cutover предыдущей заводской ревизии,
    затем авторская правка через журнал, затем новая заводская метка.
    Активным остаётся авторский текст; новая заводская ревизия — в истории;
    повторный старт — истинный no-op.
    """
    from services import prompt_factory as pf
    from services import prompt_release_policy as rp
    from tests.test_evol016_prompt_activation import FactoryEdition, FakeCache

    block = "direct.base.l1_planner"
    key = "prompts.direct_l1_planner_system_prompt"
    actual_text = pr.factory_text(block)
    actual_label = pr.FACTORY_REVISION_LABELS[block]
    edition = FactoryEdition(monkeypatch)
    journal = rp.MemoryPromptJournal()
    monkeypatch.setattr(rp, "default_journal", lambda cache=None: journal)
    cache = FakeCache()
    try:
        edition.set_edition(block, "l1-planner-request-kind",
                            cp.PREV_DIRECT_L1_PLANNER_SC15)
        await pm.migrate_prompt_canons(cache)
        custom = ("Owner-authored planner: preserve this exact text and its "
                  "independent persona data.")
        await rp.write_versioned_value(block, custom, cache=cache,
                                       store=journal, actor="owner")
        edition.set_edition(block, actual_label, actual_text)
        report = await pm.migrate_prompt_canons(cache)
        assert cache.values[key] == custom
        assert report.get(key) == "same"
        # Авторская редакция осталась в истории, заводская ревизия тоже.
        bodies = {r.body for r in journal.revisions.values()
                  if r.block_id == block}
        assert custom in bodies and actual_text in bodies
        # Указатель применённой метки сдвинут: повторный старт — no-op.
        before = len(journal.activations)
        await pm.migrate_prompt_canons(cache)
        assert cache.values[key] == custom
        assert len(journal.activations) == before
    finally:
        pr.set_release_policy_active(False)
        pf._HISTORY_FROZEN = False
        pr.reset_cache()


@pytest.mark.asyncio
async def test_startup_new_label_upgrades_pristine_factory_l1(monkeypatch):
    """Известный заводской канон апгрейдится новой меткой (не заморожен)."""
    from services import prompt_factory as pf
    from services import prompt_release_policy as rp
    from tests.test_evol016_prompt_activation import FactoryEdition, FakeCache

    block = "direct.base.l1_planner"
    key = "prompts.direct_l1_planner_system_prompt"
    actual_text = pr.factory_text(block)
    actual_label = pr.FACTORY_REVISION_LABELS[block]
    old_text = cp.PREV_DIRECT_L1_PLANNER_SC15
    edition = FactoryEdition(monkeypatch)
    journal = rp.MemoryPromptJournal()
    monkeypatch.setattr(rp, "default_journal", lambda cache=None: journal)
    cache = FakeCache()
    try:
        edition.set_edition(block, "l1-planner-request-kind", old_text)
        await pm.migrate_prompt_canons(cache)
        assert cache.values[key] == old_text
        edition.set_edition(block, actual_label, actual_text)
        report = await pm.migrate_prompt_canons(cache)
        assert report.get(key) == "updated"
        assert cache.values[key] == actual_text
    finally:
        pr.set_release_policy_active(False)
        pf._HISTORY_FROZEN = False
        pr.reset_cache()


# ── DCS-F1/F2: стартовая активация и общий character.core ───────────────────

@pytest.mark.asyncio
async def test_startup_chat_manual_known_canon_is_preserved(monkeypatch):
    """F1: chat manual revision с байтами известного канона сохраняется.

    Реальный startup path: предыдущая заводская метка → сохранённая в чате
    редакция с байтами PREV_DIRECT_L1_PLANNER_SC15 (known canon) → новая
    метка. Chat-провенанс не должен отбрасываться из-за known-canon
    исключения, которое относится только к global pristine factory.
    """
    from services import prompt_factory as pf
    from services import prompt_release_policy as rp
    from tests.test_evol016_prompt_activation import FactoryEdition, FakeCache

    block = "direct.base.l1_planner"
    key = "prompts.direct_l1_planner_system_prompt"
    chat_id = 777
    actual_text = pr.factory_text(block)
    actual_label = pr.FACTORY_REVISION_LABELS[block]
    edition = FactoryEdition(monkeypatch)
    journal = rp.MemoryPromptJournal()
    monkeypatch.setattr(rp, "default_journal", lambda cache=None: journal)
    cache = FakeCache()
    try:
        edition.set_edition(block, "l1-planner-request-kind",
                            cp.PREV_DIRECT_L1_PLANNER_SC15)
        await pm.migrate_prompt_canons(cache)
        await rp.write_versioned_value(
            block, cp.PREV_DIRECT_L1_PLANNER_SC15, scope="chat",
            chat_id=chat_id, cache=cache, store=journal, actor="owner")
        notified_before = len(journal.notified_chats)
        edition.set_edition(block, actual_label, actual_text)
        await pm.migrate_prompt_canons(cache)
        # Chat override цел (байты known canon), global обновился.
        assert journal.chat_overrides[chat_id][key] == \
            cp.PREV_DIRECT_L1_PLANNER_SC15
        assert cache.values[key] == actual_text
        assert len(journal.notified_chats) == notified_before
        rows = [a for a in journal.activations
                if a.block_id == block and a.scope == "chat"
                and a.chat_id == chat_id
                and a.detail_code == "factory_superseded_manual"]
        assert len(rows) == 1
        assert rows[0].outcome == "skipped_same"
    finally:
        pr.set_release_policy_active(False)
        pf._HISTORY_FROZEN = False
        pr.reset_cache()


@pytest.mark.asyncio
@pytest.mark.parametrize("stringify_override", [False, True])
async def test_core_doc_field_chat_override_survives_new_label(
        monkeypatch, stringify_override):
    """F2: chat-scope character.core (doc-field) сохраняется и не роняет старт.

    Один документ `character.core` обслуживает core.personality и
    core.personality.compact. Авторское full_text через chat-override должно
    пережить новую метку обоих блоков; compact-сосед не снимает весь документ.
    Проверяются и dict (PG/memory), и JSON-строка (stringified store).
    """
    import json

    from services import prompt_factory as pf
    from services import prompt_release_policy as rp
    from tests.test_evol016_prompt_activation import FactoryEdition, FakeCache

    full_block = "core.personality"
    compact_block = "core.personality.compact"
    key = "character.core"
    chat_id = 778
    owner_full = "OWNER FULL CORE TEXT"
    edition = FactoryEdition(monkeypatch)
    journal = rp.MemoryPromptJournal()
    monkeypatch.setattr(rp, "default_journal", lambda cache=None: journal)
    cache = FakeCache()
    try:
        edition.set_edition(full_block, "core-full-old", "OLD FULL CORE")
        edition.set_edition(compact_block, "core-compact-old",
                            "OLD COMPACT CORE")
        await rp.apply_release(cache, release_id="cutover", store=journal,
                               blocks=[full_block, compact_block])
        await rp.write_versioned_value(
            full_block, owner_full, scope="chat", chat_id=chat_id,
            cache=cache, store=journal, actor="owner")
        if stringify_override:
            doc = journal.chat_overrides[chat_id][key]
            journal.chat_overrides[chat_id][key] = json.dumps(doc)
        notified_before = len(journal.notified_chats)
        edition.set_edition(full_block, "core-full-new", "NEW FULL CORE")
        edition.set_edition(compact_block, "core-compact-new",
                            "NEW COMPACT CORE")
        # Не должно быть AttributeError/rollback на startup path.
        await rp.apply_release(cache, release_id="deploy", store=journal,
                               blocks=[full_block, compact_block])
        doc = journal.chat_overrides[chat_id][key]
        if isinstance(doc, str):
            doc = json.loads(doc)
        assert isinstance(doc, dict)
        assert doc["full_text"] == owner_full
        assert len(journal.notified_chats) == notified_before
        rows = [a for a in journal.activations
                if a.scope == "chat" and a.chat_id == chat_id
                and a.detail_code == "factory_superseded_manual"]
        assert {a.block_id for a in rows} == {full_block, compact_block}
        assert all(a.outcome == "skipped_same" for a in rows)
    finally:
        pr.set_release_policy_active(False)
        pf._HISTORY_FROZEN = False
        pr.reset_cache()


# ── DCS-F2: явный time_window не подменяется широкой пред-выборкой ─────────

@pytest.mark.asyncio
async def test_explicit_model_time_window_overrides_broad_turn_presample():
    """get_recent_history: explicit since/until важнее широкой «сегодня».

    Реальный consumer: `_capture_turn_history_sample` фиксирует широкий
    local_day, затем модель передаёт точный time_window. Старый диапазон не
    имеет права молча подменить запрошенный период и вернуть строку вне него.
    """
    from unittest.mock import AsyncMock, patch

    from services.tool_router import ToolContext, parse_history_sample
    from tests.test_p0_hc_temporal import _service
    from tests.test_p0_history_depth_round1029 import CHAT_ID, _make_db

    now = 1711886400          # 2024-03-31 12:00Z (14:00 Berlin, CEST)
    since = 1711873800        # 2024-03-31 08:30Z (10:30 Berlin)
    db = await _make_db([(1711845000, "OUTSIDE_REQUEST_0130_LOCAL"),
                         (1711875600, "INSIDE_REQUEST_1100_LOCAL")])
    try:
        svc = _service(db)
        router = svc.tool_router
        query = "что было сегодня после 10:30?"
        with patch.object(router, "_chat_timezone",
                          AsyncMock(return_value="Europe/Berlin")):
            bound = await svc._capture_turn_history_sample(CHAT_ID, query, now)
        assert bound is not None
        assert bound.get("window_kind") == "time_range"
        assert int(bound["window_from"]) < since
        args = {"time_window": {"since": "2024-03-31T08:30:00Z",
                                "until": "2024-03-31T12:00:00Z"}}
        ctx = ToolContext(CHAT_ID, query)
        ctx.turn_as_of = now
        ctx.history_sample = bound
        out = await router.dispatch("get_recent_history", args, ctx)
        header = parse_history_sample(out)
        assert header is not None
        assert int(header["window_from"]) == since
        assert int(header["window_to"]) == now
        assert "OUTSIDE_REQUEST" not in out
        assert "INSIDE_REQUEST" in out

        # Контроль без широкой пред-выборки — тот же точный период.
        control_ctx = ToolContext(CHAT_ID, query)
        control_ctx.turn_as_of = now
        control = await router.dispatch("get_recent_history", args,
                                        control_ctx)
        control_header = parse_history_sample(control)
        assert control_header is not None
        assert int(control_header["window_from"]) == since
        assert int(control_header["window_to"]) == now
        assert "OUTSIDE_REQUEST" not in control
        assert "INSIDE_REQUEST" in control
    finally:
        await db.db.close()
