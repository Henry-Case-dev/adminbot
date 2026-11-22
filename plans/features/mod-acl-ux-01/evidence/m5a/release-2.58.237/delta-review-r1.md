# Release 2.58.237 (M5A) - независимый delta review r1

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only delta review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет SSH, production, deploy, LLM и заявления VERIFIED. Временные base-worktree и `.deploy` для manifest dry-run удалены.

```json
{
  "review": "2.58.237 M5A release delta",
  "verdict": "APPROVED_FOR_DEPLOY",
  "tip": "f4040266013bb19374c24c39ed001ba1ccb815f4",
  "content": "2c39abed25650e2d35703b5ebce8f5eb6fc41d97",
  "bump": "c7db72be07f4ecae27410460e9e162227da8df01",
  "base": "e0cc932469e92fb0c79aa3ef4f7045e85257e695",
  "branch": "release/mod-acl-m5a-2.58.237",
  "trees": {
    "tip": "52fa9f0b755a0391d107a3d7737a4c26e92b6a9c",
    "content": "e4c89fddeae77626f9a55a1f85d46c4abce1301d",
    "bump": "77f8fa6cbddb63d51ad68477fecc1d99a5348f43",
    "base": "8f71bb96c313639e7fd914f7459670af2f9b6e8b"
  },
  "lineage": {
    "commits": 4,
    "merges": 0,
    "patch_ids": {
      "de6472e1f": "e2567a662d75030babbc81a8fda77451d6975036",
      "5c17da5f1": "e2567a662d75030babbc81a8fda77451d6975036",
      "d1315bf86": "2eaae0df1424972f723cf7a0c56969f3f06f42d9",
      "2c39abed2": "2eaae0df1424972f723cf7a0c56969f3f06f42d9",
      "c7db72be0": "22a328724a33339b755d62176dd656357da6ac7e",
      "f4040266": "332fc40a8372eafd743bf801abef65b4d2e0bae7"
    },
    "product_equal_candidate": true,
    "product_diff_vs_candidate": "config/settings.py only (APP_VERSION)",
    "prior_commits_repeated": false,
    "originals_ancestors": false
  },
  "bump": {
    "files": 32,
    "insertions": 35,
    "deletions": 35,
    "app_version": "2.58.237",
    "bom": true,
    "crlf": true,
    "grep_236_active": "config/settings.py historical Prior comment only",
    "grep_236_outside_config": "none"
  },
  "ddl": {
    "ddl": 0,
    "sqlite_user_version": 48,
    "pg": "unchanged",
    "product_files": ["services/mca_experience_jobs.py", "config/settings.py"],
    "schema_files_changed": []
  },
  "tests": {
    "m5a": "22 passed",
    "block_abc": "49 passed",
    "related": "297 passed, 1 deselected (Builder 299; different 18-file selection)",
    "version_pins": "856 passed, 4 failed - same 4 node IDs",
    "version_pins_base": "same 4 failed on e0cc93246",
    "js": "HOTFIX7/8/9/10 OK",
    "py_compile": 0,
    "diff_check": 0,
    "plan_gate": "inventory=279 manual=102 scoped=0 errors=0"
  },
  "manifest": {
    "actual_head": {
      "deployed_sha": "f4040266013bb19374c24c39ed001ba1ccb815f4",
      "version": "2.58.237",
      "previous_sha": "e0cc932469e92fb0c79aa3ef4f7045e85257e695",
      "previous_version": "2.58.236",
      "dirty_tracked": false,
      "release_branch": "release/mod-acl-m5a-2.58.237",
      "schema": 1
    },
    "committed_evidence": {
      "deployed_sha": "c7db72be07f4ecae27410460e9e162227da8df01",
      "stale": true,
      "note": "dry-run artifact is on bump commit, not final tip; runbook step 4 writes the actual manifest on f4040266"
    }
  },
  "blocking": [],
  "nonblocking": [
    "M5A-DR-01",
    "M5A-DR-02",
    "M5A-DR-03",
    "M5A-DR-04",
    "M5A-DR-05",
    "M5A-DR-06"
  ],
  "rollback": {
    "sha": "e0cc932469e92fb0c79aa3ef4f7045e85257e695",
    "version": "2.58.236",
    "mode": "code-only"
  },
  "rfl": [
    "3 REVIEW rows (MAC-S7-392, MAC-S15-06, MAC-S7-LIMIT-01) and MAC-M5-01 PENDING (M5B/M5C)",
    "production lag/model 8192 and exact worker_lost trigger",
    "archive re-anchor not performed",
    "4 pre-existing version-pin failures; not candidate regression",
    "Builder 299 related tests vs my 297 on a different 18-file set; no failures"
  ],
  "next_action": "DevOps may deploy exact tip f4040266 after running tools/release_manifest.py on the actual HEAD; record deployed_sha=f4040266 and previous e0cc93246/2.58.236. Postdeploy semantic stage check after a new experience.review job; no positive ACL writes; SQLite backup keep=2; code-only rollback e0cc93246."
}
```

