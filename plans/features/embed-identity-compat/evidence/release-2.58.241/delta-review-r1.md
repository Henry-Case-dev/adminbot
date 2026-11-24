# 2.58.241 — независимое дельта-ревью релиза (Reviewer, 2026-11-24)

- **Релиз:** `release/embed-simplify-2.58.241`, слайс `SIMPLIFY` (SIMPL-01..07).
- **База/прод:** `f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9` (2.58.240, tree `85777a31:`).
- **Reviewed candidate (r2):** `87b4c96c698d97cd60477e79d93f50e6126d5b30`
  (`APPROVED_FOR_RELEASE_PREPARATION`, артефакт r1/r2 sha256 `17fa8aab67e87851ae27b401b6dcb66a111624f8ca8494693a3639527d3c4fd7`).
- **Проверенный tip:** `3f42cfdd1f7ed26393ba7b793e86efe7b6f73a4c` (docs-коммит поверх bump).
- **Режим:** read-only, без prod/SSH/LLM/rebuild; собственный временный probe создан и удалён,
  мутации откатаны, tracked-tree чист (`git diff` пуст).

```json
{
  "verdict": "APPROVED_FOR_DEPLOY",
  "candidate": "3f42cfdd1f7ed26393ba7b793e86efe7b6f73a4c",
  "deploy_sha": "3f42cfdd1f7ed26393ba7b793e86efe7b6f73a4c",
  "code_tip": "0d97fec12ca7abd6ac7a61222955afedf66edaa3",
  "content_tip": "c9ef3dfa73b783cc9f84a66cc1f425d76ea61f3f",
  "reviewed_candidate": "87b4c96c698d97cd60477e79d93f50e6126d5b30",
  "base": "f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9",
  "version": "2.58.241",
  "covered_ids": ["SIMPL-01","SIMPL-02","SIMPL-03","SIMPL-04","SIMPL-05","SIMPL-06","SIMPL-07","SIMPL-R1-F1"],
  "lineage": {
    "commits": ["3ffa6f2df","c9ef3dfa7","0d97fec12","3f42cfdd1"],
    "merges": 0,
    "patch_id_commit1": "e08fb75a462dcf7a57eb2d66fe3445353a6a0bde",
    "patch_id_commit2": "c2f3dbf6bced9b203ab78db99388684a8d6ec9d1",
    "patch_ids_equal_to_reviewed_candidate": true,
    "slice_blobs_identical_candidate_vs_release": true,
    "trees": {"base": "85777a31428eb6cfb6ea7a3094b71fa3a9e08826",
              "content": "577d23eefc84fc80f10bc1790fd8f0995438c147",
              "bump": "8e6058e29812a3aa4821f44f68bb9e4fcb5fef33",
              "docs_tip": "853dd3b471034fb297753604d98367ed208dbf6f"},
    "candidate_base_is_ancestor_of_deployed": true
  },
  "diff_scope": {"files": 40, "insertions": 879, "deletions": 169,
                 "slice_files": 8, "version_pin_files": 32,
                 "web": 0, "migrations": 0, "ddl": 0, "flags": 0, "settings_rows": 0},
  "bump_diff": {"files": 32, "insertions": 35, "deletions": 35,
                "version_lines_only": true, "bom_or_eol_churn": false},
  "manifest_dry_run": {"version": "2.58.241", "dirty_tracked": false,
                       "deployed_sha": "3f42cfdd1f7ed26393ba7b793e86efe7b6f73a4c",
                       "previous_sha": null, "previous_version": null},
  "tests": {"passed": 476, "failed": 3, "pre_existing_reproduced_at_base": 3,
            "sets": {"new_file": "10 passed", "targeted_embed": "75 passed",
                     "control_plane_deps": "209 passed", "summary_memory": "79 passed",
                     "graphrag_identity": "83 passed, 2 failed (pre-existing)",
                     "version_pin_guard": "20 passed, 1 failed (pre-existing)"},
            "js_pin_guards": "4/4 OK"},
  "independent_probe": {"scenarios": 9, "passed": 9},
  "mutations": [{"id": "MUT1", "what": "raw model != model_now at :3151", "result": "KILLED"},
                {"id": "MUT2", "what": "read-grace branch disabled (insufficient reads closed)", "result": "KILLED"}],
  "ui_surface_changed": false,
  "blocking_findings": [],
  "non_blocking_findings": ["EMB-241-DR1-N1", "EMB-241-DR1-N2", "EMB-241-DR1-N3", "EMB-241-DR1-N4"],
  "deploy_condition": "Строго по deploy-checklist-2.58.241.md на deployed SHA, с rollback на f7e20e15d; SIMPL-01/02 остаются PENDING до postdeploy-доказательств, VERIFIED — только после них."
}
```

