# Release 2.58.238 (M5A 3 REVIEW + M5B) - независимый delta review r1

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only delta review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет SSH, production, deploy, LLM и заявления VERIFIED. Временный `.deploy` для manifest dry-run удалён.

```json
{
  "review": "2.58.238 M5A3+M5B release delta",
  "verdict": "NEEDS_FIXES",
  "reviewed_tip": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "content": "f5567fccd4d7ebd95438a3f33754ce234929fb9e",
  "bump": "7a36f4fc847f4f51246457c02300d047acd565d6",
  "base": "f4040266013bb19374c24c39ed001ba1ccb815f4",
  "branch": "release/mod-acl-m5a3-m5b-2.58.238",
  "trees": {
    "tip": "caf6ae38641a82d289424b40cdc4dc539225b71c",
    "content": "5f7f337e1935da82c4131938da0a1c05339cfdfe",
    "bump": "e44e8e5bb233aa64bc8d548fbaf599cd733c50ef",
    "base": "52fa9f0b755a0391d107a3d7737a4c26e92b6a9c"
  },
  "lineage": {
    "commits": 8,
    "merges": 0,
    "patch_ids": {
      "0907dbae6": "080dc0caf0d6d7ff8212b95e2ebdbf6794c0774e",
      "065930d0c": "080dc0caf0d6d7ff8212b95e2ebdbf6794c0774e",
      "19a4fabbc": "fe9497554b301e05a976a3831ea571dfa2cc0818",
      "9d8ed6a1f": "fe9497554b301e05a976a3831ea571dfa2cc0818",
      "4b79360c7": "5a396bf560ae83f8e4f38aa54f9305d2f89663a5",
      "9a3723056": "5a396bf560ae83f8e4f38aa54f9305d2f89663a5",
      "d455d9025": "ef3c9aca748d681e5f01db2917db315f9f948519",
      "e25e12a7f": "ef3c9aca748d681e5f01db2917db315f9f948519",
      "697a28f9e": "c0d369bcc2b334b869032a398b9a2b551bdf5b79",
      "64bd8f3e4": "c0d369bcc2b334b869032a398b9a2b551bdf5b79",
      "a8a3d75a2": "5abf0233d4bae7567d430a5e814bf06b18c97dcb",
      "f5567fccd": "5abf0233d4bae7567d430a5e814bf06b18c97dcb"
    },
    "product_equal_m5a": true,
    "product_equal_m5b": true,
    "d455_parent_actual": "4b79360c7",
    "d455_evidence_only": true,
    "no_hidden_product_changes": true
  },
  "bump": {
    "files": 32,
    "insertions": 35,
    "deletions": 35,
    "app_version": "2.58.238",
    "bom": true,
    "crlf": true,
    "grep_237_active": "config/settings.py historical Prior only; no active pins outside config",
    "n05": "mac-exp-08.md CRLF->LF docs-only; product equality unaffected"
  },
  "ddl": {
    "ddl": 0,
    "sqlite_user_version": 48,
    "pg": "unchanged",
    "product_files": [
      "services/experience_diagnostics.py",
      "services/mca_experience_jobs.py",
      "config/settings.py"
    ],
    "schema_files_changed": []
  },
  "tests": {
    "m5a": "24 passed",
    "m5b": "11 passed",
    "combined": "68 passed",
    "related": "310 passed, 1 deselected on my 18-file set + M5B (Builder 312 - different selection)",
    "version_pins": "856 passed, 4 failed - same 4 node IDs",
    "js": "HOTFIX7/8/9/10 OK",
    "py_compile": 0,
    "diff_check": 0,
    "plan_gate": "inventory=279 manual=102 scoped=0 errors=0",
    "manifest_actual_head": "PASS: deployed_sha=b81ec52, version=2.58.238, previous=f40402660/2.58.237, dirty=false",
    "manifest_committed": "deployed_sha=7a36f4fc8 (bump), not reviewed tip"
  },
  "deploy_target": {
    "reviewed_tip": "b81ec52aa4834896c8e901269e69058612ae81bf",
    "runbook_target": "7a36f4fc847f4f51246457c02300d047acd565d6",
    "match": false,
    "fix": "deploy exact reviewed tip b81ec52, or explicitly authorize 7a36f4fc8 as deploy SHA with product-equality binding and bind both in assembly/runbook/manifest; docs-only fix, no product rebuild"
  },
  "blocking": [
    {
      "id": "M5A-DR-238-01",
      "severity": "blocker",
      "summary": "runbook/manifest deploy bump 7a36f4fc8, not reviewed tip b81ec52; exact deployed SHA mismatch",
      "repro": "postdeploy-runbook-2.58.238.md lines 9-12,42-54; manifest-dry-run.json line 3; assembly.md lines 9-22",
      "expected": "deploy exact reviewed tip b81ec52 (as 2.58.237 did) or explicit authorized 7a36f4fc8 with product equality and both SHAs bound",
      "actual": "runbook checks out/verifies 7a36f4fc8; committed manifest dry-run is 7a36f4fc8; no explicit authorization for the bump as deploy SHA",
      "fix": "docs-only runbook/assembly/manifest correction; code/tests are otherwise approved"
    }
  ],
  "nonblocking": [
    "M5A-DR-238-02",
    "M5A-DR-238-03",
    "M5A-DR-238-04",
    "M5A-DR-238-05",
    "M5A-DR-238-06",
    "M5A-DR-238-07"
  ],
  "rollback": {
    "sha": "f4040266013bb19374c24c39ed001ba1ccb815f4",
    "version": "2.58.237",
    "mode": "code-only"
  },
  "rfl": [
    "M5B MAC-EXP-08 live preprod pair GLOBAL OFF+CHAT ON / GLOBAL ON+CHAT OFF",
    "M5A/M5B postdeploy observation on production",
    "MAC-M5-01 PENDING (M5C/native question)",
    "M5C/M6 not started; whole-M5 not DONE",
    "production lag/model 8192, exact worker_lost trigger, archive re-anchor (from 2.58.237)",
    "4 pre-existing version-pin failures; not candidate regression",
    "no owner QA"
  ],
  "next_action": "Fix exact-SHA binding (docs-only), then re-review/deploy exact tip b81ec52 or authorized 7a36f4fc8; Reviewer does not deploy."
}
```

