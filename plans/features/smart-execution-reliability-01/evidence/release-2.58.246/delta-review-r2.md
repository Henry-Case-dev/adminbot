# Delta-ревью релиза 2.58.246 — вердикт r2 (корректив R246-DR1-F1)

```json
{
  "review": "delta-review r2 (release 2.58.246, corrective for R246-DR1-F1)",
  "verdict": "APPROVED_FOR_DEPLOY",
  "reviewer_session": "ses_dee8ac561ffea2wQZXq0GPoHWs",
  "candidate": {
    "release_branch": "release/2.58.246",
    "final_head": "78abc866cc11ffba2ffaea2558080149859ce6ad",
    "final_tree": "617b1a4e12ac65784ba7fb6f569f7ed5c892517d",
    "previous_reviewed_head": "b55d00ab96538c47d5f86d36eb94078d72de4f55",
    "base_deployed": "e3467ccb787709650af3f493a88861e60ac51684",
    "base_version": "2.58.245",
    "origin_tip_matches_head": true,
    "deployable_as_is": true
  },
  "corrective": {
    "commits": [
      {"sha": "da4dde28a9e5bed8a341655a5d6e752bea8d6284", "kind": "test-only re-pin", "files": 1},
      {"sha": "78abc866cc11ffba2ffaea2558080149859ce6ad", "kind": "assembly evidence", "files": 1}
    ],
    "files_in_diff_b55d00ab9_to_head": [
      "tests/test_round1025_f8_registry.py",
      "plans/features/smart-execution-reliability-01/evidence/release-2.58.246/assembly.md"
    ],
    "product_paths_touched": [],
    "unexpected_files": [],
    "product_bytes_identical_to_b55d00ab9": true,
    "secret_scan_of_diff": "0 matches (api_key / bot_token / PRIVATE KEY / password= / sk-*)"
  },
  "pin": {
    "constant": "ROUTES_SHA256_F11 (tests/test_round1025_f8_registry.py:118)",
    "before_r1_finding": "9413f30397fd53743c8e11042b4a00a27a5e7d108012dd0d6f67c399c1a4bfb8",
    "after": "8f582128a2c7c9c8e23fd20b2e0f045236856a8297bc0480aae22607a4ac09a1",
    "recomputed_sha256": "8f582128a2c7c9c8e23fd20b2e0f045236856a8297bc0480aae22607a4ac09a1",
    "recompute_methods": [
      "Python hashlib.sha256(read_bytes) on the release worktree = 8f582128...09a1 (400944 bytes)",
      "Get-FileHash -Algorithm SHA256 = 8F582128...09A1",
      "git hash-object = git rev-parse HEAD:web/api/routes.py = 91b9721113df6a5d3de5338ca9b652134003d527 (same blob as the reviewed c5884b544)"
    ],
    "state": "IN_SYNC",
    "discriminating": "base e3467ccb7 routes.py hashes 9413f303... (= the OLD pin), the tip hashes 8f582128... (= the NEW pin): the test tracks real bytes, not a tautology"
  },
  "provenance_note_check": {
    "claim": "UR-28.4 additive summary_schedule in existing GET /api/config; route set / decorators / paths / RBAC / secret masking unchanged",
    "measured_diff_e3467ccb7_to_head_routes_py": {"insertions": 87, "deletions": 3},
    "decorators_added": 0,
    "route_paths_added": 0,
    "removed_lines": [
      "async def _build_time_state(chat_id: int | None, cache: ConfigCache",
      "глобального скоупа ``configured`` — глобальное значение из кэша.\"\"\"",
      "snap = await chat_clock.snapshot(chat_id)"
    ],
    "rbac_changed": false,
    "secret_masking_changed": false,
    "route_inventory_delta": "0 (test_routes_set_unchanged green on the tip)",
    "result": "ACCURATE"
  },
  "tests": {
    "environment": "Python 3.12.0 venv, pytest 9.1.1, PYTHONPATH=<release worktree>, PYTHONDONTWRITEBYTECODE=1, --capture=sys -p no:cacheprovider",
    "target_candidate": "78abc866cc11ffba2ffaea2558080149859ce6ad (release worktree, clean)",
    "pin_pair_f8_plus_mca12": {"result": "2 passed", "ids": [
      "tests/test_round1025_f8_registry.py::TestFrozenInvariants::test_routes_file_unchanged",
      "tests/test_mca12_stories_round1046.py::test_routes_pin_unchanged_and_router_registered"]},
    "route_pin_trio_f8_mca23_mca12": {"result": "1 failed / 74 passed", "only_failure": "tests/test_mca23_planned_vs_actual.py::TestResponseEndpoints::test_routes_pin_untouched (own stale 453e17f8... constant; pre-existing)"},
    "route_pin_trio_on_base_e3467ccb7": {"result": "1 failed / 74 passed", "same_failure": "test_mca23...::test_routes_pin_untouched", "regression_delta": 0},
    "byte_freeze_guard_set": {"result": "5 passed", "ids": [
      "test_round1025_f8_registry.py::TestFrozenInvariants::test_routes_set_unchanged",
      "test_round1025_f8_registry.py::TestFrozenInvariants::test_routes_file_unchanged",
      "test_mca12_stories_round1046.py::test_routes_pin_unchanged_and_router_registered",
      "test_round1025_f8_registry.py::TestFrozenInvariants::test_param_catalog_unchanged",
      "test_round1025_f8_registry.py::TestFrozenInvariants::test_ddl_source_unchanged"]},
    "slice_suites": {"cmd": "pytest tests/test_exp_e_lag_scheduling.py tests/test_ur_per_chat_schedule.py -q", "result": "12 passed"},
    "version_wave": {"cmd": "pytest tests -k app_version -q", "result": "20 passed / 1 failed (test_webapp_round108_ui.py::TestCacheBustAndEsc108::test_app_version_matches_readme — README not bumped, pre-existing)"},
    "ui_playwright": {"cmd": "pytest tests/test_embed_model_swap_ux.py -q", "result": "19 passed"},
    "git_diff_check": "rc 0 (b55d00ab9..HEAD)",
    "release_worktree_dirty": false
  },
  "pre_existing_proof": {
    "base": "own detached worktree at e3467ccb787709650af3f493a88861e60ac51684 (created and removed by this review)",
    "cmd": "pytest test_mca23...::test_routes_pin_untouched test_webapp_round108_ui...::test_app_version_matches_readme test_mca16...::test_deep_sleep_not_mixed_with_lessons 'test_summary_generator.py::TestEpic60RunningSummary' -q",
    "result": "5 failed / 3 passed",
    "reproduced_identical_on_base": [
      "test_mca23_planned_vs_actual.py::TestResponseEndpoints::test_routes_pin_untouched",
      "test_webapp_round108_ui.py::TestCacheBustAndEsc108::test_app_version_matches_readme",
      "test_mca16_experience_block_d_round1039.py::test_deep_sleep_not_mixed_with_lessons",
      "test_summary_generator.py::TestEpic60RunningSummary::test_below_ratio_no_trigger",
      "test_summary_generator.py::TestEpic60RunningSummary::test_expired_summary_stays_then_retriggers_on_new_messages"
    ],
    "new_failures_introduced_by_candidate": 0
  },
  "manifest": {
    "at": "78abc866cc11ffba2ffaea2558080149859ce6ad (own detached worktree, prod-like seed = real 2.58.245 manifest)",
    "tool": "tools/release_manifest.py --dry-run --effect deploy",
    "version": "2.58.246",
    "deployed_sha": "78abc866cc11ffba2ffaea2558080149859ce6ad",
    "previous_sha": "e3467ccb787709650af3f493a88861e60ac51684",
    "previous_version": "2.58.245",
    "dirty_tracked": false,
    "effect": "deploy",
    "rc": 0,
    "rollback_dry_run": {"effect": "rollback", "rc": 0, "previous_sha": "e3467ccb787709650af3f493a88861e60ac51684"},
    "app_version_on_tip": "2.58.246"
  },
  "blocking_findings": [],
  "nonblocking_findings": [
    {"finding_id": "R246-DR1-N1", "status": "OPEN_BACKLOG_ONLY", "title": "E-LAG tests still do not cover the PRODUCTION (legacy, no rows_by_chat) payload shape", "note": "not addressed by the corrective; behaviour was proven by review probes only (r1 P-a/P-a2/P-c)"},
    {"finding_id": "R246-DR1-N2", "status": "RESOLVED_IN_EVIDENCE", "title": "assembly version-pin line was selection-dependent / route pins undisclosed", "note": "assembly.md now states 20/1 wide run and discloses the route-pin run + why they were missed"},
    {"finding_id": "R246-DR1-N3", "status": "OPEN_BACKLOG_ONLY", "title": "test_mca23_planned_vs_actual.py keeps its own stale routes constant 453e17f8...", "note": "pre-existing on e3467ccb7; still the only red route-pin test"},
    {"finding_id": "R246-DR1-N4", "status": "OPEN_BACKLOG_ONLY", "title": "tick log line emitted at INFO every tick (incl. not_due)", "note": "watch log volume after deploy"},
    {"finding_id": "R246-DR2-N1", "status": "BACKLOG_ONLY", "title": "the object returned by _summary_schedule_state carries timezone/timezone_source even when available=false (failure path)", "note": "cosmetic; no consumer contract broken, UI shows honest unavailable state"}
  ],
  "required_postdeploy": [
    "health/version/identity: /healthz local+public = 2.58.246; .deploy/release.json deployed_sha=78abc866c, version=2.58.246, previous=e3467ccb7/2.58.245, effect=deploy, dirty_tracked=false; collect_identity=verified_deployed",
    "service: active/running, Result=success, NRestarts=0, one process; deployed_at < process_started_at",
    "schema v48, DDL 0, migrations 0, new flags 0, requirements 0; schema_migrations 37",
    "served bundle: index/app.js served == disk, all version pins = 2.58.246, 0 placeholders",
    "experience-review tick: bounded journal observation shows the decision line '[mca16] experience review tick | status=... | reason=...' and a real due pass drains (retry map pruned, cursor advances), no fabricated pass, no busy loop",
    "summary module: DM scope shows honest dm_no_periodic without invented next run; group chat shows chat-local next run equal to GET /api/config time.summary_schedule",
    "no secrets in journal/served bundle; disk audit + cleanup --apply with deploy keep=2",
    "rollback re-confirmed: code-only e3467ccb7, release_manifest --effect rollback rc 0"
  ],
  "proof_limitations": [
    "No production access from this review: the 'previous' identity (e3467ccb7/2.58.245) is the real deployed state per deploy-2.58.245 evidence and the dispatch, not re-read from the host.",
    "Product proof for services/*, web/api/routes.py and the web/app.js + index.html composition is REUSED from delta-review-r1, which is legitimate because the corrective changed only one test file and one plans/ artifact (verified by git diff b55d00ab9..78abc866c and by empty product diff). I re-confirmed the two web sha256 values (app.js 71f45504..., index.html 638460a9...) and re-ran the Playwright UI suite (19 passed) on the new tip.",
    "No Browser Use pass was run in this delta: no UI byte changed relative to b55d00ab9, where the merged UI was already rendered by Playwright and the UR hunks byte-verified. Live TMA rendering stays a postdeploy check.",
    "Probes from r1 (P-a/P-a2/P-c/P-b) were not re-executed because the product code they exercise is byte-identical."
  ]
}
```

