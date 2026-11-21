# MOD-ACL-UX-01 M4C C1 — addendum к review-r1 (F01/F02/F03)

- Кандидат: `feat/mod-acl-m4c1`, product tip `eb305b6fe7b5f21a9707b7d6a2aff37f7bfb4435` (parent `c334b757888ca7197bb995f3e0ba92eba3526d4a`), evidence `83a38a5be4a8ab50c3a5f9436d67ef90ee3f9534`.
- Master evidence: `92331af73`. Исходная база: `374dc60609986a9250170a34a48c93bf2ba85e29` / 2.58.228.
- Дата: 2026-11-22 02:20 +12. Этот файл — единственная запись: продукт/тесты/карта/очередь не менялись; deploy/LLM/SSH/прод не вызывались.
- Ссылка на исходное ревью: `plans/features/mod-acl-ux-01/evidence/m4c/c1/review-r1.md` (`a913f2b1e`).

## 1. Вердикт

**APPROVED_FOR_RELEASE_PREPARATION.** Все три findings r1 закрыты на product tip `eb305b6fe`; новых блокеров нет.
F01 (счетчики в 403/503) и F02 (delete занятой custom-роли) исправлены точно в согласованных seam'ах; F03
(404 без обновления списка) закрыт. Изменены только `web/app.js`, `web/index.html`, node/e2e-тесты и evidence;
API/DDL/флаги/`APP_VERSION`/C2/C3 не тронуты. Живой non-global/TMA-сеанс — SCN-01 RFL, не owner QA;
production-read-only preflight 6.4 остается обязательным шагом deploy-стадии (не блокер candidate).

```json
{
  "artifact": "M4C C1 review r1 addendum",
  "feature": "MOD-ACL-UX-01",
  "increment": "M4C C1",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "base": "374dc60609986a9250170a34a48c93bf2ba85e29",
  "delta_from": "c334b757888ca7197bb995f3e0ba92eba3526d4a",
  "candidate_product": "eb305b6fe7b5f21a9707b7d6a2aff37f7bfb4435",
  "candidate_evidence": "83a38a5be4a8ab50c3a5f9436d67ef90ee3f9534",
  "master_evidence": "92331af73",
  "app_version_unchanged": true,
  "product_scope": ["web/app.js", "web/index.html", "tests/js/mod_acl_ux_m4c1_roles_page_test.js", "tools/ui_mod_acl_m4c1_roles_e2e.py"],
  "new_endpoints": 0,
  "new_fields": 0,
  "new_flags": 0,
  "ddl": 0,
  "resolved_findings": [
    {"id": "M4C1-R1-F01", "status": "RESOLVED", "proof": "rolesCounterText/matrixCounterText скрывают счетчики при error/non-global; success 5 и 622 из 622; e2e/BU 401/403/503/non-global без '0 из 0'/'РОЛИ 0'"},
    {"id": "M4C1-R1-F02", "status": "RESOLVED", "proof": "canDeleteRole: usage>0/unknown assignments/admins loading -> delete disabled; visible data-roles-usage-note; rename enabled; server DELETE 409 не менялся"},
    {"id": "M4C1-R1-F03", "status": "RESOLVED", "proof": "404 primary data-roles-retry-list -> retryRolesList() -> loadRoles(); e2e retryRolesDelta=1 и treeError снят; BU once-proxy: 629 nodes после retry"}
  ],
  "new_findings": [],
  "verified_rows_14": ["MAC-S0-10", "MAC-S5-293", "MAC-S8-502", "MAC-S8-503", "MAC-S8-504", "MAC-S8-521", "MAC-S8-522", "MAC-S15-09", "MAC-S15-13", "MAC-S15-1-08", "MAC-S8-PAGE-01", "MAC-S8-PAGE-02", "MAC-S8-LAY-01", "MAC-AC-13"],
  "newly_eligible_rows": ["MAC-S4-175", "MAC-S5-294", "MAC-S8-501", "MAC-S8-SEC-01"],
  "scn_01": "RFL",
  "c2_c3": "OUT_OF_SCOPE",
  "tests": {
    "node_new": "2/2 (roles page, editor preserve)",
    "node_full": "128/131; 3 pre-existing, идентичны base 2.58.228",
    "python_focused": "320 passed / 1 pre-existing; новый файл 17/17",
    "e2e_c1": "PASS 0 failures: 7 viewport + 6 error-сценариев + non-global",
    "b1": "138 checks / 0 failures",
    "b2": "92 checks / 0 failures",
    "b3": "131 checks / 0 failures (первый прогон дал timing detail_closed, повтор 131/131 — известный flake)",
    "red_on_c334b7578": "новый node-тест падает (нет rolesCounterText); e2e на старых байтах: '0 из 0', delete enabled, retry-list отсутствует",
    "node_check": "rc=0",
    "py_compile": "rc=0"
  },
  "limitations": ["локальный стенд с API/TMA-стабами, не live TMA", "SCN-01 (живой non-global/TMA) — RFL, не owner QA", "production preflight 6.4 — deploy-стадия", "без deploy"]
}
```

