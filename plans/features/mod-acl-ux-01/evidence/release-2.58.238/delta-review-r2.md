# Release 2.58.238 - re-review M5A-DR-238-01 (release identity)

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only re-review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет SSH, production, deploy, LLM и заявления VERIFIED.

```json
{
  "review": "2.58.238 M5A-DR-238-01 re-review",
  "verdict": "APPROVED_FOR_DEPLOY",
  "release_tip": "e64e837f07d6d8d2a81ceb9203192e808e9cd212",
  "deploy_sha": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "content": "f5567fccd4d7ebd95438a3f33754ce234929fb9e",
  "bump": "7a36f4fc847f4f51246457c02300d047acd565d6",
  "base": "f4040266013bb19374c24c39ed001ba1ccb815f4",
  "branch": "release/mod-acl-m5a3-m5b-2.58.238",
  "trees": {
    "release_tip": "344dcc3fd666e79f68cb4b4a077c15f55c3e8703",
    "deploy": "caf6ae38641a82d289424b40cdc4dc539225b71c",
    "content": "5f7f337e1935da82c4131938da0a1c05339cfdfe",
    "bump": "e44e8e5bb233aa64bc8d548fbaf599cd733c50ef",
    "base": "52fa9f0b755a0391d107a3d7737a4c26e92b6a9c"
  },
  "identity_blocker": {
    "id": "M5A-DR-238-01",
    "status": "CLOSED",
    "evidence": "runbook §1/§3 exact b81ec52aa; manifest-dry-run.json deployed_sha=b81ec52aa; assembly/tests JSON reviewed_deploy_tip=b81ec52aa; post-review docs-only commits 903999705/e64e837f0 not deployed"
  },
  "post_review_tip": {
    "commits": ["903999705", "e64e837f0"],
    "diff": "only 4 evidence files release-2.58.238",
    "product_test_config_diff": 0,
    "deployed": false
  },
  "product_equality": {
    "content_vs_deploy": "exit 0",
    "m5a_code_vs_deploy": "exit 0",
    "m5b_code_vs_deploy": "exit 0"
  },
  "tests": {
    "m5a": "24 passed",
    "m5b": "11 passed",
    "combined": "68 passed",
    "related": "310 passed, 1 deselected on my 18-file set + M5B (Builder 312 - different selection)",
    "version_pins": "856 passed, 4 failed - same 4 pre-existing node IDs",
    "js": "HOTFIX7/8/9/10 OK",
    "py_compile": 0,
    "diff_check": 0,
    "plan_gate": "inventory=279 manual=102 scoped=0 errors=0",
    "no_rebuild": "product/test/config unchanged after b81ec52aa; prior test evidence remains valid"
  },
  "manifest": {
    "deployed_sha": "b81ec52aa4834896c8e901269e69058612ae81bf",
    "version": "2.58.238",
    "previous_sha": "f4040266013bb19374c24c39ed001ba1ccb815f4",
    "previous_version": "2.58.237",
    "dirty_tracked": false,
    "release_branch": "release/mod-acl-m5a3-m5b-2.58.238",
    "schema": 1
  },
  "blocking": [],
  "nonblocking": [
    "M5A-DR-238-02",
    "M5A-DR-238-04",
    "M5A-DR-238-05",
    "M5A-DR-238-06"
  ],
  "addressed": [
    "M5A-DR-238-03",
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
  "next_action": "DevOps may deploy exact b81ec52aa per runbook; post-review docs-only tip e64e837f0 is not deployed. Reviewer does not deploy."
}
```

## 1. Identity blocker - закрыт

**M5A-DR-238-01 (CLOSED).** В r1 runbook/manifest деплоили bump `7a36f4fc8`, а reviewed tip был `b81ec52aa`. Теперь:

- runbook §1: reviewed/deploy tip `b81ec52aa`, деплоить exact `b81ec52aa`; post-review docs-only commits после `b81ec52aa` не деплоятся;
- runbook §3: `checkout --detach b81ec52aa`, `git rev-parse HEAD = b81ec52aa`, manifest ожидает `deployed_sha=b81ec52aa`, previous `f40402660`/2.58.237;
- `manifest-dry-run.json`: `deployed_sha=b81ec52aa`, version 2.58.238, previous `f40402660`/2.58.237, `dirty_tracked=false`;
- assembly: reviewed/deploy tip `b81ec52aa`, content `f5567fccd`, bump `7a36f4fc8`; post-review docs-only correction не деплоится;
- tests JSON: `reviewed_deploy_tip=b81ec52aa`, manifest `b81ec52aa`.

Post-review docs-only commits `903999705`/`e64e837f0` идут после deploy SHA; `git diff b81ec52aa..e64e837f0` - только 4 evidence files release-2.58.238; product/test/config diff **0**; `git diff --check` 0. Exact deploy SHA и reviewed tip теперь совпадают.

## 2. Product equality / rebuild

- `git diff --quiet f5567fccd b81ec52aa -- services/experience_diagnostics.py services/mca_experience_jobs.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py tests/test_mod_acl_ux_m5b_shared_review.py` - exit 0.
- `git diff --quiet 0907dbae6 b81ec52aa -- services/experience_diagnostics.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py` - exit 0.
- `git diff --quiet 697a28f9e b81ec52aa -- services/mca_experience_jobs.py tests/test_mod_acl_ux_m5b_shared_review.py` - exit 0.
- `git grep 2.58.237` на `e64e837f0` - только `config/settings.py` historical Prior; активных пинов 2.58.237 вне config нет.
- Product/test/config не менялись после `b81ec52aa`; rebuild не требуется. Тесты остаются валидными: M5A 24, M5B 11, combined 68, related 310/1, version-pin 856/4 same 4, JS 4x, `py_compile` 0, `git diff --check` 0, plan gate 0.