## 1. Что проверялось и как

Повторное ревью ограничено **дельтой корректива**: продуктовые байты уже были сверены в r1
(sha256 `dae9eeb4…2842a`, сверен с диском), поэтому здесь проверялся только диапазон
`b55d00ab9..78abc866c` плюс независимый пересчёт пина и все обязательные прогоны на новом tip.

Релизная ветка и прод не изменялись: тесты шли в её собственном чистом worktree (HEAD
`78abc866c`) с `-p no:cacheprovider` и `PYTHONDONTWRITEBYTECODE=1`; манифест и воспроизведение
pre-existing — в двух собственных одноразовых detached-worktree (`78abc866c` с прод-подобным
seed и `e3467ccb7`), оба удалены после проверки. Своих временных файлов вне них не создавалось.

## 2. Состав корректива

`b55d00ab9..78abc866c` — ровно **два файла**:

| Коммит | Файл | Содержание |
|---|---|---|
| `da4dde28a` | `tests/test_round1025_f8_registry.py` | re-pin `ROUTES_SHA256_F11` + provenance-пометка (9 добавлено / 1 удалено) |
| `78abc866c` | `evidence/release-2.58.246/assembly.md` | обновлённые §5 (манифест), §6 (прогоны), состав линии |

`git diff --name-only b55d00ab9..HEAD -- . ":(exclude)plans"` → только
`tests/test_round1025_f8_registry.py`. Продуктовых (`web/`, `services/`, `config/`, `handlers/`,
`prompts/`, `requirements.txt`) изменений **нет**, неожиданных файлов **нет**, секретов в диффе
**нет**. `git diff --check` rc 0; релизный worktree чист; `origin/release/2.58.246` = HEAD
(пуш подтверждён).

