# Release 2.58.239 RC - независимое delta review r1

- Роль: **Reviewer** (independent subagent; read-only: продукт/тесты/карты не правились, только этот артефакт).
- Время: **2026-11-24 18:02 +12:00**.
- Кандидат: release/unified-reply-ur-c-2.58.239; base/rollback b81ec52aa (2.58.238), functional a2624fe4f, **RC 6123a1469**, evidence tip 8bccc274 (docs-only). Локальный HEAD = origin/HEAD = 8bccc274; worktree clean; push без force.
- Режим: без deploy/SSH/prod/LLM; live production UI не проверялся.

JSON verdict:

    {
      "review": "Release 2.58.239 RC delta review r1",
      "verdict": "APPROVED",
      "verdict_scope": "version bump/pins, merge-proof и release assembly; НЕ deploy/release approval",
      "reviewed_base": "b81ec52aa4834896c8e901269e69058612ae81bf",
      "reviewed_functional": "a2624fe4f0dbd0fed8fafffd77593e7c671037a2",
      "reviewed_rc": "6123a1469bbfe1019d0a1ecdb65c383988444655",
      "evidence_tip": "8bccc27414d95551d908fa423bcb5aca43b0cf04",
      "branch": "release/unified-reply-ur-c-2.58.239",
      "version": "2.58.239",
      "deployed": false,
      "deploy_ready": false,
      "blockers": [],
      "predeploy_conditions": [
        "PM rebind 66 UR-C строк + map candidate_commit на actual RC (сейчас map candidate 5d8c8598)",
        "requirements_gate review --slice UR-C --candidate 6123a1469 -> errors=0 (сейчас 67, все binding-only)",
        "requirements_gate deploy -> 0; predeploy approval",
        "deploy ТОЛЬКО exact RC 6123a1469, не evidence tip 8bccc274; postdeploy identity/NRestarts/health/version",
        "DML/DDL нет; rollback code-only на b81ec52aa; env kill-switch DIRECT_RESERVE_MODEL_AWARE_ENABLED=0"
      ],
      "gate_result": {
        "plan": "inventory=206 manual=139 scoped=0 errors=0 (exit 0)",
        "review_UR-C": "scoped=66 errors=67 (1 candidate mismatch + 28 PENDING + 21 no-evidence shown + 17 more binding-only) - ожидаемо до PM rebind",
        "deploy": "not run (нет deployed SHA)",
        "release": "not run (нет deployed SHA)"
      },
      "checks": {
        "version_only_delta": "32 files, 35+/35-, 35 changed-line pairs; 0 changed lines без version-токена; файловый набор совпадает с bump 2.58.238 (7a36f4fc8)",
        "merge_proof": "ancestry exit 0; 52 commits; 90 files = 56 M + 34 A, 0 D; 2 merge commits только UR-линии; revert/rollback коммитов нет",
        "owner_planning": "plans/current_task.md + plans/owner_inputs byte-identical; requirements-map/progress_scope/workflow_state/.deploy вне diff",
        "qrng_scope": "QRNG только evidence + tests/js; services/*random|qrng|ibm|p5b отсутствуют",
        "version_pins": "APP_VERSION=2.58.239 import; default direct reserve ON, env=0 -> OFF; pin sha256 param_catalog = 6cd4d48b...",
        "tests_856": "24 Python version-pin files: 856 passed, 4 failed (те же 4 base-identical node IDs)",
        "tests_ur": "test_ur_turn_engine 19 passed; UR-A/UR-C combined 122 passed",
        "tests_qrng": "node unified_ui21/qrng_ui_state/qrng_ui07/qrng_p4/round1037: 5x OK; pytest random+qrng 228 passed; test_webapp_js_unit 48 passed",
        "schema_static": "services/database.py, pg_db.py, chat_lore_store.py без diff; latest SQLite step v48; PG DDL 0; SQL/миграций в diff нет",
        "static": "git diff --check = 0; py_compile 32 Python files + 12 product = 0",
        "manifest_dryrun": "release_manifest.py --dry-run exit 0; version=2.58.239, previous=2.58.238, dirty=false (на RC SHA указывает assembly; на evidence tip HEAD другой - см. condition)"
      },
      "ui_evidence_reuse": {
        "ui21": "review 9076cf085 APPROVED_WITH_PARTIAL_ROWS (tip 8cf500325, product aec594fa7); Playwright+Browser Use 1440/1280/390/320",
        "qrng_ui06": "review 196447979 APPROVED (product fe2383644/b52c4cec9); Playwright 1440/390/320 + Browser Use на 320/390",
        "qrng_ui07": "review 3cd6270f3 APPROVED (product 8097c0b9e); Playwright+Browser Use 1440/1280/390/320",
        "cluster_c": "review b80d7d961 APPROVED (functional a2624fe4f); Playwright 1440/1280/390/320 + Browser Use 1440/390",
        "applicability": "git diff a2624fe4f..6123a1469 -- web/ services/ пуст; QRNG-строки web не менялись после 26aadf208; визуальные проверки применены к byte-identical web",
        "limitation": "stubbed DTO/static server, не live TMA/device/prod"
      },
      "nonblocking": [
        {"id": "REL239-NB-01", "severity": "P3", "class": "PM_HYGIENE", "title": "Stale pending_reason UR-RES-03/UR-23.6 в map", "detail": "UR-RES-03 говорит 'direct_* файлов нет в diff' (они есть), UR-23.6 - 'ContextSelection не подключён' (подключён в UR-C-2b). PM должен заменить reason при rebind, а не только status."},
        {"id": "REL239-NB-02", "severity": "P3", "class": "EVIDENCE_PACKAGING", "title": "Review-артефакты UI-21/QRNG/UR-C-final-C только в master", "detail": "b80d7d961, 9076cf085, 196447979, 3cd6270f3 - на master, не в release tree; reviewed product SHAs являются предками RC. Указать review commit SHA в evidence PM rebind."},
        {"id": "REL239-NB-03", "severity": "P3", "class": "PRE_EXISTING", "title": "4 падения version-pin wave base-identical", "detail": "test_tool_coordinator::test_forbidden_paths_out_of_diff / test_canon_twelve_tools и test_unified_image_request::test_canon_unchanged / test_forbidden_paths_out_of_diff_vs_baseline вызваны старым baseline pre-round1026-a1 (9762 файла дрейфа; offenders web/* не из candidate) и tool_schemas=18 при ожидании 17/16; test-файлы и tool_schemas byte-identical base->functional, candidate не маскирует новые пути (web diff только allowlisted app.js/index.html, db/ нет)."},
        {"id": "REL239-NB-04", "severity": "P3", "class": "COSMETIC_PREEXISTING", "title": "4 JS-пина сохраняют старый текст 'APP_VERSION 2.58.34'", "detail": "Меняется только regex-версия; текст сообщения - исторический, продукт не затронут."},
        {"id": "REL239-NB-05", "severity": "P3", "class": "DEPLOY_PROCEDURE", "title": "Evidence tip != RC", "detail": "8bccc274 - docs-only после RC; deploy exact 6123a1469 и проверить git rev-parse HEAD / identity, не тянуть branch tip."},
        {"id": "REL239-NB-06", "severity": "P3", "class": "BACKLOG", "title": "Residual prior reviews", "detail": "URC-C-R1-NB-01 (tiny window reserve>window, conformant formula), RFL-UI21-1..6, RFL-UI06/07 - уже backlog; acceptance не блокируют."}
      ],
      "recommended_next": "Orchestrator: persist этот verdict; PM rebind 66 UR-C строк и map candidate на 6123a1469 с review CA/b80d7d961 + evidence 8bccc274; затем review gate 0, deploy gate 0, predeploy approval; deploy exact 6123a1469 с backup keep=2 и postdeploy health/identity/version/NRestarts/effective flag."
    }

