# Identity — release/2.58.348-lp-fixes

Generated from the release worktree; all commits verified with `git rev-parse`.

## Base and candidate

| Role | Commit | Tree |
|---|---|---|
| Master base start (deployed 2.58.347 + docs/CI/cleanup) | `3bafd1bc6b4eb68c16d2e6ce5db5a8402888c5a2` | `65b0deec04241cb4a798a2ccd9fff48a08ebb628` |
| Deployed 2.58.347 product | `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` | `3c1c32238f2a9aa9236cb82422c66f37996cbc26` |
| Merge 1: pricing r6 | `4ec138fe6` | `2c4ad43f029e063470a418dbce750b11598e8297` |
| Merge 2: event-context | `aacad2099` | `88815588bc777c015fa57c3659b9aab23bad1846` |
| Merge 3: limits removal | `5e8d9f413` | `79feb778b57a95fb8f37e42703ec7b920a5782a3` |
| Merge 4: arch extraction | `b24d95120` | `9bd443a40290327101c07b091dc9ed5ff66c0c63` |
| **Code candidate (release bump)** | `0e2edcdda0adadb97ca119e54da4aecea3046df9` | `6865f72d18183cf0b5cf73a5c9ef5f8f9349be77` |
| Release candidate (+ evidence) | `HEAD` after evidence commit | recorded in final report |

Full code candidate: `0e2edcdda0adadb97ca119e54da4aecea3046df9`.
Branch: `release/2.58.348-lp-fixes`. Worktree:
`/scratch/worktrees/b09e23f3a1543f6e/RELEASE-2.58.348-20261214`.

## Input branch tips verified

| Branch | Tip commit | Subject | Merge-base with base `3bafd1bc6` |
|---|---|---|---|
| `fix/moderation-pricing-r6-2026-12-14` | `b3d9cfe131130ec7eb5fea553bb2f6a394d6511a` | evidence(moderation): record independent APPROVED review for pricing r6 fix | `aa245e0ca` |
| `fix/shop-task-event-context-2026-12-14` | `41b98a132aa994034a2bfb294cd44e8e86be4e6d` | evidence(shop): record independent APPROVED review for event-context fix | `5c4d86729` |
| `evidence/limits-removal-executor-2026-12-14` | `025dbe38cb5b8ae63d6a5c7215640f64b78597e3` | evidence(limits): record independent APPROVED review R3 for executor proof | `74fcbadc` |
| `refactor/arch-extract-2026-12-14` | `4980d28f9b26e6c5c0ebf6e6f514cda9cd279e00` | refactor(shop-panel): move tier-wait preview predicates into service | `aa245e0ca` |

All four tips were present identically on `origin` at assembly start
(`git ls-remote` verification). None was an ancestor of `3bafd1bc6`.
Ancestry is preserved by `--no-ff` merge commits; no rebase, no force push,
no history rewrite.

## Approved review references

| Slice | Review file at branch tip | SHA-256 |
|---|---|---|
| Pricing r6 | `evidence/moderation-pricing-r6-2026-12-14/REVIEW.md` | `4b81d724a6ad6552c1e15f109843331d12f1effb9b4a09f3a535f084c204801f` |
| Event context | `evidence/shop-task-event-context-01/REVIEW.md` | `3271dad00f64f1a47d354cbfb33c89561cf162caff900e847fc9ac17c033d9b6` |
| Limits removal | `evidence/limits-removal-74fc-review/REVIEW-R3.md` | `84245fd72381202ab35480657e9687d302d89d9324f916afdffe49c8b0caf5ec` |
| Arch extraction | no REVIEW file in branch/tree | gap disclosed in README/TESTS |

## Version / schema read

- `APP_VERSION` runtime import and literal: `2.58.348`.
- `plans/docs/param-registry-round1025.meta.md` pin: `2.58.348`.
- `tests/version_contract.py::assert_version_contract()`: OK.
- Global migration head: `max(step.version for step in
  DatabaseService.migration_steps()) == 64`; v64 step name
  `directive_event_content_v64`.
- `SHOP_SCHEMA_VERSION == 55`.
- Raw output: `logs/identity-version-schema.log`.

## Environment

- Python: `/scratch/oc-abvenv312/bin/python` 3.12.16 (pytest 9.2.0).
- Node: v22.24.0.
- Git: 2.39.5; user `Executor <executor@local>`.
- Docker: not installed (compose validation skipped honestly).
