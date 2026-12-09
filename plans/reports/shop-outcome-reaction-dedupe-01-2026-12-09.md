# SHOP-OUTCOME-REACTION-DEDUPE-01 — evidence (candidate)

- Source: `plans/owner_inputs/2026-12-09-shop-reaction-dedupe.md`
- Deployed base: `623df7990` (`release/2.58.339-corrective`)
- Branch: `fix/shop-outcome-reaction-dedupe-01`
- Code commits: `1031c2ba24a175a6c40ba77f32ca479dd7ee27d9`,
  `3436f20477bc00154c2395dc84f1c819fcc8f317`
- Worktree used: `WorkspaceData/worktrees/SHOP-OUTCOME-REACTION-DEDUPE-01`
  (removed after evidence capture; branch retains the commits)
- No deploy; no Personality Core; no prompt edits; no new limits, cooldowns,
  anti-repeat systems or similarity filters.

## Defect and cause

2.58.339 generated three independent user-facing reaction sources: the panel
and `/shop buy` purchase handlers (`OUTCOME_PURCHASED`) and the worker's
preliminary `OUTCOME_STARTED` at the internal `EXECUTING` transition. For a
moderation order with an immediate vote these are one user-facing stage, so the
bot sent two near-identical comments.

## Fix

- The `EXECUTING` transition no longer emits a user-facing line for any
  product: it is an internal lifecycle event in the same immediate checkout
  step as the deterministic confirmation.
- Vote products (`requires_vote`) suppress the purchase-stage reaction; their
  single line is emitted only after the native poll is actually published.
  The publication callback reuses the existing `shop.outcome.reaction`
  contour and the existing worker notifier (background task, no extra model
  stage). A failed publication announces nothing; the mandatory error/refund
  text is unchanged.
- Non-vote products keep their single purchase-stage line; later real stages
  (`completed`, `refund_attention`) still emit their own line.
- Duplicate publisher/restart paths return before the callback, so one
  successful launch produces at most one generation.

## Structured facts

`OutcomeFacts` now distinguishes the specific action (`Кик`, `Мут`, `Бан`,
`Удаление…`), the action's own duration, the voting timer, the execution
status, the confirmed amount/free result, the target and the initiator. A
one-time exclusion has no effect duration: the vote timer is not passed as
`duration_label`. An indefinite ban is labelled `Бан`, not `Временный бан`.
The numeric guard treats digits glued to a preceding word (`У5005`,
`User123`) as a name, not as a standalone numeric claim, so a target label
cannot silently drop a valid reaction.

## Tests (candidate `3436f2047`)

New regression file: `tests/test_shop_outcome_reaction_dedupe.py` — 13/13
passed. Node IDs:

```
tests/test_shop_outcome_reaction_dedupe.py::test_one_time_exclusion_does_not_use_vote_time_as_effect_duration
tests/test_shop_outcome_reaction_dedupe.py::test_temporary_mute_keeps_action_duration_and_vote_time_separate
tests/test_shop_outcome_reaction_dedupe.py::test_indefinite_ban_is_not_labelled_temporary
tests/test_shop_outcome_reaction_dedupe.py::test_target_label_with_digits_is_not_a_numeric_claim
tests/test_shop_outcome_reaction_dedupe.py::test_vote_time_numbers_are_trusted_but_not_a_money_claim
tests/test_shop_outcome_reaction_dedupe.py::test_vote_purchase_generates_no_separate_reaction
tests/test_shop_outcome_reaction_dedupe.py::test_non_vote_purchase_still_generates_one_reaction
tests/test_shop_outcome_reaction_dedupe.py::test_free_moderation_launch_emits_one_reaction_on_publication
tests/test_shop_outcome_reaction_dedupe.py::test_paid_moderation_launch_emits_one_reaction
tests/test_shop_outcome_reaction_dedupe.py::test_failed_poll_publication_does_not_announce_launch
tests/test_shop_outcome_reaction_dedupe.py::test_rejected_vote_keeps_exactly_one_launch_reaction
tests/test_shop_outcome_reaction_dedupe.py::test_repeated_delivery_and_restart_do_not_regenerate_launch
tests/test_shop_outcome_reaction_dedupe.py::test_parallel_orders_each_emit_their_own_launch_reaction
```

