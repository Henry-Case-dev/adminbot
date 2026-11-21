# Release 2.58.229 — delta-review r1 (MOD-ACL-UX-01 M4C C1)

- **Дата/время:** 2026-11-22 04:02 +12:00 (2026-11-21 16:02 UTC).
- **Роль:** независимый Reviewer, delta-ревью релиза перед деплоем. Код, тесты, карта, `progress_scope.json` и `workflow_state.md` не изменялись; артефакт — единственный коммит на master.
- **Границы:** без production/SSH/БД/LLM/live Telegram. Использован существующий release-worktree (read-only; тесты и локальный стенд), новый worktree не создавался. Все созданные артефакты прогонов удалены/восстановлены, worktree оставлен чистым на `94e227a2c`.
- **Вердикт: `APPROVED_FOR_DEPLOY`.** Блокирующих находок нет; 2 non-blocking (S3/S4, не влияют на деплой), 2 backlog.

## Вердикт (JSON)

```json
{
  "schema": "release-delta-review-r1",
  "release": "2.58.229",
  "feature": "MOD-ACL-UX-01 M4C C1",
  "verdict": "APPROVED_FOR_DEPLOY",
  "branch": "release/mod-acl-m4c1-2.58.229",
  "reviewed_branch_tip": "94e227a2c096f4cc7b987c3253563bf0df442d17",
  "reviewed_content_tip": "f8834c44609ef0d6463f219d7c5fd1b879d3aec6",
  "bump_tip": "95485a609aeb559ffe88531635f345a3528f026b",
  "base_rollback": "374dc60609986a9250170a34a48c93bf2ba85e29",
  "reviewed_candidate_product": "eb305b6fe7b5f21a9707b7d6a2aff37f7bfb4435",
  "reviewed_evidence_tip": "83a38a5be4a8ab50c3a5f9436d67ef90ee3f9534",
  "c4_pin_commit": "4618a3be23da88bb8d87a85770de0479743c08eb",
  "c4_cherry_pick": "f8834c44609ef0d6463f219d7c5fd1b879d3aec6",
  "c4_patch_id": "edf32c582ac3c7d323f57556ed3f3d5c1e140881",
  "deploy_sha": "94e227a2c096f4cc7b987c3253563bf0df442d17",
  "deploy_sha_note": "origin release branch = 94e227a2c (ls-remote). Content tip f8834c446 = 2.58.229 product + c4; docs-only commits 3290ad8f5..94e227a2c follow it. release_manifest.py records the actual HEAD, so the deploy-time manifest must be written at HEAD (94e227a2c) before restart, and the postcheck compares HEAD == manifest.deployed_sha exactly, not against the committed dry-run file.",
  "product_bytes_identical_to_reviewed": true,
  "product_files_compared": 6,
  "merges_in_range": 0,
  "commits_in_range": 14,
  "version": "2.58.229",
  "schema_ddl": "48 / 0",
  "new_endpoints_fields_flags_ddl": 0,
  "c2_c3_merged": false,
  "scn01": "RFL",
  "rows_verified_eligible": 18,
  "rows_verified": 0,
  "tests": {
    "target_pin_tests": "2 passed",
    "pin_guard_24_files": "856 passed / 4 failed (same 4 IDs on base 374dc6060)",
    "node_sweep": "130 suites: 127 pass / 3 pre-existing fail, node --check 0 fails",
    "node_c1_suites": "2/2 OK",
    "python_focused": "320 passed / 1 pre-existing fail",
    "python_new_c1_file": "17/17 passed",
    "b1_status_e2e": "138/0",
    "b2_status_e2e": "92/0",
    "b3_status_e2e": "131/131 (first run, no flake on this host)",
    "c1_playwright": "PASS, 0 failures, 7 viewports + 8 error rows",
    "syntax": "node --check rc=0; py_compile rc=0"
  },
  "blocking_findings": [],
  "nonblocking_findings": ["REL-229-DR-01", "REL-229-DR-02"],
  "backlog": ["BL-REL-229-01", "BL-REL-229-02"],
  "resolved_prior_findings": ["REL-229-PIN-01", "C1 r1 F01/F02/F03"],
  "proof_limitations": [
    "no production/SSH/DB/live Telegram/TMA/provider call",
    "production preflight 6.4 not run in this lane (mandatory deploy step)",
    "C1 e2e/stand: real served bytes + API stubs from param_catalog/module_registry + TMA_STUB, not live TMA",
    "Browser Use lens used the local stand (real Chrome), not a live Telegram Mini App session",
    "no VERIFIED claimed: the 18 rows stay VERIFIED-eligible until a real deploy with production-bound evidence"
  ]
}
```

