# Git publication — 2026-12-14

Owner restored write access with a repository-scoped SSH deploy key. The
standard Git authorization is configured in the shared repository config; no
key content, credentials or session data is recorded here.

Remote: `git@github.com:Henry-Case-dev/adminbot.git` (push); HTTPS remains the
read/fetch URL.

## Published refs verified with `git ls-remote --heads origin`

| Ref | Published SHA | Local ref |
|---|---|---|
| `refs/heads/release/2.58.347-lp-fixes` | `e190000bc0ab459788bec7780d1e787c75f63ad5` | same |
| `refs/heads/feat/living-personality-2026-12-11` | `70c8d8aecc837bdbffa596c1b7a58b141ef9f56d` | same (before the validation-bundle commit) |
| `refs/heads/release/2.58.346-living-personality` | `8d74ae81e9dc4fc3fc5f8b10e353ffe9f87926d8` | same |

The release row now includes the independent evidence commit
`e190000bc0ab459788bec7780d1e787c75f63ad5` on top of `6bc4810a`: identity/diff/
ancestry, force-added raw logs, combined base/candidate runs, production
lineage and the read-only legacy shortfall check. Product tree remains
`4534099541956190bd58813ab6a6f5c97fc91a04` (code candidate `7a069494`).
See `/workspace/adminbot/evidence/epic-lp-release-347-validation/` for the
self-contained validation bundle (same files, `sha256sum -c` clean).

`release/2.58.346-living-personality` is the evidence-only child of the
actually deployed 2.58.346 commit `70a34a62db228831c9209329a904a34441e6eb29`;
`git diff 70a34a62 8d74ae81 -- . ':!evidence'` is empty, so its product tree
is the deployed tree.

## Commands and safety

- `git push --porcelain origin refs/heads/release/2.58.347-lp-fixes:refs/heads/release/2.58.347-lp-fixes`
- `git push --porcelain origin refs/heads/feat/living-personality-2026-12-11:refs/heads/feat/living-personality-2026-12-11`
- `git push --porcelain origin refs/heads/release/2.58.346-living-personality:refs/heads/release/2.58.346-living-personality`

No force push, no history rewrite, no indiscriminate staging. Pushes contain
the accumulated product, tests, owner documentation/AGENTS.md update, release
evidence and working-branch checkpoints. The live SQLite queue, `.env`,
`deploy-credentials.txt`, private keys and Telegram sessions are not tracked.

## Secret scan before publication

A path-only scan of tracked files found no tracked `.env`, credentials,
private-key, session or production database file and no `deploy-credentials.txt`
in the tracked history. Matches in tests/scanner reports were inspected with
values redacted: they are fake/regression tokens, public aiogram test vectors
and documentation examples, not live credentials. The key's content was not
read or printed.

## Executor/worktree publication

The release worktree
`/scratch/worktrees/b09e23f3a1543f6e/EPIC-LP-RELEASE-01-d2dcad687a27-4ec44b07`
resolved the same SSH push URL and `core.sshCommand`; a push dry-run from that
worktree reported `HEAD:refs/heads/release/2.58.347-lp-fixes [up to date]`.
Active executor worktrees share the repository config and therefore use the
same standard Git authorization. No Docker or global harness changes were
made.

## Remaining

Remote publication is complete. Controlled deployment of the reviewed
2.58.347 candidate and the moderation acceptance continue separately; a push
does not mean merge, acceptance or deployment.
