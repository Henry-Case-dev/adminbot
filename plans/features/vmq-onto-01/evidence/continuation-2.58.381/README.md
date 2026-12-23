# VMQ-ONTO-01 continuation on production 2.58.381 (QAN consumer influence I-01..I-06 / Q-09)

- **Worktree/branch:** `feature/vmq-onto-01-continuation`
- **Base:** `ef156bd5ca0dc79eef1039b8a0af48c26b24fecd` (production 2.58.381 evidence HEAD; deployed runtime `f04fb2cd`)
- **Product candidate:** `fdf931e4669bb8ca6c84029a598e82276278e916`
- **Scope:** next bounded local slice from `requirements-map.json`: truthful
  QAN consumer influence for memory/archive exploration (I-01), nostalgia
  (I-02), ordinary sleep (I-03), deep sleep (I-04), ordinary initiative
  (I-05), meme initiative (I-06) and same-pool influence comparison (Q-09).
  No QPU/credentials, no deploy/version bump, no production writes; prompts,
  personality, Style, settings, PERMsoc, R04/R05B/R06/shop/self-diag behavior
  not changed.
- **Mode:** controlled local production handlers + scripted external
  provider/model/transport boundary + temporary SQLite. No network, no real
  IBM/QPU/paid calls, no secrets.

## 1. Mechanism implemented

All six consumers now trace the same truthful QAN influence contract through
the existing `random_uses` event stream (`mca-13`/`mca-10b`, component
`random`, existing `StatusService.random_uses_snapshot` read-only projection):

- `baseline_focus_ref` / `deterministic_reference_choice` — what the ordinary
  deterministic choice would pick on the same eligible pool (no second
  execution/draw/shadow pipeline);
- `chosen_focus_ref` and `selection_changed` — whether QAN actually selected a
  different admissible focus;
- `decision_delivered` — whether that focus reached the owning module;
- `published_or_persisted` with `evidence_count` and R17-safe `persisted_refs`
  — only after a real send/ledger row/DB revision/coverage merge;
- honest `actual_source` / `actual_provider` / `fallback_reason` where a draw
  was made; deferred/failed draw never becomes a fake selection.

Implemented in the owning layers (no new provider IDs, reason codes, tables,
scheduler, or random source; no hardcoded provider/event shortcuts):

- `services/mca_exploration.py`: shared `focus_ref`, `selection_influence`,
  `emit_influence`, `select_focus_index`; archive selection/enqueue/execution
  carries influence metadata and persists coverage refs; `ExplorationResult`
  records baseline/selection fields and `journal_exploration` emits them.
- `services/direct_chat_service.py` (`handle_initiative`): conversation
  selection baseline/chosen recorded; decision stage emitted after
  `decide_initiative`; publication stage emitted only after actual send and
  existing `mca_bot_outputs` ledger write; hard context gates can silence with
  `decision_delivered=false` and no publish/ledger row.
- `services/dream_worker.py`: ordinary sleep chooses a semantic cluster focus
  among eligible top clusters via QAN (`sleep_after_consolidation`), preserves
  pending/leftover/watermark semantics, and records persisted `graph_fact:<id>`
  only after real belief write; deep sleep carries influence into durable
  `mca_pipeline_runs.report_json` under `anchors.selection`/`anchors.influence`
  and emits selected/persisted events around the existing deep run.
- `services/mca_dream_history.py`: deterministic ranked reference choice
  computed on the same eligible pool and compared with the random pick;
  `selection_meta` now includes baseline/chosen refs + `selection_changed`.
