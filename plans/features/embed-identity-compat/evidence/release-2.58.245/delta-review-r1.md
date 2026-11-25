# MODEL-SWAP-01..05 - delta-ревью релиза 2.58.245 (Reviewer, read-only)

```json
{
  "verdict": "APPROVED_FOR_DEPLOY",
  "deployable_exact_sha": "e3467ccb787709650af3f493a88861e60ac51684",
  "release": "2.58.245",
  "slice": "MODEL-SWAP",
  "rows": [
    "MODEL-SWAP-01",
    "MODEL-SWAP-02",
    "MODEL-SWAP-03",
    "MODEL-SWAP-04",
    "MODEL-SWAP-05"
  ],
  "candidate": "e3467ccb787709650af3f493a88861e60ac51684",
  "content_tip": "f2a4b64267917b80ffab44d467290fd23a52fd2a",
  "content_tree": "87af386a46147b92b5407e0dd100885d4e8f8d61",
  "product_tip": "21da28821feab5aceaa8ea508e361ff82d698b5c",
  "bump_tip": "7aacf17b381843368f0cf8973c832174c45d5e93",
  "tip_tree": "d4f3450547112bef211b1cf83d5be9f0fa9f136d",
  "base": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
  "base_version": "2.58.244",
  "rollback": {
    "code_only_sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
    "ddl": 0,
    "migrations": 0,
    "new_flags": 0,
    "new_stores": 0
  },
  "commits": {
    "count": 8,
    "merges": 0,
    "linear": true,
    "fast_forward_from_base": true,
    "slice_commits": 6,
    "bump_commits": 1,
    "evidence_commits": 1,
    "unexpected_product_commit": false,
    "docs_commit_88193c7af_required": true
  },
  "delta": {
    "files": 40,
    "insertions": 2952,
    "deletions": 75,
    "slice_files": 7,
    "slice_insertions": 2660,
    "slice_deletions": 40,
    "bump_files": 32,
    "bump_insertions": 35,
    "bump_deletions": 35,
    "evidence_files": 1,
    "evidence_insertions": 257,
    "functional_change_outside_reviewed_slice": false,
    "secret_env_db_temp_screenshot_files": 0,
    "binary_files": 0
  },
  "product_bytes_equal_to_reviewed": true,
  "product_blobs": {
    "services/graphrag_rebuild.py": "63f63a94bba3a435ffa4764c2042a0ff8aefa571",
    "services/embedding_control_plane.py": "9704c9bcb4e381cfe2fc0f6b0d5d6c5f71a9f253",
    "web/api/memory_agi.py": "f8e17e8774bc7f474a342503172858e64b73a082",
    "web/app.js": "a7087ea0382bc9bb3f0b6686177856edfcf595df",
    "web/index.html": "2092802ab4541f2d87c5af2fbe5ad96e1eb08be8",
    "tests/test_embed_model_swap_ux.py": "e0a0458c6f356a220a547ac52be24d88709b5dd4"
  },
  "bump": {
    "files": 32,
    "lines_changed": 35,
    "non_version_differences": 0,
    "byte_proof": {
      "plain_substitution_files": 27,
      "escaped_substitution_files": 4,
      "settings_release_line_files": 1
    },
    "bom_preserved": true,
    "eol_preserved": true,
    "settings_py": {
      "lines": 3666,
      "differing_lines": 1,
      "line": 3618,
      "crlf": 3665,
      "bom": true,
      "old_clause_kept_as_prior": true
    }
  },
  "pins_recomputed": {
    "config/settings.py:APP_VERSION": "2.58.245",
    "plans/docs/param-registry-round1025.meta.md:APP_VERSION": "2.58.245",
    "py_pins_APP_VERSION==2.58.245": 24,
    "tool_pins": {
      "tools/ui_mod_acl_m4b2_status_e2e.py": "2.58.245",
      "tools/ui_mod_acl_m4b3_status_e2e.py": "2.58.245"
    },
    "js_escaped_pins_2\\.58\\.245": 4,
    "web_index_html": "uses ?v=__APP_VERSION__ placeholder (runtime value), no literal pin",
    "web_app_js": "no literal version pin",
    "stale_or_mismatched_pins": 0,
    "registry_run_check": "does not compare META content; only TSV/screen-map/widget-map + secret scan",
    "meta_provenance_HEAD_field": "stale 61d54788f (not asserted; DELTA-N4)"
  },
  "manifest": {
    "tool": "tools/release_manifest.py",
    "tip": "e3467ccb7",
    "dry_run_rc": 0,
    "written": false,
    "deployed_sha": "e3467ccb787709650af3f493a88861e60ac51684",
    "version": "2.58.245",
    "previous_sha": "5621bda8dd302c19fa7cda29d84c8541c5d2304a",
    "previous_version": "2.58.244",
    "dirty_tracked": false,
    "effect": "deploy",
    "rollback_effect_dry_run_rc": 0,
    "remote_branch_sha": "e3467ccb787709650af3f493a88861e60ac51684"
  },
  "tests": {
    "model_swap_file": {
      "total": 19,
      "passed": 19,
      "failed": 0,
      "seconds": 25.6,
      "includes": "Playwright UI 1440/390 warning+confirm+progress"
    },
    "focused_embed_generation": {
      "total": 268,
      "passed": 268,
      "failed": 0,
      "seconds": 47.0
    },
    "version_pin_set_24_files": {
      "total": 860,
      "passed": 855,
      "failed": 5,
      "seconds": 77.9,
      "failed_ids": [
        "test_tool_coordinator_round1026::TestBounds::test_canon_twelve_tools",
        "test_tool_coordinator_round1026::TestBounds::test_forbidden_paths_out_of_diff",
        "test_unified_image_request_round1026::TestToolDescriptionU21::test_canon_unchanged",
        "test_unified_image_request_round1026::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline",
        "test_webapp_f9_round1025::TestInvariants::test_secrets_count_28"
      ]
    },
    "js_version_pins_node_test": {
      "total": 4,
      "passed": 4,
      "failed": 0
    },
    "release_manifest_file": {
      "total": 20,
      "passed": 20,
      "failed": 0
    },
    "node_check_web_app_js": {
      "rc": 0
    },
    "readme_pins": {
      "failed": 2,
      "status": "pre-existing (reproduced on base)"
    }
  },
  "pre_existing_proof": {
    "reproduced_on": "5621bda8d (detached worktree)",
    "same_5_failures": true,
    "assert_values": {
      "test_canon_twelve_tools": "18 == 17",
      "test_secrets_count_28": "34 == 32",
      "canon_unchanged": "list diff (inspect_runtime present)",
      "forbidden_paths_out_of_diff": "same 4 out-of-allowlist paths",
      "forbidden_paths_out_of_diff_vs_baseline": "same 4 paths"
    },
    "readme_pins_on_base": "2 failed (README v2.58.174)"
  },
  "independent_probe": {
    "where": "isolated temp DB (DatabaseService + sqlite_vec) on release tip",
    "auth_non_admin": "403 permission denied (real _require_global_admin path)",
    "preview_no_dim": {
      "requires_rebuild": true,
      "dimension_known": false,
      "new_dims": null,
      "old_dims": 8,
      "old_dimension_not_leaked": true
    },
    "preview_dim_4": {
      "new_dims": 4,
      "dimension_known": true,
      "mismatch_reason": true
    },
    "start_no_dim": {
      "ok": false,
      "error": "dimension_required",
      "generations_before": 1,
      "generations_after": 1
    },
    "no_ddl": {
      "schema_version": "352 -> 352",
      "new_tables": []
    },
    "start_same_model": {
      "ok": true,
      "required": false,
      "reason": "same_space"
    },
    "endpoints_over_asgi": {
      "mounted": true,
      "without_initdata": 401,
      "count": 6,
      "paths": [
        "/api/memory/embedding-change",
        "/api/memory/embedding-change/preview",
        "/api/memory/embedding-change/probe",
        "/api/memory/embedding-change/start",
        "/api/memory/embedding-change/cancel",
        "/api/memory/embedding-change/resume"
      ]
    },
    "no_auto_swap_on_boot": "start_model_swap only reachable from the admin POST; swap branch in maybe_schedule_rebuilds requires a model_swap: generation row"
  },
  "ui": {
    "playwright_fresh_on_tip": "19/19 incl. 1440x900 and 390x844 states",
    "browser_use": "reused from review r2 on byte-identical web/index.html + web/app.js blobs; no new rendered human pass for this delta",
    "visual_delta_in_release": "APP_VERSION string only (2.58.244 -> 2.58.245); ?v= is __APP_VERSION__ placeholder"
  },
  "blocking_findings": [],
  "nonblocking_findings": [
    "DELTA-N1",
    "DELTA-N2",
    "DELTA-N3",
    "DELTA-N4",
    "DELTA-N5",
    "DELTA-N6"
  ],
  "required_postdeploy": [
    "identity: .deploy/release.json deployed_sha=e3467ccb7, version=2.58.245, previous=5621bda8d/2.58.244, dirty_tracked=false, effect=deploy; git rev-parse HEAD == e3467ccb7",
    "service: systemctl is-active admin_bot, NRestarts not growing, journalctl since restart without traceback",
    "http: /healthz 200 (HEAD+GET), /api/health ok, /api/status app_version == 2.58.245",
    "ui pins: served / contains ?v=2.58.245 for /web/app.js and /static assets; Mini App renders",
    "schema/ddl: SQLite schema version unchanged (v48), no new tables/migrations, DDL 0",
    "effective embedding config unchanged: models.embedding_model_name and models.embedding_dim identical to pre-deploy; GET /api/memory/embedding-change pending == null",
    "no swap started: no mca_embedding_index_generations row with config_revision LIKE 'model_swap:%'; live graph_facts_vec dims unchanged",
    "embedding/KNN smoke: one real embed call + KNN self-match on live index returns rows; text-only write still accepted",
    "auth: the 6 /api/memory/embedding-change* routes answer 401 without initData and 403 for non-admin (mounted, not 404)",
    "no secret leak: no API keys in journal/responses, masked secrets intact, git status clean, no .env tracked",
    "disk: python manage.py disk audit + disk cleanup --apply (deploy keep=2), free space reported",
    "rollback ready: 5621bda8d known-good, release_manifest --effect rollback dry-run verified",
    "status: MODEL-SWAP-03/04/05 stay delivered_awaiting_evidence until the agent-owned model switch + rebuild live proof"
  ],
  "reviewer_session": "ses_deecc1995ffeAq5iH91ZBZsbyn"
}
```