## 1. Происхождение (независимо)

| Проверка | Результат |
|---|---|
| Линейность `f7e20e15d -> 3ffa6f2df -> c9ef3dfa7 -> 0d97fec12 -> 3f42cfdd1` | **PASS**, merge-коммитов **0** |
| patch-id обоих коммитов vs `e67378335`/`87b4c96c6` | **РАВНЫ** (`e08fb75a:`, `c2f3dbf6:`) |
| Блобы 7 файлов слайса на `c9ef3dfa7` vs `87b4c96c` | **ИДЕНТИЧНЫ** (перечислены ниже) |
| `git merge-base --is-ancestor a200b8c9a f7e20e15d` | **rc=0** |
| `git rev-parse origin/release/embed-simplify-2.58.241` | `3f42cfdd1:` — ветка запушена, совпадает с локальной |

Идентичные блобы (candidate = release content tip): `embedding_control_plane.py 7604038f`,
`summary_memory.py 6cf5a3e0`, `llm_client.py a79bd5f9`, `test_embed_identity_compat.py 8a032c0c`,
`test_embed_identity_compat_restart_legacy.py 94051642`, `test_p0_embed_admission_msi.py f55db740`,
`test_embed_simplify_2026_11_24.py 42b7bdd4`. Вывод: ревью r2 применимо к релизу дословно,
различие с кандидатом — только 32 version-pin файла.

## 2. Bump и границы дельты

- `c9ef3dfa7..0d97fec12`: **32 файла, +35/-35**; пофайлово 1/1 (2/2, 3/3 у multi-pin), только строки
  версии `2.58.240 -> 2.58.241` (`APP_VERSION`, пины тестов/JS/утилит, meta.md). **Нет** BOM/EOL
  churn: фильтр `\uFEFF`, `No newline`, `+\r` — 0 совпадений; `config/settings.py` — ровно 1 строка.
- `f7e20e15d..0d97fec12`: **40 файлов, +879/-169** = 8 файлов слайса + 32 пина; ничего иного.
- `web/*`, `migrations/*`, `services/database.py`, `graphrag_rebuild.py`, `mca_retrieval_context.py`,
  `llm_probe.py`, `direct_*`, `chat_clock.py`, `tool_router.py` — **байт-идентичны** базе.
- Content-коммиты `config/settings.py`, `web`, `migrations` **не трогают** (пустой diff).
- `0d97fec12..3f42cfdd1`: только 2 evidence-файла (+315), кода нет.
- `git diff --check f7e20e15d..HEAD` — **rc=0**.

## 3. Manifest

На `3f42cfdd1`: `version=2.58.241`, `dirty_tracked=false`, `deployed_sha=3f42cfdd1:`,
`previous_sha=null`, `previous_version=null`. Причина `null` проверена по коду:
`previous_release()` читает `.deploy/release.json`; в чистом checkout файла **нет**, `.deploy/`
в `.gitignore` (строка 17). `tracked_dirty()` по коду игнорирует untracked. На production
файл существует (`f7e20e15d`/2.58.240 — preflight чеклиста), поэтому `--effect deploy` обязан
записать `previous_sha=f7e20e15d:`; это проверяемо в §2 чеклиста. Локальный `null` — не дефект.

## 4. Тесты (сам, на точном bump-tip, `.venv` + worktree)

| Набор | Результат |
|---|---|
| `test_embed_simplify_2026_11_24.py` | **10 passed** |
| identity_compat + restart_legacy + admission_msi + 503_failover + simplify | **75 passed** |
| control_plane_asap4 + fallback_slots + llm_client + embed_meta_wire + evol010 | **209 passed** |
| `test_summary_memory.py` | **79 passed** (повторный прогон; см. N2) |
| graphrag_identity + rebuild_asap32 + asap5_recovery + asap6_gen + mca07 | **83 passed, 2 failed** |
| `pytest tests -k app_version` | **20 passed, 1 failed** |
| JS-пины hotfix7/8/9/10 | **4/4 OK** (`APP_VERSION = "2.58.241"`) |
| Итого | **476 passed / 3 failed** — совпадает с заявленным |