## 1. Lineage и состав

| Проверка | Команда | Результат |
|---|---|---|
| base — предок content tip | `git merge-base --is-ancestor 374dc6060 f8834c446` | rc=0 |
| content tip — предок branch tip | `git merge-base --is-ancestor f8834c446 94e227a2c` | rc=0 |
| merges в диапазоне | `git rev-list --count --min-parents=2 374dc6060..94e227a2c` | **0** |
| коммитов в диапазоне | `git rev-list --count 374dc6060..94e227a2c` | **14** |
| product-dirs в диапазоне | `git log --oneline 374dc6060..94e227a2c -- services config handlers web` | 4 коммита: `61a7df0e8`, `86a072331`, `005d5ae2d`, `95485a609` (bump) |
| product identity | `git diff --stat 83a38a5be 3fdd560e9` | **пусто** (деревья идентичны) |
| c4 patch-id | `git show <c> \| git patch-id --stable` | `edf32c582a…` одинаков для `4618a3be2` и `f8834c446` |

Cherry-pick'и сверены по patch-id, все 8 пар совпали: `422dbbd38↔61a7df0e8`, `de80a6cb9↔86a072331`, `f06b53802↔8131906a4`, `69166ac69↔b5a3b8938`, `c334b7578↔bb53adc98`, `eb305b6fe↔005d5ae2d`, `83a38a5be↔3fdd560e9`, `4618a3be2↔f8834c446`. Переписанные SHA не изменили содержимое ни на одном шаге.

Запрещённые пути в дельте `374dc6060..f8834c446` — **пусто**: `migrations`, `prompts`, `database.py`, `db`, `handlers`, `memory_agi.py`, `services/memory_agi.py`. Новых route-декораторов (`api_router` / `access_router`) в дельте — **нет**. `requirements-map.json` на ветке отсутствует, поэтому `requirements_gate check --stage plan` неприменим (заявление assembly подтверждаю).

## 2. Product identity (кандидат ↔ релиз)

Блобы на `f8834c446` (== на `94e227a2c`) **побайтово равны** блобам reviewed-кандидата `eb305b6fe`:

| Файл | blob (10) | sha256 |
|---|---|---|
| `web/app.js` | `6b597665e4` | `59a583fca1b514e6bdb5f791faa268ffef6af16692aad1d199e14c4cb3f288ef` |
| `web/index.html` | `aeadcc7d8a` | `db30ba904d60ab2cba5331089a880f00713f89c0ad2ad46eb7977fc8d385b79b` |
| `web/static/app.css` | `2a0cb6a4f4` | `8a55ed9db3ed74e3605588daaf09ac5a2a44515817f920feed48074350ec008d` |
| `services/access.py` | `aa085d479d` | — |
| `web/api/access.py` | `2d51bb330a` | — |
| `web/api/routes.py` | `2f0ff2ab1a` | `70875819c728e9da618194476a6d063cc291de375935ae1cc64f405b94cf56c2` |

`config/settings.py` отличается от reviewed **только** строкой `APP_VERSION` (2.58.228 → 2.58.229 + changelog M4C C1). Served-хэши совпадают с заявленными в `assembly.md` §2. В `web/api/routes.py` 76 декораторов — инвентарь не вырос.

## 3. Bump 2.58.228 → 2.58.229

