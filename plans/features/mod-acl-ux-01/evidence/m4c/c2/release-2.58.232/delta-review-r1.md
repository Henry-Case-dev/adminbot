# Release 2.58.232 - delta-review r1 (MOD-ACL-UX-01 M4C C2)

- **Дата/время:** 2026-11-22 12:31 +12:00 (2026-11-22 00:31 UTC).
- **Роль:** независимый Reviewer, delta-ревью релиза перед деплоем. Код, тесты, карта, `progress_scope.json` и `workflow_state.md` не изменялись; артефакт - единственный коммит этой полосы.
- **Границы:** без production/SSH/БД/LLM/live Telegram. Использован существующий release-worktree `.../mod-acl-ux-01-1e46be007668-266578a9` (read-only для продукта); новый worktree не создавался.
- **Итог: `APPROVED_FOR_DEPLOY`.** Продуктовых/critical блокеров нет; 3 non-blocking (TypeError матрицы - harness-only; неточные sha256 review/contract в assembly/runbook; `[object Object]` в detail-строке ошибок preview - косметика, основной title/hint верны), 1 существующий backlog (`BL-REL-229-01`). Деплой не выполнялся, VERIFIED не заявляется.

## Вердикт (JSON)

```json
{
  "schema": "release-delta-review-r1",
  "release": "2.58.232",
  "feature": "MOD-ACL-UX-01 M4C C2",
  "verdict": "APPROVED_FOR_DEPLOY",
  "branch": "release/mod-acl-m4c2-2.58.232",
  "reviewed_branch_tip": "462568ed7662cf5786a543bce8ecb6618e073c87",
  "reviewed_content_tip": "0fcba327fab8111c666501ff75d00f4c3dcefae0",
  "base_rollback": "7a4d5724da04fd34821584717d63657f6fc53a50",
  "base_version": "2.58.231",
  "c2_candidate": "e20f58204a9ebc377a4c061c475f4edb61777f19",
  "c2_candidate_base": "d86bf66d408266c928e24714c2f5779a4ddf8ebe",
  "cherry_picks": [
    "9b677267d9b01a033fe4c43ff20fe244706124e8",
    "3f39e74687562b4304b31017fdc3df19337cd0ad",
    "946cb74583c5577a8c26d65100eeb0ac928fa4b4",
    "535d88f257fb03b398200fe1677ae967ff4ce1fd",
    "fc7c6d4b63b3717593ac8c10cb543896d7dc2a3c"
  ],
  "cherry_pick_patch_ids": {
    "9b677267d": "49470d53215d68be77a1b324faa4ee078c837c77",
    "3f39e7468": "001068a21641d078a09b8d99d9e11de0199decc9",
    "946cb7458": "ac1104dc12ce6006d2d2fd64db66c6fb958a83ae",
    "535d88f25": "67ef6a342b4be4cc431054b76ab0e4db8926ff2e",
    "fc7c6d4b6": "4eac2f8e7350366d6e1da39e9d3db7b76270b770"
  },
  "patch_id_method": "git show --pretty=format: <commit> | git patch-id --stable (diff-only); 5/5 identical to the feat/mod-acl-m4c2 originals",
  "commits_in_range": 7,
  "merges_in_range": 0,
  "product_bytes_identical_to_c2_candidate": true,
  "product_files_compared": [
    "services/access.py",
    "services/access_errors.py",
    "services/access_preview.py",
    "services/chat_params.py",
    "services/roles.py",
    "web/api/access.py",
    "web/app.js",
    "web/index.html",
    "web/static/app.css",
    "tests/test_webapp_access_effective.py",
    "tests/js/mod_acl_ux_m4c2_preview_test.js",
    "tests/js/mod_acl_ux_m4c2_admins_seed_test.js",
    "tools/ui_mod_acl_m4c2_preview_e2e.py"
  ],
  "version": "2.58.232",
  "schema_ddl": "48 / 0",
  "write_decorators": {
    "before": 9,
    "after": 9,
    "write_paths_unchanged": true,
    "new_routes": [
      "GET /api/access/effective",
      "GET /api/access/chats/{chat_id}/param_permissions",
      "GET /api/access/chats/{chat_id}/admins"
    ]
  },
  "unchanged_blobs_base_eq_content_eq_tip": {
    "web/api/routes.py": "2f0ff2ab1a7e1ae452dbf1bbd9d90221541aa438",
    "web/api/deps.py": "509b387d4894dda8575b6d36ab307e6fbb2a848c",
    "services/permissions.py": "e20d46ebf1591bfa4f1c9df622d6babcb33d7ccb",
    "services/pg_db.py": "00c641333703fe28c6bb75819d17cb3fefeb4f4a",
    "services/param_catalog.py": "7968478ec929083aa6aede4a628372fb03e4bd40",
    "services/config_cache.py": "b0dc9bf4b277db5151a90eb45af3819a217ffb99",
    "services/database.py": "ecc2e0243e54f5c1c0835027d6e28c7fb4d977e7"
  },
  "reviewed_references": {
    "review": {
      "commit": "a4d3ce033",
      "path": "plans/features/mod-acl-ux-01/evidence/m4c/c2/review-r1.md",
      "blob_sha1": "c9623a4c4314d0bb7a54942a4e16dc9274bd43ba",
      "bytes": 34191,
      "sha256": "e3cfdef147f3530c68df3ad63aea6c66a88942a0c616c3fafd87516e661a0544"
    },
    "contract": {
      "commit": "a4d3ce033",
      "path": "plans/features/mod-acl-ux-01/evidence/m4c/c2-contract-2026-11-22.md",
      "blob_sha1": "59192a6b6dac1f9dd1fb5d9c46acd9962e348e34",
      "bytes": 73195,
      "sha256": "4db672d7a9ba6cc804cdc4e91c3d80de97068ef46f6aa2fa950e3dfadb3aa1ea"
    },
    "assembly_sha256_note": "assembly.md/runbook list different sha256 for review/contract; see REL232-F2. Commit+path+blob SHA-1 and content were verified."
  },
  "map_rows": {
    "MAC-S8-520": "PENDING (deploy/live-data binding; not VERIFIED)",
    "MAC-S8-PREV-01": "PENDING (deploy/live-data binding; not VERIFIED)",
    "MAC-S8-523": "PENDING C3 (out of C2)",
    "MAC-S8-505": "PENDING C3 (out of C2)",
    "MAC-S8-522": "VERIFIED (C1 read binding 2.58.229, unchanged)",
    "MAC-AC-13": "VERIFIED (C1 page, unchanged)"
  },
  "covered_ids": [
    "MAC-S8-520",
    "MAC-S8-PREV-01",
    "MAC-S8-523 (scope split to C3)",
    "MAC-S8-505 (scope split to C3)",
    "MAC-S8-522 (C1 read unaffected)",
    "MAC-AC-13 (C1 page unaffected)",
    "BL-M4C-PREVIEW-FAILOPEN (closed, no reopen)"
  ],
  "tests": {
    "python_c2": "tests/test_webapp_access_effective.py -q -> 124 passed, 1 warning, 15.27s",
    "python_c1": "tests/test_webapp_access_matrix_read.py -q -> 17 passed, 1 warning, 4.76s",
    "focused_10file": "334 passed, 2 failed, 23.28s; same 2 node IDs on base 7a4d5724d (2 failed, 4.70s)",
    "pin_guard_24file": "856 passed, 4 failed, 71.97s; same 4 node IDs on base 7a4d5724d (4 failed / 75 passed)",
    "node_c2": "MOD-ACL-UX-M4C2-PREVIEW-OK rc=0; MOD-ACL-UX-M4C2-ADMINS-SEED-OK rc=0",
    "node_c1": "MOD-ACL-UX-M4C1-ROLES-PAGE-OK rc=0; METHODS-DUP-KEYS-OK blocks=10 keys=1761 rc=0",
    "js_pins": "4/4 rc=0 (2.58.232)",
    "playwright_c2": "tools/ui_mod_acl_m4c2_preview_e2e.py -> PASS: 0 failure(s); 6 viewports + in-flight admins 1440/1280",
    "playwright_c1": "tools/ui_mod_acl_m4c1_roles_e2e.py -> PASS: 0 failure(s)",
    "b1_b2_b3": "B1 138/0; B2 92/0; B3 131/0 (8 screenshots)",
    "syntax": "py_compile changed Python rc=0; node --check web/app.js rc=0",
    "version_profile": "APP_VERSION AST = 2.58.232; settings.py UTF-8 BOM + 3645 CRLF; no live 2.58.231 pin outside plans/docs/settings"
  },
  "ui_round1025_matrix_typeerrors": {
    "id": "REL232-F1",
    "blocking": false,
    "classification": "STUB_ONLY / NOT_A_PRODUCTION_DEFECT",
    "count": 3,
    "viewports": ["390x844", "430x932", "768x1024"],
    "stack": "TypeError: Cannot read properties of undefined (reading 'length') at previewResourceSuggestions (web/app.js:33749)",
    "base": "7a4d5724d: 131 failures, 0 TypeError",
    "candidate": "2.58.232: 134 failures, +3 console/pageerror",
    "matrix_counts_source": "test-output/ui-round1025-matrix.txt in the assembly evidence (Builder run); the Reviewer did not re-run the full matrix, only the discriminating probe below",
    "cause": "tools/ui_round1025_matrix.py _stub_for() returns {} for the unstubbed /api/roles/tree (line 298) and fulfills 200 (line 2127); web/app.js:33749 reads t.sections.length when t is truthy",
    "real_endpoint": "web/api/routes.py:3594-3655 always returns {sections: [...], actions: [...]}; 404/503 are raised, never a 200 object without sections",
    "only_assignment": "web/app.js:32887 roleEditor.tree = tree from GET /api/roles/tree; no other producer of {}; applyTree tolerates missing sections (tree.sections || []), so the stub object survives",
    "independent_probe": "Same candidate build, 390x844: tree {} -> pageerror at 33749 and roles page not mounted; tree {sections:[...], actions:[...]} -> roles page mounted, 3 suggestions, 0 errors",
    "optional_fix": "String(t && t.sections ? t.sections.length : 0) + regression assertion; not required for this deploy"
  },
  "preview_error_detail_artifact": {
    "id": "REL232-F3",
    "blocking": false,
    "severity": "low",
    "classification": "candidate-caused UI error-detail formatting; primary title/hint correct",
    "evidence": "plans/features/mod-acl-ux-01/evidence/m4c/c2/shots/preview-error-403.png and preview-error-503.png (c4; web/app.js|index.html|app.css bytes identical to this candidate)",
    "cause": "web/api/access.py raises detail={code,message}; web/app.js api() passes the object to ApiError; accessErrorPayload does String(e.message) -> [object Object]; web/index.html:11973 renders preview.error.message",
    "impact": "unreadable raw detail line in 403/404/422/503 preview error (and 403 toast); title/hint and retry stay correct; no data/security impact",
    "fix": "normalize object detail in accessErrorPayload (message/code) or hide the raw line for object detail; add node/e2e assertion that preview error text has no '[object Object]'",
    "disposition": "BACKLOG_ONLY / focused fix in C3 or next patch; not a deploy veto"
  },
  "blocking_findings": [],
  "nonblocking_findings": ["REL232-F1", "REL232-F2", "REL232-F3"],
  "backlog": ["BL-REL-229-01 (existing, tab strip 390/320)", "C2-R1-5", "C2-R1-6"],
  "verdict_not_claimed": "no VERIFIED, no deployed-byte/live-data binding, no production preflight in this lane",
  "proof_limitations": [
    "No SSH/production DB/live TMA/LLM/deploy.",
    "Playwright and Browser Use ran against the local deterministic stand with API stubs and TMA_STUB; production semantics are not claimed.",
    "Production preflight 6.4 and deployed-byte binding are deploy-stage and were not executed here.",
    "manifest-dry-run.json is captured on the content/bump tip 0fcba327f, not on the docs tip; the runbook requires the deploy-time manifest at the actual HEAD.",
    "C1 18 rows stay bound to deployed 2.58.229; this delta does not re-bind them live and does not downgrade them.",
    "Formal requirements_gate review at the release SHA is mechanically red (candidate-bound C1 evidence at 94e227a2c + 10 pending C2/C3 rows); this is not a new semantic C2 failure and does not change the map."
  ]
}
```

