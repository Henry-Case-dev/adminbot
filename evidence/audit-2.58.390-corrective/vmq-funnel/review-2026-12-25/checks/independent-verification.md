# Independent verification — AUDIT-390-VMQ-FUNNEL (2026-12-25)

Non-authoring check of candidate `7bc2487c4e1019acb0673bf35f2714f282ed830c`
(product/tests `bf6dcc52951222045422a5db3bff5f913d9e0f93` on owner input
`057b52afe`; base `69676d2b273f499c3a795a53ac79a9998b2e0b68`).

## 1. Scope / identity — PASS

- Worktree HEAD `7bc2487c4e1019acb0673bf35f2714f282ed830c`; base `69676d2b`
  is an ancestor; `bf6dcc52^ = 057b52afe`; HEAD adds only the 4 evidence files.
- Base..HEAD changes only owner input, `services/mca_exploration.py`,
  `services/status_service.py`, `tests/test_vmq_s03_run_funnel.py`, and
  `evidence/audit-2.58.390-corrective/vmq-funnel/*`.
- No schema/DDL/migration change: `services/database.py` diff is 0 lines,
  schema remains v68 (`random_funnel_v68`); no CREATE/ALTER/DROP added.
- Protected paths (owner prompts/Personality/Style/Expression/config/tariffs/
  PERMsoc/AGENTS.md/requirements-map) untouched.
- Working tree clean (`git status --porcelain --untracked-files=all` empty);
  `git diff --check` and `py_compile` on changed files + probe: OK.
- Bundle `changed_files/` and `evidence-vmq-funnel/` match worktree candidate;
  `owner-audit.md` matches owner input commit.

## 2. Code / behavior — PASS

Traced from production handlers (`emit_influence` → `mca_events.flush_events` →
`record_funnel_event` / `random_funnel_snapshot` → `StatusService`).

- **Cross-chat identity conflict**: existing row found by global `run_key`;
  `chat_id` mismatch returns `False` before any UPDATE/write, logs warning,
  creates no row for incoming chat; event detail remains in `mca_events` under
  incoming chat. Independent probe reproduced pre-fix row mutation and
  post-fix immutability; also verified guard still holds after event prune
  while first row was already inconsistent. Global `operation_id` uniqueness
  rationale is grounded by UUID draw/job/correlation ids and chat-prefixed
  fallbacks; time-only fallback ids are a residual collision source, now
  handled safely as a conflict rather than merge.
- **Conversion denominator**: `accepted_persisted` and
  `persisted_without_accepted` SQL use the same row set as `accepted`;
  numerator ⊆ denominator, no clamping, rates remain in [0,1]. Raw
  `counts.persisted_or_published` remains truthful. Pre-fix probe showed 2/1
  = 2.0 (200%); post-fix 1/1 = 1.0, accepted 1/2 = 0.5.
- **Inconsistent accounting**: `inconsistent.persisted_without_accepted`
  counts `accepted=0 AND persisted=1`, additive in base/restricted/no_data
  and StatusService disabled/unavailable shapes. Late accepted event
  reconciles the same run to consistent on next snapshot. Duplicates and
  reverse order keep one run, monotonic flags, bounded rates, honest
  `event_count`.
- **Retention**: `prune_events` removes event detail while durable funnel
  rows preserve counts, conversion and inconsistent count; replay flagged
  `events_expired_after_retention`.
- **Scope/window**: chat/global/restricted and unknown-chat/no-data behave as
  before; window filters by `last_ts`; no cross-chat leak. Edge probe checked
  window boundary with an old run (excluded at 30d, included at 365d).

## 3. Tests / probes run

Commands used `ADMINBOT_SKIP_DOTENV=1 PYTHONDONTWRITEBYTECODE=1
/scratch/r05-venv312/bin/python -m pytest -q -p no:cacheprovider ...`.

- `tests/test_vmq_s03_run_funnel.py` → **12 passed**.
- Focused 11-file batch (README list) → **185 passed, 1 failed**
  (`test_mca10a_random_source_block_d_round1037.py::test_build_snapshot_contains_random_block`).
- Status/QRNG 4-file batch → **50 passed**.
- Baseline check of that single test on base worktree (`69676d2b`, read-only
  no cache) → **1 failed, identical**:
  `TypeError: test_build_snapshot_contains_random_block.<locals>._no_health()
  got an unexpected keyword argument 'purpose'` at `services/status_service.py:1833`.
  Pre-existing baseline failure, unrelated to this change.
- Evidence probe run independently to `/tmp/opencode/audit390vmq/probe-verify.json`
  matches `probe-postfix.json` except run timestamps; same probe against base
  code (`probe-prefix-verify.json`) matches `probe-prefix.json` except
  timestamps. README pre/post claims confirmed (including conflict row
  mutation pre-fix and 200% pre-fix).
- New tests exercise real production handlers and temporary SQLite; no
  fixtures replace the mechanism. Existing test diff is additive only (one
  added disabled-shape assertion + 5 new tests); no assertions weakened or
  deleted.

## 4. Edge findings / honest limits

- No live production/Telegram/LLM/QRNG or real events; synthetic events
  through production handlers/SQLite only.
- Cross-chat conflict is preserved in `mca_events` + warning log but has no
  separate durable conflict counter; after event retention prune only log
  history remains. This satisfies the owner requirement that the first chat
  row not be changed and no phantom run is created; durable conflict counting
  would need schema work and is a residual observability limitation.
- `inconsistent.persisted_without_accepted` covers the audited conversion
  contradiction. Other contradictions (e.g. persisted+not_persisted) are not
  separately counted; stage flags remain monotonic OR-ed per existing S-03
  semantics, so a later explicit `false` never retracts an earlier `true`
  stage (e.g. accepted then persisted with decision=false stays accepted).
- Schema permits legacy `chat_id NULL` rows; normal handler never creates
  them. An edge probe confirms a NULL-chat row is adopted by the first
  incoming chat (no first-chat identity to protect).
- Outer degraded funnel sub-shapes in `random_source_snapshot`
  (lightweight deferred / outer exception) omit `counts`/`inconsistent` as
  before; the changed `random_funnel_snapshot` disabled/unavailable shapes
  include `inconsistent`.
