# Release 2.58.381 — VMQ-ONTO-01 Q-02/Q-03 local slice

**Branch:** `release/2.58.381-vmq`
**Release metadata/docs/version/evidence commit:** `ce1ae958352f4c78d3b5ef7becc9dd83bdd1bf6c`
(tree `907db14747a3131fc5bd311d37d0f2f42e495ab0`)
**Release evidence (predeploy) commit / deployed:** evidence-only child of
`ce1ae9583` adding this predeploy package; exact deployed SHA/tree recorded in
`DEPLOY_FINAL.md` after deployment.
**Reviewed candidate:** `cd4116b3801921c663e0541dadd54dcff3c58463` (tree
`40150444c89938e1cdb8db2503f0365e2a2cc933`; branch
`feature/vmq-onto-01-continuation` kept at this commit)
**Code commits:** `cd57fbc1b58a48c7f8f35182ba247a4b2fcaea5e` — IBM
demand-first decision events and selection-aware fallback; review round-1
fix `1b4f1590d2f321b32e7155da41237b011ca05814` — truthful concurrent
fallback/PRNG events, `auto_refill_disabled` production path and dream
failover transition.
**Independent reviews:**
`independent-review/round1/REVIEW.md` (FAIL: B1–B3 reproduced on `7a3b8ed88`),
`independent-review/round2/REVIEW.md` (PASS for code fix `1b4f1590d` and
candidate `cd4116b38`; all three blockers fixed and independently reproduced).
**Owner inputs:** `owner-inputs/` — VMQ-ONTO-01 FINAL 1.0 and relevant
amendments (QRNG provider management, recovery, embedding/VMQ/IBM/QRNG UX,
IBM P5 UI correction, IBM CRN validation, multiyear memory/time refinements).
**Base / production 2.58.380:** release ref
`535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c`; deployed product
`ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` (tree
`3c5925d89b2ed89f620cc96317ae3ba8b3771b24`).
**Rollback target:** production 2.58.380 product
`ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` / release ref
`535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c`; earlier rollback 2.58.379
`d6704b5c13c7ab857fb5b0df0bedce9c60a68162` / release ref
`0c62a5d3b8d39b68768364281715a0a4fcea0f0e`.
**Date:** 23.12.2026

## Outcome

VMQ-ONTO-01 Q-02/Q-03 local slice on top of production 2.58.380:

- **Q-02 — truthful selection/fallback events:** `random_fallback` /
  provider transition `fallback_engaged` record the factual post-reservation
  effective source/provider/order, `skip_reasons`, `fallback_reason`,
  `transition` (`provider`/`prng`/`defer`) and `effective_local_prng`; local
  PRNG never appears as a provider. Concurrent reserve exhaustion emits one
  truthful transition with the actual winning provider/PRNG and skip reasons;
  quarantined old-config stock reports `stale_config` distinctly from
  `reserve_empty`.
- **Q-03 — IBM on-demand-first decision/events:** eligible draws
  (`draw_index`, `draw_probability`, `build_dream_source`) with effective
  primary `ibm_quantum` emit durable `random_ibm_demand` decisions:
  `attempted_fresh` (one background refill via existing TaskSupervisor),
  `joined_inflight` (existing durable/recovery job, no duplicate submit),
  `not_submitted` with truthful reason (including `auto_refill_disabled` on
  the production `ExperienceReviewRunner._pick_archive_direction`
  `auto_refill=False` path, zero background tasks) and `job_submitted` at
  actual sampler submission with `job_id`. No blocking QPU wait in draw path;
  no duplicate scheduler/service/provider.
- **Dream failover:** `build_dream_source` tracks skipped providers during
  atomic chunk reservation and emits the one notable provider transition with
  factual provider/order/skip reasons; PRNG defer uses the factual
  post-draw snapshot.
- **Preserved baseline:** QRNG provider registry/adapters/UI/reserves/chain,
  R04/R05B, R06 2.58.378 unified temporary personality, P0 factcheck
  2.58.376, shop private windows/audit 2.58.379, self-diag continuation
  2.58.380, PERMsoc exclusion. No owner prompt/personality/Style/settings/
  purchase/initiative/PERMsoc changes; schema constants `66/56/55`
  unchanged; no migration expected; prompt factory `0926fa66c65f`,
  `seal_integrity {}`.
- **Honest status:** Q-02/Q-03 remain `PENDING` in the requirements map
  (delivery does not equal live evidence); real IBM/QPU credentials/job
  (`Q-04`/`QM-08`) remain `blocked_external`; real external provider matrix,
  bounded adaptive wait and `fresh_used`/`inflight_shared_used`/`pooled_used`
  accounting remain pending/live backlog. No live IBM/external/paid calls or
  Telegram messages were made.