## 1. Lineage

| Проверка | Команда | Результат |
|---|---|---|
| База предок tip | `git merge-base --is-ancestor f40402660 b81ec52` | exit 0 |
| Коммиты | `git rev-list --count f40402660..b81ec52` | 8 |
| Merge-коммиты | `git rev-list --merges --count f40402660..b81ec52` | 0 |
| Цепочка | parents | `065930d0c` -> `9d8ed6a1f` -> `9a3723056` -> `e25e12a7f` -> `64bd8f3e4` -> `f5567fccd` -> `7a36f4fc8` -> `b81ec52` |
| 6 patch-ids | `git show <c> \| git patch-id --stable` | все 6 пар совпадают: `080dc0ca`, `fe949755`, `5a396bf5`, `ef3c9aca`, `c0d369bc`, `5abf0233` |
| Оригиналы не предки | `git merge-base --is-ancestor <c> b81ec52` | exit 1 для всех 6 |
| M5A product | `git diff --quiet 0907dbae6 HEAD -- services/experience_diagnostics.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py` | exit 0 |
| M5B product | `git diff --quiet 697a28f9e HEAD -- services/mca_experience_jobs.py tests/test_mod_acl_ux_m5b_shared_review.py` | exit 0 |
| `d455d9025` | `git show -s --format='%P'` | фактический parent `4b79360c7`, commit evidence-only (1 файл `mac-exp-08.md`); assembly line 35 говорит `697a28f9e` - docs-only ошибка |
| Product paths | `git diff --name-status f40402660..b81ec52 -- services handlers web config` | только `experience_diagnostics.py`, `mca_experience_jobs.py`, `config/settings.py` |

Скрытых product-изменений нет: M5A/M5B product bytes равны candidates; 0 merge; 6 cherry-picks линейны.

## 2. Bump 2.58.237 -> 2.58.238

- `git show --stat 7a36f4fc8`: **32 files, 35 insertions, 35 deletions**.
- `APP_VERSION="2.58.238"`; `Prior 2.58.237` сохранён историческим комментарием.
- BOM `config/settings.py`: True; CRLF 3646, LF 3646, CR-only 0; line endings не переписаны.
- `git diff --check f40402660..b81ec52` exit 0.
- `git grep -l 2.58.237` по `tests tools handlers web services config`: только `config/settings.py` (historical Prior); вне config совпадений нет.
- N05: `evidence/m5b/mac-exp-08.md` нормализован CRLF->LF, docs-only; product equality M5A/M5B exit 0; остальные M5B-файлы совпадают с `a8a3d75a2`.

## 3. DDL / schema

- Product diff: только `services/experience_diagnostics.py` (+14, read-only API), `services/mca_experience_jobs.py` (+29, M5B per-chat gates), `config/settings.py` (version).
- `services/database.py`, `services/pg_db.py`, `services/chat_lore_store.py` не менялись; schema/migration файлов нет.
- SQLite **48**, PG DDL **0** по release evidence; deploy/rollback code-only. Живая schema не проверялась (нет SSH/prod); runbook §4.3 проверяет 48/48, DDL 0.
- ACL/UI/embedding/queue/worker не менялись; `tools/ui_*` - только version pins.

