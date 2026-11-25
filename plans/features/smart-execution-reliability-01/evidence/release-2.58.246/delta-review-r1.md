# Delta-ревью релиза 2.58.246 — вердикт (JSON)

```json
{
  "review": "delta-review r1 (release 2.58.246)",
  "verdict": "NEEDS_FIXES",
  "reviewer_session": "ses_deepseek_v41_flash_delta_review_2_58_246",
  "candidate": {
    "release_branch": "release/2.58.246",
    "final_head": "b55d00ab96538c47d5f86d36eb94078d72de4f55",
    "final_tree": "8cf32cec32267ac4576f712818d071dc14b7d366",
    "content_tip": "683e23a6338ca62fefa7e3a67e25511ffa5438fc",
    "content_tree": "9ce597330043263ee0eb2ea4dbbc9f363f0f1aa6",
    "bump_tip": "d66b844032b84759875f1a73f3a7e859e70f707b",
    "bump_tree": "932535ac10ebd5f09d7a4741dddcffac475f8679",
    "base_deployed": "e3467ccb787709650af3f493a88861e60ac51684",
    "rollback_code_only": "e3467ccb787709650af3f493a88861e60ac51684",
    "deployable_as_is": false
  },
  "lineage": {
    "commits": 14,
    "merges": 0,
    "linear": true,
    "e_lag_commits": [
      "cad669e05",
      "09f9bc79f",
      "99acc9a6d"
    ],
    "ur_commits": [
      "44a22810d",
      "a798768ee",
      "79bddf067",
      "ed71e4016",
      "df70e8436",
      "806a10f38",
      "d1180e882",
      "b62650c66",
      "683e23a63"
    ],
    "bump_commit": "d66b84403",
    "evidence_commit": "b55d00ab9",
    "unexpected_product_commits": [],
    "cherry_pick_bases": "both slices branched from 5621bda8d (2.58.244); replayed linearly onto e3467ccb7"
  },
  "delta": {
    "content_tip_vs_base": {
      "files": 14,
      "insertions": 1652,
      "deletions": 26
    },
    "bump_tip_vs_base": {
      "files": 46,
      "insertions": 1687,
      "deletions": 61
    },
    "final_vs_base": {
      "files": 47,
      "insertions": 1996,
      "deletions": 61,
      "note": "+309 = assembly.md"
    },
    "migrations": 0,
    "ddl": 0,
    "new_flags_classvar_bool": 0,
    "untouched": [
      "requirements.txt",
      "prompts/",
      "services/database.py",
      "web/app.py"
    ],
    "config_files_changed": [
      "config/settings.py (APP_VERSION + release clause only)"
    ]
  },
  "byte_identity": {
    "services/mca_experience_jobs.py": {
      "blob": "bca2de7c1e5b2eec5a3563a08e8f2a3ab6c5037d",
      "equals": "70044b58e",
      "result": "IDENTICAL"
    },
    "services/memory_maintenance.py": {
      "blob": "189a369c2d44273b71ed78d6efebb3595c66ae21",
      "equals": "70044b58e",
      "result": "IDENTICAL"
    },
    "tests/test_exp_e_lag_scheduling.py": {
      "blob": "a9ae626313ebee320bbdf8fa7fa283868e7465c0",
      "equals": "70044b58e",
      "result": "IDENTICAL"
    },
    "web/api/routes.py": {
      "blob": "91b9721113df6a5d3de5338ca9b652134003d527",
      "equals": "c5884b544",
      "result": "IDENTICAL"
    },
    "tests/test_ur_per_chat_schedule.py": {
      "blob": "a3f54834ffb193384cfd1a0c473966e282f85d01",
      "equals": "c5884b544",
      "result": "IDENTICAL"
    }
  },
  "composition_web": {
    "method": "git merge-file -p (base 5621bda8d, ours e3467ccb7=2.58.245, theirs c5884b544=UR) compared byte-for-byte with release blob + bidirectional diff-body comparison",
    "web/app.js": {
      "merge_rc": 0,
      "conflicts": 0,
      "merged_equals_release": true,
      "release_sha256": "71f45504aa71a085...",
      "release_bytes": 2708849,
      "toward_ur_lines": "109/109 identical (79 added / 2 removed + hunk headers)",
      "toward_245_lines": "348/348 identical (306 added / 0 removed + hunk headers)"
    },
    "web/index.html": {
      "merge_rc": 0,
      "conflicts": 0,
      "merged_equals_release": true,
      "release_sha256": "638460a9fdd129f4...",
      "release_bytes": 1533422,
      "toward_ur_lines": "52/52 identical (45 added / 0 removed)",
      "toward_245_lines": "212/212 identical (198 added / 0 removed)"
    },
    "lost_hunks": 0,
    "extra_hunks": 0
  },
  "bump": {
    "files": 32,
    "changed_lines": 35,
    "non_version_differences": 0,
    "bom_preserved": "32/32",
    "crlf_preserved": "32/32",
    "settings_line": "version token replaced; new release clause prepended; previous clause preserved verbatim as suffix",
    "js_pins": "escaped 2\\.58\\.24x regex pins updated in 4 files"
  },
  "pins": {
    "ROUTES_SHA256_F11": {
      "pinned": "9413f30397fd53743c8e11042b4a00a27a5e7d108012dd0d6f67c399c1a4bfb8",
      "actual_routes_py_sha256": "8f582128a2c7c9c8e23fd20b2e0f045236856a8297bc0480aae22607a4ac09a1",
      "state_at_base": "IN SYNC",
      "state_at_release": "STALE"
    },
    "other_byte_pins": "param_catalog.py / pg_db.py / checkup prompt pins unaffected and green"
  },
  "manifest": {
    "at": "b55d00ab9 (isolated detached checkout, prod-like seed)",
    "version": "2.58.246",
    "deployed_sha": "b55d00ab96538c47d5f86d36eb94078d72de4f55",
    "previous_sha": "e3467ccb787709650af3f493a88861e60ac51684",
    "previous_version": "2.58.245",
    "dirty_tracked": false,
    "effect": "deploy",
    "rc": 0,
    "rollback_dry_run_rc": 0
  },
  "tests": {
    "slice_suites_exp_e_lag_ur_per_chat": {
      "passed": 12,
      "failed": 0
    },
    "focused_exp_e_scheduler_21_files": {
      "passed": 302,
      "failed": 1,
      "failed_ids": [
        "tests/test_mca16_experience_block_d_round1039.py::test_deep_sleep_not_mixed_with_lessons"
      ],
      "status": "pre-existing (reproduced on e3467ccb7)"
    },
    "ur_summary_5_files": {
      "passed": 154,
      "failed": 2,
      "failed_ids": [
        "tests/test_summary_generator.py::TestEpic60RunningSummary::test_below_ratio_no_trigger",
        "tests/test_summary_generator.py::TestEpic60RunningSummary::test_expired_summary_stays_then_retriggers_on_new_messages"
      ],
      "status": "pre-existing (reproduced on e3467ccb7)"
    },
    "model_swap_ui_playwright": {
      "passed": 19,
      "failed": 0
    },
    "version_pins_k_app_version_all_tests": {
      "passed": 20,
      "failed": 1,
      "failed_ids": [
        "tests/test_webapp_round108_ui.py::TestCacheBustAndEsc108::test_app_version_matches_readme"
      ],
      "status": "pre-existing (reproduced on e3467ccb7)"
    },
    "js_version_pins_node_test": {
      "passed": 4,
      "failed": 0,
      "rc": 0
    },
    "route_pin_tests": {
      "release": "3 failed / 72 passed",
      "base": "1 failed / 74 passed",
      "new_failures": [
        "tests/test_round1025_f8_registry.py::TestFrozenInvariants::test_routes_file_unchanged",
        "tests/test_mca12_stories_round1046.py::test_routes_pin_unchanged_and_router_registered"
      ]
    },
    "node_check_app_js": {
      "rc": 0
    },
    "py_compile_changed_py": {
      "files": 32,
      "ok": 32
    },
    "git_diff_check": {
      "range_rc": 0
    }
  },
  "pre_existing_proof": {
    "base": "detached worktree e3467ccb7",
    "reproduced": [
      "test_mca16_experience_block_d_round1039.py::test_deep_sleep_not_mixed_with_lessons (assert 'graph_facts' not in ...)",
      "test_summary_generator.py::TestEpic60RunningSummary::test_below_ratio_no_trigger (assert tasks == [])",
      "test_summary_generator.py::TestEpic60RunningSummary::test_expired_summary_stays_then_retriggers_on_new_messages (assert 0 == 1)",
      "test_webapp_round108_ui.py::test_app_version_matches_readme (README not bumped)",
      "test_mca23_planned_vs_actual.py::TestResponseEndpoints::test_routes_pin_untouched (own stale constant 453e17f8...)"
    ]
  },
  "probes": [
    {
      "id": "P-a",
      "scenario": "PRODUCTION-shape legacy payload (lag without rows_by_chat) + expired retry_at (-17h), lag_rows=2033541, actionable=0",
      "result": "semantic_backlog reason=retry_due, retry_due_chats=1, rows>=1; tick=completed; log 'status=due reason=retry_due'",
      "status": "PASS"
    },
    {
      "id": "P-a2",
      "scenario": "bounded follow-up after the scheduled pass (same payload)",
      "result": "retry map emptied, cursor advanced, second tick=not_due, no extra LLM calls",
      "status": "PASS"
    },
    {
      "id": "P-c",
      "scenario": "PRODUCTION-shape legacy payload + FUTURE retry_at (+30min)",
      "result": "reason=deferred, rows=0, tick=not_due, 0 LLM calls",
      "status": "PASS"
    },
    {
      "id": "P-b",
      "scenario": "GET-time state: DM 987654 (summary override ON, tz Asia/Kolkata) vs group -1009876543210 (Asia/Kolkata), now=2026-07-15T12:00Z",
      "result": "DM: enabled_source=dm_no_periodic, enabled=None, next_run_utc/local=None, tz=Asia/Kolkata; group: next_run_utc=2026-07-15T12:30:00+00:00, next_run_local=15.07.2026 18:00",
      "status": "PASS"
    }
  ],
  "blocking_findings": [
    {
      "finding_id": "R246-DR1-F1",
      "kind": "IN_SCOPE",
      "severity": "blocker",
      "title": "UR-28.4 changed web/api/routes.py bytes but ROUTES_SHA256_F11 was not re-pinned: two byte-freeze tests that passed on the base now fail",
      "source_refs": [
        "tests/test_round1025_f8_registry.py::TestFrozenInvariants::test_routes_file_unchanged (L-F11S-1 byte-freeze)",
        "tests/test_mca12_stories_round1046.py::test_routes_pin_unchanged_and_router_registered",
        "plans/features/unified-reply/evidence/ur-28-4-review-r2.md (no re-pin step)",
        "plans/features/smart-execution-reliability-01/evidence/release-2.58.246/assembly.md §5/§6 (route pin not run)"
      ],
      "candidate": "b55d00ab9 (and identical on source tip c5884b544)",
      "expected": "byte-freeze pin equals the real sha256 of web/api/routes.py (invariant holds after an intentional re-pin, as in every previous routes.py change, e.g. 71d837c2 -> 9413f303 for M4C C3.1)",
      "actual": "pin=9413f30397fd5374... , actual=8f582128a2c7c9c8...; test_routes_file_unchanged and test_routes_pin_unchanged_and_router_registered FAIL on the release tree while PASSING on e3467ccb7",
      "reproduce": "release worktree b55d00ab9: pytest tests/test_round1025_f8_registry.py tests/test_mca23_planned_vs_actual.py tests/test_mca12_stories_round1046.py -q => 3 failed/72 passed; same command on e3467ccb7 => 1 failed/74 passed (only the pre-existing mca23 constant)",
      "impact": "release would ship with a red repository invariant; the guard that detects unintended routes.py edits is disabled by noise",
      "minimal_fix": "re-pin ROUTES_SHA256_F11 to 8f582128a2c7c9c8e23fd20b2e0f045236856a8297bc0480aae22607a4ac09a1 with a one-line re-pin note (UR-28.4: additive summary_schedule payload, route set unchanged), rerun the three pin tests + version wave, amend the assembly delta",
      "same_as_open_finding": false
    }
  ],
  "nonblocking_findings": [
    {
      "finding_id": "R246-DR1-N1",
      "kind": "BACKLOG_ONLY",
      "title": "E-LAG tests never exercise the PRODUCTION (legacy, no rows_by_chat) payload shape",
      "detail": "All new tests build lag snapshots with rows_by_chat; the legacy branches (legacy_actionable / legacy_retry_due) were unverified before this review. Behaviour is correct (probe P-a/P-c), but the regression net does not cover the shape that actually caused the P0.",
      "suggested": "add one legacy-shape test in the same corrective"
    },
    {
      "finding_id": "R246-DR1-N2",
      "kind": "BACKLOG_ONLY",
      "title": "assembly §6 'version pins 18 passed / 0 failed' is selection-dependent",
      "detail": "Wider run (pytest tests -k app_version) = 20 passed / 1 failed; the extra failure (test_webapp_round108_ui::test_app_version_matches_readme) is pre-existing on e3467ccb7 (README not bumped) and not caused by the candidate. Assembly also does not disclose that route-pin tests were not run."
    },
    {
      "finding_id": "R246-DR1-N3",
      "kind": "BACKLOG_ONLY",
      "title": "test_mca23_planned_vs_actual.py keeps an older independent routes constant (453e17f8...)",
      "detail": "Pre-existing failure on the base; unrelated to 2.58.246, but it masks real pin drift."
    },
    {
      "finding_id": "R246-DR1-N4",
      "kind": "BACKLOG_ONLY",
      "title": "tick log line is emitted at INFO on every tick, including not_due",
      "detail": "Intentional observability (1 line per tick with status/reason/numbers, no content). Acceptable; watch production log volume after deploy."
    }
  ],
  "required_postdeploy": [
    "health/version/identity: /healthz 2.58.246, .deploy/release.json deployed_sha=b55d00ab9 (or the corrective tip), previous=e3467ccb7/2.58.245, effect=deploy, dirty_tracked=false",
    "schema v48, DDL 0, migrations 0, no new flags; NRestarts=0; identity verified_deployed",
    "experience-review tick: bounded log observation shows the new decision line ('[mca16] experience review tick | status=... | reason=... | ...') and that a due pass is scheduled and drains (retry map pruned, cursor advances); no fabricated pass",
    "summary module: DM scope shows the honest 'no periodic run' state (enabled_source=dm_no_periodic, no invented next run), group chat shows a chat-local next run consistent with GET /api/config/time summary_schedule",
    "no secrets in logs/artifacts; disk keep=2 after deploy + python manage.py disk audit/cleanup --apply",
    "rollback path re-confirmed: code-only e3467ccb7, 0 DDL/migrations/flags"
  ],
  "proof_limitations": [
    "No production access from this review: the 'previous' manifest identity (e3467ccb7 / 2.58.245) is taken from the dispatch and the 2.58.245 evidence, not re-read from production.",
    "Visual gate for the merged web files is indirect: byte-exact union proof (merge-file, 0 conflicts) + Playwright render of the merged app.js/index.html at 1440/390 (test_embed_model_swap_ux.py 19/19) + UR visual evidence on byte-identical UR hunks. I did not run a fresh independent Browser Use pass over the merged summary module; the TMA postdeploy check covers the live rendering.",
    "Probes used throwaway temp DBs in my own detached worktrees; no release-tree or production mutation."
  ]
}
```


