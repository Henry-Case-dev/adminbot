# Owner corrective 2026-11-28 — delivery reconciliation, release overhead, queue sources

Source: owner message in the running session, 2026-11-28 (after the 19:43 UTC+12 report).
Classification: existing workflow corrective, **not** a new functional epic, not a separate planning phase.
Applies to: the whole durable queue, the FC-TRUST-01 epic currently in flight, the registry/Reporter accounting and the existing test/release mechanisms.

## 1. Stop the accumulation of repeated delivery re-checks

Observed in the 2026-11-28 19:43 UTC+12 report: engineering delivery 4/65, registry-certified 26/65, queue 39, delivery reconciliation 25, optional observation 5. Many shipped tasks keep sitting in "needs reconciliation" although releases exist.

Required:
- one substantive reconciliation pass over the 25 reconciliation tasks using the existing durable queue, current_task, local requirement maps, saved reviews, release manifests, deploy evidence and the existing accounting tools;
- no repeated engineering acceptance or new research where the evidence already exists;
- distinguish: real unfinished work; implemented but genuinely undelivered work; delivered work with stale/incomplete accounting; optional runtime observation; real external technical blocker; registry error or incompleteness;
- if work is implemented, reviewed and delivered and the proof is in existing logs/release materials, restore the fact in the canonical registry and finish the engineering task;
- a later release, a new HEAD, a new worktree, a new report revision or a docs change does not by itself invalidate earlier delivery proof;
- renewed technical checking is justified only by a materially changed contract, a proven regression, a discovered defect or a concrete reason to doubt the result;
- do not require every historical proof to be refreshed to the current production version;
- absence of a new owner message, long observation or live subjective confirmation is not a closure blocker;
- never mark an unperformed check VERIFIED; engineering closure, delivery, evidence status and optional observation stay distinguishable;
- if genuinely undelivered work is found, restore its real scope, fix and deliver it through the existing procedure; do not close real unfinished requirements artificially.

## 2. Remove repeated mechanical release/testing barriers

Observed: commit `c3c0e1cb3` (RV-S6U3-01) needed a separate fix of the hard-coded SHA256 of `web/api/routes.py` in `tests/test_mca23_planned_vs_actual.py` although the corrective did not change product code; commit `cb47e6cbd` bumped 29 files / 34 version occurrences including many test files; the 2.58.272 assembly found six pre-existing snapshot/diff-guard failures that also reproduce on the previous production base.

Required:
- tests must protect functional contracts, permissions, security, data integrity, compatibility and regressions, not block permitted product evolution through whole-file hashes or version numbers;
- where an exact hash of an actively changing source file is used as a permanent behavioural test, replace it with a substantive contract check (routes, methods, permissions, invariants);
- keep cryptographic hashes of the reviewed candidate, the release manifest and the actually deployed artifact where they prove authenticity and release identity; do not mix release identity with a regression test that forbids any future file change;
- remove unnecessary duplication of the current version number in tests; use the canonical version source and verify the real correspondence of runtime/release components;
- do not require manual edits of dozens of test constants on every version bump when the constant is not itself a versioned contract;
- do not run the complete suite after every intermediate commit, documentation update, evidence refresh or service status change; `plans/project.md` full-run-before-commit rule must be brought in line with the current project size and acceptance procedure;
- perform proportionate checks of changed components; run the full set only with a technical reason or an actual mandatory release requirement;
- do not weaken security or reliability; do not replace independent checks with tautologies;
- fix the directly discovered repeating mechanisms, not every historical test; no separate test-infrastructure refactor epic.

## 3. Synchronize queue state, sources and the Reporter

Observed: even the 2.58.272 release branch carries `plans/progress_scope.json` (07.11 state, 44 tasks), `plans/workflow_state.md` (08.11 state, 2.58.162) and `plans/runtime_task.md` (historic `paused_by_owner`, 25.10), while the actual queue holds 65 tasks.

Required:
- establish which existing sources are authoritative and remove the contradiction; historical documents must not override the durable state, resurrect cancelled restrictions or force repeated completed stages;
- if published documents are historical snapshots, label them unambiguously; if they are used as current sources, bring them to the canonical state;
- no new parallel registry; no mass branch merges, no forced master update, no destructive Git operations;
- in the Reporter separate: total registered tasks; engineering-completed tasks; tasks with confirmed production delivery; genuinely unfinished work; real blocking technical circumstances; optional checks and observation;
- a task must not re-enter the active queue only because its description, source or accounting evidence needs administrative clarification;
- do not count the same tasks as independent work when they appear in several report sections;
- check task identity: identical titles such as `P0-CORRECTIVE` may be different source tasks; never merge or reopen them by textual name, use unique ids and actual sources;
- the two FC-TRUST items reported as "without source and owner" must be reconciled with the actual FC-TRUST-01 specification and assigned to existing roles; if they are erroneous, duplicate or obsolete accounting rows, fix the state source instead of inventing new requirements; do not leave undefined rows as a permanent blocker.

## 4. Finish current work and keep executing the queue

- FC-TRUST-01 continues to its remaining concrete requirements, necessary engineering verification and delivery;
- do not switch all agents to an administrative audit; the Orchestrator performs the reconciliation from existing data and distributes only the necessary technical corrections through the existing workflow;
- no separate large investigation of why development is slow; do not split this intervention into new epics, many tasks, separate approval cycles or a workflow-effectiveness acceptance;
- apply the standing BOUNDED ACCEPTANCE & LONG-TERM PRODUCT QUALITY rule to the whole current queue;
- no long observations or subjective acceptance to close engineering-complete tasks;
- real external limitations are not declared removed without basis, but exhaustion of one external path must not block available alternatives and independent development;
- do not create new WAITING_EXTERNAL merely because an old accounting record, a historical document or an optional confirmation could not be recovered;
- after fixing accounting and repeated barriers, continue the actual durable queue; finishing FC-TRUST-01, this corrective or any single epic is not a reason to stop while executable tasks remain;
- do not wait for the owner after publishing a report;
- the next regular report must briefly state: which previously delivered tasks were closed on existing evidence; what genuinely unfinished work remains; which repeated testing/release barriers were fixed; which registry/Reporter inconsistencies were removed; what is being executed next;
- do not create a separate task to prove that development became faster.