- `services/nostalgia_worker.py`: direction selection records baseline/chosen
  episode refs, `selection_changed`, delivery flag and source provenance;
  publication event emitted only after confirmed send/memory-use stamp.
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
| **I-01** | `mca_exploration.select_archive_sample`, `_archive_sample_select_and_enqueue`, `execute_archive_sample_job`; baseline/chosen archive period, job payload, persisted coverage refs | `test_vmq_q1_consumer_influence.py::test_i01_archive_focus_selection_and_persisted_coverage` | `consumer-influence-probe.json` I-01: same chat two periods, quantum stub selects second period, job succeeds, coverage delta `verified_unique=2`, persisted event `selection_changed=true`, `published_or_persisted=true`, refs `mca_archive_coverage:-100:2023-11`, `task_jobs:...` | Real preprod `consumer-memory.json` artifact and independent review pending; direct fact-answer completeness/provenance regression evidence not re-run here (existing R04/R05B suites passed). Map stays below VERIFIED. |
| **I-02** | `nostalgia_worker._direction_pick` baseline/chosen episode refs, truthful source/fallback, selection event; used by `_pick_candidate`; `_emit_qan_persisted` after actual send | `test_vmq_q1_consumer_influence.py::test_i02_nostalgia_direction_uses_qan_focus_with_truthful_trace` | I-02: 5 ranked episodes, value `u=0.99` selects last (`episode:ep-4`) vs baseline `episode:ep-0`, event has `selection_changed=true`, `decision_delivered=true`, quantum/lfdr | Real publication/anti-spam live preprod `consumer-nostalgia.json` pending; existing nostalgia publication suite has pre-existing container baseline failures (random provider unavailable / fake delegation signatures) reproduced on base archive, not caused by this slice. |
| **I-03** | `dream_worker._process_chat` ordinary sleep focus draw among eligible top clusters, reorder focus first preserving leftover/watermark, persisted `graph_fact` evidence only after real belief write | `test_vmq_q1_consumer_influence.py::test_i03_ordinary_sleep_qan_focus_persists_truthful_influence` | I-03: two clusters, index 1 selects `cluster:1,2` vs baseline `cluster:3,4`; two beliefs persisted, watermark `4`, second run `distilled=0` (idempotent, no new belief), persisted event `graph_fact:5` | Real preprod `consumer-sleep.json` and independent review pending; pre-existing `test_dream_worker`/smoke fake-LLM signature failures confirmed identical on base archive. |
| **I-04** | `mca_dream_history.select_historical_candidates` reference vs chosen refs; `dream_worker` deep report `anchors.selection` + `anchors.influence`, selected/persisted events, real `_write_paradigm`; existing `sleep.deep` report keeps exactly 8 top-level groups | `test_vmq_q1_consumer_influence.py::test_i04_deep_selection_meta_keeps_reference_choice_and_changed` | I-04: 3 historical anchors, shifted pick changes focus `tg:-100:11 -> tg:-100:12`, deep run `written` writes `graph_fact:1`, report `anchors.influence.published_or_persisted=true`, persisted event ref `graph_fact:1` | Real multi-year preprod `consumer-deep-sleep.json` pending; Q-04/QM-08 hardware remains blocked_external; baseline `test_mca06_sleep_h` explore wiring failure reproduced on base archive. |
| **I-05** | `direct_chat_service.handle_initiative` + `mca_exploration` conversation selection; baseline primary, changed focus -> decision_delivered -> actual send + ledger ref; silence gate no forced publish | `test_vmq_q1_consumer_influence.py::test_i05_initiative_selection_changed_and_delivered_without_forced_publish` | I-05: real `handle_initiative` delivered `probe-q09-ok`, ledger row `mca_bot_outputs:1` (`initiative_reply`, `delivered`), events selected/decision/published; `sensitive_moment` run silent, zero extra sends/ledger rows, `decision_delivered=false` | Live preprod `consumer-initiative.json` and real Telegram/broadcast verification pending; no forced publish proven locally. |
| **I-06** | `meme_initiative.select_context_focus` picks real window focus by QAN; existing summary/joke/image prompts unchanged, full window retained, budget/quota/ledger/dedup intact; influence in attempt facts + events | `test_vmq_q1_consumer_influence.py::test_i06_meme_focus_changes_summary_input_keeps_prompts_and_ledger` | I-06: same 3-message window, `u=0.9` vs `u=0.1` gives different summary input focus and different summaries (`про рыб` vs `про кота`), prompts exact factory literals, one spent ledger slot each, published event has `mca_bot_outputs:<id>` | Real model/image pipeline and live preprod `consumer-meme.json` pending; no prompt edits; existing meme suite non-baseline tests passed. |
| **Q-09** | Same-pool comparison via `choose_conversation_alternative` baseline + chosen refs; decision metadata; local probe proves two different draws on identical admissible pool yield different admissible focus and no forced publish | `test_vmq_q1_consumer_influence.py::test_q09_same_pool_different_draws_change_admissible_focus`, `test_i05_...` | Q-09: same pool `[primary, alt-1, alt-2]`, run0 chooses `alt-1`, run1 chooses `alt-2`; both baseline `primary`, `selection_changed=true`; silent negative no publish | Real preprod `same-pool-influence.json` and real provider matrix pending; status stays below VERIFIED. |

