"""MODEL-ROUTING-UX-01 §0.2–0.3: индивидуальные текстовые назначения.

Контракт, который проверяется здесь:
  * единый реестр стадий (`TEXT_TASKS`) — единственный источник для runtime,
    read-API и редактора; роль стадии определяет наследование группы
    (Writer → основная, все внутренние стадии → служебная);
  * `resolve_task_text_profiles` строит фактическую цепочку
    «индивидуальная → общая группа» без дублей;
  * сохранённые специализированные подключения (direct_l1/intel_*/summary_*)
    сохраняют приоритет, а ссылочный override описывает выбор существующего
    профиля, не создавая второй конфигурационный источник;
  * `plan_text_task_assignment` готовит точные записи и честно отклоняет
    некорректный выбор до записи.
"""
from __future__ import annotations

import json

import pytest

from services import direct_l1
from services import model_slots


def _base_values(overrides=None):
    values = {
        "models.llm_base_url": "https://answers.example/v1",
        "models.llm_model_name": "answers-main",
        "keys.llm_api_key": "answers-key",
        "models.llm_fallback_base_url": "https://answers-fb.example/v1",
        "models.llm_fallback_model": "answers-reserve",
        "keys.llm_fallback_api_key": "answers-fb-key",
        "models.service_primary_base_url": "https://service.example/v1",
        "models.service_primary_model_name": "service-main",
        "keys.service_primary_api_key": "service-key",
    }
    values.update(overrides or {})
    return values


def _patch_hot(monkeypatch, values):
    monkeypatch.setattr(
        model_slots.hot, "get",
        lambda key, default=None: values.get(key, default))


def _models(chain):
    return [profile.model for profile in chain]


def test_registry_has_unique_stage_ids_and_role_contract():
    ids = [task[0] for task in model_slots.TEXT_TASKS]
    assert len(ids) == len(set(ids))
    roles = {task[0]: task[4] for task in model_slots.TEXT_TASKS}
    # §0.2: явный финальный Writer наследует основную группу.
    assert roles["direct.writer"] == "answers"
    assert roles["summary.l2"] == "answers"
    # Внутренние стадии наследуют служебную группу.
    for task_id in ("direct.l1", "direct.react", "direct.history",
                    "summary.l1", "intel.history", "intel.background",
                    "intel.reflection", "factcheck.analysis",
                    "checkup.research", "dream.consolidation",
                    "mca.episodes", "memory.compress"):
        assert roles[task_id] == "service"
    for task_id, label, group, description, role, prefix, inherits in \
            model_slots.TEXT_TASKS:
        assert label and group and description
        assert role in {"answers", "service"}
        assert not inherits or inherits in {task[0] for task in
                                            model_slots.TEXT_TASKS}
        if prefix:
            keys = model_slots.legacy_task_keys(prefix)
            assert keys["base_url"] == f"models.{prefix}_base_url"
            assert keys["model"] == f"models.{prefix}_model_name"
            assert keys["secret"] == f"keys.{prefix}_api_key"


def test_writer_inherits_answers_and_service_stage_inherits_service(
        monkeypatch):
    values = _base_values({
        "models.service_reserve_base_url": "https://service-fb.example/v1",
        "models.service_reserve_model_name": "service-reserve",
        "keys.service_reserve_api_key": "service-fb-key",
    })
    _patch_hot(monkeypatch, values)

    writer = model_slots.resolve_task_text_profiles("direct.writer")
    assert _models(writer) == ["answers-main", "answers-reserve"]

    service = model_slots.resolve_task_text_profiles("direct.react")
    assert _models(service) == ["service-main", "service-reserve",
                                "answers-main", "answers-reserve"]
    # Стадия без собственного назначения не материализует override.
    assert model_slots.resolve_task_override_profiles("direct.react") is None


