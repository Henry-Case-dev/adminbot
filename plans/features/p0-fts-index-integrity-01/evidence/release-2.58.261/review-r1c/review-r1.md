# Delta review — release 2.58.261 (pre-deploy)

Reviewer: independent delta review (subagent). Date: 2026-11-28.
Repo: C:\Code\Python\adminbot (canonical worktree set under WorkspaceData\worktrees\c742e4de9e92c489).

## Candidate

| item | value |
|---|---|
| branch | release/2.58.261 |
| tip at review start | 9f883c467 (evidence commit) |
| tip at review end | f0dc7d878 (3 docs/evidence commits added by the release lane during review) |
| product code SHA | 534c3c5c5 (bump), product tree unchanged since |
| deploy base | 7b68bd25 (2.58.260) |

Verified: `git merge-base --is-ancestor 7b68bd25 HEAD` = true, `534c3c5c5` is ancestor of HEAD.
Delta `534c3c5c5..f0dc7d878` = 30 files, ALL under
`plans/features/p0-fts-index-integrity-01/evidence/release-2.58.261/` — no product, test or tool files.

## Scope of change (base..tip)

Product files (exactly 6, nothing extraneous):
- `config/settings.py` — APP_VERSION 2.58.260 -> 2.58.261 only (1 line; comment body unchanged)
- `manage.py` — `memory fts-check` / `memory fts-repair` subcommands + print/exit-code wiring
- `services/database.py` — direct INSERT in `activate_dossier_generation` now also writes the FTS row (+7 lines)
- `services/dossier_rebuild_jobs.py` — `restore_user_snapshot` rewritten: FTS5 `'delete'` with OLD text, before/after `{id: fact}` diff, all inside one `write_transaction` (removed the broken `DELETE FROM graph_facts_fts WHERE rowid` best-effort pass)
- `services/memory_rebuild.py` — `inspect_graph_facts_fts` / `repair_graph_facts_fts` (+125 lines, new API only)
- `services/direct_chat_service.py` — VMQ D1 period_fill preservation (12+/2-)

`migrations/` and `services/pg_db.py`: 0 changes (verified independently). DDL delta 0.

Tests: `tests/test_fts_index_integrity_floor.py` (new, 7 tests), `tests/test_vmq_mem_slice_d.py` (+2 tests).
Remaining test edits = version pins only: every removed line in the whole `tests/`+`tools/` diff is
`2.58.260` (35 removed lines, all version literals / version-bearing meta lines). No assertions weakened
or deleted. `git grep '"2.58.260"' -- tests tools web manage.py services config` = 0 hits; 25 test files pin 2.58.261.

## Byte identity (git rev-parse of blobs, re-verified at final tip f0dc7d878)

| file | compared to | same |
|---|---|---|
| manage.py | afaac3e58 | yes |
| services/database.py | afaac3e58 | yes |
| services/dossier_rebuild_jobs.py | afaac3e58 | yes |
| services/memory_rebuild.py | afaac3e58 | yes |
| tests/test_fts_index_integrity_floor.py | afaac3e58 | yes |
| services/direct_chat_service.py | b34cd21d1 | yes |
| tests/test_vmq_mem_slice_d.py | b34cd21d1 | yes |
| web/api/routes.py | 7b68bd25 (base) | yes |

## Test discrimination (read the actual code, then executed)

`tests/test_fts_index_integrity_floor.py` is substantive, not tautological: real `DatabaseService` on a real
SQLite file, real FTS5 external-content table, assertions on `graph_facts` vs `graph_facts_fts_docsize`
counts, orphan/missing rowids, `MATCH` result sets, and CLI exit codes. Negative control included
(`test_clean_database_has_no_fts_discrepancy`), plus a "too far" guard is present on the VMQ side
(`test_admissible_profile_replaces_period_row_but_not_base`).

RED reproduced by me on base worktree (7b68bd25) with the new test file copied in:
`6 failed, 1 passed` — and for the RIGHT reasons:
- `assert docsize == facts` -> `assert 2 == 1` (real orphan docsize after INSERT OR REPLACE UNIQUE conflict)
- `_match_ids(db,"трактор") == []` -> `assert [1] == []` (old tokens survive text replacement)
- dossier portrait: `assert 1 == 0` (fact written outside the index)
- inspect/repair/CLI failures = ImportError / argparse invalid choice (new API genuinely absent on base)
- the 1 pass is the intended negative control.

