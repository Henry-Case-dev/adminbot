# MOD-ACL-UX-01 M4C ACL-hardening S1/S2/S3 — delta-review R1 релиза 2.58.233

- Дата: **2026-11-22 15:13 +12:00 / 03:13 UTC**, роль **Reviewer** (read-only по продукту, тестам и картам).
- Релиз: `release/mod-acl-hardening-2.58.233`; tip **`f232a3a30a79c074fc3d7fa75d8aa947720d76a4`**;
  base/rollback **`462568ed7662cf5786a543bce8ecb6618e073c87`** / 2.58.232; content/bump tip
  **`aada3af8308149b989c543fa575b22c5736c17df`**.
- Кандидат: **`c67fd490ff11f7c72bdd6cf82bef5513a8b29b3f`**, product
  **`3b9909447982eadffb0c20beb266870b21eb2a3a`**; hardening review R1
  (`.../m4c/hardening/review-r1.md` @ master `3b7041024`, blob `dc7f2a36…`);
  контракт `.../m4c/acl-hardening-contract-2026-11-22.md` @ master `1da5dd5b9`.
- Вердикт: **APPROVED_FOR_DEPLOY (conditional)** — блокеров в коде/тестах/сборке нет; деплой
  разрешён только после обязательного single-process preflight и read-only preflight по runbook.
  Это **не** VERIFIED: deployed SHA, production-наблюдения и effective-state ещё не существуют.


## 0. JSON-вердикт

```json
{
  "schema": "release-delta-review/v1",
  "task": "mod-acl-ux-01 / M4C ACL-hardening S1/S2/S3",
  "release": "2.58.233",
  "review": "R1",
  "role": "Reviewer",
  "verdict": "APPROVED_FOR_DEPLOY",
  "deploy_scope": "conditional_on_mandatory_preflight",
  "reviewed_tip": "f232a3a30a79c074fc3d7fa75d8aa947720d76a4",
  "reviewed_base": "462568ed7662cf5786a543bce8ecb6618e073c87",
  "content_tip": "aada3af8308149b989c543fa575b22c5736c17df",
  "candidate_tip": "c67fd490ff11f7c72bdd6cf82bef5513a8b29b3f",
  "candidate_product": "3b9909447982eadffb0c20beb266870b21eb2a3a",
  "branch": "release/mod-acl-hardening-2.58.233",
  "version": "2.58.233",
  "db_schema": 48,
  "ddl": 0,
  "contract_ref": "plans/features/mod-acl-ux-01/evidence/m4c/acl-hardening-contract-2026-11-22.md@1da5dd5b9",
  "hardening_review_ref": "plans/features/mod-acl-ux-01/evidence/m4c/hardening/review-r1.md@3b7041024",
  "verified": false,
  "blockers": [],
  "nonblocking": [
    {
      "finding_id": "M4C-HARD-R1-N01",
      "severity": "low",
      "classification": "BACKLOG_ONLY",
      "same_as": "M4C-HARD-R1-N01",
      "status": "open_nonblocking",
      "title": "post_admins проверяет роль до ACL-lock: конкурентный delete_role даёт FK/500 (или dangling-admin в fake-PG)",
      "expected": "Проверка роли внутри той же критической секции либо FK-ошибка, отображённая в 409/422; состояние bot_admins не меняется.",
      "actual": "payload.role_name not in cache.roles() выполняется до _acl_mutation_lock; гонка возможна только для global admin и не обходит S1/S2.",
      "disposition": "Не блокирует релиз; байты кандидата не менялись. Чинить при следующем касании post_admins."
    },
    {
      "finding_id": "M4C-HARD-DR233-N01",
      "severity": "trivial",
      "classification": "BACKLOG_ONLY",
      "same_as": null,
      "status": "open_nonblocking",
      "title": "evidence hygiene: 4 trailing-whitespace строки (2 уникальные, дублированы), mojibake в captured subprocess-строках tests-2.58.233.json, строка migrations/__init__.py: MISSING",
      "expected": "Чистый --check и читаемый UTF-8 capture; каждая строка invariants относится к существующему пути.",
      "actual": "При -c core.whitespace=cr-at-eol: focused.txt:26 и pin-guard.txt:305 в candidate и release evidence; captured stdout местами в cp-кодировке; migrations/ в репозитории отсутствует.",
      "disposition": "На выводы не влияет, деплой не блокирует; поправить при следующем evidence-touch."
    },
    {
      "finding_id": "M4C-HARD-DR233-N02",
      "severity": "trivial",
      "classification": "BACKLOG_ONLY",
      "same_as": null,
      "status": "open_nonblocking",
      "title": "M4C-HARD-R1-N01 не продублирован в canonical plans/backlog.md",
      "expected": "Nonblocking finding имеет durable backlog-строку.",
      "actual": "N01 полностью записан в review-r1.md@3b7041024, assembly.md и runbook; отдельной строки в plans/backlog.md нет.",
      "disposition": "Finding не потерян; добавить строку при следующем planning-touch, не создавать новый гейт."
    }
  ],
  "mandatory_predeploy_conditions": [
    "Single-process preflight ПЕРВЫМ: systemctl show admin_bot -p MainPID -p NRestarts; pgrep -af bot.py → ровно один bot.py, MainPID совпадает; >1 процесса → не деплоить, эскалировать Architect.",
    "Read-only preflight: bot_roles 4 / bot_admins 3 / chat_admins 1; custom-ролей 0; custom section.access/wildcard 0; неожиданный global/wildcard у не-владельца → стоп и триаж.",
    "Чистый tracked checkout; HEAD = авторизованный f232a3a3 или иной документированный docs-tip; product diff aada3af83..HEAD по services/web/config/tests/tools пуст; manifest записывает фактический HEAD; previous 462568ed7/2.58.232.",
    "Pre-deploy backup (keep=2), restart, postdeploy: health 200 local+public, APP_VERSION 2.58.233, identity verified_deployed, schema 48/DDL 0, NRestarts 0, journal без fatal, ACL/settings/prompt digests без изменений, POST /api/admins без initData → 401, read-only GET → 200 или честный RFL, disk audit/cleanup, без временных production-артефактов.",
    "Позитивный owner-write и live-chat/LLM не выполнять; live non-global TMA (SCN-01) — RFL, не owner QA.",
    "Rollback 462568ed7 (2.58.232, schema 48, DDL 0) только при доказанной регрессии; VERIFIED не заявлять до deployed SHA и наблюдений."
  ],
  "limitations": [
    "Нет production/SSH/deploy/LLM; single-process, фактические 4/3/1, backup и deployed bytes проверяются на deploy-этапе.",
    "Playwright и Browser Use — локальный стенд с API-стабами C1 и TMA_STUB; live non-global TMA не проверялся.",
    "Реальный PostgreSQL не поднимался; N01 500-путь — статический вывод из FK, fake-PG показал dangling-admin.",
    "Собственный manifest dry-run на tip без .deploy/release.json даёт previous_sha=null; captured dry-run с reconstructed previous=462568ed7 соответствует tools/release_manifest.py, но deploy обязан прочитать реальный previous manifest."
  ]
}
```


