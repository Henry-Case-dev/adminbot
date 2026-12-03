# Release 2.58.303 — assembly (FROZEN candidate for independent review)

**Дата:** 2026-12-03
**Ветка:** `release-2-58-303` (создана от `release-2-58-302`)
**Worktree:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-303-cbfc5176961a-c8150dbf`
**Линия:** production `/release-2-58-302`, НЕ master (master — divergent line).
**Статус:** FROZEN. Деплой/рестарт/live-сообщения НЕ выполнялись.

## 1. Коммиты

| Роль | Commit | Описание |
|---|---|---|
| База линии | `ef79fbed0` | tip `release-2-58-302` (4 docs-коммита после продуктового `a1d2f2bf7`) |
| Продуктовый 2.58.302 | `a1d2f2bf7` | production 2.58.302 product freeze |
| Approved corrective | `79a05c0f0` | r2 fix P1/P2/P3 (parent `58ba2700f`, base `a1d2f2bf7`) |
| Merge | `6080c1143` | real merge `--no-ff` ветки `fix/prod-agentic-delivery-2026-12-03` |
| Version bump | `67b9c92a4` | `2.58.302 -> 2.58.303` (5 files / 9 occurrences) |
| Freeze candidate | tip `release-2-58-303` | этот assembly-отчёт |

**Merge decision:** ветки разошлись от `a1d2f2bf7` (`release-2-58-302` ушла на 4 docs-коммита, fix — на 2 продуктовых), fast-forward невозможен → выполнен реальный merge `--no-ff` (`6080c1143`). История сохраняет оба родителя; продуктовый diff ограничен approved corrective + version bump.

## 2. Version bump

`APP_VERSION = "2.58.303"`. Ровно **5 файлов / 9 occurrences** (шаблон `62cbd465d`):

| Файл | Occurrences |
|---|---|
| `config/settings.py` | 1 (`APP_VERSION`) |
| `plans/docs/param-registry-round1025.meta.md` | 1 (`**APP_VERSION:**`) |
| `tests/test_q07_field_stats.py` | 3 (1 docstring prod-base, 2 fixture `config_version`) |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 (`PROD_VERSION`) |

`git grep -c "2.58.303"` = ровно эти 9. Остальные `2.58.302` — исторические ссылки в
`plans/reports/*` и в комментариях corrective («2.58.302 live acceptance»); они
намеренно не бампались. `tests/version_contract.py` (`tests/test_release_manifest.py`)
— **20 passed**.

## 3. Prompt pins / seals — не laundering

Corrective менял только один канон — `shop.task_plan` (P1 separate-message + P3
`clock.*`). Merge/version bump промпты не меняли.

| Проверка | Значение |
|---|---|
| `sha12(SHOP_TASK_PLAN_SYSTEM_PROMPT)` | `fdb020f0d8d8` == `FACTORY_REVISION_SEALS["shop.task_plan"][1]` |
| `FACTORY_REVISION_LABELS["shop.task_plan"]` | `shop-task-plan-04` == seal label |
| `FACTORY_SET_SHA256_12` / `factory_set_fingerprint()` | `e55b2833e4bf` (совпадают) |

Доказательство осознанности (не подгонка): `test_evol018_prompt_audit.py` (factory
seals vs labels/text) — green; `test_p0_prompts_core.py` и
`test_expression_isolation_followup.py` сверяют литерал с фактической печатью набора;
`test_task_plan_prompt_pins_match_registry` — green. Значения совпадают с r2-кандидатом
`79a05c0f0` (пересчёт был выполнен и проверен в corrective, не в assembly).

## 4. Тесты (release worktree, venv проекта)

| Набор | Результат |
|---|---|
| `tests/test_prod_agentic_delivery_258302.py` | **18 passed** |
| Targeted 14-file set + `test_evol018_prompt_audit.py` (deselect pre-existing pointer) | **350 passed, 1 deselected** |
| Broad `-k "shop or directive or schedule_calendar or action_grant"` (including `test_shop_union_grants`) | **786 passed, 4 failed** |
| `tests/test_release_manifest.py` (version contract) | **20 passed** |
| `compileall` изменённых `.py` | exit 0 |
| `git diff --check` | exit 0 |

**4 broad failures — ровно pre-existing на `a1d2f2bf7` (сравнение с базой/ревью
corrective), не регрессии:**

1. `tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
   (`ActionGrantsPort.issue_for_order → None`).
2-4. `tests/test_shop_union_grants.py` — 3 теста (`grant_unavailable`).

**Pre-existing, deselected/известный:** `tests/test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
(устаревший указатель `lore_worker.py:709`; падает и на `a1d2f2bf7`).

Никаких новых падений относительно базы нет.

## 5. Schema check — миграция НЕ добавляется (доказано)

- `git diff --quiet ef79fbed0..HEAD -- services/database.py` → **exit 0**
  (`database.py` байт-идентичен базе линии).
- Список migration steps в `services/database.py` на `ef79fbed0` и `HEAD` идентичен
  (`Compare-Object` — пусто); новых `MIGRATION_STEP_NAME` нет.
- В diff `ef79fbed0..HEAD -- services` нет ни одной добавленной строки
  `CREATE TABLE|ALTER TABLE|CREATE INDEX|DROP TABLE|MIGRATION_STEP|SCHEMA_VERSION`.
- `DIRECTIVES_SCHEMA_VERSION = 54`, `ACTION_GRANTS_SCHEMA_VERSION = 52` — без изменений.
  Действующая схема остаётся **v59** (`_migrate_shop_claims_v59`); Runner на деплое
  увидит тот же набор шагов и не выполнит миграцию.
- `extend_grant_expiry` использует существующую колонку `action_grants.expires_at`
  (DDL 0). Новые поля плана (`deliver.text` как список, `clock.*`, `loop.separate`)
  живут в существующих `trigger_json`/`steps_json`/`limits_json`.

**Вердикт: code-only release, schema v59, новой миграции нет, backup/restore не нужен.**

## 6. Файлы изменены относительно `ef79fbed0` (16 файлов)

Продуктовый corrective + bump:
`bot.py`, `services/action_grants.py`, `services/managed_directives.py`,
`services/prompt_registry.py`, `services/shop_execution.py`,
`services/shop_task_effect.py`, `services/shop_task_plan.py`,
`config/settings.py`, `plans/docs/param-registry-round1025.meta.md`,
`tests/test_prod_agentic_delivery_258302.py` (new), `tests/test_p0_prompts_core.py`,
`tests/test_expression_isolation_followup.py`, `tests/test_q07_field_stats.py`,
`tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`,
`plans/reports/prod-agentic-delivery-2026-12-03.md` (freeze report corrective).

## 7. Deployment steps (НЕ выполнялись в этой задаче)

1. Опубликовать ветку non-force: `git push origin release-2-58-303`.
2. На production-хосте (`/var/www/admin_bot`, SSH `root@192.255.209.205`):
   `git fetch origin --prune` → `git checkout -B release/2.58.303 origin/release-2-58-303`
   (один фактический набор команд; tip `origin/release-2-58-303` = `3e8b65a8a`;
   `git pull --ff-only` не используется).
3. Проверить exact identity до старта: `git rev-parse HEAD` == `3e8b65a8a`.
4. Записать канонический deploy-manifest: `venv/bin/python tools/release_manifest.py`
   (эффект `deploy` по умолчанию — тот же вызов, что в README; пишет
   `.deploy/release.json` для текущего checkout).
5. Проверить `.deploy/release.json` **до рестарта**: `deployed_sha == 3e8b65a8a`,
   `version == "2.58.303"`, `effect == "deploy"`. **Без шага 4** `deploy_identity`
   вернёт `sha_conflict`/`mismatch` (в манифесте остался старый 2.58.302 против
   нового HEAD) или `local_unverified` (манифеста нет) — §8 identity-check
   пройти не сможет.
6. `systemctl restart admin_bot` (единственный штатный рестарт).
7. Дождаться `active`, затем post-deploy checks (§8).
8. Если проверки не прошли — rollback (§9), без ожидания.

**Почему `3e8b65a8a`, а не `f25732a2f`:** разница между `f25732a2f` и
`3e8b65a8a` — только `plans/reports/release-2.58.303-assembly.md`
(docs-only REL-303-DEPLOY-01); `.py`, промпты и pins байт-идентичны
(`git diff --stat f25732a2f..3e8b65a8a` = 1 docs-файл). Поэтому развёрнутое
продуктовое поведение — approved corrective (`67b9c92a4` / merge `6080c1143`) —
не меняется; identity-gate сравнивает с фактическим tip ветки `3e8b65a8a`.

## 8. Post-deploy checks (обязательны, агентские)

- **Identity:** `.deploy/release.json`/`ADMINBOT_DEPLOYED_SHA` — verified,
  `deployed_sha == 3e8b65a8a`; `git rev-parse HEAD` == `3e8b65a8a`.
- **Version:** `APP_VERSION == "2.58.303"`; `/healthz` — HTTP 200
  `{"status":"ok","version":"2.58.303"}`; `/api/status` (signed initData) —
  `bot.version=2.58.303`, `state=polling`.
- **Health:** unit active, `NRestarts` не растёт; ошибок старта в journal нет
  (кроме известных pre-existing классов).
- **Schema:** `PRAGMA user_version`/schema не изменился (v59); в логе нет новых
  `migration v60+`; migration step list тот же.
- **Settings/registry:** per-chat настройки, overrides, prompt-реестр читаются;
  `factory_set_fingerprint() == e55b2833e4bf`; effective prompts без сброса.
- **Journal:** `journalctl -u admin_bot --since "<deploy start ISO>" --no-pager`
  (например `--since "2026-12-03 21:00"`); нет новых ERROR-классов, связанных
  с corrective; shop/directive события пишутся. Известные pre-existing классы
  2.58.302 — restart-индуцированные `worker_lost` INCIDENT и антишумовые
  anticliche fetch-ERROR — не считать регрессией, если класс/частота те же;
  новый класс или заметный рост частоты — разбирать.
- **Disk:** `python manage.py disk audit` и `python manage.py disk cleanup --apply`
  (deploy-пул keep=2); свободное место в норме.
- **Pending/orphans:** нет зависших `task_jobs`/`action_directives` без владельца;
  `worker_lost`/attempt counters без аномалий.
- **Smoke (deploy-time, ТОЛЬКО read-only):** `/healthz` 200, `/api/status`
  (version/state), `/info` и `/shop`-панель читаются, registry/pins читаются,
  БД — read-only счётчики. В deploy-гейте НЕТ write-действий.
- **Functional acceptance (отдельный live-step, НЕ deploy-gate):** только в
  каноническом тестовом чате `config/test_environment.py::TEST_CHAT_ID`
  («Тестовая»); создаёт записи (at-order, multi-message, interval `clock.local`)
  и требует cleanup своих тестовых сообщений/заказов/директив
  (`tools/telegram_e2e` delete + admin cancel). Рабочие/личные чаты не трогаются.

## 9. Code-only rollback

- **Rollback target:** `a1d2f2bf7` (2.58.302 product freeze).
- **Sequence (согласовано с §7):** checkout `a1d2f2bf7` →
  `venv/bin/python tools/release_manifest.py --effect rollback` →
  проверить `.deploy/release.json` (`deployed_sha == a1d2f2bf7`,
  `version == "2.58.302"`, `effect == "rollback"`) → `systemctl restart admin_bot`.
  Без перезаписи манифеста identity после rollback даст `sha_conflict`
  (манифест 2.58.303 против checkout 2.58.302). Схема та же (v59), миграций
  нет, backup/restore не требуется.
- **Caveat (review R3):** директивы, созданные под 2.58.303-синтаксисом
  (список `deliver.text`, `clock.*`, `loop.separate`), старым кодом не исполнятся;
  продлённые `expires_at` грантов останутся в БД. Перед rollback:
  отменить/дождаться такие активные директивы (admin cancel API / `cancel_directive`),
  затем checkout → manifest(`--effect rollback`) → restart. Это не меняет schema
  и не требует restore.
- Branch-level revert (альтернатива): `git revert -m 1 6080c1143` (merge) +
  bump-revert, затем тот же `venv/bin/python tools/release_manifest.py`
  (`--effect rollback`) перед restart; деплой product freeze `a1d2f2bf7`
  эквивалентен и проще.

## 10. Итог

Release 2.58.303 собран на production-линии: approved corrective `79a05c0f0`
влит real-merge (`6080c1143`), версия `2.58.303` (5/9), pins `e55b2833e4bf` /
`fdb020f0d8d8` (`shop-task-plan-04`) без laundering, schema v59 без миграции,
тесты: 18 новых + 350 targeted (1 pre-existing deselected) + 786/4 pre-existing broad,
compileall/diff-check OK. **Frozen; деплой не выполнялся.**