Три падения **воспроизведены на базе `f7e20e15d`** (отдельный worktree, тот же интерпретатор):
`test_graphrag_rebuild_asap32::test_not_serviceable_warning_coalesced`,
`test_asap5_graphrag_recovery::test_warning_coalesced_not_repeated`,
`test_webapp_round108_ui::TestCacheBustAndEsc108::test_app_version_matches_readme`
(`AssertionError: 2.58.240` — README не содержит `v<APP_VERSION>` уже на базе). Все три —
pre-existing, к слайсу не относятся (файлы тестов и их продуктовый код байт-идентичны).

## 5. Независимый counterexample (собственный probe, 9/9 passed)

На реальной временной SQLite+sqlite-vec через существующий harness, но со **своими** входами:

1. **Legacy ACTIVE без MSI + namespace-модель** (`google/gemini-embedding-001`,
   `"  GEMINI-Embedding-001  "`, `models/gemini-embedding-001`) против configured
   `gemini-embedding-001`: `insufficient`, `action != controlled_migration`, чтение **открыто**,
   запись/`_vec_write_allowed` **закрыты**, compat-пауз **0**.
2. **Границы, которые обязаны блокироваться:** `text-embedding-004`, `gemini-embedding-002`,
   `gemini-embedding-001-v2` -> `incompatible/identity_changed/controlled_migration`, чтение закрыто;
   `dims = live+4` -> `dimension_changed`, чтение закрыто.
3. **Провайдер/ключ — не пространство:** ACTIVE-строка с `models/gemini-embedding-001` (MSI выводим),
   смена base_url + чужой `conn_now` -> `compatible`, serviceable, запись открыта; MSI не зависит
   от ключа, per-key fingerprint различает ключи.
4. **`insufficient` не паузит уже идущую сборку:** job остаётся `running`, `_compat_paused_jobs == []`,
   символов `_pause_rebuild_under`/`_PAUSED_BY_COMPAT` в модуле нет; доказанный `incompatible`
   тоже не паузит/не отменяет job (controlled migration).

## 6. Мутации (обязаны умирать; откат подтверждён)

| ID | Мутация | Результат |
|---|---|---|
| MUT1 | `:3151` возвращён к `model != str(model_now)` | **KILLED**: все 3 namespace-варианта -> `incompatible` |
| MUT2 | ветка чтения при `insufficient` отключена (`False and ...`) | **KILLED**: чтение стало `False` |

После каждой: `git checkout -- <file>`, `git status` — только мой untracked probe (затем удалён),
`git diff` пуст. Tracked-tree чист, probe закрыт.

## 7. Оценка live-gate: доказательство на 2.58.240 ДО кода

**Приемлемо для деплоя, при жёстком postdeploy-подтверждении.** Основания:
1. Доказательство `vmq-env/verify-2026-11-24.md` фиксирует **внешнюю среду и данные**, которые
   кандидат не меняет: NanoGPT primary + 2 Google fallback, `gemini-embedding-001`/3072, реальные
   HTTP 200, `graph_facts.id=40067` (+1), KNN rank 1/cosine 0.7988, schema 48. Конфиг/ключи/сеть,
   DDL, флаги и `web/*` в дельте отсутствуют.
2. В текущем прод-состоянии ACTIVE-строка имеет выводимый MSI (`model=gemini-embedding-001`,
   dims 3072, `preprocessing=casefold-strip-v1`, fingerprint воспроизводится), поэтому и база, и
   кандидат резолвят **`compatible`**; новая ветка `insufficient` на этих данных не активируется.
   Самый рискованный новый путь (legacy namespace / insufficient-чтение) проверен тестами и моим
   probe, но не прод-данными — это остаточный риск, закрываемый чеклистом.
3. Отдельной preprod-среды нет; «прогнать кандидат live до деплоя» означало бы запустить его на
   production без подготовленного rollback-протокола — то есть деплой де-факто. Чеклист даёт более
   сильную проверку: реальный embed 3 ног, запись +1 без rebuild, semantic read, §7 grep — уже на
   развёрнутом SHA, с немедленным откатом.