## 1. Lineage и состав

| Проверка | Команда | Результат |
|---|---|---|
| base - предок tip | `git merge-base --is-ancestor 7a4d5724d 462568ed7` | rc=0 |
| 5 cherry-pick'ов | `git log --oneline 7a4d5724d..462568ed7` | `9b677267d`, `3f39e7468`, `946cb7458`, `535d88f25`, `fc7c6d4b6` |
| patch-id 5/5 | `git show --pretty=format: <c> \| git patch-id --stable` | `49470d53`, `001068a2`, `ac1104dc`, `67ef6a34`, `4eac2f8e` - совпадают с originals |
| merges | `git rev-list --count --merges 7a4d..tip` | **0**; всего 7 коммитов (5 C2 + bump + docs) |
| content/bump | `git show --stat 0fcba327f` | **32 файла, 35/35**; `config/settings.py` 1/1 |
| docs | `git show --stat 462568ed7` | 24 evidence-файла, 2952 вставки; продукт не меняется |
| C2 bytes | `git diff --name-only e20f58204 0fcba327f -- <13 files>` | **пусто** |
| bump parent | `git rev-parse 0fcba327f^` | `fc7c6d4b6` |
| docs parent | `git rev-parse 462568ed7^` | `0fcba327f` |

**Важно:** `e20f58204` не является предком tip (это feat-ветка), поэтому эквивалентность проверена по перечню C2-файлов, а не по ancestry. Два файла (`services/embedding_control_plane.py`, `tests/test_p0_embed_503_failover.py`) отличаются от `e20f58204`, но **байт-идентичны базе 7a4d5724d** (это изменения 2.58.230/231, уже входящие в базу 2.58.231), к C2 не относятся.

