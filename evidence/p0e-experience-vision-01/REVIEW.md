# Independent review — P0E-EXPERIENCE-VISION-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d84645775ffeIqi1DhvpoyZfde` (2026-12-16). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-p0e` at evidence HEAD
> `8b3afaddff5729b2e723e11a38199bf846167658`.

## Verdict: APPROVED / READY_TO_SHIP (controlled deployment)

**Exact candidate:** `de7edbb1c738cab58c5ec3a54f24217de78cbf60`
(branch `fix/p0e-experience-vision-2026-12-16`, base
`4e3eee74f12f699126854d752602b107262f3a1d` production master, version 2.58.350)
**Reviewed evidence HEAD:** `8b3afaddff5729b2e723e11a38199bf846167658`
(`evidence/p0e-experience-vision-01/report.md`)
**Recommended `review_ref`:** `evidence/p0e-experience-vision-01/REVIEW.md`

## Verified facts and fixes

**Experience/MCA16 — confirmed:**
- `lag_rows` is actual `COUNT` rows after cursors, not `max_id - cursor_rowid`;
  sparse/deleted/foreign IDs explain difference; `pending_rows=70` is separate
  `semantic_pending`, fresh lane not skipped; defect was mixing 4-year history
  tail into fresh lag and history consuming 27–36 LLM batches/pass while fresh
  got <=1.
- `services/mca_experience_jobs.py:3868-4063` actual COUNT separate
  `fresh_rows/history_rows`, `worst_fresh/history`, per-chat maps; `pending`
  separate. Backward-compatible snapshots: old without fields return `None`
  not 0 (`:1422-1429`; `experience_diagnostics.py:1341-1342`;
  `web/api/memory_overview.py:449-452`).
- `_note_fresh_lag` (`:5509-5601`) warns only on fresh `worst_fresh_rows`;
  `usage_json` splits `lag_rows/fresh_lag_rows`, `history_lag_rows`,
  `total_lag_rows`, `pending_rows`, cursor/max/threshold. History backlog emits
  no fresh WARN and not masked as fresh.
- Fresh priority and durable backoff: fresh loop before history (`:2821-2838`),
  fresh failure gets durable `retry_at` (`_defer_semantic_fresh_lane`,
  `:3570-3592,3675-3684`), cursor advances only after confirmed consume/book
  (`:3327-3363,3544-3568`); checkpoint after each batch, restart preserves
  cursors/retry (`:1969-2150`, tests).
- History budget: `semantic_history_rows_per_run()` (`:1180-1190`) reuses
  existing hot setting `memory.experience_archive_per_run_max` (default 200,
  valid range 1..5000), applied only to tail rows before fresh boundary
  (`:2817-2916`), not fresh; history not deleted/lost; no manual `cursor=max_id`;
  no parallel pipeline/DDL. `catch_up` expands only fresh/unsplit stream
  (`:3099-3101`).
- Tests confirm sparse IDs + multi-chat, `pending=70`, fresh-first +
  history-bound, LLM outage/resume/restart, no duplicates/loss
  (`tests/test_p0e_experience_vision_01.py:141-443`).

**Vision — confirmed:**
- 429 remains transient `rate_limited` (`mca_vision.py:956-984,1030-1055`), not
  `no_vision`; cooldown 300→3600s (`:508-510,1038-1052`), `Retry-After` lower
  bound up to 24h (`:804-825,843-857,1041-1051`), `rate_limit_streak` saved;
  successful probe clears cooldown/auto recovery without restart/manual reset;
  repeated `ensure_capability` no probe spam (`:1718-1740`).
- Capability gate `process_asset_job` (`:4168-4193`) transient reasons
  (`rate_limited`, timeout/transport/5xx/empty) to existing durable bounded
  retry/backoff (`_finish_analysis_or_job`, `:4505-4525`), not terminal failed;
  permanent causes (config/no_vision/model missing/auth/image rejection) remain
  terminal (`_capability_state_retryable`, `:4033-4050`).
- Albums: siblings share cooldown/no second probe, preserve separate durable
  jobs, both ready after recovery without mixing
  (test `:661-752`, actual `t.calls`).
- `recognize_target` (`:5800-5831`) returns `disabled` only for disabled,
  `unsupported` for no_vision, `unavailable` + `visible_reason` for temporary
  outage; postgen/MediaReadiness honest `rate_limited`/refusal without
  `visual_description/OCR` (`postgen_vision.py:183-203,331-375`;
  `media_readiness.py:65-89,334-371`).
- Owner model/route unchanged and tested; media not sent to text-only fallback
  at 429.

## Tests and evidence

- New file 9 tests (`test_p0e_experience_vision_01.py`) use real orchestration/
  durable state/events/API/route; only external LLM/vision transport boundary
  mocked; no substitution of tested mechanism.
- Two inherited scenarios `test_exp_e_trunc_lag_amendment.py:475-478,542-543`
  explicitly raise inherited `archive_per_run_max` to 5000 to test catch-up/
  merge; assertions unchanged; default bound covered by new tests.
- Builder-reported experience 222 passed; vision 269 passed/38 skipped;
  py_compile OK; pre-existing unrelated failures listed. Reviewer did not run
  tests (read-only no shell); raw pytest logs absent from evidence —
  reproducibility gap, not confirmed defect.
- API fields are backend JSON for admin diagnostics; UI/templates unchanged →
  no visual scope/Playwright/Browser Use required for this candidate.
- Version 2.58.350 unchanged; no AGENTS/DDL/deploy/prod-write signs; read-only
  sanitized production recon; no secrets/private content in report.md.

## Blocking findings

None.

## Non-blocking notes / gaps

1. Inherited fresh-lane merge condition with sparse IDs
   (`mca_experience_jobs.py:3498,3515` `main >= boundary - 1`) may not merge
   lane after tail drain if last old chat row `< boundary-1` due foreign IDs;
   no history loss/fresh block; separate follow-up recommended.
2. Analysis-level 429 (`mca_vision.py:2717-2718`) does not update capability
   cooldown; handled by durable job-retry/backoff (1h window), so siblings with
   already-ok capability may make one provider call but no probe spam/false
   analysis/terminal loss. Follow-up possible.
3. History drain default 200 rows/pass with ~1.56M backlog needs thousands passes;
   existing hot setting not hidden product limit, history preserved; owner/DevOps
   may raise existing setting if needed.
4. Live evidence: post-fix prod metrics/fresh-history lag/probe-429 count/failed
   jobs/actual drain/real paid LLM-Vision/live Telegram not checked; independent
   test rerun + raw logs remain deployment steps.
5. `memory_overview.py:449-452` uses `_opt_seconds` for row counts (numerically
   correct naming semantic); `semantic_progress` job subset `:149-162` lacks
   split fields but they exist in `semantic_lag`.

## Russian outcome

Кандидат `de7edbb1...` исправляет подтверждённые причины P0E: разделяет
измеренные fresh/history lag, pending отдельной семантикой, fresh priority с
существующим бюджетом истории и durable backoff LLM; Vision 429 остаётся
временным rate_limited с cooldown/Retry-After без probe-spam, временные
capability-отказы идут в durable retry, альбомы и честные статусы сохранены без
ложного анализа/text-only fallback. Блокирующих дефектов нет. Не подтверждены
post-deploy/live показатели и независимый test rerun — обязательны на этапе
controlled deployment/DevOps.
