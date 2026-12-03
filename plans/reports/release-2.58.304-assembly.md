# Release 2.58.304 — assembly (FROZEN candidate for independent review)

**Дата:** 2026-12-04
**Ветка:** `release-2-58-304` (создана от `release-2-58-303`/`b0890864c`)
**Worktree:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-304-009e2267c2da-69dabbdd`
**Линия:** production `/release-2-58-303`, НЕ master (master — divergent line).
**Состав:** ТОЛЬКО одобренные vote-фиксы (`fix/vote-rec-01-2026-12-04`, review `2c2c49515`).
Exec-followup (`fix/prod-exec-followup-2-58-303`, `a08100cbf`) НЕ включён — выходит отдельно.
**Статус:** FROZEN. Деплой/рестарт/live-сообщения НЕ выполнялись.

## 1. Коммиты

| Роль | Commit | Описание |
|---|---|---|
| База линии | `b0890864c` | tip `release-2-58-303` = 2.58.303 delivery (product freeze `f25732a2f`) |
| Approved vote fixes | `5fe13292e` | `fix/vote-rec-01-2026-12-04`: `93bd74f79` (VOTE-REC-01), `44fc9e41d` (GRANT-WINDOW-01 + VOTE-SELFCLOSE-01), `32151d29c`/`5fe13292e` (docs) |
| Merge | `247dc049a` | real merge `--no-ff` `fix/vote-rec-01-2026-12-04` (parents `b0890864c` + `5fe13292e`), tree `9198f81013ce…` |
| Version bump | `85e0a1d68` | `2.58.303 -> 2.58.304` (5 files / 9 occurrences), tree `4100833b5fde…` |
| Freeze candidate | tip `release-2-58-304` | этот assembly-отчёт (docs-only поверх `85e0a1d68`) |

**Merge decision:** `fix/vote-rec-01-2026-12-04` — прямой потомок `b0890864c`
(4 линейных коммита), поэтому fast-forward технически возможен; выполнен
**реальный merge `--no-ff`** (`247dc049a`), чтобы сохранить границу релиза и
оба родителя в истории. Продуктовый diff merge ограничен approved vote-фиксами
(4 `services/*` + тесты + отчёт), без exec-followup и без prompt/DDL/flag/Stars.

## 2. Разрешение shared test files (review §5)

Фикс-ветка уже **портировала** harness из acceptance-lane и сняла xfail
(`93bd74f79`), поэтому её версии — авторитетные. Проверка на release-ветке:

| Проверка | Результат |
|---|---|
| `git diff --quiet 5fe13292e -- tests/test_vote_simulation_acceptance.py tests/support/vote_simulation.py tests/test_action_grants.py tests/test_shop_vote_lifecycle.py` | **exit 0** — 4 файла байт-идентичны `5fe13292e` |
| `xfail` в этих 4 файлах | **нет** |
| `_install_grant_clock` | `tests/support/vote_simulation.py:451` (def) и `:502` (install) |
| Simulation suite | **25 passed**, 0 xfailed/xpassed |

Т.е. shared-файлы взяты в редакции `fix/vote-rec-01-2026-12-04` (не xfail-версия
acceptance-lane, без consume-only clock). Simulation-lane отдельно не мержился:
её harness уже внутри фикс-ветки, а её собственные версии файлов перекрываются.

## 3. Version bump

`APP_VERSION = "2.58.304"`. Ровно **5 файлов / 9 occurrences** (шаблон `67b9c92a4`):

| Файл | Occurrences |
|---|---|
| `config/settings.py` | 1 (`APP_VERSION`) |
| `plans/docs/param-registry-round1025.meta.md` | 1 (`**APP_VERSION:**`) |
| `tests/test_q07_field_stats.py` | 3 (1 docstring prod-base, 2 fixture `config_version`) |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 (`PROD_VERSION`) |

`git diff 85e0a1d68^ 85e0a1d68` = **9 insertions / 9 deletions** в этих 5 файлах;
`git grep -c "2.58.303"` в этих 5 файлах пуст, `2.58.304` = ровно 9. Исторические
`2.58.303` в `plans/reports/*` и комментарий `tests/test_vote_simulation_acceptance.py:854`
(«the live 2.58.303 …») намеренно не бампались — это факт о наблюдённом дефекте,
а не version-expectation. `tests/version_contract.py` читает `APP_VERSION`
динамически; `tests/test_release_manifest.py` — **20 passed**.

## 4. Prompt pins / seals — не laundering

Vote-фиксы не меняли ни один промпт/реестр/печать (diff не трогает
`services/prompt_registry.py` и prompt-файлы). Значения совпадают с shipped 2.58.303:

| Проверка | Значение |
|---|---|
| `sha12(SHOP_TASK_PLAN_SYSTEM_PROMPT)` | `fdb020f0d8d8` == `FACTORY_REVISION_SEALS["shop.task_plan"][1]` |
| `FACTORY_REVISION_LABELS["shop.task_plan"]` | `shop-task-plan-04` == seal label |
| `FACTORY_SET_SHA256_12` / `factory_set_fingerprint()` | `e55b2833e4bf` (совпадают) |

Доказательство осознанности: pins **идентичны** shipped 2.58.303 (пересчёта не
было, потому что нечего пересчитывать); аудит-тесты зелёные:
`test_evol018_prompt_audit.py` + `test_p0_prompts_core.py` +
`test_expression_isolation_followup.py` = **24 passed**;
`test_task_plan_prompt_pins_match_registry` = **1 passed**.

## 5. Тесты (release worktree, venv проекта)

| Набор | Результат |
|---|---|
| Targeted 6 файлов (vote lifecycle, simulation, action grants, handlers, store, effects) | **111 passed** |
| `tests/test_vote_simulation_acceptance.py` (simulation suite) | **25 passed, no xfail** |
| Broad `-k "shop or vote or grant or managed_directive or schedule_calendar"` (candidate) | **815 passed, 4 failed** |
| Тот же broad на базе `b0890864c` | **786 passed, 4 failed** — те же 4 |
| `tests/test_release_manifest.py` (version contract) | **20 passed** |
| Prompt audit (3 файла, см. §4) | **24 passed** |
| `test_task_plan_prompt_pins_match_registry` | **1 passed** |
| `compileall` изменённых `.py` | exit 0 |
| `git diff --check b0890864c HEAD` | exit 0 |

**4 broad failures — ровно pre-existing на `b0890864c`, не регрессии:**

1. `tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
2. `tests/test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`
3. `tests/test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`
4. `tests/test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`

Все четыре — `grant_unavailable` / `enqueued=False` при фиксированном `NOW`
(2026-12-02) позади реального времени; база `b0890864c` падает идентично
(786/4). Новых падений относительно базы нет.

## 6. Schema check — миграция НЕ добавляется (доказано)

- `git diff --quiet b0890864c HEAD -- services/database.py` → **exit 0**;
  blob `services/database.py` = `afd16c5dbf6e4eee6033b45f0888783196693fe2`
  на `b0890864c`, в worktree и на `HEAD` — **байт-идентичен**.
- В diff `b0890864c..HEAD -- services` нет ни одной добавленной строки
  `CREATE TABLE|ALTER TABLE|CREATE INDEX|DROP TABLE|MIGRATION_STEP|SCHEMA_VERSION`.
- `DIRECTIVES_SCHEMA_VERSION = 54`, `ACTION_GRANTS_SCHEMA_VERSION = 52` — без
  изменений. Действующая схема остаётся **v59**
  (`SHOP_CLAIMS_SCHEMA_VERSION = 59`, `_migrate_shop_claims_v59`); Runner на
  деплое увидит тот же набор шагов и не выполнит миграцию.
- VOTE-REC-01 использует существующие колонки `action_managed_actions`;
  GRANT-WINDOW-01 — существующую `action_grants.expires_at`; `_stop_poll`/`_reject`
  — runtime. DDL 0.

**Вердикт: code-only release, schema v59, новой миграции нет, backup/restore не нужен.**

## 7. Файлы изменены относительно `b0890864c` (15 файлов)

Продуктовые фиксы: `services/action_grants.py`, `services/shop_grants.py`,
`services/shop_vote_lifecycle.py`, `services/shop_votes.py`.
Тесты/harness: `tests/support/vote_simulation.py` (new),
`tests/test_vote_simulation_acceptance.py` (new), `tests/test_action_grants.py`,
`tests/test_shop_vote_lifecycle.py`.
Bump: `config/settings.py`, `plans/docs/param-registry-round1025.meta.md`,
`tests/test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2_status_e2e.py`,
`tools/ui_mod_acl_m4b3_status_e2e.py`.
Отчёт фикса: `plans/reports/vote-rec-fix-2026-12-04.md` (new).
Assembly-отчёт: `plans/reports/release-2.58.304-assembly.md` (new, этот файл).

## 8. Deployment steps (НЕ выполнялись в этой задаче)

1. Опубликовать ветку non-force: `git push origin release-2-58-304`.
2. На production-хосте (`/var/www/admin_bot`, SSH `root@192.255.209.205`):
   `git fetch origin --prune` → `git checkout -B release/2.58.304 85e0a1d68`
   (деплоится продуктовый freeze `85e0a1d68`; docs-only коммит этого отчёта
   после него на продукт не влияет; `git pull --ff-only` не используется).
3. Проверить exact identity до старта: `git rev-parse HEAD` == `85e0a1d68`.
4. Записать канонический deploy-manifest: `venv/bin/python tools/release_manifest.py`
   (эффект `deploy` по умолчанию — тот же вызов, что в README; пишет
   `.deploy/release.json` для текущего checkout).
5. Проверить `.deploy/release.json` **до рестарта**: `deployed_sha == 85e0a1d68`,
   `version == "2.58.304"`, `effect == "deploy"`. Без шага 4 `deploy_identity`
   вернёт `sha_conflict`/`mismatch` (старый манифест 2.58.303 против нового HEAD)
   или `local_unverified` (манифеста нет) — §9 identity-check не пройдёт.
6. `systemctl restart admin_bot` (единственный штатный рестарт).
7. Дождаться `active`, затем post-deploy checks (§9).
8. Если проверки не прошли — rollback (§10), без ожидания.

## 9. Post-deploy checks (обязательны, агентские)

- **Identity:** `.deploy/release.json`/`ADMINBOT_DEPLOYED_SHA` — verified,
  `deployed_sha == 85e0a1d68`; `git rev-parse HEAD` == `85e0a1d68`.
- **Version:** `APP_VERSION == "2.58.304"`; `/healthz` — HTTP 200
  `{"status":"ok","version":"2.58.304"}`; `/api/status` (signed initData) —
  `bot.version=2.58.304`, `state=polling`.
- **Health:** unit active, `NRestarts` не растёт; ошибок старта в journal нет
  (кроме известных pre-existing классов).
- **Schema:** `PRAGMA user_version`/schema не изменился (v59); в логе нет новых
  `migration v60+`; migration step list тот же.
- **Settings/registry:** per-chat настройки, overrides, prompt-реестр читаются;
  `factory_set_fingerprint() == e55b2833e4bf`; effective prompts без сброса.
- **Journal:** `journalctl -u admin_bot --since "<deploy start ISO>" --no-pager`;
  нет новых ERROR-классов, связанных с vote-фиксами; shop/vote события пишутся.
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
  («Тестовая»). Live-проверка self-close/tally и recovery оплаченного голоса —
  по возможности; базис приёмки — simulation+unit стеки (§5) и live result rows
  `ee6188368` (review §7). Рабочие/личные чаты не трогаются; cleanup своих
  тестовых сообщений/заказов/директив обязателен.

## 10. Code-only rollback

- **Rollback target:** `f25732a2f` (2.58.303 assembly freeze; продуктовый код
  идентичен 2.58.303 product freeze `67b9c92a4`).
- **Sequence:** checkout `f25732a2f` →
  `venv/bin/python tools/release_manifest.py --effect rollback` →
  проверить `.deploy/release.json` (`deployed_sha == f25732a2f`,
  `version == "2.58.303"`, `effect == "rollback"`) → `systemctl restart admin_bot`.
  Без перезаписи манифеста identity после rollback даст `sha_conflict`
  (манифест 2.58.304 против checkout 2.58.303). Схема та же (v59), миграций нет,
  backup/restore не требуется.
- **Caveat (in-flight):** продлённые `expires_at` vote-грантов останутся в БД —
  старый код принимает их до истечения (потери данных нет). Pre-registered/
  pre-consumed голос или self-closed опрос, который новый код возобновил бы/
  посчитал, под старым кодом завершится fail-closed (`grant_expired`/
  `managed_action_unavailable`) с возвратом — это ожидаемая разница, не потеря
  данных.
- Branch-level revert (альтернатива): `git revert -m 1 247dc049a` + bump-revert,
  затем тот же `venv/bin/python tools/release_manifest.py --effect rollback`
  перед restart; деплой product freeze `f25732a2f` эквивалентен и проще.

## 11. Итог

Release 2.58.304 собран на production-линии: approved vote-фиксы `5fe13292e`
влиты real-merge (`247dc049a`), shared test files = редакция фикс-ветки
(byte-identical, без xfail, `_install_grant_clock`), версия `2.58.304` (5/9),
pins `e55b2833e4bf` / `fdb020f0d8d8` (`shop-task-plan-04`) без laundering,
schema v59 без миграции, тесты: 111 targeted + 25 simulation (no xfail) +
815/4 broad (те же 4 pre-existing, что 786/4 на базе) + 20 version contract +
24 audit + 1 pin, compileall/diff-check OK. **Frozen; деплой не выполнялся.**
