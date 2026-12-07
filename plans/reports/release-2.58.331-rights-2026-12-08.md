# Release 2.58.331 — LP-VOTING-ENGINE-01 rev45 voting-rights (2026-12-08)

## Identity

- Input candidate: `372a3862c491f5ddfb094bd51a4df390c9d64591`
  (tree `f65ee788d9821c74ea06707f25e5eeb4a786c56c`)
- Parent chain: `ec2dcffd` (2.58.329, deployed) → `cb4a37bb` (2.58.330
  assembly) → `c5656598` (typed rights/no-quorum hotfix) → `372a3862`
  (canonical availability fix)
- Release branch: `release/2.58.331-rights`, single parent `372a3862`
- This assembly changes the standard version pins plus this note and the
  prompt-audit file-count pin/§5 text forced by the approved input's new
  `services/shop_bot_rights.py`. No product behavior, prompts, schema or
  settings change beyond the approved input.

## Reply contracts retained

- Rendered-card no-progress: unchanged clarification card falls through to
  Direct; a changed card/preview still renders and keeps the draft.
- Durable snapshot/restore CAS on `IntakeOutcome.written_revision`; a
  concurrent writer is not clobbered; in-memory panel target/description are
  restored.
- Writer service/panel boundary on the resolved and final composed system for
  both mode paths; existing prompt bytes are preserved.

## Rights contract

- Canonical projection `services/shop_bot_rights.py`.
- Real aiogram types only:
  - `ChatMemberOwner`/creator: full admin, polls allowed;
  - `ChatMemberAdministrator`: real pin/delete/restrict fields, polls allowed
    without the nonexistent `can_send_polls`;
  - `ChatMemberRestricted`: real `can_send_polls`/`can_pin_messages`;
  - `ChatMemberMember`: chat `ChatPermissions` default-allow;
  - banned/left: real denial;
  - `getChatMember` None/error: `rights_known=False`, values `None` —
    recoverable unknown, never a permanent "no right".
- `BotVotePort.available` uses the same projection; `ShopContextProvider` and
  `ShopService.vote_ready` preserve `None` as unknown. Checkout stays
  fail-closed on unknown.
- Preview/confirm/execute use the corrected rights; real `send_poll` failure
  refunds; real pin failure remains recoverable through the pin gate.

## No-quorum admin configuration

- `/api/shop/admin/overview` no longer exposes `quorum`,
  `defaults.quorum`, `limits.quorum_min/max`, or adaptive turnout for new
  configuration.
- `POST /admin/settings/voting` accepts only `poll_seconds`/
  `session_ttl_seconds`; removed quorum fields are rejected with 422.
- Legacy/frozen votes keep their stored/frozen conditions and still complete.
- `web/app.js` was not changed; the UI task owns the new payload.

## Seals / audit / schema

- L2 Writer: `l2-writer-service-context-boundary` / `0de153f1c652`
- L1 planner: `l1-planner-self-mention-relation` / `c94bc771c346`
- Moderation intent: `shop-moderation-intent-05` / `1072c7ff323d`
- Moderation edit intent: `shop-moderation-edit-intent-03` / `e052392db016`
- `FACTORY_SET_SHA256_12`: `d4410e69287b` (const == calc)
- `seal_integrity() == {}`
- Prompt audit: **390 files / 93 candidates / 91 closed / 2 allowlist /
  0 outside**. The task text said 389; the approved input added
  `services/shop_bot_rights.py` (no prompt constants), so the audited tree is
  390. Candidate/closed/allowlist counts are unchanged; §5 and the audit pin
  were updated from 389 to 390.
- No new DDL/migration: `PRAGMA user_version` stays 63;
  `tg_chat_membership.generation` remains present.
- Rollback: code-only to `ec2dcffd` after CLEAN STOP/quiesced writers; data
  and generation column preserved.

## Verification

Combined affected regression on the final tree:

- reply live230/220/01/rev191 + rights/intake/policy/availability/
  composition/ui_backend/vote_simulation: **242 passed**
- engine contract/result/pin/timers/periodic/contention +
  moderation/panel/votes/store/window: **335 passed**
- direct + ASAP7: **504 passed, 2 baseline failures**
- prompt/seal/audit/version: **340 passed, 4 baseline failures**
- total: **1421 passed, 6 baseline failures**

Known baselines proven on `ec2dcffd` (same 6, not caused by this assembly):

- `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`
- 2 × `test_model_routing_registry_coverage` (BOM AST scan)
- `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`
- 2 × `test_direct_l1_l1d_contract` (canon/ladder pin)

Static: `py_compile` changed Python files OK; `git diff --check` OK.

## Post-deploy live list (not executed here)

- poll creation and pin with native notification; one-vote approve; reject;
  no-votes; tie if possible;
- Writer result reply; refund state; idempotency; periodic tick;
- legacy/frozen vote completion;
- reply 889/891/893/894: no-progress fallthrough, valid target edit,
  quote-vs-request, durable snapshot restore;
- deployed identity/health: exact immutable ref, `/healthz`,
  `APP_VERSION=2.58.331`, `user_version=63`, `generation` present,
  seals L2 `0de153f1c652` / FACTORY `d4410e69287b` /
  `seal_integrity()=={}`.

## Honest gaps

- No deploy/SSH/Telegram/Stars; live poll/pin/refund outcomes are not proven.
- Production-scale vote behavior is not proven by unit/combined suites.
- The audit count differs from the task text by one non-prompt file introduced
  by the approved input; the pin/§5 now state the measured truth.
