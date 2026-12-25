# Acceptance reconciliation — audit 23.12 / P0 factcheck / C1-C2 / M3

Date: 2026-12-25. Final production: 2.58.388 deployed commit
`47aae425097ec22ed9a3a428ad1f891c8c982e87` (tree
`03690e202d0ede6361017880ab1a4f5efe07dae8`), branch
`release/2.58.388-final`; rollback target `1eeff34bc80e82d3479beb78683f0446c14bb0ae`
(2.58.387).

## Why previously blocked items can close under owner directive 2026-12-24

- Law 15 (owner directive `plans/owner_inputs/2026-12-24-simulation-acceptance-and-llm-testing.md`):
  realistic local Telegram simulation with real product code and any available
  model (including agent model) is sufficient for functional acceptance/release;
  live Telegram/paid provider is additional proof, not a blocking gate.
- C1-C2 natural check with available model `DeepSeek V4.1 Flash`
  (`deepseek-flash`, agent-in-the-loop through real `llm.generate` seam) passed
  all 4 natural scenarios; independent Reviewer READY_TO_SHIP on exact candidate
  `d16629d22` (`REVIEW_C1_C2.md`, commit `a96bdb7ea`). The fix in
  `services/evidence_policy.py` (rule 5b) is deployed in 2.58.388.
- P0-R05-FC §5 matrix (A1-A14, A2_recheck, H1, H1_reverse) passed 17/17 cases,
  52/52 properties with same available model and simulated external environment;
  independent Reviewer READY_TO_SHIP + visual-quality passed on exact candidate
  `9cb846b41` (`REVIEW_P0_FC.md`, commit `7e8906fd4`). A14 fix in
  `services/factcheck_service.py`/`services/factcheck_renderer.py` is deployed
  in 2.58.388. Honest limitations: Vision pixels unavailable (A11 checked by
  caption + official CBR HTML table), controlled public snapshots not live
  network, no live Telegram client.
- M3 media+mute code and deterministic checks delivered in 2.58.387 (integration
  `0496555b8b07f65f9ee1cdceea535bbbe8cc5335`, evidence
  `evidence/audit-2.58.385-corrective/integration/README.md`), retained in
  2.58.388; C1-C2 natural acceptance now verified as above.
- Audit 23.12 / shop addressee-unmute / directives-moderation features were
  delivered in 2.58.383 (`34cbf1fe1...`) with independent visual review
  `49bd97fcea332f11948b9af910ba0f5195e8f4e4:evidence/release-2.58.383-audit/REVIEW_PREDEPLOY.md`;
  corrective findings fixed in 2.58.387 and retained in 2.58.388. Live Telegram
  and paid-LLM checks remain optional additional proof under Law 15.
- P0-FACTCHECK-RELEASE mechanisms + AGENTS permanent rules were released in
  2.58.376 (`c9d4e8de6...`, independent review `e0fbb84d57...`); final §5
  acceptance and follow-up A14/C1-C2 fixes verified in 2.58.388. The
  visual-quality scope for factcheck final Telegram messages passed on the
  review above; AGENTS rules unchanged since 2.58.376.

## Final deployment verification

See `DEPLOY_FINAL.md`: healthz 2.58.388 HTTP 200 no-store, manifest identity
matches deployed SHA, schema 67/179 unchanged (no migration), changed product
blobs match reviewed candidates, disk cleanup 0 bytes, no changed-module
errors. No secrets or live user actions used.
