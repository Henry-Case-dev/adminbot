# P0 vote-integrity hotfix 2.58.352 (reviewer-corrected)

Minimal release branch from production base `7a24af11b8eb3edb348b7160ec3fe4ef75f60df7`
(2.58.351/P0 release) for the natural-deadline production vote
`235506abaff844579b648dc51417decb` (closes `2026-12-16T06:07:17Z`).

Included:
- `86826958a` cherry-pick of critical vote/spool/update-gate commit
  `2057d771e`;
- `4bc1b8627` version/docs bump to 2.58.352 (`APP_VERSION`, registry meta,
  README refs, CHANGELOG entry preserving 2.58.351);
- `c943afe93` cherry-pick of Reviewer-corrected reconciliation commit
  `0309a8eb4` from `fix/p0-vote-integrity`: once any native/durable mismatch
  is observed, recorded durable choices are not assumed retained and unknown
  native voters are not assumed eligible. Strict-majority feasible sets prove
  approval only feasible if native yes>0 (so positive native yes is honest
  `VOTE_FAILED incomplete_ballots` with no motion); native yes=0 is reliably
  rejected without invented numbers; legacy quorum>0 mismatches and malformed
  native data fail closed. Native option persistence, write-ahead spool/fsync
  and polling acknowledgement gate are preserved.

Excluded intentionally: memory/experience archive-cap commit `9553a07ea`,
audit evidence commit `dc787b5eb`, and all unrelated Living Personality changes.

No production writes, no deploy, no vote/order mutation, no `AGENTS.md` or
workflow edits. Schema preserved (`user_version 64`, shop schema 56), prompt
seals `intent-10/edit-06` and `FACTORY_SET_SHA256_12 487057e586e7`.

Evidence files: `identity.txt`, `tests.json`, `rollback.md`, `SHA256SUMS`.
