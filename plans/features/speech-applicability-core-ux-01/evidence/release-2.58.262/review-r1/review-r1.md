# Delta-ревью 2.58.262 перед деплоем — review-r1

- Reviewer: независимый (read-only), DeepSeek V4.1 Flash.
- Кандидат: ветка `release/2.58.262`, evidence-tip `c0db22aa957da51ea39e75b24de3e0dbdc8c1509`, product-tip `9d592ac6ffb0f05f0b6eb7b918903f8e0c15166b`, база/прод `f0dc7d87841a6f3089fb4153474768f34c567e22` (2.58.261).
- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\release-2-58-262-b37b6ffb27dd-61a4cd31`.

## Вердикт: APPROVED_FOR_DEPLOY

Дельта не меняет ни одного байта продуктового кода относительно независимо одобренных кандидатов
(`b404d7b1f` speech, `583840fb1` row_media) и базы `f0dc7d878`; merge-reviewed UI-файлы совпадают с
детерминированным 3-way merge-результатом; routes-пин, bump, DDL=0 и SHA256SUMS подтверждены.

## 1. Идентичность продукта / evidence-only tip — PASS

- `git rev-parse HEAD` = `c0db22aa957da51ea39e75b24de3e0dbdc8c1509` (== evidence-tip). Рабочее дерево чистое (`dirty_lines=0`).
- `git diff 9d592ac6f..HEAD -- services tests web bot.py manage.py config tools` — **пусто**; весь дельта-tip = `plans/**` evidence (23 файла, только добавления).

## 2. row_media byte identity — PASS (11/11)

- `git diff --name-only 0df7f4da2..583840fb1` = 10 файлов evidence + `services/direct_chat_service.py` = 11; все 11 блобов в HEAD **идентичны** `583840fb1` (`same=11 total=11`).
- `services/direct_chat_service.py`: HEAD = `583840fb1` = `449e9ee34` = `e74b9bda2f2beb765634d708202e35d53380ec3b`; в базе `f0dc7d878` = `6d80a672d` (отличается).
- Диф к базе — ровно один импорт: `row_media_marker` добавлен и импорт `services.media_marker` (NameError-fix), без иных изменений.
- Тест слайса `tests/test_p0_row_media_marker_live_selection.py` (блоб `53bb4fc81`) в HEAD == `583840fb1` == `0df7f4da2`.

## 3. Speech-срез + 3-way merge — PASS

- `git merge-tree --write-tree --merge-base=886d11073 b404d7b1f f0dc7d878` = **`17b9d67f32c8364130e688d55bded15bd4602a61`**, exit 0, без конфликтов.
- HEAD-блобы **равны merge-результату**:
  - `web/app.js` HEAD = merge = `2f6d956de9b8...` (reviewed `b404d7b1f` = `c4364d12`, база = `27c8b172`);
  - `web/index.html` HEAD = merge = `3848bfa092ce...` (reviewed `605c5b03`, база = `6e3afd92`);
  - `web/static/app.css` HEAD = merge = `0aa98f6efa24...` (reviewed `4183e553`, база = `50ef54f3`);
  - `web/api/routes.py` HEAD = merge = reviewed = `a851e4f857b13ea1851ebfcc00aec940b867a896` (база = `fa354eb40`).
- `tests/test_round1025_f8_registry.py` отличается от merge-блоба (`2b272487`) ровно одной строкой — `APP_VERSION == "2.58.261"` → `"2.58.262"` (bump), т.е. законно.
- Identity-скан 22 файлов speech-слайса (`886d11073..80d1cb625`): 16 идентичны `b404d7b1f` + 2 evidence-файла (`corrective-r2-2026-11-28.md`, его `.sha256`) идентичны evidence-tip `80d1cb625` (они созданы/изменены после code-коммита) = **18/22**, как заявлено; 4 расхождения — `app.js`, `index.html`, `app.css` (= merge) и `f8_registry` (= bump-строка).
- Потери reviewed-хунков нет: `chatCtxReady` latch присутствует 15 раз и в HEAD, и в `b404d7b1f`; 13 удалённых относительно `b404d7b1f` строк `app.js` — это base-строки mod-acl (`isGlobalAdmin`, `expPipelineBusy`, `_scopeGuard`, тексты «Включено · работа ещё не подтверждена» и т.п.), заменённые базой, а не речевая логика.

## 4. Routes-пин — PASS

- Фактический `sha256(web/api/routes.py)` = `b8f63355495c388a4240f9a96a0bebc3f1a99af663a7883ddfc4ab352a13c78a`.
- `tests/test_round1025_f8_registry.py:146` `ROUTES_SHA256_F11` = тот же дайджест.
- Пины зелёные независимо: `test_routes_file_unchanged` + `test_routes_set_unchanged` — 2 passed (4.08 s); `tests/test_asap7_cover_preview.py -k routes_sha256` — 1 passed (4.26 s). Итого 3/3.

## 5. Bump 2.58.261 → 2.58.262 — PASS

- `git show --numstat 9d592ac6f`: **29 файлов, +34/−34**; построчное сравнение пар: `non_version_changed_pairs=0` (все 34 пары отличаются только `2.58.261`→`2.58.262`).
- `config/settings.py`: `APP_VERSION = "2.58.262"` (строка 3618); CRLF 3665 / bare LF 0, size 362807 — **байт-в-байт по EOL/размеру совпадает с базой** (3665 / 0 / 362807), т.е. EOL базы сохранён.

## 6. DDL / schema / rollback — PASS

- `git diff --name-only f0dc7d878..HEAD -- migrations services/pg_db.py services/database.py` — пусто; каталога `migrations/` нет.
- `services/database.py` в базе содержит `_SCHEMA_VERSION_*` максимум **49** ⇒ `user_version` 49, DDL-delta 0, rollback **code-only**.
- Manifest (dry-run, `.deploy/` в worktree отсутствует, дерево чистое): `effect=deploy`, `previous_sha=f0dc7d878…`, `previous_version=2.58.261`, `dirty_tracked=false`; rollback-вариант симметричен.

## 7. Независимые прогоны (мои, в release-worktree, `.venv` python, node v24.16.0)

| Набор | Результат |
|---|---|
| `tests/test_speech_applicability_core_ux.py` + `test_p0_row_media_marker_live_selection.py` | **17 passed** (7.87 s) = 15 + 2 |
| `node tests/js/speech_core_scope_ctx_test.js` | **SPEECH-CORE-SCOPE-CTX-OK**, rc=0 |
| `test_direct_chat*` (6 файлов) + `test_ur_c_3_real_fts.py` | **316 passed** (32.48 s) |
| 3 routes-пина (см. §4) | **3 passed** |
| `tests/test_webapp_js_unit.py` (кандидат) | **43 passed, 7 failed** |
| `tests/test_webapp_js_unit.py` (база `f0dc7d878`, отдельный worktree) | **42 passed, 7 failed — те же 7 node id** |

Предсуществующие red-ы подтверждены как базовые (тот же набор: `test_js_unit_routing_and_scope_guard`, `round1024_image_key`, `hotfix7_shell_glass_heartbeat`, `hotfix8_shell_aurora`, `hotfix9_shell_flex_glass_aurora`, `hotfix10_glass_geometry_bg`, `f7_permsoc_local`); дельта — один новый проходящий JS-тест speech-слайса. BACKLOG_ONLY, вне scope.

Независимый негативный контроль (не воспроизведение успеха Builder): временный pytest-плагин удалял `row_media_marker` из модуля `services.direct_chat_service` — тест падает ровно с `NameError: name 'row_media_marker' is not defined` в `direct_chat_service.py:19330` (`_context_row_line`), второй тест (fail-open страховка) остаётся зелёным. Это доказывает, что тест дискриминирует дефект, а однострочный импорт — реальная причина исправления.

## 8. SHA256SUMS — PASS (21/21)

Пересчитаны все 21 запись `plans/features/speech-applicability-core-ux-01/evidence/release-2.58.262/raw/SHA256SUMS`: `ok=21, bad=0, missing=0`.

## 9. Acceptance reference

- `assembly.md` sha256 = `09048e5c…` — совпадает с handoff.
- `review-r3/review-r1.md` (speech) sha256 = `103440c60b3b633765d63d1ffab1d5af486694ea20cd3e7d91b3953a54c70c8c` — совпадает; вердикт **APPROVED_FOR_RELEASE_PREPARATION** для `b404d7b1f`/`80d1cb625`.
- `p0-row-media-marker…/review-r1/review-r1.md` sha256 = `aba89dff2b6e5cab36f327878f503da20e006c8b7f9a62e3241d41ca073d29db` — совпадает; вердикт **APPROVED_FOR_RELEASE_PREPARATION** для `583840fb1`.
- Оба review-файла отсутствуют в release-ветке (не черри-пикались) — ожидаемо; проверены в master-checkout по указанным sha.

## 10. Наблюдения (не блокируют деплой)

- **BACKLOG_ONLY / release-procedure**: `raw/manifest-deploy.json` фиксирует `deployed_sha=9d592ac6f…` (product-tip на момент bump), тогда как фактический tip ветки — `c0db22aa9…` (evidence-коммиты сверху). При деплое DevOps обязан перегенерировать `python tools/release_manifest.py` и записать **фактический** deployed SHA `c0db22aa9…`; публиковать 9d592ac6f как deployed нельзя (иначе расхождение с тем, что реально на сервере).
- **BACKLOG_ONLY / evidence-точность**: в `raw/identity.txt` шапка `HEAD=9d592ac6f`, хотя tip = `c0db22aa9`. Продуктовые байты между ними не меняются (диф пуст, §1), поэтому выводы identity корректны; это неточность подписи, не данных.
- **BACKLOG_ONLY / формулировка**: «18 из 22 идентичны `b404d7b1f`» — строго против `b404d7b1f` идентичны 16; ещё 2 evidence-файла идентичны evidence-tip `80d1cb625`. Это соответствует `identity.txt`, но формулировку assembly стоит уточнить.
- **BACKLOG_ONLY / pre-existing**: 7 red-ов `test_webapp_js_unit.py` — тот же набор на базе `f0dc7d878`; не связаны с дельтой.
- **Proof limitation (UI)**: слияние app.js/index.html/app.css — новый комбинированный блоб, но он **байт-в-байт равен детерминированному git 3-way merge** одобренного speech-кандидата и выложенной базы; Playwright e2e `ui_p0a_ux_speech_compact_e2e` в assembly прогонялся именно на webroot этого release-worktree (`failures=0, POST=21`). Отдельный Browser Use human-like проход для merged-файла я в этом дельта-ревью **не перезапускал** (обосновано байтовой идентичностью к уже одобренным/выложенным блобам и зелёным детерминированным JS-тестом на merged `web/app.js`); остаточный риск — взаимодействие speech-latch и mod-acl scope guard, покрытый одобрениями обеих линий, но без нового визуального прохода.
- Постдеплой (не моя зона, для DevOps/Orchestrator): фактический `ROUTES_SHA256_F11` эффективно на сервере, `/api/config` `status=inactive` для temperature-preset, отсутствие `NameError row_media_marker` в логах, healthz `version=2.58.262`, disk audit/cleanup.

## Итог

APPROVED_FOR_DEPLOY. Все 8 заявленных проверок подтверждены независимо; merge-tree = `17b9d67f32c8364130e688d55bded15bd4602a61` и полностью совпадает с HEAD по UI-блобам; расхождений, теряющих reviewed-хунки, нет; SHA256SUMS 21/21; блокирующих findings нет.
