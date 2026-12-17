# P0-INCIDENT-SHOP-WORKER-WRITE-GATE-DEADLOCK-01 — hotfix 2.58.355

Evidence-only package for the urgent production hotfix on worktree
`/scratch/worktrees/b09e23f3a1543f6e/HOTFIX-SHOP-WRITEGATE-355`, branch
`hotfix/2.58.355-shop-writegate-offload`, based on production/evidence ref
`eb41c177e16c5b638bfdd4fa3f2642e5244d4659` (2.58.354 product
`c14067c2d`, tree `ef4c8a4b`). Product hotfix commit:
`04a1bab1a3189611273501ade366fe0a0cafef1f` (tree
`950ab9f791ce91a0b3d92ba6cebc0c73d014b251`).

The production incident stack was supplied by the owner (event loop hung in
`_shop_worker_loop` → `sweep_shop_windows` → `expire_due_drafts` → `atomic` →
`WriteGate.acquire_sync` → `Condition.wait`). This work reproduced the same
condition locally in `test_shop_writegate_offload_2_58_355.py`, fixed the
sweep/store write-gate usage, and added a fail-fast diagnostic guard in the
write gate. No production deployment, workflow marking, schema change, prompt
change or Law 14 change was made.

See `ROOTCAUSE.md`, `FIX.md`, `TESTS.md`, `GAPS.md`, `identity.json`,
`checks/` logs and `SHA256SUMS`.