## 3. Пин — пересчитан независимо

Три независимых способа на новом tip дают одно значение:

- `hashlib.sha256(web/api/routes.py)` = `8f582128a2c7c9c8e23fd20b2e0f045236856a8297bc0480aae22607a4ac09a1` (400 944 B);
- `Get-FileHash -Algorithm SHA256` = то же;
- `git hash-object` = `git rev-parse HEAD:web/api/routes.py` = `91b9721113df6a5d3de5338ca9b652134003d527` — тот же blob, что у проверенного UR-tip `c5884b544`.

Пин в файле (`tests/test_round1025_f8_registry.py:118`) теперь равен этому значению, предыдущий
пин (`9413f303…4bfb8`) сохранён в комментарии — как в соседних re-pin'ах.

**Тест различающий, а не тавтологичный:** у базы `e3467ccb7` файл хэшируется в `9413f303…`
(старый пин), у tip — `8f582128…` (новый). То есть проверка чувствительна к реальным байтам:
если бы продуктовый файл вернулся к базовым байтам, тест снова упал бы.

## 4. Точность provenance-пометки

Пометка утверждает: аддитивное `summary_schedule` в существующем `GET /api/config`, состав
маршрутов/декораторы/пути/RBAC/маскировка секретов не менялись. Проверка по факту диффа
`e3467ccb7..78abc866c -- web/api/routes.py` (+87/−3):

