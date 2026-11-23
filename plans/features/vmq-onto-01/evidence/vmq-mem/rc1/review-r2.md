# VMQ-MEM-RC1 (B1) - re-review RC1-R1-01 (redirect capacity edge)

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-23 (UTC). Режим: read-only re-review; единственная запись - этот артефакт в master checkout. Код/тесты/карта не менялись. Нет deploy/SSH/LLM/прод.

```json
{
  "review": "VMQ-MEM-RC1 (B1) facade re-review",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "a5fee8c7dfd70db92e402bb1ecb75f97679cf6ad",
  "parent": "a0858eea48fd2ab1a8c28f470ad5fb565d8c6e6a",
  "base": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "contract": "08851280ecf189a4ac90cb81048f0747ca9c9611",
  "blocker_status": {
    "RC1-R1-01": "CLOSED"
  },
  "scope": {
    "product_files": ["services/mca_episodes.py"],
    "product_added": 2,
    "test_added": 57,
    "evidence_updated": ["candidate.diff", "implementation.md", "red.txt", "tests.txt"],
    "other_product_files": 0,
    "ddl": 0,
    "acl": 0,
    "ui": 0,
    "embedding": 0,
    "map_or_progress_touched": false
  },
  "edge": {
    "legacy_over_limit_plus_redirect": "200 legacy 1005..1204, new 0",
    "id_dupe": "legacy wins; one row, no duplicate",
    "mapped_excluded_rejected": "unchanged, tests pass",
    "output_limit": "<= 200",
    "legacy_below_limit": "new fills remaining (new 188 in fixture)",
    "scoring_filters": "unchanged"
  },
  "tests": {
    "focused": "10 passed",
    "affected": "162 passed",
    "red_parent": "test_rc1_redirect_over_limit... fails on a0858eea4",
    "green": "both new tests pass on a5fee8c7d",
    "py_compile": 0,
    "diff_check": 0,
    "snapshot": "before 200/192/9..16; after 200/188/5..16; rejected 3/4 absent"
  },
  "rows": {
    "VMQ-MEM-02": "REVIEW",
    "VMQ-MEM-03": "REVIEW",
    "VMQ-MEM-04": "REVIEW"
  },
  "rc1_bindable": true,
  "rc1_bound": false,
  "b_closure": false,
  "whole_vmq_verified": false,
  "rfl": [
    "RC1 is pool-level only; downstream _episode_candidates top_k/scoring unchanged; 3/14 may persist",
    "<Old_Episode> episode channel and legacy message-refs = RC7/RFL; no B closure",
    "vector/L1/Writer and snapshot age 2.58.225 vs deployed 2.58.238",
    "snapshot probe before algorithm is a local replica, not the live 2.58.238 process",
    "no MEM-02/03/04 VERIFIED; no whole-VMQ"
  ],
  "next_action": "PM may bind RC1 as an increment; VMQ-MEM-02/03/04 remain REVIEW; no VERIFIED and no whole-VMQ. Reviewer does not edit map."
}
```

## 1. Scope / fix

- Candidate `a5fee8c7d` (tree `1c5e5d3d49ea113217840fefc0158172893bcbc3`), parent reviewed `a0858eea4`, base `b81ec52aa` (2.58.238).
- Diff `a0858eea4..a5fee8c7d`: `services/mca_episodes.py` **+2**; test +57; evidence (candidate.diff, implementation.md, red.txt, tests.txt). Других product-файлов, DDL/ACL/UI/embedding, map/progress/workflow нет.
- Fix: legacy SQL `NOT EXISTS (SELECT 1 FROM mca_story_redirects r WHERE r.old_kind='story' AND r.old_id=CAST(l.id AS TEXT))` **до** `ORDER BY/LIMIT`; post-filter redirect оставлен defensive no-op; mapped/excluded/rejected/id-dupes/sort/output не менялись; scoring/filters не менялись.

## 2. Edge / RC1-R1-01 closed

