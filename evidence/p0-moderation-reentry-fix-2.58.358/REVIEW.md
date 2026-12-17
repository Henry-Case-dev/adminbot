# Independent Reviewer verdict — P0 systemic moderation fix

Recorded from independent Reviewer session `ses_d81e0d2e7ffelrxmQ4UieWA5am` (read-only review; Orchestrator transcribed the verdict verbatim for retention).

**Verdict:** APPROVED / READY_TO_SHIP
**Exact candidate:** `3d39282a49af1b8c3a131b42f48e21c79857c8d4`
**Branch:** `fix/2.58.358-p0-moderation-reentry`
**Base:** `864e7a2bda60e493f7b03e5531f6545375727e6b` / product `135279b` (2.58.356)
**Review worktree:** `/workspace/adminbot/.review-p0-moderation-reentry-358-r3`

## Confirmed by Reviewer

1. Evidence/logs in exact commit: `logs/green-focused.txt` 244 passed; `logs/red-base-focused.txt` 5 failed / 1 passed on base; `logs/version-contract.txt` APP_VERSION 2.58.358, VERSION_CONTRACT_OK, shop schema 56, votes 55; `PRODUCTION_CHECK.md` read-only production facts (2.58.356, ref 864e7a2bda, health 200, target kicked until_date=0, active directive, no repeat ban, no token secret); `SHA256SUMS` lists all 9 package files including logs.
2. Tests are real and not weakened: `tests/test_p0_moderation_reentry_join_01.py` drives real `aiogram.Dispatcher`, `ParticipantObservationMiddleware`, `handlers.moderation_join.moderation_join_router`, `DirectiveRunner` over `tests.support.vote_simulation`; covers real join technical loss reapply, membership-row overwrite before reconcile, external admin lift of ban/mute/media (directive cancelled, reason `external_admin_lift`, actor audit, no resurrection), delayed `new_chat_members` after confirmed kick, self leave/join not cancelling, finite ban original end/expiry. `_detach_join_router()` test-only singleton isolation; no dispatcher/router/middleware/runner bypass. `test_systemic_moderation_membership_01.py` preserves authorized unban/unmute/media_allow, expiry, restart, periodic/long finite chains, self return and replacement checks.
3. Code fixes the identified cause: `services/moderation_deferred.py` removed `APPLIED_GUARD_REASONS`/`_membership_was_absent`; active directive + live present target without confirmed restriction re-schedules existing runner; `external_admin_lifted_capabilities`/`observe_external_admin_change` cancel only actually lifted ban/mute/media_restrict with real actor in existing `action_directive_audit`; self leave/join doesn't cancel. `handlers/moderation_join.py` observes real `from_user`/old/new; `on_new_chat_members` no longer overwrites `member` under live obligation; join event key unified `join:<chat>:<user>:<timestamp>`. No new scheduler, guard layer, hardcoded target; existing fence/grant/idempotency/expiry/reverse/supersession paths used.
4. Version/docs/rollback: `config/settings.py` APP_VERSION 2.58.358; README/CHANGELOG version 2.58.358, schema 65/56/55, `FACTORY_SET_SHA256_12 1ade908a92cc`, seal empty, audit 405/96/94/2/0, rollback code-only to 2.58.356 `135279bcc7ec22b7a686698c04dbd5b85b19e530` / ref `864e7a2bda60e493f7b03e5531f6545375727e6b`, DB forward-fix only; identity.json schema 65/56/55.

**Nonblocking observation:** `handlers/moderation_join.py:170` sets `actor_is_bot` only by `actor_id == bot.id`; another Telegram bot-admin actor would be audited as `telegram_admin` rather than `telegram_bot`; does not affect cancellation, actor_user_id or real effect.

**Separate pending delivery gates:** live test-chat acceptance and production deployment remain separate stages and are not claimed by this code/evidence approval.
