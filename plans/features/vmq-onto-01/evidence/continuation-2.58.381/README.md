# VMQ-ONTO-01 continuation on production 2.58.381 (QAN consumer influence I-01..I-06 / Q-09)

- **Worktree/branch:** `feature/vmq-onto-01-continuation`
- **Base:** `ef156bd5ca0dc79eef1039b8a0af48c26b24fecd` (production 2.58.381 evidence HEAD; deployed runtime `f04fb2cd`)
- **Product candidates:** initial `fdf931e4669bb8ca6c84029a598e82276278e916`;
  review-round-3 fixes `f325da69eeae4e1619e764393d1ffd3a656b2237`;
  round-3 follow-up no-change draw truth `deb5874d36b3c465b017a990ad307ec53d3d7798`
- **Scope:** next bounded local slice from `requirements-map.json`: truthful
  QAN consumer influence for memory/archive exploration (I-01), nostalgia
  (I-02), ordinary sleep (I-03), deep sleep (I-04), ordinary initiative
  (I-05), meme initiative (I-06) and same-pool influence comparison (Q-09).
  Review round 3 blockers B1/B2 fixed at the owning mechanisms (§3). No
  QPU/credentials, no deploy/version bump, no production writes; prompts,
  personality, Style, settings, PERMsoc, R04/R05B/R06/shop/self-diag behavior
  not changed.
- **Mode:** controlled local production handlers + scripted external
  provider/model/transport boundary + temporary SQLite. No network, no real
  IBM/QPU/paid calls, no secrets.

## 1. Mechanism implemented

All six consumers trace the same truthful QAN influence contract through the
existing `random_uses` event stream (`mca-13`/`mca-10b`, component `random`,
existing `StatusService.random_uses_snapshot` read-only projection):

- `baseline_focus_ref` / `deterministic_reference_choice` — what the ordinary
  deterministic choice would pick on the same eligible pool (no second
  execution/draw/shadow pipeline);
- `chosen_focus_ref` and `selection_changed` — whether QAN actually selected a
  different admissible focus;
- `decision_delivered` — reported only after that focus is actually applied to
  the owning module/candidate/prompt;
- `published_or_persisted` with `evidence_count` and R17-safe `persisted_refs`
  — only after real written episodes/revisions/ledger rows;
- honest `actual_source` / `actual_provider` / `fallback_reason` where a draw
  was made; deferred/failed draw never becomes a fake selection.

Implemented in the owning layers (no new provider IDs, reason codes, tables,
scheduler, or random source; no hardcoded provider/event shortcuts):

- `services/mca_exploration.py`: shared `focus_ref`, `selection_influence`,
  `emit_influence`, `select_focus_index`; archive selection/enqueue/execution
  carries influence metadata; execution uses real `episode_ids` returned by
  `EpisodeService.process_batch` and splits persisted vs not_persisted truth;
  `ExplorationResult` records baseline/selection fields and
  `journal_exploration` emits them.
- `services/mca_episodes.py`: additive `counters["episode_ids"]` with actual
  created episode IDs (used for truthful archive evidence refs/count).
- `services/direct_chat_service.py` (`handle_initiative`): conversation
  selection baseline/chosen recorded; decision stage emitted after
  `decide_initiative`; publication stage emitted only after actual send and
  existing `mca_bot_outputs` ledger write; hard context gates can silence with
  `decision_delivered=false` and no publish/ledger row.
- `services/dream_worker.py`: ordinary sleep chooses a semantic cluster focus
  among eligible top clusters via QAN (`sleep_after_consolidation`), preserves
  pending/leftover/watermark semantics, records persisted `graph_fact:<id>`
  only after real belief write; deep sleep carries influence into durable
  `mca_pipeline_runs.report_json` under `anchors.selection`/`anchors.influence`
  and emits selected/persisted events around the existing deep run.
- `services/mca_dream_history.py`: deterministic ranked reference choice
  computed on the same eligible pool and compared with the random pick;
  `selection_meta` includes baseline/chosen refs + `selection_changed`.
