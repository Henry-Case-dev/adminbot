# MOD-ACL-UX-01 M4C C1 — независимое ревью r1

- Фича: MOD-ACL-UX-01, M4C C1 «Роли и права» (`#/access/roles`).
- База: `374dc60609986a9250170a34a48c93bf2ba85e29` / 2.58.228 (`release/mod-acl-m4b3-2.58.228`, deployed).
- Кандидат: `feat/mod-acl-m4c1`, tip `c334b757888ca7197bb995f3e0ba92eba3526d4a`; продукт `422dbbd38` + `de80a6cb9`; evidence `f06b53802`/`69166ac69`/`c334b7578`.
- Контракт: `plans/features/mod-acl-ux-01/evidence/m4c/c1-contract-2026-11-21.md` (`74ac099e3`). Evidence: `plans/features/mod-acl-ux-01/evidence/m4c/c1/**` (`bfe55d750`).
- Дата: 2026-11-22 01:35 +12. Reviewer независимый; продукт/тесты/карта/очередь не менялись; этот файл — единственная запись.

## 1. Вердикт

**NEEDS_FIXES.** Кодовая часть C1 в основном соответствует контракту: страница вместо модалки, route/deep link/Back,
220-280 px, дерево Раздел-Модуль-Группа-Параметр, клиентский поиск без запросов, честные 401/403/404/503-карточки,
strict-матрица 503 и cold-503, whole-object preservation, superuser read-only, границы C2/C3 не протащены.
Два IN_SCOPE расхождения блокируют candidate: (F01) в состояниях 403/503 счетчики показывают `0` как данные
(`0 из 0`, `РОЛИ 0`) и противоречат карточке ошибки; (F02) у занятой custom-роли кнопка `Удалить` остается
включенной, хотя контракт 7.5 требует disabled с причиной. Оба дефекта локальны (web/app.js + web/index.html),
без API/DDL; F03 (404-карточка без действия обновления списка) — non-blocking, рекомендуется в тот же раунд.

