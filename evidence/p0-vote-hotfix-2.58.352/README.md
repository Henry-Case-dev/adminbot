# P0 vote-integrity hotfix 2.58.352

Minimal release branch from production base `7a24af11b8eb3edb348b7160ec3fe4ef75f60df7`
(2.58.351/P0 release) for the natural-deadline production vote
`235506abaff844579b648dc51417decb` (closes `2026-12-16T06:07:17Z`).

Included:
- cherry-pick of critical commit `2057d771e` as commit `86826958a`
  (`fix(votes): reconcile native poll totals with durable ballots`):
  native option counts persistence, frozen-policy worst/best reconciliation for
  lost native ballots, write-ahead durable ballot/closed-poll spool with
  file+directory fsync, and `DurableUpdateDispatcher` polling acknowledgement
  gate for `poll_answer`/`poll`.
- minimal 2.58.352 version/docs bump (`4bc1b8627`): `APP_VERSION`, registry
  meta, README current version refs, CHANGELOG 2.58.352 entry with preserved
  2.58.351 history.

Excluded intentionally: memory/experience archive-cap commit `9553a07ea`,
audit evidence commit `dc787b5eb`, and all unrelated Living Personality changes.

No production writes, no deploy, no vote/order mutation, no `AGENTS.md` or
workflow edits. Active production vote/deadline/schema are preserved.

Evidence files: `identity.txt`, `tests.json`, `rollback.md`, `SHA256SUMS`.
