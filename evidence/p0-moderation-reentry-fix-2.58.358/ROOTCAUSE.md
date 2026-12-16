# ROOTCAUSE — P0 durable moderation re-entry failure

## Production facts (2026-12-16 UTC)

- Chat `-1002661910336` (production working supergroup); target `479167456` (`@ghostsofm3`).
- Authorized obligation remained live: vote `235506abaff844579b648dc51417decb` `executed` (`reconciled:ban:479167456`), order `ad403a76eb6b7b47a2e2425df4504098` `delivered` v9, directive `md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5` `active` (`kind=moderation_deferred`, `capability=ban`, `indefinite=true`, `trigger=moderation_target_join`, `deferred_reason=reconciled_applied_guard`, `generation=3`, `target_user_id=479167456`).
- At `17:28:31-33Z` Telegram delivered real join updates (`chat_member` + `new_chat_members`). The directive runner logged two runs: first `ban-permanent:479167456` applied, second `deferred-existing:ban:479167456` already-applied. Thus the DB can contain `applied`/`already_applied` journal facts and still not guarantee current Telegram state later; a previous applied receipt is not current truth.
- At `17:33:13Z` direct official Telegram Bot API `getChatMember` returned `status=left` (not `kicked`), while the owner observed the member in the participant list. The owner reported after Telegram Desktop full restart and Android check that the user was absent. At `17:38:20Z` and `18:02Z` direct official `banChatMember` without `until_date` returned `ok=true` and immediate `getChatMember` returned `status=kicked, until_date=0`; the contradiction between Bot API status and the displayed list could not be attributed from Bot API alone (Bot API has no member-list endpoint; linked chat is inaccessible to the bot with HTTP 403).
- Direct transport verification: production host shell `curl --noproxy '*'` resolved `api.telegram.org` to `149.154.166.110`, no `/etc/hosts` entry, no proxy environment, TLS certificate `CN=api.telegram.org` (SAN `api.telegram.org`, `www.api.telegram.org`), `ssl_verify_result=0`, HTTP/2 200. Current official responses are authoritative: at `18:01:43Z` target was `left`; an authorized direct `banChatMember` without `until_date` then produced `kicked, until_date=0`.

## Concrete code defects in 2.58.356 base

1. `services/moderation_deferred.py:reconcile_deferred_obligations` delayed execution of an already-authorized guard whenever `deferred_reason` was in `APPLIED_GUARD_REASONS` and `_membership_was_absent(db, chat_id, user_id)` returned `False` (or `None` for non-ban):
   - `ParticipantObservationMiddleware` records a real join (`ChatMemberUpdated`) into `tg_chat_membership` as `member` before/while the join handler runs;
   - `handlers/moderation_join.py` also persists `member` for `new_chat_members` service messages;
   - a delayed/duplicate join message can therefore overwrite the row to `member` even after a confirmed `kicked`, and a returned member necessarily has `member` stored;
   - `_membership_was_absent` tests that mutable observation row, not an authorized cancellation, so reconciliation skipped the active guard precisely on a real return/technical loss. Presence of `member` in the observation table is not proof of an authorized unban.
2. `handlers/moderation_join.py:on_new_chat_members` unconditionally called `_persist_member_status(status="member", is_member=True)` for every `new_chat_members` service message, even while an active authorized obligation existed and Telegram had already confirmed `kicked`; a delayed service message could restore the canonical row to `member`.

This explains why an `applied` journal receipt, active DB directive, and a later `member` observation were not sufficient to guarantee enforcement at the moment of actual return or after a technical loss of the Telegram restriction.

## Reduction of complexity

No new scheduler, guard layer, separate moderation worker or hardcoded target was added. The fix removes the erroneous membership-observation gate from the existing reconciliation path and stops the stale fallback message from overwriting confirmed membership while a live authorized obligation exists. The existing `DirectiveRunner`, authority/grant/fence, reverse-action cancellation, expiry and idempotency paths remain the single execution mechanism.
