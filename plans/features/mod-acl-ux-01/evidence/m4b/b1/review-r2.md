# M4B B1 - независимое ревью r2 (F01-F03)

- Фича: MOD-ACL-UX-01, M4B B1 «Пять лент: досье, дедупликация, сетка».
- База: `40fe603f0aac853af99656bac1934ec5f3d160f9` / 2.58.223.
- Product candidate: `5f8026b2fb9a1509c09df834b2154d8c3c71d393`.
- Branch tip: `b360cd8aa866a7892ede1754eaae23c6ebceb997` (docs/evidence only above product).
- Предыдущий review: `review-r1.md`, вердикт NEEDS_FIXES, findings `B1-R1-F01/F02/F03`.
- Reviewer: независимый; продукт/тесты/карта/статусы не изменялись. Дата: 2026-11-20 22:15 +12.
- Контракт: `plans/features/mod-acl-ux-01/evidence/m4b/m4b-m4c-brief.md` §4.1, §3, §6, §7; design §4.7/§6/§8/§11.

## 1. Вердикт

**APPROVED_FOR_RELEASE_PREPARATION.** F01-F03 закрыты на candidate `5f8026b2`: cross-scope stale досье устранён (gen/epoch + reset на любой смене чата), 14 ранее красных Python-тестов осознанно переписаны и зелёные на candidate, w10/w15 e2e переведены на пятую ленту. Продуктовый дельта r0->r1 - только `web/app.js` (+37/-16), backend/API/DDL/flags/prompts не тронуты. VERIFIED/деплой не заявляются: live S6-307/S15-03 остаются postdeploy.
```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "feature": "MOD-ACL-UX-01",
  "increment": "M4B B1",
  "base": "40fe603f0aac853af99656bac1934ec5f3d160f9",
  "candidate": "5f8026b2fb9a1509c09df834b2154d8c3c71d393",
  "branch_tip": "b360cd8aa866a7892ede1754eaae23c6ebceb997",
  "branch": "release/mod-acl-m4b1-2.58.224",
  "previous_review": {"path": "plans/features/mod-acl-ux-01/evidence/m4b/b1/review-r1.md", "sha256_at_c23f7a56": "6fc1e0ea55363ee75c1597f26b4f8ac416d25fc8233ffc206bc092a7822d2344", "sha256_at_b360cd8a": "50038cfa9dcba574ebdc54a7705bcb97dfee4f274e630a3753d03aa9a50a4a36", "note": "b360 trim only BOM/trailing blank; content identical"},
  "resolved_findings": ["B1-R1-F01", "B1-R1-F02", "B1-R1-F03"],
  "covered_rows": [
    {"id": "MAC-S6-307", "status": "PASS_UI_POSTDEPLOY_LIVE"},
    {"id": "MAC-AC-16", "status": "PASS_UI"},
    {"id": "MAC-S6-FEED-01", "status": "PASS"},
    {"id": "MAC-S6-FEED-02", "status": "PASS_COMPONENT"},
    {"id": "MAC-S6-FEED-03", "status": "PASS_UI_POSTDEPLOY_LIVE"},
    {"id": "MAC-S15-03", "status": "PASS_UI_POSTDEPLOY_LIVE"},
    {"id": "MAC-S15-04", "status": "PARTIAL_COMPONENT_B3"},
    {"id": "MAC-S0-11", "status": "PARTIAL_B1"},
    {"id": "MAC-S15-15", "status": "PASS_UI_POSTDEPLOY_LIVE"}
  ],
  "tests": {
    "node_targeted": "B1 + asap6 + W2a 141 + W2c 84 + W2b 397 = rc0",
    "node_broad": "candidate 125 files: 122 passed, 3 baseline; base 124: 4 baseline (asap6 fixed)",
    "pytest_mandatory_24": "386 passed, 0 failed",
    "pytest_6files_candidate": "9 failed / 171 passed",
    "pytest_6files_base_with_updated_tests": "26 failed / 154 passed",
    "pytest_6files_delta": "0 candidate-only; 17 base-only (new contract RED); candidate 9 = base 9",
    "e2e_b1": "138 checks, 0 failures (includes 7 cross-scope checks)",
    "w10": "candidate 3 failures = base 3 pre-existing module/catalog; no dossier",
    "w15": "candidate 72 failures, base 73; candidate subset, no dossier/record",
    "mutations": "M1 reset removed -> fail; M2 fifth feed removed -> fail; restore green",
    "red": "updated B1 test fails on r0 95e4c101 (7f) and on base 40fe603f (4 != 5)"
  },
  "limitations": [
    "Playwright/Browser Use: local stand on candidate bytes with synthetic API; not live TMA/production.",
    "Live MAC-S6-307/S15-03 on deployed bytes remain postdeploy; natural 503/empty chat RFL.",
    "w10/w15 remain red on pre-existing non-B1 module/catalog/cog-map/adapt issues.",
    "Visual diff tools/ui_cmv_perf_parity.py not run (non-blocking N09)."
  ]
}
```

