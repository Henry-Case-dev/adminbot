# MOD-ACL-UX-01 M1-C — delta-ревью релиза 2.58.252 (r1)

**Ревьюер:** `ses_dea861824ffeu1NBvspR5ZtCb4` (независимая сессия).
**Кандидат:** `b5bb71c7a6e89bbf13de88b6f013725dcf633563` (ветка `release/mod-acl-m1c-2.58.252`, запушена; дерево `5d6fc9634`; код-тип `213e0431c`).
**База:** `ffdc6eadf38b479509b68ba653b6b0b50200774b` — 2.58.251.
**Срез:** `MOD-ACL-UX-01 M1-C`, `681bf976d`, ревью r6 `a074ab48…` = APPROVED_FOR_RELEASE_PREPARATION.
**Assembly:** `plans/features/mod-acl-ux-01/evidence/release-2.58.252/assembly.md`, sha256 `18d1868b90bd013f43e2c45a71e0a59505811c1926a75de41b897b111ba45071` (сверен).

## Вердикт: APPROVED_FOR_DEPLOY

A-01 (re-pin `ROUTES_SHA256_F11`) и A-02 (teardown глобального кэша) корректны; продуктовое
дерево совпадает со срезом; version wave, OpenAPI, DDL, производный реестр и base-identical
наборы подтверждены; manifest dry-run на итоговом HEAD даёт `deployed_sha = b5bb71c7a`,
`previous_sha = ffdc6eadf`, `version 2.58.252`, `dirty_tracked false`. Блокирующих находок нет.
Non-blocking: пре-существующая stale-копия пина в `tests/test_mca23_planned_vs_actual.py`
(красная и на базе, и на релизе; не входит в base-identical наборы, к A-01 не относится).

