# Delta review r1 — release 2.58.223 (W3/F-1: 503 unavailable vs disabled off)

Роль: независимый Reviewer (subagent). Модель: DeepSeek V4.1 Flash 1017. Дата: 2026-11-20, локальное время 19:02 +12:00.
Кандидат: ветка release/mod-acl-w3-503-2.58.223, tip 40fe603f0aac853af99656bac1934ec5f3d160f9 (docs-only evidence),
content/bump 9138f2ee821aceb897cd69d3a768d5969852751c, merge 6057bd5bbc791c78ae8102c3d143ea4de1c7a186 (--no-ff afe9beb24),
база/rollback 26b8880c64283457434fdbec58f65e0dd3eafd25 (2.58.222).
Режим: продукт/тесты/карта/status не редактировались; независимые прогоны — в candidate worktree и отдельном disposable
base-worktree; мутация выполнялась только в disposable probe-worktree (удалён после прогона). Деплой/SSH/live TMA не выполнялись.

~~~json
{
  "review": "delta review release 2.58.223 (W3/F-1 MAC-S10-16)",
  "verdict": "APPROVED_FOR_DEPLOY",
  "candidate": {
    "branch": "release/mod-acl-w3-503-2.58.223",
    "tip": "40fe603f0aac853af99656bac1934ec5f3d160f9",
    "content_bump": "9138f2ee821aceb897cd69d3a768d5969852751c",
    "merge": "6057bd5bbc791c78ae8102c3d143ea4de1c7a186",
    "merge_parents": ["26b8880c64283457434fdbec58f65e0dd3eafd25", "afe9beb2478fb19f435319cb07e0aa3264b2bb87"],
    "base_rollback": "26b8880c64283457434fdbec58f65e0dd3eafd25",
    "base_version": "2.58.222",
    "worktree_clean_before_review": true,
    "product_commit": "0a8571acc9f3bfff3fcf5f6f8ce8b53a0c2ff8c8"
  },
  "lineage": {
    "merge_tree_equals_fix_tree": true,
    "merge_tree": "7f2813f1d1119584d4ccc5f4889535a2438bf669",
    "content_tree": "0c4a41d5c2658f98f383bb41f6e62a42d6f89d63",
    "tip_tree": "b49b1c551940984da84057541bda9abbbb2a06c2",
    "commits_base_to_tip": [
      "40fe603f0 docs(release): 2.58.223 assembly, tests, manifest, rollback, runbook",
      "9138f2ee8 chore(release): 2.58.223 - bump APP_VERSION и пинов версии (W3/F-1)",
      "6057bd5bb merge: approved W3-503 fix afe9beb24 into 2.58.223",
      "afe9beb24 docs(evidence): label candidate hashes as checkout/deployed bytes (W3-F1-R1-EVID-01)",
      "8ebaf5f69 docs(evidence): fix W3/F-1 candidate blob hashes (W3-F1-R1-EVID-01)",
      "35c832996 docs(evidence): correct W3/F-1 diff counts and candidate blob hashes",
      "0a8571acc fix(mod-acl): separate 503 unavailable from disabled in history (MAC-S10-16/F-1)"
    ],
    "candidate_to_product_diff_web_tests_tools": 0,
    "docs_only_tip_diff": "9138f2ee..40fe603f: 17 added evidence files, 0 product/test/tool changes"
  },
  "product_delta": {
    "web/app.js": {"insertions": 16, "deletions": 7, "sha256": "108f440f245a46d0a8dee0e4fc58947d47a563c5769af55fa027744bef5f32ea"},
    "web/index.html": {"insertions": 14, "deletions": 3, "sha256": "c3ceb1b5f619ee25c8a19eea0a1ccf2d28534e956a79bc6058836d5a9b610418"},
    "web_files_changed": ["web/app.js", "web/index.html"],
    "config_settings": "APP_VERSION 2.58.223 + W3/F-1 changelog only",
    "backend_api_ddl_flags_prompts_storage": 0
  },
  "bump": {
    "files": 30,
    "insertions": 31,
    "deletions": 31,
    "bom_files": 23,
    "crlf_files": 1,
    "bom_crlf_mismatches": 0,
    "app_js_line_endings": {"base_bom": false, "tip_bom": false, "base_crlf": 0, "tip_crlf": 0, "base_lf": 45495, "tip_lf": 45504},
    "index_html_line_endings": {"base_bom": false, "tip_bom": false, "base_crlf": 0, "tip_crlf": 0, "base_lf": 19267, "tip_lf": 19278},
    "settings_line_endings": {"base_bom": true, "tip_bom": true, "base_crlf": 3645, "tip_crlf": 3645},
    "diff_check_rc": 0,
    "node_check_rc": 0,
    "bump_diff_content": "только 2.58.222->2.58.223 в 24 py + 4 js пинах, settings changelog и registry meta; посторонних правок нет"
  },
  "invariants": {
    "schema_constant": 48,
    "sqlite_user_version": 48,
    "schema_migrations_max": 48,
    "schema_migrations_count": 48,
    "ddl_delta": 0,
    "method": "temp SQLite DatabaseService.initialize() на candidate tip"
  },
  "tests": {
    "node_history": {"checks": 397, "failed": 0},
    "node_mod_acl_7": {"files": 7, "counts": [235, 141, 397, 84, 207, 64, 75], "failed": 0},
    "pytest_5files": {"passed": 83, "failed": 0},
    "pytest_mandatory_24files": {"passed": 386, "failed": 0},
    "pytest_pins_24py": {"passed": 856, "failed": 4, "nodeids": [
      "tests/test_tool_coordinator_round1026.py::TestBounds::test_forbidden_paths_out_of_diff",
      "tests/test_tool_coordinator_round1026.py::TestBounds::test_canon_twelve_tools",
      "tests/test_unified_image_request_round1026.py::TestToolDescriptionU21::test_canon_unchanged",
      "tests/test_unified_image_request_round1026.py::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline"
    ]},
    "js_version_pins_4": {"passed": 4, "failed": 0},
    "broad_js": {"files": 124, "passed": 120, "failed": 4, "failing_files": [
      "tests/js/asap6_wave2_ux_tabs_test.js",
      "tests/js/evol_cog_scene_test.js",
      "tests/js/round1025_ia_routing_test.js",
      "tests/js/ur_ui_settings_test.js"
    ]},
    "base_reproduction_26b8880c": {
      "pytest_pins_24py": {"passed": 856, "failed": 4, "same_nodeids": true},
      "broad_js_4files": {"failed": 4, "same_files": true},
      "note": "4/4 pytest failures и 4/4 broad-JS файлов воспроизведены на базе точными nodeids/файлами, не приняты на слово"
    },
    "m4a_catalog_e2e": {
      "failures": 0,
      "status": "M4A-CATALOG-E2E OK",
      "matrix": {
        "empty": "empty | Записей пока нет.",
        "denied": "denied | Журнал недоступен: нет доступа (403).",
        "unavailable": "unavailable | Журнал временно недоступен (503). Повторите попытку.",
        "off": "off | Журнал недоступен: функция выключена.",
        "stale": "stale(409-banner) | data-workspace-conflict | Настройка изменилась в другом окне"
      },
      "deep_link_503": {"hash": "#/modules/sleep/history", "panel": true, "panelState": "unavailable", "text": "История временно недоступна (503). Повторите попытку."}
    }
  },
  "independent_counterexample": {
    "static_checks": [
      "5 history-загрузчиков (dream, nostalgia, temporal, lessons, moduleRuns x2) маппят HTTP 503 -> unavailable; ни одного 503 -> off не осталось",
      "off выставляется только из parsed.off (available:false/enabled:false) на 200-пути",
      "_maybeExitHistory уводит только empty/denied/off; unavailable остаётся на deep link",
      "off-тексты (Обзор и История) не содержат 503; unavailable-тексты содержат 503 и не содержат 'выключена'",
      "403 -> denied, empty -> empty, stale -> существующий 409-баннер [data-workspace-conflict]"
    ],
    "mutation": {
      "probe": "disposable worktree 26b8880c + candidate web/app.js + web/index.html + candidate e2e tool (hashes 108f/c3ce совпали)",
      "pre_mutation_e2e": "failures=0",
      "mutation_applied": "5 x (e.status === 503) st = 'unavailable' -> st = 'off'",
      "post_mutation_e2e": "M4A-CATALOG-E2E FAIL | failures=18 | rc=1",
      "representative_failures": [
        "W2b 503: state 'off', text 'Журнал недоступен: функция выключена.'",
        "W2b 503: deep link увёл с журнала (#/modules/sleep, panel=False)",
        "MAC-S10-16: состояния причин ['empty','denied','off','off']",
        "MAC-S10-16: 503 без честной причины"
      ],
      "result": "KILLED; мутация дискриминируется, не тавтологична"
    }
  },
  "manifest_dry_run": {
    "artifact": "manifest-dry-run.json",
    "exit_code": 0,
    "version": "2.58.223",
    "deployed_sha": "9138f2ee821aceb897cd69d3a768d5969852751c",
    "previous_sha": "26b8880c64283457434fdbec58f65e0dd3eafd25",
    "previous_version": "2.58.222",
    "rollback": "26b8880c64283457434fdbec58f65e0dd3eafd25",
    "release_branch": "release/mod-acl-w3-503-2.58.223",
    "dirty_tracked": false,
    "production_file_read": false,
    "captured_at": "content tip 9138f2ee; deploy-time manifest must record the actual checkout SHA",
    "runbook": "health/version/schema/identity/journal/settings/disk + W3 live matrix 0/403/503/409/disabled + deep-link 503 + Browser Use desktop/390"
  },
  "evidence": {
    "dir": "plans/features/mod-acl-ux-01/evidence/m4a/w3-503-fix/release-2.58.223/",
    "files": 17,
    "untracked_product_drift": 0,
    "hashes": {
      "web/app.js": "108f440f245a46d0a8dee0e4fc58947d47a563c5769af55fa027744bef5f32ea",
      "web/index.html": "c3ceb1b5f619ee25c8a19eea0a1ccf2d28534e956a79bc6058836d5a9b610418",
      "review-r1-hash-addendum.md (master)": "7e7751f1134cd93fbc1a2f88b563ca56efc2a326b84ba069cdb9a92262ef278d",
      "test-output/m4a-e2e-report.json": "8da4b5164dc547eb047f3b8cedc36d1e456ed33d27a8227bf0a82a68528c211b",
      "tests-2.58.223.json": "04b7354d4737dbca6cf4e88818289871d704cc95aa300d416777a80bb761a846",
      "review-r1.md (master)": "7168897934fb400cc6dd3eb7eead17ebacdb1385ecc6dbc9eadb3240cd02619"
    }
  },
  "prior_findings": {
    "W3-F1-R1-EVID-01": {"status": "RESOLVED", "resolution": "addendum 7e7751f1 подтверждает 108f/c3ce по worktree и блобам 0a8571acc/afe9beb24; product не изменён"},
    "W3-F1-R1-EVID-01-N01": {"status": "REMAINS_NON_BLOCKING", "detail": "implementation.md line 46 помечает байты '(CRLF)'; фактически LF (0 CRLF). Значения верны; правка не применена к кандидату"}
  },
  "findings": {
    "blocking": [],
    "in_scope": [],
    "critical_out_of_scope": [],
    "backlog_only": [
      {"id": "W3-F1-R1-N03", "detail": "Обзор: ветка '!isGlobalAdmin && historyNeedsOwner' использует data-overview-history-state='off' для owner-only текста (pre-existing W2b B2). Текст честный, 503/disabled не смешиваются; отдельная правка не входит в этот фикс"},
      {"id": "W3-F1-R1-N04", "detail": "Историческая поверхность не имеет состояния stale; для матрицы использован существующий 409 workspace-баннер (задокументировано в implementation.md §6.2). BACKLOG_ONLY, не этот контракт"}
    ],
    "non_blocking": [
      {"id": "W3-F1-DR1-N01", "detail": "Addendum path в assembly.md отсутствует в release-branch, но закоммичен в master (1f6b8544d), sha256 7e7751f1 совпадает; deploy не затрагивает"},
      {"id": "W3-F1-DR1-N02", "detail": "Manifest dry-run снят на content tip 9138f2ee, а не на evidence tip 40fe603f; при деплое обязателен manifest фактического checkout SHA (runbook §2.4)"},
      {"id": "W3-F1-DR1-N03", "detail": "Browser Use на deployed-byte matrix до деплоя не выполнялся; это postdeploy-условие MAC-S10-16, не выдуманный VERIFIED"}
    ]
  },
  "postdeploy_remaining": [
    "Deploy exact authorized SHA; record actual checkout/deployed SHA + served-byte sha256 in the real manifest",
    "HTTP /healthz 200; version 2.58.223; schema 48/DDL 0; identity/journal/settings unchanged; disk audit + cleanup --apply (keep=2)",
    "Live deployed-byte matrix: empty/403/503/409/disabled; 503 deep link stays on panel with unavailable + retry; disabled text without 503",
    "Real non-editor 403 (MAC-S2-84) with a real authenticated session; no fabricated initData",
    "Browser Use desktop/390 on deployed bytes: selectors/texts, no horizontal overflow, panel/retry reachable",
    "Only after the above bind MAC-S10-16 VERIFIED; this assembly remains REVIEW"
  ],
  "limitations": [
    "No production deploy, SSH, live TMA or production bytes in this review",
    "E2E uses the synthetic Playwright API stub, not production data/bytes",
    "Independent Playwright was 1.64.1 (assembly recorded 1.62.0); results reproduced with the same assertions",
    "No Browser Use on deployed bytes yet; assigned to postdeploy runbook",
    "F-2/F-3 (verbatim 7.3 copy, 404 screen) remain out of the W3/F-1 corrective scope"
  ]
}
~~~