## 1. Lineage и состав релиза

| Проверка | Команда/факт | Результат |
|---|---|---|
| base - предок tip | `git merge-base --is-ancestor 462568ed7 f232a3a3` | rc=0 |
| коммиты | `rev-list --count 462568ed7..tip`; `--merges --count` | **5 / 0** (12d25b566, 97fcdad04, 7f88dfb4a, aada3af83, f232a3a3) |
| 3 cherry-pick patch-id | `git show <c> \| git patch-id --stable` | **3/3 identical**: 9758517…, ec8641d…, 2e60bc6… |
| candidate tree | `git diff c67fd490f 7f88dfb4a`; tree | пусто; 079fe5ab0… в обоих |
| product bytes | `git diff --name-only 3b9909447 aada3af83 -- services web` | **пусто** (байты кандидата сохранены) |
| bump wave | `git diff --numstat aada3af83^ aada3af83` | **32 файла, +35/-35**; 29 файлов строго 2.58.232 → 2.58.233; settings - одна строка (1/1) с новым changelog; polygon/m4b2-tool - несколько version-литералов; иных правок нет |
| profile | BOM/CRLF/LF base vs tip для 32 файлов | settings: BOM ef bb bf, CRLF 3645 = base 3645; index.html LF без BOM; app.js byte-identical; функциональные строки не менялись |
| routes pin | sha256(`web/api/routes.py` @ tip) | **453e17f8a1cd29d54fcdb187a6c6ccac53673426d3c284e6db2672acdeb604a5**; одинаков в test_round1025_f8_registry.py и test_mca23_planned_vs_actual.py |
| route set | `@api_router` base/tip | **76 = 76**; web/api/access.py byte-identical (9 write-маршрутов, inline global-admin) |
| protected blobs | `git rev-parse base:path` vs tip | **identical**: access.py, deps.py, permissions.py, access.py, config_cache.py, pg_db.py, database.py, param_catalog.py, app.js |
| schema/DDL | pg_db.py/database.py identical; temp SQLite initialize | **schema 48, DDL 0**; user_version=48, schema_migrations max/count 48, tables 101 |
| scope | `git diff --name-only base..tip` | нет progress_scope.json, workflow_state.md, миграций, новых флагов/промптов/ключей; docs-only evidence выше content tip |