# Delta-ревью релиза 2.58.246 (E-LAG scheduler + UR-28.4) — r1

- **Ревьюер:** независимый delta-review (отдельная сессия), только чтение релизного дерева.
- **Вердикт:** **NEEDS_FIXES** — один блокирующий дефект (устаревший byte-freeze пин `ROUTES_SHA256_F11`).
- **Кандидат:** `release/2.58.246` @ `b55d00ab9` (tree `8cf32cec3`); база/прод `e3467ccb7` (2.58.245);
  content tip `683e23a63`, bump tip `d66b84403`.
- **Развёртывать как есть:** нельзя. После минимального корректива (re-pin + прогон) кандидат
  становится тем же по продукту — все продуктовые байты уже сверены ниже.

## 1. Как проводилось ревью

Релизное дерево читалось в его собственном worktree (`release-2-58-246-*`, чистый, HEAD `b55d00ab9`).
Для прогонов, манифеста и проб созданы **свои** одноразовые worktree:
detached на `e3467ccb7` (воспроизведение pre-existing) и detached на `b55d00ab9` (манифест и пробы).
Релизная ветка не изменялась, прод не затрагивался. Временные пробы и worktree закрыты после проверки.

## 2. Линия и границы дельты

- `e3467ccb7..b55d00ab9` — **14 коммитов, 0 merge**, строго линейная цепочка (у каждого коммита
  один родитель). Состав: E-LAG 3 (`cad669e05` продукт, `09f9bc79f`, `99acc9a6d` документация),
  UR-28.4 9 (`44a22810d`, `a798768ee`, `79bddf067`, `ed71e4016`, `df70e8436`, `806a10f38`,
  `d1180e882`, `b62650c66`, `683e23a63`), bump `d66b84403`, evidence `b55d00ab9`.
