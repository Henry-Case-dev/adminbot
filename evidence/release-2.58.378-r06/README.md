# Release 2.58.378 — R06 unified temporary personality across all visible replies

**Branch:** `release/2.58.378-r06`
**Owner spec / audit:** `plans/ADMINBOT-R06-PERSONALITY-ALL-REPLIES-SPEC.md`,
`plans/owner_inputs/2026-12-23-shop-personal-windows-r06-audit.md` (copied
byte-identically from the owner workspace input at release preparation)
**Reviewed candidate HEAD:** `566b41423ed027fc07d9b4f9f3617045c308d815`
**Reviewed product code commit:** `8bd5c8da73d7a66bf1eb27870f9cc730c577e080`
**Independent engineering review (final PASS):**
`evidence/release-2.58.378-r06/independent-review/round4-recheck5/REVIEW.md`
(original workspace path
`/workspace/adminbot/evidence/review-source-inputs-r06/round4-recheck5/REVIEW.md`);
round-4 consolidated report and key raw/probe artifacts are copied under
`evidence/release-2.58.378-r06/independent-review/` (see its `INDEX.md`).
**Release metadata commit:** `8c5356223a5235b8db193ba0aea85105dcbe0f74`
(tree `117aeb2049d896de3174a333cd6580cd46951566`; metadata/docs/version +
owner audit and review evidence only)
**Base / production 2.58.377:** product
`60589314862a6b55cf62f9d89d8f7e37e69168e0` (tree
`3cda1c6f621a486d214fa2e26b2648ec1e3d3404`); release ref
`08a7af46d6b45f15c4cd11cda49784a2917b62df` (evidence-only child of product)
**Date:** 22.12.2026

## Outcome

R06 applies one paid temporary chat personality to all visible bot authorial
speech on production 2.58.377:

- **Direct replies and continuations** (including tool answers, long history,
  fallback/correction, mixed messages), **initiative**, **nostalgia and
  authorial genres**, **summaries** (L2, corrections and review revisions),
  **factcheck** (including HTML→plain fallback preserving structured
  provenance), **checkup**, **shop outcome reactions and safe templates**, and
  **short/mixed/fallback replies** all use one authoritative chat snapshot.
- Exact deterministic server statuses, commands, numbers, limits, prices,
  terms, links, citations/sources and notices remain exact even under a bad,
  failing or absent model; the role cannot restore removed notes or rewrite
  protected facts.
- Runtime fixes close owner audit 23.12 §7: main and failure-fallback
  composition keep an already-purchased role independently of
  `character_core_enabled`; pinned `temporary_personality_active` returns the
  pinned truth for both outcomes; settings read timeout covers the whole read
  with truthful absent/unavailable diagnostics; compound purchase holders get
  finite-expiry validation without dropping a valid parallel purchase;
  manifest-driven request reuse restores only genuinely missing layers;
  structural delivery provenance separates authorial prose from
  deterministic status/verdict/source/notice parts for behavioral collection.
- **PERMsoc** remains an intentionally excluded owner-approved plugin (its
  files are unchanged vs 2.58.377; the owner exception is recorded in
  `AGENTS.md` +2 lines).
- The separate **shop private-window / addressee** branch is not included:
  0 related files changed vs 2.58.377; that work continues on its own branch.
- Owner-authored prompts, Personality Core/Style/Expression, Law 14,
  initiative decision/control files, settings, tariffs and rights are
  unchanged: `FACTORY_SET_SHA256_12 f2fcbcef6056`,
  `factory_set_fingerprint f2fcbcef6056`, `seal_integrity {}`,
  labels/seals for `factcheck.subject`, `temporal.analyst`,
  `temporal.validator` unchanged. Schema unchanged `65/56/55`; no migration,
  DDL, new dependency or secret.

## Release delta and preserved state

- Diff `566b41423..8c5356223` is metadata/docs/version/evidence only:
  `CHANGELOG.md`, `README.md`, `config/settings.py` (`APP_VERSION` 2.58.377 →
  2.58.378 prefix + preserved Prior history), `plans/docs/param-registry-
  round1025.meta.md`, five version-fixture literals, the copied owner audit
  and copied independent-review evidence. **No runtime/product behavior file
  changed after the reviewed candidate.**
- Product runtime in this release branch is identical to reviewed candidate
  `566b41423` / code `8bd5c8da7`; reviewed candidate and production product
  `605893148` are ancestors of the release commit.
- Protected paths unchanged vs production 2.58.377: PERMsoc plugin files 0,
  owner prompt files 0, initiative decision files
  (`initiative_observer.py`, `mca_intents.py`, `direct_l1.py`,
  `publication_coordination.py`) 0, shop private-window/addressee files 0,
  schema files 0; `AGENTS.md` diff is only the owner PERMsoc exception block
  (2 lines).
- R06 product changes are exactly the reviewed candidate set (Direct,
  prompt composer/session, initiative speech plumbing, nostalgia/lore,
  summaries, factcheck, checkup, search/web/youtube/video/voice handlers,
  shop cancel/free tasks/managed directives, Telegram delivery metadata,
  tool loop and tests/evidence); no new edits in this release commit.

## Verification (this release execution, metadata commit `8c5356223`)

Raw artifacts in `checks/`; provenance and pinned hashes in `PROVENANCE.md`.

- `checks/release_checks.txt`: version contract OK (`APP_VERSION=2.58.378`,
  all active fixtures updated, no stale active literals); param registry
  `768 == REGISTRY`, map complete, R17 clean; compileall OK; `node --check`
  OK for all five web JS files; scoped `git diff --check` clean for product/
  metadata vs base and production; reviewed-candidate runtime diff empty;
  protected-path counts 0; prompt pins and schema constants preserved.
  (Full evidence diff notes trailing whitespace only inside the
  byte-identical owner-audit document hard-break line and copied raw review
  logs; pre-existing `08a7af46d` post-deploy evidence log also has trailing
  whitespace, not product code.)