## 2. Продуктовые инварианты

- `web/api/routes.py`, `web/api/deps.py`, `services/permissions.py`, `services/pg_db.py`, `services/param_catalog.py`, `services/config_cache.py`, `services/database.py`, `migrations` - blob'ы базы, content-tip и tip совпадают; `database.py` не менялся -> schema **48 / DDL 0**.
- `access_router`: было 7 GET + 9 write = 16; стало 10 GET + 9 write = 19. Новые только три GET; набор write-путей (post/put/delete) **идентичен**.
- Второго ACL нет: `services/access_preview.py` импортирует `services.access`, `services.chat_params`, `services.roles`, `services.permissions`, `param_catalog`; `from web` отсутствует; собственных `def can_view_param/can_edit_param/effective_matrix/requires_permission` нет (проверено тестом и чтением).
- Read-only: в `access_preview.py` нет `INSERT/UPDATE/DELETE/DDL/.execute`; единственный SQL - `SELECT ... FROM param_permissions` (`services/access.py`) и `SELECT ... FROM chat_admins` (`access_preview.py`); `read_chat_params_strict` не обновляет runtime-кэш.
- `APP_VERSION` = 2.58.232 (AST и строка); `settings.py` сохраняет UTF-8 BOM + 3645 CRLF; 4 JS-pin-файла читают `2\.58\.232`; живых пинов `2.58.231` вне plans/docs/settings нет.