## 1. Lineage и сборка

| Проверка | Команда/факт | Результат |
|---|---|---|
| tip/branch | git rev-parse HEAD, git branch --show-current | 40fe603f0..., release/mod-acl-w3-503-2.58.223 |
| merge tree | git rev-parse 6057bd5b^{tree} afe9beb24^{tree} | оба 7f2813f1d..., merge не изменил дерево фикса |
| продукт base->merge | git diff --numstat 26b8880c..6057bd5b -- web config | app.js 16/7, index.html 14/3; config не тронут merge |
| bump | git diff --shortstat 6057bd5b..9138f2ee | 30 files changed, 31 insertions(+), 31 deletions(-) |
| docs-only tip | git diff --name-status 9138f2ee..40fe603f | 17 added evidence files, product/test/tool 0 |
| backend/API/DDL | git diff --name-only 26b8880c..40fe603f -- handlers services api web/api models prompts storage migrations database.py | 0 |
| config | git diff --name-only 26b8880c..40fe603f -- config | только config/settings.py (APP_VERSION/changelog) |
| candidate->product | git diff 0a8571acc..afe9beb24 -- web tests tools | 0 |
| checks | git diff --check 26b8880c..40fe603f; node --check web/app.js | rc=0 / rc=0 |

## 2. Тесты (независимый прогон)

