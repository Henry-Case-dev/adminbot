# LLM / L1 — Vision — APScheduler P0

Owner P0 from the 2026-11-17 production logs. Operational fix in the existing queue; **no new epic**.
Task: `llm-vision-scheduler-p0`, queue position 1, priority P0, `blocked_by: []`.

- Source: `plans/owner_inputs/2026-11-17-llm-vision-scheduler-p0.md`
- Source SHA-256: `51d321c03b7345b74fce96d3524bac583fb38f1d44f32df16931898251b8e0f2`
- Requirements map: `plans/features/llm-vision-scheduler-p0/requirements-map.json`
- Slice graph: `plans/features/llm-vision-scheduler-p0/slice-graph.json`

## Baseline

Production is **2.58.214 @ `ea9f760f`** (`release/mod-acl-w2b3-2.58.214`), rollback `34c25d09`.
The owner's repository reference `34c25d09` is **2.58.213**, i.e. an older orientation snapshot.
The `34c25d09` evidence and the existing mod-acl map are **historical and are not rewritten**; this
task starts from the actual deployed SHA, active branch, later fixes and effective hot-config.

Read-only recon and architecture audit are already captured in
`plans/features/llm-vision-scheduler-p0/evidence/`. They confirm the deployed route
(`z-ai/glm-5.3-uncensored`, NanoGPT, `max_tokens`), the 15 s/512 L1 behavior, the Vision download
failure class and the exact three scheduler jobs; they do not prove a common cause and are not a
substitute for candidate-bound acceptance.

## Slices

| Slice | Owns | Acceptance focus |
|---|---|---|
| **L1** | 52 rows | selected model drives L1 on its real transport/capability snapshot; no universal 15 s/512; one shared response normalizer; success/fallback taxonomy; real GLM route accepted without deterministic substitution |
| **VIS** | 9 rows | single local/cloud download transport; R17-safe error classes instead of `except → vision_unavailable`; correct `_note_breaker`; retry/requeue/CAS/backfill; result reaches the context |
| **SCH** | 6 rows | the three WARNs identified and classified by measured facts; event-loop lag measured; real blocking/lifecycle cause fixed with bounded backpressure; recovery loses no job and duplicates none |

Rows may be relevant to more than one slice: `slice` is the owning slice, `slices` lists every affected slice.
Statuses are bound to candidate `642fa3cd` (2026-11-18): **28 REVIEW / 28 READY_FOR_LIVE / 11 PENDING**; no row is VERIFIED (deploy not performed).

## Order and write scope

- **L1**, **VIS** and **SCH** have disjoint write scopes and may run in parallel.
- L1 is internally serial: foundation (`model_capacity`/`auto_budget`/`llm_client`/`agentic_events`/
  `config`) → integration (`direct_l1`/`direct_chat_service`/`param_catalog`/UI). This is one writer
  lane, not two independent slices.
- Scheduler-B (the actual blocking cause) starts only after the measured lag/blocker result; that is a
  within-slice gate. Scheduler-A (explicit grace/lifecycle) can proceed in parallel.
- `slice-graph.json` contains no concurrent overlapping write scopes.

## Deduplication / existing contracts

- **SMART-EXECUTION-RELIABILITY-01 SXR-D1-01** (VERIFIED) owns the `unknown window = 1_000_000`
  implementation; deployed 2.58.214 already returns it as `estimated_unknown`. `LVS-L1-08` only fixes
  L1-visible confidence/precedence and does not duplicate that capacity row.
- **remove-legacy-rephrasing** `R-FAIL.2`/`R-EXC.LENGTH` and **unified-reply** `UR-RES-05`/`UR-18.2`
  own the Writer continuation-on-length contract; the new L1 rows cover only the planner path and do
  not change those Writer contracts.
- **P0-VISION-UNIVERSAL** (`P0V-PIPE-E2E` and related rows) remains historically VERIFIED. The new VIS
  rows cover the 2026-11-17 regression/gap and do not silently reopen or rewrite that map.
- **VISION-CONTEXT-UNIFY-01** is a planned epic. `LVS-VIS-06` references its planned downstream delivery
  contract instead of duplicating it.
- Existing tests are reused as contracts: `test_llm_client.py`, `test_asap7_direct_l1.py`,
  `test_direct_l1_l1d_contract.py`, `test_media_download.py`, `test_media_local_path_round1025.py`,
  `test_vision_dl_fix.py`, `test_scheduler.py`, `test_summary_scheduler.py`.
- No second model detector, download service, observability system or queue is introduced.

## Evidence expectations

- Rows with `live_required: true` need real provider/production/live evidence, not only mocks.
- `postdeploy` rows (model switch without restart, outcome taxonomy, delivered Vision result, scheduler
  recovery, effective-state) are provable only on the deployed candidate.
- If the real provider route is objectively unavailable, that part is recorded as unverified and is not
  marked VERIFIED; all available local/integration/contract checks are still executed.
- Strict evidence is enabled: each future proof must be candidate-bound and point to a real repo artifact.

## Binding 2.58.215 (2026-11-18)

- Candidate: `642fa3cd` (release/p0-2.58.215), content tip `2b00ad03`, base/rollback `ea9f760f` (2.58.214).
- Three approved slices: L1 `bf529e17`, Vision `e2edd11f`, Scheduler `4174cd478`; delta review at `642fa3cd` = `Approved for deploy` (F-01..F-05 docs-only, now corrected at `f20645f13`).
- Statuses: 28 REVIEW (code + local tests + independent review; `live_required=false`), 28 READY_FOR_LIVE (`live_when=postdeploy`, `postrelease_wait` on runbook §B/§C/§D/§E/§F), 11 PENDING (not implemented / no scheduled live event / close-out artifacts).
- `LVS-L1-31` corrected `preprod → postdeploy` (no preprod contour; the controlled call is runbook §D). Live rows whose acceptance needs the deployed candidate were reclassified the same way; `LVS-L1-33/34` had `live_required` reconciled to false (fully local matrices) with a dated per-row note.
- Review provenance is recorded in `evidence/release-2.58.215/review-ledger-2026-11-18.md` (PM transcription of the Reviewer verdicts; the Reviewer did not commit a separate artifact this increment).
- Slice/release evidence is mirrored byte-identically into this planning checkout so the strict map evidence resolves in one repository; sha256 is bound per evidence entry.

## Gates

```text
python <OPENCODE_CONFIG>/tools/requirements_gate.py check --map plans/features/llm-vision-scheduler-p0/requirements-map.json --stage plan --repo .
stage=plan inventory=55 manual=29 scoped=0 errors=0

check --stage review --slice L1  --candidate 642fa3cd : errors=9  (only PENDING rows)
check --stage review --slice VIS --candidate 642fa3cd : errors=1  (LVS-OUT-02)
check --stage review --slice SCH --candidate 642fa3cd : errors=1  (LVS-OUT-03)
check --stage deploy        --candidate 642fa3cd : errors=11 (only PENDING rows)
```

Exact output and per-row reasons: `evidence/release-2.58.215/gates-2026-11-18.txt`.
No evidence/approval/live errors: every REVIEW/READY_FOR_LIVE row is candidate-bound and independently approved.
The deploy gate is red only because eleven mandatory rows are genuinely uncovered; PM did not force it.

## PM boundaries

- The source was already captured and the task already registered at queue position 1. This work only
  adds the map/graph/plan and updates the task's `maps`, `coverage_complete`, `progress` and `updated`.
- Queue position, priority, blockers, status and every other task are untouched.
- No row was promoted; all remain PENDING.