- **32 файла / 35 insertions / 35 deletions** (`git show --numstat 95485a609`) — совпадает.
- Побайтовая сверка `3fdd560e9..95485a609`: каждая изменённая строка — только `2.58.228→2.58.229`, включая escaped-форму `2\.58\.228→2\.58\.229` (4 JS-пина). Единственное исключение — строка `APP_VERSION` в `config/settings.py` (переписана целиком вместе с changelog, ожидаемо). BOM/EOL-профиль всех 32 файлов не дрейфнул (0 mismatches), `git diff --check 3fdd560e9..95485a609` → rc=0.
- `git grep -l 2.58.228` на tip: только исторический текст — changelog в `config/settings.py`, два комментария в `web/app.js` про дефект данных 2.58.228, комментарий в `tests/js/mod_acl_ux_m4c1_editor_preserve_test.js`, evidence предыдущего релиза и C1. Живых пинов на 2.58.228 нет.
- JS-пины 6/6: 4 escaped-пина `round1025_hotfix7/8/9/10` + 2 C1 suite → rc=0.

## 4. Тесты — независимый прогон на tip

Все прогоны выполнены мной в release-worktree на `94e227a2c` (для проверяемых путей содержимое == `f8834c446`), Python 3.12.0 / pytest 9.1.1 / Node v24.16.0.

| Батч | Результат |
|---|---|
| Целевые 2 pin-теста (`test_routes_py_byte_freeze_pin_intact`, `test_routes_file_unchanged`) | **2 passed** |
| pin-guard, 24 Python-файла пинов | **856 passed / 4 failed** — ровно те же 4 ID (`tool_coordinator` ×2, `unified_image` ×2) |
| Те же 4 ID на базе `374dc6060` | **воспроизведены** (4 failed, те же имена) |
| C1 node suites | **2/2** `MOD-ACL-UX-M4C1-ROLES-PAGE-OK`, `…-EDITOR-PRESERVE-OK` |
| Node sweep `tests/js/*.js` | **130 suites: 127 pass / 3 fail**, `node --check` 0 fail; 3 фейла = `evol_cog_scene`, `round1025_ia_routing`, `ur_ui_settings` |
| Те же 3 JS-фейла на базе | **воспроизведены** (rc=1) |
| Focused pytest (9 C1-смежных файлов) | **320 passed / 1 failed** (`test_r4_custom_modules_removed`) |
| Новый `tests/test_webapp_access_matrix_read.py` | **17/17 passed** |
| B1 status e2e | **138 / 0**, `M4B-STATUS-E2E-OK` |
| B2 status e2e | **92 / 0**, `M4B-B2-STATUS-E2E-OK` |
| B3 status e2e | **131/131**, `M4B-B3-STATUS-E2E-OK`, 8 screenshots (флейк `detail_closed` в моём прогоне не воспроизвёлся) |
| C1 Playwright e2e | **PASS, 0 failures** (7 viewports + 8 error-строк) |
| Синтаксис | `node --check web/app.js` rc=0; `py_compile` 8 изменённых файлов rc=0 |

C1 Playwright (мой прогон, `report.json`): 1920/1440/1280/768/390/360/320 — `hScroll=false` на всех, `roles=5`, `sections=12`, `matrixGroups=121`, `matrixCount="622 из 622"`; `F02@<viewport>` на всех 7 → `deleteDisabled=true`, `renameDisabled=false`, честная usage-note; `error-roles-401/403/503` → `rolesCount=null`; `error-matrix-403/503/non-global` → `matrixCount=null` (+ `matrix_forbidden`), `error-tree-404` → `retryList=true`, `retryRolesDelta=1`; `has_0_iz_0=false` во всех ошибочных состояниях.

База проверялась в отдельном существующем worktree с `-p no:cacheprovider` и `PYTHONDONTWRITEBYTECODE=1`; состояние базы не менялось.

## 5. Manifest/runbook и SHA деплоя