- **Кандидат (exact deploy SHA):** `e3467ccb787709650af3f493a88861e60ac51684` (tree `d4f345054`),
  ветка `release/model-swap-2.58.245` (origin совпадает: `e3467ccb7`).
- **Content tip:** `f2a4b6426` (tree `87af386a4`), **product tip:** `21da28821`, **bump tip:** `7aacf17b3` (tree `529973706`).
- **База / откат:** `5621bda8d` (2.58.244, production по каноническому `plans/workflow_state.md`).
- **Авторизация слайса:** `plans/features/embed-identity-compat/evidence/model-swap/review-r2.md`,
  sha256 `bee324f1c21cc94a3b73eb2b29a6e03f76585fae45c8bfa23a349185a8bb7c69` (сверено с файлом на диске),
  verdict **APPROVED_FOR_RELEASE_PREPARATION** на tip `f2a4b6426` (code `21da28821`).
- **Режим:** delta-ревью релиза, не повторная проверка логики слайса. Release-ветка не менялась,
  продукт/тесты не редактировались.

## 1. Линия и состав

- `5621bda8d..e3467ccb7`: **8 коммитов, 0 merge-коммитов**, линейно, fast-forward от базы.
- Коммиты: 6 слайса (`3e079d26e`, `88193c7af` docs, `ba761b74e`, `4aec98f13` docs, `21da28821`, `f2a4b6426` docs)
  + bump `7aacf17b3` + evidence `e3467ccb7`. Docs-коммит `88193c7af` действительно необходим
  (родитель `ba761b74e`); посторонних product-коммитов нет.