4. Поэтому live-статус `SIMPL-01/02` = **PENDING** до postdeploy-доказательств; `VERIFIED` — только
   после них. Это соответствует r2.6 и PET_PROJECT (без owner-QA).

## 8. Findings

Блокирующих нет.

| ID | Класс | Суть | Disposition |
|---|---|---|---|
| EMB-241-DR1-N1 | BACKLOG_ONLY (procedural) | `review-r1.md` (r1/r2) — untracked файл worktree кандидата; в релизе/каноническом checkout отсутствует, воспроизводим только по записанному sha256 (совпал). | Не блокирует: эквивалентность патчей и мои прогоны подтверждают ревью; зафиксировать артефакт в planning-checkout отдельно. |
| EMB-241-DR1-N2 | BACKLOG_ONLY (test-infra) | Первый прогон `test_summary_memory.py` завис в teardown фикстуры (`db`, `loop.run_until_complete(d.close())`), повтор — 79 passed/9.44 s. `services/database.py` в дельте не менялся. | Не блокирует; наблюдать флейк, не связывать со слайсом (статус: environmental, base не воспроизводил). |
| EMB-241-DR1-N3 | BACKLOG_ONLY (accepted risk) | `_canonical_model_name` схлопывает любой `a/b` до `b`: разные модели с одинаковым basename в разных namespace неразличимы. | Принято r2/accepted-RFL и owner §1; live-проверка 3 ног в чеклисте. Кандидат на канареечный тест позже. |
| EMB-241-DR1-N4 | BACKLOG_ONLY (pre-existing) | README не содержит актуальный `v<APP_VERSION>` (`v2.58.34`), из-за чего version-pin тест красный и на базе. | Не блокирует; отдельная задача документации. |

F2 (`<= 1` в `test_p0_embed_admission_msi.py:362`) — прежний backlog, не менялся.

## 9. Точное условие деплоя

1. **Деплоить `3f42cfdd1f7ed26393ba7b793e86efe7b6f73a4c`** (tip ветки; code-эквивалент
   `0d97fec12ca7abd6ac7a61222955afedf66edaa3` — допустим, если политика требует деплой без
   docs-коммита; выбранный SHA зафиксировать в manifest/identity). Rollback — `f7e20e15d`.
2. Preflight по чеклисту: HEAD `f7e20e15d`, tracked dirty 0, health 200/2.58.240, schema 48/130,
   `.deploy/release.json = f7e20e15d`; pre-deploy backup с `quick_check=ok` и sha256.
3. Checkout выбранного SHA, tree `853dd3b4:` (для `3f42cfdd1`), dirty 0; `web/migrations/
   database/graphrag_rebuild` в дельте — 0; manifest `--effect deploy` ->
   `previous_sha=f7e20e15d`, `version=2.58.241`; затем restart.
4. Постдеплой **на этом SHA** обязателен: health local+public 2.58.241; identity
   `verified_deployed`; schema 48/130; `web/app.js` sha256
   `d97fca59a05b10ecc96a8684f55a66494ad0ab6ec47f6ae01bc45fa6c77b807a`; реальный embed по 3 ногам
   (`ok=true`, dims 3072); одна запись «remember» (+1 `graph_facts`/`graph_facts_vec`, вектор 3072,
   **без** rebuild и без pause); semantic search (rank 1, cosine воспроизводим); §7 grep
   (`incompatible`/`rebuild required` — только при реальной смене модели; `auth_failed` — 0);
   disk audit/cleanup.
5. Любое расхождение (не `compatible`, rebuild/pause, провал embed, identity/schema/health) —
   **rollback на `f7e20e15d`**, `SIMPL-01/02` не переводятся в VERIFIED. До полного §4-§7
   релиз = deployed, но не VERIFIED.

## 10. Границы доказательств

Prod/SSH/LLM/сеть не использовались; live-поведение кандидата не исполнялось (см. §7).
Тесты — реальная SQLite+sqlite-vec с подменяемым hot-конфигом; сетевые ноги не вызывались.
`web/*` не менялся, поэтому визуальный Playwright/Browser Use-гейт к дельте неприменим.
Итог действителен для точных SHA из JSON: `3f42cfdd1:` / `0d97fec12:` / `c9ef3dfa7:` / `87b4c96c:`.