- `services/nostalgia_worker.py`: `_direction_pick` records the chosen
  direction (`decision_delivered=false`); `_pick_candidate` applies the chosen
  episode to the actual shown candidate for **all** eligible pool sizes (2–4
  and >4) only when it actually changes chosen episode/order/output, sets
  `decision_delivered=true` and emits the separate decision-delivered event
  only after that change; baseline-index-0 no-change draws keep
  `selection_changed=false`, `decision_delivered=false` and emit no
  decision/published event; single-episode and deferred paths make no false
  influence/delivery claims; publication event emitted only after confirmed
  send/memory-use stamp.
- `services/meme_initiative.py`: QAN chooses a focus message among the real
  current window before the existing summary stage; focused input is ordered
  first but the full window, editable prompts, budget, placeholder/image
  pipeline, dedup/quota and ledger are preserved. Influence/selection fields
  are stored in attempt facts and selected/published events; existing trigger
  trace stays intact.
- `services/status_service.py`: additive projection scans safe scalar fields
  across the entity (bounded 20) so influence flags are visible and nested
  refs/lists cannot push them out.

## 2. Row mapping (local implementation / evidence / residual)

| Row | Local implementation | Local tests | Probe scenario | Residual / honest status |
|---|---|---|---|---|
| **I-01** | `mca_exploration.select_archive_sample`, `_archive_sample_select_and_enqueue`, `execute_archive_sample_job`; baseline/chosen archive period, job payload, real episode IDs/count/refs on success; zero/FINAL_NOT_USED is `not_persisted` with count 0 and no evidence refs | `test_vmq_q1_consumer_influence.py::test_i01_archive_focus_selection_persisted_success_and_retry`, `test_i01_archive_zero_written_reports_not_persisted_honestly` | `consumer-influence-probe.json` I-01: `zero_written_duplicate` → `not_persisted`, evidence_count 0, persisted_refs [], outcome skipped/FINAL_NOT_USED, coverage-only state separated; `success_written` → 2 real episodes, persisted true, evidence_count 2, episode refs + coverage ref, retry terminal/no duplicates | Real preprod `consumer-memory.json` artifact and independent review pending; direct fact-answer completeness/provenance regression evidence not re-run here (existing R04/R05B suites passed). Map stays below VERIFIED. |
| **I-02** | `nostalgia_worker._pick_candidate` applies QAN focus to actual shown candidate for 2–4 and >4 pools only when focus changes episode/order/output; no-change baseline draw keeps selection_changed=false/decision_delivered=false with no decision/published event; `_emit_qan_persisted` after actual send only | `test_i02_pick_candidate_applies_qan_focus_for_all_pool_sizes` (pool 2/3/4/5, baseline u=0.0 + changed), `test_i02_pick_candidate_deferred_draw_no_false_influence`, `test_i02_single_eligible_episode_does_not_claim_influence`, `test_i02_nostalgia_direction_uses_qan_focus_with_truthful_trace` | I-02: `same_pool_4` draw `0.1` baseline no-change -> `no_change_truthful=true` (selection=false, decision=false, only selected event); draw `0.6` changes shown_refs/year_lines/text/prompt with truthful decision event; `single_no_influence` and deferred no false delivery | Real publication/anti-spam live preprod `consumer-nostalgia.json` pending; existing nostalgia publication suite has pre-existing container baseline failures reproduced on base archive, not caused by this slice. |
| **I-03** | `dream_worker._process_chat` ordinary sleep focus draw among eligible top clusters, reorder focus first preserving leftover/watermark, persisted `graph_fact` evidence only after real belief write | `test_vmq_q1_consumer_influence.py::test_i03_ordinary_sleep_qan_focus_persists_truthful_influence` | I-03: two clusters, index 1 selects `cluster:1,2` vs baseline `cluster:3,4`; two beliefs persisted, watermark `4`, second run `distilled=0` (idempotent, no new belief), persisted event `graph_fact:5` | Real preprod `consumer-sleep.json` and independent review pending; pre-existing `test_dream_worker`/smoke fake-LLM signature failures confirmed identical on base archive. |
| **I-04** | `mca_dream_history.select_historical_candidates` reference vs chosen refs; `dream_worker` deep report `anchors.selection` + `anchors.influence`, selected/persisted events, real `_write_paradigm`; existing `sleep.deep` report keeps exactly 8 top-level groups | `test_vmq_q1_consumer_influence.py::test_i04_deep_selection_meta_keeps_reference_choice_and_changed` | I-04: 3 historical anchors, shifted pick changes focus `tg:-100:11 -> tg:-100:12`, deep run `written` writes `graph_fact:1`, report `anchors.influence.published_or_persisted=true`, persisted event ref `graph_fact:1` | Real multi-year preprod `consumer-deep-sleep.json` pending; Q-04/QM-08 hardware remains blocked_external; baseline `test_mca06_sleep_h` explore wiring failure reproduced on base archive. |
| **I-05** | `direct_chat_service.handle_initiative` + `mca_exploration` conversation selection; baseline primary, changed focus -> decision_delivered -> actual send + ledger ref; silence gate no forced publish | `test_vmq_q1_consumer_influence.py::test_i05_initiative_selection_changed_and_delivered_without_forced_publish` | I-05: real `handle_initiative` delivered `probe-q09-ok`, ledger row `mca_bot_outputs:1` (`initiative_reply`, `delivered`), events selected/decision/published; `sensitive_moment` run silent, zero extra sends/ledger rows, `decision_delivered=false` | Live preprod `consumer-initiative.json` and real Telegram/broadcast verification pending; no forced publish proven locally. |
| **I-06** | `meme_initiative.select_context_focus` picks real window focus by QAN; existing summary/joke/image prompts unchanged, full window retained, budget/quota/ledger/dedup intact; influence in attempt facts + events | `test_vmq_q1_consumer_influence.py::test_i06_meme_focus_changes_summary_input_keeps_prompts_and_ledger` | I-06: same 3-message window, `u=0.9` vs `u=0.1` gives different summary input focus and different summaries (`про рыб` vs `про кота`), prompts exact factory literals, one spent ledger slot each, published event has `mca_bot_outputs:<id>` | Real model/image pipeline and live preprod `consumer-meme.json` pending; no prompt edits; existing meme suite non-baseline tests passed. |
| **Q-09** | Same-pool comparison via `choose_conversation_alternative` baseline + chosen refs; decision metadata; local probe proves two different draws on identical admissible pool yield different admissible focus and no forced publish | `test_vmq_q1_consumer_influence.py::test_q09_same_pool_different_draws_change_admissible_focus`, `test_i05_...` | Q-09: same pool `[primary, alt-1, alt-2]`, run0 chooses `alt-1`, run1 chooses `alt-2`; both baseline `primary`, `selection_changed=true`; silent negative no publish | Real preprod `same-pool-influence.json` and real provider matrix pending; status stays below VERIFIED. |

