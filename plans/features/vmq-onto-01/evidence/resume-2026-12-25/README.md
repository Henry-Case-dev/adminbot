# VMQ-ONTO-01 — reconciliation of non-VERIFIED rows against delivered releases and evidence

- **Role:** Builder. **Date:** 2026-12-25.
- **Branch / local HEAD:** `vmq-onto-reconcile-2026-12-25` at `b7b7573343ce77cf94eeefa93285d87e48fc3588` (`VMQ S-01/S-02/U-01/U-02: truthful provider health, IBM runtime split and status funnel UI`) on base `58faeb54c` (2.58.389 lineage). **No push, no deploy, no production writes, no workflow.db writes.**
- **Owner clarification:** `plans/owner_inputs/2026-12-25-audit-release-2.58.386-390.md` copied byte-identically into this branch (`sha256 521a49adccd963b4ca0cef8917453c298e08e9ab747e9836aab4e087d47e864c`).
- **Scope:** audit/reconcile all 45 non-VERIFIED rows of `plans/features/vmq-onto-01/requirements-map.json` against actual delivered code/releases and existing evidence. No product changes for the S-03/QAN funnel defects; those are reported as overlap with the separate `AUDIT-390-VMQ-FUNNEL` task.

## Counts (72 additional rows; `total_required: 73` including VMQ-A-01)

| State | Before | After | Change |
|---|---:|---:|---|
| VERIFIED | 27 | 27 | 0 (no promotion without candidate-bound acceptance; no fake PASS) |
| REVIEW | 17 | 29 | +12 |
| READY_FOR_LIVE | 7 | 7 | 0 |
| PENDING | 21 | 9 | −12 |

Moved `PENDING → REVIEW` (12): `Q-02`, `Q-03`, `S-01`, `S-02`, `U-01`, `U-02`, `R-04`, `QM-01`, `QM-02`, `QM-03`, `QM-04`, `QM-09`. All other non-VERIFIED rows keep their prior status. `Q-04` and `QM-08` remain `PENDING` with `blocked_external=true`.

## Honest evidence classes used below

- **Delivered code:** code and review/release facts recorded in Git history/release docs; deployment facts are cited from existing release records only (this task did not deploy).
- **Simulation-verified:** local/isolated real-handler, temp SQLite, seeded UI or Playwright checks recorded under this evidence directory or existing continuation evidence.
- **Live/external still open:** real external providers, live Telegram, real IBM QPU/credentials, production postdeploy facts, or missing independent Reviewer acceptance. None is claimed as PASS.

## Row reconciliation (all 45 non-VERIFIED rows)

