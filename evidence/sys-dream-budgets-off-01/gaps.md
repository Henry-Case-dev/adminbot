# Gaps / follow-ups (not done intentionally in this builder lane)

- No production deploy, version bump or settings change was performed (lane
  prohibits deploy/version/workflow/AGENTS/owner settings). Production still
  runs pre-fix code and will continue writing historical-style rows until the
  reviewed release is deployed.
- Historical production rows (`1179` `skipped/budget_skip` with
  `cluster_id IS NULL`) are preserved unchanged; diagnostics now reports them
  separately as `dream_legacy_gate_skips` rather than rewriting history.
- Live production deep sleep/personality advancement after deploy is not
  verified here (requires authorized delivery); deterministic/in-memory
  populated tests cover the repaired chain.
- Deep-sleep cooldown/error backoff, deep-packet prompt excerpt char bound
  (`_DEEP_SLEEP_SUMMARY_MAX_CHARS` now separate from full source_ids),
  `limits.deep_sleep_top_k` (used for prompt query/read excerpt while OFF
  source_ids/facts are not truncated), and memory-maintenance cooperative
  batch/deadline bounds were intentionally preserved as schedule/resource or
  prompt/context protections; if owner wants any of those disabled under
  budgets OFF, that needs a separate scoped decision.
- Follow-up UI rendered evidence is a local Chromium DOM probe of actual
  `web/app.js` methods/labels; full admin page auth/API fixture rendering and
  independent non-author visual review remain for Reviewer.
- Existing unrelated test-suite debt (fake LLM `role` kwarg signature,
  catalog/JS count pins, `shop_moderation_intent.py` syntax in untouched tree,
  random-provider test) was observed at base and not modified in this lane.