```json
{
  "artifact": "M4C C1 review r1",
  "feature": "MOD-ACL-UX-01",
  "increment": "M4C C1",
  "verdict": "NEEDS_FIXES",
  "base": "374dc60609986a9250170a34a48c93bf2ba85e29",
  "base_version": "2.58.228",
  "candidate_tip": "c334b757888ca7197bb995f3e0ba92eba3526d4a",
  "candidate_branch": "feat/mod-acl-m4c1",
  "product_commits": ["422dbbd38", "de80a6cb9"],
  "evidence_commits": ["f06b53802", "69166ac69", "c334b7578"],
  "contract_ref": "plans/features/mod-acl-ux-01/evidence/m4c/c1-contract-2026-11-21.md @ 74ac099e3",
  "evidence_ref": "plans/features/mod-acl-ux-01/evidence/m4c/c1/** @ bfe55d750",
  "app_version_unchanged": true,
  "product_scope": ["services/access.py", "web/api/access.py", "web/api/routes.py", "web/app.js", "web/index.html", "web/static/app.css"],
  "new_endpoints": 0,
  "new_fields": 0,
  "new_flags": 0,
  "ddl": 0,
  "covered_rows": [
    {"id": "MAC-S0-10", "status": "PASS_UI_PRESERVATION"},
    {"id": "MAC-S4-175", "status": "REVIEW_F01"},
    {"id": "MAC-S5-293", "status": "PASS"},
    {"id": "MAC-S5-294", "status": "REVIEW_F01"},
    {"id": "MAC-S8-501", "status": "REVIEW_F02"},
    {"id": "MAC-S8-502", "status": "PASS"},
    {"id": "MAC-S8-503", "status": "PASS"},
    {"id": "MAC-S8-504", "status": "PASS_OWNER_LIMIT"},
    {"id": "MAC-S8-521", "status": "PASS"},
    {"id": "MAC-S8-522", "status": "PASS_C1_PART"},
    {"id": "MAC-S15-09", "status": "PASS"},
    {"id": "MAC-S15-13", "status": "PASS_READ"},
    {"id": "MAC-S15-1-08", "status": "PASS"},
    {"id": "MAC-S8-PAGE-01", "status": "PASS"},
    {"id": "MAC-S8-PAGE-02", "status": "PASS"},
    {"id": "MAC-S8-LAY-01", "status": "PASS"},
    {"id": "MAC-S8-SEC-01", "status": "REVIEW_F01"},
    {"id": "MAC-AC-13", "status": "PASS_PAGE"}
  ],
  "findings": [
    {
      "id": "M4C1-R1-F01",
      "scope": "IN_SCOPE",
      "severity": "medium-low",
      "blocking": true,
      "title": "В состояниях 403/503 счетчики показывают 0 как данные: '0 из 0' и 'РОЛИ 0'",
      "contract_refs": ["MAC-S4-175", "MAC-S5-294", "MAC-S8-SEC-01", "contract 5.2/7.4"],
      "expected": "Счетчик рендерится только из успешно прочитанных данных; при 403/503 вместо числа — прочерк или скрытие; карточка ошибки не сопровождается нулевым счетчиком.",
      "actual": "В matrix-вкладке 'Доступ к параметрам: 0 из 0' видно одновременно с 'Сервис временно недоступен' (503) и с 'Нет доступа' (403 non-global); в 403-состоянии ролей бейдж 'РОЛИ 0' стоит рядом с текстом 'это не означает, что база пуста'.",
      "repro": "Playwright-стенд: MODE matrix=503 (durable screenshot: evidence/m4c/c1/shots/roles-error-matrix-503.png); non-global: подменить /api/me и /api/access/me, затем /api/access/param_permissions -> 403; заголовок показывает 0 из 0 рядом с Нет доступа (воспроизводимо, checks 13).",
      "root_cause": "loadMatrix catch очищает matrixItems, а заголовок считает matrixVisibleCount(matrixTree()) + matrixTotalCount(); загрузчик ролей очищает rolesList, а бейдж считает rolesList.length без проверки rolesError.",
      "fix": "Рендерить счетчики только при успешном чтении (matrixErrorStatus === 0 и isGlobalAdmin; rolesError === null); в error-состояниях '...'/'-' или скрыть."
    },
    {
      "id": "M4C1-R1-F02",
      "scope": "IN_SCOPE",
      "severity": "low",
      "blocking": true,
      "title": "Занятая custom-роль: 'Удалить' остается включенной, контракт 7.5 требует disabled с причиной",
      "contract_refs": ["MAC-S8-501", "contract 7.5"],
      "expected": "Для роли с role_usage>0 кнопка 'Удалить' disabled с причиной 'назначена N'; rename может оставаться доступным (сервер разрешает каскад).",
      "actual": "canEditRole({is_custom:true}) возвращает true при usage=1; 'Удалить' активна; title уже говорит 'Роль назначена 1 админ(ам) — сначала переназначьте'; сервер DELETE -> 409.",
      "repro": "node-проба с реальным web/app.js: canEditRole=true, roleUsageCount=1, hint про переназначение. UI-путь: создать custom-роль, назначить в #/access/admins, открыть #/access/roles, выбрать роль.",
      "root_cause": "canEditRole (app.js:32848) не учитывает role_usage; usage есть только в title (roleRestrictionHint).",
      "fix": "Разделить гейты: delete — disabled при usage>0 (и при superuser/builtin), rename — оставить; причину показывать в note, а не только в title."
    },
    {
      "id": "M4C1-R1-F03",
      "scope": "IN_SCOPE",
      "severity": "low",
      "blocking": false,
      "title": "404-карточка 'Обновите список ролей' не имеет действия обновления списка",
      "contract_refs": ["MAC-S8-501", "contract 7.4"],
      "expected": "Кнопка/действие обновления списка ролей, чтобы выйти из 404-состояния (роль удалена в другом окне).",
      "actual": "Единственная кнопка 'Обновить права роли' повторяет tree-запрос и снова получает 404; rolesList не перезагружается; выход — только полная перезагрузка страницы.",
      "repro": "MODE tree=404; нажать 'Обновить права роли' — повторный 404, список ролей не меняется.",
      "fix": "На 404 показывать 'Обновить список ролей' -> loadRoles() и снять выбор/ошибку; retry tree оставить как вторичное действие."
    }
  ],
  "non_blocking_count": 1,
  "backlog_count": 6,
  "row_recommendations": {
    "verified_eligible_after_fix": ["MAC-S0-10", "MAC-S5-293", "MAC-S8-502", "MAC-S8-503", "MAC-S8-504", "MAC-S8-521", "MAC-S8-522", "MAC-S15-09", "MAC-S15-13", "MAC-S15-1-08", "MAC-S8-PAGE-01", "MAC-S8-PAGE-02", "MAC-S8-LAY-01", "MAC-AC-13"],
    "review_pending_f01": ["MAC-S4-175", "MAC-S5-294", "MAC-S8-SEC-01"],
    "review_pending_f02": ["MAC-S8-501"],
    "rfl_not_owner_qa": ["живой non-global/local_admin/user/custom-сеанс в реальной TMA", "production read-only preflight bot_roles/bot_admins (contract 6.4) перед deploy"]
  }
}
```