def test_reference_override_precedes_shared_group_and_deduplicates(
        monkeypatch):
    values = _base_values({
        "models.text_task_routes": json.dumps({
            "direct.react": {"mode": "own", "primary": "service.primary",
                            "reserve": "answers.primary"},
            "direct.writer": {"mode": "own", "primary": "answers.reserve"},
        }),
    })
    _patch_hot(monkeypatch, values)

    react = model_slots.resolve_task_text_profiles("direct.react")
    assert _models(react) == ["service-main", "answers-main",
                              "answers-reserve"]

    writer = model_slots.resolve_task_text_profiles("direct.writer")
    # Индивидуальная Writer-модель первая, затем общая цепочка ответов.
    assert _models(writer) == ["answers-reserve", "answers-main"]


def test_saved_specialized_connection_keeps_priority(monkeypatch):
    values = _base_values({
        "models.intel_history_base_url": "https://memory.example/v1",
        "models.intel_history_model_name": "memory-model",
        "keys.intel_history_api_key": "memory-key",
    })
    _patch_hot(monkeypatch, values)

    chain = model_slots.resolve_task_text_profiles("intel.history")
    assert _models(chain) == ["memory-model", "service-main",
                              "answers-main", "answers-reserve"]
    assert chain[0].source == "intel_history"
    assert model_slots.resolve_task_override_profiles("intel.history")


def test_direct_l1_dedicated_key_never_moves_to_another_endpoint(
        monkeypatch):
    values = _base_values({
        "models.direct_l1_base_url": "https://other-provider.example/v1",
        "models.direct_l1_model_name": "l1-model",
    })
    _patch_hot(monkeypatch, values)

    # Неполный слот (нет своего ключа) не активируется и не смешивается с
    # ключом другого провайдера: стадия честно идёт общей служебной цепочкой.
    slot = direct_l1.resolve_l1_model()
    assert slot.dedicated is False
    assert slot.base_url == "https://service.example/v1"
    assert slot.api_key == "service-key"     # чужой ключ не переносится
    chain = model_slots.resolve_task_text_profiles("direct.l1")
    assert chain[0].base_url == "https://service.example/v1"

    # Тот же адрес, что у основной модели: ключ этого endpoint'а легитимен,
    # слот снова полноценный и имеет приоритет.
    values["models.direct_l1_base_url"] = values["models.llm_base_url"]
    _patch_hot(monkeypatch, values)
    slot = direct_l1.resolve_l1_model()
    assert slot.api_key == "answers-key"
    assert slot.dedicated is True
    assert slot.source == "l1"


def test_direct_l1_without_saved_connection_uses_service_chain(monkeypatch):
    """Регрессия review-r1: L1 обязан идти служебной цепочкой."""
    _patch_hot(monkeypatch, _base_values())

    slot = direct_l1.resolve_l1_model()
    assert slot.dedicated is False
    assert slot.source == "service"
    assert slot.model == "service-main"
    assert _models(slot.profiles) == ["service-main", "answers-main",
                                      "answers-reserve"]

    # Пост-L1 нога не выбирает специализированное подключение повторно.
    post = direct_l1.resolve_l1_model(include_direct=False)
    assert _models(post.profiles) == _models(slot.profiles)


def test_registry_view_exposes_truthful_source_and_hides_secrets(
        monkeypatch):
    values = _base_values({
        "models.text_task_routes": json.dumps({
            "direct.react": {"mode": "own", "primary": "service.primary"}}),
        "models.intel_bg_base_url": "https://bg.example/v1",
        "models.intel_bg_model_name": "bg-model",
        "keys.intel_bg_api_key": "bg-secret-key",
    })
    _patch_hot(monkeypatch, values)

    tasks = {task["id"]: task for task in
             model_slots.collect_text_task_routing()}
    assert tasks["direct.react"]["source"] == "own"
    assert tasks["direct.react"]["source_label"] == "Своя модель"
    assert tasks["intel.background"]["source"] == "legacy"
    assert tasks["direct.writer"]["source"] == "inherited"
    assert tasks["direct.writer"]["source_label"] == \
        "Наследует основную модель"
    assert tasks["direct.l1"]["source_label"] == "Наследует служебную модель"
    assert [p["model"] for p in tasks["direct.writer"]["chain"]] == \
        ["answers-main", "answers-reserve"]
    # Собственное подключение не предлагается самому себе в выборе.
    assert "intel_bg" not in [c["id"] for c in
                              tasks["intel.background"]["choices"]]
    assert "answers.primary" in [c["id"] for c in
                                 tasks["intel.background"]["choices"]]
    serialized = repr(tasks)
    for secret in ("answers-key", "answers-fb-key", "service-key",
                   "bg-secret-key"):
        assert secret not in serialized
    assert tasks["intel.background"]["legacy"]["secret_last4"] == "-key"