- Продуктовые правки сосредоточены в 5 коммитах: `cad669e05`, `44a22810d`, `a798768ee`,
  `ed71e4016`, `806a10f38`, `b62650c66`. **Неожиданных продуктовых коммитов нет**: каждый
  продуктовый путь объясняется одним из двух проверенных срезов (см. §3–§4).
- Оба среза ответвлены от `5621bda8d` (2.58.244) и переиграны на `e3467ccb7`; 2.58.245 не менял
  пять «обязательных к совпадению» файлов (`git diff --name-only 5621bda8d..e3467ccb7` даёт только
  `web/app.js`, `web/index.html`), поэтому байтовая идентичность для них достижима и достигнута.
- Границы (независимый пересчёт):
  - `e3467ccb7..683e23a63`: 14 файлов, `+1652/−26`;
  - `e3467ccb7..d66b84403`: 46 файлов, `+1687/−61`;
  - `e3467ccb7..b55d00ab9`: 47 файлов, `+1996/−61` (разница `+309` — `assembly.md`).
  - migrations/DDL **0**, новых флагов `ClassVar[bool]` **0**, `requirements.txt`/`prompts/`/
    `services/database.py`/`web/app.py` не затронуты; из `config/` — только `config/settings.py`
    (`APP_VERSION` + релизная клауза).
