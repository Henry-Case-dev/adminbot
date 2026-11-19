# MEM-07 run-0 redaction (2026-11-19)

The original run-0 artifact contained one personal display-name in the X1 subject topic (`time08.X1_reference.subject.topic`, `controls.X1.reference.subject.topic`). The value was replaced with `[redacted-personal-topic]` in `mem07-independent.json`; the summary has a dated redaction note, and the hashes file records the original invalid sha256.

This run is **NOT valid acceptance evidence** (MEM-07 Needs Evidence): the config report is wrong, the logs were deleted, and the run must be reissued with a filtered X1 topic and the corrected harness. Do not bind this run to any row.

The original commit `3b16781a8` is local history; it must not be pushed. The redaction commit is on master.