GREEN on tip: `tests/test_fts_index_integrity_floor.py + tests/test_vmq_mem_slice_d.py +
tests/test_vmq_oldrow_person_delivery.py` = **69 passed** (7 + 43 + 19), reproduced independently.

## Independent counterexample (beyond Builder's tests)

Own probe (temporary, removed afterwards): (a) restore the same snapshot 3x — index stays
`ok=True facts=1 docsize=1 orphan=0 missing=0` on every pass (idempotent, no docsize growth, no duplicate FTS rows);
(b) restore a snapshot whose row replaces the text with an empty string — old token no longer matched
(`old_token_hits=[]`), index still `ok=True docsize==facts`. Both hold.

## Bump / manifest / evidence

- `APP_VERSION = "2.58.261"` at tip; `raw/bump-verify.txt`: 29 files, 34/34 changed line pairs differ only by the
  version literal, `non_version_changed_lines=0`, identical EOL profile to base (crlf=3665 bare_lf=0).
- `raw/manifest-deploy.json`: `previous_sha=7b68bd25`, `previous_version=2.58.260`, `version=2.58.261`,
  `dirty_tracked=false`, `deployed_sha=534c3c5c5` (code-assembly pointer, same convention as 2.58.260 where
  manifest recorded the code tip e967d1d0 while the branch tip was 7b68bd25).
- `raw/manifest-rollback.json`: code-only rollback to `7b68bd25`; consistent with DDL delta 0 (no schema rollback needed).
- `raw/SHA256SUMS`: 28 entries, I recomputed **all 28 — 28/28 match, 0 bad, 0 missing**.
- `assembly.md`: working-file blob == HEAD blob at every check (the transient ` M` status is an mtime/CRLF artifact;
  hash-object matched HEAD blob both times). No evidence tampering.
- assembly §11 cites reviewer artifact `rev-261/review-r1.md` sha256 `fb58b2b5…`; the file exists and its SHA256 is
  exactly `fb58b2b5e128f3bdc78208d62b6a429f9cafc82d24d8c8343102c498d75c89b7` — the recorded verdict is backed by a
  real artifact, not fabricated.

## Findings

No blocking findings. Verdict is APPROVED_FOR_DEPLOY for product tree `534c3c5c5` (= tip `f0dc7d878`, which differs
only by evidence files).

- **F-261-DR4 (BACKLOG_ONLY, process/observability):** the release branch tip moved twice while the pre-deploy
  review was running (`9f883c467` -> `f7261e43f` -> `f0dc7d878`, evidence-only each time). Consequence: a review
  verdict is bound to a SHA that is no longer the tip. I re-verified blob identity and the evidence-only nature of
  the delta at `f0dc7d878`, so this candidate is covered — but deploy must record the actually deployed SHA, and a
  newer tip carrying product/test changes would require a new delta review.
- **F-261-DR5 (BACKLOG_ONLY):** `manifest-deploy.json.deployed_sha` (`534c3c5c5`) is not the commit that will be
  deployed if the branch tip is pulled. Same convention as 2.58.260, so not a regression, but a literal
  SHA-equality post-deploy check against the manifest would falsely fail; compare version/tree or record the tip.
- **F-261-DR6 (BACKLOG_ONLY):** assembly §11 was committed before this review finished and points to reviewer
  artifacts living in a temp directory (`…\Temp\opencode\rev-261\`), i.e. outside the repo and not durable.
  Hash was verified now; a future reader cannot re-verify it.

## Limitations

- Did not deploy and did not run against production data; `fts-repair` on a large production index was not
  executed (runtime/ops check, not a code-correctness claim).
- Full suite not run (not required for this delta); focused 69 + adjacent evidence files accepted.
- No UI surface changed in this release (CLI + memory pipeline + one retrieval-profile helper), so
  Playwright / Browser Use checks are not applicable.

## Verdict

**APPROVED_FOR_DEPLOY**