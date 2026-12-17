# Independent review — P0 2.58.359

- Reviewed candidate: `f3e2fc6d58eb4196cd4d00b29619bc3d44ff1bf1`
  (`fix/2.58.359-context-overflow-moderation`, base `fba06461e`).
- Code fix commit after first review: `580729cb1487d11f8f3234623e0cd477882098fd`
  (explicit old registry media resolution outside prompt window).
- Independent Reviewer child session: `ses_d7fac1c8cffejYNmsd2NvHjzS4`.
- Reviewer verdict: **READY_TO_SHIP / APPROVED** (second review).

## First review finding and resolution

First review (`57b4b1e7a`) returned `NEEDS_FIXES`: window-scoping
`_db_media_candidates_async`/`collect_saved_candidates_async` also narrowed
explicit/tool media resolution, so a registry-only attachment outside the
window without sidecar failed in `resolve_deliver_media`/
`ensure_artifact_for_reference`/`hydrate_candidate`.

Fix `580729cb1` restored full chat registry view for explicit/tool resolution,
added chat-scoped registry lookup by `asset_id`/`message_id` independent of
the window (including hydrate fallback), and added regression
`tests/test_shop_universal_media_events_01.py::test_explicit_old_registry_asset_resolves_outside_window`
proving old registry-only asset is absent from prompt candidates but hydrates
via explicit `asset_id`/`message_id`. Re-review confirmed all findings
resolved.

## Verified contracts

- Prompt media references remain scoped to the actual turn window; old
  full-registry media block no longer enters L1/L2 (production-sized run
  21,708 assets -> 203 window candidates; old block 3,430,130 chars -> new
  32,340).
- Explicit/tool old registry-only media resolution works outside window.
- L1/L2 context-overflow recovery uses existing `model_capacity` proven budget
  (L1 one rebuild with media-section fit; L2 resolved stage budget when provider
  hides numeric limit); no new arbitrary caps.
- `write_transaction(commit_if=False)` rolls back no-op transactions in owned
  and baseline paths; regression proves second connection `BEGIN IMMEDIATE`
  succeeds.
- Fresh structured L1 reply moderation opens canonical checkout/intake without
  a second specialized parser call; fallback parser, target/server
  authorization/voting/finance and edit/technical-failure preservation remain.
- No prompt/Core/`CHAT_ERROR_PHRASES`/schema changes.
- Populated real-model acceptance rerun at code `580729cb1`: 41/41 checks PASS
  (`REAL_MODEL_ACCEPTANCE.json`); targeted tests `436 passed`, 1 pre-existing
  unrelated initiative-path failure also fails in isolation.
- Known nonblocking limitation: full kick execution is not covered in the
  populated virtual Telegram run because its `unban` restores membership
  instead of modeling post-kick absence; native kick path is covered by
  existing moderation tests and natural entry checked through preview/price.
