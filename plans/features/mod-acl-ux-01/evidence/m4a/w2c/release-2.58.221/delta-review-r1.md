# Release 2.58.221 — независимый delta review r1 (MOD-ACL-UX-01 M4A W2c)

Роль: **Reviewer** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`). Сессия: `ses_e095aca8effeDUf8Clcrfd7jGV`.
Дата: **2026-11-20, 14:07 +12:00** (02:07 UTC). Режим: read-only; единственная запись — этот файл в main checkout, без коммита.
Нет SSH, production, деплоя, релиза и заявления VERIFIED. Кандидат/ветка не изменялись; временные мутации откатаны побайтно (хеши сверены).

```json
{
  "review": "2.58.221 MOD-ACL-UX-01 M4A W2c release delta",
  "verdict": "APPROVED_FOR_DEPLOY",
  "release": "2.58.221",
  "tip": "8f8f3f3bc2f1f9124881e40f8db5c2b4631231f5",
  "content_commit": "1c75a1d8a2b1f573c44deabab4d38bfcbc20ddbe",
  "content_tree": "2c80f26fc2a8fb7a9242b5355810eda09bd05f40",
  "merge": "c16c3566d4cb6d0cbd68c1f58eb4527380e49daf",
  "merge_parents": ["d03027b1bc3811a0614c5a2e38342eb9e77c4ea5", "67ef30cd120163132a2f2e894a0fe474bba9623d"],
  "merge_tree_equals_candidate": true,
  "candidate": "67ef30cd120163132a2f2e894a0fe474bba9623d",
  "base_rollback": "d03027b1bc3811a0614c5a2e38342eb9e77c4ea5",
  "base_content": "8e05e9a4d7ae7dafba6ab4efca405149264d5ba5",
  "app_version": "2.58.221",
  "schema": 48,
  "ddl": 0,
  "product_files": ["web/app.js", "web/index.html", "web/static/app.css"],
  "product_delta": "+277/-9 (web only)",
  "bump": "30 files, +31/-31 (APP_VERSION + 24 Python pins + 4 JS pins + registry meta)",
  "release_delta": "74 files, +13871/-42 (product + tests/tools + evidence)",
  "tests": {
    "node_w2c_7": "0 fail (235/207/64/75/141/356/83)",
    "node_f1_targeted": "2/2 green (round1025_f7_permsoc_local, routing)",
    "js_version_pins_4": "0 fail",
    "w2c_playwright_6": "6 viewports, failures=0",
    "m4a_catalog_e2e": "failures=0",
    "affected_python_subset": "6 failed / 78 passed; same 6 nodeids + same assertion on base",
    "version_pins_24": "856 passed / 4 failed; same 4 nodeids on base",
    "broad_js": "candidate 124/4, base 123/4, same four files",
    "fixture_drift": "test_js_fixture_matches_live_registry PASSED"
  },
  "mutations": {
    "F1_guard_removed": "KILLED: both targeted node tests exit 1; TypeError: self.submoduleOwnedGroups is not a function",
    "F2_touch_override_removed": "KILLED: catalog chip 16 px at 768/390/320",
    "F3_breakpoint_1023": "KILLED: split two-column at 1024/1152/1199 (656/320, 741/363, 773/378)"
  },
  "assembly": {
    "manifest_dry_run": "2.58.221, deployed_sha=actual checkout 8f8f3f3b, previous d03027b1/2.58.220, dirty_tracked=false, exit 0",
    "rollback": "d03027b1, schema 48, DDL 0, no migration/data/settings action",
    "status": "REVIEW, verified=false, deployed=false",
    "rows": "MAC-S5-NAV-01/LAY-01/WF-01 = REVIEW (VERIFIED не добавлен)",
    "review_r2": "input only; not VERIFIED"
  },
  "blocking": [],
  "residual": [
    "B-1/B-2/B-3 (BL-MAC-W2C-RESIDUALS) остаются backlog; B-2 не введён W2c",
    "affected-Python 13-файловый батч не воспроизведён целиком (состав не записан); воспроизведены точные 6 nodeids на 4 файлах, base-identical",
    "6/4/4 pre-existing падения не считаются pass и не скрыты",
    "O-1/O-2 non-blocking наблюдения визуального прохода (см. раздел 7)",
    "нет production/live/VERIFIED"
  ],
  "next_action": "DevOps деплоит фактический checkout этой ветки по runbook; после deploy-byte evidence PM переводит W2c-строки из REVIEW; VERIFIED в этом ревью не заявляется."
}
```

## 1. Точное дерево (проверено по объектам)

| Проверка | Команда | Результат |
|---|---|---|
| backend/API delta | `git diff --name-status d03027b1..8f8f3f3b -- services handlers web/api config` | только `M config/settings.py` (APP_VERSION) |
| product delta | `git diff --name-status d03027b1..8f8f3f3b -- web` | ровно `web/app.js`, `web/index.html`, `web/static/app.css` |
| bump | `git show --stat 1c75a1d8` | 30 files, **+31/-31**; только `APP_VERSION` + 24 Python пина + 4 JS-пина + `plans/docs/param-registry-round1025.meta.md` |
| bump: пины не ослаблены | уникальные +/- строки bump-коммита | только замена `2.58.220` на `2.58.221` (в т.ч. escaped `2\.58\.221`); сила assert не менялась |
| merge | `git cat-file -p c16c3566`; `git diff --stat 67ef30cd..c16c3566` | parents `d03027b1`+`67ef30cd`, merge tree `a0967ce4` == tree кандидата, diff пуст |
| content tree | `git rev-parse '1c75a1d8^{tree}'` | `2c80f26f...` — совпадает с заявленным |
| web не менялся после кандидата | `git diff --stat 67ef30cd..1c75a1d8 -- web` | пусто |
| bump-скоуп | `git diff --name-only 67ef30cd..8f8f3f3b -- services handlers web/api web/static/app.css config` | только `config/settings.py` |
| полный состав | `git diff --name-status d03027b1..8f8f3f3b` | 74 файла: 3 product, 1 tool, 6 test-файлов, 30 bump, 34 evidence/README/shots |
| чужие plans | поиск `plans/features/evol/audit/evidence/*` в дельте | **отсутствуют** (регенерированные suite-файлы в коммит не попали) |
| DDL/схема | `git diff --name-only` по `*migration*`, `db/*`, `alembic/*`; grep CREATE/ALTER/DROP в product-diff | пусто / 0 |
| схема-код | `git diff --name-status d03027b1..HEAD -- services` | пусто, значит `services/database.py` байт-идентичен deployed 2.58.220 (schema 48) |
| registry | `python tools/gen_param_registry_round1025.py --check` | `CHECK OK: реестр 648 == REGISTRY...` |
| гигиена | `git diff --check d03027b1..HEAD` | exit 0 |
| секреты | скан product/tests/tools на `api_key`, `secret`, `token=`, `password`, `PRIVATE KEY`, `sk-...`, `bot<digits>:` | совпадений нет |

## 2. Продуктовая семантика (source coverage, не только тесты)

- **NAV-01 привязан к фактическому DTO.** `registry_for_frontend()` (`services/module_registry.py:480`) отдаёт `parent_id`; значения `memory` у stories/experience/random и `persona` у character. Клиентская нормализация `f3ApplyModuleRegistry` переносит `parent_id`, `settings_groups` в `settingsGroups`, `kind = spec.kind || spec.classification`, `tabs`. Фикстура node-тестов сверена с живым реестром (`test_js_fixture_matches_live_registry` — PASSED), т.е. тесты не проверяют выдуманный DTO.
- **Fail-closed.** `moduleParentInfo` возвращает `null` для неизвестного `parent_id`; ссылка не рисуется. `submoduleOwnedGroups` возвращает `{}` без parent, поэтому при незагруженном DTO поля не исчезают (деградация без потери данных).
- **F1 (guard).** Три вызова (`_memoryGroups`, `memorySubgroupChips`, `_permsocOwnerGroups`) защищены `typeof ... === 'function'`; production-путь не меняется (метод есть), урезанные unit-контексты не падают.
- **F2 (touch).** `.module-catalog .module-parent-chip` получает `min-height:44px` + прозрачные `padding-block:14px; margin-block:-14px` под `(max-width:1199px), (pointer: coarse)`; видимая пилюля 16 px, карточка не растёт.
- **F3 (split).** Коллапс `.workspace-split` на `max-width:1199px`; при 1200 и выше — 12-колоночная сетка 8/4. Обёртка opt-in ровно одна (`data-workspace-split-blocks="2"`, только `mod_direct/models`), где уже два независимых sibling-блока.
- **Ширины.** `workspaceSurfaceClass` — **computed** (возвращает строку), поэтому `:class` реально ставит `workspace-surface--complex|small|infrastructure|maintenance`; подтверждено и runtime-классом на `<main>`, и фактической шириной контента.
- Backend/ACL/composer не менялись; RBAC-путь прежний: блок owner-ссылок рендерится внутри разрешённой вкладки (`v-else` после «Нет доступа»), ссылки ведут на существующие маршруты, права проверяет сама страница. Новых данных/полей/эндпоинтов нет.

## 3. Независимые прогоны (собственные, не из evidence)

Рабочий чекаут: `WorkspaceData/worktrees/.../mod-acl-ux-01-w2c-1c42e502b218-04ba5818` @ `8f8f3f3b`, tracked tree clean.

| Батч | Результат |
|---|---|
| Node 7 W2c (`mod_acl_ux_m3`, `m4_catalog`, `m4_module_params`, `m4_review_fixes`, `w2a`, `w2b`, `w2c`) | **0 fail**; 235 / 207 / 64 / 75 / 141 / 356 / **83** |
| F1-targeted: `round1025_f7_permsoc_local_test.js`, `routing_test.js` | **0 fail** (green) |
| JS-пины 4 (hotfix7/8/9/10) | **0 fail** |
| W2c Playwright (`tools/ui_mod_acl_m4a_w2c_e2e.py`) | **viewports=6, failures=0** |
| M4A catalog e2e (`tools/ui_mod_acl_m4_catalog_e2e.py`) | `M4A-CATALOG-E2E OK, failures=0` |
| 24 Python-пина из bump-коммита | **856 passed / 4 failed**; nodeids: `test_tool_coordinator_round1026::TestBounds::{test_forbidden_paths_out_of_diff,test_canon_twelve_tools}`, `test_unified_image_request_round1026::{TestToolDescriptionU21::test_canon_unchanged,TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline}` |
| те же 2 файла на base `d03027b1` | **4 failed / 75 passed**, те же nodeids |
| Broad JS: все `tests/js/*_test.js` | candidate **124 файла / 4 fail**; base `d03027b1` **123 / 4**, те же 4: `asap6_wave2_ux_tabs`, `evol_cog_scene`, `round1025_ia_routing`, `ur_ui_settings`; регрессий 0 |
| Affected Python: 4 файла, содержащие заявленные 6 падений | candidate **6 failed / 78 passed**; base — **те же 6 nodeids**. Точечно сверены причины: `test_webapp_f5_round1025::test_workspace_metadata_present` (`assert "m.routeSlug = String(m.id)..."`) и `test_webapp_nav_disclosure_ui::test_11_modules_and_labels` (`assert "var MODULES = ["`) — идентичный текст на base и кандидате; это устаревшие структурные ассерты, не W2c |

## 4. Мутации (фальсификация, не декларация)

Каждая мутация применялась в кандидатном worktree, проверялась, затем откатывалась через `git checkout --` со сверкой `git hash-object` == `git rev-parse HEAD:<path>`; итоговый `git status --porcelain` — 0 строк.

| Мутация | Результат |
|---|---|
| **F1**: убрать `typeof`-гварды (3 места), оставить прямые вызовы | **KILLED**: оба targeted-теста exit=1, `TypeError: self.submoduleOwnedGroups is not a function`; восстановлено (`app.js` blob `2444786c` == HEAD) |
| **F2**: удалить `.module-catalog .module-parent-chip{min-height:44px;...}` | **KILLED**: чипы `16,16,16,16` на 768/390/320 (карточки 132/146/162 без изменений); восстановлено (`app.css` blob `607c17a8` == HEAD) |
| **F3**: коллапс `1199` в `1023` | **KILLED**: на 1024/1152/1199 split остаётся двухколоночным `656/320`, `741/363`, `773/378` (совпадает с заявленным); восстановлено |

## 5. Assembly, манифест, rollback

- `python tools/release_manifest.py --repo-root . --dry-run` (с локально восстановленным предыдущим `.deploy/release.json`, затем удалённым): **version 2.58.221**, `deployed_sha` = фактический checkout `8f8f3f3b`, `previous_sha = d03027b1...`, `previous_version = 2.58.220`, `dirty_tracked=false`, exit 0. Assembly-артефакт фиксировал content-tip `1c75a1d8` — это тот же продуктовый байт-набор (между `1c75a1d8` и `8f8f3f3b` только evidence), так что расхождение честное.
- `rollback.json`: цель `d03027b1` (2.58.220), schema 48, DDL 0, без миграций/данных/настроек. Совместимо: код схемы байт-идентичен base, новых флагов/store/embedding/LLM нет.
- `postdeploy-runbook-2.58.221.md`: health/version/schema/identity/journal/settings/disk + W2c NAV/LAY/WF, Playwright 5 viewports + 1680 и 1024/1152/1199/1200 split, Browser Use desktop 1440 + mobile 390; **S2/S3 TIME-03 probe не требуется** и не превращён в owner-QA.
- Статусы: assembly/test JSON — `REVIEW, verified=false, deployed=false`; `requirements-map.json`: `MAC-S5-NAV-01`, `MAC-S5-LAY-01`, `MAC-S5-WF-01` = **REVIEW** (VERIFIED не добавлен). Ложного зелёного гейта нет.
- Backlog: `plans/backlog.md` содержит `BL-MAC-W2C-RESIDUALS` с B-1 (topbar/breadcrumb «Статус / <Название>»), B-2 (каталог 3 колонки на 1152-1199), B-3 (tooling-заглушка oversight в serve). B-2 **не введён** этим кандидатом: правила сетки каталога не менялись (CSS-дифф чисто аддитивный, +89/-0).

## 6. UI/UX гейт (оба слоя)

**Playwright** (детерминированно): 6 viewports 1680/1440/1280/768/390/320 — 21 карточка, колонки 4/4/3/2/1/1, чипы 44 px на 768/390/320, карточки 132-164, каталог и страницы без горизонтального overflow, 0 JS-ошибок, клик по чипу ведёт на `#/memory/rag`, owner-ссылки без дублей полей.

**Независимый собственный пробник** (граница F3, реальные rects, чистый кандидат): 1024/1152/1199 — split одна колонка (`mainW == sideW`, `sideTop > mainTop`); 1200 — `629/307`, 1201 — `630/307`, 1680 — `949/467` (отношение около 2.05:1, один top). Ширины: complex не шире 1440 (1680 -> 1432; 1200 -> 952 при контейнере 984), small 900-1000 (1199 -> 1000, 1200 -> 952, 1680 -> 1000). Класс на `<main>` фактически `workspace-surface workspace-surface--complex|small`. Каталог: чипы `44` px, overflow 0, фокус с клавиатуры + Enter -> `#/memory/rag`. Overview-ссылки: 9 реальных `<a href="#/modules/summary/<tab>">`, клик переводит hash и ставит `aria-current` (двойной навигации нет). Ошибок консоли/страницы нет.

**Browser Use** (реальный Chrome, тот же рендер, API-стабы локального стенда): 1680 desktop каталог (4 колонки, группы, чипы «Часть «Памяти»»/«Часть «PERMsoc»»), 1440 каталог и `#/modules/direct/models` (8/4 около 2:1, три карточки читаемы), 1024 `direct/models` (стек, сводка на всю ширину), 390 каталог и `direct/models` (одна колонка, тач-строка tri-state, скролл-таб-стрип), 390 `#/memory/rag` (owner-ссылки сверху), 1440 `nostalgia/settings` (контент ровно около 1000), 1440 `#/permsoc` (owner-ссылка, полей «Характера» нет). Иерархия/читаемость/переносы в порядке, клиппинга контролов и модалок нет, цвет не единственный сигнал (текстовые статусы сохранены), горизонтального overflow нет.

## 7. Findings и допуск к деплою

**Блокирующих продуктовых дефектов нет.** F1/F2/F3 закрыты и независимо убиваются мутациями; побочных регрессий в затронутых поверхностях не найдено.

Non-blocking наблюдения (мои, в том же проходе; на допуск не влияют):

- **O-1 (BACKLOG_ONLY).** На 1440/1680 (4 колонки каталога) строка «Проверено: ...» у 4 подмодульных карточек сжимается до ~89 px и обрезается («Проверено: 17.11...»), полное значение остаётся в `title`. Это санкционированный W2a-паттерн «10 px, ellipsis + title», высота карточки не выросла; но чип съел часть ширины. Косметика плотности, не нарушение контракта.
- **O-2 (BACKLOG_ONLY).** На 390 прозрачный `padding-block:14px` чипа перекрывает нижние ~6 px неинтерактивной строки состояния («Включено / работа ещё не подтверждена») в полосе 21-107 px: визуально ничего не меняется, но редкий тап по нижней кромке текста может увести на родительскую поверхность. Следствие принятого F2-приёма (сохранение высоты карточки).
- **O-3 (справочно).** `submoduleOwnerLinks` сортирует по `catalogOrder`, но backend-DTO `catalog_order` не отдаёт (поле пре-существующее, `spec.catalog_order || 0`); фактический порядок = порядок DTO = порядок каталога, ожидание теста выполняется. Дефектом не является.
- **O-4 (provenance).** Указанный в задании sha `7cc44434...` **не резолвится** в этом репозитории. Фактический `review-w2c-r2.md` — blob `faeb5e35` (коммит `38a2ecf44`), его вердикт «Approved for release preparation»; release-копия `review-r2.md` — blob `4de0f501` и явно говорит «no independent APPROVED verdict / re-review input». Как VERIFIED ни один из них не использован.

## 8. Ограничения этого ревью

- Review-only: нет production/SSH/деплоя/live TMA и нет VERIFIED; effective-state на проде не проверялся.
- «Affected Python 13 файлов / 218 passed» не воспроизведён целиком: состав батча не записан в evidence. Воспроизведены точные 6 падающих nodeids на 4 содержащих их файлах и их base-идентичность; остальные 9 файлов не перепроверялись.
- 6 affected-Python, 4 version-pin и 4 broad-JS падения — baseline-identical, не считаются pass и не скрыты; это не W2c.
- Скриншоты Browser Use/Playwright этого прохода лежат в owned run-каталоге `WorkspaceData/runs/e31efba8c3a07ef5/mod-acl-w2c-review-ae77fababe51/probe-e63230d665/` (каталог подлежит unit-close после приёмки ревью); локальный стенд остановлен, временный `.deploy` удалён, worktree кандидата чист.
- Cognition-map parity tool недетерминирован (известное ограничение), поэтому visual-гейт опирается на Playwright + Browser Use + измеренные rects, а не на него.

## Verdict

**APPROVED FOR DEPLOY** — дерево/бамп/assembly соответствуют заявленному; продуктовая дельта ровно 3 web-файла без backend/DDL; обязательные проверки воспроизведены, F1/F2/F3 закрыты и фальсифицируемы; блокирующих дефектов нет.

W2c-строки остаются **REVIEW** до deployed-byte evidence; VERIFIED в этом ревью не заявляется, привязку строк выполняет PM после деплоя. Остаточные B-1/B-2/B-3 и наблюдения O-1/O-2 — backlog, не условие допуска.