## 3. `ui_round1025_matrix` и +3 TypeError (REL232-F1)

**Классификация: harness-only, не production-дефект, не блокер.**

- Матрица (по `test-output/ui-round1025-matrix.txt` assembly; полный прогон Reviewer не повторял): base `7a4d5724d` - **131 failure, 0 TypeError**; candidate - **134**, ровно **+3** `console/pageerror` на 390x844 / 430x932 / 768x1024, стек `web/app.js:33749` (`previewResourceSuggestions`).
- `tools/ui_round1025_matrix.py`: `_stub_for()` возвращает `{}` для любого незастабленного endpoint'а (строка 298), а route-fulfill отдаёт **200** (строка 2127). `/api/roles/tree` в матрице не застаблен -> `roleEditor.tree = {}`.
- `web/app.js:33749`: `String(t ? t.sections.length : 0)`; для `{}` это `undefined.length`. Это единственное чтение без array-guard в данном computed.
- Реальный endpoint `GET /api/roles/tree` (`web/api/routes.py:3594-3655`) **всегда** возвращает `{sections: [...], actions: [...]}`; при отсутствии роли - 404, при недоступном PG - 503; ветки «200 без sections» нет.
- Единственный производитель `roleEditor.tree` - `openRoleEditor` (`web/app.js:32887`) после этого GET; `applyTree` терпит отсутствие `sections` (`tree.sections || []`), поэтому stub-объект `{}` доживает до computed. Другого пути получить truthy-объект без `sections` в UI нет.
- **Независимый дискриминирующий прогон** (тот же build, Playwright, 390x844, `#/access/roles`, локальный стенд):
  - stub `/api/roles/tree = {}` -> `pageerror` на 33749, roles-page не монтируется;
  - stub = `{sections: [...], actions: [...]}` -> roles-page монтируется, 3 suggestion, **0 ошибок**.
