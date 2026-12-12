# Temporary personality expiry boundedness — evidence (r5)

- Task: `SHOP-EXEC-PERSONALITY-TASK-01`
- Base candidate: `ede7f9eefb820def8a324e163dd61331a89c4d4f` / tree
  `941150035129328e85696df5802720c0139a755e`
- Fix candidate: the commit containing this file (also recorded in
  `plans/workflow.db` as `candidate_commit`/`candidate_tree`)
- Scope: `services/shop_personality_session.py`,
  `tests/test_shop_personality_task_effects.py`. No prompts, price/ACL,
  scheduler, R5 semantic-event trigger, handler, web, queue, Telegram/Stars,
  deploy or production changes.

## Defect and invariant

A purchased temporary personality must always be a bounded window. The
previous reader validated only that `expires_at` existed and converted with
`float()`; `now >= float('nan')` and `now >= float('inf')` are both `False`,
so a crafted/incorrect overlay with `NaN` or `+Infinity` expiry stayed active
forever on every read (no maintenance required to observe it). The writer had
the same hole: `float('nan') <= 0` and `float('inf') <= 0` are `False`, so
`build_override` accepted them.

Intended invariant: an overlay is active only when
`0 < expires_at < Infinity` and `now < expires_at`; `now == expires_at` is the
first expired instant and restores the base Core; missing, zero/negative,
unparseable and non-finite expiries are invalid state, never an eternal
session. Reader (`active_personality`) and writer (`build_override`) now share
one predicate (`_finite_expiry`). `lineage_of` no longer emits a non-finite
`expires_at` into the prompt manifest (falls back to `0.0`, which is only
reachable for documents the reader already rejected).

## Behaviour preserved

- Still one chat-scoped `shop.personality` key inside the existing
  `chat_params.overrides` document; no second store or writer
  (`ChatParamsPersonalityStore` untouched).
- Reader is still expiry-authoritative at read time; no timer added.
- The prompt composer still trusts `active_personality` and keeps the existing
  temporary-Core lineage path; no prompt/composer edits.
- `PersonalityEffect` still passes an activation-anchored finite timestamp from
  `_expiry`; the writer now also rejects a bad direct caller.

## Tests

New/extended in `tests/test_shop_personality_task_effects.py`:

- `NaN`, `+Infinity`, `-Infinity` and their string forms; `""`, whitespace,
  list, dict, arbitrary object → inactive and rejected by `build_override`.
- missing expiry and zero/negative (int and float) → inactive/rejected.
- equality boundary: `now = expires_at - 0.001` active,
  `now = expires_at` and `now = expires_at + 1` restored.
- valid active case returns the document unchanged.
- composer integration: with the module clock at `expires_at - 1` the real
  `resolve_core_ref` returns `source="temporary"`; at exactly `expires_at` it
  returns the base Core and the purchased text is absent.

Commands/results on the fix candidate:

```text
tests/test_shop_personality_task_effects.py                        57 passed
17 shop/directive/grant/runtime suites (action_control_api,
action_grants, action_runtime_*, managed_directives, shop_core,
shop_durable, shop_enablement, shop_image_effect,
shop_personality_task_effects, shop_ui_backend, shop_union_grants,
shop_web)                                                         519 passed
prompt/core subset (soul1_* 8 files)                        67 passed, 3 failed
compileall services/shop_personality_session.py
  tests/test_shop_personality_task_effects.py                      OK
```

The 3 prompt/core failures are pre-existing on the exact base (verified by
stashing the fix and re-running the same node IDs):
`test_soul1_composer_parity_off.py::test_p1_l2_writer_detailed_matches_recorded_dump`,
`::test_off_path_is_default_and_does_not_consult_composer`,
`test_soul1_machine_profile_no_core.py::test_direct_l1_planner_stage_has_no_core_and_no_extra_calls`.
The parity-off dump mismatch is a prompt-dump drift (missing
`Метки времени сообщений в контексте — UTC.` line) in unrelated recorded
payloads, not caused by this change and not in this fix's scope.

## Not claimed

- No rendered/user acceptance: the registered `visual_scope` (Writer reply
  with temporary Core and base restore after expiry) is not established by
  this code-only correction.
- No live Telegram/Stars/LLM/deploy/production action.