| Row | Status before → after | Delivered code / review / release | Local or simulation evidence | Honest remaining / external |
|---|---|---|---|---|
| V-01 | REVIEW → REVIEW | Historical candidate-bound Approved entry (`c97c06e45c`, 2.58.203) remains; historical `vmq-v/deployed-review-2026-11-15.md` is absent in current lineage. | Present `plans/features/voice-transcription-recovery-01/evidence/replay-2026-11-18.md`; existing row evidence. | Real incoming Telegram voice/video-note live observation pending; do not invent missing historical artifact. |
| V-02 | REVIEW → REVIEW | Historical candidate-bound Approved entry (`c97c06e45c`); historical review path absent in current lineage. | Existing row evidence; recovery replay present. | Real Telegram voice bundle/live observation pending. |
| V-03 | REVIEW → REVIEW | Historical candidate-bound Approved entry (`c97c06e45c`); historical review path absent. | Existing row evidence; recovery replay present. | Real live Writer payload with incoming voice pending. |
| V-04 | REVIEW → REVIEW | Historical candidate-bound Approved entry (`c97c06e45c`); historical review path absent. | Existing row evidence; recovery replay present. | Live pending/failed/restart race analogue pending. |
| O-04 | READY_FOR_LIVE → READY_FOR_LIVE | Existing implementation/probe and historical status retained. | Existing row evidence present. | Postdeploy live trace observation pending; no new live claim. |
| Q-02 | PENDING → REVIEW | Independent round-2 **PASS** (`evidence/release-2.58.381-vmq/independent-review/round2/REVIEW.md`) for reviewed candidate `cd4116b38` / fix `1b4f1590d`; deployed 2.58.381 at `f04fb2cd1`. | `evidence/vmq-q0/failover-matrix.json`; `evidence/continuation-2.58.380/review-fixes-probe.json`; focused tests. | Live external provider failover matrix not executed; no `VERIFIED`. |
| Q-03 | PENDING → REVIEW | Independent round-2 **PASS** for `cd4116b38` / `1b4f1590d`; deployed 2.58.381 `f04fb2cd1`. | `evidence/vmq-q0-ibm/demand-first-events.json`; `review-fixes-probe.json`; focused tests. | Real QPU/credentials (`Q-04`/`QM-08`); bounded adaptive wait and late/fresh usage classes not complete in this slice. |
| Q-04 | PENDING → PENDING (`blocked_external`) | No real IBM QPU job acceptance. | `evidence/vmq-q0-ibm/demand-first-events.json` is local only. | Requires real IBM credentials/QPU; never VERIFIED on simulation. |
| Q-05 | REVIEW → REVIEW | Independent round-6 **PASS** (`evidence/release-2.58.385-vmq/independent-review/round6-q05-q06/REVIEW.md`) for `704e39416`; deployed 2.58.385 `e01594fa2`. | `evidence/vmq-q0-ibm/pool-race-restart.json`; local controlled handlers. | Live preprod/QPU evidence and real IBM hardware remain external. |
| Q-06 | REVIEW → REVIEW | Independent round-6 **PASS** for `704e39416`; deployed 2.58.385 `e01594fa2`. | `evidence/vmq-q0-ibm/purity-replay-audit.md`; local controlled handlers. | Live preprod/QPU evidence and real IBM hardware remain external. |
| I-01 | REVIEW → REVIEW | Independent round-5 **PASS** (`evidence/release-2.58.384-vmq/independent-review/round5-consumer-nochange/REVIEW.md`) for `deb5874d3`; deployed 2.58.384 `38c4ecb0b`. | `evidence/continuation-2.58.381/consumer-influence-probe.json`. | Real preprod `consumer-memory.json` pending. |
| I-02 | REVIEW → REVIEW | Independent round-5 **PASS** for `deb5874d3`; deployed 2.58.384 `38c4ecb0b`; no-change draw preserves baseline. | `evidence/continuation-2.58.381/consumer-influence-probe.json`. | Real preprod consumer-nostalgia publication/anti-spam evidence pending. |
| I-03 | REVIEW → REVIEW | Independent round-5 **PASS** for `deb5874d3`; deployed 2.58.384 `38c4ecb0b`. | `evidence/continuation-2.58.381/consumer-influence-probe.json`. | Real preprod `consumer-sleep.json` pending. |
| I-04 | REVIEW → REVIEW | Independent round-5 **PASS** for `deb5874d3`; deployed 2.58.384 `38c4ecb0b`. | `evidence/continuation-2.58.381/consumer-influence-probe.json`. | Real preprod `consumer-deep-sleep.json` pending. |
| I-05 | REVIEW → REVIEW | Independent round-5 **PASS** for `deb5874d3`; deployed 2.58.384 `38c4ecb0b`. | `evidence/continuation-2.58.381/consumer-influence-probe.json`. | Real preprod `consumer-initiative.json` pending. |
| I-06 | REVIEW → REVIEW | Independent round-5 **PASS** for `deb5874d3`; deployed 2.58.384 `38c4ecb0b`. | `evidence/continuation-2.58.381/consumer-influence-probe.json`. | Real preprod `consumer-meme.json` pending. |
| Q-09 | REVIEW → REVIEW | Independent round-5 **PASS** for `deb5874d3`; deployed 2.58.384 `38c4ecb0b`. | `evidence/continuation-2.58.381/consumer-influence-probe.json`. | Real preprod `same-pool-influence.json` pending. |
| S-01 | PENDING → REVIEW | Implemented locally in `b7b757334`: measured health/sample age/freshness TTL gates and probe log; no HTTP probes during status snapshot. | `resume-2026-12-25/vmq-o/provider-probe-logs.json` (real snapshot over temp SQLite, scrubbed); `tests/test_vmq_s01_s02_provider_health.py`; `tests/js/vmq_s01_s02_ui_test.js`. | Independent Reviewer acceptance and real external provider live probes pending. |
| S-02 | PENDING → REVIEW | Implemented locally in `b7b757334`: IBM quota/jobs/queue/pool/fallback split; access/backend/last-QPU states separate, never one green counter. | `resume-2026-12-25/vmq-o/ibm-quota-pool.json`; backend/JS tests. | Independent review and real IBM QPU/live quota observation pending; external QPU remains `Q-04`/`QM-08`. |
| S-03 | REVIEW → REVIEW | Independent round-8 **PASS** and predeploy **READY_TO_SHIP** for exact candidate `ab2b59349` recorded in `evidence/release-2.58.389-vmq/{README,REVIEW_PREDEPLOY}.md`; deployed 2.58.389 `ab2b59349` (migration v67→v68, S-03 suite 7 passed). Stale “awaiting independent review” note is superseded. | `evidence/vmq-o/funnel-denominators.json`; `evidence/continuation-2.58.385/README.md`; release checks. | **Known defect residual:** owner audit 2026-12-25 found real funnel aggregation defects in `services/mca_exploration.py` (cross-chat `operation_id` merge and contradictory flags yielding 2/1=200%); assigned to separate `AUDIT-390-VMQ-FUNNEL`, not fixed here. Optional live retention/window and real IBM hardware remain external. Not VERIFIED/PASS. |
| U-01 | PENDING → REVIEW | Implemented locally in `b7b757334`: status/analytics use server events/DB; honest 0/no_data/unconfigured/stale states. | `resume-2026-12-25/vmq-u/network-vs-db.json` + `browser_raw.json` (seeded real handlers, before/after DB equal); JS test. | Independent review and live production observation pending. |
| U-02 | PENDING → REVIEW | Implemented locally in `b7b757334`: clickable run trace, server filters, desktop/mobile accessibility; refresh does not probe providers. | `resume-2026-12-25/vmq-u/browser-acceptance.md` + 8 screenshots (Playwright 1280x900 / 390x844, 32/32 checks, 0 console errors). | Playwright-only; Browser Use not run; live/production and independent review pending. |
| R-01 | PENDING → PENDING | No postdeploy effective-flag check for this row. | None beyond existing release records. | Requires production postdeploy masked config/effective-state observation and restart; not part of this local task. |
| R-02 | PENDING → PENDING | No baseline-vs-new report/reviewer report. | None. | Requires identical snapshots measurement and independent Reviewer report. |
| R-03 | PENDING → PENDING | Existing release deploy records exist for 2.58.381–390, but no whole-epic DevOps manifest satisfying R-03. | None new. | Requires postdeploy health/restart/rollback/external-blocker manifest. |
| R-04 | PENDING → REVIEW | PM read-only reconciliation only; no workflow/map/contracts edits. | `resume-2026-12-25/vmq-r/pm-reconciliation.md` (workflow 386 tasks/no dup; memory map 146 rows; MEMORY-06/07/08 each once; no current_task.md). | Independent review evidence pending; R-04 `live_required=false`. |
| QM-01 | PENDING → REVIEW | Existing dynamic provider-fields/admin implementation across P4/P5B; provider-admin R3 **APPROVED_FOR_RELEASE_PREPARATION** (`evidence/provider-admin-2026-11-29/review-r3.md`; release-prep only, not deploy approval). Later owner input 2026-11-17 removes Lizaonair; current registry is 3 providers (`ibm_quantum`, `anu`, `lfdr`) — preserved, not reintroduced. | `evidence/qrng-recovery/p4/implementation.md`; `evidence/qrng-p5-ui/p5b-implementation-2026-11-24.md`; JS tests; Playwright r3. | Live provider connection and independent final acceptance pending; Browser Use r3 `NOT_PASS` (`oci` missing); release-prep verdict is not deployment approval. |
| QM-02 | PENDING → REVIEW | Existing masked-secret storage/update/delete and no-echo implementation; provider-admin R3 release-prep; P5B masked save tests. | `evidence/qrng-p5-ui/p5b-implementation-2026-11-24.md`; `tests/test_qrng_p5b_ibm_admin.py` masked/no-echo tests; P4 evidence. | Live admin round-trip on production and independent final acceptance pending; do not claim live PASS. |
| QM-03 | PENDING → REVIEW | Existing save/apply/fallback implementation with saved-value preservation tests; provider-admin R3 release-prep. | `evidence/qrng-recovery/p3/implementation.md`; p4/p5b evidence; selector tests (`test_selector_settings_are_never_written_by_runtime`, saved-true preservation). | Live admin apply + process restart and previous-settings retention not independently observed; open. |
| QM-04 | PENDING → REVIEW | Existing per-provider status/time/latency/error and check button with read-only check (no QPU job) implemented; provider-admin R3 release-prep; LfDR read-only probe verified. | `evidence/provider-admin-2026-11-29/review-r3.md`; `playwright-r3/` (1440/390 success/error, `ok:true`); `tests/test_qrng_p5b_ibm_admin.py`; P4/P5B tests. | Browser Use `NOT_PASS`; live real-provider checks and independent final acceptance pending. |
| QM-05 | PENDING → PENDING | No `reports/provider-docs-verification.md` artifact found. | None. | Official provider documentation verification with dated links/conclusions has not been recorded in these evidence artifacts; honest gap, not PASS. |
| QM-06 | PENDING → PENDING | No `reports/owner-credentials-request.md` artifact found. | None. | Owner-facing credential request with step-by-step instructions is not established by present artifacts; do not claim done. |
| QM-07 | PENDING → PENDING | Local provider/fallback checks exist, but no all-configured-provider real-request acceptance report. | `evidence/vmq-q0/failover-matrix.json` etc. are local only. | Requires real successful requests for configured providers (external keys), missing/invalid/expired/replaced keys, API errors, restart and selector changes. |
| QM-08 | PENDING → PENDING (`blocked_external`) | No real IBM QPU job/queue/pool acceptance. | Local IBM adapter/pool tests only (`evidence/qrng-p5-ui/p5a-2026-11-24.md`, `evidence/vmq-q0-ibm/*`). | Real IBM credentials/QPU required; simulation does not count. |
| QM-09 | PENDING → REVIEW | Existing unconfigured non-blocking provider behavior and factory-ON/saved-value preservation implemented across P3/P4/P5B; provider-admin R3 release-prep. | `evidence/qrng-recovery/p3/implementation.md`; `tests/test_qrng_p3_selector.py` (fallback/unconfigured/defaults/preservation); `evidence/qrng-p5-ui/p4/…`/p5b; Playwright r3. | Live provider behavior and independent final acceptance pending. |
| VMQ-MEM-01 | REVIEW → REVIEW | Existing status/evidence retained; no new promotion. | Present `evidence/vmq-mem/slice-a-2026-11-15.md`; historical `corpus-run-2026-11-15.md`, `slice-a-review-r1.md`, `rebind-2026-11-18.md` absent in current lineage. | Real 2.07M archive formulation matrix/independent review not present here; no fake PASS. |
| VMQ-TIME-01 | READY_FOR_LIVE → READY_FOR_LIVE | Existing status/evidence retained. | Existing row evidence. | Postdeploy live observation only; not changed here. |
| VMQ-TIME-02 | READY_FOR_LIVE → READY_FOR_LIVE | Existing status/evidence retained. | Existing row evidence. | Postdeploy live observation only; not changed here. |
| VMQ-TIME-03 | READY_FOR_LIVE → READY_FOR_LIVE | Existing status/evidence retained. | Existing row evidence. | Postdeploy live observation only; not changed here. |
| VMQ-TIME-04 | REVIEW → REVIEW | Existing status/evidence retained. | Existing row evidence. | Open as recorded; no new claim. |
| VMQ-TIME-05 | REVIEW → REVIEW | Existing status/evidence retained. | Existing row evidence. | Open as recorded; no new claim. |
| VMQ-TIME-07 | READY_FOR_LIVE → READY_FOR_LIVE | Existing status/evidence retained. | Existing row evidence. | Postdeploy live observation only; not changed here. |
| VMQ-TIME-08 | PENDING → PENDING | No independent Reviewer real-archive run recorded. | None new. | Requires independent Reviewer on real 2.07M archive copy with own questions; cannot be self-issued. |
| VMQ-TIME-09 | READY_FOR_LIVE → READY_FOR_LIVE | Existing 2.58.219 assembly/release evidence present (`evidence/time09/…`); status retained. | Existing row evidence. | Postdeploy live status/analytics observation pending; not changed here. |
| VMQ-NEXT-01 | READY_FOR_LIVE → READY_FOR_LIVE | Existing status/evidence retained. | Existing row evidence. | Postdeploy live direct-turn observation pending; not changed here. |

