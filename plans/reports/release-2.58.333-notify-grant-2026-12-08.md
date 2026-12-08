# Release 2.58.333 — LP-VOTING-ENGINE-01 rev97 notify/grant/sanitize (2026-12-08)

## Identity

- Input candidate: `e3ac1518498ce4733ec60b23d0e6fe7741fec1b8`
  (tree `6840c872ef3cffa666db7b692729a1b0d977e549`)
- Parent chain: `3e4b82a2` (2.58.332, deployed) → `d91c46f1`
  (notify/grant/sanitize) → `e3ac1518` (param-count test consistency)
- Release branch: `release/2.58.333-notify-grant`, single parent `e3ac1518`
- This assembly bumps the standard version pins to `2.58.333` and adds this
  note. No product code, prompt bytes, schema or settings change.

## Contracts included

- **No mention entities anywhere in vote paths.** The dead notifier module
  `services/shop_vote_notify.py` is removed, as are its visible
  `shop.votes.notify.*` param specs and `shop_config.notification_settings`.
  The native pinned poll is the only vote notification. Poll/control/preview/
  confirmation/result/history text uses plain target labels.
- **Target sanitization.** `sanitize_target_label` strips leading `@` from
  every token at construction and display boundaries. Message-only labels
  such as `@legit_handle` render as `legit_handle`; resolved display names
  remain plain text; no mention entity is constructed.
- **Grant revocation.** Moderation grant is revoked on reject, tie, no_votes
  and cancellation with structured reasons (`vote_not_passed`, `tie`,
  `no_votes`, `vote_cancelled`; `owner_rejected` for owner confirmation).
  Approve executes once and does not revoke; repeated finalize cannot
  double-revoke.
- **Retained 2.58.332 behavior.** Self-closed polls finalize from period
  ballots without a native-total wait; approve/reject/tie/no_votes decision
  table; identity target guard; per-chat timer table authority; admin timers
  editor/inheritance/preview/votes/history; hidden dead vote controls.

## Seals / audit / schema

- L2 Writer: `l2-writer-service-context-boundary` / `0de153f1c652`
- L1 planner: `l1-planner-self-mention-relation` / `c94bc771c346`
- Moderation intent: `shop-moderation-intent-05` / `1072c7ff323d`
- Moderation edit intent: `shop-moderation-edit-intent-03` / `e052392db016`
- `FACTORY_SET_SHA256_12`: `d4410e69287b` (const == calc)
- `seal_integrity() == {}`
- Prompt audit: **389 files / 93 candidates / 91 closed / 2 allowlist /
  0 outside** (dead notifier module removed).
- No new DDL/migration: `PRAGMA user_version` stays 63;
  `tg_chat_membership.generation` remains present.
- Rollback: code-only to `3e4b82a2` after CLEAN STOP/quiesced writers; data and
  generation column preserved.

## Verification

Combined affected regression (lifecycle/engine/result/pin/timers/periodic/
contention, notify/grant, intake/identity, handlers/effects/store/adaptive,
web/param/UI backend, direct, reply, prompt/seal/audit/version):
**1333 passed, 6 baseline failures**.

Additional checks:
- import graph OK; no `shop_vote_notify`/`ShopVoteNotifier` imports remain;
- param matrix consistency test (`/api/access/param_permissions` vs catalog)
  passes; param catalog tests pass;
- JS: `SHOP-CHAT-CONFIG-WEB-OK`, `SHOP-UI-OK`;
- routes contract: both manifests OK;
- `py_compile` changed Python OK; `git diff --check` OK.

Known baselines proven on `3e4b82a2` (same 6, not caused by this assembly):

- `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`
- 2 × `test_model_routing_registry_coverage` (BOM AST scan)
- `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`
- 2 × `test_direct_l1_l1d_contract` (canon/ladder pin)

## Post-deploy live list (not executed here)

- Poll creation + native pin with notification; verify no `@`/mention entities
  and no mass tags in poll/control/result.
- Approve executes once; reject/tie/no_votes leave no active moderation grant
  (structured reason); cancel revokes; refund state truthful.
- Writer result reply; timer set from the real admin editor affects the next
  poll; UI timers/inheritance/preview/votes/history in rendered interface.
- Reply 889/891/893/894 cases; legacy/frozen completion.
- Deployed identity/health: exact immutable ref, `/healthz`,
  `APP_VERSION=2.58.333`, `user_version=63`, `generation` present,
  L2 `0de153f1c652` / FACTORY `d4410e69287b` / `seal_integrity()=={}`.

## Honest gaps

- No deploy/SSH/Telegram/Stars; live notification text, grant rows and UI
  editing are not exercised here.
- Production-scale load and real Telegram timing remain unproven.
- The removed notifier/notify settings leave historical stored values inert;
  no active consumer or visible control remains.