## 2. Дельта

`git diff --numstat c334b7578..eb305b6fe`: только
`web/app.js` (+83/-7), `web/index.html` (+22/-9), `tests/js/mod_acl_ux_m4c1_roles_page_test.js` (+103/-1), `tools/ui_mod_acl_m4c1_roles_e2e.py` (+136/-6).
`web/api`, `services`, `config`, `database.py`, `migrations` — 0 изменений; `APP_VERSION` = 2.58.228; новых endpoint'ов/полей/флагов/DDL нет.
Evidence `83a38a5be` — только `plans/.../m4c/c1/**` (report, red-*, browseruse, implementation). `#/access/admins`/`#/access/local`,
C2/C3, S1/S2/S3 — не тронуты.

## 3. Закрытие findings r1

### M4C1-R1-F01 — счетчики в 403/503 (RESOLVED)

- `rolesCounterText()`: loading -> `...`, `rolesError` -> пустая строка, иначе `rolesList.length`; бейдж рендерится только
  при непустом тексте (`v-if`, `data-roles-count`).
- `matrixCounterText()`: non-global/loading/error -> пустая строка/`...`, иначе `N из M`; в разметке весь префикс
  `Доступ к параметрам:` обернут в `v-if`, поэтому в error-состоянии остается только error-карточка.
- Проверено: e2e report `error-roles-401/403/503` -> `rolesCount=None`; `error-matrix-403/503` -> `matrixCount=None`,
  `has_0_iz_0=false`; `error-matrix-non-global` -> `matrixCount=None`, forbidden-card; success 1440/390 -> `5` и `622 из 622`.
- BU (real Chrome): matrix 503 — заголовок без `0 из 0`, только `Сервис временно недоступен`; non-global — без счетчика,
  `Нет доступа`; roles 503 — без бейджа `0`; success — `5`, `622 из 622`.
- RED на `c334b7578`: `red-c334b7578.json` (served 503 -> `0 из 0`, roles 403 -> `РОЛИ 0`) и мой BU-прогон на старых
  байтах (`has_0_iz_0=true`, старого бейджа нет, но текст `РОЛИ 0` присутствует).

### M4C1-R1-F02 — занятая custom-роль (RESOLVED)

- `canDeleteRole(role) = canEditRole && !adminsError && !adminsLoading && roleUsageCount(role) === 0`.
- Delete-кнопки (desktop pane и mobile `...`) используют `canDeleteRole`; rename остается на `canEditRole`.
- `roleDeleteBlockedReason` рендерится в `data-roles-usage-note`: `Удаление недоступно: роль назначена 1 админ(ам) — сначала переназначьте.`
- Проверено: e2e `F02@1920/1440/1280/768/390/360/320` -> `deleteDisabled=true`, `renameDisabled=false`, usage note содержит
  `назначена 1`; mobile `...` delete disabled и height 44; node: used custom -> false, unused custom -> true,
  superuser -> false, admins error/loading -> false; BU 1440/390: note видим, delete disabled, rename enabled.