- добавленных `@`-декораторов — **0**, добавленных путей/`router.*`/`@app.*` — **0**;
- три удалённые строки — сигнатура `_build_time_state`, конец её докстринга и
  `snap = await chat_clock.snapshot(chat_id)` (внутри существующей функции, без RBAC и без
  маскировки секретов);
- routes-инвентарь: `test_routes_set_unchanged` зелёный (Δ=0).

Пометка **точна**; re-pin осознанный, а не подгонка под красный тест.

## 5. Прогоны на новом tip (мои, не из сборки)

| Прогон | Результат |
|---|---|
| `test_routes_file_unchanged` + `test_routes_pin_unchanged_and_router_registered` | **2 passed** (оба ранее красных — зелёные) |
| Трио route-пинов (`f8_registry` + `mca23` + `mca12`) | **1 failed / 74 passed** |
| То же трио на базе `e3467ccb7` | **1 failed / 74 passed**, то же единственное падение ⇒ регрессия 0 |
| Byte-freeze guard set (routes_set, routes_file, mca12, param_catalog, ddl_source) | **5 passed** |
| `test_exp_e_lag_scheduling.py` + `test_ur_per_chat_schedule.py` | **12 passed** |
| `pytest tests -k app_version` | **20 passed / 1 failed** (README-пин, pre-existing) |
| `test_embed_model_swap_ux.py` (Playwright, слитые `app.js`/`index.html`) | **19 passed** |

Единственное падение во всём перечисленном — `test_mca23_planned_vs_actual.py::test_routes_pin_untouched`
со своим отдельным устаревшим хешем `453e17f8…` (тест `routes.py` не трогает, константа своя).

## 6. Pre-existing — воспроизведено лично на базе

Свой detached-worktree `e3467ccb7`, тот же набор точечно: **5 failed / 3 passed** — идентично
падают все пять известных:

1. `test_mca23_planned_vs_actual.py::TestResponseEndpoints::test_routes_pin_untouched`;
2. `test_webapp_round108_ui.py::TestCacheBustAndEsc108::test_app_version_matches_readme`;
3. `test_mca16_experience_block_d_round1039.py::test_deep_sleep_not_mixed_with_lessons`;
4. `test_summary_generator.py::TestEpic60RunningSummary::test_below_ratio_no_trigger`;
5. `test_summary_generator.py::TestEpic60RunningSummary::test_expired_summary_stays_then_retriggers_on_new_messages`.

