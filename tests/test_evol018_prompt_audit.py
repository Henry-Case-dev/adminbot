"""EVOL-018 — контракты реестра: печати заводских ревизий + grep-аудит.

Постоянные проверки проекта (контракт ``plans/features/evol/arch/contracts.md``
§1.7, ``plans/current_task.md`` EVOL-018):

  1. печать каждого блока равна ``(метка, sha12(текст))`` — смена текста без
     бампа метки (или бамп без печати) роняет этот тест (fail-closed CI);
  2. набор фабричных текстов совпадает с ``FACTORY_SET_SHA256_12``;
  3. grep-аудит ``services/`` + ``handlers/``: prompt-константа вне реестра
     (``code_source``) или allowlist с непустой причиной — падение теста;
  4. фиктивная необъявленная константа ловится аудитом, объявленная через
     ``declare_prompt`` — нет.

Запуск в CI: ``pytest tests/test_evol018_prompt_audit.py``.

TEST-LIFECYCLE: CONTRACT owner=EVOL-018 (посев; полный аудит сборочных точек
LLM-вызовов — отдельная волна EVOL-018)
"""
from __future__ import annotations

import pathlib

import pytest

from services import prompt_registry as pr

ROOT = pathlib.Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _reset_registry_cache():
    pr.reset_cache()
    yield
    pr.reset_cache()


def test_factory_seals_match_labels_and_text():
    """Печать = (метка, sha12(текст)) для каждого блока с текстом."""
    problems = pr.seal_integrity()
    assert problems == {}, (
        "нарушены печати заводских ревизий (текст правили без бампа метки "
        "или метку без печати): " + repr(problems))


def test_every_text_block_is_sealed():
    for spec in pr.all_blocks():
        text = pr.factory_text(spec.block_id)
        if not text:
            continue
        seal = pr.FACTORY_REVISION_SEALS.get(spec.block_id)
        assert seal is not None, f"{spec.block_id}: нет печати"
        assert seal[0] == pr.FACTORY_REVISION_LABELS.get(spec.block_id, ""), (
            f"{spec.block_id}: метка печати ≠ метке реестра")
        assert seal[1] == pr.sha12(text), f"{spec.block_id}: печать устарела"


def test_sealed_revision_identity_is_label_hash():
    """Идентичность заводской ревизии — ``fac:sha12(метки)`` (контракт §1.3)."""
    for block_id, (label, _sha) in pr.FACTORY_REVISION_SEALS.items():
        if not label:
            continue
        assert pr.sealed_factory_revision(block_id) == \
            pr.FACTORY_PREFIX + pr.sha12(label)
    assert pr.sealed_factory_revision("no.such.block") == ""


def test_factory_fingerprint_matches_declared_constant():
    assert pr.FACTORY_SET_SHA256_12 != "REPLACE_ME"
    assert pr.factory_set_fingerprint() == pr.FACTORY_SET_SHA256_12, (
        "набор фабричных текстов изменился без бампа FACTORY_SET_SHA256_12")


def test_removed_vote_policy_prompt_is_not_active():
    """The inactive LP-VOTING-POLICY planner prompt is fully removed."""
    assert pr.block("shop.vote_policy") is None
    assert "shop.vote_policy" not in pr.FACTORY_REVISION_SEALS
    assert "shop.vote_policy" not in pr.FACTORY_REVISION_LABELS
    active = "\n".join(pr.factory_texts().values())
    assert "vote_plan/v1" not in active
    assert "Кворум считай по" not in active
    assert "approval_threshold" not in active


def test_grep_audit_finds_no_unregistered_prompt_constants():
    """Аудит сборки: prompt-константы services/+handlers/ вне реестра."""
    problems = pr.audit_unregistered_prompt_constants(ROOT)
    assert problems == [], (
        "обнаружены prompt-константы вне реестра (зарегистрируйте через "
        "declare_prompt или обоснуйте в PROMPT_AUDIT_ALLOWLIST): "
        + repr(problems))


