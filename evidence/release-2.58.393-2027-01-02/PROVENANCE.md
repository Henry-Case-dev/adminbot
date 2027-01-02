# Provenance — 2.58.393 integrated release candidate

- Branch: `release/2.58.393-integration-2027-01-02`
- Base / production-line 2.58.392: `829a835a0a7fd5f3b16ed19cf49481c3ad782548`
  (`release/2.58.392-p0`; production deployed HEAD `2fac582f4a396117e5c48cc0f217fe62ec74eadc`,
  product/test candidate `bb6ea993003ed7889c8e61131331c97a3129890e`)
- Followup-FC-BASIS-DATE (`followup-fc-basis-date-2026-12-25`, origin tip
  `97aac4bac54dc1e0bdc16dd2b481db1d869ff4ea`, base is ancestor of this branch):
  - product/tests `a3f7f33ac1d84cc2e18b9627c24d24a83e1bf602` -> cherry-pick `cb51cfe83395713ac06fb809c27567f8bb1bdca0`
  - review record `97aac4bac54dc1e0bdc16dd2b481db1d869ff4ea` -> cherry-pick `0577cf4a994ab02e145d6ddc7e50a6277ca24b87`
- AUDIT-390-DIRECTIVE-TOPIC (`audit-390-directive-topic`, origin tip
  `6a46ec4032cf271c897c5cf23083c15dcd7d16d3`):
  - included commits: `ef0a55d86` (owner input), `fccd3a4e3` (shop/planning product),
    `5f64b60f8` (pre/post evidence), `325ad1d1f` (Action Router product/tests),
    `77d5ae28d` (evidence), `6a46ec403` (independent review-r2)
  - merged via `859aa84e73aa662aa5f4524cbc0794fa58ec1569` (parents
    `0577cf4a9`, `6a46ec403`), old line merge-base `69676d2b2` (already an ancestor
    of the 2.58.392 base; no unrelated old changes imported)
- VMQ-ONTO-01 (`vmq-onto-reconcile-2026-12-25`, origin tip
  `08e5482ca18878c8ec9708945dff436e003cfc32`, product/tests
  `516b6227e81c3213fca29ff70b55f1bda6398091`, reviewed evidence/map tip `87bc783e7`):
  - included commits: `b7b757334` (S-01/S-02/U-01/U-02 product/tests),
    `0f3b5fa8e` (map + evidence; repeats owner input doc byte-identically,
    blob `3d03617bb3267c6ec7e1ac0ed389d2a84559fcfe`), `516b6227e` (truthful health/IBM
    DB/mobile product/tests), `dbfc164ac`, `d263a45f3`, `8544ec4d0`, `87bc783e7`
    (evidence/map reconciliation), `728294f19`, `a0cf973a8`, `08e5482ca` (review records)
  - merged via `b32c02f6d0063d8d83dbecbbe021837c13564f62` (parents
    `859aa84e7`, `08e5482ca`), old line merge-base `58faeb54c` (2.58.389 lineage)
- Merge-tree verification: `git merge-tree --write-tree <parent1> <parent2>` reproduces
  both merge trees byte-for-byte (`b4a5a180...` for audit, `004debb8...` for VMQ), so
  both merges were clean `ort` merges with no manual conflict resolution or hidden edits.
- Release metadata bump commit: `2a3de7663cb5ddf1b5435dbb09d0e9c13c09bb4b`
  (`APP_VERSION = "2.58.393"`); final schema-note clarification + this evidence are in
  the release metadata/evidence HEAD of the branch containing this file.
- Unpublished/unrelated changes: none imported from other branches/worktrees; no changes
  to media, boot, owner prompts/personality/Style/Expression, tariffs, PERMsoc, auth/RBAC.
- No push/deploy/SSH/production changes were performed by this preparation step.
