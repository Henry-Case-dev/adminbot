# P0 vote integrity audit — 2026-12-16

Branch: `fix/p0-vote-integrity`
Base: `7a24af11b8eb3edb348b7160ec3fe4ef75f60df7` (production observed HEAD, 2.58.351 lineage)
Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-VOTE-INTEGRITY-AUDIT-01`

Scope: read-only production state audit of active natural-deadline vote
`235506abaff844579b648dc51417decb` (order `ad403a76eb6b7b47a2e2425df4504098`,
chat `-1002661910336`, target `479167456`, deadline
`2026-12-16T06:07:17Z`), fail-closed vote-finalization reconciliation after Reviewer correction,
durable ballot spool ordering/fsync/ack audit, and experience archive-cap
behavior with `flags.budgets_enabled=false`.

No production writes, no production deploy, no workflow DB changes, no vote or
order mutation, no `AGENTS.md` edits. Production was inspected with read-only
SQLite URI (`mode=ro`) over authorized SSH; the spool directory did not exist
at observation time. No secrets or voter IDs are included in evidence.

Files:

- `production-state.json` — sanitized read-only production snapshot at
  `2026-12-16T03:53:18Z` (counts, policy, deadlines, order state, DB/spool metadata).
- `FINDINGS.md` — root causes, fix design, path matrix, deployment recommendation.
- `identity.txt` — base/branch/deployed identity and changed paths.
- `tests.json` — executed test commands and results (including inherited failures).
- `SHA256SUMS` — hashes of this evidence tree.