## 2. Закрытие findings r1

### B1-R1-F03 - cross-scope stale досье: RESOLVED

- **Код:** `_resetDossierFeedScope()` вызывается в `setActiveChat` сразу после `scopeEpoch++` (web/app.js:14800-14813), то есть при смене чата на любой вкладке; `dossierFeedSeq` - generation снимка; `loadDossierFeed` (22123+) применяет ответ только при совпадении epoch и seq; `finally` снимает busy только у своего поколения (N08). Старый вызов reset из status-ветки удалён, status-ветка только запускает polling.
- **Browser Use (мой независимый repro, real Chrome, candidate bytes):** 1440, `Audit Chat` -> 4 строки `["Аня","Борис","Гость","Участники не определены"]`; fetch задерживает только `dossier_feed` пустого чата на 2.5 s; `#/modules` -> scope `Тихий чат` -> `#/`; сразу после возврата: `rows=[]`, текст «В выбранном чате досье пусто... Данные других чатов не подставляются.», `empty=true`, старых имён нет; через 3.2 s то же; возврат `Audit Chat` -> снова 4 строки.
- **Тест:** обновлённый `tests/js/mod_acl_ux_m4b_feeds_test.js` (7f/7g) зелёный на candidate; на r0 `95e4c101` падает на 7f (`dossierFeed` не очищен), на base `40fe603f` падает на 4 != 5. Мои мутации: убрать reset в `setActiveChat` -> fail на 7f; убрать 5-ю ленту -> fail 4 != 5; restore -> `MOD-ACL-UX-M4B-B1-FEEDS-OK`.
- **E2E:** `tools/ui_mod_acl_m4b_status_e2e.py` - 138 checks, 0 failures; `cross_scope_during.rows=0`, `cross_scope_after.rows=0`, `cross_scope_back_returns_rows` true.

### B1-R1-F01 - 14 Python-тестов: RESOLVED

- Обновлены, не удалены: счётчики тестов в 4 файлах base=candidate - `test_dossier_feed_round1024` 16, `w10` 45, `w15` 15, `round1020` 24. Переименования/замены соответствуют `review-fixes.md`; старые проверки тикера заменены реальными: 5 секций, `dossierPeopleFeed`/person-группировка, отсутствие `.dossier-ticker`/`dossierFeedLoop`/`dossierFeedSpeed`, `role=tablist`, `aria-selected`/`aria-current`, roving tabindex, 3/2/1.
- **Независимый base-прогон** (отдельный probe-worktree `40fe603f` + обновлённые тесты): **26 failed / 154 passed**. **Candidate:** **9 failed / 171 passed**. `Compare-Object`: 0 candidate-only, 17 base-only; candidate-9 - ровно прежние 9 base-падений (catalog 4, live e2e 1, role classes 1, tabs/nav 2, labels 1).
- RED новых assertions на base подтверждает дискриминацию: 5 dossier-static, w10 dossier/order/five-sections/switcher, w15 dossier-row, round1020 reduced-motion/ticker, плюс JS-wrapper failures.
- **asap6:** обновлён на `data-intel-section="dossier"` + `data-experience-windows`; `WAVE2-UX-TABS-OK`, broad baseline 4 -> 3.

### B1-R1-F02 - e2e-инструменты: RESOLVED

- `tools/ui_evol_w10_sections_e2e.py`: `dossier` = `[data-intel-section="dossier"]`; status-order без нижней карточки; `intelSections` ровно 5; mobile `<=767` - 5 кнопок; wide - 5 видимых; `aria-selected`. Мой прогон candidate: **3 failures**, все прежние module/catalog (`#/modules@1280`, `#/modules@390`, scoped-toggle), dossier/switcher-B1 - зелёные. Мой прогон base: те же 3.
- `tools/ui_evol_w15_composition_e2e.py`: selector `.dossier-ticker__item` удалён из `ROW_SEL`, `dossier`/`dossierHere` = пятая секция, record-click/video = `[data-intel-section="dossier"] [data-sfeed-row]`. Мой прогон candidate: **72 failures**, все cog-map/adapt prompt-editor; `fails` не содержит «досье/dossier/тикер/record». Мой прогон base: 73, candidate - подмножество (лишнее base-падение cog-map@390), новых B1-падений нет.
- `tests/js/asap6_wave2_ux_tabs_test.js`: `dossier-ticker-wrap` заменён на пятую секцию; файл зелёный.