- **Legacy > limit + redirect:** 205 active legacy 1000..1204, redirect `old_id=1000` с `updated_at=5000`, 50 new, limit 200. Independent run: **200 legacy 1005..1204, new 0**, missing none. Old code `a0858eea4` даёт 199 legacy 1006..1204 + 1 new (RED test fails).
- **Id-dupe:** new story id '5' + legacy id 5 -> one row, legacy wins, no duplicate; test passes.
- **Mapped/excluded/rejected:** existing tests pass; SQL filters unchanged.
- **Legacy < limit:** new fills remaining; fixture new 188, total 200; tests pass.
- **Output:** не больше limit; sort `updated_at DESC/id ASC`; deterministic.
- **Scoring:** `_episode_candidates`/filters не менялись.

## 3. Tests / RED / snapshot

- Focused: `pytest tests/test_vmq_mem_rc1_episode_facade.py -q` -> **10 passed**.
- Affected: `pytest tests/test_vmq_mem_rc1_episode_facade.py tests/test_mca05_episodes_stories_round1027.py tests/test_mca07_retrieval_context_round1027.py tests/test_p0_old_lore_quarantine.py tests/test_vmq_m1_episode_contract.py -q` -> **162 passed**.
- RED on parent `a0858eea4`: `test_rc1_redirect_over_limit_does_not_consume_capacity` fails `assert all(kind=="legacy_story")`; id-dupe test passes on parent (test gap, not code fix).
- GREEN on `a5fee8c7d`: both new tests pass; `py_compile` 0; `git diff --check` 0.
- Snapshot probe read-only (independent run): before 200/192/legacy 9..16; after 200/188/legacy 5..16; rejected 3/4 absent. Snapshot JSON unchanged; probe unchanged.

## 4. RFL / rows / bind

- RC1 - **pool-level**, не B closure: downstream `_episode_candidates` top_k/scoring не менялся; 3/14 может сохраняться; нужен downstream замер.
- `<Old_Episode>` episode channel и legacy message-refs 5..16 = RC7/RFL; no B closure.
- Vector/L1/Writer/latency и snapshot 2.58.225 vs deployed 2.58.238 = RFL; snapshot probe - локальный replica, не live 2.58.238.
- Rows: `VMQ-MEM-02/03/04` -> **REVIEW**, VERIFIED не добавляется; RC1 **bindable** как инкремент; `b_closure=false`; no whole-VMQ.
- PM может привязать RC1; Reviewer map не редактирует.

## 5. Команды / evidence

```powershell
cd C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-mem-rc1-a13843763f4d-daea29ec
python -m pytest tests/test_vmq_mem_rc1_episode_facade.py -q
python -m pytest tests/test_vmq_mem_rc1_episode_facade.py tests/test_mca05_episodes_stories_round1027.py tests/test_mca07_retrieval_context_round1027.py tests/test_p0_old_lore_quarantine.py tests/test_vmq_m1_episode_contract.py -q
python -m py_compile services/mca_episodes.py tests/test_vmq_mem_rc1_episode_facade.py
git diff --check a0858eea4..a5fee8c7d
python plans/features/vmq-onto-01/evidence/vmq-mem/rc1/snapshot_probe.py
```

- Candidate `a5fee8c7d` tree `1c5e5d3d49ea113217840fefc0158172893bcbc3`; parent `a0858eea4` tree `e495001e5ff3d3ebc2c1a6c04fbd9f58fa3b1ad3`; base `b81ec52aa` tree `caf6ae38641a82d289424b40cdc4dc539225b71c`; diff hash `c806f6c62a558c30dd73f685a58be9e3f658637c`.
- Service sha256 `125d5be927f1acc9d0f53483a349c3cfc4972f2dbb61fb541d55115466187240`; test `e834d8674e67f89036053677e47c02ced3202189e6069a6813b892da94a845d3`; implementation `08237b124f12f2f35a08f2081f6c10a965e9aa9010f62fd60dec72b65e5827b0`; snapshot JSON `8426b07893d8de0a49ddd561ff916d517e255736fa327cf927dd8bd321a3dcc4`; probe `bfdf32dca713f4d09c8782ef1edd0481c563851fe560809dde6b5c9d99e90329`; tests.txt `833791be18f876c202bf9a61e4e609e6a755b01a3d27a8c3e698841e5fb50294`; red.txt `2a9c039241537e45fdb6bb8748f63cc86fc0352eab1772dd5ba9d8063a34da34`; candidate.diff `c3d4e647db80f54457f145d522a3e0122914390b63e97c20ca985dace03172f0`.