- `git diff 21da28821 f2a4b6426` = **только** `evidence/model-swap/implementation-2026-11-25.md`.
- Дерево продукта на точном tip **байт-идентично** проверенному: blob-хеши
  `services/graphrag_rebuild.py 63f63a94`, `services/embedding_control_plane.py 9704c9bc`,
  `web/api/memory_agi.py f8e17e87`, `web/app.js a7087ea0`, `web/index.html 2092802a`,
  `tests/test_embed_model_swap_ux.py e0a0458c` - равны между `21da28821` и `e3467ccb7`.
  Функционального расхождения с проверенным деревом нет.

## 2. Дельта к базе и bump

| Проверка | Результат |
|---|---|
| `5621bda8d..e3467ccb7` | **40 файлов, +2952/-75** = слайс 7 (+2660/-40) + bump 32 (+35/-35) + assembly.md (+257) |
| Вне слайса | только `config/settings.py` (строка версии) и 31 pin-файл; продуктового кода нет |
| Бинарные файлы / .env / секреты / БД / временные / скриншоты | **0** (проверено по `--numstat` и по путям, 0 попаданий secret-паттернов в 2952 добавленных строках) |
| Bump | **32 файла / 35 строк, 0 не-версионных отличий** |
| Byte-proof bump | 27 файлов = замена `2.58.244`->`2.58.245` байт-в-байт; 4 JS = escaped `2\.58\.244`->`2\.58\.245` (длина идентична); `config/settings.py` - ровно 1 из 3666 строк |
| `config/settings.py` | строка 3618 `APP_VERSION = "2.58.245"`, BOM сохранён, CRLF 3665/0 LF, старая клауза сохранена как `Prior (25.11.2026): 2.58.244 - ...` |

