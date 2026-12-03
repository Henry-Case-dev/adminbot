# Release 2.58.305 — assembly (FROZEN candidate for independent review)

**Дата:** 2026-12-04
**Ветка:** `release-2-58-305` (создана от продуктового freeze 2.58.304 `85e0a1d68`)
**Worktree:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-305-b0da0cc08c8f-ff23973b`
**Линия:** production `/release-2-58-304`, НЕ master (master — divergent line).
**Состав:** одобренный exec follow-up `fix/prod-exec-followup-2-58-303` (`500df8ef2`, review r5 APPROVED, commit `4fba382bf`).
**Статус:** FROZEN. Деплой/рестарт/live-сообщения НЕ выполнялись.

## 1. Коммиты

| Роль | Commit | Описание |
|---|---|---|
| База линии (product freeze 2.58.304) | `85e0a1d68` | release(2.58.304): bump `2.58.303 -> 2.58.304`; родитель `247dc049a` (approved vote fixes `5fe13292e`) |
| Approved exec follow-up | `500df8ef2` | tip `fix/prod-exec-followup-2-58-303`: `0f69c2246`, `f9ae056fa`, `1ca601c02`, `a08100cbf`, `500df8ef2` (DEF-1 loop, OBS-1 settlement, OBS-2 detector) |
| Merge | `5309f6043` | real merge `--no-ff`; **parents `85e0a1d68` + `500df8ef2`**; tree `c143140fdf9ca9fdb807c860d172b73197077092` |
| Version bump | `f892c0358` | `2.58.304 -> 2.58.305` (5 файлов / 9 occurrences); tree `fb594ae216ef490fbd487c8cc6be98eb59cfc38a` — **продуктовый freeze** |
| Assembly-отчёт | tip `release-2-58-305` | docs-only поверх `f892c0358` (этот файл) |

**Merge decision:** `fix/prod-exec-followup-2-58-303` ответвлён от `b0890864c`
(2.58.303), поэтому fast-forward в 2.58.304 невозможен; выполнен реальный
merge `--no-ff`, оба родителя сохранены. Merge прошёл без конфликтов; продуктовый
diff ограничен exec follow-up: 4 `services/*` + 2 test-файла + отчёт фикса.

## 2. Version bump — 5 файлов / 9 occurrences

`APP_VERSION = "2.58.305"`; `git diff f892c0358^ f892c0358` = **9 insertions /
9 deletions** ровно в этих файлах:

| Файл | Occurrences |
|---|---|
| `config/settings.py` | 1 (`APP_VERSION`) |
| `plans/docs/param-registry-round1025.meta.md` | 1 (`**APP_VERSION:**`) |
| `tests/test_q07_field_stats.py` | 3 (1 docstring prod-base, 2 fixture `config_version`) |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 (`PROD_VERSION`) |

`git grep "2.58.304"` в этих 5 файлах — пусто; `2.58.305` — ровно 9.
Исторические `2.58.304` в `plans/reports/*`, `plans/features/**` и
`tests/test_vote_simulation_acceptance.py` намеренно не бампались (факт о
наблюдённом дефекте/история поставки, а не version-expectation).
`tests/version_contract.py` читает `APP_VERSION` динамически; второй источник
версии отсутствует.

## 3. Prompt pins / seals — не laundering

Exec follow-up не менял промпты/реестр/печати (`services/prompt_registry.py` и
prompt-файлы вне diff; `FACTORY_*` константы не в diff). Значения совпадают с
shipped 2.58.304:

| Проверка | Значение |
|---|---|
| `sha12(SHOP_TASK_PLAN_SYSTEM_PROMPT)` | `fdb020f0d8d8` == `FACTORY_REVISION_SEALS["shop.task_plan"][1]` |
| `FACTORY_REVISION_LABELS["shop.task_plan"]` | `shop-task-plan-04` == seal label |
| `FACTORY_SET_SHA256_12` / `factory_set_fingerprint()` | `e55b2833e4bf` (совпадают) |

Pins **идентичны** shipped 2.58.304: пересчёта не было, потому что менять было
нечего; аудит-тесты зелёные (§5).

## 4. Schema / DDL audit

- `git diff --quiet 85e0a1d68 HEAD -- services/database.py` → **exit 0**;
  blob `services/database.py` = `afd16c5dbf6e4eee6033b45f0888783196693fe2`
  на `85e0a1d68`, на merge, bump и HEAD — **байт-идентичен**.
- В diff `85e0a1d68..HEAD -- services` нет ни одной добавленной строки
  `CREATE TABLE|ALTER TABLE|CREATE INDEX|DROP TABLE|MIGRATION_STEP|SCHEMA_VERSION`.
- `SHOP_CLAIMS_SCHEMA_VERSION = 59`; `DIRECTIVES_SCHEMA_VERSION = 54`;
  `ACTION_GRANTS_SCHEMA_VERSION = 52` — без изменений.
- Exec follow-up использует существующие колонки/память
  (`DirectiveStepContext.expires_grace_seconds` — in-memory; OBS-1 —
  существующие order/directive states; OBS-2 — код `response_extent`).

**Вердикт: code-only release, schema v59, новой миграции нет, backup/restore не нужен.**

## 5. Тесты (release worktree, venv проекта)

| Набор | Результат |
|---|---|
| Exec follow-up suite `tests/test_prod_exec_followup_2026_12_04.py` | **61 passed** |
| Vote simulation `tests/test_vote_simulation_acceptance.py` | **25 passed, 0 xfail/xpass** |
| Targeted vote 6 файлов (vote lifecycle, simulation, action grants, handlers, store, effects) | **111 passed** |
| Targeted exec 6 файлов (managed_directives, schedule_calendar, prod_agentic, shop_task_delivery_state, shop_agentic_execution, new) | **197 passed** |
| Broad `-k "shop or vote or grant or managed_directive or schedule_calendar"` (candidate) | **815 passed, 4 failed** |
| Тот же broad на базе `85e0a1d68` | **815 passed, 4 failed** — те же 4 |
| Version contract `tests/test_release_manifest.py` | **20 passed** |
| Prompt audit (`test_evol018_prompt_audit`, `test_p0_prompts_core`, `test_expression_isolation_followup`) | **24 passed** |
| `test_task_plan_prompt_pins_match_registry` | **1 passed** |
| Shared vote-файлы vs `5fe13292e` | **byte-identical** (`git diff --quiet` exit 0) |
| `compileall` изменённых `.py` (10 файлов) | exit 0 |
| `git diff --check 85e0a1d68 HEAD` | exit 0 |

**4 broad failures — ровно pre-existing на `85e0a1d68`, не регрессии:**

1. `tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
2. `tests/test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`
3. `tests/test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`
4. `tests/test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`

Все четыре — `grant_unavailable` / `enqueued=False` при фиксированном `NOW`
(2026-12-02) позади реального времени; baseline `85e0a1d68` падает идентично
(815/4). Новых падений относительно baseline нет.

**Честная заметка:** первый прогон `tests/test_release_manifest.py` дал
`19 passed, 1 failed` (`test_moved_checkout_after_manifest_is_mismatch_with_both_shas`,
assertion на `.deploy` состоянии) — это order/state-зависимый прогон, не
version-контракт: тест проходит в изоляции, и полный файл на повторном прогоне
дал **20 passed**. Version-контракт 2.58.305 подтверждён.

## 6. Файлы изменены относительно `85e0a1d68` (12 файлов)

Exec follow-up: `services/direct_chat_service.py`, `services/managed_directives.py`,
`services/response_extent.py`, `services/shop_execution.py`,
`tests/test_prod_exec_followup_2026_12_04.py` (new),
`tests/test_shop_task_delivery_state.py`, `plans/reports/prod-exec-followup-2026-12-04.md` (new).
Bump: `config/settings.py`, `plans/docs/param-registry-round1025.meta.md`,
`tests/test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2_status_e2e.py`,
`tools/ui_mod_acl_m4b3_status_e2e.py`.
Assembly-отчёт: `plans/reports/release-2.58.305-assembly.md` (new, этот файл).

## 7. Deployment steps (НЕ выполнялись в этой задаче)

1. Опубликовать ветку non-force: `git push origin release-2-58-305`.
2. На production-хосте (`/var/www/admin_bot`, SSH `root@192.255.209.205`):
   `git fetch origin --prune` → `git checkout -B release/2.58.305 f892c0358`
   (деплоится **продуктовый freeze** `f892c0358`; docs-only коммит этого отчёта
   после него на продукт не влияет; `git pull --ff-only` не используется).
3. Проверить exact identity до старта: `git rev-parse HEAD` == `f892c0358`.
4. Записать канонический deploy-manifest: `venv/bin/python tools/release_manifest.py`
   (эффект `deploy` по умолчанию; пишет `.deploy/release.json` для текущего checkout).
5. Проверить `.deploy/release.json` **до рестарта**: `deployed_sha == f892c0358`,
   `version == "2.58.305"`, `effect == "deploy"`. Без шага 4 `deploy_identity`
   вернёт `sha_conflict`/`mismatch` (старый манифест 2.58.304 против нового HEAD)
   или `local_unverified` (манифеста нет) — identity-check не пройдёт.
6. `systemctl restart admin_bot` (единственный штатный рестарт).
7. Дождаться `active`, затем post-deploy checks (§8).
8. Если проверки не прошли — rollback (§9), без ожидания.

## 8. Post-deploy checks (обязательны, агентские)

- **Identity:** `.deploy/release.json`/`ADMINBOT_DEPLOYED_SHA` — verified,
  `deployed_sha == f892c0358`; `git rev-parse HEAD` == `f892c0358`.
- **Version:** `APP_VERSION == "2.58.305"`; `/healthz` — HTTP 200
  `{"status":"ok","version":"2.58.305"}`; `/api/status` (signed initData) —
  `bot.version=2.58.305`, `state=polling`.
- **Health:** unit active, `NRestarts` не растёт; ошибок старта в journal нет
  (кроме известных pre-existing классов).
- **Schema:** `PRAGMA user_version`/schema не изменился (v59); в логе нет новых
  `migration v60+`; migration step list тот же; `DIRECTIVES` 54 / `ACTION_GRANTS` 52.
- **Settings/registry:** per-chat настройки, overrides, prompt-реестр читаются;
  `factory_set_fingerprint() == e55b2833e4bf`; effective prompts без сброса.
- **Journal:** `journalctl -u admin_bot --since "<deploy start ISO>" --no-pager`;
  нет новых ERROR-классов, связанных с exec follow-up (interval last-slot
  grace, multi-run settlement, direct split); shop/vote/direct события пишутся.
  Известные pre-existing классы (restart-индуцированные `worker_lost` INCIDENT,
  антишумовые anticliche fetch-ERROR) не считать регрессией, если класс/частота
  те же; новый класс или заметный рост частоты — разбирать.
- **Disk:** `python manage.py disk audit` и `python manage.py disk cleanup --apply`
  (deploy-пул keep=2); свободное место в норме.
- **Pending/orphans:** нет зависших `task_jobs`/`action_directives` без владельца;
  `worker_lost`/attempt counters без аномалий.
- **Smoke (deploy-time, ТОЛЬКО read-only):** `/healthz` 200, `/api/status`
  (version/state), `/info` и `/shop`-панель читаются, registry/pins читаются,
  БД — read-only счётчики. В deploy-гейте НЕТ write-действий.
- **Functional acceptance (отдельный live-step, НЕ deploy-gate):** только в
  каноническом тестовом чате `config/test_environment.py::TEST_CHAT_ID`
  («Тестовая»). Для exec follow-up полезны live-проверки: interval-задача с
  последним слотом на границе термина, multi-run order label `EXECUTING` до
  terminal, direct-ответ на явный запрос «отдельными сообщениями» и негативные
  формулировки (single message). Cleanup своих тестовых сообщений/заказов/
  директив обязателен; рабочие/личные чаты не трогаются.

## 9. Code-only rollback

- **Rollback target:** `85e0a1d68` (product freeze 2.58.304).
- **Sequence:** checkout `85e0a1d68` →
  `venv/bin/python tools/release_manifest.py --effect rollback` →
  проверить `.deploy/release.json` (`deployed_sha == 85e0a1d68`,
  `version == "2.58.304"`, `effect == "rollback"`) → `systemctl restart admin_bot`.
  Без перезаписи манифеста identity после rollback даст `sha_conflict`
  (манифест 2.58.305 против checkout 2.58.304). Схема та же (v59), миграций нет,
  backup/restore не требуется.
- **Caveat (in-flight):** на rollback возвращается старое поведение — последний
  interval-слот снова теряется на границе термина; multi-run заказ снова может
  преждевременно пометиться `DELIVERED`; direct-ответ больше не делится на
  явный запрос. Потери данных нет: все изменения — runtime-семантика в
  существующих колонках; новые `DirectiveStepContext.expires_grace_seconds`
  in-memory, directive/order записи читаются обоими кодами.
- Branch-level revert (альтернатива): `git revert -m 1 5309f6043` + revert bump,
  затем тот же `venv/bin/python tools/release_manifest.py --effect rollback`
  перед restart; деплой `85e0a1d68` эквивалентен и проще.

## 10. Итог

Release 2.58.305 собран на production-линии поверх 2.58.304: approved exec
follow-up `500df8ef2` влит real-merge (`5309f6043`, parents `85e0a1d68` +
`500df8ef2`), версия `2.58.305` (5/9), pins `e55b2833e4bf` / `fdb020f0d8d8`
(`shop-task-plan-04`) без laundering, schema v59 без миграции и DDL,
`services/database.py` байт-идентичен. Тесты: 61 exec + 25 simulation (no xfail)
+ 111 targeted vote + 197 targeted exec + 815/4 broad (те же 4 pre-existing, что
815/4 на `85e0a1d68`) + 20 version contract + 24 audit + 1 pin; compileall и
diff-check OK. **Frozen; деплой не выполнялся.**

**Зависимость:** 2.58.304 (`85e0a1d68`) сейчас под независимым review. Если тот
review потребует изменений в 2.58.304, эта ветка должна быть перебазирована на
исправленный 2.58.304 freeze (повторный merge exec-ветки + bump), а этот отчёт
обновлён. Продуктовая часть 2.58.305 от этого не зависит по коду, но точная
identity/деплой-цепочка изменится.