- Серверный `DELETE`/409 не менялся: `web/api/routes.py` в diff отсутствует; Python-guards (404/403/409, last-admin/wildcard) зеленые.

### M4C1-R1-F03 — 404 без обновления списка (RESOLVED)

- `retryRolesList()` очищает `roleEditor` (error/tree/sections/actions/saveError/baseline), затем `await loadRoles()`;
  `_autoSelectRole` открывает первую роль и грузит ее tree.
- В 404-карточке primary `data-roles-retry-list` -> `retryRolesList()`, secondary `data-roles-retry-tree` ->
  повтор tree (пока `selectedRole()` существует). Для 403/503 tree вторичный retry остается.
- Проверено: e2e `error-tree-404` -> `retryList=true`, `retryRolesDelta=1`, `treeError` после retry `null`;
  BU (tree-404-once proxy) -> после клика error снят, отрисовано 629 nodes, выбран `admin`.

## 4. Проверки (команды/факты)

| # | Проверка | Результат |
|---|---|---|
| 1 | `git diff --numstat c334b7578..eb305b6fe` | только app.js/index.html + node/e2e; API/DDL/flags/APP_VERSION 0 |
| 2 | `node --check web/app.js`; `py_compile` | rc=0 |
| 3 | Новые node-тесты | `MOD-ACL-UX-M4C1-ROLES-PAGE-OK`, `MOD-ACL-UX-M4C1-EDITOR-PRESERVE-OK` |
| 4 | Полный `tests/js` (131 файл) | 128 pass / 3 fail (`evol_cog_scene`, `round1025_ia_routing`, `ur_ui_settings`) — те же на base 2.58.228 |
| 5 | Python focused (9 файлов) | 320 passed / 1 failed (`test_webapp_hubs_matrix_ui::test_r4_custom_modules_removed`) — идентично base; новый файл 17/17 |
| 6 | C1 Playwright (7 viewport + 6 error + non-global) | PASS 0 failures; report: F02@all, error counters None, retry delta 1 |
| 7 | B1/B2/B3 e2e на `eb305b6fe` | B1 138/0, B2 92/0, B3 131/131 (повтор после timing `detail_closed`; известный flake) |
| 8 | RED на `c334b7578` | новый node-тест падает (`method rolesCounterText`); e2e на старых байтах: `0 из 0`, delete enabled, нет retry-list; `red-c334b7578.json` |
| 9 | Browser Use 1440/390/320 | success 5/622; matrix 503 без `0 из 0`; non-global без счетчика; used note/disabled; admin read-only 640 disabled; 404 primary/secondary; h-overflow 0; `...` 45.5x44 |
| 10 | Base pre-existing | 3 JS + 1 Python падения воспроизведены на `6aa1fd8d` (2.58.228) |

## 5. Строки C1

- **14 ранее VERIFIED-eligible подтверждены без изменений:** MAC-S0-10, MAC-S5-293, MAC-S8-502, MAC-S8-503, MAC-S8-504,
  MAC-S8-521, MAC-S8-522, MAC-S15-09, MAC-S15-13, MAC-S15-1-08, MAC-S8-PAGE-01, MAC-S8-PAGE-02, MAC-S8-LAY-01, MAC-AC-13.
- **4 строки, бывшие REVIEW, закрыты F01/F02 и теперь VERIFIED-eligible:** MAC-S4-175, MAC-S5-294, MAC-S8-501, MAC-S8-SEC-01.
  Итого 18 C1-строк eligible для binding на release-стадии.