- Секретов в дельте нет (скан по `api_key=/bot_token/PRIVATE KEY/password=` — пусто).

## 3. Байтовая идентичность продуктовых файлов

| Файл | Blob в `b55d00ab9` | Сверка | Результат |
|---|---|---|---|
| `services/mca_experience_jobs.py` | `bca2de7c1e5b2eec5a3563a08e8f2a3ab6c5037d` | = `70044b58e` | **IDENTICAL** |
| `services/memory_maintenance.py` | `189a369c2d44273b71ed78d6efebb3595c66ae21` | = `70044b58e` | **IDENTICAL** |
| `tests/test_exp_e_lag_scheduling.py` | `a9ae626313ebee320bbdf8fa7fa283868e7465c0` | = `70044b58e` | **IDENTICAL** |
| `web/api/routes.py` | `91b9721113df6a5d3de5338ca9b652134003d527` | = `c5884b544` | **IDENTICAL** |
| `tests/test_ur_per_chat_schedule.py` | `a3f54834ffb193384cfd1a0c473966e282f85d01` | = `c5884b544` | **IDENTICAL** |

Проверены и сами review-артефакты, на которые ссылается сборка:
`sched-fix-review-r1.md` sha256 `f8949c5b…f84c` и `ur-28-4-review-r2.md` sha256 `8231d641…527b`
совпадают с указанными в диспатче/сборке.