## 1. Lineage (проверено по объектам)

| Проверка | Команда | Результат |
|---|---|---|
| База предок tip | `git merge-base --is-ancestor e0cc93246 f4040266` | exit 0 |
| Коммиты | `git rev-list --count e0cc93246..f4040266` | 4 |
| Merge-коммиты | `git rev-list --merges --count e0cc93246..f4040266` | 0 |
| Цепочка | `git show -s --format='%P' <c>` | `5c17da5f1` -> `2c39abed2` -> `c7db72be0` -> `f4040266`; base parent `e0cc93246` |
| Patch-id кода | `git show de6472e1f \| git patch-id --stable` vs `5c17da5f1` | оба `e2567a66...` - exact cherry-pick |
| Patch-id evidence | `d1315bf86` vs `2c39abed2` | оба `2eaae0df...` - exact cherry-pick |
| Оригиналы не предки | `git merge-base --is-ancestor de6472e1f/d1315bf86 f4040266` | exit 1 для обоих |
| Product/test bytes | `git diff --quiet d1315bf86 HEAD -- services/mca_experience_jobs.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py` | exit 0 |
| Product paths vs candidate | `git diff --stat d1315bf86..HEAD -- services handlers web config` | только `config/settings.py` 1 строка (APP_VERSION) |
| Content tree | `git show -s --format='%T' 2c39abed2` | `e4c89fdde...` = candidate tip tree `e4c89fdde...` |

Повторных prior-коммитов нет: 4 patch-id (`e2567a66`, `2eaae0df`, `22a32872`, `332fc40a`) уникальны. Product tree = candidate, version excepted.

## 2. Bump 2.58.236 -> 2.58.237

- `git show --stat c7db72be0`: **32 files, 35 insertions, 35 deletions**.
- `APP_VERSION="2.58.237"`; `Prior 2.58.236` сохранён историческим комментарием.
- BOM `config/settings.py`: True; CRLF 3645, LF 3646, CR-only 0; line endings не переписаны.
- `git diff --check e0cc93246..f4040266` exit 0.
- `git grep -l 2.58.236` по `tests tools handlers web services config`: только `config/settings.py` (historical Prior). Вне config - нет совпадений.
- Все пины обновлены: 24 Python version-pin, 4 JS hotfix7-10, m4b2/m4b3 tools, registry meta; `2.58.237` встречается в 27 файлах (4 JS используют escaped `2\.58\.237`).

## 3. DDL / schema

- Product diff: только `services/mca_experience_jobs.py` (+61) и `config/settings.py` (version). `services/database.py`, `services/pg_db.py`, `services/chat_lore_store.py` не менялись; schema/migration файлов нет.
- SQLite **48**, PG DDL **0** по release evidence; deploy/rollback code-only. Живая schema не проверялась (нет SSH/prod); postdeploy runbook §4.3 проверяет 48/48, DDL 0.
- ACL/UI/embedding/queue/worker не менялись; `tools/ui_*` - только version pins.

