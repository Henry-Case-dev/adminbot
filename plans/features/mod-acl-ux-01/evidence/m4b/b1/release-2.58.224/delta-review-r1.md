# Delta review r1 — release 2.58.224 (MOD-ACL-UX-01 M4B B1)

Роль: независимый Reviewer (subagent). Модель: DeepSeek V4.1 Flash 1017. Дата: 2026-11-20, локальное время 23:40 +12:00.
Кандидат: ветка release/mod-acl-m4b1-2.58.224, tip 275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa (docs/evidence),
content/bump 57e123db7c6c2a34d1fb873fe2cb595878bd2566, product candidate 5f8026b2fb9a1509c09df834b2154d8c3c71d393,
reviewed branch tip b360cd8aa866a7892ede1754eaae23c6ebceb997, база/rollback 40fe603f0aac853af99656bac1934ec5f3d160f9 (2.58.223).
Режим: продукт/тесты/карта/status не редактировались; независимые прогоны — в candidate worktree и disposable base-worktree
40fe603f; мутации — только в disposable probe-worktree (удалён после прогона). Деплой/SSH/live TMA не выполнялись.

~~~json
{
  "review": "delta review release 2.58.224 (MOD-ACL-UX-01 M4B B1)",
  "verdict": "APPROVED_FOR_DEPLOY",
  "candidate": {
    "branch": "release/mod-acl-m4b1-2.58.224",
    "tip": "275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa",
    "content_bump": "57e123db7c6c2a34d1fb873fe2cb595878bd2566",
    "product_candidate": "5f8026b2fb9a1509c09df834b2154d8c3c71d393",
    "reviewed_branch_tip": "b360cd8aa866a7892ede1754eaae23c6ebceb997",
    "base_rollback": "40fe603f0aac853af99656bac1934ec5f3d160f9",
    "base_version": "2.58.223",
    "release_version": "2.58.224",
    "worktree_clean_before_review": true
  },
  "lineage": {
    "merge_commit": null,
    "note": "linear release branch; product candidate 5f8026b2 is an ancestor; assembly documents no merge commit",
    "base_tree": "b49b1c551940984da84057541bda9abbbb2a06c2",
    "product_tree": "f67e1e41709273907d29e9cf4781330947d2d8ed",
    "content_tree": "9b279a6ab0165cc871a4f9e0cc6b74b0603f0432",
    "tip_tree": "e070cf57d74f575d16815a8cf562c94ba9a5f7da",
    "product_equality": "git diff 5f8026b2..b360cd8a -- services handlers api web/api models prompts storage migrations database.py web tests tools config = 0",
    "commits_base_to_tip": [
      "275a1b7 docs(release): 2.58.224 assembly, tests, manifest, rollback, runbook",
      "57e123db chore(release): 2.58.224 - bump APP_VERSION и пинов версии (M4B B1)",
      "b360cd8a docs(evidence): trim trailing blank line in review r1 artifact",
      "c23f7a56 docs(evidence): M4B B1 r1 fixes - F01/F02/F03 results",
      "5f8026b2 fix(mod-acl): scope-keyed dossier state and B1 test/tool contracts (M4B B1 r1)",
      "95e4c101 docs(evidence): trim trailing blank line in B1 RED log",
      "7791985c docs(evidence): M4B B1 candidate tests, RED, mutations, e2e and Browser Use",
      "333b18da feat(mod-acl): five status ribbons with person-centric dossier (M4B B1)"
    ],
    "r0_parent_is_base": "333b18da parent = 40fe603f",
    "product_unchanged_after_reviewed_tip": "git diff b360cd8a..5f8026b2 -- product/tests/tools/config = 0"
  },
  "product_delta": {
    "web/app.js": {"insertions": 271, "deletions": 80, "sha256": "88d3dd2a749d4bb34528051c4b9a625c835cd5d45794e542c83543429d8afa74", "blob": "0437f7ec130f1a944882afa5335bab52b0a94194"},
    "web/index.html": {"insertions": 63, "deletions": 76, "sha256": "b4c71f83d063e89c57bc6f9b9d9989e74ae1fd462a302ae343bdb4e4aa49d4fd", "blob": "efb60bdcbef6d075ca38f8caa32efbe57138f104"},
    "web/static/app.css": {"insertions": 35, "deletions": 138, "sha256": "5f2079e5d4be8bd57f09b98025c8212dd3b8516ec84801547b7e2eef0ff7f5fa", "blob": "300f165959df0d7d3a7dea64d56f5d4efcfcccf2"},
    "config/settings.py": {"insertions": 1, "deletions": 1, "detail": "APP_VERSION 2.58.224 + M4B B1 changelog only"},
    "web_files_changed": ["web/app.js", "web/index.html", "web/static/app.css"],
    "backend_api_ddl_flags_prompts_storage": 0,
    "w3_contract_untouched": "no unavailable/HISTORY_STATES/503 lines in the B1 diff; 5 history 503->unavailable mappings remain"
  },
  "bump": {
    "commit": "57e123db7c6c2a34d1fb873fe2cb595878bd2566",
    "parent": "b360cd8aa866a7892ede1754eaae23c6ebceb997",
    "files": 30,
    "insertions": 31,
    "deletions": 31,
    "bom_files": 23,
    "crlf_files": 1,
    "bom_crlf_mismatches": 0,
    "app_js_line_endings": {"base_bom": false, "tip_bom": false, "base_crlf": 0, "tip_crlf": 0, "base_lf": 45504, "tip_lf": 45695},
    "index_html_line_endings": {"base_bom": false, "tip_bom": false, "base_crlf": 0, "tip_crlf": 0, "base_lf": 19278, "tip_lf": 19265},
    "app_css_line_endings": {"base_bom": false, "tip_bom": false, "base_crlf": 0, "tip_crlf": 0, "base_lf": 9716, "tip_lf": 9613},
    "settings_line_endings": {"base_bom": true, "tip_bom": true, "base_crlf": 3645, "tip_crlf": 3645},
    "bump_touches_web": 0,
    "diff_check_rc": 0,
    "node_check_rc": 0,
    "bump_diff_content": "только 2.58.223->2.58.224 в 24 py + 4 js пинах, settings changelog и registry meta; посторонних правок нет"
  },
  "invariants": {
    "schema_constant": 48,
    "sqlite_user_version": 48,
    "schema_migrations_max": 48,
    "schema_migrations_count": 48,
    "ddl_delta": 0,
    "method": "temp SQLite DatabaseService.initialize() на candidate tip"
  },
  "contract": {
    "five_feeds": ["facts", "beliefs", "paradigms", "traits", "dossier"],
    "five_sections_in_one_widget": true,
    "dossier_is_fifth": true,
    "dossier_person_centric": "4 записи -> 3 участника; identity user_id -> name -> «Участники не определены»; latest по created_at; count; chat label",
    "dossier_date": "created_at, не message_timestamp/last_confirmed_at",
    "grid": "3 колонки >=1280 (3+2), 2 колонки 768-1279 (2+2+1), 1 колонка <=767 + tabs",
    "a11y": "tablist/tab, aria-selected, aria-current=page, roving tabindex, ArrowLeft/Right/Up/Down, Home/End без wrap, модификаторы/composition не перехватываются",
    "touch": "44x44 у .intel-tabs__btn",
    "cross_scope": "_resetDossierFeedScope вызывается в setActiveChat на любой вкладке после scopeEpoch++; dossierFeedSeq (generation) + epoch; old finally не снимает busy нового запроса",
    "empty_503": "выбранный чат: «В выбранном чате досье пусто... Данные других чатов не подставляются»; 503: error visible, не «0 записей»",
    "old_ticker_removed": "exact dossierFeedLoop/dossierFeedSpeed/dossier-ticker/DOSSIER_LIVE_FEED_ENABLED отсутствуют в web/app.js,index.html,app.css",
    "backend_flag_intact": "DOSSIER_LIVE_FEED_ENABLED остаётся в config/settings.py и web/api/routes.py; UI его не читает",
    "no_second_endpoint": "ровно один /api/oversight/dossier_feed?limit=16; backend delta 0",
    "sfeed_core_unchanged": "SFeed/v-sfeed ниже 45264 не затронуты diff (последний hunk 22158)"
  },
  "tests": {
    "mandatory_24files": {"passed": 386, "failed": 0},
    "node_11": {
      "files": 11,
      "failed": 0,
      "markers": ["MOD-ACL-UX-M4B-B1-FEEDS-OK", "ASAP-UI02-RIBBONS-OK", "DOSSIER-FEED-OK", "F11-HEARTBEAT-OK", "SOUL1-W5-PANEL-OK", "JS-UNIT-OK", "EVOL-001-005-OK", "WAVE2-UX-TABS-OK", "W2A 141", "W2C 84", "W2B 397"]
    },
    "pytest_6files_candidate": {"failed": 9, "passed": 171, "nodeids": [
      "tests/test_webapp_evol_w10_sections.py::TestEvol027Catalog::test_no_kpi_row_and_caption_present",
      "tests/test_webapp_evol_w10_sections.py::TestEvol027Catalog::test_single_scoped_toggle_on_card",
      "tests/test_webapp_evol_w10_sections.py::TestEvol027Catalog::test_no_duplicate_master_toggle_in_details",
      "tests/test_webapp_evol_w10_sections.py::TestEvol027Catalog::test_health_is_separate_from_enabled",
      "tests/test_webapp_evol_w10_sections.py::test_live_render_sections_e2e",
      "tests/test_webapp_evol_w15_composition.py::test_role_classes_have_no_literal_geometry",
      "tests/test_webapp_round1020_ui.py::TestNavigationSnapshot::test_tabs_ids_and_order_unchanged",
      "tests/test_webapp_round1020_ui.py::TestNavigationSnapshot::test_navbar_legacy_and_v2",
      "tests/test_webapp_round1020_ui.py::TestHumanReadableLabels::test_examples_from_tz"
    ]},
    "pytest_6files_base_with_base_tests": {"failed": 9, "passed": 171, "same_nodeids": true},
    "pytest_6files_base_with_updated_tests": {"failed": 26, "passed": 154, "candidate_only": 0, "base_only": 17},
    "broad_js": {"files": 125, "passed": 122, "failed": 3, "failing_files": ["tests/js/evol_cog_scene_test.js", "tests/js/round1025_ia_routing_test.js", "tests/js/ur_ui_settings_test.js"]},
    "broad_js_base": {"files": 124, "failed": 4, "failing_files": ["tests/js/evol_cog_scene_test.js", "tests/js/round1025_ia_routing_test.js", "tests/js/ur_ui_settings_test.js", "tests/js/asap6_wave2_ux_tabs_test.js"]},
    "pins_24py": {"passed": 856, "failed": 4, "nodeids": [
      "tests/test_tool_coordinator_round1026.py::TestBounds::test_forbidden_paths_out_of_diff",
      "tests/test_tool_coordinator_round1026.py::TestBounds::test_canon_twelve_tools",
      "tests/test_unified_image_request_round1026.py::TestToolDescriptionU21::test_canon_unchanged",
      "tests/test_unified_image_request_round1026.py::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline"
    ]},
    "pins_24py_base": {"passed": 856, "failed": 4, "same_nodeids": true},
    "js_pins_4": {"passed": 4, "failed": 0},
    "b1_e2e": {"checks": 138, "failures": 0, "status": "M4B-STATUS-E2E-OK", "viewports": ["1920", "1440", "1280", "768", "390", "320"], "cross_scope_during_rows": 0, "cross_scope_after_rows": 0, "cross_scope_back_returns_rows": true, "dossier_503_error": true},
    "w10": {"candidate_failures": 3, "base_failures_same": 3, "failures": ["#/modules@1280", "#/modules@390", "scoped toggle"]},
    "w15": {"full_candidate_failures_my_run": 71, "recorded_assembly": 72, "b1_hits": 0, "note": "все cog-map/adaptive prompt-editor; расхождение 71/72 — pre-existing/flaky N12, не B1; B1 subset evidence 1280/390: dossier 1, analytics 0, record modal true"},
    "schema_smoke": {"target": 48, "user_version": 48, "schema_migrations_max": 48, "count": 48, "ddl": 0}
  },
  "test_updates": {
    "counts_base_equal_candidate": {"test_dossier_feed_round1024": 16, "test_webapp_evol_w10_sections": 45, "test_webapp_evol_w15_composition": 15, "test_webapp_round1020_ui": 24},
    "old_assertions_replaced": "ticker/loop/speed/kill-switch assertions заменены негативными (dead classes/identifiers absent) и новыми person/5-section/tablist assertions; тесты не удалены",
    "renamed_samples": ["test_one_widget_with_four_sections -> test_one_widget_with_five_sections", "TestDossierTicker теперь проверяет отсутствие тикера, а не его наличие", "CSS 4 колонки -> 3+2/2+2+1/1"],
    "discrimination": "base + updated tests 26F/154P vs candidate 9F/171P; 0 candidate-only; 17 base-only — новые тесты действительно краснеют без B1"
  },
  "manifest_dry_run": {
    "artifact": "manifest-dry-run.json",
    "exit_code": 0,
    "version": "2.58.224",
    "deployed_sha": "57e123db7c6c2a34d1fb873fe2cb595878bd2566",
    "previous_sha": "40fe603f0aac853af99656bac1934ec5f3d160f9",
    "previous_version": "2.58.223",
    "rollback": "40fe603f0aac853af99656bac1934ec5f3d160f9",
    "release_branch": "release/mod-acl-m4b1-2.58.224",
    "dirty_tracked": false,
    "production_file_read": false,
    "captured_at": "content tip 57e123db; deploy-time manifest must record the actual checkout 275a1b7",
    "runbook": "health/version/schema/identity/journal/settings/disk + B1 deployed-byte matrix (5 ribbons, 3+2/2+2+1/1, person dossier, detail/provenance, empty/503, cross-scope) + Browser Use desktop/390"
  },
  "evidence": {
    "dir": "plans/features/mod-acl-ux-01/evidence/m4b/b1/release-2.58.224/",
    "files": 20,
    "untracked_product_drift": 0,
    "hashes": {
      "web/app.js": "88d3dd2a749d4bb34528051c4b9a625c835cd5d45794e542c83543429d8afa74",
      "web/index.html": "b4c71f83d063e89c57bc6f9b9d9989e74ae1fd462a302ae343bdb4e4aa49d4fd",
      "web/static/app.css": "5f2079e5d4be8bd57f09b98025c8212dd3b8516ec84801547b7e2eef0ff7f5fa",
      "review-r2.md (untracked)": "9c5005663e58b4e140c5323144ed4ca681ed358c8beb092e367c567e79dd7e34",
      "release e2e-report.json": "81e73b11a9c0486972375a6980408e5840f974865559125e3142d6e600969ebe",
      "tests-2.58.224.json": "fec9d58da08978512f26673062591f1e138e8db37c2fe018cdf3c93e59d6280c",
      "assembly.md": "dfbf1c14b5852b17d5d30718681b2bf338097416c26a39f09cff8ef3cb5537a8",
      "manifest-dry-run.json": "09e1c775728a21203fd7e4ce66caf9e0637038eb35201262b737a35c3ee1f436",
      "postdeploy-runbook-2.58.224.md": "84eceec26ea99aa047366df2c49999c88a5701de46806d03384066697e491e77",
      "rollback.json": "eebc4a39487cc7c3bc1c0515d17506d34d65c6e8cd0a9ddfda8c8958edde4791"
    }
  },
  "prior_findings": {
    "B1-R1-F01": {"status": "RESOLVED", "detail": "14 Python-тестов обновлены; base+updated 26F/154P vs candidate 9F/171P, 0 candidate-only"},
    "B1-R1-F02": {"status": "RESOLVED", "detail": "w10 3=3; w15 candidate subset, no dossier/record; B1 e2e 138/0"},
    "B1-R1-F03": {"status": "RESOLVED", "detail": "reset на любой смене чата + generation/epoch; test 7f/7g; delayed cross-scope e2e 0/0 rows"}
  },
  "independent_counterexample": {
    "green_before_mutation": "B1 node test MOD-ACL-UX-M4B-B1-FEEDS-OK on candidate product bytes",
    "mutations": [
      {"id": "M1", "change": "data-intel-section='dossier' -> 'dossier_removed'", "result": "B1 test rc=1; AssertionError: dossier at mod_acl_ux_m4b_feeds_test.js:42"},
      {"id": "M2", "change": "this._resetDossierFeedScope(); -> void 0;", "result": "B1 test rc=1; test 7f line 487 expected [] actual [{chat_id:-100,name:'A'}] — старые строки переехали"}
    ],
    "restore": "candidate bytes restored; B1 test green again",
    "result": "KILLED; тесты дискриминируют пятый фид и cross-scope reset"
  },
  "findings": {
    "blocking": [],
    "in_scope": [],
    "critical_out_of_scope": [],
    "backlog_only": [
      {"id": "B1-DR1-HYG-01", "detail": "6-file suite запускает w10 tool без --out и пишет tracked plans/features/evol/audit/evidence/w10-sec-*; мой прогон изменил 25 (candidate) / 28 (base) PNG. В коммите 275a1b7 изменений w10-sec нет (git diff 40fe603f..275a1b7 -- plans/features/evol/audit/evidence = 0); worktree восстановлен. Test-hygiene backlog, не candidate regression"},
      {"id": "B1-DR1-W15-01", "detail": "w15 full: 71 fails в моём прогоне vs 72 в assembly; все cog-map/adaptive prompt-editor, 0 dossier/record; pre-existing/flaky N12, не acceptance и не B1"}
    ],
    "non_blocking": [
      {"id": "N01", "detail": "DOSSIER_LIVE_FEED_ENABLED backend flag остаётся; UI больше не читает; cleanup отдельной задачей"},
      {"id": "N04", "detail": "5 мобильных вкладок на 390 переносятся в 2 строки; touch 44 сохранён"},
      {"id": "N05", "detail": "окно записи из «Досье» сохраняет заголовок «Новые факты» (переиспользованный компонент)"},
      {"id": "N06", "detail": "при 503 одинаковый error-блок виден в «Фактах» и «Досье» (общий источник), дубля данных нет"},
      {"id": "N09", "detail": "tools/ui_cmv_perf_parity.py не запускался; baseline сетки B1 меняется намеренно, решение release-lane"},
      {"id": "N10", "detail": "provenance r1: sha на c23f7a56 = 6fc1e0ea, на b360cd8a = 50038cfa после docs-трима; содержимое r1 идентично"},
      {"id": "N11", "detail": "asap6 заменил data-experience на data-experience-windows; оба реальны, покрытие опыта не потеряно"},
      {"id": "N12", "detail": "w15 full base 73 / candidate 72 (мой rerun 71); candidate subset, no dossier/record; pre-existing/flaky"},
      {"id": "B1-DR1-N01", "detail": "review-r2.md untracked (sha 9c500566 совпадает), в release-branch отсутствует; evidence portability, deploy не затрагивает"},
      {"id": "B1-DR1-N02", "detail": "manifest dry-run снят на content tip 57e123db; при деплое обязателен manifest фактического checkout 275a1b7 (runbook §2.4)"},
      {"id": "B1-DR1-N03", "detail": "rollback.json target.content_tree = 'computed at deploy time'; rollback SHA 40fe603f точный, precision note"}
    ]
  },
  "postdeploy_remaining": [
    "Deploy exact authorized checkout 275a1b7; record actual manifest with deployed SHA and served-byte sha256",
    "HTTP /healthz 200; version 2.58.224; schema 48/DDL 0; identity/journal/settings unchanged; disk audit + cleanup --apply (keep=2)",
    "Live B1 matrix: 1440/1920/1280 5 ribbons 3+2; 768 2+2+1; 390/320 one ribbon + 5 tabs (touch 44); person rows/detail/provenance; empty chat; 503 error not zero; cross-scope delayed S15-03",
    "Browser Use real Chrome desktop/390 on deployed bytes: selectors/texts, no horizontal overflow, panel/tab reachable",
    "MAC-S6-307 / MAC-S15-03 on deployed bytes; MAC-S15-04 full resilience remains B3; MAC-S0-11 remains partial B2",
    "N09 visual diff decision (run or explicit waiver) on the intentionally changed grid baseline"
  ],
  "limitations": [
    "No production deploy, SSH, live TMA or production bytes in this review",
    "Playwright/B1 e2e use synthetic API stand, not production data/bytes",
    "Independent Playwright was 1.64.1 (assembly recorded 1.62.0); results reproduced with the same assertions",
    "Browser Use 1440/390 evidence comes from r1/r2 local stand; I did not rerun a live Chrome session",
    "w15 full count variance 71 vs 72 is non-B1; w15 B1 subset evidence 1280/390 was not rerun as a separate probe, but B1 e2e covers dossier/detail at 390/1280",
    "N09 visual diff not run; B1 intentionally changes the grid baseline"
  ]
}
~~~