## 4. Композиция `web/app.js` и `web/index.html`

Байтовое совпадение здесь невозможно, поэтому композиция проверена не подсчётом хунков, а
**прямым трёхсторонним слиянием**: `git merge-file -p ours(base=5621bda8d) base theirs(UR c5884b544)`,
где ours — файл из 2.58.245 (`e3467ccb7`), theirs — проверенный UR-tip.

| Файл | merge rc | конфликты | результат == байты релиза | к UR | к 2.58.245 |
|---|---|---|---|---|---|
| `web/app.js` | 0 | 0 | **да** (2 708 849 B, sha256 `71f45504…`) | 109/109 строк диффа идентичны (79 added / 2 removed) | 348/348 идентичны (306 added / 0 removed) |
| `web/index.html` | 0 | 0 | **да** (1 533 422 B, sha256 `638460a9…`) | 52/52 идентичны (45/0) | 212/212 идентичны (198/0) |

То есть содержимое релизных файлов **точно равно объединению** двух проверенных правок: ни один
хунк ни одного среза не потерян и посторонних правок нет. Числа сборки (105/105, 51/51, 342/342,
210/210) — это те же диффы без строк заголовков хунков; расхождения с моими цифрами нет.

## 5. Bump `d66b84403`

- 32 файла, 35 изменённых строк, `+35/−35`.
- Программная проверка: после нормализации токена (`2.58.245`→`2.58.246`, включая escaped-вид
  `2\.58\.24x` в 4 JS-пинах) **0 не-версионных отличий**.
