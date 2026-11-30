# LP-11-B TOPIC-CONSOLIDATION — candidate evidence

Date: 2026-12-01
Branch: `feat/lp-11-b-topic-consolidation`
Base: `b08b84d966817eba00a5a8d7780e7f72c52a67c5` (production 2.58.281; LP-11-A delivered)
Candidate: this commit (`git rev-parse HEAD` on the branch). Not pushed, not deployed.

Plan: `plans/features/epic-living-personality/plan-sections-11-12.md` §3 LP-11-B.
Binding input: `plans/owner_inputs/2026-11-30-epic-living-personality-r06.md`.

## What is implemented

- New `services/memory_topic_jobs.py`: incremental, resumable topic labelling of
  existing `mca_episodes` through the LP-11-A registry (`upsert_topic` /
  `link_episode`) only.
  - Deterministic label identity: NFKC, whitespace collapse, punctuation trim,
    `LABEL_MAX_CHARS=120`, `casefold`, `ё→е`; stable `topic_key` =
    `t1-` + SHA1(normalized label).
  - Duplicate labels (case/ё/whitespace/punctuation) resolve to an existing
    topic by normalized name; merged topics resolve to the canonical row, so a
    previously merged label links to the canonical `topic_id`.
  - One episode may link to several topics; repeated labels in one answer are
    deduped; `mca_topic_links` uniqueness prevents duplicate link rows.
  - Technical batch backpressure: `BATCH_MAX_EPISODES=40` and
    `BATCH_MAX_CHARS=24000`; a single larger episode is sent whole (content is
    not truncated). One LLM call per batch; zero per-message calls; service
    role via existing `task_call_kwargs("mca.exploration")`.
  - Only episodes without any topic link are selected (`NOT EXISTS`), so a
    rerun is a no-op and a resumed run continues instead of re-labelling.
  - Durable `task_jobs`: kind `memory.topics.consolidate`, owner `lp11b`,
    coalesce key `memory.topics.consolidate:<chat_id>`, keyset watermark
    `(event_start_ts, episode_id)` + `batch_input_hash` in payload.
  - Provider failure/timeout/unreadable answer: batch not applied, `errors++`,
    `last_reason=model_unavailable`, cursor advances, remaining batches still
    run; job ends `paused` with `reason_code=topic_consolidation_partial` and a
    `result_ref` carrying counters/reason (honest partial, no false completed).
  - Coverage for affected months goes through
    `mca_exploration.merge_coverage` only (`preserve_extractor_version=True`;
    recorded `msgs_total` is never lowered).
  - In-memory 1 h retry backoff after a partial/unresolved run prevents a
    15-minute hot re-call loop; a restart does not hide work forever.
- `services/mca_gates.py`: emergency env-only switch
  `MCA_MEMORY_TOPIC_CONSOLIDATION_ENABLED` (factory ON per PET_PROJECT rule;
  OFF → tick exits before any SQL/LLM). No catalog/UI key in this slice.
- `services/memory_maintenance.py`: job `memory_topic_consolidation_tick`
  registered always in the existing maintenance scheduler
  (`max_instances=1`, `coalesce=True`, grace 60 s, interval 900 s), gate read on
  every tick. Not part of the dream package: dream worker is untouched.
- `services/mca_exploration.py`: additive optional
  `preserve_extractor_version=False` on `merge_coverage`; default preserves the
  previous byte-for-byte behavior for existing callers.
- `tests/test_p0_scheduler_loop.py`: scheduler job-grace contract gains the new
  maintenance job id.

No DB migration/schema-version change, no new pip dependency, no embeddings, no
second memory/search pipeline, no UI, no tool-canon change, no model-routing
change, no `web/app.js`/`tool_router`/`tool_schemas` touch.

## Changed files

```
 services/mca_exploration.py                    |  19 +-
 services/mca_gates.py                          |  20 +-
 services/memory_maintenance.py                 |  60 +
 services/memory_topic_jobs.py                  | 933 +
 tests/test_lp11b_memory_topic_consolidation.py | 721 +
 tests/test_p0_scheduler_loop.py                |   1 +
```

## Tests run (Windows, repo `.venv`)

```
python -m compileall -q services tests                  -> exit 0
git diff --check                                        -> exit 0

pytest tests/test_lp11b_memory_topic_consolidation.py -q
  -> 23 passed

pytest tests/test_lp11b_memory_topic_consolidation.py \
       tests/test_mca17_sleep_memory_workers_round1050.py \
       tests/test_lp11a_memory_topics.py \
       tests/test_memory_communities_maintenance.py \
       tests/test_mca10b_random_applications_block_b_round1041.py \
       tests/test_p0_scheduler_loop.py -q
  -> 113 passed

pytest tests/test_database.py tests/test_mca14_schema_additive_round1027.py \
       tests/test_t5150_startup_migrations_round1046.py \
       tests/test_memory_communities_migration.py \
       tests/test_memory_identity_migration.py tests/test_hot_migration.py -q
  -> 188 passed, 7 failed (all pre-existing on the base commit)
```

New-test coverage: normalization/key stability; fenced-JSON parsing; unknown
episode filtering; first-run create+link+coverage; duplicate-label merge into
existing topic; merged-topic canonical link; multi-topic episode; new episode
joins existing topic; rerun no-op; provider timeout partial with remaining
batches; interruption after links but before checkpoint resumes without
duplicates; retry backoff; unresolved-only backoff; coverage via spying on
`merge_coverage` + extractor-version preservation; `nodes(topic)` as prompt
hint only; text-less episode not sent; gate OFF zero SQL/LLM; scheduler
registration; event-loop responsiveness; structural no-embed/no-Telegram and
no-second-DDL guards; service-role assertion.

## Honest limits / unverified

- No live provider call and no production deployment: LLM behavior is exercised
  with a fixed fake LLM; label quality is subjective and not an acceptance gate
  (only identity/consistency/idempotency/failure semantics are gated).
- No UI/query-path work (LP-11-C owns `web/app.js`, `tool_router`,
  `tool_schemas`); LP-11-C can read the produced links through the LP-11-A API.
- Retry backoff is in-memory by design (no new DDL in this slice): after a
  process restart a partial chat may be retried once immediately.
- Topic labelling is not hooked into the dream post-package path by design;
  it runs in the maintenance scheduler so it cannot lengthen the sleep package.
- Pre-existing base failures (not caused by this diff; changed files do not
  touch the failing paths):
  - `test_memory_communities_migration.py` (4): obsolete pin
    `max(migration_steps)==48`; base is 51 after LP-11-A.
  - `test_memory_identity_migration.py` (3): fake LLM lacks `**kwargs` while
    base `summary_memory` passes `role=`.
  - separately, `tests/test_memory_maintenance.py` (12) has the same
    fake-LLM/`role` mismatch on the base code.

## Integration notes / risks

- `merge_coverage` is an additive optional parameter; existing callers were
  re-run (`test_mca10b...block_b`) and pass unchanged.
- New env switch is factory ON (ready feature at first deploy); explicit
  `=off` is an emergency rollback with zero tick work.
- The durable owner `lp11b` is re-queued by the maintenance tick when a
  `running` job heartbeat is stale (`mca_gates.job_stale_seconds`); generic
  watchdogs do not need a new registration.
