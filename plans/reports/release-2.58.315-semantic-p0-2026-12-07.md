# Release 2.58.315 — DIRECT-CHAT-SEMANTIC-P0-01 (speech/memory) on 2.58.314 production

- **Date:** 2026-12-07
- **Branch:** `release/2.58.315-semantic-p0`
- **Version:** `2.58.315`
- **Production base (rollback ref):** `be2754dc6b51c085a4433075911f1212b4416d9e` (2.58.314 commercial hotfix)
- **Approved speech candidate:** `6706119e8f05a5c31a16bf9fe2f389937e53acd6` (independent review: APPROVED for deployment)
- **Applied speech delta:** `34c1b03b4..6706119e` (DIRECT-CHAT-SPEECH-01 + DCS-F1/F2 + DIRECT-CHAT-SEMANTIC-P0-01)
- **Assembly commit (code + version bump):** `3e8173ace2f8860ccd3886c325021607ad3629b9`
- **Final evidence commit:** branch HEAD (this file)

## Scope

Production `be2754dc` + the approved speech delta only. The 2.58.314 assembly line
(`34c1b03b4`) is **not** merged: no moderation, obligations, cleanup, UX editor or
direct-reliability/delivery files are included. The diff from `be2754dc` contains
only the 37 speech-delta files plus the 5 convention version-pin files.

No schema or migration changes. No new mechanisms, flags, endpoints or limits.
Live Telegram/deploy acceptance was **not** performed.

## Version pins

`APP_VERSION = "2.58.315"` plus the convention pins:

- `config/settings.py`
- `plans/docs/param-registry-round1025.meta.md`
- `tests/test_q07_field_stats.py`
- `tools/ui_mod_acl_m4b2_status_e2e.py`
- `tools/ui_mod_acl_m4b3_status_e2e.py`

## Prompt registry

The merged registry (production factory texts + speech delta) recomputed set pin:
`FACTORY_SET_SHA256_12 = "11c71c2d9fdb"`. `seal_integrity()` is empty; both changed
factory blocks keep their approved seals (`direct.base.l1_planner` /
`47a75214b9ad`, `style.format.plain_html` / `fb84261930e2`).

The prompt-audit tree-count pin in `tests/test_evol018_prompt_audit.py` is corrected
from the stale production `377` to the measured `379` for this tree (production
itself measures 379; the 2.58.314 assembly measured 385). This is a test-pin
correction in a file already touched by the speech delta, not a behavior change.

## Tests (assembled tree)

- Speech/direct/egress/tool/prompt targeted set: **493 passed, 1 failed**
  - Known base failure only: `tests/test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit`
    (fails on production base as well; unrelated bot_replies cap test).
- Prompt pins/audit: **34 passed** (`test_p0_prompts_core`, `test_expression_isolation_followup`,
  `test_evol018_prompt_audit`, `test_q07_field_stats`).
- Commercial regression subset: **132 passed, 1 skipped** (`test_shop_web`,
  `test_shop_owner_free_privilege_01`, `test_shop_panel`).
- Additional known base failures (confirmed on the production/candidate base, not
  release regressions):
  - `tests/test_verbilizer_response_modes_round1023.py::TestTwoCallModes::test_summary_kill_switch_off_prev_narrator`
    plus 2 setup errors in `TestDeepResearchPromptConsistency::test_no_bullet_ban_in_deep_research`
    (giant parametrization ids);
  - `tests/test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
    (lore_worker.py consumer line pointer drift).
- `py_compile` on changed files: OK.
- `git diff --check`: OK.

## Rollback

Code-only rollback to `be2754dc6b51c085a4433075911f1212b4416d9e`; no data/schema
change to revert. Recompute nothing beyond the standing deploy procedure.
