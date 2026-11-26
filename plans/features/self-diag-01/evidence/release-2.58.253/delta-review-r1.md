# SELF-DIAG AC-11/D6-12 — delta-ревью релиза 2.58.253 (r1)

**Ревьюер:** `ses_dea861824ffeu1NBvspR5ZtCb4` (независимая сессия).
**Кандидат:** `54546ab5b201a5d8bd169bad613e730d371fc3b9` (ветка `release/selfdiag-ac11-2.58.253`, запушена; дерево `be69ba96b`; код-тип `10da98a31`, дерево `1defbf0e8`).
**База:** `b5bb71c7a6e89bbf13de88b6f013725dcf633563` — 2.58.252 (deployed).
**Срез:** `fix/selfdiag-ac11-uptime`, tip `8816dc1d1` (tree `5d97168c0`), ревью `review-r1.md` sha256 `c191e120…95c`, APPROVED_FOR_RELEASE_PREPARATION.
**Коммиты:** `b93cf9a83` (cherry-pick), `45b4305cc` (version wave), `10da98a31` (re-pin), `54546ab5b` (evidence).

## Вердикт: APPROVED_FOR_DEPLOY

Все заявленные идентичности подтверждены независимо: cherry-pick даёт дерево среза байт-в-байт,
5/5 файлов среза идентичны на финальном коде, version wave — только версии, re-pin выведен из
фактических байт (`677bef0b…` = sha256(`routes.py`)) и чувствителен к мутации, производные
артефакты/OpenAPI/DDL не двигались, manifest на финальном tip даёт `deployed_sha = 54546ab5b`
и `previous_sha = b5bb71c7a`. Оба дефекта перепроверены на СОБРАННОМ tip (не только на срезе):
`user`/`moderator` без чата не получают ни ключей `prompts.*`, ни текста; админ получает 27 ключей;
self-diagnosis uptime — ненулевой int. Блокирующих находок нет.