- `config/settings.py`: одна строка — токен версии заменён, спереди добавлена клауза 2.58.246,
  прежняя клауза сохранена **дословно как суффикс** (потери истории нет).
- BOM `EF BB BF` и CRLF сохранены во всех 32 файлах (проверено по байтам до/после).
- Исторические evidence 2.58.243/244/245 не менялись.

## 6. Пины

- **`ROUTES_SHA256_F11` — УСТАРЕЛ (блокер, см. §11).** Значение пина `9413f303…4bfb8`,
  фактический sha256 `web/api/routes.py` в релизе `8f582128…09a1`. На базе `e3467ccb7` пин был
  в синхроне (`9413f303…` == факт), т.е. рассинхрон внесён именно срезом UR-28.4.
- Остальные byte-freeze пины (`services/param_catalog.py`, `services/pg_db.py`,
  `checkup_system_prompt`) не затронуты и зелёные (85 passed на `test_checkup_contract.py` +
  `test_webapp_deps.py`, одинаково на базе и на релизе).
- Версионные пины (24 py-файла + 4 JS) обновлены и зелёные (§8).

## 7. Manifest dry-run на точном финальном tip

Изолированный detached-checkout `b55d00ab9`, seed — прод-подобный манифест `e3467ccb7 / 2.58.245`:

```json
{"schema": 1, "version": "2.58.246",
 "deployed_sha": "b55d00ab96538c47d5f86d36eb94078d72de4f55",
 "previous_sha": "e3467ccb787709650af3f493a88861e60ac51684", "previous_version": "2.58.245",
 "dirty_tracked": false, "effect": "deploy", "rc": 0}
```

`--effect rollback --dry-run` → rc 0. Сверка SHA/версии/предыдущего состояния совпадает с
диспатчем (release 2.58.246, previous `e3467ccb7`/2.58.245, DDL 0).

## 8. Тесты на точном bumped tip `b55d00ab9`

Окружение: Python 3.12.0 (venv), `PYTHONPATH=<worktree>`, `PYTHONDONTWRITEBYTECODE=1`,
`-p no:cacheprovider`.

| Прогон | Результат | Оценка |
|---|---|---|
| `test_exp_e_lag_scheduling.py` + `test_ur_per_chat_schedule.py` | **12 passed** | ок |
| Фокусный exp-e/scheduler набор (21 файл) | **302 passed, 1 failed** | fail = pre-existing block_d |
| UR/summary набор (5 файлов) | **154 passed, 2 failed** | fail = pre-existing TestEpic60RunningSummary |
| `test_embed_model_swap_ux.py` (Playwright, 1440/390, слитые файлы) | **19 passed** | ок |
| Версионные пины: `pytest tests -k app_version` | **20 passed, 1 failed** | fail = pre-existing README |
| JS-пины версии (`node --test`, 4 файла) | **4 pass, rc 0** | ок |
| Пины routes (`test_round1025_f8_registry` + `test_mca23` + `test_mca12`) | **3 failed, 72 passed** | **2 НОВЫХ падения (F1)** |
| `node --check web/app.js` | rc 0 | ок |
| `py_compile` 32 изменённых `.py` | 32 ok | ок |
| `git diff --check e3467ccb7..b55d00ab9` | rc 0 | ок |