## 2. Security-семантика (проверено по коду, не только по evidence)

- **S1:** 5 write-маршрутов (`POST /api/admins`, `POST /api/admins/remove`, `POST /api/roles`,
  `DELETE /api/roles/{name}`, `POST /api/roles/{name}/rename`) имеют `Depends(requires_global_admin())`;
  read (`GET /api/admins|/api/roles|/api/roles/tree`) остались `requires_permission("access")`.
  `requires_global_admin` — существующий канон deps.user_is_global_admin (role_type global_admin |
  legacy admin | wildcard), без второго ACL.
- **S2:** services/roles.py — аддитивные pure-helpers is_effective_global_admin_role,
  assigned_global_admin_ids (I1), assigned_wildcard_admin_ids (I2), guard_admin_lockout (только >0 → 0,
  сначала I2, затем I1). Вызваны в post_admins, remove_admin, post_roles; guard_last_wildcard, len(admins)<=1,
  superuser/builtin/usage/409/422/404/503 сохранены. RoleGuardError → 409; detail соответствует контракту §4.4
  (включая подстроку «полным доступом»).
- **S2 concurrency:** _acl_mutation_lock — ленивый per-app/loop-keyed asyncio.Lock на app.state, охватывает
  snapshot → guard → write → reload во всех 5 маршрутах; module-global lock не введён.
- **S3:** access_preview.py изменён только в consumers/guard-подписи section.access (read-GET в role-layer,
  +5 write в ceiling-layer); resolver/layers/decision/response/strict не тронуты. web/index.html: только #sec-admins -
  v-if="isGlobalAdmin" на «Удалить»/add-блоке и подпись data-admins-readonly «Только просмотр» для non-global;
  app.js byte-identical; isGlobalAdmin берётся из серверного /api/me.is_global_admin (канон access_for).
- Скрытых write-путей к bot_roles/bot_admins нет: repo-wide поиск нашёл только web/api/routes.py и
  services/config_cache.py; access.py (chat_admins/param_permissions/diagnostic_policy) byte-identical.


## 3. Собственные прогоны (release worktree @ f232a3a3, независимо)

| Batch | Результат |
|---|---|
| pytest tests/test_mod_acl_ux_m4c_acl_hardening.py -q | **63 passed**, 1 warning (13.41 s) |
| C1 test_webapp_access_matrix_read.py + C2 test_webapp_access_effective.py + route pins test_round1025_f8_registry.py + test_mca23_planned_vs_actual.py | **194 passed** (17+124+53), 1 warning (18.81 s) |
| Focused 10-file (команда assembly §4) | **334 passed, 2 failed**; ровно test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface и test_webapp_hubs_matrix_ui::...::test_r4_custom_modules_removed (24.28 s) |
| Pin-guard 24 файла (pin-guard-files.txt) | **856 passed, 4 failed** (75.95 s); те же 4 node ID: tool_coordinator x2, unified_image_request x2 |
| База 462568ed7: те же 6 node ID | **6 failed** — все шесть падают уже на base, это pre-existing, не регрессия кандидата |
| Node 9 suites (M4C2 preview/admins, M4C1 roles/editor, methods-dup, hotfix7-10) | **9/9 rc=0** |
| py_compile изменённых Python; node --check web/app.js | **rc=0 / rc=0** |
| Temp-SQLite schema initialize | user_version=48, max/count=48/48, tables 101 |
| Playwright tools/ui_mod_acl_m4c_hardening_admins_e2e.py (порт 8934, shots в temp) | **PASS 0 failures**; 1440x900 и 390x844; non-global 0 «Удалить» / 0 add, подпись «Только просмотр»; global 4 «Удалить» + add; h-scroll 0; JS-ошибок 0 |

**Независимый counterexample (собственный probe, temp, не в репозитории):** cross-route гонки
`POST /api/admins/remove` x `POST /api/roles` (снятие wildcard) на fake-PG harness:
- remove wildcard-админа // strip wildcard у его роли → **[200, 200]**, назначенных wildcard = 1;
- remove последнего wildcard-админа // strip wildcard у другой роли → **[200, 409]**, wildcard = 1;
- 500 нет, I1/I2 держатся, сериализация 5 маршрутов одним lock подтверждена поведением.
Probe удалён после прогона; tracked worktree не изменён.

## 4. UI/UX (strict gate)

- **Playwright:** перезапущен на фактических web/index.html + web/app.js стенда; 4 состояния
  (global/non-global x 1440/390) PASS; консольных ошибок и overflow нет; модалка и список целы.