## 1. Version-only delta (проверено независимо)

git diff a2624fe4f..6123a1469:

    32 files changed, 35 insertions(+), 35 deletions(-)
    categories: settings 1, generated meta 1, tests/js 4, tests/*.py 24, tools 2

- Нормализация каждой из 35 пар строк (замена 2.58.238/2.58.239) даёт **0**
  содержательных пар; все 35 строк несут version-токен. Отдельно
  config/settings.py меняет только строку APP_VERSION (длинный release-
  комментарий - исторический, кода не касается).
- Набор 32 файлов **точно совпадает** с bump-коммитом 2.58.238
  (7a36f4fc8: те же 32 файла, 35/35), т.е. паттерн пинов сохранён.
- APP_VERSION импортируется как 2.58.239; git grep 2.58.238 вне plans
  находит только historical Prior 2.58.238 внутри комментария APP_VERSION.
- Pin PARAM_CATALOG_SHA256_FOLLOWUP = факт sha256(services/param_catalog.py)
  = 6cd4d48b9c2d047c82435f31dbfa590ad93334eed9ee201887477bbb5afca0ad.
- Поведение/схема: git diff a2624fe4f..6123a1469 -- web/ services/ пуст;
  schema-файлы не менялись; новых флагов/полей/DDL нет.

## 2. Merge-proof (проверено независимо)

- git merge-base --is-ancestor b81ec52aa 6123a1469 = 0; 52 коммита.
- git diff --name-status = 56 M + 34 A, **0 D**; 90 файлов.
- Merge-коммиты ровно 2 (61d54788f, b054b8d35), оба внутри UR-линии;
  revert/rollback-коммитов и сообщений нет.
- QRNG: только 2 evidence + 3 tests/js; services/*random*|qrng|ibm|p5b
  отсутствуют. QRNG backend/API/DB/P5B не входит.
- plans/current_task.md + plans/owner_inputs byte-identical
  (git diff --quiet exit 0); requirements-map.json, progress_scope.json,
  workflow_state.md, .deploy/release.json вне diff.
- Все reviewed product tips являются предками RC: UI-21 aec594fa7,
  QRNG UI-06 fe2383644/b52c4cec9, UI-07 8097c0b9e, UR-C final C
  a2624fe4f, UR-10/11a/11b/12/13/23/2a/2b/3/final-A - соответствующие
  review-артефакты на master; git diff a2624fe4f..RC -- web/ services/ пуст,
  поэтому approvals применимы к RC по содержимому.

## 3. Тесты/проверки (исполнено на RC checkout)

| Проверка | Результат |
|---|---|
| 24 Python version-pin files | **856 passed, 4 failed** |
| tests/test_ur_turn_engine.py | **19 passed** |
| UR-A/UR-C combined (11 файлов) | **122 passed** |
| random/qrng pytest набор | **228 passed** |
| tests/test_webapp_js_unit.py | **48 passed** |
| node unified_ui21 / qrng_ui_state / qrng_ui07 / qrng_p4 / round1037 | **5x OK** |
| git diff --check | exit 0 |
| py_compile 32 version-pin + 12 product Python | exit 0 |
| schema | services/database.py latest step v48; schema/pg/lore без diff; SQL/миграций нет (PG DDL 0) |
| release_manifest.py --dry-run | exit 0; version 2.58.239, previous 2.58.238, dirty=false |

4 падения - те же node IDs, что в 2.58.238, и base-identical по построению:
их test-файлы не менялись base->functional (кроме version-строки), tool_schemas
не менялся (18 vs ожидаемые 17/16), а offenders старого baseline - pre-existing
web/api/*, web/static/*, не добавленные candidate. Candidate добавляет только
allowlisted web/app.js/web/index.html и не добавляет db/-путей, поэтому
новые нарушения не маскируются.

## 4. UI/визуальный gate (reuse, привязка к actual web)

- UI-21: независимое ревью 9076cf085 (APPROVED_WITH_PARTIAL_ROWS, product
  aec594fa7), Playwright + Browser Use на 1440/1280/390/320; partial 21.11/
  21.18 позже закрыты cluster C review.
- QRNG UI-06: 196447979 APPROVED (fe2383644/b52c4cec9), Playwright
  1440/390/320 + Browser Use на 320/390.
- QRNG UI-07: 3cd6270f3 APPROVED (8097c0b9e), Playwright + Browser Use
  1440/1280/390/320, degraded/unknown состояния.
- UR-C final C: b80d7d961 APPROVED (a2624fe4f), Playwright
  1440/1280/390/320 + Browser Use 1440/390, inspector/legacy reason/reserve.
- Применимость: product web bytes в RC **идентичны** a2624fe4f
  (git diff пуст); QRNG-строки web не менялись после 26aadf208; значит
  визуальные доказательства относятся к actual RC, а не к другому build.
- Ограничение: stubbed DTO/static server; live TMA/device/prod не проверялись.

## 5. Release correctness / rollback

- RC = 6123a1469 (UR-A/B/C + QRNG UI-06/07 + version bump); версия 2.58.239;
  APP_VERSION comment содержит Prior 2.58.238.
- Rollback: code-only возврат b81ec52aa (2.58.238, подтверждён deployed в
  master state/evidence 04e5427df), restart; DDL/миграций нет; данные не
  откатываются. Мягкий rollback reserve - env-only
  DIRECT_RESERVE_MODEL_AWARE_ENABLED=0 (проверено: default True, env 0 ->
  False); ratio/override не сбрасываются.
- PET-правило: готовая функция включена заводски (True), не OFF/тень.
- **Deploy пока запрещён**: review gate 67 binding-only ошибок до PM rebind;
  deploy/release gates не запускались; deployed SHA отсутствует.

## 6. Gate result

    plan:   inventory=206 manual=139 scoped=0 errors=0
    review: scoped=66 errors=67  (candidate mismatch + PENDING + no evidence bound)
    deploy: not run
    release: not run

67 ошибок не содержат структурных/семантических дефектов candidate: это
1 candidate mismatch (map 5d8c8598), 28 PENDING и 21+17 no-evidence bound -
ровно работа PM rebind. Acceptance не ослаблялась; gates_waived=0.

## 7. Proof limitations

- Нет deploy/SSH/prod/LLM/live TMA/device; production effective-state не
  наблюдался. Postdeploy проверки (output_reserve_source, diagnostics
  repetition/reason_code, UI inspector/legacy, QRNG UI smoke) остаются future.
- 4 pre-existing падения воспроизведены как base-identical логически
  (test-файлы и входы не менялись), без отдельного прогона base worktree.
- Visual reuse - по byte-identical web content и review-артефактам master;
  собственный Playwright/Browser Use на RC не перезапускался (harness не
  входит в repo).