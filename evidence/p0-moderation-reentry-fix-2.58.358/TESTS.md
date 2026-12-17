# TESTS / EVIDENCE — 2.58.358

## Candidate
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-MODERATION-REENTRY-FIX-358`
- Branch: `fix/2.58.358-p0-moderation-reentry`
- Base: `864e7a2bda60e493f7b03e5531f6545375727e6b` (2.58.356)
- Version: `2.58.358`; schema unchanged (65/56/55), factory prompt unchanged.

## Focused tests
- `tests/test_p0_moderation_reentry_join_01.py`: real `Dispatcher` + `ParticipantObservationMiddleware` + `moderation_join_router` + `DirectiveRunner`: active ban reapplied on real join; membership-row overwrite before reconcile; delayed `new_chat_members` after confirmed `kicked`; external admin-authored `ChatMemberUpdated` lifting ban / mute / media restriction cancels matching active obligation (`external_admin_lift`, actor audit), is not resurrected by reconciliation/return.
- `tests/test_systemic_moderation_membership_01.py`: technical loss without admin cancellation re-applied; finite ban deferred return preserves original end and expires without resurrection; existing finite/indefinite mute, media restrict/allow, unban/unmute, periodic, repeated exit/return, renamed user, offline return, restart, rights loss, one-shot kick, expiry and replacement checks preserved.
- `tests/test_p0_moderation_durable_hotfix_01.py`
- `tests/test_moderation_production_fix.py`
- `tests/test_moderation_media_scope_01.py`
- `tests/test_p0ab_durable_moderation_recovery.py`
- `tests/test_moderation_admin_rights_01.py`
- `tests/test_evol018_prompt_audit.py`
- `tests/test_shop_vote_identity_integration.py`
- Result: `logs/green-focused.txt` = **244 passed, 0 failed** (61.92s); `logs/red-base-focused.txt` = **5 failed / 1 passed** on exact base archive for the new regression file; `logs/version-contract.txt` = `APP_VERSION 2.58.358`, `VERSION_CONTRACT_OK`, shop schema 56, votes 55; `compileall`, `node --check web/app.js`, `git diff --check` = OK.

## Production read-only check
`PRODUCTION_CHECK.md` — 2026-12-16 18:15:52 UTC: production 2.58.356 active/healthy; official Bot API target `479167456` remains `kicked, until_date=0`; directive active/indefinite; no repeat ban performed. Admin-log correlation is recorded in `ROOTCAUSE.md`.

## Live test-chat acceptance
Required by owner: real test-chat check on allowed test accounts (ban/rejoin via invite, kick/return, voluntary exit/return, deferred moderation on return, legitimate external admin lift, restart persistence) is a separate pending acceptance item before/with controlled production delivery; this worktree itself performed no deploy or live mutation. Production remains 2.58.356 until independent review and delivery.