```json
{
  "artifact": "plans/features/mod-acl-ux-01/evidence/release-2.58.252/delta-review-r1.md",
  "verdict": "APPROVED_FOR_DEPLOY",
  "deployed_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
  "tree": "5d6fc9634",
  "code_tip": "213e0431c46adce156cf5b358339dc3349f9d55d",
  "base": "ffdc6eadf38b479509b68ba653b6b0b50200774b",
  "base_version": "2.58.251",
  "slice": {"tip": "681bf976d36997360cb2a1450a4e294984293a1b", "review": "plans/features/mod-acl-ux-01/evidence/m1/m1c-review-r6.md", "review_sha256": "a074ab48f977cea66e6974f744c34242b51805486cd62d174422ebafed2d9fef", "review_verdict": "APPROVED_FOR_RELEASE_PREPARATION"},
  "commits_above_base": 19,
  "slice_identity": {
    "product_web_services_diff_vs_slice": "empty",
    "slice_files": 48,
    "identical_on_final_code": 47,
    "only_difference": "tests/test_mod_acl_ux_01_m1c_prompt_text_invariant.py (A-02, test-only)",
    "diff_vs_slice_files": 34,
    "explained": "32 version-wave files (two of them also carry A-01) + the A-02 invariant test + assembly evidence",
    "blob_sample": {"web/api/routes.py": "106d683eed7c", "services/prompt_text.py": "a2fe44b243fb", "web/api/prompt_access.py": "f567e6abc05c", "web/api/speech.py": "9579099a9ae8", "services/prompt_composer.py": "fb73d1455e3e", "services/access.py": "3bf957fcc87b", "web/app.js": "140a0dd6f85e", "web/index.html": "6eeeca285ee3"}
  },
  "a01_judgement": {
    "status": "CORRECT_RE_DERIVATION",
    "canonical_pin": "606899ac097d3a882b13693860dbe1dad7ad09816dcdd31630eaa88b16700663",
    "actual_sha256_routes_py": "606899ac097d3a882b13693860dbe1dad7ad09816dcdd31630eaa88b16700663",
    "size": 401160,
    "assertion_not_weakened": "two byte-freeze tests compare sha256(routes.py) to the canon constant; no skip/loose comparison",
    "mutation": "routes.py + b'\\n' (sha 3b9dcf97…) -> both tests failed; restored -> 2 passed; restored sha matches",
    "other_pins": "param_catalog.py, pg_db.py, f8_baseline.json, catalog_baseline.json: 0 diff; the only changed 64-hex constant in test_round1025_f8_registry.py is the canon",
    "duplicate_pin": "tests/test_mca23_planned_vs_actual.py carries its own stale 453e17f8… (fails on base 8f582128… and on release 606899ac…); pre-existing, outside A-01, outside the base-identical sets; non-blocking"
  },
  "a02_judgement": {
    "status": "LEGITIMATE_TEST_HYGIENE",
    "before": "slice 681bf976d, order [invariant module, test_evol017::test_chat_isolation]: 1 failed, 37 passed (the false 403 from the process-global param_permissions cache)",
    "after": "release 213e0431c: 38 passed in the same order",
    "product_code": "unchanged; the fixture resets only the process-global cache before/after each invariant test; no product masking"
  },
  "bump": {
    "version": "2.58.252",
    "wave": "32 files / 35 insertions / 35 deletions",
    "reversal": "30/30 byte-identical to the slice outside the two A-01 files; 32/32 on the bump commit before A-01",
    "bom_crlf": "config/settings.py BOM EF BB BF, 3665 CRLF / 0 bare LF, APP_VERSION = 2.58.252",
    "derived": "param-registry meta 1/1 (version line); param_catalog.py, TSV/maps, f8_baseline.json, catalog_baseline.json 0 diff; gen_param_registry --check CHECK OK",
    "openapi": "221 paths / 261 operations on both base and release",
    "ddl": "0; schema v48; no migrations/models; pg_db/database outside diff"
  },
  "manifest": {
    "status": "VERIFIED_FINAL_TIP_DRY_RUN",
    "final_head": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
    "dry_run_at_final_head": {"deployed_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563", "previous_sha": "ffdc6eadf38b479509b68ba653b6b0b50200774b", "previous_version": "2.58.251", "version": "2.58.252", "schema": 1, "dirty_tracked": false, "release_branch": "release/mod-acl-m1c-2.58.252", "effect": "deploy"},
    "assembly_recorded": "assembly §6 records a dry-run snapshot at the code tip 213e0431c with an untracked seed of the previous deploy (ffdc6eadf / 2.58.251) and explicitly states the final-tip re-run yields the same manifest with deployed_sha = actual HEAD and that DevOps writes the manifest on the verified checkout after deploy",
    "note": "final-tip dry-run reproduced by this review (previous_* read from a valid seed manifest, seed removed afterwards, tracked tree clean); no mismatch between the recorded expectation and the actual final HEAD"
  },
  "tests": {
    "lock_and_invariant": "97 passed (60 + 37) on the release tip",
    "regression_41": "release 11 failed / 1070 passed / 1 skipped; base (39 files that exist at base) 11 failed / 973 passed / 1 skipped; FAILED names identical",
    "version_pins_24": "release 5 failed / 855 passed; base 5 failed / 855 passed; same 5 names",
    "js_suite": "133 PASS / 7 FAIL / 140 files; the same 7 pre-existing failures",
    "ast_redgreen": "not re-run this round (test-only A-02; r6 evidence stands); A-01 mutation re-run",
    "product_diff": "git diff 681bf976d..HEAD -- web/ services/ empty"
  },
  "base_red": {
    "regression_failures": ["test_mod_acl_ux_01_m4_module_params::test_js_fixture_matches_live_contract", "test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface", "test_evol018_prompt_audit::test_grep_audit_counts_are_stable", "test_soul1_composer_parity_off x3", "test_initiative_speech_layers_chat_overrides x4", "test_soul1_capability_registry::test_every_l1_capability_is_known_to_registry"],
    "version_pin_failures": ["test_tool_coordinator_round1026::TestBounds::test_forbidden_paths_out_of_diff", "test_tool_coordinator_round1026::TestBounds::test_canon_twelve_tools", "test_unified_image_request_round1026::TestToolDescriptionU21::test_canon_unchanged", "test_unified_image_request_round1026::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline", "test_webapp_f9_round1025::TestInvariants::test_secrets_count_28"],
    "test_mca23_duplicate": "fails on base (8f582128 vs 453e17f8) and release (606899ac vs 453e17f8); pre-existing, not in the builder sets"
  },
  "probes": {
    "manifest_final_tip": "release_manifest.py --dry-run at b5bb71c7a: deployed_sha b5bb71c7a, previous ffdc6eadf/2.58.251, version 2.58.252, dirty false, exit 0; seed removed, tracked tree clean",
    "a01_mutation": "2 passed -> routes.py + newline -> 2 failed -> restore -> 2 passed; sha restored",
    "a02_pair": "slice 1 failed/37 passed -> release 38 passed (same order)",
    "openapi": "release 221/261 = base 221/261",
    "derived_check": "CHECK OK",
    "mca23_duplicate": "base and release both 1 failed (stale duplicate pin)"
  },
  "findings": {
    "blocking": [],
    "backlog": [
      {
        "id": "REL252-R1-F02",
        "class": "BACKLOG_ONLY",
        "title": "Stale duplicate ROUTES_SHA256_F11 in tests/test_mca23_planned_vs_actual.py",
        "impact": "test_routes_pin_untouched fails on the base (453e17f8 vs 8f582128) and on the release (vs 606899ac). Pre-existing, not introduced by A-01; A-01 canon is correct. The builder's base-identical sets do not include it.",
        "disposition": "Add the test to the known base-identical failures and sync the duplicate to the canon in a separate small change (or import the canon instead of the copy)."
      }
    ]
  },
  "per_row": {
    "MAC-S10-13": "BINDABLE — behaviour and cascade complete (r6 APPROVED; 97 lock/invariant, 41/39 base-identical, 5/855 version pins base-identical); bind after the release deploy/effective-state.",
    "MAC-S4-171": "READY_FOR_LIVE (live_required; UI blobs 140a0dd6f/6eeeca285 unchanged from r1).",
    "MAC-S4-172": "PENDING (chat/Telegram and telemetry not covered)."
  },
  "required_postdeploy": [
    "After deploying the exact SHA: .deploy/release.json deployed_sha == actual deployed SHA (b5bb71c7a), previous_sha == ffdc6eadf, previous_version 2.58.251, version 2.58.252, schema 1, dirty_tracked false, release_branch release/mod-acl-m1c-2.58.252.",
    "Served blobs: services/prompt_text.py a2fe44b2..., web/api/prompt_access.py f567e6ab..., services/prompt_registry.py 0f4ce403..., services/prompt_composer.py fb73d145..., services/prompt_release_policy.py b3827421..., services/chat_params.py 9405cefe..., web/api/deps.py 77473021..., web/app.py 7e23e45b..., web/api/speech.py 9579099a..., web/api/routes.py 106d683e..., services/access.py 3bf957fc..., web/app.js 140a0dd6f..., web/index.html 6eeeca285... (mod __APP_VERSION__).",
    "Restricted-chat read-only: prompt routes 403; speech blocks hidden; block/docs 403; try/reset/rollback/meme POST 403; inspector correlation 403; inspector snapshot/ring without text + text_restricted; global admin still sees text.",
    "Prompt canon/values preserved; healthz 200; version 2.58.252; schema v48; DDL 0; disk audit + cleanup keep=2.",
    "Rollback to ffdc6eadf code-only (2.58.251, same schema)."
  ],
  "reviewer_session": "ses_dea861824ffeu1NBvspR5ZtCb4"
}
```