## 3. Evidence artifacts

- `consumer-influence-probe.json` — machine-readable local probe across all
  six consumers + Q-09 with actual event fields, lineage refs, coverage/belief
  DB checks, ledger rows and negative no-forced-publish case.
- `probe_consumer_influence.py` — reproducible probe script (temporary SQLite,
  scripted external boundaries; no network/real QPU/secrets).
- `tests/test_vmq_q1_consumer_influence.py` — 7 focused production-handler
  tests covering the same rows.
- `summary.json` — row evidence map, counts, checks and residual blockers.

## 4. Checks and results (current candidate `fdf931e46`)

- `tests/test_vmq_q1_consumer_influence.py` → **7 passed**.
- Focused QRNG/VMQ/QND/initiative/MCA-10a/b suite (26 files):
  **428 passed, 9 failed**; all 9 failures reproduced identically on an
  extracted base `ef156bd5c` archive (pre-existing container/environment
  failures in `test_mca10a_random_source_block_c/d_round1037.py` and
  `test_mca09_intents_block_e_round1040.py`), not introduced by this slice.
- Sleep suites (`mca06_sleep_b..i`, `test_deep_sleep`, `mca17`):
  **217 passed, 1 failed**; the sole failure
  (`test_mca06_sleep_h_round1036.py::...::test_explore_on_passes_source_and_records_selection`)
  reproduces on base archive.
- Meme suites (`test_evol014_meme_initiative`, `test_meme_pipeline_stages`,
  `test_meme_joke_speech_layers`, `test_p0_meme_publication_hotfix`,
  `test_p0_meme_image_only`): **150 passed, 5 failed**; all 5 failure classes
  (schema-version pinned migration tests and 3 speech-layer baseline tests)
  reproduce on base archive.
- Status/R04/R05B/R06/shop/self-diag smoke selection (11 files, including
  `test_status_service`, qnd event/publication, R04-04 API/matrix, R05B
  layout/consumers, shop financial status, self-diag analytics, R06 personality):
  **146 passed**.
- `test_evol001_005_status_widgets.py`: 27 passed, 5 pre-existing stale
  assertions on untouched `web/` markup (same baseline class recorded in
  2.58.380 evidence).
- `test_mca10a_random_source_block_e_round1037.py`: 7 passed, 1 pre-existing
  failure `test_reason_codes_additive_only` (pinned `REASON_CODES` count 360 vs
  pre-existing IBM P5 literals; no reason code added by this slice).
- `test_dream_worker.py` + sleep smoke/fallback selected smokes: 74 passed,
  18 pre-existing baseline failures (fake LLM `role` kwarg mismatch etc.),
  reproduced on base archive.
- JS: `node --check web/app.js` OK; 7 focused QRNG/R04-04 UI JS tests PASS.
- `py_compile` changed modules/probe/test → OK; `git diff --check` → clean.
- No web/UI/JS files changed in this slice (pure backend/telemetry); visual
  quality gate not applicable; existing rendered UI was not altered.

## 5. Residual / next decision

- **I-01..I-06 / Q-09:** local implementation and deterministic local evidence
  complete; map moves these 7 rows to **REVIEW** (not VERIFIED) because
  independent review and real preprod/live `consumer-*.json`/`same-pool-influence.json`
  evidence remain required. No status/denominator inflation for external/live rows.
- Q-04/QM-08 remain `blocked_external` (IBM credentials/QPU); Q-05/Q-06 pool
  race/purity dedicated evidence and remaining S/U observability live work
  remain on the map. `slice-graph.json` remains absent from base/branch/workspace;
  no fabricated graph added.
- Next: independent Reviewer re-check of candidate `fdf931e46` and the
  probe/tests, then live preprod consumer evidence; separate approved increments
  for remaining QAN consumers/observability/IBM adaptive-wait.