def test_grep_audit_counts_are_stable():
    """Цифры «фактического прогона» в контракте §5 запинены (PVR-S5, F1).

    Документ обязан описывать фактическое состояние; числа, снятые руками,
    тихо устаревают (именно так §5 разошёлся на 3 кандидата). Пин делает
    дрейф громким: меняется состав ``services/``/``handlers/`` или реестра —
    падает этот тест и заставляет обновить §5 в том же коммите.

    Как считаем: ``audit_unregistered_prompt_constants`` с пустым реестром и
    пустым allowlist даёт всех кандидатов (84); с реальным allowlist —
    остальных (82), значит 2 кандидата в allowlist; на реальном реестре —
    0 нарушений, значит остальные 82 закрыты ``code_source``.
    """
    files = sum(len(list((ROOT / sub).glob("*.py")))
                for sub in pr._AUDIT_SCAN_MODULES)
    # QND-NONDET (10.11.2026): +3 файла services/ (semantic_schedule,
    # quantum_publication, qnd_diagnostics). Пин ДО этой волны уже дрейфовал
    # (на проде 2.58.179 фактические 309 против пина 294; на ветке кандидата
    # 312 из-за трёх файлов SELF-DIAG-01 D2 вне этого среза) — зафиксировано
    # ФАКТИЧЕСКОЕ значение релизного дерева: 309 + 3 = 312.
    # SMART release train 01 (14.11.2026): в кандидат вошли SELF-DIAG-01 и
    # SMART-EXECUTION-RELIABILITY-01 (S13–S16, H и вспомогательные модули):
    # фактических файлов под аудитом 323 (пин 312 честно падал на ветке,
    # см. §5 docs/prompt-versioning-contract.md).
    # Release 2.58.309 merged set: LP-VOTING-POLICY-01 adds
    # services/shop_vote_policy.py and one declared prompt (shop.vote_policy)
    # -> +1 candidate; LP-VOTING-PROFILE-01 adds
    # services/shop_participation.py and IMG-SIM-01 adds
    # services/image_provider_sim.py (no prompt constants). The approved
    # LP-VOTING-NOTIFY-01 adds services/shop_vote_notify.py and
    # LP-VOTING-LIFECYCLE-01 adds services/shop_vote_conditions.py (neither
    # declares a prompt). LP-REQUEST-KIND-01 (05.12.2026, P6d) removes
    # services/shop_natural_purchase.py with the legacy pre-L1 classifier, and
    # LP-SHOP-REACTION-01 adds services/shop_outcome_reaction.py with the
    # declared shop.outcome.reaction prompt. FREE-TASK-EXECUTION-01 adds
    # services/free_tasks.py and SHOP-CANCEL-INTENT-01 adds
    # handlers/shop_service_cancel.py (neither declares a prompt constant).
    # Measured on the assembled 2.58.311 tree:
    # 377 files / 88 candidates / 86 closed / 2 allowlist / 0 outside.
    # Release 2.58.315 = production 2.58.314 commercial + approved speech
    # delta (without the 2.58.314 assembly): measured 379 files.
    # Release 2.58.331 (LP-VOTING-ENGINE-01 rev45) adds
    # services/shop_bot_rights.py (canonical member-rights projection, no
    # prompt constants): measured 390 files, candidates/closed/allowlist
    # unchanged at 93 / 91 / 2 / 0.
    # §47 hotfix removes services/shop_vote_notify.py (dead notification
    # surface): 389 files / 93 candidates / 91 closed / 2 allowlist / 0 outside.
    # LP-VOTING-NOTIFY-01 adds services/shop_vote_notification.py (no prompt
    # constants): 390 files / 93 candidates / 91 closed / 2 allowlist / 0.
    # Combined 2.58.334 merge adds services/shop_checkout_claim.py (claim/order
    # guards, no prompt constants) on top: 391 files / 93 candidates / 91 closed
    # / 2 allowlist / 0 outside.
    # 2026-12-09: the owner removed the mass-mention notification module;
    # services/shop_vote_notification.py is deleted, so the measured tree is
    # 390 files / 93 candidates / 91 closed / 2 allowlist / 0 outside.
    # CURRENT-STATE-AWARENESS-01 adds services/current_state.py (read-only
    # projection, no prompt constants): 391 files / 93 candidates / 91 closed
    # / 2 allowlist / 0 outside.
    # SHOP-PRICE-DISPLAY-349-01 (2.58.350) adds
    # services/shop_commercial_display.py (canonical price projection, no
    # prompt constants): 392 files / 95 candidates / 93 closed / 2 allowlist
    # / 0 outside.
    # SHOP-UNIVERSAL-AGENCY-01 adds services/capability_catalog.py,
    # services/universal_capabilities.py and services/media_artifacts.py
    # (capability declarations/handlers/media store, no prompt constants):
    # 395 files / 95 candidates / 93 closed / 2 allowlist / 0 outside.
    # SHOP-UNIVERSAL-SCOPE-01 adds services/task_scope.py (delegated task
    # execution scope, no prompt constants): 396 files / 95 candidates /
    # 93 closed / 2 allowlist / 0 outside.
    # SHOP-UNIVERSAL-MEDIA-EVENTS-01 adds services/media_references.py
    # (durable multimodal reference resolver, no prompt constants):
    # 397 files / 95 candidates / 93 closed / 2 allowlist / 0 outside.
    # SHOP-UNIVERSAL-PARAMS-01 adds services/param_overrides.py (temporary
    # parameter override layer, no prompt constants): combined integration
    # 398 files / 95 candidates / 93 closed / 2 allowlist / 0 outside.
    # LP-COMBINED-INTEGRATION-01 merges the approved fixes onto that base:
    # SYSOPS backup single-copy adds services/backup_storage.py, SQLite lock
    # contention adds services/sqlite_write_gate.py and P0C adds
    # services/provider_routing.py (none declares a prompt constant); the
    # residual limits cycle and prompt-library inheritance work change
    # existing functional prompt editions without adding an unregistered
    # constant. Measured on the combined candidate: 401 files / 96 candidates
    # / 94 closed / 2 allowlist / 0 outside.
    # Merged release 2.58.353 adds services/telegram_update_gate.py (durable
    # vote-update acknowledgement gate, no prompt constants): 402 files / 96
    # candidates / 94 closed / 2 allowlist / 0 outside.
    # Combined release 2.58.354 merges the moderation durable-enforcement
    # hotfix: handlers/moderation_join.py, services/moderation_deferred.py and
    # services/moderation_restoration.py (no prompt constants) -> 405 files /
    # 96 candidates / 94 closed / 2 allowlist / 0 outside.
    # Release 2.58.362 adds services/self_capability_truth.py (read-only
    # capability truth projection, no prompt constants) -> 406 files /
    # 96 candidates / 94 closed / 2 allowlist / 0 outside.
    # Release 2.58.363 adds services/chat_delivery_decision.py,
    # services/outgoing_delivery_links.py and services/turn_message_refs.py
    # (direct-chat social/delivery plumbing, no prompt constants) -> 409
    # files / 96 candidates / 94 closed / 2 allowlist / 0 outside.
    # BROWSER-USE-CAPABILITY-01 adds services/browser_use.py (universal
    # headless-browser capability over Playwright, no prompt constants) ->
    # 410 files / 96 candidates / 94 closed / 2 allowlist / 0 outside.
    assert files == 410, (
        f"файлов под аудитом {files}: обновите §5 контракта и этот пин")
    assert files < pr._AUDIT_TREE_MAX_FILES, (
        "потолок _AUDIT_TREE_MAX_FILES срезает обход — «294 файла» тогда "
        "перестаёт быть полным числом")

    every = pr.audit_unregistered_prompt_constants(ROOT, blocks=[],
                                                   allowlist={})
    after_allowlist = pr.audit_unregistered_prompt_constants(
        ROOT, blocks=[], allowlist=pr.PROMPT_AUDIT_ALLOWLIST)
    outside = pr.audit_unregistered_prompt_constants(ROOT)

    # Пин ДО этой волны дрейфовал: фактических кандидатов 74 (после allowlist
    # 73) уже на 6674811f; QND-NONDET новых prompt-констант не добавляет.
    # VMQ-MEM-TIME (§2, 10.11.2026): +1 кандидат — композиция байтов L1
    # (`DIRECT_L1_PLANNER_SYSTEM_PROMPT` собирается второй раз, EVR5 → EVR6),
    # новых prompt-констант вне реестра не появилось: 74 → 75 (после
    # allowlist 73 → 74).
    # SMART-G (§G, 14.11.2026): +1 зарегистрированная константа
    # `services.tool_loop.TOOL_FINALIZE_PROMPT` (code_source блока
    # `direct.tool_finalize`): 75 → 76 (после allowlist 74 → 75). Файловый
    # пин ниже на ветке кандидата видит дрейф параллельных срезов (323 файла
    # и ещё один нерегистрированный кандидат вне §G) — это не дельта G.
    # SMART release train 01 (14.11.2026): в кандидат вошли ветки, добавившие
    # `services.prompt_readback.RESOURCE_KIND_PROMPT` (H, не инструкция модели —
    # в allowlist с причиной) и `FACTCHECK_SUBJECT_SYSTEM_PROMPT` (S13,
    # зарегистрирован блоком `factcheck.subject`): 76 → 78 кандидатов,
    # после allowlist 75 → 76, вне реестра 0. Файлов под аудитом 312 → 323.
    # SHOP-EXEC (2.58.297) assembly: shop modules from all four candidates
    # plus two declared prompts (SHOP_TASK_PLAN_SYSTEM_PROMPT and
    # shop_moderation_intent._SYSTEM_PROMPT); measured on the assembled tree:
    # 364 files / 83 candidates / 81 closed / 2 allowlist / 0 outside.
    # SHOP-NATURAL-PURCHASE-01 adds services/shop_natural_purchase.py and one
    # declared prompt (shop.natural_purchase.intent): 365/84/82/2/0.
    # Release 2.58.298 assembly adds services/shop_panel_store.py from
    # SHOP-INTERFACE-LIFECYCLE-01 (SQL only, no prompt constants): the
    # assembled tree measures 366 files / 84 candidates / 82 closed / 2
    # allowlist / 0 outside.
    # SHOP-SCHEDULE-CALENDAR-01 adds services/schedule_calendar.py (pure
    # calendar math, no prompt constants).  ADDRESSEE-RESOLUTION-01 adds
    # services/addressee_resolution.py (roster resolution, no prompt
    # constants) and changes the shop moderation instruction text only.
    # Editable pre-confirmation registers the field-correction instruction
    # (`shop_moderation_intent._EDIT_SYSTEM_PROMPT`); measured on 2.58.307:
    # 370 files / 85 candidates / 83 closed / 2 allowlist / 0 outside.
    # LP-ARCH A.5 adds one more `DIRECT_L1_PLANNER_SYSTEM_PROMPT` reassignment
    # (SC13 = previous active bytes with the explicit answer-form rule), so the
    # assembled 2.58.308 tree is 370 files / 86 candidates / 84 closed /
    # 2 allowlist / 0 outside. Release 2.58.309 adds three service modules
    # (two without prompt constants) and one declared shop prompt ->
    # 373 / 87 / 85 / 2 / 0. LP-REQUEST-KIND-01 removes
    # services/shop_natural_purchase.py and its declared prompt (P6d), and
    # LP-SHOP-REACTION-01 adds services/shop_outcome_reaction.py with its
    # declared shop.outcome.reaction prompt -> assembled 2.58.310 tree:
    # 375 / 88 / 86 / 2 / 0.
    # DIRECT-CHAT-SPEECH-01 (06.12.2026) adds one more
    # `DIRECT_L1_PLANNER_SYSTEM_PROMPT` reassignment (SC15 snapshot before the
    # active recap/temporal/subject canon): no new candidate constant outside
    # the registry, one more counted reassignment -> 89 / 87 / 2 / 0.
    # MODERATION-STRUCTURED-PARAMS-01 (08.12.2026) adds one more counted
    # `DIRECT_L1_PLANNER_SYSTEM_PROMPT` reassignment (SC16 snapshot before the
    # active service_params schema): 90 / 88 / 2 / 0.
    # SEM-P0 corrective (07.12.2026) adds one more counted
    # `DIRECT_L1_PLANNER_SYSTEM_PROMPT` reassignment (SC17 snapshot before the
    # reference/topic-counter section): 91 / 89 / 2 / 0.
    # MODERATION-INTERACTION-CORE-01 live (08.12.2026) adds one more counted
    # `DIRECT_L1_PLANNER_SYSTEM_PROMPT` reassignment (SC18 snapshot before the
    # model-owned intake relation): 92 / 90 / 2 / 0.
    # rev168 (08.12.2026) adds one more counted reassignment (SC19 snapshot
    # before the self-mention/ordinary-relation addendum): 93 / 91 / 2 / 0.
    # rev191 (08.12.2026) adds one more counted L2 Writer reassignment (the
    # service/panel context boundary): 94 / 92 / 2 / 0.
    # LP-VOTING-ENGINE-01 removes the inactive vote-policy planner prompt
    # constant (no registry declaration), one fewer candidate: 93 / 91 / 2 / 0.
    # DIRECT-CHAT-SEMANTIC/UNIFIED-REPLY (09.12.2026) adds the frozen previous
    # and the new active intent-update editions (same registry block): one more
    # candidate -> 94 / 92 / 2 / 0.
    # SHOP-AGENTIC-EXECUTION-01 R8 registers the semantic event meaning-check
    # instruction (`managed_directives._SEMANTIC_EVENT_SYSTEM_PROMPT`) as the
    # factory block `shop.task_event.semantic`: one more candidate, closed by
    # code_source -> 95 / 93 / 2 / 0.
    # LP-RESIDUAL-LIMITS-CYCLE-01 (15.12.2026) adds one more counted
    # `DIRECT_L1_PLANNER_SYSTEM_PROMPT` reassignment (removing the artificial
    # goal-length wording from the active functional L1 canon): one more
    # candidate, closed by code_source -> 96 / 94 / 2 / 0.
    assert len(every) == 96, (
        f"кандидатов {len(every)}: обновите §5 контракта и этот пин")
    assert len(every) - len(after_allowlist) == 2, (
        "кандидатов в allowlist "
        f"{len(every) - len(after_allowlist)}: обновите §5 и этот пин")
    assert len(after_allowlist) == 94, (
        f"закрыто code_source {len(after_allowlist)}: обновите §5 и этот пин")
    assert outside == [], (
        "кандидаты вне реестра: " + repr(outside))