## 3. Фактический scope r0->r1

`git diff 95e4c101..b360cd8a --name-status`: product - только `web/app.js`; tests - 6 файлов (`test_dossier_feed_round1024`, `test_webapp_evol_w10_sections`, `test_webapp_evol_w15_composition`, `test_webapp_round1020_ui`, `asap6_wave2_ux_tabs`, `mod_acl_ux_m4b_feeds`); tools - w10/w15/B1 e2e; evidence `m4b/b1/**`. Никаких `plans/features/evol/audit/evidence/w10-sec-*`, backend/API/DDL/flags/prompts.

`git diff 95e4c101..5f8026b2 -- web/app.js`: **+37/-16**; cumulative product (base -> candidate): app.js 271/80, index.html 63/76, css 35/138. Blob SHA `0437f7ec...` совпадает с `tests.json`. `git diff --check 40fe603f..b360cd8a` rc=0; `node --check web/app.js` rc=0; `git diff 5f8026b2..b360cd8a` - docs/evidence only.

**Backend/API/DDL/flags/prompts:** `git diff --name-status 40fe603f..5f8026b2 -- web/api services config database.py migrations handlers prompts` - пусто. Второго API/store нет.

## 4. Выполненные проверки (независимо)

| # | Команда / сценарий | Результат |
|---|---|---|
| 1 | `git diff 95e4c101..b360cd8a --name-status` | только `web/app.js` как продукт; 6 test-файлов; 3 tool-файла; evidence; 0 backend |
| 2 | `git diff 95e4c101..5f8026b2 -- web/app.js` | **+37/-16** |
| 3 | `py -3.12 tools/ui_mod_acl_m4b_status_e2e.py` (temp SHOTS/REPORT) | `{"ok": true, "checks": 138, "failures": []}` |
| 4 | `node tests/js/mod_acl_ux_m4b_feeds_test.js` | `MOD-ACL-UX-M4B-B1-FEEDS-OK`, rc=0 |
| 5 | `node tests/js/asap6_wave2_ux_tabs_test.js` | `WAVE2-UX-TABS-OK`, rc=0 |
| 6 | W2a / W2c / W2b node | 141 / 84 / 397, rc=0 |
| 7 | broad: каждый `tests/js/*_test.js` | candidate **125 файлов, 3 failed**; base **124, 4 failed** (asap6 + те же 3) |
| 8 | mandatory 24-file pytest | **386 passed, 0 failed** |
| 9 | 6-file pytest candidate | **9 failed / 171 passed** |
| 10 | 6-file pytest base `40fe603f` + обновлённые тесты (probe-worktree) | **26 failed / 154 passed**; Compare-Object: 0 candidate-only, 17 base-only |
| 11 | F03 Browser Use repro (real Chrome, 1440, delayed empty-chat response) | during/after: `rows=0`, honest empty, no old names; back to Audit Chat: 4 rows |
| 12 | RED updated B1 test on r0 `95e4c101` | fail at 7f (`dossierFeed` не очищен) |
| 13 | RED updated B1 test on base `40fe603f` | fail 4 != 5 |
| 14 | own mutations (temp candidate bytes): remove reset / remove fifth feed | M1 fail 7f; M2 fail 4 != 5; restore green |
| 15 | w10 e2e candidate / base | 3 / 3 одинаковых module/catalog; no dossier |
| 16 | w15 e2e candidate / base | 72 / 73; candidate subset; no dossier/record |
| 17 | `git diff --check`, `node --check` | rc=0, rc=0 |

**BASE 9 vs CANDIDATE 9:** candidate-падения - ровно прежние 9: `TestEvol027Catalog` (4), `test_live_render_sections_e2e` (1), `test_role_classes_have_no_literal_geometry` (1), `TestNavigationSnapshot` (2), `TestHumanReadableLabels` (1). Новых нет.

## 5. Non-blocking / остаточное