- `checks/pytest_r06.txt`: **26 passed** focused R06 contract suite.
  (An initial run hit the repo's 60 s per-test timeout during concurrent
  unrelated shop-branch pytest load; rerun with engineering timeout 300 s
  completed 26 passed in 64.01 s. Independent review
  `raw_pytest_r06.txt` also recorded 26 passed.)
- `checks/sim_check/` + `stdout.json`: 73 scenario IDs / **231 runs / 231
  PASS / 0 FAIL** through real product Dispatcher/handlers/stores/sender
  simulation (`run_r06_sim.py`).
- `checks/behavioral_check/` + `stdout.json`: honest
  **`blocked_no_product_llm`**, 72 unique samples, no fake PASS (no
  configured product LLM in container).
- `checks/owner-audit-probe.json`: owner audit §7 probes pass and are equal
  to the reviewed committed evidence (`quotes_status`, `core_flag`,
  `pinned_active`, `settings_read`, `compound`, `short_replies`,
  `p03_negative_controls`, `behavioral_formula`,
  `behavioral_judge_collection`).
- `checks/invariance_run/`: all speech/style/genre/factory prompt files
  unchanged; owner speech/style/genre prompt text changes **0**; initiative
  decision/control files unchanged and `plan_initiative_decision` identical;
  `handle_initiative` only reviewed speech-plumbing lines.
- `checks/baseline_run/`: baseline probes **7/7** FAIL on base
  `08a7af46d` → PASS on candidate, candidate failures **0**.
- `checks/pytest_targeted.txt`: **855 passed, 3 failed** across affected
  personality/shop/tasks/cancel/owner-free/directives/video/voice/checkup/
  factcheck/summary suites; the 3 failures are the review-documented
  unrelated pre-existing baseline failures
  (`test_summary_generator::TestEpic60RunningSummary::test_below_ratio_no_trigger`,
  `...::test_expired_summary_stays_then_retriggers_on_new_messages`,
  `test_summary_l2_writer::TestCanon::test_catalog_delta_sanctioned`
  settings-field 479 vs 478 fixture drift).
- `checks/pytest_p0_r05b.txt`: **337 passed, 2 skipped** focused P0 factcheck
  and non-browser R05B smoke. `checks/pytest_r05b_browser_addendum_unavailable.txt`
  records 7 setup errors in `test_r05b_scroll_addendum.py` because the
  environment has Playwright chromium 1248/1259 but expects build 1260
  (`Executable doesn't exist`); those browser tests are not claimed PASS and
  R06 changes no web asset (R05B browser acceptance belongs to 2.58.377).
- `checks/pytest_release_tools.txt`: **232 passed, 1 failed** release/
  manifest/deploy-identity/disk-retention/registry/tools suite; the single
  failure is the known pre-existing
  `test_deploy_identity_d4b::TestLocalSnapshotProvider::test_missing_root_or_commit_is_honest`
  (same baseline failure documented in 2.58.376/2.58.377 releases).
- `checks/js_contracts.txt`: **18/18** JS contract scripts rc=0 (including
  the four version-fixture suites bumped to 2.58.378).

## Deployment / rollback

- Standard §7 deploy on `192.255.209.205:/var/www/admin_bot`, service
  `admin_bot`: fetch remote branch `release/2.58.378-r06`, verify ancestry
  and rollback refs, checkout exact pushed release commit, write
  `tools/release_manifest.py`, preserve `.env`, DB, media, caches and
  untracked runtime files, one controlled `systemctl restart admin_bot`.
  No Telegram/production chat messages, owner prompts, personality,
  settings or DB migrations.
- Rollback target: production 2.58.377 product
  `60589314862a6b55cf62f9d89d8f7e37e69168e0` (tree
  `3cda1c6f621a486d214fa2e26b2648ec1e3d3404`) / release ref
  `08a7af46d6b45f15c4cd11cda49784a2917b62df`; code-only rollback after
  writer quiesce, schema unchanged 65/56/55, no DB restore. Earlier rollback
  2.58.376 `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e` remains available.
- Final deployment record and post-deploy verification: `DEPLOY_FINAL.md`.
- Pushed refs: `release/2.58.378-r06` (fast-forward from reviewed
  `feature/r06-personality-all-replies`; no force push); reviewed feature
  branch/evidence refs remain on remote. Exact deployed release commit/tree
  recorded in `DEPLOY_FINAL.md`.

## Honest residual

- **Live real product-LLM semantic behavioral acceptance remains
  NOT_VERIFIED / `blocked_no_product_llm`:** the 72-sample (12 IDs × 3 × A/B)
  blinded harness requires a configured product model and independent judge;
  none is configured in this container, and no behavior PASS is claimed.
  Resumption: configure the product LLM (and optionally separate judge) and
  run `behavioral_eval.py --out-dir <outside-candidate-dir>` on the exact
  deployed candidate.
- Real Telegram client observations (Android/desktop/Web) and the shop
  private-window/addressee audit are not part of this release; the shop P0
  branch continues separately.
- Known unrelated baseline failures above are preserved honestly, not waived
  as product PASS; R05B browser addendum could not launch due missing
  Playwright chromium 1260 build in this environment.
- Production live post-deploy verification is limited to read-only health,
  exact deployed identity/tree/version, state/schema/prompt/settings
  preservation, web shell/static/CSP/cache, new-path log inspection and
  disk/backup checks; no production chat messages or paid/model calls were
  triggered.