## 1. Lineage и сборка

| Проверка | Команда/факт | Результат |
|---|---|---|
| tip/branch | git rev-parse HEAD; git branch --show-current | 275a1b7cd..., release/mod-acl-m4b1-2.58.224 |
| base in r0 | git merge-base --is-ancestor 40fe603f 333b18da | rc=0; 333b18da parent = 40fe603f |
| no merge | git show -s 333b18da/5f8026b2/b360cd8a | linear; product candidate ancestor; assembly §1 explicitly no merge |
| product equality | git diff 5f8026b2..b360cd8a -- services handlers api web/api models prompts storage migrations database.py web tests tools config | 0 |
| bump | git diff --shortstat b360cd8a..57e123db | 30 files changed, 31 insertions(+), 31 deletions(-) |
| bump web | git diff --name-only b360cd8a..57e123db -- web | 0 |
| docs tip | git diff --name-status 57e123db..275a1b7 | only release evidence; product/tests/tools/config 0 |
| product delta | git diff --numstat 40fe603f..57e123db -- web config | app.js 271/80; index.html 63/76; app.css 35/138; settings 1/1 |
| W3 intact | B1 diff has no unavailable/HISTORY_STATES/503 lines; 5 history 503->unavailable remain | W3/F-1 не затронут |

## 2. Контракт B1

