# Self-diag golden CLI — fix for the defect found during the 2.58.255 deploy

Status: candidate ready for independent review. Not deployed.

## Defect (from the 2.58.255 postdeploy gate)

`python scripts/record_self_diag_golden.py` exited rc=2 with `ModuleNotFoundError` because running a script by path puts
`<repo>/scripts` on `sys.path`, not the repository root, and the golden module imports the `services` package. The
`python -m scripts.record_self_diag_golden` form worked, so the golden run recorded during the deploy (event id 628937,
37/37 passed, `false_diagnosis=0`, `code_sha=aa4e9098a…`) used the module form without any code change.

## Candidate

- Branch `fix/selfdiag-golden-cli`, base `aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9` (2.58.255, current production).
- `c7d8e59c1` — bootstrap: `ROOT = Path(__file__).resolve().parents[1]` plus a guarded `sys.path.insert(0, str(ROOT))`,
  following the existing convention in `scripts/evol_trace_factcheck_target.py`, `scripts/run_golden_questions.py` and
  `scripts/disable_dm_heavy_modules.py`. Same commit adds the CLI test.
- `815087f78` — the CLI test itself used `capture_output=True` and hit the known Windows `WinError 6` (invalid inherited
  stdin handle) on this runner. The test now passes an explicit `stdin=DEVNULL`, `stdout/stderr=PIPE`, which is stable.
  The assertion logic is unchanged.
- Worktree clean at the tip; no product behaviour, schema, analytics payload or version changed.

## Proof

Plain script path, foreign golden module that imports `services`, run from an unrelated working directory:

    PLAIN  rc=0  self-diag golden: cases=1 passed=1 failed=0 skipped=0 error=0 false_diagnosis=0 dirty=True
    MODULE rc=0  self-diag golden: cases=1 passed=1 failed=0 skipped=0 error=0 false_diagnosis=0 dirty=True

RED proof (discriminator): with the bootstrap block temporarily replaced by `pass`, the new test fails
(`1 failed`); after restoring the file from a byte copy the disk sha256 equals the git blob sha256
(`37afaadc279a1dc965bbe3f8f4ff8ea5fe483681c7f5a2e4fcb2857a2b7451ae`), so the restoration is exact.

Tests: `tests/test_record_self_diag_golden.py`, `tests/test_self_diag_samples.py`,
`tests/test_self_diag_analytics_sources.py` → **20 passed**.

## Honest limits

- The known base-red set was not re-run in this pass: the change touches one script and one test file and no shared
  runtime path. The previous release evidence for 2.58.255 records the base-red set as unchanged (12 failed, same names).
- The fix was completed after a server restart interrupted the original Builder session. The session had already committed
  `c7d8e59c1`; the remaining test-stability change (`815087f78`) was made during recovery. Independent review is therefore
  mandatory before any release; the author is not the approver.
