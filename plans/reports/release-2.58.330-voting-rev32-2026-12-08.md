# Hotfix 2.58.330 — LP-VOTING-ENGINE-01 rev32 bot rights / no-quorum admin (2026-12-08)

## Identity

- Base release candidate: `cb4a37bb6e6897f0f5b7e721669e819cd019f362`
  (2.58.330, reply fixes + engine), tree
  `1b4b971fed9a3d39940cdd3a91ab775a62939360`
- Branch: `release/2.58.330-reply` (same retained worktree)
- Version pins stay `2.58.330`; this hotfix does not bump the release.

## Root cause

`services/shop_moderation_intake.py::_bot_rights` projected every member into
`bool(getattr(member, "can_send_polls", False))`.  A real
`ChatMemberAdministrator` has no `can_send_polls` field (the field belongs to
`ChatMemberRestricted`/`ChatPermissions`), so an administrator bot was always
reported as unable to create polls.  The same invented-field denial was
repeated in the pre-payment and confirmation checks.

## Change

- One projection helper, `bot_member_rights`, evaluates the actual aiogram
  member type:
  - `ChatMemberOwner`/creator: full admin rights, polls allowed.
  - `ChatMemberAdministrator`: real `can_pin_messages`,
    `can_delete_messages`, `can_restrict_members`; polls allowed because the
    field is not applicable to an administrator.
  - `ChatMemberRestricted`: its real `can_send_polls`, `can_pin_messages`,
    `is_member` flags.
  - `ChatMemberMember`: `can_send_polls` from the chat's `ChatPermissions`
    (missing/`None` permission = no restriction).
  - `ChatMemberBanned`/`ChatMemberLeft`: real denial.
  - `getChatMember` failure/`None`: `rights_known=False`, values `None`, typed
    `unknown_reason`; never a permanent "no right".
- `verify_target` treats an owner/creator as full admin for
  restrict/delete checks.
- `VotePolicyValidator` emits `bot_rights_unavailable` (recoverable) instead
  of `bot_rights_missing` when rights are unknown.
- `/api/shop/admin/overview` no longer returns `quorum`,
  `defaults.quorum`, `limits.quorum_min/max`, or adaptive turnout for new
  configuration.  `POST /admin/settings/voting` accepts only
  `poll_seconds`/`session_ttl_seconds` and rejects a removed `quorum` field
  with 422.
- Legacy/frozen rows keep their stored/frozen conditions in the vote engine;
  the admin surface no longer creates new quorum configuration.
- Real `send_poll` Telegram errors still fail the order and queue a refund;
  real `pin` failures remain recoverable through the existing pin gate.

## Verification

Affected suites on the final tree (intake, vote policy/availability/
composition/effects/lifecycle/pin/result/timers/engine/acceptance/store/
handlers/adaptive, admin overview, reply 230/220/01/rev191, param catalog):

- **485 passed**

Baseline proof on `cb4a37bb` (same 6 unrelated failures as `ec2dcffd`):

- `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface`
- 2 × `test_model_routing_registry_coverage`
- `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`
- 2 × `test_direct_l1_l1d_contract`

Static: `py_compile` changed Python files OK; `git diff --check` OK.

Seals unchanged: L2 `l2-writer-service-context-boundary`/`0de153f1c652`,
L1 `c94bc771c346`, intent `1072c7ff323d`, edit `e052392db016`,
`FACTORY_SET_SHA256_12` const == calc == `d4410e69287b`,
`seal_integrity() == {}`.

## Follow-up (NEEDS_FIXES): production availability path

- The projection now lives in one canonical module,
  `services/shop_bot_rights.py`; intake, availability and policy paths import
  it instead of carrying their own copies.
- `services/shop_context.py::BotVotePort.available` uses the same projection:
  owner/admin polls allowed without the nonexistent field; restricted uses
  `can_send_polls`; regular member uses `ChatPermissions` default-allow;
  banned/left denied; `getChatMember` error/`None` returns `None` (unknown,
  recoverable), not `False`.
- `ShopContextProvider.vote_ready` / `ShopService.vote_ready` preserve
  `None` as unknown; availability payload no longer turns an API failure into
  a confirmed denial.
- `tests/test_shop_ui_backend.py` and `tests/support/vote_simulation.py` now
  build real `ChatMemberAdministrator`/`ChatMemberOwner`/
  `ChatMemberRestricted`/`ChatMemberMember` objects; invented admin
  `can_send_polls` fields are gone.

Follow-up affected suites: **517 passed** (includes ui_backend, intake,
policy/availability/composition/effects/lifecycle/pin/result/timers/engine/
acceptance/store/handlers/adaptive, admin overview, reply 230/220/01/rev191,
param catalog).  Baselines on `cb4a37bb` remain the same 6 unrelated failures.

## Live expectation / gaps

- Poll creation by an administrator bot should now pass the rights gate;
  the external `pin` right is still observed only on a real Telegram publish.
- No deploy/SSH/Telegram/Stars or real poll was run here.
- The old `web/app.js` voting editor still contains a quorum input; the UI task
  is expected to consume the new payload, so it was not changed here.