## 4. Code и tests

- Release service diff patch-id `71d13832...` равен candidate diff; service sha256 `3856351d...`, test sha256 `aacdba7b...`.
- `semantic_stage_report`: `completed|partial|unavailable`; reasons `llm_unavailable`, `discover_error`, `read_error`, `parse_invalid`, `write_failed`, `budget_exhausted`, `truncated` (unrecovered), `deferred`; `semantic_progress` отдаёт `stage_status/partial/partial_reasons`; при `llm_unavailable` cursor не двигается; E-TRUNC/E-LAG не переписаны. Детали и nonblocking edge case - review `8238a33eb`.
- **22 M5A passed**, **49 block A/B/C passed**, **297 related passed, 1 deselected** (мой 18-file set; Builder 299 - другой набор, падений нет).
- **Version-pins: 856 passed, 4 failed** - те же 4 node IDs: `test_tool_coordinator_round1026.py::TestBounds::{test_forbidden_paths_out_of_diff,test_canon_twelve_tools}`, `test_unified_image_request_round1026.py::TestToolDescriptionU21::test_canon_unchanged`, `TestBoundsA3::test_forbidden_paths_out_of_diff_vs_baseline`. Те же 4 воспроизведены на base `e0cc93246` - pre-existing, не candidate regression.
- JS hotfix7/8/9/10: 4x OK; `py_compile` 0; `git diff --check` 0; plan gate `inventory=279 manual=102 scoped=0 errors=0`.

## 5. Manifest и runbook

**Manifest dry-run на фактическом HEAD `f4040266` (выполнен независимо):**

```json
{
  "deployed_sha": "f4040266013bb19374c24c39ed001ba1ccb815f4",
  "version": "2.58.237",
  "previous_sha": "e0cc932469e92fb0c79aa3ef4f7045e85257e695",
  "previous_version": "2.58.236",
  "dirty_tracked": false,
  "release_branch": "release/mod-acl-m5a-2.58.237",
  "schema": 1
}
```

Dry-run выполнялся с временным `.deploy/release.json` предыдущего состояния 2.58.236; после проверки `.deploy` удалён. **Committed evidence `manifest-dry-run.json` содержит `deployed_sha=c7db72be0` (bump), не финальный tip** - это stale evidence, не deploy identity. Runbook §3.4 пишет manifest без `--dry-run` на фактическом HEAD перед restart; postdeploy evidence должен содержать `deployed_sha=f4040266`.

Runbook покрывает: single-process/ACL read-only, SQLite backup keep=2 без PG, exact SHA/manifest, restart, health/identity/served bytes, schema 48/DDL 0/NRestarts 0/journal, semantic stage status/reasons/counters, no positive ACL writes, bounded lag check 2-3 passes, disk cleanup keep=2, code-only rollback `e0cc93246`, RFL.

## 6. Findings

- **M5A-DR-01 (nonblocking, evidence):** committed `manifest-dry-run.json` снят на `c7db72be0`, не на финальном `f4040266`; фактический dry-run на HEAD проходит. Deploy step 4 должен записать actual manifest; postdeploy evidence - `deployed_sha=f4040266`, previous `e0cc93246`/2.58.236. Docs-only refresh dry-run JSON желателен, но не требует rebuild.
- **M5A-DR-02 (nonblocking, runbook robustness):** runbook §3.3 использует candidate `d1315bf86` для `git diff --quiet`; на production этот commit доступен только если fetch принёс `feat/m5a-exp-fix`. Надёжнее `2c39abed2` (release content) или blob hash. Не блокирует, если candidate branch fetch-ится; deployer может использовать `2c39abed2`.
- **M5A-DR-03 (nonblocking, runbook clarity):** §4.4 «последний experience.review payload» должен проверяться после нового job; старый payload 2.58.236 не содержит новых полей. Bounded live check 2-3 passes это покрывает, но формулировку стоит уточнить.
- **M5A-DR-04 (nonblocking, test count):** Builder 299 related tests vs мой 297 на другом 18-file set; падений нет, это разный выбор файлов.
- **M5A-DR-05 (nonblocking, pre-existing):** 4 version-pin failures; те же 4 node IDs воспроизведены на base `e0cc93246`, не candidate regression.
- **M5A-DR-06 (honesty):** 3 REVIEW rows (`MAC-S7-392`, `MAC-S15-06`, `MAC-S7-LIMIT-01`) и `MAC-M5-01` PENDING не выдаются за VERIFIED; whole-epic DONE нет; owner QA нет.