Focused suites:

```
python -m pytest tests/test_shop_outcome_reaction.py \
  tests/test_shop_outcome_reaction_dedupe.py \
  tests/test_shop_vote_lifecycle.py tests/test_shop_vote_effects.py \
  tests/test_shop_vote_result_delivery.py \
  tests/test_shop_vote_native_notification.py \
  tests/test_moderation_production_fix.py \
  tests/test_vote_simulation_acceptance.py -q
293 passed
```

Broad affected regression:

```
python -m pytest tests -k "shop or moderation or vote_simulation" -q
1658 passed, 25230 deselected
```

The simulation cases cover free/paid moderation, successful publication,
publication failure, one-time exclusion, temporary mute, rejected vote +
refund, repeated delivery, restart recovery and two parallel independent
orders. Each successful launch asserts exactly one `shop.outcome.reaction`
generation, one sent message, and the facts handed to the model.

## Real-model semantic run

- Run ID: `vtsim-20261209T085616Z-shop-reaction-dedupe-semantic-b465e1`
- Mode: semantic (real model for the `shop.outcome.reaction` stage; the
  moderation/vote pipeline is the deterministic simulator)
- Model: `deepseek/deepseek-v4.1-flash`
- Candidate recorded in `run.json`: `3436f20477bc00154c2395dc84f1c819fcc8f317`
- Viewer link (local only; serve from the viewer branch):
  `http://127.0.0.1:8760/runs/vtsim-20261209T085616Z-shop-reaction-dedupe-semantic-b465e1/`
- Serve command (viewer worktree used for verification):
  `python -m tools.virtual_sim_viewer serve`
- Viewer verification: HTTP 200, content contains the run scenario; the run
  is listed as `Пройдено`, checks `6/6`.
- Actual model reply: `О, голосование за кик Лёхи запущено! 10 минут на решение. Кто за?`
- Facts passed to the model: action `Кик`, `one_time: true`, no
  `duration_label`, `vote_time_label: "10 мин"`, `status: "Идёт голосование"`,
  `amount_label: "Бесплатно"`, target `Лёха`, initiator `покупатель`.
- Actual counts: 1 model generation, 1 sent message.
- The real speech composer layers were used (`composer_used_real_layers: true`).

Three exploratory attempts are retained under the same evidence root for
honesty: one failed on a reused temporary DB, two were rejected by the numeric
guard because the synthetic target label `У5005` was repeated. The guard was
then corrected and is covered by
`test_target_label_with_digits_is_not_a_numeric_claim`; the successful run
above uses representative participant data.

## Gaps / handoff

- Not deployed; no production acceptance claimed.
- The full L1/Writer semantic chat flow was not re-run (the notification
  simplification and the full semantic lane are separate owner inputs). This
  run intentionally isolates the changed reaction stage with a real model.
- The viewer is a local read-only process; the run artifact is durable, but the
  link is live only while `tools.virtual_sim_viewer serve` is running.
- The target label in production is a display name; if it contains digits the
  guard now treats the digit run as part of the name. A standalone invented
  amount is still rejected.

## Retained evidence

- `~/.config/opencode/WorkspaceData/evidence/virtual-telegram-sim/vtsim-20261209T085616Z-shop-reaction-dedupe-semantic-b465e1/`
  (`run.json`, `events.jsonl`, `summary.json`, `final_state.json`,
  `timeline.md`)
- Earlier exploratory runs in the same evidence root (kept, not hidden)
- This report

Disposable worktree, viewer worktree, temporary SQLite DB, runner script and
extracted log module are removed after verification; the branch, commits and
durable run evidence are retained.
