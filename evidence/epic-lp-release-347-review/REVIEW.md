# Independent review — EPIC-LP-RELEASE-01, candidate 6bc4810a

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8b9b6b6affetV4JE4MKBeRGT8` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. The Reviewer was read-only and could
> not access the external release worktree.

## Verdict: NEEDS_FIXES (evidence gaps; no confirmed product defect)

**Candidate:** branch `release/2.58.347-lp-fixes`, HEAD
`6bc4810a8fa164d9918e99126fc8a754851b3302`; code candidate
`7a0694942b888d6afa876ab0eab13f7244017632`, declared tree
`4534099541956190bd58813ab6a6f5c97fc91a04`. Base `255a8d14`, tree
`9cbfeee4`; version declared `2.58.347`.

**Review evidence path:** `evidence/epic-lp-release-347-review/REVIEW.md`
(this file; the read-only session did not create it).

## Independently confirmed

- Git ref/reflog: branch created from `255a8d14`; sequential merge commits of
  exact `74fcbadc`, `95f95842`, `8b55a0d1`; code commit `7a069494`; evidence
  commit `6bc4810a`. The former bundle contained ref `7a069494`.
- Source independent reviews exist and are bound to exact fix SHAs:
  - `evidence/moderation-fix-74fc-review/REVIEW.md` — `74fcbadc`/`43e547f6`,
    APPROVED; F1/F2/F7 and F3–F6, real-L1.
  - `evidence/shop-task-shortfall-fix-95f-review/REVIEW.md` —
    `95f95842`/`c0e8678d`, APPROVED; RED on base → GREEN, 920 passed /
    4 base-identical.
  - `evidence/shop-ui-css-320-review/REVIEW-FINAL.md` — `8b55a0d1`/`262afbad`,
    APPROVED; product diff only `web/static/app.css` (+7 lines),
    121 passed / 5 JS, 320/390/1280.
  - `evidence/moderation-fix-d08e-r3/` — exact source/real-L1 for
    `74fcbadc`; `evidence/shop-ui-rebuild-1f97-bu/` — independent Browser Use
    on parent `1f977c19`, where the 320 clip was found.
- No test removal/weakening in the available fix diffs; no new `skip`/`xfail`;
  4+5 base-identical failures are historical debt, not regressions of these
  fixes.
- Base `255a8d14`: APP_VERSION `2.58.346`; prior J1–J5 143/143 and preview
  28/28; schema 55/63 in prior evidence; `255a8d14` differs from `60235`
  by a copy-only `shop_panel.py` change and one star glyph.

## Material findings

1. **P1 — declared logs are absent from the evidence commit.**
   Expected `evidence/epic-lp-release-347/logs/` with raw candidate/base-red
   logs in `6bc4810a` and `SHA256SUMS`. In the commit only 9 files exist;
   `logs/` is absent. `.gitignore:46-47` ignores `logs/` and `*.log`, so logs
   did not enter the commit without `git add -f`. Impact: base-identical proof
   is not reproducible from a clean checkout/bundle; `SHA256SUMS` references
   missing files. This blocks the "no candidate-only regression" proof.
2. **P1 — exact identity/diff/scope of the candidate not confirmed.**
   Expected `git rev-parse` tree of `7a069494` = `45340995…`; diff
   `255a8d14..7a069494` only three fixes + version bump; `6bc4810a` changes
   only `evidence/`. The Reviewer could not access the external release
   worktree (`Permission denied: external_directory`), so `BATCHES.md`,
   `git-identity.txt`, logs and diff were not read. Only merge order via
   reflog was confirmed, not the merge-result bytes.
3. **P1 — combined seam proof not established.**
   Expected a combined moderation + shop UI + shortfall (+ prompt
   registry/version pins) set on the exact candidate and base `255a8d14`, with
   identical failure sets and candidate-only = 0, no skip/xfail/removed tests.
   Only isolated fix-review runs were available; no release combined run was
   confirmed by reading or an independent executor.
4. **P1 — visual acceptance on the exact candidate is incomplete.**
   Expected Playwright + independent Browser Use on the exact candidate for
   affected states. For `8b55a0d1` there is independent Playwright
   (320/390/1280), but Browser Use ran on parent `1f977c19` and found the
   320 defect; it was not rerun on fixed `8b55a0d1`. For `74fcbadc`, visual
   evidence is local Chromium, 6 cards × 360/1024, no official
   Telegram/Browser Use. `evidence/shop-ui-css-320-review/` has no BU artifact
   for the fixed CSS. Impact: mandatory visual proof missing; not a confirmed
   visual defect, but not PASS.
5. **P1/P2 — production lineage and scope relative to deployed 2.58.346 not
   confirmed.**
   `60235` has base `70a34a62` (production 2.58.346); `255a8d14` is a copy-only
   continuation. Release 2.58.347 therefore carries the integration delta
   `60235`, whose review was merge-correctness only, without independent
   tests/visual. Need to verify ancestry `70a34a62 → 255a8d14 → 7a069494` and
   enumerate the full diff `70a34a62..7a069494` with prior approval coverage
   for each change. Rollback to 2.58.346 also requires factual verification of
   `services/database.py`/`shop_store.py` and migration history.
6. **P2 — legacy shortfall rows.**
   Prior review `95f95842` left a caveat: pre-fix active/executing directives
   with inflated `_runs_completed` may be misread after restart. Need a
   read-only production check or explicit normalization before deploy. Not a
   new-path defect, but a real shortfall/refund risk.
7. **P2 — publication bundle did not contain the evidence commit.**
   The old bundle pointed at `7a069494`; branch HEAD is `6bc4810a`
   (evidence-only). A bundle push would not match the reviewed HEAD. Either
   rebuild the bundle on `6bc4810a` or record a code-only push explicitly.
   (Orchestrator note: the branch was published directly over Git; the remote
   ref is `6bc4810a`, and the temporary bundle was removed.)
8. **Non-blocking:** F7 save-failure branch has no separate regression
   (`74fcbadc` review); 1 pre-existing skip + 2 prompt-audit failures are
   base-identical; real Telegram/Stars/refund/`/paysupport` and the official
   WebView were not checked; no secrets/sessions found in available evidence,
   but raw candidate logs were not read — secret scan required.

## Required independent executor work

A separate non-authoring executor (not an author of `74fcbadc`, `95f95842` or
`8b55a0d1`) must perform:

1. **Identity/scope.** In the candidate worktree:
   - `git rev-parse HEAD HEAD^{tree} 7a069494^{tree}` → expected
     `4534099541956190bd58813ab6a6f5c97fc91a04`; `git status --porcelain`
     empty.
   - `git diff --name-status 255a8d14 7a069494` → only the union of the three
     fixes + version-bump files; `git diff --check`;
     `git diff-tree -r --name-only 6bc4810a` → only `evidence/`.
   - For each fix, `git rev-parse <fix>:<path>` equals
     `git rev-parse 7a069494:<path>` for affected product/test files except
     the version bump; otherwise explain the resolution.
   - `git merge-base --is-ancestor 70a34a62 255a8d14` and
     `255a8d14 7a069494`; list `git diff 70a34a62..7a069494` and map prior
     approvals. If `70a34a62` is not an ancestor, that is a blocker.
2. **Tests.** Run the exact combined set from `BATCHES.md` on `7a069494` and
   `255a8d14`; expect identical failure sets, candidate-only = 0, no
   skip/xfail/removals. Minimum: moderation r3, shortfall, shop panel/web/
   intake, `test_shop_ui_css_320.py`, `test_shop_ui_rebuild_fix_255a.py`,
   prompt seals/registry, version pins, JS shop suite. Save logs as tracked
   files (not ignored) and include them in `SHA256SUMS`.
3. **Version/schema.** `APP_VERSION = "2.58.347"`; version-contract tests;
   `services/database.py`/`shop_store.py` without schema diff to `255a8d14`;
   `user_version=63`, shop schema `55`; no DDL; rollback to 2.58.346 code-only.
4. **Visual (Playwright + Browser Use on exact candidate):**
   - admin shop settings 320/390: the voting-timers / inherited-global-table
     row fully inside `.shop-kv` and viewport, `overflowNodes=[]`, 1280
     unchanged;
   - member `/web/shop` 320/390/1280: storefront/tabs/counters/free-paid
     checkout/active/purchases, no horizontal overflow;
   - Telegram moderation cards 360/1024: preview/confirm/result from
     `74fcbadc`, no internal tokens, real buttons/effect.
   PASS on both engines with screenshots and JSON bound to
   `APP_VERSION=2.58.347` and the exact commit.
5. **Evidence/security.** `git ls-files evidence/epic-lp-release-347` +
   `sha256sum -c` from a clean checkout; every manifest entry tracked.
   Secret-scan logs/evidence without printing values; no `.env`, credentials,
   Telegram sessions or private data.
6. **Legacy shortfall.** Read-only production/directives check: no active
   pre-fix rows with inflated `_runs_completed`, or prepare normalization
   before deploy.

## Short Russian outcome

The branch and merge order agree with the three already approved fixes; the
available fix reviews show no test weakening, and base `255a8d14` has strong
prior evidence. But release 2.58.347 cannot be approved on the current package:
the evidence commit lacks the declared raw logs, the exact tree/diff/version
were not read in the read-only session, combined tests were not confirmed, and
the fixed 320 state and moderation cards have no independent Browser Use. This
is NEEDS_FIXES on evidence, not a confirmed product defect. Deployment is not
claimed.