- Пять лент в ОДНОМ виджете: facts/beliefs/paradigms/traits/dossier; 5 data-intel-section, 5 v-sfeed, 5 tabs; нижняя карточка/тикер удалены (exact dossier-ticker/dossierFeedLoop/dossierFeedSpeed отсутствуют).
- Досье person-centric: 4 записи -> 3 участника; identity user_id -> name -> «Участники не определены»; последняя запись по created_at; count; chat label; дата записи не подменяется event/confirmed.
- Сетка: 3 колонки >=1280 (3+2), 2 колонки 768-1279 (2+2+1), 1 колонка <=767 + tabs; e2e 6 viewport.
- A11y: tablist/tab, aria-selected/current, roving tabindex, стрелки/Home/End без wrap, touch 44.
- Cross-scope F03: reset в setActiveChat на любой вкладке + dossierFeedSeq (generation) + epoch; old finally не снимает busy нового запроса; test 7f/7g, delayed e2e during/after rows=0, back rows>=3.
- Backend flag DOSSIER_LIVE_FEED_ENABLED остаётся в config/settings.py и web/api/routes.py; UI не читает; второго endpoint/store/DDL нет.

## 3. Тесты (независимый прогон)

- Mandatory 24 files: 386 passed, 0 failed.
- 11 JS: B1/asap6/asap_ui02/dossier_feed/f11/soul1/js-unit/evol001_005/W2a 141/W2c 84/W2b 397 — все rc=0.
- 6-file Python contract candidate: 9F/171P; base 40fe603f with base tests: 9F/171P same nodeids; base + updated tests: 26F/154P; 0 candidate-only, 17 base-only. Это воспроизводит evidence и доказывает, что тесты не ослаблены.
- Broad JS candidate: 125 files, 122 passed, 3 failed (evol_cog_scene, round1025_ia_routing, ur_ui_settings); base: 124 files, 4 failed (+asap6). Same baseline.
- Pins 24 py: 856 passed/4 failed same 4 nodeids; base 856/4 same; 4 JS pins rc=0.
- B1 e2e: 138 checks, 0 failures; six viewports; cross-scope during/after rows=0, back returns rows; dossier 503 error visible.
- w10 candidate 3 failures (pre-existing module/catalog); base with base tool same 3; base with updated tool also B1 RED (fifth ribbon/tabs), showing tool discrimination.
- w15 full candidate: 71 failures in my run vs 72 recorded (all cog-map/adaptive prompt-editor; 0 dossier/record; non-B1 N12). w15 B1 subset evidence 1280/390: dossier 1, analytics 0, record modal true.
- Schema smoke: constant 48, user_version 48, max/count 48, DDL 0.