## 2. Покрытие строк C1 (лично проверено)

| Строка | Статус | Что проверено |
|---|---|---|
| MAC-S0-10 | PASS (UI/preservation) | Страница вместо модалки, `data-roles-page`; `saveRole` стартует с полного `permissions`; `wildcard/access/chat_lore` сохраняются (node + browser-проба). |
| MAC-S4-175 | REVIEW (F01) | 401/403-карточки есть, 403 не пустой список, но счетчик `0` в error-состояниях противоречит карточке. |
| MAC-S5-293 | PASS | 622 параметра / 121 группа из API, без хардкода; `622 из 622` в DOM; 12 section-узлов = 9 категорий + access + chat_lore + блок действий. |
| MAC-S5-294 | REVIEW (F01) | 403/503 не показывают таблицу/дефолтную матрицу, но заголовок `0 из 0` читается как пустая БД. |
| MAC-S8-501 | REVIEW (F02) | Роли/тип/wildcard/custom, superuser read-only, last-admin/used-role 409 сервером не обойдены; delete занятой роли в UI не disabled. |
| MAC-S8-502 | PASS | 9 CATEGORIES + access + chat_lore; chat_lore из `role.permissions`, не из tree; wildcard read-only. |
| MAC-S8-503 | PASS | 7 фактических ACTIONS_TREE + owner-only read-only, без фиктивных id. |
| MAC-S8-504 | PASS (owner-limit) | Дерево nav-module-group-param; owner из boot `_f4Registry`; реальный DTO — 61 owner/60 fallback групп (322/300 параметров), 324/298 не выдаются за факт. |
| MAC-S8-521 | PASS | Клиентские поиск/дерево/collapsed, один основной scroll, 0 вложенных вертикальных скроллеров. |
| MAC-S8-522 | PASS (C1-часть) | Поиск key->owner->state; чтение чатового override/preview не делалось (C2). |
| MAC-S15-09 | PASS | Legacy `param_permissions` не удалялся, авто-миграций/чистки нет (diff + grep). |
| MAC-S15-13 | PASS (read) | View/edit и secret-бейдж видны; значения секретов не отдаются; negative view!=edit — C3. |
| MAC-S15-1-08 | PASS | Поиск фильтрует загруженные данные; счетчики сетевых запросов не растут на символ. |
| MAC-S8-PAGE-01 | PASS | Roles — самостоятельная страница; modal остались confirm/admins/local. |
| MAC-S8-PAGE-02 | PASS | Route/deep link/Back (кнопка и browser Back), storage не менялся, второго ACL/store нет. |
| MAC-S8-LAY-01 | PASS | 220-280 px слева (280 на 1440), minmax(0,1fr) справа, один scroll, без h-overflow 320-1920. |
| MAC-S8-SEC-01 | REVIEW (F01) | 401/403/404/503 разными карточками; h-overflow 0; negative initData/RBAC — C3; счетчики в error-состояниях (F01). |
| MAC-AC-13 | PASS (page) | Страница/группы/поиск; «путь разрешения» — C2. |

