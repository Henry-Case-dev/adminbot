# Gaps and scope boundaries — SYS-SQLITE-LOCK-CONTENTION-01

## Explicitly out of scope / not done

- No production deployment, release version bump, `AGENTS.md`, workflow DB or
  queue mutation was performed by this task.
- Production confirmation was read-only (`journalctl`, SQLite `mode=ro`,
  process/service identity, `/healthz`). No production load test, live lock
  stack dump during contention, or write probe was run. The production root
  cause is established from concurrent log correlation + `mca_community_builds`
  magnitudes + deployed code inspection; final live verification happens at
  the separate release/deploy step.
- Cross-process SQLite writers (CLI/other OS processes) are not covered by the
  in-process gate; they retain the existing SQLite `busy_timeout` and bounded
  caller retries unchanged.

## Limits / compatibility

- No `busy_timeout` or retry constants were increased:
  `DatabaseService` 5000 ms / 3 bounded retries, `ShopVoteStore` 5000 ms / 3
  BEGIN retries, `memory_rebuild`/`smart_cache` 5000 ms / 3 retries, meme
  journal 250 ms / bounded attempts all preserved. New gate wrappers on sync
  stores use `attempts=1` (only canonical lock-exhaustion accounting), and
  existing bounded BEGIN retry loops are preserved.
- Dedicated WAL read connections and existing read paths were preserved; only
  writes/transactions were serialized through the canonical gate.
- `handlers/shop_panel.py` also fixes a concurrent same-draft answer race
  exposed when saves are offloaded: a post-send revision bump no longer drops
  the buyer's typed answer while the same active token is still live.

## Pre-existing failures observed in broad suites (not introduced by this diff)

Several static/migration suites fail on the unchanged base tree:

- UTF-8 BOM in `services/image_credits.py` breaks tests that call
  `ast.parse(path.read_text(encoding="utf-8"))`
  (`test_mca01_tx_task_supervisor_round1027.py`,
  `test_p0_scheduler_loop.py`, `test_memory_identity.py` structural checks,
  `test_initiative_coordination.py` structural check) — file unmodified here.
- `test_memory_communities_migration.py` (4), `test_evol014_meme_initiative.py`
  (2), `test_memory_identity.py` migration checks: hard-coded old schema heads
  (48/43/40) vs current schema version 64 — migrations untouched here.
- `test_initiative_coordination.py` time-based conflict tests use fixed
  `NOW=2026-11-03`, whose claims are already expired relative to the current
  date; confirmed same failure on base HEAD. Related structural failure is the
  pre-existing BOM / `tools/rlr_live_proof.py` check.
- `test_initiative_delivery_telemetry.py` (2), `test_initiative_speech_layers_chat_overrides.py`
  (4), `test_memory_maintenance.py` (12): stub/LLM signature mismatches in
  unmodified `direct_chat_service`/`memory_maintenance` test doubles.
- `test_shop_natural_personality_group_2026_12_15.py::test_visual_window_expiry_keeps_draft_and_plain_answer_continues`
  fails identically on base HEAD: the test assigns a custom-clock store then
  calls `setup_shop_panel(service)` without `store=`, resetting `_sessions` to
  a default-clock store. Not changed by this diff.
- One broad memory/database batch run timed out in fixture teardown while three
  heavy pytest processes were running in parallel; `test_memory_period_vector_leg.py`
  alone passes (31 passed). This is recorded as an environment/parallel-run
  gap, not a product failure.

## Reviewer follow-up audit notes

- Follow-up candidate `cdff8e24fd68a106ed9f2101a952ad047bd56c5f` addresses the
  reviewer's event-loop deadlock finding in the meme bridge-failure path and
  offloads the remaining read-only schema probes from async paths.
- No new gaps were introduced; the pre-existing unrelated failures listed
  above remain unchanged and were not touched by the follow-up.
- Shared shop/web files were not changed by the follow-up; merge notes are in
  `README.md` under "Reviewer follow-up".

## Visual / UI

- Pure backend/storage change; no user-facing labels, screens, keyboards or
  copy were changed. `visual_scope` UI acceptance is therefore not applicable.