## 4. Обновления тестов

- Counts base == candidate: dossier 16, w10 45, w15 15, round1020 24 — ни один тест не удалён.
- Старые ticker/loop/speed/kill-switch assertions заменены негативными (dead classes/identifiers absent) и новыми person/5-section/tablist assertions; sample rename: test_one_widget_with_four_sections -> test_one_widget_with_five_sections.
- base+updated 26F/154P vs candidate 9F/171P: 17 base-only RED доказывают дискриминацию, а не ослабление.

## 5. Контрпример/мутации

- M1: data-intel-section="dossier" -> "dossier_removed": B1 test rc=1, AssertionError: dossier (line 42) — пятый фид обязателен.
- M2: this._resetDossierFeedScope(); -> void 0;: B1 test rc=1 at line 487 expected [] actual [{chat_id:-100,name:'A'}] — cross-scope reset обязателен.
- Candidate bytes restored; B1 test green again. (Base worktree disposable; product candidate not touched.)

## 6. Manifest/rollback/runbook

- manifest-dry-run: version 2.58.224, deployed_sha 57e123db, previous 40fe603f/2.58.223, rollback 40fe603f, branch release/mod-acl-m4b1-2.58.224, dirty_tracked=false, exit 0.
- Runbook: health/version/schema/identity/journal/settings/disk + B1 deployed-byte matrix (5 ribbons, grid, person dossier, detail/provenance, empty/503, cross-scope) + Browser Use desktop/390; explicit deploy-time actual manifest.
- Rollback: 40fe603f/2.58.223, schema 48/DDL 0, no data/settings action; content_tree computed at deploy time (precision note, SHA exact).