C2/C3 строки (MAC-S4-176, S8-505, S8-506, S8-520, S8-523, S8-524, S10-17, S15-08, S8-PREV-01, S8-LEG-01 и C2/C3-части)
не заявляются и не протащены: в diff нет `GET /api/access/effective`, chat `param_permissions`/`admins`, audit, DELETE,
revisions/409, S1/S2/S3-серверных guard'ов.

## 3. Фактический кандидат и границы

`git diff 374dc6060..c334b7578 --numstat`: продукт — только `services/access.py` (+23/-4), `web/api/access.py` (+8/-1),
`web/api/routes.py` (+12/-0), `web/app.js` (+661/-49), `web/index.html` (+368/-211), `web/static/app.css` (+182/-0).
`pg_db.py`/migrations/`config/settings.py` не менялись (DDL 0); `APP_VERSION` = 2.58.228; новых `@api_router`/`@router`
декораторов нет; `plans/` — только evidence `m4c/c1/**`; `progress_scope.json`/`workflow_state.md`/`memory_agi.py`/
`/summary`/telegram не тронуты. Модалка редактора роли удалена, `#/access/admins` и `#/access/local` — KEEP (в
`#/access/admins` заголовок «Роли» и поведение идентичны базе).

## 4. Выполненные проверки (команды и результаты)

| # | Команда/проверка | Результат |
|---|---|---|
| 1 | Новый `tests/test_webapp_access_matrix_read.py` на candidate | **17 passed** |
| 2 | Тот же файл на base `374dc6060` (read-only worktree) | **5 failed / 12 passed**: strict kwarg отсутствует, cold roles/tree отдают 200 — тест дискриминирует новое поведение |
| 3 | Python focused: `test_webapp_api`, `test_roles_admin`, `test_permissions`, `test_acl_global_admin_role_permission_gate`, `test_config_cache`, `test_mod_acl_ux_m2_tristate_write`, `test_webapp_evol_w13_touch_portal`, `test_webapp_hubs_matrix_ui` + новый файл | **320 passed, 1 failed**; единственное падение `test_webapp_hubs_matrix_ui.py::TestReviewerMinorsR1R4::test_r4_custom_modules_removed` (`var MODULES = [`), идентично падает на base — pre-existing, не регрессия |
| 4 | Новые node-тесты | `MOD-ACL-UX-M4C1-ROLES-PAGE-OK`, `MOD-ACL-UX-M4C1-EDITOR-PRESERVE-OK` |
| 5 | Полный `tests/js/*.js`, 131 файл | **128 pass / 3 fail** (`evol_cog_scene_test.js`, `round1025_ia_routing_test.js`, `ur_ui_settings_test.js`) — те же 3 падают на base; в `tests-node.txt` указано 127/130, требуется поправить счетчик evidence |
| 6 | `node --check web/app.js`; `py_compile services/access.py web/api/access.py web/api/routes.py tools/ui_mod_acl_m4c1_roles_e2e.py tests/test_webapp_access_matrix_read.py` | rc=0 |
| 7 | Playwright `tools/ui_mod_acl_m4c1_roles_e2e.py` (мой прогон, 7 viewport 1920/1440/1280/768/390/360/320 + 6 error-сценариев) | **PASS, 0 failures**; 622/121, aside 280, h-scroll 0, 0 nested scrollers, 1 tree-запрос на выбор роли, 0 запросов на символ |
| 8 | Browser Use (real Chrome), 1440/390/320, TMA-стаб на локальном стенде | 1440: aside 280, scrollWidth 1425, modal=false, title 1, `622 из 622`, 121 группа, 61 owner/60 fallback, 0 nested scroll; 390: aside none, switcher flex, `...` 45.5x44, tabs 44, scrollWidth 390; 320: scrollWidth 320, `...` 45.5x44; JS-ошибок 0 |
| 9 | Browser Use: superuser `admin`, local_admin, `...`, tabs, matrix, gates, hub -> roles, Back, browser Back | superuser: save отсутствует, 640/640 checkbox disabled, read-only note; local_admin: save есть, 413 checked, 2 indeterminate; gate-вкладка read-only; Back -> `#/access`, browser Back -> роли |
| 10 | Preservation-проба (реальный app.js + реальные `applyTree`/`saveRole`, browser-stand): no-op save `local_admin` | body `sections:['chat_lore','content','reactions']` + 258 limits/108 flags params; эффективные гранты до/после совпадают по `requires_permission` (ушли только маркеры `§limits`/`§flags`); снятие одного узла удалило ровно его |
| 11 | Мой counterexample: custom-роль с `sections:['limits']` + explicit `initiative.enabled`/`initiative.trigger_probability`, все limits-дети checked | candidate и base одинаково отправляют `sections:['limits']`, `params:[]` — explicit initiative-гранты теряются; pre-existing (base app.js:32961-32967); по контракту 0.1/backlog production-ролей с такими ключами нет (production не читался) -> backlog B02 |
| 12 | Strict-cache проба: заполненный `_db_override_cache` + `pool=None`, `strict=True` | `AccessStorageUnavailable` (кэш не маскирует недоступность); `strict=False` возвращает runtime-кэш |
| 13 | Non-global (custom_access) UI-проба: `/api/me` и `/api/access/me` non-global, matrix 403 | create/save/rename/delete/`...` отсутствуют, 640/640 disabled, matrix 403-карточка; **дефект F01**: `0 из 0` рядом с `Нет доступа`; JS-ошибок 0 |
| 14 | Used-role проба (реальный app.js) | `canEditRole({is_custom:true})` = true при usage=1, hint просит переназначить -> F02 |
| 15 | Границы: `git diff --name-only`, grep декораторов, `pg_db` diff, `APP_VERSION` | новых endpoint/полей/флагов/DDL нет; services — только access.py; APP_VERSION 2.58.228 |

