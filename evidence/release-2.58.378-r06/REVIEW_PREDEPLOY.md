# Release 2.58.378 R06 — predeploy independent Reviewer confirmation

Reviewed candidate HEAD: `566b41423ed027fc07d9b4f9f3617045c308d815`
(branch `feature/r06-personality-all-replies`), product code commit
`8bd5c8da73d7a66bf1eb27870f9cc730c577e080`, base/2.58.377 comparison
`08a7af46d6b45f15c4cd11cda49784a2917b62df` (deployed 2.58.377 product
`60589314862a6b55cf62f9d89d8f7e37e69168e0`).

Final independent PASS:
`evidence/release-2.58.378-r06/independent-review/round4-recheck5/REVIEW.md`
and `/workspace/adminbot/evidence/review-source-inputs-r06/round4-recheck5/REVIEW.md`.
The earlier round-4 consolidated report and key raw/probe evidence are under
`evidence/release-2.58.378-r06/independent-review/round4/` (see `INDEX.md`).

**Verdict: PASS — engineering approval to deploy this candidate** (live
real-model behavioral acceptance, real Telegram client observations and the
separate shop private-window work remain outside this release).

Confirmed by independent Reviewer (round4-recheck5 + round4):

- **B4 factcheck HTML→plain fallback provenance fixed structurally:** rendered
  `DeliveryText` segments (`verdict`/`authorial`/`source`, plus
  `deterministic_notice`/`deterministic_status`) project onto plain fallback
  chunks with exact bounds and visible text preserved; judge input is
  authorial-only; role-like source rows stay excluded; multi-source/notice,
  multi-panel, HTML entities/tags, 16+ chunks and mixed fail/success chunks
  all preserve metadata; pre-existing structured sender/factcheck/checkup
  provenance and collector structural rules confirmed unchanged.
  `edit_without_meta` synthetic edge is non-blocking (no product route edits
  a metadata-bearing message untagged).
- **Round-4/audit mechanisms confirmed:** B1/B2 deterministic status/quote/
  token/URL/command exactness (including ASCII single quotes, unpunctuated
  additions/status inversion, removed notes, actual shop cancel/`/paysupport`/
  video/free-task routes); base-Core switch independence; pinned
  `temporary_personality_active` both truths; whole-read settings timeout and
  absent vs unavailable diagnostics; compound-holder finite expiry; manifest-
  driven request reuse; short replies exact on bad/no/failing model; P03
  isolation groups by send-time chat/turn/stage with negative permutation/
  double-insertion controls.
- **Matrix/baseline:** 73 scenario IDs / 231 runs / 231 PASS; 7/7 baseline
  probes FAIL on base and PASS on candidate.
- **Behavioral harness:** 72 samples honestly `blocked_no_product_llm` with
  structural collection and negative controls; no fake PASS. Live real-model
  72-sample semantic acceptance remains NOT_VERIFIED externally blocked.
- **Hygiene:** PERMsoc changed files 0; owner prompt files 0; initiative
  decision files 0; shop private-window/addressee files 0; no fitted name/
  political/swear heuristics or reroll loop; worktree clean and branch pushed.
- **Known unrelated baseline failures** preserved in focused runs:
  `test_summary_l2_writer::test_catalog_delta_sanctioned` (479 vs 478 field
  drift) and two `test_summary_generator::TestEpic60RunningSummary`
  timing/scheduling failures in unchanged `services/summary_memory.py`; also
  known `test_deploy_identity_d4b::test_missing_root_or_commit_is_honest`.

Release executor delta checked:

- `8c5356223a5235b8db193ba0aea85105dcbe0f74` vs `566b41423` changes only
  `CHANGELOG.md`, `README.md`, `config/settings.py` (`APP_VERSION` 2.58.378
  line only), `plans/docs/param-registry-round1025.meta.md`, five version
  fixture literals, the copied owner audit and copied review evidence —
  **product runtime unchanged**.
- Release branch includes production 2.58.377 product `605893148` and
  reviewed candidate `566b41423` as ancestors; no behavior/prompt/personality/
  initiative/PERMsoc/shop-private-window edits in the release delta; schema
  unchanged `65/56/55`; prompt pins `FACTORY_SET_SHA256_12 f2fcbcef6056`,
  `seal_integrity {}` preserved.
- Release checks reproduced on `8c5356223`: 26 passed R06 focused; 231/231
  matrix; owner probe equal; prompt/initiative invariance unchanged; baseline
  7/7; targeted 855 passed + 3 known unrelated failures; P0/non-browser R05B
  337 passed + 2 skipped (browser addendum unavailable: missing Playwright
  chromium 1260 build, not claimed); release tools 232 passed + 1 known
  failure; 18/18 JS contracts; compileall/node/diff checks clean; param
  registry OK.

Rollback base: production 2.58.377 product
`60589314862a6b55cf62f9d89d8f7e37e69168e0` / release ref
`08a7af46d6b45f15c4cd11cda49784a2917b62df`; schema unchanged, code-only
rollback after writer quiesce, no DB restore.