def test_plan_reference_override_writes_single_config_source(monkeypatch):
    _patch_hot(monkeypatch, _base_values())

    entries = model_slots.plan_text_task_assignment(
        "direct.writer", {"mode": "own", "primary": "answers.reserve"})
    assert entries == [{
        "key": "models.text_task_routes",
        "value": json.dumps({"direct.writer": {
            "mode": "own", "primary": "answers.reserve"}},
            ensure_ascii=False, sort_keys=True),
        "category": "models",
    }]

    reset = model_slots.plan_text_task_assignment("direct.writer",
                                                  {"mode": "inherit"})
    assert reset == []


def test_plan_saved_connection_is_edited_in_place_and_reset_clears_it(
        monkeypatch):
    values = _base_values({
        "models.intel_reflection_base_url": "https://old.example/v1",
        "models.intel_reflection_model_name": "old-model",
        "models.intel_reflection_display_name": "Старое имя",
        "keys.intel_reflection_api_key": "old-key",
    })
    _patch_hot(monkeypatch, values)

    # P0 25.12.2026: смена host без нового ключа отклоняется — сохранённый
    # секрет прежнего провайдера не передаётся новому серверу.
    with pytest.raises(ValueError, match="новый ключ"):
        model_slots.plan_text_task_assignment(
            "intel.reflection",
            {"mode": "own", "base_url": "https://new.example/v1",
             "model": "new-model", "display_name": "Новое имя"})

    entries = model_slots.plan_text_task_assignment(
        "intel.reflection",
        {"mode": "own", "base_url": "https://new.example/v1",
         "model": "new-model", "display_name": "Новое имя",
         "secret": "new-key"})
    written = {entry["key"]: entry["value"] for entry in entries}
    assert written == {
        "models.intel_reflection_base_url": "https://new.example/v1",
        "models.intel_reflection_model_name": "new-model",
        "models.intel_reflection_display_name": "Новое имя",
        "keys.intel_reflection_api_key": "new-key",
    }
    assert all(entry["category"] in {"models", "keys"} for entry in entries)

    reset = model_slots.plan_text_task_assignment("intel.reflection",
                                                 {"mode": "inherit"})
    assert {entry["key"]: entry["value"] for entry in reset} == {
        "models.intel_reflection_base_url": "",
        "models.intel_reflection_model_name": "",
        "models.intel_reflection_display_name": "",
        "keys.intel_reflection_api_key": "",
    }