## 5. Security-вывод

- **Новых write/assign-путей нет.** Изменены только GET-ветки (`/api/roles`, `/api/admins`, `/api/roles/tree`) и
  strict-чтение матрицы; create/edit/rename/delete/assign — существующие endpoint'ы и существующие server-guard'ы.
- **UI-гейты C1.** create/edit/save/rename/delete требуют `is_global_admin` (методы `createRole`/`saveRole` возвращаются
  без запроса; `canEditRole` включает `isGlobalAdmin`); superuser read-only (save недоступен, rename/delete disabled,
  сервер и до C1 отдавал 403); non-global — read-only (проверено non-global-пробой). Это **политика UI**, не серверная
  граница: серверные S1 (custom `section.access` может POST /api/roles), S2 (reassign без guard), S3 (superuser
  wildcard через API) остаются C3 и C1 их не заявляет. Положительно: базовая версия `saveRole` не имела UI-гейта, C1
  закрывает этот путь для non-global.
- **`global:true`** снимает `X-Chat-Id`; `requires_permission`/`user_is_global_admin`/`post_admins`/`remove_admin` не
  используют chat-контекст (`deps.py:192-249`, `routes.py:3373-3425`), поэтому авторизация не расширяется.
- **Fail-closed.** `GET /api/access/param_permissions`: pool=None/исключение -> 503, не дефолтная матрица; strict-чтение
  обходит TTL-кэш (проверено с заполненным кэшем); runtime `db_override_map(strict=False)` остаётся fail-open (бот жив);
  cold roles/admins/tree -> 503 при пустом кэше и `pg_available=false`, seeded-снимок -> 200.
- **Данные.** Whole-object preservation подтвержден для `wildcard`/`access`/`chat_lore`/unknown; эффективные права
  фактических ролей (`admin`, `local_admin`, `moderator`, `user`) при no-op save не меняются. Остаточные
  pre-existing края — backlog B02/B03.