- Итог: ошибка воспроизводится только синтетическим `{}`; при реальной форме ответа её нет. Полезный, но необязательный guard: `String(t && t.sections ? t.sections.length : 0)` + regression-assertion. В текущем кандидате код не переписывался (иначе инвалидируется принятый кандидат).

## 4. Тесты (самостоятельный прогон на tip)

Все команды выполнены в release-worktree на `462568ed7`, Python 3.12.0 / pytest 9.1.1, Node v24.16.0; артефакты e2e/B-прогонов перенаправлены в temp, tracked evidence не менялись.

| Батч | Результат |
|---|---|
| C2 Python | **124 passed**, 1 warning (15.27 s) |
| C1 Python | **17 passed**, 1 warning (4.76 s) |
| focused 10 файлов | **334 passed, 2 failed** (23.28 s); те же 2 node ID на базе `7a4d5724d` (2 failed, 4.70 s) |
| pin-guard 24 файла | **856 passed, 4 failed** (71.97 s); те же 4 node ID на базе `7a4d5724d` (4 failed / 75 passed) |
| node C2 | preview + admins-seed: rc=0 |
| node C1 | roles-page + dup-keys: rc=0 |
| JS-версии | 4/4 rc=0 |
| Playwright C2 | **PASS: 0 failure(s)**; 6 viewport'ов + in-flight `/api/admins` |
| Playwright C1 | **PASS: 0 failure(s)** |
| B1/B2/B3 | **138/0, 92/0, 131/0** (B3 8 screenshots) |
| Синтаксис | `py_compile` rc=0; `node --check` rc=0 |

Pre-existing: `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`, `test_webapp_hubs_matrix_ui.py::TestReviewerMinorsR1R4::test_r4_custom_modules_removed`; pin-guard: `test_tool_coordinator_round1026.py` (2) + `test_unified_image_request_round1026.py` (2) - все воспроизведены на базе, в зачёт кандидата не идут.

## 5. UI: Playwright + Browser Use