## 3. Пины (пересчитаны мной по фактическим байтам)

- `config/settings.py`: `APP_VERSION = "2.58.245"` - совпадает с bump-токеном.
- `plans/docs/param-registry-round1025.meta.md`: `APP_VERSION: 2.58.245`.
- 24 py-пина `APP_VERSION == "2.58.245"` / `'APP_VERSION = "2.58.245"'` в тестах round1025/1026,
  2 инструмента (`ui_mod_acl_m4b2/m4b3_status_e2e.py`; `PROD_VERSION = "2.58.245"`).
- 4 JS-пина escaped `2\.58\.245`; `node --test` 4/4 pass.
- `web/index.html` и `web/app.js` **не содержат литеральных пинов версии**: cache-bust идёт через
  `?v=__APP_VERSION__` (значение подставляется в рантайме), поэтому «UI-пин» проверяется фактом
  отдачи `?v=2.58.245` в postdeploy.
- Устаревших/несовпадающих пинов **0**. Остаточных `2.58.244` в bump-файлах нет (кроме `Prior`-клаузы
  в строке релиз-истории `settings.py`, что и есть задуманная конвенция).

## 4. Manifest dry-run на точном tip

`tools/release_manifest.py --dry-run` в изолированном worktree `e3467ccb7` (seed с production-манифестом
5621bda8d/2.58.244, файл не записан): **rc 0**

```json
{"schema":1,"deployed_sha":"e3467ccb787709650af3f493a88861e60ac51684","version":"2.58.245",
 "previous_sha":"5621bda8dd302c19fa7cda29d84c8541c5d2304a","previous_version":"2.58.244",
 "effect":"deploy","dirty_tracked":false}
```