## Release delta and preserved state

Diff vs reviewed candidate `cd4116b38` is metadata/docs/version/evidence only:
`CHANGELOG.md`, `README.md`, `config/settings.py` (`APP_VERSION`
2.58.380 → 2.58.381 with prior history preserved),
`plans/docs/param-registry-round1025.meta.md`, five version fixture files,
and `evidence/release-2.58.381-vmq/**`.
**Product runtime files changed vs reviewed candidate: 0.**
`cd4116b38` (including product commits `cd57fbc1b` + `1b4f1590d`) is an
ancestor of the release commit; feature branch
`feature/vmq-onto-01-continuation` remains at `cd4116b38`.

Protected boundaries vs reviewed candidate and production base 2.58.380:
`AGENTS.md` 0 changes; owner prompt files 0; PERMsoc plugin files 0; shop
panel/prompt registry files 0; initiative decision/control files 0; schema
constants `66/56/55`; no new secrets/dependencies; web shell/assets unchanged
(`web/app.js` sha256 `f0baf35e3b2d…`, `web/index.html` sha256 `3440ecd3725f…`).

## Checks (raw outputs in `checks/`)

| Check | Result |
|---|---|
| Focused 14-file VMQ/QRNG/r04_04/r05b/qnd/audit pytest | **263 passed, 1 failed** (`pytest_focused_14.log`); sole failure is pre-existing `tests/test_mca10a_random_source_block_e_round1037.py::test_reason_codes_additive_only` (pinned `REASON_CODES` dictionary vs pre-existing IBM P5 literals; no new reason_code literal added by this slice; independently reproduced on base in review round2) |
| R04/R05B/R06/shop/selfdiag targeted smoke (14 files, including lp_combined, p0 prompts/fc contract, r05 fc factcheck, r06 all replies, shop private windows, status/qnd/r05b/selfdiag) | **284 passed, 3 failed** (`pytest_r04_r05b_r06_shop_selfdiag_smoke.log`); all 3 are pre-existing stale test doubles in untouched `tests/test_selfdiag_corrective_research.py` calling `_l1_reply_block(budget_tokens=...)` without the later `preserve` keyword (product signature added in 2.58.379 commit `4f4681e10`; file/signature untouched by this slice and identical at base) |
| Release version/prompt/manifest/param pytest (9 files) | **180 passed, 0 failed** (`pytest_release_tools.log`) |
| `tests/test_cfg03_param_audit.py` (historical stale audit) | **13 passed, 4 failed** (`pytest_cfg03_known_pre_existing_failures.log`); pre-existing stale CFG03 lists (shop moderation/action params and env-only telegram API fields) unrelated to this slice |
| `python tools/gen_param_registry_round1025.py --check` | **CHECK OK: реестр 768 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны** (`param_registry.txt`) |
| JS tests (`node --check web/app.js`; r04_04_random_ui, qrng_p4_random_ui, qrng_p5b_ibm_fields, qrng_ui07_provider_block, qrng_ui08_main_screen, qrng_ui_state, round1037_random_source) | **all OK** (`js_tests.log`) |
| `compileall` changed Python files; `git diff --check` | OK (`compileall.txt`, `diff_check.txt`) |
| Release identity/ancestry/protected-boundary/delta check | OK (`release_identity.txt`, `version_meta.txt`) |

Known historical failures documented by independent round2 (e.g. 5 stale
`test_evol001_005_status_widgets.py` markup assertions on untouched
`web/index.html`/`web/app.js`) are recorded in
`independent-review/round2/` and were not waived or hidden.

## Residual / external blockers (honest)

- **Q-02/Q-03 remain PENDING** in
  `plans/features/vmq-onto-01/requirements-map.json` — local controlled
  adapter/database evidence and independent engineering review PASS are not
  live provider acceptance. No map statuses were inflated.
- **External blocked:** real IBM QPU credentials/instance/Open Plan queue/job
  (`Q-04`/`QM-08`, `blocked_external`), real external provider matrix
  (IBM/ANU/LfDR) for Q-02 — preprod/live.
- **Unimplemented backlog:** Q-03 bounded adaptive wait and
  `fresh_used`/`inflight_shared_used`/`pooled_used`/deadline accounting;
  Q-05/Q-06/Q-09, S/U/I/R rows and remaining live rows unchanged.
- **Pre-existing test failures** listed above remain honestly recorded; no
  production or external calls were made during release preparation.