```json
{
  "artifact": "plans/features/self-diag-01/evidence/release-2.58.253/delta-review-r1.md",
  "verdict": "APPROVED_FOR_DEPLOY",
  "deployed_sha": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
  "tree": "be69ba96b8defe525125f54fe0c6e1e8c673ebda",
  "code_tip": "10da98a31a50a15877112b071d92e69d23c2be32",
  "base": "b5bb71c7a6e89bbf13de88b6f013725dcf633563",
  "base_version": "2.58.252",
  "branch": "release/selfdiag-ac11-2.58.253",
  "commits_above_base": 4,
  "commits": ["b93cf9a83", "45b4305cc", "10da98a31", "54546ab5b"],
  "slice_identity": {
    "slice_tip": "8816dc1d11abe8dcd1971be9b65ff838b7acb10c",
    "slice_tree": "5d97168c0f5a0005b6523bfbf4f18c47605c2994",
    "cherry_pick_tree_equals_slice": true,
    "files_identical": "5/5 (routes.py 677bef0b…, prompt_access.py feea2535…, status_service.py 620b9b7c…, new test b24d44fe…, README 15fc9ee4…)",
    "code_tip_vs_slice": "only the 32 version-wave files; no slice file in the list",
    "review_artifact_sha256": "c191e120ca32fe544326aedcb271d632d9723ddc5c888b9ce03a2a43eefbc95c (committed copy equals the reviewed one)"
  },
  "repin_judgement": {
    "status": "CORRECT",
    "pin": "677bef0bf37f60aff8649c72b35de05b8e217fc6fb50533bd9ee8b1258645719",
    "actual_sha256": "677bef0bf37f60aff8649c72b35de05b8e217fc6fb50533bd9ee8b1258645719",
    "size": 403267,
    "blob": "83c300c1819267ea2acba2f4a6f69f3fa96b6918 (== slice blob)",
    "commit_scope": "10da98a31 touches only the canonical constant + comments in tests/test_round1025_f8_registry.py",
    "assertion": "full-file sha256 comparison; no skip/loose compare",
    "mutation": "routes.py + b'\\n' (sha cc083802…4e29) -> 2 failed (test_routes_file_unchanged, test_routes_py_byte_freeze_pin_intact); restore -> 2 passed, sha 677bef0b…",
    "other_baselines": "param_catalog.py, pg_db.py, database.py, models/, migrations/, f8_baseline.json, catalog_baseline.json, TSV/screen-map/widget-map: 0 diff; only the canon constant moved",
    "duplicate_pin": "tests/test_mca23_planned_vs_actual.py keeps its own stale 453e17f8… and fails identically on base and candidate (pre-existing, not the canon)"
  },
  "fix_reverification_on_assembled_tip": {
    "ac11": "real TestClient/RBAC probe on 54546ab5b: member and moderator without X-Chat-Id -> 0 guarded keys of 124 items, marker absent; admin -> 27 guarded prompt keys with the value; X-Chat-Id=abc -> 422, 0/foreign chat -> 403; speech surface without chat -> 403 for member/moderator (persona gate), 200 for admin",
    "d6_12": "new test on the assembled tip: 7 passed (uptime non-null int ~3600, |diag - /api/status| <= 2 s, runtime.started_at identical); _parse_started_at edge probe: Z/+03:00/naive/datetime -> aware UTC, empty/garbage/None/int -> None; started_at_dt(garbage) -> None; /api/status JSON contract untouched (monotonic uptime)",
    "test_byte_identity": "the new test and all three product files are byte-identical to the independently reviewed slice (8816dc1d1)"
  },
  "bump": {
    "wave": "32 files / 35 insertions / 35 deletions (45b4305cc)",
    "content": "35/35 line pairs are version-only: 31 literal 2.58.252->2.58.253, 4 JS regex pins 2\\.58\\.252->2\\.58\\.253, and config/settings.py APP_VERSION line (pin + release note); settings differs from base only in that one line",
    "bom_crlf": "config/settings.py BOM, 3665 CRLF / 0 bare LF (as base); APP_VERSION = 2.58.253",
    "reversal": "bump delta reversed in a temp archive -> all 32 files equal the base blobs (EOL-normalized; git apply rewrote EOLs only in the temp copy)",
    "derived": "plans/docs/param-registry-round1025.meta.md 1/1 (version line); gen_param_registry --check CHECK OK; param_catalog/TSV/maps/fixtures 0 diff",
    "openapi": "221 paths / 261 operations (base and candidate)",
    "ddl": "0; schema v48; no migrations/models changes"
  },
  "manifest": {
    "status": "VERIFIED_FINAL_TIP",
    "dry_run_at_final_head": {"deployed_sha": "54546ab5b201a5d8bd169bad613e730d371fc3b9", "previous_sha": "b5bb71c7a6e89bbf13de88b6f013725dcf633563", "previous_version": "2.58.252", "version": "2.58.253", "schema": 1, "dirty_tracked": false, "release_branch": "release/selfdiag-ac11-2.58.253", "effect": "deploy"},
    "note": "assembly recorded the dry-run at the code tip 10da98a31 and states the final-tip re-run yields deployed_sha = actual HEAD with the same previous_*; reproduced by this review at 54546ab5b (seed removed afterwards, tracked tree clean)"
  },
  "tests": {
    "new_test": "7 passed on the assembled tip",
    "m1c_plus_new": "131 passed (124 + 7)",
    "f8_registry": "29 passed",
    "known_red_set": "7 files with the 9 known failures: candidate 9 failed / 143 passed; base b5bb71c7a 9 failed / 143 passed; FAILED names identical",
    "js": "4 version-pin node runs rc 0; node --check web/app.js rc 0",
    "py_compile": "31 changed .py files ok",
    "diff_check": "git diff --check rc 0"
  },
  "base_red": {
    "failures": [
      "test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface",
      "test_mod_acl_ux_01_m4_module_params::test_js_fixture_matches_live_contract",
      "test_status_section_ui_merge_round1019::TestStatusSectionMerge::test_mode_version_line_removed",
      "test_mca23_planned_vs_actual::TestResponseEndpoints::test_routes_pin_untouched",
      "test_tool_coordinator_round1026::TestBounds::test_forbidden_paths_out_of_diff",
      "test_tool_coordinator_round1026::TestBounds::test_canon_twelve_tools",
      "test_unified_image_request_round1026::TestToolDescriptionU21::test_canon_unchanged",
      "test_unified_image_request_round1026::TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline",
      "test_webapp_f9_round1025::TestInvariants::test_secrets_count_28"
    ],
    "identical_on_base": true,
    "notes": "test_mca23 is the known stale duplicate pin; test_webapp_f9 secrets count depends on the machine environment; both are red on b5bb71c7a unchanged"
  },
  "probes": {
    "manifest_final_tip": "deployed_sha 54546ab5b, previous b5bb71c7a/2.58.252, version 2.58.253, dirty false, exit 0",
    "cherry_pick_tree": "b93cf9a83^{tree} == 8816dc1d1^{tree} == 5d97168c0",
    "slice_files_bytes": "5/5 equal to 8816dc1d1",
    "routes_mutation": "2 passed -> mutated -> 2 failed -> restored -> 2 passed",
    "derived": "CHECK OK",
    "openapi": "221/261",
    "config_probe": "member/moderator guarded=0; admin guarded=27, marker present",
    "speech_probe": "member/moderator 403; admin 200",
    "headers": "X-Chat-Id abc -> 422; 0 / foreign -> 403"
  },
  "findings": {
    "blocking": [],
    "backlog": [
      {"id": "SD253-R1-F01", "class": "BACKLOG_ONLY", "title": "Stale duplicate ROUTES_SHA256_F11 in tests/test_mca23_planned_vs_actual.py", "impact": "fails identically on base and candidate; pre-existing, not the canon; outside this release", "disposition": "sync/import the canon in a separate small change"},
      {"id": "SD253-R1-F02", "class": "BACKLOG_ONLY", "title": "test_webapp_f9 secrets-count test is environment-dependent", "impact": "fails on base and candidate with the same node id (machine secret names), unrelated to the release", "disposition": "leave in the known-red set; harden only if it starts masking a real change"}
    ]
  },
  "deployability": {
    "target": "54546ab5b (evidence-only commit adds assembly + review artifact; code tree = 10da98a31)",
    "prereqs": "none beyond the normal deploy (git pull --ff-only + systemctl restart admin_bot); no DDL/migrations/flags/endpoints",
    "rollback": "code-only to b5bb71c7a (2.58.252), same schema v48"
  },
  "required_postdeploy": [
    "Manifest on the deployed checkout: deployed_sha == actual deployed SHA (54546ab5b), previous_sha b5bb71c7a, previous_version 2.58.252, version 2.58.253, schema 1, dirty_tracked false.",
    "Read-only GET /api/config WITHOUT X-Chat-Id as a plain user and as a moderator: no prompts.* keys and no prompt text; the same call as global admin contains the prompt values (27 visible keys).",
    "GET /api/status/self-diagnosis: runtime.uptime_seconds is a non-null int consistent with /api/status bot.uptime_seconds; runtime.started_at is the same ISO string as /api/status.",
    "Served blobs: web/api/routes.py 83c300c1…, web/api/prompt_access.py 60fd9aa6…, services/status_service.py a4373000…; version 2.58.253; healthz 200; schema v48; DDL 0.",
    "Prompt canon/values and settings digests unchanged; disk audit + cleanup keep=2; restricted-chat spot check unchanged (chat-scope ACL from 2.58.252)."
  ],
  "reviewer_session": "ses_dea861824ffeu1NBvspR5ZtCb4"
}
```