`--effect rollback --dry-run` - rc 0. `release_branch` в выводе отсутствует только потому, что мой
worktree detached (инструмент берёт `symbolic-ref`); на боевом checkout ветка будет записана.

## 5. Тесты на точном bumped tip

| Прогон | Результат |
|---|---|
| `tests/test_embed_model_swap_ux.py` | **19 passed** (25.6 s), включая Playwright UI 1440/390 |
| Focused embed/generation (10 файлов) | **268 passed** (47.0 s) |
| Version/pin-набор (24 файла) | **855 passed / 5 failed** (77.9 s) - ровно 5 предсуществующих |
| 4 JS version-pin (`node --test`) | **4 pass / 0 fail** |
| `tests/test_release_manifest.py` | **20 passed** |
| `node --check web/app.js` | rc 0 |

## 6. Pre-existing (воспроизведено лично на базе `5621bda8d`)

В отдельном detached-worktree базы те же 5 тестов падают с теми же значениями утверждений:

- `test_canon_twelve_tools` - `assert 18 == 17`;
- `test_forbidden_paths_out_of_diff` и `..._vs_baseline` - те же 4 пути вне allowlist;
- `test_canon_unchanged` - тот же diff списка инструментов;
- `test_secrets_count_28` - `assert 34 == 32`.

Дополнительно на базе падают README-пины (`test_webapp_round108_ui::TestCacheBustAndEsc108::test_app_version_matches_readme`,
`test_hotfix_round1025_cachebust::test_version_bumped_and_matches_readme`) - README содержит `v2.58.174`.
Итог: ни одно из падений не вызвано кандидатом; это долг тестового набора (DELTA-N6).

## 7. Независимый контрпример (мой, не тесты Builder)

Изолированная temp-БД (`DatabaseService` + `sqlite_vec`), seed: ACTIVE-поколение
`gemini-embedding-001`/8 + 4 вектора:

- **Авторизация:** не-admin -> **HTTP 403 permission denied** (реальный `_require_global_admin`, не заглушка).
- **Preview без размерности:** `requires_rebuild=true`, `same_model=false`, `dimension_known=false`,
  `old_dims=8`, **`new_dims=null`** - старая размерность не подставляется (риск F2 закрыт).
- **Preview с `dim=4`:** `new_dims=4`, `dimension_known=true`, причина про несовместимость.
- **Start без размерности:** `{"ok": false, "error": "dimension_required"}`, поколений `1 -> 1`,
  `PRAGMA schema_version 352 -> 352`, новых таблиц **0** - DDL не эмитится, обречённая сборка не стартует.
- **Start для той же модели:** `{"ok": true, "required": false, "reason": "same_space"}`.
- **Маршруты через ASGI:** все 6 `/api/memory/embedding-change*` смонтированы и отвечают **401** без
  initData (не 404) - интеграционный путь реален.
- **Автосмены модели при старте нет:** `start_model_swap` достижим только из admin-POST; ветка swap в
  `maybe_schedule_rebuilds` требует строку поколения с `model_swap:`-маркером, которой в проде нет.

Оговорка: runtime `CREATE VIRTUAL TABLE` теневого vec-индекса - существующий механизм ASAP-3.2,
не новый DDL релиза; «DDL 0» относится к схеме/миграциям.

## 8. Решение по выкатке (первый живой код смены модели)

**Выкладывать точный `e3467ccb7` допустимо** при обязательном postdeploy-гейте: релиз выкладывает
механизм и **не меняет модель/размерность** (конфиг сохраняется, автостарта нет). Реальная смена
модели - отдельное агентское действие после деплоя; live-доказательство MODEL-SWAP-03/04/05 остаётся
`delivered_awaiting_evidence` (не VERIFIED). Preprod-live для 01/02 не выполнялся - это ограничение
фиксируется честно, а не закрывается.

### Обязательные postdeploy-проверки DevOps

1. Identity: `.deploy/release.json` -> `e3467ccb7` / `2.58.245` / previous `5621bda8d`/`2.58.244` /
   `dirty_tracked=false` / `effect=deploy`; `git rev-parse HEAD` = `e3467ccb7`.