## 1. A-01 — re-pin

`web/api/routes.py` на релизе: 401160 байт, blob `106d683eed7c` (равен срезу), sha256
`606899ac097d3a882b13693860dbe1dad7ad09816dcdd31630eaa88b16700663`. Канон
`ROUTES_SHA256_F11` в `tests/test_round1025_f8_registry.py` равен этому хэшу; `test_mca17c…`
импортирует канон. Оба теста:
* немутированный файл — 2 passed;
* `routes.py + b"\n"` (sha `3b9dcf97…`) — 2 failed;
* восстановление — 2 passed, sha `606899ac…`.

Assertion не ослаблен (полный sha256, без skip/приближений). `param_catalog.py`, `pg_db.py`,
`f8_baseline.json`, `catalog_baseline.json` — 0 diff; в канон-файле изменился только один 64-hex
токен (плюс версия/комментарий). A-01-коммит `f6140749e` трогает только два тестовых файла.
**A-01 корректен.**

## 2. A-02 — teardown

На срезе `681bf976d` пара «инвариант-модуль → `test_evol017::test_chat_isolation`» даёт
**1 failed, 37 passed** (ложный 403 `нет права на prompts.factcheck_system_prompt`); на релизе с
autouse-fixture — **38 passed** в том же порядке. Правка test-only; продукт не менялся; глобальный
TTL-кэш `param_permissions` сбрасывается до/после каждого теста модуля. **A-02 — легитимная
гигиена, не маскировка продукта.**

## 3. Идентичность и bump

`git diff 681bf976d..HEAD -- web/ services/` пуст. 47/48 файлов среза blob-идентичны; единственное
отличие — `tests/test_mod_acl_ux_01_m1c_prompt_text_invariant.py` (A-02). Отличий от среза 34:
32 version-wave, invariant (A-02), assembly; два version-wave файла несут A-01. Bump 32/35;
`config/settings.py` 1/1, BOM/CRLF сохранены, APP_VERSION 2.58.252; обратная замена 30/30
(32/32 на bump-коммите до A-01); производные 0 diff (meta 1/1 — версия), `gen_param_registry
--check` CHECK OK; OpenAPI 221/261 = база; DDL 0, schema v48.

## 4. Тесты