- `manifest-dry-run.json`: `deployed_sha=f8834c446`, `version=2.58.229`, `previous_sha=374dc6060`, `previous_version=2.58.228`, `dirty_tracked=false`, `release_branch`, `deployer=builder-release-prep`, `schema=1`. Каталог `.deploy` в worktree отсутствует (подтверждаю).
- **Воспроизведение dry-run:** подложил только previous-манифест в git-ignored `.deploy/release.json` (2.58.228), выполнил `python tools/release_manifest.py --dry-run --deployer builder-release-prep` на tip → `deployed_sha=94e227a2c` (фактический HEAD), остальные поля совпали; dry-run манифест не пишет (файл остался прежним), `.deploy` удалён сразу после проверки.
- **Объяснение расхождения `f8834c446` vs `94e227a2c`:** `release_manifest.py` фиксирует `head_sha(root)`. Evidence снимался на content tip до docs-коммитов `3290ad8f5…94e227a2c`; разница — только `plans/**`. `git diff --name-only f8834c446..94e227a2c -- web services config handlers database.py migrations prompts` → пусто, продукты идентичны.
- `origin` содержит ветку **ровно на `94e227a2c`** (`git ls-remote --heads origin release/mod-acl-m4c1-2.58.229`), поэтому `fetch --prune` + checkout воспроизводимы. База `374dc6060` не входит в master, поэтому прод не может получить 2.58.229 через `pull` master — нужен checkout авторизованного коммита, как и написано в runbook.
- Production preflight 6.4 (read-only `bot_roles`/`bot_admins`: ожидание 4 встроенных ролей / 3 назначений / 0 custom-ролей с access) в этой полосе **не выполнялся** — это обязательный шаг деплоя; при непустом (c) — stop + S1 до деплоя.
- Rollback `374dc6060` (2.58.228, schema 48, DDL 0) корректен: данных не откатывает, миграций нет.

## 6. Границы и риск

- **C2/C3 не протащены:** маркеры `#/access/admins` и `#/access/local` присутствуют побайтово одинаково на базе и на tip (`index.html` 1/1, `app.js` 3/3); единственное совпадение в diff — контекстная строка комментария. Нового поведения effective/preview/chat-override/audit/revisions/409 и S1/S2/S3 в дельте нет.
- **ACL-риск:** `services/access.py` меняет только API-чтение (`strict=True`) — `AccessStorageUnavailable` поднимается при `pool is None` и при исключении; runtime-путь (`effective_matrix`/`can_view`/`can_edit`, 4 call-site в `routes.py`, `diag_global_overrides`) остался fail-open `{}`. Проверено тестами и моим независимым probe (§7.3).
- **Новых endpoint'ов/полей/флагов/DDL нет**; `handlers`, `database.py`, `prompts`, `migrations` не тронуты.
- **Pin привязан к `web/api/routes.py` blob `2f0ff2ab1`** (= sha256 `70875819…`): любое будущее изменение `routes.py` (C2/C3) требует нового осознанного re-pin (L-F11S-1) и нового assembly. Это инвариант, а не находка.

## 7. Независимая проверка (три опоры)