- **Playwright** (независимый прогон `tools/ui_mod_acl_m4c2_preview_e2e.py`): preview внутри «Фактические гейты»; admin `section.access` -> allowed (role + ceiling); custom `section.access` -> mixed («Частично», не «Запрещено»); moderator chat view allowed / edit denied; local_admin edit allowed; DM owner allowed; no-actor; 401/403/404/422/503 - раздельные сообщения, 503 -> «временно недоступен», не denied; 403 -> «недоступно», не denied; 0 POST/PUT/DELETE из preview.
- **Browser Use** (реальный Chrome через CDP, локальный стенд, `TMA_STUB`): 1440x900, 1280x800, 390x844, 320x568. Проверено: preview в gates; иерархия и подписи читаемы; admin allowed и custom_access mixed с двумя слоями (label/decision/reason/required/matched/guard/consumers), guard переносится (`overflow-wrap`), нет обрезания; форма на mobile стекается в одну колонку; `select/input/button` -> 44 px; page h-scroll = 0; result-карточки не создают вложенных скроллов; 639 suggestions на desktop.
- **Новый non-blocking дефект (`REL232-F3`):** в error-состояниях preview (403/503, а также 404/422) detail-строка показывает `[object Object]`: `web/api/access.py` отдаёт `detail={code,message}`, `api()` кладёт объект в `ApiError.message`, `accessErrorPayload` делает `String(e.message)`, шаблон `web/index.html:11973` печатает его. Title/hint при этом корректны и различимы, retry работает; это косметика, не data/security. Скриншоты c4 `preview-error-403.png`/`preview-error-503.png` (байты web идентичны кандидату) подтверждают. Рекомендуемый focused fix: нормализовать object-detail в `accessErrorPayload` (message/code) или не печатать raw-строку; добавить node/e2e assert на отсутствие `[object Object]`. В текущем кандидате не правил (approved bytes), блокером не считаю.
- **Соседний дефект (pre-existing):** на 390 px tab-strip «Фактические гейты» шире контейнера (`scrollWidth 378 / clientWidth 353`), третий таб обрезан на ~6 px; на 320 - `378 / 283`; внутри полосы есть горизонтальный скролл, page h-scroll = 0, touch 44. Это уже зафиксировано как **`BL-REL-229-01`** (C1, visual polish), не вызвано C2 и не блокирует. Нового backlog-ID не создаю (дедупликация).
- Ограничение: error/degraded-состояния (403/503) визуально проверены Playwright-сценариями в этом прогоне и Browser-Use-скриншотами c4 с **байт-идентичными** `web/app.js|index.html|app.css`; live TMA/production PostgreSQL не использовались.

## 6. Manifest/runbook/preflight

- `manifest-dry-run.json`: exit 0; `version=2.58.232`, `previous_sha=7a4d5724d`/`2.58.231`, `dirty_tracked=false`, `deployed_sha=0fcba327f` (content tip). Это ожидаемо: dry-run снят на content tip; `manifest` в артефакте сам пишет, что deploy-time manifest должен фиксировать **фактический HEAD**, а runbook §2.5/§3.4/§3.6 требует сравнить `git rev-parse HEAD` с manifest и проверить, что `git diff --name-only 0fcba327f..HEAD -- services web config tests tools` пуст (docs-коммит допустим). Продуктовые байты от этого не меняются.
- Runbook содержит: preflight read-only `bot_roles`/`bot_admins` (4 built-in / 3 назначения / 0 custom `section.access`; custom -> S1 stop), backup keep=2, restart, local/public `/healthz`, version, identity (`verified_deployed`), schema 48/DDL 0, `NRestarts`, journal, settings/prompt digests, served bytes `?v=2.58.232`, disk audit/cleanup, C2 read-only matrix, no live-chat/LLM, SCN-01 RFL, rollback `7a4d5724d`.
- Rollback: `7a4d5724d` (2.58.231, schema 48, DDL 0); данных/DDL/флагов не меняется.
- Preflight/деплой в этой полосе **не выполнялись**; проверка 6.4 и deployed-byte binding остаются deploy-stage.

## 7. Точность evidence (REL232-F2, non-blocking)

Assembly §header и runbook §1 указывают sha256 review/contract, которые **не совпадают** с фактическими blob'ами:

| Артефакт @ `a4d3ce033` | Заявлено в assembly/runbook | Фактически (git blob) |
|---|---|---|
| `review-r1.md` | sha256 `7c2f51f0...ac8b7`, 34191 B | blob `c9623a4c4...`, **34191 B**, sha256 `e3cfdef147f3530c68df3ad63aea6c66a88942a0c616c3fafd87516e661a0544` |
| `c2-contract-2026-11-22.md` | sha256 `0b9fdcef...533cf`, 74117 B | blob `59192a6b6...`, **73195 B**, sha256 `4db672d7a9ba6cc804cdc4e91c3d80de97068ef46f6aa2fa950e3dfadb3aa1ea` |

Проверено: у review 4 исторических blob'а, у contract 1; ни один не даёт заявленный sha256 (варианты LF/CRLF/BOM/UTF-16 и git-blob-хедер также не совпадают). Заявленные **blob SHA-1** (`c9623a4c4...`, `59192a6b6...`), commit/path и размер review совпадают, содержимое review (addendum_c4 `APPROVED_FOR_RELEASE_PREPARATION`) и contract прочитано; approval-binding не повреждён. 74117 = 73195 + 922 (CRLF-вариант contract), т.е. число, вероятно, снято с CRLF-копии; hash всё равно другой.

**Влияние:** только evidence accuracy; продукт/тесты/деплой не затрагиваются. **Не использовать** заявленные sha256 как precondition; использовать значения из этой таблицы либо проверять commit+path+blob SHA-1. Рекомендуется поправить два поля в assembly/runbook при следующем docs-touch. Блокером не считаю (не связано с acceptance-контрактом, не регрессия кандидата, не security/data).

## 8. Findings

| ID | Severity | Статус | Суть | Disposition |
|---|---|---|---|---|
| `REL232-F1` | low | open | +3 TypeError матрицы только на stub `{}`; реальный endpoint всегда отдаёт `sections` | BACKLOG_ONLY (optional guard), не блокер |
| `REL232-F2` | low | open | sha256 review/contract в assembly/runbook не совпадают с blob'ами; commit/path/blob SHA-1 верны | non-blocking evidence accuracy; поправить при docs-touch |
| `REL232-F3` | low | open | `[object Object]` в raw detail-строке preview-ошибок 403/503 (404/422); title/hint верны; кандидат-причина - dict-detail + String(e.message) | BACKLOG_ONLY, focused fix в C3/next patch |
| `REL232-N3` | trivial | observation | `git diff --check` rc=1: trailing whitespace `services/access_preview.py:350` (строка принятого кандидата, disclosed в assembly §3) | не блокер; косметика, менять байты кандидата нельзя |
| `BL-REL-229-01` | low | existing backlog | tab-strip 390/320 шире контейнера, третий таб обрезан; page h-scroll 0, touch 44 | существующий; не дублирую |
| `C2-R1-5/6` | low | existing backlog | source/provenance в layer-card; `no_match` reason для rank>=2 chat access | вне C2, как и было |

Продуктовых/critical блокеров нет. `MAC-S8-520` и `MAC-S8-PREV-01` остаются **PENDING** до deploy/live-data binding; `MAC-S8-523/505` - C3; `MAC-S8-522`/`MAC-AC-13` не понижены; `BL-M4C-PREVIEW-FAILOPEN` закрыт и не переоткрывается.

## 9. Ограничения и условия деплоя

- Это delta-ревью **перед** деплоем; VERIFIED не заявляется, deployed-byte/live-data binding не выполнены.
- Деплой допустим только по runbook: preflight 6.4 (4/3/0; иначе S1 stop), backup keep=2, manifest на **фактическом HEAD**, `git diff 0fcba327f..HEAD -- services web config tests tools` пуст, restart, health/version/identity/schema/NRestarts/journal/digests/served bytes/disk, C2 read-only проверки, без live-chat/LLM.
- Rollback `7a4d5724d`; схема/DDL/данные не меняются.
- SCN-01 (live non-global TMA) остаётся RFL, не owner QA; C3 (S8-523/S8-505, audit/revisions/409/recheck) вне этого релиза.