def test_plan_rejects_unknown_profile_reserve_rules_and_missing_key(
        monkeypatch):
    _patch_hot(monkeypatch, _base_values())

    with pytest.raises(ValueError, match="настроенное подключение"):
        model_slots.plan_text_task_assignment(
            "direct.react", {"mode": "own", "primary": "missing.profile"})
    with pytest.raises(ValueError, match="должны различаться"):
        model_slots.plan_text_task_assignment(
            "direct.writer", {"mode": "own", "primary": "answers.primary",
                              "reserve": "answers.primary"})
    # Стадия с собственным сохранённым подключением не принимает ссылочный
    # выбор профиля — оба способа одновременно не смешиваются.
    values = _base_values({
        "models.direct_l1_base_url": "https://old.example/v1",
        "models.direct_l1_model_name": "old-model",
        "keys.direct_l1_api_key": "old-key",
    })
    _patch_hot(monkeypatch, values)
    with pytest.raises(ValueError, match="собственное подключение"):
        model_slots.plan_text_task_assignment(
            "direct.l1", {"mode": "own", "primary": "answers.primary"})
    # Без сохранённого спецподключения ссылочный выбор доступен; резерв L1
    # отклоняется, потому что ladder планировщика не имеет reserve-ноги.
    _patch_hot(monkeypatch, _base_values())
    entries = model_slots.plan_text_task_assignment(
        "direct.l1", {"mode": "own", "primary": "answers.primary"})
    assert json.loads(entries[0]["value"]) == {
        "direct.l1": {"mode": "own", "primary": "answers.primary"}}
    with pytest.raises(ValueError, match="резерв не поддерживается"):
        model_slots.plan_text_task_assignment(
            "direct.l1", {"mode": "own", "primary": "answers.primary",
                          "reserve": "service.primary"})
    with pytest.raises(ValueError, match="неизвестная задача"):
        model_slots.plan_text_task_assignment("nope", {"mode": "inherit"})

    # Специализированное подключение без сохранённого ключа требует ключ.
    values = _base_values({
        "models.intel_bg_base_url": "https://old.example/v1",
        "models.intel_bg_model_name": "old-model",
    })
    _patch_hot(monkeypatch, values)
    with pytest.raises(ValueError, match="ключ"):
        model_slots.plan_text_task_assignment(
            "intel.background",
            {"mode": "own", "base_url": "https://old.example/v1",
             "model": "old-model"})

    # Смешивать ссылочный выбор и собственное подключение нельзя.
    with pytest.raises(ValueError, match="собственное подключение"):
        model_slots.plan_text_task_assignment(
            "intel.background",
            {"mode": "own", "base_url": "https://old.example/v1",
             "model": "old-model", "secret": "k",
             "primary": "answers.primary"})


def test_service_role_reset_clears_only_service_profiles(monkeypatch):
    values = _base_values({
        "models.service_reserve_base_url": "https://service-fb.example/v1",
        "models.service_reserve_model_name": "service-reserve",
        "keys.service_reserve_api_key": "service-fb-key",
    })
    _patch_hot(monkeypatch, values)

    entries = model_slots.plan_text_role_reset("service")
    assert {entry["key"] for entry in entries} == {
        "models.service_primary_base_url",
        "models.service_primary_model_name",
        "models.service_reserve_base_url",
        "models.service_reserve_model_name",
        "keys.service_primary_api_key",
        "keys.service_reserve_api_key",
    }
    assert all(entry["value"] == "" for entry in entries)
    with pytest.raises(ValueError):
        model_slots.plan_text_role_reset("answers")


def test_invalid_saved_routes_are_ignored_without_raising(monkeypatch):
    values = _base_values({
        "models.text_task_routes": "{not json",
        "models.intel_history_base_url": "https://memory.example/v1",
        "models.intel_history_model_name": "memory-model",
        "keys.intel_history_api_key": "memory-key",
    })
    _patch_hot(monkeypatch, values)

    tasks = {task["id"]: task for task in
             model_slots.collect_text_task_routing()}
    assert tasks["direct.react"]["source"] == "inherited"
    # Битый JSON не ломает уже сохранённое специализированное подключение.
    assert tasks["intel.history"]["source"] == "legacy"


def test_unknown_saved_task_ids_are_dropped(monkeypatch):
    values = _base_values({
        "models.text_task_routes": json.dumps({
            "removed.stage": {"mode": "own",
                              "primary": "answers.primary"}}),
    })
    _patch_hot(monkeypatch, values)

    assert model_slots.resolve_task_text_profiles("direct.writer") is not None
    assert all(task["source"] == "inherited"
               for task in model_slots.collect_text_task_routing())