## 1. Идентичность среза и интеграции

Cherry-pick `b93cf9a83` даёт дерево `5d97168c0`, равное дереву среза `8816dc1d1`
(`git diff --name-only 8816dc1d1 b93cf9a83` пуст). На финальном коде 5/5 файлов среза
байт-идентичны: `routes.py` (`677bef0b…`, 403267 B), `prompt_access.py` (`feea2535…`),
`status_service.py` (`620b9b7c…`), новый тест (`b24d44fe…`), README (`15fc9ee4…`).
Разница кода-типа со срезом — ровно 32 файла version wave; ни один файл среза туда не входит
(проверено `git diff --name-only 8816dc1d1 10da98a31`). Закоммиченная копия review-артефакта
имеет sha256 `c191e120…95c` — тот же, что был независимо проверен на срезе.

## 2. Re-pin

`sha256(web/api/routes.py)` = `677bef0bf37f60aff8649c72b35de05b8e217fc6fb50533bd9ee8b1258645719`
(403267 B, blob `83c300c1…` = blob среза). Константа `ROUTES_SHA256_F11` равна этому значению,
коммит `10da98a31` трогает только её и комментарии. Assertion — полный sha256 всего файла.
Мутация `+ b"\n"` (sha `cc083802…4e29`) убивает оба теста, восстановление возвращает 2 passed
и точный sha. Прочие производные артефакты и frozen-константы не двигались; `test_mca23` —
известная stale-копия, красная одинаково на базе и кандидате.

## 3. Version wave