- Node history: 397 проверок, rc=0.
- 7 mod-acl node: 235 / 141 / 397 / 84 / 207 / 64 / 75, все rc=0.
- Pytest 5 файлов: 83 passed, 0 failed.
- Mandatory 24 файла (точный набор из 2.58.210 evidence): 386 passed, 0 failed.
- Version pins 24 py: 856 passed, 4 failed; nodeids совпадают с evidence.
- 4 JS pins: rc=0.
- Broad JS: 124 файла, 120 passed, 4 failed; файлы совпадают с evidence.
- База 26b8880c (disposable worktree): те же 856/4 и те же 4 nodeids; те же 4 broad-JS файла падают. Pre-existing подтверждено воспроизведением, не декларацией.
- M4A catalog e2e: M4A-CATALOG-E2E OK | failures=0; matrix empty/denied/unavailable/off/stale различны; deep link 503 -> panelState=unavailable.

## 3. Контрпример и мутация

- Статически: все 5 history-загрузчиков (dream, nostalgia, temporal, lessons, moduleRuns для summary/random) на HTTP 503 дают unavailable; off — только из parsed.off (200 available:false/enabled:false). Ни одного 503 -> off не осталось.
- _maybeExitHistory срабатывает только на empty/denied/off; unavailable deep link не уводит.
- В index.html обе поверхности имеют отдельные ветки unavailable/off; off-тексты без 503, unavailable-тексты с 503 и без «выключена».
- Мутация в disposable worktree: 5 замен st='unavailable' -> st='off'. Pre-mutation e2e failures=0; post-mutation 18 failures, rc=1 (state off, deep link ушёл, matrix [empty,denied,off,off], «503 без честной причины»). Мутация убита.