Lock+invariant — **97 passed**. 41-файловый набор — **11 failed / 1070 passed / 1 skipped**;
база (39 файлов, существующих на базе) — **11 / 973 / 1**, списки FAILED совпадают. Version-pin
24 — **5 failed / 855 passed** на релизе и **5 / 855** на базе, те же 5 имён. JS — **133 PASS /
7 FAIL / 140**, те же 7. A-01-мутация и A-02-пара воспроизведены (выше).

## 5. Manifest

`tools/release_manifest.py --repo-root . --dry-run` на итоговом HEAD `b5bb71c7a` (валидный seed
предыдущего манифеста `ffdc6eadf / 2.58.251`, затем удалён; tracked-дерево чистое): `deployed_sha
= b5bb71c7a`, `previous_sha = ffdc6eadf`, `previous_version 2.58.251`, `version 2.58.252`,
`schema 1`, `dirty_tracked false`, `release_branch release/mod-acl-m1c-2.58.252`, exit 0.
Assembly §6 фиксирует dry-run-снимок на код-типе `213e0431c` и прямо оговаривает, что на итоговом
tip повторный прогон даёт тот же манифест с `deployed_sha =` фактическому HEAD, а запись делает
DevOps на проверенном checkout после деплоя. Ожидание подтверждено фактическим прогоном —
**manifest/SHA mismatch отсутствует**.

## 6. Находки

Блокирующих нет.

**Non-blocking REL252-R1-F02.** `tests/test_mca23_planned_vs_actual.py` держит свою копию
`ROUTES_SHA256_F11 = 453e17f8…`; `test_routes_pin_untouched` падает на базе (`8f582128…`) и на
релизе (`606899ac…`). Пре-существующая stale-копия, не A-01-канон, в base-identical наборы не
входит; синхронизировать с каноном (импорт вместо копии) или внести в известные падения
отдельной задачей. На деплой 2.58.252 не влияет: набор base-identical и его падения совпадают с
базой.

## 7. Per-row

* `MAC-S10-13` — **BINDABLE**: r6 APPROVED; поведение и каскад (97 lock/invariant, 41/39
  base-identical, version 5/855) подтверждены; привязка после деплоя/effective-state.
* `MAC-S4-171` — READY_FOR_LIVE (`live_required`); UI-блобы `140a0dd6f`/`6eeeca285` без изменений.
* `MAC-S4-172` — PENDING (чат/Telegram, telemetry не покрыты).

## 8. Постдеплой-гейт

* `.deploy/release.json` на выложенном checkout: `deployed_sha` = `b5bb71c7a`, `previous_sha` =
  ffdc6eadf, `previous_version` 2.58.251, `version` 2.58.252, `schema` 1, `dirty_tracked` false.
* Served blobs: `services/prompt_text.py a2fe44b2…`, `web/api/prompt_access.py f567e6ab…`,
  `services/prompt_registry.py 0f4ce403…`, `services/prompt_composer.py fb73d145…`,
  `services/prompt_release_policy.py b3827421…`, `services/chat_params.py 9405cefe…`,
  `web/api/deps.py 77473021…`, `web/app.py 7e23e45b…`, `web/api/speech.py 9579099a…`,
  `web/api/routes.py 106d683e…`, `services/access.py 3bf957fc…`, `web/app.js 140a0dd6f…`,
  `web/index.html 6eeeca285…` (mod `__APP_VERSION__`).
* Read-only restricted-chat: prompt 403; speech blocks hidden; block/docs 403; try/reset/rollback/
  meme POST 403; inspector correlation 403; snapshot/ring без текста + `text_restricted`;
  глобальный админ видит текст.
* Канон/значения промптов сохранены; healthz 200; версия 2.58.252; schema v48; DDL 0; disk keep=2.
* Откат — code-only на `ffdc6eadf` (2.58.251), схема совместима.

## 9. Что не проверено

Живой Telegram/WebView, живой групповой чат, реальный PG-отказ/401 Telegram (стабы), полный
23k-набор (как и в срезе), effective-state прода — DevOps после деплоя; production не
затрагивался. Проверки UI/UX этого релиза не меняют пользовательский интерфейс (только тесты и
версия), поэтому отдельный визуальный прогон в границах дельты не требуется; r1–r6 визуальные
доказательства среза остаются в силе (UI-блобы неизменны).

## 10. Гигиена

Ревью — read-only по продукту/тестам; правок нет. Временные копии/скрипты —
`%TEMP%\opencode\m1c-rel`, удалены; release worktree не изменялся, кроме untracked артефакта
этого ревью; seed `.deploy/release.json` после dry-run удалён, `git status` — только артефакт.
