# UR-C-SCHED - Independent review r1

Дата: 2026-11-29. Reviewer: independent exact-candidate review.

## Exact candidate and verdict

Candidate: `c451e0f93d0bf8246e2b231ff69108a369079344`

Parent/baseline: `46ed79a10f2da499af55a4d66d27fa9cf7834220`

Production reference: `9923cc41c1b5dc6508400ead94d4fbdec85640a9`

Verdict: **APPROVED_FOR_RELEASE_PREPARATION**.

This is approval of the exact evidence-only candidate for release preparation; it is not a delivery or production-verification claim.

## Scope and independent evidence

- `git show --stat` and the exact parent-to-candidate diff show one added file: `plans/features/unified-reply/evidence/ur-c-sched/builder-2026-11-29.md` (36 lines, no product or test delta).
- Direct object checks show the five authorized product/test files are present and byte-identical between parent and candidate. `services/slot_claims.py`, `tests/test_p0_hc_coverage.py`, and `services/chat_clock.py` are unchanged. No schema/migration, flag, UI, or media path is changed.
- Source inspection of the parent implementation confirms one `AsyncIOScheduler` interval job per service, `max_instances=1`, `coalesce=True`, and the shared `claim_slot_if_due` path. Claims use the existing composite slot identity `(kind, chat_id, local_date, local_slot)`; claim happens before the Summary side effect. The inspected claim code also preserves `fold=0`, same-local-day gap scanning, bounded due windows, `missed_slot_expired`, and fired-claim immutability with restricted fired=0 instant recomputation.
- Source inspection confirms Summary's manual path carries ChatClock context, Goodmorning keeps `GOODMORNING_TIME` as the wall-clock label, and the Goodmorning scheduler has no runtime read of `GOODMORNING_TZ`. Existing DM exclusion, per-chat schedule gate, target behavior, constructors, and legacy compatibility are retained in the unchanged implementation.
- `git diff --check` passes for the candidate diff. The Builder evidence hash is recorded in the handoff; the preflight hash independently matches `a80f2220e89b23b05bad8e43d48c6a3e4c8798067f93091a99b389582ecc8912`.

## Test evidence and limitations

The Builder reports the targeted and adjacent suites as **88 passed**, plus compileall and diff-check success. I did not re-run those 88 tests in this working checkout: the checkout's `HEAD` is `046a1fa8f950a966e858dbd191b576af1a8a3272`, not the candidate, and `tests/test_ur_per_chat_schedule.py` is absent there; the attempted command therefore stopped at collection with `file or directory not found`. This is an environment/evidence limitation, not a candidate failure, because the exact candidate tree contains the named tests and no test deletion occurs in the candidate diff. The local invocation also emitted the known pytest warnings for unsupported `timeout` and `timeout_method` options before collection stopped.

No material unresolved finding was found in the exact candidate. Production health, effective configuration, runtime logs, and deployment identity were not checked and remain outside this review; no deployment claim is made.

## Stable findings

None.