# Temporary personality cancel/clear atomicity — evidence (r6)

- Task: `SHOP-EXEC-PERSONALITY-TASK-01`
- Base candidate: `0f9aba4bec584224274087e8d63a58e2cd6bea27` / tree
  `a951c3469d57f9e95cd0c45e2e666c25ae18db4a`
- Fix candidate: the commit containing this file (also recorded in
  `plans/workflow.db` as `candidate_commit`/`candidate_tree`)
- Scope: `services/shop_personality_effect.py`,
  `tests/test_shop_personality_task_effects.py`. No prompts, price/ACL,
  scheduler, directive engine, handler, web, queue, Telegram/Stars, deploy or
  production changes.

## Defects and invariants

**F1 — cancellation could report success over a still-live paid Core.**
`PersonalityEffect.cancel` cancelled the durable directive first and then
called `overrides.clear()` without checking its result. Readers
(`prompt_composer.resolve_core_ref` via `active_personality`) apply the
overlay while it is unexpired and do not consult directive state. A refused
single-writer removal therefore produced a terminal (CANCELLED) directive
under an overlay that kept applying the purchased Core, while `cancel`
returned `True`.

Invariant: the effective Core and the durable session never disagree in the
harmful direction. The overlay is now cleared *before* the transition; if the
writer refuses, nothing is cancelled, `False` is returned, and the active
session stays consistent. A retry after the writer recovers converges. A
non-`ok` transition result is no longer reported as success unless the
directive is already terminal (the session is over either way).

**F2 — stale cleanup could delete a newer order's Core.**
`ChatParamsPersonalityStore.clear` validated `order_id`/`directive_id` against
one read outside `_write`, while `_write` re-read the root on every CAS
attempt (including conflict retries). Order A could pass its owner check, be
replaced by order B, then A's retry rebuilt the overlay from B's fresh root
and removed B's `shop.personality` document.

Invariant: ownership is evaluated against the same read that supplies the CAS
token, on every attempt. `_write` now takes an `owned(document)` predicate and
returns without writing when the fresh document is absent or belongs to a
newer order. A stale cleanup can never remove another order's Core.

## Behaviour preserved

- Still one chat-scoped `shop.personality` key in the existing
  `chat_params.overrides` document written through the existing
  `chat_params.set_chat_params` optimistic single-writer path; no second
  store, runtime or schema.
- `apply` semantics are unchanged (no ownership predicate); a chat without a
  profile row still goes through `ensure_scope_profile` and the same retry.
- Clearing an absent/other-order overlay is still a successful no-op, and the
  unrelated `overrides` keys are still preserved by the full-overrides patch.
- Ordering change is local to admin/stop cancellation; handler compensation
  and maintenance paths are untouched.

## Tests

New in `tests/test_shop_personality_task_effects.py`:

- `test_personality_cancel_failed_clear_is_truthful_and_keeps_session`:
  a refusing overlay makes `cancel` return `False`; the directive stays
  ACTIVE, the purchased Core still resolves as `source="temporary"`; after
  the writer accepts removal the same cancel returns `True`, the overlay is
  gone and the directive is CANCELLED.
- `test_personality_stale_clear_preserves_newer_order_after_conflict`:
  order A passes its ownership read, order B replaces the document, A's CAS
  raises `ChatParamsConflict`; the retry must see B and stop. The test asserts
  B's document is intact and that no second write was issued.

Both tests fail on the base candidate and pass on the fix (verified by
temporarily restoring the base `services/shop_personality_effect.py`).

Commands/results on the fix candidate:

```text
tests/test_shop_personality_task_effects.py                       59 passed
py_compile services/shop_personality_effect.py
  tests/test_shop_personality_task_effects.py                     OK
git diff --check                                                   clean
```

## Not claimed

- No rendered/user acceptance: the registered `visual_scope` (Writer reply
  with temporary Core and restore after cancel) is not established by this
  code-only correction.
- No live Telegram/Stars/LLM/deploy/production action and no concurrency
  simulation beyond the deterministic interleaving above.