- **Секреты.** Матрица/дерево отдают только `secret`-бейдж и ключи, не значения; новых полей нет.
- **Preflight 6.4 не выполнен** (нет production-доступа в рамках этой ветки; прод не трогался). Перед deploy обязательна
  read-only проверка `bot_roles`/`bot_admins`: если появилась custom-роль с `section.access`, назначенная не-владельцу,
  S1 вытаскивается в C1, иначе deploy останавливается. Это deploy-precondition, не owner QA.

## 6. Findings

### M4C1-R1-F01 — счетчики 0 в error-состояниях (blocking, medium-low)

- Ожидаемо: `0 из 0` и `РОЛИ 0` не рендерятся, если данные не прочитаны; error-карточка не сопровождается нулевым счетчиком.
- Фактически: `roles-error-matrix-503.png` — `Доступ к параметрам: 0 из 0` над `Сервис временно недоступен ... Дефолтная
  матрица не подставляется`; non-global 403 — `0 из 0` над `Нет доступа`; 403 ролей — `РОЛИ 0` рядом с `это не означает,
  что база пуста`.
- Причина: `loadMatrix` catch очищает `matrixItems`; заголовок (`index.html:11752`) считает `matrixVisibleCount(matrixTree())`
  + `matrixTotalCount()` без проверки `matrixErrorStatus`; бейдж ролей (`index.html:11552`) считает `rolesList.length` без
  проверки `rolesError`.
- Исправление: рендерить счетчики только при успешном чтении; в error-состояниях `...`/`-`/скрыть. Затрагивает
  `web/index.html` (+ при желании `app.js` helper), без API.

### M4C1-R1-F02 — занятая custom-роль: delete включен (blocking, low)

- Ожидаемо (contract 7.5): `delete disabled` + причина `назначена N`; rename может оставаться.
- Фактически: `canEditRole` (app.js:32848) true при usage=1; кнопка активна; сервер DELETE -> 409
  (`routes.py:3533-3537`); `roleRestrictionHint` уже содержит причину, но только в title.
- Причина: `role_usage` учитывается только в hint; в гейте кнопки — нет.
- Исправление: отдельный гейт удаления (`usage>0`/superuser/builtin), причина — видимым note, не только title.
  Rename не блокировать (сервер разрешает каскад).

### M4C1-R1-F03 — 404 без действия обновления списка (non-blocking, low)

- Ожидаемо (contract 7.4): действие обновления списка ролей.
- Фактически: кнопка `Обновить права роли` (`index.html:11672`) повторяет tree-запрос -> снова 404; список ролей не
  перезагружается; выход — только reload страницы.
- Исправление: на 404 — `loadRoles()` + сброс выбора/ошибки; tree-retry оставить вторичным.

## 7. Backlog (не блокирует C1, записано с evidence)

- **B01 (P1, pre-existing).** На <=479 px матрица скрывает колонку `Чтение`: `app.css:894` (та же строка в base)
  `.avail-list td:nth-child(2){display:none}` под `@media (max-width:479px)`; `.matrix-table` использует класс `avail-list`.
  Замер 390/320: `td[data-label=Чтение]` -> `display:none`, видны только `Запись` и `Эффективные роли`. C1 этот CSS не
  менял; e2e проверяет `matrixRowsVisible`/`matrixEffective`, но не read-колонку. Итог: на мобильной TMA нельзя
  смотреть/менять read-права. Рекомендация: отдельная правка (не прятать колонку для matrix-table) + e2e-assert; в C1
  evidence не заявлять полный mobile per-param edit.
- **B02 (P2, pre-existing).** При полностью отмеченной секции `saveRole` удаляет explicit-параметры этой секции, включая
  ключи, которые секция не покрывает (`initiative.*` в limits/flags, `random.*` в memory, 15 параметров). Проверено:
  candidate и base одинаково теряют `initiative.enabled` (base app.js:32961-32967). По контракту 0.1/backlog в production 4 built-in
  и 0 custom (production не читался в этой вете), но latent grant-loss. Рекомендация: не удалять explicit, если `match_permission` не покрывает.