## Release facts cited (existing, not produced here)

- 2.58.381 deployed `f04fb2cd1` — Q-02/Q-03, reviewed candidate `cd4116b38` / fix `1b4f1590d`; `evidence/release-2.58.381-vmq/{README,REVIEW_PREDEPLOY,DEPLOY_FINAL}.md`.
- 2.58.384 deployed `38c4ecb0b` — I-01..I-06/Q-09, reviewed `deb5874d3`; `evidence/release-2.58.384-vmq/independent-review/round5-consumer-nochange/REVIEW.md`.
- 2.58.385 deployed `e01594fa2` — Q-05/Q-06, reviewed `704e39416`; `evidence/release-2.58.385-vmq/independent-review/round6-q05-q06/REVIEW.md`.
- 2.58.389 deployed `ab2b59349` — S-03, reviewed `c3fc817e8` / predeploy `READY_TO_SHIP`; `evidence/release-2.58.389-vmq/{README,REVIEW_PREDEPLOY,DEPLOY_FINAL}.md`. Owner audit 2026-12-25 records real aggregation defects assigned to `AUDIT-390-VMQ-FUNNEL`.
- 2.58.390 deployed `bad649365`; release-line facts only, no new VMQ live acceptance claimed here.

## Checks run in this task

- `ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q tests/test_vmq_s01_s02_provider_health.py` — passed (see final handoff for exact count).
- Focused QRNG suite and JS tests (`node --check web/app.js`; `tests/js/vmq_s01_s02_ui_test.js`) passed locally.
- Playwright rendered acceptance: 32/32 checks true, 0 console errors, no horizontal overflow, desktop/mobile, seeded DB unchanged; local only.
- `requirements_gate.py check --stage plan` remains blocked only by pre-existing missing `plans/features/vmq-onto-01/slice-graph.json` (unchanged; not created in this task).

## Remaining gaps / blockers

- Real IBM QPU/credentials: `Q-04`, `QM-08`; hardware-dependent parts of `Q-03`/`Q-05`/`Q-06`/`QM-07` remain open.
- Real external provider/live Telegram/preprod evidence: Q-02/Q-03/Q-05/Q-06/I-*/Q-09/V-*/S-01..S-03/U-01/U-02/QM-* live residuals as listed above.
- Missing PM artifacts: `QM-05` provider-docs verification report; `QM-06` owner credential request report; no `plans/current_task.md` in current tree.
- Independent Reviewer acceptance cannot be self-issued; no `VERIFIED` promotions were made.
- `AUDIT-390-VMQ-FUNNEL` is the owner-assigned separate task for the S-03 aggregation defects; left untouched here.