## 9. Pre-existing — воспроизведено на базе `e3467ccb7`

Тот же detached-worktree, те же команды:

1. `test_mca16_experience_block_d_round1039.py::test_deep_sleep_not_mixed_with_lessons` —
   `assert 'graph_facts' not in ...` — падает идентично.
2. `test_summary_generator.py::TestEpic60RunningSummary::test_below_ratio_no_trigger` —
   `assert tasks == []` (лишняя корутина) — падает идентично (та же строка 990).
3. `test_summary_generator.py::TestEpic60RunningSummary::test_expired_summary_stays_then_retriggers_on_new_messages`
   — `assert 0 == 1` (строка 1063) — падает идентично.
4. `test_webapp_round108_ui.py::TestCacheBustAndEsc108::test_app_version_matches_readme` —
   README не забумпен; падает на базе так же (не связано с кандидатом).
5. `test_mca23_planned_vs_actual.py::test_routes_pin_untouched` — свой отдельный устаревший
   константный хеш `453e17f8…`; падает на базе так же.

Итог: 5 перечисленных падений — pre-existing; **два падения route-пина на базе проходят и падают
только на кандидате** → это регрессия кандидата, а не pre-existing.

## 10. Независимые пробы (свои сценарии, temp DB)

| ID | Сценарий | Наблюдение |
|---|---|---|
| P-a | **ПРОДОВАЯ форма** payload (в `lag` нет `rows_by_chat`), `lag_rows=2033541`, `actionable=0`, `retry_at` истёк 17 ч назад | `semantic_backlog`: `reason=retry_due`, `retry_due_chats=1`, `rows≥1`; `tick=completed`; в логе `status=due reason=retry_due` |
| P-a2 | продолжение P-a: следующий тик после прошедшего прохода | retry-карта очищена, курсор сдвинут, второй тик `not_due`, лишних LLM-вызовов нет (**busy-loop отсутствует**) |
| P-c | та же продовая форма, но `retry_at` в будущем (+30 мин) | `reason=deferred`, `rows=0`, тик `not_due`, 0 LLM-вызовов |
| P-b | `/api/config/time`: ЛС `987654` (override summary=ON, tz `Asia/Kolkata`) и группа `-1009876543210` (та же tz), момент 2026-07-15T12:00Z | ЛС: `enabled_source=dm_no_periodic`, `enabled=None`, `next_run_utc/local=None`; группа: `next_run_utc=2026-07-15T12:30:00+00:00`, `next_run_local=15.07.2026 18:00` (локальное +05:30, не UTC) |

Критическое свойство E-LAG (**продовая форма payload планирует проход, а не молчит**) подтверждено
эмпирически; попутно подтверждено отсутствие саморазгона проходов.

## 11. Находки

### Блокирующая

**R246-DR1-F1 (IN_SCOPE, blocker) — устаревший byte-freeze пин `ROUTES_SHA256_F11`.**
UR-28.4 изменил тело `web/api/routes.py` (аддитивное поле `summary_schedule`), но пин в
`tests/test_round1025_f8_registry.py` не пересчитан.

- Ожидалось: пин равен фактическому sha256 файла (как при каждой прошлой правке routes.py —
  например, re-pin `71d837c2…` → `9413f303…` в M4C C3.1).
- Фактически: пин `9413f303…4bfb8`, факт `8f582128…09a1`; падают
  `test_round1025_f8_registry.py::TestFrozenInvariants::test_routes_file_unchanged` и
  `test_mca12_stories_round1046.py::test_routes_pin_unchanged_and_router_registered`
  (на базе оба проходят).
- Воспроизведение: `pytest tests/test_round1025_f8_registry.py tests/test_mca23_planned_vs_actual.py
  tests/test_mca12_stories_round1046.py -q` → релиз `3 failed/72 passed`, база `1 failed/74 passed`.
