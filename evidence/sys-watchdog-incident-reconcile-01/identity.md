# SYS-WATCHDOG-INCIDENT-RECONCILE-01 — identity

- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/SYS-WATCHDOG-INCIDENT-RECONCILE-01`
- Branch: `fix/sys-watchdog-incident-2026-12-15`
- Base: `03cfcb3cd0fccd06d196f52e3150c2ed5e264f48`
- Production HEAD (read-only check, 2026-12-15): `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d`
- Production DB schema observed: `PRAGMA user_version = 64`; `mca_incidents` lacks additive `job_evidence_json` until migration v65 is deployed.
- Owner directive: `MASTER-DOCS-INTEGRATION-20261214/plans/owner_inputs/2026-12-15-systemic-checkup-fixes.md` §3.
- Scope: existing `mca_incidents` + `TaskJobStore.prune` retention integration + migration v65; no new watchdog/queue/recovery stack, no deploy/version bump/AGENTS/workflow changes.
