# Сборка 2.58.293 — три кандидата, union, миграция v52, версия

**Роль:** Builder (сборка релиза). Продуктовый код кандидатов не правился; изменены только объединение, версия и этот отчёт.
**Дата:** 2026-12-02
**База (production 2.58.292):** `5e1fcc12678530c44fb1b17fe5255e82c91c60a7`, tree `7346e45b` (deployed 2.58.292)
**Продуктовый коммит сборки:** `5a2d1485c1a71679cc0c2455977188fb2e490867`, tree `424c26eb2e0544135291156c54d2b5dc5da886ac` (21 файл, +4056/−49)
**Ветка:** `release/2.58.293`
**Worktree:** `...\WorkspaceData\worktrees\c742e4de9e92c489\release-2-58-293-ddefbb26a67e-155dba2e` (создан через `workflow_housekeeping.py worktree-path` + `git worktree add`, зарегистрирован `register-worktree`, epic `epic-living-personality`)
**База для дифференциала:** отдельный чистый worktree `release-2-58-293-base-577dcac3b978-525ed3e2` @ `5e1fcc126` (detached; только для сравнения прогонов).

## 1. Кандидаты

| # | Кандидат | SHA | tree | База | Ветка | Review | Вердикт |
|---|---|---|---|---|---|---|---|
| 1 | Grants v52 + control API | `08da2f337ecb54c79f5c512fb7ac1775efbf9c1c` | `31bb5f1b` | `bfea4f164` (2.58.291) | `fix/f9-grant-nested-mutation` | `plans/reports/epic-grants-review-r1.md` @ `07b22108e`, раздел R4 | APPROVED_FOR_RELEASE_PREPARATION |
| 2 | Source-reader turn resolution | `8fdd4388df1407dd4c905a0d12bbe3f61b8e5d72` | `6ffe2472` | `5e1fcc126` (2.58.292) | `fix/source-reader-tool-active` | `plans/reports/source-reader-turn-resolution-review-r1.md` @ `d82705ea5` | APPROVED_FOR_RELEASE_PREPARATION |
| 3 | Media readiness race | `e13056ba273ac213fe7ec284299e8cc935a218f3` | `68f9a21b7e70180d234010b8b2b516aea53d8d00` | `5e1fcc126` (2.58.292) | `fix/media-readiness-completed-analysis` | `plans/reports/media-readiness-race-review-r1.md` @ `ccda8db12a1af5bb20fa9143ea8fba40285bdf2e` | APPROVED_FOR_RELEASE_PREPARATION |

Границы, принятые в ревью и не расширенные здесь:

- Grants §9.1: поставлен **global-admin API-путь** (подписанный initData + `requires_global_admin`, durable stop/clear, generation-CAS/409, audit, fail-closed 503). **Chat-admin own-scope и operator-UI в существующей админке остаются открытыми** — их в этом релизе нет.
- Source-reader: меняется только разрешение дубликата capability в `_l1_tool_subset`/`resolve_capabilities`; union turn-announcement 2.58.292 не меняется.
- Readiness: только чтение завершённого анализа (вкл. reuse по `content_hash`) и терминальное закрытие деферрала хода. Планировщик/квоты не добавляются.

## 2. Как применено

Продуктовые диффы, **без** review-коммитов и без `plans/**`:

```
# 1 grants:  git diff bfea4f164 08da2f337 -- services web bot.py tests config   (10 файлов)
# 2 source:  git diff 5e1fcc126 8fdd4388d                                        ( 2 файла)
# 3 readin:  git diff 5e1fcc126 e13056ba273                                      ( 4 файла)
git apply --3way <patch>   # x3, все «Applied ... cleanly», конфликтов/маркеров нет
```

Итог: **21 файл** изменён относительно `5e1fcc126`; `plans/reports/*` в продуктовый коммит не входят.

## 3. Union — побайтовое доказательство

файлы, затронутые ровно одним кандидатом (16 файлов), должны совпадать с его blob'ом байт-в-байт:

| Файл | blob релиза | blob кандидата | Вердикт |
|---|---|---|---|
| `bot.py` | `80f4fa7a8745062c4b6bd54cff566b4b30a7cb6a` | `80f4fa7a8745…` (grants) | MATCH |
| `services/action_grants.py` | `e4ecc34af396657a413cc216165bad313b6a96fb` | `e4ecc34af396…` (grants) | MATCH |
| `services/action_policy.py` | `361387ef403e65d622b05684888216c766c07c6c` | `361387ef403e…` (grants) | MATCH |
| `services/database.py` | `e952023af6503b8134a7a2631d9acf022a701fae` | `e952023af650…` (grants) | MATCH |
| `tests/test_action_control_api.py` | `751547bd789d08c7bc18494001dd17dc8f715c66` | `751547bd789d…` (grants) | MATCH |
| `tests/test_action_grants.py` | `01bbc0ec6a0a737af9b6699ed5f7f99a39158202` | `01bbc0ec6a0a…` (grants) | MATCH |
| `tests/test_lp11a_memory_topics.py` | `5a21f5cf2630b1c32d50a62b8e0e3bead5eca2ed` | `5a21f5cf2630…` (grants) | MATCH |
| `web/api/action_control.py` | `d677662823e8a0353826f42e213d81a3577e4c76` | `d677662823e8…` (grants) | MATCH |
| `web/app.py` | `7c549cc9513d2930335f188792383800e964da64` | `7c549cc9513d…` (grants) | MATCH |
| `services/direct_capabilities.py` | `eb91abea2e537cd8b89367ebbbd12ebf1ff60630` | `eb91abea2e53…` (source-reader) | MATCH |
| `tests/test_source_reader_turn_resolution.py` | `9f982a97d8168d544606f53f792f53a849c2ee01` | `9f982a97d816…` (source-reader) | MATCH |
| `services/direct_chat_service.py` | `d025e22807bcd5ce7d8470d80b78b192f864d0b6` | `d025e22807bc…` (readiness) | MATCH |
| `services/mca_vision.py` | `f872f98e30caa2731200c3fc1caa8716012b58ec` | `f872f98e30ca…` (readiness) | MATCH |
| `services/media_readiness.py` | `9c80b1b2cc908e33639988f8995fb0c712d6cd8e` | `9c80b1b2cc90…` (readiness) | MATCH |
| `tests/test_media_readiness_completed_analysis.py` | `8c89b8e3935100e4c6b3efa81905c63b63426a6f` | `8c89b8e39351…` (readiness) | MATCH |

(в таблице 15 строк: `plans/docs/param-registry-round1025.meta.md`, `tests/test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2/m4b3_status_e2e.py` относятся к version-only правке — раздел 5.)

**Пересечение кандидатов по файлам — пустое:** grants ∩ source-reader ∩ readiness = ∅. Отдельно подтверждено: `direct_capabilities.py` (source-reader) и `direct_chat_service.py` (readiness) — разные файлы, каждый байт-идентичен своему кандидату.

### 3.1 Единственный файл с расхождением баз: `services/tool_router.py`

`tool_router.py` трогает **только** grants-кандидат, но его база (`bfea4f164`, 2.58.291) ≠ база релиза (`5e1fcc126`, 2.58.292): 2.58.292 добавил в тот же файл 91 строку (self-diag аргументы probe, image-edit budget/reason, A5/D7 reserve).

Разложение хунков (дифф grants-кандидата по файлу — 3 хунка, +35/−1):

| # | Регион | Что добавляет | Пересечение с 2.58.292 |
|---|---|---|---|
| 1 | `ToolContext.__init__` (~2118) | параметр `authorization_ref` | нет (2.58.292: 6889, 8543, 8684+) |
| 2 | `ToolContext.__init__` (~2236) | нормализация/присвоение `self.authorization_ref` | нет |
| 3 | `ToolRouter.dispatch` (~2323) | `verify_dispatch` + `bind/reset_dispatch_decision` (fail-closed) | нет |

Доказательства:

1. `git diff bfea4f164 08da2f337 -- services/tool_router.py` и `git diff 5e1fcc126 -- services/tool_router.py` **идентичны посимвольно** после исключения строки `index …` (64 строки каждая, 3 хунка, длина 3807 байт) → ни один хунк не потерян, не слит и не переупорядочен; правки 2.58.292 в других регионах не затронуты.
2. Независимый 3-way merge в git: `git merge-tree --write-tree 5e1fcc126 08da2f337` (merge-base = `bfea4f164`) даёт дерево `f26d6022f95482cc40f125779ea4c6401eaa346d`, в котором `services/tool_router.py` = `9186fed91c057052950b3b55d972a7a177bdb04f` — ровно blob релиза.
3. Полный дифф того же merge-tree против рабочего дерева релиза по путям `services web bot.py tests config` даёт **только** два source-reader файла (т.е. grants-часть совпала полностью, включая `tool_router.py`).

Вывод: итоговое содержимое — заявленный union (grants + 2.58.292 без потерь).

## 4. Миграция v52 (критично)

Runner (`services/database.py::_run_migrations`): `current = PRAGMA user_version`, шаги сортируются по `version`, применяются только `version > current`, книга `schema_migrations` дописывается `INSERT OR REPLACE`, `user_version` фиксирует сам шаг. Цепочка — упорядоченный список, не хардкод последней версии.

**v51-shaped БД получена настоящим кодом 2.58.292** (отдельный чистый checkout базы): `DatabaseService(path).initialize()` → `user_version = 51`, 231 объект, книга `1…51`, таблиц `action_grants*` нет, `max(step)=51`.

**Проверка на этой БД кодом релиза** (`scripts` прогон, JSON-выгрузка):

| Сценарий | Результат |
|---|---|
| 51 → 52 | `user_version` 51→52; добавлено **ровно 12 объектов** = 5 таблиц (`action_grants`, `action_grant_usages`, `action_control_state`, `action_control_audit`, `action_managed_actions`) + 7 индексов (`idx_action_grants_scope_state`, `idx_action_grants_owner`, `idx_action_grants_order`, `idx_action_grants_expiry`, `idx_action_grant_usages_grant`, `idx_action_managed_scope_state`, `idx_action_control_audit_scope_time`); удалённых объектов 0; изменённого SQL существующих объектов 0; книга: добавлена ровно `52 / action_grants_v52`, перезаписанных версий 0 |
| Второй `initialize()` на той же БД | ничего не добавлено/удалено/изменено, книга не перезаписана (`no-op`) |
| БД уже на 52 (искусственно удалён `idx_action_control_audit_scope_time`) | шаг **не перезапустился** — индекс остался отсутствующим (`dropped_index_still_absent = true`), книга не перезаписана → гейт по `version > current`, а не безусловный DDL |
| Будущая v53 | синтетический `MigrationStep(53, "probe_v53")`, добавленный к реальной цепочке: применён (`user_version` 52→53, `probe_v53` в книге, таблица создана) → цепочка упорядоченная, v53 не пропускается |
| Свежая БД (0) | проходит всю цепочку до 52; в книге `52 / action_grants_v52`; 12 grants-объектов на месте |

**v53 (shop) в релиз не добавлен.** `migration_steps()` = 52 шага, `1…52`, без дублей, отсортированы, `max = 52`. В `services/database.py` константы версий заканчиваются на `_SCHEMA_VERSION_ACTION_GRANTS = 52`.

Провенанс backup-guard: на копии v51 runner штатно создал `pre_migration_20261202_085000_258c0ff2.db` (VACUUM INTO + read-back) — путь в scratch-каталоге, репозиторий не затронут.

## 5. Версия 2.58.293

Метод: `bytes.replace(b"2.58.292", b"2.58.293")` по 5 файлам; предварительно проверено, что `2.58.293` в них не встречается.

| Файл | Вхождений | Обратная замена восстанавливает blob |
|---|---|---|
| `config/settings.py` | 1 | да |
| `plans/docs/param-registry-round1025.meta.md` | 1 | да |
| `tests/test_q07_field_stats.py` | 3 | да |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 | да |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 | да |

Итого **5 файлов / 9 вхождений**; `git diff` против базы по этим файлам = 9 удалённых / 9 добавленных строк, каждая пара отличается только версией. Исторические версионные строки внутри отчётов/evidence не переписывались.