@pytest.mark.parametrize("task_id,prefix,reserve", [
    ("direct.l1", "direct_l1", False),
    ("summary.l1", "summary_l1", True),
    ("intel.background", "intel_bg", True),
])
def test_display_name_only_is_not_a_saved_connection(
        monkeypatch, task_id, prefix, reserve):
    """F1: косметическая метка не делает задачу «своим подключением»."""
    values = _base_values({
        f"models.{prefix}_display_name": "Старое имя",
    })
    _patch_hot(monkeypatch, values)

    task = {item["id"]: item for item in
            model_slots.collect_text_task_routing()}[task_id]
    assert task["source"] == "inherited"
    assert task["legacy"] is None
    assert task["supports_reserve"] is reserve
    if not reserve:
        assert task["reserve_reason"]

    kwargs = model_slots.task_call_kwargs(task_id)
    assert set(kwargs) == {"role"}
    assert kwargs["role"] == ("service" if task_id != "summary.l2"
                              else "answers")

    # Сброс к наследованию очищает осиротевшую метку и не даёт 422.
    entries = model_slots.plan_text_task_assignment(task_id,
                                                    {"mode": "inherit"})
    assert entries
    assert {entry["key"]: entry["value"] for entry in entries} == {
        f"models.{prefix}_display_name": ""}
    values[f"models.{prefix}_display_name"] = ""
    _patch_hot(monkeypatch, values)
    task = {item["id"]: item for item in
            model_slots.collect_text_task_routing()}[task_id]
    assert task["source"] == "inherited"
    assert task["legacy"] is None


def test_real_saved_connection_still_wins_over_reference_form(monkeypatch):
    values = _base_values({
        "models.summary_l1_base_url": "https://saved.example/v1",
        "models.summary_l1_model_name": "saved-model",
        "keys.summary_l1_api_key": "saved-key",
        "models.summary_l1_display_name": "Сохранённое имя",
    })
    _patch_hot(monkeypatch, values)

    task = {item["id"]: item for item in
            model_slots.collect_text_task_routing()}["summary.l1"]
    assert task["source"] == "legacy"
    assert task["legacy"] is not None
    assert task["legacy"]["display_name"] == "Сохранённое имя"
    kwargs = model_slots.task_call_kwargs("summary.l1")
    assert kwargs["profiles_override"][0].model == "saved-model"
    assert "saved-key" not in repr(task)


def test_role_chain_task_assignment_consumes_primary_reserve_and_shared(
        monkeypatch):
    values = _base_values({
        "models.service_reserve_base_url": "https://service-fb.example/v1",
        "models.service_reserve_model_name": "service-reserve",
        "keys.service_reserve_api_key": "service-fb-key",
        "models.text_task_routes": json.dumps({
            "factcheck.analysis": {
                "mode": "own", "primary": "answers.reserve",
                "reserve": "service.primary"},
        }),
    })
    _patch_hot(monkeypatch, values)

    chain = model_slots.resolve_task_text_profiles("factcheck.analysis")
    assert _models(chain) == ["answers-reserve", "service-main",
                              "service-reserve", "answers-main"]
    # Никаких дублей по identity: primary/reserve затем общая служебная цепь.
    assert len({profile.identity for profile in chain}) == len(chain)
    kwargs = model_slots.task_call_kwargs("factcheck.analysis")
    assert kwargs["role"] == "service"
    assert [profile.model for profile in kwargs["profiles_override"]] == \
        _models(chain)


def test_dedicated_summary_task_assignment_is_consumed_by_slot(monkeypatch):
    from services import summary_l1_clusterizer as l1
    from services import summary_l2_writer as l2

    values = _base_values({
        "models.text_task_routes": json.dumps({
            "summary.l1": {"mode": "own", "primary": "answers.primary",
                           "reserve": "service.primary"},
            "summary.l2": {"mode": "own", "primary": "service.primary",
                           "reserve": "answers.primary"},
        }),
    })
    _patch_hot(monkeypatch, values)

    slot = l1.resolve_l1_slot()
    assert slot.task_managed is True
    assert slot.dedicated is False
    assert slot.model == "answers-main"
    assert slot.base_url == "https://answers.example/v1"

    slot2 = l2.resolve_l2_slot()
    assert slot2.task_managed is True
    assert slot2.dedicated is False
    assert slot2.model == "service-main"

    l1_chain = model_slots.resolve_task_text_profiles("summary.l1")
    assert _models(l1_chain)[:2] == ["answers-main", "service-main"]
    l2_chain = model_slots.resolve_task_text_profiles("summary.l2")
    assert _models(l2_chain)[:2] == ["service-main", "answers-main"]

    # Тот же выбор валидируется и планируется API-путём (одна запись routes).
    entries = model_slots.plan_text_task_assignment(
        "summary.l1", {"mode": "own", "primary": "answers.primary",
                       "reserve": "service.primary"})
    assert json.loads(entries[0]["value"])["summary.l1"] == {
        "mode": "own", "primary": "answers.primary",
        "reserve": "service.primary"}
    reset = model_slots.plan_text_task_assignment("summary.l1",
                                                  {"mode": "inherit"})
    assert reset and reset[0]["key"] == "models.text_task_routes"