## 3. Independent review round 3 fixes (B1/B2)

Review: `/workspace/adminbot/evidence/review-source-inputs-vmq/round3-consumer-influence/REVIEW.md`
(candidate `fdf931e46`); verdict FAIL with 2 reproduced blockers; prior PASS areas preserved.

- **B1 — I-02 small-pool QAN focus unreachable / false delivery (nostalgia):**
  `_direction_pick` now only emits selection-stage event with
  `decision_delivered=false`; `_pick_candidate` applies the chosen episode to
  the actual candidate/order for every pool size (`[chosen] + rest`, shown cap
  preserved) only if it changes chosen episode/order/output, updates direction
  metadata and emits a separate `decision_delivered` event only after
  candidate/prompt grounding actually changes. **Targeted recheck follow-up:**
  when draw selects deterministic baseline index 0 (same candidate/order/prompt),
  `selection_changed=false`, `decision_delivered=false`, no decision-delivered
  or published event is emitted, and `_emit_qan_persisted` skips no-change
  candidates. Added real `_pick_candidate` consumer tests for baseline u=0.0
  and changed draws on pools 2/3/4/5, single episode, and deferred draw; probe
  now reports `no_change_truthful=true` and `changed_truthful=true`; clean
  independent probe rerun shows draw `0.1` decision false/no decision event,
  draw `0.6` changed output + decision event, deferred decision false.