## 3. Runbook / manifest

Runbook покрывает: single-process/ACL read-only, SQLite backup keep=2 без PG, exact SHA/manifest `b81ec52aa`, restart, health/identity/served bytes, schema 48/DDL 0/NRestarts 0/journal, M5A semantic stage/reasons, M5B per-chat shared review checks, no positive ACL writes, bounded lag 2-3 cycles, disk cleanup keep=2, code-only rollback `f40402660`, RFL. M5B live preprod pair GLOBAL OFF+CHAT ON / GLOBAL ON+CHAT OFF остаётся RFL, не часть деплоя.

**Manifest dry-run на deploy HEAD `b81ec52aa`:** `deployed_sha=b81ec52aa`, version 2.58.238, previous `f40402660`/2.58.237, `dirty_tracked=false`, branch `release/mod-acl-m5a3-m5b-2.58.238`, schema 1. Совпадает с committed `manifest-dry-run.json`.

## 4. Nonblocking / addressed

- **M5A-DR-238-02 (still open, docs-only):** assembly line 39 chain `4b79360c7` -> `d455d9025` -> `697a28f9e` -> `a8a3d75a2` correct, but line 40 still says "`d455d9025` - parent `697a28f9e`". Фактически `d455d9025` parent `4b79360c7`, `697a28f9e` parent `d455d9025`. Product/identity не затронуты; исправить docs-only.
- **M5A-DR-238-04:** мой related count 310/1 vs assembly 312 - разный выбор 18 файлов; падений нет.
- **M5A-DR-238-05:** 4 version-pin failures pre-existing; те же node IDs; не candidate regression.
- **M5A-DR-238-06:** M5B `MAC-EXP-08` REVIEW/RFL; live preprod pair не выполнялась; `MAC-M5-01` PENDING (M5C/native question); whole-M5 не DONE; owner QA нет.
- **M5A-DR-238-03 (addressed):** N05 `mac-exp-08.md` CRLF->LF docs-only; product equality exit 0.
- **M5A-DR-238-07 (addressed):** runbook §3.3 использует release content `f5567fccd` + product-equality diff; candidate commits не обязательны для preflight.

## 5. Вердикт / deploy

**`APPROVED_FOR_DEPLOY`.** Блокирующих дефектов нет. Деплоить **exact `b81ec52aa4834896c8e901269e69058612ae81bf`**; release tip `e64e837f07d6d8d2a81ceb9203192e808e9cd212` - docs-only после deploy SHA и не деплоится. Rollback code-only `f40402660` (2.58.237). RFL: M5B live preprod pair; M5A/M5B postdeploy observation; MAC-M5-01; production lag/model 8192, exact worker_lost trigger, archive re-anchor; 4 pre-existing version-pin failures; no owner QA.

## 6. Команды и evidence

```powershell
git diff --name-status b81ec52aa..e64e837f0
git diff --stat b81ec52aa..e64e837f0 -- services tests config
git diff --check b81ec52aa..e64e837f0
git diff --quiet f5567fccd b81ec52aa -- services/experience_diagnostics.py services/mca_experience_jobs.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py tests/test_mod_acl_ux_m5b_shared_review.py
git diff --quiet 0907dbae6 b81ec52aa -- services/experience_diagnostics.py tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py
git diff --quiet 697a28f9e b81ec52aa -- services/mca_experience_jobs.py tests/test_mod_acl_ux_m5b_shared_review.py
git grep -l 2.58.237 e64e837f0 -- tests tools handlers web services config
```

- Evidence hashes (tip `e64e837f0`): `assembly.md` `3cf4f1387d233760389782a2a80b710fd9b35a41d0b8cd4af9a6d0f55a747015`; `manifest-dry-run.json` `47b8b8c9d7efd254f077b3e161109f226b7e92e4fe7ada39ef0ee2070f5e125f`; `postdeploy-runbook-2.58.238.md` `e90980a06b292e3de813b6b05eeee0bc3fc11387fb9b953819117069c61a23b0`; `tests-2.58.238.json` `9d07230e8f1ae61c9dae7442302ea8e0569285af2abfd80e4bf4b7b25bd51d70`.
- Diff `b81ec52aa..e64e837f0` hash `9c2d7ee27b9280da4e7c7dd3137c8b95acd1b509`.
- Release tip `e64e837f07d6d8d2a81ceb9203192e808e9cd212` (tree `344dcc3fd666e79f68cb4b4a077c15f55c3e8703`), deploy `b81ec52aa4834896c8e901269e69058612ae81bf` (tree `caf6ae38641a82d289424b40cdc4dc539225b71c`), content `f5567fccd4d7ebd95438a3f33754ce234929fb9e` (tree `5f7f337e1935da82c4131938da0a1c05339cfdfe`), bump `7a36f4fc847f4f51246457c02300d047acd565d6` (tree `e44e8e5bb233aa64bc8d548fbaf599cd733c50ef`), base `f4040266013bb19374c24c39ed001ba1ccb815f4` (2.58.237, tree `52fa9f0b755a0391d107a3d7737a4c26e92b6a9c`).