- Почему проскочило: ни UR-ревью r2, ни сборка 2.58.246 не запускали route-pin тесты (в списках
  прогонов их нет, в evidence/сборке нет упоминания re-pin).
- Минимальный коррект: re-pin на `8f582128a2c7c9c8e23fd20b2e0f045236856a8297bc0480aae22607a4ac09a1`
  с однострочной пометкой (UR-28.4: аддитивный payload, состав маршрутов не менялся), повторный
  прогон трёх pin-тестов и версионной волны, правка §5/§6 сборки. Продуктовые байты при этом
  не меняются — все сверки §3–§4 остаются в силе.

### Неблокирующие

- **R246-DR1-N1** — новые тесты E-LAG не покрывают продовую (legacy, без `rows_by_chat`) форму
  payload; ветки `legacy_actionable`/`legacy_retry_due` проверены только этим ревью (пробы P-a/P-c).
  Поведение верное, но регрессионной сети на форму, вызвавшую P0, нет — стоит добавить один тест в том же коррективе.
- **R246-DR1-N2** — в сборке «version pins 18 passed / 0 failed» зависит от выборки: широкий прогон
  даёт 20 passed / 1 failed (pre-existing README-пин), а факт непрогона route-пинов не раскрыт.
- **R246-DR1-N3** — `test_mca23_planned_vs_actual.py` держит собственный устаревший routes-хеш
  (`453e17f8…`), pre-existing; маскирует реальный дрейф пина.
- **R246-DR1-N4** — строка лога тика пишется на INFO каждый тик (включая `not_due`). Осознанная
  наблюдаемость (только коды/числа), но объём лога стоит посмотреть после выката.

## 12. Обязательные postdeploy проверки

1. identity/health: `/healthz` = `2.58.246`; `.deploy/release.json`: `deployed_sha` = фактический
   tip (после корректива), `previous` = `e3467ccb7`/`2.58.245`, `effect=deploy`, `dirty_tracked=false`,
   `identity=verified_deployed`, `NRestarts=0`.
2. схема v48, DDL 0, миграций 0, новых флагов 0; свободное место и `disk keep=2`
   (`manage.py disk audit`, `disk cleanup --apply`).
3. тик опыта: ограниченное наблюдение лога — есть строка
   `[mca16] experience review tick | status=… | reason=… | …`, due-проход реально ставится и
   дренируется (retry-карта чистится, курсор двигается); без выдуманных «успехов».
4. саммари: в ЛС честное состояние без выдуманного «следующего запуска» (`dm_no_periodic`),
   в группе — локальное время следующего планового запуска, совпадающее с
   `GET /api/config/time.summary_schedule`.
5. откат подтверждён: code-only `e3467ccb7`, 0 DDL/миграций/флагов.

## 13. Ограничения доказательств

- Прод отсюда недоступен: «предыдущая» identity манифеста (`e3467ccb7`/2.58.245) взята из
  диспатча и evidence 2.58.245, а не перечитана с production.
- Визуальный гейт для слитых web-файлов косвенный: доказанная байтовая композиция (merge без
  конфликтов) + Playwright-рендер слитых `app.js`/`index.html` на 1440/390
  (`test_embed_model_swap_ux.py` 19/19) + визуальное evidence UR на байт-идентичных хунках.
  Своего нового Browser Use прохода по слитому блоку саммари я не делал — это закрывается
  postdeploy-проверкой в TMA.
- Пробы шли на одноразовых temp-DB в моих detached-worktree; релизная ветка и прод не менялись.

## 14. Что ожидается в коррективе (для повторного ревью)

1. Коммит re-pin `ROUTES_SHA256_F11` (+ строка-пометка) на `release/2.58.246`.
2. Зелёные `test_round1025_f8_registry.py`, `test_mca12_stories_round1046.py`,
   `test_mca23_planned_vs_actual.py` (последний — только в части, которую кандидат не ломал).
3. Обновлённые §5/§6 сборки + новый финальный tip; продуктовые байты не меняются, поэтому
   §3–§4 и пробы этого ревью переиспользуются, повторно проверяется только дельта корректива.