- **B2 — I-01 archive persisted event overstated zero-episode runs:**
  `EpisodeService.process_batch` now returns additive `episode_ids`;
  `execute_archive_sample_job` derives `episodes_written`/`evidence_count`
  from actual written episodes. Success writes emit `influence_stage=persisted`,
  `decision_delivered=true`, `published_or_persisted=true`,
  `evidence_count=len(episode_ids)`, `persisted_refs` =
  `episode:<id>` refs + coverage ref and coverage before/after deltas.
  Zero/duplicate/FINAL_NOT_USED emits `influence_stage=not_persisted`,
  `decision_delivered=false`, `published_or_persisted=false`,
  `evidence_count=0`, `persisted_refs=[]`, outcome `skipped`,
  reason `exploration_not_used`, final `not_used`, and separates
  `coverage_updated`/coverage counters from evidence; tests cover
  success/zero/retry and probe covers both.

## 4. Evidence artifacts

- `consumer-influence-probe.json` — machine-readable local probe across all
  six consumers + Q-09, with updated I-01 success/zero and I-02 full
  `_pick_candidate` output; includes event fields, DB refs, ledger rows and
  negative cases.
- `probe_consumer_influence.py` — reproducible probe script (temporary SQLite,
  scripted external boundaries; no network/real QPU/secrets).
- `tests/test_vmq_q1_consumer_influence.py` — 13 focused production-handler
  tests covering the rows, including B1/B2 regressions.
- `summary.json` — row evidence map, counts, checks and residual blockers.

## 5. Checks and results (current candidate `deb5874d3`)

- `tests/test_vmq_q1_consumer_influence.py` → **14 passed** (includes baseline
  u=0.0 no-change and changed draws for pool 2/3/4/5, deferred and single
  consumer-level tests, archive success/zero/retry).
- Targeted archive/QND/status/initiative regression:
  `test_mca10b block_a/b/c/d` + `test_status_service` + `test_qnd_event_path`
  + `test_qnd_publication` + nostalgia direction + new file → **131 passed**.
- MCA-10a block a–e: **76 passed, 4 failed**; failures are the same
  pre-existing baseline classes on `ef156bd5c` (block_c/d catalog/status
  fixtures 3; `test_reason_codes_additive_only` pinned count vs IBM P5
  literals; no reason code added).
- Sleep/meme 2.58.381 smoke selection: **176 passed, 3 failed**; failures are
  pre-existing baseline failures (`mca06_sleep_h explore_on` and meme
  schema-version-pinned migration assertions) reproduced on base archive.
- `test_mca05_episodes_stories_round1027.py` + `test_vmq_m1_episode_contract.py`:
  **86 passed, 11 failed**; all 11 reproduce on base archive (pre-existing
  fake-LLM signature TypeErrors), not caused by this slice.
- Prior round status/R04/R05B/R06/shop/self-diag smoke selection: **146 passed**
  (11 files); JS `node --check web/app.js` OK; 7 focused QRNG/R04-04 UI JS
  tests PASS.
- `py_compile` changed modules/probe/test → OK; `git diff --check` → clean.
- No web/UI/JS files changed in this slice (pure backend/telemetry); visual
  quality gate not applicable; existing rendered UI was not altered.

## 6. Residual / next decision

- **I-01..I-06 / Q-09:** local implementation and deterministic local evidence
  complete after round-3 fixes; map rows remain **REVIEW** (not VERIFIED)
  because independent review and real preprod/live `consumer-*.json` /
  `same-pool-influence.json` evidence remain required. Counts unchanged:
  **14 REVIEW / 28 VERIFIED / 7 READY_FOR_LIVE / 24 PENDING**.
- Q-04/QM-08 remain `blocked_external` (IBM credentials/QPU); Q-05/Q-06 pool
  race/purity dedicated evidence and remaining S/U observability live work
  remain on the map. `slice-graph.json` remains absent from base/branch/workspace;
  no fabricated graph added.
- Next: independent Reviewer re-check of candidate `deb5874d3` and the
  updated probe/tests, then live preprod consumer evidence; separate approved
  increments for remaining QAN consumers/observability/IBM adaptive-wait.