2. Сервис: `systemctl is-active admin_bot`, NRestarts не растёт, журнал после рестарта без traceback.
3. HTTP: `/healthz` 200 (GET+HEAD), `/api/health` ok, `/api/status` `app_version == 2.58.245`.
4. UI-пины: отдаваемая `/` содержит `?v=2.58.245` для `/web/app.js` и статики; Mini App открывается.
5. Схема/DDL: schema v48 без изменений, новых таблиц/миграций нет.
6. Effective embedding config не изменился (`models.embedding_model_name`, `models.embedding_dim`
   равны преддеплойным); `GET /api/memory/embedding-change` -> `pending == null`.
7. Смена модели не запущена: нет `mca_embedding_index_generations` с `config_revision LIKE 'model_swap:%'`,
   размерность live `graph_facts_vec` прежняя.
8. Embedding/KNN smoke: реальный embed + KNN self-match на живом индексе; text-only запись принимается.
9. Auth-смоук: 6 маршрутов `embedding-change` дают 401 без initData и 403 не-admin (не 404).
10. Нет утечки секретов: ключей нет в журнале/ответах, маскирование цело, `git status` чист.
11. Диск: `python manage.py disk audit` + `disk cleanup --apply` (deploy keep=2), свободное место.
12. Готовность отката: `5621bda8d`, `release_manifest --effect rollback` проверен.
13. Статусы: MODEL-SWAP-03/04/05 остаются `delivered_awaiting_evidence` до живого доказательства.

## 9. Non-blocking наблюдения

- **DELTA-N1.** Assembly §3: «хвост байт-идентичен» - неточно: заменена вся строка `APP_VERSION`
  (69 957 -> 71 169 байт), старая клауза сохранена как `Prior ...`. Суть (только версия + релиз-клауза)
  подтверждена.
- **DELTA-N2.** Assembly §5: `git diff --check` rc 0 не воспроизводится в этом клоне - rc 2,
  trailing whitespace на CRLF-строке `APP_VERSION`; ровно то же на bump 2.58.243 и 2.58.244.
  Проверка не является валидным гейтом при `core.autocrlf=false`.
- **DELTA-N3.** В assembly manifest dry-run записан на bump-tip `7aacf17b3`, а не на финальном
  `e3467ccb7`. Инструмент берёт SHA из HEAD, поэтому боевой манифест будет корректен; блок стоит
  перегенерировать на деплое (мой прогон на `e3467ccb7` - rc 0).
- **DELTA-N4.** `param-registry-round1025.meta.md` хранит устаревший `HEAD (short): 61d54788f`;
  `run_check()` и тесты это поле не сверяют (проверяется только `APP_VERSION`), и оно устаревает
  после каждого коммита - предсуществующая конвенция.
- **DELTA-N5.** `review-r2.md` не входит в дерево релиза (живёт коммитом `13ad2d71d` вне ветки);
  sha256 `bee324f1...` сверен с файлом на диске - ссылка валидна, но evidence-файл не самоописуем
  внутри ветки.
- **DELTA-N6.** Долг тестового набора: 5 детерминированных предсуществующих падений + 2 README-пина
  (README `v2.58.174`). Не блокирует, но должно попасть в backlog как отдельная задача.

## 10. Ограничения доказательств

- Живой прод не трогался (нет SSH, нет деплоя); production-состояние 2.58.244/`5621bda8d` взято из
  канонического `plans/workflow_state.md`, боевой identity-манифест не читался.
- Browser Use для этого delta не перезапускался: `web/index.html` и `web/app.js` байт-идентичны
  проверенному r2 (blob-хеши выше), поэтому визуальное доказательство r2 применимо к этим же байтам;
  единственная визуальная дельта релиза - строка версии.
- Мутационное тестирование и 8 проб r2 не переисполнялись: дерево продукта идентично, нового риска нет.
