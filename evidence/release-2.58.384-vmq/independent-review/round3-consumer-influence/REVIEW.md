# VMQ-ONTO-01 round 3 — independent review: QAN consumer influence I-01..I-06 / Q-09

## Verdict

**FAIL — engineering release readiness for product candidate `fdf931e4669bb8ca6c84029a598e82276278e916`.**

The slice is not safe to merge/deploy as a completed truthful QAN consumer-influence implementation. Two concrete contract violations are confirmed by independent probes against the real production handler paths (not builder helpers). The candidate tests/probe pass, but two of the required consumer-influence claims are only metadata/helper-level or overstate persisted evidence.

Reviewed state:
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/vmq-onto-01-3689dd92710d-e899d6c5`; branch `feature/vmq-onto-01-continuation`;
- HEAD `11630fe21db2f6dd48dd266ebd99b886e79bce97`, tree `984ac945db7bd330cfd21632e4a329b36084f17f`, clean, `HEAD == origin/feature/vmq-onto-01-continuation`;
- Product code commit `fdf931e4669bb8ca6c84029a598e82276278e916`; base production `ef156bd5ca0dc79eef1039b8a0af48c26b24fecd` (2.58.381), deployed runtime `f04fb2cd`; all are ancestors as claimed;
- prior round-2 PASS for Q-02/Q-03 fixes `1b4f1590d` remains untouched by this slice.

## Blocking findings

### B1 (I-02) — QAN focus does not reach the nostalgia candidate/output when the eligible pool fits the display cap, yet the event claims `selection_changed=true` and `decision_delivered=true`

Code: `services/nostalgia_worker.py::NostalgiaWorker._pick_candidate` (lines ~2199–2242).
- `_direction_pick()` records `info["direction"]`, emits `influence_stage=selected` with `selection_changed=true`, `decision_delivered=true`, and returns the chosen index.
- `_pick_candidate()` only reorders episodes when `len(ordered) > _EPISODES_MAX` (`_EPISODES_MAX = 4`). If the eligible pool has 2–4 episodes, `shown = ordered[:4]` is exactly the same list, same order, same `year_lines`, same `text`, and same LLM prompt regardless of the QAN draw.
- Independent probe (`independent_probe1.log`, `i02_full_pick_candidate_same_pool`) called the real `_pick_candidate` with the same 4-episode pool and two different draws:
  - draw 0 (`u=0.1`): chosen `episode:ep-3`, baseline `episode:ep-3`, `selection_changed=false`;
  - draw 1 (`u=0.6`): chosen `episode:ep-1`, baseline `episode:ep-3`, `selection_changed=true`, `decision_delivered=true`;
  - both returned the **identical** `shown_refs = [episode:ep-3, episode:ep-2, episode:ep-1, episode:ep-0]`, identical `year_lines`, and identical `text` (`ep:episode:ep-3 year:2023`).
- Thus in the normal small-pool case the module emits a false `decision_delivered=true`; the chosen focus is not used in the generated grounding input at all. This violates owner §6.6 ("навигация должна реально влиять…", `decision_delivered` means focus reached the module) and I-02 "ностальгия реально применяет QAN".
- The candidate test `test_i02_nostalgia_direction_uses_qan_focus_with_truthful_trace` and builder probe I-02 only call helper `_direction_pick` with 5 fake episode dicts; neither executes `_pick_candidate` or checks produced/rendered content. Hence they do not test the claimed consumer effect.

Required correction: make the chosen focus actually govern the shown/prompted nostalgia candidate for all eligible pool sizes (not only `pool > 4`), and only report `decision_delivered=true` after that focus is applied to the candidate/prompt; add a full `_pick_candidate`/publication-path test with pool ≤ cap proving different output/grounding for different admissible draws.

### B2 (I-01) — Persisted archive evidence overstates validated evidence, and can mark `published_or_persisted=true` / `evidence_count>0` with zero episodes written

Code: `services/mca_exploration.py::execute_archive_sample_job` (lines ~1381–1415).
- After `EpisodeService.process_batch`, the candidate unconditionally emits the lifecycle event `influence_stage=persisted`, `decision_delivered=true`, `published_or_persisted=true`, `evidence_count=len(portion)`, `persisted_refs=[mca_archive_coverage:..., task_jobs:...]`.
- When `episodes_written == 0` (the candidate's own test/probe use `llm=None`; probe `consumer-influence-probe.json` I-01 shows `coverage_after: episodes=0, verified_unique=2` and persisted `evidence_count=2`), the event still claims `published_or_persisted=true` and `evidence_count=2`, while the same lifecycle entity has `final=FINAL_NOT_USED` and `episodes=0`. There are no found episodes or validated episode/evidence refs; `evidence_count` counts processed raw messages, not validated evidence.
- This is inconsistent with owner §6.6 ("`published_or_persisted` — что эффект действительно реализован") and I-01 ("выбранные archive refs, найденные эпизоды, валидированные связи, coverage delta"). Marking a range verified/coverage persisted is pre-existing behavior (confirmed against base `ef156bd5c`), but the new influence event's `evidence_count`/`published_or_persisted`/`persisted_refs` truth claims are introduced by this slice and currently assert an evidence outcome that did not occur.
- The candidate test `test_i01_archive_focus_selection_and_persisted_coverage` asserts `evidence_count > 0` and `published_or_persisted is True` in exactly this zero-episode run, so the test encodes the overstatement rather than catching it.

Required correction: report `published_or_persisted` truthfully per actual persisted effect; `evidence_count` must count real validated episode/evidence refs (0 when none); do not claim persisted evidence when `episodes_written == 0` (or distinguish coverage-only persisted state from validated-evidence persisted state with honest fields), and align the test/evidence accordingly.

## Verified positives / preserved contracts

- `tests/test_vmq_q1_consumer_influence.py`: **7 passed** (`new_test.log`), non-tautological for Q-09, I-03, I-05, I-06; **not sufficient** for I-02/I-01 truth claims as above.
- Targeted regression run: `test_status_service.py`, `test_qnd_event_path.py`, `test_qnd_publication.py`, `mca10b block_a/b/c/d`, `test_evol014_meme_initiative.py` → **182 passed, 2 failed** (`targeted_regression.log`); the 2 failures are the pre-existing schema-version-pinned migration assertions (`latest == 48` vs schema 66) in untouched tests, same failure class reported by builder.
- Known base failure reproduced: `test_mca10a_random_source_block_e_round1037.py::test_reason_codes_additive_only` fails on pre-existing extra literals in `mca_random_source.py` reason codes; no reason code was added by this slice (`known_base_failure.log`).
- `node --check web/app.js` OK; `py_compile` changed modules/test/probe OK; `git diff --check` clean; `git status --porcelain` clean.
- Diff touches only 7 services + new test + evidence/map; no provider IDs, tables, reason codes, planners, prompts, personality/Style/settings/PERMsoc, or UI/JS files changed. `services/status_service.py::_public_uses_event` projection change is additive and bounded to 20 scalar fields; no route/API break observed.
- Q-09 same-pool behavior via `choose_conversation_alternative`/`handle_initiative` is truthful for the tested explored path; no forced publish in the hard silent gate; existing ledger/idempotency preserved in probes.
- I-03 ordinary sleep processes chosen cluster first and persists real `graph_fact` (watermark/idempotency preserved in tests); I-04 deep selection refs/anchors persist and use chosen historical anchors; I-05 explored path emits selected/decision/published around real ledger; I-06 automatic path reorders real summary input, keeps full window/prompts/ledger/dedup; manual `/meme` path intentionally bypasses focus (nonblocking scope note, live residual).
- Evidence hashes recorded in `summary.json` match files on disk: README `409e3239…`, probe JSON `be78660b…`, probe script `29a6e859…`, tests `fdc03386…`.
- Map status movement verified in prior round check / candidate map: only `I-01..I-06/Q-09` are `REVIEW` (7 rows); counts `14 REVIEW / 28 VERIFIED / 7 READY_FOR_LIVE / 24 PENDING`; no `VERIFIED` inflation; `Q-02/Q-03` preserved; `slice-graph.json` absent (no fabricated graph); historical evidence records preserved. (Map rows remain correctly below `VERIFIED`, but local evidence for B1/B2 is not acceptance-ready.)
- Prior round-2 PASS for Q-02/Q-03 is preserved and not re-reviewed.

## Honest residual

- Local/preprod live artifacts (`consumer-*.json`, `same-pool-influence.json`, real Telegram ledger) remain pending as builder states; this review does not accept them.
- Not deployed; no production/Telegram/IBM/paid calls performed; temporary SQLite/probes stayed under `/tmp/opencode`; no product edits made by the reviewer.

## Raw logs

- `new_test.log` — candidate 7-test file;
- `targeted_regression.log` — status/QND/MCA10b/meme regression subset;
- `known_base_failure.log` — reproduced pre-existing reason-code literal failure;
- `independent_probe1.log` + `independent_probe1.py` — reviewer independent production-handler probe (I-02 full `_pick_candidate` same-pool, I-02 deferred truth, I-05 primary miss, I-06 manual scope).