## 7. Evidence/ограничения

- Evidence dir: 20 files; product/tests unchanged; untracked product drift 0; review-r2.md untracked but sha 9c500566 matches.
- w10-sec in commit: git diff 40fe603f..275a1b7 -- plans/features/evol/audit/evidence = 0 (no dirty screenshots in commit). Running the 6-file suite does write default w10-sec PNGs; my worktrees were restored; test-hygiene backlog.
- No production/SSH/live TMA; Playwright 1.64.1 vs assembly 1.62.0; Browser Use evidence reused from r1/r2 local stand; w15 full count variance non-B1; N09 visual diff not run.

## 8. Вердикт

**APPROVED_FOR_DEPLOY.** Точный кандидат 275a1b7 (content 57e123db, product 5f8026b2, база 40fe603f/2.58.223) собран корректно:
продуктовая дельта ровно 3 web-файла + settings version/changelog, backend/API/DDL/flags/prompts/storage 0, bump 30/31/31
с сохранёнными BOM/CRLF, schema 48/DDL 0. B1-контракт выполнен: 5 лент, person-centric досье, 3+2/2+2+1/1,
touch/keyboard/aria, cross-scope reset/generation; старый тикер/loop/UI-gate удалён, backend flag цел.
Обязательные наборы зелёные; 9 contract/3 broad/4 pin baseline воспроизведены на базе точными nodeids/файлами;
base+updated 26F/154P доказывает дискриминацию тестов; B1 e2e 138/0; мутации пятого фида и reset убиты.
Блокирующих findings нет. N01/N04/N05/N06/N09/N10/N11/N12 — non-blocking; w10-sec test hygiene и w15 variance — backlog.
MAC-S6-307/S15-03 остаются postdeploy; S15-04 — B3, S0-11 — B2; deploy-time manifest обязан записать 275a1b7.
