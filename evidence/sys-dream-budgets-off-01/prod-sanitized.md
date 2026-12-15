# Production read-only snapshot (sanitized)

Read-only queries run 2026-12-15 ~18:36–18:45 UTC against production PG
(`adminbot-postgres`) and SQLite `local_database.db` opened `mode=ro`.
No chat message text, secrets, credentials or personal data are included.
Chat IDs are masked labels.

## Effective budget master and owner settings

Global `bot_settings` (PG):
- `flags.budgets_enabled = false`
- `memory.dream_enabled = true`
- `flags.deep_sleep_enabled = false`
- `flags.persona_enabled = true`
- `flags.belief_decay_enabled = false`
- `limits.worker_daily_llm_calls_global = 200`
- `limits.worker_daily_llm_tokens_global = 500000`
- `limits.worker_daily_llm_calls_per_chat = 60`
- `limits.worker_daily_llm_tokens_per_chat = 300000`
- `limits.worker_priority_order = "nostalgia,lore,dream"`
- `limits.worker_budget_jitter_minutes = 5`
- `memory.dream_distillations_per_day = 60`
- `memory.dream_tokens_per_day = 300000`
- `memory.dream_max_clusters_per_run = 10`
- `memory.dream_max_chats_per_run = 10`
- `memory.deep_sleep_trigger = "after_sleep"`
- `memory.deep_sleep_hour = 7`
- `limits.deep_sleep_tokens_per_day = 50000`
- `limits.deep_sleep_max_paradigms_per_run = 10`
- `limits.deep_sleep_top_k = 100`
- `limits.image_daily_limit = 5`

Per-chat `chat_profiles` relevant overrides/gates:
- Chat A: `flags.budgets_enabled=false`, `gates.dream=false`.
- Chat B: `flags.budgets_enabled=false`, `flags.deep_sleep_enabled=true`,
  `limits.image_daily_limit=3`,
  `limits.worker_daily_llm_calls_per_chat=-1`,
  `limits.worker_daily_llm_tokens_per_chat=-1`;
  no `gates.dream` disable (inherits global ON).
- Chat C: `gates.dream=false`, no budget override → inherits global OFF.
- Chat D: `memory.dream_enabled=false`, `gates.dream=false`.
- Chat E: no matching relevant override (inherits global).
- Deployment env has `DREAM_ENABLED=true`, `DEEP_SLEEP_ENABLED=true`; persisted
  PG global layer (`memory.dream_enabled=true`,
  `flags.deep_sleep_enabled=false`) takes precedence per resolver, hence deep
  sleep is enabled only by Chat B's explicit per-chat override.

`worker_budget` rows exist for current day (global + chats), proving usage
accounting continues under master OFF; no production row reached a daily
limit at snapshot time.

## `memory_dream_log` counts (SQLite)

Snapshot 2026-12-15T18:44Z (grouped counts; production keeps ticking):
- `run/ok` — 1,561 (chat-scoped), 2026-09-06..2026-12-15
- `skipped/budget_skip` — **1,179**, all `cluster_id IS NULL`:
  - Chat C: 264
  - Chat A: 915
  - No rows from other chats; **0** rows with `cluster_id` / `source_ids`
    (i.e. no actual distillation budget skip)
- `distilled/ok` — 815 across chats (total log groups; Chat B 545)
- `skipped/cluster_deferred` — 301 (Chat B, D09 durable queue)
- `skipped/window_skip` — 281
- `skipped/unchanged` — 239
- `deep_run/ok` — 48 (Chat B, last 2026-12-15T00:11:26Z)
- `deep_skip/no_anchors` 16, `deep_skip/unchanged` 15,
  `deep_skip/insufficient_evidence` 3
- `deep_traits/done` — 56 (Chat B, last success 2026-11-15T06:15:25Z)
- `belief_review/kept` 31, `belief_review/disputed` 1

## Personality / self-facts (SQLite `graph_facts`)

`origin='bot_self_reply'`, `kind='fact'`:
- `confirmed`: 1,147, latest created 2026-10-26T06:05:15Z
- `tentative`: 1,045, latest created 2026-12-15T18:38:27Z

Production `persona_state.last_trait_status` snapshot was `no_self_facts`
(updated 2026-12-15T18:18:13Z), while new self facts were being written as
`tentative` (`SPEECH-P0-A2`, `memorize_self_reply`). The old traits reader used
`get_dream_candidates` default `status='confirmed'`, so after confirmed self
facts aged out of the 30-day window, deep sleep kept reporting
`no_self_facts` and personality development stalled.
