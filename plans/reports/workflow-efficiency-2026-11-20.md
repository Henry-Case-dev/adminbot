# Workflow efficiency audit — 2026-11-20

Scope: the TIME-03/W2c work in this session. This is a short diagnostic and a minimal proposal, not a new epic, gate, or approval layer.

## Observed cost drivers

1. **Long, unbounded delegations.** Builder/Reviewer/DevOps sessions ran for hours, were interrupted, and carried a very large conversation. Several subagents were replaced after errors or context growth.
2. **Repeated full-suite runs.** The full Python suite (21k tests, ~43 min) was run more than once; broad JS/Python sweeps were repeated by Builder and Reviewer. Most of those results were already in the evidence.
3. **Repeated large snapshots.** The S1-S7 acceptance recreated a ~4.5 GB production snapshot for each attempt; several attempts failed on harness/config/reference issues before producing acceptance data.
4. **Ad-hoc harnesses and provenance drift.** G2/S1-S7 harnesses were built/rebased per attempt; `CANDIDATE_SHA`, config import, and reference reachability were fixed only after failed runs. Some failures were harness defects, not product defects.
5. **Acceptance discovered late.** TIME-03's 7-scenario matrix and W2c's production-like card height were treated as final gates only after implementation; local synthetic fixtures (short titles, stubs) did not represent production data/font/DPR.
6. **Duplicate review/test work.** Builder and Reviewer independently ran the same focused/broad suites; the Reviewer also re-ran large sets to confirm baseline-identical failures.
7. **Append-only workflow state.** `plans/workflow_state.md` grew into a very large append-only paragraph; agents repeatedly re-read it, adding context cost without new decisions.
8. **No phase handoff boundary.** Implementation, harness repair, review, release assembly, deploy/rollback, and re-fix continued in the same context/session instead of handing off a compact checkpoint.

## Minimal verifiable changes (proposal)

1. **Phase checkpoint + fresh session.** At each phase (contract, implementation, review, release, deploy), write a 15-line checkpoint: candidate SHA, evidence paths/commands/results, open blockers, next role. Start the next phase in a fresh subagent/session from that checkpoint. Do not pass the full chat. Suggested threshold: >150k context or >2 failed review cycles → handoff.
2. **One evidence manifest per task.** A single JSON/MD manifest records the exact commands, counts, artifact hashes, and known pre-existing failures. Builder writes it; Reviewer reuses it and runs only targeted independent checks/mutations. No duplicate full-suite runs.
3. **Canonical harness on the candidate base.** Commit the harness with `CANDIDATE_SHA`, config-provenance checks, and fixtures on the exact product base; smoke it before a production run. No rebase/expected-SHA workaround after approval.
4. **Risk-based test ladder.** Focused/targeted tests before each dispatch; the full suite once at release assembly; Reviewer runs targeted checks, not the full suite, unless a specific risk requires it. One acceptance snapshot per run, shared by baseline and candidate.
5. **Production-like acceptance fixture.** Include long/real content, production font/DPR/viewport, and one deployed-byte smoke for UI changes before declaring release preparation. Synthetic fixtures remain useful for unit tests but are not the acceptance gate.
6. **Upfront critical-vs-backlog contract.** Freeze the few blocking functional checks and the backlog list before implementation; do not turn a 7/7 matrix or full-suite perfection into the release gate.
7. **Compact workflow state.** Keep the top checkpoint and the latest 1-2 phases; archive older sections. Do not append full narratives to the active state file.
8. **Time-boxed delegations.** Each subagent gets a concrete phase output and a stop condition; long background jobs have one owner and a single run; no review delegation starts a full suite without an explicit reason.

## Guardrails

Do not reduce Reviewer independence, weaken acceptance, hide defects, or replace necessary checks with a timeout. The changes above remove duplicated/repeated work and context overhead; the Reviewer still inspects the real implementation, tests assertions, and uses targeted counterexamples.