## 6. Тесты (venv проекта, Python 3.12)

Прогоны на релизе и на чистом `5e1fcc126`, одинаковые списки файлов, junit-сравнение имён падений.

| Набор | Релиз | База `5e1fcc126` | Имена падений |
|---|---|---|---|
| Core: `test_action_grants`, `test_action_control_api`, `test_lp11a_memory_topics`, `test_source_reader_turn_resolution`, `test_media_readiness_completed_analysis`, `test_tool_router` | **113 passed, 0 failed** | 58 passed, 0 failed (без 4 новых файлов) | — |
| Action-runtime (6 `test_action_runtime_*.py`) | **174 passed, 0 failed** | 174 passed, 0 failed | — |
| Direct/capability-adjacent (12 файлов: `asap7_direct_l1`, `direct_l1_corrective_r1`, `direct_l1_l1d_contract`, `soul1_capability_registry/fallbacks/intent`, `ur_turn_engine`, `ur_search_first`, `evol_evidence_routing`, `p1_semantic_routing_demotions`, `selfdiag_corrective_research`, `addtr_tools_minifix`) | **372 passed, 4 failed** | 372 passed, 4 failed | **идентичны** |
| Media/vision (18 файлов: `evol_vision_sync_core/wave2`, `p0_media_bind_f2`, `p0_media_phantom_intent`, `p0_vision_fix_core`, `p0_vision_download_transport`, `rc_target_media_evidence`, `direct_execution_image_edit_derivation`, `asap5_integration_w3`, `asap5_image_admin`, `evol011_vision_telemetry`, `evol019_vision_recognition`, `vision_adapt`, `factcheck_media_2026_10_25`, `media_execution_asap32`, `p0_goal_media_2026_11_25`, `unified_image_request_round1026`, `p0_meme_image_only`) | **492 passed, 38 skipped, 8 failed** | 492 passed, 38 skipped, 8 failed | **идентичны** |
| 17-файловый migration differential | **481 passed, 15 failed** | 481 passed, 15 failed | **идентичны** |
| Точечно: `test_control_route_fails_closed_when_db_dependency_unbound`, `test_control_db_dependency_is_typed_and_fail_closed` | **2 passed** | — | — |

Автоматическое сравнение junit (`failures(release) == failures(base)`): `True` для всех наборов; количество тест-кейсов совпадает (376/376, 538/538, 496/496).

**Предсуществующие падения (идентичны на базе, name-for-name):**

1. `test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit`
2. `test_selfdiag_corrective_research.py::TestContinuationContext::test_continuation_plan_uses_real_ledger_report_and_reads_code`
3. `test_selfdiag_corrective_research.py::test_direct_l1_addendum_and_outage_keeps_previous_decision`
4. `test_addtr_tools_minifix.py::test_l1_seam_announce_then_execute_once`
5. 8 × `test_asap5_integration_w3.py::TestNostalgiaProvenance::{test_d01, test_d02, test_d03, test_d05, test_d06, test_d09, test_d13, test_d14}`
6. 15 × migration differential: `test_memory_communities_migration.py::{test_v44_registered_as_next_step_after_v43, test_v44_fresh_db_creates_contract_tables_and_columns, test_v44_repeat_run_is_noop_and_keeps_rows, test_v44_upgrades_v43_db_without_touching_v43_data}`, `test_evol016_prompt_journal_v39.py::{test_fresh_db_migrates_0_to_39, test_v39_restart_is_true_noop, test_v38_db_upgrades_to_v39_without_data_loss}`, `test_mca05_episodes_stories_round1027.py::{test_a12_parallel_topics_not_glued, test_a12_continuation_confirmed_glued, test_a12_continuation_rejected_stays_separate, test_contradiction_fixed_not_silently_resolved, test_revision_recheck_queue, test_lazy_mapping_only_with_confirmation, test_channel_reads_new_store_respects_excluded, test_channel_no_leak_of_excluded_via_legacy_fallback}`

Новые тест-файлы кандидатов на базе отсутствуют, поэтому их «красное» состояние на `5e1fcc126` проверялось в ревью кандидатов (grants r4, source-reader r1: 8 failed на базе, readiness r1: 5 failed на базе), а не повторно здесь.

