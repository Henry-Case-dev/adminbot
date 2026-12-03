# Release 2.58.302 — assembly (FROZEN candidate for independent review)

**Дата:** 2026-12-03
**Сборка:** Builder (изолированный worktree, без deploy/push/SSH/Stars)
**Вердикт:** FROZEN — кандидат готов к независимому release review.

## 1. Идентичность

| Роль | SHA / tree |
|---|---|
| База (production 2.58.301, schema v59) | `cc4ede79bda601082e98e80ff687645bd0ba18b6` / tree `2deb6db3776cc6e4724254af94112b89123c76e4` |
| Одобренный calendar candidate (product) | `93260bf6ebd31fc02540601857ed32236ce1f6cf`; product `f24fd40a177efa48847ff0c948efad3f16fb2df6`, tree `5fb3357f31abd3b895f43722708d7332d6c099f1` |
| Calendar review R1/R2 | `plans/features/epic-living-personality/evidence/review-calendar-r1.md` (в дереве); R2 — `90d1ede53` на ветке `shop-schedule-calendar-01` (APPROVED, см. §9) |
| Merge base | `55e67d1221a2dc86beb1d0e64d0569d496b5671e` (2.58.299 + agentic) |
| Merge commit | `02150baa2a9ca387d8e8d7f3d874b9b711fe9168`, tree `e77f2ad77f9bac8fc5444505c65f2d169db19962`, parents `cc4ede79b…` + `93260bf6e…` |
| Version bump | `62cbd465d` (5 files / 9 occurrences) |
| SCHED-R2-01 regression test | `6361ea92b` (+33) |
| Factory-pin reflow (2 legit pins) | `a1d2f2bf7301c8559dcedac258c36feab75204ce`, tree `ccb9b236903ad8117e9deecc98db237fb39a39b7` — **product freeze** |
| Evidence | этот файл; docs-only commit поверх `a1d2f2bf7` |

Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-302-6fe32f80bd53-3821a9f1`
(зарегистрирован через `workflow_housekeeping.py`).

## 2. Merge integrity (проверено)

- `git diff --name-only 55e67d12..93260bf6e` = **10 файлов** (calendar-срез).
- `git diff --name-only cc4ede79..02150baa2` = **те же 10 файлов**, байт-в-байт равные blob'ам `93260bf6e`; файлов вне среза merge не изменил.
- Пересечения файлов с mainline-delta `55e67d12..cc4ede79` — **пусто**; mainline-часть (2.58.300/301, agentic, panel/claims) не тронута.
- **Текстовых конфликтов: 0.** Merge — чистая семантическая сумма: обе стороны сохранены целыми. Ни один side-файл не является «резолюцией», переписавшей сторону.
- `git diff --stat cc4ede79..a1d2f2bf7`: 17 файлов, +2475/−61 (10 merge-файлов + 5 version-файлов + 2 pin-файла).

## 3. Что вошло (calendar slice)

- `services/schedule_calendar.py` (новый, 684): чистая математика daily/weekly/monthly/yearly в IANA-зоне, DST gap/fold через `chat_clock`, clamp 31-го/29.02, строгая монотонность, grid-anchored interval + `weekdays`, `estimate_runs` (только presentation), `describe_trigger`; DDL/состояния нет.
- `services/managed_directives.py`: `TRIGGER_CALENDAR` как additive kind (форма в существующем `trigger_json`, без DDL); `_validate_trigger` делегирует в `schedule_calendar`; `_initial_next_due`/`_next_due_after_run` используют durable anchor (`starts_at`/`created_at`) и `next_occurrence`; `_bounded` принимает `until` для calendar; создание/edit без вычислимого slot честно отказывает/завершает; runner — misfire-факты, `_skip_misfire`, `_audit_misfire`, ctx `scheduled_at/missed_count/misfire`.
- `services/shop_task_plan.py`: prompt v54 дополнен calendar/weekdays/misfire и fresh-data правилом; `timezone` — **только server-resolved chat zone** (`chat_clock.resolve_chat_timezone`), модель зону не выбирает; без зоны calendar-план отказывается; дефолт misfire фиксируется в плане.
- `services/shop_task_effect.py`: human label календаря и `estimate` в preview payload (presentation only, не cap/цена).
- `services/prompt_registry.py`, `docs/prompt-versioning-contract.md`, `tests/test_evol018_prompt_audit.py`: новая метка/seal `shop.task_plan = shop-task-plan-03 / 8be71c171763`, пересчёт FACTORY fingerprint и аудит-счётчиков 369/84/82/2/0.
- Evidence-файлы среза (R1 review + feature evidence) перенесены как есть.

## 4. MUST PRESERVE — проверено на merged tree

1. **Declared-tool rejection before gates.** `_GatedLoopRouter.dispatch` проверяет `name in _declared_tools` до `_check_live()`/DB/authority; `_execute_loop` отказывает до запуска, если declared tool не входит в safe/announced surface. `test_loop_cannot_call_a_tool_the_plan_did_not_declare` — pass (router.calls == [], sender.sent == []).
2. **`assert_live()` перед финальным sender.** `_execute_loop` вызывает `proxy.assert_live()` непосредственно перед `sender` (строки ~3184–3196 merged-файла); cancel/emergency stop внутри `generate_chat` не публикуют: `test_loop_cancel_during_final_generation_sends_nothing`, `test_loop_emergency_stop_during_final_generation_sends_nothing`, `test_loop_clean_final_delivery_after_gate_sends_once` — pass.
3. **Multi-step execution и frozen plan для claim-bearing планов.** Пошаговый цикл с re-read/CAS `generation/revision/run_count`, durable step-строки, `$ref` только из prior results; `services/shop_catalog.py` байт-идентичен базе (freeze `terms["plan"]` не изменён); `test_shop_agentic_execution.py` 30/30, focused 148/148. Текущий compiler claims не эмитит — это унаследованное ограничение, не регрессия (§9).
4. **Calendar grace `min(period, 3600)`.** `test_skip_same_day_night_does_not_publish_a_morning_alarm`: daily 09:00 `skip` в 23:00 → `misfire_skipped`, 0 шагов, audit `scheduled_at=DAY1`, `lateness=50400`, `beyond_grace=true`, next = следующий день 09:00. `test_skip_grace_boundary_inside_is_allowed_outside_is_skipped`: +3600 → нормальный запуск; +3601 → skip. `test_skip_grace_is_capped_by_the_occurrence_period`: 2h-интервал, +1800 запуск, +3601 skip. Все pass.
5. **Stop/emergency до misfire.** В `run_claim` durable scope-stop проверяется (строки ~3470–3496 merged-файла) **до** `_scheduled_misfire`; остановленная директива → `state=stopped`, `next_due_at=None`, шагов 0, `missed_slot_skipped` audit отсутствует. Покрыто `test_emergency_stop_does_not_advance_a_missed_skip` + новый multi-day тест (§6). Paused → `directive_no_due`, next_due не двигается.
6. **No migration.** `services/database.py` байт-идентичен базе; `_SCHEMA_VERSION_SHOP_CLAIMS = 59`; новых таблиц/колонок/ALTER нет (calendar живёт в `trigger_json`).
7. **Claims не переписаны.** `services/shop_claims.py`, `shop_orders.py`, `shop_store.py`, `shop_execution.py` байт-идентичны `cc4ede79`; v59 claim path не тронут.

## 5. Version и пины

- `APP_VERSION = "2.58.302"`. Ровно **5 файлов / 9 occurrences**: `config/settings.py` 1, `plans/docs/param-registry-round1025.meta.md` 1, `tests/test_q07_field_stats.py` 3, `tools/ui_mod_acl_m4b2_status_e2e.py` 3, `tools/ui_mod_acl_m4b3_status_e2e.py` 1. `tests/version_contract.py` rc 0. Иных `2.58.301` вне исторических `plans/reports|features` нет.
- `FACTORY_SET_SHA256_12 = "7a7ba6baf76c"`; `factory_set_fingerprint()` на merged tree = **ровно `7a7ba6baf76c`** (пин кандидата подтверждён; baseline был `85b74669f5ab`).
- Два legit-пина, державших старое значение, обновлены с provenance-комментарием: `tests/test_expression_isolation_followup.py`, `tests/test_p0_prompts_core.py`. Оба теста проверяют и `== factory_set_fingerprint()`, ослаблений нет.
- Seals: `shop.task_plan = ("shop-task-plan-03", "8be71c171763")`; `shop.natural_purchase.intent = ("shop-natural-purchase-intent-01", "73485d58f344")` — не ослаблены. Prompt blocks 117.
- Registry: **REGISTRY 703 / GROUPS 123 / _TAB_BY_GROUP 121 / TAB_RULES 23** — без изменений; `services/param_catalog.py` и фикстуры `tests/fixtures/round1025/**` байт-идентичны базе; в meta изменена только APP_VERSION. Соотношение 703/302 из meta не переписано.
- Prompt-аудит: 369 файлов / 84 кандидата / 82 закрыто / 2 allowlist / 0 outside — комментарии+пины, ассерты не ослаблены.
- Media: `git diff --name-only cc4ede79..HEAD -- media/` пусто.

## 6. RED/GREEN для SCHED-R2-01

- **RED:** temporary detached worktree `72d5752e8` (pre-R2 product, R1 candidate), в него скопирован `tests/test_schedule_calendar.py` кандидата. `test_emergency_stop_wins_on_a_multi_day_missed_skip` падает: `DirectiveRunResult(state='active', reason_code='misfire_skipped', blocked=False)` — старое упорядочение сначала делало skip и двигало расписание. Worktree восстановлен (`git checkout --`) и удалён без `--force`.
- **GREEN:** на merged candidate тот же тест pass; `tests/test_schedule_calendar.py` **28 passed** (27 merged + 1 new).
- Тест использует multi-day slot (Jan 8 12:00 при next_due Jan 6 09:00), поэтому ловит именно ordering-регрессию, которую same-day тест пропускал.

## 7. Тесты (реальные прогоны) и base-identity

Все прогоны — в candidate worktree; base-прогоны — во временном detached `cc4ede79` worktree (HEAD проверен, `git status` чист, затем удалён).

| Set | Candidate | Base `cc4ede79` |
|---|---|---|
| `tests/test_schedule_calendar.py` | **28 passed** | файла нет (новый) |
| `tests/test_managed_directives.py` | **41 passed** | 41 passed |
| `tests/test_shop_agentic_execution.py` | **30 passed** | 30 passed |
| `tests/test_shop_personality_task_effects.py` | **49 passed** | 49 passed |
| focused (agentic + personality_task + task_delivery_state + managed_directives + soul1_composer) | **148 passed** | — |
| shop set (27 `test_shop_*.py` + `test_managed_directives.py`) | **695 passed, 4 failed** | **695 passed, 4 failed** |
| prompt set (14 файлов, §7.1) | **278 passed, 1 skipped, 7 failed** | **278 passed, 1 skipped, 7 failed** |
| pin/version set (15 файлов, §7.2) | **219 passed, 12 failed** | **219 passed, 12 failed** |
| `tests.version_contract` | rc 0 | rc 0 |

Идентичные node IDs на candidate и base во всех трёх наборах; ни один base-passing тест не падает на candidate. Полный список остаточных падений:

1. `test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`
2. `test_shop_union_grants::test_union_real_grants_issue_consume_and_execute`
3. `test_shop_union_grants::test_union_emergency_stop_blocks_effect_and_refunds`
4. `test_shop_union_grants::test_union_revoked_grant_blocks_effect_and_refunds`
5. `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`
6. `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`
7. `test_soul1_composer_parity_off::test_p1_l2_writer_detailed_matches_recorded_dump`
8. `test_soul1_composer_parity_off::test_off_path_is_default_and_does_not_consult_composer`
9. `test_evol016_prompt_journal_v39::test_fresh_db_migrates_0_to_39`
10. `test_evol016_prompt_journal_v39::test_v39_restart_is_true_noop`
11. `test_evol016_prompt_journal_v39::test_v38_db_upgrades_to_v39_without_data_loss`
12. `test_mca19_block_f_round1043::test_js_mirrors_mod_vision`
13. `test_cfg03_param_audit::TestConsumerCoverage::test_visible_dead_knobs_are_exactly_documented`
14. `test_cfg03_param_audit::TestConsumerCoverage::test_dynamic_consumer_paths_intact`
15. `test_frontend_tab_mapping::TestJsMirror::test_matrix_nav_grouping_markers`
16. `test_frontend_tab_mapping::TestJsMirror::test_access_windows`
17. `test_frontend_tab_mapping::TestJsMirror::test_no_old_section_labels_in_web`
18. `test_ia_inventory_round1025::TestIaMapCoverage::test_no_orphan_tabs`
19. `test_epic33_router_isolation::TestRouterIsolation::test_factcheck_reply_targets_target_message`
20. `test_epic33_router_isolation::TestRouterIsolation::test_album_reply_uses_buffered_caption_full_pipeline`
21. `test_model_routing_registry_coverage::test_every_text_call_site_is_mapped_or_explicitly_transport`
22. `test_model_routing_registry_coverage::test_call_site_registry_points_at_real_functions_and_task_literals`

Новых падений/флаки/зависаний нет. 22 уникальных ID — это известный base-фон (предыдущие релизные наборы), не дефект этого среза.

### 7.1 Prompt set (14 файлов)

`test_prompt_baseline`, `test_prompt_field_audit`, `test_prompt_history_pagination`, `test_prompt_migrations`, `test_prompt_readback`, `test_prompt_versioning_enforcement`, `test_evol016_prompt_activation`, `test_evol016_prompt_journal_v39`, `test_evol017_prompt_history_ui`, `test_evol018_prompt_audit`, `test_prompts_round1024`, `test_soul1_registry_completeness`, `test_soul1_composer_parity_off`, `test_soul1_core_version_propagation`.

### 7.2 Pin/version set (15 файлов)

`test_round1025_f8_registry`, `test_mca19_block_f_round1043`, `test_cfg03_param_audit`, `test_frontend_tab_mapping`, `test_ia_inventory_round1025`, `test_epic33_router_isolation`, `test_model_routing_registry_coverage`, `test_soul1_registry_completeness`, `test_q07_field_stats`, `test_evol018_prompt_audit`, `test_soul1_core_version_propagation`, `test_expression_isolation_followup`, `test_p0_prompts_core`, `test_prompt_baseline`, `test_prompt_migrations`.

## 8. Статические проверки

- `py -3 -m compileall -q services handlers tests tools config` → rc 0.
- `node --check web/app.js` → rc 0.
- `py -3 -m tests.routes_contract --check` → `CHECK OK` ×2 (routes + shop routes), rc 0.
- `git diff --check` worktree → rc 0; диапазон `cc4ede79..HEAD` проверяется на freeze.

## 9. Честные ограничения (не выдавать за проверенное)

- **C2 tail (унаследовано):** строка оценки в pre-purchase панели для TASK ещё не отрисована; `estimate` присутствует только в payload preview, не в первой карточке.
- **90-дневный потолок:** `ProductKey.TASK.max_duration_seconds = 90*86400` остаётся.
- **Unbounded schedules:** календарь/интервал «до отмены» по-прежнему отклоняется `_bounded`; unbounded не предлагается.
- **Live не проверен:** нет live Telegram E2E, production deploy/restart, effective-state, реальных rate-limit/FloodWait. No UI change → Playwright/Browser Use неприменимы к этому срезу.
- **Claims:** compiler `shop_task_plan` claims не эмитит; claim-bearing external plan замораживается через `shop_claims.claims_from_plan`, но этим compiler'ом не покрыт (pre-existing, не merge-регрессия).
- Calendar review R2 (`90d1ede53`) не влит в дерево (он — child одобренного product-кандидата); решение APPROVED и SHA зафиксированы здесь, product-кандидат `93260bf6e` влит побайтно.
- Три падения `test_evol016_prompt_journal_v39` — base-identical (проверено на `cc4ede79`), не результат merge.
- Deploy/push/SSH/Stars не выполнялись и не входят в задачу.

## 10. Что остаётся

Независимый release review кандидата `a1d2f2bf7` (+ docs-only evidence commit). Далее — решение Reviewer; deploy/effective-state/live проверки — только после отдельного authorized DevOps-шага.
