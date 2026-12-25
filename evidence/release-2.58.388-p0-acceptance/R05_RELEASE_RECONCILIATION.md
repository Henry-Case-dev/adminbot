# R05-RELEASE reconciliation — R05 factcheck/routing/UI integrated release

Date: 2026-12-25. Owner policy basis: Law 15 / owner directive
`plans/owner_inputs/2026-12-24-simulation-acceptance-and-llm-testing.md`
(simulation-first functional acceptance with any available model; live
Telegram/paid provider is additional proof, not a blocking gate).

## Release identity

R05 integrated release was deployed on 2026-12-21 as production 2.58.375:
- candidate / deployed commit `4e6dc4b044b57688e4c73b7897501679a401f419`
  (branch `release/2.58.375-r05`), product runtime
  `4c2eb2ea1e9a45afbbb91de6efba57ed95497cca`; release metadata commit
  `fb3ada18d` (version 2.58.375).
- Independent predeploy review: `READY_TO_SHIP` and visual-quality PASS for
  all five registered scopes —
  `8ae17e634855a4ded0fb3a59ec580f658b7c1dbc:evidence/release-2.58.375-r05-factcheck-routing-ui/REVIEW_PREDEPLOY.md`
  (FC round7 PASS, route-round2 PASS, perf-round3 PASS, fx-round3 PASS,
  ux-round2 PASS, release375-round2 PASS, release375-visual PASS 122/122
  own probe; combined probe 86/86).
- Production deployment and verification:
  `5d97fe2082bb327985b518dfdc71a491b6fec9f8:evidence/release-2.58.375-r05-factcheck-routing-ui/DEPLOY_FINAL.md`
  (healthz 2.58.375, state identical, rollback 2.58.374 `96797a6dc`).

`R05-RELEASE` had been halted pending `P0-R05-FC-ROOT-CAUSE` because the
factcheck mechanism in 2.58.375 was superseded by the P0 root-cause rework.

## Final factcheck acceptance and retained R05 scope

- Mechanism rework released in production 2.58.376
  (`c9d4e8de6870d04990ebcfa8bb2dfa395e22947e`; independent review
  `e0fbb84d57e9724f4c50f54284c9ee0f66b19fad:evidence/release-2.58.376-p0-factcheck/REVIEW_PREDEPLOY.md`,
  deploy record at the same evidence directory).
- Final P0 §5 factcheck matrix acceptance (A1-A14, A2_recheck, H1,
  H1_reverse): 17/17 cases, 52/52 properties PASS with available model
  DeepSeek V4.1 Flash (agent-in-the-loop through real `llm.generate` seam)
  and local virtual Telegram; independent Reviewer `READY_TO_SHIP` and
  visual-quality `passed` on exact candidate
  `9cb846b41e458e244b895262fd5e4e317886e429` —
  `7e8906fd4eb456d8950f996e65d53ba645f8c3f1:evidence/release-2.58.388-p0-acceptance/REVIEW_P0_FC.md`,
  evidence at `evidence/p0-factcheck-acceptance-2026-12-24/`.
- A14 fix (opinion/forecast labelling, no false missing-fact footer) and
  C1-C2 evidence-policy fix integrated and deployed in production 2.58.388
  `47aae425097ec22ed9a3a428ad1f891c8c982e87`; see
  `DEPLOY_FINAL.md` and `ACCEPTANCE_RECONCILIATION.md` in this directory.
- All non-factcheck R05 requirements (ROUTE/PERF/FX/UX and Telegram/Mini App
  surfaces) remain as accepted in the 2.58.375 independent review and were
  retained through 2.58.388; 2.58.376 README confirms `web/` identical to
  2.58.375, and 2.58.388 changes no web/personality/owner-prompt/settings
  paths beyond version metadata.

## Requirement to evidence mapping

- `R05-INTEGRATION` — 2.58.375 integrated review + 86/86 combined probe +
  production deployment (`8ae17e634...REVIEW_PREDEPLOY.md`,
  `5d97fe208...DEPLOY_FINAL.md`), final lineage in 2.58.388.
- `FC-01`, `FC-02`, `FC-03`, `FC-04`, `FC-05` — 2.58.376 mechanism review,
  P0-FC §5 available-model matrix (17/17, 52/52), independent review
  `7e8906fd4...REVIEW_P0_FC.md`, A14 fix deployed in 2.58.388.
- `R-01`, `R-02` — route-round2 PASS in 2.58.375 review (fallback reserve,
  stale-probe and 44px targets, 559 focused / 94 core).
- `P-01`, `P-02` — perf-round3 PASS in 2.58.375 review (refresh/view-task,
  hidden duplicates, p90 targets; 29 targeted / 230+1 base).
- `FX-01`, `FX-02` — fx-round3 PASS in 2.58.375 review (keyed focus/filtered
  selection, FX-01 16/16, FX-02 34/34, JS29/scope21/R04 5).
- `UX-01`, `UX-02` — ux-round2 PASS in 2.58.375 review (models 600-1920,
  modules tri-state, save-failure draft, JS11/Python95/1skip).
- `visual-quality` — independent visual review PASS for all five registered
  scopes (2.58.375 review, 122/122 own probe / 46 shots / 9 frames; final
  factcheck visual scope re-confirmed on exact candidate `9cb846b41` in
  `7e8906fd4...REVIEW_P0_FC.md`).

## Honest limitations

- Available model was the agent model, not a production product-LLM provider;
  external search/fetch/extraction and Telegram transport were simulated for
  the final factcheck matrix (Law 15 makes this sufficient for functional
  acceptance; live Telegram/paid provider remain additional proof).
- Historical nonblocking observations from the 2.58.375 review remain
  nonblocking and unchanged: combined FX settle wait race, provenance
  generation-label note, SHA256SUMS duplicate rows hygiene, PERF host
  cold-nav borderline, pre-existing pointer-fine modal controls.