def test_allowlist_entries_have_reasons():
    for name, reason in pr.PROMPT_AUDIT_ALLOWLIST.items():
        assert name.replace("_PROMPT", "").replace("_SYSTEM", "").isupper() \
            or name.isupper(), name
        assert isinstance(reason, str) and reason.strip(), (
            f"allowlist[{name!r}]: пустая причина недопустима (контракт §1.7)")


def test_audit_catches_fresh_unregistered_constant(tmp_path):
    """Фиктивная необъявленная константа роняет аудит (регрессия детектора)."""
    services = tmp_path / "services"
    services.mkdir()
    (services / "fresh_module.py").write_text(
        'SOMETHING_FRESH_PROMPT = """Новая постоянная инструкция,\n'
        "которую кто-то добавил мимо реестра.\n"
        '"""\n',
        encoding="utf-8")
    problems = pr.audit_unregistered_prompt_constants(tmp_path)
    assert any(p["attr"] == "SOMETHING_FRESH_PROMPT"
               and p["kind"] == "unregistered_prompt_constant"
               for p in problems), problems


def test_audit_passes_declared_constant(tmp_path):
    """Константа, объявленная через declare_prompt, аудиту не мешает."""
    services = tmp_path / "services"
    services.mkdir()
    (services / "declared_module.py").write_text(
        'DECLARED_PROMPT = """Зарегистрированная инструкция.\n"""\n',
        encoding="utf-8")
    spec = pr.declare_prompt(
        block_id="audit.declared",
        purpose="Тестовая декларация для проверки аудита.",
        family="internal", scope="code",
        code_source="services.declared_module.DECLARED_PROMPT",
        consumers=("tests/test_evol018_prompt_audit.py",),
        composition_point="internal/test", owner_lane="W2A-EVOL016",
        speech=False)
    try:
        problems = pr.audit_unregistered_prompt_constants(tmp_path,
                                                          blocks=[spec])
        assert problems == [], problems
    finally:
        pr._DECLARED.pop("audit.declared", None)


def test_audit_scans_only_services_and_handlers():
    """Границы аудита: tests/, web/, корень не сканируются (контракт §1.7)."""
    assert pr._AUDIT_SCAN_MODULES == ("services", "handlers")
    assert "prompt_migrations.py" in pr._AUDIT_SKIP_FILES


def test_declare_prompt_redeclaration_conflict():
    """Та же метка с другими данными → PromptDeclarationError (EVOL-018)."""
    spec = pr.block("summary.base.narrator")
    assert spec is not None
    with pytest.raises(pr.PromptDeclarationError):
        pr.declare_prompt(
            block_id=spec.block_id,
            purpose="ДРУГОЕ назначение — конфликт декларации.",
            family=spec.family, scope=spec.scope, pg_key=spec.pg_key,
            code_source=spec.code_source, consumers=spec.consumers,
            composition_point=spec.composition_point)