## 4. Code и tests

- M5A `_learning_analytics` (+14): `fresh_lag.stage_status/partial/partial_reasons/semantic_batches_run` из durable payload/counters; RED API `KeyError: 'stage_status'`; M1 убита; review `86dc3f32e` APPROVED.
- M5B `mca_experience_jobs.py` (+29): `learning_enabled_for_chat` gates в activation/technical/explicit/preference/topic_pattern и defense-in-depth в candidate validation/activation; stored overrides не переписываются; E-TRUNC/E-LAG/M5A semantic код не изменён; review `e13249472` APPROVED.
- **24 M5A passed**, **11 M5B passed**, **68 combined passed** (M5B+M2 resolver/consumers/capability+M5A).
- Related: мой 18-file set + M5B - **310 passed, 1 deselected** (Builder 312 - другой 18-file selection, падений нет).
- Version-pins: **856 passed, 4 failed** - те же 4 node IDs (tool_coordinator x2, unified_image x2); pre-existing, не candidate regression.
- JS hotfix7/8/9/10: 4x OK; `py_compile` 0; `git diff --check` 0; plan gate `inventory=279 manual=102 scoped=0 errors=0`.
- Pre-existing `deep_sleep_not_mixed_with_lessons` fails; файл/код не менялись; deselected в focused suite.

## 5. Manifest / runbook

**Manifest dry-run на фактическом HEAD `b81ec52` (выполнен независимо):**

```json
{
  "deployed_sha": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "version": "2.58.238",
  "previous_sha": "f4040266013bb19374c24c39ed001ba1ccb815f4",
  "previous_version": "2.58.237",
  "dirty_tracked": false,
  "release_branch": "release/mod-acl-m5a3-m5b-2.58.238",
  "schema": 1
}
```

Dry-run выполнялся с временным `.deploy/release.json` предыдущего состояния 2.58.237; после проверки `.deploy` удалён. **Committed `manifest-dry-run.json` содержит `deployed_sha=7a36f4fc8` (bump), не финальный tip `b81ec52`.**

Runbook покрывает: single-process/ACL read-only, SQLite backup keep=2 без PG, exact SHA/manifest, restart, health/identity/served bytes, schema 48/DDL 0/NRestarts 0/journal, M5A semantic stage/reasons, M5B per-chat shared review checks, no positive ACL writes, bounded lag 2-3 cycles, disk cleanup keep=2, code-only rollback `f40402660`, RFL.

## 6. Blocking

**M5A-DR-238-01 (blocker, release identity):** runbook §1/§3 и committed manifest dry-run деплоят **`7a36f4fc8` (bump)**, а reviewed tip - **`b81ec52`**. Точный deployed SHA не совпадает с review tip; отдельной авторизации bump-SHA в assembly/runbook/evidence нет. Это не code defect: product bytes M5A/M5B равны candidates, docs/evidence-коммит product-neutral, фактический dry-run на `b81ec52` проходит. Но как написано, deploy выложит другой SHA, чем reviewed tip.

- **Repro:** `postdeploy-runbook-2.58.238.md` lines 9-12/42-54; `manifest-dry-run.json` line 3; `assembly.md` lines 9-22.
- **Expected:** deploy exact reviewed tip `b81ec52` (как 2.58.237 деплоил `f4040266`), либо явно авторизовать `7a36f4fc8` как deploy SHA с product-equality binding и зафиксировать оба SHA в assembly/runbook/manifest.
- **Actual:** runbook делает `checkout --detach 7a36f4fc8`, проверяет HEAD `7a36f4fc8`, manifest на `7a36f4fc8`; reviewed tip `b81ec52` в deploy identity отсутствует.
- **Fix:** docs-only runbook/assembly/manifest correction; product rebuild не требуется. После фикса код/тесты готовы к deploy.

## 7. Nonblocking

- **M5A-DR-238-02 (docs):** assembly line 35 говорит `d455d9025` parent `697a28f9e`; фактический parent - `4b79360c7` (evidence-only, 1 файл). Patch-id совпадает; product не затронут. Исправить docs.
- **M5A-DR-238-03 (docs-only N05):** `mac-exp-08.md` CRLF->LF; product equality M5A/M5B exit 0; остальные M5B-файлы совпадают с `a8a3d75a2`; product line endings не менялись.
- **M5A-DR-238-04 (test count):** мой 18-file set + M5B - 310 passed/1 deselected; assembly 312 - другой выбор 18 файлов; падений нет.
- **M5A-DR-238-05 (pre-existing):** 4 version-pin failures, те же node IDs; не candidate regression.
- **M5A-DR-238-06 (RFL):** M5B `MAC-EXP-08` REVIEW/RFL; live preprod pair GLOBAL OFF+CHAT ON / GLOBAL ON+CHAT OFF не выполнялась; `MAC-M5-01` PENDING (M5C/native question); whole-M5 не DONE; owner QA нет.
- **M5A-DR-238-07 (runbook robustness):** §3.3 использует candidate commits `697a28f9e`/`0907dbae6`; на production они доступны только если fetch принёс обе ветки. Надёжнее release content `f5567fccd`/blob hashes или явный fetch candidate branches.