## 7. Статические проверки

- `python -m compileall -q services web bot.py config handlers tools` → **exit 0**
- `python -m tests.routes_contract --check` → `CHECK OK: ...\tests\fixtures\routes_contract.json соответствует web/api/routes.py`
- `git diff --check` (worktree) и `git diff --cached --check` (индекс) → **exit 0**, замечаний нет

## 8. Границы изменений

Запрещённые области не затронуты:

- `prompts/**`, `media/**`, `requirements*`, `handlers/**`, `docker/**`, `docs/**` — **0 изменений**;
- `config/settings.py` — изменена только строка `APP_VERSION` (значения настроек не менялись);
- non-py ассеты `web/**` — **0**;
- `web/` изменён только `web/api/action_control.py` (новый роутер, §9.1 global-admin) и регистрация роутера в `web/app.py` — как и ожидалось.

Контроль DB-binding в `bot.py`: `await db.initialize()` (строка 346) → `action_grants.set_control_db(db)` (строка 351), прямой оператор вне fail-open `try`; закреплено тестами `test_bot_binds_control_db_directly_after_initialize` (AST-проверка порядка) и `test_control_route_fails_closed_when_db_dependency_unbound` (503 + `reason_code=grant_store_unavailable` + 0 записей в `action_control_state`).

## 9. Откат

- Целевой откат: **`5e1fcc12678530c44fb1b17fe5255e82c91c60a7`** (production 2.58.292) — deploy предыдущего SHA.
- Поведенческий откат кода безопасен и после применения v52: старый код таблицы `action_*` не читает, `user_version` остаётся 52, а runner применяет только `version > current`, поэтому повторный выкат 2.58.293 не перезапустит v52 и не тронет существующие данные.
- Полный schema-откат (если когда-либо потребуется): `DROP` пяти таблиц + `PRAGMA user_version = 51`; backfill отсутствует, существующие таблицы не менялись.

## 10. Остаточные риски

1. **`tool_router.py`** — единственный файл, собранный merge'ем, а не копией blob'а. Риск закрыт тремя независимыми проверками (идентичный дифф-текст, `git merge-tree` blob, полный дифф merge-tree по продуктовым путям) и прогоном `test_tool_router.py` + action-runtime наборов.
2. **Readiness RISK-1 (предсуществующая гонка):** если анализ завершится, пока ход ещё в длинной planner-стадии, sweep может доставить resume-ответ, а исходный ход затем ответит сам → два ответа на одно сообщение. Гонка была и на базе, фикс её сужает; проверяется post-deploy (ровно один ответ).
3. **Readiness TEST-1 (покрытие):** ветки `hash_bound=False` и проводка `deferred_intent_id`/`_close_turn_deferral` проверены независимыми пробами ревью, но штатного коммит-теста нет. Не блокер.
4. **Grants §9.1 неполон по замыслу:** chat-admin own-scope и operator-UI отсутствуют; API-путь global-admin — единственный поставленный.
5. **v53 (shop) в релизе нет** — следующий релиз; цепочка к нему готова (проверено синтетической v53).
6. **Live/Telegram/deploy не выполнялись** — это уровень DevOps: effective-state, реальная схема на проде, postdeploy-смоук и live-проверки readiness (в т.ч. отдельный замер `L1_PLAN latency_ms`, чтобы не зачесть фиксу чужую planner-задержку).
7. Наборы 6/8/15 падений предсуществующие и идентичны базе; они не связаны с диффом этого релиза, но остаются фоновым дрейфом тестов.

## 11. Готовность

Union трёх кандидатов собран, побайтово доказан по всем однозначным файлам и merge-доказан по `tool_router.py`; миграция v52 проверена на настоящей v51-shaped БД (51→52, no-op, already-52, будущая v53, свежая БД); версия 2.58.293 с обратной заменой; тесты и статические проверки без новых падений; запрещённые области не затронуты.

**Релиз готов к независимому assembly review** (с учётом ограничений раздела 10 — live/deploy остаются за DevOps).
