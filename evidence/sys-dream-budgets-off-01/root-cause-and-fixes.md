# Root causes, fixes and preserved contracts

## Follow-up (Reviewer NEEDS_FIXES) — candidate `9c8c3b0cef549394ef7dd810a56a2fd282f51055`

- `parse_bridge_answer` and `parse_distill_answer` no longer drop valid items
  with hidden `[:8]` / `[:4]` caps: `max_items` defaults to `None` (all valid
  items), and worker write caps apply only when effective budgets ON via
  `limits.deep_sleep_max_paradigms_per_run` / `_DREAM_MAX_BELIEFS=2`.
- Cluster source_ids/audit no longer truncate at `_DREAM_MAX_USER_FACTS=25`;
  prompt excerpt remains compact only when budgets ON, while OFF renders all
  cluster facts and maps evidence to full chronological ids. `_cluster_source_ids`
  is full chronological set for exactly-once/audit. Deep packet `source_ids` no
  longer sliced at 50; under budgets OFF fact/belief queries have no artificial
  limit.
- `_cap_candidate_chats_by_budget` applies `max_chats_per_run` only to chats
  with effective budgets ON in ordinary dream and deep candidates; deep
  auto-single-success cap and manual cascade cap likewise apply only to ON
  chats (OFF chats continue; ON chats still capped). Existing scope for lore,
  nostalgia, dream-history enrichment, initiative memory and CLI consolidate is
  per chat.
- CLI `consolidate()` resolves effective chat budget: OFF chat ignores
  `max_paradigms`/`deep_sleep_top_k` read cap (uses explicit `limit`); ON chat
  preserves both configurable caps.
- `load_self_facts()` legacy fallback tries `get_dream_candidates(statuses=...)`,
  then direct read-only query over `db.db` for confirmed+tentative
  `bot_self_reply` facts, then old confirmed-only call.
- Removed hidden `measurements[:20]` cap in persona observation hook.
- Tests expanded for >8 (12) paradigms, >4 beliefs, 30-fact cluster with
  evidence [1,30], >50 deep-packet source_ids, CLI consolidate per-chat ON/OFF,
  ordinary/deep/manual multi-chat global ON + chat OFF, and legacy fallback
  confirmed+tentative.

## Confirmed causes on production code/data

1. **914+ “budget skips” were mislabeled feature-gate skips, not budget
   enforcement.** On production master `flags.budgets_enabled=false` globally
   (and chat overrides false on two chats). The 1,179 `skipped/budget_skip`
   rows at snapshot were all written by `_process_chat` when
   `gates_enabled(chat, "dream", fallback=enabled)` returned false: both
   affected chats have explicit `gates.dream=false`. The gate check ran *after*
   logging `run/ok`, and its skip was recorded as `status='budget_skip'` with
   `cluster_id=NULL`. There were no real distillation budget skips.
2. **Ordinary dream daily limits still enforced under budgets OFF.**
   `memory.dream_distillations_per_day` / `memory.dream_tokens_per_day`,
   near-limit early stop, `memory.dream_max_clusters_per_run`, and
   `memory.dream_max_chats_per_run` were applied regardless of
   `flags.budgets_enabled`; `_budget_reason_for` also emitted a false
   `budget_override` for manual runs.
3. **Deep sleep daily/token/per-run limits still enforced under budgets OFF.**
   `limits.deep_sleep_tokens_per_day`, `mca_gates._resource_gate`
   (per-chat/global daily attempt caps), legacy `count_deep_attempts >= 1`,
   `limits.deep_sleep_max_paradigms_per_run`, manual cascade cap and the
   auto “break after first successful chat” stopped work under budgets OFF.
   `limits.deep_sleep_tokens_per_day=50000`, per-chat attempts=1 and
   max paradigms=10 are present on production. Cooldown/overlap lock remains.
4. **Per-chat budget OFF did not disable global-scope worker enforcement.**
   Background callers (`dream_worker`, lore, nostalgia, dream-history
   enrichment, initiative memory) called `consume(scope="global")` and
   `global_degradation_allows()` without chat context, so global layer/master
   could still apply to a chat whose explicit override was OFF.