- **Browser Use:** кандидатное доказательство shots/browseruse-admins-non-global.png и shots/report.json
  соответствует тем же product-байтам (bytes identical 3b9909447); визуально проверено: non-global -
  список read-only без кнопок, подпись «Только просмотр», без клиппинга; global - «Удалить»/add на месте.
  Свежие собственные screenshots 1440/390 также просмотрены.
- Ограничение: локальный стенд с TMA_STUB/API-стабами, **не live TMA**; live non-global SCN-01 — RFL
  по контракту, не owner QA и не блокер. C1/C2 страницы не перестраивались; смежных UI-регрессий не видно.


## 5. Manifest и runbook

- manifest-dry-run.json: deployed_sha=aada3af83, version=2.58.233, previous_sha=462568ed7 /
  previous_version=2.58.232, dirty_tracked=false, exit_code=0; sha256 артефакта совпадает с assembly §7
  (42dfbf86…). Собственный повторный --dry-run на фактическом tip (без .deploy) дал
  deployed_sha=f232a3a3, version=2.58.233, dirty_tracked=false, previous_sha=null — ожидаемо,
  previous берётся из реального production manifest; runbook требует именно фактический HEAD.
- deploy-runbook-2.58.233.md содержит: **§0 single-process preflight первым** (MainPID/pgrep,
  >1 → stop/escalate Architect), read-only preflight 4/3/1 + custom 0 + md5-якоря, backup keep=2,
  manifest фактического HEAD до restart, restart, health local/public, version/identity/schema/DDL,
  NRestarts, journal, settings/prompt digests, served bytes, ACL digests, POST /api/admins без initData → 401,
  read-only GET или RFL, disk audit/cleanup, temp-artifact cleanup, no live-chat/LLM, rollback 462568ed7,
  stop conditions. Соответствует контракту §5.5-§5.7 и §4.6.
- tools/release_manifest.py прочитан: пишет deployed_sha = git rev-parse HEAD этого checkout, version из settings,
  previous — из предыдущего валидного .deploy/release.json, грязный tracked tree → отказ.
  Dry-run ничего не пишет (.deploy после моего прогона отсутствует).

## 6. Findings и disposition

- **Блокеров нет.** M4C-HARD-R1-N01 — known BACKLOG_ONLY: pre-check роли в post_admins вне lock;
  редкая гонка с delete_role даёт FK/500 (или dangling в fake-PG). Только global admin, S1/S2
  security-границу и lockout-инварианты не обходит; не чинился, чтобы не менять отревьюенные байты.
- M4C-HARD-DR233-N01 (trivial) — evidence hygiene: 2 уникальные trailing-whitespace строки,
  дублированные в candidate/release evidence (итого 4 при --check), mojibake в части captured
  subprocess-строк tests-2.58.233.json, строка migrations/__init__.py: MISSING для несуществующего пути.
  На выводы не влияет: schema/DDL доказаны byte-identity pg_db.py/database.py и собственным temp-SQLite прогоном.
- M4C-HARD-DR233-N02 (trivial) — N01 не добавлен в plans/backlog.md; он durable в
  review-r1.md@3b7041024 и в release evidence. Добавить строку при следующем planning-touch.
- Вне scope: C3 (revisions/409, durable audit, chat-override DELETE, DDL 1), live non-global TMA,
  позитивный owner-write. Новых IN_SCOPE дефектов не найдено.

## 7. Ограничения и честность

- Деплой/SSH/production DB/LLM/live TMA не выполнялись; deployed_sha, effective-state,
  single-process и backup фактически не проверены — это deploy-time условия.
- Manifest dry-run с reconstructed previous-манифестом не переисполнялся; проверены captured JSON,
  семантика инструмента и собственный dry-run фактического tip (previous_sha=null без входного
  .deploy). Deploy обязан записать фактический HEAD.
- Реальный PostgreSQL не поднимался; N01 500-путь — статический вывод из FK + fake-PG.
- Pre-existing 6 node ID подтверждены прогоном на базе 462568ed7 и не засчитаны как доказательство
  кандидата; ни один assertion не ослаблен.
- Артефакт фиксирует только review; progress_scope.json, workflow_state.md, продукт, тесты и
  карта не менялись. VERIFIED не заявляется.

## 8. Итог

**APPROVED_FOR_DEPLOY (conditional).** Релиз можно выкладывать после прохождения обязательного
single-process preflight и read-only preflight по runbook; при >1 процессе bot.py, неожиданном
global/wildcard, грязном checkout или расхождении manifest — остановиться и эскалировать. После
деплоя записать фактический SHA и production-наблюдения; только тогда возможен VERIFIED.
