# Release 2.58.326 — final assembly: moderation interaction live corrective

Compact assembly evidence. Continues the existing release context
(`release-2.58.325-moderation-semantic-2026-12-07.md`, preserved unchanged) and
does not rewrite older evidence/history.

## Identity / ancestry

- **Deployed base:** `2.58.325` / `96897125fe20f178d8ed7d3221353cac6ec449a9`,
  tree `78ca99196db1aed5c7283a491fe76b8eb52d4bce`.
- **Approved candidate:** `60a99b333b440cc0fae9533cf324f35a27f958ca`,
  tree `9d721deac25768bb9c624918a2054956dfa5bec1` (independently
  APPROVED_FOR_INTEGRATION, `moderation-interaction-live-01-r2-2026-12-08.md`).
- **Assembly merge:** `da371ce75ab213a47ef3e47efba204dae21d4e5a`,
  tree `9d721deac25768bb9c624918a2054956dfa5bec1`
  (parents `96897125`, `60a99b33`; candidate is a linear descendant of the
  deployed base, so the merge is content-identical and ancestry is preserved).
- **Version-pin commit:** `aa8514acc7ebd1e85713b4ba67897cf3d688431f`,
  tree `c4a3e7fa0cb9b7f866ebf466a96691b6b45addc5` (parent `da371ce7`).
- **Final tip:** this evidence commit (exact post-evidence SHA is recorded by
  the Orchestrator in `workflow_tasks.finish`; no self-hash written here).
- **Branch / worktree:** `release/2.58.326-moderation-live` in
  `…/worktrees/c742e4de9e92c489/MODERATION-INTERACTION-CORE-01-8338b4e2b09c-37a74a39`.
- **Version:** `2.58.326` (5 standard pin files / 9 pin lines).
- **Merge conflicts:** none. Candidate tree is byte-identical to the approved
  candidate (`git diff --quiet HEAD 60a99b33` == 0).

## Feature contracts assembled

- **Model-owned intake relation:** L1 `service_params.relation` ∈ {`new`,
  `continue`, `edit`}; the model decides the relation from meaning/context, the
  server applies it to the durable intake (same order for `continue`/`edit`,
  independent order for `new`, old verified target preserved on edit). Live
  label `l1-planner-intake-relation`, seal `6b081e4303a2`.
- **Non-blocking panel draft store:** writes via `asyncio.to_thread`; reads use
  a dedicated WAL read connection, so routing/peek never waits on a blocked
  `BEGIN IMMEDIATE`; residual `busy` is typed (`_is_store_busy`) → concrete
  retry, and a durable intake session is reattached after a create/save
  failure or restart (`latest_open_session`, same session row — no second
  registry).
- **Duration UI:** whole-day durations render `N сут` (not `N ч (сут.)`);
  clarification without an exact tariff offers real server-priced term buttons
  through the existing `intake_edit_duration` path (reprice keeps action,
  target, goal).
- **Preserved prior contracts:** SC16 moderation `service_params`, SC17
  references/`topic_ranking`/exact counts/coverage; commerce owner-free
  price-only / fixed-free-inherit; identity generation CAS; approved vote
  composition. SC18 (the deployed 2.58.325 L1 bytes `2b0537682e71`) is kept as
  the exact rollback step.

## Seals / audit / version (measured on the final tree)

- L1 `direct.base.l1_planner` = `l1-planner-intake-relation`, sha12
  `6b081e4303a2`; `SC18` sha12 `2b0537682e71`; L2 sha12 `998c53543505`;
  `FACTORY_SET_SHA256_12` = `e0cf321d063b` (calc == const);
  `seal_integrity() == {}`.
- Prompt audit: **389 files / 92 candidates / 90 code_source / 2 allowlist /
  0 outside**.
- No prompt bytes changed beyond the approved candidate diff.

## Schema / migration truth

- The additive `tg_chat_membership.generation INTEGER NOT NULL DEFAULT 0`
  **already exists from the deployed 2.58.325**; `PRAGMA user_version` stays
  **63**. `2.58.326` adds **no new migration / DDL** beyond that already-deployed
  additive column (and therefore is not "DDL 0" in the historical-speech sense
  either — it inherits the deployed additive column unchanged).
- Verified final: fresh DB `user_version 63`, `generation` column present.

## Rollback

Roll back to exact `96897125` only after **CLEAN STOP / quiesce of all
writers**; mixed old/new generation writers are unsafe (the old writer does not
increment `generation`). The `generation` column and its data are preserved.

## Combined tests (final tree)

- New live file `tests/test_moderation_interaction_live_01.py`: **16 passed**.
- Batch A (live + panel/intake/duration/prepay/natural/cancel/preview): **355
  passed, 1 failed** (see finding below).
- Batch B (owner-free, identity CAS, vote availability/composition/policy/
  store/lifecycle/notify/effects, participation, identity→vote seam): **387
  passed**.
- Batch C (direct/ledger + prompt/seal/audit/version + changed speech tests,
  incl. seal ladder and `test_q07`): **424 passed**.
- Static: `py_compile` OK; node `SHOP-CHAT-CONFIG-WEB-OK`; no conflict markers.

### Known baseline (pre-existing, not introduced)

Verified on the exact base by the independent review:
`test_asap2_clar_contract.py::test_24_truncated_window_and_branch_are_honest`,
`test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`,
`test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
→ **3 failed / 48 passed**; not fixed here (unrelated debt).

### Disclosed finding (not a known baseline)

`tests/test_shop_editable_preview_2026_12_04.py::test_personality_vote_card_uses_selected_term_and_offers_edit`
now fails: it asserts `"7 дн"`/`"7 ч"` while the approved day-label change
renders `"Срок роли: 7 сут."`. This file was **not** in the independent review's
GREEN selection. It is a stale test oracle relative to the approved behaviour;
the immutable candidate was not modified. Resolution: the independent Reviewer
approved the product artifact `21d2005b` for controlled delivery and required
this test-only correction; the assertion is now updated to `7 сут` (with a
negative `7 ч (сут.)` check). See the addendum below. No product bytes change.

## Pending (not claimed here)

No production / SSH / deploy / restart / Telegram / Stars / image / price
changes were performed. Remaining acceptance: real Telegram + Playwright +
independent Browser Use for the changed duration/new-goal/edit UI, plus the
whole moderation interaction matrix, after independent exact-candidate review.
Assembly is not delivery authorization.

## Reviewer stale-oracle correction (test-only, 2026-12-08)

The independent Reviewer APPROVED the product artifact `21d2005b` for controlled
delivery and required only this stale-oracle correction. This commit is
**test/doc-only**: it changes `tests/test_shop_editable_preview_2026_12_04.py`
(the assertion now requires `7 сут` and rejects the stale `7 ч (сут.)` label) and
this report. Product, database, prompts, version and pins are byte-identical to
`21d2005b`; `git diff 21d2005b --stat` shows only these two files.

Re-run after correction:

- `tests/test_shop_editable_preview_2026_12_04.py`: **10 passed** (was 9 + 1).
- `tests/test_moderation_interaction_live_01.py`: **16 passed**.
- focused panel/intake/duration/direct: **196 passed**.
- prompt/audit/version unchanged: `test_evol018_prompt_audit`,
  `test_p0_prompts_core`, `test_q07_field_stats`, `test_prompt_migrations` pass.
- `py_compile` OK; `git diff --check` clean for the touched files.

The known baseline remains the same 3 pre-existing failures above. The exact new
SHA is this test/doc-only commit (not self-hashed, per convention). No
DONE/approval claim; controlled delivery with quiesced writers and live
acceptance remain separate steps.