`45b4305cc`: 32 файла / 35/35 строк. Все 35 пар «удалено/добавлено» отличаются только версией
(31 литерал `2.58.252→2.58.253`, 4 JS-regex `2\\.58\\.252→2\\.58\\.253`, и строка `APP_VERSION`
в `config/settings.py`, где меняются pin и релизная заметка; остальной файл байт-идентичен базе).
BOM/CRLF сохранены (3665 CRLF / 0 bare LF). Обратное применение дельты в temp-архиве дало
32/32 файла, равных базовым блобам (после нормализации EOL, которые `git apply` переписал только
в моей временной копии). Производные: `param-registry` meta 1/1 (версия), `gen_param_registry
--check` CHECK OK, `param_catalog.py`/TSV/maps/fixtures 0 diff; OpenAPI 221/261 = база; DDL 0,
schema v48.

## 4. Manifest

`tools/release_manifest.py --dry-run` на финальном HEAD `54546ab5b` (seed предыдущего деплоя
`b5bb71c7a / 2.58.252`, затем удалён; tracked-дерево чистое): `deployed_sha 54546ab5b`,
`previous_sha b5bb71c7a`, `previous_version 2.58.252`, `version 2.58.253`, `dirty_tracked false`,
`release_branch release/selfdiag-ac11-2.58.253`, exit 0. Assembly фиксирует dry-run на код-типе
`10da98a31` и прямо оговаривает, что итоговый tip даёт `deployed_sha` = фактическому HEAD;
прогон это подтверждает — mismatch отсутствует.

## 5. Перепроверка фиксов на собранном tip

Повторный независимый probe (реальный TestClient/RBAC на фейковом PG) на `54546ab5b`:
`member` и `moderator` без `X-Chat-Id` получают 124 item и **0** guarded-ключей, маркера текста
в теле нет; `admin` — 157 item, **27** `prompts.*` ключей со значением. `X-Chat-Id=abc → 422`,
`0`/чужой чат `→ 403`. `/api/speech/*` без чата: `member`/`moderator` 403, админ 200.
`_parse_started_at`: Z/+03:00/naive/datetime → aware UTC; пусто/битое/None/int → None;
`started_at_dt(garbage)` → None; новый тест на собранном tip — 7 passed (uptime ~3600,
`|diag − /api/status| ≤ 2 с`, `started_at` совпадает). Продуктовые файлы и тест байт-идентичны
независимо проверенному срезу, поэтому поведение то же.

## 6. Тесты и base-identical

`7 passed` (новый тест), `131 passed` (M1-C lock+invariant+predicate + новый), `29 passed`
(F8 registry), 4 JS-версионных пина rc 0, `node --check web/app.js` rc 0, `py_compile` 31
изменённого `.py` ok, `git diff --check` rc 0. Набор из 7 файлов с известными падениями:
кандидат **9 failed / 143 passed**, база `b5bb71c7a` — **9 failed / 143 passed**, списки FAILED
идентичны (включая stale-пин `test_mca23` и environment-зависимый `test_webapp_f9`). Новых
падений кандидат не вносит.

## 7. Deployability и постдеплой

`54546ab5b` деплоится штатным путём (pull --ff-only + restart); evidence-коммит добавляет только
assembly и review-артефакт, код-дерево = `10da98a31`. DDL/миграций/флагов/эндпоинтов нет, откат
code-only на `b5bb71c7a` (та же схема v48). Постдеплой-гейт: манифест с фактическим SHA;
read-only `/api/config` без чата у `user`/`moderator` — ни ключей `prompts.*`, ни текста, у
глобального админа — значения; `/api/status/self-diagnosis` — ненулевой int аптайма и тот же
`started_at`, что у `/api/status`; served blobs трёх файлов (`83c300c1…`, `60fd9aa6…`,
`a4373000…`); версия 2.58.253; healthz/schema/DDL; канон промптов и дайджесты настроек; disk keep=2.

## 8. Что не проверено

Живой Telegram/WebView и реальные `chat_admins` (TestClient + реальный HMAC/RBAC на фейковом PG);
effective-state прода — DevOps после деплоя; полный 23k-набор (покрытие — §6). Production не
затрагивался.

## 9. Гигиена

Ревью read-only: продуктовые файлы/тесты не правились, мутация выполнялась только в temp-архиве и
восстановлена. Временный каталог `%TEMP%\opencode\sd253` удалён; seed `.deploy/release.json` после
dry-run удалён; в worktree релиза — только untracked артефакт этого ревью.