@pytest.mark.asyncio
async def test_dedicated_slot_assignment_reaches_role_transport(monkeypatch):
    from services import summary_l1_clusterizer as l1

    values = _base_values({
        "models.text_task_routes": json.dumps({
            "summary.l1": {"mode": "own", "primary": "answers.primary",
                           "reserve": "service.primary"},
        }),
    })
    _patch_hot(monkeypatch, values)
    monkeypatch.setattr(l1, "_supervise_call", lambda *a, **k: None)

    class _LLM:
        def __init__(self):
            self.calls = []

        async def generate(self, messages, **kwargs):
            self.calls.append(kwargs)
            return "ok"

    llm = _LLM()
    slot = l1.resolve_l1_slot()
    call = l1._make_llm_call(llm, slot, "run-1")
    assert call is not None
    await call([{"role": "user", "content": "x"}])
    assert llm.calls[0]["role"] == "service"
    assert [p.model for p in llm.calls[0]["profiles_override"]][:2] == \
        ["answers-main", "service-main"]


def test_inherited_stage_preserves_saved_background_connection(monkeypatch):
    values = _base_values({
        "models.intel_bg_base_url": "https://bg.example/v1",
        "models.intel_bg_model_name": "bg-model",
        "keys.intel_bg_api_key": "bg-key",
    })
    _patch_hot(monkeypatch, values)

    dream = model_slots.resolve_task_text_profiles("dream.consolidation")
    assert _models(dream)[0] == "bg-model"
    assert model_slots.resolve_task_override_profiles(
        "dream.consolidation") is not None
    assert model_slots.task_call_kwargs("dream.consolidation")[
        "profiles_override"][0].model == "bg-model"

    # Своё назначение узкой стадии стоит выше унаследованного подключения.
    values["models.text_task_routes"] = json.dumps({
        "dream.consolidation": {"mode": "own",
                                "primary": "answers.primary"}})
    _patch_hot(monkeypatch, values)
    dream = model_slots.resolve_task_text_profiles("dream.consolidation")
    assert _models(dream)[:2] == ["answers-main", "bg-model"]


def test_reserve_is_exposed_for_every_task_except_direct_l1(monkeypatch):
    tasks = {task["id"]: task
             for task in model_slots.collect_text_task_routing()}
    assert tasks["direct.l1"]["supports_reserve"] is False
    assert tasks["direct.l1"]["reserve_reason"]
    for task_id, task in tasks.items():
        if task_id == "direct.l1":
            continue
        assert task["supports_reserve"] is True, task_id

    # Даже сохранённый ранее резерв L1 не попадает в цепочку: ladder
    # планировщика не имеет отдельной reserve-ноги.
    _patch_hot(monkeypatch, _base_values({
        "models.text_task_routes": json.dumps({
            "direct.l1": {"mode": "own", "primary": "answers.primary",
                          "reserve": "service.primary"}}),
    }))
    chain = model_slots.resolve_task_text_profiles("direct.l1")
    assert "service-main" in _models(chain)
    assert _models(chain)[:2] == ["answers-main", "service-main"]
    assert len([p for p in chain if p.model == "answers-main"]) == 1