## 8. Honesty / RFL

- M5A: 23 VERIFIED / 0 REVIEW / 1 PENDING (`MAC-M5-01`); 3 REVIEW закрыты review `86dc3f32e`; остальные строки не понижены.
- M5B: `MAC-EXP-08` REVIEW/RFL; live pair не выполнялась; M5C/M6 не начаты; whole-M5 не DONE.
- Deploy не выполнялся; SSH/prod/LLM не использовались; artifact - только этот review.
- RFL: exact-SHA fix (blocker); M5B live preprod pair; M5A/M5B postdeploy observation; MAC-M5-01; production lag/model 8192, exact worker_lost trigger, archive re-anchor (из 2.58.237); 4 pre-existing version-pin failures; no owner QA.
- Rollback code-only `f40402660` (2.58.237); DDL/settings/keys/overrides не откатываются; M5A/M5B данные аддитивны.

## 9. Команды и evidence

```powershell
# lineage / equality
git merge-base --is-ancestor f40402660 b81ec52
git rev-list --merges --count f40402660..b81ec52
git diff --quiet 0907dbae6 HEAD -- services/experience_diagnostics.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py
git diff --quiet 697a28f9e HEAD -- services/mca_experience_jobs.py tests/test_mod_acl_ux_m5b_shared_review.py

# tests on release tip
python -m pytest tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q
python -m pytest tests/test_mod_acl_ux_m5b_shared_review.py -q
python -m pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_mod_acl_ux_m2_resolver.py tests/test_mod_acl_ux_m2_consumers.py tests/test_mod_acl_ux_m2_capability_state.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q
python -m pytest <18 related files + M5B> -q -k "not deep_sleep_not_mixed_with_lessons"
python -m pytest <24 version-pin files> -q
node tests/js/round1025_hotfix7_shell_glass_heartbeat_test.js
node tests/js/round1025_hotfix8_shell_aurora_test.js
node tests/js/round1025_hotfix9_shell_flex_glass_aurora_test.js
node tests/js/round1025_hotfix10_glass_geometry_bg_test.js

# manifest dry-run on actual HEAD (temporary previous .deploy/release.json)
python tools/release_manifest.py --dry-run --repo-root <release-worktree>
```

- Release evidence hashes: `assembly.md` `902d429726450a52389ef7de8735da3db9f4e4a5d845917ebb347bb7e3879284`; `tests-2.58.238.json` `fa28b1cf61df095280931815fce3b8bfa91a5689aa0b6918dda333aaf6c1473d`; `manifest-dry-run.json` `4dfb99e494cecfd15a7929947dadedeee05455e260f9bff1ee42464e301bc463`; `postdeploy-runbook-2.58.238.md` `2c89574a4d7300cdfed29320cc4917592dce8bddaf466071fb84991c308c8e9a`.
- Product hashes: `experience_diagnostics.py` `dede0969adbd58ce249fb814cc3f02dd039f1988b2efb9e980df674a8bca62bc`; `mca_experience_jobs.py` `a74d2f1fc989d394648bbc9a211b70f55a1a0890c76cd7db606e6d86df6d0601`; M5A test `2d6364cba8416697250719e26dd6eefdd0e5e749c3c42bc0be3787f7510358f0`; M5B test `cd3f5b24a0c237e1ba3d346ee0ce20ce50c1381c093fd86a392bb898bb74189e`.
- Tip `b81ec52aa4834896c8e901269e69058612ae81bf` (tree `caf6ae38641a82d289424b40cdc4dc539225b71c`), content `f5567fccd4d7ebd95438a3f33754ce234929fb9e` (tree `5f7f337e1935da82c4131938da0a1c05339cfdfe`), bump `7a36f4fc847f4f51246457c02300d047acd565d6` (tree `e44e8e5bb233aa64bc8d548fbaf599cd733c50ef`), base `f4040266013bb19374c24c39ed001ba1ccb815f4` (2.58.237, tree `52fa9f0b755a0391d107a3d7737a4c26e92b6a9c`).