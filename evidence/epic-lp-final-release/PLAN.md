# EPIC-LP-FINAL-RELEASE-01 — single assembly plan

Status: planning input for the assembly Builder. Not an acceptance or a second
queue. Production base is `d9cb8af` (2.58.345). Final version target is
`2.58.346`. No deploy before assembled review and rendered/virtual acceptance.

## Inputs

| Slice | Exact input | Base / note |
|---|---|---|
| Production | `d9cb8afbd428fc7118957be5d1515d32230c1bcb` | deployed 2.58.345 |
| Moderation/panel/commercial | `cc03a4c77f760ff44042eef7c49e41ce2dcb7ec9` | includes accepted staged `1dd0292ad`; canonical card, commercial path, panel target provenance, duration selection |
| Shop enablement + admin UI | `b4f3396a1f7c9ed8edc24623f33545e55c80b297` | includes r5 `40288d66e` (frontend a68, calendar `0caf`, agentic initial) and admin/Mini App polish |
| Owner-free final | pending r3 commit on `cfaf3d56` | F2 residual free copy, F4 shared material payload; Python only |
| Web/Mini App final | pending r4 commit on `331fbdb8` | F4-free/paid, F6 paid status, package identity; web only |
| Personality | `012dcbc0c` + test-only `4bcba948b` | based on old `1f5e45b60`; apply only its 8 commits, never merge the old branch wholesale |
| Agentic tasks | `755bd326a` | based on `1fd2908de`; apply commits after `1fd2908de` (`28465d110`, `627b9cffc`, `1bb6d18df`, `35219b5e7`, `755bd326a`) |
| Media normalization | `da0be8e42` | based on production; spaced/compound media tokens and exact L1 fixture |
| Reservation ownership | `d377d6ee2` | per-order contributions, store/database migration |
| Calendar r11 | `3924b7b6a` | based on `1fd2908de`; apply `61c15e2b0`, `9d5b27d3b`, `505dcf69c`, `3924b7b6a` (r5 already has `0caf`) |
| Timers preview race | `6cba1876b` | web app/index + JS test |
| Visual admin | already in `b4f3396` | source approved; visual pending on assembled |

## Recommended order

1. Create a branch from `cc03a4c` (worktree
   `/scratch/worktrees/b09e23f3a1543f6e/EPIC-LIVING-PERSONALITY-2ef6a0d1792c-021a9de6`).
2. Merge `b4f3396` with `--no-commit`. Known conflicts: 10 paths —
   `handlers/shop_panel.py`, `services/direct_chat_service.py`,
   `services/shop_moderation_intake.py`, `services/shop_panel.py`,
   `services/shop_service.py`, `tests/js/shop_duration_selection_test.js`
   (add/add), `tests/js/shop_ui_test.js`,
   `tests/test_shop_duration_selection_01.py` (add/add), `web/app.js`,
   `web/index.html`.
   - Keep A's panel continuation/target provenance/stale callback behavior.
   - Keep B's frontend a68, admin UI, calendar `0caf`, agentic initial.
   - Combine signatures: `thread_id`, `replace_proposal`,
     `expected_revision`; `get` supports `product_key=None` plus `thread_id`.
   - Use `bool(indefinite)` where both sides express the same flag.
   - Web: combine admin/free summary, offer epoch, price wording; then the
     later web r4 input is authoritative for free/paid status copy.
   - Tests: union; run both suites.
3. Apply owner-free r3 (merge/cherry-pick its two product commits). It is a
   sibling of `cc03a4c` over `1dd0292`; expect conflicts in panel/intake free
   copy and tests. Owner-free is authoritative for free payment wording and
   the shared material payload; preserve A's panel target/my-continuation.
4. Apply web r4 (merge/cherry-pick its commits over `d9cb8af`). Web r4 is
   authoritative for free/paid checkout text, paid no-debit, paid
   delivered/executing status, active filter; preserve B's admin UI.
5. Cherry-pick personality's 8 commits; resolve only its 9 changed files
   against the current tree. Do not checkout old-base files.
6. Cherry-pick agentic commits after `1fd2908de`; resolve `shop_service`,
   `shop_panel`, `shop_moderation_intake`, `direct_chat`, `managed_directives`,
   `shop_task_effect/plan`, tests.
7. Cherry-pick calendar r7-r11; resolve `shop_service`, `shop_panel`,
   `handlers/shop_panel`, `handlers/shop_votes`, web, tests.
8. Cherry-pick media `da0be8e42` and, if still needed, `208093cba`; use the
   most complete tokenizer that accepts spaced/compound/underscore tokens and
   keep the exact deployed L1 fixture/test. Do not accept unknown tokens.
9. Cherry-pick reservation `d377d6ee2`; verify database/store migration,
   per-order contributions, no empty-order legacy row, rollback.
10. Cherry-pick timers `6cba1876b`; run the JS timer race test.
11. Bump `config/settings.py` `APP_VERSION` to 2.58.346 with an accurate
    release note, update `plans/docs/param-registry-round1025.meta.md` pin;
    no new DDL beyond already approved migrations; verify schema revisions.
12. Run combined tests, node tests, virtual/rendered harnesses; record
    pre-existing failures with base reproduction.

## Hard constraints

- Do not merge old branches wholesale: personality is based on 2.58.297;
  agentic/calendar share provisional `1fd2908de`; a raw merge would revert
  production or duplicate slices.
- Do not add new product behavior, limits, a second pricing engine, a second
  renderer, a regex postprocessor or a monolithic handler.
- Preserve owner-managed prompts, persona, prices, ACL, payment, refunds,
  ledger, votes, targets and idempotency.
- No owner question unless a real product fork/access blocker is proven.
- Do not deploy/claim acceptance; finish at a frozen candidate + evidence.

## Required evidence

`evidence/epic-lp-final-release/`: identity (candidate/tree/base/parents),
full changed-files list, candidate/base diffs, raw combined test logs,
pre-existing-failure reproduction, rollback commit, known gaps, exact
version/schema, virtual/rendered evidence paths. Reviewer/executor evidence
must bind to the exact candidate and cover the five `visual_scope` surfaces.