**7.1. Инспекция реализации и критических вызывающих.** Прочитаны `services/access.py:84-131` (strict/fail-open, TTL-кэш обновляется только на успехе), `web/api/access.py:328-340` (strict=True → 503), `web/api/routes.py` (три honest 503-guard'а: `/api/admins`, `/api/roles`, `/api/roles/tree`, 503 **до** 404), `web/app.js:33467-33483` (пустая секция сохраняет `checked`, не пересчитывается из детей), call-sites `db_override_map` (4 fail-open + strict).

**7.2. Реальные ассерты (дискриминирующие).** `tests/test_webapp_access_matrix_read.py` проверяет не только 503, но и отсутствие выдуманной матрицы (`items not in json`), `seeded_cache_without_pg_is_200`, `tree 200/404`, `cold_403_not_masked_by_503`, `superuser 403`, `builtin 409`, `last_admin 409`; `test_strict_success_updates_runtime_cache` связывает strict и runtime-кэш. `tests/js/mod_acl_ux_m4c1_editor_preserve_test.js` **загружает настоящий `web/app.js`** (`require`) и вызывает реальные `methods.saveRole`/`applyTree`; ассерты `permissions.sections`/`params`/`keys`/`actions`/`page_permissions` доказывают сохранение пустых и неизвестных секций.

**7.3. Независимый counterexample (не из их набора).** Мой probe на реальных функциях кандидата дал двустороннюю матрицу:

| Сценарий | Ожидание | Факт |
|---|---|---|
| `db_override_map(None)` (runtime) | `{}` fail-open | `{}` |
| `db_override_map(None, strict=True)` | `AccessStorageUnavailable` | поднято |
| `db_override_map(dead_pg)` / `diag_global_overrides(None)` | fail-open | `{}` |
| `db_override_map(dead_pg, strict=True)` | `AccessStorageUnavailable` | поднято |
| `GET /roles` пусто+PG down | 503 | 503 |
| `GET /roles` пусто+PG up | 200 `[]` | 200 `[]` |
| `GET /roles` seeded+PG down | 200 (снимок) | 200, 1 роль |
| `GET /roles/tree` пусто+PG down | 503 | 503 |
| `GET /roles/tree` ghost+PG up | 404 | 404 |
| `GET /roles/tree` warm cache+PG down | 200 | 200, 10 секций |
| `GET /admins` пусто+PG down / up | 503 / 200 `[]` | 503 / 200 `[]` |

Guard'ы дискриминируют состояние (не «всегда 503» и не «всегда 200»), runtime fail-open не сломан.

**7.4. Визуальная линза (Playwright + реальный Chrome/Browser Use).** Playwright: см. §4. Browser Use на локальном стенде (`--serve`, `sessionStorage adminbot.initData`, не live TMA): 1440×900 — 5 ролей, 12 секций, 121 группа, «622 из 622» на вкладке матрицы, баннер «Права суперпользователя не редактируются», `F02` на `custom_used` → delete disabled / rename enabled / «Удаление недоступно: роль назначена 1 админ(ам)…»; 390×844 — aside скрыт, switcher 352.7×44, select 265×44, 3 таба по 44 px, action 45.5×44, page `scrollWidth=390` (нет h-scroll), третья вкладка достижима (scrollIntoView + click → панель «Фактические гейты» открылась). Состояние 503 из моего Playwright-прогона: карточка «Сервис временно недоступен — PostgreSQL или кэш прав недоступен…» + «Повторить», без «0 из 0». Иерархия, читаемость, отсутствие клиппинга контента — в норме.

## 8. Находки

**Блокирующих нет.**

### REL-229-DR-01 — non-blocking (S3, evidence/deploy bookkeeping)
- **Где:** `release-2.58.229/manifest-dry-run.json` (`deployed_sha=f8834c446`) vs фактический HEAD ветки `94e227a2c`.
- **Ожидаемо:** проверяемый SHA деплоя = фактический HEAD, зафиксированный манифестом **до** restart (runbook §3 шаг 6, §4 «exact string equality»).
- **Факт:** мой независимый dry-run на tip даёт `deployed_sha=94e227a2c`; committed dry-run снят на content tip до docs-коммитов.
- **Repro:** подложить `.deploy/release.json` с previous-манифестом 2.58.228 → `python tools/release_manifest.py --dry-run --deployer builder-release-prep` → `deployed_sha=94e227a2c`.
- **Почему не блокирует:** деплой пишет манифест заново, продуктовые байты идентичны (diff только `plans/**`), `origin` содержит ровно `94e227a2c`.
- **Действие:** в деплой-логе зафиксировать `94e227a2c`; постпроверку вести против **фактического** манифеста, не против evidence-файла. По возможности перегенерировать dry-run на branch tip в следующем docs-коммите.

### REL-229-DR-02 — non-blocking (S4, точность формулировки evidence)
- **Где:** `assembly.md` §3 «`git diff --check` rc=0».
- **Факт:** rc=0 подтверждён для диапазона bump `3fdd560e9..95485a609`; на полном `374dc6060..f8834c446` rc=2 — 12 evidence-файлов с CRLF (репозиторий без `.gitattributes`) и те же CRLF-строки в `tools/ui_evol_w10_sections_e2e.py` (файл целиком CRLF, 1440/1441 строк — не смешанные EOL).
- **Проверено:** дрейфа BOM/EOL в bump нет; дефекта нет, только формулировка диапазона.
- **Действие:** уточнить диапазон в assembly. На деплой не влияет.

### Backlog (не блокирует, не входит в объём)
- **BL-REL-229-01 (visual polish):** на 390 px третья вкладка «Фактические гейты» частично обрезана в горизонтально прокручиваемом tablist без явного affordance (доступна свайпом; page h-scroll = 0, touch 44 px соблюдены); верхний breadcrumb обрезается «Роли и пр…» (shared shell). Контракт не нарушен.
- **BL-REL-229-02 (workspace hygiene):** в worktree `release/mod-acl-m4b3-2.58.228` есть незакоммиченные модификации evidence PNG (не мои, не кандидат). На rollback не влияет (прод откатывается `reset --hard`), учесть в housekeeping.

**Ранее закрытые находки (сохраняют силу):** `REL-229-PIN-01` — закрыт c4 (patch-id идентичен, целевые 2 теста проходят, pin-guard 856/4 только pre-existing); C1 r1 F01/F02/F03 — закрыты включённым `005d5ae2d`, их регрессионные тесты зелёные.

## 9. Честность и ограничения доказательств

- Продукт C1 (790 строк UI) заново не пересматривался по существу: он байт-идентичен уже одобренному кандидату `eb305b6fe` (6/6 блобов), addenda `b2f3d1889`/`3aa10d421` не пересматривались; проверялась именно дельта релиза и применимость prior proof.
- 18 строк (`MAC-S0-10`, `MAC-S5-293`, `MAC-S8-502/503/504/521/522`, `MAC-S15-09/13`, `MAC-S15-1-08`, `MAC-S8-PAGE-01/02`, `MAC-S8-LAY-01`, `MAC-AC-13`, `MAC-S4-175`, `MAC-S5-294`, `MAC-S8-501`, `MAC-S8-SEC-01`) остаются **VERIFIED-eligible**, не VERIFIED: production-bound evidence появится только после деплоя. SCN-01 — **RFL**.
- Pre-existing фейлы (4 pin-guard, 3 JS, 1 Python) не засчитаны как прохождение и воспроизведены на базе.
- C1 e2e и Browser Use — локальный стенд (served bytes + API-стабы из реального `param_catalog`/`module_registry` + `TMA_STUB`), не live TMA/Telegram.
- `requirements_gate check --stage plan` неприменим: `requirements-map.json` — артефакт planning-master, на ветке отсутствует.
- Не выполнялись: деплой, SSH, БД, LLM, live-чаты; временные файлы прогонов удалены, worktree чист на `94e227a2c`.

## 10. Условия деплоя (обязательные, из runbook + этот review)

1. Деплоить ровно `94e227a2c` (origin); `git status --porcelain --untracked-files=no` пуст, `APP_VERSION` = 2.58.229.
2. Preflight 6.4 read-only: 4 встроенные роли / 3 назначения / (c) → 0 строк; иначе **stop + S1** до деплоя.
3. Проверить свободное место → backup; манифест **до** restart (фактический HEAD); restart; local+public `/healthz`; identity `verified_deployed`; schema 48 / `schema_migrations` 48; `NRestarts`; journal; digests pre==post; `disk audit` + `disk cleanup --apply`; удалить временные артефакты.
4. **Никаких** live-chat/LLM/тестовых сообщений; UI smoke — только read-only (без rename/delete/save/toggle).
5. После деплоя: `git diff --name-only f8834c446..HEAD -- web services config handlers database.py migrations prompts` пуст; только затем можно переводить 18 строк в VERIFIED с production-bound evidence.
6. Rollback — `374dc6060` (2.58.228), schema 48, DDL 0, без действий с данными.