- **B03 (P2, pre-existing).** No-op save `local_admin` конвертирует `sections:['limits','flags',...]` в ~366 explicit
  params и убирает section-маркеры; эффективные права сегодня совпадают (проверено), но новые limits/flags параметры
  перестанут покрываться. Рекомендация: сохранять section-маркер, если он не конфликтует с unchecked-детьми.
- **B04 (P3, pre-existing).** `#/access/admins` (KEEP) не рендерит `adminsError`: при 403/503 список пуст без карточки;
  C1 добавляет cold 503 для `/api/admins`, поведение экрана не менялось (и раньше пусто). Рекомендация: honest-карточка.
- **B05 (P4, pre-existing).** Hub-карточка «Матрица прав» ведет на страницу «Роли и права»; в шапке C1 поправил
  breadcrumb, но метка входа осталась прежней.
- **B06 (P4, performance).** Поиск в матрице — ~47-55 мс на ввод (headless desktop): `matrixTree()` вызывается 3 раза за
  рендер (заголовок + v-for + empty-check). Сетевых запросов нет; при 622 пунктах приемлемо, но на медленном мобильном
  возможен заметный лаг; при жалобах — computed/memo.

## 8. Ограничения ревью

- Playwright/Browser Use — локальный стенд `ui_mod_acl_m4c1_roles_e2e.py` с API-стабами (реальный param_catalog/
  module_registry) и TMA-стабом; это **не** live TMA/production. Живой non-global/TMA-сеанс — RFL, не owner QA.
- Production preflight 6.4 не выполнялся (прод не трогался по условию веты); перед deploy — обязательный read-only шаг.
- `requirements_gate.py check --stage plan` на release-дереве не запускался: `requirements-map.json` есть только в
  planning-линии master, в base/candidate его нет; это ограничение линии, а не C1.
- Owner-метрики: реальный DTO — 21 видимый модуль, 61 owner/60 fallback групп, 322/300 параметров; registry-wide
  62/324/298 из контракта требует hidden-модуля в DTO (новый API), C1 этого не делает и нигде не выдает 324/298 за факт.
- В `tests-node.txt` указано 127/130; мой полный прогон — 128/131 (3 падения идентичны base); счетчик в evidence
  рекомендуется поправить, вывод не меняется.
- `test_webapp_hubs_matrix_ui.py::test_r4_custom_modules_removed` (`var MODULES = [`) красный и на base; Builder осознанно
  менял этот файл, но не обновил мертвый assertion — pre-existing, не блокер C1.
- Артефакт создан на master; продукт/тесты/карта/`progress_scope.json`/`workflow_state.md` не изменялись; deploy не было.

## 9. Рекомендация по строкам и re-review

- **VERIFIED-eligible после исправления F01/F02 и повторной проверки точных правок:** MAC-S0-10, S5-293, S8-502, S8-503,
  S8-504, S8-521, S8-522, S15-09, S15-13, S15-1-08, S8-PAGE-01, S8-PAGE-02, S8-LAY-01, AC-13 (14 строк).
- **REVIEW (закрыть F01):** MAC-S4-175, MAC-S5-294, MAC-S8-SEC-01.
- **REVIEW (закрыть F02):** MAC-S8-501.
- **RFL / не owner QA:** живой non-global/local_admin/user/custom TMA-сеанс; production read-only preflight 6.4 перед deploy.
- **C2/C3:** не делались и не протащены; отдельные инкременты; S1/S2/S3 остаются C3.
- **Re-review scope (узкий):** diff исправлений F01/F02 (+F03, если войдет) в `web/index.html`/`web/app.js`; повторить
  error-состояния (roles 403/503, matrix 403/503, non-global matrix), used-role состояние, node new 2/2, Python новый
  файл, целевой Playwright (error-сценарии + 390/1440) и Browser Use 390/1440; сохранить применимые доказательства
  неизменных строк, не перезапускать весь аудит.