- **SCN-01** (живой non-global/TMA-сценарий) — **RFL**: локальный стенд, TMA-стаб; не VERIFIED и не owner QA.
- **C2/C3** — вне scope этого ревью: не делались и не протащены (нет effective/preview/chat-override/audit/revisions/409,
  S1/S2/S3-серверных guard'ов; `#/access/admins|local` не слиты).
- Production read-only preflight 6.4 (`bot_roles`/`bot_admins`) — обязательный шаг deploy-стадии; в этой вете не выполнялся
  (прод не трогался), candidate им не блокируется.

## 6. Security/границы (дельта)

- Изменения только UI (counters/delete gate/404 retry); новых write/assign-путей, API-полей, флагов и DDL нет.
- F02 — UI-политика: серверный DELETE и его 409 не менялись; блокировка используется как UX, не как граница безопасности.
  S1/S2/S3 остаются C3; C1 по-прежнему не заявляет серверную границу.
- `global:true`, strict/cold 503, runtime fail-open, whole-object preservation и superuser read-only не менялись в этой дельте;
  prior r1 proof остается применимым (код этих путей не тронут).
- Секреты/ответы API не расширены; `APP_VERSION` 2.58.228.

## 7. Backlog (без изменений, не блокирует C1)

- B01: на <=479 px матрица скрывает колонку `Чтение` (pre-existing CSS, тот же на base); C1 e2e по-прежнему не проверяет
  read-колонку на mobile. Рекомендация — отдельная правка + assert.
- B02: explicit `initiative.*`/`random.*` теряются при полностью отмеченной секции (pre-existing, base=candidate).
- B03: no-op save `local_admin` конвертирует section-маркеры в explicit params (эффективные гранты сегодня не меняются).
- B04: KEEP `#/access/admins` не рендерит `adminsError`; B05: hub-метка `Матрица прав` vs страница `Роли и права`;
  B06: поиск ~50 мс на ввод (3 вызова `matrixTree()` на рендер). Все — non-blocking.

## 8. Ограничения

- Playwright/Browser Use — локальный стенд `ui_mod_acl_m4c1_roles_e2e.py` с API-стабами и TMA-стабом, не live TMA/production.
- B1/B2/B3 e2e перезапущены на candidate-байтах; B3 первый прогон дал timing `detail_closed`, повтор 131/131 — известный
  flake, не регрессия C1.
- `test_webapp_hubs_matrix_ui::test_r4_custom_modules_removed` остается pre-existing red на base и candidate (мертвый
  assertion `var MODULES = [`); не связан с C1.
- `tests-node.txt` по-прежнему указывает 127/130 (фактически 128/131); evidence-гигиена, вывод не меняется.
- `requirements_gate.py check --stage plan` на release-дереве не запускался: `requirements-map.json` есть только в planning
  master; это ограничение линии, не C1.
- Deploy не выполнялся; release SHA/2.58.229 — отдельная стадия; этот addendum не является production-подтверждением.

## 9. c4: routes byte-freeze re-pin (REL-229-PIN-01)

- Кандидат c4: `4618a3be2` (`feat/mod-acl-m4c1`, parent `83a38a5be`), evidence tip `a7bf0da1f`; master evidence `1aed19bab`/`3740453e2`.
- Дельта c4: только `tests/test_round1025_f8_registry.py` (+6/-1) и `tests/test_mca23_planned_vs_actual.py` (+5/-1) —
  осознанный re-pin `ROUTES_SHA256_F11` + rationale; продукт с `eb305b6fe` не менялся, APP_VERSION candidate 2.58.228.
- Пин: старый `4faa0a5379a9943d7b0f11403a051777eb779a033c3bc069a1b3300cb7392ee7` = sha256(base `374dc6060`);
  фактический/новый `70875819c728e9da618194476a6d063cc291de375935ae1cc64f405b94cf56c2` = sha256(`web/api/routes.py`,
  blob `2f0ff2ab1a7e1ae452dbf1bbd9d90221541aa438`); оба файла обновлены; `tools/_pins_258152_reissue_routes.py --check`
  = `CHECK OK`; routes-инвентарь 76/63 не менялся; diff `routes.py` от base — ровно +12 строк (три honest 503-guard'а),
  не рефакторинг, без новых endpoint'ов/полей/флагов/DDL.
- Проверки: 2 целевых pin-теста (`test_mca17c...::test_routes_py_byte_freeze_pin_intact`,
  `test_round1025_f8_registry...::test_routes_file_unchanged`) — **2 passed**; полный 24-file pin-guard на candidate —
  **856 passed / 4 failed**, на base `374dc6060` — **856/4 с теми же 4 node-id** (`tool_coordinator` x2,
  `unified_image` x2); новых падений нет. C1 Playwright — PASS 0 (7 viewport + error/non-global/used-role);
  Python focused 320/1 (pre-existing `test_r4_custom_modules_removed`); JS 128/131 (3 pre-existing);
  `node --check`/`py_compile` OK; B1 138/0, B2 92/0, B3 131/131 (product bytes совпадают с `eb305b6fe`, prior-прогоны
  применимы; Builder также перезапускал).
- Release integration: `release/mod-acl-m4c1-2.58.229` (`39a5a2593`) содержит product blobs C1, идентичные `eb305b6fe`
  (`app.js 6b597665e`, `index.html aeadcc7d8`, `services/access.py aa085d479`, `web/api/access.py 2d51bb330`,
  `web/api/routes.py 2f0ff2ab1`), кроме `config/settings.py` (APP_VERSION 2.58.229). `sha256(routes.py)` на release =
  новый пин; c4 patch (tests-only) `git apply --check` на release-worktree = **OK**. Текущий release pin-guard по
  assembly — 854/6 (4 pre-existing + 2 stale-pin); после c4 ожидается **856/4**. Порядок: C1 product commits уже в
  release, затем cherry-pick c4, затем повторный 24-file pin-guard на release-ветке; deploy — только после зеленого
  pin-guard и preflight 6.4.
- Условие: пин валиден только для `routes.py` blob `2f0ff2ab1`; любой последующий Δ routes (C2/C3) требует нового
  осознанного re-pin. c4 — tests-only, version bump 2.58.229 остается валидным.
- Вердикт: **APPROVED_FOR_RELEASE_PREPARATION**; REL-229-PIN-01 закрыт; блокеров нет. SCN-01 — RFL; C2/C3 — вне scope;
  deploy/LLM/SSH/прод не вызывались.

```json
{
  "artifact": "REL-229-PIN-01 review (c4)",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "4618a3be2",
  "evidence": "a7bf0da1f",
  "master_evidence": "1aed19bab / 3740453e2",
  "base": "374dc60609986a9250170a34a48c93bf2ba85e29",
  "old_pin": "4faa0a5379a9943d7b0f11403a051777eb779a033c3bc069a1b3300cb7392ee7",
  "new_pin": "70875819c728e9da618194476a6d063cc291de375935ae1cc64f405b94cf56c2",
  "routes_blob": "2f0ff2ab1a7e1ae452dbf1bbd9d90221541aa438",
  "route_inventory": "76/63 unchanged",
  "pin_tool_check": "CHECK OK",
  "target_pin_tests": "2 passed",
  "pin_guard_candidate": "856 passed / 4 failed",
  "pin_guard_base": "856 passed / 4 failed, same node ids",
  "release_branch": "release/mod-acl-m4c1-2.58.229",
  "release_head": "39a5a2593",
  "release_routes_blob": "2f0ff2ab1a7e1ae452dbf1bbd9d90221541aa438",
  "release_apply_check": "OK",
  "release_pin_guard_before": "854 passed / 6 failed (4 pre-existing + 2 stale pin)",
  "release_pin_guard_expected_after_c4": "856 passed / 4 failed",
  "new_findings": [],
  "scn_01": "RFL",
  "c2_c3": "OUT_OF_SCOPE"
}
```