**Blocking:** none. Deploy can proceed on exact tip `f4040266` with the actual manifest step.

## 7. Honesty / RFL

- Deploy не выполнялся; SSH/prod/LLM не использовались; artifact - только этот review.
- 11 VERIFIED / 3 REVIEW / `MAC-M5-01` PENDING сохранены; M5B/M5C не начаты.
- RFL: production lag/model 8192, exact `worker_lost` trigger, archive re-anchor; 3 REVIEW rows; 4 pre-existing version-pin failures; 299 vs 297 test-selection difference.
- Rollback code-only `e0cc93246` (2.58.236); DDL/settings/keys/override не откатываются; новые payload-поля старым кодом игнорируются.

## 8. Команды и evidence

```powershell
# lineage
git merge-base --is-ancestor e0cc93246 f4040266
git rev-list --merges --count e0cc93246..f4040266
git show de6472e1f | git patch-id --stable
git show 5c17da5f1 | git patch-id --stable
git diff --quiet d1315bf86 HEAD -- services/mca_experience_jobs.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py

# tests on release tip
python -m pytest tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q
python -m pytest tests/test_mca16_experience_block_a/b/c_round1039.py -q
python -m pytest <18 related files> -q -k "not deep_sleep_not_mixed_with_lessons"
python -m pytest <24 version-pin files> -q
node tests/js/round1025_hotfix7_shell_glass_heartbeat_test.js
node tests/js/round1025_hotfix8_shell_aurora_test.js
node tests/js/round1025_hotfix9_shell_flex_glass_aurora_test.js
node tests/js/round1025_hotfix10_glass_geometry_bg_test.js

# manifest dry-run on actual HEAD (temporary previous .deploy/release.json)
python tools/release_manifest.py --dry-run --repo-root <release-worktree>
```

- Release evidence hashes: `assembly.md` `ef67165abd0d699936a4d138e57adf2f4c6e827237af4e60b73ca156b3a4924c`; `manifest-dry-run.json` `b4bf4766dbf197f10701295c77b10b065521f51ab2bae4508f2f941ff220afe4`; `postdeploy-runbook-2.58.237.md` `35b0b5b4c200ed2ec50c9ae122f2bc632c3b35157e9ce939c449a789d6cc1d42`; `tests-2.58.237.json` `c06a9d3d71aa1c755cbc338e2c66c911ff64be56fd16a64850d3cab1e7f6b91f`.
- Candidate service sha256 `3856351d41ff09b5439a0791fd60244e8c76b4eb4e22070186132d23497f292e`; test `aacdba7ba7cdd264266bb624b302f341bbeb2786ed3a867bc24fdb7f8a53838e`; service diff patch-id `71d1383289fcd53d7b296ab9d21c790138238bd6`.
- Tip `f4040266013bb19374c24c39ed001ba1ccb815f4` (tree `52fa9f0b755a0391d107a3d7737a4c26e92b6a9c`), content `2c39abed25650e2d35703b5ebce8f5eb6fc41d97` (tree `e4c89fddeae77626f9a55a1f85d46c4abce1301d`), bump `c7db72be07f4ecae27410460e9e162227da8df01` (tree `77f8fa6cbddb63d51ad68477fecc1d99a5348f43`), base `e0cc932469e92fb0c79aa3ef4f7045e85257e695` (2.58.236, tree `8f71bb96c313639e7fd914f7459670af2f9b6e8b`).