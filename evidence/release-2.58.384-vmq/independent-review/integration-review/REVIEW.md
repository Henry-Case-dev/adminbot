# VMQ integration review — 2.58.384 on production 2.58.383 base

## Verdict

**PASS — engineering release readiness confirmed for integrated candidate branch HEAD `0d4dddf6559ef66e6f12d8a80ee745416aaf9b54` (merge `37b9e0035536aebc9eb18775ace5abe8ccb16421`, merge tree `892cd2358c03e93334a51db038cb3c6033a9c920`).**

The VMQ delta (`deb5874d3` / `797786e`) merges onto production 2.58.383
(`49bd97f`, deployed `34cbf1fe1`) without losing combined-audit 23.12, R06,
Action Router or updated-AGENTS behavior. All reviewed VMQ and combined/R06
consumer, event, UI, tool-canon and route probes pass; pre-existing baseline
failures are reproduced on the production parent; no integration blocker was
found.

Reviewed state (read-only):
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/VMQ-INTEGRATE-2-58-384-e96fc46de6f1-300c3db9`;
- Branch `release/2.58.384-vmq`; HEAD `0d4dddf6559ef66e6f12d8a80ee745416aaf9b54` (tree `f49d7611bf05a9a8825e834f3a03029dae69983b`; docs/evidence commit on top of merge `37b9e0035` tree `892cd2358c03e93334a51db038cb3c6033a9c920`);
- Parents: production 2.58.383 evidence `49bd97fcea332f11948b9af910ba0f5195e8f4e4` (deployed `34cbf1fe1`) and reviewed VMQ `797786ef802b6d500e7be3f1091fdfd5ea95f9dd` (code `deb5874d3`);
- `HEAD == origin/release/2.58.384-vmq`, worktree clean; production parent, VMQ parent, base `ef156bd5`, merge `37b9e0035` are ancestors;
- no product edits/deploy/real external/paid/secrets by reviewer.

## 1. Merge integrity and preserved semantics

- Merge overlap between parents since their merge base (`ef156bd5`) is only
  `services/direct_chat_service.py`; the merge commit auto-merged it and every
  other file comes cleanly from the VMQ delta/production parent.
- `services/direct_chat_service.py` retains both sides:
  combined/R06 `_is_simple_explicit_search_plan`, `ProtectedText` and
  `task_id="direct.writer"`; VMQ `handle_initiative` influence decision event,
  selected-candidate comparison, real `mca_bot_outputs` ledger `output_id`
  assignment and truthful published event (`INFLUENCE_STAGE_DECISION` /
  `INFLUENCE_STAGE_PUBLISHED`). No duplicate hooks or lost combined behavior.
- `services/nostalgia_worker.py`, `services/meme_initiative.py`,
  `services/mca_exploration.py`, `services/dream_worker.py`,
  `services/mca_dream_history.py`, `services/mca_episodes.py`,
  `services/status_service.py` contain the reviewed VMQ changes on the
  production base; no duplicate runtime/planner/catalog/payment/provider/event
  mechanism introduced.
- `AGENTS.md`, combined audit/Action Router files, R06 files, prompts,
  personality/Style, `config/settings.py`, schema/migrations, `manage.py`,
  and web/UI/JS files are untouched relative to production parent
  (`git diff 49bd97f..HEAD` is the 15-file VMQ delta + integration README).
- Version remains `2.58.383`; schema constants remain `66/56/55` with no
  schema/migration diff. No prompt/personality/settings/PERMsoc changes.
- Map/evidence honesty (`merge_and_map_checks.log`): VMQ Q-02/Q-03 remain
  `PENDING`; I-01..I-06/Q-09 remain `REVIEW`; total required counts are
  **14 REVIEW / 28 VERIFIED / 7 READY_FOR_LIVE / 24 PENDING**; no inflation;
  VMQ `plans/features/vmq-onto-01/slice-graph.json` absent and no slice-graph
  diff added. VMQ artifact hashes in `summary.json` match disk.

## 2. Independent probes and targeted tests

Own adapted probes (`probe_vmq_consumer.py`, `probe_combined_seams.py`,
`probe_r06_search.py`; logs in this directory):
- **VMQ I-02 consumer path:** real `NostalgiaWorker._pick_candidate` over pools
  2/3/4/5: baseline index-0 no-change draws produce exactly the deterministic
  control output (order/content/`year_lines`/`text`/prompt), selection/decision
  false, only selected event, no decision/published event and no event on
  `_emit_qan_persisted`; changed draws change output and emit ordered
  selected→decision_delivered, truthful publication only after emit; single,
  deferred, denied and PRNG variants truthful (no false influence).
- **Combined audit seams:** addressee active-history/current-member gate
  (left no obligation ambiguous, active obligation resolved, current member
  complete resolved/incomplete ambiguous, wrong/expired/inactive/conflict
  ambiguous); event ingress duplicate registration/processing/membership
  persistence + media-group directive dedup/indefinite; delete-rule single
  physical delete for two rules + indefinite expires 0 + 429/RetryAfter;
  chat-links direction/initiator/topic/unlinked/media/shop/revoke/expiry/bot
  checks and API router; render_chart→send_media actual ToolRouter PNG bytes/
  hash and TypedOutputs selectors; R06 search variant real Dispatcher/Direct
  search digest/role-once.
- **Tool canon:** `TOOL_CALLING_TOOLS` 34 unique; first 32 preserve exact old
  order; tail `render_chart`, `linked_chat`; handlers/declarations present.
- **Tests:** combined audit suite (10 files incl. rendered
  `test_chat_links_ui_e2e.py`) **358 passed**; R06 focused **614 passed**;
  R06 matrix **73 IDs / 231 runs, 231 passed, 0 failed**; R06 baseline probes
  **7/7 fixed, 0 candidate failures**; VMQ consumer tests **14 passed**; VMQ
  targeted regression **131 passed**; tool-canon 21-file set **6 failed, 854
  passed**; JS `node --check web/app.js` + 5 JS tests OK (`cogmap`, full
  migration, R04-04 random UI, R05 perf entry, round1037 random source);
  `py_compile` changed Python files OK; `git diff --check` clean.
- **Baseline attribution:** the 6 tool-canon failures are the same pre-existing
  classes (3 Settings 479==478, 2 video-download callback gate tests, 1
  `read_source_code` target-claim assertion); independently reproduced on the
  production parent `49bd97f` archive (`baseline_6_on_production_parent.log`).
  Candidate-induced failures: **0**. R06 baseline comparison also 0 candidate
  failures.

## 3. Residual / handoff

- No deploy, version bump, production writes, real Telegram/Stars/paid
  generation, real IBM/QPU/QAN calls or live product LLM executed by reviewer
  or candidate merge. Version remains `2.58.383`, ready for release
  orchestration/next-version bump (2.58.384) and the standard deploy process.
- VMQ live/preprod `consumer-*.json` / `same-pool-influence.json` evidence,
  real IBM/QPU Q-04/QM-08 and real publication/anti-spam checks remain external
  live residuals; map rows stay `REVIEW`/`PENDING` accordingly and are not
  claimed as live-verified.
- R06 behavioral 72-sample remains `blocked_no_product_llm` as in 2.58.383;
  combined UI/route evidence is simulated/local Chromium or controlled
  external boundary only, as documented.

## Raw files

- `REVIEW.md` — this review.
- `probe_vmq_consumer.py` + `probe_vmq_consumer.log`,
  `probe_combined_seams.py` + `probe_combined_seams.log`,
  `probe_r06_search.py` + `probe_r06_search.log`,
  `canon_and_identity_probe.log`.
- `vmq_tests14.log`, `vmq_regression131.log`, `combined_suite.log`,
  `r06_focused.log`, `r06_matrix.log`, `r06-scenarios/`,
  `baseline_compare.log`, `tool_canon_21.log`.
- `baseline_6_on_production_parent.log`,
  `merge_and_map_checks.log`, `branch_identity_checks.log`,
  `js_compile_checks.log`.
