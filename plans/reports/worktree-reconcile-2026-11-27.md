# Workspace reconcile — 2026-11-27

Scope: `WorkspaceData` for repo `C:\Code\Python\adminbot`. Read-only inventory first
(`workflow_housekeeping.py inventory`), then lifecycle-based release. Free capacity was not
the reason: routine hygiene is owed regardless of the 153 GB that were free at the start.

## Released

Ten registered Git worktrees whose work had already been delivered, reviewed and deployed.
Each was checked individually: no modified tracked files, no unique detached commits, branch
refs preserved (no branch was deleted). The only untracked entries were reviewer artifacts
that already exist byte-identically in the canonical planning checkout (sha256 compared file
by file), so the worktree copies were duplicates.

| Worktree | Branch | Released because |
|---|---|---|
| `fix-selfdiag-ac11-uptime-…-c049eef2` | `fix/selfdiag-ac11-uptime` | 2.58.253 shipped; reviewer artifact duplicated in the main checkout |
| `mod-acl-ux-01-…-40924ee6` | `release/mod-acl-egress-2.58.254` | 2.58.254 deployed at `10f389d74`; delta review r2 duplicated |
| `mod-acl-ux-01-…-5a04095d` | `feat/mod-acl-s4-172-egress` | merged into 2.58.254; review r2 duplicated |
| `mod-acl-ux-01-…-75a10b81` | `feat/mod-acl-m1c` | merged into 2.58.252; six review files duplicated |
| `mod-acl-ux-01-…-a833f258` | `release/mod-acl-m1b-2.58.251` | 2.58.251 deployed at `ffdc6eadf`; tree clean |
| `mod-acl-ux-01-…-ed629f84` | `feat/mod-acl-m1b` | merged into 2.58.251; review duplicated |
| `mod-acl-ux-01-…-f68d0448` | `release/mod-acl-m1c-2.58.252` | 2.58.252 deployed at `b5bb71c7a`; delta review duplicated |
| `selfdiag-ac11-release-258253-…-53d77aef` | `release/selfdiag-ac11-2.58.253` | 2.58.253 deployed at `54546ab5b`; delta review duplicated |
| `unified-reply-…-4b645e38` | `release/ur-gb-2.58.250` | 2.58.250 deployed at `a64ecb89b`; tree clean |
| `ur-gb-rows-…-f35bd3b8` | `feat/ur-gb-rows` | delivered in 2.58.250; tree clean |

Three completed units were closed with `unit-close --apply` and verified with `unit-check`
(`unaccounted_count` 0): `mod-acl-ux-01 / vq-delta-2.58.222`,
`mod-acl-ux-01 / w2c-card-height-review-r1`, `self-diag-01 / deploy-2.58.253`.

Result: owned units 16 → 4, free space 153.5 GB → 162.4 GB (+8.9 GB).

## Retained (with reason and next release event)

- `vmq-slice-d-base-…-ebe13480` (detached): modified `tests/test_memory_period_vector_leg.py`,
  `tests/test_vmq_mem_period_intent.py` plus unique `tests/test_vmq_mem_slice_d.py` and
  `tests/fixtures/vmq_slice_d_labeled.json`. This is the RED base of the memory slice D lane;
  the uniqueness has not been proven disposable. Kept, not forced. Next event: the next VMQ
  slice that re-establishes these files, or an explicit confirmation that slice D landed.
- `vmq-onto-01 / qrng-ux-2026-11-25`: registered worktree path is not registered with Git
  (`unit-close` reports "not registered with Git"). Retained rather than deleted because the
  directory may still hold unique QRNG UX work. Next event: reconcile against QRNG rows.
- `WorkspaceData/runs/c742e4de9e92c489/` root: 66 loose scratch files (0.62 MB total) and 11
  unit directories (~14.5 MB, largest `mod-acl-ux-01-w2c-2-58-222` at 8.8 MB). Provenance is
  from finished October/November lanes; volume is negligible, so they were recorded rather
  than deleted. Next event: next housekeeping pass, after checking whether any file is still
  referenced by an open task.

No production access, no product change, no branch deletion, no `--force`.

## Second pass after release 2.58.256 (2026-11-27)

Released the three worktrees whose commits are now part of the deployed c974d3b81: ix/selfdiag-golden-cli (tip 815087f78),

elease/selfdiag-d6-2.58.255 (tip aa4e9098a) and eat/vmq-q07-field-stats (tip c7e6e95a3). Each was clean and its HEAD verified as an
ancestor of the deployed SHA; branches preserved; unit-close --apply reported cleanup_complete. Owned units 7 to 4, free space 159.4 to
162.1 GB. Retained unchanged: mq-slice-d-base (dirty, unique tests) and the qrng-ux-2026-11-25 registration (not registered with Git),
both with their earlier reasons.