1. **N01 `DOSSIER_LIVE_FEED_ENABLED`** - backend kill-switch остаётся, UI не читает; cleanup отдельной задачей (не blocker).
2. **N04** 5 мобильных вкладок на 390 переносятся в 2 строки (4+1), тач-цели 44 px сохранены; косметика.
3. **N05** окно записи из «Досье» сохраняет заголовок «Новые факты» (переиспользованный компонент); подпись можно уточнить в B2/B3.
4. **N06** при 503 одинаковый error-блок виден в «Фактах» и «Досье» (общий источник); дубля данных нет.
5. **N09** `tools/ui_cmv_perf_parity.py` (visual diff) не запускался; baseline сетки B1 меняется намеренно, решение - release-lane (запустить/waive).
6. **N10 (provenance)** SHA предыдущего review: в задании `6fc1e0ea...` - это sha256 файла на `c23f7a56`; tip `b360cd8a` содержит `50038cfa...` после docs-трима BOM/пустой строки. Содержимое r1 идентично; для биндинга использовать исходный sha или явно записать trim.
7. **N11** `asap6` заменил KEEP-маркер `data-experience` на `data-experience-windows` (оба реальны в Status); покрытие опыта не потеряно, но маркер уже; не blocker.
8. **N12** w15: base имеет 73 падения, candidate 72 (лишнее base-падение cog-map@390); candidate - подмножество, флак/предсуществующее, вне B1.

**Закрытые non-blocking r1:** N02 (комментарий четырёх лент исправлен), N03 (broad 125 подтверждён), N07 (w10-sec не в коммите; worktree чист), N08 (generation/finally).

## 6. Что проверено по строкам

| Строка | Статус r2 | Основание |
|---|---|---|
| MAC-S6-307 | PASS (UI); live postdeploy | 5 секций, «Досье» пятая; e2e 138/0; real Chrome 1440/390 из r1 (index/css не менялись) |
| MAC-AC-16 | PASS (UI) | нет нижней копии/тикара, person-проекция, общий detail/provenance |
| MAC-S6-FEED-01 | PASS | 3+2 / 2+2+1 / 1, no h-scroll; e2e 6 viewport |
| MAC-S6-FEED-02 | PASS (компонент) | тот же SFeed, pause/resume/detail; W2a 141, W2c 84 |
| MAC-S6-FEED-03 | PASS (UI); live postdeploy | тот же dossier_feed + chat_id, пустой чат честный |
| MAC-S15-03 | PASS (UI); live postdeploy | F03: reset на любой смене чата + gen/epoch; Browser Use repro; e2e cross-scope |
| MAC-S15-04 | PARTIAL (B1 component) | touch 44, keyboard, reduced motion; полный resilience - B3 |
| MAC-S0-11 | PARTIAL (B1) | досье у живых лент; последний вызов/воронка - B2 |
| MAC-S15-15 | PASS (UI) | дата по created_at, не event/confirmed; e2e/node |

## 7. Ограничения ревью

- Playwright и Browser Use - локальный стенд на candidate-байтах, синтетические API; не живая TMA/Telegram и не production-данные.
- Live S6-307/S15-03 на deployed bytes остаются postdeploy; натуральный 503/пустой чат - RFL (брифинг §8).
- w10/w15 остаются красными на прежних module/catalog/cog-map/adapt-проблемах; это не B1 и не новые падения. w15 base 73 / candidate 72 - candidate подмножество.
- Visual diff `ui_cmv_perf_parity.py` не запускался (N09).
- w10-инструмент пишет в default evidence path; после моего прогона рабочее дерево восстановлено (`git status` чист, w10-sec не в diff коммита).
- Продуктовый UI (index.html/css) не менялся с r1, поэтому визуальные наблюдения r1 применимы; app.js-изменение проверено e2e/Browser Use/repro.

## 8. Release readiness

- **APPROVED_FOR_RELEASE_PREPARATION**, не deploy и не VERIFIED.
- Следующий шаг: сборка/assembly `2.58.224` на точный SHA, deploy, затем live S6-307 (5 лент, 3+2/2+2+1/1) и S15-03 (пустой/непустой чат) на deployed bytes.
- Натуральный 503/пустой чат - RFL; S15-04 полностью - B3; M6/live TMA - после M4B+M4C.
- F01-F03 закрыты; новых blocking findings нет. Non-blocking: N01, N04-N06, N09-N12.

## 9. Стабильность findings

- `B1-R1-F01` - RESOLVED (14 тестов обновлены; base 26/154 vs candidate 9/171; 0 candidate-only).
- `B1-R1-F02` - RESOLVED (w10 3=3, w15 72 подмножество 73; no dossier/record).
- `B1-R1-F03` - RESOLVED (reset на любой смене чата; gen/epoch; Browser Use repro; RED на r0/base; mutations).
- Ранее открытых других findings нет; новых blocking нет.