Новых падений кандидат не вносит.

## 7. Манифест на точном новом HEAD

`tools/release_manifest.py --dry-run --effect deploy` в изолированном checkout `78abc866c` с
seed реального прод-манифеста 2.58.245:

```json
{"schema": 1, "version": "2.58.246",
 "deployed_sha": "78abc866cc11ffba2ffaea2558080149859ce6ad",
 "previous_sha": "e3467ccb787709650af3f493a88861e60ac51684", "previous_version": "2.58.245",
 "dirty_tracked": false, "effect": "deploy", "rc": 0}
```

`--effect rollback --dry-run` → `effect=rollback`, rc 0. `APP_VERSION` на tip = `2.58.246`.
Сборка указывает манифест на `da4dde28a` (test-tip) — это честный прогон на тот момент; на текущем
HEAD поля идентичны, кроме `deployed_sha`, который равен фактическому HEAD.

## 8. Ответ на прямой вопрос: развёртываем ли `78abc866c` сейчас

**Да.** Блокеров нет: продуктовые байты не менялись (дифф `b55d00ab9..HEAD` вне `plans/` — только
тест), пин в синхроне, неожиданных файлов нет, манифест сходится.

Продуктовая верификация r1 (§3 байтовая идентичность пяти файлов, §4 композиция `web/app.js` и
`web/index.html` трёхсторонним слиянием, bump §5, пробы P-a/P-a2/P-c/P-b) **остаётся в силе**:
она относилась к байтам `b55d00ab9`, а эти байты в кандидате не изменились. Дополнительно я
перепроверил sha256 слитых web-файлов (`app.js` 2 708 849 B `71f45504…b78423`, `index.html`
1 533 422 B `638460a9…f224`) и прогнал Playwright-набор 19/19 на новом tip.

## 9. Обязательные postdeploy проверки

1. **health/version/identity:** `/healthz` local+public = `2.58.246`; `.deploy/release.json`:
   `deployed_sha=78abc866c`, `version=2.58.246`, `previous=e3467ccb7/2.58.245`, `effect=deploy`,
   `dirty_tracked=false`; `collect_identity=verified_deployed`, `deployed_at < process_started_at`.
2. **service:** `active/running`, `Result=success`, `NRestarts=0`, один процесс.
3. **schema/DDL:** `user_version=48`, DDL 0, миграций 0, новых флагов 0, `requirements.txt` не менялся.
4. **served bundle:** `index`/`app.js` с диска = отданные, все пины `2.58.246`, плейсхолдеров 0.
5. **тик проверки опыта:** ограниченное наблюдение журнала — есть строка
   `[mca16] experience review tick | status=… | reason=… | …`, due-проход реально ставится и
   дренируется (retry-карта чистится, курсор двигается), без выдуманных «успехов» и без busy-loop.
6. **саммари:** в ЛС честное `dm_no_periodic` без выдуманного «следующего запуска»; в группе —
   локальное время планового запуска, совпадающее с `GET /api/config time.summary_schedule`.
7. **секреты/диск:** журнал и bundle без секретов; `manage.py disk audit` + `disk cleanup --apply`,
   deploy-пул keep=2.
8. **откат:** code-only `e3467ccb7`, `release_manifest --effect rollback` rc 0, DDL/миграции/флаги 0.

## 10. Находки

Блокирующих нет. Неблокирующие:

- **R246-DR1-N1 (открыт, backlog)** — регрессионной сети на продовую (legacy) форму payload
  по-прежнему нет; корректность доказана только пробами ревью.
- **R246-DR1-N2 (закрыт по evidence)** — сборка исправила вводящую в заблуждение строку про
  version-пины и раскрыла непрогон route-пинов.
- **R246-DR1-N3 (открыт, backlog)** — собственный устаревший routes-хеш `453e17f8…` в
  `test_mca23_planned_vs_actual.py` (pre-existing на базе, маскирует реальный дрейф).
- **R246-DR1-N4 (открыт, backlog)** — строка тика на INFO каждый тик; после выката посмотреть объём.
- **R246-DR2-N1 (новый, backlog)** — в ветке деградации `_summary_schedule_state` объект всё равно
  содержит `timezone`/`timezone_source` при `available=false`; косметика, контракт потребителей не
  нарушен (UI показывает честное «недоступно»).