5. **Deep sleep could not advance personality with real self-facts.**
   Since `SPEECH-P0-A2`, `bot_self_reply` facts are stored `status='tentative'`.
   `_run_persona_traits_once` and `web/api/routes.py::_persona_traits_meta`
   queried `get_dream_candidates` with default `status='confirmed'`; after
   confirmed self facts aged out of the 30-day window
   (`PERSONA_SELF_LOOKBACK_DAYS=30`), traits skipped with `no_self_facts`
   (last trait success 2026-11-15; production self facts: 1,147 confirmed max
   2026-10-26 vs 1,045 tentative max 2026-12-15). Deep sleep itself still ran
   daily for Chat B (48 `deep_run`, last 2026-12-15 00:11Z) because owner
   per-chat `flags.deep_sleep_enabled=true` is respected while global remains
   false.
6. **Diagnostic counters mixed origins.** `memory_diagnostics._skip_counts`
   did not distinguish real budget skips, gate skips, and historical
   gate-skips mislabeled as `budget_skip`; UI mappings had no `gate_disabled`
   label.

## Fixes (candidate `126dddd5b2bade421e29818e5f78a1594034885c`)

- `services/worker_budget.py`
  - Shared `_upsert_usage` + new `record_consumption()` (recording without
    enforcement).
  - `consume(..., chat_id=None)` resolves the master for explicit chat context
    (so chat override OFF disables global enforcement for that chat call).
  - `global_degradation_allows(..., chat_id=None)` uses the same effective chat
    scope.
- `services/dream_worker.py`
  - `_dream_budget_ok` / `_deep_budget_ok`: effective budgets OFF bypasses
    degradation/limits and records usage through `record_consumption`.
  - Ordinary dream: gate check moved before selection/run logging; automatic
    gate skip is written as `skipped/gate_disabled` (manual remains
    `gate_override`); daily distillation/token budgets, near-limit,
    `max_clusters_per_run` slicing and `max_chats_per_run` candidate cap are
    inactive under budgets OFF.
  - Deep sleep: `resource_limit` is ignored under budgets OFF; legacy daily
    `count_deep_attempts` check skipped; `max_paradigms` slice disabled; auto
    single-success break and manual cascade cap disabled when global budgets
    OFF; `max_chats_per_run` candidate cap removed under global OFF.
  - Cooldown (`memory.deep_sleep_min_interval_hours`), error backoff,
    singleflight locks, schedule/trigger/hour, `flags.deep_sleep_enabled`,
    `flags.persona_enabled`, RAG availability and owner chat overrides remain.
  - `load_self_facts()` + `get_self_reply_facts` read both `confirmed` and
    `tentative` live `bot_self_reply` facts for traits; web persona meta uses
    the same loader.
- `services/database.py`: optional `statuses` on `get_dream_candidates`
  (default `confirmed` unchanged for other paths); `get_self_reply_facts`;
  `get_dream_candidate_chats(max_chats=None)` no-limit path.
- `services/mca_gates.py`: `_resource_gate` and bootstrap daily cap respect
  effective chat budgets OFF; cooldown/backoff/queue gates unchanged.
- `services/mca_dream_history.py`: `enrich_history` no default env round cap
  when budgets OFF (explicit `max_rounds` still honored), records usage;
  degradation check scoped to chat.
- `services/lore_worker.py`, `services/nostalgia_worker.py`,
  `services/memory_maintenance.py`, `services/initiative_observer.py`:
  chat-aware budget OFF bypass in worker-budget paths with usage recording.
- `services/memory_diagnostics.py`: origin split
  `dream_budget_skipped` (real `budget_skip` with cluster/source),
  `dream_gate_disabled_skips`, `dream_legacy_gate_skips` (historical
  `budget_skip` with `cluster_id IS NULL`).
- `services/mca_dream_evidence.py`, `web/app.js`: `gate_disabled` maps to
  canonical `disabled` and readable UI labels; existing `budget_skip` mapping
  preserved.
- `web/api/routes.py`: tentative-aware self-facts count.

## Explicitly preserved

- Real platform/model/context/security/resource protections: singleflight
  locks, schedule/quiet checks, cooldown/error backoff, dedup/exactly-once,
  transaction/ACL/identity, DB failure fail-open, per-call retry bounds.
- Existing explicit feature/owner gates: `gates.dream`, `memory.dream_enabled`,
  `flags.deep_sleep_enabled` (per-chat override honored), `flags.persona_enabled`,
  `flags.belief_decay_enabled`, `memory.deep_sleep_trigger/hour`.
- Budgets ON behavior (all caps/degradation/override semantics) remains
  intact and covered by ON-control tests.