## 4. Manifest/rollback/runbook

manifest-dry-run.json: version 2.58.223, deployed_sha 9138f2ee, previous 26b8880c/2.58.222, release_branch release/mod-acl-w3-503-2.58.223, dirty_tracked=false, exit 0.
rollback.json: target base/rollback 26b8880c, 2.58.222, schema 48/DDL 0, no migration/data/settings action, команды и проверки присутствуют.
Runbook: health/version/schema/identity/journal/settings/disk + W3 live matrix 0/403/503/409/disabled + deep-link 503 + Browser Use desktop/390. Manifest снят на content tip; при деплое должен быть записан фактический checkout SHA — это штатное требование runbook §2.4.

## 5. Evidence и хеши

Каталог release-2.58.223/: 17 файлов, продукт/тесты не изменены, untracked product drift 0. Совпали:
web/app.js 108f440f..., web/index.html c3ceb1b5..., addendum 7e7751f1..., e2e report 8da4b516...,
review-r1.md 71688979... (master). Старые CRLF-артефакты 6d30c659/77467507 в implementation отсутствуют.

## 6. Вердикт

APPROVED_FOR_DEPLOY. Точный кандидат 40fe603f (content 9138f2ee, merge 6057bd5b, база 26b8880c) собран корректно:
merge tree равен фиксу, продуктовая дельта ровно web/app.js +16/-7 и web/index.html +14/-3 + settings version/changelog,
backend/API/DDL/флаги/промпты/storage 0, bump 30/31/31 с сохранёнными BOM/CRLF, schema 48/DDL 0.
Обязательные наборы зелёные; 4 pytest и 4 broad-JS падения воспроизведены на базе точными nodeids/файлами.
E2E различает empty/403/503/409/disabled, deep link 503 остаётся на панели; мутация 503->off убита 18 failures.
Блокирующих findings нет. F-2/F-3, CRLF-пометка и stale-backlog — non-blocking/BACKLOG. MAC-S10-16 остаётся
postdeploy: deployed-byte matrix, реальный non-editor 403, Browser Use desktop/390 и обязательные health/schema/identity/
journal/settings/disk проверки; только после них — VERIFIED.
